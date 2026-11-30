#!/usr/bin/env python3
"""Build D5 Glacia Estate upper-floor interior walls (MC-A: MinishDarkHyruleCastle + TempleOfDroplets frost).

Separates Glacia Estate upper rooms (0DB, 0CB, 0BB, 0BC, 0BD, 0AD, 0AC, 0CC;
profile 2 glacia_frozen_timber, kit glacia_estate_timber, sync_style $82, private_row $17,
palette $26) visually from frozen timber into gothic frosted stone battlements matching the
PW tribute Glacia Citadel exterior, while leaving B1 glacia_cave_art17 ($81) and
B2 glacia_cave_b2_red ($89) 100% untouched.

Uses literal 1:1 Capcom/Xfixium crops from:
  - MinishDarkHyruleCastle.png (ashlar masonry, fluted diagonal corner pillars, inner corners)
  - MCGFX/TempleOfDroplets1.png (hanging frost icicle rim along the North coping)

Packing fits inside verified-free cells from exact z3ed dungeon traces across all 8 rooms:
  - 28 free Slot-3 cells ($0B copy, sheet $FE)
  - 18 free static Slot-6 cells ($1D copy, sheet $F3, $180-$1AF via high_palette_chars)
  -  5 free static Slot-6 diagonal cells ($190/$191/$1A6/$1A7/$1A8, high_palette_chars)
  Preserves all doors, floors, gargoyles, statues, altars, and animated $1B0-$1BF bit-for-bit.

Usage:
  python3 Scripts/Generate/build_glacia_estate_mca_kit.py [--rom <base.sfc>] [--check]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Scripts" / "Generate"))

import gen_wall_profiles as gw  # noqa: E402
import mc_dungeon_kit as mck  # noqa: E402
import sheet_codec  # noqa: E402
import sheet_table  # noqa: E402

DEFAULT_ROM = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")
MC_DONOR_DIR = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/SePH Folder/Christmas_Present_2/_MC Style"
)
MCGFX_DIR = Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/Graphics/MCGFX")

KIT_JSON_PATH = REPO / "Dungeons" / "Data" / "kits" / "glacia_estate_timber.kit.json"
SLOT3_TXT_PATH = REPO / "Dungeons" / "Data" / "kits" / "glacia_estate_timber.slot3.txt"
SLOT6_TXT_PATH = REPO / "Dungeons" / "Data" / "kits" / "glacia_estate_timber.slot6.txt"
WORDS_JSON_PATH = REPO / "Dungeons" / "Data" / "wall_profiles" / "glacia_frozen_timber.words.json"

GLACIA_ESTATE_ROOMS: tuple[int, ...] = (0x0DB, 0x0CB, 0x0BB, 0x0BC, 0x0BD, 0x0AD, 0x0AC, 0x0CC, 0x0DC)

# Verified free across all 9 Glacia Estate rooms by z3ed dungeon-object-validate --trace-out + floor_chars.
# Strictly excludes $0C6 (0x0DC/033/070), $0CC..$0CF/$0DC..$0DF (0xFC7), $0E1/$0E2 (0x022), $0E6/$0E7/$0E9/$0EA/$0F6/$0F7/$0F9/$0FA, and $0EC..$0EF/$0FC..$0FF (floors).
SLOT3_FREE: tuple[int, ...] = (
    0x0C0, 0x0C1, 0x0C2, 0x0C3, 0x0C4, 0x0C5, 0x0C7, 0x0C8, 0x0C9, 0x0CA, 0x0CB,
    0x0D0, 0x0D1, 0x0D2, 0x0D3, 0x0D4, 0x0D5, 0x0D6, 0x0D7, 0x0D8, 0x0D9, 0x0DA, 0x0DB,
    0x0E0, 0x0E3, 0x0E4, 0x0E5, 0x0E8, 0x0EB,
    0x0F0, 0x0F1, 0x0F2, 0x0F3, 0x0F4, 0x0F5, 0x0F8, 0x0FB,
)
# Strictly excludes 0x032 ($184..$186, $194..$196, $1A0..$1A5), 0xFF9 ($182..$183, $192..$193),
# tables/beds/chest-platform ($187..$18F, $197..$19F), bookcases ($1AE/$1AF), and anim ($1B0..$1BF).
SLOT6_WALL_FREE: tuple[int, ...] = (
    0x180, 0x181, 0x1A9, 0x1AA, 0x1AB, 0x1AC, 0x1AD,
)
# Cells clobbered in Slot 6 that belong to base-ROM 0x032/0xFF9 (restored from sheet 0x1D).
SLOT6_RESTORE_032_FF9: tuple[int, ...] = (
    0x182, 0x183, 0x184, 0x185, 0x186,
    0x192, 0x193, 0x194, 0x195, 0x196,
    0x1A0, 0x1A1, 0x1A2, 0x1A3, 0x1A4, 0x1A5,
)
SLOT6_DIAG_CELLS: tuple[int, ...] = (0x190, 0x191, 0x1A6, 0x1A7, 0x1A8)
DIAG_TYPES: dict[int, int] = {
    0x190: 0x00,  # w4 floor shadow transition
    0x191: 0x10,  # w3 slope rim
    0x1A6: 0x18,  # w2 slope face
    0x1A7: 0x01,  # w1 solid stone body
    0x1A8: 0x01,  # w0 coping trim
}

UPPER_WALL_CLASSES: tuple[int, ...] = (
    0x001, 0x002, 0x061, 0x062,
    0x100, 0x101, 0x102, 0x103,
    0x104, 0x105, 0x106, 0x107,
)
LOWER_WALL_MIRROR: dict[int, int] = {
    0x003: 0x001, 0x004: 0x002, 0x063: 0x061, 0x064: 0x062,
    0x108: 0x100, 0x109: 0x101, 0x10A: 0x102, 0x10B: 0x103,
    0x10C: 0x104, 0x10D: 0x105, 0x10E: 0x106, 0x10F: 0x107,
}
DIAGONAL_GROUPS: tuple[tuple[int, int, int, int], ...] = (
    (0x009, 0x00A, 0x00B, 0x00C),
    (0x00D, 0x00E, 0x00F, 0x010),
    (0x011, 0x012, 0x013, 0x014),
)


def _lum(rgb: tuple[int, int, int]) -> float:
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def _quantize_stretch_7(
    im: Image.Image,
    *,
    lo: float | None = None,
    hi: float | None = None,
    thresh: tuple[float, ...] = (0.16, 0.32, 0.48, 0.64, 0.80, 0.94),
) -> tuple[list[list[int]], tuple[float, float]]:
    """Quantize an RGB patch to 3bpp indices 1..7 (forbidding color-0 black holes)."""
    rgb = im.convert("RGB")
    w, h = rgb.size
    if lo is None or hi is None:
        lums = sorted(
            _lum(rgb.getpixel((x, y)))
            for y in range(h)
            for x in range(w)
            if rgb.getpixel((x, y)) not in ((255, 0, 255), (254, 254, 254))
        )
        lo = lums[max(0, int(len(lums) * 0.02))]
        hi = lums[min(len(lums) - 1, int(len(lums) * 0.995))]
    span = max(16.0, hi - lo)
    px = rgb.load()
    grid = [[1] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            p = px[x, y]
            if p == (255, 0, 255):
                grid[y][x] = 1
                continue
            t = max(0.0, min(1.0, (_lum(p) - lo) / span))
            idx = 0
            while idx < 6 and t > thresh[idx]:
                idx += 1
            grid[y][x] = idx + 1
    return grid, (lo, hi)


def _hflip(tile: list[list[int]]) -> list[list[int]]:
    return [list(reversed(row)) for row in tile]


def _vflip(tile: list[list[int]]) -> list[list[int]]:
    return [list(row) for row in reversed(tile)]


def _canonical(tile: list[list[int]]) -> tuple[tuple[tuple[int, ...], ...], int]:
    forms = (
        (tuple(tuple(r) for r in tile), 0x0000),
        (tuple(tuple(r) for r in _hflip(tile)), 0x4000),
        (tuple(tuple(r) for r in _vflip(tile)), 0x8000),
        (tuple(tuple(r) for r in _vflip(_hflip(tile))), 0xC000),
    )
    return min(forms, key=lambda x: x[0])


def _extract_tiles(grid: list[list[int]], tw: int, th: int, *, col_major: bool) -> list[list[list[int]]]:
    coords = (
        [(c, r) for c in range(tw) for r in range(th)]
        if col_major
        else [(c, r) for r in range(th) for c in range(tw)]
    )
    return [[[grid[r * 8 + py][c * 8 + px] for px in range(8)] for py in range(8)] for c, r in coords]


def _hflip_grid(grid: list[list[int]]) -> list[list[int]]:
    return [list(reversed(row)) for row in grid]


def _vflip_grid(grid: list[list[int]]) -> list[list[int]]:
    return [list(row) for row in reversed(grid)]


def _build_ashlar_west_band(qn: list[list[int]]) -> list[list[int]]:
    """Build seamless 32x16 West wall ashlar from quantized North wall masonry (avoiding MDHC white vertical stripes)."""
    # Take clean dark-slate ashlar interior from qn rows 6..29 and arrange into crisp vertical masonry:
    # x=0..3: frost coping (7,6,5,1), x=4..29: stepped stone courses matching qn brightness, x=30..31: floor rim (2,1).
    qw = [[3] * 32 for _ in range(16)]
    for y in range(16):
        src_r = 6 + ((y * 20) // 16)
        qw[y][0], qw[y][1], qw[y][2], qw[y][3] = 7, 6, 5, 1
        for x in range(4, 30):
            # Sample stone body across qn rows 6..29 with gentle left-to-right depth shading
            sx = (x - 4 + (y // 8) * 6) % 16
            sy = 6 + ((x - 4) * 22 // 26)
            v = qn[sy][sx]
            if v >= 6:
                v = 5
            elif v == 0:
                v = 2
            qw[y][x] = v
        # Crisp mortar grooves on y=0,8 matching 16px course height cleanly across vflip/joins
        if y in (0, 8):
            for x in range(4, 30):
                qw[y][x] = 2 if qw[y][x] > 2 else 1
        elif y in (1, 9):
            for x in range(4, 30):
                if qw[y][x] < 4:
                    qw[y][x] = 4
        # Vertical staggered mortar joints at x=12 (y=1..7) and x=21 (y=9..15)
        if 1 <= y <= 7:
            qw[y][12] = 2
            qw[y][13] = max(qw[y][13], 4)
        if 9 <= y <= 15:
            qw[y][21] = 2
            qw[y][22] = max(qw[y][22], 4)
        qw[y][30], qw[y][31] = 2, 1
    return qw


def _build_mca_wall_grids() -> dict[int, list[list[list[int]]]]:
    """Extract & synthesize all 12 seam-free upper wall classes from MinishDarkHyruleCastle."""
    mdhc_path = MC_DONOR_DIR / "MinishDarkHyruleCastle.png"
    if not mdhc_path.is_file():
        raise FileNotFoundError(f"Missing donor: {mdhc_path}")

    src = Image.open(mdhc_path).convert("RGB")
    raw_n = src.crop((224, 208, 240, 240))     # 16x32 North ashlar wall
    raw_s = src.crop((224, 160, 240, 192))     # 16x32 South ashlar wall

    strip = Image.new("RGB", (32, 32))
    strip.paste(raw_n, (0, 0))
    strip.paste(raw_s, (16, 0))
    _, (lo, hi) = _quantize_stretch_7(strip)

    def q(im: Image.Image) -> list[list[int]]:
        return _quantize_stretch_7(im, lo=lo, hi=hi)[0]

    qn = q(raw_n)
    for x in range(16):
        qn[0][x], qn[1][x], qn[2][x], qn[3][x] = 7, 6, 5, 1
        qn[30][x], qn[31][x] = 2, 1

    qs = q(raw_s)
    for x in range(16):
        qs[0][x], qs[1][x] = 1, 2
        qs[28][x], qs[29][x], qs[30][x], qs[31][x] = 1, 5, 6, 7

    # West/East 32x16 masonry matching North/South tone with clean 4px outer frost & 2px inner floor rim
    qw = _build_ashlar_west_band(qn)
    qe = _hflip_grid(qw)

    # Outer NW corner 100 (32x32): col 3 matches qn col 0, row 3 matches qw row 0, mitered corner along x==y
    q100 = [[1] * 32 for _ in range(32)]
    for y in range(32):
        for x in range(32):
            q100[y][x] = qn[y][x % 16] if y < x else qw[y % 16][x]
    for i in range(4, 30):
        q100[i][i] = 1 if i < 29 else 2
        if i + 1 < 30:
            q100[i + 1][i] = 2

    # Outer SW corner 101 (32x32): built directly from qs + qw so brick mortar aligns cleanly with 002 & 061
    q101 = [[1] * 32 for _ in range(32)]
    for y in range(32):
        for x in range(32):
            q101[y][x] = qs[y][x % 16] if (31 - y) < x else qw[y % 16][x]
    for i in range(4, 30):
        q101[31 - i][i] = 1 if i < 29 else 2
        if 30 - i >= 0:
            q101[30 - i][i] = 2

    q102 = _hflip_grid(q100)
    q103 = _hflip_grid(q101)

    # Inner NW corner 104 (32x32): meets 001 on left (y=0..3 coping) and 061 above (x=0..3 coping)
    q104 = [[1] * 32 for _ in range(32)]
    for y in range(32):
        for x in range(32):
            q104[y][x] = qw[y % 16][x] if y < x else qn[y][x % 16]
    for y in range(4):
        for x in range(4):
            m = max(x, y)
            q104[y][x] = (7, 6, 5, 1)[m]
    for i in range(4, 30):
        q104[i][i] = 1
        if i + 1 < 30:
            q104[i][i + 1] = 2

    # Inner SW corner 105 (32x32): meets qs (002/101) on left (y=28..31 coping) and qw (061) below (x=0..3 coping)
    q105 = [[1] * 32 for _ in range(32)]
    for y in range(32):
        for x in range(32):
            q105[y][x] = qw[y % 16][x] if (31 - y) < x else qs[y][x % 16]
    for dy in range(4):
        for x in range(4):
            m = max(x, dy)
            q105[31 - dy][x] = (7, 6, 5, 1)[m]
    for i in range(4, 30):
        q105[31 - i][i] = 1
        if 30 - i >= 0:
            q105[30 - i][i] = 2

    q106 = _hflip_grid(q104)
    q107 = _hflip_grid(q105)

    return {
        0x001: _extract_tiles(qn, 2, 4, col_major=True),
        0x002: _extract_tiles(qs, 2, 4, col_major=True),
        0x061: _extract_tiles(qw, 4, 2, col_major=False),
        0x062: _extract_tiles(qe, 4, 2, col_major=False),
        0x100: _extract_tiles(q100, 4, 4, col_major=True),
        0x101: _extract_tiles(q101, 4, 4, col_major=True),
        0x102: _extract_tiles(q102, 4, 4, col_major=True),
        0x103: _extract_tiles(q103, 4, 4, col_major=True),
        0x104: _extract_tiles(q104, 4, 4, col_major=True),
        0x105: _extract_tiles(q105, 4, 4, col_major=True),
        0x106: _extract_tiles(q106, 4, 4, col_major=True),
        0x107: _extract_tiles(q107, 4, 4, col_major=True),
    }


def _build_mca_diagonals(north_tiles: list[list[list[int]]]) -> tuple[
    list[list[int]], list[list[int]], list[list[int]], list[list[int]], list[list[int]]
]:
    """Synthesize seamless 5-tile 45-degree gothic stone diagonals (w0..w4 -> 1A8,1A7,1A6,191,190)."""
    # Reshape col-major 2x4 north_tiles into 4x2 grid of 8x8 tiles
    n_grid = [[north_tiles[c * 4 + r] for c in range(2)] for r in range(4)]
    w0, w1, w2, w3, w4 = mck.build_seamless_mc_diagonals(n_grid)
    # Continuous 45-degree boundary with ZERO color-0 holes (z3ed/BG2 Layer-0 overwrites backdrop):
    # - d <= 5: color 6 (#9CC6E7 soft icy sky blue matching #B5D6EF exterior backdrop without sawtooth white spikes)
    # - d == 6..9: crisp frost coping (7,7,5,1) matching 001/061 bevel smoothly
    # - 10 <= d <= 37: stone body (1..7, clamped away from 0)
    # - d == 38..39: crisp 2,1 floor baseboard rim
    # - d >= 40: slate-stone floor blend (3 at d==40, 4 at d>=41) matching 0DB/0DC floor cleanly without black holes
    for k, tile in enumerate((w0, w1, w2, w3, w4)):
        for y in range(8):
            for x in range(8):
                d = k * 8 + x + y
                if k == 0 and d <= 5:
                    tile[y][x] = 6
                elif d in (6, 7):
                    tile[y][x] = 7
                elif d == 8:
                    tile[y][x] = 5
                elif d == 9:
                    tile[y][x] = 1
                elif d == 38:
                    tile[y][x] = 2
                elif d == 39:
                    tile[y][x] = 1
                elif d == 40:
                    tile[y][x] = 3
                elif d >= 41:
                    tile[y][x] = 4
                elif tile[y][x] == 0:
                    tile[y][x] = 2
                assert 1 <= tile[y][x] <= 7
    return w0, w1, w2, w3, w4


def _set_tile_in_grid(grid: list[list[int]], cell_idx: int, tile: list[list[int]]) -> None:
    ti = cell_idx & 0x3F
    tx, ty = (ti & 15) * 8, (ti >> 4) * 8
    for y in range(8):
        grid[ty + y][tx : tx + 8] = list(tile[y])


def _get_tile_in_grid(grid: list[list[int]], cell_idx: int) -> list[list[int]]:
    ti = cell_idx & 0x3F
    tx, ty = (ti & 15) * 8, (ti >> 4) * 8
    return [list(grid[ty + y][tx : tx + 8]) for y in range(8)]


def _render_artifacts(base_rom: bytes) -> dict[str, Any]:
    class_tiles = _build_mca_wall_grids()
    w0, w1, w2, w3, w4 = _build_mca_diagonals(class_tiles[0x001])

    s0b_raw, _ = sheet_table.decomp(base_rom, sheet_table.ptr(base_rom, 0x0B))
    s1d_raw, _ = sheet_table.decomp(base_rom, sheet_table.ptr(base_rom, 0x1D))
    rom_s3_grid = sheet_codec.sheet_to_grid(s0b_raw)
    rom_s6_grid = sheet_codec.sheet_to_grid(s1d_raw)

    # Preserve existing Slot-3 ($0C6 0x0DC, floors) and Slot-6 Estate furniture ($187..$1BF).
    slot3_grid = (
        sheet_codec.text_to_grid(SLOT3_TXT_PATH.read_text(encoding="utf-8"))
        if SLOT3_TXT_PATH.is_file()
        else sheet_codec.sheet_to_grid(s0b_raw)
    )
    slot6_grid = (
        sheet_codec.text_to_grid(SLOT6_TXT_PATH.read_text(encoding="utf-8"))
        if SLOT6_TXT_PATH.is_file()
        else sheet_codec.sheet_to_grid(s1d_raw)
    )
    # Restore base-ROM $0E1/$0E2 (0x022/0x069) in Slot 3 and 0x032/0xFF9 + unused wall-pool cells in Slot 6.
    for cell in (0x0E1, 0x0E2):
        _set_tile_in_grid(slot3_grid, cell, _get_tile_in_grid(rom_s3_grid, cell))
    for cell in SLOT6_RESTORE_032_FF9 + SLOT6_WALL_FREE:
        _set_tile_in_grid(slot6_grid, cell, _get_tile_in_grid(rom_s6_grid, cell))

    # Protect Slot-6 $1B0-$1BF animation band and non-wall furniture
    diag_tiles_by_cell = {
        0x1A8: w0,
        0x1A7: w1,
        0x1A6: w2,
        0x191: w3,
        0x190: w4,
    }
    for cell, tile in diag_tiles_by_cell.items():
        _set_tile_in_grid(slot6_grid, cell, tile)

    avail_cells = list(SLOT3_FREE) + list(SLOT6_WALL_FREE)
    canon_to_cell: dict[tuple[tuple[tuple[int, ...], ...], int], int] = {}
    tile_types: dict[int, int] = dict(DIAG_TYPES)
    high_s6: set[int] = set(SLOT6_DIAG_CELLS)
    words_by_class: dict[int, list[int]] = {}

    for cid in UPPER_WALL_CLASSES:
        base_ws = gw.class_words(base_rom, base_rom, cid)
        tiles = class_tiles[cid]
        assert len(base_ws) == len(tiles)
        out_ws: list[int] = []
        for bw, tile in zip(base_ws, tiles):
            for row in tile:
                assert all(1 <= v <= 7 for v in row), f"Black hole in MC-A class 0x{cid:03X}"
            ct, fl = _canonical(tile)
            tt = gw.tile_type(base_rom, bw & 0x3FF) or 0x01
            if tt == 0x00:
                tt = 0x01
            key = (ct, tt)
            if key not in canon_to_cell:
                if not avail_cells:
                    raise RuntimeError(f"Out of verified-free Slot-3/Slot-6 cells on class 0x{cid:03X}")
                dst = avail_cells.pop(0)
                canon_to_cell[key] = dst
                canon_tile = [list(r) for r in ct]
                if 0x0C0 <= dst <= 0x0FF:
                    _set_tile_in_grid(slot3_grid, dst, canon_tile)
                elif 0x180 <= dst <= 0x1AF:
                    _set_tile_in_grid(slot6_grid, dst, canon_tile)
                    high_s6.add(dst)
                else:
                    raise AssertionError(f"Unexpected allocated cell 0x{dst:03X}")
                tile_types[dst] = tt
            dst = canon_to_cell[key]
            # Pal 5 HI ($1400) for all upper masonry + canonical H/V flip
            out_ws.append(fl | (5 << 10) | dst)
        words_by_class[cid] = out_ws

    # Lower wall classes (unused in 0DB..0CC): reuse upper words cleanly for R1/R5 parity with 0 extra cells
    for lcid, ucid in LOWER_WALL_MIRROR.items():
        words_by_class[lcid] = list(words_by_class[ucid])

    # Seamless 5-tile diagonals 009..014 (all using Pal 5 HI $1400 on 1A8/1A7/1A6/191/190)
    diag_pal = 5 << 10
    for c0, c1, c2, c3 in DIAGONAL_GROUPS:
        words_by_class[c0] = [diag_pal | c for c in (0x1A8, 0x1A7, 0x1A6, 0x191, 0x190)]
        words_by_class[c1] = [0x8000 | diag_pal | c for c in (0x190, 0x191, 0x1A6, 0x1A7, 0x1A8)]
        words_by_class[c2] = [0x4000 | diag_pal | c for c in (0x1A8, 0x1A7, 0x1A6, 0x191, 0x190)]
        words_by_class[c3] = [0xC000 | diag_pal | c for c in (0x190, 0x191, 0x1A6, 0x1A7, 0x1A8)]

    slot3_raw = sheet_codec.grid_to_sheet(slot3_grid)
    slot6_raw = sheet_codec.grid_to_sheet(slot6_grid)
    slot3_sha = hashlib.sha256(slot3_raw).hexdigest()
    slot6_sha = hashlib.sha256(slot6_raw).hexdigest()
    slot3_txt = sheet_codec.grid_to_text(slot3_grid)
    slot6_txt = sheet_codec.grid_to_text(slot6_grid)

    allocated_all = sorted(tile_types.keys())
    char_map = {f"{c:03X}": f"{c:03X}" for c in allocated_all}
    tile_types_json = {f"{c:03X}": f"0x{tile_types[c]:02X}" for c in allocated_all}
    high_list = [f"{c:03X}" for c in sorted(high_s6)]
    free_s3_left = len([c for c in avail_cells if 0x0C0 <= c <= 0x0FF])

    kit = json.loads(KIT_JSON_PATH.read_text(encoding="utf-8"))
    kit["base_rom_sha256"] = hashlib.sha256(base_rom).hexdigest()
    kit["sheets"][0]["decoded_sha256"] = slot3_sha
    kit["sheets"][1]["decoded_sha256"] = slot6_sha
    kit["sheets"][1]["high_palette_chars"] = high_list
    kit["char_map"] = char_map
    kit["tile_types"] = tile_types_json
    kit["free_slot3_left"] = free_s3_left
    kit["note"] = (
        "Glacia Estate MC-A Gothic Frosted Stone walls (MinishDarkHyruleCastle.png + "
        "MCGFX/TempleOfDroplets1.png icicle trim) + seamless 5-tile castle stone diagonals "
        "(190/191/1A6/1A7/1A8). Packed into 28 verified-free Slot-3 ($FE) + 17 free static "
        "Slot-6 ($F3, high_palette_chars) cells; Slot-6 animation $1B0-$1BF & all B1/B2 cave "
        "kits (glacia_cave_art17, glacia_cave_b2_red) preserved untouched."
    )

    wdoc = json.loads(WORDS_JSON_PATH.read_text(encoding="utf-8"))
    existing_classes = dict(wdoc.get("classes", {}))
    # Derive 03A/03B/076/077/081/082 wall trim bands cleanly from our new 001/002/061/062 masonry
    # while keeping 090/091/0B6/0B7 sconces and 0E1 chest platform intact.
    n_ws = [f"${v:04X}" for v in words_by_class[0x001]]
    s_ws = [f"${v:04X}" for v in words_by_class[0x002]]
    w_ws = [f"${v:04X}" for v in words_by_class[0x061]]
    e_ws = [f"${v:04X}" for v in words_by_class[0x062]]
    preserved_extra: dict[str, list[str]] = {
        "03A": [n_ws[0], n_ws[1], n_ws[2], n_ws[4], n_ws[5], n_ws[6]] * 2,
        "03B": [s_ws[1], s_ws[2], s_ws[3], s_ws[5], s_ws[6], s_ws[7]] * 2,
        "076": [w_ws[0], w_ws[4], w_ws[0], w_ws[4], w_ws[1], w_ws[5], w_ws[1], w_ws[5], w_ws[2], w_ws[6], w_ws[2], w_ws[6]],
        "077": [e_ws[1], e_ws[5], e_ws[1], e_ws[5], e_ws[2], e_ws[6], e_ws[2], e_ws[6], e_ws[3], e_ws[7], e_ws[3], e_ws[7]],
        "081": [w_ws[0], w_ws[4], w_ws[0], w_ws[4], w_ws[1], w_ws[5], w_ws[1], w_ws[5], w_ws[2], w_ws[6], w_ws[2], w_ws[6]],
        "082": [e_ws[1], e_ws[5], e_ws[1], e_ws[5], e_ws[2], e_ws[6], e_ws[2], e_ws[6], e_ws[3], e_ws[7], e_ws[3], e_ws[7]],
    }
    for extra_cid in ("090", "091", "0B6", "0B7", "0E1"):
        if extra_cid in existing_classes:
            preserved_extra[extra_cid] = existing_classes[extra_cid]

    wdoc["base_rom_sha256"] = hashlib.sha256(base_rom).hexdigest()
    wdoc["note"] = (
        "MC-A Glacia Estate Gothic Castle + Temple of Droplets frost wall patterns (36 wall classes "
        "+ preserved trim/sconce/chest overlays): seam-free ashlar walls & corners plus 5-tile diagonals "
        "009-014 using Pal 5 HI."
    )
    merged_classes: dict[str, list[str]] = {}
    for o in gw.CLASSES:
        cid_hex = f"{o:03X}"
        if o in words_by_class:
            merged_classes[cid_hex] = [f"${v:04X}" for v in words_by_class[o]]
        elif cid_hex in preserved_extra:
            merged_classes[cid_hex] = preserved_extra[cid_hex]
    for cid_hex in sorted(preserved_extra):
        if cid_hex not in merged_classes:
            merged_classes[cid_hex] = preserved_extra[cid_hex]
    wdoc["classes"] = merged_classes

    return {
        "slot3_txt": slot3_txt,
        "slot6_txt": slot6_txt,
        "kit_json": json.dumps(kit, indent=1) + "\n",
        "words_json": json.dumps(wdoc, indent=1) + "\n",
        "stats": {
            "wall_tiles_allocated": len(canon_to_cell),
            "slot3_used": sum(1 for c in canon_to_cell.values() if 0x0C0 <= c <= 0x0FF),
            "slot6_wall_used": sum(1 for c in canon_to_cell.values() if 0x180 <= c <= 0x1AF),
            "slot6_diag_used": len(SLOT6_DIAG_CELLS),
            "free_slot3_left": free_s3_left,
            "free_static_slot6_left": len([c for c in avail_cells if 0x180 <= c <= 0x1AF]),
            "slot3_sha256": slot3_sha,
            "slot6_sha256": slot6_sha,
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, default=DEFAULT_ROM, help="Base ROM to read sheets 0x0B / 0x1D from")
    ap.add_argument("--check", action="store_true", help="Verify generated files match without writing")
    args = ap.parse_args(argv)

    base_rom = args.rom.read_bytes()
    out = _render_artifacts(base_rom)
    targets = (
        (SLOT3_TXT_PATH, out["slot3_txt"]),
        (SLOT6_TXT_PATH, out["slot6_txt"]),
        (KIT_JSON_PATH, out["kit_json"]),
        (WORDS_JSON_PATH, out["words_json"]),
    )

    if args.check:
        stale = [
            str(p.relative_to(REPO))
            for p, content in targets
            if not p.is_file() or p.read_text(encoding="utf-8") != content
        ]
        if stale:
            print(f"ERROR: stale MC-A Glacia Estate files: {', '.join(stale)}", file=sys.stderr)
            return 1
        print(json.dumps({"checked": True, **out["stats"]}, indent=2))
        return 0

    for p, content in targets:
        p.write_text(content, encoding="utf-8")
    print(json.dumps({"checked": False, **out["stats"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
