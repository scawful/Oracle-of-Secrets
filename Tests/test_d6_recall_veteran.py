#!/usr/bin/env python3
"""D6 Blast Veteran payoff: the D7/D8 cart-recall posts wake only after his rescue.

Compiled-cartridge CPU test (OOS_TEST_ROM = compiled oos168x.sfc with .sym
beside it). Runs the real D6CartCircuit_Recall on the D7 track $0D post.
Before the rescue (D6CrewFlags bit3 clear) the A press at the post buzzes
(SFX2 $3C) and does not call; after it, the call is made (Link-side state
untouched, no buzz). No emulator session, save state or ROM write.
"""
import sys
import unittest
from pathlib import Path

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from _test_rom import rom_required, selected_rom  # noqa: E402
from d4_compiled_fight_check import Fixture  # noqa: E402
from test_goron_villager_cast import parse_sym  # noqa: E402

CREW = 0x7EF448
VETERAN = 0x08
POST = (0x0F40, 0x1B40)  # D7 track $0D post, world x/y


class D6RecallVeteran(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rom_path = selected_rom()
        if rom_path is None:
            if rom_required():
                raise FileNotFoundError("OOS_TEST_ROM is required")
            raise unittest.SkipTest("set OOS_TEST_ROM to a compiled oos168x.sfc")
        sym_path = rom_path.with_suffix(".sym")
        if not sym_path.is_file():
            raise unittest.SkipTest(f"missing symbols beside the ROM: {sym_path}")
        cls.rom = rom_path.read_bytes()
        cls.labels = parse_sym(sym_path)
        cls.lib = load_lakesnes_lib()

    def press_a_at_post(self, flags):
        f = Fixture(self.lib, self.rom, self.labels)
        self.addCleanup(f.close)
        f.stubs.clear()
        # Enter through the real RoomTag39 handler D6CartCircuit_Main: it sets
        # DBR = code bank (.Docks is read absolute,Y) and preserves X, which
        # Recall/CallSelected clobber. Its D7Chu_Earn tail returns at once
        # with no Bombchu signature in the fixture.
        f.cpu.db = 0x7E
        f.put(0x1B, 1)
        f.word(0xA0, 0xD7)
        f.word(0x048E, 0xD7)
        f.word(0x22, POST[0])
        f.word(0x20, POST[1])
        f.put(0xF6, 0x80)
        for addr in (0xEE, 0x35, 0x5D):
            f.put(addr, 0)
        f.put(f.addr("LinkCarryOrToss"), 0)
        f.put(CREW, flags)
        f.put(0x012E, 0)
        f.put(0x09, 0)
        f.call("D6CartCircuit_Main", x=0)
        # CallSelected's first store is $09=$FF (no visible cart found yet);
        # with no minecart actor in the fixture it stays $FF. A refusal never
        # reaches CallSelected, so the preset $09=0 survives.
        return f.get(0x012E), f.get(0x09)

    def test_before_veteran_post_buzzes_and_does_not_call(self):
        sfx, scratch = self.press_a_at_post(0x07)  # Collapse+Brakeman+Engineer, no Veteran
        self.assertEqual(sfx, 0x3C)
        self.assertNotEqual(scratch, 0xFF, "refused post must not reach CallSelected")

    def test_after_veteran_post_calls_without_buzz(self):
        sfx, scratch = self.press_a_at_post(0x07 | VETERAN)
        self.assertNotEqual(sfx, 0x3C)
        self.assertEqual(scratch, 0xFF, "armed post must reach CallSelected")


if __name__ == "__main__":
    unittest.main()
