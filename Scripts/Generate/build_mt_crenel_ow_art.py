#!/usr/bin/env python3
"""Deterministic Yaze-editable 3BPP Overworld Art & Private Biome Palette Builder
for Mt. Crenel ($36-$3F) & Volcanic Caldera ($B0-$B9) — Pass 3.

Generates & verifies:
  1. Private Unified Mt. Crenel / Caldera Biome Palette (0 collision across all 192 maps & beta2-unified):
     - MainPal 11 ($0B, extended ABI PC 0x22F55E, 70B — 0 maps; disjoint from Graveyard MainPal 5, Sky 6-9, Korok 10!)
       * Row 2L: Warm terracotta/canyon-ochre cliff tops & plateaus ($152/$16B/$539/$53E/$303)
       * Row 3L: Warm canyon timber & river highlight (#3963ad preserved)
       * Row 4L: Desert cactus greens + warm stone
       * Row 5L: Universal water/teal/vine green
       * Row 6L: Crimson cliff rock + 3 literal Capcom Minish Cap vine greens (#217b18/#21b518/#5ad618)
     - AuxPal 43 ($2B, extended ABI PC 0x22FCC6, 42B — 0 maps; disjoint from Graveyard 14, Sky 23-42, Korok 37-38!)
       * Row 2R: Rich Mt. Crenel crimson/terracotta cliff faces & sunlit golden-ochre tops
       * Row 3R: Dark volcanic obsidian basalt shrine arches ($FF3..$FF8)
       * Row 4R: RGB-identical to MainPal 11 Row 6L (seamless 2-char asymmetric literal MC vines
                 + rich warm timber on bridges $A4A/$A4B/$A43!)
     - AreaPal 0x03 (palGroup = [Aux1=43, Aux2=10 UNTOUCHED Crenel Steps!, Anim=7 UNTOUCHED water, $FF])
     - CustomBGColor = 0x194D (#6b4a31 warm canyon earth) on $36-$3F & $B0-$B9
     - SW $B0/$B1/$B8/$B9 entries[411]: Synced Rows 2L..6L + 2R..4R + 14-byte Private Row 7L Polish
       (POLISHED_7L_WORDS), keeping Row 5R Crenel steps 100% untouched!
  2. Sheet $31 (Slot 4, 8-map exclusive): 14 free chars — crimson/terracotta cliffs, climb wall ($22),
     and literal 1:1 asymmetric Minish Cap vine Bare-Rock top rim (Row 4R, zero grass bleed) + base right.
  3. Sheet $32 (Slot 5, 8-map exclusive): 19 free chars — cliff foot/sides/corners/north-rim/pointy peak/
     craggy cave jambs, literal 1:1 Minish Cap vine right-half ($2A, native $22!), 3-piece faceted
     sandstone Crenel steps (Row 5R, $00), and pebbled sandstone terrace (Row 5R, $00).
  4. Sheet $3C (Slot 2, global common): 3 globally free chars ONLY ($0A, $0C, $1A) — literal 1:1
     Minish Cap vine left-half ($1A, native $22), grounded root base left ($0A, $00, touches y=15),
     and Top-A Grass-Seam rim ($0C, $00, zero bleed on LW $15).
  5. Sheet $96 (Slot 6, SW caldera/jungle): 7 globally free solid chars ONLY ($18,$25,$2E,$31,$35,$3D,$3E)
     — 3/4 sunken volcanic basalt lava shores ($F81..$F88 + convex $FDB/$FDC/$ECC/$ECD), zero bleed on $A6.

All 4 modified sheets pack into ASM-unowned Bank $5C mid-window (PC 0x2E4000..0x2E6FFF,
SNES $DC:C000..$DC:EFFF), strictly separated from pot items (0x2E0000..0x2E08C6),
@deku-village-npcs Sheet $2B (0x2E7000..0x2E7FFF), Bank $62, Bank $63, and Lyra spill banks.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import sys
from typing import Any

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Generate", "Scripts/Tools"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import lyra_native_loaders as lnl  # noqa: E402
import lz2  # noqa: E402
import scene_intent_common as sic  # noqa: E402
import sheet_codec  # noqa: E402
import sheet_table  # noqa: E402

MC_REF_DIR = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/"
    "SePH Folder/Christmas_Present_2/_MC Style"
)
CANONICAL_DATA_DIR = ROOT / "Data/graphics/overworld/mt_crenel"
CANONICAL_CHARS_JSON = CANONICAL_DATA_DIR / "mt_crenel_ow_chars.json"
GF9_TXT_PATH = ROOT / "Data/graphics/power_shrine/gF9.txt"
SOURCE_SHEETS_JSON = ROOT / "Data/graphics/source_sprite_sheets.json"

# 6 preserved bridge/track chars in Sheet $F9 (NEVER touch; shared by $36-$3F and $B0-$B9!)
GF9_PRESERVED_CHARS: frozenset[int] = frozenset({0x16, 0x26, 0x2B, 0x36, 0x3B, 0x3E})

# ASM-unowned Bank $5C mid-window (12 KB: PC 0x2E4000..0x2E6FFF, SNES $DC:C000..$DC:EFFF)
PACK_PC_START = 0x2E4000
PACK_PC_END = 0x2E7000

# Extended Overworld Palette ABI ($45F400 MainPal $06..$15, $45F900 AuxPal $14..$33)
PC_EXT_MAIN_PAL = 0x22F400
PC_EXT_AUX_PAL = 0x22F900
PC_AREA_PAL_NEW = 0x04C635  # ZSv3 OverworldPalettesScreenToSet_New

# Verified 100%-unused, 100%-zeroed private palette slots (0 maps across all 192 screens; disjoint from Graveyard/Sky/Korok!)
MT_CRENEL_MAIN_PAL_ID = 11    # Extended MainPal 11 ($0B) @ PC 0x22F55E (0/70 non-zero in base ROM!)
MT_CRENEL_AUX1_PAL_ID = 43    # Extended AuxPal 43 ($2B) @ PC 0x22FCC6 (0/42 non-zero in base ROM!)
MT_CRENEL_AUX2_PAL_ID = 10    # Preserved AuxPal 10 (Row 5R Crenel Steps + $9C1 sand untouched!)
MT_CRENEL_ANIM_PAL_ID = 7     # Preserved AnimPal 7 (river water on $36/$3E untouched!)
MT_CRENEL_AREA_PAL_ID = 0x03  # Built-in palGroup 0x03 (0 maps across all 3 tables!)
MT_CRENEL_CUSTOM_BG_WORD = 0x194D  # #6b4a31 warm Mt. Crenel canyon earth (replaces #4a9c4a green!)

LW_MT_CRENEL_AREAS: tuple[int, ...] = (0x36, 0x37, 0x3E, 0x3F)
SW_CALDERA_AREAS: tuple[int, ...] = (0xB0, 0xB1, 0xB8, 0xB9)

# Approved 14-byte Private Row 7L Polish for SW $B0/$B1/$B8/$B9 entries[411] ONLY.
POLISHED_7L_WORDS: tuple[int, ...] = (
    MT_CRENEL_CUSTOM_BG_WORD,  # 0: BG0 backdrop synced with warm canyon earth
    0x0C65,  # 1: #291818 deep volcanic obsidian basalt
    0x086F,  # 2: #7B1810 rich dark magma crust / ember shore shadow
    0x08FA,  # 3: #D63910 vibrant molten volcanic lava body
    0x16BF,  # 4: #FFAD29 incandescent golden-orange magma highlight
    0x10CB,  # 5: #5A3121 warm scorched volcanic rock midtone
    0x0422,  # 6: #100808 deep soot volcanic outline
    0x1D71,  # 7: #8C5A39 firelit upper basalt curb highlight
)

# Unified Mt. Crenel / Volcanic Canyon MainPal 11 (35 RGB colors = Rows 2L..6L x 7 colors)
# Row 2L directly upgrades ALL cliff tops & elevated plateaus ($152/$16B/$539/$53E/$303/$694/$116)!
MT_CRENEL_MAIN_PAL_8_RGB: tuple[tuple[int, int, int], ...] = (
    # Row 2L: Warm Mt. Crenel volcanic-terracotta & canyon-ochre cliff tops / plateaus
    # (Histogram of $152/$16B: c7=63%, c4=30%, c3=6%; rim shadows $539/$303/$116: c1/c2/c3)
    (0x21, 0x10, 0x10),  # c1: deep volcanic crease/outline
    (0x52, 0x21, 0x21),  # c2: deep crimson-umber rim shadow
    (0x7B, 0x39, 0x29),  # c3: warm terracotta rock bevel
    (0xA5, 0x63, 0x39),  # c4: warm canyon terracotta-ochre
    (0x73, 0x42, 0x29),  # c5: burnt rust-ochre accent
    (0xBD, 0x7B, 0x4A),  # c6: sunlit sandstone rim accent
    (0xBD, 0x84, 0x4A),  # c7: warm elevated Mt. Crenel plateau stone ($152/$16B!)
    # Row 3L: Warm canyon timber & river highlight (c7=#3963ad preserved for water!)
    (0x29, 0x18, 0x18),
    (0x6B, 0x39, 0x29),
    (0x9C, 0x5A, 0x39),
    (0xBD, 0x7B, 0x52),
    (0xD6, 0xAD, 0x7B),
    (0xE7, 0xC6, 0x8C),
    (0x39, 0x63, 0xAD),
    # Row 4L: Desert cacti ($766 greens c5/c6 crisp!) + warm canyon rock
    (0x29, 0x18, 0x18),
    (0x52, 0x39, 0x29),
    (0x7B, 0x52, 0x39),
    (0x9C, 0x6B, 0x42),
    (0x29, 0x7B, 0x31),
    (0x4A, 0xA5, 0x42),
    (0xBD, 0x8C, 0x52),
    # Row 5L: Universal water/teal/vine green (preserved)
    (0x29, 0x29, 0x29),
    (0x52, 0x84, 0x73),
    (0x7B, 0xBD, 0x94),
    (0xB5, 0xEF, 0xBD),
    (0x29, 0x5A, 0x29),
    (0x4A, 0x9C, 0x4A),
    (0x31, 0xD6, 0x31),
    # Row 6L: Literal Minish Cap Vine Palette (crimson-brown cliff rock + 3 literal MC greens!)
    # Matches AuxPal 3 Row 4R 100% RGB-identically for seamless 2-char asymmetric MC vines!
    (0x18, 0x10, 0x10),  # c1: literal MC dark outline
    (0x63, 0x31, 0x29),  # c2: deep terracotta-brown cliff rock / warm bridge shadow
    (0x94, 0x4A, 0x39),  # c3: warm terracotta cliff rock / warm timber midtone
    (0xCE, 0x94, 0x4A),  # c4: sunlit sandstone rim / warm timber highlight
    (0x21, 0x7B, 0x18),  # c5: literal MC dark leaf green (32,128,24)
    (0x21, 0xB5, 0x18),  # c6: literal MC mid vine green (32,184,24)
    (0x5A, 0xD6, 0x18),  # c7: literal MC bright sunlit vine green (88,216,24)
)

# Private AuxPal 3 (21 RGB colors = Rows 2R..4R x 7 colors)
MT_CRENEL_AUX_PAL_3_RGB: tuple[tuple[int, int, int], ...] = (
    # Row 2R: Rich Minish Cap Mt. Crenel crimson/terracotta cliff faces & sunlit golden-ochre tops
    (0x21, 0x10, 0x10),  # c1: deep volcanic outline
    (0x6B, 0x42, 0x29),  # c2: warm canyon rock bevel
    (0x9C, 0x63, 0x39),  # c3: warm sandstone shoulder (bridges directly into Row 2L!)
    (0xC6, 0x84, 0x4A),  # c4: sunlit ochre strata shelf & cliff cap
    (0x6B, 0x29, 0x29),  # c5: deep Mt. Crenel crimson shadow
    (0x9C, 0x42, 0x39),  # c6: rich Mt. Crenel terracotta cliff face
    (0xDE, 0xB5, 0x6B),  # c7: bright sunlit sandstone crest & pebble highlight
    # Row 3R: Dark volcanic obsidian basalt (Shrine of Power cliff arches $FF3..$FF8)
    (0x18, 0x18, 0x18),
    (0x39, 0x21, 0x18),
    (0x52, 0x31, 0x21),
    (0x6B, 0x4A, 0x21),
    (0x84, 0x63, 0x39),
    (0x52, 0x4A, 0x31),
    (0x6B, 0x63, 0x42),
    # Row 4R: 100% RGB-identical to MainPal 11 Row 6L (seamless 2-char asymmetric MC vines + warm bridges!)
    (0x18, 0x10, 0x10),
    (0x63, 0x31, 0x29),
    (0x94, 0x4A, 0x39),
    (0xCE, 0x94, 0x4A),
    (0x21, 0x7B, 0x18),
    (0x21, 0xB5, 0x18),
    (0x5A, 0xD6, 0x18),
)


def _rgb_to_words(rgbs: tuple[tuple[int, int, int], ...]) -> tuple[int, ...]:
    return tuple(sic.rgb_to_bgr555(c) for c in rgbs)


MT_CRENEL_MAIN_PAL_8_WORDS: tuple[int, ...] = _rgb_to_words(MT_CRENEL_MAIN_PAL_8_RGB)
MT_CRENEL_AUX_PAL_3_WORDS: tuple[int, ...] = _rgb_to_words(MT_CRENEL_AUX_PAL_3_RGB)

# Exact Tile8 slot reservations (sheet_id -> {name: (local_char, expected_tt)})
# 0 PC_TILETYPE mutations; 43 verified-free chars across $31/$32/$3C/$96!
SHEET_CHAR_SLOTS: dict[int, dict[str, tuple[int, int]]] = {
    0x31: {
        "cliff_top_tl":    (0x03, 0x01),
        "cliff_top_tr":    (0x07, 0x01),
        "cliff_face_tl":   (0x1A, 0x01),
        "cliff_face_tr":   (0x06, 0x02),
        "cliff_face_bl":   (0x17, 0x02),
        "cliff_face_br":   (0x19, 0x02),
        "cliff_shelf_tl":  (0x27, 0x02),
        "cliff_shelf_tr":  (0x37, 0x02),
        "vine_rock_rim_r": (0x09, 0x00),  # Literal MC vine top-rock right (Row 4R)
        "vine_rock_rim_l": (0x0A, 0x00),  # Literal MC vine top-rock left (Row 4R)
        "climb_wall_tl":   (0x0B, 0x22),
        "climb_wall_bl":   (0x1B, 0x22),
        "climb_top_q":     (0x3E, 0x00),  # Walkable cliff lip above dotted climb wall
        "vine_base_br":    (0x3F, 0x00),  # Literal MC vine grounded base right (Row 4R, touches y=15!)
    },
    0x32: {
        "cliff_bot_bl":    (0x05, 0x01),
        "cliff_bot_br":    (0x09, 0x01),
        "cliff_side_tl":   (0x0A, 0x01),
        "cliff_side_bl":   (0x0E, 0x01),
        "cliff_sw_tl":     (0x1A, 0x01),
        "cliff_sw_bl":     (0x18, 0x02),
        "cliff_nw_tl":     (0x19, 0x02),
        "cliff_n_rim":     (0x28, 0x02),
        "pointy_tl":       (0x29, 0x02),
        "pointy_bl":       (0x38, 0x02),
        "cave_arch_tl":    (0x39, 0x02),
        "cave_jamb_bl":    (0x3A, 0x02),
        "vine_mc_tr":      (0x2A, 0x22),  # Literal 1:1 MC vine S-curve right half (Row 4R, native $22!)
        "step_edge_top":   (0x1D, 0x00),  # Preserved Crenel Sandstone Step (Row 5R)
        "step_edge_bot":   (0x1E, 0x00),
        "step_mid_top":    (0x2C, 0x00),
        "step_mid_bot":    (0x2D, 0x00),
        "sand_peb_tl":     (0x3C, 0x00),
        "sand_peb_tr":     (0x3D, 0x00),
    },
    0x3C: {
        "vine_base_bl":    (0x0A, 0x00),  # Literal 1:1 MC vine grounded base left (Row 6L, touches y=15!)
        "vine_grass_rim":  (0x0C, 0x00),  # V2 Top-A Grass-Seam rim (Row 6L, zero bleed on LW $15)
        "vine_mc_tl":      (0x1A, 0x22),  # Literal 1:1 MC vine S-curve left half (Row 6L, native $22!)
    },
    0x96: {
        "lava_N":          (0x18, 0x01),
        "lava_S":          (0x25, 0x01),
        "lava_W":          (0x2E, 0x02),
        "lava_TL":         (0x31, 0x02),
        "lava_BL":         (0x35, 0x01),
        "lava_OTL":        (0x3D, 0x02),
        "lava_OBL":        (0x3E, 0x02),
    },
}

# Pass 4 Sheet $F9 (Slot 3, base 0x0C0, OOSG worlds [0, 2] — exclusive to LW $36-$3F & SW $B0-$B9!)
# Preserves 0x16/0x26/0x2B/0x36/0x3B/0x3E (bridges/track) 100% untouched; 0 PC_TILETYPE edits!
GF9_CHAR_SLOTS: dict[str, tuple[int, int]] = {
    # 1. Grand 6x5 Cave of Flames Sanctuary Portal ($B0 0x09 -> $84, left half mirrored right!)
    # Row y=17 (cornice & mountain crown, 12 solid chars)
    "cof_r0_c0": (0x00, 0x02), "cof_r0_c1": (0x01, 0x02), "cof_r0_c2": (0x02, 0x02),
    "cof_r0_c3": (0x03, 0x02), "cof_r0_c4": (0x04, 0x01), "cof_r0_c5": (0x05, 0x02),
    "cof_r1_c0": (0x06, 0x02), "cof_r1_c1": (0x07, 0x02), "cof_r1_c2": (0x08, 0x02),
    "cof_r1_c3": (0x09, 0x02), "cof_r1_c4": (0x0A, 0x02), "cof_r1_c5": (0x0D, 0x02),
    # Row y=18 (segmented stone column + recessed frieze + Flame/Goron keystone crest, 12 solid chars)
    "cof_r2_c0": (0x0E, 0x02), "cof_r2_c1": (0x10, 0x02), "cof_r2_c2": (0x11, 0x01),
    "cof_r2_c3": (0x12, 0x02), "cof_r2_c4": (0x13, 0x02), "cof_r2_c5": (0x15, 0x01),
    "cof_r3_c0": (0x18, 0x02), "cof_r3_c1": (0x19, 0x02), "cof_r3_c2": (0x1E, 0x02),
    "cof_r3_c3": (0x20, 0x02), "cof_r3_c4": (0x22, 0x02), "cof_r3_c5": (0x27, 0x02),
    # Row y=19 (angled Cave of Flames golden-stone lintel over wide mine mouth, 6 solid chars; c5 reuses c4!)
    "cof_r4_c2": (0x32, 0x02), "cof_r4_c3": (0x33, 0x02), "cof_r4_c4": (0x38, 0x02),
    "cof_r5_c2": (0x39, 0x02), "cof_r5_c3": (0x3A, 0x02), "cof_r5_c4": (0x3C, 0x02),
    # Row y=21 walkable pitch-black cavern entry + subtle threshold (2 walkable tt=0x00 chars!)
    "cof_door_walk":  (0x0B, 0x00),
    "cof_door_floor": (0x2E, 0x00),
    # 2. 3x2 Stone-Lintel Side Mine Entrances (0xFF3..0xFF8, exact existing 12 slots, Row 2R!)
    "side_r0_c0": (0x0C, 0x00), "side_r0_c1": (0x0F, 0x00), "side_r0_c2": (0x14, 0x00),
    "side_r1_c0": (0x25, 0x01), "side_r1_c1": (0x30, 0x01), "side_r1_c2": (0x31, 0x01),
    "side_r2_c0": (0x34, 0x01), "side_r2_c1": (0x1D, 0x00), "side_r2_c2": (0x1F, 0x00),
    "side_r3_c0": (0x29, 0x02), "side_r3_c1": (0x2A, 0x02), "side_r3_c2": (0x35, 0x01),
    # 3. 2x2 Craggy Crimson-Cliff Mountain Caves (0x04F6/0x04FF/0x0527/0x0549, exact vanilla 0DF/0E0/223/205 collision!)
    "crag_r0_c0": (0x17, 0x02), "crag_r0_c1": (0x1A, 0x02),
    "crag_r1_c0": (0x1B, 0x02), "crag_r1_c1": (0x2C, 0x00),
    "crag_r2_c0": (0x1C, 0x01), "crag_r2_c1": (0x2D, 0x00),
    "crag_r3_c0": (0x21, 0x01), "crag_r3_c1": (0x2F, 0x00),
    # 4. Wolf Mask Soft-Ash / Cracked-Earth Dig Spot (0x0FF2, 2 native tt=0x00 walkable chars, Row 5R!)
    "wolf_dig_tl": (0x24, 0x00),
    "wolf_dig_bl": (0x28, 0x00),
}

SHEET_BASE_CHAR: dict[int, int] = {
    0x31: 0x100,
    0x32: 0x140,
    0x3C: 0x080,
    0x96: 0x180,
    0xF9: 0x0C0,
}


def _qw(global_char: int, pal: int, hflip: bool = False, vflip: bool = False, prio: bool = False) -> int:
    w = (global_char & 0x3FF) | ((pal & 7) << 10)
    if prio:
        w |= 0x2000
    if hflip:
        w |= 0x4000
    if vflip:
        w |= 0x8000
    return w


def _c(sheet_id: int, name: str) -> int:
    if sheet_id == 0xF9:
        return SHEET_BASE_CHAR[0xF9] + GF9_CHAR_SLOTS[name][0]
    return SHEET_BASE_CHAR[sheet_id] + SHEET_CHAR_SLOTS[sheet_id][name][0]


# Pass 4 Free & Exclusive Tile16 IDs (0 pins, 0 beta2-unified J3 collisions, 0 uses on non-Goron 184 maps!)
# Uses exclusive $B0/$B8 freed War-Mask slots (0x0FD5, 0x0FD8..0x0FDC, 0x0FF2) + 0-use unpinned 0x04F6/0x04FF/0x0527/0x0549/0x0ECE!
T16_WOLF_DIG_SPOT   = 0x0FF2
T16_MC_CRAG_CAVE_TL = 0x04F6
T16_MC_CRAG_CAVE_TR = 0x04FF
T16_MC_CRAG_CAVE_BL = 0x0527
T16_MC_CRAG_CAVE_BR = 0x0549
T16_COF_R19_C4      = 0x0FD5
T16_COF_R19_C5      = 0x0FD8
T16_COF_R20_C4      = 0x0FD9
T16_COF_R20_C5      = 0x0FDA

COF_PORTAL_GRID_6X5: tuple[tuple[int, ...], ...] = (
    (0x0FB0, 0x0FB1, 0x0FB2, 0x0FB3, 0x0FB4, 0x0FB5),
    (0x0FB6, 0x0FB7, 0x0FB8, 0x0FB9, 0x0FBA, 0x0FBB),
    (0x0FBC, 0x0FBD, 0x0FBE, 0x0FBF, T16_COF_R19_C4, T16_COF_R19_C5),
    (0x0FC3, 0x0FCC, 0x0FCD, 0x0FCE, T16_COF_R20_C4, T16_COF_R20_C5),
    (0x0FCF, 0x0FD0, 0x0FD1, 0x0FD2, 0x0FD3, 0x0FD4),
)

# Named Tile16 IDs (strictly globally free 0xEB1..0xECE + exclusive $F81..$F88 + freed $B0 $FDB/$FDC)
T16_MC_CLIFF_TOP   = 0x0ECE
T16_MC_CLIFF_FACE  = 0x0EB1
T16_MC_CLIFF_SHELF = 0x0EB2
T16_MC_CLIFF_BOT   = 0x0EB3
T16_MC_CLIFF_SIDEW = 0x0EB4
T16_MC_CLIFF_SIDEE = 0x0EB5
T16_MC_CLIFF_NW    = 0x0EB6
T16_MC_CLIFF_NE    = 0x0EB7
T16_MC_CLIFF_SW    = 0x0EB8
T16_MC_CLIFF_SE    = 0x0EB9
T16_MC_CLIFF_NRIM  = 0x0EBA
T16_MC_POINTY      = 0x0EBB
T16_MC_CAVE_L      = 0x0EBC
T16_MC_CAVE_R      = 0x0EBD
T16_MC_CLIMB_TOP   = 0x0EBE
T16_MC_CLIMB_MID   = 0x0EBF
T16_MC_CLIMB_BOT   = 0x0EC0
T16_MC_STEP_L      = 0x0EC2
T16_MC_STEP_M      = 0x0EC3
T16_MC_STEP_R      = 0x0EC4
T16_MC_SAND_PEB    = 0x0EC5
T16_VINE_TOP_GRASS = 0x0EC6
T16_VINE_TOP_ROCK  = 0x0EC7
T16_VINE_MID       = 0x0EC8
T16_VINE_BASE      = 0x0ECB
T16_LAVA_OTL       = 0x0FDB
T16_LAVA_OTR       = 0x0FDC
T16_LAVA_OBL       = 0x0ECC
T16_LAVA_OBR       = 0x0ECD

T16_LAVA_N  = 0x0F81
T16_LAVA_S  = 0x0F82
T16_LAVA_W  = 0x0F83
T16_LAVA_E  = 0x0F84
T16_LAVA_TL = 0x0F85
T16_LAVA_TR = 0x0F86
T16_LAVA_BL = 0x0F87
T16_LAVA_BR = 0x0F88

_LAVA_TL_CHR = 0x1A1
_LAVA_TR_CHR = 0x1A4
_LAVA_BL_CHR = 0x1B6
_LAVA_BR_CHR = 0x1AD

NEW_FREE_TILE16_IDS: tuple[int, ...] = (
    T16_MC_CLIFF_TOP, T16_MC_CLIFF_FACE, T16_MC_CLIFF_SHELF, T16_MC_CLIFF_BOT,
    T16_MC_CLIFF_SIDEW, T16_MC_CLIFF_SIDEE, T16_MC_CLIFF_NW, T16_MC_CLIFF_NE,
    T16_MC_CLIFF_SW, T16_MC_CLIFF_SE, T16_MC_CLIFF_NRIM, T16_MC_POINTY,
    T16_MC_CAVE_L, T16_MC_CAVE_R,
    T16_MC_CLIMB_TOP, T16_MC_CLIMB_MID, T16_MC_CLIMB_BOT,
    T16_MC_STEP_L, T16_MC_STEP_M, T16_MC_STEP_R, T16_MC_SAND_PEB,
    T16_VINE_TOP_GRASS, T16_VINE_TOP_ROCK, T16_VINE_MID, T16_VINE_BASE,
    T16_LAVA_OTL, T16_LAVA_OTR, T16_LAVA_OBL, T16_LAVA_OBR,
)
REDEFINED_B0_LAVA_TILE16_IDS: tuple[int, ...] = (
    T16_LAVA_N, T16_LAVA_S, T16_LAVA_W, T16_LAVA_E,
    T16_LAVA_TL, T16_LAVA_TR, T16_LAVA_BL, T16_LAVA_BR,
)


def build_tile16_definitions() -> dict[int, tuple[int, int, int, int]]:
    """Return complete Tile16 quad-word definitions for Mt. Crenel, Literal MC Vines & 3/4 Lava Shores."""
    c31 = lambda name: _c(0x31, name)
    c32 = lambda name: _c(0x32, name)
    c3c = lambda name: _c(0x3C, name)
    c96 = lambda name: _c(0x96, name)
    return {
        # Mt. Crenel Crimson/Terracotta Cliffs & Improved Warm Cliff Tops (Row 2R, pal=2)
        T16_MC_CLIFF_TOP: (
            _qw(c31("cliff_top_tl"), 2), _qw(c31("cliff_top_tr"), 2),
            _qw(c31("cliff_face_tl"), 2), _qw(c31("cliff_face_tr"), 2),
        ),
        T16_MC_CLIFF_FACE: (
            _qw(c31("cliff_face_tl"), 2), _qw(c31("cliff_face_tr"), 2),
            _qw(c31("cliff_face_bl"), 2), _qw(c31("cliff_face_br"), 2),
        ),
        T16_MC_CLIFF_SHELF: (
            _qw(c31("cliff_shelf_tl"), 2), _qw(c31("cliff_shelf_tr"), 2),
            _qw(c31("cliff_face_bl"), 2), _qw(c31("cliff_face_br"), 2),
        ),
        T16_MC_CLIFF_BOT: (
            _qw(c31("cliff_face_tl"), 2), _qw(c31("cliff_face_tr"), 2),
            _qw(c32("cliff_bot_bl"), 2), _qw(c32("cliff_bot_br"), 2),
        ),
        T16_MC_CLIFF_SIDEW: (
            _qw(c32("cliff_side_tl"), 2), _qw(c31("cliff_face_tr"), 2),
            _qw(c32("cliff_side_bl"), 2), _qw(c31("cliff_face_br"), 2),
        ),
        T16_MC_CLIFF_SIDEE: (
            _qw(c31("cliff_face_tl"), 2), _qw(c32("cliff_side_tl"), 2, hflip=True),
            _qw(c31("cliff_face_bl"), 2), _qw(c32("cliff_side_bl"), 2, hflip=True),
        ),
        T16_MC_CLIFF_NW: (
            _qw(c32("cliff_nw_tl"), 2), _qw(c31("cliff_top_tr"), 2),
            _qw(c32("cliff_side_bl"), 2), _qw(c31("cliff_face_br"), 2),
        ),
        T16_MC_CLIFF_NE: (
            _qw(c31("cliff_top_tl"), 2), _qw(c32("cliff_nw_tl"), 2, hflip=True),
            _qw(c31("cliff_face_bl"), 2), _qw(c32("cliff_side_bl"), 2, hflip=True),
        ),
        T16_MC_CLIFF_SW: (
            _qw(c32("cliff_sw_tl"), 2), _qw(c31("cliff_face_tr"), 2),
            _qw(c32("cliff_sw_bl"), 2), _qw(c32("cliff_bot_br"), 2),
        ),
        T16_MC_CLIFF_SE: (
            _qw(c31("cliff_face_tl"), 2), _qw(c32("cliff_sw_tl"), 2, hflip=True),
            _qw(c32("cliff_bot_bl"), 2), _qw(c32("cliff_sw_bl"), 2, hflip=True),
        ),
        T16_MC_CLIFF_NRIM: (
            _qw(c31("cliff_face_tl"), 2), _qw(c31("cliff_face_tr"), 2),
            _qw(c32("cliff_n_rim"), 2), _qw(c32("cliff_n_rim"), 2, hflip=True),
        ),
        T16_MC_POINTY: (
            _qw(c32("pointy_tl"), 2), _qw(c32("pointy_tl"), 2, hflip=True),
            _qw(c32("pointy_bl"), 2), _qw(c32("pointy_bl"), 2, hflip=True),
        ),
        T16_MC_CAVE_L: (
            _qw(c31("cliff_face_tl"), 2), _qw(c32("cave_arch_tl"), 2),
            _qw(c32("cliff_bot_bl"), 2), _qw(c32("cave_jamb_bl"), 2),
        ),
        T16_MC_CAVE_R: (
            _qw(c32("cave_arch_tl"), 2, hflip=True), _qw(c31("cliff_face_tr"), 2),
            _qw(c32("cave_jamb_bl"), 2, hflip=True), _qw(c32("cliff_bot_br"), 2),
        ),
        # Dotted Climbable Terracotta Rock Wall (Row 2R, pal=2, native Type $22!)
        T16_MC_CLIMB_TOP: (
            _qw(c31("climb_top_q"), 2), _qw(c31("climb_top_q"), 2, hflip=True),
            _qw(c31("climb_wall_tl"), 2), _qw(c31("climb_wall_bl"), 2, hflip=True),
        ),
        T16_MC_CLIMB_MID: (
            _qw(c31("climb_wall_tl"), 2), _qw(c31("climb_wall_bl"), 2, hflip=True),
            _qw(c31("climb_wall_bl"), 2), _qw(c31("climb_wall_tl"), 2, hflip=True),
        ),
        T16_MC_CLIMB_BOT: (
            _qw(c31("climb_wall_tl"), 2), _qw(c31("climb_wall_bl"), 2, hflip=True),
            _qw(c31("climb_wall_bl"), 2, vflip=True), _qw(c31("climb_wall_tl"), 2, hflip=True, vflip=True),
        ),
        # Preserved Faceted Sandstone Crenel Steps & Pebbled Terrace (Row 5R, pal=5, native $00!)
        T16_MC_STEP_L: (
            _qw(c32("step_edge_top"), 5), _qw(c32("step_mid_top"), 5),
            _qw(c32("step_edge_bot"), 5), _qw(c32("step_mid_bot"), 5),
        ),
        T16_MC_STEP_M: (
            _qw(c32("step_mid_top"), 5), _qw(c32("step_mid_top"), 5, hflip=True),
            _qw(c32("step_mid_bot"), 5), _qw(c32("step_mid_bot"), 5, hflip=True),
        ),
        T16_MC_STEP_R: (
            _qw(c32("step_mid_top"), 5, hflip=True), _qw(c32("step_edge_top"), 5, hflip=True),
            _qw(c32("step_mid_bot"), 5, hflip=True), _qw(c32("step_edge_bot"), 5, hflip=True),
        ),
        T16_MC_SAND_PEB: (
            _qw(c32("sand_peb_tl"), 5), _qw(c32("sand_peb_tr"), 5),
            _qw(c32("sand_peb_tr"), 5, hflip=True, vflip=True), _qw(c32("sand_peb_tl"), 5, hflip=True, vflip=True),
        ),
        # Literal 1:1 Capcom Minish Cap Climbing Vines (minish_mountains_01.png col 21!)
        # Top A (Grass-Seam, self-contained in $3C Row 6L pal=6 for LW $15 zero bleed)
        T16_VINE_TOP_GRASS: (
            _qw(c3c("vine_grass_rim"), 6), _qw(c3c("vine_grass_rim"), 6, hflip=True),
            _qw(c3c("vine_mc_tl"), 6), _qw(c3c("vine_mc_tl"), 6, hflip=True, vflip=True),
        ),
        # Top B (Bare-Rock asymmetric 2-char literal MC crest in $31 Row 4R + asymmetric MC body below!)
        T16_VINE_TOP_ROCK: (
            _qw(c31("vine_rock_rim_l"), 4), _qw(c31("vine_rock_rim_r"), 4),
            _qw(c3c("vine_mc_tl"), 6), _qw(c32("vine_mc_tr"), 4),
        ),
        # Mid Loop (Asymmetric S-curving 1:1 literal MC vine: TL=$3C[1A] p6, TR=$32[2A] p4, BL=TR HV, BR=TL HV!)
        T16_VINE_MID: (
            _qw(c3c("vine_mc_tl"), 6), _qw(c32("vine_mc_tr"), 4),
            _qw(c32("vine_mc_tr"), 4, hflip=True, vflip=True), _qw(c3c("vine_mc_tl"), 6, hflip=True, vflip=True),
        ),
        # Ground-Rooted Base (Asymmetric 1:1 literal MC vine base touching y=15, zero hover gap!)
        T16_VINE_BASE: (
            _qw(c3c("vine_mc_tl"), 6), _qw(c32("vine_mc_tr"), 4),
            _qw(c3c("vine_base_bl"), 6), _qw(c31("vine_base_br"), 4),
        ),
        # 3/4 Sunken Volcanic Obsidian+Ember Lava Shores ($96 Row 7L pal=7, $B0-$B9 exclusive!)
        T16_LAVA_N: (
            _qw(c96("lava_N"), 7), _qw(c96("lava_N"), 7, hflip=True),
            _qw(_LAVA_BL_CHR, 7), _qw(_LAVA_BR_CHR, 7),
        ),
        T16_LAVA_S: (
            _qw(_LAVA_TL_CHR, 7), _qw(_LAVA_TR_CHR, 7),
            _qw(c96("lava_S"), 7), _qw(c96("lava_S"), 7, hflip=True),
        ),
        T16_LAVA_W: (
            _qw(c96("lava_W"), 7), _qw(_LAVA_TR_CHR, 7),
            _qw(c96("lava_W"), 7, vflip=True), _qw(_LAVA_BR_CHR, 7),
        ),
        T16_LAVA_E: (
            _qw(_LAVA_TL_CHR, 7), _qw(c96("lava_W"), 7, hflip=True),
            _qw(_LAVA_BL_CHR, 7), _qw(c96("lava_W"), 7, hflip=True, vflip=True),
        ),
        T16_LAVA_TL: (
            _qw(c96("lava_TL"), 7), _qw(c96("lava_N"), 7, hflip=True),
            _qw(c96("lava_W"), 7, vflip=True), _qw(_LAVA_BR_CHR, 7),
        ),
        T16_LAVA_TR: (
            _qw(c96("lava_N"), 7), _qw(c96("lava_TL"), 7, hflip=True),
            _qw(_LAVA_BL_CHR, 7), _qw(c96("lava_W"), 7, hflip=True, vflip=True),
        ),
        T16_LAVA_BL: (
            _qw(c96("lava_W"), 7), _qw(_LAVA_TR_CHR, 7),
            _qw(c96("lava_BL"), 7), _qw(c96("lava_S"), 7, hflip=True),
        ),
        T16_LAVA_BR: (
            _qw(_LAVA_TL_CHR, 7), _qw(c96("lava_W"), 7, hflip=True),
            _qw(c96("lava_S"), 7), _qw(c96("lava_BL"), 7, hflip=True),
        ),
        T16_LAVA_OTL: (
            _qw(_LAVA_TL_CHR, 7), _qw(_LAVA_TR_CHR, 7),
            _qw(_LAVA_BL_CHR, 7), _qw(c96("lava_OTL"), 7),
        ),
        T16_LAVA_OTR: (
            _qw(_LAVA_TL_CHR, 7), _qw(_LAVA_TR_CHR, 7),
            _qw(c96("lava_OTL"), 7, hflip=True), _qw(_LAVA_BR_CHR, 7),
        ),
        T16_LAVA_OBL: (
            _qw(_LAVA_TL_CHR, 7), _qw(c96("lava_OBL"), 7),
            _qw(_LAVA_BL_CHR, 7), _qw(_LAVA_BR_CHR, 7),
        ),
        T16_LAVA_OBR: (
            _qw(c96("lava_OBL"), 7, hflip=True), _qw(_LAVA_TR_CHR, 7),
            _qw(_LAVA_BL_CHR, 7), _qw(_LAVA_BR_CHR, 7),
        ),
        # =====================================================================
        # Pass 4 Sheet $F9 Portals, Crimson-Cliff Caves & Wolf Dig Spot (Slot 3)
        # =====================================================================
        # 1. Wolf Mask Soft-Ash / Cracked-Earth Dig Spot (Row 5R pal=5, native tt=0x00!)
        T16_WOLF_DIG_SPOT: (
            _qw(_c(0xF9, "wolf_dig_tl"), 5), _qw(_c(0xF9, "wolf_dig_tl"), 5, hflip=True),
            _qw(_c(0xF9, "wolf_dig_bl"), 5), _qw(_c(0xF9, "wolf_dig_bl"), 5, hflip=True),
        ),
        # 2. 2x2 Minish Cap Craggy Crimson-Cliff Mountain Caves ($36 0x1B & 0x5E, Row 2R pal=2!)
        T16_MC_CRAG_CAVE_TL: (
            _qw(_c(0xF9, "crag_r0_c0"), 2), _qw(_c(0xF9, "crag_r0_c1"), 2),
            _qw(_c(0xF9, "crag_r1_c0"), 2), _qw(_c(0xF9, "crag_r1_c1"), 2),
        ),
        T16_MC_CRAG_CAVE_TR: (
            _qw(_c(0xF9, "crag_r0_c1"), 2, hflip=True), _qw(_c(0xF9, "crag_r0_c0"), 2, hflip=True),
            _qw(_c(0xF9, "crag_r1_c1"), 2, hflip=True), _qw(_c(0xF9, "crag_r1_c0"), 2, hflip=True),
        ),
        T16_MC_CRAG_CAVE_BL: (
            _qw(_c(0xF9, "crag_r2_c0"), 2), _qw(_c(0xF9, "crag_r2_c1"), 2),
            _qw(_c(0xF9, "crag_r3_c0"), 2), _qw(_c(0xF9, "crag_r3_c1"), 2),
        ),
        T16_MC_CRAG_CAVE_BR: (
            _qw(_c(0xF9, "crag_r2_c1"), 2, hflip=True), _qw(_c(0xF9, "crag_r2_c0"), 2, hflip=True),
            _qw(_c(0xF9, "crag_r3_c1"), 2, hflip=True), _qw(_c(0xF9, "crag_r3_c0"), 2, hflip=True),
        ),
        # 3. 3x2 Minish Cap Stone-Lintel Side Mine Entrances ($B0 0x0B/0x05/0x03, 0xFF3..0xFF8, Row 2R pal=2!)
        0x0FF3: (
            _qw(_c(0xF9, "side_r0_c0"), 2), _qw(_c(0xF9, "side_r0_c1"), 2),
            _qw(_c(0xF9, "side_r1_c0"), 2), _qw(_c(0xF9, "side_r1_c1"), 2),
        ),
        0x0FF4: (
            _qw(_c(0xF9, "side_r0_c2"), 2), _qw(_c(0xF9, "side_r0_c2"), 2, hflip=True),
            _qw(_c(0xF9, "side_r1_c2"), 2), _qw(_c(0xF9, "side_r1_c2"), 2, hflip=True),
        ),
        0x0FF5: (
            _qw(_c(0xF9, "side_r0_c1"), 2, hflip=True), _qw(_c(0xF9, "side_r0_c0"), 2, hflip=True),
            _qw(_c(0xF9, "side_r1_c1"), 2, hflip=True), _qw(_c(0xF9, "side_r1_c0"), 2, hflip=True),
        ),
        0x0FF6: (
            _qw(_c(0xF9, "side_r2_c0"), 2), _qw(_c(0xF9, "side_r2_c1"), 2),
            _qw(_c(0xF9, "side_r3_c0"), 2), _qw(_c(0xF9, "side_r3_c1"), 2),
        ),
        0x0FF7: (
            _qw(_c(0xF9, "side_r2_c2"), 2), _qw(_c(0xF9, "side_r2_c2"), 2, hflip=True),
            _qw(_c(0xF9, "side_r3_c2"), 2), _qw(_c(0xF9, "side_r3_c2"), 2, hflip=True),
        ),
        0x0FF8: (
            _qw(_c(0xF9, "side_r2_c1"), 2, hflip=True), _qw(_c(0xF9, "side_r2_c0"), 2, hflip=True),
            _qw(_c(0xF9, "side_r3_c1"), 2, hflip=True), _qw(_c(0xF9, "side_r3_c0"), 2, hflip=True),
        ),
        # 4. Grand 6x5 Minish Cap Cave of Flames Sanctuary Mine Portal ($B0 0x09 -> $84, Row 2R pal=2!)
        # Row y=17 (Overhanging golden capstone cornice + mountain crown)
        0x0FB0: (_qw(_c(0xF9, "cof_r0_c0"), 2), _qw(_c(0xF9, "cof_r0_c1"), 2), _qw(_c(0xF9, "cof_r1_c0"), 2), _qw(_c(0xF9, "cof_r1_c1"), 2)),
        0x0FB1: (_qw(_c(0xF9, "cof_r0_c2"), 2), _qw(_c(0xF9, "cof_r0_c3"), 2), _qw(_c(0xF9, "cof_r1_c2"), 2), _qw(_c(0xF9, "cof_r1_c3"), 2)),
        0x0FB2: (_qw(_c(0xF9, "cof_r0_c4"), 2), _qw(_c(0xF9, "cof_r0_c5"), 2), _qw(_c(0xF9, "cof_r1_c4"), 2), _qw(_c(0xF9, "cof_r1_c5"), 2)),
        0x0FB3: (_qw(_c(0xF9, "cof_r0_c5"), 2, hflip=True), _qw(_c(0xF9, "cof_r0_c4"), 2, hflip=True), _qw(_c(0xF9, "cof_r1_c5"), 2, hflip=True), _qw(_c(0xF9, "cof_r1_c4"), 2, hflip=True)),
        0x0FB4: (_qw(_c(0xF9, "cof_r0_c3"), 2, hflip=True), _qw(_c(0xF9, "cof_r0_c2"), 2, hflip=True), _qw(_c(0xF9, "cof_r1_c3"), 2, hflip=True), _qw(_c(0xF9, "cof_r1_c2"), 2, hflip=True)),
        0x0FB5: (_qw(_c(0xF9, "cof_r0_c1"), 2, hflip=True), _qw(_c(0xF9, "cof_r0_c0"), 2, hflip=True), _qw(_c(0xF9, "cof_r1_c1"), 2, hflip=True), _qw(_c(0xF9, "cof_r1_c0"), 2, hflip=True)),
        # Row y=18 (Segmented stone sanctuary columns + carved volcanic-crimson frieze + Flame/Goron keystone)
        0x0FB6: (_qw(_c(0xF9, "cof_r2_c0"), 2), _qw(_c(0xF9, "cof_r2_c1"), 2), _qw(_c(0xF9, "cof_r3_c0"), 2), _qw(_c(0xF9, "cof_r3_c1"), 2)),
        0x0FB7: (_qw(_c(0xF9, "cof_r2_c2"), 2), _qw(_c(0xF9, "cof_r2_c3"), 2), _qw(_c(0xF9, "cof_r3_c2"), 2), _qw(_c(0xF9, "cof_r3_c3"), 2)),
        0x0FB8: (_qw(_c(0xF9, "cof_r2_c4"), 2), _qw(_c(0xF9, "cof_r2_c5"), 2), _qw(_c(0xF9, "cof_r3_c4"), 2), _qw(_c(0xF9, "cof_r3_c5"), 2)),
        0x0FB9: (_qw(_c(0xF9, "cof_r2_c5"), 2, hflip=True), _qw(_c(0xF9, "cof_r2_c4"), 2, hflip=True), _qw(_c(0xF9, "cof_r3_c5"), 2, hflip=True), _qw(_c(0xF9, "cof_r3_c4"), 2, hflip=True)),
        0x0FBA: (_qw(_c(0xF9, "cof_r2_c3"), 2, hflip=True), _qw(_c(0xF9, "cof_r2_c2"), 2, hflip=True), _qw(_c(0xF9, "cof_r3_c3"), 2, hflip=True), _qw(_c(0xF9, "cof_r3_c2"), 2, hflip=True)),
        0x0FBB: (_qw(_c(0xF9, "cof_r2_c1"), 2, hflip=True), _qw(_c(0xF9, "cof_r2_c0"), 2, hflip=True), _qw(_c(0xF9, "cof_r3_c1"), 2, hflip=True), _qw(_c(0xF9, "cof_r3_c0"), 2, hflip=True)),
        # Row y=19 (Flanking columns + Heavy Angled Cave of Flames Golden-Stone Mine Lintel)
        0x0FBC: (_qw(_c(0xF9, "cof_r2_c0"), 2), _qw(_c(0xF9, "cof_r2_c1"), 2), _qw(_c(0xF9, "cof_r3_c0"), 2), _qw(_c(0xF9, "cof_r3_c1"), 2)),
        0x0FBD: (_qw(_c(0xF9, "cof_r4_c2"), 2), _qw(_c(0xF9, "cof_r4_c3"), 2), _qw(_c(0xF9, "cof_r5_c2"), 2), _qw(_c(0xF9, "cof_r5_c3"), 2)),
        0x0FBE: (_qw(_c(0xF9, "cof_r4_c4"), 2), _qw(_c(0xF9, "cof_r4_c4"), 2, hflip=True), _qw(_c(0xF9, "cof_r5_c4"), 2), _qw(_c(0xF9, "cof_r5_c4"), 2, hflip=True)),
        0x0FBF: (_qw(_c(0xF9, "cof_r4_c4"), 2), _qw(_c(0xF9, "cof_r4_c4"), 2, hflip=True), _qw(_c(0xF9, "cof_r5_c4"), 2), _qw(_c(0xF9, "cof_r5_c4"), 2, hflip=True)),
        T16_COF_R19_C4: (_qw(_c(0xF9, "cof_r4_c3"), 2, hflip=True), _qw(_c(0xF9, "cof_r4_c2"), 2, hflip=True), _qw(_c(0xF9, "cof_r5_c3"), 2, hflip=True), _qw(_c(0xF9, "cof_r5_c2"), 2, hflip=True)),
        T16_COF_R19_C5: (_qw(_c(0xF9, "cof_r2_c1"), 2, hflip=True), _qw(_c(0xF9, "cof_r2_c0"), 2, hflip=True), _qw(_c(0xF9, "cof_r3_c1"), 2, hflip=True), _qw(_c(0xF9, "cof_r3_c0"), 2, hflip=True)),
        # Row y=20 (Flanking columns + Smooth Tapered Cave of Flames Portal Jambs + Deep Dark Mine Arch, ALL SOLID!)
        0x0FC3: (_qw(_c(0xF9, "cof_r2_c0"), 2), _qw(_c(0xF9, "cof_r2_c1"), 2), _qw(_c(0xF9, "cof_r3_c0"), 2), _qw(_c(0xF9, "cof_r3_c1"), 2)),
        0x0FCC: (_qw(_c(0xF9, "side_r2_c0"), 2), _qw(_c(0xF9, "side_r2_c1"), 2), _qw(_c(0xF9, "side_r2_c0"), 2), _qw(_c(0xF9, "side_r2_c1"), 2)),
        0x0FCD: (_qw(_c(0xF9, "side_r3_c2"), 2), _qw(_c(0xF9, "side_r3_c2"), 2), _qw(_c(0xF9, "side_r3_c2"), 2), _qw(_c(0xF9, "side_r3_c2"), 2)),
        0x0FCE: (_qw(_c(0xF9, "side_r3_c2"), 2), _qw(_c(0xF9, "side_r3_c2"), 2), _qw(_c(0xF9, "side_r3_c2"), 2), _qw(_c(0xF9, "side_r3_c2"), 2)),
        T16_COF_R20_C4: (_qw(_c(0xF9, "side_r2_c1"), 2, hflip=True), _qw(_c(0xF9, "side_r2_c0"), 2, hflip=True), _qw(_c(0xF9, "side_r2_c1"), 2, hflip=True), _qw(_c(0xF9, "side_r2_c0"), 2, hflip=True)),
        T16_COF_R20_C5: (_qw(_c(0xF9, "cof_r2_c1"), 2, hflip=True), _qw(_c(0xF9, "cof_r2_c0"), 2, hflip=True), _qw(_c(0xF9, "cof_r3_c1"), 2, hflip=True), _qw(_c(0xF9, "cof_r3_c0"), 2, hflip=True)),
        # Row y=21 (Grounded Stone Column Plinths + Tapered Portal Foot + Walkable Dark Mine Entrance!)
        0x0FCF: (_qw(_c(0xF9, "cof_r2_c0"), 2), _qw(_c(0xF9, "cof_r2_c1"), 2), _qw(_c(0xF9, "side_r3_c0"), 2), _qw(_c(0xF9, "side_r3_c1"), 2)),
        0x0FD0: (_qw(_c(0xF9, "side_r2_c0"), 2), _qw(_c(0xF9, "side_r2_c1"), 2), _qw(_c(0xF9, "side_r3_c0"), 2), _qw(_c(0xF9, "side_r3_c1"), 2)),
        0x0FD1: (_qw(_c(0xF9, "cof_door_walk"), 2), _qw(_c(0xF9, "cof_door_walk"), 2), _qw(_c(0xF9, "cof_door_floor"), 2), _qw(_c(0xF9, "cof_door_floor"), 2)),
        0x0FD2: (_qw(_c(0xF9, "cof_door_walk"), 2), _qw(_c(0xF9, "cof_door_walk"), 2), _qw(_c(0xF9, "cof_door_floor"), 2), _qw(_c(0xF9, "cof_door_floor"), 2)),
        0x0FD3: (_qw(_c(0xF9, "side_r2_c1"), 2, hflip=True), _qw(_c(0xF9, "side_r2_c0"), 2, hflip=True), _qw(_c(0xF9, "side_r3_c1"), 2, hflip=True), _qw(_c(0xF9, "side_r3_c0"), 2, hflip=True)),
        0x0FD4: (_qw(_c(0xF9, "cof_r2_c1"), 2, hflip=True), _qw(_c(0xF9, "cof_r2_c0"), 2, hflip=True), _qw(_c(0xF9, "side_r3_c1"), 2, hflip=True), _qw(_c(0xF9, "side_r3_c0"), 2, hflip=True)),
    }


# ---------------------------------------------------------------------------
# Color maps & 1:1 literal Minish Cap extraction (minish_mountains_01.png)
# ---------------------------------------------------------------------------

CRIMSON_2R_MAP: dict[tuple[int, int, int], int] = {
    (0x18, 0x10, 0x10): 1, (0x1F, 0x10, 0x10): 1,
    (0x50, 0x20, 0x28): 5, (0x50, 0x20, 0x2F): 5, (0x68, 0x30, 0x28): 5,
    (0x80, 0x28, 0x30): 5, (0x98, 0x40, 0x38): 6, (0x9F, 0x40, 0x3F): 6,
    (0xC0, 0x58, 0x48): 6, (0xC0, 0x58, 0x4F): 6, (0xD8, 0x78, 0x60): 4, (0xDF, 0x78, 0x60): 4,
    (0x80, 0x68, 0x38): 2, (0x80, 0x68, 0x3F): 2, (0x98, 0x48, 0x28): 5,
    (0xA0, 0x80, 0x40): 3, (0xB8, 0x70, 0x38): 3, (0xBF, 0x70, 0x3F): 3,
    (0xC0, 0x68, 0x30): 6, (0xD0, 0x80, 0x38): 3, (0xD0, 0x98, 0x40): 4, (0xD8, 0x98, 0x38): 4,
    (0xC0, 0xA8, 0x48): 4, (0xC0, 0xA8, 0x4F): 4, (0xE8, 0xB8, 0x38): 7,
    (0xF0, 0xD0, 0x40): 7, (0xE8, 0xC8, 0x58): 7,
}

SAND_5R_MAP: dict[tuple[int, int, int], int] = {
    (0x18, 0x10, 0x10): 7, (0x1F, 0x10, 0x10): 7,
    (0x50, 0x20, 0x28): 7, (0x68, 0x30, 0x28): 7,
    (0x80, 0x28, 0x30): 1, (0x98, 0x40, 0x38): 1, (0x98, 0x48, 0x28): 1,
    (0x80, 0x68, 0x38): 1, (0xA0, 0x80, 0x40): 2, (0xB8, 0x70, 0x38): 2,
    (0xC0, 0x68, 0x30): 2, (0xD0, 0x80, 0x38): 2, (0xD0, 0x98, 0x40): 2,
    (0xD8, 0x98, 0x38): 4, (0xC0, 0xA8, 0x48): 5, (0xE8, 0xB8, 0x38): 6,
    (0xF0, 0xD0, 0x40): 4, (0xF8, 0xE8, 0x80): 3, (0xFF, 0xE8, 0xC0): 3,
    (0xC0, 0xB0, 0xB0): 3,
}

# Exact 1:1 GBA -> SNES color map for literal Capcom Minish Cap vine (minish_mountains_01.png col 21!)
# against Row 6L & Row 4R (#181010, #633129, #944a39, #ce944a, #217b18, #21b518, #5ad618):
MC_VINE_MAP: dict[tuple[int, int, int], int] = {
    (0x18, 0x10, 0x10): 1,  # crisp dark outline
    (0x18, 0x38, 0x10): 1,  # deepest vine outline green -> crisp dark outline
    (0x50, 0x20, 0x28): 2,  # deep crimson cliff shadow
    (0x80, 0x28, 0x30): 2,  # dark crimson cliff face
    (0x98, 0x40, 0x38): 3,  # warm terracotta cliff face
    (0x80, 0x68, 0x38): 2,  # rock bevel shadow
    (0xA0, 0x80, 0x40): 3,  # sandstone slope mid
    (0xB8, 0x70, 0x38): 3,  # warm ochre transition
    (0xC0, 0xA8, 0x48): 4,  # sunlit sandstone crest
    (0xD0, 0x98, 0x40): 4,  # sunlit sandstone lip
    (0xE8, 0xC8, 0x58): 4,  # bright sandstone top
    (0xF0, 0xD0, 0x40): 4,  # bright plateau sandstone top
    (0x20, 0x80, 0x18): 5,  # literal MC dark vine leaf green
    (0x20, 0xB8, 0x18): 6,  # literal MC rich mid vine green
    (0x58, 0xD8, 0x18): 7,  # literal MC sunlit bright vine leaf
}


def _lab_dist(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.sqrt(1.15 * (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _quantize_tile8(
    im: Image.Image,
    x0: int,
    y0: int,
    pal8: list[tuple[int, int, int]],
    emap: dict[tuple[int, int, int], int],
) -> list[str]:
    pal_lab = [sic.rgb_to_lab(c) for c in pal8]
    px = im.load()
    rows: list[str] = []
    for dy in range(8):
        line = []
        for dx in range(8):
            rgb = px[x0 + dx, y0 + dy][:3]
            if rgb in emap:
                ci = emap[rgb]
            else:
                lab = sic.rgb_to_lab(rgb)
                ci = min(range(1, 8), key=lambda k: _lab_dist(lab, pal_lab[k]))
            line.append(str(ci))
        rows.append("".join(line))
    return rows


def _build_grass_rim_vine_8x8() -> list[str]:
    """V2 Top-A Grass-Seam Rim (Row 6L pal=6 for LW $15; 0 bleed on grass maps!)."""
    return [
        "66666666",
        "66611666",
        "66176166",
        "51675115",
        "21556676",
        "32111566",
        "23221567",
        "32233165",
    ]


def _build_lava_shore_chars_8x8() -> dict[str, list[str]]:
    """Pixel-crafted 3/4 sunken obsidian+ember volcanic lava shore 8x8 chars (Sheet $96, Row 7L!)."""
    return {
        "lava_N": [
            "57775657",
            "77551677",
            "55111555",
            "11161116",
            "16661166",
            "66226662",
            "22232222",
            "23343233",
        ],
        "lava_S": [
            "22224222",
            "62266226",
            "66616661",
            "11151115",
            "55775557",
            "77757777",
            "55515555",
            "61166111",
        ],
        "lava_W": [
            "57516233",
            "77516223",
            "75116623",
            "51166223",
            "57516233",
            "77516223",
            "75516623",
            "55116223",
        ],
        "lava_TL": [
            "57775657",
            "77551677",
            "75111555",
            "51161116",
            "75166616",
            "75162266",
            "51662222",
            "51622334",
        ],
        "lava_BL": [
            "57516222",
            "77516622",
            "75116662",
            "51111666",
            "55751115",
            "77775577",
            "55551555",
            "61116611",
        ],
        "lava_OTL": [
            "33222266",
            "32266615",
            "22661157",
            "26611577",
            "26115775",
            "66157755",
            "61577551",
            "61575511",
        ],
        "lava_OBL": [
            "61575511",
            "61577551",
            "66157755",
            "26115775",
            "26611577",
            "22661157",
            "32266615",
            "33222266",
        ],
    }


def _build_gf9_chars_from_reference(
    m1: Image.Image,
    pal_2R: list[tuple[int, int, int]],
) -> dict[str, list[str]]:
    """Extract all 54 Pass 4 Sheet $F9 chars literally from minish_mountains_01.png + sculpted accents.

    Covers:
      1. 3x2 Cave of Flames Stone-Lintel Side Entrances (c27..c29, rows 14..15)
      2. 2x2 Craggy Crimson-Cliff Mountain Caves (c21..c23 center 32x32, rows 14..15)
      3. Grand 6x5 Cave of Flames Sanctuary Mine Portal (c18..c20 cornice & columns + c27..c29 angled lintel + carved Goron/Flame keystone)
      4. Authentic Soft Volcanic-Ash / Cracked-Earth Wolf Mask Dig Spot (Row 5R, native tt=0x00)
    """
    cave_map = {**CRIMSON_2R_MAP, (255, 0, 255): 1, (248, 0, 248): 1, (0, 0, 0): 1}
    qc = lambda x, y: _quantize_tile8(m1, x, y, pal_2R, cave_map)

    out: dict[str, list[str]] = {}

    # 1. 3x2 Minish Cap Stone-Lintel Side Entrances (minish_mountains_01.png c27..c29, rows 14..15!)
    #    Magenta portal opening quantizes cleanly to c1 (#211010 deep pitch-black cavern depth!)
    out["side_r0_c0"] = qc(27 * 16 + 0, 14 * 16 + 0)
    out["side_r0_c1"] = qc(27 * 16 + 8, 14 * 16 + 0)
    out["side_r0_c2"] = qc(28 * 16 + 0, 14 * 16 + 0)
    out["side_r1_c0"] = qc(27 * 16 + 0, 14 * 16 + 8)
    out["side_r1_c1"] = qc(27 * 16 + 8, 14 * 16 + 8)
    out["side_r1_c2"] = qc(28 * 16 + 0, 14 * 16 + 8)
    out["side_r2_c0"] = qc(27 * 16 + 0, 15 * 16 + 0)
    out["side_r2_c1"] = qc(27 * 16 + 8, 15 * 16 + 0)
    out["side_r2_c2"] = qc(28 * 16 + 0, 15 * 16 + 0)
    out["side_r3_c0"] = qc(27 * 16 + 0, 15 * 16 + 8)
    out["side_r3_c1"] = qc(27 * 16 + 8, 15 * 16 + 8)
    out["side_r3_c2"] = ["11111111"] * 8  # Deep solid volcanic cavern shadow (tt=0x01)

    # 2. 2x2 Minish Cap Craggy Crimson-Cliff Mountain Caves (minish_mountains_01.png c21..c23 center!)
    #    Blend the top cliff brow smoothly into crimson Mt. Crenel cliff rock (zero yellow horizontal seam!)
    crag00 = qc(21 * 16 + 8, 14 * 16 + 0)
    crag01 = qc(22 * 16 + 0, 14 * 16 + 0)
    out["crag_r0_c0"] = [r.replace("7", "6").replace("4", "6").replace("3", "6") if i < 4 else r for i, r in enumerate(crag00)]
    out["crag_r0_c1"] = [r.replace("7", "6").replace("4", "6").replace("3", "6") if i < 4 else r for i, r in enumerate(crag01)]
    out["crag_r1_c0"] = qc(21 * 16 + 8, 14 * 16 + 8)
    out["crag_r1_c1"] = qc(22 * 16 + 0, 14 * 16 + 8)
    out["crag_r2_c0"] = qc(21 * 16 + 8, 15 * 16 + 0)
    out["crag_r2_c1"] = qc(22 * 16 + 0, 15 * 16 + 0)
    out["crag_r3_c0"] = qc(21 * 16 + 8, 15 * 16 + 8)
    out["crag_r3_c1"] = qc(22 * 16 + 0, 15 * 16 + 8)

    # 3. Grand 6x5 Cave of Flames Sanctuary Mine Portal ($B0 0x09 -> $84!)
    # Row y=17: Massive overhanging golden sandstone capstone cornice (from literal c18..c19!)
    out["cof_r0_c0"] = qc(18 * 16 + 0, 14 * 16 + 0)
    out["cof_r0_c1"] = qc(18 * 16 + 8, 14 * 16 + 0)
    out["cof_r0_c2"] = qc(19 * 16 + 0, 14 * 16 + 0)
    out["cof_r0_c3"] = qc(19 * 16 + 8, 14 * 16 + 0)
    # Raised central pediment crown capstone (steps cleanly above cornice with bright sunlit ridge!)
    out["cof_r0_c4"] = [
        "66551111",
        "65147777",
        "51477777",
        "14777447",
        "17744444",
        "14444344",
        "14433333",
        "13332233",
    ]
    out["cof_r0_c5"] = [
        "11111111",
        "77777777",
        "77777777",
        "77744477",
        "44447744",
        "44344444",
        "33333433",
        "33223322",
    ]
    out["cof_r1_c0"] = qc(18 * 16 + 0, 14 * 16 + 8)
    out["cof_r1_c1"] = qc(18 * 16 + 8, 14 * 16 + 8)
    out["cof_r1_c2"] = qc(19 * 16 + 0, 14 * 16 + 8)
    out["cof_r1_c3"] = qc(19 * 16 + 8, 14 * 16 + 8)
    out["cof_r1_c4"] = [
        "13322222",
        "12222221",
        "11111111",
        "55555144",
        "55511474",
        "51144434",
        "14443323",
        "14332221",
    ]
    out["cof_r1_c5"] = [
        "22222222",
        "22222222",
        "11111111",
        "44447774",
        "47747777",
        "44344774",
        "33233443",
        "22212232",
    ]

    # Row y=18: Segmented Minish Cap Stone Sanctuary Columns (literal c18!) + Carved Volcanic Flame Frieze!
    out["cof_r2_c0"] = qc(18 * 16 + 0, 15 * 16 + 0)
    out["cof_r2_c1"] = qc(18 * 16 + 8, 15 * 16 + 0)
    out["cof_r3_c0"] = qc(18 * 16 + 0, 15 * 16 + 8)
    out["cof_r3_c1"] = qc(18 * 16 + 8, 15 * 16 + 8)
    # Recessed crimson stone frieze panel with beveled sandstone frame & volcanic niche
    out["cof_r2_c2"] = [
        "15555555",
        "15111111",
        "15155566",
        "15156664",
        "15156444",
        "15156433",
        "15156332",
        "15155322",
    ]
    out["cof_r2_c3"] = [
        "55555555",
        "11111111",
        "66555551",
        "46655551",
        "44655111",
        "34651551",
        "33651561",
        "23551561",
    ]
    out["cof_r3_c2"] = [
        "15155322",
        "15155221",
        "15155521",
        "15156651",
        "15111111",
        "15555555",
        "12222222",
        "11111111",
    ]
    out["cof_r3_c3"] = [
        "23551561",
        "22551561",
        "22551551",
        "55551111",
        "11111111",
        "55555555",
        "22222222",
        "11111111",
    ]
    # Central Carved Volcanic Flame / Goron Ruby Keystone Relief (left half, mirrored right!)
    out["cof_r2_c4"] = [
        "55551111",
        "11114444",
        "15514774",
        "15614744",
        "15614431",
        "15614315",
        "15613156",
        "15511564",
    ]
    out["cof_r2_c5"] = [
        "11111111",
        "44447777",
        "47777747",
        "44744777",
        "31447777",
        "15147744",
        "56147443",
        "64134433",
    ]
    out["cof_r3_c4"] = [
        "15511564",
        "15613156",
        "15614315",
        "15614431",
        "11114744",
        "55554444",
        "22221111",
        "11111111",
    ]
    out["cof_r3_c5"] = [
        "64134433",
        "56147443",
        "15147744",
        "31447777",
        "44744777",
        "47777747",
        "11111111",
        "11111111",
    ]

    # Row y=19: Heavy Angled Cave of Flames Stone Lintel (literal c27..c28 in solid slots!)
    out["cof_r4_c2"] = qc(27 * 16 + 0, 14 * 16 + 0)
    out["cof_r4_c3"] = qc(27 * 16 + 8, 14 * 16 + 0)
    out["cof_r4_c4"] = qc(28 * 16 + 0, 14 * 16 + 0)
    out["cof_r5_c2"] = qc(27 * 16 + 0, 14 * 16 + 8)
    out["cof_r5_c3"] = qc(27 * 16 + 8, 14 * 16 + 8)
    out["cof_r5_c4"] = qc(28 * 16 + 0, 14 * 16 + 8)

    # Row y=21: Walkable Pitch-Black Mine Doorway + Subtle Grounded Volcanic Threshold (tt=0x00!)
    out["cof_door_walk"] = ["11111111"] * 8
    out["cof_door_floor"] = [
        "11111111",
        "11111111",
        "11111111",
        "11111111",
        "11111111",
        "15111151",
        "52511525",
        "23255232",
    ]

    # 4. Wolf Mask Soft-Ash / Cracked-Earth Dig Spot (Row 5R: 3=sunlit sand, 4=sand, 2=ochre, 1=shadow, 7=dark fissure!)
    #    Matches $9C1 warm sandstone ground seamlessly while showing an unmistakable subtle cracked-ash dig X!
    out["wolf_dig_tl"] = [
        "44445444",
        "44544445",
        "45422124",
        "44217712",
        "42172271",
        "52721127",
        "42127112",
        "42117721",
    ]
    out["wolf_dig_bl"] = [
        "42117721",
        "42127112",
        "45272127",
        "44217271",
        "44521712",
        "44442124",
        "45444454",
        "44445444",
    ]
    return out


def write_gf9_and_update_spec(gf9_chars: dict[str, list[str]]) -> dict[str, Any]:
    """Rewrite Data/graphics/power_shrine/gF9.txt preserving the 6 bridge/track chars byte-identically,
    and update Data/graphics/source_sprite_sheets.json for OOSG worlds [0, 2] + new decoded_sha256.
    """
    orig_lines = GF9_TXT_PATH.read_text(encoding="utf-8").splitlines()
    assert len(orig_lines) == 32 and all(len(ln) == 128 for ln in orig_lines), "Invalid gF9.txt dimensions"
    grid = [[0 if ch == "." else int(ch) for ch in ln] for ln in orig_lines]

    # Sanity-check we never overwrite any of the 6 preserved bridge/track chars!
    for cname, (loc, _tt) in GF9_CHAR_SLOTS.items():
        if loc in GF9_PRESERVED_CHARS:
            raise RuntimeError(f"GF9 slot {cname} collides with preserved bridge/track char 0x{loc:02X}")
        _stamp_8x8(grid, loc, gf9_chars[cname])

    out_lines = ["".join("." if v == 0 else str(v) for v in row) for row in grid]
    GF9_TXT_PATH.write_text("\n".join(out_lines) + "\n", encoding="utf-8")

    raw_bytes = sheet_codec.grid_to_sheet(grid)
    decoded_sha = hashlib.sha256(raw_bytes).hexdigest()

    spec = json.loads(SOURCE_SHEETS_JSON.read_text(encoding="utf-8"))
    found = False
    for entry in spec.get("sheets", []):
        if str(entry.get("global_sheet", "")).upper() in ("0XF9", "F9"):
            entry["decoded_sha256"] = decoded_sha
            entry["worlds"] = [0, 2]
            entry["why"] = (
                "Mt. Crenel & Volcanic Caldera unified Slot-3 sheet ($36-$3F LW world 0 + $B0-$B9 SW world 2): "
                "Minish Cap Cave of Flames 6x5 sanctuary portal, 3x2 stone-lintel side portals, "
                "2x2 craggy crimson-cliff mountain caves, Wolf Mask soft-ash dig spot, and preserved bridges."
            )
            found = True
            break
    if not found:
        raise RuntimeError("Missing 0xF9 entry in Data/graphics/source_sprite_sheets.json")
    SOURCE_SHEETS_JSON.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
    return {"gF9_decoded_sha256": decoded_sha, "gF9_chars_written": len(GF9_CHAR_SLOTS), "worlds": [0, 2]}


def extract_chars_from_reference(rom_bytes: bytes) -> dict[str, dict[str, list[str]]]:
    """Extract all deterministic Pass 4 8x8 3BPP tiles literally from minish_mountains_01.png + specs."""
    m1_path = MC_REF_DIR / "minish_mountains_01.png"
    if not m1_path.is_file():
        raise FileNotFoundError(f"Minish Cap reference missing: {m1_path}")
    m1 = Image.open(m1_path).convert("RGBA")

    _, _, entries = lnl.read_native_directory(rom_bytes, experimental_page_tile16=True)
    pc_b0 = lnl.pc(entries[411][0]) + (0xB0 - 0x80) * 256
    pal_b0 = [sic.bgr555_to_rgb(sic.read_u16(rom_bytes, pc_b0 + i * 2)) for i in range(128)]
    b0_5R = sic.palette8_for_subpal(pal_b0, 5, True)
    pal_2R = [(0, 0, 0)] + list(MT_CRENEL_AUX_PAL_3_RGB[0:7])
    pal_vine = [(0, 0, 0)] + list(MT_CRENEL_AUX_PAL_3_RGB[14:21])

    q2 = lambda x, y: _quantize_tile8(m1, x, y, pal_2R, CRIMSON_2R_MAP)
    q5 = lambda x, y: _quantize_tile8(m1, x, y, b0_5R, SAND_5R_MAP)
    qv = lambda x, y: _quantize_tile8(m1, x, y, pal_vine, MC_VINE_MAP)

    # Literal 1:1 Capcom Minish Cap Climbing Vine from minish_mountains_01.png col 21!
    # - Top-Rock Crest (y=8..15): vine curving cleanly over bare golden-ochre sandstone plateau rim!
    # - Mid S-Curve Body (y=16..23): chunky asymmetric Capcom S-winding vine over deep crimson cliff!
    # - Grounded Base (y=40..47): vine stalk rooting down into sandstone cliff foot touching y=15!
    vine_mc_tl = qv(21 * 16 + 0, 16)
    vine_mc_tr = qv(21 * 16 + 8, 16)
    vine_rock_rim_l = qv(21 * 16 + 0, 8)
    vine_rock_rim_r = qv(21 * 16 + 8, 8)
    vine_base_bl = qv(21 * 16 + 0, 40)
    vine_base_br = qv(21 * 16 + 8, 40)
    # Add crisp 1px dark root contact line at y=7 (tile y=15) directly under the vine stalk so it grounds cleanly!
    vine_base_bl[7] = vine_base_bl[7][:5] + "111"
    vine_base_br[7] = "1111" + vine_base_br[7][4:]

    sh31 = {
        # Improved rounded sunlit sandstone-to-terracotta cliff top shoulder (m1 col 15 row 3 y=2..9)
        # gives a bold, unmistakable Mt. Crenel rounded cap transitioning smoothly from warm Row 2L plateau tops!
        "cliff_top_tl":    q2(19 * 16 + 0, 0 * 16 + 0),
        "cliff_top_tr":    q2(19 * 16 + 8, 0 * 16 + 0),
        "cliff_face_tl":   q2(15 * 16 + 0, 1 * 16 + 0),
        "cliff_face_tr":   q2(15 * 16 + 8, 1 * 16 + 0),
        "cliff_face_bl":   q2(15 * 16 + 0, 1 * 16 + 8),
        "cliff_face_br":   q2(15 * 16 + 8, 1 * 16 + 8),
        "cliff_shelf_tl":  q2(15 * 16 + 0, 3 * 16 + 4),
        "cliff_shelf_tr":  q2(15 * 16 + 8, 3 * 16 + 4),
        "vine_rock_rim_r": vine_rock_rim_r,
        "vine_rock_rim_l": vine_rock_rim_l,
        "climb_wall_tl":   q2(15 * 16 + 0, 13 * 16 + 0),
        "climb_wall_bl":   q2(15 * 16 + 0, 13 * 16 + 8),
        "climb_top_q":     q2(19 * 16 + 0, 0 * 16 + 0),
        "vine_base_br":    vine_base_br,
    }

    sh32 = {
        "cliff_bot_bl":    q2(15 * 16 + 0, 4 * 16 + 8),
        "cliff_bot_br":    q2(15 * 16 + 8, 4 * 16 + 8),
        "cliff_side_tl":   q2(12 * 16 + 0, 1 * 16 + 0),
        "cliff_side_bl":   q2(12 * 16 + 0, 1 * 16 + 8),
        "cliff_sw_tl":     q2(12 * 16 + 0, 4 * 16 + 0),
        "cliff_sw_bl":     q2(12 * 16 + 0, 4 * 16 + 8),
        "cliff_nw_tl":     q2(12 * 16 + 0, 0 * 16 + 0),
        "cliff_n_rim":     q2(14 * 16 + 0, 0 * 16 + 8),
        "pointy_tl":       q2(12 * 16 + 0, 10 * 16 + 0),
        "pointy_bl":       q2(12 * 16 + 0, 10 * 16 + 8),
        "cave_arch_tl":    q2(21 * 16 + 8, 14 * 16 + 0),
        "cave_jamb_bl":    q2(21 * 16 + 8, 15 * 16 + 8),
        "vine_mc_tr":      vine_mc_tr,
        "step_edge_top":   q5(18 * 16 + 8, 11 * 16 + 0),
        "step_edge_bot":   q5(18 * 16 + 8, 11 * 16 + 8),
        "step_mid_top":    q5(19 * 16 + 0, 11 * 16 + 0),
        "step_mid_bot":    q5(19 * 16 + 0, 11 * 16 + 8),
        "sand_peb_tl":     q5(12 * 16 + 0, 11 * 16 + 0),
        "sand_peb_tr":     q5(12 * 16 + 8, 11 * 16 + 0),
    }

    sh3c = {
        "vine_base_bl":    vine_base_bl,
        "vine_grass_rim":  _build_grass_rim_vine_8x8(),
        "vine_mc_tl":      vine_mc_tl,
    }

    sh96 = _build_lava_shore_chars_8x8()
    shf9 = _build_gf9_chars_from_reference(m1, pal_2R)

    return {
        "0x31": sh31,
        "0x32": sh32,
        "0x3C": sh3c,
        "0x96": sh96,
        "0xF9": shf9,
    }


def load_canonical_chars() -> dict[int, dict[str, list[str]]]:
    doc = json.loads(CANONICAL_CHARS_JSON.read_text(encoding="utf-8"))
    return {int(k, 16): v for k, v in doc["sheets"].items()}


def _stamp_8x8(grid: list[list[int]], local_char: int, rows: list[str]) -> None:
    col, row = local_char & 15, local_char >> 4
    ox, oy = col * 8, row * 8
    assert len(rows) == 8
    for dy, line in enumerate(rows):
        assert len(line) == 8
        for dx, ch in enumerate(line):
            v = int(ch)
            assert 0 <= v <= 7
            grid[oy + dy][ox + dx] = v


def _verify_private_palette_slots_free(rom: bytes, entries_map: dict[int, tuple[int, int]]) -> None:
    """Fail-closed: verify MainPal 11 ($0B), AuxPal 43 ($2B) & AreaPal 0x03 are unused by all non-Mt.-Crenel maps."""
    rev5_mp_pc = lnl.pc(entries_map[2][0])
    rev5_ap_pc = lnl.pc(entries_map[31][0])
    owned = set(LW_MT_CRENEL_AREAS) | set(SW_CALDERA_AREAS)
    for m in range(0xC0):
        if m in owned:
            continue
        mp_r5 = rom[rev5_mp_pc + m]
        mp_leg = rom[sic.PC_ZS_MAIN_PAL_ARR + m] if m < 0xA0 else 0
        if mp_leg == MT_CRENEL_MAIN_PAL_ID or mp_r5 == MT_CRENEL_MAIN_PAL_ID:
            raise RuntimeError(f"MainPal {MT_CRENEL_MAIN_PAL_ID} already used by area 0x{m:02X}")
        aps = [rom[rev5_ap_pc + m]]
        if m < 0xA0:
            aps.append(rom[PC_AREA_PAL_NEW + m])
        if m < 0x80:
            aps.append(rom[sic.PC_AREA_PAL + m])
        for ap in aps:
            if ap == MT_CRENEL_AREA_PAL_ID:
                raise RuntimeError(f"AreaPal 0x{MT_CRENEL_AREA_PAL_ID:02X} already used by area 0x{m:02X}")
            p1, p2 = rom[sic.PC_PAL_GROUP + ap * 4], rom[sic.PC_PAL_GROUP + ap * 4 + 1]
            if p1 == MT_CRENEL_AUX1_PAL_ID or p2 == MT_CRENEL_AUX1_PAL_ID:
                raise RuntimeError(f"AuxPal {MT_CRENEL_AUX1_PAL_ID} already used by area 0x{m:02X} (AreaPal 0x{ap:02X})")


def patch_mt_crenel_art(
    rom: bytearray,
    *,
    chars_by_sheet: dict[int, dict[str, list[str]]] | None = None,
    entries_map: dict[int, tuple[int, int]] | None = None,
) -> dict[str, Any]:
    """Pack Sheets $31/$32/$3C/$96 into ASM-unowned Bank $5C (0x2E4000..0x2E6FFF),
    write 78 Tile16 defs into PC_MAP16_EXPANDED, and install the Private Unified Mt. Crenel
    Biome Palette (MainPal 11, AuxPal 43, AreaPal 0x03, CustomBG 0x194D) across all 8 maps
    ($36-$3F + $B0-$B9) while preserving SW $B0-$B9 Row 7L volcanic magma polish!
    """
    if chars_by_sheet is None:
        chars_by_sheet = load_canonical_chars()
    if entries_map is None:
        _, _, entries_map = lnl.read_native_directory(bytes(rom), experimental_page_tile16=True)

    # 1. Verify Bank $5C mid-window empty & private palette slots free
    nz = sum(1 for b in rom[PACK_PC_START:PACK_PC_END] if b not in (0x00, 0xFF))
    if nz != 0:
        raise RuntimeError(
            f"Bank $5C pack window 0x{PACK_PC_START:06X}..0x{PACK_PC_END:06X} not empty ({nz} B)"
        )
    _verify_private_palette_slots_free(bytes(rom), entries_map)

    # 2. Verify native OverworldTileTypes match expected semantics (0 PC_TILETYPE edits!)
    pc_tt = 0x071459
    for sh_id, slots in SHEET_CHAR_SLOTS.items():
        base = SHEET_BASE_CHAR[sh_id]
        for cname, (loc, exp_tt) in slots.items():
            actual_tt = rom[pc_tt + base + loc]
            if actual_tt != exp_tt:
                raise RuntimeError(
                    f"Sheet ${sh_id:02X}[{loc:02X}] ({cname}) tt=0x{actual_tt:02X} != expected 0x{exp_tt:02X}"
                )
    for cname, (loc, exp_tt) in GF9_CHAR_SLOTS.items():
        actual_tt = rom[pc_tt + SHEET_BASE_CHAR[0xF9] + loc]
        if actual_tt != exp_tt:
            raise RuntimeError(
                f"Sheet $F9[{loc:02X}] ({cname}) tt=0x{actual_tt:02X} != expected 0x{exp_tt:02X}"
            )

    # 3. Stamp 8x8 chars, LZ2 compress, verify round-trip, and pack into Bank $5C
    cursor = PACK_PC_START
    packed_meta: dict[str, Any] = {}
    for sh_id in (0x31, 0x32, 0x3C, 0x96):
        raw_orig, _ = sheet_table.decomp(bytes(rom), sheet_table.ptr(bytes(rom), sh_id))
        grid = sheet_codec.sheet_to_grid(raw_orig)
        for cname, (loc, _tt) in SHEET_CHAR_SLOTS[sh_id].items():
            _stamp_8x8(grid, loc, chars_by_sheet[sh_id][cname])
        new_raw = sheet_codec.grid_to_sheet(grid)
        comp = lz2.compress(new_raw)
        dec, used_len = lz2.decompress(comp, 0)
        if dec != new_raw or used_len != len(comp):
            raise RuntimeError(f"Sheet ${sh_id:02X} LZ2 round-trip verification failed")

        if cursor + len(comp) > PACK_PC_END:
            raise RuntimeError(
                f"Sheet ${sh_id:02X} ({len(comp)} B) overflows Bank $5C pack window"
            )
        rom[cursor : cursor + len(comp)] = comp
        snes_bank = 0x80 | (cursor // 0x8000)
        snes_addr = 0x8000 | (cursor & 0x7FFF)
        hi, lo = (snes_addr >> 8) & 0xFF, snes_addr & 0xFF
        for tb, th, tl in (
            (sheet_table.pc(sheet_table.TBL_BANK), sheet_table.pc(sheet_table.TBL_HIGH), sheet_table.pc(sheet_table.TBL_LOW)),
            (sheet_table.pc(sheet_table.NEW_BANK), sheet_table.pc(sheet_table.NEW_HIGH), sheet_table.pc(sheet_table.NEW_LOW)),
        ):
            rom[tb + sh_id] = snes_bank
            rom[th + sh_id] = hi
            rom[tl + sh_id] = lo

        packed_meta[f"0x{sh_id:02X}"] = {
            "pc_start": f"0x{cursor:06X}",
            "pc_end": f"0x{cursor + len(comp):06X}",
            "snes": f"${snes_bank:02X}:{snes_addr:04X}",
            "comp_bytes": len(comp),
            "raw_sha256": hashlib.sha256(new_raw).hexdigest(),
            "comp_sha256": hashlib.sha256(comp).hexdigest(),
            "chars_written": len(SHEET_CHAR_SLOTS[sh_id]),
        }
        cursor = (cursor + len(comp) + 15) & ~15

    # 4. Write all 78 Tile16 definitions into PC_MAP16_EXPANDED
    t16_defs = build_tile16_definitions()
    for tid, quads in t16_defs.items():
        off = sic.PC_MAP16_EXPANDED + tid * 8
        for qi, q in enumerate(quads):
            struct.pack_into("<H", rom, off + qi * 2, q & 0xFFFF)

    # 5. Install Private Unified Mt. Crenel Biome Palette (MainPal 11, AuxPal 43, AreaPal 0x03)
    # 5a. Extended MainPal 11 ($0B) @ PC 0x22F55E (70B, Overworld/aux_palette_extension.asm)
    mp8_pc = PC_EXT_MAIN_PAL + (MT_CRENEL_MAIN_PAL_ID - 6) * 70
    for i, w in enumerate(MT_CRENEL_MAIN_PAL_8_WORDS):
        struct.pack_into("<H", rom, mp8_pc + i * 2, w)

    # 5b. Extended AuxPal 43 ($2B) @ PC 0x22FCC6 (42B, Overworld/aux_palette_extension.asm)
    aux3_pc = (
        sic.PC_OW_AUX_PAL + MT_CRENEL_AUX1_PAL_ID * 42
        if MT_CRENEL_AUX1_PAL_ID < 20
        else PC_EXT_AUX_PAL + (MT_CRENEL_AUX1_PAL_ID - 20) * 42
    )
    for i, w in enumerate(MT_CRENEL_AUX_PAL_3_WORDS):
        struct.pack_into("<H", rom, aux3_pc + i * 2, w)

    # 5c. Built-in AreaPal / palGroup 0x03 = [Aux1=43, Aux2=10 (Crenel Steps!), Anim=7 (Water!), $FF]
    pg3_pc = sic.PC_PAL_GROUP + MT_CRENEL_AREA_PAL_ID * 4
    rom[pg3_pc : pg3_pc + 4] = bytes([
        MT_CRENEL_AUX1_PAL_ID, MT_CRENEL_AUX2_PAL_ID, MT_CRENEL_ANIM_PAL_ID, 0xFF
    ])

    # 5d. Bind LW $36/$37/$3E/$3F across legacy + ZSv3 + Rev 5 tables (Graveyard pattern!)
    #     AND bind Slot 3 = 0xF9 (OOSG World 0) so LW $36-$3F share Cave of Flames / Craggy Cave / Wolf Dig Sheet $F9!
    rev5_gfx_pc = lnl.pc(entries_map[6][0])
    rev5_bg_pc = lnl.pc(entries_map[1][0])
    rev5_mp_pc = lnl.pc(entries_map[2][0])
    rev5_ap_pc = lnl.pc(entries_map[31][0])
    for area in LW_MT_CRENEL_AREAS:
        rom[sic.PC_ZS_TILE_GFX_ARR + area * 8 + 3] = 0xF9
        rom[rev5_gfx_pc + area * 8 + 3] = 0xF9
        struct.pack_into("<H", rom, sic.PC_ZS_CUSTOM_BG_PAL + area * 2, MT_CRENEL_CUSTOM_BG_WORD)
        struct.pack_into("<H", rom, rev5_bg_pc + area * 2, MT_CRENEL_CUSTOM_BG_WORD)
        rom[sic.PC_ZS_MAIN_PAL_ARR + area] = MT_CRENEL_MAIN_PAL_ID
        rom[rev5_mp_pc + area] = MT_CRENEL_MAIN_PAL_ID
        rom[sic.PC_AREA_PAL + area] = MT_CRENEL_AREA_PAL_ID
        rom[PC_AREA_PAL_NEW + area] = MT_CRENEL_AREA_PAL_ID
        rom[rev5_ap_pc + area] = MT_CRENEL_AREA_PAL_ID

    # 5e. Sync SW $B0/$B1/$B8/$B9 direct 128-color CGRAM tables (entries[411]) with MainPal 11
    #     (Rows 2L..6L) + AuxPal 43 (Rows 2R..4R) + CustomBG 0x194D + 14-byte Row 7L Magma Polish,
    #     strictly preserving Row 5R (Crenel Sandstone Steps!), Row 6R, and Row 7R!
    pal_base_pc = lnl.pc(entries_map[411][0])
    sw_pal_edits: list[dict[str, Any]] = []
    for area in SW_CALDERA_AREAS:
        pc_area = pal_base_pc + (area - 0x80) * 256
        # Update color 0 backdrop across all 8 rows for clean consistency
        for row_idx in range(8):
            struct.pack_into("<H", rom, pc_area + (row_idx * 16) * 2, MT_CRENEL_CUSTOM_BG_WORD)
        # Rows 2L..6L (35 words from MainPal 11)
        for r in range(5):
            for c in range(7):
                struct.pack_into("<H", rom, pc_area + ((r + 2) * 16 + 1 + c) * 2, MT_CRENEL_MAIN_PAL_8_WORDS[r * 7 + c])
        # Rows 2R..4R (21 words from AuxPal 3)
        for r in range(3):
            for c in range(7):
                struct.pack_into("<H", rom, pc_area + ((r + 2) * 16 + 9 + c) * 2, MT_CRENEL_AUX_PAL_3_WORDS[r * 7 + c])
        # Row 7L (14-byte volcanic magma polish, colors 1..7)
        for c in range(1, 8):
            struct.pack_into("<H", rom, pc_area + (7 * 16 + c) * 2, POLISHED_7L_WORDS[c])
        # Sync Rev 5 metadata mirrors for $B0/$B1/$B8/$B9 BG color
        struct.pack_into("<H", rom, rev5_bg_pc + area * 2, MT_CRENEL_CUSTOM_BG_WORD)
        sw_pal_edits.append({
            "area": f"0x{area:02X}",
            "pc_cgram": f"0x{pc_area:06X}",
            "row7l": [f"0x{w:04X}" for w in POLISHED_7L_WORDS],
        })

    return {
        "pack_window_pc": f"0x{PACK_PC_START:06X}..0x{PACK_PC_END:06X}",
        "pack_used_bytes": cursor - PACK_PC_START,
        "pack_headroom_bytes": PACK_PC_END - cursor,
        "sheets": packed_meta,
        "tile16_count": len(t16_defs),
        "private_biome_palette": {
            "main_pal_id": MT_CRENEL_MAIN_PAL_ID,
            "main_pal_pc": f"0x{mp8_pc:06X}",
            "aux1_pal_id": MT_CRENEL_AUX1_PAL_ID,
            "aux1_pal_pc": f"0x{aux3_pc:06X}",
            "aux2_pal_id": MT_CRENEL_AUX2_PAL_ID,
            "area_pal_id": f"0x{MT_CRENEL_AREA_PAL_ID:02X}",
            "custom_bg": f"0x{MT_CRENEL_CUSTOM_BG_WORD:04X}",
            "lw_areas": [f"0x{a:02X}" for a in LW_MT_CRENEL_AREAS],
            "sw_areas": sw_pal_edits,
        },
    }


def render_tile16_audit_board(rom_bytes: bytes, chars_by_sheet: dict[int, dict[str, list[str]]], out_path: Path) -> None:
    """Render a 4x visual audit contact sheet comparing Literal MC Vine donor side-by-side
    plus all 37 Tile16s & multi-tile assembly under our new unified Mt. Crenel Biome Palette!
    """
    _, _, entries = lnl.read_native_directory(rom_bytes, experimental_page_tile16=True)
    rom = bytearray(rom_bytes)
    patch_mt_crenel_art(rom, chars_by_sheet=chars_by_sheet, entries_map=entries)

    pc_b0 = lnl.pc(entries[411][0]) + (0xB0 - 0x80) * 256
    pal_b0 = [sic.bgr555_to_rgb(sic.read_u16(bytes(rom), pc_b0 + i * 2)) for i in range(128)]
    pal_15 = sic.decode_overworld_palette_128(bytes(rom), 0x15)

    char_px: dict[int, list[list[int]]] = {}
    for sh_id in (0x31, 0x32, 0x3C, 0x96):
        base = SHEET_BASE_CHAR[sh_id]
        raw, _ = sheet_table.decomp(bytes(rom), sheet_table.ptr(bytes(rom), sh_id))
        g = sheet_codec.sheet_to_grid(raw)
        for c in range(0x40):
            col, row = c & 15, c >> 4
            char_px[base + c] = [g[row * 8 + dy][col * 8 : col * 8 + 8] for dy in range(8)]
    if GF9_TXT_PATH.is_file():
        f9_lines = GF9_TXT_PATH.read_text(encoding="utf-8").splitlines()
        g_f9 = [[0 if ch == "." else int(ch) for ch in ln] for ln in f9_lines]
        for c in range(0x40):
            col, row = c & 15, c >> 4
            char_px[SHEET_BASE_CHAR[0xF9] + c] = [g_f9[row * 8 + dy][col * 8 : col * 8 + 8] for dy in range(8)]

    t16_defs = build_tile16_definitions()
    t16_defs[0x0F80] = tuple(struct.unpack_from("<4H", rom, sic.PC_MAP16_EXPANDED + 0x0F80 * 8))

    def render_t16(tid: int, pal128: list[tuple[int, int, int]]) -> Image.Image:
        im = Image.new("RGB", (16, 16), (0, 0, 0))
        px = im.load()
        for qi, q in enumerate(t16_defs[tid]):
            ch, pal = q & 0x3FF, (q >> 10) & 7
            hf, vf = bool(q & 0x4000), bool(q & 0x8000)
            hi = (ch // 0x40) in sic.HIGH_PALETTE_SLOTS
            p8 = sic.palette8_for_subpal(pal128, pal, hi)
            g8 = char_px[ch]
            ox, oy = (qi & 1) * 8, (qi >> 1) * 8
            for y in range(8):
                sy = 7 - y if vf else y
                for x in range(8):
                    sx = 7 - x if hf else x
                    px[ox + x, oy + y] = p8[g8[sy][sx]]
        return im

    canvas = Image.new("RGB", (1180, 620), (18, 20, 26))
    d = ImageDraw.Draw(canvas)
    d.text((14, 10), "PASS 4 - UNIFIED MT. CRENEL BIOME PALETTE (MainPal 11 + AuxPal 43) & LITERAL 1:1 MINISH CAP VINES (4x)", fill=(255, 224, 128))

    # Row 1: Unified Cliff + Steps + Climb Wall + Literal MC Vine Assembly (4x = 64x64/tile)
    cliff_grid = [
        [T16_MC_CLIFF_NW,    T16_MC_CLIFF_TOP,  T16_MC_STEP_L,     T16_MC_STEP_M,     T16_MC_STEP_R,     T16_MC_CLIFF_TOP,   T16_MC_CLIMB_TOP, T16_VINE_TOP_ROCK, T16_MC_CLIFF_NE],
        [T16_MC_CLIFF_SIDEW, T16_MC_CLIFF_FACE, T16_MC_STEP_L,     T16_MC_STEP_M,     T16_MC_STEP_R,     T16_MC_CLIFF_FACE,  T16_MC_CLIMB_MID, T16_VINE_MID,      T16_MC_CLIFF_SIDEE],
        [T16_MC_CLIFF_SIDEW, T16_MC_CLIFF_SHELF,T16_MC_STEP_L,     T16_MC_STEP_M,     T16_MC_STEP_R,     T16_MC_CLIFF_SHELF, T16_MC_CLIMB_MID, T16_VINE_MID,      T16_MC_CLIFF_SIDEE],
        [T16_MC_CLIFF_SW,    T16_MC_CLIFF_BOT,  T16_MC_STEP_L,     T16_MC_STEP_M,     T16_MC_STEP_R,     T16_MC_CLIFF_BOT,   T16_MC_CLIMB_BOT, T16_VINE_BASE,     T16_MC_CLIFF_SE],
    ]
    d.text((14, 38), "A. Mt. Crenel Cliff + Crenel Steps (5R) + Climb ($22) + Literal 1:1 MC Vine (4x)", fill=(255, 224, 128))
    # Draw simulated Row 2L plateau top band directly above cliffs to test cliff-top cohesion!
    c_top = sic.bgr555_to_rgb(MT_CRENEL_MAIN_PAL_8_WORDS[6])
    d.rectangle([14, 60, 14 + 9 * 64 - 1, 92], fill=c_top)
    d.text((22, 68), "Row 2L Plateau Top ($152 #bd844a)", fill=(33, 16, 16))
    for gy, r in enumerate(cliff_grid):
        for gx, tid in enumerate(r):
            canvas.paste(render_t16(tid, pal_b0).resize((64, 64), Image.NEAREST), (14 + gx * 64, 92 + gy * 64))

    # Literal MC Donor vs SNES 3BPP Vine Side-by-Side!
    m1_path = MC_REF_DIR / "minish_mountains_01.png"
    d.text((610, 38), "B. Literal MC Donor vs SNES 3BPP Vine (4x)", fill=(140, 245, 140))
    if m1_path.is_file():
        donor = Image.open(m1_path).convert("RGB").crop((21 * 16, 8, 22 * 16, 48))
        canvas.paste(donor.resize((64, 160), Image.NEAREST), (620, 92))
        d.text((612, 260), "MC Donor", fill=(190, 220, 240))
    for gy, tid in enumerate((T16_VINE_TOP_ROCK, T16_VINE_MID, T16_VINE_MID, T16_VINE_BASE)):
        canvas.paste(render_t16(tid, pal_b0).resize((64, 64), Image.NEAREST), (704, 92 + gy * 64))
    d.text((700, 354), "SNES Rock", fill=(190, 220, 240))
    for gy, tid in enumerate((T16_VINE_TOP_GRASS, T16_VINE_MID, T16_VINE_MID, T16_VINE_BASE)):
        canvas.paste(render_t16(tid, pal_15).resize((64, 64), Image.NEAREST), (788, 92 + gy * 64))
    d.text((782, 354), "SNES $15", fill=(190, 220, 240))

    # Lava pool sanity check
    lava_grid = [
        [T16_LAVA_TL, T16_LAVA_N,   T16_LAVA_N,   T16_LAVA_TR],
        [T16_LAVA_W,  0x0F80,       T16_LAVA_OTL, T16_LAVA_E],
        [T16_LAVA_W,  T16_LAVA_OBL, 0x0F80,       T16_LAVA_E],
        [T16_LAVA_BL, T16_LAVA_S,   T16_LAVA_S,   T16_LAVA_BR],
    ]
    d.text((884, 38), "C. Sunken Lava + Row 7L", fill=(255, 165, 100))
    for gy, r in enumerate(lava_grid):
        for gx, tid in enumerate(r):
            canvas.paste(render_t16(tid, pal_b0).resize((64, 64), Image.NEAREST), (884 + gx * 64, 92 + gy * 64))

    # Palette Swatches at bottom (MainPal 11 Row 2L + Row 6L, AuxPal 43 Row 2R + Row 4R, Row 7L)
    y_sw = 400
    d.text((14, y_sw), "PRIVATE BIOME PALETTE SWATCHES (MainPal 11 @ 0x22F55E + AuxPal 43 @ 0x22FCC6 + Row 7L @ entries[411]):", fill=(255, 224, 128))
    swatch_rows = [
        ("MainPal 11 Row 2L (Plateau Tops)", MT_CRENEL_MAIN_PAL_8_WORDS[0:7]),
        ("AuxPal 43 Row 2R (Cliff Faces)",   MT_CRENEL_AUX_PAL_3_WORDS[0:7]),
        ("Row 6L/4R (Literal MC Vines)",    MT_CRENEL_MAIN_PAL_8_WORDS[28:35]),
        ("Row 7L    ($B0 Magma Polish)",    POLISHED_7L_WORDS[1:8]),
    ]
    for ri, (lbl, ws) in enumerate(swatch_rows):
        ry = y_sw + 28 + ri * 42
        d.text((14, ry + 6), lbl, fill=(210, 225, 240))
        for ci, w in enumerate(ws):
            rgb = sic.bgr555_to_rgb(w)
            sx = 310 + ci * 86
            d.rectangle([sx, ry, sx + 74, ry + 24], fill=rgb, outline=(100, 110, 130))
            d.text((sx + 4, ry + 26), f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}", fill=(160, 175, 195))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)

    # Also emit Pass 4 Portals / Crimson Caves / Wolf Dig 4x Audit Board alongside out_path!
    p4_path = out_path.with_name("audit_p4_portals_4x.png")
    p4 = Image.new("RGB", (1260, 560), (18, 20, 26))
    dp = ImageDraw.Draw(p4)
    dp.text((14, 10), "PASS 4 SHEET $F9 AUDIT (4x) - CAVE OF FLAMES 6x5 PORTAL, 3x2 SIDE MINE ENTRANCE, 2x2 CRAGGY CRIMSON CAVE & WOLF DIG SPOT", fill=(255, 224, 128))

    # A. 6x5 Grand Cave of Flames Portal + 4-wide Crenel Steps underneath (4x = 384x384!)
    dp.text((14, 38), "A. $B0 0x09 Cave of Flames 6x5 Portal + Crenel Steps (4x)", fill=(140, 245, 160))
    for gy, row_tids in enumerate(COF_PORTAL_GRID_6X5):
        for gx, tid in enumerate(row_tids):
            p4.paste(render_t16(tid, pal_b0).resize((64, 64), Image.NEAREST), (14 + gx * 64, 62 + gy * 64))
    step_row = (T16_MC_CLIFF_TOP, T16_MC_STEP_L, T16_MC_STEP_M, T16_MC_STEP_M, T16_MC_STEP_R, T16_MC_CLIFF_TOP)
    for gx, tid in enumerate(step_row):
        p4.paste(render_t16(tid, pal_b0).resize((64, 64), Image.NEAREST), (14 + gx * 64, 62 + 5 * 64))

    # B. 3x2 Stone-Lintel Side Mine Entrance (0xFF3..0xFF8) surrounded by Mt. Crenel Crimson Cliffs!
    dp.text((430, 38), "B. 3x2 Stone-Lintel Side Portal (0xFF3..0xFF8, 4x)", fill=(140, 245, 160))
    side_ctx = [
        [T16_MC_CLIFF_NW,    T16_MC_CLIFF_TOP, T16_MC_CLIFF_TOP, T16_MC_CLIFF_TOP, T16_MC_CLIFF_NE],
        [T16_MC_CLIFF_SIDEW, 0x0FF3,           0x0FF4,           0x0FF5,           T16_MC_CLIFF_SIDEE],
        [T16_MC_CLIFF_SW,    0x0FF6,           0x0FF7,           0x0FF8,           T16_MC_CLIFF_SE],
    ]
    for gy, r in enumerate(side_ctx):
        for gx, tid in enumerate(r):
            p4.paste(render_t16(tid, pal_b0).resize((64, 64), Image.NEAREST), (430 + gx * 64, 62 + gy * 64))

    # C. 2x2 Craggy Crimson-Cliff Mountain Cave (0x04F6/0x04FF/0x0527/0x0549) surrounded by Mt. Crenel Crimson Cliffs!
    dp.text((780, 38), "C. 2x2 Craggy Crimson Cave ($36 0x1B/0x5E, 4x)", fill=(140, 245, 160))
    crag_ctx = [
        [T16_MC_CLIFF_NW,    T16_MC_CLIFF_TOP,    T16_MC_CLIFF_TOP,    T16_MC_CLIFF_NE],
        [T16_MC_CLIFF_SIDEW, T16_MC_CRAG_CAVE_TL, T16_MC_CRAG_CAVE_TR, T16_MC_CLIFF_SIDEE],
        [T16_MC_CLIFF_SW,    T16_MC_CRAG_CAVE_BL, T16_MC_CRAG_CAVE_BR, T16_MC_CLIFF_SE],
    ]
    for gy, r in enumerate(crag_ctx):
        for gx, tid in enumerate(r):
            p4.paste(render_t16(tid, pal_b0).resize((64, 64), Image.NEAREST), (780 + gx * 64, 62 + gy * 64))

    # D. Wolf Mask Soft-Ash Dig Spot (0x0FF2) surrounded by pebbled sandstone (0x0EC5) + Literal Donors!
    dp.text((430, 290), "D. Wolf Mask Soft-Ash Dig Spot (0x0FF2, 4x)", fill=(255, 200, 120))
    dig_ctx = [
        [T16_MC_SAND_PEB, T16_MC_SAND_PEB,   T16_MC_SAND_PEB],
        [T16_MC_SAND_PEB, T16_WOLF_DIG_SPOT, T16_MC_SAND_PEB],
        [T16_MC_SAND_PEB, T16_MC_SAND_PEB,   T16_MC_SAND_PEB],
    ]
    for gy, r in enumerate(dig_ctx):
        for gx, tid in enumerate(r):
            p4.paste(render_t16(tid, pal_b0).resize((64, 64), Image.NEAREST), (430 + gx * 64, 316 + gy * 64))

    if m1_path.is_file():
        dp.text((660, 290), "E. Literal MC Donors (c18..20, c21..23, c27..29 @ 3x)", fill=(190, 225, 250))
        m1_rgb = Image.open(m1_path).convert("RGB")
        dp_c = m1_rgb.crop((18 * 16, 14 * 16, 30 * 16, 16 * 16)).resize((12 * 16 * 3, 2 * 16 * 3), Image.NEAREST)
        p4.paste(dp_c, (660, 316))

    p4.save(p4_path)


def main() -> int:
    ap = argparse.ArgumentParser(description="Build & verify Mt. Crenel 3BPP overworld art & biome palette pack.")
    ap.add_argument("--rom", type=Path, help="Read-only base ROM (needed for --rebuild-from-ref or --audit-png).")
    ap.add_argument("--rebuild-from-ref", action="store_true", help="Regenerate Data/graphics/overworld/mt_crenel/mt_crenel_ow_chars.json, gF9.txt & source_sprite_sheets.json.")
    ap.add_argument("--check", action="store_true", help="Verify canonical JSON & Sheet $F9 structure and integrity.")
    ap.add_argument("--audit-png", type=Path, help="Write 4x visual audit contact sheets to this path.")
    args = ap.parse_args()

    if args.rebuild_from_ref:
        if args.rom is None:
            raise SystemExit("--rom is required for --rebuild-from-ref")
        rom_bytes = args.rom.read_bytes()
        extracted = extract_chars_from_reference(rom_bytes)
        gf9_meta = write_gf9_and_update_spec(extracted["0xF9"])
        payload = {
            "version": 4,
            "pack_window_pc": f"0x{PACK_PC_START:06X}..0x{PACK_PC_END:06X}",
            "main_pal_id": MT_CRENEL_MAIN_PAL_ID,
            "aux1_pal_id": MT_CRENEL_AUX1_PAL_ID,
            "area_pal_id": f"0x{MT_CRENEL_AREA_PAL_ID:02X}",
            "custom_bg_word": f"0x{MT_CRENEL_CUSTOM_BG_WORD:04X}",
            "main_pal_8_words": [f"0x{w:04X}" for w in MT_CRENEL_MAIN_PAL_8_WORDS],
            "aux_pal_3_words": [f"0x{w:04X}" for w in MT_CRENEL_AUX_PAL_3_WORDS],
            "polished_7l_words": [f"0x{w:04X}" for w in POLISHED_7L_WORDS],
            "gF9": gf9_meta,
            "sheets": extracted,
        }
        CANONICAL_DATA_DIR.mkdir(parents=True, exist_ok=True)
        CANONICAL_CHARS_JSON.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"[ok] Wrote Pass 4 canonical 3BPP char & palette specs ({sum(len(v) for v in extracted.values())} chars) + gF9.txt ({gf9_meta['gF9_decoded_sha256'][:16]}): {CANONICAL_CHARS_JSON}")

    chars = load_canonical_chars()
    total = 0
    for sh_id, slots in SHEET_CHAR_SLOTS.items():
        assert sh_id in chars, f"Missing sheet 0x{sh_id:02X}"
        for cname in slots:
            rows = chars[sh_id][cname]
            assert len(rows) == 8 and all(len(r) == 8 and all(c in "01234567" for c in r) for r in rows), f"Invalid 8x8 grid {sh_id:02X}:{cname}"
            total += 1
    assert 0xF9 in chars, "Missing sheet 0xF9"
    for cname in GF9_CHAR_SLOTS:
        rows = chars[0xF9][cname]
        assert len(rows) == 8 and all(len(r) == 8 and all(c in "01234567" for c in r) for r in rows), f"Invalid 8x8 grid F9:{cname}"
        total += 1
    if args.check:
        print(f"[ok] Verified {total} deterministic Pass 4 3BPP 8x8 tiles (incl. 54 Sheet $F9 portal/cave/dig chars), {len(build_tile16_definitions())} Tile16 defs & MainPal 11 ($0B) / AuxPal 43 ($2B).")

    if args.audit_png:
        if args.rom is None:
            raise SystemExit("--rom is required for --audit-png")
        render_tile16_audit_board(args.rom.read_bytes(), chars, args.audit_png)
        print(f"[ok] Wrote Pass 4 4x audit boards: {args.audit_png} + audit_p4_portals_4x.png")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
