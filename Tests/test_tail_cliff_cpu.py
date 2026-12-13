#!/usr/bin/env python3
"""Compiled collision checks for Tail maze's walk-through cliff face.

Use OOS_TEST_ROM/OOS_TEST_SYM for a matching build. The cache seed is a tile
contact fixture, not a player route or native image assertion.
"""
import os
from pathlib import Path
import unittest

from test_d3_prison_cpu import CpuMachine, parse_symbols, resolve_sym, get_p, snes_to_pc
from _lakesnes_cache import load_lakesnes_lib


class TailCliffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get("OOS_TEST_ROM"):
            raise unittest.SkipTest("Set OOS_TEST_ROM to an explicit compiled cartridge")
        p = Path(os.environ["OOS_TEST_ROM"])
        cls.rom = p.read_bytes()
        cls.labels = parse_symbols(Path(os.environ.get("OOS_TEST_SYM", str(p.with_suffix(".sym")))))
        cls.lib = load_lakesnes_lib()

    def test_general_reader_map_scope(self):
        # All ordinary Kalyxo screens, including Tail Palace $2F, retain their
        # existing values. Indoor uses of the same characters remain unchanged.
        for area in range(0x40):
            if area == 0x23:  # Wayward owns its own character collision table.
                continue
            for indoor in (0, 1):
                for char in (0x12F, 0x13F):
                    with self.subTest(area=area, indoor=indoor, char=char):
                        m = CpuMachine(self.lib, self.rom, self.labels)
                        try:
                            m.word(0x8A, area)
                            m.put(0x1B, indoor)
                            m.run(resolve_sym(self.labels, "Oracle_SkyTileType"), x=char, p=0x41, db=0x35)
                            expected = 1 if area == 0x2E and not indoor else self.rom[snes_to_pc(0x0E9459) + char]
                            self.assertEqual(m.cpu.a & 0xFF, expected)
                            self.assertEqual(get_p(m.cpu) & 0x41, 0x41)
                            self.assertEqual(m.cpu.sp, 0x1FFF)
                            self.assertFalse(m.bad_writes)
                        finally:
                            m.close()

    def test_hot_reader_actual_cliff_tile_quadrants(self):
        for area in (0x2D, 0x2E, 0x2F, 0x36, 0x3E):
            for indoor in (0, 1):
                for quadrant in range(4):
                    with self.subTest(area=area, indoor=indoor, quadrant=quadrant):
                        m = CpuMachine(self.lib, self.rom, self.labels)
                        try:
                            m.word(0x8A, area)
                            m.put(0x1B, indoor)
                            m.word(0x00, (quadrant // 2) * 8)
                            m.word(0x02, quadrant % 2)
                            m.word(0x070A, 0x3F0)
                            m.word(0x070E, 0x7E)
                            m.word(0x7E2000, 0xA46)
                            m.run(resolve_sym(self.labels, "Overworld_GetTileTypeAtLocation_Fast"), p=0x30, db=0x35)
                            expected = 1 if area == 0x2E and not indoor and quadrant % 2 else 0
                            self.assertEqual(m.cpu.a & 0xFF, expected)
                            self.assertEqual(m.cpu.sp, 0x1FFF)
                            self.assertFalse(m.bad_writes)
                        finally:
                            m.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
