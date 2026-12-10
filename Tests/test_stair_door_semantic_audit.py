"""Offline tests for stair_door_semantic_audit partner table."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "Scripts" / "Rooms"))

import stair_door_semantic_audit as audit  # noqa: E402


class StairAuditTests(unittest.TestCase):
    def test_mismatch_fails(self) -> None:
        findings = [
            {
                "rule": "spiral_stair_anchor_mismatch",
                "severity": "error",
                "room": 0x138,
                "partner": 0x139,
                "layer": 0,
                "host_tile": 0x001,
                "bx": 10,
                "by": 12,
                "bw": 2,
                "bh": 2,
                "message": "anchor mismatch",
            }
        ]
        report = audit.audit(
            rom=Path("/dev/null"),
            rooms=[0x138, 0x139],
            offline_findings=findings,
        )
        self.assertFalse(report["passed"])
        self.assertTrue(any(r["rule"] == "spiral_stair_anchor_mismatch" for r in report["partner_table"]))

    def test_clean_rooms_pass(self) -> None:
        report = audit.audit(
            rom=Path("/dev/null"),
            rooms=[0x56],
            offline_findings=[],
        )
        self.assertTrue(report["passed"])
        self.assertEqual(report["partner_table"][0]["rule"], "clean")


if __name__ == "__main__":
    unittest.main()
