#!/usr/bin/env python3
"""Compiled 65816 verification for D4 Room $37 above-water dive-under spike caps.

Exercises the real assembled Bank $50 / Bank $2C / Bank $68 / Bank $69 bytes
under LakeSnes's 65816 CPU core:
  1. D4Room37_SpikeFrameEnd: OAM emission (9 spikes, chr $E8, attr $33, 16x16),
     upward OAM slot scan (in front of diving Link), exact scroll & -1 Y offset,
     edge culling (left/right/top/bottom, negative-X hi-OAM, never Y=$F0),
     fast-exit outside Room $37, and full register/DP preservation.
  2. D4Room37_SpikeNmiUpload: 128 B 4bpp VRAM upload ($5E80 + $5F80),
     NmiArbiter_TrySpend accounting & yield, $4304=$7E / X=$0040 restoration,
     and non-starvation (Nmi_CustomDmaUsed left untouched).
  3. DiveGate_CanSurface (Room $37): unconditional deep-water ($08) & 4-corner
     feet-box spike ($44) resurface guard without triggering Room $44's
     DiveGate_Main via DiveGate_IsRoom.
"""
from __future__ import annotations

import ctypes as C
import os
from pathlib import Path
import re
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))

from _lakesnes_cache import Cpu, find_lakesnes, load_lakesnes_lib  # noqa: E402

# 9 Layer-1 0x00DE spike tile coords in Room $37 (origin $0E00, $0600)
SPIKE_TILES = [
    (28, 30),
    (37, 18),
    (39, 24),
    (34, 27),
    (39, 38),
    (40, 34),
    (36, 34),
    (35, 22),
    (32, 36),
]
SPIKE_WORLD = [(0x0E00 + x * 8, 0x0600 + y * 8) for x, y in SPIKE_TILES]


def _resolve_artifacts() -> tuple[Path | None, Path | None]:
    for rom_key, sym_key in (
        ("OOS_D4_37_ROM", "OOS_D4_37_SYM"),
        ("OOS_D4_PROTO_ROM", "OOS_D4_PROTO_SYM"),
    ):
        r, s = os.environ.get(rom_key), os.environ.get(sym_key)
        if r and s:
            return Path(r), Path(s)
    default_rom = ROOT / "Roms" / "oos168x.sfc"
    default_sym = ROOT / "Roms" / "oos168x.sym"
    if default_rom.is_file() and default_sym.is_file():
        return default_rom, default_sym
    return None, None


def _load_labels(sym_path: Path) -> dict[str, int]:
    labels: dict[str, int] = {}
    for m in re.finditer(r"(?m)^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)$", sym_path.read_text()):
        addr = int(m[1] + m[2], 16)
        name = m[3]
        labels[name] = addr
        if name.startswith("Oracle_"):
            labels.setdefault(name[len("Oracle_"):], addr)
    labels.update(
        {
            name: int(val, 16)
            for name, val in re.findall(
                r"(?m)^(\w+)\s*=\s*\$([0-9A-Fa-f]+)",
                (ROOT / "Core/symbols.asm").read_text(),
            )
        }
    )
    return labels


class RomCpu:
    """Minimal LakeSnes 65816 runner with WRAM + PPU/DMA0 register capture."""

    def __init__(self, lib, rom: bytes, labels: dict[str, int]):
        self.lib = lib
        self.rom = rom
        self.labels = labels
        self.ram = bytearray(0x20000)
        self.io: dict[int, int] = {}
        self.dma_transfers: list[dict[str, int]] = []
        self.bad_writes: list[tuple[int, int]] = []
        self.read_cb = C.CFUNCTYPE(C.c_uint8, C.c_void_p, C.c_uint32)(lambda _, a: self._read(a))
        self.write_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_uint32, C.c_uint8)(lambda _, a, v: self._write(a, v))
        self.idle_cb = C.CFUNCTYPE(None, C.c_void_p, C.c_bool)(lambda *_: None)
        self.p = lib.cpu_init(None, self.read_cb, self.write_cb, self.idle_cb)
        self.cpu = self.p.contents
        for n in ("c", "z", "v", "n", "i", "d", "e", "waiting", "stopped",
                  "irqWanted", "nmiWanted", "intWanted", "resetWanted"):
            setattr(self.cpu, n, False)
        self.cpu.mf = True
        self.cpu.xf = True
        self.cpu.dp = 0
        self.cpu.sp = 0x1FF
        self.cpu.a = self.cpu.x = self.cpu.y = 0
        self.cpu.db = 0x00

    @staticmethod
    def _ram_off(a: int) -> int | None:
        bank = a >> 16
        lo = a & 0xFFFF
        if bank in (0x7E, 0x7F):
            return a - 0x7E0000
        if (bank & 0x7F) < 0x40 and lo < 0x2000:
            return lo
        return None

    @staticmethod
    def _is_io(a: int) -> bool:
        return ((a >> 16) & 0x7F) < 0x40 and (a & 0xFFFF) in (
            0x2115, 0x2116, 0x2117, 0x420B,
            0x4300, 0x4301, 0x4302, 0x4303, 0x4304, 0x4305, 0x4306,
        )

    def _read(self, a: int) -> int:
        off = self._ram_off(a)
        if off is not None:
            return self.ram[off]
        if a & 0x8000:
            pc = ((a >> 16) & 0x7F) * 0x8000 + (a & 0x7FFF)
            return self.rom[pc] if pc < len(self.rom) else 0
        return 0

    def _write(self, a: int, v: int) -> None:
        off = self._ram_off(a)
        if off is not None:
            self.ram[off] = v & 0xFF
            return
        if self._is_io(a):
            reg = a & 0xFFFF
            self.io[reg] = v & 0xFF
            if reg == 0x420B and (v & 0x01):
                self.dma_transfers.append({
                    "vmain": self.io.get(0x2115, 0),
                    "mode": self.io.get(0x4300, 0) | (self.io.get(0x4301, 0) << 8),
                    "vram": self.io.get(0x2116, 0) | (self.io.get(0x2117, 0) << 8),
                    "src": (
                        self.io.get(0x4302, 0)
                        | (self.io.get(0x4303, 0) << 8)
                        | (self.io.get(0x4304, 0) << 16)
                    ),
                    "size": self.io.get(0x4305, 0) | (self.io.get(0x4306, 0) << 8),
                })
            return
        self.bad_writes.append((a, v))

    def wb(self, a: int, v: int) -> None:
        off = self._ram_off(a)
        assert off is not None, f"non-WRAM wb {a:06X}"
        self.ram[off] = v & 0xFF

    def ww(self, a: int, v: int) -> None:
        self.wb(a, v & 0xFF)
        self.wb(a + 1, (v >> 8) & 0xFF)

    def rb(self, a: int) -> int:
        return self._read(a)

    def rw(self, a: int) -> int:
        return self.rb(a) | (self.rb(a + 1) << 8)

    def clear_oam(self) -> None:
        for slot in range(128):
            self.wb(0x0800 + slot * 4 + 0, 0x00)
            self.wb(0x0800 + slot * 4 + 1, 0xF0)
            self.wb(0x0800 + slot * 4 + 2, 0x00)
            self.wb(0x0800 + slot * 4 + 3, 0x00)
            self.wb(0x0A20 + slot, 0x00)

    def visible_oam(self) -> list[tuple[int, int, int, int, int, int]]:
        out = []
        for slot in range(128):
            y = self.rb(0x0800 + slot * 4 + 1)
            if y != 0xF0:
                x = self.rb(0x0800 + slot * 4 + 0)
                chr_id = self.rb(0x0800 + slot * 4 + 2)
                attr = self.rb(0x0800 + slot * 4 + 3)
                hi = self.rb(0x0A20 + slot)
                out.append((slot, x, y, chr_id, attr, hi))
        return out

    def jsl(self, name: str, *, m8: bool = True, x8: bool = True, db: int = 0x00, limit: int = 10000) -> int:
        addr = self.labels[name]
        c = self.cpu
        c.mf = m8
        c.xf = x8
        c.db = db
        c.k = addr >> 16
        c.pc = addr & 0xFFFF
        sp = c.sp
        # RTL pops PC (2B) + PBR (1B) and increments PC by 1 -> lands on $00:7000
        self.wb(sp, 0x00)
        self.wb(sp - 1, 0x6F)
        self.wb(sp - 2, 0xFF)
        c.sp = sp - 3
        for ops in range(1, limit + 1):
            if ((c.k << 16) | c.pc) == 0x007000:
                assert not self.bad_writes, f"{name}: unexpected non-WRAM/IO writes {self.bad_writes}"
                assert c.sp == sp, f"{name}: stack imbalance {c.sp:#x} != {sp:#x}"
                return ops
            self.lib.cpu_runOpcode(self.p)
        raise AssertionError(f"{name}: exceeded {limit} ops at {c.k:02X}:{c.pc:04X}")


class D4Room37SpikesCompiledTests(unittest.TestCase):
    lib = None
    rom: bytes = b""
    labels: dict[str, int] = {}

    @classmethod
    def setUpClass(cls) -> None:
        rom_path, sym_path = _resolve_artifacts()
        if rom_path is None or sym_path is None or not rom_path.is_file() or not sym_path.is_file():
            raise unittest.SkipTest("Set OOS_D4_37_ROM/OOS_D4_37_SYM (or build Roms/oos168x.sfc)")
        lakesnes = find_lakesnes(root=ROOT)
        if not lakesnes or not shutil.which("cc"):
            raise unittest.SkipTest("LakeSnes checkout or C compiler unavailable")
        cls.lib = load_lakesnes_lib(lakesnes=lakesnes, root=ROOT, cpu_cls=Cpu)
        cls.rom = rom_path.read_bytes()
        cls.labels = _load_labels(sym_path)

    def _cpu(self) -> RomCpu:
        return RomCpu(self.lib, self.rom, self.labels)

    @staticmethod
    def _snes_to_pc(addr: int) -> int:
        return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)

    def test_bank50_budget_and_4bpp_art_integrity(self) -> None:
        self.assertLessEqual(self.labels["D4Water_End"], 0x50A000)
        coord_size = self.labels["D4Room37_SpikeCoords_End"] - self.labels["D4Room37_SpikeCoords"]
        self.assertEqual(coord_size, 9 * 4)

        gfx_pc = self._snes_to_pc(self.labels["D4Room37_SpikeGfx"])
        gfx = self.rom[gfx_pc:gfx_pc + 128]
        self.assertEqual(len(gfx), 128)
        used_indices: set[int] = set()
        for tile in range(4):
            t = gfx[tile * 32:(tile + 1) * 32]
            non_zero = 0
            for y in range(8):
                p0, p1 = t[y * 2], t[y * 2 + 1]
                p2, p3 = t[16 + y * 2], t[16 + y * 2 + 1]
                for x in range(8):
                    b = 7 - x
                    idx = ((p0 >> b) & 1) | (((p1 >> b) & 1) << 1) | (((p2 >> b) & 1) << 2) | (((p3 >> b) & 1) << 3)
                    used_indices.add(idx)
                    if idx:
                        non_zero += 1
            self.assertGreater(non_zero, 20, f"Spike tile {tile} unexpectedly sparse")
        self.assertEqual(used_indices, {0, 1, 8, 14, 15})

    def test_frame_end_fast_exits_outside_room37(self) -> None:
        cases = [
            (0, 0x37, 0x00, 0x07, 0x00),  # outdoors
            (1, 0x36, 0x00, 0x07, 0x00),  # adjacent D4 room
            (1, 0x37, 0x01, 0x07, 0x00),  # room $137
            (1, 0x37, 0x00, 0x07, 0x01),  # room transition / scroll
            (1, 0x37, 0x00, 0x0E, 0x01),  # item pause menu
        ]
        for ind, rlo, rhi, mod, sub in cases:
            c = self._cpu()
            c.clear_oam()
            c.wb(0x1B, ind)
            c.wb(0xA0, rlo)
            c.wb(0xA1, rhi)
            c.wb(0x10, mod)
            c.wb(0x11, sub)
            ops = c.jsl("D4Room37_SpikeFrameEnd", m8=True, x8=False, db=0x00)
            self.assertLess(ops, 25, f"Fast exit too slow ({ops} ops) for {(ind, rlo, rhi, mod, sub)}")
            self.assertEqual(c.visible_oam(), [])

    def test_frame_end_draws_all_9_spikes_in_front_of_link_and_preserves_state(self) -> None:
        for mod, sub in ((0x07, 0x00), (0x0E, 0x02)):
            c = self._cpu()
            c.clear_oam()
            # Pre-seed slots 0..1 as occupied and Link at slot 100 ($0190)
            c.wb(0x0801, 0x40)
            c.wb(0x0805, 0x48)
            c.wb(0x0991, 0x60)

            c.wb(0x1B, 0x01)
            c.wb(0xA0, 0x37)
            c.wb(0xA1, 0x00)
            c.wb(0x10, mod)
            c.wb(0x11, sub)
            cam_x, cam_y = 0x0E80, 0x0660
            c.ww(0x011E, cam_x)
            c.ww(0x0122, cam_y)

            # Poison DP $00..$07 and registers to verify full preservation
            for i in range(8):
                c.wb(i, 0xA0 + i)
            c.cpu.a = 0x1234
            c.cpu.x = 0x5678
            c.cpu.y = 0x9ABC

            c.jsl("D4Room37_SpikeFrameEnd", m8=True, x8=False, db=0x7E)

            self.assertEqual(c.cpu.a & 0xFF, 0x34)
            self.assertEqual(c.cpu.x, 0x5678)
            self.assertEqual(c.cpu.y, 0x9ABC)
            self.assertEqual(c.cpu.db, 0x7E)
            self.assertTrue(c.cpu.mf)
            self.assertFalse(c.cpu.xf)
            for i in range(8):
                self.assertEqual(c.rb(i), 0xA0 + i)

            # Spikes should occupy slots 2..10 (strictly before Link at slot 100)
            vis = c.visible_oam()
            spikes = [e for e in vis if e[3] == 0xE8]
            self.assertEqual(len(spikes), 9)
            self.assertEqual([e[0] for e in spikes], list(range(2, 11)))
            for (slot, ox, oy, chr_id, attr, hi), (wx, wy) in zip(spikes, SPIKE_WORLD):
                self.assertEqual(ox, (wx - cam_x) & 0xFF)
                self.assertEqual(oy, (wy - cam_y - 1) & 0xFF)
                self.assertEqual(chr_id, 0xE8)
                self.assertEqual(attr, 0x33)  # prio 3, SP1 (pal 1), Page 1
                self.assertEqual(hi, 0x02)    # 16x16, X >= 0

    def test_frame_end_culling_and_negative_x_hi_oam(self) -> None:
        # Target spike #0 at world ($0EE0, $06F0) and spike #1 at ($0F28, $0690)
        # Case A: sx = -8 ($FFF8 -> visible with hi=$03) for spike #0
        c = self._cpu()
        c.clear_oam()
        c.wb(0x1B, 0x01)
        c.wb(0xA0, 0x37)
        c.wb(0x10, 0x07)
        c.ww(0x011E, 0x0EE8)  # spike #0 sx = -8 ($FFF8)
        c.ww(0x0122, 0x0660)
        c.jsl("D4Room37_SpikeFrameEnd", m8=True, x8=False)
        vis = c.visible_oam()
        s0 = [e for e in vis if e[1] == 0xF8 and e[2] == (0x06F0 - 0x0660 - 1)]
        self.assertEqual(len(s0), 1)
        self.assertEqual(s0[0][5], 0x03)  # 16x16 + negative X bit

        # Case B: sx = -16 ($FFF0 -> culled) for spike #0
        c = self._cpu()
        c.clear_oam()
        c.wb(0x1B, 0x01)
        c.wb(0xA0, 0x37)
        c.wb(0x10, 0x07)
        c.ww(0x011E, 0x0EF0)  # spike #0 sx = -16 ($FFF0)
        c.ww(0x0122, 0x0660)
        c.jsl("D4Room37_SpikeFrameEnd", m8=True, x8=False)
        self.assertEqual(len(c.visible_oam()), 8)

        # Case C: Y boundary on spike #1 ($0690): sy = -15 ($FFF1 visible), sy = -16 ($FFF0 culled),
        # sy = 223 ($00DF visible), sy = 224 ($00E0 culled)
        for cam_y, expect_visible, expect_y in (
            (0x0690 + 14, True, 0xF1),   # sy = 0x690 - 0x69E - 1 = -15 ($FFF1)
            (0x0690 + 15, False, None),  # sy = -16 ($FFF0 -> culled, never emits $F0)
            (0x0690 - 224, True, 0xDF),  # sy = 223 ($00DF)
            (0x0690 - 225, False, None), # sy = 224 ($00E0 -> culled)
        ):
            c = self._cpu()
            c.clear_oam()
            c.wb(0x1B, 0x01)
            c.wb(0xA0, 0x37)
            c.wb(0x10, 0x07)
            c.ww(0x011E, 0x0E80)
            c.ww(0x0122, cam_y)
            c.jsl("D4Room37_SpikeFrameEnd", m8=True, x8=False)
            matches = [e for e in c.visible_oam() if e[1] == (0x0F28 - 0x0E80)]
            if expect_visible:
                self.assertEqual(len(matches), 1, f"cam_y={cam_y:#x}")
                self.assertEqual(matches[0][2], expect_y)
            else:
                self.assertEqual(matches, [], f"cam_y={cam_y:#x} should cull spike #1")

    def test_nmi_upload_dmas_128b_and_honors_arbiter(self) -> None:
        # 1. Fast-exit outside Room $37
        c = self._cpu()
        c.wb(0x1B, 0x01)
        c.wb(0xA0, 0x36)
        c.wb(0x10, 0x07)
        c.cpu.x = 0x0040
        c.jsl("D4Room37_SpikeNmiUpload", m8=True, x8=False, db=0x00)
        self.assertFalse(c.cpu.c)
        self.assertEqual(c.dma_transfers, [])

        # 2. Normal upload inside Room $37 ($07/$00)
        c = self._cpu()
        c.wb(0x1B, 0x01)
        c.wb(0xA0, 0x37)
        c.wb(0xA1, 0x00)
        c.wb(0x10, 0x07)
        c.wb(0x11, 0x00)
        c.wb(self.labels["Slot1_ArbiterActive"], 0x01)
        c.ww(self.labels["VBlank_BudgetRem"], 1000)
        c.ww(self.labels["VBlank_FrameSpent"], 544)
        c.wb(self.labels["Nmi_CustomDmaUsed"], 0x00)
        c.cpu.x = 0x0040

        c.jsl("D4Room37_SpikeNmiUpload", m8=True, x8=False, db=0x00)
        self.assertTrue(c.cpu.c)
        self.assertEqual(c.cpu.x, 0x0040)
        self.assertEqual(c.io[0x4304], 0x7E)
        self.assertEqual(c.rw(self.labels["VBlank_BudgetRem"]), 1000 - 128)
        self.assertEqual(c.rw(self.labels["VBlank_FrameSpent"]), 544 + 128)
        self.assertEqual(c.rb(self.labels["Nmi_CustomDmaUsed"]), 0x00)

        gfx_addr = self.labels["D4Room37_SpikeGfx"]
        self.assertEqual(len(c.dma_transfers), 2)
        self.assertEqual(c.dma_transfers[0], {
            "vmain": 0x80, "mode": 0x1801, "vram": 0x5E80, "src": gfx_addr, "size": 0x40,
        })
        self.assertEqual(c.dma_transfers[1], {
            "vmain": 0x80, "mode": 0x1801, "vram": 0x5F80, "src": gfx_addr + 0x40, "size": 0x40,
        })

        # 3. Yields cleanly when VBlank_BudgetRem < 128 B
        c = self._cpu()
        c.wb(0x1B, 0x01)
        c.wb(0xA0, 0x37)
        c.wb(0x10, 0x07)
        c.wb(self.labels["Slot1_ArbiterActive"], 0x01)
        c.ww(self.labels["VBlank_BudgetRem"], 64)
        c.cpu.x = 0x0040
        c.jsl("D4Room37_SpikeNmiUpload", m8=True, x8=False, db=0x00)
        self.assertFalse(c.cpu.c)
        self.assertEqual(c.dma_transfers, [])

    def test_dive_gate_can_surface_room37_and_isolation(self) -> None:
        # DiveGate_IsRoom must remain FALSE for Room $37 (so CustomTag never runs Room $44's DiveGate_Main)
        c = self._cpu()
        c.wb(0x1B, 0x01)
        c.wb(0xA0, 0x37)
        c.wb(0xA1, 0x00)
        c.wb(0xAE, 0x27)
        c.jsl("DiveGate_IsRoom", m8=True, x8=True, db=0x7E)
        self.assertFalse(c.cpu.c)

        def set_colmapb(cpu: RomCpu, tx: int, ty: int, val: int) -> None:
            cpu.wb(0x7F3000 + ty * 64 + tx, val)

        def probe_room37(lx: int, ly: int, spike_cells: list[tuple[int, int]], fill: int = 0x08) -> bool:
            c = self._cpu()
            c.wb(0x1B, 0x01)
            c.wb(0xA0, 0x37)
            c.wb(0xA1, 0x00)
            c.ww(0x22, lx)
            c.ww(0x20, ly)
            for ty in range(28, 34):
                for tx in range(26, 32):
                    set_colmapb(c, tx, ty, fill)
            for tx, ty in spike_cells:
                set_colmapb(c, tx, ty, 0x44)
            c.cpu.x = 0x42
            c.cpu.y = 0x77
            c.jsl("DiveGate_CanSurface", m8=True, x8=True, db=0x7E)
            self.assertEqual(c.cpu.x & 0xFF, 0x42)
            self.assertEqual(c.cpu.y & 0xFF, 0x77)
            self.assertEqual(c.cpu.db, 0x7E)
            self.assertTrue(c.cpu.mf and c.cpu.xf)
            return bool(c.cpu.c)

        # Open water ($08) around Link at ($0EE0, $06F0): allow
        self.assertTrue(probe_room37(0x0EE0, 0x06F0, []))
        # Directly over spike ($44) at center (+8,+12) -> tile (29, 31): deny
        self.assertFalse(probe_room37(0x0EE0, 0x06F0, [(29, 31)]))
        # Over non-water wall ($02): deny
        self.assertFalse(probe_room37(0x0EE0, 0x06F0, [], fill=0x02))
        # Center is $08 at (29, 31), test each of the 4 feet-box corners individually as $44:
        # Link at lx = 28*8 + 4 = $0EE4, ly = 30*8 = $06F0:
        #   center = (28*8+12, 30*8+12) = tile (29, 31)
        #   TL (+3,+8)  = (28*8+7,  30*8+8)  = tile (28, 31)
        #   TR (+12,+8) = (28*8+16, 30*8+8)  = tile (30, 31)
        #   BL (+3,+15) = (28*8+7,  30*8+15) = tile (28, 31) -> shift ly=+2 so BL/BR hit row 32!
        # Link at lx = 28*8 + 4 ($0EE4), ly = 30*8 + 2 ($06F2):
        #   center (+8,+12) = (29.5, 31.75) -> tile (29, 31)
        #   TL (+3,+8)  = (28.875, 31.25) -> tile (28, 31)
        #   TR (+12,+8) = (30.0,   31.25) -> tile (30, 31)
        #   BL (+3,+15) = (28.875, 32.125)-> tile (28, 32)
        #   BR (+12,+15)= (30.0,   32.125)-> tile (30, 32)
        for corner in ((28, 31), (30, 31), (28, 32), (30, 32)):
            self.assertFalse(
                probe_room37(0x0EE4, 0x06F2, [corner]),
                f"Expected resurface denied when feet-box corner {corner} overlaps $44 spike",
            )

        # Room $44 with tag1=$39 still requires COLMAPB == $08
        c = self._cpu()
        c.wb(0x1B, 0x01)
        c.wb(0xA0, 0x44)
        c.wb(0xAE, 0x39)
        c.ww(0x22, 0x0EE0)
        c.ww(0x20, 0x06F0)
        set_colmapb(c, 29, 31, 0x02)
        c.jsl("DiveGate_CanSurface", m8=True, x8=True, db=0x7E)
        self.assertFalse(c.cpu.c)
        set_colmapb(c, 29, 31, 0x08)
        c.jsl("DiveGate_CanSurface", m8=True, x8=True, db=0x7E)
        self.assertTrue(c.cpu.c)

        # Non-gate room ($36) allows when !RootCurtainOverhead == 0
        c = self._cpu()
        c.wb(0x1B, 0x01)
        c.wb(0xA0, 0x36)
        c.wb(0x7E0ABA, 0x00)
        c.jsl("DiveGate_CanSurface", m8=True, x8=True, db=0x7E)
        self.assertTrue(c.cpu.c)


if __name__ == "__main__":
    unittest.main()
