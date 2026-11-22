#!/usr/bin/env python3
"""Unit tests for Scripts/Proposals/stage_goron_crenel_overworld_20261122.py."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

REPO = Path(__file__).resolve().parents[1]
for _rel in ("Scripts/Proposals", "Scripts/Build", "Scripts/Tools"):
    _p = str(REPO / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import stage_goron_crenel_overworld_20261122 as st  # noqa: E402


class TestGoronCrenelOverworldStaging(unittest.TestCase):
    def test_refuses_protected_write_targets(self) -> None:
        for bad in (
            Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/out"),
            REPO / "Roms" / "out",
            REPO / "DevBuilds" / "out",
            REPO / "Scripts" / "tmp_out",
        ):
            with self.assertRaises(RuntimeError):
                st.validate_safe_write_target(bad)

    def test_rock_meat_spots_and_shrine_entrances_distinct_and_in_bounds(self) -> None:
        for spots in (st.ROCK_MEAT_SPOTS_V1, st.ROCK_MEAT_SPOTS_V2):
            self.assertEqual(len(spots), 5)
            coords = [(s["x"], s["y"]) for s in spots]
            self.assertEqual(len(set(coords)), 5)
            for x, y in coords:
                self.assertTrue(0 <= x < 64 and 0 <= y < 64)
            # Every Rock Meat spot sits in a distinct region (covers all 4 quadrants)
            quads = {(s["x"] // 32, s["y"] // 32) for s in spots}
            self.assertEqual(quads, {(0, 0), (1, 0), (0, 1), (1, 1)})

        # Protected Shrine of Power W->E and B1/F1 elevation order
        b0_map = {label.split()[0]: (x, y) for label, x, y in st.PROTECTED_ENTRANCES_B0}
        self.assertEqual(b0_map["0x0B"], (7, 17))
        self.assertEqual(b0_map["0x09"], (21, 21))
        self.assertEqual(b0_map["0x05"], (29, 4))
        self.assertEqual(b0_map["0x03"], (32, 4))
        self.assertLess(b0_map["0x0B"][0], b0_map["0x09"][0])
        self.assertLess(b0_map["0x09"][0], b0_map["0x05"][0])
        self.assertLess(b0_map["0x05"][0], b0_map["0x03"][0])
        # F1 arches strictly higher (smaller y) than B1 main/west entrances
        self.assertLess(b0_map["0x05"][1], b0_map["0x0B"][1])
        self.assertLess(b0_map["0x03"][1], b0_map["0x09"][1])

    def test_mosaic_rules_match_lane_a_canyon_seams(self) -> None:
        self.assertEqual(st.MOSAIC_STAGE_RULES[0x35][0], 0x01)
        self.assertEqual(st.MOSAIC_STAGE_RULES[0x36][0], 0x02)
        self.assertEqual(st.MOSAIC_STAGE_RULES[0x3D][0], 0x01)
        self.assertEqual(st.MOSAIC_STAGE_RULES[0x3E][0], 0x02)

    def test_npc_clearings_do_not_collide_with_rock_meat(self) -> None:
        b0_npcs = {(n["x"], n["y"]) for n in st.GORON_NPC_CLEARINGS["0xB0"]}
        for spots in (st.ROCK_MEAT_SPOTS_V1, st.ROCK_MEAT_SPOTS_V2):
            rm = {(s["x"], s["y"]) for s in spots}
            self.assertEqual(b0_npcs & rm, set())
        lw_npcs = {(n["x"], n["y"]) for n in st.GORON_NPC_CLEARINGS["0x36"]}
        self.assertIn((16, 34), lw_npcs)  # Mine Foreman
        self.assertIn((47, 44), lw_npcs)  # Garo Watchman

    def test_plan_edits_against_private_copy_if_present(self) -> None:
        base = Path(
            "/Users/scawful/src/hobby/oracle-of-secrets-scratch/"
            "super-swarm-20261122/goron-overworld/base_7338991e.sfc"
        )
        if not base.is_file():
            self.skipTest("Private base ROM copy not present in scratch")
        rom = base.read_bytes()
        for variant in ("v1", "v2"):
            plan = st.plan_edits(rom, variant)
            self.assertGreater(plan["sw_tile_edits"], 300)
            self.assertGreater(plan["lw_tile_edits"], 500)
            # Zero neon-green F83..F86 tiles remain in planned B0 grid
            b0 = plan["new_b0_grid"]
            f83_left = sum(1 for r in b0 for t in r if t in (0xF83, 0xF84, 0xF85, 0xF86))
            self.assertEqual(f83_left, 0)
            # Deku pass on $B1 y=0 lx=12..15 (gx=44..47) preserved as 0x9C1
            for gx in range(44, 48):
                self.assertEqual(b0[0][gx], 0x9C1)


if __name__ == "__main__":
    unittest.main()
