from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

AGENTS_DIR = Path(__file__).resolve().parents[1]
SCRIPT = AGENTS_DIR / "yaze_worktree.sh"


def _git(cwd: Path, *args: str, allow_file: bool = False) -> subprocess.CompletedProcess[str]:
    cmd = ["git", "-C", str(cwd)]
    if allow_file:
        cmd.extend(["-c", "protocol.file.allow=always"])
    cmd.extend(args)
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
    }
    return subprocess.run(cmd, capture_output=True, text=True, env=env, check=True)


class YazeWorktreeHelperTest(unittest.TestCase):
    def _create_repo_with_submodule(self, root: Path) -> tuple[Path, Path]:
        sub = root / "submod"
        sub.mkdir()
        _git(sub, "init", "-b", "main")
        (sub / "hello.txt").write_text("sub\n", encoding="utf-8")
        _git(sub, "add", "hello.txt")
        _git(sub, "commit", "-m", "init sub")

        repo = root / "yaze"
        repo.mkdir()
        _git(repo, "init", "-b", "main")
        (repo / ".clang-format-version").write_text("22.1.5\n", encoding="utf-8")
        mm_script = repo / "scripts/remote/mm-test.sh"
        mm_script.parent.mkdir(parents=True)
        mm_script.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        mm_script.chmod(0o755)
        _git(repo, "add", ".clang-format-version", "scripts/remote/mm-test.sh")
        _git(repo, "commit", "-m", "init repo")
        _git(repo, "submodule", "add", str(sub), "ext/submod", allow_file=True)
        _git(repo, "commit", "-m", "add submodule")
        return repo, root / "yaze-worktrees"

    def test_dry_run_and_bad_topic_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, wts = self._create_repo_with_submodule(Path(tmp))
            res = subprocess.run(
                [
                    str(SCRIPT),
                    "sample-topic",
                    "--branch", "ss/sample-topic",
                    "--base", "main",
                    "--yaze-repo", str(repo),
                    "--worktrees-root", str(wts),
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("protocol.file.allow=always", res.stdout)
            self.assertFalse((wts / "sample-topic").exists())

            bad = subprocess.run(
                [str(SCRIPT), "../escape", "--yaze-repo", str(repo), "--base", "main"],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(bad.returncode, 0)

    def test_creates_worktree_initializes_file_submodule_and_checks_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo, wts = self._create_repo_with_submodule(Path(tmp))
            res = subprocess.run(
                [
                    str(SCRIPT),
                    "test-wt",
                    "--branch", "ss/test-wt",
                    "--base", "main",
                    "--yaze-repo", str(repo),
                    "--worktrees-root", str(wts),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
            wt = wts / "test-wt"
            self.assertTrue((wt / "ext/submod/hello.txt").is_file())
            self.assertIn("git status clean", res.stdout)
            self.assertIn("submodules initialized", res.stdout)

            # Dirty worktree must fail --check-only.
            (wt / "dirty.txt").write_text("x\n", encoding="utf-8")
            chk = subprocess.run(
                [str(SCRIPT), "--check-only", str(wt)],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(chk.returncode, 0)
            self.assertIn("not clean", chk.stderr)

    def test_strict_clang_format_flags_version_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            repo, wts = self._create_repo_with_submodule(tmp_path)
            # Provide a fake clang-format reporting major version 99 on PATH.
            fake_bin = tmp_path / "bin"
            fake_bin.mkdir()
            cf = fake_bin / "clang-format"
            cf.write_text("#!/usr/bin/env bash\necho 'clang-format version 99.0.0'\n", encoding="utf-8")
            cf.chmod(0o755)
            env = {**os.environ, "PATH": f"{fake_bin}:{os.environ['PATH']}"}

            res = subprocess.run(
                [str(SCRIPT), "--check-only", str(repo), "--strict-clang-format"],
                capture_output=True,
                text=True,
                env=env,
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("clang-format version drift", res.stderr)


if __name__ == "__main__":
    unittest.main()
