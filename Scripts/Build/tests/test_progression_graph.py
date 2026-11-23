#!/usr/bin/env python3
"""Unit tests for Data/graphs/progression_graph.json and Scripts/Build/check_progression_graph.py."""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

BUILD_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BUILD_DIR.parents[1]
if str(BUILD_DIR) not in sys.path:
    sys.path.insert(0, str(BUILD_DIR))

import check_progression_graph as pg


class ProgressionGraphTests(unittest.TestCase):
    def setUp(self) -> None:
        self.graph_path = REPO_ROOT / "Data/graphs/progression_graph.json"
        self.graph = json.loads(self.graph_path.read_text(encoding="utf-8"))

    def test_repo_progression_graph_validates_cleanly(self) -> None:
        report = pg.validate_progression_graph(REPO_ROOT, self.graph_path)
        self.assertTrue(report["ok"], report["findings"])
        self.assertEqual(report["error_count"], 0)
        self.assertTrue(all(report["asm_verified"].values()), report["asm_verified"])

    def test_d4_hookshot_not_yet_owned_and_aliases(self) -> None:
        q_d4 = pg.query_dungeon_item(self.graph, "D4_zora_temple", "hookshot")
        self.assertTrue(q_d4["found"])
        self.assertEqual(q_d4["status"], "not_yet_owned")
        self.assertFalse(q_d4["available_on_entry"])
        self.assertTrue(q_d4["acquired_inside"])

        q_alias = pg.query_dungeon_item(self.graph, "d4", "Hookshot")
        self.assertEqual(q_alias["dungeon"], "D4_zora_temple")
        self.assertEqual(q_alias["status"], "not_yet_owned")

        q_d5 = pg.query_dungeon_item(self.graph, "D5", "fire_rod")
        self.assertEqual(q_d5["dungeon"], "D5_glacia_estate")
        self.assertEqual(q_d5["status"], "not_yet_owned")
        self.assertFalse(q_d5["available_on_entry"])
        self.assertTrue(q_d5["acquired_inside"])

        q_d6 = pg.query_dungeon_item(self.graph, "D6", "hammer")
        self.assertEqual(q_d6["dungeon"], "D6_goron_mines")
        self.assertEqual(q_d6["status"], "not_yet_owned")
        self.assertFalse(q_d6["available_on_entry"])
        self.assertTrue(q_d6["acquired_inside"])

    def test_detects_crystal_bit_and_intro_map_mismatch(self) -> None:
        mutated = copy.deepcopy(self.graph)
        mutated["dungeon_item_timeline"]["D4_zora_temple"]["crystal_bit"] = "0x99"
        mutated["phase0_invariants"]["allowed_intro_maps"] = ["0x23"]
        mutated["dungeon_item_timeline"]["D4_zora_temple"]["not_yet_owned"] = []

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad_graph.json"
            p.write_text(json.dumps(mutated), encoding="utf-8")
            report = pg.validate_progression_graph(REPO_ROOT, p)

        codes = {f["code"] for f in report["findings"]}
        self.assertFalse(report["ok"])
        self.assertIn("CRYSTAL_BIT_MISMATCH", codes)
        self.assertIn("PHASE0_MAP_MISMATCH", codes)
        self.assertIn("D4_HOOKSHOT_TIMELINE", codes)

    def test_linked_region_pair_volcanic_abyss_to_glacia(self) -> None:
        pairs = {p["id"]: p for p in self.graph["linked_region_pairs"]}
        self.assertIn("volcanic_abyss_snowpeak_glacia", pairs)
        link = pairs["volcanic_abyss_snowpeak_glacia"]
        self.assertEqual(link["from_maps"], ["0x47", "0x4F", "0x57"])
        self.assertEqual(link["destination_dungeon"], "D5_glacia_estate")
        self.assertEqual(link["destination_dungeon_map"], "0x06")
        self.assertEqual(link["destination_entrance_room"], "0xDB")


if __name__ == "__main__":
    unittest.main()
