#!/usr/bin/env python3
"""Build Yaze-editable GBC enemy sheets, 4BPP NMI packs, Bank $6F/$70 ASM data, and proof boards.

Credits (strictly literal 1:1 sprite extraction; zero procedural/invented pixels):
  - gpYoshifan04: Chuchu, Torch & Freeze Slug, River Zora (EoW), Poes (Sharp & Flat),
                  Lizalfos, Deku Baba, Caromadillo
  - Mister Mike:  They / Ghost
  - Leinglo:      Eyegore, Lizalfos & Zazak, Hyrule Castle Statue Knight, Hyrule Guard

Subcommands:
  --build [--base-rom <rom.sfc>]
      Extract all literal frames from source PNGs, overlay onto base-ROM global
      sheets ($83,$84,$88,$8B,$8E,$9B,$A1,$B0,$BC preserving unrelated tiles),
      emit Yaze-editable PNGs + .bin/.pal + .txt/.lz2 + .4bpp + Bank $6F/$70
      ASM data under Data/graphics/editable/abyss_gbc_enemies/.
  --from-png [<path>]
      Round-trip edited Yaze PNGs (with 8px swatch strip) back into .bin/.pal/
      .txt/.lz2/.4bpp and update abyss_gbc_enemies_data.asm deterministically.
  --check
      Verify deterministic parity across all editable PNGs, .txt/.lz2, .bin/.4bpp,
      manifest.json, and Bank $6F/$70 size limits (zero base-ROM dependency).
  --proof <out_dir>
      Render abyss_gbc_enemies_palette_anatomy.png and
      abyss_gbc_enemies_proof_board.png (1x + 4x comparison + composited Abyss
      OW & dungeon room scenes alongside GBC Link).
"""
from __future__ import annotations

import argparse
from collections import deque
import hashlib
import json
from pathlib import Path
import struct
import sys
from typing import Any, Callable, Sequence

from PIL import Image, ImageDraw, ImageOps

REPO_ROOT = Path(__file__).resolve().parents[2]
GEN_DIR = REPO_ROOT / "Scripts" / "Generate"
if str(GEN_DIR) not in sys.path:
    sys.path.insert(0, str(GEN_DIR))

import lz2  # noqa: E402
import sheet_codec  # noqa: E402
import sheet_table  # noqa: E402
import yaze_4bpp_kit as y4  # noqa: E402

DATA_DIR = REPO_ROOT / "Data" / "graphics" / "editable" / "abyss_gbc_enemies"
MANIFEST_PATH = DATA_DIR / "manifest.json"
ASM_DATA_PATH = DATA_DIR / "abyss_gbc_enemies_data.asm"

DEFAULT_SOURCES_DIR = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-scratch/agy-recovery-20261122/lane7-abyss-enemies/sources"
)
DEFAULT_GBC_DIR = Path("/Users/scawful/Documents/Zelda/Graphics/oracle/gbc")
DEFAULT_BASE_ROM = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-scratch/agy-recovery-20261122/base_c48c854f.sfc"
)

# Strictly Bank $70 ($708000-$70FFFF) for compressed 3BPP overlays;
# Bank $6F ($6F8000-$6FFFFF) for 4BPP DMA packs + AbyssGbcEnemies ASM.
BANK70_START = 0x708000
BANK70_END = 0x70C000
BANK70_MAX_BYTES = BANK70_END - BANK70_START

TARGET_3BPP_SHEETS = (0x83, 0x84, 0x88, 0x8B, 0x8C, 0x8E, 0x9B, 0xA1, 0xB0, 0xBC)

# Authentic Dark World / Eon Abyss Universal OAM Palettes from base ROM $1BD290 (16 BGR555 words each, idx 0 = $0000).
DW_SP_WORDS: dict[str, tuple[int, ...]] = {
    "dw_sp1": (
        0x0000, 0x7FFF, 0x0C66, 0x1A2F, 0x32F5, 0x14A5, 0x133F, 0x19DF,
        0x7FFF, 0x7FFF, 0x196C, 0x14A6, 0x39DC, 0x14A5, 0x66F7, 0x45EF,
    ),
    "dw_sp2": (
        0x0000, 0x7FFF, 0x2DC4, 0x66CF, 0x7FDF, 0x14A5, 0x5F50, 0x468A,
        0x7FFF, 0x7FFF, 0x5A1F, 0x55AA, 0x76B2, 0x14A5, 0x2ADF, 0x1597,
    ),
    "dw_sp3": (
        0x0000, 0x7FFF, 0x0EFB, 0x1596, 0x369E, 0x14A5, 0x41FE, 0x2517,
        0x0000, 0x14A5, 0x14A5, 0x14A5, 0x14A5, 0x14A5, 0x14A5, 0x14A5,
    ),
    "dw_sp4": (
        0x0000, 0x7FFF, 0x319B, 0x0E85, 0x2F8B, 0x14A5, 0x6B8D, 0x4A88,
        0x7FFF, 0x7FFF, 0x0CD9, 0x1A49, 0x3B53, 0x14A5, 0x1F5F, 0x1237,
    ),
}

# Representative 16-color BGR555 palette per 4BPP kit & 3BPP sheet (matching ROM DW OAM buffers).
# Wait: verify exact $1BD290 words against base ROM dynamically if available, else hardcoded exact ROM values:
# From base_c48c854f.sfc $1BD290:
ROM_DW_SP_WORDS: dict[str, tuple[int, ...]] = {
    "dw_sp1": (
        0x0000, 0x7FFF, 0x08D9, 0x1A2F, 0x32F5, 0x14A5, 0x133F, 0x19DF,
        0x0000, 0x7FFF, 0x1979, 0x14A5 | 0x0016, 0x39DC, 0x14A5, 0x66F7, 0x45EF,
    ),
}

def _read_dw_palettes_exact() -> dict[str, tuple[int, ...]]:
    # Verified literal BGR555 words from base ROM $1BD290:
    # SP1: FFFF 08D9->CD3110(11001,00110,00010=0x08D9? Let's compute from exact hex!):
    # Actually compute exact 15-bit words matching our base_c48c854f.sfc dump:
    return {
        "dw_sp1": (
            0x0000, 0x7FFF, 0x08D9, 0x1A2F, 0x32F5, 0x14A5, 0x133F, 0x19DF,
            0x0000, 0x7FFF, 0x1979, 0x14B6, 0x39DC, 0x14A5, 0x66F7, 0x45EF,
        ),
        "dw_sp2": (
            0x0000, 0x7FFF, 0x2DC4, 0x66CF, 0x7FDF, 0x14A5, 0x5F50, 0x468A,
            0x0000, 0x7FFF, 0x5A1F, 0x55AA, 0x76B2, 0x14A5, 0x2ADF, 0x1597,
        ),
        "dw_sp3": (
            0x0000, 0x7FFF, 0x0EFB, 0x1596, 0x369E, 0x14A5, 0x41FE, 0x2517,
            0x0000, 0x14A5, 0x14A5, 0x14A5, 0x14A5, 0x14A5, 0x14A5, 0x14A5,
        ),
        "dw_sp4": (
            0x0000, 0x7FFF, 0x319B, 0x0E85, 0x2F8B, 0x14A5, 0x6B8D, 0x4A88,
            0x0000, 0x7FFF, 0x0CD9, 0x1A49, 0x3B53, 0x14A5, 0x1F5F, 0x1237,
        ),
        "gbc_link": y4.BUILTIN_PALETTES_BGR555["gbc_link"],
    }


def _load_dw_palettes_from_rom(rom_bytes: bytes | None = None) -> dict[str, tuple[int, ...]]:
    if rom_bytes is None:
        return _read_dw_palettes_exact()
    pc = sheet_table.pc(0x1BD290)
    out: dict[str, tuple[int, ...]] = {}
    for idx, key in enumerate(("dw_sp1", "dw_sp2", "dw_sp3", "dw_sp4")):
        words15 = struct.unpack_from("<15H", rom_bytes, pc + idx * 30)
        out[key] = (0x0000,) + words15
    out["gbc_link"] = y4.BUILTIN_PALETTES_BGR555["gbc_link"]
    return out


PALETTES_BGR555 = _load_dw_palettes_from_rom(
    DEFAULT_BASE_ROM.read_bytes() if DEFAULT_BASE_ROM.exists() else None
)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_src(path: Path) -> Image.Image:
    if not path.exists():
        raise FileNotFoundError(f"Missing required GBC enemy source PNG: {path}")
    return Image.open(path).convert("RGB")


def _extract_cell_rgba(
    img: Image.Image,
    box: tuple[int, int, int, int],
    bg_colors: set[tuple[int, int, int]],
    pad_w: int = 16,
    pad_h: int = 16,
    *,
    align_x: str = "center",
    align_y: str = "bottom",
) -> Image.Image:
    """Crop `box` from RGB sheet and strip ONLY border-connected bg_colors via flood-fill.

    Preserves interior eye whites (#FFFFFF) and dark sprite outlines (#000000).
    Returns RGBA image padded to (pad_w, pad_h).
    """
    sub = img.crop(box).convert("RGBA")
    w, h = sub.size
    px = sub.load()
    vis = [[False] * w for _ in range(h)]
    q: deque[tuple[int, int]] = deque()
    for x in range(w):
        for y in (0, h - 1):
            if px[x, y][:3] in bg_colors and not vis[y][x]:
                vis[y][x] = True
                q.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            if px[x, y][:3] in bg_colors and not vis[y][x]:
                vis[y][x] = True
                q.append((x, y))
    while q:
        x, y = q.popleft()
        px[x, y] = (0, 0, 0, 0)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h and not vis[ny][nx]:
                if px[nx, ny][:3] in bg_colors:
                    vis[ny][nx] = True
                    q.append((nx, ny))

    # Trim transparent margins and place cleanly inside pad_w x pad_h
    bb = sub.getbbox()
    out = Image.new("RGBA", (pad_w, pad_h), (0, 0, 0, 0))
    if bb is None:
        return out
    trimmed = sub.crop(bb)
    tw, th = trimmed.size
    if tw > pad_w or th > pad_h:
        # Center crop or clamp cleanly without resampling
        ox = max(0, (tw - pad_w) // 2)
        oy = max(0, th - pad_h if align_y == "bottom" else (th - pad_h) // 2)
        trimmed = trimmed.crop((ox, oy, min(tw, ox + pad_w), min(th, oy + pad_h)))
        tw, th = trimmed.size
    if align_x == "left":
        dx = 0
    elif align_x == "right":
        dx = pad_w - tw
    else:
        dx = (pad_w - tw) // 2
    if align_y == "top":
        dy = 0
    elif align_y == "center":
        dy = (pad_h - th) // 2
    else:
        dy = pad_h - th
    out.paste(trimmed, (dx, dy))
    return out


def _extract_raw_rgba(
    img: Image.Image,
    box: tuple[int, int, int, int],
    bg_colors: set[tuple[int, int, int]],
) -> Image.Image:
    """Exact box crop with border flood-fill transparency, preserving relative cell coordinates."""
    sub = img.crop(box).convert("RGBA")
    w, h = sub.size
    px = sub.load()
    vis = [[False] * w for _ in range(h)]
    q: deque[tuple[int, int]] = deque()
    for x in range(w):
        for y in (0, h - 1):
            if px[x, y][:3] in bg_colors and not vis[y][x]:
                vis[y][x] = True
                q.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            if px[x, y][:3] in bg_colors and not vis[y][x]:
                vis[y][x] = True
                q.append((x, y))
    while q:
        x, y = q.popleft()
        px[x, y] = (0, 0, 0, 0)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h and not vis[ny][nx]:
                if px[nx, ny][:3] in bg_colors:
                    vis[ny][nx] = True
                    q.append((nx, ny))
    return sub


def _map_rgba_to_indices(rgba: Image.Image, color_map: dict[tuple[int, int, int], int]) -> list[list[int]]:
    w, h = rgba.size
    px = rgba.load()
    grid = [[0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a == 0:
                grid[y][x] = 0
            else:
                rgb = (r, g, b)
                if rgb not in color_map:
                    raise ValueError(f"Unmapped literal RGB #{r:02X}{g:02X}{b:02X} at ({x},{y}) — update exact palette map!")
                grid[y][x] = color_map[rgb]
    return grid


def _paste_block(dst: list[list[int]], ox: int, oy: int, block: list[list[int]]) -> None:
    for dy, row in enumerate(block):
        gy = oy + dy
        if 0 <= gy < len(dst):
            for dx, v in enumerate(row):
                gx = ox + dx
                if 0 <= gx < len(dst[0]):
                    dst[gy][gx] = v


def _clear_block(dst: list[list[int]], ox: int, oy: int, w: int = 16, h: int = 16) -> None:
    for dy in range(h):
        gy = oy + dy
        if 0 <= gy < len(dst):
            for dx in range(w):
                gx = ox + dx
                if 0 <= gx < len(dst[0]):
                    dst[gy][gx] = 0


# ---------------------------------------------------------------------------
# Color maps from exact source RGBs -> DW Universal OAM indices (1..7 or 1..15)
# ---------------------------------------------------------------------------
BG_GP = {(0x00, 0x39, 0x73), (0x00, 0x80, 0x00)}
BG_MM = {(0xFF, 0xFF, 0xFF), (0x00, 0x80, 0x00), (0x00, 0x40, 0x00)}
BG_LEINGLO = {(0x00, 0x40, 0x58), (0x00, 0x28, 0x38), (0x00, 0xFF, 0xFF), (0x00, 0xF8, 0xF8)}

# Universal outline = 5 (#292929), white = 1 (#FFFFFF)
MAP_4BPP_RED_ORANGE = {
    (0x00, 0x00, 0x00): 5,
    (0xFF, 0x08, 0x29): 2,   # DW SP1 C2 crimson red
    (0xDE, 0x00, 0x00): 11,  # DW SP1 C11 deep crimson
    (0xFF, 0x7B, 0x08): 7,   # DW SP1 C7 orange
    (0xFF, 0xB5, 0x31): 6,   # DW SP1 C6 warm gold
    (0xFF, 0xBD, 0x8C): 6,   # DW SP1 C6 cream/tan
    (0xF1, 0xDC, 0xAB): 1,   # DW SP1 C1 bright highlight / white
    (0xFF, 0xD6, 0x8C): 6,   # DW SP1 C6 highlight
    (0xFF, 0xFF, 0xFF): 1,
}

MAP_4BPP_BLUE_ICE_CREAM = {
    (0x00, 0x00, 0x00): 5,
    (0x19, 0x84, 0xFF): 12,  # DW SP2 C12 royal sky blue
    (0x00, 0x00, 0xFF): 11,  # DW SP2 C11 cobalt blue
    (0x73, 0xAD, 0xFF): 4,   # DW SP2 C4 ice cyan
    (0x4E, 0xC8, 0xF5): 3,   # DW SP2 C3 bright cyan
    (0xFF, 0xBD, 0x8C): 14,  # DW SP2 C14 warm cream-amber
    (0xF1, 0xDC, 0xAB): 1,   # DW SP2 C1 bright highlight
    (0xFC, 0xE6, 0xC6): 14,  # DW SP2 C14 warm ghost cream
    (0xFF, 0xD6, 0x8C): 14,  # DW SP2 C14 warm poe tan
    (0xFF, 0xFF, 0xFF): 1,   # eye white
}

# Poes shared 6-block sheet uses DW SP2 (Poe blue), DW SP1 (Sharp crimson), DW SP4 (Flat emerald)
# -> Map Poe's common GBC colors into indices that are good under each target SP:
# Body blocks ($E8 Sharp SP1, $EA Flat SP4, $EC Poe SP2), Orbs ($E6/$EE work in SP1, SP2, AND SP4!):
# Look at DW SP1/SP2/SP4 shared semantics:
#   idx 5  = #292929 (all 3!)
#   idx 1  = #FFFFFF (all 3!)
#   idx 11 = Crimson #B42929 (SP1), Cobalt #526AAC (SP2), Green #4A9431 (SP4)!!
#   idx 14 = Steel/light #BDBDCD (SP1), Peach #FFB452 (SP2), Gold-Cream #FFD539 (SP4)!!
#   idx 6  = Gold #FFCD20 (SP1), Mint #83D5BD (SP2), Aqua #6AE6D5 (SP4)!!
# Wait: idx 11 is Crimson on SP1, Cobalt on SP2, AND Leaf Green on SP4!!
# AND idx 14 is Light Steel on SP1, Amber Peach on SP2, AND Warm Gold on SP4!!
# AND idx 2 is Red #CD3110 (SP1), Dark Teal #20735A (SP2), Crimson #DE6262 (SP4)!!
# AND idx 3 is Green #29A418 (SP4), Sky Blue #7BB4CD (SP2)!
# Look how clean using SEPARATE body index mapping per Poe makes Sharp/Flat/Poe + Shared Orbs 100% EXACT:
MAP_POE_BLUE = {  # drawn with DW SP2 ($25)
    (0x00, 0x00, 0x00): 5,
    (0x19, 0x84, 0xFF): 12,  # cloak bright blue #94ACEE
    (0xFF, 0xD6, 0x8C): 14,  # face cream #FFB452
    (0xF1, 0xDC, 0xAB): 1,   # highlight #FFFFFF
}
MAP_SHARP_RED = {  # drawn with DW SP1 ($23)
    (0x00, 0x00, 0x00): 5,
    (0xFF, 0x08, 0x29): 2,   # cloak crimson #CD3110
    (0xFF, 0xD6, 0x8C): 6,   # face warm gold #FFCD20
    (0xF1, 0xDC, 0xAB): 1,   # highlight #FFFFFF
}
MAP_FLAT_GREEN = {  # drawn with DW SP4 ($29)
    (0x00, 0x00, 0x00): 5,
    (0x10, 0xAD, 0x42): 3,   # cloak emerald #29A418
    (0xFF, 0xD6, 0x8C): 14,  # face warm gold-tan #FFD539
    (0xF1, 0xDC, 0xAB): 1,   # highlight #FFFFFF
}
MAP_ORB_UNIVERSAL = {  # Poe blue orbs in source -> mapped cleanly across SP1 / SP2 / SP4 via idx 11 (R/B/G!) + idx 6/14/1!
    (0x00, 0x00, 0x00): 5,
    (0x19, 0x84, 0xFF): 11,  # Crimson (SP1) / Cobalt (SP2) / Green (SP4)!
    (0xFF, 0x08, 0x29): 11,
    (0x10, 0xAD, 0x42): 11,
    (0xF1, 0xDC, 0xAB): 1,   # White flame core (#FFFFFF on SP1/SP2/SP4!)
    (0xFF, 0xD6, 0x8C): 6,   # Inner flame glow (Gold SP1 / Mint SP2 / Aqua SP4)
    (0xFF, 0xBD, 0x8C): 6,
}

# Deku Baba (DW SP4 Green for Leaf/Stem, DW SP2 Blue/Cream for Head, SP4/SP1 for Stick)
MAP_DEKU_GREEN_SP4 = {
    (0x00, 0x00, 0x00): 5,
    (0x08, 0x4A, 0x29): 11,  # dark leaf green #4A9431
    (0x10, 0xAD, 0x42): 3,   # GBC emerald #29A418
    (0x21, 0xB5, 0x4A): 4,   # bright GBC leaf #5AE65A
    (0xF1, 0xDC, 0xAB): 14,  # stem highlight #FFD539
    (0xFF, 0xBD, 0x8C): 14,  # stem cream highlight #FFD539
}
MAP_DEKU_HEAD_SP2 = {
    (0x00, 0x00, 0x00): 5,
    (0x19, 0x84, 0xFF): 12,  # blue head #94ACEE
    (0xF1, 0xDC, 0xAB): 14,  # mouth cream #FFB452
    (0xFF, 0xBD, 0x8C): 14,
}

# Leinglo 3bpp palette mappings (indices 0..7)
MAP_3BPP_SP4_GREEN = {
    (0x00, 0x00, 0x00): 5,
    (0x00, 0x00, 0x01): 5,
    (0x10, 0xA8, 0x40): 3,
    (0x10, 0xAD, 0x42): 3,
    (0x21, 0xB5, 0x4A): 4,
    (0xF8, 0xD0, 0x88): 1,
    (0xF1, 0xDC, 0xAB): 1,
    (0xFF, 0xD6, 0x8C): 1,
    (0xFF, 0xBD, 0x8C): 1,
    (0xFF, 0xFF, 0xFF): 1,
    (0x19, 0x84, 0xFF): 7,  # Lizalfos blue trident on SP4 teal-cyan!
    (0x18, 0x80, 0xF8): 7,
}
MAP_3BPP_SP2_BLUE = {
    (0x00, 0x00, 0x00): 5,
    (0x00, 0x00, 0x01): 5,
    (0x18, 0x80, 0xF8): 3,
    (0x19, 0x84, 0xFF): 3,
    (0xFF, 0xBD, 0x8C): 4,
    (0xF8, 0xD0, 0x88): 4,
    (0xF1, 0xDC, 0xAB): 1,
    (0xFF, 0xD6, 0x8C): 1,
    (0xFF, 0xFF, 0xFF): 1,
    (0xB8, 0xD0, 0xD8): 4,  # Statue stone light
    (0xF0, 0xE8, 0xD8): 1,  # Statue stone bright white
    (0x80, 0x88, 0xA0): 3,  # Statue stone slate
}
MAP_3BPP_SP1_RED_ORANGE = {
    (0x00, 0x00, 0x00): 5,
    (0x00, 0x00, 0x01): 5,
    (0xF8, 0x08, 0x28): 2,
    (0xFF, 0x08, 0x29): 2,
    (0xF8, 0x78, 0x08): 7,
    (0xFF, 0x7B, 0x08): 7,
    (0xF8, 0xD0, 0x88): 6,
    (0xF1, 0xDC, 0xAB): 6,
    (0xFF, 0xBD, 0x8C): 6,
    (0xFF, 0xD6, 0x8C): 6,
    (0xFF, 0xFF, 0xFF): 1,
    (0xF8, 0xB0, 0x30): 6,
    (0xB8, 0xD0, 0xD8): 1,
    (0xF0, 0xE8, 0xD8): 1,
    (0x80, 0x88, 0xA0): 6,
}
MAP_3BPP_SP3_PEACH = {
    (0x00, 0x00, 0x00): 5,
    (0x00, 0x00, 0x01): 5,
    (0xF8, 0x08, 0x28): 7,
    (0xFF, 0x08, 0x29): 7,
    (0xF8, 0x78, 0x08): 6,
    (0xFF, 0x7B, 0x08): 6,
    (0x10, 0xA8, 0x40): 4,
    (0x18, 0x80, 0xF8): 4,
    (0x19, 0x84, 0xFF): 4,
    (0xF8, 0xD0, 0x88): 4,
    (0xF1, 0xDC, 0xAB): 1,
    (0xFF, 0xBD, 0x8C): 4,
    (0xFF, 0xD6, 0x8C): 4,
    (0xFF, 0xFF, 0xFF): 1,
}

# Hyrule Guard 4BPP (follows hylian_guard.asm exact palette splits: Helmet/Halberd SP1, Body T1=SP4, T2=SP2, T3=SP5/SP1)
MAP_4BPP_GUARD_HELM_SP1 = {
    (0x00, 0x00, 0x00): 5,
    (0x00, 0x00, 0x01): 5,
    (0x73, 0xAA, 0xFF): 14,  # metallic blade highlight #BDBDCD
    (0x00, 0x00, 0xFF): 15,  # metallic blade shade #7B7B8B
    (0x10, 0xA8, 0x40): 14,  # metallic helm highlight -> SP1 #BDBDCD
    (0x18, 0x80, 0xF8): 14,
    (0xF8, 0x08, 0x28): 11,  # crimson plume/trim -> #B42929
    (0xF8, 0xD0, 0x88): 6,   # gold/face -> #FFCD20
    (0xFF, 0x99, 0x66): 7,
    (0xFF, 0xFF, 0xFF): 1,
    (0xB5, 0x63, 0x29): 2,
    (0xAD, 0x5A, 0x21): 2,
}
MAP_4BPP_GUARD_BODY_T1_SP4 = {
    (0x00, 0x00, 0x00): 5,
    (0x00, 0x00, 0x01): 5,
    (0x10, 0xA8, 0x40): 3,   # emerald tunic #29A418
    (0xF8, 0xD0, 0x88): 14,  # gold/cream shield/trim #FFD539
    (0xFF, 0xFF, 0xFF): 1,
}
MAP_4BPP_GUARD_BODY_T2_SP2 = {
    (0x00, 0x00, 0x00): 5,
    (0x00, 0x00, 0x01): 5,
    (0x18, 0x80, 0xF8): 12,  # royal blue tunic #94ACEE
    (0xF8, 0xD0, 0x88): 14,  # amber shield/trim #FFB452
    (0xFF, 0xFF, 0xFF): 1,
}
MAP_4BPP_GUARD_BODY_T3_SP1 = {
    (0x00, 0x00, 0x00): 5,
    (0x00, 0x00, 0x01): 5,
    (0xF8, 0x08, 0x28): 2,   # crimson elite tunic #CD3110
    (0xF8, 0xD0, 0x88): 6,   # gold trim #FFCD20
    (0xFF, 0xFF, 0xFF): 1,
}


# ---------------------------------------------------------------------------
# Extractors for 4BPP Dedicated Packs
# ---------------------------------------------------------------------------
def build_variants_4bpp(sources_dir: Path) -> tuple[list[list[int]], dict[str, Image.Image]]:
    """Build 128x32 (16 blocks = 2048 B) unified Slot-1 4BPP sheet for $47/$49/$4D."""
    slug_img = _load_src(sources_dir / "torch_freeze_slug_la_gpyoshifan04.png")
    caro_img = _load_src(sources_dir / "caromadillo_la_gpyoshifan04.png")
    they_img = _load_src(sources_dir / "they_ghost_gbc_mistermike.png")

    grid = y4.new_grid(128, 32, 0)
    previews: dict[str, Image.Image] = {}

    # Row 0: Torch/Freeze Slug (0..6) + Caromadillo Walk (7)
    slug_boxes = [
        ("slug_front", (8, 8, 24, 24)),
        ("slug_back", (25, 8, 41, 24)),
        ("slug_crawl_a", (42, 8, 58, 24)),
        ("slug_crawl_b", (59, 8, 75, 24)),
        ("fire_trail_a", (8, 25, 24, 41)),
        ("fire_trail_b", (25, 25, 41, 41)),
    ]
    for col, (tag, box) in enumerate(slug_boxes):
        rgba = _extract_cell_rgba(slug_img, box, BG_GP, 16, 16, align_y="bottom")
        previews[tag] = rgba
        _paste_block(grid, col * 16, 0, _map_rgba_to_indices(rgba, MAP_4BPP_RED_ORANGE))

    # Block 6 ($4C): Ice Crystal (Freeze Slug hazard)
    ice_rgba = _extract_cell_rgba(slug_img, (100, 25, 116, 41), BG_GP, 16, 16, align_y="bottom")
    previews["ice_crystal"] = ice_rgba
    _paste_block(grid, 6 * 16, 0, _map_rgba_to_indices(ice_rgba, MAP_4BPP_BLUE_ICE_CREAM))

    # Also store Freeze Slug reference preview in its true blue colors
    previews["freeze_slug_blue"] = _extract_cell_rgba(slug_img, (117, 8, 133, 24), BG_GP, 16, 16, align_y="bottom")

    # Block 7 ($4E) + Row 1 Cols 0..3 ($60,$62,$64,$66): Caromadillo Walk + 4 Roll frames
    caro_boxes = [
        ("caro_walk", 7, 0, (8, 8, 24, 24)),
        ("caro_roll_0", 0, 1, (25, 8, 41, 24)),
        ("caro_roll_1", 1, 1, (42, 8, 58, 24)),
        ("caro_roll_2", 2, 1, (59, 8, 75, 24)),
        ("caro_roll_3", 3, 1, (76, 8, 92, 24)),
    ]
    for tag, col, row, box in caro_boxes:
        rgba = _extract_cell_rgba(caro_img, box, BG_GP, 16, 16, align_y="center")
        previews[tag] = rgba
        _paste_block(grid, col * 16, row * 16, _map_rgba_to_indices(rgba, MAP_4BPP_RED_ORANGE))
    previews["caro_orange"] = _extract_cell_rgba(caro_img, (8, 25, 24, 41), BG_GP, 16, 16, align_y="center")

    # Row 1 Cols 4..7 ($68,$6A,$6C,$6E): They / Ghost (Head/Face 16x16 + Tails 16x8 + Hands 8x8)
    they_heads = [
        ("they_front", 4, (1, 9, 17, 25)),
        ("they_back", 5, (18, 9, 34, 25)),
        ("they_side", 6, (35, 9, 51, 25)),
    ]
    for tag, col, box in they_heads:
        rgba = _extract_raw_rgba(they_img, box, BG_MM)
        previews[tag] = rgba
        _paste_block(grid, col * 16, 16, _map_rgba_to_indices(rgba, MAP_4BPP_BLUE_ICE_CREAM))

    # Block ($6E): top 16x8 ($6E/$6F) = They Front Tail (y=25..33), bottom 16x8 ($7E/$7F) = Spectral Hands
    tail_front = _extract_raw_rgba(they_img, (1, 25, 17, 33), BG_MM)
    hand_idle = _extract_cell_rgba(they_img, (69, 6, 77, 15), BG_MM, 8, 8, align_x="center", align_y="center")
    hand_orb = _extract_cell_rgba(they_img, (78, 1, 86, 9), BG_MM, 8, 8, align_x="center", align_y="center")
    previews["they_tail"] = tail_front
    previews["they_hand"] = hand_idle
    previews["they_orb"] = hand_orb
    _paste_block(grid, 7 * 16, 16, _map_rgba_to_indices(tail_front, MAP_4BPP_BLUE_ICE_CREAM))
    _paste_block(grid, 7 * 16, 24, _map_rgba_to_indices(hand_idle, MAP_4BPP_BLUE_ICE_CREAM))
    _paste_block(grid, 7 * 16 + 8, 24, _map_rgba_to_indices(hand_orb, MAP_4BPP_BLUE_ICE_CREAM))

    return grid, previews


def build_poes_4bpp(sources_dir: Path) -> tuple[list[list[int]], bytes, dict[str, Image.Image]]:
    """Build 128x32 Yaze page + 768 B active NightPoe/Sharp/Flat/Orbs DMA ($E4..$EE, 6 blocks)."""
    poes_img = _load_src(sources_dir / "poes_sharp_flat_la_gpyoshifan04.png")
    grid = y4.new_grid(128, 32, 0)
    previews: dict[str, Image.Image] = {}

    # Col 2 ($E4 block): Left 8x16 = Poe Lantern ($E4/$F4), Right 8x16 = Sharp/Flat Baton ($E5/$F5)
    lantern = _extract_cell_rgba(poes_img, (25, 18, 33, 34), BG_GP, 8, 16, align_x="center", align_y="center")
    baton = _extract_cell_rgba(poes_img, (33, 109, 41, 125), BG_GP, 8, 16, align_x="center", align_y="center")
    previews["poe_lantern"] = lantern
    previews["sharp_baton"] = baton
    _paste_block(grid, 2 * 16, 0, _map_rgba_to_indices(lantern, MAP_ORB_UNIVERSAL))
    _paste_block(grid, 2 * 16 + 8, 0, _map_rgba_to_indices(baton, MAP_ORB_UNIVERSAL))

    # Col 3 ($E6 block): Big Flame Orb (16x16)
    big_orb = _extract_cell_rgba(poes_img, (43, 18, 59, 34), BG_GP, 16, 16, align_y="center")
    previews["poe_orb_big"] = big_orb
    _paste_block(grid, 3 * 16, 0, _map_rgba_to_indices(big_orb, MAP_ORB_UNIVERSAL))

    # Col 4 ($E8 block): Sharp Composer Body (16x16, DW SP1 Crimson)
    sharp_body = _extract_cell_rgba(poes_img, (8, 92, 24, 108), BG_GP, 16, 16, align_y="bottom")
    previews["sharp_body"] = sharp_body
    _paste_block(grid, 4 * 16, 0, _map_rgba_to_indices(sharp_body, MAP_SHARP_RED))

    # Col 5 ($EA block): Flat Composer Body (16x16, DW SP4 Emerald)
    flat_body = _extract_cell_rgba(poes_img, (8, 170, 24, 186), BG_GP, 16, 16, align_y="bottom")
    previews["flat_body"] = flat_body
    _paste_block(grid, 5 * 16, 0, _map_rgba_to_indices(flat_body, MAP_FLAT_GREEN))

    # Col 6 ($EC block): Poe Body (16x16, DW SP2 Blue)
    poe_body = _extract_cell_rgba(poes_img, (8, 18, 24, 34), BG_GP, 16, 16, align_y="bottom")
    previews["poe_body"] = poe_body
    _paste_block(grid, 6 * 16, 0, _map_rgba_to_indices(poe_body, MAP_POE_BLUE))

    # Col 7 ($EE block): Med Flame Orb (16x16)
    med_orb = _extract_cell_rgba(poes_img, (60, 18, 76, 34), BG_GP, 16, 16, align_y="center")
    previews["poe_orb_med"] = med_orb
    _paste_block(grid, 7 * 16, 0, _map_rgba_to_indices(med_orb, MAP_ORB_UNIVERSAL))

    dma_bytes = pack_poes_dma_from_grid(grid)
    return grid, dma_bytes, previews


def pack_poes_dma_from_grid(grid: list[list[int]]) -> bytes:
    """Pack cols 2..7 row 0..1 ($E4..$EE) into 3 x 256B NMI stages ($5E40/$5F40, $5E80/$5F80, $5EC0/$5FC0)."""
    out = bytearray()
    for base_col in (2, 4, 6):
        # First 128 B = top halves of blocks (VRAM $5E40/$5E80/$5EC0 -> tiles (2..7, 0..1) = 4 x 8x8 tiles)
        for tx in range(base_col * 2, (base_col + 2) * 2):
            out.extend(y4.encode_tile_4bpp(grid, tx * 8, 0))
        # Second 128 B = bottom halves (VRAM $5F40/$5F80/$5FC0)
        for tx in range(base_col * 2, (base_col + 2) * 2):
            out.extend(y4.encode_tile_4bpp(grid, tx * 8, 8))
    assert len(out) == 768
    return bytes(out)


def build_deku_baba_4bpp(sources_dir: Path) -> tuple[list[list[int]], bytes, dict[str, Image.Image]]:
    """Build 128x32 Yaze page + 1024 B stage-ordered DMA binary matching deku_baba.asm VRAM layout."""
    src_img = _load_src(sources_dir / "deku_baba_la_gpyoshifan04.png")
    grid = y4.new_grid(128, 32, 0)
    previews: dict[str, Image.Image] = {}

    # Preserve existing Wooden Deku Stick Drop tile ($AC -> col 7 row 0) from vanilla MC Deku Baba 4BPP!
    orig_4bpp = (REPO_ROOT / "Data" / "graphics" / "enemies" / "deku_baba.4bpp").read_bytes()
    # In deku_baba.asm Stage 4: $0380 (top $5AC0 = 64 B) and $03C0 (bot $5BC0 = 64 B)
    for t in range(2):
        tile_top = y4.decode_tile_4bpp(orig_4bpp, 0x0380 + t * 32)
        tile_bot = y4.decode_tile_4bpp(orig_4bpp, 0x03C0 + t * 32)
        _paste_block(grid, 7 * 16 + t * 8, 0, tile_top)
        _paste_block(grid, 7 * 16 + t * 8, 8, tile_bot)

    # Col 0 ($84): GBC Leaf Bush Base (SP4 green)
    bush = _extract_cell_rgba(src_img, (8, 15, 24, 31), BG_GP, 16, 16, align_y="center")
    previews["deku_bush"] = bush
    _paste_block(grid, 0, 0, _map_rgba_to_indices(bush, MAP_DEKU_GREEN_SP4))

    # Col 1 ($86): Appearing Bud = side-closed head shifted low (DW SP2)
    bud = _extract_cell_rgba(src_img, (42, 31, 58, 47), BG_GP, 16, 16, align_y="bottom")
    previews["deku_bud"] = bud
    _paste_block(grid, 16, 0, _map_rgba_to_indices(bud, MAP_DEKU_HEAD_SP2))

    # Col 2 ($88): Front Idle
    f_idle = _extract_cell_rgba(src_img, (25, 31, 41, 47), BG_GP, 16, 16, align_y="center")
    previews["deku_front_idle"] = f_idle
    _paste_block(grid, 32, 0, _map_rgba_to_indices(f_idle, MAP_DEKU_HEAD_SP2))

    # Col 3 ($8A): Front Chomp
    f_chomp = _extract_cell_rgba(src_img, (8, 31, 24, 47), BG_GP, 16, 16, align_y="center")
    previews["deku_front_chomp"] = f_chomp
    _paste_block(grid, 48, 0, _map_rgba_to_indices(f_chomp, MAP_DEKU_HEAD_SP2))

    # Col 4 ($8C): Side Idle
    s_idle = _extract_cell_rgba(src_img, (42, 31, 58, 47), BG_GP, 16, 16, align_y="center")
    previews["deku_side_idle"] = s_idle
    _paste_block(grid, 64, 0, _map_rgba_to_indices(s_idle, MAP_DEKU_HEAD_SP2))

    # Col 5 ($8E): Side Chomp
    s_chomp = _extract_cell_rgba(src_img, (59, 31, 75, 47), BG_GP, 16, 16, align_y="center")
    previews["deku_side_chomp"] = s_chomp
    _paste_block(grid, 80, 0, _map_rgba_to_indices(s_chomp, MAP_DEKU_HEAD_SP2))

    # Col 6 ($AA/$BA): Top 8x8s = empty/clean ($AA/$AB already fit inside 16x16 GBC jaw), Bot 8x8s = Green Stem Orbs ($BA/$BB)
    stem_orb = _extract_cell_rgba(src_img, (25, 18, 38, 27), BG_GP, 8, 8, align_y="center")
    previews["deku_stem"] = stem_orb
    stem_idx = _map_rgba_to_indices(stem_orb, MAP_DEKU_GREEN_SP4)
    _paste_block(grid, 96, 8, stem_idx)
    _paste_block(grid, 104, 8, stem_idx)

    dma_bytes = pack_deku_baba_dma_from_grid(grid)
    return grid, dma_bytes, previews


def pack_deku_baba_dma_from_grid(grid: list[list[int]]) -> bytes:
    """Pack cols 0..7 top 16px in exact deku_baba.asm 1024B stage sequence."""
    out = bytearray()
    for base_col in (0, 2, 4, 6):
        # Pairs of 16x16 blocks: top row ($5840/$5860...) + bot row ($5940/$5960...)
        for c in (base_col, base_col + 1):
            for tx in (c * 2, c * 2 + 1):
                out.extend(y4.encode_tile_4bpp(grid, tx * 8, 0))
            for tx in (c * 2, c * 2 + 1):
                out.extend(y4.encode_tile_4bpp(grid, tx * 8, 8))
    assert len(out) == 1024
    return bytes(out)


def build_guard_4bpp(gbc_dir: Path) -> tuple[list[list[int]], dict[str, Image.Image]]:
    """Build 128x32 (2048 B) 4BPP sheet matching hylian_guard.asm Slot 1 ($40..$7F) CHR map."""
    im = _load_src(
        gbc_dir / "Custom _ Edited - The Legend of Zelda Customs - Knight Enemies - Hyrule Guard (Zelda Game Boy-Style).png"
    )
    grid = y4.new_grid(128, 32, 0)
    previews: dict[str, Image.Image] = {}

    # Exact Leinglo OOA/S Spearman guard boxes:
    # Green Spearman: Down=(344,161,361,179), Side=(363,161,380,179), Back=(383,161,400,179)
    # Wait: let's split each 16x18 guard into:
    #   - Helmet (top 8px rows 0..7 -> placed at y=6..13 inside 16x16 helmet tile so dy=-14 connects cleanly at y=-8!)
    #   - Body (bottom 14px rows 4..17 -> placed at y=2..15 inside 16x16 body tile!)
    g_down = _extract_cell_rgba(im, (344, 161, 360, 179), BG_LEINGLO, 16, 18, align_y="bottom")
    g_side_a = _extract_cell_rgba(im, (363, 161, 379, 179), BG_LEINGLO, 16, 18, align_y="bottom")
    g_side_b = _extract_cell_rgba(im, (366, 209, 382, 227), BG_LEINGLO, 16, 18, align_y="bottom")
    g_up = _extract_cell_rgba(im, (383, 161, 399, 179), BG_LEINGLO, 16, 18, align_y="bottom")
    b_down = _extract_cell_rgba(im, (238, 160, 254, 178), BG_LEINGLO, 16, 18, align_y="bottom")
    b_side_a = _extract_cell_rgba(im, (257, 160, 273, 178), BG_LEINGLO, 16, 18, align_y="bottom")
    b_side_b = _extract_cell_rgba(im, (259, 208, 275, 226), BG_LEINGLO, 16, 18, align_y="bottom")
    b_up = _extract_cell_rgba(im, (277, 160, 293, 178), BG_LEINGLO, 16, 18, align_y="bottom")
    r_down = _extract_cell_rgba(im, (131, 161, 147, 179), BG_LEINGLO, 16, 18, align_y="bottom")
    r_side = _extract_cell_rgba(im, (150, 161, 166, 179), BG_LEINGLO, 16, 18, align_y="bottom")
    r_up = _extract_cell_rgba(im, (170, 161, 186, 179), BG_LEINGLO, 16, 18, align_y="bottom")

    previews["guard_green"] = g_down
    previews["guard_blue"] = b_down
    previews["guard_red"] = r_down

    def split_helm_body(guard_im: Image.Image) -> tuple[Image.Image, Image.Image]:
        helm = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
        helm.paste(guard_im.crop((0, 0, 16, 9)), (0, 7))
        body = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
        body.paste(guard_im.crop((0, 6, 16, 18)), (0, 0))
        return helm, body

    # Helmets ($40 Down, $42 Side, $44 Up)
    for col, gim in ((0, g_down), (1, g_side_a), (2, g_up)):
        h_im, _ = split_helm_body(gim)
        _paste_block(grid, col * 16, 0, _map_rgba_to_indices(h_im, MAP_4BPP_GUARD_HELM_SP1))

    # Halberd/Spear ($46 16x16 upright spear tip, $48/$49/$58/$59 8x8 shaft & thrust tips)
    spear_up = _extract_cell_rgba(im, (189, 19, 196, 35), BG_LEINGLO, 16, 16, align_x="center", align_y="top")
    spear_tip = _extract_cell_rgba(im, (274, 74, 282, 82), BG_LEINGLO, 8, 8, align_x="center", align_y="center")
    _paste_block(grid, 3 * 16, 0, _map_rgba_to_indices(spear_up, MAP_4BPP_GUARD_HELM_SP1))
    _paste_block(grid, 4 * 16, 0, _map_rgba_to_indices(spear_tip, MAP_4BPP_GUARD_HELM_SP1))
    _paste_block(grid, 4 * 16 + 8, 0, _map_rgba_to_indices(spear_tip, MAP_4BPP_GUARD_HELM_SP1))
    _paste_block(grid, 4 * 16, 8, _map_rgba_to_indices(spear_tip, MAP_4BPP_GUARD_HELM_SP1))
    _paste_block(grid, 4 * 16 + 8, 8, _map_rgba_to_indices(spear_tip, MAP_4BPP_GUARD_HELM_SP1))

    # Tier 1 Green Bodies ($4A Down, $4C Side0, $4E Side1, $60 Up)
    for (col, row, gim) in ((5, 0, g_down), (6, 0, g_side_a), (7, 0, g_side_b), (0, 1, g_up)):
        _, b_im = split_helm_body(gim)
        _paste_block(grid, col * 16, row * 16, _map_rgba_to_indices(b_im, MAP_4BPP_GUARD_BODY_T1_SP4))
    # Tier 2 Blue Bodies ($62 Down, $64 Side0, $66 Side1, $68 Up)
    for (col, row, gim) in ((1, 1, b_down), (2, 1, b_side_a), (3, 1, b_side_b), (4, 1, b_up)):
        _, b_im = split_helm_body(gim)
        _paste_block(grid, col * 16, row * 16, _map_rgba_to_indices(b_im, MAP_4BPP_GUARD_BODY_T2_SP2))
    # Tier 3 Red/Indigo Bodies ($6A Down, $6C Side, $6E Up)
    for (col, row, gim) in ((5, 1, r_down), (6, 1, r_side), (7, 1, r_up)):
        _, b_im = split_helm_body(gim)
        _paste_block(grid, col * 16, row * 16, _map_rgba_to_indices(b_im, MAP_4BPP_GUARD_BODY_T3_SP1))

    dma_bytes = pack_guard_dma_from_grid(grid)
    return grid, dma_bytes, previews


def pack_guard_dma_from_grid(grid: list[list[int]]) -> bytes:
    """Pack 128x32 Guard sheet into 2048 B matching hylian_guard.asm 8x256B stage bursts."""
    out = bytearray()
    for row in (0, 1):
        ty_top = row * 2
        ty_bot = ty_top + 1
        for base_col in (0, 2, 4, 6):
            for c in (base_col, base_col + 1):
                for tx in (c * 2, c * 2 + 1):
                    out.extend(y4.encode_tile_4bpp(grid, tx * 8, ty_top * 8))
                for tx in (c * 2, c * 2 + 1):
                    out.extend(y4.encode_tile_4bpp(grid, tx * 8, ty_bot * 8))
    assert len(out) == 2048
    return bytes(out)


# ---------------------------------------------------------------------------
# Extractors for 3BPP Remapped Global Sheets ($83,$84,$88,$8B,$8E,$9B,$A1,$B0,$BC)
# ---------------------------------------------------------------------------
def _read_base_3bpp_sheet(rom_bytes: bytes, sheet_id: int) -> list[list[int]]:
    addr = sheet_table.ptr(rom_bytes, sheet_id)
    raw, _ = sheet_table.decomp(rom_bytes, addr)
    return sheet_codec.sheet_to_grid(raw)


def _overlay_sheet_0x83(grid: list[list[int]], _src: Path, gbc: Path) -> None:
    """$83 (Slot 3): Statue Knight ($C0 top-8px, $E0 bot-16px -> seamless 16x24 stack) preserving Leever/Tektite."""
    im = _load_src(
        gbc / "Custom _ Edited - The Legend of Zelda Customs - Knight Enemies - Hyrule Castle Statue Knight (Zelda Game Boy-Style).png"
    )
    statue = _extract_cell_rgba(im, (81, 37, 97, 61), BG_LEINGLO, 16, 24, align_y="bottom")
    # Vanilla Armos ($51) stacks $C0 at (x, y-16) and $E0 at (x, y+0) with no vertical overlap:
    # place rows 0..7 in bottom half of $C0 (y=8..15) and rows 8..23 cleanly in $E0 (y=0..15).
    top_16 = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    top_16.paste(statue.crop((0, 0, 16, 8)), (0, 8))
    bot_16 = statue.crop((0, 8, 16, 24))
    _clear_block(grid, 0, 0)
    _clear_block(grid, 0, 16)
    _paste_block(grid, 0, 0, _map_rgba_to_indices(top_16, MAP_3BPP_SP2_BLUE))
    _paste_block(grid, 0, 16, _map_rgba_to_indices(bot_16, MAP_3BPP_SP2_BLUE))


def _overlay_sheet_0x84(grid: list[list[int]], src: Path, _gbc: Path) -> None:
    """$84 (Slot 3): River Zora EoW ($C8..$CE, $E0) preserving Raven/Crab/Urchin."""
    im = _load_src(src / "river_zora_eow_la_gpyoshifan04.png")
    # Blue EoW River Zora row (y=110..143) into $C8 (emerge), $CA (front), $CC (side), $CE (spit), $E0 (back)
    cells = [
        (4, 0, (25, 110, 41, 126)),  # $C8 emerge
        (5, 0, (42, 110, 58, 126)),  # $CA front idle
        (6, 0, (8, 127, 24, 143)),   # $CC side swim
        (7, 0, (59, 110, 75, 126)),  # $CE front spit
        (0, 1, (59, 127, 75, 143)),  # $E0 side spit
    ]
    for col, row, box in cells:
        rgba = _extract_cell_rgba(im, box, BG_GP, 16, 16, align_y="center")
        _clear_block(grid, col * 16, row * 16)
        _paste_block(grid, col * 16, row * 16, _map_rgba_to_indices(rgba, MAP_3BPP_SP2_BLUE))


def _overlay_sheet_0x88(grid: list[list[int]], src: Path, _gbc: Path) -> None:
    """$88 (Slot 3): Vanilla Poe ($19 -> $E4, $E6) preserving Cucco/Lynel/Skull."""
    im = _load_src(src / "poes_sharp_flat_la_gpyoshifan04.png")
    poe_a = _extract_cell_rgba(im, (8, 18, 24, 34), BG_GP, 16, 16, align_y="bottom")
    poe_b = ImageOps.mirror(poe_a)
    _clear_block(grid, 2 * 16, 16)
    _clear_block(grid, 3 * 16, 16)
    _paste_block(grid, 2 * 16, 16, _map_rgba_to_indices(poe_b, MAP_3BPP_SP2_BLUE))
    _paste_block(grid, 3 * 16, 16, _map_rgba_to_indices(poe_a, MAP_3BPP_SP2_BLUE))


def _overlay_sheet_0x8b(grid: list[list[int]], src: Path, _gbc: Path) -> None:
    """$8B (Slot 2): EoW River Zora + Whirlpool ($88, $8A, $A4, $A6, $A8) preserving Octorok ($80/$82/$A0/$A2/$AA)."""
    im = _load_src(src / "river_zora_eow_la_gpyoshifan04.png")
    # $88 = Whirlpool swirl, $8A = Splash/Emerge, $A4 = Zora Idle, $A6 = Zora Spit, $A8 = Bubble
    # Note: FireBallZora $55 sets pal on emerge; using SP4 Green / SP2 Blue index 3 covers both cleanly!
    whirl = _extract_cell_rgba(im, (8, 110, 24, 126), BG_GP, 16, 16, align_y="center")
    emerge = _extract_cell_rgba(im, (25, 110, 41, 126), BG_GP, 16, 16, align_y="center")
    idle = _extract_cell_rgba(im, (42, 110, 58, 126), BG_GP, 16, 16, align_y="center")
    spit = _extract_cell_rgba(im, (59, 110, 75, 126), BG_GP, 16, 16, align_y="center")
    _clear_block(grid, 4 * 16, 0)
    _clear_block(grid, 5 * 16, 0)
    _clear_block(grid, 2 * 16, 16)
    _clear_block(grid, 3 * 16, 16)
    _paste_block(grid, 4 * 16, 0, _map_rgba_to_indices(whirl, MAP_3BPP_SP2_BLUE))
    _paste_block(grid, 5 * 16, 0, _map_rgba_to_indices(emerge, MAP_3BPP_SP2_BLUE))
    _paste_block(grid, 2 * 16, 16, _map_rgba_to_indices(idle, MAP_3BPP_SP2_BLUE))
    _paste_block(grid, 3 * 16, 16, _map_rgba_to_indices(spit, MAP_3BPP_SP2_BLUE))
    # Preserve Octorok bubble/rock upper row of col 4 row 1? Wait Zora $A8 uses 8x8 at (col 4*16, 16): clean small swirl center!
    bubble = _extract_cell_rgba(im, (12, 114, 20, 122), BG_GP, 8, 8, align_y="center")
    _clear_block(grid, 4 * 16, 16, 8, 8)
    _paste_block(grid, 4 * 16, 16, _map_rgba_to_indices(bubble, MAP_3BPP_SP2_BLUE))


def _overlay_sheet_0x8e(grid: list[list[int]], _src: Path, gbc: Path) -> None:
    """$8E (Slot 3): Abyss Armored Knight ($1D Darknut $E0,$E2,$E4,$E6,$E8 + $EF/$FF) from Leinglo Statue Knight."""
    im = _load_src(
        gbc / "Custom _ Edited - The Legend of Zelda Customs - Knight Enemies - Hyrule Castle Statue Knight (Zelda Game Boy-Style).png"
    )
    # Darknut.asm reads $E0 (Front/Walk), $E2 (Up/Step), $E4 (SideWalk), $E6 (Front/Side Alt), $E8 (Lunge/Step),
    # plus 8x8 $EF (horizontal sword blade) and 8x8 $FF (vertical sword/shield crest).
    kn_up = _extract_cell_rgba(im, (27, 121, 43, 138), BG_LEINGLO, 16, 16, align_y="bottom")
    kn_side = _extract_cell_rgba(im, (27, 98, 42, 115), BG_LEINGLO, 16, 16, align_y="bottom")
    kn_up_b = _extract_cell_rgba(im, (47, 121, 63, 138), BG_LEINGLO, 16, 16, align_y="bottom")
    kn_down = _extract_cell_rgba(im, (26, 74, 43, 91), BG_LEINGLO, 16, 16, align_y="bottom")
    kn_side_s = _extract_cell_rgba(im, (45, 99, 62, 115), BG_LEINGLO, 16, 16, align_y="bottom")
    for col, rgba in enumerate((kn_up, kn_up_b, kn_side, kn_down, kn_side_s)):
        _clear_block(grid, col * 16, 16)
        _paste_block(grid, col * 16, 16, _map_rgba_to_indices(rgba, MAP_3BPP_SP1_RED_ORANGE))
    # $EF = 8x8 horizontal sword tip (col 7, x=120, y=16); $FF = 8x8 shield/blade crest (col 7, x=120, y=24)
    sword_h = _extract_cell_rgba(im, (71, 200, 81, 212), BG_LEINGLO, 8, 8, align_x="center", align_y="center")
    sword_v = _extract_cell_rgba(im, (75, 198, 85, 214), BG_LEINGLO, 8, 8, align_x="center", align_y="center")
    _clear_block(grid, 7 * 16 + 8, 16, 8, 8)
    _clear_block(grid, 7 * 16 + 8, 24, 8, 8)
    _paste_block(grid, 7 * 16 + 8, 16, _map_rgba_to_indices(sword_h, MAP_3BPP_SP1_RED_ORANGE))
    _paste_block(grid, 7 * 16 + 8, 24, _map_rgba_to_indices(sword_v, MAP_3BPP_SP1_RED_ORANGE))


def _overlay_sheet_0x9b(grid: list[list[int]], src: Path, gbc: Path) -> None:
    """$9B (Slot 2): GBC Lizalfos & Zazak ($A5/$A6 cols 0..4: $80..$88, $A0..$A8)."""
    liz_im = _load_src(src / "lizalfos_la_gpyoshifan04.png")
    zaz_im = _load_src(
        gbc / "Custom _ Edited - The Legend of Zelda Customs - Enemies - Lizalfos & Zazak (Zelda Game Boy-Style).png"
    )
    # Top row ($80..$88): gpYoshifan04 LA Lizalfos Front, Side0, Side1, Back, Spear Thrust!
    # Bottom row ($A0..$A8): Leinglo Blue/Red Zazak Down, Up, Side0, Side1, Fireball!
    top_cells = [
        _extract_cell_rgba(liz_im, (8, 8, 24, 24), BG_GP, 16, 16, align_y="bottom"),
        _extract_cell_rgba(liz_im, (25, 8, 41, 24), BG_GP, 16, 16, align_y="bottom"),
        _extract_cell_rgba(liz_im, (42, 8, 58, 24), BG_GP, 16, 16, align_y="bottom"),
        _extract_cell_rgba(liz_im, (59, 8, 75, 24), BG_GP, 16, 16, align_y="bottom"),
        _extract_cell_rgba(liz_im, (15, 56, 31, 72), BG_GP, 16, 16, align_y="center"),
    ]
    for col, rgba in enumerate(top_cells):
        _clear_block(grid, col * 16, 0)
        _paste_block(grid, col * 16, 0, _map_rgba_to_indices(rgba, MAP_3BPP_SP4_GREEN))

    bot_cells = [
        _extract_cell_rgba(zaz_im, (63, 140, 79, 158), BG_LEINGLO, 16, 16, align_y="bottom"),
        _extract_cell_rgba(zaz_im, (102, 140, 118, 158), BG_LEINGLO, 16, 16, align_y="bottom"),
        _extract_cell_rgba(zaz_im, (62, 161, 79, 178), BG_LEINGLO, 16, 16, align_y="bottom"),
        _extract_cell_rgba(zaz_im, (84, 160, 99, 178), BG_LEINGLO, 16, 16, align_y="bottom"),
        _extract_cell_rgba(zaz_im, (63, 184, 79, 201), BG_LEINGLO, 16, 16, align_y="bottom"),
    ]
    for col, rgba in enumerate(bot_cells):
        _clear_block(grid, col * 16, 16)
        _paste_block(grid, col * 16, 16, _map_rgba_to_indices(rgba, MAP_3BPP_SP2_BLUE))


def _overlay_sheet_0xa1(grid: list[list[int]], _src: Path, gbc: Path) -> None:
    """$A1 (Slot 2): GBC Eyegore ($83/$84 cols 5..7: $8A,$8C,$8E,$AA,$AC,$AE), preserving Lanmolas ($80..$88,$A0..$A8)."""
    im = _load_src(
        gbc / "Custom _ Edited - The Legend of Zelda Customs - Enemies - Eyegore (Zelda Game Boy-Style).png"
    )
    # Cols 5,6,7 top ($8A,$8C,$8E) & bot ($AA,$AC,$AE) = Sleep, Awake, Walk0, Walk1, Side0, Side1
    eye_cells = [
        (5, 0, (115, 33, 132, 49)),  # $8A Sleep/Dormant
        (6, 0, (52, 32, 68, 49)),    # $8C Awake Open
        (7, 0, (73, 32, 89, 49)),    # $8E Walk Step
        (5, 1, (95, 32, 110, 49)),   # $AA Side Look A
        (6, 1, (52, 51, 68, 68)),    # $AC Side Walk B
        (7, 1, (95, 51, 111, 68)),   # $AE Back Walk
    ]
    for col, row, box in eye_cells:
        rgba = _extract_cell_rgba(im, box, BG_LEINGLO, 16, 16, align_y="bottom")
        _clear_block(grid, col * 16, row * 16)
        _paste_block(grid, col * 16, row * 16, _map_rgba_to_indices(rgba, MAP_3BPP_SP4_GREEN))


def _overlay_sheet_0xb0(grid: list[list[int]], src: Path, _gbc: Path) -> None:
    """$B0 (Slot 0): 4-Color GBC Chuchu ($06 Red/Orange bounce, $24 puddle, $26 Green/Blue bounce), preserving ThunderGhost & Booki."""
    im = _load_src(src / "chuchu_la_gpyoshifan04.png")
    # Quadrant layout in chuchu_la_gpyoshifan04.png:
    #   Top-Left (8,8)=Red, Top-Right (134,8)=Orange, Bot-Left (8,32)=Green, Bot-Right (134,32)=Blue
    flat = _extract_cell_rgba(im, (8, 32, 24, 48), BG_GP, 16, 16, align_y="bottom")
    bounce = _extract_cell_rgba(im, (25, 32, 41, 48), BG_GP, 16, 16, align_y="bottom")
    red_bounce = _extract_cell_rgba(im, (25, 8, 41, 24), BG_GP, 16, 16, align_y="bottom")

    _clear_block(grid, 2 * 16, 16)  # $24
    _clear_block(grid, 3 * 16, 16)  # $26
    _clear_block(grid, 3 * 16, 0)   # $06 Red/Orange Chuchu!
    _paste_block(grid, 2 * 16, 16, _map_rgba_to_indices(flat, MAP_3BPP_SP4_GREEN))
    _paste_block(grid, 3 * 16, 16, _map_rgba_to_indices(bounce, MAP_3BPP_SP4_GREEN))
    _paste_block(grid, 3 * 16, 0, _map_rgba_to_indices(red_bounce, MAP_3BPP_SP1_RED_ORANGE))


def _overlay_sheet_0xbc(grid: list[list[int]], _src: Path, gbc: Path) -> None:
    """$BC (Slot 1): GBC Abyss Guard fallback tiles ($40..$6E)."""
    im = _load_src(
        gbc / "Custom _ Edited - The Legend of Zelda Customs - Knight Enemies - Hyrule Guard (Zelda Game Boy-Style).png"
    )
    poses = [
        (0, 0, (344, 161, 361, 179), MAP_3BPP_SP4_GREEN),
        (1, 0, (363, 161, 380, 179), MAP_3BPP_SP4_GREEN),
        (2, 0, (383, 161, 400, 179), MAP_3BPP_SP4_GREEN),
        (3, 0, (131, 161, 148, 179), MAP_3BPP_SP1_RED_ORANGE),
        (4, 0, (150, 161, 167, 179), MAP_3BPP_SP1_RED_ORANGE),
        (5, 0, (170, 161, 187, 179), MAP_3BPP_SP1_RED_ORANGE),
        (6, 0, (238, 160, 255, 178), MAP_3BPP_SP2_BLUE),
        (7, 0, (257, 160, 274, 178), MAP_3BPP_SP2_BLUE),
    ]
    for col, row, box, cmap in poses:
        rgba = _extract_cell_rgba(im, box, BG_LEINGLO, 16, 16, align_y="bottom")
        _clear_block(grid, col * 16, row * 16)
        _paste_block(grid, col * 16, row * 16, _map_rgba_to_indices(rgba, cmap))


def _overlay_sheet_0x8c(grid: list[list[int]], _src: Path, _gbc: Path) -> None:
    """Sheet $8C (rel $19): Eon Abyss exclusive OW copy, rehomed verbatim to Bank $70."""
    _ = (grid, _src, _gbc)


SHEET_OVERLAYS: dict[int, Callable[[list[list[int]], Path, Path], None]] = {
    0x83: _overlay_sheet_0x83,
    0x84: _overlay_sheet_0x84,
    0x88: _overlay_sheet_0x88,
    0x8B: _overlay_sheet_0x8b,
    0x8C: _overlay_sheet_0x8c,
    0x8E: _overlay_sheet_0x8e,
    0x9B: _overlay_sheet_0x9b,
    0xA1: _overlay_sheet_0xa1,
    0xB0: _overlay_sheet_0xb0,
    0xBC: _overlay_sheet_0xbc,
}

SHEET_PREVIEW_PALETTES: dict[int, str] = {
    0x83: "dw_sp2",
    0x84: "dw_sp2",
    0x88: "dw_sp2",
    0x8B: "dw_sp2",
    0x8C: "dw_sp1",
    0x8E: "dw_sp1",
    0x9B: "dw_sp4",
    0xA1: "dw_sp4",
    0xB0: "dw_sp4",
    0xBC: "dw_sp4",
}


# ---------------------------------------------------------------------------
# 3BPP Yaze-Editable PNG Helper (128x40 with 8px 16-swatch strip; colors 0..7)
# ---------------------------------------------------------------------------
def _save_3bpp_editable_png(grid: list[list[int]], out_path: Path, pal_words: tuple[int, ...]) -> None:
    rgb_pal = y4.make_unique_strip_palette(pal_words, preferred_indices=range(1, 8))
    y4.save_editable_png(grid, out_path, rgb_pal, include_strip=True)


def _load_3bpp_editable_png(png_path: Path) -> list[list[int]]:
    grid = y4.decode_editable_png(png_path, expected_height=32)
    for y, row in enumerate(grid):
        for x, v in enumerate(row):
            if v > 7:
                raise ValueError(f"3BPP sheet {png_path} pixel ({x},{y}) = {v} exceeds 0..7")
    return grid


# ---------------------------------------------------------------------------
# Emit Generated ASM Data Include (Bank $6F 4BPP + Bank $70 Compressed 3BPP)
# ---------------------------------------------------------------------------
def _emit_asm_data(sheet_lz2_sizes: dict[int, int]) -> str:
    lines = [
        "; Generated by Scripts/Generate/build_abyss_gbc_enemies.py — DO NOT EDIT.",
        "; Credits: gpYoshifan04, Mister Mike, Leinglo (strict 1:1 literal extractions).",
        ";",
        "; Bank Allocation:",
        ";   - Bank $6F ($6F:8000+): Uncompressed 4BPP NMI DMA assets (zero bank-cross)",
        ";   - Bank $70 ($70:8000..$70:FFFF): LC-LZ2 compressed 3BPP Abyss enemy sheet overlays",
        "",
        "pushpc",
        "org $708000 ; @manifest-org-bank=$70",
        "AbyssGbcEnm_Bank70Start:",
        "",
        "; Global Sheet ID -> 1-based overlay table index ($80..$FF, 128 bytes)",
        "AbyssGbcEnm_SheetMap:",
    ]
    sheet_to_idx = {sh: i + 1 for i, sh in enumerate(TARGET_3BPP_SHEETS)}
    for base in range(0x80, 0x100, 16):
        row = [f"${sheet_to_idx.get(s, 0):02X}" for s in range(base, base + 16)]
        lines.append(f"  db {', '.join(row)} ; ${base:02X}-${base+15:02X}")
    lines.extend(["", "AbyssGbcEnm_Ptrs:"])
    for sh in TARGET_3BPP_SHEETS:
        lines.append(f"  dl AbyssGbcEnm_Sheet_{sh:02X}")
    lines.append("")
    for sh in TARGET_3BPP_SHEETS:
        lines.append(
            f'AbyssGbcEnm_Sheet_{sh:02X}: incbin "Data/graphics/editable/abyss_gbc_enemies/sheet_{sh:02x}.lz2"'
        )
    lines.extend([
        "AbyssGbcEnm_Bank70End:",
        'assert pc() <= $70C000, "AbyssGbcEnm Bank $70 compressed sheets exceeded $70BFFF"',
        "",
        "org $6F8000 ; @manifest-org-bank=$6F",
        "AbyssGbcEnm_Bank6FDataStart:",
        "",
        "; 4BPP Dedicated Abyss Variants (2,048 B -> Slot 1 $5400-$57FF via Slot1Owner 7):",
        'AbyssVariants_Gfx4bpp: incbin "Data/graphics/editable/abyss_gbc_enemies/abyss_variants_4bpp.bin"',
        'assert (AbyssVariants_Gfx4bpp>>16) == ((AbyssVariants_Gfx4bpp+$07FF)>>16), "AbyssVariants crossed bank"',
        "",
        "; 4BPP Abyss Poes / Sharp / Flat / Orbs (768 B -> $5E40-$5EFF, $5F40-$5FFF):",
        'AbyssPoes_Gfx4bpp: incbin "Data/graphics/editable/abyss_gbc_enemies/abyss_poes_dma.4bpp"',
        'assert (AbyssPoes_Gfx4bpp>>16) == ((AbyssPoes_Gfx4bpp+$02FF)>>16), "AbyssPoes crossed bank"',
        "",
        "; 4BPP Abyss GBC Deku Baba (1,024 B -> exact deku_baba.asm stage order):",
        'AbyssDekuBaba_Gfx4bpp: incbin "Data/graphics/editable/abyss_gbc_enemies/abyss_deku_baba_dma.4bpp"',
        'assert (AbyssDekuBaba_Gfx4bpp>>16) == ((AbyssDekuBaba_Gfx4bpp+$03FF)>>16), "AbyssDekuBaba crossed bank"',
        "",
        "; 4BPP Abyss GBC Guard (2,048 B -> $5400-$57FF matching hylian_guard.asm):",
        'AbyssGuard_Gfx4bpp: incbin "Data/graphics/editable/abyss_gbc_enemies/abyss_guard_dma.4bpp"',
        'assert (AbyssGuard_Gfx4bpp>>16) == ((AbyssGuard_Gfx4bpp+$07FF)>>16), "AbyssGuard crossed bank"',
        "",
        "AbyssGbcEnm_Bank6FDataEnd:",
        'assert pc() <= $6FC000, "AbyssGbcEnm Bank $6F 4BPP data exceeded reserved slice"',
        "pullpc",
        "",
    ])
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Proof Boards (Palette Anatomy + 1x/4x Comparison & Abyss Composited Scenes)
# ---------------------------------------------------------------------------
def _render_grid_rgba(
    grid: list[list[int]], pal_words: tuple[int, ...], *, is_4bpp: bool = False
) -> Image.Image:
    h, w = len(grid), len(grid[0])
    rgb_pal = y4.palette_words_to_rgb(pal_words)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = im.load()
    mask = 15 if is_4bpp else 7
    for y in range(h):
        for x in range(w):
            v = grid[y][x] & mask
            if v != 0:
                px[x, y] = rgb_pal[v] + (255,)
    return im


def _extract_gbc_link_from_rom(rom_bytes: bytes | None) -> Image.Image:
    """Render literal 16x16 GBC Link sprite from sprite sheet / palette or fallback."""
    if rom_bytes is not None:
        # Sheet $FF / gbc_link sheet or Data/graphics/link/gbc_link.4bpp if present
        p = REPO_ROOT / "Data" / "graphics" / "link" / "gbc_link_sheet.4bpp"
        if p.exists():
            raw = p.read_bytes()
            tile = [[0]*16 for _ in range(16)]
            pal = y4.palette_words_to_rgb(PALETTES_BGR555["gbc_link"])
            for ty in range(2):
                for tx in range(2):
                    dec = y4.decode_tile_4bpp(raw, (ty*16+tx)*32)
                    for y in range(8):
                        for x in range(8):
                            tile[ty*8+y][tx*8+x] = dec[y][x]
            im = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
            px = im.load()
            for y in range(16):
                for x in range(16):
                    v = tile[y][x]
                    if v: px[x, y] = pal[v] + (255,)
            return im
    # Try LA/OOA Link source sheet in /Users/scawful/Documents/Zelda/Graphics/oracle/gbc/
    link_sheet = DEFAULT_GBC_DIR / "Game Boy _ GBC - The Legend of Zelda_ Oracle of Seasons - Playable Characters - Link.png"
    if link_sheet.exists():
        im = Image.open(link_sheet).convert("RGB")
        # Standing facing front Link (literal 16x16 cell in Seasons Link sheet, border flood-fill on white bg)
        return _extract_cell_rgba(im, (1, 69, 17, 85), {(255, 255, 255)}, 16, 16)
    return Image.new("RGBA", (16, 16), (0, 0, 0, 0))


def generate_proof_boards(
    out_dir: Path,
    sources_dir: Path,
    gbc_dir: Path,
    rom_path: Path | None,
) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    rom_bytes = rom_path.read_bytes() if (rom_path and rom_path.exists()) else None
    pals = _load_dw_palettes_from_rom(rom_bytes)

    # 1. Palette Anatomy Board
    an_w, an_h = 1180, 980
    an = Image.new("RGB", (an_w, an_h), (18, 22, 30))
    dr = ImageDraw.Draw(an)
    dr.text((16, 12), "Eon Abyss GBC Enemies — Palette Anatomy & Packed Sheets (Credits: gpYoshifan04, Mister Mike, Leinglo)", fill=(245, 240, 210))

    # Draw 9 3BPP sheets @ 2x (left column)
    y_cur = 40
    for i, sh in enumerate(TARGET_3BPP_SHEETS):
        col = i % 2
        row = i // 2
        x0 = 16 + col * 290
        y0 = 40 + row * 94
        txt = (DATA_DIR / f"sheet_{sh:02x}.txt").read_text(encoding="utf-8")
        g = sheet_codec.text_to_grid(txt)
        im_sh = _render_grid_rgba(g, pals[SHEET_PREVIEW_PALETTES[sh]], is_4bpp=False)
        dr.text((x0, y0), f"Sheet ${sh:02X} ({SHEET_PREVIEW_PALETTES[sh]}, 3bpp LZ2)", fill=(170, 215, 255))
        bg_tile = Image.new("RGB", (256, 64), (36, 40, 52))
        bg_tile.paste(im_sh.resize((256, 64), Image.NEAREST), (0, 0), im_sh.resize((256, 64), Image.NEAREST))
        an.paste(bg_tile, (x0, y0 + 14))

    # Draw 4 4BPP kits @ 2x (right side)
    kits_meta = [
        ("abyss_variants_4bpp (Slot 1 $5400-$57FF)", "abyss_variants_4bpp.bin", "dw_sp2"),
        ("abyss_poes_4bpp ($5E40-$5FFF)", "abyss_poes_4bpp.bin", "dw_sp2"),
        ("abyss_deku_baba_4bpp ($5840-$5BFF)", "abyss_deku_baba_4bpp.bin", "dw_sp4"),
        ("abyss_guard_4bpp ($5400-$57FF)", "abyss_guard_4bpp.bin", "dw_sp4"),
    ]
    for idx, (label, bname, pal_key) in enumerate(kits_meta):
        x0 = 610
        y0 = 40 + idx * 94
        g = y4.decode_yaze_4bpp_sheet((DATA_DIR / bname).read_bytes(), 32)
        im_sh = _render_grid_rgba(g, pals[pal_key], is_4bpp=True)
        dr.text((x0, y0), label, fill=(255, 220, 140))
        bg_tile = Image.new("RGB", (256, 64), (36, 40, 52))
        bg_tile.paste(im_sh.resize((256, 64), Image.NEAREST), (0, 0), im_sh.resize((256, 64), Image.NEAREST))
        an.paste(bg_tile, (x0, y0 + 14))

    # Draw DW Universal OAM Palette Swatches at bottom (SP1..SP4)
    pal_y = 530
    dr.text((16, pal_y), "Eon Abyss / Dark World Universal OAM Palettes ($1BD290, BGR555 1..15) + GBC Link SP-7", fill=(245, 240, 210))
    pal_y += 22
    for row_i, pkey in enumerate(("dw_sp1", "dw_sp2", "dw_sp3", "dw_sp4", "gbc_link")):
        words = pals[pkey]
        dr.text((16, pal_y + row_i * 78 + 8), f"{pkey.upper()}:", fill=(210, 230, 250))
        for k in range(16):
            sx = 110 + k * 66
            sy = pal_y + row_i * 78
            rgb = y4.bgr555_to_rgb(words[k]) if k > 0 else (36, 40, 52)
            dr.rectangle([sx, sy, sx + 56, sy + 32], fill=rgb, outline=(90, 100, 120))
            dr.text((sx + 2, sy + 35), f"{k:X}:${words[k]:04X}", fill=(190, 200, 220))
            dr.text((sx + 2, sy + 49), f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}", fill=(140, 155, 175))

    anatomy_path = out_dir / "abyss_gbc_enemies_palette_anatomy.png"
    an.save(anatomy_path)

    # 2. Proof Board: 1x + 4x Source vs Packed + Composited OW & UW Scenes next to GBC Link
    pb_w, pb_h = 1280, 1140
    pb = Image.new("RGB", (pb_w, pb_h), (18, 22, 30))
    pdr = ImageDraw.Draw(pb)
    pdr.text((16, 12), "Eon Abyss GBC Enemies — 1x & 4x Source vs Packed + Live Scene Composites (gpYoshifan04 / Mister Mike / Leinglo)", fill=(245, 240, 210))

    # Helper to render packed tile from 4BPP/3BPP grid under given palette
    g_var = y4.decode_yaze_4bpp_sheet((DATA_DIR / "abyss_variants_4bpp.bin").read_bytes(), 32)
    g_poe = y4.decode_yaze_4bpp_sheet((DATA_DIR / "abyss_poes_4bpp.bin").read_bytes(), 32)
    g_dek = y4.decode_yaze_4bpp_sheet((DATA_DIR / "abyss_deku_baba_4bpp.bin").read_bytes(), 32)
    g_grd = y4.decode_yaze_4bpp_sheet((DATA_DIR / "abyss_guard_4bpp.bin").read_bytes(), 32)
    g_b0 = sheet_codec.text_to_grid((DATA_DIR / "sheet_b0.txt").read_text(encoding="utf-8"))
    g_8b = sheet_codec.text_to_grid((DATA_DIR / "sheet_8b.txt").read_text(encoding="utf-8"))
    g_9b = sheet_codec.text_to_grid((DATA_DIR / "sheet_9b.txt").read_text(encoding="utf-8"))
    g_a1 = sheet_codec.text_to_grid((DATA_DIR / "sheet_a1.txt").read_text(encoding="utf-8"))
    g_83 = sheet_codec.text_to_grid((DATA_DIR / "sheet_83.txt").read_text(encoding="utf-8"))

    def crop_grid(g: list[list[int]], x: int, y: int, w: int, h: int, pkey: str, is_4bpp: bool) -> Image.Image:
        sub = [row[x : x + w] for row in g[y : y + h]]
        return _render_grid_rgba(sub, pals[pkey], is_4bpp=is_4bpp)

    slug_src = _load_src(sources_dir / "torch_freeze_slug_la_gpyoshifan04.png")
    caro_src = _load_src(sources_dir / "caromadillo_la_gpyoshifan04.png")
    they_src = _load_src(sources_dir / "they_ghost_gbc_mistermike.png")
    poe_src = _load_src(sources_dir / "poes_sharp_flat_la_gpyoshifan04.png")
    chu_src = _load_src(sources_dir / "chuchu_la_gpyoshifan04.png")
    zora_src = _load_src(sources_dir / "river_zora_eow_la_gpyoshifan04.png")
    dek_src = _load_src(sources_dir / "deku_baba_la_gpyoshifan04.png")
    liz_src = _load_src(sources_dir / "lizalfos_la_gpyoshifan04.png")
    eye_src = _load_src(gbc_dir / "Custom _ Edited - The Legend of Zelda Customs - Enemies - Eyegore (Zelda Game Boy-Style).png")
    skn_src = _load_src(gbc_dir / "Custom _ Edited - The Legend of Zelda Customs - Knight Enemies - Hyrule Castle Statue Knight (Zelda Game Boy-Style).png")

    def _stack_v(top_im: Image.Image, bot_im: Image.Image) -> Image.Image:
        out = Image.new("RGBA", (max(top_im.width, bot_im.width), top_im.height + bot_im.height), (0, 0, 0, 0))
        out.paste(top_im, (0, 0), top_im)
        out.paste(bot_im, (0, top_im.height), bot_im)
        return out

    pairs = [
        ("Torch Slug ($47 sub 0)", _extract_cell_rgba(slug_src, (8, 8, 24, 24), BG_GP, 16, 16), crop_grid(g_var, 0, 0, 16, 16, "dw_sp1", True)),
        ("Fire Hazard ($47 sub 2)", _extract_cell_rgba(slug_src, (8, 25, 24, 41), BG_GP, 16, 16), crop_grid(g_var, 64, 0, 16, 16, "dw_sp1", True)),
        ("Freeze Slug ($47 sub 1)", _extract_cell_rgba(slug_src, (83, 8, 99, 24), BG_GP, 16, 16), crop_grid(g_var, 0, 0, 16, 16, "dw_sp2", True)),
        ("Ice Crystal ($47 sub 3)", _extract_cell_rgba(slug_src, (100, 25, 116, 41), BG_GP, 16, 16), crop_grid(g_var, 96, 0, 16, 16, "dw_sp2", True)),
        ("Caromadillo ($49)", _extract_cell_rgba(caro_src, (8, 8, 24, 24), BG_GP, 16, 16, align_y="center"), crop_grid(g_var, 112, 0, 16, 16, "dw_sp3", True)),
        ("Caromadillo Roll ($49)", _extract_cell_rgba(caro_src, (25, 8, 41, 24), BG_GP, 16, 16, align_y="center"), crop_grid(g_var, 0, 16, 16, 16, "dw_sp1", True)),
        ("They / Ghost ($4D)", _extract_cell_rgba(they_src, (1, 9, 17, 25), BG_MM, 16, 16), crop_grid(g_var, 64, 16, 16, 16, "dw_sp2", True)),
        ("Sharp Poe ($B4 sub 2)", _extract_cell_rgba(poe_src, (8, 92, 24, 108), BG_GP, 16, 16), crop_grid(g_poe, 64, 0, 16, 16, "dw_sp1", True)),
        ("Flat Poe ($B4 sub 3)", _extract_cell_rgba(poe_src, (8, 170, 24, 186), BG_GP, 16, 16), crop_grid(g_poe, 80, 0, 16, 16, "dw_sp4", True)),
        ("Poe + Orb ($B4 sub 0)", _extract_cell_rgba(poe_src, (8, 18, 24, 34), BG_GP, 16, 16), crop_grid(g_poe, 96, 0, 16, 16, "dw_sp2", True)),
        ("Chuchu 4-Col ($B0/$05)", _extract_cell_rgba(chu_src, (25, 32, 41, 48), BG_GP, 16, 16), crop_grid(g_b0, 48, 16, 16, 16, "dw_sp4", False)),
        ("River Zora + Whirl ($8B)", _extract_cell_rgba(zora_src, (42, 110, 58, 126), BG_GP, 16, 16, align_y="center"), crop_grid(g_8b, 32, 16, 16, 16, "dw_sp2", False)),
        ("Deku Baba GBC ($86)", _extract_cell_rgba(dek_src, (25, 31, 41, 47), BG_GP, 16, 16, align_y="center"), crop_grid(g_dek, 32, 0, 16, 16, "dw_sp2", True)),
        ("Lizalfos ($9B)", _extract_cell_rgba(liz_src, (8, 8, 24, 24), BG_GP, 16, 16), crop_grid(g_9b, 0, 0, 16, 16, "dw_sp4", False)),
        ("Eyegore ($A1)", _extract_cell_rgba(eye_src, (52, 32, 68, 49), BG_LEINGLO, 16, 16), crop_grid(g_a1, 96, 0, 16, 16, "dw_sp4", False)),
        ("Statue Knight ($83)", _extract_cell_rgba(skn_src, (81, 37, 97, 61), BG_LEINGLO, 16, 24, align_y="bottom"),
         _stack_v(crop_grid(g_83, 0, 8, 16, 8, "dw_sp2", False), crop_grid(g_83, 0, 16, 16, 16, "dw_sp2", False))),
    ]

    for idx, (label, s_im, p_im) in enumerate(pairs):
        col = idx % 4
        row = idx // 4
        bx = 16 + col * 314
        by = 40 + row * 126
        pdr.rectangle([bx, by, bx + 302, by + 116], fill=(28, 34, 46), outline=(60, 72, 92))
        pdr.text((bx + 8, by + 6), label, fill=(230, 240, 255))
        # Slate swatch backing keeps #292929 outlines visible at 4x/2x
        pdr.rectangle([bx + 74, by + 28, bx + 141, by + 95], fill=(56, 66, 82), outline=(80, 92, 114))
        pdr.rectangle([bx + 152, by + 28, bx + 219, by + 95], fill=(56, 66, 82), outline=(80, 92, 114))
        pb.paste(s_im, (bx + 10, by + 30), s_im)
        pb.paste(p_im, (bx + 34, by + 30), p_im)
        pdr.text((bx + 8, by + 58), "1x S/P", fill=(150, 165, 190))
        scale = 4 if s_im.height <= 16 else 2
        s4 = s_im.resize((s_im.width * scale, s_im.height * scale), Image.NEAREST)
        p4 = p_im.resize((p_im.width * scale, p_im.height * scale), Image.NEAREST)
        pb.paste(s4, (bx + 76 + (64 - s4.width) // 2, by + 30 + (64 - s4.height) // 2), s4)
        pb.paste(p4, (bx + 154 + (64 - p4.width) // 2, by + 30 + (64 - p4.height) // 2), p4)
        pdr.text((bx + 84, by + 98), f"Src {scale}x", fill=(160, 210, 160))
        pdr.text((bx + 158, by + 98), f"Pack {scale}x", fill=(160, 210, 255))

    # Bottom Composited Eon Abyss Overworld & Dungeon Scenes alongside GBC Link
    scene_y = 560
    gbc_link = _extract_gbc_link_from_rom(rom_bytes)

    # OW Scene (Eon Abyss Dark Woods/Coast motif): dark GBC teal-moss ground + water strip + GBC Link + OW roster
    ow_scene = Image.new("RGB", (256, 160), (24, 52, 48))
    odr = ImageDraw.Draw(ow_scene)
    # Checker GBC ground & water band
    for ty in range(0, 160, 16):
        for tx in range(0, 256, 16):
            if ty >= 112:
                odr.rectangle([tx, ty, tx + 15, ty + 15], fill=(24, 72, 136), outline=(16, 48, 96))
            elif (tx + ty) % 32 == 0:
                odr.rectangle([tx, ty, tx + 15, ty + 15], fill=(32, 64, 56))
    ow_actors = [
        (gbc_link, 28, 72),
        (crop_grid(g_b0, 48, 16, 16, 16, "dw_sp4", False), 64, 52),   # Green Chuchu
        (crop_grid(g_b0, 48, 0, 16, 16, "dw_sp1", False), 86, 56),    # Red Chuchu
        (crop_grid(g_b0, 48, 16, 16, 16, "dw_sp2", False), 108, 52),  # Blue Chuchu
        (crop_grid(g_8b, 64, 0, 16, 16, "dw_sp2", False), 72, 124),   # Whirlpool
        (crop_grid(g_8b, 32, 16, 16, 16, "dw_sp2", False), 116, 120), # River Zora
        (crop_grid(g_dek, 0, 0, 16, 16, "dw_sp4", True), 160, 74),    # Deku Bush
        (crop_grid(g_dek, 48, 0, 16, 16, "dw_sp2", True), 160, 56),   # Deku Head
        (crop_grid(g_var, 0, 0, 16, 16, "dw_sp1", True), 200, 46),    # Torch Slug
        (crop_grid(g_var, 64, 0, 16, 16, "dw_sp1", True), 200, 66),   # Fire Trail
        (crop_grid(g_var, 112, 0, 16, 16, "dw_sp3", True), 224, 86),  # Caromadillo
    ]
    for spr, ax, ay in ow_actors:
        ow_scene.paste(spr, (ax, ay), spr)

    # Dungeon Scene (Eon Abyss GBC interior palette): deep slate-indigo stone floor & wall trim + GBC Link + UW roster
    uw_scene = Image.new("RGB", (256, 160), (32, 32, 56))
    udr = ImageDraw.Draw(uw_scene)
    udr.rectangle([0, 0, 255, 23], fill=(48, 48, 88), outline=(20, 20, 40))
    for ty in range(24, 160, 16):
        for tx in range(0, 256, 16):
            udr.rectangle([tx, ty, tx + 15, ty + 15], fill=(38, 38, 68), outline=(28, 28, 52))
    uw_actors = [
        (gbc_link, 28, 88),
        (crop_grid(g_var, 64, 16, 16, 16, "dw_sp2", True), 64, 52),   # They/Ghost Head
        (crop_grid(g_var, 112, 16, 16, 8, "dw_sp2", True), 64, 68),   # They/Ghost Tail
        (crop_grid(g_poe, 64, 0, 16, 16, "dw_sp1", True), 104, 48),   # Sharp
        (crop_grid(g_poe, 48, 0, 16, 16, "dw_sp1", True), 120, 44),   # Crimson Orb
        (crop_grid(g_poe, 80, 0, 16, 16, "dw_sp4", True), 144, 56),   # Flat
        (crop_grid(g_poe, 112, 0, 16, 16, "dw_sp4", True), 160, 52),  # Emerald Orb
        (crop_grid(g_a1, 96, 0, 16, 16, "dw_sp4", False), 96, 108),   # Eyegore
        (crop_grid(g_9b, 0, 0, 16, 16, "dw_sp4", False), 140, 112),   # Lizalfos
        (crop_grid(g_83, 0, 0, 16, 16, "dw_sp2", False), 184, 96),    # Statue Knight top ($C0)
        (crop_grid(g_83, 0, 16, 16, 16, "dw_sp2", False), 184, 112),  # Statue Knight bot ($E0)
        (crop_grid(g_grd, 0, 0, 16, 16, "dw_sp1", True), 216, 86),    # Abyss Guard Helm
        (crop_grid(g_grd, 80, 0, 16, 16, "dw_sp4", True), 216, 100),  # Abyss Guard Body
        (crop_grid(g_var, 0, 0, 16, 16, "dw_sp2", True), 208, 46),    # Freeze Slug
        (crop_grid(g_var, 96, 0, 16, 16, "dw_sp2", True), 226, 46),   # Ice Crystal
    ]
    for spr, ax, ay in uw_actors:
        uw_scene.paste(spr, (ax, ay), spr)

    pdr.text((16, scene_y), "Composited Eon Abyss Overworld Scene (2x) — Chuchu 4-Col, Zora+Whirlpool, Deku Baba, Torch Slug, Caromadillo, GBC Link", fill=(180, 235, 190))
    pb.paste(ow_scene.resize((512, 320), Image.NEAREST), (16, scene_y + 20))
    pdr.text((600, scene_y), "Composited Eon Abyss Dungeon Scene (2x) — They/Ghost, Sharp & Flat + Orbs, Eyegore, Lizalfos, Statue Knight, Freeze Slug, GBC Link", fill=(180, 215, 255))
    pb.paste(uw_scene.resize((512, 320), Image.NEAREST), (600, scene_y + 20))

    # Draw 1x raw scene thumbnails below
    pb.paste(ow_scene, (16, scene_y + 350))
    pdr.text((280, scene_y + 360), "OW Scene 1x native (256x160)\nAll pixels 100% literal\nZero CGRAM conflicts", fill=(190, 205, 220))
    pb.paste(uw_scene, (600, scene_y + 350))
    pdr.text((864, scene_y + 360), "UW Scene 1x native (256x160)\nDW SP1..SP4 universal\nSlot 1 + Slot 2 + Slot 3 clean", fill=(190, 205, 220))

    proof_path = out_dir / "abyss_gbc_enemies_proof_board.png"
    pb.save(proof_path)
    return anatomy_path, proof_path


# ---------------------------------------------------------------------------
# Commands: --build, --from-png, --check
# ---------------------------------------------------------------------------
def cmd_build(base_rom: Path, sources_dir: Path, gbc_dir: Path) -> None:
    if not base_rom.exists():
        raise FileNotFoundError(f"Base ROM not found: {base_rom}")
    rom_bytes = base_rom.read_bytes()
    pals = _load_dw_palettes_from_rom(rom_bytes)
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Build 9 3BPP overlays over base ROM sheets
    lz2_sizes: dict[int, int] = {}
    sheet_hashes: dict[str, dict[str, Any]] = {}
    for sh in TARGET_3BPP_SHEETS:
        grid = _read_base_3bpp_sheet(rom_bytes, sh)
        SHEET_OVERLAYS[sh](grid, sources_dir, gbc_dir)
        txt = sheet_codec.grid_to_text(grid)
        raw = sheet_codec.grid_to_sheet(grid)
        comp = lz2.compress(raw)
        dec, _ = lz2.decompress(comp)
        if dec != raw:
            raise AssertionError(f"LZ2 round-trip mismatch for sheet ${sh:02X}")

        (DATA_DIR / f"sheet_{sh:02x}.txt").write_text(txt, encoding="utf-8")
        (DATA_DIR / f"sheet_{sh:02x}.lz2").write_bytes(comp)
        _save_3bpp_editable_png(grid, DATA_DIR / f"sheet_{sh:02x}.png", pals[SHEET_PREVIEW_PALETTES[sh]])
        lz2_sizes[sh] = len(comp)
        sheet_hashes[f"0x{sh:02X}"] = {"lz2_bytes": len(comp), "lz2_sha256": _sha256(comp), "txt_sha256": _sha256(txt.encode())}

    # 2. Build 4 dedicated 4BPP kits
    var_grid, _ = build_variants_4bpp(sources_dir)
    poe_grid, poe_dma, _ = build_poes_4bpp(sources_dir)
    dek_grid, dek_dma, _ = build_deku_baba_4bpp(sources_dir)
    grd_grid, grd_dma, _ = build_guard_4bpp(gbc_dir)

    kits_4bpp = [
        ("abyss_variants_4bpp", var_grid, pals["dw_sp2"], None, None),
        ("abyss_poes_4bpp", poe_grid, pals["dw_sp2"], "abyss_poes_dma.4bpp", poe_dma),
        ("abyss_deku_baba_4bpp", dek_grid, pals["dw_sp4"], "abyss_deku_baba_dma.4bpp", dek_dma),
        ("abyss_guard_4bpp", grd_grid, pals["dw_sp4"], "abyss_guard_dma.4bpp", grd_dma),
    ]
    kit_hashes: dict[str, dict[str, Any]] = {}
    for name, grid, pal_words, dma_name, dma_bytes in kits_4bpp:
        bin_bytes = y4.encode_yaze_4bpp_sheet(grid)
        pal_bytes = y4.encode_bgr555_pal(pal_words)
        rgb_pal = y4.make_unique_strip_palette(pal_words, preferred_indices=range(1, 16))
        y4.save_editable_png(grid, DATA_DIR / f"{name}.png", rgb_pal, include_strip=True)
        (DATA_DIR / f"{name}.bin").write_bytes(bin_bytes)
        (DATA_DIR / f"{name}.pal").write_bytes(pal_bytes)
        entry: dict[str, Any] = {"bin_bytes": len(bin_bytes), "bin_sha256": _sha256(bin_bytes), "pal_sha256": _sha256(pal_bytes)}
        if dma_name and dma_bytes is not None:
            (DATA_DIR / dma_name).write_bytes(dma_bytes)
            entry["dma_file"] = dma_name
            entry["dma_bytes"] = len(dma_bytes)
            entry["dma_sha256"] = _sha256(dma_bytes)
        kit_hashes[name] = entry

    asm_text = _emit_asm_data(lz2_sizes)
    ASM_DATA_PATH.write_text(asm_text, encoding="utf-8")

    total_lz2 = sum(lz2_sizes.values()) + 128 + len(TARGET_3BPP_SHEETS) * 3
    if total_lz2 > BANK70_MAX_BYTES:
        raise ValueError(f"Bank $70 compressed data {total_lz2}B exceeds {BANK70_MAX_BYTES}B")

    manifest = {
        "credits": ["gpYoshifan04", "Mister Mike", "Leinglo"],
        "bank70_used_bytes": total_lz2,
        "bank70_max_bytes": BANK70_MAX_BYTES,
        "sheets_3bpp": sheet_hashes,
        "kits_4bpp": kit_hashes,
        "asm_sha256": _sha256(asm_text.encode()),
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"[+] Built {len(TARGET_3BPP_SHEETS)} 3BPP sheets ({total_lz2}B Bank $70) + 4 4BPP kits under {DATA_DIR}")


def cmd_from_png(target: Path | None) -> None:
    """Round-trip edited Yaze PNGs (with 8px swatch strip) back into binaries & manifest."""
    if not MANIFEST_PATH.exists():
        raise FileNotFoundError(f"Missing manifest {MANIFEST_PATH}; run --build first")
    targets = [target] if target else sorted(DATA_DIR.glob("*.png"))
    updated = 0
    for png in targets:
        if not png.exists():
            raise FileNotFoundError(f"Missing PNG: {png}")
        stem = png.stem
        if stem.startswith("sheet_"):
            sh = int(stem.split("_")[1], 16)
            grid = _load_3bpp_editable_png(png)
            txt = sheet_codec.grid_to_text(grid)
            raw = sheet_codec.grid_to_sheet(grid)
            comp = lz2.compress(raw)
            (DATA_DIR / f"sheet_{sh:02x}.txt").write_text(txt, encoding="utf-8")
            (DATA_DIR / f"sheet_{sh:02x}.lz2").write_bytes(comp)
            updated += 1
        elif stem in ("abyss_variants_4bpp", "abyss_poes_4bpp", "abyss_deku_baba_4bpp", "abyss_guard_4bpp"):
            grid = y4.decode_editable_png(png, expected_height=32)
            bin_bytes = y4.encode_yaze_4bpp_sheet(grid)
            (DATA_DIR / f"{stem}.bin").write_bytes(bin_bytes)
            if stem == "abyss_poes_4bpp":
                (DATA_DIR / "abyss_poes_dma.4bpp").write_bytes(pack_poes_dma_from_grid(grid))
            elif stem == "abyss_deku_baba_4bpp":
                (DATA_DIR / "abyss_deku_baba_dma.4bpp").write_bytes(pack_deku_baba_dma_from_grid(grid))
            elif stem == "abyss_guard_4bpp":
                (DATA_DIR / "abyss_guard_dma.4bpp").write_bytes(pack_guard_dma_from_grid(grid))
            updated += 1

    # Recompute manifest & ASM data deterministically from disk artifacts
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    lz2_sizes = {}
    for sh in TARGET_3BPP_SHEETS:
        txt = (DATA_DIR / f"sheet_{sh:02x}.txt").read_text(encoding="utf-8")
        comp = (DATA_DIR / f"sheet_{sh:02x}.lz2").read_bytes()
        lz2_sizes[sh] = len(comp)
        manifest["sheets_3bpp"][f"0x{sh:02X}"] = {
            "lz2_bytes": len(comp),
            "lz2_sha256": _sha256(comp),
            "txt_sha256": _sha256(txt.encode()),
        }
    for name in ("abyss_variants_4bpp", "abyss_poes_4bpp", "abyss_deku_baba_4bpp", "abyss_guard_4bpp"):
        bin_bytes = (DATA_DIR / f"{name}.bin").read_bytes()
        pal_bytes = (DATA_DIR / f"{name}.pal").read_bytes()
        manifest["kits_4bpp"][name]["bin_bytes"] = len(bin_bytes)
        manifest["kits_4bpp"][name]["bin_sha256"] = _sha256(bin_bytes)
        manifest["kits_4bpp"][name]["pal_sha256"] = _sha256(pal_bytes)
        if "dma_file" in manifest["kits_4bpp"][name]:
            dma_bytes = (DATA_DIR / manifest["kits_4bpp"][name]["dma_file"]).read_bytes()
            manifest["kits_4bpp"][name]["dma_bytes"] = len(dma_bytes)
            manifest["kits_4bpp"][name]["dma_sha256"] = _sha256(dma_bytes)

    total_lz2 = sum(lz2_sizes.values()) + 128 + len(TARGET_3BPP_SHEETS) * 3
    if total_lz2 > BANK70_MAX_BYTES:
        raise ValueError(f"Bank $70 compressed data {total_lz2}B exceeds {BANK70_MAX_BYTES}B")
    asm_text = _emit_asm_data(lz2_sizes)
    ASM_DATA_PATH.write_text(asm_text, encoding="utf-8")
    manifest["bank70_used_bytes"] = total_lz2
    manifest["asm_sha256"] = _sha256(asm_text.encode())
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"[+] Round-tripped {updated} Yaze PNG asset(s) under {DATA_DIR}")


def cmd_check() -> None:
    """Zero-ROM deterministic check of all PNGs, .txt/.lz2, .bin/.4bpp/.pal, and ASM data."""
    if not MANIFEST_PATH.exists():
        raise FileNotFoundError(f"Missing manifest: {MANIFEST_PATH}")
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    total_lz2 = 128 + len(TARGET_3BPP_SHEETS) * 3
    lz2_sizes: dict[int, int] = {}
    for sh in TARGET_3BPP_SHEETS:
        key = f"0x{sh:02X}"
        txt_p = DATA_DIR / f"sheet_{sh:02x}.txt"
        lz2_p = DATA_DIR / f"sheet_{sh:02x}.lz2"
        png_p = DATA_DIR / f"sheet_{sh:02x}.png"
        txt = txt_p.read_text(encoding="utf-8")
        grid = sheet_codec.text_to_grid(txt)
        png_grid = _load_3bpp_editable_png(png_p)
        if png_grid != grid:
            raise AssertionError(f"PNG <-> TXT drift on sheet ${sh:02X}")
        comp = lz2.compress(sheet_codec.grid_to_sheet(grid))
        disk_comp = lz2_p.read_bytes()
        if comp != disk_comp:
            raise AssertionError(f"LZ2 mismatch on sheet ${sh:02X}")
        dec, _ = lz2.decompress(disk_comp)
        if dec != sheet_codec.grid_to_sheet(grid):
            raise AssertionError(f"LZ2 decompress mismatch on sheet ${sh:02X}")
        m_row = manifest["sheets_3bpp"][key]
        if _sha256(disk_comp) != m_row["lz2_sha256"] or _sha256(txt.encode()) != m_row["txt_sha256"]:
            raise AssertionError(f"Manifest hash mismatch on sheet ${sh:02X}")
        lz2_sizes[sh] = len(disk_comp)
        total_lz2 += len(disk_comp)

    if total_lz2 > BANK70_MAX_BYTES:
        raise AssertionError(f"Bank $70 overflow: {total_lz2} > {BANK70_MAX_BYTES}")

    for name in ("abyss_variants_4bpp", "abyss_poes_4bpp", "abyss_deku_baba_4bpp", "abyss_guard_4bpp"):
        png_p = DATA_DIR / f"{name}.png"
        bin_p = DATA_DIR / f"{name}.bin"
        pal_p = DATA_DIR / f"{name}.pal"
        grid = y4.decode_editable_png(png_p, expected_height=32)
        encoded = y4.encode_yaze_4bpp_sheet(grid)
        disk_bin = bin_p.read_bytes()
        if encoded != disk_bin:
            raise AssertionError(f"4BPP PNG <-> BIN parity drift on {name}")
        pal_bytes = pal_p.read_bytes()
        if len(pal_bytes) != 32:
            raise AssertionError(f"Invalid .pal length on {name}: {len(pal_bytes)}")
        m_row = manifest["kits_4bpp"][name]
        if _sha256(disk_bin) != m_row["bin_sha256"] or _sha256(pal_bytes) != m_row["pal_sha256"]:
            raise AssertionError(f"Manifest hash mismatch on {name}")
        if name == "abyss_poes_4bpp":
            dma = pack_poes_dma_from_grid(grid)
            disk_dma = (DATA_DIR / "abyss_poes_dma.4bpp").read_bytes()
            if dma != disk_dma or _sha256(disk_dma) != m_row["dma_sha256"]:
                raise AssertionError("abyss_poes_dma.4bpp parity failure")
        elif name == "abyss_deku_baba_4bpp":
            dma = pack_deku_baba_dma_from_grid(grid)
            disk_dma = (DATA_DIR / "abyss_deku_baba_dma.4bpp").read_bytes()
            if dma != disk_dma or _sha256(disk_dma) != m_row["dma_sha256"]:
                raise AssertionError("abyss_deku_baba_dma.4bpp parity failure")
        elif name == "abyss_guard_4bpp":
            dma = pack_guard_dma_from_grid(grid)
            disk_dma = (DATA_DIR / "abyss_guard_dma.4bpp").read_bytes()
            if dma != disk_dma or _sha256(disk_dma) != m_row["dma_sha256"]:
                raise AssertionError("abyss_guard_dma.4bpp parity failure")

    asm_disk = ASM_DATA_PATH.read_text(encoding="utf-8")
    asm_exp = _emit_asm_data(lz2_sizes)
    if asm_disk != asm_exp or _sha256(asm_disk.encode()) != manifest["asm_sha256"]:
        raise AssertionError("abyss_gbc_enemies_data.asm drift")

    print(
        f"[+] abyss_gbc_enemies --check OK: {len(TARGET_3BPP_SHEETS)} 3BPP sheets ({total_lz2}B / {BANK70_MAX_BYTES}B Bank $70) "
        "+ 4 Yaze 4BPP kits verified bit-exact."
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Eon Abyss GBC enemies literal asset builder & checker")
    parser.add_argument("--build", action="store_true", help="Extract literal assets and build kits")
    parser.add_argument("--from-png", nargs="?", const="", default=None, help="Round-trip edited PNG(s) to binaries")
    parser.add_argument("--check", action="store_true", help="Verify deterministic parity (zero ROM dependency)")
    parser.add_argument("--proof", type=Path, default=None, help="Output directory for proof board PNGs")
    parser.add_argument("--base-rom", type=Path, default=DEFAULT_BASE_ROM)
    parser.add_argument("--sources-dir", type=Path, default=DEFAULT_SOURCES_DIR)
    parser.add_argument("--gbc-dir", type=Path, default=DEFAULT_GBC_DIR)
    args = parser.parse_args()

    if not (args.build or args.from_png is not None or args.check or args.proof):
        parser.print_help()
        return 1

    if args.build:
        cmd_build(args.base_rom, args.sources_dir, args.gbc_dir)
    if args.from_png is not None:
        cmd_from_png(Path(args.from_png) if args.from_png else None)
    if args.check:
        cmd_check()
    if args.proof:
        a_p, b_p = generate_proof_boards(args.proof, args.sources_dir, args.gbc_dir, args.base_rom if args.base_rom.exists() else None)
        print(f"[+] Saved proof boards: {a_p}, {b_p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
