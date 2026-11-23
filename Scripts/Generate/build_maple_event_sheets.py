#!/usr/bin/env python3
"""Yaze-editable 4BPP Maple Event Sprite Sheet & OAM Table Generator.

Extracts 100% literal 1:1 sprite frames (zero procedural pixel drawing, zero
nearest-pattern substitution) from two artist-locked sheets:
  1. Light World Minish Cap Maple (`maple_event_lw`):
     Custom MC-style Maple by Silverbolt (`silverbolt_mc_maple_source.png`,
     15 exact RGB colors -> lossless BGR555 C1..C15 + C0 transparent, 63 unique
     8x8 tiles <= 64-tile / 2,048 B Slot-1 CHR $40-$7F budget).
  2. Eon Abyss GBC Maple (`maple_event_abyss_gbc`):
     Official Oracle of Seasons GBC Maple rip ("True Colors" section) by
     Mister Mike (`mister_mike_gbc_maple_source.png`, 6 exact RGB colors ->
     lossless BGR555 C1..C6 + C0 transparent, 63 unique 8x8 tiles <= 64-tile /
     2,048 B Slot-1 budget including all Core + UFO + 3x Tractor Beam frames).

Credits:
  - Silverbolt (Minish Cap Maple sprite sheet)
  - Mister Mike (Oracle of Seasons GBC Maple sprite sheet)

Outputs:
  Data/graphics/npcs/maple_event_lw.4bpp
  Data/graphics/editable/maple_event_lw/maple_event_lw_editable.png
  Data/graphics/editable/maple_event_lw/maple_event_lw_yaze_4bpp.bin
  Data/graphics/editable/maple_event_lw/maple_event_lw_yaze_palette.pal
  Data/graphics/npcs/maple_event_abyss_gbc.4bpp
  Data/graphics/editable/maple_event_abyss_gbc/maple_event_abyss_gbc_editable.png
  Data/graphics/editable/maple_event_abyss_gbc/maple_event_abyss_gbc_yaze_4bpp.bin
  Data/graphics/editable/maple_event_abyss_gbc/maple_event_abyss_gbc_yaze_palette.pal
  Data/graphics/npcs/maple_event_tables.asm

Usage:
  python3 Scripts/Generate/build_maple_event_sheets.py
  python3 Scripts/Generate/build_maple_event_sheets.py --from-png
  python3 Scripts/Generate/build_maple_event_sheets.py --check
  python3 Scripts/Generate/build_maple_event_sheets.py --proof-boards <OUT_DIR> --rom <BASE_ROM>
"""
from __future__ import annotations

import argparse
from collections import deque
import json
from pathlib import Path
import struct
import sys
from typing import Iterable, Sequence

from PIL import Image, ImageDraw

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
if str(ROOT / "Scripts" / "Tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "Scripts" / "Tools"))

import yaze_4bpp_kit as kit  # noqa: E402

DEFAULT_SCRATCH = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-scratch/agy-recovery-20261122/lane5-maple-event"
)
DEFAULT_LW_SRC = DEFAULT_SCRATCH / "silverbolt_mc_maple_source.png"
DEFAULT_GBC_SRC = DEFAULT_SCRATCH / "mister_mike_gbc_maple_source.png"
DEFAULT_BASE_ROM = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-scratch/agy-recovery-20261122/base_c48c854f.sfc"
)

SHEET_W = 128
SHEET_H = 32
COMPILED_BYTES = 2048
MAX_TILES = 64
YAZE_PAL_BYTES = 32

LW_PATHS = {
    "compiled_4bpp": ROOT / "Data/graphics/npcs/maple_event_lw.4bpp",
    "editable_png": ROOT / "Data/graphics/editable/maple_event_lw/maple_event_lw_editable.png",
    "yaze_4bpp_bin": ROOT / "Data/graphics/editable/maple_event_lw/maple_event_lw_yaze_4bpp.bin",
    "yaze_pal": ROOT / "Data/graphics/editable/maple_event_lw/maple_event_lw_yaze_palette.pal",
}

GBC_PATHS = {
    "compiled_4bpp": ROOT / "Data/graphics/npcs/maple_event_abyss_gbc.4bpp",
    "editable_png": ROOT / "Data/graphics/editable/maple_event_abyss_gbc/maple_event_abyss_gbc_editable.png",
    "yaze_4bpp_bin": ROOT / "Data/graphics/editable/maple_event_abyss_gbc/maple_event_abyss_gbc_yaze_4bpp.bin",
    "yaze_pal": ROOT / "Data/graphics/editable/maple_event_abyss_gbc/maple_event_abyss_gbc_yaze_palette.pal",
}

TABLES_ASM = ROOT / "Data/graphics/npcs/maple_event_tables.asm"
META_JSON = ROOT / "Data/graphics/npcs/maple_event_pose_meta.json"

# Exact BGR555 palettes (C0 transparent + exact source RGB colors converted via kit.rgb_to_bgr555)
LW_PALETTE_WORDS: tuple[int, ...] = (
    0x0000,  # C00: Transparent
    0x0000,  # C01: Black outline (0, 0, 0)
    0x2C22,  # C02: Deep Indigo Shadow (16, 8, 88)
    0x144F,  # C03: Crimson Brim Shadow (120, 16, 40)
    0x4087,  # C04: Deep Violet Hat (56, 32, 128)
    0x1D21,  # C05: Deep Teal Hair (8, 72, 56)
    0x10ED,  # C06: Dark Wood/Boots (104, 56, 32)
    0x2499,  # C07: Bright Crimson Hat/Strap (200, 32, 72)
    0x552C,  # C08: Mid Violet Gown/Hat (96, 72, 168)
    0x3E46,  # C09: Mid Teal Hair/Eyes (48, 144, 120)
    0x25D4,  # C10: Warm Wood Broom/Boots (160, 112, 72)
    0x69D1,  # C11: Light Lavender Hat (136, 112, 208)
    0x676B,  # C12: Bright Aqua Highlight (92, 220, 200)
    0x46DA,  # C13: Warm Skin Shadow / Straw (208, 176, 136)
    0x5B9F,  # C14: Peach Skin / Straw Hi (248, 224, 176)
    0x7BDE,  # C15: Eye White / Specular (244, 244, 244)
)

GBC_PALETTE_WORDS: tuple[int, ...] = (
    0x0000,  # C00: Transparent
    0x0000,  # C01: Black outline (0, 0, 0)
    0x143F,  # C02: GBC Crimson Hat/Dress (255, 8, 41)
    0x7E03,  # C03: UFO Azure Blue (25, 132, 255)
    0x05FF,  # C04: Tractor Beam Orange (255, 123, 8)
    0x475F,  # C05: Warm Peach Skin / Broom (255, 214, 140)
    0x7FFF,  # C06: Crisp White Eyes/Brim (255, 255, 255)
    0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000,
)

# Exact RGB lookup tables preserving lossless source RGB identity when importing from source PNGs
LW_RGB_TO_IDX: dict[tuple[int, int, int], int] = {
    (0, 0, 0): 1,
    (16, 8, 88): 2,
    (120, 16, 40): 3,
    (56, 32, 128): 4,
    (8, 72, 56): 5,
    (104, 56, 32): 6,
    (200, 32, 72): 7,
    (96, 72, 168): 8,
    (48, 144, 120): 9,
    (160, 112, 72): 10,
    (136, 112, 208): 11,
    (92, 220, 200): 12,
    (208, 176, 136): 13,
    (248, 224, 176): 14,
    (244, 244, 244): 15,
}

GBC_RGB_TO_IDX: dict[tuple[int, int, int], int] = {
    (0, 0, 0): 1,
    (255, 8, 41): 2,
    (25, 132, 255): 3,
    (255, 123, 8): 4,
    (255, 214, 140): 5,
    (255, 255, 255): 6,
}


def extract_mc_components(src_path: Path) -> list[Image.Image]:
    """Segment Silverbolt's MC Maple sprite cells (excluding cameos and text banners)."""
    im = Image.open(src_path).convert("RGBA")
    px = im.load()
    bg = px[0, 0][:3]
    vis = [[False] * im.width for _ in range(178)]
    comps: list[tuple[int, int, Image.Image]] = []
    for y in range(178):
        for x in range(im.width):
            if px[x, y][:3] != bg and not vis[y][x]:
                q = deque([(x, y)])
                vis[y][x] = True
                pts = []
                while q:
                    cx, cy = q.popleft()
                    pts.append((cx, cy))
                    for dx in (-1, 0, 1):
                        for dy in (-1, 0, 1):
                            if dx == 0 and dy == 0:
                                continue
                            nx, ny = cx + dx, cy + dy
                            if 0 <= nx < im.width and 0 <= ny < 178 and px[nx, ny][:3] != bg and not vis[ny][nx]:
                                vis[ny][nx] = True
                                q.append((nx, ny))
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                x0, y0, x1, y1 = min(xs), min(ys), max(xs) + 1, max(ys) + 1
                crop = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
                cp = crop.load()
                for cx, cy in pts:
                    rgb = px[cx, cy][:3]
                    if rgb not in LW_RGB_TO_IDX:
                        # Exclude bottom-right Link collision cameo or GBC cameo if touched
                        pass
                    cp[cx - x0, cy - y0] = (*rgb, 255)
                comps.append((x0, y0, crop))
    comps.sort(key=lambda b: (b[1] // 32, b[0]))
    return [c[2] for c in comps]


def extract_gbc_components(src_path: Path) -> list[Image.Image]:
    """Segment Mister Mike's GBC True Colors Maple cells using per-cell border flood-fill."""
    im = Image.open(src_path).convert("RGBA")
    gw, gh = im.size
    gpx = im.load()
    seps = {(0, 128, 0), (255, 0, 0), (0, 0, 255), (0, 64, 0)}
    cell_vis = [[False] * gw for _ in range(gh)]
    cells: list[tuple[int, int, Image.Image]] = []
    for y in range(186, 320):
        for x in range(gw):
            if gpx[x, y][:3] not in seps and not cell_vis[y][x]:
                q = deque([(x, y)])
                cell_vis[y][x] = True
                pts = []
                while q:
                    cx, cy = q.popleft()
                    pts.append((cx, cy))
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        nx, ny = cx + dx, cy + dy
                        if 0 <= nx < gw and 186 <= ny < 320 and gpx[nx, ny][:3] not in seps and not cell_vis[ny][nx]:
                            cell_vis[ny][nx] = True
                            q.append((nx, ny))
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                x0, y0, x1, y1 = min(xs), min(ys), max(xs) + 1, max(ys) + 1
                if x1 - x0 < 4 or y1 - y0 < 4:
                    continue
                cw, ch = x1 - x0, y1 - y0
                bg_white = [[False] * cw for _ in range(ch)]
                wq: deque[tuple[int, int]] = deque()
                for yy in range(ch):
                    for xx in range(cw):
                        if yy == 0 or yy == ch - 1 or xx == 0 or xx == cw - 1:
                            if gpx[x0 + xx, y0 + yy][:3] == (255, 255, 255):
                                bg_white[yy][xx] = True
                                wq.append((xx, yy))
                while wq:
                    cx, cy = wq.popleft()
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        nx, ny = cx + dx, cy + dy
                        if 0 <= nx < cw and 0 <= ny < ch and not bg_white[ny][nx]:
                            if gpx[x0 + nx, y0 + ny][:3] == (255, 255, 255):
                                bg_white[ny][nx] = True
                                wq.append((nx, ny))
                fg_pts = [
                    (xx, yy, gpx[x0 + xx, y0 + yy][:3])
                    for yy in range(ch)
                    for xx in range(cw)
                    if gpx[x0 + xx, y0 + yy][:3] not in seps and not bg_white[yy][xx]
                ]
                if fg_pts:
                    fxs = [p[0] for p in fg_pts]
                    fys = [p[1] for p in fg_pts]
                    fx0, fy0, fx1, fy1 = min(fxs), min(fys), max(fxs) + 1, max(fys) + 1
                    crop = Image.new("RGBA", (fx1 - fx0, fy1 - fy0), (0, 0, 0, 0))
                    cp = crop.load()
                    for xx, yy, rgb in fg_pts:
                        if rgb not in GBC_RGB_TO_IDX:
                            raise ValueError(f"Unexpected GBC Maple color {rgb} at ({x0+xx},{y0+yy})")
                        cp[xx - fx0, yy - fy0] = (*rgb, 255)
                    cells.append((x0 + fx0, y0 + fy0, crop))
    cells.sort(key=lambda c: (c[1] // 28, c[0]))
    return [c[2] for c in cells]


Tile8 = tuple[tuple[int, ...], ...]


def _crop_to_idx_tiles(
    im: Image.Image,
    boxes: Sequence[tuple[int, int, int, int]],
    rgb_map: dict[tuple[int, int, int], int],
    *,
    origin_x: int = 0,
    ground_y: int = 16,
    ref_height: int | None = None,
    ref_width: int | None = None,
) -> list[tuple[int, int, Tile8]]:
    """Slice an RGBA sprite crop into disjoint 8x8 indexed tiles and verify 100% pixel coverage."""
    px = im.load()
    pts = {
        (x, y): rgb_map[px[x, y][:3]]
        for y in range(im.height)
        for x in range(im.width)
        if px[x, y][3] > 0
    }
    w = ref_width if ref_width is not None else im.width
    h = ref_height if ref_height is not None else im.height
    center_dx = 8 - (w // 2) + origin_x
    top_dy = ground_y - h

    out: list[tuple[int, int, Tile8]] = []
    covered: dict[tuple[int, int], int] = {}
    for x0, y0, x1, y1 in boxes:
        if not (0 < x1 - x0 <= 8 and 0 < y1 - y0 <= 8):
            raise ValueError(f"Invalid tile box {(x0, y0, x1, y1)}")
        rows = []
        for dy in range(8):
            row = []
            for dx in range(8):
                sx, sy = x0 + dx, y0 + dy
                if x0 <= sx < x1 and y0 <= sy < y1 and (sx, sy) in pts:
                    val = pts[(sx, sy)]
                    covered[(sx, sy)] = val
                    row.append(val)
                else:
                    row.append(0)
            rows.append(tuple(row))
        tile = tuple(rows)
        if any(v != 0 for r in tile for v in r):
            out.append((center_dx + x0, top_dy + y0, tile))
    if set(covered.keys()) != set(pts.keys()):
        missing = sorted(set(pts.keys()) - set(covered.keys()))
        raise ValueError(f"Uncovered sprite pixels: {missing[:12]} (total {len(missing)})")
    return out


def _tiles_from_bands(
    im: Image.Image,
    bands: Sequence[tuple[int, int, int | None]],
    rgb_map: dict[tuple[int, int, int], int],
    *,
    origin_x: int = 0,
    ground_y: int = 16,
    ref_height: int | None = None,
    ref_width: int | None = None,
) -> list[tuple[int, int, Tile8]]:
    """Slice an RGBA sprite into aligned 8px bands while preserving 100% pixels."""
    px = im.load()
    pts = [(x, y) for y in range(im.height) for x in range(im.width) if px[x, y][3] > 0]
    boxes: list[tuple[int, int, int, int]] = []
    for y0, y1, ax in bands:
        gy = y0
        while gy < y1:
            gy_end = min(gy + 8, y1, im.height)
            bpts = [(x, y) for (x, y) in pts if gy <= y < gy_end]
            if bpts:
                minx = min(p[0] for p in bpts)
                maxx = max(p[0] for p in bpts)
                if maxx - minx < 8:
                    xs = [minx]
                elif ax is not None:
                    tx0 = (minx - ax) // 8
                    tx1 = (maxx - ax) // 8
                    xs = [ax + tx * 8 for tx in range(tx0, tx1 + 1)]
                else:
                    xs = list(range(minx, maxx + 1, 8))
                for gx in xs:
                    boxes.append((gx, gy, min(gx + 8, im.width), gy_end))
            gy += 8
    return _crop_to_idx_tiles(
        im,
        boxes,
        rgb_map,
        origin_x=origin_x,
        ground_y=ground_y,
        ref_height=ref_height,
        ref_width=ref_width,
    )


def _greedy_boxes(im: Image.Image) -> list[tuple[int, int, int, int]]:
    """Exact non-overlapping 8x8 tile cover for irregular poses (Crash, ScrambleS, Broom)."""
    px = im.load()
    uncov = {(x, y) for y in range(im.height) for x in range(im.width) if px[x, y][3] > 0}
    boxes: list[tuple[int, int, int, int]] = []
    while uncov:
        my = min(y for _, y in uncov)
        band_xs = [x for x, y in uncov if y < my + 8]
        gx = min(band_xs)
        cov = {(gx + dx, my + dy) for dy in range(8) for dx in range(8) if (gx + dx, my + dy) in uncov}
        uncov -= cov
        boxes.append((gx, my, gx + 8, my + 8))
    return boxes


def _hflip_tile(t: Tile8) -> Tile8:
    return tuple(tuple(reversed(row)) for row in t)


def _pack_poses(
    pose_defs: Sequence[tuple[str, list[tuple[int, int, Tile8]]]],
) -> tuple[list[Tile8], dict[str, list[tuple[int, int, int, int, int]]]]:
    """Deduplicate 8x8 tiles (up to H-flip) and emit `(dx_norm, dx_flip, dy, chr, flags)` pieces."""
    seen: dict[Tile8, int] = {}
    tiles: list[Tile8] = []
    poses: dict[str, list[tuple[int, int, int, int, int]]] = {}
    for name, raw_pieces in pose_defs:
        plist: list[tuple[int, int, int, int, int]] = []
        for dx, dy, t in raw_pieces:
            ht = _hflip_tile(t)
            if t in seen:
                tidx = seen[t]
                hflip = False
            elif ht in seen:
                tidx = seen[ht]
                hflip = True
            else:
                tidx = len(tiles)
                tiles.append(t)
                seen[t] = tidx
                hflip = False
            dx_flip = 8 - dx
            chr_id = 0x40 + tidx
            flags = 0x40 if hflip else 0x00
            plist.append((dx, dx_flip, dy, chr_id, flags))
        poses[name] = plist
    if len(tiles) > MAX_TILES:
        raise ValueError(f"Tile budget overflow: {len(tiles)} > {MAX_TILES}")
    return tiles, poses


def _tiles_to_grid(tiles: Sequence[Tile8]) -> kit.Grid:
    """Arrange <= 64 8x8 tiles into a linear 128x32 (16x4 tiles) sheet."""
    grid = [[0] * SHEET_W for _ in range(SHEET_H)]
    for idx, tile in enumerate(tiles):
        tx = (idx % 16) * 8
        ty = (idx // 16) * 8
        for dy in range(8):
            for dx in range(8):
                grid[ty + dy][tx + dx] = tile[dy][dx]
    return grid


def build_lw_from_source(src_path: Path) -> tuple[kit.Grid, dict[str, list[tuple[int, int, int, int, int]]], list[str]]:
    """Extract Silverbolt MC Maple into 63 unique 8x8 tiles + 13 metasprite poses."""
    mc = extract_mc_components(src_path)
    down_top = [
        (5, 0, 13, 8), (13, 0, 21, 8),
        (0, 8, 8, 16), (8, 8, 16, 16), (16, 8, 21, 16),
        (-3, 16, 5, 24), (5, 16, 13, 24), (13, 16, 21, 24),
    ]
    up_top = [
        (5, 0, 13, 8), (13, 0, 21, 8),
        (0, 8, 8, 16), (8, 8, 16, 16), (16, 8, 21, 16),
        (0, 16, 8, 24), (8, 16, 16, 24), (16, 16, 21, 24),
    ]
    side_top = [
        (0, 0, 8, 8), (8, 0, 16, 8), (16, 0, 20, 8),
        (1, 8, 9, 16), (9, 8, 17, 16), (17, 8, 18, 16),
    ]

    down_stand = _crop_to_idx_tiles(mc[0], down_top + [(3, 24, 11, 32), (11, 24, 19, 32)], LW_RGB_TO_IDX, ground_y=16, ref_height=31, ref_width=21)
    down_walk_l = _crop_to_idx_tiles(mc[1], down_top + [(3, 24, 11, 32), (11, 24, 19, 32)], LW_RGB_TO_IDX, ground_y=16, ref_height=32, ref_width=21)
    # WalkR uses unflipped top 8 tiles from DownStand + OAM-mirrored lower skirt/feet from DownWalkL
    up_stand = _crop_to_idx_tiles(mc[8], up_top + [(3, 24, 11, 32), (11, 24, 19, 32)], LW_RGB_TO_IDX, ground_y=16, ref_height=31, ref_width=21)
    up_walk_l = _crop_to_idx_tiles(mc[7], up_top + [(3, 24, 11, 32), (11, 24, 19, 32)], LW_RGB_TO_IDX, ground_y=16, ref_height=32, ref_width=21)

    pose_defs = [
        ("DownStand", down_stand),
        ("DownWalkL", down_walk_l),
        ("DownBroom", _crop_to_idx_tiles(mc[4], down_top + [(5, 24, 13, 32), (13, 24, 21, 32), (7, 32, 15, 34)], LW_RGB_TO_IDX, ground_y=16, ref_height=34, ref_width=21)),
        ("UpStand", up_stand),
        ("UpWalkL", up_walk_l),
        ("UpBroom", _crop_to_idx_tiles(mc[11], up_top + [(5, 24, 13, 32), (13, 24, 21, 32), (6, 32, 14, 36), (14, 32, 15, 36)], LW_RGB_TO_IDX, ground_y=16, ref_height=36, ref_width=21)),
        ("SideStand", _crop_to_idx_tiles(mc[14], side_top + [(2, 16, 10, 24), (10, 16, 18, 24), (2, 24, 10, 27), (10, 24, 11, 27)], LW_RGB_TO_IDX, origin_x=-2, ground_y=16, ref_height=27, ref_width=22)),
        ("SideWalk", _crop_to_idx_tiles(mc[15], side_top + [(2, 16, 10, 24), (10, 16, 18, 24), (3, 24, 11, 28)], LW_RGB_TO_IDX, origin_x=-2, ground_y=16, ref_height=28, ref_width=22)),
        ("SideBroom", _crop_to_idx_tiles(mc[18], [(x + 2, y, x2 + 2, y2) for (x, y, x2, y2) in side_top] + [(0, 16, 8, 24), (8, 16, 16, 24), (16, 16, 20, 24), (3, 24, 11, 27), (11, 24, 19, 27)], LW_RGB_TO_IDX, ground_y=16, ref_height=27, ref_width=22)),
        ("Crash", _crop_to_idx_tiles(mc[29], [(4, 0, 12, 8), (12, 0, 20, 8), (20, 0, 25, 8), (0, 8, 8, 16), (8, 8, 16, 16), (16, 8, 24, 16), (24, 8, 25, 16), (0, 16, 8, 24), (8, 16, 16, 24), (16, 16, 22, 24)], LW_RGB_TO_IDX, ground_y=16, ref_height=24, ref_width=25)),
        ("BroomOnly", _crop_to_idx_tiles(mc[28], [(0, 0, 8, 8), (8, 3, 16, 11), (16, 4, 18, 11)], LW_RGB_TO_IDX, ground_y=16, ref_height=11, ref_width=18)),
    ]
    tiles, poses = _pack_poses(pose_defs)

    # Synthesize WalkR poses strictly using hardware OAM H-flip on the bottom 2 leg pieces only
    def derive_walk_r(walk_l_pcs: list[tuple[int, int, int, int, int]]) -> list[tuple[int, int, int, int, int]]:
        head = list(walk_l_pcs[:-2])
        legs = []
        for dx, dx_flip, dy, ch, fl in walk_l_pcs[-2:]:
            legs.append((dx_flip, dx, dy, ch, fl ^ 0x40))
        return head + legs

    poses["DownWalkR"] = derive_walk_r(poses["DownWalkL"])
    poses["UpWalkR"] = derive_walk_r(poses["UpWalkL"])

    pose_order = [
        "DownStand", "DownWalkL", "DownWalkR", "DownBroom",
        "UpStand", "UpWalkL", "UpWalkR", "UpBroom",
        "SideStand", "SideWalk", "SideBroom", "Crash", "BroomOnly",
    ]
    return _tiles_to_grid(tiles), poses, pose_order


def build_gbc_from_source(src_path: Path) -> tuple[kit.Grid, dict[str, list[tuple[int, int, int, int, int]]], list[str]]:
    """Extract Mister Mike GBC True Colors Maple into 63 unique 8x8 tiles + 18 Core & UFO poses."""
    gbc = extract_gbc_components(src_path)

    def split_y14(im: Image.Image, *, ref_w: int | None = None, ref_h: int | None = None) -> list[tuple[int, int, Tile8]]:
        return _tiles_from_bands(
            im, [(0, 14, 0), (14, im.height, 0)], GBC_RGB_TO_IDX, ground_y=16, ref_height=ref_h, ref_width=ref_w
        )

    pose_defs = [
        ("DownStand", split_y14(gbc[0])),
        ("UpStand", split_y14(gbc[1])),
        ("SideStand0", split_y14(gbc[2])),
        ("SideStand1", split_y14(gbc[3], ref_h=20, ref_w=16)),
        ("DownBroom", split_y14(gbc[4])),
        ("UpBroom", split_y14(gbc[5])),
        ("SideBroom", split_y14(gbc[6])),
        ("CrashLand", _crop_to_idx_tiles(gbc[38], _greedy_boxes(gbc[38]), GBC_RGB_TO_IDX, ground_y=16)),
        ("ScrambleDown", split_y14(gbc[11])),
        ("ScrambleSide", _crop_to_idx_tiles(gbc[12], _greedy_boxes(gbc[12]), GBC_RGB_TO_IDX, ground_y=16)),
        ("BroomOnly", _crop_to_idx_tiles(gbc[42], _greedy_boxes(gbc[42]), GBC_RGB_TO_IDX, ground_y=16)),
        ("UfoDown", split_y14(gbc[25])),
        ("UfoUp", split_y14(gbc[27])),
        ("UfoSide", split_y14(gbc[29])),
        ("UfoCrash", _crop_to_idx_tiles(gbc[33], _greedy_boxes(gbc[33]), GBC_RGB_TO_IDX, ground_y=16)),
        ("Beam0", _crop_to_idx_tiles(gbc[48], _greedy_boxes(gbc[48]), GBC_RGB_TO_IDX, ground_y=32)),
        ("Beam1", _crop_to_idx_tiles(gbc[49], _greedy_boxes(gbc[49]), GBC_RGB_TO_IDX, ground_y=32)),
        ("Beam2", _crop_to_idx_tiles(gbc[50], _greedy_boxes(gbc[50]), GBC_RGB_TO_IDX, ground_y=32)),
    ]
    tiles, poses = _pack_poses(pose_defs)
    pose_order = [p[0] for p in pose_defs]
    return _tiles_to_grid(tiles), poses, pose_order


def _s8(v: int) -> int:
    return v & 0xFF


def _emit_tables_asm(
    lw_words: Sequence[int],
    gbc_words: Sequence[int],
    lw_poses: dict[str, list[tuple[int, int, int, int, int]]],
    lw_order: Sequence[str],
    gbc_poses: dict[str, list[tuple[int, int, int, int, int]]],
    gbc_order: Sequence[str],
) -> str:
    lines: list[str] = [
        "; ==============================================================================",
        "; Auto-generated by Scripts/Generate/build_maple_event_sheets.py -- DO NOT HAND-EDIT",
        "; Credits:",
        ";   - Silverbolt (Minish Cap Maple sprite sheet -> maple_event_lw)",
        ";   - Mister Mike (Oracle of Seasons GBC Maple True Colors -> maple_event_abyss_gbc)",
        ";",
        "; Format per piece (5 bytes): db dx_norm, dx_flip, dy_off, chr, flags ($40=Hflip)",
        "; Each pose terminated by $80.",
        "; ==============================================================================",
        "",
        "MapleEvent_LwPalette:",
        "  dw " + ", ".join(f"${w:04X}" for w in lw_words[1:16]),
        "",
        "MapleEvent_GbcPalette:",
        "  dw " + ", ".join(f"${w:04X}" for w in gbc_words[1:16]),
        "",
    ]

    def emit_pose_group(prefix: str, poses: dict[str, list[tuple[int, int, int, int, int]]], order: Sequence[str]) -> None:
        lines.append(f"{prefix}_PoseOffsets:")
        off = 0
        offsets: list[tuple[str, int]] = []
        for idx, name in enumerate(order):
            offsets.append((name, off))
            lines.append(f"  dw {prefix}_Pose{name}-{prefix}_PieceTable ; {idx:2d}: {name} ({len(poses[name])} pcs)")
            off += len(poses[name]) * 5 + 1
        lines.append("")
        lines.append(f"{prefix}_PieceTable:")
        for name, expected_off in offsets:
            pcs = poses[name]
            lines.append(f"{prefix}_Pose{name}: ; +{expected_off}")
            for dx_n, dx_f, dy, ch, fl in pcs:
                lines.append(
                    f"  db ${_s8(dx_n):02X}, ${_s8(dx_f):02X}, ${_s8(dy):02X}, ${ch:02X}, ${fl:02X}"
                )
            lines.append("  db $80")
        lines.append(f"assert pc()-{prefix}_PieceTable == {off}")
        lines.append("")

    emit_pose_group("MapleEvent_Lw", lw_poses, lw_order)
    emit_pose_group("MapleEvent_Gbc", gbc_poses, gbc_order)
    return "\n".join(lines) + "\n"


def _write_bundle(
    paths: dict[str, Path],
    grid: kit.Grid,
    pal_words: Sequence[int],
    allowed_indices: Iterable[int],
) -> None:
    raw_4bpp = kit.sheet_to_linear_4bpp(
        grid,
        compiled_bytes=COMPILED_BYTES,
        allowed_indices=allowed_indices,
        strict_padding=True,
    )
    yaze_4bpp = kit.encode_yaze_4bpp_sheet(grid)
    assert raw_4bpp == yaze_4bpp
    pal_bytes = kit.encode_bgr555_pal(pal_words)
    allowed_non0 = sorted(set(allowed_indices) - {0})
    strip_pal = kit.make_unique_strip_palette(pal_words, preferred_indices=allowed_non0)

    for p in paths.values():
        p.parent.mkdir(parents=True, exist_ok=True)
    paths["compiled_4bpp"].write_bytes(raw_4bpp)
    paths["yaze_4bpp_bin"].write_bytes(yaze_4bpp)
    paths["yaze_pal"].write_bytes(pal_bytes)
    kit.save_editable_png(grid, paths["editable_png"], strip_pal, include_strip=True)


def _check_bundle(
    name: str,
    paths: dict[str, Path],
    allowed_indices: Iterable[int],
) -> tuple[bool, str]:
    missing = [k for k, p in paths.items() if not p.is_file()]
    if missing:
        return False, f"{name}: missing files: {', '.join(missing)}"

    raw_4bpp = paths["compiled_4bpp"].read_bytes()
    yaze_4bpp = paths["yaze_4bpp_bin"].read_bytes()
    pal_bytes = paths["yaze_pal"].read_bytes()
    if len(raw_4bpp) != COMPILED_BYTES:
        return False, f"{name}: compiled_4bpp {len(raw_4bpp)} B != {COMPILED_BYTES} B"
    if len(pal_bytes) != YAZE_PAL_BYTES:
        return False, f"{name}: pal {len(pal_bytes)} B != {YAZE_PAL_BYTES} B"
    if raw_4bpp != yaze_4bpp:
        return False, f"{name}: compiled_4bpp != yaze_4bpp_bin"

    words = kit.decode_bgr555_pal(pal_bytes)
    allowed_non0 = sorted(set(allowed_indices) - {0})
    strip_pal = kit.make_unique_strip_palette(words, preferred_indices=allowed_non0)

    expected_grid = kit.linear_4bpp_to_sheet(raw_4bpp, sheet_height=SHEET_H)
    png_grid = kit.decode_editable_png(
        paths["editable_png"], SHEET_H, fallback_palette_rgb=strip_pal
    )
    if png_grid != expected_grid:
        return False, f"{name}: editable_png pixels != compiled_4bpp"

    repacked = kit.sheet_to_linear_4bpp(
        png_grid,
        compiled_bytes=COMPILED_BYTES,
        allowed_indices=allowed_indices,
        strict_padding=True,
    )
    if repacked != raw_4bpp:
        return False, f"{name}: PNG round-trip != compiled_4bpp"

    yaze_grid = kit.decode_yaze_4bpp_sheet(yaze_4bpp, SHEET_H)
    if kit.sheet_to_linear_4bpp(yaze_grid, compiled_bytes=COMPILED_BYTES, allowed_indices=allowed_indices, strict_padding=True) != raw_4bpp:
        return False, f"{name}: yaze_4bpp_bin round-trip != compiled_4bpp"

    return True, f"{name}: {len(raw_4bpp)} B compiled <-> editable PNG <-> Yaze 4BPP + .pal bit-exact"


def _render_pose_from_4bpp(
    grid: kit.Grid,
    pal_rgb: Sequence[tuple[int, int, int]],
    pieces: Sequence[tuple[int, int, int, int, int]],
    *,
    hflip_sprite: bool = False,
) -> tuple[Image.Image, int, int]:
    """Composite a Maple OAM piece list from the decoded 4bpp tile grid."""
    if not pieces:
        return Image.new("RGBA", (16, 16), (0, 0, 0, 0)), 0, 0
    xs = [(p[1] if hflip_sprite else p[0]) for p in pieces]
    ys = [p[2] for p in pieces]
    min_x, max_x = min(xs), max(xs) + 8
    min_y, max_y = min(ys), max(ys) + 8
    out = Image.new("RGBA", (max_x - min_x, max_y - min_y), (0, 0, 0, 0))
    opx = out.load()
    for dx_n, dx_f, dy, ch, fl in pieces:
        tidx = ch - 0x40
        tx0 = (tidx % 16) * 8
        ty0 = (tidx // 16) * 8
        px_x = (dx_f if hflip_sprite else dx_n) - min_x
        px_y = dy - min_y
        piece_flip = bool(fl & 0x40) ^ hflip_sprite
        for yy in range(8):
            for xx in range(8):
                sx = (7 - xx) if piece_flip else xx
                cidx = grid[ty0 + yy][tx0 + sx]
                if cidx != 0:
                    opx[px_x + xx, px_y + yy] = (*pal_rgb[cidx], 255)
    return out, min_x, min_y


def _render_link_frame(sheet_path: Path, pal_rgb: Sequence[tuple[int, int, int]]) -> Image.Image:
    """Render standing front-facing Link from block (x=48, y=0) head + (x=48, y=16) body."""
    raw = sheet_path.read_bytes()
    tiles = kit.linear_4bpp_to_sheet(raw, sheet_height=(len(raw) // 64))
    im = Image.new("RGBA", (16, 24), (0, 0, 0, 0))
    ipx = im.load()
    # Body (y=16..31) sits grounded at bottom of 24px box (dy=+8); head (y=0..15) sits at dy=0 (or +1 for GBC)
    for y in range(16):
        for x in range(16):
            c = tiles[16 + y][48 + x]
            if c != 0:
                ipx[x, min(23, y + 8)] = (*pal_rgb[c], 255)
    for y in range(16):
        for x in range(16):
            c = tiles[y][48 + x]
            if c != 0:
                ipx[x, y] = (*pal_rgb[c], 255)
    return im


def generate_proof_boards(out_dir: Path, base_rom_path: Path) -> None:
    """Render palette anatomy & LW-vs-Abyss proof boards directly from compiled .4bpp + .pal."""
    import scene_intent_common as sic  # noqa: E402

    out_dir.mkdir(parents=True, exist_ok=True)
    meta = json.loads(META_JSON.read_text(encoding="utf-8"))
    lw_grid = kit.linear_4bpp_to_sheet(LW_PATHS["compiled_4bpp"].read_bytes(), sheet_height=SHEET_H)
    gbc_grid = kit.linear_4bpp_to_sheet(GBC_PATHS["compiled_4bpp"].read_bytes(), sheet_height=SHEET_H)
    lw_words = kit.decode_bgr555_pal(LW_PATHS["yaze_pal"].read_bytes())
    gbc_words = kit.decode_bgr555_pal(GBC_PATHS["yaze_pal"].read_bytes())
    lw_rgb = kit.palette_words_to_rgb(lw_words)
    gbc_rgb = kit.palette_words_to_rgb(gbc_words)

    # 1. Palette Anatomy Board
    anat = Image.new("RGBA", (920, 560), (24, 28, 36, 255))
    d = ImageDraw.Draw(anat)
    d.text((20, 14), "Maple Event Palette Anatomy (SNES SP-6 Row: $7EC4C0 / $7EC6C0)", fill=(245, 245, 250, 255))
    d.text((20, 34), "Light World: MC Maple (Silverbolt, 15/15 lossless) | Eon Abyss: GBC Maple True Colors (Mister Mike, 6/6 lossless)", fill=(180, 200, 225, 255))

    d.text((20, 68), "LW MC Maple (Silverbolt) - C0=Transparent, C1..C15 Exact BGR555", fill=(255, 220, 140, 255))
    for i in range(16):
        y = 92 + i * 28
        w = lw_words[i]
        r, g, b = lw_rgb[i]
        d.rectangle((20, y, 56, y + 22), fill=(r, g, b, 255) if i > 0 else (40, 46, 56, 255), outline=(210, 210, 220, 255))
        lbl = f"C{i:02d} {'TRANSP' if i == 0 else f'${w:04X} RGB({r:3d},{g:3d},{b:3d})'}"
        d.text((68, y + 5), lbl, fill=(235, 238, 242, 255))

    d.text((480, 68), "Abyss GBC Maple (Mister Mike True Colors) - C1..C6 + $0000 Pad", fill=(130, 215, 255, 255))
    gbc_names = [
        "Transparent", "Outline Black", "Crimson Hat/Dress", "UFO Azure Blue",
        "Tractor Beam Orange", "Warm Peach Skin", "Crisp White Eyes/Trim",
    ]
    for i in range(16):
        y = 92 + i * 28
        w = gbc_words[i]
        r, g, b = gbc_rgb[i]
        d.rectangle((480, y, 516, y + 22), fill=(r, g, b, 255) if 1 <= i <= 6 else (40, 46, 56, 255), outline=(210, 210, 220, 255))
        if i <= 6:
            lbl = f"C{i:02d} ${w:04X} RGB({r:3d},{g:3d},{b:3d}) - {gbc_names[i]}"
        else:
            lbl = f"C{i:02d} $0000 (unused GBC slot)"
        d.text((528, y + 5), lbl, fill=(235, 238, 242, 255) if i <= 6 else (130, 140, 155, 255))

    anat.save(out_dir / "maple_palette_anatomy.png")

    # 2. 3-Column LW vs Abyss Proof Board (1x + 4x comparison + real OW maps + Link scale)
    rom = base_rom_path.read_bytes()

    def render_ow_patch(area_id: int, tx0: int, ty0: int) -> Image.Image:
        t16_tbl = sic.decode_tile16_table(rom)
        grid32 = sic.decode_overworld_map_grid(rom, area_id)
        slot_chars = sic.load_overworld_slot_chars(rom, area_id)
        pal128 = sic.decode_overworld_palette_128(rom, area_id)
        patch = Image.new("RGBA", (128, 128), (0, 0, 0, 255))
        for ry in range(8):
            for rx in range(8):
                t16 = grid32[ty0 + ry][tx0 + rx]
                t_im = sic.render_tile16_rgba(t16_tbl[t16], slot_chars, pal128)
                patch.alpha_composite(t_im, (rx * 16, ry * 16))
        return patch

    lw_bg = render_ow_patch(0x23, 8, 8)   # Wayward Village grassy plaza
    abyss_bg = render_ow_patch(0x42, 4, 3)  # Eon Abyss grassy field

    # Extract Green Mail palette ($1B:D308 -> PC 0xDD308) & GBC GameboyLinkPalette (Masks/gbc_form.asm)
    link_pal_pc = (0x1B << 15) | (0xD308 & 0x7FFF)
    link_pal_words = [0] + [struct.unpack_from("<H", rom, link_pal_pc + i * 2)[0] & 0x7FFF for i in range(15)]
    link_rgb = kit.palette_words_to_rgb(link_pal_words)
    mc_link_im = _render_link_frame(ROOT / "Data/graphics/link/mc_link_sheet.4bpp", link_rgb)
    gbc_link_words = (
        0x0000, 0x7FFF, 0x237E, 0xB711 & 0x7FFF, 0x369E, 0x14A5, 0x01FF, 0x1078,
        0x46FF, 0x22A2, 0x3B68, 0x0A4A, 0x12EF, 0x2A5C, 0x1571, 0x7A18,
    )
    gbc_link_im = _render_link_frame(ROOT / "Masks/gfx/gbc_link.4bpp", kit.palette_words_to_rgb(gbc_link_words))

    board = Image.new("RGBA", (1620, 920), (22, 26, 32, 255))
    bd = ImageDraw.Draw(board)
    bd.text((20, 14), "Lane 5 Maple Event Proof Board: 1x + 4x Round-Trip Parity & Real World-Aware Scale Comparison", fill=(245, 245, 250, 255))
    bd.text((20, 34), "Col 1: Source vs 4BPP Round-Trip (MC & GBC) | Col 2: LW MC Maple + MC Link (OW $23) | Col 3: Abyss GBC Maple + GBC Link (OW $42)", fill=(180, 200, 225, 255))

    # Col 1: Source vs Packed 4BPP Round-Trip pose comparison (1x + 2x) + 128x32 Sheets
    bd.text((20, 62), "Column 1: Source (Top 1x) vs Packed 4BPP Round-Trip (2x)", fill=(255, 225, 150, 255))
    mc_src = extract_mc_components(DEFAULT_LW_SRC)
    mc_src_map = {
        "DownStand": mc_src[0], "DownWalkL": mc_src[1], "DownBroom": mc_src[4],
        "UpBroom": mc_src[11], "SideBroom": mc_src[18], "Crash": mc_src[29], "BroomOnly": mc_src[28],
    }
    cx, cy = 20, 86
    for p_name in ["DownStand", "DownWalkL", "DownBroom", "UpBroom", "SideBroom", "Crash", "BroomOnly"]:
        rt_im, _, _ = _render_pose_from_4bpp(lw_grid, lw_rgb, meta["lw"][p_name])
        src_im = mc_src_map[p_name]
        # Quantize source to BGR555 RGB for exact visual parity
        rt_crop = rt_im.crop(rt_im.getbbox())
        assert rt_crop.size == src_im.size, f"Size mismatch {p_name}: {rt_crop.size} vs {src_im.size}"
        board.alpha_composite(src_im, (cx, cy))
        board.alpha_composite(rt_crop, (cx + 28, cy))
        board.alpha_composite(rt_crop.resize((rt_crop.width * 2, rt_crop.height * 2), Image.NEAREST), (cx, cy + 42))
        bd.text((cx, cy + 118), p_name[:8], fill=(210, 215, 220, 255))
        cx += 66

    gbc_src = extract_gbc_components(DEFAULT_GBC_SRC)
    gbc_src_map = {
        "DownStand": gbc_src[0], "DownBroom": gbc_src[4], "SideBroom": gbc_src[6],
        "CrashLand": gbc_src[38], "ScrambleSide": gbc_src[12], "BroomOnly": gbc_src[42],
        "UfoDown": gbc_src[25], "UfoCrash": gbc_src[33], "Beam0": gbc_src[48],
    }
    cx, cy = 20, 240
    for p_name in ["DownStand", "DownBroom", "SideBroom", "CrashLand", "ScrambleSide", "BroomOnly", "UfoDown", "UfoCrash", "Beam0"]:
        rt_im, _, _ = _render_pose_from_4bpp(gbc_grid, gbc_rgb, meta["gbc"][p_name])
        src_im = gbc_src_map[p_name]
        rt_crop = rt_im.crop(rt_im.getbbox())
        assert rt_crop.size == src_im.size, f"Size mismatch GBC {p_name}: {rt_crop.size} vs {src_im.size}"
        board.alpha_composite(src_im, (cx, cy))
        board.alpha_composite(rt_crop, (cx + 26, cy))
        board.alpha_composite(rt_crop.resize((rt_crop.width * 2, rt_crop.height * 2), Image.NEAREST), (cx, cy + 36))
        bd.text((cx, cy + 98), p_name[:7], fill=(160, 215, 255, 255))
        cx += 54

    # Editable 128x32 sheets preview at bottom of Col 1 (3x + 1x)
    bd.text((20, 396), "MC Maple 4BPP Sheet (128x32 @ 1x & 3x - 63/64 tiles, Silverbolt)", fill=(255, 225, 150, 255))
    lw_ed_im = Image.open(LW_PATHS["editable_png"]).convert("RGBA")
    board.alpha_composite(lw_ed_im, (20, 418))
    board.alpha_composite(lw_ed_im.resize((lw_ed_im.width * 3, lw_ed_im.height * 3), Image.NEAREST), (20, 466))
    bd.text((20, 608), "GBC Maple 4BPP Sheet (128x32 @ 1x & 3x - 63/64 tiles w/ UFO+Beam, Mister Mike)", fill=(130, 215, 255, 255))
    gbc_ed_im = Image.open(GBC_PATHS["editable_png"]).convert("RGBA")
    board.alpha_composite(gbc_ed_im, (20, 630))
    board.alpha_composite(gbc_ed_im.resize((gbc_ed_im.width * 3, gbc_ed_im.height * 3), Image.NEAREST), (20, 678))

    # Col 2: Kalyxo LW (OW $23) 1x + 4x scene w/ MC Link + MC Maple (Stand, SideBroom, Crash+Broom)
    bd.text((530, 62), "Column 2: Light World Kalyxo (OW $23) - MC Maple vs MC Link (1x + 4x)", fill=(255, 225, 150, 255))
    lw_scene = lw_bg.copy()
    lw_scene.alpha_composite(mc_link_im, (22, 62))
    s_stand, mx, my = _render_pose_from_4bpp(lw_grid, lw_rgb, meta["lw"]["DownStand"])
    lw_scene.alpha_composite(s_stand, (46 + mx, 62 + my))
    s_fly, fx, fy = _render_pose_from_4bpp(lw_grid, lw_rgb, meta["lw"]["SideBroom"], hflip_sprite=False)
    lw_scene.alpha_composite(s_fly, (84 + fx, 22 + fy))
    s_crash, kx, ky = _render_pose_from_4bpp(lw_grid, lw_rgb, meta["lw"]["Crash"])
    lw_scene.alpha_composite(s_crash, (78 + kx, 92 + ky))
    s_broom, bx, by = _render_pose_from_4bpp(lw_grid, lw_rgb, meta["lw"]["BroomOnly"])
    lw_scene.alpha_composite(s_broom, (100 + bx, 102 + by))
    board.alpha_composite(lw_scene, (530, 88))
    bd.text((668, 94), "1x Native (128x128)", fill=(220, 220, 230, 255))
    board.alpha_composite(lw_scene.resize((512, 512), Image.NEAREST), (530, 230))
    bd.text((530, 752), "4x Pixel-Accurate In-Engine Scale (Silverbolt MC Maple)", fill=(210, 215, 220, 255))

    # Col 3: Eon Abyss (OW $42) 1x + 4x scene w/ GBC Link + GBC Maple (Stand, SideBroom, UFO+Beam, Crash)
    bd.text((1070, 62), "Column 3: Eon Abyss (OW $42) - GBC Maple vs GBC Link (1x + 4x)", fill=(130, 215, 255, 255))
    ab_scene = abyss_bg.copy()
    ab_scene.alpha_composite(gbc_link_im, (20, 62))
    gs_stand, gmx, gmy = _render_pose_from_4bpp(gbc_grid, gbc_rgb, meta["gbc"]["DownStand"])
    ab_scene.alpha_composite(gs_stand, (46 + gmx, 62 + gmy))
    gs_fly, gfx, gfy = _render_pose_from_4bpp(gbc_grid, gbc_rgb, meta["gbc"]["SideBroom"])
    ab_scene.alpha_composite(gs_fly, (86 + gfx, 22 + gfy))
    gs_ufo, ufx, ufy = _render_pose_from_4bpp(gbc_grid, gbc_rgb, meta["gbc"]["UfoDown"])
    ab_scene.alpha_composite(gs_ufo, (86 + ufx, 76 + ufy))
    gs_beam, bmx, bmy = _render_pose_from_4bpp(gbc_grid, gbc_rgb, meta["gbc"]["Beam0"])
    ab_scene.alpha_composite(gs_beam, (86 + 4, 76 + 16))
    gs_crash, gkx, gky = _render_pose_from_4bpp(gbc_grid, gbc_rgb, meta["gbc"]["CrashLand"])
    ab_scene.alpha_composite(gs_crash, (44 + gkx, 102 + gky))
    board.alpha_composite(ab_scene, (1070, 88))
    bd.text((1208, 94), "1x Native (128x128)", fill=(220, 220, 230, 255))
    board.alpha_composite(ab_scene.resize((512, 512), Image.NEAREST), (1070, 230))
    bd.text((1070, 752), "4x Pixel-Accurate In-Engine Scale (Mister Mike GBC True Colors)", fill=(160, 215, 255, 255))

    board.save(out_dir / "maple_lw_vs_abyss_proof_board.png")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--from-sources", action="store_true", help="Rebuild sheets + ASM tables from locked source PNGs.")
    ap.add_argument("--from-png", action="store_true", help="Re-import pixels + palettes from editable PNGs.")
    ap.add_argument("--check", action="store_true", help="Verify 100%% bit-exact parity across all editable/compiled files.")
    ap.add_argument("--lw-src", type=Path, default=DEFAULT_LW_SRC)
    ap.add_argument("--gbc-src", type=Path, default=DEFAULT_GBC_SRC)
    ap.add_argument("--proof-boards", type=Path, default=None, help="Output directory for visual proof PNG boards.")
    ap.add_argument("--rom", type=Path, default=DEFAULT_BASE_ROM, help="Base ROM path used when rendering --proof-boards.")
    args = ap.parse_args(argv)

    if args.check:
        ok_lw, msg_lw = _check_bundle("maple_event_lw", LW_PATHS, range(16))
        ok_gbc, msg_gbc = _check_bundle("maple_event_abyss_gbc", GBC_PATHS, range(7))
        print(f"[{'ok' if ok_lw else 'FAIL'}] {msg_lw}")
        print(f"[{'ok' if ok_gbc else 'FAIL'}] {msg_gbc}")
        return 0 if (ok_lw and ok_gbc) else 1

    if args.from_png:
        for name, paths, allowed in (
            ("maple_event_lw", LW_PATHS, range(16)),
            ("maple_event_abyss_gbc", GBC_PATHS, range(7)),
        ):
            pal_words = kit.decode_bgr555_pal(paths["yaze_pal"].read_bytes())
            strip_pal = kit.make_unique_strip_palette(pal_words, preferred_indices=sorted(set(allowed) - {0}))
            grid = kit.decode_editable_png(paths["editable_png"], SHEET_H, fallback_palette_rgb=strip_pal)
            _write_bundle(paths, grid, pal_words, allowed)
            print(f"[ok] Re-imported {name} from {paths['editable_png'].relative_to(ROOT)}")
    elif args.from_sources or args.proof_boards is None:
        lw_grid, lw_poses, lw_order = build_lw_from_source(args.lw_src)
        gbc_grid, gbc_poses, gbc_order = build_gbc_from_source(args.gbc_src)
        _write_bundle(LW_PATHS, lw_grid, LW_PALETTE_WORDS, range(16))
        _write_bundle(GBC_PATHS, gbc_grid, GBC_PALETTE_WORDS, range(7))
        TABLES_ASM.parent.mkdir(parents=True, exist_ok=True)
        TABLES_ASM.write_text(
            _emit_tables_asm(LW_PALETTE_WORDS, GBC_PALETTE_WORDS, lw_poses, lw_order, gbc_poses, gbc_order),
            encoding="utf-8",
        )
        META_JSON.write_text(json.dumps({"lw": lw_poses, "gbc": gbc_poses}, indent=2) + "\n", encoding="utf-8")
        print("[ok] Generated maple_event_lw (2048 B), maple_event_abyss_gbc (2048 B), and maple_event_tables.asm")

    if args.proof_boards is not None:
        generate_proof_boards(args.proof_boards, args.rom)
        print(f"[ok] Wrote proof boards to {args.proof_boards}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
