#!/usr/bin/env python3
"""Unit & regression tests for Scripts/Build/check_sprite_vram_collisions.py.

Verifies:
  1. Live ROM + current working-tree ASM passes with 0 collisions (read-only).
  2. Negative regression: Room $0103 Cat Mode 0 ($5D00..$5FFF) clobbers
     Innkeeper ($35) & Blind's Hut Guy ($29) Row 1 ($5D00..$5DFF).
  3. Negative regression: Room $0119 Cucco Mode 0 ($5C00..$5FFF) clobbers
     Blind's Hut Guy ($29) Rows 0..1 ($5C00..$5DFF).
  4. Dynamic-vs-dynamic NMI overlap, tile-carving violation, Minecart Slot 1
     safety, and CLI exit code contracts.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _test_rom import selected_rom  # noqa: E402

import check_sprite_vram_collisions as audit  # noqa: E402

LIVE_ROM = Path(
    "/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"
)
BASE_ROM = ROOT / "Roms" / "oos168.sfc"
SCRIPT_PATH = ROOT / "Scripts" / "Build" / "check_sprite_vram_collisions.py"

ASM_FILES = (
    "Sprites/NPCs/cats_cuccos_4bpp.asm",
    "Sprites/NPCs/village_animals.asm",
    "Sprites/NPCs/wayward_villager.asm",
    "Sprites/NPCs/running_man_4bpp.asm",
    "Sprites/Objects/minecart_4bpp.asm",
    "Sprites/NPCs/blade_brothers.asm",
)


def _target_rom() -> Path:
    # OOS_TEST_ROM first; in release mode (OOS_TEST_ROM_REQUIRED=1) no fallback.
    rom = selected_rom(LIVE_ROM, BASE_ROM)
    if rom is None:
        raise unittest.SkipTest("Neither live .yazeproj ROM nor Roms/oos168.sfc is present")
    return rom


def _stage_temp_root(replacements: dict[str, tuple[str, str]] | None = None) -> tempfile.TemporaryDirectory[str]:
    tmp = tempfile.TemporaryDirectory()
    tmp_root = Path(tmp.name)
    for rel in ASM_FILES:
        src = ROOT / rel
        dst = tmp_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        txt = src.read_text(encoding="utf-8")
        if replacements and rel in replacements:
            old, new = replacements[rel]
            if old not in txt:
                tmp.cleanup()
                raise AssertionError(f"Expected needle not found in {rel}: {old!r}")
            txt = txt.replace(old, new, 1)
        dst.write_text(txt, encoding="utf-8")
    return tmp


class TestSpriteVramCollisions(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom_path = _target_rom()
        cls.rom_bytes = cls.rom_path.read_bytes()

    def test_live_rom_and_working_tree_asm_pass(self) -> None:
        """Current live ROM + working-tree ASM must pass with 0 unexempted collisions."""
        report = audit.audit_sprite_vram_collisions(self.rom_bytes, root=ROOT)
        self.assertTrue(report["ok"], f"Unexpected collisions: {report['collisions']}")
        self.assertEqual(report["summary"]["collision_count"], 0)

        # Verify all required 4BPP indoor rooms + core OW areas were audited
        dungeon_ids = {s["context_id"] for s in report["scenes"] if s["scope"] == "dungeon"}
        for req_room in (
            "0x00F2", "0x0102", "0x0103", "0x0104", "0x0106", "0x0107",
            "0x0108", "0x010E", "0x0112", "0x0114", "0x0119", "0x011F",
        ):
            self.assertIn(req_room, dungeon_ids)

        ow_ids = {s["context_id"] for s in report["scenes"] if s["scope"] == "ow"}
        for req_ow in ("0x00", "0x22", "0x23"):
            self.assertIn(req_ow, ow_ids)

        # Verify minecart rooms are included
        self.assertGreaterEqual(report["summary"]["indoor_rooms_checked"], 25)

        # OW $23 Cucco Mode 4 tile-carving eliminates the old $0B vs $3D exception (0 collisions, 0 exceptions)
        self.assertEqual(report["exempted"], [])

        # Verify CLI returns 0 with valid JSON output
        proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "--rom", str(self.rom_path), "--root", str(ROOT), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        cli_report = json.loads(proc.stdout)
        self.assertTrue(cli_report["ok"])
        self.assertEqual(cli_report["summary"]["collision_count"], 0)

    def test_parsed_uploader_contracts(self) -> None:
        """Verify ASM parser extracts exact VRAM ranges and context modes."""
        specs = audit.load_uploader_specs(ROOT)
        cc = specs["cats_cuccos"]

        # Cucco modes 0..4 VRAM ranges (Mode 4 is tile-carved $C4..$CF + $D4..$DF)
        self.assertEqual(cc["cucco_mode_ranges"][0], (0x5C00, 0x400))  # $5C00..$5FFF
        self.assertEqual(cc["cucco_mode_ranges"][1], (0x5200, 0x200))  # $5200..$53FF
        self.assertEqual(cc["cucco_mode_ranges"][2], (0x5C00, 0x200))  # $5C00..$5DFF
        self.assertEqual(cc["cucco_mode_ranges"][3], (0x5E00, 0x200))  # $5E00..$5FFF
        self.assertEqual(
            cc["cucco_mode_tiles"][4],
            frozenset(list(range(0xC4, 0xD0)) + list(range(0xD4, 0xE0))),
        )
        self.assertEqual(cc["cucco_ow"][0x23], (4, 4))  # Wayward Village uses Mode 4

        # Cat modes 0..1 VRAM ranges
        self.assertEqual(cc["cat_mode_ranges"][0], (0x5D00, 0x300))  # $5D00..$5FFF
        self.assertEqual(cc["cat_mode_ranges"][1], (0x5E00, 0x200))  # $5E00..$5FFF

        # Exact active context modes in current working tree
        self.assertEqual(cc["cat_uw"][0x0103], (1, 1))    # Tavern forces Mode 1
        self.assertEqual(cc["cucco_uw"][0x0119], (3, 3))  # Town Hall forces Mode 3
        self.assertEqual(cc["cucco_ow"][0x00], (1, 1))    # Toto Ranch uses Mode 1

        # WaywardVillager Slot 1, RunningMan Slot 3 on OW $00, Minecart Slot 1
        self.assertEqual(specs["wayward"]["slot_rows"], {1: 0b1111})
        self.assertEqual(specs["running_man"]["ow_areas"], {0x00})
        self.assertEqual(specs["running_man"]["slot_rows"], {3: 0b1111})
        self.assertEqual(specs["minecart"]["slot_rows"], {1: 0b1111})

    def test_negative_regression_room_0103_cat_mode0_clobbers_innkeeper_and_blinds_hut_guy(self) -> None:
        """Reverting Room $0103 Cat to Mode 0 ($5D00..$5FFF) MUST hard-fail on $35 & $29 Row 1."""
        tmp = _stage_temp_root({
            "Sprites/NPCs/cats_cuccos_4bpp.asm": (
                "CMP.w #$0103 : BEQ .uw_high_only",
                "CMP.w #$0103 : BEQ .uw_ok",
            ),
        })
        try:
            tmp_root = Path(tmp.name)
            report = audit.audit_sprite_vram_collisions(self.rom_bytes, root=tmp_root)
            self.assertFalse(report["ok"])

            r103_cols = [
                c for c in report["collisions"]
                if c["scope"] == "dungeon" and c["context_id"] == "0x0103"
            ]
            victims = {c["victim"]["sprite_id"]: c for c in r103_cols}
            self.assertIn("0x35", victims, f"Expected Innkeeper ($35) collision, got: {r103_cols}")
            self.assertIn("0x29", victims, f"Expected Blind's Hut Guy ($29) collision, got: {r103_cols}")

            for vid in ("0x35", "0x29"):
                col = victims[vid]
                self.assertEqual(col["writer"]["sprite_id"], "0x28")
                self.assertEqual(col["writer"]["name"], "Cat_4Bpp_Mode0")
                self.assertEqual(col["slot"], 3)
                self.assertEqual(col["overlap_rows"], [1])
                self.assertEqual(col["overlap_vram"], ["$5D00..$5DFF"])

            # Verify CLI exits non-zero (1) on the reverted ASM
            proc = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), "--rom", str(self.rom_path), "--root", str(tmp_root)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1, proc.stdout)
            self.assertIn("0x0103", proc.stderr)
            self.assertIn("$5D00..$5DFF", proc.stderr)
        finally:
            tmp.cleanup()

    def test_negative_regression_room_0119_cucco_mode0_clobbers_blinds_hut_guy(self) -> None:
        """Reverting Room $0119 Cucco to Mode 0 ($5C00..$5FFF) MUST hard-fail on $29 Rows 0..1."""
        tmp = _stage_temp_root({
            "Sprites/NPCs/cats_cuccos_4bpp.asm": (
                "CMP.w #$0119 : BEQ .uw_119",
                "CMP.w #$0119 : BEQ .uw_ok",
            ),
        })
        try:
            tmp_root = Path(tmp.name)
            report = audit.audit_sprite_vram_collisions(self.rom_bytes, root=tmp_root)
            self.assertFalse(report["ok"])

            r119_cols = [
                c for c in report["collisions"]
                if c["scope"] == "dungeon" and c["context_id"] == "0x0119"
            ]
            self.assertEqual(len(r119_cols), 1, f"Expected 1 collision in Room $0119, got: {r119_cols}")
            col = r119_cols[0]
            self.assertEqual(col["writer"]["sprite_id"], "0x0B")
            self.assertEqual(col["writer"]["name"], "Cucco_4Bpp_Mode0")
            self.assertEqual(col["victim"]["sprite_id"], "0x29")
            self.assertEqual(col["slot"], 3)
            self.assertEqual(col["overlap_rows"], [0, 1])
            self.assertEqual(col["overlap_vram"], ["$5C00..$5DFF"])

            # Verify CLI exits non-zero (1) on the reverted ASM
            proc = subprocess.run(
                [sys.executable, str(SCRIPT_PATH), "--rom", str(self.rom_path), "--root", str(tmp_root)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1, proc.stdout)
            self.assertIn("0x0119", proc.stderr)
            self.assertIn("$5C00..$5DFF", proc.stderr)
        finally:
            tmp.cleanup()

    def test_negative_dynamic_vs_dynamic_overlap_detected(self) -> None:
        """Two co-located dynamic 4BPP NMI uploaders claiming the same VRAM rows must collide."""
        specs = audit.load_uploader_specs(ROOT)

        # Case A: If a Cat ($28) were placed into Room $0119 alongside Cucco ($0B),
        # Cucco Mode 3 ($5E00..$5FFF) and Cat Mode 1 ($5E00..$5FFF) collide on Slot 3 rows 2..3!
        placed_119 = [(0x29, 0, 8, 8), (0x07, 1, 12, 8), (0x0B, 0, 10, 12), (0x28, 0, 14, 12)]
        fps_119 = audit.resolve_scene_footprints(
            "dungeon", 0x0119, -1, [0xC2, 0xC0, 0xBF, 0xC3], placed_119, specs
        )
        cols_119, _ = audit.detect_scene_collisions(
            "dungeon", 0x0119, -1, [0xC2, 0xC0, 0xBF, 0xC3], fps_119
        )
        self.assertTrue(
            any(
                {c["writer"]["sprite_id"], c["victim"]["sprite_id"]} == {"0x0B", "0x28"}
                and c["slot"] == 3
                and c["overlap_rows"] == [2, 3]
                for c in cols_119
            ),
            f"Expected Cucco vs Cat Slot 3 rows 2..3 collision, got: {cols_119}",
        )

        # Case B: WaywardVillager ($30) Slot 1 co-located with MaskSalesman ($E8) Slot 1 in Room $011F
        placed_11f = [(0xBB, 0, 8, 8), (0xE8, 0, 12, 8), (0x30, 1, 14, 12)]
        fps_11f = audit.resolve_scene_footprints(
            "dungeon", 0x011F, -1, [0xBE, 0xC0, 0xC1, 0xCD], placed_11f, specs
        )
        cols_11f, _ = audit.detect_scene_collisions(
            "dungeon", 0x011F, -1, [0xBE, 0xC0, 0xC1, 0xCD], fps_11f
        )
        self.assertTrue(
            any(
                {c["writer"]["sprite_id"], c["victim"]["sprite_id"]} == {"0x30", "0xE8"}
                and c["slot"] == 1
                for c in cols_11f
            ),
            f"Expected WaywardVillager vs MaskSalesman Slot 1 collision, got: {cols_11f}",
        )

    def test_negative_blade_brother_tile_carving_violation(self) -> None:
        """If Blade_NmiUpload writes BottleMerchant tile $5880 ($88), OW $23 must fail."""
        tmp = _stage_temp_root({
            "Sprites/NPCs/blade_brothers.asm": (
                "dw $5840,$5850,$5860,$5870,$58A0,$58B0,$58E0,$58F0",
                "dw $5840,$5850,$5860,$5870,$5880,$58B0,$58E0,$58F0",
            ),
        })
        try:
            report = audit.audit_sprite_vram_collisions(self.rom_bytes, root=Path(tmp.name))
            self.assertFalse(report["ok"])
            self.assertTrue(
                any(
                    c["scope"] == "ow"
                    and c["context_id"] == "0x23"
                    and c["writer"]["sprite_id"] == "0x87"
                    and c["victim"]["sprite_id"] == "0x75"
                    and c["slot"] == 2
                    for c in report["collisions"]
                ),
                f"Expected BladeBrother ($87) vs BottleMerchant ($75) collision, got: {report['collisions']}",
            )
        finally:
            tmp.cleanup()

    def test_negative_minecart_slot1_foreign_static_collision(self) -> None:
        """Minecart Slot 1 NMI preserves sheet $82 ($A4/$AF) but must fail on foreign Slot 1 readers."""
        specs = audit.load_uploader_specs(ROOT)
        # Sheet $82 in Slot 1 + PolsVoice ($A4) + BlueSoldier ($41) + Minecart ($A3)
        placed = [(0xA3, 0, 8, 8), (0xA4, 0, 12, 8), (0x41, 0, 16, 8)]
        fps = audit.resolve_scene_footprints(
            "dungeon", 0x0079, -1, [0xA2, 0x82, 0xA1, 0xC5], placed, specs
        )
        cols, _ = audit.detect_scene_collisions(
            "dungeon", 0x0079, -1, [0xA2, 0x82, 0xA1, 0xC5], fps
        )
        victims = {c["victim"]["sprite_id"] for c in cols}
        self.assertIn("0x41", victims)
        self.assertNotIn("0xA4", victims)

    def test_cli_missing_rom_exits_2(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "--rom", "/nonexistent/missing_rom.sfc"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
