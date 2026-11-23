#!/usr/bin/env python3
"""Unit tests for Scripts/Build/check_topology_extensions.py and DAG integration."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

BUILD_DIR = Path(__file__).resolve().parents[1]
OW_DIR = BUILD_DIR.parent / "Overworld"
TOOLS_DIR = BUILD_DIR.parent / "Tools"
REPO_ROOT = BUILD_DIR.parents[1]
for p in (BUILD_DIR, OW_DIR, TOOLS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import check_topology_extensions as ext
import impact_router


class _MockTopoCtx:
    """Synthetic Overworld/Grammar context for isolated doorway, bottleneck & mosaic unit tests."""

    def __init__(self) -> None:
        self.grids: dict[int, list[list[int]]] = {}
        self.words: dict[int, tuple[int, int, int, int]] = {}
        self.tts: dict[int, tuple[int, int, int, int]] = {}
        self.classes: dict[int, tuple[str, str, str, str]] = {}
        self.entrances: list[dict[str, int]] = []
        self.exits: list[dict[str, int]] = []
        self.meta: dict[int, dict[str, object]] = {}
        self.parents: dict[int, tuple[int, int]] = {}

    def screen_grid(self, m: int) -> list[list[int]]:
        return self.grids[m]

    def area_grid(self, m: int) -> tuple[int, int, list[list[int]]]:
        g = self.grids[m]
        return m, len(g) // 32, g

    def tile16_words(self, m: int, tid: int) -> tuple[int, int, int, int]:
        return self.words.get(tid, (0, 0, 0, 0))

    def tile16_quadrant_types(self, m: int, tid: int) -> tuple[int, int, int, int]:
        return self.tts.get(tid, (0x00, 0x00, 0x00, 0x00))

    def tile16_quadrant_classes(self, m: int, tid: int) -> tuple[str, str, str, str]:
        return self.classes.get(tid, ("walkable", "walkable", "walkable", "walkable"))

    def read_entrances(self) -> list[dict[str, int]]:
        return self.entrances

    def read_exits(self) -> list[dict[str, int]]:
        return self.exits

    def area_metadata(self, m: int) -> dict[str, object]:
        return self.meta[m]

    def parent_and_size(self, m: int) -> tuple[int, int]:
        return self.parents.get(m, (m, 0))


class TopologyExtensionsTests(unittest.TestCase):
    def test_parses_real_entrances_asm_door_tables(self) -> None:
        tables = ext.parse_entrance_door_tables(REPO_ROOT)
        self.assertEqual(tables["valid_pair_count"], 54)
        self.assertIn(0x00FB, tables["closed_style_tiles"])
        self.assertIn(0x0B82, tables["closed_style_tiles"])
        self.assertIn((0x00C5, 0x00C4), tables["valid_bl_br_pairs"])

    def test_doorway_scanner_catches_hardcoded_crenel_01a6(self) -> None:
        ctx = _MockTopoCtx()
        grid = [[0x0000 for _ in range(32)] for _ in range(32)]
        grid[2][2] = 0x00FB  # OverworldDoorStyles house door
        grid[28][2] = 0x04F6  # Hardcoded Crenel 0x0E04 special handler
        grid[3][19] = 0x04F6  # Same crimson cave tile at 0x01A6 (unhandled!)
        ctx.grids[0x36] = grid
        ctx.grids[0x23] = grid
        ctx.words = {
            0x0000: (0x0001, 0x0001, 0x0001, 0x0001),
            0x00FB: (0x0001, 0x0001, 0x0001, 0x0001),
            0x04F6: (0x08D7, 0x08DA, 0x08DB, 0x08EC),
        }
        ctx.tts = {0x04F6: (0x02, 0x02, 0x02, 0x00)}
        ctx.entrances = [
            {"ow_ent_index": 0, "entrance_id": 1, "room_id": 0x100, "map_id": 0x23, "parent_id": 0x23, "local_tile_x": 2, "local_tile_y": 2, "tile_cell": (2 << 7) | 4},
            {"ow_ent_index": 0x1A, "entrance_id": 0x1B, "room_id": 0xED, "map_id": 0x36, "parent_id": 0x36, "local_tile_x": 2, "local_tile_y": 28, "tile_cell": 0x0E04},
            {"ow_ent_index": 0x26, "entrance_id": 0x5E, "room_id": 0x115, "map_id": 0x36, "parent_id": 0x36, "local_tile_x": 19, "local_tile_y": 3, "tile_cell": 0x01A6},
        ]
        res = ext.run_doorway_scanner(ctx, REPO_ROOT)  # type: ignore[arg-type]
        self.assertEqual(res["table_matched"], 1)
        self.assertEqual(res["special_handler_matched"], 1)
        self.assertEqual(res["finding_count"], 1)
        self.assertEqual(res["findings"][0]["detail"]["tile_cell"], "0x01A6")

    def test_bottleneck_quadrants_catches_docks_0504_ledge_pinch(self) -> None:
        ctx = _MockTopoCtx()
        # Construct a 32x32 map replicating Docks 0x30 deck (y=19) -> 0x0504 pinch at (16,20) -> east pier (x=17..22)
        grid = [[0x0001 for _ in range(32)] for _ in range(32)]
        for x in range(12, 16):
            grid[19][x] = 0x0000  # walkable deck
        grid[19][16] = 0x0843  # rail [0x00, 0x02, 0x00, 0x02]
        grid[20][16] = 0x0504  # ledge pinch [0x00, 0x2A, 0x01, 0x01]
        for y in range(17, 24):
            for x in range(17, 22):
                grid[y][x] = 0x0000  # wide east pier
        ctx.grids[0x30] = grid
        ctx.tts = {
            0x0000: (0x00, 0x00, 0x00, 0x00),
            0x0001: (0x01, 0x01, 0x01, 0x01),
            0x0843: (0x00, 0x02, 0x00, 0x02),
            0x0504: (0x00, 0x2A, 0x01, 0x01),
        }
        ctx.exits = [
            {"exit_id": 0x1A, "map_id": 0x30, "parent_id": 0x30, "room_id": 0xE9, "foot_tile_x": 14, "foot_tile_y": 18}
        ]
        res = ext.run_bottleneck_quadrants(ctx)  # type: ignore[arg-type]
        self.assertEqual(res["bottleneck_exit_count"], 1)
        b_tiles = {b["tile16"] for b in res["findings"][0]["detail"]["bottleneck_quadrants"]}
        self.assertIn("0x0504", b_tiles)

    def test_evaluate_seam_mosaic_catches_unrequested_same_world_mismatch(self) -> None:
        ctx = _MockTopoCtx()
        g_walk = [[0x0000 for _ in range(32)] for _ in range(32)]
        ctx.grids[0x2B] = g_walk
        ctx.grids[0x33] = g_walk
        ctx.parents[0x2B] = (0x23, 1)
        ctx.parents[0x33] = (0x33, 0)
        ctx.meta[0x2B] = {"mosaic": 0x00, "overlay": 0x00FF, "main_pal": 0x00, "pal_set": 0x08, "gfx8": [0x3A, 0x3B, 0x3C, 0xFF, 0x2F, 0x30, 0xFF, 0x5B], "anim_gfx": 0x5B}
        ctx.meta[0x33] = {"mosaic": 0x00, "overlay": 0x00FF, "main_pal": 0x00, "pal_set": 0x01, "gfx8": [0x3A, 0x3B, 0x3C, 0xFF, 0x47, 0x48, 0xFF, 0x5B], "anim_gfx": 0x5B}

        rep = ext._evaluate_seam_mosaic(ctx, 0x2B, 0x33, "V", False)  # type: ignore[arg-type]
        self.assertTrue(rep["should_mosaic"])
        self.assertIn("pal_set(0x08!=0x01)", rep["causes"])
        self.assertTrue(ext._seam_has_passable_edge(ctx, 0x2B, 0x33, "V"))  # type: ignore[arg-type]

        # Same parent never mosaics
        ctx.parents[0x33] = (0x23, 1)
        rep_same = ext._evaluate_seam_mosaic(ctx, 0x2B, 0x33, "V", False)  # type: ignore[arg-type]
        self.assertFalse(rep_same["should_mosaic"])

    def test_impact_router_wires_new_t0_gates_on_real_repo(self) -> None:
        plan = impact_router.route_paths(
            ["Overworld/entrances.asm", "Data/graphs/progression_graph.json"],
            repo_root=REPO_ROOT,
        )
        self.assertIn("Scripts/Build/check_progression_graph.py", plan["t0_gates"])
        self.assertIn("Scripts/Build/check_tile_family_graph.py", plan["t0_gates"])
        self.assertIn("Scripts/Build/check_topology_extensions.py", plan["t0_gates"])


if __name__ == "__main__":
    unittest.main()
