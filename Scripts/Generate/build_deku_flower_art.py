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

# STATIC 32x32 Pointed 6-Leaf Emerald Calyx (left 16x32 half; right half is H-flipped).
# Shared BYTE-FOR-BYTE between Open Pad and Bundled Bud so the leaves underneath NEVER
# move when the flower petals bundle up; instead, much more of the pointy 6-leaf green
# rosette is revealed around the tightly closed central bud!
MM_LEAF_BASE_LEFT: list[str] = [
    "................",  # 00
    ".......kk.......",  # 01 sharp 11-o'clock leaf tip (sits cleanly between 12 & 10 petals!)
    "......klgk......",  # 02
    ".....kgglk......",  # 03
    ".....kggglk.....",  # 04 pointed upper-diagonal emerald leaf w/ midrib
    "....kgglgggk....",  # 05
    "....kglgggggk...",  # 06
    "....kggggggggk..",  # 07
    ".....kggggggggk.",  # 08
    ".....kgggggggggg",  # 09 wide flat emerald calyx (seamless center!)
    "....kgglgggggggg",  # 10
    "...kggglgggggggg",  # 11
    "..kgggglgggggggg",  # 12
    ".kggggglgggggggg",  # 13
    "kglggggggggggggg",  # 14 sharp 9-o'clock horizontal leaf tip (between 10 & 8 petals!)
    "klgggggggggggggg",  # 15
    "kglggggggggggggg",  # 16
    ".kggggglgggggggg",  # 17
    "..kggglggggggggg",  # 18
    "...kklgggggggggg",  # 19
    "....kggggggggggg",  # 20
    "....kggggggggggg",  # 21
    "....kggggggggggg",  # 22
    "....kgglgggggggg",  # 23
    "....kgglgggggggg",  # 24 sharp 7-o'clock leaf lobe (mirrors 11-o'clock!)
    ".....kglgggggggg",  # 25
    ".....kgglggggggg",  # 26
    "......klgggggggg",  # 27
    "......kkggggkggg",  # 28 crisp 7-o'clock leaf point + clean notch at 6-o'clock!
    ".......kkggk.kkk",  # 29
    ".........kk.....",  # 30
    "................",  # 31
]


def _overlay_art(base: list[str], overlay: list[str]) -> list[str]:
    """Composite non-transparent ('.' = keep base) overlay pixels onto static leaf base."""
    assert len(base) == 32 and len(overlay) == 32
    out: list[str] = []
    for br, orow in zip(base, overlay):
        assert len(br) == 16 and len(orow) == 16
        out.append("".join(bc if oc == "." else oc for bc, oc in zip(br, orow)))
    return out


# Open Majora's Mask 32x32 Deku Flower Petals (composited over static MM_LEAF_BASE_LEFT):
# SIX EVENLY-WEIGHTED sharp pointed hexagonal petals (12, 2, 4, 6, 8, 10 o'clock):
# slimmed vertical 12/6 petals (6px wide) & fuller diagonal 10/8/2/4 petals (matching 6px
# visual weight!) around the warm ochre floral collar and smooth rounded oval dark burrow.
MM_OPEN_PETALS_LEFT: list[str] = [
    "..............kk",  # 00 crisp 6px-wide 12-o'clock top petal point!
    ".............kpp",  # 01
    "............kprw",  # 02 pointed coral-pink tip
    "............kpwy",  # 03 slimmer balanced vertical petal
    "..kk........kpyy",  # 04 sharp 10-o'clock diagonal petal starts!
    ".kppkk.....kpyyo",  # 05
    "kprwwpkk...kpyoy",  # 06 FULLER 10-o'clock diagonal petal body!
    "kpwyyyykk..kyoot",  # 07
    "kpwyyyyyykkpyoty",  # 08 plump balanced diagonal petal!
    ".kpwyyyyyykyotyt",  # 09
    "..kpyyyyyyyotkkk",  # 10
    "...kkyyyyyoootBB",  # 11 rounded oval dark burrow opening!
    ".....kkpyyooBBBB",  # 12
    "......kkyyokBBBB",  # 13
    "......kkyyokBBBB",  # 14
    ".....kkpyyooBBBB",  # 15
    "...kkyyyyyoootBB",  # 16
    "..kpyyyyyyyotkkk",  # 17 FULLER 8-o'clock diagonal petal mirrors cleanly!
    ".kpwyyyyyykyotyt",  # 18
    "kpwyyyyyykkpyoty",  # 19
    "kpwyyyykk..kyoot",  # 20
    "kprwwpkk...kpyoy",  # 21
    ".kppkk.....kpyyo",  # 22
    "..kk........kpyy",  # 23 slimmer balanced 6-o'clock vertical petal!
    "............kpwy",  # 24
    "............kprw",  # 25
    ".............kpp",  # 26
    "..............kk",  # 27 crisp 6-o'clock bottom petal point!
    "................",  # 28
    "................",  # 29
    "................",  # 30
    "................",  # 31
]

# Burrowed / Bundled Majora's Mask 32x32 Deku Flower Bud (composited over EXACT SAME
# static MM_LEAF_BASE_LEFT!): approved compact pointed closed bud over the center burrow,
# revealing the full static 6-pointed emerald leaf star underneath!
MM_COILED_PETALS_LEFT: list[str] = [
    "................",  # 00
    "................",  # 01
    "................",  # 02
    "................",  # 03
    "................",  # 04
    "..............kk",  # 05 sharp pointed closed bud apex!
    ".............kpp",  # 06
    "............kprw",  # 07
    "...........kpwyw",  # 08 tight tapered pointed tulip bud
    "..........kpwyyy",  # 09
    ".........kppyyoy",  # 10 vertical folded pointed petal creases
    "........kprwyyoy",  # 11
    "........kpwyyoyy",  # 12
    "........kpyyyoyw",  # 13 crisp folded golden-pink bud body
    "........kpyyyoyy",  # 14
    "........krpyyoyy",  # 15
    ".........krpyoyo",  # 16
    ".........kkrpyyo",  # 17
    "..........kkpyoo",  # 18
    "...........kkrok",  # 19 compact tapered bud base (exposes full static leaf star!)
    "............kkkk",  # 20
    "................",  # 21
    "................",  # 22
    "................",  # 23
    "................",  # 24
    "................",  # 25
    "................",  # 26
    "................",  # 27
    "................",  # 28
    "................",  # 29
    "................",  # 30
    "................",  # 31
]

MM_OPEN_LEFT: list[str] = _overlay_art(MM_LEAF_BASE_LEFT, MM_OPEN_PETALS_LEFT)
MM_COILED_LEFT: list[str] = _overlay_art(MM_LEAF_BASE_LEFT, MM_COILED_PETALS_LEFT)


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
