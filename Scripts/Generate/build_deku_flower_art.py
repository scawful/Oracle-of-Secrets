#!/usr/bin/env python3
"""Generate or verify the 4BPP Majora's Mask-style ground Deku Flower pad art.

Output:
  Data/graphics/items/deku_flower_pad.4bpp (512 bytes = $0200 = 4 x 16x16 blocks)

Each 128-byte block is stored in SNES 16x16 OBJ row-major DMA order:
  +$00..$3F (64 B): Top 8x8 tile pair (TL 32B + TR 32B)
  +$40..$7F (64 B): Bottom 8x8 tile pair (BL 32B + BR 32B)

Block map (streamed during VBlank by DekuLeaf_NmiUpload in Bank $32, <= 256B/frame):
  Stage 1 ($80 -> $81, 256 B):
    0 (+$000): Open Launch Pad Top-Left  -> VRAM $5800/$5900 (CHR $80; H-flipped for Top-Right)
    1 (+$080): Open Launch Pad Bot-Left  -> VRAM $5820/$5920 (CHR $82; H-flipped for Bot-Right)
  Stage 2 ($81 -> $01, 256 B):
    2 (+$100): Burrowed Coiled Bud Top-L -> VRAM $5A00/$5B00 (CHR $A0; H-flipped for Top-Right)
    3 (+$180): Burrowed Coiled Bud Bot-L -> VRAM $5A20/$5B20 (CHR $A2; H-flipped for Bot-Right)

Palette invariant:
  Authored strictly against ALTTP Universal OAM Palette 1 (SP1, attr $23 normal /
  $63 H-flip). Renders identically on every Overworld map and Dungeon room with
  zero custom palette allocation and zero dependency on Sheet 0xB8.

Usage:
  python3 Scripts/Generate/build_deku_flower_art.py [--check] [--preview OUT.png]
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT_4BPP = ROOT / "Data/graphics/items/deku_flower_pad.4bpp"

# Universal OAM Palette 1 (SP1, ROM $1BD218 / PC 0x0DD218, OAM attr $23 / $63)
FLOWER_LEGEND: dict[str, int] = {
    ".": 0,   # transparent
    "w": 1,   # #FFFFFF pure white crisp petal highlight
    "g": 3,   # #398339 deep forest emerald outer sepal leaf
    "l": 4,   # #52B494 bright sunlit emerald leaf highlight
    "k": 5,   # #292929 ALTTP charcoal outline
    "y": 6,   # #FFCD20 bright sunny Majora's Mask golden-yellow petal body
    "o": 7,   # #FF7331 warm amber-orange inner petal shading
    "B": 8,   # #000000 deep central burrow opening
    "t": 10,  # #CD5A31 warm burnt-ochre inner funnel depth
    "r": 11,  # #B42929 deep rose-crimson petal tip shade
    "p": 12,  # #E67373 iconic Majora's Mask coral-pink petal tip
}

SP1_PREVIEW_RGB: dict[int, tuple[int, int, int, int]] = {
    0:  (0, 0, 0, 0),
    1:  (255, 255, 255, 255),
    3:  (57, 131, 57, 255),
    4:  (82, 180, 148, 255),
    5:  (41, 41, 41, 255),
    6:  (255, 205, 32, 255),
    7:  (255, 115, 49, 255),
    8:  (0, 0, 0, 255),
    10: (205, 90, 49, 255),
    11: (180, 41, 41, 255),
    12: (230, 115, 115, 255),
}

# Open Majora's Mask 32x32 Deku Flower Launch Pad (left 16x32 half; right half is H-flipped)
MM_OPEN_LEFT: list[str] = [
    "...........kkkkk",  # 00
    ".........kkppppw",  # 01
    "........kppwwyyy",  # 02
    "....kkkkkpwyyyyy",  # 03
    "...klllgkpyyyyyy",  # 04
    "..klggggkyyyyyyy",  # 05
    "..kggglgkkyyyooo",  # 06
    ".kkgggk.kkyyoooy",  # 07
    "kkpppk.kkkyoottt",  # 08
    "kppwwkkppyyotkkk",  # 09
    "kpwyyyyyyyyokBBB",  # 10
    "kpwyyyyyyyokBBBB",  # 11
    "kpyyyyyyyookBBBB",  # 12
    "kryyyyyyyookBBBB",  # 13
    "kpryyyyyoookBBBB",  # 14
    ".krryyyooookBBBB",  # 15
    ".kkryyyooootkBBB",  # 16
    "..kkkyyyooootkkk",  # 17
    "..kllkkyyooootyy",  # 18
    ".klggkppyyoooyyy",  # 19
    ".kgggkppwyyyyyoo",  # 20
    ".kgggkpyyyyyyyoo",  # 21
    "..kggkpyyyyyyyok",  # 22
    "..kkkppyyyyyyook",  # 23
    "...kppwyyyyyoook",  # 24
    "...kpryyyyoookgg",  # 25
    "....kpryyoookggl",  # 26
    "....kkrrrokkggll",  # 27
    ".....kkrrkkggglk",  # 28
    ".......kkkkgggk.",  # 29
    ".........kkggkk.",  # 30
    "..........kkkk..",  # 31
]

# Burrowed / Coiled Majora's Mask 32x32 Deku Flower Bud (left 16x32 half; right half is H-flipped)
MM_COILED_LEFT: list[str] = [
    "................",  # 00
    "................",  # 01
    "................",  # 02
    "...........kkkkk",  # 03
    ".........kkppwwp",  # 04
    "........kppwwyyy",  # 05
    ".......kppwyyyyo",  # 06
    "......kprwyyyoot",  # 07
    ".....kpryyyyooty",  # 08
    ".....kpyyyyyotyy",  # 09
    "....kkpyyyyootyy",  # 10
    "...kllkpyyyooyyo",  # 11
    "..klggkkyyyooyoo",  # 12
    "..kggllkkyyoooot",  # 13
    "..kggglkkkyoooot",  # 14
    "..kggglk.kkoootk",  # 15
    "...kggglk.kkotkg",  # 16
    "...kgggglkkklkgg",  # 17
    "...kggggllkllggl",  # 18
    "....kgggglllggll",  # 19
    "....kkggggggggll",  # 20
    ".....kkggggggglg",  # 21
    "......kkgggggggg",  # 22
    ".......kkkgggggg",  # 23
    "........kklggggg",  # 24
    ".........kkkgggg",  # 25
    "...........kkkkk",  # 26
    "................",  # 27
    "................",  # 28
    "................",  # 29
    "................",  # 30
    "................",  # 31
]


def _encode_8x8_4bpp(grid: list[list[int]], ox: int, oy: int) -> bytes:
    out = bytearray(32)
    for y in range(8):
        p0 = p1 = p2 = p3 = 0
        row = grid[oy + y]
        for x in range(8):
            c = row[ox + x]
            bit = 7 - x
            p0 |= ((c >> 0) & 1) << bit
            p1 |= ((c >> 1) & 1) << bit
            p2 |= ((c >> 2) & 1) << bit
            p3 |= ((c >> 3) & 1) << bit
        out[y * 2] = p0
        out[y * 2 + 1] = p1
        out[16 + y * 2] = p2
        out[16 + y * 2 + 1] = p3
    return bytes(out)


def _encode_16x16_block(rows_16x16: list[str]) -> bytes:
    assert len(rows_16x16) == 16 and all(len(r) == 16 for r in rows_16x16)
    grid = [[FLOWER_LEGEND[ch] for ch in row] for row in rows_16x16]
    # Row-major 16x16 OBJ layout: TL, TR (top 64B), BL, BR (bottom 64B)
    return (
        _encode_8x8_4bpp(grid, 0, 0)
        + _encode_8x8_4bpp(grid, 8, 0)
        + _encode_8x8_4bpp(grid, 0, 8)
        + _encode_8x8_4bpp(grid, 8, 8)
    )


def build_4bpp_bytes() -> bytes:
    assert len(MM_OPEN_LEFT) == 32 and len(MM_COILED_LEFT) == 32
    payload = (
        _encode_16x16_block(MM_OPEN_LEFT[0:16])
        + _encode_16x16_block(MM_OPEN_LEFT[16:32])
        + _encode_16x16_block(MM_COILED_LEFT[0:16])
        + _encode_16x16_block(MM_COILED_LEFT[16:32])
    )
    assert len(payload) == 512, f"Expected 512 bytes, got {len(payload)}"
    return payload


def _write_preview(out_path: Path) -> None:
    from PIL import Image

    canvas = Image.new("RGBA", (320, 160), (36, 42, 54, 255))
    for idx, rows in enumerate((MM_OPEN_LEFT, MM_COILED_LEFT)):
        img = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
        px = img.load()
        for y, row in enumerate(rows):
            for x, ch in enumerate(row):
                c = SP1_PREVIEW_RGB[FLOWER_LEGEND[ch]]
                px[x, y] = c
                px[31 - x, y] = c
        canvas.alpha_composite(img.resize((128, 128), Image.Resampling.NEAREST), (16 + idx * 160, 16))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify Data/graphics/items/deku_flower_pad.4bpp matches generator")
    parser.add_argument("--preview", type=Path, default=None, help="Optional PNG preview output path")
    args = parser.parse_args(argv)

    payload = build_4bpp_bytes()
    if args.preview is not None:
        _write_preview(args.preview)

    if args.check:
        if not OUT_4BPP.is_file():
            print(f"MISSING: {OUT_4BPP}", file=sys.stderr)
            return 1
        actual = OUT_4BPP.read_bytes()
        if actual != payload:
            print(f"DRIFT: {OUT_4BPP} differs from build_deku_flower_art.py ({len(actual)} vs {len(payload)} bytes)", file=sys.stderr)
            return 1
        print(f"OK: {OUT_4BPP} matches generator ({len(payload)} bytes)")
        return 0

    OUT_4BPP.parent.mkdir(parents=True, exist_ok=True)
    OUT_4BPP.write_bytes(payload)
    print(f"Wrote {OUT_4BPP} ({len(payload)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
