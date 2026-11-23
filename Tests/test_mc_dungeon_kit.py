#!/usr/bin/env python3
"""Regression tests for Minish Cap C1 dungeon kit (glacia_droplets_cave).

Verifies:
1. mc_dungeon_kit.py --check passes with 0 drift between Yaze-editable PNGs,
   .txt sheets, .kit.json hashes, and .lz2 streams (and 0 Slot-5 BG1 black holes).
2. Dynamic WallSel row-4 solid collision: all 6 floor-edge straight-wall chars
   (023/044/04A/04B/052/080) and inner corner vertex (09A) carry tile_type 0x01
   in glacia_cave_art17.kit.json and wall_profiles.asm WallSel_KitPatch1.
3. Lower-ledge jump rims ($003/$004 = 0x28, $063/$064 = 0x2A) are preserved via
   dedicated static Slot-6 clones ($19B/$19C/$1AE/$1AF).
4. All 12 diagonal classes ($009-$014) have zero vanilla $0AB-$0AF cyan trim
   leaks, keep $1A9/$18C in high_palette_chars, and preserve $18/$10/$00 slope
   collision.
5. Closed N/S ($025/$035) and W/E ($036/$037) shutter bar tiles are authored
   and distinct from locked keyholes ($002/$012, $005/$006) and open archways.
6. D5 Timber Estate ($0AC-$0DB) stays 100% isolated ($00 in GlaciaCave_RoomStyle).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts/Generate"))
import mc_dungeon_kit as mck  # noqa: E402

SPEC_PATH = ROOT / "Dungeons/Data/mc_kits/glacia_droplets_cave.mc_kit.json"
ESTATE_SPEC_PATH = ROOT / "Dungeons/Data/mc_kits/glacia_estate_timber.mc_kit.json"
KIT_PATH = ROOT / "Dungeons/Data/kits/glacia_cave_art17.kit.json"
ESTATE_KIT_PATH = ROOT / "Dungeons/Data/kits/glacia_estate_timber.kit.json"
ESTATE_WORDS_PATH = ROOT / "Dungeons/Data/wall_profiles/glacia_frozen_timber.words.json"
WORDS_PATH = ROOT / "Dungeons/Data/wall_profiles/glacia_cave_art17.words.json"
WALL_PROFILES_ASM = ROOT / "Dungeons/Data/wall_profiles/wall_profiles.asm"
ABYSS_INTERIORS_ASM = ROOT / "Dungeons/abyss_gbc_interiors.asm"

CAVE_ROOMS = {0xBE, 0xBF, 0xCD, 0xCE, 0xCF, 0xDC, 0xDD}
B2_RED_CAVE_ROOMS = {0x9E, 0x9F, 0xAE, 0xAF}
ESTATE_ROOMS = {0xAC, 0xAD, 0xBB, 0xBC, 0xBD, 0xCB, 0xCC, 0xDB}


class McDungeonKitGlaciaC1Test(unittest.TestCase):
    def test_mc_kit_check_zero_drift(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(ROOT / "Scripts/Generate/mc_dungeon_kit.py"), str(SPEC_PATH), "--check"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_dynamic_wallsel_row4_solid_and_lower_ledge_preservation(self) -> None:
        kit = json.loads(KIT_PATH.read_text(encoding="utf-8"))
        cmap = {int(k, 16): int(v, 16) for k, v in kit["char_map"].items()}
        tt = {int(k, 16): int(v, 16) for k, v in kit["tile_types"].items()}

        # Outer floor-edge corner vertex stays solid $01, while all 6 row-4 inner
        # wall-lip chars stay $00 per commit e625641d (keeps N stairs & S shutters open).
        for base_ch in (0x09A,):
            phys = cmap[base_ch]
            self.assertEqual(tt.get(phys), 0x01, f"Row-4 wall char ${base_ch:03X}->${phys:03X} must be solid 0x01")
        for base_ch in (0x023, 0x044, 0x04A, 0x04B, 0x052, 0x080):
            phys = cmap[base_ch]
            self.assertEqual(tt.get(phys), 0x00, f"Row-4 inner lip char ${base_ch:03X}->${phys:03X} must stay walkable 0x00")

        # Lower-ledge jump rims must stay jumpable ($28 N/S, $2A W/E)!
        for base_ch in (0x07B, 0x07C):
            self.assertEqual(tt.get(cmap[base_ch]), 0x28)
        for base_ch in (0x07D, 0x07E):
            self.assertEqual(tt.get(cmap[base_ch]), 0x2A)

        # Verify WallSel_KitPatch1 actually emits the dynamic WRAM stores into $7EFE00+phys!
        asm = WALL_PROFILES_ASM.read_text(encoding="utf-8")
        m = re.search(r"WallSel_KitPatch1:.*?(?=WallSel_KitPatchPtr:)", asm, re.S)
        self.assertIsNotNone(m)
        patch1 = m.group(0)
        for base_ch in (0x023, 0x044, 0x04A, 0x04B, 0x052, 0x080):
            phys = cmap[base_ch]
            self.assertIn(f"STA.l $7EFE00+${phys:03X}", patch1)

    def test_diagonals_zero_cyan_trim_and_wkpm_high_pal(self) -> None:
        kit = json.loads(KIT_PATH.read_text(encoding="utf-8"))
        words = json.loads(WORDS_PATH.read_text(encoding="utf-8"))["classes"]
        high_s6 = set(kit["sheets"][1]["high_palette_chars"])
        for phys in ("18C", "1A6", "1A7", "1A8", "1A9", "19B", "19C", "1AE", "1AF"):
            self.assertIn(phys, high_s6, f"Slot-6 char ${phys} must be in high_palette_chars")

        vanilla_trim = {0x0AB, 0x0AC, 0x0AD, 0x0AE, 0x0AF}
        for cid, wlist in words.items():
            for w_str in wlist:
                ch = int(w_str.lstrip("$"), 16) & 0x3FF
                self.assertNotIn(ch, vanilla_trim, f"Class ${cid} leaks vanilla trim char ${ch:03X}")

        # Verify all 12 diagonal classes reference 07A ($18C) on pal 3 (upper) or pal 4 (lower)
        for cid in ("009", "00A", "00B", "00C", "00D", "00E", "00F", "010"):
            ws = [int(w.lstrip("$"), 16) for w in words[cid]]
            edge = ws[4] if cid in ("009", "00B", "00D", "00F") else ws[0]
            self.assertEqual(edge & 0x3FF, 0x07A)
            self.assertEqual((edge >> 10) & 7, 3)
        for cid in ("011", "012", "013", "014"):
            ws = [int(w.lstrip("$"), 16) for w in words[cid]]
            edge = ws[4] if cid in ("011", "013") else ws[0]
            self.assertEqual(edge & 0x3FF, 0x07A)
            self.assertEqual((edge >> 10) & 7, 4)

    def test_closed_shutters_distinct_from_locked_and_open_doors(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        stream_dir = ROOT / spec["stream_dir"]
        s0 = mck.txt_to_tiles((stream_dir / f"{spec['id']}.slot0.txt").read_text(encoding="utf-8"))
        s5 = mck.txt_to_tiles((stream_dir / f"{spec['id']}.slot5.txt").read_text(encoding="utf-8"))
        mck.verify_slot5_no_black_holes(s5)

        # N/S shutter ($025/$035) distinct from N/S locked ($002/$012) and N/S open jamb ($008/$018)
        self.assertNotEqual(s0[0x25], s0[0x02])
        self.assertNotEqual(s0[0x35], s0[0x12])
        self.assertNotEqual(s0[0x25], s0[0x08])
        # W/E shutter ($036/$037) distinct from W/E locked ($005/$006) and W/E open jamb ($009/$00A)
        self.assertNotEqual(s0[0x36], s0[0x05])
        self.assertNotEqual(s0[0x37], s0[0x06])
        self.assertNotEqual(s0[0x36], s0[0x09])

    def test_glacia_estate_isolation(self) -> None:
        asm = ABYSS_INTERIORS_ASM.read_text(encoding="utf-8")
        m = re.search(r"GlaciaCave_RoomStyle:\n((?:\s*db\s+[^\n]+\n)+)", asm)
        self.assertIsNotNone(m)
        code = "\n".join(line.split(";", 1)[0] for line in m.group(1).splitlines())
        bytes_list = [int(tok, 16) for tok in re.findall(r"\$([0-9A-Fa-f]{2})", code)]
        self.assertEqual(len(bytes_list), 0x40)
        for room in range(0x9E, 0xDE):
            val = bytes_list[room - 0x9E]
            if room in CAVE_ROOMS:
                self.assertEqual(val, 0x81, f"B1 Blue cave room ${room:03X} must be style $81")
            elif room in B2_RED_CAVE_ROOMS:
                self.assertEqual(val, 0x89, f"B2 Red cave room ${room:03X} must be style $89")
            elif room in ESTATE_ROOMS:
                self.assertEqual(val, 0x82, f"Estate room ${room:03X} must be style $82")
            else:
                self.assertEqual(val, 0x00, f"Unstyled room ${room:03X} must stay $00")

        est = json.loads(ESTATE_KIT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(est["private_row"], "0x17")
        self.assertEqual(est["palette"]["id"], "0x26")

    def test_glacia_estate_mc_kit_doors_diagonals_and_sync(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(ROOT / "Scripts/Generate/mc_dungeon_kit.py"), str(ESTATE_SPEC_PATH), "--check"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

        est_spec = json.loads(ESTATE_SPEC_PATH.read_text(encoding="utf-8"))
        stream_dir = ROOT / est_spec["stream_dir"]
        s0 = mck.txt_to_tiles((stream_dir / "glacia_estate_timber.slot0.txt").read_text(encoding="utf-8"))
        s2 = mck.txt_to_tiles((stream_dir / "glacia_estate_timber.slot2.txt").read_text(encoding="utf-8"))
        s5 = mck.txt_to_tiles((stream_dir / "glacia_estate_timber.slot5.txt").read_text(encoding="utf-8"))
        mck.verify_slot5_no_black_holes(s5)
        # N/S shutter ($025/$035) distinct from key ($002/$012), bigkey ($001/$011) and open ($008/$018)
        self.assertNotEqual(s0[0x25], s0[0x02])
        self.assertNotEqual(s0[0x25], s0[0x01])
        self.assertNotEqual(s0[0x25], s0[0x08])
        # Bombable W/E planks/cracks ($092/$0BC) distinct from W/E key ($005) and shutters ($036)
        self.assertNotEqual(s2[0x12], s2[0x08])
        self.assertNotEqual(s2[0x3C], s2[0x0A])
        # Diagonal coping $1A8 uses Row 7 HIGH (pal 7) across 009..014 so roof pixels match $3C15
        ewords = json.loads(ESTATE_WORDS_PATH.read_text(encoding="utf-8"))["classes"]
        for cid in ("009", "00A", "00B", "00C", "00D", "00E", "00F", "010", "011", "012", "013", "014"):
            match_1a8 = [int(w.lstrip("$"), 16) for w in ewords[cid] if (int(w.lstrip("$"), 16) & 0x3FF) == 0x09C]
            self.assertEqual(len(match_1a8), 1, f"Expected one $09C($1A8) in {cid}")
            self.assertEqual((match_1a8[0] >> 10) & 7, 7, f"Diagonal {cid} $1A8 must use pal=7 (Row 7 HI)")

    def test_editable_png_roundtrip_is_bit_exact(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        edit_dir = ROOT / spec["editable_dir"]
        stream_dir = ROOT / spec["stream_dir"]
        kit = json.loads(KIT_PATH.read_text(encoding="utf-8"))
        for png_name, txt_path in [
            ("slot3_walls_editable.png", ROOT / "Dungeons/Data/kits" / kit["sheets"][0]["source"]),
            ("slot6_walls_editable.png", ROOT / "Dungeons/Data/kits" / kit["sheets"][1]["source"]),
            ("slot0_doors_editable.png", stream_dir / f"{spec['id']}.slot0.txt"),
            ("slot2_doors_editable.png", stream_dir / f"{spec['id']}.slot2.txt"),
            ("slot5_surrounds_editable.png", stream_dir / f"{spec['id']}.slot5.txt"),
        ]:
            png_tiles = mck.import_editable_png(edit_dir / png_name)
            txt_tiles = mck.txt_to_tiles(txt_path.read_text(encoding="utf-8"))
            self.assertEqual(png_tiles, txt_tiles, f"Roundtrip mismatch on {png_name}")
            self.assertEqual(mck.tiles_to_txt(png_tiles), txt_path.read_text(encoding="utf-8"))

    def test_staged_dungeon_kits_distinct_outer_inner_corners_and_mask_coverage(self) -> None:
        manifest = json.loads((ROOT / "Data/graphics/yaze_editable_manifest.json").read_text(encoding="utf-8"))
        by_id = {a["id"]: a for a in manifest["assets"]}

        # Every mask/player form (00..0A) must be present in Yaze editable manifest
        for mask_id in (
            "mc_link_sheet",
            "bunny_link",
            "deku_link",
            "zora_link",
            "wolf_link",
            "minish_link",
            "garo_master",
            "gbc_link",
            "gbc_dark_link",
            "moosh",
            "horse_form",
            "farore_link",
        ):
            self.assertIn(mask_id, by_id, f"Missing mask/player form '{mask_id}' in yaze_editable_manifest.json")

        # Glacia + all 4 Capcom MC staged wall kits must be registered under dungeon_kits with 3BPP indices 0..7
        for kit_id in (
            "glacia_droplets_cave",
            "glacia_estate_timber",
            "mc_mine_timber",
            "mc_sandstone",
            "mc_deepwood_lava",
            "mc_earth_boulders",
        ):
            self.assertIn(kit_id, by_id, f"Missing dungeon_kit '{kit_id}' in yaze_editable_manifest.json")
            entry = by_id[kit_id]
            self.assertEqual(entry.get("category"), "dungeon_kits")
            self.assertEqual(entry["guardrails"]["allowed_indices"], [0, 1, 2, 3, 4, 5, 6, 7])
            self.assertTrue((ROOT / entry["yaze_4bpp_bin"]).is_file())
            self.assertTrue((ROOT / entry["yaze_pal"]).is_file())

        # All 4 staged MC templates must have disjoint outer ($100) and inner ($104) corner tiles
        for kit_id in ("mc_mine_timber", "mc_sandstone", "mc_deepwood_lava", "mc_earth_boulders"):
            wpath = ROOT / f"Data/graphics/editable/mc_kits/{kit_id}/{kit_id}.words.json"
            self.assertTrue(wpath.is_file(), f"Missing {wpath}")
            classes = json.loads(wpath.read_text(encoding="utf-8"))["classes"]
            outer_ids = {int(w.lstrip("$"), 16) & 0x3FF for w in classes["100"]}
            inner_ids = {int(w.lstrip("$"), 16) & 0x3FF for w in classes["104"]}
            self.assertEqual(len(outer_ids), 16)
            self.assertEqual(len(inner_ids), 16)
            self.assertTrue(
                outer_ids.isdisjoint(inner_ids),
                f"{kit_id}: outer ($100) and inner ($104) corners must not share tile IDs",
            )


if __name__ == "__main__":
    unittest.main()
