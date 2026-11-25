"""Unit tests for Scripts/Agents/repin_yaze.py."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "Scripts" / "Agents" / "repin_yaze.py"
LOCK_SCRIPT = REPO / "Scripts" / "Agents" / "project_rom_lock.py"
spec = importlib.util.spec_from_file_location("repin_yaze_test_mod", SCRIPT)
ry = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = ry
spec.loader.exec_module(ry)

SAMPLE_LAUNCHER = """#!/bin/zsh
set -euo pipefail
oracle_bundle=${ORACLE_BUNDLE:-/tmp/fake/Oracle-of-Secrets.yazeproj}
if [[ "${ORACLE_EDITOR:-pinned}" == pinned ]]; then
  oracle_app=$HOME/.yaze/qualified/old00000000000000000000000000000000000000/yaze.app/Contents/MacOS/yaze
  if [[ ! -x "$oracle_app" ]]; then
    exit 1
  fi
  oracle_actual=$(/usr/bin/shasum -a 256 "$oracle_app")
  oracle_actual=${oracle_actual%% *}
  if [[ "$oracle_actual" != 0000000000000000000000000000000000000000000000000000000000000000 ]]; then
    exit 1
  fi
else
  oracle_app=$HOME/.local/yaze/nightly/current/yaze.app/Contents/MacOS/yaze
fi
cd "$oracle_bundle"
exec "$oracle_app" --rom_file="$oracle_bundle" --editor=Dungeon --room=216 --startup_welcome=hide "$@"
"""


def _write_exec(path: Path, body: str) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)
    return hashlib.sha256(path.read_bytes()).hexdigest()


class RepinYazeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="repin-yaze-test-")
        self.root = Path(self.tmp.name)
        self.fake_home = self.root / "home"
        self.fake_home.mkdir()
        self.old_q = self.fake_home / ".yaze/qualified/old00000000000000000000000000000000000000"
        self.new_q = self.fake_home / ".yaze/qualified/new11111111111111111111111111111111111111"
        self.old_yaze_sha = _write_exec(self.old_q / "yaze.app/Contents/MacOS/yaze", "#!/bin/sh\necho old-yaze\n")
        self.old_z3ed_sha = _write_exec(self.old_q / "z3ed", "#!/bin/sh\necho old-z3ed\n")

        # A healthy yaze keeps running after a headless start; the gate stops it.
        self.new_yaze_sha = _write_exec(self.new_q / "yaze.app/Contents/MacOS/yaze", "#!/bin/sh\nexec sleep 30\n")
        self.new_z3ed_sha = _write_exec(
            self.new_q / "z3ed",
            "#!/usr/bin/env python3\n"
            "import json, sys\n"
            "if '--manifest=' in ' '.join(sys.argv) and 'bad_manifest' in ' '.join(sys.argv):\n"
            "    sys.stderr.write('unknown key global_overflow_region\\n')\n"
            "    sys.exit(2)\n"
            "print(json.dumps({'mode': 'headroom', 'total_sheets': 255, 'active_sheets': 241, 'failed_decompressions': 0}))\n",
        )

        self.launcher = self.root / "Open Oracle.command"
        self.launcher.write_text(
            SAMPLE_LAUNCHER.replace("0" * 64, self.old_yaze_sha),
            encoding="utf-8",
        )
        self.launcher.chmod(0o755)
        self.z3ed_link = self.root / "bin/z3ed"
        self.yaze_link = self.root / "oracle/yaze.app"
        self.z3ed_link.parent.mkdir(parents=True)
        self.yaze_link.parent.mkdir(parents=True)
        os.symlink(str(self.old_q / "z3ed"), self.z3ed_link)
        os.symlink(str(self.old_q / "yaze.app"), self.yaze_link)
        self.rollback_dir = self.root / "rollbacks"
        self.lock_file = self.root / ".rom-editor.lock"
        self.fake_bundle = self.root / "Fake-Oracle.yazeproj"
        self.fake_bundle.mkdir()
        self.test_rom = self.root / "test.sfc"
        self.test_rom.write_bytes(b"\x00" * 16)
        self.good_manifest = self.root / "good_manifest.json"
        self.good_manifest.write_text("{}\n", encoding="utf-8")
        self.bad_manifest = self.root / "bad_manifest.json"
        self.bad_manifest.write_text("{}\n", encoding="utf-8")

        self.saved_env = {
            k: os.environ.get(k) for k in ("OOS_ROM_LOCK", "OOS_PROJECT_BUNDLE")
        }
        os.environ["OOS_ROM_LOCK"] = str(self.lock_file)
        os.environ["OOS_PROJECT_BUNDLE"] = str(self.fake_bundle)

    def tearDown(self):
        for k, v in self.saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def test_missing_sha256_refuses_without_stamp(self):
        with self.assertRaisesRegex(ry.RepinError, "missing checksum"):
            ry.repin(
                qualified_dir=self.new_q,
                launcher=self.launcher,
                z3ed_link=self.z3ed_link,
                yaze_link=self.yaze_link,
                rollback_dir=self.rollback_dir,
                lock_script=LOCK_SCRIPT,
                skip_manifest_check=True,
                home_dir=self.fake_home,
            )

    def test_stamp_dry_run_and_apply_atomically_updates_all_targets(self):
        # Dry run with --stamp does not mutate live targets.
        before_launcher_bytes = self.launcher.read_bytes()
        dry = ry.repin(
            qualified_dir=self.new_q,
            launcher=self.launcher,
            z3ed_link=self.z3ed_link,
            yaze_link=self.yaze_link,
            rollback_dir=self.rollback_dir,
            lock_script=LOCK_SCRIPT,
            stamp=True,
            source_tip="new11111111111111111111111111111111111111",
            test_rom=self.test_rom,
            test_manifest=self.good_manifest,
            dry_run=True,
            startup_seconds=0.5,
            home_dir=self.fake_home,
        )
        self.assertTrue(dry["dry_run"])
        self.assertEqual(dry["graphics_doctor"]["status"], "passed")
        self.assertEqual(dry["startup_check"]["status"], "passed")
        self.assertEqual(self.launcher.read_bytes(), before_launcher_bytes)
        self.assertEqual(os.readlink(self.yaze_link), str(self.old_q / "yaze.app"))
        self.assertFalse((self.new_q / "yaze.sha256").exists())

        # Real apply with --stamp + graphics-doctor.
        applied = ry.repin(
            qualified_dir=self.new_q,
            launcher=self.launcher,
            z3ed_link=self.z3ed_link,
            yaze_link=self.yaze_link,
            rollback_dir=self.rollback_dir,
            lock_script=LOCK_SCRIPT,
            stamp=True,
            source_tip="new11111111111111111111111111111111111111",
            test_rom=self.test_rom,
            test_manifest=self.good_manifest,
            dry_run=False,
            startup_seconds=0.5,
            home_dir=self.fake_home,
        )
        self.assertFalse(applied["dry_run"])
        self.assertEqual(applied["after"]["yaze_link"]["binary_sha256"], self.new_yaze_sha)
        self.assertEqual(applied["after"]["z3ed_link"]["binary_sha256"], self.new_z3ed_sha)
        self.assertEqual(os.readlink(self.yaze_link), str(self.new_q.resolve() / "yaze.app"))
        self.assertEqual(os.readlink(self.z3ed_link), str(self.new_q.resolve() / "z3ed"))

        # Launcher must keep +x, preserve/add --editor_control=true, update path and sha256.
        updated_text = self.launcher.read_text(encoding="utf-8")
        self.assertIn("--editor_control=true", updated_text)
        self.assertIn(self.new_yaze_sha, updated_text)
        self.assertIn("new11111111111111111111111111111111111111", updated_text)
        self.assertEqual(stat.S_IMODE(self.launcher.stat().st_mode), 0o755)
        self.assertEqual((self.new_q / "SOURCE_TIP.txt").read_text(encoding="utf-8").strip(),
                         "new11111111111111111111111111111111111111")

        # Rollback copy preserved verbatim.
        rb_dir = Path(applied["rollback_dir"])
        self.assertEqual((rb_dir / "Open Oracle.command.before").read_bytes(), before_launcher_bytes)
        self.assertTrue((rb_dir / "rollback.json").is_file())

    def test_broken_graphics_doctor_refuses_repin(self):
        with self.assertRaisesRegex(ry.RepinError, "graphics-doctor failed"):
            ry.repin(
                qualified_dir=self.new_q,
                launcher=self.launcher,
                z3ed_link=self.z3ed_link,
                yaze_link=self.yaze_link,
                rollback_dir=self.rollback_dir,
                lock_script=LOCK_SCRIPT,
                stamp=True,
                test_rom=self.test_rom,
                test_manifest=self.bad_manifest,
                home_dir=self.fake_home,
            )
        self.assertEqual(os.readlink(self.yaze_link), str(self.old_q / "yaze.app"))
        self.assertEqual(os.readlink(self.z3ed_link), str(self.old_q / "z3ed"))

    def test_yaze_that_dies_at_startup_refuses_repin(self):
        # 2026-11-24: 653d076f7 aborted in ThemeManager::Get() on first open.
        _write_exec(self.new_q / "yaze.app/Contents/MacOS/yaze", "#!/bin/sh\necho theme init\nkill -ABRT $$\n")
        before_launcher_bytes = self.launcher.read_bytes()
        with self.assertRaisesRegex(ry.RepinError, r"(?s)did not survive headless startup \(signal SIGABRT.*theme init"):
            ry.repin(
                qualified_dir=self.new_q,
                launcher=self.launcher,
                z3ed_link=self.z3ed_link,
                yaze_link=self.yaze_link,
                rollback_dir=self.rollback_dir,
                lock_script=LOCK_SCRIPT,
                stamp=True,
                skip_manifest_check=True,
                startup_seconds=5,
                home_dir=self.fake_home,
            )
        self.assertEqual(self.launcher.read_bytes(), before_launcher_bytes)
        self.assertEqual(os.readlink(self.yaze_link), str(self.old_q / "yaze.app"))
        self.assertEqual(os.readlink(self.z3ed_link), str(self.old_q / "z3ed"))

    def test_held_project_rom_lock_refuses_repin(self):
        # Record a live lock held by our own PID so project_rom_lock.py check returns 2.
        start = subprocess.run(
            ["/bin/ps", "-o", "lstart=", "-p", str(os.getpid())],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        self.lock_file.write_text(
            json.dumps({"owner": "scawful", "pid": os.getpid(), "start": start}),
            encoding="utf-8",
        )
        with self.assertRaisesRegex(ry.RepinError, "project ROM lock check failed"):
            ry.repin(
                qualified_dir=self.new_q,
                launcher=self.launcher,
                z3ed_link=self.z3ed_link,
                yaze_link=self.yaze_link,
                rollback_dir=self.rollback_dir,
                lock_script=LOCK_SCRIPT,
                stamp=True,
                skip_manifest_check=True,
                home_dir=self.fake_home,
            )
        self.assertEqual(os.readlink(self.yaze_link), str(self.old_q / "yaze.app"))

    def test_sha256_mismatch_refuses(self):
        (self.new_q / "yaze.sha256").write_text("f" * 64 + "  yaze.app/Contents/MacOS/yaze\n")
        (self.new_q / "z3ed.sha256").write_text(self.new_z3ed_sha + "  z3ed\n")
        (self.new_q / "SOURCE_TIP.txt").write_text("tip\n")
        with self.assertRaisesRegex(ry.RepinError, "yaze.sha256 mismatch"):
            ry.repin(
                qualified_dir=self.new_q,
                launcher=self.launcher,
                z3ed_link=self.z3ed_link,
                yaze_link=self.yaze_link,
                rollback_dir=self.rollback_dir,
                lock_script=LOCK_SCRIPT,
                skip_manifest_check=True,
                home_dir=self.fake_home,
            )

    def test_cli_json_dry_run(self):
        proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--qualified-dir", str(self.new_q),
                "--stamp",
                "--dry-run",
                "--skip-manifest-check",
                "--startup-seconds", "0.5",
                "--launcher", str(self.launcher),
                "--z3ed-link", str(self.z3ed_link),
                "--yaze-link", str(self.yaze_link),
                "--rollback-dir", str(self.rollback_dir),
                "--lock-script", str(LOCK_SCRIPT),
                "--json",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data["dry_run"])
        self.assertEqual(data["after"]["yaze_link"]["binary_sha256"], self.new_yaze_sha)


if __name__ == "__main__":
    unittest.main()
