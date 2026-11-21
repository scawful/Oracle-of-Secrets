#!/usr/bin/env python3
"""Unit tests for Scripts/Proposals/apply_lyra_sea_quick_cleanup_20261121.py."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "Scripts/Proposals"))

import apply_lyra_sea_quick_cleanup_20261121 as cleanup  # noqa: E402


class TestApplyLyraSeaQuickCleanup(unittest.TestCase):
    def test_ownership_boundaries_are_enforced(self):
        cleanup._validate_ownership_guards()
        touched_maps = {m for _t, m, _x, _y, _tid in cleanup.TILE_PLAN}
        self.assertNotIn(0x90, touched_maps)
        self.assertNotIn(0x98, touched_maps)
        self.assertNotIn(0xB5, touched_maps)
        self.assertNotIn(0xBD, touched_maps)
        self.assertNotIn(0x89, touched_maps)
        self.assertNotIn(0x80, touched_maps)
        self.assertNotIn(0x93, touched_maps)
        touched_coords = {(m, x, y) for _t, m, x, y, _tid in cleanup.TILE_PLAN}
        self.assertNotIn((0xAB, 19, 16), touched_coords)
        mosaic_maps = {c for c, _p, _v in cleanup.MOSAIC_FIXES}
        self.assertEqual(mosaic_maps, {0x82, 0x8A, 0x8B})

    def test_refuses_protected_live_and_shared_rom_paths(self):
        for bad in (
            Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"),
            Path("/tmp/foo/Roms/oos168x.sfc"),
            Path("/tmp/foo/DevBuilds/latest.sfc"),
        ):
            with self.assertRaises(SystemExit):
                cleanup._refuse_if_unsafe_direct_path(bad)

    def test_plan_changes_mosaic_and_idempotency(self):
        fake_rom = bytearray(0x240000)
        parent_off = 0x230B40
        mosaic_off = 0x230240
        fake_rom[parent_off + 0x81] = 0x81
        fake_rom[parent_off + 0x82] = 0x81
        fake_rom[parent_off + 0x8A] = 0x81
        fake_rom[parent_off + 0x83] = 0x83
        fake_rom[parent_off + 0x8B] = 0x83
        fake_rom[mosaic_off + 0x81] = 0x01
        fake_rom[mosaic_off + 0x83] = 0x01
        fake_rom[mosaic_off + 0x82] = 0x00
        fake_rom[mosaic_off + 0x8A] = 0x00
        fake_rom[mosaic_off + 0x8B] = 0x00

        fake_nt = {"parent": parent_off, "mosaic": mosaic_off}
        grids = {m: [[0x000] * 32 for _ in range(32)] for m in {m for _t, m, *_ in cleanup.TILE_PLAN}}

        class _FakeCtx:
            def __init__(self, _bytes):
                pass

            def screen_grid(self, map_id):
                return grids[map_id]

        with mock.patch.object(cleanup.cos, "OverworldContext", _FakeCtx), mock.patch.object(
            cleanup.ctp, "_native_table_addresses", return_value=({}, fake_nt)
        ):
            plan = cleanup.plan_changes(bytes(fake_rom))

        self.assertGreater(len(plan["tile_writes"]), 0)
        self.assertEqual([m["child"] for m in plan["mosaic_updates"]], ["0x82", "0x8A", "0x8B"])
        self.assertEqual([r["id"] for r in plan["optional_recommendations"]], ["SW-93-9F", "SPR-004"])

        # Apply those planned writes to the in-memory grids/bytes and verify idempotency.
        for w in plan["tile_writes"]:
            grids[w["map_int"]][w["y"]][w["x"]] = w["after_int"]
        for mu in plan["mosaic_updates"]:
            fake_rom[mosaic_off + mu["child_int"]] = mu["after_int"]

        with mock.patch.object(cleanup.cos, "OverworldContext", _FakeCtx), mock.patch.object(
            cleanup.ctp, "_native_table_addresses", return_value=({}, fake_nt)
        ):
            plan2 = cleanup.plan_changes(bytes(fake_rom))
        self.assertEqual(plan2["tile_writes"], [])
        self.assertEqual(plan2["mosaic_updates"], [])

    def test_stage_dir_does_not_modify_source_rom(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            src = tmp / "src_rom.sfc"
            src.write_bytes(b"\x00" * 16)
            stage_dir = tmp / "stage"

            fake_plan = {
                "in_sha256": "abc",
                "tile_writes": [],
                "mosaic_updates": [],
                "optional_recommendations": cleanup.OPTIONAL_RECOMMENDATIONS,
            }
            with mock.patch.object(cleanup, "plan_changes", return_value=dict(fake_plan)), mock.patch.object(
                cleanup, "_flush_tile_writes_via_z3ed", return_value=0
            ), mock.patch.object(cleanup.lnl, "read_native_directory", return_value=(192, 0x3C, {})):
                rc = cleanup.main(["--rom", str(src), "--stage-dir", str(stage_dir), "--out-json", str(tmp / "out.json")])

            self.assertEqual(rc, 0)
            staged = stage_dir / "src_rom.sfc"
            self.assertTrue(staged.is_file())
            self.assertEqual(src.read_bytes(), b"\x00" * 16)
            receipt = json.loads((tmp / "out.json").read_text())
            self.assertEqual(receipt["target_rom"], str(staged))

    def test_exclude_maps_skips_14_yaze_edited_maps(self):
        scawful_14 = {
            0x82, 0x83, 0x8A, 0x8B, 0x90, 0x91, 0x92,
            0x98, 0xA0, 0xAB, 0xB2, 0xB5, 0xBA, 0xBD,
        }
        fake_rom = bytearray(0x240000)
        parent_off = 0x230B40
        mosaic_off = 0x230240
        fake_rom[parent_off + 0x81] = 0x81
        fake_rom[parent_off + 0x82] = 0x81
        fake_rom[parent_off + 0x8A] = 0x81
        fake_rom[parent_off + 0x83] = 0x83
        fake_rom[parent_off + 0x8B] = 0x83
        fake_rom[mosaic_off + 0x81] = 0x01
        fake_rom[mosaic_off + 0x83] = 0x01
        fake_nt = {"parent": parent_off, "mosaic": mosaic_off}
        grids = {m: [[0x000] * 32 for _ in range(32)] for m in {m for _t, m, *_ in cleanup.TILE_PLAN}}

        class _FakeCtx:
            def __init__(self, _bytes):
                pass

            def screen_grid(self, map_id):
                return grids[map_id]

        parsed = cleanup._parse_exclude_maps(",".join(f"0x{m:02X}" for m in sorted(scawful_14)))
        self.assertEqual(parsed, scawful_14)

        with mock.patch.object(cleanup.cos, "OverworldContext", _FakeCtx), mock.patch.object(
            cleanup.ctp, "_native_table_addresses", return_value=({}, fake_nt)
        ):
            plan = cleanup.plan_changes(bytes(fake_rom), exclude_maps=parsed)

        self.assertEqual(set(plan["excluded_maps"]), {f"0x{m:02X}" for m in scawful_14})
        self.assertEqual({w["map_int"] for w in plan["tile_writes"]} & scawful_14, set())
        self.assertEqual({mu["child_int"] for mu in plan["mosaic_updates"]} & scawful_14, set())
        self.assertGreater(len(plan["tile_writes"]), 0)


if __name__ == "__main__":
    unittest.main()
