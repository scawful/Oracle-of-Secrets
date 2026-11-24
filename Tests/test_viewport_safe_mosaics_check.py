#!/usr/bin/env python3
"""Unit tests for Scripts/Build/check_viewport_safe_mosaics.py."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
import check_viewport_safe_mosaics as cvsm  # noqa: E402


class CheckViewportSafeMosaicsTests(unittest.TestCase):
    def test_parse_asm_viewport_safe_pairs(self) -> None:
        pairs = cvsm.parse_viewport_safe_pairs(ROOT / "Overworld" / "special_overworld_transitions.asm")
        self.assertEqual(
            pairs,
            [
                (0x0E, 0x16),
                (0x1A, 0x22),
                (0x1D, 0x25),
                (0x22, 0x23),
                (0x2A, 0x32),
                (0x32, 0x33),
                (0x32, 0x3A),
                (0x33, 0x35),
            ],
        )
        for a, b in pairs:
            self.assertLess(a, b)

    def test_parser_rejects_missing_terminator(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "bad.asm"
            p.write_text(".ViewportSafePairs:\n  db $22, $23\n}\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                cvsm.parse_viewport_safe_pairs(p)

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
        pairs = cvsm.parse_viewport_safe_pairs(ROOT / "Overworld" / "special_overworld_transitions.asm")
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
        pairs = cvsm.parse_viewport_safe_pairs(ROOT / "Overworld" / "special_overworld_transitions.asm")
        rep = cvsm.verify_pairs(rom, pairs)
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["sheet_capacity"], cap)
        self.assertTrue(
            any("exceeding ROM sheet capacity" in e for e in rep["errors"]),
            f"Expected explicit sheet capacity error, got: {rep['errors']}",
        )


if __name__ == "__main__":
    unittest.main()
