#!/usr/bin/env python3
"""Compiled edge permission checks; native cemetery contact is separate proof."""
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_d3_prison_cpu import CpuMachine, parse_symbols, resolve_sym
from _lakesnes_cache import load_lakesnes_lib


class CemeteryEdgeGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get("OOS_TEST_ROM"):
            raise unittest.SkipTest("Set OOS_TEST_ROM and OOS_TEST_SYM to a matching build")
        path = Path(os.environ["OOS_TEST_ROM"])
        cls.rom = path.read_bytes()
        cls.labels = parse_symbols(Path(os.environ.get("OOS_TEST_SYM", str(path.with_suffix(".sym")))))
        cls.lib = load_lakesnes_lib()

    def guard(self, area, direction, blocked, *, mask=0, intro=False, vanilla=False):
        m = CpuMachine(self.lib, self.rom, self.labels)
        try:
            m.put(0x8A, area)
            m.put(0x700, (area & 0x3F) * 2)
            m.put(0x7EF3C5, 0 if intro else 3)
            m.put(0x2B2, mask)
            m.word(0x22, 0x0F6C)
            m.word(0x20, 0x0200)
            m.word(0xFC2, 0x0F6B)
            m.word(0xFC4, 0x0201)
            m.put(0x27, 0xF0)
            m.put(0x28, 0x10)
            m.add_stub(0x07F439, "vanilla_permission", hook=lambda cpu: setattr(cpu.cpu, "c", vanilla))
            m.run(resolve_sym(self.labels, "SpecialOverworldEdgeGuard"), p=0x30, db=2, x=0x51, y=direction)
            self.assertEqual(bool(m.cpu.c), blocked)
            self.assertEqual((m.cpu.x, m.cpu.y, m.cpu.db, m.cpu.dp, m.cpu.sp), (0x51, direction, 2, 0, 0x1FFF))
            restored = blocked and not vanilla
            self.assertEqual((m.get16(0x22), m.get16(0x20)), (0xF6B, 0x201) if restored else (0xF6C, 0x200))
            self.assertEqual((m.get(0x27), m.get(0x28)), (0, 0) if restored else (0xF0, 0x10))
            self.assertFalse(m.bad_writes)
            self.assertFalse(m.mmio_writes)
        finally:
            m.close()

    def test_only_cemetery_north_is_closed_after_intro(self):
        for area in range(0x40):
            for direction in (0, 2, 4, 6):
                with self.subTest(area=area, direction=direction):
                    self.guard(area, direction, area == 0x0F and direction == 6)

    def test_horse_and_deku_keep_same_boundary_and_return(self):
        for mask in (1, 9):
            self.guard(0x0F, 6, True, mask=mask)
            self.guard(0x0F, 4, False, mask=mask)

    def test_vanilla_refusal_is_preserved(self):
        self.guard(0x0F, 6, True, vanilla=True)
        self.guard(0x17, 4, True, vanilla=True)

    def test_intro_perimeter_is_preserved(self):
        self.guard(0x17, 4, True, intro=True)
        self.guard(0x33, 2, False, intro=True)

    def test_special_world_permissions_are_preserved(self):
        self.guard(0x81, 6, True)
        self.guard(0x81, 4, False)

    def test_reported_route_areas_do_not_grant_unrelated_travel_pins(self):
        # Controlled zero-mask fixtures, not a claim about the tester's save.
        for area, light, special in ((0x0F, 0, 0), (0x07, 0, 0),
                                     (0x81, 0, 1), (0x1E, 0, 0),
                                     (0x38, 0x20, 0)):
            with self.subTest(area=area):
                m = CpuMachine(self.lib, self.rom, self.labels)
                try:
                    m.put(0x40A, area)
                    m.run(resolve_sym(self.labels, "TravelDest_MarkVisited"),
                          p=0x30, db=9,
                          stop_addrs={resolve_sym(self.labels, "CheckIfNight")})
                    self.assertEqual((m.get(0x7EF412), m.get(0x7EF438)), (light, special))
                    self.assertFalse(m.bad_writes)
                    self.assertFalse(m.mmio_writes)
                finally:
                    m.close()


    def test_zora_forecourt_visit_during_ordinary_movement(self):
        for x, y, expected in ((0x0C3F, 0x0890, 0), (3880, 1680, 0x10),
                               (3879, 1608, 0x10), (3893, 1845, 0)):
            with self.subTest(x=x, y=y):
                m = CpuMachine(self.lib, self.rom, self.labels)
                try:
                    m.word(0x40A, 0x001E)
                    m.word(0x10, 0x0009)
                    m.word(0x22, x)
                    m.word(0x20, y)
                    m.run(resolve_sym(self.labels, "Overworld_UseEntrance"),
                          p=0x30, db=0x34,
                          stop_addrs={resolve_sym(self.labels, "Overworld_UseEntrance_terrain")})
                    self.assertEqual(m.get(0x7EF412), expected)
                    self.assertFalse(m.bad_writes)
                    self.assertFalse(m.mmio_writes)
                finally:
                    m.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
