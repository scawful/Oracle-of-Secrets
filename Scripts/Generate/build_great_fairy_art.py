#!/usr/bin/env python3
"""Generate or verify the 4BPP Custom Green Great Fairy art (Sprite $C8).

Source: Master pixel-art workspace (29x48 px, 2 symmetric frames, 7 colors).
Output: Data/graphics/npcs/great_fairy.4bpp (768 bytes = $0300 = 6 x 16x16 blocks)

Each 128-byte block is stored in SNES 16x16 OBJ row-major DMA order:
  +$00..$3F (64 B): Top 8x8 tile pair (TL 32B + TR 32B)
  +$40..$7F (64 B): Bottom 8x8 tile pair (BL 32B + BR 32B)

Because both frames are 100% horizontally symmetric (0 mirror diff pixels),
only the left 15 columns (x=0..14, padded at x=15) are stored in VRAM and the
right half is drawn H-flipped at x+13 (exact 29x48 reconstruction, 6 OAM slots):
  Stage 1 ($80 -> $81, 256 B): F1 Top ($80) + F1 Mid ($82) -> $5800/$5900, $5820/$5920
  Stage 2 ($81 -> $82, 256 B): F1 Bot ($84) + F2 Top ($86) -> $5840/$5940, $5860/$5960
  Stage 3 ($82 -> $01, 256 B): F2 Mid ($88) + F2 Bot ($8A) -> $5880/$5980, $58A0/$59A0

Palette: Live ROM aux3[$03] (OBJ5, attr $2B normal / $6B H-flip; synced into
PALB_SPR5A+2 / PAL_SPR5A+2 on fountain load so all 5 Fairy Fountains glow emerald):
  1=#FFFFFF, 2=#F6DE41, 3=#AC5A20, 4=#F6A46A, 5=#292929, 6=#8BDE31, 7=#009C39.

Usage:
  python3 Scripts/Generate/build_great_fairy_art.py [--check] [--preview OUT.png]
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT_4BPP = ROOT / "Data/graphics/npcs/great_fairy.4bpp"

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


def build_bytes(*, use_builtin: bool = False) -> bytes:
    if not use_builtin:
        _gen_dir = str(Path(__file__).resolve().parent)
        if _gen_dir not in sys.path:
            sys.path.insert(0, _gen_dir)
        import sync_yaze_editable_art as _yaze_sync

        packed = _yaze_sync.try_pack_from_editable_png("great_fairy")
        if packed is not None:
            return packed
    out = bytearray()
    for _, rows in BLOCKS:
        g = parse_block(rows)
        out.extend(encode_tile_4bpp(g, 0, 0))
        out.extend(encode_tile_4bpp(g, 8, 0))
        out.extend(encode_tile_4bpp(g, 0, 8))
        out.extend(encode_tile_4bpp(g, 8, 8))
    assert len(out) == 768
    return bytes(out)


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
    ap.add_argument("--check", action="store_true", help="Verify Data/graphics/npcs/great_fairy.4bpp matches generator")
    ap.add_argument("--from-builtin", action="store_true", help="Build from built-in ASCII grids instead of Yaze editable PNG")
    ap.add_argument("--preview", type=Path, help="Write 4x preview PNG")
    args = ap.parse_args(argv)

    data = build_bytes(use_builtin=args.from_builtin)
    if args.check:
        if not OUT_4BPP.exists():
            print(f"MISSING: {OUT_4BPP}", file=sys.stderr)
            return 1
        actual = OUT_4BPP.read_bytes()
        if actual != data:
            print(f"MISMATCH: {OUT_4BPP} ({len(actual)} B vs expected {len(data)} B)", file=sys.stderr)
            return 1
        print(f"OK: {OUT_4BPP} ({len(data)} bytes verified)")
    else:
        OUT_4BPP.parent.mkdir(parents=True, exist_ok=True)
        OUT_4BPP.write_bytes(data)
        print(f"Wrote {OUT_4BPP} ({len(data)} bytes)")

    if args.preview:
        render_preview(args.preview)
        print(f"Wrote preview: {args.preview}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
