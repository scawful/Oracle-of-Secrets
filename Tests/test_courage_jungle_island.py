#!/usr/bin/env python3
"""Unit and round-trip invariant tests for Shrine of Courage Jungle Island
(SW $A6/$A7/$AE/$AF) — Polished Option B art builder and reversible stager.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
for _rel in ("Scripts/Build", "Scripts/Generate", "Scripts/Tools", "Scripts/Proposals"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import build_courage_jungle_ow_art as art  # noqa: E402
import scene_intent_common as sic  # noqa: E402
import stage_courage_jungle_island_20261122 as stager  # noqa: E402


def _find_test_base_rom() -> Path | None:
    env_p = os.environ.get("OOS_TEST_BASE_ROM")
    if env_p and Path(env_p).is_file():
        return Path(env_p)
    scratch = Path(
        "/Users/scawful/src/hobby/oracle-of-secrets-scratch/super-swarm-20261122/courage-jungle/base_7338991e.sfc"
    )
    if scratch.is_file():
        return scratch
    return None


class TestCourageJungleStaticInvariants(unittest.TestCase):
    def test_canonical_assets_valid_and_zero_row7_white(self) -> None:
        res = art.check_canonical_assets()
        self.assertTrue(res["ok"])
        self.assertEqual(res["sheet_6d_chars"], 36)
        self.assertEqual(res["sheet_6e_chars"], 30)
        self.assertEqual(res["total_chars"], 66)
        self.assertEqual(res["tile16_count"], 24)

    def test_j3_cleared_tile16_partition_and_pack_window(self) -> None:
        ids = set(art.COURAGE_NEW_TILE16_IDS)
        self.assertEqual(len(ids), 24)
        # Must skip Overworld/overlays.asm IDs 0x08AD & 0x08B9
        self.assertNotIn(0x08AD, ids)
        self.assertNotIn(0x08B9, ids)
        # Disjoint from Scawful's base Courage Jungle palms/bridges (0x0F2C..0x0F5B)
        self.assertTrue(ids.isdisjoint(range(0x0F2C, 0x0F5C)))
        # Disjoint from Goron & Deku partitions
        goron_ids = set(range(0x0EB0, 0x0ECE)) | set(range(0x0F81, 0x0F8B))
        deku_ids = (
            set(range(0x087B, 0x0881))
            | set(range(0x0895, 0x08A1))
            | {0x08BC, 0x0DA4, 0x0DA6, 0x0DD4, 0x0FFC, 0x0FFD, 0x03E0}
            | set(range(0x0DBE, 0x0DC4))
        )
        self.assertTrue(ids.isdisjoint(goron_ids))
        self.assertTrue(ids.isdisjoint(deku_ids))
        # Bank $5C pack window strictly inside 0x2E5800..0x2E6400 (between Goron <= 0x2E53D1 & Deku >= 0x2E7000)
        self.assertEqual(art.PACK_PC_START, 0x2E5800)
        self.assertEqual(art.PACK_PC_END, 0x2E6400)
        self.assertGreater(art.PACK_PC_START, 0x2E53D1)
        self.assertLess(art.PACK_PC_END, 0x2E7000)

    def test_protected_output_paths_refused(self) -> None:
        blocked = (
            Path("/Users/scawful/src/hobby/oracle-of-secrets/Oracle-of-Secrets.yazeproj/rom"),
            Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc"),
            Path("/Users/scawful/src/hobby/oracle-of-secrets/DevBuilds/test.sfc"),
            Path("/Users/scawful/src/hobby/oracle-of-secrets/Scripts/foo.sfc"),
        )
        for p in blocked:
            with self.assertRaises(ValueError, msg=f"Expected refusal for {p}"):
                stager.assert_safe_output_path(p)


class TestCourageJungleRomRoundTrip(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.base_rom = _find_test_base_rom()
        if cls.base_rom is None:
            raise unittest.SkipTest("No private base ROM available for ROM round-trip tests")

    def test_native_ow_tt_alignment_zero_tiletype_edits(self) -> None:
        assert self.base_rom is not None
        rom = self.base_rom.read_bytes()
        ow_tt = rom[sic.PC_TILETYPE : sic.PC_TILETYPE + 512]
        for slot, cell in art.FREE_WALK_CELLS:
            tt = ow_tt[(slot << 6) | cell]
            self.assertEqual(tt, 0x00, f"Walk cell slot={slot} cell=0x{cell:02X} has tt=0x{tt:02X}, expected 0x00")
        for slot, cell in art.FREE_SOLID_CELLS:
            tt = ow_tt[(slot << 6) | cell]
            self.assertIn(tt, (0x01, 0x02), f"Solid cell slot={slot} cell=0x{cell:02X} has tt=0x{tt:02X}")

    def test_dry_run_invariants_pass(self) -> None:
        assert self.base_rom is not None
        res = stager.stage_courage_jungle(self.base_rom, None, mode="dry-run", place_sprites=False, verify=True)
        self.assertTrue(res["ok"])
        self.assertTrue(res["bank62_63_untouched"])
        inv = res["invariants"]
        self.assertTrue(inv["temple_preserved"])
        self.assertTrue(inv["stairs_preserved"])
        self.assertTrue(inv["palms_and_bridges_preserved"])
        self.assertTrue(inv["north_seam_preserved"])
        self.assertTrue(inv["bfs_temple_reachable"])
        self.assertTrue(inv["east_north_spur_sealed"])
        self.assertTrue(inv["east_south_spur_sealed"])
        self.assertTrue(inv["west_coastal_pinch_sealed"])
        self.assertEqual(inv["east_bay_hover_px"], 112)
        self.assertGreaterEqual(inv["preserved_pct"], 88.0)

    def test_apply_idempotent_reapply_and_bit_exact_revert(self) -> None:
        assert self.base_rom is not None
        base_sha = hashlib.sha256(self.base_rom.read_bytes()).hexdigest()
        has_z3ed = stager.Z3ED_BIN.is_file()
        with tempfile.TemporaryDirectory(prefix="oos_courage_test_") as tmp:
            td = Path(tmp)
            staged1 = td / "staged1.sfc"
            staged2 = td / "staged2.sfc"
            reverted = td / "reverted.sfc"
            undo_json = td / "undo.json"

            # 1. Apply
            r1 = stager.stage_courage_jungle(
                self.base_rom,
                staged1,
                mode="apply",
                undo_manifest=undo_json,
                place_sprites=has_z3ed,
                verify=True,
            )
            self.assertTrue(r1["ok"])
            self.assertEqual(r1["grid_write"]["entrance_0c_rows"], {"16": "0x036A", "122": "0x036C"})
            # Verify Entrance 0x0C bytes written on ROM & global entry 400 (0x1E8000..0x1F0000) untouched!
            b0 = self.base_rom.read_bytes()
            b1 = staged1.read_bytes()
            self.assertEqual(b0[0x1E8000:0x1F0000], b1[0x1E8000:0x1F0000])
            self.assertEqual(r1["art"]["tile16_storage"], "record_413_page_tile16")
            self.assertEqual(r1["art"]["record_413_rows_after"], r1["art"]["record_413_rows_before"] + 96)
            self.assertEqual(struct.unpack_from("<H", b1, stager.ENT_POS_PC + 16 * 2)[0], 0x036A)
            self.assertEqual(struct.unpack_from("<H", b1, stager.ENT_POS_PC + 122 * 2)[0], 0x036C)
            if has_z3ed:
                self.assertEqual(r1["sprites"]["added"], 6)
                self.assertEqual(r1["sprites"]["skipped_existing"], 0)

            # 2. Idempotent second apply on staged1 -> 0 duplicate sprites, identical exit_6_py!
            r2 = stager.stage_courage_jungle(
                staged1,
                staged2,
                mode="apply",
                place_sprites=has_z3ed,
                verify=True,
            )
            self.assertTrue(r2["ok"])
            self.assertEqual(r2["grid_write"]["exit_6_py"], r1["grid_write"]["exit_6_py"])
            if has_z3ed:
                self.assertEqual(r2["sprites"]["added"], 0)
                self.assertEqual(r2["sprites"]["skipped_existing"], 6)

            # 3. Bit-exact revert restores exact base ROM SHA-256!
            r3 = stager.stage_courage_jungle(
                staged1,
                reverted,
                mode="revert",
                undo_manifest=undo_json,
            )
            self.assertTrue(r3["ok"])
            self.assertTrue(r3["matches_before_sha256"])
            self.assertEqual(r3["restored_sha256"], base_sha)
            self.assertEqual(hashlib.sha256(reverted.read_bytes()).hexdigest(), base_sha)


if __name__ == "__main__":
    unittest.main()
