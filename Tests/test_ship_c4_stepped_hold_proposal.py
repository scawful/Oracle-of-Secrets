#!/usr/bin/env python3
"""Contract tests for Scripts/Proposals/stage_ship_c4_stepped_hold.py."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_post_b1_progression_and_fixes as pb1  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
STAGER = ROOT / "Scripts" / "Proposals" / "stage_ship_c4_stepped_hold.py"
RECIPE = ROOT / "Data" / "dungeons" / "ship_c4_stepped_hold.json"
MANIFEST_GEN = ROOT / "Scripts" / "Generate" / "generate_hack_manifest.py"

sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))
import stage_ship_c4_stepped_hold as c4_mod  # noqa: E402


class ShipC4SteppedHoldProposalTests(unittest.TestCase):
    """Contract and two-sided rail access tests for Ship $C4 stepped hold."""

    @classmethod
    def setUpClass(cls):
        cls.base_rom = pb1.find_base_rom_readonly()
        cls.z3ed = pb1.find_z3ed()
        if not cls.base_rom or not cls.z3ed:
            raise unittest.SkipTest("RO oos168.sfc or z3ed missing")
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-c4-manifest-")
        tdir = Path(cls._tmp.name)
        cls.manifest_path = tdir / "hack_manifest.json"
        subprocess.run(
            [
                sys.executable,
                str(MANIFEST_GEN),
                "--root",
                str(ROOT),
                "--dev-rom",
                str(cls.base_rom),
                "--rom",
                str(cls.base_rom),
                "--hook-source",
                "python-scan",
                "--experimental-page-tile16",
                "-o",
                str(cls.manifest_path),
            ],
            check=True,
            capture_output=True,
            text=True,
        )

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "_tmp") and cls._tmp is not None:
            cls._tmp.cleanup()

    def test_protected_dir_refusers(self):
        with tempfile.TemporaryDirectory(prefix="oos-c4-bad-") as td:
            tpath = Path(td)
            ro_copy = tpath / "ro.sfc"
            shutil.copyfile(self.base_rom, ro_copy)
            ro_copy.chmod(0o444)
            for bad in (tpath / "Roms", tpath / "DevBuilds", tpath / "Bundle.yazeproj"):
                r = subprocess.run(
                    [
                        sys.executable,
                        str(STAGER),
                        "--rom",
                        str(ro_copy),
                        "--manifest",
                        str(self.manifest_path),
                        "--z3ed",
                        self.z3ed,
                        "--stage-dir",
                        str(bad),
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(r.returncode, 0, f"expected refusal for {bad}")

    def test_dry_run_stage_dir_idempotency_and_art_graft(self):
        self.assertTrue(RECIPE.is_file())
        with tempfile.TemporaryDirectory(prefix="oos-c4-stage-") as td:
            tpath = Path(td)
            ro_copy = tpath / "authoring_ro.sfc"
            shutil.copyfile(self.base_rom, ro_copy)
            ro_copy.chmod(0o444)
            ro_sha = hashlib.sha256(ro_copy.read_bytes()).hexdigest()

            r_dry = subprocess.run(
                [
                    sys.executable,
                    str(STAGER),
                    "--rom",
                    str(ro_copy),
                    "--manifest",
                    str(self.manifest_path),
                    "--z3ed",
                    self.z3ed,
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(hashlib.sha256(ro_copy.read_bytes()).hexdigest(), ro_sha)
            doc_dry = json.loads(r_dry.stdout)
            self.assertEqual(doc_dry["room"], "0xC4")
            self.assertEqual(doc_dry["object_records"], 113)
            self.assertEqual(doc_dry["bubble_pos"], [20, 10])
            self.assertTrue(doc_dry["pot5_paired"])
            self.assertEqual(doc_dry["rail_endpoints"], [[28, 54], [43, 54]])
            self.assertEqual(doc_dry["rail_collision_tiles"], 16)
            self.assertEqual(doc_dry["rail_interior_tile"], "0xB0")
            self.assertTrue(doc_dry["access_check"]["two_sided_checks_passed"])
            self.assertEqual(doc_dry["art_graft"]["bg_rail_tiles"], ["0x12", "0x13"])
            self.assertEqual(doc_dry["art_graft"]["preserved_wizzrobe_tiles"], 26)
            if c4_mod.DEFAULT_RETAIL_ROM.is_file():
                self.assertTrue(doc_dry["art_graft"]["obj_platform_grafted"])
                self.assertEqual(
                    doc_dry["art_graft"]["obj_changed_tiles"],
                    ["0x2C", "0x2D", "0x3C", "0x3D"],
                )

            stage_out = tpath / "private_c4"
            r_stage = subprocess.run(
                [
                    sys.executable,
                    str(STAGER),
                    "--rom",
                    str(ro_copy),
                    "--manifest",
                    str(self.manifest_path),
                    "--z3ed",
                    self.z3ed,
                    "--stage-dir",
                    str(stage_out),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            doc_stage = json.loads(r_stage.stdout)
            staged_rom = stage_out / "ship-c4-stepped-hold.sfc"
            self.assertTrue(staged_rom.is_file())
            self.assertTrue((stage_out / "ship_cargo_rail.slot5.lz2").is_file())
            self.assertTrue((stage_out / "ship-c4-stepped-hold.summary.json").is_file())
            self.assertFalse(list(stage_out.glob("*_backup_*")))
            self.assertEqual(doc_stage["sha256"], doc_dry["sha256"])

            # Verify cold readback of staged ROM custom collision & room objects
            coll = c4_mod.run_z3ed(
                self.z3ed,
                "dungeon-list-custom-collision",
                staged_rom,
                "--room=0xC4",
                "--nonzero",
            )["Dungeon Custom Collision"]
            self.assertEqual(coll["nonzero_tiles"], 16)
            tiles_map = {(t["x"], t["y"]): int(t["tile"], 16) for t in coll["tiles"]}
            self.assertEqual(tiles_map[(28, 54)], 0xB6)
            self.assertEqual(tiles_map[(43, 54)], 0xB6)
            for x in range(29, 43):
                self.assertEqual(tiles_map[(x, 54)], 0xB0)

            # Re-run --dry-run idempotently against staged ROM
            r_idem = subprocess.run(
                [
                    sys.executable,
                    str(STAGER),
                    "--rom",
                    str(staged_rom),
                    "--manifest",
                    str(self.manifest_path),
                    "--z3ed",
                    self.z3ed,
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            doc_idem = json.loads(r_idem.stdout)
            self.assertEqual(doc_idem["sha256"], doc_stage["sha256"])


if __name__ == "__main__":
    unittest.main()
