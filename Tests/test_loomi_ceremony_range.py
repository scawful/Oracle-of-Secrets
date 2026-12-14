"""Exercise both Loomi quest conversations on a compiled private cartridge."""
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_post_b1_progression_and_fixes import FullRomCpu, get_lakesnes_lib, parse_wla_symbols


class LoomiCeremonyRangeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cart = Path(os.environ.get("OOS_COMPILED_ROM", "Roms/oos168x.sfc"))
        if not cart.is_file() or not cart.with_suffix(".sym").is_file():
            raise unittest.SkipTest("Set OOS_COMPILED_ROM to a private Build with symbols")
        cls.rom = cart.read_bytes()
        cls.labels = parse_wla_symbols(cart.with_suffix(".sym"))
        cls.lib = get_lakesnes_lib()
        if not cls.lib:
            raise unittest.SkipTest("LakeSnes CPU unavailable")

    def check_talk(self, room, dx, dy, expected, press=True):
        cpu = FullRomCpu(self.lib, self.rom, self.labels)
        self.addCleanup(cpu.close)
        # Captured B99 actor positions in Rescue Peak and Loomi Temple.
        actor_x, actor_y = (8064, 9824) if room == 0x13F else (4848, 9312)
        elder = room == 0x129
        slot = 3
        cpu.word(0xA0, room)
        cpu.put(0x10, 7)
        cpu.put(0x1B, 1)
        cpu.put(0x7EF484, int(elder))
        cpu.put(0x0E30 + slot, 7 if elder else 0)
        cpu.put(0x0D10 + slot, actor_x & 255)
        cpu.put(0x0D30 + slot, actor_x >> 8)
        cpu.put(0x0D00 + slot, actor_y & 255)
        cpu.put(0x0D20 + slot, actor_y >> 8)
        cpu.word(0x22, actor_x + dx)
        cpu.word(0x20, actor_y + dy)
        cpu.put(0xF6, 0x80 if press else 0)
        cpu.call("SkyLoomi_Interact", x=slot, db=0x32)
        self.assertEqual(cpu.get(0x7FF780), int(expected))
        pc = cpu.get16(0x7FF781) | (cpu.get(0x7FF783) << 16)
        script = "CsScript_Sky129_TempestHarp" if elder else "CsScript_Sky4F_LoomiRescue"
        self.assertEqual(pc, cpu.sym(script) if expected else 0)
        self.assertEqual(cpu.get(0x7ECFF0), 48 if expected else 0)
        self.assertEqual(cpu.get(0x7EF484), int(elder))
        self.assertEqual(cpu.get(0x7EF45D), 0)
        self.assertEqual((cpu.cpu.x, cpu.cpu.db, cpu.cpu.sp), (slot, 0x32, 0x1FF))
        self.assertFalse(cpu.bad_writes)

    def test_4f_landing_and_settled_walk(self):
        for dx in (-288, -252):
            with self.subTest(dx=dx):
                self.check_talk(0x13F, dx, 288, False)

    def test_both_axes_and_existing_talk_radius(self):
        for room in (0x13F, 0x129):
            for dx, dy in ((0, 0), (-33, 33), (33, -33), (-34, 0), (0, 34),
                           (-256, 0), (256, 0), (0, -256), (0, 256)):
                with self.subTest(room=room, dx=dx, dy=dy):
                    self.check_talk(room, dx, dy, max(abs(dx), abs(dy)) < 34)
            with self.subTest(room=room, press=False):
                self.check_talk(room, 0, 0, False, press=False)

    def test_one_time_greetings_use_the_whole_room(self):
        for routine, radius, emote, greeted in (
            ("SkyLoomi_AmbientTick", 40, 2, 0x88),
            ("WindTribe_AmbientTick", 44, 1, 0x80),
        ):
            for dx, dy in ((-288, 288), (256, 0), (0, -256), (radius, 0),
                           (0, -radius), (-radius + 1, radius - 1), (1, -1)):
                with self.subTest(routine=routine, dx=dx, dy=dy):
                    cpu = FullRomCpu(self.lib, self.rom, self.labels)
                    try:
                        slot = 3
                        cpu.put(0x1A, slot)
                        cpu.put(0x0D10 + slot, 0x00)
                        cpu.put(0x0D30 + slot, 0x1F)
                        cpu.put(0x0D00 + slot, 0xFF)
                        cpu.put(0x0D20 + slot, 0x25)
                        cpu.word(0x22, 0x1F00 + dx)
                        cpu.word(0x20, 0x25FF + dy)
                        cpu.call(routine, x=slot, db=0x32)
                        near = max(abs(dx), abs(dy)) < radius
                        self.assertEqual(cpu.get(0x0EB0 + slot), greeted if near else 0)
                        self.assertEqual(cpu.get(0x7FF7A0), emote if near else 0)
                        self.assertEqual(cpu.cpu.x, slot)
                        self.assertFalse(cpu.bad_writes)
                    finally:
                        cpu.close()


if __name__ == "__main__":
    unittest.main()
