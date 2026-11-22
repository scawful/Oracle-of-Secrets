#!/usr/bin/env python3
"""Unit and z3ed dry-run/write/readback/idempotency tests for Abyss dungeon polish."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))
sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))

import stage_abyss_dungeons_polish_20261122 as stager  # noqa: E402
import test_post_b1_progression_and_fixes as pb1  # noqa: E402

STAGER_PATH = ROOT / "Scripts" / "Proposals" / "stage_abyss_dungeons_polish_20261122.py"
SCRATCH_DIR = Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/abyss-interiors-20261122/dungeons")


def find_readonly_base_rom() -> Path | None:
    """Locate an unpatched base ROM read-only without touching live/Roms."""
    candidates = [
        Path(os.environ["OOS_BASE_ROM"]) if os.environ.get("OOS_BASE_ROM") else None,
        SCRATCH_DIR / "base_969a5af7.sfc",
        pb1.find_base_rom_readonly(),
    ]
    for cand in candidates:
        if cand is not None and cand.is_file():
            return cand
    return None


def find_compatible_manifest() -> Path | None:
    """Locate a manifest JSON accepted by pinned z3ed without touching repo Roms/."""
    candidates = [
        Path(os.environ["OOS_TEST_MANIFEST"]) if os.environ.get("OOS_TEST_MANIFEST") else None,
        SCRATCH_DIR / "hack_manifest.json",
        Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/b2-trunk-converge/project/Roms/hack_manifest.json"),
    ]
    for cand in candidates:
        if cand is not None and cand.is_file():
            return cand
    return None


class AbyssDungeonsPolishUnitTests(unittest.TestCase):
    """Fast static, isolation, and Wave 5 regression invariant checks."""

    def test_exact_25_room_scope_and_no_jabu_or_sprites(self):
        expected_fos = {
            0x00C, 0x01C, 0x04C, 0x05C, 0x06B, 0x06C, 0x06D, 0x04D, 0x05D,
            0x07B, 0x07C, 0x07D, 0x08B, 0x08C, 0x08D, 0x09B, 0x09C, 0x09D,
            0x02D, 0x03D, 0x00D, 0x01D,
        }
        expected_finale = {0x002, 0x000, 0x010}
        self.assertEqual(len(stager.TARGET_ROOMS), 25)
        self.assertEqual(set(stager.TARGET_ROOMS), expected_fos | expected_finale)
        self.assertEqual(set(stager.ROOM_SPECS.keys()), set(stager.TARGET_ROOMS))
        for jabu in range(0x130, 0x135):
            self.assertNotIn(jabu, stager.ROOM_SPECS)
        for rid, spec in stager.ROOM_SPECS.items():
            self.assertNotIn("sprites", spec, f"0x{rid:03X} must not touch sprites")
            self.assertNotIn("spriteset", spec["property_overrides"])
            self.assertNotIn("spriteset", spec["header_overrides"])

    def test_protected_paths_refused(self):
        with tempfile.TemporaryDirectory(prefix="oos-abyss-guard-") as td:
            tpath = Path(td)
            src = tpath / "base.sfc"
            src.write_bytes(b"\x00" * 16)
            for bad in (
                tpath / "Roms" / "oos168.sfc",
                tpath / "DevBuilds" / "out.sfc",
                tpath / "Bundle.yazeproj" / "rom",
                src,
            ):
                with self.assertRaises(ValueError):
                    stager.ensure_safe_path(bad, source_rom=src)

    def test_wave5_bugfix_specs_present(self):
        # 0x08C: stair0 fixed to 0x01C, uses walkable 0x00C4 (never pit-mask 0x00C3!), removes 0x034 trims
        s8c = stager.ROOM_SPECS[0x08C]
        self.assertEqual(s8c["header_overrides"], {"stair0": 0x01C})
        self.assertEqual({t[1] for t in s8c["remove"]}, {0x0034})
        app_8c_ids = [o["id"] for o in s8c["append"]]
        self.assertNotIn(0x00C3, app_8c_ids)
        self.assertEqual(app_8c_ids.count(0x00C4), 2)

        # 0x02D: floor2=0x0E void, bg2_mode=0, 0x138 before 0x139, 0x00C4 piers (not 0x00C5), N(30,4) removed
        s2d = stager.ROOM_SPECS[0x02D]
        self.assertEqual(s2d["property_overrides"], {"floor2": 0x0E})
        self.assertEqual(s2d["header_overrides"], {"bg2_mode": 0})
        self.assertEqual(s2d["remove_doors"], [{"x": 30, "y": 4, "expect_type": "0x00"}])
        self.assertEqual(s2d["replace"][60][1]["id"], 0x0138)
        self.assertEqual(s2d["replace"][61][1]["id"], 0x0139)
        app_2d_ids = [o["id"] for o in s2d["append"]]
        self.assertNotIn(0x00C5, app_2d_ids)
        self.assertIn(0x00C4, app_2d_ids)

        # 0x01D: S(30,58) blink door removed
        self.assertEqual(
            stager.ROOM_SPECS[0x01D]["remove_doors"],
            [{"x": 30, "y": 58, "expect_type": "0x00"}],
        )

        # 0x09D: all 11 invisible floors [59..69] replaced in-place with visible 0x00C4
        s9d = stager.ROOM_SPECS[0x09D]
        for idx in range(59, 70):
            old_o, new_o = s9d["replace"][idx]
            self.assertIn(old_o["id"], (0x0094, 0x00BA))
            self.assertEqual(new_o["id"], 0x00C4)

        # 0x00D: Dark Link boss chamber kept bare
        s0d = stager.ROOM_SPECS[0x00D]
        self.assertEqual(s0d["remove"], [])
        self.assertEqual(s0d["replace"], {})
        self.assertEqual(s0d["append"], [])
        self.assertEqual(s0d["remove_doors"], [])

    def test_layer_sorted_expected_after_and_guards(self):
        before = [
            stager.obj(0x003A, 10, 4, 1, 0),
            stager.obj(0x0129, 20, 8, 0, 0),
            stager.obj(0x00DB, 4, 18, 7, 1),
        ]
        spec = {
            "remove": [(0, 0x003A, 10, 4, 1)],
            "replace": {1: (stager.obj(0x0129, 20, 8, 0, 0), stager.obj(0x0120, 20, 8, 0, 0))},
            "append": [stager.obj(0x00C4, 12, 10, 0, 0)],
        }
        edits = stager.build_object_edits(before, spec)
        self.assertEqual([e["op"] for e in edits], ["replace", "remove", "append"])
        after = stager.compute_expected_after(before, spec)
        # List 0 objects come before List 1 object
        self.assertEqual(
            after,
            [
                stager.obj(0x0120, 20, 8, 0, 0),
                stager.obj(0x00C4, 12, 10, 0, 0),
                stager.obj(0x00DB, 4, 18, 7, 1),
            ],
        )


class AbyssDungeonsPolishRomIntegrationTests(unittest.TestCase):
    """End-to-end z3ed dry-run, stage, idempotency, and cold readback checks."""

    @classmethod
    def setUpClass(cls):
        cls.base_rom = find_readonly_base_rom()
        cls.manifest = find_compatible_manifest()
        cls.z3ed = pb1.find_z3ed()
        if not cls.base_rom or not cls.manifest or not cls.z3ed:
            raise unittest.SkipTest("Read-only base ROM, compatible manifest, or z3ed unavailable")

    def test_cli_refuses_protected_output(self):
        with tempfile.TemporaryDirectory(prefix="oos-abyss-cli-bad-") as td:
            tpath = Path(td)
            ro_copy = tpath / "ro_base.sfc"
            shutil.copyfile(self.base_rom, ro_copy)
            ro_copy.chmod(0o444)
            bad = tpath / "Roms" / "oos168.sfc"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(STAGER_PATH),
                    "--rom",
                    str(ro_copy),
                    "--manifest",
                    str(self.manifest),
                    "--z3ed",
                    self.z3ed,
                    "--stage-rom",
                    str(bad),
                ],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0)

    def test_dry_run_stage_idempotent_and_cold_readback(self):
        with tempfile.TemporaryDirectory(prefix="oos-abyss-e2e-") as td:
            tpath = Path(td)
            ro_copy = tpath / "ro_base.sfc"
            shutil.copyfile(self.base_rom, ro_copy)
            ro_copy.chmod(0o444)
            base_sha = hashlib.sha256(ro_copy.read_bytes()).hexdigest()

            # 1. Dry-run leaves read-only base unchanged
            r_dry = subprocess.run(
                [
                    sys.executable,
                    str(STAGER_PATH),
                    "--rom",
                    str(ro_copy),
                    "--manifest",
                    str(self.manifest),
                    "--z3ed",
                    self.z3ed,
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            dry_doc = json.loads(r_dry.stdout)
            self.assertEqual(dry_doc["mode"], "dry-run")
            self.assertEqual(dry_doc["rooms_checked"], 25)
            self.assertEqual(dry_doc["verified_unchanged_sha256"], base_sha)
            self.assertEqual(hashlib.sha256(ro_copy.read_bytes()).hexdigest(), base_sha)

            # 2. Stage to scratch output ROM
            staged = tpath / "staged.sfc"
            r_stage = subprocess.run(
                [
                    sys.executable,
                    str(STAGER_PATH),
                    "--rom",
                    str(ro_copy),
                    "--manifest",
                    str(self.manifest),
                    "--z3ed",
                    self.z3ed,
                    "--stage-rom",
                    str(staged),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            stage_doc = json.loads(r_stage.stdout)
            self.assertEqual(stage_doc["mode"], "staged")
            self.assertEqual(stage_doc["rooms_staged"], 23)
            self.assertEqual(stage_doc["rooms_already_clean"], 2)
            staged_sha = hashlib.sha256(staged.read_bytes()).hexdigest()
            self.assertEqual(stage_doc["target_sha256"], staged_sha)
            self.assertNotEqual(staged_sha, base_sha)

            # 3. Re-stage onto a new output -> strict idempotency
            staged_again = tpath / "staged_again.sfc"
            r_idem = subprocess.run(
                [
                    sys.executable,
                    str(STAGER_PATH),
                    "--rom",
                    str(staged),
                    "--manifest",
                    str(self.manifest),
                    "--z3ed",
                    self.z3ed,
                    "--stage-rom",
                    str(staged_again),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            idem_doc = json.loads(r_idem.stdout)
            self.assertEqual(idem_doc["rooms_staged"], 0)
            self.assertEqual(idem_doc["rooms_already_clean"], 25)
            self.assertEqual(idem_doc["target_sha256"], staged_sha)

            # 4. Cold readback invariants via z3ed
            d2d = stager.describe_room(self.z3ed, staged, "0x02D")
            self.assertEqual(d2d["properties"]["floor2"], 14)
            d2d_rel = stager.run_z3ed(
                self.z3ed,
                "dungeon-describe-room",
                staged,
                "--room=0x02D",
                "--include-relationships",
            )
            self.assertEqual(d2d_rel["properties"]["bg2_mode"], 0)
            staged_bytes = staged.read_bytes()
            hpc_2d = stager.get_room_header_pc(staged_bytes, 0x02D)
            self.assertEqual((staged_bytes[hpc_2d] >> 5) & 0x07, 0)
            self.assertEqual(d2d["doors"], [])
            st_2d = d2d["staircase_resolution"]["objects"]
            self.assertEqual([(s["x"], s["y"], s["status"], s["destination_room"]) for s in st_2d], [
                (46, 4, "resolved", "0x03D"),
                (14, 4, "resolved", "0x01D"),
            ])

            d1d = stager.describe_room(self.z3ed, staged, "0x01D")
            self.assertEqual([(d["direction"], d["tile_x"], d["tile_y"], d["type_id"]) for d in d1d["doors"]], [
                ("North", 14, 4, "0x1E"),
            ])

            d8c = stager.describe_room(self.z3ed, staged, "0x08C")
            self.assertEqual(d8c["staircase_resolution"]["objects"][0]["destination_room"], "0x01C")
            tt8c = stager.run_z3ed(
                self.z3ed,
                "dungeon-tile-types",
                staged,
                "--room=0x08C",
                "--tiles=47:18,48:19,46:38,49:39",
            )
            rows8c = [r.split() for r in tt8c["layers"][0]["rows"]]
            for tx, ty in ((47, 18), (48, 19), (46, 38), (49, 39)):
                self.assertEqual(rows8c[ty][tx], "00", f"0x08C ({tx},{ty}) not walkable floor")

            d9d = stager.describe_room(self.z3ed, staged, "0x09D")
            self.assertFalse(any(int(o["object_id"], 16) in (0x094, 0x0BA) for o in d9d["objects"]))

            for rid in stager.TARGET_ROOMS:
                desc = stager.describe_room(self.z3ed, staged, f"0x{rid:03X}")
                for pi in desc.get("pot_items", {}).get("items", []):
                    self.assertEqual(pi.get("pair_status"), "paired")
                stager.run_z3ed(self.z3ed, "dungeon-object-validate", staged, f"--room=0x{rid:03X}")


if __name__ == "__main__":
    unittest.main()
