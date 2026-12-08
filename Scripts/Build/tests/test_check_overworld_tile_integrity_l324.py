"""Unit tests for L324 extensions to check_overworld_tile_integrity.py."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "Scripts" / "Build"))

import check_overworld_tile_integrity as coti  # noqa: E402


class TestCheckOverworldTileIntegrityL324(unittest.TestCase):
    def test_all_maps_region_covers_192_maps(self) -> None:
        maps = coti.parse_map_list("all-maps", None)
        self.assertEqual(len(maps), 192)
        self.assertEqual(maps[0], 0x00)
        self.assertEqual(maps[-1], 0xBF)

    def test_baseline_ratchet_isolates_new_findings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bp = Path(td) / "baseline.json"
            rep1 = {
                "findings": [
                    {"map": "0x10", "severity": "ERROR", "code": "BLANK_TILE"},
                ]
            }
            coti.apply_baseline_ratchet(rep1, bp, write_baseline=True)
            self.assertTrue(bp.is_file())
            self.assertEqual(rep1["ratchet"]["new_count"], 0)

            rep2 = {
                "findings": [
                    {"map": "0x10", "severity": "ERROR", "code": "BLANK_TILE"},
                    {"map": "0x51", "severity": "ERROR", "code": "T16_ID_OUT_OF_RANGE"},
                ]
            }
            coti.apply_baseline_ratchet(rep2, bp, write_baseline=False)
            self.assertEqual(rep2["ratchet"]["baselined_count"], 1)
            self.assertEqual(rep2["ratchet"]["new_count"], 1)
            self.assertEqual(rep2["ratchet"]["new_error_count"], 1)
            self.assertEqual(rep2["ratchet"]["new_findings"][0]["code"], "T16_ID_OUT_OF_RANGE")

    def test_synthetic_out_of_range_tile16_emits_error(self) -> None:
        # Build a minimal stub auditor where placed Tile16 0x0FFF exceeds table length 16.
        aud = object.__new__(coti.OverworldTileIntegrityAuditor)
        fake_ctx = mock.MagicMock()
        fake_ctx.screen_grid.return_value = [[0x0FFF if (x == 0 and y == 0) else 0x0000 for x in range(32)] for y in range(32)]
        fake_ctx.page_tile16 = {}
        fake_ctx.world_tile16_tables = {0: [(0, 0, 0, 0)] * 16}
        fake_ctx.tile16_table = [(0, 0, 0, 0)] * 16
        fake_ctx.parent_and_size.return_value = (0x00, 0)
        fake_ctx.tile16_words.return_value = (0, 0, 0, 0)
        aud.ctx = fake_ctx
        aud.rom = b"\x00" * 0x200000
        aud.catalog = {}
        aud.sheet_world_rules = {}
        aud.source_sheet_worlds = {}
        aud.oosg = coti.OosgHeader(present=False)
        aud.resolve_map_gfx = mock.MagicMock(return_value=([0] * 8, 0))
        aud.decode_sheet = mock.MagicMock(return_value=([(0,) * 64] * 64, "ok"))
        aud.map_tile_type = mock.MagicMock(return_value=0)
        aud.build_cgram = mock.MagicMock(return_value=([], {}, []))
        aud._compute_playable_subtiles = mock.MagicMock(return_value=[[False] * 64 for _ in range(64)])
        aud.map_world = mock.MagicMock(return_value=0)

        _summary, findings = aud.audit_map(0x00)
        codes = [f.code for f in findings]
        self.assertIn("T16_ID_OUT_OF_RANGE", codes)


if __name__ == "__main__":
    unittest.main()
