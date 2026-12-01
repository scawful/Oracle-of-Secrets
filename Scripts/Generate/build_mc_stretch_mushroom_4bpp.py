#!/usr/bin/env python3
"""Deterministic 4BPP Sprite Sheet Forge for MC Stretch-Mushroom (Slot 2 $80-$BF).

Extracts literal 1:1 Capcom Minish Cap Stretch-Mushroom frames from Sonikku's rip:
  /Users/scawful/Zelda/Graphics/Minish/
    Game Boy Advance - The Legend of Zelda_ The Minish Cap - Miscellaneous - Mushroom.png

Produces a 2,048 B (128x32 linear 4BPP) sheet streamed at 256 B/frame x 8 frames
into VRAM Slot 2 ($5800..$5BFF, CHR $80..$BF) with 0 B custom CGRAM DMA:
  - Row 0 (y=0..15,  CHR $80..$9F): Subtype 0 Red/Orange tier on lw_sp4_universal ($29)
  - Row 1 (y=16..31, CHR $A0..$BF): Subtype 1 Blue/Gold  tier on lw_sp2_universal ($25)
    (Exact +$20 CHR offset between Red/Orange and Blue/Gold tiles!)

Tile map (offset +$00 for Red/Orange, +$20 for Blue/Gold):
  $80 (16x16): Down Idle / Rest Cap
  $82 (16x16): Down Pulled / Stretched Cap
  $84 (16x16): Compressed / Bounce-Squish Cap
  $86 (16x16): Up Pulled Cap (underside rim + gills)
  $88 (16x16): Side Cap Idle/Stretched (Right; H-flip $40 for Left)
  $8A (16x16): Side Cap Compressed/Taut (Right; H-flip $40 for Left)
  $8C (8x8)  : Vertical Stem Root Base
  $8D (8x8)  : Vertical Stem Medium Segment
  $9C (8x8)  : Vertical Stem Stretched Tileable Segment (1..3x)
  $9D (8x8)  : Vertical Stem Neck
  $8E (8x8)  : Horizontal Stem Root Base (Right; H-flip for Left)
  $8F (8x8)  : Horizontal Stem Medium Segment
  $9E (8x8)  : Horizontal Stem Stretched Tileable Segment (1..3x)
  $9F (8x8)  : Horizontal Stem Neck

Outputs:
  - Data/graphics/objects/mc_stretch_mushroom_4bpp.4bpp
  - Data/graphics/objects/mc_stretch_mushroom_4bpp_editable.png
  - Data/graphics/objects/mc_stretch_mushroom_4bpp_yaze_palette.pal
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import sys
from typing import Sequence

from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import yaze_4bpp_kit as kit  # noqa: E402

DEFAULT_DONOR_PNG = Path(
    "/Users/scawful/Zelda/Graphics/Minish/"
    "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Miscellaneous - Mushroom.png"
)

OUT_4BPP = "Data/graphics/objects/mc_stretch_mushroom_4bpp.4bpp"
OUT_PNG = "Data/graphics/objects/mc_stretch_mushroom_4bpp_editable.png"
OUT_PAL = "Data/graphics/objects/mc_stretch_mushroom_4bpp_yaze_palette.pal"

FORBIDDEN_INDICES = frozenset({8, 9, 13})

# Exact inner bounding boxes in Sonikku's Mushroom.png (181x201)
CAP_BOXES: dict[str, tuple[int, int, int, int]] = {
    "down_idle": (79, 125, 95, 140),    # 16x15 spotted cap facing down
    "down_pull": (53, 141, 69, 157),    # 16x16 pulled round spotted cap
    "squish":    (54, 2, 70, 18),       # 16x16 compressed recoil cap
    "up_under":  (79, 19, 95, 32),      # 16x13 underside cap for upward pull
    "side_idle": (147, 45, 163, 61),    # 16x16 spotted cap facing right
    "side_pull": (134, 71, 146, 86),    # 12x15 compressed side cap facing right
}

# Stem piece boxes in Sonikku's Mushroom.png (centered to 8x8 tiles)
V_STEM_BOXES: dict[str, tuple[int, int, int, int]] = {
    "root": (83, 61, 91, 69),   # 8x8 root anchor
    "med":  (83, 52, 91, 60),   # 8x8 medium stalk
    "thin": (83, 42, 91, 50),   # 8x8 stretched tileable stalk (bridges red border cleanly)
    "neck": (83, 33, 91, 41),   # 8x8 upper neck under cap
}

H_STEM_BOXES: dict[str, tuple[int, int, int, int]] = {
    "root": (97, 75, 105, 83),  # 8x8 horizontal root anchor
    "med":  (106, 75, 114, 83), # 8x8 medium horizontal stalk
    "thin": (116, 75, 124, 83), # 8x8 stretched tileable horizontal stalk
    "neck": (125, 75, 133, 83), # 8x8 neck beside right cap
}


def _is_bg_or_guide(r: int, g: int, b: int, a: int) -> bool:
    if a < 128:
        return True
    if (r, g, b) == (255, 255, 255):
        return True
    if (r, g, b) == (0, 0, 255) or (r, g, b) == (255, 0, 0):
        return True
    return False


def quant_red_sp4(r: int, g: int, b: int) -> int:
    """Quantize a Capcom Red/Orange Mushroom pixel onto Universal LW SP4 (0 B CGRAM)."""
    # Exact Capcom Mushroom palette mapping onto lw_sp4_universal:
    #   1=#FFFFFF white spots, 2=#DE6262 bright coral highlight, 10=#CD3118 vivid red cap,
    #   14=#FFD539 golden rim / stem highlight, 4=#F6A46A cream stem, 15=#BD8B20 ochre stem shade,
    #   3=#B46229 deep rust/umber cap shadow, 5=#292929 crisp charcoal outline, 6/7=underside gill shade
    if r <= 40 and g <= 40 and b <= 40:
        return 5
    # Pure/near-white cap spots (248,248,248)
    if r >= 240 and g >= 240 and b >= 240:
        return 1
    # Pale gill underside (232,216,216) / (192,176,176) / (112,96,96)
    if abs(r - b) <= 20 and abs(g - b) <= 20:
        if r >= 210:
            return 1
        if r >= 165:
            return 6
        if r >= 96:
            return 7
        return 5
    # Cream stem (248,224,184) and shaded stem (208,176,136)
    if r >= 230 and g >= 200 and b >= 150:
        return 4
    if r >= 180 and g >= 145 and b >= 105:
        return 15
    # Golden-orange cap top highlight (248,184,72)
    if r >= 220 and g >= 150 and b <= 110:
        return 14
    # Main bright Minish Cap orange-red cap (248,80,16)
    if r >= 225 and g >= 60 and b <= 60:
        return 2
    # Mid crimson cap (208,64,32) & deep red shadow (160,40,24)
    if r >= 145 and g <= 80 and b <= 60:
        return 10
    # Very dark maroon underside edge (112,24,16)
    if r >= 80 and g <= 48 and b <= 40:
        return 3
    return 5


def quant_blue_sp2(r: int, g: int, b: int) -> int:
    """Quantize a Capcom Mushroom pixel onto Blue/Gold Tier (Universal LW SP2, 0 B CGRAM)."""
    # Recolor the red cap ramp cleanly to Capcom's Blue/Gold Mushroom tier on lw_sp2_universal:
    #   1=#FFFFFF white spots, 4=#A4FFDE bright sky highlight, 6=#8BD5FF bright sky-blue cap,
    #   7=#7B94FF mid periwinkle blue, 2=#4A52D5 royal blue shadow, 11=#526AAC deep cobalt edge,
    #   14=#FFB452 warm cream-gold stem & gold rim, 15=#BD6229 tan stem shadow, 5=#292929 outline
    if r <= 40 and g <= 40 and b <= 40:
        return 5
    if r >= 240 and g >= 240 and b >= 240:
        return 1
    # Pale gill underside (neutral grays)
    if abs(r - b) <= 20 and abs(g - b) <= 20:
        if r >= 210:
            return 1
        if r >= 165:
            return 12
        if r >= 96:
            return 11
        return 5
    # Cream stem (248,224,184) -> warm cream-gold 14, shaded stem (208,176,136) -> tan 15
    if r >= 230 and g >= 200 and b >= 150:
        return 14
    if r >= 180 and g >= 145 and b >= 105:
        return 15
    # Golden rim highlight (248,184,72) -> bright gold 14 (gives Blue/Gold signature gleam!)
    if r >= 220 and g >= 150 and b <= 110:
        return 14
    # Main bright cap (248,80,16) -> vibrant sky-blue 6 (#8BD5FF)
    if r >= 225 and g >= 60 and b <= 60:
        return 6
    # Mid cap (208,64,32) -> mid blue 7 (#7B94FF)
    if r >= 185 and g <= 80 and b <= 60:
        return 7
    # Shadow cap (160,40,24) -> royal blue 2 (#4A52D5)
    if r >= 135 and g <= 65 and b <= 50:
        return 2
    # Deepest rim (112,24,16) -> deep cobalt 11 (#526AAC)
    if r >= 80 and g <= 48 and b <= 40:
        return 11
    return 5


def _extract_box(
    donor: Image.Image,
    box: tuple[int, int, int, int],
    quant_fn,
    *,
    target_w: int,
    target_h: int,
    align_y: str = "center",
    align_x: str = "center",
) -> list[list[int]]:
    sub = donor.crop(box).convert("RGBA")
    sw, sh = sub.size
    out = kit.new_grid(target_w, target_h, 0)
    ox = (target_w - sw) // 2 if align_x == "center" else (target_w - sw if align_x == "right" else 0)
    oy = (target_h - sh) // 2 if align_y == "center" else (target_h - sh if align_y == "bottom" else 0)
    for y in range(sh):
        for x in range(sw):
            r, g, b, a = sub.getpixel((x, y))
            if _is_bg_or_guide(r, g, b, a):
                continue
            dx, dy = ox + x, oy + y
            if 0 <= dx < target_w and 0 <= dy < target_h:
                out[dy][dx] = quant_fn(r, g, b)
    return out


def _clean_stem_tile(tile: list[list[int]], *, vertical: bool, is_thin: bool) -> list[list[int]]:
    """Fill the 1px red-box cut row/col in Sonikku's stretched stem so it tiles seamlessly."""
    h, w = len(tile), len(tile[0])
    out = [row[:] for row in tile]
    if is_thin:
        if vertical:
            # Copy clean row 1 across any row disrupted by the red guide line
            ref_row = out[1][:] if any(out[1]) else out[0][:]
            for y in range(h):
                if not any(out[y]):
                    out[y] = ref_row[:]
            # Ensure crisp 1px dark outline (#5) flanking the thin stem on left/right
            for y in range(h):
                xs = [x for x in range(w) if out[y][x] != 0]
                if xs:
                    lo, hi = min(xs), max(xs)
                    if lo > 0 and out[y][lo] != 5:
                        out[y][lo - 1] = 5
                    if hi + 1 < w and out[y][hi] != 5:
                        out[y][hi + 1] = 5
        else:
            ref_col = [out[y][1] for y in range(h)]
            if not any(ref_col):
                ref_col = [out[y][2] for y in range(h)]
            for x in range(w):
                if not any(out[y][x] for y in range(h)):
                    for y in range(h):
                        out[y][x] = ref_col[y]
            for x in range(w):
                ys = [y for y in range(h) if out[y][x] != 0]
                if ys:
                    lo, hi = min(ys), max(ys)
                    if lo > 0 and out[lo][x] != 5:
                        out[lo - 1][x] = 5
                    if hi + 1 < h and out[hi][x] != 5:
                        out[hi + 1][x] = 5
    else:
        # Ensure clean 1px #292929 silhouette outline on outer vertical/horizontal stem edges
        if vertical:
            for y in range(h):
                xs = [x for x in range(w) if out[y][x] != 0]
                if xs:
                    lo, hi = min(xs), max(xs)
                    if lo > 0 and out[y][lo] != 5:
                        out[y][lo - 1] = 5
                    if hi + 1 < w and out[y][hi] != 5:
                        out[y][hi + 1] = 5
        else:
            for x in range(w):
                ys = [y for y in range(h) if out[y][x] != 0]
                if ys:
                    lo, hi = min(ys), max(ys)
                    if lo > 0 and out[lo][x] != 5:
                        out[lo - 1][x] = 5
                    if hi + 1 < h and out[hi][x] != 5:
                        out[hi + 1][x] = 5
    return out


def _blit(dst: list[list[int]], src: list[list[int]], dx: int, dy: int) -> None:
    for y, row in enumerate(src):
        for x, v in enumerate(row):
            dst[dy + y][dx + x] = v


def build_grid_from_donor(donor_png: Path = DEFAULT_DONOR_PNG) -> list[list[int]]:
    donor = Image.open(donor_png).convert("RGBA")
    sheet = kit.new_grid(128, 32, 0)

    for row_idx, quant_fn in ((0, quant_red_sp4), (1, quant_blue_sp2)):
        ry = row_idx * 16
        # Six 16x16 caps across x=0..95 ($80/$82/$84/$86/$88/$8A for Row 0, +$20 for Row 1)
        _blit(sheet, _extract_box(donor, CAP_BOXES["down_idle"], quant_fn, target_w=16, target_h=16), 0, ry)
        _blit(sheet, _extract_box(donor, CAP_BOXES["down_pull"], quant_fn, target_w=16, target_h=16), 16, ry)
        _blit(sheet, _extract_box(donor, CAP_BOXES["squish"], quant_fn, target_w=16, target_h=16), 32, ry)
        _blit(sheet, _extract_box(donor, CAP_BOXES["up_under"], quant_fn, target_w=16, target_h=16), 48, ry)
        _blit(sheet, _extract_box(donor, CAP_BOXES["side_idle"], quant_fn, target_w=16, target_h=16), 64, ry)
        _blit(sheet, _extract_box(donor, CAP_BOXES["side_pull"], quant_fn, target_w=16, target_h=16, align_x="left"), 80, ry)

        # Vertical stem 8x8 tiles at x=96..111 ($8C/$8D/$9C/$9D and +$20)
        v_root = _clean_stem_tile(_extract_box(donor, V_STEM_BOXES["root"], quant_fn, target_w=8, target_h=8), vertical=True, is_thin=False)
        v_med = _clean_stem_tile(_extract_box(donor, V_STEM_BOXES["med"], quant_fn, target_w=8, target_h=8), vertical=True, is_thin=False)
        v_thin = _clean_stem_tile(_extract_box(donor, V_STEM_BOXES["thin"], quant_fn, target_w=8, target_h=8), vertical=True, is_thin=True)
        v_neck = _clean_stem_tile(_extract_box(donor, V_STEM_BOXES["neck"], quant_fn, target_w=8, target_h=8), vertical=True, is_thin=False)
        _blit(sheet, v_root, 96, ry)
        _blit(sheet, v_med, 104, ry)
        _blit(sheet, v_thin, 96, ry + 8)
        _blit(sheet, v_neck, 104, ry + 8)

        # Horizontal stem 8x8 tiles at x=112..127 ($8E/$8F/$9E/$9F and +$20)
        h_root = _clean_stem_tile(_extract_box(donor, H_STEM_BOXES["root"], quant_fn, target_w=8, target_h=8), vertical=False, is_thin=False)
        h_med = _clean_stem_tile(_extract_box(donor, H_STEM_BOXES["med"], quant_fn, target_w=8, target_h=8), vertical=False, is_thin=False)
        h_thin = _clean_stem_tile(_extract_box(donor, H_STEM_BOXES["thin"], quant_fn, target_w=8, target_h=8), vertical=False, is_thin=True)
        h_neck = _clean_stem_tile(_extract_box(donor, H_STEM_BOXES["neck"], quant_fn, target_w=8, target_h=8), vertical=False, is_thin=False)
        _blit(sheet, h_root, 112, ry)
        _blit(sheet, h_med, 120, ry)
        _blit(sheet, h_thin, 112, ry + 8)
        _blit(sheet, h_neck, 120, ry + 8)

    return sheet


def _validate_grid(grid: Sequence[Sequence[int]]) -> None:
    if len(grid) != 32 or any(len(r) != 128 for r in grid):
        raise ValueError("Expected 128x32 4BPP grid")
    used_r0: set[int] = set()
    used_r1: set[int] = set()
    for y, row in enumerate(grid):
        for x, v in enumerate(row):
            if not (0 <= v <= 15) or v in FORBIDDEN_INDICES:
                raise ValueError(f"Invalid/forbidden 4BPP index {v} at ({x},{y})")
            if v:
                (used_r0 if y < 16 else used_r1).add(v)
    if not ({1, 2, 5, 10, 14} <= used_r0):
        raise ValueError(f"Red/Orange tier missing expected LW SP4 indices: {sorted(used_r0)}")
    if not ({1, 2, 5, 6, 14} <= used_r1):
        raise ValueError(f"Blue/Gold tier missing expected LW SP2 indices: {sorted(used_r1)}")


def _strip_palette_rgb() -> list[tuple[int, int, int]]:
    return kit.make_unique_strip_palette(kit.BUILTIN_PALETTES_BGR555["lw_sp4_universal"], preferred_indices=range(1, 8))


def write_bundle(grid: list[list[int]], *, root: Path = ROOT) -> list[Path]:
    _validate_grid(grid)
    pal_words = kit.BUILTIN_PALETTES_BGR555["lw_sp4_universal"]
    strip_rgb = _strip_palette_rgb()
    p4 = root / OUT_4BPP
    ppng = root / OUT_PNG
    ppal = root / OUT_PAL
    for p in (p4, ppng, ppal):
        p.parent.mkdir(parents=True, exist_ok=True)
    p4.write_bytes(kit.encode_yaze_4bpp_sheet(grid))
    kit.save_editable_png(grid, ppng, strip_rgb, include_strip=True)
    ppal.write_bytes(kit.encode_bgr555_pal(pal_words))
    return [p4, ppng, ppal]


def check_bundle(*, root: Path = ROOT) -> tuple[bool, str]:
    p4, ppng, ppal = root / OUT_4BPP, root / OUT_PNG, root / OUT_PAL
    missing = [p.name for p in (p4, ppng, ppal) if not p.is_file()]
    if missing:
        return False, f"Missing files: {', '.join(missing)}"
    raw = p4.read_bytes()
    if len(raw) != kit.YAZE_PAGE_BYTES:
        return False, f"{p4.name}: expected {kit.YAZE_PAGE_BYTES} B, got {len(raw)} B"
    grid_bin = kit.decode_yaze_4bpp_sheet(raw, expected_height=32)
    try:
        _validate_grid(grid_bin)
    except ValueError as exc:
        return False, str(exc)
    grid_png = kit.decode_editable_png(ppng, 32, fallback_palette_rgb=_strip_palette_rgb())
    if grid_png != grid_bin:
        return False, f"{ppng.name} pixel mismatch vs {p4.name}"
    sha = hashlib.sha256(raw).hexdigest()[:12]
    return True, f"mc_stretch_mushroom_4bpp: 2,048 B linear 4BPP + PNG + .pal bit-exact (sha={sha})"


def _pal_rgba(pal_name: str) -> list[tuple[int, int, int, int]]:
    rgb = kit.palette_words_to_rgb(kit.BUILTIN_PALETTES_BGR555[pal_name])
    return [(0, 0, 0, 0)] + [c + (255,) for c in rgb[1:16]]


def _draw_piece(
    grid: Sequence[Sequence[int]],
    pal: list[tuple[int, int, int, int]],
    tile_rel: int,
    size_px: int,
    *,
    hflip: bool = False,
    vflip: bool = False,
) -> Image.Image:
    tx = (tile_rel % 16) * 8
    ty = (tile_rel // 16) * 8
    im = Image.new("RGBA", (size_px, size_px), (0, 0, 0, 0))
    for y in range(size_px):
        for x in range(size_px):
            v = grid[ty + y][tx + x]
            if v:
                im.putpixel((x, y), pal[v])
    if hflip:
        im = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if vflip:
        im = im.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    return im


def _compose_stretched(
    grid: Sequence[Sequence[int]],
    tier: int,
    direction: str,
    stage: int,
) -> Image.Image:
    """Compose a realistic 4-dir stretched mushroom (stage 0=idle, 1..3=1..3 stem segments)."""
    pal = _pal_rgba("lw_sp4_universal" if tier == 0 else "lw_sp2_universal")
    row_off = 0x00 if tier == 0 else 0x20
    canvas = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    cx, cy = 24, 24

    if stage == 0:
        if direction == "down":
            canvas.alpha_composite(_draw_piece(grid, pal, row_off + 0x00, 16), (cx, cy))
        elif direction == "up":
            canvas.alpha_composite(_draw_piece(grid, pal, row_off + 0x04, 16), (cx, cy))
        elif direction == "right":
            canvas.alpha_composite(_draw_piece(grid, pal, row_off + 0x08, 16), (cx, cy))
        elif direction == "left":
            canvas.alpha_composite(_draw_piece(grid, pal, row_off + 0x08, 16, hflip=True), (cx, cy))
        return canvas

    if direction == "down":
        # Anchor at top, stem extends DOWN seamlessly into pulled cap
        ay = 6
        canvas.alpha_composite(_draw_piece(grid, pal, row_off + 0x0C, 8), (cx + 4, ay))
        for s in range(stage):
            t = 0x0D if s == 0 else 0x1C
            canvas.alpha_composite(_draw_piece(grid, pal, row_off + t, 8), (cx + 4, ay + 6 + s * 7))
        canvas.alpha_composite(_draw_piece(grid, pal, row_off + 0x02, 16), (cx, ay + 10 + stage * 7))
    elif direction == "up":
        # Anchor at bottom, stem extends UP seamlessly into underside cap
        ay = 50
        canvas.alpha_composite(_draw_piece(grid, pal, row_off + 0x0C, 8), (cx + 4, ay))
        for s in range(stage):
            t = 0x0D if s == 0 else 0x1C
            canvas.alpha_composite(_draw_piece(grid, pal, row_off + t, 8), (cx + 4, ay - 6 - s * 7))
        canvas.alpha_composite(_draw_piece(grid, pal, row_off + 0x06, 16), (cx, ay - 15 - stage * 7))
    elif direction == "right":
        ax = 6
        canvas.alpha_composite(_draw_piece(grid, pal, row_off + 0x0E, 8), (ax, cy + 4))
        for s in range(stage):
            t = 0x0F if s == 0 else 0x1E
            canvas.alpha_composite(_draw_piece(grid, pal, row_off + t, 8), (ax + 6 + s * 7, cy + 4))
        cap = 0x0A if stage >= 2 else 0x08
        canvas.alpha_composite(_draw_piece(grid, pal, row_off + cap, 16), (ax + 10 + stage * 7, cy))
    elif direction == "left":
        ax = 50
        canvas.alpha_composite(_draw_piece(grid, pal, row_off + 0x0E, 8, hflip=True), (ax, cy + 4))
        for s in range(stage):
            t = 0x0F if s == 0 else 0x1E
            canvas.alpha_composite(_draw_piece(grid, pal, row_off + t, 8, hflip=True), (ax - 6 - s * 7, cy + 4))
        cap = 0x0A if stage >= 2 else 0x08
        canvas.alpha_composite(_draw_piece(grid, pal, row_off + cap, 16, hflip=True), (ax - 18 - stage * 7, cy))
    return canvas


def build_proof_board(out_path: Path, *, donor_png: Path = DEFAULT_DONOR_PNG, root: Path = ROOT) -> None:
    grid = kit.decode_yaze_4bpp_sheet((root / OUT_4BPP).read_bytes(), expected_height=32)
    donor = Image.open(donor_png).convert("RGBA")

    W, H = 980, 680
    board = Image.new("RGBA", (W, H), (14, 19, 28, 255))
    dr = ImageDraw.Draw(board)
    f = ImageFont.load_default()

    dr.rectangle([0, 0, W, 44], fill=(24, 34, 52, 255))
    dr.text((14, 8), "MC STRETCH-MUSHROOM ($32) 4BPP PROOF BOARD - 4 DIRECTIONS x 2 TIERS (0 B CGRAM)", fill=(255, 224, 128), font=f)
    dr.text((14, 24), "Donor: Sonikku Minish Cap Mushroom.png | Slot 2 ($5800-$5BFF, 256 B/f x 8f) | Sub 0 Red (SP4) & Sub 1 Blue/Gold (SP2)", fill=(176, 210, 242), font=f)

    # Top-left: Donor reference (1x cropped)
    dr.rectangle([14, 56, 232, 276], fill=(22, 30, 44, 255), outline=(66, 94, 134, 255))
    dr.text((22, 62), "Capcom Donor Ref (Sonikku)", fill=(235, 242, 255), font=f)
    d_crop = donor.crop((6, 0, 174, 162))
    board.alpha_composite(d_crop, (36, 84))

    # Top-right: 4-direction x 3-stage poses for BOTH tiers (2x zoom!)
    dr.rectangle([244, 56, W - 14, 496], fill=(20, 27, 40, 255), outline=(66, 94, 134, 255))
    dr.text((256, 64), "2x COMPOSITE POSES: SUBTYPE 0 RED/ORANGE (LW SP4) & SUBTYPE 1 BLUE/GOLD (LW SP2)", fill=(150, 240, 188), font=f)

    rows_spec = [
        (0, "Sub 0 Red/Orange (Hand/Gust, 3-4 tile launch)", [("down", 0), ("down", 2), ("up", 2), ("right", 2), ("left", 2)]),
        (1, "Sub 1 Blue/Gold  (Heavy Gust 3-stage, 5-6 tile)", [("down", 0), ("down", 3), ("up", 3), ("right", 3), ("left", 3)]),
    ]
    for ri, (tier, title, poses) in enumerate(rows_spec):
        by = 88 + ri * 198
        dr.text((258, by), title, fill=(255, 200, 140) if tier == 0 else (130, 215, 255), font=f)
        for pi, (direction, stage) in enumerate(poses):
            px = 258 + pi * 140
            py = by + 20
            dr.rectangle([px, py, px + 132, py + 150], fill=(30, 44, 34, 255), outline=(72, 98, 80, 255))
            comp = _compose_stretched(grid, tier, direction, stage)
            zoom = comp.resize((128, 128), Image.Resampling.NEAREST)
            board.alpha_composite(zoom, (px + 2, py + 2))
            lbl = f"{direction.upper()} stg {stage}"
            dr.text((px + 22, py + 134), lbl, fill=(224, 236, 248), font=f)

    # Bottom: Full 128x32 4BPP sheet (4x zoom, Row 0 rendered in SP4 + Row 1 rendered in SP2!)
    dr.rectangle([14, 508, W - 14, H - 12], fill=(20, 27, 40, 255), outline=(66, 94, 134, 255))
    dr.text((24, 516), "FULL 128x32 SLOT-2 SHEET ($80..$BF, 2,048 B) - TOP ROW: SP4 RED/ORANGE | BOTTOM ROW: SP2 BLUE/GOLD (4x)", fill=(255, 224, 128), font=f)
    pal_r = _pal_rgba("lw_sp4_universal")
    pal_b = _pal_rgba("lw_sp2_universal")
    sh_im = Image.new("RGBA", (128, 32), (24, 32, 46, 255))
    for y in range(32):
        pal = pal_r if y < 16 else pal_b
        for x in range(128):
            v = grid[y][x]
            if v:
                sh_im.putpixel((x, y), pal[v])
    board.alpha_composite(sh_im.resize((512, 128), Image.Resampling.NEAREST), (24, 534))

    # Legend next to sheet
    lx = 556
    dr.text((lx, 540), "Slot 2 VRAM: $5800-$5BFF (0 OW Slot-1 use)", fill=(210, 230, 250), font=f)
    dr.text((lx, 558), "DMA: 256 B/f x 8f, $19/$0412 deferred", fill=(210, 230, 250), font=f)
    dr.text((lx, 576), "Row 0 ($80-$9F): Red/Orange on LW SP4 ($29)", fill=(255, 176, 132), font=f)
    dr.text((lx, 594), "Row 1 ($A0-$BF): Blue/Gold  on LW SP2 ($25)", fill=(138, 214, 255), font=f)
    dr.text((lx, 612), "Exact +$20 CHR stride between tiers!", fill=(150, 240, 188), font=f)
    dr.text((lx, 630), "0 B custom CGRAM DMA (Day/Night safe)", fill=(150, 240, 188), font=f)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--donor-png", type=Path, default=DEFAULT_DONOR_PNG)
    ap.add_argument("--from-donor", action="store_true")
    ap.add_argument("--from-png", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--proof-board", type=Path, default=None)
    args = ap.parse_args(argv)

    root = args.root.resolve()
    did = False
    if args.from_donor:
        grid = build_grid_from_donor(args.donor_png)
        write_bundle(grid, root=root)
        print(f"[ok] Built 4BPP Stretch-Mushroom assets ({OUT_4BPP}, {OUT_PNG}, {OUT_PAL})")
        did = True
    if args.from_png:
        grid = kit.decode_editable_png(root / OUT_PNG, 32, fallback_palette_rgb=_strip_palette_rgb())
        write_bundle(grid, root=root)
        print(f"[ok] Imported {OUT_PNG} -> {OUT_4BPP}")
        did = True
    if args.check or not did:
        ok, msg = check_bundle(root=root)
        print(f"[{'ok' if ok else 'FAIL'}] {msg}")
        if not ok:
            return 1
    if args.proof_board is not None:
        build_proof_board(args.proof_board, donor_png=args.donor_png, root=root)
        print(f"[ok] Proof board: {args.proof_board}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
