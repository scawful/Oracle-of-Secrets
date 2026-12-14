"""Unit tests for Scripts/Agents/daily_storage_guard.py."""
from __future__ import annotations

import os
import plistlib
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import daily_storage_guard as dsg  # noqa: E402

NOW = 1_800_000_000.0


def _set_age(path: Path, hours_ago: float) -> None:
    ts = NOW - hours_ago * 3600.0
    os.utime(path, (ts, ts))


class ClaudeTmpScanTests(unittest.TestCase):
    def test_dry_run_and_apply_respect_age_open_files_and_symlinks(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "s"
            root.mkdir()
            old_dead = root / "111"
            old_dead.mkdir()
            (old_dead / "f.txt").write_text("x")
            _set_age(old_dead / "f.txt", 30)
            _set_age(old_dead, 30)

            old_busy = root / "222"
            old_busy.mkdir()
            busy_file = old_busy / "active.txt"
            busy_file.write_text("y")
            _set_age(busy_file, 48)
            _set_age(old_busy, 48)

            recent = root / "333"
            recent.mkdir()
            _set_age(recent, 2)

            outside = Path(d) / "outside"
            outside.mkdir()
            _set_age(outside, 72)
            link = root / "444"
            link.symlink_to(outside)

            open_paths = {str(busy_file.resolve())}

            dry = dsg.scan_claude_tmp(
                root=root,
                min_age_hours=24.0,
                apply=False,
                now_ts=NOW,
                open_paths_fn=lambda: open_paths,
            )
            self.assertEqual([c["path"] for c in dry["candidates"]], [str(old_dead)])
            self.assertTrue(old_dead.exists())

            applied = dsg.scan_claude_tmp(
                root=root,
                min_age_hours=24.0,
                apply=True,
                now_ts=NOW,
                open_paths_fn=lambda: open_paths,
                recheck_dir_fn=lambda p: False,
            )
            self.assertEqual([r["path"] for r in applied["removed"]], [str(old_dead)])
            self.assertFalse(old_dead.exists())
            self.assertTrue(old_busy.exists())
            self.assertTrue(recent.exists())
            self.assertTrue(outside.exists())

    def test_fail_closed_when_lsof_unavailable_or_recheck_busy(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "s"
            root.mkdir()
            old_dir = root / "111"
            old_dir.mkdir()
            _set_age(old_dir, 48)

            closed = dsg.scan_claude_tmp(root=root, apply=True, now_ts=NOW, open_paths_fn=lambda: None)
            self.assertEqual(closed["status"], "fail_closed_lsof_unavailable")
            self.assertTrue(old_dir.exists())

            recheck_busy = dsg.scan_claude_tmp(
                root=root,
                apply=True,
                now_ts=NOW,
                open_paths_fn=lambda: set(),
                recheck_dir_fn=lambda p: True,
            )
            self.assertEqual(recheck_busy["removed"], [])
            self.assertEqual(recheck_busy["skipped"][0]["reason"], "busy_on_recheck")
            self.assertTrue(old_dir.exists())


class YazeReleaseScanTests(unittest.TestCase):
    def test_prunes_beyond_newest_3_while_protecting_symlinks_and_active_process(self):
        with tempfile.TemporaryDirectory() as d:
            yaze = Path(d) / "yaze"
            dev = yaze / "dev"
            rels = dev / "releases"
            rels.mkdir(parents=True)

            created = []
            for idx in range(6):
                r = rels / f"2026121{idx}-000000.abc{idx}"
                r.mkdir()
                _set_age(r, (6 - idx) * 10)  # idx 5 is newest, idx 0 is oldest
                created.append(r)

            # idx 0 is oldest, pinned as `previous`; idx 1 is in use by a live process; idx 2 is expired.
            (dev / "current").symlink_to(created[5])
            (dev / "previous").symlink_to(created[0])
            live_proc = [f"{created[1]}/yaze.app/Contents/MacOS/yaze --rom test.sfc"]

            dry = dsg.scan_yaze_releases(yaze_root=yaze, keep=3, apply=False, ps_fn=lambda: live_proc)
            self.assertEqual([c["path"] for c in dry["candidates"]], [str(created[2])])
            self.assertTrue(created[2].exists())

            applied = dsg.scan_yaze_releases(yaze_root=yaze, keep=3, apply=True, ps_fn=lambda: live_proc)
            self.assertEqual([r["path"] for r in applied["removed"]], [str(created[2])])
            self.assertFalse(created[2].exists())
            for keep_idx in (0, 1, 3, 4, 5):
                self.assertTrue(created[keep_idx].exists(), f"expected {created[keep_idx]} kept")

    def test_fail_closed_when_ps_unavailable(self):
        with tempfile.TemporaryDirectory() as d:
            yaze = Path(d) / "yaze"
            (yaze / "dev/releases/old").mkdir(parents=True)
            res = dsg.scan_yaze_releases(yaze_root=yaze, keep=1, apply=True, ps_fn=lambda: None)
            self.assertEqual(res["status"], "fail_closed_ps_unavailable")


class ReaperAndPlistTests(unittest.TestCase):
    def test_reaper_threshold_dry_run_and_apply(self):
        with tempfile.TemporaryDirectory() as d:
            reaper = Path(d) / "agent-storage-reaper"
            reaper.write_text("#!/bin/sh\nexit 0\n")

            above = dsg.maybe_run_reaper(free_gib=180.0, threshold_gib=150.0, reaper_path=reaper, apply=True)
            self.assertEqual(above["status"], "skipped_above_threshold")

            calls = []

            def fake_runner(cmd, **kw):
                calls.append(cmd)
                return SimpleNamespace(returncode=0, stdout="reaped", stderr="")

            dry = dsg.maybe_run_reaper(
                free_gib=120.0, threshold_gib=150.0, reaper_path=reaper, apply=False, runner=fake_runner
            )
            self.assertEqual(dry["status"], "would_invoke")
            self.assertEqual(calls, [])

            applied = dsg.maybe_run_reaper(
                free_gib=120.0, threshold_gib=150.0, reaper_path=reaper, apply=True, runner=fake_runner
            )
            self.assertEqual(applied["status"], "applied")
            self.assertEqual(calls, [[str(reaper), "apply", "--merged"]])

    def test_launchd_plist_is_valid_and_template_matches(self):
        raw = dsg.build_launchd_plist()
        parsed = plistlib.loads(raw)
        self.assertEqual(parsed["Label"], dsg.LAUNCHD_LABEL)
        self.assertIn("--apply", parsed["ProgramArguments"])
        self.assertFalse(parsed["RunAtLoad"])

        template = Path(__file__).resolve().parents[1] / "launchd/org.scawful.oracle.daily-storage-guard.plist"
        parsed_tpl = plistlib.loads(template.read_bytes())
        self.assertEqual(parsed_tpl["Label"], dsg.LAUNCHD_LABEL)
        self.assertIn("--apply", parsed_tpl["ProgramArguments"])


if __name__ == "__main__":
    unittest.main()
