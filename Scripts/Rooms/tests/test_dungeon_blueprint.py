"""Unit tests for the vanilla reference-room finder and blueprint generator."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dungeon_blueprint as bp_mod

REPO_ROOT = Path(__file__).resolve().parents[3]
FROZEN_CORPUS = REPO_ROOT / "Data" / "benchmarks" / "alttp_vanilla_corpus.json"


class DungeonBlueprintTests(unittest.TestCase):
    def setUp(self) -> None:
        if not FROZEN_CORPUS.exists():
            self.skipTest(f"Frozen corpus not present at {FROZEN_CORPUS}")
        self.corpus = json.loads(FROZEN_CORPUS.read_text(encoding="utf-8"))

    def test_find_similar_vanilla_rooms_matches_role_and_mechanics(self):
        matches = bp_mod.find_similar_vanilla_rooms(
            self.corpus,
            role="puzzle_room",
            tier="mid",
            puzzles=["water_control", "push_block"],
            doors=2,
            walkable=0.58,
            enemies=2,
            top_k=5,
        )
        self.assertEqual(len(matches), 5)
        self.assertGreaterEqual(matches[0]["similarity"], 0.70)
        self.assertEqual(matches[0]["role"], "puzzle_room")

    def test_generate_blueprint_produces_valid_slots_and_intro_tier(self):
        bp = bp_mod.generate_dungeon_blueprint(
            self.corpus,
            name="Intro Docks Coastal Grotto",
            dungeon_id="D0_DOCKS",
            tier="intro",
            room_count=4,
            mechanics=["floor_switch", "push_block"],
            signature_enemies=["0x6D Rat", "0x6E Rope"],
            room_slots=["0x0FD", "0x0FE", "0x0FF", "0x100"],
        )
        self.assertEqual(bp["room_count"], 4)
        self.assertEqual(len(bp["room_plan"]), 4)
        self.assertEqual(bp["room_plan"][0]["role"], "entrance")
        self.assertEqual(bp["room_plan"][0]["slot"], "0x0FD")
        self.assertEqual(bp["room_plan"][-1]["role"], "boss")
        self.assertLessEqual(bp["room_plan"][0]["target_bfs_depth"], bp["room_plan"][-1]["target_bfs_depth"])
        self.assertTrue(all(len(rm["vanilla_references"]) == 2 for rm in bp["room_plan"]))
        md = bp_mod.render_blueprint_markdown(bp)
        self.assertIn("Intro Docks Coastal Grotto", md)
        self.assertIn("Required Three-Reference Study", md)
        self.assertIn("Room-by-Room Reference Plan", md)
        self.assertIn("Graph Edges & Key-Lock Assignment", md)
        self.assertEqual(len(bp["key_assignment_plan"]["small_key_sources"]), 2)

    def test_shrine_climax_miniboss_boss_refs_and_boolean_flags(self):
        bp_shrine = bp_mod.generate_dungeon_blueprint(
            self.corpus,
            name="Inside Lord Jabu-Jabu",
            dungeon_id="JABU",
            tier="shrine",
            room_count=5,
            mechanics=["water_control", "floor_switch"],
            room_slots=["0x130", "0x131", "0x132", "0x133", "0x134"],
        )
        self.assertEqual(bp_shrine["room_plan"][-1]["role"], "miniboss")
        self.assertGreaterEqual(bp_shrine["room_plan"][-1]["vanilla_references"][0]["similarity"], 0.75)

        bp_late = bp_mod.generate_dungeon_blueprint(
            self.corpus,
            name="Abyss Volcanic Cave System",
            dungeon_id="ABYSS_V",
            tier="late",
            room_count=6,
            mechanics=["multi_floor_drop", "somaria_or_track"],
        )
        self.assertEqual(bp_late["room_plan"][-1]["role"], "boss")
        self.assertGreaterEqual(bp_late["room_plan"][-1]["vanilla_references"][0]["similarity"], 0.75)

        # CLI BooleanOptionalAction allows --no-bg2 and --no-dark
        from unittest import mock
        with mock.patch("builtins.print"):
            rc = bp_mod.main(["similar", "--role", "puzzle_room", "--no-bg2", "--no-dark", "--top-k", "3"])
        self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
