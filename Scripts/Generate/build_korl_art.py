#!/usr/bin/env python3
"""Deterministic King of Red Lions V3 sparse 4BPP art & palette packer.

Builds sleek 16-bit Wind Waker King of Red Lions pixel art matched to
Oracle of Secrets' 16x24 Minish Cap Link (`Data/graphics/link/mc_link_sheet.4bpp`):
  - Side hull (56x28): long, graceful crimson wooden skiff with curved sheer,
    crisp ivory gunwale trim, scrolled gold stern rudder/tiller, compact regal
    King of Red Lions dragon figurehead (13x14 px), and seated MC Link aft.
  - Down / Up hulls (24x42): sleek tapered wooden skiff (20px midship beam,
    39px hull length) with sculpted wooden interior thwarts, proportionate
    carved dragon prow, and centered cockpit.
  - Always-hoisted Wind Waker Sail while riding (`HasSail = 1` on all 12 mounted
    frames): trimmer calm-breeze sail for Cruise (frames 0..5) vs full wind-filled
    billowing forward-leaning sail + crisp white bow wave/wake foam for Sail Boost
    (frames 6..11). Empty moored boat (`KORL_Mounted == 0`) renders hull-only
    frames 0..5 with sail stowed.

Hardware / VBlank Design (inherits Epona's zero-overrun sparse NMI architecture):
  - SP-3[9..15] (7 BGR555 colors in korl_palette.bin) draws the crimson hull,
    ivory/gold dragon figurehead, emerald-teal mast & Wind Waker sail spiral.
    Colors 1..8 of SP-3 remain untouched; Day/Night tinting applies cleanly.
  - SP-7 (Link's own worn Green/Blue/Red Mail palette) draws seated MC Link
    inside the cockpit (16x16 CHR $08, deduplicated across same-dir frames).
  - Dropable-safe Page 0 VRAM slots ($4000-$43FF):
      $4000/$4100 (CHR $00,$02,$04,$06): 4 x 16x16 Boat Hull + Figurehead (512 B)
      $4080/$4180 (CHR $08):             1 x 16x16 Seated MC Link Rider   (128 B)
      $42A0/$43A0 (CHR $2A):             1 x 16x16 Wind Waker Sail A      (128 B)
      $42C0/$43C0 (CHR $2C):             1 x 16x16 Wind Waker Sail B      (128 B)
      $40A0/$41A0 (CHR $0A/$1A):         1 x 8x16  Wind Waker Sail Wing   ( 64 B)
    Protected dropables ($0B/$1B Rupee, $0E/$0F Receipt/Bird, $20-$25 Follower/P2,
    $26 Boomerang, $28-$29 Shadow/Heart, $2E-$2F Bombchu) are NEVER touched!
  - Absolute worst-case NMI DMA = 512 + 128 + 320 = 960 bytes (<= 960 B budget).
    Steady same-dir bob/billow or cruise<->boost = 832 B; idle steady = 0 B.
    Docked Page 1 ($5C00/$5D00) backup stays exact 512 B (4 x 16x16 empty hull).

Usage:
  python3 Scripts/Generate/build_korl_art.py [--check] [--preview OUT.png]
  python3 Scripts/Generate/build_korl_art.py --export-editable [--from-builtin]
  python3 Scripts/Generate/build_korl_art.py --from-png Data/graphics/mounts/korl_editable_sheet.png
  python3 Scripts/Generate/build_korl_art.py --from-yaze-4bpp Data/graphics/mounts/korl_yaze_4bpp.bin
"""
from __future__ import annotations

import argparse
from pathlib import Path
import struct
import sys
from typing import Sequence

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MC_SHEET = ROOT / "Data/graphics/link/mc_link_sheet.4bpp"
OUT_DIR = ROOT / "Data/graphics/mounts"
OUT_4BPP = OUT_DIR / "korl_sparse.4bpp"
OUT_TABLES = OUT_DIR / "korl_sparse_tables.asm"
OUT_PAL = OUT_DIR / "korl_palette.bin"
OUT_EDITABLE_PNG = OUT_DIR / "korl_editable_sheet.png"
OUT_YAZE_4BPP = OUT_DIR / "korl_yaze_4bpp.bin"
OUT_YAZE_PAL = OUT_DIR / "korl_yaze_palette.pal"

# Canonical 128x256 Yaze-compatible 4BPP / indexed PNG editable sheet geometry:
#   - 128x256 = 16x32 SNES 8x8 4BPP tiles = 16,384 B (exact 8 x 2048 B Yaze Scratch
#     Pad / Sprite BIN pages, aligned to 0x0800 / 0x0200 tile-row offsets!).
#   - Indexed PNG adds an 8px bottom 16-color palette strip (128x264 total) matching
#     Yaze's ImageImportPanel strip spec (`ImportIndexed` / `ImportPaletteStrip`),
#     so opening `korl_editable_sheet.png` in Yaze -> "Save 4bpp .bin" emits bytes
#     100% identical to `korl_yaze_4bpp.bin`!
EDITABLE_W = 128
EDITABLE_H = 256
EDITABLE_STRIP_H = 8
EDITABLE_4BPP_BYTES = (EDITABLE_W // 8) * (EDITABLE_H // 8) * 32  # 16,384 B
MAX_DICTIONARY_BYTES = 12288  # leaves safe headroom under $60C000 in Bank $60

# Distinct BGR555-exact reference colors for unused SP-3[0..8] slots so every
# palette index 0..15 has a unique RGB entry (required by Yaze RGB+strip import).
# Index 0 is transparent in PNG (tRNS=0) and rendered as Lyra ocean backdrop.
SP3_UNUSED_RGB: dict[int, tuple[int, int, int]] = {
    0: ( 24,  72, 128),  # transparent backdrop (Lyra Sea blue, tRNS alpha=0)
    1: ( 16,  16,  24),  # SP-3[1] unused placeholder
    2: ( 32,  32,  40),  # SP-3[2] unused placeholder
    3: ( 48,  48,  56),  # SP-3[3] unused placeholder
    4: ( 64,  64,  72),  # SP-3[4] unused placeholder
    5: ( 80,  80,  88),  # SP-3[5] unused placeholder
    6: ( 96,  96, 104),  # SP-3[6] unused placeholder
    7: (112, 112, 120),  # SP-3[7] unused placeholder
    8: (128, 128, 136),  # SP-3[8] unused placeholder
}

# Exact 24 assembled sprite boxes inside the 128x256 editable canvas:
#   (group, dir_key, variant, x, y, w, h)
EDITABLE_SLOTS: tuple[tuple[str, str, str, int, int, int, int], ...] = (
    # Page 0 (0x0000, y=0..31): Side Cruise Hulls (also used for Docked Side A/B)
    ("hull", "side", "cruise_a",  0,   0, 56, 28),
    ("hull", "side", "cruise_b", 64,   0, 56, 28),
    # Page 1 (0x0800, y=32..63): Side Boost Hulls
    ("hull", "side", "boost_a",   0,  32, 56, 28),
    ("hull", "side", "boost_b",  64,  32, 56, 28),
    # Band 2 (0x1000 top / 0x1400 bot, y=64..111): Down Hulls (all 4 assembled side-by-side)
    ("hull", "down", "cruise_a",  0,  64, 24, 42),
    ("hull", "down", "cruise_b", 32,  64, 24, 42),
    ("hull", "down", "boost_a",  64,  64, 24, 42),
    ("hull", "down", "boost_b",  96,  64, 24, 42),
    # Band 3 (0x1C00 top / 0x2000 bot, y=112..159): Up Hulls (all 4 assembled side-by-side)
    ("hull", "up",   "cruise_a",  0, 112, 24, 42),
    ("hull", "up",   "cruise_b", 32, 112, 24, 42),
    ("hull", "up",   "boost_a",  64, 112, 24, 42),
    ("hull", "up",   "boost_b",  96, 112, 24, 42),
    # Page 5 (0x2800, y=160..191): Side Sails (all 4 assembled 24x32)
    ("sail", "side", "cruise_a",  0, 160, 24, 32),
    ("sail", "side", "cruise_b", 32, 160, 24, 32),
    ("sail", "side", "boost_a",  64, 160, 24, 32),
    ("sail", "side", "boost_b",  96, 160, 24, 32),
    # Page 6 (0x3000, y=192..223): Down Sails (all 4 assembled 24x32)
    ("sail", "down", "cruise_a",  0, 192, 24, 32),
    ("sail", "down", "cruise_b", 32, 192, 24, 32),
    ("sail", "down", "boost_a",  64, 192, 24, 32),
    ("sail", "down", "boost_b",  96, 192, 24, 32),
    # Page 7 (0x3800, y=224..255): Up Sails (all 4 assembled 24x32)
    ("sail", "up",   "cruise_a",  0, 224, 24, 32),
    ("sail", "up",   "cruise_b", 32, 224, 24, 32),
    ("sail", "up",   "boost_a",  64, 224, 24, 32),
    ("sail", "up",   "boost_b",  96, 224, 24, 32),
)

# Forbidden sentinel words for SP-3[15] (must remain distinct from LW $14A5,
# Epona $239F, and Goron Coast $B0 $0240 for cross-world Day/Night refresh).
FORBIDDEN_SENTINEL_BGR555 = frozenset({0x14A5, 0x239F, 0x0240})

# ---------------------------------------------------------------------------
# Palette definitions (14 bytes = 7 BGR555 colors for SP-3[9..15])
# ---------------------------------------------------------------------------
# Index 15 ($3A86 Wind Waker sea-emerald) is distinct from LW uniform $14A5,
# Epona $239F, and SW/DW palettes (e.g. Goron Coast $B0 $0240) for reliable
# cross-world Day/Night palette refresh.
KORL_SP3_RGB: dict[int, tuple[int, int, int]] = {
    9:  ( 64,  24,  24),  # #401818 deep mahogany-crimson outline (crisp on ocean)
    10: (152,  40,  32),  # #982820 rich crimson wood shade / inner cockpit deck
    11: (224,  56,  32),  # #E03820 vivid King of Red Lions crimson hull
    12: (240, 192,  48),  # #F0C030 warm gold horns / rudder / tiller / sail boom
    13: (248, 248, 240),  # #F8F8F0 warm ivory-white gunwale / figurehead / sail
    14: (176, 184, 192),  # #B0B8C0 luminous silver-gray sail shade / wake mist
    15: ( 48, 160, 112),  # #30A070 Wind Waker emerald-teal mast & spiral crest
}

# Link's exact Green/Blue/Red Mail SP-7 palettes (from ROM $1BD308) for previews.
LINK_SP7_GREEN_RGB: dict[int, tuple[int, int, int]] = {
    1:  (248, 248, 248),  # eye white
    2:  (224, 224,   0),  # belt/trim yellow
    3:  (208, 176, 136),  # skin shade
    4:  (248, 224, 184),  # skin light
    5:  ( 40,  40,  40),  # outline charcoal
    6:  (216, 168,  80),  # hair blond
    7:  (192,  24,  32),  # red accent
    8:  ( 48,  80, 248),  # eye blue
    9:  (  0,  72,  24),  # tunic dark outline
    10: ( 96, 224,  40),  # tunic highlight
    11: ( 48, 128,  24),  # tunic mid-dark
    12: (  0, 192,   0),  # tunic bright
    13: (160, 120,  64),  # hair/belt warm brown
    14: (136,  88,  40),  # sleeve/hair dark brown
}

LINK_SP7_BLUE_RGB = {
    **LINK_SP7_GREEN_RGB,
    9: (0, 0, 128), 10: (0, 128, 192), 11: (0, 64, 128), 12: (0, 128, 248),
}
LINK_SP7_RED_RGB = {
    **LINK_SP7_GREEN_RGB,
    9: (160, 0, 0), 10: (248, 128, 128), 11: (184, 0, 0), 12: (248, 56, 56),
}

SP3_LEGEND: dict[str, int] = {
    ".": 0,   # transparent
    "k": 9,   # deep mahogany-crimson outline
    "d": 10,  # dark crimson wood plank shade / inner deck
    "r": 11,  # vivid King of Red Lions crimson
    "g": 12,  # warm gold horns / rudder / tiller / boom
    "w": 13,  # crisp warm ivory-white gunwale / dragon / sail / foam
    "s": 14,  # cool silver-gray shading / wake mist
    "t": 15,  # Wind Waker emerald-teal mast & spiral crest
}

Grid = list[list[int]]


def rgb_to_bgr555(r: int, g: int, b: int) -> int:
    return ((b >> 3) << 10) | ((g >> 3) << 5) | (r >> 3)


def bgr555_to_rgb(word: int) -> tuple[int, int, int]:
    return ((word & 0x1F) << 3, ((word >> 5) & 0x1F) << 3, ((word >> 10) & 0x1F) << 3)


def build_palette_bytes(sp3_rgb: dict[int, tuple[int, int, int]] = KORL_SP3_RGB) -> bytes:
    words = [rgb_to_bgr555(*sp3_rgb[i]) for i in range(9, 16)]
    if words[-1] in FORBIDDEN_SENTINEL_BGR555:
        raise ValueError(
            f"SP-3[15] BGR555 ${words[-1]:04X} collides with reserved cross-world sentinel "
            f"({', '.join(f'${w:04X}' for w in sorted(FORBIDDEN_SENTINEL_BGR555))})"
        )
    return b"".join(struct.pack("<H", w) for w in words)


def build_yaze_palette_bytes(sp3_rgb: dict[int, tuple[int, int, int]] = KORL_SP3_RGB) -> bytes:
    """Build 32-byte (16 x uint16 BGR555) SNES 16-color palette for Yaze / YY-CHR / Mesen2."""
    words = [rgb_to_bgr555(*SP3_UNUSED_RGB[i]) for i in range(9)]
    words.extend(rgb_to_bgr555(*sp3_rgb[i]) for i in range(9, 16))
    return b"".join(struct.pack("<H", w) for w in words)


def load_palette_file(path: Path) -> dict[int, tuple[int, int, int]]:
    """Load SP-3[9..15] from a 14-byte korl_palette.bin OR 32-byte korl_yaze_palette.pal."""
    data = path.read_bytes()
    if len(data) == 14:
        words = struct.unpack("<7H", data)
    elif len(data) == 32:
        words = struct.unpack("<16H", data)[9:16]
    else:
        raise ValueError(f"Expected 14-byte or 32-byte BGR555 palette file, got {len(data)} B: {path}")
    return {9 + idx: bgr555_to_rgb(w) for idx, w in enumerate(words)}


def new_grid(w: int, h: int, fill: int = 0) -> Grid:
    return [[fill] * w for _ in range(h)]


def parse_art(rows: Sequence[str], expected_w: int, expected_h: int) -> Grid:
    assert len(rows) == expected_h, f"Expected {expected_h} rows, got {len(rows)}"
    out: Grid = []
    for r_idx, row in enumerate(rows):
        assert len(row) == expected_w, f"Row {r_idx}: expected {expected_w} cols, got {len(row)}"
        out.append([SP3_LEGEND[ch] for ch in row])
    return out


def clone_grid(g: Grid) -> Grid:
    return [list(r) for r in g]


def blit(dst: Grid, src: Grid, dx: int, dy: int, *, transparent: int = 0) -> None:
    dh, dw = len(dst), len(dst[0])
    sh, sw = len(src), len(src[0])
    for y in range(sh):
        ty = dy + y
        if not (0 <= ty < dh):
            continue
        row_s = src[y]
        row_d = dst[ty]
        for x in range(sw):
            v = row_s[x]
            if v != transparent:
                tx = dx + x
                if 0 <= tx < dw:
                    row_d[tx] = v


def shift_grid(g: Grid, dx: int, dy: int) -> Grid:
    h, w = len(g), len(g[0])
    out = new_grid(w, h)
    blit(out, g, dx, dy)
    return out


def paint_pixels(g: Grid, pts: Sequence[tuple[int, int, str]]) -> Grid:
    out = clone_grid(g)
    h, w = len(out), len(out[0])
    for x, y, ch in pts:
        if 0 <= y < h and 0 <= x < w:
            out[y][x] = SP3_LEGEND[ch]
    return out


def paint_spans(g: Grid, y_row: int, segments: Sequence[tuple[int, int, str]]) -> Grid:
    out = clone_grid(g)
    h, w = len(out), len(out[0])
    if 0 <= y_row < h:
        for x0, x1, ch in segments:
            col = SP3_LEGEND[ch]
            for x in range(max(0, x0), min(w, x1)):
                out[y_row][x] = col
    return out


# ---------------------------------------------------------------------------
# Bespoke 16-bit Wind Waker King of Red Lions Hull Art
# ---------------------------------------------------------------------------

# SIDE HULL (56 x 28, Right-facing; hardware H-flipped for Left):
#   Tile windows: (0,12), (16,12), (32,12), (40,0) -> exact 4 x 16x16 = 512 B!
#   - Rows 0..12 in x=0..39 are empty so -1px wave-bob NEVER clips at y=12.
#   - Rows 16..27 in x=48..55 are empty (open water under overhanging dragon jaw).
#   - V3.12: Option B expressive open-jaw dragon head + big clear 2x2 white+gold
#     eyes + fuller sculpted white Wind Waker lion beard & cheek fur!
SIDE_HULL_BASE = [
    # 0         1         2         3         4         5
    # 01234567890123456789012345678901234567890123456789012345
    "........................................................",  # 00 (bob headroom)
    "...........................................kk...........",  # 01 tall sweeping gold Viking horn
    "..........................................kggk..........",  # 02
    "..........................................kgggk.kkk.....",  # 03 curved horn + proud crimson brow
    ".........................................kkgggkrrrrkk...",  # 04 horn base + bold red forehead
    "........................................kggkwwrrwgkrrk..",  # 05 BIG CLEAR 2x2 WHITE+GOLD EYE!
    "........................................kggkwwwrwgkrggk.",  # 06 expressive 2x2 eye + fuller white cheek fur + gold nose!
    "........................................kggkwwwwsrrrggk.",  # 07 lush white lion beard sweeping forward under eye + snout!
    ".........................................kkwwwwwsrrrggk.",  # 08 full sculpted white mustache/beard + red upper jaw
    ".........................................kwwrwwwskkkkkk.",  # 09 striped red/white neck + dramatic open jaw!
    ".........................................krrkwwkwwrrrrk.",  # 10 slender striped neck + red lower jaw + white beard!
    ".........................................kwwk..kkwwwwwk.",  # 11 clean air gap + sculpted white chin beard curl!
    ".........................................krrk....kwwwk..",  # 12 slender neck stripe + regal white beard tuft!
    "....kkk..................................krrrk....kkk...",  # 13 stern peak + neck meets bow + beard outline
    "...kggwk..kkk.........................kkrrrrrrk.........",  # 14 compact stern gold trim + tiller + bow sheer
    "...kwwwkkkdddkkkkkkkkkkkkkkkkkkkkkkkkkdddddwwwrk........",  # 15 curved far rim + sweeping bow rim
    "....kwwwwwwwddddddddddddddddddddddddwwwwwwssrrk.........",  # 16 compact graceful curved ivory gunwale!
    ".....ksssssswwwwwwwwwwwwwwwwwwwwwwwwsssssrrrrk..........",  # 17 midship sheer dip + gunwale bevel
    ".....krrrrrrssssssssssssssssssssssssrrrrrrrrrk..........",  # 18 bright crimson upper strake
    "....kkrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrk...........",  # 19 sculpted compact wooden hull side
    "..kkggkrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrrk...........",  # 20 compact curled gold stern scroll
    ".kggggkkrrrddrrrrrrrrrrrrrrrrrrrrrrrrddrrrrk............",  # 21 subtle plank shading
    ".kgggkk.krrrrddddddddddddddddddddddddrrrrrk.............",  # 22 curved lower hull belly
    "..kkkk..kddddddddddddddddddddddddddddddddk..............",  # 23 deep keel shade
    ".........kkddddddddddddddddddddddddddddkk...............",  # 24 gentle curved rocker keel
    "...........kkkkkkkkkkkkkkkkkkkkkkkkkkkk.................",  # 25 sleek compact waterline keel
    "........................................................",  # 26 waterline foam row
    "........................................................",  # 27 waterline wake row
]


def build_side_hulls() -> dict[str, Grid]:
    base = parse_art(SIDE_HULL_BASE, 56, 28)

    # Calm Cruise A / B (also used for calm moored empty boat!)
    cruise_a = paint_spans(base, 26, [(11, 18, "s"), (22, 31, "w"), (35, 41, "s")])
    cruise_b = shift_grid(base, 0, -1)
    cruise_b = paint_spans(cruise_b, 25, [(10, 17, "w"), (21, 29, "s"), (34, 42, "w")])
    cruise_b = paint_spans(cruise_b, 26, [(13, 21, "s"), (28, 36, "s")])

    # Sail Boost A / B: crisp white curling bow-wave plume + lively ocean wake foam!
    boost_a = clone_grid(base)
    boost_a = paint_spans(boost_a, 25, [(38, 46, "w")])
    boost_a = paint_spans(boost_a, 26, [(0, 6, "w"), (9, 20, "w"), (24, 35, "s"), (37, 47, "w")])
    boost_a = paint_spans(boost_a, 27, [(5, 14, "s"), (18, 29, "w"), (34, 45, "s")])
    boost_a = paint_pixels(boost_a, [
        # Curling bow-wave plume slicing water at prow (x=41..47, y=21..25)
        (45, 21, "w"), (46, 21, "s"),
        (44, 22, "w"), (45, 22, "w"), (46, 22, "w"), (47, 22, "s"),
        (42, 23, "s"), (43, 23, "w"), (44, 23, "w"), (45, 23, "w"), (46, 23, "w"),
        (41, 24, "w"), (42, 24, "w"), (43, 24, "w"), (44, 24, "w"), (45, 24, "w"), (46, 24, "s"),
        (46, 25, "w"), (47, 25, "s"),
        # Trailing stern wake flick (strictly below lion-tail rudder!)
        (1, 26, "w"), (2, 26, "s"), (3, 27, "w"),
    ])

    boost_b = shift_grid(base, 0, -1)
    boost_b = paint_spans(boost_b, 24, [(39, 46, "w")])
    boost_b = paint_spans(boost_b, 25, [(1, 12, "s"), (16, 27, "w"), (32, 47, "w")])
    boost_b = paint_spans(boost_b, 26, [(0, 6, "s"), (9, 22, "w"), (26, 38, "s"), (40, 46, "w")])
    boost_b = paint_spans(boost_b, 27, [(7, 17, "s"), (23, 33, "w")])
    boost_b = paint_pixels(boost_b, [
        # Animated surging bow wave (+1px crest!)
        (46, 19, "w"),
        (45, 20, "w"), (46, 20, "w"), (47, 20, "s"),
        (44, 21, "s"), (45, 21, "w"), (46, 21, "w"), (47, 21, "w"),
        (42, 22, "w"), (43, 22, "w"), (44, 22, "w"), (45, 22, "w"), (46, 22, "s"),
        (41, 23, "s"), (42, 23, "w"), (43, 23, "w"), (44, 23, "w"), (45, 23, "w"),
        (0, 25, "w"), (1, 26, "w"), (2, 26, "s"),
    ])

    return {
        "cruise_a": cruise_a,
        "cruise_b": cruise_b,
        "boost_a": boost_a,
        "boost_b": boost_b,
    }


# DOWN HULL (24 x 42, facing South):
#   Tile windows: (4,0), (0,16), (8,16), (4,26) -> exact 4 x 16x16 = 512 B!
#   - Rows 0..16 and 32..41 stay strictly inside x=4..19 (zero clip on -1px bob!).
#   - V3.10: Sleek 18px hull beam matching Up's slimmed 18px beam! Clean Wind Waker top-down
#     dragon head with twin golden Viking horns, subtle golden eyes, and compact yellow nose tip
#     (strictly NO mouth — unmistakable King of Red Lions without blob or derp!).
DOWN_HULL_BASE = [
    # 0         1         2
    # 012345678901234567890123
    "........................",  # 00 (bob headroom)
    "..........kkkk..........",  # 01 stern tip
    ".........kggggk.........",  # 02 gold stern scroll/rudder
    "........kkwwwwkk........",  # 03 curved ivory stern rim
    ".......kwwrrrrwwk.......",  # 04 stern bench highlight
    "......kwwddddddwwk......",  # 05 rear cockpit shadow
    ".....kwwddkkkkddwwk.....",  # 06 stern seating thwart edge (Link y=6..21!)
    ".....kwddrrrrrrddwk.....",  # 07 wooden stern bench
    "....krwddrrrrrrddwrk....",  # 08
    "....krwddddddddddwrk....",  # 09 cockpit floor
    "....krwdddkkkkdddwrk....",  # 10 subtle floor plank depth
    "....krwddddddddddwrk....",  # 11
    "....krwddddddddddwrk....",  # 12
    "....krwddrrrrrrddwrk....",  # 13 midship seating bench (x=4..19!)
    "....krwddrrrrrrddwrk....",  # 14
    "....krwddkkkkkkddwrk....",  # 15
    "....krwddddddddddwrk....",  # 16 (stays in x=4..19 for -1 bob -> row 15!)
    "...krrwddddddddddwrrk...",  # 17 sleek 18px beam (matches slimmed Up beam!)
    "...krrwddddddddddwrrk...",  # 18 18px midship beam (starboard mast anchors y=18..19!)
    "...krrwddrrrrrrddwrrk...",  # 19 forward cockpit thwart
    "...krrwddddddddddwrrk...",  # 20 clean forward taper into bow collar
    "..kk.krrwwwwwwwwrrk.kk..",  # 21 twin sweeping golden horns + ivory collar
    ".kggk.kwwrrrrrrwwk.kggk.",  # 22 curved horns + crimson crown
    ".kggk..krrrrrrrrk..kggk.",  # 23 sleek crimson forehead crown
    "..kggkkwwrrrrrrwwkkggk..",  # 24 horn roots + white lion temple tufts
    "..kwwwrrkkrrrrkkrrwwwk..",  # 25 ONE single dark brow line for calm accentuation (no bug-eye box!)
    "..kwwwrrggrrrrggrrwwwk..",  # 26 calm regal Wind Waker golden lion eyes resting naturally in crimson!
    "..ksswwrrrrrrrrrrwwssk..",  # 27 clean smooth crimson cheek bridge + white cheek-beard sweeping inward!
    "...kkwwsrrrrrrrrswwkk...",  # 28 lush white Wind Waker lion mustache/beard framing snout!
    "....kwwsrggggggrswwk....",  # 29 white lion beard framing BIG ROUND GOLDEN NOSE BALL!
    ".....kwwsggggggswwk.....",  # 30 sculpted white beard wrapping cleanly around chin!
    "......ksswwwwwwssk......",  # 31 crisp white lion chin-beard tuft at prow!
    ".......krrddddrrk.......",  # 32 (x=4..19!) crimson hull prow beneath beard
    "........kddddddk........",  # 33 lower prow waterline shade
    ".........kddddk.........",  # 34 waterline keel
    "..........kkkk..........",  # 35 clean pointed prow tip
    "........................",  # 36
    "........................",  # 37 water ripple row
    "........................",  # 38 water wake row
    "........................",  # 39
    "........................",  # 40
    "........................",  # 41
]


def build_down_hulls() -> dict[str, Grid]:
    base = parse_art(DOWN_HULL_BASE, 24, 42)

    cruise_a = paint_spans(base, 37, [(7, 10, "w"), (14, 17, "w")])
    cruise_a = paint_spans(cruise_a, 38, [(9, 15, "s")])

    cruise_b = shift_grid(base, 0, -1)
    cruise_b = paint_spans(cruise_b, 36, [(6, 9, "s"), (15, 18, "s")])
    cruise_b = paint_spans(cruise_b, 37, [(8, 16, "w")])

    # Boost A / B: dynamic V-shaped bow-wave spray curling around the compact dragon prow!
    boost_a = clone_grid(base)
    boost_a = paint_pixels(boost_a, [
        (5, 31, "s"), (6, 32, "w"), (5, 33, "w"), (6, 33, "w"), (5, 34, "s"),
        (6, 34, "w"), (7, 34, "w"), (6, 35, "w"), (7, 35, "w"), (8, 35, "w"),
        (7, 36, "w"), (8, 36, "w"), (9, 36, "w"),
        (18, 31, "s"), (17, 32, "w"), (18, 33, "w"), (17, 33, "w"), (18, 34, "s"),
        (17, 34, "w"), (16, 34, "w"), (17, 35, "w"), (16, 35, "w"), (15, 35, "w"),
        (16, 36, "w"), (15, 36, "w"), (14, 36, "w"),
    ])
    boost_a = paint_spans(boost_a, 37, [(6, 18, "w")])
    boost_a = paint_spans(boost_a, 38, [(8, 16, "s")])

    boost_b = shift_grid(base, 0, -1)
    boost_b = paint_pixels(boost_b, [
        (4, 30, "w"), (5, 31, "w"), (6, 31, "w"), (5, 32, "s"), (6, 32, "w"),
        (5, 33, "w"), (6, 33, "w"), (7, 33, "w"), (6, 34, "w"), (7, 34, "w"),
        (8, 34, "w"), (7, 35, "w"), (8, 35, "w"), (9, 35, "s"),
        (19, 30, "w"), (18, 31, "w"), (17, 31, "w"), (18, 32, "s"), (17, 32, "w"),
        (18, 33, "w"), (17, 33, "w"), (16, 33, "w"), (17, 34, "w"), (16, 34, "w"),
        (15, 34, "w"), (16, 35, "w"), (15, 35, "w"), (14, 35, "s"),
    ])
    boost_b = paint_spans(boost_b, 36, [(6, 18, "w")])
    boost_b = paint_spans(boost_b, 37, [(7, 17, "s")])
    boost_b = paint_spans(boost_b, 38, [(9, 15, "w")])

    return {
        "cruise_a": cruise_a,
        "cruise_b": cruise_b,
        "boost_a": boost_a,
        "boost_b": boost_b,
    }


# UP HULL (24 x 42, facing North):
#   Tile windows: (4,0), (0,13), (8,13), (4,26) -> exact 4 x 16x16 = 512 B!
#   - Restored compact V3.4 back view with slender striped neck & compact gold rudder!
UP_HULL_BASE = [
    # 0         1         2
    # 012345678901234567890123
    "........................",  # 00 (bob headroom)
    "....kkk..........kkk....",  # 01 LONGER wide twin curving gold antennas!
    "....kggk........kggk....",  # 02 tall sweeping twin horns
    "....kgggkrrrrrrkgggk....",  # 03 horns meet rich crimson dragon crown!
    "....kggkrrrrrrrrkggk....",  # 04 BIGGER crimson head + fuller horns
    "....kwwrrrkggkrrrwwk....",  # 05 richer red head + flared white mane cheeks
    "....ksswrrkggkrrwssk....",  # 06 flared white mane ears + gold dorsal crest
    "....kkksswkggkwsskkk....",  # 07 neck tapers cleanly beneath larger head!
    "........krkggkrk........",  # 08 SLENDER VISIBLE RED/WHITE NECK + gold dorsal mane!
    "........kwkggkwk........",  # 09 white collar stripe on neck (open water sides!)
    "........krkggkrk........",  # 10 red neck stripe
    ".......kwwrrrrwwk.......",  # 11 neck flares cleanly into ivory bow collar
    "......krrwddddwrrk......",  # 12 forward bow sheer
    "....kkrrwddddddwrrkk....",  # 13 (stays in x=4..19 for -1 bob)
    "...krrwddrrrrrrddwrrk...",  # 14 forward mast-step thwart (sleek 18px beam matching Down!)
    "...krrwddrrkkrrddwrrk...",  # 15 center mast socket (slimmed 18px beam!)
    "...krrwddkkkkkkddwrrk...",  # 16
    "...krrwddddddddddwrrk...",  # 17 cockpit floor
    "...krrwddddddddddwrrk...",  # 18
    "...krrwddrrrrrrddwrrk...",  # 19 midship seating bench
    "...krrwddrrrrrrddwrrk...",  # 20
    "...krrwddkkkkkkddwrrk...",  # 21
    "...krrwddddddddddwrrk...",  # 22
    "...krrwddddddddddwrrk...",  # 23
    "...krrwddrrrrrrddwrrk...",  # 24 rear seating bench
    "...krrwddrrrrrrddwrrk...",  # 25 smooth aft taper
    "...krrwddkkkkkkddwrrk...",  # 26
    "....krwddddddddddwrk....",  # 27
    "....krwddddddddddwrk....",  # 28
    "....krwddrrrrrrddwrk....",  # 29 stern shelf
    ".....kwddddddddddwk.....",  # 30
    ".....kwwddddddddwwk.....",  # 31 rear cockpit rail
    "......kwwrrrrrrwwk......",  # 32
    "......krrwwwwwwrrk......",  # 33 curved ivory stern transom
    ".......krrrrrrrrk.......",  # 34 crimson stern hull
    ".......kddddddddk.......",  # 35 waterline stern shade
    "........kkggggkk........",  # 36 scrolled golden rudder base
    ".........kggggk.........",  # 37 golden rudder fin
    "..........kggk..........",  # 38 rudder tip
    "..........kkkk..........",  # 39
    "........................",  # 40 wake row
    "........................",  # 41 wake row
]


def build_up_hulls() -> dict[str, Grid]:
    base = parse_art(UP_HULL_BASE, 24, 42)

    cruise_a = paint_spans(base, 40, [(6, 9, "w"), (15, 18, "w")])
    cruise_a = paint_spans(cruise_a, 41, [(8, 11, "s"), (13, 16, "s")])

    cruise_b = shift_grid(base, 0, -1)
    cruise_b = paint_spans(cruise_b, 39, [(5, 9, "s"), (15, 19, "s")])
    cruise_b = paint_spans(cruise_b, 40, [(7, 10, "w"), (14, 17, "w")])

    # Boost A / B: bow ripples breaking at north prow + foamy twin wake behind stern!
    boost_a = clone_grid(base)
    boost_a = paint_pixels(boost_a, [
        (7, 2, "w"), (8, 2, "s"), (6, 3, "w"), (7, 3, "w"), (5, 4, "s"),
        (16, 2, "w"), (15, 2, "s"), (17, 3, "w"), (16, 3, "w"), (18, 4, "s"),
        (6, 37, "s"), (7, 38, "w"), (6, 39, "w"), (7, 39, "w"), (8, 39, "s"),
        (17, 37, "s"), (16, 38, "w"), (17, 39, "w"), (16, 39, "w"), (15, 39, "s"),
    ])
    boost_a = paint_spans(boost_a, 40, [(5, 10, "w"), (14, 19, "w")])
    boost_a = paint_spans(boost_a, 41, [(6, 11, "s"), (13, 18, "s")])

    boost_b = shift_grid(base, 0, -1)
    boost_b = paint_pixels(boost_b, [
        (7, 1, "w"), (6, 2, "w"), (7, 2, "w"), (5, 3, "w"), (6, 3, "s"),
        (16, 1, "w"), (17, 2, "w"), (16, 2, "w"), (18, 3, "w"), (17, 3, "s"),
        (5, 37, "w"), (6, 38, "w"), (7, 38, "w"),
        (18, 37, "w"), (17, 38, "w"), (16, 38, "w"),
    ])
    boost_b = paint_spans(boost_b, 39, [(5, 10, "w"), (14, 19, "w")])
    boost_b = paint_spans(boost_b, 40, [(6, 11, "w"), (13, 18, "w")])
    boost_b = paint_spans(boost_b, 41, [(7, 17, "s")])

    return {
        "cruise_a": cruise_a,
        "cruise_b": cruise_b,
        "boost_a": boost_a,
        "boost_b": boost_b,
    }


# ---------------------------------------------------------------------------
# Authentic 16x16 Seated Minish Cap Link Riders (native SP-7 from mc_link_sheet.4bpp)
# ---------------------------------------------------------------------------
def decode_mc_tile16(sheet: bytes, tile_row: int, tile_col: int) -> Grid:
    """Decode one 16x16 4BPP sprite block directly from Data/graphics/link/mc_link_sheet.4bpp."""
    grid = new_grid(16, 16, 0)
    for dy in range(2):
        for dx in range(2):
            off = ((tile_row + dy) * 16 + (tile_col + dx)) * 32
            for y in range(8):
                p0 = sheet[off + y * 2]
                p1 = sheet[off + y * 2 + 1]
                p2 = sheet[off + 16 + y * 2]
                p3 = sheet[off + 16 + y * 2 + 1]
                for x in range(8):
                    b = 7 - x
                    grid[dy * 8 + y][dx * 8 + x] = (
                        ((p0 >> b) & 1)
                        | (((p1 >> b) & 1) << 1)
                        | (((p2 >> b) & 1) << 2)
                        | (((p3 >> b) & 1) << 3)
                    )
    return grid


def overlay_grid(dst: Grid, src: Grid, ox: int, oy: int, src_y0: int = 0, src_y1: int | None = None) -> None:
    dh, dw = len(dst), len(dst[0])
    sh, sw = len(src), len(src[0])
    y1 = sh if src_y1 is None else min(sh, src_y1)
    for sy in range(src_y0, y1):
        dy = oy + (sy - src_y0)
        if not (0 <= dy < dh):
            continue
        for sx in range(sw):
            v = src[sy][sx]
            if v == 0:
                continue
            dx = ox + sx
            if 0 <= dx < dw:
                dst[dy][dx] = v


def build_mc_riders(mc_sheet_path: Path) -> dict[str, Grid]:
    """Assemble authentic 16x16 seated Minish Cap Link riders directly from mc_link_sheet.4bpp."""
    sheet = mc_sheet_path.read_bytes()
    assert len(sheet) >= 8 * 16 * 32, f"mc_link_sheet.4bpp unexpectedly short ({len(sheet)} B)"

    side_head = decode_mc_tile16(sheet, 0, 0)
    side_body = decode_mc_tile16(sheet, 2, 0)
    side = new_grid(16, 16, 0)
    overlay_grid(side, side_body, ox=1, oy=9, src_y0=3, src_y1=11)
    overlay_grid(side, side_head, ox=0, oy=0, src_y0=1, src_y1=13)

    down_head = decode_mc_tile16(sheet, 0, 2)
    down_body = decode_mc_tile16(sheet, 2, 6)
    down = new_grid(16, 16, 0)
    overlay_grid(down, down_body, ox=0, oy=11, src_y0=5, src_y1=10)
    overlay_grid(down, down_head, ox=0, oy=0, src_y0=1, src_y1=15)

    up_head = decode_mc_tile16(sheet, 0, 4)
    up_body = decode_mc_tile16(sheet, 4, 2)
    up = new_grid(16, 16, 0)
    overlay_grid(up, up_body, ox=0, oy=11, src_y0=6, src_y1=11)
    overlay_grid(up, up_head, ox=0, oy=0, src_y0=1, src_y1=16)

    return {"down": down, "up": up, "side": side}


# ---------------------------------------------------------------------------
# Always-Hoisted Wind Waker Sail Art (24 x 32 -> 2x16x16 + 1x8x16 = 320 B!)
#
# Narrow 8x16 piece sits at x=16..23, y=8..23 (or mirrored x=0..7, y=8..23 for Up),
# so rows 0..7 and 24..31 MUST be empty in columns 16..23!
#
# Features the iconic Wind Waker emerald-teal ocean-swirl vortex crest (clean
# curled spiral!), luminous white sailcloth with cool silver curvature shading,
# crimson corner lashings, and golden bottom boom on a sturdy emerald-teal mast.
#
# Cruise vs Boost distinction:
#   - Cruise (frames 0..5): Upright mast, sleek trimmer hoisted sail (~14px belly),
#     gentle 2-frame calm-breeze flutter.
#   - Boost  (frames 6..11): Full wind-filled billowing forward-leaning sail
#     (~21px wide taut convex curve + 1px wind-bent upper mast + lively 8f gust!).
# ---------------------------------------------------------------------------

# --- SIDE SAIL: CRUISE (upright mast, smooth billowy Wind Waker sail, crisp spiral!) ---
SAIL_SIDE_CRUISE_A = [
    # 0         1         2
    # 012345678901234567890123
    "........................",  # 00
    "...kkk..................",  # 01 masthead finial
    "..ktttk.................",  # 02 emerald-teal mast top
    "..krttkk................",  # 03 crimson top ring
    "..kttwwwkk..............",  # 04 smooth convex top leech
    "..kttwwwwwwkk...........",  # 05
    "..kttwwwwwwwwkk.........",  # 06 (x<=15! smooth transition into row 7)
    "..kttswwwwwwwwwwk.......",  # 07 butter-smooth curve (no stair-step!)
    "..kttswwwwwwwwwwwk......",  # 08
    "..kttswwwttttwwwwsk.....",  # 09 crisp Wind Waker spiral crest!
    "..kttswwttwwttwwwsk.....",  # 10
    "..kttswttwwwwttwwsk.....",  # 11
    "..kttswttwttwttwwsk.....",  # 12 clean inner curl
    "..kttswttwtwwwtwwsk.....",  # 13
    "..kttswwttwwwwwwssk.....",  # 14
    "..kttswwwtttttwwssk.....",  # 15 clean sweeping outer swirl
    "..kttswwwwwwwwwssk......",  # 16
    "..kttsswwwwwwwssk.......",  # 17
    "..kttssswwwwwssk........",  # 18
    "..kttsssssssssk.........",  # 19
    "..krrsssssssrrk.........",  # 20 crimson corner ties
    "..kgggggggggggk.........",  # 21 crisp golden boom
    "..kggggggggggkk.........",  # 22
    "..kttkkkkkkkkk..........",  # 23 mast collar
    "..kttk..................",  # 24 mast stepping cleanly into deck!
    "..kttk..................",  # 25
    "..kttk..................",  # 26
    "..kttk..................",  # 27
    "..kttk..................",  # 28
    "..kttk..................",  # 29
    "..kttk..................",  # 30
    "..kttk..................",  # 31 (tucks cleanly behind near gunwale!)
]

SAIL_SIDE_CRUISE_B = [
    "........................",  # 00
    "...kkk..................",  # 01
    "..ktttk.................",  # 02
    "..krttkk................",  # 03
    "..kttwwwwkk.............",  # 04 gentle +1px calm-breeze flutter
    "..kttwwwwwwwkk..........",  # 05
    "..kttwwwwwwwwwk.........",  # 06 (x<=15)
    "..kttswwwwwwwwwwwk......",  # 07
    "..kttswwwwwwwwwwwwk.....",  # 08
    "..kttswwwwttttwwwwsk....",  # 09
    "..kttswwwttwwttwwwsk....",  # 10
    "..kttswwttwwwwttwwsk....",  # 11
    "..kttswwttwttwttwwsk....",  # 12
    "..kttswwttwtwwwtwwsk....",  # 13
    "..kttswwwttwwwwwwssk....",  # 14
    "..kttswwwwtttttwwssk....",  # 15
    "..kttswwwwwwwwwwssk.....",  # 16
    "..kttsswwwwwwwwssk......",  # 17
    "..kttssswwwwwwssk.......",  # 18
    "..kttssssssssssk........",  # 19
    "..krrssssssssrrk........",  # 20
    "..kggggggggggggk........",  # 21
    "..kgggggggggggkk........",  # 22
    "..kttkkkkkkkkk..........",  # 23
    "..kttk..................",  # 24
    "..kttk..................",  # 25
    "..kttk..................",  # 26
    "..kttk..................",  # 27
    "..kttk..................",  # 28
    "..kttk..................",  # 29
    "..kttk..................",  # 30
    "..kttk..................",  # 31
]

# --- SIDE SAIL: BOOST (full wind-filled billowing forward-leaning Wind Waker sail!) ---
SAIL_SIDE_BOOST_A = [
    # 0         1         2
    # 012345678901234567890123
    "....kkk.................",  # 00 +1px forward wind-bent masthead!
    "...ktttk................",  # 01
    "...krttkk...............",  # 02 crimson ring + sweeping top spar
    "...kttwwwwkk............",  # 03
    "...kttwwwwwwkk..........",  # 04
    "...kttwwwwwwwwkk........",  # 05 (x<=15)
    "..kttwwwwwwwwwwk........",  # 06 (x<=15! butter-smooth parabolic arc!)
    "..kttswwwwwwwwwwwwk.....",  # 07
    "..kttswwwwwwwwwwwwwwk...",  # 08 full wind-filled billow!
    "..kttswwwwtttttwwwwwwk..",  # 09 razor-clean Wind Waker spiral!
    "..kttswwwttwwwttwwwwsk..",  # 10
    "..kttswwttwwwwwttwwwsk..",  # 11 taut sunlit white belly!
    "..kttswwttwwttwttwwwsk..",  # 12 crisp inner swirl curl!
    "..kttswwttwwtwwwtwwwsk..",  # 13
    "..kttswwwttwwwwwwwwssk..",  # 14
    "..kttswwwwttttttwwwssk..",  # 15 clean sweeping tail!
    "..kttswwwwwwwwwwwwssk...",  # 16
    "..kttsswwwwwwwwwwssk....",  # 17 deep luminous billow curve
    "..kttssswwwwwwwwssk.....",  # 18
    "..kttssssssssssssk......",  # 19
    "..krrssssssssssrrk......",  # 20 crimson corner lashings
    "..kggggggggggggggk......",  # 21 taut extended golden boom
    "..kgggggggggggggkk......",  # 22 (narrow band ends cleanly here!)
    "..kttkkkkkkkkkk.........",  # 23 (x<=15! mast collar)
    "..kttk..................",  # 24
    "..kttk..................",  # 25
    "..kttk..................",  # 26
    "..kttk..................",  # 27
    "..kttk..................",  # 28
    "..kttk..................",  # 29
    "..kttk..................",  # 30
    "..kttk..................",  # 31
]

SAIL_SIDE_BOOST_B = [
    "....kkk.................",  # 00
    "...ktttk................",  # 01
    "...krttkkk..............",  # 02 +1px dynamic gale gust surge!
    "...kttwwwwwkk...........",  # 03
    "...kttwwwwwwwkk.........",  # 04
    "...kttwwwwwwwwwk........",  # 05 (x<=15)
    "..kttwwwwwwwwwwk........",  # 06 (x<=15)
    "..kttswwwwwwwwwwwwwk....",  # 07
    "..kttswwwwwwwwwwwwwwwk..",  # 08
    "..kttswwwwwtttttwwwwwwk.",  # 09
    "..kttswwwwttwwwttwwwwsk.",  # 10
    "..kttswwwttwwwwwttwwwsk.",  # 11
    "..kttswwwttwwttwttwwwsk.",  # 12
    "..kttswwwttwwtwwwtwwwsk.",  # 13
    "..kttswwwwttwwwwwwwwssk.",  # 14
    "..kttswwwwwttttttwwwssk.",  # 15
    "..kttswwwwwwwwwwwwwssk..",  # 16
    "..kttsswwwwwwwwwwwssk...",  # 17
    "..kttssswwwwwwwwwssk....",  # 18
    "..kttsssssssssssssk.....",  # 19
    "..krrsssssssssssrrk.....",  # 20
    "..kgggggggggggggggk.....",  # 21
    "..kggggggggggggggkk.....",  # 22
    "..kttkkkkkkkkkk.........",  # 23 (x<=15)
    "..kttk..................",  # 24
    "..kttk..................",  # 25
    "..kttk..................",  # 26
    "..kttk..................",  # 27
    "..kttk..................",  # 28
    "..kttk..................",  # 29
    "..kttk..................",  # 30
    "..kttk..................",  # 31
]

# --- DOWN SAIL (starboard-billowing Wind Waker sail; mast terminates at row 27 -> y=19 so BOTH right horn & mane stay 100% clear!) ---
def _down_sail_from_side(rows: list[str], ring_row: int) -> list[str]:
    out = list(rows[:26]) + [
        "..kggk..................",
        "..kkkk..................",
        "........................",
        "........................",
        "........................",
        "........................",
    ]
    out[ring_row] = out[ring_row].replace("krtt", "kttr", 1)
    return out


def _up_sail_from_side(rows: list[str], ring_row: int) -> list[str]:
    out = list(rows[:-2]) + ["..kggk..................", "..kkkk.................."]
    out[ring_row] = out[ring_row].replace("krtt", "kttr", 1)
    return [row[::-1] for row in out]


SAIL_DOWN_CRUISE_A = _down_sail_from_side(SAIL_SIDE_CRUISE_A, 3)
SAIL_DOWN_CRUISE_B = _down_sail_from_side(SAIL_SIDE_CRUISE_B, 3)
SAIL_DOWN_BOOST_A  = _down_sail_from_side(SAIL_SIDE_BOOST_A, 2)
SAIL_DOWN_BOOST_B  = _down_sail_from_side(SAIL_SIDE_BOOST_B, 2)

SAIL_UP_CRUISE_A = _up_sail_from_side(SAIL_SIDE_CRUISE_A, 3)
SAIL_UP_CRUISE_B = _up_sail_from_side(SAIL_SIDE_CRUISE_B, 3)
SAIL_UP_BOOST_A  = _up_sail_from_side(SAIL_SIDE_BOOST_A, 2)
SAIL_UP_BOOST_B  = _up_sail_from_side(SAIL_SIDE_BOOST_B, 2)


# ---------------------------------------------------------------------------
# SNES 4BPP tile encoding (exact same row-major DMA layout as Epona!)
# ---------------------------------------------------------------------------
def encode_tile8(grid: Grid, tx: int, ty: int) -> bytes:
    """Encode an 8x8 tile at (tx, ty) into 32-byte SNES 4BPP planar format."""
    h, w = len(grid), len(grid[0])
    bp01 = bytearray(16)
    bp23 = bytearray(16)
    for row in range(8):
        b0 = b1 = b2 = b3 = 0
        yy = ty + row
        for col in range(8):
            xx = tx + col
            px = grid[yy][xx] if (0 <= yy < h and 0 <= xx < w) else 0
            bit = 7 - col
            if px & 1:
                b0 |= 1 << bit
            if px & 2:
                b1 |= 1 << bit
            if px & 4:
                b2 |= 1 << bit
            if px & 8:
                b3 |= 1 << bit
        bp01[row * 2] = b0
        bp01[row * 2 + 1] = b1
        bp23[row * 2] = b2
        bp23[row * 2 + 1] = b3
    return bytes(bp01 + bp23)


def encode_group0_4x16(grid: Grid, pieces: Sequence[tuple[int, int]]) -> bytes:
    """Encode 4 x 16x16 pieces into 512 bytes: 256B top row (8 tiles) + 256B bot row (8 tiles)."""
    assert len(pieces) == 4
    top = bytearray()
    bot = bytearray()
    for px, py in pieces:
        top += encode_tile8(grid, px, py)
        top += encode_tile8(grid, px + 8, py)
        bot += encode_tile8(grid, px, py + 8)
        bot += encode_tile8(grid, px + 8, py + 8)
    assert len(top) == 256 and len(bot) == 256
    return bytes(top + bot)


def encode_16x16(grid: Grid, px: int, py: int) -> bytes:
    """Encode 1 x 16x16 piece into 128 bytes: 64B top row + 64B bot row."""
    top = encode_tile8(grid, px, py) + encode_tile8(grid, px + 8, py)
    bot = encode_tile8(grid, px, py + 8) + encode_tile8(grid, px + 8, py + 8)
    return top + bot


def encode_narrow_8x16(grid: Grid, px: int, py: int) -> bytes:
    """Encode 1 x 8x16 narrow piece into 64 bytes: 32B top ($40A0) + 32B bot ($41A0)."""
    return encode_tile8(grid, px, py) + encode_tile8(grid, px, py + 8)


def decode_tile8(raw: bytes, offset: int) -> Grid:
    """Decode one 32-byte SNES 4BPP planar 8x8 tile into an 8x8 index grid."""
    grid = new_grid(8, 8, 0)
    for row in range(8):
        p0 = raw[offset + row * 2]
        p1 = raw[offset + row * 2 + 1]
        p2 = raw[offset + 16 + row * 2]
        p3 = raw[offset + 16 + row * 2 + 1]
        for col in range(8):
            bit = 7 - col
            grid[row][col] = (
                ((p0 >> bit) & 1)
                | (((p1 >> bit) & 1) << 1)
                | (((p2 >> bit) & 1) << 2)
                | (((p3 >> bit) & 1) << 3)
            )
    return grid


# ---------------------------------------------------------------------------
# Yaze-Editable 128x256 4BPP Sheet & Indexed 128x264 PNG Round-Trip Codecs
# ---------------------------------------------------------------------------
def build_builtin_art() -> tuple[dict[str, dict[str, Grid]], dict[str, Grid]]:
    """Build the locked V3.13 reference art grids from the built-in definitions."""
    hulls = {
        "side": build_side_hulls(),
        "down": build_down_hulls(),
        "up":   build_up_hulls(),
    }
    sails = {
        "side_cruise_a": parse_art(SAIL_SIDE_CRUISE_A, 24, 32),
        "side_cruise_b": parse_art(SAIL_SIDE_CRUISE_B, 24, 32),
        "side_boost_a":  parse_art(SAIL_SIDE_BOOST_A,  24, 32),
        "side_boost_b":  parse_art(SAIL_SIDE_BOOST_B,  24, 32),
        "down_cruise_a": parse_art(SAIL_DOWN_CRUISE_A, 24, 32),
        "down_cruise_b": parse_art(SAIL_DOWN_CRUISE_B, 24, 32),
        "down_boost_a":  parse_art(SAIL_DOWN_BOOST_A,  24, 32),
        "down_boost_b":  parse_art(SAIL_DOWN_BOOST_B,  24, 32),
        "up_cruise_a":   parse_art(SAIL_UP_CRUISE_A,   24, 32),
        "up_cruise_b":   parse_art(SAIL_UP_CRUISE_B,   24, 32),
        "up_boost_a":    parse_art(SAIL_UP_BOOST_A,    24, 32),
        "up_boost_b":    parse_art(SAIL_UP_BOOST_B,    24, 32),
    }
    return hulls, sails


def compose_editable_grid(
    hulls: dict[str, dict[str, Grid]],
    sails: dict[str, Grid],
) -> Grid:
    """Assemble all 12 hulls + 12 sails into the canonical 128x256 editable pixel grid."""
    canvas = new_grid(EDITABLE_W, EDITABLE_H, 0)
    for group, dkey, variant, sx, sy, sw, sh in EDITABLE_SLOTS:
        src = hulls[dkey][variant] if group == "hull" else sails[f"{dkey}_{variant}"]
        assert len(src) == sh and len(src[0]) == sw, (
            f"Slot {group}:{dkey}_{variant} size mismatch: expected {sw}x{sh}, got {len(src[0])}x{len(src)}"
        )
        blit(canvas, src, sx, sy, transparent=-1)
    return canvas


def split_editable_grid(sheet_grid: Grid) -> tuple[dict[str, dict[str, Grid]], dict[str, Grid]]:
    """Extract and validate all 12 hulls + 12 sails from a 128x256 editable pixel grid."""
    if len(sheet_grid) != EDITABLE_H or any(len(r) != EDITABLE_W for r in sheet_grid):
        raise ValueError(
            f"Editable KORL sheet must be {EDITABLE_W}x{EDITABLE_H}, "
            f"got {len(sheet_grid[0]) if sheet_grid else 0}x{len(sheet_grid)}"
        )

    # Track occupied slot bounds so stray gutter pixels are caught immediately instead of silently dropped.
    in_slot = [[False] * EDITABLE_W for _ in range(EDITABLE_H)]
    hulls: dict[str, dict[str, Grid]] = {"side": {}, "down": {}, "up": {}}
    sails: dict[str, Grid] = {}

    for group, dkey, variant, sx, sy, sw, sh in EDITABLE_SLOTS:
        sub = new_grid(sw, sh, 0)
        for dy in range(sh):
            for dx in range(sw):
                in_slot[sy + dy][sx + dx] = True
                v = sheet_grid[sy + dy][sx + dx]
                if v != 0 and not (9 <= v <= 15):
                    raise ValueError(
                        f"Invalid SP-3 palette index {v} in {group} '{dkey}_{variant}' at "
                        f"local ({dx},{dy}) / sheet ({sx + dx},{sy + dy}); KORL must use 0 (transparent) or 9..15."
                    )
                sub[dy][dx] = v
        if group == "hull":
            hulls[dkey][variant] = sub
        else:
            sails[f"{dkey}_{variant}"] = sub

    for y in range(EDITABLE_H):
        for x in range(EDITABLE_W):
            if not in_slot[y][x] and sheet_grid[y][x] != 0:
                raise ValueError(
                    f"Non-zero pixel (index {sheet_grid[y][x]}) outside editable KORL sprite boxes "
                    f"at sheet ({x},{y}). Keep margins/gutters transparent (index 0)."
                )
    return hulls, sails


def encode_yaze_4bpp(sheet_grid: Grid) -> bytes:
    """Encode 128x256 grid into 16,384 B row-major 8x8 SNES 4BPP tiles (8 x 2048 B Yaze pages)."""
    if len(sheet_grid) != EDITABLE_H or len(sheet_grid[0]) != EDITABLE_W:
        raise ValueError(f"Expected {EDITABLE_W}x{EDITABLE_H} grid for Yaze 4BPP export")
    out = bytearray()
    for ty in range(0, EDITABLE_H, 8):
        for tx in range(0, EDITABLE_W, 8):
            out += encode_tile8(sheet_grid, tx, ty)
    assert len(out) == EDITABLE_4BPP_BYTES
    return bytes(out)


def decode_yaze_4bpp(raw: bytes) -> Grid:
    """Decode a 16,384-byte (128x256) Yaze SNES 4BPP .bin sheet into a 128x256 pixel index grid."""
    if len(raw) != EDITABLE_4BPP_BYTES:
        raise ValueError(
            f"Expected {EDITABLE_4BPP_BYTES} B (128x256 = 8 x 2048 B Yaze 4BPP pages), got {len(raw)} B"
        )
    grid = new_grid(EDITABLE_W, EDITABLE_H, 0)
    tile_idx = 0
    for ty in range(0, EDITABLE_H, 8):
        for tx in range(0, EDITABLE_W, 8):
            tile = decode_tile8(raw, tile_idx * 32)
            blit(grid, tile, tx, ty, transparent=-1)
            tile_idx += 1
    return grid


def full_palette_rgb_list(sp3_rgb: dict[int, tuple[int, int, int]] = KORL_SP3_RGB) -> list[tuple[int, int, int]]:
    return [SP3_UNUSED_RGB[i] for i in range(9)] + [sp3_rgb[i] for i in range(9, 16)]


def encode_editable_png_image(
    sheet_grid: Grid,
    *,
    sp3_rgb: dict[int, tuple[int, int, int]] = KORL_SP3_RGB,
    include_strip: bool = True,
) -> Image.Image:
    """Build deterministic indexed-16 PIL Image (128x264 with Yaze 8px palette strip, or 128x256)."""
    if len(sheet_grid) != EDITABLE_H or len(sheet_grid[0]) != EDITABLE_W:
        raise ValueError(f"Expected {EDITABLE_W}x{EDITABLE_H} grid for editable PNG export")
    total_h = EDITABLE_H + (EDITABLE_STRIP_H if include_strip else 0)
    im = Image.new("P", (EDITABLE_W, total_h), 0)
    pal_rgb = full_palette_rgb_list(sp3_rgb)
    flat_pal: list[int] = []
    for r, g, b in pal_rgb:
        flat_pal.extend((r, g, b))
    flat_pal.extend([0] * (768 - len(flat_pal)))
    im.putpalette(flat_pal)

    raw_px = bytearray(EDITABLE_W * total_h)
    for y in range(EDITABLE_H):
        row = sheet_grid[y]
        base = y * EDITABLE_W
        for x in range(EDITABLE_W):
            raw_px[base + x] = row[x]
    if include_strip:
        # 16 x (8x8) swatches left-to-right (swatch k = color index k), matching Yaze ImageImportPanel.
        for y in range(EDITABLE_H, EDITABLE_H + EDITABLE_STRIP_H):
            base = y * EDITABLE_W
            for k in range(16):
                for dx in range(8):
                    raw_px[base + k * 8 + dx] = k
    im.putdata(bytes(raw_px))
    im.info["transparency"] = 0
    return im


def save_editable_png(
    sheet_grid: Grid,
    out_path: Path,
    *,
    sp3_rgb: dict[int, tuple[int, int, int]] = KORL_SP3_RGB,
    include_strip: bool = True,
) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im = encode_editable_png_image(sheet_grid, sp3_rgb=sp3_rgb, include_strip=include_strip)
    im.save(out_path, format="PNG", transparency=0, optimize=False)


def _has_indexed_palette_strip(pixels: Sequence[int], w: int, h: int) -> bool:
    if w != EDITABLE_W or h != EDITABLE_H + EDITABLE_STRIP_H:
        return False
    for k in range(16):
        for y in range(EDITABLE_H, EDITABLE_H + EDITABLE_STRIP_H):
            base = y * w + k * 8
            for dx in range(8):
                if pixels[base + dx] != k:
                    return False
    return True


def decode_editable_png(
    png_path: Path,
    *,
    sp3_rgb: dict[int, tuple[int, int, int]] = KORL_SP3_RGB,
) -> tuple[Grid, dict[int, tuple[int, int, int]]]:
    """Decode an editable KORL PNG (indexed 128x264/128x256, OR RGB/RGBA + Yaze palette strip).

    Returns `(grid_128x256, extracted_sp3_rgb_9_to_15)`.
    """
    im = Image.open(png_path)
    w, h = im.size
    if w != EDITABLE_W or h not in (EDITABLE_H, EDITABLE_H + EDITABLE_STRIP_H):
        raise ValueError(
            f"Editable KORL PNG must be {EDITABLE_W}x{EDITABLE_H} or "
            f"{EDITABLE_W}x{EDITABLE_H + EDITABLE_STRIP_H}, got {w}x{h}: {png_path}"
        )

    if im.mode == "P":
        raw_pal = im.getpalette() or []
        extracted_sp3 = dict(sp3_rgb)
        if len(raw_pal) >= 16 * 3:
            for idx in range(9, 16):
                r, g, b = raw_pal[idx * 3 : idx * 3 + 3]
                extracted_sp3[idx] = bgr555_to_rgb(rgb_to_bgr555(r, g, b))
        px = list(im.tobytes())
        if h == EDITABLE_H + EDITABLE_STRIP_H:
            if not _has_indexed_palette_strip(px, w, h):
                raise ValueError(
                    f"128x264 indexed PNG is missing the bottom 8px 16-swatch palette strip (indices 0..15): {png_path}"
                )
        grid = [px[y * w : (y + 1) * w] for y in range(EDITABLE_H)]
        return grid, extracted_sp3

    # RGB / RGBA mode: support Yaze's 8px bottom palette strip OR exact SP-3 RGB lookup.
    rgba = im.convert("RGBA")
    px_raw = rgba.tobytes()
    px_rgba = [
        (px_raw[i], px_raw[i + 1], px_raw[i + 2], px_raw[i + 3])
        for i in range(0, len(px_raw), 4)
    ]
    extracted_sp3 = dict(sp3_rgb)
    rgb_to_index: dict[tuple[int, int, int], int] = {}

    if h == EDITABLE_H + EDITABLE_STRIP_H:
        # Read 16 x (8x8) uniform swatches from y = 256..263 (exact Yaze ImportPaletteStrip contract).
        for k in range(16):
            first = px_rgba[EDITABLE_H * w + k * 8]
            for y in range(EDITABLE_H, EDITABLE_H + EDITABLE_STRIP_H):
                for dx in range(8):
                    if px_rgba[y * w + k * 8 + dx] != first:
                        raise ValueError(
                            f"RGB PNG bottom palette strip swatch {k} (x={k*8}..{k*8+7}) is not uniform: {png_path}"
                        )
            r, g, b, a = first
            if a != 255 and not (k == 0 and a == 0):
                raise ValueError(f"Palette strip swatch {k} must be opaque (or swatch 0 transparent)")
            if k >= 9:
                extracted_sp3[k] = bgr555_to_rgb(rgb_to_bgr555(r, g, b))
            if a == 255:
                if (r, g, b) in rgb_to_index:
                    raise ValueError(
                        f"Duplicate opaque RGB #{r:02X}{g:02X}{b:02X} in palette strip swatches "
                        f"{rgb_to_index[(r, g, b)]} and {k}"
                    )
                rgb_to_index[(r, g, b)] = k
    else:
        for idx, rgb in enumerate(full_palette_rgb_list(sp3_rgb)):
            rgb_to_index[rgb] = idx

    grid = new_grid(EDITABLE_W, EDITABLE_H, 0)
    for y in range(EDITABLE_H):
        for x in range(EDITABLE_W):
            r, g, b, a = px_rgba[y * w + x]
            if a == 0:
                grid[y][x] = 0
                continue
            if a != 255:
                raise ValueError(
                    f"Semi-transparent pixel at ({x},{y}) alpha={a}; SNES sprites require opaque or alpha=0."
                )
            idx = rgb_to_index.get((r, g, b))
            if idx is None:
                raise ValueError(
                    f"Color #{r:02X}{g:02X}{b:02X} at ({x},{y}) is not in the KORL SP-3 palette "
                    f"(exact palette match required; no lossy remapping)."
                )
            grid[y][x] = idx
    return grid, extracted_sp3


def export_editable_bundle(
    hulls: dict[str, dict[str, Grid]],
    sails: dict[str, Grid],
    out_dir: Path,
    *,
    sp3_rgb: dict[int, tuple[int, int, int]] = KORL_SP3_RGB,
) -> tuple[Path, Path, Path]:
    """Write korl_editable_sheet.png, korl_yaze_4bpp.bin, and korl_yaze_palette.pal."""
    out_dir.mkdir(parents=True, exist_ok=True)
    sheet_grid = compose_editable_grid(hulls, sails)
    png_path = out_dir / OUT_EDITABLE_PNG.name
    bin_path = out_dir / OUT_YAZE_4BPP.name
    pal_path = out_dir / OUT_YAZE_PAL.name
    save_editable_png(sheet_grid, png_path, sp3_rgb=sp3_rgb, include_strip=True)
    bin_path.write_bytes(encode_yaze_4bpp(sheet_grid))
    pal_path.write_bytes(build_yaze_palette_bytes(sp3_rgb))
    return png_path, bin_path, pal_path


def verify_hull_coverage(name: str, grid: Grid, pieces: Sequence[tuple[int, int]]) -> None:
    """Assert 100% of non-zero hull pixels are covered by the 4 x 16x16 VRAM tiles."""
    h, w = len(grid), len(grid[0])
    covered = [[False] * w for _ in range(h)]
    for px, py in pieces:
        for y in range(py, min(h, py + 16)):
            for x in range(px, min(w, px + 16)):
                if 0 <= y < h and 0 <= x < w:
                    covered[y][x] = True
    for y in range(h):
        for x in range(w):
            if grid[y][x] != 0 and not covered[y][x]:
                boxes = ", ".join(f"[{px}..{px+15},{py}..{py+15}]" for px, py in pieces)
                raise AssertionError(
                    f"Hull '{name}' has pixel at ({x},{y}) (index {grid[y][x]}) outside its "
                    f"4 hardware 16x16 tile windows: {boxes}"
                )


# ---------------------------------------------------------------------------
# Master Sparse Asset Assembly (12 frames: 0..5 Cruise Sail, 6..11 Boost Sail)
# ---------------------------------------------------------------------------
def pack_korl_assets(
    hulls: dict[str, dict[str, Grid]],
    sails: dict[str, Grid],
    mc_sheet: Path = DEFAULT_MC_SHEET,
    sp3_rgb: dict[int, tuple[int, int, int]] = KORL_SP3_RGB,
) -> tuple[bytes, str, bytes, dict]:
    side_hulls = hulls["side"]
    down_hulls = hulls["down"]
    up_hulls = hulls["up"]
    riders = build_mc_riders(mc_sheet)

    # Exact 4 x 16x16 hull tiling (512 B VRAM & 512 B docked WRAM backup):
    #   Down/Up (24x42): 1+2+1 sleek tapered skiff
    #   Side    (56x28): Stern (0,12) + Midship (16,12) + Bow (32,12) + Dragon Figurehead (40,0)
    HULL_PIECES = {
        "down": [(4, 0), (0, 16), (8, 16), (4, 26)],
        "up":   [(4, 0), (0, 13), (8, 13), (4, 26)],
        "side": [(0, 12), (16, 12), (32, 12), (40, 0)],
    }
    HULL_DIMS = {
        "down": (24, 42),
        "up":   (24, 42),
        "side": (56, 28),
    }
    # Authentic Minish Cap Link 16x16 rider placement (Right-facing for side; H-flipped for Left)
    RIDER_POS = {
        "down": (4, 6),    # Centered in cockpit looking South cleanly above proud dragon prow & horns!
        "up":   (4, 13),   # Nudged 4px forward into midship cockpit facing North!
        "side": (10, 1),   # Raised 3px so Link's head & green tunic sit proudly above gunwale!
    }
    # Wind Waker Sail 24x32 placement relative to hull top-left:
    #   Side mast local x=3..5 -> world x=28..30 (center-forward deck, clear of Link & figurehead!)
    #   Down mast local x=3..5 -> world x=17..19 (anchored inside starboard gunwale y=18..19, 100% clear of right horn!)
    #   Up   mast local x=18..20 -> world x=5..7 (anchored inside port thwart behind Link's shoulder!)
    SAIL_NARROW_Y = {
        "down": 7,
        "up":   7,
        "side": 7,
    }
    SAIL_ANCHOR = {
        "down": (15, -8),
        "up":   (-14, -6),
        "side": (25, -14),
    }

    def sail_piece_coords(dir_key: str) -> tuple[tuple[int, int], tuple[int, int], tuple[int, int]]:
        ny = SAIL_NARROW_Y[dir_key]
        if dir_key == "up":
            return (8, 0), (8, 16), (0, ny)
        return (0, 0), (0, 16), (16, ny)

    # Validate SP-3 palette purity (0 or 9..15) AND 100% tile coverage on all hulls & sails
    for dkey, hdict in (("side", side_hulls), ("down", down_hulls), ("up", up_hulls)):
        for variant, g in hdict.items():
            for y, row in enumerate(g):
                for x, v in enumerate(row):
                    assert v == 0 or 9 <= v <= 15, f"{dkey}_{variant} ({x},{y}) invalid SP-3 idx {v}"
            verify_hull_coverage(f"{dkey}_{variant}", g, HULL_PIECES[dkey])

    for sname, sgrid in sails.items():
        dkey = sname.split("_")[0]
        for y, row in enumerate(sgrid):
            for x, v in enumerate(row):
                assert v == 0 or 9 <= v <= 15, f"sail_{sname} ({x},{y}) invalid SP-3 idx {v}"
        _, _, (nx, ny) = sail_piece_coords(dkey)
        for y in range(32):
            if ny <= y < ny + 16:
                continue
            for x in range(nx, nx + 8):
                assert sgrid[y][x] == 0, (
                    f"Sail '{sname}' has pixel at ({x},{y}) outside its narrow 8x16 band "
                    f"(x={nx}..{nx+7}, y={ny}..{ny+15})"
                )

    dictionary = bytearray()
    blob_offsets: dict[bytes, int] = {}

    def intern(blob: bytes) -> int:
        if blob not in blob_offsets:
            blob_offsets[blob] = len(dictionary)
            dictionary.extend(blob)
        return blob_offsets[blob]

    # Build the 12 mounted frames:
    #   0..5:  Cruise (Sail ALWAYS hoisted! Gentle calm-breeze flutter; hulls also used for Docked)
    #   6..11: Sail Boost (Full billowing Wind Waker sail + lively bow-wave/wake foam!)
    frame_specs = [
        ("down", down_hulls["cruise_a"], sails["down_cruise_a"],  0),  # 0: Down Cruise A
        ("down", down_hulls["cruise_b"], sails["down_cruise_b"], -1),  # 1: Down Cruise B
        ("up",   up_hulls["cruise_a"],   sails["up_cruise_a"],    0),  # 2: Up Cruise A
        ("up",   up_hulls["cruise_b"],   sails["up_cruise_b"],   -1),  # 3: Up Cruise B
        ("side", side_hulls["cruise_a"], sails["side_cruise_a"],  0),  # 4: Side Cruise A
        ("side", side_hulls["cruise_b"], sails["side_cruise_b"], -1),  # 5: Side Cruise B
        ("down", down_hulls["boost_a"],  sails["down_boost_a"],   0),  # 6: Down Boost A
        ("down", down_hulls["boost_b"],  sails["down_boost_b"],  -1),  # 7: Down Boost B
        ("up",   up_hulls["boost_a"],    sails["up_boost_a"],     0),  # 8: Up Boost A
        ("up",   up_hulls["boost_b"],    sails["up_boost_b"],    -1),  # 9: Up Boost B
        ("side", side_hulls["boost_a"],  sails["side_boost_a"],   0),  # 10: Side Boost A
        ("side", side_hulls["boost_b"],  sails["side_boost_b"],  -1),  # 11: Side Boost B
    ]

    frame_meta = []
    for dkey, hgrid, sgrid, bob_dy in frame_specs:
        hp = HULL_PIECES[dkey]
        hull_off = intern(encode_group0_4x16(hgrid, hp))
        rider_off = intern(encode_16x16(riders[dkey], 0, 0))
        sc0, sc1, scn = sail_piece_coords(dkey)
        sail0_off = intern(encode_16x16(sgrid, sc0[0], sc0[1]))
        sail1_off = intern(encode_16x16(sgrid, sc1[0], sc1[1]))
        sailn_off = intern(encode_narrow_8x16(sgrid, scn[0], scn[1]))
        sox, soy = SAIL_ANCHOR[dkey]
        sail_screen_coords = [
            (sox + sc0[0], soy + sc0[1] + bob_dy),
            (sox + sc1[0], soy + sc1[1] + bob_dy),
            (sox + scn[0], soy + scn[1] + bob_dy),
        ]
        w, h = HULL_DIMS[dkey]
        rx, ry = RIDER_POS[dkey]
        frame_meta.append({
            "dir": dkey,
            "width": w,
            "height": h,
            "has_sail": 1,
            "rider_x": rx,
            "rider_y": ry + bob_dy,
            "pieces": hp,
            "sail_coords": sail_screen_coords,
            "sail_anchor": (sox, soy + bob_dy),
            "ptrs": (hull_off, rider_off, sail0_off, sail1_off, sailn_off),
            "hull_grid": hgrid,
            "rider_grid": riders[dkey],
            "sail_grid": sgrid,
            "bob_dy": bob_dy,
        })

    assert len(dictionary) <= MAX_DICTIONARY_BYTES, (
        f"Sparse 4BPP dictionary ({len(dictionary)} B) exceeded Bank $60 budget ({MAX_DICTIONARY_BYTES} B)"
    )

    # Verify VBlank DMA budget across ALL 12 x 12 transitions (<= 960 B!)
    # (KORL_NmiUpload checks Sail0 + Sail1 + SailNarrow pointers before skipping Sail DMA.)
    max_dma = 0
    for old_f in [None, *range(len(frame_meta))]:
        for fm in frame_meta:
            dma = 0
            old_ptrs = frame_meta[old_f]["ptrs"] if old_f is not None else (-1, -1, -1, -1, -1)
            old_sail = frame_meta[old_f]["has_sail"] if old_f is not None else 0
            if fm["ptrs"][0] != old_ptrs[0]:
                dma += 512
            if fm["ptrs"][1] != old_ptrs[1]:
                dma += 128
            if fm["has_sail"] and (
                not old_sail
                or fm["ptrs"][2] != old_ptrs[2]
                or fm["ptrs"][3] != old_ptrs[3]
                or fm["ptrs"][4] != old_ptrs[4]
            ):
                dma += 320
            if dma > max_dma:
                max_dma = dma
    assert max_dma <= 960, f"Worst-case NMI DMA {max_dma}B exceeded 960B budget!"

    def s8(v: int) -> str:
        return f"${v & 0xFF:02X}"

    lines = [
        "; Generated by Scripts/Generate/build_korl_art.py — DO NOT HAND-EDIT.",
        f"!KORL_FrameCount      = {len(frame_meta)}",
        f"!KORL_DictionaryBytes = {len(dictionary)}",
        f"!KORL_MaxDmaBytes     = {max_dma}",
        "",
        "KORL_Frame_Width:",
        "  db " + ",".join(s8(m["width"]) for m in frame_meta),
        "KORL_Frame_Height:",
        "  db " + ",".join(s8(m["height"]) for m in frame_meta),
        "KORL_Frame_HasSail:",
        "  db " + ",".join(s8(m["has_sail"]) for m in frame_meta),
        "KORL_Rider_X:",
        "  db " + ",".join(s8(m["rider_x"]) for m in frame_meta),
        "KORL_Rider_Y:",
        "  db " + ",".join(s8(m["rider_y"]) for m in frame_meta),
        "; 4 hull pieces per frame (frame * 4 + piece 0..3):",
        "KORL_Piece_X:",
        "  db " + ",".join(s8(px) for m in frame_meta for px, _ in m["pieces"]),
        "KORL_Piece_Y:",
        "  db " + ",".join(s8(py) for m in frame_meta for _, py in m["pieces"]),
        "; 3 sail pieces per frame (frame * 4 + idx 0..2; idx 3 pad for ASL #2 indexing):",
        "KORL_Sail_X:",
        "  db " + ",".join(
            s8(v) for m in frame_meta for v in (
                m["sail_coords"][0][0], m["sail_coords"][1][0], m["sail_coords"][2][0], 0
            )
        ),
        "KORL_Sail_Y:",
        "  db " + ",".join(
            s8(v) for m in frame_meta for v in (
                m["sail_coords"][0][1], m["sail_coords"][1][1], m["sail_coords"][2][1], 0
            )
        ),
        "; 10 bytes per frame: Hull(512B), Rider(128B), Sail0(128B), Sail1(128B), SailNarrow(64B)",
        "KORL_Frame_GroupPointers:",
    ]
    for idx, m in enumerate(frame_meta):
        p0, p1, p2, p3, p4 = m["ptrs"]
        lines.append(
            f"  dw KORL_Graphics+${p0:04X},KORL_Graphics+${p1:04X},"
            f"KORL_Graphics+${p2:04X},KORL_Graphics+${p3:04X},KORL_Graphics+${p4:04X} ; frame {idx}"
        )
    asm_text = "\n".join(lines) + "\n"
    pal_bytes = build_palette_bytes(sp3_rgb)
    return bytes(dictionary), asm_text, pal_bytes, {
        "frames": frame_meta,
        "max_dma": max_dma,
        "hulls": hulls,
        "sails": sails,
        "sp3_rgb": sp3_rgb,
    }


def build_all(
    source_png: Path | None = None,
    mc_sheet: Path = DEFAULT_MC_SHEET,
    *,
    from_png: Path | None = None,
    from_yaze_4bpp: Path | None = None,
    from_builtin: bool = False,
    palette_path: Path | None = None,
    out_dir: Path = OUT_DIR,
) -> tuple[bytes, str, bytes, dict]:
    _ = source_png  # Kept for legacy CLI compatibility; use --from-png / --from-yaze-4bpp
    default_pal_file = out_dir / OUT_PAL.name
    if palette_path is not None:
        sp3_rgb = load_palette_file(palette_path)
    elif default_pal_file.is_file() and not from_builtin:
        sp3_rgb = load_palette_file(default_pal_file)
    else:
        sp3_rgb = dict(KORL_SP3_RGB)

    canonical_png = out_dir / OUT_EDITABLE_PNG.name
    if from_yaze_4bpp is not None:
        sheet_grid = decode_yaze_4bpp(from_yaze_4bpp.read_bytes())
        hulls, sails = split_editable_grid(sheet_grid)
    elif from_png is not None:
        sheet_grid, extracted_sp3 = decode_editable_png(from_png, sp3_rgb=sp3_rgb)
        if palette_path is None:
            sp3_rgb = extracted_sp3
        hulls, sails = split_editable_grid(sheet_grid)
    elif not from_builtin and canonical_png.is_file():
        sheet_grid, extracted_sp3 = decode_editable_png(canonical_png, sp3_rgb=sp3_rgb)
        if palette_path is None:
            sp3_rgb = extracted_sp3
        hulls, sails = split_editable_grid(sheet_grid)
    else:
        hulls, sails = build_builtin_art()

    return pack_korl_assets(hulls, sails, mc_sheet=mc_sheet, sp3_rgb=sp3_rgb)


def render_korl_cell(
    m: dict,
    *,
    cw: int = 96,
    ch: int = 84,
    hflip: bool = False,
    link_pal: dict[int, tuple[int, int, int]] = LINK_SP7_GREEN_RGB,
    sp3_rgb: dict[int, tuple[int, int, int]] = KORL_SP3_RGB,
    docked: bool = False,
) -> Image.Image:
    """Render one KORL frame at 1x SNES resolution over Lyra Sea blue + ripple lines."""
    ocean = (32, 96, 176, 255)
    canvas = Image.new("RGBA", (cw, ch), ocean)
    for wy in range(10, ch, 14):
        for wx in range((wy * 5) % 18, cw, 22):
            for dx in range(5):
                if wx + dx < cw:
                    canvas.putpixel((wx + dx, wy), (56, 128, 208, 255))

    bx = (cw - m["width"]) // 2
    by = ch - m["height"] - 14

    def paint_grid(g: Grid, ox: int, oy: int, pal: dict[int, tuple[int, int, int]], flip: bool):
        gh, gw = len(g), len(g[0])
        for y in range(gh):
            for x in range(gw):
                v = g[y][x]
                if v == 0:
                    continue
                px = (gw - 1 - x) if flip else x
                tx, ty = ox + px, oy + y
                if 0 <= tx < cw and 0 <= ty < ch:
                    r, gg, b = pal[v]
                    canvas.putpixel((tx, ty), (r, gg, b, 255))

    def mirror_x(local_x: int, piece_w: int) -> int:
        return (m["width"] - piece_w - local_x) if hflip else local_x

    if docked:
        paint_grid(m["hull_grid"], bx, by, sp3_rgb, hflip)
        return canvas

    rx = bx + mirror_x(m["rider_x"], 16)
    ry = by + m["rider_y"]
    sx = bx + mirror_x(m["sail_anchor"][0], 24)
    sy = by + m["sail_anchor"][1]

    # Exact painter's order (back -> front) matching SNES OAM priority in KORL_DrawPlayerOam_Long:
    #   - Side: Rider (back) -> Sail (mid) -> Hull (front: near gunwale wraps Link & mast base!)
    #   - Down: Hull (back) -> Rider (mid) -> Sail (front)
    #   - Up:   Hull (back) -> Sail (mid) -> Rider (front: aft Link sits in front of forward mast!)
    if m["dir"] == "side":
        paint_grid(m["rider_grid"], rx, ry, link_pal, hflip)
        if m["sail_grid"] is not None:
            paint_grid(m["sail_grid"], sx, sy, sp3_rgb, hflip)
        paint_grid(m["hull_grid"], bx, by, sp3_rgb, hflip)
    elif m["dir"] == "up":
        paint_grid(m["hull_grid"], bx, by, sp3_rgb, hflip)
        if m["sail_grid"] is not None:
            paint_grid(m["sail_grid"], sx, sy, sp3_rgb, hflip)
        paint_grid(m["rider_grid"], rx, ry, link_pal, hflip)
    else:
        paint_grid(m["hull_grid"], bx, by, sp3_rgb, hflip)
        paint_grid(m["rider_grid"], rx, ry, link_pal, hflip)
        if m["sail_grid"] is not None:
            paint_grid(m["sail_grid"], sx, sy, sp3_rgb, hflip)

    return canvas


def render_preview(meta: dict, out_path: Path) -> None:
    """Render all 12 frames + Left H-flip + Docked + Blue/Red Mail over Lyra Sea blue."""
    frames = meta["frames"]
    sp3_rgb = meta.get("sp3_rgb", KORL_SP3_RGB)
    cw, ch = 96, 84
    scale = 3
    panels = [
        ("0: Down Cruise A (Sail!)", 0, False, LINK_SP7_GREEN_RGB, False),
        ("1: Down Cruise B (Sail!)", 1, False, LINK_SP7_GREEN_RGB, False),
        ("2: Up Cruise A (Sail!)",   2, False, LINK_SP7_GREEN_RGB, False),
        ("3: Up Cruise B (Sail!)",   3, False, LINK_SP7_GREEN_RGB, False),
        ("4: Right Cruise A",        4, False, LINK_SP7_GREEN_RGB, False),
        ("5: Left Cruise A (HFlip)", 4, True,  LINK_SP7_GREEN_RGB, False),
        ("6: Right Cruise B (Blue)", 5, False, LINK_SP7_BLUE_RGB,  False),
        ("7: Docked Empty Side",     4, False, LINK_SP7_GREEN_RGB, True),
        ("8: Down Boost A",          6, False, LINK_SP7_GREEN_RGB, False),
        ("9: Down Boost B",          7, False, LINK_SP7_GREEN_RGB, False),
        ("10: Up Boost A",           8, False, LINK_SP7_GREEN_RGB, False),
        ("11: Up Boost B",           9, False, LINK_SP7_GREEN_RGB, False),
        ("12: Right Boost A",       10, False, LINK_SP7_GREEN_RGB, False),
        ("13: Left Boost A (HFlip)",10, True,  LINK_SP7_GREEN_RGB, False),
        ("14: Right Boost B (Blue)",11, False, LINK_SP7_BLUE_RGB,  False),
        ("15: Left Boost B (Red)",  11, True,  LINK_SP7_RED_RGB,   False),
    ]
    out = Image.new("RGBA", (4 * cw * scale, 4 * ch * scale), (20, 40, 72, 255))
    draw = ImageDraw.Draw(out)

    for idx, (label, fidx, hflip, link_pal, docked) in enumerate(panels):
        canvas = render_korl_cell(
            frames[fidx], cw=cw, ch=ch, hflip=hflip, link_pal=link_pal, sp3_rgb=sp3_rgb, docked=docked
        )
        r_idx, c_idx = divmod(idx, 4)
        scaled = canvas.resize((cw * scale, ch * scale), Image.NEAREST)
        x0, y0 = c_idx * cw * scale, r_idx * ch * scale
        out.paste(scaled, (x0, y0))
        draw.rectangle([x0, y0, x0 + cw * scale - 1, y0 + 18], fill=(12, 24, 48, 220))
        draw.text((x0 + 6, y0 + 3), label, fill=(248, 248, 248, 255))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out.save(out_path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--source", type=Path, default=None, help="Unused (kept for legacy CLI compatibility)")
    ap.add_argument("--mc-sheet", type=Path, default=DEFAULT_MC_SHEET, help="Source mc_link_sheet.4bpp")
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR, help="Output directory (default: Data/graphics/mounts)")
    ap.add_argument("--export-editable", action="store_true", help="Export korl_editable_sheet.png, korl_yaze_4bpp.bin & korl_yaze_palette.pal")
    ap.add_argument("--from-png", type=Path, default=None, help="Pack KORL ROM assets & sync Yaze 4BPP from an edited PNG sheet")
    ap.add_argument("--from-yaze-4bpp", type=Path, default=None, help="Pack KORL ROM assets & sync editable PNG from an edited 128x256 Yaze 4BPP .bin")
    ap.add_argument("--from-builtin", action="store_true", help="Build from built-in V3.13 reference grids instead of korl_editable_sheet.png")
    ap.add_argument("--palette", type=Path, default=None, help="Optional 14B korl_palette.bin or 32B korl_yaze_palette.pal override")
    ap.add_argument("--check", action="store_true", help="Verify generated ROM & editable Yaze artifacts match deterministically")
    ap.add_argument("--preview", type=Path, default=None, help="Write zoomed RGBA preview sheet")
    args = ap.parse_args(argv)

    if args.from_png is not None and args.from_yaze_4bpp is not None:
        print("ERROR: Specify at most one of --from-png or --from-yaze-4bpp.", file=sys.stderr)
        return 2

    out_dir = args.out_dir
    out_4bpp = out_dir / OUT_4BPP.name
    out_tables = out_dir / OUT_TABLES.name
    out_pal = out_dir / OUT_PAL.name
    out_png = out_dir / OUT_EDITABLE_PNG.name
    out_yaze_4bpp = out_dir / OUT_YAZE_4BPP.name
    out_yaze_pal = out_dir / OUT_YAZE_PAL.name

    raw_4bpp, asm_text, pal_bytes, meta = build_all(
        args.source,
        args.mc_sheet,
        from_png=args.from_png,
        from_yaze_4bpp=args.from_yaze_4bpp,
        from_builtin=args.from_builtin,
        palette_path=args.palette,
        out_dir=out_dir,
    )

    if args.preview:
        render_preview(meta, args.preview)
        print(f"[ok] Wrote preview sheet: {args.preview}")

    if args.export_editable:
        png_path, bin_path, pal_path = export_editable_bundle(
            meta["hulls"], meta["sails"], out_dir, sp3_rgb=meta["sp3_rgb"]
        )
        print(
            f"[ok] Exported Yaze-editable KORL sheets:\n"
            f"     PNG : {png_path} ({EDITABLE_W}x{EDITABLE_H + EDITABLE_STRIP_H} indexed SP-3 + Yaze strip)\n"
            f"     4BPP: {bin_path} ({bin_path.stat().st_size} B = 8 x 2048 B Yaze 4BPP pages)\n"
            f"     PAL : {pal_path} ({pal_path.stat().st_size} B = 16 x BGR555)"
        )
        return 0

    expected_sheet_grid = compose_editable_grid(meta["hulls"], meta["sails"])
    expected_yaze_4bpp = encode_yaze_4bpp(expected_sheet_grid)
    expected_yaze_pal = build_yaze_palette_bytes(meta["sp3_rgb"])

    if args.check:
        mismatches = []
        if not out_4bpp.is_file() or out_4bpp.read_bytes() != raw_4bpp:
            mismatches.append(str(out_4bpp))
        if not out_tables.is_file() or out_tables.read_text() != asm_text:
            mismatches.append(str(out_tables))
        if not out_pal.is_file() or out_pal.read_bytes() != pal_bytes:
            mismatches.append(str(out_pal))
        if not out_png.is_file():
            mismatches.append(str(out_png))
        else:
            png_grid, png_sp3 = decode_editable_png(out_png, sp3_rgb=meta["sp3_rgb"])
            if png_grid != expected_sheet_grid or build_palette_bytes(png_sp3) != pal_bytes:
                mismatches.append(str(out_png))
        if not out_yaze_4bpp.is_file() or out_yaze_4bpp.read_bytes() != expected_yaze_4bpp:
            mismatches.append(str(out_yaze_4bpp))
        if not out_yaze_pal.is_file() or out_yaze_pal.read_bytes() != expected_yaze_pal:
            mismatches.append(str(out_yaze_pal))
        if mismatches:
            print(f"ERROR: Stale KORL art artifacts: {', '.join(mismatches)}", file=sys.stderr)
            return 1
        print(
            f"[ok] KORL V3 art verified: {len(raw_4bpp)} B sparse 4BPP, "
            f"{len(pal_bytes)} B SP-3 palette, {len(expected_yaze_4bpp)} B Yaze 4BPP + PNG in sync, "
            f"max NMI DMA = {meta['max_dma']} B (<= 960 B)."
        )
        return 0

    out_dir.mkdir(parents=True, exist_ok=True)
    out_4bpp.write_bytes(raw_4bpp)
    out_tables.write_text(asm_text)
    out_pal.write_bytes(pal_bytes)
    export_editable_bundle(meta["hulls"], meta["sails"], out_dir, sp3_rgb=meta["sp3_rgb"])
    print(
        f"[ok] Generated KORL V3 art: {out_4bpp.name} ({len(raw_4bpp)} B), "
        f"{out_tables.name}, {out_pal.name} ({len(pal_bytes)} B), "
        f"synced {out_png.name} + {out_yaze_4bpp.name} + {out_yaze_pal.name}, "
        f"max NMI DMA = {meta['max_dma']} B (<= 960 B)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
