#!/usr/bin/env python3
"""Regression tests for extrapolated dungeon wall-kit & palette combo rules."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "Scripts/Generate"))

import audit_wall_kit_combos as aw  # noqa: E402
import gen_wall_profiles as gw  # noqa: E402


class WallKitComboAuditTests(unittest.TestCase):
    def test_repo_kits_and_abyss_gbc_have_zero_errors(self):
        report = aw.audit_kits()
        errors = [f for f in report["findings"] if f["severity"] == "error"]
        self.assertEqual(errors, [], f"Unexpected wall-kit audit errors: {errors}")

    def test_glacia_blockset_0b_animated_sheet_is_5d(self):
        table = aw.parse_animated_sheet_table()
        self.assertGreaterEqual(len(table), 0x18)
        self.assertEqual(table[0x0B], 0x5D, "D5 Glacia blockset $0B must use $5D (not corrupted $5E)")

    def test_glacia_cave_art17_uses_alttp_trim_and_non_purple_pal24(self):
        wdoc = json.loads((gw.DATA_DIR / "glacia_cave_art17.words.json").read_text())
        cls = {gw.hx(k): [gw.hx(w) for w in v] for k, v in wdoc["classes"].items()}
        # Rev2 MC trimless curbs (a6fc4ab56 / 6d3c2e651): upper walls/corners on p5,
        # upper diagonals ($009-$010) on p3 $07A, lower walls on p3, lower diagonals on p4 $07A.
        self.assertEqual(cls[0x001][3] & 0x1FFF, (5 << 10) | 0x023)
        self.assertEqual(cls[0x061][3] & 0x1FFF, (5 << 10) | 0x052)
        self.assertEqual(cls[0x100][15] & 0x1FFF, (5 << 10) | 0x09A)
        self.assertEqual(cls[0x104][15] & 0x1FFF, (5 << 10) | 0x09E)
        for diag in range(0x009, 0x011):
            idx = 4 if (diag & 1) else 0
            self.assertEqual(cls[diag][idx] & 0x1FFF, (3 << 10) | 0x07A)
        self.assertEqual(cls[0x003][3] & 0x1FFF, (3 << 10) | 0x023)
        self.assertEqual(cls[0x063][3] & 0x1FFF, (3 << 10) | 0x052)
        for diag in range(0x011, 0x015):
            idx = 4 if (diag & 1) else 0
            self.assertEqual(cls[diag][idx] & 0x1FFF, (4 << 10) | 0x07A)

        # Cave-style outer corners $100-$103 have zero palace banister squares ($09E)
        for cid in (0x100, 0x101, 0x102, 0x103):
            self.assertFalse(any((w & 0x3FF) == 0x09E for w in cls[cid]), f"${cid:03X} still has banister $09E")
        # Lower cave corners $108-$10B do not duplicate outer-corner bevel cap at inner corner slot
        for cid, outer_idx, inner_idx in ((0x108, 0, 5), (0x109, 3, 6), (0x10A, 12, 9), (0x10B, 15, 10)):
            self.assertNotEqual(
                cls[cid][inner_idx] & 0x3FF,
                cls[cid][outer_idx] & 0x3FF,
                f"${cid:03X} duplicates outer corner cap at inner slot [{inner_idx}]",
            )

        kit = json.loads((gw.KITS_DIR / "glacia_cave_art17.kit.json").read_text())
        splices = {sp["first"]: [aw.snes_to_rgb(gw.hx(w)) for w in sp["words"]] for sp in kit["palette"]["splices"]}
        # Row 3 HIGH (23) and Row 4 HIGH (38): zero purple drift (R <= G) and monotonic luminance
        for start in (23, 38):
            self.assertIn(start, splices)
            rgbs = splices[start]
            self.assertEqual(len(rgbs), 7)
            for r, g, b in rgbs:
                self.assertLessEqual(r, g, f"Purple cast detected in splice {start}: {(r, g, b)}")
            lums = [aw.luma(c) for c in rgbs]
            self.assertEqual(lums, sorted(lums))
        # Row 7 LOW (75): bright monotonic sparkling ice ramp on indices 5..7 (offsets 4..6)
        self.assertIn(75, splices)
        r7 = splices[75]
        self.assertEqual(len(r7), 7)
        ice_lums = [aw.luma(c) for c in r7[4:7]]
        self.assertTrue(ice_lums[0] < ice_lums[1] < ice_lums[2])
        self.assertGreater(ice_lums[1], 140.0)

    def test_abyss_gbc_finale_is_gold_citadel(self):
        cfg = json.loads(aw.ABYSS_STYLES_JSON.read_text())
        finale = next(s for s in cfg["styles"] if s["name"] == "finale")
        pg = finale["donor"]["png_grid"]
        wpal = pg["wall_pal_rgb4"]
        # Gold walls: R > G > B on all three non-black shades
        for r, g, b in wpal[:3]:
            self.assertTrue(r > g > b, f"Expected gold wall shade, got {(r, g, b)}")
        # Lapis accent stays strictly on Row 2 LOW (Triforce dais), never leaking blue onto Row 2 HIGH walls
        self.assertEqual(finale.get("accent_half"), "low")

    def test_d3_kalyxo_upper_diagonals_split_families_a_and_b(self):
        # Commit 4c4836e19 intentionally splits D3 Kalyxo upper diagonals like vanilla ALTTP
        # (usdasm/bank_00.asm:4910-4955): $009-$00C use transparent marble rim $081 (pal 5),
        # while $00D-$010 use opaque cobble rim $09A (pal 3).
        for kname in ("d3_kalyxo_castle", "d3_kalyxo_main", "d3_kalyxo_throne_059"):
            kit = json.loads((gw.KITS_DIR / f"{kname}.kit.json").read_text(encoding="utf-8"))
            wdoc = json.loads((gw.DATA_DIR / f"{kname}.words.json").read_text(encoding="utf-8"))
            cls = {gw.hx(k): [gw.hx(w) for w in v] for k, v in wdoc["classes"].items()}
            cmap = {gw.hx(k): gw.hx(v) for k, v in kit.get("char_map", {}).items()}
            tt_map = {gw.hx(k): gw.hx(v) for k, v in kit.get("tile_types", {}).items()}
            for diag in range(0x009, 0x00D):
                idx = 4 if (diag & 1) else 0
                self.assertEqual(cls[diag][idx] & 0x1FFF, (5 << 10) | 0x081)
            for diag in range(0x00D, 0x011):
                idx = 4 if (diag & 1) else 0
                self.assertEqual(cls[diag][idx] & 0x1FFF, (3 << 10) | 0x09A)
            findings: list[dict] = []
            aw.inspect_rims(kname, cls, cmap, tt_map, aw.UPPER_RIM_SLOTS, "upper", findings)
            r2_errs = [
                f for f in findings
                if f["severity"] == "error" and f["rule"] == "R2_TRIM_DECAL_PALETTE_PARITY"
            ]
            self.assertEqual(r2_errs, [], f"Unexpected R2 errors for {kname}: {r2_errs}")

    def test_diagonal_r2_rejects_mixed_palettes_within_same_family(self):
        def diag_words(rim_map_pal: dict[int, tuple[int, int]]) -> dict[int, list[int]]:
            out: dict[int, list[int]] = {}
            for cid, (ch, pal) in rim_map_pal.items():
                w = (pal << 10) | ch
                out[cid] = [0, 0, 0, 0, w] if (cid & 1) else [w, 0, 0, 0, 0]
            return out

        tt_map = {0x081: 0x00, 0x09A: 0x00, 0x07A: 0x00}
        # Split across A ($009-$00C pal 5) and B ($00D-$010 pal 3) is valid.
        split_ok: list[dict] = []
        aw.inspect_rims(
            "synthetic",
            diag_words({
                0x009: (0x081, 5), 0x00A: (0x081, 5), 0x00B: (0x081, 5), 0x00C: (0x081, 5),
                0x00D: (0x09A, 3), 0x00E: (0x09A, 3), 0x00F: (0x09A, 3), 0x010: (0x09A, 3),
            }),
            {}, tt_map, aw.UPPER_RIM_SLOTS, "upper", split_ok,
        )
        self.assertEqual(split_ok, [])

        # Mixing palettes within any single diagonal family (A, B, or C) must still fail R2.
        for rim_slots, tier, fam, bad_map in (
            (aw.UPPER_RIM_SLOTS, "upper", "diag_a", {0x009: (0x081, 5), 0x00A: (0x081, 3)}),
            (aw.UPPER_RIM_SLOTS, "upper", "diag_b", {0x00D: (0x09A, 3), 0x00E: (0x09A, 5)}),
            (aw.LOWER_RIM_SLOTS, "lower", "diag_c", {0x011: (0x07A, 4), 0x012: (0x07A, 3)}),
        ):
            bad: list[dict] = []
            aw.inspect_rims("synthetic", diag_words(bad_map), {}, tt_map, rim_slots, tier, bad)
            self.assertEqual(len(bad), 1, f"Expected 1 R2 error for {fam}, got {bad}")
            self.assertEqual(bad[0]["rule"], "R2_TRIM_DECAL_PALETTE_PARITY")
            self.assertEqual(bad[0]["target"], f"synthetic:{tier}:{fam}")


if __name__ == "__main__":
    unittest.main()
