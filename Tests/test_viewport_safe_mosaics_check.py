#!/usr/bin/env python3
"""Unit tests for Scripts/Build/check_viewport_safe_mosaics.py."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
import check_viewport_safe_mosaics as cvsm  # noqa: E402


class CheckViewportSafeMosaicsTests(unittest.TestCase):
    def test_parse_asm_viewport_safe_pairs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sample.asm"
            p.write_text(
                ".ViewportSafePairs:\n"
                "  db $0E, $16\n"
                "  db $22, $23\n"
                "  db $FF\n",
                encoding="utf-8",
            )
            pairs = cvsm.parse_viewport_safe_pairs(p)
            self.assertEqual(pairs, [(0x0E, 0x16), (0x22, 0x23)])
            for a, b in pairs:
                self.assertLess(a, b)

    def test_parser_rejects_missing_terminator(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bad.asm"
            p.write_text(".ViewportSafePairs:\n  db $22, $23\n}\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                cvsm.parse_viewport_safe_pairs(p)

    def test_adjacent_parents_exclude_wrap_and_internal_edges(self) -> None:
        ctx = mock.Mock()
        ctx.parent_and_size.side_effect = lambda m: (0 if m in (0, 1) else m, 0)
        pairs = cvsm.adjacent_parents(ctx, 0)
        self.assertNotIn((0, 0), pairs)
        self.assertNotIn((7, 8), pairs)
        self.assertNotIn((63, 64), pairs)
        self.assertIn((0, 2), pairs)

    def test_extended_palette_sets_and_aux_rows_match_the_game_loader(self) -> None:
        rom = bytearray(0x400000)
        # Vanilla set $01 and extended set $1F (aux_palette_extension PaletteSetLoader).
        rom[cvsm.VANILLA_PALETTE_SETS_PC + 4:cvsm.VANILLA_PALETTE_SETS_PC + 8] = b"\x00\x01\x07\xFF"
        rom[cvsm.VANILLA_PALETTE_SETS_PC + 0x1F * 4:cvsm.VANILLA_PALETTE_SETS_PC + 0x1F * 4 + 3] = b"\xFF\xFF\x03"
        rom[cvsm.EXTENDED_PALETTE_SETS_PC:cvsm.EXTENDED_PALETTE_SETS_PC + 4] = b"\x03\x81\x07\xFF"
        self.assertEqual(cvsm.palette_set_record(bytes(rom), 0x01), (0x00, 0x01, 0x07))
        self.assertEqual(cvsm.palette_set_record(bytes(rom), 0x1F), (0x03, 0xFF, 0x07))
        # Aux $00 and $03 share rows 0 and 2; only row 1 differs.
        for index, middle in ((0x00, b"\x11" * 14), (0x03, b"\x22" * 14)):
            base = cvsm.VANILLA_AUX_PC + index * 42
            rom[base:base + 42] = b"\x05" * 14 + middle + b"\x09" * 14
        r = bytes(rom)
        self.assertEqual([cvsm.aux_row_differs(r, 0x00, 0x03, row) for row in range(3)], [False, True, False])
        self.assertTrue(cvsm.aux_row_differs(r, 0x00, 0xFF, 0), "$FF keeps an unknown loaded set")
        self.assertFalse(cvsm.aux_row_differs(r, 0x03, 0x03, 1))

    def test_approved_bypass_and_missing_compiled_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "sample.asm"
            p.write_text(
                ".SmoothScrollBypassPairs:\n"
                "  db $23, $33\n"
                "  db $33, $3A\n"
                "  db $FF\n",
                encoding="utf-8",
            )
            self.assertEqual(cvsm.parse_viewport_safe_pairs(p, "SmoothScrollBypassPairs"),
                             [(0x23, 0x33), (0x33, 0x3A)])
        with self.assertRaisesRegex(ValueError, "missing edge-guard"):
            cvsm._compiled_policy(b"", "", [], [])

    def test_discovery_respects_early_guards_and_direction(self) -> None:
        def row(pair, *, main=False, overlay=False, explicit=False, exposure=False):
            side = {"vis_count": 256, "conflict_tiles": int(exposure)}
            ok = not any((main, overlay, explicit, exposure))
            return {"pair": [f"0x{x:02X}" for x in pair], "ok": ok,
                    "main_palette_diff": main, "overlay_diff": overlay,
                    "overlays": [255, 159 if overlay else 255],
                    "errors": [] if ok else ["guard or exposure"], "transfer_differences": ["pset"],
                    "borders": [{"a": "0x01", "b": "0x02", "axis": "H", "explicit_mosaic": explicit,
                                 "side_a": side, "side_b": side}]}
        listed = [(1, 2), (2, 3), (3, 4)]
        bypass = [(4, 5)]
        candidates = [row((1, 2), main=True), row((2, 3), exposure=True),
                      row((3, 4), explicit=True), row((4, 5), main=True),
                      row((5, 6)), row((6, 7), overlay=True)]
        intro = bytes([0, 1] + [0] * 62)
        with mock.patch.object(cvsm.g, "GrammarContext"), mock.patch.object(
            cvsm, "adjacent_parents", return_value=[]
        ), mock.patch.object(cvsm, "_compiled_policy", return_value=intro), mock.patch.object(
            cvsm, "verify_pairs", return_value={"pairs": candidates}
        ):
            result = cvsm.discover_pairs(b"", listed, bypass, "")
        self.assertFalse(result["ok"])
        self.assertEqual([r["classification"] for r in result["pairs"]], [
            "listed_inactive_early_guard", "listed_exposure", "listed_inactive_early_guard",
            "approved_bypass", "candidate_needs_camera", "excluded_static_checks"])
        self.assertEqual(candidates[0]["borders"][0]["earlier_mosaic_guards"], ["main_palette"])
        self.assertEqual(candidates[3]["borders"][0]["earlier_mosaic_guards"], [])
        directions = candidates[4]["borders"][0]["directions"]
        self.assertEqual([(d["heading"], d["part0_guard_allows_departure"]) for d in directions],
                         [("east", True), ("west", False)])

    def test_verify_against_live_or_local_rom_if_present(self) -> None:
        candidates = [
            Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"),
            ROOT / "Roms" / "oos168x.sfc",
        ]
        rom_path = None
        rom = b""
        for cand in candidates:
            if not cand.exists():
                continue
            data = cand.read_bytes()
            _, cap = cvsm.sic.global_sheet_table(data)
            if cap >= 255:
                rom_path = cand
                rom = data
                break
        if rom_path is None:
            self.skipTest("No local OOSG-enabled Oracle ROM available")
        pairs = [(0x0E, 0x16), (0x1A, 0x22), (0x1D, 0x25), (0x2A, 0x32), (0x32, 0x3A), (0x33, 0x35)]
        rep = cvsm.verify_pairs(rom, pairs)
        self.assertTrue(rep["ok"], f"Expected 0 conflicts on {rom_path}, got: {rep['errors']}")
        self.assertEqual(rep["sheet_capacity"], 255)
        # Negative test: known heavy-conflict pair ($23 <-> $2D Wayward <-> Tail Pond) MUST fail!
        bad_rep = cvsm.verify_pairs(rom, [(0x23, 0x2D)])
        self.assertFalse(bad_rep["ok"])
        self.assertTrue(any("visible conflicting tile" in e for e in bad_rep["errors"]))

    def test_unpatched_rom_missing_oosg_fails_closed(self) -> None:
        base_rom = ROOT / "Roms" / "oos168.sfc"
        if not base_rom.exists():
            self.skipTest("No unpatched Roms/oos168.sfc present")
        rom = base_rom.read_bytes()
        _, cap = cvsm.sic.global_sheet_table(rom)
        if cap >= 255:
            self.skipTest("Roms/oos168.sfc already has OOSG sheet table")
        pairs = [(0x0E, 0x16), (0x1A, 0x22), (0x1D, 0x25), (0x2A, 0x32), (0x32, 0x3A), (0x33, 0x35)]
        rep = cvsm.verify_pairs(rom, pairs)
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["sheet_capacity"], cap)
        self.assertTrue(
            any("exceeding ROM sheet capacity" in e for e in rep["errors"]),
            f"Expected explicit sheet capacity error, got: {rep['errors']}",
        )


if __name__ == "__main__":
    unittest.main()
