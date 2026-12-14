"""D1 saved crystal colour: peg graphics must follow the restored PEGCOLOR (tester F-PEG).

Entering D1 with the saved colour red restored PEGCOLOR = 1 at the entrance, so
$01B8D5 flipped the peg collision, but vanilla only draws colour-0 peg graphics at
load; the first real hit toggled back to 0 and only the switch changed colour.
Now the entrance leaves D1Peg pending = 1, the first switch frame runs
Module07_16 with pending = 2 and D1Peg_FinishFlip skips the attribute flip so the
collision stays as loaded. Runs the compiled cart on the LakeSnes CPU
(OOS_TEST_ROM + OOS_TEST_SYM). The control restores the vanilla bytes at $0297A9:
the finish step then flips the attributes a second time.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_fortress_tingle_and_split_arena import CompiledHarness, ROM_PATH, SYM_PATH, load_symbols  # noqa: E402

PEGCOLOR = 0x7EC172
PENDING = 0x7EDD98
SAVE = 0x7EF075
ATTR = 0x7F2000
FINISH = 0x0297A9  # Module07_16_UpdatePegs_FinishUp
FINISH_END = 0x0297AD
HOOK_PC = 0x0297A9 - 0x028000 + 0x010000  # LoROM $02:97A9
VANILLA = bytes([0x22, 0x2A, 0xC2, 0x01])


class PegRestoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ROM_PATH.is_file() or not SYM_PATH.is_file():
            raise unittest.SkipTest(f"Compiled ROM/symbols missing ({ROM_PATH}, {SYM_PATH})")
        cls.lib = CompiledHarness.get_lib()
        if cls.lib is None:
            raise unittest.SkipTest("LakeSnes CPU library unavailable")
        cls.rom = ROM_PATH.read_bytes()
        cls.symbols = load_symbols(SYM_PATH)

    def harness(self, rom=None):
        h = CompiledHarness(self.lib, rom or self.rom, self.symbols, default_db=0)
        self.addCleanup(h.close)
        return h

    def enter_red(self, h):
        h.put(0x040C, 0x0C)
        h.put(SAVE, 0x08)
        h.call("D1Peg_EntryRestore", db=2, a=0, mf=False, xf=True, long_call=True)

    def test_entrance_marks_graphics_pending_and_keeps_collision(self):
        h = self.harness()
        self.enter_red(h)
        self.assertEqual((h.get(PEGCOLOR), h.get(PENDING)), (1, 1))

    def test_blue_entrance_is_untouched(self):
        h = self.harness()
        h.put(0x040C, 0x0C)
        h.put(SAVE, 0x00)
        h.put(PENDING, 0x55)
        h.call("D1Peg_EntryRestore", db=2, a=0, mf=False, xf=True, long_call=True)
        self.assertEqual((h.get(PEGCOLOR), h.get(PENDING)), (0, 0))

    def test_switch_frame_starts_graphics_refresh_only_in_plain_gameplay_once(self):
        h = self.harness()
        self.enter_red(h)
        h.put(0x10, 0x06)
        h.call("D1Peg_SwitchSync", db=0, long_call=True)
        self.assertEqual((h.get(0x11), h.get(PENDING), h.get(SAVE) & 8), (0, 1, 8), "no refresh during load, saved bit kept")
        h.put(0x10, 0x07)
        h.call("D1Peg_SwitchSync", db=0, long_call=True)
        self.assertEqual((h.get(0x11), h.get(PENDING), h.get(PEGCOLOR)), (0x16, 2, 1))
        h.put(0x11, 0)
        h.call("D1Peg_SwitchSync", db=0, long_call=True)
        self.assertEqual(h.get(0x11), 0, "pending 2 never restarts the upload")

    def run_finish(self, h):
        h.put(0x11, 0x16)
        h.run_until(FINISH, {FINISH_END}, db=2, mf=True, xf=True)

    def test_finish_keeps_attributes_for_the_refresh_but_flips_for_a_hit(self):
        h = self.harness()
        h.put(ATTR, 0x66)
        h.put(PENDING, 2)
        self.run_finish(h)
        self.assertEqual((h.get(ATTR), h.get(PENDING)), (0x66, 0))
        self.run_finish(h)  # a later real hit
        self.assertEqual(h.get(ATTR), 0x67, "real hits still flip")

    def test_control_vanilla_finish_flips_twice(self):
        rom = bytearray(self.rom)
        self.assertNotEqual(bytes(rom[HOOK_PC:HOOK_PC + 4]), VANILLA)
        rom[HOOK_PC:HOOK_PC + 4] = VANILLA
        h = self.harness(bytes(rom))
        h.put(ATTR, 0x66)
        h.put(PENDING, 2)
        self.run_finish(h)
        self.assertEqual(h.get(ATTR), 0x67, "vanilla flips the collision a second time")


if __name__ == "__main__":
    unittest.main()
