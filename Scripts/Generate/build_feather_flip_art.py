#!/usr/bin/env python3
"""Generate or verify the 4BPP Minish Cap Roc's Feather somersault flip frames.

Output:
  Data/graphics/link/feather_flip.4bpp (1,920 bytes = $0780 = 15 x 16x16 frames)

Each 128-byte frame is stored in SNES 16x16 OBJ row-major DMA order:
  +$00..$3F (64 B): Top row    (TL tile 32B + TR tile 32B) -> VRAM $4000
  +$40..$7F (64 B): Bottom row (BL tile 32B + BR tile 32B) -> VRAM $4100

Frame table (3 directions x 5 crisp 16x16 somersault frames; Side faces Left and
is H-flipped via OAM attr $40 when jumping Right; ground shadow omitted because
ALTTP LinkOAM_DrawShadow draws Link's airborne shadow separately):
  Down (0..4):
    0 (+$000): down0_tuck    - Airborne knee-tuck launch / landing
    1 (+$080): down1_pitch   - Pitching forward into somersault
    2 (+$100): down2_dive    - 90 deg tucked forward dive ball
    3 (+$180): down3_invert  - 180 deg inverted somersault apex
    4 (+$200): down4_unroll  - 270 deg boots-up unroll
  Side Left (5..9; H-flipped for Right):
    5 (+$280): side0_tuck    - Side airborne knee-tuck launch / landing
    6 (+$300): side1_pitch   - Side forward pitch into CCW roll
    7 (+$380): side2_dive    - 90 deg curled side spin ball
    8 (+$400): side3_invert  - 180 deg inverted side roll apex
    9 (+$480): side4_unroll  - 270 deg side unroll coming upright
  Up (10..14):
   10 (+$500): up0_tuck      - Back airborne knee-tuck launch / landing
   11 (+$580): up1_pitch     - Pitching forward away from camera
   12 (+$600): up2_dive      - 90 deg head-first dive away, boots kicking up
   13 (+$680): up3_invert    - 180 deg inverted peeking back
   14 (+$700): up4_unroll    - 270 deg boots-up back unroll

Palette invariant:
  Authored strictly in ALTTP / Oracle Link SP-7 Mail palette indices (0..14;
  index 15 unused). Tunic/cap shades use indices 9..12 so Green Mail, Blue Mail,
  and Red Mail tint automatically through Palettes_Load_LinkArmorAndGloves.

Usage:
  python3 Scripts/Generate/build_feather_flip_art.py [--check] [--preview OUT.png] [--scale N]
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT_4BPP = ROOT / "Data/graphics/link/feather_flip.4bpp"

# Link SP-7 Mail palette indices (ROM $1BD308: Green/Blue/Red Mail).
# Tunic/cap shades (9, 10, 11, 12) recolor automatically with Link's worn Mail!
LINK_LEGEND: dict[str, int] = {
    ".": 0,   # transparent
    "w": 1,   # #FFFFFF white eye highlight
    "y": 2,   # #E6E600 / #F6DE41 bright blonde hair / belt buckle
    "s": 3,   # #D5B48B mid skin / ear shade
    "f": 4,   # #FFE6BD light skin highlight
    "k": 5,   # #292929 ALTTP charcoal outline
    "o": 6,   # #DEAC52 warm gold hair mid-shade
    "r": 7,   # #C51820 Minish Cap crimson red shoes
    "u": 8,   # #3152FF bright blue eyes
    "d": 9,   # Mail tunic darkest crease   (G:#004A18 B:#000083 R:#A40000)
    "L": 10,  # Mail tunic bright highlight (G:#62E629 B:#0083C5 R:#FF8383)
    "g": 11,  # Mail tunic mid-dark shade   (G:#318318 B:#004183 R:#BD0000)
    "G": 12,  # Mail tunic primary fill     (G:#00C500 B:#0083FF R:#FF3939)
    "t": 13,  # #A47B41 / #E69452 tan brown boot/belt/rim
    "b": 14,  # #8B5A29 dark brown belt/boot/cuff
}

# Exact ROM SP-7 RGB palettes from Roms/oos168.sfc ($1BD308 + 0 / 30 / 60)
MAIL_PALETTES: dict[str, dict[int, tuple[int, int, int, int]]] = {
    "Green Mail": {
        0:  (0, 0, 0, 0),
        1:  (255, 255, 255, 255),
        2:  (230, 230, 0, 255),
        3:  (213, 180, 139, 255),
        4:  (255, 230, 189, 255),
        5:  (41, 41, 41, 255),
        6:  (222, 172, 82, 255),
        7:  (197, 24, 32, 255),
        8:  (49, 82, 255, 255),
        9:  (0, 74, 24, 255),
        10: (98, 230, 41, 255),
        11: (49, 131, 24, 255),
        12: (0, 197, 0, 255),
        13: (164, 123, 65, 255),
        14: (139, 90, 41, 255),
    },
    "Blue Mail": {
        0:  (0, 0, 0, 0),
        1:  (255, 255, 255, 255),
        2:  (246, 222, 65, 255),
        3:  (213, 180, 139, 255),
        4:  (255, 230, 189, 255),
        5:  (41, 41, 41, 255),
        6:  (222, 172, 82, 255),
        7:  (197, 24, 32, 255),
        8:  (49, 82, 255, 255),
        9:  (0, 0, 131, 255),
        10: (0, 131, 197, 255),
        11: (0, 65, 131, 255),
        12: (0, 131, 255, 255),
        13: (164, 123, 65, 255),
        14: (139, 90, 41, 255),
    },
    "Red Mail": {
        0:  (0, 0, 0, 0),
        1:  (255, 255, 255, 255),
        2:  (246, 222, 65, 255),
        3:  (213, 180, 139, 255),
        4:  (255, 230, 189, 255),
        5:  (41, 41, 41, 255),
        6:  (222, 172, 82, 255),
        7:  (197, 24, 32, 255),
        8:  (49, 82, 255, 255),
        9:  (164, 0, 0, 255),
        10: (255, 131, 131, 255),
        11: (189, 0, 0, 255),
        12: (255, 57, 57, 255),
        13: (230, 148, 82, 255),
        14: (139, 90, 41, 255),
    },
}

# =========================================================================
# DOWN FRAMES (0..4): Forward somersault toward camera (Devis0r MC ref)
# =========================================================================

# Frame 0 (D0): Airborne Knee-Tuck Launch / Landing (compact upright crouch)
DOWN_0_TUCK = [
    ".....kkkkkk.....",
    "....kdGGGGdk....",
    "...kgGGGGGGgk...",
    "..ktyyyyyyyytk..",
    "kfbsoyyyyyyosbfk",
    "kssyoyyssyyoyssk",
    ".kkyybsffsbkyyk.",
    "..ksbwuffuwbsk..",
    "..kbfuwffwufbk..",
    ".kkLLsffffsLLkk.",
    "ksfLLbssssbLLfsk",
    "kffLbkdggdkbLffk",
    ".kkkdgbyybgdkkk.",
    "...kgGggggGgk...",
    "...krrkkkkrrk...",
    "....kkk..kkk....",
]

# Frame 1 (D1): Forward Pitch into Somersault (Devis0r D2/D3)
DOWN_1_PITCH = [
    "......kkkk......",
    ".....kdGGdk.....",
    "....kgGGGGgk....",
    "...kdgGGGGgdk...",
    "..kkgGGGGGGgkk..",
    ".kdkgGGGGGGgkdk.",
    "ksfgGGGGGGGGgfsk",
    ".kssGGGGGGGGssk.",
    "..ktgGGGGGGgtk..",
    "..kbtGGGGGGtbk..",
    "..koyyGGGGyook..",
    "..koyyyyyyyytk..",
    "..ktyyyoyyyyrk..",
    "...ktssyyyyrrk..",
    "....kbssoybkk...",
    ".....kkkkkk.....",
]

# Frame 2 (D2): 90 deg Tucked Forward Dive Ball (Devis0r D4)
DOWN_2_DIVE = [
    "......kkkk......",
    ".....kgGGgk.....",
    "....kGkGGkGk....",
    "...kLgkGGkgLk...",
    "..kLLkgGGgkLLk..",
    "..kykkgGGgkkyk..",
    ".kydkgGGGGgkdyk.",
    "kffdkGGGGGGkdffk",
    "kssggGGGGGGggssk",
    "..kggGGGGGGggk..",
    "..kgggGGGGggdk..",
    "..kodggggggggk..",
    "..kyyggggggggk..",
    "..ktyyggggggk...",
    "...kkooggggk....",
    ".....kkkkkk.....",
]

# Frame 3 (D3): 180 deg Inverted Somersault Apex (Devis0r D5)
DOWN_3_INVERT = [
    ".....kkkkkk.....",
    "....kGbbbbGk....",
    "...kbbGGGGbbk...",
    "..kLkgGGGGgkLk..",
    "..kLLgGGGGgLLk..",
    "...kLdggggdLk...",
    "...kksooooskk...",
    "..kybktyytkbyk..",
    "..koygGkkgGyok..",
    ".kssgGGggGGgssk.",
    "kffdgGGggGGgdffk",
    "kssdgGkdggdkgssk",
    "...kgkggggkgk...",
    "...kdggggggdk...",
    "....kdggggdk....",
    ".....kkkkkk.....",
]

# Frame 4 (D4): 270 deg Boots-Up Unroll (Devis0r D6/D7)
DOWN_4_UNROLL = [
    "....kkkkkkkk....",
    "...ktsskksstk...",
    "...ktffkkfftk...",
    "...kssskksssk...",
    "..kkgGGGGGGgkk..",
    ".kLkbbbbbbbbkLk.",
    ".kLLgGGGGGGgLLk.",
    "..kLggGGGGggLk..",
    ".kykggggggggkyk.",
    "ksybkdggggdkbysk",
    "kssgooottooogssk",
    "..kdgtyyyytgdk..",
    "...kdgtyytgdk...",
    "....kdggggdk....",
    ".....kggggk.....",
    "......kkkk......",
]

# =========================================================================
# SIDE FRAMES (5..9): Drawn facing LEFT ($2F=$04); H-flipped for RIGHT ($06)
# =========================================================================

# Frame 5 (S0): Side Airborne Knee-Tuck Launch / Landing (Devis0r S1/S8)
SIDE_0_TUCK = [
    "...kkkkkkkk.....",
    ".ktyyGGGGGGkk...",
    "ktyyssGGGGgggk..",
    "kyysyyGGGGggggk.",
    "kbssyyggggggggk.",
    ".ksfsytggggggdk.",
    "ksuwfsbsffdkggdk",
    "ksuwfbykfftkkkdk",
    ".ksffbykstkkk.k.",
    "..kbsbgdkk......",
    ".kgkLLkgkk......",
    "kykLLLkgGgk.....",
    "kkffLkbGGGgk....",
    ".kGkgGGGGgk.....",
    "..krrkrrbk......",
    "...kkkkkk.......",
]

# Frame 6 (S1): Side Forward Pitch into CCW Roll (Devis0r S2/S3)
SIDE_1_PITCH = [
    "....kkkkkkkk....",
    "..kgGGGGGGGGdk..",
    ".kgGGGGGGgggggk.",
    ".kGGGGGGggkkkgk.",
    ".kgGGGGggkddkk..",
    ".ktgGGdftkddsk..",
    "kysyyttffksyygk.",
    "kysyyybykkotGgk.",
    "kyybyytbyksGGGgk",
    ".kybssssbykGGggk",
    "..kkbffkkkLLgGk.",
    "...kfkffLLLLkgk.",
    "....kkfsLLbkggk.",
    ".....kkkkrrgggk.",
    ".....krrrbbkkk..",
    "......kkkkk.....",
]

# Frame 7 (S2): 90 deg Curled Side Spin Ball (Devis0r S4)
SIDE_2_DIVE = [
    "....kkkk........",
    "..kgGGGgk.kkkk..",
    ".kgGGGgk.kGGGGk.",
    "kdGGGdGoykGGGGGk",
    "kgGGGdGGybGGGGGk",
    "kgGGGGgybkbbGGGk",
    "kggGGgkkkkLLkbbk",
    ".kgggkftkyLLLkGk",
    ".kgggsbfkbsLLkGk",
    ".kdggyybsfkfLkgk",
    "..kdgyybtfkffkrk",
    "...kbysssssksrrk",
    "....ktyybbkkrrk.",
    ".....ktyyotkkk..",
    "......kttbk.....",
    ".......kkk......",
]

# Frame 8 (S3): 180 deg Inverted Side Roll Apex (Devis0r S5)
SIDE_3_INVERT = [
    "......kkkkkkk...",
    ".....kgGGGGGGk..",
    "....kgGGGGgbGsk.",
    ".kk.kdGGgbgGgrk.",
    "kgGk.kdgdkbgkrrk",
    "kGGkkyotdLLkkrrk",
    "kGgkdyyokLLskrrk",
    "kGkkggybkkLfkkk.",
    "kGgkggybksbtkk..",
    "kGGggkkoybsswuk.",
    "kggggkbtkbfswuyk",
    ".kgggktfkbffkoyk",
    ".kdggkffsybstyk.",
    "..kdggfsgyyyyk..",
    "...kdggggookk...",
    "....kkkkkkkk....",
]

# Frame 9 (S4): 270 deg Side Unroll Coming Upright (Devis0r S6/S7)
SIDE_4_UNROLL = [
    "...kkkkkkkk.....",
    "..kgGtffffsk....",
    ".kgGGsffffsrk...",
    ".kbGGGrrrrrrk...",
    "kgGbGGddkkkokk..",
    "kgGGbkkffksktyk.",
    "kggkLLLffkubsyyk",
    "kgkLLLLkkwwkbtyk",
    "kdkLLkkssffsstyk",
    ".kdgtsssfssstyk.",
    "..ktybbbbtsyytk.",
    "..ktyksyyyyyyk..",
    "kk.kokkkbbtysk..",
    "kdGkkGGksfGGgk..",
    ".kdGGGGGGsggdk..",
    "..kkkkkkkkkkk...",
]

# =========================================================================
# UP FRAMES (10..14): Forward somersault away from camera (Devis0r MC ref)
# =========================================================================

# Frame 10 (U0): Back Airborne Knee-Tuck Launch / Landing (Devis0r U1/U8)
UP_0_TUCK = [
    ".....kkkkkk.....",
    "....kGGGGGytk...",
    "...kGGGGGGGytk..",
    "..kgGGGGGGGGgk..",
    ".kggGGGGGGGGggk.",
    "kffdggGGGGggdffk",
    ".ksdgkgGGgkgdsk.",
    "..kbdkgGGgkdbk..",
    "..kybkdggdkbyk..",
    ".kfLkkkggkkkLfk.",
    ".ksLLdgddgdLLsk.",
    "..kkkgbggbgkkk..",
    "...kGbbbbbbGk...",
    "...kgGGGGGGgk...",
    "...krrkkkkrrk...",
    "....kkk..kkk....",
]

# Frame 11 (U1): Forward Pitch Away into Somersault (Devis0r U2/U3)
UP_1_PITCH = [
    ".....kkkkkk.....",
    "....kGGGGGGk....",
    "...kGGGGGGGGk...",
    "..kGkGGGGGGkGk..",
    "kssdgkgGGgkgdssk",
    "kffdgkgGGgkgdffk",
    ".kssdgkggkgdssk.",
    "..kbydgkkggdybk.",
    "..kybtyddytbyk..",
    "..kybktyytkbyk..",
    "...kksooooskk...",
    "..kLLgGGGGgLLk..",
    "..kLkgGGGGgkLk..",
    "...kdggGGggdk...",
    "....kbbbbbbk....",
    ".....kkkkkk.....",
]

# Frame 12 (U2): 90 deg Diving Away Head-First, Boots Kicking Up (Devis0r U4)
UP_2_DIVE = [
    "......kkkk......",
    ".....kGGGGk.....",
    "....kggGGggk....",
    "...kdgtyytgdk...",
    "..kdgtyyyytgdk..",
    "kssgoyottoyogssk",
    "ksybkggggggkbysk",
    ".kykgGGggGGgkyk.",
    ".kLLGGGGGGGGLLk.",
    ".kLkbbbbbbbbkLk.",
    "..kgggGGGGgggk..",
    "..kkggggggggkk..",
    "...kkssddsskk...",
    "....kffkkffk....",
    "...kttt..tttk...",
    "....kkk..kkk....",
]

# Frame 13 (U3): 180 deg Inverted Peeking Back (Devis0r U5)
UP_3_INVERT = [
    ".....kkkkkk.....",
    "....kgGGGGgk....",
    "..kkgGGGGGGgkk..",
    ".kLLdkkkkkkdLLk.",
    ".kLLkkfbbfkkLLk.",
    "..kLksfbbfskLk..",
    "..kkfffttfffkk..",
    "ksykffskksffkysk",
    "kssytkksskktyssk",
    "..kstwuffuwtsk..",
    "...ktsuffustk...",
    "....ksbfsbttk...",
    ".....kfftoyyk...",
    ".....kkooyyk....",
    ".......kkkk.....",
    "................",
]

# Frame 14 (U4): 270 deg Boots-Up Back Unroll (Devis0r U6/U7)
UP_4_UNROLL = [
    "....kkkkkkkk....",
    "...ksffbbffsk...",
    "..kGfffssfffGk..",
    "..kgrffrrffrgk..",
    ".kbbkrrkkrrkbbk.",
    "kbLffkttttkffLbk",
    "kbLffksssskffLbk",
    ".kbkkuwffwukkbk.",
    "..ktwubffbuwtk..",
    "..kybksbbsbbyk..",
    ".kysyssyyssysyk.",
    "kfftyyyyyyyytffk",
    ".ksbtyyyyyytbsk.",
    "..kdgtyyyytgdk..",
    "...kggggggggk...",
    "....kkkkkkkk....",
]

DOWN_FRAMES: list[tuple[str, list[str]]] = [
    ("down0_tuck",   DOWN_0_TUCK),
    ("down1_pitch",  DOWN_1_PITCH),
    ("down2_dive",   DOWN_2_DIVE),
    ("down3_invert", DOWN_3_INVERT),
    ("down4_unroll", DOWN_4_UNROLL),
]

SIDE_FRAMES: list[tuple[str, list[str]]] = [
    ("side0_tuck",   SIDE_0_TUCK),
    ("side1_pitch",  SIDE_1_PITCH),
    ("side2_dive",   SIDE_2_DIVE),
    ("side3_invert", SIDE_3_INVERT),
    ("side4_unroll", SIDE_4_UNROLL),
]

UP_FRAMES: list[tuple[str, list[str]]] = [
    ("up0_tuck",   UP_0_TUCK),
    ("up1_pitch",  UP_1_PITCH),
    ("up2_dive",   UP_2_DIVE),
    ("up3_invert", UP_3_INVERT),
    ("up4_unroll", UP_4_UNROLL),
]

FRAMES: list[tuple[str, list[str]]] = DOWN_FRAMES + SIDE_FRAMES + UP_FRAMES
FRAME_COUNT = len(FRAMES)
EXPECTED_SIZE = FRAME_COUNT * 128  # 15 * 128 = 1920 bytes ($0780)


def parse_grid(name: str, rows: list[str]) -> list[list[int]]:
    if len(rows) != 16:
        raise ValueError(f"{name}: expected 16 rows, got {len(rows)}")
    out: list[list[int]] = []
    for r, line in enumerate(rows):
        if len(line) != 16:
            raise ValueError(f"{name} row {r}: expected 16 cols, got {len(line)}")
        vals: list[int] = []
        for c, ch in enumerate(line):
            if ch not in LINK_LEGEND:
                raise ValueError(f"{name} ({r},{c}): unexpected char {ch!r}")
            idx = LINK_LEGEND[ch]
            assert 0 <= idx <= 14, f"{name}: index {idx} must stay within SP-7 0..14 (no C15)"
            vals.append(idx)
        out.append(vals)
    return out


def encode_tile_4bpp(grid: list[list[int]], ox: int, oy: int) -> bytes:
    """Encode an 8x8 tile from 16x16 pixel indices (0..15) into 32-byte SNES 4BPP."""
    tile = bytearray(32)
    for y in range(8):
        p0 = p1 = p2 = p3 = 0
        for x in range(8):
            v = grid[oy + y][ox + x]
            bit = 0x80 >> x
            if v & 1:
                p0 |= bit
            if v & 2:
                p1 |= bit
            if v & 4:
                p2 |= bit
            if v & 8:
                p3 |= bit
        tile[y * 2] = p0
        tile[y * 2 + 1] = p1
        tile[16 + y * 2] = p2
        tile[16 + y * 2 + 1] = p3
    return bytes(tile)


def encode_block_16x16(grid: list[list[int]]) -> bytes:
    """Encode a 16x16 OBJ block in SNES DMA row-major order: TL, TR (64B), BL, BR (64B)."""
    return (
        encode_tile_4bpp(grid, 0, 0)
        + encode_tile_4bpp(grid, 8, 0)
        + encode_tile_4bpp(grid, 0, 8)
        + encode_tile_4bpp(grid, 8, 8)
    )


def build_4bpp() -> bytes:
    out = bytearray()
    for name, rows in FRAMES:
        grid = parse_grid(name, rows)
        out += encode_block_16x16(grid)
    assert len(out) == EXPECTED_SIZE, f"Expected {EXPECTED_SIZE} bytes, got {len(out)}"
    return bytes(out)


def render_preview(out_png: Path, scale: int = 4) -> None:
    """Render a 4x zoomed preview showing Down / Side(L) / Side(R H-flip) / Up across Green, Blue, and Red Mail."""
    from PIL import Image, ImageDraw

    rows_spec = [
        ("Down",          DOWN_FRAMES, False),
        ("Side (Left)",   SIDE_FRAMES, False),
        ("Side (Right)",  SIDE_FRAMES, True),
        ("Up",            UP_FRAMES,   False),
    ]
    mails = list(MAIL_PALETTES.items())

    cell = 16 * scale
    pad = 8
    label_w = 96
    col_gap = 20
    mail_w = 5 * (cell + pad) - pad
    total_w = pad + label_w + len(mails) * mail_w + (len(mails) - 1) * col_gap + pad
    header_h = 46
    row_h = cell + 22
    total_h = header_h + len(rows_spec) * row_h + pad

    canvas = Image.new("RGBA", (total_w, total_h), (26, 30, 38, 255))
    draw = ImageDraw.Draw(canvas)
    draw.text(
        (pad, 6),
        f"Minish Cap Roc's Feather Somersault Flip - {scale}x SP-7 Mail Preview (15 x 16x16 frames, 1,920 B / $0780)",
        fill=(245, 245, 245, 255),
    )

    frame_short = ["0:Tuck", "1:Pitch", "2:Dive", "3:Invert", "4:Unroll"]
    mail_bgs = {
        "Green Mail": (48, 66, 52, 255),
        "Blue Mail":  (44, 56, 76, 255),
        "Red Mail":   (68, 48, 54, 255),
    }

    for mi, (mail_name, pal) in enumerate(mails):
        mx = pad + label_w + mi * (mail_w + col_gap)
        draw.text((mx, 24), mail_name, fill=(235, 240, 250, 255))

        for ri, (dir_label, flist, hflip) in enumerate(rows_spec):
            ry = header_h + ri * row_h
            if mi == 0:
                draw.text((pad, ry + cell // 2 - 6), dir_label, fill=(225, 232, 240, 255))
            for fi, (fname, frows) in enumerate(flist):
                grid = parse_grid(fname, frows)
                cx = mx + fi * (cell + pad)
                draw.rectangle(
                    (cx, ry, cx + cell - 1, ry + cell - 1),
                    fill=mail_bgs[mail_name],
                    outline=(92, 104, 118, 255),
                )
                spr = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
                px = spr.load()
                for y in range(16):
                    for x in range(16):
                        sx = 15 - x if hflip else x
                        px[x, y] = pal[grid[y][sx]]
                canvas.alpha_composite(spr.resize((cell, cell), Image.Resampling.NEAREST), (cx, ry))
                if ri == len(rows_spec) - 1:
                    draw.text((cx + 2, ry + cell + 4), frame_short[fi], fill=(205, 215, 225, 255))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_png)
    print(f"Wrote preview: {out_png} ({total_w}x{total_h}, scale={scale}x)")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT_4BPP, help="Output 4BPP path")
    ap.add_argument("--check", action="store_true", help="Verify output matches generator")
    ap.add_argument("--preview", type=Path, default=None, help="Write zoomed RGBA preview sheet PNG")
    ap.add_argument("--scale", type=int, default=4, help="Preview integer pixel scale (default 4)")
    args = ap.parse_args(argv)

    data = build_4bpp()
    if args.preview is not None:
        render_preview(args.preview, scale=args.scale)

    if args.check:
        if not args.out.is_file():
            print(f"MISSING: {args.out}", file=sys.stderr)
            return 1
        cur = args.out.read_bytes()
        if cur != data:
            print(
                f"STALE: {args.out} differs from generator ({len(cur)} vs {len(data)} bytes)",
                file=sys.stderr,
            )
            return 1
        print(f"OK: {args.out} matches generator ({len(data)} bytes = ${len(data):04X}, {FRAME_COUNT} frames)")
        return 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(data)
    print(f"Wrote {args.out} ({len(data)} bytes = ${len(data):04X}, {FRAME_COUNT} frames)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
