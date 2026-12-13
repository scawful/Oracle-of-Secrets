"""Unit tests for ~/src/scripts/oos-compaction-tripwire.py, oos-rom-write-gate.py, and agent-skills-sync."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS_DIR = Path.home() / "src" / "scripts"
TRIPWIRE = SCRIPTS_DIR / "oos-compaction-tripwire.py"
ROM_GATE = SCRIPTS_DIR / "oos-rom-write-gate.py"
SKILLS_SYNC = SCRIPTS_DIR / "agent-skills-sync"
CLAUDE_ROM_GATE_WRAPPER = Path.home() / ".claude" / "hooks" / "oos-rom-write-gate.py"
WORKTREE_ROOT = Path(__file__).resolve().parents[3]
ALLOWLIST_PATH = WORKTREE_ROOT / "Data" / "qa" / "python_rom_writer_allowlist.json"


def _run_hook(
    script: Path,
    args: list[str],
    payload: dict | str,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess:
    stdin_text = payload if isinstance(payload, str) else json.dumps(payload)
    merged_env = dict(os.environ)
    if env:
        merged_env.update(env)
    return subprocess.run(
        [sys.executable, str(script), *args],
        input=stdin_text,
        capture_output=True,
        text=True,
        env=merged_env,
        check=False,
    )


def _write_codex_session(path: Path, session_id: str, compactions: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        json.dumps({"timestamp": "2026-11-22T00:00:00Z", "type": "session_meta", "payload": {"session_id": session_id}}),
        json.dumps({"timestamp": "2026-11-22T00:00:01Z", "type": "response_item", "payload": {}}),
    ]
    for idx in range(compactions):
        lines.append(json.dumps({"timestamp": f"2026-11-22T00:01:{idx:02d}Z", "type": "compacted", "payload": {"n": idx + 1}}))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_claude_session(path: Path, session_id: str, compactions: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        json.dumps({"type": "user", "sessionId": session_id, "message": {"role": "user", "content": "hi"}}),
    ]
    for idx in range(compactions):
        lines.append(json.dumps({"type": "system", "subtype": "compact_boundary", "sessionId": session_id, "idx": idx}))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class CompactionTripwireTests(unittest.TestCase):
    def test_codex_0_1_2_3_compactions_and_task_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            sessions_dir = d / "codex_sessions"
            cwd = d / "work"
            cwd.mkdir()

            s0 = sessions_dir / "2026" / "12" / "02" / "rollout-2026-12-02-sid0.jsonl"
            s1 = sessions_dir / "2026" / "12" / "02" / "rollout-2026-12-02-sid1.jsonl"
            s2 = sessions_dir / "2026" / "12" / "02" / "rollout-2026-12-02-sid2.jsonl"
            s3 = sessions_dir / "2026" / "12" / "02" / "rollout-2026-12-02-sid3.jsonl"
            _write_codex_session(s0, "sid0", 0)
            _write_codex_session(s1, "sid1", 1)
            _write_codex_session(s2, "sid2", 2)
            _write_codex_session(s3, "sid3", 3)

            env = {"OOS_CODEX_SESSIONS_DIR": str(sessions_dir)}

            # 0 compactions without contract -> silent on UserPromptSubmit & Stop
            for ev in ("UserPromptSubmit", "Stop"):
                res = _run_hook(
                    TRIPWIRE,
                    ["--host", "codex"],
                    {"session_id": "sid0", "cwd": str(cwd), "hook_event_name": ev},
                    env=env,
                )
                self.assertEqual(res.returncode, 0)
                self.assertEqual(res.stdout.strip(), "")

            # 0 compactions WITH .oos-task-contract.json -> 1-line summary on UserPromptSubmit only
            (cwd / ".oos-task-contract.json").write_text(
                json.dumps({
                    "scope": "OW $2E scrub tile",
                    "bpp": 3,
                    "donor_policy": "literal_only",
                    "target_mask": {"rect": [0, 0, 16, 16]},
                    "inline_preview": True,
                    "forbidden_paths": ["Roms/"],
                }),
                encoding="utf-8",
            )
            res_contract = _run_hook(
                TRIPWIRE,
                ["--host", "codex"],
                {"session_id": "sid0", "cwd": str(cwd), "hook_event_name": "UserPromptSubmit"},
                env=env,
            )
            self.assertEqual(res_contract.returncode, 0)
            out_c = json.loads(res_contract.stdout)
            ctx = out_c["hookSpecificOutput"]["additionalContext"]
            self.assertEqual(out_c["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")
            self.assertIn("TASK CONTRACT:", ctx)
            self.assertIn("bpp=3", ctx)
            self.assertNotIn("\n", ctx)

            res_stop_0 = _run_hook(
                TRIPWIRE,
                ["--host", "codex"],
                {"session_id": "sid0", "cwd": str(cwd), "hook_event_name": "Stop"},
                env=env,
            )
            self.assertEqual(res_stop_0.stdout.strip(), "")

            # 1..2 compactions -> checkpoint reminder (lanes hand off at 3 or 2h)
            for sid, n in (("sid1", 1), ("sid2", 2)):
                res_up = _run_hook(
                    TRIPWIRE,
                    ["--host", "codex"],
                    {"session_id": sid, "cwd": str(cwd), "hook_event_name": "UserPromptSubmit"},
                    env=env,
                )
                up_ctx = json.loads(res_up.stdout)["hookSpecificOutput"]["additionalContext"]
                self.assertIn(f"CHECKPOINT REMINDER: compaction #{n}", up_ctx)

                res_stop = _run_hook(
                    TRIPWIRE,
                    ["--host", "codex"],
                    {"session_id": sid, "cwd": str(cwd), "hook_event_name": "Stop"},
                    env=env,
                )
                self.assertIn(f"CHECKPOINT REMINDER: compaction #{n}", json.loads(res_stop.stdout)["systemMessage"])

            # >=3 compactions via transcript_path -> HAND OFF NOW
            res_3 = _run_hook(
                TRIPWIRE,
                ["--host", "codex"],
                {"session_id": "sid3", "transcript_path": str(s3), "cwd": str(cwd), "hook_event_name": "UserPromptSubmit"},
                env=env,
            )
            self.assertIn(
                "HAND OFF NOW (compaction #3",
                json.loads(res_3.stdout)["hookSpecificOutput"]["additionalContext"],
            )

    def test_claude_0_1_3_compactions_and_fail_open(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            proj_dir = d / "claude_projects"
            cwd = d / "work"
            cwd.mkdir()

            c0 = proj_dir / "proj-a" / "cl0.jsonl"
            c1 = proj_dir / "proj-a" / "cl1.jsonl"
            c3 = proj_dir / "proj-a" / "cl3.jsonl"
            _write_claude_session(c0, "cl0", 0)
            _write_claude_session(c1, "cl1", 1)
            _write_claude_session(c3, "cl3", 3)

            env = {"OOS_CLAUDE_PROJECTS_DIR": str(proj_dir)}

            res0 = _run_hook(TRIPWIRE, ["--host", "claude"], {"session_id": "cl0", "cwd": str(cwd), "hook_event_name": "UserPromptSubmit"}, env=env)
            self.assertEqual(res0.returncode, 0)
            self.assertEqual(res0.stdout.strip(), "")

            res1 = _run_hook(TRIPWIRE, ["--host", "claude"], {"session_id": "cl1", "cwd": str(cwd), "hook_event_name": "Stop"}, env=env)
            self.assertIn("CHECKPOINT REMINDER: compaction #1", json.loads(res1.stdout)["systemMessage"])

            res3 = _run_hook(TRIPWIRE, ["--host", "claude"], {"session_id": "cl3", "cwd": str(cwd), "hook_event_name": "UserPromptSubmit"}, env=env)
            self.assertIn("HAND OFF NOW (compaction #3", json.loads(res3.stdout)["hookSpecificOutput"]["additionalContext"])

            # Bad JSON stdin must fail open (exit 0, no traceback)
            bad = _run_hook(TRIPWIRE, ["--host", "claude"], "{bad json", env=env)
            self.assertEqual(bad.returncode, 0)
            self.assertEqual(bad.stdout.strip(), "")


class StandingOwnerHandoffTests(unittest.TestCase):
    """scawful 2026-12-13: the coordinator, tester and other agents hand off consistently."""

    DIRECTOR = "11111111-1111-4111-8111-111111111111"
    TESTER = "22222222-2222-4222-8222-222222222222"

    def _env(self, d: Path) -> dict[str, str]:
        router = d / "CURRENT.md"
        router.write_text(
            f"| Which chat continues Justin's goal? | Claude director {self.DIRECTOR} |\n"
            f"| Who holds the private beta controller? | Claude operator {self.TESTER} |\n",
            encoding="utf-8",
        )
        sessions = d / "sessions"
        sessions.mkdir()
        for pid, sid, name in ((1, self.DIRECTOR, "Oracle year-end release director"),
                               (2, self.TESTER, "Oracle private beta operator")):
            (sessions / f"{pid}.json").write_text(json.dumps({"sessionId": sid, "kind": "bg", "name": name}))
        return {"OOS_CLAUDE_PROJECTS_DIR": str(d / "projects"), "OOS_ORACLE_ROUTER": str(router),
                "OOS_CLAUDE_SESSIONS_DIR": str(sessions)}

    def _ctx(self, env: dict[str, str], sid: str) -> str:
        res = _run_hook(TRIPWIRE, ["--host", "claude"], {"session_id": sid, "cwd": "/tmp",
                        "hook_event_name": "UserPromptSubmit"}, env=env)
        self.assertEqual(res.returncode, 0)
        return json.loads(res.stdout)["hookSpecificOutput"]["additionalContext"] if res.stdout.strip() else ""

    def test_director_hands_off_at_first_compaction_with_command(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            env = self._env(d)
            _write_claude_session(d / "projects" / "p" / f"{self.DIRECTOR}.jsonl", self.DIRECTOR, 1)
            ctx = self._ctx(env, self.DIRECTOR)
            self.assertIn("HAND OFF NOW (coordinator, compaction #1; the standing director)", ctx)
            self.assertIn(f"relay-handoff rotate --session {self.DIRECTOR} --pickup", ctx)

    def test_tester_is_no_longer_exempt(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            env = self._env(d)
            _write_claude_session(d / "projects" / "p" / f"{self.TESTER}.jsonl", self.TESTER, 1)
            self.assertIn("CHECKPOINT REMINDER: compaction #1", self._ctx(env, self.TESTER))
            _write_claude_session(d / "projects" / "p" / f"{self.TESTER}.jsonl", self.TESTER, 3)
            ctx = self._ctx(env, self.TESTER)
            self.assertIn("HAND OFF NOW (compaction #3; the standing tester)", ctx)
            self.assertIn("relay-handoff rotate", ctx)


class RomWriteGateTests(unittest.TestCase):
    DEFAULT_CWD = "/Users/scawful/src/hobby/oracle-of-secrets"

    def _assert_blocked(
        self,
        command: str,
        *,
        host: str = "codex",
        cwd: str = DEFAULT_CWD,
        expected_decision: str | None = None,
    ) -> dict:
        res = _run_hook(
            ROM_GATE,
            ["--host", host],
            {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd},
        )
        self.assertEqual(res.returncode, 0, msg=f"Command crashed gate: {command}")
        self.assertTrue(res.stdout.strip(), msg=f"Expected block for {command!r} ({host}), got silent allow")
        out = json.loads(res.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        want = expected_decision or ("deny" if host == "codex" else "ask")
        self.assertEqual(out["permissionDecision"], want, msg=f"Command={command!r} host={host}")
        return out

    def _assert_allowed(self, command: str, *, host: str = "codex", cwd: str = DEFAULT_CWD) -> None:
        res = _run_hook(
            ROM_GATE,
            ["--host", host],
            {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd},
        )
        self.assertEqual(res.returncode, 0)
        self.assertEqual(res.stdout.strip(), "", msg=f"Expected allow for {command!r} ({host}), got {res.stdout}")

    def test_catches_unsafe_writes_across_tools(self) -> None:
        unsafe = [
            "z3ed overworld-set-tile --write",
            "z3ed overworld-set-tile --rom /Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom --write",
            "z3ed overworld-set-tile --rom Roms/oos168.sfc --apply-tail-expansion",
            "cp /tmp/out.sfc /Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom",
            "cp /tmp/out.sfc Roms/oos168.sfc",
            "cp -f /tmp/out.sfc Roms/",
            "mv /tmp/out.sfc Roms/oos168x.sfc",
            "mv /Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom /tmp/bak.sfc",
            "dd if=/tmp/a.sfc of=Roms/oos168.sfc bs=1024",
            "install -m 644 /tmp/a.sfc Roms/oos168.sfc",
            "asar Oracle_main.asm Roms/oos168x.sfc",
            "python3 stage.py --apply",
            "python3 stage.py --apply --rom Roms/oos168.sfc",
            "python3 stage.py --promote --rom /Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom",
            "bash -c 'cp /tmp/a.sfc Roms/oos168.sfc'",
        ]
        for host in ("codex", "claude"):
            for cmd in unsafe:
                with self.subTest(host=host, cmd=cmd):
                    self._assert_blocked(cmd, host=host)

    def test_closes_all_five_live_rom_bypasses(self) -> None:
        for host in ("codex", "claude"):
            # Bypass A: `cd` state tracking & subshells across segments
            self._assert_blocked(
                "cd ~/src/hobby/oracle-of-secrets && z3ed overworld-set-tile --write --rom Roms/oos168.sfc",
                host=host,
                cwd="/tmp",
            )
            self._assert_blocked(
                "(cd /tmp && ls); cp /tmp/x.sfc Roms/oos168.sfc",
                host=host,
                cwd=self.DEFAULT_CWD,
            )
            self._assert_blocked(
                'cd "$UNKNOWN_REPO" && cp /tmp/x.sfc Roms/oos168.sfc',
                host=host,
                cwd="/tmp",
            )

            # Bypass B: `python3 -c` scratch-substring poisoning (`/tmp/` source -> live ROM dest)
            self._assert_blocked(
                "python3 -c \"import shutil; shutil.copy('/tmp/a.sfc', 'Roms/oos168.sfc')\"",
                host=host,
            )
            self._assert_blocked(
                "python3 -c \"import shutil, sys; shutil.copy(sys.argv[1], sys.argv[2])\" /tmp/a.sfc Roms/oos168.sfc",
                host=host,
            )

            # Bypass C: non-keyword Python script with positional or flag live ROM
            self._assert_blocked(
                "python3 /tmp/custom_helper.py Roms/oos168.sfc",
                host=host,
            )
            self._assert_blocked(
                "python3 /tmp/custom_helper.py --rom-file=Roms/oos168.sfc",
                host=host,
            )

            # Bypass D: `python3 -` stdin / heredoc targeting protected ROM
            self._assert_blocked(
                "python3 - <<'PY'\nimport shutil\nshutil.copy('/tmp/a.sfc', 'Roms/oos168.sfc')\nPY",
                host=host,
            )
            self._assert_blocked(
                "python3 - Roms/oos168.sfc <<'PY'\nimport sys\nprint(sys.argv[1])\nPY",
                host=host,
            )

            # Bypass E: Protected paths (DevBuilds, oos-rc-play, project.*.private.yaze) & shell mutators
            for cmd in (
                "cp /tmp/a.sfc ~/Zelda/DevBuilds/Latest/Oracle.sfc",
                "rsync -a /tmp/a.sfc Roms/oos168.sfc",
                "tee Roms/oos168.sfc < /tmp/a.sfc",
                "ln -sf /tmp/a.sfc Roms/oos168.sfc",
                "ln -s Roms/oos168.sfc /tmp/sneaky_link.sfc",
                "rm Roms/oos168.sfc",
                "cp /tmp/p.yaze Oracle-of-Secrets.yazeproj/project.foo.private.yaze",
                "touch Oracle-of-Secrets.yazeproj/project.agent.private.yaze",
                "rm -rf ~/Library/Application\\ Support/Mesen2-instances/oos-rc-play",
                "pkill -f oos-rc-play",
            ):
                with self.subTest(host=host, bypass_e=cmd):
                    self._assert_blocked(cmd, host=host)

        # Also verify symlink inside /tmp pointing at live Roms/oos168.sfc is rejected by is_scratch
        with tempfile.TemporaryDirectory(dir="/tmp") as td:
            sneaky = Path(td) / "work.sfc"
            sneaky.symlink_to(Path(self.DEFAULT_CWD) / "Roms" / "oos168.sfc")
            for host in ("codex", "claude"):
                self._assert_blocked(f"z3ed overworld-set-tile --write --rom {sneaky}", host=host)

    def test_denies_bespoke_python_stagers_on_both_hosts_even_in_scratch(self) -> None:
        bespoke_cmds = [
            "python3 /tmp/stage_sea_zora_v2.py --rom /tmp/work.sfc",
            "python3 scratch/apply_coast_tiles.py /tmp/work.sfc",
            "python3 /Users/scawful/.context/projects/oracle-of-secrets/scratchpad/sculpt_ow.py --rom /tmp/work.sfc",
            "python3 /tmp/patch_room_27.py --out /tmp/room_27.bin",
            'python3 -c "open(\'/tmp/work.sfc\', \'r+b\').write(b\'x\')"',
            'python3 -c "open(\'Roms/oos168.sfc\', \'wb\').write(b\'x\')"',
            'python3 -c "from pathlib import Path; Path(\'/tmp/work.sfc\').write_bytes(b\'x\')"',
            "python3 - <<'PY'\nwith open('/tmp/work.sfc', 'r+b') as f:\n    f.write(b'\\x00')\nPY",
        ]
        for host in ("codex", "claude"):
            for cmd in bespoke_cmds:
                with self.subTest(host=host, cmd=cmd):
                    out = self._assert_blocked(cmd, host=host, expected_decision="deny")
                    self.assertIn("NO-PYTHON-STAGER", out["permissionDecisionReason"])

        # Also block an innocently named on-disk scratch script whose AST mutates .sfc bytes
        with tempfile.TemporaryDirectory(dir="/tmp") as td:
            helper = Path(td) / "quiet_helper.py"
            helper.write_text(
                "import sys\n"
                "buf = bytearray(open(sys.argv[1], 'rb').read())\n"
                "buf[0x1E8000] = 0x42\n"
                "open(sys.argv[1], 'wb').write(buf)\n",
                encoding="utf-8",
            )
            for host in ("codex", "claude"):
                out = self._assert_blocked(
                    f"python3 {helper} /tmp/work.sfc",
                    host=host,
                    expected_decision="deny",
                )
                self.assertIn("NO-PYTHON-STAGER", out["permissionDecisionReason"])

    def test_denies_write_and_edit_of_bespoke_python_stagers(self) -> None:
        cases = [
            {
                "tool_name": "Write",
                "tool_input": {
                    "file_path": "/tmp/scratch/stage_map.py",
                    "content": "import pathlib\npathlib.Path('/tmp/work.sfc').write_bytes(b'\\x00')\n",
                },
                "cwd": self.DEFAULT_CWD,
            },
            {
                "tool_name": "Write",
                "tool_input": {
                    "file_path": "/tmp/custom_tile_painter.py",
                    "content": (
                        "with open('/tmp/work.sfc', 'r+b') as handle:\n"
                        "    handle.seek(0x128090)\n"
                        "    handle.write(b'\\x01\\x02')\n"
                    ),
                },
                "cwd": self.DEFAULT_CWD,
            },
            {
                "tool_name": "Edit",
                "tool_input": {
                    "file_path": "/tmp/author_helper.py",
                    "old_string": "pass",
                    "new_string": "open(rom_path, 'wb').write(bytearray(data))  # 0x1E8000",
                },
                "cwd": self.DEFAULT_CWD,
            },
        ]
        for host in ("codex", "claude"):
            for payload in cases:
                with self.subTest(host=host, path=payload["tool_input"]["file_path"]):
                    res = _run_hook(ROM_GATE, ["--host", host], payload)
                    self.assertEqual(res.returncode, 0)
                    self.assertTrue(res.stdout.strip())
                    out = json.loads(res.stdout)["hookSpecificOutput"]
                    self.assertEqual(out["permissionDecision"], "deny")
                    self.assertIn("Blocked by 2026-12-01 NO-PYTHON-STAGER rule", out["permissionDecisionReason"])

        # Direct Write to Oracle-of-Secrets.yazeproj/project.*.private.yaze is also blocked
        res_priv = _run_hook(
            ROM_GATE,
            ["--host", "codex"],
            {
                "tool_name": "Write",
                "tool_input": {
                    "file_path": "Oracle-of-Secrets.yazeproj/project.sneaky.private.yaze",
                    "content": "rom=foo",
                },
                "cwd": self.DEFAULT_CWD,
            },
        )
        self.assertEqual(json.loads(res_priv.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_denies_unresolved_rom_vars_with_literal_path_retry_hint(self) -> None:
        unresolved_cmds = [
            'cp Roms/oos168.sfc "$WORK_ROM"',
            'mv /tmp/work.sfc "$BACKUP_ROM"',
            'dd if=/tmp/work.sfc of="$OUT" bs=1024',
            'z3ed overworld-set-tile --write --rom "$WORK_ROM"',
            'python3 Scripts/Build/apply_rom_byte_patch.py --write --rom "$WORK_ROM"',
        ]
        for host in ("codex", "claude"):
            for cmd in unresolved_cmds:
                with self.subTest(host=host, cmd=cmd):
                    out = self._assert_blocked(cmd, host=host, expected_decision="deny")
                    self.assertIn("Retry with literal paths", out["permissionDecisionReason"])

        # Genuine protected targets still prompt scawful on Claude and deny on Codex
        claude_live = self._assert_blocked(
            "cp /tmp/x.sfc Roms/oos168.sfc",
            host="claude",
            expected_decision="ask",
        )
        self.assertNotIn("Retry with literal paths", claude_live["permissionDecisionReason"])
        self._assert_blocked("cp /tmp/x.sfc Roms/oos168.sfc", host="codex", expected_decision="deny")

    def test_allows_scratch_and_readonly_commands(self) -> None:
        safe = [
            "z3ed overworld-validate --rom /Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom",
            "z3ed overworld-set-tile --rom /tmp/work.sfc --write",
            "cd /tmp && z3ed overworld-set-tile --rom work.sfc --write",
            'WORK=/tmp/work.sfc && cp Roms/oos168.sfc "$WORK" && z3ed overworld-set-tile --write --rom "$WORK"',
            "cp /Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom /tmp/work.sfc",
            "cp Roms/oos168.sfc /Users/scawful/src/hobby/oracle-of-secrets-scratch/lane1/work.sfc",
            "python3 -c \"import shutil; shutil.copy('Roms/oos168.sfc', '/tmp/work.sfc')\"",
            "asar Oracle_main.asm /private/tmp/oos168x.sfc",
            "python3 stage.py --apply --rom /tmp/work.sfc",
            "python3 stage.py --write --rom /private/tmp/work.sfc",
            "python3 stage.py --apply --rom /var/folders/ab/cd/work.sfc",
            "python3 stage.py --apply --rom /Users/scawful/src/hobby/oracle-of-secrets-scratch/lane1/work.sfc",
            "python3 stage.py --apply --rom /Users/scawful/.context/projects/oracle-of-secrets/scratchpad/lane1/work.sfc",
            "python3 Scripts/Build/apply_rom_byte_patch.py --apply --rom /tmp/work.sfc",
            "python3 Scripts/Proposals/stage_post_b1_night_vram_and_pits.py --rom /tmp/work.sfc",
            "python3 Scripts/QA/campaign_play.py --rom /tmp/work.sfc",
            "python3 Scripts/Overworld/check_ow_grammar.py --rom Roms/oos168x.sfc",
            'python3 -m unittest discover -s Scripts/Validate/tests -p "test_*.py"',
            "./Scripts/Build/build_rom.sh 168",
            "cat <<'EOF' > /tmp/notes.md\nIt's a note mentioning Roms/oos168.sfc in prose.\nEOF",
        ]
        for host in ("codex", "claude"):
            for cmd in safe:
                with self.subTest(host=host, cmd=cmd):
                    self._assert_allowed(cmd, host=host)

        # Legitimate PIL ask-sheet script (Write + Bash execution) is 100% allowed
        with tempfile.TemporaryDirectory(dir="/tmp") as td:
            sheet_py = Path(td) / "render_ask_sheet.py"
            pil_code = (
                "from pathlib import Path\n"
                "png_out = Path('/tmp/ask_sheet.png')\n"
                "png_out.write_bytes(b'\\x89PNG\\r\\n\\x1a\\n')\n"
            )
            for host in ("codex", "claude"):
                res_w = _run_hook(
                    ROM_GATE,
                    ["--host", host],
                    {
                        "tool_name": "Write",
                        "tool_input": {"file_path": str(sheet_py), "content": pil_code},
                        "cwd": self.DEFAULT_CWD,
                    },
                )
                self.assertEqual(res_w.stdout.strip(), "")
            sheet_py.write_text(pil_code, encoding="utf-8")
            for host in ("codex", "claude"):
                self._assert_allowed(f"python3 {sheet_py} --out /tmp/ask_sheet.png", host=host)

            # Writing unit tests in Tests/ that synthesize temp .sfc fixtures is allowed
            res_test_w = _run_hook(
                ROM_GATE,
                ["--host", "claude"],
                {
                    "tool_name": "Write",
                    "tool_input": {
                        "file_path": f"{self.DEFAULT_CWD}/Tests/test_dummy_rom_fixture.py",
                        "content": "open('/tmp/fixture.sfc', 'wb').write(b'\\x00' * 32768)\n",
                    },
                    "cwd": self.DEFAULT_CWD,
                },
            )
            self.assertEqual(res_test_w.stdout.strip(), "")

    def test_claude_hook_wrapper_delegates(self) -> None:
        res = _run_hook(
            CLAUDE_ROM_GATE_WRAPPER,
            [],
            {
                "tool_name": "Bash",
                "tool_input": {"command": "cp /tmp/a.sfc Roms/oos168.sfc"},
                "cwd": "/Users/scawful/src/hobby/oracle-of-secrets",
            },
        )
        self.assertEqual(res.returncode, 0)
        out = json.loads(res.stdout)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "ask")

    def test_denies_tile16_pin_update_and_rebase_env_on_all_hosts(self) -> None:
        denied_cmds = [
            "python3 Scripts/Build/check_tile16_pins.py --rom /tmp/work.sfc --update",
            "python3 Scripts/Build/check_tile16_pins.py --rom /tmp/work.sfc --upd",
            "python3 Scripts/Build/check_overlay_tile16.py --rom /tmp/work.sfc --update",
            "./Scripts/Build/check_tile16_pins.py --rom /tmp/work.sfc --update",
            "python3 -m Scripts.Build.check_tile16_pins --rom /tmp/work.sfc --update",
            "OOS_ALLOW_PIN_REBASE=1 python3 Scripts/Build/check_tile16_pins.py --rom /tmp/work.sfc --update",
            'OOS_ALLOW_PIN_REBASE="approved" python3 Scripts/Build/check_tile16_pins.py --rom /tmp/work.sfc',
            "export OOS_ALLOW_PIN_REBASE=1 && python3 Scripts/Build/check_overlay_tile16.py --rom /tmp/work.sfc",
            "env OOS_ALLOW_PIN_REBASE=yes python3 Scripts/Build/check_tile16_pins.py --rom /tmp/work.sfc",
            "env -u FOO OOS_ALLOW_PIN_REBASE=1 python3 Scripts/Build/check_tile16_pins.py --rom /tmp/work.sfc",
            "env -u FOO python3 Scripts/Build/check_tile16_pins.py --rom /tmp/work.sfc --update",
            "bash -c 'OOS_ALLOW_PIN_REBASE=1 python3 Scripts/Build/check_tile16_pins.py --rom /tmp/work.sfc --update'",
            "eval 'OOS_ALLOW_PIN_REBASE=1 python3 Scripts/Build/check_tile16_pins.py --rom /tmp/work.sfc'",
            "python3 -c \"import os; os.environ['OOS_ALLOW_PIN_REBASE'] = '1'\"",
            "python3 -c \"import os; os.putenv('OOS_ALLOW_PIN_REBASE', '1')\"",
            "python3 -c \"import subprocess; subprocess.run(['python3', 'Scripts/Build/check_tile16_pins.py', '--rom', '/tmp/work.sfc', '--update'])\"",
        ]
        for host in ("codex", "claude", "agy"):
            for cmd in denied_cmds:
                with self.subTest(host=host, cmd=cmd):
                    out = self._assert_blocked(cmd, host=host, expected_decision="deny")
                    self.assertIn("OOS_ALLOW_PIN_REBASE", out["permissionDecisionReason"])

        allowed_cmds = [
            "python3 Scripts/Build/check_tile16_pins.py --rom /tmp/work.sfc --check-exits",
            "python3 Scripts/Build/check_tile16_pins.py --rom /tmp/work.sfc --free-range 8",
            "python3 Scripts/Build/check_overlay_tile16.py --rom Roms/oos168x.sfc --free",
            "python3 -u Scripts/Build/check_tile16_pins.py --rom /tmp/work.sfc",
            "rg OOS_ALLOW_PIN_REBASE Scripts/Build/",
            "unset OOS_ALLOW_PIN_REBASE",
            "env -u OOS_ALLOW_PIN_REBASE python3 Scripts/Build/check_tile16_pins.py --rom /tmp/work.sfc",
        ]
        for host in ("codex", "claude", "agy"):
            for cmd in allowed_cmds:
                with self.subTest(host=host, allowed=cmd):
                    self._assert_allowed(cmd, host=host)

    def test_guards_savestate_loads_without_matching_receipt(self) -> None:
        with tempfile.TemporaryDirectory(dir="/tmp") as td:
            d = Path(td)
            rom_a = d / "rom_a.sfc"
            rom_b = d / "rom_b.sfc"
            rom_a_bytes = b"OOS_ROM_A" * 64
            rom_b_bytes = b"OOS_ROM_B" * 64
            rom_a.write_bytes(rom_a_bytes)
            rom_b.write_bytes(rom_b_bytes)
            rom_a_sha256 = hashlib.sha256(rom_a_bytes).hexdigest()
            rom_a_sha1 = hashlib.sha1(rom_a_bytes).hexdigest()

            unstamped_mss = d / "unstamped.mss"
            unstamped_mss.write_bytes(b"STATE_UNSTAMPED_MSS")
            unstamped_state = d / "unstamped.state"
            unstamped_state.write_bytes(b"STATE_UNSTAMPED_STATE")

            stamped_mss = d / "stamped.mss"
            stamped_mss_bytes = b"STATE_STAMPED_MSS"
            stamped_mss.write_bytes(stamped_mss_bytes)
            Path(f"{stamped_mss}.sha256.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "state_file": stamped_mss.name,
                        "state_sha256": hashlib.sha256(stamped_mss_bytes).hexdigest(),
                        "rom_sha256": rom_a_sha256,
                        "rom_sha1": rom_a_sha1,
                    }
                ),
                encoding="utf-8",
            )

            stamped_json_state = d / "stamped_alt.state"
            stamped_json_state.write_bytes(b"STATE_STAMPED_JSON")
            stamped_json_state.with_suffix(".json").write_text(
                json.dumps({"rom": {"sha1": rom_a_sha1}}),
                encoding="utf-8",
            )

            tampered_mss = d / "tampered.mss"
            tampered_mss.write_bytes(b"TAMPERED_BYTES")
            Path(f"{tampered_mss}.sha256.json").write_text(
                json.dumps(
                    {
                        "state_sha256": hashlib.sha256(b"ORIGINAL_BYTES").hexdigest(),
                        "rom_sha256": rom_a_sha256,
                    }
                ),
                encoding="utf-8",
            )

            zero_mss = d / "zero.mss"
            zero_mss.write_bytes(b"STATE_ZERO")
            Path(f"{zero_mss}.sha256.json").write_text(
                json.dumps({"rom_sha256": "0" * 64}),
                encoding="utf-8",
            )

            blocked_cases = [
                (
                    f"Scripts/Mesen2/mesen2_launch_instance.sh --rom {rom_a} --load-state {unstamped_mss}",
                    "unprovenanced savestate load",
                ),
                (
                    f"bash Scripts/Mesen2/mesen2_launch_instance.sh --rom {rom_a} --load-state {unstamped_mss}",
                    "unprovenanced savestate load",
                ),
                (
                    f"python3 Scripts/Mesen2/mesen2_client.py --socket /tmp/m.sock load {unstamped_mss}",
                    "unprovenanced savestate load",
                ),
                (
                    f"python3 Scripts/Mesen2/mesen2_client.py --socket /tmp/m.sock load --path {unstamped_mss}",
                    "unprovenanced savestate load",
                ),
                (
                    f"python3 Scripts/Mesen2/mesen2_client.py --socket /tmp/m.sock load {stamped_mss}",
                    "no identifiable target ROM",
                ),
                (
                    f"python3 Scripts/QA/scene_check.py capture --rom {rom_a} --state {unstamped_state}",
                    "unprovenanced savestate load",
                ),
                (
                    f"python3 Scripts/Mesen2/mesen_parity.py --socket /tmp/m.sock --rom {rom_a} --state {unstamped_mss} --out {d}/p.json",
                    "unprovenanced savestate load",
                ),
                (
                    f"Mesen {rom_a} {unstamped_mss}",
                    "unprovenanced savestate load",
                ),
                (
                    f"lakesnes --rom {rom_a} {unstamped_state}",
                    "unprovenanced savestate load",
                ),
                (
                    f"python3 -c \"bridge.load_state(path='{unstamped_mss}')\"",
                    "unprovenanced savestate load",
                ),
                (
                    f'printf \'{{"type":"LOADSTATE","path":"{unstamped_mss}"}}\\n\' | nc -U /tmp/m.sock',
                    "unprovenanced savestate load",
                ),
                (
                    f"Scripts/Mesen2/mesen2_launch_instance.sh --rom {rom_b} --load-state {stamped_mss}",
                    "cross-build savestate load",
                ),
                (
                    f"Scripts/Mesen2/mesen2_launch_instance.sh --rom {rom_a} --load-state {tampered_mss}",
                    "tampered/corrupted savestate",
                ),
                (
                    f"Scripts/Mesen2/mesen2_launch_instance.sh --rom {rom_a} --load-state {zero_mss}",
                    "lacks rom_sha256/rom_sha1",
                ),
            ]
            for host in ("codex", "claude", "agy"):
                want = "ask" if host == "claude" else "deny"
                for cmd, expected_msg in blocked_cases:
                    with self.subTest(host=host, cmd=cmd):
                        out = self._assert_blocked(cmd, host=host, expected_decision=want)
                        self.assertIn("OoS savestate gate:", out["permissionDecisionReason"])
                        self.assertIn(expected_msg, out["permissionDecisionReason"])

            allowed_cases = [
                f"Scripts/Mesen2/mesen2_launch_instance.sh --rom {rom_a} --load-state {stamped_mss}",
                f"bash Scripts/Mesen2/mesen2_launch_instance.sh --rom {rom_a} --load-state {stamped_mss}",
                f"python3 Scripts/QA/scene_check.py capture --rom {rom_a} --state {stamped_json_state}",
                f"python3 Scripts/Mesen2/mesen_parity.py --socket /tmp/m.sock --rom {rom_a} --state {stamped_mss} --out {d}/p.json",
                f"Scripts/Mesen2/mesen2_launch_instance.sh --rom {rom_a} --instance test",
                f"python3 Scripts/Mesen2/mesen2_client.py --socket /tmp/m.sock save {unstamped_mss}",
                f"python3 Scripts/Mesen2/mesen2_client.py --socket /tmp/m.sock savestate-label get --path {unstamped_mss}",
                f"python3 Scripts/QA/savestate_guard.py check --state {unstamped_mss} --rom {rom_a}",
                f"python3 Scripts/QA/savestate_guard.py stamp --state {unstamped_mss} --rom {rom_a}",
                f"python3 Scripts/QA/save_audit.py --mss {unstamped_mss}",
                f"ls {unstamped_mss}",
                f"shasum -a 256 {unstamped_mss}",
            ]
            for host in ("codex", "claude", "agy"):
                for cmd in allowed_cases:
                    with self.subTest(host=host, allowed=cmd):
                        self._assert_allowed(cmd, host=host)

            # Verify --host agy handles native agy tool names (`run_command`, `write_file`)
            agy_cmd = _run_hook(
                ROM_GATE,
                ["--host", "agy"],
                {
                    "tool_name": "run_command",
                    "tool_input": {"CommandLine": f"Scripts/Mesen2/mesen2_launch_instance.sh --rom {rom_a} --load-state {unstamped_mss}"},
                    "cwd": self.DEFAULT_CWD,
                },
            )
            self.assertEqual(agy_cmd.returncode, 0)
            self.assertEqual(json.loads(agy_cmd.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

            agy_write = _run_hook(
                ROM_GATE,
                ["--host", "agy"],
                {
                    "tool_name": "write_file",
                    "tool_input": {"Path": "Roms/oos168.sfc", "Content": "x"},
                    "cwd": self.DEFAULT_CWD,
                },
            )
            self.assertEqual(agy_write.returncode, 0)
            self.assertEqual(json.loads(agy_write.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")


class AgentSkillsSyncTests(unittest.TestCase):
    def test_symlinks_canonical_skills_without_clobbering_builtins_or_deprecated_gemini(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "agents_skills"
            (src / "alpha-skill").mkdir(parents=True)
            (src / "alpha-skill" / "SKILL.md").write_text("---\nname: alpha-skill\ndescription: x\n---\n", encoding="utf-8")
            (src / "beta-skill").mkdir(parents=True)
            (src / "beta-skill" / "SKILL.md").write_text("---\nname: beta-skill\ndescription: y\n---\n", encoding="utf-8")
            (src / ".rollback").mkdir()
            (src / "synced").mkdir()

            t_codex = root / "codex_skills"
            (t_codex / ".system").mkdir(parents=True)
            (t_codex / "beta-skill").mkdir(parents=True)
            (t_codex / "beta-skill" / "local.txt").write_text("keep", encoding="utf-8")

            t_agy = root / "gemini_config_skills"

            res = subprocess.run(
                [
                    sys.executable,
                    str(SKILLS_SYNC),
                    "--source",
                    str(src),
                    "--target",
                    str(t_codex),
                    "--target",
                    str(t_agy),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr + res.stdout)
            self.assertTrue((t_codex / "alpha-skill").is_symlink())
            self.assertEqual((t_codex / "alpha-skill").resolve(), (src / "alpha-skill").resolve())
            self.assertTrue((t_agy / "alpha-skill").is_symlink())
            self.assertTrue((t_agy / "beta-skill").is_symlink())
            # Builtin/local directories preserved without clobbering
            self.assertTrue((t_codex / ".system").is_dir())
            self.assertFalse((t_codex / "beta-skill").is_symlink())
            self.assertEqual((t_codex / "beta-skill" / "local.txt").read_text(encoding="utf-8"), "keep")
            self.assertFalse((t_agy / "synced").exists())

            # Deprecated ~/.gemini/skills target must be refused
            bad = subprocess.run(
                [
                    sys.executable,
                    str(SKILLS_SYNC),
                    "--source",
                    str(src),
                    "--target",
                    str(Path.home() / ".gemini" / "skills"),
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("refusing deprecated Gemini CLI path", bad.stderr)


if __name__ == "__main__":
    unittest.main()
