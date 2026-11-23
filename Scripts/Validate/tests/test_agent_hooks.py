"""Unit tests for ~/src/scripts/oos-compaction-tripwire.py and oos-rom-write-gate.py."""
from __future__ import annotations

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
CLAUDE_ROM_GATE_WRAPPER = Path.home() / ".claude" / "hooks" / "oos-rom-write-gate.py"


def _run_hook(script: Path, args: list[str], payload: dict | str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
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
    def test_codex_0_3_5_compactions_and_task_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            sessions_dir = d / "codex_sessions"
            cwd = d / "work"
            cwd.mkdir()

            s0 = sessions_dir / "2026" / "11" / "22" / "rollout-2026-11-22-sid0.jsonl"
            s3 = sessions_dir / "2026" / "11" / "22" / "rollout-2026-11-22-sid3.jsonl"
            s5 = sessions_dir / "2026" / "11" / "22" / "rollout-2026-11-22-sid5.jsonl"
            _write_codex_session(s0, "sid0", 0)
            _write_codex_session(s3, "sid3", 3)
            _write_codex_session(s5, "sid5", 5)

            env = {"OOS_CODEX_SESSIONS_DIR": str(sessions_dir)}

            # 0 compactions without contract -> silent on UserPromptSubmit & Stop
            for ev in ("UserPromptSubmit", "Stop"):
                res = _run_hook(TRIPWIRE, ["--host", "codex"], {"session_id": "sid0", "cwd": str(cwd), "hook_event_name": ev}, env=env)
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

            # 3 compactions -> WARNING on both UserPromptSubmit and Stop
            res_3_up = _run_hook(
                TRIPWIRE,
                ["--host", "codex"],
                {"session_id": "sid3", "cwd": str(cwd), "hook_event_name": "UserPromptSubmit"},
                env=env,
            )
            self.assertIn("WARNING: compaction #3 (>=3)", json.loads(res_3_up.stdout)["hookSpecificOutput"]["additionalContext"])

            res_3_stop = _run_hook(
                TRIPWIRE,
                ["--host", "codex"],
                {"session_id": "sid3", "cwd": str(cwd), "hook_event_name": "Stop"},
                env=env,
            )
            self.assertIn("WARNING: compaction #3 (>=3)", json.loads(res_3_stop.stdout)["systemMessage"])

            # 5 compactions via transcript_path -> HARD STOP RECOMMENDED
            res_5 = _run_hook(
                TRIPWIRE,
                ["--host", "codex"],
                {"session_id": "sid5", "transcript_path": str(s5), "cwd": str(cwd), "hook_event_name": "UserPromptSubmit"},
                env=env,
            )
            self.assertIn("HARD STOP RECOMMENDED: compaction #5 (>=5)", json.loads(res_5.stdout)["hookSpecificOutput"]["additionalContext"])

    def test_claude_0_3_5_compactions_and_fail_open(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            proj_dir = d / "claude_projects"
            cwd = d / "work"
            cwd.mkdir()

            c0 = proj_dir / "proj-a" / "cl0.jsonl"
            c3 = proj_dir / "proj-a" / "cl3.jsonl"
            c5 = proj_dir / "proj-a" / "cl5.jsonl"
            _write_claude_session(c0, "cl0", 0)
            _write_claude_session(c3, "cl3", 3)
            _write_claude_session(c5, "cl5", 5)

            env = {"OOS_CLAUDE_PROJECTS_DIR": str(proj_dir)}

            res0 = _run_hook(TRIPWIRE, ["--host", "claude"], {"session_id": "cl0", "cwd": str(cwd), "hook_event_name": "UserPromptSubmit"}, env=env)
            self.assertEqual(res0.returncode, 0)
            self.assertEqual(res0.stdout.strip(), "")

            res3 = _run_hook(TRIPWIRE, ["--host", "claude"], {"session_id": "cl3", "cwd": str(cwd), "hook_event_name": "Stop"}, env=env)
            self.assertIn("WARNING: compaction #3 (>=3)", json.loads(res3.stdout)["systemMessage"])

            res5 = _run_hook(TRIPWIRE, ["--host", "claude"], {"session_id": "cl5", "cwd": str(cwd), "hook_event_name": "UserPromptSubmit"}, env=env)
            self.assertIn("HARD STOP RECOMMENDED: compaction #5 (>=5)", json.loads(res5.stdout)["hookSpecificOutput"]["additionalContext"])

            # Bad JSON stdin must fail open (exit 0, no traceback)
            bad = _run_hook(TRIPWIRE, ["--host", "claude"], "{bad json", env=env)
            self.assertEqual(bad.returncode, 0)
            self.assertEqual(bad.stdout.strip(), "")


class RomWriteGateTests(unittest.TestCase):
    def _assert_blocked(self, command: str, *, host: str = "codex", cwd: str = "/Users/scawful/src/hobby/oracle-of-secrets") -> None:
        res = _run_hook(
            ROM_GATE,
            ["--host", host],
            {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd},
        )
        self.assertEqual(res.returncode, 0, msg=f"Command crashed gate: {command}")
        self.assertTrue(res.stdout.strip(), msg=f"Expected block for {command!r} ({host}), got silent allow")
        out = json.loads(res.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        self.assertEqual(out["permissionDecision"], "deny" if host == "codex" else "ask")

    def _assert_allowed(self, command: str, *, host: str = "codex", cwd: str = "/Users/scawful/src/hobby/oracle-of-secrets") -> None:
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
            'python3 -c "open(\'Roms/oos168.sfc\', \'wb\').write(b\'x\')"',
            "bash -c 'cp /tmp/a.sfc Roms/oos168.sfc'",
        ]
        for host in ("codex", "claude"):
            for cmd in unsafe:
                with self.subTest(host=host, cmd=cmd):
                    self._assert_blocked(cmd, host=host)

    def test_allows_scratch_and_readonly_commands(self) -> None:
        safe = [
            "z3ed overworld-validate --rom /Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom",
            "z3ed overworld-set-tile --rom /tmp/work.sfc --write",
            "cp /Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom /tmp/work.sfc",
            "cp Roms/oos168.sfc /Users/scawful/src/hobby/oracle-of-secrets-scratch/lane1/work.sfc",
            "asar Oracle_main.asm /private/tmp/oos168x.sfc",
            "python3 stage.py --apply --rom /tmp/work.sfc",
            "python3 stage.py --write --rom /private/tmp/work.sfc",
            "python3 stage.py --apply --rom /var/folders/ab/cd/work.sfc",
            "python3 stage.py --apply --rom /Users/scawful/src/hobby/oracle-of-secrets-scratch/lane1/work.sfc",
            "python3 stage.py --apply --rom /Users/scawful/.context/projects/oracle-of-secrets/scratchpad/lane1/work.sfc",
            "python3 Scripts/Overworld/check_ow_grammar.py --rom Roms/oos168x.sfc",
            'python3 -m unittest discover -s Scripts/Validate/tests -p "test_*.py"',
            "./Scripts/Build/build_rom.sh 168",
        ]
        for host in ("codex", "claude"):
            for cmd in safe:
                with self.subTest(host=host, cmd=cmd):
                    self._assert_allowed(cmd, host=host)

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


if __name__ == "__main__":
    unittest.main()
