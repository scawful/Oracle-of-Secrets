#!/usr/bin/env python3
"""Compiled 65816 CPU unit tests for Overworld/courage_island_gate.asm.

Covers:
  1. Off-screen stair sealing (`(53..54, 9)` outside camera `$E2/$E8`) writes
     `$08AC` directly into `$7E24EA`/`$7E24EC` WITHOUT queuing BG1 VRAM stripes
     (`Overworld_DrawMap16_Persist` / `$14`), preventing 512px VRAM aliasing onto `$AE`/`$AF`.
  2. On-screen stair sealing calls `Overworld_DrawMap16_Persist` for `$08AC`,
     sets `$14 = 1`, and preserves caller DP `$00`, `$02`, `$0C`.
  3. Airborne (`$029E != 0`) or off-plinth Somaria cube `$2C` does not unseal.
  4. Grounded Somaria cube `$2C` on Rune Plinth (`$0ED4..$0EF4`, `$08A4..$08C4`)
     sets `LyraCurrentTailFlags+$06` (`$7EF4C6`) bit `$20`, plays `SFX3.$1B` (`$012F`),
     unseals `(53..54, 9)` back to `$0FAE/$0FAF`, sets `$14=1`, and preserves DP/registers.
  5. Once bit `$20 == 1`, subsequent frames fast-exit without modifying stairs or SRAM.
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

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))
from _lakesnes_cache import Cpu, find_lakesnes, load_lakesnes_lib  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
GATE_ASM = ROOT / "Overworld" / "courage_island_gate.asm"

STUB_DRAW_MAP16_PERSIST = 0x1BC97C


def snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


class GateCpuHarness:
    """Minimal LakeSnes 65816 harness for CourageGate_FrameTick (or tick_label)."""

    tick_label = "CourageGate_FrameTick"

    def __init__(self, lib: C.CDLL, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.persist_calls: list[tuple[int, int]] = []
        self.bad_writes: list[tuple[int, int]] = []

        self._read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self._read(a))
        self._write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self._write(a, v))
        self._idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self._ptr = lib.cpu_init(None, self._read_cb, self._write_cb, self._idle_cb)
        self.cpu = self._ptr.contents
        self.reset()

    def close(self) -> None:
        if self._ptr:
            self.lib.cpu_free(self._ptr)
            self._ptr = None

    def reset(self) -> None:
        self.ram[:] = b"\x00" * len(self.ram)
        self.persist_calls.clear()
        self.bad_writes.clear()

    @staticmethod
    def _ram_offset(addr: int) -> int | None:
        bank = (addr >> 16) & 0xFF
        lo = addr & 0xFFFF
        if bank in (0x7E, 0x7F):
            return addr - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    def _read(self, addr: int) -> int:
        off = self._ram_offset(addr)
        if off is not None:
            return self.ram[off]
        if addr & 0x8000:
            pc = snes_to_pc(addr)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def _write(self, addr: int, val: int) -> None:
        off = self._ram_offset(addr)
        if off is None:
            self.bad_writes.append((addr, val))
            return
        self.ram[off] = val & 0xFF

    def get(self, addr: int) -> int:
        return self._read(addr)

    def get16(self, addr: int) -> int:
        return self.get(addr) | (self.get(addr + 1) << 8)

    def put(self, addr: int, val: int) -> None:
        self._write(addr, val)

    def put16(self, addr: int, val: int) -> None:
        self.put(addr, val & 0xFF)
        self.put(addr + 1, (val >> 8) & 0xFF)

    def call_tick(
        self,
        *,
        db: int = 0x07,
        dp: int = 0x0000,
        a: int = 0x1234,
        x: int = 0x5678,
        y: int = 0x9ABC,
        mf: bool = True,
        xf: bool = True,
        max_steps: int = 4000,
    ) -> None:
        c = self.cpu
        for f in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped", "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
            setattr(c, f, False)
        c.mf, c.xf = mf, xf
        c.a, c.x, c.y = a, x, y
        c.db, c.dp, c.sp = db, dp, 0x01FF
        sp0 = c.sp
        sentinel_bank, sentinel_pc = 0x07, 0x7000
        self.put(sp0, sentinel_bank)
        self.put(sp0 - 1, (sentinel_pc - 1) >> 8)
        self.put(sp0 - 2, (sentinel_pc - 1) & 0xFF)
        c.sp = sp0 - 3

        target = self.labels[self.tick_label] | 0x800000
        c.k = (target >> 16) & 0xFF
        c.pc = target & 0xFFFF
        for _ in range(max_steps):
            pc24 = ((c.k & 0x7F) << 16) | c.pc
            if pc24 == ((sentinel_bank << 16) | sentinel_pc):
                assert c.sp == sp0, f"SP drift: {c.sp:#x} != {sp0:#x}"
                assert not self.bad_writes, f"Unexpected non-WRAM writes: {self.bad_writes}"
                assert (c.db, c.dp) == (db, dp), "DBR/DP not preserved"
                assert (c.mf, c.xf) == (mf, xf), "M/X width flags not preserved"
                assert c.y == (y & (0xFF if xf else 0xFFFF)), "Y clobbered"
                assert c.x == (x & (0xFF if xf else 0xFFFF)), "X clobbered"
                assert c.a == a, f"A/B clobbered: {c.a:#x} != {a:#x}"
                return
            if pc24 == STUB_DRAW_MAP16_PERSIST:
                # Mirror $1BC97C side effects: writes Tile16 to $7E2000+X and clobbers DP $00/$02/$0C
                tile_id = c.a & 0xFFFF
                off = c.x & 0xFFFF
                self.persist_calls.append((off, tile_id))
                self.put16(0x7E2000 + off, tile_id)
                self.put16(0x00, 0xDEAD)
                self.put16(0x02, 0xBEEF)
                self.put16(0x0C, 0xCAFE)
            self.lib.cpu_runOpcode(self._ptr)
        raise AssertionError(f"Instruction limit reached at ${c.k:02X}:{c.pc:04X}")


class CourageIslandGateTests(unittest.TestCase):
    tmpdir: tempfile.TemporaryDirectory[str]
    lib: C.CDLL
    rom: bytes
    labels: dict[str, int]

    @classmethod
    def setUpClass(cls) -> None:
        asar = shutil.which("asar")
        lakesnes = find_lakesnes(root=ROOT)
        if not (asar and lakesnes):
            raise unittest.SkipTest("asar and lakesnes required")
        lib = load_lakesnes_lib(lakesnes=lakesnes, root=ROOT, cpu_cls=Cpu)
        assert lib is not None
        cls.lib = lib

        cls.tmpdir = tempfile.TemporaryDirectory(prefix="oos-courage-gate-")
        tmp = Path(cls.tmpdir.name)
        rom_path = tmp / "fixture.sfc"
        asm_path = tmp / "main.asm"
        sym_path = tmp / "main.sym"
        rom_path.write_bytes(b"\x00" * 0x400000)
        asm_path.write_text(
            f"""lorom
LyraCurrentTailFlags = $7EF4C0
; Overworld/garo_valley_gate.asm is incsrc'd from the gate file (Core/symbols.asm).
Goron_RollState = $7ECF03
Goron_RollDir = $7ECF05
Overworld_DrawMap16_Persist = ${STUB_DRAW_MAP16_PERSIST:06X}
org ${STUB_DRAW_MAP16_PERSIST:06X}
  RTL
incsrc "{GATE_ASM}"
""",
            encoding="utf-8",
        )
        proc = subprocess.run(
            [asar, "--no-title-check", "--fix-checksum=off", f"-I{ROOT}", "--symbols=wla",
             f"--symbols-path={sym_path}", str(asm_path), str(rom_path)],
            cwd=str(ROOT), capture_output=True, text=True,
        )
        assert proc.returncode == 0, proc.stdout + proc.stderr
        cls.rom = rom_path.read_bytes()
        cls.labels = {
            m.group(3): (int(m.group(1), 16) << 16) | int(m.group(2), 16)
            for m in re.finditer(r"(?m)^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", sym_path.read_text())
        }

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "tmpdir"):
            cls.tmpdir.cleanup()

    def _new_courage_harness(self, *, cam_x: int, cam_y: int) -> GateCpuHarness:
        h = GateCpuHarness(self.lib, self.rom, self.labels)
        h.put(0x10, 0x09)
        h.put(0x1B, 0x00)
        h.put(0x11, 0x00)
        h.put(0x14, 0x00)
        h.put16(0x040A, 0x00A6)
        h.put16(0xE2, cam_x)
        h.put16(0xE8, cam_y)
        h.put16(0x7E24EA, 0x0FAE)
        h.put16(0x7E24EC, 0x0FAF)
        h.put(0x7EF4C6, 0x00)
        return h

    def test_offscreen_seal_avoids_vram_stripes_and_preserves_dp(self) -> None:
        # South Wreck Cove camera ($0DE0, $0AD0) -> gate (53..54, 9) at ($0F50, $0890) is off-screen!
        h = self._new_courage_harness(cam_x=0x0DE0, cam_y=0x0AD0)
        try:
            h.put16(0x00, 0x1111)
            h.put16(0x02, 0x2222)
            h.put16(0x0C, 0x3333)
            h.call_tick()
            self.assertEqual(h.persist_calls, [], "Off-screen seal must NOT call DrawMap16_Persist")
            self.assertEqual(h.get(0x14), 0)
            self.assertEqual(h.get16(0x7E24EA), 0x08AC)
            self.assertEqual(h.get16(0x7E24EC), 0x08AC)
            self.assertEqual((h.get16(0x00), h.get16(0x02), h.get16(0x0C)), (0x1111, 0x2222, 0x3333))
        finally:
            h.close()

    def test_onscreen_seal_draws_persisted_tiles_and_preserves_dp(self) -> None:
        # Courtyard camera ($0EC0, $0840) -> gate ($0F50, $0890) is visible!
        h = self._new_courage_harness(cam_x=0x0EC0, cam_y=0x0840)
        try:
            h.put16(0x00, 0x4444)
            h.put16(0x02, 0x5555)
            h.put16(0x0C, 0x6666)
            h.call_tick()
            self.assertEqual(h.persist_calls, [(0x04EA, 0x08AC), (0x04EC, 0x08AC)])
            self.assertEqual(h.get(0x14), 1)
            self.assertEqual((h.get16(0x00), h.get16(0x02), h.get16(0x0C)), (0x4444, 0x5555, 0x6666))
        finally:
            h.close()

    def test_somaria_plinth_rejects_airborne_or_offtarget_and_opens_when_grounded(self) -> None:
        h = self._new_courage_harness(cam_x=0x0EC0, cam_y=0x0840)
        try:
            h.put16(0x7E24EA, 0x08AC)
            h.put16(0x7E24EC, 0x08AC)
            # Slot 2 has airborne Somaria $2C right over plinth -> must NOT solve!
            h.put(0x0C4A + 2, 0x2C)
            h.put(0x0C18 + 2, 0x0E)
            h.put(0x0C04 + 2, 0xE0)
            h.put(0x0C0E + 2, 0x08)
            h.put(0x0BFA + 2, 0xB0)
            h.put(0x029E + 2, 0x08)  # Z > 0 airborne
            h.call_tick()
            self.assertEqual(h.get(0x7EF4C6) & 0x20, 0)
            self.assertEqual(h.get(0x012F), 0x00)

            # Ground it, move slightly outside plinth box ($0ECE < $0ED4) -> still locked!
            h.put(0x029E + 2, 0x00)
            h.put(0x0C04 + 2, 0xCE)
            h.call_tick()
            self.assertEqual(h.get(0x7EF4C6) & 0x20, 0)

            # Place cleanly inside plinth [$0ED4..$0EF4] x [$08A4..$08C4] -> SOLVES!
            h.put(0x0C04 + 2, 0xE0)
            h.put16(0x00, 0x7777)
            h.call_tick()
            self.assertEqual(h.get(0x7EF4C6) & 0x20, 0x20)
            self.assertEqual(h.get(0x012F), 0x1B)
            self.assertEqual(h.persist_calls, [(0x04EA, 0x0FAE), (0x04EC, 0x0FAF)])
            self.assertEqual(h.get16(0x7E24EA), 0x0FAE)
            self.assertEqual(h.get16(0x7E24EC), 0x0FAF)
            self.assertEqual(h.get(0x14), 1)
            self.assertEqual(h.get16(0x00), 0x7777)

            # Subsequent frames when bit $20 == 1 do nothing!
            h.persist_calls.clear()
            h.put(0x14, 0)
            h.put(0x012F, 0)
            h.call_tick(mf=False, xf=False, dp=0x0100)
            self.assertEqual(h.persist_calls, [])
            self.assertEqual(h.get(0x14), 0)
            self.assertEqual(h.get(0x012F), 0)
        finally:
            h.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
