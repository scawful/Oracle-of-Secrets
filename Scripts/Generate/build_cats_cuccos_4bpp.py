#!/usr/bin/env python3
"""Generate 4BPP Village Cats & Cuccos sheets from Minish Cap donors onto LW SP4.

Outputs:
  1. Data/graphics/npcs/village_cats_4bpp.{4bpp,_editable.png,_yaze_palette.pal}
     - 128x128 (8,192 B = 256 8x8 tiles, 4x4 grid of 32x32 cells)
     - 4 coat rows (Grey Tabby, White Emerald-Eyes, Brown Tabby, Orange Ginger)
     - 4 animation columns per coat (Walk 1, Walk 2, Sit Profile, Sleep Curled)
  2. Data/graphics/npcs/village_cuccos_4bpp.{4bpp,_editable.png,_yaze_palette.pal}
     - 128x32 (2,048 B = 64 8x8 tiles, 8x2 grid of 16x16 cells)
     - Row 0: White Cucco (Idle, Peck, Flap 1, Flap 2, Alert Side), Gold Cucco (Idle, Alert),
              Baby Chicks (Idle + Hop pair)
     - Row 1: Yellow Cucco (Idle, Peck, Flap 1, Flap 2), Red Cucco Idle, Brown Cucco Idle,
              Baby Chicks (Chirp 1 + Chirp 2 pair), Feathers & Spark Pack

Usage:
  python3 Scripts/Generate/build_cats_cuccos_4bpp.py
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from collections import deque
from pathlib import Path
from typing import Sequence

from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from yaze_4bpp_kit import (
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
CATS_GIF = (
    MINISH_DIR
    / "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Non-Playable Characters - Cats.gif"
)
CUCCOS_PNG = (
    MINISH_DIR
    / "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Non-Playable Characters - Cuccos.png"
)

OUT_NPC_DIR = REPO_ROOT / "Data/graphics/npcs"
DEFAULT_PROOF_PATH = Path(
    "/Users/scawful/.gemini/antigravity/brain/59fa44d7-c7e9-4216-b0c5-9723deaa62c2/media/cats_cuccos_4bpp_preview.png"
)

LW_SP4_WORDS = list(BUILTIN_PALETTES_BGR555["lw_sp4_universal"])
LW_SP4_RGB = palette_words_to_rgb(LW_SP4_WORDS)
LW_SP4_ALLOWED = (0, 1, 2, 3, 4, 5, 6, 7, 10, 11, 12, 14, 15)
LW_SP4_FORBIDDEN = {8, 9, 13}

CAT_BG = {(48, 167, 24)}
CUCCO_BG = {(255, 255, 255)}

# Coat-specific RGB -> LW SP4 LUTs for Minish Cap Cats
CAT_COAT_LUTS: dict[str, dict[tuple[int, int, int], int]] = {
    "grey": {
        (0, 0, 0): 5,
        (81, 97, 105): 5,
        (247, 247, 247): 1,
        (248, 240, 224): 1,
        (161, 176, 192): 6,
        (159, 175, 191): 6,
        (114, 138, 146): 7,
        (112, 134, 142): 7,
        (110, 134, 142): 7,
        (25, 49, 146): 7,
        (0, 0, 153): 7,
    },
    "white": {
        (0, 0, 0): 5,
        (247, 247, 247): 1,
        (224, 208, 248): 6,
        (144, 128, 176): 7,
        (144, 224, 120): 12,
        (56, 136, 32): 11,
        (160, 40, 24): 2,
        (112, 24, 16): 10,
    },
    "brown": {
        (0, 0, 0): 5,
        (33, 33, 33): 5,
        (247, 247, 247): 1,
        (209, 170, 146): 4,
        (206, 166, 144): 4,
        (162, 122, 98): 3,
        (160, 122, 97): 3,
        (159, 119, 96): 3,
        (158, 118, 94): 3,
        (114, 74, 50): 5,
        (110, 71, 48): 5,
        (105, 73, 9): 5,
        (0, 0, 153): 7,
        (25, 49, 146): 7,
    },
    "orange": {
        (0, 0, 0): 5,
        (247, 247, 247): 1,
        (224, 145, 41): 14,
        (222, 142, 40): 14,
        (170, 98, 32): 15,
        (166, 96, 32): 15,
        (106, 74, 40): 3,
        (102, 72, 40): 3,
        (0, 0, 153): 7,
        (25, 49, 146): 7,
    },
}

CAT_POSES: list[tuple[str, str, list[tuple[str, tuple[int, int, int, int]]]]] = [
    (
        "grey",
        "Grey Tabby",
        [
            ("Walk 1", (21, 0, 50, 18)),
            ("Walk 2", (78, 0, 108, 18)),
            ("Sit", (33, 20, 53, 41)),
            ("Sleep", (249, 18, 272, 34)),
        ],
    ),
    (
        "white",
        "White Green-Eye",
        [
            ("Walk 1", (21, 69, 50, 88)),
            ("Walk 2", (78, 69, 108, 88)),
            ("Sit", (33, 90, 53, 111)),
            ("Sleep", (191, 94, 214, 110)),
        ],
    ),
    (
        "brown",
        "Brown Tabby",
        [
            ("Walk 1", (21, 140, 50, 160)),
            ("Walk 2", (78, 140, 108, 160)),
            ("Sit", (33, 162, 53, 183)),
            ("Sleep", (191, 165, 214, 181)),
        ],
    ),
    (
        "orange",
        "Orange Ginger",
        [
            ("Walk 1", (21, 189, 50, 208)),
            ("Walk 2", (78, 189, 108, 208)),
            ("Sit", (33, 209, 53, 230)),
            ("Sleep", (191, 214, 214, 230)),
        ],
    ),
]

# Minish Cap Cucco RGB -> LW SP4 LUT (shared across White, Gold, Yellow, Red/Brown, Chicks)
CUCCO_EXACT_LUT: dict[tuple[int, int, int], int] = {
    # Crisp outlines
    (0, 0, 0): 5,
    (48, 40, 56): 5,
    (56, 0, 0): 5,
    (64, 0, 0): 5,
    (72, 8, 0): 5,
    (80, 16, 16): 5,
    (96, 8, 0): 5,
    (104, 0, 0): 5,
    # White Cucco feathers & shadows
    (248, 248, 248): 1,
    (232, 216, 216): 1,
    (192, 176, 176): 6,
    (152, 136, 136): 7,
    (112, 96, 96): 7,
    (120, 152, 168): 6,
    # Crimson comb / wattle
    (248, 80, 16): 2,
    (248, 56, 0): 2,
    (248, 104, 32): 2,
    (240, 56, 0): 2,
    (232, 56, 0): 2,
    (224, 56, 0): 2,
    (208, 64, 32): 2,
    (208, 56, 0): 10,
    (200, 80, 16): 10,
    (160, 40, 24): 10,
    (160, 48, 0): 10,
    (160, 32, 0): 10,
    (152, 40, 0): 10,
    (144, 32, 0): 10,
    (128, 32, 0): 10,
    (120, 8, 0): 10,
    (112, 24, 16): 10,
    (112, 24, 0): 10,
    # Beaks, Golden Cucco, Yellow Cucco, Chicks, Feet
    (248, 248, 144): 1,
    (248, 248, 96): 14,
    (248, 248, 0): 14,
    (248, 232, 40): 14,
    (248, 224, 56): 14,
    (248, 224, 0): 14,
    (248, 208, 0): 14,
    (248, 184, 56): 15,
    (248, 184, 40): 15,
    (248, 168, 64): 15,
    (248, 144, 16): 15,
    (248, 136, 16): 15,
    (232, 184, 32): 15,
    (232, 112, 0): 15,
    (216, 144, 40): 15,
    (208, 200, 0): 15,
    (208, 104, 0): 3,
    (200, 144, 0): 15,
    (200, 88, 0): 3,
    (184, 128, 24): 3,
    (184, 88, 0): 3,
    (160, 120, 64): 3,
    (152, 72, 0): 3,
    (120, 80, 0): 3,
    (112, 72, 16): 3,
}


def _closest_lw_sp4(rgb: tuple[int, int, int]) -> int:
    r, g, b = rgb
    best_idx = 5
    best_dist = 10**12
    for idx in LW_SP4_ALLOWED:
        if idx == 0:
            continue
        pr, pg, pb = LW_SP4_RGB[idx]
        dist = 2 * (r - pr) ** 2 + 4 * (g - pg) ** 2 + 3 * (b - pb) ** 2
        if dist < best_dist:
            best_dist = dist
            best_idx = idx
    return best_idx


def _drop_small_components(grid: Grid, *, min_area: int = 12) -> Grid:
    h, w = len(grid), len(grid[0])
    seen = [[False] * w for _ in range(h)]
    keep = new_grid(w, h, 0)
    for y in range(h):
        for x in range(w):
            if grid[y][x] != 0 and not seen[y][x]:
                comp: list[tuple[int, int]] = []
                q = deque([(x, y)])
                seen[y][x] = True
                while q:
                    cx, cy = q.popleft()
                    comp.append((cx, cy))
                    for dx in (-1, 0, 1):
                        for dy in (-1, 0, 1):
                            nx, ny = cx + dx, cy + dy
                            if 0 <= nx < w and 0 <= ny < h and grid[ny][nx] != 0 and not seen[ny][nx]:
                                seen[ny][nx] = True
                                q.append((nx, ny))
                if len(comp) >= min_area:
                    for cx, cy in comp:
                        keep[cy][cx] = grid[cy][cx]
    return keep


def _extract_grid(
    img: Image.Image,
    box: tuple[int, int, int, int],
    *,
    ignore_rgbs: set[tuple[int, int, int]],
    lut: dict[tuple[int, int, int], int],
    force_charcoal_perimeter: bool = True,
    min_component_area: int = 12,
) -> Grid:
    sub = img.convert("RGBA").crop(box)
    w, h = sub.size
    px = sub.load()
    raw = new_grid(w, h, 0)
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 128 or (r, g, b) in ignore_rgbs:
                continue
            raw[y][x] = lut.get((r, g, b)) or _closest_lw_sp4((r, g, b))

    if min_component_area > 1:
        raw = _drop_small_components(raw, min_area=min_component_area)

    xs = [x for y in range(h) for x in range(w) if raw[y][x] != 0]
    ys = [y for y in range(h) for x in range(w) if raw[y][x] != 0]
    if not xs or not ys:
        return new_grid(1, 1, 0)
    trimmed = [row[min(xs) : max(xs) + 1] for row in raw[min(ys) : max(ys) + 1]]
    if not force_charcoal_perimeter:
        return trimmed
    th, tw = len(trimmed), len(trimmed[0])
    out = [row[:] for row in trimmed]
    for y in range(th):
        for x in range(tw):
            if trimmed[y][x] in (0, 1, 14):
                continue
            touches_bg = any(
                nx < 0 or ny < 0 or nx >= tw or ny >= th or trimmed[ny][nx] == 0
                for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
            )
            if touches_bg:
                out[y][x] = 5
    return out


def _blit_centered(sheet: Grid, sprite: Grid, cx: int, cy: int, cw: int, ch: int, *, valign: str = "bottom") -> None:
    ox, oy = cx * cw, cy * ch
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
            if v != 0 and 0 <= ox + dx + x < len(sheet[0]) and 0 <= oy + dy + y < len(sheet):
                sheet[oy + dy + y][ox + dx + x] = v


def build_cats_sheet() -> tuple[Grid, bytes]:
    cats_img = Image.open(CATS_GIF)
    sheet = new_grid(128, 128, 0)
    for row_idx, (coat_key, _title, poses) in enumerate(CAT_POSES):
        lut = CAT_COAT_LUTS[coat_key]
        for col_idx, (_pose_name, box) in enumerate(poses):
            sprite = _extract_grid(cats_img, box, ignore_rgbs=CAT_BG, lut=lut, force_charcoal_perimeter=True)
            _blit_centered(sheet, sprite, col_idx, row_idx, 32, 32, valign="bottom")
    raw = encode_yaze_4bpp_sheet(sheet)
    return sheet, raw


def build_cuccos_sheet() -> tuple[Grid, bytes]:
    c_img = Image.open(CUCCOS_PNG)
    sheet = new_grid(128, 32, 0)
    chick_ignore = CUCCO_BG | {(120, 88, 88)}

    # Row 0 (8x 16x16): White + Gold Cucco + Chicks Idle/Hop
    row0_crops = [
        (0, (5, 5, 21, 23), CUCCO_BG),      # $00 White Idle
        (1, (3, 24, 19, 41), CUCCO_BG),     # $02 White Peck
        (2, (57, 6, 75, 24), CUCCO_BG),     # $04 White Flap 1
        (3, (85, 6, 103, 24), CUCCO_BG),    # $06 White Flap 2
        (4, (59, 26, 77, 44), CUCCO_BG),    # $08 White Alert Side
        (5, (105, 4, 121, 22), CUCCO_BG),   # $0A Gold Idle
        (6, (120, 4, 136, 22), CUCCO_BG),   # $0C Gold Alert
    ]
    for col, box, bg in row0_crops:
        sp = _extract_grid(c_img, box, ignore_rgbs=bg, lut=CUCCO_EXACT_LUT, force_charcoal_perimeter=True)
        _blit_centered(sheet, sp, col, 0, 16, 16, valign="bottom")

    # $0E: Baby Chick pair (left 8x16 + right 8x16 inside block 7)
    chick_idle = _extract_grid(c_img, (55, 85, 65, 96), ignore_rgbs=chick_ignore, lut=CUCCO_EXACT_LUT)
    chick_hop = _extract_grid(c_img, (90, 82, 100, 96), ignore_rgbs=chick_ignore, lut=CUCCO_EXACT_LUT)
    _blit_centered(sheet, chick_idle, 14, 0, 8, 16, valign="bottom")
    _blit_centered(sheet, chick_hop, 15, 0, 8, 16, valign="bottom")

    # Row 1 (8x 16x16): Yellow, Red, Brown Cuccos + Chick Chirp pair + Feathers
    row1_crops = [
        (0, (7, 45, 23, 63), CUCCO_BG),     # $20 Yellow Idle
        (1, (4, 63, 20, 80), CUCCO_BG),     # $22 Yellow Peck
        (2, (59, 46, 77, 64), CUCCO_BG),    # $24 Yellow Flap 1
        (3, (86, 46, 104, 64), CUCCO_BG),   # $26 Yellow Flap 2
        (4, (107, 46, 123, 64), CUCCO_BG),  # $28 Red Rooster Idle
        (5, (108, 64, 124, 82), CUCCO_BG),  # $2A Brown Hen Idle
    ]
    for col, box, bg in row1_crops:
        sp = _extract_grid(c_img, box, ignore_rgbs=bg, lut=CUCCO_EXACT_LUT, force_charcoal_perimeter=True)
        _blit_centered(sheet, sp, col, 1, 16, 16, valign="bottom")

    # $2C: Baby Chicks Chirp Pair
    chick_c1 = _extract_grid(c_img, (66, 98, 76, 111), ignore_rgbs=chick_ignore, lut=CUCCO_EXACT_LUT)
    chick_c2 = _extract_grid(c_img, (78, 99, 88, 111), ignore_rgbs=chick_ignore, lut=CUCCO_EXACT_LUT)
    _blit_centered(sheet, chick_c1, 12, 1, 8, 16, valign="bottom")
    _blit_centered(sheet, chick_c2, 13, 1, 8, 16, valign="bottom")

    # $2E: Feathers & Chick Alert Pack (four 8x8 quadrants inside x=112..127, y=16..31)
    f_white = _extract_grid(c_img, (16, 83, 26, 92), ignore_rgbs=CUCCO_BG, lut=CUCCO_EXACT_LUT, force_charcoal_perimeter=False, min_component_area=1)
    f_small = _extract_grid(c_img, (47, 94, 56, 100), ignore_rgbs=CUCCO_BG, lut=CUCCO_EXACT_LUT, force_charcoal_perimeter=False, min_component_area=1)
    f_chick_head = _extract_grid(c_img, (34, 83, 44, 92), ignore_rgbs=CUCCO_BG, lut=CUCCO_EXACT_LUT, force_charcoal_perimeter=False, min_component_area=1)
    f_gold_down = _extract_grid(c_img, (17, 116, 26, 122), ignore_rgbs=CUCCO_BG, lut=CUCCO_EXACT_LUT, force_charcoal_perimeter=False, min_component_area=1)
    _blit_centered(sheet, f_white, 14, 2, 8, 8, valign="center")
    _blit_centered(sheet, f_chick_head, 15, 2, 8, 8, valign="center")
    _blit_centered(sheet, f_small, 14, 3, 8, 8, valign="center")
    _blit_centered(sheet, f_gold_down, 15, 3, 8, 8, valign="center")

    raw = encode_yaze_4bpp_sheet(sheet)
    return sheet, raw


def _save_bundle(stem: str, grid: Grid, raw_4bpp: bytes) -> dict[str, str | int]:
    OUT_NPC_DIR.mkdir(parents=True, exist_ok=True)
    pal_bytes = encode_bgr555_pal(LW_SP4_WORDS)
    strip_pal = make_unique_strip_palette(LW_SP4_WORDS, preferred_indices=LW_SP4_ALLOWED)

    p_4bpp = OUT_NPC_DIR / f"{stem}.4bpp"
    p_png = OUT_NPC_DIR / f"{stem}_editable.png"
    p_pal = OUT_NPC_DIR / f"{stem}_yaze_palette.pal"

    p_4bpp.write_bytes(raw_4bpp)
    save_editable_png(grid, p_png, strip_pal, include_strip=True)
    p_pal.write_bytes(pal_bytes)

    return {
        "stem": stem,
        "4bpp_path": str(p_4bpp),
        "bytes": len(raw_4bpp),
        "sha256": hashlib.sha256(raw_4bpp).hexdigest(),
    }


def _grid_to_rgba(grid: Grid, *, scale: int = 1) -> Image.Image:
    h, w = len(grid), len(grid[0])
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = im.load()
    for y in range(h):
        for x in range(w):
            v = grid[y][x]
            if v != 0:
                r, g, b = LW_SP4_RGB[v]
                px[x, y] = (r, g, b, 255)
    if scale > 1:
        im = im.resize((w * scale, h * scale), Image.Resampling.NEAREST)
    return im


def _donor_crop_rgba(img: Image.Image, box: tuple[int, int, int, int], ignore: set[tuple[int, int, int]], scale: int = 3) -> Image.Image:
    sub = img.convert("RGBA").crop(box)
    px = sub.load()
    for y in range(sub.height):
        for x in range(sub.width):
            r, g, b, a = px[x, y]
            if a < 128 or (r, g, b) in ignore:
                px[x, y] = (0, 0, 0, 0)
    return sub.resize((sub.width * scale, sub.height * scale), Image.Resampling.NEAREST)


def build_proof_board(cats_grid: Grid, cuccos_grid: Grid, out_path: Path) -> None:
    cats_img = Image.open(CATS_GIF)
    cuccos_img = Image.open(CUCCOS_PNG)

    canvas = Image.new("RGBA", (1240, 1080), (20, 24, 34, 255))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()

    def _title(x: int, y: int, txt: str, col: tuple[int, int, int] = (238, 242, 250)) -> None:
        draw.text((x, y), txt, fill=col, font=font)

    def _box(x0: int, y0: int, x1: int, y1: int, fill=(28, 34, 48, 255), outline=(64, 76, 102, 255)) -> None:
        draw.rectangle([x0, y0, x1, y1], fill=fill, outline=outline, width=1)

    _title(20, 14, "VILLAGE CATS & CUCCOS 4BPP (MINISH CAP DONORS) - LW SP4 PROOF BOARD", (255, 224, 120))
    _title(20, 32, "village_cats_4bpp.4bpp (8,192 B, 4 coats x 4 anims) + village_cuccos_4bpp.4bpp (2,048 B, 4 colors + chicks + feathers)", (180, 196, 220))

    # Swatch bar
    _box(20, 52, 1220, 96)
    _title(32, 60, "LW SP4 PAL:", (200, 210, 230))
    sx = 120
    for idx in range(16):
        r, g, b = LW_SP4_RGB[idx]
        is_forb = idx in LW_SP4_FORBIDDEN
        draw.rectangle([sx, 58, sx + 56, 80], fill=(r, g, b, 255), outline=(220, 90, 90) if is_forb else (120, 130, 150))
        lbl = f"{idx:X}{'*' if is_forb else ''}"
        tcol = (240, 240, 240) if (r + g + b) < 380 else (20, 20, 20)
        draw.text((sx + 6, 63), lbl, fill=tcol, font=font)
        draw.text((sx + 4, 83), f"#{r:02X}{g:02X}{b:02X}", fill=(140, 150, 170) if not is_forb else (210, 110, 110), font=font)
        sx += 68

    # Section 1: Village Cats
    _box(20, 108, 1220, 586)
    _title(32, 118, "1. VILLAGE CATS (Cats.gif -> village_cats_4bpp.4bpp) - DONOR vs 4BPP + OVERWORLD CHECK", (140, 210, 255))

    _title(36, 142, "FULL SHEET: 128x128 = 8,192 B (2x)", (215, 225, 240))
    draw.rectangle([36, 160, 36 + 256, 160 + 256], fill=(38, 46, 62, 255), outline=(90, 110, 140, 255))
    canvas.paste(_grid_to_rgba(cats_grid, scale=2), (36, 160), _grid_to_rgba(cats_grid, scale=2))
    for g in range(1, 4):
        draw.line([(36 + g * 64, 160), (36 + g * 64, 160 + 256)], fill=(70, 88, 118, 180))
        draw.line([(36, 160 + g * 64), (36 + 256, 160 + g * 64)], fill=(70, 88, 118, 180))

    # Coat row-by-row comparison + grass scene
    for row_idx, (_key, coat_title, poses) in enumerate(CAT_POSES):
        ry = 152 + row_idx * 106
        _title(320, ry, coat_title.upper(), (255, 225, 140))
        # Donor Walk1 + Sit vs 4BPP 4 frames on grass
        draw.rectangle([320, ry + 16, 1200, ry + 100], fill=(72, 136, 52, 255), outline=(45, 58, 72, 255))
        draw.text((330, ry + 20), "DONOR:", fill=(220, 240, 220), font=font)
        d_walk = _donor_crop_rgba(cats_img, poses[0][1], CAT_BG, scale=2)
        d_sit = _donor_crop_rgba(cats_img, poses[2][1], CAT_BG, scale=2)
        canvas.paste(d_walk, (382, ry + 32), d_walk)
        canvas.paste(d_sit, (450, ry + 30), d_sit)
        draw.line([(508, ry + 20), (508, ry + 96)], fill=(120, 180, 110, 160))
        draw.text((520, ry + 20), "4BPP (3x):", fill=(245, 250, 245), font=font)
        for col_idx, (p_lbl, _) in enumerate(poses):
            cx = 590 + col_idx * 150
            cell = [row[col_idx * 32 : (col_idx + 1) * 32] for row in cats_grid[row_idx * 32 : (row_idx + 1) * 32]]
            c3 = _grid_to_rgba(cell, scale=3)
            canvas.paste(c3, (cx, ry + 2), c3)
            draw.text((cx + 26, ry + 86), p_lbl, fill=(240, 248, 240), font=font)

    # Section 2: Village Cuccos
    _box(20, 600, 1220, 1060)
    _title(32, 610, "2. VILLAGE CUCCOS & CHICKS (Cuccos.png -> village_cuccos_4bpp.4bpp) - DONOR vs 4BPP + OVERWORLD CHECK", (255, 195, 130))

    _title(36, 636, "FULL SHEET: 128x32 = 2,048 B (4x scale, 16x16 blocks)", (215, 225, 240))
    draw.rectangle([36, 654, 36 + 512, 654 + 128], fill=(38, 46, 62, 255), outline=(90, 110, 140, 255))
    c_sheet_4x = _grid_to_rgba(cuccos_grid, scale=4)
    canvas.paste(c_sheet_4x, (36, 654), c_sheet_4x)
    for g in range(1, 8):
        draw.line([(36 + g * 64, 654), (36 + g * 64, 654 + 128)], fill=(70, 88, 118, 160))
    draw.line([(36, 654 + 64), (36 + 512, 654 + 64)], fill=(70, 88, 118, 160))

    # Donor vs 4BPP side-by-side strip for key Cucco variants + Chicks
    _title(580, 636, "DONOR (LEFT) vs 4BPP (RIGHT) ON GRASS & FARM DIRT (4x)", (255, 225, 140))
    cucco_samples = [
        ("White Idle", (5, 5, 21, 23), CUCCO_BG, 0, 0),
        ("White Flap", (57, 6, 75, 24), CUCCO_BG, 2, 0),
        ("Gold Cucco", (105, 4, 121, 22), CUCCO_BG, 5, 0),
        ("Yellow Idle", (7, 45, 23, 63), CUCCO_BG, 0, 1),
        ("Red Cucco", (107, 46, 123, 64), CUCCO_BG, 4, 1),
        ("Baby Chick", (55, 85, 65, 96), CUCCO_BG | {(120, 88, 88)}, 7, 0),
    ]
    for idx, (lbl, box, bg, blk_c, blk_r) in enumerate(cucco_samples):
        bx = 580 + (idx % 3) * 208
        by = 656 + (idx // 3) * 100
        bgcol = (84, 140, 56, 255) if (idx % 2 == 0) else (138, 108, 72, 255)
        draw.rectangle([bx, by, bx + 198, by + 90], fill=bgcol, outline=(45, 58, 72, 255))
        draw.text((bx + 6, by + 4), lbl, fill=(245, 248, 245), font=font)
        d4 = _donor_crop_rgba(cuccos_img, box, bg, scale=4)
        canvas.paste(d4, (bx + 14, by + 20), d4)
        blk = [row[blk_c * 16 : (blk_c + 1) * 16] for row in cuccos_grid[blk_r * 16 : (blk_r + 1) * 16]]
        b4 = _grid_to_rgba(blk, scale=4)
        canvas.paste(b4, (bx + 106, by + 20), b4)

    # Toto Ranch Diorama preview
    draw.rectangle([36, 860, 1200, 1044], fill=(76, 144, 54, 255), outline=(60, 85, 65, 255))
    _title(50, 870, "TOTO RANCH & WAYWARD VILLAGE COMPOSITE PREVIEW (4x | CATS + CUCCOS + CHICKS SHARED LW SP4)", (255, 250, 220))
    diorama = [
        ("Orange Sleep", cats_grid, 3 * 32, 3 * 32, 32, 32),
        ("Grey Walk", cats_grid, 0 * 32, 0 * 32, 32, 32),
        ("White Sit", cats_grid, 2 * 32, 1 * 32, 32, 32),
        ("White Cucco", cuccos_grid, 0 * 16, 0 * 16, 16, 16),
        ("Flap Cucco", cuccos_grid, 2 * 16, 0 * 16, 16, 16),
        ("Gold Cucco", cuccos_grid, 5 * 16, 0 * 16, 16, 16),
        ("Chicks", cuccos_grid, 7 * 16, 0 * 16, 16, 16),
        ("Red Cucco", cuccos_grid, 4 * 16, 1 * 16, 16, 16),
    ]
    dx = 52
    for lbl, g, x0, y0, cw, ch in diorama:
        cell = [row[x0 : x0 + cw] for row in g[y0 : y0 + ch]]
        sp = _grid_to_rgba(cell, scale=4)
        py = 892 if ch == 32 else 956
        canvas.paste(sp, (dx, py), sp)
        draw.text((dx + 8, 1022), lbl, fill=(245, 250, 245), font=font)
        dx += 142

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proof", type=Path, default=DEFAULT_PROOF_PATH)
    args = parser.parse_args()

    cats_grid, cats_raw = build_cats_sheet()
    cuccos_grid, cuccos_raw = build_cuccos_sheet()

    cats_info = _save_bundle("village_cats_4bpp", cats_grid, cats_raw)
    cuccos_info = _save_bundle("village_cuccos_4bpp", cuccos_grid, cuccos_raw)

    assert decode_yaze_4bpp_sheet(cats_raw, 128) == cats_grid
    assert decode_yaze_4bpp_sheet(cuccos_raw, 32) == cuccos_grid

    build_proof_board(cats_grid, cuccos_grid, args.proof)
    print(f"Wrote {cats_info['4bpp_path']} ({cats_info['bytes']} B, sha256={cats_info['sha256']})")
    print(f"Wrote {cuccos_info['4bpp_path']} ({cuccos_info['bytes']} B, sha256={cuccos_info['sha256']})")
    print(f"Wrote proof board: {args.proof}")


if __name__ == "__main__":
    main()
