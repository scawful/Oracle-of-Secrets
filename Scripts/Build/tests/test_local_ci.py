"""Tests for Scripts/Build/local_ci.py (workflow registry and drift)."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import local_ci  # noqa: E402

FIXTURE_WF = textwrap.dedent(
    """\
    name: Fixture
    on: push
    jobs:
      alpha:
        runs-on: ubuntu-latest
        steps:
          - name: Checkout
            uses: actions/checkout@v4
          - name: Build tool
            run: echo build
          - name: Real check
            run: echo ok
      beta:
        steps:
          - name: Optional gate
            if: github.event_name == 'pull_request'
            run: python3 gate.py
    """
)


class DriftTests(unittest.TestCase):
    def test_fixture_uncovered_step_reports_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wf_dir = root / ".github" / "workflows"
            wf_dir.mkdir(parents=True)
            (wf_dir / "test-rom.yml").write_text(
                "name: t\non: push\njobs:\n  j:\n    steps:\n      - name: Surprise\n        run: true\n"
            )
            for name in ("manifest-tests.yml", "sprite-pose-tests.yml"):
                (wf_dir / name).write_text(
                    "name: x\non: push\njobs:\n  j:\n    steps:\n      - name: Placeholder\n        run: true\n"
                )
            # Point registry workflows at fixtures by temporarily patching
            orig = local_ci.MONITORED_WORKFLOWS
            try:
                local_ci.MONITORED_WORKFLOWS = tuple(orig)
                errs = local_ci.check_registry_drift(root)
            finally:
                local_ci.MONITORED_WORKFLOWS = orig
            self.assertTrue(any("uncovered step" in e for e in errs))

    def test_master_workflows_match_registry(self):
        root = Path(__file__).resolve().parents[3]
        self.assertEqual(local_ci.check_registry_drift(root), [])

    def test_registry_has_no_duplicates(self):
        local_ci._registry_index()


class YamlScriptTests(unittest.TestCase):
    def test_run_block_loaded_and_transformed(self):
        root = Path(__file__).resolve().parents[3]
        reg = local_ci._registry_index()[
            ("test-rom.yml", "lua-check", "Check Lua Syntax")
        ]
        script = local_ci.get_step_run_script(
            root, "test-rom.yml", "lua-check", "Check Lua Syntax", reg
        )
        self.assertIsNotNone(script)
        self.assertIn('"$LOCAL_CI_LUAC"', script)
        self.assertNotIn("luac5.4", script)

    def test_load_workflow_yaml_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wf.yml"
            path.write_text(FIXTURE_WF)
            data = local_ci.load_workflow_yaml(path)
            self.assertIn("jobs", data)
            names = [n for _j, n, _s in local_ci.workflow_steps(data)]
            self.assertEqual(
                names,
                ["Checkout", "Build tool", "Real check", "Optional gate"],
            )


class JobSelectionTests(unittest.TestCase):
    def test_unknown_job_exits(self):
        with self.assertRaises(SystemExit):
            local_ci.resolve_job_selection(["no-such-job"])

    def test_default_selects_all(self):
        self.assertEqual(len(local_ci.resolve_job_selection(None)), len(local_ci.all_jobs()))


class WorkspaceAndAsmCheckInputTests(unittest.TestCase):
    def test_materialize_workspace_excludes_gitignored_caches_preserves_d4_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Host gitignored artifacts that must not leak into an isolated workspace
            (root / ".cache" / "binaries").mkdir(parents=True)
            (root / ".cache" / "special_overworld_native_data.asm").write_text("stale\n")
            (root / ".cache" / "binaries" / "resident-atlas.bin").write_bytes(b"\x00\x01")
            (root / "Dungeons" / "generated" / "d4_water").mkdir(parents=True)
            (root / "Dungeons" / "generated" / "d4_water" / "25-low.bin").write_bytes(b"stale")
            (root / "Roms").mkdir()
            (root / "Roms" / "oos168.sfc").write_bytes(b"rom")
            (root / "Backups").mkdir()
            (root / "Backups" / "old.sfc").write_bytes(b"old")
            (root / "build").mkdir()
            (root / "build" / "out.txt").write_text("build\n")
            # Tracked controls that must be preserved verbatim
            (root / "Data" / "Rooms" / "d4_water").mkdir(parents=True)
            (root / "Data" / "Rooms" / "d4_water" / "25-low.bin").write_bytes(b"source-stream")
            (root / "Dungeons" / "generated" / "water_fill_table.asm").write_text("; tracked\n")
            (root / "Oracle_main.asm").write_text("; entry\n")

            copy = local_ci.materialize_workspace(root)
            self.addCleanup(shutil.rmtree, copy, True)

            self.assertFalse((copy / ".cache").exists())
            self.assertFalse((copy / "Dungeons" / "generated" / "d4_water").exists())
            self.assertFalse((copy / "Roms").exists())
            self.assertFalse((copy / "Backups").exists())
            self.assertFalse((copy / "build").exists())

            self.assertEqual(
                (copy / "Data" / "Rooms" / "d4_water" / "25-low.bin").read_bytes(),
                b"source-stream",
            )
            self.assertEqual(
                (copy / "Dungeons" / "generated" / "water_fill_table.asm").read_text(),
                "; tracked\n",
            )
            self.assertEqual((copy / "Oracle_main.asm").read_text(), "; entry\n")

    def test_prepare_asm_check_inputs_generates_deterministic_cache_and_room_state(self):
        repo_root = Path(__file__).resolve().parents[3]
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "Data").mkdir(parents=True)
            (ws / "Scripts" / "Generate").mkdir(parents=True)
            shutil.copy2(repo_root / "Data" / "room_state.json", ws / "Data" / "room_state.json")
            shutil.copy2(
                repo_root / "Scripts" / "Generate" / "generate_room_state_table.py",
                ws / "Scripts" / "Generate" / "generate_room_state_table.py",
            )
            (ws / "Dungeons" / "generated" / "d4_water").mkdir(parents=True)
            (ws / "Dungeons" / "generated" / "d4_water" / "25-low.bin").write_bytes(b"stale")
            shutil.copy2(
                repo_root / "Dungeons" / "generated" / "room_state_table.asm",
                ws / "Dungeons" / "generated" / "room_state_table.asm",
            )

            prepared = local_ci.prepare_asm_check_inputs(ws)
            self.assertEqual(
                prepared,
                [
                    ".cache/special_overworld_reader_constants.asm",
                    ".cache/special_overworld_native_data.asm",
                    "Dungeons/generated/room_state_table.asm",
                ],
            )

            constants = (ws / ".cache" / "special_overworld_reader_constants.asm").read_text(encoding="utf-8")
            native_data = (ws / ".cache" / "special_overworld_native_data.asm").read_text(encoding="utf-8")
            room_state = (ws / "Dungeons" / "generated" / "room_state_table.asm").read_text(encoding="utf-8")

            self.assertIn("!SPECIAL_OVERWORLD_NATIVE = 0", constants)
            self.assertIn("!SPECIAL_OVERWORLD_NATIVE_COMPILED = 0", constants)
            self.assertIn("!SPECIAL_OVERWORLD_SEMANTIC_ENABLED = 0", constants)
            self.assertNotIn("assert read", constants)
            self.assertIn("assert !SPECIAL_OVERWORLD_NATIVE_COMPILED == 0", native_data)
            self.assertNotIn("assert read", native_data)
            self.assertFalse((ws / "Dungeons" / "generated" / "d4_water").exists())
            self.assertEqual(
                room_state,
                (repo_root / "Dungeons" / "generated" / "room_state_table.asm").read_text(encoding="utf-8"),
            )

            # Idempotent / deterministic on repeat invocation
            local_ci.prepare_asm_check_inputs(ws)
            self.assertEqual(
                (ws / ".cache" / "special_overworld_reader_constants.asm").read_text(encoding="utf-8"),
                constants,
            )
            self.assertEqual(
                (ws / ".cache" / "special_overworld_native_data.asm").read_text(encoding="utf-8"),
                native_data,
            )
            self.assertEqual(
                (ws / "Dungeons" / "generated" / "room_state_table.asm").read_text(encoding="utf-8"),
                room_state,
            )

    def test_prepare_asm_check_inputs_fails_loudly_on_bad_room_state_json(self):
        repo_root = Path(__file__).resolve().parents[3]
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "Data").mkdir(parents=True)
            (ws / "Scripts" / "Generate").mkdir(parents=True)
            (ws / "Data" / "room_state.json").write_text('{"schema_version": 99}\n', encoding="utf-8")
            shutil.copy2(
                repo_root / "Scripts" / "Generate" / "generate_room_state_table.py",
                ws / "Scripts" / "Generate" / "generate_room_state_table.py",
            )
            with self.assertRaises(RuntimeError):
                local_ci.prepare_asm_check_inputs(ws)

    def test_prepare_asm_check_inputs_fails_on_stale_room_state_table(self):
        repo_root = Path(__file__).resolve().parents[3]
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "Data").mkdir(parents=True)
            (ws / "Scripts" / "Generate").mkdir(parents=True)
            (ws / "Dungeons" / "generated").mkdir(parents=True)
            shutil.copy2(repo_root / "Data" / "room_state.json", ws / "Data" / "room_state.json")
            shutil.copy2(
                repo_root / "Scripts" / "Generate" / "generate_room_state_table.py",
                ws / "Scripts" / "Generate" / "generate_room_state_table.py",
            )
            stale = ws / "Dungeons" / "generated" / "room_state_table.asm"
            stale.write_text("; stale tracked table\n", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                local_ci.prepare_asm_check_inputs(ws)
            self.assertEqual(stale.read_text(encoding="utf-8"), "; stale tracked table\n")

    def test_run_all_resolves_only_tools_for_selected_jobs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ws = root / "ws"
            ws.mkdir()
            captured: dict[str, object] = {}

            def fake_execute(
                jobs, *, workspace, source_root, env_base, parallel, keep_going, keep_workspace=False
            ):
                captured["env"] = dict(env_base)
                return [local_ci.JobResult(j.job_key, True) for j in jobs]

            with (
                mock.patch.object(local_ci, "find_asar", return_value=Path("/fake/asar")) as m_asar,
                mock.patch.object(local_ci, "find_luac", side_effect=SystemExit("no luac")) as m_luac,
                mock.patch.object(local_ci, "find_node", side_effect=SystemExit("no node")) as m_node,
                mock.patch.object(local_ci, "materialize_workspace", return_value=ws),
                mock.patch.object(local_ci, "execute_jobs", side_effect=fake_execute),
            ):
                results, drift, out_ws = local_ci.run_all(
                    repo_root=root,
                    jobs=local_ci.resolve_job_selection(["test-rom:asm-check"]),
                    parallel=1,
                    keep_going=False,
                    skip_drift=True,
                )
            self.assertEqual(drift, [])
            self.assertEqual(out_ws, ws)
            self.assertEqual([r.job_key for r in results], ["test-rom:asm-check"])
            m_asar.assert_called_once()
            m_luac.assert_not_called()
            m_node.assert_not_called()
            self.assertEqual(captured["env"]["LOCAL_CI_ASAR"], "/fake/asar")
            self.assertNotIn("LOCAL_CI_LUAC", captured["env"])

    def test_find_asar_honors_asar_bin_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_asar = Path(tmp) / "asar"
            fake_asar.write_text("#!/bin/sh\n")
            env = {k: v for k, v in os.environ.items() if k != "LOCAL_CI_ASAR"}
            env["ASAR_BIN"] = str(fake_asar)
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertEqual(local_ci.find_asar(), fake_asar)

    def test_cli_accepts_singular_job_flag(self):
        captured: dict[str, list[str]] = {}

        def fake_run_all(
            *, repo_root, jobs, parallel, keep_going, skip_drift, keep_workspace=False
        ):
            captured["jobs"] = [j.job_key for j in jobs]
            return [local_ci.JobResult("test-rom:asm-check", True)], [], None

        buf = io.StringIO()
        with (
            mock.patch.object(local_ci, "run_all", side_effect=fake_run_all),
            contextlib.redirect_stdout(buf),
        ):
            rc = local_ci.main(["--job", "test-rom:asm-check", "--skip-drift", "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(captured["jobs"], ["test-rom:asm-check"])
        self.assertEqual(json.loads(buf.getvalue())["results"][0]["job"], "test-rom:asm-check")

    def test_materialize_workspace_preserves_tracked_roms_and_excludes_untracked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", str(root)], check=True, capture_output=True)
            tracked_meta = root / "Roms" / "SaveStates" / "overworld" / "metadata.json"
            tracked_meta.parent.mkdir(parents=True)
            tracked_meta.write_text('{"states": {}}\n', encoding="utf-8")
            (root / "Oracle_main.asm").write_text("; entry\n", encoding="utf-8")
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(root),
                    "add",
                    "-f",
                    "Roms/SaveStates/overworld/metadata.json",
                    "Oracle_main.asm",
                ],
                check=True,
                capture_output=True,
            )
            # Untracked host ROMs, savestates, and subfolders under Roms/ must not leak
            (root / "Roms" / "oos168.sfc").write_bytes(b"rom")
            (root / "Roms" / "SaveStates" / "overworld" / "slot1.mss").write_bytes(b"state")
            (root / "Roms" / "Playtest").mkdir(parents=True)
            (root / "Roms" / "Playtest" / "notes.txt").write_text("untracked\n", encoding="utf-8")
            (root / "Roms" / "SaveStates" / "oos168x").mkdir(parents=True)
            (root / "Roms" / "SaveStates" / "oos168x" / "slot.srm").write_bytes(b"sram")

            copy = local_ci.materialize_workspace(root)
            self.addCleanup(shutil.rmtree, copy, True)

            self.assertEqual(
                (copy / "Roms" / "SaveStates" / "overworld" / "metadata.json").read_text(encoding="utf-8"),
                '{"states": {}}\n',
            )
            self.assertFalse((copy / "Roms" / "oos168.sfc").exists())
            self.assertFalse((copy / "Roms" / "SaveStates" / "overworld" / "slot1.mss").exists())
            self.assertFalse((copy / "Roms" / "Playtest").exists())
            self.assertFalse((copy / "Roms" / "SaveStates" / "oos168x").exists())
            self.assertEqual((copy / "Oracle_main.asm").read_text(encoding="utf-8"), "; entry\n")

    def test_materialize_workspace_skips_roms_dir_when_git_tracks_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", str(root)], check=True, capture_output=True)
            (root / "Oracle_main.asm").write_text("; entry\n", encoding="utf-8")
            subprocess.run(
                ["git", "-C", str(root), "add", "-f", "Oracle_main.asm"],
                check=True,
                capture_output=True,
            )
            (root / "Roms" / "Playtest").mkdir(parents=True)
            (root / "Roms" / "oos168.sfc").write_bytes(b"rom")
            (root / "Roms" / "Playtest" / "notes.txt").write_text("untracked\n", encoding="utf-8")

            copy = local_ci.materialize_workspace(root)
            self.addCleanup(shutil.rmtree, copy, True)

            self.assertFalse((copy / "Roms").exists())
            self.assertEqual((copy / "Oracle_main.asm").read_text(encoding="utf-8"), "; entry\n")

    def test_materialize_workspace_plain_export_keeps_roms_metadata_skips_rom_binaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta = root / "Roms" / "SaveStates" / "overworld" / "metadata.json"
            meta.parent.mkdir(parents=True)
            meta.write_text('{"states": {}}\n', encoding="utf-8")
            (root / "Roms" / "oos168.sfc").write_bytes(b"rom")
            (root / "Roms" / "oos168.sfc_backup_20260915").write_bytes(b"bak")
            (root / "Roms" / "SaveStates" / "overworld" / "slot1.mss").write_bytes(b"state")

            copy = local_ci.materialize_workspace(root)
            self.addCleanup(shutil.rmtree, copy, True)

            self.assertEqual(
                (copy / "Roms" / "SaveStates" / "overworld" / "metadata.json").read_text(encoding="utf-8"),
                '{"states": {}}\n',
            )
            self.assertFalse((copy / "Roms" / "oos168.sfc").exists())
            self.assertFalse((copy / "Roms" / "oos168.sfc_backup_20260915").exists())
            self.assertFalse((copy / "Roms" / "SaveStates" / "overworld" / "slot1.mss").exists())

    def test_multi_job_keep_workspace_preserves_and_prints_isolated_asm_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Oracle_main.asm").write_text("; entry\n", encoding="utf-8")
            seen_workspaces: dict[str, Path] = {}

            def fake_run_job(spec, *, workspace, source_root, env_base, keep_going):
                seen_workspaces[spec.job_key] = workspace
                self.addCleanup(shutil.rmtree, workspace, True)
                if spec.job_key == "test-rom:asm-check":
                    (workspace / "asm_marker.txt").write_text("inspect-me\n", encoding="utf-8")
                    return local_ci.JobResult(spec.job_key, False)
                return local_ci.JobResult(spec.job_key, True)

            buf = io.StringIO()
            with contextlib.ExitStack() as stack:
                stack.enter_context(mock.patch.object(local_ci, "find_asar", return_value=Path("/fake/asar")))
                stack.enter_context(mock.patch.object(local_ci, "find_luac", return_value=Path("/fake/luac")))
                stack.enter_context(mock.patch.object(local_ci, "run_job", side_effect=fake_run_job))
                stack.enter_context(contextlib.redirect_stdout(buf))
                rc = local_ci.main(
                    [
                        "--jobs",
                        "test-rom:asm-check",
                        "test-rom:lua-check",
                        "--skip-drift",
                        "--keep-workspace",
                        "--root",
                        str(root),
                    ]
                )

            self.assertEqual(rc, 1)
            asm_ws = seen_workspaces["test-rom:asm-check"]
            lua_ws = seen_workspaces["test-rom:lua-check"]
            self.assertNotEqual(asm_ws, lua_ws)
            self.assertTrue(lua_ws.is_dir())
            self.assertTrue(asm_ws.is_dir())
            self.assertEqual((asm_ws / "asm_marker.txt").read_text(encoding="utf-8"), "inspect-me\n")
            out = buf.getvalue()
            self.assertIn(f"temp workspace kept: {lua_ws}", out)
            self.assertIn(f"temp workspace kept (test-rom:asm-check): {asm_ws}", out)

    def test_multi_job_keep_workspace_json_reports_isolated_asm_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Oracle_main.asm").write_text("; entry\n", encoding="utf-8")
            seen_workspaces: dict[str, Path] = {}

            def fake_run_job(spec, *, workspace, source_root, env_base, keep_going):
                seen_workspaces[spec.job_key] = workspace
                self.addCleanup(shutil.rmtree, workspace, True)
                return local_ci.JobResult(spec.job_key, True)

            buf = io.StringIO()
            with contextlib.ExitStack() as stack:
                stack.enter_context(mock.patch.object(local_ci, "find_asar", return_value=Path("/fake/asar")))
                stack.enter_context(mock.patch.object(local_ci, "find_luac", return_value=Path("/fake/luac")))
                stack.enter_context(mock.patch.object(local_ci, "run_job", side_effect=fake_run_job))
                stack.enter_context(contextlib.redirect_stdout(buf))
                rc = local_ci.main(
                    [
                        "--jobs",
                        "test-rom:asm-check",
                        "test-rom:lua-check",
                        "--skip-drift",
                        "--keep-workspace",
                        "--json",
                        "--root",
                        str(root),
                    ]
                )

            self.assertEqual(rc, 0)
            asm_ws = seen_workspaces["test-rom:asm-check"]
            lua_ws = seen_workspaces["test-rom:lua-check"]
            self.assertTrue(asm_ws.is_dir())
            self.assertTrue(lua_ws.is_dir())
            data = json.loads(buf.getvalue())
            self.assertEqual(data["workspace"], str(lua_ws))
            self.assertEqual(data["job_workspaces"], {"test-rom:asm-check": str(asm_ws)})
            by_job = {entry["job"]: entry for entry in data["results"]}
            self.assertEqual(by_job["test-rom:asm-check"]["workspace"], str(asm_ws))
            self.assertNotIn("workspace", by_job["test-rom:lua-check"])

    def test_multi_job_default_deletes_both_main_and_isolated_asm_workspaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Oracle_main.asm").write_text("; entry\n", encoding="utf-8")
            seen_workspaces: dict[str, Path] = {}

            def fake_run_job(spec, *, workspace, source_root, env_base, keep_going):
                seen_workspaces[spec.job_key] = workspace
                self.addCleanup(shutil.rmtree, workspace, True)
                return local_ci.JobResult(spec.job_key, True)

            buf = io.StringIO()
            with contextlib.ExitStack() as stack:
                stack.enter_context(mock.patch.object(local_ci, "find_asar", return_value=Path("/fake/asar")))
                stack.enter_context(mock.patch.object(local_ci, "find_luac", return_value=Path("/fake/luac")))
                stack.enter_context(mock.patch.object(local_ci, "run_job", side_effect=fake_run_job))
                stack.enter_context(contextlib.redirect_stdout(buf))
                rc = local_ci.main(
                    [
                        "--jobs",
                        "test-rom:asm-check",
                        "test-rom:lua-check",
                        "--skip-drift",
                        "--root",
                        str(root),
                    ]
                )

            self.assertEqual(rc, 0)
            asm_ws = seen_workspaces["test-rom:asm-check"]
            lua_ws = seen_workspaces["test-rom:lua-check"]
            self.assertNotEqual(asm_ws, lua_ws)
            self.assertFalse(lua_ws.exists())
            self.assertFalse(asm_ws.exists())
            self.assertNotIn("temp workspace kept", buf.getvalue())

    def test_single_job_asm_check_keep_workspace_prints_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Oracle_main.asm").write_text("; entry\n", encoding="utf-8")
            seen_workspaces: dict[str, Path] = {}

            def fake_run_job(spec, *, workspace, source_root, env_base, keep_going):
                seen_workspaces[spec.job_key] = workspace
                self.addCleanup(shutil.rmtree, workspace, True)
                return local_ci.JobResult(spec.job_key, True)

            buf = io.StringIO()
            with contextlib.ExitStack() as stack:
                stack.enter_context(mock.patch.object(local_ci, "find_asar", return_value=Path("/fake/asar")))
                stack.enter_context(mock.patch.object(local_ci, "run_job", side_effect=fake_run_job))
                stack.enter_context(contextlib.redirect_stdout(buf))
                rc = local_ci.main(
                    [
                        "--jobs",
                        "test-rom:asm-check",
                        "--skip-drift",
                        "--keep-workspace",
                        "--root",
                        str(root),
                    ]
                )

            self.assertEqual(rc, 0)
            asm_ws = seen_workspaces["test-rom:asm-check"]
            self.assertTrue(asm_ws.is_dir())
            out = buf.getvalue()
            self.assertEqual(out.count("temp workspace kept"), 1)
            self.assertIn(f"temp workspace kept: {asm_ws}", out)
            self.assertNotIn("temp workspace kept (test-rom:asm-check)", out)


class Oosow192NativeReaderGateTests(unittest.TestCase):
    def test_build_native_reader_gate_probe_extracts_real_oracle_main_gates(self):
        repo_root = Path(__file__).resolve().parents[3]
        oracle_main = (repo_root / "Oracle_main.asm").read_text(encoding="utf-8")
        probe = local_ci.build_native_reader_gate_probe(oracle_main)

        self.assertIn("lorom\n", probe)
        self.assertIn('incsrc "Util/macros.asm"', probe)
        self.assertIn("if read4($28F000) == $4F534F4F && read4($28F004) == $32393157", probe)
        self.assertIn('incsrc ".cache/special_overworld_reader_constants.asm"', probe)
        self.assertIn("assert read4($28F01C) == !SPECIAL_OVERWORLD_DIRECTORY_CRC", probe)
        self.assertIn("assert !SPECIAL_OVERWORLD_SEMANTIC_ENABLED == 1", probe)
        self.assertIn("if read2($28F008) == $0004 || read2($28F008) == $0005", probe)
        self.assertIn('incsrc ".cache/special_overworld_native_data.asm"', probe)
        self.assertIn("org $008000\ndb $00\n", probe)
        self.assertNotIn('incsrc "Core/structs.asm"', probe)
        self.assertNotIn('incsrc "Overworld/lyra_native_loaders.asm"', probe)

        with self.assertRaises(ValueError):
            local_ci.build_native_reader_gate_probe(
                oracle_main.replace("if read4($28F000)", "; removed")
            )
        with self.assertRaises(ValueError):
            local_ci.build_native_reader_gate_probe(
                oracle_main.replace('incsrc ".cache/special_overworld_native_data.asm"', "; removed")
            )

    def test_build_native_reader_gate_script_is_deterministic_and_covers_row406_stubs(self):
        script_a = local_ci.build_native_reader_gate_script()
        script_b = local_ci.build_native_reader_gate_script()
        self.assertEqual(script_a, script_b)

        for token in (
            "count=64",
            "seek=1339392",
            "seek=1339400",
            "seek=1339420",
            "printf 'OOSOW192'",
            "printf 'ICSO'",
            "$4F534349",
            "trap cleanup EXIT",
            "ordinary_160_control",
            "rev3_row406_constants_stub",
            "rev3_mismatched_native_flag",
            "rev3_matching_native_constants",
            "rev3_stale_directory_crc",
            "rev4_uncompiled_rejected",
            "rev4_row406_native_data_stub",
            "rev5_semantic_unadmitted",
            "rev5_wrong_semantic_revision",
            "rev5_row406_native_data_stub",
            "local_ci asm-check stub cannot assemble compiled native special-overworld data",
            "Native reader constants are stale; run build_rom.sh",
            "Revision5 requires explicit semantic Build admission",
        ):
            self.assertIn(token, script_a)

    def test_run_job_asm_check_runs_native_reader_gate_and_surfaces_failure(self):
        repo_root = Path(__file__).resolve().parents[3]
        spec = local_ci.resolve_job_selection(["test-rom:asm-check"])[0]
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            shutil.copy2(repo_root / "Oracle_main.asm", ws / "Oracle_main.asm")

            seen_probe_present: list[bool] = []

            def fake_shell_pass(script, *, cwd, env):
                if "OOSOW192" in script:
                    seen_probe_present.append((cwd / local_ci.OOSOW192_PROBE_NAME).is_file())
                    return 0, "OOSOW192 native reader gate passed (10/10 cases)\n"
                return 0, "ok\n"

            with contextlib.ExitStack() as stack:
                stack.enter_context(
                    mock.patch.object(local_ci, "get_step_run_script", return_value="echo ok")
                )
                stack.enter_context(
                    mock.patch.object(local_ci, "_run_shell", side_effect=fake_shell_pass)
                )
                res_ok = local_ci.run_job(
                    spec,
                    workspace=ws,
                    source_root=repo_root,
                    env_base={"LOCAL_CI_ASAR": "/fake/asar"},
                    keep_going=False,
                )

            self.assertTrue(res_ok.success)
            self.assertEqual(seen_probe_present, [True])
            self.assertEqual(res_ok.steps[-1].step_name, local_ci.OOSOW192_GATE_STEP_NAME)
            self.assertEqual(res_ok.steps[-1].returncode, 0)
            self.assertFalse((ws / local_ci.OOSOW192_PROBE_NAME).exists())

            def fake_shell_fail(script, *, cwd, env):
                if "OOSOW192" in script:
                    return 1, "FAIL: [rev4_row406_native_data_stub] expected Asar failure\n"
                return 0, "ok\n"

            with contextlib.ExitStack() as stack:
                stack.enter_context(
                    mock.patch.object(local_ci, "get_step_run_script", return_value="echo ok")
                )
                stack.enter_context(
                    mock.patch.object(local_ci, "_run_shell", side_effect=fake_shell_fail)
                )
                res_fail = local_ci.run_job(
                    spec,
                    workspace=ws,
                    source_root=repo_root,
                    env_base={"LOCAL_CI_ASAR": "/fake/asar"},
                    keep_going=False,
                )

            self.assertFalse(res_fail.success)
            self.assertEqual(res_fail.steps[-1].step_name, local_ci.OOSOW192_GATE_STEP_NAME)
            self.assertEqual(res_fail.steps[-1].returncode, 1)
            self.assertEqual(
                res_fail.steps[-1].first_error_line,
                "FAIL: [rev4_row406_native_data_stub] expected Asar failure",
            )
            self.assertFalse((ws / local_ci.OOSOW192_PROBE_NAME).exists())

    def test_live_asar_native_reader_gate_passes_and_catches_weakened_guards(self):
        try:
            asar = local_ci.find_asar()
        except SystemExit:
            self.skipTest("Asar binary not available")

        repo_root = Path(__file__).resolve().parents[3]
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "Util").mkdir()
            (ws / "Config").mkdir()
            shutil.copy2(repo_root / "Oracle_main.asm", ws / "Oracle_main.asm")
            shutil.copy2(repo_root / "Util" / "macros.asm", ws / "Util" / "macros.asm")
            shutil.copy2(repo_root / "Config" / "module_flags.asm", ws / "Config" / "module_flags.asm")
            shutil.copy2(repo_root / "Config" / "feature_flags.asm", ws / "Config" / "feature_flags.asm")
            local_ci.prepare_asm_check_inputs(ws)

            orig_constants = (ws / ".cache" / "special_overworld_reader_constants.asm").read_text(encoding="utf-8")
            orig_native_data = (ws / ".cache" / "special_overworld_native_data.asm").read_text(encoding="utf-8")
            oracle_main = (ws / "Oracle_main.asm").read_text(encoding="utf-8")
            env = dict(os.environ)
            env["LOCAL_CI_ASAR"] = str(asar)

            # Unaffected control: unmodified Oracle_main.asm + Row 406 stubs pass all 10 cases.
            (ws / local_ci.OOSOW192_PROBE_NAME).write_text(
                local_ci.build_native_reader_gate_probe(oracle_main), encoding="utf-8"
            )
            rc, log = local_ci._run_shell(local_ci.build_native_reader_gate_script(), cwd=ws, env=env)
            self.assertEqual(rc, 0, log)
            self.assertIn("OOSOW192 native reader gate passed (10/10 cases)", log)
            self.assertEqual(
                (ws / ".cache" / "special_overworld_reader_constants.asm").read_text(encoding="utf-8"),
                orig_constants,
            )
            self.assertEqual(
                (ws / ".cache" / "special_overworld_native_data.asm").read_text(encoding="utf-8"),
                orig_native_data,
            )
            self.assertFalse((ws / ".cache" / "oosow192_fixture").exists())
            self.assertFalse((ws / local_ci.OOSOW192_PROBE_NAME).exists())

            # Failing example 1: weakening Oracle_main.asm's directory CRC assert fails case 4.
            weakened_main = oracle_main.replace(
                'assert read4($28F01C) == !SPECIAL_OVERWORLD_DIRECTORY_CRC, "Native reader constants are stale; run build_rom.sh"',
                "; weakened CRC guard",
            )
            self.assertNotEqual(weakened_main, oracle_main)
            (ws / local_ci.OOSOW192_PROBE_NAME).write_text(
                local_ci.build_native_reader_gate_probe(weakened_main), encoding="utf-8"
            )
            rc_crc, log_crc = local_ci._run_shell(local_ci.build_native_reader_gate_script(), cwd=ws, env=env)
            self.assertNotEqual(rc_crc, 0)
            self.assertIn("FAIL: [rev3_stale_directory_crc]", log_crc)

            # Failing example 2: weakening Row 406's fail-closed native-data stub fails case 6.
            (ws / local_ci.OOSOW192_PROBE_NAME).write_text(
                local_ci.build_native_reader_gate_probe(oracle_main), encoding="utf-8"
            )
            (ws / ".cache" / "special_overworld_native_data.asm").write_text("; no-op\n", encoding="utf-8")
            rc_stub, log_stub = local_ci._run_shell(local_ci.build_native_reader_gate_script(), cwd=ws, env=env)
            self.assertNotEqual(rc_stub, 0)
            self.assertIn("FAIL: [rev4_row406_native_data_stub]", log_stub)


if __name__ == "__main__":
    unittest.main()
