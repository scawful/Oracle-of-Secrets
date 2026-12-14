"""Run the compiled Garrison Owl and song check. Stub only the dialogue response."""
import os
from pathlib import Path
import unittest

from _lakesnes_cache import load_lakesnes_lib
from test_d3_prison_cpu import CpuMachine, parse_symbols, resolve_sym


class GarrisonOwlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get("OOS_TEST_ROM"):
            raise unittest.SkipTest("Set OOS_TEST_ROM to a compiled Oracle ROM")
        path = Path(os.environ["OOS_TEST_ROM"])
        cls.rom = path.read_bytes()
        cls.labels = parse_symbols(Path(os.environ.get("OOS_TEST_SYM", path.with_suffix(".sym"))))
        cls.lib = load_lakesnes_lib()

    def talk(self, *, cell=0x16, songs=0x85, accepted=True, area=0x83, learned=0):
        m = CpuMachine(self.lib, self.rom, self.labels)
        messages = []

        def dialogue(cpu):
            messages.append((cpu.cpu.y << 8) | (cpu.cpu.a & 0xFF))
            cpu.cpu.c = accepted

        try:
            # Native File G, f319531. Both area fields hold the tall parent.
            m.word(0x8A, area)
            m.word(0x040A, area)
            m.word(0x0700, cell)
            m.put(0x7EF34C, 4)
            m.put(0x7EF3B1, songs)
            m.put(0x7EF3B2, learned)
            m.add_stub(resolve_sym(self.labels, "Sprite_ShowSolicitedMessage"), "talk", hook=dialogue)
            m.run(resolve_sym(self.labels, "EonOwl_Garrison_Main"), p=0x30, db=0x37, x=13)
            self.assertEqual(m.cpu.sp, 0x1FFF)
            self.assertFalse(m.mmio_writes or m.bad_writes)
            return messages, m.get(0x7EF3B2), m.get(0x012E)
        finally:
            m.close()

    def test_lower_cell_grants_on_accepted_talk_only(self):
        self.assertEqual(self.talk(), ([0x287], 0xA5, 0x3E))
        self.assertEqual(self.talk(accepted=False), ([0x287], 0, 0))
        self.assertEqual(self.talk(learned=0xA5), ([0x287], 0xA5, 0))

    def test_upper_cell_and_neighbor_refuse(self):
        self.assertEqual(self.talk(cell=0x06), ([], 0, 0))
        self.assertEqual(self.talk(area=0x81), ([], 0, 0))

    def test_missing_song_refuses_even_with_upgraded_ocarina(self):
        self.assertEqual(self.talk(songs=0x81), ([0xE6], 0, 0))

    def test_direct_lower_area_still_works(self):
        self.assertEqual(self.talk(area=0x8B), ([0x287], 0xA5, 0x3E))
