"""Tests for Scripts/Build/local_ci.py (workflow registry and drift)."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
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

            def fake_execute(jobs, *, workspace, source_root, env_base, parallel, keep_going):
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

        def fake_run_all(*, repo_root, jobs, parallel, keep_going, skip_drift):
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


if __name__ == "__main__":
    unittest.main()
