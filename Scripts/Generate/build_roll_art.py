#!/usr/bin/env python3
"""Generate or verify the full-scale 2-OAM-tile 4BPP Minish Cap Tap-to-Roll art.

Output:
  Data/graphics/link/tap_roll.4bpp (5,376 bytes = $1500 = 21 x 256 B poses)

Source reference:
  Authentic Minish Cap Link ground roll frames (MightyM0rgasm rip, 3 directions
  x 7 poses; Side Left mirrors cleanly via OAM H-flip $40 and negated dx across
  Link's horizontal centerline x=+8 for Side Right).

Each 256-byte pose packs TWO 16x16 OAM blocks (Tile 0 = CHR $00, Tile 1 = CHR $02)
in SNES VRAM-contiguous row-major DMA order so NMI uploads the entire full-scale
pose in just TWO 128-byte bursts (256 B total):
  +$00..$3F (64 B): Tile 0 Top row (TL 32B + TR 32B) -> VRAM $4000..$401F (CHR $00/$01)
  +$40..$7F (64 B): Tile 1 Top row (TL 32B + TR 32B) -> VRAM $4020..$403F (CHR $02/$03)
  +$80..$BF (64 B): Tile 0 Bot row (BL 32B + BR 32B) -> VRAM $4100..$411F (CHR $10/$11)
  +$C0..$FF (64 B): Tile 1 Bot row (BL 32B + BR 32B) -> VRAM $4120..$413F (CHR $12/$13)

Both slots ($4000/$4100 Link Head and $4020/$4120 Link Body) are exclusively owned
by Link and automatically restored by vanilla NMI ($008A0C) on roll completion —
zero restore DMA and zero impact on protected dropable VRAM tiles.

Frame table (3 directions x 7 full-scale 1:1 Minish Cap Link ground-roll poses):
  Down (0..6):
    0 (+$0000): down0_dive    - Forward plunge into ground roll
    1 (+$0100): down1_tuck    - Shoulder tuck
    2 (+$0200): down2_roll90  - 90 deg rolled ball
    3 (+$0300): down3_invert  - 180 deg inverted roll
    4 (+$0400): down4_roll270 - 270 deg spinning out
    5 (+$0500): down5_unroll  - Low landing unroll
    6 (+$0600): down6_kneel   - One-knee landing settle recovery
  Side Left (7..13; H-flipped around Link center x=+8 for Right):
    7..13 (+$0700..+$0D00): side0_dive .. side6_kneel
  Up (14..20):
   14..20 (+$0E00..+$1400): up0_dive .. up6_kneel

Palette invariant:
  Authored strictly in ALTTP / Oracle Link SP-7 Mail palette indices (0..14;
  index 15 unused). Tunic/cap shades use indices 9..12 so Green Mail, Blue Mail,
  and Red Mail tint automatically through Palettes_Load_LinkArmorAndGloves.

Usage:
  python3 Scripts/Generate/build_roll_art.py [--check] [--preview OUT.png] [--scale N]
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT_4BPP = ROOT / "Data/graphics/link/tap_roll.4bpp"
MC_LINK_SHEET = ROOT / "Data/graphics/link/mc_link_sheet.4bpp"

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
    "r": 7,   # #C51820 Minish Cap crimson red shoes/cuff
    "u": 8,   # #3152FF bright blue eyes
    "d": 9,   # Mail tunic darkest crease   (G:#004A18 B:#000083 R:#A40000)
    "L": 10,  # Mail tunic bright highlight (G:#62E629 B:#0083C5 R:#FF8383)
    "g": 11,  # Mail tunic mid-dark shade   (G:#318318 B:#004183 R:#BD0000)
    "G": 12,  # Mail tunic primary fill     (G:#00C500 B:#0083FF R:#FF3939)
    "t": 13,  # #A47B41 / #E69452 tan brown boot/belt/rim
    "b": 14,  # #8B5A29 dark brown belt/boot/cuff shadow
}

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


@dataclass(frozen=True)
class RollFrameSpec:
    name: str
    rows: list[str]
    anchor_x: int
    anchor_y: int
    t0_local: tuple[int, int]
    t1_local: tuple[int, int]

    @property
    def oam_offsets(self) -> tuple[int, int, int, int]:
        """Signed OAM offsets (dx0, dy0, dx1, dy1) relative to (LinkSX, LinkSY)."""
        return (
            self.anchor_x + self.t0_local[0],
            self.anchor_y + self.t0_local[1],
            self.anchor_x + self.t1_local[0],
            self.anchor_y + self.t1_local[1],
        )


DOWN_0_DIVE = [
    ".......kkkk.......",
    "......kdGGgk......",
    "......kgGGGk......",
    ".....kdgGGGdk.....",
    "....kkgGGGGgkk....",
    "...kdkGGGGGGkdk...",
    "..kdkgGGGGGGgkdk..",
    "bttggGGGGGGGGggttb",
    "bsfgGGGGGGGGGggfsb",
    ".bssGGGGGGGGGGgsb.",
    "..ktGGGGGGGGGGtk..",
    "..kbtGGGGGGGGtbk..",
    "..bsytGGGGGtyok...",
    "..oyyyyyyyyyyb....",
    "..oyyyyyyyyytk....",
    "..tsyyyoyyyybbk...",
    "...tsstyyyytbrk...",
    "....btssyyobkk....",
    "......bttbb.......",
]

DOWN_1_TUCK = [
    "........kk........",
    "......kkggkk......",
    ".....kGkGGkGk.....",
    "....kGkgGGgkGk....",
    "...kLgkGGGGkgLk...",
    "..kLLkgGGGGgkLLk..",
    "..kykkgGGGGgkkyk..",
    "..kydkGGGGGGkdyk..",
    ".bsdkgGGGGGGgkdsb.",
    "bffdkGGGGGGGGkdffb",
    "tstggGGGGGGGGggtst",
    "...kggGGGGGGggk...",
    "...kgggGGGgggdk...",
    "..bodggggggggk....",
    "..byyggggggggk....",
    "...tyyggggggk.....",
    "....tooggggk......",
    ".....bbtttb.......",
]

DOWN_2_ROLL90 = [
    "......kggggk......",
    ".....kGbbbbGk.....",
    "....kbbGGGGbbk....",
    "...kdGGGGGGGGdk...",
    "..kLkgGGGGGGgkLk..",
    "..kLLggGGGgggLLk..",
    "...kLdggggggdLk...",
    "....kLdggggdLk....",
    "...kksooooooskk...",
    "..kybktyyyytkbyk..",
    "..kybtyyyyyytbyk..",
    "..boygGgkkgGgyob..",
    ".bssgGGkggkGGgssb.",
    "tsfdGGgkggkgGGdfst",
    "bstdGgkdggdkgGdtsb",
    "...kgkggggggkgk...",
    "...kdggggggggdk...",
    "....kdggggggdk....",
    ".....kdggggdk.....",
    ".......kddk.......",
]

DOWN_3_INVERT = [
    "...ktsskksstk...",
    "...ktffkkfftk...",
    "....kffkkffk....",
    "..tyksskksskk...",
    ".tykgGGGGGGgkk..",
    ".bkgGGGGGGGGgk..",
    ".kLkbbbbbbbbkLk.",
    ".kLLgGGGGGGgLLk.",
    "..kLggGGGGggLk..",
    ".kykggggggggkyk.",
    "bsybkdggggdkbysk",
    "bttgooottooogttb",
    "..kdgtyyyytgdk..",
    "...kdgtyytgdk...",
    "....kddddddk....",
    "....kdggggdk....",
    ".....kggggk.....",
    "......kddk......",
]

DOWN_4_ROLL270 = [
    "......ttt.........",
    "....byyoyyt.......",
    "...tyyoysoot......",
    "..tsotyotsfft.....",
    "..btttbtsftbsk....",
    "...kosubffbustk...",
    "..kstwuwffwuwtsk..",
    "btsytkkksskkktystb",
    "bskyktfskksftkyksb",
    ".bkskfffkkfffkskb.",
    "...kkfffttfffkk...",
    "..kLksffbbffskLk..",
    ".kLLkkffbbffkkLLk.",
    ".kLLdksskksskdLLk.",
    "..kbdGkkkkkkGdbk..",
    "...kkgGGGGGGgkk...",
    ".....kdggggdk.....",
    "......kkkkkk......",
]

DOWN_5_UNROLL = [
    "....kdGGGGdk.....",
    "...kgGGGGGGgk....",
    "..kgGGGGGGGGgk...",
    ".kdgtyyyyyytgdk..",
    "stbtyyyyyyyytbbst",
    "fbtyyyyyyyyyytffb",
    "btsyysyyyysyytsb.",
    ".btytyyyytstsyb..",
    ".kbbssyysbffbyk..",
    ".ksbbbsbbsbkbyk..",
    "..ktwubffbuwtk...",
    ".kbkkuwffwukkbk..",
    "kLLffksssskffLbk.",
    "kLLffkttttkffLbk.",
    ".kbbkkkkkkkkbbk..",
    "..kgrffrrffrgk...",
    "..kkfffssfffkk...",
    "...ksfsbbfssk....",
    "....kkkkkkkk.....",
]

DOWN_6_KNEEL = [
    ".....kggggk.....",
    "....kgGGGGgk....",
    "...kgGGGGGGgk...",
    "..kgGGGGGGGGgk..",
    "..kGGGGGGGGGGk..",
    "tbbgtyyyyyytgbbt",
    "bfttyyyyyyyyttfb",
    "bsbyyyyyyysyytsb",
    ".boyyoyyyyttytb.",
    ".kbytyyyybstoyk.",
    ".kyboyysbsfsbyk.",
    ".kytkostbsbktyk.",
    ".kobwubbsbuwbok.",
    "kLkksuwffwuskkLk",
    "kLLkbsffffsbkLLk",
    "kLLkGboooobGkLLk",
    "kLLkGGgyygGGkLLk",
    "kffkkgGGGGgkkffk",
    "ksfk.kkkkkk.kfsk",
    ".kk..........kk.",
]

SIDE_0_DIVE = [
    ".....gGGGGGgd....",
    "...gGGGGGGGGGgd..",
    "..gGGGGGGggggggk.",
    ".gGGGGGGggkkkkkgk",
    ".gGGGGGggkddk..k.",
    ".gGGGGGggggdk....",
    ".tgGGGdftkddsy...",
    "bysyyttffksyyg...",
    "tysyyybykkkotGg..",
    "syybyytbykstGGGg.",
    "tyybssssbykkgGGg.",
    ".tykbffkkkkLLgGk.",
    "..b.kfkffLLLLkgk.",
    "....kkkfsLLbkggk.",
    "......kkkkkkbbk..",
    ".....krrbggggk...",
    ".....krrrbbkk....",
    "......kkkkk......",
]

SIDE_1_TUCK = [
    "....gGGGgk..........",
    "...GGGgdk...........",
    "..gGGGgk..y.........",
    ".dGGGgkdGoykgGGGg...",
    ".gGGGddGGyybGGGGGgk.",
    "dgGGGdGGGybkgGGGGGgk",
    "dgGGGGGgybokdbbgGGGk",
    "dggGGGgkkkkkkLLkbbkk",
    ".dggggksftkykLLLkGGk",
    ".kggggsbfkybskLLkGgk",
    ".kdgggyybsbfkfLbkgk.",
    "..kdgsyybtfkfffkbbk.",
    "...kbysbsssskskrrk..",
    ".....tyybbkk.krrk...",
    "......tyyot...kk....",
    ".......ttb..........",
]

SIDE_2_ROLL90 = [
    "........gGGGbgk....",
    ".......gGGGGbGGk...",
    "......gGGGGgbGGsk..",
    "......dGGGgbgGgsbk.",
    "..d..ddggdkbggkbbk.",
    ".gG.ybbdgbLkdkobrrk",
    ".GG.kyotdLLLkkkobrk",
    "gGgkdyyookLLLsskbrk",
    "gGkkggybsbkkLffkkk.",
    "gGgkggybksbtkkk....",
    "dGGggkkokybsswut...",
    "kggggkbtkybfswuyt..",
    ".kgggktfktbffkoyt..",
    ".kdggkffsybfstyt...",
    "..kdggfsgyyyyob....",
    "...kdggggoofst.....",
    "....kkddddkt.......",
    "......kkkk.........",
]

SIDE_3_INVERT = [
    "...gbbtttt......",
    "..gGtffffsk.....",
    ".gGGsffffsrk....",
    ".bGGGbrrrrbk....",
    "gGbGGddkkkk.kk..",
    "gGGbkkkffksktyb.",
    "gggkLLLffkubsyyb",
    "kgkLLLLkkwwkbtyt",
    "kdkLLkkssffsstyt",
    ".kdgtsssfsssstot",
    "..ktybbbbttsyytb",
    "..tyksyyytyyyyb.",
    "...kokkkbbtyysk.",
    "kg..kgksffGGGgk.",
    "kdGkkGGksfGGgdk.",
    ".kdGGGGGksggdk..",
    "..kdgggggggdk...",
    "...kkdddddkk....",
    ".....kkkk.......",
]

SIDE_4_ROLL270 = [
    "...tt....byyyt....",
    "..tfs.kk.bboyyt...",
    ".tffrksskksboysG..",
    "tffrksfuubsysyyGg.",
    "sfrbkkfwwksyysyGG.",
    "gbbkffkffsssyyGGGg",
    "GgsksskssstyyyGGGg",
    "GGgkLLksbtyyytGGGd",
    "GGGkLLkbyokttdgGGd",
    "kbbkLLLbyksffdgggk",
    "kggdkLLbykksfgggdk",
    ".kgggkkdokdksggdk.",
    "..kkdddkk.kdggdk..",
    "....kkkdkkgggdk...",
    ".......kdggdkk....",
    "........kkkk......",
]

SIDE_5_UNROLL = [
    ".....ttbgGGg......",
    "...tsyyyGGGGGg....",
    "..tyyyssGGGGGGg...",
    ".tyyotyyyGGGGGGd..",
    ".boybtyyyGGGggGgd.",
    "..bbsssyysggggggd.",
    "...kbkfstydgddgggk",
    ".kkkuwftyksffdgggk",
    "krbsuwfbykfftkdggk",
    "krrsfffbykstkdkdgk",
    "krrkkffbyykkkk.kgk",
    "krkffkksoytkfy.kdk",
    "krksfLLLLggdk...k.",
    "kbbkkLLLLkgk......",
    ".kbkgkkkkddk......",
    "..kkdgggbkk.......",
    "....kkkkk.........",
]

SIDE_6_KNEEL = [
    "....tbGGGGGgg....",
    "..oyyGGGGGGGgd...",
    ".tyyooGGGGGGGgd..",
    "tyyoyyyGGGGGgggd.",
    "byobyyygGGGggggd.",
    ".bbssyyyggggggggk",
    "..kfftyytdggggggk",
    "..ktkfytkfftgdgdk",
    ".ksuwftykstkdkgk.",
    ".ksuwfbyktkoy.dk.",
    "..ksffbykkddk.k..",
    "...kssbokdggdk...",
    "....kbkkgggggbk..",
    ".....kLLLgggbGGk.",
    "....kLLLkbbbGGdk.",
    "...kLLLkggGGGgk..",
    "..kffLkggGGgbrk..",
    "..kfsk.kkbrrrk...",
]

UP_0_DIVE = [
    ".......kggk.......",
    ".....kgGGGGgk.....",
    "....kGGGGGGGGk....",
    "...kGGGGGGGGGGk...",
    "...kGkGGGGGGkGk...",
    "bstdggkgGGgkggdtsb",
    "tsfdgggkGGkgggdfst",
    ".bssdggkggkggdssb.",
    "..bbydggkkggdybb..",
    "..kybtyddddytbyk..",
    "..kybktyyyytkbyk..",
    "...kksooooooskk...",
    "....kLggggggLk....",
    "...kLdGggggGdLk...",
    "..kLLgGGggGGgLLk..",
    "..kLkgGGGGGGgkLk..",
    "...kdggGGGGggdk...",
    "....kbbggggbbk....",
    ".....kdbbbbdk.....",
    "......kddddk......",
]

UP_1_TUCK = [
    "......kggk......",
    ".....kGGGGk.....",
    "....kggGGggk....",
    "....kdggggdk....",
    "...kdgtyytgdk...",
    "..kdgtyyyytgdk..",
    "bstgoyottoyogtsb",
    "ksybkggggggkbysb",
    ".kykgGGggGGgkyk.",
    "..kLGGGGGGGGLk..",
    ".kLLGGGGGGGGLLk.",
    ".kLkbbbbbbbbkLk.",
    "..kgggGGGGgggkb.",
    "..kkggggggggkyt.",
    "...kkssddsskyt..",
    "....kffkkffk....",
    "...ktffkkfftk...",
    "...ktttkktttk...",
    "....kkk..kkk....",
]

UP_2_ROLL90 = [
    "......kggggk......",
    ".....kgGGGGgk.....",
    "...kkgGGGGGGgkk...",
    "..kbgGkkkkkkGgbk..",
    ".kLLdksskksskdLLk.",
    ".kLLkkffbbffkkLLk.",
    "..kLksffbbffskLk..",
    "...kkfffttfffkk...",
    ".bkskfffkkfffkskb.",
    "bskyktfskksftkyksb",
    "btsytkkksskkktystb",
    "..kstwuwffwuwtsk..",
    "...ktsubffbusok...",
    "....ksbtfstbtttb..",
    ".....tffstoytost..",
    "......toosyoyyt...",
    ".......tyyoyyb....",
    ".........ttt......",
]

UP_3_INVERT = [
    ".....ksskkssk.....",
    "....ksffbbffsk....",
    "...kGfffssfffGk...",
    "...kgrffrrffrgk...",
    "..kbbkbbkkbbkbbk..",
    ".kbLffkttttkffLLk.",
    ".kbLffksssskffLLk.",
    "..kbkkuwffwukkbk..",
    "...ktwubffbuwtk...",
    "..kybkbsbbsbbbsk..",
    "..kybffbsyyssbbk..",
    "..byststyyyytytb..",
    ".bstyssyyyysyystb.",
    "bfftyysyyyyyyytbfb",
    ".sbbtyyyyyyyytbts.",
    "..kdgtyyyyyytgdk..",
    "...kggggggggggk...",
    "....kggggggggk....",
    ".....kdggggdk.....",
]

UP_4_ROLL270 = [
    ".......bbttb......",
    "....kkboyysstb....",
    "...krrtyyyytsst...",
    "...kbbtyyyoyyyst..",
    "....ktyyyyyyyyyo..",
    "....byyyyyyyyyyo..",
    "...koytgGGGgtysb..",
    "..kbtgGGGGGGgtbk..",
    "..ktgGGGGGGGGgtk..",
    ".bssgGGGGGGGGgssb.",
    "bsfdgGGGGGGGGgdfsb",
    "bttdgGGGGGGGGgdttb",
    "..kdkgGGGGGGgkdk..",
    "...kdkgGGGGgkdk...",
    "....kkggGGggkk....",
    ".....kdggggdk.....",
    "......kggggk......",
]

UP_5_UNROLL = [
    "......kGGGGoot....",
    ".....kGGGGGGyyt...",
    "....kGGGGGGGGyyb..",
    "....kGGGGGGGGdob..",
    "...kdGGGGGGGGgk...",
    "...kgGGGGGGGGgk...",
    "tstgggGGGGGGgggtst",
    "bffdkggGGGGggkdffb",
    ".bsdkggggggggkdsb.",
    "..kydkggggggkdyk..",
    "..kLkkggggggkkLk..",
    "..kLLkdggggdkLLk..",
    "...kLgkggggkgLk...",
    "....kGkdggdkGk....",
    ".....kGkggkGk.....",
    "......kkddkk......",
    "........kk........",
]

UP_6_KNEEL = [
    ".....kGGGGg.....",
    "....kGGGGGGg....",
    "...kGGGGGGGGd...",
    "...dGGGGGGGGd...",
    "..kdgGGGGGGgdk..",
    ".tsdgGGGGGGgdst.",
    "bsfddgGGGGgddfsb",
    ".bsbkggGGggkbsb.",
    "..bbkggggggkbb..",
    "..kyokggggkoyk..",
    "...kkkdggdkkk...",
    "..kLdgkggkgdLk..",
    ".kLLdbbkkbbdLLk.",
    ".kLLbGGGGGGbLLk.",
    "kLLkgkkkkkkgkLLk",
    "kssdkttkkttkdssk",
    ".kkdkbbkkbbkdkk.",
    "...kbrrddrrbk...",
    "...krrrkkrrrk...",
    "....kkk..kkk....",
]

SPECS = [
    RollFrameSpec("down0_dive", DOWN_0_DIVE, anchor_x=-1, anchor_y=3, t0_local=(0, 0), t1_local=(2, 3)),
    RollFrameSpec("down1_tuck", DOWN_1_TUCK, anchor_x=-1, anchor_y=4, t0_local=(0, 0), t1_local=(2, 2)),
    RollFrameSpec("down2_roll90", DOWN_2_ROLL90, anchor_x=-1, anchor_y=1, t0_local=(0, 0), t1_local=(2, 4)),
    RollFrameSpec("down3_invert", DOWN_3_INVERT, anchor_x=0, anchor_y=3, t0_local=(0, 0), t1_local=(0, 2)),
    RollFrameSpec("down4_roll270", DOWN_4_ROLL270, anchor_x=-1, anchor_y=3, t0_local=(0, 0), t1_local=(2, 2)),
    RollFrameSpec("down5_unroll", DOWN_5_UNROLL, anchor_x=0, anchor_y=3, t0_local=(0, 0), t1_local=(1, 3)),
    RollFrameSpec("down6_kneel", DOWN_6_KNEEL, anchor_x=0, anchor_y=2, t0_local=(0, 0), t1_local=(0, 4)),
    RollFrameSpec("side0_dive", SIDE_0_DIVE, anchor_x=0, anchor_y=4, t0_local=(0, 0), t1_local=(1, 2)),
    RollFrameSpec("side1_tuck", SIDE_1_TUCK, anchor_x=-2, anchor_y=6, t0_local=(0, 0), t1_local=(4, 0)),
    RollFrameSpec("side2_roll90", SIDE_2_ROLL90, anchor_x=-1, anchor_y=3, t0_local=(0, 0), t1_local=(3, 2)),
    RollFrameSpec("side3_invert", SIDE_3_INVERT, anchor_x=0, anchor_y=2, t0_local=(0, 0), t1_local=(0, 3)),
    RollFrameSpec("side4_roll270", SIDE_4_ROLL270, anchor_x=-1, anchor_y=5, t0_local=(0, 0), t1_local=(2, 0)),
    RollFrameSpec("side5_unroll", SIDE_5_UNROLL, anchor_x=-1, anchor_y=5, t0_local=(0, 0), t1_local=(2, 1)),
    RollFrameSpec("side6_kneel", SIDE_6_KNEEL, anchor_x=0, anchor_y=4, t0_local=(0, 0), t1_local=(1, 2)),
    RollFrameSpec("up0_dive", UP_0_DIVE, anchor_x=-1, anchor_y=2, t0_local=(0, 0), t1_local=(2, 4)),
    RollFrameSpec("up1_tuck", UP_1_TUCK, anchor_x=0, anchor_y=3, t0_local=(0, 0), t1_local=(0, 3)),
    RollFrameSpec("up2_roll90", UP_2_ROLL90, anchor_x=-1, anchor_y=3, t0_local=(0, 0), t1_local=(2, 2)),
    RollFrameSpec("up3_invert", UP_3_INVERT, anchor_x=-1, anchor_y=2, t0_local=(0, 0), t1_local=(2, 3)),
    RollFrameSpec("up4_roll270", UP_4_ROLL270, anchor_x=-1, anchor_y=4, t0_local=(0, 0), t1_local=(2, 1)),
    RollFrameSpec("up5_unroll", UP_5_UNROLL, anchor_x=-1, anchor_y=5, t0_local=(0, 0), t1_local=(2, 1)),
    RollFrameSpec("up6_kneel", UP_6_KNEEL, anchor_x=0, anchor_y=2, t0_local=(0, 0), t1_local=(0, 4)),
]

ALL_FRAMES: list[RollFrameSpec] = SPECS
DOWN_FRAMES: list[RollFrameSpec] = ALL_FRAMES[0:7]
SIDE_FRAMES: list[RollFrameSpec] = ALL_FRAMES[7:14]
UP_FRAMES: list[RollFrameSpec] = ALL_FRAMES[14:21]

FRAME_COUNT = len(ALL_FRAMES)
BYTES_PER_FRAME = 256
TOTAL_BYTES = FRAME_COUNT * BYTES_PER_FRAME
assert FRAME_COUNT == 21 and TOTAL_BYTES == 0x1500


def _decode_grid(spec: RollFrameSpec) -> list[list[int]]:
    h = len(spec.rows)
    w = len(spec.rows[0])
    out: list[list[int]] = []
    for r_idx, row in enumerate(spec.rows):
        if len(row) != w:
            raise ValueError(f"{spec.name} row {r_idx}: len={len(row)} != {w}")
        vals: list[int] = []
        for ch in row:
            if ch not in LINK_LEGEND:
                raise ValueError(f"{spec.name}: unknown palette char {ch!r}")
            idx = LINK_LEGEND[ch]
            if idx >= 15:
                raise ValueError(f"{spec.name}: forbidden C15 index {idx}")
            vals.append(idx)
        out.append(vals)
    return out


def split_into_two_tiles(spec: RollFrameSpec) -> tuple[list[list[int]], list[list[int]]]:
    """Losslessly partition full-scale frame into disjoint Tile 0 (front, CHR $00)
    and Tile 1 (back, CHR $02) 16x16 grids. Asserts 0 uncovered non-transparent pixels."""
    grid = _decode_grid(spec)
    gh, gw = len(grid), len(grid[0])
    x0, y0 = spec.t0_local
    x1, y1 = spec.t1_local

    t0 = [[0] * 16 for _ in range(16)]
    t1 = [[0] * 16 for _ in range(16)]
    uncovered = []

    for y in range(gh):
        for x in range(gw):
            v = grid[y][x]
            if v == 0:
                continue
            in0 = (x0 <= x < x0 + 16) and (y0 <= y < y0 + 16)
            in1 = (x1 <= x < x1 + 16) and (y1 <= y < y1 + 16)
            if in0:
                t0[y - y0][x - x0] = v
            elif in1:
                t1[y - y1][x - x1] = v
            else:
                uncovered.append((x, y, v))

    if uncovered:
        raise AssertionError(
            f"{spec.name}: {len(uncovered)} pixels outside Tile0+Tile1: {uncovered[:6]}"
        )
    return t0, t1


def _encode_tile_8x8(pixels: list[list[int]], ox: int, oy: int) -> bytes:
    """Encode an 8x8 tile at (ox, oy) in SNES 4BPP planar format (32 bytes)."""
    planes = bytearray(32)
    for y in range(8):
        b0 = b1 = b2 = b3 = 0
        row = pixels[oy + y]
        for x in range(8):
            c = row[ox + x]
            bit = 7 - x
            b0 |= ((c >> 0) & 1) << bit
            b1 |= ((c >> 1) & 1) << bit
            b2 |= ((c >> 2) & 1) << bit
            b3 |= ((c >> 3) & 1) << bit
        planes[y * 2] = b0
        planes[y * 2 + 1] = b1
        planes[16 + y * 2] = b2
        planes[16 + y * 2 + 1] = b3
    return bytes(planes)


def encode_two_tile_frame(spec: RollFrameSpec) -> bytes:
    """Encode a 2-tile full-scale frame as 256 bytes in VRAM-contiguous row-major order."""
    t0, t1 = split_into_two_tiles(spec)
    return (
        _encode_tile_8x8(t0, 0, 0)
        + _encode_tile_8x8(t0, 8, 0)
        + _encode_tile_8x8(t1, 0, 0)
        + _encode_tile_8x8(t1, 8, 0)
        + _encode_tile_8x8(t0, 0, 8)
        + _encode_tile_8x8(t0, 8, 8)
        + _encode_tile_8x8(t1, 0, 8)
        + _encode_tile_8x8(t1, 8, 8)
    )


def build_4bpp(*, use_builtin: bool = False) -> bytes:
    if not use_builtin:
        _gen_dir = str(Path(__file__).resolve().parent)
        if _gen_dir not in sys.path:
            sys.path.insert(0, _gen_dir)
        import sync_yaze_editable_art as _yaze_sync

        packed = _yaze_sync.try_pack_from_editable_png("tap_roll")
        if packed is not None:
            return packed
    out = bytearray()
    for spec in ALL_FRAMES:
        chunk = encode_two_tile_frame(spec)
        assert len(chunk) == BYTES_PER_FRAME
        out.extend(chunk)
    assert len(out) == TOTAL_BYTES
    return bytes(out)


def _decode_mc_standing_sprite(head_rc: tuple[int, int], body_rc: tuple[int, int]) -> list[list[int]]:
    canvas = [[0] * 24 for _ in range(24)]
    if not MC_LINK_SHEET.is_file():
        return canvas
    raw = MC_LINK_SHEET.read_bytes()

    def read_cell(r: int, c: int) -> list[list[int]]:
        cell = [[0] * 16 for _ in range(16)]
        for ty in range(2):
            for tx in range(2):
                tr = r * 2 + ty
                tc = c * 2 + tx
                off = (tr * 16 + tc) * 32
                for y in range(8):
                    b0 = raw[off + y * 2]
                    b1 = raw[off + y * 2 + 1]
                    b2 = raw[off + 16 + y * 2]
                    b3 = raw[off + 16 + y * 2 + 1]
                    for x in range(8):
                        bit = 7 - x
                        cell[ty * 8 + y][tx * 8 + x] = (
                            ((b0 >> bit) & 1)
                            | (((b1 >> bit) & 1) << 1)
                            | (((b2 >> bit) & 1) << 2)
                            | (((b3 >> bit) & 1) << 3)
                        )
        return cell

    body = read_cell(*body_rc)
    head = read_cell(*head_rc)
    for y in range(16):
        for x in range(16):
            if body[y][x] and y + 8 < 24:
                canvas[y + 8][4 + x] = body[y][x]
    for y in range(16):
        for x in range(16):
            if head[y][x]:
                canvas[y][4 + x] = head[y][x]
    return canvas


def _composite_two_oam_tiles(spec: RollFrameSpec, hflip: bool) -> list[list[int]]:
    t0, t1 = split_into_two_tiles(spec)
    dx0, dy0, dx1, dy1 = spec.oam_offsets
    if hflip:
        dx0 = -dx0
        dx1 = -dx1
    canvas = [[0] * 24 for _ in range(24)]
    for tile, dx, dy in ((t1, dx1, dy1), (t0, dx0, dy0)):
        for ty in range(16):
            for tx in range(16):
                sx = 15 - tx if hflip else tx
                v = tile[ty][sx]
                if v == 0:
                    continue
                cx = 4 + dx + tx
                cy = dy + ty
                if 0 <= cx < 24 and 0 <= cy < 24:
                    canvas[cy][cx] = v
    return canvas


def render_preview(out_png: Path, scale: int = 4) -> None:
    """Render a 4x zoomed preview showing Standing MC Link right beside all 7 full-scale
    2-tile roll frames across Down / Side (Left) / Side (Right H-flip) / Up in Green, Blue, Red Mail."""
    from PIL import Image, ImageDraw

    standing_down = _decode_mc_standing_sprite((0, 1), (1, 3))
    standing_side_r = _decode_mc_standing_sprite((0, 0), (1, 0))
    standing_side_l = [[row[23 - x] for x in range(24)] for row in standing_side_r]
    standing_up = _decode_mc_standing_sprite((0, 2), (2, 1))

    rows_spec = [
        ("Down",         standing_down,   DOWN_FRAMES, False),
        ("Side (Left)",  standing_side_l, SIDE_FRAMES, False),
        ("Side (Right)", standing_side_r, SIDE_FRAMES, True),
        ("Up",           standing_up,     UP_FRAMES,   False),
    ]
    mails = list(MAIL_PALETTES.items())

    cell = 24 * scale
    pad = 8
    label_w = 96
    col_gap = 24
    cols_per_mail = 8  # Standing + 7 roll frames
    mail_w = cols_per_mail * (cell + pad) - pad
    total_w = pad + label_w + len(mails) * mail_w + (len(mails) - 1) * col_gap + pad
    header_h = 48
    row_h = cell + 24
    total_h = header_h + len(rows_spec) * row_h + pad

    canvas = Image.new("RGBA", (total_w, total_h), (24, 28, 36, 255))
    draw = ImageDraw.Draw(canvas)
    draw.text(
        (pad, 6),
        f"Minish Cap Tap-to-Roll Full-Scale 2-Tile Ground Roll - {scale}x SP-7 Preview (Standing 1:1 vs 7 Roll Frames; 5,376 B / $1500)",
        fill=(245, 245, 245, 255),
    )

    col_labels = ["Standing", "0:Dive", "1:Tuck", "2:Roll90", "3:Invert", "4:Roll270", "5:Unroll", "6:Kneel"]
    mail_bgs = {
        "Green Mail": (48, 66, 52, 255),
        "Blue Mail":  (44, 56, 76, 255),
        "Red Mail":   (68, 48, 54, 255),
    }

    def blit_24(grid24: list[list[int]], pal: dict[int, tuple[int, int, int, int]], cx: int, ry: int) -> None:
        spr = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
        px = spr.load()
        for y in range(24):
            for x in range(24):
                px[x, y] = pal[grid24[y][x]]
        canvas.alpha_composite(spr.resize((cell, cell), Image.Resampling.NEAREST), (cx, ry))

    for mi, (mail_name, pal) in enumerate(mails):
        mx = pad + label_w + mi * (mail_w + col_gap)
        draw.text((mx, 26), mail_name, fill=(235, 240, 250, 255))

        for ri, (dir_label, stand_grid, flist, hflip) in enumerate(rows_spec):
            ry = header_h + ri * row_h
            if mi == 0:
                draw.text((pad, ry + cell // 2 - 6), dir_label, fill=(225, 232, 240, 255))

            cx0 = mx
            draw.rectangle(
                (cx0, ry, cx0 + cell - 1, ry + cell - 1),
                fill=mail_bgs[mail_name],
                outline=(210, 180, 90, 255),
            )
            gy = ry + 22 * scale
            draw.line((cx0 + 2, gy, cx0 + cell - 3, gy), fill=(120, 128, 138, 160))
            blit_24(stand_grid, pal, cx0, ry)
            if ri == len(rows_spec) - 1:
                draw.text((cx0 + 4, ry + cell + 4), col_labels[0], fill=(245, 220, 130, 255))

            for fi, spec in enumerate(flist):
                cx = mx + (fi + 1) * (cell + pad)
                draw.rectangle(
                    (cx, ry, cx + cell - 1, ry + cell - 1),
                    fill=mail_bgs[mail_name],
                    outline=(92, 104, 118, 255),
                )
                draw.line((cx + 2, gy, cx + cell - 3, gy), fill=(120, 128, 138, 160))
                comp = _composite_two_oam_tiles(spec, hflip=hflip)
                blit_24(comp, pal, cx, ry)
                if ri == len(rows_spec) - 1:
                    draw.text((cx + 4, ry + cell + 4), col_labels[fi + 1], fill=(205, 215, 225, 255))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_png)
    print(f"Wrote preview: {out_png} ({total_w}x{total_h}, scale={scale}x)")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT_4BPP, help="Output 4BPP path")
    ap.add_argument("--check", action="store_true", help="Verify output matches generator")
    ap.add_argument("--from-builtin", action="store_true", help="Build from built-in ASCII grids instead of Yaze editable PNG")
    ap.add_argument("--preview", type=Path, default=None, help="Write zoomed RGBA preview sheet PNG")
    ap.add_argument("--scale", type=int, default=4, help="Preview integer pixel scale (default 4)")
    args = ap.parse_args(argv)

    data = build_4bpp(use_builtin=args.from_builtin)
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
        print(f"OK: {args.out} matches generator ({len(data)} bytes = ${len(data):04X}, {FRAME_COUNT} x 2-tile frames)")
        return 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(data)
    print(f"Wrote {args.out} ({len(data)} bytes = ${len(data):04X}, {FRAME_COUNT} x 2-tile frames)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
