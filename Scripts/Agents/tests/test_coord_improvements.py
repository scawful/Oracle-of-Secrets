#!/usr/bin/env python3
"""Unit tests for Coordination Improvements #2-#5.

Covers:
  - Scripts/Agents/static_room_preflight.py
  - Scripts/Agents/landing_manifest.py (--holds-file & --cleanup-audit)
  - Scripts/Agents/swarm_health.py (session_hygiene)
  - Scripts/Agents/inbox_lint.py
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

SCRIPTS_AGENTS = Path(__file__).resolve().parents[1]
if str(SCRIPTS_AGENTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_AGENTS))

import inbox_lint as il  # noqa: E402
import landing_manifest as lm  # noqa: E402
import static_room_preflight as srp  # noqa: E402
import swarm_health as sh  # noqa: E402


def _make_fake_z3ed(path: Path, *, mode: str = "pass") -> Path:
    script = f"""#!/usr/bin/env python3
import json
import sys

args = sys.argv[1:]
mode = {mode!r}

if args == ["--list-commands"]:
    if mode == "help_fallback":
        sys.exit(1)
    print("  dungeon-doctor [dungeon] - Doctor")
    print("  dungeon-object-validate [dungeon] - Object validate")
    if mode != "no_audit":
        print("  dungeon-design-audit [dungeon] - Design audit")
    sys.exit(0)

if len(args) >= 2 and args[0] == "help":
    cmd = args[1]
    if mode == "help_fallback" and cmd in ("dungeon-doctor", "dungeon-object-validate"):
        print(f"Help for {{cmd}}")
        sys.exit(0)
    print(f"Unknown command: {{cmd}}")
    sys.exit(1)

cmd = args[0] if args else ""
room_arg = next((a.split("=", 1)[1] for a in args if a.startswith("--room=")), None)
rooms_arg = next((a.split("=", 1)[1] for a in args if a.startswith("--rooms=")), None)

if cmd == "dungeon-doctor":
    err_rooms = 1 if mode == "doctor_error" else 0
    warn_rooms = 1 if mode == "warn_only" else 0
    findings = []
    if mode == "warn_only":
        findings.append({{"severity": "warning", "room": room_arg or "0x56", "message": "low torch count"}})
    if mode == "doctor_error":
        findings.append({{"severity": "error", "room": room_arg or "0x56", "message": "object limit"}})
    print(json.dumps({{
        "total_rooms": 1 if room_arg else 2,
        "valid_rooms": 1 - err_rooms,
        "warning_rooms": warn_rooms,
        "error_rooms": err_rooms,
        "findings": findings,
    }}))
    sys.exit(0)

if cmd == "dungeon-object-validate":
    mismatches = 2 if mode == "obj_mismatch" else 0
    print(json.dumps({{
        "room_id": room_arg or "ALL",
        "object_count": 10,
        "mismatch_count": mismatches,
        "empty_traces": 0,
        "expected_empty_traces": 0,
        "negative_offsets": 3,
    }}))
    sys.exit(0)

if cmd == "dungeon-design-audit":
    requested = len(rooms_arg.split(",")) if rooms_arg else 2
    audited = 1 if mode == "scope_drop" else requested
    err_cnt = 2 if mode == "audit_error_rc0" else 0
    findings = []
    if err_cnt:
        findings.append({{"severity": "error", "room": "0x56", "rule": "door_seam", "message": "broken door"}})
    print(json.dumps({{"Dungeon Design Audit": {{
        "rooms_requested": requested,
        "rooms_audited": audited,
        "error_count": err_cnt,
        "warning_count": 0,
        "load_errors": [],
        "findings": findings,
    }}}}))
    sys.exit(0)

sys.exit(1)
"""
    path.write_text(script, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def _init_git_repo(repo: Path) -> None:
    subprocess.run(["git", "init", "-b", "master", str(repo)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@e.com"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True, capture_output=True)


def _git_commit(
    repo: Path,
    rel_path: str,
    content: str,
    message: str,
    *,
    commit_dt: datetime | None = None,
) -> str:
    target = repo / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", rel_path], check=True, capture_output=True)
    env = os.environ.copy()
    if commit_dt is not None:
        iso = commit_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        env["GIT_AUTHOR_DATE"] = iso
        env["GIT_COMMITTER_DATE"] = iso
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-m", message],
        check=True,
        capture_output=True,
        env=env,
    )
    proc = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip()


class StaticRoomPreflightTests(unittest.TestCase):
    def test_parse_room_ids_formats(self) -> None:
        self.assertEqual(srp.parse_room_ids(["0x56, $57", "88", "0x56"]), [0x56, 0x57, 0x58])
        with self.assertRaises(ValueError):
            srp.parse_room_ids(["not_a_room"])

    def test_preflight_pass_fail_probe_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            rom = root / "test.sfc"
            rom.write_bytes(b"\x00" * 64)

            z3_pass = _make_fake_z3ed(root / "z3ed-pass", mode="pass")
            manifest = root / "scope.json"
            manifest.write_text(json.dumps({"rom": str(rom), "rooms": ["$56", "0x57"]}), encoding="utf-8")

            rc_pass = srp.main(["--manifest", str(manifest), "--z3ed", str(z3_pass), "--json"])
            self.assertEqual(rc_pass, 0)
            rep_pass = srp.run_preflight(rom=rom, rooms=[0x56, 0x57], z3ed=z3_pass)
            self.assertTrue(rep_pass["passed"])
            self.assertEqual(len(rep_pass["checks"]["dungeon-doctor"]["runs"]), 2)
            self.assertEqual(len(rep_pass["checks"]["dungeon-object-validate"]["runs"]), 2)
            self.assertEqual(rep_pass["checks"]["dungeon-design-audit"]["rooms_audited"], 2)

            # dungeon-design-audit exits 0 with error_count=2 -> preflight must fail (exit 1)
            z3_audit_err = _make_fake_z3ed(root / "z3ed-audit-err", mode="audit_error_rc0")
            rc_err = srp.main(["--rom", str(rom), "--rooms", "0x56", "--z3ed", str(z3_audit_err), "--json"])
            self.assertEqual(rc_err, 1)

            # silent scope drop -> preflight must fail
            z3_drop = _make_fake_z3ed(root / "z3ed-drop", mode="scope_drop")
            rep_drop = srp.run_preflight(rom=rom, rooms=[0x56, 0x57], z3ed=z3_drop)
            self.assertFalse(rep_drop["passed"])

            # older z3ed without dungeon-design-audit or --list-commands -> graceful fallback
            z3_help = _make_fake_z3ed(root / "z3ed-help", mode="help_fallback")
            rep_help = srp.run_preflight(rom=rom, rooms=[0x56], z3ed=z3_help)
            self.assertTrue(rep_help["passed"])
            self.assertEqual(rep_help["probe"]["probe_method"], "help-fallback")
            self.assertEqual(rep_help["checks"]["dungeon-design-audit"]["status"], "skipped_unsupported")

            # warnings pass with default / --allow-warnings, fail with --fail-on-warnings
            z3_warn = _make_fake_z3ed(root / "z3ed-warn", mode="warn_only")
            self.assertEqual(
                srp.main(["--rom", str(rom), "--rooms", "0x56", "--z3ed", str(z3_warn), "--allow-warnings"]),
                0,
            )
            self.assertEqual(
                srp.main(["--rom", str(rom), "--rooms", "0x56", "--z3ed", str(z3_warn), "--fail-on-warnings"]),
                1,
            )


class LandingManifestHoldsAndCleanupTests(unittest.TestCase):
    def test_branch_holds_move_tier_a_to_tier_b(self) -> None:
        now = datetime(2026, 11, 27, 4, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            oos = root / "oos"
            yaze = root / "yaze"
            _init_git_repo(oos)
            _init_git_repo(yaze)
            _git_commit(oos, "README.md", "base\n", "base", commit_dt=now - timedelta(days=2))
            _git_commit(yaze, "README.md", "base\n", "base", commit_dt=now - timedelta(days=2))

            subprocess.run(["git", "-C", str(oos), "checkout", "-b", "agy/held-branch"], check=True, capture_output=True)
            sha = _git_commit(oos, "feature.asm", "nop\n", "feat: clean room fix", commit_dt=now - timedelta(hours=2))
            subprocess.run(["git", "-C", str(oos), "checkout", "master"], check=True, capture_output=True)

            # Without holds -> SAFE_TO_MERGE_NOW
            no_holds = root / "empty_holds.json"
            no_holds.write_text(json.dumps({"schema": "oos.branch_holds.v1", "holds": {}}), encoding="utf-8")
            m_free = lm.build_manifest(
                oos_repo=oos,
                yaze_repo=yaze,
                trials_dir=root / "no-trials",
                holds_file=no_holds,
                now=now,
            )
            self.assertEqual(m_free["counts"]["SAFE_TO_MERGE_NOW"], 1)

            # With steward v1 hold -> forced into NEEDS_1_SAFETY_FIX
            holds = root / "BRANCH_HOLDS.json"
            holds.write_text(
                json.dumps(
                    {
                        "schema": "oos.branch_holds.v1",
                        "holds": {
                            "agy/held-branch": {
                                "repo": "oracle",
                                "sha": sha,
                                "status": "HOLD",
                                "target_tier": "NEEDS_1_SAFETY_FIX",
                                "reason": "Waiting on D5 room render check",
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            m_held = lm.build_manifest(
                oos_repo=oos,
                yaze_repo=yaze,
                trials_dir=root / "no-trials",
                holds_file=holds,
                now=now,
            )
            self.assertEqual(m_held["counts"]["SAFE_TO_MERGE_NOW"], 0)
            self.assertEqual(m_held["counts"]["NEEDS_1_SAFETY_FIX"], 1)
            row = m_held["branches"][0]
            self.assertTrue(row["held"])
            self.assertIn("BRANCH_HOLD:", row["reasons"][0])

    def test_cleanup_audit_classifies_cherry_clean_wt_and_stale(self) -> None:
        now = datetime(2026, 11, 27, 4, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            oos = root / "oos"
            yaze = root / "yaze"
            _init_git_repo(oos)
            _init_git_repo(yaze)
            _git_commit(oos, "README.md", "base\n", "base", commit_dt=now - timedelta(days=30))
            _git_commit(yaze, "README.md", "base\n", "base", commit_dt=now - timedelta(days=30))

            # 1) Cherry-pick landed branch
            subprocess.run(["git", "-C", str(oos), "checkout", "-b", "agy/cherry-done"], check=True, capture_output=True)
            cp_sha = _git_commit(oos, "patch.txt", "hello\n", "patch", commit_dt=now - timedelta(days=1))
            subprocess.run(["git", "-C", str(oos), "checkout", "master"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(oos), "cherry-pick", cp_sha], check=True, capture_output=True)

            # 2) Clean 0-ahead attached worktree
            wt_dir = root / "wt-clean-zero"
            subprocess.run(
                ["git", "-C", str(oos), "worktree", "add", "-b", "agy/clean-wt", str(wt_dir), "master"],
                check=True,
                capture_output=True,
            )

            # 3) Stale >7d and >14d branches
            subprocess.run(["git", "-C", str(oos), "checkout", "-b", "agy/stale-10d"], check=True, capture_output=True)
            _git_commit(oos, "s10.txt", "x\n", "s10", commit_dt=now - timedelta(days=10))
            subprocess.run(["git", "-C", str(oos), "checkout", "master"], check=True, capture_output=True)

            subprocess.run(["git", "-C", str(oos), "checkout", "-b", "agy/stale-20d"], check=True, capture_output=True)
            _git_commit(oos, "s20.txt", "y\n", "s20", commit_dt=now - timedelta(days=20))
            subprocess.run(["git", "-C", str(oos), "checkout", "master"], check=True, capture_output=True)

            audit = lm.build_cleanup_audit(oos_repo=oos, yaze_repo=yaze, now=now)
            by_branch = {b["branch"]: b for b in audit["repos"]["oracle"]["branches"]}

            self.assertEqual(by_branch["agy/cherry-done"]["category"], "squash_or_cherry_landed")
            self.assertTrue(by_branch["agy/cherry-done"]["cherry_landed"])
            self.assertEqual(by_branch["agy/clean-wt"]["category"], "clean_zero_ahead_worktree")
            self.assertTrue(by_branch["agy/clean-wt"]["clean_zero_ahead_worktree"])
            self.assertEqual(by_branch["agy/stale-10d"]["category"], "stale_7d")
            self.assertTrue(by_branch["agy/stale-10d"]["stale_7d"])
            self.assertFalse(by_branch["agy/stale-10d"]["stale_14d"])
            self.assertEqual(by_branch["agy/stale-20d"]["category"], "stale_14d")
            self.assertTrue(by_branch["agy/stale-20d"]["stale_14d"])

            rc = lm.main(
                ["--oos-repo", str(oos), "--yaze-repo", str(yaze), "--cleanup-audit", "--json"]
            )
            self.assertEqual(rc, 0)


class SwarmHealthSessionHygieneTests(unittest.TestCase):
    def test_session_hygiene_compactions_silent_liaison_bloat_and_claude_advisory(self) -> None:
        now = datetime(2026, 11, 27, 4, 0, tzinfo=timezone.utc)
        now_ts = now.timestamp()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            codex_dir = root / "codex_sessions" / "2026" / "11" / "26"
            codex_dir.mkdir(parents=True)

            # Session with 6 compactions -> WARN
            r_high = codex_dir / "rollout-high.jsonl"
            lines_high = [json.dumps({"type": "session_meta", "payload": {"id": "01a218ec-full"}})] + [
                json.dumps({"type": "compacted"}) for _ in range(6)
            ]
            r_high.write_text("\n".join(lines_high) + "\n", encoding="utf-8")
            os.utime(r_high, (now_ts - 300, now_ts - 300))

            # Session with 4 compactions -> OK
            r_ok = codex_dir / "rollout-ok.jsonl"
            r_ok.write_text(
                "\n".join([json.dumps({"type": "compacted"}) for _ in range(4)]) + "\n",
                encoding="utf-8",
            )
            os.utime(r_ok, (now_ts - 300, now_ts - 300))

            brain_dir = root / "brain"
            swarm_cid = "swarm-active-1111"
            liaison_cid = "liaison-worker-2222"
            bloated_cid = "bloated-conv-3333"

            (brain_dir / swarm_cid / ".system_generated" / "swarm").mkdir(parents=True)
            (brain_dir / swarm_cid / ".system_generated" / "logs").mkdir(parents=True)
            (brain_dir / liaison_cid / ".system_generated" / "logs").mkdir(parents=True)
            (brain_dir / bloated_cid / ".system_generated" / "logs").mkdir(parents=True)

            coord_log = brain_dir / swarm_cid / ".system_generated" / "logs" / "transcript.jsonl"
            coord_log.write_text("{}\n", encoding="utf-8")
            os.utime(coord_log, (now_ts - 120, now_ts - 120))  # active 2m ago

            liaison_log = brain_dir / liaison_cid / ".system_generated" / "logs" / "transcript.jsonl"
            liaison_log.write_text("{}\n", encoding="utf-8")
            os.utime(liaison_log, (now_ts - 65 * 60, now_ts - 65 * 60))  # silent 65m

            # Sparse 26 MiB transcript
            bloated_log = brain_dir / bloated_cid / ".system_generated" / "logs" / "transcript.jsonl"
            with bloated_log.open("wb") as fh:
                fh.truncate(26 * 1024 * 1024)

            members = {
                "title": "Test Swarm",
                "members": {
                    "coordinator": {"conversation_id": swarm_cid, "role": "coordinator", "killed": False},
                    "afs-liaison": {
                        "conversation_id": liaison_cid,
                        "role": "worker",
                        "killed": False,
                        "desired_state": "RUNNING",
                        "phase": "RUNNING",
                        "model": "claude-sonnet-4-6",
                    },
                    "w1": {"conversation_id": "c1", "role": "worker", "killed": False, "model": "claude-sonnet-4-6"},
                    "w2": {"conversation_id": "c2", "role": "worker", "killed": False, "model": "claude-opus-4-6"},
                    "w3": {"conversation_id": "c3", "role": "worker", "killed": False, "model": "claude-sonnet-4-6"},
                },
            }
            members_path = brain_dir / swarm_cid / ".system_generated" / "swarm" / "members.json"
            members_path.write_text(json.dumps(members), encoding="utf-8")
            os.utime(members_path, (now_ts - 120, now_ts - 120))

            fake_repo = root / "no-repo"
            bundle = root / "Bundle.yazeproj"
            bundle.mkdir()
            (bundle / "rom").write_bytes(b"ROM")
            snap = sh.collect_swarm_health(
                oos_repo=fake_repo,
                yaze_repo=fake_repo,
                bundle_dir=bundle,
                leases_file=root / "none.json",
                build_mode_file=root / "none_mode",
                runway_state_file=root / "none_runway.json",
                codex_sessions_dir=codex_dir,
                brain_dir=brain_dir,
                now=now,
                ps_output="",
            )
            hyg = snap["session_hygiene"]
            self.assertEqual(len(hyg["codex_high_compaction"]), 1)
            self.assertEqual(hyg["codex_high_compaction"][0]["compactions"], 6)
            self.assertEqual(len(hyg["silent_liaisons"]), 1)
            self.assertEqual(hyg["silent_liaisons"][0]["member"], "afs-liaison")
            self.assertEqual(len(hyg["bloated_transcripts"]), 1)
            self.assertEqual(len(hyg["claude_heavy_swarms"]), 1)
            self.assertTrue(any("01a218ec" in w and "6 compactions" in w for w in snap["warnings"]))
            self.assertTrue(any("afs-liaison" in w and "silent" in w for w in snap["warnings"]))

            rendered = sh.render_text(snap)
            self.assertIn("WARN: codex session 01a218ec", rendered)
            self.assertIn("WARN: active swarm Test Swarm afs-liaison silent", rendered)
            self.assertIn("SessionHygiene:", rendered)


class InboxLintTests(unittest.TestCase):
    def test_check_line_rules(self) -> None:
        ok_inbox = "2026-11-26 23:10Z coord -> ALL: D5 Glacia rooms $DC/$DD/$DE/$DF/$E0/$E1 ceiling fix verified"
        self.assertEqual(il.main(["--check-line", ok_inbox, "--target", "inbox"]), 0)

        long_inbox = "2026-11-26 23:10Z coord -> ALL: " + ("a" * 220)
        self.assertEqual(il.main(["--check-line", long_inbox, "--target", "inbox"]), 1)

        dense_hex = "2026-11-26 23:10Z w -> ALL: updated $0A0 $0A1 $0A2 $0A3 $0A4 $0A5"
        self.assertEqual(il.main(["--check-line", dense_hex, "--target", "inbox"]), 1)

        ok_board = "Result: Verified Glacia ceiling palette fix cleanly."
        self.assertEqual(il.main(["--check-line", ok_board, "--target", "agent_board"]), 0)

        long_board = "Result: " + ("x" * 160)
        self.assertEqual(il.main(["--check-line", long_board, "--target", "agent_board"]), 1)

    def test_recent_window_filters_old_violations(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inbox = root / "inbox.md"
            board = root / "agent_board.md"
            inbox.write_text(
                "\n".join(
                    [
                        "# Inbox",
                        "FORMAT: <=240",
                        "2026-11-24 00:00Z old -> ALL: " + ("z" * 260),
                        "2026-11-26 23:00Z new -> ALL: D8 Spire rooms pass preflight.",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            board.write_text(
                "\n".join(
                    [
                        "# Agent board",
                        "Current goal: " + ("long header ignored " * 15),
                        "## Worker — 2026-11-26",
                        "Result: Clean pass.",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            self.assertEqual(
                il.main(["--inbox", str(inbox), "--agent-board", str(board), "--recent", "1"]),
                0,
            )
            self.assertEqual(
                il.main(["--inbox", str(inbox), "--agent-board", str(board)]),
                1,
            )


if __name__ == "__main__":
    unittest.main()
