#!/usr/bin/env python3
"""Compiled 65816 CPU checks for D-24 Aqueduct ($038) Deku swim-stair water entry."""
from __future__ import annotations
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_d3_prison_cpu import CpuMachine, parse_symbols, resolve_sym
from _lakesnes_cache import load_lakesnes_lib


class DekuAqueductSwimStairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get("OOS_TEST_ROM"):
            raise unittest.SkipTest("Set OOS_TEST_ROM and OOS_TEST_SYM to a matching build")
        path = Path(os.environ["OOS_TEST_ROM"])
        cls.rom = path.read_bytes()
        cls.labels = parse_symbols(Path(os.environ.get("OOS_TEST_SYM", str(path.with_suffix(".sym")))))
        cls.lib = load_lakesnes_lib()

    def _run_deep_water(
        self,
        *,
        room: int = 0x0038,
        mask: int = 1,
        indoors: int = 1,
        layer: int = 0,
        tile_offset: int = 0x0420,
        center_tile: int = 0x08,
        ladder_delta: int | None = None,
    ) -> tuple[int, bool]:
        m = CpuMachine(self.lib, self.rom, self.labels)
        hop_called = [False]
        try:
            m.word(0xA0, room)
            m.put(0x02B2, mask)
            m.put(0x1B, indoors)
            m.put(0xEE, layer)
            m.word(0xBD, tile_offset)
            m.put(0x5D, 0x00)
            m.word(0x0A, 0x0004)
            m.word(0x0341, 0x0000)
            m.put(0x7F3000 + tile_offset, center_tile)
            if ladder_delta is not None:
                m.put(0x7F3000 + tile_offset + ladder_delta, 0x0A)

            def _stub_hop(cpu):
                hop_called[0] = True
                cpu.cpu.c = True

            hop_addr = resolve_sym(self.labels, "DekuWater_CheckHopSuppress") & 0x7FFFFF
            m.add_stub(hop_addr, "DekuWater_CheckHopSuppress", hook=_stub_hop)
            m.add_stub(hop_addr | 0x800000, "DekuWater_CheckHopSuppress_fast", hook=_stub_hop)
            m.run(
                resolve_sym(self.labels, "DekuHover_TileBehavior_DeepWater"),
                p=0x00,  # M=16, X=16
                db=0x07,
                x=0x1234,
                y=0x5678,
            )
            self.assertEqual((m.cpu.x, m.cpu.y, m.cpu.mf, m.cpu.xf), (0x1234, 0x5678, False, False))
            self.assertFalse(m.bad_writes)
            self.assertFalse(m.mmio_writes)
            return m.get16(0x0341), hop_called[0]
        finally:
            m.close()

    def test_swim_stair_strip_preserves_water_entry_across_two_row_offsets(self):
        for delta in (-0x40, -0x80, 0x40, 0x80):
            with self.subTest(ladder_delta=delta):
                deep_flag, hop_called = self._run_deep_water(ladder_delta=delta)
                self.assertEqual(deep_flag, 0x0004)
                self.assertFalse(hop_called)

    def test_ordinary_038_water_keeps_deku_skip(self):
        deep_flag, hop_called = self._run_deep_water(ladder_delta=None)
        self.assertEqual(deep_flag, 0x0000)
        self.assertTrue(hop_called)
        # Ladder 3 rows away is outside the swim-stair strip
        deep_flag, hop_called = self._run_deep_water(ladder_delta=0xC0)
        self.assertEqual(deep_flag, 0x0000)
        self.assertTrue(hop_called)

    def test_non_matching_room_mask_layer_or_overworld_stays_ordinary(self):
        for name, kw in (
            ("other_room", dict(room=0x0037, ladder_delta=-0x40)),
            ("non_deku", dict(mask=0, ladder_delta=-0x40)),
            ("lower_layer", dict(layer=1, ladder_delta=-0x40)),
            ("overworld", dict(indoors=0, ladder_delta=-0x40)),
            ("non_08_tile", dict(center_tile=0x09, ladder_delta=-0x40)),
        ):
            with self.subTest(case=name):
                deep_flag, hop_called = self._run_deep_water(**kw)
                self.assertEqual(deep_flag, 0x0000)
                self.assertTrue(hop_called)

    def test_top_and_bottom_row_bounds_do_not_underflow_or_overflow(self):
        # Row 0 (offset < 0x40) with south ladder
        deep_flag, hop_called = self._run_deep_water(tile_offset=0x0010, ladder_delta=0x40)
        self.assertEqual(deep_flag, 0x0004)
        self.assertFalse(hop_called)
        # Row 63 (offset >= 0xFC0) with north ladder
        deep_flag, hop_called = self._run_deep_water(tile_offset=0x0FD0, ladder_delta=-0x40)
        self.assertEqual(deep_flag, 0x0004)
        self.assertFalse(hop_called)


if __name__ == "__main__":
    unittest.main(verbosity=2)
