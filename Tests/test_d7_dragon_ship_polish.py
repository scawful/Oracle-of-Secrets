#!/usr/bin/env python3
"""Contract & staging tests for Scripts/Proposals/stage_d7_dragon_ship_polish_20261124.py."""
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_post_b1_progression_and_fixes as pb1  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
STAGER = ROOT / "Scripts" / "Proposals" / "stage_d7_dragon_ship_polish_20261124.py"
RECIPE = ROOT / "Data" / "dungeons" / "d7_dragon_ship_polish_20261124.json"
MANIFEST_GEN = ROOT / "Scripts" / "Generate" / "generate_hack_manifest.py"

sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))
import stage_d7_dragon_ship_polish_20261124 as d7_mod  # noqa: E402


def find_d7_base_rom() -> Path | None:
    env_rom = os.environ.get("OOS_D7_BASE_ROM")
    if env_rom and Path(env_rom).is_file():
        return Path(env_rom)
    for cand in (
        Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/d7-kydrog-farore-20261124/base_8dd76650.sfc"),
        pb1.find_base_rom_readonly(),
    ):
        if cand and Path(cand).is_file():
            return Path(cand)
    return None


class D7DragonShipPolishTests(unittest.TestCase):
    """Verify D7 Dragon Ship recipe invariants, protected-path guards, and staging."""

    @classmethod
    def setUpClass(cls):
        cls.recipe = json.loads(RECIPE.read_text(encoding="utf-8"))
        cls.base_rom = find_d7_base_rom()
        cls.z3ed = pb1.find_z3ed()

    def test_recipe_invariants_and_canonical_subtype3_sizes(self):
        self.assertEqual(self.recipe["schema"], "oos.d7_polish_spec.v1")
        rooms = self.recipe["rooms"]
        self.assertEqual(set(self.recipe["room_order"]), set(rooms.keys()))

        # Hold rooms preserve purple enemy palette (0x1F) with timber blockset 3
        for rid in ("0x0A1", "0x0A2", "0x0B1", "0x0B2", "0x0C1", "0x0C2"):
            hdr = rooms[rid]["header"]
            self.assertEqual(hdr["blockset"], 3, f"{rid} hold blockset must be 3")
            self.assertEqual(int(str(hdr["palette"]), 0), 0x1F, f"{rid} hold palette must be 0x1F")

        # Main & upper deck header overrides use timber blockset 3 + palette 5
        for rid in ("0x0D6", "0x0D5", "0x0B7", "0x0C6", "0x0C7"):
            hdr = rooms[rid]["header"]
            self.assertEqual(hdr["blockset"], 3, f"{rid} upper blockset must be 3")
            self.assertEqual(int(str(hdr["palette"]), 0), 5, f"{rid} upper palette must be 5")

        # $0B5 fixes dead tag1=23 -> 0, clears vanilla Turtle Rock dark bit, removes glitchy 0x007C, adds 4x 0x120 torches
        self.assertEqual(int(str(rooms["0x0B5"]["header"]["tag1"]), 0), 0)
        self.assertEqual(int(str(rooms["0x0B5"]["header"]["is_dark"]), 0), 0)
        b5_torches = [p for p in rooms["0x0B5"]["place"] if int(str(p["id"]), 0) == 0x120]
        self.assertEqual(len(b5_torches), 4)
        b5_bad = [p for p in rooms["0x0B5"]["place"] if int(str(p["id"]), 0) == 0x07C]
        self.assertEqual(b5_bad, [])

        # $0C5 removes all 8x 0x0128 pew/bed rows and glitchy 0x007C vertical strip
        c5_rems = set(rooms["0x0C5"]["remove_keys"])
        for x in (18, 24, 30, 36):
            for y in (43, 50):
                self.assertIn(f"128@{x},{y}", c5_rems)
        c5_bad = [p for p in rooms["0x0C5"]["place"] if int(str(p["id"]), 0) == 0x07C]
        self.assertEqual(c5_bad, [])

        # $0A5 sets tag2 = 0x0A (Wizzrobe Coven full-clear shutter trigger)
        self.assertEqual(int(str(rooms["0x0A5"]["header"]["tag2"]), 0), 0x0A)

        # Every Subtype-3 placed object (>= 0xF80) must carry canonical size
        for rid, spec in rooms.items():
            for p in spec.get("place", []):
                oid = int(str(p["id"]), 0)
                if oid >= 0xF80:
                    expected_sz = ((oid & 0x03) << 2) | ((oid >> 2) & 0x03)
                    self.assertEqual(
                        int(p.get("size", 0)),
                        expected_sz,
                        f"{rid} Subtype-3 object 0x{oid:03X} size must be {expected_sz}",
                    )

        # All 7 D7 key drops remain accounted for
        self.assertEqual(sum(len(v) for v in self.recipe["key_drops_expected"].values()), 7)

    def test_protected_dir_refusers(self):
        if not self.base_rom or not self.z3ed:
            self.skipTest("Base ROM or z3ed missing")
        with tempfile.TemporaryDirectory(prefix="oos-d7-guard-") as td:
            tpath = Path(td)
            ro_copy = tpath / "ro.sfc"
            shutil.copyfile(self.base_rom, ro_copy)
            ro_copy.chmod(0o444)
            manifest = ROOT / "Roms" / "hack_manifest.json"
            if not manifest.is_file():
                manifest = tpath / "m.json"
                manifest.write_text('{"dungeon_stream_regions":{"pot_items":{"pointer_count":320,"data_regions":[{"start":"0x5C8000","end":"0x5D8000"}]}}}')
            for bad in (tpath / "Roms", tpath / "DevBuilds", tpath / "Bundle.yazeproj"):
                proc = subprocess.run(
                    [
                        sys.executable, str(STAGER),
                        "--rom", str(ro_copy),
                        "--manifest", str(manifest),
                        "--z3ed", self.z3ed,
                        "--stage-dir", str(bad),
                    ],
                    capture_output=True, text=True,
                )
                self.assertNotEqual(proc.returncode, 0, f"expected refusal for {bad}")

    def test_staged_rom_cold_readback_and_sprite_compat(self):
        staged = Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/d7-kydrog-farore-20261124/staged/d7_dragon_ship_polished_base.sfc")
        if not staged.is_file() or not self.z3ed:
            self.skipTest("Staged D7 ROM or z3ed missing")
        ver = d7_mod.verify_staged_rom(self.z3ed, staged, self.recipe)
        self.assertEqual(ver["church_remaining"], 0)
        self.assertEqual(ver["key_drops_verified"], 7)
        self.assertEqual(ver["room_0B5_props"]["tag1"], 0)
        self.assertEqual(ver["room_0B5_props"]["is_dark"], 0)
        self.assertEqual(ver["room_0A5_props"]["tag2"], 0x0A)
        self.assertEqual(ver["room_0A5_props"]["spriteset"], 0x24)
        self.assertEqual([o for o in d7_mod.list_room_objects(self.z3ed, staged, "0x0B5") if o["id"] == 0x07C], [])
        self.assertEqual([o for o in d7_mod.list_room_objects(self.z3ed, staged, "0x0C5") if o["id"] in (0x07C, 0x128)], [])

        # Confirm zero D7 sprite-sheet mismatches or VRAM collisions via compatibility auditor
        with tempfile.TemporaryDirectory(prefix="oos-d7-compat-") as td:
            out_json = Path(td) / "compat.json"
            subprocess.run(
                [
                    sys.executable, str(ROOT / "Scripts/Build/check_sprite_sheet_compat.py"),
                    "--rom", str(staged), "--out-json", str(out_json),
                ],
                capture_output=True, text=True,
            )
            compat = json.loads(out_json.read_text(encoding="utf-8"))
            d7_set = set(d7_mod.D7_ROOMS)
            mismatches = [
                m for m in compat["dungeon_sheet_mismatches"]
                if int(str(m.get("room_id", 0)), 0) in d7_set
            ]
            vram_cols = [
                c for c in compat["dungeon_runtime_vram_collisions"]
                if int(str(c.get("room_id", 0)), 0) in d7_set
            ]
            self.assertEqual(mismatches, [], f"unexpected D7 sheet mismatches: {mismatches}")
            self.assertEqual(vram_cols, [], f"unexpected D7 VRAM collisions: {vram_cols}")


if __name__ == "__main__":
    unittest.main()
