#!/usr/bin/env python3
"""Schema and dry-run validation for declarative suites under Tests/suites/."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests" / "native"))

import suite_runner as sr  # noqa: E402

SUITES_DIR = ROOT / "Tests" / "suites"
TEMPLATES_PATH = SUITES_DIR / "overworld_mechanic_templates.json"


class DeclarativeSuiteTemplatesTest(unittest.TestCase):
    def test_all_tracked_suites_pass_schema_validation(self) -> None:
        suite_files = sorted(SUITES_DIR.glob("*.json"))
        self.assertGreaterEqual(len(suite_files), 2)
        for path in suite_files:
            with self.subTest(suite=path.name):
                data = json.loads(path.read_text(encoding="utf-8"))
                checkpoints = sr.checkpoint_table(ROOT / data["checkpoints"])
                errors = sr.validate_suite(data, checkpoints)
                bad = {sid: errs for sid, errs in errors.items() if errs}
                self.assertEqual(bad, {}, f"Schema errors in {path.name}: {bad}")

    def test_overworld_mechanic_templates_dry_run_exits_zero(self) -> None:
        data = json.loads(TEMPLATES_PATH.read_text(encoding="utf-8"))
        ids = {s["id"] for s in data["scenarios"]}
        for required in (
            "tpl_goron_desert_d6_roundtrip",
            "tpl_shrine_power_b0_roundtrip",
            "tpl_deku_hover_burrow_no_grab_race",
            "tpl_deku_hover_vblank",
            "tpl_garo_mask_desert_form_state",
            "tpl_courage_shrine_a6_roundtrip",
        ):
            self.assertIn(required, ids)

        rc = sr.main(["--suite", str(TEMPLATES_PATH), "--dry-run", "--strict"])
        self.assertEqual(rc, 0)

    def test_vblank_budget_accepts_garo_and_goron_mechanics(self) -> None:
        checkpoints = sr.checkpoint_table(ROOT / "Data/debug/checkpoints.json")
        for mechanic in ("garo", "goron"):
            scenario = {
                "id": f"vblank_{mechanic}_smoke",
                "kind": "vblank_budget",
                "mechanic": mechanic,
                "area": 54,
                "via_room": 152,
                "frames": 60,
                "max_overruns": 0,
                "max_black_scanlines": 0,
                "jump_target": {"kind": "overworld", "id": 54, "x": 256, "y": 464},
            }
            self.assertEqual(sr.validate_scenario(scenario, checkpoints), [])


if __name__ == "__main__":
    unittest.main()
