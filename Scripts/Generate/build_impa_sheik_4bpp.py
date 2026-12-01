#!/usr/bin/env python3
"""Generate authentic 1:1 Minish Cap Sheik-style Impa 4BPP sheet & proof board.

Preserves faithful 1:1 pixel detail directly from `Sheik (The Minish Cap-Style).png`
(`JoshR_691`) — keeping mask folds, tunic pleats, shoulder wraps, boots, Sheikah
chest crest, hair lock detail, and sharp expressive eyes intact — mapped onto
`lw_sp4_universal` (`0..15`, forbidden `{8, 9, 13}` unused) using `mc_lw_sp4_style.py`
(`1px #292929` perimeter outline + crisp internal value separation matching MC Link
and Wayward NPCs).

Outputs:
  - Data/graphics/npcs/impa_4bpp.4bpp (128x64 = 4,096 B = 128 8x8 tiles)
  - Data/graphics/npcs/impa_4bpp_editable.png (128x72 indexed PNG w/ 8px palette strip)
  - Data/graphics/npcs/impa_4bpp_yaze_palette.pal (32 B BGR555)
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import sys
from typing import Sequence

from PIL import Image, ImageDraw, ImageFont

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
    linear_4bpp_to_sheet,
    make_unique_strip_palette,
    new_grid,
    palette_words_to_rgb,
    save_editable_png,
)

MC_SHEIK_PNG = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/organized/minish-cap/sprites/custom_mc_sheets/"
    "Custom _ Edited - The Legend of Zelda Customs - Sheik - Sheik (The Minish Cap-Style).png"
)
SPR64_PNG = REPO_ROOT / "Data/graphics/spr64.png"
ZELDA_4BPP = REPO_ROOT / "Data/graphics/npcs/zelda_hybrid_4bpp.4bpp"
MC_LINK_4BPP = REPO_ROOT / "Data/graphics/link/mc_link_sheet.4bpp"
WAYWARD_W1_4BPP = REPO_ROOT / "Data/graphics/npcs/wayward_wave1.4bpp"
OLD_IMPA_4BPP = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-worktrees/"
    "agy-4bpp-impa-cats-deku-20261127/Data/graphics/npcs/impa_4bpp.4bpp"
)
OLD_ZELDA_4BPP = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-worktrees/"
    "agy-4bpp-impa-cats-deku-20261127/Data/graphics/npcs/zelda_hybrid_4bpp.4bpp"
)

OUT_NPC_DIR = REPO_ROOT / "Data/graphics/npcs"
DEFAULT_PROOF_PATH = Path(
    "/Users/scawful/.gemini/antigravity/brain/59fa44d7-c7e9-4216-b0c5-9723deaa62f9/media/"
    "impa_mc_sheik_4bpp_preview.png"
)

LW_SP4_WORDS = list(BUILTIN_PALETTES_BGR555["lw_sp4_universal"])
LW_SP4_RGB = palette_words_to_rgb(LW_SP4_WORDS)
LW_SP4_ALLOWED = (0, 1, 2, 3, 4, 5, 6, 7, 10, 11, 12, 14, 15)
LW_SP4_FORBIDDEN = {8, 9, 13}

MC_SHEIK_BG = (194, 223, 255)

# Faithful 1:1 JoshR_691 MC Sheik RGB -> Universal LW SP4 mapping aligned to `mc_lw_sp4_style.py`:
#   1  #FFFFFF  white cowl highlight, face mask & eye sclera
#   2  #DE6262  bright coral-red Sheikah chest emblem
#   3  #B46229  warm umber hair shadow & skin/bandage shade
#   4  #F6A46A  warm peach skin highlight & midtone
#   5  #292929  crisp 1px charcoal perimeter outline, brows & dark boot/hair creases
#   6  #B494FF  cool periwinkle-silver cowl wrap shadow, collar folds & bright crest rim
#   7  #5273CD  royal indigo-blue tunic, boots, iris & emblem field
#   10 #CD3118  deep crimson Sheikah crest shade
#   14 #FFD539  luminous blonde-gold hair highlight & lyre highlight
#   15 #BD8B20  warm antique gold hair midtone & lyre midtone
MC_SHEIK_1TO1_LUT: dict[tuple[int, int, int], int] = {
    (0, 0, 0): 5,
    (104, 54, 25): 5,
    (112, 112, 120): 7,   # interior cowl/collar crease -> 7 (outer perimeter re-inked to 5 below!)
    (248, 248, 248): 1,
    (216, 216, 224): 1,   # bright silver-white mask/cowl stays crisp white (like mc_lw_sp4_style)
    (168, 168, 176): 6,   # soft cloth fold shading -> periwinkle-silver 6
    (112, 216, 248): 6,   # bright Sheikah crest rim
    (80, 160, 248): 7,    # royal blue Sheikah crest backdrop / tunic sheen
    (40, 72, 160): 7,     # royal indigo tunic & boots
    (16, 16, 112): 5,     # deep navy tunic fold / dark boot shadow (or 7 where interior)
    (218, 31, 32): 2,     # crimson Sheikah chest teardrop
    (72, 88, 232): 7,     # sharp expressive blue iris (matches Malon/Zelda/JoshR_691)
    (255, 224, 182): 4,   # bright warm peach skin / arm highlight
    (209, 170, 130): 4,   # warm peach skin midtone (arm bandages differentiate via adjacent 3/5)
    (156, 110, 55): 3,    # warm umber hair/bandage shade
    (255, 251, 0): 14,    # blonde hair & golden lyre highlight
    (218, 162, 70): 15,   # blonde hair & golden lyre midtone
}


def _extract_mc_sheik_1to1(donor: Image.Image, box: tuple[int, int, int, int]) -> Grid:
    """Extract a 1:1 pixel-faithful pose from JoshR_691's MC Sheik sheet using mc_lw_sp4_style."""
    sub = donor.convert("RGBA").crop(box)
    w, h = sub.size
    px = sub.load()
    grid = new_grid(w, h, 0)
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 128 or (r, g, b) == MC_SHEIK_BG:
                continue
            if (r, g, b) in MC_SHEIK_1TO1_LUT:
                v = MC_SHEIK_1TO1_LUT[(r, g, b)]
            else:
                v = mc_style.quant_mc_lw_sp4_pixel(r, g, b, allow_greens=False)
            # Differentiate warm forearm wrap midtone (209,170,130) on torso rows (>= 13)
            # so arm bandages keep crisp 2-tone depth while face stays warm peach (4).
            if (r, g, b) == (209, 170, 130) and y >= 13:
                v = 3
            grid[y][x] = v

    # Preserve JoshR_691's mask/collar internal fold contrast (216,216,224 vs 248,248,248)
    # where (216,216,224) borders dark crease (112,112,120) or shadow (168,168,176) on cowl/sash:
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if (r, g, b) == (216, 216, 224):
                # Keep mask folds (y=10..12) and cowl brim (y=1..5) crisp white vs soft fold 6
                if y in (1, 2, 11, 13, 18):
                    has_248 = any(
                        0 <= x + dx < w and 0 <= y + dy < h and px[x + dx, y + dy][:3] == (248, 248, 248)
                        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))
                    )
                    if has_248:
                        grid[y][x] = 6

    # Apply material-aware selective outlining (`sel-out`) matching MC Link & Malon:
    # - top cowl/mask crown steps softly via silver-periwinkle (6) / royal indigo (7)
    # - warm face/ears/forearm wraps use warm umber (3) on lit/side edges
    # - blonde hair locks use antique gold (15) / umber (3)
    # - boots, soles & undersides retain #292929 (5); eyes & brows stay protected
    protect_eyes: set[tuple[int, int]] = set()
    for y in range(6, min(12, h)):
        for x in range(w):
            if grid[y][x] in (5, 7) and any(
                0 <= x + dx < w and 0 <= y + dy < h and grid[y + dy][x + dx] in (1, 4)
                for dx, dy in ((-1, 0), (1, 0), (0, 1), (0, -1))
            ):
                protect_eyes.add((x, y))

    # Keep crisp #292929 (5) body/torso/tunic/boots outlines ("could use a little more black"),
    # tapering sel-out gently ONLY on the top 38% cowl crown & hair edges.
    sel = mc_style.selective_accent_outline(
        grid,
        protect_coords=protect_eyes,
        head_fraction=0.38,
        soften_internal_seams=False,
        keep_bottom_charcoal_rows=4,
    )
    # Give crimson Sheikah chest crest a soft deep-crimson shadow (10) on lower chest pixel
    for y in range(13, min(19, h)):
        for x in range(1, w - 1):
            if sel[y][x] == 2 and y + 1 < h and sel[y + 1][x] in (5, 7):
                if y == 17:
                    sel[y][x] = 10
    return sel


def _crop_to_16x16(pose: Grid, y0: int, y1: int, *, align_bottom: bool = False) -> Grid:
    """Slice a 16x16 Follower-compatible Head or Body block cleanly from a 1:1 MC Sheik pose."""
    ph, pw = len(pose), len(pose[0])
    out = new_grid(16, 16, 0)
    slice_h = min(16, y1 - y0)
    dx = (16 - pw) // 2
    dy = (16 - slice_h) if align_bottom else (1 if slice_h <= 14 else 0)
    for yy in range(slice_h):
        sy = y0 + yy
        if not (0 <= sy < ph):
            continue
        for xx in range(pw):
            tx = dx + xx
            if 0 <= tx < 16:
                v = pose[sy][xx]
                if v != 0:
                    out[dy + yy][tx] = v
    return out


def _make_emotive_head(head_down: Grid) -> Grid:
    """Create closed-eye focus expression on the faithful 1:1 Down head block."""
    out = [row[:] for row in head_down]
    for y in range(6, 10):
        for x in range(3, 13):
            if out[y][x] in (1, 7) and y == 8:
                out[y][x] = 5
    return out


def _blit_centered(sheet: Grid, sprite: Grid, cell_x: int, cell_y: int, cell_w: int = 24, cell_h: int = 24) -> None:
    sh, sw = len(sprite), len(sprite[0])
    dx = (cell_w - sw) // 2
    dy = cell_h - sh
    for y in range(sh):
        for x in range(sw):
            v = sprite[y][x]
            if v != 0:
                sheet[cell_y + dy + y][cell_x + dx + x] = v


def _tuck_side_profile_mask(pose: Grid) -> Grid:
    """Tuck Impa's side-profile face wrap flush against cheek/chin (no protruding beak or hard outline)."""
    out = [row[:] for row in pose]
    h, w = len(out), len(out[0])
    if w == 14 and h == 24:
        # Rows 10..13 on left-facing profile: remove protruding x=0 beak & hard 5 mask outline
        out[10][0] = 0
        out[10][1] = 6
        out[11][0] = 0
        out[11][1] = 6
        out[11][2] = 1
        out[12][0] = 0
        out[12][1] = 0
        out[12][2] = 6
        out[13][1] = 0
        out[13][2] = 0
        out[13][3] = 6
    return out


def _round_up_pose_hips(pose: Grid, *, is_walk: bool = False) -> Grid:
    """Round square lower-hip corners inward 1px on Back (Up/WalkU) poses for natural chibi curve."""
    out = [row[:] for row in pose]
    h, w = len(out), len(out[0])
    if not is_walk and w == 16 and h == 22:
        # Row 19: taper outer square corners (x=3,12 -> 0) & curve indigo hem softly; Row 20: align legs over x=4..5, 10..11
        out[19][3] = 0
        out[19][4] = 5
        out[19][5] = 7
        out[19][10] = 7
        out[19][11] = 5
        out[19][12] = 0
        out[20][3] = 0
        out[20][4] = 5
        out[20][11] = 5
        out[20][12] = 0
    elif is_walk and w == 14 and h == 23:
        # Taper left square butt/hip corner inward at y=19..20 while keeping stepping left boot intact
        out[19][2] = 0
        out[19][3] = 5
        out[19][4] = 7
        out[20][2] = 0
        out[20][3] = 5
        out[19][11] = 0
    return out


def build_impa_sheik_sheet() -> tuple[Grid, bytes, dict[str, tuple[int, int, int, int]]]:
    donor = Image.open(MC_SHEIK_PNG)
    sheet = new_grid(128, 64, 0)

    # Faithful 1:1 extractions directly from JoshR_691's MC Sheik sheet
    down_idle = _extract_mc_sheik_1to1(donor, (16, 2, 32, 24))      # 16x22
    down_walk1 = _extract_mc_sheik_1to1(donor, (1, 1, 15, 24))      # 14x23
    down_walk2 = _extract_mc_sheik_1to1(donor, (33, 1, 47, 24))     # 14x23
    up_idle = _round_up_pose_hips(_extract_mc_sheik_1to1(donor, (16, 27, 32, 49)), is_walk=False)       # 16x22
    up_walk1 = _round_up_pose_hips(_extract_mc_sheik_1to1(donor, (1, 26, 15, 49)), is_walk=True)       # 14x23
    side_idle = _tuck_side_profile_mask(_extract_mc_sheik_1to1(donor, (16, 75, 30, 99)))     # 14x24
    side_walk1 = _tuck_side_profile_mask(_extract_mc_sheik_1to1(donor, (1, 75, 15, 99)))     # 14x24
    harp_ready = _extract_mc_sheik_1to1(donor, (1, 100, 18, 122))    # 17x22
    harp_cast = _extract_mc_sheik_1to1(donor, (19, 100, 40, 122))    # 21x22
    harp_strum = _extract_mc_sheik_1to1(donor, (41, 100, 60, 122))   # 19x22

    # Row 0 ($00-$0E): Follower/Sprite slot-compatible 16x16 Head/Body pieces
    # sliced 1:1 from the faithful MC Sheik sprites
    row0_blocks = [
        _crop_to_16x16(down_idle, 0, 13, align_bottom=False),     # $00 head_down
        _crop_to_16x16(up_idle, 0, 13, align_bottom=False),       # $02 head_up
        _crop_to_16x16(side_idle, 0, 14, align_bottom=False),     # $04 head_side
        _crop_to_16x16(side_idle, 11, 24, align_bottom=True),     # $06 body_side_1
        _crop_to_16x16(side_walk1, 11, 24, align_bottom=True),    # $08 body_side_2
        _crop_to_16x16(down_idle, 10, 22, align_bottom=True),     # $0A body_down
        _crop_to_16x16(up_idle, 10, 22, align_bottom=True),       # $0C body_up
        _make_emotive_head(_crop_to_16x16(down_idle, 0, 13, align_bottom=False)),  # $0E head_down_emotive
    ]
    for col, blk in enumerate(row0_blocks):
        ox = col * 16
        for y in range(16):
            for x in range(16):
                sheet[y][ox + x] = blk[y][x]

    # Rows 1..3 (y=16..63): Two 24px-tall tile-aligned bands (5 x 24x24 cells each)
    poses: list[tuple[str, Grid, int, int]] = [
        ("down_idle", down_idle, 0, 16),
        ("down_walk_1", down_walk1, 24, 16),
        ("up_idle", up_idle, 48, 16),
        ("up_walk_1", up_walk1, 72, 16),
        ("side_idle", side_idle, 96, 16),
        ("side_walk_1", side_walk1, 0, 40),
        ("harp_cast", harp_cast, 24, 40),
        ("harp_ready", harp_ready, 48, 40),
        ("down_walk_2", down_walk2, 72, 40),
        ("harp_strum", harp_strum, 96, 40),
    ]
    pose_boxes: dict[str, tuple[int, int, int, int]] = {}
    for name, grid, cx, cy in poses:
        _blit_centered(sheet, grid, cx, cy)
        pose_boxes[name] = (cx, cy, 24, 24)

    for y, row in enumerate(sheet):
        for x, v in enumerate(row):
            if v in LW_SP4_FORBIDDEN:
                raise ValueError(f"Forbidden LW SP4 index {v} at ({x},{y})")

    raw = encode_yaze_4bpp_sheet(sheet)
    return sheet, raw, pose_boxes


def save_impa_bundle(sheet: Grid, raw_4bpp: bytes) -> dict[str, str | int]:
    OUT_NPC_DIR.mkdir(parents=True, exist_ok=True)
    pal_bytes = encode_bgr555_pal(LW_SP4_WORDS)
    strip_pal = make_unique_strip_palette(LW_SP4_WORDS, preferred_indices=LW_SP4_ALLOWED)

    p_4bpp = OUT_NPC_DIR / "impa_4bpp.4bpp"
    p_png = OUT_NPC_DIR / "impa_4bpp_editable.png"
    p_pal = OUT_NPC_DIR / "impa_4bpp_yaze_palette.pal"

    p_4bpp.write_bytes(raw_4bpp)
    save_editable_png(sheet, p_png, strip_pal, include_strip=True)
    p_pal.write_bytes(pal_bytes)

    return {
        "4bpp_path": str(p_4bpp),
        "bytes": len(raw_4bpp),
        "sha256": hashlib.sha256(raw_4bpp).hexdigest(),
    }


def _grid_to_rgba(grid: Grid, *, scale: int = 1, pal_rgb: Sequence[tuple[int, int, int]] = LW_SP4_RGB) -> Image.Image:
    h, w = len(grid), len(grid[0])
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = im.load()
    for y in range(h):
        for x in range(w):
            v = grid[y][x]
            if v != 0:
                px[x, y] = pal_rgb[v] + (255,)
    if scale > 1:
        im = im.resize((w * scale, h * scale), Image.Resampling.NEAREST)
    return im


def _crop_grid(grid: Grid, x0: int, y0: int, w: int, h: int) -> Grid:
    return [row[x0 : x0 + w] for row in grid[y0 : y0 + h]]


def _render_mc_link_down_rgba(scale: int = 4) -> Image.Image:
    raw = MC_LINK_4BPP.read_bytes()
    tiles = linear_4bpp_to_sheet(raw, sheet_height=(len(raw) // 64))
    pal_rgb = palette_words_to_rgb(BUILTIN_PALETTES_BGR555["sp7_green_mail"])
    im = Image.new("RGBA", (16, 24), (0, 0, 0, 0))
    ipx = im.load()
    for y in range(16):
        for x in range(16):
            c = tiles[16 + y][48 + x]
            if c != 0:
                ipx[x, min(23, y + 8)] = pal_rgb[c] + (255,)
    for y in range(16):
        for x in range(16):
            c = tiles[y][48 + x]
            if c != 0:
                ipx[x, y] = pal_rgb[c] + (255,)
    return im.resize((16 * scale, 24 * scale), Image.Resampling.NEAREST)


def _render_wayward_malon_rgba(scale: int = 4) -> Image.Image:
    """Extract Wayward NPC (Malon) cleanly from wayward_wave1.4bpp."""
    import build_wayward_npcs_art as w1  # noqa: E402

    g_w1 = w1.decode_rom_blocks(WAYWARD_W1_4BPP.read_bytes())
    malon = _crop_grid(g_w1, 64, 0, 16, 16) + _crop_grid(g_w1, 96, 16, 16, 8)
    return _grid_to_rgba(malon, scale=scale)


def _assemble_row0_follower(row0_grid: Grid, head_idx: int, body_idx: int) -> Grid:
    out = new_grid(24, 26, 0)
    bx0 = body_idx * 16
    for y in range(16):
        for x in range(16):
            v = row0_grid[y][bx0 + x]
            if v != 0:
                out[10 + y][4 + x] = v
    hx0 = head_idx * 16
    for y in range(16):
        for x in range(16):
            v = row0_grid[y][hx0 + x]
            if v != 0:
                out[y][4 + x] = v
    return out


def build_proof_board(impa_sheet: Grid, pose_boxes: dict[str, tuple[int, int, int, int]], out_path: Path) -> None:
    donor = Image.open(MC_SHEIK_PNG).convert("RGBA")
    spr64_im = Image.open(SPR64_PNG)
    spx = spr64_im.load()
    spr64_grid = [[spx[x, y] for x in range(128)] for y in range(32)]

    zelda_grid = decode_yaze_4bpp_sheet(ZELDA_4BPP.read_bytes(), 128)
    old_zelda_grid = decode_yaze_4bpp_sheet(OLD_ZELDA_4BPP.read_bytes(), 128) if OLD_ZELDA_4BPP.is_file() else zelda_grid
    old_impa_grid = decode_yaze_4bpp_sheet(OLD_IMPA_4BPP.read_bytes(), 64) if OLD_IMPA_4BPP.is_file() else spr64_grid

    canvas = Image.new("RGBA", (1508, 960), (18, 22, 32, 255))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()

    def _txt(x: int, y: int, s: str, col=(236, 242, 250)) -> None:
        draw.text((x, y), s, fill=col, font=font)

    def _box(x0: int, y0: int, x1: int, y1: int, fill=(26, 32, 44, 255), outline=(64, 78, 108, 255)) -> None:
        draw.rectangle([x0, y0, x1, y1], fill=fill, outline=outline, width=1)

    _txt(20, 12, "IMPA & ZELDA 4BPP: MC SHEIK IMPA (impa_4bpp.4bpp) + WHITE-EYE / FACE-DETAIL ZELDA COMPARISON", (255, 224, 130))
    _txt(20, 28, "Feedback polish: Impa side mask tucked flush (no beak/hard outline), Back/Up hip curve rounded; Zelda white eye sclera (1) + face detail restored & compared vs earlier hybrid", (180, 198, 224))

    # LW SP4 Palette Bar
    _box(20, 48, 1488, 90)
    _txt(30, 58, "LW SP4 PAL:", (205, 215, 232))
    for idx in range(16):
        r, g, b = LW_SP4_RGB[idx]
        is_forb = idx in LW_SP4_FORBIDDEN
        sx = 124 + idx * 76
        draw.rectangle([sx, 54, sx + 64, 74], fill=(r, g, b, 255), outline=(225, 95, 95) if is_forb else (120, 134, 156))
        tcol = (242, 242, 242) if (r + g + b) < 380 else (18, 18, 18)
        draw.text((sx + 6, 58), f"{idx:X}{'*' if is_forb else ''}", fill=tcol, font=font)
        draw.text((sx + 4, 77), f"#{r:02X}{g:02X}{b:02X}", fill=(210, 110, 110) if is_forb else (150, 162, 180), font=font)

    # Col 1: 3BPP Before + Donor MC Sheik
    _box(20, 102, 430, 496, outline=(120, 96, 86))
    _txt(32, 112, "1. BEFORE (3BPP spr64) + 1:1 MC SHEIK DONOR", (235, 180, 160))
    draw.rectangle([32, 140, 416, 188], fill=(38, 44, 58, 255), outline=(88, 96, 116, 255))
    s64_3x = _grid_to_rgba(spr64_grid[:16], scale=3)
    canvas.paste(s64_3x, (32, 140), s64_3x)
    for i, (lbl, h_i, b_i) in enumerate((("3BPP D", 0, 5), ("3BPP U", 1, 6), ("3BPP S", 2, 3))):
        sp = _assemble_row0_follower(spr64_grid, h_i, b_i)
        px = 40 + i * 124
        draw.rectangle([px, 200, px + 108, 290], fill=(56, 110, 48, 255), outline=(76, 98, 80, 255))
        s3 = _grid_to_rgba(sp, scale=3)
        canvas.paste(s3, (px + 18, 206), s3)
        _txt(px + 28, 294, lbl, (210, 215, 225))

    _txt(32, 322, "Donor (JoshR_691 MC Sheik, 3x):", (160, 215, 255))
    for i, (lbl, box) in enumerate((
        ("Down", (16, 2, 32, 24)),
        ("Up", (16, 27, 32, 49)),
        ("Side", (16, 75, 30, 99)),
        ("Harp", (19, 100, 40, 122)),
    )):
        sub = donor.crop(box)
        spx = sub.load()
        for yy in range(sub.height):
            for xx in range(sub.width):
                if spx[xx, yy][:3] == MC_SHEIK_BG:
                    spx[xx, yy] = (0, 0, 0, 0)
        up = sub.resize((sub.width * 3, sub.height * 3), Image.Resampling.NEAREST)
        dx = 36 + i * 96
        draw.rectangle([dx, 342, dx + 84, 426], fill=(42, 52, 72, 255), outline=(74, 92, 124, 255))
        canvas.paste(up, (dx + (84 - up.width) // 2, 422 - up.height), up)
        _txt(dx + 22, 434, lbl, (190, 215, 240))

    # Col 2: Old Mistake
    _box(446, 102, 740, 496, outline=(168, 86, 86))
    _txt(458, 112, "2. OLD MISTAKE (Rejected v1)", (255, 138, 138))
    _txt(458, 134, "Nursemaid base (wrong silhouette):", (220, 175, 175))
    for i, (lbl, (cx, cy)) in enumerate((
        ("Old Down", (0, 32)), ("Old Up", (32, 32)),
        ("Old Side", (64, 32)), ("Old Sage", (96, 32)),
    )):
        bx = 464 + (i % 2) * 132
        by = 160 + (i // 2) * 144
        draw.rectangle([bx, by, bx + 118, by + 132], fill=(56, 110, 48, 255), outline=(120, 74, 74, 255))
        cell = _crop_grid(old_impa_grid, cx, cy, 32, 32)
        c3 = _grid_to_rgba(cell, scale=3)
        canvas.paste(c3, (bx + 11, by + 18), c3)
        _txt(bx + 26, by + 112, lbl, (240, 200, 200))

    # Col 3: Faithful 1:1 MC Sheik Impa
    _box(756, 102, 1360, 496, outline=(86, 172, 128))
    _txt(768, 112, "3. FAITHFUL 1:1 MC SHEIK IMPA (impa_4bpp.4bpp | 4,096 B)", (145, 245, 190))
    _txt(768, 134, "Row 0 ($00-$0E) Follower 16x16 Compatibility (3x):", (175, 232, 200))
    draw.rectangle([768, 152, 1152, 200], fill=(38, 46, 60, 255), outline=(86, 148, 118, 255))
    r0_3x = _grid_to_rgba(impa_sheet[:16], scale=3)
    canvas.paste(r0_3x, (768, 152), r0_3x)
    for i, (lbl, h_i, b_i) in enumerate((("R0 D", 0, 5), ("R0 S", 2, 3))):
        sp = _assemble_row0_follower(impa_sheet, h_i, b_i)
        draw.rectangle([1176 + i * 82, 152, 1250 + i * 82, 230], fill=(58, 122, 50, 255), outline=(86, 148, 118, 255))
        s2 = _grid_to_rgba(sp, scale=2)
        canvas.paste(s2, (1188 + i * 82, 166), s2)
        _txt(1196 + i * 82, 214, lbl, (235, 248, 240))

    _txt(768, 242, "Rows 1..3 Faithful 1:1 MC Sheik Poses (3x):", (175, 232, 200))
    for i, (lbl, key) in enumerate((
        ("Down", "down_idle"),
        ("Up", "up_idle"),
        ("Side", "side_idle"),
        ("Harp Cast", "harp_cast"),
        ("Harp Ready", "harp_ready"),
    )):
        px, py, pw, ph = pose_boxes[key]
        cell = _crop_grid(impa_sheet, px, py, pw, ph)
        bx = 768 + i * 116
        draw.rectangle([bx, 264, bx + 106, 366], fill=(58, 122, 50, 255), outline=(86, 148, 118, 255))
        draw.ellipse([bx + 25, 336, bx + 81, 350], fill=(24, 34, 20, 140))
        c3 = _grid_to_rgba(cell, scale=3)
        canvas.paste(c3, (bx + 17, 274), c3)
        _txt(bx + 16, 372, lbl, (215, 245, 225))

    _txt(768, 400, "1x Sheet (128x64):", (200, 220, 238))
    impa_1x = _grid_to_rgba(impa_sheet, scale=1)
    draw.rectangle([768, 418, 768 + 128, 418 + 64], fill=(38, 46, 62, 255), outline=(90, 110, 140, 255))
    canvas.paste(impa_1x, (768, 418), impa_1x)
    _txt(914, 420, "- 1:1 JoshR_691 pixel detail (mask folds, tunic pleats, shoulder wraps)", (210, 230, 235))
    _txt(914, 438, "- mc_lw_sp4_style crisp 1px #292929 charcoal outer silhouette", (210, 230, 235))
    _txt(914, 456, "- Crisp white cowl/mask (1/6), royal indigo boots/crest (7), crimson emblem (2)", (210, 230, 235))
    _txt(914, 474, "- 0 forbidden {8,9,13}; 4,096 B exact round-trip", (155, 238, 195))

    # Bottom Section: Direct Style & Scale Parity with MC Link + Wayward NPC (Malon) + Earlier vs Updated Zelda!
    _box(20, 512, 1488, 942, fill=(38, 86, 44, 255), outline=(92, 152, 108, 255))
    _txt(34, 524, "STYLE & SCALE PARITY: MC LINK + WAYWARD MALON + EARLIER vs UPDATED ZELDA (WHITE EYES + FACE DETAIL) + 1:1 MC SHEIK IMPA (4x)", (255, 248, 215))

    mc_link_4x = _render_mc_link_down_rgba(scale=4)
    malon_4x = _render_wayward_malon_rgba(scale=4)
    z_old_4x = _grid_to_rgba(_crop_grid(old_zelda_grid, 0, 0, 32, 32), scale=4)
    z_down_4x = _grid_to_rgba(_crop_grid(zelda_grid, 0, 0, 32, 32), scale=4)
    z_side_4x = _grid_to_rgba(_crop_grid(zelda_grid, 32, 32, 32, 32), scale=4)

    i_down_4x = _grid_to_rgba(_crop_grid(impa_sheet, *pose_boxes["down_idle"]), scale=4)
    i_up_4x = _grid_to_rgba(_crop_grid(impa_sheet, *pose_boxes["up_idle"]), scale=4)
    i_side_4x = _grid_to_rgba(_crop_grid(impa_sheet, *pose_boxes["side_idle"]), scale=4)
    i_cast_4x = _grid_to_rgba(_crop_grid(impa_sheet, *pose_boxes["harp_cast"]), scale=4)
    i_ready_4x = _grid_to_rgba(_crop_grid(impa_sheet, *pose_boxes["harp_ready"]), scale=4)
    i_strum_4x = _grid_to_rgba(_crop_grid(impa_sheet, *pose_boxes["harp_strum"]), scale=4)

    parity_cards = [
        ("MC Link", mc_link_4x, False),
        ("Wayward Malon", malon_4x, False),
        ("Earlier Zelda", z_old_4x, False),
        ("Updated Zelda", z_down_4x, False),
        ("Impa Down", i_down_4x, False),
        ("Impa Up", i_up_4x, True),
        ("Zelda Side", z_side_4x, True),
        ("Impa Side", i_side_4x, True),
        ("Impa Cast", i_cast_4x, False),
        ("Impa Ready", i_ready_4x, True),
        ("Impa Strum", i_strum_4x, False),
    ]
    for idx, (lbl, spr4, is_stone) in enumerate(parity_cards):
        bx = 34 + idx * 132
        by = 552
        bg = (98, 102, 118, 255) if is_stone else (68, 138, 48, 255)
        draw.rectangle([bx, by, bx + 122, by + 168], fill=bg, outline=(42, 54, 68, 255))
        draw.ellipse([bx + 25, by + 132, bx + 97, by + 148], fill=(22, 30, 20, 140))
        ox = bx + (122 - spr4.width) // 2
        oy = by + 144 - spr4.height
        canvas.paste(spr4, (ox, oy), spr4)
        _txt(bx + 16, by + 150, lbl, (248, 250, 252))

    # Full Sheet at 2x + All 10 Rows 1..3 poses
    _txt(36, 740, "FULL impa_4bpp.4bpp SHEET (128x64 @ 2x):", (230, 245, 225))
    impa_2x = _grid_to_rgba(impa_sheet, scale=2)
    draw.rectangle([36, 758, 36 + 256, 758 + 128], fill=(28, 34, 46, 255), outline=(96, 120, 148, 255))
    canvas.paste(impa_2x, (36, 758), impa_2x)

    _txt(312, 740, "ALL 10 FAITHFUL 1:1 ROWS 1..3 POSES (3x):", (240, 245, 225))
    for i, (lbl, k) in enumerate((
        ("Down", "down_idle"),
        ("WalkD1", "down_walk_1"),
        ("Up", "up_idle"),
        ("WalkU", "up_walk_1"),
        ("Side", "side_idle"),
        ("WalkS", "side_walk_1"),
        ("Cast", "harp_cast"),
        ("Ready", "harp_ready"),
        ("WalkD2", "down_walk_2"),
        ("Strum", "harp_strum"),
    )):
        px, py, pw, ph = pose_boxes[k]
        cell = _crop_grid(impa_sheet, px, py, pw, ph)
        cx = 312 + i * 102
        draw.rectangle([cx, 762, cx + 92, 850], fill=(44, 58, 72, 255), outline=(86, 114, 134, 255))
        c3 = _grid_to_rgba(cell, scale=3)
        canvas.paste(c3, (cx + 10, 768), c3)
        _txt(cx + 22, 856, lbl, (230, 245, 235))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify round-trip & palette bounds only")
    parser.add_argument("--proof", type=Path, default=DEFAULT_PROOF_PATH)
    args = parser.parse_args()

    sheet, raw, pose_boxes = build_impa_sheik_sheet()
    if not args.check:
        info = save_impa_bundle(sheet, raw)
        build_proof_board(sheet, pose_boxes, args.proof)
        print(f"Wrote {info['4bpp_path']} ({info['bytes']} B, sha256={info['sha256']})")
        print(f"Wrote proof board: {args.proof}")

    assert len(raw) == 4096
    assert decode_yaze_4bpp_sheet(raw, 64) == sheet
    print("MC Sheik Impa 4BPP check PASS (4096 B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
