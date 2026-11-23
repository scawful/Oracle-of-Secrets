#!/usr/bin/env python3
"""Tests for Scripts/Proposals/stage_glacia_wave5_proposals.py and Wave 5 D5 contracts."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts/Proposals"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import stage_glacia_wave5_proposals as stager  # noqa: E402
import stage_glacia_ice_chutes as chutes_stager  # noqa: E402
import test_post_b1_progression_and_fixes as pb1  # noqa: E402

MANIFEST_GEN = ROOT / "Scripts/Generate/generate_hack_manifest.py"
ROUTE_AUDIT = ROOT / "Scripts/Rooms/dungeon_route_audit.py"


def _find_ro_base_rom() -> Path | None:
    env = os.environ.get("OOS_BASE_ROM")
    if env and Path(env).is_file():
        return Path(env)
    candidates = (
        Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/glacia-twinrova-swarm-20261123/base_c352ef94.sfc"),
        Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/wave5-dungeon-design-20261122/d5-glacia/inputs/current_yazeproj.sfc"),
    )
    for c in candidates:
        if c.is_file():
            return c
    return pb1.find_base_rom_readonly()


class GlaciaWave5ProposalsTests(unittest.TestCase):
    def test_refuses_protected_directories(self) -> None:
        for bad in (
            stager.LIVE_YAZEPROJ / "rom",
            stager.LIVE_YAZEPROJ / "staged",
            ROOT / "Roms/staged",
            ROOT / "DevBuilds/staged",
            Path("/tmp/foo.yazeproj/bar"),
        ):
            with self.assertRaises(ValueError):
                stager.refuse_unsafe_path(bad)

    def test_dry_run_stage_idempotent_and_route_audits(self) -> None:
        base_rom = _find_ro_base_rom()
        z3ed = shutil.which("z3ed")
        if not base_rom or not z3ed:
            raise unittest.SkipTest("read-only authoring ROM or z3ed missing")

        with tempfile.TemporaryDirectory(prefix="oos-glacia-w5-") as td:
            tdir = Path(td)
            ro_src = tdir / "ro_base.sfc"
            shutil.copyfile(base_rom, ro_src)
            ro_src.chmod(0o444)
            orig_sha = hashlib.sha256(ro_src.read_bytes()).hexdigest()

            mf = tdir / "hack_manifest.json"
            subprocess.run(
                [
                    sys.executable, str(MANIFEST_GEN),
                    "--root", str(ROOT),
                    "--dev-rom", str(ro_src),
                    "--rom", str(ro_src),
                    "--hook-source", "python-scan",
                    "--experimental-page-tile16",
                    "-o", str(mf),
                ],
                check=True, capture_output=True, text=True,
            )

            dry = subprocess.run(
                [
                    sys.executable, str(ROOT / "Scripts/Proposals/stage_glacia_wave5_proposals.py"),
                    "--rom", str(ro_src), "--manifest", str(mf), "--z3ed", z3ed, "--dry-run",
                ],
                check=True, capture_output=True, text=True,
            )
            dry_json = json.loads(dry.stdout)
            self.assertEqual(hashlib.sha256(ro_src.read_bytes()).hexdigest(), orig_sha)

            stage_dir = tdir / "staged"
            run = subprocess.run(
                [
                    sys.executable, str(ROOT / "Scripts/Proposals/stage_glacia_wave5_proposals.py"),
                    "--rom", str(ro_src), "--manifest", str(mf), "--z3ed", z3ed, "--stage-dir", str(stage_dir),
                ],
                check=True, capture_output=True, text=True,
            )
            run_json = json.loads(run.stdout)
            self.assertEqual(dry_json["staged_sha256"], run_json["staged_sha256"])
            staged = Path(run_json["target_rom"])
            self.assertTrue(staged.is_file())

            # Strictly idempotent re-run onto already-staged ROM.
            again = stager.stage_proposals(staged, mf, tdir / "rerun", z3ed=z3ed)
            self.assertEqual(again["staged_sha256"], run_json["staged_sha256"])
            self.assertTrue(all(a["status"] == "already_applied" for a in again["actions"]))

            # Compatible with stage_glacia_ice_chutes.py (runs cleanly in a separate directory).
            chutes_dir = tdir / "chutes"
            subprocess.run(
                [
                    sys.executable, str(ROOT / "Scripts/Proposals/stage_glacia_ice_chutes.py"),
                    "--rom", str(staged), "--manifest", str(mf), "--z3ed", z3ed, "--stage-dir", str(chutes_dir),
                ],
                check=True, capture_output=True, text=True,
            )
            self.assertTrue((chutes_dir / "glacia-ice-chutes.sfc").is_file())

            # Verify route_audit --intent --fail-on-findings on touched rooms.
            for room_hex, intent_name in (
                ("0xBE", "glacia_be_route_checks.json"),
                ("0xDB", "glacia_db_route_checks.json"),
                ("0xAD", "glacia_ad_route_checks.json"),
                ("0x9E", "glacia_9e_route_checks.json"),
            ):
                subprocess.run(
                    [
                        sys.executable, str(ROUTE_AUDIT),
                        "--rom", str(staged),
                        "--room", room_hex,
                        "--intent", str(ROOT / "Scripts/Rooms/data" / intent_name),
                        "--fail-on-findings",
                    ],
                    check=True, capture_output=True, text=True,
                )


if __name__ == "__main__":
    unittest.main()
