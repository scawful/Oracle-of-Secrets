#!/usr/bin/env python3
"""Unit tests for Scripts/Proposals/stage_lyra_sea_currents_and_islands.py and art packer contracts."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _rel in ("Scripts/Build", "Scripts/Generate", "Scripts/Proposals"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import build_lyra_sea_currents_art as art  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import stage_lyra_sea_currents_and_islands as st  # noqa: E402


class TestStageLyraSeaCurrentsAndIslands(unittest.TestCase):
    def test_assert_safe_output_path_blocks_protected_destinations(self) -> None:
        protected = [
            Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc"),
            Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/Oracle-of-Secrets.yazeproj/rom"),
            Path("/Users/scawful/src/hobby/oracle-of-secrets/DevBuilds/test.sfc"),
            Path("/Users/scawful/src/hobby/oracle-of-secrets/Scripts/foo.sfc"),
            Path("/Users/scawful/src/hobby/oracle-of-secrets/staged.sfc"),
        ]
        for bad in protected:
            with self.subTest(bad=str(bad)):
                with self.assertRaises(ValueError):
                    st.assert_safe_output_path(bad)

        safe = [
            Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/lyra-sea-courage-20261124/staged.sfc"),
            Path("/tmp/test_staged.sfc"),
        ]
        for good in safe:
            st.assert_safe_output_path(good)

    def test_canonical_assets_and_unpinned_new_tile16_ids(self) -> None:
        res = art.check_canonical_assets()
        self.assertTrue(res.get("ok"), res)
        self.assertEqual(res["slot6_cells"], 8)
        self.assertEqual(res["tile16_new"], 8)

        # Ensure NONE of the newly defined Tile16 IDs collide with BANK1B_INTERACTIVE_PINS
        new_tids = set(art.CURRENT_TILE16_IDS) | set(art.ROUGH_TILE16_IDS)
        self.assertEqual(len(new_tids), 8)
        self.assertEqual(st.TARGET_MAPS, (0xA3, 0xA4, 0xA5, 0xA6, 0xA7, 0xAD, 0xAE, 0xAF))
        pinned_b1b = set(ctp.BANK1B_INTERACTIVE_PINS.keys())
        self.assertEqual(new_tids & pinned_b1b, set())

    def test_synthetic_grid_builders_fix_target_seams_and_rocks(self) -> None:
        base32 = [[0x2C3] * 32 for _ in range(32)]
        base32[17][7] = 0x2F9
        base32[25][10] = 0x2F9
        base32[1][4] = 0xC80
        a5 = st._build_map_a5(base32)
        self.assertEqual(a5[1][4], 0x2C3)
        self.assertEqual(a5[7][17], 0x2C3)
        self.assertEqual(a5[25][10], 0x2C3)
        self.assertEqual(a5[10][0], st.CUR_W)
        self.assertEqual(a5[10][15], 0x2C3)  # central Lost Sea channel stays calm for KORL

        a4 = st._build_map_a4(base32)
        self.assertEqual(a4[1][4], 0x2C3)
        self.assertEqual(a4[10][1], st.RGH_W)
        self.assertEqual(a4[10][30], st.CUR_W)
        self.assertEqual(a4[12][10], 0x034)  # Bug-Catch Meadow walkable grass
        self.assertFalse(hasattr(st, "_build_ship_b5_bd"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
