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
DATA_ORG_END = 0x69B000
DATA_MAX_BYTES = DATA_ORG_END - DATA_ORG_START  # 8,192 B (strictly below sheet_overrides $69B000)

OVERFLOW_BANK72_START = 0x72F700
OVERFLOW_BANK72_END = 0x730000
OVERFLOW_BANK72_MAX_BYTES = OVERFLOW_BANK72_END - OVERFLOW_BANK72_START  # 2,304 B

OVERFLOW_BANK6A_START = 0x6A8800
OVERFLOW_BANK6A_END = 0x6A9000
OVERFLOW_BANK6A_MAX_BYTES = OVERFLOW_BANK6A_END - OVERFLOW_BANK6A_START  # 2,048 B

# Sheet IDs remapped when ($1B != 0 && $7EF3CA == $40).
# Preserved completely on Light World ($00), Special World ($80), and outdoors ($1B == 0).
PRIMARY_SHEETS = (0x8F, 0x91, 0x92, 0x93, 0x98, 0x9A, 0x9F)
OVERFLOW_BANK72_SHEETS = (0x9C, 0xC5)
OVERFLOW_BANK6A_SHEETS = (0xC6,)
TARGET_SHEETS = (0x8F, 0x91, 0x92, 0x93, 0x98, 0x9A, 0x9C, 0x9F, 0xC5, 0xC6)

# Spriteset slot that each target sheet occupies (first OAM char of the slot).
SHEET_SLOT_BASE = {
    0x8F: 0x80,
    0x91: 0x40,
    0x92: 0x00,
    0x93: 0x40,
    0x98: 0x80,
    0x9A: 0x80,
    0x9C: 0x80,
    0x9F: 0x40,
    0xC5: 0xC0,
    0xC6: 0xC0,
}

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
    (0x92, "Bari $23/$24 + Biri", "gbc", (0x26,), (0x20, 0x21, 0x30, 0x22, 0x23, 0x32, 0x33), "bank_06 SpriteDraw_Bari #_06A39C + SingleLarge/SingleSmall ClassToChar[$23/$24]", "verified"),
    (0x92, "Sparks $5B/$5C", "gbc", (0x28,), (), "bank_06 SingleLarge ClassToChar[$5B/$5C]", "verified"),
    (0x93, "Blob $8F", "vanilla", (0x40, 0x42, 0x44), (0x60, 0x70), "bank_1E SpriteDraw_Blob #_1EB214", "verified"),
    (0x93, "Popo $4E/$4F", "vanilla", (0x40, 0x42), (), "bank_05 SpriteDraw_Popo #_05B89A", "verified"),
    (0x93, "StalfosKnight $91", "vanilla", (), (0x46, 0x48, 0x49, 0x4B, 0x4C, 0x61, 0x62, 0x64, 0x65, 0x66, 0x68, 0x69, 0x74), "bank_1E SpriteDraw_StalfosKnight (sizes inferred)", "inferred"),
    (0x98, "Wizzrobe $9B", "gbc", (0x86, 0x88, 0x8A, 0x8C, 0x8E, 0xA4), (0xB2, 0xB3), "bank_0D #_0DBD46 SpriteDraw_Wizzrobe", "verified"),
    (0x98, "Sluggula $20", "vanilla", (0x80, 0x82, 0x84, 0xA0, 0xAA, 0xAC), (), "bank_06 SingleLarge ClassToChar[$20]", "verified"),
    (0x9A, "Pokey $C7", "gbc", (0x80, 0x82, 0xA0, 0xA2), (), "bank_1D #_1DC7B7-#_1DC7C7 SpriteDraw_Pokey", "verified"),
    (0x9A, "ChainChomp $CA", "vanilla", (0x86, 0x8C, 0xA6, 0xA8, 0xAA), (0x8B,), "bank_06 SingleLarge + bank_1D #_1DC1F0 chain", "verified"),
    (0x9A, "SpikedRoller", "vanilla", (0x88, 0x89, 0x8E, 0x9E), (), "bank_05 #_058EA1 .char (16x16 via ORA #$02)", "verified"),
    (0x9C, "Wizzrobe $9B", "gbc", (0x86, 0x88, 0x8A, 0x8C, 0x8E, 0xA4), (0xB2, 0xB3), "bank_0D #_0DBD46 SpriteDraw_Wizzrobe", "verified"),
    (0x9F, "Popo $4E/$4F", "vanilla", (0x40, 0x42), (), "bank_05 SpriteDraw_Popo #_05B89A", "verified"),
    (0xC5, "CrystalSwitch $1E", "gbc", (0xE4,), (), "bank_06 Sprite_1E_CrystalSwitch SingleLarge ClassToChar[$1E]", "verified"),
    (0xC5, "SpikeBlock $8A", "gbc", (0xE6,), (), "bank_1E Sprite_8A_SpikeBlock SingleLarge ClassToChar[$8A]", "verified"),
    (0xC6, "CrystalSwitch $1E", "gbc", (0xE4,), (), "bank_06 Sprite_1E_CrystalSwitch SingleLarge ClassToChar[$1E]", "verified"),
    (0xC6, "SpikeBlock $8A", "gbc", (0xE6,), (), "bank_1E Sprite_8A_SpikeBlock SingleLarge ClassToChar[$8A]", "verified"),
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
    """Sheet 0x92 (Slot 0): GBC Stalfos $A7 + GBC Bari/Biri $23/$24 + GBC Sparks $5B/$5C.

    SpriteDraw_Stalfos (bank_0D #_0DC0F3) draws a head char at dy -10/-9/-8/-6
    (x 0/+-2) over a body char at dy 0/1. A literal split of the 16x16 GBC frame
    cannot stay aligned under those offsets, so each body char holds the whole
    GBC frame and the head chars ($00/$02/$04) and the 8x8 hand $2E are blank.
    Donor frames (oracles-disasm enemyOamData.s, Stalfos enemy $31):
      A  = x16..31 (walk; A' = h-flip, drawn by groups 1/3 via prop $40)
      C  = x32..39 + mirror (hop)
    Bari/Biri ($23/$24, SP1 Red / SP2 Blue LEFT) from OOA spr_armmimic_spikedroller_bari_biri.png:
      $22/$32 = x96..103 (8x16 left half F0, H-flipped by SpriteDraw_Bari)
      $23/$33 = x104..111 (8x16 left half F1, H-flipped by SpriteDraw_Bari)
      $26     = x112..119 mirrored (16x16 electrified Bari)
      $20/$30/$21 = x120..127 (8x8 Biri F0/F1/electrified)
    Sparks ($5B/$5C, flashes SP1 <-> SP2 LEFT) from spr_gibdo_...png x88..103 -> $28.
    """
    stalfos_png = _load_donor(
        "gfx_compressible/common/spr_gibdo_stalfos_rope_whisp_spark_bubble_beetle.png"
    )
    bari_png = _load_donor(
        "gfx_compressible/ages/spr_armmimic_spikedroller_bari_biri.png"
    )
    # SP3 (Stalfos $A7): 1->5 outline, 2->4 bone, 3->1 white
    stalfos_pal = {0: 0, 1: 5, 2: 4, 3: 1}
    frame_a = _map_palette(_crop(stalfos_png, 16, 0, 16, 16), stalfos_pal)
    frame_c = _map_palette(_mirror_lr(_crop(stalfos_png, 32, 0, 8, 16)), stalfos_pal)

    # Head chars $00 front, $02 side, $04 back: blank (frame lives in the body char).
    for tx in (0, 16, 32):
        _clear_rect(grid, tx, 0, 16, 16)
    # Body chars: $06 front/back walk, $24 side walk -> A; $08 hop, $0A low pose -> C.
    # $0E -> C: group 7 (#_0DC19B) draws $0E h-flipped over $0E unflipped at the
    # same spot, so asymmetric art (A) shows as A' plus A's stray right column.
    # C is symmetric, so the overlap is exact.
    for tx, ty, blk in (
        (48, 0, frame_a),   # $06
        (64, 0, frame_c),   # $08
        (80, 0, frame_c),   # $0A
        (112, 0, frame_c),  # $0E
        (32, 16, frame_a),  # $24
    ):
        _clear_rect(grid, tx, ty, 16, 16)
        _paste_block(grid, tx, ty, blk)
    # $2E 8x8 hand drawn over $24 at (5,5)/(3,5): blank.
    _clear_rect(grid, 112, 16, 8, 8)

    # Bari $23/$24 (SP1 Red: 2=CD3110, 6=FFCD20; SP2 Blue: 2=4A52D5, 6=8BD5FF)
    bari_pal = {0: 0, 1: 5, 2: 2, 3: 1}
    bari_elec_pal = {0: 0, 1: 5, 2: 6, 3: 1}
    bari_f0_half = _map_palette(_crop(bari_png, 96, 0, 8, 16), bari_pal)
    bari_f1_half = _map_palette(_crop(bari_png, 104, 0, 8, 16), bari_pal)
    bari_elec = _mirror_lr(_map_palette(_crop(bari_png, 112, 0, 8, 16), bari_elec_pal))
    _clear_rect(grid, 16, 16, 16, 16)  # $22/$32 + $23/$33
    _paste_block(grid, 16, 16, bari_f0_half)
    _paste_block(grid, 24, 16, bari_f1_half)
    _clear_rect(grid, 48, 16, 16, 16)  # $26 electrified 16x16
    _paste_block(grid, 48, 16, bari_elec)

    # Biri 8x8 ($20 F0, $30 F1, $21 electrified; leave $31 untouched!)
    biri_f0 = _map_palette(_crop(bari_png, 120, 3, 8, 8), bari_pal)
    biri_f1 = _map_palette(_crop(bari_png, 120, 4, 8, 8), bari_pal)
    biri_elec = _map_palette(_crop(bari_png, 120, 3, 8, 8), bari_elec_pal)
    _paste_block(grid, 0, 16, biri_f0)    # $20
    _paste_block(grid, 0, 24, biri_f1)    # $30
    _paste_block(grid, 8, 16, biri_elec)  # $21

    # Sparks $5B/$5C ($28 16x16; flashes SP1 <-> SP2 via EOR #$06)
    spark_pal = {0: 0, 1: 5, 2: 7, 3: 1}
    spark_blk = _map_palette(_crop(stalfos_png, 88, 0, 16, 16), spark_pal)
    _clear_rect(grid, 64, 16, 16, 16)
    _paste_block(grid, 64, 16, spark_blk)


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
    """Sheet 0x98 (Slot 2): GBC Wizzrobe ($86-$8F, $A4-$A5, $B2-$B3); Sluggula stays vanilla."""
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
    # Sluggula $20 ($80/$82/$84/$A0/$AA/$AC) stays vanilla: no GBC Sluggula donor.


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

    # Rope $6E (SpriteDraw_Rope chars $A4/$A6 vertical, $A8/$AA side): SP6.
    # GBC Rope (enemy $10, OAM 4d316/4d394) has two side frames and no vertical
    # frames: A = x48+x56, B = x48+x64. Both face left like vanilla $A8/$AA.
    rope_pal = {0: 0, 1: 5, 2: 7, 3: 1}
    head = _crop(stalfos_png, 48, 0, 8, 16)
    tail_a = _crop(stalfos_png, 56, 0, 8, 16)
    tail_b = _crop(stalfos_png, 64, 0, 8, 16)
    rope_a = _map_palette([head[r] + tail_a[r] for r in range(16)], rope_pal)
    rope_b = _map_palette([head[r] + tail_b[r] for r in range(16)], rope_pal)
    for tx, blk in ((32, rope_a), (48, rope_b), (64, rope_a), (80, rope_b)):
        _clear_rect(grid, tx, 16, 16, 16)
        _paste_block(grid, tx, 16, blk)


def _apply_0x93(grid: list[list[int]]) -> None:
    """Sheet 0x93 (Slot 1): vanilla. Blob $8F and Popo share $40/$42 here and
    neither has a full literal GBC donor set; StalfosKnight is also on this sheet."""


def _apply_0x9F(grid: list[list[int]]) -> None:
    """Sheet 0x9F (Slot 1): vanilla. Popo $40/$42 has no GBC donor."""


def _apply_0x9A(grid: list[list[int]]) -> None:
    """Sheet 0x9A (Slot 2): GBC Pokey ($80-$83, $A0-$A3); SpikedRoller and ChainChomp stay vanilla."""
    pokey_png = _load_donor("gfx_compressible/common/spr_pincer_pokey_armos.png")

    # Pokey (SP6 in Volcanic: 5=outline, 6=FF9C4A, 7=CD6A29, 4=73DEBD; eye=1 white)
    pokey_pal = {0: 0, 1: 5, 2: 7, 3: 6}
    pokey_head = _mirror_lr(_map_palette(_crop(pokey_png, 56, 0, 8, 16), pokey_pal))
    # Give Pokey white eyes at y=5, x=5/10
    for y in (5, 6):
        for x in (4, 5, 10, 11):
            if pokey_head[y][x] == 5 and y == 5 and x in (4, 11):
                pokey_head[y][x] = 1
    pokey_body = _mirror_lr(_map_palette(_crop(pokey_png, 64, 0, 8, 16), pokey_pal))

    # SpriteDraw_Pokey (bank_1D #_1DC7B7-#_1DC7C7): segment 0 (head) = $A2, other
    # segments (body) = $A0; when segment spacing $0DA0 < 7 it subtracts $20
    # (squish): body $80, head $82. GBC Pokey has no squish frame, so the squish
    # chars reuse the same body/head art.
    _clear_rect(grid, 0, 0, 32, 16)
    _paste_block(grid, 0, 0, pokey_body)   # $80 squish body
    _paste_block(grid, 16, 0, pokey_head)  # $82 squish head
    _clear_rect(grid, 0, 16, 32, 16)
    _paste_block(grid, 0, 16, pokey_body)  # $A0 body
    _paste_block(grid, 16, 16, pokey_head) # $A2 head
    # SpikedRoller ($88/$89/$8E/$9E, 16x16) stays vanilla: the GBC roller is a
    # different shape and a partial paste left it half vanilla.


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


def _apply_0x9C(grid: list[list[int]]) -> None:
    """Sheet 0x9C (Slot 2): GBC Wizzrobe ($86-$8F, $A4-$A5, $B2-$B3) matching 0x98."""
    _apply_0x98(grid)


def _apply_crystal_and_spike_slot3(grid: list[list[int]]) -> None:
    """Sheets 0xC5 & 0xC6 (Slot 3, RightPal +8): GBC CrystalSwitch $1E ($E4) + SpikeBlock $8A ($E6).

    Slot 3 (SP7, OAM chars $C0..$FF) decompresses with RightPal (+8 -> indices 9..15):
      - CrystalSwitch $1E ($E4, SP1 RIGHT $02 Red / SP2 RIGHT $04 Blue):
          1(+9)=#FFFFFF white gleam, 3(+11)=#B42929 red / #526AAC blue, 5(+13)=#292929 outline.
        Donor: OOA spr_roller_owl_barrier_orb.png x120..127 mirrored L/R.
      - SpikeBlock $8A ($E6, SP6 RIGHT $0D = sprite_00_right):
          1(+9)=#FFFFFF razor spikes, 6(+14)=#BDBDCD silver steel body, 5(+13)=#292929 outline/eyes.
        Donor: OOA/OOS spr_bladetraps.png x0..7 mirrored L/R.
    All other Slot 3 sprites on $C5/$C6 stay 100% vanilla.
    """
    orb_png = _load_donor("gfx_compressible/ages/spr_roller_owl_barrier_orb.png")
    blade_png = _load_donor("gfx_compressible/common/spr_bladetraps.png")

    orb_pal = {0: 0, 1: 5, 2: 3, 3: 1}
    orb_blk = _mirror_lr(_map_palette(_crop(orb_png, 120, 0, 8, 16), orb_pal))
    _clear_rect(grid, 32, 16, 16, 16)  # $E4
    _paste_block(grid, 32, 16, orb_blk)

    blade_pal = {0: 0, 1: 5, 2: 6, 3: 1}
    blade_blk = _mirror_lr(_map_palette(_crop(blade_png, 0, 0, 8, 16), blade_pal))
    _clear_rect(grid, 48, 16, 16, 16)  # $E6
    _paste_block(grid, 48, 16, blade_blk)


BUILDERS: dict[int, Callable[[list[list[int]]], None]] = {
    0x8F: _apply_0x8F,
    0x91: _apply_0x91,
    0x92: _apply_0x92,
    0x93: _apply_0x93,
    0x98: _apply_0x98,
    0x9A: _apply_0x9A,
    0x9C: _apply_0x9C,
    0x9F: _apply_0x9F,
    0xC5: _apply_crystal_and_spike_slot3,
    0xC6: _apply_crystal_and_spike_slot3,
}


def _render_asm_data(entries: list[dict]) -> str:
    primary = [e for e in entries if int(e["sheet_id"], 16) in PRIMARY_SHEETS]
    ov72 = [e for e in entries if int(e["sheet_id"], 16) in OVERFLOW_BANK72_SHEETS]
    ov6a = [e for e in entries if int(e["sheet_id"], 16) in OVERFLOW_BANK6A_SHEETS]
    lines = [
        "; =========================================================",
        "; Generated by Scripts/Generate/gen_abyss_gbc_sprites.py",
        "; Eon Abyss Indoor GBC Sprite Sheets (3bpp LC-LZ2)",
        "; Primary sheets   : Bank $69 strictly within $69:9000..$69:AFFF",
        ";                    (below sheet_overrides.asm at $69:B000).",
        "; Overflow Bank $72: $72:F700..$72:FFFF (above $AC/$AD minibosses $72:F6D1).",
        "; Overflow Bank $6A: $6A:8800..$6A:8FFF (above heavy_sword $6A:82F0,",
        ";                    below sky_watch_log $6A:9000).",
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
    for e in primary:
        lbl = e["label"]
        rel = e["lz2_path"]
        lines.append(f"  {lbl}:")
        lines.append(f"    incbin \"{rel}\"")
    lines += [
        "AbyssGbcSpr_DataEnd:",
        f"assert pc() <= ${DATA_ORG_END:06X}, \"AbyssGbcSpr primary data exceeded $69:9000..$69:AFFF\"",
        "",
        f"org ${OVERFLOW_BANK72_START:06X} ; @manifest-org-bank=$72",
        "AbyssGbcSpr_Bank72Start:",
    ]
    for e in ov72:
        lbl = e["label"]
        rel = e["lz2_path"]
        lines.append(f"  {lbl}:")
        lines.append(f"    incbin \"{rel}\"")
    lines += [
        "AbyssGbcSpr_Bank72End:",
        f"assert pc() <= ${OVERFLOW_BANK72_END:06X}, \"AbyssGbcSpr Bank $72 overflow exceeded $72:F700..$72:FFFF\"",
        "",
        f"org ${OVERFLOW_BANK6A_START:06X} ; @manifest-org-bank=$6A",
        "AbyssGbcSpr_Bank6AStart:",
    ]
    for e in ov6a:
        lbl = e["label"]
        rel = e["lz2_path"]
        lines.append(f"  {lbl}:")
        lines.append(f"    incbin \"{rel}\"")
    lines += [
        "AbyssGbcSpr_Bank6AEnd:",
        f"assert pc() <= ${OVERFLOW_BANK6A_END:06X}, \"AbyssGbcSpr Bank $6A overflow exceeded $6A:8800..$6A:8FFF\"",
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
    outputs: dict[Path, bytes] = {}

    entries: list[dict] = []
    grids: dict[int, list[list[int]]] = {}
    primary_bytes = 0
    ov72_bytes = 0
    ov6a_bytes = 0

    for sid in TARGET_SHEETS:
        b, hi, lo = rom[0x11FD00 + sid], rom[0x11FE00 + sid], rom[0x11FF00 + sid]
        snes = (b << 16) | (hi << 8) | lo
        raw, orig_comp_len = sheet_table.decomp(rom, snes)
        grid = sheet_codec.sheet_to_grid(raw)
        base_tiles = _tile_hashes(grid)
        BUILDERS[sid](grid)
        changed = {i for i, tile in enumerate(_tile_hashes(grid)) if tile != base_tiles[i]}
        violations = ownership_errors(sid, changed)
        if violations:
            raise ValueError("\n".join(violations))

        txt_str = sheet_codec.grid_to_text(grid)
        raw_out = sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(txt_str))
        comp_out = lz2.compress(raw_out)
        # Roundtrip self-check
        if lz2.decompress(comp_out)[0] != raw_out:
            raise AssertionError(f"LZ2 roundtrip mismatch for sheet 0x{sid:02X}")

        txt_rel = f"Dungeons/Data/abyss_gbc_sprites/sheet_{sid:02X}.txt"
        lz2_rel = f"Dungeons/Data/abyss_gbc_sprites/sheet_{sid:02X}.lz2"
        outputs[REPO_ROOT / txt_rel] = txt_str.encode("utf-8")
        outputs[REPO_ROOT / lz2_rel] = comp_out

        if sid in OVERFLOW_BANK72_SHEETS:
            ov72_bytes += len(comp_out)
            bank_tag = "$72"
        elif sid in OVERFLOW_BANK6A_SHEETS:
            ov6a_bytes += len(comp_out)
            bank_tag = "$6A"
        else:
            primary_bytes += len(comp_out)
            bank_tag = "$69"
        grids[sid] = grid
        entries.append(
            {
                "sheet_id": f"0x{sid:02X}",
                "label": f"AbyssGbcSpr_Sheet_{sid:02X}",
                "bank": bank_tag,
                "txt_path": txt_rel,
                "lz2_path": lz2_rel,
                "orig_comp_bytes": orig_comp_len,
                "lz2_bytes": len(comp_out),
                "lz2_sha256": _sha256(comp_out),
                "txt_sha256": _sha256(txt_str.encode("utf-8")),
                "base_tile_sha1_12": base_tiles,
            }
        )

    if primary_bytes > DATA_MAX_BYTES:
        raise RuntimeError(
            f"Primary sheets total {primary_bytes} B exceeds $69:9000..$69:AFFF ({DATA_MAX_BYTES} B)"
        )
    if ov72_bytes > OVERFLOW_BANK72_MAX_BYTES:
        raise RuntimeError(
            f"Bank $72 overflow total {ov72_bytes} B exceeds $72:F700..$72:FFFF ({OVERFLOW_BANK72_MAX_BYTES} B)"
        )
    if ov6a_bytes > OVERFLOW_BANK6A_MAX_BYTES:
        raise RuntimeError(
            f"Bank $6A overflow total {ov6a_bytes} B exceeds $6A:8800..$6A:8FFF ({OVERFLOW_BANK6A_MAX_BYTES} B)"
        )

    asm_text = _render_asm_data(entries)
    outputs[ASM_DATA_PATH] = asm_text.encode("utf-8")

    manifest = {
        "schema": "abyss-gbc-indoor-sprites/v1",
        "gate": "$1B != 0 && $7EF3CA == $40",
        "data_region": {
            "start_snes": f"${DATA_ORG_START:06X}",
            "end_snes": f"${DATA_ORG_END:06X}",
            "budget_bytes": DATA_MAX_BYTES,
            "used_bytes": primary_bytes,
            "free_bytes": DATA_MAX_BYTES - primary_bytes,
        },
        "overflow_bank72": {
            "start_snes": f"${OVERFLOW_BANK72_START:06X}",
            "end_snes": f"${OVERFLOW_BANK72_END:06X}",
            "budget_bytes": OVERFLOW_BANK72_MAX_BYTES,
            "used_bytes": ov72_bytes,
            "free_bytes": OVERFLOW_BANK72_MAX_BYTES - ov72_bytes,
        },
        "overflow_bank6a": {
            "start_snes": f"${OVERFLOW_BANK6A_START:06X}",
            "end_snes": f"${OVERFLOW_BANK6A_END:06X}",
            "budget_bytes": OVERFLOW_BANK6A_MAX_BYTES,
            "used_bytes": ov6a_bytes,
            "free_bytes": OVERFLOW_BANK6A_MAX_BYTES - ov6a_bytes,
        },
        "sheets": entries,
    }
    outputs[MANIFEST_PATH] = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for path, data in outputs.items():
        path.write_bytes(data)

    if preview_path is not None:
        _render_preview(entries, grids, preview_path)

    print(
        f"build OK: {len(entries)} sheets, "
        f"$69 {primary_bytes}/{DATA_MAX_BYTES} B ({DATA_MAX_BYTES - primary_bytes} B free), "
        f"$72 {ov72_bytes}/{OVERFLOW_BANK72_MAX_BYTES} B ({OVERFLOW_BANK72_MAX_BYTES - ov72_bytes} B free), "
        f"$6A {ov6a_bytes}/{OVERFLOW_BANK6A_MAX_BYTES} B ({OVERFLOW_BANK6A_MAX_BYTES - ov6a_bytes} B free)"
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

    primary_bytes = 0
    ov72_bytes = 0
    ov6a_bytes = 0
    for e in entries:
        sid = int(e["sheet_id"], 16)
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
        if sid in OVERFLOW_BANK72_SHEETS:
            ov72_bytes += len(comp_disk)
        elif sid in OVERFLOW_BANK6A_SHEETS:
            ov6a_bytes += len(comp_disk)
        else:
            primary_bytes += len(comp_disk)

    if primary_bytes > DATA_MAX_BYTES:
        print(
            f"ERROR: primary bytes {primary_bytes} exceeds limit {DATA_MAX_BYTES}",
            file=sys.stderr,
        )
        return 1
    if ov72_bytes > OVERFLOW_BANK72_MAX_BYTES:
        print(
            f"ERROR: Bank $72 overflow bytes {ov72_bytes} exceeds limit {OVERFLOW_BANK72_MAX_BYTES}",
            file=sys.stderr,
        )
        return 1
    if ov6a_bytes > OVERFLOW_BANK6A_MAX_BYTES:
        print(
            f"ERROR: Bank $6A overflow bytes {ov6a_bytes} exceeds limit {OVERFLOW_BANK6A_MAX_BYTES}",
            file=sys.stderr,
        )
        return 1
    if manifest["data_region"]["used_bytes"] != primary_bytes:
        print("ERROR: manifest data_region.used_bytes mismatch", file=sys.stderr)
        return 1
    if manifest["overflow_bank72"]["used_bytes"] != ov72_bytes:
        print("ERROR: manifest overflow_bank72.used_bytes mismatch", file=sys.stderr)
        return 1
    if manifest["overflow_bank6a"]["used_bytes"] != ov6a_bytes:
        print("ERROR: manifest overflow_bank6a.used_bytes mismatch", file=sys.stderr)
        return 1

    asm_expected = _render_asm_data(entries)
    if not ASM_DATA_PATH.exists() or ASM_DATA_PATH.read_text(encoding="utf-8") != asm_expected:
        print(f"ERROR: {ASM_DATA_PATH} is out of date", file=sys.stderr)
        return 1

    print(
        f"check OK: {len(entries)} sheets verified, "
        f"$69 {primary_bytes}/{DATA_MAX_BYTES} B ({DATA_MAX_BYTES - primary_bytes} B free), "
        f"$72 {ov72_bytes}/{OVERFLOW_BANK72_MAX_BYTES} B ({OVERFLOW_BANK72_MAX_BYTES - ov72_bytes} B free), "
        f"$6A {ov6a_bytes}/{OVERFLOW_BANK6A_MAX_BYTES} B ({OVERFLOW_BANK6A_MAX_BYTES - ov6a_bytes} B free)"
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
