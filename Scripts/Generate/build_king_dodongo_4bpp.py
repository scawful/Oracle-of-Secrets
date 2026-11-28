#!/usr/bin/env python3
"""Synthesize cohesive Volcanic Armored Goron Mines King Dodongo 4BPP assets + v2 proof board.

Uses ONE unified ALTTP-style King Dodongo donor source across EVERY pose
(Down Walk, Down Roar/Maw, North/Rear Walk, Side Patrol, Curl Tuck, Roll Down/
Side/Up, Claws, plus Room $00C8 Slot-2 clean layout), shaded with the grounded
15-color Volcanic Armored Dodongo SP-5 palette and artistic selective outlining
(sel-out):
  - Deep charcoal-obsidian bottom/crevice ink + warm umber/terracotta/bone sel-out
  - Burnt-umber & ochre-terracotta dorsal armor plates (muted volcanic earth)
  - Warm sandy-beige underbelly, chest & jaw leather
  - Weathered ivory-bone horns, claws, fangs & dorsal spines (no blue/lavender)
  - Blazing crimson-ember open maw & glowing amber eyes
  - Muted sage-moss neck/cheek frills
"""

from __future__ import annotations

import argparse
from collections import deque
from pathlib import Path
import sys
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[2]
GENERATE_DIR = REPO_ROOT / "Scripts" / "Generate"
if str(GENERATE_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATE_DIR))

import sheet_codec  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402

DODONGO_GIF_PATH = Path(
    "/Users/scawful/Zelda/Graphics/Minish/"
    "Custom _ Edited - The Legend of Zelda Customs - Bosses - "
    "King Dodongo (A Link to the Past-Style).gif"
)
PREVIEW_PATH = Path(
    "/Users/scawful/.gemini/antigravity/brain/"
    "59fa44d7-c7e9-4216-b0c5-9723deaa62f9/media/king_dodongo_4bpp_v2_preview.png"
)

OUT_4BPP = REPO_ROOT / "Data" / "graphics" / "bosses" / "king_dodongo.4bpp"
OUT_SLOT2 = REPO_ROOT / "Data" / "graphics" / "bosses" / "king_dodongo_slot2.4bpp"
OUT_PAL = REPO_ROOT / "Data" / "graphics" / "bosses" / "king_dodongo.pal"
EDITABLE_DIR = REPO_ROOT / "Data" / "graphics" / "editable" / "king_dodongo"
OUT_EDITABLE_PNG = EDITABLE_DIR / "king_dodongo_editable.png"
OUT_YAZE_BIN = EDITABLE_DIR / "king_dodongo_yaze_4bpp.bin"
OUT_YAZE_PAL = EDITABLE_DIR / "king_dodongo_yaze_palette.pal"

SHEET_WIDTH = 128
SHEET_HEIGHT = 256  # 8 Yaze 2048-byte pages = 16,384 B

# Scawful's original 3BPP aux3[0] SP-5 palette words (for BEFORE panel only)
LEGACY_AUX3_0_WORDS: tuple[int, ...] = (
    0x0000, 0x7FFF, 0x7B14, 0x5C92, 0x791A, 0x14A5, 0x02BF, 0x11BD,
)

# Old v1 orange/blue/violet palette (for v1-vs-v2 proof comparison only)
OLD_V1_4BPP_RGB: list[kit.Rgb] = [
    (0, 0, 0),
    kit.bgr555_to_rgb(0x7FFF),
    kit.bgr555_to_rgb(0x7B14),
    kit.bgr555_to_rgb(0x5C92),
    kit.bgr555_to_rgb(0x791A),
    kit.bgr555_to_rgb(0x14A5),
    kit.bgr555_to_rgb(0x02BF),
    kit.bgr555_to_rgb(0x11BD),
    (156, 57, 16),
    (255, 214, 90),
    (90, 99, 132),
    (140, 8, 16),
    (230, 33, 41),
    (0, 140, 90),
    (16, 214, 123),
    (16, 16, 24),
]

# Volcanic Armored Dodongo 15-color 4BPP SP-5 palette (exact 5-bit BGR555 steps).
_VOLCANIC_BGR555_WORDS: tuple[int, ...] = (
    0x0000,  # 0: transparent
    kit.rgb_to_bgr555(240, 232, 200),  # 1: weathered ivory-bone highlight (horns, claws, fangs)
    kit.rgb_to_bgr555(200, 168, 112),  # 2: warm sandy-beige belly plate & jaw leather midtone
    kit.rgb_to_bgr555(120, 88, 64),    # 3: weathered bone / horn shadow & bone sel-out
    kit.rgb_to_bgr555(176, 152, 112),  # 4: weathered ivory-bone midtone
    kit.rgb_to_bgr555(32, 24, 24),     # 5: deep charcoal-obsidian underside ink outline
    kit.rgb_to_bgr555(192, 120, 64),   # 6: ochre-terracotta dorsal ridge highlight
    kit.rgb_to_bgr555(144, 72, 40),    # 7: burnt-umber dorsal armor base
    kit.rgb_to_bgr555(88, 40, 24),     # 8: deep volcanic umber scale shadow & dorsal sel-out
    kit.rgb_to_bgr555(232, 200, 144),  # 9: bright sandy-beige underbelly & chest leather highlight
    kit.rgb_to_bgr555(248, 168, 32),   # 10: glowing amber eyes & molten core glint
    kit.rgb_to_bgr555(120, 24, 24),    # 11: deep crimson-ember roaring gullet shadow
    kit.rgb_to_bgr555(208, 40, 32),    # 12: bright crimson-ember open maw & fire core
    kit.rgb_to_bgr555(48, 80, 56),     # 13: deep sage-moss neck/cheek frill shadow
    kit.rgb_to_bgr555(88, 136, 88),    # 14: muted sage-moss neck/cheek frill highlight
    kit.rgb_to_bgr555(16, 16, 16),     # 15: deep obsidian crevice & interior nostril/maw depth
)
DODONGO_4BPP_WORDS = _VOLCANIC_BGR555_WORDS
DODONGO_4BPP_RGB: list[kit.Rgb] = kit.palette_words_to_rgb(DODONGO_4BPP_WORDS)


def _build_blocks() -> tuple[kit.BlockSpec, ...]:
    layout = (
        ("kd_down_closed",    0,   0, 64, 80),
        ("kd_back_up",       64,   0, 48, 72),
        ("kd_claw_front",   112,   0, 16, 16),
        ("kd_claw_hind",    112,  16, 16, 16),
        ("kd_fireball_1",   112,  32, 16, 16),
        ("kd_fireball_0",   112,  48, 16, 16),
        ("kd_side_walk_0",    0,  80, 80, 40),
        ("kd_roll_down",     80,  80, 48, 48),
        ("kd_side_walk_1",    0, 128, 80, 40),
        ("kd_roll_side",     80, 128, 48, 48),
        ("kd_curl",           0, 176, 56, 56),
        ("kd_roll_up",       56, 176, 48, 48),
        ("kd_side_jaw_roar", 56, 224, 32, 32),
        ("kd_down_jaw",      88, 224, 32, 32),
    )
    out: list[kit.BlockSpec] = []
    offset = 0
    for name, sx, sy, w, h in layout:
        out.append(
            kit.BlockSpec(name, offset, sx, sy, w, h, "primary", tuple(range(16)))
        )
        offset += (w // 8) * (h // 8) * 32
    return tuple(out)


DODONGO_BLOCKS = _build_blocks()
TOTAL_COMPILED_BYTES = sum(b.byte_size for b in DODONGO_BLOCKS)

# Legacy 0xAD kept strictly for BEFORE comparison on proof board.
LEGACY_0XAD_HEX = (
    "0000000000001000380010000000000000101000c60010100000000000000000"
    "100000000000000000004428002844000300030006010c031807310f271f6f1f"
    "0303060c1831276fff00867f0fff3dffdaffb2ffe4ff48ffff870f3dfefefcf9"
    "0000000000000000100000000000000000004428002844000503050305030503"
    "0a070907170f150f050505050b0b171758ff57ff6dff57ffaaff52ff6dffb9ff"
    "787f7f7fbb7b7dbddafc95f875f86bf0aaf0d6f835f835f8dbd6766deff77676"
    "0000000000001000380010000000000000101000c6001010261f261f170c140b"
    "150b0d030d03060127271714150d0d06b4ffaaff54ffce7f61bfbecf4ff3b3fc"
    "b7bbfeef71bfcff3cafce6fcdefc3fe265d8ddb8ad785ff4dfffffbce6debe78"
    "0000000000000000000000000000000000000000000000000000000000001000"
    "380010000000000000101000c6001010b77d763c533e291f130f0b0705030403"
    "be7f5f2f170b0505523fd43fa17fcaff34ffa9ff72ff8dffde5cb9fbf7ef7fbf"
    "0000000000000000000000000000000000000000000000000000000001000100"
    "01000300030003000000010101030303dd3fba7fb57f6bff55ff6affbdffd7ff"
    "ddbeb76f5f7fbfff97ffaeff55fe6afddafdd4fa95f86afdf7eefdfadad4d57a"
    "000000000000000000000000000000000000000000000000160f2d1f2e1f2a1f"
    "2d1f2a1f2d1f2f1f172f2f2f2f2f2f2fd5ff74ffaaffaaff55ffeaff2aff59ff"
    "d576bbbbddef6f7f4bf0e9f075f85bfc6dfec7fe63fd52fcecef77fbfddfeb7f"
    "0000000000000000000000000000000000000000000000000601020102010100"
    "01000100010000000602020101010100aafdd5ffd2ffadff1afd55fe6ffdef7d"
    "fadddfed7a7d6eee9bf07bf0b9e87cec9ff75ff8b67fa77ffcfcb6f3f87fb7bf"
    "0000000000000000100000000000000000004428002844000000000000000000"
    "0000000000000000000000000000000002010201010001000000000000000000"
    "0202010100000000daff71ff4aff75ffb47f4e3b300f0f00deff7f7db64f300f"
    "0000000000000000000000000000000000000000000000000601030000000000"
    "0000000000000000060100000000000008001408231c47265f2fcf2fff1eff07"
    "081c3f7f6ffffeff1800fc00fe38fffcfffefffee1fed9e618ec3effffffe1d9"
    "0000000000000000000000000000000000000000000000000000000000000000"
    "0000000000000000000000000000000008001408231c47265f2fcf2fff1eff07"
    "081c3f7f6ffffeff1800fc00fe38fffcfffefffee1fed9e618ec3effffffe1d9"
    "0000000000000000000000000000000000000000000000000000000000000000"
    "00000000000000000000000000000000ff00ff00ff40ff47ff5fbf4fbf4f7e2f"
    "ffffffffffefef7fff00ff00ff02ffe2fffafdf2fdf27ef4fffffffffff7f7fe"
    "000003000c03130f281f57382b70297000030c132f5834360000c00030c0c8f0"
    "14f8ea1cd40e940e00c030c8f41a2c6c00000000000000000000000000000000"
    "0000000000000000000000000000000000000000000000000000000000000000"
    "0000000000000000000000000000000000000000000000000000000000000000"
    "000000000000000000000000000000000f001f003f067f087f107f213f020600"
    "0f1121464c5c3d06cdf2df20ff02ff42ff82fe029e080c00cdd3212171f0920c"
    "0000000000000000000000000000000000000000000000000000000000000000"
    "000000000000000000000000000000000f001f003f067f087f107f213f020600"
    "0f1121464c5c3d06cdf2df20ff02ff42ff82fe029e080c00cdd3212171f0920c"
    "0000000000000000000000000000000000000000000000000000000000000000"
    "000000000000000000000000000000005d2e2e13170808070700000000000000"
    "7e3b1f0f07000000ba7474c8e81010e0e0000000000000007edcf8f0e0000000"
    "367e367e297156385738281f130f0c0339393659582f130c6c7e6c7e948e6a1c"
    "ea1c14f8c8f030c09c9c6c9a1af4c83000000000000000000000000000000000"
    "0000000000000000000000000000000000000000000000000000000000000000"
)


def _assemble_legacy_dodongo(grid_ad: kit.Grid, *, open_jaw: bool = False) -> kit.Grid:
    """Assemble scawful's legacy 0xAD Down Dodongo (for BEFORE proof panel only)."""
    out = kit.new_grid(96, 96, 0)

    def stamp(cid: int, ox: int, oy: int, hf: bool = False) -> None:
        rel = cid - 0x80
        tx = (rel & 0x0F) * 8
        ty = (rel >> 4) * 8
        for yy in range(16):
            for xx in range(16):
                sx = tx + (15 - xx if hf else xx)
                sy = ty + yy
                v = grid_ad[sy][sx]
                if v:
                    out[48 + oy + yy][48 + ox + xx] = v

    for cid, ox, oy, hf in [
        (0xA2, -22, -28, False), (0xA6, -22, 8, False),
        (0xA2, 22, -28, True), (0xA6, 22, 8, True),
    ]:
        stamp(cid, ox, oy, hf)

    jaw_cid = 0xAA if open_jaw else 0x8E
    for cid, ox, oy, hf in [
        (0x80, -24, -32, False), (0x82, -8, -32, False), (0x82, 8, -32, True), (0x80, 24, -32, True),
        (0x84, -24, -16, False), (0x86, -8, -16, False), (0x86, 8, -16, True), (0x84, 24, -16, True),
        (0x88, -24, 0, False), (0x8A, -8, 0, False), (0x8A, 8, 0, True), (0x88, 24, 0, True),
        (0x8C, -24, 16, False), (jaw_cid, -8, 16, False), (jaw_cid, 8, 16, True), (0x8C, 24, 16, True),
        (0xA0, -8, 32, False), (0xA0, 8, 32, True), (0xAC, 0, -40, False),
    ]:
        stamp(cid, ox, oy, hf)
    return out


def _map_gif_rgb_to_dodongo_idx(rgb: tuple[int, int, int]) -> int:
    """Crisp, zero-noise mapping from ALTTP donor GIF colors -> Volcanic Earth 4BPP."""
    r, g, b = rgb
    if rgb == (128, 0, 0):
        return 0
    if r > 125 and g > 45 and b > 45 and abs(g - b) < 25 and (r - g) > 25:
        return 0

    if r >= 230 and g >= 230 and b >= 230:
        return 1

    # Neutral bone / horn / claw / outline grayscale ramp
    if r == g == b:
        if r <= 56:
            return 5
        if r <= 140:
            return 3
        if r <= 210:
            return 4
        return 1

    # Donor blue eyes -> glowing amber eye & fierce crimson-amber rim
    if b > r + 35 and b >= 140:
        return 10 if b >= 190 else 12

    # Sage-moss neck/cheek frill
    if (r, g, b) == (88, 104, 72):
        return 13
    if g > r + 35 and g >= 110:
        return 14 if g >= 170 else 13

    # Blazing crimson-ember open maw interior
    if r >= 135 and g < 45 and b < 45:
        return 12 if r >= 175 else 11

    # Grounded Volcanic dorsal armor ramp (zero noisy dithering)
    luma = 0.3 * r + 0.59 * g + 0.11 * b
    if luma < 78:
        return 15  # obsidian crevice shadow
    if luma < 115:
        return 8   # deep volcanic umber scale shadow
    if luma < 168:
        return 7   # burnt-umber terracotta midtone
    return 6       # ochre-terracotta dorsal highlight


def _apply_sel_out(grid: kit.Grid, *, keep_bottom_ratio: float = 0.72) -> kit.Grid:
    """Apply artistic selective outlining (sel-out) to outline pixels (index 5).

    Softens upper / top-lit silhouette borders and horn/fang borders with
    warm deep volcanic umber (8) or weathered bone shadow (3), while keeping
    grounded charcoal-obsidian ink (5) along lower cast edges and undersides.
    """
    h = len(grid)
    w = len(grid[0])
    out = [row[:] for row in grid]
    y_ground_cut = int(h * keep_bottom_ratio)

    for y in range(h):
        for x in range(w):
            if grid[y][x] != 5:
                continue
            u = grid[y - 1][x] if y > 0 else 0
            d = grid[y + 1][x] if y + 1 < h else 0
            l = grid[y][x - 1] if x > 0 else 0
            r = grid[y][x + 1] if x + 1 < w else 0
            nbrs = (u, d, l, r)

            # Never soften cast bottom undersides / feet ground lines
            if y >= y_ground_cut and d == 0:
                continue
            if 11 in nbrs or 12 in nbrs or 15 in nbrs:
                continue

            # Bone sel-out: outer borders touching weathered horns, tusks, claws, or belly ivory
            if (u == 0 or l == 0 or r == 0) and (1 in nbrs or 4 in nbrs or 9 in nbrs) and d != 0:
                out[y][x] = 3
                continue

            # Lit dorsal sel-out: top/upper-side outlines above ochre/burnt-umber scales
            if u == 0 and (d in (6, 7, 9, 2) or r in (6, 7)):
                out[y][x] = 8
                continue
            if (l == 0 or r == 0) and y < y_ground_cut and (6 in nbrs or 9 in nbrs or 2 in nbrs):
                out[y][x] = 8
    return out


def _promote_belly_leather(grid: kit.Grid, x0: int, y0: int, x1: int, y1: int) -> kit.Grid:
    """Convert smooth underbelly bone-white/grey bands inside (x0..x1, y0..y1) into sandy-beige (9/2)."""
    h, w = len(grid), len(grid[0])
    out = [row[:] for row in grid]
    for y in range(max(0, y0), min(h, y1)):
        for x in range(max(0, x0), min(w, x1)):
            v = out[y][x]
            if v == 1:
                out[y][x] = 9
            elif v == 4:
                out[y][x] = 2
            elif v == 3:
                out[y][x] = 6
    return out


def _extract_gif_pose(
    gif_px,
    gif_w: int,
    gif_h: int,
    box: tuple[int, int, int, int],
    target_w: int,
    target_h: int,
    *,
    scale_down: float = 1.0,
    valign: str = "bottom",
) -> kit.Grid:
    """Extract a GIF pose, BFS-strip exterior BG + ground cast shadow, and re-palette cleanly."""
    x0, y0, x1, y1 = box
    cw, ch = x1 - x0, y1 - y0
    pw, ph = cw + 2, ch + 2
    ext_bg = bytearray(pw * ph)
    q = deque([(0, 0)])
    ext_bg[0] = 1
    bg_colors = {(128, 0, 0), (192, 192, 192), (0, 0, 0)}
    while q:
        cx, cy = q.popleft()
        for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
            if 0 <= nx < pw and 0 <= ny < ph:
                pidx = ny * pw + nx
                if ext_bg[pidx]:
                    continue
                if 1 <= nx <= cw and 1 <= ny <= ch:
                    rgb = gif_px[x0 + nx - 1, y0 + ny - 1]
                    is_bg = rgb in bg_colors or (
                        rgb[0] >= 115
                        and rgb[1] <= 30
                        and rgb[2] <= 30
                        and rgb not in ((156, 0, 0), (172, 0, 3), (192, 24, 32))
                    )
                    if not is_bg:
                        continue
                ext_bg[pidx] = 1
                q.append((nx, ny))

    raw = kit.new_grid(cw, ch, 0)
    for yy in range(ch):
        for xx in range(cw):
            if ext_bg[(yy + 1) * pw + (xx + 1)]:
                continue
            rgb = gif_px[x0 + xx, y0 + yy]
            raw[yy][xx] = 15 if rgb == (0, 0, 0) else _map_gif_rgb_to_dodongo_idx(rgb)

    if abs(scale_down - 1.0) > 1e-3:
        sw = max(8, int(round(cw * scale_down)))
        sh = max(8, int(round(ch * scale_down)))
        scaled = kit.new_grid(sw, sh, 0)
        for dy in range(sh):
            sy0 = min(ch - 1, int(dy / scale_down))
            sy1 = min(ch, max(sy0 + 1, int((dy + 1) / scale_down)))
            for dx in range(sw):
                sx0 = min(cw - 1, int(dx / scale_down))
                sx1 = min(cw, max(sx0 + 1, int((dx + 1) / scale_down)))
                samples = [
                    raw[sy][sx]
                    for sy in range(sy0, sy1)
                    for sx in range(sx0, sx1)
                ]
                non_zero = [v for v in samples if v != 0]
                if not non_zero:
                    continue
                if len(non_zero) * 2 < len(samples):
                    if 5 in non_zero:
                        scaled[dy][dx] = 5
                    continue
                picked = 0
                for priority in (1, 10, 14, 13, 12, 11, 4, 3, 5, 9, 2, 6, 7, 8, 15):
                    if priority in non_zero:
                        picked = priority
                        break
                scaled[dy][dx] = picked
        src = scaled
        scw, sch = sw, sh
    else:
        src = raw
        scw, sch = cw, ch

    xs = [x for y in range(sch) for x in range(scw) if src[y][x] != 0]
    ys = [y for y in range(sch) for x in range(scw) if src[y][x] != 0]
    tx0, tx1 = min(xs), max(xs) + 1
    ty0, ty1 = min(ys), max(ys) + 1
    tw, th = tx1 - tx0, ty1 - ty0

    out = kit.new_grid(target_w, target_h, 0)
    ox = max(0, (target_w - tw) // 2)
    if valign == "center":
        oy = max(0, (target_h - th) // 2)
    elif valign == "top":
        oy = 0
    else:
        oy = max(0, target_h - th)
    for yy in range(min(th, target_h)):
        for xx in range(min(tw, target_w)):
            out[oy + yy][ox + xx] = src[ty0 + yy][tx0 + xx]
    return out


def _draw_fireball(frame: int) -> kit.Grid:
    """Draw a 16x16 4BPP Goron volcanic magma fireball with sel-out rim."""
    art = (
        [
            ".....888888.....",
            "...8855555588...",
            "..858777777858..",
            ".857766AA667758.",
            ".8576AA11AA6758.",
            "5876A11CC11A6785",
            "5876A1CCCC1A6785",
            "5876A1CBB11A6785",
            "5876A11BBC1A6785",
            "5876A111111A6785",
            ".5876AAAAAA6785.",
            ".587766AA667785.",
            "..588776677885..",
            "...5588778855...",
            ".....555555.....",
            "................",
        ]
        if frame == 0
        else [
            "......8888......",
            "....88777788....",
            "..885766667588..",
            ".8576AAAAAA6758.",
            ".8576A1111A6758.",
            "5876A1CCCC1A6785",
            "5876A1C11C1A6785",
            "5876A1C1BC1A6785",
            "5876A1CCCC1A6785",
            "5876AA1111AA6785",
            ".587766AA667785.",
            "..587766667785..",
            "...5887777885...",
            "....55888855....",
            "......5555......",
            "................",
        ]
    )
    cmap = {".": 0, "1": 1, "5": 5, "6": 6, "7": 7, "8": 8, "A": 10, "B": 11, "C": 12}
    return [[cmap[ch] for ch in row] for row in art]


def _build_down_heads(hd_raw: kit.Grid) -> tuple[kit.Grid, kit.Grid]:
    """Build cohesive symmetrical closed (`down_head`) & roaring (`down_jaw_roar`) 32x32 heads.

    Both variants share identical upper skull crown, horn, swept cheek crests,
    and armored brow ridges across `dy=0..15` so Room `$00C8` Slot 2 (`$8A` over
    `$8E`/`$AA`) stitches seamlessly with zero horizontal drop-off seam, while
    `down_jaw_roar` preserves glowing eyes + arched horned snout + nostrils +
    upper fangs overlapping a wide-open crimson-ember roaring maw.
    """
    hd_clean = [row[:] for row in hd_raw]
    # Trim thin black needle above horn tip cleanly and sculpt rounded horn crest
    for y in range(4):
        for x in range(13, 19):
            hd_clean[y][x] = 0
    hd_clean[3][15] = 5
    hd_clean[3][16] = 5
    hd_clean[4][14] = 5
    hd_clean[4][15] = 3
    hd_clean[4][16] = 3
    hd_clean[4][17] = 5
    hd_clean[5][14] = 5
    hd_clean[5][15] = 4
    hd_clean[5][16] = 4
    hd_clean[5][17] = 5

    # Full curved armored skull dome behind & flanking nasal horn (dy=6..9)
    for x_off, val in ((12, 5), (13, 8), (14, 5), (17, 5), (18, 8), (19, 5)):
        hd_clean[6][x_off] = val
    for x_off, val in ((10, 5), (11, 8), (12, 7), (13, 6), (14, 3), (17, 3), (18, 6), (19, 7), (20, 8), (21, 5)):
        hd_clean[7][x_off] = val
    for x_off, val in ((9, 5), (10, 7), (11, 6), (12, 7), (13, 6), (18, 6), (19, 7), (20, 6), (21, 7), (22, 5)):
        hd_clean[8][x_off] = val
    for x_off, val in ((10, 7), (11, 6), (12, 7), (13, 8), (18, 8), (19, 7), (20, 6), (21, 7)):
        hd_clean[9][x_off] = val

    for y in range(18):
        for x in range(16):
            rx = 31 - x
            lv, rv = hd_clean[y][x], hd_clean[y][rx]
            if y >= 6:
                if lv and not rv:
                    hd_clean[y][rx] = lv
                elif rv and not lv:
                    hd_clean[y][x] = rv

    # Symmetrical armored brow ridges & fierce glowing amber/crimson eyes (dy=14..17)
    for y, left_cols in (
        (14, {8: 8, 9: 5, 10: 5, 11: 7, 12: 7}),
        (15, {7: 7, 8: 5, 9: 12, 10: 5, 11: 7, 12: 7}),
        (16, {6: 6, 7: 7, 8: 5, 9: 12, 10: 10, 11: 5, 12: 7}),
        (17, {6: 7, 7: 7, 8: 5, 9: 10, 10: 1, 11: 8, 12: 7}),
    ):
        for lx, val in left_cols.items():
            hd_clean[y][lx] = val
            hd_clean[y][31 - lx] = val
    for y, bx in ((16, 4), (17, 5)):
        hd_clean[y][bx] = 5
        hd_clean[y][31 - bx] = 5

    # Mirror closed lower snout symmetrically as well for $8E H-flip seam cleanliness
    for y in range(18, 28):
        for x in range(16):
            hd_clean[y][31 - x] = hd_clean[y][x]

    def mirror24(left12: str) -> str:
        assert len(left12) == 12
        return left12 + left12[::-1]

    cmap = {
        ".": 0, "1": 1, "3": 3, "4": 4, "5": 5, "6": 6,
        "7": 7, "8": 8, "A": 10, "B": 11, "C": 12, "F": 15,
    }

    # Wide blazing crimson roaring jaw + molten gullet glow + lower tusks + chin (dy=16..31)
    roar = kit.new_grid(32, 32, 0)
    maw_rows = [
        mirror24(".57654BBBBBB"),  # 16: upper jaw hinges behind cheek plates
        mirror24(".58753BBBBBB"),  # 17
        mirror24(".554BBBBBBBB"),  # 18
        mirror24(".58BBBBBBBBB"),  # 19: deep crimson cast shadow under arched snout
        mirror24(".553BBBBBBBB"),  # 20
        mirror24(".584BBBBBCCC"),  # 21
        mirror24(".55BBBBBBCCC"),  # 22
        mirror24("..54BBBBCCCA"),  # 23: glowing molten amber core deep in maw
        mirror24("..53BBBCCCAA"),  # 24
        mirror24("..54BBBBCCCA"),  # 25
        mirror24("...531BBBCCC"),  # 26: serrated side teeth & rising lower tusks
        mirror24("...55143BBBB"),  # 27
        mirror24("....5854345B"),  # 28: volcanic-umber armored chin
        mirror24(".....5875355"),  # 29
        mirror24("......558766"),  # 30
        mirror24("........5555"),  # 31
    ]
    for off_y, rstr in enumerate(maw_rows):
        dy = 16 + off_y
        for i, ch in enumerate(rstr):
            val = cmap[ch]
            if val:
                roar[dy][4 + i] = val

    # Composite intact curved upper head/eyes ON TOP of maw, then arched snout + fangs
    for y in range(18):
        for x in range(32):
            if hd_clean[y][x]:
                roar[y][x] = hd_clean[y][x]

    arch_rows = [
        mirror24(".57765A18768"),  # 17: symmetrical lower eyes + nasal bridge
        mirror24("..5875587676"),  # 18: solid scaled cheek armor wrapping under eyes
        mirror24("...5865457F6"),  # 19: cheek hinge, nostrils (F), rounded snout dome
        mirror24("....55.31867"),  # 20: overhanging upper ivory fangs + nose ridge
        mirror24("........4586"),  # 21: pointed upper fang tips + dark umber lip rim
        mirror24(".........855"),  # 22: sel-out curved snout overhang shadow
    ]
    for off_y, rstr in enumerate(arch_rows):
        dy = 17 + off_y
        for i, ch in enumerate(rstr):
            val = cmap[ch]
            if val:
                roar[dy][4 + i] = val

    for y in range(16):
        roar[y] = hd_clean[y][:]

    hd_so = _apply_sel_out(hd_clean, keep_bottom_ratio=0.75)
    roar_so = _apply_sel_out(roar, keep_bottom_ratio=0.75)
    for y in range(16):
        roar_so[y] = hd_so[y][:]
    return hd_so, roar_so


def _extract_donor_poses(gpx, gw: int, gh: int) -> dict[str, kit.Grid]:
    """Extract and sel-out all cohesive poses from the single ALTTP donor GIF."""
    # Down Walk & Down Parts (exact 0.72 scale matching Back/Side!)
    down_walk = _apply_sel_out(
        _extract_gif_pose(gpx, gw, gh, (98, 325, 172, 436), 64, 80, scale_down=0.72),
        keep_bottom_ratio=0.75,
    )
    down_torso = _apply_sel_out(
        _promote_belly_leather(
            _extract_gif_pose(gpx, gw, gh, (468, 98, 536, 180), 40, 64, scale_down=0.72, valign="top"),
            8, 44, 32, 60,
        ),
        keep_bottom_ratio=0.75,
    )
    down_head_raw = _extract_gif_pose(
        gpx, gw, gh, (546, 100, 600, 146), 32, 32, scale_down=0.72, valign="top"
    )
    down_head, down_jaw_roar = _build_down_heads(down_head_raw)

    # Separated donor front & hind paws/claws (16x16) for oscillating legs ($A2 / $A6)
    claw_front = _apply_sel_out(
        _extract_gif_pose(gpx, gw, gh, (396, 114, 428, 140), 16, 16, scale_down=0.72, valign="center"),
        keep_bottom_ratio=0.70,
    )
    claw_hind = _apply_sel_out(
        _extract_gif_pose(gpx, gw, gh, (394, 166, 424, 192), 16, 16, scale_down=0.72, valign="center"),
        keep_bottom_ratio=0.70,
    )

    back_up   = _apply_sel_out(_extract_gif_pose(gpx, gw, gh, (22, 463, 90, 563), 48, 72, scale_down=0.72))
    roll_down = _apply_sel_out(_extract_gif_pose(gpx, gw, gh, (78, 13, 126, 65), 48, 48, scale_down=1.0))
    roll_side = _apply_sel_out(_extract_gif_pose(gpx, gw, gh, (134, 17, 182, 66), 48, 48, scale_down=1.0))
    roll_up   = _apply_sel_out(
        _promote_belly_leather(_extract_gif_pose(gpx, gw, gh, (191, 14, 239, 69), 48, 48, scale_down=1.0), 12, 6, 36, 18)
    )
    curl_pose = _apply_sel_out(_extract_gif_pose(gpx, gw, gh, (26, 209, 85, 271), 56, 56, scale_down=0.92))

    # Side Walk 0 & 1 with warm sandy-beige underbelly leather (keep foot claws weathered bone!)
    side_w0 = _apply_sel_out(
        _promote_belly_leather(_extract_gif_pose(gpx, gw, gh, (263, 499, 381, 556), 80, 40, scale_down=0.68), 40, 23, 74, 32),
        keep_bottom_ratio=0.65,
    )
    side_w1 = _apply_sel_out(
        _promote_belly_leather(_extract_gif_pose(gpx, gw, gh, (382, 499, 500, 556), 80, 40, scale_down=0.68), 40, 23, 74, 32),
        keep_bottom_ratio=0.65,
    )

    upper_head = _extract_gif_pose(gpx, gw, gh, (385, 349, 430, 379), 30, 20, scale_down=0.66)
    lower_jaw  = _promote_belly_leather(
        _extract_gif_pose(gpx, gw, gh, (389, 389, 425, 405), 24, 12, scale_down=0.66), 0, 4, 24, 12
    )
    side_jaw = kit.new_grid(32, 32, 0)
    for yy in range(20):
        for xx in range(30):
            if upper_head[yy][xx]:
                side_jaw[1 + yy][1 + xx] = upper_head[yy][xx]
    for yy in range(12):
        for xx in range(24):
            if lower_jaw[yy][xx]:
                side_jaw[19 + yy][3 + xx] = lower_jaw[yy][xx]
    for yy in range(17, 23):
        for xx in range(6, 17):
            if side_jaw[yy][xx] == 0:
                side_jaw[yy][xx] = 12 if yy >= 19 else 11
    side_jaw = _apply_sel_out(side_jaw)

    return {
        "down_walk": down_walk,
        "down_torso": down_torso,
        "down_head": down_head,
        "down_jaw_roar": down_jaw_roar,
        "claw_front": claw_front,
        "claw_hind": claw_hind,
        "back_up": back_up,
        "side_w0": side_w0,
        "side_w1": side_w1,
        "roll_down": roll_down,
        "roll_side": roll_side,
        "roll_up": roll_up,
        "curl": curl_pose,
        "side_jaw": side_jaw,
    }


def build_sheet_grid() -> kit.Grid:
    gif = Image.open(DODONGO_GIF_PATH).convert("RGB")
    gpx = gif.load()
    gw, gh = gif.size
    poses = _extract_donor_poses(gpx, gw, gh)

    sheet = kit.new_grid(SHEET_WIDTH, SHEET_HEIGHT, 0)

    def place(src: kit.Grid, sx: int, sy: int) -> None:
        bh, bw = len(src), len(src[0])
        for yy in range(bh):
            for xx in range(bw):
                sheet[sy + yy][sx + xx] = src[yy][xx]

    place(poses["down_walk"], 0, 0)       # 64x80
    place(poses["back_up"], 64, 0)        # 48x72
    place(poses["claw_front"], 112, 0)    # 16x16
    place(poses["claw_hind"], 112, 16)    # 16x16
    place(_draw_fireball(1), 112, 32)     # 16x16
    place(_draw_fireball(0), 112, 48)     # 16x16
    place(poses["side_w0"], 0, 80)        # 80x40
    place(poses["roll_down"], 80, 80)     # 48x48
    place(poses["side_w1"], 0, 128)       # 80x40
    place(poses["roll_side"], 80, 128)    # 48x48
    place(poses["curl"], 0, 176)          # 56x56
    place(poses["roll_up"], 56, 176)      # 48x48
    place(poses["side_jaw"], 56, 224)     # 32x32
    place(poses["down_jaw_roar"], 88, 224) # 32x32
    return sheet


def build_slot2_grid(sheet: kit.Grid | None = None) -> kit.Grid:
    """Build exact 128x32 (2,048 B) Room $00C8 Slot-2 VRAM window ($80..$BF) from donor art.

    Maps the cohesive ALTTP-style donor Down torso/head/roar-maw + paws directly
    into $1E:874D/$1E:87F5 OAM slots with $8C zeroed (0 double claws, 0 sparkles).
    """
    gif = Image.open(DODONGO_GIF_PATH).convert("RGB")
    gpx = gif.load()
    gw, gh = gif.size
    poses = _extract_donor_poses(gpx, gw, gh)

    # Assemble clean body-only 96x96 Down canvas centered at x=56, y=48:
    # Torso (40x64 centered at x=56 -> x=36..75, y=8..71) + Head/Maw (32x32 -> x=40..71, y=48..79)
    closed_96 = kit.new_grid(96, 96, 0)
    roar_96 = kit.new_grid(96, 96, 0)
    for dst, head_grid in ((closed_96, poses["down_head"]), (roar_96, poses["down_jaw_roar"])):
        for yy in range(64):
            for xx in range(40):
                if poses["down_torso"][yy][xx]:
                    dst[8 + yy][36 + xx] = poses["down_torso"][yy][xx]
        for yy in range(32):
            for xx in range(32):
                if head_grid[yy][xx]:
                    dst[48 + yy][40 + xx] = head_grid[yy][xx]

    slot2 = kit.new_grid(128, 32, 0)

    def copy_blk(src: kit.Grid, sx: int, sy: int, dx: int, dy: int, w: int = 16, h: int = 16) -> None:
        for yy in range(h):
            for xx in range(w):
                slot2[dy + yy][dx + xx] = src[sy + yy][sx + xx]

    # Exact 16x16 slots referenced by $1E:874D..$1E:87E4 (center x=56, y=48):
    copy_blk(closed_96, 24, 16, 0, 0)         # $80 (-24,-32)
    copy_blk(closed_96, 40, 16, 16, 0)        # $82 (-8,-32)
    copy_blk(closed_96, 24, 32, 32, 0)        # $84 (-24,-16)
    copy_blk(closed_96, 40, 32, 48, 0)        # $86 (-8,-16)
    copy_blk(closed_96, 24, 48, 64, 0)        # $88 (-24,0)
    copy_blk(closed_96, 40, 48, 80, 0)        # $8A (-8,0)
    # $8C (96, 0) remains 100% transparent!
    copy_blk(closed_96, 40, 64, 112, 0)       # $8E (-8,+16) closed head
    copy_blk(closed_96, 40, 80, 0, 16, 16, 8) # $A0 (-8,+32) chin overhang
    copy_blk(roar_96,   40, 64, 80, 16)       # $AA (-8,+16) open roaring flame maw
    copy_blk(closed_96, 48, 8, 96, 16)        # $AC (0,-40) tail crest

    copy_blk(poses["claw_front"], 0, 0, 16, 16) # $A2 front paw
    copy_blk(poses["claw_hind"], 0, 0, 48, 16)  # $A6 hind paw
    return slot2


def _grid_to_rgba(
    grid: kit.Grid, pal: list[kit.Rgb], src_box: tuple[int, int, int, int] | None = None, flip_x: bool = False
) -> Image.Image:
    if src_box is None:
        x0, y0, x1, y1 = 0, 0, len(grid[0]), len(grid)
    else:
        x0, y0, x1, y1 = src_box
    w, h = x1 - x0, y1 - y0
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for yy in range(h):
        for xx in range(w):
            v = grid[y0 + yy][x0 + (w - 1 - xx if flip_x else xx)]
            if v:
                im.putpixel((xx, yy), (*pal[v], 255))
    return im


def _scaled_paste(board: Image.Image, sp: Image.Image, x: int, y: int, scale: int) -> None:
    up = sp.resize((sp.width * scale, sp.height * scale), Image.NEAREST)
    board.paste(up, (x, y), up)


def _draw_arena_backdrop(draw: ImageDraw.ImageDraw, x0: int, y0: int, x1: int, y1: int) -> None:
    draw.rectangle([x0, y0, x1, y1], fill=(56, 46, 38), outline=(120, 74, 46))
    draw.rectangle([x0, y0, x1, y0 + 10], fill=(148, 44, 24))
    draw.rectangle([x0, y1 - 10, x1, y1], fill=(148, 44, 24))
    for gy in range(y0 + 12, y1 - 10, 20):
        draw.line([(x0, gy), (x1, gy)], fill=(48, 39, 32))
    for gx in range(x0, x1, 20):
        draw.line([(gx, y0 + 12), (gx, y1 - 10)], fill=(48, 39, 32))


def build_preview(sheet: kit.Grid) -> None:
    PREVIEW_PATH.parent.mkdir(parents=True, exist_ok=True)
    w, h = 1360, 780
    board = Image.new("RGB", (w, h), (16, 17, 22))
    draw = ImageDraw.Draw(board)

    draw.text(
        (20, 14),
        "GORON MINES BOSS - KING DODONGO ($92) UNIFIED SOURCE ART + VOLCANIC EARTH + SEL-OUT PROOF (BEFORE vs v1 MIXED vs v2 UNIFIED)",
        fill=(242, 232, 220),
    )

    def block_rgba(name: str, pal: list[kit.Rgb], flip_x: bool = False) -> Image.Image:
        blk = next(b for b in DODONGO_BLOCKS if b.name == name)
        return _grid_to_rgba(
            sheet,
            pal,
            (blk.sheet_x, blk.sheet_y, blk.sheet_x + blk.width, blk.sheet_y + blk.height),
            flip_x=flip_x,
        )

    # Panel 1: Old Helmasaur-derived abridged Down (3BPP aux3[0])
    draw.rectangle([16, 44, 344, 748], fill=(24, 24, 32), outline=(88, 76, 112))
    draw.text((28, 56), "1. BEFORE: HELMASAUR ABRIDGED", fill=(235, 180, 120))
    draw.text((28, 76), "3BPP aux3[0], South-only + sparkles", fill=(170, 165, 185))

    raw_ad = bytes.fromhex(LEGACY_0XAD_HEX)
    grid_ad = sheet_codec.sheet_to_grid(raw_ad)
    leg_pal = kit.palette_words_to_rgb(list(LEGACY_AUX3_0_WORDS) + [0] * 8)

    _draw_arena_backdrop(draw, 28, 108, 332, 430)
    b_closed = _assemble_legacy_dodongo(grid_ad, open_jaw=False)
    b_open = _assemble_legacy_dodongo(grid_ad, open_jaw=True)
    _scaled_paste(board, _grid_to_rgba(b_closed, leg_pal, (18, 8, 92, 88)), 34, 134, 2)
    draw.text((52, 312), "Abridged Down", fill=(215, 200, 185))
    _scaled_paste(board, _grid_to_rgba(b_open, leg_pal, (18, 8, 92, 88)), 180, 134, 2)
    draw.text((206, 312), "Abridged Roar", fill=(215, 200, 185))

    draw.text((28, 454), "Legacy 3BPP Sheet (128x32 at 2x):", fill=(205, 205, 215))
    draw.rectangle([32, 478, 32 + 256, 478 + 64], fill=(14, 16, 24))
    _scaled_paste(board, _grid_to_rgba(grid_ad, leg_pal), 32, 478, 2)
    draw.text((28, 566), "Old aux3[0] (7 colors - mismatched):", fill=(205, 205, 215))
    for idx in range(1, 8):
        sx = 28 + (idx - 1) * 24
        draw.rectangle([sx, 590, sx + 20, 608], fill=leg_pal[idx], outline=(70, 75, 92))
    draw.text((28, 634), "- Helmasaur round Down != GIF phases", fill=(185, 180, 195))
    draw.text((28, 654), "- Loud orange/blue/violet palette", fill=(185, 180, 195))
    draw.text((28, 674), "- Helmasaur corner & mask sparkles", fill=(185, 180, 195))

    # Panel 2: Mixed-style Old v1 (Helmasaur Down vs GIF Side/Roll)
    draw.rectangle([356, 44, 712, 748], fill=(24, 22, 30), outline=(140, 88, 64))
    draw.text((368, 56), "2. OLD v1: MIXED BODIES + ORANGE", fill=(255, 165, 95))
    draw.text((368, 76), "Helmasaur Down clashed with GIF phases", fill=(185, 175, 180))

    _draw_arena_backdrop(draw, 368, 108, 700, 568)
    _scaled_paste(board, _grid_to_rgba(b_closed, OLD_V1_4BPP_RGB, (18, 8, 92, 88)), 380, 134, 2)
    draw.text((394, 304), "Mixed Helmasaur Down", fill=(220, 205, 195))
    _scaled_paste(board, block_rgba("kd_side_walk_0", OLD_V1_4BPP_RGB), 378, 344, 2)
    draw.text((406, 434), "GIF Side (different!)", fill=(220, 205, 195))
    _scaled_paste(board, block_rgba("kd_roll_down", OLD_V1_4BPP_RGB), 572, 336, 2)
    draw.text((586, 434), "v1 Roll", fill=(220, 205, 195))
    _scaled_paste(board, block_rgba("kd_back_up", OLD_V1_4BPP_RGB), 480, 456, 1)
    draw.text((466, 536), "v1 Back View", fill=(220, 205, 195))

    draw.text((368, 586), "Old v1 SP-5 (loud orange + blue/purple):", fill=(215, 205, 210))
    for i in range(1, 16):
        sx = 368 + (i - 1) * 21
        draw.rectangle([sx, 610, sx + 17, 628], fill=OLD_V1_4BPP_RGB[i], outline=(68, 62, 68))
    draw.text((368, 648), "- Round Helmasaur body != lizard phases", fill=(210, 175, 155))
    draw.text((368, 668), "- Harsh black border, loud orange/violet", fill=(210, 175, 155))

    # Panel 3: Unified ALTTP Source Art + Volcanic Earth + Sel-Out
    draw.rectangle([724, 44, 1344, 748], fill=(26, 22, 20), outline=(176, 120, 72))
    draw.text(
        (736, 56),
        f"3. NEW v2: UNIFIED SOURCE ART + VOLCANIC EARTH + SEL-OUT ({TOTAL_COMPILED_BYTES:,} B)",
        fill=(242, 210, 158),
    )
    draw.text(
        (736, 76),
        "Consistent ALTTP Dodongo anatomy across all phases, umber/terracotta plates, sandy belly, sel-out",
        fill=(206, 190, 170),
    )

    _draw_arena_backdrop(draw, 736, 108, 1332, 568)
    _scaled_paste(board, block_rgba("kd_down_closed", DODONGO_4BPP_RGB), 754, 130, 2)
    draw.text((764, 296), "Down Walk (Source)", fill=(240, 226, 208))

    # Composite Down Roar preview: Down Walk + Roaring Head/Maw aligned cleanly over snout
    roar_comp = block_rgba("kd_down_closed", DODONGO_4BPP_RGB).copy()
    roar_px = roar_comp.load()
    for yy in range(64, 80):
        for xx in range(23, 41):
            roar_px[xx, yy] = (0, 0, 0, 0)
    jaw_im = block_rgba("kd_down_jaw", DODONGO_4BPP_RGB)
    roar_comp.paste(jaw_im, (16, 46), jaw_im)
    _scaled_paste(board, roar_comp, 926, 130, 2)
    draw.text((936, 296), "Down Roar / Maw", fill=(240, 226, 208))

    _scaled_paste(board, block_rgba("kd_back_up", DODONGO_4BPP_RGB), 1126, 138, 2)
    draw.text((1134, 296), "North / Rear Walk", fill=(240, 226, 208))

    _scaled_paste(board, block_rgba("kd_side_walk_0", DODONGO_4BPP_RGB), 748, 326, 2)
    draw.text((782, 412), "Side Patrol Walk", fill=(240, 226, 208))

    _scaled_paste(board, block_rgba("kd_side_walk_1", DODONGO_4BPP_RGB, flip_x=True), 940, 326, 2)
    draw.text((968, 412), "Right Patrol (X-flip)", fill=(240, 226, 208))

    _scaled_paste(board, block_rgba("kd_side_jaw_roar", DODONGO_4BPP_RGB), 1142, 330, 2)
    draw.text((1144, 412), "Side Roar", fill=(240, 226, 208))

    _scaled_paste(board, block_rgba("kd_fireball_0", DODONGO_4BPP_RGB), 1246, 328, 2)
    _scaled_paste(board, block_rgba("kd_fireball_1", DODONGO_4BPP_RGB), 1246, 366, 2)
    draw.text((1238, 412), "Fire $70", fill=(240, 226, 208))

    _scaled_paste(board, block_rgba("kd_curl", DODONGO_4BPP_RGB), 760, 438, 2)
    draw.text((786, 550), "Curl Tuck", fill=(240, 226, 208))
    _scaled_paste(board, block_rgba("kd_roll_down", DODONGO_4BPP_RGB), 914, 444, 2)
    draw.text((934, 550), "Roll Down", fill=(240, 226, 208))
    _scaled_paste(board, block_rgba("kd_roll_side", DODONGO_4BPP_RGB), 1052, 444, 2)
    draw.text((1072, 550), "Roll Side", fill=(240, 226, 208))
    _scaled_paste(board, block_rgba("kd_roll_up", DODONGO_4BPP_RGB), 1190, 444, 2)
    draw.text((1214, 550), "Roll Up", fill=(240, 226, 208))

    draw.text((736, 586), "New v2 Volcanic Earth SP-5 (15 colors):", fill=(238, 224, 205))
    for i in range(1, 16):
        sx = 1000 + (i - 1) * 22
        draw.rectangle([sx, 584, sx + 18, 602], fill=DODONGO_4BPP_RGB[i], outline=(76, 68, 60))
    draw.text(
        (736, 622),
        "1/3/4=Bone  2/9=Sandy Belly  5/8/15=Obsidian & Umber sel-out  6/7=Terracotta  10=Amber  11/12=Maw  13/14=Sage Frill",
        fill=(220, 202, 182),
    )
    draw.text(
        (736, 648),
        f"Compiled: {TOTAL_COMPILED_BYTES:,} B ({TOTAL_COMPILED_BYTES // 32} tiles)  |  "
        f"Slot 2: 2,048 B  |  Yaze 4BPP: {SHEET_WIDTH * SHEET_HEIGHT // 2:,} B (8 pages)",
        fill=(170, 224, 178),
    )
    draw.text(
        (736, 672),
        "100% Unified Donor Source Proportions across all phases - ROM Bank $70 ($70B400..$70FFFF)",
        fill=(195, 190, 205),
    )

    board.save(PREVIEW_PATH)


def export_all() -> tuple[bytes, bytes]:
    sheet = build_sheet_grid()
    kit.validate_block_map(
        DODONGO_BLOCKS,
        sheet_height=SHEET_HEIGHT,
        compiled_bytes=TOTAL_COMPILED_BYTES,
    )
    compiled_4bpp = kit.sheet_to_compiled_4bpp(
        sheet,
        DODONGO_BLOCKS,
        compiled_bytes=TOTAL_COMPILED_BYTES,
        allowed_indices=range(16),
        strict_gutters=True,
    )
    slot2_grid = build_slot2_grid(sheet)
    slot2_4bpp = kit.sheet_to_linear_4bpp(
        slot2_grid, compiled_bytes=2048, allowed_indices=range(16)
    )
    yaze_bin = kit.encode_yaze_4bpp_sheet(sheet)
    pal_bytes = kit.encode_bgr555_pal(DODONGO_4BPP_WORDS)

    OUT_4BPP.parent.mkdir(parents=True, exist_ok=True)
    EDITABLE_DIR.mkdir(parents=True, exist_ok=True)

    OUT_4BPP.write_bytes(compiled_4bpp)
    OUT_SLOT2.write_bytes(slot2_4bpp)
    OUT_PAL.write_bytes(pal_bytes)
    OUT_YAZE_BIN.write_bytes(yaze_bin)
    OUT_YAZE_PAL.write_bytes(pal_bytes)

    strip_pal = kit.make_unique_strip_palette(DODONGO_4BPP_WORDS)
    kit.save_editable_png(sheet, OUT_EDITABLE_PNG, strip_pal, include_strip=True)

    build_preview(sheet)
    return compiled_4bpp, yaze_bin


def check_all() -> None:
    expected_compiled, expected_yaze = export_all()
    raw_4bpp = OUT_4BPP.read_bytes()
    raw_slot2 = OUT_SLOT2.read_bytes()
    raw_yaze = OUT_YAZE_BIN.read_bytes()
    raw_pal = OUT_PAL.read_bytes()

    if len(raw_4bpp) != TOTAL_COMPILED_BYTES or len(raw_4bpp) % 32 != 0:
        raise ValueError(f"Bad compiled 4bpp byte size: {len(raw_4bpp)}")
    if len(raw_slot2) != 2048:
        raise ValueError(f"Bad Slot 2 4bpp byte size: {len(raw_slot2)}")
    if len(raw_yaze) != (SHEET_WIDTH * SHEET_HEIGHT) // 2 or len(raw_yaze) % 2048 != 0:
        raise ValueError(f"Bad Yaze 4bpp byte size: {len(raw_yaze)}")
    if len(raw_pal) != 32:
        raise ValueError("King Dodongo palette must be 32 bytes")
    if raw_4bpp != expected_compiled or raw_yaze != expected_yaze:
        raise ValueError("Export mismatch")

    png_grid = kit.decode_editable_png(
        OUT_EDITABLE_PNG,
        SHEET_HEIGHT,
        kit.palette_words_to_rgb(DODONGO_4BPP_WORDS),
    )
    if kit.encode_yaze_4bpp_sheet(png_grid) != raw_yaze:
        raise ValueError("King Dodongo editable PNG <-> Yaze 4BPP mismatch")
    if (
        kit.sheet_to_compiled_4bpp(
            png_grid,
            DODONGO_BLOCKS,
            compiled_bytes=TOTAL_COMPILED_BYTES,
            allowed_indices=range(16),
            strict_gutters=True,
        )
        != raw_4bpp
    ):
        raise ValueError("King Dodongo editable PNG <-> compiled 4BPP mismatch")
    if kit.compiled_4bpp_to_sheet(raw_4bpp, DODONGO_BLOCKS, sheet_height=SHEET_HEIGHT) != png_grid:
        raise ValueError("King Dodongo compiled 4BPP -> sheet inverse mismatch")

    print(
        f"King Dodongo 4BPP check PASS ({len(raw_4bpp)} B compiled, {len(raw_yaze)} B Yaze 4BPP)"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify round-trips and sizes")
    args = parser.parse_args()
    if args.check:
        check_all()
    else:
        compiled, yaze_bin = export_all()
        print(
            f"Exported King Dodongo 4BPP: compiled={len(compiled)} B, "
            f"yaze={len(yaze_bin)} B -> {PREVIEW_PATH}"
        )


if __name__ == "__main__":
    main()
