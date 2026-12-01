#!/usr/bin/env python3
"""Aether Spire (D8) Q-OOS-03 coexistence, Slot-1 Sandstone, and isolation tests."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts/Generate"))
import sheet_codec  # noqa: E402

SKY_ASM = (ROOT / "Dungeons/sky_room_sky.asm").read_text(encoding="utf-8")
SKY_DATA = (ROOT / "Dungeons/sky_room_sky_data.asm").read_text(encoding="utf-8")
ABYSS_ASM = (ROOT / "Dungeons/abyss_gbc_interiors.asm").read_text(encoding="utf-8")

D8_ROOMS = {0x90, 0x91, 0x92, 0x93, 0x94, 0x95, 0x96, 0xA0, 0xA6, 0xA7, 0xB0}
WIND_TRIBE_TEMPLE_ROOMS = {0xF7}
SANDSTONE_ROOMS = WIND_TRIBE_TEMPLE_ROOMS
MARBLE_SPIRE_ROOMS = D8_ROOMS
PROTECTED_NON_D8 = {0x8C, 0x9C, 0xCA, 0x69, 0x77, 0x78, 0x79, 0x87, 0x88, 0x89, 0x73, 0x74, 0x75, 0x76}
SLOT4_USED_0E_LOCALS = {0x06, 0x07, 0x08, 0x0C, 0x16, 0x17, 0x18, 0x20, 0x21, 0x26, 0x27, 0x28, 0x2C, 0x30, 0x31, 0x38, 0x3C}
MIRROR_LIGHT_0E_LOCALS = {0x32, 0x33, 0x34, 0x35, 0x36, 0x37, 0x39, 0x3A, 0x3B, 0x3D}
SLOT4_CLOUD_LOCALS = (
    set(range(0x00, 0x06))
    | set(range(0x09, 0x0C))
    | set(range(0x0D, 0x16))
    | set(range(0x19, 0x20))
)
PIPE_TILES = (
    set(range(0x00, 0x0E))
    | set(range(0x10, 0x1E))
    | {0x20, 0x21, 0x24, 0x25, 0x26, 0x27}
)


class AetherSpireQOOSSheetTests(unittest.TestCase):
    def test_slot4_cloud_locals_avoid_all_used_0e_tiles(self):
        self.assertEqual(len(SLOT4_CLOUD_LOCALS), 25)
        self.assertEqual(SLOT4_CLOUD_LOCALS & SLOT4_USED_0E_LOCALS, set())
        self.assertEqual(SLOT4_CLOUD_LOCALS & MIRROR_LIGHT_0E_LOCALS, set())
        rows = [
            (int(m.group(1), 16), int(m.group(2), 16))
            for line in SKY_DATA.splitlines()
            if (m := re.search(r"dw\s+\$([0-9A-Fa-f]+)\s*:\s*db\s+\$([0-9A-Fa-f]+)", line))
        ]
        self.assertEqual(len(rows), 370)
        used_locals = {tb & 0x3F for _, tb in rows}
        self.assertTrue(used_locals.issubset(SLOT4_CLOUD_LOCALS), sorted(used_locals - SLOT4_CLOUD_LOCALS))
        self.assertEqual(used_locals & SLOT4_USED_0E_LOCALS, set())
        self.assertEqual(used_locals & MIRROR_LIGHT_0E_LOCALS, set())

    def test_secondary_group0a_slots_and_bank33_guards(self):
        self.assertRegex(SKY_ASM, r"org \$00DDC0[^\n]*\n\s*db \$EB")
        self.assertRegex(SKY_ASM, r"org \$00DDC2[^\n]*\n\s*db \$ED")
        self.assertIn("assert pc() <= $33F860", SKY_ASM)
        self.assertIn("org $33F980", SKY_ASM)
        self.assertIn("JSL SkyRoom_BlankOrPipe", SKY_ASM)
        self.assertIn("CMP.w #$1D00 : BNE ..skip", SKY_ASM)

    def test_slot6_pipes_sheet_has_zero_matte_index7_and_valid_3bpp(self):
        path = ROOT / "Data/graphics/sky_tower/sky_slot6_pipes_ED.txt"
        grid = sheet_codec.text_to_grid(path.read_text(encoding="utf-8"))
        self.assertEqual((len(grid), len(grid[0])), (32, 128))
        for tid in PIPE_TILES:
            tx, ty = (tid % 16) * 8, (tid // 16) * 8
            vals = {grid[ty + dy][tx + dx] for dy in range(8) for dx in range(8)}
            self.assertNotIn(7, vals, f"Pipe tile ${tid:02X} still has unmatted index 7")

    def test_editable_png_masters_roundtrip_check(self):
        res = subprocess.run(
            [sys.executable, str(ROOT / "Scripts/Generate/build_aether_spire_sheets.py"), "--from-png", "--check"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, res.stderr or res.stdout)


class AetherSpireOOSGRegistrationTests(unittest.TestCase):
    @staticmethod
    def _global_id(entry: dict) -> int:
        if "global_sheet" in entry:
            return int(str(entry["global_sheet"]), 0)
        return int(str(entry["sprite_sheet"]), 16) + 0x73

    def test_world3_sheets_registered_after_world2_for_z3ed_parity(self):
        doc = json.loads((ROOT / "Data/graphics/source_sprite_sheets.json").read_text(encoding="utf-8"))
        sheets = doc["sheets"]
        for gid in (0xEB, 0xEC, 0xED, 0xEE, 0xEF, 0xF0, 0xF1):
            matches = [
                (i, e) for i, e in enumerate(sheets)
                if self._global_id(e) == gid
            ]
            w2 = [i for i, e in matches if 2 in e.get("worlds", [])]
            w3 = [i for i, e in matches if 3 in e.get("worlds", [])]
            self.assertTrue(w3, f"Missing World-3 entry for global sheet ${gid:02X}")
            if w2:
                self.assertGreater(
                    w3[0], w2[0],
                    f"World-3 ${gid:02X} must appear after World-2 ${gid:02X} so z3ed native export stays World-2",
                )
            entry = sheets[w3[0]]
            self.assertEqual(entry.get("worlds"), [3])
            self.assertEqual(entry.get("flag"), "ENABLE_SKY_ROOM_SKY")


class AetherSpireWallProfileIsolationTests(unittest.TestCase):
    def test_d8_marble_and_wind_tribe_sandstone_strict_subtheme_split(self):
        cfg = json.loads((ROOT / "Dungeons/Data/wall_profiles/wall_profiles.json").read_text(encoding="utf-8"))
        # Wind Tribe Temple ($00F7) keeps warm golden sandstone ($86, World-3 $EC)
        sand_rooms = {
            int(r, 16)
            for g in cfg["groups"]
            if g.get("profile") == "d8_aether_sandstone"
            for r in g.get("rooms", [])
        }
        self.assertEqual(sand_rooms, SANDSTONE_ROOMS)
        self.assertEqual(sand_rooms & PROTECTED_NON_D8, set())

        # D8 Aether Spire (11 rooms) uses dedicated Celestial Marble + Doors kit ($88, World-3 $EE-$F1)
        marble_profs = [p for p in cfg["profiles"] if p["name"] == "d8_spire_marble"]
        self.assertEqual(len(marble_profs), 1)
        self.assertEqual(marble_profs[0]["kit"], "d8_spire_marble")
        marble_rooms = {
            int(r, 16)
            for g in cfg["groups"]
            if g.get("profile") == "d8_spire_marble"
            for r in g.get("rooms", [])
        }
        self.assertEqual(marble_rooms, MARBLE_SPIRE_ROOMS)
        self.assertEqual(marble_rooms & PROTECTED_NON_D8, set())
        self.assertEqual(marble_rooms & sand_rooms, set())

    def test_d8_spire_marble_kit_remaps_palettes_and_zero_black_holes(self):
        kit = json.loads((ROOT / "Dungeons/Data/kits/d8_spire_marble.kit.json").read_text(encoding="utf-8"))
        self.assertEqual(int(kit["sync_style"], 16), 0x88)
        self.assertIsNone(kit["private_row"])
        self.assertEqual(kit["stream_bank"], "0x70")
        remaps = {(rm["slot"], rm["remap_from"], rm["oosg_sheet"], rm["world"]) for rm in kit["oosg_remaps"]}
        self.assertEqual(
            remaps,
            {
                (1, "0x01", "0xEF", 3),
                (5, "0x22", "0xF1", 3),
            },
        )
        # In game Slot 2 is $E8/$15 (main blockset $08). A ($88,$E8/$15)->$F0 sync remap is
        # matched before WallSel_SyncStreamTable and would hide every kit Slot-2 door cell, so
        # $F0 is the base of the Slot-2 stream instead. The native fancy exit's $088/$089
        # are never packed, so they stay $F0 art and 090 keeps master's ornate exit.
        f0 = sheet_codec.text_to_grid((ROOT / "Data/graphics/sky_tower/spire_slot2_lintels_F0.txt").read_text(encoding="utf-8"))
        s2 = sheet_codec.text_to_grid((ROOT / "Dungeons/Data/kits/d8_spire_marble.slot2.txt").read_text(encoding="utf-8"))
        for tid in (0x08, 0x09):
            tx, ty = (tid % 16) * 8, (tid // 16) * 8
            cells = [(ty + dy, tx + dx) for dy in range(8) for dx in range(8)]
            self.assertEqual([s2[y][x] for y, x in cells], [f0[y][x] for y, x in cells], f"slot 2 ${0x80 + tid:03X} is not $F0 art")
        self.assertIsNone(kit["door_frames"].get("grand_exit_s"))
        # Wave 2A streams Slot 0 (DFR1 doors/stairs) and Slot 2 (4-tile wall corners/ledges/doors) in Bank $70
        self.assertEqual(
            [(s["slot"], s["remap_from"]) for s in kit["sheets"]],
            [(0, "0x00"), (2, "0x11")],
        )
        self.assertTrue(kit.get("door_frames"))
        # Verify Row 5 LO golden pipes & Row 7 LO rolling clouds stay preserved in expanded_palette
        splices = {sp["first"]: sp["words"] for sp in kit["expanded_palette"]["splices"]}
        self.assertEqual(splices[45], ["$0864", "$0CEB", "$1171", "$1A17", "$2ABB", "$3F3E", "$5BBF"])
        self.assertEqual(splices[75], ["$7EAF", "$7FD3", "$7FF7"])
        # Verify Slot-1 marble walls + Wave 2A Slot-3 corners/ledges/lips have valid collision
        self.assertEqual(len(kit["tile_types"]), 68)
        for ch, tt in kit["tile_types"].items():
            self.assertIn(int(tt, 16), {0x00, 0x01, 0x28, 0x2A}, f"Unexpected tile_type {tt} on ${ch}")
        # Verify zero color-0 black holes on key OOSG door/surround/wall tiles in $EF/$F0/$F1
        check_cells = {
            "Data/graphics/sky_tower/spire_slot1_walls_EF.txt": list(range(0x00, 50)),
            "Data/graphics/sky_tower/spire_slot2_lintels_F0.txt": [0x02, 0x03, 0x04, 0x05, 0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x0E, 0x0F, 0x12, 0x13, 0x18, 0x19, 0x24, 0x25, 0x3C, 0x3D, 0x3E, 0x3F],
            "Data/graphics/sky_tower/spire_slot5_surrounds_F1.txt": [0x00, 0x01, 0x10, 0x11, 0x20, 0x21, 0x30, 0x31, 0x0C, 0x0D, 0x0F, 0x1C, 0x1D, 0x1F, 0x2C, 0x2D, 0x2F, 0x3C, 0x3D, 0x3F],
        }
        for rel, tids in check_cells.items():
            grid = sheet_codec.text_to_grid((ROOT / rel).read_text(encoding="utf-8"))
            for tid in tids:
                tx, ty = (tid % 16) * 8, (tid // 16) * 8
                vals = {grid[ty + dy][tx + dx] for dy in range(8) for dx in range(8)}
                self.assertNotIn(0, vals, f"BG1 color-0 black hole in {rel} tile ${tid:02X}")

    def test_d8_spire_marble_editable_pngs_match_txt_roundtrip(self):
        from PIL import Image
        edit_dir = ROOT / "Data/graphics/editable/mc_kits/d8_spire_marble"
        pairs = [
            ("d8_spire_slot0_doors_EE", "Data/graphics/sky_tower/spire_slot0_doors_EE.txt"),
            ("d8_spire_slot1_walls_EF", "Data/graphics/sky_tower/spire_slot1_walls_EF.txt"),
            ("d8_spire_slot2_lintels_F0", "Data/graphics/sky_tower/spire_slot2_lintels_F0.txt"),
            ("d8_spire_slot5_surrounds_F1", "Data/graphics/sky_tower/spire_slot5_surrounds_F1.txt"),
        ]
        for stem, txt_rel in pairs:
            png_p = edit_dir / f"{stem}.png"
            self.assertTrue(png_p.is_file(), f"Missing {png_p}")
            self.assertTrue((edit_dir / f"{stem}.4bpp").is_file())
            self.assertTrue((edit_dir / f"{stem}.pal").is_file())
            im = Image.open(png_p)
            self.assertEqual((im.mode, im.size), ("P", (128, 40)))
            px = im.load()
            png_grid = [[int(px[x, y]) for x in range(128)] for y in range(32)]
            txt_grid = sheet_codec.text_to_grid((ROOT / txt_rel).read_text(encoding="utf-8"))
            self.assertEqual(png_grid, txt_grid, f"PNG/TXT drift on {stem}")

    def test_kit_uses_oosg_world3_ec_and_sync_style_86(self):
        kit = json.loads((ROOT / "Dungeons/Data/kits/d8_aether_sandstone.kit.json").read_text(encoding="utf-8"))
        self.assertEqual(int(kit["sync_style"], 16), 0x86)
        self.assertIsNone(kit["private_row"])
        self.assertEqual(kit["stream_bank"], "0x70")
        self.assertEqual(len(kit["oosg_remaps"]), 1)
        rm = kit["oosg_remaps"][0]
        self.assertEqual((rm["slot"], rm["remap_from"], rm["oosg_sheet"], rm["world"]), (1, "0x01", "0xEC", 3))
        self.assertEqual(rm["source"], "Data/graphics/sky_tower/sky_slot1_sandstone_EC.txt")
        self.assertEqual([(s["slot"], s["remap_from"]) for s in kit["sheets"]], [(0, "0x00"), (2, "0x11")])
        self.assertTrue(kit.get("door_frames"))
        self.assertEqual(len(kit["tile_types"]), 69)
        # Every custom Slot-1/Slot-2 sandstone wall rim / lower ledge / walkable lip must have valid collision
        for ch, tt in kit["tile_types"].items():
            self.assertIn(int(tt, 16), {0x00, 0x01, 0x28, 0x2A}, f"Unexpected tile_type {tt} on ${ch}")

    def test_abyss_sync_style_refreshes_wallsel_tile_attr(self):
        sync_body = ABYSS_ASM.split("AbyssGbc_SyncStyle:", 1)[1].split("AbyssGbc_DoorTrans:", 1)[0]
        self.assertIn("JSL WallSel_LoadTileAttr", sync_body)


class SkyRoomPipeBackingTests(unittest.TestCase):
    def test_open_sky_pipe_gets_clouds_and_floor_pipe_preserves_floor(self):
        from Tests import test_sky_room_sky_fixes as sky_mod

        bg2 = [0x10EC] * 0x1000  # fill room with pebble floor ($10EC)
        # Open sky pit around (6,16) -> pipe mouth corner (6,16) over sky
        sky_cell = 16 * 64 + 6
        bg2[15 * 64 + 6] = sky_mod.PIT
        bg2[sky_cell] = 0x15A1  # Slot-6 pipe mouth corner ($1A1, pal 5)

        # Floor-seated pipe corner at (50,13) with floor at (48,13) = $10FC
        floor_pipe_cell = 13 * 64 + 50
        bg2[13 * 64 + 48] = 0x10FC
        bg2[floor_pipe_cell] = 0x15A4  # Slot-6 pipe mouth corner ($1A4, pal 5)
        # Ensure cell sits under a cloud entry by testing a known cloud coordinate too
        cloud_off, _ = sky_mod.CLOUDS[0]
        cloud_cell = cloud_off >> 1
        bg2[cloud_cell] = 0x15A4
        if cloud_cell >= 2:
            bg2[cloud_cell - 2] = 0x10FD

        bg1 = sky_mod.fill_bg1(bg2)
        # Open-sky pipe corner gets PLAIN_SKY or a Slot-4 cloud tile ($100..$11F)
        self.assertTrue(0x0100 <= (bg1[sky_cell] & 0x03FF) <= 0x011F, hex(bg1[sky_cell]))
        # Floor-seated pipe corner copies exact-parity floor word ($10FC)
        self.assertEqual(bg1[floor_pipe_cell], 0x10FC)
        # Floor-seated pipe at cloud coordinate is NOT overwritten by Pass 2 cloud stamp
        if cloud_cell >= 2:
            self.assertEqual(bg1[cloud_cell], 0x10FD)


if __name__ == "__main__":
    unittest.main()
