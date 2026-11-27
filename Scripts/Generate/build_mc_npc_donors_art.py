#!/usr/bin/env python3
"""Literal 1:1 Minish Cap NPC Donor Exporter & Active Pack 2 Builder.

Extracts 1:1 literal (zero stretching, zero proportion surgery) Minish Cap
NPC sprites from `_MC Style/`, quantizes pixels directly onto Universal
LW SP4 (ROM $1BD272), and emits Yaze-editable 4BPP/PNG/BIN/PAL packs under
`Data/graphics/npcs/` plus manifest entries in `Data/graphics/yaze_editable_manifest.json`:

  - Active runtime Slot-1 Pack 2 (Bank $6B): `wayward_mc_cast` (2,048 B)
      Contains literal 1:1 Talon (Front 19x27 + Side 17x26) + MC Elder
      (Front F0/F1 + Side 16x22..23) + untouched Wave 2 Anju ($06) &
      SweetGranny ($0B) blocks so all 4 coexist coherently on OW $23.
  - 21 individual Yaze-editable MC donor sheets (`128x32` linear 4BPP, 2,048 B):
      mc_talon, mc_elder (active=True),
      mc_woman, mc_donor_01_blonde_woman .. mc_donor_18_staff_elder,
      mc_ingo, mc_carpenters (active=False).
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import math
from pathlib import Path
import sys
from typing import Iterable, Sequence

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
GEN_DIR = Path(__file__).resolve().parent
if str(GEN_DIR) not in sys.path:
    sys.path.insert(0, str(GEN_DIR))

import mc_lw_sp4_style as mc_style  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402

DEFAULT_MC_DIR = (
    Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/SePH Folder/Christmas_Present_2/_MC Style")
    if Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/SePH Folder/Christmas_Present_2/_MC Style").is_dir()
    else Path("/Users/scawful/Zelda/ReferenceLibrary/organized/minish-cap/sprites/seph_mc_style")
)
MANIFEST_PATH = ROOT / "Data/graphics/yaze_editable_manifest.json"
OUT_NPC_DIR = ROOT / "Data/graphics/npcs"

# Distinct opaque LW SP4 indices (excluding duplicate slots 8=trans, 9=white, 13=outline)
LW_SP4_ACTIVE_INDICES = (1, 2, 3, 4, 5, 6, 7, 10, 11, 12, 14, 15)


def _srgb_to_lab(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    def lin(c: int) -> float:
        v = c / 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = lin(rgb[0]), lin(rgb[1]), lin(rgb[2])
    x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047
    y = (0.2126729 * r + 0.7151522 * g + 0.0721750 * b) / 1.00000
    z = (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883

    def f(t: float) -> float:
        return t ** (1.0 / 3.0) if t > 0.008856 else (7.787 * t + 16.0 / 116.0)

    fx, fy, fz = f(x), f(y), f(z)
    return (116.0 * fy - 16.0, 500.0 * (fx - fy), 200.0 * (fy - fz))


LW_SP4_RGB = kit.palette_words_to_rgb(kit.BUILTIN_PALETTES_BGR555["lw_sp4_universal"])
LW_SP4_LAB = {idx: _srgb_to_lab(LW_SP4_RGB[idx]) for idx in LW_SP4_ACTIVE_INDICES}


def quantize_rgb_to_lw_sp4(rgb: tuple[int, int, int]) -> int:
    """Map an opaque GBA/MC RGB pixel cleanly to its nearest LW SP4 index."""
    r, g, b = rgb
    hi, lo = max(r, g, b), min(r, g, b)
    # Preserve dark outlines as exact #292929 (index 5); neutral dark grey < 84 also -> 5.
    if hi < 58 or (hi < 86 and (hi - lo) <= 12):
        return 5
    # Neutral/cool pure whites map crisply to index 1 ($7FFF).
    if lo >= 220 and (hi - lo) <= 18:
        return 1
    # Cool/neutral light grey shading (white beard, chef/bonnet shade) -> index 6 ($7E56).
    if lo >= 120 and hi < 225 and (hi - lo) <= 28:
        return 6

    lab = _srgb_to_lab(rgb)
    # Do not let #292929 outline (index 5) swallow mid-dark colored blues/greens/browns!
    candidates = [idx for idx in LW_SP4_ACTIVE_INDICES if idx != 5]
    # Prevent warm peach skin highlights from collapsing onto white (1) or lavender (6).
    if hi >= 175 and (r - b) >= 22:
        candidates = [c for c in candidates if c in (2, 3, 4, 10, 11, 12, 14, 15)]
    # Prevent warm gold/amber/blonde tones (R > G) from drifting onto sage/forest green (11, 12).
    if r >= g + 8 and (r - b) >= 24:
        candidates = [c for c in candidates if c not in (11, 12)]

    best_idx = 3
    best_dist = float("inf")
    for idx in candidates:
        p_lab = LW_SP4_LAB[idx]
        dl = lab[0] - p_lab[0]
        da = lab[1] - p_lab[1]
        db = lab[2] - p_lab[2]
        # Strong luminance weight preserves brown hair (#B46229) vs bright peach (#F6A46A).
        d = (dl * dl) * 1.45 + (da * da) * 0.90 + (db * db) * 0.90
        if d < best_dist:
            best_dist = d
            best_idx = idx
    return best_idx


def _extract_grid_cell(
    im: Image.Image,
    col: int,
    row: int,
    *,
    cell_w: int = 24,
    cell_h: int = 32,
    strip_rpg_shadow: bool = False,
) -> tuple[kit.Grid, int, int]:
    """Extract tight literal 1:1 indexed crop from a 24x32-grid sheet."""
    rgba = im.convert("RGBA")
    bg = rgba.getpixel((0, 0))
    sub = rgba.crop((col * cell_w, row * cell_h, (col + 1) * cell_w, (row + 1) * cell_h))
    px = sub.load()
    shadow_rgbs = {(24, 24, 24), (23, 23, 23)} if strip_rpg_shadow else set()

    def is_fg(x: int, y: int) -> bool:
        p = px[x, y]
        if p == bg or p[3] == 0:
            return False
        if p[:3] in shadow_rgbs:
            return False
        return True

    xs = [x for y in range(cell_h) for x in range(cell_w) if is_fg(x, y)]
    ys = [y for y in range(cell_h) for x in range(cell_w) if is_fg(x, y)]
    if not xs or not ys:
        raise ValueError(f"Empty grid cell ({row},{col})")
    x0, x1 = min(xs), max(xs) + 1
    y0, y1 = min(ys), max(ys) + 1
    w, h = x1 - x0, y1 - y0
    grid = kit.new_grid(w, h, 0)
    for yy in range(h):
        for xx in range(w):
            if is_fg(x0 + xx, y0 + yy):
                grid[yy][xx] = quantize_rgb_to_lw_sp4(px[x0 + xx, y0 + yy][:3])
    return grid, w, h


def _mc_npc2_bands(im: Image.Image) -> list[tuple[int, int, list[tuple[int, int, int, int]]]]:
    rgba = im.convert("RGBA")
    bg = rgba.getpixel((0, 0))
    px = rgba.load()
    w, h = rgba.size
    bands: list[tuple[int, int]] = []
    in_b = False
    sy = 0
    for y in range(h):
        if any(px[x, y] != bg and px[x, y][3] != 0 for x in range(w)):
            if not in_b:
                in_b = True
                sy = y
        elif in_b:
            in_b = False
            bands.append((sy, y - 1))
    if in_b:
        bands.append((sy, h - 1))

    out: list[tuple[int, int, list[tuple[int, int, int, int]]]] = []
    for y0, y1 in bands:
        segs: list[tuple[int, int, int, int]] = []
        in_s = False
        sx = 0
        for x in range(w):
            if any(px[x, y] != bg and px[x, y][3] != 0 for y in range(y0, y1 + 1)):
                if not in_s:
                    in_s = True
                    sx = x
            elif in_s:
                in_s = False
                ys = [y for y in range(y0, y1 + 1) for xx in range(sx, x) if px[xx, y] != bg and px[xx, y][3] != 0]
                segs.append((sx, min(ys), x, max(ys) + 1))
        if in_s:
            ys = [y for y in range(y0, y1 + 1) for xx in range(sx, w) if px[xx, y] != bg and px[xx, y][3] != 0]
            segs.append((sx, min(ys), w, max(ys) + 1))
        out.append((y0, y1, segs))
    return out


def _extract_band_cell(
    im: Image.Image,
    band_segs: Sequence[tuple[int, int, int, int]],
    cell_idx: int,
    *,
    strip_disk_colors: frozenset[tuple[int, int, int]] = frozenset(),
    strip_bottom_disk_outside_outline: bool = False,
    strip_bot_edge_rows: int = 0,
    strip_edge_colors: frozenset[tuple[int, int, int]] = frozenset(),
) -> tuple[kit.Grid, int, int]:
    rgba = im.convert("RGBA")
    bg = rgba.getpixel((0, 0))
    px = rgba.load()
    x0, y0, x1, y1 = band_segs[cell_idx]
    w, h = x1 - x0, y1 - y0

    # Copy foreground mask, stripping any known flat RPG Maker oval base puddle color
    fg: list[list[tuple[int, int, int] | None]] = [[None] * w for _ in range(h)]
    for yy in range(h):
        for xx in range(w):
            p = px[x0 + xx, y0 + yy]
            if p == bg or p[3] == 0:
                continue
            if p[:3] in strip_disk_colors:
                continue
            fg[yy][xx] = p[:3]

    if strip_bot_edge_rows > 0 and strip_edge_colors:
        min_y = max(0, h - strip_bot_edge_rows)
        for yy in range(min_y, h):
            for xx in range(w):
                if fg[yy][xx] not in strip_edge_colors:
                    continue
                has_l = any(fg[yy][k] is not None and fg[yy][k] not in strip_edge_colors for k in range(0, xx))
                has_r = any(fg[yy][k] is not None and fg[yy][k] not in strip_edge_colors for k in range(xx + 1, w))
                if yy >= h - 2 or not (has_l and has_r):
                    fg[yy][xx] = None

    if strip_bottom_disk_outside_outline:
        # Remove flat green/teal puddle outside the dark outline on the lowest rows (e.g. Band 44 Elder)
        for yy in range(max(0, h - 6), h):
            has_outline = any(fg[yy][xx] is not None and max(fg[yy][xx]) < 58 for xx in range(w))
            for xx in range(w):
                rgb = fg[yy][xx]
                if rgb is not None and rgb == (32, 112, 96) and (yy >= h - 2 or not has_outline):
                    fg[yy][xx] = None
                elif rgb is not None and rgb == (32, 112, 96) and yy >= h - 5:
                    # Only keep if directly inside an outline bracket on this row
                    left_ok = any(fg[yy][k] is not None and max(fg[yy][k]) < 58 for k in range(0, xx))
                    right_ok = any(fg[yy][k] is not None and max(fg[yy][k]) < 58 for k in range(xx + 1, w))
                    if not (left_ok and right_ok):
                        fg[yy][xx] = None

    xs = [xx for yy in range(h) for xx in range(w) if fg[yy][xx] is not None]
    ys = [yy for yy in range(h) for xx in range(w) if fg[yy][xx] is not None]
    tx0, tx1 = min(xs), max(xs) + 1
    ty0, ty1 = min(ys), max(ys) + 1
    tw, th = tx1 - tx0, ty1 - ty0
    grid = kit.new_grid(tw, th, 0)
    for yy in range(th):
        for xx in range(tw):
            rgb = fg[ty0 + yy][tx0 + xx]
            if rgb is not None:
                grid[yy][xx] = quantize_rgb_to_lw_sp4(rgb)
    return grid, tw, th


def _quantize_workman_to_lw_sp4(rgb: tuple[int, int, int]) -> int:
    """Quantize mc_workmen.png pixels cleanly: white mustache, dark charcoal outlines, crisp vests."""
    r, g, b = rgb
    hi, lo = max(r, g, b), min(r, g, b)
    if hi <= 84 or (hi <= 112 and (hi - lo) <= 10):
        return 5
    if lo >= 150 and (hi - lo) <= 12:
        return 1
    return quantize_rgb_to_lw_sp4(rgb)


def _reoutline_outer_brown(grid: kit.Grid) -> kit.Grid:
    """Re-ink 4-connected perimeter dark-brown (3) silhouette pixels to charcoal (5)."""
    h, w = len(grid), len(grid[0])
    out = [row[:] for row in grid]
    for y in range(h):
        for x in range(w):
            if grid[y][x] != 3:
                continue
            touch_bg = any(
                not (0 <= x + dx < w and 0 <= y + dy < h) or grid[y + dy][x + dx] == 0
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))
            )
            if touch_bg:
                out[y][x] = 5
    return out


def _extract_workman_box(im: Image.Image, box: tuple[int, int, int, int]) -> tuple[kit.Grid, int, int]:
    """Extract literal 1:1 carpenter/Mutoh frame from mc_workmen.png stripping floor puddle shadow."""
    rgba = im.convert("RGBA")
    bg = rgba.getpixel((0, 0))
    px = rgba.load()
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    fg: list[list[tuple[int, int, int] | None]] = [[None] * w for _ in range(h)]
    for yy in range(h):
        for xx in range(w):
            p = px[x0 + xx, y0 + yy]
            if p == bg or p[3] == 0 or p[:3] == (64, 136, 112):
                continue
            fg[yy][xx] = p[:3]
    for yy in range(max(0, h - 4), h):
        has_color = any(
            fg[yy][xx] is not None and fg[yy][xx] not in ((32, 32, 32), (72, 40, 24))
            for xx in range(w)
        )
        if not has_color:
            for xx in range(w):
                fg[yy][xx] = None
    xs = [xx for yy in range(h) for xx in range(w) if fg[yy][xx] is not None]
    ys = [yy for yy in range(h) for xx in range(w) if fg[yy][xx] is not None]
    tx0, tx1, ty0, ty1 = min(xs), max(xs) + 1, min(ys), max(ys) + 1
    tw, th = tx1 - tx0, ty1 - ty0
    grid = kit.new_grid(tw, th, 0)
    for yy in range(th):
        for xx in range(tw):
            rgb = fg[ty0 + yy][tx0 + xx]
            if rgb is not None:
                grid[yy][xx] = _quantize_workman_to_lw_sp4(rgb)
    return _reoutline_outer_brown(grid), tw, th


def _blit(dst: kit.Grid, src: kit.Grid, ox: int, oy: int) -> None:
    sh = len(src)
    sw = len(src[0]) if sh else 0
    dh = len(dst)
    dw = len(dst[0]) if dh else 0
    for y in range(sh):
        if not (0 <= oy + y < dh):
            continue
        for x in range(sw):
            if 0 <= ox + x < dw:
                v = src[y][x]
                if v != 0:
                    dst[oy + y][ox + x] = v


@dataclass(frozen=True)
class DonorSpec:
    asset_id: str
    donor_num: int | None
    label: str
    source_file: str
    active: bool
    source_desc: str
    pose_kind: str  # "grid" or "band"
    poses: tuple[tuple[int, ...], ...]
    strip_colors: frozenset[tuple[int, int, int]] = frozenset()
    strip_bot_disk: bool = False
    strip_bot_edge_rows: int = 0
    strip_edge_colors: frozenset[tuple[int, int, int]] = frozenset()


DONOR_SPECS: tuple[DonorSpec, ...] = (
    DonorSpec(
        asset_id="mc_talon",
        donor_num=None,
        label="Talon (Literal 1:1 MC Lon Lon Ranch Owner)",
        source_file="minish_npcs_01.png",
        active=True,
        source_desc="minish_npcs_01.png r0..r3 c0..c2 (19x27 Front, 19x26 Walk, 17x26 Side, 19x27 Back)",
        pose_kind="grid",
        poses=((1, 2), (0, 2), (0, 3), (1, 0)),
    ),
    DonorSpec(
        asset_id="mc_elder",
        donor_num=None,
        label="MC Elder (Literal 1:1 Minish Cap Bald Elder)",
        source_file="minish_npcs_03.png",
        active=True,
        source_desc="minish_npcs_03.png r0..r3 c6..c8 (16x23 Front, 16x22 Step, 16x22 Side, 16x24 Back)",
        pose_kind="grid",
        poses=((7, 2), (6, 2), (6, 3), (7, 0)),
    ),
    DonorSpec(
        asset_id="mc_woman",
        donor_num=None,
        label="MC Woman (Literal 1:1 Minish Cap Townswoman)",
        source_file="minish_npcs_01.png",
        active=False,
        source_desc="minish_npcs_01.png r0..r3 c3..c5 (15x25 Front, 15x24 Step, 16x24 Side, 15x25 Back)",
        pose_kind="grid",
        poses=((4, 2), (3, 2), (3, 3), (4, 0)),
    ),
    DonorSpec(
        asset_id="mc_donor_01_blonde_woman",
        donor_num=1,
        label="#1 Blonde Woman (Literal 1:1 MC Donor)",
        source_file="minish_npcs_01.png",
        active=False,
        source_desc="minish_npcs_01.png r6c0 (15x24 Front, Step, Side, Back)",
        pose_kind="grid",
        poses=((0, 6), (1, 6), (0, 7), (1, 4)),
    ),
    DonorSpec(
        asset_id="mc_donor_02_blonde_bun",
        donor_num=2,
        label="#2 Blonde Bun Woman (Literal 1:1 MC Donor)",
        source_file="minish_npcs_02.png",
        active=False,
        source_desc="minish_npcs_02.png r6c0 (16x26 Front, Step, Side, Back)",
        pose_kind="grid",
        poses=((0, 6), (1, 6), (0, 7), (1, 4)),
    ),
    DonorSpec(
        asset_id="mc_donor_03_red_bonnet",
        donor_num=3,
        label="#3 Red-Bonnet Woman (Literal 1:1 MC Donor)",
        source_file="minish_npcs_02.png",
        active=False,
        source_desc="minish_npcs_02.png r2c6 (17x26 Front, Step, Side, Back)",
        pose_kind="grid",
        poses=((6, 2), (7, 2), (6, 3), (7, 0)),
    ),
    DonorSpec(
        asset_id="mc_donor_04_blue_bonnet",
        donor_num=4,
        label="#4 Blue-Bonnet Woman (Literal 1:1 MC Donor)",
        source_file="minish_npcs_02.png",
        active=False,
        source_desc="minish_npcs_02.png r2c9 (17x26 Front, Step, Side, Back)",
        pose_kind="grid",
        poses=((9, 2), (10, 2), (9, 3), (10, 0)),
    ),
    DonorSpec(
        asset_id="mc_donor_05_milk_blonde",
        donor_num=5,
        label="#5 Milk-Glass Blonde (Literal 1:1 MC Donor)",
        source_file="mc_npc2.png",
        active=False,
        source_desc="mc_npc2.png Band 32 (25x28 Front/Cheers poses)",
        pose_kind="band",
        poses=((32, 0), (32, 1), (32, 2), (32, 3)),
    ),
    DonorSpec(
        asset_id="mc_donor_06_milk_brunette",
        donor_num=6,
        label="#6 Milk-Glass Brunette (Literal 1:1 MC Donor)",
        source_file="mc_npc2.png",
        active=False,
        source_desc="mc_npc2.png Band 33 (26x31 Front/Cheers poses)",
        pose_kind="band",
        poses=((33, 0), (33, 1), (33, 2), (33, 3)),
    ),
    DonorSpec(
        asset_id="mc_donor_07_bonnet_cook",
        donor_num=7,
        label="#7 White-Bonnet Cook (Literal 1:1 MC Donor)",
        source_file="mc_npc2.png",
        active=False,
        source_desc="mc_npc2.png Band 13 (18x26 Front/Bow/Smile poses)",
        pose_kind="band",
        poses=((13, 0), (13, 1), (13, 2), (13, 7)),
    ),
    DonorSpec(
        asset_id="mc_donor_08_waitress",
        donor_num=8,
        label="#8 Waitress / Tavern Lady (Literal 1:1 MC Donor)",
        source_file="mc_npc2.png",
        active=False,
        source_desc="mc_npc2.png Band 25 (20x28 Front/Back poses)",
        pose_kind="band",
        poses=((25, 0), (25, 1), (25, 5), (25, 6)),
    ),
    DonorSpec(
        asset_id="mc_donor_09_blue_skirt_girl",
        donor_num=9,
        label="#9 Blue-Skirt Girl (Literal 1:1 MC Donor)",
        source_file="mc_npc2.png",
        active=False,
        source_desc="mc_npc2.png Band 18 (15x28 Side R/L poses)",
        pose_kind="band",
        poses=((18, 0), (18, 1), (18, 3), (18, 4)),
        strip_colors=frozenset({(120, 88, 88)}),
    ),
    DonorSpec(
        asset_id="mc_donor_10_orange_pigtails",
        donor_num=10,
        label="#10 Orange Pigtails Girl (Literal 1:1 MC Donor)",
        source_file="mc_npc2.png",
        active=False,
        source_desc="mc_npc2.png Band 19 (23x30 Side/Front poses)",
        pose_kind="band",
        poses=((19, 3), (19, 0), (19, 1), (19, 2)),
        strip_colors=frozenset({(32, 112, 96)}),
    ),
    DonorSpec(
        asset_id="mc_donor_11_town_boy",
        donor_num=11,
        label="#11 Town Boy Brown Hair (Literal 1:1 MC Donor)",
        source_file="minish_npcs_01.png",
        active=False,
        source_desc="minish_npcs_01.png r2c9 (18x19 Front, Step, Side, Back)",
        pose_kind="grid",
        poses=((9, 2), (10, 2), (9, 3), (10, 0)),
    ),
    DonorSpec(
        asset_id="mc_donor_12_yellow_kid",
        donor_num=12,
        label="#12 Yellow-Hair Kid (Literal 1:1 MC Donor)",
        source_file="minish_npcs_01.png",
        active=False,
        source_desc="minish_npcs_01.png r6c6 (20x18 Front, Step, Side, Back)",
        pose_kind="grid",
        poses=((6, 6), (7, 6), (6, 7), (7, 4)),
    ),
    DonorSpec(
        asset_id="mc_donor_13_red_bandana",
        donor_num=13,
        label="#13 Red-Bandana Man (Literal 1:1 MC Donor)",
        source_file="minish_npcs_01.png",
        active=False,
        source_desc="minish_npcs_01.png r6c9 (18x28 Front, Step, Side, Back)",
        pose_kind="grid",
        poses=((9, 6), (10, 6), (9, 7), (10, 4)),
    ),
    DonorSpec(
        asset_id="mc_donor_14_yellow_cap",
        donor_num=14,
        label="#14 Yellow-Cap Traveler (Literal 1:1 MC Donor)",
        source_file="minish_npcs_01.png",
        active=False,
        source_desc="minish_npcs_01.png r6c3 (16x30 Front, Step, Side, Back)",
        pose_kind="grid",
        poses=((3, 6), (4, 6), (3, 7), (4, 4)),
    ),
    DonorSpec(
        asset_id="mc_donor_15_glasses_scholar",
        donor_num=15,
        label="#15 Glasses Scholar (Literal 1:1 MC Donor)",
        source_file="mc_npc2.png",
        active=False,
        source_desc="mc_npc2.png Band 12 (16x27 Front, Side L, Side R, Back)",
        pose_kind="band",
        poses=((12, 0), (12, 1), (12, 3), (12, 9)),
        strip_colors=frozenset({(120, 88, 88)}),
    ),
    DonorSpec(
        asset_id="mc_donor_16_cap_merchant",
        donor_num=16,
        label="#16 Red-Cap Merchant (Literal 1:1 MC Donor)",
        source_file="MinishNPCs.png",
        active=False,
        source_desc="MinishNPCs.png r2c3 (16x28 Front, Step, Side, Back)",
        pose_kind="grid",
        poses=((3, 2), (4, 2), (3, 3), (4, 0)),
    ),
    DonorSpec(
        asset_id="mc_donor_17_mc_postman",
        donor_num=17,
        label="#17 MC Postman (Literal 1:1 MC Donor)",
        source_file="minish_npcs_02.png",
        active=False,
        source_desc="minish_npcs_02.png r6c6 (16x27 Front, Step, Side, Back)",
        pose_kind="grid",
        poses=((6, 6), (7, 6), (6, 7), (7, 4)),
    ),
    DonorSpec(
        asset_id="mc_donor_18_staff_elder",
        donor_num=18,
        label="#18 Staff Elder Walking (Literal 1:1 MC Donor)",
        source_file="mc_npc2.png",
        active=False,
        source_desc="mc_npc2.png Band 44 (24x30 Staff Elder poses)",
        pose_kind="band",
        poses=((44, 0), (44, 1), (44, 2), (44, 5)),
        strip_bot_disk=True,
    ),
    DonorSpec(
        asset_id="mc_ingo",
        donor_num=None,
        label="Ingo (Literal 1:1 MC Ranch NPC)",
        source_file="mc_npc2.png",
        active=False,
        source_desc="mc_npc2.png Bands 25-26 (20x26 Front Stand, 20x28 Stride, 18x27 Side, 20x28 Back)",
        pose_kind="band",
        poses=((25, 2), (25, 0), (26, 0), (25, 5)),
        strip_bot_edge_rows=6,
        strip_edge_colors=frozenset({(120, 88, 88), (32, 112, 96)}),
    ),
    DonorSpec(
        asset_id="mc_carpenters",
        donor_num=None,
        label="Minish Cap Carpenters (Literal 1:1 Mutoh + Crew)",
        source_file="mc_workmen.png",
        active=False,
        source_desc="mc_workmen.png Mutoh (20x26, 20x27) + Beam Workman (26x27) & minish_npcs_01.png r6c9 Crew (18x28)",
        pose_kind="mixed",
        poses=(
            ("workmen", 5, 31, 25, 61),
            ("workmen", 53, 32, 73, 63),
            ("workmen", 4, 167, 30, 198),
            ("grid", 9, 6),
        ),
    ),
)

WAYWARD_MC_CAST_BLOCKS: tuple[tuple[str, int, int, int, int, int], ...] = (
    # (name, src_offset, sheet_x, sheet_y, w, h) — 16 x 16x16 blocks matching Slot-1 VRAM $5400-$57FF
    ("talon_front_tl",        0,    0,  0, 16, 16),  # $40
    ("talon_front_tr_side_l", 128,  16,  0, 16, 16),  # $42 (x=16..23 Talon F TR, x=24..31 Talon Side L strip)
    ("talon_side_r",          256,  32,  0, 16, 16),  # $44 (x=32..47 Talon Side body)
    ("elder_f0_top",          384,  48,  0, 16, 16),  # $46 (MC Elder Front F0 top 16x16)
    ("elder_f1_top",          512,  64,  0, 16, 16),  # $48 (MC Elder Front F1 top 16x16)
    ("elder_side_top",        640,  80,  0, 16, 16),  # $4A (MC Elder Side top 16x16)
    ("anju_stand_top",        768,  96,  0, 16, 16),  # $4C (Untouched Anju Stand top)
    ("anju_cheer_top",        896, 112,  0, 16, 16),  # $4E (Untouched Anju Cheer top)
    ("talon_front_bl",       1024,   0, 16, 16, 16),  # $60
    ("talon_front_br_side_l",1152,  16, 16, 16, 16),  # $62 (x=16..23 Talon F BR, x=24..31 Talon Side BL strip)
    ("talon_side_br",        1280,  32, 16, 16, 16),  # $64 (x=32..47 Talon Side bot)
    ("elder_f0_f1_bot",      1408,  48, 16, 16, 16),  # $66/$76 (top=Elder F0 bot, bot=Elder F1 bot)
    ("anju_granny_bot",      1536,  64, 16, 16, 16),  # $68/$78 (Untouched Anju+Granny bots)
    ("granny_top",           1664,  80, 16, 16, 16),  # $6A (Untouched SweetGranny top)
    ("spare_mc_6c",          1792,  96, 16, 16, 16),  # $6C (Spare 16x16)
    ("elder_side_bot_spare", 1920, 112, 16, 16, 16),  # $6E/$7E (top=Elder Side bot, bot=Spare)
)


def _load_source_images(mc_dir: Path) -> tuple[dict[str, Image.Image], list[tuple[int, int, list[tuple[int, int, int, int]]]]]:
    imgs: dict[str, Image.Image] = {}
    for fn in ("minish_npcs_01.png", "minish_npcs_02.png", "minish_npcs_03.png", "MinishNPCs.png", "mc_npc2.png", "mc_workmen.png"):
        p = mc_dir / fn
        if not p.is_file():
            raise FileNotFoundError(f"Missing Minish Cap donor PNG: {p}")
        imgs[fn] = Image.open(p)
    bands = _mc_npc2_bands(imgs["mc_npc2.png"])
    return imgs, bands


def build_donor_sheet_grid(spec: DonorSpec, imgs: dict[str, Image.Image], bands: list) -> kit.Grid:
    """Build 128x32 literal 1:1 indexed sheet (up to 4 poses at x=0,32,64,96)."""
    sheet = kit.new_grid(128, 32, 0)
    im = imgs[spec.source_file]
    strip_grid_shadow = spec.source_file in ("minish_npcs_01.png", "minish_npcs_02.png", "minish_npcs_03.png")
    for slot_idx, pose in enumerate(spec.poses[:4]):
        if spec.pose_kind == "mixed":
            kind = pose[0]
            if kind == "workmen":
                crop, w, h = _extract_workman_box(imgs["mc_workmen.png"], pose[1:])
            elif kind == "grid":
                crop, w, h = _extract_grid_cell(imgs["minish_npcs_01.png"], pose[1], pose[2], strip_rpg_shadow=True)
            else:
                raise ValueError(f"Unknown mixed pose kind {kind!r}")
        elif spec.pose_kind == "grid":
            col, row = pose
            crop, w, h = _extract_grid_cell(im, col, row, strip_rpg_shadow=strip_grid_shadow)
        else:
            band_idx, cell_idx = pose
            crop, w, h = _extract_band_cell(
                im,
                bands[band_idx][2],
                cell_idx,
                strip_disk_colors=spec.strip_colors,
                strip_bottom_disk_outside_outline=spec.strip_bot_disk,
                strip_bot_edge_rows=spec.strip_bot_edge_rows,
                strip_edge_colors=spec.strip_edge_colors,
            )
        if w > 32 or h > 32:
            raise ValueError(f"{spec.asset_id} pose {slot_idx} exceeds 32x32: {w}x{h}")
        crop = mc_style.harmonize_wayward_pose(
            crop,
            enrich_red_hair=(spec.asset_id == "mc_donor_09_blue_skirt_girl"),
            replace_stray_green=(spec.asset_id in ("mc_donor_18_staff_elder", "mc_donor_07_bonnet_cook", "mc_donor_10_orange_pigtails")),
        )
        ox = slot_idx * 32 + (32 - w) // 2
        oy = 32 - h  # Bottom-align cleanly in the 32px Yaze cell
        _blit(sheet, crop, ox, oy)
    return sheet


def build_wayward_mc_cast_grid(
    imgs: dict[str, Image.Image],
    *,
    root: Path = ROOT,
) -> tuple[kit.Grid, bytes]:
    """Build 128x32 Slot-1 Pack 2 (Talon + MC Elder + unified Wave2 Anju/SweetGranny)."""
    wave2_path = root / "Data/graphics/npcs/wayward_wave2.4bpp"
    wave2_raw = wave2_path.read_bytes()
    if len(wave2_raw) != 2048:
        raise ValueError(f"Expected 2048 B wayward_wave2.4bpp, got {len(wave2_raw)}")

    sheet = kit.new_grid(128, 32, 0)

    # 1. Literal 1:1 Talon Front (19x25 tight) at x=0..23, y=0..31 -> centered at x=2, feet at y=30
    talon_f, tfw, tfh = _extract_grid_cell(imgs["minish_npcs_01.png"], 1, 2, strip_rpg_shadow=True)
    _blit(sheet, mc_style.harmonize_wayward_pose(talon_f), (24 - tfw) // 2, 31 - tfh)

    # 2. Literal 1:1 Talon Side (17x24 tight) at x=24..47, y=0..31 -> x=24+3=27..43, feet at y=30
    talon_s, tsw, tsh = _extract_grid_cell(imgs["minish_npcs_01.png"], 0, 3, strip_rpg_shadow=True)
    _blit(sheet, mc_style.harmonize_wayward_pose(talon_s), 24 + (24 - tsw) // 2, 31 - tsh)

    # 3. Literal 1:1 MC Elder Front F0 (16x21 tight) -> top at (48,0), bot 8px at (48,16..23)
    eld_f0, ef0w, ef0h = _extract_grid_cell(imgs["minish_npcs_03.png"], 7, 2, strip_rpg_shadow=True)
    _blit(sheet, mc_style.harmonize_wayward_pose(eld_f0), 48 + (16 - ef0w) // 2, 24 - ef0h)

    # 4. Literal 1:1 MC Elder Front F1 (16x20 tight) -> top 16x16 at (64,0..15), bot 16x8 at (48,24..31)
    eld_f1, ef1w, ef1h = _extract_grid_cell(imgs["minish_npcs_03.png"], 6, 2, strip_rpg_shadow=True)
    eld_f1 = mc_style.harmonize_wayward_pose(eld_f1)
    f1_y0 = 24 - ef1h
    ox1 = 64 + (16 - ef1w) // 2
    for yy in range(ef1h):
        dy = f1_y0 + yy
        for xx in range(ef1w):
            v = eld_f1[yy][xx]
            if v == 0:
                continue
            if dy < 16:
                sheet[dy][ox1 + xx] = v
            else:
                sheet[24 + (dy - 16)][48 + (16 - ef1w) // 2 + xx] = v

    # 5. Literal 1:1 MC Elder Side (16x20 tight) -> top 16x16 at (80,0..15), bot 16x8 at (112,16..23)
    eld_s, esw, esh = _extract_grid_cell(imgs["minish_npcs_03.png"], 6, 3, strip_rpg_shadow=True)
    eld_s = mc_style.harmonize_wayward_pose(eld_s)
    es_y0 = 24 - esh
    oxs = 80 + (16 - esw) // 2
    for yy in range(esh):
        dy = es_y0 + yy
        for xx in range(esw):
            v = eld_s[yy][xx]
            if v == 0:
                continue
            if dy < 16:
                sheet[dy][oxs + xx] = v
            else:
                sheet[16 + (dy - 16)][112 + (16 - esw) // 2 + xx] = v

    # 6. Copy Anju ($06) + SweetGranny ($0B) verbatim from Wave 2 compiled .4bpp!
    wave2_blocks = [
        ("anju_stand_top",  768,  96,  0, 16, 16),
        ("anju_cheer_top",  896, 112,  0, 16, 16),
        ("anju_granny_bot",1536,  64, 16, 16, 16),
        ("granny_top",     1664,  80, 16, 16, 16),
    ]
    w2_specs = [kit.BlockSpec(n, off, sx, sy, w, h, palette="primary") for n, off, sx, sy, w, h in wave2_blocks]
    for blk in w2_specs:
        off = blk.src_offset
        for ty in range(2):
            for tx in range(2):
                tile = kit.decode_tile_4bpp(wave2_raw, off)
                off += kit.TILE_BYTES_4BPP
                for y in range(8):
                    sheet[blk.sheet_y + ty * 8 + y][blk.sheet_x + tx * 8 : blk.sheet_x + tx * 8 + 8] = tile[y]

    blocks = [
        kit.BlockSpec(n, off, sx, sy, w, h, palette="primary")
        for n, off, sx, sy, w, h in WAYWARD_MC_CAST_BLOCKS
    ]
    compiled = kit.sheet_to_compiled_4bpp(sheet, blocks, compiled_bytes=2048, allowed_indices=range(16), strict_gutters=True)
    return sheet, compiled


def _write_yaze_pack(
    *,
    asset_id: str,
    sheet: kit.Grid,
    compiled_4bpp: bytes,
    pal_bytes: bytes,
    pal_words: tuple[int, ...],
    out_dir: Path,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    strip_pal = kit.make_unique_strip_palette(pal_words)
    (out_dir / f"{asset_id}.4bpp").write_bytes(compiled_4bpp)
    (out_dir / f"{asset_id}_yaze_4bpp.bin").write_bytes(kit.encode_yaze_4bpp_sheet(sheet))
    (out_dir / f"{asset_id}_yaze_palette.pal").write_bytes(pal_bytes)
    kit.save_editable_png(sheet, out_dir / f"{asset_id}_editable.png", strip_pal)


def _manifest_entries() -> list[dict]:
    entries: list[dict] = []

    # Active Slot-1 Pack 2 (Bank $6B): wayward_mc_cast
    entries.append({
        "id": "wayward_mc_cast",
        "category": "npcs",
        "active": True,
        "label": "Wayward Village MC Cast Pack 2 (Talon, MC Elder, Anju, SweetGranny)",
        "compiled_4bpp": "Data/graphics/npcs/wayward_mc_cast.4bpp",
        "compiled_extra": [],
        "editable_png": "Data/graphics/npcs/wayward_mc_cast_editable.png",
        "yaze_4bpp_bin": "Data/graphics/npcs/wayward_mc_cast_yaze_4bpp.bin",
        "yaze_pal": "Data/graphics/npcs/wayward_mc_cast_yaze_palette.pal",
        "companion_pals": {},
        "generator_script": "Scripts/Generate/build_mc_npc_donors_art.py",
        "palette_spec": {
            "primary": "lw_sp4_universal",
            "label": "Universal LW SP4 (ROM $1BD272, attr $29 / $69 H-flip)",
            "editable_palette": False,
        },
        "tile_layout": {
            "kind": "block_map",
            "sheet_width": 128,
            "sheet_height": 32,
            "compiled_bytes": 2048,
            "pages": [
                {
                    "offset": 0,
                    "hex": "0x0000",
                    "palette": "primary",
                    "label": "Slot 1 Pack 2 CHR $40-$7F (Bank $6B): Talon + MC Elder + Anju + SweetGranny",
                }
            ],
            "blocks": [
                {
                    "name": name,
                    "src_offset": off,
                    "sheet_x": sx,
                    "sheet_y": sy,
                    "width": w,
                    "height": h,
                    "palette": "primary",
                }
                for name, off, sx, sy, w, h in WAYWARD_MC_CAST_BLOCKS
            ],
        },
        "guardrails": {
            "max_bytes": 2048,
            "allowed_indices": list(range(16)),
            "dma_budget": "2048 B total in 8 NMI stages <= 256 B/f (Bank $6B Slot 1 Pack 2 CHR $40-$7F)",
            "strict_gutters": True,
        },
    })

    # 21 Individual 1:1 Minish Cap Donor Sheets
    for spec in DONOR_SPECS:
        entries.append({
            "id": spec.asset_id,
            "category": "npcs",
            "active": spec.active,
            "label": spec.label,
            "compiled_4bpp": f"Data/graphics/npcs/{spec.asset_id}.4bpp",
            "compiled_extra": [],
            "editable_png": f"Data/graphics/npcs/{spec.asset_id}_editable.png",
            "yaze_4bpp_bin": f"Data/graphics/npcs/{spec.asset_id}_yaze_4bpp.bin",
            "yaze_pal": f"Data/graphics/npcs/{spec.asset_id}_yaze_palette.pal",
            "companion_pals": {},
            "generator_script": "Scripts/Generate/build_mc_npc_donors_art.py",
            "palette_spec": {
                "primary": "lw_sp4_universal",
                "label": "Universal LW SP4 (ROM $1BD272, attr $29 / $69 H-flip)",
                "editable_palette": False,
            },
            "tile_layout": {
                "kind": "linear_4bpp",
                "sheet_width": 128,
                "sheet_height": 32,
                "compiled_bytes": 2048,
                "pages": [
                    {
                        "offset": 0,
                        "hex": "0x0000",
                        "palette": "primary",
                        "label": f"1:1 Literal MC Donor ({spec.source_desc})",
                    }
                ],
            },
            "guardrails": {
                "max_bytes": 2048,
                "allowed_indices": list(range(16)),
                "dma_budget": "2048 B 1-page Yaze-editable 4BPP donor pack",
                "strict_gutters": True,
            },
        })
    return entries


def update_manifest(manifest_path: Path = MANIFEST_PATH) -> int:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    new_entries = _manifest_entries()
    new_ids = {e["id"] for e in new_entries}
    retired_ids = {"mc_carpenter_mutoh", "mc_carpenter_bros"}
    kept = [
        e for e in manifest["assets"]
        if e["id"] not in new_ids and e["id"] not in retired_ids
        and e.get("generator_script") != "Scripts/Generate/build_mc_npc_donors_art.py"
    ]
    manifest["assets"] = kept + new_entries
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return len(new_entries)


def build_all(
    mc_dir: Path = DEFAULT_MC_DIR,
    *,
    root: Path = ROOT,
    out_dir: Path | None = None,
    manifest_path: Path | None = None,
) -> list[str]:
    imgs, bands = _load_source_images(mc_dir)
    target_dir = out_dir or (root / "Data/graphics/npcs")
    pal_words = kit.BUILTIN_PALETTES_BGR555["lw_sp4_universal"]
    pal_bytes = kit.encode_bgr555_pal(pal_words)

    written: list[str] = []

    cast_sheet, cast_4bpp = build_wayward_mc_cast_grid(imgs, root=root)
    _write_yaze_pack(
        asset_id="wayward_mc_cast",
        sheet=cast_sheet,
        compiled_4bpp=cast_4bpp,
        pal_bytes=pal_bytes,
        pal_words=pal_words,
        out_dir=target_dir,
    )
    written.append("wayward_mc_cast")

    for spec in DONOR_SPECS:
        sheet = build_donor_sheet_grid(spec, imgs, bands)
        compiled = kit.encode_yaze_4bpp_sheet(sheet)
        _write_yaze_pack(
            asset_id=spec.asset_id,
            sheet=sheet,
            compiled_4bpp=compiled,
            pal_bytes=pal_bytes,
            pal_words=pal_words,
            out_dir=target_dir,
        )
        written.append(spec.asset_id)

    if manifest_path is not None:
        update_manifest(manifest_path)

    return written


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Export literal 1:1 Minish Cap NPC donor packs & Pack 2")
    ap.add_argument("--mc-dir", type=Path, default=DEFAULT_MC_DIR)
    ap.add_argument("--no-manifest", action="store_true", help="Do not update yaze_editable_manifest.json")
    args = ap.parse_args(argv)

    mf = None if args.no_manifest else MANIFEST_PATH
    ids = build_all(args.mc_dir, root=ROOT, manifest_path=mf)
    print(f"Generated {len(ids)} literal 1:1 Minish Cap donor packs under Data/graphics/npcs/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
