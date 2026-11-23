#!/usr/bin/env python3
"""Unit tests for Data/graphs/tile_family_graph.json and Scripts/Build/check_tile_family_graph.py."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

BUILD_DIR = Path(__file__).resolve().parents[1]
TOOLS_DIR = BUILD_DIR.parent / "Tools"
OW_DIR = BUILD_DIR.parent / "Overworld"
REPO_ROOT = BUILD_DIR.parents[1]
for p in (BUILD_DIR, TOOLS_DIR, OW_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import check_tile_family_graph as tfg
import scene_intent_common as sic


class _FakeGrammarCtx:
    """Minimal mock of GrammarContext for unit-testing Tile16 provenance logic without a full 2MB ROM."""

    def __init__(self, tile_words: dict[int, tuple[int, int, int, int]], tile_tts: dict[int, tuple[int, int, int, int]], grids: dict[int, list[list[int]]]) -> None:
        self._words = tile_words
        self._tts = tile_tts
        self._grids = grids

    def tile16_words(self, map_id: int, tile_id: int) -> tuple[int, int, int, int]:
        return self._words.get(tile_id, (0, 0, 0, 0))

    def tile16_quadrant_types(self, map_id: int, tile_id: int) -> tuple[int, int, int, int]:
        return self._tts.get(tile_id, (0, 0, 0, 0))

    def area_metadata(self, map_id: int) -> dict[str, object]:
        return {
            "anim_gfx": 0x5B,
            "gfx8": [0x42, 0x43, 0x44, 0x68, 0x67, 0x33, 0xFF, 0x59],
            "main_pal": 0x01,
            "pal_set": 0x05,
        }


class TileFamilyGraphTests(unittest.TestCase):
    def setUp(self) -> None:
        self.graph_path = REPO_ROOT / "Data/graphs/tile_family_graph.json"
        self.graph = json.loads(self.graph_path.read_text(encoding="utf-8"))

    def test_snapshot_contains_required_families_and_pairs(self) -> None:
        families = self.graph["world_families"]
        for req in ("kalyxo", "abyss_gbc", "special_lyra", "minish_cap", "legends_of_hyrule"):
            self.assertIn(req, families)

        pairs = {(p["west"], p["east"]) for p in self.graph["verified_handed_pairs"]}
        self.assertIn(("0x08BF", "0x08D7"), pairs)
        self.assertIn(("0x01C5", "0x01D5"), pairs)
        self.assertIn("0x08DC", self.graph["known_broken_tiles"])
        self.assertEqual(self.graph["notable_tiles"]["0x0432"]["tiletypes"], ["0x00", "0x00", "0x00", "0x00"])

        consumers = self.graph["sheet_consumers_5A_5B"]
        self.assertEqual(consumers["anim_0x5B"]["count"], 183)
        self.assertEqual(consumers["static_gfx_0x5B"]["count"], 116)
        self.assertEqual(self.graph["collision_census_192_maps"]["total_quadrants"], 192 * 32 * 32 * 4)

    def test_decode_tile16_entry_0x432_on_0x4F(self) -> None:
        ctx = _FakeGrammarCtx(
            tile_words={0x0432: (0x193E, 0x193E, 0x193E, 0x193E)},
            tile_tts={0x0432: (0x00, 0x00, 0x00, 0x00)},
            grids={},
        )
        res = tfg.decode_tile16_entry(ctx, 0x4F, 0x0432, self.graph)  # type: ignore[arg-type]
        self.assertEqual(res["tile16"], "0x0432")
        self.assertEqual(res["map_id"], "0x4F")
        self.assertEqual(res["world_family"], "abyss_gbc")
        self.assertTrue(res["walkable_land_0x00"])
        self.assertEqual(res["raw_tiletypes"], ["0x00", "0x00", "0x00", "0x00"])
        self.assertEqual(res["quadrants"][0]["char"], "0x13E")
        self.assertEqual(res["quadrants"][0]["palette"], 6)
        self.assertEqual(res["provenance"]["family"], "legends_of_hyrule")

    def test_decode_tile16_entry_flags_broken_and_handed(self) -> None:
        ctx = _FakeGrammarCtx(
            tile_words={
                0x08DC: (0x95F6, 0xD5E5, 0xD5E6, 0x95E6),
                0x08BF: (0x9C4C, 0x8C46, 0x0C4E, 0x0C4D),
            },
            tile_tts={
                0x08DC: (0x02, 0x02, 0x02, 0x02),
                0x08BF: (0x28, 0x2A, 0x01, 0x2E),
            },
            grids={},
        )
        res_broken = tfg.decode_tile16_entry(ctx, 0x8F, 0x08DC, self.graph)  # type: ignore[arg-type]
        self.assertEqual(res_broken["known_broken"], "non-handed inside corner error")
        self.assertFalse(res_broken["walkable_land_0x00"])

        res_handed = tfg.decode_tile16_entry(ctx, 0x8F, 0x08BF, self.graph)  # type: ignore[arg-type]
        self.assertEqual(res_handed["handed_pair"]["east"], "0x08D7")


if __name__ == "__main__":
    unittest.main()
