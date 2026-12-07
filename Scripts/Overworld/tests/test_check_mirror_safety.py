"""Unit tests for Scripts/Overworld/check_mirror_safety.py."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "Scripts" / "Overworld"))

import check_mirror_safety as cms  # noqa: E402


class FakeCtx:
    def __init__(self, grids: dict[int, list[list[int]]]):
        self._grids = grids

    def screen_grid(self, map_id: int) -> list[list[int]]:
        return self._grids[map_id]

    def tile16_summary_class(self, _map_id: int, tile_id: int) -> str:
        return "walkable" if tile_id == 1 else "solid"


class TestCheckMirrorSafety(unittest.TestCase):
    def test_safe_pct_and_threshold(self) -> None:
        dw_grid = [[1 if x < 16 else 0 for x in range(32)] for _ in range(32)]  # 512 walkable
        lw_grid = [[1 if x < 8 else 0 for x in range(32)] for _ in range(32)]   # 256 overlap -> 50%
        fake = FakeCtx({0x6E: dw_grid, 0x2E: lw_grid})
        with mock.patch.object(cms.cos, "OverworldContext", return_value=fake):
            rep = cms.audit_mirror_safety(b"", maps=[0x6E], min_safe_pct=60.0)
        self.assertEqual(rep["overall"]["dw_walkable"], 512)
        self.assertEqual(rep["overall"]["mirror_safe"], 256)
        self.assertEqual(rep["overall"]["safe_pct"], 50.0)
        self.assertEqual(rep["overall"]["below_threshold_count"], 1)
        self.assertEqual(rep["screens"][0]["bucket"], "mid")

    def test_parse_maps_rejects_light_world(self) -> None:
        with self.assertRaises(ValueError):
            cms.parse_maps("0x2E")
        self.assertEqual(cms.parse_maps("0x6F,0x6E"), [0x6E, 0x6F])


if __name__ == "__main__":
    unittest.main()
