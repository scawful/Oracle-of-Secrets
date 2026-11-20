#!/usr/bin/env python3
"""Generate or verify the full-scale 2-OAM-tile 4BPP Minish Cap Roc's Feather flip art.

Output:
  Data/graphics/link/feather_flip.4bpp (3,840 bytes = $0F00 = 15 x 256 B poses)

Each 256-byte pose packs TWO 16x16 OAM blocks (Tile 0 = CHR $00, Tile 1 = CHR $02)
in SNES VRAM-contiguous row-major DMA order so NMI uploads the entire full-scale
pose in just TWO 128-byte bursts (256 B total):
  +$00..$3F (64 B): Tile 0 Top row (TL 32B + TR 32B) -> VRAM $4000..$401F (CHR $00/$01)
  +$40..$7F (64 B): Tile 1 Top row (TL 32B + TR 32B) -> VRAM $4020..$403F (CHR $02/$03)
  +$80..$BF (64 B): Tile 0 Bot row (BL 32B + BR 32B) -> VRAM $4100..$411F (CHR $10/$11)
  +$C0..$FF (64 B): Tile 1 Bot row (BL 32B + BR 32B) -> VRAM $4120..$413F (CHR $12/$13)

Both slots ($4000/$4100 Link Head and $4020/$4120 Link Body) are exclusively owned
by Link and automatically restored by vanilla NMI ($008A0C) on landing — zero
restore DMA and zero impact on protected dropable VRAM tiles.

Frame table (3 directions x 5 full-scale 1:1 Minish Cap Link frames; Side faces
Left and mirrors across Link's centerline x=+8 via OAM H-flip $40 and negated dx
when jumping Right; ground shadow omitted because ALTTP LinkOAM_DrawShadow draws
Link's airborne shadow separately):
  Down (0..4):
    0 (+$000): down0_tuck    - Full-scale 16x22 launch / landing crouch
    1 (+$100): down1_pitch   - Full-scale 18x19 forward pitch into somersault
    2 (+$200): down2_dive    - Full-scale 18x18 90 deg tucked forward dive
    3 (+$300): down3_invert  - Full-scale 18x20 180 deg inverted apex
    4 (+$400): down4_unroll  - Full-scale 16x19 270 deg boots-up unroll
  Side Left (5..9; H-flipped around Link center for Right):
    5 (+$500): side0_tuck    - Full-scale 18x21 side launch / landing crouch
    6 (+$600): side1_pitch   - Full-scale 17x18 side forward pitch
    7 (+$700): side2_dive    - Full-scale 20x17 90 deg curled side spin ball
    8 (+$800): side3_invert  - Full-scale 19x18 180 deg inverted side roll
    9 (+$900): side4_unroll  - Full-scale 16x19 270 deg side unroll
  Up (10..14):
   10 (+$A00): up0_tuck      - Full-scale 18x20 back launch / landing crouch
   11 (+$B00): up1_pitch     - Full-scale 18x20 pitching forward away
   12 (+$C00): up2_dive      - Full-scale 16x19 90 deg head-first dive away
   13 (+$D00): up3_invert    - Full-scale 18x18 180 deg inverted peeking back
   14 (+$E00): up4_unroll    - Full-scale 18x19 270 deg boots-up back unroll

Palette invariant:
  Authored strictly in ALTTP / Oracle Link SP-7 Mail palette indices (0..14;
  index 15 unused). Tunic/cap shades use indices 9..12 so Green Mail, Blue Mail,
  and Red Mail tint automatically through Palettes_Load_LinkArmorAndGloves.

Usage:
  python3 Scripts/Generate/build_feather_flip_art.py [--check] [--preview OUT.png] [--scale N]
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT_4BPP = ROOT / "Data/graphics/link/feather_flip.4bpp"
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


@dataclass(frozen=True)
class FlipFrameSpec:
    name: str
    rows: list[str]
    # Anchor of full sprite (0, 0) relative to standing Link origin (LinkSX, LinkSY - AirZ)
    anchor_x: int
    anchor_y: int
    # Local top-left (x, y) of Tile 0 (CHR $00) and Tile 1 (CHR $02) within `rows`
    t0_local: tuple[int, int]
    t1_local: tuple[int, int]

    @property
    def oam_offsets(self) -> tuple[int, int, int, int]:
        """Signed OAM offsets (dx0, dy0, dx1, dy1) relative to (LinkSX, LinkSY - AirZ)."""
        return (
            self.anchor_x + self.t0_local[0],
            self.anchor_y + self.t0_local[1],
            self.anchor_x + self.t1_local[0],
            self.anchor_y + self.t1_local[1],
        )


# =========================================================================
# DOWN FRAMES (0..4): True 1:1 Minish Cap Link Scale (Devis0r ref)
# Standing MC Link Down is 16x21 (y=1..21).
# =========================================================================

# Frame 0 (D0): Full-scale 16x22 Launch / Landing Crouch (matches 16x21 MC Link 1:1!)
DOWN_0_TUCK = [
    "......kggk......",
    "....kdGGGGdk....",
    "...kgGGGGGGgk...",
    "..kgtyyyyyytgk..",
    "..ktyyyyyyyytk..",
    "btbsyyyyyytyybtb",
    "bfsyysyyystsytfb",
    "ktsytyyyytstttsk",
    "kbbtyyyystfstybk",
    ".kybsyystbfsbyk.",
    ".kytbssbbsbktyk.",
    ".ksbwubsfbuwbsk.",
    "..kbfuwffwufbk..",
    "kkLLtfffffftLLkk",
    "kfLLbbssssbbLLfk",
    "kffLkdggggdkLffk",
    "kkkdgbbyybbgdkkk",
    "..kgGGgyygGGgk..",
    "...kkgGGGGgkk...",
    "..krbkkkkkkbrk..",
    "..krrbk..kbrrk..",
    "...kkk....kkk...",
]

# Frame 1 (D1): Full-scale 18x19 Forward Pitch into Somersault (exact Devis0r D2/D3!)
DOWN_1_PITCH = [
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

# Frame 2 (D2): Full-scale 18x18 90 deg Tucked Forward Dive Ball (exact Devis0r D4!)
DOWN_2_DIVE = [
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

# Frame 3 (D3): Full-scale 18x20 180 deg Inverted Somersault Apex (exact Devis0r D5!)
DOWN_3_INVERT = [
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

# Frame 4 (D4): Full-scale 16x19 270 deg Boots-Up Unroll (exact Devis0r D6/D7!)
DOWN_4_UNROLL = [
    "....kkkookkk....",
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

# =========================================================================
# SIDE FRAMES (5..9): True 1:1 Scale Facing LEFT ($2F=$04); H-flipped for RIGHT ($06)
# Standing MC Link Side is 16x23 (y=1..23).
# =========================================================================

# Frame 5 (S0): Full-scale 18x21 Side Launch / Landing Crouch (Devis0r S1/S8, 1px tail tuck)
SIDE_0_TUCK = [
    "....tbgGGGg.......",
    "..tsyyGGGGGGg.....",
    ".tyyyssGGGGGGgd...",
    "tyystyyGGGGGgggd..",
    "bysbsyyyGGGggggd..",
    ".bbsstyyggggggggd.",
    "..ksfsyytggggggggk",
    "..kbkfytbdgddddggk",
    ".ksuwftsbsffdkkdgk",
    ".ksuwfbykfftkk.kdk",
    "..ksffbykstkk...k.",
    "...kssbykkk.......",
    "....kbsbgdk.......",
    "...kgkLLkgk.......",
    "..kykLLLkgkk......",
    "..kkffLkkbgGk.....",
    "..kksfkgGGGgk.....",
    "..kGkkgGGGgk......",
    "...kggGGgkk.......",
    "...krrbbk.........",
    "....kkkk..........",
]

# Frame 6 (S1): Full-scale 17x18 Side Forward Pitch into CCW Roll (exact Devis0r S2/S3!)
SIDE_1_PITCH = [
    ".....gGGGGGgd....",
    "...gGGGGGGGGGgd..",
    "..gGGGGGGggggggk.",
    "..GGGGGGggkkkkkgk",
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

# Frame 7 (S2): Full-scale 20x17 90 deg Curled Side Spin Ball (exact Devis0r S4!)
SIDE_2_DIVE = [
    "......ggg...........",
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

# Frame 8 (S3): Full-scale 19x18 180 deg Inverted Side Roll Apex (exact Devis0r S5!)
SIDE_3_INVERT = [
    "........gGGGbgk....",
    ".......gGGGGbGGk...",
    "......gGGGGgbGGsk..",
    "......dGGGgbgGgsbk.",
    "..d...dggdkbggkbbk.",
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

# Frame 9 (S4): Full-scale 16x19 270 deg Side Unroll Coming Upright (exact Devis0r S6/S7!)
SIDE_4_UNROLL = [
    "...gbbtttt......",
    "..gGtffffsk.....",
    ".gGGsffffsrk....",
    ".bGGGbrrrrbk....",
    "gGbGGddkkkkokk..",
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

# =========================================================================
# UP FRAMES (10..14): True 1:1 Minish Cap Link Scale (exact Devis0r U1/U2/U4/U5/U6!)
# Standing MC Link Up is 16x21 (y=1..21).
# =========================================================================

# Frame 10 (U0): Full-scale 18x20 Back Launch / Landing Crouch (exact Devis0r U1/U8!)
UP_0_TUCK = [
    ".......kttttb.....",
    "......kGGGGGytb...",
    ".....kGGGGGGGytb..",
    "....kGGGGGGGGgob..",
    "...kgGGGGGGGGgk...",
    "...kggGGGGGGggk...",
    ".tsdggGGGGGGggdst.",
    "bffdgggGGGGgggdffb",
    ".btdgkgGGGGgkgdtb.",
    "..bbdkggGGggkdbb..",
    "..kybkdggggdkbyk..",
    "..kktykdggdkytkk..",
    ".kfLkkkkggkkkkLfk.",
    ".ksLLdgkddkgdLLsk.",
    "..kkkbgdkkdgbkkk..",
    "...kGGbbbbbbGGk...",
    "...kgGGGGGGGGgk...",
    "...kbkgGGGGgkbk...",
    "....krrrkkrrrk....",
    ".....kkk..kkk.....",
]

# Frame 11 (U1): Full-scale 18x20 Forward Pitch Away (exact Devis0r U2/U3!)
UP_1_PITCH = [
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

# Frame 12 (U2): Full-scale 16x19 90 deg Diving Away Head-First (exact Devis0r U4!)
UP_2_DIVE = [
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

# Frame 13 (U3): Full-scale 18x18 180 deg Inverted Peeking Back (exact Devis0r U5!)
UP_3_INVERT = [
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

# Frame 14 (U4): Full-scale 18x19 270 deg Boots-Up Back Unroll (exact Devis0r U6/U7!)
UP_4_UNROLL = [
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

DOWN_FRAMES: list[FlipFrameSpec] = [
    FlipFrameSpec("down0_tuck",   DOWN_0_TUCK,    0, 0, (0, 0), (0, 6)),
    FlipFrameSpec("down1_pitch",  DOWN_1_PITCH,  -1, 2, (0, 0), (2, 3)),
    FlipFrameSpec("down2_dive",   DOWN_2_DIVE,   -1, 2, (0, 0), (2, 2)),
    FlipFrameSpec("down3_invert", DOWN_3_INVERT, -1, 1, (0, 0), (2, 4)),
    FlipFrameSpec("down4_unroll", DOWN_4_UNROLL,  0, 2, (0, 0), (0, 3)),
]

SIDE_FRAMES: list[FlipFrameSpec] = [
    FlipFrameSpec("side0_tuck",   SIDE_0_TUCK,   -1, 1, (0, 0), (2, 5)),
    FlipFrameSpec("side1_pitch",  SIDE_1_PITCH,  -1, 2, (0, 0), (1, 2)),
    FlipFrameSpec("side2_dive",   SIDE_2_DIVE,   -2, 2, (0, 0), (4, 1)),
    FlipFrameSpec("side3_invert", SIDE_3_INVERT, -2, 2, (0, 0), (3, 2)),
    FlipFrameSpec("side4_unroll", SIDE_4_UNROLL,  0, 2, (0, 0), (0, 3)),
]

UP_FRAMES: list[FlipFrameSpec] = [
    FlipFrameSpec("up0_tuck",   UP_0_TUCK,   -1, 2, (0, 0), (2, 4)),
    FlipFrameSpec("up1_pitch",  UP_1_PITCH,  -1, 1, (0, 0), (2, 4)),
    FlipFrameSpec("up2_dive",   UP_2_DIVE,    0, 2, (0, 0), (0, 3)),
    FlipFrameSpec("up3_invert", UP_3_INVERT, -1, 2, (0, 0), (2, 2)),
    FlipFrameSpec("up4_unroll", UP_4_UNROLL, -1, 2, (0, 0), (2, 3)),
]

FRAMES: list[FlipFrameSpec] = DOWN_FRAMES + SIDE_FRAMES + UP_FRAMES
FRAME_COUNT = len(FRAMES)
BYTES_PER_FRAME = 256  # 2 x 16x16 blocks (Tile 0 CHR $00 + Tile 1 CHR $02)
EXPECTED_SIZE = FRAME_COUNT * BYTES_PER_FRAME  # 15 * 256 = 3840 bytes ($0F00)


def parse_full_grid(spec: FlipFrameSpec) -> list[list[int]]:
    h = len(spec.rows)
    w = len(spec.rows[0])
    out: list[list[int]] = []
    for r, line in enumerate(spec.rows):
        if len(line) != w:
            raise ValueError(f"{spec.name} row {r}: expected width {w}, got {len(line)}")
        vals: list[int] = []
        for c, ch in enumerate(line):
            if ch not in LINK_LEGEND:
                raise ValueError(f"{spec.name} ({r},{c}): unexpected char {ch!r}")
            idx = LINK_LEGEND[ch]
            assert 0 <= idx <= 14, f"{spec.name}: index {idx} must stay within SP-7 0..14 (no C15)"
            vals.append(idx)
        out.append(vals)
    return out


def split_into_two_tiles(spec: FlipFrameSpec) -> tuple[list[list[int]], list[list[int]]]:
    """Losslessly partition full-scale sprite into disjoint Tile 0 (16x16) and Tile 1 (16x16).

    Tile 0 owns every pixel within its 16x16 box; Tile 1 owns all remaining opaque pixels
    outside Tile 0's box (overlap cleared to 0 in Tile 1 for clean OAM layering & H-flip).
    Asserts 0 uncovered pixels so the full-scale sprite is preserved 100% verbatim.
    """
    grid = parse_full_grid(spec)
    h, w = len(grid), len(grid[0])
    x0, y0 = spec.t0_local
    x1, y1 = spec.t1_local

    t0 = [[0] * 16 for _ in range(16)]
    t1 = [[0] * 16 for _ in range(16)]

    for y in range(h):
        for x in range(w):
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
                raise ValueError(
                    f"{spec.name}: pixel ({x},{y}) val={v} uncovered by Tile0({x0},{y0}) & Tile1({x1},{y1})"
                )
    return t0, t1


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


def encode_pair_vram_contiguous(t0: list[list[int]], t1: list[list[int]]) -> bytes:
    """Encode Tile 0 (CHR $00) + Tile 1 (CHR $02) in 2-burst VRAM-contiguous order (256 B):
      +$00..$7F (128 B): Tile0 Top (TL,TR) + Tile1 Top (TL,TR) -> VRAM $4000..$403F
      +$80..$FF (128 B): Tile0 Bot (BL,BR) + Tile1 Bot (BL,BR) -> VRAM $4100..$413F
    """
    return (
        encode_tile_4bpp(t0, 0, 0)
        + encode_tile_4bpp(t0, 8, 0)
        + encode_tile_4bpp(t1, 0, 0)
        + encode_tile_4bpp(t1, 8, 0)
        + encode_tile_4bpp(t0, 0, 8)
        + encode_tile_4bpp(t0, 8, 8)
        + encode_tile_4bpp(t1, 0, 8)
        + encode_tile_4bpp(t1, 8, 8)
    )


def build_4bpp(*, use_builtin: bool = False) -> bytes:
    if not use_builtin:
        _gen_dir = str(Path(__file__).resolve().parent)
        if _gen_dir not in sys.path:
            sys.path.insert(0, _gen_dir)
        import sync_yaze_editable_art as _yaze_sync

        packed = _yaze_sync.try_pack_from_editable_png("feather_flip")
        if packed is not None:
            return packed
    out = bytearray()
    for spec in FRAMES:
        t0, t1 = split_into_two_tiles(spec)
        out += encode_pair_vram_contiguous(t0, t1)
    assert len(out) == EXPECTED_SIZE, f"Expected {EXPECTED_SIZE} bytes, got {len(out)}"
    return bytes(out)


def _decode_mc_standing_sprite(head_rc: tuple[int, int], body_rc: tuple[int, int]) -> list[list[int]]:
    """Decode standing 16-bit MC Link from mc_link_sheet.4bpp into a 24x24 box (Link origin at x=4, y=0)."""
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
    # Vanilla ALTTP Link draws Body at (LinkSX, LinkSY + 8), Head in front at (LinkSX, LinkSY + 0)
    for y in range(16):
        for x in range(16):
            if body[y][x] and y + 8 < 24:
                canvas[y + 8][4 + x] = body[y][x]
    for y in range(16):
        for x in range(16):
            if head[y][x]:
                canvas[y][4 + x] = head[y][x]
    return canvas


def _composite_two_oam_tiles(spec: FlipFrameSpec, hflip: bool) -> list[list[int]]:
    """Simulate exact SNES OAM compositing of Tile 0 (front) + Tile 1 (back) on a 24x24 box
    with standing Link origin at (x=4, y=0) and centerline at x=12 (LinkSX + 8)."""
    t0, t1 = split_into_two_tiles(spec)
    dx0, dy0, dx1, dy1 = spec.oam_offsets
    if hflip:
        dx0 = -dx0
        dx1 = -dx1
    canvas = [[0] * 24 for _ in range(24)]
    # Draw Tile 1 first (higher OAM slot = behind), then Tile 0 on top (lower OAM slot = in front)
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
    """Render a 4x zoomed preview showing Standing MC Link right beside all 5 full-scale
    2-tile somersault frames across Down / Side (Left) / Side (Right H-flip) / Up
    in Green, Blue, and Red Mail."""
    from PIL import Image, ImageDraw

    standing_down = _decode_mc_standing_sprite((0, 1), (1, 3))
    standing_side_r = _decode_mc_standing_sprite((0, 0), (1, 0))
    # Mirror Side Right standing MC Link to match Side Left direction
    standing_side_l = [[row[23 - x] for x in range(24)] for row in standing_side_r]
    standing_up = _decode_mc_standing_sprite((0, 2), (2, 1))

    rows_spec = [
        ("Down",          standing_down,   DOWN_FRAMES, False),
        ("Side (Left)",   standing_side_l, SIDE_FRAMES, False),
        ("Side (Right)",  standing_side_r, SIDE_FRAMES, True),
        ("Up",            standing_up,     UP_FRAMES,   False),
    ]
    mails = list(MAIL_PALETTES.items())

    cell = 24 * scale  # 96x96 per frame at 4x scale
    pad = 8
    label_w = 96
    col_gap = 24
    cols_per_mail = 6  # Standing + 5 flip frames
    mail_w = cols_per_mail * (cell + pad) - pad
    total_w = pad + label_w + len(mails) * mail_w + (len(mails) - 1) * col_gap + pad
    header_h = 48
    row_h = cell + 24
    total_h = header_h + len(rows_spec) * row_h + pad

    canvas = Image.new("RGBA", (total_w, total_h), (24, 28, 36, 255))
    draw = ImageDraw.Draw(canvas)
    draw.text(
        (pad, 6),
        f"Minish Cap Roc's Feather V2 Full-Scale 2-Tile Somersault - {scale}x SP-7 Preview (Standing 1:1 vs 5 Flip Frames; 3,840 B / $0F00)",
        fill=(245, 245, 245, 255),
    )

    col_labels = ["Standing", "0:Tuck", "1:Pitch", "2:Dive", "3:Invert", "4:Unroll"]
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

            # Col 0: Standing 16-bit MC Link reference (golden outline to distinguish reference)
            cx0 = mx
            draw.rectangle(
                (cx0, ry, cx0 + cell - 1, ry + cell - 1),
                fill=mail_bgs[mail_name],
                outline=(210, 180, 90, 255),
            )
            # Subtle ground baseline at y=22 for 1:1 height verification
            gy = ry + 22 * scale
            draw.line((cx0 + 2, gy, cx0 + cell - 3, gy), fill=(120, 128, 138, 160))
            blit_24(stand_grid, pal, cx0, ry)
            if ri == len(rows_spec) - 1:
                draw.text((cx0 + 4, ry + cell + 4), col_labels[0], fill=(245, 220, 130, 255))

            # Cols 1..5: Full-scale 2-OAM-tile somersault frames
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
