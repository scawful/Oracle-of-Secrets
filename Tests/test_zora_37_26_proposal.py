#!/usr/bin/env python3
"""Contract tests for Scripts/Proposals/stage_zora_37_26.py ($37 Open Dive + $26 High Landing)."""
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
STAGER = ROOT / "Scripts" / "Proposals" / "stage_zora_37_26.py"

sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))
sys.path.insert(0, str(ROOT / "Scripts" / "Rooms"))
import stage_zora_37_26 as zora_mod  # noqa: E402
import sky_d8_room_writer as room_writer  # noqa: E402


class Zora37And26ProposalTests(unittest.TestCase):
    """Contract and shadow-compile proof tests for Zora $37 + $26 stager."""

    def test_26_high_stone_passage_stream_transform(self):
        raw = (ROOT / "Data/Rooms/d4_water/26-high.bin").read_bytes()
        transformed = zora_mod.build_26_high_stone_passage(raw)
        self.assertEqual(len(raw), 443)
        self.assertEqual(len(transformed), 449)

        src = room_writer.parse_object_stream(raw, 0, len(raw))
        dst = room_writer.parse_object_stream(transformed, 0, len(transformed))
        self.assertEqual(src.header, dst.header)
        self.assertEqual(src.doors, dst.doors)
        self.assertIn(zora_mod.tile(0xC5, 43, 43), dst.lists[0])
        self.assertIn(zora_mod.tile(3, 47, 47, 3), dst.lists[0])
        self.assertNotIn(zora_mod.tile(3, 41, 47, 6), dst.lists[0])
        self.assertIn(zora_mod.tile(0xD9, 43, 41, 1), dst.lists[1])
        self.assertIn(zora_mod.tile(0xC9, 43, 41, 1), dst.lists[1])
        self.assertNotIn(zora_mod.stair(0x133, 43, 47), dst.lists[2])
        self.assertNotIn(zora_mod.stair(0x133, 40, 41), dst.lists[2])
        self.assertIn(zora_mod.stair(0x133, 43, 41), dst.lists[2])

    def test_protected_dir_refusers_dry_run_and_stage_dir(self):
        base_rom = pb1.find_base_rom_readonly()
        asar = pb1.find_asar()
        z3ed = pb1.find_z3ed()
        if not base_rom or not asar or not z3ed:
            raise unittest.SkipTest("RO oos168.sfc, asar, or z3ed missing")

        with tempfile.TemporaryDirectory(prefix="oos-zora-37-26-") as td:
            tpath = Path(td)
            ro_copy = tpath / "oos168_ro.sfc"
            shutil.copyfile(base_rom, ro_copy)
            ro_copy.chmod(0o444)
            ro_sha = hashlib.sha256(ro_copy.read_bytes()).hexdigest()

            for bad in (tpath / "Roms", tpath / "DevBuilds", tpath / "Oracle.yazeproj"):
                r_bad = subprocess.run(
                    [
                        sys.executable,
                        str(STAGER),
                        "--rom",
                        str(ro_copy),
                        "--z3ed",
                        z3ed,
                        "--asar",
                        asar,
                        "--stage-dir",
                        str(bad),
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertNotEqual(r_bad.returncode, 0, bad)

            r_dry = subprocess.run(
                [
                    sys.executable,
                    str(STAGER),
                    "--rom",
                    str(ro_copy),
                    "--z3ed",
                    z3ed,
                    "--asar",
                    asar,
                    "--dry-run",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(hashlib.sha256(ro_copy.read_bytes()).hexdigest(), ro_sha)
            doc_dry = json.loads(r_dry.stdout)
            self.assertEqual(doc_dry["26_high_before_bytes"], 443)
            self.assertEqual(doc_dry["26_high_after_bytes"], 449)
            self.assertTrue(doc_dry["37_closed_retired"])
            self.assertEqual(doc_dry["bank2b_free_bytes"], 516)

            guard = doc_dry["flippers_bypass_guard"]
            self.assertEqual(guard["room"], "0x37")
            self.assertEqual(guard["swim_stairs_tile8"], [[12, 37], [47, 51]])
            self.assertEqual(guard["pot_upper_tile"], "0x70")
            self.assertEqual(guard["chest_upper_tile"], "0x63")
            self.assertEqual(guard["chest_approach_y14_upper"], "0x00")
            self.assertFalse(guard["dive_gate_covers_room37"])
            self.assertIn("Flippers-only", guard["guard_note"])

            stage_out = tpath / "private_zora"
            r_stage = subprocess.run(
                [
                    sys.executable,
                    str(STAGER),
                    "--rom",
                    str(ro_copy),
                    "--z3ed",
                    z3ed,
                    "--asar",
                    asar,
                    "--stage-dir",
                    str(stage_out),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            doc_stage = json.loads(r_stage.stdout)
            staged_rom = stage_out / "zora-37-26.sfc"
            staged_bin = stage_out / "26-high.bin"
            staged_patch = stage_out / "zora-37-26.patch"
            self.assertTrue(staged_rom.is_file())
            self.assertTrue(staged_bin.is_file())
            self.assertTrue(staged_patch.is_file())
            self.assertTrue((stage_out / "zora-37-26.summary.json").is_file())
            self.assertEqual(doc_stage["sha256"], hashlib.sha256(staged_rom.read_bytes()).hexdigest())
            self.assertEqual(doc_stage["26_high_after_sha256"], hashlib.sha256(staged_bin.read_bytes()).hexdigest())
            patch_txt = staged_patch.read_text(encoding="utf-8")
            self.assertIn("!D4Water_Inlet", patch_txt)
            self.assertIn("37-closed.bin", patch_txt)
            self.assertEqual(
                zora_mod.sha256_bytes((ROOT / "Data/Rooms/d4_water/26-high.bin").read_bytes()),
                zora_mod.EXPECTED_26_HIGH_BEFORE_SHA256,
            )
            self.assertTrue((ROOT / "Data/Rooms/d4_water/37-closed.bin").is_file())


if __name__ == "__main__":
    unittest.main()
