#!/usr/bin/env python3
"""Generate or verify the native 3BPP GBC World Tingle sheet (Global $FB / spr $88).

Source: Master pixel-art workspace (complete 5-pose GBC Oracle Tingle + Red Heart Balloon + 4 sparkles).
Output: Data/graphics/sprites/gFB_gbc_tingle.txt (128x32 native 3BPP text grid -> LZ2 in Bank $47/$62)
  - 8 x 16x16 blocks ($C8-$CE, $E0-$E6), leaving $C0-$C6 (32 tiles) and NightPoe ($EC/$EE) blank!
  - Loaded on demand into OBJ Page 1 Slot 3 ($5C00-$5FFF) via vanilla ALTTP
    Decompress_sprite_arbitrary ($00E772) + Do3To4Low16Bit ($00DFB8) + $00DEFF (0 custom NMI DMA!).
  - Palette: Body+Hats+Sparkles use aux3[$03] OBJ5 Low (attr $2B/$6B); Heart Balloon uses universal
    DW SP1 (attr $23).

Usage:
  python3 Scripts/Generate/build_gbc_tingle_art.py [--check] [--preview OUT.png]
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT_TXT = ROOT / "Data/graphics/sprites/gFB_gbc_tingle.txt"

# Live ROM aux3[$03] OBJ5 Low (0..7 3BPP, attr $2B / $6B)
BODY_LEGEND: dict[str, int] = {
    ".": 0,  # transparent
    "k": 5,  # #292929 crisp outline
    "g": 7,  # #009C39 GBC Oracle emerald green suit
    "s": 2,  # #F6DE41 warm cream-gold skin & sparkle
}

# Universal DW SP1 (0..7 3BPP, attr $23)
BALLOON_LEGEND: dict[str, int] = {
    ".": 0,  # transparent
    "k": 5,  # #292929 crisp outline
    "r": 2,  # #CD3110 vivid crimson red heart balloon
    "s": 6,  # #FFCD20 warm specular heart highlight
}

DW_SP4_RGB: dict[int, tuple[int, int, int, int]] = {
    0: (0, 0, 0, 0),
    1: (255, 255, 255, 255),
    2: (246, 222, 65, 255),
    3: (172, 90, 32, 255),
    4: (246, 164, 106, 255),
    5: (41, 41, 41, 255),
    6: (139, 222, 49, 255),
    7: (0, 156, 57, 255),
}

SP1_RGB: dict[int, tuple[int, int, int, int]] = {
    0: (0, 0, 0, 0),
    2: (205, 49, 16, 255),
    5: (41, 41, 41, 255),
    6: (255, 205, 32, 255),
}

IDLE_BOT = [
    "....kggssggk....",
    "...kggggggggk...",
    "...kggggggggk...",
    "kkkggkkkkkkggkk.",
    "ksggkgssssgkggs.",
    "kggkkkksskkkkgg.",
    ".kkgsssggsssgkk.",
    ".kkskskggkskskk.",
    "..kgskggggksgk..",
    ".kgkgkgssgkgkgk.",
    ".kggkkkggkkkggk.",
    ".kgggsskkssgggk.",
    "..kggsskkssggk..",
    "...kkkkggkkkk...",
    "..ksssgkkgsssk..",
    "..kkkkkkkkkkkk..",
]
CHEER_BOT = [
    ".kssgksssssskgss",
    ".kggksksggskskgg",
    "..kgksskggksskgk",
    "...ksskgssgkssk.",
    "..kksskggggksskk",
    ".kssksskkkksskss",
    ".ksskggskksggkss",
    "..kggkgskksgkggk",
    "...kggkgssgkggk.",
    "....kggkkkkggk..",
    "....kkkksskkkk..",
    "....kggggggggk..",
    "....kkkggggkkk..",
    "...kssgkkkkgssk.",
    "..kssgk....kgssk",
    "..kkkk......kkkk",
]
SIDE1_BOT = [
    ".kkkkgsssgkggkkk",
    ".ksgkkkskkkkssgk",
    ".kgkskggssgkgggk",
    "..kkkgggskskggk.",
    "..kskssgkssskk..",
    "kkkkkkkgsssskk..",
    "ksssssgkssskkk..",
    ".ksssssgkgkgk...",
    "..kkssssgkkggk..",
    ".ksskssskssggkk.",
    ".kssgkkkkssgkgk.",
    "..kkkkksskkkggk.",
    ".....kgggggggksk",
    "......kkkkkkkgsk",
    ".......ksskkssgk",
    "........kkk.kkk.",
]
SIDE2_BOT = [
    "....kgggggggk...",
    "....kkkkkkggk...",
    ".kkkkgsssgkggkkk",
    ".ksgkkkskkkkssgk",
    ".kgkskggssgkgggk",
    "..kkkgggskskggk.",
    "..kskssgkssskk..",
    "..kskgggsssskk..",
    ".kkgkkkkkssgkk..",
    "kskkgsksgggkk...",
    "ksskkgssgkkggk..",
    ".kkkgkkkkggkssk.",
    "...kkkksskkkssk.",
    "..kkkkggggkkkk..",
    ".ksssgkkkkgsssk.",
    ".kkkkkkkkkkkkkk.",
]
BALLOON_16 = [
    "...kkk....kkk...",
    "..krrksssskrrk..",
    ".krrrrrssrrrrrk.",
    "krrrrrrrrrrrrrrk",
    "krrrrrrrrrrrrrrk",
    "krrrrrrrrrrrrrrk",
    "krrrrrrrrrrrrrrk",
    "krrrrrrrrrrrrrrk",
    ".krrrrrrrrrrrrk.",
    ".krrrrrrrrrrrrk.",
    "..krrrrrrrrrrk..",
    "...krsrssrsrk...",
    "....kssssssk....",
    ".....kssssk.....",
    "......kssk......",
    ".......kk.......",
]
HATS_IDLE_CHEER = [
    "................",
    "................",
    "................",
    "................",
    "................",
    "......kkkk......",
    ".....kggggk.....",
    "....kggssggk....",
    "................",
    "........kk......",
    ".......kssk.....",
    "......kgssgk....",
    ".....kgssssgk...",
    ".....kggggggk...",
    "....kggkkkkggk..",
    ".kkkkgkksskkgkkk",
]
HATS_SIDE1_SIDE2 = [
    "................",
    ".......kk.......",
    "......kggk......",
    "......ksggk.....",
    ".....kgsgggk....",
    ".....kssgggk....",
    "....kgggggggk...",
    "....kkkkkkggk...",
    "................",
    "................",
    "................",
    ".......kk.......",
    "......kggk......",
    "......ksggk.....",
    ".....kgsgggk....",
    ".....kssgggk....",
]
SPARKLES_4X8 = [
    "...........k....",
    "...........k....",
    "...k......kgk...",
    "..kgk...kkgsgkk.",
    "...k......kgk...",
    "...........k....",
    "...........k....",
    "................",
    "........kk....kk",
    ".kk..kk.kgk..kgk",
    ".kskksk..kk..kk.",
    "..kssk..........",
    "..kssk..........",
    ".kskksk..kk..kk.",
    ".kk..kk.kgk..kgk",
    "........kk....kk",
]

BLOCKS = [
    ("IDLE_BOT",         IDLE_BOT,         BODY_LEGEND,    DW_SP4_RGB),
    ("CHEER_BOT",        CHEER_BOT,        BODY_LEGEND,    DW_SP4_RGB),
    ("SIDE1_BOT",        SIDE1_BOT,        BODY_LEGEND,    DW_SP4_RGB),
    ("SIDE2_BOT",        SIDE2_BOT,        BODY_LEGEND,    DW_SP4_RGB),
    ("BALLOON_16",       BALLOON_16,       BALLOON_LEGEND, SP1_RGB),
    ("HATS_IDLE_CHEER",  HATS_IDLE_CHEER,  BODY_LEGEND,    DW_SP4_RGB),
    ("HATS_SIDE1_SIDE2", HATS_SIDE1_SIDE2, BODY_LEGEND,    DW_SP4_RGB),
    ("SPARKLES_4X8",     SPARKLES_4X8,     BODY_LEGEND,    DW_SP4_RGB),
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


def parse_block(rows: list[str], legend: dict[str, int]) -> list[list[int]]:
    assert len(rows) == 16 and all(len(r) == 16 for r in rows)
    return [[legend[ch] for ch in r] for r in rows]


def build_3bpp_grid() -> list[list[int]]:
    """Return 128x32 native 3BPP pixel grid ($C8-$CE, $E0-$E6; $C0-$C6 & $EC/$EE blank)."""
    positions = [
        (IDLE_BOT, BODY_LEGEND, 64, 0),
        (CHEER_BOT, BODY_LEGEND, 80, 0),
        (SIDE1_BOT, BODY_LEGEND, 96, 0),
        (SIDE2_BOT, BODY_LEGEND, 112, 0),
        (BALLOON_16, BALLOON_LEGEND, 0, 16),
        (HATS_IDLE_CHEER, BODY_LEGEND, 16, 16),
        (HATS_SIDE1_SIDE2, BODY_LEGEND, 32, 16),
        (SPARKLES_4X8, BODY_LEGEND, 48, 16),
    ]
    grid = [[0] * 128 for _ in range(32)]
    for rows, leg, ox, oy in positions:
        blk = parse_block(rows, leg)
        for y in range(16):
            for x in range(16):
                grid[oy + y][ox + x] = blk[y][x]
    return grid


def write_3bpp_txt(grid: list[list[int]], out_path: Path = OUT_TXT) -> None:
    gen_dir = str(Path(__file__).resolve().parent)
    if gen_dir not in sys.path:
        sys.path.insert(0, gen_dir)
    import sheet_codec
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(sheet_codec.grid_to_text(grid), encoding="utf-8")


def render_preview(out_path: Path) -> None:
    from PIL import Image, ImageDraw

    def render_rows(rows, legend, pal):
        im = Image.new("RGBA", (len(rows[0]), len(rows)), (0, 0, 0, 0))
        px = im.load()
        for y, r in enumerate(rows):
            for x, ch in enumerate(r):
                idx = legend[ch]
                if idx: px[x, y] = pal[idx]
        return im

    def compose_pose(hat_rows, bot_rows, with_balloon=False, hflip=False):
        c = Image.new("RGBA", (24, 42), (0, 0, 0, 0))
        body = Image.new("RGBA", (16, 24), (0, 0, 0, 0))
        body.alpha_composite(render_rows(hat_rows, BODY_LEGEND, DW_SP4_RGB), (0, 0))
        body.alpha_composite(render_rows(bot_rows, BODY_LEGEND, DW_SP4_RGB), (0, 8))
        if hflip:
            body = body.transpose(Image.FLIP_LEFT_RIGHT)
        if with_balloon:
            bal = render_rows(BALLOON_16, BALLOON_LEGEND, SP1_RGB)
            c.alpha_composite(bal, (6, 2))
        c.alpha_composite(body, (2, 16))
        return c

    poses = [
        ("Idle + Balloon", compose_pose(HATS_IDLE_CHEER[:8], IDLE_BOT, True)),
        ("Cheer + Balloon", compose_pose(HATS_IDLE_CHEER[8:], CHEER_BOT, True)),
        ("Walk Left 1", compose_pose(HATS_SIDE1_SIDE2[:8], SIDE1_BOT, True)),
        ("Walk Left 2", compose_pose(HATS_SIDE1_SIDE2[8:], SIDE2_BOT, True)),
        ("Face Right", compose_pose(HATS_SIDE1_SIDE2[:8], SIDE1_BOT, True, hflip=True)),
    ]

    W, H = 680, 320
    img = Image.new("RGBA", (W, H), (18, 22, 32, 255))
    draw = ImageDraw.Draw(img)
    draw.text((16, 12), "GBC WORLD TINGLE ($22, WORLDFLAG != 0) -- 4x SHIPPED 4BPP PREVIEW", fill=(140, 240, 175))
    draw.text((16, 30), "1,024 B (8x 16x16 blocks, CHR $C8-$CE/$E0-$E6) | Body: DW SP4 ($29) + Balloon: SP1 ($23)", fill=(185, 200, 220))

    for i, (lbl, im) in enumerate(poses):
        ox = 20 + i * 128
        oy = 58
        draw.rectangle([ox - 4, oy - 4, ox + 100, oy + 174], fill=(28, 34, 48), outline=(72, 196, 116))
        img.alpha_composite(im.resize((im.width * 4, im.height * 4), Image.NEAREST), (ox, oy))
        draw.text((ox + 2, oy + 180), lbl, fill=(210, 235, 220))

    # Sparkles & raw balloon strip at bottom
    sp = render_rows(SPARKLES_4X8, BODY_LEGEND, DW_SP4_RGB)
    draw.rectangle([20, 258, 120, 308], fill=(28, 34, 48), outline=(92, 108, 138))
    img.alpha_composite(sp.resize((48, 48), Image.NEAREST), (46, 259))
    draw.text((134, 266), "4x Pop Sparkles ($E6/$E7/$F6/$F7) + Sinusoidal Balloon Float", fill=(245, 215, 125))
    draw.text((134, 286), "Zero custom CGRAM writes -- universal DW SP4 + SP1 across all Eon Abyss maps ($40-$7F)!", fill=(175, 205, 230))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="Verify Data/graphics/sprites/gFB_gbc_tingle.txt matches generator")
    ap.add_argument("--preview", type=Path, help="Write 4x preview PNG")
    args = ap.parse_args(argv)

    gen_dir = str(Path(__file__).resolve().parent)
    if gen_dir not in sys.path:
        sys.path.insert(0, gen_dir)
    import sheet_codec

    expected = build_3bpp_grid()
    if args.check:
        if not OUT_TXT.exists():
            print(f"MISSING: {OUT_TXT}", file=sys.stderr)
            return 1
        actual = sheet_codec.text_to_grid(OUT_TXT.read_text(encoding="utf-8"))
        if actual != expected:
            print(f"MISMATCH: {OUT_TXT} differs from generator", file=sys.stderr)
            return 1
        print(f"OK: {OUT_TXT} (native 3BPP Global $FB verified)")
    else:
        write_3bpp_txt(expected, OUT_TXT)
        print(f"Wrote {OUT_TXT} (native 3BPP 128x32 Global $FB)")

    if args.preview:
        render_preview(args.preview)
        print(f"Wrote preview: {args.preview}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
