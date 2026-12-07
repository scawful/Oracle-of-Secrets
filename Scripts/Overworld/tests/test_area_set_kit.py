#!/usr/bin/env python3
"""Unit tests for Scripts/Overworld/area_set_kit.py."""
from __future__ import annotations

import hashlib
from pathlib import Path
import struct
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "Scripts/Overworld"))
sys.path.insert(0, str(REPO_ROOT / "Scripts/Build"))

from unittest import mock  # noqa: E402
import area_set_kit as ask  # noqa: E402
import check_overworld_seams as cos  # noqa: E402


LIVE_ROM = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")
PRE_CLIFF_FIX_BACKUP = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/backups/rom.pre-lw-cliff-20-fixes-ec92ae1e.sfc")
PRE_STRATA_BACKUP = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/backups/rom.pre-snowpeak-strata-3efb7f4a.sfc")
BASE_SCRATCH_ROM = Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/glacia-twinrova-swarm-20261123/snowpeak_redesign/base_14b40265.sfc")
PROTO_V2_ROM = Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/glacia-twinrova-swarm-20261123/snowpeak_redesign/snowpeak_volcanic_proto_v2.sfc")


def _active_rom() -> Path:
    if LIVE_ROM.is_file():
        return LIVE_ROM
    if BASE_SCRATCH_ROM.is_file():
        return BASE_SCRATCH_ROM
    return LIVE_ROM


class AreaSetKitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        rom_path = _active_rom()
        if not rom_path.is_file():
            raise unittest.SkipTest(f"Missing ROM fixture: {rom_path}")
        cls.base_bytes = rom_path.read_bytes()
        cls.cls = ask.classify_area_sets(cls.base_bytes)

    def test_classify_all_192_maps(self) -> None:
        self.assertEqual(self.cls["capacity"], 192)
        self.assertEqual(len(self.cls["map_to_slug"]), 192)
        for m in range(0x03, 0x08):
            self.assertEqual(self.cls["map_to_slug"][m], "lw-snowpeak")
        for m in (0x43, 0x44, 0x45, 0x46, 0x47, 0x4E, 0x4F, 0x56, 0x57):
            self.assertEqual(self.cls["map_to_slug"][m], "dw-volcanic")

    def test_self_audit_zero_findings(self) -> None:
        for maps in ([0x03, 0x04, 0x05, 0x06, 0x07], [0x43, 0x44, 0x45, 0x46, 0x47]):
            rep = ask.audit_against_kit(self.base_bytes, self.base_bytes, maps)
            self.assertEqual(rep["summary"]["finding_count"], 0)

    def test_extract_curated_kits(self) -> None:
        ctx = cos.OverworldContext(self.base_bytes)
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            lw = ask.extract_area_set_kit(self.base_bytes, ctx, self.cls, "lw-snowpeak")
            dw = ask.extract_area_set_kit(self.base_bytes, ctx, self.cls, "dw-volcanic")
            self.assertGreaterEqual(lw["summary"]["distinct_tile16_total"], 120)
            self.assertGreaterEqual(dw["summary"]["distinct_tile16_total"], 100)
            self.assertEqual(len(lw["stamps"]), 9)
            self.assertEqual(len(dw["stamps"]), 5)
            out_json = out_dir / "lw.json"
            ask._save_serializable_kit(lw, out_json)
            self.assertTrue(out_json.is_file())

    def test_synthetic_audit_catches_all_four_rules(self) -> None:
        with self.assertRaises(ValueError):
            ask.parse_map_spec("0x07-0x03")
        self.assertEqual(ask.parse_map_spec("0x03-0x05"), [3, 4, 5])

        # Build an in-memory copy of base_bytes and patch mocked screen grids to test all 4 checks deterministically.
        base_ctx = cos.OverworldContext(self.base_bytes)
        mutated_grids = {m: [list(r) for r in base_ctx.screen_grid(m)] for m in range(0x03, 0x08)}
        # 1) BACKDROP-LOSS on $05: overwrite rows y=0..2 8F3 backdrop with solid 0x7C2 cliff face
        for y in range(3):
            for x in range(32):
                mutated_grids[0x05][y][x] = 0x7C2
        # 2) ADJ-NOVEL + RARE-SPAM on $04: stamp two redundant Snow Minish Bridges (44 extra cells each)
        for row_y in (19, 24):
            for x in range(4, 26):
                mutated_grids[0x04][row_y][x] = 0x0E6
                mutated_grids[0x04][row_y + 1][x] = 0x416
                mutated_grids[0x04][row_y + 2][x] = 0x08B
        # 3) SHAPE-DOWNGRADE on $03: replace screen $03 interior with flat solid box inside flat snow
        for y in range(32):
            for x in range(32):
                mutated_grids[0x03][y][x] = 0x7C2 if (4 <= x <= 27 and 4 <= y <= 27) else 0x034

        orig_cls = cos.OverworldContext

        class PatchedCtx(orig_cls):  # type: ignore[misc]
            def screen_grid(self, map_id: int) -> list[list[int]]:
                if map_id in mutated_grids:
                    return mutated_grids[map_id]
                return super().screen_grid(map_id)

        calls = 0

        def ctx_factory(rom_bytes: bytes) -> cos.OverworldContext:
            nonlocal calls
            calls += 1
            return orig_cls(rom_bytes) if calls == 1 else PatchedCtx(rom_bytes)

        with mock.patch.object(ask.cos, "OverworldContext", side_effect=ctx_factory):
            rep = ask.audit_against_kit(self.base_bytes, self.base_bytes, [0x03, 0x04, 0x05, 0x06, 0x07])
        codes = {f["code"] for f in rep["findings"]}
        self.assertTrue({"ADJ-NOVEL", "BACKDROP-LOSS", "RARE-SPAM", "SHAPE-DOWNGRADE"}.issubset(codes), codes)

    @unittest.skipUnless(BASE_SCRATCH_ROM.is_file() and PROTO_V2_ROM.is_file(), "Requires private v2 proto ROM fixture")
    def test_retroactive_audit_catches_snowpeak_and_volcanic_v2_flaws(self) -> None:
        v2_bytes = PROTO_V2_ROM.read_bytes()
        lw_rep = ask.audit_against_kit(self.base_bytes, v2_bytes, [0x03, 0x04, 0x05, 0x06, 0x07])
        lw_codes = {f["code"] for f in lw_rep["findings"]}
        self.assertIn("ADJ-NOVEL", lw_codes)
        self.assertIn("BACKDROP-LOSS", lw_codes)
        self.assertIn("RARE-SPAM", lw_codes)
        self.assertGreater(lw_rep["summary"]["error_count"], 0)

        dw_rep = ask.audit_against_kit(self.base_bytes, v2_bytes, [0x43, 0x44, 0x45, 0x46, 0x47])
        dw_codes = {f["code"] for f in dw_rep["findings"]}
        self.assertIn("ADJ-NOVEL", dw_codes)
        self.assertIn("SHAPE-DOWNGRADE", dw_codes)
        self.assertGreater(dw_rep["summary"]["error_count"], 0)

    def test_kalyxo_snowpeak_cliff_audit_is_clean_on_live_and_catches_synthetic_defects(self) -> None:
        live_rep = ask.audit_kalyxo_snowpeak_cliffs(self.base_bytes)
        self.assertGreaterEqual(live_rep["summary"]["scanned_map_count"], 35)
        self.assertEqual(live_rep["summary"]["error_count"], 0, live_rep["findings"])
        self.assertEqual(live_rep["summary"]["warning_count"], 0, live_rep["findings"])

        # Deterministically verify all 6 structural error/warning detectors via in-memory screen overrides.
        ctx = cos.OverworldContext(self.base_bytes)
        mutated = {m: [list(r) for r in ctx.screen_grid(m)] for m in (0x03, 0x04, 0x0D, 0x0F, 0x17)}
        mutated[0x03][24][4] = 0x0CE
        mutated[0x03][25][4] = 0x0D3   # CLIFF-CAP-ORDER
        mutated[0x0D][0][18] = 0x7C2   # CLIFF-BIOME-LEAK
        mutated[0x17][15][31] = 0x0C9  # CLIFF-UNFOOTED-BOTTOM above 0x152
        mutated[0x17][16][31] = 0x152
        mutated[0x0F][3][24] = 0x034   # CLIFF-SIDE-UNLIPPED against 0x158
        mutated[0x0F][3][25] = 0x158
        mutated[0x04][2][21] = 0x152   # CLIFF-EAST-LIP-MISSING-15B + CLIFF-CREST-UNPAIRED
        mutated[0x04][2][22] = 0x0D5
        mutated[0x04][2][23] = 0x7B9

        orig_cls = cos.OverworldContext

        class PatchedCtx(orig_cls):  # type: ignore[misc]
            def screen_grid(self, map_id: int) -> list[list[int]]:
                if map_id in mutated:
                    return mutated[map_id]
                return super().screen_grid(map_id)

        with mock.patch.object(ask.cos, "OverworldContext", PatchedCtx):
            syn_rep = ask.audit_kalyxo_snowpeak_cliffs(self.base_bytes)
        codes = {f["code"] for f in syn_rep["findings"]}
        self.assertTrue(
            {
                "CLIFF-CAP-ORDER",
                "CLIFF-BIOME-LEAK",
                "CLIFF-UNFOOTED-BOTTOM",
                "CLIFF-SIDE-UNLIPPED",
                "CLIFF-EAST-LIP-MISSING-15B",
                "CLIFF-CREST-UNPAIRED",
            }.issubset(codes),
            codes,
        )

    def test_tile8_cliff_pattern_audit(self) -> None:
        # Live ROM after snowpeak-cliff-strata-v1 has 0 Snowpeak Tile16 internal defects and 0 $03-$07 findings.
        rep8 = ask.audit_cliff_tile8_patterns(self.base_bytes)
        self.assertGreaterEqual(rep8["summary"]["scanned_map_count"], 35)
        self.assertEqual(rep8["tile16_internal_checks"], [])
        snow_rep = ask.audit_cliff_tile8_patterns(self.base_bytes, map_ids=list(range(0x03, 0x08)))
        self.assertEqual(snow_rep["summary"]["finding_count"], 0, snow_rep["findings"])

        map_codes = set(rep8["summary"]["by_code"].keys())
        self.assertTrue(
            {"STRATA-REPEAT-0C9", "STRATA-FOOT-PHASE"}.issubset(map_codes),
            map_codes,
        )
        self.assertEqual(rep8["seam_scores"]["kalyxo_0x3B"]["clean_0C9_above_158"], 5)
        self.assertEqual(rep8["seam_scores"]["kalyxo_0x3B"]["bad_158_above_0E3"], 11)
        self.assertEqual(rep8["seam_scores"]["snowpeak_0x2D"]["internal_7C3_scrambled"], 13)

        # Deterministically verify the 3 Snowpeak Tile16 detectors without breaking Lyra directory CRCs.
        import stage_snowpeak_cliff_strata as sscs

        t16_reverted = list(ask.sic.decode_tile16_table(self.base_bytes))
        for tid, (before_ws, _after_ws) in sscs.TILE16_PATCHES.items():
            t16_reverted[tid] = before_ws
        with mock.patch.object(ask.sic, "decode_tile16_table", return_value=t16_reverted):
            rev_rep = ask.audit_cliff_tile8_patterns(self.base_bytes, map_ids=list(range(0x03, 0x08)))
        rev_internal = {c["code"] for c in rev_rep["tile16_internal_checks"]}
        self.assertTrue(
            {"SNOW-T16-7C2-BL", "SNOW-T16-7C3-SCRAMBLED", "SNOW-CAVE-HEADER-MIX"}.issubset(rev_internal),
            rev_internal,
        )

    @unittest.skipUnless(PRE_STRATA_BACKUP.is_file(), "Requires pre-snowpeak-strata backup ROM")
    def test_snowpeak_strata_detectors_match_pre_fix_backup(self) -> None:
        rep = ask.audit_cliff_tile8_patterns(PRE_STRATA_BACKUP.read_bytes(), map_ids=list(range(0x03, 0x08)))
        internal_codes = {c["code"] for c in rep["tile16_internal_checks"]}
        self.assertTrue(
            {"SNOW-T16-7C2-BL", "SNOW-T16-7C3-SCRAMBLED", "SNOW-CAVE-HEADER-MIX"}.issubset(internal_codes),
            internal_codes,
        )
        map_codes = set(rep["summary"]["by_code"].keys())
        self.assertTrue({"SNOW-WALL-0X7C2", "SNOW-WALL-0X7C3"}.issubset(map_codes), map_codes)

    @unittest.skipUnless(PRE_CLIFF_FIX_BACKUP.is_file(), "Requires pre-cliff-fix backup ROM")
    def test_fix_lw_cliff_errors_plan_matches_pre_fix_backup(self) -> None:
        import fix_lw_cliff_errors as flce

        plan = flce.build_fix_plan(PRE_CLIFF_FIX_BACKUP.read_bytes())
        self.assertEqual(len(plan), 24)
        parents = {(item["map_id"], item["parent"], item["area_x"], item["area_y"]) for item in plan}
        self.assertIn((0x01, 0x00, 62, 31), parents)
        self.assertIn((0x27, 0x1E, 42, 46), parents)

    def test_craft_integrity_gate_catches_splits_bg_mismatch_and_unclosed_grass(self) -> None:
        base = [[0x307] * 32 for _ in range(32)]
        after = [row[:] for row in base]
        # 1) Split 2x2 tree (missing 0x328/0x331)
        after[4][4] = 0x329
        after[5][4] = 0x330
        # 2) Stacked 1-row Minish bridge (0x697 on 0x697)
        after[8][8] = 0x697
        after[9][8] = 0x697
        # 3) Grass-backed pond rim 0x6A1 sitting below olive ground 0x307
        after[12][12] = 0x6A1
        # 4) Unclosed grass fill 0x172 directly touching olive ground 0x307
        after[16][16] = 0x172

        findings = ask.audit_craft_integrity(base, after, 0x51)
        codes = {f["code"] for f in findings}
        self.assertEqual(codes, {"STAMP-SPLIT", "BG-MISMATCH", "GRASS-UNCLOSED"})


if __name__ == "__main__":
    unittest.main()
