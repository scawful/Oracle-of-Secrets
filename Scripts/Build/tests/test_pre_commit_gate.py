#!/usr/bin/env python3
"""Unit tests for Scripts/Build/pre_commit_gate.py and Scripts/Build/install_git_hooks.sh."""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BUILD_DIR = ROOT / "Scripts" / "Build"
if str(BUILD_DIR) not in sys.path:
    sys.path.insert(0, str(BUILD_DIR))

import pre_commit_gate as gate  # noqa: E402


class PreCommitGatePlanTests(unittest.TestCase):
    def test_docs_only_triggers_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            steps = gate.plan_checks(["Docs/README.md"], root=Path(td), mode="staged")
            self.assertEqual(steps, [])

    def test_mc_kits_uses_dungeon_kits_category_and_wall_profiles(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            steps = gate.plan_checks(
                ["Data/graphics/editable/mc_kits/d6_goron_timber/d6_goron_timber.png"],
                root=root,
                mode="staged",
            )
            names = [s["name"] for s in steps]
            self.assertEqual(
                names,
                ["check_vram_layout", "sync_yaze_editable_art", "gen_wall_profiles"],
            )
            self.assertIn("--category", steps[1]["cmd"])
            self.assertIn("dungeon_kits", steps[1]["cmd"])

    def test_manifest_or_general_graphics_runs_full_sync_check(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            steps = gate.plan_checks(
                ["Data/graphics/yaze_editable_manifest.json"],
                root=root,
                mode="staged",
            )
            self.assertEqual(
                [s["name"] for s in steps],
                ["check_vram_layout", "sync_yaze_editable_art", "gen_wall_profiles"],
            )
            self.assertNotIn("--category", steps[1]["cmd"])

    def test_gate_script_triggers_py_compile_and_unittests(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "Scripts/Build/tests").mkdir(parents=True)
            (root / "Scripts/Build/check_vram_layout.py").write_text("x = 1\n")
            (root / "Scripts/Build/tests/test_check_vram_layout.py").write_text("x = 1\n")
            steps = gate.plan_checks(
                ["Scripts/Build/check_vram_layout.py"],
                root=root,
                mode="staged",
            )
            self.assertEqual(
                [s["name"] for s in steps], ["py_compile", "python_rom_writers", "gate_unittests"]
            )


class PreCommitGateGitFixtureTests(unittest.TestCase):
    def _init_repo(self, root: Path) -> None:
        subprocess.run(["git", "init", "-q"], cwd=str(root), check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=str(root), check=True)
        subprocess.run(["git", "config", "user.name", "Tester"], cwd=str(root), check=True)
        (root / "Scripts/Build").mkdir(parents=True)
        (root / "Scripts/Generate").mkdir(parents=True)
        shutil.copy2(BUILD_DIR / "pre_commit_gate.py", root / "Scripts/Build/pre_commit_gate.py")
        (root / "Scripts/Build/check_vram_layout.py").write_text(
            "import sys\nsys.exit(int(open('.vram_rc').read()) if __import__('pathlib').Path('.vram_rc').exists() else 0)\n"
        )
        (root / "Scripts/Generate/sync_yaze_editable_art.py").write_text("import sys\nsys.exit(0)\n")
        (root / "Scripts/Generate/gen_wall_profiles.py").write_text("import sys\nsys.exit(0)\n")
        (root / "README.md").write_text("init\n")
        subprocess.run(["git", "add", "."], cwd=str(root), check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=str(root), check=True)

    def test_staged_bad_python_blocks_and_skip_env_bypasses(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._init_repo(root)
            bad_py = root / "Scripts/bad.py"
            bad_py.write_text("def broken(:\n    pass\n")
            subprocess.run(["git", "add", "Scripts/bad.py"], cwd=str(root), check=True)
            bad_py.write_text("value = 1\n")

            res = subprocess.run(
                [sys.executable, str(root / "Scripts/Build/pre_commit_gate.py"), "--staged", "--root", str(root)],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("Remediate:", res.stderr)

            env = os.environ.copy()
            env["OOS_SKIP_PRECOMMIT"] = "1"
            bypass = subprocess.run(
                [sys.executable, str(root / "Scripts/Build/pre_commit_gate.py"), "--staged", "--root", str(root)],
                cwd=str(root),
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(bypass.returncode, 0)
            self.assertIn("WARNING: OOS_SKIP_PRECOMMIT=1", bypass.stderr)

            subprocess.run(["git", "add", "Scripts/bad.py"], cwd=root, check=True)
            bad_py.write_text("def broken(:\n")
            self.assertEqual(gate.run_gate(root), 0)

    def test_staged_graphics_failure_blocks_with_remediation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._init_repo(root)
            (root / ".vram_rc").write_text("1")
            kit_file = root / "Dungeons/Data/kits/test.kit.json"
            kit_file.parent.mkdir(parents=True)
            kit_file.write_text("{}\n")
            subprocess.run(["git", "add", ".vram_rc", "Dungeons/Data/kits/test.kit.json"], cwd=str(root), check=True)
            (root / ".vram_rc").write_text("0")

            res = subprocess.run(
                [sys.executable, str(root / "Scripts/Build/pre_commit_gate.py"), "--staged", "--root", str(root)],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res.returncode, 1)
            self.assertIn("check_vram_layout", res.stderr)

    def test_install_git_hooks_backs_up_existing_and_guards_older_branches(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            hooks_dir = td_path / "hooks"
            hooks_dir.mkdir()
            existing = hooks_dir / "pre-commit"
            existing.write_text("#!/bin/sh\necho custom-old\n")
            existing.chmod(0o755)

            # Dry run leaves existing untouched
            dry = subprocess.run(
                ["bash", str(BUILD_DIR / "install_git_hooks.sh"), "--hooks-dir", str(hooks_dir), "--dry-run"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertIn("custom-old", existing.read_text())

            # Real install backs up non-Oracle hook and writes shared shim
            inst = subprocess.run(
                ["bash", str(BUILD_DIR / "install_git_hooks.sh"), "--hooks-dir", str(hooks_dir)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(inst.returncode, 0, inst.stderr)
            backups = list(hooks_dir.glob("pre-commit.backup.*"))
            self.assertEqual(len(backups), 1)
            self.assertIn("custom-old", backups[0].read_text())
            self.assertTrue(existing.stat().st_mode & stat.S_IXUSR)

            # Re-install is idempotent (no new backups)
            inst2 = subprocess.run(
                ["bash", str(BUILD_DIR / "install_git_hooks.sh"), "--hooks-dir", str(hooks_dir)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(inst2.returncode, 0, inst2.stderr)
            self.assertEqual(len(list(hooks_dir.glob("pre-commit.backup.*"))), 1)

            # Older branch worktree without pre_commit_gate.py passes gracefully
            older_repo = td_path / "older_repo"
            older_repo.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=str(older_repo), check=True)
            hook_rc = subprocess.run(
                ["bash", str(existing)],
                cwd=str(older_repo),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(hook_rc.returncode, 0, hook_rc.stderr)


if __name__ == "__main__":
    unittest.main()
