"""Unit tests for Scripts/Agents/daily_storage_guard.py."""
from __future__ import annotations

import os
import plistlib
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import daily_storage_guard as dsg  # noqa: E402


def _set_mtime_only(path: Path, ts: float) -> None:
    os.utime(path, (ts, ts))


class ClaudeTmpScanTests(unittest.TestCase):
    def test_dry_run_quarantine_and_aged_quarantine_purge(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "s"
            root.mkdir()
            old_dead = root / "111"
            old_dead.mkdir()
            (old_dead / "stdout.log").write_text("x")

            old_busy = root / "222"
            old_busy.mkdir()
            busy_file = old_busy / "active.txt"
            busy_file.write_text("y")

            outside = Path(d) / "outside"
            outside.mkdir()
            link = root / "444"
            link.symlink_to(outside)

            open_paths = {str(busy_file.resolve())}
            # Advance synthetic clock 200h past real creation ctime/mtime (>= 168h default).
            t_future = time.time() + 200 * 3600.0

            dry = dsg.scan_claude_tmp(
                root=root,
                apply=False,
                now_ts=t_future,
                open_paths_fn=lambda: open_paths,
                ps_fn=lambda: [],
                worktree_paths_fn=lambda: set(),
            )
            self.assertEqual([c["path"] for c in dry["candidates"]], [str(old_dead)])
            self.assertEqual(dry["candidates"][0]["action"], "would_quarantine")
            self.assertTrue(old_dead.exists())

            # First apply quarantines atomically instead of hard-deleting.
            applied = dsg.scan_claude_tmp(
                root=root,
                apply=True,
                now_ts=t_future,
                open_paths_fn=lambda: open_paths,
                recheck_dir_fn=lambda p: False,
                ps_fn=lambda: [],
                worktree_paths_fn=lambda: set(),
            )
            self.assertEqual([q["path"] for q in applied["quarantined"]], [str(old_dead)])
            self.assertEqual(applied["removed"], [])
            self.assertFalse(old_dead.exists())
            q_path = Path(applied["quarantined"][0]["quarantine_path"])
            self.assertTrue(q_path.is_dir())
            self.assertTrue((q_path / "stdout.log").is_file())
            self.assertTrue(old_busy.exists())
            self.assertTrue(outside.exists())

            # 48h after quarantine (still < 168h retention): quarantine entry must remain.
            t_mid = t_future + 48 * 3600.0
            mid = dsg.scan_claude_tmp(
                root=root,
                apply=True,
                now_ts=t_mid,
                open_paths_fn=lambda: open_paths,
                recheck_dir_fn=lambda p: False,
                ps_fn=lambda: [],
                worktree_paths_fn=lambda: set(),
            )
            self.assertEqual(mid["removed"], [])
            self.assertTrue(q_path.exists())

            # 200h after quarantine (>= 168h retention): quarantine entry is now purged.
            t_purge = t_future + 200 * 3600.0
            purged = dsg.scan_claude_tmp(
                root=root,
                apply=True,
                now_ts=t_purge,
                open_paths_fn=lambda: open_paths,
                recheck_dir_fn=lambda p: False,
                ps_fn=lambda: [],
                worktree_paths_fn=lambda: set(),
            )
            self.assertEqual([r["path"] for r in purged["removed"]], [str(q_path)])
            self.assertFalse(q_path.exists())

    def test_quarantine_toctou_restores_dir_if_protected_file_appears(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "s"
            root.mkdir()
            target = root / "race_dir"
            target.mkdir()
            (target / "tmp.log").write_text("ok")
            t_future = time.time() + 200 * 3600.0

            calls = {"n": 0}

            def racing_recheck(p: Path) -> bool:
                calls["n"] += 1
                # Pre-rename check returns False; post-rename check simulates a .sfc landing inside!
                if calls["n"] == 2:
                    (p / "late_cart.sfc").write_bytes(b"rom")
                return False

            res = dsg.scan_claude_tmp(
                root=root,
                apply=True,
                now_ts=t_future,
                open_paths_fn=lambda: set(),
                recheck_dir_fn=racing_recheck,
                ps_fn=lambda: [],
                worktree_paths_fn=lambda: set(),
            )
            self.assertEqual(res["quarantined"], [])
            self.assertTrue(target.is_dir())
            self.assertTrue((target / "late_cart.sfc").is_file())
            self.assertTrue(
                res["skipped"][0]["reason"].startswith("quarantine_recheck_restored:protected_content:.sfc:")
            )

    def test_fail_closed_when_lsof_ps_worktree_unavailable_or_recheck_busy(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "s"
            root.mkdir()
            old_dir = root / "111"
            old_dir.mkdir()
            t_future = time.time() + 200 * 3600.0

            closed_lsof = dsg.scan_claude_tmp(
                root=root, apply=True, now_ts=t_future,
                open_paths_fn=lambda: None, ps_fn=lambda: [], worktree_paths_fn=lambda: set(),
            )
            self.assertEqual(closed_lsof["status"], "fail_closed_lsof_unavailable")
            self.assertTrue(old_dir.exists())

            closed_ps = dsg.scan_claude_tmp(
                root=root, apply=True, now_ts=t_future,
                open_paths_fn=lambda: set(), ps_fn=lambda: None, worktree_paths_fn=lambda: set(),
            )
            self.assertEqual(closed_ps["status"], "fail_closed_ps_unavailable")
            self.assertTrue(old_dir.exists())

            closed_wt = dsg.scan_claude_tmp(
                root=root, apply=True, now_ts=t_future,
                open_paths_fn=lambda: set(), ps_fn=lambda: [], worktree_paths_fn=lambda: None,
            )
            self.assertEqual(closed_wt["status"], "fail_closed_worktree_list_unavailable")
            self.assertTrue(old_dir.exists())

            recheck_busy = dsg.scan_claude_tmp(
                root=root,
                apply=True,
                now_ts=t_future,
                open_paths_fn=lambda: set(),
                recheck_dir_fn=lambda p: True,
                ps_fn=lambda: [],
                worktree_paths_fn=lambda: set(),
            )
            self.assertEqual(recheck_busy["quarantined"], [])
            self.assertEqual(recheck_busy["skipped"][0]["reason"], "busy_on_recheck")
            self.assertTrue(old_dir.exists())

    def test_protects_all_denylist_variants_worktrees_symlinks_ps_and_cap(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "s"
            root.mkdir()

            def _mk_file(sub: str, rel: str, content: bytes = b"x") -> Path:
                top = root / sub
                p = top / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(content)
                return top

            def _mk_dir(sub: str, rel: str) -> Path:
                top = root / sub
                (top / rel).mkdir(parents=True, exist_ok=True)
                return top

            protected_dirs = [
                _mk_file("01_deep_sfc", "a/b/c/oos168x.sfc"),
                _mk_file("02_sfc_bak", "oos168x.sfc.bak"),
                _mk_file("03_sfc_gz", "oos168x.sfc.gz"),
                _mk_file("04_srm_pre", "oos.srm.pre-reset"),
                _mk_dir("05_yazeproj_rollback", "b93proj.yazeproj.rollback-20261214"),
                _mk_dir("06_bare_git", "oracle.git"),
                _mk_file("07_git_file", "wt/.git", b"gitdir: /somewhere\n"),
                _mk_file("08_sav", "save.sav"),
                _mk_file("09_mst", "oos.mst"),
                _mk_file("10_state", "slot.state"),
                _mk_file("11_zip", "roms.zip"),
                _mk_file("12_7z", "pack.7z"),
                _mk_file("13_mp4", "promo.mp4"),
                _mk_file("14_avi", "capture.avi"),
                _mk_file("15_wav", "audio.wav"),
                _mk_file("16_mkv", "clip.mkv"),
                _mk_file("17_upper_sfc", "OOS168X.SFC"),
            ]

            # Registered git worktree path (without .git file)
            d_regwt = root / "18_regwt"
            reg_child = d_regwt / "scratchpad" / "w480"
            reg_child.mkdir(parents=True)
            (reg_child / "notes.txt").write_text("hi")
            protected_dirs.append(d_regwt)

            # Symlink inside candidate dir
            d_sym = root / "19_symlink"
            d_sym.mkdir()
            sym_target = Path(d) / "real.txt"
            sym_target.write_text("keep")
            (d_sym / "link.txt").symlink_to(sym_target)
            protected_dirs.append(d_sym)

            # Active process referencing dir in ps command line
            d_proc = root / "20_active_ps"
            d_proc.mkdir()
            (d_proc / "tmp.log").write_text("running")
            protected_dirs.append(d_proc)

            # Exceeds scan entry cap (fail closed)
            d_capped = root / "21_capped"
            d_capped.mkdir()
            for i in range(6):
                (d_capped / f"f{i}.txt").write_text("x")
            protected_dirs.append(d_capped)

            # Unaffected control: genuinely disposable plain .log-only dir
            d_ok = root / "22_disposable"
            d_ok.mkdir()
            (d_ok / "stdout.log").write_text("done")

            procs = [f"/usr/bin/python3 helper.py --dir {d_proc}"]
            worktrees = {reg_child.resolve()}
            t_future = time.time() + 200 * 3600.0

            dry = dsg.scan_claude_tmp(
                root=root,
                apply=False,
                now_ts=t_future,
                open_paths_fn=lambda: set(),
                ps_fn=lambda: procs,
                worktree_paths_fn=lambda: worktrees,
                max_entries=5,
            )
            self.assertEqual([c["path"] for c in dry["candidates"]], [str(d_ok)])

            applied = dsg.scan_claude_tmp(
                root=root,
                apply=True,
                now_ts=t_future,
                open_paths_fn=lambda: set(),
                recheck_dir_fn=lambda p: False,
                ps_fn=lambda: procs,
                worktree_paths_fn=lambda: worktrees,
                max_entries=5,
            )
            self.assertEqual([q["path"] for q in applied["quarantined"]], [str(d_ok)])
            self.assertFalse(d_ok.exists())
            for kept in protected_dirs:
                self.assertTrue(kept.exists(), f"protected dir must not be quarantined: {kept.name}")

    def test_tmp_alias_liveness_ctime_fresh_and_168h_idle_session_protection(self):
        # 1. `/tmp` <-> `/private/tmp` alias check in ps & lsof helpers (fixture H2)
        priv = Path("/private/tmp/claude-501/s/999999")
        self.assertTrue(dsg._path_in_running_commands(priv, ["/bin/sh -c 'ls /tmp/claude-501/s/999999/out'"]))
        self.assertTrue(dsg._path_is_busy(priv, {"/tmp/claude-501/s/999999/scratchpad/run.log"}))
        self.assertFalse(dsg._path_in_running_commands(priv, ["/bin/sh -c 'ls /tmp/claude-501/s/888888/out'"]))

        # 2. End-to-end ctime-fresh (I_ctime_fresh) & 48h idle session (M_scratchpad_live) vs control
        with tempfile.TemporaryDirectory(dir="/private/tmp") as d:
            root = Path(d) / "s"
            root.mkdir()

            # I_ctime_fresh: mtime backdated -300h, but real POSIX ctime is NOW.
            d_ctime = root / "I_ctime_fresh"
            d_ctime.mkdir()
            f_ctime = d_ctime / "backdated.log"
            f_ctime.write_text("copied with cp -p")
            backdated = time.time() - 300 * 3600.0
            _set_mtime_only(f_ctime, backdated)
            _set_mtime_only(d_ctime, backdated)

            # H2_tmp_alias: live process references via /tmp/... instead of /private/tmp/...
            d_h2 = root / "H2_tmp_alias"
            d_h2.mkdir()
            (d_h2 / "run.log").write_text("live")
            alias_path = str(d_h2.resolve()).replace("/private/tmp/", "/tmp/", 1)

            # M_scratchpad_live: idle session scratchpad (48h old under default 168h window)
            d_idle = root / "M_scratchpad_live"
            (d_idle / "scratchpad").mkdir(parents=True)
            (d_idle / "scratchpad" / "note.log").write_text("idle")

            # Check at +48h: I_ctime_fresh (48h by ctime), M_scratchpad_live (48h), and H2 are ALL spared.
            t_48h = time.time() + 48 * 3600.0
            res_48 = dsg.scan_claude_tmp(
                root=root,
                apply=False,
                now_ts=t_48h,
                open_paths_fn=lambda: set(),
                ps_fn=lambda: [f"/bin/sh -c 'cat {alias_path}/run.log'"],
                worktree_paths_fn=lambda: set(),
            )
            self.assertEqual(res_48["candidates"], [])

            # Check at +200h: H2_tmp_alias is STILL spared by /tmp alias in ps, while idle/backdated age out.
            t_200h = time.time() + 200 * 3600.0
            res_200 = dsg.scan_claude_tmp(
                root=root,
                apply=False,
                now_ts=t_200h,
                open_paths_fn=lambda: set(),
                ps_fn=lambda: [f"/bin/sh -c 'cat {alias_path}/run.log'"],
                worktree_paths_fn=lambda: set(),
            )
            cand_names = {Path(c["path"]).name for c in res_200["candidates"]}
            self.assertNotIn("H2_tmp_alias", cand_names)
            self.assertIn("M_scratchpad_live", cand_names)
            self.assertIn("I_ctime_fresh", cand_names)


class YazeReleaseScanTests(unittest.TestCase):
    def test_prunes_beyond_newest_3_while_protecting_symlinks_active_process_and_lsof_recheck(self):
        with tempfile.TemporaryDirectory() as d:
            yaze = Path(d) / "yaze"
            dev = yaze / "dev"
            rels = dev / "releases"
            rels.mkdir(parents=True)

            now = time.time()
            created = []
            for idx in range(6):
                r = rels / f"2026121{idx}-000000.abc{idx}"
                r.mkdir()
                _set_mtime_only(r, now - (6 - idx) * 36000.0)  # idx 5 is newest, idx 0 is oldest
                created.append(r)

            # idx 0 is oldest, pinned as `previous`; idx 1 is in use by a live process; idx 2 is expired.
            (dev / "current").symlink_to(created[5])
            (dev / "previous").symlink_to(created[0])
            live_proc = [f"{created[1]}/yaze.app/Contents/MacOS/yaze --rom test.sfc"]

            dry = dsg.scan_yaze_releases(yaze_root=yaze, keep=3, apply=False, ps_fn=lambda: live_proc)
            self.assertEqual([c["path"] for c in dry["candidates"]], [str(created[2])])
            self.assertTrue(created[2].exists())

            # Busy on lsof recheck prevents deletion
            busy = dsg.scan_yaze_releases(
                yaze_root=yaze, keep=3, apply=True, ps_fn=lambda: live_proc, recheck_dir_fn=lambda p: True
            )
            self.assertEqual(busy["removed"], [])
            self.assertEqual(busy["skipped"][0]["reason"], "busy_on_recheck")
            self.assertTrue(created[2].exists())

            # Clean lsof + ps recheck removes expired idx 2
            applied = dsg.scan_yaze_releases(
                yaze_root=yaze, keep=3, apply=True, ps_fn=lambda: live_proc, recheck_dir_fn=lambda p: False
            )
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

    def test_launchd_plist_is_dry_run_pinned_and_template_matches(self):
        raw = dsg.build_launchd_plist()
        parsed = plistlib.loads(raw)
        self.assertEqual(parsed["Label"], dsg.LAUNCHD_LABEL)
        argv = parsed["ProgramArguments"]
        self.assertIn("--dry-run", argv)
        self.assertIn("--json", argv)
        self.assertIn("--reaper-threshold-gib", argv)
        self.assertIn("0", argv)
        self.assertNotIn("--apply", argv)
        self.assertIn(".local/share/oracle-storage-guard/current/daily_storage_guard.py", argv[3])
        self.assertNotIn("oracle-of-secrets/Scripts", argv[3])
        self.assertFalse(parsed["RunAtLoad"])

        template = Path(__file__).resolve().parents[1] / "launchd/org.scawful.oracle.daily-storage-guard.plist"
        parsed_tpl = plistlib.loads(template.read_bytes())
        self.assertEqual(parsed_tpl["Label"], dsg.LAUNCHD_LABEL)
        self.assertEqual(parsed_tpl["ProgramArguments"], argv)
        self.assertFalse(parsed_tpl["RunAtLoad"])


if __name__ == "__main__":
    unittest.main()
