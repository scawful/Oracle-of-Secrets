#!/usr/bin/env python3
"""Deterministic generator for Alternate Minish Cap Fierce Deity art assets (Option 1):

1. Data/graphics/link/mc_fierce_deity.4bpp      (28,672 B = $7000, built 1:1 from mc_link_sheet.4bpp)
2. Data/graphics/items/fierce_deity_sword.4bpp  (768 B = $0300, 24 tiles, Double Helix Sword, SP-5 C9/10/11/13)
3. Data/graphics/items/fierce_deity_vfx.4bpp    (384 B = $0180, 12 tiles:
     +$000..$07F (128 B): FDVfx_CrescentR  (16x16 Right Crescent Wave -> $4070/$4170, H-flip Left)
     +$080..$0FF (128 B): FDVfx_TempestArc (16x16 Seamless 360 Cyclone Quadrant -> $4070/$4170)
     +$100..$17F (128 B): FDVfx_Props      (top 64B -> $4090: $09 CrescentD_Half, $0A HelixOrb_F0;
                                            bot 64B -> $4190: $19 HelixOrb_F1,    $1A HelixBurst))
4. Yaze-editable PNG/4BPP/PAL companions under Data/graphics/editable/mc_fierce_deity/
   and Data/graphics/editable/fierce_deity_sword/.

All pixel art uses approved Option A (Cool Lunar Teal SP-7) and Sword S1 (Lunar Cyan + Astral
Violet SP-5 C9/C10/C11 + shared C13 #393939 outline -> ZERO shield bleed).

Usage:
  python3 Scripts/Generate/build_mc_fierce_deity.py [--check]
"""
from __future__ import annotations

import argparse
import copy
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MC_LINK_SHEET = ROOT / "Data/graphics/link/mc_link_sheet.4bpp"
MC_ROLL_SHEET = ROOT / "Data/graphics/link/tap_roll.4bpp"
MC_FLIP_SHEET = ROOT / "Data/graphics/link/feather_flip.4bpp"
OUT_LINK_4BPP = ROOT / "Data/graphics/link/mc_fierce_deity.4bpp"
OUT_ROLL_4BPP = ROOT / "Data/graphics/link/tap_roll_fd.4bpp"
OUT_FLIP_4BPP = ROOT / "Data/graphics/link/feather_flip_fd.4bpp"
OUT_SWORD_4BPP = ROOT / "Data/graphics/items/fierce_deity_sword.4bpp"
OUT_VFX_4BPP = ROOT / "Data/graphics/items/fierce_deity_vfx.4bpp"
EDIT_LINK_DIR = ROOT / "Data/graphics/editable/mc_fierce_deity"
EDIT_ROLL_DIR = ROOT / "Data/graphics/editable/tap_roll_fd"
EDIT_FLIP_DIR = ROOT / "Data/graphics/editable/feather_flip_fd"
EDIT_SWORD_DIR = ROOT / "Data/graphics/editable/fierce_deity_sword"

LINK_SHEET_BYTES = 0x7000  # 28,672 B
ROLL_SHEET_BYTES = 0x1500  # 5,376 B (21 x 256 B full-scale 2-tile MC roll poses)
FLIP_SHEET_BYTES = 0x0F00  # 3,840 B (15 x 256 B full-scale 2-tile MC feather flip poses)
SWORD_BYTES = 0x0300       # 768 B (24 x 32 B)
VFX_BYTES = 0x0180         # 384 B (12 x 32 B)


def rgb_to_bgr555(r: int, g: int, b: int) -> int:
    return ((b >> 3) << 10) | ((g >> 3) << 5) | (r >> 3)


def bgr555_to_rgb(w: int) -> tuple[int, int, int]:
    return (
        ((w & 31) << 3) | ((w & 31) >> 2),
        (((w >> 5) & 31) << 3) | (((w >> 5) & 31) >> 2),
        (((w >> 10) & 31) << 3) | (((w >> 10) & 31) >> 2),
    )


# Approved Option A (Cool Lunar Teal) SP-7 palette (word 0 = $0000 + 15 BGR555 colors):
# Preserves 100% of MC Link's SP-7 slot structure (C01=Eyes, C02/C06=Hair/Armor, C03/C04=Skin,
# C05=Outline, C07/C08=Warpaint, C09..C12=Tunic/Cap, C13/C14=Steel/Boots, C15=Cyan Slash).
FD_SP7_PALETTE: list[int] = [
    0x0000,                         # C00 Transparent
    0x7FFF,                         # C01 #FFFFFF Pure White (glowing blank eyes + armor glint)
    rgb_to_bgr555(232, 240, 248),   # C02 Platinum-White Hair ($7FDD)
    rgb_to_bgr555(164, 132, 116),   # C03 Pale Skin Shade ($3A14)
    rgb_to_bgr555(212, 180, 156),   # C04 Pale Ivory Skin Light ($4EDA)
    rgb_to_bgr555(28, 28, 44),      # C05 Crisp Deep Indigo-Charcoal Outline ($1463)
    rgb_to_bgr555(176, 192, 212),   # C06 Brushed Silver Hair Shade & Cuirass Bright ($6B16)
    rgb_to_bgr555(216, 32, 48),     # C07 Crimson Cheek Warpaint ($189B)
    rgb_to_bgr555(40, 112, 232),    # C08 Cobalt Cheek Warpaint ($75C5)
    rgb_to_bgr555(24, 44, 68),      # C09 Deep Midnight Slate-Navy ($20A3)
    rgb_to_bgr555(140, 216, 216),   # C10 Lunar Aqua-Silver Cap Highlight ($6F71)
    rgb_to_bgr555(52, 108, 124),    # C11 Deep Fierce Deity Teal-Slate Shade ($3DA6)
    rgb_to_bgr555(88, 168, 176),    # C12 Signature Fierce Deity Teal-Aqua Primary ($5AAB)
    rgb_to_bgr555(132, 144, 168),   # C13 Steel-Slate Mid ($5650)
    rgb_to_bgr555(64, 72, 92),      # C14 Dark Gunmetal Armor / Boots / Hair AA ($2D28)
    rgb_to_bgr555(112, 248, 255),   # C15 Radiant Lunar Cyan Energy Slash ($7FEE)
]

# Approved Sword S1 (Lunar Cyan + Astral Violet) SP-5 C9..C11 words (ZERO shield bleed!):
FD_SWORD_SP5_WORDS: list[int] = [
    rgb_to_bgr555(120, 184, 240),   # C09 Lunar Steel-Azure Mid ($7AEF)
    rgb_to_bgr555(200, 255, 255),   # C10 Radiant Cyan-White Edge/Smear ($7FF9)
    rgb_to_bgr555(88, 64, 176),     # C11 Astral Violet-Indigo Hilt/Inner Helix ($590B)
]
FD_SWORD_OUTLINE_WORD = 0x1CE7      # Shared SP-5 C13 (#393939 charcoal outline)

SWORD_MAP: dict[str, int] = {".": 0, "B": 9, "L": 10, "H": 11, "K": 13}
ALLOWED_SWORD_INDICES = frozenset({0, 9, 10, 11, 13})


def decode_4bpp_sheet(data: bytes) -> list[list[int]]:
    if len(data) != LINK_SHEET_BYTES:
        raise ValueError(f"Expected {LINK_SHEET_BYTES} bytes, got {len(data)}")
    grid = [[0] * 128 for _ in range(448)]
    for tr in range(56):
        for tc in range(16):
            off = (tr * 16 + tc) * 32
            for y in range(8):
                b0 = data[off + y * 2]
                b1 = data[off + y * 2 + 1]
                b2 = data[off + 16 + y * 2]
                b3 = data[off + 16 + y * 2 + 1]
                row = grid[tr * 8 + y]
                x0 = tc * 8
                for x in range(8):
                    bit = 7 - x
                    row[x0 + x] = (
                        ((b0 >> bit) & 1)
                        | (((b1 >> bit) & 1) << 1)
                        | (((b2 >> bit) & 1) << 2)
                        | (((b3 >> bit) & 1) << 3)
                    )
    return grid


def encode_4bpp_sheet(grid: list[list[int]]) -> bytes:
    out = bytearray(LINK_SHEET_BYTES)
    for tr in range(56):
        for tc in range(16):
            off = (tr * 16 + tc) * 32
            x0 = tc * 8
            for y in range(8):
                row = grid[tr * 8 + y]
                p0 = p1 = p2 = p3 = 0
                for x in range(8):
                    v = row[x0 + x]
                    bit = 0x80 >> x
                    if v & 1:
                        p0 |= bit
                    if v & 2:
                        p1 |= bit
                    if v & 4:
                        p2 |= bit
                    if v & 8:
                        p3 |= bit
                out[off + y * 2] = p0
                out[off + y * 2 + 1] = p1
                out[off + 16 + y * 2] = p2
                out[off + 16 + y * 2 + 1] = p3
    return bytes(out)


def encode_tile_8x8(tile: list[list[int]], allowed: set[int] | None = ALLOWED_SWORD_INDICES) -> bytes:
    assert len(tile) == 8 and all(len(r) == 8 for r in tile)
    out = bytearray(32)
    for y in range(8):
        p0 = p1 = p2 = p3 = 0
        for x in range(8):
            v = tile[y][x]
            if allowed is not None:
                assert v in allowed, f"Forbidden SP-5 index {v} (must be in {sorted(allowed)})"
            else:
                assert 0 <= v <= 15, f"Index out of 4BPP range: {v}"
            bit = 0x80 >> x
            if v & 1:
                p0 |= bit
            if v & 2:
                p1 |= bit
            if v & 4:
                p2 |= bit
            if v & 8:
                p3 |= bit
        out[y * 2] = p0
        out[y * 2 + 1] = p1
        out[16 + y * 2] = p2
        out[16 + y * 2 + 1] = p3
    return bytes(out)


def parse_rows(rows: list[str], exp_w: int, exp_h: int) -> list[list[int]]:
    assert len(rows) == exp_h, f"Expected {exp_h} rows, got {len(rows)}"
    out: list[list[int]] = []
    for i, r in enumerate(rows):
        assert len(r) == exp_w, f"Row {i} len {len(r)} != {exp_w}"
        out.append([SWORD_MAP[ch] for ch in r])
    return out


def slice_8x8(grid: list[list[int]], tx: int, ty: int) -> list[list[int]]:
    return [grid[ty * 8 + y][tx * 8 : tx * 8 + 8] for y in range(8)]


def encode_16x16_rowmajor(rows: list[str]) -> bytes:
    """Encode 16x16 sprite as 128 B VRAM-DMA row-major: TL(32B), TR(32B), BL(32B), BR(32B)."""
    g = parse_rows(rows, 16, 16)
    return (
        encode_tile_8x8(slice_8x8(g, 0, 0))
        + encode_tile_8x8(slice_8x8(g, 1, 0))
        + encode_tile_8x8(slice_8x8(g, 0, 1))
        + encode_tile_8x8(slice_8x8(g, 1, 1))
    )


# ==============================================================================
# 1. ALTERNATE MINISH CAP FIERCE DEITY 28 KB LINK SHEET (1:1 from mc_link_sheet)
# ==============================================================================
def build_mc_fierce_deity_bytes(mc_sheet_bytes: bytes) -> tuple[bytes, list[list[int]]]:
    grid = copy.deepcopy(decode_4bpp_sheet(mc_sheet_bytes))

    # Pass 1: Global C08 (blue eye iris) -> C01 (glowing blank white eyes),
    #         C07 (red MC shoes/cuffs) -> C14 (dark gunmetal steel boots).
    for y in range(448):
        row = grid[y]
        for x in range(128):
            v = row[x]
            if v == 8:
                row[x] = 1
            elif v == 7:
                row[x] = 14

    def paint_px(r: int, c: int, pts: list[tuple[int, int, int]]) -> None:
        y0, x0 = r * 16, c * 16
        for dx, dy, col in pts:
            grid[y0 + dy][x0 + dx] = col

    # Pass 2: Fierce Deity Facial Warpaint & Glowing Blank Eyes on Front & Side heads
    front_std_warpaint = [
        (4, 10, 5), (5, 10, 14), (10, 10, 14), (11, 10, 5),  # Fierce dark brow
        (4, 11, 1), (5, 11, 1), (5, 12, 1),                  # Left blank white eye
        (10, 11, 1), (11, 11, 1), (10, 12, 1),               # Right blank white eye
        (4, 12, 7), (5, 13, 7),                              # Left cheek crimson stripe
        (11, 12, 8), (10, 13, 8),                            # Right cheek cobalt stripe
    ]
    for rc in [(0, 1), (0, 7), (4, 3), (17, 1), (24, 7)]:
        paint_px(rc[0], rc[1], front_std_warpaint)

    for rc in [(0, 3), (0, 4), (5, 0)]:
        paint_px(rc[0], rc[1], [(4, 12, 7), (5, 13, 7), (10, 12, 8), (9, 13, 8)])

    paint_px(1, 7, [(5, 12, 7), (6, 13, 7), (11, 12, 8), (10, 13, 8)])
    paint_px(5, 2, [(4, 13, 7), (5, 14, 7), (11, 13, 8), (10, 14, 8)])

    side_warpaint_9 = [
        (11, 8, 5), (12, 8, 14),
        (11, 9, 1), (12, 9, 1), (11, 10, 1), (12, 10, 1),
        (10, 11, 7), (11, 11, 8),
    ]
    for rc in [(0, 0), (7, 5), (7, 6), (10, 3), (10, 4), (11, 6)]:
        paint_px(rc[0], rc[1], side_warpaint_9)
    paint_px(5, 3, [(10, 12, 7), (11, 12, 8)])

    for rc in [(9, 3), (9, 4), (11, 5)]:
        paint_px(rc[0], rc[1], [(4, 11, 7), (5, 12, 7), (11, 11, 8), (10, 12, 8)])

    # Pass 3: Brushed Silver Cuirass Breastplate & Steel Boot Highlights on primary bodies
    front_chest = [
        (4, 6, 14), (5, 6, 6), (6, 6, 1), (7, 6, 6), (8, 6, 6), (9, 6, 1), (10, 6, 13), (11, 6, 14),
        (5, 7, 14), (6, 7, 13), (7, 7, 6), (8, 7, 1), (9, 7, 13), (10, 7, 14),
        (3, 11, 6), (12, 11, 6),
    ]
    for rc in [(1, 3), (1, 5)]:
        paint_px(rc[0], rc[1], front_chest)

    paint_px(1, 4, [
        (5, 6, 14), (6, 6, 6), (7, 6, 1), (8, 6, 6), (9, 6, 13), (10, 6, 14),
        (6, 7, 13), (7, 7, 6), (8, 7, 6), (9, 7, 13),
    ])
    paint_px(3, 0, [
        (5, 6, 14), (6, 6, 6), (7, 6, 1), (8, 6, 6), (9, 6, 13), (10, 6, 14),
        (6, 7, 14), (7, 7, 6), (8, 7, 6), (9, 7, 13), (10, 7, 14),
        (3, 11, 6),
    ])
    paint_px(1, 0, [
        (4, 4, 14), (5, 4, 13), (6, 4, 6), (7, 4, 6), (8, 4, 13), (9, 4, 14),
        (4, 5, 13), (5, 5, 14), (8, 5, 6), (9, 5, 1), (10, 5, 6),
        (6, 6, 13), (7, 6, 6), (9, 6, 6), (10, 6, 13),
        (6, 7, 13), (7, 7, 13),
        (10, 11, 6),
    ])
    paint_px(2, 1, [
        (4, 7, 14), (5, 7, 13), (6, 7, 6), (7, 7, 6), (8, 7, 6), (9, 7, 13), (10, 7, 14),
        (5, 8, 14), (6, 8, 13), (7, 8, 6), (8, 8, 6), (9, 8, 13), (10, 8, 14),
        (5, 12, 6), (10, 12, 6),
    ])
    paint_px(2, 4, [
        (4, 6, 14), (5, 6, 6), (6, 6, 13), (7, 6, 14),
        (4, 7, 6), (5, 7, 1), (6, 7, 6),
        (4, 8, 13), (5, 8, 6), (6, 8, 13),
    ])
    paint_px(5, 0, [(7, 15, 6), (8, 15, 1), (9, 15, 6), (10, 15, 13)])

    return encode_4bpp_sheet(grid), grid


# ==============================================================================
# 2. DOUBLE HELIX SWORD (24 TILES = 768 B -> GFX_SWORD $7E9000..$7E92FF)
# ==============================================================================
FD_SWORD_VERT = [
    ".KL..LK.",
    "KBL..LBK",
    ".KBLHBK.",
    "KBL..LBK",
    "KLH..HLK",
    ".KBHLBK.",
    "KBL..LBK",
    "KLH..HLK",
    ".KBLHBK.",
    "KBL..LBK",
    ".KKBBKK.",
    "KHHHHHHK",
    "KHHBLBHH",
    ".KKHHHKK",
    "..KHHK..",
    "...KK...",
]

FD_SWORD_HORIZ = [
    ".KK..KK..KKK....",
    "KLBK.KLBKKHHK...",
    ".K.BKB..BKH.HK..",
    "...KHB..HBLBHKK.",
    ".K.BKB..BKH.HK..",
    "KLBK.KLBKKHHK...",
    ".KK..KK..KKK....",
    "................",
]

FD_SWORD_LOWDIAG = [
    "KL.KK...........",
    ".KB.BK.KK...KK..",
    "..KH.BKB.KKHHK..",
    "...KBL.BHBHHBHK.",
    "....KK.K.BHHBHK.",
    "........KKHHHHK.",
    ".........KKHHK..",
    "..........KKK...",
]

FD_SWORD_STEEP = [
    "KL.K....",
    "KBLK....",
    ".K.BK...",
    "KBLHK...",
    ".K..BK..",
    ".KBLHK..",
    "..K..BK.",
    "..KBLHK.",
    "...K..BK",
    "...KBLBK",
    "..KKHHHK",
    ".KHHBHHK",
    ".KHHHHHK",
    "..KHHHK.",
    "...KKK..",
    "........",
]

FD_SWORD_SLASH1 = [
    ".KK.KK..........",
    "KLBK.LK.........",
    ".K.BHBK.........",
    "..KB.HBK........",
    ".H.KBL.BK.......",
    "H...K.BHBK......",
    "H....KB.HBK.....",
    ".....KBL.BKK....",
    "......K.BHHHK...",
    ".......KHHBHHK..",
    "......KHHHHHHK..",
    "......KHHBHHK...",
    ".......KKHHK....",
    "........KKK.....",
    "................",
    "................",
]

FD_SWORD_SLASH2 = [
    "....HHHL........",
    "..HH............",
    ".H..KK.KK.......",
    "...KLBK.LK......",
    "....K.BHBK......",
    ".....KB.HBK.....",
    ".....KBL.BK.....",
    "......K.BHBK....",
    ".......KBL.BK...",
    ".......K.BHHK...",
    ".......KHHBHHK..",
    "......KHHHHHHK..",
    ".......KHHHHK...",
    "........KKKK....",
    "................",
    "................",
]

FD_SWORD_WHIFF = [
    "................",
    "....HHH.........",
    "..HH............",
    ".H..............",
    "....KK..........",
    ".KKKLBK.........",
    "KLB.K.BK........",
    ".K.BHB.BK.......",
    "..K.H.BHBK......",
    "....KBL.HHHK....",
    ".....KKHHBHHK...",
    "......KHHHHHHK..",
    ".......KHHHHK...",
    "........KKKK....",
    "................",
    "................",
]

FD_SWORD_SLASH3 = [
    "....HHL.........",
    "..HH..KK.KK.....",
    ".H...KLBK.LK....",
    ".H....K.BHBK....",
    "H......KB.HBK...",
    ".......KBL.BK...",
    "........K.BHBK..",
    "........KBL.BK..",
    ".........K.BBKK.",
    "........KKHHHHK.",
    ".......KHHBHHHK.",
    ".......KHHHHHHK.",
    "........KHHHHK..",
    ".........KKKK...",
    "................",
    "................",
]


def build_sword_bytes() -> tuple[bytes, list[list[list[int]]]]:
    vert = parse_rows(FD_SWORD_VERT, 8, 16)
    horiz = parse_rows(FD_SWORD_HORIZ, 16, 8)
    low = parse_rows(FD_SWORD_LOWDIAG, 16, 8)
    steep = parse_rows(FD_SWORD_STEEP, 8, 16)
    s1 = parse_rows(FD_SWORD_SLASH1, 16, 16)
    s2 = parse_rows(FD_SWORD_SLASH2, 16, 16)
    whiff = parse_rows(FD_SWORD_WHIFF, 16, 16)
    s3 = parse_rows(FD_SWORD_SLASH3, 16, 16)

    tiles: list[list[list[int]]] = [None] * 24  # type: ignore[list-item]
    tiles[0] = slice_8x8(vert, 0, 0)
    tiles[12] = slice_8x8(vert, 0, 1)
    tiles[1] = slice_8x8(s1, 0, 0)
    tiles[2] = slice_8x8(s1, 1, 0)
    tiles[13] = slice_8x8(s1, 0, 1)
    tiles[14] = slice_8x8(s1, 1, 1)
    tiles[3] = slice_8x8(low, 0, 0)
    tiles[4] = slice_8x8(low, 1, 0)
    tiles[15] = slice_8x8(horiz, 0, 0)
    tiles[16] = slice_8x8(horiz, 1, 0)
    tiles[5] = slice_8x8(steep, 0, 0)
    tiles[17] = slice_8x8(steep, 0, 1)
    tiles[6] = slice_8x8(s2, 0, 0)
    tiles[7] = slice_8x8(s2, 1, 0)
    tiles[18] = slice_8x8(s2, 0, 1)
    tiles[19] = slice_8x8(s2, 1, 1)
    tiles[8] = slice_8x8(whiff, 0, 0)
    tiles[9] = slice_8x8(whiff, 1, 0)
    tiles[20] = slice_8x8(whiff, 0, 1)
    tiles[21] = slice_8x8(whiff, 1, 1)
    tiles[10] = slice_8x8(s3, 0, 0)
    tiles[11] = slice_8x8(s3, 1, 0)
    tiles[22] = slice_8x8(s3, 0, 1)
    tiles[23] = slice_8x8(s3, 1, 1)

    blob = b"".join(encode_tile_8x8(t) for t in tiles)
    assert len(blob) == SWORD_BYTES
    return blob, tiles


# ==============================================================================
# 3. DOUBLE HELIX CRESCENT BEAM & ASTRAL TEMPEST VFX (384 B = 12 TILES, SP-5)
# ==============================================================================
# +$000..$07F (128 B): 16x16 Right Crescent Blade Wave (H-flip for Left!)
FD_VFX_CRESCENT_R = [
    "...KKK..........",
    "..KLLLKK........",
    "...KBBLLKK......",
    "....KHHBLLK.....",
    ".....KBBBLLK....",
    "......KHBLLLK...",
    "......KBBBLLLK..",
    ".......KHBLLLLK.",
    ".......KHBLLLLK.",
    "......KBBBLLLK..",
    "......KHBLLLK...",
    ".....KBBBLLK....",
    "....KHHBLLK.....",
    "...KBBLLKK......",
    "..KLLLKK........",
    "...KKK..........",
]

# +$080..$0FF (128 B): 16x16 Seamless Circular Cyclone Quadrant Arc (4 H/V flips = true 32x32 circle!)
FD_VFX_TEMPEST_ARC = [
    "............KKKK",
    ".........KKKLLLL",
    ".......KKLLBBBBL",
    "......KLLBBHHHBB",
    ".....KLLBHHKKKKK",
    "....KLLBHK......",
    "...KLLBHK.......",
    "..KLLBHK........",
    "..KLBHK.........",
    ".KLLBK..........",
    ".KLBHK..........",
    ".KLLBK..........",
    "KLLHK...........",
    "KLBHK...........",
    "KLBBK...........",
    "KLBLK...........",
]

# +$100..$17F (128 B): 4 x 8x8 Props (streamed to $4090: $09,$0A and $4190: $19,$1A):
#   $09: Left half of Down Crescent Wave (H-flip for Right half -> full 16x8; V-flip both for Up!)
FD_VFX_CRESCENT_D_HALF = [
    "KK......",
    "KLLK....",
    ".KBLKK..",
    ".KHHBLKK",
    "..KBBBLL",
    "...KHBBB",
    "....KLLL",
    ".....KKK",
]

#   $0A: Braided Helix Orb frame 0 (6x6 sleek energy orb)
FD_VFX_ORB_F0 = [
    "........",
    "..KKKK..",
    ".KLBLLK.",
    ".KBHBLK.",
    ".KLHBKK.",
    ".KLLBLK.",
    "..KKKK..",
    "........",
]

#   $19: Braided Helix Orb frame 1 (90-deg twirl frame for live spinning shine!)
FD_VFX_ORB_F1 = [
    "........",
    "..KKKK..",
    ".KLLBLK.",
    ".KBLHBK.",
    ".KBHLBK.",
    ".KLBLLK.",
    "..KKKK..",
    "........",
]

#   $1A: Impact Burst Star (4-frame dissipation on wall/enemy hit & projectile vaporize!)
FD_VFX_BURST = [
    "...LL...",
    ".K.BL.K.",
    "..KLLK..",
    "LBLLLLBL",
    "LBLLLLBL",
    "..KLLK..",
    ".K.LB.K.",
    "...LL...",
]


def build_vfx_bytes() -> bytes:
    blob = (
        encode_16x16_rowmajor(FD_VFX_CRESCENT_R)
        + encode_16x16_rowmajor(FD_VFX_TEMPEST_ARC)
        + encode_tile_8x8(parse_rows(FD_VFX_CRESCENT_D_HALF, 8, 8))
        + encode_tile_8x8(parse_rows(FD_VFX_ORB_F0, 8, 8))
        + encode_tile_8x8(parse_rows(FD_VFX_ORB_F1, 8, 8))
        + encode_tile_8x8(parse_rows(FD_VFX_BURST, 8, 8))
    )
    assert len(blob) == VFX_BYTES
    return blob


def write_yaze_editable_bundle(
    out_dir: Path,
    stem: str,
    raw_4bpp: bytes,
    pal_words: list[int],
    tiles_w: int,
) -> dict[Path, bytes]:
    """Build deterministic Yaze-editable PNG (with 8px bottom swatch strip), .bin, and .pal."""
    from io import BytesIO
    from PIL import Image

    assert len(pal_words) == 16
    n_tiles = len(raw_4bpp) // 32
    tiles_h = (n_tiles + tiles_w - 1) // tiles_w
    w, h = tiles_w * 8, tiles_h * 8
    img = Image.new("P", (w, h + 8), 0)

    flat_pal: list[int] = []
    for w15 in pal_words:
        flat_pal.extend(bgr555_to_rgb(w15))
    flat_pal.extend([0] * (768 - len(flat_pal)))
    img.putpalette(flat_pal)

    px = img.load()
    for ti in range(n_tiles):
        tr, tc = divmod(ti, tiles_w)
        off = ti * 32
        for y in range(8):
            b0, b1 = raw_4bpp[off + y * 2], raw_4bpp[off + y * 2 + 1]
            b2, b3 = raw_4bpp[off + 16 + y * 2], raw_4bpp[off + 16 + y * 2 + 1]
            for x in range(8):
                bit = 7 - x
                v = (
                    ((b0 >> bit) & 1)
                    | (((b1 >> bit) & 1) << 1)
                    | (((b2 >> bit) & 1) << 2)
                    | (((b3 >> bit) & 1) << 3)
                )
                px[tc * 8 + x, tr * 8 + y] = v

    # 8px bottom palette strip (16 swatches across width)
    sw = max(1, w // 16)
    for idx in range(16):
        for sy in range(8):
            for sx in range(sw):
                if idx * sw + sx < w:
                    px[idx * sw + sx, h + sy] = idx

    buf = BytesIO()
    img.save(buf, format="PNG", optimize=False)
    pal_bin = struct.pack("<16H", *pal_words)
    return {
        out_dir / f"{stem}_editable.png": buf.getvalue(),
        out_dir / f"{stem}_yaze_4bpp.bin": raw_4bpp,
        out_dir / f"{stem}_yaze_palette.pal": pal_bin,
    }


def build_fd_roll_bytes(raw_mc_roll: bytes) -> bytes:
    """Build 21-frame (5,376 B) Fierce Deity Minish Cap roll sheet 1:1 from tap_roll.4bpp.

    Remaps MC red shoes (7) -> gunmetal boots (14) and MC blue eyes (8) -> blank glowing
    white eyes (1) across all 168 8x8 tiles, then stamps Fierce Deity's crimson (7) &
    cobalt (8) cheek warpaint onto the 4 clear face-visible unroll/kneel poses (Tile 0).
    """
    assert len(raw_mc_roll) == ROLL_SHEET_BYTES, f"Expected {ROLL_SHEET_BYTES}B, got {len(raw_mc_roll)}B"
    # Each 256 B frame holds 8 8x8 tiles in VRAM-contiguous DMA order:
    #   tile 0 = T0 TL, tile 1 = T0 TR, tile 2 = T1 TL, tile 3 = T1 TR,
    #   tile 4 = T0 BL, tile 5 = T0 BR, tile 6 = T1 BL, tile 7 = T1 BR.
    tiles: list[list[list[int]]] = []
    for ti in range(ROLL_SHEET_BYTES // 32):
        off = ti * 32
        t = [[0] * 8 for _ in range(8)]
        for y in range(8):
            b0, b1 = raw_mc_roll[off + y * 2], raw_mc_roll[off + y * 2 + 1]
            b2, b3 = raw_mc_roll[off + 16 + y * 2], raw_mc_roll[off + 16 + y * 2 + 1]
            for x in range(8):
                bit = 7 - x
                v = (
                    ((b0 >> bit) & 1)
                    | (((b1 >> bit) & 1) << 1)
                    | (((b2 >> bit) & 1) << 2)
                    | (((b3 >> bit) & 1) << 3)
                )
                if v == 7:
                    v = 14  # MC crimson shoes/cuff -> Fierce Deity gunmetal boots
                elif v == 8:
                    v = 1   # MC blue eyes -> Fierce Deity blank glowing white eyes
                t[y][x] = v
        tiles.append(t)

    def paint_t0(frame_idx: int, x: int, y: int, val: int) -> None:
        sub = (0 if y < 8 else 4) + (0 if x < 8 else 1)
        tiles[frame_idx * 8 + sub][y & 7][x & 7] = val

    # Signature Fierce Deity red/blue cheek warpaint on clear face-visible roll poses (all t0_local=(0,0)):
    paint_t0(5, 6, 12, 7);  paint_t0(5, 9, 12, 8)   # down5_unroll
    paint_t0(6, 6, 14, 7);  paint_t0(6, 9, 14, 8)   # down6_kneel
    paint_t0(12, 5, 9, 7);  paint_t0(12, 6, 9, 8)   # side5_unroll
    paint_t0(13, 4, 10, 7); paint_t0(13, 5, 10, 8)  # side6_kneel

    blob = b"".join(encode_tile_8x8(t, allowed=None) for t in tiles)
    assert len(blob) == ROLL_SHEET_BYTES
    return blob


def build_fd_flip_bytes(raw_mc_flip: bytes) -> bytes:
    """Build 15-frame (3,840 B) Fierce Deity Minish Cap Roc's Feather flip sheet from feather_flip.4bpp.

    Remaps MC red shoes (7) -> gunmetal boots (14) and MC blue eyes (8) -> blank glowing
    white eyes (1) across all 120 8x8 tiles, then stamps Fierce Deity's crimson (7) &
    cobalt (8) cheek warpaint onto the face-visible launch/landing tuck poses (Tile 0).
    """
    assert len(raw_mc_flip) == FLIP_SHEET_BYTES, f"Expected {FLIP_SHEET_BYTES}B, got {len(raw_mc_flip)}B"
    tiles: list[list[list[int]]] = []
    for ti in range(FLIP_SHEET_BYTES // 32):
        off = ti * 32
        t = [[0] * 8 for _ in range(8)]
        for y in range(8):
            b0, b1 = raw_mc_flip[off + y * 2], raw_mc_flip[off + y * 2 + 1]
            b2, b3 = raw_mc_flip[off + 16 + y * 2], raw_mc_flip[off + 16 + y * 2 + 1]
            for x in range(8):
                bit = 7 - x
                v = (
                    ((b0 >> bit) & 1)
                    | (((b1 >> bit) & 1) << 1)
                    | (((b2 >> bit) & 1) << 2)
                    | (((b3 >> bit) & 1) << 3)
                )
                if v == 7:
                    v = 14  # MC crimson shoes -> Fierce Deity gunmetal boots
                elif v == 8:
                    v = 1   # MC blue eyes -> Fierce Deity blank glowing white eyes
                t[y][x] = v
        tiles.append(t)

    def paint_t0(frame_idx: int, x: int, y: int, val: int) -> None:
        sub = (0 if y < 8 else 4) + (0 if x < 8 else 1)
        tiles[frame_idx * 8 + sub][y & 7][x & 7] = val

    # Signature Fierce Deity red/blue cheek warpaint on clear face-visible tuck poses (t0_local=(0,0)):
    paint_t0(0, 6, 13, 7); paint_t0(0, 9, 13, 8)   # down0_tuck
    paint_t0(5, 4, 10, 7); paint_t0(5, 5, 10, 8)   # side0_tuck

    blob = b"".join(encode_tile_8x8(t, allowed=None) for t in tiles)
    assert len(blob) == FLIP_SHEET_BYTES
    return blob


def build_all() -> dict[Path, bytes]:
    if not MC_LINK_SHEET.is_file():
        raise FileNotFoundError(f"Missing canonical MC Link sheet: {MC_LINK_SHEET}")
    if not MC_ROLL_SHEET.is_file():
        raise FileNotFoundError(f"Missing canonical MC Roll sheet: {MC_ROLL_SHEET}")
    if not MC_FLIP_SHEET.is_file():
        raise FileNotFoundError(f"Missing canonical MC Flip sheet: {MC_FLIP_SHEET}")
    fd_link_4bpp, _ = build_mc_fierce_deity_bytes(MC_LINK_SHEET.read_bytes())
    fd_roll_4bpp = build_fd_roll_bytes(MC_ROLL_SHEET.read_bytes())
    fd_flip_4bpp = build_fd_flip_bytes(MC_FLIP_SHEET.read_bytes())
    fd_sword_4bpp, _ = build_sword_bytes()
    fd_vfx_4bpp = build_vfx_bytes()

    # SP-5 preview palette for editable sword+VFX sheet (C9/10/11=S1, C13=#393939 outline)
    sword_pal16 = [0x0000] * 16
    sword_pal16[9] = FD_SWORD_SP5_WORDS[0]
    sword_pal16[10] = FD_SWORD_SP5_WORDS[1]
    sword_pal16[11] = FD_SWORD_SP5_WORDS[2]
    sword_pal16[13] = FD_SWORD_OUTLINE_WORD

    outputs: dict[Path, bytes] = {
        OUT_LINK_4BPP: fd_link_4bpp,
        OUT_ROLL_4BPP: fd_roll_4bpp,
        OUT_FLIP_4BPP: fd_flip_4bpp,
        OUT_SWORD_4BPP: fd_sword_4bpp,
        OUT_VFX_4BPP: fd_vfx_4bpp,
    }
    outputs.update(write_yaze_editable_bundle(EDIT_LINK_DIR, "mc_fierce_deity", fd_link_4bpp, FD_SP7_PALETTE, tiles_w=16))
    outputs.update(write_yaze_editable_bundle(EDIT_ROLL_DIR, "tap_roll_fd", fd_roll_4bpp, FD_SP7_PALETTE, tiles_w=8))
    outputs.update(write_yaze_editable_bundle(EDIT_FLIP_DIR, "feather_flip_fd", fd_flip_4bpp, FD_SP7_PALETTE, tiles_w=8))
    outputs.update(write_yaze_editable_bundle(EDIT_SWORD_DIR, "fierce_deity_sword", fd_sword_4bpp + fd_vfx_4bpp, sword_pal16, tiles_w=12))
    return outputs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="Verify generated outputs match byte-exact")
    args = ap.parse_args(argv)

    outputs = build_all()
    if args.check:
        errors = []
        for path, expected in outputs.items():
            if not path.is_file():
                errors.append(f"MISSING: {path}")
            elif path.read_bytes() != expected:
                errors.append(f"STALE: {path}")
        if errors:
            for e in errors:
                print(f"[!] {e}", file=sys.stderr)
            return 1
        print(
            f"[+] MC Fierce Deity art verified: link={LINK_SHEET_BYTES}B, "
            f"sword={SWORD_BYTES}B, vfx={VFX_BYTES}B + Yaze editable companions."
        )
        return 0

    for path, data in outputs.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    print(
        f"[+] Built MC Fierce Deity art ({len(outputs)} files): "
        f"link={LINK_SHEET_BYTES}B, sword={SWORD_BYTES}B, vfx={VFX_BYTES}B."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
