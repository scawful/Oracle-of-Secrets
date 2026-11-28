#!/usr/bin/env python3
"""Generate 4BPP Revealed Princess Zelda Hybrid (ALTTP-MC + WW-MC) with sel-out & royal emerald/crimson trim.

Outputs (aligned onto Universal Light World SP4 palette, forbidden {8, 9, 13} unused):
  - Data/graphics/npcs/zelda_hybrid_4bpp.4bpp (128x128 = 8,192 B = 256 8x8 tiles)
  - Data/graphics/npcs/zelda_hybrid_4bpp_editable.png (128x136 indexed PNG w/ 8px palette strip)
  - Data/graphics/npcs/zelda_hybrid_4bpp_yaze_palette.pal (32 B BGR555)
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import sys
from typing import Sequence

from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import mc_lw_sp4_style as mc_style  # noqa: E402
from yaze_4bpp_kit import (  # noqa: E402
    BUILTIN_PALETTES_BGR555,
    Grid,
    decode_yaze_4bpp_sheet,
    encode_bgr555_pal,
    encode_yaze_4bpp_sheet,
    make_unique_strip_palette,
    new_grid,
    palette_words_to_rgb,
    save_editable_png,
)

MINISH_DIR = Path("/Users/scawful/Zelda/Graphics/Minish")
ALTTP_MC_PNG = (
    MINISH_DIR
    / "Custom _ Edited - The Legend of Zelda Customs - Princess Zelda - Zelda (A Link to the Past, A Minish Cap-Style).png"
)
WW_MC_PNG = (
    MINISH_DIR
    / "Custom _ Edited - The Legend of Zelda Customs - Princess Zelda - Zelda (The Wind Waker, The Minish Cap-Style).png"
)
OUT_NPC_DIR = REPO_ROOT / "Data/graphics/npcs"

LW_SP4_WORDS = list(BUILTIN_PALETTES_BGR555["lw_sp4_universal"])
LW_SP4_RGB = palette_words_to_rgb(LW_SP4_WORDS)
LW_SP4_ALLOWED = (0, 1, 2, 3, 4, 5, 6, 7, 10, 11, 12, 14, 15)
LW_SP4_FORBIDDEN = {8, 9, 13}

ALTTP_MC_EXACT_LUT: dict[tuple[int, int, int], int] = {
    (0, 0, 0): 5,
    (56, 48, 48): 5,
    (75, 60, 50): 5,
    (77, 66, 54): 5,
    (79, 67, 50): 5,
    (88, 88, 88): 5,
    (128, 128, 128): 5,
    (248, 248, 144): 14,
    (248, 232, 40): 14,
    (240, 216, 136): 14,
    (216, 184, 128): 14,
    (200, 160, 72): 15,
    (192, 152, 112): 15,
    (184, 128, 24): 15,
    (152, 112, 104): 3,
    (144, 88, 80): 3,
    (100, 61, 33): 3,
    (97, 57, 33): 3,
    (248, 224, 216): 4,
    (243, 218, 203): 4,
    (240, 193, 169): 4,
    (240, 192, 176): 4,
    (237, 212, 202): 4,
    (209, 146, 118): 3,
    (208, 144, 120): 3,
    (208, 144, 118): 3,
    (153, 99, 78): 3,
    (150, 93, 78): 3,
    (248, 240, 240): 1,
    (216, 224, 240): 1,
    (192, 176, 176): 6,
    (184, 200, 216): 6,
    (34, 153, 234): 7,
    (48, 64, 200): 7,
    (33, 105, 206): 7,
    (24, 48, 144): 7,
}

WW_MC_EXACT_LUT: dict[tuple[int, int, int], int] = {
    (0, 0, 0): 5,
    (37, 31, 31): 5,
    (85, 53, 26): 5,
    (93, 46, 20): 5,
    (246, 246, 0): 14,
    (236, 178, 19): 15,
    (178, 124, 25): 3,
    (246, 132, 197): 6,
    (226, 66, 141): 7,
    (124, 44, 66): 10,  # deep rose/crimson dress pleat -> rich crimson 10
    (246, 236, 236): 1,
    (178, 159, 159): 6,
    (246, 216, 207): 4,
    (236, 178, 159): 4,
    (197, 124, 98): 3,
    (124, 66, 59): 3,
    (246, 31, 44): 2,
    (53, 204, 255): 6,
    (26, 147, 245): 7,
    (31, 44, 187): 7,
    (204, 214, 235): 1,
    (147, 165, 184): 6,
    (93, 120, 128): 7,
    (248, 248, 208): 1,
    (248, 240, 112): 14,
    (248, 224, 88): 14,
    (255, 204, 20): 14,
    (224, 128, 26): 15,
    (216, 168, 48): 15,
    (156, 77, 20): 3,
}

ALTTP_MC_POSES: list[tuple[str, tuple[int, int, int, int], str]] = [
    ("stand_down", (8, 26, 26, 50), "stand_down"),
    ("walk_down_1", (27, 56, 46, 82), "walk_down"),
    ("walk_down_2", (89, 56, 109, 82), "walk_down"),
    ("stand_up", (5, 83, 25, 109), "stand_up"),
    ("walk_up_1", (5, 113, 25, 140), "walk_up"),
    ("stand_side", (6, 149, 24, 174), "stand_side"),
    ("walk_side_1", (26, 182, 46, 209), "walk_side"),
    ("pray_down", (4, 276, 28, 305), "pray_down"),
]

WW_MC_POSES: list[tuple[str, tuple[int, int, int, int], str]] = [
    ("bow_aim_down", (90, 8, 111, 38), "bow_down"),
    ("bow_release_down", (194, 3, 216, 37), "bow_down"),
    ("bow_aim_up", (103, 42, 127, 71), "bow_up"),
    ("bow_release_up", (226, 38, 250, 70), "bow_up"),
    ("bow_aim_side", (57, 73, 83, 102), "bow_side"),
    ("light_bow_side", (249, 213, 282, 243), "light_bow_side"),
    ("collapsed_side", (197, 301, 229, 318), "collapsed"),
]


def _closest_lw_sp4(rgb: tuple[int, int, int], *, allow_indices: Sequence[int] = LW_SP4_ALLOWED) -> int:
    r, g, b = rgb
    best_idx = 5
    best_dist = 10**12
    for idx in allow_indices:
        if idx == 0:
            continue
        pr, pg, pb = LW_SP4_RGB[idx]
        dist = 2 * (r - pr) ** 2 + 4 * (g - pg) ** 2 + 3 * (b - pb) ** 2
        if dist < best_dist:
            best_dist = dist
            best_idx = idx
    return best_idx


def _extract_donor_grid(
    img: Image.Image,
    box: tuple[int, int, int, int],
    *,
    ignore_rgbs: set[tuple[int, int, int]],
    exact_lut: dict[tuple[int, int, int], int],
    preserve_light_aura: bool = False,
) -> Grid:
    sub = img.convert("RGBA").crop(box)
    w, h = sub.size
    px = sub.load()
    raw_grid = new_grid(w, h, 0)
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 128 or (r, g, b) in ignore_rgbs:
                continue
            if (r, g, b) in exact_lut:
                raw_grid[y][x] = exact_lut[(r, g, b)]
            else:
                raw_grid[y][x] = _closest_lw_sp4((r, g, b))

    xs = [x for y in range(h) for x in range(w) if raw_grid[y][x] != 0]
    ys = [y for y in range(h) for x in range(w) if raw_grid[y][x] != 0]
    if not xs or not ys:
        return new_grid(1, 1, 0)
    x0, x1 = min(xs), max(xs) + 1
    y0, y1 = min(ys), max(ys) + 1
    trimmed = [row[x0:x1] for row in raw_grid[y0:y1]]

    # Preserve eyes & Light Bow aura while applying sel-out ONLY on upper head/hair/ears
    # (lower ~56% body/dress/arms/boots keep crisp #292929 charcoal like MC Link & Malon).
    tw, th = len(trimmed[0]), len(trimmed)
    protect = set()
    for y in range(th):
        for x in range(tw):
            if preserve_light_aura and trimmed[y][x] in (1, 14):
                protect.add((x, y))
            # Protect eye pupils/brows & iris/sclera in face band
            if 7 <= y <= 14 and trimmed[y][x] in (5, 7):
                if any(
                    0 <= x + dx < tw and 0 <= y + dy < th and trimmed[y + dy][x + dx] in (1, 4, 6)
                    for dx, dy in ((-1, 0), (1, 0), (0, 1))
                ):
                    protect.add((x, y))

    # Clean face interior highlights: #F8F0F0 on nose bridge / lower cheeks (y=10..13) stays smooth warm peach (4),
    # never stark white (1) or stray dark pixel in the middle of her face.
    if not preserve_light_aura and th >= 22:
        for y in range(9, min(14, th)):
            for x in range(max(0, tw // 2 - 2), min(tw, tw // 2 + 2)):
                if trimmed[y][x] in (1, 6) and y in (10, 11, 12, 13):
                    # Check it's between the eyes (not an eye iris/sclera itself)
                    if not (y == 11 and x in (tw // 2 - 2, tw // 2 + 1)):
                        trimmed[y][x] = 4

    out = mc_style.selective_accent_outline(
        trimmed,
        protect_coords=protect,
        head_fraction=0.44,
        soften_internal_seams=False,
        keep_bottom_charcoal_rows=3,
    )
    return out


def _enforce_front_ear_and_face_symmetry(sprite: Grid) -> Grid:
    """Guarantee strict symmetric ear outlining (warm umber 3) and clean centered face on front poses."""
    h, w = len(sprite), len(sprite[0])
    out = [row[:] for row in sprite]
    # Enforce symmetric ears on head rows (y=5..10, outer x=0..2 and w-3..w-1)
    for y in range(5, min(11, h)):
        for x in (0, 1, 2, w - 3, w - 2, w - 1):
            if 0 <= x < w and out[y][x] == 5:
                # If adjacent to skin (4) or ear shade (3), taper to warm umber (3) symmetrically
                if any(
                    0 <= x + dx < w and 0 <= y + dy < h and out[y + dy][x + dx] in (3, 4)
                    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))
                ):
                    out[y][x] = 3
    # Mirror ear tips symmetrically if 18px front pose
    if w == 18:
        for y in (6, 7, 8, 9):
            if y < h:
                # Left ear x=0..2 vs Right ear x=17..15
                if out[y][0] != 0 or out[y][17] != 0:
                    out[y][0] = 3
                    out[y][17] = 3
                if out[y][1] in (3, 4) or out[y][16] in (3, 4):
                    out[y][1] = 4 if y == 6 else 3
                    out[y][16] = 4 if y == 6 else 3
    return out


def _apply_royal_emerald_crimson_trim(sprite: Grid, kind: str) -> Grid:
    """Add royal emerald-green (11/12) & crimson (2/10) sash, brooch & dress embroidery
    to Princess Zelda Hybrid while keeping crisp #292929 body outlines."""
    h, w = len(sprite), len(sprite[0])
    out = [row[:] for row in sprite]
    cx = w // 2

    if kind in ("stand_down", "walk_down", "pray_down"):
        if kind == "stand_down":
            out = _enforce_front_ear_and_face_symmetry(out)
        # Replace hard dark belt seam at lower torso (h-7..h-6) with royal crimson sash (10/2)
        # centered with an emerald-green royal brooch (11/12)
        sash_y = h - 7 if kind != "pray_down" else h - 9
        if 4 <= sash_y < h - 3:
            for dx in (-3, -2, -1, 0, 1, 2, 3):
                px = cx + dx
                if 0 <= px < w and out[sash_y][px] not in (0, 4):
                    if abs(dx) <= 1:
                        out[sash_y][px] = 12 if dx == 0 else 11
                    else:
                        out[sash_y][px] = 2 if abs(dx) == 2 else 10
            if sash_y + 1 < h - 2:
                for dx in (-2, -1, 0, 1, 2):
                    px = cx + dx
                    if 0 <= px < w and out[sash_y + 1][px] in (5, 6, 7):
                        out[sash_y + 1][px] = 11 if dx == 0 else 10
        # Subtle royal crimson/emerald skirt piping inside dress (leaving outer 5 outline intact)
        hem_y = h - 3
        if 0 <= hem_y < h:
            for x in range(2, w - 2):
                if out[hem_y][x] == 7 and out[hem_y][x + 1] == 6:
                    out[hem_y][x] = 10
                elif out[hem_y][x] == 7 and out[hem_y][x - 1] == 6:
                    out[hem_y][x] = 10
        # Collar chest brooch strictly at chest collar (y=15 for stand/walk, y=16 for pray), NEVER on face!
        collar_y = 15 if kind != "pray_down" else 16
        if 0 <= collar_y < h and out[collar_y][cx] in (1, 5, 6, 7):
            out[collar_y][cx] = 12 if kind == "pray_down" else 2

    elif kind in ("stand_up", "walk_up"):
        # Back hair ribbon & waist sash in crimson (2/10) + emerald center gem (12/11)
        sash_y = h - 7
        if 4 <= sash_y < h - 3:
            for dx in (-3, -2, -1, 0, 1, 2, 3):
                px = cx + dx
                if 0 <= px < w and out[sash_y][px] != 0:
                    if dx == 0:
                        out[sash_y][px] = 12
                    elif abs(dx) == 1:
                        out[sash_y][px] = 11
                    else:
                        out[sash_y][px] = 2 if abs(dx) == 2 else 10
            if sash_y + 1 < h - 2 and out[sash_y + 1][cx] != 0:
                out[sash_y + 1][cx] = 11

    elif kind in ("stand_side", "walk_side"):
        # Side shoulder ribbon & waist sash emerald/crimson accent
        sash_y = h - 7
        if 4 <= sash_y < h - 3:
            for x in range(2, w - 2):
                if out[sash_y][x] in (5, 6, 7):
                    out[sash_y][x] = 12 if x == cx else (2 if abs(x - cx) == 1 else 10)
        if h - 3 >= 0:
            for x in range(2, w - 2):
                if out[h - 3][x] == 7 and (x % 3 == 0):
                    out[h - 3][x] = 11 if (x % 2 == 0) else 10

    elif kind in ("bow_down", "bow_up"):
        # WW-MC bow dress: emerald crest jewel on chest + crimson/emerald sash & skirt accent
        sash_y = h - 10
        if 4 <= sash_y < h - 3:
            for dx in (-2, -1, 0, 1, 2):
                px = cx + dx
                if 0 <= px < w and out[sash_y][px] in (6, 7, 10):
                    out[sash_y][px] = 12 if dx == 0 else (11 if abs(dx) == 1 else 2)
        if kind == "bow_down" and 10 < h:
            # Crimson tiara ruby & emerald collar jewel
            for y in range(6, 12):
                if 0 <= cx < w and out[y][cx] in (6, 7) and y == 10:
                    out[y][cx] = 12

    elif kind in ("bow_side", "light_bow_side"):
        sash_y = h - 9
        if 4 <= sash_y < h - 3:
            for x in range(max(0, cx - 3), min(w, cx + 4)):
                if out[sash_y][x] in (6, 7, 10):
                    out[sash_y][x] = 12 if x == cx else 10

    elif kind == "collapsed":
        for x in range(max(0, cx - 3), min(w, cx + 4)):
            if h > 7 and out[7][x] in (6, 7):
                out[7][x] = 12 if x == cx else 10

    return out


def _compose_arrows_cell(ww_img: Image.Image) -> Grid:
    ignore = {(255, 255, 255), (89, 104, 134), (44, 115, 90)}
    cell = new_grid(32, 32, 0)

    def _blit(sub: Grid, dst_x: int, dst_y: int) -> None:
        for yy, row in enumerate(sub):
            for xx, v in enumerate(row):
                if v != 0 and 0 <= dst_x + xx < 32 and 0 <= dst_y + yy < 32:
                    cell[dst_y + yy][dst_x + xx] = v

    arr_down = _extract_donor_grid(ww_img, (247, 16, 254, 34), ignore_rgbs=ignore, exact_lut=WW_MC_EXACT_LUT)
    arr_up = _extract_donor_grid(ww_img, (285, 51, 292, 69), ignore_rgbs=ignore, exact_lut=WW_MC_EXACT_LUT)
    _blit(arr_down, 1, 0)
    _blit(arr_up, 9, 0)

    l_down = _extract_donor_grid(
        ww_img, (249, 155, 258, 174), ignore_rgbs=ignore, exact_lut=WW_MC_EXACT_LUT, preserve_light_aura=True
    )
    l_up = _extract_donor_grid(
        ww_img, (287, 189, 296, 208), ignore_rgbs=ignore, exact_lut=WW_MC_EXACT_LUT, preserve_light_aura=True
    )
    _blit(l_down, 16, 0)
    _blit(l_up, 24, 0)

    arr_side = _extract_donor_grid(ww_img, (305, 88, 323, 95), ignore_rgbs=ignore, exact_lut=WW_MC_EXACT_LUT)
    l_side = _extract_donor_grid(
        ww_img, (308, 226, 327, 235), ignore_rgbs=ignore, exact_lut=WW_MC_EXACT_LUT, preserve_light_aura=True
    )
    _blit(arr_side, 0, 21)
    _blit(l_side, 16, 20)
    return cell


def _blit_into_cell(sheet: Grid, sprite: Grid, cell_col: int, cell_row: int, *, valign: str = "bottom") -> None:
    cw = ch = 32
    ox = cell_col * cw
    oy = cell_row * ch
    sh, sw = len(sprite), len(sprite[0])
    dx = (cw - sw) // 2
    if valign == "bottom":
        dy = ch - sh - 1 if sh <= ch - 2 else ch - sh
    elif valign == "center":
        dy = (ch - sh) // 2
    else:
        dy = 0
    for y in range(sh):
        for x in range(sw):
            v = sprite[y][x]
            if v != 0:
                sheet[oy + dy + y][ox + dx + x] = v


def build_zelda_hybrid_sheet() -> tuple[Grid, bytes, list[tuple[str, tuple[int, int, int, int]]]]:
    alttp_img = Image.open(ALTTP_MC_PNG)
    ww_img = Image.open(WW_MC_PNG)
    alttp_ignore = {(255, 255, 255), (64, 136, 112)}
    ww_ignore = {(255, 255, 255), (89, 104, 134), (44, 115, 90)}

    sheet = new_grid(128, 128, 0)
    cells_meta: list[tuple[str, tuple[int, int, int, int]]] = []

    for idx, (label, box, kind) in enumerate(ALTTP_MC_POSES):
        sprite = _extract_donor_grid(alttp_img, box, ignore_rgbs=alttp_ignore, exact_lut=ALTTP_MC_EXACT_LUT)
        sprite = _apply_royal_emerald_crimson_trim(sprite, kind)
        col = idx % 4
        row = idx // 4
        _blit_into_cell(sheet, sprite, col, row, valign="bottom")
        cells_meta.append((label, (col * 32, row * 32, 32, 32)))

    for idx, (label, box, kind) in enumerate(WW_MC_POSES):
        sprite = _extract_donor_grid(
            ww_img,
            box,
            ignore_rgbs=ww_ignore,
            exact_lut=WW_MC_EXACT_LUT,
            preserve_light_aura=(kind == "light_bow_side"),
        )
        sprite = _apply_royal_emerald_crimson_trim(sprite, kind)
        grid_idx = 8 + idx
        col = grid_idx % 4
        row = grid_idx // 4
        _blit_into_cell(sheet, sprite, col, row, valign="bottom")
        cells_meta.append((label, (col * 32, row * 32, 32, 32)))

    arrows_cell = _compose_arrows_cell(ww_img)
    _blit_into_cell(sheet, arrows_cell, 3, 3, valign="center")
    cells_meta.append(("arrows_pack", (96, 96, 32, 32)))

    for y, row in enumerate(sheet):
        for x, v in enumerate(row):
            if v in LW_SP4_FORBIDDEN:
                raise ValueError(f"Forbidden LW SP4 index {v} at ({x},{y})")

    raw = encode_yaze_4bpp_sheet(sheet)
    return sheet, raw, cells_meta


def save_zelda_bundle(grid: Grid, raw_4bpp: bytes) -> dict[str, str | int]:
    OUT_NPC_DIR.mkdir(parents=True, exist_ok=True)
    pal_bytes = encode_bgr555_pal(LW_SP4_WORDS)
    strip_pal = make_unique_strip_palette(LW_SP4_WORDS, preferred_indices=LW_SP4_ALLOWED)

    p_4bpp = OUT_NPC_DIR / "zelda_hybrid_4bpp.4bpp"
    p_png = OUT_NPC_DIR / "zelda_hybrid_4bpp_editable.png"
    p_pal = OUT_NPC_DIR / "zelda_hybrid_4bpp_yaze_palette.pal"

    p_4bpp.write_bytes(raw_4bpp)
    save_editable_png(grid, p_png, strip_pal, include_strip=True)
    p_pal.write_bytes(pal_bytes)

    return {
        "4bpp_path": str(p_4bpp),
        "bytes": len(raw_4bpp),
        "sha256": hashlib.sha256(raw_4bpp).hexdigest(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    sheet, raw, _ = build_zelda_hybrid_sheet()
    if not args.check:
        info = save_zelda_bundle(sheet, raw)
        print(f"Wrote {info['4bpp_path']} ({info['bytes']} B, sha256={info['sha256']})")

    assert len(raw) == 8192
    assert decode_yaze_4bpp_sheet(raw, 128) == sheet
    print("Zelda Hybrid 4BPP (sel-out + emerald/crimson trim) check PASS (8192 B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
