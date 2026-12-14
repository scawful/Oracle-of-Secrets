#!/usr/bin/env python3
"""D6 Lift Engineer payoff: SwitchRam channel 5 (the bridge track) follows his rescue.

Compiled-cartridge CPU test (OOS_TEST_ROM = compiled oos168x.sfc with .sym
beside it). Runs the real Sprite_RotatingTrack_Prep (which JSLs
D6CrewSystems_EngineerChannelSync for subtype 5) and then the real
Sprite_RotatingTrack_Main for a subtype-5 switch track, and reads the frame
the track would draw. Before the rescue (D6CrewFlags bit2 clear) the track
shows its OFF frame; after it, the ON frame. A subtype-4 track (the B2
express channel) must not follow the flag. No emulator session, save state or
ROM write.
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
ENGINEER = 0x04
SWITCH_RAM = 0x7E0240
SPR_SUBTYPE = 0x7E0E30
SPR_ACTION = 0x7E0D80
SPR_FRAME = 0x7E0D90


class D6EngineerChannel(unittest.TestCase):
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

    def fixture(self, flags):
        f = Fixture(self.lib, self.rom, self.labels)
        self.addCleanup(f.close)
        f.stubs.clear()
        f.cpu.db = 0x31
        f.put(CREW, flags)
        for ch in range(8):
            f.put(SWITCH_RAM + ch, 0)
        return f

    def sync(self, flags):
        f = self.fixture(flags)
        f.call("D6CrewSystems_EngineerChannelSync", x=0, long_return=True)
        return [f.get(SWITCH_RAM + ch) for ch in range(8)]

    def track_frame(self, flags, subtype, action=2):
        """Frame of a switch track of the given subtype after the real Prep + Main.

        Sprite_RotatingTrack_Prep (RTL) is the only caller of the sync: it
        JSLs it for subtype 5 before the $11 check. With $11=0 Prep goes on to
        SwitchTrack_ResolveTile, whose tile read (fixture tilemap) may rewrite
        SprAction/SprState, so the action is set after Prep. Action 2
        (top-right -> bottom-right) draws frame 1 when its channel is off and
        frame 2 when it is on.
        """
        f = self.fixture(flags)
        f.put(SPR_SUBTYPE, subtype)
        f.put(0x11, 0)
        f.call("Sprite_RotatingTrack_Prep", x=0, long_return=True)
        f.put(SPR_ACTION, action)
        f.call("Sprite_RotatingTrack_Main", x=0)
        return f.get(SPR_FRAME)

    def test_channel5_off_before_rescue(self):
        self.assertEqual(self.sync(0x0B & ~ENGINEER)[5], 0)  # Collapse+Brakeman+Veteran, no Engineer

    def test_channel5_on_after_rescue(self):
        self.assertEqual(self.sync(0x01 | ENGINEER)[5], 1)

    def test_only_channel5_moves(self):
        ch = self.sync(0x1F)
        self.assertEqual([c for i, c in enumerate(ch) if i != 5], [0] * 7)

    def test_rescue_clears_when_flag_clears(self):
        f = self.fixture(ENGINEER)
        f.call("D6CrewSystems_EngineerChannelSync", x=0, long_return=True)
        self.assertEqual(f.get(SWITCH_RAM + 5), 1)
        f.put(CREW, 0)
        f.call("D6CrewSystems_EngineerChannelSync", x=0, long_return=True)
        self.assertEqual(f.get(SWITCH_RAM + 5), 0)

    def test_bridge_track_turns_after_rescue(self):
        before = self.track_frame(0x01, 5)
        after = self.track_frame(0x01 | ENGINEER, 5)
        self.assertEqual(before, 1)
        self.assertEqual(after, 2)

    def test_b2_channel4_track_ignores_engineer(self):
        self.assertEqual(self.track_frame(0x01, 4), self.track_frame(0x01 | ENGINEER, 4))


if __name__ == "__main__":
    unittest.main()
