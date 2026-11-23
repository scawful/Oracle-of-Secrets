#!/usr/bin/env python3
"""Deterministically generate Data/graphics/items/col21_items.2bpp (11 tiles = 176 B)
for the 4 col 21 Main Items ($1F..$22):
  - $1F Clockwork Beetle (2t H-flip, Pal 5/3):      $052, $053
  - $22 Tempest Harp A   (4t Oracle Harp, Pal 2):   $054, $058, $059, $05B
  - $21 Lens of Truth    (2t H-flip, Pal 3):        $05C, $05D
  - $20 Switch Hook      (3t TR/BL/BR + $0F5 TL, Pal 1): $0A7, $0A9, $04B
    (exact lossless pixels from Data/graphics/items/switch_hook.2bpp shifted +2px right!)

Usage:
  python3 Scripts/Generate/build_col21_items_tiles.py [--check]
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT_PATH = ROOT / "Data/graphics/items/col21_items.2bpp"
SWITCH_HOOK_SRC = ROOT / "Data/graphics/items/switch_hook.2bpp"

# Locked Clockwork Beetle & Lens of Truth 2bpp tiles (preserved byte-exact)
BEETLE_TL = bytes.fromhex("ffffe7ffdfe7dcefe4fbdee18cf3bbc4")
BEETLE_BL = bytes.fromhex("f996fcf3fde2fef1fff8fefdfffeffff")
LENS_TL = bytes.fromhex("fffffeffcefdd9e6f7ebeef7ecf7eff6")
LENS_BL = bytes.fromhex("fbf7f9f6fdfefdfefdfefefdfeffffff")

# Approved Option A Oracle Harp (Tempest Harp) 16x16 2bpp icon (Pal 2: 1=gold, 2=white, 3=opaque black)
TEMPEST_HARP_2BPP_GRID = [
    "................",
    "....1211........",
    "...121111.......",
    "...21...1111....",
    "...11.2.1..111..",
    "...21.2.2.2.121.",
    "...11.2.2.2.121.",
    "...11.2.2.2.121.",
    "...21.2.2.2121..",
    "...11.2.2.121...",
    "...11.2..121....",
    "...111..121.....",
    "...1211121......",
    "...111111.......",
    "................",
    "................",
]


def dec2_tile(raw: bytes, tid: int) -> list[list[int]]:
    off = tid * 16
    px = [[0] * 8 for _ in range(8)]
    for y in range(8):
        p0, p1 = raw[off + y * 2], raw[off + y * 2 + 1]
        for x in range(8):
            b = 7 - x
            px[y][x] = ((p0 >> b) & 1) | (((p1 >> b) & 1) << 1)
    return px


def enc2_tile(px: list[list[int]]) -> bytes:
    assert len(px) == 8
    out = bytearray(16)
    for y in range(8):
        p0 = p1 = 0
        for x in range(8):
            v = px[y][x]
            bit = 0x80 >> x
            if v & 1:
                p0 |= bit
            if v & 2:
                p1 |= bit
        out[y * 2] = p0
        out[y * 2 + 1] = p1
    return bytes(out)


def encode_harp_4t() -> tuple[bytes, bytes, bytes, bytes]:
    # Menu icons use index 3 (opaque black) as background so HUD/Menu box tiles stay clean.
    full = [[3 if ch == "." else int(ch) for ch in row] for row in TEMPEST_HARP_2BPP_GRID]
    tl = enc2_tile([r[:8] for r in full[:8]])
    tr = enc2_tile([r[8:] for r in full[:8]])
    bl = enc2_tile([r[:8] for r in full[8:]])
    br = enc2_tile([r[8:] for r in full[8:]])
    return tl, tr, bl, br


def encode_switch_hook_3t() -> tuple[bytes, bytes, bytes]:
    """Losslessly pack existing 64B Data/graphics/items/switch_hook.2bpp into 3 tiles (TR, BL, BR)
    by shifting the 12px-wide art +2px right (cols 14..15 were solid black index 3), leaving TL
    100% solid black ($20F5) with zero pixels altered or clipped.
    """
    src = SWITCH_HOOK_SRC.read_bytes()
    assert len(src) == 64
    q = [dec2_tile(src, i) for i in range(4)]
    full = [[3] * 16 for _ in range(16)]
    for y in range(16):
        for x in range(16):
            qi = (y // 8) * 2 + (x // 8)
            full[y][x] = q[qi][y % 8][x % 8]
    # Verify columns 14..15 are pure black (index 3) so +2px shift is 100% lossless
    for y in range(16):
        assert full[y][14] == 3 and full[y][15] == 3, f"switch_hook col 14/15 non-black at y={y}"
    shifted = [[3] * 16 for _ in range(16)]
    for y in range(16):
        for x in range(14):
            shifted[y][x + 2] = full[y][x]
    # Verify TL quadrant is now 100% solid black (index 3 -> $20F5)
    for y in range(8):
        for x in range(8):
            assert shifted[y][x] == 3, f"switch_hook shifted TL non-black at ({x},{y})"
    tr = enc2_tile([r[8:] for r in shifted[:8]])
    bl = enc2_tile([r[:8] for r in shifted[8:]])
    br = enc2_tile([r[8:] for r in shifted[8:]])
    return tr, bl, br


def build_bytes() -> bytes:
    harp_tl, harp_tr, harp_bl, harp_br = encode_harp_4t()
    sh_tr, sh_bl, sh_br = encode_switch_hook_3t()
    tiles = [
        BEETLE_TL,  # 0 -> $052
        BEETLE_BL,  # 1 -> $053
        harp_tl,    # 2 -> $054
        harp_tr,    # 3 -> $058
        harp_bl,    # 4 -> $059
        harp_br,    # 5 -> $05B
        LENS_TL,    # 6 -> $05C
        LENS_BL,    # 7 -> $05D
        sh_tr,      # 8 -> $0A7
        sh_bl,      # 9 -> $0A9
        sh_br,      # 10 -> $04B
    ]
    data = b"".join(tiles)
    assert len(data) == 11 * 16
    return data


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="Verify col21_items.2bpp matches byte-exact")
    args = ap.parse_args(argv)

    data = build_bytes()
    if args.check:
        if not OUT_PATH.is_file() or OUT_PATH.read_bytes() != data:
            print(f"STALE/MISSING: {OUT_PATH}", file=sys.stderr)
            return 1
        print(f"OK: {OUT_PATH} matches deterministic build ({len(data)} B, 11 tiles)")
        return 0

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_bytes(data)
    print(f"Wrote {OUT_PATH} ({len(data)} B, 11 tiles)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
