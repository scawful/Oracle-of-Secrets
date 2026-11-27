#!/usr/bin/env python3
"""Deterministic 4BPP Sprite Sheet Forge for The Wind Tribe ($3E, Slot 2 $80-$BF).

Generates high-fidelity 14-color SNES 4BPP Wind Tribe graphics in Bank $67
(`Data/graphics/npcs/sky_wind_tribe_4bpp.4bpp`) using the stock Universal LW SP4
(`OAM Pal 4`, 0 B custom CGRAM DMA), while keeping the existing 16x16/8x8 tile
slot layout (`$80..$BF`) 1:1 compatible with `Sprites/NPCs/sky_wind_tribe.asm`
and keeping the 3BPP OOSG `$F8` sheet intact as the Yaze fallback.

Outputs:
  - Data/graphics/npcs/sky_wind_tribe_4bpp.4bpp           (2,048 B linear 4BPP)
  - Data/graphics/npcs/sky_wind_tribe_4bpp_editable.png   (128x40 indexed PNG + swatch strip)
  - Data/graphics/npcs/sky_wind_tribe_4bpp_yaze_palette.pal (32 B BGR555 LW SP4)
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

import build_sky_npc_sheets as sky3  # noqa: E402
import mc_lw_sp4_style as mc_style  # noqa: E402
import sheet_codec  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402

OUT_4BPP = "Data/graphics/npcs/sky_wind_tribe_4bpp.4bpp"
OUT_PNG = "Data/graphics/npcs/sky_wind_tribe_4bpp_editable.png"
OUT_PAL = "Data/graphics/npcs/sky_wind_tribe_4bpp_yaze_palette.pal"

# Forbidden opaque indices in LW SP4 for Wind Tribe:
#   8  = duplicate transparent black
#   9  = duplicate white (use 1)
#   11 = Meadow green dark (0x1A49)
#   12 = Meadow green bright (0x3B53)
#   13 = duplicate dark charcoal (use 5)
FORBIDDEN_INDICES = mc_style.FORBIDDEN_LW_SP4_NONGREEN
REQUIRED_HIGH_HALF = frozenset({10, 14, 15})


def quant_wind_tribe_4bpp_pixel(r: int, g: int, b: int) -> int:
    """Quantize a Capcom Wind Tribe donor pixel onto stock Universal LW SP4 (4BPP)."""
    return mc_style.quant_mc_lw_sp4_pixel(r, g, b, allow_greens=False)


def _crop_wt_grid_4bpp(ht: Image.Image, box: tuple[int, int, int, int]) -> list[list[int]]:
    bg = ht.getpixel((1055, 405))[:3]
    sub = ht.crop(box).convert("RGBA").copy()
    w, h = sub.size
    fg = []
    for y in range(h):
        for x in range(w):
            r, gg, b, a = sub.getpixel((x, y))
            if a < 128 or (r, gg, b) == bg or (r, gg, b) == (72, 80, 0):
                sub.putpixel((x, y), (0, 0, 0, 0))
            else:
                fg.append((x, y))
    xs = [p[0] for p in fg]
    ys = [p[1] for p in fg]
    clean = sub.crop((min(xs), min(ys), max(xs) + 1, max(ys) + 1))
    cw, ch = clean.size
    g = [[0] * cw for _ in range(ch)]
    for y in range(ch):
        for x in range(cw):
            r, gg, b, a = clean.getpixel((x, y))
            if a >= 128:
                g[y][x] = quant_wind_tribe_4bpp_pixel(r, gg, b)
    mc_style.fix_capcom_eye_pupils(clean, g)
    return g


def build_wind_tribe_4bpp_grid_from_donors(wt_png: Path = sky3.DEFAULT_WT_PNG) -> list[list[int]]:
    ht = Image.open(wt_png).convert("RGBA")
    sheet = [[0] * 128 for _ in range(32)]

    g_greg_d = _crop_wt_grid_4bpp(ht, (1174, 418, 1190, 446))
    g_greg_s = _crop_wt_grid_4bpp(ht, (1196, 418, 1210, 446))
    g_greg_u = _crop_wt_grid_4bpp(ht, (1241, 418, 1256, 447))
    g_hail_d = _crop_wt_grid_4bpp(ht, (1175, 459, 1190, 487))
    g_hail_s = _crop_wt_grid_4bpp(ht, (1220, 458, 1234, 486))
    g_hail_u = _crop_wt_grid_4bpp(ht, (1198, 459, 1213, 487))
    g_siroc_d = _crop_wt_grid_4bpp(ht, (1095, 460, 1117, 487))
    g_schol_d = _crop_wt_grid_4bpp(ht, (1123, 495, 1139, 526))

    # Keep exact 1:1 Slot-2 CHR layout ($80..$BF) from Sprites/NPCs/sky_wind_tribe.asm:
    # Row 0 (y=0..15): B0..B7 ($80..$8E)
    sky3._blit_block(sheet, g_greg_d, 0, 0, sy0=0, sh=16)
    sky3._blit_block(sheet, g_greg_d, 16, 0, sy0=10, sh=16)
    sky3._blit_block(sheet, g_greg_s, 32, 0, sy0=0, sh=16, dx=1)
    sky3._blit_block(sheet, g_greg_s, 48, 0, sy0=10, sh=16, dx=1)
    sky3._blit_block(sheet, g_greg_u, 64, 0, sy0=0, sh=16)
    sky3._blit_block(sheet, g_greg_u, 80, 0, sy0=11, sh=16)
    sky3._blit_block(sheet, g_hail_d, 96, 0, sy0=0, sh=16)
    sky3._blit_block(sheet, g_hail_d, 112, 0, sy0=10, sh=16)

    # Row 1 (y=16..31): B8..B15 ($A0..$AE)
    sky3._blit_block(sheet, g_hail_s, 0, 16, sy0=0, sh=16, dx=1)
    sky3._blit_block(sheet, g_hail_s, 16, 16, sy0=10, sh=16, dx=1)
    sky3._blit_block(sheet, g_hail_u, 32, 16, sy0=0, sh=16)
    sky3._blit_block(sheet, g_hail_u, 48, 16, sy0=10, sh=16)
    sky3._blit_block(sheet, g_siroc_d, 64, 16, sx0=5, sy0=6, sw=16, sh=16)
    sky3._blit_block(sheet, g_siroc_d, 80, 16, sx0=5, sy0=10, sw=16, sh=16)
    sky3._blit_block(sheet, g_schol_d, 96, 16, sx0=0, sy0=6, sw=16, sh=16)
    sky3._blit_block(sheet, g_siroc_d, 112, 16, sx0=0, sy0=8, sw=6, sh=16)
    sky3._blit_block(sheet, g_siroc_d, 120, 16, sx0=8, sy0=0, sw=8, sh=8)
    sky3._blit_block(sheet, g_schol_d, 120, 24, sx0=4, sy0=0, sw=8, sh=8)

    return sheet


def _validate_4bpp_grid(grid: list[list[int]]) -> None:
    if len(grid) != 32 or any(len(r) != 128 for r in grid):
        raise ValueError(f"Expected 128x32 grid, got {len(grid[0]) if grid else 0}x{len(grid)}")
    used = set()
    for y, row in enumerate(grid):
        for x, v in enumerate(row):
            if not (0 <= v <= 15):
                raise ValueError(f"Invalid 4BPP index {v} at ({x},{y})")
            if v in FORBIDDEN_INDICES:
                raise ValueError(f"Forbidden LW SP4 index {v} at ({x},{y})")
            used.add(v)
    missing_hi = REQUIRED_HIGH_HALF - used
    if missing_hi:
        raise ValueError(f"4BPP sheet did not use expected high-half indices {sorted(missing_hi)} (used={sorted(used)})")


def _strip_palette_rgb() -> list[tuple[int, int, int]]:
    pal_words = sky3.PALETTES_BGR555["lw_sp4"]
    return kit.make_unique_strip_palette(pal_words, preferred_indices=range(1, 8))


def write_4bpp_bundle(grid: list[list[int]], *, root: Path = ROOT) -> list[Path]:
    _validate_4bpp_grid(grid)
    pal_words = sky3.PALETTES_BGR555["lw_sp4"]
    strip_rgb = _strip_palette_rgb()

    p4 = root / OUT_4BPP
    ppng = root / OUT_PNG
    ppal = root / OUT_PAL
    for p in (p4, ppng, ppal):
        p.parent.mkdir(parents=True, exist_ok=True)

    raw_4bpp = kit.encode_yaze_4bpp_sheet(grid)
    p4.write_bytes(raw_4bpp)
    kit.save_editable_png(grid, ppng, strip_rgb, include_strip=True)
    ppal.write_bytes(kit.encode_bgr555_pal(pal_words))
    return [p4, ppng, ppal]


def check_4bpp_bundle(*, root: Path = ROOT) -> tuple[bool, str]:
    p4 = root / OUT_4BPP
    ppng = root / OUT_PNG
    ppal = root / OUT_PAL
    missing = [p.name for p in (p4, ppng, ppal) if not p.is_file()]
    if missing:
        return False, f"Missing files: {', '.join(missing)}"

    raw = p4.read_bytes()
    if len(raw) != kit.YAZE_PAGE_BYTES:
        return False, f"{p4.name}: expected {kit.YAZE_PAGE_BYTES} B, got {len(raw)} B"

    grid_bin = kit.decode_yaze_4bpp_sheet(raw, expected_height=32)
    try:
        _validate_4bpp_grid(grid_bin)
    except ValueError as exc:
        return False, str(exc)

    strip_rgb = _strip_palette_rgb()
    grid_png = kit.decode_editable_png(ppng, 32, fallback_palette_rgb=strip_rgb)
    if grid_png != grid_bin:
        return False, f"{ppng.name} pixel mismatch vs {p4.name}"

    expected_pal = kit.encode_bgr555_pal(sky3.PALETTES_BGR555["lw_sp4"])
    if ppal.read_bytes() != expected_pal:
        return False, f"{ppal.name} mismatch vs LW SP4"

    used = sorted({v for row in grid_bin for v in row if v != 0})
    sha = hashlib.sha256(raw).hexdigest()[:12]
    return True, f"sky_wind_tribe_4bpp: 2,048 B linear 4BPP + PNG + .pal bit-exact (used={used}, sha={sha})"


def _pal_rgba_4bpp() -> list[tuple[int, int, int, int]]:
    rgb = kit.palette_words_to_rgb(sky3.PALETTES_BGR555["lw_sp4"])
    return [(0, 0, 0, 0)] + [c + (255,) for c in rgb[1:16]]


def _compose_cast(grid: Sequence[Sequence[int]]) -> dict[str, Image.Image]:
    pal = _pal_rgba_4bpp()

    def draw(pieces: list[tuple[int, int, int, int, bool]], cw: int, ch: int) -> Image.Image:
        out = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        for dx, dy, tile_idx, size_px, hflip in pieces:
            tx = (tile_idx % 16) * 8
            ty = (tile_idx // 16) * 8
            sub = Image.new("RGBA", (size_px, size_px), (0, 0, 0, 0))
            for y in range(size_px):
                for x in range(size_px):
                    v = grid[ty + y][tx + x]
                    if v:
                        sub.putpixel((x, y), pal[v])
            if hflip:
                sub = sub.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            out.alpha_composite(sub, (dx, dy))
        return out

    return {
        "gregal_down": draw([(0, 10, 0x02, 16, False), (0, 0, 0x00, 16, False)], 16, 26),
        "gregal_side": draw([(0, 10, 0x06, 16, False), (0, 0, 0x04, 16, False)], 16, 26),
        "hailey_down": draw([(0, 10, 0x0E, 16, False), (0, 0, 0x0C, 16, False)], 16, 26),
        "hailey_side": draw([(0, 10, 0x22, 16, False), (0, 0, 0x20, 16, False)], 16, 26),
        "siroc_down": draw([(5, 10, 0x2A, 16, False), (5, 6, 0x28, 16, False), (8, 0, 0x2F, 8, False), (0, 8, 0x2E, 8, False), (0, 16, 0x3E, 8, False)], 22, 26),
        "scholar_down": draw([(0, 13, 0x0E, 16, False), (0, 6, 0x2C, 16, False), (4, 0, 0x3F, 8, False)], 16, 29),
    }


def _render_sheet(grid: Sequence[Sequence[int]], scale: int = 3) -> Image.Image:
    pal = _pal_rgba_4bpp()
    im = Image.new("RGBA", (128, 32), (24, 30, 44, 255))
    for y in range(32):
        for x in range(128):
            v = grid[y][x]
            if v:
                im.putpixel((x, y), pal[v])
    return im.resize((128 * scale, 32 * scale), Image.Resampling.NEAREST)


def build_proof_board(
    out_path: Path,
    *,
    wt_png: Path = sky3.DEFAULT_WT_PNG,
    v1_4bpp: Path | None = None,
    root: Path = ROOT,
) -> None:
    ht = Image.open(wt_png).convert("RGBA")
    wt_bg = ht.getpixel((1055, 405))[:3]

    def clean_donor(box: tuple[int, int, int, int]) -> Image.Image:
        sub = ht.crop(box).convert("RGBA").copy()
        fg = []
        for y in range(sub.height):
            for x in range(sub.width):
                r, g, b, a = sub.getpixel((x, y))
                if a < 128 or (r, g, b) == wt_bg or (r, g, b) == (72, 80, 0):
                    sub.putpixel((x, y), (0, 0, 0, 0))
                else:
                    fg.append((x, y))
        xs, ys = [p[0] for p in fg], [p[1] for p in fg]
        return sub.crop((min(xs), min(ys), max(xs) + 1, max(ys) + 1))

    g3 = sheet_codec.sheet_to_grid((root / sky3.SHEET_CONFIGS["sky_wind_tribe"]["bin3"]).read_bytes())
    g4 = kit.decode_yaze_4bpp_sheet((root / OUT_4BPP).read_bytes(), expected_height=32)
    c3 = _compose_cast(g3)
    c4 = _compose_cast(g4)
    c1 = _compose_cast(kit.decode_yaze_4bpp_sheet(v1_4bpp.read_bytes(), expected_height=32)) if v1_4bpp else None

    donors = {
        "gregal_down": clean_donor((1174, 418, 1190, 446)),
        "gregal_side": clean_donor((1196, 418, 1210, 446)),
        "hailey_down": clean_donor((1175, 459, 1190, 487)),
        "hailey_side": clean_donor((1220, 458, 1234, 486)),
        "siroc_down": clean_donor((1095, 460, 1117, 487)),
        "scholar_down": clean_donor((1123, 495, 1139, 526)),
    }

    W = 1140 if c1 else 980
    H = 720
    board = Image.new("RGBA", (W, H), (14, 19, 30, 255))
    dr = ImageDraw.Draw(board)
    f14, f11, f10 = sky3._font(14), sky3._font(11), sky3._font(10)

    dr.rectangle([0, 0, W, 48], fill=(22, 32, 52, 255))
    dr.text((16, 8), "WIND TRIBE 4BPP v2 SHADING: DONOR vs 3BPP ($F8) vs 4BPP v1 vs 4BPP v2 (2-Tone Crimson/Coral)", fill=(255, 228, 120), font=f14)
    dr.text((16, 28), "Universal LW SP4 (adds 2:#DE6262 Coral highlights on Gregal cap, Hailey hair, Siroc shawl, Scholar robe | 0 B CGRAM DMA)", fill=(172, 206, 240), font=f11)

    cards = [
        ("Elder Gregal (Down)", "gregal_down"),
        ("Elder Gregal (Side)", "gregal_side"),
        ("Maiden Hailey (Down)", "hailey_down"),
        ("Maiden Hailey (Side)", "hailey_side"),
        ("Matriarch Siroc", "siroc_down"),
        ("Sky Scholar", "scholar_down"),
    ]
    scale = 4
    card_w = 358 if c1 else 306
    card_dx = 370 if c1 else 318
    for i, (title, key) in enumerate(cards):
        ci, ri = i % 3, i // 3
        bx = 18 + ci * card_dx
        by = 62 + ri * 214
        dr.rectangle([bx, by, bx + card_w, by + 202], fill=(21, 29, 45, 255), outline=(66, 94, 138, 255))
        dr.rectangle([bx, by, bx + card_w, by + 24], fill=(28, 42, 68, 255), outline=(66, 94, 138, 255))
        dr.text((bx + 10, by + 5), title, fill=(238, 246, 255), font=f11)

        cols = (
            (("Donor", donors[key]), ("3BPP", c3[key]), ("4BPP v1", c1[key]), ("4BPP v2", c4[key]))
            if c1
            else (("Donor", donors[key]), ("3BPP ($F8)", c3[key]), ("4BPP (Bank $67)", c4[key]))
        )
        col_x0 = 46 if c1 else 50
        col_step = 88 if c1 else 102
        for col_i, (clabel, im) in enumerate(cols):
            cx = bx + col_x0 + col_i * col_step
            sw, sh = im.size
            zoom = im.resize((sw * scale, sh * scale), Image.Resampling.NEAREST)
            board.alpha_composite(zoom, (cx - (sw * scale) // 2, by + 168 - sh * scale))
            is_best = col_i == len(cols) - 1
            dr.text((cx - 26, by + 178), clabel, fill=(140, 236, 184) if is_best else (196, 214, 238), font=f10)

    # Bottom section: 3BPP vs 4BPP full 128x32 sheets + palette swatches
    y_bot = 498
    dr.rectangle([18, y_bot, W - 18, H - 14], fill=(20, 27, 42, 255), outline=(64, 92, 134, 255))
    dr.text((32, y_bot + 8), "FULL 128x32 SLOT-2 SHEETS ($80..$BF) — 3BPP FALLBACK vs 4BPP v2 STREAMED", fill=(255, 226, 130), font=f11)
    s3 = _render_sheet(g3, scale=3)
    s4 = _render_sheet(g4, scale=3)
    board.alpha_composite(s3, (32, y_bot + 30))
    board.alpha_composite(s4, (540, y_bot + 30))
    dr.text((32, y_bot + 132), "3BPP gF8_wind_tribe_yaze_3bpp.bin (7 colors: #FFFFFF, #DE6262, #B46229, #F6A46A, #292929, #B494FF, #5273CD)", fill=(196, 214, 238), font=f10)
    dr.text((32, y_bot + 150), "4BPP sky_wind_tribe_4bpp.4bpp v2 (adds 2:#DE6262 coral highlight + 10:#CD3118 crimson + 14/15 Gold/Ochre — greens 11/12 unused)", fill=(140, 236, 184), font=f10)

    pal_words = sky3.PALETTES_BGR555["lw_sp4"]
    for idx in range(1, 16):
        rgb = kit.bgr555_to_rgb(pal_words[idx])
        rx = 32 + (idx - 1) * 58
        ry = y_bot + 172
        dim = idx in FORBIDDEN_INDICES
        dr.rectangle([rx, ry, rx + 50, ry + 24], fill=rgb + (255,), outline=(80, 90, 110) if dim else (180, 210, 245))
        lum = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
        tc = (16, 20, 28) if lum > 140 else (245, 248, 255)
        lbl = f"{idx}(x)" if dim else f"{idx}"
        dr.text((rx + 8, ry + 5), lbl, fill=tc, font=f10)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--wt-png", type=Path, default=sky3.DEFAULT_WT_PNG)
    ap.add_argument("--from-donors", action="store_true")
    ap.add_argument("--from-png", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--proof-board", type=Path, default=None)
    ap.add_argument("--v1-4bpp", type=Path, default=None)
    args = ap.parse_args(argv)

    root = args.root.resolve()
    did = False

    if args.from_donors:
        grid = build_wind_tribe_4bpp_grid_from_donors(args.wt_png)
        write_4bpp_bundle(grid, root=root)
        print(f"[ok] Built 4BPP Wind Tribe assets ({OUT_4BPP}, {OUT_PNG}, {OUT_PAL})")
        did = True

    if args.from_png:
        grid = kit.decode_editable_png(root / OUT_PNG, 32, fallback_palette_rgb=_strip_palette_rgb())
        write_4bpp_bundle(grid, root=root)
        print(f"[ok] Imported {OUT_PNG} -> {OUT_4BPP}")
        did = True

    if args.check or not did:
        ok, msg = check_4bpp_bundle(root=root)
        print(f"[{'ok' if ok else 'FAIL'}] {msg}")
        if not ok:
            return 1

    if args.proof_board is not None:
        build_proof_board(args.proof_board, wt_png=args.wt_png, v1_4bpp=args.v1_4bpp, root=root)
        print(f"[ok] Proof board: {args.proof_board}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
