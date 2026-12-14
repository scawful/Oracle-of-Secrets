"""D1 $2B (Slingshot eye room): the tag-$14 shutter stays open after its eye hit.

Tester F-SHUT (v6r2-d1-chest): returning from $3B closed the S8 shutter again and
cost a pellet per trip. RoomTag_PullSwitchDoor ($01C4E7) opens it with
STX $0468 at $01C4F6, which the room-state hooks did not cover. The hook now
routes it through RoomState_OnShuttersOpened and Data/room_state.json lists 0x2B
as shutters_stay_open.

Runs the compiled cartridge on the LakeSnes CPU (OOS_TEST_ROM + OOS_TEST_SYM).
The control restores the vanilla bytes at $01C4F6 in the ROM image: the shutter
then closes again on reload, which is the reported failure.
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_fortress_tingle_and_split_arena import CompiledHarness, ROM_PATH, SYM_PATH, load_symbols  # noqa: E402

ROOM = 0x002B
SHUTTERS = 0x0468
SOLVED_BYTE = 0x7EF413 + (ROOM >> 3)
SOLVED_MASK = 1 << (ROOM & 7)
TAG_PULL_SWITCH = 0x01C4E7
TAG_EXIT = 0x01C505
HOOK_PC = 0x00C4F6  # LoROM $01:C4F6
VANILLA = bytes([0x8E, 0x68, 0x04, 0x9C, 0x8E, 0x06])


class PullSwitchShutterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ROM_PATH.is_file() or not SYM_PATH.is_file():
            raise unittest.SkipTest(f"Compiled ROM/symbols missing ({ROM_PATH}, {SYM_PATH})")
        cls.lib = CompiledHarness.get_lib()
        if cls.lib is None:
            raise unittest.SkipTest("LakeSnes CPU library unavailable")
        cls.rom = ROM_PATH.read_bytes()
        cls.symbols = load_symbols(SYM_PATH)

    def harness(self, rom):
        h = CompiledHarness(self.lib, rom, self.symbols, default_db=0)
        self.addCleanup(h.close)
        return h

    def load_room(self, h, room):
        h.put16(0xA0, room)
        h.put16(0xAE, 0x0014)
        h.call("RoomState_InitShutters", db=0, mf=False, xf=False, long_call=True)

    def eye_hit(self, h):
        h.put(0x0642, 1)
        h.run_until(TAG_PULL_SWITCH, {TAG_EXIT}, db=0)

    def vanilla_rom(self):
        rom = bytearray(self.rom)
        self.assertNotEqual(bytes(rom[HOOK_PC:HOOK_PC + 6]), VANILLA, "hook not present in cart")
        rom[HOOK_PC:HOOK_PC + 6] = VANILLA
        return bytes(rom)

    def test_eye_hit_keeps_shutter_open_on_return(self):
        h = self.harness(self.rom)
        self.load_room(h, ROOM)
        self.assertEqual(h.get16(SHUTTERS), 1)
        self.eye_hit(h)
        self.assertEqual(h.get16(SHUTTERS), 0)
        self.assertEqual(h.get(0x11), 5, "first open still runs the shutter animation")
        self.assertEqual(h.get(SOLVED_BYTE) & SOLVED_MASK, SOLVED_MASK)
        self.load_room(h, ROOM)  # back from $3B
        self.assertEqual(h.get16(SHUTTERS), 0)

    def test_control_vanilla_bytes_reclose(self):
        h = self.harness(self.vanilla_rom())
        self.load_room(h, ROOM)
        self.eye_hit(h)
        self.assertEqual(h.get16(SHUTTERS), 0)
        self.assertEqual(h.get(SOLVED_BYTE) & SOLVED_MASK, 0)
        self.load_room(h, ROOM)
        self.assertEqual(h.get16(SHUTTERS), 1, "vanilla re-closes (the reported bug)")

    def test_neighbor_unaffected(self):
        h = self.harness(self.rom)
        self.load_room(h, 0x002A)
        self.eye_hit(h)
        self.assertEqual(h.get(0x7EF413 + 5) & 0x04, 0)
        self.load_room(h, 0x002A)
        self.assertEqual(h.get16(SHUTTERS), 1)


if __name__ == "__main__":
    unittest.main()
