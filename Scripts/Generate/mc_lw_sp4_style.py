#!/usr/bin/env python3
"""Shared Unified Minish Cap 4BPP Style Standard on Universal LW SP4.

Provides a single deterministic quantization, eye-pupil preservation, and crisp
1px `#292929` (index 5) ALTTP/MC charcoal silhouette standard for all Minish Cap
NPCs using Universal LW SP4 (`0 B` custom CGRAM DMA):

  0  transparent
  1  #FFFFFF  white highlight (eye sclera, beard/hair highlight, white aprons)
  2  #DE6262  coral red (2-tone red/terracotta highlight)
  3  #B46229  chestnut brown (skin/wood/boot shadow, interior dark warm crease)
  4  #F6A46A  warm peach (skin midtone/highlight)
  5  #292929  crisp charcoal (1px silhouette outline, eyebrows, eye pupils)
  6  #B494FF  sky periwinkle (blue cloak highlight, silver-white hair/beard mid)
  7  #5273CD  royal blue (blue cloak mid/shadow, cool mid-gray shadow)
  10 #CD3118  vivid crimson (2-tone red/terracotta mid & shadow)
  11 #4A9431  forest green (only when allow_greens=True for genuinely green clothes)
  12 #9CD573  meadow green (only when allow_greens=True for genuinely green highlights)
  14 #FFD539  sun gold (gold highlight, buckles, crowns, belts)
  15 #BD8B20  antique ochre (gold/amber midtone, straw hats, wood highlight)

Forbidden redundant LW SP4 indices: {8, 9, 13} (duplicate transparent/white/charcoal).
"""
from __future__ import annotations

from typing import Iterable, Sequence

from PIL import Image

FORBIDDEN_LW_SP4_REDUNDANT = frozenset({8, 9, 13})
FORBIDDEN_LW_SP4_NONGREEN = frozenset({8, 9, 11, 12, 13})

# Warm interior brown/red/blue/ochre/green palette colors that belong as crisp #292929
# charcoal when sitting on an outer silhouette boundary touching transparent index 0.
DEFAULT_REOUTLINE_INDICES = frozenset({3, 7, 10, 15})
WAYWARD_REOUTLINE_INDICES = frozenset({3, 6, 7, 10, 11, 15})


def quant_mc_lw_sp4_pixel(
    r: int,
    g: int,
    b: int,
    *,
    allow_greens: bool = False,
) -> int:
    """Quantize a Capcom GBA/MC RGB pixel onto Universal LW SP4 with unified shading."""
    hi, lo = max(r, g, b), min(r, g, b)

    # 1. Dark outlines, shadows, deep navy cloak edges, dark eyebrows
    if hi <= 78:
        return 5
    if hi <= 98 and (hi - lo) <= 20:
        return 5
    # Deep dark navy cloak edge (e.g. (8, 56, 104))
    if b > r + 30 and b <= 112 and r <= 30:
        return 5
    # Deep dark brown/maroon eyebrows & outlines (e.g. (120, 8, 8)), excluding magenta cloth (b >= 46)
    if r <= 135 and g <= 45 and b <= 45:
        return 5
    if r <= 96 and g <= 40 and b <= 32:
        return 5

    # 2. Whites & cool neutral silvers/grays (eye sclera, Gregal/Gentari beards, aprons)
    if lo >= 195 and (hi - lo) <= 28:
        return 1
    if lo >= 152 and (hi - lo) <= 28:
        return 6
    if lo >= 116 and hi < 155 and (hi - lo) <= 24:
        return 7
    if lo >= 90 and hi < 116 and (hi - lo) <= 22:
        return 5

    # 3. Greens (strictly gated on allow_greens so blue/gray/brown never leaks green)
    if allow_greens and g > r + 15 and g >= b:
        if g >= 150:
            return 12
        if hi >= 86:
            return 11
        return 5

    # 4. Sky blues & royal blues (keep rich royal blue 7; reserve 6 for brightest ice-cyan >= 185)
    if b > r + 24 and b >= g:
        if g >= 185 and b >= 225:
            return 6
        return 7

    # 5. Golds, yellows & warm amber-ochre (3-tone: 14 -> 15 -> 3)
    if r >= 232 and g >= 196 and b <= 140:
        return 14
    if r >= 192 and g >= 148 and b <= 96 and (g - b) >= 65:
        return 15
    if r >= 145 and g >= 105 and b <= 82 and (r - g) <= 55 and (g - b) >= 35:
        return 3

    # 6. 2-tone Reds, terracotta & rose/magenta robes (2 coral highlight vs 10 crimson shadow)
    #   Bright saturated reds (e.g. (232,56,64), (248,144,152), (245,112,123), (206,70,81)) -> 2
    #   Warm terracotta highlights (e.g. (232,96,72), (248,160,144)) -> 2
    #   Darker red/crimson/burgundy midtones & shadows (e.g. (176,16,24), (176,48,32), (163,50,72), (125,37,53)) -> 10
    if r >= 200 and (r - g) >= 85 and (r - b) >= 75:
        return 2
    if r >= 188 and g <= 135 and (r - g) >= 95 and (r - b) >= 80:
        return 2
    if r >= 120 and (r - g) >= 75 and (r - b) >= 60:
        return 10
    if r >= 150 and (r - g) >= 62 and (r - b) >= 62:
        return 2

    # 7. Skin highlights/midtones vs warm brown/tan shading
    if r >= 205 and g >= 150:
        return 4
    return 3


def fix_capcom_eye_pupils(clean_rgba: Image.Image, grid: list[list[int]]) -> None:
    """Force dark crimson-red Capcom eye pupils under dark eyebrows beside skin to charcoal (5)."""
    cw, ch = clean_rgba.size
    for y in range(1, ch):
        for x in range(cw):
            idx = grid[y][x]
            if idx not in (2, 10):
                continue
            r, g, b, a = clean_rgba.getpixel((x, y))
            if a < 128 or not (r <= 184 and g <= 28 and b <= 32):
                continue
            ur, ug, ub, ua = clean_rgba.getpixel((x, y - 1))
            above_dark = ua >= 128 and (max(ur, ug, ub) <= 80 or (ur <= 135 and ug <= 45 and ub <= 45))
            if not above_dark:
                continue
            beside_face = False
            for nx in (x - 1, x + 1):
                if 0 <= nx < cw:
                    nr, ng, nb, na = clean_rgba.getpixel((nx, y))
                    if na >= 128 and nr >= 200 and ng >= 150:
                        beside_face = True
                        break
            if beside_face:
                grid[y][x] = 5


def reoutline_perimeter_charcoal(
    grid: list[list[int]],
    *,
    reink_indices: Iterable[int] = DEFAULT_REOUTLINE_INDICES,
    protect_top_rows: int = 0,
    protect_coords: Iterable[tuple[int, int]] = (),
) -> list[list[int]]:
    """Enforce consistent 1px #292929 (index 5) ALTTP/MC outer outline on perimeter pixels.

    Only re-inks non-zero pixels in `reink_indices` that touch transparency (0)
    or the grid edge via 4-connectivity, preserving white beards/hair (1), pale peach
    faces/hands (4), and gold sparkles (14) unless explicitly requested.
    """
    reink = frozenset(reink_indices)
    protected = frozenset(protect_coords)
    h = len(grid)
    w = len(grid[0]) if h else 0
    out = [row[:] for row in grid]
    for y in range(protect_top_rows, h):
        for x in range(w):
            if (x, y) in protected or grid[y][x] not in reink:
                continue
            touches_bg = any(
                not (0 <= x + dx < w and 0 <= y + dy < h) or grid[y + dy][x + dx] == 0
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))
            )
            if touches_bg:
                out[y][x] = 5
    return out


def harmonize_wayward_pose(
    pose: Sequence[Sequence[int]],
    *,
    enrich_red_hair: bool = False,
    replace_stray_green: bool = False,
    reink_indices: Iterable[int] = WAYWARD_REOUTLINE_INDICES,
) -> list[list[int]]:
    """Apply unified MC outline & optional red-hair / green-cleanup polish to an existing 4BPP pose."""
    h = len(pose)
    w = len(pose[0]) if h else 0
    work = [list(row) for row in pose]

    if replace_stray_green:
        # Remove palette puddle green (11/12) that crept into Elder/neutral robes
        for y in range(h):
            for x in range(w):
                if work[y][x] in (11, 12):
                    # Cool slate-blue shadow fits grey/blue robes cleanly without changing hue
                    work[y][x] = 7

    if enrich_red_hair:
        # Deepen lower/shadowed edge pixels of flat coral hair (2) with crimson (10)
        # where hair borders dark outline/headband/face below or to the right.
        for y in range(h):
            for x in range(w):
                if work[y][x] != 2:
                    continue
                below_dark = (y + 1 < h and work[y + 1][x] in (5, 3, 6, 7))
                above_dark = (y - 1 >= 0 and work[y - 1][x] == 5)
                right_dark = (x + 1 < w and work[y][x + 1] in (5, 3))
                if (below_dark or right_dark) and not above_dark:
                    work[y][x] = 10

    return reoutline_perimeter_charcoal(work, reink_indices=reink_indices)


# Material-aware hue-shifted dark accents for artistic selective outlining (`sel-out`)
# on Universal LW SP4 (`0..15`, forbidden {8, 9, 13} unused).
_SELOUT_MATERIAL_ACCENT: dict[int, int] = {
    1: 6,    # crisp white cloth/lace -> cool periwinkle-silver accent
    6: 7,    # periwinkle/silver -> royal indigo accent
    7: 7,    # royal blue -> deep indigo accent
    4: 3,    # warm peach skin/ears/fingers -> warm umber skin shade
    3: 3,    # warm umber -> keep warm umber
    14: 15,  # sun gold / blonde hair -> antique gold shade
    15: 3,   # antique gold / dark hair -> warm umber hair accent
    2: 10,   # coral red -> deep crimson accent (like Malon's hair)
    10: 10,  # deep crimson -> keep deep crimson
    11: 11,  # forest green -> keep deep green
    12: 11,  # meadow green -> deep forest green accent
}


def selective_accent_outline(
    grid: Sequence[Sequence[int]],
    *,
    protect_coords: Iterable[tuple[int, int]] = (),
    protect_indices: Iterable[int] = (),
    head_fraction: float = 0.44,
    soften_internal_seams: bool = False,
    keep_bottom_charcoal_rows: int = 3,
) -> list[list[int]]:
    """Apply artistic material-aware selective outlining (`sel-out`) on Universal LW SP4.

    Matches MC Link & Wayward Malon: keeps `#292929` (5) consistent around the body,
    torso sides, sleeves, tunic/skirt, and boots (lower ~56% of the sprite) while
    tapering outlines selectively onto darker material tones (`15/3` for blonde/skin/ears,
    `10` for red hair/bandanas, `6/7` for white/blue cowls, `11` for green caps) ONLY
    toward the upper head, hair, ears, and hat. Never modifies facial interiors.
    """
    h = len(grid)
    w = len(grid[0]) if h else 0
    if h == 0 or w == 0:
        return []

    protected = frozenset(protect_coords)
    keep_idx = frozenset(protect_indices)
    out = [list(row) for row in grid]

    ys = [y for y in range(h) for x in range(w) if grid[y][x] != 0]
    if not ys:
        return out
    y_min, y_max = min(ys), max(ys)
    span = y_max - y_min + 1
    head_cutoff = y_min + max(3, int(round(span * head_fraction)))
    foot_cutoff = max(head_cutoff, y_max - keep_bottom_charcoal_rows)

    def _inward_material(x: int, y: int) -> int | None:
        for dx, dy in ((0, 1), (1, 0), (-1, 0), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h:
                v = grid[ny][nx]
                if v not in (0, 5) and v in _SELOUT_MATERIAL_ACCENT:
                    return v
        return None

    for y in range(h):
        for x in range(w):
            v = grid[y][x]
            if v == 0 or (x, y) in protected or v in keep_idx:
                continue

            up_bg = (y == 0 or grid[y - 1][x] == 0)
            down_bg = (y == h - 1 or grid[y + 1][x] == 0)
            left_bg = (x == 0 or grid[y][x - 1] == 0)
            right_bg = (x == w - 1 or grid[y][x + 1] == 0)
            touches_bg = up_bg or down_bg or left_bg or right_bg

            if not touches_bg:
                # Never alter facial interiors; optionally soften non-head belt/seam lines only
                if soften_internal_seams and v == 5 and head_cutoff < y < foot_cutoff:
                    mat = _inward_material(x, y)
                    if mat is not None:
                        out[y][x] = _SELOUT_MATERIAL_ACCENT[mat]
                continue

            # Lower ~56% (body, torso, sleeves, tunic/skirt, boots): ALWAYS keep crisp #292929 (5)
            if y > head_cutoff:
                if v in (3, 6, 7, 10, 11, 15):
                    out[y][x] = 5
                continue

            # Upper head / hair / ears / hat (y <= head_cutoff):
            # Keep #292929 on pure chin/jaw underside unless skin ear, and soften top/side edges
            mat = _inward_material(x, y)
            if v == 5 and mat is not None:
                if up_bg or (not down_bg) or mat in (4, 14, 15, 2, 10, 11, 12):
                    out[y][x] = _SELOUT_MATERIAL_ACCENT[mat]
            elif v in (3, 7, 10, 15) and mat == 4 and (up_bg or left_bg or right_bg):
                # Warm dark skin/umber around ears rather than harsh charcoal
                out[y][x] = 3

    return out
