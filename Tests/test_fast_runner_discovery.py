#!/usr/bin/env python3
"""Discovery contract for Tests/run_fast_tests.py (L347)."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import run_fast_tests as rft  # noqa: E402


def _rel(paths):
    return {p.relative_to(rft.REPO_ROOT).as_posix() for p in paths}


class FastRunnerDiscoveryTest(unittest.TestCase):
    def test_default_pattern_finds_tests_and_script_suites(self):
        found = _rel(rft.discover_test_files("test_*.py"))
        self.assertIn("Tests/test_fast_runner_discovery.py", found)
        self.assertIn("Scripts/QA/tests/test_savestate_guard.py", found)
        self.assertIn("Scripts/Agents/tests/test_rule_ledger.py", found)
        self.assertIn("Scripts/Build/tests/test_sprite_sheet_compat.py", found)

    def test_no_scripts_keeps_tests_dir_only(self):
        found = _rel(rft.discover_test_files("test_*.py", include_scripts=False))
        self.assertTrue(found)
        self.assertTrue(all(name.startswith("Tests/") for name in found), found)

    def test_repo_relative_pattern_selects_one_script_area(self):
        found = _rel(rft.discover_test_files("Scripts/QA/tests/test_savestate*.py"))
        self.assertEqual(
            found,
            {
                "Scripts/QA/tests/test_savestate_guard.py",
                "Scripts/QA/tests/test_savestate_guard_loaders.py",
            },
        )

    def test_runner_and_helpers_are_never_discovered(self):
        names = {p.name for p in rft.discover_test_files("*.py")}
        self.assertFalse(names & rft._SKIP_SELF_NAMES)


if __name__ == "__main__":
    unittest.main()
