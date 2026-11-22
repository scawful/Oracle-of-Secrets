#!/usr/bin/env python3
"""Unit tests for Mt. Crenel 3BPP art pack & Goron Overworld Pass 2 staging."""
from __future__ import annotations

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

    def test_mosaic_rules_match_lane_a_canyon_seams(self) -> None:
        self.assertEqual(st.MOSAIC_STAGE_RULES[0x35][0], 0x01)
        self.assertEqual(st.MOSAIC_STAGE_RULES[0x36][0], 0x02)
        self.assertEqual(st.MOSAIC_STAGE_RULES[0x3D][0], 0x01)
        self.assertEqual(st.MOSAIC_STAGE_RULES[0x3E][0], 0x02)

    def test_npc_clearings_do_not_collide_with_rock_meat(self) -> None:
        b0_npcs = {(n["x"], n["y"]) for n in st.GORON_NPC_CLEARINGS["0xB0"]}
        for spots in (st.ROCK_MEAT_SPOTS_V1, st.ROCK_MEAT_SPOTS_V2):
            rm = {(s["x"], s["y"]) for s in spots}
            self.assertEqual(b0_npcs & rm, set())
        lw_npcs = {(n["x"], n["y"]) for n in st.GORON_NPC_CLEARINGS["0x36"]}
        self.assertIn((16, 34), lw_npcs)  # Mine Foreman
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

        # Pack window strictly inside ASM-unowned Bank $5C mid-window, avoiding Deku $2B & Banks $62/$63
        self.assertEqual(mc_art.PACK_PC_START, 0x2E4000)
        self.assertEqual(mc_art.PACK_PC_END, 0x2E7000)
        self.assertLessEqual(mc_art.PACK_PC_END, st.BANK_5C_DEKU_START_PC)
        self.assertEqual(len(mc_art.POLISHED_7L_WORDS), 8)
        self.assertEqual(
            mc_art.POLISHED_7L_WORDS,
            (0x2669, 0x0C65, 0x086F, 0x08FA, 0x16BF, 0x10CB, 0x0422, 0x1D71),
        )

        # V2 Dual-Exit Vines: Top A uses grass rim (pal=6, Sheet $3C); Top B uses bare rock rim (pal=4, Sheet $31)
        defs = mc_art.build_tile16_definitions()
        self.assertEqual(len(defs), 37)
        top_grass = defs[mc_art.T16_VINE_TOP_GRASS]
        top_rock = defs[mc_art.T16_VINE_TOP_ROCK]
        self.assertEqual((top_grass[0] >> 10) & 7, 6)
        self.assertEqual(top_grass[0] & 0x3FF, 0x08C)
        self.assertEqual((top_rock[0] >> 10) & 7, 4)
        self.assertEqual(top_rock[0] & 0x3FF, 0x10A)
        # All 8 redefined lava shores point strictly into Sheet $96 (0x180..0x1BF) with Row 7L (pal=7)
        for tid in mc_art.REDEFINED_B0_LAVA_TILE16_IDS:
            for q in defs[tid]:
                self.assertTrue(0x180 <= (q & 0x3FF) < 0x1C0)
                self.assertEqual((q >> 10) & 7, 7)
        # No collision with @deku-village-npcs Tile16 range (0x9D9..0x9DE)
        self.assertEqual(set(defs.keys()) & set(range(0x9D9, 0x9DF)), set())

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
            # Zero vanilla wooden ladders left on SW $B0/$B1/$B8/$B9
            wood_b0 = sum(1 for r in b0 for t in r if t in st.VANILLA_WOOD_LADDERS)
            self.assertEqual(wood_b0, 0)
            # Contains real Mt. Crenel terracotta cliffs, faceted steps, V2 vines, dotted climb wall & sunken lava
            flat_b0 = {t for r in b0 for t in r}
            for must_have in (
                mc_art.T16_MC_CLIFF_TOP, mc_art.T16_MC_CLIFF_FACE, mc_art.T16_MC_STEP_L,
                mc_art.T16_VINE_TOP_ROCK, mc_art.T16_VINE_MID, mc_art.T16_VINE_BASE,
                mc_art.T16_MC_CLIMB_MID, mc_art.T16_LAVA_N, mc_art.T16_LAVA_S,
                mc_art.T16_LAVA_W, mc_art.T16_LAVA_E,
            ):
                self.assertIn(must_have, flat_b0)
            # Deku pass on $B1 y=0 lx=12..15 (gx=44..47) preserved as 0x9C1
            for gx in range(44, 48):
                self.assertEqual(b0[0][gx], 0x9C1)

    def test_staged_and_compiled_p2_roms_bit_identity_if_present(self) -> None:
        scratch = Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/super-swarm-20261122/goron-overworld")
        base_p = scratch / "base_7338991e.sfc"
        s_v1 = scratch / "staged_p2/staged_goron_crenel_v1.sfc"
        c_v1 = scratch / "compiled_p2/compiled_v1.sfc"
        if not (base_p.is_file() and s_v1.is_file() and c_v1.is_file()):
            self.skipTest("Pass 2 staged/compiled scratch ROMs not present")

        bb, sb, cb = base_p.read_bytes(), s_v1.read_bytes(), c_v1.read_bytes()
        # RETRO I: Bank $62, Bank $63 & Bank $5C Deku tail 0 B diff in staged ROM
        self.assertEqual(sb[st.BANK_62_START_PC:st.BANK_62_END_PC], bb[st.BANK_62_START_PC:st.BANK_62_END_PC])
        self.assertEqual(sb[st.BANK_63_START_PC:st.BANK_63_END_PC], bb[st.BANK_63_START_PC:st.BANK_63_END_PC])
        self.assertEqual(sb[st.BANK_5C_DEKU_START_PC:st.BANK_5C_DEKU_END_PC], bb[st.BANK_5C_DEKU_START_PC:st.BANK_5C_DEKU_END_PC])
        # Zero PC_TILETYPE mutations!
        self.assertEqual(sb[0x071459:0x071659], bb[0x071459:0x071659])

        # Compiled Rev 5 bit-identity for Bank $5C pack window, Sheets $31/$32/$3C/$96, 37 Tile16s & Row 7L
        self.assertEqual(sb[mc_art.PACK_PC_START:mc_art.PACK_PC_END], cb[mc_art.PACK_PC_START:mc_art.PACK_PC_END])
        for sh_id in (0x31, 0x32, 0x3C, 0x96):
            ps, pc = sheet_table.ptr(sb, sh_id), sheet_table.ptr(cb, sh_id)
            self.assertEqual(ps, pc)
            self.assertTrue(mc_art.PACK_PC_START <= sheet_table.pc(ps) < mc_art.PACK_PC_END)
            self.assertEqual(sheet_table.decomp(sb, ps)[0], sheet_table.decomp(cb, pc)[0])

        # Row 7L polish applies ONLY to $B0/$B1/$B8/$B9 in entries[411] (leaves $A6/$A8/$A9/$B2 untouched!)
        _, _, eb = lnl.read_native_directory(bb, experimental_page_tile16=True)
        _, _, ec = lnl.read_native_directory(cb, experimental_page_tile16=True)
        for area in (0xB0, 0xB1, 0xB8, 0xB9):
            pc_7l = lnl.pc(ec[411][0]) + (area - 0x80) * 256 + 7 * 32
            words = struct.unpack_from("<8H", cb, pc_7l)
            self.assertEqual(words, mc_art.POLISHED_7L_WORDS)
        for untouched in (0xA6, 0xA8, 0xA9, 0xB2):
            pb = lnl.pc(eb[411][0]) + (untouched - 0x80) * 256 + 7 * 32
            pc = lnl.pc(ec[411][0]) + (untouched - 0x80) * 256 + 7 * 32
            self.assertEqual(bb[pb:pb + 16], cb[pc:pc + 16])


if __name__ == "__main__":
    unittest.main()
