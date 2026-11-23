#!/usr/bin/env python3
"""Generate Sprites/NPCs/Data/glacia_lw_witches.4bpp from Southern Swamp sheet.

Extracts the 18x27 witch sprite (blocks $A0, $A2, $A4, $A6 in VRAM Slot 2
$5A00-$5B7F) using the universal Light World SP3 (Koume, crimson/gold) and
SP4 (Kotake, sapphire/coral) color index mapping:
  0: transparent
  1: white veil / eye sclera / gem glint
  2: crimson/coral inner trim
  3: warm peach shade / headdress band
  4: warm peach highlight / gold accents
  5: dark cloak & ink outline
  7: signature robe & gem (rose-crimson in SP3, sapphire-blue in SP4)

Outputs 512 bytes laid out in two contiguous 256-byte VRAM rows so
GlaciaWitches_NmiUpload streams it in exactly 2 VBlanks (1 DMA/frame):
  +$0000..+$00FF -> VRAM word $5A00 (tiles $A0..$A7 top halves)
  +$0100..+$01FF -> VRAM word $5B00 (tiles $B0..$B7 bottom halves)
"""
from __future__ import annotations

import argparse
from pathlib import Path
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO_ROOT / "Sprites" / "NPCs" / "Data" / "glacia_lw_witches.4bpp"
DEFAULT_SRC = Path(
    "/Users/scawful/.gemini/antigravity/brain/eec0f5eb-8415-4ac9-8942-222f9f2f6133/"
    ".user_uploaded/media_1795201659783_031e1855.png"
)

# Kotake crop (139, 27, 157, 54) in the Southern Swamp sheet (18x27).
CROP_BOX = (139, 27, 157, 54)

RGBA_TO_INDEX: dict[tuple[int, int, int, int], int] = {
    (138, 176, 82, 255): 0,
    (248, 248, 248, 255): 1,
    (248, 224, 184, 255): 1,
    (152, 224, 224, 255): 1,
    (224, 40, 40, 255): 2,
    (112, 64, 40, 255): 3,
    (160, 120, 64, 255): 3,
    (216, 176, 128, 255): 4,
    (40, 40, 40, 255): 5,
    (40, 88, 120, 255): 5,
    (88, 80, 72, 255): 5,
    (40, 136, 208, 255): 7,
    (88, 152, 248, 255): 7,
}


def encode_4bpp_tile(grid: list[list[int]]) -> bytes:
    """Encode an 8x8 matrix of 4-bit palette indices into SNES 4bpp (32 bytes)."""
    out = bytearray(32)
    for y in range(8):
        p0 = p1 = p2 = p3 = 0
        for x in range(8):
            val = grid[y][x] & 0x0F
            bit = 7 - x
            if val & 1:
                p0 |= 1 << bit
            if val & 2:
                p1 |= 1 << bit
            if val & 4:
                p2 |= 1 << bit
            if val & 8:
                p3 |= 1 << bit
        out[y * 2] = p0
        out[y * 2 + 1] = p1
        out[16 + y * 2] = p2
        out[16 + y * 2 + 1] = p3
    return bytes(out)


def build_blocks_from_png(src_path: Path) -> bytes:
    img = Image.open(src_path).convert("RGBA").crop(CROP_BOX)
    if img.size != (18, 27):
        raise ValueError(f"Expected 18x27 crop, got {img.size}")

    blocks = [[[0] * 16 for _ in range(16)] for _ in range(4)]
    for y in range(27):
        for x in range(18):
            rgba = img.getpixel((x, y))
            if rgba not in RGBA_TO_INDEX:
                raise ValueError(f"Unmapped RGBA {rgba} at ({x}, {y})")
            idx = RGBA_TO_INDEX[rgba]
            if y < 11:
                by = y + 5
                if x < 9:
                    blocks[0][by][x + 7] = idx
                else:
                    blocks[1][by][x - 9] = idx
            else:
                by = y - 11
                if x < 9:
                    blocks[2][by][x + 7] = idx
                else:
                    blocks[3][by][x - 9] = idx

    # Emit row-major VRAM pages: 8 top 8x8 tiles ($A0..$A7), then 8 bottom 8x8 tiles ($B0..$B7).
    top_row = bytearray()
    bot_row = bytearray()
    for blk in blocks:
        top_row += encode_4bpp_tile([row[0:8] for row in blk[0:8]])
        top_row += encode_4bpp_tile([row[8:16] for row in blk[0:8]])
        bot_row += encode_4bpp_tile([row[0:8] for row in blk[8:16]])
        bot_row += encode_4bpp_tile([row[8:16] for row in blk[8:16]])
    data = bytes(top_row + bot_row)
    assert len(data) == 512
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", type=Path, default=DEFAULT_SRC)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--check", action="store_true", help="Verify existing 4bpp matches PNG without writing")
    args = parser.parse_args()

    data = build_blocks_from_png(args.src)
    if args.check:
        existing = args.out.read_bytes()
        if existing != data:
            raise SystemExit(f"Mismatch between {args.out} and generated 4bpp")
        print(f"OK: {args.out} matches generated 512-byte 4bpp")
        return 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(data)
    print(f"Wrote {len(data)} bytes to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
