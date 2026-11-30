#!/usr/bin/env python3
"""Deterministic 4BPP Sprite Sheet Forge for The Sky Loomi ($2F, Slot 1 $40-$7F).

Keeps recolorable Sky Loomi poses ($00..$06: Blue/Pink/Gold/Green Villagers &
Lakitu Cloud-Riders, plus Giant Sky Feather & Cumulus Clouds) strictly within
3BPP-compatible indices 0..7 so OAM palette swaps (`lw_sp4`, `lw_sp3`, `aux3_0a`,
`aux3_03`, `lw_sp2`) work with 0 B custom CGRAM DMA, while unlocking full 14-color
Universal LW SP4 4BPP detail on the `lw_sp4`-exclusive Loomi cast:
  - Sky Elder Gentari ($07): 2-tone Coral + Crimson robe (`2`/`10`), Gold crown/
    trim (`14`/`15`), and silver-white beard (`1`/`6`).
  - Feather-Carrying Sky Loomi ($08): genuine Green tunic (`11`/`12`), Blue wizard
    cap (`6`/`7`), and Sun-Gold collar (`14`/`15`).

Outputs:
  - Data/graphics/npcs/sky_loomi_4bpp.4bpp            (2,048 B linear 4BPP)
  - Data/graphics/npcs/sky_loomi_4bpp_editable.png    (128x40 indexed PNG + swatch strip)
  - Data/graphics/npcs/sky_loomi_4bpp_yaze_palette.pal (32 B BGR555 LW SP4)
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import sys
from typing import Sequence

from PIL import Image, ImageDraw

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import build_sky_npc_sheets as sky3  # noqa: E402
import mc_lw_sp4_style as mc_style  # noqa: E402
import sheet_codec  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402

OUT_4BPP = "Data/graphics/npcs/sky_loomi_4bpp.4bpp"
OUT_PNG = "Data/graphics/npcs/sky_loomi_4bpp_editable.png"
OUT_PAL = "Data/graphics/npcs/sky_loomi_4bpp_yaze_palette.pal"

FORBIDDEN_INDICES = mc_style.FORBIDDEN_LW_SP4_REDUNDANT
REQUIRED_HIGH_HALF = frozenset({10, 11, 12, 14, 15})


def _crop_sp4_loomi_grid(ms: Image.Image, box: tuple[int, int, int, int], *, allow_greens: bool) -> list[list[int]]:
    sub = ms.crop(box).convert("RGBA")
    w, h = sub.size
    g = [[0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            r, gg, b, a = sub.getpixel((x, y))
            if a >= 128:
                g[y][x] = mc_style.quant_mc_lw_sp4_pixel(r, gg, b, allow_greens=allow_greens)
    mc_style.fix_capcom_eye_pupils(sub, g)
    return g


def _in_sp4_only_block(x: int, y: int) -> bool:
    """Return True if sheet pixel (x, y) belongs exclusively to lw_sp4 ($07 Gentari / $08 Feather Body)."""
    if y < 16:
        return False
    # Row 1: B8..B10 (x=0..47) Gentari, B11 (x=48..63) Feather Body, and bottom-right 8x8 ($7F: x=120..127, y=24..31)
    if x < 64:
        return True
    if x >= 120 and y >= 24:
        return True
    return False


def build_sky_loomi_4bpp_grid_from_donors(minish_png: Path = sky3.DEFAULT_MINISH_PNG) -> list[list[int]]:
    ms = Image.open(minish_png).convert("RGBA")
    # Start from the exact validated 3BPP base sheet so shared Ground/Cloud Loomi, Clouds & Feather
    # remain bit-exact compatible with SP3 Pink / SP5 Green / SP6 Gold / SP2 Cloud palettes (indices 0..7).
    sheet = sky3.build_loomi_grid_from_donors(minish_png)

    # Clear SP4-exclusive regions (Elder Gentari B8..B10 and Feather-Carrier body B11 + $7F) and re-render in 4BPP.
    for y in range(16, 32):
        for x in range(128):
            if _in_sp4_only_block(x, y):
                sheet[y][x] = 0

    g_el_i = _crop_sp4_loomi_grid(ms, (84, 243, 99, 270), allow_greens=False)
    g_el_w = _crop_sp4_loomi_grid(ms, (113, 243, 130, 270), allow_greens=False)
    g_feath_pic = _crop_sp4_loomi_grid(ms, (476, 41, 492, 65), allow_greens=True)

    sky3._blit_block(sheet, g_el_i, 0, 16, sy0=0, sh=16)
    sky3._blit_block(sheet, g_el_i, 16, 16, sy0=11, sh=16)
    sky3._blit_block(sheet, g_el_w, 32, 16, sx0=0, sy0=11, sw=16, sh=16)
    sky3._blit_block(sheet, g_feath_pic, 48, 16, sy0=8, sh=16)
    sky3._blit_block(sheet, g_feath_pic, 120, 24, sx0=4, sy0=0, sw=8, sh=8)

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
            if not _in_sp4_only_block(x, y) and v >= 8:
                raise ValueError(f"Recolorable shared Loomi/Cloud/Feather pixel ({x},{y}) used high-half index {v}")
            used.add(v)
    missing_hi = REQUIRED_HIGH_HALF - used
    if missing_hi:
        raise ValueError(f"4BPP Loomi sheet missing expected high-half indices {sorted(missing_hi)} (used={sorted(used)})")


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

    p4.write_bytes(kit.encode_yaze_4bpp_sheet(grid))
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
    return True, f"sky_loomi_4bpp: 2,048 B linear 4BPP + PNG + .pal bit-exact (used={used}, sha={sha})"


def _pal_rgba_4bpp(pal_key: str) -> list[tuple[int, int, int, int]]:
    rgb = kit.palette_words_to_rgb(sky3.PALETTES_BGR555[pal_key])
    return [(0, 0, 0, 0)] + [c + (255,) for c in rgb[1:16]]


def _compose_4bpp_cast(grid: Sequence[Sequence[int]]) -> dict[str, Image.Image]:
    def draw(pieces: list[tuple[int, int, int, int, str, bool]], cw: int, ch: int) -> Image.Image:
        out = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        for dx, dy, tile_idx, size_px, pal_key, hflip in pieces:
            pal = _pal_rgba_4bpp(pal_key)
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
        "blue_down": draw([(0, 10, 0x02, 16, "lw_sp4", False), (0, 0, 0x00, 16, "lw_sp4", False)], 16, 26),
        "pink_cloud": draw([(3, 0, 0x00, 16, "lw_sp3", False), (0, 15, 0x2A, 16, "lw_sp2", False), (16, 15, 0x2E, 8, "lw_sp2", False)], 22, 26),
        "elder_idle": draw([(0, 11, 0x22, 16, "lw_sp4", False), (0, 0, 0x20, 16, "lw_sp4", False)], 16, 27),
        "elder_wave": draw([(0, 11, 0x24, 16, "lw_sp4", False), (0, 0, 0x20, 16, "lw_sp4", False)], 16, 27),
        "feather_loomi": draw(
            [
                (0, 0, 0x28, 16, "lw_sp2", False),
                (4, 15, 0x3E, 8, "lw_sp2", False),
                (11, 16, 0x26, 16, "lw_sp4", False),
                (15, 8, 0x3F, 8, "lw_sp4", False),
            ],
            27,
            32,
        ),
    }


def _render_sheet(grid: Sequence[Sequence[int]], scale: int = 3) -> Image.Image:
    pal = _pal_rgba_4bpp("lw_sp4")
    im = Image.new("RGBA", (128, 32), (24, 30, 44, 255))
    for y in range(32):
        for x in range(128):
            v = grid[y][x]
            if v:
                im.putpixel((x, y), pal[v])
    return im.resize((128 * scale, 32 * scale), Image.Resampling.NEAREST)


def build_proof_board(out_path: Path, *, minish_png: Path = sky3.DEFAULT_MINISH_PNG, root: Path = ROOT) -> None:
    ms = Image.open(minish_png).convert("RGBA")

    # Assemble donor feather_loomi directly from Minish.png pieces to show exact Capcom colors
    def clean_box(box: tuple[int, int, int, int]) -> Image.Image:
        return ms.crop(box).convert("RGBA")

    donor_feath = Image.new("RGBA", (27, 32), (0, 0, 0, 0))
    donor_feath.alpha_composite(clean_box((464, 2, 478, 18)), (1, 0))
    donor_feath.alpha_composite(clean_box((467, 41, 475, 49)), (4, 15))
    donor_feath.alpha_composite(clean_box((476, 41, 492, 65)), (11, 8))

    donors = {
        "elder_idle": clean_box((84, 243, 99, 270)),
        "elder_wave": clean_box((113, 243, 130, 270)),
        "feather_loomi": donor_feath,
        "blue_down": clean_box((609, 79, 625, 105)),
    }

    g3 = sheet_codec.sheet_to_grid((root / sky3.SHEET_CONFIGS["sky_loomi"]["bin3"]).read_bytes())
    g4 = kit.decode_yaze_4bpp_sheet((root / OUT_4BPP).read_bytes(), expected_height=32)
    c3 = sky3.compose_loomi_cast(g3)
    c4 = _compose_4bpp_cast(g4)

    W, H = 980, 620
    board = Image.new("RGBA", (W, H), (14, 19, 30, 255))
    dr = ImageDraw.Draw(board)
    f14, f11, f10 = sky3._font(14), sky3._font(11), sky3._font(10)

    dr.rectangle([0, 0, W, 48], fill=(22, 32, 52, 255))
    dr.text((16, 8), "SKY LOOMI ($F7) 4BPP PREVIEW: ELDER GENTARI + FEATHER LOOMI + PRESERVED RECOLORS", fill=(255, 228, 120), font=f14)
    dr.text((16, 28), "SP4-exclusive B8..B11+$7F unlock 4BPP (Red robe, Green tunic, Gold trim) | B0..B7/Clouds/Feather stay 0..7 for SP3/SP5/SP6 swaps", fill=(172, 206, 240), font=f10)

    cards = [
        ("Sky Elder Gentari (Idle) — Red Robe & Gold Crown", "elder_idle", "elder_idle"),
        ("Sky Elder Gentari (Wave) — Crimson + Coral Shade", "elder_wave", "elder_wave"),
        ("Feather-Carrier Loomi — Green Tunic + Gold Collar", "feather_loomi", "feather_loomi"),
        ("Shared Sky-Blue / Cloud Loomi (0..7 Preserved)", "blue_down", "blue_down_idle"),
    ]
    scale = 4
    for i, (title, key, c3_key) in enumerate(cards):
        ci, ri = i % 2, i // 2
        bx = 18 + ci * 476
        by = 62 + ri * 176
        dr.rectangle([bx, by, bx + 464, by + 164], fill=(21, 29, 45, 255), outline=(66, 94, 138, 255))
        dr.rectangle([bx, by, bx + 464, by + 22], fill=(28, 42, 68, 255), outline=(66, 94, 138, 255))
        dr.text((bx + 10, by + 4), title, fill=(238, 246, 255), font=f11)

        # Also show Pink Cloud-Rider next to Shared Blue Loomi in card 4
        cols = (("Donor", donors[key]), ("3BPP ($F7)", c3[c3_key]), ("4BPP Candidate", c4[key]))
        for col_i, (clabel, im) in enumerate(cols):
            cx = bx + 78 + col_i * 150
            sw, sh = im.size
            zoom = im.resize((sw * scale, sh * scale), Image.Resampling.NEAREST)
            board.alpha_composite(zoom, (cx - (sw * scale) // 2, by + 144 - sh * scale))
            dr.text((cx - 38, by + 148), clabel, fill=(140, 236, 184) if col_i == 2 else (196, 214, 238), font=f10)

    y_bot = 424
    dr.rectangle([18, y_bot, W - 18, H - 14], fill=(20, 27, 42, 255), outline=(64, 92, 134, 255))
    dr.text((32, y_bot + 8), "FULL 128x32 SLOT-1 SHEETS ($40..$7F) — 3BPP ($F7) vs 4BPP CANDIDATE (PREVIEW ONLY)", fill=(255, 226, 130), font=f11)
    board.alpha_composite(_render_sheet(g3, scale=3), (32, y_bot + 30))
    board.alpha_composite(_render_sheet(g4, scale=3), (504, y_bot + 30))
    dr.text((32, y_bot + 132), "3BPP gF7_loomi: Gentari & Feather Picori forced to blue/brown (0..7) | Recolors: Blue/Pink/Gold/Green OK", fill=(196, 214, 238), font=f10)
    dr.text((32, y_bot + 150), "4BPP sky_loomi_4bpp: Gentari gets 2/10 Crimson + 14/15 Gold; Feather-Carrier gets 11/12 Green; SP3/5/6 swaps 100% preserved", fill=(140, 236, 184), font=f10)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--minish-png", type=Path, default=sky3.DEFAULT_MINISH_PNG)
    ap.add_argument("--from-donors", action="store_true")
    ap.add_argument("--from-png", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--proof-board", type=Path, default=None)
    args = ap.parse_args(argv)

    root = args.root.resolve()
    did = False

    if args.from_donors:
        grid = build_sky_loomi_4bpp_grid_from_donors(args.minish_png)
        write_4bpp_bundle(grid, root=root)
        print(f"[ok] Built 4BPP Sky Loomi assets ({OUT_4BPP}, {OUT_PNG}, {OUT_PAL})")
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
        build_proof_board(args.proof_board, minish_png=args.minish_png, root=root)
        print(f"[ok] Proof board: {args.proof_board}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
