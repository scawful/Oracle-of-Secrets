#!/usr/bin/env python3
"""Generate and verify Minish Cap & Oracle of Seasons Roc's Cape icon variants.

Stages non-destructive candidates under `Data/graphics/items/rocs_cape_variants/`
without altering `Data/graphics/items/rocs_cape.2bpp` or live ROM/project files:

2BPP HUD / Pause Menu variants (64 B = 4 x 8x8 tiles TL, TR, BL, BR):
  - A: `a_mc_blue.2bpp`         (pal 3 $2C40..$2C43: MC White/Blue)
  - B: `b_mc_crimson.2bpp`      (pal 1 $2440..$2443: MC Crimson/White drop-in JumpFeatherGFX)
  - C: `c_mc_gold_blue.2bpp`    (top pal 2 $2840/$2841 + bot pal 3 $2C42/$2C43)
  - D: `d_mc_gold_crimson.2bpp` (top pal 2 $2840/$2841 + bot pal 1 $2442/$2443)
  - E: `e_mc_navy_crimson.2bpp` (pal 6 $3840..$3843: Navy/White/Crimson single palette)
  - F: `f_oos_tall_crimson.2bpp`(pal 1 $2440..$2443: Oracle of Seasons Tall Flowing Cloak)

4BPP Sprite / Item Receipt variants (128 B = 4 x 8x8 tiles TL, TR, BL, BR,
compatible with `Data/graphics/item_receipts/*.4bpp` + Yaze `_editable.png` /
`_yaze_4bpp.bin` / `_yaze_palette.pal`):
  - S1:      `s1_mc_blue`   (SP-2 row 1, OAM $04 / prio $24, ItemReceipt prop 2)
  - S2:      `s2_mc_crimson`(SP-4 row 3, OAM $08 / prio $28, ItemReceipt prop 4)
  - S3:      `s3_mc_silver` (SP-1 row 0, OAM $02 / prio $22, ItemReceipt prop 1)
  - S4_red:  `s4_hero_red`  (SP-4 row 3, OAM $08 / prio $28, ItemReceipt prop 4)
  - S4_blue: `s4_hero_blue` (SP-2 row 1, OAM $04 / prio $24, ItemReceipt prop 2)

Usage:
  python3 Scripts/Generate/build_rocs_cape_icon_variants.py [--check] [--preview OUT.png]
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

from PIL import Image, ImageDraw

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import yaze_4bpp_kit as kit  # noqa: E402

DEFAULT_OUT_DIR = ROOT / "Data/graphics/items/rocs_cape_variants"
DEFAULT_CURR_2BPP = ROOT / "Data/graphics/items/rocs_cape.2bpp"
DEFAULT_PREVIEW_PATH = Path(
    "/Users/scawful/.context/projects/oracle-of-secrets/scratchpad/handoffs/"
    "self_serve_art_catalog_2026-11-25/rocs_cape_icon_variants.png"
)

EXPECTED_2BPP_SIZE = 64
EXPECTED_4BPP_SIZE = 128

# Exact live ROM `hud[0]` 2bpp palettes (indexed 0..3; None means transparent bg).
HUD_PALETTES_RGB: dict[int, dict[int, tuple[int, int, int, int] | None]] = {
    1: {0: None, 1: (0xC6, 0x00, 0x00, 255), 2: (0xFF, 0xFF, 0xFF, 255), 3: (0x00, 0x00, 0x00, 255)},
    2: {0: None, 1: (0xE7, 0xAD, 0x00, 255), 2: (0xFF, 0xFF, 0xFF, 255), 3: (0x00, 0x00, 0x00, 255)},
    3: {0: None, 1: (0x4A, 0x73, 0xD6, 255), 2: (0xFF, 0xFF, 0xFF, 255), 3: (0x00, 0x00, 0x00, 255)},
    6: {0: None, 1: (0x00, 0x00, 0x73, 255), 2: (0xFF, 0xFF, 0xFF, 255), 3: (0xC6, 0x00, 0x00, 255)},
}

# Exact live ROM `global_sprites[0]` 4bpp palettes (indices 0, 9..15 used).
SPRITE_PALETTES_RGB: dict[str, dict[int, tuple[int, int, int, int] | None]] = {
    "lw_sp2_universal": {
        0: None,
        9: (0xFF, 0xFF, 0xFF, 255),
        11: (0x52, 0x6B, 0xAD, 255),
        12: (0x94, 0xAD, 0xEF, 255),
        13: (0x29, 0x29, 0x29, 255),
        14: (0xFF, 0xB5, 0x52, 255),
        15: (0xBD, 0x63, 0x29, 255),
    },
    "lw_sp4_universal": {
        0: None,
        9: (0xFF, 0xFF, 0xFF, 255),
        10: (0xCE, 0x31, 0x18, 255),
        13: (0x29, 0x29, 0x29, 255),
        14: (0xFF, 0xD6, 0x39, 255),
        15: (0xBD, 0x8C, 0x21, 255),
    },
    "sp1_universal": {
        0: None,
        9: (0xFF, 0xFF, 0xFF, 255),
        10: (0xCE, 0x5A, 0x31, 255),
        11: (0xB5, 0x29, 0x29, 255),
        12: (0xE7, 0x73, 0x73, 255),
        13: (0x29, 0x29, 0x29, 255),
        14: (0xBD, 0xBD, 0xCE, 255),
        15: (0x7B, 0x7B, 0x8C, 255),
    },
}

# Literal 16x16 Minish Cap Roc's Cape reference sampled from:
#   Custom _ Edited - The Legend of Zelda Customs - Items - Items (The Minish Cap-Style).png
#   Section `Z11: The Minish Cap`, row 3 col 7 (x=119..134, y=1378..1393).
MC_REF_CMAP: dict[str, tuple[int, int, int, int] | None] = {
    ".": None,
    "0": (0x00, 0x00, 0x00, 255),
    "1": (0x70, 0x88, 0x90, 255),
    "2": (0xF8, 0xF8, 0xF8, 255),
    "3": (0xD0, 0xD8, 0xE8, 255),
    "4": (0xA0, 0xB0, 0xC0, 255),
    "5": (0x50, 0x60, 0x68, 255),
    "6": (0x48, 0xD0, 0xF8, 255),
    "7": (0x20, 0x68, 0xC8, 255),
    "8": (0x28, 0xA0, 0xF0, 255),
    "9": (0x18, 0x30, 0x90, 255),
}
MC_REF_ROWS: list[str] = [
    "................",
    ".....000000.....",
    "....01222210....",
    "....02000020....",
    "...0324554230...",
    "...0222222220...",
    "..042224422240..",
    "..022220022220..",
    ".01222300322210.",
    ".04222100122240.",
    ".04623047032640.",
    ".06861077016880.",
    ".08980070708980.",
    ".08080.0.008080.",
    "..0.0......0.0..",
    "................",
]

# =========================================================================
# 2BPP HUD / MENU VARIANTS (A..F)
# =========================================================================

# Single-palette MC silhouette (pal 3 for A, pal 1 for B):
#   3 = #000000 bg/outline, 2 = #FFFFFF white cloak, 1 = blue or crimson accent
MC_2BPP_SINGLE: list[str] = [
    "3333333333333333",
    "3333333333333333",
    "3333322222233333",
    "3333323333233333",
    "3333221111223333",
    "3333222112223333",
    "3332222332222333",
    "3332222332222333",
    "3312222332222133",
    "3312221331222133",
    "3312213113122133",
    "3311213113121133",
    "3311133113311133",
    "3313133333313133",
    "3333333333333333",
    "3333333333333333",
]

# Split-palette MC silhouette (C: pal 2 top + pal 3 bot; D: pal 2 top + pal 1 bot):
# Rows 6..7 strictly use indices 2 & 3 so the y=7->8 tile boundary has zero color clash.
MC_2BPP_SPLIT: list[str] = [
    "3333333333333333",
    "3333333333333333",
    "3333322222233333",
    "3333323333233333",
    "3333221111223333",
    "3333222112223333",
    "3332222332222333",
    "3332222332222333",
    "3312222332222133",
    "3312221331222133",
    "3312213113122133",
    "3311213113121133",
    "3311133113311133",
    "3313133333313133",
    "3333333333333333",
    "3333333333333333",
]

# Single-palette 3-color pal 6 (E):
#   0 = transparent bg (black on HUD box), 1 = #000073 navy shadow fold,
#   2 = #FFFFFF white cloak, 3 = #C60000 crimson collar & wing tips
MC_2BPP_PAL6: list[str] = [
    "0000000000000000",
    "0000000000000000",
    "0000022222200000",
    "0000020000200000",
    "0000223333220000",
    "0000222112220000",
    "0002222112222000",
    "0002221001222000",
    "0022221001222200",
    "0022210330122200",
    "0022310330132200",
    "0033310330133300",
    "0033300330033300",
    "0030300000030300",
    "0000000000000000",
    "0000000000000000",
]

# Oracle of Seasons Tall Flowing Cloak (F, pal 1):
# Upturned white shoulder collar horns (rows 1..3), sleek crimson torso drape
# with crisp white lapel & flowing outer folds, twin swallowtail tails (rows 11..13).
OOS_2BPP_TALL: list[str] = [
    "3333333333333333",
    "3333233333323333",
    "3333223333223333",
    "3333221221223333",
    "3333111221113333",
    "3333111111113333",
    "3333111111113333",
    "3331121111211333",
    "3331221331221333",
    "3311211331121133",
    "3312113113112133",
    "3312113113112133",
    "3311133333311133",
    "3313133333313133",
    "3333333333333333",
    "3333333333333333",
]

# =========================================================================
# 4BPP SPRITE / ITEM RECEIPT VARIANTS (S1..S4)
# =========================================================================

S1_CMAP: dict[str, int] = {".": 0, "k": 13, "w": 9, "s": 12, "b": 11, "g": 14, "d": 15}
S1_ROWS: list[str] = [
    "................",
    ".....kkkkkk.....",
    "....kswwwwsk....",
    "....kwkkkkwk....",
    "...kwwdggdwwk...",
    "...kwwwwwwwwk...",
    "..kswwwsswwwsk..",
    "..kwwwwkkwwwwk..",
    ".ksswwskkswwssk.",
    ".ksswwbkkbwwssk.",
    ".kswwskbbkswwsk.",
    ".kswsbkbbkbswsk.",
    ".kbsbkkbbkkbsbk.",
    ".kbkbk.kk.kbkbk.",
    "..k.k......k.k..",
    "................",
]

S2_CMAP: dict[str, int] = {".": 0, "k": 13, "w": 9, "r": 10, "g": 14, "d": 15}
S2_ROWS: list[str] = [
    "................",
    ".....kkkkkk.....",
    "....kwwwwwwk....",
    "....kwkkkkwk....",
    "...kwwdggdwwk...",
    "...kwwwwwwwwk...",
    "..kwwwwddwwwwk..",
    "..kwwwwkkwwwwk..",
    ".kwwwrrkkrrwwwk.",
    ".kwwrwrkkrwrwwk.",
    ".kwrwdkrrkdwrwk.",
    ".krrrgkrrkgrrrk.",
    ".kdrdkkrrkkdrdk.",
    ".krkrk.kk.krkrk.",
    "..k.k......k.k..",
    "................",
]

S3_CMAP: dict[str, int] = {".": 0, "k": 13, "w": 9, "v": 14, "s": 15, "r": 11, "l": 12, "z": 10}
S3_ROWS: list[str] = [
    "................",
    ".....kkkkkk.....",
    "....ksvwwvsk....",
    "....kwkkkkwk....",
    "...kvwzllzwvk...",
    "...kllrrrrllk...",
    "..kslrrzzrrlsk..",
    "..klrrrkkrrrlk..",
    ".kslrrskksrrlsk.",
    ".kvrllzkkzllrvk.",
    ".kvwvskrrksvwvk.",
    ".kwwvskssksvwwk.",
    ".ksvskksskksvsk.",
    ".ksksk.kk.ksksk.",
    "..k.k......k.k..",
    "................",
]

S4_RED_CMAP: dict[str, int] = {".": 0, "k": 13, "w": 9, "r": 10, "g": 14, "d": 15}
S4_RED_ROWS: list[str] = [
    "................",
    ".........k......",
    "..kkk...kwk.....",
    ".kwrrkkkkrrk....",
    "..krrrrrrrrk....",
    "..kdkkkrrrrk....",
    "..kgkrrrkrrrk...",
    "...kgwrrkkrrk...",
    "...kwwrrrrrrkk..",
    "...kwwwrrrrrrrk.",
    "..kwwwwrrkwrrrrk",
    "..kwwwwwrrwrrwrk",
    "..kwwwwwrrgdrrwk",
    "...kdwwwrrkkrwk.",
    "....kdddrrk.kk..",
    "......kkkk......",
]

S4_BLUE_CMAP: dict[str, int] = {".": 0, "k": 13, "w": 9, "b": 11, "s": 12, "g": 14, "d": 15}
S4_BLUE_ROWS: list[str] = [
    "................",
    ".........k......",
    "..kkk...kwk.....",
    ".kwsskkkkbsk....",
    "..ksbbbbsssk....",
    "..kdkkkbbssk....",
    "..kgkssskbsbk...",
    "...kgwbskkbsk...",
    "...kwwssbbbsbkk.",
    "...kwwwssbbbbsbk",
    "..kwwwwsskwbbbsk",
    "..kwwwwwsswsswsk",
    "..kwwwwwssbbwwwk",
    "...kswwwsskksbk.",
    "....kbbbsbk.kk..",
    "......kkkk......",
]


@dataclass(frozen=True)
class HudVariantSpec:
    short_id: str
    slug: str
    label: str
    rows: list[str]
    pal_top: int
    pal_bot: int
    symmetric: bool = True

    @property
    def filename(self) -> str:
        return f"{self.slug}.2bpp"

    @property
    def tilemap_words(self) -> list[int]:
        return [
            0x2000 | (self.pal_top << 10) | 0x040,
            0x2000 | (self.pal_top << 10) | 0x041,
            0x2000 | (self.pal_bot << 10) | 0x042,
            0x2000 | (self.pal_bot << 10) | 0x043,
        ]


@dataclass(frozen=True)
class SpriteVariantSpec:
    short_id: str
    group_id: str
    slug: str
    label: str
    rows: list[str]
    cmap: dict[str, int]
    palette_key: str
    global_sprites_row: int
    oam_palette_bits: int
    item_receipt_prop: int
    symmetric: bool = True

    @property
    def filename(self) -> str:
        return f"{self.slug}.4bpp"

    @property
    def editable_png_name(self) -> str:
        return f"{self.slug}_editable.png"

    @property
    def yaze_bin_name(self) -> str:
        return f"{self.slug}_yaze_4bpp.bin"

    @property
    def yaze_pal_name(self) -> str:
        return f"{self.slug}_yaze_palette.pal"


HUD_VARIANTS: tuple[HudVariantSpec, ...] = (
    HudVariantSpec("A", "a_mc_blue", "MC Faithful White/Blue (pal 3)", MC_2BPP_SINGLE, 3, 3),
    HudVariantSpec("B", "b_mc_crimson", "MC Faithful Crimson/White (pal 1 drop-in)", MC_2BPP_SINGLE, 1, 1),
    HudVariantSpec("C", "c_mc_gold_blue", "MC Split-Palette Gold Clasp + Blue Wings (pal 2/3)", MC_2BPP_SPLIT, 2, 3),
    HudVariantSpec("D", "d_mc_gold_crimson", "MC Split-Palette Gold Clasp + Crimson Wings (pal 2/1)", MC_2BPP_SPLIT, 2, 1),
    HudVariantSpec("E", "e_mc_navy_crimson", "MC 3-Color Navy/White/Crimson (pal 6)", MC_2BPP_PAL6, 6, 6),
    HudVariantSpec("F", "f_oos_tall_crimson", "Oracle of Seasons Tall Flowing Cloak (pal 1)", OOS_2BPP_TALL, 1, 1),
)

SPRITE_VARIANTS: tuple[SpriteVariantSpec, ...] = (
    SpriteVariantSpec(
        "S1", "S1", "s1_mc_blue", "MC 1:1 Faithful White/Blue + Gold Clasp (SP-2)",
        S1_ROWS, S1_CMAP, "lw_sp2_universal", 1, 0x04, 2, symmetric=True,
    ),
    SpriteVariantSpec(
        "S2", "S2", "s2_mc_crimson", "MC Silhouette Crimson/White + Gold Clasp (SP-4)",
        S2_ROWS, S2_CMAP, "lw_sp4_universal", 3, 0x08, 4, symmetric=True,
    ),
    SpriteVariantSpec(
        "S3", "S3", "s3_mc_silver", "MC Silhouette Crimson + Silver Feather Trim (SP-1)",
        S3_ROWS, S3_CMAP, "sp1_universal", 0, 0x02, 1, symmetric=True,
    ),
    SpriteVariantSpec(
        "S4_red", "S4", "s4_hero_red", "Hero Spread Billowing Cape Crimson/Gold (SP-4)",
        S4_RED_ROWS, S4_RED_CMAP, "lw_sp4_universal", 3, 0x08, 4, symmetric=False,
    ),
    SpriteVariantSpec(
        "S4_blue", "S4", "s4_hero_blue", "Hero Spread Billowing Cape White/Blue (SP-2)",
        S4_BLUE_ROWS, S4_BLUE_CMAP, "lw_sp2_universal", 1, 0x04, 2, symmetric=False,
    ),
)


def parse_2bpp_grid(rows: list[str], name: str, *, symmetric: bool = False) -> list[list[int]]:
    if len(rows) != 16 or any(len(r) != 16 for r in rows):
        raise ValueError(f"{name}: expected 16x16 rows")
    grid: list[list[int]] = []
    for y, row in enumerate(rows):
        if symmetric and row != row[::-1]:
            raise ValueError(f"{name} row {y} is not horizontally symmetric: {row!r}")
        vals: list[int] = []
        for x, ch in enumerate(row):
            if ch not in "0123":
                raise ValueError(f"{name} ({x},{y}): invalid 2bpp pixel {ch!r}")
            vals.append(int(ch))
        grid.append(vals)
    return grid


def parse_4bpp_grid(
    rows: list[str],
    cmap: dict[str, int],
    name: str,
    *,
    symmetric: bool = False,
) -> list[list[int]]:
    if len(rows) != 16 or any(len(r) != 16 for r in rows):
        raise ValueError(f"{name}: expected 16x16 rows")
    grid: list[list[int]] = []
    for y, row in enumerate(rows):
        if symmetric and row != row[::-1]:
            raise ValueError(f"{name} row {y} is not horizontally symmetric: {row!r}")
        vals: list[int] = []
        for x, ch in enumerate(row):
            if ch not in cmap:
                raise ValueError(f"{name} ({x},{y}): unexpected char {ch!r}")
            v = cmap[ch]
            if not (0 <= v <= 15):
                raise ValueError(f"{name} ({x},{y}): index {v} out of bounds 0..15")
            vals.append(v)
        grid.append(vals)
    return grid


def encode_tile_2bpp(grid: list[list[int]], ox: int, oy: int) -> bytes:
    tile = bytearray(16)
    for y in range(8):
        p0 = p1 = 0
        for x in range(8):
            v = grid[oy + y][ox + x]
            if not (0 <= v <= 3):
                raise ValueError(f"2bpp pixel out of bounds 0..3 at ({ox + x},{oy + y}): {v}")
            bit = 0x80 >> x
            if v & 1:
                p0 |= bit
            if v & 2:
                p1 |= bit
        tile[y * 2] = p0
        tile[y * 2 + 1] = p1
    return bytes(tile)


def encode_2bpp_16x16(grid: list[list[int]]) -> bytes:
    out = (
        encode_tile_2bpp(grid, 0, 0)
        + encode_tile_2bpp(grid, 8, 0)
        + encode_tile_2bpp(grid, 0, 8)
        + encode_tile_2bpp(grid, 8, 8)
    )
    assert len(out) == EXPECTED_2BPP_SIZE
    return out


def decode_2bpp_16x16(raw: bytes) -> list[list[int]]:
    if len(raw) != EXPECTED_2BPP_SIZE:
        raise ValueError(f"Expected {EXPECTED_2BPP_SIZE} B 2bpp icon, got {len(raw)} B")
    grid = [[0] * 16 for _ in range(16)]
    for qx, qy, qoff in ((0, 0, 0), (8, 0, 16), (0, 8, 32), (8, 8, 48)):
        for y in range(8):
            p0, p1 = raw[qoff + y * 2], raw[qoff + y * 2 + 1]
            for x in range(8):
                bit = 7 - x
                grid[qy + y][qx + x] = ((p0 >> bit) & 1) | (((p1 >> bit) & 1) << 1)
    return grid


def encode_4bpp_16x16(grid: list[list[int]]) -> bytes:
    out = (
        kit.encode_tile_4bpp(grid, 0, 0)
        + kit.encode_tile_4bpp(grid, 8, 0)
        + kit.encode_tile_4bpp(grid, 0, 8)
        + kit.encode_tile_4bpp(grid, 8, 8)
    )
    assert len(out) == EXPECTED_4BPP_SIZE
    return out


def decode_4bpp_16x16(raw: bytes) -> list[list[int]]:
    if len(raw) != EXPECTED_4BPP_SIZE:
        raise ValueError(f"Expected {EXPECTED_4BPP_SIZE} B 4bpp receipt, got {len(raw)} B")
    grid = [[0] * 16 for _ in range(16)]
    for qx, qy, qoff in ((0, 0, 0), (8, 0, 32), (0, 8, 64), (8, 8, 96)):
        t = kit.decode_tile_4bpp(raw, qoff)
        for y in range(8):
            grid[qy + y][qx : qx + 8] = t[y]
    return grid


def build_yaze_editable_bundle(spec: SpriteVariantSpec, raw_4bpp: bytes) -> tuple[bytes, bytes, Image.Image]:
    """Build (yaze_4bpp_bin, yaze_pal_bytes, editable_png_image) for one 128 B sprite."""
    block = kit.BlockSpec(spec.slug, 0, 0, 0, 16, 16)
    sheet_grid = kit.compiled_4bpp_to_sheet(raw_4bpp, [block], sheet_height=32)
    repacked = kit.sheet_to_compiled_4bpp(
        sheet_grid,
        [block],
        compiled_bytes=EXPECTED_4BPP_SIZE,
        allowed_indices=(0, 9, 10, 11, 12, 13, 14, 15),
        strict_gutters=True,
    )
    if repacked != raw_4bpp:
        raise AssertionError(f"{spec.slug}: Yaze block_map round-trip drifted")

    words = kit.BUILTIN_PALETTES_BGR555[spec.palette_key]
    yaze_bin = kit.encode_yaze_4bpp_sheet(sheet_grid)
    yaze_pal = kit.encode_bgr555_pal(words)
    strip_pal = kit.make_unique_strip_palette(words, preferred_indices=range(9, 16))
    editable_im = kit.encode_editable_png_image(sheet_grid, strip_pal, include_strip=True)
    return yaze_bin, yaze_pal, editable_im


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_all_outputs(curr_2bpp_path: Path = DEFAULT_CURR_2BPP) -> tuple[dict[str, bytes], dict[str, Image.Image], dict[str, Any]]:
    """Build deterministic binary payloads, editable PNG images, and manifest dict."""
    binaries: dict[str, bytes] = {}
    png_images: dict[str, Image.Image] = {}

    hud_manifest: list[dict[str, Any]] = []
    for hspec in HUD_VARIANTS:
        grid = parse_2bpp_grid(hspec.rows, hspec.short_id, symmetric=hspec.symmetric)
        raw = encode_2bpp_16x16(grid)
        binaries[hspec.filename] = raw
        words = hspec.tilemap_words
        hud_manifest.append({
            "id": hspec.short_id,
            "slug": hspec.slug,
            "kind": "2bpp_hud_menu",
            "label": hspec.label,
            "file": hspec.filename,
            "bytes": len(raw),
            "sha256": _sha256(raw),
            "bg3_palettes": [hspec.pal_top, hspec.pal_top, hspec.pal_bot, hspec.pal_bot],
            "tilemap_words_hex": [f"${w:04X}" for w in words],
            "menu_gfx_table_dw": "dw " + ", ".join(f"${w:04X}" for w in words),
            "drop_in_jump_feather_l2": words == [0x2440, 0x2441, 0x2442, 0x2443],
        })

    sprite_manifest: list[dict[str, Any]] = []
    for sspec in SPRITE_VARIANTS:
        grid = parse_4bpp_grid(sspec.rows, sspec.cmap, sspec.short_id, symmetric=sspec.symmetric)
        raw = encode_4bpp_16x16(grid)
        yaze_bin, yaze_pal, editable_im = build_yaze_editable_bundle(sspec, raw)
        binaries[sspec.filename] = raw
        binaries[sspec.yaze_bin_name] = yaze_bin
        binaries[sspec.yaze_pal_name] = yaze_pal
        png_images[sspec.editable_png_name] = editable_im
        used = sorted({v for row in grid for v in row})
        sprite_manifest.append({
            "id": sspec.short_id,
            "group_id": sspec.group_id,
            "slug": sspec.slug,
            "kind": "4bpp_sprite_receipt",
            "label": sspec.label,
            "file": sspec.filename,
            "bytes": len(raw),
            "sha256": _sha256(raw),
            "palette_key": sspec.palette_key,
            "global_sprites_row": sspec.global_sprites_row,
            "oam_palette_bits": f"${sspec.oam_palette_bits:02X}",
            "oam_attr_prio2": f"${0x20 | sspec.oam_palette_bits:02X}",
            "item_receipt_prop": sspec.item_receipt_prop,
            "used_indices": used,
            "yaze_editable": {
                "editable_png": sspec.editable_png_name,
                "yaze_4bpp_bin": sspec.yaze_bin_name,
                "yaze_pal": sspec.yaze_pal_name,
            },
        })

    curr_sha = _sha256(curr_2bpp_path.read_bytes()) if curr_2bpp_path.is_file() else None
    manifest: dict[str, Any] = {
        "schema_version": 1,
        "target_dir": "Data/graphics/items/rocs_cape_variants",
        "generator": "Scripts/Generate/build_rocs_cape_icon_variants.py",
        "references": {
            "current_rocs_cape_2bpp": "Data/graphics/items/rocs_cape.2bpp",
            "current_rocs_cape_2bpp_sha256": curr_sha,
            "mc_reference_source": "Custom _ Edited - The Legend of Zelda Customs - Items - Items (The Minish Cap-Style).png (Z11 row 3 col 7)",
            "oos_reference_source": "Custom _ Edited - The Legend of Zelda Customs - Items - Items (The Minish Cap-Style).png (Z7 row 5 col 2) & GBC OoS HUD & Gear L-2",
        },
        "hud_palettes_rgb": {
            f"pal_{k}": {
                "bg3_attr_base": f"${0x2000 | (k << 10) | 0x040:04X}",
                "colors": {str(idx): ("transparent" if c is None else f"#{c[0]:02X}{c[1]:02X}{c[2]:02X}") for idx, c in pal.items()},
            }
            for k, pal in HUD_PALETTES_RGB.items()
        },
        "hud_2bpp_variants": hud_manifest,
        "sprite_4bpp_variants": sprite_manifest,
    }
    binaries["manifest.json"] = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    return binaries, png_images, manifest


def _render_2bpp_rgba(grid: list[list[int]], pal_top: int, pal_bot: int) -> Image.Image:
    im = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    px = im.load()
    for y in range(16):
        pal = HUD_PALETTES_RGB[pal_top if y < 8 else pal_bot]
        for x in range(16):
            c = pal[grid[y][x]]
            if c is not None:
                px[x, y] = c
    return im


def _render_4bpp_rgba(grid: list[list[int]], palette_key: str) -> Image.Image:
    pal = SPRITE_PALETTES_RGB[palette_key]
    im = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    px = im.load()
    for y in range(16):
        for x in range(16):
            c = pal[grid[y][x]]
            if c is not None:
                px[x, y] = c
    return im


def _render_mc_ref_rgba() -> Image.Image:
    im = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    px = im.load()
    for y, row in enumerate(MC_REF_ROWS):
        for x, ch in enumerate(row):
            c = MC_REF_CMAP[ch]
            if c is not None:
                px[x, y] = c
    return im


def _make_grass_patch(w: int, h: int) -> Image.Image:
    g = Image.new("RGBA", (w, h), (56, 136, 40, 255))
    gp = g.load()
    for yy in range(h):
        for xx in range(w):
            tx, ty = xx % 8, yy % 8
            if (tx, ty) in ((1, 2), (5, 6), (2, 5)):
                gp[xx, yy] = (72, 160, 48, 255)
            elif (tx, ty) in ((2, 2), (6, 6), (3, 5)):
                gp[xx, yy] = (40, 108, 28, 255)
    return g


def write_picker_gallery(
    out_path: Path,
    binaries: dict[str, bytes],
    curr_2bpp_path: Path = DEFAULT_CURR_2BPP,
) -> Path:
    """Render minimal-legend picker gallery PNG (`Curr`, `MC Ref`, `A`..`F`, `S1`..`S4`)."""
    curr_grid = decode_2bpp_16x16(curr_2bpp_path.read_bytes())
    top_cards: list[tuple[str, Image.Image]] = [
        ("Curr", _render_2bpp_rgba(curr_grid, 1, 1)),
        ("MC Ref", _render_mc_ref_rgba()),
    ]
    for hspec in HUD_VARIANTS:
        grid = decode_2bpp_16x16(binaries[hspec.filename])
        top_cards.append((hspec.short_id, _render_2bpp_rgba(grid, hspec.pal_top, hspec.pal_bot)))

    sprite_cards: list[tuple[str, Image.Image]] = []
    for sspec in SPRITE_VARIANTS:
        grid = decode_4bpp_16x16(binaries[sspec.filename])
        sprite_cards.append((sspec.short_id, _render_4bpp_rgba(grid, sspec.palette_key)))

    # Crisp balanced layout: 8 columns in top row, S1..S3 + paired S4 in bottom row
    w, h = 876, 368
    canvas = Image.new("RGBA", (w, h), (20, 24, 34, 255))
    draw = ImageDraw.Draw(canvas)
    border = (62, 82, 118, 255)
    label_col = (238, 242, 250, 255)

    # Row 1: Curr, MC Ref, A..F (4x + 1x on dark HUD box)
    for i, (label, icon) in enumerate(top_cards):
        cx = 22 + i * 105
        cy = 18
        tw = draw.textlength(label)
        draw.text((cx + (76 - tw) / 2, cy), label, fill=label_col)
        draw.rectangle([cx, cy + 16, cx + 76, cy + 92], fill=(0, 0, 0, 255), outline=border)
        canvas.alpha_composite(icon.resize((64, 64), Image.Resampling.NEAREST), (cx + 6, cy + 22))
        draw.rectangle([cx + 28, cy + 98, cx + 48, cy + 118], fill=(0, 0, 0, 255), outline=border)
        canvas.alpha_composite(icon, (cx + 30, cy + 100))

    # Row 2: S1, S2, S3, S4 (S4_red + S4_blue) — 4x + 1x on dark and grass
    # Each single variant uses a 158px wide slot; S4 pairs S4_red & S4_blue cleanly.
    slots: list[tuple[str, list[tuple[str | None, Image.Image]]]] = [
        ("S1", [(None, sprite_cards[0][1])]),
        ("S2", [(None, sprite_cards[1][1])]),
        ("S3", [(None, sprite_cards[2][1])]),
        ("S4", [("S4_red", sprite_cards[3][1]), ("S4_blue", sprite_cards[4][1])]),
    ]
    x_cursor = 22
    ry = 166
    grass_patch = _make_grass_patch(74, 102)
    for group_label, entries in slots:
        slot_w = len(entries) * 158 + (len(entries) - 1) * 10
        tw = draw.textlength(group_label)
        draw.text((x_cursor + (slot_w - tw) / 2, ry), group_label, fill=label_col)
        for j, (sub_label, icon) in enumerate(entries):
            sx = x_cursor + j * 168
            box_y = ry + 18
            # Dark box (4x + 1x)
            draw.rectangle([sx, box_y, sx + 75, box_y + 103], fill=(12, 14, 22, 255), outline=border)
            canvas.alpha_composite(icon.resize((64, 64), Image.Resampling.NEAREST), (sx + 6, box_y + 6))
            canvas.alpha_composite(icon, (sx + 30, box_y + 80))
            # Grass box (4x + 1x)
            gx = sx + 82
            draw.rectangle([gx, box_y, gx + 75, box_y + 103], fill=(40, 108, 28, 255), outline=border)
            canvas.alpha_composite(grass_patch, (gx + 1, box_y + 1))
            canvas.alpha_composite(icon.resize((64, 64), Image.Resampling.NEAREST), (gx + 6, box_y + 6))
            canvas.alpha_composite(icon, (gx + 30, box_y + 80))
            if sub_label is not None:
                stw = draw.textlength(sub_label)
                draw.text((sx + (158 - stw) / 2, box_y + 110), sub_label, fill=(195, 208, 228, 255))
        x_cursor += slot_w + 16

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
    return out_path


def write_or_check(out_dir: Path, *, check: bool, curr_2bpp_path: Path = DEFAULT_CURR_2BPP) -> tuple[dict[str, bytes], dict[str, Image.Image], dict[str, Any]]:
    binaries, png_images, manifest = build_all_outputs(curr_2bpp_path)

    if check:
        for name, expected in binaries.items():
            p = out_dir / name
            if not p.is_file():
                raise FileNotFoundError(f"MISSING: {p}")
            actual = p.read_bytes()
            if actual != expected:
                raise ValueError(f"DRIFT: {p} ({len(actual)} B vs expected {len(expected)} B)")

        for sspec in SPRITE_VARIANTS:
            png_path = out_dir / sspec.editable_png_name
            if not png_path.is_file():
                raise FileNotFoundError(f"MISSING: {png_path}")
            decoded = kit.decode_editable_png(png_path, expected_height=32)
            expected_grid = kit.decode_yaze_4bpp_sheet(binaries[sspec.yaze_bin_name], expected_height=32)
            if decoded != expected_grid:
                raise ValueError(f"DRIFT: {png_path} pixel grid differs from {sspec.yaze_bin_name}")
            repacked = kit.sheet_to_compiled_4bpp(
                decoded,
                [kit.BlockSpec(sspec.slug, 0, 0, 0, 16, 16)],
                compiled_bytes=EXPECTED_4BPP_SIZE,
                allowed_indices=(0, 9, 10, 11, 12, 13, 14, 15),
                strict_gutters=True,
            )
            if repacked != binaries[sspec.filename]:
                raise ValueError(f"DRIFT: {png_path} failed round-trip to {sspec.filename}")
    else:
        out_dir.mkdir(parents=True, exist_ok=True)
        for name, data in binaries.items():
            (out_dir / name).write_bytes(data)
        for name, im in png_images.items():
            im.save(out_dir / name, format="PNG", transparency=0, optimize=False)

    return binaries, png_images, manifest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="Verify staged variants and Yaze editable files")
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--curr-2bpp", type=Path, default=DEFAULT_CURR_2BPP)
    ap.add_argument("--preview", type=Path, default=None, help="Write minimal-legend gallery PNG")
    args = ap.parse_args(argv)

    try:
        binaries, _, _ = write_or_check(args.out_dir, check=args.check, curr_2bpp_path=args.curr_2bpp)
        if args.check:
            print(
                f"OK: {len(HUD_VARIANTS)} 2bpp + {len(SPRITE_VARIANTS)} 4bpp Roc's Cape variants "
                f"+ Yaze editable files + manifest verified in {args.out_dir}"
            )
        else:
            print(
                f"Wrote {len(HUD_VARIANTS)} 2bpp + {len(SPRITE_VARIANTS)} 4bpp Roc's Cape variants "
                f"+ Yaze editable files + manifest to {args.out_dir}"
            )
        if args.preview is not None:
            saved = write_picker_gallery(args.preview, binaries, curr_2bpp_path=args.curr_2bpp)
            print(f"Picker gallery saved to {saved}")
        return 0
    except (OSError, ValueError, AssertionError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
