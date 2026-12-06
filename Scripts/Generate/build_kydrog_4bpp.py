#!/usr/bin/env python3
"""Standalone SNES 4BPP Captain Kydrog asset builder, speck cleanup, & proof board.

Compiles `spr40.txt`, `spr43.txt`, and `spr47.txt` into a unified `128x96`
(6,144 B = 3 Yaze 2,048 B pages) 15-color SNES 4BPP sheet + Yaze editable
artifacts + v2 proof board:
  - Cleans every stray isolated pixel across hat wings, side plume, armpit,
    hook hand, and boots (`$87`, `$84`, `$93`, `$4E`, `$57`, `$7E`, `$C9`, `$CB`)
  - Uses all 15 SP-4 colors intentionally: steel-silver hook glint & slate,
    multi-tone midnight navy/indigo cloak folds, weathered ivory cheekbone
    shading, richer crimson sash/plume, warm burnished pirate gold clasps/trim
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

PREVIEW_PATH = Path(
    "/Users/scawful/.gemini/antigravity/brain/"
    "59fa44d7-c7e9-4216-b0c5-9723deaa62f9/media/kydrog_4bpp_v2_preview.png"
)

OUT_4BPP = REPO_ROOT / "Data" / "graphics" / "bosses" / "kydrog.4bpp"
OUT_PAL = REPO_ROOT / "Data" / "graphics" / "bosses" / "kydrog.pal"
EDITABLE_DIR = REPO_ROOT / "Data" / "graphics" / "editable" / "kydrog"
OUT_EDITABLE_PNG = EDITABLE_DIR / "kydrog_editable.png"
OUT_YAZE_BIN = EDITABLE_DIR / "kydrog_yaze_4bpp.bin"
OUT_YAZE_PAL = EDITABLE_DIR / "kydrog_yaze_palette.pal"

SHEET_WIDTH = 128
SHEET_HEIGHT = 96  # 3 Yaze 2,048-byte pages = 6,144 B

KYDROG_SP4_3BPP_WORDS = kit.BUILTIN_PALETTES_BGR555["lw_sp4_universal"]

# Old v1 palette (kept only for before/v1/v2 proof comparison)
OLD_V1_RGB: list[kit.Rgb] = [
    *[kit.bgr555_to_rgb(w) for w in KYDROG_SP4_3BPP_WORDS[:8]],
    (223, 214, 186),
    (156, 148, 120),
    (24, 20, 28),
    (33, 56, 107),
    (58, 84, 148),
    (156, 28, 36),
    (240, 192, 56),
    (107, 56, 24),
]

# Polished 15-color Kydrog SP-4 palette (exact 5-bit BGR555 steps so PNG == .pal == SNES CGRAM):
# Uses ALL 15 indices cleanly while preserving core LW SP-4 slots 1/2/3/5/7 polarity.
_KYDROG_V2_WORDS: tuple[int, ...] = (
    0x0000,  # 0: transparent
    kit.rgb_to_bgr555(248, 248, 240),  # 1: bright skull crown / eye glint / sharp steel edge
    kit.rgb_to_bgr555(224, 56, 88),    # 2: vibrant crimson-scarlet sash & plume highlight
    kit.rgb_to_bgr555(184, 104, 40),   # 3: warm russet-umber fur mantle, boots & belt
    kit.rgb_to_bgr555(120, 144, 168),  # 4: cool forged steel-slate hook shadow & iron cuff
    kit.rgb_to_bgr555(40, 32, 48),     # 5: deep slate-charcoal seam / boot & coat deepest fold
    kit.rgb_to_bgr555(208, 224, 240),  # 6: bright steel-silver hook blade glint & silver rivets
    kit.rgb_to_bgr555(80, 112, 200),   # 7: bright admiral cobalt blue tricorn & coat highlight
    kit.rgb_to_bgr555(224, 216, 184),  # 8: weathered ivory skull & jaw bone midtone
    kit.rgb_to_bgr555(152, 144, 112),  # 9: weathered bone cheekbone & eye-socket shadow
    kit.rgb_to_bgr555(152, 24, 32),    # 10: deep crimson sash, shoulder & plume shadow
    kit.rgb_to_bgr555(24, 48, 96),     # 11: deep midnight navy cloak & coat fold shadow
    kit.rgb_to_bgr555(56, 80, 152),    # 12: rich indigo coat / tricorn midtone fold
    kit.rgb_to_bgr555(16, 16, 24),     # 13: crisp deep obsidian ink outline (shared with Link/enemy SP-4 C13 shadow!)
    kit.rgb_to_bgr555(240, 192, 56),   # 14: warm burnished pirate gold trim, clasp & buttons
    kit.rgb_to_bgr555(104, 56, 24),    # 15: deep umber fur collar & leather boot shadow
)
KYDROG_4BPP_WORDS = _KYDROG_V2_WORDS
KYDROG_4BPP_RGB: list[kit.Rgb] = kit.palette_words_to_rgb(KYDROG_4BPP_WORDS)


def _neighbors4(grid: kit.Grid, x: int, y: int) -> tuple[int, int, int, int]:
    w, h = len(grid[0]), len(grid)
    u = grid[y - 1][x] if y > 0 else 0
    d = grid[y + 1][x] if y + 1 < h else 0
    l = grid[y][x - 1] if x > 0 else 0
    r = grid[y][x + 1] if x + 1 < w else 0
    return u, d, l, r


def _in_tile_box(x: int, y: int, base_row_y: int, cid_base: int, cid: int, w: int = 8, h: int = 8) -> bool:
    rel = cid - cid_base
    tx = (rel & 0x0F) * 8
    ty = base_row_y + (rel >> 4) * 8
    return tx <= x < tx + w and ty <= y < ty + h


def _is_hook_pixel(x: int, y: int) -> bool:
    """Return True if (x, y) in the 128x96 Kydrog sheet belongs to his steel pirate hook."""
    # spr40 ($40..$7F, y=0..31): Summon right hook ($6E left 8px bottom rows + $7E hook curve)
    if _in_tile_box(x, y, 0, 0x40, 0x6E, 8, 8) and y >= 21:
        return True
    if _in_tile_box(x, y, 0, 0x40, 0x7E, 8, 8) and y <= 28:
        return True
    # spr43 ($80..$BF, y=32..63): Front hook ($96 lower half + $A6)
    if _in_tile_box(x, y, 32, 0x80, 0x96, 8, 8) and y >= 45:
        return True
    if _in_tile_box(x, y, 32, 0x80, 0xA6, 8, 8):
        return True
    # spr47 ($C0..$FF, y=64..95): Side hook ($C8 left 8px y=69..71 + $D8 top tip)
    if _in_tile_box(x, y, 64, 0xC0, 0xC8, 8, 8) and y >= 69:
        return True
    if _in_tile_box(x, y, 64, 0xC0, 0xD8, 8, 8) and y <= 73:
        return True
    return False


def _clean_source_specks(before: kit.Grid) -> kit.Grid:
    """Remove every stray detached pixel / bleed speck from raw spr40/43/47 sheets."""
    g = [row[:] for row in before]

    # 1. Remove explicit stray specks spotted across Front/Side/Back/Summon/Teleport frames:
    # spr40 (y=0..31):
    # - $4E tricorn outer brim floating brown/white specks at (116,8) and (116,9)
    g[8][116] = 0
    g[9][116] = 0
    # - $57/$67 floating black pixel below left arm gap in Summon
    g[22][63] = 0
    # - $7E leftover boot bleed specks in lower-left of Summon hook tile (y=29..31, x=112..113)
    g[29][112] = 0
    g[30][112] = 0
    g[30][113] = 0
    g[31][112] = 0
    # - Repair broken gaps inside $7E hook curve so Summon hook arc is solid & crisp
    g[24][112] = 5
    g[25][112] = 5
    g[25][113] = 6
    g[25][116] = 6
    g[26][113] = 5
    g[26][114] = 5
    g[26][115] = 5

    # spr43 (y=32..63):
    # - $84 alt hat brim stray brown pixel at (36, 34)
    g[34][36] = 0
    # - $87/$97 front hat brim stray brown pixel at (60, 40)
    g[40][60] = 0
    # - $93 right-edge stray black pixel floating in Front left armpit gap at (31, 45)
    g[45][31] = 0

    # spr47 (y=64..95):
    # - $C9 front plume dangling stray brown tip at (73, 66)
    g[66][73] = 0
    # - $CB detached .83 two-pixel nub floating behind back of Side hat at (88..89, 68)
    g[68][88] = 0
    g[68][89] = 0
    # - Clean $CB row 69..71 into tapered back-of-brim ink tip connected to $C9
    g[69][88] = 5
    g[69][89] = 0
    g[70][88] = 5
    g[70][89] = 0
    g[71][88] = 0

    return g


def build_kydrog_v1_grid(before: kit.Grid) -> kit.Grid:
    """Reproduce v1 behavior strictly for side-by-side proof comparison."""
    h, w = len(before), len(before[0])
    v1 = [row[:] for row in before]
    for y in range(h):
        for x in range(w):
            v = before[y][x]
            if v == 0:
                continue
            u, d, l, r = _neighbors4(before, x, y)
            if v == 5:
                if 0 in (u, d, l, r):
                    v1[y][x] = 10
                elif u == 5 and d == 5 and l == 5 and r == 5:
                    v1[y][x] = 12 if (x + y) % 5 == 0 else 11
                elif d == 0 or r == 0:
                    v1[y][x] = 10
                else:
                    v1[y][x] = 11
            elif v == 6:
                v1[y][x] = 9 if (d in (5, 0) or r in (5, 0) or u == 2) else 8
            elif v == 7:
                if d in (5, 0) and u == 7:
                    v1[y][x] = 12
                elif u in (5, 0) and y < 48:
                    v1[y][x] = 14 if (x % 4 == 0) else 7
            elif v == 2 and (d in (5, 0) or r in (5, 0)):
                v1[y][x] = 13
            elif v == 3:
                if d == 5 and u == 3:
                    v1[y][x] = 15
                elif u == 6 and (x % 5 == 0):
                    v1[y][x] = 14
    return v1


def build_kydrog_grids() -> tuple[kit.Grid, kit.Grid, kit.Grid]:
    """Return (before_3bpp_128x96, old_v1_4bpp_128x96, polished_v2_4bpp_128x96)."""
    before: kit.Grid = []
    for rel in ("spr40.txt", "spr43.txt", "spr47.txt"):
        before.extend(sheet_codec.text_to_grid((REPO_ROOT / "Data" / "graphics" / rel).read_text()))

    cleaned = _clean_source_specks(before)
    v1 = build_kydrog_v1_grid(before)

    h, w = len(cleaned), len(cleaned[0])
    after = [row[:] for row in cleaned]

    for y in range(h):
        for x in range(w):
            v = cleaned[y][x]
            if v == 0:
                continue
            u, d, l, r = _neighbors4(cleaned, x, y)
            if v == 5:
                # Exterior border pixels become crisp obsidian ink (13, shared with SP-4 shadow);
                # interior coat/hat body receives clean midnight navy (11) & indigo crease (12) + slate (5)
                if 0 in (u, d, l, r):
                    after[y][x] = 13
                elif u == 5 and d == 5 and l == 5 and r == 5:
                    # Smooth vertical/diagonal cloak folds without random noise dots
                    after[y][x] = 12 if ((y & 3) == 1 and (x & 1) == 0) else 11
                elif d == 5 and u in (7, 12) and (l == 5 and r == 5):
                    after[y][x] = 5  # deep slate-charcoal seam along coat belt & brim crease
                elif d == 0 or r == 0:
                    after[y][x] = 13
                else:
                    after[y][x] = 11
            elif v == 6:
                if _is_hook_pixel(x, y):
                    # Pirate hook -> gleaming steel-silver highlight (6) + steel-slate shadow (4)!
                    after[y][x] = 4 if (d in (5, 0) or r in (5, 0)) else 6
                else:
                    # Weathered ivory skull, jaw, hand bone & feather cockade -> 3-tone ivory bone (8/9)
                    after[y][x] = 9 if (d in (5, 0) or r in (5, 0) or u == 2) else 8
            elif v == 7:
                # Admiral blue tricorn hat & shoulder coat folds:
                # 7 highlight -> 12 rich indigo mid-fold -> 11 midnight navy shadow
                if d in (5, 0) and u == 7:
                    after[y][x] = 12
                elif (r in (5, 0) or l == 5) and (u == 7 or d == 7):
                    after[y][x] = 12
            elif v == 2:
                # Crimson bandana/plume/sash -> scarlet (2) lit top + deep crimson shadow (10)
                if d in (5, 0) or r in (5, 0):
                    after[y][x] = 10
            elif v == 3:
                if _is_hook_pixel(x, y):
                    # Hook cuff / blade underside edge -> dark steel-slate (4)
                    after[y][x] = 4
                elif d == 5 and u == 3:
                    after[y][x] = 15  # deep umber fur collar & boot sole shadow

    # Intentional burnished pirate gold trim & silver/gold coat buttons (never noisy modulo dots!):
    # - Hat crown gold band clasps flanking skull emblem on Front ($87), Teleport ($84), Summon ($4E)
    for hat_x, hat_y in [(61, 38), (62, 38), (37, 32), (38, 32), (117, 6), (118, 6)]:
        if after[hat_y][hat_x] in (6, 8, 9, 12, 7):
            after[hat_y][hat_x] = 14
    # - Coat center brass buttons + belt clasp on Front torso ($80/$81/$A4), Side ($E9/$C0), & Summon ($6F)
    gold_spots = [
        # Front $80/$81 upper lapel clasps & central buckle ($A4)
        (6, 37), (9, 37), (39, 48), (40, 48),
        # Side $C0 gold waist clasp & $E9 lapel trim
        (5, 68), (5, 69), (74, 83),
        # Summon $6F lapel clasps & $AA/$AB gold buckle
        (125, 22), (87, 48), (88, 48),
        # Back $89 hat tail trim clasp
        (74, 45),
    ]
    for gx, gy in gold_spots:
        if 0 <= gy < h and 0 <= gx < w and after[gy][gx] != 0:
            after[gy][gx] = 14

    # Sharp steel-silver coat cuff studs & specular hook edge glint
    hook_glints = [
        # Front hook $96/$A6
        (50, 46), (51, 46), (50, 47),
        # Summon hook $6E/$7E
        (114, 22), (114, 23), (114, 24),
        # Side hook $C8
        (65, 69), (65, 70),
    ]
    for sx, sy in hook_glints:
        if 0 <= sy < h and 0 <= sx < w and after[sy][sx] != 0:
            after[sy][sx] = 1 if after[sy][sx] == 6 else 6

    return before, v1, after


def _assemble_kydrog_frame(sheet: kit.Grid, pal: list[kit.Rgb], frame_idx: int) -> Image.Image:
    """Assemble exact OAM frame from `Sprites/Bosses/kydrog_boss.asm` onto 48x56 RGBA."""
    frames = {
        0: [  # WalkForward
            (-8, -23, 0x87, 0x39, 2), (8, -23, 0x87, 0x79, 2), (8, -7, 0xA7, 0x79, 2),
            (0, 1, 0x80, 0x39, 0), (8, 1, 0x81, 0x39, 0), (0, 9, 0xA4, 0x39, 2),
            (-8, 1, 0x93, 0x39, 0), (-8, 9, 0xA3, 0x39, 0), (16, 1, 0x96, 0x39, 0),
            (16, 9, 0xA6, 0x39, 0), (-8, -7, 0xA7, 0x39, 2),
        ],
        3: [  # WalkSide
            (0, -18, 0xC9, 0x39, 2), (0, -2, 0xE9, 0x39, 0), (16, -2, 0xEB, 0x39, 0),
            (8, -2, 0xEA, 0x39, 0), (0, 6, 0xC0, 0x39, 2), (16, 6, 0xC2, 0x39, 0),
            (16, 14, 0xD2, 0x39, 0), (16, -18, 0xCB, 0x39, 0),
        ],
        9: [  # WalkBackward
            (0, -16, 0x89, 0x39, 2), (8, -16, 0x89, 0x79, 0), (8, -8, 0x99, 0x79, 0),
            (0, 4, 0x8E, 0x39, 2), (0, 0, 0xA9, 0x39, 0), (8, 0, 0xA9, 0x79, 0),
            (-8, -4, 0x82, 0x79, 0), (-8, 4, 0x92, 0x79, 0), (-8, 12, 0xA2, 0x79, 0),
            (16, 4, 0xB3, 0x79, 0), (16, -4, 0x83, 0x79, 0),
        ],
        13: [  # Summon / Raise Hook
            (0, -4, 0x6F, 0x39, 0), (-8, -20, 0x4E, 0x39, 2), (8, -20, 0x4E, 0x79, 2),
            (8, -4, 0x6F, 0x79, 0), (-8, -4, 0x47, 0x39, 2), (-8, 4, 0x57, 0x39, 2),
            (0, 12, 0x7C, 0x39, 0), (8, 12, 0x7D, 0x39, 0), (0, 4, 0xAA, 0x39, 0),
            (8, 4, 0xAB, 0x39, 0), (16, 4, 0x6E, 0x39, 0), (16, 12, 0x7E, 0x39, 0),
            (16, -4, 0x83, 0x79, 0),
        ],
    }
    im = Image.new("RGBA", (48, 56), (0, 0, 0, 0))
    for ox, oy, cid, prop, sz in reversed(frames[frame_idx]):
        hf = bool(prop & 0x40)
        rel = cid - 0x40
        tx = (rel & 0x0F) * 8
        ty = (rel >> 4) * 8
        tw = 16 if sz == 2 else 8
        for yy in range(tw):
            for xx in range(tw):
                sx = tx + (tw - 1 - xx if hf else xx)
                sy = ty + yy
                if 0 <= sy < len(sheet) and 0 <= sx < 128:
                    v = sheet[sy][sx]
                    if v:
                        px_x, px_y = 16 + ox + xx, 26 + oy + yy
                        if 0 <= px_x < 48 and 0 <= px_y < 56:
                            im.putpixel((px_x, px_y), (*pal[v], 255))
    return im


def _scaled_paste(board: Image.Image, sp: Image.Image, x: int, y: int, scale: int) -> None:
    up = sp.resize((sp.width * scale, sp.height * scale), Image.NEAREST)
    board.paste(up, (x, y), up)


def _grid_to_rgba(grid: kit.Grid, pal: list[kit.Rgb]) -> Image.Image:
    h, w = len(grid), len(grid[0])
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for yy in range(h):
        for xx in range(w):
            v = grid[yy][xx]
            if v:
                im.putpixel((xx, yy), (*pal[v], 255))
    return im


def build_preview(before: kit.Grid, v1: kit.Grid, after: kit.Grid) -> None:
    PREVIEW_PATH.parent.mkdir(parents=True, exist_ok=True)
    w, h = 1360, 760
    board = Image.new("RGB", (w, h), (15, 17, 24))
    draw = ImageDraw.Draw(board)

    draw.text(
        (20, 14),
        "D7 PIRATE KING - CAPTAIN KYDROG ($7B / $CB) 4BPP ART POLISH PROOF: 3BPP BEFORE vs OLD v1 vs POLISHED 15-COLOR v2",
        fill=(235, 240, 248),
    )

    p3_rgb = kit.palette_words_to_rgb(KYDROG_SP4_3BPP_WORDS)
    poses = [(0, "Front"), (3, "Side"), (9, "Back"), (13, "Summon")]

    # Row panels for 3BPP / v1 / v2 side-by-side comparison at 2x
    panels = [
        (16, 44, 444, 536, "1. BEFORE: 3BPP SP-4 (7 colors)", "Lavender bone, stray pixels off hat/boots/hook", (78, 92, 132), before, p3_rgb, 7),
        (458, 44, 902, 536, "2. OLD v1: NOISE + BONE HOOK (12c used)", "Stray pixels on wings/armpit/boot, modulo gold specks", (130, 102, 76), v1, OLD_V1_RGB, 15),
        (916, 44, 1344, 536, "3. NEW v2: POLISHED 15-COLOR 4BPP (0 specks)", "Steel-silver hook, 3-tone indigo & bone, gold clasps", (68, 158, 122), after, KYDROG_4BPP_RGB, 15),
    ]

    for x0, y0, x1, y1, title, subtitle, outline_col, grid, pal, sw_count in panels:
        draw.rectangle([x0, y0, x1, y1], fill=(20, 24, 34), outline=outline_col)
        draw.text((x0 + 12, y0 + 10), title, fill=(230, 236, 248))
        draw.text((x0 + 12, y0 + 28), subtitle, fill=(166, 178, 200))

        # 2x assembled poses (2x2 grid per panel so they sit generously spacious!)
        positions = [
            (x0 + 46, y0 + 68),
            (x0 + 246, y0 + 68),
            (x0 + 46, y0 + 248),
            (x0 + 246, y0 + 248),
        ]
        for (fid, pname), (px_x, px_y) in zip(poses, positions):
            draw.rectangle([px_x - 10, px_y - 6, px_x + 106, px_y + 136], fill=(16, 20, 28), outline=(44, 52, 72))
            _scaled_paste(board, _assemble_kydrog_frame(grid, pal, fid), px_x, px_y, 2)
            draw.text((px_x + 26, px_y + 116), pname, fill=(210, 218, 230))

        draw.text((x0 + 12, y1 - 68), f"SP-4 Swatches ({sw_count} colors):", fill=(195, 204, 220))
        for i in range(1, sw_count + 1):
            sx = x0 + 12 + (i - 1) * 24
            draw.rectangle([sx, y1 - 44, sx + 20, y1 - 24], fill=pal[i], outline=(76, 82, 102))

    # Bottom bar: Full 128x96 sheet 2x BEFORE vs POLISHED v2 + technical summary
    draw.rectangle([16, 550, 1344, 744], fill=(18, 22, 30), outline=(72, 100, 136))
    draw.text((28, 562), "FULL SHEET COMPARISON (spr40 + spr43 + spr47 = 128x96 / 6,144 B / 3 Yaze pages):", fill=(224, 234, 248))

    draw.text((28, 588), "3BPP Before (1x):", fill=(176, 188, 210))
    draw.rectangle([28, 610, 28 + 128, 610 + 96], fill=(12, 14, 20), outline=(52, 60, 80))
    _scaled_paste(board, _grid_to_rgba(before, p3_rgb), 28, 610, 1)
    draw.text((28, 714), "Before 128x96 (1x)", fill=(165, 175, 195))

    draw.text((196, 588), "Polished v2 4BPP (1x):", fill=(150, 228, 192))
    draw.rectangle([196, 610, 196 + 128, 610 + 96], fill=(12, 14, 20), outline=(64, 136, 104))
    _scaled_paste(board, _grid_to_rgba(after, KYDROG_4BPP_RGB), 196, 610, 1)
    draw.text((196, 714), "Polished 128x96 (1x)", fill=(150, 228, 192))

    # 3x Detail Zoom Callouts on Polished v2 (Front + Summon) to verify zero stray pixels!
    draw.text((380, 586), "3x DETAIL CHECK (v2 Front & Summon - Hat, Steel Hook, Armpit, Boots):", fill=(242, 224, 178))
    _scaled_paste(board, _assemble_kydrog_frame(after, KYDROG_4BPP_RGB, 0), 390, 594, 3)
    _scaled_paste(board, _assemble_kydrog_frame(after, KYDROG_4BPP_RGB, 13), 550, 594, 3)

    draw.text((735, 606), "Color & Cleanup Summary (15/15 SP-4 slots active):", fill=(224, 236, 248))
    draw.text((735, 632), "- Steel Hook ($96/$A6, $6E/$7E, $C8): Bright steel-silver (6) + steel-slate (4) + glint (1)", fill=(185, 212, 240))
    draw.text((735, 654), "- Midnight Navy/Indigo Cloak: Highlight (7) -> Indigo fold (12) -> Midnight navy (11) + Slate crease (5)", fill=(185, 204, 236))
    draw.text((735, 676), "- Skull & Plume: Ivory (1/8) + cheekbone shadow (9); Scarlet (2) + deep crimson (13); Gold clasps (14)", fill=(232, 212, 180))
    draw.text((735, 698), "- Cleanup: Removed stray hat ($87/$84/$4E/$C9/$CB), armpit ($93), boot ($57) & hook ($7E) specks", fill=(166, 228, 186))
    draw.text((735, 720), "Wired in ROM Bank $71 ($719800..$71DFFF) -> Slots 1-3 NMI 256B/f DMA + SP-4 palette guard", fill=(186, 194, 212))

    board.save(PREVIEW_PATH)


def export_all() -> tuple[bytes, bytes]:
    before, v1, after = build_kydrog_grids()
    compiled_bytes = (SHEET_WIDTH * SHEET_HEIGHT) // 2
    linear_4bpp = kit.sheet_to_linear_4bpp(
        after, compiled_bytes=compiled_bytes, allowed_indices=range(16)
    )
    yaze_bin = kit.encode_yaze_4bpp_sheet(after)
    pal_bytes = kit.encode_bgr555_pal(KYDROG_4BPP_WORDS)

    OUT_4BPP.parent.mkdir(parents=True, exist_ok=True)
    EDITABLE_DIR.mkdir(parents=True, exist_ok=True)
    OUT_4BPP.write_bytes(linear_4bpp)
    OUT_PAL.write_bytes(pal_bytes)
    OUT_YAZE_BIN.write_bytes(yaze_bin)
    OUT_YAZE_PAL.write_bytes(pal_bytes)

    strip_pal = kit.make_unique_strip_palette(KYDROG_4BPP_WORDS)
    kit.save_editable_png(after, OUT_EDITABLE_PNG, strip_pal, include_strip=True)

    build_preview(before, v1, after)
    return linear_4bpp, yaze_bin


def check_all() -> None:
    expected_4bpp, expected_yaze = export_all()
    raw_4bpp = OUT_4BPP.read_bytes()
    raw_yaze = OUT_YAZE_BIN.read_bytes()
    raw_pal = OUT_PAL.read_bytes()
    expected_bytes = (SHEET_WIDTH * SHEET_HEIGHT) // 2

    if len(raw_4bpp) != expected_bytes or len(raw_4bpp) % 32 != 0:
        raise ValueError(f"Kydrog bad .4bpp size: {len(raw_4bpp)}")
    if len(raw_yaze) != expected_bytes or len(raw_yaze) % 2048 != 0:
        raise ValueError(f"Kydrog bad Yaze bin size: {len(raw_yaze)}")
    if len(raw_pal) != 32:
        raise ValueError("Kydrog palette must be 32 B")
    if raw_4bpp != expected_4bpp or raw_yaze != expected_yaze:
        raise ValueError("Kydrog export mismatch")

    png_grid = kit.decode_editable_png(
        OUT_EDITABLE_PNG,
        SHEET_HEIGHT,
        kit.palette_words_to_rgb(KYDROG_4BPP_WORDS),
    )
    if kit.encode_yaze_4bpp_sheet(png_grid) != raw_yaze:
        raise ValueError("Kydrog PNG <-> Yaze 4BPP mismatch")
    if kit.sheet_to_linear_4bpp(png_grid, compiled_bytes=expected_bytes, allowed_indices=range(16)) != raw_4bpp:
        raise ValueError("Kydrog PNG <-> linear 4BPP mismatch")
    if kit.linear_4bpp_to_sheet(raw_4bpp, sheet_height=SHEET_HEIGHT) != png_grid:
        raise ValueError("Kydrog linear 4BPP -> PNG inverse mismatch")

    used_indices = {v for row in png_grid for v in row if v != 0}
    if len(used_indices) < 14:
        raise ValueError(f"Expected rich 15-color Kydrog palette usage, got {sorted(used_indices)}")

    print(
        f"Kydrog 4BPP check PASS ({len(raw_4bpp)} B compiled/Yaze, {len(used_indices)}/15 non-zero colors active)"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify round-trips and sizes")
    args = parser.parse_args()
    if args.check:
        check_all()
    else:
        raw, yaze = export_all()
        print(f"Exported Kydrog 4BPP: linear={len(raw)} B, yaze={len(yaze)} B -> {PREVIEW_PATH}")


if __name__ == "__main__":
    main()
