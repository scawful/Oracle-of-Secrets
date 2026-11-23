#!/usr/bin/env python3
"""Generate 6-frame 16x16 4BPP billowing Garo Master Roc's Cape GFX.

Output: Masks/gfx/garo_glide_cape.4bpp ($0300 = 768 bytes)
Layout: 6 frames x 128 bytes each, matching DekuWings_NmiUpload / GustJar_NmiUpload
        split-row DMA into Shield VRAM slot $4070 (top 64B: TL+TR) and $4170 (bottom 64B: BL+BR),
        rendered via OAM tile $07 using Garo Master's SP-7 palette (pal 7, attr $0E):
  - Frames 0..2: Side-profile streaming cape (Left normal at dx=+8, dy=+5;
                 Right H-flipped at dx=-8, dy=+5).
  - Frames 3..5: Spread-wing phantom mantle half (Up/Down twin symmetric OAM:
                 Slot 0 left normal at dx=-7, Slot 1 right H-flipped at dx=+7).

Color indices match Masks/gfx/garo_master_palette.bgr555 (Herowho):
  0 = transparent
  2 = #f6de41 gold trim band
  5 = #292929 crisp charcoal outline
  6 = #ff7b00 warm gold hem shadow
  7 = #c51820 crimson lining / hem trim
  9 = #a44aff deep royal violet cloak fold shadow
  A = #e64aff vibrant magenta-violet main cloak
  F = #c583f6 bright lavender wind-crest highlight
"""
from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_BIN = ROOT / "Masks/gfx/garo_glide_cape.4bpp"

CH = {
    ".": 0,
    "1": 1,
    "2": 2,
    "3": 3,
    "5": 5,
    "6": 6,
    "7": 7,
    "9": 9,
    "A": 10,
    "F": 15,
}

# Frames 0..2: Side-profile streaming Roc's Cape (16x16, facing Left -> flows RIGHT).
# Left edge (x=0..2, y=3..11) merges seamlessly behind Garo's shoulder & back cloak
# at (dx=+8, dy=+5); Right facing mirrors via H-flip at (dx=-8, dy=+5).
SIDE_0 = [
    "................",
    "......55555.....",
    "...555FFAAA55...",
    ".55FFAAAA9AAA55.",
    "5FAAAA999AAAFA55",
    "5AAAA99AAAA9AA25",
    "5AAA99AAAA99A275",
    "5AA99AAAA99A275.",
    "5AA922AA992275..",
    "5922772222775...",
    "527755777755....",
    ".555..5555......",
    "................",
    "................",
    "................",
    "................",
]

SIDE_1 = [
    "................",
    "................",
    "....555555......",
    "..55FFAAAA555...",
    "55FAAAA99AAFF55.",
    "5AAAA99AAAAAFAA5",
    "5AAA99AAAA99AA25",
    "5AA99AAAA99AA275",
    "5AA9AAAA99AA275.",
    "59222AA9922275..",
    "5277722227755...",
    ".5555777755.....",
    ".....5555.......",
    "................",
    "................",
    "................",
]

SIDE_2 = [
    "................",
    "................",
    ".....5555.......",
    "..555FAAFF55....",
    "55FAAAA99AAA55..",
    "5AAA99AAAAAFA55.",
    "5AA99AAAA99AAA25",
    "5AA9AAAA99AAA275",
    "599AAAA999AA275.",
    "59222AA9922775..",
    "5277722227755...",
    ".5555777555.....",
    "................",
    "................",
    "................",
    "................",
]

# Frames 3..5: Spread-wing phantom mantle half (16x16, LEFT wing: x=15 tucks behind
# center shoulders, x=0..12 flares outward). Drawn as symmetric pair (-7 normal, +7 H-flip).
WING_0 = [
    ".........55555..",
    "......555FFAAA55",
    "....55FFAAAAAAA5",
    "..55FFAA99AAAAAA",
    ".5FAAA99AAAA99AA",
    "5AAAA99AAAA99AAA",
    "5AAA99AAAA99AAA9",
    "5AA99AAAA99AAA99",
    "5A99AAAA99AAA99A",
    "5922AAA999AA999A",
    "527722299AA99922",
    ".557777222222277",
    "...5555777777755",
    ".......5555555..",
    "................",
    "................",
]

WING_1 = [
    "................",
    "........555555..",
    ".....555FFAAAA55",
    "...55FFAA99AAAA5",
    ".55FAAA99AAAAAAA",
    "5FAAA99AAAA99AAA",
    "5AAA99AAAA99AAA9",
    "5AA99AAAA99AAA99",
    "5A99AAAA99AAA99A",
    "599AAAA999AA999A",
    "5222AAA99AA99922",
    ".577222222222277",
    "..55777777777755",
    "....5555555555..",
    "................",
    "................",
]

WING_2 = [
    "................",
    "................",
    ".......555555...",
    "....555FFAAAA55.",
    "..55FFAA99AAAA55",
    ".5FAAA99AAAA99AA",
    "5AAAA99AAAA99AAA",
    "5AAA99AAAA99AAA9",
    "5AA99AAAA99AAA99",
    "599AAAA999AA999A",
    "5922AAA99AA99922",
    "5277222222222277",
    ".557777777777755",
    "...55555555555..",
    "................",
    "................",
]

FRAMES = [SIDE_0, SIDE_1, SIDE_2, WING_0, WING_1, WING_2]


def encode_8x8_4bpp(grid: list[list[int]], ox: int, oy: int) -> bytes:
    """Encode an 8x8 tile at (ox, oy) into SNES 4BPP planar format (32 bytes)."""
    bp01 = bytearray(16)
    bp23 = bytearray(16)
    for y in range(8):
        b0 = b1 = b2 = b3 = 0
        for x in range(8):
            c = grid[oy + y][ox + x]
            bit = 7 - x
            if c & 1:
                b0 |= 1 << bit
            if c & 2:
                b1 |= 1 << bit
            if c & 4:
                b2 |= 1 << bit
            if c & 8:
                b3 |= 1 << bit
        bp01[y * 2] = b0
        bp01[y * 2 + 1] = b1
        bp23[y * 2] = b2
        bp23[y * 2 + 1] = b3
    return bytes(bp01 + bp23)


def build_bytes() -> bytes:
    out = bytearray()
    for idx, frame in enumerate(FRAMES):
        if len(frame) != 16 or any(len(row) != 16 for row in frame):
            raise ValueError(f"Frame {idx} must be 16x16")
        grid = [[CH[ch] for ch in row] for row in frame]
        # Top row (64 B: TL + TR) -> VRAM $4070; bottom row (64 B: BL + BR) -> VRAM $4170
        out += encode_8x8_4bpp(grid, 0, 0)
        out += encode_8x8_4bpp(grid, 8, 0)
        out += encode_8x8_4bpp(grid, 0, 8)
        out += encode_8x8_4bpp(grid, 8, 8)
    assert len(out) == 0x300, f"Expected $0300 bytes, got {len(out)}"
    return bytes(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="Verify Masks/gfx/garo_glide_cape.4bpp matches generator")
    args = ap.parse_args()
    data = build_bytes()
    if args.check:
        if not OUT_BIN.exists():
            print(f"MISSING: {OUT_BIN}")
            return 1
        cur = OUT_BIN.read_bytes()
        if cur != data:
            print(f"DRIFT: {OUT_BIN} differs from generator ({len(cur)} vs {len(data)} bytes)")
            return 1
        print(f"OK: {OUT_BIN} matches ({len(data)} bytes, 6 frames)")
        return 0
    OUT_BIN.parent.mkdir(parents=True, exist_ok=True)
    OUT_BIN.write_bytes(data)
    print(f"Wrote {OUT_BIN} ({len(data)} bytes, 6 frames)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
