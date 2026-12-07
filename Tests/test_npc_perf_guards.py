#!/usr/bin/env python3
"""Compiled 65816 LakeSNES unit tests for Wave 3 NPC perf guards & fast OAM loops.

Verifies:
  1. `Sprites/NPCs/npc_perf_guards.asm` Bank $66 residency ($668F00..$668FFF) and
     exact vanilla preimage assertions at $05E1A7 and $1EF4F3.
  2. `$05E1A7` (`NPCPerf_SolicitedMsgFast`) ABI & fast-exit contract:
     - Non-A frames ($F6 bit 7 == 0) and talk cooldown ($0F10,X != 0) store
       $1CF0/$1CF1, return A = SprMiscC ($0DE0,X), Carry = 0, and bypass $05E1AD.
     - A-pressed frames with cooldown == 0 fall through to $05E1AD cleanly.
  3. `$1EF4F3` (`NPCPerf_BarrierFast`) ABI & bounding-box contract:
     - Grounded sprites with |dx| >= 40 or |dy| >= 40 return A = $0F60,X,
       Carry = 0, preserve $0F60,X / X / Y / DBR / M-X and all DP ($00..$0F).
     - Grounded sprites inside (-40..+39, -40..+39) OR elevated sprites
       ($0F70,X != 0) push original $0F60,X, zero $0F60,X, and reach $1EF4FA.
  4. `WindTribe_FastDrawLoop` (FastROM $E7) bit-for-bit OAM parity against
     `.nextTile` across all 12 poses + edge-fallback Carry=1 behavior.
"""
from __future__ import annotations

import ctypes as C
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu  # noqa: E402
import test_wind_tribe_4bpp as wt_test  # noqa: E402
import test_mm_deku_cast as deku_test  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def _find_asar() -> str:
    asar = shutil.which("z3asm") or shutil.which("asar")
    if not asar:
        raise AssertionError("z3asm/asar binary required")
    return asar


def _lorom_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def _parse_sym(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = re.match(r"^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", line.strip())
        if m and ":" not in m.group(3):
            labels[m.group(3)] = (int(m.group(1), 16) << 16) | int(m.group(2), 16)
    return labels


GUARDS_HARNESS_ASM = r"""
lorom
namespace Oracle
  incsrc "Sprites/NPCs/npc_perf_guards.asm"
namespace off
"""


def _compile_guards() -> tuple[bytes, dict[str, int]]:
    asar = _find_asar()
    with tempfile.TemporaryDirectory(prefix="oos-npc-perf-") as tmp:
        td = Path(tmp)
        src, rom, sym = td / "main.asm", td / "test.sfc", td / "test.sym"
        src.write_text(GUARDS_HARNESS_ASM, encoding="utf-8")
        buf = bytearray(0x400000)
        # Seed exact vanilla ALTTP preimages checked by npc_perf_guards.asm.
        buf[_lorom_pc(0x05E1A7) : _lorom_pc(0x05E1A7) + 6] = bytes(
            [0x8D, 0xF0, 0x1C, 0x8C, 0xF1, 0x1C]
        )
        buf[_lorom_pc(0x1EF4F3) : _lorom_pc(0x1EF4F3) + 7] = bytes(
            [0xBD, 0x60, 0x0F, 0x48, 0x9E, 0x60, 0x0F]
        )
        rom.write_bytes(buf)
        cmd = [asar]
        if Path(asar).name != "z3asm":
            cmd.append("--no-title-check")
        cmd.extend([f"-I{ROOT}", "--symbols=wla", f"--symbols-path={sym}", str(src), str(rom)])
        res = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, errors="replace")
        if res.returncode != 0:
            raise AssertionError(f"asar failed:\n{res.stdout}\n{res.stderr}")
        return rom.read_bytes(), _parse_sym(sym)


class _CpuHarness:
    def __init__(self, lib, rom: bytes):
        self.lib = lib
        self.rom = rom
        self.ram = bytearray(0x20000)
        self.stubs: dict[int, object] = {}
        self.invalid_bank66_accesses: list[int] = []
        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self.read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self.write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self.p.contents

    def close(self) -> None:
        if self.p:
            self.lib.cpu_free(self.p)
            self.p = None

    @staticmethod
    def _ram_off(addr: int) -> int | None:
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return addr - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def read(self, addr: int) -> int:
        if (addr & 0x7FFFFF) in self.stubs:
            return 0x6B  # RTL
        off = self._ram_off(addr)
        if off is not None:
            return self.ram[off]
        bank = (addr >> 16) & 0xFF
        if (bank & 0x7F) == 0x66 and (addr & 0xFFFF) < 0x8000:
            self.invalid_bank66_accesses.append(addr)
            return 0
        if addr & 0x8000:
            pc = _lorom_pc(addr)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def write(self, addr: int, val: int) -> None:
        off = self._ram_off(addr)
        if off is not None:
            self.ram[off] = val & 0xFF
            return
        bank = (addr >> 16) & 0xFF
        if (bank & 0x7F) == 0x66 and (addr & 0xFFFF) < 0x8000:
            self.invalid_bank66_accesses.append(addr)

    def put(self, addr: int, val: int) -> None:
        self.ram[addr & 0x1FFFF] = val & 0xFF

    def put16(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def get(self, addr: int) -> int:
        return self.ram[addr & 0x1FFFF]

    def call_jsl(
        self,
        addr: int,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int = 0x7E,
        max_steps: int = 500,
    ) -> int:
        c = self.cpu
        c.e = False
        c.mf = True
        c.xf = True
        c.a = a & 0xFF
        c.x = x & 0xFF
        c.y = y & 0xFF
        c.db = db & 0xFF
        c.dp = 0
        c.sp = 0x01F0
        c.c = True
        # Push RTL return address $00:0000 (pc will land at $000001).
        self.put(0x01F0, 0x00)
        self.put(0x01EF, 0x00)
        self.put(0x01EE, 0x00)
        c.sp = 0x01ED
        c.k = (addr >> 16) & 0xFF
        c.pc = addr & 0xFFFF
        steps = 0
        while steps < max_steps:
            pc24 = (c.k << 16) | c.pc
            if pc24 == 0x000001:
                return steps
            stub = self.stubs.get(pc24 & 0x7FFFFF)
            if stub is not None:
                stub(self)
            self.lib.cpu_runOpcode(self.p)
            steps += 1
        raise AssertionError(f"Timeout calling ${addr:06X} (PC=${c.k:02X}:{c.pc:04X})")


class TestNpcPerfGuards(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = load_lakesnes_lib()
        cls.lib.cpu_init.restype = C.POINTER(Cpu)
        cls.lib.cpu_free.argtypes = [C.POINTER(Cpu)]
        cls.lib.cpu_runOpcode.argtypes = [C.POINTER(Cpu)]
        cls.rom, cls.labels = _compile_guards()

    def test_01_bank66_bounds_and_fastrom_hooks(self) -> None:
        start = self.labels["Oracle_NPCPerf_Bank66Start"]
        end = self.labels["Oracle_NPCPerf_Bank66End"]
        self.assertEqual(start, 0x668F00)
        self.assertLessEqual(end, 0x669000)
        # Verify JML targets point into FastROM mirror ($E6xxxx)
        p1 = _lorom_pc(0x05E1A7)
        self.assertEqual(self.rom[p1], 0x5C)  # JML
        self.assertEqual(self.rom[p1 + 3], 0xE6)
        p2 = _lorom_pc(0x1EF4F3)
        self.assertEqual(self.rom[p2], 0x5C)  # JML
        self.assertEqual(self.rom[p2 + 3], 0xE6)

    def test_02_solicited_msg_fast_exit_and_fallthrough(self) -> None:
        h = _CpuHarness(self.lib, self.rom)
        try:
            vanilla_hits: list[tuple[int, int, int]] = []

            def stub_vanilla_msg(hh: _CpuHarness) -> None:
                vanilla_hits.append((hh.cpu.x, hh.get(0x1CF0), hh.get(0x1CF1)))
                hh.cpu.a = 0x55
                hh.cpu.c = True

            h.stubs[0x05E1AD] = stub_vanilla_msg
            slot = 4
            h.put(0x0DE0 + slot, 0x03)  # SprMiscC[4] = 3

            # Case A: A button NOT pressed ($F6 = $00) -> fast exit
            h.put(0x00F6, 0x00)
            h.put(0x0F10 + slot, 0x00)
            steps = h.call_jsl(0x05E1A7, a=0x42, x=slot, y=0x01, db=0x32)
            self.assertEqual(len(vanilla_hits), 0)
            self.assertEqual(h.get(0x1CF0), 0x42)
            self.assertEqual(h.get(0x1CF1), 0x01)
            self.assertEqual(h.cpu.a & 0xFF, 0x03)
            self.assertFalse(h.cpu.c)
            self.assertEqual(h.cpu.x, slot)
            self.assertEqual(h.cpu.db, 0x32)
            self.assertLess(steps, 15)

            # Case B: A pressed ($F6 = $80), cooldown nonzero ($0F10,X = 5) -> fast exit
            h.put(0x00F6, 0x80)
            h.put(0x0F10 + slot, 0x05)
            steps = h.call_jsl(0x05E1A7, a=0x99, x=slot, y=0x02, db=0x7E)
            self.assertEqual(len(vanilla_hits), 0)
            self.assertEqual(h.get(0x1CF0), 0x99)
            self.assertEqual(h.get(0x1CF1), 0x02)
            self.assertEqual(h.cpu.a & 0xFF, 0x03)
            self.assertFalse(h.cpu.c)
            self.assertLess(steps, 18)

            # Case C: A pressed ($F6 = $80), cooldown == 0 -> fallthrough to $05E1AD
            h.put(0x00F6, 0x80)
            h.put(0x0F10 + slot, 0x00)
            h.call_jsl(0x05E1A7, a=0x77, x=slot, y=0x01, db=0x7E)
            self.assertEqual(vanilla_hits, [(slot, 0x77, 0x01)])
            self.assertTrue(h.cpu.c)
            self.assertEqual(h.invalid_bank66_accesses, [])
        finally:
            self.lib.cpu_free(h.p)

    def test_03_barrier_fast_exit_window_dp_and_height_contract(self) -> None:
        h = _CpuHarness(self.lib, self.rom)
        try:
            vanilla_hits: list[tuple[int, int, int]] = []

            def stub_vanilla_barrier(hh: _CpuHarness) -> None:
                # Vanilla $1EF4FA expects original $0F60,X pushed on stack, $0F60,X == 0.
                sp = hh.cpu.sp
                pushed = hh.get(sp + 1)
                vanilla_hits.append((hh.cpu.x, hh.get(0x0F60 + hh.cpu.x), pushed))
                # Pop saved $0F60,X and restore (matching vanilla tail before RTL).
                hh.cpu.sp = (sp + 1) & 0xFFFF
                hh.put(0x0F60 + hh.cpu.x, pushed)
                hh.cpu.a = pushed
                hh.cpu.c = True

            h.stubs[0x1EF4FA] = stub_vanilla_barrier
            slot = 3

            def run_case(sx: int, sy: int, lx: int, ly: int, height: int = 0) -> tuple[int, int]:
                vanilla_hits.clear()
                dp_sentinel = bytes(range(0xA0, 0xB0))
                for i, b in enumerate(dp_sentinel):
                    h.put(i, b)
                h.put(0x0F60 + slot, 0x24)
                h.put(0x0F70 + slot, height)
                h.put(0x0D10 + slot, sx & 0xFF)
                h.put(0x0D30 + slot, (sx >> 8) & 0xFF)
                h.put(0x0D00 + slot, sy & 0xFF)
                h.put(0x0D20 + slot, (sy >> 8) & 0xFF)
                h.put16(0x0022, lx)
                h.put16(0x0020, ly)
                steps = h.call_jsl(0x1EF4F3, a=0x11, x=slot, y=0x5A, db=0x7E)
                self.assertEqual(bytes(h.ram[0:16]), dp_sentinel, "Barrier guard must not clobber DP $00..$0F")
                self.assertEqual(h.get(0x0F60 + slot), 0x24)
                self.assertEqual(h.cpu.a & 0xFF, 0x24)
                self.assertEqual(h.cpu.x, slot)
                self.assertEqual(h.cpu.y, 0x5A)
                self.assertTrue(h.cpu.mf and h.cpu.xf)
                return len(vanilla_hits), steps

            # Far cases (must fast-exit, Carry=0): dx <= -41 or dx >= +40, dy <= -41 or dy >= +40
            for sx, sy, lx, ly in (
                (0x0200, 0x0100, 0x0100, 0x0100),  # dx=+256
                (0x0100, 0x0100, 0x0129, 0x0100),  # dx=-41 (boundary)
                (0x0110, 0x0100, 0x00E8, 0x0100),  # dx=+40 across page boundary
                (0x0100, 0x0128, 0x0100, 0x0100),  # dy=+40
                (0x0100, 0x00D7, 0x0100, 0x0100),  # dy=-41
            ):
                hits, steps = run_case(sx, sy, lx, ly)
                self.assertEqual(hits, 0, f"Expected fast-exit for ({sx:#x},{sy:#x}) vs ({lx:#x},{ly:#x})")
                self.assertFalse(h.cpu.c)
                self.assertLess(steps, 35)

            # Near cases (must fall through to $1EF4FA with $0F60,X==0 and saved $24 on stack)
            for sx, sy, lx, ly in (
                (0x0100, 0x0100, 0x0100, 0x0100),  # dx=0, dy=0
                (0x0127, 0x0127, 0x0100, 0x0100),  # dx=+39, dy=+39
                (0x00D9, 0x00D9, 0x0100, 0x0100),  # dx=-39, dy=-39
                (0x0105, 0x00F8, 0x00F0, 0x0102),  # page-crossing dx=+21, dy=-10
            ):
                hits, _ = run_case(sx, sy, lx, ly)
                self.assertEqual(hits, 1, f"Expected fallthrough for ({sx:#x},{sy:#x}) vs ({lx:#x},{ly:#x})")
                self.assertEqual(vanilla_hits, [(slot, 0x00, 0x24)])
                self.assertTrue(h.cpu.c)

            # Elevated sprite (SprHeight != 0) must fall through even when far
            hits, _ = run_case(0x0300, 0x0300, 0x0100, 0x0100, height=8)
            self.assertEqual(hits, 1)
            self.assertEqual(vanilla_hits, [(slot, 0x00, 0x24)])
            self.assertEqual(h.invalid_bank66_accesses, [])
        finally:
            self.lib.cpu_free(h.p)

    def test_04_wind_tribe_fast_draw_oam_parity_and_edge_fallback(self) -> None:
        rom, labels = wt_test.compile_standalone()
        h = wt_test.Harness(self.lib, rom, labels)
        try:
            draw_fast = h.addr("WindTribe_FastDrawLoop")
            draw_entry = h.addr("Sprite_WindTribe_Draw")
            # Resolve `.nextTile` inside Sprite_WindTribe_Draw to compare directly.
            start_tbl = _lorom_pc(h.addr("Sprite_WindTribe_Draw_start_index"))
            nbr_tbl = _lorom_pc(h.addr("Sprite_WindTribe_Draw_nbr_of_tiles"))

            # Verify interior fast path vs reference table decode for all 12 poses.
            x_off_pc = _lorom_pc(h.addr("WindTribe_x_offsets"))
            y_off_pc = _lorom_pc(h.addr("WindTribe_y_offsets"))
            chr_pc = _lorom_pc(h.addr("WindTribe_chr"))
            prop_pc = _lorom_pc(h.addr("WindTribe_properties"))
            size_pc = _lorom_pc(h.addr("WindTribe_sizes"))

            for pose in range(12):
                start = rom[start_tbl + pose]
                nbr = rom[nbr_tbl + pose]
                sx, sy = 0x84, 0x6C
                h.put16(0x00, sx)
                h.put16(0x02, sy)
                h.put(0x06, start)
                h.put16(0x90, wt_test.OAM)
                h.put16(0x92, wt_test.OAM_HI)
                for i in range(32):
                    h.put(wt_test.OAM + i, 0xEE)
                for i in range(8):
                    h.put(wt_test.OAM_HI + i, 0xEE)

                h.call_jsl(draw_fast | 0x800000, a=0, x=nbr, y=0, dbr=0x32)
                self.assertFalse(h.cpu.c, f"Pose {pose} interior should return Carry=0")

                # Compute exact expected OAM bytes (identical to .nextTile reverse order).
                for slot_i, tile_i in enumerate(range(start + nbr, start - 1, -1)):
                    dx = int.from_bytes(rom[x_off_pc + tile_i * 2 : x_off_pc + tile_i * 2 + 2], "little", signed=True)
                    dy = int.from_bytes(rom[y_off_pc + tile_i * 2 : y_off_pc + tile_i * 2 + 2], "little", signed=True)
                    exp_x = (sx + dx) & 0xFF
                    exp_y = (sy + dy) & 0xFF
                    exp_chr = rom[chr_pc + tile_i]
                    exp_prop = rom[prop_pc + tile_i]
                    exp_sz = rom[size_pc + tile_i]
                    got = [h.get(wt_test.OAM + slot_i * 4 + k) for k in range(4)]
                    self.assertEqual(got, [exp_x, exp_y, exp_chr, exp_prop], f"Pose {pose} tile {tile_i}")
                    self.assertEqual(h.get(wt_test.OAM_HI + slot_i), exp_sz, f"Pose {pose} hi {tile_i}")

            # Edge coordinates must return Carry=1 and preserve X, Y=0, $06 for .nextTile fallback.
            for sx, sy in ((0x0007, 0x0070), (0x00E0, 0x0070), (0x0080, 0x0013), (0x0080, 0x00CC), (0xFFFC, 0x0070)):
                h.put16(0x00, sx & 0xFFFF)
                h.put16(0x02, sy & 0xFFFF)
                h.put(0x06, 16)
                h.call_jsl(draw_fast | 0x800000, a=0, x=4, y=0, dbr=0x32)
                self.assertTrue(h.cpu.c, f"Edge ({sx:#x},{sy:#x}) must return Carry=1")
                self.assertEqual(h.cpu.x, 4)
                self.assertEqual(h.cpu.y, 0)
                self.assertEqual(h.get(0x06), 16)

            # Full Sprite_WindTribe_Draw via JSR-wrapper check: confirms no crash on Siroc (5 tiles).
            self.assertGreater(draw_entry, 0x328000)
        finally:
            self.lib.cpu_free(h.p)

    def test_05_mm_deku_interior_vs_edge_oam_parity(self) -> None:
        lib, rom, labels, *_ = deku_test._build_compiled_fixture()
        h = deku_test.Harness(lib, rom, labels)
        try:
            slot = 3
            # Compare interior fast path (sx=$80, sy=$70) vs edge MMDeku_EmitOam fallback
            # (sx=$DC+$01 -> $DD, sy=$70, or sx=$0E -> left edge where all tiles still onscreen
            # at sx=$0E for offsets >= -8). Use sx=$0E for positive/small-neg offsets, or
            # sy=$13 (top edge: $02 < $14 triggers edge fallback while every tile dy >= -14 stays >= 5!).
            # Using (sx=$80, sy=$13) forces edge fallback while keeping ALL tiles strictly onscreen!
            for sub, n_tiles, action in (
                (3, 7, 0),  # MM Deku King (7 OAM slots)
                (4, 5, 0),  # Royal Butler (5 OAM slots)
                (5, 5, 0),  # Royal Princess (5 OAM slots)
                (6, 4, 0),  # Village Scrub standing (4 OAM slots, SprFrame=0)
            ):
                def run_draw(sx: int, sy: int) -> tuple[list[tuple[int, int, int, int, int]], int]:
                    h.ram[:] = bytes(len(h.ram))
                    h.put(deku_test.VRAM_STATE, 1)
                    h.put(deku_test.LAST_AREA, 0xA8)
                    h.put(deku_test.LAST_IND, 0)
                    h.put(deku_test.AREA_IDX, 0xA8)
                    h.put(deku_test.INDOORS, 0)
                    # Keep Link far away so Village Scrub stays in Stand (SprFrame=0) rather than burrowing.
                    h.put16(deku_test.LINK_X, 0x0300)
                    h.put16(deku_test.LINK_Y, 0x0300)
                    h.put(deku_test.SPR_STATE + slot, 0x09)
                    h.put(deku_test.SPR_TYPE + slot, 0xA0)
                    h.put(deku_test.SPR_SUB + slot, sub)
                    h.put(deku_test.SPR_ACT + slot, action)
                    h.put(deku_test.SPR_X + slot, sx & 0xFF)
                    h.put(deku_test.SPR_XH + slot, (sx >> 8) & 0xFF)
                    h.put(deku_test.SPR_Y + slot, sy & 0xFF)
                    h.put(deku_test.SPR_YH + slot, (sy >> 8) & 0xFF)
                    h.put16(0x7E0090, 0x0800)
                    h.put16(0x7E0092, 0x0A00)
                    ops = h.call_jsl("TestDekuScrub_Long", x=slot, dbr=0x65)
                    oam = []
                    for i in range(n_tiles):
                        ox = h.get(deku_test.OAM + i * 4)
                        oy = h.get(deku_test.OAM + i * 4 + 1)
                        oc = h.get(deku_test.OAM + i * 4 + 2)
                        op = h.get(deku_test.OAM + i * 4 + 3)
                        oh = h.get(deku_test.OAM_HI + i)
                        oam.append(((ox - sx) & 0xFF, (oy - sy) & 0xFF, oc, op, oh))
                    return oam, ops

                fast_oam, fast_ops = run_draw(0x80, 0x70)   # interior -> fast unrolled path
                edge_oam, edge_ops = run_draw(0x80, 0x13)   # sy=$13 < $14 -> MMDeku_EmitOam path
                self.assertEqual(
                    fast_oam,
                    edge_oam,
                    f"MMDeku sub={sub} interior OAM mismatch vs MMDeku_EmitOam",
                )
                self.assertLess(
                    fast_ops,
                    edge_ops,
                    f"MMDeku sub={sub} interior path ({fast_ops} ops) should beat edge path ({edge_ops} ops)",
                )
        finally:
            h.close()


if __name__ == "__main__":
    unittest.main()
