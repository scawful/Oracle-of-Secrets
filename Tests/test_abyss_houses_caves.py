#!/usr/bin/env python3
"""Contract, safety-guard, and idempotency tests for Abyss Houses/Caves GBC polish."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_PROPOSALS = ROOT / "Scripts" / "Proposals"
if str(SCRIPTS_PROPOSALS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_PROPOSALS))

import stage_abyss_houses_caves_20261122 as stager  # noqa: E402

RECIPE_PATH = ROOT / "Data" / "dungeons" / "abyss_houses_caves_20261122.json"
STYLES_PATH = ROOT / "Dungeons" / "Data" / "abyss_gbc" / "styles.json"
SCRATCH_BASE = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-scratch/"
    "abyss-interiors-20261122/houses-caves/base_969a5af7.sfc"
)

SHARED_LW_LEFT_KEEP = {
    "0x102": list(range(0, 20)),   # Sick Boy LW (0,1)
    "0x107": list(range(0, 25)) + list(range(49, 88)),  # Library LW (0,1)/(0,0)/(1,0)
    "0x122": list(range(0, 15)),   # Fortune Teller LW (0,1)
}

TARGET_STYLES = {"house", "windmill", "cave", "volcanic", "palace"}


def find_test_rom() -> Path | None:
    """Locate read-only base ROM from env override or scratch baseline (never live bundle)."""
    env_rom = os.environ.get("OOS_ABYSS_BASE_ROM")
    if env_rom and Path(env_rom).is_file():
        return Path(env_rom)
    if SCRATCH_BASE.is_file():
        return SCRATCH_BASE
    return None


class AbyssHousesCavesRecipeTests(unittest.TestCase):
    """Static recipe parity checks against Abyss GBC style inventory and shared-room boundaries."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.recipe = json.loads(RECIPE_PATH.read_text(encoding="utf-8"))
        cls.styles = json.loads(STYLES_PATH.read_text(encoding="utf-8"))

    def test_covers_exact_30_non_fos_abyss_rooms(self) -> None:
        expected_rooms = {
            f"0x{int(room_id, 16):03X}"
            for entry in self.styles["styles"]
            if entry["name"] in TARGET_STYLES
            for room_id in (*entry.get("rooms", []), *entry.get("more_rooms", []))
        }
        edited = set(self.recipe["rooms"].keys())
        untouched = set(self.recipe["untouched_clean_rooms"])
        self.assertEqual(len(edited), 19)
        self.assertEqual(len(untouched), 11)
        self.assertTrue(edited.isdisjoint(untouched))
        self.assertEqual(edited | untouched, expected_rooms)
        self.assertNotIn("0x005", edited)
        self.assertNotIn("0x116", edited)
        self.assertNotIn("0x10E", edited)

    def test_shared_lw_quadrants_remain_untouched(self) -> None:
        for room_hex, protected_indices in SHARED_LW_LEFT_KEEP.items():
            spec = self.recipe["rooms"][room_hex]
            touched = {item["index"] for item in spec["remove"]} | {
                item["index"] for item in spec["replace"]
            }
            overlap = touched & set(protected_indices)
            self.assertEqual(overlap, set(), f"{room_hex} touches LW-shared indices: {overlap}")
            for obj in spec["append"]:
                self.assertGreaterEqual(obj["x"], 34, f"{room_hex} appends into LW left half: {obj}")

    def test_pot_item_coordinates_preserved_across_fake_pot_conversions(self) -> None:
        expected_pot_coords = {
            "0x013": {(56, 8), (56, 24)},
            "0x014": {(24, 54), (24, 56)},
            "0x023": {(54, 48), (56, 48), (54, 40), (56, 40), (56, 42), (56, 46)},
        }
        for room_hex, coords in expected_pot_coords.items():
            spec = self.recipe["rooms"][room_hex]
            placed = {(item["object"]["x"], item["object"]["y"]) for item in spec["replace"] if item["object"]["id"] == 0xFAF}
            placed |= {(obj["x"], obj["y"]) for obj in spec["append"] if obj["id"] == 0xFAF}
            self.assertEqual(placed, coords, f"{room_hex} pot coordinates mismatched")


class AbyssHousesCavesGuardTests(unittest.TestCase):
    """Path guards, manifest sanitization, and mocked dry-run/write/idempotency tests."""

    def test_protected_output_paths_rejected(self) -> None:
        src = Path("/tmp/source_ro.sfc")
        bad_targets = [
            src,
            Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/out.sfc"),
            Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"),
            Path("/Users/scawful/Zelda/DevBuilds/test/out.sfc"),
            Path("/Users/scawful/src/hobby/oracle-of-secrets/test.sfc"),
        ]
        for target in bad_targets:
            with self.assertRaises(ValueError, msg=f"Expected rejection for {target}"):
                stager.assert_safe_output_path(target, src)

    def test_sanitize_manifest_strips_incompatible_keys_only(self) -> None:
        raw = {
            "dungeon_stream_regions": {"objects": {"pointer_table": "0x1F8000"}},
            "protected_regions": {"regions": []},
            "source_sprite_sheets": {"global_region": {}},
            "graphics_sheet_regions": {"allocation_regions": [], "reserved_sheets": ["0x7B"]},
        }
        clean = stager.sanitize_manifest_for_z3ed(raw)
        self.assertIn("dungeon_stream_regions", clean)
        self.assertIn("protected_regions", clean)
        self.assertNotIn("source_sprite_sheets", clean)
        self.assertNotIn("reserved_sheets", clean["graphics_sheet_regions"])
        self.assertIn("allocation_regions", clean["graphics_sheet_regions"])

    def test_mocked_dry_run_write_readback_and_idempotency(self) -> None:
        recipe = json.loads(RECIPE_PATH.read_text(encoding="utf-8"))
        # Build one minimal single-room recipe to test full control flow cleanly
        r004 = recipe["rooms"]["0x004"]
        mini_recipe = {
            "version": 1,
            "untouched_clean_rooms": recipe["untouched_clean_rooms"],
            "door_edits": [recipe["door_edits"][0]],
            "rooms": {"0x004": r004},
        }
        state = {"staged_objs": False, "door_type": "0x0A"}
        # Build deterministic pre-objects matching r004 before_sha256
        before_objs = [
            {"id": 0x001, "x": 1, "y": 1, "size": 0, "list": 0}
            for _ in range(r004["before_count"])
        ]
        for rem in r004["remove"]:
            before_objs[rem["index"]] = dict(rem["before"])
        mini_recipe["rooms"]["0x004"] = {
            **r004,
            "before_sha256": stager.object_signature(before_objs),
        }
        after_objs = [obj for i, obj in enumerate(before_objs) if i not in {r["index"] for r in r004["remove"]}]
        after_objs.extend(r004["append"])
        mini_recipe["rooms"]["0x004"]["after_sha256"] = stager.object_signature(after_objs)

        def fake_run_z3ed(_bin: str, *args: str) -> dict:
            cmd = args[0]
            if cmd == "dungeon-list-objects":
                objs = after_objs if state["staged_objs"] else before_objs
                return {
                    "Dungeon Room Objects": {
                        "objects": [{"id": o["id"], "x": o["x"], "y": o["y"], "size": o["size"], "layer": o["list"]} for o in objs]
                    }
                }
            if cmd == "dungeon-describe-room":
                return {"doors": [{"tile_x": 46, "tile_y": 58, "type_id": state["door_type"]}]}
            if cmd == "dungeon-apply-object-plan":
                if "--write" in args:
                    rom_p = Path([a.split("=", 1)[1] for a in args if a.startswith("--rom=")][0])
                    rom_p.write_bytes(b"ROM_STAGE1")
                    state["staged_objs"] = True
                    return {"preflight_status": "passed", "write_status": "success", "verified_reload": True}
                return {"preflight_status": "passed"}
            if cmd == "dungeon-set-door-type":
                if "--write" in args:
                    rom_p = Path([a.split("=", 1)[1] for a in args if a.startswith("--rom=")][0])
                    rom_p.write_bytes(b"ROM_STAGE2")
                    state["door_type"] = "0x0E"
                    return {"Set Door Type": {"verified_reload": True}}
                return {"Set Door Type": {"preflight_status": "passed"}}
            raise AssertionError(f"Unexpected cmd: {args}")

        with tempfile.TemporaryDirectory(prefix="abyss-hc-mock-") as td:
            tpath = Path(td)
            src = tpath / "ro.sfc"
            src.write_bytes(b"ROM_ORIG")
            src.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
            mf = tpath / "mf.json"
            mf.write_text(json.dumps({"dungeon_stream_regions": {}}), encoding="utf-8")
            rec = tpath / "recipe.json"
            rec.write_text(json.dumps(mini_recipe), encoding="utf-8")
            out = tpath / "staged.sfc"

            with mock.patch.object(stager, "run_z3ed", side_effect=fake_run_z3ed):
                res1 = stager.stage_rom(src, out, "mock-z3ed", mf, rec)
                self.assertFalse(res1["idempotent_noop"])
                self.assertEqual(res1["edited_rooms"][0]["status"], "staged")
                self.assertEqual(res1["door_edits"][0]["status"], "staged")

                # Re-running on staged output must be an idempotent no-op
                out2 = tpath / "staged2.sfc"
                res2 = stager.stage_rom(out, out2, "mock-z3ed", mf, rec)
                self.assertTrue(res2["idempotent_noop"])
                self.assertEqual(res2["edited_rooms"][0]["status"], "already_staged")
                self.assertEqual(res2["door_edits"][0]["status"], "already_staged")
                self.assertEqual(out.read_bytes(), out2.read_bytes())


class AbyssHousesCavesIntegrationTests(unittest.TestCase):
    """End-to-end z3ed staging + idempotent cold-readback proof on read-only base ROM."""

    def test_stage_dry_run_write_and_idempotency_with_real_z3ed(self) -> None:
        base_rom = find_test_rom()
        if base_rom is None:
            raise unittest.SkipTest("No local base ROM found (scratch base_969a5af7.sfc or OOS_ABYSS_BASE_ROM)")
        try:
            z3ed_bin = stager.resolve_z3ed(None)
        except FileNotFoundError as exc:
            raise unittest.SkipTest(str(exc))

        base_sha = hashlib.sha256(base_rom.read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory(prefix="abyss-hc-e2e-") as td:
            tpath = Path(td)
            ro_copy = tpath / "base_ro.sfc"
            shutil.copyfile(base_rom, ro_copy)
            ro_copy.chmod(0o444)

            dry_proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_PROPOSALS / "stage_abyss_houses_caves_20261122.py"),
                    "--rom",
                    str(ro_copy),
                    "--z3ed",
                    z3ed_bin,
                    "--dry-run",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            dry_json = json.loads(dry_proc.stdout)
            self.assertEqual(dry_json["mode"], "dry-run")
            self.assertEqual(hashlib.sha256(ro_copy.read_bytes()).hexdigest(), base_sha)

            stage_dir = tpath / "out"
            stage_proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_PROPOSALS / "stage_abyss_houses_caves_20261122.py"),
                    "--rom",
                    str(ro_copy),
                    "--z3ed",
                    z3ed_bin,
                    "--stage-dir",
                    str(stage_dir),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            stage_json = json.loads(stage_proc.stdout)
            staged_rom = Path(stage_json["staged_rom"])
            self.assertTrue(staged_rom.is_file())
            self.assertEqual(stage_json["staged_rom_sha256"], dry_json["staged_rom_sha256"])

            # Idempotent re-stage onto second copy must produce zero byte delta
            out2 = tpath / "out2" / "re_staged.sfc"
            res2 = stager.stage_rom(staged_rom, out2, z3ed_bin)
            self.assertTrue(res2["idempotent_noop"])
            self.assertEqual(res2["staged_rom_sha256"], stage_json["staged_rom_sha256"])
            self.assertTrue(all(r["status"] == "already_staged" for r in res2["edited_rooms"]))
            self.assertTrue(all(d["status"] == "already_staged" for d in res2["door_edits"]))


if __name__ == "__main__":
    unittest.main()
