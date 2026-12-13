"""Run compiled Tail collision readers on native Tile16s from the movie approach.

OOS_TEST_ROM and its matching OOS_TEST_SYM select the private cartridge. The
hot reader receives a Map16 contact cache, with the four character definitions
read from the cartridge. These tests exercise collision, not a recorded route.
"""
import os
from pathlib import Path
import sys
import unittest

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from test_d3_prison_cpu import CpuMachine, get_p, parse_symbols, resolve_sym  # noqa: E402


class TailBushCollisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get("OOS_TEST_ROM"):
            raise unittest.SkipTest("Set OOS_TEST_ROM to a compiled cartridge")
        rom_path = Path(os.environ["OOS_TEST_ROM"])
        sym_path = Path(os.environ.get("OOS_TEST_SYM", rom_path.with_suffix(".sym")))
        cls.rom = rom_path.read_bytes()
        cls.labels = parse_symbols(sym_path)
        cls.lib = load_lakesnes_lib()

    def check_general(self, area, char, expected, indoor=0):
        cpu = CpuMachine(self.lib, self.rom, self.labels)
        try:
            cpu.word(0x8A, area)
            cpu.put(0x1B, indoor)
            cpu.run(resolve_sym(self.labels, "Oracle_SkyTileType"), x=char, p=0x41)
            self.assertEqual(cpu.cpu.a & 0xFF, expected)
            self.assertEqual(get_p(cpu.cpu) & 0x41, 0x41)
            self.assertEqual(cpu.cpu.sp, 0x1FFF)
            self.assertFalse(cpu.bad_writes)
        finally:
            cpu.close()

    def check_hot(self, area, tile16, quadrant, char, expected, indoor=0):
        cpu = CpuMachine(self.lib, self.rom, self.labels)
        try:
            cpu.word(0x8A, area)
            cpu.put(0x1B, indoor)
            cpu.word(0x00, (quadrant // 2) * 8)
            cpu.word(0x02, quadrant % 2)
            cpu.word(0x070A, 0x3F0)
            cpu.word(0x070E, 0x7E)
            cpu.word(0x7E2000, tile16)
            cpu.run(resolve_sym(self.labels, "Overworld_GetTileTypeAtLocation_Fast"), p=0x30)
            self.assertEqual(cpu.get16(0x7E0006) & 0x1FF, char)
            self.assertEqual(cpu.cpu.a & 0xFF, expected)
            self.assertEqual(cpu.cpu.sp, 0x1FFF)
            self.assertFalse(cpu.bad_writes)
        finally:
            cpu.close()

    def test_general_bush_scope(self):
        for area, expected in ((0x2F, 2), (0x2E, 8), (0xA8, 8), (0xA9, 8), (0x2D, 2)):
            for indoor in (0, 1):
                with self.subTest(area=area, indoor=indoor):
                    self.check_general(area, 0x153, 2 if indoor else expected, indoor)

    def test_hot_bush_quadrants(self):
        for area, expected in ((0x2F, 2), (0x2E, 8), (0x2D, 2)):
            for quadrant in range(4):
                for indoor in (0, 1):
                    with self.subTest(area=area, quadrant=quadrant, indoor=indoor):
                        self.check_hot(area, 0xA45, quadrant, 0x153, 2 if indoor else expected, indoor)

    def test_genuine_palace_water(self):
        for quadrant, char in enumerate((0x1C0, 0x1C1, 0x1D0, 0x1D1)):
            with self.subTest(quadrant=quadrant):
                self.check_general(0x2F, char, 8)
                self.check_hot(0x2F, 0x2CD, quadrant, char, 8)

    def test_maze_cliff_face_blocks_east(self):
        # Tile16 $0A46 on maze $2E: the west half ($0152) stays walkable, the
        # east cliff face ($013F/$012F) is solid. The old walk-through let
        # normal Link leave the maze east (B95 tester report; AFS
        # B101_TAIL_CLIFF_1211.md). scawful 2026-11-19 (decisions.org, Deku
        # Scrub NPCs item 2): the maze loops east, then back west to Tail
        # Palace. The cliff crossing is a reported shortcut, not that route.
        for quadrant, char in enumerate((0x152, 0x13F, 0x152, 0x12F)):
            expected = 1 if char in (0x12F, 0x13F) else 0
            with self.subTest(reader="general", quadrant=quadrant):
                self.check_general(0x2E, char, expected)
            with self.subTest(reader="hot", quadrant=quadrant):
                self.check_hot(0x2E, 0xA46, quadrant, char, expected)


if __name__ == "__main__":
    unittest.main()
