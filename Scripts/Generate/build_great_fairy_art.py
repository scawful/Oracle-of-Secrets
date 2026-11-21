#!/usr/bin/env python3
"""Generate or verify the native 3BPP Custom Green Great Fairy art in Sheet $AC (spr39).

Source: Master pixel-art workspace (29x48 px, 2 symmetric frames, 7 colors 1..7).
Output: Data/graphics/spr39.png (128x32 indexed 3BPP PNG -> Bank $40 tail via source_sprite_sheets.json)
  - cols 0..9  (x=0..79):   Arrghus ($8C/$8D) preserved 100% bit-for-bit from base ROM.
  - cols 10..15 (x=80..127): 6 x 16x16 mirrored left-half Great Fairy blocks:
      Row 0: $8A (F1 Top), $8C (F1 Mid), $8E (F1 Bot)
      Row 1: $AA (F2 Top), $AC (F2 Mid), $AE (F2 Bot)

Zero NMI DMA, zero Bank $32 GFX art: loaded natively in Slot 2 by all 5 Fairy Fountain
rooms ($008/$02C/$114/$115/$116, spriteset $07 -> Slot 2 = spr39/$AC).

Palette: Live ROM aux3[$03] (OBJ5, attr $2B normal / $6B H-flip; synced into
PALB_SPR5A+2 / PAL_SPR5A+2 on fountain load so all 5 Fairy Fountains glow emerald):
  1=#FFFFFF, 2=#F6DE41, 3=#AC5A20, 4=#F6A46A, 5=#292929, 6=#8BDE31, 7=#009C39.

Usage:
  python3 Scripts/Generate/build_great_fairy_art.py [--check] [--base-rom ROM] [--preview OUT.png]
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT_PNG = ROOT / "Data/graphics/spr39.png"
ARRGHUS_COLS0_9_SHA256 = "ee52e20ae318f422319513fa83e284591d8c074c78b8bc130e26b96eac28303e"

# Exact 7-for-7 bijection with live ROM aux3[$03] (OBJ5, PC 0x0DD50A)
LEGEND: dict[str, int] = {
    ".": 0,  # transparent
    "w": 1,  # #FFFFFF white wings & dress highlights
    "y": 2,  # #F6DE41 blonde hair
    "b": 3,  # #AC5A20 warm brown hair/eye shade
    "s": 4,  # #F6A46A peach skin
    "k": 5,  # #292929 charcoal outline
    "l": 6,  # #8BDE31 bright lime-emerald dress & hair buns
    "g": 7,  # #009C39 deep emerald dress & wing accents
}

AUX3_03_RGB: dict[int, tuple[int, int, int, int]] = {
    0: (0, 0, 0, 0),
    1: (255, 255, 255, 255),
    2: (246, 222, 65, 255),
    3: (172, 90, 32, 255),
    4: (246, 164, 106, 255),
    5: (41, 41, 41, 255),
    6: (139, 222, 49, 255),
    7: (0, 156, 57, 255),
}

F1_LEFT_TOP = [
    "..........kk....",
    ".........kllkkk.",
    ".kk.....kgllkgg.",
    "kllk....kgllklg.",
    "klwlk...kgggklg.",
    "klwwlk..kggkllg.",
    "klwwwlkywskllwl.",
    ".klwwwlkbsslsyy.",
    ".klwwwwlkkblsyy.",
    "..klwwwwlkglkky.",
    "..klwwwwwkglsyy.",
    "..klwwwwwkglbsy.",
    "...klwwwkgglkbs.",
    "....klwwkgylyss.",
    ".....klwkwygyyy.",
    "......kklwlgwww.",
]
F1_LEFT_MID = [
    ".......klwlgwww.",
    ".......kllglwww.",
    ".......kllgglll.",
    ".......klggglll.",
    ".......kllgkgll.",
    ".......kllgkgll.",
    ".....kkklgkgwll.",
    "....kllklgkwwwl.",
    "...klwkglgkwwww.",
    "..klwwkglgklwww.",
    "..klwwkglwgklww.",
    "..klllkglwgklll.",
    "...kkkgllwwgkll.",
    ".....kgllwwgkll.",
    ".....kgllwwgkll.",
    ".....kgllwwwgkl.",
]
F1_LEFT_BOT = [
    "....kglllwwggkl.",
    "....kglllwgkkkl.",
    "....kglllwkyskl.",
    "...kgllllwkyykl.",
    "...kglllllkyykl.",
    "..kglllkllksykl.",
    "..kgllkgllkkskl.",
    "..kgllklllklkll.",
    ".kgllkkllklllll.",
    ".kllkgkllklllll.",
    "..kkkgklkllllll.",
    ".....kkklllllll.",
    "......kglllllll.",
    ".......kgggglll.",
    "........kkkkggg.",
    "............kkk.",
]
F2_LEFT_TOP = [
    "..........kk....",
    ".........kllkkk.",
    "...kk...kgllkgg.",
    "..kggk..kgllklg.",
    "..kgwgk.kgggklg.",
    "...kgwgkkggkllg.",
    "...kgwkywskllwl.",
    "...kgwwkbsslsyy.",
    "...kglwwkkblsyy.",
    "....kglwwkglkky.",
    "....kglwwkglsyy.",
    "....kglwklglbsy.",
    ".....kglkgglkbs.",
    "......kgkgylyss.",
    ".......kkwylyyy.",
    ".......klwlgwww.",
]
F2_LEFT_MID = [
    ".......klwgwwww.",
    ".......kllglwww.",
    ".......kllgllll.",
    ".......kllgglll.",
    ".......kllgkgll.",
    ".......klgkkgll.",
    "......kklgkgwll.",
    ".....kgklgkwwwl.",
    "....kgkglgkwwww.",
    "...kgwkglgklwww.",
    "...kglkglwgklww.",
    "...kggkglwgklll.",
    "....kkgllwwgkll.",
    ".....kgllwwgkll.",
    ".....kgllwwgkll.",
    ".....kgllwwwgkl.",
]
F2_LEFT_BOT = [
    "....kglllwwggkl.",
    "....kglllwgkkkl.",
    "...kgllllwkyskl.",
    "...kgllllwkyykl.",
    "..kgllllllkyykl.",
    "..kglllkllksykl.",
    "..kgllkgllkkskl.",
    ".kglllkllkllkll.",
    ".kgllkkllklllll.",
    "kgllkgglkllllll.",
    "kllkgllklllllll.",
    ".kkkllkllllllll.",
    "...klggglllllll.",
    "....kkkkgggglll.",
    "........kkkkggg.",
    "............kkk.",
]

BLOCKS = [
    ("F1_LEFT_TOP", F1_LEFT_TOP),
    ("F1_LEFT_MID", F1_LEFT_MID),
    ("F1_LEFT_BOT", F1_LEFT_BOT),
    ("F2_LEFT_TOP", F2_LEFT_TOP),
    ("F2_LEFT_MID", F2_LEFT_MID),
    ("F2_LEFT_BOT", F2_LEFT_BOT),
]


def encode_tile_4bpp(grid: list[list[int]], ox: int, oy: int) -> bytes:
    out = bytearray(32)
    for y in range(8):
        p0 = p1 = p2 = p3 = 0
        for x in range(8):
            c = grid[oy + y][ox + x]
            bit = 7 - x
            p0 |= ((c >> 0) & 1) << bit
            p1 |= ((c >> 1) & 1) << bit
            p2 |= ((c >> 2) & 1) << bit
            p3 |= ((c >> 3) & 1) << bit
        out[2 * y] = p0
        out[2 * y + 1] = p1
        out[16 + 2 * y] = p2
        out[16 + 2 * y + 1] = p3
    return bytes(out)


def parse_block(rows: list[str]) -> list[list[int]]:
    assert len(rows) == 16 and all(len(r) == 16 for r in rows)
    return [[LEGEND[ch] for ch in r] for r in rows]


def expected_fairy_blocks_grid() -> list[list[int]]:
    """Return 48x32 pixel grid for cols 10..15 ($8A/$8C/$8E row 0, $AA/$AC/$AE row 1)."""
    sub = [[0] * 48 for _ in range(32)]
    placements = [
        (0,  0, F1_LEFT_TOP),
        (16, 0, F1_LEFT_MID),
        (32, 0, F1_LEFT_BOT),
        (0,  16, F2_LEFT_TOP),
        (16, 16, F2_LEFT_MID),
        (32, 16, F2_LEFT_BOT),
    ]
    for ox, oy, rows in placements:
        blk = parse_block(rows)
        for dy in range(16):
            for dx in range(16):
                sub[oy + dy][ox + dx] = blk[dy][dx]
    return sub


def build_spr39_grid(base_rom: Path | None = None) -> list[list[int]]:
    """Build full 128x32 native 3BPP grid for spr39 ($AC), preserving Arrghus cols 0..9."""
    gen_dir = str(Path(__file__).resolve().parent)
    if gen_dir not in sys.path:
        sys.path.insert(0, gen_dir)
    import sheet_codec

    if base_rom is not None and base_rom.is_file():
        import sheet_table
        rom = base_rom.read_bytes()
        raw, _ = sheet_table.decomp(rom, sheet_table.ptr(rom, 0xAC))
        grid = sheet_codec.sheet_to_grid(raw)
    else:
        grid = sheet_codec.png_to_grid(OUT_PNG)

    arrghus_sha = hashlib.sha256(bytes(grid[y][x] for y in range(32) for x in range(80))).hexdigest()
    if arrghus_sha != ARRGHUS_COLS0_9_SHA256:
        raise ValueError(f"spr39 cols 0..9 (Arrghus) changed: {arrghus_sha}")

    sub = expected_fairy_blocks_grid()
    for y in range(32):
        for x in range(48):
            grid[y][80 + x] = sub[y][x]
    return grid


def write_spr39_png(grid: list[list[int]], out_path: Path = OUT_PNG) -> None:
    from PIL import Image
    im = Image.new("P", (128, 32), 0)
    pal: list[int] = []
    for i in range(8):
        r, g, b, _ = AUX3_03_RGB[i]
        pal.extend([r, g, b])
    pal.extend([0] * (256 * 3 - len(pal)))
    im.putpalette(pal)
    im.frombytes(bytes(grid[y][x] for y in range(32) for x in range(128)))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path, format="PNG", transparency=0, optimize=False)


def render_preview(out_path: Path) -> None:
    from PIL import Image, ImageDraw
    # Assemble both full 29x48 frames using exact OAM mirroring (left at x=0, right H-flipped at x=13)
    def assemble(b_top, b_mid, b_bot):
        canvas = Image.new("RGBA", (32, 48), (0, 0, 0, 0))
        for row_i, rows in enumerate((b_top, b_mid, b_bot)):
            g = parse_block(rows)
            tile = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
            px = tile.load()
            for y in range(16):
                for x in range(16):
                    if g[y][x]:
                        px[x, y] = AUX3_03_RGB[g[y][x]]
            canvas.alpha_composite(tile, (1, row_i * 16))
            canvas.alpha_composite(tile.transpose(Image.FLIP_LEFT_RIGHT), (14, row_i * 16))
        return canvas

    f1 = assemble(F1_LEFT_TOP, F1_LEFT_MID, F1_LEFT_BOT)
    f2 = assemble(F2_LEFT_TOP, F2_LEFT_MID, F2_LEFT_BOT)

    W, H = 560, 340
    img = Image.new("RGBA", (W, H), (18, 22, 32, 255))
    draw = ImageDraw.Draw(img)
    draw.text((16, 12), "CUSTOM GREEN GREAT FAIRY ($C8) -- 4x SHIPPED 4BPP PREVIEW", fill=(140, 240, 175))
    draw.text((16, 30), "768 B (6x 16x16 blocks, mirrored -> 29x48) | Live ROM aux3[$03] (OBJ5, 7/7 lossless)", fill=(185, 200, 220))

    for idx, (label, fr) in enumerate([("Frame 1 (Wings Up)", f1), ("Frame 2 (Wings Sweep)", f2)]):
        ox = 36 + idx * 176
        oy = 62
        draw.rectangle([ox - 8, oy - 8, ox + 136, oy + 200], fill=(28, 34, 48), outline=(72, 196, 116))
        img.alpha_composite(fr.resize((128, 192), Image.NEAREST), (ox, oy))
        draw.text((ox + 6, oy + 206), label, fill=(210, 235, 220))

    # Draw raw 6 VRAM blocks on right at 3x
    draw.text((396, 56), "6 VRAM Blocks ($80-$8A)", fill=(195, 210, 230))
    for i, (bname, rows) in enumerate(BLOCKS):
        g = parse_block(rows)
        tile = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
        px = tile.load()
        for y in range(16):
            for x in range(16):
                if g[y][x]: px[x, y] = AUX3_03_RGB[g[y][x]]
        cx = 396 + (i // 3) * 76
        cy = 76 + (i % 3) * 62
        draw.rectangle([cx - 2, cy - 2, cx + 50, cy + 50], fill=(28, 34, 48), outline=(70, 82, 108))
        img.alpha_composite(tile.resize((48, 48), Image.NEAREST), (cx, cy))
        draw.text((cx + 8, cy + 51), f"${0x80 + i*2:02X}", fill=(155, 175, 205))

    # Swatch bar
    for i in range(1, 8):
        sx = 36 + (i - 1) * 22
        draw.rectangle([sx, 296, sx + 18, 314], fill=AUX3_03_RGB[i], outline=(90, 100, 120))
    draw.text((196, 299), "Live ROM aux3[$03] (OBJ5, synced on $C8 fountain load)", fill=(180, 220, 195))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="Verify Data/graphics/spr39.png preserves Arrghus + matches Great Fairy 3BPP")
    ap.add_argument("--base-rom", type=Path, default=None, help="Optional base ROM to re-extract Arrghus cols 0..9")
    ap.add_argument("--preview", type=Path, help="Write 4x preview PNG")
    args = ap.parse_args(argv)

    gen_dir = str(Path(__file__).resolve().parent)
    if gen_dir not in sys.path:
        sys.path.insert(0, gen_dir)
    import sheet_codec

    if args.check:
        if not OUT_PNG.exists():
            print(f"MISSING: {OUT_PNG}", file=sys.stderr)
            return 1
        actual_grid = sheet_codec.png_to_grid(OUT_PNG)
        arrghus_sha = hashlib.sha256(bytes(actual_grid[y][x] for y in range(32) for x in range(80))).hexdigest()
        if arrghus_sha != ARRGHUS_COLS0_9_SHA256:
            print(f"MISMATCH: Arrghus cols 0..9 changed ({arrghus_sha})", file=sys.stderr)
            return 1
        sub = expected_fairy_blocks_grid()
        for y in range(32):
            for x in range(48):
                if actual_grid[y][80 + x] != sub[y][x]:
                    print(f"MISMATCH: Great Fairy pixel at ({80+x},{y})", file=sys.stderr)
                    return 1
        print(f"OK: {OUT_PNG} (native 3BPP spr39/$AC: Arrghus cols 0..9 preserved + Great Fairy cols 10..15 verified)")
    else:
        grid = build_spr39_grid(args.base_rom)
        write_spr39_png(grid, OUT_PNG)
        print(f"Wrote {OUT_PNG} (native 3BPP 128x32 spr39/$AC)")

    if args.preview:
        render_preview(args.preview)
        print(f"Wrote preview: {args.preview}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
