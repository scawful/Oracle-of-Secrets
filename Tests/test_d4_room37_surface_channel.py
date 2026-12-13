#!/usr/bin/env python3
"""Compiled check: D4 Room $37 southern channel stays open surface water.

Ticket fix-d4-spillway-surface-1213 (successor of
fix-d4-spillway-surface-313d37a1). The Wave 5 DiveGate_Room37_Tick wrote
sixteen invisible $02 walls on surface map B at x40-41 y52-59 every frame. On
flag-1 Living Water builds that stopped the pre-Mask Flippers swim at local
x336 (cartridge 313d37a1). The room loads deep water $08 there in both inlet
streams and the art shows open water, so the tick must leave map B alone.

Failing example (any cartridge built before the fix, e.g. f02c1bf1 or
313d37a1): after one tick the 16 channel cells read $02, a diver in the
channel is hidden ($4B=$0C) and surfacing there is refused.

Unaffected controls (pass before and after): the ten map A underpass cells
become $00, nothing else in either map changes, a diver under a real $02
surface cell is still hidden, and the nine spike $44 resurface guards and the
non-water deny still hold.

Point it at a cartridge with OOS_D4_37_ROM/OOS_D4_37_SYM (or
OOS_D4_PROTO_ROM/OOS_D4_PROTO_SYM, or the default Roms/oos168x.sfc/.sym).
The routine is assembled on both feature-flag profiles; flag 1 calls it.
Credit: GPT-6.3 Astra (Kate) synthetic finding, afs-context 4e026a32,
dot/engineering/oracle-d4-spillway-20261213 (16 of 4,096 dive probes differ
once the writes are gone; that difference is the intended open-water result).
"""
from __future__ import annotations

import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))

from _lakesnes_cache import Cpu, find_lakesnes, load_lakesnes_lib  # noqa: E402
from test_d4_room37_spikes import (  # noqa: E402
    RomCpu,
    _load_labels,
    _resolve_artifacts,
)

MAP_A = 0x7F2000
MAP_B = 0x7F3000
ORIGIN_X = 0x0E00  # room $37 world origin
ORIGIN_Y = 0x0600
CHANNEL = [(x, y) for y in range(52, 60) for x in (40, 41)]
UNDERPASS = [(x, y) for y in range(54, 59) for x in (40, 41)]
# Loaded native values around the channel (editable cb8424ad, z3ed
# dungeon-tile-types --room 0x37): map B rows 52-59 x34-49 are $08, map A
# rows 54-57 at x40-41 are $00 and row 58 is $04.
SEED_B = 0x08
SEED_A = 0x04


def idx(x: int, y: int) -> int:
    return y * 64 + x


class D4Room37SurfaceChannelTests(unittest.TestCase):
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
        for name in ("DiveGate_Room37_Tick", "DiveGate_CanSurface"):
            if name not in cls.labels:
                raise unittest.SkipTest(f"{name} not in symbols")

    def _room37(self, lx: int, ly: int, *, diving: bool) -> RomCpu:
        c = RomCpu(self.lib, self.rom, self.labels)
        c.wb(0x1B, 0x01)
        c.wb(0xA0, 0x37)
        c.wb(0xA1, 0x00)
        c.ww(0x22, ORIGIN_X + lx)
        c.ww(0x20, ORIGIN_Y + ly)
        c.wb(0x7E0AAB, 0x01 if diving else 0x00)
        c.wb(0x4B, 0x00)
        for y in range(48, 62):
            for x in range(30, 50):
                c.wb(MAP_B + idx(x, y), SEED_B)
                c.wb(MAP_A + idx(x, y), SEED_A)
        return c

    def _tick(self, c: RomCpu) -> None:
        c.cpu.x, c.cpu.y = 0x1234, 0x5678
        c.jsl("DiveGate_Room37_Tick", m8=True, x8=False, db=0x7E)
        self.assertEqual(c.cpu.x, 0x1234)
        self.assertEqual(c.cpu.y, 0x5678)
        self.assertEqual(c.cpu.db, 0x7E)

    def _surface_allowed(self, c: RomCpu) -> bool:
        c.jsl("DiveGate_CanSurface", m8=True, x8=True, db=0x7E)
        return bool(c.cpu.c)

    # ---- failing example before the fix ---------------------------------

    def test_tick_leaves_channel_surface_water(self) -> None:
        c = self._room37(384, 432, diving=False)
        before_a = bytes(c.ram[MAP_A - 0x7E0000: MAP_A - 0x7E0000 + 0x1000])
        before_b = bytes(c.ram[MAP_B - 0x7E0000: MAP_B - 0x7E0000 + 0x1000])
        for _ in range(2):
            self._tick(c)
        walls = [(x, y) for x, y in CHANNEL if c.rb(MAP_B + idx(x, y)) != SEED_B]
        self.assertEqual(walls, [], f"map B channel cells overwritten: {walls}")
        # Control: map B is untouched everywhere, map A changes only the underpass.
        after_b = bytes(c.ram[MAP_B - 0x7E0000: MAP_B - 0x7E0000 + 0x1000])
        self.assertEqual(after_b, before_b)
        after_a = bytes(c.ram[MAP_A - 0x7E0000: MAP_A - 0x7E0000 + 0x1000])
        changed_a = {i for i in range(0x1000) if after_a[i] != before_a[i]}
        self.assertEqual(changed_a, {idx(x, y) for x, y in UNDERPASS})

    def test_diver_visible_and_may_surface_in_channel(self) -> None:
        # Astra's example: local (320,422) -> probe tile (41,54).
        c = self._room37(320, 422, diving=True)
        self._tick(c)
        self.assertEqual(c.rb(0x4B), 0x00, "diver hidden under open channel water")
        self.assertTrue(self._surface_allowed(c), "resurface refused in open channel water")
        # Just beyond the strip: (304,422) -> tile (39,54), same answer.
        c = self._room37(304, 422, diving=True)
        self._tick(c)
        self.assertEqual(c.rb(0x4B), 0x00)
        self.assertTrue(self._surface_allowed(c))

    # ---- unaffected controls ---------------------------------------------

    def test_underpass_cells_open(self) -> None:
        c = self._room37(384, 432, diving=True)
        self._tick(c)
        for x, y in UNDERPASS:
            self.assertEqual(c.rb(MAP_A + idx(x, y)), 0x00, f"underpass ({x},{y})")

    def test_diver_still_hidden_under_real_surface_wall(self) -> None:
        # Outside the strip: (304,422) -> probe tile (39,54).
        c = self._room37(304, 422, diving=True)
        c.wb(MAP_B + idx(39, 54), 0x02)
        self._tick(c)
        self.assertEqual(c.rb(0x4B), 0x0C)
        self.assertFalse(self._surface_allowed(c))
        # Leaving the cover clears the hide flag again.
        c.wb(MAP_B + idx(39, 54), SEED_B)
        self._tick(c)
        self.assertEqual(c.rb(0x4B), 0x00)

    def test_spike_corner_and_surface_hide_flag_not_set_when_not_diving(self) -> None:
        # Spike $44 under a feet-box corner still refuses resurfacing.
        c = self._room37(320, 422, diving=True)
        c.wb(MAP_B + idx(40, 53), 0x44)  # TL corner (+3,+8) -> (40,53)
        self._tick(c)
        self.assertFalse(self._surface_allowed(c))
        # Surface swimmer: tick never hides Link.
        c = self._room37(320, 422, diving=False)
        c.wb(MAP_B + idx(41, 54), 0x02)
        self._tick(c)
        self.assertEqual(c.rb(0x4B), 0x00)


if __name__ == "__main__":
    unittest.main()
