#!/usr/bin/env python3
"""Unit tests for Scripts/Agents/landing_manifest.py."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_AGENTS = REPO_ROOT / "Scripts" / "Agents"
if str(SCRIPTS_AGENTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_AGENTS))

import landing_manifest as lm  # noqa: E402


def _git(repo: Path, args: list[str], *, env: dict[str, str] | None = None) -> None:
    subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        env=env,
    )


class LandingManifestTests(unittest.TestCase):
    def test_tier_classification_and_markdown_rendering(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            oos_repo = root / "oos"
            subprocess.run(["git", "init", "-b", "master", str(oos_repo)], check=True, capture_output=True)
            _git(oos_repo, ["config", "user.email", "t@e.com"])
            _git(oos_repo, ["config", "user.name", "Test"])
            (oos_repo / "README.md").write_text("base\n", encoding="utf-8")
            _git(oos_repo, ["add", "README.md"])
            _git(oos_repo, ["commit", "-m", "init"])

            now_dt = datetime(2026, 11, 24, 19, 30, tzinfo=timezone.utc)

            # 1. Clean recent Tier A branch touching Overworld + Graphics
            _git(oos_repo, ["checkout", "-b", "agy/lyra-polish-20261124", "master"])
            (oos_repo / "Overworld").mkdir()
            (oos_repo / "Overworld" / "a.asm").write_text("; ow\n", encoding="utf-8")
            (oos_repo / "Data" / "graphics").mkdir(parents=True)
            (oos_repo / "Data" / "graphics" / "test.4bpp").write_bytes(b"\x00" * 32)
            _git(oos_repo, ["add", "."])
            _git(oos_repo, ["commit", "-m", "feat(ow): polish lyra coast"])

            # 2. Tier B branch matching a RETURN_FOR_FIX trial report
            _git(oos_repo, ["checkout", "-b", "agy/sky-synthesis-20261124", "master"])
            (oos_repo / "sky.asm").write_text("; sky\n", encoding="utf-8")
            _git(oos_repo, ["add", "sky.asm"])
            _git(oos_repo, ["commit", "-m", "fix(sky): bridge update"])

            # 3. Tier B branch touching Core/messages.org / provisional hold
            _git(oos_repo, ["checkout", "-b", "agy/d6-story-draft-20261124", "master"])
            (oos_repo / "Core").mkdir()
            (oos_repo / "Core" / "messages.org").write_text("* draft\n", encoding="utf-8")
            _git(oos_repo, ["add", "Core/messages.org"])
            _git(oos_repo, ["commit", "-m", "chore(d6): provisional draft (do not merge)"])

            # 4. Tier B dirty worktree branch
            _git(oos_repo, ["checkout", "-b", "agy/dirty-wip-20261124", "master"])
            (oos_repo / "wip.asm").write_text("; committed\n", encoding="utf-8")
            _git(oos_repo, ["add", "wip.asm"])
            _git(oos_repo, ["commit", "-m", "wip base"])
            dirty_wt = root / "wt-dirty"
            _git(oos_repo, ["checkout", "master"])
            _git(oos_repo, ["worktree", "add", str(dirty_wt), "agy/dirty-wip-20261124"])
            (dirty_wt / "unsaved.asm").write_text("; uncommitted wip\n", encoding="utf-8")

            # 5. Older committed branch -> Tier C PARK_SAFELY
            _git(oos_repo, ["checkout", "-b", "agy/old-work-20261101", "master"])
            (oos_repo / "old.txt").write_text("old\n", encoding="utf-8")
            _git(oos_repo, ["add", "old.txt"])
            old_env = dict(os.environ)
            old_date = (now_dt - timedelta(days=15)).strftime("%Y-%m-%dT12:00:00Z")
            old_env["GIT_AUTHOR_DATE"] = old_date
            old_env["GIT_COMMITTER_DATE"] = old_date
            _git(oos_repo, ["commit", "-m", "old experiment"], env=old_env)
            _git(oos_repo, ["checkout", "master"])

            trials_dir = root / "trials"
            (trials_dir / "sky_islands").mkdir(parents=True)
            (trials_dir / "sky_islands" / "TRIAL_REPORT.md").write_text(
                "# Sky Islands\n\n**Verdict: `RETURN_FOR_FIX`**\n",
                encoding="utf-8",
            )

            manifest = lm.build_manifest(
                oos_repo=oos_repo,
                yaze_repo=root / "no-yaze",
                trials_dir=trials_dir,
                recent_days=4,
                now=now_dt,
            )
            self.assertEqual(manifest["schema"], "oos.landing_manifest.v1")
            by_name = {b["branch"]: b for b in manifest["branches"]}

            self.assertEqual(by_name["agy/lyra-polish-20261124"]["tier"], "SAFE_TO_MERGE_NOW")
            self.assertIn("graphics_sheets", by_name["agy/lyra-polish-20261124"]["categories"])
            self.assertIn("overworld", by_name["agy/lyra-polish-20261124"]["categories"])

            self.assertEqual(by_name["agy/sky-synthesis-20261124"]["tier"], "NEEDS_1_SAFETY_FIX")
            self.assertTrue(any("sky_islands" in r for r in by_name["agy/sky-synthesis-20261124"]["reasons"]))

            self.assertEqual(by_name["agy/d6-story-draft-20261124"]["tier"], "NEEDS_1_SAFETY_FIX")
            self.assertTrue(any("messages.org" in r for r in by_name["agy/d6-story-draft-20261124"]["reasons"]))

            self.assertEqual(by_name["agy/dirty-wip-20261124"]["tier"], "NEEDS_1_SAFETY_FIX")
            self.assertTrue(by_name["agy/dirty-wip-20261124"]["worktree"]["dirty"])

            self.assertEqual(by_name["agy/old-work-20261101"]["tier"], "PARK_SAFELY")

            md = lm.render_markdown(manifest)
            self.assertIn("SAFE_TO_MERGE_NOW", md)
            self.assertIn("NEEDS_1_SAFETY_FIX", md)
            self.assertIn("Dirty Non-Master Worktrees", md)
            self.assertIn("Yaze Editability & Graphics Manageability Round-Trip Checklist", md)


if __name__ == "__main__":
    unittest.main()
