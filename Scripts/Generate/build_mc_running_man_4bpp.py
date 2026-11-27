#!/usr/bin/env python3
"""Deterministic 4BPP Preview Forge for Minish Cap Postman / Running Man ($74).

Converts the uploaded Minish Cap Postman runner sheet into a 128x32 (2,048 B)
4BPP sheet using stock Universal LW SP4 (`0 B` custom CGRAM DMA):
  - Red winged courier cap + backpack: 2-tone Coral (`2`) + Crimson (`10`)
  - Shirt & cap wings: Crisp White (`1`) + cool Silver (`6`)
  - Skin: Warm Peach (`4`) + Chestnut shade (`3`)
  - Shorts, boots & bag shade: Chestnut (`3`) + Ochre (`15`) / Gold buckle (`14`)
  - Outlines & dark soles/eyes: Crisp 1px `#292929` Charcoal (`5`)

Layout (8 x 16x32 vertical strips -> zero cropping on 16x27..29 frames):
  Col 0..2 ($00/$20, $02/$22, $04/$24): Down Running (3 stride frames)
  Col 3..4 ($06/$26, $08/$28):          Up Running   (2 opposing stride frames)
  Col 5..7 ($0A/$2A, $0C/$2C, $0E/$2E): Side Running (3 stride frames)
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
import yaze_4bpp_kit as kit  # noqa: E402

SOURCE_PNG = "Data/graphics/npcs/sources/mc_postman_runner_sheet.png"
OUT_4BPP = "Data/graphics/npcs/mc_running_man_4bpp.4bpp"
OUT_PNG = "Data/graphics/npcs/mc_running_man_4bpp_editable.png"
OUT_PAL = "Data/graphics/npcs/mc_running_man_4bpp_yaze_palette.pal"

FORBIDDEN_INDICES = mc_style.FORBIDDEN_LW_SP4_NONGREEN

# Segment bounding boxes (x, y, w, h) verified against mc_postman_runner_sheet.png:
# Running Down (row y=19..45): frames 1, 3, 5 (full stride alternation)
# Running Up   (row y=53..80): frames 1, 5
# Running Side (row y=85..113): frames 1, 3, 5
RUNNER_POSES: tuple[tuple[str, tuple[int, int, int, int]], ...] = (
    ("Down Run F0", (22, 20, 16, 26)),
    ("Down Run F1", (60, 21, 16, 25)),
    ("Down Run F2", (98, 20, 16, 26)),
    ("Up Run F0",   (22, 54, 16, 27)),
    ("Up Run F1",   (98, 54, 16, 27)),
    ("Side Run F0", (23, 86, 15, 28)),
    ("Side Run F1", (59, 87, 14, 27)),
    ("Side Run F2", (95, 87, 15, 27)),
)


def quant_runner_pixel(r: int, g: int, b: int) -> int:
    """Quantize MC Postman runner RGBs onto Universal LW SP4 (2-tone red + crisp outline)."""
    # Bright orange-red cap/bag highlight (248, 80, 16) -> 2 coral highlight
    if (r, g, b) == (248, 80, 16):
        return 2
    # Deeper cap/bag reds (208, 64, 32), (160, 40, 24), (112, 24, 16) -> 10 crimson shadow (dark maroon if <=115)
    if (r, g, b) in ((208, 64, 32), (160, 40, 24)):
        return 10
    if (r, g, b) == (112, 24, 16):
        return 5
    # Cool shirt/wing whites & subtle cool shade (avoid turning white cap wings/shirt blue!)
    if (r, g, b) == (192, 176, 176):
        return 1
    if (r, g, b) == (152, 136, 136):
        return 6
    if (r, g, b) == (112, 96, 96):
        return 5
    # Warm olive/brown pack & shorts (112, 72, 16), (160, 120, 64), (120, 80, 0) -> 3 chestnut / 15 ochre
    if (r, g, b) == (112, 72, 16) or (r, g, b) == (120, 80, 0):
        return 3
    if (r, g, b) == (160, 120, 64):
        return 15
    if (r, g, b) == (208, 176, 136):
        return 4
    return mc_style.quant_mc_lw_sp4_pixel(r, g, b, allow_greens=False)


def _extract_runner_pose(src: Image.Image, box: tuple[int, int, int, int]) -> list[list[int]]:
    bg = src.getpixel((0, 0))
    x0, y0, w, h = box
    clean = src.crop((x0, y0, x0 + w, y0 + h)).convert("RGBA")
    g = [[0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            p = clean.getpixel((x, y))
            if p[3] >= 128 and p[:3] != bg[:3]:
                g[y][x] = quant_runner_pixel(*p[:3])
    mc_style.fix_capcom_eye_pupils(clean, g)
    return mc_style.reoutline_perimeter_charcoal(g, reink_indices=(3, 6, 7, 10, 15))


def build_runner_grid_from_source(src_png: Path) -> list[list[int]]:
    im = Image.open(src_png).convert("RGBA")
    sheet = kit.new_grid(128, 32, 0)
    for idx, (_, box) in enumerate(RUNNER_POSES):
        pose = _extract_runner_pose(im, box)
        ph, pw = len(pose), len(pose[0])
        ox = idx * 16 + (16 - pw) // 2
        oy = 32 - ph
        for y in range(ph):
            for x in range(pw):
                v = pose[y][x]
                if v:
                    sheet[oy + y][ox + x] = v
    return sheet


def _strip_palette_rgb() -> list[tuple[int, int, int]]:
    return kit.make_unique_strip_palette(sky3.PALETTES_BGR555["lw_sp4"], preferred_indices=range(1, 8))


def _validate_grid(grid: list[list[int]]) -> None:
    if len(grid) != 32 or any(len(r) != 128 for r in grid):
        raise ValueError("Expected 128x32 grid")
    for y, row in enumerate(grid):
        for x, v in enumerate(row):
            if v in FORBIDDEN_INDICES or not (0 <= v <= 15):
                raise ValueError(f"Invalid/forbidden LW SP4 index {v} at ({x},{y})")


def write_bundle(grid: list[list[int]], *, root: Path = ROOT) -> list[Path]:
    _validate_grid(grid)
    pal_words = sky3.PALETTES_BGR555["lw_sp4"]
    strip_rgb = _strip_palette_rgb()
    p4, ppng, ppal = root / OUT_4BPP, root / OUT_PNG, root / OUT_PAL
    for p in (p4, ppng, ppal):
        p.parent.mkdir(parents=True, exist_ok=True)
    p4.write_bytes(kit.encode_yaze_4bpp_sheet(grid))
    kit.save_editable_png(grid, ppng, strip_rgb, include_strip=True)
    ppal.write_bytes(kit.encode_bgr555_pal(pal_words))
    return [p4, ppng, ppal]


def check_bundle(*, root: Path = ROOT) -> tuple[bool, str]:
    p4, ppng, ppal = root / OUT_4BPP, root / OUT_PNG, root / OUT_PAL
    raw = p4.read_bytes()
    if len(raw) != kit.YAZE_PAGE_BYTES:
        return False, f"expected 2048 B, got {len(raw)}"
    g = kit.decode_yaze_4bpp_sheet(raw, expected_height=32)
    _validate_grid(g)
    if kit.decode_editable_png(ppng, 32, fallback_palette_rgb=_strip_palette_rgb()) != g:
        return False, "PNG mismatch vs .4bpp"
    if ppal.read_bytes() != kit.encode_bgr555_pal(sky3.PALETTES_BGR555["lw_sp4"]):
        return False, ".pal mismatch"
    sha = hashlib.sha256(raw).hexdigest()[:12]
    used = sorted({v for r in g for v in r if v})
    return True, f"mc_running_man_4bpp: 2,048 B linear 4BPP bit-exact (used={used}, sha={sha})"


def build_proof_board(out_path: Path, *, src_png: Path, root: Path = ROOT) -> None:
    src = Image.open(src_png).convert("RGBA")
    bg = src.getpixel((0, 0))
    grid = kit.decode_yaze_4bpp_sheet((root / OUT_4BPP).read_bytes(), expected_height=32)
    rgb = kit.palette_words_to_rgb(sky3.PALETTES_BGR555["lw_sp4"])
    pal = [(0, 0, 0, 0)] + [c + (255,) for c in rgb[1:16]]

    def _to_im(g: Sequence[Sequence[int]]) -> Image.Image:
        h, w = len(g), len(g[0])
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        px = im.load()
        for y in range(h):
            for x in range(w):
                if g[y][x]:
                    px[x, y] = pal[g[y][x]]
        return im

    def _donor_im(box: tuple[int, int, int, int]) -> Image.Image:
        x0, y0, w, h = box
        sub = src.crop((x0, y0, x0 + w, y0 + h)).copy()
        px = sub.load()
        for y in range(h):
            for x in range(w):
                if px[x, y][:3] == bg[:3]:
                    px[x, y] = (0, 0, 0, 0)
        return sub

    f14, f11, f10 = sky3._font(14), sky3._font(11), sky3._font(10)
    W, H = 1120, 620
    board = Image.new("RGBA", (W, H), (14, 19, 30, 255))
    dr = ImageDraw.Draw(board)
    dr.rectangle([0, 0, W, 48], fill=(22, 32, 52, 255))
    dr.text((16, 8), "MC RUNNING MAN ($74 OW $00 REPLACEMENT PREVIEW): CAPCOM POSTMAN DONOR vs 4BPP LW SP4", fill=(255, 228, 120), font=f14)
    dr.text((16, 28), "8 full 16x32 vertical strips (Down x3, Up x2, Side x3 | 2-tone Coral/Crimson cap + 0 B custom CGRAM DMA | Preview Only)", fill=(172, 206, 240), font=f10)

    card_w, card_h = 262, 166
    for i, (label, box) in enumerate(RUNNER_POSES):
        ci, ri = i % 4, i // 4
        bx = 18 + ci * (card_w + 10)
        by = 62 + ri * (card_h + 10)
        dr.rectangle([bx, by, bx + card_w, by + card_h], fill=(21, 29, 45, 255), outline=(66, 94, 138, 255))
        dr.rectangle([bx, by, bx + card_w, by + 22], fill=(28, 42, 68, 255), outline=(66, 94, 138, 255))
        dr.text((bx + 10, by + 4), label, fill=(238, 246, 255), font=f11)
        dr.rounded_rectangle([bx + 8, by + 28, bx + card_w - 8, by + card_h - 20], radius=6, fill=(76, 140, 68, 255))

        dim = _donor_im(box)
        pose_g = [row[i * 16 : (i + 1) * 16] for row in grid]
        cim = _to_im(pose_g)
        for col_i, (clabel, im) in enumerate((("Donor", dim), ("4BPP SP4", cim))):
            z = im.resize((im.width * 3, im.height * 3), Image.Resampling.NEAREST)
            cx = bx + 72 + col_i * 116
            board.alpha_composite(z, (cx - z.width // 2, by + card_h - 24 - z.height))
            dr.text((cx - 24, by + card_h - 17), clabel, fill=(140, 236, 184) if col_i == 1 else (196, 214, 238), font=f10)

    y_bot = 420
    dr.rectangle([18, y_bot, W - 18, H - 14], fill=(20, 27, 42, 255), outline=(64, 92, 134, 255))
    dr.text((32, y_bot + 8), "COMPILED 128x32 LINEAR 4BPP SHEET (2,048 B -> READY FOR SLOT 3 $C2 STREAMER ON OW $00)", fill=(255, 226, 130), font=f11)
    sh = _to_im(grid).resize((128 * 4, 32 * 4), Image.Resampling.NEAREST)
    board.alpha_composite(sh, (32, y_bot + 34))
    dr.text((570, y_bot + 42), "Proposed ASM Hook Plan (Gate 2 Pending Approval):", fill=(238, 246, 255), font=f11)
    dr.text((570, y_bot + 64), "- Replace vanilla ALTTP Running Man ($74) OAM drawer on OW $00", fill=(196, 214, 238), font=f10)
    dr.text((570, y_bot + 82), "- Stream 2,048 B into Slot 3 ($C0-$FF) -> 0 Slot-1 contention w/ Wayward/Ranch", fill=(140, 236, 184), font=f10)
    dr.text((570, y_bot + 100), "- Preserve running_man_epona.asm anti-loop & dash interactions", fill=(196, 214, 238), font=f10)
    dr.text((570, y_bot + 118), "- Credits: skip Post Office BG (ripped by Rakia); MC Postman sprite only", fill=(196, 214, 238), font=f10)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--src-png", type=Path, default=ROOT / SOURCE_PNG)
    ap.add_argument("--from-source", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--proof-board", type=Path, default=None)
    args = ap.parse_args(argv)
    root = args.root.resolve()
    if args.from_source:
        g = build_runner_grid_from_source(args.src_png)
        write_bundle(g, root=root)
        print(f"[ok] Built MC Running Man 4BPP assets ({OUT_4BPP})")
    ok, msg = check_bundle(root=root)
    print(f"[{'ok' if ok else 'FAIL'}] {msg}")
    if not ok:
        return 1
    if args.proof_board is not None:
        build_proof_board(args.proof_board, src_png=args.src_png, root=root)
        print(f"[ok] Proof board: {args.proof_board}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
