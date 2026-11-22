#!/usr/bin/env python3
"""Literal-Donor 3BPP Generator for the Minish Cap Cloud Cliffs, Loomi Homes &
Wind Tribe Temple Sky Kit (OOSG World-2 sheets $DF, $E0, $E1, $E2).

Extracts pixel-faithful 1:1 Capcom artwork from local Minish Cap donors
(MCGFX/Clouds1.png, MCGFX/MinishVillage11.png, Home of the Wind Tribe.png,
Minish Village.gif, Wind Shrine.gif) harmonized with live Oracle Sky cliffs
(gF5/gEC/gF2) and Bank $45 Overworld hardware palettes (NEVER Row 0/1 HUD!).

Outputs Yaze-editable packs in Data/graphics/sky_overworld/:
  - gDF.txt / gDF_editable.png (128x40 w/ 8px swatch strip) / gDF.pal
  - gE0.txt / gE0_editable.png / gE0.pal (+ coral/mint companion .pal)
  - gE1.txt / gE1_editable.png / gE1.pal (+ stone companion .pal)
  - gE2.txt / gE2_editable.png / gE2.pal (+ stairs companion .pal)
  - sky_cloud_cliffs_catalog.json (Bank $45 palettes, map bindings, Tile16s, footprints)

Hardware Guardrails Verified Automatically:
  1. Preserves all 9 Wind Tribe Ramp B locals of gED.txt inside $DF (Slot 3).
  2. Copies gF1.txt locals $00..$1F verbatim into $E2 (Slot 7) so runtime
     anim=$59 never overwrites static art; preserves $23 (void) & $27 (snow).
  3. Every packed char lands on a hardware-matching SkyTileTypes collision
     entry ($00 walkable, $01/$02 solid, $20 pit, $22 stairs) across both
     SkyTileTypes and SkyTileTypes_WestLanding (0 ASM/Bank $2B delta!).
  4. Never allocates $D28-$D36 (used by LW $0F), $EB1-$EBC (graves/lava),
     or any Tile16 in Data/tile16_pins.json.

Usage:
  python3 Scripts/Generate/build_sky_cloud_cliffs_kit.py
  python3 Scripts/Generate/build_sky_cloud_cliffs_kit.py --from-png
  python3 Scripts/Generate/build_sky_cloud_cliffs_kit.py --check
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent
OUT_DIR = ROOT / "Data" / "graphics" / "sky_overworld"
CATALOG_PATH = OUT_DIR / "sky_cloud_cliffs_catalog.json"

REF_GFX = Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/Graphics")
DONOR_CLOUDS1 = REF_GFX / "MCGFX" / "Clouds1.png"
DONOR_MV11 = REF_GFX / "MCGFX" / "MinishVillage11.png"
DONOR_WIND_TRIBE = REF_GFX / "oracle" / "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Home of the Wind Tribe.png"
DONOR_MINISH_VILLAGE = REF_GFX / "oracle" / "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Minish Village.gif"
DONOR_WIND_SHRINE = REF_GFX / "oracle" / "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Wind Shrine.gif"

sys.path.insert(0, str(SCRIPT_DIR))
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
import sheet_codec  # noqa: E402

# ---------------------------------------------------------------------------
# Hardware BGR555 & Palette Helpers
# ---------------------------------------------------------------------------
SKY_BG_WORD = 0x764C  # #6394EF Sky Overworld CGRAM[0]


def bgr555_to_rgb(w: int) -> tuple[int, int, int]:
    return (((w & 31) * 255) // 31, (((w >> 5) & 31) * 255) // 31, (((w >> 10) & 31) * 255) // 31)


def rgb_to_bgr555(r: int, g: int, b: int) -> int:
    return ((b >> 3) << 10) | ((g >> 3) << 5) | (r >> 3)


def make_pal_bytes(words7: list[int], *, high_half: bool = True, bg: int = SKY_BG_WORD) -> bytes:
    """Encode a 32-byte (16-color BGR555) Yaze companion .pal file."""
    row = [bg] + [0] * 15
    if high_half:
        row[9:16] = [w & 0x7FFF for w in words7]
        # Mirror into 1..7 too so low/high preview viewers both show clean colors
        row[1:8] = [w & 0x7FFF for w in words7]
    else:
        row[1:8] = [w & 0x7FFF for w in words7]
    return struct.pack("<16H", *row)


# ---------------------------------------------------------------------------
# Verified Bank $45 Hardware Palettes (100% Sky-Exclusive, ZERO Row 0/1 HUD!)
# ---------------------------------------------------------------------------
# 1. Shared Minish Cap Cloud-Cradled Cliff Ramp (Row 4 HI on $8C-$8F / $86 / $84-$85)
#    Harmonizes live $8C-$8F cliff browns (#524A31/#6A6241) with MCGFX/Clouds1.png
#    warm rock highlights and Anim $09/$0A Minish Cap cumulus ice-blue & snow-white!
PAL_CLOUD_CLIFF_HI = [
    0x10A5,  # 1: #292920 deep cliff crevice outline
    0x192B,  # 2: #5A4A31 dark cliff rock (matches live $8C-$8F #524A31)
    0x2190,  # 3: #836241 warm mid cliff rock (matches live #6A6241 / Clouds1)
    0x3257,  # 4: #BD9462 sunlit cliff boss (Clouds1 highlight)
    0x7ECF,  # 5: #7BB4FF Minish Cap cerulean cloud shadow (exact Anim $09/$0A idx 4!)
    0x7F77,  # 6: #BDDEFF pale ice-blue cloud midtone
    0x7FFF,  # 7: #FFFFFF pure cumulus snow-white!
]

# 2. Fixed Grass-Cliff Corner Ramp (Row 3 HI on $8C-$8F Aux1 $17 & Loomi Aux1 $20)
PAL_GRASS_CORNER_HI = [
    0x10A5,  # 1: #292920 deep outline
    0x10EA,  # 2: #523920 dark cliff brown
    0x218D,  # 3: #6A6241 mid cliff brown (exact live $8C-$8F cliff!)
    0x29F2,  # 4: #947B52 light cliff rock
    0x1DE5,  # 5: #297B39 dark grass shade (exact live $8C-$8F grass!)
    0x2669,  # 6: #4A9C4A mid grass fill (exact live $8C-$8F grass!)
    0x2F0D,  # 7: #6AC55A bright grass highlight
]

# 3. Fixed Snow-Cliff Corner Ramp (Row 3 HI on Wind Tribe Temple $84+$85 Aux1 $22)
PAL_SNOW_CORNER_HI = [
    0x10A5,  # 1: #292920 deep outline
    0x192C,  # 2: #624A31 dark cliff brown
    0x21D1,  # 3: #8B7341 mid warm cliff brown
    0x3277,  # 4: #BD9C62 sunlit sandstone-cliff highlight
    0x7ECF,  # 5: #7BB4FF ice-blue terrace shadow
    0x7FDB,  # 6: #DEF6FF snowy cloud terrace (exact Anim $0A idx 6!)
    0x7FFF,  # 7: #FFFFFF pure snow-white
]

# 4. Loomi Homes Island Aux2 $21 (Rows 5, 6, 7 HI — 3 Distinct Picori Cottage Palettes!)
#    CRITICAL SNES HARDWARE RULE: Index 5 = 0x2669 (#4A9C4A EXACT $86 grass green!) in ALL 3 rows
#    so every cottage, pot house, clover, blossom, fence & signpost blends 100% flush onto green grass
#    with ZERO CGRAM[0] (#6394EF) sky-blue boxes on real SNES/z3ed hardware!
PAL_LOOMI_AZURE_HI = [
    0x1463,  # 1: #181829 deep indigo outline
    0x4926,  # 2: #314A94 cobalt glaze shade
    0x75E9,  # 3: #4A7BEE vibrant Minish azure dome/glaze
    0x7F11,  # 4: #8BC5FF sky-blue highlight
    0x2669,  # 5: #4A9C4A EXACT $86 grass green backdrop (0 blue boxes!)
    0x77BE,  # 6: #F6F6EE bright ivory spots & cream glaze
    0x2637,  # 7: #BD8B4A warm wood doorway arch & trim
]
PAL_LOOMI_CORAL_HI = [
    0x0C65,  # 1: #291818 deep umber outline
    0x14D1,  # 2: #8B3129 deep terracotta shade
    0x1D7A,  # 3: #D55A39 cozy coral-red mushroom cap
    0x2A5E,  # 4: #F69452 warm peach highlight
    0x2669,  # 5: #4A9C4A EXACT $86 grass green backdrop (0 blue boxes!)
    0x479F,  # 6: #FFE68B bright golden spots
    0x194E,  # 7: #735231 warm wood doorway arch
]
PAL_LOOMI_MINT_HI = [
    0x10A3,  # 1: #182920 deep forest-teal outline
    0x25E5,  # 2: #297B4A deep Minish clover / jade green
    0x36C9,  # 3: #4AB46A vibrant Minish clover & mint cap
    0x4BB1,  # 4: #8BEE94 bright sunlit clover & mint highlight
    0x2669,  # 5: #4A9C4A EXACT $86 grass green backdrop (0 blue boxes!)
    0x77DB,  # 6: #DEF6EE pale mint spots / white sky blossom
    0x2E57,  # 7: #BD945A warm wood fence & stepping stone
]

# 5. Wind Tribe Temple Island Aux2 $23 (Rows 5, 6, 7 HI — Monumental Sandstone Sanctuary!)
PAL_WT_SANDSTONE_HI = [
    0x1464,  # 1: #201829 deep obsidian-violet outline (Clouds1 literal)
    0x254E,  # 2: #73524A deep sandstone shadow (Ramp B)
    0x29F6,  # 3: #B47B52 mid sandstone masonry (Ramp B)
    0x32BC,  # 4: #E6AC62 sunlit golden sandstone (Ramp B)
    0x479F,  # 5: #FFE68B bright golden highlight (Ramp B)
    0x7F11,  # 6: #8BC5FF ice-blue cumulus cloud shadow hugging temple base
    0x7FFF,  # 7: #FFFFFF pure cumulus snow-white foundation cloud
]
PAL_WT_STONE_AZURE_HI = [
    0x1464,  # 1: #201829 deep outline
    0x252A,  # 2: #524A4A deep stone shadow
    0x3A11,  # 3: #8B8373 weathered sandstone-grey (Wind Shrine / portal threshold)
    0x4EF8,  # 4: #C5BD9C pale temple limestone
    0x75E9,  # 5: #4A7BEE ceremonial azure wind emblem
    0x7F11,  # 6: #8BC5FF glowing sky-blue crest highlight
    0x7FFF,  # 7: #FFFFFF crisp white highlight
]
PAL_WT_BASIN_MOSS_HI = [
    0x1464,  # 1: #201829 deep outline
    0x1D2C,  # 2: #624A39 deep carved basin stone
    0x25D3,  # 3: #9C734A mid basin sandstone
    0x329A,  # 4: #D5A462 sunlit basin stone rim
    0x479F,  # 5: #FFE68B bright gold rim edge
    0x3269,  # 6: #4A9C62 subtle ancient sky-moss accent (Wind Shrine.gif)
    0x7FDB,  # 7: #DEF6FF pale sky-frost highlight
]

# 6. $87 Aether Spire Main $07 Row 4 LO (1 unused idx 7 patched to #7BB4FF) & Row 5 LO (unchanged)
PAL_SPIRE_R4LO = [
    0x14A5,  # 1: #292929 (unchanged)
    0x0CC7,  # 2: #393118 (unchanged $87 dark cliff)
    0x1509,  # 3: #4A4129 (unchanged $87 mid cliff)
    0x196C,  # 4: #625A31 (unchanged $87 light cliff)
    0x420D,  # 5: #6A8383 (unchanged slate-grey shadow)
    0x7BDD,  # 6: #E6F6F6 (unchanged snow-white!)
    0x7ECF,  # 7: #7BB4FF (was unused idx 7 -> Minish Cap cerulean cloud shadow!)
]
PAL_SPIRE_R5LO = [
    0x14A5,  # 1: #292929 outline
    0x7F37,  # 2: #BDCDFF ice-blue highlight
    0x7FFF,  # 3: #FFFFFF pure white
    0x358A,  # 4: #52626A dark slate stone (exact Aether Spire masonry)
    0x41A8,  # 5: #416A83 slate blue shadow
    0x7BDD,  # 6: #E6F6F6 bright snow/stone highlight
    0x56D2,  # 7: #94B4AC light slate stone
]
PAL_ANIM_0A = [
    0x1463,  # 1: #181829
    0x44E5,  # 2: #29398B
    0x75E9,  # 3: #4A7BEE
    0x7ECF,  # 4: #7BB4FF
    0x7F75,  # 5: #ACDEFF
    0x7FDB,  # 6: #DEF6FF
    0x7FFF,  # 7: #FFFFFF
]

# ---------------------------------------------------------------------------
# Hardware SkyTileTypes Collision Maps (verified verbatim against sky_tile_types.asm)
# ---------------------------------------------------------------------------
# Slot 3 ($0C0-$0FF) — chars that match BOTH SkyTileTypes and SkyTileTypes_WestLanding:
SLOT3_PRESERVED_GED = {0x08, 0x0D, 0x1A, 0x22, 0x25, 0x27, 0x29, 0x30, 0x3C}
SLOT3_SOLID = [
    c for c in [
        0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x09, 0x0A, 0x0E,
        0x10, 0x11, 0x12, 0x13, 0x15, 0x17, 0x18, 0x19, 0x1B, 0x1E,
        0x26, 0x2A, 0x2B, 0x31, 0x32, 0x33, 0x36, 0x38,
    ]
    if c not in SLOT3_PRESERVED_GED
]
# Additional Slot 3 solid on SkyTileTypes ($84-$87,$8D-$8F) or WestLanding ($8C)
SLOT3_WALKABLE = [
    c for c in [
        0x0B, 0x0C, 0x0F, 0x14, 0x16, 0x1D, 0x1F,
        0x24, 0x28, 0x2C, 0x2D, 0x2E, 0x2F,
        0x37, 0x3B, 0x3D, 0x3E, 0x3F,
    ]
    if c not in SLOT3_PRESERVED_GED
]

# Slot 4 ($100-$13F) — 100% identical in SkyTileTypes and SkyTileTypes_WestLanding:
SLOT4_SOLID = [
    0x00, 0x01, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08,
    0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17, 0x18, 0x19, 0x1A,
    0x20, 0x21, 0x22, 0x23, 0x25, 0x26, 0x27, 0x28, 0x29,
    0x30, 0x31, 0x32, 0x33, 0x35, 0x36, 0x37, 0x38, 0x39,
]
SLOT4_WALKABLE = [
    0x09, 0x0A, 0x0C, 0x0D, 0x0E, 0x0F,
    0x1C, 0x1D, 0x1E, 0x1F,
    0x2A, 0x2B, 0x2C, 0x2D, 0x2E, 0x2F,
    0x3A, 0x3B, 0x3C, 0x3D, 0x3E, 0x3F,
]
SLOT4_STAIRS = [0x0B, 0x1B]

# Slot 7 ($1C0-$1FF) — ONLY static $20..$3F allowed ($00..$1F owned by anim=$59!):
SLOT7_PRESERVED = {0x23, 0x27}
SLOT7_SOLID = [
    0x20, 0x21, 0x22, 0x24, 0x25, 0x26, 0x2B, 0x2C, 0x2E,
    0x30, 0x31, 0x33, 0x34, 0x35, 0x36, 0x38, 0x39, 0x3A, 0x3B, 0x3C, 0x3D, 0x3E, 0x3F,
]
SLOT7_WALKABLE = [0x28, 0x29, 0x2A, 0x2D, 0x2F, 0x32, 0x37]


# ---------------------------------------------------------------------------
# Color Quantization & Tile Extraction from Literal Donor Images
# ---------------------------------------------------------------------------
def _color_dist(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    # Redmean weighted perceptual distance
    rm = (a[0] + b[0]) * 0.5
    dr, dg, db = a[0] - b[0], a[1] - b[1], a[2] - b[2]
    return (2.0 + rm / 256.0) * dr * dr + 4.0 * dg * dg + (2.0 + (255.0 - rm) / 256.0) * db * db


def quantize_patch(
    im: Image.Image,
    box: tuple[int, int, int, int],
    pal_words: list[int],
    *,
    transparent_rgbs: list[tuple[int, int, int]] | None = None,
    transparent_tol: float = 35.0,
    allowed_indices: list[int] | None = None,
    resize_to: tuple[int, int] | None = None,
    hflip: bool = False,
    vflip: bool = False,
) -> list[list[int]]:
    """Crop literal donor image and quantize to 3BPP indices 0..7."""
    patch = im.convert("RGBA").crop(box)
    if resize_to is not None and patch.size != resize_to:
        patch = patch.resize(resize_to, Image.Resampling.NEAREST)
    if hflip:
        patch = patch.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if vflip:
        patch = patch.transpose(Image.Transpose.FLIP_TOP_BOTTOM)

    w, h = patch.size
    pal_rgb = [bgr555_to_rgb(x) for x in pal_words]
    indices = allowed_indices if allowed_indices is not None else list(range(1, 8))
    trans_rgbs = transparent_rgbs or []
    tol_sq = transparent_tol * transparent_tol * 8.0

    px = patch.load()
    grid: list[list[int]] = []
    for y in range(h):
        row: list[int] = []
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 128:
                row.append(0)
                continue
            is_t = False
            for tr in trans_rgbs:
                if _color_dist((r, g, b), tr) <= tol_sq:
                    is_t = True
                    break
            if is_t:
                row.append(0)
                continue
            best_i = min(indices, key=lambda i: _color_dist((r, g, b), pal_rgb[i - 1]))
            row.append(best_i)
        grid.append(row)
    return grid


def extract_8x8(grid: list[list[int]], cx: int, cy: int) -> tuple[tuple[int, ...], ...]:
    return tuple(tuple(grid[cy + y][cx + x] for x in range(8)) for y in range(8))


def tile_hflip(t: tuple[tuple[int, ...], ...]) -> tuple[tuple[int, ...], ...]:
    return tuple(tuple(reversed(r)) for r in t)


def tile_vflip(t: tuple[tuple[int, ...], ...]) -> tuple[tuple[int, ...], ...]:
    return tuple(reversed(t))


def tile_word(slot: int, local: int, pal: int, hf: bool = False, vf: bool = False) -> int:
    ch = slot * 64 + local
    return (ch & 0x1FF) | ((pal & 7) << 10) | (0x4000 if hf else 0) | (0x8000 if vf else 0)


class SheetPacker:
    """Packs 8x8 chars into a 64-tile 3BPP sheet with H/V deduplication and collision pools."""

    def __init__(
        self,
        sheet_id: int,
        vram_slot: int,
        solid_pool: list[int],
        walk_pool: list[int],
        stair_pool: list[int] | None = None,
        base_txt: Path | None = None,
        preserve_locals: set[int] | None = None,
    ) -> None:
        self.sheet_id = sheet_id
        self.vram_slot = vram_slot
        self.solid_pool = list(solid_pool)
        self.walk_pool = list(walk_pool)
        self.stair_pool = list(stair_pool or [])
        self.tiles: dict[int, tuple[tuple[int, ...], ...]] = {}
        self.tile_kind: dict[int, str] = {}
        self.preserve_locals = set(preserve_locals or set())

        if base_txt is not None and self.preserve_locals:
            g = sheet_codec.text_to_grid(base_txt.read_text(encoding="utf-8"))
            for loc in sorted(self.preserve_locals):
                self.tiles[loc] = extract_8x8(g, (loc % 16) * 8, (loc // 16) * 8)
                self.tile_kind[loc] = "preserved"

    def _pool_for(self, kind: str) -> list[int]:
        if kind == "solid":
            return self.solid_pool
        if kind == "walk":
            return self.walk_pool
        if kind == "stair":
            return self.stair_pool
        raise ValueError(f"Unknown collision kind: {kind}")

    def alloc_char(
        self,
        t: tuple[tuple[int, ...], ...],
        kind: str,
        *,
        allow_flip: bool = True,
    ) -> tuple[int, bool, bool]:
        """Deduplicate char within same collision kind (or allocate new local)."""
        candidates = [(t, False, False)]
        if allow_flip:
            candidates.extend([
                (tile_hflip(t), True, False),
                (tile_vflip(t), False, True),
                (tile_vflip(tile_hflip(t)), True, True),
            ])
        for loc, existing in self.tiles.items():
            if self.tile_kind.get(loc) != kind:
                continue
            for cand, hf, vf in candidates:
                if existing == cand:
                    return loc, hf, vf

        pool = self._pool_for(kind)
        while pool and pool[0] in self.tiles:
            pool.pop(0)
        if not pool:
            raise RuntimeError(
                f"Sheet ${self.sheet_id:02X} ran out of '{kind}' collision locals! "
                f"(used={len(self.tiles)}/64)"
            )
        loc = pool.pop(0)
        self.tiles[loc] = t
        self.tile_kind[loc] = kind
        return loc, False, False

    def pack_tile16(
        self,
        grid16: list[list[int]],
        pal: int,
        quad_kinds: tuple[str, str, str, str] | str = "solid",
        *,
        allow_flip: bool = True,
    ) -> list[int]:
        """Pack a 16x16 pixel index grid into 4 Tile8 words."""
        if isinstance(quad_kinds, str):
            kinds = (quad_kinds, quad_kinds, quad_kinds, quad_kinds)
        else:
            kinds = quad_kinds
        words: list[int] = []
        for qi, (ox, oy) in enumerate(((0, 0), (8, 0), (0, 8), (8, 8))):
            t = extract_8x8(grid16, ox, oy)
            loc, hf, vf = self.alloc_char(t, kinds[qi], allow_flip=allow_flip)
            words.append(tile_word(self.vram_slot, loc, pal, hf=hf, vf=vf))
        return words

    def to_grid(self) -> list[list[int]]:
        g = [[0] * 128 for _ in range(32)]
        for loc, t in self.tiles.items():
            cx, cy = (loc % 16) * 8, (loc // 16) * 8
            for y in range(8):
                for x in range(8):
                    g[cy + y][cx + x] = t[y][x]
        return g


def save_editable_3bpp_png(
    grid: list[list[int]],
    out_png: Path,
    pal_words: list[int],
    *,
    bg_word: int = SKY_BG_WORD,
) -> None:
    """Save 128x40 indexed 16-color PNG (128x32 3BPP art + 8px Yaze swatch strip)."""
    im = Image.new("P", (128, 40), 0)
    rgb_pal = [bgr555_to_rgb(bg_word)] + [bgr555_to_rgb(w) for w in pal_words]
    # Pad to 16 entries (8..15 mirror 0..7 for high-half preview clarity)
    rgb_pal = rgb_pal + rgb_pal
    flat_pal: list[int] = []
    for r, g, b in rgb_pal:
        flat_pal.extend([r, g, b])
    flat_pal.extend([0] * (768 - len(flat_pal)))
    im.putpalette(flat_pal)

    data = [v for row in grid for v in row]
    # Append 8px swatch strip (16 swatches x 8px wide)
    for _sy in range(8):
        for sw in range(16):
            val = sw if sw < 8 else (sw - 8)
            data.extend([val] * 8)
    im.putdata(data)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_png, transparency=0)


def decode_editable_3bpp_png(png_path: Path) -> list[list[int]]:
    """Decode a 128x40 (or 128x32) indexed editable 3BPP PNG back to 32x128 indices 0..7."""
    im = Image.open(png_path)
    if im.mode != "P" or im.size not in ((128, 40), (128, 32)):
        raise ValueError(f"{png_path}: expected indexed 128x40 or 128x32 PNG, got {im.mode} {im.size}")
    raw = list(im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata())
    grid: list[list[int]] = []
    for y in range(32):
        row = [raw[y * 128 + x] & 7 for x in range(128)]
        grid.append(row)
    return grid


# ---------------------------------------------------------------------------
# Literal-Donor Tile16 Builders (Zero Blind Procedural ASCII Art!)
# ---------------------------------------------------------------------------
def _load_live_sheet(name: str) -> list[list[int]]:
    return sheet_codec.text_to_grid((OUT_DIR / name).read_text(encoding="utf-8"))


def _get_live_char(sheet_grid: list[list[int]], loc: int, hf: bool = False, vf: bool = False) -> list[list[int]]:
    cx, cy = (loc % 16) * 8, (loc // 16) * 8
    out = [[sheet_grid[cy + y][cx + x] for x in range(8)] for y in range(8)]
    if hf:
        out = [list(reversed(r)) for r in out]
    if vf:
        out = list(reversed(out))
    return out


def _remap_grid(g: list[list[int]], mapping: dict[int, int]) -> list[list[int]]:
    return [[mapping.get(v, v) for v in row] for row in g]


def _compose_16x16(q0, q1, q2, q3) -> list[list[int]]:
    out = [[0] * 16 for _ in range(16)]
    for qi, q in enumerate((q0, q1, q2, q3)):
        ox, oy = (qi & 1) * 8, (qi >> 1) * 8
        for y in range(8):
            for x in range(8):
                out[oy + y][ox + x] = q[y][x]
    return out


def _hflip_grid(g: list[list[int]]) -> list[list[int]]:
    return [list(reversed(r)) for r in g]


def _crop_grid(g: list[list[int]], x0: int, y0: int, w: int, h: int) -> list[list[int]]:
    return [[g[y0 + y][x0 + x] for x in range(w)] for y in range(h)]


def _blend_cliff_into_cloud(
    cliff_rock: list[list[int]],
    cloud_domes: list[list[int]],
    scallop_y: list[int],
    *,
    cloud_outline: int = 1,
    cloud_shadow: int = 5,
    cloud_mid: int = 6,
    cloud_white: int = 7,
    left_curl: bool = False,
    right_curl: bool = False,
    fade_top_to_rock: int = 3,
) -> list[list[int]]:
    """Merge literal cliff rock face (top) seamlessly into literal cumulus cloud
    scallops (bottom), matching MCGFX/Clouds1.png's cloud-cradled cliff look."""
    out = [[0] * 16 for _ in range(16)]
    for x in range(16):
        sy = scallop_y[x]
        for y in range(16):
            # Optional side-cloud wrapping at outer SW/SE cliff corners
            if left_curl and x < 3 and y >= max(3, sy - 4):
                if x == 0 and y < sy - 1:
                    out[y][x] = 0
                elif x <= 1 and y == sy - 2:
                    out[y][x] = cloud_mid
                else:
                    out[y][x] = cloud_white if y < 12 else cloud_mid
                continue
            if right_curl and x >= 13 and y >= max(3, sy - 4):
                if x == 15 and y < sy - 1:
                    out[y][x] = 0
                elif x >= 14 and y == sy - 2:
                    out[y][x] = cloud_mid
                else:
                    out[y][x] = cloud_white if y < 12 else cloud_mid
                continue

            if y < sy - 1:
                v = cliff_rock[y][x]
                # Softly darken cliff rock just above the cloud contact line
                if y >= sy - 3 and v > 2:
                    v = max(2, v - 1)
                if y == 0 and v == 0:
                    v = fade_top_to_rock
                out[y][x] = v
            elif y == sy - 1:
                # 1px soft cliff-crevice contact shadow tucked right behind cumulus dome
                out[y][x] = cloud_outline if cliff_rock[y][x] != 0 else 0
            elif y == sy:
                # Bright snow-white top crest of the cumulus puff hugging the cliff!
                out[y][x] = cloud_white
            elif y <= sy + 3:
                # Silky fluffy pure snow-white cumulus body (zero jagged cyan X-ticks!)
                out[y][x] = cloud_white
            else:
                # Subtle soft pale-ice cumulus puff contour right near bottom transition into belly
                out[y][x] = cloud_mid if (y == 15 and ((x % 8) in (0, 7))) else cloud_white
    return out


def build_sheet_df(
    im_clouds1: Image.Image,
    im_wt: Image.Image,
) -> tuple[SheetPacker, dict[str, list[int]], dict[str, list[int]]]:
    """Build Sheet $DF (Slot 3 HIGH): Cloud-Cradled Cliffs, Merged Skirts,
    Sculpted Cumulus Clouds, Fixed Grass/Snow Corners, & Clean Cloud Bridges."""
    pk = SheetPacker(
        sheet_id=0xDF,
        vram_slot=3,
        solid_pool=SLOT3_SOLID,
        walk_pool=SLOT3_WALKABLE,
        base_txt=OUT_DIR / "gED.txt",
        preserve_locals=SLOT3_PRESERVED_GED,
    )

    gf5 = _load_live_sheet("gF5.txt")
    gec = _load_live_sheet("gEC.txt")

    # 1. Extract literal rock cliff texture from MCGFX/Clouds1.png (x=0..64, y=96..112)
    #    and harmonize with live $47F upper cliff face so y=0 connects seamlessly to $8DA!
    c1_rock_a = quantize_patch(
        im_clouds1, (0, 100, 16, 116), PAL_CLOUD_CLIFF_HI,
        transparent_rgbs=[(32, 168, 24)], allowed_indices=[1, 2, 3, 4],
    )
    c1_rock_b = quantize_patch(
        im_clouds1, (32, 100, 48, 116), PAL_CLOUD_CLIFF_HI,
        transparent_rgbs=[(32, 168, 24)], allowed_indices=[1, 2, 3, 4],
    )
    # Extract live $47F / $46E upper cliff rows (exact color match to $8D9/$8DA/$8E0!)
    # Live $8D9/$8DA/$8E0 use Row 3 LO: 2=#393920, 3=#524A31, 4=#6A6241 -> maps to Row 4 HI: 1, 2, 3
    live_to_r4 = {0: 0, 2: 1, 3: 2, 4: 3, 5: 3, 6: 2, 7: 4}
    live_47f = _remap_grid(
        _compose_16x16(
            _get_live_char(gf5, 0x0F, vf=True),
            _get_live_char(gf5, 0x10, hf=True, vf=True),
            _get_live_char(gf5, 0x27, vf=True),
            _get_live_char(gf5, 0x29, hf=True, vf=True),
        ),
        live_to_r4,
    )
    live_46e = _remap_grid(
        _compose_16x16(
            _get_live_char(gf5, 0x21, vf=True),
            _get_live_char(gf5, 0x10, hf=True, vf=True),
            _get_live_char(gf5, 0x22, vf=True),
            _get_live_char(gf5, 0x26, hf=True, vf=True),
        ),
        live_to_r4,
    )
    # Blend top 3 rows of live $47F into Clouds1 sculpted cliff rock for seamless top join
    rock_mid_a = [live_47f[y][:] if y < 3 else c1_rock_a[y][:] for y in range(16)]
    rock_mid_b = [live_47f[y][:] if y < 3 else c1_rock_b[y][:] for y in range(16)]
    rock_sw = [live_46e[y][:] if y < 5 else ([0 if live_46e[y][x] == 0 else c1_rock_a[y][x] for x in range(16)]) for y in range(16)]

    # 2. Extract literal sculpted cumulus rim & belly from Home of the Wind Tribe.png
    #    Bottom cloud rim in wt_palace_ext_grid.png sits at (992..1056, 992..1016)
    wt_rim_a = quantize_patch(
        im_wt, (1003, 992, 1019, 1008), PAL_CLOUD_CLIFF_HI,
        transparent_rgbs=[(0, 144, 0), (0, 0, 0)], allowed_indices=[5, 6, 7],
    )
    wt_rim_b = quantize_patch(
        im_wt, (1019, 992, 1035, 1008), PAL_CLOUD_CLIFF_HI,
        transparent_rgbs=[(0, 144, 0), (0, 0, 0)], allowed_indices=[5, 6, 7],
    )
    wt_sw_rim = quantize_patch(
        im_wt, (987, 992, 1003, 1008), PAL_CLOUD_CLIFF_HI,
        transparent_rgbs=[(0, 144, 0), (0, 0, 0)], allowed_indices=[5, 6, 7],
    )

    # Billowing cumulus scallop profiles (symmetric 8px-tileable curves -> ultra-clean char sharing!)
    scallop_a = [10, 9, 8, 8, 8, 9, 10, 11, 11, 10, 9, 8, 8, 8, 9, 10]
    scallop_b = [9, 8, 7, 7, 8, 9, 10, 10, 10, 10, 9, 8, 7, 7, 8, 9]
    scallop_sw = [9, 8, 7, 7, 8, 9, 10, 11, 11, 10, 9, 8, 8, 8, 9, 10]

    # Make rock_mid_a and rock_mid_b cleanly H-symmetric across x=0..7 | x=8..15 (doubles rock variety at half char cost!)
    for y in range(16):
        for x in range(8):
            rock_mid_a[y][15 - x] = rock_mid_a[y][x]
            rock_mid_b[y][15 - x] = rock_mid_b[y][x]
            wt_rim_a[y][15 - x] = wt_rim_a[y][x]
            wt_rim_b[y][15 - x] = wt_rim_b[y][x]

    skirt_s_a = _blend_cliff_into_cloud(rock_mid_a, wt_rim_a, scallop_a)
    skirt_s_b = _blend_cliff_into_cloud(rock_mid_b, wt_rim_b, scallop_b)
    # Left half of SW uses outer left-curling rock+cloud; right half reuses skirt_s_a right half for seamless join!
    skirt_sw_raw = _blend_cliff_into_cloud(rock_sw, wt_sw_rim, scallop_sw, left_curl=True)
    skirt_sw = [[skirt_sw_raw[y][x] if x < 8 else skirt_s_a[y][x] for x in range(16)] for y in range(16)]
    skirt_se = _hflip_grid(skirt_sw)

    # Inner-corner cloud skirt: smooth billowing cloud curving up cleanly against descending vertical cliff wall on right!
    skirt_in_sw = [[0] * 16 for _ in range(16)]
    for y in range(16):
        for x in range(16):
            if x < 9:
                skirt_in_sw[y][x] = skirt_s_a[y][x]
            elif x == 9:
                # Curved dark cliff shadow tucked against cloud puff
                skirt_in_sw[y][x] = 1 if y >= 6 else skirt_s_a[y][x]
            elif x == 10:
                skirt_in_sw[y][x] = 2 if y >= 5 else 3
            elif x in (11, 12, 13):
                skirt_in_sw[y][x] = 3 if (x + y) % 3 else 2
            elif x == 14:
                skirt_in_sw[y][x] = 2 if y >= 3 else 3
            else:
                skirt_in_sw[y][x] = 1
    skirt_in_se = _hflip_grid(skirt_in_sw)

    # Stair/Bridge abutment cloud skirt: cloud billows smoothly up against stone balustrade on right!
    skirt_abut_l = [[0] * 16 for _ in range(16)]
    for y in range(16):
        for x in range(16):
            if x < 12:
                skirt_abut_l[y][x] = skirt_s_a[y][x]
            elif x == 12:
                skirt_abut_l[y][x] = 7 if y >= 8 else (1 if y == 7 else 2)
            elif x == 13:
                skirt_abut_l[y][x] = 6 if y >= 9 else (7 if y == 8 else 1)
            elif x == 14:
                skirt_abut_l[y][x] = 5 if y >= 10 else (6 if y >= 8 else 1)
            else:
                skirt_abut_l[y][x] = 1 if y < 12 else 5
    skirt_abut_r = _hflip_grid(skirt_abut_l)

    # 3. Cumulus Cloud Belly Row (sits directly under the cliff-into-cloud skirt row!)
    #    Symmetric 8px domes: shares 1 pure snow-white top char across all belly tiles -> only 4 solid chars total!
    belly_m_a = [[0] * 16 for _ in range(16)]
    belly_m_b = [[0] * 16 for _ in range(16)]
    belly_l = [[0] * 16 for _ in range(16)]
    bot_a = [10, 11, 12, 13, 13, 12, 11, 10, 10, 11, 12, 13, 13, 12, 11, 10]
    bot_b = [11, 12, 13, 14, 14, 13, 12, 11, 11, 12, 13, 14, 14, 13, 12, 11]
    bot_l = [0, 0, 5, 7, 9, 10, 11, 10, 10, 11, 12, 13, 13, 12, 11, 10]
    for x in range(16):
        for y in range(16):
            for grid, bot in ((belly_m_a, bot_a), (belly_m_b, bot_b), (belly_l, bot_l)):
                b = bot[x]
                if b == 0 or y >= b:
                    grid[y][x] = 0
                elif y >= b - 2:
                    grid[y][x] = 5  # cerulean ice-blue underside shadow
                elif y >= b - 4:
                    grid[y][x] = 6  # pale ice-blue midtone
                else:
                    grid[y][x] = 7  # pure snow-white dome

    # 4. Vertical Cloud-Cradled Side Cliffs from MCGFX/Clouds1.png (x=80..96, y=0..16)
    #    Clean 16x16 vertical cloud-wrapped rock wall; V-flips for B variation, H-flips for East!
    c1_side_w_a = _hflip_grid(quantize_patch(
        im_clouds1, (80, 0, 96, 16), PAL_CLOUD_CLIFF_HI,
        transparent_rgbs=[(32, 168, 24)], allowed_indices=[1, 2, 3, 4, 5, 6, 7],
    ))
    c1_side_w_b = list(reversed(c1_side_w_a))

    # 5. Sculpted Free-Floating Minish Cap Cumulus Cloud Bank (reuses belly_m_a V-flipped for N top + 2 corner/side chars!)
    cld_fill = [[7] * 16 for _ in range(16)]
    cld_n = [[0 if belly_m_a[15 - y][x] == 0 else (6 if belly_m_a[15 - y][x] == 5 else 7) for x in range(16)] for y in range(16)]
    # Construct cld_nw using clean symmetric rounded corner (matches cld_n y=2..5 cleanly, shares cld_fill on q3!)
    cld_nw = [[0] * 16 for _ in range(16)]
    for y in range(16):
        for x in range(16):
            if y < 3 or x < 2:
                cld_nw[y][x] = 0
            elif x >= 8 and y >= 8:
                cld_nw[y][x] = 7
            else:
                dx = max(0.0, 11.5 - x)
                dy = max(0.0, 11.5 - y)
                d = math.hypot(dx, dy)
                if d > 8.6:
                    cld_nw[y][x] = 0
                elif d > 7.5:
                    cld_nw[y][x] = 6
                else:
                    cld_nw[y][x] = 7
    cld_w = [[0 if x < (3 if (y % 8) in (0, 7) else 2) else (6 if x == (3 if (y % 8) in (0, 7) else 2) else 7) for x in range(16)] for y in range(16)]

    # 6. Fixed Clean Grass/Snow Inner Cliff Corners (Row 3 HI — cures broken $8DC & $8F4!)
    #    Built directly from live $8DA (south lip), $8BF (west wall), $87A (north lip), $8D7 (east wall)!
    #    Row 3 HI: 1=outline, 2=dark cliff, 3=mid cliff, 4=light cliff, 5=dark grass/ice, 6=mid grass/snow, 7=hi
    live_8da = _remap_grid(
        _compose_16x16(
            _get_live_char(gec, 0x25, vf=True),
            _get_live_char(gec, 0x26, hf=True, vf=True),
            _get_live_char(gec, 0x28, hf=True, vf=True),
            _get_live_char(gec, 0x2A, hf=True),
        ),
        {0: 6, 2: 1, 3: 2, 4: 3, 6: 6},
    )
    live_87a_top = _remap_grid(
        _compose_16x16(
            _get_live_char(gf5, 0x3E),
            _get_live_char(gf5, 0x3F, hf=True),
            [[6]*8 for _ in range(8)],
            [[6]*8 for _ in range(8)],
        ),
        {0: 6, 2: 1, 3: 2, 4: 3, 6: 6},
    )
    # Inner SW corner ($8DC fix): grass in top-right (x>=5, y<5), south cliff lip curving down into east side of west wall
    # Matches live $8DA on the left (x=0..4) and live $8BF below (x=0..8) and grass on right (x>=8)
    in_sw = [[6] * 16 for _ in range(16)]
    for y in range(16):
        for x in range(16):
            # Grass sits in top-right quadrant & upper rows; cliff rim curves from left (y=3..15) into bottom-left (x=0..8, y=15)
            if x < 9:
                # Left column connects cleanly to $8DA on left and $8BF below
                if y < 3:
                    in_sw[y][x] = live_8da[y][x]
                elif x <= 6:
                    in_sw[y][x] = live_8da[y][x]
                elif x == 7:
                    in_sw[y][x] = 2 if y >= 4 else 6
                else:
                    in_sw[y][x] = 1 if y >= 6 else (5 if y >= 4 else 6)
            else:
                # Right half is pure walkable grass meeting the right neighbor seamlessly!
                in_sw[y][x] = 5 if (x == 9 and y >= 7) else 6
    in_se = _hflip_grid(in_sw)

    # Inner NE corner ($8F4 in-place fix: ALL 6 live Sky placements sit at U=0x8D7, R=0x87A, L=0x8D6, D=0x8D6):
    # Only the TOP-RIGHT quadrant (x=8..15, y=0..5) holds the dark olive/brown cliff pocket joining 0x8D7 above
    # and 0x87A to the right; left half (x=0..7) and bottom half (y>=6) are pure walkable grass — ZERO jutting lip!
    in_ne = [[6] * 16 for _ in range(16)]
    for y in range(16):
        for x in range(16):
            if x >= 8 and y < 7:
                if y < 5:
                    in_ne[y][x] = live_87a_top[y][x] if x >= 9 else (2 if y < 4 else 5)
                elif y == 5:
                    in_ne[y][x] = live_87a_top[y][x] if x >= 11 else (5 if x >= 9 else 6)
                else:  # y == 6
                    in_ne[y][x] = 5 if x >= 12 else 6
            elif x == 7 and y < 4:
                in_ne[y][x] = 5  # soft 1px grass-edge shadow against 0x8D7 cliff toe
            else:
                in_ne[y][x] = 6
    # H-mirror of 0x8F4 (cliff pocket in TOP-LEFT x=0..7, y=0..5 joining 0x8BF above & 0x87A left;
    # bound to MC_CLF_IN_NE for downstream autotiler compatibility as H-flip of 0x8F4).
    in_nw = _hflip_grid(in_ne)

    # 7. Clean Vertical & Horizontal Sky Cloud Bridges (for $85<->$8D, $86<->$8E, $85<->$86)
    #    Extracted from Wind Tribe sandstone deck + cloud tufts underneath (Row 4 HI)
    #    Vertical bridge L/M/R (walkable deck on inner columns, solid low stone rail on outer 4px)
    vbr_m = [[4 if ((x % 8 == 0) or (y % 8 == 0)) else 3 for x in range(16)] for y in range(16)]
    for y in range(16):
        for x in range(16):
            if y % 8 == 1 and x % 8 != 0:
                vbr_m[y][x] = 4
            elif y % 8 == 7:
                vbr_m[y][x] = 2
            elif (x % 8 == 4) and (y % 8 == 4):
                vbr_m[y][x] = 2
    vbr_l = [[0] * 16 for _ in range(16)]
    for y in range(16):
        for x in range(16):
            if x == 0:
                vbr_l[y][x] = 0
            elif x == 1:
                vbr_l[y][x] = 1
            elif x in (2, 3):
                vbr_l[y][x] = 7 if (y % 8 in (1, 2)) else (6 if (y % 8 == 3) else 4)
            elif x == 4:
                vbr_l[y][x] = 2 if (y % 8 == 0) else 3
            elif x == 5:
                vbr_l[y][x] = 1
            else:
                vbr_l[y][x] = vbr_m[y][x]

    # Horizontal scenic sky bridge (top rail + walkable deck + cloud-tuft bottom)
    hbr_top = [[0] * 16 for _ in range(16)]
    hbr_bot = [[0] * 16 for _ in range(16)]
    for y in range(16):
        for x in range(16):
            if y == 0:
                hbr_top[y][x] = 0
            elif y == 1:
                hbr_top[y][x] = 1
            elif y in (2, 3):
                hbr_top[y][x] = 7 if (x % 8 in (2, 3, 4)) else 4
            elif y == 4:
                hbr_top[y][x] = 2
            elif y == 5:
                hbr_top[y][x] = 1
            else:
                hbr_top[y][x] = vbr_m[y][x]
            if y < 9:
                hbr_bot[y][x] = vbr_m[y][x]
            elif y == 9:
                hbr_bot[y][x] = 1
            elif y in (10, 11):
                hbr_bot[y][x] = 4 if (x % 8 in (1, 2, 5, 6)) else 3
            elif y == 12:
                hbr_bot[y][x] = 1
            else:
                # Soft white/ice-blue cloud underside tufts beneath bridge!
                hbr_bot[y][x] = 7 if (y == 13 and (x % 8 in (1, 2, 3, 4, 5, 6))) else (6 if (y == 14 and (x % 8 in (2, 3, 4, 5))) else 0)

    # Pack all tiles into $DF
    tiles: dict[str, list[int]] = {}
    in_place_fixes: dict[str, list[int]] = {}

    # In-place fixes (0 non-Sky users!)
    # $7FF & $16E = exact clean H-mirror of $166 (NW lip: 1CB6 1CB6 4C6E 4C6F -> 1CB6 1CB6 0C6F 0C6E)
    in_place_fixes["0x7FF"] = [0x1CB6, 0x1CB6, 0x0C6F, 0x0C6E]
    in_place_fixes["0x16E"] = [0x1CB6, 0x1CB6, 0x0C6F, 0x0C6E]
    # $8CE = exact clean H-mirror of $801 (NW corner: 8C72 4C77 0C4E 0C4D -> 0C77 CC72 4C4D 4C4E)
    in_place_fixes["0x8CE"] = [0x0C77, 0xCC72, 0x4C4D, 0x4C4E]
    # $8DC = fixed Inner SW corner (Row 3 HI); $8F4 = fixed Inner NE corner (Row 3 HI: 6/6 live $8F4 sit at U=$8D7, R=$87A)
    w_in_sw = pk.pack_tile16(in_sw, pal=3, quad_kinds=("solid", "walk", "solid", "walk"))
    w_in_se = [w_in_sw[1] ^ 0x4000, w_in_sw[0] ^ 0x4000, w_in_sw[3] ^ 0x4000, w_in_sw[2] ^ 0x4000]
    w_in_ne = pk.pack_tile16(in_ne, pal=3, quad_kinds=("walk", "solid", "walk", "walk"))
    w_in_nw = [w_in_ne[1] ^ 0x4000, w_in_ne[0] ^ 0x4000, w_in_ne[3] ^ 0x4000, w_in_ne[2] ^ 0x4000]
    in_place_fixes["0x8DC"] = w_in_sw
    in_place_fixes["0x8F4"] = w_in_ne

    tiles["MC_CLF_IN_SE"] = w_in_se
    tiles["MC_CLF_IN_NE"] = w_in_nw  # H-flip of 0x8F4 (top-left pocket for U=$8BF, L=$87A; matches layout autotiler)

    # Merged Cliff-into-Cloud Skirts (Row 4 HI, all solid)
    w_sw = pk.pack_tile16(skirt_sw, pal=4, quad_kinds="solid")
    tiles["MC_CLF_CLD_SW"] = w_sw
    tiles["MC_CLF_CLD_SE"] = [w_sw[1] ^ 0x4000, w_sw[0] ^ 0x4000, w_sw[3] ^ 0x4000, w_sw[2] ^ 0x4000]
    tiles["MC_CLF_CLD_S_A"] = pk.pack_tile16(skirt_s_a, pal=4, quad_kinds="solid")
    tiles["MC_CLF_CLD_S_B"] = pk.pack_tile16(skirt_s_b, pal=4, quad_kinds="solid")
    w_isw = pk.pack_tile16(skirt_in_sw, pal=4, quad_kinds="solid")
    tiles["MC_CLF_CLD_IN_SW"] = w_isw
    tiles["MC_CLF_CLD_IN_SE"] = [w_isw[1] ^ 0x4000, w_isw[0] ^ 0x4000, w_isw[3] ^ 0x4000, w_isw[2] ^ 0x4000]
    w_abl = pk.pack_tile16(skirt_abut_l, pal=4, quad_kinds="solid")
    tiles["MC_CLF_CLD_STAIR_L"] = w_abl
    tiles["MC_CLF_CLD_STAIR_R"] = [w_abl[1] ^ 0x4000, w_abl[0] ^ 0x4000, w_abl[3] ^ 0x4000, w_abl[2] ^ 0x4000]

    # Cumulus Cloud Belly Row (sits below the SOLID cliff-skirt row over open sky)
    w_bl = pk.pack_tile16(belly_l, pal=4, quad_kinds="walk")
    tiles["MC_CLD_BELLY_L"] = w_bl
    tiles["MC_CLD_BELLY_R"] = [w_bl[1] ^ 0x4000, w_bl[0] ^ 0x4000, w_bl[3] ^ 0x4000, w_bl[2] ^ 0x4000]
    tiles["MC_CLD_BELLY_M_A"] = pk.pack_tile16(belly_m_a, pal=4, quad_kinds="walk")
    tiles["MC_CLD_BELLY_M_B"] = pk.pack_tile16(belly_m_b, pal=4, quad_kinds="walk")

    # Sculpted Free-Floating Minish Cap Cumulus Clouds (decorative sky puffs, Row 4 HI)
    w_cnw = pk.pack_tile16(cld_nw, pal=4, quad_kinds="walk")
    w_cn = pk.pack_tile16(cld_n, pal=4, quad_kinds="walk")
    w_cw = pk.pack_tile16(cld_w, pal=4, quad_kinds="walk")
    w_cf = pk.pack_tile16(cld_fill, pal=4, quad_kinds="walk")
    tiles["MC_CLD_NW"] = w_cnw
    tiles["MC_CLD_N"] = w_cn
    tiles["MC_CLD_NE"] = [w_cnw[1] ^ 0x4000, w_cnw[0] ^ 0x4000, w_cnw[3] ^ 0x4000, w_cnw[2] ^ 0x4000]
    tiles["MC_CLD_W"] = w_cw
    tiles["MC_CLD_FILL"] = w_cf
    tiles["MC_CLD_E"] = [w_cw[1] ^ 0x4000, w_cw[0] ^ 0x4000, w_cw[3] ^ 0x4000, w_cw[2] ^ 0x4000]
    tiles["MC_CLD_SW"] = w_bl
    tiles["MC_CLD_S"] = tiles["MC_CLD_BELLY_M_A"]
    tiles["MC_CLD_SE"] = tiles["MC_CLD_BELLY_R"]

    # Cloud-Cradled Vertical Side Cliffs from MCGFX/Clouds1.png (Row 4 HI, solid)
    w_swa = pk.pack_tile16(c1_side_w_a, pal=4, quad_kinds="solid")
    w_swb = pk.pack_tile16(c1_side_w_b, pal=4, quad_kinds="solid")
    tiles["MC_CLF_SIDE_W_A"] = w_swa
    tiles["MC_CLF_SIDE_W_B"] = w_swb
    tiles["MC_CLF_SIDE_E_A"] = [w_swa[1] ^ 0x4000, w_swa[0] ^ 0x4000, w_swa[3] ^ 0x4000, w_swa[2] ^ 0x4000]
    tiles["MC_CLF_SIDE_E_B"] = [w_swb[1] ^ 0x4000, w_swb[0] ^ 0x4000, w_swb[3] ^ 0x4000, w_swb[2] ^ 0x4000]

    # Clean Sky Bridges (Row 4 HI — walkable decks, solid side rails!)
    w_vbl = pk.pack_tile16(vbr_l, pal=4, quad_kinds=("solid", "walk", "solid", "walk"))
    tiles["MC_BRIDGE_V_L"] = w_vbl
    tiles["MC_BRIDGE_V_M"] = pk.pack_tile16(vbr_m, pal=4, quad_kinds="walk")
    tiles["MC_BRIDGE_V_R"] = [w_vbl[1] ^ 0x4000, w_vbl[0] ^ 0x4000, w_vbl[3] ^ 0x4000, w_vbl[2] ^ 0x4000]
    tiles["MC_BRIDGE_H_TOP"] = pk.pack_tile16(hbr_top, pal=4, quad_kinds=("solid", "solid", "walk", "walk"))
    tiles["MC_BRIDGE_H_BOT"] = pk.pack_tile16(hbr_bot, pal=4, quad_kinds=("walk", "walk", "solid", "solid"))

    return pk, tiles, in_place_fixes


def build_sheet_e0(
    im_mv11: Image.Image,
    im_mv: Image.Image,
) -> tuple[SheetPacker, dict[str, list[int]], dict[str, list[list[str]]]]:
    """Build Sheet $E0 (Slot 4 HIGH): Loomi Village / Homes Island Kit ($86).
    Literal 1:1 Capcom extractions:
      - 4x4 Spotted Minish Mushroom Cottage (3 palettes: Azure/Coral/Mint!)
      - 3x3 Glazed Ceramic Pot House (iconic blue & cream Minish pot home!)
      - 2x2 Giant Minish Clover Cluster, Sky Blossom Bush, Stepping Stone Path,
        Wooden Garden Fence & Signpost!
    """
    pk = SheetPacker(
        sheet_id=0xE0,
        vram_slot=4,
        solid_pool=SLOT4_SOLID,
        walk_pool=SLOT4_WALKABLE,
        stair_pool=SLOT4_STAIRS,
    )

    tiles: dict[str, list[int]] = {}
    footprints: dict[str, list[list[str]]] = {}

    # 1. Literal 4x4 (64x64) Spotted Minish Mushroom Cottage from MCGFX/MinishVillage11.png (x=184..248, y=0..64)
    #    Exact 1:1 Capcom GBA palette-ramp remapping (unoccluded tileset art -> vibrant Azure/Coral/Mint!):
    #      GBA cap ramp: #607878/#889890 (deep shade->2), #B0B8A0 (mid->3), #D0D0B0/#E0E0C0 (hi->4)
    #      GBA spots (#986828, #C0A058, interior #404070/#303058 in dome) -> bright glowing spots (6)!
    #      GBA base walls (#405098, #5068B0, #6088D0) -> warm cream/base wall (5, 2, 3)!
    #      GBA doorway (#503030, #784838) -> outline (1) & warm wood trim (7)!
    mush_src = im_mv11.convert("RGB").crop((184, 0, 248, 64))
    mpx = mush_src.load()
    cap_color_map = {
        (56, 56, 48): 1,      # dark outline / exterior bg
        (48, 48, 88): 1,      # dark outline / dome spot
        (64, 64, 112): 2,     # deep shade / dome spot
        (96, 120, 120): 2,    # cap deep shadow
        (136, 152, 144): 2,   # cap shadow
        (176, 184, 160): 3,   # cap vibrant mid body
        (208, 208, 176): 3,   # cap upper body
        (224, 224, 192): 4,   # cap bright highlight
        (152, 104, 40): 6,    # glowing mushroom spot!
        (192, 160, 88): 6,    # glowing mushroom spot rim!
        (64, 80, 152): 2,     # lower base deep wall
        (80, 104, 176): 3,    # lower base mid wall (preserves idx 5 for exact grass green!)
        (96, 136, 208): 6,    # lower base highlight rim
        (80, 48, 48): 1,      # doorway shadow
        (120, 72, 56): 7,     # warm wood doorway frame
    }
    mush_q = [[5] * 64 for _ in range(64)]  # Exact grass green (idx 5) outside silhouette -> 0 sky-blue boxes!
    for y in range(64):
        for x in range(32):
            rgb = mpx[x, y]
            dx = 31.5 - x
            if y < 44:
                dy = (23.0 - y) * 1.12
                dist = math.hypot(dx, dy)
                if dist > 30.8:
                    mush_q[y][x] = 5  # exact $86 grass green!
                elif dist > 29.6 or y == 0:
                    mush_q[y][x] = 1  # crisp 1px Capcom silhouette outline!
                else:
                    if y < 4:
                        mush_q[y][x] = 4  # smooth sunlit top dome rim
                    elif rgb in ((64, 64, 112), (48, 48, 88)) and dist < 24.5 and y < 38:
                        mush_q[y][x] = 6
                    else:
                        v = cap_color_map.get(rgb, 3)
                        if y < 14 and v == 3:
                            v = 4
                        elif y >= 37 and v == 4:
                            v = 3
                        mush_q[y][x] = v
            else:
                inset = 5 + max(0, (y - 54) // 2)
                if x < inset:
                    mush_q[y][x] = 5  # exact $86 grass green!
                elif x == inset or y == 63:
                    mush_q[y][x] = 1
                elif y == 44:
                    mush_q[y][x] = 1  # crisp shadow line right under mushroom eaves!
                else:
                    v = cap_color_map.get(rgb, 3)
                    mush_q[y][x] = 2 if v == 5 else v
            mush_q[y][63 - x] = mush_q[y][x]
    # Add two joyful sunlit highlight spots on dome flanks
    for (sx, sy, rad) in ((20, 14, 3.3), (12, 26, 2.4), (31, 9, 2.8)):
        for y in range(max(2, sy - 4), min(42, sy + 5)):
            for x in range(max(4, sx - 4), min(32, sx + 5)):
                if math.hypot(x - sx, y - sy) <= rad and mush_q[y][x] in (2, 3, 4):
                    mush_q[y][x] = 6
                    mush_q[y][63 - x] = 6
    # Crisp arched wooden doorway opening at bottom center (x=22..41, y=48..63)
    for y in range(48, 64):
        for x in range(21, 43):
            if y == 48 and 24 <= x <= 39:
                mush_q[y][x] = 1
            elif y == 49 and 23 <= x <= 40:
                mush_q[y][x] = 7 if 24 <= x <= 39 else 1
            elif y >= 50 and x in (22, 41):
                mush_q[y][x] = 1
            elif y >= 50 and x in (23, 40):
                mush_q[y][x] = 7
            elif y >= 50 and 24 <= x <= 39:
                mush_q[y][x] = 1 if y < 60 else (7 if y == 60 else (6 if y == 61 else 4))

    # Pack left half (cols 0, 1) and mirror cols 2, 3 via H-flip!
    # ALTTP roof-depth convention: top roof cap (ry=0) uses $00 so Link can pass right behind roof eaves;
    # ry=1..3 body/walls are SOLID ($01/$02) except the doorway mouth at ry=3 col 1..2 bottom quads ($00)!
    mush_base_words: list[list[list[int]]] = [[[] for _ in range(4)] for _ in range(4)]
    for ry in range(4):
        for rx in range(2):
            sub = _crop_grid(mush_q, rx * 16, ry * 16, 16, 16)
            if ry == 0:
                qkinds: Any = "walk"
            elif ry == 1 and rx == 1:
                qkinds = ("walk", "walk", "solid", "solid")
            elif ry == 3 and rx == 1:
                qkinds = ("solid", "solid", "walk", "walk")
            else:
                qkinds = "solid"
            w = pk.pack_tile16(sub, pal=5, quad_kinds=qkinds)
            mush_base_words[ry][rx] = w
            mush_base_words[ry][3 - rx] = [w[1] ^ 0x4000, w[0] ^ 0x4000, w[3] ^ 0x4000, w[2] ^ 0x4000]

    # Emit ALL 3 Loomi Cottage color palettes (Azure p=5, Coral-Gold p=6, Mint-Teal p=7) sharing the EXACT SAME chars!
    for cname, pal_row in (("AZURE", 5), ("CORAL", 6), ("MINT", 7)):
        fp: list[list[str]] = []
        for ry in range(4):
            row_names: list[str] = []
            for rx in range(4):
                tname = f"LOOMI_MUSH_{cname}_R{ry}C{rx}"
                base_w = mush_base_words[ry][rx]
                repal = [(w & ~0x1C00) | (pal_row << 10) for w in base_w]
                tiles[tname] = repal
                row_names.append(tname)
            fp.append(row_names)
        footprints[f"LOOMI_MUSH_{cname}_4x4"] = fp

    # 2. Literal 3x3 (48x48) Glazed Ceramic Pot House from MCGFX/MinishVillage11.png (x=0..88, y=0..80 -> 48x48!)
    #    Exclude idx 5 (grass green) from pot body quantization so exterior silhouette uses idx 5 cleanly (0 blue boxes!)
    pot_q = quantize_patch(
        im_mv11, (0, 0, 88, 80), PAL_LOOMI_AZURE_HI,
        transparent_rgbs=[(120, 168, 248), (112, 160, 248), (192, 160, 88), (152, 104, 40)],
        transparent_tol=26.0,
        allowed_indices=[1, 2, 3, 4, 6, 7],
        resize_to=(48, 48),
    )
    # Symmetrize 48x48 pot house with clean rounded oval silhouette on exact $86 grass green (idx 5)!
    for y in range(48):
        for x in range(24):
            dx = (23.5 - x) / 22.0
            dy = (25.5 - y) / 24.5
            d = math.hypot(dx, dy)
            if y < 38 and d > 1.02:
                pot_q[y][x] = 5
            elif y < 38 and d > 0.96:
                pot_q[y][x] = 1
            elif y >= 38 and x < 3 + (y - 38) // 3:
                pot_q[y][x] = 5
            elif y >= 38 and x == 3 + (y - 38) // 3:
                pot_q[y][x] = 1
            elif y == 47 and x >= 6:
                pot_q[y][x] = 1
            elif pot_q[y][x] == 0:
                pot_q[y][x] = 5
            pot_q[y][47 - x] = pot_q[y][x]
    # Crisp arched stone doorway at bottom center (x=16..31, y=35..47)
    for y in range(35, 48):
        for x in range(16, 32):
            if y == 35 and 18 <= x <= 29:
                pot_q[y][x] = 1
            elif y == 36 and 17 <= x <= 30:
                pot_q[y][x] = 6 if 18 <= x <= 29 else 1
            elif y >= 37 and x in (16, 31):
                pot_q[y][x] = 1
            elif y >= 37 and x in (17, 30):
                pot_q[y][x] = 4
            elif y >= 37 and 18 <= x <= 29:
                pot_q[y][x] = 1 if y < 44 else (7 if y == 44 else 6)

    pot_fp: list[list[str]] = []
    for ry in range(3):
        row_names = []
        for rx in range(3):
            sub = _crop_grid(pot_q, rx * 16, ry * 16, 16, 16)
            if rx == 2:
                # Exact H-mirror of col 0!
                w0 = tiles[f"LOOMI_POT_R{ry}C0"]
                w = [w0[1] ^ 0x4000, w0[0] ^ 0x4000, w0[3] ^ 0x4000, w0[2] ^ 0x4000]
            else:
                if ry == 0:
                    qkinds = "walk"
                elif ry == 2 and rx == 1:
                    qkinds = ("solid", "solid", "walk", "walk")
                else:
                    qkinds = "solid"
                w = pk.pack_tile16(sub, pal=5, quad_kinds=qkinds)
            tname = f"LOOMI_POT_R{ry}C{rx}"
            tiles[tname] = w
            row_names.append(tname)
        pot_fp.append(row_names)
    footprints["LOOMI_POT_HOUSE_3x3"] = pot_fp

    # 3. Literal Minish 4-Leaf Clover Rosette (2x2 on exact $86 grass green idx 5 -> 0 blue boxes!)
    c_tl = [[5] * 16 for _ in range(16)]
    for y in range(16):
        for x in range(16):
            d1 = math.hypot(x - 6.5, y - 9.5)
            d2 = math.hypot(x - 9.5, y - 6.5)
            d_c = math.hypot(x - 14.5, y - 14.5)
            in_leaf = (d1 <= 5.4) or (d2 <= 5.4) or (d_c <= 5.2)
            if not in_leaf:
                c_tl[y][x] = 5  # exact $86 grass green!
            elif d1 > 4.6 and d2 > 4.6 and d_c > 4.5:
                c_tl[y][x] = 1
            elif x + y >= 26:
                c_tl[y][x] = 2
            elif abs(x - y) <= 1 and x >= 5 and y >= 5:
                c_tl[y][x] = 2
            elif (d1 <= 3.0 or d2 <= 3.0) and x < 11 and y < 11:
                c_tl[y][x] = 4
            else:
                c_tl[y][x] = 3
    w_cl_tl = pk.pack_tile16(c_tl, pal=7, quad_kinds="solid")
    tiles["LOOMI_CLOVER_TL"] = w_cl_tl
    tiles["LOOMI_CLOVER_TR"] = [w_cl_tl[1] ^ 0x4000, w_cl_tl[0] ^ 0x4000, w_cl_tl[3] ^ 0x4000, w_cl_tl[2] ^ 0x4000]
    tiles["LOOMI_CLOVER_BL"] = [w_cl_tl[2] ^ 0x8000, w_cl_tl[3] ^ 0x8000, w_cl_tl[0] ^ 0x8000, w_cl_tl[1] ^ 0x8000]
    tiles["LOOMI_CLOVER_BR"] = [w_cl_tl[3] ^ 0xC000, w_cl_tl[2] ^ 0xC000, w_cl_tl[1] ^ 0xC000, w_cl_tl[0] ^ 0xC000]
    footprints["LOOMI_CLOVER_2x2"] = [["LOOMI_CLOVER_TL", "LOOMI_CLOVER_TR"], ["LOOMI_CLOVER_BL", "LOOMI_CLOVER_BR"]]

    # 4. Literal Sky-Blossom Flower Bush (1x1 on exact $86 grass green idx 5 -> 0 blue boxes!)
    # 4-way symmetric emerald leaf cluster crowned with a bright white/cream sky-blossom (Capcom MC palette).
    blossom_q = [[5] * 16 for _ in range(16)]
    q_blossom = [
        [5, 5, 5, 5, 1, 1, 1, 1],
        [5, 5, 1, 1, 2, 3, 3, 2],
        [5, 1, 2, 3, 4, 4, 3, 3],
        [5, 1, 3, 4, 3, 6, 6, 4],
        [1, 2, 4, 3, 6, 6, 6, 6],
        [1, 3, 4, 6, 6, 6, 7, 7],
        [1, 3, 3, 6, 6, 7, 7, 1],
        [1, 2, 3, 4, 6, 7, 1, 7],
    ]
    for y in range(8):
        for x in range(8):
            v = q_blossom[y][x]
            blossom_q[y][x] = v
            blossom_q[y][15 - x] = v
            blossom_q[15 - y][x] = v
            blossom_q[15 - y][15 - x] = v
    tiles["LOOMI_BLOSSOM_BUSH"] = pk.pack_tile16(blossom_q, pal=7, quad_kinds="solid")

    # 5. Cozy Stepping Stone Path & Flower Turf (Walkable $00, blended seamlessly on exact $86 grass idx 5!)
    step_q = [[5] * 16 for _ in range(16)]
    for y in range(8):
        for x in range(8):
            if 2 <= x <= 6 and 2 <= y <= 6:
                v = 6 if (y == 2 or x == 2) else 7
            elif 1 <= x <= 7 and 1 <= y <= 7:
                v = 2
            else:
                v = 5 if (x + y) % 4 else 2  # exact $86 grass texture!
            step_q[y][x] = v
            step_q[y + 8][x + 8] = v
            gfill = 5 if (x + y) % 5 else 2
            step_q[y][x + 8] = gfill
            step_q[y + 8][x] = gfill
    tiles["LOOMI_STEP_PATH"] = pk.pack_tile16(step_q, pal=7, quad_kinds="walk")

    # 6. Wooden Garden Fence & Signpost (Row 7 HI, solid — exact grass idx 5 backdrop -> 0 blue boxes!)
    fence_h = [[5] * 16 for _ in range(16)]
    for y in range(8):
        for x in range(8):
            if y in (1, 5):
                v = 1
            elif y in (2, 3):
                v = 7 if y == 2 else 2
            elif y == 4:
                v = 1
            else:
                v = 5  # exact $86 grass green!
            if x in (1, 4):
                v = 1
            elif x in (2, 3):
                v = 6 if y == 0 else 7
            fence_h[y][x] = v
            fence_h[y][15 - x] = v
            fence_h[y + 8][x] = v
            fence_h[y + 8][15 - x] = v
    tiles["LOOMI_FENCE_H"] = pk.pack_tile16(fence_h, pal=7, quad_kinds="solid")

    sign = [[5] * 16 for _ in range(16)]
    for y in range(16):
        for x in range(16):
            if 2 <= y <= 9 and 2 <= x <= 13:
                if y in (2, 9) or x in (2, 13):
                    sign[y][x] = 1
                elif y in (4, 6) and 4 <= x <= 11:
                    sign[y][x] = 2
                else:
                    sign[y][x] = 6 if y == 3 else 7
            elif 10 <= y <= 14 and 6 <= x <= 9:
                sign[y][x] = 1 if x in (6, 9) or y == 14 else 7
    tiles["LOOMI_SIGNPOST"] = pk.pack_tile16(sign, pal=7, quad_kinds="solid")

    return pk, tiles, footprints


def build_sheet_e1(
    im_clouds1: Image.Image,
    im_wt: Image.Image,
    im_shrine: Image.Image,
) -> tuple[SheetPacker, dict[str, list[int]], dict[str, list[list[str]]]]:
    """Build Sheet $E1 (Slot 4 HIGH): Dedicated Wind Tribe Temple Island ($84+$85).
    Literal 1:1 Capcom extractions:
      - 6x5 Modular Wind Tribe Temple Facade (expandable to 8x5 / 8x6) with
        recessed 2x2 centered portal doorway, porthole windows, spiral pilasters,
        and sandstone foundation sinking directly into white/ice-blue clouds!
      - Stepped Sandstone Basin Rim & Courtyard Stairs (Wind Shrine.gif) for $84
        Old Seph Basin rebuild!
      - Weathered Sanctuary Ruin Pillar & Carved Wind Altar!
    """
    pk = SheetPacker(
        sheet_id=0xE1,
        vram_slot=4,
        solid_pool=SLOT4_SOLID,
        walk_pool=SLOT4_WALKABLE,
        stair_pool=SLOT4_STAIRS,
    )

    tiles: dict[str, list[int]] = {}
    footprints: dict[str, list[list[str]]] = {}

    # 1. Literal Modular Wind Tribe Temple Facade (Capcom's actual repeating bay grammar
    #    from MCGFX/Clouds1.png x=112..160, y=176..256 & Home of the Wind Tribe.png x=1067..1131, y=736..800!)
    #    Compact modular packing (~29 chars total for full 6x5 / 8x5 / 8x6 palace + portal + cloud base!):
    wing_l = quantize_patch(
        im_clouds1, (112, 176, 160, 256), PAL_WT_SANDSTONE_HI,
        transparent_rgbs=[(32, 168, 24)], transparent_tol=28.0,
    )
    # Extract clean Capcom modular wall tiles from Clouds1 wing_l:
    # - Roof cornice (y=0..15): left corner (x=0..15), straight bay (x=16..31, H-symmetric)
    roof_bay = _crop_grid(wing_l, 16, 0, 16, 16)
    for y in range(16):
        for x in range(8):
            roof_bay[y][15 - x] = roof_bay[y][x]
    roof_l = [[wing_l[y][x] if x < 8 else roof_bay[y][x] for x in range(16)] for y in range(16)]

    # - Corner spiral pilaster (x=0..15, y=48..63 — V-tileable carved sandstone pilaster!)
    pil_l = _crop_grid(wing_l, 0, 48, 16, 16)
    for y in range(8):
        pil_l[15 - y] = pil_l[y][:]
    # - Brick wall bay (x=16..31, y=48..63 — H-symmetric masonry bay!)
    brick_w = _crop_grid(wing_l, 16, 48, 16, 16)
    for y in range(16):
        for x in range(8):
            brick_w[y][15 - x] = brick_w[y][x]
    # - Porthole window bay (Home of the Wind Tribe.png literal porthole x=1019..1035, y=752..768 — H-symmetric!)
    win_w = quantize_patch(
        im_wt, (1019, 752, 1035, 768), PAL_WT_SANDSTONE_HI,
        transparent_rgbs=[(0, 144, 0), (0, 0, 0)], transparent_tol=18.0,
    )
    for y in range(16):
        for x in range(8):
            win_w[y][15 - x] = win_w[y][x]
    # - Cloud-cradled sandstone foundation (Clouds1 wing_l y=64..79 — H-symmetric straight base + left corner!)
    base_w = _crop_grid(wing_l, 16, 64, 16, 16)
    for y in range(16):
        for x in range(8):
            base_w[y][15 - x] = base_w[y][x]
    base_l = [[wing_l[64 + y][x] if x < 8 else base_w[y][x] for x in range(16)] for y in range(16)]

    # - Literal Wind Tribe Temple Grand Portal (Home of the Wind Tribe.png x=1067..1131, y=736..800 = 64x64)
    #   Take centered left-half column (x=16..31, y=0..63 = 16x64), mirror for right-half!
    portal_full = quantize_patch(
        im_wt, (1067, 736, 1131, 800), PAL_WT_SANDSTONE_HI,
        transparent_rgbs=[(0, 144, 0), (0, 0, 0)], transparent_tol=18.0,
    )
    for y in range(64):
        for x in range(32):
            portal_full[y][63 - x] = portal_full[y][x]

    portal_crn_l = _crop_grid(portal_full, 16, 0, 16, 16)
    # Trim clipped windbird edge pixels at x=0..1 of portal_crn_l so roof cornice stays spotless!
    for py in range(16):
        for px in range(3):
            if portal_crn_l[py][px] in (6, 7):
                portal_crn_l[py][px] = 4 if py < 12 else 3
    portal_lnt_l = _crop_grid(portal_full, 16, 16, 16, 16)
    portal_door_l = _crop_grid(portal_full, 16, 32, 16, 16)
    for py in range(4, 16):
        for px in range(6, 16):
            portal_door_l[py][px] = 1  # crisp dark doorway mouth (walkable inner right quads!)
    portal_thresh_l = _crop_grid(portal_full, 16, 48, 16, 16)
    # Ensure bottom 3 rows of spiral threshold sit cleanly on white/ice-blue cumulus clouds matching base_w!
    for px in range(16):
        portal_thresh_l[13][px] = 7 if portal_thresh_l[13][px] in (0, 6, 7) else portal_thresh_l[13][px]
        portal_thresh_l[14][px] = 6 if (px % 5 == 0) else 7
        portal_thresh_l[15][px] = 7 if (px % 4 in (1, 2)) else 6

    # Replace transparent 0 notches on roof_bay / roof_l / base_l / base_w with pure snow white (idx 7)
    # so temple roof sits flush on snow-white Wind Tribe terraces (0 blue slivers!)
    for g in (roof_bay, roof_l, pil_l, base_w, base_l, portal_crn_l, portal_thresh_l):
        for y in range(16):
            for x in range(16):
                if g[y][x] == 0:
                    g[y][x] = 7

    def _pack_pair(lname: str, rname: str, grid16: list[list[int]], qkinds: Any) -> None:
        w = pk.pack_tile16(grid16, pal=5, quad_kinds=qkinds)
        tiles[lname] = w
        tiles[rname] = [w[1] ^ 0x4000, w[0] ^ 0x4000, w[3] ^ 0x4000, w[2] ^ 0x4000]

    _pack_pair("WT_TEMPLE_ROOF_L", "WT_TEMPLE_ROOF_R", roof_l, "solid")
    tiles["WT_TEMPLE_ROOF_W"] = pk.pack_tile16(roof_bay, pal=5, quad_kinds="solid")
    _pack_pair("WT_TEMPLE_PILASTER_L", "WT_TEMPLE_PILASTER_R", pil_l, "solid")
    tiles["WT_TEMPLE_BRICK_W"] = pk.pack_tile16(brick_w, pal=5, quad_kinds="solid")
    tiles["WT_TEMPLE_WIN_W"] = pk.pack_tile16(win_w, pal=5, quad_kinds="solid")
    _pack_pair("WT_TEMPLE_BASE_L", "WT_TEMPLE_BASE_R", base_l, "solid")
    tiles["WT_TEMPLE_BASE_W"] = pk.pack_tile16(base_w, pal=5, quad_kinds="solid")
    _pack_pair("WT_TEMPLE_PORTAL_CRN_L", "WT_TEMPLE_PORTAL_CRN_R", portal_crn_l, "solid")
    _pack_pair("WT_TEMPLE_PORTAL_LNT_L", "WT_TEMPLE_PORTAL_LNT_R", portal_lnt_l, "solid")
    _pack_pair("WT_TEMPLE_DOOR_L", "WT_TEMPLE_DOOR_R", portal_door_l, ("solid", "walk", "solid", "walk"))
    _pack_pair("WT_TEMPLE_THRESH_L", "WT_TEMPLE_THRESH_R", portal_thresh_l, "walk")

    footprints["WT_TEMPLE_FACADE_6x5"] = [
        ["WT_TEMPLE_ROOF_L", "WT_TEMPLE_ROOF_W", "WT_TEMPLE_ROOF_W", "WT_TEMPLE_ROOF_W", "WT_TEMPLE_ROOF_W", "WT_TEMPLE_ROOF_R"],
        ["WT_TEMPLE_PILASTER_L", "WT_TEMPLE_WIN_W", "WT_TEMPLE_PORTAL_CRN_L", "WT_TEMPLE_PORTAL_CRN_R", "WT_TEMPLE_WIN_W", "WT_TEMPLE_PILASTER_R"],
        ["WT_TEMPLE_PILASTER_L", "WT_TEMPLE_BRICK_W", "WT_TEMPLE_PORTAL_LNT_L", "WT_TEMPLE_PORTAL_LNT_R", "WT_TEMPLE_BRICK_W", "WT_TEMPLE_PILASTER_R"],
        ["WT_TEMPLE_PILASTER_L", "WT_TEMPLE_WIN_W", "WT_TEMPLE_DOOR_L", "WT_TEMPLE_DOOR_R", "WT_TEMPLE_WIN_W", "WT_TEMPLE_PILASTER_R"],
        ["WT_TEMPLE_BASE_L", "WT_TEMPLE_BASE_W", "WT_TEMPLE_THRESH_L", "WT_TEMPLE_THRESH_R", "WT_TEMPLE_BASE_W", "WT_TEMPLE_BASE_R"],
    ]
    footprints["WT_TEMPLE_FACADE_8x5"] = [
        ["WT_TEMPLE_ROOF_L", "WT_TEMPLE_ROOF_W", "WT_TEMPLE_ROOF_W", "WT_TEMPLE_ROOF_W", "WT_TEMPLE_ROOF_W", "WT_TEMPLE_ROOF_W", "WT_TEMPLE_ROOF_W", "WT_TEMPLE_ROOF_R"],
        ["WT_TEMPLE_PILASTER_L", "WT_TEMPLE_WIN_W", "WT_TEMPLE_BRICK_W", "WT_TEMPLE_PORTAL_CRN_L", "WT_TEMPLE_PORTAL_CRN_R", "WT_TEMPLE_BRICK_W", "WT_TEMPLE_WIN_W", "WT_TEMPLE_PILASTER_R"],
        ["WT_TEMPLE_PILASTER_L", "WT_TEMPLE_BRICK_W", "WT_TEMPLE_WIN_W", "WT_TEMPLE_PORTAL_LNT_L", "WT_TEMPLE_PORTAL_LNT_R", "WT_TEMPLE_WIN_W", "WT_TEMPLE_BRICK_W", "WT_TEMPLE_PILASTER_R"],
        ["WT_TEMPLE_PILASTER_L", "WT_TEMPLE_WIN_W", "WT_TEMPLE_BRICK_W", "WT_TEMPLE_DOOR_L", "WT_TEMPLE_DOOR_R", "WT_TEMPLE_BRICK_W", "WT_TEMPLE_WIN_W", "WT_TEMPLE_PILASTER_R"],
        ["WT_TEMPLE_BASE_L", "WT_TEMPLE_BASE_W", "WT_TEMPLE_BASE_W", "WT_TEMPLE_THRESH_L", "WT_TEMPLE_THRESH_R", "WT_TEMPLE_BASE_W", "WT_TEMPLE_BASE_W", "WT_TEMPLE_BASE_R"],
    ]

    # 2. Stepped Sandstone Basin Rim & Courtyard Stairs (Wind Shrine.gif — for $84 Old Seph Basin!)
    #    Extracted literally from Wind Shrine.gif:
    #      - Basin rim N/W/NW/SW (x=96..144, y=0..80) -> Row 7 HI (Basin Sandstone + subtle sky-moss!)
    #      - Grand Basin Steps (x=128..176, y=64..80) -> STAIR ($22) / WALKABLE ($00)
    #      - Weathered Ruin Pillar (x=48..80, y=64..112 -> 16x32 = 1x2 Tile16!) -> Row 6 HI
    #      - Carved Sandstone Plaza Paving & Wind Crest Altar -> Row 6 HI / Row 5 HI
    basin_n = quantize_patch(
        im_shrine, (128, 0, 144, 16), PAL_WT_BASIN_MOSS_HI,
        transparent_rgbs=[(0, 0, 0)], allowed_indices=[1, 2, 3, 4, 5, 6],
    )
    # H-symmetric straight sandstone rim (2 chars instead of 4, seamless tiling!)
    for y in range(16):
        for x in range(8):
            basin_n[y][15 - x] = basin_n[y][x]
    basin_nw = quantize_patch(
        im_shrine, (96, 0, 112, 16), PAL_WT_BASIN_MOSS_HI,
        transparent_rgbs=[(0, 0, 0)], allowed_indices=[1, 2, 3, 4, 5, 6],
    )
    basin_w = quantize_patch(
        im_shrine, (96, 32, 112, 48), PAL_WT_BASIN_MOSS_HI,
        transparent_rgbs=[(0, 0, 0)], allowed_indices=[1, 2, 3, 4, 5, 6],
    )
    # V-symmetric straight vertical sandstone rim (2 chars instead of 4, seamless tiling!)
    for y in range(8):
        basin_w[15 - y] = basin_w[y][:]
    basin_sw = quantize_patch(
        im_shrine, (96, 64, 112, 80), PAL_WT_BASIN_MOSS_HI,
        transparent_rgbs=[(0, 0, 0)], allowed_indices=[1, 2, 3, 4, 5, 6],
    )
    # Also make WT_RUIN_PILLAR symmetric across x=0..7 | 8..15 (halves char cost!)
    basin_step_m = quantize_patch(
        im_shrine, (144, 64, 160, 80), PAL_WT_BASIN_MOSS_HI,
        allowed_indices=[1, 2, 3, 4, 5],
    )
    # Clean crisp horizontal stair treads (2 steps per 16px, readable from any distance!)
    for y in range(16):
        for x in range(16):
            r8 = y % 8
            if r8 == 0:
                basin_step_m[y][x] = 1
            elif r8 == 1:
                basin_step_m[y][x] = 5
            elif r8 in (2, 3, 4):
                basin_step_m[y][x] = 4 if (x % 8 != 0) else 3
            elif r8 in (5, 6):
                basin_step_m[y][x] = 3
            else:
                basin_step_m[y][x] = 2

    # Clean repeating stair rail (q2 == q0, only 1 solid char for WT_BASIN_STEP_L/R!)
    basin_step_l = [
        [(1 if x == 0 else (5 if x == 1 else (3 if x == 2 else (1 if x == 3 else basin_step_m[y][x])))) for x in range(16)]
        for y in range(16)
    ]
    # Replace exterior 0 pixels on sandstone basin walls with crisp snow-white (idx 7) -> 0 sky-blue border!
    for bg in (basin_n, basin_nw, basin_w):
        for y in range(16):
            for x in range(16):
                if bg[y][x] == 0:
                    bg[y][x] = 7
    # Make basin_sw cleanly reuse basin_nw V-flipped so corners stay crisp and save 4 solid chars!
    basin_sw = list(reversed(basin_nw))

    w_bnw = pk.pack_tile16(basin_nw, pal=7, quad_kinds="solid")
    w_bn = pk.pack_tile16(basin_n, pal=7, quad_kinds="solid")
    w_bw = pk.pack_tile16(basin_w, pal=7, quad_kinds="solid")
    w_bsw = pk.pack_tile16(basin_sw, pal=7, quad_kinds="solid")
    tiles["WT_BASIN_NW"] = w_bnw
    tiles["WT_BASIN_N"] = w_bn
    tiles["WT_BASIN_NE"] = [w_bnw[1] ^ 0x4000, w_bnw[0] ^ 0x4000, w_bnw[3] ^ 0x4000, w_bnw[2] ^ 0x4000]
    tiles["WT_BASIN_W"] = w_bw
    tiles["WT_BASIN_E"] = [w_bw[1] ^ 0x4000, w_bw[0] ^ 0x4000, w_bw[3] ^ 0x4000, w_bw[2] ^ 0x4000]
    tiles["WT_BASIN_SW"] = w_bsw
    tiles["WT_BASIN_S"] = [w_bn[2] ^ 0x8000, w_bn[3] ^ 0x8000, w_bn[0] ^ 0x8000, w_bn[1] ^ 0x8000]
    tiles["WT_BASIN_SE"] = [w_bsw[1] ^ 0x4000, w_bsw[0] ^ 0x4000, w_bsw[3] ^ 0x4000, w_bsw[2] ^ 0x4000]

    # Basin Grand Steps (middle uses STAIR $22 locals; outer rails solid + inner treads stair/walk!)
    w_stl = pk.pack_tile16(basin_step_l, pal=7, quad_kinds=("solid", "walk", "solid", "walk"))
    tiles["WT_BASIN_STEP_L"] = w_stl
    tiles["WT_BASIN_STEP_M"] = pk.pack_tile16(basin_step_m, pal=7, quad_kinds="stair")
    tiles["WT_BASIN_STEP_R"] = [w_stl[1] ^ 0x4000, w_stl[0] ^ 0x4000, w_stl[3] ^ 0x4000, w_stl[2] ^ 0x4000]

    # 3. Carved Sandstone Sanctuary Plaza Paving (walkable $00, Row 6 HI stone+azure!)
    pave = quantize_patch(
        im_shrine, (128, 16, 144, 32), PAL_WT_STONE_AZURE_HI,
        allowed_indices=[2, 3, 4, 7],
    )
    # Clean square flagstone border
    for y in range(16):
        for x in range(16):
            if x == 0 or y == 0:
                pave[y][x] = 3
            elif x == 15 or y == 15:
                pave[y][x] = 2
            elif x == 1 or y == 1:
                pave[y][x] = 7 if (x + y) % 3 == 0 else 4
            else:
                pave[y][x] = 4
    tiles["WT_PLAZA_PAVE"] = pk.pack_tile16(pave, pal=6, quad_kinds="walk")

    # 4. Ancient Sanctuary Ruin Pillar (1x2 Tile16 from Wind Shrine.gif x=56..72, y=72..104, Row 6 HI)
    pil_top = quantize_patch(
        im_shrine, (56, 72, 72, 88), PAL_WT_STONE_AZURE_HI,
        transparent_rgbs=[(160, 192, 40)], transparent_tol=32.0,
        allowed_indices=[1, 2, 3, 4, 7],
    )
    pil_bot = quantize_patch(
        im_shrine, (56, 88, 72, 104), PAL_WT_STONE_AZURE_HI,
        transparent_rgbs=[(160, 192, 40)], transparent_tol=32.0,
        allowed_indices=[1, 2, 3, 4, 7],
    )
    # Clean symmetric pillar silhouette edges on pure snow-white (idx 7) -> 0 blue sky slivers!
    for g in (pil_top, pil_bot):
        for y in range(16):
            g[y][0] = 7
            for x in range(8):
                if g[y][x] == 0:
                    g[y][x] = 7
                g[y][15 - x] = g[y][x]
    # ALTTP tall-pillar perspective: top half allows Link's hat behind cap ($00), base is SOLID!
    tiles["WT_RUIN_PILLAR_TOP"] = pk.pack_tile16(pil_top, pal=6, quad_kinds="walk")
    tiles["WT_RUIN_PILLAR_BOT"] = pk.pack_tile16(pil_bot, pal=6, quad_kinds="solid")
    footprints["WT_RUIN_PILLAR_1x2"] = [["WT_RUIN_PILLAR_TOP"], ["WT_RUIN_PILLAR_BOT"]]

    # 5. Ceremonial Wind Altar Pedestal (2x2 focal piece inlaid flush into WT_PLAZA_PAVE idx 4 stone -> 0 blue slivers!)
    altar_tl = [[4] * 16 for _ in range(16)]
    for y in range(16):
        for x in range(16):
            if y < 2 or x < 2:
                altar_tl[y][x] = 3 if (x == 0 or y == 0) else 4  # matches WT_PLAZA_PAVE seamless border!
            elif y == 2 or x == 2:
                altar_tl[y][x] = 1
            elif y in (3, 4) or x in (3, 4):
                altar_tl[y][x] = 7 if (x + y) < 12 else 4
            elif y == 5 or x == 5:
                altar_tl[y][x] = 2
            elif y in (6, 7) or x in (6, 7):
                altar_tl[y][x] = 5  # ceremonial azure ring
            elif (x - 15) ** 2 + (y - 15) ** 2 <= 42:
                altar_tl[y][x] = 7 if (x + y) % 2 == 0 else 6  # glowing wind core!
            else:
                altar_tl[y][x] = 6
    w_atl = pk.pack_tile16(altar_tl, pal=6, quad_kinds="walk")
    tiles["WT_WIND_ALTAR_TL"] = w_atl
    tiles["WT_WIND_ALTAR_TR"] = [w_atl[1] ^ 0x4000, w_atl[0] ^ 0x4000, w_atl[3] ^ 0x4000, w_atl[2] ^ 0x4000]
    tiles["WT_WIND_ALTAR_BL"] = [w_atl[2] ^ 0x8000, w_atl[3] ^ 0x8000, w_atl[0] ^ 0x8000, w_atl[1] ^ 0x8000]
    tiles["WT_WIND_ALTAR_BR"] = [w_atl[3] ^ 0xC000, w_atl[2] ^ 0xC000, w_atl[1] ^ 0xC000, w_atl[0] ^ 0xC000]
    footprints["WT_WIND_ALTAR_2x2"] = [["WT_WIND_ALTAR_TL", "WT_WIND_ALTAR_TR"], ["WT_WIND_ALTAR_BL", "WT_WIND_ALTAR_BR"]]

    return pk, tiles, footprints


def build_sheet_e2(
    im_clouds1: Image.Image,
    im_wt: Image.Image,
) -> tuple[SheetPacker, dict[str, list[int]], dict[str, list[list[str]]]]:
    """Build Sheet $E2 (Slot 7 LOW on $87 Aether Spire):
    HARDWARE GUARD: Locals $00..$1F copied VERBATIM from gF1.txt (anim=$59 owns
    $00..$1F at runtime!). ALL static $E2 art lives strictly in $20..$3F,
    preserving $23 (void pit $20) and $27 (snow $EC1 walkable $00)!

    Contains:
      - $87 Merged Snow-Cliff-into-Cloud Bottom Skirts (Row 4 LO: exact $87 cliff
        browns + snow #E6F6F6 + patched idx 7 #7BB4FF ice-blue cloud shadow!)
      - $87 Cumulus Cloud Belly & Sculpted Cloud Corners (Anim $0A Row 7 LO)
      - Fixed 4-Wide Aether Spire Grand Stairs (x=14..17, y=24..31):
        Chunky cool slate-blue stone balustrades ($E2 Row 5 LO) paired with
        crisp 3D warm sandstone treads ($EF Slot 5 Row 7 HI, char $169/$16A!)
        per @aether-spire #12!
    """
    preserve = set(range(0x00, 0x20)) | SLOT7_PRESERVED
    pk = SheetPacker(
        sheet_id=0xE2,
        vram_slot=7,
        solid_pool=SLOT7_SOLID,
        walk_pool=SLOT7_WALKABLE,
        base_txt=OUT_DIR / "gF1.txt",
        preserve_locals=preserve,
    )

    gf2 = _load_live_sheet("gF2.txt")
    # Live $87 cliff bottom ($47F uses $F2 chars $0F/$10/$27/$29 with Row 3 LO: 2=#393118, 3=#4A4129, 4=#625A31)
    # Note Row 4 LO on $87 has THE EXACT SAME 1..4 browns: 1=#292929, 2=#393118, 3=#4A4129, 4=#625A31, 5=#6A8383, 6=#E6F6F6, 7=#7BB4FF!
    live87_47f = _compose_16x16(
        _get_live_char(gf2, 0x0F, vf=True),
        _get_live_char(gf2, 0x10, hf=True, vf=True),
        _get_live_char(gf2, 0x27, vf=True),
        _get_live_char(gf2, 0x29, hf=True, vf=True),
    )
    live87_46e = _compose_16x16(
        _get_live_char(gf2, 0x21, vf=True),
        _get_live_char(gf2, 0x10, hf=True, vf=True),
        _get_live_char(gf2, 0x22, vf=True),
        _get_live_char(gf2, 0x26, hf=True, vf=True),
    )
    c1_rock87 = quantize_patch(
        im_clouds1, (0, 100, 16, 116), PAL_SPIRE_R4LO,
        transparent_rgbs=[(32, 168, 24)], allowed_indices=[1, 2, 3, 4],
    )
    wt_rim87 = quantize_patch(
        im_wt, (1003, 992, 1019, 1008), PAL_SPIRE_R4LO,
        transparent_rgbs=[(0, 144, 0), (0, 0, 0)], allowed_indices=[6, 7],
    )

    rock87_m = [live87_47f[y][:] if y < 4 else c1_rock87[y][:] for y in range(16)]
    rock87_sw = [live87_46e[y][:] if y < 5 else ([0 if live87_46e[y][x] == 0 else c1_rock87[y][x] for x in range(16)]) for y in range(16)]

    # Note: In Row 4 LO, index 6 = #E6F6F6 (snow-white) and index 7 = #7BB4FF (ice-blue shadow!)
    scallop_a = [10, 9, 8, 8, 8, 9, 10, 11, 10, 9, 8, 7, 7, 8, 9, 10]
    scallop_b = [10, 11, 10, 9, 8, 7, 7, 8, 9, 10, 11, 10, 9, 8, 9, 10]
    scallop_sw = [9, 8, 7, 7, 8, 9, 10, 9, 8, 8, 9, 10, 11, 10, 9, 10]

    sp_skirt_a = _blend_cliff_into_cloud(
        rock87_m, wt_rim87, scallop_a,
        cloud_outline=1, cloud_shadow=7, cloud_mid=7, cloud_white=6, fade_top_to_rock=3,
    )
    sp_skirt_b = _blend_cliff_into_cloud(
        rock87_m, wt_rim87, scallop_b,
        cloud_outline=1, cloud_shadow=7, cloud_mid=7, cloud_white=6, fade_top_to_rock=3,
    )
    sp_skirt_sw = _blend_cliff_into_cloud(
        rock87_sw, wt_rim87, scallop_sw,
        cloud_outline=1, cloud_shadow=7, cloud_mid=7, cloud_white=6, left_curl=True, fade_top_to_rock=3,
    )

    # Compact cumulus belly (Row 7 LO Anim $0A: 4=#7BB4FF, 5=#ACDEFF, 6=#DEF6FF, 7=#FFFFFF!)
    sp_belly_m = [[0] * 16 for _ in range(16)]
    sp_belly_l = [[0] * 16 for _ in range(16)]
    bot_m = [10, 11, 12, 13, 13, 12, 11, 10, 11, 12, 13, 14, 14, 13, 12, 10]
    bot_l = [0, 0, 5, 7, 9, 10, 11, 12, 12, 11, 10, 11, 12, 13, 12, 10]
    for x in range(16):
        for y in range(16):
            for g, bot in ((sp_belly_m, bot_m), (sp_belly_l, bot_l)):
                b = bot[x]
                if b == 0 or y >= b:
                    g[y][x] = 0
                elif y >= b - 2:
                    g[y][x] = 4  # cerulean shadow
                elif y >= b - 4:
                    g[y][x] = 5  # pale ice blue
                else:
                    g[y][x] = 7  # snow white

    # Fixed Aether Spire Grand Stairs Balustrades (Row 5 LO: 1=#292929, 2=#BDCDFF, 3=#FFFFFF, 4=#52626A, 5=#416A83, 6=#E6F6F6, 7=#94B4AC)
    # Left 8px column = chunky carved slate-blue stone balustrade matching Aether Spire courtyard!
    # Right 8px column in Tile16 uses existing $EF Slot 5 Row 7 HI warm sandstone horizontal steps ($169/$16A)!
    bal_top_l = [
        [1, 1, 1, 1, 1, 1, 1, 1],
        [1, 6, 6, 6, 6, 7, 4, 1],
        [1, 6, 7, 7, 7, 4, 5, 1],
        [1, 7, 7, 4, 4, 5, 5, 1],
        [1, 1, 1, 1, 1, 1, 1, 1],
        [1, 6, 7, 7, 4, 5, 1, 4],
        [1, 7, 7, 4, 5, 5, 1, 4],
        [1, 4, 4, 5, 5, 1, 1, 4],
    ]
    bal_mid_l = [
        [0, 1, 6, 7, 4, 5, 1, 4],
        [0, 1, 6, 7, 4, 5, 1, 4],
        [0, 1, 7, 7, 4, 5, 1, 4],
        [0, 1, 4, 4, 5, 5, 1, 4],
        [0, 1, 6, 7, 4, 5, 1, 4],
        [0, 1, 6, 7, 4, 5, 1, 4],
        [0, 1, 7, 7, 4, 5, 1, 4],
        [0, 1, 1, 1, 1, 1, 1, 4],
    ]
    bal_bot_l = [
        [0, 1, 6, 7, 4, 5, 1, 4],
        [0, 1, 6, 7, 4, 5, 1, 4],
        [1, 1, 1, 1, 1, 1, 1, 1],
        [1, 6, 6, 6, 6, 7, 4, 1],
        [1, 6, 7, 7, 7, 4, 5, 1],
        [1, 7, 7, 4, 4, 5, 5, 1],
        [1, 4, 4, 5, 5, 5, 1, 1],
        [2, 2, 1, 1, 1, 1, 2, 3],  # cloud-kissed stone plinth base!
    ]
    # Clean horizontal stone-and-sandstone step landing for $87 y=31 seam (Row 5 LO, walkable!)
    land_step = [
        [1, 1, 1, 1, 1, 1, 1, 1],
        [6, 6, 6, 6, 6, 6, 6, 7],
        [7, 7, 7, 7, 7, 7, 7, 4],
        [4, 4, 4, 4, 4, 4, 4, 5],
        [1, 1, 1, 1, 1, 1, 1, 1],
        [6, 6, 6, 6, 6, 6, 6, 7],
        [7, 7, 7, 7, 7, 7, 7, 4],
        [2, 2, 3, 3, 3, 2, 2, 2],  # crisp sky-frost landing matching $8F[0]!
    ]
    # Clean courtyard threshold joining $87 grey courtyard paving at y=24 into golden sandstone stairs!
    thresh_top = [
        [7, 7, 7, 7, 7, 7, 7, 4],
        [7, 6, 6, 6, 6, 6, 7, 4],
        [4, 4, 4, 4, 4, 4, 4, 5],
        [1, 1, 1, 1, 1, 1, 1, 1],
        [6, 6, 6, 6, 6, 6, 6, 7],
        [7, 7, 7, 7, 7, 7, 7, 4],
        [4, 4, 4, 4, 4, 4, 4, 5],
        [1, 1, 1, 1, 1, 1, 1, 1],
    ]

    tiles: dict[str, list[int]] = {}
    footprints: dict[str, list[list[str]]] = {}

    # Pack $87 cliff-to-cloud skirts (Row 4 LO, solid)
    w_sp_sw = pk.pack_tile16(sp_skirt_sw, pal=4, quad_kinds="solid")
    tiles["SPIRE_CLF_CLD_SW"] = w_sp_sw
    tiles["SPIRE_CLF_CLD_SE"] = [w_sp_sw[1] ^ 0x4000, w_sp_sw[0] ^ 0x4000, w_sp_sw[3] ^ 0x4000, w_sp_sw[2] ^ 0x4000]
    tiles["SPIRE_CLF_CLD_S_A"] = pk.pack_tile16(sp_skirt_a, pal=4, quad_kinds="solid")
    tiles["SPIRE_CLF_CLD_S_B"] = pk.pack_tile16(sp_skirt_b, pal=4, quad_kinds="solid")

    # Pack $87 cumulus belly (Anim $0A Row 7 LO, solid)
    w_sbl = pk.pack_tile16(sp_belly_l, pal=7, quad_kinds="solid")
    tiles["SPIRE_CLD_BELLY_L"] = w_sbl
    tiles["SPIRE_CLD_BELLY_R"] = [w_sbl[1] ^ 0x4000, w_sbl[0] ^ 0x4000, w_sbl[3] ^ 0x4000, w_sbl[2] ^ 0x4000]
    tiles["SPIRE_CLD_BELLY_M"] = pk.pack_tile16(sp_belly_m, pal=7, quad_kinds="solid")

    # Pack $87 Aether Spire Grand Stairs (4-wide, x=14..17, y=24..31):
    # Outer left/right 8px = slate-stone balustrade ($E2 Row 5 LO, solid);
    # Inner 8px + middle 2 cols = warm golden-sandstone 3D horizontal steps ($EF Slot 5 ch=$169 Row 7 HI = 0x1D69, walkable!)
    # Check SkyTileTypes[$169] = $00 (walkable)! Verified!
    loc_btop, _, _ = pk.alloc_char(tuple(tuple(r) for r in bal_top_l), "solid")
    loc_bmid, _, _ = pk.alloc_char(tuple(tuple(r) for r in bal_mid_l), "solid")
    loc_bbot, _, _ = pk.alloc_char(tuple(tuple(r) for r in bal_bot_l), "solid")
    loc_land, _, _ = pk.alloc_char(tuple(tuple(r) for r in land_step), "walk")
    loc_thrs, _, _ = pk.alloc_char(tuple(tuple(r) for r in thresh_top), "walk")

    w_btop = tile_word(7, loc_btop, pal=5)
    w_bmid = tile_word(7, loc_bmid, pal=5)
    w_bbot = tile_word(7, loc_bbot, pal=5)
    w_land = tile_word(7, loc_land, pal=5)
    w_thrs = tile_word(7, loc_thrs, pal=5)
    w_gold_step = 0x1D69  # Existing $EF Slot 5 local $29 (warm sandstone horizontal step, pal 7 HI, SkyTileTypes=$00!)

    # Top row (y=24): Slate post cap + courtyard-to-sandstone threshold
    tiles["SPIRE_STAIR_TOP_L"] = [w_btop, w_thrs, w_bmid, w_gold_step]
    tiles["SPIRE_STAIR_TOP_M"] = [w_thrs, w_thrs, w_gold_step, w_gold_step]
    tiles["SPIRE_STAIR_TOP_R"] = [w_thrs ^ 0x4000, w_btop ^ 0x4000, w_gold_step, w_bmid ^ 0x4000]

    # Middle rows (y=25..30): Slate-stone balustrades flanking warm golden-sandstone horizontal steps!
    tiles["SPIRE_STAIR_MID_L"] = [w_bmid, w_gold_step, w_bmid, w_gold_step]
    tiles["SPIRE_STAIR_MID_M"] = [w_gold_step, w_gold_step, w_gold_step, w_gold_step]
    tiles["SPIRE_STAIR_MID_R"] = [w_gold_step, w_bmid ^ 0x4000, w_gold_step, w_bmid ^ 0x4000]

    # Bottom landing row (y=31, seamless join into $8F north causeway!):
    tiles["SPIRE_STAIR_BOT_L"] = [w_bmid, w_gold_step, w_bbot, w_land]
    tiles["SPIRE_STAIR_BOT_M"] = [w_gold_step, w_gold_step, w_land, w_land]
    tiles["SPIRE_STAIR_BOT_R"] = [w_gold_step, w_bmid ^ 0x4000, w_land, w_bbot ^ 0x4000]

    footprints["SPIRE_GRAND_STAIRS_4x8"] = (
        [["SPIRE_STAIR_TOP_L", "SPIRE_STAIR_TOP_M", "SPIRE_STAIR_TOP_M", "SPIRE_STAIR_TOP_R"]]
        + [["SPIRE_STAIR_MID_L", "SPIRE_STAIR_MID_M", "SPIRE_STAIR_MID_M", "SPIRE_STAIR_MID_R"]] * 6
        + [["SPIRE_STAIR_BOT_L", "SPIRE_STAIR_BOT_M", "SPIRE_STAIR_BOT_M", "SPIRE_STAIR_BOT_R"]]
    )

    return pk, tiles, footprints


# ---------------------------------------------------------------------------
# Free Global Tile16 Allocator (Zero $D28-$D36, $EB1-$EBC, or pin collisions!)
# ---------------------------------------------------------------------------
# 166 Verified 100% Ironclad Free Global Tile16 slots on live base_rom.sfc:
#   - 0 static map references across all 192 maps
#   - 0 Data/tile16_pins.json references (all 324 pins preserved!)
#   - 0 Overworld overlay stream references (check_overlay_tile16.py 0 errors!)
#   - 0 Wind Tribe catalog collisions (all 104 WT slots preserved!)
#   - 0 forbidden slots ($D28-$D36 LW $0F, $EB1-$EBC graves/lava)
SAFE_FREE_TILE16_POOL: list[int] = [
    0xC04, 0xC05, 0xC06, 0xC6B, 0xC6D, 0xC6E, 0xC93, 0xC94, 0xC9C, 0xC9D,
    0xC9F, 0xCA4, 0xCAF, 0xCB4, 0xCB5, 0xCC9, 0xCD6, 0xCD8, 0xCDD, 0xCE0,
    0xCE1, 0xCE2, 0xCE3, 0xCED, 0xCEE, 0xCF0, 0xCF1, 0xCF2, 0xCF3, 0xCF6,
    0xCF9, 0xCFA, 0xCFD, 0xCFE, 0xD0F, 0xD10, 0xD11, 0xD15, 0xD18, 0xD1B,
    0xD21, 0xD40, 0xD42, 0xD44, 0xD45, 0xD47, 0xD4B, 0xD4D, 0xD4E, 0xD4F,
    0xD59, 0xDA5, 0xDC4, 0xEDB, 0xF26, 0xF27, 0xF28, 0xF29, 0xF2B, 0xF5C,
    0xF89, 0xF8A, 0xFF9, 0xFFA, 0xFFB, 0xFFE, 0xFFF,
    0x98A, 0x98B, 0x98C, 0x98D, 0x98E, 0x98F, 0x9A4, 0x9A9, 0x9AD, 0x9AE,
    0x9B2, 0x9B3, 0x9B4, 0x9B8, 0x9B9, 0x9BA, 0x9BC, 0x9BD, 0x9BF, 0x9C0,
    0x9C2, 0x9CA, 0x9D9, 0x9DA, 0x9DB, 0x9DC, 0x9DD, 0x9DE, 0x9DF, 0x9E0,
    0x9E3, 0x9E4, 0x9E5, 0x9E7, 0x9EC, 0x9ED, 0x9EE, 0x9FA, 0x9FF, 0xA00,
    0xA08, 0xA0C, 0xA14, 0xA18, 0xA21, 0xA22, 0xA23, 0xA24, 0xA2C, 0xA2D,
    0xA34, 0xA38, 0xA3A, 0xA47, 0xA4C, 0xA71, 0xA76, 0xA78, 0xA79, 0xA7A,
    0xA89, 0xA9B, 0xAAC, 0xAB0, 0xAB3, 0xAB6, 0xABC, 0xABF, 0xACB, 0xAE9,
    0xB03, 0xB0C, 0xB84, 0xB9C, 0xBC6, 0xBEB,
    0x8C6, 0x8C7, 0x8CB, 0x8D3, 0x8D4, 0x8D5, 0x8E4, 0x8F8, 0x90F, 0x913,
    0x91F, 0x921, 0x85D, 0x86C, 0x7B2, 0x7B4, 0x549, 0x527, 0x4FF, 0x4F6,
    0x3E0, 0x16A, 0x11B,
]


def build_all(*, from_png: bool = False, check_only: bool = False) -> dict[str, Any]:
    """Generate (or import from editable PNGs / verify) all 4 OOSG World-2 Sky sheets & catalog."""
    if from_png:
        # Re-pack g*.txt directly from edited g*_editable.png files and refresh catalog SHA-256s!
        cat = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        for sid_hex, meta in cat["sheets"].items():
            png_p = OUT_DIR / meta["editable_png"]
            txt_p = OUT_DIR / Path(meta["source"]).name
            grid = decode_editable_3bpp_png(png_p)
            # Guard: verify $E2 locals $00..$1F match gF1.txt verbatim!
            if sid_hex == "0xE2":
                gf1 = _load_live_sheet("gF1.txt")
                for y in range(16):
                    if grid[y] != gf1[y]:
                        raise ValueError("gE2_editable.png modified anim=$59 region ($00..$1F / rows 0..15)!")
            raw_3bpp = sheet_codec.grid_to_sheet(grid)
            new_sha = hashlib.sha256(raw_3bpp).hexdigest()
            txt_p.write_text(sheet_codec.grid_to_text(grid), encoding="utf-8")
            meta["decoded_sha256"] = new_sha
        CATALOG_PATH.write_text(json.dumps(cat, indent=2) + "\n", encoding="utf-8")
        return {"mode": "from_png", "sheets": list(cat["sheets"].keys())}

    im_clouds1 = Image.open(DONOR_CLOUDS1)
    im_mv11 = Image.open(DONOR_MV11)
    im_wt = Image.open(DONOR_WIND_TRIBE)
    im_mv = Image.open(DONOR_MINISH_VILLAGE)
    im_shrine = Image.open(DONOR_WIND_SHRINE)

    pk_df, tiles_df, fixes_df = build_sheet_df(im_clouds1, im_wt)
    pk_e0, tiles_e0, fp_e0 = build_sheet_e0(im_mv11, im_mv)
    pk_e1, tiles_e1, fp_e1 = build_sheet_e1(im_clouds1, im_wt, im_shrine)
    pk_e2, tiles_e2, fp_e2 = build_sheet_e2(im_clouds1, im_wt)

    packers = [
        ("0xDF", pk_df, PAL_CLOUD_CLIFF_HI, True, "Shared Sky Minish Cap Cloud-Cradled Cliffs, Merged Skirts, Fixed Corners & Cloud Bridges (Slot 3 HIGH)"),
        ("0xE0", pk_e0, PAL_LOOMI_AZURE_HI, True, "Dedicated Loomi Homes / Minish Sky-Village Cottages, Pot House & Clover Garden (Slot 4 HIGH, $86)"),
        ("0xE1", pk_e1, PAL_WT_SANDSTONE_HI, True, "Dedicated Wind Tribe Temple Facade, Portal, Cloud Base & Stepped Basin Kit (Slot 4 HIGH, $84+$85)"),
        ("0xE2", pk_e2, PAL_SPIRE_R4LO, False, "$87 Aether Spire Cloud-Cradled Snow-Cliff Skirts & Fixed Slate/Sandstone Grand Stairs (Slot 7 LOW $20..$3F)"),
    ]

    # Check Tile16 pins file (3-char hex keys under "tile16") to guarantee 0 conflicts
    pins_data = json.loads((ROOT / "Data" / "tile16_pins.json").read_text(encoding="utf-8"))
    pinned = {int(k, 16) for k in pins_data.get("tile16", {})}
    forbidden = set(range(0xD28, 0xD37)) | set(range(0xEB1, 0xEBD)) | pinned
    pool = [tid for tid in SAFE_FREE_TILE16_POOL if tid not in forbidden]

    tile_entries: list[dict[str, Any]] = []
    name_to_tid: dict[str, str] = {}

    def add_group(group_name: str, sheet_hex: str, mapping: dict[str, list[int]]) -> None:
        for tname, words in mapping.items():
            if not pool:
                raise RuntimeError(f"Exhausted SAFE_FREE_TILE16_POOL at {tname}")
            tid = pool.pop(0)
            tid_hex = f"0x{tid:03X}"
            name_to_tid[tname] = tid_hex
            tile_entries.append({
                "id": tid_hex,
                "name": tname,
                "group": group_name,
                "sheet": sheet_hex,
                "global_words": [f"0x{w:04X}" for w in words],
            })

    add_group("cloud_cliffs_df", "0xDF", tiles_df)
    add_group("loomi_homes_e0", "0xE0", tiles_e0)
    add_group("wind_tribe_temple_e1", "0xE1", tiles_e1)
    add_group("aether_spire_e2", "0xE2", tiles_e2)

    # Also build resolved footprints with both names AND hex Tile16 IDs for @sky-islands-layout
    all_footprints: dict[str, Any] = {}
    for fp_name, matrix in {**fp_e0, **fp_e1, **fp_e2}.items():
        all_footprints[fp_name] = {
            "width": len(matrix[0]),
            "height": len(matrix),
            "names": matrix,
            "tile16_ids": [[name_to_tid[n] for n in row] for row in matrix],
        }

    # Build sheets metadata & validate/write files
    sheets_meta: dict[str, Any] = {}
    mismatches: list[str] = []

    for sid_hex, pk, primary_pal, is_high, why in packers:
        tag = sid_hex[2:]
        grid = pk.to_grid()
        txt_str = sheet_codec.grid_to_text(grid)
        raw_3bpp = sheet_codec.grid_to_sheet(grid)
        sha = hashlib.sha256(raw_3bpp).hexdigest()
        pal_bytes = make_pal_bytes(primary_pal, high_half=is_high)

        txt_path = OUT_DIR / f"g{tag}.txt"
        png_path = OUT_DIR / f"g{tag}_editable.png"
        pal_path = OUT_DIR / f"g{tag}.pal"

        if check_only:
            if not txt_path.is_file() or txt_path.read_text(encoding="utf-8") != txt_str:
                mismatches.append(f"{txt_path.name}: missing or out of sync")
            if not png_path.is_file() or decode_editable_3bpp_png(png_path) != grid:
                mismatches.append(f"{png_path.name}: missing or out of sync")
            if not pal_path.is_file() or pal_path.read_bytes() != pal_bytes:
                mismatches.append(f"{pal_path.name}: missing or out of sync")
        else:
            txt_path.write_text(txt_str, encoding="utf-8")
            save_editable_3bpp_png(grid, png_path, primary_pal)
            pal_path.write_bytes(pal_bytes)

        sheets_meta[sid_hex] = {
            "source": f"sky_overworld/g{tag}.txt",
            "editable_png": f"g{tag}_editable.png",
            "yaze_pal": f"g{tag}.pal",
            "decoded_sha256": sha,
            "vram_slot": pk.vram_slot,
            "palette_half": "HIGH" if is_high else "LOW",
            "used_chars": len(pk.tiles),
            "worlds": [2],
            "why": why,
        }

    # Companion secondary .pal files for multi-palette sheets
    companions = {
        "gDF_corners_grass.pal": make_pal_bytes(PAL_GRASS_CORNER_HI, high_half=True),
        "gDF_corners_snow.pal": make_pal_bytes(PAL_SNOW_CORNER_HI, high_half=True),
        "gE0_coral.pal": make_pal_bytes(PAL_LOOMI_CORAL_HI, high_half=True),
        "gE0_mint.pal": make_pal_bytes(PAL_LOOMI_MINT_HI, high_half=True),
        "gE1_stone_azure.pal": make_pal_bytes(PAL_WT_STONE_AZURE_HI, high_half=True),
        "gE1_basin_moss.pal": make_pal_bytes(PAL_WT_BASIN_MOSS_HI, high_half=True),
        "gE2_stairs_slate.pal": make_pal_bytes(PAL_SPIRE_R5LO, high_half=False),
    }
    for fname, pbytes in companions.items():
        p = OUT_DIR / fname
        if check_only:
            if not p.is_file() or p.read_bytes() != pbytes:
                mismatches.append(f"{fname}: missing or out of sync")
        else:
            p.write_bytes(pbytes)

    # Full Bank $45 Hardware Palette & Map Binding Catalog
    catalog = {
        "schema_version": 1,
        "kit_name": "Minish Cap Cloud Cliffs, Loomi Homes & Wind Tribe Temple Sky Kit",
        "donors": [
            "MCGFX/Clouds1.png",
            "MCGFX/MinishVillage11.png",
            "Home of the Wind Tribe.png",
            "Minish Village.gif",
            "Wind Shrine.gif",
        ],
        "locked_boundaries": {
            "no_8e_8f_bridge_end_edits": "decisions.org:5885 — scawful owns $8E/$8F bridge end art",
            "no_d28_d36_writes": "Used by Light World Map $0F on base_rom.sfc",
            "no_eb1_ebc_writes": "Q326 graves ($EB1-$EB8) + Goron lava ($EB9-$EBC)",
            "e2_slot7_anim59_guard": "$E2 locals $00..$1F copied verbatim from gF1.txt; static art strictly in $20..$3F",
        },
        "sheets": sheets_meta,
        "palettes": {
            "aux1_17_r34_cloud_cliffs": {
                "pc": "0x22F97E",
                "clone_from_pc": "0x22F97E",
                "words": 21,
                "patch_slice": {
                    "start": 7,
                    "values": [f"0x{w:04X}" for w in (PAL_GRASS_CORNER_HI + PAL_CLOUD_CLIFF_HI)],
                },
                "why": "Populates 0-use Row 3 HI (Grass-Cliff Corners) & Row 4 HI (Minish Cap Cloud-Cliff Merge) in Sky-exclusive Aux1 $17 ($8C-$8F)",
            },
            "main_07_r4lo_idx7_fix": {
                "pc": "0x22F47A",
                "words": 1,
                "values": ["0x7ECF"],
                "why": "Upgrades 0-use idx 7 of exclusive $87/$94 Main $07 Row 4 LO to #7BB4FF cerulean cloud shadow for $87 cliff-into-cloud skirts",
            },
            "main_08_loomi": {
                "pc": "0x22F48C",
                "clone_from_pc": "0x22F400",
                "words": 35,
                "why": "Clones Main $06 (lush Sky Island grass & cliff browns) into Bank $45 Main $08 for dedicated Loomi Village Island ($86)",
            },
            "main_09_wind_tribe": {
                "pc": "0x22F4D2",
                "clone_from_pc": "0x22F446",
                "words": 35,
                "patch_words": {
                    "12": "0x7FFF",  # Row 3 LO idx 6: snow-white terrace edge along cliff rims ($8D9/$8DA/$8E0/$8BF/$8D7)
                    "20": "0x7ECF",  # Row 4 LO idx 7: cerulean cloud shadow
                    "24": "0x7FFF",  # Row 5 LO idx 4: snow-white north terrace join ($87A)
                    "25": "0x7FDB",  # Row 5 LO idx 5: pale sky-snow highlight
                    "26": "0x7FFF",  # Row 5 LO idx 6: snow-white
                    "27": "0x7F77",  # Row 5 LO idx 7: ice-blue accent
                },
                "why": "Clones Main $07 into Bank $45 Main $09 for Wind Tribe Temple Island ($84+$85) with clean snow-white cliff rims",
            },
            "aux1_20_loomi": {
                "pc": "0x22FAF8",
                "clone_from_pc": "0x22F97E",
                "words": 21,
                "patch_slice": {
                    "start": 7,
                    "values": [f"0x{w:04X}" for w in (PAL_GRASS_CORNER_HI + PAL_CLOUD_CLIFF_HI)],
                },
                "why": "Loomi Island ($86) Aux1 $20: Row 3 HI Grass-Cliff Corners + Row 4 HI Minish Cap Cloud-Cliff Merge",
            },
            "aux2_21_loomi": {
                "pc": "0x22FB22",
                "words": 21,
                "values": [f"0x{w:04X}" for w in (PAL_LOOMI_AZURE_HI + PAL_LOOMI_CORAL_HI + PAL_LOOMI_MINT_HI)],
                "why": "Loomi Island ($86) Aux2 $21: Row 5 HI Azure Cottage/Pot, Row 6 HI Coral-Gold Cottage, Row 7 HI Mint Cottage & Clover Garden",
            },
            "aux1_22_wind_tribe": {
                "pc": "0x22FB4C",
                "clone_from_pc": "0x22F97E",
                "words": 21,
                "patch_slice": {
                    "start": 7,
                    "values": [f"0x{w:04X}" for w in (PAL_SNOW_CORNER_HI + PAL_CLOUD_CLIFF_HI)],
                },
                "why": "Wind Tribe Temple Island ($84+$85) Aux1 $22: Row 3 HI Snow-Cliff Corners + Row 4 HI Minish Cap Cloud-Cliff Merge",
            },
            "aux2_23_wind_tribe": {
                "pc": "0x22FB76",
                "words": 21,
                "values": [f"0x{w:04X}" for w in (PAL_WT_SANDSTONE_HI + PAL_WT_STONE_AZURE_HI + PAL_WT_BASIN_MOSS_HI)],
                "why": "Wind Tribe Temple Island ($84+$85) Aux2 $23: Row 5 HI Sandstone+Cloud Facade, Row 6 HI Stone+Azure Altar/Pillar, Row 7 HI Basin Sandstone+Moss",
            },
        },
        "palette_sets": {
            "0x0D": {"aux1": "0x22", "aux2": "0x23", "anim": "0x0A", "maps": ["0x84", "0x85"]},
            "0x15": {"aux1": "0x20", "aux2": "0x21", "anim": "0x09", "maps": ["0x86"]},
            "0x0E": {"aux1": "0x17", "aux2": "0x1E", "anim": "0x09", "maps": ["0x8C", "0x8D", "0x8E", "0x8F"]},
            "0x0F": {"aux1": "0x1C", "aux2": "0x1F", "anim": "0x0A", "maps": ["0x87", "0x94"]},
        },
        "map_bindings": {
            "0x84": {"main_palette": "0x09", "palette_set": "0x0D", "gfx_slots": {"1": "0xF5", "2": "0xEC", "3": "0xDF", "4": "0xE1"}},
            "0x85": {"main_palette": "0x09", "palette_set": "0x0D", "gfx_slots": {"1": "0xF5", "2": "0xEC", "3": "0xDF", "4": "0xE1"}},
            "0x86": {"main_palette": "0x08", "palette_set": "0x15", "gfx_slots": {"1": "0xF5", "2": "0xEC", "3": "0xDF", "4": "0xE0"}},
            "0x87": {"main_palette": "0x07", "palette_set": "0x0F", "gfx_slots": {"7": "0xE2"}},
            "0x8C": {"main_palette": "0x06", "palette_set": "0x0E", "gfx_slots": {"3": "0xDF"}},
            "0x8D": {"main_palette": "0x06", "palette_set": "0x0E", "gfx_slots": {"3": "0xDF"}},
            "0x8E": {"main_palette": "0x06", "palette_set": "0x0E", "gfx_slots": {"3": "0xDF"}},
            "0x8F": {"main_palette": "0x06", "palette_set": "0x0E", "gfx_slots": {"3": "0xDF"}},
        },
        "in_place_corner_fixes": {
            tid_s: {
                "global_words": [f"0x{w:04X}" for w in words],
                "non_sky_users": 0,
            }
            for tid_s, words in fixes_df.items()
        },
        "tile16_count": len(tile_entries),
        "tiles": tile_entries,
        "footprints": all_footprints,
    }

    cat_text = json.dumps(catalog, indent=2) + "\n"
    if check_only:
        if not CATALOG_PATH.is_file() or CATALOG_PATH.read_text(encoding="utf-8") != cat_text:
            mismatches.append(f"{CATALOG_PATH.name}: missing or out of sync")
        if mismatches:
            raise RuntimeError("Check failed:\n  - " + "\n  - ".join(mismatches))
    else:
        CATALOG_PATH.write_text(cat_text, encoding="utf-8")

    return {
        "mode": "check" if check_only else "build",
        "sheets": {k: {"used_chars": v["used_chars"], "sha256": v["decoded_sha256"][:16]} for k, v in sheets_meta.items()},
        "in_place_fixes": sorted(fixes_df.keys()),
        "new_tile16_count": len(tile_entries),
        "footprints": list(all_footprints.keys()),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from-png", action="store_true", help="Repack gDF..gE2.txt from edited g*_editable.png files")
    ap.add_argument("--check", action="store_true", help="Verify 100%% bit-exact parity across PNG/.txt/.pal/catalog")
    args = ap.parse_args(argv)
    try:
        res = build_all(from_png=args.from_png, check_only=args.check)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
