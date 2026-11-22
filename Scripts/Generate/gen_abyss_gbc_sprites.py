#!/usr/bin/env python3
"""Generate Eon Abyss indoor GBC-skinned 3bpp LC-LZ2 sprite sheets.

Builds deterministic 128x32 (3bpp) sprite sheet overlays from authentic
Oracle of Ages/Seasons 2bpp donor PNGs over baseline sheets for indoor-only
Eon Abyss runtime remapping (`$1B != 0 && $7EF3CA == $40`).

Subcommands:
  build --base-rom <rom.sfc> [--preview <atlas.png>]
      Regenerate `Dungeons/Data/abyss_gbc_sprites/{sheet_*.txt,sheet_*.lz2,
      sprites.json,abyss_gbc_sprites_data.asm}` from `<rom.sfc>` + donors.
  check (or `--check`)
      Verify committed `.txt`, `.lz2`, `sprites.json`, `abyss_gbc_sprites_data.asm`
      match deterministically and fit cleanly inside `$69:9000..$69:BFFF`
      (zero base-ROM dependency).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Callable

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[2]
GEN_DIR = REPO_ROOT / "Scripts" / "Generate"
if str(GEN_DIR) not in sys.path:
    sys.path.insert(0, str(GEN_DIR))

import lz2  # noqa: E402
import sheet_codec  # noqa: E402
import sheet_table  # noqa: E402

DATA_DIR = REPO_ROOT / "Dungeons" / "Data" / "abyss_gbc_sprites"
DONOR_ROOT = Path("/Users/scawful/src/third_party/oracles-disasm")
MANIFEST_PATH = DATA_DIR / "sprites.json"
ASM_DATA_PATH = DATA_DIR / "abyss_gbc_sprites_data.asm"

DATA_ORG_START = 0x699000
DATA_ORG_END = 0x69C000
DATA_MAX_BYTES = DATA_ORG_END - DATA_ORG_START  # 12,288 B

# Sheet IDs remapped when ($1B != 0 && $7EF3CA == $40).
# Preserved completely on Light World ($00), Special World ($80), and outdoors ($1B == 0).
TARGET_SHEETS = (0x8F, 0x91, 0x92, 0x93, 0x98, 0x9A, 0x9F)

# Spriteset slot that each target sheet occupies (first OAM char of the slot).
SHEET_SLOT_BASE = {0x8F: 0x80, 0x91: 0x40, 0x92: 0x00, 0x93: 0x40, 0x98: 0x80, 0x9A: 0x80, 0x9F: 0x40}

# ---------------------------------------------------------------------------
# Tile ownership manifest.
# Each row: (sheet, actor, mode, chars16, chars8, source, status)
#   mode "gbc"     = every tile the actor draws must be repainted on this sheet
#   mode "vanilla" = no tile the actor draws may change on this sheet
#   chars16 = 16x16 OAM chars (cover c, c+1, c+16, c+17); chars8 = 8x8 OAM chars
#   source = usdasm draw table (file:label) the chars were read from
#   status = "verified" (read from the draw table) or "inferred" (size or
#            frame use not proven from the table)
# `check` fails when a "gbc" actor is partly vanilla, when a "vanilla" actor
# has a changed tile, and when a changed tile has no "gbc" owner.
# ---------------------------------------------------------------------------
SPECIES_TILES: tuple[tuple, ...] = (
    (0x8F, "Keese $6F", "gbc", (0x80, 0x82, 0x84), (), "bank_06 SpriteDraw_IDtoClass via ClassToChar[$6F]", "verified"),
    (0x8F, "Rat $6D", "vanilla", (0x86, 0x88, 0x8A, 0x8C, 0x8E, 0xA2), (), "bank_06 SpriteDraw_IDtoClass via ClassToChar[$6D]", "verified"),
    (0x8F, "Rope $6E", "gbc", (0xA4, 0xA6, 0xA8, 0xAA), (), "bank_05 SpriteDraw_Rope .char table", "verified"),
    (0x91, "HardhatBeetle $26", "gbc", (0x40, 0x42, 0x44), (), "bank_06 #_06A4D2 SpriteDraw_HardhatBeetle", "verified"),
    (0x91, "MiniMoldorm $18", "vanilla", (0x60, 0x62), (0x5D,), "bank_1D #_1DF7D3 (sizes inferred)", "inferred"),
    (0x92, "Stalfos $A7", "gbc", (0x00, 0x02, 0x04, 0x06, 0x08, 0x0A, 0x0E, 0x24), (0x2E,), "bank_0D #_0DC0F3-#_0DC20B SpriteDraw_Stalfos", "verified"),
    (0x92, "StalfosBone (thrown)", "vanilla", (), (0x2F, 0x3F), "bank_0D StalfosBone draw (8x8)", "inferred"),
    (0x92, "Bari $23/$24 + Biri", "vanilla", (0x20, 0x26), (0x22, 0x23, 0x32, 0x33, 0x30, 0x21), "bank_06 SpriteDraw_Bari #_06A39C + electrified SingleLarge", "verified"),
    (0x92, "Sparks $5B/$5C", "vanilla", (0x28,), (), "bank_06 SingleLarge ClassToChar[$5B]", "verified"),
    (0x93, "Blob $8F", "vanilla", (0x40, 0x42, 0x44), (0x60, 0x70), "bank_1E SpriteDraw_Blob #_1EB214", "verified"),
    (0x93, "Popo $4E/$4F", "vanilla", (0x40, 0x42), (), "bank_05 SpriteDraw_Popo #_05B89A", "verified"),
    (0x93, "StalfosKnight $91", "vanilla", (), (0x46, 0x48, 0x49, 0x4B, 0x4C, 0x61, 0x62, 0x64, 0x65, 0x66, 0x68, 0x69, 0x74), "bank_1E SpriteDraw_StalfosKnight (sizes inferred)", "inferred"),
    (0x98, "Wizzrobe $9B", "gbc", (0x86, 0x88, 0x8A, 0x8C, 0x8E, 0xA4), (0xB2, 0xB3), "bank_0D #_0DBD46 SpriteDraw_Wizzrobe", "verified"),
    (0x98, "Sluggula $20", "vanilla", (0x80, 0x82, 0x84, 0xA0, 0xAA, 0xAC), (), "bank_06 SingleLarge ClassToChar[$20]", "verified"),
    (0x9A, "Pokey $C7", "gbc", (0x80, 0x82, 0xA0, 0xA2), (), "bank_1D #_1DC7B7-#_1DC7C7 SpriteDraw_Pokey", "verified"),
    (0x9A, "ChainChomp $CA", "vanilla", (0x86, 0x8C, 0xA6, 0xA8, 0xAA), (0x8B,), "bank_06 SingleLarge + bank_1D #_1DC1F0 chain", "verified"),
    (0x9A, "SpikedRoller", "vanilla", (0x88, 0x89, 0x8E, 0x9E), (), "bank_05 #_058EA1 .char (16x16 via ORA #$02)", "verified"),
    (0x9F, "Popo $4E/$4F", "vanilla", (0x40, 0x42), (), "bank_05 SpriteDraw_Popo #_05B89A", "verified"),
)


def species_local_tiles(sheet: int, chars16, chars8) -> set[int]:
    """Sheet-local 8x8 tile indices (0..63) that the given OAM chars cover."""
    base = SHEET_SLOT_BASE[sheet]
    out: set[int] = set()
    for c in chars16:
        loc = c - base
        out.update((loc, loc + 1, loc + 16, loc + 17))
    for c in chars8:
        out.add(c - base)
    bad = [t for t in out if not 0 <= t < 64]
    if bad:
        raise ValueError(f"sheet 0x{sheet:02X}: chars outside slot: {bad}")
    return out


def _tile_hashes(grid: list[list[int]]) -> list[str]:
    """Short sha1 of each 8x8 tile's pixel indices, tile order 0..63."""
    out = []
    for t in range(64):
        tx, ty = (t % 16) * 8, (t // 16) * 8
        data = bytes(grid[ty + y][tx + x] for y in range(8) for x in range(8))
        out.append(hashlib.sha1(data).hexdigest()[:12])
    return out


def ownership_errors(sheet: int, changed: set[int]) -> list[str]:
    """Apply the SPECIES_TILES rules to one sheet's changed-tile set."""
    errs: list[str] = []
    gbc_owned: set[int] = set()
    for sid, actor, mode, c16, c8, _src, _st in SPECIES_TILES:
        if sid != sheet:
            continue
        owned = species_local_tiles(sheet, c16, c8)
        base = SHEET_SLOT_BASE[sheet]
        hit = owned & changed
        if mode == "gbc":
            gbc_owned |= owned
            miss = owned - changed
            if miss:
                errs.append(
                    f"(a) 0x{sheet:02X} {actor}: partial repaint, vanilla tiles "
                    + " ".join(f"${base + t:02X}" for t in sorted(miss))
                )
        elif hit:
            errs.append(
                f"(a) 0x{sheet:02X} {actor}: vanilla actor has changed tiles "
                + " ".join(f"${base + t:02X}" for t in sorted(hit))
            )
    stray = changed - gbc_owned
    if stray:
        base = SHEET_SLOT_BASE[sheet]
        errs.append(
            f"(b) 0x{sheet:02X}: changed tiles with no repainted owner "
            + " ".join(f"${base + t:02X}" for t in sorted(stray))
        )
    return errs


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_donor(rel_path: str) -> list[list[int]]:
    path = DONOR_ROOT / rel_path
    if not path.exists():
        raise FileNotFoundError(f"Missing GBC donor sprite PNG: {path}")
    img = Image.open(path)
    w, h = img.size
    px = img.load()
    return [[int(px[x, y]) & 0x03 for x in range(w)] for y in range(h)]


def _crop(
    donor: list[list[int]],
    x0: int,
    y0: int,
    w: int,
    h: int,
    *,
    hflip: bool = False,
    vflip: bool = False,
) -> list[list[int]]:
    rows: list[list[int]] = []
    for dy in range(h):
        sy = y0 + (h - 1 - dy if vflip else dy)
        row: list[int] = []
        for dx in range(w):
            sx = x0 + (w - 1 - dx if hflip else dx)
            row.append(donor[sy][sx])
        rows.append(row)
    return rows


def _mirror_lr(left_half: list[list[int]]) -> list[list[int]]:
    """Build a symmetric sprite block from an 8xH left half + H-flipped right half."""
    out: list[list[int]] = []
    for row in left_half:
        out.append(list(row) + list(reversed(row)))
    return out


def _map_palette(
    block: list[list[int]],
    pal_map: dict[int, int],
) -> list[list[int]]:
    return [[pal_map[v] for v in row] for row in block]


def _paste_block(
    grid: list[list[int]],
    px_x: int,
    px_y: int,
    block: list[list[int]],
    *,
    transparent_only: bool = False,
) -> None:
    for dy, row in enumerate(block):
        gy = px_y + dy
        if not (0 <= gy < sheet_codec.H):
            continue
        for dx, val in enumerate(row):
            gx = px_x + dx
            if not (0 <= gx < sheet_codec.W):
                continue
            if transparent_only and val == 0:
                continue
            grid[gy][gx] = val


def _clear_rect(grid: list[list[int]], px_x: int, px_y: int, w: int, h: int) -> None:
    for y in range(px_y, px_y + h):
        if 0 <= y < sheet_codec.H:
            for x in range(px_x, px_x + w):
                if 0 <= x < sheet_codec.W:
                    grid[y][x] = 0


def _blank_rows_like(w: int, h: int) -> list[list[int]]:
    return [[0] * w for _ in range(h)]


def _shift_y(block: list[list[int]], dy: int, out_h: int) -> list[list[int]]:
    w = len(block[0]) if block else 0
    out = _blank_rows_like(w, out_h)
    for y, row in enumerate(block):
        ny = y + dy
        if 0 <= ny < out_h:
            out[ny] = list(row)
    return out


# ---------------------------------------------------------------------------
# Per-sheet GBC donor compositions
# SNES 3bpp CGRAM convention observed live across Abyss dungeons:
#   0 = transparent
#   1 = #FFFFFF white highlight
#   5 = #292929 dark outline
#   SP1 (RedBari): 2=CD3110, 7=FF7331, 6=FFCD20, 3=398339, 4=52B494
#   SP2 (BlueBari): 2=4A52D5, 7=7B94FF, 6=8BD5FF, 3=62BDC5, 4=A4FFDE
#   SP3 (Stalfos 0xA7): 4=F6A46A peach/bone, 3=B45A29, 2=B4BD31, 6=F67B83
#   SP4 (Keese/Popo/Hardhat): 6=B494FF, 7=5273CD, 4=F6A46A, 3=B46229, 2=DE6262
#   SP5 (Blob/Pokey/Wizzrobe): cave 6=BDC58B,7=949C5A; volc 2=F6DE41,6=8BDE31
#   SP6 (Rope): cave 6=ACACFF,7=7B73EE; volc 6=FF9C4A,7=CD6A29
# ---------------------------------------------------------------------------


def _apply_0x92(grid: list[list[int]]) -> None:
    """Sheet 0x92 (Slot 0): GBC Stalfos ($00-$0F, $24, $2E, $2F, $3F) + GBC Bari ($20-$23, $30-$33)."""
    stalfos_png = _load_donor(
        "gfx_compressible/common/spr_gibdo_stalfos_rope_whisp_spark_bubble_beetle.png"
    )
    bari_png = _load_donor("gfx_compressible/ages/spr_armmimic_spikedroller_bari_biri.png")

    # Palette mapping on SP3 (0xA7 Stalfos) & SP5 (0x85): 1->5 outline, 2->4 peach/bone, 3->1 white
    stalfos_pal = {0: 0, 1: 5, 2: 4, 3: 1}
    # Full 16x16 GBC Stalfos is at (16, 0, 16, 16): pure skull = cols 4..11 rows 0..7; arms/torso = rows 4..15
    full_stalfos = _map_palette(_crop(stalfos_png, 16, 0, 16, 16), stalfos_pal)
    skull_front = _blank_rows_like(16, 8)
    for ry in range(8):
        for rx in range(3, 13):
            skull_front[ry][rx] = full_stalfos[ry][rx]
    skull_side = _blank_rows_like(16, 8)
    for ry in range(8):
        for rx in range(3, 13):
            skull_side[ry][max(0, rx - 1)] = skull_front[ry][rx]
    # Back of skull: fill eye sockets (rows 2..4, cols 5..10) with bright bone (1) + mid (4)
    skull_back = [list(r) for r in skull_front]
    for r_idx in (2, 3, 4):
        for c_idx in range(5, 11):
            if skull_back[r_idx][c_idx] == 5:
                skull_back[r_idx][c_idx] = 4 if r_idx == 4 else 1

    # SpriteDraw_Stalfos draws head ($00/$02/$04) at dy=-9..-10 and body ($06/$08/$0E/$24) at dy=0.
    # Place skull at y=5..12 inside 16x16 head tiles, so at dy=-9 it lands cleanly at y=-4..+3.
    for tx, sk in ((0, skull_front), (16, skull_side), (32, skull_back)):
        _clear_rect(grid, tx, 0, 16, 16)
        _paste_block(grid, tx, 5, sk)

    # Body tiles: take full arms + ribcage + pelvis + legs (rows 4..15, clearing skull center rows 0..3)
    body_base = [list(full_stalfos[y]) for y in range(4, 16)]  # 12px tall (rows 0..11 -> y=0..11)
    for ry in range(4):
        for rx in range(4, 12):
            body_base[ry][rx] = 0
    # Walk frame A: left leg raised 1px (rows 8..11 cols 2..7)
    body_walk_a = [list(r) for r in body_base]
    body_walk_b = [list(reversed(r)) for r in body_base]
    for c in range(2, 7):
        body_walk_a[9][c] = body_base[10][c]
        body_walk_a[10][c] = body_base[11][c]
        body_walk_a[11][c] = 0
    # Leap pose: arms + legs tucked 1px higher
    body_leap = [list(r) for r in body_base[:10]]
    for tx, dy, blk in (
        (48, 2, body_walk_a),    # $06
        (64, 2, body_walk_b),    # $08
        (80, 3, body_base),      # $0A crouch
        (96, 2, body_base),      # $0C stand
        (112, 1, body_leap),     # $0E leap
    ):
        _clear_rect(grid, tx, 0, 16, 16)
        _paste_block(grid, tx, dy, blk)

    # $24 (row 1, col 4..5): side walk body mirror
    _clear_rect(grid, 32, 16, 16, 16)
    _paste_block(grid, 32, 18, body_walk_b)
    # $2C (row 1, col 12..13): spare leg/crouch pose
    _clear_rect(grid, 96, 16, 16, 16)
    _paste_block(grid, 96, 18, body_walk_a)
    # $2E (row 1, col 14, 8x8): small trailing bone foot
    _clear_rect(grid, 112, 16, 8, 8)
    _paste_block(grid, 112, 16, [[0,0,0,0,0,0,0,0],[0,0,5,5,5,0,0,0],[0,5,1,1,4,5,0,0],[0,5,1,4,4,5,0,0],[0,0,5,5,5,0,0,0],[0,0,0,0,0,0,0,0],[0,0,0,0,0,0,0,0],[0,0,0,0,0,0,0,0]])

    # $2F & $3F (row 1/row 3, col 15): clean GBC diagonal & vertical bone halves
    bone_diag = [
        [0, 5, 5, 0, 0, 0, 0, 0],
        [5, 1, 1, 5, 0, 0, 0, 0],
        [5, 4, 1, 5, 0, 0, 0, 0],
        [0, 5, 1, 4, 5, 0, 0, 0],
        [0, 0, 5, 1, 4, 5, 0, 0],
        [0, 0, 0, 5, 1, 4, 5, 0],
        [0, 0, 0, 0, 5, 1, 1, 5],
        [0, 0, 0, 0, 0, 5, 5, 0],
    ]
    bone_vert = [
        [0, 0, 5, 5, 5, 5, 0, 0],
        [0, 5, 1, 4, 1, 1, 5, 0],
        [0, 5, 4, 1, 4, 5, 0, 0],
        [0, 0, 5, 1, 4, 5, 0, 0],
        [0, 0, 5, 1, 4, 5, 0, 0],
        [0, 0, 5, 4, 1, 5, 0, 0],
        [0, 5, 1, 4, 1, 1, 5, 0],
        [0, 0, 5, 5, 5, 5, 0, 0],
    ]
    _paste_block(grid, 120, 16, bone_diag)  # $2F
    _paste_block(grid, 120, 24, bone_vert)  # $3F

    # Red/Blue Bari ($20-$23 top 8x8, $30-$33 bottom 8x8 = cols 0..3 of row 1)
    # Drawn as mirrored 8x16 halves around X center!
    # Bari donor left halves live at x=96 (col C) & x=112 (col E) in spr_armmimic...
    bari_rest_pal = {0: 0, 1: 5, 2: 2, 3: 7}
    bari_zap_pal = {0: 0, 1: 5, 2: 7, 3: 1}
    bari_c = _crop(bari_png, 96, 0, 8, 16)
    bari_e = _crop(bari_png, 112, 0, 8, 16)
    for col_x, src, pmap in (
        (0, bari_c, bari_rest_pal),   # $20/$30
        (8, bari_e, bari_rest_pal),   # $21/$31
        (16, bari_c, bari_zap_pal),   # $22/$32
        (24, bari_e, bari_zap_pal),   # $23/$33
    ):
        _clear_rect(grid, col_x, 16, 8, 16)
        _paste_block(grid, col_x, 16, _map_palette(src, pmap))


def _merge_wizzrobe_side(left8: list[list[int]], right8: list[list[int]]) -> list[list[int]]:
    """Merge 8x16 back cape and 8x16 front face shifted 2px left, facing left."""
    out = _blank_rows_like(16, 16)
    for y in range(16):
        for x in range(8):
            if left8[y][x]:
                out[y][1 + x] = left8[y][x]
        for x in range(8):
            if right8[y][x]:
                out[y][7 + x] = right8[y][x]
    return [list(reversed(row)) for row in out]


def _apply_0x98(grid: list[list[int]]) -> None:
    """Sheet 0x98 (Slot 2): GBC Wizzrobe ($86-$8F, $A4-$A5, $B2-$B3) + Sluggula GBC blob."""
    wiz_png = _load_donor("gfx_compressible/common/spr_wizzrobe.png")
    # Wizzrobe ($9B) draws with OAM palette 0 (SP0: 1=#313120 dark outline, 7=green cloak, 3=#EECD73 gold/cream trim)
    wiz_pal = {0: 0, 1: 1, 2: 7, 3: 3}
    wiz_left = _crop(wiz_png, 0, 0, 8, 16)
    wiz_side0 = _map_palette(_merge_wizzrobe_side(wiz_left, _crop(wiz_png, 8, 0, 8, 16)), wiz_pal)
    wiz_side1 = _map_palette(_merge_wizzrobe_side(wiz_left, _crop(wiz_png, 16, 0, 8, 16)), wiz_pal)
    wiz_front = _mirror_lr(_map_palette(_crop(wiz_png, 24, 0, 8, 16), wiz_pal))
    wiz_back = _mirror_lr(_map_palette(_crop(wiz_png, 32, 0, 8, 16, hflip=True), wiz_pal))

    # Clear hat tip tiles $B2/$B3 (col 2..3, row 3) so full 16x16 GBC Wizzrobe draws cleanly at dy=0
    _clear_rect(grid, 16, 24, 16, 8)
    for tx, blk in (
        (48, wiz_front),   # $86
        (64, wiz_front),   # $88
        (80, wiz_side0),   # $8A
        (96, wiz_side1),   # $8C
        (112, wiz_back),   # $8E
    ):
        _clear_rect(grid, tx, 0, 16, 16)
        _paste_block(grid, tx, 0, blk)
    _clear_rect(grid, 32, 16, 16, 16)
    _paste_block(grid, 32, 16, wiz_front)  # $A4 cast frame

    # Sluggula ($80/$82/$84, $A0): replace with GBC Gel/Zol caterpillar look on SP5 (5 outline, 6/7 shades, 1 highlight)
    zol_png = _load_donor("gfx_compressible/ages/spr_zol_peahat_watertektite_moldorm_gel.png")
    slug_pal = {0: 0, 1: 5, 2: 7, 3: 6}
    zol_small = _mirror_lr(_map_palette(_crop(zol_png, 8, 0, 8, 16), slug_pal))
    zol_tall = _mirror_lr(_map_palette(_crop(zol_png, 16, 0, 8, 16), slug_pal))
    for tx, ty, blk in ((0, 0, zol_small), (16, 0, zol_tall), (32, 0, zol_small), (0, 16, zol_tall)):
        _clear_rect(grid, tx, ty, 16, 16)
        _paste_block(grid, tx, ty, blk)


def _apply_0x8F(grid: list[list[int]]) -> None:
    """Sheet 0x8F (Slot 2): GBC Keese ($80-$85) + GBC Rope ($A4-$AB)."""
    keese_png = _load_donor("gfx_compressible/common/spr_keese_firekeese_unknownbeams.png")
    stalfos_png = _load_donor(
        "gfx_compressible/common/spr_gibdo_stalfos_rope_whisp_spark_bubble_beetle.png"
    )

    # Keese (SP4: 1=white eyes, 5=outline, 7=deep blue-violet, 6=bright lavender)
    keese_pal = {0: 0, 1: 5, 2: 7, 3: 6}
    k_perch = _map_palette(_crop(keese_png, 0, 0, 16, 16), keese_pal)
    k_flap0 = _map_palette(_crop(keese_png, 16, 0, 16, 16), keese_pal)
    k_flap1 = _map_palette(_crop(keese_png, 32, 0, 16, 16), keese_pal)
    # Give perched Keese bright white eyes
    for blk in (k_perch, k_flap0, k_flap1):
        for y in range(16):
            for x in range(16):
                if blk[y][x] == 6:
                    blk[y][x] = 1
    for tx, blk in ((0, k_flap0), (16, k_flap1), (32, k_perch)):
        _clear_rect(grid, tx, 0, 16, 16)
        _paste_block(grid, tx, 0, blk)

    # Rope ($A4/$A6/$A8 = row 1 cols 4..9): SP6 (5=outline, 7=deep, 6=bright, 1=white eyes)
    rope_pal = {0: 0, 1: 5, 2: 7, 3: 1}
    head = _crop(stalfos_png, 48, 0, 8, 16)
    tail0 = _crop(stalfos_png, 56, 0, 8, 16)
    tail1 = _crop(stalfos_png, 64, 0, 8, 16)
    rope0 = _map_palette([head[r] + tail0[r] for r in range(16)], rope_pal)
    rope1 = _map_palette([head[r] + tail1[r] for r in range(16)], rope_pal)
    rope2 = _map_palette([head[r] + _crop(stalfos_png, 56, 0, 8, 16, vflip=True)[r] for r in range(16)], rope_pal)
    for tx, blk in ((32, rope0), (48, rope1), (64, rope2)):
        _clear_rect(grid, tx, 16, 16, 16)
        _paste_block(grid, tx, 16, blk)


def _apply_0x93(grid: list[list[int]]) -> None:
    """Sheet 0x93 (Slot 1): GBC Popo / Zol ($40-$45, $60-$61); preserve StalfosKnight."""
    zol_png = _load_donor("gfx_compressible/ages/spr_zol_peahat_watertektite_moldorm_gel.png")
    # SP4/SP5: 5=outline, 7=deep, 6=bright, 1=highlight
    zol_pal = {0: 0, 1: 5, 2: 7, 3: 6}
    zol_small = _mirror_lr(_map_palette(_crop(zol_png, 8, 0, 8, 16), zol_pal))
    zol_tall = _mirror_lr(_map_palette(_crop(zol_png, 16, 0, 8, 16), zol_pal))
    # Brighten eye pixels (#5/#7 -> 1) on lower dome
    for blk in (zol_small, zol_tall):
        for y in range(6, 13):
            for x in (5, 10):
                if blk[y][x] == 5 and y in (10, 11, 12):
                    blk[y][x] = 1

    for tx, blk in ((0, zol_small), (16, zol_tall), (32, zol_small)):
        _clear_rect(grid, tx, 0, 16, 16)
        _paste_block(grid, tx, 0, blk)
    # Also replace Popo ($60-$61) left tiles while keeping StalfosKnight ($61/$62/$64/$65/$68/$69/$74)!
    # Wait: SpriteDraw_StalfosKnight uses $48/$49/$4B/$4C/$61/$62/$64/$65/$68/$69/$74 — keep col 1+ ($61+) intact!


def _apply_0x9F(grid: list[list[int]]) -> None:
    """Sheet 0x9F (Slot 1): GBC Popo/Blob ($40-$43); preserve Hinox/Armos ($44-$7F)."""
    zol_png = _load_donor("gfx_compressible/ages/spr_zol_peahat_watertektite_moldorm_gel.png")
    zol_pal = {0: 0, 1: 5, 2: 7, 3: 6}
    zol_small = _mirror_lr(_map_palette(_crop(zol_png, 8, 0, 8, 16), zol_pal))
    zol_tall = _mirror_lr(_map_palette(_crop(zol_png, 16, 0, 8, 16), zol_pal))
    for tx, blk in ((0, zol_small), (16, zol_tall)):
        _clear_rect(grid, tx, 0, 16, 16)
        _paste_block(grid, tx, 0, blk)


def _apply_0x9A(grid: list[list[int]]) -> None:
    """Sheet 0x9A (Slot 2): GBC Pokey ($80-$83, $A0-$A3) + SpikedRoller ($88-$8F, $9E); preserve ChainChomp."""
    pokey_png = _load_donor("gfx_compressible/common/spr_pincer_pokey_armos.png")
    roller_png = _load_donor("gfx_compressible/ages/spr_armmimic_spikedroller_bari_biri.png")

    # Pokey (SP6 in Volcanic: 5=outline, 6=FF9C4A, 7=CD6A29, 4=73DEBD; eye=1 white)
    pokey_pal = {0: 0, 1: 5, 2: 7, 3: 6}
    pokey_head = _mirror_lr(_map_palette(_crop(pokey_png, 56, 0, 8, 16), pokey_pal))
    # Give Pokey white eyes at y=5, x=5/10
    for y in (5, 6):
        for x in (4, 5, 10, 11):
            if pokey_head[y][x] == 5 and y == 5 and x in (4, 11):
                pokey_head[y][x] = 1
    pokey_body = _mirror_lr(_map_palette(_crop(pokey_png, 64, 0, 8, 16), pokey_pal))

    _clear_rect(grid, 0, 0, 32, 16)
    _paste_block(grid, 0, 0, pokey_body)   # $80
    _paste_block(grid, 16, 0, pokey_body)  # $82 alt
    _clear_rect(grid, 0, 16, 32, 16)
    _paste_block(grid, 0, 16, pokey_head)  # $A0
    _paste_block(grid, 16, 16, pokey_head) # $A2 alt

    # SpikedRoller:
    # - Vertical roller draws $8E (top 8x8, col 14 row 0) + $9E (mid 8x8, col 14 row 1) + H-flips.
    # - Horizontal roller draws $88 (cap 8x8, col 8 row 0) + $89 (mid 8x8, col 9 row 0) + V-flips.
    # Keep col 8..9 row 1 ($98/$99) and col 15 untouched so ChainChomp is 100% preserved!
    roller_pal = {0: 0, 1: 5, 2: 7, 3: 1}
    vert_left = _map_palette(_crop(roller_png, 64, 0, 8, 16), roller_pal)
    _clear_rect(grid, 112, 0, 8, 16)
    _paste_block(grid, 112, 0, vert_left)  # $8E (y=0..7) + $9E (y=8..15)
    # Horizontal roller top-half 8x8 segments = transpose of vertical roller left-half (y=0..7,8..15 -> 8x8 each)
    horiz_cap = [[vert_left[x][y] for x in range(8)] for y in range(8)]
    horiz_mid = [[vert_left[8 + x][y] for x in range(8)] for y in range(8)]
    _clear_rect(grid, 64, 0, 16, 8)
    _paste_block(grid, 64, 0, horiz_cap)   # $88
    _paste_block(grid, 72, 0, horiz_mid)   # $89


def _apply_0x91(grid: list[list[int]]) -> None:
    """Sheet 0x91 (Slot 1): GBC Hardhat Beetle ($40, $42, $44); preserve MiniMoldorm/MiniHelmasaur."""
    beetle_png = _load_donor(
        "gfx_compressible/common/spr_polsvoice_hardhatbeetle_spikedbeetle_beamon.png"
    )
    # SP4: 1=white, 5=outline, 2=DE6262 coral-red shell/trim, 3=B46229 brown, 4=F6A46A peach
    beetle_pal = {0: 0, 1: 5, 2: 2, 3: 1}
    # Symmetric 16x16 GBC Hardhat Beetle lives in col E (x=112..119) + col B (x=88..95) mirrored!
    hb_main = _mirror_lr(_map_palette(_crop(beetle_png, 112, 0, 8, 16), beetle_pal))
    hb_alt = _mirror_lr(_map_palette(_crop(beetle_png, 88, 0, 8, 16), beetle_pal))
    # SpriteDraw_HardhatBeetle draws $40 at dy=-4 and $42/$44 at dy=+2 (6px below).
    # Top 12px (rows 2..13 -> y=2..13) in $40, bottom rim+feet (rows 12..15 -> y=8..11) in $42/$44.
    top_dome = [list(r) for r in hb_main[2:14]]
    legs_a = _blank_rows_like(16, 16)
    legs_b = _blank_rows_like(16, 16)
    for idx, r_idx in enumerate(range(12, 16)):
        legs_a[8 + idx] = list(hb_main[r_idx])
        legs_b[8 + idx] = list(hb_alt[r_idx])

    _clear_rect(grid, 0, 0, 48, 16)
    _paste_block(grid, 0, 2, top_dome)   # $40
    _paste_block(grid, 16, 0, legs_a)    # $42
    _paste_block(grid, 32, 0, legs_b)    # $44


BUILDERS: dict[int, Callable[[list[list[int]]], None]] = {
    0x8F: _apply_0x8F,
    0x91: _apply_0x91,
    0x92: _apply_0x92,
    0x93: _apply_0x93,
    0x98: _apply_0x98,
    0x9A: _apply_0x9A,
    0x9F: _apply_0x9F,
}


def _render_asm_data(entries: list[dict]) -> str:
    lines = [
        "; =========================================================",
        "; Generated by Scripts/Generate/gen_abyss_gbc_sprites.py",
        "; Eon Abyss Indoor GBC Sprite Sheets (3bpp LC-LZ2, Bank $69)",
        "; Strictly bounded inside $69:9000..$69:BFFF (below ColorSub $69C000).",
        "; =========================================================",
        "",
        "pushpc",
        f"org ${DATA_ORG_START:06X} ; @manifest-org-bank=$69",
        "if defined(\"MidframeGuards_Bank69End\")",
        f"  assert MidframeGuards_Bank69End <= ${DATA_ORG_START:06X}, \"MidframeGuards overlapped AbyssGbcSprites ($699000)\"",
        "endif",
        "",
        "AbyssGbcSpr_DataStart:",
    ]
    for e in entries:
        sid = e["sheet_id"]
        lbl = e["label"]
        rel = e["lz2_path"]
        lines.append(f"  {lbl}:")
        lines.append(f"    incbin \"{rel}\"")
    lines += [
        "AbyssGbcSpr_DataEnd:",
        f"assert pc() <= ${DATA_ORG_END:06X}, \"AbyssGbcSpr data exceeded $69:9000..$69:BFFF\"",
        "pullpc",
        "",
    ]
    return "\n".join(lines)


def _render_preview(entries: list[dict], grids: dict[int, list[list[int]]], out_path: Path) -> None:
    scale = 4
    row_h = 32 * scale + 28
    canvas = Image.new("RGB", (128 * scale + 32, row_h * len(entries) + 16), (24, 24, 32))
    draw = ImageDraw.Draw(canvas)
    pal8 = [
        (24, 24, 32),
        (255, 255, 255),
        (205, 50, 20),
        (57, 131, 57),
        (246, 164, 106),
        (15, 15, 20),
        (255, 205, 32),
        (82, 115, 205),
    ]
    for idx, e in enumerate(entries):
        sid = int(e["sheet_id"], 16)
        grid = grids[sid]
        im = Image.new("RGB", (128, 32))
        px = im.load()
        for y in range(32):
            for x in range(128):
                px[x, y] = pal8[grid[y][x]]
        y0 = 8 + idx * row_h
        draw.text(
            (8, y0),
            f"Sheet 0x{sid:02X} ({e['lz2_bytes']} B LZ2)",
            fill=(255, 230, 120),
        )
        canvas.paste(im.resize((128 * scale, 32 * scale), Image.NEAREST), (8, y0 + 22))
        for c in range(17):
            gx = 8 + c * 8 * scale
            draw.line(
                [(gx, y0 + 22), (gx, y0 + 22 + 32 * scale)],
                fill=(220, 70, 70) if c % 2 == 0 else (75, 75, 95),
            )
        for r in range(5):
            gy = y0 + 22 + r * 8 * scale
            draw.line(
                [(8, gy), (8 + 128 * scale, gy)],
                fill=(220, 70, 70) if r % 2 == 0 else (75, 75, 95),
            )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def cmd_build(base_rom_path: Path, preview_path: Path | None) -> int:
    rom = base_rom_path.read_bytes()
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    entries: list[dict] = []
    grids: dict[int, list[list[int]]] = {}
    total_bytes = 0

    for sid in TARGET_SHEETS:
        b, hi, lo = rom[0x11FD00 + sid], rom[0x11FE00 + sid], rom[0x11FF00 + sid]
        snes = (b << 16) | (hi << 8) | lo
        raw, orig_comp_len = sheet_table.decomp(rom, snes)
        grid = sheet_codec.sheet_to_grid(raw)
        base_tiles = _tile_hashes(grid)
        BUILDERS[sid](grid)

        txt_str = sheet_codec.grid_to_text(grid)
        raw_out = sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(txt_str))
        comp_out = lz2.compress(raw_out)
        # Roundtrip self-check
        if lz2.decompress(comp_out)[0] != raw_out:
            raise AssertionError(f"LZ2 roundtrip mismatch for sheet 0x{sid:02X}")

        txt_rel = f"Dungeons/Data/abyss_gbc_sprites/sheet_{sid:02X}.txt"
        lz2_rel = f"Dungeons/Data/abyss_gbc_sprites/sheet_{sid:02X}.lz2"
        (REPO_ROOT / txt_rel).write_text(txt_str, encoding="utf-8")
        (REPO_ROOT / lz2_rel).write_bytes(comp_out)

        total_bytes += len(comp_out)
        grids[sid] = grid
        entries.append(
            {
                "sheet_id": f"0x{sid:02X}",
                "label": f"AbyssGbcSpr_Sheet_{sid:02X}",
                "txt_path": txt_rel,
                "lz2_path": lz2_rel,
                "orig_comp_bytes": orig_comp_len,
                "lz2_bytes": len(comp_out),
                "lz2_sha256": _sha256(comp_out),
                "txt_sha256": _sha256(txt_str.encode("utf-8")),
                "base_tile_sha1_12": base_tiles,
            }
        )

    if total_bytes > DATA_MAX_BYTES:
        raise RuntimeError(
            f"Compressed sheets total {total_bytes} B exceeds $69:9000..$69:BFFF ({DATA_MAX_BYTES} B)"
        )

    asm_text = _render_asm_data(entries)
    ASM_DATA_PATH.write_text(asm_text, encoding="utf-8")

    manifest = {
        "schema": "abyss-gbc-indoor-sprites/v1",
        "gate": "$1B != 0 && $7EF3CA == $40",
        "data_region": {
            "start_snes": f"${DATA_ORG_START:06X}",
            "end_snes": f"${DATA_ORG_END:06X}",
            "budget_bytes": DATA_MAX_BYTES,
            "used_bytes": total_bytes,
            "free_bytes": DATA_MAX_BYTES - total_bytes,
        },
        "sheets": entries,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    if preview_path is not None:
        _render_preview(entries, grids, preview_path)

    print(
        f"build OK: {len(entries)} sheets, {total_bytes}/{DATA_MAX_BYTES} B used "
        f"({DATA_MAX_BYTES - total_bytes} B free in $69:9000..$69:BFFF)"
    )
    return 0


def cmd_check() -> int:
    if not MANIFEST_PATH.exists():
        print(f"ERROR: missing manifest {MANIFEST_PATH}", file=sys.stderr)
        return 1
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    entries = manifest["sheets"]
    expected_ids = [f"0x{sid:02X}" for sid in TARGET_SHEETS]
    actual_ids = [e["sheet_id"] for e in entries]
    if actual_ids != expected_ids:
        print(f"ERROR: sheet list mismatch {actual_ids} != {expected_ids}", file=sys.stderr)
        return 1

    total_bytes = 0
    own_errs: list[str] = []
    for e in entries:
        sid = int(e["sheet_id"], 16)
        base_tiles = e.get("base_tile_sha1_12")
        if not isinstance(base_tiles, list) or len(base_tiles) != 64:
            print(f"ERROR: {e['sheet_id']} has no base_tile_sha1_12; rerun build", file=sys.stderr)
            return 1
        cur_tiles = _tile_hashes(
            sheet_codec.text_to_grid((REPO_ROOT / e["txt_path"]).read_text(encoding="utf-8"))
        )
        changed = {t for t in range(64) if cur_tiles[t] != base_tiles[t]}
        own_errs += ownership_errors(sid, changed)
    if own_errs:
        for msg in own_errs:
            print(f"ERROR: ownership {msg}", file=sys.stderr)
        print(f"ERROR: {len(own_errs)} tile ownership violation(s)", file=sys.stderr)
        return 1

    for e in entries:
        txt_p = REPO_ROOT / e["txt_path"]
        lz2_p = REPO_ROOT / e["lz2_path"]
        txt_str = txt_p.read_text(encoding="utf-8")
        if _sha256(txt_str.encode("utf-8")) != e["txt_sha256"]:
            print(f"ERROR: txt sha256 drift for {e['sheet_id']}", file=sys.stderr)
            return 1
        raw = sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(txt_str))
        comp_expected = lz2.compress(raw)
        comp_disk = lz2_p.read_bytes()
        if comp_expected != comp_disk:
            print(f"ERROR: lz2 mismatch vs txt for {e['sheet_id']}", file=sys.stderr)
            return 1
        if len(comp_disk) != e["lz2_bytes"] or _sha256(comp_disk) != e["lz2_sha256"]:
            print(f"ERROR: manifest metadata mismatch for {e['sheet_id']}", file=sys.stderr)
            return 1
        total_bytes += len(comp_disk)

    if total_bytes > DATA_MAX_BYTES:
        print(
            f"ERROR: total bytes {total_bytes} exceeds limit {DATA_MAX_BYTES}",
            file=sys.stderr,
        )
        return 1
    if manifest["data_region"]["used_bytes"] != total_bytes:
        print("ERROR: manifest used_bytes mismatch", file=sys.stderr)
        return 1

    asm_expected = _render_asm_data(entries)
    if not ASM_DATA_PATH.exists() or ASM_DATA_PATH.read_text(encoding="utf-8") != asm_expected:
        print(f"ERROR: {ASM_DATA_PATH} is out of date", file=sys.stderr)
        return 1

    print(
        f"check OK: {len(entries)} sheets verified, {total_bytes}/{DATA_MAX_BYTES} B "
        f"({DATA_MAX_BYTES - total_bytes} B free in $69:9000..$69:BFFF)"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode",
        nargs="?",
        default="check",
        choices=("build", "check"),
        help="build sheets from base ROM or verify committed outputs (default: check)",
    )
    parser.add_argument("--check", action="store_true", help="alias for check mode")
    parser.add_argument(
        "--base-rom",
        type=Path,
        default=Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/b2-trunk-converge/rom"),
        help="Base unpatched/b2 ROM to extract untouched non-enemy tiles from (build mode)",
    )
    parser.add_argument("--preview", type=Path, default=None, help="Optional preview atlas PNG")
    args = parser.parse_args(argv)

    if args.check or args.mode == "check":
        return cmd_check()
    return cmd_build(args.base_rom, args.preview)


if __name__ == "__main__":
    raise SystemExit(main())
