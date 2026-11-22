#!/usr/bin/env python3
"""Deterministic Yaze-editable 3BPP Overworld Art Builder for Shrine of Courage
Jungle Island (SW $A6/$A7/$AE/$AF) — Polished Option B: Misty Temple Terraces & Sunken Ruin Walk.

Zero common-sheet edits ($3B/$3C/$69/$6C/$96/$5B untouched), zero CGRAM edits,
zero PC_TILETYPE edits, zero Bank $2B/$5D/$62/$63 writes, 0 px bleed on $A3/$AC/$A8/$15.
Zero glaring stark-white Row 7R tiles: every stone, ruin column, flagstone, stepping stone,
boulder, dais, and native-rock cliff vine harmonizes cleanly across live $A6 Rows 2R, 3R, 4R, 5R, 6R.

Resource allocations (100% J3-cleared against master @ 2d1283b0 & beta2-unified):
  - Sheet $6D (Slot 4, exclusive to $A3/$A6/$A7/$AC/$AE/$AF): 36 literally blank (0x00) cells
    (1 native walkable tt=0x00 + 35 native solid tt=0x01/0x02).
  - Sheet $6E (Slot 5, exclusive to $A3/$A6/$A7/$AC/$AE/$AF): 30 unreferenced cells
    (17 native walkable tt=0x00 + 13 native solid tt=0x01/0x02).
  - Pack window: ASM-unowned Bank $5C slice PC 0x2E5800..0x2E6400 (SNES $DC:D800..$DC:E3FF,
    3,072 B; strictly disjoint from dungeon pot items 0x2E0000..0x2E08C6, Mt. Crenel
    0x2E4000..0x2E53D1, and Deku Sheet $2B 0x2E7000..0x2E7FFF).
  - 24 globally unused Tile16 IDs (0 base-ROM uses across all 192 maps, 0 pins,
    0 Overworld/overlays.asm refs, 0 J3 claims):
      0x08A2..0x08AC (11), 0x08AE..0x08B8 (11), 0x08BA..0x08BB (2)
    (skipping 0x08AD and 0x08B9 referenced in Overworld/overlays.asm).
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

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Generate", "Scripts/Tools"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import lyra_native_loaders as lnl  # noqa: E402
import lz2  # noqa: E402
import scene_intent_common as sic  # noqa: E402
import sheet_table  # noqa: E402

TARGET_PAGES: tuple[int, ...] = (0xA6, 0xA7, 0xAE, 0xAF)

REF_DIR = Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda")
DEFAULT_BASE_ROM = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-scratch/super-swarm-20261122/courage-jungle/base_7338991e.sfc"
)
CANONICAL_DATA_DIR = ROOT / "Data/graphics/overworld/courage_jungle"
CANONICAL_CHARS_JSON = CANONICAL_DATA_DIR / "courage_jungle_ow_chars.json"
CANONICAL_EDITABLE_PNG = CANONICAL_DATA_DIR / "courage_jungle_kit_editable.png"

# ASM-unowned Bank $5C slice (3,072 B: PC 0x2E5800..0x2E6400, SNES $DC:D800..$DC:E3FF)
PACK_PC_START = 0x2E5800
PACK_PC_END = 0x2E6400

# Verified live $A6 CGRAM right-half sub-palettes (entries[411], ZERO CGRAM edits!)
LIVE_A6_PALETTES_RGB: dict[int, tuple[tuple[int, int, int], ...]] = {
    2: (
        (0x4A, 0x9C, 0x4A), (0x29, 0x31, 0x29), (0x73, 0x5A, 0x42), (0x9C, 0x7B, 0x52),
        (0xBD, 0x9C, 0x6B), (0x6B, 0x39, 0x39), (0x94, 0x52, 0x52), (0xBD, 0xB5, 0x8C),
    ),
    3: (
        (0x4A, 0x9C, 0x4A), (0x29, 0x29, 0x29), (0x63, 0x52, 0x31), (0x9C, 0x7B, 0x52),
        (0xBD, 0x9C, 0x6B), (0x29, 0x6B, 0x42), (0x42, 0x7B, 0x42), (0x29, 0x5A, 0x31),
    ),
    4: (
        (0x4A, 0x9C, 0x4A), (0x29, 0x29, 0x29), (0x63, 0x52, 0x31), (0x8C, 0x73, 0x42),
        (0xAD, 0x94, 0x63), (0x21, 0x84, 0x52), (0x21, 0xBD, 0x73), (0x10, 0x63, 0x39),
    ),
    5: (
        (0x4A, 0x9C, 0x4A), (0x42, 0x39, 0x00), (0xB5, 0xCE, 0x63), (0x39, 0x63, 0x9C),
        (0x73, 0xB5, 0xF7), (0xBD, 0x9C, 0x6B), (0x5A, 0x84, 0xC6), (0x9C, 0x7B, 0x52),
    ),
    6: (
        (0x4A, 0x9C, 0x4A), (0x29, 0x29, 0x29), (0x63, 0x52, 0x31), (0x8C, 0x73, 0x42),
        (0xB5, 0x94, 0x5A), (0x94, 0x52, 0x52), (0xB5, 0x7B, 0x7B), (0x73, 0x39, 0x39),
    ),
    7: (
        (0x4A, 0x9C, 0x4A), (0x29, 0x29, 0x29), (0x8C, 0x73, 0x52), (0xC6, 0xB5, 0x9C),
        (0xEF, 0xEF, 0xEF), (0x39, 0x52, 0x31), (0x6B, 0x84, 0x63), (0x31, 0x73, 0x31),
    ),
}

# 24 globally free, J3-cleared Tile16 IDs (0 base uses across 192 maps, 0 pins, 0 overlays.asm refs)
T16_SOMARIA_PLINTH  = 0x08A2
T16_DEKU_DAIS       = 0x08A3
T16_MOSSY_FLAGSTONE = 0x08A4
T16_STEPPING_STONES = 0x08A5
T16_JUNGLE_FERN     = 0x08A6
T16_HIBISCUS        = 0x08A7
T16_IDOL_TOP        = 0x08A8
T16_IDOL_BOT        = 0x08A9
T16_LOG_LEFT        = 0x08AA
T16_LOG_RIGHT       = 0x08AB
T16_MOSS_BOULDER    = 0x08AC
# 0x08AD skipped (Overworld/overlays.asm:799)
T16_RUIN_COL_TOP    = 0x08AE
T16_RUIN_COL_BOT    = 0x08AF
T16_VINE_CLIFF_TOP  = 0x08B0
T16_VINE_CLIFF_WALL = 0x08B1
T16_WRECK_TL        = 0x08B2
T16_WRECK_TC        = 0x08B3
T16_WRECK_BL        = 0x08B4
T16_WRECK_BC        = 0x08B5
T16_SAND_CASK       = 0x08B6
T16_WRECK_TC_R      = 0x08B7
T16_WRECK_TR        = 0x08B8
# 0x08B9 skipped (Overworld/overlays.asm:802)
T16_WRECK_BC_R      = 0x08BA
T16_WRECK_BR        = 0x08BB

COURAGE_NEW_TILE16_IDS: tuple[int, ...] = (
    T16_SOMARIA_PLINTH,
    T16_DEKU_DAIS,
    T16_MOSSY_FLAGSTONE,
    T16_STEPPING_STONES,
    T16_JUNGLE_FERN,
    T16_HIBISCUS,
    T16_IDOL_TOP,
    T16_IDOL_BOT,
    T16_LOG_LEFT,
    T16_LOG_RIGHT,
    T16_MOSS_BOULDER,
    T16_RUIN_COL_TOP,
    T16_RUIN_COL_BOT,
    T16_VINE_CLIFF_TOP,
    T16_VINE_CLIFF_WALL,
    T16_WRECK_TL,
    T16_WRECK_TC,
    T16_WRECK_BL,
    T16_WRECK_BC,
    T16_SAND_CASK,
    T16_WRECK_TC_R,
    T16_WRECK_TR,
    T16_WRECK_BC_R,
    T16_WRECK_BR,
)

# Verified FREE 8x8 cells in Sheet $6D (blank) and Sheet $6E (unreferenced on $A3/$A6/$A7/$AC/$AE/$AF)
# grouped strictly by native ow_tt so ZERO PC_TILETYPE edits are required.
FREE_WALK_CELLS: tuple[tuple[int, int], ...] = (
    (4, 0x3D),
    (5, 0x08), (5, 0x0D), (5, 0x0F), (5, 0x12), (5, 0x1D), (5, 0x1E), (5, 0x1F),
    (5, 0x2B), (5, 0x2C), (5, 0x2D), (5, 0x2E), (5, 0x2F), (5, 0x3B), (5, 0x3C),
    (5, 0x3D), (5, 0x3E), (5, 0x3F),
)  # 18 native tt=0x00 cells

FREE_SOLID_CELLS: tuple[tuple[int, int], ...] = (
    # Sheet $6D (Slot 4): 35 literally blank (0x00) native solid cells (tt=0x01 or tt=0x02)
    (4, 0x03), (4, 0x04), (4, 0x07), (4, 0x10), (4, 0x1A), (4, 0x29), (4, 0x39),
    (4, 0x00), (4, 0x01), (4, 0x05), (4, 0x06), (4, 0x08), (4, 0x11), (4, 0x12),
    (4, 0x13), (4, 0x16), (4, 0x17), (4, 0x18), (4, 0x19), (4, 0x20), (4, 0x21),
    (4, 0x22), (4, 0x23), (4, 0x25), (4, 0x26), (4, 0x27), (4, 0x28), (4, 0x30),
    (4, 0x31), (4, 0x32), (4, 0x33), (4, 0x35), (4, 0x36), (4, 0x37), (4, 0x38),
    # Sheet $6E (Slot 5): 13 unreferenced native solid cells (tt=0x01)
    (5, 0x00), (5, 0x03), (5, 0x05), (5, 0x06), (5, 0x09), (5, 0x0A), (5, 0x0E),
    (5, 0x11), (5, 0x14), (5, 0x16), (5, 0x17), (5, 0x1A), (5, 0x20),
)  # 48 native tt=0x01/0x02 cells

# Ordered motif specs (20 source motifs + 4 H-flip wreck mirrors = 24 Tile16s)
# ZERO Row 7R stark-white tiles! All stone/ruin/vine/dais/boulder motifs use warm Row 2R/3R/5R.
MOTIF_ORDER: tuple[tuple[str, int, int, bool, bool, bool], ...] = (
    # (key, tile16_id, pal_row, walkable, sym_h, sym_hv)
    ("somaria_plinth",  T16_SOMARIA_PLINTH,  5, True,  False, True),   # 1 walk char  (Row 5R warm sandstone + inset cyan rune)
    ("deku_dais",       T16_DEKU_DAIS,       3, True,  False, True),   # 1 walk char  (Row 3R warm sandstone ring + mossy center)
    ("mossy_flagstone", T16_MOSSY_FLAGSTONE, 3, True,  False, False),  # 4 walk chars (Row 3R organic multi-slab paving + moss)
    ("stepping_stones", T16_STEPPING_STONES, 3, True,  False, False),  # 4 walk chars (Row 3R warm sandstone pebbles + moss)
    ("jungle_fern",     T16_JUNGLE_FERN,     4, True,  False, False),  # 4 walk chars (Row 4R crisp emerald ferns)
    ("hibiscus",        T16_HIBISCUS,        6, True,  False, False),  # 4 walk chars (Row 6R coral/crimson hibiscus)
    ("idol_top",        T16_IDOL_TOP,        2, False, True,  False),  # 2 solid chars (Row 2R exact NE temple sandstone/terracotta)
    ("idol_bot",        T16_IDOL_BOT,        2, False, True,  False),  # 2 solid chars (Row 2R)
    ("log_left",        T16_LOG_LEFT,        3, False, False, False),  # 4 solid chars (Row 3R mossy fallen log)
    ("log_right",       T16_LOG_RIGHT,       3, False, False, False),  # 4 solid chars (Row 3R)
    ("moss_boulder",    T16_MOSS_BOULDER,    3, False, False, False),  # 4 solid chars (Row 3R warm mossy jungle boulder)
    ("ruin_col_top",    T16_RUIN_COL_TOP,    3, False, True,  False),  # 2 solid chars (Row 3R moss-draped sandstone temple column top)
    ("ruin_col_bot",    T16_RUIN_COL_BOT,    3, False, True,  False),  # 2 solid chars (Row 3R fluted sandstone column base)
    ("vine_cliff_top",  T16_VINE_CLIFF_TOP,  3, False, False, False),  # 4 solid chars (Row 3R native 0x0CB rock + cascading vines)
    ("vine_cliff_wall", T16_VINE_CLIFF_WALL, 3, False, False, False),  # 4 solid chars (Row 3R native 0x0C9 rock + tapering vines)
    ("wreck_tl",        T16_WRECK_TL,        3, False, False, False),  # 4 solid chars (Row 3R Capcom 4x2 shipwreck bow)
    ("wreck_tc",        T16_WRECK_TC,        3, False, False, False),  # 4 solid chars
    ("wreck_bl",        T16_WRECK_BL,        3, False, False, False),  # 4 solid chars
    ("wreck_bc",        T16_WRECK_BC,        3, False, False, False),  # 4 solid chars
    ("sand_cask",       T16_SAND_CASK,       3, False, False, False),  # 4 solid chars (Row 3R washed-up shipwreck cask)
)

WRECK_HFLIP_MIRRORS: tuple[tuple[str, int, str], ...] = (
    ("wreck_tc", T16_WRECK_TC_R, "wreck_tc_r"),
    ("wreck_tl", T16_WRECK_TR,   "wreck_tr"),
    ("wreck_bc", T16_WRECK_BC_R, "wreck_bc_r"),
    ("wreck_bl", T16_WRECK_BR,   "wreck_br"),
)


def _qw(slot: int, cell: int, pal: int, hf: bool = False, vf: bool = False) -> int:
    tid = ((slot & 7) << 6) | (cell & 0x3F)
    w = tid | ((pal & 7) << 10)
    if hf:
        w |= 0x4000
    if vf:
        w |= 0x8000
    return w


def _hflip_t16(words: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    tl, tr, bl, br = words
    return (tr ^ 0x4000, tl ^ 0x4000, br ^ 0x4000, bl ^ 0x4000)


def _encode_3bpp_sheet(chars: list[list[int]]) -> bytes:
    out = bytearray(64 * 24)
    for ci in range(64):
        ch = chars[ci]
        base = ci * 24
        for y in range(8):
            p0 = p1 = p2 = 0
            for x in range(8):
                v = ch[y * 8 + x] & 7
                bit = 7 - x
                if v & 1:
                    p0 |= 1 << bit
                if v & 2:
                    p1 |= 1 << bit
                if v & 4:
                    p2 |= 1 << bit
            out[base + y * 2] = p0
            out[base + y * 2 + 1] = p1
            out[base + 16 + y] = p2
    return bytes(out)


def _char_to_rows(ch64: list[int]) -> list[str]:
    return ["".join(str(ch64[y * 8 + x] & 7) for x in range(8)) for y in range(8)]


def _rows_to_char(rows: list[str]) -> list[int]:
    if len(rows) != 8 or any(len(r) != 8 for r in rows):
        raise ValueError("Invalid 8x8 char row format")
    return [int(ch) & 7 for r in rows for ch in r]


def _parse_art_16x16(rows: tuple[str, ...]) -> list[list[int]]:
    if len(rows) != 16 or any(len(r) != 16 for r in rows):
        raise ValueError("Art grid must be strictly 16x16")
    return [[int(ch) & 7 for ch in r] for r in rows]


def _decode_native_tile16_pixels(rom_bytes: bytes, tid: int) -> list[list[int]]:
    """Decode the exact 16x16 native pixel index grid (0..7) of a live $A6 Tile16."""
    t16 = sic.decode_tile16_table(rom_bytes)
    sheets_a6 = [0x69, 0x3B, 0x3C, 0x6C, 0x6D, 0x6E, 0x96, 0x5B]
    decoded = sic.decode_sheet_chars(rom_bytes, sheets_a6)
    words = t16[tid]
    g = [[0] * 16 for _ in range(16)]
    for qi, w in enumerate(words):
        slot = (w & 0x3FF) >> 6
        cell = w & 0x3F
        hf = bool(w & 0x4000)
        vf = bool(w & 0x8000)
        ch = decoded[sheets_a6[slot]][cell]
        qx, qy = (qi & 1) * 8, (qi >> 1) * 8
        for y in range(8):
            sy = 7 - y if vf else y
            for x in range(8):
                sx = 7 - x if hf else x
                g[qy + y][qx + x] = ch[sy * 8 + sx] & 7
    return g


def _extract_motifs_from_donors(base_rom_path: Path = DEFAULT_BASE_ROM) -> dict[str, list[list[int]]]:
    """Build all 20 bespoke motifs from Capcom/ALTTP donors + native $A6 cliff rock compositing."""
    im_forest1 = Image.open(REF_DIR / "Graphics/MCGFX/Forest1.png").convert("RGB")
    im_oos = Image.open(
        REF_DIR / "Graphics/oracle/Game Boy _ GBC - The Legend of Zelda_ Oracle of Seasons - Tilesets - Overworld & Subrosia.png"
    ).convert("RGB")
    im_tfb = Image.open(
        REF_DIR / "SePH Folder/Christmas_Present_2/___Unsorted/misc/tf_jungle_b.png"
    ).convert("RGBA")
    base_rom_bytes = base_rom_path.read_bytes()

    def is_forest1_grass(rgb: tuple[int, int, int]) -> bool:
        r, g, b = rgb
        return (g > 150 and g > r + 40 and b > 90) or (r > 180 and g > 210 and b > 190)

    def is_oos_sand(rgb: tuple[int, int, int]) -> bool:
        r, g, b = rgb
        return (r > 205 and g > 175 and b > 50) or (r > 230 and g > 210)

    def is_oos_maroon(rgb: tuple[int, int, int]) -> bool:
        r, g, b = rgb
        return 70 < r < 140 and g < 30 and 30 < b < 90

    def apply_sym(g16: list[list[int]], sym_h: bool, sym_hv: bool) -> list[list[int]]:
        g = [row[:] for row in g16]
        if sym_hv:
            for y in range(8):
                for x in range(8):
                    v = g[y][x]
                    g[y][15 - x] = v
                    g[15 - y][x] = v
                    g[15 - y][15 - x] = v
        elif sym_h:
            for y in range(16):
                for x in range(8):
                    g[y][15 - x] = g[y][x]
        return g

    # 1. Somaria Rune Plinth (Row 5R, sym_hv):
    #    0=#4A9C4A grass, 1=#423900 dark bronze rim, 2=#B5CE63 mossy rim highlight,
    #    5=#BD9C6B sunlit sandstone, 7=#9C7B52 weathered sandstone,
    #    3=#39639C deep rune groove, 6=#5A84C6 glowing cyan rune, 4=#73B5F7 rune core.
    #    Organic beveled octagonal sandstone pad on live grass with subtle inset cyan diamond rune!
    somaria_plinth = apply_sym(
        _parse_art_16x16((
            "0000011111100000",
            "0001175555711000",
            "0017555775557100",
            "0175571331755710",
            "0155736666375510",
            "1757166446617571",
            "1553664444663551",
            "1573644664463751",
            "1573644664463751",
            "1553664444663551",
            "1757166446617571",
            "0155736666375510",
            "0175571331755710",
            "0017555775557100",
            "0001175555711000",
            "0000011111100000",
        )),
        False,
        True,
    )

    # 2. Mossy Deku Dais (Row 3R, sym_hv):
    #    0=#4A9C4A grass, 1=#292929 dark shadow, 2=#635231 weathered stone shade,
    #    3=#9C7B52 sandstone mid, 4=#BD9C6B sunlit sandstone,
    #    5=#296B42 deep moss, 6=#427B42 mid moss, 7=#295A31 shadowed moss hollow.
    #    Warm weathered stone ring around lush mossy inner hollow — ZERO stark white!
    deku_dais = apply_sym(
        _parse_art_16x16((
            "0000062222600000",
            "0006234444326000",
            "0062443223442600",
            "0624321551234260",
            "0243256666523420",
            "6242165775612426",
            "2332567777652332",
            "2421577557751242",
            "2421577557751242",
            "2332567777652332",
            "6242165775612426",
            "0243256666523420",
            "0624321551234260",
            "0062443223442600",
            "0006234444326000",
            "0000062222600000",
        )),
        False,
        True,
    )

    # 3. Mossy Temple Flagstones (Row 3R):
    #    Broad weathered ancient temple paving slabs (2 generous beveled sandstone slabs +
    #    1 corner slab) with warm soft mortar crevices & mossy grass edges — ZERO polka-dot
    #    pebble repetition and ZERO boxy 16x16 square frame!
    mossy_flagstone = _parse_art_16x16((
        "0062222222600000",
        "0624444443266260",
        "0244443333252432",
        "0244333332252432",
        "0243333322562326",
        "0233332225652260",
        "0622222556065600",
        "0065556006222260",
        "0622260624444326",
        "6244325244443326",
        "2443325244333320",
        "2433225243333220",
        "2332256233332260",
        "6222560622222600",
        "0655600065556000",
        "0000000000000000",
    ))

    # 4. Warm Mossy Stepping Stones (Row 3R):
    #    3 delicate organically rounded warm-sandstone trail pebbles nestled on pure 0 live grass
    #    with generous grass margins around ALL 4 sides — ZERO clipped 16x16 square edges!
    stepping_stones = _parse_art_16x16((
        "0000000000000000",
        "0000622260000000",
        "0006244326000000",
        "0002443325000000",
        "0002332256000000",
        "0006225560062260",
        "0000656000624326",
        "0000000000243325",
        "0000000000232256",
        "0062226000622560",
        "0624432600065600",
        "0244332500000000",
        "0233225600000000",
        "0622256000000000",
        "0065560000000000",
        "0000000000000000",
    ))

    # 5. Crisp Emerald Jungle Ferns (Row 4R)
    def quant_fern() -> list[list[int]]:
        g = [[0] * 16 for _ in range(16)]
        for py in range(16):
            for px in range(16):
                r, gr, b = im_forest1.getpixel((16 + px, py))
                luma = 0.299 * r + 0.587 * gr + 0.114 * b
                g[py][px] = 0 if luma > 195 else (6 if luma > 160 else (5 if luma > 115 else 7))
        return g

    # 6. Warm Coral/Crimson Tropical Hibiscus (Row 6R)
    def quant_hibiscus() -> list[list[int]]:
        g = [[0] * 16 for _ in range(16)]
        for py in range(16):
            for px in range(16):
                r, gr, b, a = im_tfb.getpixel((64 + px, 16 + py))
                if a < 128 or (r > 245 and gr > 245 and b > 245):
                    g[py][px] = 0
                elif r < 70 and gr < 70 and b < 70:
                    g[py][px] = 7
                elif r > 200 and gr > 165 and b < 120:
                    g[py][px] = 4
                elif r > 180 and (r - gr > 30 or gr > 180):
                    g[py][px] = 6 if (r + gr + b) > 450 else 5
                else:
                    g[py][px] = 3 if gr > 100 else 7
        return g

    # 7 & 8. Carved Jungle Idol Totem (Row 2R — exact NE Shrine temple sandstone + terracotta!)
    def quant_idol(y0: int, top_half: bool) -> list[list[int]]:
        g = [[0] * 16 for _ in range(16)]
        for py in range(16):
            for px in range(16):
                r, gr, b = im_oos.getpixel((224 + px, y0 + py))
                if top_half and py == 0 and px in (0, 1, 14, 15):
                    g[py][px] = 0
                    continue
                if not top_half and py == 15 and px in (0, 15):
                    g[py][px] = 0
                    continue
                luma = 0.299 * r + 0.587 * gr + 0.114 * b
                if luma < 45:
                    g[py][px] = 1
                elif luma < 120:
                    g[py][px] = 5 if (top_half and 6 <= py <= 11 and 4 <= px <= 11) else 2
                elif luma < 185:
                    g[py][px] = 3
                elif luma < 225:
                    g[py][px] = 4
                else:
                    g[py][px] = 7
        return apply_sym(g, True, False)

    # 9 & 10. Fallen Mossy Hollow Log (Row 3R)
    def quant_log(x0: int) -> list[list[int]]:
        g = [[0] * 16 for _ in range(16)]
        for py in range(16):
            for px in range(16):
                rgb = im_forest1.getpixel((x0 + px, 64 + py))
                r, gr, b = rgb
                if py in (0, 15) and (gr > r + 20 or b > 130):
                    g[py][px] = 0
                elif py >= 14 and (gr > r + 10 or b > 100):
                    g[py][px] = 0
                elif is_forest1_grass(rgb) and (py < 3 or py > 12):
                    g[py][px] = 0
                elif gr > r + 16:
                    g[py][px] = 6 if gr > 125 else (5 if gr > 80 else 7)
                else:
                    luma = 0.299 * r + 0.587 * gr + 0.114 * b
                    g[py][px] = 1 if luma < 55 else (2 if luma < 115 else (3 if luma < 175 else 4))
        return g

    # 11. Warm Mossy Jungle Boulder (Row 3R — warm weathered boulder + organic dappled moss tufts, ZERO chalky white!)
    moss_boulder = _parse_art_16x16((
        "0000000000000000",
        "0000065660000000",
        "0006564456600000",
        "0012444445621000",
        "0124444334322100",
        "0124433333332100",
        "1234333223343210",
        "1233332233443210",
        "1233222233332210",
        "1222221223322160",
        "0122212222225650",
        "0122122222156570",
        "0011222111657500",
        "0065111656570000",
        "0006566065000000",
        "0000000000000000",
    ))

    # 12 & 13. Weathered Moss-Draped Sandstone Temple Column (Row 3R, sym_h):
    #    Matches NE Shrine of Courage warm sandstone (#BD9C6B/#9C7B52/#635231) with lush
    #    jungle moss (#427B42/#296B42/#295A31) draped over the weathered capital and base.
    #    ZERO glaring white, ZERO blocky square frame — sits organically on live #4A9C4A grass!
    ruin_col_top = apply_sym(
        _parse_art_16x16((
            "0000000000000000",
            "0000665555660000",
            "0006564444656000",
            "0012564334652100",
            "0124455335544210",
            "0124334444334210",
            "0123322222233210",
            "0012217557122100",
            "0001245665421000",
            "0001234554321000",
            "0001234334321000",
            "0001243223421000",
            "0001243223421000",
            "0001234334321000",
            "0001234224321000",
            "0001243223421000",
        )),
        True,
        False,
    )

    ruin_col_bot = apply_sym(
        _parse_art_16x16((
            "0001243223421000",
            "0001234224321000",
            "0001234334321000",
            "0001243223421000",
            "0001243223421000",
            "0001234224321000",
            "0001234334321000",
            "0001256226521000",
            "0012265335622100",
            "0124457447544210",
            "0124333223334210",
            "0123322222233210",
            "0122256226522210",
            "0011567117651100",
            "0006556006556000",
            "0000000000000000",
        )),
        True,
        False,
    )

    # 14 & 15. Native-Rock-Composited Hanging Cliff Vines (Row 3R):
    #    Reads the EXACT native $A6 cliff rock pixels of 0x0CB (upper wall) & 0x0C9 (lower wall),
    #    maps native olive-brown crags into matching Row 3R brown rock (1=#292929, 2=#635231,
    #    3=#9C7B52 subtle ridge), keeping left/right cliff seams 100% seamless against adjacent
    #    native 0x0CB/0x0C9 cliffs, and drapes lush natural dark-emerald vine tendrils (7=#295A31,
    #    5=#296B42, 6=#427B42, 0=#4A9C4A tiny leaf glint) organically down the rock face!
    def build_native_rock_vines(native_tid: int, vine_overlay: tuple[str, ...]) -> list[list[int]]:
        native_g = _decode_native_tile16_pixels(base_rom_bytes, native_tid)
        # Map native Row 2L rock indices (2=#393921, 3=#524A31, 4=#6B6342, 7=#7B734A)
        # cleanly onto Row 3R warm dark rock (1=#292929, 2=#635231, 3=#9C7B52 sparingly).
        rock_map = {
            0: 2,
            1: 1,
            2: 1,  # #393921 deep rock crease -> #292929
            3: 2,  # #524A31 mid dark rock -> #635231
            4: 2,  # #6B6342 warm mid rock -> #635231 (stays dark like native cliff!)
            5: 5,
            6: 6,
            7: 3,  # #7B734A sunlit crag ridge -> subtle warm #9C7B52 only on bright pixels
        }
        g = [[rock_map.get(native_g[y][x], 2) for x in range(16)] for y in range(16)]
        # Tone down overly broad idx 3 patches & soften dark idx 1 seams to match native 0x0CB/0x0C9 warmth
        for y in range(16):
            for x in range(16):
                if g[y][x] == 3 and ((x + y) % 2 == 1 or x in (0, 15)):
                    g[y][x] = 2
                elif g[y][x] == 1 and (x in (0, 15) and y % 2 == 1):
                    g[y][x] = 2
        # Composite organic vine overlay ('.' = keep native cliff rock pixel!)
        for y in range(16):
            row = vine_overlay[y]
            for x in range(16):
                ch = row[x]
                if ch != ".":
                    g[y][x] = int(ch) & 7
        return g

    # Upper cliff wall (0x0CB base): asymmetrical organic mossy lip + 2 varied cascading vine tendrils
    vine_cliff_top = build_native_rock_vines(
        0x0CB,
        (
            "..75657.756657..",
            "..75067..750657.",
            "...7567...7567..",
            "...757....75067.",
            "..75067...75657.",
            "..7567.....757..",
            "...757....7567..",
            "...7567...75067.",
            "..75067....757..",
            "...757....7567..",
            "...7567...7567..",
            "....757..75067..",
            "...7567...7567..",
            "...757....757...",
            "...7567...7567..",
            "....757....757..",
        ),
    )

    # Lower cliff wall (0x0C9 base): organic tapering vine tendrils over native rock crags!
    vine_cliff_wall = build_native_rock_vines(
        0x0C9,
        (
            "....757....757..",
            "...7567...75067.",
            "...75067...7567.",
            "....757....757..",
            "...7567...7567..",
            "....757....757..",
            "...75067...7567.",
            "....757.....77..",
            "....7567........",
            "....757.........",
            ".....77.........",
            "................",
            "................",
            "................",
            "................",
            "................",
        ),
    )

    # 16..20. Capcom Oracle of Seasons 4x2 Weathered Shipwreck Bow + Washed-Up Cask (Row 3R)
    def quant_wreck(x0: int, y0: int, clean_outer: bool = True) -> list[list[int]]:
        g = [[4] * 16 for _ in range(16)]
        for py in range(16):
            for px in range(16):
                rgb = im_oos.getpixel((x0 + px, y0 + py))
                r, gr, b = rgb
                if is_oos_sand(rgb) or is_oos_maroon(rgb):
                    g[py][px] = 4
                else:
                    luma = 0.299 * r + 0.587 * gr + 0.114 * b
                    g[py][px] = 1 if luma < 45 else (2 if luma < 120 else (3 if luma < 185 else 4))
        if clean_outer:
            g2 = [row[:] for row in g]
            for py in range(16):
                for px in range(16):
                    if g[py][px] == 3:
                        near = any(
                            0 <= py + dy < 16 and 0 <= px + dx < 16 and g[py + dy][px + dx] in (1, 2)
                            for dy in (-1, 0, 1) for dx in (-1, 0, 1)
                        )
                        if not near:
                            g2[py][px] = 4
            g = g2
        return g

    return {
        "somaria_plinth":  somaria_plinth,
        "deku_dais":       deku_dais,
        "mossy_flagstone": mossy_flagstone,
        "stepping_stones": stepping_stones,
        "jungle_fern":     quant_fern(),
        "hibiscus":        quant_hibiscus(),
        "idol_top":        quant_idol(688, True),
        "idol_bot":        quant_idol(704, False),
        "log_left":        quant_log(176),
        "log_right":       quant_log(208),
        "moss_boulder":    moss_boulder,
        "ruin_col_top":    ruin_col_top,
        "ruin_col_bot":    ruin_col_bot,
        "vine_cliff_top":  vine_cliff_top,
        "vine_cliff_wall": vine_cliff_wall,
        "wreck_tl":        quant_wreck(16, 1664, True),
        "wreck_tc":        quant_wreck(32, 1664, True),
        "wreck_bl":        quant_wreck(16, 1680, True),
        "wreck_bc":        quant_wreck(32, 1680, False),
        "sand_cask":       quant_wreck(0, 1680, False),
    }


def build_char_and_tile16_tables(
    motifs: dict[str, list[list[int]]],
) -> tuple[dict[int, dict[int, list[int]]], dict[int, tuple[int, int, int, int]]]:
    """Deterministically assign 66 bespoke 8x8 chars to Sheet $6D/$6E free cells & build 24 Tile16 defs."""
    sheet_chars: dict[int, dict[int, list[int]]] = {0x6D: {}, 0x6E: {}}
    t16_defs: dict[int, tuple[int, int, int, int]] = {}
    t16_by_key: dict[str, tuple[int, int, int, int]] = {}
    wi = si = 0

    def alloc(walkable: bool, ch64: list[int]) -> tuple[int, int]:
        nonlocal wi, si
        if walkable:
            slot, cell = FREE_WALK_CELLS[wi]
            wi += 1
        else:
            slot, cell = FREE_SOLID_CELLS[si]
            si += 1
        sid = 0x6D if slot == 4 else 0x6E
        sheet_chars[sid][cell] = ch64
        return slot, cell

    def q8(g16: list[list[int]], qx: int, qy: int) -> list[int]:
        return [g16[qy + y][qx + x] & 7 for y in range(8) for x in range(8)]

    for key, t16_id, pal, walkable, sym_h, sym_hv in MOTIF_ORDER:
        g16 = motifs[key]
        if sym_hv:
            s0, c0 = alloc(walkable, q8(g16, 0, 0))
            words = (
                _qw(s0, c0, pal, False, False),
                _qw(s0, c0, pal, True, False),
                _qw(s0, c0, pal, False, True),
                _qw(s0, c0, pal, True, True),
            )
        elif sym_h:
            st, ct = alloc(walkable, q8(g16, 0, 0))
            sb, cb = alloc(walkable, q8(g16, 0, 8))
            words = (
                _qw(st, ct, pal, False, False),
                _qw(st, ct, pal, True, False),
                _qw(sb, cb, pal, False, False),
                _qw(sb, cb, pal, True, False),
            )
        else:
            s0, c0 = alloc(walkable, q8(g16, 0, 0))
            s1, c1 = alloc(walkable, q8(g16, 8, 0))
            s2, c2 = alloc(walkable, q8(g16, 0, 8))
            s3, c3 = alloc(walkable, q8(g16, 8, 8))
            words = (
                _qw(s0, c0, pal),
                _qw(s1, c1, pal),
                _qw(s2, c2, pal),
                _qw(s3, c3, pal),
            )
        t16_defs[t16_id] = words
        t16_by_key[key] = words

    for src_key, dst_t16, _dst_key in WRECK_HFLIP_MIRRORS:
        t16_defs[dst_t16] = _hflip_t16(t16_by_key[src_key])

    assert wi == len(FREE_WALK_CELLS) == 18, f"Expected 18 walk chars, got {wi}"
    assert si == len(FREE_SOLID_CELLS) == 48, f"Expected 48 solid chars, got {si}"
    assert len(t16_defs) == len(COURAGE_NEW_TILE16_IDS) == 24
    return sheet_chars, t16_defs


def save_canonical_assets(motifs: dict[str, list[list[int]]]) -> dict[str, Any]:
    """Write deterministic canonical JSON + Yaze/Aseprite-editable 16x16 preview PNG."""
    CANONICAL_DATA_DIR.mkdir(parents=True, exist_ok=True)
    sheet_chars, t16_defs = build_char_and_tile16_tables(motifs)

    payload: dict[str, Any] = {
        "schema_version": 2,
        "biome": "courage_jungle_option_b_polished",
        "pack_pc_start": f"0x{PACK_PC_START:06X}",
        "pack_pc_end": f"0x{PACK_PC_END:06X}",
        "tile16_ids": [f"0x{t:04X}" for t in COURAGE_NEW_TILE16_IDS],
        "sheets": {
            f"0x{sid:02X}": {f"0x{cell:02X}": _char_to_rows(ch) for cell, ch in sorted(cmap.items())}
            for sid, cmap in sorted(sheet_chars.items())
        },
        "tile16_defs": {
            f"0x{tid:04X}": [f"0x{w:04X}" for w in words]
            for tid, words in sorted(t16_defs.items())
        },
        "motifs_16x16": {
            key: ["".join(str(v & 7) for v in row) for row in motifs[key]]
            for key, *_ in MOTIF_ORDER
        },
    }
    CANONICAL_CHARS_JSON.write_text(json.dumps(payload, indent=2) + "\n")

    # Yaze/Aseprite-editable reference sheet (5x4 grid of 16x16 tiles + 16px swatch strip)
    w, h = 5 * 16, 4 * 16 + 16
    im = Image.new("RGB", (w, h), (16, 20, 28))
    for idx, (key, _tid, pal_row, *_rest) in enumerate(MOTIF_ORDER):
        ox, oy = (idx % 5) * 16, (idx // 5) * 16
        pal8 = LIVE_A6_PALETTES_RGB[pal_row]
        g16 = motifs[key]
        for py in range(16):
            for px in range(16):
                im.putpixel((ox + px, oy + py), pal8[g16[py][px]])
    for r_i, prow in enumerate(range(2, 8)):
        for ci, rgb in enumerate(LIVE_A6_PALETTES_RGB[prow]):
            sx = (r_i % 3) * 26 + ci * 3
            sy = 4 * 16 + (r_i // 3) * 8
            for dy in range(6):
                for dx in range(3):
                    if sx + dx < w and sy + dy < h:
                        im.putpixel((sx + dx, sy + dy), rgb)
    im.save(CANONICAL_EDITABLE_PNG)
    return payload


def load_canonical_tables() -> tuple[dict[int, dict[int, list[int]]], dict[int, tuple[int, int, int, int]]]:
    """Load deterministic 8x8 chars & 24 Tile16 defs strictly from tracked canonical JSON."""
    data = json.loads(CANONICAL_CHARS_JSON.read_text())
    sheet_chars: dict[int, dict[int, list[int]]] = {}
    for sid_s, cells in data["sheets"].items():
        sid = int(sid_s, 16)
        sheet_chars[sid] = {int(c_s, 16): _rows_to_char(rows) for c_s, rows in cells.items()}
    t16_defs: dict[int, tuple[int, int, int, int]] = {
        int(tid_s, 16): tuple(int(w, 16) for w in words)  # type: ignore[misc]
        for tid_s, words in data["tile16_defs"].items()
    }
    return sheet_chars, t16_defs


def patch_courage_jungle_art(rom: bytearray, *, allow_reapply: bool = True) -> dict[str, Any]:
    """Pack bespoke Courage Jungle Sheet $6D/$6E chars into Bank $5C and write 24 per-page Tile16s
    strictly into Rev 5 record 413 (page_tile16) for pages ($A6, $A7, $AE, $AF).

    Leaves global entry 400 (0x1E8000) 100% UNTOUCHED (zero overlay_tile16 pin failures, zero
    cross-branch global Tile16 collisions, zero bleed onto any other map in the 192-map ROM).
    Does NOT touch common sheets ($3B/$3C/$69/$6C/$96/$5B), CGRAM, PC_TILETYPE, Bank $62, or Bank $63.
    Caller reseals Rev 5 native directory CRC after any additional Map32/Entrance edits.
    """
    sheet_chars, t16_defs = load_canonical_tables()
    cap, _tab, entries = lnl.read_native_directory(bytes(rom), experimental_page_tile16=True)
    decoded = sic.decode_sheet_chars(bytes(rom), [0x6D, 0x6E])
    merged = {
        0x6D: [list(c) for c in decoded[0x6D]],
        0x6E: [list(c) for c in decoded[0x6E]],
    }
    for sid, cmap in sheet_chars.items():
        for cell, ch64 in cmap.items():
            merged[sid][cell] = ch64

    if not allow_reapply and any(b != 0 for b in rom[PACK_PC_START:PACK_PC_END]):
        raise RuntimeError(f"Bank $5C slice 0x{PACK_PC_START:06X}..0x{PACK_PC_END:06X} is non-zero!")

    tables = (
        (sheet_table.pc(sheet_table.TBL_BANK), sheet_table.pc(sheet_table.TBL_HIGH), sheet_table.pc(sheet_table.TBL_LOW)),
        (sheet_table.pc(sheet_table.NEW_BANK), sheet_table.pc(sheet_table.NEW_HIGH), sheet_table.pc(sheet_table.NEW_LOW)),
    )

    rom[PACK_PC_START:PACK_PC_END] = bytes(PACK_PC_END - PACK_PC_START)

    cursor = PACK_PC_START
    packed_meta: dict[str, Any] = {}
    for sid in (0x6D, 0x6E):
        raw = _encode_3bpp_sheet(merged[sid])
        comp = lz2.compress(raw)
        dec, used_len = lz2.decompress(comp, 0)
        if dec != raw or used_len != len(comp):
            raise RuntimeError(f"Sheet ${sid:02X} LZ2 round-trip verification failed")
        if cursor + len(comp) > PACK_PC_END:
            raise RuntimeError(f"Sheet ${sid:02X} ({len(comp)} B) overflows Bank $5C window")
        rom[cursor : cursor + len(comp)] = comp
        snes_bank = 0x80 | (cursor // 0x8000)
        snes_addr = 0x8000 | (cursor & 0x7FFF)
        hi, lo = (snes_addr >> 8) & 0xFF, snes_addr & 0xFF
        for pc_b, pc_h, pc_l in tables:
            rom[pc_b + sid] = snes_bank
            rom[pc_h + sid] = hi
            rom[pc_l + sid] = lo
        packed_meta[f"0x{sid:02X}"] = {
            "pc_start": f"0x{cursor:06X}",
            "pc_end": f"0x{cursor + len(comp):06X}",
            "snes": f"${snes_bank:02X}:{snes_addr:04X}",
            "comp_bytes": len(comp),
            "raw_sha256": hashlib.sha256(raw).hexdigest(),
            "comp_sha256": hashlib.sha256(comp).hexdigest(),
            "chars_written": len(sheet_chars[sid]),
        }
        cursor = (cursor + len(comp) + 15) & ~15

    # Write all 24 Tile16 defs strictly into Rev 5 record 413 (page_tile16) for pages ($A6, $A7, $AE, $AF),
    # preserving all existing record 413 rows (e.g., 0x90) and leaving global entry 400 (0x1E8000) untouched!
    addr413, cap413 = entries[413]
    pc413 = lnl.pc(addr413)
    existing413 = lnl.decode_page_tile16(bytes(rom[pc413 : pc413 + cap413 * 12]), cap)
    merged413 = dict(existing413)
    for pg in TARGET_PAGES:
        for tid16, words in t16_defs.items():
            merged413[(pg, tid16)] = tuple(w & 0xFFFF for w in words)
    if len(merged413) > cap413:
        raise RuntimeError(f"record 413 overflow: {len(merged413)} > {cap413}")
    payload413 = bytearray(b"\xFF" * (cap413 * 12))
    for idx, ((pg, tid16), words) in enumerate(sorted(merged413.items())):
        struct.pack_into("<6H", payload413, idx * 12, pg, tid16, *words)
    rom[pc413 : pc413 + cap413 * 12] = payload413

    return {
        "pack_pc_start": f"0x{PACK_PC_START:06X}",
        "pack_pc_end": f"0x{cursor:06X}",
        "total_bytes_used": cursor - PACK_PC_START,
        "tile16_count": len(t16_defs),
        "tile16_storage": "record_413_page_tile16",
        "record_413_rows_before": len(existing413),
        "record_413_rows_after": len(merged413),
        "record_413_capacity": cap413,
        "global_tile16_table_untouched": True,
        "sheets": packed_meta,
    }


def check_canonical_assets() -> dict[str, Any]:
    """Validate tracked canonical JSON schema, char counts, zero Row 7R, and J3-cleared Tile16 bounds."""
    if not CANONICAL_CHARS_JSON.is_file():
        raise FileNotFoundError(f"Missing canonical JSON: {CANONICAL_CHARS_JSON}")
    if not CANONICAL_EDITABLE_PNG.is_file():
        raise FileNotFoundError(f"Missing editable PNG: {CANONICAL_EDITABLE_PNG}")
    sheet_chars, t16_defs = load_canonical_tables()
    assert set(sheet_chars.keys()) == {0x6D, 0x6E}
    assert len(sheet_chars[0x6D]) == 36
    assert len(sheet_chars[0x6E]) == 30
    assert tuple(sorted(t16_defs.keys())) == tuple(sorted(COURAGE_NEW_TILE16_IDS))
    assert 0x08AD not in t16_defs and 0x08B9 not in t16_defs
    # Guarantee ZERO stark-white Row 7R palette usage across all 24 bespoke Tile16s
    for tid, words in t16_defs.items():
        for w in words:
            pal = (w >> 10) & 7
            assert pal != 7, f"Tile16 0x{tid:04X} uses stark-white Row 7R!"
    return {
        "ok": True,
        "sheet_6d_chars": len(sheet_chars[0x6D]),
        "sheet_6e_chars": len(sheet_chars[0x6E]),
        "total_chars": len(sheet_chars[0x6D]) + len(sheet_chars[0x6E]),
        "tile16_count": len(t16_defs),
        "tile16_range": f"0x{min(t16_defs):04X}..0x{max(t16_defs):04X} (skipping 0x08AD, 0x08B9)",
        "json_sha256": hashlib.sha256(CANONICAL_CHARS_JSON.read_bytes()).hexdigest(),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build or check Courage Jungle Polished Option B 3BPP overworld art.")
    ap.add_argument("--extract", action="store_true", help="Re-extract canonical JSON + PNG from donors + native $A6 cliff rock.")
    ap.add_argument("--base-rom", type=Path, default=DEFAULT_BASE_ROM, help="Read-only base ROM for native 0x0CB/0x0C9 cliff extraction.")
    ap.add_argument("--check", action="store_true", help="Validate tracked canonical JSON and editable PNG.")
    args = ap.parse_args(argv)

    if args.extract:
        motifs = _extract_motifs_from_donors(args.base_rom)
        save_canonical_assets(motifs)
        res = check_canonical_assets()
        print(json.dumps({"action": "extract", **res}, indent=2))
        return 0
    if args.check or not args.extract:
        res = check_canonical_assets()
        print(json.dumps({"action": "check", **res}, indent=2))
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
