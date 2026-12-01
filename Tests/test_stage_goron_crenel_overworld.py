#!/usr/bin/env python3
"""Unit tests for Mt. Crenel 3BPP art pack & Goron Overworld Pass 4 staging."""
from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import unittest

REPO = Path(__file__).resolve().parents[1]
for _rel in ("Scripts/Proposals", "Scripts/Generate", "Scripts/Build", "Scripts/Tools"):
    _p = str(REPO / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import build_mt_crenel_ow_art as mc_art  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import scene_intent_common as sic  # noqa: E402
import sheet_table  # noqa: E402
import stage_goron_crenel_overworld_20261122 as st  # noqa: E402


class TestGoronCrenelOverworldStaging(unittest.TestCase):
    def test_refuses_protected_write_targets(self) -> None:
        for bad in (
            Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/out"),
            REPO / "Roms" / "out",
            REPO / "DevBuilds" / "out",
            REPO / "Scripts" / "tmp_out",
        ):
            with self.assertRaises(RuntimeError):
                st.validate_safe_write_target(bad)

    def test_rock_meat_spots_and_shrine_entrances_distinct_and_in_bounds(self) -> None:
        for spots in (st.ROCK_MEAT_SPOTS_V1, st.ROCK_MEAT_SPOTS_V2):
            self.assertEqual(len(spots), 5)
            coords = [(s["x"], s["y"]) for s in spots]
            self.assertEqual(len(set(coords)), 5)
            for x, y in coords:
                self.assertTrue(0 <= x < 64 and 0 <= y < 64)
            # Every Rock Meat spot sits in a distinct region (covers all 4 quadrants)
            quads = {(s["x"] // 32, s["y"] // 32) for s in spots}
            self.assertEqual(quads, {(0, 0), (1, 0), (0, 1), (1, 1)})

        # Protected Shrine of Power W->E and B1/F1 elevation order
        b0_map = {label.split()[0]: (x, y) for label, x, y in st.PROTECTED_ENTRANCES_B0}
        self.assertEqual(b0_map["0x0B"], (7, 17))
        self.assertEqual(b0_map["0x09"], (21, 21))
        self.assertEqual(b0_map["0x05"], (29, 4))
        self.assertEqual(b0_map["0x03"], (32, 4))
        self.assertLess(b0_map["0x0B"][0], b0_map["0x09"][0])
        self.assertLess(b0_map["0x09"][0], b0_map["0x05"][0])
        self.assertLess(b0_map["0x05"][0], b0_map["0x03"][0])
        # F1 arches strictly higher (smaller y) than B1 main/west entrances
        self.assertLess(b0_map["0x05"][1], b0_map["0x0B"][1])
        self.assertLess(b0_map["0x03"][1], b0_map["0x09"][1])

    def test_mosaic_rules_cover_all_eight_biome_boundaries(self) -> None:
        expected = {
            0x2E: 0x04,
            0x2F: 0x04,
            0x35: 0x01,
            0x36: 0x0A,
            0x37: 0x08,
            0x3D: 0x01,
            0x3E: 0x02,
            0xA8: 0x04,
            0xA9: 0x04,
            0xB0: 0x09,
            0xB1: 0x09,
            0xB2: 0x02,
            0xB9: 0x01,
            0xBA: 0x02,
        }
        self.assertEqual({k: v[0] for k, v in st.MOSAIC_STAGE_RULES.items()}, expected)

    def test_npc_clearings_do_not_collide_with_rock_meat(self) -> None:
        b0_npcs = {(n["x"], n["y"]) for n in st.GORON_NPC_CLEARINGS["0xB0"]}
        for spots in (st.ROCK_MEAT_SPOTS_V1, st.ROCK_MEAT_SPOTS_V2):
            rm = {(s["x"], s["y"]) for s in spots}
            self.assertEqual(b0_npcs & rm, set())
        lw_npcs = {(n["x"], n["y"]) for n in st.GORON_NPC_CLEARINGS["0x36"]}
        self.assertIn((19, 35), lw_npcs)  # Mine Foreman
        self.assertIn((47, 44), lw_npcs)  # Garo Watchman

    def test_mt_crenel_canonical_3bpp_art_and_tile16_contract(self) -> None:
        chars = mc_art.load_canonical_chars()
        total = 0
        for sh_id, slots in mc_art.SHEET_CHAR_SLOTS.items():
            self.assertIn(sh_id, chars)
            for cname in slots:
                rows = chars[sh_id][cname]
                self.assertEqual(len(rows), 8)
                for r in rows:
                    self.assertEqual(len(r), 8)
                    self.assertTrue(all(ch in "01234567" for ch in r))
                total += 1
        self.assertEqual(total, 43)

        # Pass 4 Sheet $F9: 54 deterministic 3BPP chars (total 97!), never colliding with 6 preserved bridge chars!
        self.assertIn(0xF9, chars)
        f9_total = 0
        f9_slots_used: set[int] = set()
        for cname, (slot, _tt) in mc_art.GF9_CHAR_SLOTS.items():
            rows = chars[0xF9][cname]
            self.assertEqual(len(rows), 8)
            for r in rows:
                self.assertEqual(len(r), 8)
                self.assertTrue(all(ch in "01234567" for ch in r))
            self.assertNotIn(slot, mc_art.GF9_PRESERVED_CHARS)
            f9_slots_used.add(slot)
            f9_total += 1
        self.assertEqual(f9_total, 54)
        self.assertEqual(len(f9_slots_used), 54)
        self.assertEqual(total + f9_total, 97)

        # source_sprite_sheets.json binds Sheet $F9 across BOTH Worlds 0 (LW) and 2 (SW)!
        spec = json.loads(mc_art.SOURCE_SHEETS_JSON.read_text(encoding="utf-8"))
        f9_entries = [e for e in spec["sheets"] if e.get("global_sheet", "").upper() == "0XF9"]
        self.assertEqual(len(f9_entries), 1)
        self.assertEqual(f9_entries[0]["worlds"], [0, 2])

        # Pack window strictly inside ASM-unowned Bank $5C mid-window, avoiding Deku $2B & Banks $62/$63
        self.assertEqual(mc_art.PACK_PC_START, 0x2E4000)
        self.assertEqual(mc_art.PACK_PC_END, 0x2E7000)
        self.assertLessEqual(mc_art.PACK_PC_END, st.BANK_5C_DEKU_START_PC)
        self.assertEqual(len(mc_art.POLISHED_7L_WORDS), 8)
        self.assertEqual(
            mc_art.POLISHED_7L_WORDS,
            (0x194D, 0x0C65, 0x086F, 0x08FA, 0x16BF, 0x10CB, 0x0422, 0x1D71),
        )
        # Private Unified Mt. Crenel Biome Palette contract (disjoint from Graveyard 5/14, Sky 6-9/23-42, Korok 10/37-38!)
        self.assertEqual(mc_art.MT_CRENEL_MAIN_PAL_ID, 11)
        self.assertEqual(mc_art.MT_CRENEL_AUX1_PAL_ID, 43)
        self.assertEqual(mc_art.MT_CRENEL_AUX2_PAL_ID, 10)  # Crenel Steps untouched!
        self.assertEqual(mc_art.MT_CRENEL_AREA_PAL_ID, 0x03)
        self.assertEqual(mc_art.MT_CRENEL_CUSTOM_BG_WORD, 0x194D)
        # Row 6L (MainPal 11) and Row 4R (AuxPal 43) RGB-identical for seamless 2-char asymmetric MC vines!
        self.assertEqual(mc_art.MT_CRENEL_MAIN_PAL_8_WORDS[28:35], mc_art.MT_CRENEL_AUX_PAL_3_WORDS[14:21])

        # Pass 4 builds 78 deterministic Tile16 defs (37 Pass 2/3 + 41 Pass 4 Cave of Flames / Craggy Caves / Wolf Dig!)
        defs = mc_art.build_tile16_definitions()
        self.assertEqual(len(defs), 78)
        # Cave of Flames 6x5 portal grid + 3x2 side portals + 2x2 craggy caves + Wolf Dig spot all present!
        for row in mc_art.COF_PORTAL_GRID_6X5:
            for tid in row:
                self.assertIn(tid, defs)
        for tid in (0x0FF3, 0x0FF4, 0x0FF5, 0x0FF6, 0x0FF7, 0x0FF8,
                    mc_art.T16_MC_CRAG_CAVE_TL, mc_art.T16_MC_CRAG_CAVE_TR,
                    mc_art.T16_MC_CRAG_CAVE_BL, mc_art.T16_MC_CRAG_CAVE_BR,
                    mc_art.T16_WOLF_DIG_SPOT):
            self.assertIn(tid, defs)
        top_grass = defs[mc_art.T16_VINE_TOP_GRASS]
        top_rock = defs[mc_art.T16_VINE_TOP_ROCK]
        mid_vine = defs[mc_art.T16_VINE_MID]
        base_vine = defs[mc_art.T16_VINE_BASE]
        self.assertEqual((top_grass[0] >> 10) & 7, 6)
        self.assertEqual(top_grass[0] & 0x3FF, 0x08C)
        self.assertEqual((top_rock[0] >> 10) & 7, 4)
        self.assertEqual(top_rock[0] & 0x3FF, 0x10A)
        self.assertEqual(top_rock[1] & 0x3FF, 0x109)
        self.assertEqual(mid_vine[0] & 0x3FF, 0x09A)  # $3C[1A] native tt=0x22
        self.assertEqual(mid_vine[1] & 0x3FF, 0x16A)  # $32[2A] native tt=0x22
        self.assertEqual(base_vine[2] & 0x3FF, 0x08A)  # $3C[0A] grounded root left
        self.assertEqual(base_vine[3] & 0x3FF, 0x13F)  # $31[3F] grounded root right
        self.assertTrue(chars[0x3C]["vine_base_bl"][7].endswith("111"))
        self.assertTrue(chars[0x31]["vine_base_br"][7].startswith("1111"))
        # All 8 redefined lava shores point strictly into Sheet $96 (0x180..0x1BF) with Row 7L (pal=7)
        for tid in mc_art.REDEFINED_B0_LAVA_TILE16_IDS:
            for q in defs[tid]:
                self.assertTrue(0x180 <= (q & 0x3FF) < 0x1C0)
                self.assertEqual((q >> 10) & 7, 7)
        # No collision with @deku-village-npcs Tile16 range (0x9D9..0x9DE)
        self.assertEqual(set(defs.keys()) & set(range(0x9D9, 0x9DF)), set())

    def test_wolf_dig_asm_table_matches_staged_spots(self) -> None:
        wolf_asm = (REPO / "Masks/wolf_mask.asm").read_text(encoding="utf-8")
        # Hook at $1B:BDEF admitting Tile16 $0FF2 without touching Bank $2B or Core/sram.asm!
        self.assertIn("org $1BBDEF", wolf_asm)
        self.assertIn("JML WolfDig_CheckCustomTile", wolf_asm)
        self.assertIn("!WolfDig_CustomTile16   = $0FF2", wolf_asm)
        self.assertIn("CMP.w #!WolfDig_CustomTile16", wolf_asm)
        self.assertIn("WolfDig_CacheTable:", wolf_asm)
        self.assertEqual(len(st.WOLF_DIG_SPOTS), 4)
        # Verify every Pass 4 Wolf Dig spot in WOLF_DIG_SPOTS matches its exact ASM table row (pixel coords gx*16, gy*16)!
        for wd in st.WOLF_DIG_SPOTS:
            x_px = wd["gx"] * 16
            y_px = wd["gy"] * 16
            self.assertIn(f"db ${wd['parent']:02X} : dw ${x_px:04X}, ${y_px:04X}", wolf_asm)
            self.assertIn(f"${wd['item']:02X}", wolf_asm)

    def test_plan_edits_against_private_copy_if_present(self) -> None:
        base = Path(
            "/Users/scawful/src/hobby/oracle-of-secrets-scratch/"
            "super-swarm-20261122/goron-overworld/base_7338991e.sfc"
        )
        if not base.is_file():
            self.skipTest("Private base ROM copy not present in scratch")
        rom = base.read_bytes()
        for variant in ("v1", "v2"):
            plan = st.plan_edits(rom, variant)
            self.assertGreater(plan["sw_tile_edits"], 800)
            self.assertGreater(plan["lw_tile_edits"], 1500)
            b0 = plan["new_b0_grid"]
            # Zero vanilla wooden ladders or brown caves left on SW $B0/$B1/$B8/$B9
            wood_b0 = sum(1 for r in b0 for t in r if t in st.VANILLA_WOOD_LADDERS)
            self.assertEqual(wood_b0, 0)
            brown_b0 = sum(1 for r in b0 for t in r if t in st.VANILLA_BROWN_CAVES)
            self.assertEqual(brown_b0, 0)
            # Contains real Mt. Crenel terracotta cliffs, faceted steps, V2 vines, dotted climb wall,
            # sunken lava, Cave of Flames 6x5 portal & Wolf Dig soft-ash spot!
            flat_b0 = {t for r in b0 for t in r}
            for must_have in (
                mc_art.T16_MC_CLIFF_TOP, mc_art.T16_MC_CLIFF_FACE, mc_art.T16_MC_STEP_L,
                mc_art.T16_VINE_TOP_ROCK, mc_art.T16_VINE_MID, mc_art.T16_VINE_BASE,
                mc_art.T16_MC_CLIMB_MID, mc_art.T16_LAVA_N, mc_art.T16_LAVA_S,
                mc_art.T16_LAVA_W, mc_art.T16_LAVA_E,
                mc_art.T16_COF_R19_C4, mc_art.T16_WOLF_DIG_SPOT,
            ):
                self.assertIn(must_have, flat_b0)
            # Deku pass on $B1 y=0 lx=12..15 (gx=44..47) preserved as 0x9C1
            for gx in range(44, 48):
                self.assertEqual(b0[0][gx], 0x9C1)

    def test_staged_and_compiled_p4_roms_bit_identity_if_present(self) -> None:
        scratch = Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/super-swarm-20261122/goron-overworld")
        base_p = scratch / "base_7338991e.sfc"
        s_v1 = scratch / "staged_p4/staged_goron_crenel_v1.sfc"
        c_v1 = scratch / "compiled_p4/compiled_v1.sfc"
        if not (base_p.is_file() and s_v1.is_file() and c_v1.is_file()):
            self.skipTest("Pass 4 staged/compiled scratch ROMs not present")

        bb, sb, cb = base_p.read_bytes(), s_v1.read_bytes(), c_v1.read_bytes()
        # RETRO I: Bank $62, Bank $63 & Bank $5C Deku tail 0 B diff in staged ROM
        self.assertEqual(sb[st.BANK_62_START_PC:st.BANK_62_END_PC], bb[st.BANK_62_START_PC:st.BANK_62_END_PC])
        self.assertEqual(sb[st.BANK_63_START_PC:st.BANK_63_END_PC], bb[st.BANK_63_START_PC:st.BANK_63_END_PC])
        self.assertEqual(sb[st.BANK_5C_DEKU_START_PC:st.BANK_5C_DEKU_END_PC], bb[st.BANK_5C_DEKU_START_PC:st.BANK_5C_DEKU_END_PC])
        # Zero PC_TILETYPE & Graveyard palette mutations!
        self.assertEqual(sb[0x071459:0x071659], bb[0x071459:0x071659])
        self.assertEqual(cb[sic.PC_OW_MAIN_PAL + 5 * 70 : sic.PC_OW_MAIN_PAL + 6 * 70], bb[sic.PC_OW_MAIN_PAL + 5 * 70 : sic.PC_OW_MAIN_PAL + 6 * 70])
        self.assertEqual(cb[sic.PC_OW_AUX_PAL + 14 * 42 : sic.PC_OW_AUX_PAL + 15 * 42], bb[sic.PC_OW_AUX_PAL + 14 * 42 : sic.PC_OW_AUX_PAL + 15 * 42])
        self.assertEqual(cb[sic.PC_PAL_GROUP + 0x0C * 4 : sic.PC_PAL_GROUP + 0x0D * 4], bb[sic.PC_PAL_GROUP + 0x0C * 4 : sic.PC_PAL_GROUP + 0x0D * 4])

        # Compiled Rev 5 100% bit-identity for Bank $5C pack window, Sheets $31/$32/$3C/$96,
        # MainPal 11 (0x22F55E), AuxPal 43 (0x22FCC6), AreaPal 0x03, LW $36-$3F Slot 3=$F9, MosaicTable & Row 7L!
        self.assertEqual(sb[mc_art.PACK_PC_START:mc_art.PACK_PC_END], cb[mc_art.PACK_PC_START:mc_art.PACK_PC_END])
        mp8_pc = mc_art.PC_EXT_MAIN_PAL + (mc_art.MT_CRENEL_MAIN_PAL_ID - 6) * 70
        aux32_pc = mc_art.PC_EXT_AUX_PAL + (mc_art.MT_CRENEL_AUX1_PAL_ID - 20) * 42
        self.assertEqual(sb[mp8_pc : mp8_pc + 70], cb[mp8_pc : mp8_pc + 70])
        self.assertEqual(sb[aux32_pc : aux32_pc + 42], cb[aux32_pc : aux32_pc + 42])
        self.assertEqual(struct.unpack_from("<35H", cb, mp8_pc), mc_art.MT_CRENEL_MAIN_PAL_8_WORDS)
        self.assertEqual(struct.unpack_from("<21H", cb, aux32_pc), mc_art.MT_CRENEL_AUX_PAL_3_WORDS)

        for sh_id in (0x31, 0x32, 0x3C, 0x96):
            ps, pc = sheet_table.ptr(sb, sh_id), sheet_table.ptr(cb, sh_id)
            self.assertEqual(ps, pc)
            self.assertTrue(mc_art.PACK_PC_START <= sheet_table.pc(ps) < mc_art.PACK_PC_END)
            self.assertEqual(sheet_table.decomp(sb, ps)[0], sheet_table.decomp(cb, pc)[0])

        # Pass 4 OOSG v1 header ($0F:FED0 = PC 0x07FED0) + planar tables ($5D:FC00 = PC 0x2EFC00)
        # bind Sheet $F9 (index 0x1A) across BOTH World 0 (+0x00) & World 2 (+0x40) in Bank $C7!
        self.assertEqual(cb[0x07FED0:0x07FED4], b"OOSG")
        f9_w0 = (cb[0x2EFC1A] << 16) | (cb[0x2EFC9A] << 8) | cb[0x2EFD1A]
        f9_w2 = (cb[0x2EFC5A] << 16) | (cb[0x2EFCDA] << 8) | cb[0x2EFD5A]
        self.assertEqual(f9_w0, f9_w2)
        self.assertEqual((f9_w0 >> 16) & 0x7F, 0x47)  # Bank $C7 ($47)

        # Pass 4 Wolf Dig $1B:BDEF hook compiled into Bank $38 (JML $38:xxxx or $B8:xxxx)
        self.assertEqual(cb[0x0DBDEF], 0x5C)  # JML opcode
        self.assertEqual(cb[0x0DBDF2] & 0x7F, 0x38)

        # Row 7L + unified MainPal 11 / AuxPal 43 sync applies ONLY to $B0/$B1/$B8/$B9 in entries[411]
        _, _, eb = lnl.read_native_directory(bb, experimental_page_tile16=True)
        _, _, ec = lnl.read_native_directory(cb, experimental_page_tile16=True)
        for area in (0xB0, 0xB1, 0xB8, 0xB9):
            pc_cgram = lnl.pc(ec[411][0]) + (area - 0x80) * 256
            self.assertEqual(struct.unpack_from("<8H", cb, pc_cgram + 7 * 32), mc_art.POLISHED_7L_WORDS)
            self.assertEqual(struct.unpack_from("<7H", cb, pc_cgram + (2 * 16 + 1) * 2), mc_art.MT_CRENEL_MAIN_PAL_8_WORDS[0:7])
        for untouched in (0xA6, 0xA8, 0xA9, 0xB2):
            pb = lnl.pc(eb[411][0]) + (untouched - 0x80) * 256
            pc = lnl.pc(ec[411][0]) + (untouched - 0x80) * 256
            self.assertEqual(bb[pb : pb + 256], cb[pc : pc + 256])

        # LW $36/$37/$3E/$3F Slot 3 == 0xF9 preserved through Asar!
        gfx_r5 = lnl.pc(ec[6][0])
        for area in mc_art.LW_MT_CRENEL_AREAS:
            self.assertEqual(cb[sic.PC_ZS_TILE_GFX_ARR + area * 8 + 3], 0xF9)
            self.assertEqual(cb[gfx_r5 + area * 8 + 3], 0xF9)

        # Full 14-map boundary MosaicTable preserved through Asar!
        mos_r5 = lnl.pc(ec[3][0])
        for mid, (mask, _note) in st.MOSAIC_STAGE_RULES.items():
            self.assertEqual(cb[mos_r5 + mid] & mask, mask)
            if mid < 0xA0:
                self.assertEqual(cb[0x140200 + mid] & mask, mask)


if __name__ == "__main__":
    unittest.main()
