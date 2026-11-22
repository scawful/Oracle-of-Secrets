#!/usr/bin/env python3
"""Generate, verify, and Yaze round-trip the 4BPP Wayward Village Wave 1 NPC art:
  - Malon (16x24, 4 poses: Stand, Cheer/Wave, Side Walk 1, Side Walk 2 — H-flip L/R)
    Used by BOTH $3C Ranch Girl (Sprites/NPCs/ranch_girl.asm) and $30 !Sub_Wayward_MalonMarket
  - Horse & Lon Lon Milk Cart (48x32, 2 animated frames — H-flip L/R)
    Used by $30 !Sub_Wayward_MilkCart

Outputs:
  - Data/graphics/npcs/wayward_wave1.4bpp          (2,048 B = $0800 = 16 x 16x16 blocks)
  - Data/graphics/npcs/wayward_wave1_editable.png  (128x40 indexed 16c PNG + 8px Yaze swatch strip)
  - Data/graphics/npcs/wayward_wave1_yaze_4bpp.bin (2,048 B linear 128x32 SNES 4BPP sheet)
  - Data/graphics/npcs/wayward_wave1_yaze_palette.pal (32 B = 16 BGR555 words, Universal LW SP4)

VRAM Block Map (OBJ Page 1 Slot 1 $5400-$57FF, CHR $40-$7F — streamed in 8 stages <= 256 B/f):
  Row 0 ($5400-$55FF):
    Stage 1 ($80 -> $81): $40 Cart TL F0 + $42 Cart TM (Shared Churns L)
    Stage 2 ($81 -> $82): $44 Cart TR (Shared Churns R) + $46 Cart TL F1 (Head nod)
    Stage 3 ($82 -> $83): $48 Malon Stand Top + $4A Malon Wave Top
    Stage 4 ($83 -> $84): $4C Malon Side1 Top + $4E Malon Side2 Top
  Row 1 ($5600-$57FF):
    Stage 5 ($84 -> $85): $60 Cart BL F0 + $62 Cart BM F0
    Stage 6 ($85 -> $86): $64 Cart BR F0 + $66 Cart BL F1 (Hoof shift)
    Stage 7 ($86 -> $87): $68 Cart BM F1 + $6A Cart BR F1 (Wheel rotate)
    Stage 8 ($87 -> $01): $6C Malon Stand/Wave Bot (16x8+$7C) + $6E Malon Side1/2 Bot (16x8+$7E)

Palette: Universal LW SP4 (ROM $1BD272 / PC 0x0DD272, OAM attr $29 / $69) — ZERO CGRAM writes!

Usage:
  python3 Scripts/Generate/build_wayward_npcs_art.py [--check] [--export-editable]
  python3 Scripts/Generate/build_wayward_npcs_art.py --from-png PATH
  python3 Scripts/Generate/build_wayward_npcs_art.py --from-yaze-4bpp PATH
  python3 Scripts/Generate/build_wayward_npcs_art.py --preview OUT.png
"""
from __future__ import annotations

import argparse
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "Data/graphics/npcs"
OUT_4BPP = OUT_DIR / "wayward_wave1.4bpp"
OUT_EDITABLE_PNG = OUT_DIR / "wayward_wave1_editable.png"
OUT_YAZE_4BPP = OUT_DIR / "wayward_wave1_yaze_4bpp.bin"
OUT_YAZE_PAL = OUT_DIR / "wayward_wave1_yaze_palette.pal"

SHEET_W = 128
SHEET_H = 32
STRIP_H = 8

# Live Universal LW SP4 (ROM $1BD272 / PC 0x0DD272, OAM attr $29 normal / $69 H-flip).
LW_SP4_RGB: dict[int, tuple[int, int, int]] = {
    0:  (0, 0, 0),         # transparent
    1:  (255, 255, 255),   # #FFFFFF white (apron, milk churns)
    2:  (222, 98, 98),     # #DE6262 coral red (Malon hair highlight)
    3:  (180, 98, 41),     # #B46229 chestnut brown (horse, wood, hair shade)
    4:  (246, 164, 106),   # #F6A46A warm peach skin
    5:  (41, 41, 41),      # #292929 ALTTP charcoal outline
    6:  (180, 148, 255),   # #B494FF lavender / sky trim
    7:  (82, 115, 205),    # #5273CD royal blue cart sideboard
    8:  (0, 0, 0),         # #000000 black
    9:  (255, 255, 255),   # #FFFFFF white hi
    10: (205, 49, 24),     # #CD3118 rich Malon red hair
    11: (74, 148, 49),     # #4A9431 forest green
    12: (156, 213, 115),   # #9CD573 mint green
    13: (41, 41, 41),      # #292929 outline hi
    14: (255, 213, 57),    # #FFD539 bright gold (mane, churn lids, brooch)
    15: (189, 139, 32),    # #BD8B20 warm amber / oak
}

LEGEND: dict[str, int] = {
    ".": 0, "w": 1, "c": 2, "b": 3, "p": 4, "k": 5, "l": 6, "u": 7,
    "B": 8, "W": 9, "r": 10, "g": 11, "m": 12, "K": 13, "y": 14, "o": 15,
}
INV_LEGEND: dict[int, str] = {v: k for k, v in LEGEND.items()}

# Literal 1:1 Capcom Minish Cap Malon (ranch_mc.png + mc_npc2.png Band 30, LW SP4)
# paired with untouched Wave 1 Horse & Lon Lon Milk Cart (128x32 = 16 x 16x16 blocks, Slot 1 CHR $40-$7F).
BUILTIN_SHEET_ASCII: tuple[str, ...] = (
    "................................................................................................................................",
    ".........kk.............................................................................rrr..........................rrrrrr.....",
    "........kbbkkkk..........................................kk...........rrrrr..........rrrcccr.........rrrrrr........rrccccccr....",
    ".......kkkbblllkk.......................................kbbkkkkk....rcccccccr......rrcccccccr......rrccccccr.....kccrcccccccr...",
    ".....kkllbyyywwllk.........kkkkkk.......kkkkk..........kkkbbllll...kccccccccck....rccccccccccr...kccrcccccccr...kccrcrrcccccck..",
    "....kllwwbbbyollk.........koyyyyokkkkkkkoyyyyk.......kkllbyyywwl...rccrcccrccr...kccccccrrcrck..kccrcrrcccccck..rcrccccrcccccr..",
    "...kllwwwbbboblk.........kwyyyyyykyyyyklyyyyyyk.....kllwwbbbyolk..krrccrcrccrrk..rcccrrrcccrrr..rcrccccrcccccr..rrkrcccrccccrrk.",
    "..kllyyyoobbbwwwkk......klwoyyyyowkyyblwoyyyyolk...kllwwwbbboblw.bkrrcccrcccrrkb.rrrcccrprccrkpkrrkrcccrccccrrk.krbprccrkrrrrrk.",
    ".kkooobboooowwwwwlk.....klwwoooowwlbbkwwwoooowlk..kllyyyoobbbwwwkppkccrprprcckpp.krkcrpppkrccrpkkrbprccrkrrrrrk..kppkrccrkrrrrk.",
    "kboooluuuoobbwwllk......klwwwwwwwwlkbkwwwwwwwllk.kkooobboooowwwl.krccrkpppkrccrkbpkccrppppkkrrk..kppkrccrkrrrrk..kpbpkkkkkkrrrk.",
    "kboookuubobbbbwlkkkk..kkkkwwwwwwwlkkblklwwwwwwlkkboooluuuoobbwwl.kkkkkpppppkkkk.prccrkpppbkbkkk..kpbpkkkkkkrrrk..kpkbpprpppkrcr.",
    "kbbooobbbbbbbbwwwuuukkuukwklwwwllkwlkwlklllllklkkboookuubobbbbww.krkrbkpppkbrkr.kkkkkkkppwuwrkcr.kpkbpprpppkrcr..kwuwpprpbkrcccr",
    "kbbbbbbbbbbbbbwwuuulllllkwlkklllklwlkwwlklllkwwkkbbooobbbbbbbbww.rckrwuwpwuwrkcr..rkbwuwppwprkrc.kwuwpprpbkrcccr.kpwppprkkkrrccc",
    ".kkkkkkkbbbbbboylluuuuuukwwwllllwwwlkwwwwlllwwwkkbbbbbbbbbbbbbwyccrkrbwpppwbrkrc.rckrpwppppbrkrr.kpwppprkkkrrccc..kpppkkoookrrrk",
    "........kbbbbboyllkuuuubkwwwwwwwwwwlklwwwwwwwwwk.kkkkkkkbbbbbboykkrrkkbpppbkkrrkccrkrkbppbkkkrrk..kpppkkoookrrrk...kkkoyyyokrrkk",
    "........kbbboooyuuuuyoobbbbbbbbbbbbbbbbbbbbkwwlk........kbbbbboy.krrkyokkkoykrrkkkrrkkkkkkkyorrk...kkkoyyyokrrkk...ooyykkkykrrrk",
    ".........koooooyuuuuyobkyyyyyyyyyyyyyyyyyyyykllk.........koooooyuuuuyobkyyyyyyyyyyyyyyyyyyyykllk.krkpkyykyykpkrk...ooyykkkykrrrk",
    ".........kbbooooyyyyoobkyyyyyyyyyyyyyyyyyyyykwwk.........kbbooooyyyyoobkyyyyyyyyyyyyyyyyyyyykwwk..kwpkkoyokkpwk...oykkbpkbkkrrk.",
    ".........kbbbbboooooobbkooooooooooooooooooookwwk.........kbbbbboooooobbkooooooooooooooooooookwwk.kwbklwkykwlkbwk..okllbwklkrrrk.",
    "..........kbbbbbbbbbbbbkbbbbbbbkkkkkkkkbbbbbbllk..........kbbbbbbbbbbbbkbbbbbbbkkkkkkkkbbbbbbllk..kklulwkwlulkk..kluwwkwbwukrk..",
    "..........kbbbbbbbbbooowbooookkbbbbbbbbkkoooblk...........kbbbbbbbbbooowbooookkbbbbbbbbkkoooblk....klwuuuuuwlk...klwuukpbulkk...",
    ".........klkoobkkklkooowkoookbbbbbbbbbbbbkoobkk..........klkoobkkklkooowkoookbbbbbbbbbbbbkoobkk.....kbwwwwwbk.....kblwlkkbk.....",
    "..........kkyykkkkkuuuuuubbkkkkbbobbbbbkkkkkkkk...........kkyykkkkkuuuuuubbkkkkbbobbbbbkkkkkkkk.....kkkkkkkkk......kkkkkkk......",
    "..........kkwwkullllllllllbkkbbkyykkkkbbkkkookk...........kkwwkullllllllllbkkkbbkkkkyykbbkkookk......kk...kk.........kkk........",
    "..........kkllkuuuuuuuuuuookbbkkkyokboyobkkookk............kkkkuuuuuuuuuuookbboyobkoykkkbkkookk..krroyokwbwkorrk..oykkbpkbkkrrk.",
    "...........kkkkkuuuuukkkkbbkbbkkboyoyykbobkkkkk.............kkkkuuuuukkkkbbkbobkyyoyobkkbbkkkkk...krkkbbwkwwkrk...okllbwklkrrrk.",
    "............kkkkkkkkkkkkkkkkbbkoybbbbkkbobkkkk.................kkkkkkkkkkkkkbobkkbbbbyokbbkkkk....krkkpwkkbpbk...kluwwkwbwukrk..",
    ".......................kkkkkkbyyobbbbkkobkk............................kkkkkkbokkbbbboyybkk........kklkkllbkklk..klwuukpbulkk...",
    "...........................kkbbokkkyybobbk.................................kkbbobyykkkobbk..........klwuuuuuwlk...kblwlkkbk.....",
    ".............................kkbbbbkoybkk....................................kkbyokbbbbkk............kbwwwwwbk.....kkkkkkk......",
    "..............................kkkkkkkkkk......................................kkkkkkkkkk.............kkkkkkkkk.......kkk........",
    ".................................kkkk............................................kkkk.................kk...kk...................",
)


def rgb_to_bgr555(r: int, g: int, b: int) -> int:
    return ((b >> 3) << 10) | ((g >> 3) << 5) | (r >> 3)


def build_palette_bytes() -> bytes:
    words = [rgb_to_bgr555(*LW_SP4_RGB[i]) for i in range(16)]
    return struct.pack("<16H", *words)


def builtin_sheet_grid() -> list[list[int]]:
    assert len(BUILTIN_SHEET_ASCII) == SHEET_H
    grid: list[list[int]] = []
    for y, row in enumerate(BUILTIN_SHEET_ASCII):
        assert len(row) == SHEET_W, f"Row {y} width {len(row)} != {SHEET_W}"
        grid.append([LEGEND[ch] for ch in row])
    return grid


def encode_tile_4bpp(grid: list[list[int]], x0: int, y0: int) -> bytes:
    """Encode an 8x8 tile at (x0, y0) into 32-byte SNES 4BPP planar format."""
    out = bytearray(32)
    for r in range(8):
        b0 = b1 = b2 = b3 = 0
        for c in range(8):
            v = grid[y0 + r][x0 + c] & 0x0F
            bit = 7 - c
            if v & 1: b0 |= 1 << bit
            if v & 2: b1 |= 1 << bit
            if v & 4: b2 |= 1 << bit
            if v & 8: b3 |= 1 << bit
        out[r * 2] = b0
        out[r * 2 + 1] = b1
        out[16 + r * 2] = b2
        out[16 + r * 2 + 1] = b3
    return bytes(out)


def decode_tile_4bpp(data: bytes, off: int, grid: list[list[int]], x0: int, y0: int) -> None:
    for r in range(8):
        b0, b1 = data[off + r * 2], data[off + r * 2 + 1]
        b2, b3 = data[off + 16 + r * 2], data[off + 16 + r * 2 + 1]
        for c in range(8):
            bit = 7 - c
            grid[y0 + r][x0 + c] = (
                ((b0 >> bit) & 1)
                | (((b1 >> bit) & 1) << 1)
                | (((b2 >> bit) & 1) << 2)
                | (((b3 >> bit) & 1) << 3)
            )


def encode_yaze_4bpp(grid: list[list[int]]) -> bytes:
    """Encode 128x32 sheet in linear SNES 8x8 tile order (4 rows x 16 cols = 64 tiles = 2,048 B)."""
    buf = bytearray()
    for ty in range(SHEET_H // 8):
        for tx in range(SHEET_W // 8):
            buf.extend(encode_tile_4bpp(grid, tx * 8, ty * 8))
    assert len(buf) == 2048
    return bytes(buf)


def decode_yaze_4bpp(raw: bytes) -> list[list[int]]:
    if len(raw) != 2048:
        raise ValueError(f"Yaze 128x32 4BPP sheet must be 2048 bytes, got {len(raw)}")
    grid = [[0] * SHEET_W for _ in range(SHEET_H)]
    idx = 0
    for ty in range(SHEET_H // 8):
        for tx in range(SHEET_W // 8):
            decode_tile_4bpp(raw, idx * 32, grid, tx * 8, ty * 8)
            idx += 1
    return grid


def encode_rom_blocks(grid: list[list[int]]) -> bytes:
    """Pack 16 x 16x16 blocks (each 128 B = TL, TR, BL, BR 8x8 tiles) for direct 8-stage NMI DMA.

    Matches PunchGoron_NmiUpload / GbcTingle_NmiUpload convention:
      block 0..7  = Row 0 ($40,$42,$44,$46,$48,$4A,$4C,$4E)
      block 8..15 = Row 1 ($60,$62,$64,$66,$68,$6A,$6C,$6E)
    """
    buf = bytearray()
    for by in range(2):
        for bx in range(8):
            x0, y0 = bx * 16, by * 16
            buf.extend(encode_tile_4bpp(grid, x0, y0))          # TL ($00)
            buf.extend(encode_tile_4bpp(grid, x0 + 8, y0))      # TR ($20)
            buf.extend(encode_tile_4bpp(grid, x0, y0 + 8))      # BL ($40)
            buf.extend(encode_tile_4bpp(grid, x0 + 8, y0 + 8))  # BR ($60)
    assert len(buf) == 2048
    return bytes(buf)


def decode_rom_blocks(raw: bytes) -> list[list[int]]:
    if len(raw) != 2048:
        raise ValueError(f"Expected 2048 bytes for wayward_wave1.4bpp, got {len(raw)}")
    grid = [[0] * SHEET_W for _ in range(SHEET_H)]
    off = 0
    for by in range(2):
        for bx in range(8):
            x0, y0 = bx * 16, by * 16
            decode_tile_4bpp(raw, off + 0, grid, x0, y0)
            decode_tile_4bpp(raw, off + 32, grid, x0 + 8, y0)
            decode_tile_4bpp(raw, off + 64, grid, x0, y0 + 8)
            decode_tile_4bpp(raw, off + 96, grid, x0 + 8, y0 + 8)
            off += 128
    return grid


def encode_editable_png_bytes(grid: list[list[int]]) -> bytes:
    from PIL import Image
    import io

    im = Image.new("P", (SHEET_W, SHEET_H + STRIP_H), 0)
    pal: list[int] = []
    for i in range(16):
        pal.extend(LW_SP4_RGB[i])
    pal.extend([0] * (256 * 3 - len(pal)))
    im.putpalette(pal)

    px = bytearray(SHEET_W * (SHEET_H + STRIP_H))
    for y in range(SHEET_H):
        row = grid[y]
        base = y * SHEET_W
        for x in range(SHEET_W):
            px[base + x] = row[x] & 0x0F
    # Bottom 8px Yaze 16-swatch palette strip (indices 0..15, each 8x8)
    for k in range(16):
        for y in range(SHEET_H, SHEET_H + STRIP_H):
            base = y * SHEET_W + k * 8
            for dx in range(8):
                px[base + dx] = k
    im.frombytes(bytes(px))
    bio = io.BytesIO()
    im.save(bio, format="PNG", transparency=0, optimize=False)
    return bio.getvalue()


def decode_editable_png(png_path: Path) -> list[list[int]]:
    from PIL import Image

    im = Image.open(png_path)
    w, h = im.size
    if w != SHEET_W or h not in (SHEET_H, SHEET_H + STRIP_H):
        raise ValueError(f"Editable PNG must be {SHEET_W}x{SHEET_H} or {SHEET_W}x{SHEET_H+STRIP_H}, got {w}x{h}")

    if im.mode == "P":
        raw = list(im.tobytes())
        return [raw[y * w : (y + 1) * w] for y in range(SHEET_H)]

    rgba = im.convert("RGBA")
    raw = rgba.tobytes()
    # Map exact opaque RGBs via unique low-index priority (matching LW SP4)
    rgb_to_idx: dict[tuple[int, int, int], int] = {}
    for idx in (1, 2, 3, 4, 5, 6, 7, 10, 11, 12, 14, 15, 8):
        rgb_to_idx.setdefault(LW_SP4_RGB[idx], idx)
    grid = [[0] * SHEET_W for _ in range(SHEET_H)]
    for y in range(SHEET_H):
        for x in range(SHEET_W):
            i = (y * w + x) * 4
            r, g, b, a = raw[i], raw[i + 1], raw[i + 2], raw[i + 3]
            if a == 0:
                continue
            if a != 255:
                raise ValueError(f"Semi-transparent pixel at ({x},{y}) alpha={a}")
            if (r, g, b) not in rgb_to_idx:
                raise ValueError(f"Non-LW-SP4 color #{r:02X}{g:02X}{b:02X} at ({x},{y})")
            grid[y][x] = rgb_to_idx[(r, g, b)]
    return grid


def build_wave1_bytes() -> bytes:
    return encode_rom_blocks(builtin_sheet_grid())


def render_preview(grid: list[list[int]], out_path: Path) -> None:
    from PIL import Image, ImageDraw

    def grid_rgba(sub: list[list[int]]) -> Image.Image:
        h, w = len(sub), len(sub[0])
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        op = im.load()
        for y in range(h):
            for x in range(w):
                v = sub[y][x]
                if v:
                    op[x, y] = LW_SP4_RGB[v] + (255,)
        return im

    def sub_rect(x0: int, y0: int, w: int, h: int) -> list[list[int]]:
        return [row[x0 : x0 + w] for row in grid[y0 : y0 + h]]

    def stitch_v(top: list[list[int]], bot: list[list[int]]) -> list[list[int]]:
        return top + bot

    def stitch_cart(f1: bool) -> list[list[int]]:
        if not f1:
            top = [grid[y][0:48] for y in range(0, 16)]
            bot = [grid[y][0:48] for y in range(16, 32)]
        else:
            top = [grid[y][48:64] + grid[y][16:48] for y in range(0, 16)]
            bot = [grid[y][48:96] for y in range(16, 32)]
        return top + bot

    malon_stand = stitch_v(sub_rect(64, 0, 16, 16), sub_rect(96, 16, 16, 8))
    malon_wave  = stitch_v(sub_rect(80, 0, 16, 16), sub_rect(96, 24, 16, 8))
    malon_side1 = stitch_v(sub_rect(96, 0, 16, 16), sub_rect(112, 16, 16, 8))
    malon_side2 = stitch_v(sub_rect(112, 0, 16, 16), sub_rect(112, 24, 16, 8))
    cart_f0 = stitch_cart(False)
    cart_f1 = stitch_cart(True)

    W, H = 1200, 440
    canvas = Image.new("RGBA", (W, H), (20, 24, 34, 255))
    dr = ImageDraw.Draw(canvas)
    dr.text((18, 12), "WAYWARD VILLAGE WAVE 1 - COMPILED 4BPP PREVIEW (4x LIVE UNIVERSAL LW SP4, 0 CGRAM EDITS)", fill=(255, 218, 92, 255))

    # Top row: compiled poses at 4x on Wayward Village grass
    dr.rounded_rectangle([16, 40, W - 16, 246], radius=10, fill=(82, 152, 74, 255), outline=(52, 102, 48, 255), width=2)
    poses = [
        ("Malon Stand", malon_stand, False),
        ("Malon Wave",  malon_wave,  False),
        ("Malon Side1", malon_side1, False),
        ("Malon Side2", malon_side2, False),
        ("Malon Right", malon_side1, True),
        ("Milk Cart F0 (L)", cart_f0, False),
        ("Milk Cart F1 (L)", cart_f1, False),
        ("Milk Cart F0 (R)", cart_f0, True),
    ]
    xx = 32
    for lbl, pg, hflip in poses:
        im = grid_rgba(pg)
        if hflip:
            im = im.transpose(Image.FLIP_LEFT_RIGHT)
        sc = im.resize((im.width * 4, im.height * 4), Image.NEAREST)
        sw = max(20, int(sc.width * 0.72))
        dr.ellipse([xx + (sc.width - sw)//2, 214, xx + (sc.width + sw)//2, 226], fill=(44, 92, 42, 255))
        canvas.alpha_composite(sc, (xx, 220 - sc.height))
        dr.text((xx, 48), lbl, fill=(255, 248, 210, 255))
        xx += sc.width + 24

    # Bottom row: Raw 128x32 linear 4BPP sheet (4x) + 8-stage Slot 1 CHR labels
    dr.text((18, 260), "COMPILED 128x32 SLOT 1 VRAM SHEET ($5400-$57FF, CHR $40-$7F, 2,048 B = 8 NMI STAGES @ 256 B/f):", fill=(156, 214, 255, 255))
    sh_im = grid_rgba(grid).resize((SHEET_W * 4, SHEET_H * 4), Image.NEAREST)
    dr.rectangle([16, 282, 16 + sh_im.width + 4, 282 + sh_im.height + 4], fill=(32, 38, 52, 255), outline=(92, 114, 152, 255), width=2)
    canvas.alpha_composite(sh_im, (18, 284))
    # Draw 16x16 block grid over sheet
    for bx in range(9):
        x = 18 + bx * 64
        dr.line([(x, 284), (x, 284 + 128)], fill=(255, 255, 255, 70))
    dr.line([(18, 284 + 64), (18 + 512, 284 + 64)], fill=(255, 255, 255, 70))

    # Stage legend on right side
    stages = [
        "Stage 1 ($80->$81): $40 Cart TL F0 + $42 Churns L",
        "Stage 2 ($81->$82): $44 Churns R   + $46 Cart TL F1",
        "Stage 3 ($82->$83): $48 Malon St T + $4A Malon Wv T",
        "Stage 4 ($83->$84): $4C Malon S1 T + $4E Malon S2 T",
        "Stage 5 ($84->$85): $60 Cart BL F0 + $62 Cart BM F0",
        "Stage 6 ($85->$86): $64 Cart BR F0 + $66 Cart BL F1",
        "Stage 7 ($86->$87): $68 Cart BM F1 + $6A Cart BR F1",
        "Stage 8 ($87->$01): $6C St/Wv Bot  + $6E S1/S2 Bot",
    ]
    for si, st in enumerate(stages):
        dr.text((552, 284 + si * 16), st, fill=(224, 234, 248, 255))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def write_all_outputs(grid: list[list[int]]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_4BPP.write_bytes(encode_rom_blocks(grid))
    OUT_EDITABLE_PNG.write_bytes(encode_editable_png_bytes(grid))
    OUT_YAZE_4BPP.write_bytes(encode_yaze_4bpp(grid))
    OUT_YAZE_PAL.write_bytes(build_palette_bytes())


def main() -> int:
    ap = argparse.ArgumentParser(description="Build/verify/round-trip Wayward Village Wave 1 4BPP NPC art.")
    ap.add_argument("--check", action="store_true", help="Verify checked-in .4bpp & Yaze bundle match generator.")
    ap.add_argument("--export-editable", action="store_true", help="Export editable PNG, Yaze 4BPP .bin & .pal.")
    ap.add_argument("--from-png", type=Path, default=None, help="Re-pack ROM .4bpp & Yaze .bin from an edited PNG.")
    ap.add_argument("--from-yaze-4bpp", type=Path, default=None, help="Re-pack ROM .4bpp & PNG from a Yaze 4BPP .bin.")
    ap.add_argument("--preview", type=Path, default=None, help="Render crisp 4x compiled verification preview PNG.")
    args = ap.parse_args()

    if args.from_png and args.from_yaze_4bpp:
        print("ERROR: Specify at most one of --from-png or --from-yaze-4bpp.", file=sys.stderr)
        return 2

    if args.from_png:
        grid = decode_editable_png(args.from_png)
        write_all_outputs(grid)
        print(f"Repacked {OUT_4BPP.relative_to(ROOT)} + Yaze bundle from {args.from_png}")
    elif args.from_yaze_4bpp:
        grid = decode_yaze_4bpp(args.from_yaze_4bpp.read_bytes())
        write_all_outputs(grid)
        print(f"Repacked {OUT_4BPP.relative_to(ROOT)} + editable PNG from {args.from_yaze_4bpp}")
    else:
        grid = builtin_sheet_grid()
        exp_4bpp = encode_rom_blocks(grid)
        exp_yaze = encode_yaze_4bpp(grid)
        exp_pal = build_palette_bytes()

        if args.check:
            ok = True
            for p, exp in ((OUT_4BPP, exp_4bpp), (OUT_YAZE_4BPP, exp_yaze), (OUT_YAZE_PAL, exp_pal)):
                if not p.exists() or p.read_bytes() != exp:
                    print(f"MISMATCH: {p} differs from build_wayward_npcs_art.py output", file=sys.stderr)
                    ok = False
            if not OUT_EDITABLE_PNG.exists():
                print(f"MISSING: {OUT_EDITABLE_PNG}", file=sys.stderr)
                ok = False
            else:
                rt_grid = decode_editable_png(OUT_EDITABLE_PNG)
                if rt_grid != grid:
                    print(f"MISMATCH: {OUT_EDITABLE_PNG} decoded pixels differ", file=sys.stderr)
                    ok = False
            if not ok:
                return 1
            print(f"OK: {OUT_4BPP.relative_to(ROOT)} (2048 B) + Yaze editable bundle match cleanly.")
        else:
            write_all_outputs(grid)
            print(f"Wrote {OUT_4BPP.relative_to(ROOT)} (2048 B) + Yaze editable bundle.")

    if args.preview:
        render_preview(grid, args.preview)
        print(f"Wrote preview: {args.preview}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
