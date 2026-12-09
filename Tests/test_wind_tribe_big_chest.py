#!/usr/bin/env python3
"""Wind Tribe Tower big chest opens with no key (scawful 2026-12-09: "Big chest, no key").

Runs the compiled $01:EC19 big chest key hook (Dungeons/keyblock.asm ->
OOSD_BigChestKeyCheck_Long) in LakeSNES on a built cartridge and its WLA .sym:
OOS_COMPILED_ROM (default Roms/oos168x.sfc; the .sym beside it).
Only Wind Tribe Tower rooms outside a dungeon ($040C >= $40) skip the Treasure Key
(Compass) check. Dungeons, other rooms and the menu compass check are unchanged.
lakesnes-indicative pending Mesen confirmation.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
sys.path.insert(0, str(TESTS_DIR))

import test_oosx_stage_a_expansion as oosx  # noqa: E402
import test_post_b1_progression_and_fixes as pb1  # noqa: E402

TOWER_ROOMS = (0x00F7, 0x012E, 0x013B, 0x013F)
OTHER_ROOMS = (0x0129, 0x0130, 0x0000, 0x0104)  # Loomi Temple, neighbours, other non-dungeon rooms


class WindTribeBigChestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        rom = Path(os.environ.get("OOS_COMPILED_ROM") or ROOT / "Roms" / "oos168x.sfc")
        sym = rom.with_suffix(".sym")
        if not rom.is_file() or not sym.is_file():
            raise unittest.SkipTest(f"compiled ROM or .sym missing: {rom}")
        cls.labels = pb1.parse_wla_symbols(sym)
        if "Oracle_OOSD_BigChestKeyCheck_Long" not in cls.labels:
            raise unittest.SkipTest(f"{rom.name} predates OOSD_BigChestKeyCheck_Long; rebuild first")
        cls.lib = pb1.get_lakesnes_lib()
        if not cls.lib:
            raise unittest.SkipTest("LakeSNES C library unavailable")
        cls.rom_bytes = rom.read_bytes()

    def setUp(self) -> None:
        self.c = oosx.SramFullRomCpu(self.lib, self.rom_bytes, self.labels)
        self.c.clear_ram()
        self.c.word(0x7EF364, 0x0000)  # CompassSet1: no Treasure Keys
        self.c.word(0x7EF47B, 0x0000)  # ExtendedDungeonCompass: none

    def tearDown(self) -> None:
        self.c.close()

    def big_chest_unlocked(self, dungeon_id: int, room: int) -> bool:
        c = self.c
        c.put(0x7E040C, dungeon_id)
        c.word(0x7E00A0, room)
        self.assertEqual(c.run_until(0x01EC19, {0x01EC21}, m8=False, x8=False, db=0x01), 0x01EC21)
        return not c.cpu.z

    def test_tower_rooms_open_without_key(self) -> None:
        for room in TOWER_ROOMS:
            self.assertTrue(self.big_chest_unlocked(0xFF, room), f"room ${room:04X} big chest stays locked")

    def test_other_rooms_still_need_the_key(self) -> None:
        for room in OTHER_ROOMS:
            self.assertFalse(self.big_chest_unlocked(0xFF, room), f"room ${room:04X} opened without a key")
        # A dungeon id keeps the Treasure Key check, even with a tower room number.
        self.assertFalse(self.big_chest_unlocked(0x22, 0x012E))
        self.c.word(0x7EF47B, 0x8000)  # ExtendedDungeonCompass: dungeon $20 Treasure Key owned
        self.assertTrue(self.big_chest_unlocked(0x20, 0x0104))

    def test_menu_compass_check_unchanged(self) -> None:
        c = self.c
        c.put(0x7E040C, 0xFF)
        c.word(0x7E00A0, 0x012E)
        c.call(self.labels["Oracle_OOSD_CheckCompass_Long"], m8=False, x8=False, db=0x01, long_call=True)
        self.assertTrue(c.cpu.z, "tower must not report a compass in the menu")


if __name__ == "__main__":
    unittest.main()
