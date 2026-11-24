#!/usr/bin/env python3
"""Unit tests for Scripts/Mesen2/reap_idle_showcases.py safety filters."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

MESEN_SCRIPTS = Path(__file__).resolve().parents[1] / "Scripts" / "Mesen2"
if str(MESEN_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(MESEN_SCRIPTS))

import reap_idle_showcases as ris  # noqa: E402


class ReapIdleShowcasesTests(unittest.TestCase):
    def test_never_touches_oos_rc_play_headless_or_active_lock(self) -> None:
        self.assertFalse(ris.is_reapable_showcase_proc(
            101, 5000, "Mesen",
            "/Applications/Mesen2 OOS.app/Contents/MacOS/Mesen --instance oos-rc-play Roms/oos168x.sfc",
        ))
        self.assertFalse(ris.is_reapable_showcase_proc(
            102, 5000, "Mesen",
            "/Applications/Mesen2 OOS.app/Contents/MacOS/Mesen cand.sfc --headless",
        ))
        self.assertFalse(ris.is_reapable_showcase_proc(
            103, 5000, "Mesen",
            "/Applications/Mesen2 OOS.app/Contents/MacOS/Mesen --instance oos-review-play cand.sfc",
            protected_pids={103},
        ))
        self.assertFalse(ris.is_reapable_showcase_proc(
            104, 600, "Mesen",
            "/Applications/Mesen2 OOS.app/Contents/MacOS/Mesen --instance oos-review-play cand.sfc",
            min_age_seconds=1800,
        ))
        self.assertTrue(ris.is_reapable_showcase_proc(
            105, 3600, "Mesen",
            "/Applications/Mesen2 OOS.app/Contents/MacOS/Mesen --source planning-board --instance oos-review-play cand.sfc",
            min_age_seconds=1800,
        ))


if __name__ == "__main__":
    unittest.main()
