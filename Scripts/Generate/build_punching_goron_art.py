#!/usr/bin/env python3
"""Generate or verify the native 3BPP Minish Cap Punching Goron sheet (Global $FA / spr $87).

Source: Master pixel-art workspace (Ready stance) + Minish Cap mc_npc.gif (Wind-up, Smash, Rock Dust).
Output: Data/graphics/sprites/gFA_punching_goron.txt (128x32 native 3BPP text grid -> LZ2 in Bank $47/$62)
  - 14 x 16x16 blocks ($C0-$CE, $E0-$EA), leaving NightPoe ($EC/$EE) completely blank!
  - Loaded on demand into OBJ Page 1 Slot 3 ($5C00-$5FFF) via vanilla ALTTP
    Decompress_sprite_arbitrary ($00E772) + Do3To4Low16Bit ($00DFB8) + $00DEFF (0 custom NMI DMA!).
  - Palette: 7/7 lossless Minish Cap Goron ramp synced into OBJ5 Low (PALB_SPR5A+2, attr $2B).

Usage:
  python3 Scripts/Generate/build_punching_goron_art.py [--check] [--preview OUT.png]
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT_TXT = ROOT / "Data/graphics/sprites/gFA_punching_goron.txt"

# Exact 7/7 lossless OBJ5 Low mapping (PALB_SPR5A+2: $7FFF,$1F5F,$1596,$369E,$14A5,$1237,$0000)
LEGEND_3BPP: dict[str, int] = {
    ".": 0,  # transparent
    "w": 1,  # #FFFFFF white crown highlight & smash flash core
    "y": 2,  # #FFD539 bright golden sparks & highlight
    "b": 3,  # #B46229 deep rocky bronze shadow
    "t": 4,  # #F6A46A warm sandstone tan hide
    "k": 5,  # #292929 charcoal outline & umber shade
    "o": 6,  # #BD8B20 rich Minish Cap golden-ochre hide
    "B": 7,  # #000000 deep crevice shadow
}

OBJ5_GORON_RGB: dict[int, tuple[int, int, int, int]] = {
    0: (0, 0, 0, 0),
    1: (255, 255, 255, 255),
    2: (255, 213, 57, 255),
    3: (180, 98, 41, 255),
    4: (246, 164, 106, 255),
    5: (41, 41, 41, 255),
    6: (189, 139, 32, 255),
    7: (0, 0, 0, 255),
}

# Back-compat aliases for preview helper
LEGEND = LEGEND_3BPP
LW_SP4_RGB = OBJ5_GORON_RGB

READY_TL = [
    "................",
    "................",
    "................",
    "...............b",
    "...............k",
    "............bwbk",
    "...........bwwwb",
    "..........bwwwww",
    ".........btwwwwt",
    "........bttttttt",
    ".......btttttttt",
    "......bttttttttt",
    "......bttttttttt",
    "......bttttttttt",
    "......botttttttt",
    ".......boottttto",
]
READY_TR = [
    "................",
    "................",
    "bbb.............",
    "tttb............",
    "ttttb...........",
    "ottob...........",
    "btob............",
    "bbtb............",
    "ttbb............",
    "tttb............",
    "ttttb...........",
    "ttttob..........",
    "ttttto..........",
    "tttttob.........",
    "ttttttobb.......",
    "oooowwtbob......",
]
READY_BL = [
    "........booooooo",
    ".........booooob",
    ".....bbk.boootob",
    "....botokbootttb",
    "....btttbkootttb",
    "....btttbkobotob",
    "....kotttbkbotok",
    ".....kbottobotok",
    ".......kotttotok",
    "........kottttok",
    ".........kbotobk",
    ".........kkbkkkk",
    "........koobokkk",
    ".......kooooobk.",
    "........kbooook.",
    "..........kkkk..",
]
READY_BR = [
    "booowwwottk.....",
    "oooottobob......",
    "ottoooboob......",
    "otwooowtbbk.....",
    "booootwwtbk.....",
    "bboboottwbk.....",
    "booooooook......",
    "oottobbobk......",
    "booobbbbk.......",
    "kbbbbbook.......",
    "booobook........",
    "kbobkkkk........",
    "kkkkkkbbkk......",
    "..kkooooook.....",
    "....koobkk......",
    ".....kk.........",
]
WINDUP_TL = [
    "................",
    "................",
    "................",
    "................",
    "..............bb",
    ".............bww",
    "............bwww",
    "...........bwwww",
    "..........bttwww",
    ".........btttttt",
    "........botttttt",
    "........bttttttt",
    "...bbb..bttttttt",
    "..btttb.botttttt",
    "..btttb.koottttt",
    "..bttob..koooooo",
]
WINDUP_TR = [
    "................",
    "................",
    "................",
    "................",
    "................",
    "b...............",
    "wb..............",
    "wwtb............",
    "wtttb...........",
    "tttttb..........",
    "ttttto..........",
    "ttttttb.........",
    "ttttttb.........",
    "ttttttb.bbb.....",
    "ttooooobottob...",
    "ootwtooottttok..",
]
WINDUP_BL = [
    ".botob..kbbooooo",
    ".botobbbotttoooo",
    ".bttttttttttootw",
    ".bttttttooooooww",
    ".koooobkkooooooo",
    "..kkkk...boobboo",
    ".........booobbb",
    ".........koobboo",
    ".........koobbow",
    "..........kookbo",
    ".........kobokkb",
    "........kooobbkk",
    ".......kbkobkkkk",
    "......kooobobk..",
    ".......kbooook..",
    ".........kkkk...",
]
WINDUP_BR = [
    "ootwwwobbooook..",
    "oootwtobokoobk..",
    "oooooobotokkk...",
    "woooooboobk.....",
    "oooottoobk......",
    "bootwwwtbk......",
    "bbootwtobk......",
    "obbooobbkk......",
    "tobbbbboook.....",
    "oboobboook......",
    "bootobbkk.......",
    "bboobkkkk.......",
    "kkkkkkkbob......",
    "kkkkkooook......",
    "....koook.......",
    ".....kkk........",
]
SMASH_TL = [
    "................",
    "........kkkk....",
    ".......koyyok...",
    "......koyooook..",
    "......kyoooook..",
    "......kyoooookb.",
    ".......oyoyyykwb",
    ".......kyyyyowww",
    ".......bkooowwyw",
    ".......bttttttty",
    "......btttttttty",
    ".....botttttttty",
    ".....ottttttttyy",
    "....bottttttyyyw",
    "..bbotttttyywwwk",
    ".bobtwwoooooyyko",
]
SMASH_TR = [
    "................",
    "................",
    ".........kkkk...",
    "........koyyok..",
    ".......koyooook.",
    "...y...kyoooook.",
    "...y...kyoooook.",
    "b..y...yoyoyyyk.",
    "tbykkkywkyyyyo..",
    "yykoooko.kooo...",
    "yykooykyo.......",
    "wwwoyyyyyk......",
    "wwkyoooook......",
    "wwkyoooook......",
    "kkkoyooook......",
    "ookkoyyok.......",
]
SMASH_BL = [
    "kttowwwooobooyky",
    ".bobottooooboywy",
    ".boobooottobywyy",
    "kbbtwooowtoywyto",
    "kbtwwtoooobyytto",
    "kbwttoobobybotob",
    ".koooooooybkotob",
    ".kbobbottookotob",
    "..kbbbbooobkotot",
    "..koobbbbbkkottt",
    "...koobooobkboto",
    "...kkkkbobkkkkkb",
    ".kkbbkkkkkkkkkob",
    "kooooookk...kboo",
    ".kkbook.....kooo",
    "....kk.......kkk",
]
SMASH_BR = [
    "ookwkkkk........",
    "yoyyy...........",
    "wyyyyb..........",
    "wykotyb.........",
    "ykbtttb.........",
    "ykbtttb.........",
    "ybtttok.........",
    "ottobk..........",
    "ttok............",
    "tok.............",
    "bk..............",
    "kk..............",
    "ook.............",
    "oook............",
    "obk.............",
    "k...............",
]
DUST_A = [
    "........kkk.....",
    ".......kyyyk....",
    "......kyyyook...",
    "......kyooook...",
    "......koooook...",
    ".......koook....",
    "........kkk.....",
    "................",
    "..kkk...........",
    ".kyyyk..........",
    ".kyyok....kkk...",
    ".koook...kyyyk..",
    "..kkk....koook..",
    "..........kkk...",
    "................",
    "................",
]
DUST_B = [
    "................",
    "................",
    "................",
    "................",
    "......kkkkk.....",
    ".....kyokook....",
    "....kyyyoyyk....",
    "....koooyyyk....",
    "....koooyyyk....",
    "....koooyyo.....",
    "......oooo......",
    "................",
    "................",
    "................",
    "................",
    "................",
]

BLOCKS = [
    ("READY_TL",  READY_TL),
    ("READY_TR",  READY_TR),
    ("READY_BL",  READY_BL),
    ("READY_BR",  READY_BR),
    ("WINDUP_TL", WINDUP_TL),
    ("WINDUP_TR", WINDUP_TR),
    ("WINDUP_BL", WINDUP_BL),
    ("WINDUP_BR", WINDUP_BR),
    ("SMASH_TL",  SMASH_TL),
    ("SMASH_TR",  SMASH_TR),
    ("SMASH_BL",  SMASH_BL),
    ("SMASH_BR",  SMASH_BR),
    ("DUST_A",    DUST_A),
    ("DUST_B",    DUST_B),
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


def build_3bpp_grid() -> list[list[int]]:
    """Return 128x32 native 3BPP pixel grid ($C0-$CE, $E0-$EA; NightPoe $EC/$EE blank)."""
    grid = [[0] * 128 for _ in range(32)]
    for bi, (_, rows) in enumerate(BLOCKS):
        bx, by = (bi % 8) * 16, (bi // 8) * 16
        blk = parse_block(rows)
        for y in range(16):
            for x in range(16):
                grid[by + y][bx + x] = blk[y][x]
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

    def render_16(rows):
        im = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
        px = im.load()
        for y, r in enumerate(rows):
            for x, ch in enumerate(r):
                idx = LEGEND[ch]
                if idx: px[x, y] = LW_SP4_RGB[idx]
        return im

    def compose_32(tl, tr, bl, br, dust=None):
        c = Image.new("RGBA", (42, 34), (0, 0, 0, 0))
        c.alpha_composite(render_16(tl), (0, 2))
        c.alpha_composite(render_16(tr), (16, 2))
        c.alpha_composite(render_16(bl), (0, 18))
        c.alpha_composite(render_16(br), (16, 18))
        if dust is not None:
            c.alpha_composite(render_16(dust), (24, 4))
        return c

    frames = [
        ("F0: Ready (Workspace)", compose_32(READY_TL, READY_TR, READY_BL, READY_BR)),
        ("F1: Wide Wind-Up",      compose_32(WINDUP_TL, WINDUP_TR, WINDUP_BL, WINDUP_BR)),
        ("F2: Mega Smash + Sparks", compose_32(SMASH_TL, SMASH_TR, SMASH_BL, SMASH_BR)),
        ("F3: Follow + Rock Dust", compose_32(READY_TL, READY_TR, READY_BL, READY_BR, DUST_A)),
    ]

    W, H = 760, 290
    img = Image.new("RGBA", (W, H), (18, 22, 32, 255))
    draw = ImageDraw.Draw(img)
    draw.text((16, 12), "MINISH CAP PUNCHING GORON ($F2 Subtype 2) -- 4x SHIPPED 4BPP PREVIEW", fill=(248, 210, 118))
    draw.text((16, 30), "1,792 B (14x 16x16 blocks, CHR $C0-$CE/$E0-$EA) | Universal LW SP4 ($29) -- zero CGRAM writes", fill=(185, 200, 220))

    for i, (lbl, im) in enumerate(frames):
        ox = 18 + i * 184
        oy = 58
        draw.rectangle([ox - 4, oy - 4, ox + 172, oy + 144], fill=(28, 34, 48), outline=(228, 168, 62))
        img.alpha_composite(im.resize((im.width * 4, im.height * 4), Image.NEAREST), (ox, oy))
        draw.text((ox + 2, oy + 150), lbl, fill=(235, 215, 165))

    # Swatch + dust B preview
    for j, idx in enumerate((1, 14, 4, 15, 3, 5)):
        sx = 18 + j * 24
        draw.rectangle([sx, 240, sx + 20, 260], fill=LW_SP4_RGB[idx], outline=(90, 100, 120))
    draw.text((170, 244), "Universal LW SP4 4BPP indices (1, 14, 4, 15, 3, 5) -- active in Kalyxo OW & D6 Mines!", fill=(185, 220, 195))
    img.alpha_composite(render_16(DUST_B).resize((48, 48), Image.NEAREST), (688, 226))
    draw.text((612, 246), "Dust B ($EA):", fill=(215, 205, 170))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="Verify Data/graphics/sprites/gFA_punching_goron.txt matches generator")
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
        print(f"OK: {OUT_TXT} (native 3BPP Global $FA verified)")
    else:
        write_3bpp_txt(expected, OUT_TXT)
        print(f"Wrote {OUT_TXT} (native 3BPP 128x32 Global $FA)")

    if args.preview:
        render_preview(args.preview)
        print(f"Wrote preview: {args.preview}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
