#!/usr/bin/env python3
"""Compiled special-entrance dispatch checks; tile reads are controlled fixtures.

Run with OOS_TEST_ROM and OOS_TEST_SYM pointing at one matching compiled build.
This proves dispatch behavior, not the player's route to the reported stairs.
"""
import os
from pathlib import Path
import unittest

from test_d3_prison_cpu import CpuMachine, parse_symbols, resolve_sym
from _lakesnes_cache import load_lakesnes_lib


class KorokStairTriggerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rom = os.environ.get("OOS_TEST_ROM")
        if not rom:
            raise unittest.SkipTest("Set OOS_TEST_ROM to an explicit compiled cartridge")
        path = Path(rom)
        cls.rom = path.read_bytes()
        cls.labels = parse_symbols(Path(os.environ.get("OOS_TEST_SYM", str(path.with_suffix(".sym")))))
        cls.lib = load_lakesnes_lib()

    def dispatch(self, area, tile, expected_exit=None, expected_map=None):
        m = CpuMachine(self.lib, self.rom, self.labels)
        try:
            m.put(0x10, 0x09)
            m.word(0x8A, area)
            m.word(0xA0, 0x1234)
            # Exercise the original compiled dispatcher with an explicit semantic
            # tile. Neither the map layout nor the semantic reader is under test.
            m.add_stub(0x0EDE9A, "GetMap16Tile", rts=True)
            semantic = resolve_sym(self.labels, "Lyra_SemanticEntrance0") | 0x800000
            m.add_stub(semantic, "semantic_tile", hook=lambda cpu: setattr(cpu.cpu, "a", tile))
            m.run(0x0EDE49, p=0x30, db=0x0E)
            if expected_exit is None:
                self.assertEqual((m.get(0x10), m.get(0x11), m.get16(0xA0)), (9, 0, 0x1234))
            else:
                self.assertEqual((m.get(0x10), m.get(0x11), m.get16(0xA0)), (0x0B, 0x17, expected_exit))
                self.assertEqual(m.get(0x67), 8)
            self.assertFalse(m.bad_writes)
            self.assertFalse(m.mmio_writes)
            self.assertEqual(m.cpu.sp, 0x1FFF)
            if expected_map is not None:
                # Feed the dispatcher's actual $A0 through the compiled exit
                # loader. Adjacent room IDs can lead to the same overworld.
                stop, _ = m.run(0x02E4A3, p=0x30, db=0x02, long_return=False,
                                stop_addrs={0x02E58A, 0x02E4CE})
                self.assertEqual(stop, 0x02E58A)  # expanded exit, no cached fallback
                self.assertEqual((m.get16(0x8A), m.get16(0x040A)), (expected_map, expected_map))
                self.assertFalse(m.bad_writes)
                self.assertFalse(m.mmio_writes)
        finally:
            m.close()

    def test_korok_stairs_do_not_enter_vanilla_triforce(self):
        self.dispatch(0x81, 0xB9)

    def test_korok_ordinary_tile_does_not_enter(self):
        self.dispatch(0x81, 0x152)

    def test_stair_tile_on_other_maps_does_not_enter(self):
        for area in (0, 0x17, 0x2E, 0x2F, 0x80, 0x82):
            with self.subTest(area=area):
                self.dispatch(area, 0xB9)

    def test_maku_arch_still_enters(self):
        tile = int.from_bytes(self.rom[0x75E29:0x75E2B], "little")
        self.dispatch(0x2A, tile, 0x180, 0x80)

    def test_korok_tree_still_enters(self):
        tile = int.from_bytes(self.rom[0x75E29:0x75E2B], "little")
        self.dispatch(0x17, tile, 0x182, 0x81)

    def test_cemetery_water_does_not_enter_legacy_zora_falls(self):
        self.dispatch(0x0F, 0xAD)

    def test_legacy_water_tile_on_other_maps_does_not_enter(self):
        for area in (0x07, 0x17, 0x1E, 0x2A, 0x81, 0x82):
            with self.subTest(area=area):
                self.dispatch(area, 0xAD)

    def test_korok_return_trigger_still_leaves(self):
        m = CpuMachine(self.lib, self.rom, self.labels)
        try:
            m.put(0x10, 9)
            m.word(0x8A, 0x81)
            m.add_stub(0x0EDE9A, "GetMap16Tile", rts=True)
            semantic = resolve_sym(self.labels, "Lyra_SemanticEntrance0") | 0x800000
            m.add_stub(semantic, "semantic_tile", hook=lambda cpu: setattr(cpu.cpu, "a", 0xAD))
            m.run(0x0EDEE3, p=0x30, db=0x0E)
            self.assertEqual((m.get(0x10), m.get(0x11), m.get(0x67)), (9, 0x24, 4))
            self.assertEqual(m.cpu.sp, 0x1FFF)
            self.assertFalse(m.bad_writes)
        finally:
            m.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
