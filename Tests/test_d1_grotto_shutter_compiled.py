"""Exercise the compiled Mushroom Grotto return shutter on the 65816 CPU."""

import unittest

from test_fortress_tingle_and_split_arena import CompiledHarness, ROM_PATH, SYM_PATH, load_symbols


GROTTO = 0x006A
SHUTTERS = 0x0468
SOLVED_BYTE = 0x7EF420
SOLVED_MASK = 0x04
SW_TAG_ENTRY = 0x01C43E
INTRAROOM_SHUTTER_CHECK = 0x0289F3
INTRAROOM_RETURN = 0x028A05


class GrottoReturnShutterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ROM_PATH.is_file() or not SYM_PATH.is_file():
            raise unittest.SkipTest(f"Compiled ROM/symbols missing ({ROM_PATH}, {SYM_PATH})")
        cls.lib = CompiledHarness.get_lib()
        if cls.lib is None:
            raise unittest.SkipTest("LakeSnes CPU library unavailable")
        cls.rom = ROM_PATH.read_bytes()
        cls.symbols = load_symbols(SYM_PATH)
        cls.symbols["D1_SouthWestTrigger"] = SW_TAG_ENTRY

    def setUp(self):
        self.cpu = CompiledHarness(self.lib, self.rom, self.symbols, default_db=0)
        self.addCleanup(self.cpu.close)

    def load_room(self, room, tag):
        self.cpu.put16(0xA0, room)
        self.cpu.put16(0xAE, tag)
        self.cpu.call("RoomState_InitShutters", db=0, x=0x9ABC, mf=False, xf=False, long_call=True)
        self.assertEqual((self.cpu.cpu.sp, self.cpu.cpu.x, self.cpu.cpu.db), (0x01FF, 0x9ABC, 0))
        self.assertFalse(self.cpu.cpu.mf)
        self.assertFalse(self.cpu.cpu.xf)

    def cross_quadrant(self):
        self.cpu.run_until(INTRAROOM_SHUTTER_CHECK, {INTRAROOM_RETURN}, db=2, x=0x84)
        self.assertEqual((self.cpu.cpu.sp, self.cpu.cpu.x, self.cpu.cpu.db), (0x01FF, 0x84, 2))
        self.assertTrue(self.cpu.cpu.mf)
        self.assertTrue(self.cpu.cpu.xf)

    def test_southwest_clear_keeps_n6_open_both_ways_and_after_reload(self):
        h = self.cpu
        h.put(SOLVED_BYTE, 0xA1)  # Nearby rooms' bits in the same byte.
        self.load_room(GROTTO, 0x03)
        self.assertEqual(h.get16(SHUTTERS), 1)
        h.put(0x23, 0x10)  # West half.
        h.put(0x21, 0x20)  # Clear in the north must not open N6 for the first time.
        h.call("D1_SouthWestTrigger", db=0)
        self.assertEqual(h.get16(SHUTTERS), 1)
        self.assertEqual(h.get(SOLVED_BYTE), 0xA1)

        h.put(0x21, 0x21)
        h.put16(0xE2, 0x1000)
        h.put16(0xE8, 0x2100)
        h.put(0x0DD0, 9)
        h.put(0x0D10, 0x70)
        h.put(0x0D30, 0x10)
        h.put(0x0D00, 0x60)
        h.put(0x0D20, 0x21)
        h.call("D1_SouthWestTrigger", db=0)
        self.assertEqual(h.get16(SHUTTERS), 1, "Live southwest enemy still gates the shutter")
        self.assertEqual(h.get(SOLVED_BYTE), 0xA1)

        h.put(0x0DD0, 0)
        h.call("D1_SouthWestTrigger", db=0)
        self.assertEqual(h.get16(SHUTTERS), 0)
        self.assertEqual(h.get(0x11), 5, "First legitimate open still runs the shutter animation")
        for quadrant in (0x20, 0x21):
            h.put(0x21, quadrant)
            h.put(0x11, 0)
            self.cross_quadrant()
            self.assertEqual((h.get16(SHUTTERS), h.get(0x11)), (0, 0))

        self.assertEqual(h.get(SOLVED_BYTE), 0xA1 | SOLVED_MASK)
        self.load_room(GROTTO, 0x03)
        self.assertEqual(h.get(0xAE), 0x03, "Solved loads retain the tag for later mode checks")
        self.assertEqual(h.get16(SHUTTERS), 0)
        h.put16(0x1980, 0x001E)  # N2 Big Key door occupies slot 0.
        h.put16(0x1982, 0x0018)  # N6 double-sided shutter occupies slot 1.
        h.put16(0x068C, 0x0F00)
        h.call("RoomState_FlagSolvedShutter", db=0, mf=False, xf=False, long_call=True)
        self.assertEqual(h.get16(0x068C), 0x0F00, "Solved N6 never credits the Big Key door")
        h.call("RoomState_FlagSolvedShutter", db=0, x=2, y=2, mf=False, xf=False, long_call=True)
        self.assertEqual(h.get16(0x068C), 0x4F00)
        h.put(0x11, 0)
        h.run_until(0x028BCA, {0x028BD0, 0x028BD7}, db=2)
        self.assertEqual((h.get16(SHUTTERS), h.get(0x11)), (0, 0))

    def test_eye_and_neighbor_retain_their_original_close(self):
        h = self.cpu
        h.put(SOLVED_BYTE, SOLVED_MASK | 0x02)  # Also set the $69 bit.
        for room, tag in ((GROTTO, 0x14), (0x0069, 0x03)):
            with self.subTest(room=room, tag=tag):
                self.load_room(room, tag)
                self.assertEqual((h.get16(SHUTTERS), h.get(0xAE)), (1, tag))
                h.call("RoomState_OnShuttersOpened", db=0, mf=False, xf=False, long_call=True)
                self.assertEqual(h.get16(SHUTTERS), 0)
                self.cross_quadrant()
                self.assertEqual(h.get16(SHUTTERS), 1)
                self.assertEqual(h.get(SOLVED_BYTE), SOLVED_MASK | 0x02)

    def test_grotto_star_floor_keeps_its_existing_mode(self):
        h = self.cpu
        h.put(0x7EF41C, 0x08)  # Existing room $4B solved bit.
        self.load_room(0x004B, 0x21)
        self.assertEqual((h.get16(SHUTTERS), h.get(0xAE)), (0, 0))
