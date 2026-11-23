#!/usr/bin/env python3
"""Tests for Scripts/Proposals/stage_glacia_audit_fixes_20261123.py."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts/Proposals"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import stage_glacia_audit_fixes_20261123 as audit_stager  # noqa: E402
import stage_glacia_wave5_proposals as w5  # noqa: E402
import test_glacia_wave5_proposals as tw5  # noqa: E402

MANIFEST_GEN = ROOT / "Scripts/Generate/generate_hack_manifest.py"
SCORER = ROOT / "Scripts/Rooms/dungeon_design_scorer.py"
ROUTE_AUDIT = ROOT / "Scripts/Rooms/dungeon_route_audit.py"


class GlaciaAuditFixesTests(unittest.TestCase):
    def test_refuses_protected_directories(self) -> None:
        for bad in (
            w5.LIVE_YAZEPROJ / "rom",
            ROOT / "Roms/staged",
            ROOT / "DevBuilds/staged",
        ):
            with self.assertRaises(ValueError):
                w5.refuse_unsafe_path(bad)

    def test_dry_run_compose_idempotent_and_scorer_zero_l1_errors(self) -> None:
        base_rom = tw5._find_ro_base_rom()
        z3ed = shutil.which("z3ed")
        if not base_rom or not z3ed:
            raise unittest.SkipTest("read-only authoring ROM or z3ed missing")

        with tempfile.TemporaryDirectory(prefix="oos-glacia-audit-") as td:
            tdir = Path(td)
            ro_src = tdir / "ro_base.sfc"
            shutil.copyfile(base_rom, ro_src)
            ro_src.chmod(0o444)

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

            w5_out = w5.stage_proposals(ro_src, mf, tdir / "w5", z3ed=z3ed)
            w5_rom = w5_out["staged_rom"]

            dry = subprocess.run(
                [
                    sys.executable, str(ROOT / "Scripts/Proposals/stage_glacia_audit_fixes_20261123.py"),
                    "--rom", str(w5_rom), "--manifest", str(mf), "--z3ed", z3ed, "--dry-run",
                ],
                check=True, capture_output=True, text=True,
            )
            dry_json = json.loads(dry.stdout)

            stage_dir = tdir / "audit"
            run = subprocess.run(
                [
                    sys.executable, str(ROOT / "Scripts/Proposals/stage_glacia_audit_fixes_20261123.py"),
                    "--rom", str(w5_rom), "--manifest", str(mf), "--z3ed", z3ed, "--stage-dir", str(stage_dir),
                ],
                check=True, capture_output=True, text=True,
            )
            run_json = json.loads(run.stdout)
            self.assertEqual(dry_json["staged_sha256"], run_json["staged_sha256"])
            staged = Path(run_json["target_rom"])

            # Strictly idempotent on second run.
            again = audit_stager.stage_audit_fixes(staged, mf, tdir / "rerun", z3ed=z3ed)
            self.assertEqual(again["staged_sha256"], run_json["staged_sha256"])
            self.assertTrue(all(a["status"] == "already_applied" for a in again["actions"]))

            # Verify D5 scorer L1 errors drop from 1 (0x0CB) -> 0 and key economy drops 8 -> 4 (2 chests + 2 pots).
            score_json = tdir / "d5_score.json"
            subprocess.run(
                [
                    sys.executable, str(SCORER),
                    "--rom", str(staged),
                    "--dungeon", "D5",
                    "--dungeons-json", str(ROOT / "Docs/Dev/Planning/dungeons.json"),
                    "--out-json", str(score_json),
                ],
                check=True, capture_output=True, text=True,
            )
            score = json.loads(score_json.read_text(encoding="utf-8"))
            d5_doc = score["dungeons"][0]
            l1 = d5_doc["layer1_invariants"]
            self.assertEqual(l1["error_count"], 0, l1["findings"])
            ke = d5_doc["summary"]["key_economy"]
            self.assertEqual(ke["total_small_key_sources"], 4, ke)
            self.assertEqual(ke["small_key_chests"], 2, ke)
            self.assertEqual(ke["pot_small_keys"], 2, ke)

            # Verify route_audit on 0x0CB stays clean (4 torches framing N(46,4) door 0x18).
            ra_json = tdir / "route_cb.json"
            subprocess.run(
                [
                    sys.executable, str(ROUTE_AUDIT),
                    "--rom", str(staged), "--room", "0xCB",
                    "--auto-baseline", "--check-construction", "--json", str(ra_json),
                ],
                check=True, capture_output=True, text=True,
            )
            ra_doc = json.loads(ra_json.read_text(encoding="utf-8"))
            bsum = ra_doc["baseline"]["summary"]
            self.assertEqual(bsum["door_blocked"], 0, bsum)
            self.assertEqual(bsum["interaction_isolated"], 0, bsum)


if __name__ == "__main__":
    unittest.main()
