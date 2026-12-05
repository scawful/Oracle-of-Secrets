"""Tests for Scripts/Build/local_ci.py (workflow registry and drift)."""
from __future__ import annotations

import json
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
