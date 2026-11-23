#!/usr/bin/env python3
"""Deterministic builder and Yaze round-trip tool for Lane 6 (abyss-gbc-items-fx).

Generates Yaze-editable 4BPP Sword tiers (L1-L4) and 3BPP LC-LZ2 Common Items,
Rods, Pickups, and Combat/Enemy FX overlays strictly for the Eon Abyss
(`SavedWorld == #$40`) in Bank $6E (`$6EA000..$6EFFFF`).

Authentic GBC Source Art Credits (ZERO procedural/invented pixels):
  - Nintendo / Capcom: The Legend of Zelda: Oracle of Ages & Oracle of Seasons
  - oracles-disasm (github.com/Stewmath/oracles-disasm): raw 2bpp sprite & item rips
  - Mister Mike: HUD & Gear.png, Playable Characters - Link.png (True Colors)
  - Darth RPG: Effects.png, Time Travel SFX.png

Outputs under Data/graphics/editable/abyss_gbc_items_fx/:
  - abyss_sword_l{1..4}_editable.png  (128x40 indexed PNG with 8px 16-swatch strip)
  - abyss_sword_l{1..4}_yaze_4bpp.bin (2,048 B linear Yaze GraphicsScratchView page)
  - abyss_sword_l{1..4}.pal           (32 B little-endian SNES BGR555 SP-5 palette)
  - abyss_sword_l{1..4}.4bpp          (768 B compiled 24-tile GFX_SWORD payload)
  - abyss_spr{00,06,0a,0b,5e,5f,60}_*.txt           (32x128 3bpp sheet_codec text grid)
  - abyss_spr{00,06,0a,0b,5e,5f,60}_*.lz2           (LC-LZ2 compressed 3bpp payload)
  - abyss_spr{00,06,0a,0b,5e,5f,60}_*_editable.png  (128x40 indexed PNG w/ 8px strip)
  - abyss_gbc_items_fx_data.asm                     (Bank $6E incbin data + pointer table)
  - manifest.json                                   (SHA-256 + byte budget metadata)

Usage:
  python3 Scripts/Generate/build_abyss_gbc_items_fx.py --build --base-rom <rom.sfc> [--preview OUT.png]
  python3 Scripts/Generate/build_abyss_gbc_items_fx.py --from-png
  python3 Scripts/Generate/build_abyss_gbc_items_fx.py --check
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sys
from typing import Callable, Sequence

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[2]
GEN_DIR = REPO_ROOT / "Scripts" / "Generate"
if str(GEN_DIR) not in sys.path:
    sys.path.insert(0, str(GEN_DIR))

import lz2  # noqa: E402
import sheet_codec  # noqa: E402
import sheet_table  # noqa: E402
import yaze_4bpp_kit as y4  # noqa: E402

OUT_DIR = REPO_ROOT / "Data" / "graphics" / "editable" / "abyss_gbc_items_fx"
DISASM_ROOT = Path("/Users/scawful/src/third_party/oracles-disasm")
GBC_ROOT = Path("/Users/scawful/Documents/Zelda/Graphics/oracle/gbc")

DATA_ASM_PATH = OUT_DIR / "abyss_gbc_items_fx_data.asm"
MANIFEST_PATH = OUT_DIR / "manifest.json"
BANK6E_CODE_START = 0x6EA000
BANK6E_LIMIT = 0x6F0000
BANK6E_MAX_DATA_BYTES = 18000  # Leave >6.5 KB inside $6EA000..$6EFFFF for ASM dispatch

Grid = list[list[int]]
Rgb = tuple[int, int, int]

# ---------------------------------------------------------------------------
# Authentic Eon Abyss Sprite Palettes (verified on base_c48c854f.sfc Set 4..7,
# Core/patches.asm PaletteData_sword, and Items/mirror_shield_palette.asm)
# ---------------------------------------------------------------------------

# SP-1 DW ($1BD218 Set 4): C1=White, C2=Red, C3=Olive, C4=Tan, C5=Outline, C6=Gold, C7=Orange
SP1_DW_WORDS: tuple[int, ...] = (
    0x0000, 0x7FFF, 0x08D9, 0x1A2F, 0x32F5, 0x14A5, 0x133F, 0x19DF,
    0x0000, 0x7FFF, 0x1979, 0x14B6, 0x39DC, 0x14A5, 0x66F7, 0x45EF,
)

# SP-2 DW ($1BD218 Set 5): C1=White, C2=Teal, C3=Blue, C4=LtCyan, C5=Outline, C6=Seafoam, C7=DkTeal
SP2_DW_WORDS: tuple[int, ...] = (
    0x0000, 0x7FFF, 0x2DC4, 0x66CF, 0x7FD5, 0x14A5, 0x5F50, 0x468A,
    0x0000, 0x7FFF, 0x5A1F, 0x55AA, 0x76B2, 0x14A5, 0x2ADF, 0x1597,
)

# SP-5 Sword Tiers (L1..L4 C9..C11 + GBC Iron/Wooden Shield C12..C15; C13 = dark outline)
SWORD_PALETTES_BGR555: dict[int, tuple[int, ...]] = {
    1: (
        0x0000, 0x7FFF, 0x17FF, 0x7F52, 0x216E, 0x14A5, 0x0000, 0x0000,
        0x0000, 0x7FFF, 0x6252, 0x5E2D, 0x379F, 0x0865, 0x15F9, 0x08EF,
    ),
    2: (
        0x0000, 0x7FFF, 0x17FF, 0x7F52, 0x216E, 0x14A5, 0x0000, 0x0000,
        0x0000, 0x32EA, 0x67F8, 0x19F6, 0x7BDE, 0x1CA4, 0x6ECE, 0x4947,
    ),
    3: (
        0x0000, 0x7FFF, 0x17FF, 0x7F52, 0x216E, 0x14A5, 0x0000, 0x0000,
        0x0000, 0x093B, 0x169F, 0x7E8D, 0x7BDE, 0x1CA4, 0x6ECE, 0x4947,
    ),
    4: (
        0x0000, 0x7FFF, 0x17FF, 0x7F52, 0x216E, 0x14A5, 0x0000, 0x0000,
        0x7B13, 0x7E4E, 0x6FF4, 0x1CF5, 0x373C, 0x18A5, 0x7FFE, 0x5589,
    ),
}

# GFX_SWORD ($7E9000..$7E92FF): 24 tiles = row 0 (0..11, 96x8) + row 1 (12..23, 96x8).
SWORD_BLOCKS: tuple[y4.BlockSpec, ...] = (
    y4.BlockSpec(
        name="sword_top_row",
        src_offset=0x000,
        sheet_x=0,
        sheet_y=0,
        width=96,
        height=8,
        allowed_indices=(0, 9, 10, 11, 13),
    ),
    y4.BlockSpec(
        name="sword_bot_row",
        src_offset=0x180,
        sheet_x=0,
        sheet_y=8,
        width=96,
        height=8,
        allowed_indices=(0, 9, 10, 11, 13),
    ),
)
SWORD_COMPILED_BYTES = 24 * y4.TILE_BYTES_4BPP  # 768 B
SWORD_ALLOWED = (0, 9, 10, 11, 13)


@dataclass(frozen=True)
class SheetSpec:
    global_id: int
    slug: str
    label: str
    asm_label: str
    palette_words: tuple[int, ...]
    composer: Callable[[Grid], None]
    compressed: bool = True


# ---------------------------------------------------------------------------
# Low-level Donor Extraction & Pixel Mapping Helpers (Zero Invented Art)
# ---------------------------------------------------------------------------
def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_disasm(rel: str, *, bg_is_white: bool | None = None) -> Grid:
    """Load an authentic 2bpp-like PNG from oracles-disasm into semantic 0..3:
    0 = transparent background, 1 = white/highlight, 2 = mid/accent, 3 = dark outline.
    """
    path = DISASM_ROOT / rel
    if not path.exists():
        raise FileNotFoundError(f"Missing oracles-disasm GBC donor: {path}")
    im = Image.open(path)
    gray = im.convert("L")
    w, h = gray.size
    if bg_is_white is None:
        # Inspect palette[0] / top-left corner brightness cleanly
        corner = gray.getpixel((0, 0))
        bg_is_white = corner > 210
    out = [[0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            v = gray.getpixel((x, y))
            if bg_is_white:
                if v > 210:
                    out[y][x] = 0
                elif v > 130:
                    out[y][x] = 1
                elif v > 40:
                    out[y][x] = 2
                else:
                    out[y][x] = 3
            else:
                if v < 40:
                    out[y][x] = 0
                elif v < 130:
                    out[y][x] = 3
                elif v < 210:
                    out[y][x] = 2
                else:
                    out[y][x] = 1
    return out


def _load_gbc_flood(
    filename: str,
    x0: int,
    y0: int,
    w: int,
    h: int,
    color_map: dict[Rgb, int],
    *,
    bg_colors: set[Rgb] | None = None,
    seed_border: bool = True,
) -> Grid:
    """Extract an exact True-Colors crop from Documents/Zelda/Graphics/oracle/gbc/
    by flood-filling contiguous exterior backdrop pixels to 0 without erasing
    enclosed interior white highlights.
    """
    path = GBC_ROOT / filename
    if not path.exists():
        raise FileNotFoundError(f"Missing GBC sprite sheet: {path}")
    im = Image.open(path).convert("RGB").crop((x0, y0, x0 + w, y0 + h))
    px = im.load()
    if bg_colors is None:
        bg_colors = {(0, 128, 0), (255, 255, 255), (0, 0, 0)}
    bg_mask = [[False] * w for _ in range(h)]
    q: list[tuple[int, int]] = []
    if seed_border:
        for sx in range(w):
            q.append((sx, 0))
            q.append((sx, h - 1))
        for sy in range(h):
            q.append((0, sy))
            q.append((w - 1, sy))
    else:
        q.append((0, 0))
    while q:
        cx, cy = q.pop()
        if not (0 <= cx < w and 0 <= cy < h) or bg_mask[cy][cx]:
            continue
        if px[cx, cy] in bg_colors:
            bg_mask[cy][cx] = True
            q.extend(((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)))
    out = [[0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            if bg_mask[y][x]:
                out[y][x] = 0
            else:
                rgb = px[x, y]
                if rgb not in color_map:
                    raise ValueError(f"Unmapped GBC RGB {rgb} at ({x0 + x},{y0 + y}) in {filename}")
                out[y][x] = color_map[rgb]
    return out


def _crop(
    src: Grid,
    x0: int,
    y0: int,
    w: int,
    h: int,
    *,
    hflip: bool = False,
    vflip: bool = False,
    rot90cw: bool = False,
) -> Grid:
    rows: Grid = []
    for dy in range(h):
        sy = y0 + (h - 1 - dy if vflip else dy)
        row: list[int] = []
        for dx in range(w):
            sx = x0 + (w - 1 - dx if hflip else dx)
            row.append(src[sy][sx])
        rows.append(row)
    if rot90cw:
        rw, rh = len(rows[0]), len(rows)
        rows = [[rows[rh - 1 - x][y] for x in range(rh)] for y in range(rw)]
    return rows


def _remap(blk: Grid, pmap: dict[int, int]) -> Grid:
    return [[pmap[v] for v in row] for row in blk]


def _blank(w: int, h: int) -> Grid:
    return [[0] * w for _ in range(h)]


def _paste(
    dst: Grid,
    dx0: int,
    dy0: int,
    src: Grid,
    *,
    clip_w: int = 128,
    clip_h: int = 32,
    transparent_only: bool = False,
) -> None:
    for sy, row in enumerate(src):
        dy = dy0 + sy
        if not (0 <= dy < clip_h):
            continue
        for sx, val in enumerate(row):
            dx = dx0 + sx
            if not (0 <= dx < clip_w):
                continue
            if transparent_only and val == 0:
                continue
            dst[dy][dx] = val


def _clear(grid: Grid, x0: int, y0: int, w: int, h: int) -> None:
    gh = len(grid)
    gw = len(grid[0]) if gh else 0
    for y in range(max(0, y0), min(gh, y0 + h)):
        for x in range(max(0, x0), min(gw, x0 + w)):
            grid[y][x] = 0


def _clear_tiles(grid: Grid, tiles: Sequence[int]) -> None:
    for t in tiles:
        _clear(grid, (t % 16) * 8, (t // 16) * 8, 8, 8)


def _put_tile(dst: Grid, tile_idx: int, tile_8x8: Grid, *, cols: int = 16) -> None:
    assert len(tile_8x8) == 8 and len(tile_8x8[0]) == 8
    tx = (tile_idx % cols) * 8
    ty = (tile_idx // cols) * 8
    _paste(dst, tx, ty, tile_8x8, clip_w=cols * 8, clip_h=len(dst))


def _tile(src: Grid, tile_x: int, tile_y: int = 0, **kw) -> Grid:
    return _crop(src, tile_x * 8, tile_y * 8, 8, 8, **kw)


# ---------------------------------------------------------------------------
# L1-L4 GBC Sword 24-Tile Sheet Builder (GFX_SWORD $7E9000..$7E92FF)
# Tiles 0..11 = top row (96x8), Tiles 12..23 = bot row (96x8)
# Mapping verified against $00:849C SWORDCHR(0..7) and $0D:839B OAM poses:
#   [0, 12]  = Vertical UP blade+hilt (SWORDCHR=0, H/V-flipped by OAM for DOWN)
#   [1, 13]  = Slash Arc wide curve (SWORDCHR=0/1)
#   [2, 14]  = 45-deg Diagonal blade/hilt (SWORDCHR=1)
#   [3, 4]   = Slash top-left curve + Down-hilt spark (SWORDCHR=2 top)
#   [15, 16] = Horizontal LEFT blade+hilt centered (SWORDCHR=3 AND SWORDCHR=2 bot)
#   [5..11, 17..23] = Swing/Spin intermediate blade, arc, and diagonal hilt tiles
# ---------------------------------------------------------------------------
def _build_sword_grid(level: int) -> Grid:
    """Build a 128x32 4BPP pixel grid for GBC Sword level `level` (1..4)."""
    sw = _load_disasm("gfx/common/spr_swords.png", bg_is_white=False)
    wind = _load_disasm("gfx_compressible/seasons/spr_windmill_l2sword.png", bg_is_white=False)
    hud_big_v = _load_gbc_flood(
        "Game Boy _ GBC - The Legend of Zelda_ Oracle of Seasons - Miscellaneous - HUD & Gear.png",
        619, 198, 8, 22,
        {(0, 0, 0): 3, (255, 123, 8): 2, (255, 214, 140): 1, (255, 255, 255): 1},
        bg_colors={(0, 128, 0), (255, 255, 255)},
    )
    hud_big_arc = _load_gbc_flood(
        "Game Boy _ GBC - The Legend of Zelda_ Oracle of Seasons - Miscellaneous - HUD & Gear.png",
        628, 205, 16, 16,
        {(0, 0, 0): 3, (255, 123, 8): 2, (255, 214, 140): 1, (255, 255, 255): 1},
        bg_colors={(0, 128, 0), (255, 255, 255)},
    )
    hud_big_h = _load_gbc_flood(
        "Game Boy _ GBC - The Legend of Zelda_ Oracle of Seasons - Miscellaneous - HUD & Gear.png",
        646, 212, 23, 8,
        {(0, 0, 0): 3, (255, 123, 8): 2, (255, 214, 140): 1, (255, 255, 255): 1},
        bg_colors={(0, 128, 0), (255, 255, 255)},
    )

    # Palette index assignment per tier (SP-5 C9..C11 + C13 dark outline):
    #   L1 Fighter:    hi=9  ($7FFF), mid=10 ($6252), hilt=11 ($5E2D), dark=13 ($0865)
    #   L2 Meadow:     hi=10 ($67F8), mid=9  ($32EA), hilt=11 ($19F6), dark=13 ($1CA4)
    #   L3 Greatblade: hi=10 ($169F), mid=9  ($093B), hilt=11 ($7E8D), dark=13 ($1CA4)
    #   L4 Master:     hi=10 ($6FF4), mid=9  ($7E4E), hilt=11 ($1CF5), dark=13 ($18A5)
    if level == 1:
        hi, mid, hilt, dark = 9, 10, 11, 13
    else:
        hi, mid, hilt, dark = 10, 9, 11, 13

    blade_map = {0: 0, 1: hi, 2: mid, 3: dark}
    hilt_map = {0: 0, 1: mid, 2: hilt, 3: dark}

    if level == 1:
        # Crisp L1 GBC Hero's Sword from spr_swords cols 0..4
        v_top = _remap(_tile(sw, 2, 0), blade_map)
        v_bot = _remap(_tile(sw, 2, 1), hilt_map)
        h_tip = _remap(_tile(sw, 0, 1), blade_map)
        h_hilt = _remap(_tile(sw, 1, 1), hilt_map)
        arc_tl = _remap(_tile(sw, 3, 0), blade_map)
        arc_tr = _remap(_tile(sw, 4, 0), blade_map)
        arc_bl = _remap(_tile(sw, 3, 1), blade_map)
        arc_br = _remap(_tile(sw, 4, 1), hilt_map)
    elif level == 2:
        # L2 Noble / Meadow Blade from spr_swords L2 cols 5..11 + spr_windmill_l2sword
        v_top = _remap(_tile(sw, 11, 0), blade_map)
        v_bot = _remap(_tile(sw, 11, 1), hilt_map)
        h_tip = _remap(_tile(sw, 6, 1), blade_map)
        h_hilt = _remap(_tile(sw, 7, 1), hilt_map)
        arc_tl = _remap(_tile(sw, 8, 0), blade_map)
        arc_tr = _remap(_tile(sw, 9, 0), blade_map)
        arc_bl = _remap(_tile(sw, 8, 1), blade_map)
        arc_br = _remap(_tile(sw, 9, 1), hilt_map)
    elif level == 3:
        # L3 Heavy Greatblade: authentic wide Biggoron's Sword from HUD & Gear True Colors
        v_top = _remap(_crop(hud_big_v, 0, 2, 8, 8), blade_map)
        v_bot = _remap(_crop(hud_big_v, 0, 14, 8, 8), hilt_map)
        h_tip = _remap(_crop(hud_big_h, 0, 0, 8, 8), blade_map)
        h_hilt = _remap(_crop(hud_big_h, 15, 0, 8, 8), hilt_map)
        arc_tl = _remap(_crop(hud_big_arc, 0, 0, 8, 8), blade_map)
        arc_tr = _remap(_crop(hud_big_arc, 8, 0, 8, 8), blade_map)
        arc_bl = _remap(_crop(hud_big_arc, 0, 8, 8, 8), blade_map)
        arc_br = _remap(_crop(hud_big_arc, 8, 8, 8, 8), hilt_map)
    else:
        # L4 Master Sword: wide blade + ornate windmill L2/Master guard + wide slash arcs
        v_top = _remap(_tile(wind, 14, 0), blade_map)
        v_bot = _remap(_tile(wind, 14, 1), hilt_map)
        h_tip = _remap(_tile(sw, 5, 1), blade_map)
        h_hilt = _remap(_tile(sw, 7, 1), hilt_map)
        arc_tl = _remap(_tile(sw, 8, 0), blade_map)
        arc_tr = _remap(_tile(sw, 9, 0), blade_map)
        arc_bl = _remap(_tile(sw, 8, 1), blade_map)
        arc_br = _remap(_tile(sw, 9, 1), hilt_map)

    # Diagonal & horizontal swing variations derived purely via 90-deg / H / V transforms
    # of our exact 8x8 donor tiles (no invented pixel shapes).
    h_tip_flip = _crop(h_tip, 0, 0, 8, 8, hflip=True)
    v_top_flip = _crop(v_top, 0, 0, 8, 8, vflip=True)
    v_bot_flip = _crop(v_bot, 0, 0, 8, 8, vflip=True)
    arc_tr_h = _crop(arc_tr, 0, 0, 8, 8, hflip=True)
    arc_bl_v = _crop(arc_bl, 0, 0, 8, 8, vflip=True)
    arc_tl_v = _crop(arc_tl, 0, 0, 8, 8, vflip=True)
    arc_br_h = _crop(arc_br, 0, 0, 8, 8, hflip=True)

    # Build 24 linear tiles laid out into Yaze 128x32 sheet (rows y=0..7, y=8..15, cols 0..11)
    # Match vanilla GFX_SWORD ($7E9000..$7E92FF) per-cell OAM geometry cleanly:
    # horizontal blade/hilt sit strictly in bot_tiles[3..4] ($13..$14) with empty upper tiles
    # so no stray vertical hilt or double blade appears above Link's head mid-swing.
    slash_tail = _blank(8, 8)
    _paste(slash_tail, 0, 0, _crop(arc_bl, 0, 0, 3, 8))
    grid = _blank(128, 32)
    top_tiles = [
        v_top,        # 0:  SWORDCHR=0 top ($9000) -> UP blade
        arc_tr,       # 1:  SWORDCHR=1 top-L     -> diagonal slash arc
        arc_tl,       # 2:  SWORDCHR=1 top-R     -> diagonal upper-left blade
        _blank(8, 8), # 3:  SWORDCHR=2/3 top-L   -> clear above horizontal sword
        _blank(8, 8), # 4:  SWORDCHR=2/3 top-R   -> clear above horizontal hilt
        v_top,        # 5:  SWORDCHR=4 top-L     -> nearly-vertical UP blade
        arc_tl,       # 6:  SWORDCHR=4/5 top     -> diagonal NW blade
        _crop(arc_tr, 0, 0, 8, 8),  # 7: SWORDCHR=5 top-R -> upper sweep arc
        arc_tr_h,     # 8:  SWORDCHR=6 top-L     -> diagonal NE sweep
        _blank(8, 8), # 9:  SWORDCHR=6 top-R     -> clear above horizontal-right
        arc_tr_h,     # 10: SWORDCHR=7 top-L     -> spin slash sweep
        v_top,        # 11: SWORDCHR=7 top-R     -> vertical poke blade
    ]
    bot_tiles = [
        v_bot,        # 12: SWORDCHR=0 bot ($9180) -> UP guard+hilt
        slash_tail,   # 13: SWORDCHR=1 bot-L     -> slim slash trail tail
        arc_br,       # 14: SWORDCHR=1 bot-R     -> diagonal hilt lower
        h_tip,        # 15: SWORDCHR=3 top-L ($91E0) -> Horiz LEFT blade
        h_hilt,       # 16: SWORDCHR=3 top-R ($9200) -> Horiz LEFT hilt
        v_bot,        # 17: SWORDCHR=4 bot-L     -> vertical poke hilt
        arc_bl,       # 18: SWORDCHR=4/5 bot     -> diagonal arc lower
        _blank(8, 8), # 19: SWORDCHR=5 bot-R     -> clear swing corner
        arc_tl_v,     # 20: SWORDCHR=6 bot-L     -> horiz/diag sweep lower
        _crop(h_hilt, 0, 0, 8, 8, hflip=True),  # 21: SWORDCHR=6 bot-R -> Horiz RIGHT hilt
        _blank(8, 8), # 22: SWORDCHR=7 bot-L     -> clear lower spin
        v_bot,        # 23: SWORDCHR=7 bot-R     -> vertical poke hilt
    ]
    for idx, t in enumerate(top_tiles):
        _paste(grid, idx * 8, 0, t)
    for idx, t in enumerate(bot_tiles):
        _paste(grid, idx * 8, 8, t)
    return grid


# ---------------------------------------------------------------------------
# 3BPP Common Item / Rod / Pickup / FX Sheet Composers (128x32)
# ---------------------------------------------------------------------------
def _compose_spr00_default(grid: Grid) -> None:
    """Sheet $73 (spr $00) -> VRAM $4000..$43FF + LoadItemGFX (Rod/Hammer/Bow/Hook)."""
    rod = _load_disasm("gfx/common/spr_rod_of_seasons.png", bg_is_white=False)
    slingshot = _load_disasm("gfx/seasons/spr_slingshot.png", bg_is_white=False)
    boom = _load_disasm("gfx/seasons/spr_boomerang.png", bg_is_white=True)
    hook = _load_disasm("gfx/ages/spr_switch_hook.png", bg_is_white=False)
    proj1 = _load_disasm("gfx_compressible/common/spr_projectiles_1.png", bg_is_white=False)
    spark = _load_disasm("gfx_compressible/seasons/spr_triforce_sparkle.png", bg_is_white=False)

    # Link Fool's Ore (exact isolated GBC crystal club pixels without brown box border)
    ore_v_raw = _load_gbc_flood(
        "Game Boy _ GBC - The Legend of Zelda_ Oracle of Seasons - Playable Characters - Link.png",
        926, 516, 6, 12,
        {(0, 0, 0): 3, (16, 173, 66): 2, (255, 214, 140): 1},
        bg_colors={(0, 128, 0), (255, 255, 255)},
    )
    ore_v = _blank(8, 16)
    _paste(ore_v, 1, 2, ore_v_raw)
    ore_h_raw = _load_gbc_flood(
        "Game Boy _ GBC - The Legend of Zelda_ Oracle of Seasons - Playable Characters - Link.png",
        1004, 539, 8, 11,
        {(0, 0, 0): 3, (16, 173, 66): 2, (255, 214, 140): 1},
        bg_colors={(0, 128, 0), (255, 255, 255)},
    )
    ore_h = _blank(8, 16)
    _paste(ore_h, 0, 3, ore_h_raw)

    # SP-1 DW palette map: 1=White, 2=Red, 3=Olive, 4=Tan, 5=DarkOutline, 6=Gold, 7=Orange
    # SP-2 DW palette map (for Arrows): 1=White, 3=Blue, 4=LtCyan, 5=DarkOutline
    sp1_red = {0: 0, 1: 1, 2: 2, 3: 5}
    sp1_gold = {0: 0, 1: 1, 2: 6, 3: 5}
    sp1_orange = {0: 0, 1: 1, 2: 7, 3: 5}
    sp1_steel = {0: 0, 1: 1, 2: 6, 3: 5}
    sp2_arrow = {0: 0, 1: 1, 2: 4, 3: 5}

    # 1. ROD (tiles 0..6 top, 16..22 bot -> WRAM $9480..$963F)
    _clear_tiles(grid, list(range(0, 7)) + list(range(16, 23)))
    rod_h = _remap(_crop(rod, 0, 8, 16, 8), sp1_red)
    rod_v = _remap(_crop(rod, 16, 0, 8, 16), sp1_red)
    rod_arc = _remap(_crop(rod, 24, 0, 16, 16), sp1_gold)
    rod_v_down = _crop(rod_v, 0, 0, 8, 16, vflip=True)
    _put_tile(grid, 0, _crop(rod_arc, 0, 0, 8, 8))   # $00 diag top-L
    _put_tile(grid, 1, _crop(rod_v, 0, 0, 8, 8))     # $01 UP head
    _put_tile(grid, 2, _crop(rod_arc, 8, 0, 8, 8))   # $02 diag top-R
    _put_tile(grid, 3, _crop(rod_v_down, 0, 0, 8, 8))  # $03 DOWN handle
    _put_tile(grid, 4, _crop(rod_h, 0, 0, 8, 8))     # $04 HORIZ head
    _put_tile(grid, 5, _crop(rod_h, 8, 0, 8, 8))     # $05 HORIZ handle
    _put_tile(grid, 6, _remap(_tile(spark, 6, 0), sp1_gold))  # $06 magic gem flash
    _put_tile(grid, 16, _crop(rod_arc, 0, 8, 8, 8))  # $10 diag bot-L
    _put_tile(grid, 17, _crop(rod_v, 0, 8, 8, 8))    # $11 UP handle
    _put_tile(grid, 18, _crop(rod_arc, 8, 8, 8, 8))  # $12 diag bot-R
    _put_tile(grid, 19, _crop(rod_v_down, 0, 8, 8, 8))  # $13 DOWN head
    _put_tile(grid, 20, _crop(rod_h, 0, 0, 8, 8, hflip=True))  # $14 HORIZ flipped
    _put_tile(grid, 21, _crop(rod_h, 8, 0, 8, 8, hflip=True))  # $15
    _put_tile(grid, 22, _remap(_tile(spark, 6, 1), sp1_red))   # $16 magic orb

    # 2. Target X sparkle (tiles $07, $17)
    _clear_tiles(grid, (7, 23))
    _put_tile(grid, 7, _remap(_tile(spark, 6, 0), sp1_gold))
    _put_tile(grid, 23, _remap(_tile(spark, 6, 1), sp1_gold))

    # 3. BOW (tiles $08..$0A, $18..$1A -> WRAM $9800..$98BF)
    _clear_tiles(grid, (8, 9, 10, 24, 25, 26))
    bow_v = _remap(_crop(slingshot, 8, 0, 8, 13), sp1_gold)
    bow_s = _remap(_crop(slingshot, 19, 3, 12, 11), sp1_orange)
    _paste(grid, 64, 0, _crop(bow_s, 0, 0, 8, 8))       # $08
    _paste(grid, 72, 0, _crop(bow_v, 0, 0, 8, 8))       # $09
    _paste(grid, 80, 0, _crop(bow_v, 0, 5, 8, 8))       # $0A
    _paste(grid, 64, 8, _crop(bow_s, 0, 3, 8, 8))       # $18
    _paste(grid, 72, 8, _crop(bow_s, 4, 3, 8, 8))       # $19
    _paste(grid, 80, 8, _crop(bow_s, 4, 0, 8, 8))       # $1A

    # 4. HAMMER / FOOL'S ORE (tiles $0B..$0F, $1B..$21 -> WRAM $9640..$97FF; keep Rod $10..$11 intact)
    _clear_tiles(grid, list(range(11, 16)) + list(range(27, 34)))
    mal_v = _remap(ore_v, sp1_orange)
    mal_h = _remap(ore_h, sp1_red)
    _put_tile(grid, 11, _crop(mal_v, 0, 0, 8, 8))       # $0B
    _put_tile(grid, 12, _crop(mal_v, 0, 8, 8, 8))       # $0C
    _put_tile(grid, 13, _crop(mal_h, 0, 0, 8, 8))       # $0D
    _put_tile(grid, 14, _crop(mal_h, 0, 8, 8, 8))       # $0E
    _put_tile(grid, 15, _crop(mal_v, 0, 4, 8, 8))       # $0F
    _put_tile(grid, 27, _crop(mal_v, 0, 0, 8, 8, vflip=True))  # $1B
    _put_tile(grid, 28, _crop(mal_v, 0, 8, 8, 8, vflip=True))  # $1C
    _put_tile(grid, 29, _crop(mal_h, 0, 0, 8, 8, hflip=True))  # $1D
    _put_tile(grid, 30, _crop(mal_h, 0, 8, 8, 8, hflip=True))  # $1E
    _put_tile(grid, 31, _crop(mal_v, 0, 4, 8, 8))       # $1F
    _put_tile(grid, 32, _crop(mal_h, 0, 4, 8, 8))       # $20
    _put_tile(grid, 33, _crop(mal_h, 0, 4, 8, 8, hflip=True))  # $21

    # 5. HOOKSHOT CLAW, CHAIN & GRIP (tiles $22..$25, $32..$35 -> WRAM $9AC0..$9BBF / $97A0..$999F)
    # Exact OAM mapping verified live: $24/$25 (36/37) = top/bot 8x8 claw facing right,
    # $34 (52) = repeated 8x8 chain link, $35 (53) = grip socket at hand.
    _clear_tiles(grid, (34, 35, 36, 37, 50, 51, 52, 53))
    hk_claw_r_top = _remap(_crop(hook, 32, 0, 8, 8, hflip=True), sp1_steel)
    hk_claw_r_bot = _remap(_crop(hook, 32, 8, 8, 8, hflip=True), sp1_steel)
    hk_open_top = _remap(_crop(hook, 16, 0, 8, 8, hflip=True), sp1_steel)
    hk_open_bot = _remap(_crop(hook, 16, 8, 8, 8, hflip=True), sp1_steel)
    hk_chain = _remap(_crop(proj1, 32, 4, 8, 8), sp1_steel)
    hk_grip_r = _remap(_crop(hook, 40, 4, 8, 8, hflip=True), sp1_steel)
    hk_grip_l = _remap(_crop(hook, 24, 4, 8, 8), sp1_steel)
    _put_tile(grid, 34, hk_open_top)                    # $22 open/alt claw top
    _put_tile(grid, 35, hk_open_bot)                    # $23 open/alt claw bot
    _put_tile(grid, 36, hk_claw_r_top)                  # $24 right claw top
    _put_tile(grid, 37, hk_claw_r_bot)                  # $25 right claw bot
    _put_tile(grid, 50, hk_chain)                       # $32 chain link (alt)
    _put_tile(grid, 51, hk_grip_l)                      # $33 grip/socket
    _put_tile(grid, 52, hk_chain)                       # $34 chain link (repeated!)
    _put_tile(grid, 53, hk_grip_r)                      # $35 grip/socket at hand

    # 6. HOOKSHOT CHAIN / BOOMERANG / ARROWS / SWORD BEAM ($26..$2F, $36..$3F)
    _clear_tiles(grid, (38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63))
    bm0 = _remap(_crop(boom, 0, 0, 16, 16), sp1_orange)
    bm1 = _remap(_crop(boom, 16, 0, 16, 16), sp1_steel)
    _put_tile(grid, 38, _tile(bm0, 0, 0))               # $26
    _put_tile(grid, 54, _tile(bm0, 0, 1))               # $36
    _put_tile(grid, 39, _remap(_tile(proj1, 4, 1), sp1_steel))  # $27 chain dot
    _put_tile(grid, 55, _remap(_tile(proj1, 3, 1), sp1_steel))  # $37
    _put_tile(grid, 40, _tile(bm1, 0, 0))               # $28 boom spin
    _put_tile(grid, 56, _tile(bm1, 0, 1))               # $38

    # Arrows: $29..$2D, $3A..$3D (SP-2: 1=White, 4=LtCyan, 5=DarkOutline)
    arr_h_tip = _remap(_crop(proj1, 0, 4, 8, 8), sp2_arrow)
    arr_h_tail = _remap(_crop(proj1, 8, 4, 8, 8), sp2_arrow)
    arr_v_tip = _remap(_tile(proj1, 2, 0), sp2_arrow)
    arr_v_tail = _remap(_tile(proj1, 2, 1), sp2_arrow)
    arr_diag = _remap(_tile(proj1, 6, 0), sp2_arrow)
    _put_tile(grid, 41, arr_v_tip)                      # $29 vertical arrow top
    _put_tile(grid, 57, arr_v_tail)                     # $39 vertical arrow bot
    _put_tile(grid, 42, arr_h_tail)                     # $2A horiz shaft
    _put_tile(grid, 43, arr_v_tip)                      # $2B vert tip
    _put_tile(grid, 44, arr_diag)                       # $2C diag arrow
    _put_tile(grid, 45, arr_h_tip)                      # $2D horiz tip
    _put_tile(grid, 58, _crop(arr_diag, 0, 0, 8, 8, vflip=True))  # $3A
    _put_tile(grid, 59, arr_v_tail)                     # $3B
    _put_tile(grid, 60, arr_h_tail)                     # $3C
    _put_tile(grid, 61, arr_h_tip)                      # $3D

    # Sword Beam / Magic Wave ($2E, $2F, $3E, $3F) from crisp spr_projectiles_3 slashes
    proj3 = _load_disasm("gfx_compressible/common/spr_projectiles_3.png", bg_is_white=False)
    beam_diag = _remap(_crop(proj3, 48, 0, 8, 8), sp1_gold)
    beam_diag2 = _remap(_crop(proj3, 48, 8, 8, 8), sp1_red)
    _put_tile(grid, 46, beam_diag)
    _put_tile(grid, 47, _crop(beam_diag, 0, 0, 8, 8, hflip=True))
    _put_tile(grid, 62, beam_diag2)
    _put_tile(grid, 63, _crop(beam_diag2, 0, 0, 8, 8, hflip=True))


def _compose_spr06_fx(grid: Grid) -> None:
    """Sheet $79 (spr $06) -> VRAM $4800..$4BFF ($80..$BF Combat/Enemy/Grass FX)."""
    spark = _load_disasm("gfx_compressible/seasons/spr_triforce_sparkle.png", bg_is_white=False)
    grass = _load_disasm("gfx_compressible/common/spr_grass_tuft.png", bg_is_white=False)
    proj3 = _load_disasm("gfx_compressible/common/spr_projectiles_3.png", bg_is_white=False)
    fireballs = _load_disasm("gfx_compressible/ages/spr_fireballs.png", bg_is_white=False)
    proj2 = _load_disasm("gfx_compressible/seasons/spr_projectiles_2.png", bg_is_white=False)
    zz = _load_disasm("gfx_compressible/seasons/spr_zz_bubble_exclamation_heart.png", bg_is_white=False)

    # Effects.png exact RGB->3bpp extractions (flames, splash droplets, leaves, ring burst)
    eff_flame_big = _load_gbc_flood(
        "Game Boy _ GBC - The Legend of Zelda_ Oracle of Ages - Miscellaneous - Effects.png",
        5, 126, 16, 16,
        {(0, 0, 0): 7, (248, 8, 40): 2, (248, 208, 136): 6, (255, 255, 255): 1, (24, 128, 248): 6, (248, 120, 8): 2},
        bg_colors={(255, 255, 255)},
    )
    eff_flame_med = _load_gbc_flood(
        "Game Boy _ GBC - The Legend of Zelda_ Oracle of Ages - Miscellaneous - Effects.png",
        20, 126, 16, 16,
        {(0, 0, 0): 7, (248, 8, 40): 2, (248, 120, 8): 2, (248, 176, 48): 6, (248, 208, 136): 6, (255, 255, 255): 1},
        bg_colors={(255, 255, 255)},
    )
    eff_flame_sm = _load_gbc_flood(
        "Game Boy _ GBC - The Legend of Zelda_ Oracle of Ages - Miscellaneous - Effects.png",
        5, 143, 16, 16,
        {(0, 0, 0): 7, (248, 8, 40): 2, (248, 208, 136): 6, (255, 255, 255): 1, (24, 128, 248): 6, (248, 120, 8): 2},
        bg_colors={(255, 255, 255)},
    )
    eff_splash = _load_gbc_flood(
        "Game Boy _ GBC - The Legend of Zelda_ Oracle of Ages - Miscellaneous - Effects.png",
        5, 80, 16, 16,
        {(24, 128, 248): 2, (248, 208, 136): 6, (255, 255, 255): 1, (0, 0, 0): 7},
        bg_colors={(255, 255, 255)},
    )
    eff_ring_raw = _load_gbc_flood(
        "Game Boy _ GBC - The Legend of Zelda_ Oracle of Ages - Miscellaneous - Effects.png",
        6, 44, 16, 14,
        {(0, 0, 0): 7, (248, 8, 40): 2, (248, 208, 136): 6, (255, 255, 255): 1},
        bg_colors={(255, 255, 255)},
    )
    eff_ring = _blank(16, 16)
    _paste(eff_ring, 0, 1, eff_ring_raw)
    eff_leaves_raw = _load_gbc_flood(
        "Game Boy _ GBC - The Legend of Zelda_ Oracle of Ages - Miscellaneous - Effects.png",
        5, 96, 16, 13,
        {(0, 0, 0): 7, (16, 168, 64): 6, (24, 128, 248): 2, (248, 208, 136): 1},
        bg_colors={(255, 255, 255)},
    )
    eff_leaves = _blank(16, 16)
    _paste(eff_leaves, 0, 2, eff_leaves_raw)

    # Vanilla $79 uses indices {1, 2, 6, 7} cleanly across SP-1/2/3/4:
    #   1=White highlight, 6=Bright Gold/Cyan, 2=Red/Teal/Yellow, 7=Dark/Orange
    fx_warm = {0: 0, 1: 1, 2: 6, 3: 7}
    fx_fire = {0: 0, 1: 6, 2: 2, 3: 7}

    _clear(grid, 0, 0, 128, 32)

    # 00..03 ($80..$83): Hit sparks & stars (centered 8x8 crops from spr_triforce_sparkle)
    for col, sx in enumerate((40, 48, 56, 64)):
        _put_tile(grid, col, _remap(_crop(spark, sx, 4, 8, 8), fx_warm))
        _put_tile(grid, 16 + col, _remap(_crop(spark, sx, 4, 8, 8), fx_fire))

    # 04..07, 14..17 ($84..$87, $94..$97): Explosion/Poof burst ring & flash
    _paste(grid, 32, 0, eff_ring)
    _paste(grid, 48, 0, _remap(_crop(proj3, 72, 0, 16, 16), fx_fire))

    # 08..09, 18..19 ($88..$89, $98..$99): Bush / grass cut flying leaves
    _paste(grid, 64, 0, eff_leaves)

    # 0A..0D, 1A..1D ($8A..$8D, $9A..$9D): Ice / Cane / Hit sparkle & crystal shots
    _paste(grid, 80, 0, _remap(_crop(fireballs, 0, 0, 16, 16), fx_warm))
    _paste(grid, 96, 0, _remap(_crop(proj2, 24, 0, 16, 16), fx_warm))

    # 0E..0F, 1E..1F, 20..25, 30..35 ($8E..$9F, $A0..$B5): Authentic GBC Fire Flames!
    _paste(grid, 112, 0, eff_flame_sm)
    _paste(grid, 0, 16, eff_flame_big)
    _paste(grid, 16, 16, eff_flame_med)
    _paste(grid, 32, 16, eff_flame_sm)

    # 26..27, 36..37 ($A6..$A7, $B6..$B7): Sword Clink / Spin sparkle
    _put_tile(grid, 38, _remap(_tile(zz, 1, 0), fx_warm))
    _put_tile(grid, 39, _remap(_tile(spark, 6, 1), fx_warm))
    _put_tile(grid, 54, _remap(_tile(zz, 1, 1), fx_warm))
    _put_tile(grid, 55, _remap(_tile(spark, 5, 1), fx_warm))

    # 28..29, 38..39 ($A8..$A9, $B8..$B9): Water splash
    _paste(grid, 64, 16, eff_splash)

    # 2A..2F, 3A..3F ($AA..$AF, $BA..$BF): Enemy Death Poof / Smoke Clouds
    _paste(grid, 80, 16, _remap(_crop(proj3, 72, 0, 16, 16), fx_warm))
    _paste(grid, 96, 16, _remap(_crop(proj3, 88, 0, 16, 16), fx_warm))
    _paste(grid, 112, 16, _remap(_crop(proj3, 104, 0, 16, 16), fx_warm))


def _compose_spr07_fx2(grid: Grid) -> None:
    """Sheet $7A (spr $07) -> contiguous tail after $79 streamed by LoadCommonSprites_b.
    Preserves vanilla $7A tiles 0..63 except replacing tile 23 ($17 -> OAM $D7 sword-swing
    sparkle) with a GBC 4-point star instead of overflowing into $7D Dungeon Pickups.
    """
    spark = _load_disasm("gfx_compressible/seasons/spr_triforce_sparkle.png", bg_is_white=False)
    fx_warm = {0: 0, 1: 1, 2: 6, 3: 7}
    _clear_tiles(grid, (23,))
    _put_tile(grid, 23, _remap(_crop(spark, 48, 4, 8, 8), fx_warm))


def _compose_pickups_shared(grid: Grid, *, is_overworld: bool) -> None:
    """Common GBC pickups overlay shared across $7D (UW) and $7E (Abyss OW)."""
    items = _load_disasm("gfx_compressible/seasons/spr_common_items.png", bg_is_white=False)
    potions = _load_disasm("gfx_compressible/seasons/spr_item_icons_1_spr.png", bg_is_white=False)
    keys_book = _load_disasm("gfx_compressible/ages/spr_map_compass_keys_bookofseals.png", bg_is_white=False)
    fairy = _load_disasm("gfx_compressible/ages/spr_chickens_dog_forestfairy_other.png", bg_is_white=False)
    proj1 = _load_disasm("gfx_compressible/common/spr_projectiles_1.png", bg_is_white=False)

    # Palette index mappings matching vanilla pickup OAM attributes:
    #   Heart / Red Rupee: SP-1 (1=White, 2=Red, 5=DarkOutline)
    #   Blue Rupee / Bomb: SP-2 (1=White, 3=Blue/Med, 4=LtCyan, 5=DarkOutline)
    #   Small Key / Magic: SP-3/4 (1=White, 3=Green/Brown, 4=Lt, 5=DarkOutline)
    p_heart = {0: 0, 1: 1, 2: 2, 3: 5}
    p_rupee = {0: 0, 1: 1, 2: 4, 3: 5}
    p_magic = {0: 0, 1: 1, 2: 3, 3: 5}
    p_fairy = {0: 0, 1: 1, 2: 4, 3: 5}

    # Heart ($08, $18)
    _clear_tiles(grid, (8, 24))
    _put_tile(grid, 8, _remap(_crop(items, 8, 0, 8, 8), p_heart))
    _put_tile(grid, 24, _remap(_crop(items, 8, 8, 8, 8), p_heart))

    # Fairy ($09, $19, $24..$27, $34..$37) - exact intact 16x16 Forest Fairy (zero wing/bar clipping)
    _clear_tiles(grid, (9, 25, 36, 37, 38, 39, 52, 53, 54, 55))
    f_sprite = _remap(_crop(fairy, 88, 0, 16, 16), p_fairy)
    _put_tile(grid, 9, _tile(f_sprite, 0, 0))
    _put_tile(grid, 25, _tile(f_sprite, 0, 1))
    _paste(grid, 32, 16, f_sprite)
    _paste(grid, 48, 16, _crop(f_sprite, 0, 0, 16, 16, hflip=True))

    # Magic Jars ($20..$21, $30..$31)
    _clear_tiles(grid, (32, 33, 48, 49))
    _put_tile(grid, 32, _remap(_crop(potions, 0, 0, 8, 8), p_magic))
    _put_tile(grid, 48, _remap(_crop(potions, 0, 8, 8, 8), p_magic))
    _put_tile(grid, 33, _remap(_crop(potions, 16, 0, 8, 8), p_magic))
    _put_tile(grid, 49, _remap(_crop(potions, 16, 8, 8, 8), p_magic))

    # Arrow & Rupee drops ($22..$23, $32..$33)
    _clear_tiles(grid, (34, 35, 50, 51))
    _put_tile(grid, 34, _remap(_tile(proj1, 2, 0), p_rupee))
    _put_tile(grid, 50, _remap(_tile(proj1, 2, 1), p_rupee))
    _put_tile(grid, 35, _remap(_crop(items, 16, 0, 8, 8), p_rupee))
    _put_tile(grid, 51, _remap(_crop(items, 16, 8, 8, 8), p_rupee))

    # Small Key ($2A, $3A)
    _clear_tiles(grid, (42, 58))
    _put_tile(grid, 42, _remap(_crop(keys_book, 48, 0, 8, 8), p_rupee))
    _put_tile(grid, 58, _remap(_crop(keys_book, 48, 8, 8, 8), p_rupee))

    # Bomb ($2E..$2F, $3E..$3F) - centered 12x16 crop avoids adjacent icon
    _clear_tiles(grid, (46, 47, 62, 63))
    _paste(grid, 114, 16, _remap(_crop(items, 64, 0, 12, 16), p_rupee))

    if is_overworld:
        # Cuttable GBC grass/leaves tuft accent on outdoor bush/rock edge ($06..$07)
        grass = _load_disasm("gfx_compressible/common/spr_grass_tuft.png", bg_is_white=False)
        _clear_tiles(grid, (6, 7, 22, 23))
        _paste(grid, 48, 0, _remap(_crop(grass, 0, 0, 16, 16), p_rupee))


def _compose_spr0a_uw_pickups(grid: Grid) -> None:
    _compose_pickups_shared(grid, is_overworld=False)


def _compose_spr0b_ow_pickups(grid: Grid) -> None:
    _compose_pickups_shared(grid, is_overworld=True)


def _compose_spr5e_sword_slash(grid: Grid) -> None:
    """Sheet $D1 (spr $5E) -> VRAM $4C00..$4FFF + DecompressSwordGraphics base.
    Replaces sword/slash rows (tiles 0..23 top & 16..39 bot) with L1/L2 GBC swords;
    preserves Bee & HUD/minigame numbers 1..8 (tiles 40..47, 56..63).
    """
    sw = _load_disasm("gfx/common/spr_swords.png", bg_is_white=False)
    m = {0: 0, 1: 1, 2: 2, 3: 5}
    _clear_tiles(grid, list(range(0, 16)) + list(range(16, 40)))
    to_3bpp = {0: 0, 8: 0, 9: 1, 10: 2, 11: 3, 12: 4, 13: 5, 14: 6, 15: 7}
    # Top row L1 sword + slash arcs (cols 0..11) + L2 start (cols 12..15)
    l1_top = _remap(_build_sword_grid(1), to_3bpp)
    for t in range(12):
        _put_tile(grid, t, _crop(l1_top, t * 8, 0, 8, 8))
        _put_tile(grid, 16 + t, _crop(l1_top, t * 8, 8, 8, 8))
    # Fill remaining slash/blade tiles (12..15, 28..39) from L2 GBC sword
    l2_top = _remap(_build_sword_grid(2), to_3bpp)
    for t in range(4):
        _put_tile(grid, 12 + t, _crop(l2_top, t * 8, 0, 8, 8))
        _put_tile(grid, 28 + t, _crop(l2_top, t * 8, 8, 8, 8))
    for t in range(8):
        _put_tile(grid, 32 + t, _crop(l2_top, (4 + t) * 8, 8, 8, 8))
    # Ensure VRAM $D1[0..7] clean L1/L2 white-accented tiles
    _put_tile(grid, 0, _remap(_tile(sw, 2, 0), m))
    _put_tile(grid, 16, _remap(_tile(sw, 2, 1), m))


def _compose_spr5f_items2(grid: Grid) -> None:
    """Sheet $D2 (spr $5F) -> Shovel, Quaver/ZZZ, Powder, Book of Mudora."""
    icons2 = _load_disasm("gfx/seasons/spr_item_icons_2.png", bg_is_white=False)
    zz = _load_disasm("gfx_compressible/seasons/spr_zz_bubble_exclamation_heart.png", bg_is_white=False)
    spark = _load_disasm("gfx_compressible/seasons/spr_triforce_sparkle.png", bg_is_white=False)
    keys_book = _load_disasm("gfx_compressible/ages/spr_map_compass_keys_bookofseals.png", bg_is_white=False)
    note = _load_gbc_flood(
        "Game Boy _ GBC - The Legend of Zelda_ Oracle of Ages - Miscellaneous - Time Travel SFX.png",
        102, 18, 8, 14,
        {(0, 0, 0): 5, (24, 128, 248): 4, (248, 208, 136): 1},
        bg_colors={(255, 255, 255)},
    )

    p_shov = {0: 0, 1: 1, 2: 6, 3: 5}
    p_book = {0: 0, 1: 1, 2: 2, 3: 5}
    p_powd = {0: 0, 1: 1, 2: 4, 3: 5}

    # Shovel ($26..$29, $36..$39 -> WRAM $98C0..$99BF)
    _clear_tiles(grid, (38, 39, 40, 41, 54, 55, 56, 57))
    shv = _remap(_crop(icons2, 48, 0, 16, 16), p_shov)
    _put_tile(grid, 38, _tile(shv, 0, 0))
    _put_tile(grid, 39, _tile(shv, 1, 0))
    _put_tile(grid, 40, _crop(_tile(shv, 0, 0), 0, 0, 8, 8, hflip=True))
    _put_tile(grid, 41, _crop(_tile(shv, 1, 0), 0, 0, 8, 8, hflip=True))
    _put_tile(grid, 54, _tile(shv, 0, 1))
    _put_tile(grid, 55, _tile(shv, 1, 1))
    _put_tile(grid, 56, _crop(_tile(shv, 0, 1), 0, 0, 8, 8, hflip=True))
    _put_tile(grid, 57, _crop(_tile(shv, 1, 1), 0, 0, 8, 8, hflip=True))

    # ZZZ / Music Note ($2A..$2C, $3A..$3C -> WRAM $99C0..$9A7F)
    _clear_tiles(grid, (42, 43, 44, 58, 59, 60))
    _put_tile(grid, 42, _remap(_tile(zz, 0, 0), {0: 0, 1: 1, 2: 1, 3: 5}))
    _put_tile(grid, 43, _remap(_tile(zz, 0, 1), {0: 0, 1: 1, 2: 1, 3: 5}))
    _put_tile(grid, 44, _crop(note, 0, 0, 8, 8))
    _put_tile(grid, 58, _remap(_tile(zz, 0, 0), {0: 0, 1: 1, 2: 1, 3: 5}))
    _put_tile(grid, 59, _crop(note, 0, 5, 8, 8))
    _put_tile(grid, 60, _crop(note, 0, 6, 8, 8))

    # Powder ($2D, $3D -> WRAM $9A80..$9ABF)
    _clear_tiles(grid, (45, 61))
    _put_tile(grid, 45, _remap(_tile(spark, 6, 0), p_powd))
    _put_tile(grid, 61, _remap(_tile(spark, 7, 0), p_powd))

    # Book of Mudora / Book of Seals ($2E..$2F, $3E..$3F -> WRAM $A100..$A17F)
    _clear_tiles(grid, (46, 47, 62, 63))
    bk = _remap(_crop(keys_book, 88, 0, 16, 16), p_book)
    _paste(grid, 112, 16, _crop(bk, 0, 0, 16, 8))
    _paste(grid, 112, 24, _crop(bk, 0, 8, 16, 8))


def _compose_spr60_items3(grid: Grid) -> None:
    """Sheet $D3 (spr $60) -> Giant Rupee, Cane of Somaria/Byrna, Bomb.
    Preserves Bug Net (tiles 03..16, 19..32) since Oracle GBC has no Bug Net donor.
    """
    cane = _load_disasm("gfx/ages/spr_cane_of_somaria.png", bg_is_white=False)
    items = _load_disasm("gfx_compressible/seasons/spr_common_items.png", bg_is_white=False)

    p_cane = {0: 0, 1: 1, 2: 2, 3: 5}
    p_rupee = {0: 0, 1: 1, 2: 3, 3: 5}

    # Small & Giant Rupee ($00..$02, $10..$12 -> GFX_RUPEES $7EB280)
    _clear_tiles(grid, (0, 1, 2, 16, 17, 18))
    _paste(grid, 0, 0, _remap(_crop(items, 16, 0, 8, 16), p_rupee))
    _paste(grid, 8, 0, _remap(_crop(items, 24, 0, 16, 16), p_rupee))

    # Cane of Somaria / Byrna ($21..$27, $31..$37 -> WRAM $9F40..$A0FF)
    _clear_tiles(grid, list(range(33, 40)) + list(range(49, 56)))
    cn_h = _remap(_crop(cane, 0, 0, 16, 16), p_cane)
    cn_v = _remap(_crop(cane, 16, 0, 8, 16), p_cane)
    cn_arc = _remap(_crop(cane, 24, 0, 16, 16), p_cane)
    _put_tile(grid, 33, _tile(cn_v, 0, 0))
    _put_tile(grid, 34, _tile(cn_v, 0, 0))
    _put_tile(grid, 35, _tile(cn_h, 0, 0))
    _put_tile(grid, 36, _tile(cn_h, 1, 0))
    _put_tile(grid, 37, _tile(cn_arc, 0, 0))
    _put_tile(grid, 38, _tile(cn_arc, 1, 0))
    _put_tile(grid, 39, _tile(cn_v, 0, 0))
    _put_tile(grid, 49, _tile(cn_v, 0, 1))
    _put_tile(grid, 50, _tile(cn_v, 0, 1))
    _put_tile(grid, 51, _tile(cn_h, 0, 1))
    _put_tile(grid, 52, _tile(cn_h, 1, 1))
    _put_tile(grid, 53, _tile(cn_arc, 0, 1))
    _put_tile(grid, 54, _tile(cn_arc, 1, 1))
    _put_tile(grid, 55, _tile(cn_v, 0, 1))

    # Bomb ($28..$29, $38..$39) - centered 12x16 crop
    _clear_tiles(grid, (40, 41, 56, 57))
    _paste(grid, 66, 16, _remap(_crop(items, 64, 0, 12, 16), p_rupee))


SHEET_SPECS: tuple[SheetSpec, ...] = (
    SheetSpec(0x73, "abyss_spr00_default",         "spr $00 ($73) Default/Rods/Bow/Hammer/Hook/Arrows/Beam", "AbyssGbc_Spr00_Default",       SP1_DW_WORDS, _compose_spr00_default,     compressed=False),
    SheetSpec(0x79, "abyss_spr06_fx",              "spr $06 ($79) Combat/Enemy/Grass/Fire FX",                "AbyssGbc_Spr06_Fx",            SP1_DW_WORDS, _compose_spr06_fx,          compressed=False),
    SheetSpec(0x7A, "abyss_spr07_fx2",             "spr $07 ($7A) FX Continuation ($D7 Sparkle)",             "AbyssGbc_Spr07_Fx2",           SP1_DW_WORDS, _compose_spr07_fx2,         compressed=False),
    SheetSpec(0x7D, "abyss_spr0a_dungeon_pickups", "spr $0A ($7D) Dungeon Pickups",                           "AbyssGbc_Spr0A_DungeonPickups",SP1_DW_WORDS, _compose_spr0a_uw_pickups,  compressed=False),
    SheetSpec(0x7E, "abyss_spr0b_abyss_pickups",   "spr $0B ($7E) Eon Abyss OW Pickups",                      "AbyssGbc_Spr0B_AbyssPickups",  SP1_DW_WORDS, _compose_spr0b_ow_pickups,  compressed=False),
    SheetSpec(0xD1, "abyss_spr5e_sword_slash",     "spr $5E ($D1) Sword Slash & Numbers",                     "AbyssGbc_Spr5E_SwordSlash",    SP1_DW_WORDS, _compose_spr5e_sword_slash, compressed=True),
    SheetSpec(0xD2, "abyss_spr5f_items2",          "spr $5F ($D2) Shovel/Quaver/Powder/Book",                 "AbyssGbc_Spr5F_Items2",        SP1_DW_WORDS, _compose_spr5f_items2,      compressed=True),
    SheetSpec(0xD3, "abyss_spr60_items3",          "spr $60 ($D3) Cane of Somaria/Rupees/Bomb",               "AbyssGbc_Spr60_Items3",        SP1_DW_WORDS, _compose_spr60_items3,      compressed=True),
)


# ---------------------------------------------------------------------------
# Emission, Round-Trip, and Verification Logic
# ---------------------------------------------------------------------------
def _sword_paths(lvl: int) -> dict[str, Path]:
    stem = f"abyss_sword_l{lvl}"
    return {
        "png": OUT_DIR / f"{stem}_editable.png",
        "yaze": OUT_DIR / f"{stem}_yaze_4bpp.bin",
        "pal": OUT_DIR / f"{stem}.pal",
        "raw": OUT_DIR / f"{stem}.4bpp",
    }


def _sheet_paths(spec: SheetSpec) -> dict[str, Path]:
    ext = "lz2" if spec.compressed else "3bpp"
    return {
        "txt": OUT_DIR / f"{spec.slug}.txt",
        "bin": OUT_DIR / f"{spec.slug}.{ext}",
        "stale_lz2": OUT_DIR / f"{spec.slug}.lz2",
        "png": OUT_DIR / f"{spec.slug}_editable.png",
    }


def _strip_pal_3bpp(words: Sequence[int]) -> list[Rgb]:
    return y4.make_unique_strip_palette(words, preferred_indices=range(1, 8))


def _write_or_diff(path: Path, data: bytes, *, check_only: bool, errs: list[str]) -> None:
    if check_only:
        if not path.exists():
            errs.append(f"Missing generated file: {path.relative_to(REPO_ROOT)}")
        elif path.read_bytes() != data:
            errs.append(f"Stale generated file: {path.relative_to(REPO_ROOT)}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _emit_asm_and_manifest(
    sword_bins: dict[int, bytes],
    sheet_bins: dict[int, bytes],
    *,
    check_only: bool,
    errs: list[str],
) -> None:
    total_payload = sum(len(b) for b in sword_bins.values()) + sum(len(b) for b in sheet_bins.values())
    if total_payload > BANK6E_MAX_DATA_BYTES:
        errs.append(f"Bank $6E payload {total_payload} B exceeds budget {BANK6E_MAX_DATA_BYTES} B")

    asm_lines = [
        "; Auto-generated by Scripts/Generate/build_abyss_gbc_items_fx.py — DO NOT HAND-EDIT.",
        "; Credits: Nintendo/Capcom (Oracles), oracles-disasm, Mister Mike, Darth RPG.",
        f"; Total binary payload size: {total_payload} bytes.",
        "",
        "AbyssGbc_SwordTiles_L1:",
        '  incbin "abyss_sword_l1.4bpp"',
        "AbyssGbc_SwordTiles_L2:",
        '  incbin "abyss_sword_l2.4bpp"',
        "AbyssGbc_SwordTiles_L3:",
        '  incbin "abyss_sword_l3.4bpp"',
        "AbyssGbc_SwordTiles_L4:",
        '  incbin "abyss_sword_l4.4bpp"',
        "",
    ]
    for spec in SHEET_SPECS:
        ext = "lz2" if spec.compressed else "3bpp"
        asm_lines.append(f"{spec.asm_label}:")
        asm_lines.append(f'  incbin "{spec.slug}.{ext}"')
    asm_lines.append("")
    asm_bytes = ("\n".join(asm_lines)).encode("utf-8")
    _write_or_diff(DATA_ASM_PATH, asm_bytes, check_only=check_only, errs=errs)

    manifest = {
        "generator": "Scripts/Generate/build_abyss_gbc_items_fx.py",
        "gate": "SavedWorld ($7EF3CA) == #$40 (outdoors AND indoors)",
        "bank_claim": "$6EA000..$6EFFFF",
        "credits": [
            "Nintendo / Capcom (The Legend of Zelda: Oracle of Ages & Oracle of Seasons)",
            "oracles-disasm (github.com/Stewmath/oracles-disasm)",
            "Mister Mike (HUD & Gear.png, Playable Characters - Link.png)",
            "Darth RPG (Effects.png, Time Travel SFX.png)",
        ],
        "payload_bytes_total": total_payload,
        "swords": {
            f"L{lvl}": {
                "bytes": len(sword_bins[lvl]),
                "sha256": _sha256(sword_bins[lvl]),
            }
            for lvl in range(1, 5)
        },
        "sheets": {
            f"0x{spec.global_id:02X}": {
                "slug": spec.slug,
                "label": spec.label,
                "asm_label": spec.asm_label,
                "encoding": "lc_lz2" if spec.compressed else "raw_3bpp",
                "bytes": len(sheet_bins[spec.global_id]),
                "sha256": _sha256(sheet_bins[spec.global_id]),
            }
            for spec in SHEET_SPECS
        },
    }
    manifest_bytes = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    _write_or_diff(MANIFEST_PATH, manifest_bytes, check_only=check_only, errs=errs)


def _save_sword_tier(lvl: int, grid: Grid, *, check_only: bool, errs: list[str]) -> bytes:
    p = _sword_paths(lvl)
    words = SWORD_PALETTES_BGR555[lvl]
    strip_pal = y4.make_unique_strip_palette(words, preferred_indices=SWORD_ALLOWED)
    compiled = y4.sheet_to_compiled_4bpp(
        grid,
        SWORD_BLOCKS,
        compiled_bytes=SWORD_COMPILED_BYTES,
        allowed_indices=SWORD_ALLOWED,
        strict_gutters=True,
    )
    yaze_bin = y4.encode_yaze_4bpp_sheet(grid)
    pal_bytes = y4.encode_bgr555_pal(words)

    if check_only:
        if not p["png"].exists():
            errs.append(f"Missing sword PNG: {p['png'].relative_to(REPO_ROOT)}")
        else:
            decoded_grid = y4.decode_editable_png(p["png"], y4.YAZE_PAGE_HEIGHT, fallback_palette_rgb=strip_pal)
            re_compiled = y4.sheet_to_compiled_4bpp(
                decoded_grid, SWORD_BLOCKS, compiled_bytes=SWORD_COMPILED_BYTES, allowed_indices=SWORD_ALLOWED
            )
            if re_compiled != compiled:
                errs.append(f"Sword L{lvl} PNG <-> 4bpp mismatch: {p['png'].relative_to(REPO_ROOT)}")
        _write_or_diff(p["raw"], compiled, check_only=True, errs=errs)
        _write_or_diff(p["yaze"], yaze_bin, check_only=True, errs=errs)
        _write_or_diff(p["pal"], pal_bytes, check_only=True, errs=errs)
    else:
        y4.save_editable_png(grid, p["png"], strip_pal, include_strip=True)
        _write_or_diff(p["raw"], compiled, check_only=False, errs=errs)
        _write_or_diff(p["yaze"], yaze_bin, check_only=False, errs=errs)
        _write_or_diff(p["pal"], pal_bytes, check_only=False, errs=errs)
    return compiled


def _save_sheet_3bpp(spec: SheetSpec, grid: Grid, *, check_only: bool, errs: list[str]) -> bytes:
    p = _sheet_paths(spec)
    txt_bytes = sheet_codec.grid_to_text(grid).encode("utf-8")
    raw_3bpp = sheet_codec.grid_to_sheet(grid)
    if len(raw_3bpp) != 0x600:
        errs.append(f"Unexpected 3bpp length {len(raw_3bpp)} != 1536 for {spec.slug}")
    if spec.compressed:
        bin_bytes = lz2.compress(raw_3bpp)
        dec, clen = lz2.decompress(bin_bytes)
        if bytes(dec) != raw_3bpp or clen != len(bin_bytes):
            errs.append(f"LZ2 roundtrip mismatch for {spec.slug}")
    else:
        bin_bytes = raw_3bpp
    strip_pal = _strip_pal_3bpp(spec.palette_words)

    if check_only:
        if not p["png"].exists():
            errs.append(f"Missing 3bpp editable PNG: {p['png'].relative_to(REPO_ROOT)}")
        else:
            decoded = y4.decode_editable_png(p["png"], sheet_codec.H, fallback_palette_rgb=strip_pal)
            if decoded != grid:
                errs.append(f"3bpp PNG <-> TXT mismatch for {spec.slug}")
        _write_or_diff(p["txt"], txt_bytes, check_only=True, errs=errs)
        _write_or_diff(p["bin"], bin_bytes, check_only=True, errs=errs)
    else:
        _write_or_diff(p["txt"], txt_bytes, check_only=False, errs=errs)
        _write_or_diff(p["bin"], bin_bytes, check_only=False, errs=errs)
        if not spec.compressed and p["stale_lz2"].exists():
            p["stale_lz2"].unlink()
        y4.save_editable_png(grid, p["png"], strip_pal, include_strip=True)
    return bin_bytes


def run_build(base_rom: Path | None) -> list[str]:
    errs: list[str] = []
    sword_bins: dict[int, bytes] = {}
    for lvl in range(1, 5):
        grid = _build_sword_grid(lvl)
        sword_bins[lvl] = _save_sword_tier(lvl, grid, check_only=False, errs=errs)

    base_rows = None
    if base_rom is not None:
        rom_bytes = base_rom.read_bytes()
        base_rows = {r["g"]: r["data"] for r in sheet_table.survey(rom_bytes)}

    sheet_bins: dict[int, bytes] = {}
    for spec in SHEET_SPECS:
        if base_rows is not None:
            grid = sheet_codec.sheet_to_grid(base_rows[spec.global_id])
        else:
            txt_path = _sheet_paths(spec)["txt"]
            if not txt_path.exists():
                raise FileNotFoundError(f"Pass --base-rom on initial build; missing {txt_path}")
            grid = sheet_codec.text_to_grid(txt_path.read_text(encoding="utf-8"))
        spec.composer(grid)
        sheet_bins[spec.global_id] = _save_sheet_3bpp(spec, grid, check_only=False, errs=errs)

    _emit_asm_and_manifest(sword_bins, sheet_bins, check_only=False, errs=errs)
    return errs


def run_from_png(*, check_only: bool) -> list[str]:
    errs: list[str] = []
    sword_bins: dict[int, bytes] = {}
    for lvl in range(1, 5):
        p = _sword_paths(lvl)
        strip_pal = y4.make_unique_strip_palette(SWORD_PALETTES_BGR555[lvl], preferred_indices=SWORD_ALLOWED)
        grid = y4.decode_editable_png(p["png"], y4.YAZE_PAGE_HEIGHT, fallback_palette_rgb=strip_pal)
        sword_bins[lvl] = _save_sword_tier(lvl, grid, check_only=check_only, errs=errs)

    sheet_bins: dict[int, bytes] = {}
    for spec in SHEET_SPECS:
        p = _sheet_paths(spec)
        strip_pal = _strip_pal_3bpp(spec.palette_words)
        grid = y4.decode_editable_png(p["png"], sheet_codec.H, fallback_palette_rgb=strip_pal)
        for y, row in enumerate(grid):
            for x, val in enumerate(row):
                if val > 7:
                    errs.append(f"3bpp sheet {spec.slug} pixel ({x},{y})={val} > 7")
        if check_only:
            committed_txt = sheet_codec.text_to_grid(p["txt"].read_text(encoding="utf-8"))
            if grid != committed_txt:
                errs.append(f"{p['png'].name} diverges from {p['txt'].name}; run --from-png")
        sheet_bins[spec.global_id] = _save_sheet_3bpp(spec, grid, check_only=check_only, errs=errs)

    _emit_asm_and_manifest(sword_bins, sheet_bins, check_only=check_only, errs=errs)
    return errs


def render_preview(out_path: Path) -> None:
    scale = 3
    w = 128 * scale + 24
    rows = 4 + len(SHEET_SPECS)
    h = rows * (32 * scale + 28) + 20
    canvas = Image.new("RGBA", (w, h), (18, 20, 28, 255))
    dr = ImageDraw.Draw(canvas)
    y = 10

    def blit_grid(title: str, grid: Grid, pal_words: Sequence[int], gh: int) -> None:
        nonlocal y
        dr.text((12, y), title, fill=(230, 235, 250, 255))
        y += 14
        dr.rectangle([11, y - 1, 12 + 128 * scale, y + gh * scale], fill=(32, 36, 48, 255), outline=(70, 76, 96, 255))
        for py in range(gh):
            for px, val in enumerate(grid[py]):
                if val == 0:
                    continue
                r, g, b = y4.bgr555_to_rgb(pal_words[val])
                dr.rectangle([12 + px * scale, y + py * scale, 12 + (px + 1) * scale - 1, y + (py + 1) * scale - 1], fill=(r, g, b, 255))
        y += gh * scale + 12

    for lvl in range(1, 5):
        raw = _sword_paths(lvl)["raw"].read_bytes()
        grid = y4.compiled_4bpp_to_sheet(raw, SWORD_BLOCKS, sheet_height=y4.YAZE_PAGE_HEIGHT)
        blit_grid(f"GBC Sword L{lvl} (4bpp SP-5 C9..C15)", grid, SWORD_PALETTES_BGR555[lvl], 16)

    for spec in SHEET_SPECS:
        raw_bin = _sheet_paths(spec)["bin"].read_bytes()
        if spec.compressed:
            dec, _ = lz2.decompress(raw_bin)
            raw_3bpp = bytes(dec)
        else:
            raw_3bpp = raw_bin
        grid = sheet_codec.sheet_to_grid(raw_3bpp)
        blit_grid(spec.label, grid, spec.palette_words, 32)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--build", action="store_true", help="Compose donor assets and emit outputs")
    ap.add_argument("--base-rom", type=Path, help="Read-only base ROM path for untouched baseline tiles")
    ap.add_argument("--from-png", action="store_true", help="Re-encode .4bpp/.txt/.lz2 from *_editable.png")
    ap.add_argument("--check", action="store_true", help="Verify deterministic outputs without writing files")
    ap.add_argument("--preview", type=Path, help="Optional atlas preview PNG output")
    args = ap.parse_args()

    if args.check:
        errs = run_from_png(check_only=True)
    elif args.from_png:
        errs = run_from_png(check_only=False)
    elif args.build:
        errs = run_build(args.base_rom)
    else:
        ap.error("Specify one of --build, --from-png, or --check")
        return 2

    if args.preview is not None:
        render_preview(args.preview)

    if errs:
        for e in errs:
            print(f"ERROR: {e}", file=sys.stderr)
        return 1

    if args.check:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        print(
            f"OK: abyss_gbc_items_fx check passed "
            f"(payload={manifest['payload_bytes_total']} B <= {BANK6E_MAX_DATA_BYTES} B)"
        )
    else:
        print(f"OK: generated assets under {OUT_DIR.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
