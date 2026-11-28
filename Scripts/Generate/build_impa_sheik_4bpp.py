#!/usr/bin/env python3
"""Generate authentic Minish Cap Sheik-style Impa 4BPP sheet & proof board.

Outputs (aligned onto Universal Light World SP4 palette, forbidden {8, 9, 13} unused):
  - Data/graphics/npcs/impa_4bpp.4bpp (128x64 = 4,096 B = 128 8x8 tiles)
  - Data/graphics/npcs/impa_4bpp_editable.png (128x72 indexed PNG w/ 8px palette strip)
  - Data/graphics/npcs/impa_4bpp_yaze_palette.pal (32 B BGR555)

Sheet Layout (128x64):
  - Row 0 (y=0..15, VRAM $00-$0E): Follower/Sprite slot-compatible 16x16 Head/Body blocks
    (head_down, head_up, head_side, body_side_1, body_side_2, body_down, body_up,
     head_down_emotive) authored in MC Sheik style.
  - Rows 1..3 (y=16..63, two 24px tile-aligned bands at y=16..39 and y=40..63, 5x2 24x24 cells):
    Full MC-scale Sheikah poses synthesized from `Sheik (The Minish Cap-Style).png`:
      Band 1: Down Idle, Down Walk 1, Up Idle (ponytail), Up Walk, Left-Side Idle (ponytail)
      Band 2: Left-Side Walk, Sage/Scroll Cast, Shield/Dagger Stance, Down Walk 2, Shinobi Crouch
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import sys
from typing import Sequence

from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from yaze_4bpp_kit import (  # noqa: E402
    BUILTIN_PALETTES_BGR555,
    Grid,
    decode_yaze_4bpp_sheet,
    encode_bgr555_pal,
    encode_yaze_4bpp_sheet,
    make_unique_strip_palette,
    new_grid,
    palette_words_to_rgb,
    save_editable_png,
)

MC_SHEIK_PNG = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/organized/minish-cap/sprites/custom_mc_sheets/"
    "Custom _ Edited - The Legend of Zelda Customs - Sheik - Sheik (The Minish Cap-Style).png"
)
SPR64_PNG = REPO_ROOT / "Data/graphics/spr64.png"
ZELDA_4BPP = REPO_ROOT / "Data/graphics/npcs/zelda_hybrid_4bpp.4bpp"
OLD_IMPA_4BPP = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-worktrees/"
    "agy-4bpp-impa-cats-deku-20261127/Data/graphics/npcs/impa_4bpp.4bpp"
)

OUT_NPC_DIR = REPO_ROOT / "Data/graphics/npcs"
DEFAULT_PROOF_PATH = Path(
    "/Users/scawful/.gemini/antigravity/brain/59fa44d7-c7e9-4216-b0c5-9723deaa62f9/media/"
    "impa_mc_sheik_4bpp_preview.png"
)

LW_SP4_WORDS = list(BUILTIN_PALETTES_BGR555["lw_sp4_universal"])
LW_SP4_RGB = palette_words_to_rgb(LW_SP4_WORDS)
LW_SP4_ALLOWED = (0, 1, 2, 3, 4, 5, 6, 7, 10, 11, 12, 14, 15)
LW_SP4_FORBIDDEN = {8, 9, 13}

# Color character legend for crisp MC Sheik pixel blocks:
#   . = 0  transparent
#   1 = 1  #FFFFFF pure white cloth cowl / face mask / sclera highlight
#   R = 2  #DE6262 bright coral-red Sheikah teardrop crest / ruby eye glint
#   b = 3  #B46229 warm umber skin shade / bandage stripe / leather strap
#   f = 4  #F6A46A warm peach skin & warm tan arm bandage highlight
#   k = 5  #292929 ALTTP/MC charcoal outline & eye pupil
#   L = 6  #B494FF periwinkle-lavender cowl cloth fold & tunic highlight
#   B = 7  #5273CD royal Sheikah indigo-blue shinobi tunic & boots
#   c = 10 #CD3118 deep crimson Sheikah emblem border & ponytail tie
#   g = 14 #FFD539 luminous silver-blonde hair / gold belt & cuff trim
#   o = 15 #BD8B20 antique gold hair shade / cuff & buckle shade
SHEIK_CHAR_MAP: dict[str, int] = {
    ".": 0,
    "1": 1,
    "R": 2,
    "b": 3,
    "f": 4,
    "k": 5,
    "L": 6,
    "B": 7,
    "c": 10,
    "g": 14,
    "o": 15,
}

# Exact RGB -> LW SP4 LUT for JoshR_691's `Sheik (The Minish Cap-Style).png`
MC_SHEIK_BG = (194, 223, 255)
MC_SHEIK_LUT: dict[tuple[int, int, int], int] = {
    # Outlines & deep fold
    (0, 0, 0): 5,
    (104, 54, 25): 5,
    (112, 112, 120): 5,
    # Wrapped cloth cowl & face mask (crisp white 1 highlight + periwinkle cloth fold 6)
    (248, 248, 248): 1,
    (216, 216, 224): 6,
    (168, 168, 176): 6,
    # Indigo / royal-blue shinobi tunic & boots (7 primary indigo, 6 highlight)
    (112, 216, 248): 6,
    (80, 160, 248): 7,
    (40, 72, 160): 7,
    (16, 16, 112): 7,
    # Crimson Sheikah crest & eye iris
    (218, 31, 32): 2,
    (72, 88, 232): 2,  # convert Sheik's blue eye / chest highlight to crimson Sheikah iris
    # Warm peach skin, tan arm bandages, gold trim & blonde hair
    (255, 224, 182): 4,
    (209, 170, 130): 4,
    (156, 110, 55): 3,
    (255, 251, 0): 14,
    (218, 162, 70): 15,
}


def _parse_block(rows: Sequence[str], w: int = 16, h: int = 16) -> Grid:
    if len(rows) != h:
        raise ValueError(f"Expected {h} rows, got {len(rows)}")
    out = new_grid(w, h, 0)
    for y, line in enumerate(rows):
        if len(line) != w:
            raise ValueError(f"Row {y}: expected width {w}, got {len(line)}")
        for x, ch in enumerate(line):
            out[y][x] = SHEIK_CHAR_MAP[ch]
    return out


# ---------------------------------------------------------------------------
# Row 0 ($00-$0E): Follower/Sprite Slot-Compatible 16x16 Head & Body Blocks
# ---------------------------------------------------------------------------
IMPA_ROW0_BLOCKS: dict[int, tuple[str, list[str]]] = {
    0: (
        "head_down",
        [
            "................",
            ".....kkkkkk.....",
            "....k111111k....",
            "...k11111111k...",
            "...kLL1111LLk...",
            "..kkgogLLgogkk..",
            "..koggkRRkggok..",
            "..kfk1kffk1kfk..",
            "...kk111111kk...",
            "...kL111111Lk...",
            "....kLL11LLk....",
            ".....kkkkkk.....",
            "................",
            "................",
            "................",
            "................",
        ],
    ),
    1: (
        "head_up",
        [
            "................",
            ".....kkkkkk.....",
            "....k111111k....",
            "...k11111111k...",
            "...kLL1111LLk...",
            "..kLLBBBBBBLLk..",
            "..kLgkRcRckgLk..",
            "..kgkggggggkgo..",
            "...kogg11ggok...",
            "....koog1ook....",
            ".....kkggkk.....",
            ".......kk.......",
            "................",
            "................",
            "................",
            "................",
        ],
    ),
    2: (
        "head_side",
        [
            "................",
            ".....kkkkkk.....",
            "....k111111k....",
            "...k11111111k...",
            "..k111LL11LLk...",
            "..koggkLLkBBk...",
            ".kf1Rgk1kkRcRk..",
            "..kffk11kgggok..",
            "..k1111LLkggook.",
            "...kLL11LLkggok.",
            "....kkkkkkkook..",
            "...........kk...",
            "................",
            "................",
            "................",
            "................",
        ],
    ),
    3: (
        "body_side_1",
        [
            "................",
            "................",
            ".....kkkkkk.....",
            "....kLLBBLLk....",
            "...kLcRBBfBbk...",
            "...kLRRBBbfbBk..",
            "....kBBooBBfk...",
            "....kBggggBbk...",
            "....kBBBBBBk....",
            "....kBBoBBBok...",
            "....kBBkkBBk....",
            "....kBBkkBBk....",
            "...kBBk..kBBk...",
            "...kkk....kkk...",
            "................",
            "................",
        ],
    ),
    4: (
        "body_side_2",
        [
            "................",
            "................",
            ".....kkkkkk.....",
            "....kLLBBLLk....",
            "...kLcRBBfBbk...",
            "...kLRRBBbfbBk..",
            "....kBBooBBfk...",
            "....kBggggBbk...",
            "....kBBBBBBk....",
            "...kBBoggBBk....",
            "..kBBkk..kBBk...",
            "..kBBk....kBBk..",
            "..kkk.....kkk...",
            "................",
            "................",
            "................",
        ],
    ),
    5: (
        "body_down",
        [
            "................",
            "................",
            "...kkkkkkkkkk...",
            "..kLLBBLcLBLLk..",
            ".kbfBBLRRLBBfbk.",
            ".kfbkBBRcRBkbfk.",
            "..kk.kBggBk.kk..",
            "....kBgooogBk...",
            "....kBBBBBBBk...",
            "....kBBk.kBBk...",
            "....kBBk.kBBk...",
            "...kBBk...kBBk..",
            "...kkk.....kkk..",
            "................",
            "................",
            "................",
        ],
    ),
    6: (
        "body_up",
        [
            "................",
            "................",
            "...kkkkkkkkkk...",
            "..kLLBBBBBBLLk..",
            ".kbfBBBBBBBBfbk.",
            ".kfbkBBBBBBkbfk.",
            "..kk.kBooBk.kk..",
            "....kBgggggBk...",
            "....kBBBBBBBk...",
            "....kBBk.kBBk...",
            "....kBBk.kBBk...",
            "...kBBk...kBBk..",
            "...kkk.....kkk..",
            "................",
            "................",
            "................",
        ],
    ),
    7: (
        "head_down_emotive",
        [
            "................",
            ".....kkkkkk.....",
            "....k111111k....",
            "...k11111111k...",
            "...kLL1111LLk...",
            "..kkgogLLgogkk..",
            "..kogkkbbkkggok.",
            "..kffkffffkffk..",
            "...kk111111kk...",
            "...kL111111Lk...",
            "....kLL11LLk....",
            ".....kkkkkk.....",
            "................",
            "................",
            "................",
            "................",
        ],
    ),
}


# ---------------------------------------------------------------------------
# MC Sheik Donor Extractor + Authentic Sheikah Impa Refiner (Rows 1..3)
# ---------------------------------------------------------------------------
def _extract_mc_sheik_pose(donor: Image.Image, box: tuple[int, int, int, int]) -> Grid:
    sub = donor.convert("RGBA").crop(box)
    w, h = sub.size
    px = sub.load()
    grid = new_grid(w, h, 0)
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 128 or (r, g, b) == MC_SHEIK_BG:
                continue
            grid[y][x] = MC_SHEIK_LUT[(r, g, b)]
    return _harmonize_sheik_grid(grid)


def _harmonize_sheik_grid(grid: Grid) -> Grid:
    """Enforce crisp #292929 (5) outer silhouette and clean Sheikah cloth/tunic contrast."""
    h, w = len(grid), len(grid[0])
    out = [row[:] for row in grid]
    for y in range(h):
        for x in range(w):
            v = grid[y][x]
            if v == 0:
                continue
            touches_bg = any(
                nx < 0 or ny < 0 or nx >= w or ny >= h or grid[ny][nx] == 0
                for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
            )
            if touches_bg:
                out[y][x] = 5
    return out


def _refine_down_pose(grid: Grid, *, step: int = 0) -> Grid:
    """Enhance MC Sheik down pose with crisp indigo shinobi tunic, white face mask,
    crimson Sheikah teardrop crest (2/10), gold belt (14/15), and tan arm wraps (3/4)."""
    h, w = len(grid), len(grid[0])
    out = [row[:] for row in grid]
    cx = w // 2
    # Keep top cowl crown bright white (1) with soft periwinkle fold (6) and bright face mask (1)
    for y in range(2, min(6, h)):
        for x in range(3, w - 3):
            if out[y][x] == 6 and y in (3, 4):
                out[y][x] = 1
    for y in range(9, min(12, h)):
        for x in range(4, w - 4):
            if out[y][x] == 6:
                out[y][x] = 1
    # Expressive eyes + dark pupil contrast in face window
    for y in range(6, min(11, h)):
        for x in range(2, w - 2):
            if out[y][x] == 2:
                out[y][x] = 5
    # Convert white lower chest bib (y=13..17) into royal-indigo shinobi tunic (7/6)
    # so the crimson Sheikah teardrop crest pops sharply
    for y in range(13, min(18, h)):
        for x in range(3, w - 3):
            if out[y][x] in (1, 6):
                out[y][x] = 6 if y == 13 else 7
    # Crisp crimson Sheikah teardrop emblem centered on chest (y=14..16)
    crest_coords = [
        (cx - 1, 14, 10), (cx, 14, 10),
        (cx - 1, 15, 2), (cx, 15, 2),
        (cx - 1, 16, 10), (cx, 16, 2),
    ]
    for x, y, val in crest_coords:
        if 0 <= x < w and 0 <= y < h and out[y][x] != 0:
            out[y][x] = val
    # Gold belt clasp + boot cuff trim
    for x in range(cx - 2, cx + 2):
        if 0 <= x < w and 17 < h and out[17][x] not in (0, 5):
            out[17][x] = 14 if cx - 1 <= x <= cx else 15
    # Warm tan/gold arm bandage stripes
    for y in (13, 14, 15, 16):
        if y < h:
            for x in (1, 2, w - 3, w - 2):
                if 0 <= x < w and out[y][x] == 3:
                    out[y][x] = 15 if y == 14 else 3
    return _harmonize_sheik_grid(out)


def _refine_up_pose(donor_grid: Grid, *, walk: bool = False) -> Grid:
    """Enhance MC Sheik up pose with a bound swept-back silver/blonde ninja ponytail & indigo back tunic."""
    h, w = len(donor_grid), len(donor_grid[0])
    out = new_grid(18, 24, 0)
    ox = (18 - w) // 2
    oy = 24 - h
    for y in range(h):
        for x in range(w):
            out[oy + y][ox + x] = donor_grid[y][x]

    # Brighten top cowl crown, shade back tunic cleanly in indigo (7) & periwinkle (6)
    for y in range(4, 7):
        for x in range(5, 13):
            if out[y][x] == 6 and y in (4, 5):
                out[y][x] = 1
    for y in range(13, 20):
        for x in range(4, 14):
            if out[y][x] in (1, 6):
                out[y][x] = 6 if y == 14 else 7

    # Sculpt sleek bound swept-back ponytail (narrow, centered, crimson tie at y=8)
    ponytail = [
        (7, "..kBBBBBBk.."),
        (8, "..kLLRcRLLk."),
        (9, "...kgg1ggk.."),
        (10, "...kogg1ok.."),
        (11, "....kggok..."),
        (12, "....kgg1k..."),
        (13, ".....koook.."),
        (14, "......kkk..."),
    ]
    if walk:
        ponytail = [(yy, "." + row[:-1] if yy >= 11 else row) for yy, row in ponytail]
    for py, pattern in ponytail:
        for dx, ch in enumerate(pattern):
            if ch != ".":
                out[py][3 + dx] = SHEIK_CHAR_MAP[ch]

    # Gold waist sash on back tunic
    for x in range(6, 12):
        if out[18][x] not in (0, 5):
            out[18][x] = 14 if 8 <= x <= 9 else 15
    return _harmonize_sheik_grid(out)


def _refine_side_pose(donor_grid: Grid, *, walk: bool = False) -> Grid:
    """Enhance MC Sheik left-side profile with swept-back silver/blonde ninja ponytail & indigo tunic."""
    h, w = len(donor_grid), len(donor_grid[0])
    out = new_grid(18, 24, 0)
    ox = 1
    oy = 24 - h
    for y in range(h):
        for x in range(w):
            out[oy + y][ox + x] = donor_grid[y][x]

    # Crisp white cowl crown & face mask, indigo tunic wrap
    for y in (2, 3, 4):
        for x in range(3, 10):
            if out[y][x] == 6:
                out[y][x] = 1
    for y in (10, 11, 12):
        for x in range(2, 7):
            if out[y][x] == 6:
                out[y][x] = 1
    for y in range(14, 19):
        for x in range(3, 12):
            if out[y][x] in (1, 6):
                out[y][x] = 6 if y == 14 else 7

    # Sculpt bound swept-back ninja ponytail streaming right-backward from cowl (y=5..11)
    tail_rows = [
        (5, ".........kBBk.."),
        (6, "........kRcRk.."),
        (7, ".......kggg1ok."),
        (8, "......kgggg1ook"),
        (9, ".......kgg1ogok"),
        (10, "........kooook."),
        (11, ".........kkkk.."),
    ]
    if walk:
        tail_rows = [(yy, "." + row[:-1] if yy >= 8 else row) for yy, row in tail_rows]
    for py, pattern in tail_rows:
        for dx, ch in enumerate(pattern):
            if ch != ".":
                out[py][2 + dx] = SHEIK_CHAR_MAP[ch]

    # Crimson Sheikah crest glint on chest front & gold belt cuff
    if out[16][5] not in (0, 5):
        out[16][5] = 2
    if out[17][5] not in (0, 5):
        out[17][5] = 10
    for x in range(5, 10):
        if out[18][x] not in (0, 5):
            out[18][x] = 14 if x == 6 else 15
    return _harmonize_sheik_grid(out)


def _build_sage_scroll_cast(donor: Image.Image) -> Grid:
    """Synthesize Sage / Scroll Cast from MC Sheik's raised-arm harp/cast frame,
    replacing the harp with a rolled golden-tipped Sheikah Scroll & crimson seal."""
    base = _extract_mc_sheik_pose(donor, (19, 100, 40, 122))  # 21x22
    out = new_grid(24, 24, 0)
    oy = 2
    for y in range(len(base)):
        for x in range(len(base[0])):
            out[oy + y][1 + x] = base[y][x]

    # Indigo tunic wrap + crisp white face mask
    for y in range(14, 20):
        for x in range(10, 19):
            if out[y][x] in (1, 6):
                out[y][x] = 6 if y == 14 else 7
    for y in range(10, 13):
        for x in range(10, 16):
            if out[y][x] == 6:
                out[y][x] = 1

    # Clear harp body on left side (x=1..10, y=8..19) and render an unfurled Sheikah Scroll
    for y in range(8, 20):
        for x in range(1, 11):
            out[y][x] = 0
    scroll_art = [
        "kbbggggbbk",
        ".k11cc11k.",
        ".k1LRRL1k.",
        ".k11cR11k.",
        ".k111111k.",
        ".ko1111ok.",
        "kbboooobbk",
        ".kkkkkkkk.",
    ]
    for sy, line in enumerate(scroll_art):
        for sx, ch in enumerate(line):
            if ch != ".":
                out[9 + sy][1 + sx] = SHEIK_CHAR_MAP[ch]
    # Reconnect bandaged casting hand holding the scroll (x=9..11, y=11..15)
    out[11][9] = 4
    out[12][9] = 4
    out[12][10] = 3
    out[13][9] = 15
    out[13][10] = 7

    # Crisp Sheikah chest crest + gold belt
    for x, y, val in ((13, 17, 10), (14, 17, 2), (13, 18, 2), (14, 18, 10)):
        out[y][x] = val
    for x in range(11, 16):
        if out[19][x] not in (0, 5):
            out[19][x] = 14 if 13 <= x <= 14 else 15
    return _harmonize_sheik_grid(out)


def _build_shield_dagger_stance(donor: Image.Image) -> Grid:
    """Synthesize Sheikah Shield / Dagger Stance on the MC Sheik body frame."""
    base = _extract_mc_sheik_pose(donor, (16, 2, 32, 24))  # 16x22
    base = _refine_down_pose(base)
    out = new_grid(24, 24, 0)
    for y in range(len(base)):
        for x in range(len(base[0])):
            out[2 + y][4 + x] = base[y][x]

    # Left hand (viewer left) raised Sheikah buckler / forearm guard (indigo + gold boss)
    guard = [
        ".kkkk.",
        "kgg1gk",
        "koBBRk",
        "koBBok",
        "kLL1Lk",
        ".kkkk.",
    ]
    for gy, line in enumerate(guard):
        for gx, ch in enumerate(line):
            if ch != ".":
                out[13 + gy][1 + gx] = SHEIK_CHAR_MAP[ch]

    # Right hand (viewer right) poised steel kunai / dagger with crimson tassel & gold crossguard
    dagger = [
        "....k1k.",
        "...k1Lk.",
        "..k11k..",
        ".kggk...",
        "kRfk....",
        "kck.....",
    ]
    for dy, line in enumerate(dagger):
        for dx, ch in enumerate(line):
            if ch != ".":
                out[11 + dy][16 + dx] = SHEIK_CHAR_MAP[ch]

    return _harmonize_sheik_grid(out)


def _build_shinobi_crouch(donor: Image.Image) -> Grid:
    """Synthesize low-profile Shinobi Crouch / Vanish Stance in MC Sheik proportions."""
    base = _extract_mc_sheik_pose(donor, (16, 75, 30, 99))  # 14x24
    side = _refine_side_pose(base, walk=False)  # 18x24
    out = new_grid(24, 24, 0)
    # Shift upper torso/head down 2px into a poised shinobi crouch
    for y in range(13):
        for x in range(18):
            if side[y][x] != 0:
                out[y + 3][3 + x] = side[y][x]
    for y in range(14, 24):
        for x in range(18):
            if side[y][x] != 0:
                out[y][3 + x] = side[y][x]
    # Trailing bandaged hand ready on hip + crimson scarf tail
    crouch_acc = [
        (15, 16, 4), (15, 17, 3),
        (14, 18, 2), (14, 19, 10), (15, 19, 10),
    ]
    for py, px, val in crouch_acc:
        out[py][px] = val
    return _harmonize_sheik_grid(out)


def _blit_centered(sheet: Grid, sprite: Grid, cell_x: int, cell_y: int, cell_w: int = 24, cell_h: int = 24) -> None:
    sh, sw = len(sprite), len(sprite[0])
    dx = (cell_w - sw) // 2
    dy = cell_h - sh
    for y in range(sh):
        for x in range(sw):
            v = sprite[y][x]
            if v != 0:
                sheet[cell_y + dy + y][cell_x + dx + x] = v


def build_impa_sheik_sheet() -> tuple[Grid, bytes, dict[str, tuple[int, int, int, int]]]:
    donor = Image.open(MC_SHEIK_PNG)
    sheet = new_grid(128, 64, 0)

    # Row 0 ($00-$0E): 8 x 16x16 Follower-compatible Head/Body blocks
    for col, (_name, pattern) in IMPA_ROW0_BLOCKS.items():
        blk = _parse_block(pattern)
        ox = col * 16
        for y in range(16):
            for x in range(16):
                sheet[y][ox + x] = blk[y][x]

    # Rows 1..3 (y=16..63): Two 24px-tall tile-aligned bands (y=16..39, y=40..63), 5 x 24x24 poses each
    down_idle = _refine_down_pose(_extract_mc_sheik_pose(donor, (16, 2, 32, 24)))
    down_walk1 = _refine_down_pose(_extract_mc_sheik_pose(donor, (1, 1, 15, 24)), step=1)
    down_walk2 = [row[::-1] for row in down_walk1]
    up_idle = _refine_up_pose(_extract_mc_sheik_pose(donor, (16, 27, 32, 49)), walk=False)
    up_walk = _refine_up_pose(_extract_mc_sheik_pose(donor, (1, 26, 15, 49)), walk=True)
    side_idle = _refine_side_pose(_extract_mc_sheik_pose(donor, (16, 75, 30, 99)), walk=False)
    side_walk = _refine_side_pose(_extract_mc_sheik_pose(donor, (1, 75, 15, 99)), walk=True)
    sage_cast = _build_sage_scroll_cast(donor)
    dagger_stance = _build_shield_dagger_stance(donor)
    crouch = _build_shinobi_crouch(donor)

    poses: list[tuple[str, Grid, int, int]] = [
        ("down_idle", down_idle, 0, 16),
        ("down_walk_1", down_walk1, 24, 16),
        ("up_idle", up_idle, 48, 16),
        ("up_walk_1", up_walk, 72, 16),
        ("side_idle", side_idle, 96, 16),
        ("side_walk_1", side_walk, 0, 40),
        ("sage_scroll_cast", sage_cast, 24, 40),
        ("shield_dagger_stance", dagger_stance, 48, 40),
        ("down_walk_2", down_walk2, 72, 40),
        ("shinobi_crouch", crouch, 96, 40),
    ]
    pose_boxes: dict[str, tuple[int, int, int, int]] = {}
    for name, grid, cx, cy in poses:
        _blit_centered(sheet, grid, cx, cy)
        pose_boxes[name] = (cx, cy, 24, 24)

    # Strict validation: no forbidden LW SP4 indices {8, 9, 13}
    for y, row in enumerate(sheet):
        for x, v in enumerate(row):
            if v in LW_SP4_FORBIDDEN:
                raise ValueError(f"Forbidden LW SP4 index {v} at ({x},{y})")

    raw = encode_yaze_4bpp_sheet(sheet)
    return sheet, raw, pose_boxes


def save_impa_bundle(sheet: Grid, raw_4bpp: bytes) -> dict[str, str | int]:
    OUT_NPC_DIR.mkdir(parents=True, exist_ok=True)
    pal_bytes = encode_bgr555_pal(LW_SP4_WORDS)
    strip_pal = make_unique_strip_palette(LW_SP4_WORDS, preferred_indices=LW_SP4_ALLOWED)

    p_4bpp = OUT_NPC_DIR / "impa_4bpp.4bpp"
    p_png = OUT_NPC_DIR / "impa_4bpp_editable.png"
    p_pal = OUT_NPC_DIR / "impa_4bpp_yaze_palette.pal"

    p_4bpp.write_bytes(raw_4bpp)
    save_editable_png(sheet, p_png, strip_pal, include_strip=True)
    p_pal.write_bytes(pal_bytes)

    return {
        "4bpp_path": str(p_4bpp),
        "bytes": len(raw_4bpp),
        "sha256": hashlib.sha256(raw_4bpp).hexdigest(),
    }


def _grid_to_rgba(grid: Grid, *, scale: int = 1, pal_rgb: Sequence[tuple[int, int, int]] = LW_SP4_RGB) -> Image.Image:
    h, w = len(grid), len(grid[0])
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = im.load()
    for y in range(h):
        for x in range(w):
            v = grid[y][x]
            if v != 0:
                px[x, y] = pal_rgb[v] + (255,)
    if scale > 1:
        im = im.resize((w * scale, h * scale), Image.Resampling.NEAREST)
    return im


def _crop_grid(grid: Grid, x0: int, y0: int, w: int, h: int) -> Grid:
    return [row[x0 : x0 + w] for row in grid[y0 : y0 + h]]


def _assemble_row0_follower(row0_grid: Grid, head_idx: int, body_idx: int) -> Grid:
    """Assemble legacy Follower/Sprite 16x16 Head + Body stack (`y_head=0`, `y_body=10`)."""
    out = new_grid(24, 26, 0)
    bx0, by0 = body_idx * 16, 0
    for y in range(16):
        for x in range(16):
            v = row0_grid[by0 + y][bx0 + x]
            if v != 0:
                out[10 + y][4 + x] = v
    hx0, hy0 = head_idx * 16, 0
    for y in range(16):
        for x in range(16):
            v = row0_grid[hy0 + y][hx0 + x]
            if v != 0:
                out[y][4 + x] = v
    return out


def build_proof_board(impa_sheet: Grid, pose_boxes: dict[str, tuple[int, int, int, int]], out_path: Path) -> None:
    donor = Image.open(MC_SHEIK_PNG).convert("RGBA")
    spr64_im = Image.open(SPR64_PNG)
    spx = spr64_im.load()
    spr64_grid = [[spx[x, y] for x in range(128)] for y in range(32)]

    zelda_grid = decode_yaze_4bpp_sheet(ZELDA_4BPP.read_bytes(), 128)
    old_impa_grid = decode_yaze_4bpp_sheet(OLD_IMPA_4BPP.read_bytes(), 64) if OLD_IMPA_4BPP.is_file() else spr64_grid

    canvas = Image.new("RGBA", (1340, 960), (18, 22, 32, 255))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()

    def _txt(x: int, y: int, s: str, col=(236, 242, 250)) -> None:
        draw.text((x, y), s, fill=col, font=font)

    def _box(x0: int, y0: int, x1: int, y1: int, fill=(26, 32, 44, 255), outline=(64, 78, 108, 255)) -> None:
        draw.rectangle([x0, y0, x1, y1], fill=fill, outline=outline, width=1)

    _txt(20, 12, "IMPA 4BPP: MC SHEIK-STYLE REDESIGN (impa_4bpp.4bpp | 4,096 B | LW SP4 UNIVERSAL)", (255, 224, 130))
    _txt(20, 28, "Feedback fix: replaced nursemaid ImpaSprites.gif base with authentic MC Sheik base (wrapped cowl, face mask, indigo tunic, crimson crest, ponytail)", (180, 198, 224))

    # LW SP4 Palette Bar
    _box(20, 48, 1320, 90)
    _txt(30, 58, "LW SP4 PAL:", (205, 215, 232))
    for idx in range(16):
        r, g, b = LW_SP4_RGB[idx]
        is_forb = idx in LW_SP4_FORBIDDEN
        sx = 124 + idx * 74
        draw.rectangle([sx, 54, sx + 62, 74], fill=(r, g, b, 255), outline=(225, 95, 95) if is_forb else (120, 134, 156))
        tcol = (242, 242, 242) if (r + g + b) < 380 else (18, 18, 18)
        draw.text((sx + 6, 58), f"{idx:X}{'*' if is_forb else ''}", fill=tcol, font=font)
        draw.text((sx + 4, 77), f"#{r:02X}{g:02X}{b:02X}", fill=(210, 110, 110) if is_forb else (150, 162, 180), font=font)

    # Top 3-Column Comparison:
    # Col 1: 3BPP Before (spr64.png) + MC Sheik Donor Reference
    _box(20, 102, 430, 496, outline=(120, 96, 86))
    _txt(32, 112, "1. BEFORE (3BPP spr64) + MC SHEIK DONOR", (235, 180, 160))
    _txt(32, 134, "3BPP Row 0 (Data/graphics/spr64.png):", (195, 200, 215))
    draw.rectangle([32, 152, 416, 200], fill=(38, 44, 58, 255), outline=(88, 96, 116, 255))
    s64_3x = _grid_to_rgba(spr64_grid[:16], scale=3)
    canvas.paste(s64_3x, (32, 152), s64_3x)
    for i, (lbl, h_i, b_i) in enumerate((("3BPP D", 0, 5), ("3BPP U", 1, 6), ("3BPP S", 2, 3))):
        sp = _assemble_row0_follower(spr64_grid, h_i, b_i)
        px = 40 + i * 124
        draw.rectangle([px, 212, px + 108, 302], fill=(56, 110, 48, 255), outline=(76, 98, 80, 255))
        s3 = _grid_to_rgba(sp, scale=3)
        canvas.paste(s3, (px + 18, 218), s3)
        _txt(px + 28, 306, lbl, (210, 215, 225))

    _txt(32, 330, "Donor Base: Sheik (The Minish Cap-Style).png", (160, 215, 255))
    donor_crops = [
        ("Down", (16, 2, 32, 24)),
        ("Up", (16, 27, 32, 49)),
        ("Side", (16, 75, 30, 99)),
        ("Harp/Cast", (19, 100, 40, 122)),
    ]
    for i, (lbl, box) in enumerate(donor_crops):
        sub = donor.crop(box)
        spx = sub.load()
        for yy in range(sub.height):
            for xx in range(sub.width):
                if spx[xx, yy][:3] == MC_SHEIK_BG:
                    spx[xx, yy] = (0, 0, 0, 0)
        up = sub.resize((sub.width * 3, sub.height * 3), Image.Resampling.NEAREST)
        dx = 36 + i * 96
        draw.rectangle([dx, 350, dx + 84, 434], fill=(42, 52, 72, 255), outline=(74, 92, 124, 255))
        canvas.paste(up, (dx + (84 - up.width) // 2, 430 - up.height), up)
        _txt(dx + 16, 440, lbl, (190, 215, 240))

    # Col 2: Old Mistake (ImpaSprites.gif-style wrong Impa)
    _box(446, 102, 740, 496, outline=(168, 86, 86))
    _txt(458, 112, "2. OLD MISTAKE (Rejected v1)", (255, 138, 138))
    _txt(458, 134, "Wrong base (ImpaSprites.gif nursemaid):", (220, 175, 175))
    old_poses = [
        ("Old Down", (0, 32)),
        ("Old Up", (32, 32)),
        ("Old Side", (64, 32)),
        ("Old Sage", (96, 32)),
    ]
    for i, (lbl, (cx, cy)) in enumerate(old_poses):
        bx = 464 + (i % 2) * 132
        by = 160 + (i // 2) * 144
        draw.rectangle([bx, by, bx + 118, by + 132], fill=(56, 110, 48, 255), outline=(120, 74, 74, 255))
        cell = _crop_grid(old_impa_grid, cx, cy, 32, 32)
        c3 = _grid_to_rgba(cell, scale=3)
        canvas.paste(c3, (bx + 11, by + 18), c3)
        _txt(bx + 26, by + 112, lbl, (240, 200, 200))
    _txt(458, 460, "Blocky 16x16 stack, blue hair, wrong silhouette", (230, 155, 155))

    # Col 3: New MC Sheik Impa (Row 0 + Rows 1..3)
    _box(756, 102, 1320, 496, outline=(86, 172, 128))
    _txt(768, 112, "3. NEW MC SHEIK IMPA (impa_4bpp.4bpp | 4,096 B)", (145, 245, 190))
    _txt(768, 134, "Row 0 ($00-$0E) Follower 16x16 Compatibility (3x):", (175, 232, 200))
    draw.rectangle([768, 152, 1152, 200], fill=(38, 46, 60, 255), outline=(86, 148, 118, 255))
    r0_3x = _grid_to_rgba(impa_sheet[:16], scale=3)
    canvas.paste(r0_3x, (768, 152), r0_3x)
    # Show assembled Row 0 follower Down/Side right next to Row 0 strip
    for i, (lbl, h_i, b_i) in enumerate((("R0 D", 0, 5), ("R0 S", 2, 3))):
        sp = _assemble_row0_follower(impa_sheet, h_i, b_i)
        draw.rectangle([1166 + i * 74, 152, 1234 + i * 74, 230], fill=(58, 122, 50, 255), outline=(86, 148, 118, 255))
        s2 = _grid_to_rgba(sp, scale=2)
        canvas.paste(s2, (1176 + i * 74, 166), s2)
        _txt(1182 + i * 74, 214, lbl, (235, 248, 240))

    _txt(768, 242, "Rows 1..3 Full MC-Scale Sheikah Poses (3x):", (175, 232, 200))
    show_poses = [
        ("Down", "down_idle"),
        ("Up", "up_idle"),
        ("Side", "side_idle"),
        ("Scroll Cast", "sage_scroll_cast"),
        ("Dagger Guard", "shield_dagger_stance"),
    ]
    for i, (lbl, key) in enumerate(show_poses):
        px, py, pw, ph = pose_boxes[key]
        cell = _crop_grid(impa_sheet, px, py, pw, ph)
        bx = 768 + i * 108
        draw.rectangle([bx, 264, bx + 100, 366], fill=(58, 122, 50, 255), outline=(86, 148, 118, 255))
        draw.ellipse([bx + 22, 336, bx + 78, 350], fill=(24, 34, 20, 140))
        c3 = _grid_to_rgba(cell, scale=3)
        canvas.paste(c3, (bx + 14, 274), c3)
        _txt(bx + 10, 372, lbl, (215, 245, 225))

    _txt(768, 400, "Full 128x64 Sheet (1x):", (200, 220, 238))
    impa_1x = _grid_to_rgba(impa_sheet, scale=1)
    draw.rectangle([768, 418, 768 + 128, 418 + 64], fill=(38, 46, 62, 255), outline=(90, 110, 140, 255))
    canvas.paste(impa_1x, (768, 418), impa_1x)
    _txt(914, 422, "- Indigo tunic (6/7) + Crimson Sheikah crest (2/10)", (210, 230, 235))
    _txt(914, 440, "- White cowl & cloth mask (1/6/5) + expressive eyes", (210, 230, 235))
    _txt(914, 458, "- Tan/gold wraps, belt & boots (3/4/14/15) + ponytail", (210, 230, 235))
    _txt(914, 476, "- 0 forbidden indices {8,9,13}; 4,096 B exact", (155, 238, 195))

    # Bottom Section: Side-by-Side Scale & Style Parity vs Approved Zelda Hybrid (4x)
    _box(20, 512, 1320, 942, fill=(38, 86, 44, 255), outline=(92, 152, 108, 255))
    _txt(34, 524, "SIDE-BY-SIDE SCALE & STYLE PARITY: APPROVED ZELDA HYBRID vs NEW MC SHEIK IMPA (4x ON OVERWORLD GRASS & STONE | SINGLE LW SP4 PALETTE)", (255, 248, 215))

    z_down = _crop_grid(zelda_grid, 0, 0, 32, 32)
    z_up = _crop_grid(zelda_grid, 96, 0, 32, 32)
    z_side = _crop_grid(zelda_grid, 32, 32, 32, 32)
    z_bow = _crop_grid(zelda_grid, 32, 64, 32, 32)

    i_down = _crop_grid(impa_sheet, *pose_boxes["down_idle"])
    i_up = _crop_grid(impa_sheet, *pose_boxes["up_idle"])
    i_side = _crop_grid(impa_sheet, *pose_boxes["side_idle"])
    i_cast = _crop_grid(impa_sheet, *pose_boxes["sage_scroll_cast"])
    i_dag = _crop_grid(impa_sheet, *pose_boxes["shield_dagger_stance"])
    i_cr = _crop_grid(impa_sheet, *pose_boxes["shinobi_crouch"])

    strip_items = [
        ("Zelda Down", z_down, False),
        ("Impa Down", i_down, False),
        ("Zelda Up", z_up, True),
        ("Impa Up", i_up, True),
        ("Zelda Side", z_side, False),
        ("Impa Side", i_side, False),
        ("Zelda Bow", z_bow, True),
        ("Impa Scroll", i_cast, True),
        ("Impa Dagger", i_dag, False),
        ("Impa Crouch", i_cr, True),
    ]
    for idx, (lbl, cell, is_stone) in enumerate(strip_items):
        bx = 36 + idx * 128
        by = 554
        bg = (98, 102, 118, 255) if is_stone else (68, 138, 48, 255)
        draw.rectangle([bx, by, bx + 118, by + 168], fill=bg, outline=(42, 54, 68, 255))
        draw.ellipse([bx + 22, by + 132, bx + 96, by + 148], fill=(22, 30, 20, 140))
        img4 = _grid_to_rgba(cell, scale=4)
        oy = by + 16 if len(cell) == 32 else by + 44
        ox = bx + (118 - img4.width) // 2
        canvas.paste(img4, (ox, oy), img4)
        _txt(bx + 16, by + 150, lbl, (248, 250, 252))

    # Full 128x64 Sheet at 2x in bottom-left + Walk frames check
    _txt(36, 742, "FULL impa_4bpp.4bpp SHEET (128x64 @ 2x):", (230, 245, 225))
    impa_25x = _grid_to_rgba(impa_sheet, scale=2)
    draw.rectangle([36, 760, 36 + 256, 760 + 128], fill=(28, 34, 46, 255), outline=(96, 120, 148, 255))
    canvas.paste(impa_25x, (36, 760), impa_25x)
    _txt(312, 766, "ALL 10 ROWS 1..3 POSES (2x):", (240, 245, 225))
    all_names = [
        ("Down", "down_idle"),
        ("WalkD1", "down_walk_1"),
        ("Up", "up_idle"),
        ("WalkU", "up_walk_1"),
        ("Side", "side_idle"),
        ("WalkS", "side_walk_1"),
        ("Scroll", "sage_scroll_cast"),
        ("Dagger", "shield_dagger_stance"),
        ("WalkD2", "down_walk_2"),
        ("Crouch", "shinobi_crouch"),
    ]
    for i, (lbl, k) in enumerate(all_names):
        px, py, pw, ph = pose_boxes[k]
        cell = _crop_grid(impa_sheet, px, py, pw, ph)
        cx = 312 + i * 96
        draw.rectangle([cx, 790, cx + 88, 868], fill=(44, 58, 72, 255), outline=(86, 114, 134, 255))
        c3 = _grid_to_rgba(cell, scale=3)
        canvas.paste(c3, (cx + 8, 794), c3)
        _txt(cx + 18, 874, lbl, (230, 245, 235))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify round-trip & palette bounds only")
    parser.add_argument("--proof", type=Path, default=DEFAULT_PROOF_PATH)
    args = parser.parse_args()

    sheet, raw, pose_boxes = build_impa_sheik_sheet()
    if not args.check:
        info = save_impa_bundle(sheet, raw)
        build_proof_board(sheet, pose_boxes, args.proof)
        print(f"Wrote {info['4bpp_path']} ({info['bytes']} B, sha256={info['sha256']})")
        print(f"Wrote proof board: {args.proof}")

    assert len(raw) == 4096
    assert decode_yaze_4bpp_sheet(raw, 64) == sheet
    print("MC Sheik Impa 4BPP check PASS (4096 B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
