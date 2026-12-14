#!/usr/bin/env python3
"""Unit tests for Scripts/Agents/swarm_health.py."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_AGENTS = REPO_ROOT / "Scripts" / "Agents"
if str(SCRIPTS_AGENTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_AGENTS))

import swarm_health as sh  # noqa: E402


class SwarmHealthTests(unittest.TestCase):
    def test_parse_etime_seconds_formats(self) -> None:
        self.assertEqual(sh.parse_etime_seconds("00:45"), 45)
        self.assertEqual(sh.parse_etime_seconds("30:00"), 1800)
        self.assertEqual(sh.parse_etime_seconds("01:02:03"), 3723)
        self.assertEqual(sh.parse_etime_seconds("2-01:00:05"), 2 * 86400 + 3605)
        self.assertIsNone(sh.parse_etime_seconds("invalid"))

    def test_detect_runaway_processes_filters_cpu_time_and_command(self) -> None:
        sample_ps = "\n".join([
            "23609 99.8 05:12:10 z3ed /Applications/yaze.app/Contents/MacOS/z3ed --mcp",
            "11111 95.0 00:05:00 z3ed /Applications/yaze.app/Contents/MacOS/z3ed --fast",
            "22222 12.0 10:00:00 python3 python3 worker.py",
            "33333 99.0 02:00:00 clang clang -O2 big.cc",
            "44444 88.5 45:30 Python /opt/homebrew/bin/python3 hung_job.py",
        ])
        flagged = sh.detect_runaway_processes(sample_ps)
        pids = [row["pid"] for row in flagged]
        self.assertEqual(pids, [23609, 44444])
        self.assertEqual(flagged[0]["elapsed_seconds"], 5 * 3600 + 12 * 60 + 10)

    def test_leases_and_heavy_locks_parsing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            leases_file = root / "leases.json"
            leases_file.write_text(json.dumps({
                "leases": [
                    {
                        "owner": "lane-a",
                        "scope": "sky",
                        "maps": ["$8C"],
                        "expires_at": "2099-01-01T00:00:00Z",
                    },
                    {
                        "owner": "lane-old",
                        "scope": "expired",
                        "expires_at": "2020-01-01T00:00:00Z",
                    },
                ],
            }), encoding="utf-8")
            leases = sh.collect_lane_leases(
                leases_file, now=datetime(2026, 11, 24, tzinfo=timezone.utc)
            )
            self.assertEqual(len(leases["active"]), 1)
            self.assertEqual(leases["active"][0]["owner"], "lane-a")
            self.assertEqual(leases["expired_count"], 1)

            mode_file = root / "build_mode"
            mode_file.write_text("desk\n", encoding="utf-8")
            live_lock = root / "heavy.lock"
            stale_lock = root / "mesen.lock"
            live_lock.mkdir()
            stale_lock.mkdir()
            (live_lock / "owner").write_text(json.dumps({"owner": "me", "pid": os.getpid()}), encoding="utf-8")
            (stale_lock / "owner").write_text(json.dumps({"owner": "ghost", "pid": 9999999}), encoding="utf-8")
            locks = sh.collect_heavy_locks(
                mode_file,
                lock_map={"heavy": [live_lock], "mesen": [stale_lock], "yaze-build": [root / "free.lock"]},
            )
            self.assertEqual(locks["mode"], "desk")
            self.assertEqual(locks["held_total"], 1)
            self.assertEqual(locks["stale_total"], 1)

    def test_collect_heavy_locks_respects_live_child_pid(self) -> None:
        dead_proc = subprocess.Popen(["/usr/bin/true"])
        dead_proc.wait()
        dead = dead_proc.pid
        hl = sh._load_heavy_lock()
        my_start = hl.process_start(os.getpid())
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            orphan_held = root / "heavy.lock"
            orphan_dead = root / "mesen.lock"
            orphan_reused = root / "mesen.lock.1"
            for slot in (orphan_held, orphan_dead, orphan_reused):
                slot.mkdir()
            (orphan_held / "owner").write_text(
                json.dumps({
                    "owner": "builder",
                    "purpose": "build",
                    "pid": dead,
                    "child_pid": os.getpid(),
                    "child_pid_start": my_start,
                }),
                encoding="utf-8",
            )
            (orphan_dead / "owner").write_text(
                json.dumps({"owner": "gone", "purpose": "old", "pid": dead, "child_pid": dead}),
                encoding="utf-8",
            )
            (orphan_reused / "owner").write_text(
                json.dumps({
                    "owner": "reused",
                    "purpose": "old",
                    "pid": dead,
                    "child_pid": os.getpid(),
                    "child_pid_start": "Mon Jan  1 00:00:00 2001",
                }),
                encoding="utf-8",
            )
            locks = sh.collect_heavy_locks(
                root / "no_mode",
                lock_map={"heavy": [orphan_held], "mesen": [orphan_dead, orphan_reused]},
            )
            self.assertEqual(locks["held_total"], 1)
            self.assertEqual(locks["stale_total"], 2)
            self.assertEqual(locks["lanes"]["heavy"]["held"], 1)
            self.assertEqual(locks["lanes"]["heavy"]["stale"], 0)
            self.assertEqual(locks["lanes"]["heavy"]["slots"][0]["state"], "held")
            self.assertEqual(locks["lanes"]["heavy"]["slots"][0]["child_pid"], os.getpid())
            self.assertEqual([s["state"] for s in locks["lanes"]["mesen"]["slots"]], ["stale", "stale"])

            bundle = root / "Bundle.yazeproj"
            bundle.mkdir()
            (bundle / "rom").write_bytes(b"ROM")
            empty_q = lambda lane: {"run_cap_s": 900, "holders": [], "queue": []}
            with patch.object(sh, "LOCK_SLOT_MAP", {"heavy": [orphan_held]}), patch.object(
                sh, "_fetch_json", return_value=(None, "offline")
            ):
                snap = sh.collect_swarm_health(
                    oos_repo=root / "no", yaze_repo=root / "no", bundle_dir=bundle,
                    leases_file=root / "none.json", build_mode_file=root / "no_mode",
                    runway_state_file=root / "none_runway.json",
                    codex_sessions_dir=root / "no-codex", brain_dir=root / "no-brain",
                    ps_output="", mesen_queue=sh.collect_mesen_queue(empty_q),
                    lakesnes_queue=sh.collect_lakesnes_queue(empty_q),
                    run_stalls={"available": True, "active_runs": 0, "no_progress_stalls": [],
                                "repeated_deaths": [], "long_queue_waits": [], "warnings": []},
                )
            self.assertEqual(snap["heavy_locks"]["held_total"], 1)
            self.assertEqual(snap["heavy_locks"]["stale_total"], 0)
            self.assertFalse(any("stale lock slot(s)" in w for w in snap["warnings"]))

    def test_collect_swarm_health_schema_worktrees_and_drift(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = root / "repo"
            wt = root / "wt-clean"
            subprocess.run(["git", "init", "-b", "master", str(repo)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@e.com"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True, capture_output=True)
            (repo / "README.md").write_text("hi\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "README.md"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-m", "init"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "worktree", "add", "-b", "merged-clean", str(wt), "master"], check=True, capture_output=True)

            bundle = root / "Bundle.yazeproj"
            (bundle / ".workspace" / "yaze" / "review_boards" / "b1").mkdir(parents=True)
            (bundle / ".workspace" / "yaze" / "review_boards" / "b1" / "board.json").write_text(
                json.dumps({"id": "b1", "factory_gate": {"passed": True, "strict": True}}),
                encoding="utf-8",
            )
            (bundle / "rom").write_bytes(b"LIVE")
            live_sha1 = hashlib.sha1(b"LIVE").hexdigest()

            def fake_fetch(url: str, timeout: float = 2.0):
                if "review-items" in url:
                    return ({
                        "total": 1,
                        "waiting": 1,
                        "items": [{
                            "id": "b1",
                            "board_id": "b1",
                            "waiting": True,
                            "tldr": "Crisp",
                            "changes": ["Bullet"],
                            "rom_diff": {"stale_vs_live": False},
                        }],
                    }, None)
                return ({"status": "ok", "rom_sha1": "0" * 40}, None)

            with patch.object(sh, "_fetch_json", side_effect=fake_fetch):
                snap = sh.collect_swarm_health(
                    oos_repo=repo,
                    yaze_repo=root / "no-yaze",
                    bundle_dir=bundle,
                    leases_file=root / "none.json",
                    build_mode_file=root / "none_mode",
                    codex_sessions_dir=root / "no-codex",
                    brain_dir=root / "no-brain",
                    ps_output="",
                    mesen_queue=sh.collect_mesen_queue(lambda lane: {"run_cap_s": 900, "holders": [], "queue": []}),
                )
            self.assertEqual(snap["schema"], "oos.swarm_health.v1")
            self.assertEqual(snap["services"]["live_rom_sha1"], live_sha1)
            self.assertTrue(snap["services"]["yaze_gateway"]["drifted"])
            self.assertEqual(snap["worktrees"]["oos"]["total"], 2)
            self.assertEqual(len(snap["worktrees"]["oos"]["prune_candidates"]), 1)
            self.assertFalse(snap["healthy"])
            txt = sh.render_text(snap)
            self.assertIn("SwarmHealth", txt)
            self.assertIn("drifted=True", txt)

    def test_runway_classification_and_non_blocking_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            state_path = root / "runway_state.json"
            state_path.write_text(
                json.dumps({
                    "mode": "expand",
                    "credits_pool": 20000,
                    "credits_remaining_est": 20000,
                    "credits_amber_threshold": 5000,
                    "credits_red_threshold": 2000,
                }),
                encoding="utf-8",
            )

            def _usage_payload(g_week: float, g_5h: float, p3_week: float = 0.0) -> dict:
                return {
                    "command": {
                        "data": {
                            "groups": [
                                {
                                    "name": "Gemini Models",
                                    "buckets": [
                                        {"id": "gemini-weekly", "remaining_fraction": g_week},
                                        {"id": "gemini-5h", "remaining_fraction": g_5h},
                                    ],
                                },
                                {
                                    "name": "Claude and GPT models",
                                    "buckets": [
                                        {"id": "3p-weekly", "remaining_fraction": p3_week},
                                    ],
                                },
                            ]
                        }
                    }
                }

            # GREEN
            green = sh.collect_runway(
                runway_state_file=state_path,
                usage_data=_usage_payload(0.65, 0.90, 0.50),
            )
            self.assertEqual(green["band"], "GREEN")
            self.assertEqual(green["mode"], "expand")

            # AMBER (today's ~1.59% weekly + 88.7% 5h + 20k credits)
            amber = sh.collect_runway(
                runway_state_file=state_path,
                usage_data=_usage_payload(0.0159, 0.887, 0.0),
            )
            self.assertEqual(amber["band"], "AMBER")
            self.assertIn("Orchestrator/Argon/Hydrogen", amber["advisory"])

            # RED via <= 10% 5h
            red_5h = sh.collect_runway(
                runway_state_file=state_path,
                usage_data=_usage_payload(0.50, 0.08, 0.0),
            )
            self.assertEqual(red_5h["band"], "RED")
            self.assertIn("LANDING_PACKET.md", red_5h["advisory"])

            # RED via <= red credit reserve even if weekly is higher
            state_path.write_text(
                json.dumps({
                    "mode": "consolidate",
                    "credits_pool": 20000,
                    "credits_remaining_est": 1500,
                    "credits_amber_threshold": 5000,
                    "credits_red_threshold": 2000,
                }),
                encoding="utf-8",
            )
            red_cr = sh.collect_runway(
                runway_state_file=state_path,
                usage_data=_usage_payload(0.80, 0.80, 0.0),
            )
            self.assertEqual(red_cr["band"], "RED")
            self.assertEqual(red_cr["mode"], "consolidate")

            # Verify AMBER/RED never pollutes blocking swarm_health warnings
            fake_repo = root / "missing_repo"
            bundle = root / "Bundle.yazeproj"
            bundle.mkdir()
            (bundle / "rom").write_bytes(b"ROM")
            with patch.object(sh, "_fetch_json", return_value=(None, "offline")):
                snap = sh.collect_swarm_health(
                    oos_repo=fake_repo,
                    yaze_repo=fake_repo,
                    bundle_dir=bundle,
                    leases_file=root / "none.json",
                    build_mode_file=root / "none_mode",
                    runway_state_file=state_path,
                    codex_sessions_dir=root / "no-codex",
                    brain_dir=root / "no-brain",
                    usage_data=_usage_payload(0.0159, 0.887, 0.0),
                    include_quota=True,
                    ps_output="",
                    mesen_queue=sh.collect_mesen_queue(lambda lane: {"run_cap_s": 900, "holders": [], "queue": []}),
                )
            self.assertEqual(snap["warnings"], [])
            txt = sh.render_text(snap)
            self.assertIn("Runway: band=RED mode=consolidate", txt)
            self.assertIn("RunwayAdvisory:", txt)


def _queue(holders, line=(), cap=900):
    return lambda lane: {"lane": lane, "mode": "laptop", "capacity": 1, "run_cap_s": cap,
                         "holders": list(holders), "queue": list(line)}


class MesenQueueTests(unittest.TestCase):
    def test_reports_line_length_and_holder(self) -> None:
        mq = sh.collect_mesen_queue(_queue(
            [{"owner": "d1", "purpose": "fall check", "held_s": 120, "overdue": False}],
            [{"owner": "d8", "ticket": "t1"}, {"owner": "act1", "ticket": "t2"}]))
        self.assertTrue(mq["available"])
        self.assertEqual(mq["queue_length"], 2)
        self.assertEqual(mq["overdue"], [])
        txt = sh._render_mesen_queue(mq)
        self.assertIn("holders=1 (d1 120s)", txt)
        self.assertIn("line=2", txt)
        self.assertIn("next=d8, act1", txt)

    def test_holder_past_cap_plus_grace_is_overdue(self) -> None:
        held = 900 + sh.MESEN_OVERDUE_GRACE_S + 1
        mq = sh.collect_mesen_queue(_queue([{"owner": "d1", "held_s": held, "overdue": False}]))
        self.assertEqual([h["owner"] for h in mq["overdue"]], ["d1"])
        self.assertIn("OVERDUE", sh._render_mesen_queue(mq))
        at_grace = sh.collect_mesen_queue(_queue([{"owner": "d1", "held_s": 960, "overdue": False}]))
        self.assertEqual(at_grace["overdue"], [])

    def test_expired_record_is_overdue_even_under_cap(self) -> None:
        mq = sh.collect_mesen_queue(_queue([{"owner": "x", "held_s": 10, "overdue": True}]))
        self.assertEqual(len(mq["overdue"]), 1)

    def test_queue_status_failure_is_reported_not_raised(self) -> None:
        def boom(lane):
            raise OSError("mutex busy")
        mq = sh.collect_mesen_queue(boom)
        self.assertFalse(mq["available"])
        self.assertIn("mutex busy", sh._render_mesen_queue(mq))

    def test_overdue_holder_becomes_a_warning(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = root / "Bundle.yazeproj"
            bundle.mkdir()
            (bundle / "rom").write_bytes(b"ROM")
            mq = sh.collect_mesen_queue(_queue([{"owner": "d1", "purpose": "p", "held_s": 5000}]))
            with patch.object(sh, "_fetch_json", return_value=(None, "offline")):
                snap = sh.collect_swarm_health(
                    oos_repo=root / "no", yaze_repo=root / "no", bundle_dir=bundle,
                    leases_file=root / "none.json", build_mode_file=root / "none_mode",
                    runway_state_file=root / "none_runway.json",
                    codex_sessions_dir=root / "no-codex", brain_dir=root / "no-brain",
                    ps_output="", mesen_queue=mq)
            self.assertEqual(snap["mesen_queue"]["queue_length"], 0)
            self.assertTrue(any("mesen holder d1 overdue" in w for w in snap["warnings"]))
            self.assertIn("MesenQueue:", sh.render_text(snap))


if __name__ == "__main__":
    unittest.main()
