#!/usr/bin/env python3
"""Literal-Donor 3BPP Generator for the Korok Cove KC-1 Sunken Canopy &
Wind-Seed Spring Sanctuary Kit (OOSG World-2 sheets $E8, $E9).

Extracts pixel-faithful 1:1 Capcom artwork from local Minish Cap donor sheets
(MCGFX/MinishVillage4.png, MCGFX/Forest1.png, MCGFX/Forest2.png,
MCGFX/MinishVillage3.png, MCGFX/MinishVillage5.png, MCGFX/DeepwoodShrine2.png,
and Minish Village (Lake).png) harmonized with Bank $45 Overworld hardware
palettes (Main $0A, Aux1 $25, Aux2 $26, Anim $10 via free palette_set $18;
NEVER Row 0/1 HUD!).

Outputs Yaze-editable packs in Data/graphics/korok_cove/:
  - gE8.txt / gE8_editable.png (128x40 w/ 8px swatch strip) / gE8.pal (+ companion .pal)
  - gE9.txt / gE9_editable.png (128x40 w/ 8px swatch strip) / gE9.pal (+ companion .pal)
  - korok_cove_kit_catalog.json (Bank $45 palettes, pset $18, $81/$82/$89/$8A
    map bindings, 36 modular Tile16s from the 100% conflict-free pool, footprints)

Hardware Guardrails Verified Automatically:
  1. Preserves all 6 live Korok Cove Slot-3 ($3D) chars [0x14, 0x16, 0x26,
     0x2B, 0x36, 0x3B] verbatim inside $E9 so existing bridges/fences never glitch.
  2. Every packed char lands on a hardware-matching OverworldTileTypes collision
     entry at PC 0x071459 ($00 walkable for decks/lily-steps/clover/paths;
     $01/$02 solid for shrine/stump/arches/pilings/ruins/lanterns) — 0 ASM delta!
  3. Zero CGRAM[0] transparent holes inside solid/non-void tiles; zero Row 0/1
     HUD palette references; zero collisions with Sky ($DF-$E2/$EA/$FD/$FE,
     $08/$09/$20-$23/$27-$2A, pset $0D/$0E/$0F/$15/$19) or Wisdom ($F3/$F4, $24, $16).
  4. Never allocates $D28-$D36 (LW $0F), $EB1-$ED7 (graves/lava/$8C Capcom),
     any Tile16 in Data/tile16_pins.json, or any Sky kit Tile16.

Usage:
  python3 Scripts/Generate/build_korok_cove_kit.py
  python3 Scripts/Generate/build_korok_cove_kit.py --from-png
  python3 Scripts/Generate/build_korok_cove_kit.py --check
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import sys
from pathlib import Path
from typing import Any

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent
OUT_DIR = ROOT / "Data" / "graphics" / "korok_cove"
CATALOG_PATH = OUT_DIR / "korok_cove_kit_catalog.json"

REF_ROOT = Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda")
REF_GFX = REF_ROOT / "Graphics"
DONOR_FOREST1 = REF_GFX / "MCGFX" / "Forest1.png"
DONOR_FOREST2 = REF_GFX / "MCGFX" / "Forest2.png"
DONOR_MV3 = REF_GFX / "MCGFX" / "MinishVillage3.png"
DONOR_MV4 = REF_GFX / "MCGFX" / "MinishVillage4.png"
DONOR_MV5 = REF_GFX / "MCGFX" / "MinishVillage5.png"
DONOR_DS2 = REF_GFX / "MCGFX" / "DeepwoodShrine2.png"
DONOR_SWAMP2 = REF_GFX / "MCGFX" / "Swamp2.png"
DONOR_MINISH_LAKE = REF_GFX / "oracle" / "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Minish Village (Lake).png"
DONOR_MINISH_VIL = REF_GFX / "oracle" / "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Minish Village.gif"
DEFAULT_BASE_ROM = Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/sky-swarm-20261122/base_rom_9a46f300.sfc")

sys.path.insert(0, str(SCRIPT_DIR))
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
sys.path.insert(0, str(ROOT / "Scripts" / "Tools"))
import scene_intent_common as sic  # noqa: E402
import sheet_codec  # noqa: E402

KOROK_BG_WORD = 0x19C6  # live $81 area_specific_bg_color (#317331 forest grass!)
KOROK_GRASS_WORD = 0x2669  # #4A9C4A mid Korok grass fill
KOROK_WATER_WORD = 0x5A0A  # calm turquoise-blue spring water

# Exact Korok Cove used Slot-3 ($3D) locals + Overlay 0x97 mist char (0x3E) preserved verbatim in $E9!
PRESERVED_SLOT3_LOCALS = (0x14, 0x16, 0x26, 0x2B, 0x36, 0x3B, 0x3E)
# Exact Overlay 0x97 (Korok mist) Slot-5 ($45) locals preserved verbatim in $E8!
PRESERVED_SLOT5_LOCALS = (0x08, 0x09, 0x0A, 0x18, 0x19, 0x25, 0x34, 0x35)

# Exact OverworldTileTypes (PC 0x071459) verified pools (excluding preserved Overlay 0x97 chars!):
# Slot 5 ($E8, chars 0x140..0x17F):
SLOT5_WALK_LOCALS = [
    0x0B, 0x0C, 0x0D, 0x0F, 0x12, 0x1B, 0x1C, 0x1D, 0x1E, 0x1F,
    0x2B, 0x2C, 0x2D, 0x2E, 0x2F, 0x3B, 0x3C, 0x3D, 0x3E, 0x3F,
]
SLOT5_SOLID_LOCALS = [
    0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x0E,
    0x10, 0x11, 0x13, 0x14, 0x15, 0x16, 0x17, 0x1A,
    0x20, 0x21, 0x22, 0x23, 0x24, 0x26, 0x27, 0x28, 0x29,
    0x30, 0x31, 0x33, 0x36, 0x37, 0x38, 0x39, 0x3A,
]

# Slot 3 ($E9, chars 0x0C0..0x0FF — excluding PRESERVED_SLOT3_LOCALS incl. Overlay 0x97 0x3E):
SLOT3_WALK_LOCALS = [
    0x0B, 0x0C, 0x0F, 0x1D, 0x1F, 0x24, 0x28, 0x2C, 0x2D, 0x2E, 0x2F,
    0x37, 0x3D, 0x3F,
]
SLOT3_SOLID_LOCALS = [
    0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A,
    0x0D, 0x0E, 0x10, 0x11, 0x12, 0x13, 0x15, 0x17, 0x18, 0x19, 0x1A,
    0x1B, 0x1C, 0x1E, 0x20, 0x21, 0x22, 0x25, 0x27, 0x29, 0x2A,
    0x30, 0x31, 0x32, 0x33, 0x34, 0x35, 0x38, 0x39, 0x3A, 0x3C,
]

# 100% Conflict-Free Global Tile16 Slots (verified 0 placed on b68.1, 0 pinned,
# 0 overlay, 0 Sky/Capcom $8C, 0 forbidden — 42 of 49 completely free slots!)
FREE_TILE16_SLOTS = [
    # Contiguous run A (15): 0xEDD..0xEEB (Shrine Pavilion 4x4 = 15 + 1 below)
    0xEDD, 0xEDE, 0xEDF, 0xEE0, 0xEE1, 0xEE2, 0xEE3, 0xEE4,
    0xEE5, 0xEE6, 0xEE7, 0xEE8, 0xEE9, 0xEEA, 0xEEB,
    # Contiguous run B (8): 0xDAB..0xDB2 (Shrine +1, Stump 4, Log Bridge 3)
    0xDAB, 0xDAC, 0xDAD, 0xDAE, 0xDAF, 0xDB0, 0xDB1, 0xDB2,
    # Contiguous run C (6): 0xD37..0xD3C (Log Bridge +2, Pier 3, Clover 1)
    0xD37, 0xD38, 0xD39, 0xD3A, 0xD3B, 0xD3C,
    # Remaining verified free slots (13)
    0xDB4, 0xEB0, 0xCE6, 0x85D, 0x86C, 0x8E4, 0x8F8, 0x90F, 0x913,
    0x91F, 0x921, 0x7B2, 0x7B4,
]


def bgr555_to_rgb(w: int) -> tuple[int, int, int]:
    return (((w & 31) * 255) // 31, (((w >> 5) & 31) * 255) // 31, (((w >> 10) & 31) * 255) // 31)


def rgb_to_bgr555(r: int, g: int, b: int) -> int:
    return ((b >> 3) << 10) | ((g >> 3) << 5) | (r >> 3)


def make_pal_bytes(words7: list[int], *, bg: int = KOROK_BG_WORD) -> bytes:
    row = [bg] + [0] * 15
    row[1:8] = [w & 0x7FFF for w in words7]
    row[9:16] = [w & 0x7FFF for w in words7]
    return struct.pack("<16H", *row)


# ---------------------------------------------------------------------------
# Conflict-Free Bank $45 Hardware Palettes for Korok Cove (pset $18)
#   Verified true LO/HI quad census on staged Korok Cove ($81/$82/$89/$8A):
#     Row 2 LO (Main $0A [0..6]): 3,818 cliff/rock/ledge quads -> tuned to clean
#       warm grey-brown river-stone (preserving grass idx 5=0x19C6, 6=0x2669!).
#     Row 5 LO (Main $0A [21..27]): 56 cliff-bar (0x394/0x395) + flower quads ->
#       tuned to warm stone/cream-white (preserving grass idx 5..7!).
#     Row 7 LO (Anim $10 [0..6]): 6,307 water + waterfall rock quads -> water
#       indices 2/3/4/6 preserved 100% verbatim; rock indices 5/7 tuned to warm
#       grey-brown river-stone matching Row 2 LO!
#     Row 2 HI (Aux1 $25 [0..6]): 0 non-KC1 quads, 0 Overlay 0x97 users -> 100%
#       FREE! Dedicated vivid Golden Acorn Shrine, Amber Lantern & Wildflowers!
#     Row 3 HI (Aux1 $25 [7..13]): 0 non-KC1 quads, 0 Overlay 0x97 users -> 100%
#       FREE! Dedicated Warm Cedar Timber & Clean Warm River-Stone!
#     Row 4 HI (Aux1 $25 [14..20]): 409 tree quads -> live Aux1 $00 R4 HI verbatim!
#     Row 5 HI (Aux2 $26 [0..6]): Overlay 0x97 drifting mist -> live Aux2 $0A R5 HI
#       100% verbatim (zero mist color shift!).
#     Row 6 HI (Aux2 $26 [7..13]): 18 legacy quads -> live Aux2 $0A R6 HI verbatim!
#     Row 7 HI (Aux2 $26 [14..20]): Exact live 0x5587 spring water + bridge/pier
#       timber + rounded Capcom lily pads & pink lotus blossoms!
# ---------------------------------------------------------------------------
# Row 2 HI (Aux1 $25 [0..6], 0 NON-KC1 USERS!): Golden Acorn Shrine, Lantern & Wildflowers
PAL_SHRINE_GOLD_HI = [
    rgb_to_bgr555(24, 16, 24),    # 1: crisp dark espresso ink outline (#181018)
    rgb_to_bgr555(112, 64, 16),   # 2: deep warm chestnut-amber wood & cap shadow
    rgb_to_bgr555(200, 136, 24),  # 3: rich Capcom golden-amber midtone
    rgb_to_bgr555(248, 216, 48),  # 4: vivid sunlit Capcom golden-yellow dome & glow!
    rgb_to_bgr555(255, 248, 176), # 5: sparkling cream-gold finial, highlight & flower petals
    0x2669,                       # 6: exact Korok mid grass (#4A9C4A, 0 seam with 0x034!)
    0x1DE5,                       # 7: exact 0x034 Korok grass blade & shadow green (#297B39!)
]

# Row 3 HI (Aux1 $25 [7..13], 0 NON-KC1 USERS!): Warm Cedar Timber + Clean Warm River-Stone
PAL_BARK_WOOD_HI = [
    rgb_to_bgr555(28, 24, 24),    # 1: crisp dark ink outline (#1C1818)
    rgb_to_bgr555(116, 76, 40),   # 2: deep warm cedar bark / stone crevice shadow
    rgb_to_bgr555(180, 132, 72),  # 3: warm carved timber midtone (wood subset)
    rgb_to_bgr555(226, 208, 178), # 4: warm cream-limestone / sunlit cedar highlight
    rgb_to_bgr555(148, 140, 132), # 5: clean neutral warm river-stone grey (stone subset — 0 green!)
    0x2669,                       # 6: exact Korok mid grass (#4A9C4A, 0 seam with 0x034!)
    0x1DE5,                       # 7: exact 0x034 Korok grass blade & moss green (#297B39!)
]

# Row 4 HI (Aux1 $25 [14..20]): Live Aux1 $00 Row 4 HI verbatim (409 tree/bush quads preserved!)
PAL_CANOPY_DOME_HI = [0x14A5, 0x194C, 0x21D1, 0x3255, 0x2A04, 0x3AE4, 0x1D82]

# Row 5 HI (Aux2 $26 [0..6]): Live Aux2 $0A Row 5 HI 100% VERBATIM (Overlay 0x97 mist untouched!)
PAL_LIVE_MIST_R5_HI = [0x21AF, 0x19F3, 0x535B, 0x2656, 0x3253, 0x42D7, 0x1084]

# Row 6 HI (Aux2 $26 [7..13]): Live Aux2 $0A Row 6 HI 100% VERBATIM (18 legacy quads preserved!)
PAL_IVY_STONE_HI = [0x3253, 0x535B, 0x1084, 0x21AF, 0x21D0, 0x41A8, 0x42D7]

# Row 7 HI (Aux2 $26 [14..20]): Live 0x5587 Spring Water + Rounded Lily Pads + Pink Lotus + Timber!
PAL_WATER_TIMBER_HI = [
    rgb_to_bgr555(28, 32, 36),    # 1: crisp dark water/lily/timber outline
    0x5587,                       # 2: EXACT live Anim $07[2] spring water (0 color seam with 0x2C3!)
    rgb_to_bgr555(104, 64, 32),   # 3: dark wet timber / bridge rail shadow
    rgb_to_bgr555(192, 140, 72),  # 4: warm sunlit pier/log timber board
    rgb_to_bgr555(68, 176, 84),   # 5: lush floating lily-pad leaf green
    rgb_to_bgr555(244, 136, 180), # 6: lotus blossom soft rose-pink!
    rgb_to_bgr555(244, 240, 224), # 7: water ladder / ripple glint / lotus petal highlight
]
PAL_LOTUS_WATER_HI = PAL_WATER_TIMBER_HI

# Anim $10 (PC 0x22FE5C, 14B, Row 7 LO): Exact live Anim $07 water (idx 2,3,4,6 VERBATIM!)
# with crisp dark outline (idx 1) and clean warm river-stone water rocks (idx 5 & 7, ZERO green!)
PAL_SPRING_ANIM_LO = [
    rgb_to_bgr555(36, 32, 36),    # 1: crisp dark outline for water rocks & waterfalls
    0x3D26,                       # 2: exact live deep water
    0x5587,                       # 3: exact live mid spring water
    0x620B,                       # 4: exact live bright water ripple
    rgb_to_bgr555(78, 70, 64),    # 5: warm river-stone water-rock shadow (was murky olive 0x10E7!)
    0x620B,                       # 6: exact live waterfall foam / sparkle
    rgb_to_bgr555(136, 122, 108), # 7: warm river-stone water-rock midtone (was olive 0x192A!)
]

# Main $0A (PC 0x22F518, 70B = 35 words): Clones live Main $00, surgically fixing ONLY
# murky olive-green rock/cliff words on Row 2 LO (0,1,2,3,6) & mint cliff-bars on Row 5 LO (21..24)
# while preserving ALL grass (words 4,5,18,19,25,26,27,32,33,34) & tree trunks 100% verbatim!
MAIN_0A_PATCH_WORDS: dict[int, int] = {
    # Row 2 LO (cliffs, rock spires, canyon ledges — preserves grass words 4=0x19C6, 5=0x2669!)
    0: rgb_to_bgr555(36, 32, 36),    # [1] crisp charcoal-ink rock outline
    1: rgb_to_bgr555(76, 66, 58),    # [2] deep warm canyon river-stone shadow (was olive 57,57,32)
    2: rgb_to_bgr555(112, 98, 86),   # [3] warm granite-taupe rock midtone (was olive 82,74,49)
    3: rgb_to_bgr555(148, 132, 114), # [4] sunlit warm canyon stone (was olive 106,98,65)
    6: rgb_to_bgr555(184, 166, 144), # [7] warm sandstone/limestone cliff highlight (was olive 123,115,74)
    # Row 5 LO ($89 cliff bars 0x394/0x395 & flowers 0x0E1/0x0E2 — preserves grass words 25..27!)
    21: rgb_to_bgr555(36, 32, 36),   # [1] crisp dark outline
    22: rgb_to_bgr555(104, 94, 84),  # [2] warm carved stone shadow (was neon mint 82,131,115)
    23: rgb_to_bgr555(152, 138, 122),# [3] warm carved stone midtone (was neon mint 123,189,148)
    24: rgb_to_bgr555(224, 214, 196),# [4] warm limestone / white flower highlight (was mint 180,238,189)
}

# Exact 8x8 repeating blade texture of live Korok grass tile 0x034 ('.'=0x2669, '#'=0x1DE5)
# Applied to exterior grass background pixels so custom landmarks sit 100% seamlessly on 0x034!
KOROK_GRASS_8X8 = (
    "..#.....",
    ".#..#..#",
    "...#..#.",
    "..#..#..",
    ".#..#...",
    "......#.",
    ".....#..",
    "....#...",
)


def apply_korok_grass_texture(grid: list[list[int]], *, grass_idx: int = 6, blade_idx: int = 7) -> list[list[int]]:
    """Texture flat exterior grass_idx pixels with exact live 0x034 blade dither (0 seam!)."""
    out = [row[:] for row in grid]
    h, w = len(grid), len(grid[0])
    for y in range(h):
        pat = KOROK_GRASS_8X8[y & 7]
        for x in range(w):
            if out[y][x] == grass_idx and pat[x & 7] == "#":
                out[y][x] = blade_idx
    return out


# ---------------------------------------------------------------------------
# Perceptual Lab Quantization (1:1 Capcom Donor -> 7-color 3BPP Palette)
# ---------------------------------------------------------------------------
def _lab(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    return sic.rgb_to_lab(rgb)


def quantize_tile8_from_crop(
    im: Image.Image,
    x0: int,
    y0: int,
    pal7: list[int],
    *,
    bg_rgb_set: set[tuple[int, int, int]] | None = None,
    bg_target_idx: int = 6,
    allow_zero: bool = False,
    allowed_indices: tuple[int, ...] | None = None,
) -> tuple[int, ...]:
    """Extract an 8x8 tile at (x0,y0) from a literal Capcom PNG and quantize to 1..7."""
    pal_rgbs = [bgr555_to_rgb(w) for w in pal7]
    pal_labs = [_lab(c) for c in pal_rgbs]
    bg_rgb_set = bg_rgb_set or set()
    cand_indices = allowed_indices if allowed_indices is not None else (1, 2, 3, 4, 5, 6, 7)

    px_out: list[int] = []
    for dy in range(8):
        for dx in range(8):
            rgb = im.getpixel((x0 + dx, y0 + dy))[:3]
            if rgb in bg_rgb_set:
                px_out.append(0 if allow_zero else bg_target_idx)
                continue
            # Also treat pure magenta / cyan key colors in MCGFX sheets as background
            r, g, b = rgb
            if (r > 235 and g < 35 and b > 235) or (r < 25 and g > 230 and b > 230):
                px_out.append(0 if allow_zero else bg_target_idx)
                continue
            lab_c = _lab(rgb)
            best_i = cand_indices[0]
            best_d = 1e18
            for i in cand_indices:
                pl = pal_labs[i - 1]
                d = (lab_c[0] - pl[0]) ** 2 + (lab_c[1] - pl[1]) ** 2 + (lab_c[2] - pl[2]) ** 2
                if d < best_d:
                    best_d = d
                    best_i = i
            px_out.append(best_i)
    return tuple(px_out)


def extract_tile16_quads(
    im: Image.Image,
    x0: int,
    y0: int,
    pal7: list[int],
    *,
    bg_rgb_set: set[tuple[int, int, int]] | None = None,
    bg_target_idx: int = 6,
    allowed_indices: tuple[int, ...] | None = None,
) -> list[tuple[int, ...]]:
    """Extract 4 8x8 quadrants (TL, TR, BL, BR) from a 16x16 crop of a literal donor PNG."""
    return [
        quantize_tile8_from_crop(im, x0 + 0, y0 + 0, pal7, bg_rgb_set=bg_rgb_set, bg_target_idx=bg_target_idx, allowed_indices=allowed_indices),
        quantize_tile8_from_crop(im, x0 + 8, y0 + 0, pal7, bg_rgb_set=bg_rgb_set, bg_target_idx=bg_target_idx, allowed_indices=allowed_indices),
        quantize_tile8_from_crop(im, x0 + 0, y0 + 8, pal7, bg_rgb_set=bg_rgb_set, bg_target_idx=bg_target_idx, allowed_indices=allowed_indices),
        quantize_tile8_from_crop(im, x0 + 8, y0 + 8, pal7, bg_rgb_set=bg_rgb_set, bg_target_idx=bg_target_idx, allowed_indices=allowed_indices),
    ]


def grid16_to_quads(grid: list[list[int]]) -> list[tuple[int, ...]]:
    """Convert a 16x16 index grid into 4 8x8 quadrant tuples (TL, TR, BL, BR)."""
    return [
        tuple(grid[y][x] for y in range(0, 8) for x in range(0, 8)),
        tuple(grid[y][x] for y in range(0, 8) for x in range(8, 16)),
        tuple(grid[y][x] for y in range(8, 16) for x in range(0, 8)),
        tuple(grid[y][x] for y in range(8, 16) for x in range(8, 16)),
    ]


def enforce_grid_outline(
    grid: list[list[int]],
    *,
    bg_indices: set[int],
    outline_idx: int = 1,
    skip_right_edge: bool = False,
) -> list[list[int]]:
    """Enforce a crisp 1px dark outline around non-background foreground silhouette pixels."""
    h, w = len(grid), len(grid[0])
    out = [row[:] for row in grid]
    for y in range(h):
        for x in range(w):
            if grid[y][x] in bg_indices:
                continue
            if skip_right_edge and x == w - 1:
                continue
            touches_bg = False
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nx, ny = x + dx, y + dy
                if skip_right_edge and nx == w:
                    continue
                if nx < 0 or nx >= w or ny < 0 or ny >= h or grid[ny][nx] in bg_indices:
                    touches_bg = True
                    break
            if touches_bg:
                out[y][x] = outline_idx
    return out


def hflip_tile8(px: tuple[int, ...]) -> tuple[int, ...]:
    out = []
    for y in range(8):
        row = px[y * 8 : (y + 1) * 8]
        out.extend(reversed(row))
    return tuple(out)


def vflip_tile8(px: tuple[int, ...]) -> tuple[int, ...]:
    out = []
    for y in range(7, -1, -1):
        out.extend(px[y * 8 : (y + 1) * 8])
    return tuple(out)


class SheetPacker:
    """Packs 8x8 tiles into a 64-tile 3BPP sheet respecting exact hardware collision pools
    (walkable tt=0x00 vs solid tt=0x01/0x02) with automatic H/V flip deduplication!"""

    def __init__(
        self,
        slot: int,
        walk_locals: list[int],
        solid_locals: list[int],
        preserved: dict[int, tuple[int, ...]] | None = None,
    ):
        self.slot = slot
        self.base_char = slot * 64
        self.chars: list[tuple[int, ...]] = [tuple([0] * 64) for _ in range(64)]
        self.walk_pool = list(walk_locals)
        self.solid_pool = list(solid_locals)
        self.used_walk: dict[tuple[int, ...], tuple[int, int]] = {}
        self.used_solid: dict[tuple[int, ...], tuple[int, int]] = {}
        if preserved:
            for loc, px in preserved.items():
                self.chars[loc] = tuple(px)
                if loc in self.walk_pool:
                    self.walk_pool.remove(loc)
                if loc in self.solid_pool:
                    self.solid_pool.remove(loc)

    def pack(self, px: tuple[int, ...], *, walkable: bool) -> tuple[int, int]:
        """Return (global_char_id, hv_flip_bits) packing into the exact collision pool."""
        table = self.used_walk if walkable else self.used_solid
        pool = self.walk_pool if walkable else self.solid_pool

        # Check exact + H/V flip reuse within the SAME collision pool!
        variants = [
            (px, 0x0000),
            (hflip_tile8(px), 0x4000),
            (vflip_tile8(px), 0x8000),
            (vflip_tile8(hflip_tile8(px)), 0xC000),
        ]
        for cand, fl in variants:
            if cand in table:
                loc, _ = table[cand]
                return self.base_char + loc, fl

        if not pool:
            kind = "walkable" if walkable else "solid"
            raise RuntimeError(f"Slot {self.slot}: exhausted {kind} collision local pool!")
        loc = pool.pop(0)
        self.chars[loc] = px
        table[px] = (loc, 0)
        return self.base_char + loc, 0x0000

    def to_grid_text(self) -> str:
        grid = [[0] * 128 for _ in range(32)]
        for ci, px in enumerate(self.chars):
            tx, ty = (ci % 16) * 8, (ci // 16) * 8
            for dy in range(8):
                for dx in range(8):
                    grid[ty + dy][tx + dx] = px[dy * 8 + dx] & 7
        return sheet_codec.grid_to_text(grid)

    def to_editable_png(self, pal7: list[int], bg: int = KOROK_BG_WORD) -> Image.Image:
        """Render Yaze-editable 128x40 indexed PNG (32px sheet + 8px bottom swatch strip)."""
        im = Image.new("P", (128, 40), 0)
        # Build 256-entry RGB palette (entries 0..7 used, mirrored in 8..15)
        flat_pal = [0] * 768
        rgbs = [bgr555_to_rgb(bg)] + [bgr555_to_rgb(w) for w in pal7]
        for i, (r, g, b) in enumerate(rgbs):
            flat_pal[i * 3 : i * 3 + 3] = [r, g, b]
            flat_pal[(i + 8) * 3 : (i + 8) * 3 + 3] = [r, g, b]
        im.putpalette(flat_pal)

        for ci, px in enumerate(self.chars):
            tx, ty = (ci % 16) * 8, (ci // 16) * 8
            for dy in range(8):
                for dx in range(8):
                    im.putpixel((tx + dx, ty + dy), px[dy * 8 + dx] & 7)

        # Bottom 8px swatch strip (8 swatches x 16px wide = 128px)
        for sw in range(8):
            for y in range(32, 40):
                for x in range(sw * 16, (sw + 1) * 16):
                    im.putpixel((x, y), sw)
        return im


class DualSlotPacker:
    """Packs 8x8 tiles cleanly across two HIGH-half BG slots ($E8 Slot 5 + $E9 Slot 3),
    deduplicating H/V flips across BOTH sheets and matching exact hardware collision."""

    def __init__(self, primary: SheetPacker, secondary: SheetPacker):
        self.packers = (primary, secondary)

    def pack(self, px: tuple[int, ...], *, walkable: bool) -> tuple[int, int]:
        # First check reuse across BOTH packers
        variants = [
            (px, 0x0000),
            (hflip_tile8(px), 0x4000),
            (vflip_tile8(px), 0x8000),
            (vflip_tile8(hflip_tile8(px)), 0xC000),
        ]
        for pk in self.packers:
            table = pk.used_walk if walkable else pk.used_solid
            for cand, fl in variants:
                if cand in table:
                    loc, _ = table[cand]
                    return pk.base_char + loc, fl
        # Otherwise allocate from whichever packer still has pool capacity
        for pk in self.packers:
            pool = pk.walk_pool if walkable else pk.solid_pool
            if pool:
                return pk.pack(px, walkable=walkable)
        kind = "walkable" if walkable else "solid"
        raise RuntimeError(f"DualSlotPacker: exhausted {kind} pool across both Slot 5 & Slot 3!")


def make_tile16_words(
    packer: SheetPacker | DualSlotPacker,
    quads: list[tuple[int, ...]],
    *,
    pal_row: int,
    walkable: bool | tuple[bool, bool, bool, bool],
    priority: int = 0,
) -> list[int]:
    if not (2 <= pal_row <= 7):
        raise ValueError(f"Forbidden HUD/out-of-range palette row {pal_row} (must be 2..7)")
    walks = (walkable, walkable, walkable, walkable) if isinstance(walkable, bool) else walkable
    words = []
    for qpx, wflag in zip(quads, walks):
        ch, fl = packer.pack(qpx, walkable=wflag)
        word = (ch & 0x03FF) | ((pal_row & 7) << 10) | ((priority & 1) << 13) | fl
        words.append(word)
    return words


def hmirror_tile16_words(words: list[int]) -> list[int]:
    """Horizontal mirror of a 4-quadrant Tile16 word list (swaps L/R and toggles bit 14)."""
    tl, tr, bl, br = words
    return [tr ^ 0x4000, tl ^ 0x4000, br ^ 0x4000, bl ^ 0x4000]


def load_preserved_slot3_from_rom(rom_path: Path) -> dict[int, tuple[int, ...]]:
    rom = rom_path.read_bytes()
    sheets = sic.decode_sheet_chars(rom, [0x3D])
    chars_3d = sheets[0x3D]
    return {loc: tuple(chars_3d[loc]) for loc in PRESERVED_SLOT3_LOCALS}


def load_preserved_slot5_from_rom(rom_path: Path) -> dict[int, tuple[int, ...]]:
    rom = rom_path.read_bytes()
    sheets = sic.decode_sheet_chars(rom, [0x45])
    chars_45 = sheets[0x45]
    return {loc: tuple(chars_45[loc]) for loc in PRESERVED_SLOT5_LOCALS}


def build_from_donors(base_rom: Path) -> tuple[str, str, Image.Image, Image.Image, dict[str, Any]]:
    for p in (
        DONOR_FOREST1, DONOR_FOREST2, DONOR_MV3, DONOR_MV4, DONOR_MV5,
        DONOR_DS2, DONOR_SWAMP2, DONOR_MINISH_LAKE, DONOR_MINISH_VIL,
    ):
        if not p.is_file():
            raise FileNotFoundError(f"Missing required literal Capcom donor sheet: {p}")

    im_f1 = Image.open(DONOR_FOREST1).convert("RGB")
    im_f2 = Image.open(DONOR_FOREST2).convert("RGB")
    im_ds2 = Image.open(DONOR_DS2).convert("RGB")
    im_sw2 = Image.open(DONOR_SWAMP2).convert("RGB")
    im_lake = Image.open(DONOR_MINISH_LAKE).convert("RGB")
    im_vil = Image.open(DONOR_MINISH_VIL).convert("RGB")

    # True Forest2 seafoam grass bg only (NEVER sample dark bark at 192,80!)
    f2_bg = {im_f2.getpixel((240, 80)), (48, 128, 112), (64, 168, 136), (80, 192, 144), (128, 240, 160)}

    preserved_s3 = load_preserved_slot3_from_rom(base_rom)
    preserved_s5 = load_preserved_slot5_from_rom(base_rom)
    p5 = SheetPacker(5, SLOT5_WALK_LOCALS, SLOT5_SOLID_LOCALS, preserved=preserved_s5)
    p3 = SheetPacker(3, SLOT3_WALK_LOCALS, SLOT3_SOLID_LOCALS, preserved=preserved_s3)
    dual = DualSlotPacker(p5, p3)
    dual3 = DualSlotPacker(p3, p5)

    tiles_out: list[dict[str, Any]] = []
    slot_iter = iter(FREE_TILE16_SLOTS)

    WOOD_IDX = (1, 2, 3, 4, 6, 7)   # Row 3 HI warm cedar wood + exact Korok grass
    STONE_IDX = (1, 2, 4, 5, 6, 7)  # Row 3 HI clean warm river-stone + exact Korok grass (0 green!)

    def add_tile(name: str, words: list[int], role: str, donor: str, walkable_desc: str) -> int:
        tid = next(slot_iter)
        tiles_out.append({
            "id": f"0x{tid:03X}",
            "name": name,
            "role": role,
            "walkable": walkable_desc,
            "donor": donor,
            "global_words": [f"0x{w:04X}" for w in words],
        })
        return tid

    # ------------------------------------------------------------------
    # 1. NE Wind-Seed Golden Acorn Shrine (4x4 symmetric from Minish Village.gif!)
    #    Dedicated 100%-FREE Row 2 HI (PAL_SHRINE_GOLD_HI): rich 4-tone Capcom
    #    3D golden dome shading (cream specular, sunlit gold, warm amber ribs,
    #    deep chestnut eaves & carved timber sanctuary base) + crisp #181018
    #    1px dark espresso outline around finial, cap, portholes, rim & doorway!
    # ------------------------------------------------------------------
    shrine_crop = im_vil.crop((88, 50, 120, 114)).copy()
    grass_rgb = bgr555_to_rgb(PAL_SHRINE_GOLD_HI[5])  # idx 6 = exact Korok grass #4A9C4A
    pal2_labs = [_lab(bgr555_to_rgb(w)) for w in PAL_SHRINE_GOLD_HI]

    shrine_idx: list[list[int]] = [[6] * 32 for _ in range(64)]
    for y in range(64):
        for x in range(32):
            # Smooth tapered finial spike (y=2..14, centered at x=31.5)
            finial_hw = 0.8 + max(0.0, (y - 2) * 0.48)
            inside_finial = (2 <= y <= 14) and ((31.5 - x) <= finial_hw)
            # Wide rounded golden acorn dome (y=8..46)
            dx_c = (x - 31.5) / 29.8
            dy_c = (y - 27.5) / 18.8
            inside_dome = (8 <= y <= 46) and ((dx_c * dx_c + dy_c * dy_c) <= 1.0)
            # Recessed carved-timber sanctuary base (y=44..59, x=11..31; excludes donor front bench!)
            inside_base = (44 <= y <= 59) and (x >= 11)
            if not (inside_finial or inside_dome or inside_base):
                shrine_idx[y][x] = 6
                continue
            r, g, b = shrine_crop.getpixel((x, y))
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            if inside_finial and y <= 12:
                # Silver-cream sculpted finial spike w/ chestnut base collar
                if lum < 75:
                    shrine_idx[y][x] = 1
                elif lum < 145:
                    shrine_idx[y][x] = 2
                elif lum < 198:
                    shrine_idx[y][x] = 3
                else:
                    shrine_idx[y][x] = 5
            elif y >= 45 and not (y == 45 and x < 12):
                # Recessed carved-timber sanctuary house walls under the golden cap
                if lum < 72:
                    shrine_idx[y][x] = 1
                elif lum < 140:
                    shrine_idx[y][x] = 2
                elif lum < 195:
                    shrine_idx[y][x] = 3
                else:
                    shrine_idx[y][x] = 4
            else:
                # Golden acorn dome: preserve ALL Capcom rib & crown shading gradients!
                # Donor sunlit halo lum > 224 -> idx 5; mid-gold 196..224 -> idx 4;
                # shaded golden-amber ribs 138..196 -> idx 3; deep chestnut grooves 72..138 -> idx 2; dark < 72 -> idx 1
                if lum < 72:
                    shrine_idx[y][x] = 1
                elif lum < 132:
                    shrine_idx[y][x] = 2
                elif lum < 196:
                    shrine_idx[y][x] = 3
                elif lum < 226:
                    shrine_idx[y][x] = 4
                else:
                    shrine_idx[y][x] = 5

    # Enforce crisp 1px dark espresso outline (idx 1) around entire outer acorn silhouette!
    shrine_idx = enforce_grid_outline(shrine_idx, bg_indices={6, 7}, outline_idx=1, skip_right_edge=True)

    # Crisp architectural detailing:
    #  - Clean scalloped golden-cap rim shadow separating the wide dome from the recessed timber walls!
    for x in range(11, 32):
        # Scalloped eave underside contour at y=44..46
        eave_y = 45 if ((x % 4) in (0, 1)) else 44
        shrine_idx[eave_y][x] = 1
        if eave_y + 1 < 60:
            shrine_idx[eave_y + 1][x] = 2
        if eave_y - 1 >= 0 and shrine_idx[eave_y - 1][x] in (4, 5):
            shrine_idx[eave_y - 1][x] = 3
    #  - Subtle timber vertical pillars on recessed sanctuary base (x=15, x=20)
    for y in range(47, 59):
        shrine_idx[y][15] = 2
        shrine_idx[y][16] = 3
        shrine_idx[y][20] = 2
    #  - Crisp arched doorway (x=24..31, y=49..59) w/ warm timber arch & deep dark sanctuary interior!
    for y in range(50, 59):
        shrine_idx[y][24] = 1
        shrine_idx[y][25] = 2 if y == 50 else 3  # wooden doorframe
        for x in range(26, 32):
            shrine_idx[y][x] = 1  # deep dark doorway interior
    for x in range(25, 32):
        shrine_idx[49][x] = 1  # top doorway outline
        shrine_idx[50][x] = 3 if x >= 26 else 2  # warm carved arch lintel
        shrine_idx[51][x] = 2 if x == 26 else 1
        shrine_idx[57][x] = 2 if x >= 26 else 3  # recessed entrance step
        shrine_idx[58][x] = 3 if x >= 26 else 2  # sunlit threshold stone
        shrine_idx[59][x] = 1
    shrine_idx[50][25] = 1
    #  - Crisp dark attic porthole trim (re-accentuate center window at x=27..31, y=31..39)
    for y in range(31, 38):
        if shrine_idx[y][27] in (3, 4):
            shrine_idx[y][27] = 2
    #  - Subtle grounded Korok dark-moss ambient drop shadow strictly beneath the recessed base!
    for x in range(11, 32):
        if shrine_idx[60][x] == 6:
            shrine_idx[60][x] = 7
    for x in range(13, 32):
        if shrine_idx[61][x] == 6:
            shrine_idx[61][x] = 7
    # Texture exterior Korok grass with exact 0x034 blade pattern so ZERO 4x4 box seam appears!
    shrine_idx = apply_korok_grass_texture(shrine_idx, grass_idx=6, blade_idx=7)

    shrine_grid: list[list[str]] = [[""] * 4 for _ in range(4)]
    for ry in range(4):
        left_words: list[list[int]] = []
        for cx in range(2):
            sub16 = [row[cx * 16 : cx * 16 + 16] for row in shrine_idx[ry * 16 : ry * 16 + 16]]
            q = grid16_to_quads(sub16)
            w = make_tile16_words(dual, q, pal_row=2, walkable=False)
            tid = add_tile(
                f"KOROK_SHRINE_R{ry}C{cx}", w, "shrine_pavilion",
                f"Minish Village.gif ({88+cx*16},{50+ry*16})", "solid",
            )
            shrine_grid[ry][cx] = f"0x{tid:03X}"
            left_words.append(w)
        for cx, src_w in ((2, left_words[1]), (3, left_words[0])):
            mw = hmirror_tile16_words(src_w)
            tid = add_tile(
                f"KOROK_SHRINE_R{ry}C{cx}", mw, "shrine_pavilion",
                "Minish Village.gif (H-mirror)", "solid",
            )
            shrine_grid[ry][cx] = f"0x{tid:03X}"

    # 2. Hollow Tree-Stump Korok Nook (2x2 centered from MCGFX/Forest2.png x=216..248, y=80..112!) -> FREE Row 3 HI!
    #    Preserves 100% of dark cedar bark & roots (never erasing (48,32,64)!), keeps hollow star
    #    interior crisp espresso (idx 1), textures exterior grass with exact 0x034 blades!
    pal3_labs = [_lab(bgr555_to_rgb(w)) for w in PAL_BARK_WOOD_HI]
    stump_idx: list[list[int]] = [[6] * 32 for _ in range(32)]
    for sy in range(32):
        for sx in range(32):
            dx_s, dy_s = sx - 15.5, sy - 15.5
            if (dx_s * dx_s) / 225.0 + (dy_s * dy_s) / 215.0 > 1.0:
                stump_idx[sy][sx] = 6
                continue
            r, g_c, b = im_f2.getpixel((216 + sx, 80 + sy))
            # Forest2 seafoam/teal exterior grass -> exact Korok grass (preserves all dark cedar bark!)
            if (g_c > r + 24 and g_c > 110) or ((r, g_c, b) in f2_bg):
                stump_idx[sy][sx] = 6
                continue
            lum = 0.299 * r + 0.587 * g_c + 0.114 * b
            if lum < 58:
                stump_idx[sy][sx] = 1  # dark hollow star & bark crevices
                continue
            lab_c = _lab((r, g_c, b))
            best_i = 2
            best_d = 1e18
            for i in (1, 2, 3, 4):
                pl = pal3_labs[i - 1]
                d = (lab_c[0] - pl[0]) ** 2 + (lab_c[1] - pl[1]) ** 2 + (lab_c[2] - pl[2]) ** 2
                if d < best_d:
                    best_d = d
                    best_i = i
            stump_idx[sy][sx] = best_i
    for sy in range(9, 19):
        for sx in range(10, 22):
            if stump_idx[sy][sx] == 6:
                stump_idx[sy][sx] = 1
    stump_idx = enforce_grid_outline(stump_idx, bg_indices={6, 7}, outline_idx=1)
    for sx in range(6, 26):
        if stump_idx[30][sx] == 6 and stump_idx[29][sx] == 1:
            stump_idx[30][sx] = 7
    stump_idx = apply_korok_grass_texture(stump_idx, grass_idx=6, blade_idx=7)

    stump_grid: list[list[str]] = [[""] * 2 for _ in range(2)]
    for ry in range(2):
        for cx in range(2):
            sub16 = [row[cx * 16 : cx * 16 + 16] for row in stump_idx[ry * 16 : ry * 16 + 16]]
            q = grid16_to_quads(sub16)
            w = make_tile16_words(dual3, q, pal_row=3, walkable=False)
            tid = add_tile(
                f"KOROK_STUMP_R{ry}C{cx}", w, "hollow_stump",
                f"MCGFX/Forest2.png ({216+cx*16},{80+ry*16})", "solid",
            )
            stump_grid[ry][cx] = f"0x{tid:03X}"

    # 3. Capcom Minish Horizontal Log/Timber Bridge (from Minish Village.gif x=644..712, y=456..488!)
    water_rgb = bgr555_to_rgb(PAL_WATER_TIMBER_HI[1])  # exact live Anim $07[2] 0x5587 spring water!
    log_top_tile = Image.new("RGB", (16, 16), water_rgb)
    log_top_tile.paste(im_vil.crop((696, 456, 712, 464)), (0, 8))
    q_log_top = extract_tile16_quads(log_top_tile, 0, 0, PAL_WATER_TIMBER_HI, bg_target_idx=2, allowed_indices=(1, 2, 3, 4, 7))
    q_log_top = [q_log_top[0], q_log_top[0], q_log_top[2], q_log_top[2]]
    w_log_top = make_tile16_words(dual, q_log_top, pal_row=7, walkable=False)
    t_log_top = add_tile("KOROK_LOG_BRIDGE_TOP", w_log_top, "log_bridge", "Minish Village.gif (696,456)", "solid")

    q_log_deck = extract_tile16_quads(im_vil, 688, 464, PAL_BARK_WOOD_HI, bg_target_idx=3, allowed_indices=(1, 2, 3, 4))
    q_log_deck = [q_log_deck[0], q_log_deck[0], q_log_deck[2], q_log_deck[2]]
    w_log_deck = make_tile16_words(dual, q_log_deck, pal_row=3, walkable=True)
    t_log_deck = add_tile("KOROK_LOG_BRIDGE_DECK", w_log_deck, "log_bridge", "Minish Village.gif (688,464)", "walkable")

    log_bot_tile = Image.new("RGB", (16, 16), water_rgb)
    log_bot_tile.paste(im_vil.crop((696, 480, 712, 488)), (0, 0))
    q_log_bot = extract_tile16_quads(log_bot_tile, 0, 0, PAL_WATER_TIMBER_HI, bg_target_idx=2, allowed_indices=(1, 2, 3, 4, 7))
    q_log_bot = [q_log_bot[0], q_log_bot[0], q_log_bot[2], q_log_bot[2]]
    w_log_bot = make_tile16_words(dual, q_log_bot, pal_row=7, walkable=False)
    t_log_bot = add_tile("KOROK_LOG_BRIDGE_BOT", w_log_bot, "log_bridge", "Minish Village.gif (696,480)", "solid")

    q_log_col_l = extract_tile16_quads(im_vil, 644, 464, PAL_BARK_WOOD_HI, bg_target_idx=3, allowed_indices=(1, 2, 3, 4))
    w_log_col_l = make_tile16_words(dual, q_log_col_l, pal_row=3, walkable=True)
    t_log_col_l = add_tile("KOROK_LOG_ARCH_L", w_log_col_l, "log_bridge", "Minish Village.gif (644,464)", "walkable")
    t_log_col_r = add_tile("KOROK_LOG_ARCH_R", hmirror_tile16_words(w_log_col_l), "log_bridge", "Minish Village.gif (H-mirror)", "walkable")

    # 4. Warm Timber Garrison Overlook Deck & Pier (from Minish Village (Lake).png!)
    def normalize_lake_water(crop_im: Image.Image) -> Image.Image:
        out_im = crop_im.copy()
        for py in range(out_im.height):
            for px in range(out_im.width):
                r, g, b = out_im.getpixel((px, py))
                if b > r + 18 and b > g + 8 and r < 95:
                    out_im.putpixel((px, py), water_rgb)
        return out_im

    q_pier_deck = extract_tile16_quads(im_lake, 240, 112, PAL_BARK_WOOD_HI, bg_target_idx=3, allowed_indices=(1, 2, 3, 4))
    q_pier_deck = [q_pier_deck[0], q_pier_deck[0], q_pier_deck[2], q_pier_deck[2]]
    w_pier_deck = make_tile16_words(dual, q_pier_deck, pal_row=3, walkable=True)
    t_pier_deck = add_tile("KOROK_PIER_DECK", w_pier_deck, "garrison_pier", "Minish Village (Lake).png (240,112)", "walkable")

    pier_edge_im = normalize_lake_water(im_lake.crop((288, 152, 304, 168)))
    q_pier_edge = extract_tile16_quads(pier_edge_im, 0, 0, PAL_WATER_TIMBER_HI, bg_target_idx=2, allowed_indices=(1, 2, 3, 4, 7))
    q_pier_edge = [q_pier_edge[0], q_pier_edge[0], q_pier_edge[2], q_pier_edge[2]]
    w_pier_edge = make_tile16_words(dual, q_pier_edge, pal_row=7, walkable=False)
    t_pier_edge = add_tile("KOROK_PIER_EDGE_S", w_pier_edge, "garrison_pier", "Minish Village (Lake).png (288,152)", "solid")

    pier_post_im = normalize_lake_water(im_lake.crop((336, 152, 352, 168)))
    q_pier_post = extract_tile16_quads(pier_post_im, 0, 0, PAL_WATER_TIMBER_HI, bg_target_idx=2, allowed_indices=(1, 2, 3, 4, 7))
    w_pier_post = make_tile16_words(dual, q_pier_post, pal_row=7, walkable=False)
    t_pier_post = add_tile("KOROK_PIER_POST", w_pier_post, "garrison_pier", "Minish Village (Lake).png (336,152)", "solid")

    # 5. Sunlit Clover Ground, Crisp Warm River-Stone Stepping Pebbles & Capcom Wildflower Cluster!
    q_clover = extract_tile16_quads(im_vil, 128, 144, PAL_CANOPY_DOME_HI, bg_target_idx=5)
    w_clover = make_tile16_words(dual, q_clover, pal_row=4, walkable=True)
    t_clover = add_tile("KOROK_CLOVER_GROUND", w_clover, "ground_dressing", "Minish Village.gif (128,144)", "walkable")

    # Crisp dark-outlined warm grey-brown stepping stones (MCGFX/Forest2.png 208,16 -> Row 3 HI STONE_IDX, 0 green!)
    q_step = extract_tile16_quads(
        im_f2, 208, 16, PAL_BARK_WOOD_HI,
        bg_rgb_set=f2_bg, bg_target_idx=6, allowed_indices=STONE_IDX,
    )
    w_step = make_tile16_words(dual, q_step, pal_row=3, walkable=True)
    t_step = add_tile("KOROK_STEP_STONE", w_step, "ground_dressing", "MCGFX/Forest2.png (208,16)", "walkable")

    # Literal Capcom 3-petal white-and-gold wildflower cluster (MCGFX/Forest1.png 128,64 -> Row 2 HI!)
    # Cleanly maps Forest1 orange soil backdrop -> exact Korok grass (idx 6), emerald foliage -> idx 7,
    # cream petals -> idx 5, golden core -> idx 4 (spotless top rows, ZERO black rings!)
    blossom_grid: list[list[int]] = [[6] * 16 for _ in range(16)]
    for py in range(4, 16):
        for px in range(16):
            r, g, b = im_f1.getpixel((128 + px, 64 + py))
            if r > 230 and g > 220 and b > 180:
                blossom_grid[py][px] = 5  # bright cream flower petal!
            elif r > 175 and g > 130 and b < 95 and (r - g) < 55:
                blossom_grid[py][px] = 4  # vivid golden flower core!
            elif r > 165 and g < 165 and b < 115:
                blossom_grid[py][px] = 6  # Forest1 orange dirt -> exact Korok grass!
            elif g > r + 15 and g > 110:
                blossom_grid[py][px] = 7  # emerald clover leaf!
            else:
                blossom_grid[py][px] = 6
    # Match $82(31,0) solid cliff wall + (31,1) 0x2BD waterfall cliff mirror
    # Also apply subtle 0x034 grass blade texture to Lantern, Wildflower, & KorokBush exterior!
    blossom_grid = apply_korok_grass_texture(blossom_grid, grass_idx=6, blade_idx=7)
    q_blossom = grid16_to_quads(blossom_grid)
    w_blossom = make_tile16_words(dual, q_blossom, pal_row=2, walkable=True)
    t_blossom = add_tile("KOROK_WIND_BLOSSOM", w_blossom, "ground_dressing", "MCGFX/Forest1.png (128,64)", "walkable")

    # 6. Rounded 16x16 Capcom Lily Pads & Rose-Pink Lotus Blossoms on Exact 0x5587 Spring Water (Row 7 HI!)
    #    Uses literal circular notched lily-pad silhouette from MCGFX/Swamp2.png (0, 32) — ZERO cut-off edges!
    def build_swamp2_lily_grid(*, flip_h: bool = False, ripple: bool = False, lotus_mode: str = "none") -> list[list[int]]:
        g = [[2] * 16 for _ in range(16)]
        for py in range(16):
            for px in range(16):
                sx = (15 - px) if flip_h else px
                r, g_c, b = im_sw2.getpixel((0 + sx, 32 + py))
                # In Swamp2 (0,32): cyan pad interior = high g & b, low r; dark outline = low lum; dark green exterior = bg water!
                if b > 170 and g_c > 170 and r < 140:
                    g[py][px] = 5  # lush lily-pad leaf green
                elif r < 45 and g_c < 75 and b < 75 and (1 <= px <= 14 and 1 <= py <= 14):
                    g[py][px] = 1  # crisp dark outline from donor
                else:
                    g[py][px] = 2  # exact 0x5587 spring water!
        # Enforce clean 1px dark outline around entire circular notched lily pad!
        g = enforce_grid_outline(g, bg_indices={2}, outline_idx=1)
        # Subtle sunlit vein glint near pad center
        if lotus_mode == "none":
            for vx, vy in ((6, 6), (7, 5), (8, 5), (5, 7)):
                ux = (15 - vx) if flip_h else vx
                if g[vy][ux] == 5:
                    g[vy][ux] = 7
            if ripple:
                # Subtle bright spring-water ripple ring outside lower rim
                for rx, ry in ((3, 14), (4, 15), (11, 15), (12, 14)):
                    if g[ry][rx] == 2:
                        g[ry][rx] = 7
        elif lotus_mode == "single":
            # Crisp dark-outlined single rose-pink & cream lotus blossom centered on the pad!
            # Compact 8x7 symmetric flower sitting neatly inside the lily pad
            flower = [
                "  1111  ",
                " 167761 ",
                "16677661",
                "16666661",
                " 166661 ",
                "  1111  ",
            ]
            for fy, row in enumerate(flower):
                for fx, ch in enumerate(row):
                    if ch != " ":
                        g[4 + fy][4 + fx] = int(ch)
        elif lotus_mode == "pair":
            # Twin budding rose-pink lotus blossoms resting cleanly inside the lily pad!
            bud = [
                " 111 ",
                "16761",
                "16661",
                " 111 ",
            ]
            for bx, by in ((3, 4), (8, 7)):
                for fy, row in enumerate(bud):
                    for fx, ch in enumerate(row):
                        if ch != " ":
                            g[by + fy][bx + fx] = int(ch)
        return g

    q_lily_step = grid16_to_quads(build_swamp2_lily_grid(flip_h=False, ripple=False, lotus_mode="none"))
    w_lily_step = make_tile16_words(dual3, q_lily_step, pal_row=7, walkable=True)
    t_lily_step = add_tile("KOROK_LILY_STEP", w_lily_step, "spring_water", "MCGFX/Swamp2.png (0,32)", "walkable")

    q_lotus_bloom = grid16_to_quads(build_swamp2_lily_grid(flip_h=False, ripple=False, lotus_mode="single"))
    w_lotus_bloom = make_tile16_words(dual3, q_lotus_bloom, pal_row=7, walkable=False)
    t_lotus_bloom = add_tile("KOROK_LOTUS_BLOOM", w_lotus_bloom, "spring_water", "MCGFX/Swamp2.png (0,32)+Lotus", "solid")

    q_lotus_pair = grid16_to_quads(build_swamp2_lily_grid(flip_h=True, ripple=False, lotus_mode="pair"))
    w_lotus_pair = make_tile16_words(dual3, q_lotus_pair, pal_row=7, walkable=False)
    t_lotus_pair = add_tile("KOROK_LOTUS_PAIR", w_lotus_pair, "spring_water", "MCGFX/Swamp2.png (0,32)+LotusPair", "solid")

    q_pollen_pad = grid16_to_quads(build_swamp2_lily_grid(flip_h=True, ripple=True, lotus_mode="none"))
    w_pollen_pad = make_tile16_words(dual3, q_pollen_pad, pal_row=7, walkable=False)
    t_pollen_pad = add_tile("KOROK_CARVED_LILY_PAD", w_pollen_pad, "spring_water", "MCGFX/Swamp2.png (0,32) rippled", "solid")

    # 7. Deepwood Ancient Warm-Stone Ruins & Garrison Transition Plinths (Row 3 HI STONE_IDX — ZERO green cast, ZERO pale triangles!)
    def build_outlined_stone_plinth(x0: int, y0: int, *, inset_x: int = 1, bottom_grass: bool = False) -> list[tuple[int, ...]]:
        q_raw = extract_tile16_quads(im_ds2, x0, y0, PAL_BARK_WOOD_HI, bg_target_idx=5, allowed_indices=STONE_IDX)
        # Reassemble to 16x16 to cleanly frame left/right grass margins & enforce crisp 1px dark outline!
        g = [[6] * 16 for _ in range(16)]
        for qi, (qx, qy) in enumerate(((0, 0), (8, 0), (0, 8), (8, 8))):
            for dy in range(8):
                for dx in range(8):
                    g[qy + dy][qx + dx] = q_raw[qi][dy * 8 + dx]
        for y in range(16):
            for x in range(16):
                if x < inset_x or x >= 16 - inset_x:
                    g[y][x] = 6
                if bottom_grass and y == 15:
                    g[y][x] = 7 if (inset_x <= x < 16 - inset_x) else 6
        g = enforce_grid_outline(g, bg_indices={6, 7}, outline_idx=1)
        # Keep symmetric left/right halves to save solid char locals!
        for y in range(16):
            for x in range(8):
                g[y][15 - x] = g[y][x]
        return grid16_to_quads(g)

    q_ivy_block = extract_tile16_quads(im_ds2, 80, 64, PAL_BARK_WOOD_HI, bg_target_idx=5, allowed_indices=STONE_IDX)
    w_ivy_block = make_tile16_words(dual3, q_ivy_block, pal_row=3, walkable=False)
    t_ivy_block = add_tile("KOROK_IVY_RUIN_WALL", w_ivy_block, "garrison_transition", "MCGFX/DeepwoodShrine2.png (80,64)", "solid")

    q_ivy_plinth_t = build_outlined_stone_plinth(96, 16, inset_x=1, bottom_grass=False)
    w_ivy_plinth_t = make_tile16_words(dual3, q_ivy_plinth_t, pal_row=3, walkable=False)
    t_ivy_plinth_t = add_tile("KOROK_IVY_PLINTH_TOP", w_ivy_plinth_t, "garrison_transition", "MCGFX/DeepwoodShrine2.png (96,16)", "solid")

    q_ivy_plinth_b = build_outlined_stone_plinth(80, 32, inset_x=1, bottom_grass=True)
    w_ivy_plinth_b = make_tile16_words(dual3, q_ivy_plinth_b, pal_row=3, walkable=False)
    t_ivy_plinth_b = add_tile("KOROK_IVY_PLINTH_BOT", w_ivy_plinth_b, "garrison_transition", "MCGFX/DeepwoodShrine2.png (80,32)", "solid")

    # Warm grass-framed mossy stepping slabs (MCGFX/Forest2.png 192,16 -> Row 3 HI STONE_IDX, 0 green!)
    q_ivy_pave = extract_tile16_quads(
        im_f2, 192, 16, PAL_BARK_WOOD_HI,
        bg_rgb_set=f2_bg, bg_target_idx=6, allowed_indices=STONE_IDX,
    )
    w_ivy_pave = make_tile16_words(dual3, q_ivy_pave, pal_row=3, walkable=True)
    t_ivy_pave = add_tile("KOROK_MOSSY_PAVE", w_ivy_pave, "garrison_transition", "MCGFX/Forest2.png (192,16)", "walkable")

    # Carved warm river-stone Korok Stone Ring (MCGFX/Forest2.png 96,112 -> Row 3 HI STONE_IDX!)
    # Round off outer 4 square beige corners to exact Korok grass (idx 6) so the ring floats cleanly on meadow!
    ring_q = extract_tile16_quads(
        im_f2, 96, 112, PAL_BARK_WOOD_HI,
        bg_rgb_set=f2_bg, bg_target_idx=6, allowed_indices=STONE_IDX,
    )
    ring_g = [[6] * 16 for _ in range(16)]
    for qi, (qx, qy) in enumerate(((0, 0), (8, 0), (0, 8), (8, 8))):
        for dy in range(8):
            for dx in range(8):
                px, py = qx + dx, qy + dy
                if (px - 7.5) ** 2 + (py - 7.5) ** 2 <= 62.0:
                    ring_g[py][px] = ring_q[qi][dy * 8 + dx]
                else:
                    ring_g[py][px] = 6
    q_ivy_crest = grid16_to_quads(ring_g)
    w_ivy_crest = make_tile16_words(dual3, q_ivy_crest, pal_row=3, walkable=True)
    t_ivy_crest = add_tile("KOROK_WIND_CREST_TILE", w_ivy_crest, "garrison_transition", "MCGFX/Forest2.png (96,112)", "walkable")

    # 8. Crisp Outlined Golden Minish Toadstool-Lantern (Row 2 HI!) & Seamless Korok Golden-Berry Bush (Row 2 HI!)
    lantern_grid: list[list[int]] = [[6] * 16 for _ in range(16)]
    for py in range(16):
        for px in range(16):
            dx_l, dy_l = px - 7.5, py - 7.0
            in_cap = (dx_l * dx_l) / 38.0 + (dy_l * dy_l) / 36.0 <= 1.0
            in_stem = (11 <= py <= 13) and (4 <= px <= 11)
            if not (in_cap or in_stem):
                lantern_grid[py][px] = 6
                continue
            rgb = im_vil.getpixel((175 + px, 174 + py))
            lab_c = _lab(rgb)
            best_i = 2
            best_d = 1e18
            for i in (1, 2, 3, 4, 5):
                pl = pal2_labs[i - 1]
                d = (lab_c[0] - pl[0]) ** 2 + (lab_c[1] - pl[1]) ** 2 + (lab_c[2] - pl[2]) ** 2
                if d < best_d:
                    best_d = d
                    best_i = i
            lantern_grid[py][px] = best_i
    lantern_grid = enforce_grid_outline(lantern_grid, bg_indices={6, 7}, outline_idx=1)
    for px in range(4, 12):
        if lantern_grid[14][px] == 6:
            lantern_grid[14][px] = 7  # subtle grounded shadow
    for py in range(16):
        for px in range(8):
            lantern_grid[py][15 - px] = lantern_grid[py][px]
    lantern_grid = apply_korok_grass_texture(lantern_grid, grass_idx=6, blade_idx=7)
    for py in range(16):
        for px in range(8):
            lantern_grid[py][15 - px] = lantern_grid[py][px]
    q_lantern = grid16_to_quads(lantern_grid)
    w_lantern = make_tile16_words(dual3, q_lantern, pal_row=2, walkable=False)
    t_lantern = add_tile("KOROK_LANTERN_POST", w_lantern, "sanctuary_props", "Minish Village.gif (175,174)", "solid")

    # Seamless rounded Korok Forest Bush with golden blossom buds (MCGFX/Forest2.png 96,48 -> Row 2 HI!)
    # Uses an explicit boolean in_bush mask so the 1px dark espresso outline wraps 360 degrees cleanly
    # while exterior corners remain exact Korok grass idx 6 (ZERO square box against 0x034!).
    in_bush = [[False] * 16 for _ in range(16)]
    for py in range(16):
        for px in range(16):
            dx_b, dy_b = px - 7.5, py - 7.3
            # Organic scalloped bush dome silhouette
            scallop = 0.08 if ((px in (4, 5, 10, 11) and py <= 4) or (py in (6, 7) and px in (1, 14))) else 0.0
            in_bush[py][px] = ((dx_b * dx_b) / 45.0 + (dy_b * dy_b) / 38.0) <= (1.0 + scallop)

    bush_grid: list[list[int]] = [[6] * 16 for _ in range(16)]
    for py in range(16):
        for px in range(16):
            if not in_bush[py][px]:
                bush_grid[py][px] = 6
                continue
            # 1px crisp dark outline wherever bush meets exterior grass!
            is_edge = any(
                (px + dx < 0 or px + dx >= 16 or py + dy < 0 or py + dy >= 16 or not in_bush[py + dy][px + dx])
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))
            )
            if is_edge:
                bush_grid[py][px] = 1
            elif py >= 10:
                bush_grid[py][px] = 7  # deep lush lower foliage shadow
            else:
                r, g_c, b = im_f2.getpixel((96 + px, 48 + py))
                lum = 0.299 * r + 0.587 * g_c + 0.114 * b
                bush_grid[py][px] = 6 if (lum > 142 and py <= 8) else 7
    # Crisp scalloped foliage shadow crease & golden Korok blossom buds on upper crown
    for bx, by, col in (
        (5, 4, 4), (6, 4, 5), (5, 5, 3),
        (4, 8, 4), (5, 8, 5), (6, 9, 1),
        (7, 6, 4), (7, 7, 3),
    ):
        if in_bush[by][bx] and bush_grid[by][bx] != 1:
            bush_grid[by][bx] = col
    for px in range(4, 12):
        if not in_bush[14][px]:
            bush_grid[14][px] = 7  # subtle grounded shadow under bush
    # Texture exterior grass corners only (never overwriting interior bush leaves!)
    for py in range(16):
        pat = KOROK_GRASS_8X8[py & 7]
        for px in range(16):
            if not in_bush[py][px] and bush_grid[py][px] == 6 and pat[px & 7] == "#":
                bush_grid[py][px] = 7
    for py in range(16):
        for px in range(8):
            bush_grid[py][15 - px] = bush_grid[py][px]
    q_canopy_bush = grid16_to_quads(bush_grid)
    w_canopy_bush = make_tile16_words(dual3, q_canopy_bush, pal_row=2, walkable=False)
    t_canopy_bush = add_tile("KOROK_CLOVER_CANOPY", w_canopy_bush, "sanctuary_props", "MCGFX/Forest2.png (96,48)", "solid")

    # Verify Slot 3 & Slot 5 preserved chars remained bit-exact (including all 9 Overlay 0x97 mist chars!)
    for loc, orig_px in preserved_s3.items():
        if p3.chars[loc] != orig_px:
            raise RuntimeError(f"Slot 3 preserved local 0x{loc:02X} was altered!")
    for loc, orig_px in preserved_s5.items():
        if p5.chars[loc] != orig_px:
            raise RuntimeError(f"Slot 5 preserved local 0x{loc:02X} was altered!")

    gE8_txt = p5.to_grid_text()
    gE9_txt = p3.to_grid_text()
    gE8_png = p5.to_editable_png(PAL_SHRINE_GOLD_HI)
    gE9_png = p3.to_editable_png(PAL_LOTUS_WATER_HI)

    raw_e8 = sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(gE8_txt))
    raw_e9 = sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(gE9_txt))
    sha_e8 = hashlib.sha256(raw_e8).hexdigest()
    sha_e9 = hashlib.sha256(raw_e9).hexdigest()

    # Build Bank $45 palette catalog (clone Main $00 -> Main $0A w/ warm stone patch; Aux1 $25, Aux2 $26, Anim $10)
    catalog: dict[str, Any] = {
        "schema_version": 1,
        "kit_name": "Korok Cove KC-1 Sunken Canopy & Wind-Seed Spring Sanctuary Kit",
        "donors": [
            "Graphics/MCGFX/Forest1.png",
            "Graphics/MCGFX/Forest2.png",
            "Graphics/MCGFX/Swamp2.png",
            "Graphics/MCGFX/DeepwoodShrine2.png",
            "Graphics/oracle/Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Minish Village.gif",
            "Graphics/oracle/Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Minish Village (Lake).png",
        ],
        "sheets": {
            "0xE8": {
                "slot": 5,
                "worlds": [2],
                "file": "Data/graphics/korok_cove/gE8.txt",
                "editable_png": "Data/graphics/korok_cove/gE8_editable.png",
                "decoded_sha256": sha_e8,
                "walk_used": len(SLOT5_WALK_LOCALS) - len(p5.walk_pool),
                "solid_used": len(SLOT5_SOLID_LOCALS) - len(p5.solid_pool),
            },
            "0xE9": {
                "slot": 3,
                "worlds": [2],
                "file": "Data/graphics/korok_cove/gE9.txt",
                "editable_png": "Data/graphics/korok_cove/gE9_editable.png",
                "decoded_sha256": sha_e9,
                "preserved_slot3_locals": [f"0x{x:02X}" for x in PRESERVED_SLOT3_LOCALS],
                "walk_used": len(SLOT3_WALK_LOCALS) - len(p3.walk_pool),
                "solid_used": len(SLOT3_SOLID_LOCALS) - len(p3.solid_pool),
            },
        },
        "palettes": {
            "main_0A_korok": {
                "pc": "0x22F518",  # Bank $45 Main $0A = 0x22F400 + (0x0A - 0x06) * 70
                "words": 35,
                "clone_from_pc": "0x0DE6C8",  # vanilla LW Main $00
                "patch_words": {str(k): f"0x{v:04X}" for k, v in MAIN_0A_PATCH_WORDS.items()},
            },
            "aux1_25_korok": {
                "pc": "0x22FBCA",  # Bank $45 Aux $25 = 0x22F900 + (0x25 - 0x14) * 42
                "words": 21,
                "values": [f"0x{w:04X}" for w in (PAL_SHRINE_GOLD_HI + PAL_BARK_WOOD_HI + PAL_CANOPY_DOME_HI)],
            },
            "aux2_26_korok": {
                "pc": "0x22FBF4",  # Bank $45 Aux $26 = 0x22F900 + (0x26 - 0x14) * 42
                "words": 21,
                "values": [f"0x{w:04X}" for w in (PAL_LIVE_MIST_R5_HI + PAL_IVY_STONE_HI + PAL_WATER_TIMBER_HI)],
            },
            "anim_10_korok": {
                "pc": "0x22FE5C",  # Bank $45 Anim $10 = 0x22FE40 + (0x10 - 0x0E) * 14
                "words": 7,
                "values": [f"0x{w:04X}" for w in PAL_SPRING_ANIM_LO],
            },
        },
        "palette_sets": {
            "0x18": {
                "aux1": "0x25",
                "aux2": "0x26",
                "anim": "0x10",
                "maps": ["0x81", "0x82", "0x89", "0x8A"],
            },
        },
        "map_bindings": {
            f"0x{m:02X}": {
                "main_palette": "0x0A",
                "palette_set": "0x18",
                "gfx_slots": {"3": "0xE9", "5": "0xE8"},
            }
            for m in (0x81, 0x82, 0x89, 0x8A)
        },
        "tile16_count": len(tiles_out),
        "tiles": tiles_out,
        "footprints": {
            "KOROK_SHRINE_4x4": shrine_grid,
            "KOROK_STUMP_2x2": stump_grid,
            "KOROK_LOG_BRIDGE_ROW": {
                "top": f"0x{t_log_top:03X}",
                "deck": f"0x{t_log_deck:03X}",
                "bot": f"0x{t_log_bot:03X}",
                "arch_l": f"0x{t_log_col_l:03X}",
                "arch_r": f"0x{t_log_col_r:03X}",
            },
            "KOROK_PIER": {
                "deck": f"0x{t_pier_deck:03X}",
                "edge_s": f"0x{t_pier_edge:03X}",
                "post": f"0x{t_pier_post:03X}",
            },
            "KOROK_PROPS": {
                "clover": f"0x{t_clover:03X}",
                "step_stone": f"0x{t_step:03X}",
                "wind_blossom": f"0x{t_blossom:03X}",
                "lily_step": f"0x{t_lily_step:03X}",
                "lotus_bloom": f"0x{t_lotus_bloom:03X}",
                "lotus_pair": f"0x{t_lotus_pair:03X}",
                "carved_lily": f"0x{t_pollen_pad:03X}",
                "ivy_wall": f"0x{t_ivy_block:03X}",
                "ivy_plinth_top": f"0x{t_ivy_plinth_t:03X}",
                "ivy_plinth_bot": f"0x{t_ivy_plinth_b:03X}",
                "mossy_pave": f"0x{t_ivy_pave:03X}",
                "wind_crest": f"0x{t_ivy_crest:03X}",
                "lantern": f"0x{t_lantern:03X}",
                "clover_canopy": f"0x{t_canopy_bush:03X}",
            },
        },
    }
    return gE8_txt, gE9_txt, gE8_png, gE9_png, catalog


def png_to_txt(png_path: Path) -> str:
    im = Image.open(png_path)
    if im.mode != "P" or im.size != (128, 40):
        raise ValueError(f"{png_path}: expected 128x40 indexed PNG (mode P), got {im.size} {im.mode}")
    grid = [[int(im.getpixel((x, y))) & 7 for x in range(128)] for y in range(32)]
    return sheet_codec.grid_to_text(grid)


def write_or_check(base_rom: Path, *, from_png: bool, check_only: bool) -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if from_png:
        e8_txt = png_to_txt(OUT_DIR / "gE8_editable.png")
        e9_txt = png_to_txt(OUT_DIR / "gE9_editable.png")
        if check_only:
            diffs = []
            if (OUT_DIR / "gE8.txt").read_text(encoding="utf-8") != e8_txt:
                diffs.append("gE8.txt != gE8_editable.png")
            if (OUT_DIR / "gE9.txt").read_text(encoding="utf-8") != e9_txt:
                diffs.append("gE9.txt != gE9_editable.png")
            if diffs:
                print("FAIL (--from-png --check):", "; ".join(diffs), file=sys.stderr)
                return 1
            print("PASS (--from-png --check): gE8 & gE9 PNG <-> TXT bit-exact.")
            return 0
        (OUT_DIR / "gE8.txt").write_text(e8_txt, encoding="utf-8")
        (OUT_DIR / "gE9.txt").write_text(e9_txt, encoding="utf-8")
        print("Rebuilt gE8.txt & gE9.txt from editable PNGs.")
        return 0

    gE8_txt, gE9_txt, gE8_png, gE9_png, catalog = build_from_donors(base_rom)
    expected_files: dict[Path, bytes] = {
        OUT_DIR / "gE8.txt": gE8_txt.encode("utf-8"),
        OUT_DIR / "gE9.txt": gE9_txt.encode("utf-8"),
        OUT_DIR / "gE8.pal": make_pal_bytes(PAL_SHRINE_GOLD_HI),
        OUT_DIR / "gE8_bark_wood.pal": make_pal_bytes(PAL_BARK_WOOD_HI),
        OUT_DIR / "gE8_canopy.pal": make_pal_bytes(PAL_CANOPY_DOME_HI),
        OUT_DIR / "gE8_water_timber.pal": make_pal_bytes(PAL_WATER_TIMBER_HI),
        OUT_DIR / "gE9.pal": make_pal_bytes(PAL_LOTUS_WATER_HI),
        OUT_DIR / "gE9_ivy_stone.pal": make_pal_bytes(PAL_IVY_STONE_HI),
        CATALOG_PATH: (json.dumps(catalog, indent=2) + "\n").encode("utf-8"),
    }

    if check_only:
        mismatches = []
        for path, want in expected_files.items():
            if not path.is_file() or path.read_bytes() != want:
                mismatches.append(path.name)
        # Also verify editable PNG pixel grids match gE8.txt / gE9.txt
        for name, txt in (("gE8", gE8_txt), ("gE9", gE9_txt)):
            pp = OUT_DIR / f"{name}_editable.png"
            if not pp.is_file() or png_to_txt(pp) != txt:
                mismatches.append(pp.name)
        if mismatches:
            print("FAIL (--check): drifted files:", ", ".join(mismatches), file=sys.stderr)
            return 1
        print(
            f"PASS (--check): gE8 ({catalog['sheets']['0xE8']['decoded_sha256'][:12]}), "
            f"gE9 ({catalog['sheets']['0xE9']['decoded_sha256'][:12]}), "
            f"{catalog['tile16_count']} Tile16s bit-exact."
        )
        return 0

    for path, data in expected_files.items():
        path.write_bytes(data)
    gE8_png.save(OUT_DIR / "gE8_editable.png")
    gE9_png.save(OUT_DIR / "gE9_editable.png")
    print(
        f"Generated Korok Cove KC-1 kit in {OUT_DIR}:\n"
        f"  gE8 (Slot 5): walk={catalog['sheets']['0xE8']['walk_used']}/{len(SLOT5_WALK_LOCALS)}, "
        f"solid={catalog['sheets']['0xE8']['solid_used']}/{len(SLOT5_SOLID_LOCALS)}, sha={catalog['sheets']['0xE8']['decoded_sha256'][:12]}\n"
        f"  gE9 (Slot 3): walk={catalog['sheets']['0xE9']['walk_used']}/{len(SLOT3_WALK_LOCALS)}, "
        f"solid={catalog['sheets']['0xE9']['solid_used']}/{len(SLOT3_SOLID_LOCALS)}, 6 preserved, sha={catalog['sheets']['0xE9']['decoded_sha256'][:12]}\n"
        f"  Tile16s: {catalog['tile16_count']} conflict-free IDs written to {CATALOG_PATH.name}"
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Build Yaze-editable Korok Cove KC-1 3BPP kit ($E8/$E9).")
    ap.add_argument("--base-rom", type=Path, default=DEFAULT_BASE_ROM)
    ap.add_argument("--from-png", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    return write_or_check(args.base_rom, from_png=args.from_png, check_only=args.check)


if __name__ == "__main__":
    raise SystemExit(main())
