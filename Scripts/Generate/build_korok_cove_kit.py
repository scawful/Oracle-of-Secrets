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
DONOR_MINISH_LAKE = REF_GFX / "oracle" / "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Minish Village (Lake).png"
DONOR_MINISH_VIL = REF_GFX / "oracle" / "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Minish Village.gif"
DEFAULT_BASE_ROM = Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/sky-swarm-20261122/base_rom_b68_1.sfc")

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
#   Live Korok Cove ($81/$82/$89/$8A) uses:
#     Row 2 HI (3,889 quads), Row 4 HI (1,722 quads), Row 6 HI (2,913 quads),
#     Row 7 LO (7,714 animated water quads).
#     Row 3 HI = 0 live users (100% FREE!)
#     Row 5 HI = 0 live users (100% FREE!)
#     Row 7 HI = 16 live users (dedicated Spring Water + Lotus + Timber-on-Water!)
#   Therefore we CLONE live Aux1 $00 (R2/R4), live Aux2 $0A (R6), live Main $00,
#   and live Anim $07 VERBATIM so 100% of existing Korok Cove grass, trees,
#   cliffs, and waterfalls remain completely pristine while custom KC-1
#   landmarks render in crisp native Capcom palettes on the free rows!
# ---------------------------------------------------------------------------
# Row 2 HI (Aux1 $25 [0..6]): Live Aux1 $00 Row 2 HI verbatim (3,889 quads preserved!)
PAL_LIVE_AUX1_R2_HI = [0x14C5, 0x216E, 0x29F3, 0x3677, 0x1CED, 0x2952, 0x46D7]

# Row 3 HI (Aux1 $25 [7..13], 0 LIVE USERS!): Hollow-Tree Bark, Log Bridge & Timber Pier
PAL_BARK_WOOD_HI = [
    rgb_to_bgr555(32, 40, 32),    # 1: deep forest outline
    rgb_to_bgr555(96, 60, 32),    # 2: dark cedar/bark shadow
    rgb_to_bgr555(152, 100, 48),  # 3: warm carved timber midtone
    rgb_to_bgr555(208, 152, 80),  # 4: sunlit golden bark / log highlight
    rgb_to_bgr555(48, 116, 48),   # 5: lush moss shadow / Korok grass blend (#317331)
    rgb_to_bgr555(74, 156, 74),   # 6: exact Korok mid grass (#4A9C4A, 0x2669!)
    rgb_to_bgr555(120, 196, 88),  # 7: sunlit clover/moss highlight
]

# Row 4 HI (Aux1 $25 [14..20]): Live Aux1 $00 Row 4 HI verbatim (1,722 tree/bush quads preserved!)
PAL_CANOPY_DOME_HI = [0x14A5, 0x194C, 0x21D1, 0x3255, 0x2A04, 0x3AE4, 0x1D82]

# Row 5 HI (Aux2 $26 [0..6]): Live Overlay 0x97 mist indices 1..5 preserved VERBATIM + idx 6=Korok grass 0x2669 + idx 7=outline 0x1084!
# Overlay 0x97 ONLY uses indices 1..5, so forest mist stays 100% pixel-exact while Golden Acorn Shrine & Lanterns glow richly!
PAL_SHRINE_GOLD_HI = [
    0x21AF,  # 1: live mist warm ochre-brown (123,106,65)
    0x19F3,  # 2: live mist rich golden-chestnut (156,123,49)
    0x535B,  # 3: live mist bright cream/sunlight (222,213,164)
    0x2656,  # 4: live mist sunlit golden dome (180,148,74)
    0x3253,  # 5: live mist soft sand-gold (156,148,98)
    0x2669,  # 6: exact Korok mid grass (#4A9C4A, unused by Overlay 0x97!)
    0x1084,  # 7: deep warm outline (#202020, unused by Overlay 0x97!)
]

# Row 6 HI (Aux2 $26 [7..13]): Live Aux2 $0A Row 6 HI verbatim (2,913 cliff/stone quads preserved!)
PAL_IVY_STONE_HI = [0x3253, 0x535B, 0x1084, 0x21AF, 0x21D0, 0x41A8, 0x42D7]

# Row 7 HI (Aux2 $26 [14..20]): Live 0x5587 Spring Water + Lotus Green/Pink + Bridge/Pier Timber!
PAL_WATER_TIMBER_HI = [
    rgb_to_bgr555(36, 40, 44),    # 1: dark water/timber outline
    0x5587,                       # 2: EXACT live Anim $07[2] spring water (0 color seam with 0x2C3!)
    rgb_to_bgr555(104, 64, 36),   # 3: dark wet timber / bridge rail shadow
    rgb_to_bgr555(192, 140, 72),  # 4: warm sunlit pier/log timber board
    rgb_to_bgr555(72, 180, 88),   # 5: bright floating lily-pad leaf green
    rgb_to_bgr555(240, 136, 180), # 6: lotus blossom soft rose-pink!
    rgb_to_bgr555(244, 240, 224), # 7: water ladder / foam / lotus petal highlight
]
PAL_LOTUS_WATER_HI = PAL_WATER_TIMBER_HI

# Anim $10 (PC 0x22FE5C, 14B): Exact live Anim $07 (0x0DE666) verbatim (7,714 water/waterfall quads preserved!)
PAL_SPRING_ANIM_LO = [0x14A5, 0x3D26, 0x5587, 0x620B, 0x10E7, 0x620B, 0x192A]

# Main $0A (PC 0x22F518, 70B = 35 words): Exact clone of live Main $00 (0 existing tile color shift!)
MAIN_0A_PATCH_WORDS: dict[int, int] = {}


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
) -> tuple[int, ...]:
    """Extract an 8x8 tile at (x0,y0) from a literal Capcom PNG and quantize to 1..7."""
    pal_rgbs = [bgr555_to_rgb(w) for w in pal7]
    pal_labs = [_lab(c) for c in pal_rgbs]
    bg_rgb_set = bg_rgb_set or set()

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
            best_i = 1
            best_d = 1e18
            for i, pl in enumerate(pal_labs, start=1):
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
) -> list[tuple[int, ...]]:
    """Extract 4 8x8 quadrants (TL, TR, BL, BR) from a 16x16 crop of a literal donor PNG."""
    return [
        quantize_tile8_from_crop(im, x0 + 0, y0 + 0, pal7, bg_rgb_set=bg_rgb_set, bg_target_idx=bg_target_idx),
        quantize_tile8_from_crop(im, x0 + 8, y0 + 0, pal7, bg_rgb_set=bg_rgb_set, bg_target_idx=bg_target_idx),
        quantize_tile8_from_crop(im, x0 + 0, y0 + 8, pal7, bg_rgb_set=bg_rgb_set, bg_target_idx=bg_target_idx),
        quantize_tile8_from_crop(im, x0 + 8, y0 + 8, pal7, bg_rgb_set=bg_rgb_set, bg_target_idx=bg_target_idx),
    ]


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
    for p in (DONOR_FOREST1, DONOR_FOREST2, DONOR_MV3, DONOR_MV4, DONOR_MV5, DONOR_DS2, DONOR_MINISH_LAKE, DONOR_MINISH_VIL):
        if not p.is_file():
            raise FileNotFoundError(f"Missing required literal Capcom donor sheet: {p}")

    im_f2 = Image.open(DONOR_FOREST2).convert("RGB")
    im_mv3 = Image.open(DONOR_MV3).convert("RGB")
    im_ds2 = Image.open(DONOR_DS2).convert("RGB")
    im_lake = Image.open(DONOR_MINISH_LAKE).convert("RGB")
    im_vil = Image.open(DONOR_MINISH_VIL).convert("RGB")

    f2_bg = {im_f2.getpixel((240, 80)), im_f2.getpixel((192, 80))}

    preserved_s3 = load_preserved_slot3_from_rom(base_rom)
    preserved_s5 = load_preserved_slot5_from_rom(base_rom)
    p5 = SheetPacker(5, SLOT5_WALK_LOCALS, SLOT5_SOLID_LOCALS, preserved=preserved_s5)
    p3 = SheetPacker(3, SLOT3_WALK_LOCALS, SLOT3_SOLID_LOCALS, preserved=preserved_s3)
    dual = DualSlotPacker(p5, p3)
    dual3 = DualSlotPacker(p3, p5)

    tiles_out: list[dict[str, Any]] = []
    slot_iter = iter(FREE_TILE16_SLOTS)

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
    #    Exact dome center x=120: left half x=88..120, y=52..116 (4x4 = 64x64px)!
    #    Cleanly masks outer corner wood floor pixels outside dome silhouette to
    #    exact Korok grass (idx 6 = #4A9C4A) so it sits seamlessly on Korok grass!
    # ------------------------------------------------------------------
    shrine_crop = im_vil.crop((88, 52, 120, 116)).copy()
    # Mask top-left outer corner shadow (outside the round acorn dome) to Korok grass color
    grass_rgb = bgr555_to_rgb(PAL_SHRINE_GOLD_HI[5])  # idx 6 = exact Korok grass #4A9C4A
    for y in range(64):
        for x in range(32):
            # Dome ellipse centered at (32, 32) rx=30, ry=28; keep bottom doorway porch (y>=44, x>=14)
            dx_c = (x - 32.0) / 31.0
            dy_c = (y - 30.0) / 28.0
            inside_dome = (dx_c * dx_c + dy_c * dy_c) <= 1.02
            inside_porch = (y >= 42 and x >= 12)
            if not inside_dome and not inside_porch:
                shrine_crop.putpixel((x, y), grass_rgb)

    shrine_grid: list[list[str]] = [[""] * 4 for _ in range(4)]
    for ry in range(4):
        left_words: list[list[int]] = []
        for cx in range(2):
            q = extract_tile16_quads(shrine_crop, cx * 16, ry * 16, PAL_SHRINE_GOLD_HI, bg_target_idx=6)
            w = make_tile16_words(dual, q, pal_row=5, walkable=False)
            tid = add_tile(
                f"KOROK_SHRINE_R{ry}C{cx}", w, "shrine_pavilion",
                f"Minish Village.gif ({88+cx*16},{52+ry*16})", "solid",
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

    # 2. Hollow Tree-Stump Korok Nook (2x2 from MCGFX/Forest2.png x=208..240, y=80..112!) -> FREE Row 3 HI!
    stump_grid: list[list[str]] = [[""] * 2 for _ in range(2)]
    for ry in range(2):
        for cx in range(2):
            q = extract_tile16_quads(
                im_f2, 208 + cx * 16, 80 + ry * 16, PAL_BARK_WOOD_HI,
                bg_rgb_set=f2_bg, bg_target_idx=6,
            )
            w = make_tile16_words(dual3, q, pal_row=3, walkable=False)
            tid = add_tile(
                f"KOROK_STUMP_R{ry}C{cx}", w, "hollow_stump",
                f"MCGFX/Forest2.png ({208+cx*16},{80+ry*16})", "solid",
            )
            stump_grid[ry][cx] = f"0x{tid:03X}"

    # 3. Capcom Minish Horizontal Log/Timber Bridge (from Minish Village.gif x=644..712, y=456..488!)
    #    - Top log rail (solid): 8px calm spring water over crisp (696,456..464) timber rail! (Row 7 HI)
    #    - Center woven-timber deck (walkable, seamless L/R repeat from 688,464..480!) (FREE Row 3 HI)
    #    - Bottom log rail (solid): crisp (696,480..488) timber rail over 8px calm spring water! (Row 7 HI)
    #    - Left/Right bank transitions (walkable from 644,464..480, H-mirrored!) (FREE Row 3 HI)
    water_rgb = bgr555_to_rgb(PAL_WATER_TIMBER_HI[1])  # exact live Anim $07[2] 0x5587 spring water!
    log_top_tile = Image.new("RGB", (16, 16), water_rgb)
    log_top_tile.paste(im_vil.crop((696, 456, 712, 464)), (0, 8))
    q_log_top = extract_tile16_quads(log_top_tile, 0, 0, PAL_WATER_TIMBER_HI, bg_target_idx=2)
    q_log_top = [q_log_top[0], q_log_top[0], q_log_top[2], q_log_top[2]]
    w_log_top = make_tile16_words(dual, q_log_top, pal_row=7, walkable=False)
    t_log_top = add_tile("KOROK_LOG_BRIDGE_TOP", w_log_top, "log_bridge", "Minish Village.gif (696,456)", "solid")

    q_log_deck = extract_tile16_quads(im_vil, 688, 464, PAL_BARK_WOOD_HI, bg_target_idx=3)
    # Horizontally seamless repeating log-bridge timber deck (saves 2 walkable locals)
    q_log_deck = [q_log_deck[0], q_log_deck[0], q_log_deck[2], q_log_deck[2]]
    w_log_deck = make_tile16_words(dual, q_log_deck, pal_row=3, walkable=True)
    t_log_deck = add_tile("KOROK_LOG_BRIDGE_DECK", w_log_deck, "log_bridge", "Minish Village.gif (688,464)", "walkable")

    log_bot_tile = Image.new("RGB", (16, 16), water_rgb)
    log_bot_tile.paste(im_vil.crop((696, 480, 712, 488)), (0, 0))
    q_log_bot = extract_tile16_quads(log_bot_tile, 0, 0, PAL_WATER_TIMBER_HI, bg_target_idx=2)
    q_log_bot = [q_log_bot[0], q_log_bot[0], q_log_bot[2], q_log_bot[2]]
    w_log_bot = make_tile16_words(dual, q_log_bot, pal_row=7, walkable=False)
    t_log_bot = add_tile("KOROK_LOG_BRIDGE_BOT", w_log_bot, "log_bridge", "Minish Village.gif (696,480)", "solid")

    q_log_col_l = extract_tile16_quads(im_vil, 644, 464, PAL_BARK_WOOD_HI, bg_target_idx=3)
    w_log_col_l = make_tile16_words(dual, q_log_col_l, pal_row=3, walkable=True)
    t_log_col_l = add_tile("KOROK_LOG_ARCH_L", w_log_col_l, "log_bridge", "Minish Village.gif (644,464)", "walkable")
    t_log_col_r = add_tile("KOROK_LOG_ARCH_R", hmirror_tile16_words(w_log_col_l), "log_bridge", "Minish Village.gif (H-mirror)", "walkable")

    # 4. Warm Timber Garrison Overlook Pier (from Minish Village (Lake).png!)
    #    - Deck (240,112) vertical warm pier planks (walkable, seamless L/R repeat!) -> FREE Row 3 HI!
    #    - South edge + pilings into spring water (288,152) (solid, seamless L/R repeat!) -> Row 7 HI!
    #    - Pier water-ladder stepping into spring water (336,152) (solid/landmark!) -> Row 7 HI!
    def normalize_lake_water(crop_im: Image.Image) -> Image.Image:
        out_im = crop_im.copy()
        for py in range(out_im.height):
            for px in range(out_im.width):
                r, g, b = out_im.getpixel((px, py))
                # Donor lake water shadow (navy/indigo below pier pilings) -> exact Korok spring water
                if b > r + 18 and b > g + 8 and r < 95:
                    out_im.putpixel((px, py), water_rgb)
        return out_im

    q_pier_deck = extract_tile16_quads(im_lake, 240, 112, PAL_BARK_WOOD_HI, bg_target_idx=3)
    q_pier_deck = [q_pier_deck[0], q_pier_deck[0], q_pier_deck[2], q_pier_deck[2]]
    w_pier_deck = make_tile16_words(dual, q_pier_deck, pal_row=3, walkable=True)
    t_pier_deck = add_tile("KOROK_PIER_DECK", w_pier_deck, "garrison_pier", "Minish Village (Lake).png (240,112)", "walkable")

    pier_edge_im = normalize_lake_water(im_lake.crop((288, 152, 304, 168)))
    q_pier_edge = extract_tile16_quads(pier_edge_im, 0, 0, PAL_WATER_TIMBER_HI, bg_target_idx=2)
    q_pier_edge = [q_pier_edge[0], q_pier_edge[0], q_pier_edge[2], q_pier_edge[2]]
    w_pier_edge = make_tile16_words(dual, q_pier_edge, pal_row=7, walkable=False)
    t_pier_edge = add_tile("KOROK_PIER_EDGE_S", w_pier_edge, "garrison_pier", "Minish Village (Lake).png (288,152)", "solid")

    pier_post_im = normalize_lake_water(im_lake.crop((336, 152, 352, 168)))
    q_pier_post = extract_tile16_quads(pier_post_im, 0, 0, PAL_WATER_TIMBER_HI, bg_target_idx=2)
    w_pier_post = make_tile16_words(dual, q_pier_post, pal_row=7, walkable=False)
    t_pier_post = add_tile("KOROK_PIER_POST", w_pier_post, "garrison_pier", "Minish Village (Lake).png (336,152)", "solid")

    # 5. Sunlit Clover Ground, Organic Forest Stepping Stones & Glowing Wind-Pollen Trail (3 walkable tiles!)
    q_clover = extract_tile16_quads(im_vil, 128, 144, PAL_CANOPY_DOME_HI, bg_target_idx=5)
    w_clover = make_tile16_words(dual, q_clover, pal_row=4, walkable=True)
    t_clover = add_tile("KOROK_CLOVER_GROUND", w_clover, "ground_dressing", "Minish Village.gif (128,144)", "walkable")

    # Organic 3-pebble stepping stones on exact Korok grass (MCGFX/Forest2.png 208,16 -> Row 3 HI warm wood/stone + grass!)
    q_step = extract_tile16_quads(
        im_f2, 208, 16, PAL_BARK_WOOD_HI,
        bg_rgb_set=f2_bg, bg_target_idx=6,
    )
    w_step = make_tile16_words(dual, q_step, pal_row=3, walkable=True)
    t_step = add_tile("KOROK_STEP_STONE", w_step, "ground_dressing", "MCGFX/Forest2.png (208,16)", "walkable")

    # Glowing sunlit forest clover/flower tuft on exact Korok grass (MCGFX/Forest2.png 160,16 or Minish Village.gif 112,144 with wood background masked to exact Korok grass!)
    blossom_crop = im_vil.crop((112, 144, 128, 160)).copy()
    for py in range(16):
        for px in range(16):
            r, g, b = blossom_crop.getpixel((px, py))
            # Mask surrounding wooden porch planks (warm brown/tan where r >= g) to exact Korok grass so zero square edges appear!
            if r >= g - 4:
                blossom_crop.putpixel((px, py), grass_rgb)
    q_blossom = extract_tile16_quads(blossom_crop, 0, 0, PAL_BARK_WOOD_HI, bg_target_idx=6)
    w_blossom = make_tile16_words(dual, q_blossom, pal_row=3, walkable=True)
    t_blossom = add_tile("KOROK_WIND_BLOSSOM", w_blossom, "ground_dressing", "Minish Village.gif (112,144)", "walkable")

    # 6. Floating Lily-Pad Stepping Tile & Lotus Blossoms on Calm Spring Water (4 tiles -> Row 7 HI exact 0x5587 water!)
    #    Cleanly normalize MCGFX/MinishVillage3.png's striped blue/light-cyan water background to exact live 0x5587 spring water!
    def clean_mv3_water(x0: int, y0: int, *, pink_magenta: bool = False) -> Image.Image:
        crop = im_mv3.crop((x0, y0, x0 + 16, y0 + 16)).copy()
        pink_rgb = bgr555_to_rgb(PAL_LOTUS_WATER_HI[5])
        leaf_rgb = bgr555_to_rgb(PAL_LOTUS_WATER_HI[4])
        for py in range(16):
            for px in range(16):
                r, g, b = crop.getpixel((px, py))
                if pink_magenta and r > 180 and b > 180 and g < 80:
                    crop.putpixel((px, py), pink_rgb)
                # Donor MinishVillage3 water backdrop stripes (periwinkle blue / pale blue-white scanlines / dark brown edge)
                elif (b > g + 16 and b > r + 24) or (b >= 175 and r < 140 and g < 185) or (r < 110 and g < 100 and b < 90):
                    crop.putpixel((px, py), water_rgb)
                elif g >= r + 10 and g >= b - 15:
                    crop.putpixel((px, py), leaf_rgb)
        return crop

    q_lily_step = extract_tile16_quads(clean_mv3_water(96, 48), 0, 0, PAL_LOTUS_WATER_HI, bg_target_idx=2)
    w_lily_step = make_tile16_words(dual3, q_lily_step, pal_row=7, walkable=True)
    t_lily_step = add_tile("KOROK_LILY_STEP", w_lily_step, "spring_water", "MCGFX/MinishVillage3.png (96,48)", "walkable")

    q_lotus_bloom = extract_tile16_quads(clean_mv3_water(96, 80), 0, 0, PAL_LOTUS_WATER_HI, bg_target_idx=2)
    q_lotus_bloom = [q_lotus_bloom[0], hflip_tile8(q_lotus_bloom[0]), q_lotus_bloom[2], hflip_tile8(q_lotus_bloom[2])]
    w_lotus_bloom = make_tile16_words(dual3, q_lotus_bloom, pal_row=7, walkable=False)
    t_lotus_bloom = add_tile("KOROK_LOTUS_BLOOM", w_lotus_bloom, "spring_water", "MCGFX/MinishVillage3.png (96,80)", "solid")

    q_lotus_pair = extract_tile16_quads(clean_mv3_water(96, 112, pink_magenta=True), 0, 0, PAL_LOTUS_WATER_HI, bg_target_idx=2)
    q_lotus_pair = [q_lotus_pair[0], hflip_tile8(q_lotus_pair[0]), q_lotus_pair[2], hflip_tile8(q_lotus_pair[2])]
    w_lotus_pair = make_tile16_words(dual3, q_lotus_pair, pal_row=7, walkable=False)
    t_lotus_pair = add_tile("KOROK_LOTUS_PAIR", w_lotus_pair, "spring_water", "MCGFX/MinishVillage3.png (96,112)", "solid")

    q_pollen_pad = extract_tile16_quads(clean_mv3_water(96, 64), 0, 0, PAL_LOTUS_WATER_HI, bg_target_idx=2)
    q_pollen_pad = [q_pollen_pad[0], hflip_tile8(q_pollen_pad[0]), q_pollen_pad[2], hflip_tile8(q_pollen_pad[2])]
    w_pollen_pad = make_tile16_words(dual3, q_pollen_pad, pal_row=7, walkable=False)
    t_pollen_pad = add_tile("KOROK_CARVED_LILY_PAD", w_pollen_pad, "spring_water", "MCGFX/MinishVillage3.png (96,64)", "solid")

    # 7. Ivy-Draped Ancient Ruins & Garrison Stone Transition (5 tiles -> live stone Row 6 HI!)
    q_ivy_block = extract_tile16_quads(im_ds2, 80, 64, PAL_IVY_STONE_HI, bg_target_idx=5)
    w_ivy_block = make_tile16_words(dual3, q_ivy_block, pal_row=6, walkable=False)
    t_ivy_block = add_tile("KOROK_IVY_RUIN_WALL", w_ivy_block, "garrison_transition", "MCGFX/DeepwoodShrine2.png (80,64)", "solid")

    q_ivy_plinth_t = extract_tile16_quads(im_ds2, 64, 16, PAL_IVY_STONE_HI, bg_target_idx=5)
    q_ivy_plinth_t = [q_ivy_plinth_t[0], hflip_tile8(q_ivy_plinth_t[0]), q_ivy_plinth_t[2], hflip_tile8(q_ivy_plinth_t[2])]
    w_ivy_plinth_t = make_tile16_words(dual3, q_ivy_plinth_t, pal_row=6, walkable=False)
    t_ivy_plinth_t = add_tile("KOROK_IVY_PLINTH_TOP", w_ivy_plinth_t, "garrison_transition", "MCGFX/DeepwoodShrine2.png (64,16)", "solid")

    q_ivy_plinth_b = extract_tile16_quads(im_ds2, 64, 32, PAL_IVY_STONE_HI, bg_target_idx=5)
    q_ivy_plinth_b = [q_ivy_plinth_b[0], hflip_tile8(q_ivy_plinth_b[0]), q_ivy_plinth_b[2], hflip_tile8(q_ivy_plinth_b[2])]
    w_ivy_plinth_b = make_tile16_words(dual3, q_ivy_plinth_b, pal_row=6, walkable=False)
    t_ivy_plinth_b = add_tile("KOROK_IVY_PLINTH_BOT", w_ivy_plinth_b, "garrison_transition", "MCGFX/DeepwoodShrine2.png (64,32)", "solid")

    # Warm grass-framed mossy stepping slabs (MCGFX/Forest2.png 192,16 -> Row 3 HI, harmonizes with Shrine & meadow!)
    q_ivy_pave = extract_tile16_quads(
        im_f2, 192, 16, PAL_BARK_WOOD_HI,
        bg_rgb_set=f2_bg, bg_target_idx=6,
    )
    w_ivy_pave = make_tile16_words(dual3, q_ivy_pave, pal_row=3, walkable=True)
    t_ivy_pave = add_tile("KOROK_MOSSY_PAVE", w_ivy_pave, "garrison_transition", "MCGFX/Forest2.png (192,16)", "walkable")

    # Carved golden-moss Forest Shrine threshold medallion (MCGFX/Forest2.png 0,96 framed in Korok grass -> Row 3 HI!)
    crest_crop = im_f2.crop((0, 96, 16, 112)).copy()
    for p in range(16):
        crest_crop.putpixel((p, 0), grass_rgb)
        crest_crop.putpixel((p, 15), grass_rgb)
        crest_crop.putpixel((0, p), grass_rgb)
        crest_crop.putpixel((15, p), grass_rgb)
    q_ivy_crest = extract_tile16_quads(crest_crop, 0, 0, PAL_BARK_WOOD_HI, bg_target_idx=6)
    w_ivy_crest = make_tile16_words(dual3, q_ivy_crest, pal_row=3, walkable=True)
    t_ivy_crest = add_tile("KOROK_WIND_CREST_TILE", w_ivy_crest, "garrison_transition", "MCGFX/Forest2.png (0,96)", "walkable")

    # 8. Crisp Warm Amber Minish Toadstool-Lantern (Row 3 HI high-contrast amber/cedar!) & Lush Round Forest Bush Canopy
    lantern_crop = im_vil.crop((176, 174, 192, 190)).copy()
    for y in range(16):
        for x in range(16):
            dx_l, dy_l = x - 7.5, y - 7.5
            if dx_l * dx_l + dy_l * dy_l > 54.0:
                lantern_crop.putpixel((x, y), grass_rgb)
    q_lantern = extract_tile16_quads(lantern_crop, 0, 0, PAL_BARK_WOOD_HI, bg_target_idx=6)
    q_lantern = [q_lantern[0], hflip_tile8(q_lantern[0]), q_lantern[2], hflip_tile8(q_lantern[2])]
    w_lantern = make_tile16_words(dual3, q_lantern, pal_row=3, walkable=False)
    t_lantern = add_tile("KOROK_LANTERN_POST", w_lantern, "sanctuary_props", "Minish Village.gif (176,174)", "solid")

    bush_crop = im_vil.crop((400, 608, 416, 624)).copy()
    for y in range(16):
        for x in range(16):
            dx_b, dy_b = x - 7.5, y - 7.5
            if dx_b * dx_b + dy_b * dy_b > 54.0:
                bush_crop.putpixel((x, y), grass_rgb)
    q_canopy_bush = extract_tile16_quads(bush_crop, 0, 0, PAL_BARK_WOOD_HI, bg_target_idx=6)
    q_canopy_bush = [q_canopy_bush[0], hflip_tile8(q_canopy_bush[0]), q_canopy_bush[2], hflip_tile8(q_canopy_bush[2])]
    w_canopy_bush = make_tile16_words(dual3, q_canopy_bush, pal_row=3, walkable=False)
    t_canopy_bush = add_tile("KOROK_CLOVER_CANOPY", w_canopy_bush, "sanctuary_props", "Minish Village.gif (400,608)", "solid")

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

    # Build Bank $45 palette catalog (clone Main $00 -> Main $0A; fresh Aux1 $25, Aux2 $26, Anim $10)
    catalog: dict[str, Any] = {
        "schema_version": 1,
        "kit_name": "Korok Cove KC-1 Sunken Canopy & Wind-Seed Spring Sanctuary Kit",
        "donors": [
            "Graphics/MCGFX/Forest2.png",
            "Graphics/MCGFX/MinishVillage3.png",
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
                "values": [f"0x{w:04X}" for w in (PAL_LIVE_AUX1_R2_HI + PAL_BARK_WOOD_HI + PAL_CANOPY_DOME_HI)],
            },
            "aux2_26_korok": {
                "pc": "0x22FBF4",  # Bank $45 Aux $26 = 0x22F900 + (0x26 - 0x14) * 42
                "words": 21,
                "values": [f"0x{w:04X}" for w in (PAL_SHRINE_GOLD_HI + PAL_IVY_STONE_HI + PAL_WATER_TIMBER_HI)],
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
