#!/usr/bin/env python3
"""Render non-destructive Unified Minish Cap 4BPP Style Preview Boards.

Compares current baked Wayward Villager / Ranch / MC Donor sprites against the
unified ALTTP/Minish Cap `lw_sp4_universal` standard (crisp 1px `#292929`
charcoal perimeter outlines, 2-tone Coral/Crimson hair shading on Anju/MC reds,
and stray-green removal on neutral robes like Wise Staff Elder).
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Sequence

from PIL import Image, ImageDraw

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import build_mc_npc_donors_art as mcd  # noqa: E402
import build_sky_npc_sheets as sky3  # noqa: E402
import build_wayward_npcs_art as w1  # noqa: E402
import build_wayward_wave2_art as w2  # noqa: E402
import mc_lw_sp4_style as mc_style  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402

LW_SP4_RGB = kit.palette_words_to_rgb(kit.BUILTIN_PALETTES_BGR555["lw_sp4_universal"])


def _sub(grid: Sequence[Sequence[int]], x0: int, y0: int, w: int, h: int) -> list[list[int]]:
    return [list(row[x0 : x0 + w]) for row in grid[y0 : y0 + h]]


def _vcat(top: list[list[int]], bot: list[list[int]]) -> list[list[int]]:
    return top + bot


def _trim_grid(grid: Sequence[Sequence[int]]) -> list[list[int]]:
    h = len(grid)
    w = len(grid[0]) if h else 0
    xs = [x for y in range(h) for x in range(w) if grid[y][x] != 0]
    ys = [y for y in range(h) for x in range(w) if grid[y][x] != 0]
    if not xs or not ys:
        return [[0]]
    x0, x1 = min(xs), max(xs) + 1
    y0, y1 = min(ys), max(ys) + 1
    return [list(grid[y][x0:x1]) for y in range(y0, y1)]


def _to_rgba(grid: Sequence[Sequence[int]]) -> Image.Image:
    h = len(grid)
    w = len(grid[0]) if h else 0
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = im.load()
    for y in range(h):
        for x in range(w):
            v = grid[y][x]
            if v:
                px[x, y] = LW_SP4_RGB[v] + (255,)
    return im


def _extract_wayward_poses(root: Path = ROOT) -> list[tuple[str, list[list[int]], list[list[int]], str]]:
    g_w1 = w1.decode_rom_blocks((root / "Data/graphics/npcs/wayward_wave1.4bpp").read_bytes())
    g_w2 = w2.decode_rom_blocks((root / "Data/graphics/npcs/wayward_wave2.4bpp").read_bytes())
    g_mc = w2.decode_rom_blocks((root / "Data/graphics/npcs/wayward_mc_cast.4bpp").read_bytes())
    g_rn = w2.decode_rom_blocks((root / "Data/graphics/npcs/ranch_mc_cast.4bpp").read_bytes())

    malon = _trim_grid(_vcat(_sub(g_w1, 64, 0, 16, 16), _sub(g_w1, 96, 16, 16, 8)))
    talon = _trim_grid(_sub(g_rn, 0, 0, 24, 32))
    dairy_hand = _trim_grid(_vcat(_sub(g_rn, 48, 0, 16, 16), _sub(g_rn, 64, 16, 16, 8)))
    peddler = _trim_grid(_sub(g_w2, 0, 0, 32, 32))
    postman = _trim_grid(_vcat(_sub(g_w2, 32, 0, 16, 16), _sub(g_w2, 32, 16, 16, 8)))
    carpenter = _trim_grid(_vcat(_sub(g_w2, 64, 0, 16, 16), _sub(g_w2, 48, 16, 16, 8)))
    anju = _trim_grid(_vcat(_sub(g_w2, 96, 0, 16, 16), _sub(g_w2, 64, 16, 16, 8)))
    granny = _trim_grid(_vcat(_sub(g_w2, 80, 16, 16, 16), _sub(g_w2, 64, 24, 16, 8)))
    wise_elder = _trim_grid(_vcat(_sub(g_w2, 96, 16, 16, 16), _sub(g_w2, 112, 16, 16, 8)))
    mc_elder = _trim_grid(_vcat(_sub(g_mc, 48, 0, 16, 16), _sub(g_mc, 48, 16, 16, 8)))

    return [
        ("Malon [Ref]", malon, malon, "baseline OK"),
        ("Talon [Ref]", talon, talon, "baseline OK"),
        ("Dairy Hand [Ref]", dairy_hand, dairy_hand, "baseline OK"),
        ("Pack Peddler", peddler, mc_style.harmonize_wayward_pose(peddler), "1px #292929"),
        ("Postman", postman, mc_style.harmonize_wayward_pose(postman), "1px #292929"),
        ("Carpenter", carpenter, mc_style.harmonize_wayward_pose(carpenter), "cap/hair ink"),
        ("Anju", anju, mc_style.harmonize_wayward_pose(anju, enrich_red_hair=True), "2-tone red + ink"),
        ("Sweet Granny", granny, mc_style.harmonize_wayward_pose(granny), "bonnet ink"),
        ("Wise Elder", wise_elder, mc_style.harmonize_wayward_pose(wise_elder, replace_stray_green=True), "fix green + ink"),
        ("MC Elder", mc_elder, mc_style.harmonize_wayward_pose(mc_elder), "1px #292929"),
    ]


def build_wayward_unified_board(out_path: Path, *, root: Path = ROOT) -> None:
    travelers = _extract_wayward_poses(root)
    f14, f11, f10 = sky3._font(14), sky3._font(11), sky3._font(10)

    W, H = 1360, 916
    board = Image.new("RGBA", (W, H), (14, 19, 30, 255))
    dr = ImageDraw.Draw(board)

    dr.rectangle([0, 0, W, 50], fill=(22, 32, 52, 255))
    dr.text((16, 8), "UNIFIED MINISH CAP 4BPP ART STANDARD: WAYWARD TRAVELERS + READY MC DONOR CAST (PREVIEW ONLY)", fill=(255, 228, 120), font=f14)
    dr.text((16, 29), "Universal LW SP4 | Target style: Malon/Talon crisp 1px #292929 outline + 2-tone Coral/Crimson hair (2+10) + clean neutral robes (0 stray green)", fill=(172, 206, 240), font=f10)

    # Top panel: Wayward & Ranch travelers (2 rows x 5 cards, Current vs Unified at 3x)
    dr.text((18, 58), "1. WAYWARD VILLAGER & RANCH TRAVELERS — CURRENT BAKED vs UNIFIED MC STYLE (3x on Grass)", fill=(140, 236, 184), font=f11)
    card_w, card_h = 258, 160
    for i, (name, cur_g, new_g, note) in enumerate(travelers):
        ci, ri = i % 5, i // 5
        bx = 18 + ci * (card_w + 8)
        by = 78 + ri * (card_h + 10)
        dr.rectangle([bx, by, bx + card_w, by + card_h], fill=(22, 30, 46, 255), outline=(66, 94, 138, 255))
        dr.rectangle([bx, by, bx + card_w, by + 22], fill=(28, 42, 68, 255), outline=(66, 94, 138, 255))
        dr.text((bx + 8, by + 4), name, fill=(242, 248, 255), font=f11)
        dr.text((bx + card_w - len(note) * 6 - 8, by + 5), note, fill=(140, 236, 184) if "baseline" not in note else (168, 198, 226), font=f10)

        # Mini grass patch inside card
        dr.rounded_rectangle([bx + 8, by + 26, bx + card_w - 8, by + card_h - 20], radius=6, fill=(76, 140, 68, 255), outline=(48, 92, 44, 255))
        scale = 3
        for col_i, (lbl, gg) in enumerate((("Cur", cur_g), ("Unified", new_g))):
            im = _to_rgba(gg)
            zoom = im.resize((im.width * scale, im.height * scale), Image.Resampling.NEAREST)
            cx = bx + 68 + col_i * 120
            bot_y = by + card_h - 26
            board.alpha_composite(zoom, (cx - zoom.width // 2, bot_y - zoom.height))
            dr.text((cx - 18, by + card_h - 17), lbl, fill=(140, 236, 184) if col_i == 1 else (196, 214, 238), font=f10)

    # Bottom panel: 21 additional staged MC Donor sheets (Pose 0 Current vs Harmonized #292929)
    y_bot = 426
    dr.rectangle([18, y_bot, W - 18, H - 14], fill=(20, 27, 42, 255), outline=(64, 92, 134, 255))
    dr.text((30, y_bot + 8), "2. ADDITIONAL MINISH CAP DONORS IN Data/graphics/npcs/ (mc_*.4bpp) — UNWIRED POOL WITH UNIFIED #292929 HARMONIZATION (2x)", fill=(255, 226, 130), font=f11)

    donor_files = [
        p for p in sorted((root / "Data/graphics/npcs").glob("mc_*.4bpp"))
        if p.stem not in ("mc_talon", "mc_elder", "mc_running_man_4bpp")
    ]
    cols = 7
    cell_w, cell_h = 186, 136
    for idx, p in enumerate(donor_files[:21]):
        ci, ri = idx % cols, idx // cols
        bx = 28 + ci * (cell_w + 2)
        by = y_bot + 32 + ri * (cell_h + 6)
        raw = p.read_bytes()
        sheet = kit.decode_yaze_4bpp_sheet(raw, expected_height=32)
        pose0 = _trim_grid(_sub(sheet, 0, 0, 32, 32))
        clean_green = p.stem in ("mc_donor_18_staff_elder", "mc_donor_07_bonnet_cook", "mc_donor_10_orange_pigtails")
        harm0 = mc_style.harmonize_wayward_pose(pose0, enrich_red_hair=(p.stem == "mc_donor_09_blue_skirt_girl"), replace_stray_green=clean_green)

        short = p.stem.replace("mc_donor_", "#").replace("_", " ")
        if len(short) > 26:
            short = short[:25] + "."
        dr.rectangle([bx, by, bx + cell_w - 6, by + cell_h - 4], fill=(26, 36, 56, 255), outline=(58, 84, 122, 255))
        dr.text((bx + 6, by + 4), short, fill=(228, 240, 255), font=f10)
        dr.rounded_rectangle([bx + 6, by + 20, bx + cell_w - 12, by + cell_h - 22], radius=4, fill=(76, 140, 68, 255))

        for k, (lbl, gg) in enumerate((("Cur", pose0), ("Uni", harm0))):
            im = _to_rgba(gg)
            zoom = im.resize((im.width * 2, im.height * 2), Image.Resampling.NEAREST)
            cx = bx + 48 + k * 84
            bot_y = by + cell_h - 26
            board.alpha_composite(zoom, (cx - zoom.width // 2, bot_y - zoom.height))
            dr.text((cx - 10, by + cell_h - 18), lbl, fill=(140, 236, 184) if k == 1 else (196, 214, 238), font=f10)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    build_wayward_unified_board(args.out, root=args.root.resolve())
    print(f"[ok] Wayward unified style board: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
