#!/usr/bin/env python3
"""Deterministic Yaze-editable 3BPP Overworld Art Builder for Mt. Crenel & Volcanic Caldera.

Generates & verifies:
  1. Sheet $31 (Slot 4, 8-map exclusive $36-$3F/$B0-$B9): 14 free Tile8 chars
     - Crimson/terracotta cliff crest, face, strata shelf (Row 2R, pal=2)
     - Dotted climbable rock wall (Row 2R, pal=2, native OverworldTileTypes $22)
     - V2 Bare-Rock Vine top rim (Row 4R, pal=4, zero green grass bleed)
     - Sunlit sandstone pebble terrace bottom quads (Row 5R, pal=5)
  2. Sheet $32 (Slot 5, 8-map exclusive $36-$3F/$B0-$B9): 19 free Tile8 chars
     - Cliff foot, W/E vertical sides, NW/NE/SW/SE corners, north rim, pointy crag peak,
       craggy cave mouth arch & jambs (Row 2R, pal=2)
     - Dotted climbable rock wall foot (Row 2R, pal=2, native $22)
     - 3-piece faceted sandstone mountain steps (Row 5R, pal=5, native $00)
     - Sunlit sandstone pebble terrace top quads (Row 5R, pal=5, native $00)
  3. Sheet $3C (Slot 2, global LW/SW common): 3 globally free Tile8 chars ONLY ($0A, $0C, $1A)
     - V2 Winding Vine Mid Loop ($1A, native $22 climbable, Row 6L pal=6)
     - V2 Ground-Rooted Vine Base ($0A, native $00, touches y=15, Row 6L pal=6)
     - V2 Top-A Grass-Seam Rim ($0C, native $00, exact $034 grass lip, Row 6L pal=6)
  4. Sheet $96 (Slot 6, SW caldera/jungle): 7 globally free solid Tile8 chars ONLY
     ($18, $25, $2E, $31, $35, $3D, $3E — zero Courage Jungle users!)
     - 3/4 sunken obsidian+ember volcanic lava shores ($F81..$F88 exclusive to $B0-$B9)
       plus convex lava headland corners ($F89/$F8A/$ECC/$ECD), all Row 7L pal=7!

All Tile8 chars strictly occupy verified-free slots whose native OverworldTileTypes
already match their gameplay semantics (0 mutations to PC_TILETYPE).

All 4 modified sheets pack into ASM-unowned Bank $5C mid-window (PC 0x2E4000..0x2E6FFF,
SNES $DC:C000..$DC:EFFF), strictly separated from:
  - Dungeon pot items (0x2E0000..0x2E08C6)
  - Deku Village Sheet $2B (0x2E7000..0x2E7FFF)
  - ASM-owned Bank $62 / Bank $63
  - Lyra native spill banks ($4E..$55)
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

# ASM-unowned Bank $5C mid-window (12 KB: PC 0x2E4000..0x2E6FFF, SNES $DC:C000..$DC:EFFF)
# Leaves 0x2E0000..0x2E3FFF for pot items + headroom, and 0x2E7000..0x2E7FFF for Sheet $2B.
PACK_PC_START = 0x2E4000
PACK_PC_END = 0x2E7000

# Approved 14-byte Private Row 7L Polish for SW $B0/$B1/$B8/$B9 entries[411] ONLY.
# Eliminates neon-red lava & cold grey rims -> volcanic obsidian basalt + glowing magma!
POLISHED_7L_WORDS: tuple[int, ...] = (
    0x2669,  # 0: BG0 backdrop (preserved from live $B0)
    0x0C65,  # 1: #291818 deep volcanic obsidian basalt
    0x086F,  # 2: #7B1810 rich dark magma crust / ember shore shadow
    0x08FA,  # 3: #D63910 vibrant molten volcanic lava body
    0x16BF,  # 4: #FFAD29 incandescent golden-orange magma highlight
    0x10CB,  # 5: #5A3121 warm scorched volcanic rock midtone
    0x0422,  # 6: #100808 deep soot volcanic outline
    0x1D71,  # 7: #8C5A39 firelit upper basalt curb highlight
)

# Exact Tile8 slot reservations (sheet_id -> {name: (local_char, expected_tt)})
SHEET_CHAR_SLOTS: dict[int, dict[str, tuple[int, int]]] = {
    0x31: {
        "cliff_top_tl":   (0x03, 0x01),
        "cliff_top_tr":   (0x07, 0x01),
        "cliff_face_tl":  (0x1A, 0x01),
        "cliff_face_tr":  (0x06, 0x02),
        "cliff_face_bl":  (0x17, 0x02),
        "cliff_face_br":  (0x19, 0x02),
        "cliff_shelf_tl": (0x27, 0x02),
        "cliff_shelf_tr": (0x37, 0x02),
        "climb_top_q":    (0x09, 0x00),
        "vine_rock_rim":  (0x0A, 0x00),
        "climb_wall_tl":  (0x0B, 0x22),
        "climb_wall_bl":  (0x1B, 0x22),
        "sand_peb_bl":    (0x3E, 0x00),
        "sand_peb_br":    (0x3F, 0x00),
    },
    0x32: {
        "cliff_bot_bl":   (0x05, 0x01),
        "cliff_bot_br":   (0x09, 0x01),
        "cliff_side_tl":  (0x0A, 0x01),
        "cliff_side_bl":  (0x0E, 0x01),
        "cliff_sw_tl":    (0x1A, 0x01),
        "cliff_sw_bl":    (0x18, 0x02),
        "cliff_nw_tl":    (0x19, 0x02),
        "cliff_n_rim":    (0x28, 0x02),
        "pointy_tl":      (0x29, 0x02),
        "pointy_bl":      (0x38, 0x02),
        "cave_arch_tl":   (0x39, 0x02),
        "cave_jamb_bl":   (0x3A, 0x02),
        "climb_wall_bot": (0x2A, 0x22),
        "step_edge_top":  (0x1D, 0x00),
        "step_edge_bot":  (0x1E, 0x00),
        "step_mid_top":   (0x2C, 0x00),
        "step_mid_bot":   (0x2D, 0x00),
        "sand_peb_tl":    (0x3C, 0x00),
        "sand_peb_tr":    (0x3D, 0x00),
    },
    0x3C: {
        "vine_base_bl":   (0x0A, 0x00),
        "vine_grass_rim": (0x0C, 0x00),
        "vine_mid_l":     (0x1A, 0x22),
    },
    0x96: {
        "lava_N":         (0x18, 0x01),
        "lava_S":         (0x25, 0x01),
        "lava_W":         (0x2E, 0x02),
        "lava_TL":        (0x31, 0x02),
        "lava_BL":        (0x35, 0x01),
        "lava_OTL":       (0x3D, 0x02),
        "lava_OBL":       (0x3E, 0x02),
    },
}

SHEET_BASE_CHAR: dict[int, int] = {
    0x31: 0x100,
    0x32: 0x140,
    0x3C: 0x080,
    0x96: 0x180,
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
    return SHEET_BASE_CHAR[sheet_id] + SHEET_CHAR_SLOTS[sheet_id][name][0]


# Named Tile16 IDs (strictly globally free 0xEB0..0xECD + exclusive $F81..$F88 + free $F89/$F8A)
T16_MC_CLIFF_TOP   = 0x0EB0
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
T16_LAVA_OTL       = 0x0F89
T16_LAVA_OTR       = 0x0F8A
T16_LAVA_OBL       = 0x0ECC
T16_LAVA_OBR       = 0x0ECD

# Existing $B0-$B9-exclusive lava shore Tile16s redefined in-place!
T16_LAVA_N  = 0x0F81
T16_LAVA_S  = 0x0F82
T16_LAVA_W  = 0x0F83
T16_LAVA_E  = 0x0F84
T16_LAVA_TL = 0x0F85
T16_LAVA_TR = 0x0F86
T16_LAVA_BL = 0x0F87
T16_LAVA_BR = 0x0F88

# Existing live lava interior chars on Sheet $96 ($F80 = 1A1, 1A4, 1B6, 1AD)
_LAVA_TL_CHR = 0x1A1
_LAVA_TR_CHR = 0x1A4
_LAVA_BL_CHR = 0x1B6
_LAVA_BR_CHR = 0x1AD

# All newly allocated free Tile16 IDs (must be 100% globally unused in base ROM)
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
# Redefined $B0/$B1/$B8/$B9-exclusive lava shore Tile16 IDs
REDEFINED_B0_LAVA_TILE16_IDS: tuple[int, ...] = (
    T16_LAVA_N, T16_LAVA_S, T16_LAVA_W, T16_LAVA_E,
    T16_LAVA_TL, T16_LAVA_TR, T16_LAVA_BL, T16_LAVA_BR,
)


def build_tile16_definitions() -> dict[int, tuple[int, int, int, int]]:
    """Return complete Tile16 quad-word definitions for Mt. Crenel, V2 Vines & 3/4 Lava Shores."""
    c31 = lambda name: _c(0x31, name)
    c32 = lambda name: _c(0x32, name)
    c3c = lambda name: _c(0x3C, name)
    c96 = lambda name: _c(0x96, name)
    return {
        # Mt. Crenel Crimson/Terracotta Cliffs (Row 2R, pal=2)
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
            _qw(c32("climb_wall_bot"), 2), _qw(c32("climb_wall_bot"), 2, hflip=True),
        ),
        # Faceted Sandstone Mountain Steps & Pebbled Terrace (Row 5R, pal=5, native $00!)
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
            _qw(c31("sand_peb_bl"), 5), _qw(c31("sand_peb_br"), 5),
        ),
        # V2 Ground-Rooted Dual-Exit Common Vines ($3C Row 6L pal=6; Top B rim $31 Row 4R pal=4)
        T16_VINE_TOP_GRASS: (
            _qw(c3c("vine_grass_rim"), 6), _qw(c3c("vine_grass_rim"), 6, hflip=True),
            _qw(c3c("vine_mid_l"), 6), _qw(c3c("vine_mid_l"), 6, hflip=True, vflip=True),
        ),
        T16_VINE_TOP_ROCK: (
            _qw(c31("vine_rock_rim"), 4), _qw(c31("vine_rock_rim"), 4, hflip=True),
            _qw(c3c("vine_mid_l"), 6), _qw(c3c("vine_mid_l"), 6, hflip=True, vflip=True),
        ),
        T16_VINE_MID: (
            _qw(c3c("vine_mid_l"), 6), _qw(c3c("vine_mid_l"), 6, hflip=True, vflip=True),
            _qw(c3c("vine_mid_l"), 6), _qw(c3c("vine_mid_l"), 6, hflip=True, vflip=True),
        ),
        T16_VINE_BASE: (
            _qw(c3c("vine_mid_l"), 6), _qw(c3c("vine_mid_l"), 6, hflip=True, vflip=True),
            _qw(c3c("vine_base_bl"), 6), _qw(c3c("vine_base_bl"), 6, hflip=True),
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
        # Convex Lava Headland Corners (rock jutting INTO molten lava!)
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
    }


# ---------------------------------------------------------------------------
# Color maps & pixel-crafted 8x8 3BPP builders (exact match to V2 proposal)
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


def _lab_dist(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.sqrt(1.15 * (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _quantize_tile8(
    im: Image.Image,
    x0: int,
    y0: int,
    pal8: list[tuple[int, int, int]],
    emap: dict[tuple[int, int, int], int],
) -> list[str]:
    """Quantize an 8x8 crop from im into 8 strings of '1'..'7' 3BPP indices."""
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


def _build_vine_chars_8x8() -> dict[str, list[str]]:
    """Pixel-crafted V2 Ground-Rooted Dual-Exit Vine 8x8 tiles (strict opaque 3BPP 1..7).

    Palette contracts:
      - Row 6L ($3C pal=6, 100% identical on $15, $36, $B0):
          1=#292929 outline | 2=#635231 dark cliff | 3=#8c7342 mid cliff | 4=#ad9463 sunlit cliff
          5=#297b39 dark vine/grass | 6=#4a9c4a lush mid vine & exact $034 grass | 7=#428c4a foliage
      - Row 4R ($31 pal=4, 100% identical on $15, $36, $B0):
          1=#292929 outline | 2=#635231 dark cliff | 3=#8c7342 mid cliff | 4=#ad9463 sunlit cliff
          5=#218452 dark vine | 6=#21bd73 bright sunlit vine leaf | 7=#106339 deep leaf shade
    """
    # Winding vine left-half (8x8): single continuous central vine stem at x=6..7 with
    # lush leaf cluster jutting left at y=1..4; paired with H+V flip on right half so
    # leaves alternate organically LEFT -> RIGHT down a single crisp central vine stalk!
    vine_mid_l = [
        "32233165",
        "23111567",
        "21676156",
        "21565165",
        "32111566",
        "33221567",
        "23322165",
        "32233156",
    ]
    # Rooted base bottom-left (8x8, y=8..15 of 16x16 tile):
    # Flared central rootstock + ground-clinging twin leaves + crisp dark shadow touching y=7 (tile y=15)!
    vine_base_bl = [
        "32233156",
        "22211567",
        "21167556",
        "16765165",
        "15512156",
        "21315567",
        "32156655",
        "31111111",
    ]
    # Top A — Grass-Seam Rim (8x8 top-left, Row 6L pal=6):
    # y=0..2 exact $034 grass (#4a9c4a = idx 6) turf overhang + curled vine crown hooking over grass!
    vine_grass_rim = [
        "66666666",
        "66611666",
        "66176166",
        "51675115",
        "21556676",
        "32111566",
        "23221567",
        "32233165",
    ]
    # Top B — Bare Rock Rim (8x8 top-left, Row 4R pal=4 — ZERO green grass on the cliff crest!):
    # y=0..3 sunlit bare sandstone/rock crest (4=#ad9463, 3=#8c7342, 2=#635231), natural green vine crown
    # (5=#218452 body, 7=#106339 shade, 6=#21bd73 tiny sunlit tip) matching Row 6L below!
    vine_rock_rim = [
        "44444444",
        "44311443",
        "33156133",
        "21557112",
        "21755575",
        "32111755",
        "23221755",
        "32233157",
    ]
    return {
        "vine_mid_l": vine_mid_l,
        "vine_base_bl": vine_base_bl,
        "vine_grass_rim": vine_grass_rim,
        "vine_rock_rim": vine_rock_rim,
    }


def _build_lava_shore_chars_8x8() -> dict[str, list[str]]:
    """Pixel-crafted 3/4 sunken obsidian+ember volcanic lava shore 8x8 chars (Sheet $96, Row 7L!).

    Row 7L (POLISHED_7L_WORDS):
      6=#100808 deep soot outline | 1=#291818 dark obsidian basalt | 5=#5a3121 scorched rock
      7=#8c5a39 firelit upper basalt curb | 2=#7b1810 magma crust | 3=#d63910 molten lava
      4=#ffad29 incandescent magma highlight (matches live $F80 lava chars 2,3,4!)
    """
    # North bank top 8px (curb -> scorched face -> soot undercut -> dark magma crust -> molten lava)
    lava_N = [
        "57775657",
        "77551677",
        "55111555",
        "11161116",
        "16661166",
        "66226662",
        "22232222",
        "23343233",
    ]
    # South bank bottom 8px (molten lava lapping up against firelit rounded basalt curb)
    lava_S = [
        "22224222",
        "62266226",
        "66616661",
        "11151115",
        "55775557",
        "77757777",
        "55515555",
        "61166111",
    ]
    # West bank left 8px (craggy volcanic basalt ledge overhanging molten lava on the right)
    lava_W = [
        "57516233",
        "77516223",
        "75116623",
        "51166223",
        "57516233",
        "77516223",
        "75516623",
        "55116223",
    ]
    # Concave Top-Left corner (top curb curving seamlessly into west craggy basalt wall)
    lava_TL = [
        "57775657",
        "77551677",
        "75111555",
        "51161116",
        "75166616",
        "75162266",
        "51662222",
        "51622334",
    ]
    # Concave Bottom-Left corner (west craggy basalt wall curving into south firelit rim)
    lava_BL = [
        "57516222",
        "77516622",
        "75116662",
        "51111666",
        "55751115",
        "77775577",
        "55551555",
        "61116611",
    ]
    # Convex Outer Top-Left island corner (lava top/left curving down-right into a volcanic headland!)
    lava_OTL = [
        "33222266",
        "32266615",
        "22661157",
        "26611577",
        "26115775",
        "66157755",
        "61577551",
        "61575511",
    ]
    # Convex Outer Bottom-Left island corner (volcanic headland curving down-left into molten lava!)
    lava_OBL = [
        "61575511",
        "61577551",
        "66157755",
        "26115775",
        "26611577",
        "22661157",
        "32266615",
        "33222266",
    ]
    return {
        "lava_N": lava_N,
        "lava_S": lava_S,
        "lava_W": lava_W,
        "lava_TL": lava_TL,
        "lava_BL": lava_BL,
        "lava_OTL": lava_OTL,
        "lava_OBL": lava_OBL,
    }


def extract_chars_from_reference(rom_bytes: bytes) -> dict[str, dict[str, list[str]]]:
    """Extract all 43 deterministic 8x8 3BPP tiles from minish_mountains_01.png + pixel specs."""
    m1_path = MC_REF_DIR / "minish_mountains_01.png"
    if not m1_path.is_file():
        raise FileNotFoundError(f"Minish Cap reference missing: {m1_path}")
    m1 = Image.open(m1_path).convert("RGBA")

    _, _, entries = lnl.read_native_directory(rom_bytes, experimental_page_tile16=True)
    pc_b0 = lnl.pc(entries[411][0]) + (0xB0 - 0x80) * 256
    pal_b0 = [sic.bgr555_to_rgb(sic.read_u16(rom_bytes, pc_b0 + i * 2)) for i in range(128)]
    b0_2R = sic.palette8_for_subpal(pal_b0, 2, True)
    b0_5R = sic.palette8_for_subpal(pal_b0, 5, True)

    q2 = lambda x, y: _quantize_tile8(m1, x, y, b0_2R, CRIMSON_2R_MAP)
    q5 = lambda x, y: _quantize_tile8(m1, x, y, b0_5R, SAND_5R_MAP)

    vines = _build_vine_chars_8x8()
    lava = _build_lava_shore_chars_8x8()

    # Source coordinates inside minish_mountains_01.png (verified via audit_m1_overview.png):
    # - Rounded upper plateau crest: col 19, row 0 (y=0..7)
    # - Striated terracotta cliff face: col 15, row 1 (16x16 -> 4 quads)
    # - Mid-tier banded strata shelf: col 15, row 3 (y=0..7 & y=8..15 -> take top sandstone band y=4..11)
    # - Cliff base foot meeting sandstone ground: col 15, row 4 (y=8..15 -> 2 bottom quads)
    # - Vertical west cliff side face: col 12, row 1 (x=0..7, y=0..15 -> 2 left quads)
    # - SW cliff foot corner: col 12, row 4 (x=0..7, y=0..15 -> 2 left quads)
    # - NW cliff top corner: col 12, row 0 (x=0..7, y=0..7 -> 1 top-left quad)
    # - North-facing back cliff lip: col 14, row 0 (x=0..7, y=8..15 -> 1 curved lip quad)
    # - Pointy jagged Mt. Crenel mountain peak: col 12, row 10 (x=0..7, y=0..15 -> 2 left quads)
    # - Craggy cave arch & side jamb: col 21, row 14..15 (x=0..7, y=0..7 arch & y=8..15 jamb)
    # - Dotted climbable rock wall: col 15, row 13 (TL/BL) + col 15, row 15 (bottom foot)
    # - Faceted sandstone mountain steps: x=18*16+8, y=11*16 (edge_top/bot + mid_top/bot)
    # - Sunlit sandy pebble terrace: col 12, row 11 (16x16 -> 4 quads)
    sh31 = {
        "cliff_top_tl":   q2(19 * 16 + 0, 0 * 16 + 0),
        "cliff_top_tr":   q2(19 * 16 + 8, 0 * 16 + 0),
        "cliff_face_tl":  q2(15 * 16 + 0, 1 * 16 + 0),
        "cliff_face_tr":  q2(15 * 16 + 8, 1 * 16 + 0),
        "cliff_face_bl":  q2(15 * 16 + 0, 1 * 16 + 8),
        "cliff_face_br":  q2(15 * 16 + 8, 1 * 16 + 8),
        "cliff_shelf_tl": q2(15 * 16 + 0, 3 * 16 + 4),
        "cliff_shelf_tr": q2(15 * 16 + 8, 3 * 16 + 4),
        "climb_top_q":    q2(19 * 16 + 0, 0 * 16 + 0),
        "vine_rock_rim":  vines["vine_rock_rim"],
        "climb_wall_tl":  q2(15 * 16 + 0, 13 * 16 + 0),
        "climb_wall_bl":  q2(15 * 16 + 0, 13 * 16 + 8),
        "sand_peb_bl":    q5(12 * 16 + 0, 11 * 16 + 8),
        "sand_peb_br":    q5(12 * 16 + 8, 11 * 16 + 8),
    }

    sh32 = {
        "cliff_bot_bl":   q2(15 * 16 + 0, 4 * 16 + 8),
        "cliff_bot_br":   q2(15 * 16 + 8, 4 * 16 + 8),
        "cliff_side_tl":  q2(12 * 16 + 0, 1 * 16 + 0),
        "cliff_side_bl":  q2(12 * 16 + 0, 1 * 16 + 8),
        "cliff_sw_tl":    q2(12 * 16 + 0, 4 * 16 + 0),
        "cliff_sw_bl":    q2(12 * 16 + 0, 4 * 16 + 8),
        "cliff_nw_tl":    q2(12 * 16 + 0, 0 * 16 + 0),
        "cliff_n_rim":    q2(14 * 16 + 0, 0 * 16 + 8),
        "pointy_tl":      q2(12 * 16 + 0, 10 * 16 + 0),
        "pointy_bl":      q2(12 * 16 + 0, 10 * 16 + 8),
        "cave_arch_tl":   q2(21 * 16 + 8, 14 * 16 + 0),
        "cave_jamb_bl":   q2(21 * 16 + 8, 15 * 16 + 8),
        "climb_wall_bot": q2(15 * 16 + 0, 15 * 16 + 8),
        "step_edge_top":  q5(18 * 16 + 8, 11 * 16 + 0),
        "step_edge_bot":  q5(18 * 16 + 8, 11 * 16 + 8),
        "step_mid_top":   q5(19 * 16 + 0, 11 * 16 + 0),
        "step_mid_bot":   q5(19 * 16 + 0, 11 * 16 + 8),
        "sand_peb_tl":    q5(12 * 16 + 0, 11 * 16 + 0),
        "sand_peb_tr":    q5(12 * 16 + 8, 11 * 16 + 0),
    }

    sh3c = {
        "vine_base_bl":   vines["vine_base_bl"],
        "vine_grass_rim": vines["vine_grass_rim"],
        "vine_mid_l":     vines["vine_mid_l"],
    }

    sh96 = dict(lava)

    return {
        "0x31": sh31,
        "0x32": sh32,
        "0x3C": sh3c,
        "0x96": sh96,
    }


def load_canonical_chars() -> dict[int, dict[str, list[str]]]:
    """Load deterministic committed 8x8 3BPP char specs (no ReferenceLibrary required at runtime)."""
    doc = json.loads(CANONICAL_CHARS_JSON.read_text(encoding="utf-8"))
    return {int(k, 16): v for k, v in doc["sheets"].items()}


def _stamp_8x8(grid: list[list[int]], local_char: int, rows: list[str]) -> None:
    col, row = local_char & 15, local_char >> 4
    ox, oy = col * 8, row * 8
    assert len(rows) == 8, f"Expected 8 rows, got {len(rows)}"
    for dy, line in enumerate(rows):
        assert len(line) == 8, f"Expected 8 cols, got {len(line)}"
        for dx, ch in enumerate(line):
            v = int(ch)
            assert 0 <= v <= 7
            grid[oy + dy][ox + dx] = v


def patch_mt_crenel_art(
    rom: bytearray,
    *,
    chars_by_sheet: dict[int, dict[str, list[str]]] | None = None,
    entries_map: dict[int, tuple[int, int]] | None = None,
) -> dict[str, Any]:
    """Pack Sheets $31/$32/$3C/$96 into ASM-unowned Bank $5C (0x2E4000..0x2E6FFF),
    write Tile16 defs into PC_MAP16_EXPANDED, and apply 14-byte Row 7L polish on $B0-$B9.

    Caller MUST pass `entries_map` read BEFORE ROM mutations (or call this on an
    unmutated ROM) and reseal OOSOW192 directory afterward!
    """
    if chars_by_sheet is None:
        chars_by_sheet = load_canonical_chars()

    if entries_map is None:
        _, _, entries_map = lnl.read_native_directory(bytes(rom), experimental_page_tile16=True)

    # 1. Verify Bank $5C mid-window is empty before writing
    nz = sum(1 for b in rom[PACK_PC_START:PACK_PC_END] if b not in (0x00, 0xFF))
    if nz != 0:
        raise RuntimeError(
            f"Bank $5C pack window 0x{PACK_PC_START:06X}..0x{PACK_PC_END:06X} is not empty ({nz} non-blank B)"
        )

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
                f"Sheet ${sh_id:02X} ({len(comp)} B) overflows Bank $5C pack window "
                f"0x{PACK_PC_START:06X}..0x{PACK_PC_END:06X}"
            )
        rom[cursor : cursor + len(comp)] = comp
        snes_bank = 0x80 | (cursor // 0x8000)
        snes_addr = 0x8000 | (cursor & 0x7FFF)
        hi = (snes_addr >> 8) & 0xFF
        lo = snes_addr & 0xFF
        # Update BOTH vanilla (TBL_*) and ZSOW relocated (NEW_*) pointer tables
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

    # 4. Write new & redefined Tile16 definitions into PC_MAP16_EXPANDED
    t16_defs = build_tile16_definitions()
    for tid, quads in t16_defs.items():
        off = sic.PC_MAP16_EXPANDED + tid * 8
        for qi, q in enumerate(quads):
            struct.pack_into("<H", rom, off + qi * 2, q & 0xFFFF)

    # 5. Apply 14-byte Private Row 7L Polish to SW $B0/$B1/$B8/$B9 entries[411] ONLY
    pal_base_pc = lnl.pc(entries_map[411][0])
    pal_edits: list[dict[str, Any]] = []
    for area in (0xB0, 0xB1, 0xB8, 0xB9):
        pc_area = pal_base_pc + (area - 0x80) * 256
        before_words = [struct.unpack_from("<H", rom, pc_area + (7 * 16 + c) * 2)[0] for c in range(8)]
        # Write colors 1..7 (14 bytes), preserving color 0 backdrop!
        for c in range(1, 8):
            struct.pack_into("<H", rom, pc_area + (7 * 16 + c) * 2, POLISHED_7L_WORDS[c])
        after_words = [struct.unpack_from("<H", rom, pc_area + (7 * 16 + c) * 2)[0] for c in range(8)]
        pal_edits.append({
            "area": f"0x{area:02X}",
            "pc_row7l": f"0x{pc_area + 7 * 32:06X}",
            "before": [f"0x{w:04X}" for w in before_words],
            "after": [f"0x{w:04X}" for w in after_words],
        })

    return {
        "pack_window_pc": f"0x{PACK_PC_START:06X}..0x{PACK_PC_END:06X}",
        "pack_used_bytes": cursor - PACK_PC_START,
        "pack_headroom_bytes": PACK_PC_END - cursor,
        "sheets": packed_meta,
        "tile16_count": len(t16_defs),
        "row7l_polish": pal_edits,
    }


def render_tile16_audit_board(rom_bytes: bytes, chars_by_sheet: dict[int, dict[str, list[str]]], out_path: Path) -> None:
    """Render a 4x visual audit contact sheet of all 37 Tile16s & composite mockups."""
    _, _, entries = lnl.read_native_directory(rom_bytes, experimental_page_tile16=True)
    rom = bytearray(rom_bytes)
    patch_mt_crenel_art(rom, chars_by_sheet=chars_by_sheet, entries_map=entries)

    pc_b0 = lnl.pc(entries[411][0]) + (0xB0 - 0x80) * 256
    pal_b0 = [sic.bgr555_to_rgb(sic.read_u16(bytes(rom), pc_b0 + i * 2)) for i in range(128)]
    pal_15 = sic.decode_overworld_palette_128(bytes(rom), 0x15)

    # Decode sheets $31, $32, $3C, $96 into 8x8 tile lookup
    char_px: dict[int, list[list[int]]] = {}
    for sh_id, base in SHEET_BASE_CHAR.items():
        raw, _ = sheet_table.decomp(bytes(rom), sheet_table.ptr(bytes(rom), sh_id))
        g = sheet_codec.sheet_to_grid(raw)
        for c in range(0x40):
            col, row = c & 15, c >> 4
            char_px[base + c] = [g[row * 8 + dy][col * 8 : col * 8 + 8] for dy in range(8)]

    t16_defs = build_tile16_definitions()
    # Add $F80 interior lava for seam test!
    t16_defs[0x0F80] = tuple(
        struct.unpack_from("<4H", rom, sic.PC_MAP16_EXPANDED + 0x0F80 * 8)
    )

    def render_t16(tid: int, pal128: list[tuple[int, int, int]]) -> Image.Image:
        im = Image.new("RGB", (16, 16), (0, 0, 0))
        px = im.load()
        quads = t16_defs[tid]
        for qi, q in enumerate(quads):
            ch = q & 0x3FF
            pal = (q >> 10) & 7
            hf = bool(q & 0x4000)
            vf = bool(q & 0x8000)
            slot = ch // 0x40
            hi = slot in sic.HIGH_PALETTE_SLOTS
            p8 = sic.palette8_for_subpal(pal128, pal, hi)
            g8 = char_px[ch]
            ox, oy = (qi & 1) * 8, (qi >> 1) * 8
            for y in range(8):
                sy = 7 - y if vf else y
                for x in range(8):
                    sx = 7 - x if hf else x
                    px[ox + x, oy + y] = p8[g8[sy][sx]]
        return im

    canvas = Image.new("RGB", (1120, 740), (18, 20, 26))
    d = ImageDraw.Draw(canvas)
    d.text((14, 10), "MT. CRENEL 3BPP OVERWORLD KIT — 4x HARDWARE PALETTE AUDIT ($B0 POLISHED 7L + $15 GRASS)", fill=(255, 224, 128))

    # Top: Individual Tile16 catalog (4x = 64x64 each)
    items = [
        (T16_MC_CLIFF_TOP, "TOP"), (T16_MC_CLIFF_FACE, "FACE"), (T16_MC_CLIFF_SHELF, "SHELF"),
        (T16_MC_CLIFF_BOT, "BOT"), (T16_MC_CLIFF_SIDEW, "SIDEW"), (T16_MC_CLIFF_SIDEE, "SIDEE"),
        (T16_MC_CLIFF_NW, "NW"), (T16_MC_CLIFF_NE, "NE"), (T16_MC_CLIFF_SW, "SW"),
        (T16_MC_CLIFF_SE, "SE"), (T16_MC_CLIFF_NRIM, "NRIM"), (T16_MC_POINTY, "POINTY"),
        (T16_MC_CAVE_L, "CAVE_L"), (T16_MC_CAVE_R, "CAVE_R"),
        (T16_MC_CLIMB_TOP, "CLB_T"), (T16_MC_CLIMB_MID, "CLB_M"), (T16_MC_CLIMB_BOT, "CLB_B"),
        (T16_MC_STEP_L, "STP_L"), (T16_MC_STEP_M, "STP_M"), (T16_MC_STEP_R, "STP_R"),
        (T16_MC_SAND_PEB, "SAND"),
        (T16_VINE_TOP_GRASS, "VN_GRS"), (T16_VINE_TOP_ROCK, "VN_RCK"), (T16_VINE_MID, "VN_MID"), (T16_VINE_BASE, "VN_BAS"),
        (T16_LAVA_TL, "LV_TL"), (T16_LAVA_N, "LV_N"), (T16_LAVA_TR, "LV_TR"),
        (T16_LAVA_W, "LV_W"), (0x0F80, "LV_INT"), (T16_LAVA_E, "LV_E"),
        (T16_LAVA_BL, "LV_BL"), (T16_LAVA_S, "LV_S"), (T16_LAVA_BR, "LV_BR"),
        (T16_LAVA_OTL, "OTL"), (T16_LAVA_OTR, "OTR"), (T16_LAVA_OBL, "OBL"), (T16_LAVA_OBR, "OBR"),
    ]
    for i, (tid, lbl) in enumerate(items):
        col, row = i % 13, i // 13
        ox, oy = 14 + col * 84, 38 + row * 86
        pal_use = pal_15 if tid == T16_VINE_TOP_GRASS else pal_b0
        im = render_t16(tid, pal_use).resize((64, 64), Image.NEAREST)
        canvas.paste(im, (ox, oy))
        d.text((ox, oy + 66), f"{tid:03X} {lbl}", fill=(190, 210, 235))

    # Bottom: 4x Seamless Multi-Tile Assembly Mockups!
    y_asm = 320
    # 1. Mt. Crenel Cliff + Steps + Climb Wall + Bare-Rock Vine (9x4 tiles @ 3x = 432x192)
    cliff_grid = [
        [T16_MC_CLIFF_NW,    T16_MC_CLIFF_TOP,  T16_MC_STEP_L,     T16_MC_STEP_M,     T16_MC_STEP_R,     T16_MC_CLIFF_TOP,   T16_MC_CLIMB_TOP, T16_VINE_TOP_ROCK, T16_MC_CLIFF_NE],
        [T16_MC_CLIFF_SIDEW, T16_MC_CLIFF_FACE, T16_MC_STEP_L,     T16_MC_STEP_M,     T16_MC_STEP_R,     T16_MC_CLIFF_FACE,  T16_MC_CLIMB_MID, T16_VINE_MID,      T16_MC_CLIFF_SIDEE],
        [T16_MC_CLIFF_SIDEW, T16_MC_CLIFF_SHELF,T16_MC_STEP_L,     T16_MC_STEP_M,     T16_MC_STEP_R,     T16_MC_CLIFF_SHELF, T16_MC_CLIMB_MID, T16_VINE_MID,      T16_MC_CLIFF_SIDEE],
        [T16_MC_CLIFF_SW,    T16_MC_CLIFF_BOT,  T16_MC_STEP_L,     T16_MC_STEP_M,     T16_MC_STEP_R,     T16_MC_CLIFF_BOT,   T16_MC_CLIMB_BOT, T16_VINE_BASE,     T16_MC_CLIFF_SE],
    ]
    d.text((14, y_asm), "A. Mt. Crenel 4-Row Cliff + Faceted Steps + Climb Wall ($22) + V2 Bare-Rock Vine (4x)", fill=(255, 224, 128))
    for gy, r in enumerate(cliff_grid):
        for gx, tid in enumerate(r):
            canvas.paste(render_t16(tid, pal_b0).resize((64, 64), Image.NEAREST), (14 + gx * 64, y_asm + 22 + gy * 64))

    # 2. V2 Grass-Seam Vine on LW $15 (1x4 tiles @ 4x)
    d.text((612, y_asm), "B. V2 Grass Vine ($15)", fill=(140, 240, 140))
    for gy, tid in enumerate((T16_VINE_TOP_GRASS, T16_VINE_MID, T16_VINE_MID, T16_VINE_BASE)):
        canvas.paste(render_t16(tid, pal_15).resize((64, 64), Image.NEAREST), (620, y_asm + 22 + gy * 64))

    # 3. 3/4 Sunken Volcanic Lava Pool + Island (5x4 tiles @ 4x)
    lava_grid = [
        [T16_LAVA_TL, T16_LAVA_N,   T16_LAVA_N,   T16_LAVA_N,   T16_LAVA_TR],
        [T16_LAVA_W,  0x0F80,       T16_LAVA_OTL, T16_LAVA_OTR, T16_LAVA_E],
        [T16_LAVA_W,  0x0F80,       T16_LAVA_OBL, T16_LAVA_OBR, T16_LAVA_E],
        [T16_LAVA_BL, T16_LAVA_S,   T16_LAVA_S,   T16_LAVA_S,   T16_LAVA_BR],
    ]
    d.text((760, y_asm), "C. 3/4 Sunken Volcanic Lava Shores (Polished 7L, 4x)", fill=(255, 160, 96))
    for gy, r in enumerate(lava_grid):
        for gx, tid in enumerate(r):
            canvas.paste(render_t16(tid, pal_b0).resize((64, 64), Image.NEAREST), (760 + gx * 64, y_asm + 22 + gy * 64))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def main() -> int:
    ap = argparse.ArgumentParser(description="Build & verify Mt. Crenel 3BPP overworld art pack.")
    ap.add_argument("--rom", type=Path, help="Read-only base ROM (needed for --rebuild-from-ref or --audit-png).")
    ap.add_argument("--rebuild-from-ref", action="store_true", help="Regenerate Data/graphics/overworld/mt_crenel/mt_crenel_ow_chars.json from Minish Cap ref PNGs.")
    ap.add_argument("--check", action="store_true", help="Verify canonical JSON structure and integrity.")
    ap.add_argument("--audit-png", type=Path, help="Write 4x visual audit contact sheet to this path.")
    args = ap.parse_args()

    if args.rebuild_from_ref:
        if args.rom is None:
            raise SystemExit("--rom is required for --rebuild-from-ref")
        rom_bytes = args.rom.read_bytes()
        extracted = extract_chars_from_reference(rom_bytes)
        payload = {
            "version": 2,
            "pack_window_pc": f"0x{PACK_PC_START:06X}..0x{PACK_PC_END:06X}",
            "polished_7l_words": [f"0x{w:04X}" for w in POLISHED_7L_WORDS],
            "sheets": extracted,
        }
        CANONICAL_DATA_DIR.mkdir(parents=True, exist_ok=True)
        CANONICAL_CHARS_JSON.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"[ok] Wrote canonical 3BPP char specs ({sum(len(v) for v in extracted.values())} chars): {CANONICAL_CHARS_JSON}")

    chars = load_canonical_chars()
    total = 0
    for sh_id, slots in SHEET_CHAR_SLOTS.items():
        assert sh_id in chars, f"Missing sheet 0x{sh_id:02X}"
        for cname in slots:
            rows = chars[sh_id][cname]
            assert len(rows) == 8 and all(len(r) == 8 and all(c in "01234567" for c in r) for r in rows), f"Invalid 8x8 grid {sh_id:02X}:{cname}"
            total += 1
    if args.check:
        print(f"[ok] Verified {total} deterministic 3BPP 8x8 tiles & {len(build_tile16_definitions())} Tile16 defs.")

    if args.audit_png:
        if args.rom is None:
            raise SystemExit("--rom is required for --audit-png")
        render_tile16_audit_board(args.rom.read_bytes(), chars, args.audit_png)
        print(f"[ok] Wrote 4x Tile16 audit board: {args.audit_png}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
