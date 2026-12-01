#!/usr/bin/env python3
"""Build D8 Twin Cloud Mantas + Minish Cap Gyorg Pair Hybrid 4BPP assets & proof board.

Combines:
  1. OBJ Actors (`128x128` 4BPP = 8,192 B VRAM $5000-$5FFF, preserving 64 16x16 cell budget):
     - Blue Male Gyorg (52x46 front hover, 62x47 spread, 24x45 bank/side, 52x44 underbelly)
       extracted 1:1 from Minish Cap `Gyorg Pair.png`
     - Green Mini Gyorg (20x24 x 3 poses) extracted 1:1 from `Gyorg Pair.png`
     - Preserved & MC-accented Cloud Armor Puffs, Orbs, Wing-Draft Swirl, Sanctuary Cloud,
       Tail Spine, Marble Debris, and Abyss Blast props on SP-3 / SP-6
  2. BG2 Solar Mother (`160x96` mirrored from `80x96` half = 120 Tile8 = 3,840 B, BG2 Pal 5):
     - Restyled from `build_solar_manta_bg2_art.py` using Red Female Gyorg's curled horns,
       crimson wing swirls, dorsal spine ridges, spiked trailing lobes, and fierce armored
       brow eyes, keeping a wide sunlit golden-amber dorsal riding deck for Link.

Usage:
  python3 Scripts/Generate/build_d8_gyorg_manta_hybrid_4bpp.py
  python3 Scripts/Generate/build_d8_gyorg_manta_hybrid_4bpp.py --check
  python3 Scripts/Generate/build_d8_gyorg_manta_hybrid_4bpp.py --preview /path/to/board.png
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path
import sys
from typing import Sequence

from PIL import Image, ImageDraw

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import yaze_4bpp_kit as kit  # noqa: E402

DONOR_GYORG_PNG = Path(
    "/Users/scawful/Zelda/Graphics/Minish/"
    "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Bosses - Gyorg Pair.png"
)
SKY_ARC_WT = Path("/Users/scawful/src/hobby/oracle-of-secrets-worktrees/agy-sky-arc-integrated-20261126")
DEFAULT_PREVIEW = Path(
    "/Users/scawful/.gemini/antigravity/brain/59fa44d7-c7e9-4216-b0c5-9723deaa62f9/media/"
    "d8_gyorg_manta_mc_style_v2_preview.png"
)

EDIT_DIR = ROOT / "Data/graphics/editable/d8_gyorg_manta_hybrid"
OBJ_EDIT_PNG = EDIT_DIR / "d8_gyorg_obj_editable.png"
OBJ_EDIT_BIN = EDIT_DIR / "d8_gyorg_obj_yaze_4bpp.bin"
OBJ_GALE_PAL_EDIT = EDIT_DIR / "d8_gyorg_obj_gale_sp3.pal"
OBJ_SOLAR_PAL_EDIT = EDIT_DIR / "d8_gyorg_obj_solar_sp6.pal"

OBJ_OUT_4BPP = ROOT / "Data/graphics/bosses/d8_gyorg_obj.4bpp"
OBJ_OUT_GALE_PAL = ROOT / "Data/graphics/bosses/d8_gyorg_obj_gale_sp3.pal"
OBJ_OUT_SOLAR_PAL = ROOT / "Data/graphics/bosses/d8_gyorg_obj_solar_sp6.pal"

BG2_EDIT_PNG = EDIT_DIR / "d8_solar_mother_bg2_editable.png"
BG2_EDIT_BIN = EDIT_DIR / "d8_solar_mother_bg2_yaze_4bpp.bin"
BG2_PAL_EDIT = EDIT_DIR / "d8_solar_mother_bg2_pal5.pal"

BG2_OUT_4BPP = ROOT / "Data/graphics/bosses/d8_solar_mother_bg2.4bpp"
BG2_OUT_PAL = ROOT / "Data/graphics/bosses/d8_solar_mother_bg2.pal"

OBJ_SHEET_W = 128
OBJ_SHEET_H = 128
OBJ_BYTES = 8192

BG2_HALF_W = 80
BG2_H = 96
BG2_BYTES = (BG2_HALF_W // 8) * (BG2_H // 8) * 32  # 120 tiles * 32 = 3,840 B

BG2_BLOCK = kit.BlockSpec(
    name="solar_mother_bg2_left_half",
    src_offset=0,
    sheet_x=0,
    sheet_y=0,
    width=BG2_HALF_W,
    height=BG2_H,
    palette="primary",
)


def _w(r: int, g: int, b: int) -> int:
    return kit.rgb_to_bgr555(r, g, b)


# Unified SP-3 15-color CGRAM row:
#   0: transparent
#   1: #FFFFFF specular white / cloud highlight
#   2: #181830 deep navy-ink crisp outline
#   3..7: Blue Male Gyorg exact 5-step azure/cobalt ramp
#   8..10: Shared cool silver/cloud shading (underbelly + cloud puffs in BOTH SP3 & SP6!)
#   11: #D82828 crimson eye / accent
#   12..15: Green Mini Gyorg 4-step emerald/lime ramp
GALE_GYORG_SP3_BGR555: tuple[int, ...] = (
    0x0000,               # 0: transparent
    0x7FFF,               # 1: #FFFFFF white glint / cloud top
    _w(24, 24, 48),       # 2: #181830 deep navy-ink outline
    _w(168, 232, 248),    # 3: #A8E8F8 ice-cyan belly highlight
    _w(88, 216, 248),     # 4: #58D8F8 bright cerulean
    _w(40, 160, 240),     # 5: #28A0F0 vivid sky azure
    _w(24, 112, 216),     # 6: #1870D8 royal cobalt
    _w(16, 64, 152),      # 7: #104098 deep sapphire shadow
    _w(216, 208, 208),    # 8: #D8D0D0 pale silver-bone (underbelly + clouds)
    _w(184, 176, 192),    # 9: #B8B0C0 cool mauve-silver (underbelly mid + clouds)
    _w(128, 112, 136),    # A: #807088 slate shadow (underbelly shadow + clouds)
    _w(216, 40, 40),      # B: #D82828 crimson eye / orb flare
    _w(192, 248, 144),    # C: #C0F890 chartreuse lime highlight (Mini Gyorg)
    _w(72, 232, 32),      # D: #48E820 bright emerald-lime (Mini Gyorg)
    _w(32, 168, 24),      # E: #20A818 mid emerald (Mini Gyorg)
    _w(24, 104, 40),      # F: #186828 deep emerald shadow (Mini Gyorg + Blue spot)
)

# Solar Gold SP-6 for Sanctuary Cloud, Solar Orbs, Cloud Puffs & Debris (zero CGRAM clash)
# Notice slots 8, 9, 10 keep warm sunlit cloud tones aligned cleanly with SP-3 slots 8, 9, 10!
SOLAR_ORB_SP6_BGR555: tuple[int, ...] = (
    0x0000,               # 0: transparent
    0x7FFF,               # 1: #FFFFFF specular white
    _w(34, 22, 42),       # 2: #22162A plum-ink outline
    _w(255, 240, 144),    # 3: #FFF090 sunlit lemon-cream
    _w(248, 200, 48),     # 4: #F8C830 solar gold bright
    _w(224, 136, 24),     # 5: #E08818 rich amber
    _w(160, 72, 16),      # 6: #A04810 burnt bronze
    _w(112, 40, 16),      # 7: #702810 deep umber
    _w(255, 252, 240),    # 8: #FFFCF0 warm sunlit cumulus top
    _w(248, 224, 184),    # 9: #F8E0B8 soft cream cumulus body
    _w(184, 144, 128),    # A: #B89080 warm rose-slate cloud shadow
    _w(248, 64, 96),      # B: #F84060 blazing ruby-crimson orb
    _w(152, 24, 56),      # C: #981838 deep ruby
    _w(64, 248, 200),     # D: #40F8C8 emerald-cyan pulse
    _w(232, 216, 176),    # E: #E8D8B0 ivory marble
    _w(120, 88, 96),      # F: #785860 slate marble shadow
)

# Previous v1 palette kept strictly for side-by-side v1 vs v2 proof-board rendering
BG2_SOLAR_V1_PAL_BGR555: tuple[int, ...] = (
    0x0000,
    _w(36, 16, 14), _w(88, 30, 18), _w(144, 56, 24), _w(194, 108, 36),
    _w(232, 162, 58), _w(248, 208, 108), _w(255, 240, 184), _w(128, 20, 24),
    _w(198, 42, 48), _w(240, 112, 96), _w(52, 232, 188), _w(64, 104, 152),
    _w(138, 190, 236), _w(226, 244, 255), _w(255, 255, 255),
)

# BG2 Pal 5 (v2 True Minish Cap Style):
#   - Selective dark-crimson/maroon outlines (#290808 / #5A1818)
#   - Smooth monotonic Red-Coral -> Peach -> Apricot -> Amber -> Gold -> Cream dorsal ramp (3..B)
#     eliminating abrupt jumps or straight box seams on Solar Mother's back
#   - Gleaming cel-shaded turquoise eye iris (C) + specular white (F)
#   - Puffy MC cumulus cloud ramp (D, E, F)
BG2_SOLAR_FEMALE_PAL_BGR555: tuple[int, ...] = (
    0x0000,               # 0: transparent
    _w(41, 8, 8),         # 1: #290808 deepest dark-maroon selective outline
    _w(90, 24, 24),       # 2: #5A1818 dark-crimson selective outline & swirl shadow
    _w(136, 20, 16),      # 3: #881410 deep MC crimson wing tip & underside shadow
    _w(184, 36, 32),      # 4: #B82420 rich MC Gyorg crimson wing body
    _w(220, 72, 56),      # 5: #DC4838 warm coral-red wing midtone
    _w(240, 120, 96),     # 6: #F07860 bright salmon-coral inner wing & swirl curve
    _w(248, 168, 128),    # 7: #F8A880 soft peach-coral wing-to-carapace transition
    _w(232, 136, 72),     # 8: #E88848 warm apricot-terracotta carapace blend
    _w(240, 176, 80),     # 9: #F0B050 warm solar amber carapace ring
    _w(248, 208, 120),    # A: #F8D078 sunlit soft solar gold dorsal deck
    _w(255, 240, 184),    # B: #FFF0B8 luminous champagne-cream dorsal crown & horn crest
    _w(52, 232, 188),     # C: #34E8BC gleaming cel-shaded turquoise eye iris
    _w(88, 136, 192),     # D: #5888C0 puffy MC cloud slate-blue shadow
    _w(184, 224, 252),    # E: #B8E0FC puffy MC cloud sunlit mist
    _w(255, 255, 255),    # F: #FFFFFF pure white specular glint (eyes, clouds, crests)
)


def _dist2(a: tuple[int, int, int], b: tuple[int, int, int]) -> int:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2


def _nearest_index(
    rgb: tuple[int, int, int],
    pal_rgb: Sequence[tuple[int, int, int]],
    candidates: Sequence[int],
) -> int:
    best_i = candidates[0]
    best_d = 10**12
    for idx in candidates:
        d = _dist2(rgb, pal_rgb[idx])
        if d < best_d:
            best_d = d
            best_i = idx
    return best_i


def _quantize_gyorg_crop(
    crop: Image.Image,
    pal_rgb: Sequence[tuple[int, int, int]],
    mode: str,
) -> kit.Grid:
    """Map literal 1:1 Capcom Gyorg RGBs into exact GALE_GYORG_SP3_BGR555 indices."""
    w, h = crop.size
    px = crop.load()
    grid = kit.new_grid(w, h, 0)

    blue_cands = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 15)
    mini_cands = (1, 2, 12, 13, 14, 15)

    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 128 or (r, g, b) == (255, 255, 255):
                continue
            if mode == "mini":
                # Keep Green Mini Gyorg eyes uniformly bright chartreuse/crimson-pupil across frames
                if r < 40 and g < 40 and b < 40:
                    grid[y][x] = 2
                elif r > 170 and g > 130 and b < 110:
                    # Golden-orange Mini Gyorg eye highlight -> consistent crimson/chartreuse contrast
                    grid[y][x] = 11 if g < 210 else 12
                else:
                    grid[y][x] = _nearest_index((r, g, b), pal_rgb, mini_cands)
            else:
                if r > 170 and g < 80 and b < 80:
                    grid[y][x] = 11
                elif r < 50 and g > 100 and 60 < b < 120:
                    grid[y][x] = 15
                elif r < 60 and g < 60 and b < 100:
                    grid[y][x] = 2
                elif r >= 195 and g >= 175 and b >= 175:
                    grid[y][x] = 8 if abs(r - b) < 20 else 9
                elif abs(r - b) < 35 and r > 80:
                    grid[y][x] = _nearest_index((r, g, b), pal_rgb, (2, 8, 9, 10))
                else:
                    grid[y][x] = _nearest_index((r, g, b), pal_rgb, blue_cands)
    return grid


def _load_donor_rgba() -> Image.Image:
    im = Image.open(DONOR_GYORG_PNG).convert("RGBA")
    px = im.load()
    for y in range(im.height):
        for x in range(im.width):
            if px[x, y][:3] == (255, 255, 255):
                px[x, y] = (0, 0, 0, 0)
    return im


def _tight_crop(im: Image.Image, box: tuple[int, int, int, int]) -> Image.Image:
    sub = im.crop(box)
    bb = sub.getbbox()
    return sub.crop(bb) if bb else sub


# Shared props mapped onto indices 0..15 cleanly (clouds use 1,8,9,10 so zero SP3 green tint!)
LEGACY_PROP_REMAP = {
    ".": 0,
    "1": 1,   # pure white highlight
    "2": 2,   # outline
    "3": 4,   # solar gold
    "4": 5,   # amber
    "5": 6,   # bronze
    "6": 3,   # cream-lemon glow
    "7": 7,   # deep umber
    "8": 11,  # blazing ruby orb
    "9": 12,  # deep ruby (SP6)
    "A": 14,  # ivory bone (SP6)
    "B": 10,  # shared cloud/armor mid-dark slate
    "C": 8,   # sunlit cumulus top
    "D": 9,   # cream cumulus body
    "E": 10,  # cumulus underside
    "F": 10,  # cumulus deep edge
}

PUFF_A_16 = (
    ".....222222.....",
    "...22CC11CC22...",
    "..2CC111111CC2..",
    ".2CC111111CCCD2.",
    ".2C111CC11CCDD2.",
    "22CC1CCCCCCCDBD2",
    "2CC11CCCDDCCDDD2",
    "2CCCCCCDDDDDDDE2",
    "2CCDDCDDDDDDDDE2",
    "2CDDDDDEEDDDDEE2",
    "2EDDDDDDDEEEEEF2",
    ".2EEDDDDEEEEEF2.",
    ".22EEEFFFFFF22..",
    "...222222222....",
    "................",
    "................",
)
PUFF_B_16 = (
    "....22222222....",
    "..22CC11111C22..",
    ".2CC1111CC111C2.",
    ".2C1111CCCC11CD2",
    "2CC111CCCCCCCBD2",
    "2CCCCCC11CCCDDD2",
    "2CCDDCCCCCCDDDD2",
    "2CDDDDCCCCDDDDE2",
    "2CDDDDDDDDDDEEE2",
    "2EEDDDDDDDEEEEE2",
    ".2EEEDDDDEEEEE2.",
    "..22EEEFFFFFF22.",
    "....222222222...",
    "................",
    "................",
    "................",
)
PUFF_PULLED_16 = (
    "......222222....",
    "....22CC11CC22..",
    "..22CC11111CCC2.",
    ".2CC11111CCCDD2.",
    "2CC11CC1CCDDDD2.",
    "2CCCCCCCDDDDDE2.",
    "2CCDDDDDDDDEEE2.",
    ".22EDDDDDDEEF2..",
    "..22EEDDDDEEF2..",
    "....22EEDEEF2...",
    ".....22EEEF22...",
    ".......2222.....",
    "....222.........",
    "..2CC1C2........",
    "..2DDD2.........",
    "...222..........",
)
ORB_A_16 = (
    "....6......6....",
    "...68.2222.86...",
    "....22866822....",
    "...2861111682...",
    "..286111111682..",
    ".28611111111682.",
    ".28611111111682.",
    "6288611111168826",
    ".29886111168892.",
    ".29988866888992.",
    "..299888888992..",
    "...2999889992...",
    "....22999922....",
    "...68......86...",
    "....6......6....",
    "................",
)
ORB_REFLECTED_16 = (
    ".......11.......",
    ".......88.......",
    "...6..8118..6...",
    "..68.281182.86..",
    "...2281111822...",
    "..288111111882..",
    "1181111111111811",
    "1181111111111811",
    "..288111111882..",
    "...2289119822...",
    "..68.298892.86..",
    "...6..9889..6...",
    ".......88.......",
    ".......11.......",
    "................",
    "................",
)
WING_DRAFT_16 = (
    ".....222222.....",
    "...22CC11CC22...",
    "..2C11166111C2..",
    ".2C1662222661C2.",
    "2C1622....2261C2",
    "2C162..11..261C2",
    "2D62..1661..26D2",
    "2D62..6116..26D2",
    ".2E62..22..26E2.",
    "..2E622..226E2..",
    "...22E6666E22...",
    ".....222222.....",
    "................",
    "................",
    "................",
    "................",
)
# Cloud pad / Sanctuary Cloud rev 3 (2026-11-30): real MC art cut 1:1 from the Cloud Tops
# block (scalloped white top) and the Home of the Wind Tribe map (side rim, bottom puff cliff),
# remapped by brightness straight to SP-3 indices (hex digits = palette index, "." = 0).
# Pad = TL/TC over BL/BC (48x32, left column H-mirrored). Sanctuary = TL/TC, SL/SC, BL/BC (64x48).
# Builder + donor rects: oracle-of-secrets-scratch/d8-intro-20261130/padart/ (build_padart3.py).
CLOUD_PAD_HEX_REMAP = {".": 0, **{format(i, "X"): i for i in range(1, 16)}}
SANCTUARY_TL = (
    "....55555....555",
    "..551111155.5111",
    ".531111111151111",
    ".511111111141111",
    "5311111111111111",
    "5111111111111111",
    "5543343311111111",
    "5543333111111111",
    "5543331111111111",
    ".553311111111111",
    ".553311111111111",
    "..53311111111111",
    "..53311111111111",
    ".554111111111111",
    ".554111111111111",
    ".554111111111111",
)
SANCTUARY_TC = (
    "5....555555....5",
    "15..53111135..51",
    "1155111111115511",
    "1141111111111411",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
)
SANCTUARY_BL = (
    ".554111111111111",
    "..54111111111111",
    "...4311111111111",
    "...4311111111111",
    "...4431111133111",
    "..54433111333333",
    ".555544444411333",
    ".555443111331113",
    "..55431111133111",
    "..55311111113444",
    ".533354433344444",
    "5533354333334455",
    "5455554433334555",
    "6346665444445666",
    ".66..66665556666",
    ".......666666...",
)
SANCTUARY_BC = (
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1331111111111331",
    "3333311111133333",
    "3333333333333333",
    "3333333113333333",
    "3333331111333333",
    "1333111441113331",
    "4111144444411114",
    "5554444444444555",
    "5444444444444445",
    "5544444444444455",
    "6655444444445566",
    ".66665555556666.",
    "....66666666....",
)
SANCTUARY_SL = (
    ".554111111111111",
    ".554111111111111",
    ".554111111111111",
    ".554111111111111",
    "..54111111111111",
    "...4311111111111",
    "...4311111111111",
    "...4431111111111",
    "..54433111111111",
    ".554443311111111",
    ".554444311111111",
    ".554444311111111",
    ".554443311111111",
    ".554433111111111",
    "..54431111111111",
    "..54311111111111",
)
SANCTUARY_SC = (
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
)
TAIL_SPINE_16 = (
    "......2222......",
    ".....2A33A2.....",
    ".....2A44A2.....",
    "......2552......",
    "......2442......",
    "......2552......",
    ".......252......",
    ".......242......",
    "......2552......",
    ".....253352.....",
    "....253..352....",
    "...256....652...",
    "..252......252..",
    "..22........22..",
    "................",
    "................",
)
MARBLE_DEBRIS_16 = (
    "....222222......",
    "..22CC11CC22....",
    ".2CC11AA11CD2...",
    "2CC1AAAAAAADD2..",
    "2CCAAAAABBBDD2..",
    "2CDAAABBBBBDE2..",
    "2CDDDDBBBBBEE2..",
    ".2CDDDDDDEEEE2..",
    ".2EDDDDDEEEEF2..",
    "..2EEEDEEEFF2...",
    "...22FFFFF22....",
    ".....22222......",
    "................",
    "................",
    "................",
    "................",
)
ABYSS_BLAST_16 = (
    ".......1........",
    "...8...1...8....",
    "....8..8..8.....",
    ".8...81118...8..",
    "..8..11111..8...",
    "...811111118....",
    "....1111111.....",
    "118111111111811.",
    "....1111111.....",
    "...811111118....",
    "..8..11111..8...",
    ".8...91119...8..",
    "....9..8..9.....",
    "...9...1...9....",
    ".......1........",
    "................",
)


# Storm strike + Mirror Shield cue art (SP-3 indices: 1 white, 3 ice cyan,
# 4 cerulean, 5 azure). Row 8 cells $89/$8B/$8D (16x16) and $8F/$9F (8x8);
# $87/$88 stay blank (the bottom of mini_c's 16x16 at $77).
STRIKE_BOLT_16 = (
    "....4331134.....",
    "....4311334.....",
    "...4331134......",
    "...4311334......",
    "..4331134444....",
    "..43113333334...",
    "..433111111334..",
    "...43333331134..",
    "....4444331134..",
    ".......4311334..",
    "......4331134...",
    "......4311334...",
    "......431134....",
    ".....4331134....",
    ".....4311334....",
    ".....431134.....",
)
STRIKE_FLASH_16 = (
    ".......4........",
    ".......4........",
    ".......4........",
    ".......1........",
    "....1.3333.1....",
    ".....331133.....",
    "....33111133....",
    "....31111113....",
    "4441311111131444",
    "....33111133....",
    ".....331133.....",
    "....1.3333.1....",
    "........1.......",
    "........4.......",
    "........4.......",
    "........4.......",
)
STRIKE_RING_16 = (
    "................",
    "....55533555....",
    "...5333113335...",
    "..533441144335..",
    ".5334......4335.",
    ".534........435.",
    ".534........435.",
    ".311........113.",
    ".311........113.",
    ".534........435.",
    ".534........435.",
    ".5334......4335.",
    "..533441144335..",
    "...5333113335...",
    "....55533555....",
    "................",
)
STRIKE_BRACKET_8 = (
    "1111114.",
    "133333..",
    "13......",
    "13......",
    "13......",
    "13......",
    "4.......",
    "........",
)
SHIELD_SPARK_8 = (
    "........",
    "...3....",
    "..414...",
    ".311133.",
    "..414...",
    "...3....",
    "...3....",
    "........",
)


def _parse_prop_16(rows: Sequence[str], remap: dict[str, int]) -> kit.Grid:
    return [[remap[ch] for ch in r] for r in rows]


def _blit(dst: kit.Grid, src: kit.Grid, dx: int, dy: int) -> None:
    for y, row in enumerate(src):
        dst[dy + y][dx : dx + len(row)] = row


def _quantize_mc_orb_16(donor: Image.Image, box: tuple[int, int, int, int], pal_rgb: Sequence[tuple[int, int, int]]) -> kit.Grid:
    crop = donor.crop(box)
    px = crop.load()
    grid = kit.new_grid(16, 16, 0)
    bg = px[0, 0][:3]
    for y in range(16):
        for x in range(16):
            r, g, b, a = px[x, y]
            if a < 128 or _dist2((r, g, b), bg) < 600:
                continue
            grid[y][x] = _nearest_index((r, g, b), pal_rgb, range(1, 16))
    return grid


def _widen_under_half(grid: kit.Grid, last_row: int = 35, max_scale: float = 1.5) -> None:
    """Belly-up half (x 96..127, centre line at x 128; drawn V-flipped): the MC
    underbelly tapers to a narrow V and read thinner than her upright body
    (scawful 2026-12-01: "the old belly up had the right vision just wasnt wide
    enough"). Each row is resampled outward from the centre line toward the hover
    half's width on that row (x 0..31), at most 1.5x so the tail keeps its taper;
    the wing curls (rows 36+) already match the upright width and stay as drawn."""
    for y in range(last_row + 1):
        wu = 32 - next((x for x in range(32) if grid[y][96 + x]), 32)
        wh = 32 - next((x for x in range(32) if grid[y][x]), 32)
        wt = min(wh, round(wu * max_scale))
        if wu == 0 or wt <= wu:
            continue
        src = grid[y][96:128]
        row = [0] * 32
        for d in range(1, wt + 1):  # d = px from the centre line
            s = max(1, min(wu, round(d * wu / wt)))
            row[32 - d] = src[32 - s]
        grid[y][96:128] = row


def build_obj_sheet_grid() -> kit.Grid:
    donor = _load_donor_rgba()
    sp3_rgb = kit.palette_words_to_rgb(GALE_GYORG_SP3_BGR555)
    sp6_rgb = kit.palette_words_to_rgb(SOLAR_ORB_SP6_BGR555)
    grid = kit.new_grid(OBJ_SHEET_W, OBJ_SHEET_H, 0)

    hover_full = _tight_crop(donor, (6, 182, 62, 230))
    hover_q = _quantize_gyorg_crop(hover_full, sp3_rgb, "blue")
    hw = hover_full.width // 2
    for y in range(hover_full.height):
        for x in range(hw):
            grid[1 + y][32 - hw + x] = hover_q[y][x]

    spread_full = _tight_crop(donor, (131, 181, 195, 230))
    spread_q = _quantize_gyorg_crop(spread_full, sp3_rgb, "blue")
    sw = spread_full.width // 2
    for y in range(spread_full.height):
        for x in range(sw):
            grid[y][64 - sw + x] = spread_q[y][x]

    bank_full = _tight_crop(donor, (152, 237, 179, 285))
    bank_q = _quantize_gyorg_crop(bank_full, sp3_rgb, "blue")
    _blit(grid, bank_q, 64, 1)

    under_full = _tight_crop(donor, (262, 238, 316, 284))
    under_q = _quantize_gyorg_crop(under_full, sp3_rgb, "blue")
    uw = under_full.width // 2
    for y in range(under_full.height):
        for x in range(uw):
            grid[2 + y][128 - uw + x] = under_q[y][x]
    _widen_under_half(grid)

    mini_a = _tight_crop(donor, (652, 186, 675, 212))  # 20x24
    mini_b = _tight_crop(donor, (652, 212, 675, 238))  # 20x24
    mini_c = _tight_crop(donor, (618, 187, 642, 212))  # 22x23
    _blit(grid, _quantize_gyorg_crop(mini_a, sp3_rgb, "mini"), 2, 48)
    _blit(grid, _quantize_gyorg_crop(mini_b, sp3_rgb, "mini"), 26, 48)
    _blit(grid, _quantize_gyorg_crop(mini_c, sp3_rgb, "mini"), 49, 48)

    _blit(grid, _quantize_mc_orb_16(donor, (600, 181, 616, 197), sp3_rgb), 72, 48)
    _blit(grid, _quantize_mc_orb_16(donor, (600, 198, 616, 214), sp6_rgb), 88, 48)
    _blit(grid, _quantize_mc_orb_16(donor, (583, 181, 599, 197), sp3_rgb), 104, 48)

    props = [
        (0, 80, PUFF_A_16),
        (16, 80, PUFF_B_16),
        (32, 80, PUFF_PULLED_16),
        (48, 80, ORB_A_16),
        (64, 80, ORB_REFLECTED_16),
        (80, 80, WING_DRAFT_16),
        (96, 80, TAIL_SPINE_16),
        (112, 80, MARBLE_DEBRIS_16),
        (64, 96, ABYSS_BLAST_16),
    ]
    for px0, py0, rows in props:
        _blit(grid, _parse_prop_16(rows, LEGACY_PROP_REMAP), px0, py0)

    cloud_pad = [
        (0, 96, SANCTUARY_TL),   # chr $C0
        (16, 96, SANCTUARY_TC),  # chr $C2
        (32, 96, SANCTUARY_BL),  # chr $C4
        (48, 96, SANCTUARY_BC),  # chr $C6
        (80, 96, SANCTUARY_SL),  # chr $CA (Sanctuary middle row)
        (96, 96, SANCTUARY_SC),  # chr $CC
    ]
    for px0, py0, rows in cloud_pad:
        _blit(grid, _parse_prop_16(rows, CLOUD_PAD_HEX_REMAP), px0, py0)

    strike = [
        (72, 64, STRIKE_BOLT_16),     # chr $89 bolt segment (stacks every 16 px)
        (88, 64, STRIKE_FLASH_16),    # chr $8B ground flash
        (104, 64, STRIKE_RING_16),    # chr $8D tell ring
        (120, 64, STRIKE_BRACKET_8),  # chr $8F tell corner (8x8, flipped per corner)
        (120, 72, SHIELD_SPARK_8),    # chr $9F shield glint (8x8)
    ]
    for px0, py0, rows in strike:
        _blit(grid, _parse_prop_16(rows, CLOUD_PAD_HEX_REMAP), px0, py0)

    return grid


# ---------------------------------------------------------------------------
# BG2 Solar Mother Manta (80x96 mirrored -> 160x96 px, True Minish Cap Style)
# ---------------------------------------------------------------------------
def build_bg2_solar_half_v1() -> kit.Grid:
    """Previous v1 hybrid Solar Mother (kept for Before vs v1 vs v2 proof comparison)."""
    donor = _load_donor_rgba()
    red_full = _tight_crop(donor, (8, 10, 244, 177))  # 236x167
    left_src = red_full.crop((0, 0, red_full.width // 2, red_full.height))
    scaled = left_src.resize((76, 88), Image.Resampling.NEAREST)
    spx = scaled.load()

    W, H = BG2_HALF_W, BG2_H
    body = [[0] * W for _ in range(H)]
    half = [[0] * W for _ in range(H)]

    for sy in range(scaled.height):
        for sx in range(scaled.width):
            r, g, b, a = spx[sx, sy]
            if a >= 128:
                body[4 + sy][4 + sx] = 1

    wisps = [
        (22, 68, 7.5, 4.2),
        (30, 71, 6.0, 3.8),
        (14, 69, 4.8, 3.4),
        (48, 79, 6.2, 3.6),
        (40, 81, 4.8, 3.0),
    ]
    for y in range(H):
        for x in range(W):
            if body[y][x] != 0:
                continue
            for cx, cy, rx, ry in wisps:
                if ((x + 0.5 - cx) / rx) ** 2 + ((y + 0.5 - cy) / ry) ** 2 <= 1.0:
                    body[y][x] = 2
                    break

    def nb(nx: int, ny: int) -> int:
        if nx < 0 or ny < 0 or ny >= H:
            return 0
        if nx >= W:
            return body[ny][W - 1]
        return body[ny][nx]

    for y in range(H):
        for x in range(W):
            b = body[y][x]
            if b == 0:
                continue
            if b == 2:
                if nb(x - 1, y) == 0 or nb(x + 1, y) == 0 or nb(x, y - 1) == 0 or nb(x, y + 1) == 0:
                    half[y][x] = 1 if nb(x, y + 1) == 0 else 12
                elif nb(x, y - 1) != 2:
                    half[y][x] = 15
                elif y >= 71 and nb(x, y + 2) != 2:
                    half[y][x] = 12
                elif y >= 68 and nb(x, y + 3) != 2:
                    half[y][x] = 13
                else:
                    half[y][x] = 14
                continue

            u = (W - 0.5) - x
            if nb(x - 1, y) == 0 or nb(x + 1, y) == 0 or nb(x, y - 1) == 0 or nb(x, y + 1) == 0:
                half[y][x] = 1
                continue

            sx, sy = x - 4, y - 4
            r, g, bl, _ = spx[sx, sy] if 0 <= sx < 76 and 0 <= sy < 88 else (194, 108, 36, 255)

            if nb(x, y + 1) != 1 or nb(x, y + 2) != 1:
                half[y][x] = 2
            elif nb(x, y - 1) != 1:
                half[y][x] = 10 if u > 24 and y < 22 else 7
            elif y < 20 and u >= 12:
                half[y][x] = 9 if r > 150 else (8 if r > 100 else 2)
            elif u <= 24.0 and 26 <= y <= 70:
                d_core = (u / 21.0) ** 2 + ((y - 48.0) / 18.0) ** 2
                if d_core <= 0.45:
                    half[y][x] = 6 if y < 50 else 5
                elif d_core <= 0.85:
                    half[y][x] = 5 if y < 58 else 4
                else:
                    half[y][x] = 4 if y < 65 else 3
                if u <= 3.5 and (y % 6) in (1, 2):
                    half[y][x] = 7 if (y % 6) == 1 else 2
            else:
                is_swirl_core = (r > 190 and g > 75)
                if is_swirl_core:
                    half[y][x] = 10 if (r > 220 and g > 120) else 9
                elif r > 150 and g < 65:
                    half[y][x] = 4 if y < 52 else 3
                elif r <= 145:
                    half[y][x] = 8 if y > 55 else 3
                else:
                    half[y][x] = 5 if y < 48 else 4

            sw_dx = u - 43.0
            sw_dy = y - 47.0
            rad = math.hypot(sw_dx, sw_dy)
            if 1.8 <= rad <= 10.8 and body[y][x] == 1 and u >= 28.0:
                ang = math.atan2(sw_dy, sw_dx)
                spv = (rad - 1.55 * (ang + math.pi) / math.pi) % 4.2
                if spv < 1.35:
                    half[y][x] = 9
                elif spv < 2.1:
                    half[y][x] = 8

    for y in range(43, 61):
        for x in range(W - 12, W):
            u = (W - 0.5) - x
            d_oct = max(abs(u) / 9.2, abs(y - 52.0) / 7.0, (abs(u) / 11.0 + abs(y - 52.0) / 8.5) * 0.78)
            if d_oct <= 1.0 and body[y][x] == 1:
                if d_oct >= 0.85:
                    half[y][x] = 1
                elif d_oct >= 0.68:
                    half[y][x] = 7 if y <= 51 else 2
                else:
                    inner = (u / 6.2) ** 2 + ((y - 52.0) / 4.6) ** 2
                    half[y][x] = 8 if inner >= 0.72 else (9 if inner >= 0.25 else 10)
                    if 49 <= y <= 50 and u <= 2.4:
                        half[y][x] = 15

    for y in range(14, 28):
        for x in range(W - 28, W - 8):
            if not (0 <= x < W and body[y][x] == 1):
                continue
            u = (W - 0.5) - x
            ey1 = y - (18.5 + 0.30 * (u - 16.0))
            if 10.5 <= u <= 20.5 and abs(ey1) <= 2.3:
                if abs(ey1) >= 1.55 or u < 11.4 or u > 19.6:
                    half[y][x] = 1
                elif abs(ey1) >= 1.1:
                    half[y][x] = 8
                elif ey1 <= -0.1 and 13.0 <= u <= 15.2:
                    half[y][x] = 15
                else:
                    half[y][x] = 11
            d2 = ((u - 22.8) / 2.6) ** 2 + ((y - 23.0) / 2.1) ** 2
            if d2 <= 1.0:
                if d2 >= 0.65:
                    half[y][x] = 1
                elif (u - 22.8) <= 0.3 and (y - 23.0) <= -0.2:
                    half[y][x] = 15
                else:
                    half[y][x] = 9 if d2 >= 0.35 else 11

    for y in range(H):
        for x in range(W):
            if half[y][x] != 0 and body[y][x] == 1:
                if any(
                    0 <= nx < W and (ny < 0 or ny >= H or body[ny][nx] == 0)
                    for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
                ):
                    half[y][x] = 1

    return half


def build_solar_manta_mc_style() -> kit.Grid:
    """True GBA Minish Cap pixel-art BG2 Solar Mother (80x96 half -> 160x96 full).

    Grounded directly in Capcom's Red Female Gyorg (`Gyorg Pair.png`) proportions
    with crisp selective dark-crimson/maroon outlines (#290808 / #5A1818), soft
    radial coral-red wing shading, hand-crafted spiral wing swirls, an organically
    integrated warm ochre-amber carapace deck for Link (zero boxy rectangle!),
    shaded dorsal horns/spines, gleaming cel-shaded turquoise/amber eyes, and
    puffy MC cumulus cloud rims underneath.
    """
    donor = _load_donor_rgba()
    red_full = _tight_crop(donor, (8, 10, 244, 177))  # 236x167
    left_src = red_full.crop((0, 0, red_full.width // 2, red_full.height))
    # Smooth Lanczos downsample preserves curved horns, scalloped wing spikes, and spiral proportions
    smooth = left_src.resize((76, 88), Image.Resampling.LANCZOS)
    spx = smooth.load()

    W, H = BG2_HALF_W, BG2_H
    body = [[0] * W for _ in range(H)]
    half = [[0] * W for _ in range(H)]

    # 1. Clean organic manta silhouette (1 = manta body, 2 = puffy MC cloud wisps underneath)
    for sy in range(smooth.height):
        for sx in range(smooth.width):
            if spx[sx, sy][3] >= 120:
                body[4 + sy][4 + sx] = 1

    # Prune stray 1px isolated tips on outer wing corners while keeping scalloped trailing spikes
    for y in range(1, H - 1):
        for x in range(1, W - 1):
            if body[y][x] == 1:
                n4 = (body[y - 1][x] == 1) + (body[y + 1][x] == 1) + (body[y][x - 1] == 1) + (body[y][x + 1] == 1)
                if n4 <= 1 and y < 78:
                    body[y][x] = 0

    # Multi-lobed puffy MC cloud rims tucked beneath the trailing wing scallops & tail
    cloud_lobes = [
        (16, 68, 5.2, 3.6),
        (23, 66, 6.4, 4.4),
        (31, 69, 6.2, 4.0),
        (38, 72, 5.0, 3.5),
        (45, 79, 5.8, 3.4),
        (52, 81, 4.8, 3.0),
    ]
    for y in range(H):
        for x in range(W):
            if body[y][x] != 0:
                continue
            for cx, cy, rx, ry in cloud_lobes:
                if ((x + 0.5 - cx) / rx) ** 2 + ((y + 0.5 - cy) / ry) ** 2 <= 1.0:
                    body[y][x] = 2
                    break

    def nb(nx: int, ny: int) -> int:
        if nx < 0 or ny < 0 or ny >= H:
            return 0
        if nx >= W:
            return body[ny][W - 1]
        return body[ny][nx]

    # Compute distance-to-silhouette-edge inside manta body for lush radial wing shading
    dist_edge = [[0] * W for _ in range(H)]
    for y in range(H):
        for x in range(W):
            if body[y][x] == 1:
                dist_edge[y][x] = 99
    for _ in range(12):
        for y in range(H):
            for x in range(W):
                if body[y][x] != 1:
                    continue
                if any(nb(x + dx, y + dy) != 1 for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))):
                    dist_edge[y][x] = 1
                else:
                    m = min(
                        dist_edge[y + dy][min(W - 1, max(0, x + dx))]
                        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))
                        if 0 <= y + dy < H
                    )
                    dist_edge[y][x] = min(dist_edge[y][x], m + 1)

    # 2. Shade manta body + puffy MC clouds using continuous organic contour & elliptical fields
    #    (zero straight horizontal/vertical cutoffs or sudden tonal jumps!)
    for y in range(H):
        for x in range(W):
            b = body[y][x]
            if b == 0:
                continue

            if b == 2:
                # Puffy MC cloud lobes: soft slate-blue rim (#5888C0), mist body (#B8E0FC), white sunlit crown (#FFFFFF)
                is_edge = (nb(x - 1, y) == 0 or nb(x + 1, y) == 0 or nb(x, y - 1) == 0 or nb(x, y + 1) == 0)
                if is_edge:
                    half[y][x] = 13 if nb(x, y + 1) == 0 else 14
                elif nb(x, y - 1) != 2 or nb(x, y - 2) != 2:
                    half[y][x] = 15
                elif nb(x, y + 2) != 2:
                    half[y][x] = 13
                else:
                    half[y][x] = 14
                continue

            u = (W - 0.5) - x  # horizontal distance from mirror centerline (0.5..79.5)
            de = dist_edge[y][x]

            # Selective outlines: #290808 (1) on shadowed undersides/spikes, #5A1818 (2) on sunlit upper curves
            if de == 1:
                is_bottom_or_outer = (nb(x, y + 1) != 1 or nb(x - 1, y) != 1)
                half[y][x] = 1 if (is_bottom_or_outer or y > 54) else 2
                continue

            # Continuous elliptical dorsal dome centered at (u=0, y=43) matching Blue Male Gyorg's smooth curvature
            rx_y = max(8.0, 24.0 - 0.16 * (y - 43.0) - 0.005 * ((y - 43.0) ** 2))
            d_dome = math.hypot(u / rx_y, (y - 43.0) / 27.5)
            dome = max(0.0, 1.0 - d_dome)

            # Smooth contour-following top highlight & underside shadow (follows silhouette curve, no flat y-lines)
            top_dist = 0 if nb(x, y - 1) != 1 else (1 if nb(x, y - 2) != 1 else 2)
            bot_dist = 0 if nb(x, y + 1) != 1 else (1 if nb(x, y + 2) != 1 else 2)

            # Base radial wing tone (3 -> 4 -> 5 -> 6 -> 7)
            wing_score = (de - 1.0) / 8.5 - 0.14 * ((y - 44.0) / 36.0)
            if bot_dist <= 1:
                wing_col = 3
            elif top_dist == 0 and y < 56:
                wing_col = 7 if u < 26 else 6
            elif wing_score >= 0.78:
                wing_col = 7
            elif wing_score >= 0.54:
                wing_col = 6
            elif wing_score >= 0.30:
                wing_col = 5
            elif wing_score >= 0.14:
                wing_col = 4
            else:
                wing_col = 3

            # Smooth frontal brow crest between horns (follows upper contour smoothly)
            if y < 18 and u < 13.5 and de >= 2:
                brow_t = max(0.0, 1.0 - math.hypot(u / 13.0, (y - 10.5) / 6.5))
                if brow_t > 0.55 or top_dist == 0:
                    wing_col = max(wing_col, 11 if top_dist == 0 else 7)
                elif brow_t > 0.25:
                    wing_col = max(wing_col, 6)

            # Smooth curved horn highlights (follows horn arc smoothly)
            if y < 23 and u >= 11.0:
                if top_dist == 0:
                    wing_col = 6
                elif bot_dist == 0:
                    wing_col = 2
                elif de <= 2:
                    wing_col = 3
                else:
                    wing_col = 5 if y < 15 else 4

            # Smooth elliptical dorsal carapace steps (7 -> 8 -> 9 -> A -> B) blending organically out of wing_col!
            if dome > 0.78:
                dorsal_col = 11
            elif dome > 0.55:
                dorsal_col = 10
            elif dome > 0.36:
                dorsal_col = 9
            elif dome > 0.20:
                dorsal_col = 8
            elif dome > 0.08:
                dorsal_col = 7
            else:
                dorsal_col = 0

            half[y][x] = max(wing_col, dorsal_col)

    # 3. Clean calligraphic Minish Cap wing spiral swirl (matches Gyorg Pair.png open curve)
    swirl_px = [
        (42, 46, 2), (43, 46, 3), (42, 45, 7), (41, 45, 6), (41, 46, 7), (41, 47, 7),
        (42, 47, 7), (43, 47, 6), (44, 47, 2), (44, 46, 2), (44, 45, 2), (43, 44, 2),
        (42, 44, 3), (41, 44, 3), (40, 44, 2), (39, 45, 2), (39, 46, 2), (39, 47, 3),
        (40, 48, 3), (41, 48, 6), (42, 48, 7), (43, 48, 7), (44, 48, 6), (45, 48, 3),
        (46, 47, 2), (46, 46, 2), (46, 45, 2), (46, 44, 3), (45, 43, 3), (44, 42, 2),
        (43, 42, 2), (42, 42, 2), (41, 42, 2), (40, 42, 3), (39, 42, 3), (38, 43, 2),
        (37, 44, 2), (37, 45, 2), (37, 46, 3), (37, 47, 3), (38, 48, 6), (39, 49, 7),
        (40, 49, 7), (41, 49, 7), (42, 49, 7), (43, 49, 6), (44, 49, 6), (45, 49, 3),
        (46, 49, 2), (47, 48, 2), (48, 47, 2), (48, 46, 3), (48, 45, 3), (48, 44, 3),
        (47, 43, 6), (46, 42, 6), (45, 41, 7), (44, 41, 7), (43, 41, 7), (42, 41, 6),
        (36, 44, 3), (35, 44, 2), (34, 43, 2), (33, 43, 3), (32, 42, 3),
        (36, 43, 7), (35, 43, 7), (34, 42, 6), (33, 42, 6),
    ]
    for u_i, sy, col in swirl_px:
        sx = W - 1 - u_i
        if 0 <= sx < W and 0 <= sy < H and body[sy][sx] == 1:
            half[sy][sx] = col

    # Subtle curved cheek-arcs flanking the dorsal shell (organic Gyorg Pair detail)
    cheek_arcs = [
        (23, 34, 3), (24, 35, 3), (25, 36, 4), (24, 37, 7), (23, 37, 7), (22, 36, 6),
        (22, 54, 3), (23, 55, 3), (23, 56, 4), (22, 57, 7), (21, 57, 8),
    ]
    for u_i, sy, col in cheek_arcs:
        sx = W - 1 - u_i
        if 0 <= sx < W and 0 <= sy < H and body[sy][sx] == 1:
            half[sy][sx] = col

    # 4. Small curved dorsal spine beads along centerline (u <= 2) — smooth, no horizontal bars
    for sy in (19, 25, 65, 72, 79):
        if body[sy][W - 1] == 1:
            half[sy][W - 1] = 11
            half[sy][W - 2] = 9
        if sy + 1 < H and body[sy + 1][W - 1] == 1:
            half[sy + 1][W - 1] = 3
            half[sy + 1][W - 2] = 4

    # 5. Gleaming cel-shaded turquoise/amber eyes set into sculpted brow ridge (y=16..26)
    for u_i in range(9, 21):
        sx = W - 1 - u_i
        if 0 <= sx < W and body[17][sx] == 1:
            half[17][sx] = 3  # deep crimson brow socket shadow
    eye_art = [
        "..1111111..",
        ".12AA99921.",
        "12CCFFCCC21",
        "1CCFFCCCC11",
        "12CC99CC221",
        ".122AA9221.",
        "..1111111..",
    ]
    eye_top = 18
    eye_left_u = 19  # spans u=19 down to u=9
    for ey, row in enumerate(eye_art):
        sy = eye_top + ey
        for ex, ch in enumerate(row):
            if ch == ".":
                continue
            sx = W - 1 - (eye_left_u - ex)
            if 0 <= sx < W and 0 <= sy < H and body[sy][sx] == 1:
                half[sy][sx] = int(ch, 16)

    # Secondary smaller cel-shaded amber/turquoise outer eye jewel (u=22..25, y=24..27)
    outer_eye = [
        ".111.",
        "1FCCA",
        "1CC91",
        ".111.",
    ]
    for ey, row in enumerate(outer_eye):
        sy = 24 + ey
        for ex, ch in enumerate(row):
            if ch == ".":
                continue
            sx = W - 1 - (25 - ex)
            if 0 <= sx < W and 0 <= sy < H and body[sy][sx] == 1:
                half[sy][sx] = int(ch, 16)

    # Re-lock outer 1px selective contour crispness
    for y in range(H):
        for x in range(W):
            if half[y][x] != 0 and body[y][x] == 1:
                if any(
                    0 <= nx < W and (ny < 0 or ny >= H or body[ny][nx] == 0)
                    for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
                ):
                    half[y][x] = 1 if (nb(x, y + 1) == 0 or y > 50) else 2

    return half


def build_bg2_solar_half() -> kit.Grid:
    """Backward-compatible alias for `build_solar_manta_mc_style()`."""
    return build_solar_manta_mc_style()


def bg2_half_to_sheet(half: kit.Grid) -> kit.Grid:
    """Place 80x96 BG2 half cleanly at (0,0)..(79,95) inside 128x96 Yaze sheet using BG2_BLOCK."""
    raw = bytearray()
    for ty in range(BG2_H // 8):
        for tx in range(BG2_HALF_W // 8):
            raw.extend(kit.encode_tile_4bpp(half, tx * 8, ty * 8))
    assert len(raw) == BG2_BYTES
    return kit.compiled_4bpp_to_sheet(bytes(raw), [BG2_BLOCK], sheet_height=BG2_H)


def bg2_sheet_to_compiled(sheet_grid: kit.Grid) -> bytes:
    return kit.sheet_to_compiled_4bpp(sheet_grid, [BG2_BLOCK], compiled_bytes=BG2_BYTES, strict_gutters=True)


def bg2_render_mirrored(half: kit.Grid, pal_words: Sequence[int] = BG2_SOLAR_FEMALE_PAL_BGR555) -> Image.Image:
    pal_rgb = kit.palette_words_to_rgb(pal_words)
    im = Image.new("RGBA", (BG2_HALF_W * 2, BG2_H), (0, 0, 0, 0))
    px = im.load()
    for y in range(BG2_H):
        for x in range(BG2_HALF_W):
            v = half[y][x]
            if v != 0:
                c = pal_rgb[v] + (255,)
                px[x, y] = c
                px[BG2_HALF_W * 2 - 1 - x, y] = c
    return im


def _extract_grid_region(grid: kit.Grid, x0: int, y0: int, w: int, h: int, pal_words: Sequence[int], mirror_w: int | None = None) -> Image.Image:
    pal_rgb = kit.palette_words_to_rgb(pal_words)
    out_w = mirror_w if mirror_w else w
    im = Image.new("RGBA", (out_w, h), (0, 0, 0, 0))
    px = im.load()
    for y in range(h):
        for x in range(w):
            v = grid[y0 + y][x0 + x]
            if v != 0:
                c = pal_rgb[v] + (255,)
                px[x, y] = c
                if mirror_w:
                    px[mirror_w - 1 - x, y] = c
    return im


def _render_sky_backdrop(w: int, h: int) -> Image.Image:
    sky = Image.new("RGB", (w, h), (92, 168, 240))
    d = ImageDraw.Draw(sky)
    for cx, cy, rx, ry in [(44, 46, 36, 16), (190, 60, 44, 18), (90, 175, 50, 20), (225, 195, 38, 16)]:
        if cx < w and cy < h:
            d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=(184, 224, 255))
            d.ellipse([cx - rx + 4, cy - ry + 2, cx + rx - 6, cy + ry - 5], fill=(236, 248, 255))
    return sky


def _render_old_twin_mantas() -> tuple[Image.Image, Image.Image, Image.Image]:
    sys.path.insert(0, str(SKY_ARC_WT / "Scripts/Generate"))
    import build_solar_manta_bg2_art as old_bg2  # type: ignore
    import build_twin_cloud_mantas_art as old_obj  # type: ignore

    half = old_bg2.draw_solar_manta_half()
    bg2_im = Image.new("RGBA", (112, 64), (0, 0, 0, 0))
    px = bg2_im.load()
    for y in range(64):
        for x in range(56):
            v = half[y][x]
            if v:
                c = old_bg2.PAL_RGB[v] + (255,)
                px[x, y] = c
                px[111 - x, y] = c

    obj_grid = old_obj.build_sheet_grid()
    gale_im = old_obj.assemble_manta_64x32(obj_grid, 0, old_obj.GALE_AZURE_BGR555)
    link_im = old_obj.render_mc_link_pose("down_idle")
    return bg2_im, gale_im, link_im


def render_proof_board(obj_grid: kit.Grid, bg2_half: kit.Grid, out_path: Path) -> None:
    old_bg2_im, old_gale_im, link_im = _render_old_twin_mantas()
    v1_bg2_im = bg2_render_mirrored(build_bg2_solar_half_v1(), BG2_SOLAR_V1_PAL_BGR555)
    new_bg2_im = bg2_render_mirrored(bg2_half, BG2_SOLAR_FEMALE_PAL_BGR555)

    blue_hover = _extract_grid_region(obj_grid, 0, 0, 32, 48, GALE_GYORG_SP3_BGR555, mirror_w=64)
    blue_spread = _extract_grid_region(obj_grid, 32, 0, 32, 48, GALE_GYORG_SP3_BGR555, mirror_w=64)
    blue_bank = _extract_grid_region(obj_grid, 64, 0, 24, 48, GALE_GYORG_SP3_BGR555)
    blue_under = _extract_grid_region(obj_grid, 96, 0, 32, 48, GALE_GYORG_SP3_BGR555, mirror_w=64)
    mini_a = _extract_grid_region(obj_grid, 0, 48, 24, 24, GALE_GYORG_SP3_BGR555)
    mini_b = _extract_grid_region(obj_grid, 24, 48, 24, 24, GALE_GYORG_SP3_BGR555)
    puff_a = _extract_grid_region(obj_grid, 0, 80, 16, 16, SOLAR_ORB_SP6_BGR555)
    orb_a = _extract_grid_region(obj_grid, 48, 80, 16, 16, SOLAR_ORB_SP6_BGR555)
    orb_blue = _extract_grid_region(obj_grid, 72, 48, 16, 16, GALE_GYORG_SP3_BGR555)

    # Also grab Capcom Red Female Gyorg reference crop for top-right inspection
    donor = _load_donor_rgba()
    mc_red_ref = _tight_crop(donor, (8, 10, 244, 177))

    board = Image.new("RGB", (1660, 740), (18, 24, 36))
    bd = ImageDraw.Draw(board)
    bd.text(
        (20, 14),
        "D8 SKY BOSS BG2 SOLAR MOTHER: CURRENT vs PREVIOUS v1 HYBRID vs TRUE MINISH CAP PIXEL-ART v2 (160x96 | 3,840 B)",
        fill=(248, 232, 176),
    )

    # Column 1: CURRENT (Live 112x64 Solar Mother + 64x32 Gale Manta)
    bd.rectangle([18, 42, 548, 720], fill=(26, 34, 50), outline=(88, 110, 146))
    bd.text((30, 52), "1. CURRENT: 112x64 Solar Mother + 64x32 Gale", fill=(160, 206, 255))
    sc_old = _render_sky_backdrop(256, 224).convert("RGBA")
    sc_old.alpha_composite(old_bg2_im, (96, 108))
    sc_old.alpha_composite(link_im, (140, 114))
    sc_old.alpha_composite(old_gale_im, (24, 62))
    board.paste(sc_old.resize((512, 448), Image.Resampling.NEAREST).convert("RGB"), (27, 74))

    bd.text((30, 536), "1x Solar Mother (112x64 = 56 Tile8):", fill=(195, 210, 232))
    bg2_old_2x = old_bg2_im.resize((224, 128), Image.Resampling.NEAREST)
    bd.rectangle([30, 556, 260, 690], fill=(42, 74, 116))
    board.paste(bg2_old_2x.convert("RGB"), (33, 559), bg2_old_2x)
    bd.text((274, 560), "Gale OBJ (64x32):", fill=(195, 210, 232))
    gale_2x = old_gale_im.resize((128, 64), Image.Resampling.NEAREST)
    board.paste(gale_2x.convert("RGB"), (274, 582), gale_2x)

    # Column 2: PREVIOUS v1 HYBRID (Boxy geometric fill rejected by scawful)
    bd.rectangle([564, 42, 1094, 720], fill=(32, 28, 42), outline=(172, 92, 92))
    bd.text((576, 52), "2. PREVIOUS v1 HYBRID: Boxy orange deck & math spiral", fill=(255, 152, 145))
    sc_v1 = _render_sky_backdrop(256, 224).convert("RGBA")
    sc_v1.alpha_composite(v1_bg2_im, (72, 90))
    sc_v1.alpha_composite(link_im, (140, 112))
    sc_v1.alpha_composite(blue_hover, (12, 44))
    sc_v1.alpha_composite(mini_a, (186, 42))
    sc_v1.alpha_composite(mini_b, (214, 64))
    sc_v1.alpha_composite(orb_blue, (56, 86))
    sc_v1.alpha_composite(puff_a, (10, 78))
    sc_v1.alpha_composite(orb_a, (104, 150))
    board.paste(sc_v1.resize((512, 448), Image.Resampling.NEAREST).convert("RGB"), (573, 74))

    bd.text((576, 536), "v1 Solar Mother (flat orange box + black edge):", fill=(235, 175, 175))
    v1_15x = v1_bg2_im.resize((240, 144), Image.Resampling.NEAREST)
    bd.rectangle([576, 556, 822, 706], fill=(42, 74, 116))
    board.paste(v1_15x.convert("RGB"), (579, 559), v1_15x)
    bd.text((836, 560), "MC Donor Ref:", fill=(210, 218, 232))
    ref_sm = mc_red_ref.resize((160, 113), Image.Resampling.NEAREST)
    bd.rectangle([836, 580, 1002, 698], fill=(42, 74, 116))
    board.paste(ref_sm.convert("RGB"), (839, 583), ref_sm)

    # Column 3: TRUE MC-STYLE v2 (Organic Red-Coral Gyorg + Carapace Deck + Blue/Mini OBJ)
    bd.rectangle([1110, 42, 1642, 720], fill=(24, 34, 44), outline=(92, 188, 142))
    bd.text((1122, 52), "3. TRUE MC-STYLE v2: Organic Coral Wings, Carapace & MC Clouds", fill=(140, 245, 195))
    sc_new = _render_sky_backdrop(256, 224).convert("RGBA")
    sc_new.alpha_composite(new_bg2_im, (72, 90))
    sc_new.alpha_composite(link_im, (140, 112))
    sc_new.alpha_composite(blue_hover, (12, 44))
    sc_new.alpha_composite(mini_a, (186, 42))
    sc_new.alpha_composite(mini_b, (214, 64))
    sc_new.alpha_composite(orb_blue, (56, 86))
    sc_new.alpha_composite(puff_a, (10, 78))
    sc_new.alpha_composite(orb_a, (104, 150))
    board.paste(sc_new.resize((512, 448), Image.Resampling.NEAREST).convert("RGB"), (1119, 74))

    bd.text((1122, 536), "v2 Solar Mother (160x96 | 120 Tile8 < $01E9):", fill=(165, 238, 195))
    v2_15x = new_bg2_im.resize((240, 144), Image.Resampling.NEAREST)
    bd.rectangle([1122, 556, 1368, 706], fill=(42, 74, 116))
    board.paste(v2_15x.convert("RGB"), (1125, 559), v2_15x)

    # OBJ sprites + Palettes next to v2 Solar Mother
    bd.text((1380, 536), "OBJ Sprites (8,192 B):", fill=(185, 220, 245))
    for i, (im_p, ox) in enumerate(((blue_hover.crop((6, 0, 58, 46)), 1380), (blue_under.crop((6, 2, 58, 46)), 1442))):
        board.paste(im_p.convert("RGB"), (ox, 558), im_p)
    board.paste(mini_a.convert("RGB"), (1508, 566), mini_a)
    board.paste(mini_b.convert("RGB"), (1536, 566), mini_b)
    board.paste(blue_bank.convert("RGB"), (1568, 558), blue_bank)

    for row_i, (pal, label) in enumerate((
        (GALE_GYORG_SP3_BGR555, "SP3 OBJ"),
        (BG2_SOLAR_FEMALE_PAL_BGR555, "BG2 Pal5"),
    )):
        ry = 636 + row_i * 28
        bd.text((1380, ry + 2), label, fill=(180, 205, 230))
        for ci in range(1, 16):
            rgb = kit.bgr555_to_rgb(pal[ci])
            sx0 = 1438 + (ci - 1) * 13
            bd.rectangle([sx0, ry, sx0 + 11, ry + 15], fill=rgb, outline=(18, 22, 32))
    bd.text((1380, 694), "3,840 B compiled | 6,144 B Yaze", fill=(160, 225, 190))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)


def export_all(obj_grid: kit.Grid, bg2_half: kit.Grid) -> None:
    EDIT_DIR.mkdir(parents=True, exist_ok=True)
    OBJ_OUT_4BPP.parent.mkdir(parents=True, exist_ok=True)

    obj_bytes = kit.encode_yaze_4bpp_sheet(obj_grid)
    obj_strip_pal = kit.make_unique_strip_palette(GALE_GYORG_SP3_BGR555)
    kit.save_editable_png(obj_grid, OBJ_EDIT_PNG, obj_strip_pal)
    OBJ_EDIT_BIN.write_bytes(obj_bytes)
    OBJ_OUT_4BPP.write_bytes(obj_bytes)

    gale_pal_b = kit.encode_bgr555_pal(GALE_GYORG_SP3_BGR555)
    solar_pal_b = kit.encode_bgr555_pal(SOLAR_ORB_SP6_BGR555)
    OBJ_GALE_PAL_EDIT.write_bytes(gale_pal_b)
    OBJ_SOLAR_PAL_EDIT.write_bytes(solar_pal_b)
    OBJ_OUT_GALE_PAL.write_bytes(gale_pal_b)
    OBJ_OUT_SOLAR_PAL.write_bytes(solar_pal_b)

    bg2_sheet = bg2_half_to_sheet(bg2_half)
    bg2_raw = bg2_sheet_to_compiled(bg2_sheet)
    bg2_yaze_bin = kit.encode_yaze_4bpp_sheet(bg2_sheet)
    bg2_strip_pal = kit.make_unique_strip_palette(BG2_SOLAR_FEMALE_PAL_BGR555)
    kit.save_editable_png(bg2_sheet, BG2_EDIT_PNG, bg2_strip_pal)
    BG2_EDIT_BIN.write_bytes(bg2_yaze_bin)
    BG2_OUT_4BPP.write_bytes(bg2_raw)
    bg2_pal_b = kit.encode_bgr555_pal(BG2_SOLAR_FEMALE_PAL_BGR555)
    BG2_PAL_EDIT.write_bytes(bg2_pal_b)
    BG2_OUT_PAL.write_bytes(bg2_pal_b)


def verify_roundtrip(obj_grid: kit.Grid, bg2_half: kit.Grid) -> None:
    obj_bytes = kit.encode_yaze_4bpp_sheet(obj_grid)
    assert len(obj_bytes) == OBJ_BYTES
    assert kit.decode_yaze_4bpp_sheet(obj_bytes, expected_height=OBJ_SHEET_H) == obj_grid
    if OBJ_EDIT_PNG.is_file():
        dec_obj = kit.decode_editable_png(OBJ_EDIT_PNG, OBJ_SHEET_H)
        assert kit.encode_yaze_4bpp_sheet(dec_obj) == obj_bytes
    if OBJ_EDIT_BIN.is_file():
        assert OBJ_EDIT_BIN.read_bytes() == obj_bytes
    if OBJ_OUT_4BPP.is_file():
        assert OBJ_OUT_4BPP.read_bytes() == obj_bytes

    bg2_sheet = bg2_half_to_sheet(bg2_half)
    bg2_raw = bg2_sheet_to_compiled(bg2_sheet)
    assert len(bg2_raw) == BG2_BYTES
    if BG2_EDIT_PNG.is_file():
        dec_bg2 = kit.decode_editable_png(BG2_EDIT_PNG, BG2_H)
        assert bg2_sheet_to_compiled(dec_bg2) == bg2_raw
    if BG2_OUT_4BPP.is_file():
        assert BG2_OUT_4BPP.read_bytes() == bg2_raw


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify round-trip & sizes without writing")
    parser.add_argument("--preview", type=Path, default=DEFAULT_PREVIEW, help="Output proof board PNG")
    args = parser.parse_args()

    obj_grid = build_obj_sheet_grid()
    bg2_half = build_bg2_solar_half()

    if not args.check:
        export_all(obj_grid, bg2_half)
        render_proof_board(obj_grid, bg2_half, args.preview)
        print(f"Exported D8 Gyorg Hybrid OBJ ({OBJ_BYTES} B) + BG2 ({BG2_BYTES} B) + preview {args.preview}")

    verify_roundtrip(obj_grid, bg2_half)
    print("D8 Gyorg-Manta Hybrid 4BPP check PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
