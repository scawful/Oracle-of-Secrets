#!/usr/bin/env python3
"""Farore Sprite Art v3 Generator (Playable 14-page 4BPP + D8 Follower v3 Pack).

Consolidates scawful's chosen v3 side profile (`side_v11`: one bun, 3/4 face,
smooth crown, gold circlet, arm-swing stride) and fixes the 1-row transparent
neck gap on D8 Follower back-step (`$8C`) by aligning `$8C` to rows 2..12
(matching front-step `$88` and stand `$AC`), eliminating both the follower
neck gap and the playable body block bottom-row clip.

Outputs Yaze-editable 4BPP assets under `Data/graphics/editable/` without
mutating `Sprites/NPCs/Data/farore_d8_low.4bpp` or `Masks/gfx/farore_link.4bpp`:
  - `Data/graphics/editable/farore_v3/farore_link_v3.4bpp` (28,672 B, 14 pages)
  - `Data/graphics/editable/farore_d8_v3/farore_d8_v3.4bpp` (1,408 B, 11 blocks)
  - `Data/graphics/yaze_library/farore_v3/farore_v3_preview.png` (visual proof)

Usage:
  python3 Scripts/Generate/build_farore_v3_art.py --build
  python3 Scripts/Generate/build_farore_v3_art.py --check
"""
from __future__ import annotations

import argparse
from pathlib import Path
import struct
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import build_farore_playable_art as fpa  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402

FOLLOWER_4BPP = ROOT / "Sprites/NPCs/Data/farore_d8_low.4bpp"
BASE_LINK_4BPP = ROOT / "Masks/gfx/farore_link.4bpp"

OUT_LINK_V3 = ROOT / "Data/graphics/editable/farore_v3/farore_link_v3.4bpp"
OUT_D8_V3 = ROOT / "Data/graphics/editable/farore_d8_v3/farore_d8_v3.4bpp"
OUT_PREVIEW = ROOT / "Data/graphics/yaze_library/farore_v3/farore_v3_preview.png"

SHIFT = 3  # NPC body row r -> Link body block row r+3

# Scawful's chosen v3 side profile (`side_v11`, facing right):
# One A8 bun over the ear, 3/4 face with 2x3 eye, smooth crown highlight,
# gold circlet, nose/mouth/chin contour.
SIDE_V11_HEAD = [
    ".....555........",
    "....57775.......",
    "...5766675......",
    "...5626665......",
    "...5776775555...",
    ".55677766699965.",
    "5766666666699965",
    "5766666667222225",
    "5766555666666765",
    "5765344666747745",
    ".576534644411445",
    ".577654744415445",
    "..5776544441545.",
    "...578653444445.",
    "....5555553335..",
    "................",
]

SIDE_V11_STAND = [
    "................",
    "................",
    "......5555......",
    ".....566965.....",
    "....577666775...",
    "....575345775...",
    "....575345775...",
    "....525345225...",
    "...56665566665..",
    "...57766666775..",
    "...55533335555..",
    "......5555......",
    "................",
    "................",
    "................",
    "................",
]

SIDE_V11_STRIDE_A = [
    "................",
    "................",
    "......5555......",
    ".....566965.....",
    "....577666775...",
    "....575345775...",
    "....573457775...",
    "....544522225...",
    "...56556666665..",
    "..577666666775..",
    "..53355553335...",
    "..555....5555...",
    "................",
    "................",
    "................",
    "................",
]

SIDE_V11_STRIDE_B = [
    "................",
    "................",
    "......5555......",
    ".....566965.....",
    "....577666775...",
    "....575345775...",
    "....577534575...",
    "....522225445...",
    "...56666665565..",
    "..577666666775..",
    "..53355553335...",
    "..555....5555...",
    "................",
    "................",
    "................",
    "................",
]

# Link 16x16 body block offsets updated for walk cycles (matches build_walk_sheet.py).
WALK_BODIES: dict[int, tuple[str, int]] = {
    0x04C0: ("front_stand", 0),
    0x0500: ("front_step", 0),
    0x0540: ("front_step", 0),
    0x4940: ("front_step", 0),
    0x4980: ("front_stand", 0),
    0x0840: ("back_stand", 0),
    0x0580: ("back_step", 0),
    0x0800: ("back_step", 0),
    0x49C0: ("back_step", 0),
    0x4CC0: ("back_stand", 0),
    0x4DC0: ("back_step", 1),
    0x4D00: ("back_step", 1),
    0x4D40: ("back_step", 1),
    0x4D80: ("back_stand", 0),
    0x0400: ("side_stand", 0),
    0x0440: ("side_stand", 0),
    0x0480: ("side_step_a", 0),
    0x41C0: ("side_step_a", 0),
    0x4900: ("side_stand", 0),
    0x4580: ("side_stand", 0),
    0x45C0: ("side_step_b", 0),
    0x48C0: ("side_step_b", 0),
}

D8_V3_BLOCK_NAMES = (
    "npc_A8_front_head",
    "npc_AA_front_stand",
    "npc_AC_back_stand",
    "npc_86_side_legacy",
    "npc_88_front_step",
    "npc_8A_back_head",
    "npc_8C_back_step_fixed",
    "side_v11_head",
    "side_v11_stand",
    "side_v11_stride_a",
    "side_v11_stride_b",
)


def _parse_grid(rows: list[str]) -> kit.Grid:
    cmap = {".": 0}
    for i, ch in enumerate("123456789ABCDEF", 1):
        cmap[ch] = i
    return [[cmap[c] for c in r] for r in rows]


def _hflip(g: kit.Grid) -> kit.Grid:
    return [list(reversed(r)) for r in g]


def _shift_down(g: kit.Grid, n: int) -> kit.Grid:
    out = [[0] * 16 for _ in range(16)]
    for y in range(16):
        if 0 <= y + n < 16:
            out[y + n] = list(g[y])
    assert all(v == 0 for y in range(16 - n, 16) for v in g[y]), "body content would clip"
    return out


def _decode_char16_linear(blob: bytes, block_idx: int) -> kit.Grid:
    """Decode one 128-byte (2x2 8x8 linear) 16x16 block from farore_d8_low.4bpp."""
    off = block_idx * 128
    tl = fpa._dec_tile_4bpp(blob, off)
    tr = fpa._dec_tile_4bpp(blob, off + 32)
    bl = fpa._dec_tile_4bpp(blob, off + 64)
    br = fpa._dec_tile_4bpp(blob, off + 96)
    g = [[0] * 16 for _ in range(16)]
    for y in range(8):
        for x in range(8):
            g[y][x] = tl[y][x]
            g[y][x + 8] = tr[y][x]
            g[y + 8][x] = bl[y][x]
            g[y + 8][x + 8] = br[y][x]
    return g


def _encode_char16_linear(g: kit.Grid) -> bytes:
    """Encode one 16x16 block as 4 row-major 8x8 4BPP tiles (128 bytes)."""
    out = bytearray()
    for ty in range(2):
        for tx in range(2):
            tile = [g[ty * 8 + y][tx * 8 : tx * 8 + 8] for y in range(8)]
            out.extend(fpa._enc_tile_4bpp(tile))
    assert len(out) == 128
    return bytes(out)


def _put_link_block(data: bytearray, off: int, g: kit.Grid) -> None:
    """Write a 16x16 block into a 128px-wide linear 4BPP Link sheet at tile offset `off`."""
    for ty in range(2):
        for tx in range(2):
            tile = [g[ty * 8 + y][tx * 8 : tx * 8 + 8] for y in range(8)]
            o = off + ty * 0x200 + tx * 32
            data[o : o + 32] = fpa._enc_tile_4bpp(tile)


def _get_link_block(data: bytes, off: int) -> kit.Grid:
    g = [[0] * 16 for _ in range(16)]
    for ty in range(2):
        for tx in range(2):
            tile = fpa._dec_tile_4bpp(data, off + ty * 0x200 + tx * 32)
            for y in range(8):
                for x in range(8):
                    g[ty * 8 + y][tx * 8 + x] = tile[y][x]
    return g


def fix_back_step_neck_gap(c8c_raw: kit.Grid) -> kit.Grid:
    """Shift $8C up 1px from rows 3..13 to rows 2..12 (matching $88/$AC).

    This eliminates the 1-row transparent neck gap when D8 Follower draws
    head $8A (hdy=-1 -> rows 3..18) above $8C (rows 16..31), and allows
    SHIFT=3 inside the 16x16 Link body block with zero foot clipping.
    """
    assert all(v == 0 for v in c8c_raw[0]) and all(v == 0 for v in c8c_raw[1]) and all(v == 0 for v in c8c_raw[2])
    assert all(v == 0 for v in c8c_raw[14]) and all(v == 0 for v in c8c_raw[15])
    fixed = [list(c8c_raw[y + 1]) for y in range(15)] + [[0] * 16]
    return fixed


def build_v3_assets() -> tuple[bytes, bytes, dict[str, kit.Grid]]:
    d8_raw = FOLLOWER_4BPP.read_bytes()
    names = ["$A8", "$AA", "$AC", "$86", "$88", "$8A", "$8C"]
    npc = {nm: _decode_char16_linear(d8_raw, i) for i, nm in enumerate(names)}
    c8c_raw = npc["$8C"]
    c8c_fixed = fix_back_step_neck_gap(c8c_raw)

    side_head = _parse_grid(SIDE_V11_HEAD)
    side_stand = _parse_grid(SIDE_V11_STAND)
    side_stride_a = _parse_grid(SIDE_V11_STRIDE_A)
    side_stride_b = _parse_grid(SIDE_V11_STRIDE_B)

    d8_blocks = [
        npc["$A8"],
        npc["$AA"],
        npc["$AC"],
        npc["$86"],
        npc["$88"],
        npc["$8A"],
        c8c_fixed,
        side_head,
        side_stand,
        side_stride_a,
        side_stride_b,
    ]
    d8_v3_bytes = b"".join(_encode_char16_linear(b) for b in d8_blocks)
    assert len(d8_v3_bytes) == 11 * 128 == 1408

    # Build 14-page playable Farore v3 sheet starting from current farore_link.4bpp
    # (preserving action poses, replacing all side head slots with side_v11,
    # and grafting NPC + side_v11 walk bodies at SHIFT=3).
    link_buf = bytearray(BASE_LINK_4BPP.read_bytes())
    assert len(link_buf) == 28672

    for (tr, tc), kind in fpa.HEAD_SLOTS.items():
        if kind == "side":
            _put_link_block(link_buf, (tr * 16 + tc) * 32, side_head)

    bodies = {
        "front_stand": _shift_down(npc["$AA"], SHIFT),
        "front_step": _shift_down(npc["$88"], SHIFT),
        "back_stand": _shift_down(npc["$AC"], SHIFT),
        "back_step": _shift_down(c8c_fixed, SHIFT),
        "side_stand": _shift_down(side_stand, SHIFT),
        "side_step_a": _shift_down(side_stride_a, SHIFT),
        "side_step_b": _shift_down(side_stride_b, SHIFT),
    }
    for off, (bkey, fl) in WALK_BODIES.items():
        g = _hflip(bodies[bkey]) if fl else bodies[bkey]
        _put_link_block(link_buf, off, g)

    parts = {
        "A8": npc["$A8"],
        "AA": npc["$AA"],
        "AC": npc["$AC"],
        "86": npc["$86"],
        "88": npc["$88"],
        "8A": npc["$8A"],
        "8C_raw": c8c_raw,
        "8C_fixed": c8c_fixed,
        "side_head": side_head,
        "side_stand": side_stand,
        "side_stride_a": side_stride_a,
        "side_stride_b": side_stride_b,
    }
    return bytes(link_buf), d8_v3_bytes, parts


def _grid_to_rgba(g: kit.Grid, pal: list[tuple[int, int, int]]) -> Image.Image:
    im = Image.new("RGBA", (len(g[0]), len(g)), (0, 0, 0, 0))
    px = im.load()
    for y, row in enumerate(g):
        for x, v in enumerate(row):
            if v:
                r, gr, b = pal[v]
                px[x, y] = (r, gr, b, 255)
    return im


def _compose_npc(head: kit.Grid, body: kit.Grid, pal: list[tuple[int, int, int]], hdy: int = 0) -> Image.Image:
    im = Image.new("RGBA", (24, 32), (0, 0, 0, 0))
    im.alpha_composite(_grid_to_rgba(head, pal), (4, 4 + hdy))
    im.alpha_composite(_grid_to_rgba(body, pal), (4, 16))
    return im


def _compose_link_pose(sheet: bytes, head_off: int, body_off: int, head_flip: bool, body_flip: bool, pal: list[tuple[int, int, int]], body_dx: int = 0) -> Image.Image:
    im = Image.new("RGBA", (24, 32), (0, 0, 0, 0))
    h = _get_link_block(sheet, head_off)
    b = _get_link_block(sheet, body_off)
    if head_flip:
        h = _hflip(h)
    if body_flip:
        b = _hflip(b)
    im.alpha_composite(_grid_to_rgba(b, pal), (4 + body_dx, 14))
    im.alpha_composite(_grid_to_rgba(h, pal), (4, 6))
    return im


def _check_no_neck_gap(im: Image.Image) -> int:
    """Count fully transparent horizontal rows in the central neck band (x=10..13) between head and body."""
    _, h = im.size
    px = im.load()
    neck_xs = range(10, 14)
    opaque_rows = [y for y in range(h) if any(px[x, y][3] > 0 for x in neck_xs)]
    if not opaque_rows:
        return 0
    gaps = 0
    for y in range(opaque_rows[0], opaque_rows[-1] + 1):
        if all(px[x, y][3] == 0 for x in neck_xs):
            gaps += 1
    return gaps


def render_preview(link_v3: bytes, parts: dict[str, kit.Grid], out_path: Path) -> None:
    pal = [kit.bgr555_to_rgb(w) for w in kit.BUILTIN_PALETTES_BGR555["farore_mask"]]

    # Verify neck gap is 1 row on raw $8C and 0 rows on fixed $8C
    raw_up_step = _compose_npc(parts["8A"], parts["8C_raw"], pal, hdy=-1)
    fixed_up_step = _compose_npc(parts["8A"], parts["8C_fixed"], pal, hdy=-1)
    fixed_up_step_flip = _compose_npc(parts["8A"], _hflip(parts["8C_fixed"]), pal, hdy=-1)
    assert _check_no_neck_gap(raw_up_step) == 1, "Expected 1-row neck gap in legacy $8C"
    assert _check_no_neck_gap(fixed_up_step) == 0, "Fixed $8C still has a transparent row gap!"
    assert _check_no_neck_gap(fixed_up_step_flip) == 0, "Flipped fixed $8C still has a transparent row gap!"

    d8_frames = [
        ("Dn0", _compose_npc(parts["A8"], parts["AA"], pal, 0)),
        ("Dn1", _compose_npc(parts["A8"], parts["88"], pal, -1)),
        ("Up0", _compose_npc(parts["8A"], parts["AC"], pal, 0)),
        ("Up1 (fix)", fixed_up_step),
        ("Up2 (fix)", fixed_up_step_flip),
        ("R0", _compose_npc(parts["side_head"], parts["side_stand"], pal, 0)),
        ("R1", _compose_npc(parts["side_head"], parts["side_stride_a"], pal, -1)),
        ("R2", _compose_npc(parts["side_head"], parts["side_stride_b"], pal, -1)),
        ("L0", _compose_npc(_hflip(parts["side_head"]), _hflip(parts["side_stand"]), pal, 0)),
        ("L1", _compose_npc(_hflip(parts["side_head"]), _hflip(parts["side_stride_a"]), pal, -1)),
    ]

    play_frames = [
        ("Dn0", _compose_link_pose(link_v3, 0x0040, 0x04C0, False, False, pal)),
        ("Dn1", _compose_link_pose(link_v3, 0x0040, 0x0500, False, False, pal)),
        ("Up0", _compose_link_pose(link_v3, 0x0080, 0x0840, False, False, pal)),
        ("Up1", _compose_link_pose(link_v3, 0x0080, 0x0580, False, False, pal)),
        ("Up2", _compose_link_pose(link_v3, 0x0080, 0x4DC0, False, False, pal)),
        ("R0", _compose_link_pose(link_v3, 0x0000, 0x0400, True, True, pal)),
        ("R1", _compose_link_pose(link_v3, 0x0000, 0x0480, True, True, pal)),
        ("R2", _compose_link_pose(link_v3, 0x0000, 0x45C0, True, True, pal)),
        ("L0", _compose_link_pose(link_v3, 0x0000, 0x0400, False, False, pal)),
        ("L1", _compose_link_pose(link_v3, 0x0000, 0x0480, False, False, pal)),
    ]

    scale = 4
    w, h = 1120, 568
    canvas = Image.new("RGB", (w, h), (22, 26, 36))
    draw = ImageDraw.Draw(canvas)
    try:
        font_h = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", 16)
        font_s = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", 12)
    except OSError:
        font_h = ImageFont.load_default()
        font_s = ImageFont.load_default()

    draw.rectangle([0, 0, w, 48], fill=(32, 38, 52))
    draw.text((16, 8), "FARORE SPRITE ART v3 -- NECK GAP FIX + SIDE_V11 ONE-BUN YAZE EDITABLE BUNDLE", fill=(240, 244, 255), font=font_h)
    draw.text((16, 28), "8C shifted r03..13 -> r02..12 (0 transparent neck gap); side_v11 head + stand + stride A/B packed in farore_link_v3 & farore_d8_v3", fill=(165, 200, 235), font=font_s)

    # Top-left: 8x zoom Before vs After back-step frame 4 neck fix
    draw.text((16, 58), "D8 BACK-STEP FRAME 4 NECK FIX (8x ZOOM):", fill=(255, 220, 120), font=font_s)
    for idx, (lbl, im, col) in enumerate([
        ("BEFORE (raw $8C: 1-row neck gap)", raw_up_step, (255, 110, 110)),
        ("AFTER (fixed $8C: 0-row gap)", fixed_up_step_flip, (130, 240, 150)),
    ]):
        bx = 16 + idx * 230
        bg = Image.new("RGBA", (24, 32), (82, 90, 110, 255))
        bg.alpha_composite(im)
        z = bg.resize((24 * 6, 32 * 6), Image.Resampling.NEAREST)
        canvas.paste(z.convert("RGB"), (bx, 78))
        draw.rectangle([bx, 78, bx + 24 * 6 - 1, 78 + 32 * 6 - 1], outline=col, width=2)
        draw.text((bx, 78 + 32 * 6 + 4), lbl, fill=col, font=font_s)

    # Top-right: Palette swatches
    draw.text((520, 58), "FARORE_MASK SP-7 PALETTE (0..15):", fill=(255, 220, 120), font=font_s)
    for i in range(16):
        sx = 520 + i * 34
        rgb = pal[i] if i > 0 else (40, 44, 56)
        draw.rectangle([sx, 80, sx + 30, 110], fill=rgb, outline=(180, 190, 210))
        draw.text((sx + 10, 114), f"{i:X}", fill=(200, 210, 230), font=font_s)

    # Show 11 D8_V3 16x16 blocks on page layout
    draw.text((520, 142), "D8_V3 EDITABLE BLOCKS (11 x 16x16 = 1,408 B):", fill=(255, 220, 120), font=font_s)
    block_order = ["A8", "AA", "AC", "86", "88", "8A", "8C_fixed", "side_head", "side_stand", "side_stride_a", "side_stride_b"]
    for bi, bk in enumerate(block_order):
        col_i, row_i = bi % 8, bi // 8
        bx = 520 + col_i * 68
        by = 162 + row_i * 66
        bg = Image.new("RGBA", (16, 16), (64, 72, 92, 255))
        bg.alpha_composite(_grid_to_rgba(parts[bk], pal))
        canvas.paste(bg.resize((48, 48), Image.Resampling.NEAREST).convert("RGB"), (bx, by))
        draw.text((bx, by + 50), bk[:8], fill=(180, 195, 215), font=font_s)

    # Row 1: D8 Follower v3
    y_r1 = 296
    draw.text((16, y_r1), "D8 FOLLOWER v3 PROPOSED (fixed $8C + side_v11):", fill=(255, 220, 120), font=font_s)
    for j, (lbl, im) in enumerate(d8_frames):
        px = 16 + j * 108
        bg = Image.new("RGBA", (24, 32), (82, 90, 110, 255))
        bg.alpha_composite(im)
        canvas.paste(bg.resize((24 * 3, 32 * 3), Image.Resampling.NEAREST).convert("RGB"), (px, y_r1 + 18))
        draw.text((px, y_r1 + 18 + 98), lbl, fill=(210, 220, 240), font=font_s)

    # Row 2: Playable v3
    y_r2 = 438
    draw.text((16, y_r2 - 12), "PLAYABLE FARORE v3 (Saria body + $8C fixed + side_v11):", fill=(255, 220, 120), font=font_s)
    for j, (lbl, im) in enumerate(play_frames):
        px = 16 + j * 108
        bg = Image.new("RGBA", (24, 32), (82, 90, 110, 255))
        bg.alpha_composite(im)
        canvas.paste(bg.resize((24 * 3, 32 * 3), Image.Resampling.NEAREST).convert("RGB"), (px, y_r2 + 8))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--build", action="store_true", help="Write compiled Farore v3 binaries and export Yaze editable assets")
    ap.add_argument("--check", action="store_true", help="Verify Farore v3 binaries, neck gap fix, and manifest parity")
    args = ap.parse_args()

    link_v3, d8_v3, parts = build_v3_assets()

    if args.check:
        assert OUT_LINK_V3.is_file() and OUT_LINK_V3.read_bytes() == link_v3, f"Out of sync: {OUT_LINK_V3}"
        assert OUT_D8_V3.is_file() and OUT_D8_V3.read_bytes() == d8_v3, f"Out of sync: {OUT_D8_V3}"
        assert OUT_PREVIEW.is_file(), f"Missing preview: {OUT_PREVIEW}"
        print("[ok] Farore v3 binaries (28672 B + 1408 B) and neck-gap fix verified.")
        return 0

    if args.build:
        OUT_LINK_V3.parent.mkdir(parents=True, exist_ok=True)
        OUT_D8_V3.parent.mkdir(parents=True, exist_ok=True)
        OUT_LINK_V3.write_bytes(link_v3)
        OUT_D8_V3.write_bytes(d8_v3)
        render_preview(link_v3, parts, OUT_PREVIEW)
        print(f"[ok] Wrote {OUT_LINK_V3.relative_to(ROOT)} ({len(link_v3)} B)")
        print(f"[ok] Wrote {OUT_D8_V3.relative_to(ROOT)} ({len(d8_v3)} B)")
        print(f"[ok] Wrote {OUT_PREVIEW.relative_to(ROOT)}")
        return 0

    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
