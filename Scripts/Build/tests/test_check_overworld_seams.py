#!/usr/bin/env python3
"""Unit tests for BFS player-reachability seam filtering in check_overworld_seams.py."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for _rel in ("Scripts/Build", "Scripts/Tools"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_overworld_seams as cos  # noqa: E402


class _SyntheticCtx:
    """Minimal OverworldContext double for testing reachable vs unreachable seams."""

    def __init__(self, grid_a, grid_b, reach_a, reach_b):
        self._grids = {0x41: grid_a, 0x42: grid_b}
        self._reach = {0x41: reach_a, 0x42: reach_b}

    def screen_grid(self, map_id: int):
        return self._grids[map_id]

    def tile16_quadrant_types(self, map_id: int, tid: int):
        return (tid, tid, tid, tid)

    def tile16_quadrant_classes(self, map_id: int, tid: int):
        cls = "walkable" if tid == 0x00 else "solid"
        return (cls, cls, cls, cls)

    def is_edge_tile8_reachable(self, map_id: int, tx: int, ty: int) -> bool:
        return (tx, ty) in self._reach[map_id]


class SeamReachabilityFilterTests(unittest.TestCase):
    def test_unreachable_border_pocket_is_filtered_by_default(self) -> None:
        # Map 0x41 east edge (x=31) is all solid (0x01); Map 0x42 west edge (x=0)
        # has walkable grass (0x00) at y=5, but it is NOT reachable by the player.
        ga = [[0x01] * 32 for _ in range(32)]
        gb = [[0x01] * 32 for _ in range(32)]
        gb[5][0] = 0x00
        ctx = _SyntheticCtx(ga, gb, reach_a=set(), reach_b=set())

        res_reach = cos.audit_seam_pair(ctx, 0x41, 0x42, "H", reachable_only=True)
        self.assertEqual(res_reach["error_tile_count"], 0)
        self.assertEqual(res_reach["filtered_unreachable_count"], 2)

        res_raw = cos.audit_seam_pair(ctx, 0x41, 0x42, "H", reachable_only=False)
        self.assertEqual(res_raw["error_tile_count"], 1)
        self.assertEqual(res_raw["error_tiles"], [5])

    def test_reachable_walkable_into_solid_is_still_reported(self) -> None:
        # Map 0x41 has a reachable walkable tile at (31, 10) walking into solid Map 0x42 (0, 10).
        ga = [[0x01] * 32 for _ in range(32)]
        gb = [[0x01] * 32 for _ in range(32)]
        ga[10][31] = 0x00
        ctx = _SyntheticCtx(ga, gb, reach_a={(63, 20), (63, 21)}, reach_b=set())

        res = cos.audit_seam_pair(ctx, 0x41, 0x42, "H", reachable_only=True)
        self.assertEqual(res["error_tile_count"], 1)
        self.assertEqual(res["error_tiles"], [10])
        self.assertEqual(res["filtered_unreachable_count"], 0)


if __name__ == "__main__":
    unittest.main()
