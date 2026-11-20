#!/usr/bin/env python3
"""Generate or verify the 4BPP Minish Cap Deku Baba enemy art (Sprite $86).

Output:
  Data/graphics/enemies/deku_baba.4bpp (1024 bytes = $0400 = 8 x 16x16 blocks)

Each 128-byte block is stored in SNES 16x16 OBJ row-major DMA order:
  +$00..$3F (64 B): Top 8x8 tile pair (TL 32B + TR 32B)
  +$40..$7F (64 B): Bottom 8x8 tile pair (BL 32B + BR 32B)

Block map (streamed during VBlank by DekuBaba_NmiUpload in Bank $32, <= 256B/frame):
  Stage 1 ($80 -> $81, 256 B):
    0 (+$000): Kalyxo Bush Base      -> VRAM $5840/$5940 (CHR $84, SP1 $23)
    1 (+$080): Appearing Bud         -> VRAM $5860/$5960 (CHR $86, SP4 $29)
  Stage 2 ($81 -> $82, 256 B):
    2 (+$100): Front Idle Head       -> VRAM $5880/$5980 (CHR $88, SP4 $29)
    3 (+$180): Front Chomp Upper     -> VRAM $58A0/$59A0 (CHR $8A, SP4 $29)
  Stage 3 ($82 -> $83, 256 B):
    4 (+$200): Side Idle Head (R/L*) -> VRAM $58C0/$59C0 (CHR $8C, SP4 $29/$69)
    5 (+$280): Side Chomp Upper(R/L*)-> VRAM $58E0/$59E0 (CHR $8E, SP4 $29/$69)
  Stage 4 ($83 -> $01, 256 B):
    6 (+$300): Utility 4 x 8x8 Block -> VRAM $5AA0/$5BA0 (CHR $AA/$AB/$BA/$BB):
      - $AA (TL 8x8, SP4 $29)    : Front Chomp Lower Jaw Chin + Fangs
      - $AB (TR 8x8, SP4 $29/$69): Side Chomp Lower Jaw Chin + Fangs (H-flip L)
      - $BA (BL 8x8, SP1 $23)    : Kalyxo-Emerald Vertical Stem
      - $BB (BR 8x8, SP1 $23/$63): Kalyxo-Emerald Horizontal Stem
    7 (+$380): Deku Stick Pickup     -> VRAM $5AC0/$5BC0 (CHR $AC, SP4 $39, 16x16)

Palette invariants (zero custom palettes, zero Aux SP5/SP6 area risk):
  - Bush Base ($84) & Stems ($BA/$BB): Universal OAM Palette 1 (SP1, ROM $1BD218)
    matching Kalyxo Overworld bushes, Business Scrub bush style, and Deku Flower V3.6.
  - Deku Baba Heads ($86/$88/$8A/$8C/$8E), Lower Chins ($AA/$AB), & Wooden Deku
    Stick Drop ($AC): Universal OAM Palette 4 (SP4, ROM $1BD272) for royal
    indigo-purple crown, crimson jaws, white fangs, plus earthy brown wood bark
    (#B06028/#F0A068/#B88820) and vibrant Deku green leaf (#489030/#98D070)!

Usage:
  python3 Scripts/Generate/build_deku_baba_art.py [--check] [--preview OUT.png]
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT_4BPP = ROOT / "Data/graphics/enemies/deku_baba.4bpp"

# Universal OAM Palette 1 (SP1, ROM $1BD218 / PC 0x0DD218, OAM attr $23 / $33 / $63)
BUSH_LEGEND: dict[str, int] = {
    ".": 0,   # transparent
    "w": 1,   # #F8F8F8 crisp Kalyxo bush leaf glint (matches Business Scrub $84)
    "g": 3,   # #388038 deep Kalyxo forest emerald foliage / Deku Stick leaf
    "l": 4,   # #50B090 sunlit Kalyxo emerald-mint leaf puff highlight
    "k": 5,   # #282828 ALTTP charcoal outline & dark leaf crevice
    "y": 6,   # #F8C820 sunlit golden-tan Deku Stick bark highlight
    "o": 7,   # #F87030 warm amber-brown wood bevel
    "B": 8,   # #000000 deep interior leaf shadow
    "b": 10,  # #C85830 rich chestnut wooden Deku Stick bark
    "d": 11,  # #B02828 deep mahogany wood underside shade
}

# Universal OAM Palette 4 (SP4, ROM $1BD272 / PC 0x0DD272, OAM attr $29 / $39 / $69)
HEAD_LEGEND: dict[str, int] = {
    ".": 0,   # transparent
    "w": 1,   # #F8F8F8 gleaming white fangs / leaf glint
    "c": 2,   # #D86060 warm coral inner-lip highlight
    "b": 3,   # #B06028 earthy wooden Deku Stick bark / dark inner mouth
    "t": 4,   # #F0A068 warm light-tan wooden stick bevel highlight
    "k": 5,   # #282828 ALTTP charcoal outline & dark crevice
    "l": 6,   # #B090F8 sunlit lavender-purple crown highlight
    "p": 7,   # #5070C8 rich royal indigo-purple head dome
    "B": 8,   # #000000 pitch-black abyssal throat / dark bark knot
    "r": 10,  # #C83018 vivid crimson-red jaws & lips
    "g": 11,  # #489030 vibrant Deku Stick green leaf
    "m": 12,  # #98D070 bright sunlit lime-green leaf highlight
    "o": 15,  # #B88820 rich ochre-brown wood grain midtone
}

SP1_RGB: dict[int, tuple[int, int, int, int]] = {
    0:  (0, 0, 0, 0),
    1:  (248, 248, 248, 255),
    3:  (56, 128, 56, 255),
    4:  (80, 176, 144, 255),
    5:  (40, 40, 40, 255),
    6:  (248, 200, 32, 255),
    7:  (248, 112, 48, 255),
    8:  (0, 0, 0, 255),
    10: (200, 88, 48, 255),
    11: (176, 40, 40, 255),
}

SP4_RGB: dict[int, tuple[int, int, int, int]] = {
    0:  (0, 0, 0, 0),
    1:  (248, 248, 248, 255),
    2:  (216, 96, 96, 255),
    3:  (176, 96, 40, 255),
    4:  (240, 160, 104, 255),
    5:  (40, 40, 40, 255),
    6:  (176, 144, 248, 255),
    7:  (80, 112, 200, 255),
    8:  (0, 0, 0, 255),
    10: (200, 48, 24, 255),
    11: (72, 144, 48, 255),
    12: (152, 208, 112, 255),
    15: (184, 136, 32, 255),
}

# ------------------------------------------------------------------------------
# Block 0 ($84, SP1): Kalyxo-Matched Puffy Bush Base (16x16)
# Grounded 3-cluster puffy bush matching Business Scrub ($B8 tile $84) & Kalyxo
# Overworld bushes in Universal SP1 emerald/mint/white/charcoal!
# ------------------------------------------------------------------------------
KALYXO_BUSH_16X16: list[str] = [
    "................",  # 00
    "......kkkk......",  # 01 top center crown tuft (matches Scrub $84)
    "..kkkkgllgkkkk..",  # 02 broad puffy upper-left & upper-right clusters
    ".klllggllgglllk.",  # 03
    ".klwwlgggglwwlk.",  # 04 crisp white Kalyxo leaf glints on upper puffs
    ".klwwllggllwwlk.",  # 05
    "kgllllgkkgglllgk",  # 06 sculpted leaf crevices separating the 3 puffs
    "kggllggggggllggk",  # 07
    "kgggggllllgggggk",  # 08 plump front-center Kalyxo leaf cluster
    "kllggllllllggllk",  # 09
    "kllggllwwllggllk",  # 10 bright front bush puff glint
    ".kgggllwwllgggk.",  # 11
    ".kggggllllggggk.",  # 12 deep emerald lower canopy shadow
    "..kggkggggkggk..",  # 13 grounded bush base notches
    "...kkkggggkkk...",  # 14 crisp charcoal ALTTP bottom outline
    "......kkkk......",  # 15
]

# ------------------------------------------------------------------------------
# Block 1 ($86, SP4): Appearing Bud (16x16)
# Compact Minish Cap emerging royal-purple & crimson bud rising from the bush.
# ------------------------------------------------------------------------------
APPEAR_BUD_16X16: list[str] = [
    "................",  # 00
    "......kkkk......",  # 01
    ".....kkrrkk.....",  # 02 closed crimson tips facing skyward
    "....krkBBkrk....",  # 03
    "...krcrrrrckk...",  # 04
    "...krrpppprrk...",  # 05 purple petals wrapping closed bud
    "..krrppllppprk..",  # 06 sunlit lavender highlight
    "..krppplllpppk..",  # 07
    "..kppppppppppk..",  # 08
    "..kppppppppppk..",  # 09
    "...kppppppppk...",  # 10
    "....kppppppk....",  # 11
    ".....kppppk.....",  # 12
    "......kkkk......",  # 13
    "................",  # 14
    "................",  # 15
]

# ------------------------------------------------------------------------------
# Block 2 ($88, SP4): Front Idle Head (16x16)
# Forward-facing Minish Cap Deku Baba bulb with closed snarling crimson jaws & fangs.
# ------------------------------------------------------------------------------
FRONT_IDLE_16X16: list[str] = [
    ".....kkkkkk.....",  # 00
    "...kkppppppkk...",  # 01
    "..kpplllllpppk..",  # 02 bright lavender crown highlight
    ".kppllllllllppk.",  # 03
    ".kppppppppppppk.",  # 04 rich royal indigo-purple bulb
    "kppppppppppppppk",  # 05
    "kppppppppppppppk",  # 06
    "kppppppppppppppk",  # 07
    "krpppppppppppprk",  # 08 fiery crimson lip collar begins
    "krrpppppppppprrk",  # 09
    ".krrpppppppprrk.",  # 10
    ".krcrrrrrrrrckk.",  # 11 snarling upper crimson lip
    "..kbkBBBBBBkbk..",  # 12 dark mouth slit
    "...kbwBBBBwbk...",  # 13 twin gleaming white fangs!
    "....krrrrrrk....",  # 14 lower crimson lip
    ".....kkkkkk.....",  # 15
]

# ------------------------------------------------------------------------------
# Block 3 ($8A, SP4): Front Chomp Head Upper (16x16)
# Pairs seamlessly with Block 6 TL ($AA, 8x8 at dx=+4, dy=+16) for full 16x22 jaws!
# ------------------------------------------------------------------------------
FRONT_CHOMP_16X16: list[str] = [
    ".....kkkkkk.....",  # 00
    "...kkppppppkk...",  # 01
    "..kpplllllpppk..",  # 02 sunlit lavender crown
    ".kppllllllllppk.",  # 03
    ".kppppppppppppk.",  # 04 royal indigo dome
    ".kppprrrrrrpppk.",  # 05 upper crimson jaw arch
    ".kpprBwBBwBrppk.",  # 06 gleaming upper fangs!
    "kkrrwBBBBBBwrrkk",  # 07 wide-flared crimson cheeks
    "kkBBBBBbbBBBBBkk",  # 08 cavernous dark gullet
    "kkkBBkbccbkBBkkk",  # 09 warm coral-brown throat highlight
    ".kkBkBbccbBkBkk.",  # 10
    ".kkpBbbccbbBpkk.",  # 11 jaw hinge cheeks
    ".krpkBbccbBkprk.",  # 12
    ".krkkBccccBkkrk.",  # 13
    "..krwBccccBwrk..",  # 14 side fangs tapering cleanly toward lower chin
    "...krkBccBkrk...",  # 15 seamless 10px -> 8px taper into $AA (dx=+4, dy=+16)!
]

# ------------------------------------------------------------------------------
# Block 4 ($8C, SP4): Side Idle Head facing Right (16x16; H-flip $69 for Left)
# Profile Minish Cap bulb with menacing snarling red jaws & white teeth.
# ------------------------------------------------------------------------------
SIDE_IDLE_16X16: list[str] = [
    "....kkkkkkkk....",  # 00
    "..kkppppppppkk..",  # 01
    ".kpppppppllpppk.",  # 02 profile royal purple dome + lavender highlight
    "kppppppplllllppk",  # 03
    "kppppppppppppppk",  # 04
    "kppppppppppppppk",  # 05
    "kppppppppppppppk",  # 06
    "kppppppppppppppk",  # 07
    ".kkrrrrrrpppppk.",  # 08 crimson upper lip
    "..krBBrbrrppppk.",  # 09
    "..krrwBbbbrrrrk.",  # 10 gleaming front fang + coral inner mouth
    "...krrBBBBBwrkk.",  # 11 snarling row of white teeth
    "....krrwBwkrk...",  # 12
    ".....kkrrrrrk...",  # 13 lower crimson jaw
    ".......kkkkk....",  # 14
    "................",  # 15
]

# ------------------------------------------------------------------------------
# Block 5 ($8E, SP4): Side Chomp Head Upper facing Right (16x16; H-flip $69 Left)
# Pairs seamlessly with Block 6 TR ($AB, 8x8 at dx=+6, dy=+16 R / dx=+2 L)!
# ------------------------------------------------------------------------------
SIDE_CHOMP_16X16: list[str] = [
    ".....kkkkkk.....",  # 00
    "...kkppppppkk...",  # 01
    "..kpppllllpppk..",  # 02 sunlit profile crown
    ".kpppllllllpppk.",  # 03
    "kppppppppppppppk",  # 04 royal indigo profile dome
    "kppppppppppppppk",  # 05
    "kppppppppppppppk",  # 06
    "kppppppppppppprk",  # 07 upper jaw snout
    "kkppppprrrrrrrk.",  # 08 fiery crimson upper jaw!
    ".kkpprrwBwkwkk..",  # 09 sharp upper fangs!
    "..kkrwBBBBkkk...",  # 10 dark upper palate
    "...kkBbbbbBkk...",  # 11 gaping throat cavity
    "...kBbbccbbBkk..",  # 12 warm inner gullet
    "...kBbbcccbbBkk.",  # 13
    "....kbbcccbbBkk.",  # 14
    ".....krbbcccbBk.",  # 15 seamless taper into 8x8 side chin $AB (dx=+6, dy=+16)!
]

# ------------------------------------------------------------------------------
# Block 6 ($AA/$AB/$BA/$BB): Utility 4 x 8x8 Tile Block (128 bytes)
#   TL ($AA, SP4): Front Chomp Lower Jaw Chin + Twin Fangs (8x8)
#   TR ($AB, SP4): Side Chomp Lower Jaw Chin + Fangs facing Right (8x8, H-flip L)
#   BL ($BA, SP1): Kalyxo-Emerald Vertical Stem Connector (8x8)
#   BR ($BB, SP1): Kalyxo-Emerald Horizontal Stem Connector (8x8)
# ------------------------------------------------------------------------------
FRONT_CHIN_8X8: list[str] = [
    "krwBBwrk",  # 00 twin lower fangs + crimson cheek edges
    "kckBBkck",  # 01
    "kBbbbbBk",  # 02 deep inner lower lip
    ".kwBBwk.",  # 03 sharp front fangs!
    ".krrrrk.",  # 04 fiery crimson chin
    "..kkkk..",  # 05 crisp dark chin outline
    "........",  # 06
    "........",  # 07
]

SIDE_CHIN_8X8: list[str] = [
    "krBbbBkr",  # 00 continues side throat & jaw hinge seamlessly
    "krwBbBkr",  # 01
    ".krrBBwk",  # 02 gleaming lower side fang!
    "..krrwBk",  # 03 sharp front lower teeth
    "...krrrk",  # 04 crimson lower jaw tip
    "....kkkk",  # 05 crisp outline
    "........",  # 06
    "........",  # 07
]

STEM_VERT_8X8: list[str] = [
    "..kglk..",  # 00 crisp 4px-wide Kalyxo-emerald vertical stalk (SP1)
    "..kglk..",  # 01
    "..kglk..",  # 02
    "..kglk..",  # 03
    "..kglk..",  # 04
    "..kglk..",  # 05
    "..kglk..",  # 06
    "..kglk..",  # 07
]

STEM_HORIZ_8X8: list[str] = [
    "........",  # 00
    "........",  # 01
    "kkkkkkkk",  # 02 crisp 4px-tall Kalyxo-emerald horizontal stalk (SP1)
    "llllllll",  # 03 sunlit top edge
    "gggggggg",  # 04 deep emerald shade
    "kkkkkkkk",  # 05
    "........",  # 06
    "........",  # 07
]

# ------------------------------------------------------------------------------
# Block 7 ($AC, SP4): Diagonal Wooden Deku Stick Pickup w/ Green Leaf (16x16)
# Dedicated Page-1 pickup block ($5AC0/$5BC0, attr $39) in Universal SP4 so
# Subtype 1 drops ALWAYS render a crisp earthy-brown wooden Deku branch
# (#B06028 / #F0A068 / #B88820) with a bright sprouting Deku leaf (#489030/#98D070)!
# ------------------------------------------------------------------------------
DEKU_STICK_16X16: list[str] = [
    "................",  # 00
    ".........kkk....",  # 01 crisp sprouting green Deku leaf tip
    "........kmmgk...",  # 02 sunlit lime-green leaf blade
    ".......kmwggkkk.",  # 03 bright leaf glint + stick tip outline
    ".......kggkkttk.",  # 04 leaf stem meets beveled tan-bark wood tip
    "........kktobbk.",  # 05 diagonal wooden branch (tan/ochre/earthy-brown)
    ".......kktobbk..",  # 06
    "......kktobbk...",  # 07
    ".....kktoBbk....",  # 08 natural dark bark knot texture
    "....kktobbk.....",  # 09
    "...kktobbk......",  # 10
    "..kktobbk.......",  # 11
    ".kktobbk........",  # 12
    ".ktobbk.........",  # 13 wooden butt end
    ".kbbkk..........",  # 14
    "..kk............",  # 15
]


def _encode_8x8_4bpp(grid: list[list[int]], ox: int = 0, oy: int = 0) -> bytes:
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


def _parse_grid(rows: list[str], legend: dict[str, int], w: int, h: int, name: str) -> list[list[int]]:
    assert len(rows) == h, f"{name}: expected {h} rows, got {len(rows)}"
    out: list[list[int]] = []
    for y, row in enumerate(rows):
        assert len(row) == w, f"{name} row {y}: expected len {w}, got {len(row)}"
        out.append([legend[ch] for ch in row])
    return out


def _encode_16x16_block(rows: list[str], legend: dict[str, int], name: str) -> bytes:
    grid = _parse_grid(rows, legend, 16, 16, name)
    # Row-major 16x16 OBJ layout: TL, TR (top 64B), BL, BR (bottom 64B)
    return (
        _encode_8x8_4bpp(grid, 0, 0)
        + _encode_8x8_4bpp(grid, 8, 0)
        + _encode_8x8_4bpp(grid, 0, 8)
        + _encode_8x8_4bpp(grid, 8, 8)
    )


def _encode_utility_block() -> bytes:
    return (
        _encode_8x8_4bpp(_parse_grid(FRONT_CHIN_8X8, HEAD_LEGEND, 8, 8, "FRONT_CHIN_8X8"))
        + _encode_8x8_4bpp(_parse_grid(SIDE_CHIN_8X8, HEAD_LEGEND, 8, 8, "SIDE_CHIN_8X8"))
        + _encode_8x8_4bpp(_parse_grid(STEM_VERT_8X8, BUSH_LEGEND, 8, 8, "STEM_VERT_8X8"))
        + _encode_8x8_4bpp(_parse_grid(STEM_HORIZ_8X8, BUSH_LEGEND, 8, 8, "STEM_HORIZ_8X8"))
    )


def build_4bpp_bytes(*, use_builtin: bool = False) -> bytes:
    if not use_builtin:
        _gen_dir = str(Path(__file__).resolve().parent)
        if _gen_dir not in sys.path:
            sys.path.insert(0, _gen_dir)
        import sync_yaze_editable_art as _yaze_sync

        packed = _yaze_sync.try_pack_from_editable_png("deku_baba")
        if packed is not None:
            return packed
    payload = (
        _encode_16x16_block(KALYXO_BUSH_16X16, BUSH_LEGEND, "KALYXO_BUSH_16X16")
        + _encode_16x16_block(APPEAR_BUD_16X16, HEAD_LEGEND, "APPEAR_BUD_16X16")
        + _encode_16x16_block(FRONT_IDLE_16X16, HEAD_LEGEND, "FRONT_IDLE_16X16")
        + _encode_16x16_block(FRONT_CHOMP_16X16, HEAD_LEGEND, "FRONT_CHOMP_16X16")
        + _encode_16x16_block(SIDE_IDLE_16X16, HEAD_LEGEND, "SIDE_IDLE_16X16")
        + _encode_16x16_block(SIDE_CHOMP_16X16, HEAD_LEGEND, "SIDE_CHOMP_16X16")
        + _encode_utility_block()
        + _encode_16x16_block(DEKU_STICK_16X16, HEAD_LEGEND, "DEKU_STICK_16X16")
    )
    assert len(payload) == 1024, f"Expected 1024 bytes, got {len(payload)}"
    return payload


def _render_grid(rows: list[str], legend: dict[str, int], rgb: dict[int, tuple[int, int, int, int]], hflip: bool = False):
    from PIL import Image

    h, w = len(rows), len(rows[0])
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = im.load()
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            c = rgb[legend[ch]]
            px[(w - 1 - x) if hflip else x, y] = c
    return im


def _write_preview(out_path: Path) -> None:
    from PIL import Image, ImageDraw

    bush = _render_grid(KALYXO_BUSH_16X16, BUSH_LEGEND, SP1_RGB)
    bud = _render_grid(APPEAR_BUD_16X16, HEAD_LEGEND, SP4_RGB)
    f_idle = _render_grid(FRONT_IDLE_16X16, HEAD_LEGEND, SP4_RGB)
    f_chomp = _render_grid(FRONT_CHOMP_16X16, HEAD_LEGEND, SP4_RGB)
    f_chin = _render_grid(FRONT_CHIN_8X8, HEAD_LEGEND, SP4_RGB)
    s_idle_r = _render_grid(SIDE_IDLE_16X16, HEAD_LEGEND, SP4_RGB)
    s_idle_l = _render_grid(SIDE_IDLE_16X16, HEAD_LEGEND, SP4_RGB, hflip=True)
    s_chomp_r = _render_grid(SIDE_CHOMP_16X16, HEAD_LEGEND, SP4_RGB)
    s_chomp_l = _render_grid(SIDE_CHOMP_16X16, HEAD_LEGEND, SP4_RGB, hflip=True)
    s_chin_r = _render_grid(SIDE_CHIN_8X8, HEAD_LEGEND, SP4_RGB)
    s_chin_l = _render_grid(SIDE_CHIN_8X8, HEAD_LEGEND, SP4_RGB, hflip=True)
    stem_v = _render_grid(STEM_VERT_8X8, BUSH_LEGEND, SP1_RGB)
    stem_h = _render_grid(STEM_HORIZ_8X8, BUSH_LEGEND, SP1_RGB)
    stick = _render_grid(DEKU_STICK_16X16, HEAD_LEGEND, SP4_RGB)

    # Composite exact in-game OAM poses matching Sprites/Enemies/deku_baba.asm!
    # Origin (bx, by) = leaf base top-left inside a 36x44 frame canvas
    def compose(parts: list[tuple[Image.Image, int, int]]) -> Image.Image:
        fr = Image.new("RGBA", (36, 44), (0, 0, 0, 0))
        for im, x, y in parts:
            fr.alpha_composite(im, (x, y))
        return fr

    bx, by = 10, 26  # standard grounded poses
    poses = [
        ("0. Hidden Bush", compose([(bush, bx, by)]), False),
        ("1. Appear",      compose([(bud, bx, by - 9), (bush, bx, by)]), False),
        ("2. Idle (Front)",compose([(bush, bx, by), (stem_v, bx + 4, by - 5), (f_idle, bx, by - 17)]), False),
        ("3. Telegraph F", compose([(bush, bx, by), (stem_v, bx + 4, by - 6), (f_chomp, bx, by - 22), (f_chin, bx + 4, by - 6)]), False),
        ("4. Lunge Front", compose([(bush, 10, 4), (stem_v, 14, 15), (f_chomp, 10, 18), (f_chin, 14, 34)]), True),
        ("5. Idle (Right)",compose([(bush, bx, by), (stem_v, bx + 4, by - 5), (s_idle_r, bx + 1, by - 16)]), False),
        ("6. Lunge Right", compose([(bush, 2, by), (stem_h, 12, by + 1), (s_chomp_r, 17, by - 9), (s_chin_r, 23, by + 7)]), False),
        ("7. Lunge Left*", compose([(bush, 18, by), (stem_h, 16, by + 1), (s_chomp_l, 3, by - 9), (s_chin_l, 5, by + 7)]), False),
    ]

    scale = 4
    col_w = 152
    W = 24 + len(poses) * col_w
    H = 440
    canvas = Image.new("RGBA", (W, H), (24, 29, 38, 255))
    draw = ImageDraw.Draw(canvas)

    draw.rectangle([0, 0, W, 44], fill=(16, 20, 28, 255))
    draw.text((16, 8), "MINISH CAP DEKU BABA V2 -- KALYXO BUSH (SP1 $23) + ROYAL-PURPLE/CRIMSON HEAD (SP4 $29/$69) [4x]", fill=(255, 214, 70, 255))
    draw.text((16, 24), "Sprite $86 (Bank $32) | 8 x 16x16 = 1024 B at Page 1 $84-$8E,$AA,$AC | 4 NMI Stages <= 256 B/f | Drops Wooden Deku Stick ($86 Sub1 -> $7EF395 +1)", fill=(175, 205, 225, 255))

    # Row 1: Exact in-game OAM poses over Kalyxo grass turf (#4A9C4A)
    for i, (label, fr, full_turf) in enumerate(poses):
        x0 = 16 + i * col_w
        y0 = 56
        draw.rectangle([x0, y0, x0 + col_w - 8, y0 + 204], fill=(34, 41, 54, 255), outline=(60, 72, 92, 255))
        turf_y = y0 + 22 if full_turf else y0 + 132
        draw.rectangle([x0 + 1, turf_y, x0 + col_w - 9, y0 + 203], fill=(74, 156, 74, 255))
        draw.text((x0 + 6, y0 + 5), label, fill=(235, 240, 250, 255))
        big = fr.resize((fr.width * scale, fr.height * scale), Image.Resampling.NEAREST)
        canvas.alpha_composite(big, (x0 + (col_w - 8 - big.width) // 2, y0 + 22))

    # Row 2: All 8 raw 16x16 VRAM blocks (1024 B) + palette legend
    draw.text((16, 274), "EXACT 1024-BYTE VRAM PACK (Page 1 Slot 2: $84-$8E, $AA, $AC -- Zero Overlap w/ Deku Flower $80/$82/$A0/$A2 & Magic Bean $A4-$A8):", fill=(156, 214, 115, 255))
    util_preview = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    util_preview.alpha_composite(f_chin, (0, 0))
    util_preview.alpha_composite(s_chin_r, (8, 0))
    util_preview.alpha_composite(stem_v, (0, 8))
    util_preview.alpha_composite(stem_h, (8, 8))

    blocks = [
        ("$84 Kalyxo Bush", bush, "SP1 $23"),
        ("$86 Appear Bud",  bud, "SP4 $29"),
        ("$88 Front Idle",  f_idle, "SP4 $29"),
        ("$8A Front Chomp", f_chomp, "SP4 $29"),
        ("$8C Side Idle*",  s_idle_r, "SP4 $29/$69"),
        ("$8E Side Chomp*", s_chomp_r, "SP4 $29/$69"),
        ("$AA Chins+Stems", util_preview, "SP4 / SP1"),
        ("$AC Deku Stick",  stick, "SP4 $39"),
    ]
    for i, (tlabel, tim, pal_tag) in enumerate(blocks):
        tx = 16 + i * 136
        ty = 294
        draw.rectangle([tx, ty, tx + 126, ty + 128], fill=(34, 41, 54, 255), outline=(64, 76, 98, 255))
        draw.text((tx + 6, ty + 5), tlabel, fill=(235, 240, 250, 255))
        draw.text((tx + 6, ty + 19), pal_tag, fill=(165, 195, 220, 255))
        canvas.alpha_composite(tim.resize((64, 64), Image.Resampling.NEAREST), (tx + 31, ty + 42))

    # Right summary box next to blocks
    rx = 16 + 8 * 136
    if rx + 110 < W - 16:
        draw.rectangle([rx, 294, W - 16, 422], fill=(30, 36, 48, 255), outline=(255, 206, 33, 255))
        draw.text((rx + 10, 302), "KALYXO BUSH + DROP", fill=(255, 214, 70, 255))
        lines = [
            "Bush ($84): SP1",
            "Head ($86-$8E): SP4",
            "Drop ($AC): SP4 $39",
            "  Wooden Stick+Leaf",
            "  -> $7EF395 +1",
        ]
        for li, ln in enumerate(lines):
            draw.text((rx + 10, 322 + li * 16), ln, fill=(215, 226, 240, 255))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify Data/graphics/enemies/deku_baba.4bpp matches generator")
    parser.add_argument("--from-builtin", action="store_true", help="Build from built-in ASCII grids instead of Yaze editable PNG")
    parser.add_argument("--preview", type=Path, default=None, help="Optional 4x PNG preview output path")
    args = parser.parse_args(argv)

    payload = build_4bpp_bytes(use_builtin=args.from_builtin)
    if args.preview is not None:
        _write_preview(args.preview)

    if args.check:
        if not OUT_4BPP.is_file():
            print(f"MISSING: {OUT_4BPP}", file=sys.stderr)
            return 1
        actual = OUT_4BPP.read_bytes()
        if actual != payload:
            print(f"DRIFT: {OUT_4BPP} differs from build_deku_baba_art.py ({len(actual)} vs {len(payload)} bytes)", file=sys.stderr)
            return 1
        print(f"OK: {OUT_4BPP} matches generator ({len(payload)} bytes)")
        return 0

    OUT_4BPP.parent.mkdir(parents=True, exist_ok=True)
    OUT_4BPP.write_bytes(payload)
    print(f"Wrote {OUT_4BPP} ({len(payload)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
