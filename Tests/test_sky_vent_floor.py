"""Execute the Wind Tribe floor hook and vanilla banner store on a private Build."""
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_oosx_stage_a_expansion import SramFullRomCpu
from test_post_b1_progression_and_fixes import get_lakesnes_lib


class WindTribeFloorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rom = Path(os.environ.get("OOS_COMPILED_ROM", "Roms/oos168x.sfc"))
        if not rom.is_file():
            raise unittest.SkipTest("Set OOS_COMPILED_ROM to the private Wind Tribe Build")
        cls.rom = rom.read_bytes()
        cls.lib = get_lakesnes_lib()
        if not cls.lib:
            raise unittest.SkipTest("LakeSnes CPU unavailable")

    def check_landing(self, room, floor_before, pending, floor_after, hera=False):
        cpu = SramFullRomCpu(self.lib, self.rom, {})
        self.addCleanup(cpu.close)
        cpu.word(0xA0, room)
        cpu.word(0xA4, 0xAB00 | floor_before)
        cpu.put(0x7F5FB3, 0x20 | (4 if pending else 0))
        # $02:8EC3 calls the production hook. Stop after the vanilla banner
        # store or at the Hera branch that skips the ordinary floor banner.
        stop = cpu.run_until(0x028EC3, {0x028ECE, 0x028ED8},
                             a=room & 0xFF, db=2, x=0x16, y=0x24)
        self.assertEqual(stop, 0x028ED8 if hera else 0x028ECE)
        self.assertEqual(cpu.get16(0xA4), 0xAB00 | floor_after)
        self.assertEqual(cpu.get(0x04A0), int(not hera))
        self.assertEqual(cpu.get(0x7F5FB3), 0x20 | (4 if pending else 0))
        self.assertEqual((cpu.cpu.x, cpu.cpu.y, cpu.cpu.sp), (0x16, 0x24, 0x1FF))
        self.assertTrue(cpu.cpu.mf and cpu.cpu.xf)
        self.assertFalse(cpu.bad_writes)
        if not hera:
            # Run the game's own HUD drawing routine through its RTL.
            cpu.call(0x0AFD0C, db=2)
            tile_offset = floor_after * 2
            upper = int.from_bytes(self.rom[0x57CE0 + tile_offset:0x57CE2 + tile_offset], "little")
            lower = int.from_bytes(self.rom[0x57CF6 + tile_offset:0x57CF8 + tile_offset], "little")
            self.assertEqual((cpu.get16(0x7EC7DE), cpu.get16(0x7EC81E)), (upper, lower))
            self.assertEqual((cpu.get16(0x7EC7E0), cpu.get16(0x7EC820)), (0x250F, 0x251F))

    def test_all_four_vent_routes(self):
        # HUD floor zero is 1F. Include the 4F backtrack as well as the shortcut.
        for room, before, after in ((0x13B, 1, 2), (0x13F, 2, 3),
                                    (0x13B, 3, 2), (0x0F7, 3, 0)):
            with self.subTest(room=room, before=before):
                self.check_landing(room, before, True, after)

    def test_recover_from_drift_at_the_lobby_return(self):
        self.check_landing(0x0F7, 7, True, 0)

    def test_ordinary_fall_and_other_room_with_same_low_byte(self):
        self.check_landing(0x0F7, 3, False, 2)
        self.check_landing(0x1F7, 3, True, 4)
        self.check_landing(0x03B, 3, True, 4)
        self.check_landing(0x03F, 3, True, 4)

    def test_hera_fairy_bypass(self):
        self.check_landing(0x0A7, 2, False, 2, hera=True)


if __name__ == "__main__":
    unittest.main()
