#!/usr/bin/env python3
"""Unit tests for Scripts/Mesen2/reap_idle_showcases.py safety filters."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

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

    def test_active_lock_pids_protects_live_child_pid_when_wrapper_exited(self) -> None:
        dead_proc = subprocess.Popen(["/usr/bin/true"])
        dead_proc.wait()
        dead = dead_proc.pid
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            hl = ris._load_heavy_lock()
            self.assertIsNotNone(hl)
            child_start = hl.process_start(child.pid)
            my_start = hl.process_start(os.getpid())
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                orphan_slot = root / "mesen.lock"
                live_slot = root / "mesen.lock.1"
                stale_slot = root / "heavy.lock"
                reused_slot = root / "heavy.lock.1"
                for slot in (orphan_slot, live_slot, stale_slot, reused_slot):
                    slot.mkdir()
                (orphan_slot / "owner").write_text(
                    json.dumps({
                        "owner": "agent",
                        "pid": dead,
                        "child_pid": child.pid,
                        "child_pid_start": child_start,
                    }),
                    encoding="utf-8",
                )
                (live_slot / "owner").write_text(
                    json.dumps({
                        "owner": "agent",
                        "pid": os.getpid(),
                        "pid_start": my_start,
                        "child_pid": child.pid,
                        "child_pid_start": child_start,
                    }),
                    encoding="utf-8",
                )
                (stale_slot / "owner").write_text(
                    json.dumps({"owner": "gone", "pid": dead, "child_pid": dead}),
                    encoding="utf-8",
                )
                (reused_slot / "owner").write_text(
                    json.dumps({
                        "owner": "reused",
                        "pid": dead,
                        "child_pid": child.pid,
                        "child_pid_start": "Mon Jan  1 00:00:00 2001",
                    }),
                    encoding="utf-8",
                )

                protected = ris.active_lock_pids(lock_dirs=[orphan_slot])
                self.assertEqual(protected, {child.pid})
                self.assertFalse(ris.is_reapable_showcase_proc(
                    child.pid,
                    3600,
                    "Mesen",
                    "/Applications/Mesen2 OOS.app/Contents/MacOS/Mesen --instance oos-review-play cand.sfc",
                    protected_pids=protected,
                ))
                self.assertEqual(ris.active_lock_pids(lock_dirs=[live_slot]), {os.getpid(), child.pid})
                self.assertEqual(ris.active_lock_pids(lock_dirs=[stale_slot, reused_slot]), set())
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)

    def test_active_lock_pids_default_uses_env_lock_paths(self) -> None:
        dead_proc = subprocess.Popen(["/usr/bin/true"])
        dead_proc.wait()
        dead = dead_proc.pid
        hl = ris._load_heavy_lock()
        self.assertIsNotNone(hl)
        my_start = hl.process_start(os.getpid())
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mesen_lock = root / "mesen.lock"
            mesen_lock.mkdir()
            (mesen_lock / "owner").write_text(
                json.dumps({
                    "owner": "agent",
                    "pid": dead,
                    "child_pid": os.getpid(),
                    "child_pid_start": my_start,
                }),
                encoding="utf-8",
            )
            with patch.dict(
                os.environ,
                {"OOS_MESEN_LOCK": str(mesen_lock), "OOS_HEAVY_LOCK": str(root / "heavy.lock")},
            ), patch.object(hl, "MESEN_LOCK", hl.DEFAULT_MESEN_LOCK), patch.object(
                hl, "LOCK", hl.DEFAULT_HEAVY_LOCK
            ):
                self.assertEqual(ris.active_lock_pids(), {os.getpid()})


if __name__ == "__main__":
    unittest.main()
