"""Exercise the real menu palette writes and death-iris hooks in a compiled ROM."""
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_shrine_origins import OriginsCpu, _get_lakesnes_lib, _parse_wla_symbols


class GameOverPaletteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rom = os.environ.get("OOS_TEST_ROM")
        sym = os.environ.get("OOS_TEST_SYM")
        if not (rom and sym):
            raise unittest.SkipTest("set OOS_TEST_ROM and OOS_TEST_SYM to a compiled Oracle build")
        cls.rom = Path(rom).read_bytes()
        cls.labels = _parse_wla_symbols(Path(sym))
        cls.lib = _get_lakesnes_lib()
        if not cls.lib:
            raise unittest.SkipTest("LakeSnes CPU library unavailable")

    def setUp(self):
        self.cpu = OriginsCpu(self.lib, self.rom, self.labels)
        self.addCleanup(self.cpu.close)

    def test_items_open_and_refresh_leave_room_palette_intact(self):
        cpu = self.cpu
        for draw in ("Menu_DrawBackground", "DrawYItems", "Menu_DrawSelect", "Menu_DrawItemName"):
            cpu.add_stub(cpu.sym(draw), draw, rts=True)
        for writer in ("Menu_UploadLeft", "Menu_RefreshInventoryScreen"):
            with self.subTest(writer=writer):
                cpu.word(0x7EC500, 0x1234)
                cpu.word(0x7EC540, 0x5678)
                for slot in range(1, 32):
                    cpu.word(0x7EC500 + slot * 2, 0xFFFF)
                cpu.call(writer, long_call=False)
                self.assertEqual(cpu.get16(0x7EC500), 0x1234)
                self.assertEqual(cpu.get16(0x7EC540), 0x5678)
                for slot in range(1, 32):
                    source = cpu.sym("Menu_Palette") + (slot - 1) * 2
                    self.assertEqual(cpu.get16(0x7EC500 + slot * 2), cpu.get16(source))

    def test_first_and_later_iris_frames_clear_backdrop_and_reach_window_code(self):
        cpu = self.cpu
        cpu.add_stub(0x00F28B, "close window")
        cpu.add_stub(0x09F347, "after setup", rts=True)
        cpu.add_stub(0x00F135, "filter background palettes")
        cpu.add_stub(0x00F312, "advance window")
        cpu.put(0x11, 3)
        for entry, calls in ((0x09F343, ["close window", "after setup"]),
                             (0x09F350, ["filter background palettes", "advance window"])):
            with self.subTest(entry=hex(entry)):
                cpu.stub_hits.clear()
                cpu.put(0x15, 0)
                cpu.put(0x9A, 0x7F)
                cpu.word(0x7EC500, 0x7C1F)
                cpu.word(0x7EC540, 0x4B8B)
                cpu.call(entry, long_call=False, limit=128)
                self.assertEqual(cpu.stub_hits, calls)
                self.assertEqual(cpu.get16(0x7EC500), 0)
                self.assertEqual(cpu.get16(0x7EC540), 0x4B8B)
                self.assertEqual(cpu.get(0x9A), 0x5F)
                self.assertGreater(cpu.get(0x15), 0)


if __name__ == "__main__":
    unittest.main()
