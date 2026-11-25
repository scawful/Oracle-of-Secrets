#!/usr/bin/env python3
"""Generate or verify Roc's Cape glide 4BPP sheets, billowing mantle 4BPP, and 2BPP icon.

Outputs:
  Data/graphics/link/cape_glide_mc.4bpp  (3,840 B = 15 x 256 B Link poses)
  Data/graphics/link/cape_glide_fd.4bpp  (3,840 B = 15 x 256 B Fierce Deity poses)
  Data/graphics/link/cape_glide_gbc.4bpp (3,840 B = 15 x 256 B GBC Link poses)
  Data/graphics/link/cape_mantle.4bpp    (  768 B =  6 x 128 B Region-B cape mantle, CHR $07)
  Data/graphics/items/rocs_cape.2bpp     (   64 B =  4 x 8x8 2BPP TL/TR/BL/BR icon)

Each 256-byte Link pose matches FeatherFlip / TapRoll VRAM-contiguous 2-burst DMA:
  +$00..$7F (128 B): Tile 0 Top (TL 32B, TR 32B) + Tile 1 Top (TL 32B, TR 32B) -> $4000..$403F
  +$80..$FF (128 B): Tile 0 Bot (BL 32B, BR 32B) + Tile 1 Bot (BL 32B, BR 32B) -> $4100..$413F

Each 128-byte cape_mantle.4bpp frame matches Region-B CHR $07 split-row DMA:
  +$00..$3F ( 64 B): Top row (TL 32B + TR 32B) -> VRAM $4070..$408F
  +$40..$7F ( 64 B): Bot row (BL 32B + BR 32B) -> VRAM $4170..$418F
  Frames 0..2: Side streaming crimson/gold cape (facing Left -> flows Right at dx=+8;
               H-flipped at dx=-8 for Right).
  Frames 3..5: Symmetric spread crimson wing half (x=15 tucked behind center torso;
               Down/Up twin pair at dx=-8 normal, dx=+8 H-flipped).

Art provenance:
  - MC Link poses (MC_SIDE / MC_DOWN / MC_UP) adapt the authentic 1:1 Minish Cap
    Link head/cap/face/tunic proportions from `build_feather_flip_art.py` (`DOWN_0_TUCK`,
    `SIDE_0_TUCK`, `UP_0_TUCK`, sourced from Devis0r's `mc_jumping_link.png`).
  - Fierce Deity poses derive 1:1 from MC Link poses following `build_mc_fierce_deity.py`:
    blue eyes -> glowing white, boot rows -> gunmetal boots (preserving crimson cape!),
    plus crimson/cobalt cheek warpaint on clear face-visible frames.
  - GBC Link poses (`cape_glide_gbc.4bpp`) adapt Capcom's exact 16x16 Oracle of Seasons
    `Glide` sprites (Down, Up, Side Left) with the cape tinted crimson/gold in `GameboyLinkPalette`.

Usage:
  python3 Scripts/Generate/build_rocs_cape_art.py [--check] [--preview OUT.png]
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT_MC = ROOT / "Data/graphics/link/cape_glide_mc.4bpp"
OUT_FD = ROOT / "Data/graphics/link/cape_glide_fd.4bpp"
OUT_GBC = ROOT / "Data/graphics/link/cape_glide_gbc.4bpp"
OUT_MANTLE = ROOT / "Data/graphics/link/cape_mantle.4bpp"
OUT_ICON = ROOT / "Data/graphics/items/rocs_cape.2bpp"

FRAME_COUNT = 15
BYTES_PER_FRAME = 256
MANTLE_FRAMES = 6
BYTES_PER_MANTLE = 128
EXPECTED_4BPP_SIZE = FRAME_COUNT * BYTES_PER_FRAME
EXPECTED_MANTLE_SIZE = MANTLE_FRAMES * BYTES_PER_MANTLE
EXPECTED_2BPP_SIZE = 64

# Link SP-7 Mail palette indices ($1BD308): exact match to build_feather_flip_art.py
MC_LEGEND: dict[str, int] = {
    ".": 0,   # transparent
    "w": 1,   # #FFFFFF white eye highlight & Minish Cap cape collar/drape
    "y": 2,   # #E6E600 / #F6DE41 bright blonde hair / cape clasp gold
    "s": 3,   # #D5B48B mid skin / ear shade
    "f": 4,   # #FFE6BD light skin highlight
    "k": 5,   # #292929 ALTTP charcoal outline
    "o": 6,   # #DEAC52 warm gold hair / cape clasp & trim
    "r": 7,   # #C51820 Minish Cap crimson boots (Mail-invariant; converted to gunmetal on FD)
    "u": 8,   # #3152FF bright blue eyes
    "d": 9,   # Mail tunic darkest crease
    "L": 10,  # Mail tunic bright highlight
    "g": 11,  # Mail tunic mid-dark shade
    "G": 12,  # Mail tunic primary fill
    "t": 13,  # #A47B41 / #E69452 tan leather / belt / brown
    "b": 14,  # #8B5A29 dark brown belt / deep fold shadow
}

# Region-B Cape Mantle SP-2 High-Half Palette ($1BD236 LW / $1BD2AE DW, OAM attr $04):
# Uses strictly indices 0 (transparent) and {9, 11, 12, 13, 14, 15} — ZERO indices 1..8!
# Guarantees 100% Light World / Dark World / Dungeon / Red Mail palette invariance.
MANTLE_ALLOWED_INDICES: frozenset[int] = frozenset({9, 11, 12, 13, 14, 15})
MANTLE_SP2_LEGEND: dict[str, int] = {
    ".": 0,   # transparent
    "w": 9,   # #FFFFFF crisp white upper cloak
    "b": 11,  # #526BAD cobalt blue lower wing / deep shadow
    "l": 12,  # #94ADEF sky blue mid wing / wind fold
    "k": 13,  # #292929 ALTTP charcoal outline
    "y": 14,  # #FFB552 gold clasp / shoulder trim
    "o": 15,  # #BD6329 dark gold clasp shade
}

# GameboyLinkPalette (Masks/gbc_form.asm:27)
GBC_LEGEND: dict[str, int] = {
    ".": 0,   # transparent
    "w": 1,   # $7FFF white (Roc's Cape main cloak)
    "y": 2,   # $237E gold clasp / trim
    "k": 5,   # $14A5 GBC charcoal outline & eyes
    "o": 6,   # $01FF gold-orange trim / fold shade
    "r": 7,   # $1078 crimson accent
    "f": 8,   # $46FF GBC peach skin / hair / boots
    "G": 9,   # $22A2 GBC tunic green (recolors with Mail)
    "L": 10,  # $3B68 bright GBC green
    "d": 11,  # $0A4A dark GBC green
    "b": 14,  # $1571 deep brown / dark fold shadow
}


@dataclass(frozen=True)
class CapeFrameSpec:
    name: str
    rows: list[str]
    anchor_x: int
    anchor_y: int
    t0_local: tuple[int, int]
    t1_local: tuple[int, int]

    @property
    def oam_offsets(self) -> tuple[int, int, int, int]:
        return (
            self.anchor_x + self.t0_local[0],
            self.anchor_y + self.t0_local[1],
            self.anchor_x + self.t1_local[0],
            self.anchor_y + self.t1_local[1],
        )


# =========================================================================
# 1. MINISH CAP LINK GLIDE POSES (0..14) — Authentic 1:1 Devis0r Head/Cap/Body
#    Must match RocsCape_Tile0X/Y & RocsCape_Tile1X/Y in Items/rocs_cape.asm!
#      Side (0..4): anchor=(-1, +1), t0=(0,0), t1=(2,5) -> T0(-1,+1), T1(+1,+6)
#      Down (5..9): anchor=( 0,  0), t0=(0,0), t1=(0,6) -> T0( 0, 0), T1( 0,+6)
#      Up (10..14): anchor=(-1, +2), t0=(0,0), t1=(2,4) -> T0(-1,+2), T1(+1,+6)
# =========================================================================

# Side Base (18w x 21h): preserves SIDE_0_TUCK head/cap/eyes/ear verbatim in rows 0..11,
# tucks Minish Cap white shoulder collar + gold clasp behind neck/shoulder into SIDE_MANTLE,
# raises front hand forward onto cape strap, and keeps crimson boots on rows 19..20 untouched!
MC_SIDE_BASE = [
    "....tbgGGGg.......",  # 00
    "..tsyyGGGGGGg.....",  # 01
    ".tyyyssGGGGGGgd...",  # 02
    "tyystyyGGGGGgggd..",  # 03
    "bysbsyyyGGGggggd..",  # 04
    ".bbsstyyggggggggd.",  # 05
    "..ksfsyytggggggggk",  # 06
    "..kbkfytbdgddddggk",  # 07
    ".ksuwftsbsffdkkdgk",  # 08
    ".ksuwfbykfftkk.kdk",  # 09
    "..ksffbykstkk...k.",  # 10
    "...kssbykywk......",  # 11 <- gold clasp (y) & white cape collar (w)
    "....kbsbgkwwk.....",  # 12
    "..kgkLLkgkwwk.....",  # 13 <- arms forward + white cape shoulder join
    ".kffkLLLkgbwk.....",  # 14
    "..kkfLkkbgGwk.....",  # 15
    "....kskgGGGGk.....",  # 16
    "....kGkgGGggk.....",  # 17
    "....kggggbkk......",  # 18
    ".....krrkrrk......",  # 19 <- tucked midair boots (crimson MC / gunmetal FD)
    ".....kkkkkkk......",  # 20
]

MC_SIDE_0_UNFURL = MC_SIDE_BASE
MC_SIDE_1_CRUISE_A = [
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
    "...kssbykyowk.....",
    "....kbsbgkwwk.....",
    ".kffkLLkgkwwk.....",
    "..kkfLLLkgbwk.....",
    "....kLkkbgGwk.....",
    "....kskgGGGGk.....",
    "....kGkggGggk.....",
    ".....kgggbkk......",
    ".....krrk.krrk....",
    ".....kkkk.kkkk....",
]
MC_SIDE_2_CRUISE_B = [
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
    "...kssbykywk......",
    "....kbsbgkwwk.....",
    "..kffLLkgkwwk.....",
    "...kkLLLkgbowk....",
    "....kLkkbgGGwwk...",
    "....kskgGGGGkk....",
    "....kGkgGGGkk.....",
    ".....kggbbk.......",
    "......krrkkrrk....",
    "......kkkkkkkk....",
]
MC_SIDE_3_CRUISE_C = MC_SIDE_1_CRUISE_A
MC_SIDE_4_TAPER = [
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
    "...kssbykywk......",
    "....kbsbgkwwk.....",
    "...kgkLLkgbwk.....",
    "..kykLLLkgkkk.....",
    "..kkffLkkbgGk.....",
    "..kksfkgGGGgk.....",
    "..kGkkgGGGgk......",
    "...kggGGgkk.......",
    "...krrbbk.........",
    "....kkkk..........",
]

# Down Base (16w x 22h): preserves DOWN_0_TUCK authentic MC Link head/face/eyes verbatim
# in rows 0..12, adds gold shoulder clasps (yo) + white cape tuck behind raised sleeves,
# and keeps crimson boots on rows 19..20 untouched!
MC_DOWN_0_UNFURL = [
    "......kggk......",  # 00
    "....kdGGGGdk....",  # 01
    "...kgGGGGGGgk...",  # 02
    "..kgtyyyyyytgk..",  # 03
    "..ktyyyyyyyytk..",  # 04
    "btbsyyyyyytyybtb",  # 05
    "bfsyysyyystsytfb",  # 06
    "ktsytyyyytstttsk",  # 07
    "kbbtyyyystfstybk",  # 08
    ".kybsyystbfsbyk.",  # 09
    ".kytbssbbsbktyk.",  # 10
    ".ksbwubsfbuwbsk.",  # 11
    ".kkbfuwffwufbkk.",  # 12
    "kfLLyffffffyLLfk",  # 13
    "kffLwbbssbbwLffk",  # 14
    ".kkkwdggggdwkkk.",  # 15
    "..kwdgbyybgdwk..",  # 16
    "..kgGGgyygGGgk..",  # 17
    "...kkgGGGGgkk...",  # 18
    "..krbkkkkkkbrk..",  # 19
    "..krrbk..kbrrk..",  # 20
    "...kkk....kkk...",  # 21
]

MC_DOWN_1_CRUISE_A = list(MC_DOWN_0_UNFURL)
MC_DOWN_1_CRUISE_A[15] = ".kkkwwggggdwwkk."
MC_DOWN_1_CRUISE_A[16] = ".kwwdgbyybgdwwk."
MC_DOWN_1_CRUISE_A[19] = "..krkkkkkkkkrrk."
MC_DOWN_1_CRUISE_A[20] = "..krrk....krrk.."

MC_DOWN_2_CRUISE_B = list(MC_DOWN_0_UNFURL)
MC_DOWN_2_CRUISE_B[13] = "kffLyffffffyLffk"
MC_DOWN_2_CRUISE_B[14] = ".kffwoosssoowffk"
MC_DOWN_2_CRUISE_B[15] = "..kwwdggggwwdk.."
MC_DOWN_2_CRUISE_B[16] = ".kwwdgbyybgdwwk."
MC_DOWN_2_CRUISE_B[19] = "...krbkkkkbrk..."
MC_DOWN_2_CRUISE_B[20] = "...krrk..krrk..."
MC_DOWN_2_CRUISE_B[21] = "...kkkk..kkkk..."

MC_DOWN_3_CRUISE_C = MC_DOWN_1_CRUISE_A
MC_DOWN_4_TAPER = [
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

# Up Base (18w x 20h): preserves UP_0_TUCK authentic MC Link green pointed cap + ears
# verbatim in rows 0..10, drapes white/gold Roc's Cape cleanly over shoulders & back
# across rows 11..17 joining Region-B WING_MANTLE, with red boots on row 18 intact!
MC_UP_0_UNFURL = [
    ".......kttttb.....",  # 00
    "......kGGGGGytb...",  # 01
    ".....kGGGGGGGytb..",  # 02
    "....kGGGGGGGGgob..",  # 03
    "...kgGGGGGGGGgk...",  # 04
    "...kggGGGGGGggk...",  # 05
    ".tsdggGGGGGGggdst.",  # 06
    "bffdgggGGGGgggdffb",  # 07
    ".btdgkgGGGGgkgdtb.",  # 08
    "..bbdkggGGggkdbb..",  # 09
    "..kybkdggggdkbyk..",  # 10
    "..kktykwwwwkytkk..",  # 11 <- white cape shoulders behind nape
    ".kfLkywwwwwwykLfk.",  # 12 <- gold clasps + outstretched sleeves
    ".ksLLkwwwwwwkLLsk.",  # 13
    "..kkkwowwwwowkdk..",  # 14 <- clean white cloak + warm gold fold shadows across back
    "...kwwowwwwowwk...",  # 15
    "...kwowwwwwowwk...",  # 16
    "...kowwwwwwwwok...",  # 17
    "....krrrkkrrrk....",  # 18 <- boots kept crimson (gunmetal on FD)
    ".....kkk..kkk.....",  # 19
]

MC_UP_1_CRUISE_A = list(MC_UP_0_UNFURL)
MC_UP_1_CRUISE_A[14] = "..kkkoowwwwoookk.."
MC_UP_1_CRUISE_A[15] = "..kwwowwwwwowwwk.."
MC_UP_1_CRUISE_A[16] = "..kwwoowwwwoowwk.."
MC_UP_1_CRUISE_A[17] = "...kowwwwwwwwok..."

MC_UP_2_CRUISE_B = list(MC_UP_0_UNFURL)
MC_UP_2_CRUISE_B[13] = ".kfLLkwwwwwwkLLfk."
MC_UP_2_CRUISE_B[14] = ".ksskwowwwwowkssk."
MC_UP_2_CRUISE_B[15] = "..kwwowwwwwowwwk.."
MC_UP_2_CRUISE_B[16] = "..kwwoowwwwoowwk.."
MC_UP_2_CRUISE_B[17] = "...kkkwwwwwwkkk..."
MC_UP_2_CRUISE_B[18] = "....krrk..krrk...."

MC_UP_3_CRUISE_C = MC_UP_1_CRUISE_A
MC_UP_4_TAPER = [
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
    "..kktykwwwwkytkk..",
    ".kfLkkkkwwkkkkLfk.",
    ".ksLLdkwwwwkdLLsk.",
    "..kkkbkwwwwkbkkk..",
    "...kGGowwwwoGGk...",
    "...kgGwwwwwwGgk...",
    "...kbkggggggkbk...",
    "....krrrkkrrrk....",
    ".....kkk..kkk.....",
]

MC_SPECS: list[CapeFrameSpec] = [
    CapeFrameSpec("mc_side0_unfurl",  MC_SIDE_0_UNFURL,   -1, 1, (0, 0), (2, 5)),
    CapeFrameSpec("mc_side1_cruiseA", MC_SIDE_1_CRUISE_A, -1, 1, (0, 0), (2, 5)),
    CapeFrameSpec("mc_side2_cruiseB", MC_SIDE_2_CRUISE_B, -1, 1, (0, 0), (2, 5)),
    CapeFrameSpec("mc_side3_cruiseC", MC_SIDE_3_CRUISE_C, -1, 1, (0, 0), (2, 5)),
    CapeFrameSpec("mc_side4_taper",   MC_SIDE_4_TAPER,    -1, 1, (0, 0), (2, 5)),
    CapeFrameSpec("mc_down0_unfurl",  MC_DOWN_0_UNFURL,    0, 0, (0, 0), (0, 6)),
    CapeFrameSpec("mc_down1_cruiseA", MC_DOWN_1_CRUISE_A,  0, 0, (0, 0), (0, 6)),
    CapeFrameSpec("mc_down2_cruiseB", MC_DOWN_2_CRUISE_B,  0, 0, (0, 0), (0, 6)),
    CapeFrameSpec("mc_down3_cruiseC", MC_DOWN_3_CRUISE_C,  0, 0, (0, 0), (0, 6)),
    CapeFrameSpec("mc_down4_taper",   MC_DOWN_4_TAPER,     0, 0, (0, 0), (0, 6)),
    CapeFrameSpec("mc_up0_unfurl",    MC_UP_0_UNFURL,     -1, 2, (0, 0), (2, 4)),
    CapeFrameSpec("mc_up1_cruiseA",   MC_UP_1_CRUISE_A,   -1, 2, (0, 0), (2, 4)),
    CapeFrameSpec("mc_up2_cruiseB",   MC_UP_2_CRUISE_B,   -1, 2, (0, 0), (2, 4)),
    CapeFrameSpec("mc_up3_cruiseC",   MC_UP_3_CRUISE_C,   -1, 2, (0, 0), (2, 4)),
    CapeFrameSpec("mc_up4_taper",     MC_UP_4_TAPER,      -1, 2, (0, 0), (2, 4)),
]


# =========================================================================
# 2. REGION-B BILLOWING MINISH CAP WHITE/BLUE & GOLD MANTLE (6 x 128 B = 768 B -> CHR $07)
#    Authored strictly in SP-2 high-half indices (`w`=9, `b`=11, `l`=12, `k`=13, `y`=14, `o`=15)
#    for 100% Light World / Dark World / Dungeon / Red Mail palette invariance.
# =========================================================================
SIDE_MANTLE_0 = [
    "................",
    "......kkkkk.....",
    "...kkkooywwkk...",
    ".kkooywwwlwwwwkk",
    "kowwwwlllwwllwwk",
    "kwwwwllwwwwlbbwk",
    "kwwwllwwwwllbbwk",
    "kwwllwwwwllbbwk.",
    "kwwlbbwwlllbbok.",
    "kbbllllwwbbllk..",
    "kllkkbbbbllk....",
    ".kkk..kkkk......",
    "................",
    "................",
    "................",
    "................",
]

SIDE_MANTLE_1 = [
    "................",
    "................",
    "....kkkkkk......",
    "..kkkooywwkkk...",
    "kkooywwlllwwokk.",
    "kwwwwllwwwwllwwk",
    "kwwwllwwwwllbbwk",
    "kwwllwwwwllbbwk.",
    "kwwlwwwwllbbbwk.",
    "kbblllwwlllbbwk.",
    "kblllwwbbbllkk..",
    ".kkkkbbbbbbk....",
    ".....kkkk.......",
    "................",
    "................",
    "................",
]

SIDE_MANTLE_2 = [
    "................",
    "................",
    ".....kkkk.......",
    "..kkkywyookk....",
    "kkowwwwlllwwwkk.",
    "kwwwllwwwwwwllkk",
    "kwwllwwwwllbbwwk",
    "kwwlwwwwllbbbwk.",
    "kbbwwwwwllbbbwk.",
    "kbblllwwlllbwwk.",
    "kblllwwbbbllkk..",
    ".kkkkllbbkk.....",
    "................",
    "................",
    "................",
    "................",
]

# Left half of symmetric 32px wingspan (x=15 tucked cleanly behind center shoulders).
# Drawn behind Link: Left normal at dx=-8, Right H-flipped at dx=+8!
WING_MANTLE_0 = [
    ".........kkkkk..",
    "......kkkooywwkk",
    "....kkooywwwwwwk",
    "..kkooywlwwwwwww",
    ".kowwwwllwwwwllw",
    "kwwwwllwwwwllwww",
    "kwwwllwwwwllwwwl",
    "kwwllwwwwllwwwll",
    "kwlwwwwllwwwllbw",
    "kbbllwwlllwwbbbw",
    "klllblllwwbbllbb",
    ".kkllllllllbbbbb",
    "...kkkkbbbbbbkkk",
    ".......kkkkkkk..",
    "................",
    "................",
]

WING_MANTLE_1 = [
    "................",
    "........kkkkkk..",
    ".....kkkooywwwkk",
    "...kkooywlwwwwwk",
    ".kkowwwwllwwwwww",
    "kowwwwllwwwwllww",
    "kwwwllwwwwllwwwl",
    "kwwllwwwwllwwwll",
    "kwlwwwwllwwwllbw",
    "kbbwwwlllwwbbbww",
    "klllwwwllwwwbbll",
    ".kllllllbbbbbbll",
    "..kkbbbbbbbbbbkk",
    "....kkkkkkkkkk..",
    "................",
    "................",
]

WING_MANTLE_2 = [
    "................",
    "................",
    ".......kkkkkk...",
    "....kkkooywwwkk.",
    "..kkooywlwwwwkk.",
    ".kowwwwllwwwwllw",
    "kwwwwllwwwwllwww",
    "kwwwllwwwwllwwwl",
    "kwwllwwwwllwwwll",
    "kbbwwwllwwwbbbww",
    "kbllwwwllwwwbbll",
    "kllllllbbbbbbbll",
    ".kkbbbbbbbbbbbkk",
    "...kkkkkkkkkkk..",
    "................",
    "................",
]

MANTLE_SPECS = [
    SIDE_MANTLE_0, SIDE_MANTLE_1, SIDE_MANTLE_2,
    WING_MANTLE_0, WING_MANTLE_1, WING_MANTLE_2,
]


# =========================================================================
# 3. AUTHENTIC CAPCOM ORACLE OF SEASONS GBC GLIDE POSES (0..14 -> Tile 0)
#    Exact 16x16 silhouettes extracted from Oracle of Seasons Link sheet,
#    preserving green cap/tunic/face/hands and recoloring billowing cape white/gold.
# =========================================================================

GBC_SIDE_0 = [
    "...........kkk..",
    "k...kkkkk.kkkkkk",
    "kkkkGfGGGkkwwwok",
    "kkffkGffGGkwwwk.",
    "kkkffkGGkkwwwyk.",
    ".kkGffkkkkwwwk..",
    "..kkkGkGkGwwwk..",
    "kkfkfkkfkGwwkk..",
    "kffkffkfkkkkwwk.",
    ".kkkkkkkkGfGkwwk",
    ".kffkGGGGGfGkook",
    ".kffkGGGGGfGkGfk",
    "..kkkkGGGGfGkkGk",
    "......kkGGfGk.kk",
    "........kkkkk...",
    "................",
]

def _swap_rows(rows: list[str], pairs: list[tuple[int, str]]) -> list[str]:
    out = list(rows)
    for idx, line in pairs:
        out[idx] = line
    return out


GBC_SIDE_1 = _swap_rows(GBC_SIDE_0, [
    (2, "kkkkGfGGGkkwwwwk"),
    (3, "kkffkGffGGkwwwok"),
    (8, "kffkffkfkkkkoop."),
    (9, ".kkkkkkkkGfGkwyk"),
])
GBC_SIDE_1[8] = "kffkffkfkkkkoow."
GBC_SIDE_1[8] = "kffkffkfkkkkoop.".replace("p", "k")
GBC_SIDE_2 = _swap_rows(GBC_SIDE_0, [
    (2, "kkkkGfGGGkkwywwk"),
    (3, "kkffkGffGGkwwwwk"),
    (4, "kkkffkGGkkwwokk."),
    (9, ".kkkkkkkkGfGkwok"),
    (10, ".kffkGGGGGfGkokk"),
])
GBC_SIDE_3 = GBC_SIDE_1
GBC_SIDE_4 = _swap_rows(GBC_SIDE_0, [
    (2, "kkkkGfGGGkkwwkk."),
    (3, "kkffkGffGGkwwwk."),
    (9, ".kkkkkkkkGfGkowk"),
    (10, ".kffkGGGGGfGkkk."),
])

GBC_DOWN_0 = [
    "....kk....kk....",
    "k..kGGk..kGGk..k",
    "kkkkffkkkkffkkkk",
    "kfkkkfkGGkfkkkfk",
    "kGffGkkkkkkGffGk",
    ".kffwkGGGGkwffk.",
    ".kGkkGGffGGkkGk.",
    "..kfkGGffGGkfk..",
    "..kfkkkGGkkkfk..",
    "..kfkffffffkfk..",
    "..kGGkkkkkkGGk..",
    ".kGkfGkkkkGfkGk.",
    ".kkkGfkffkfGkkk.",
    ".kwwkGffffGkwwk.",
    ".kookkkkkkkkook.",
    "..kk........kk..",
]
GBC_DOWN_1 = _swap_rows(GBC_DOWN_0, [
    (13, ".kwwkGffffGkwwk."),
    (14, ".kywkkkkkkkkwyk."),
])
GBC_DOWN_2 = _swap_rows(GBC_DOWN_0, [
    (12, ".kkkwwkffkwwkkk."),
    (13, ".kookGffffGkook."),
    (14, "..kkk.kkkk.kkk.."),
])
GBC_DOWN_3 = GBC_DOWN_1
GBC_DOWN_4 = _swap_rows(GBC_DOWN_0, [
    (13, ".kowkGffffGkwok."),
    (14, "..kkkkkkkkkkkk.."),
])

GBC_UP_0 = [
    "..kk.kkkkkk.kk..",
    ".kffkkffffkkffk.",
    ".kffkGkkkkGkffk.",
    ".kkkkkGffGkkkkk.",
    ".kGGkGGffGGkGGk.",
    "..kGkGGGGGGkGk..",
    "..kGkkkkkkkkGk..",
    "...kkGwwwwGkk...",
    "..kGwwwwwwwwGk..",
    ".kGwwwwkkwwwwGk.",
    ".kwwwoGkkGowwwk.",
    "kGwwGkkwwkkGwwGk",
    "kwkkkfkGGkfkkkfk",
    "kkkkwfkkkkfwkkkk",
    "k..kGGk..kGGk..k",
    "....kk....kk....",
]
GBC_UP_1 = _swap_rows(GBC_UP_0, [
    (8, "..kGwwowwowwGk.."),
    (9, ".kGwwwwkkwwwwGk."),
    (10, ".kwwwyGkkGywwwk."),
])
GBC_UP_2 = _swap_rows(GBC_UP_0, [
    (8, "..kGwwwwwwwwGk.."),
    (9, ".kGwwodkkdowwGk."),
    (10, ".kooooGkkGooook."),
])
GBC_UP_3 = GBC_UP_1
GBC_UP_4 = _swap_rows(GBC_UP_0, [
    (9, ".kGwwwwkkwwwwGk."),
    (10, ".kowwwGkkGwwwok."),
])

GBC_SPECS: list[CapeFrameSpec] = [
    CapeFrameSpec("gbc_side0", GBC_SIDE_0, -1, 1, (0, 0), (0, 0)),
    CapeFrameSpec("gbc_side1", GBC_SIDE_1, -1, 1, (0, 0), (0, 0)),
    CapeFrameSpec("gbc_side2", GBC_SIDE_2, -1, 1, (0, 0), (0, 0)),
    CapeFrameSpec("gbc_side3", GBC_SIDE_3, -1, 1, (0, 0), (0, 0)),
    CapeFrameSpec("gbc_side4", GBC_SIDE_4, -1, 1, (0, 0), (0, 0)),
    CapeFrameSpec("gbc_down0", GBC_DOWN_0,  0, 0, (0, 0), (0, 0)),
    CapeFrameSpec("gbc_down1", GBC_DOWN_1,  0, 0, (0, 0), (0, 0)),
    CapeFrameSpec("gbc_down2", GBC_DOWN_2,  0, 0, (0, 0), (0, 0)),
    CapeFrameSpec("gbc_down3", GBC_DOWN_3,  0, 0, (0, 0), (0, 0)),
    CapeFrameSpec("gbc_down4", GBC_DOWN_4,  0, 0, (0, 0), (0, 0)),
    CapeFrameSpec("gbc_up0",   GBC_UP_0,   -1, 2, (0, 0), (0, 0)),
    CapeFrameSpec("gbc_up1",   GBC_UP_1,   -1, 2, (0, 0), (0, 0)),
    CapeFrameSpec("gbc_up2",   GBC_UP_2,   -1, 2, (0, 0), (0, 0)),
    CapeFrameSpec("gbc_up3",   GBC_UP_3,   -1, 2, (0, 0), (0, 0)),
    CapeFrameSpec("gbc_up4",   GBC_UP_4,   -1, 2, (0, 0), (0, 0)),
]

# =========================================================================
# 4. 2BPP ROC'S CAPE HUD/MENU ICON (16x16 -> 4 x 8x8 TL/TR/BL/BR, Variant A Pal 3)
#    3 = #000000 bg/outline, 2 = #FFFFFF white, 1 = #4A73D6 cobalt blue
# =========================================================================
ROCS_CAPE_2BPP_ICON = [
    "3333333333333333",
    "3333333333333333",
    "3333322222233333",
    "3333323333233333",
    "3333221111223333",
    "3333222112223333",
    "3332222332222333",
    "3332222332222333",
    "3312222332222133",
    "3312221331222133",
    "3312213113122133",
    "3311213113121133",
    "3311133113311133",
    "3313133333313133",
    "3333333333333333",
    "3333333333333333",
]


def parse_rows(rows: list[str], legend: dict[str, int], name: str) -> list[list[int]]:
    w = len(rows[0])
    out: list[list[int]] = []
    for r, line in enumerate(rows):
        if len(line) != w:
            raise ValueError(f"{name} row {r}: expected width {w}, got {len(line)}")
        vals = []
        for c, ch in enumerate(line):
            if ch not in legend:
                raise ValueError(f"{name} ({r},{c}): unexpected char {ch!r}")
            vals.append(legend[ch])
        out.append(vals)
    return out


def split_two_tiles(spec: CapeFrameSpec, grid: list[list[int]], single_tile: bool = False) -> tuple[list[list[int]], list[list[int]]]:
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
            in1 = (not single_tile) and (x1 <= x < x1 + 16) and (y1 <= y < y1 + 16)
            if in0:
                t0[y - y0][x - x0] = v
            elif in1:
                t1[y - y1][x - x1] = v
            else:
                raise ValueError(
                    f"{spec.name}: pixel ({x},{y}) val={v} uncovered by T0({x0},{y0}) & T1({x1},{y1})"
                )
    return t0, t1


def convert_mc_grid_to_fd(spec: CapeFrameSpec, mc_grid: list[list[int]]) -> list[list[int]]:
    """Derive Fierce Deity pose 1:1 from MC pose:
    - Blue eyes (8) -> glowing blank white eyes (1).
    - Bottom boot rows ONLY (y >= h-3) red shoes (7) -> gunmetal boots (14);
      crimson cape collar / shoulder / back mantle keeps crimson index 7!
    - Cheek crimson (7) & cobalt (8) warpaint on Down & Side heads.
    """
    h, w = len(mc_grid), len(mc_grid[0])
    out = [list(r) for r in mc_grid]
    boot_start_y = h - 3
    for y in range(h):
        for x in range(w):
            v = out[y][x]
            if v == 8:
                out[y][x] = 1
            elif v == 7 and y >= boot_start_y:
                out[y][x] = 14

    if "down" in spec.name:
        # Exact MC Link Down cheeks matching build_mc_fierce_deity.py (preserve outer chin outline)
        out[12][4] = 7
        out[12][11] = 8
    elif "side" in spec.name:
        # Exact MC Link Side cheek warpaint under eye
        if out[10][3] in (3, 4):
            out[10][3] = 7
        if out[10][4] in (3, 4):
            out[10][4] = 8
    return out


def encode_tile_4bpp(grid: list[list[int]], ox: int, oy: int) -> bytes:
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


def encode_16x16_rowmajor(grid: list[list[int]]) -> bytes:
    return (
        encode_tile_4bpp(grid, 0, 0)
        + encode_tile_4bpp(grid, 8, 0)
        + encode_tile_4bpp(grid, 0, 8)
        + encode_tile_4bpp(grid, 8, 8)
    )


def encode_tile_2bpp(grid: list[list[int]], ox: int, oy: int) -> bytes:
    tile = bytearray(16)
    for y in range(8):
        p0 = p1 = 0
        for x in range(8):
            v = grid[oy + y][ox + x]
            bit = 0x80 >> x
            if v & 1:
                p0 |= bit
            if v & 2:
                p1 |= bit
        tile[y * 2] = p0
        tile[y * 2 + 1] = p1
    return bytes(tile)


def build_all_bytes() -> tuple[bytes, bytes, bytes, bytes, bytes]:
    mc_out = bytearray()
    fd_out = bytearray()
    for spec in MC_SPECS:
        mc_g = parse_rows(spec.rows, MC_LEGEND, spec.name)
        t0, t1 = split_two_tiles(spec, mc_g)
        mc_out += encode_pair_vram_contiguous(t0, t1)

        fd_g = convert_mc_grid_to_fd(spec, mc_g)
        ft0, ft1 = split_two_tiles(spec, fd_g)
        fd_out += encode_pair_vram_contiguous(ft0, ft1)

    gbc_out = bytearray()
    for spec in GBC_SPECS:
        gbc_g = parse_rows(spec.rows, GBC_LEGEND, spec.name)
        gt0, gt1 = split_two_tiles(spec, gbc_g, single_tile=True)
        gbc_out += encode_pair_vram_contiguous(gt0, gt1)

    mantle_out = bytearray()
    for i, mrows in enumerate(MANTLE_SPECS):
        assert len(mrows) == 16 and all(len(r) == 16 for r in mrows), f"mantle[{i}] must be 16x16"
        mg = parse_rows(mrows, MANTLE_SP2_LEGEND, f"mantle_{i}")
        for y, row in enumerate(mg):
            for x, val in enumerate(row):
                if val != 0:
                    assert val in MANTLE_ALLOWED_INDICES, (
                        f"mantle_{i} ({x},{y}) index {val} violates SP-2 high-half invariance "
                        f"{sorted(MANTLE_ALLOWED_INDICES)}"
                    )
        mantle_out += encode_16x16_rowmajor(mg)

    # Extra defense-in-depth: decode every tile of cape_mantle.4bpp and assert zero indices 1..8/10
    for f in range(MANTLE_FRAMES):
        fgrid = _dec_16x16_rowmajor(bytes(mantle_out[f * BYTES_PER_MANTLE:(f + 1) * BYTES_PER_MANTLE]))
        for y, row in enumerate(fgrid):
            for x, val in enumerate(row):
                if val != 0:
                    assert val in MANTLE_ALLOWED_INDICES, (
                        f"cape_mantle frame {f} ({x},{y})={val} outside SP-2 high-half {sorted(MANTLE_ALLOWED_INDICES)}"
                    )

    assert len(ROCS_CAPE_2BPP_ICON) == 16 and all(len(r) == 16 for r in ROCS_CAPE_2BPP_ICON)
    icon_grid = [[int(ch) for ch in row] for row in ROCS_CAPE_2BPP_ICON]
    icon_bytes = (
        encode_tile_2bpp(icon_grid, 0, 0)
        + encode_tile_2bpp(icon_grid, 8, 0)
        + encode_tile_2bpp(icon_grid, 0, 8)
        + encode_tile_2bpp(icon_grid, 8, 8)
    )

    assert len(mc_out) == EXPECTED_4BPP_SIZE
    assert len(fd_out) == EXPECTED_4BPP_SIZE
    assert len(gbc_out) == EXPECTED_4BPP_SIZE
    assert len(mantle_out) == EXPECTED_MANTLE_SIZE
    assert len(icon_bytes) == EXPECTED_2BPP_SIZE
    return bytes(mc_out), bytes(fd_out), bytes(gbc_out), bytes(mantle_out), icon_bytes


def _dec_tile_4bpp(raw: bytes) -> list[list[int]]:
    px = [[0] * 8 for _ in range(8)]
    for y in range(8):
        b0, b1 = raw[y * 2], raw[y * 2 + 1]
        b2, b3 = raw[16 + y * 2], raw[16 + y * 2 + 1]
        for x in range(8):
            b = 7 - x
            px[y][x] = ((b0 >> b) & 1) | (((b1 >> b) & 1) << 1) | (((b2 >> b) & 1) << 2) | (((b3 >> b) & 1) << 3)
    return px


def _dec_16x16_rowmajor(raw128: bytes) -> list[list[int]]:
    tl, tr, bl, br = (_dec_tile_4bpp(raw128[i * 32:(i + 1) * 32]) for i in range(4))
    out = [[0] * 16 for _ in range(16)]
    for y in range(8):
        for x in range(8):
            out[y][x] = tl[y][x]
            out[y][x + 8] = tr[y][x]
            out[y + 8][x] = bl[y][x]
            out[y + 8][x + 8] = br[y][x]
    return out


def _dec_pair(raw256: bytes) -> tuple[list[list[int]], list[list[int]]]:
    tiles = [_dec_tile_4bpp(raw256[i * 32:(i + 1) * 32]) for i in range(8)]
    t0 = [[0] * 16 for _ in range(16)]
    t1 = [[0] * 16 for _ in range(16)]
    for y in range(8):
        for x in range(8):
            t0[y][x] = tiles[0][y][x]
            t0[y][x + 8] = tiles[1][y][x]
            t1[y][x] = tiles[2][y][x]
            t1[y][x + 8] = tiles[3][y][x]
            t0[y + 8][x] = tiles[4][y][x]
            t0[y + 8][x + 8] = tiles[5][y][x]
            t1[y + 8][x] = tiles[6][y][x]
            t1[y + 8][x + 8] = tiles[7][y][x]
    return t0, t1


def _composite_in_game(
    link256: bytes,
    spec: CapeFrameSpec,
    mantle_b: bytes | None,
    f_idx: int,
    hflip_right: bool = False,
) -> list[list[tuple[str, int]]]:
    """Composite a 40x32 scene centered around BaseSX/BaseSY at canvas (12, 6):
    Region B mantle (SP-2) drawn FIRST behind Link Tile 1 and Tile 0 (SP-7)!
    """
    W, H = 40, 32
    ox0, oy0 = 12, 6
    canvas: list[list[tuple[str, int]]] = [[("link", 0) for _ in range(W)] for _ in range(H)]

    def draw_16(grid16: list[list[int]], dx: int, dy: int, layer: str, hflip: bool = False) -> None:
        for y in range(16):
            cy = oy0 + dy + y
            if not (0 <= cy < H):
                continue
            for x in range(16):
                sx = 15 - x if hflip else x
                v = grid16[y][sx]
                if not v:
                    continue
                cx = ox0 + dx + x
                if 0 <= cx < W:
                    canvas[cy][cx] = (layer, v)

    # 1. Region B Mantle (strictly behind Link, rendered with SP-2)
    if mantle_b is not None:
        m_sub = (f_idx % 5) % 3
        bobs = (0, -1, 1)
        bob = bobs[m_sub]
        if "side" in spec.name:
            mgrid = _dec_16x16_rowmajor(mantle_b[m_sub * 128:(m_sub + 1) * 128])
            if hflip_right:
                draw_16(mgrid, -8, 5 + bob, "mantle", hflip=True)
            else:
                draw_16(mgrid, 8, 5 + bob, "mantle", hflip=False)
        else:
            mgrid = _dec_16x16_rowmajor(mantle_b[(3 + m_sub) * 128:(4 + m_sub) * 128])
            base_y = (5 if "down" in spec.name else 7) + bob
            draw_16(mgrid, -8, base_y, "mantle", hflip=False)
            draw_16(mgrid, 8, base_y, "mantle", hflip=True)

    # 2. Region A Link Tile 1 then Tile 0 (SP-7)
    t0, t1 = _dec_pair(link256)
    dx0, dy0, dx1, dy1 = spec.oam_offsets
    if hflip_right:
        dx0 = -dx0
        dx1 = -dx1
    draw_16(t1, dx1, dy1, "link", hflip=hflip_right)
    draw_16(t0, dx0, dy0, "link", hflip=hflip_right)
    return canvas


def write_preview(out_path: Path, mc_b: bytes, fd_b: bytes, gbc_b: bytes, mantle_b: bytes, icon_b: bytes) -> None:
    from PIL import Image

    mc_pal = {
        0: (28, 34, 48, 255),
        1: (255, 255, 255, 255),
        2: (230, 230, 0, 255),
        3: (213, 180, 139, 255),
        4: (255, 230, 189, 255),
        5: (41, 41, 41, 255),
        6: (222, 172, 82, 255),
        7: (197, 24, 32, 255),
        8: (49, 82, 255, 255),
        9: (0, 74, 24, 255),
        10: (98, 230, 41, 255),
        11: (49, 131, 24, 255),
        12: (0, 197, 0, 255),
        13: (164, 123, 65, 255),
        14: (139, 90, 41, 255),
    }
    fd_pal = {
        0: (28, 34, 48, 255),
        1: (255, 255, 255, 255),
        2: (232, 240, 248, 255),
        3: (164, 132, 116, 255),
        4: (212, 180, 156, 255),
        5: (28, 28, 44, 255),
        6: (176, 192, 212, 255),
        7: (216, 32, 48, 255),
        8: (40, 112, 232, 255),
        9: (24, 44, 68, 255),
        10: (140, 216, 216, 255),
        11: (52, 108, 124, 255),
        12: (88, 168, 176, 255),
        13: (132, 144, 168, 255),
        14: (64, 72, 92, 255),
    }
    gbc_pal = {
        0: (28, 34, 48, 255),
        1: (255, 255, 255, 255),
        2: (246, 222, 65, 255),
        5: (41, 41, 41, 255),
        6: (255, 123, 0, 255),
        7: (197, 24, 32, 255),
        8: (255, 189, 139, 255),
        9: (16, 172, 65, 255),
        10: (65, 222, 115, 255),
        11: (82, 148, 16, 255),
        14: (139, 90, 41, 255),
    }
    mantle_sp2_pal = {
        0: (28, 34, 48, 255),
        9: (255, 255, 255, 255),
        11: (82, 107, 173, 255),
        12: (148, 173, 239, 255),
        13: (41, 41, 41, 255),
        14: (255, 181, 82, 255),
        15: (189, 99, 41, 255),
    }
    hud_pal = {
        0: (16, 16, 24, 255),
        1: (74, 115, 214, 255),
        2: (255, 255, 255, 255),
        3: (0, 0, 0, 255),
    }

    cell_w, cell_h = 44, 36
    cols = 5
    rows = 10
    scale = 4
    img = Image.new("RGBA", (cols * cell_w * scale, rows * cell_h * scale), (28, 34, 48, 255))
    px = img.load()

    def blit_cell(grid: list[list[tuple[str, int]]] | list[list[int]], link_pal: dict[int, tuple[int, int, int, int]], gx: int, gy: int) -> None:
        h, w = len(grid), len(grid[0])
        ox = gx * cell_w + (cell_w - w) // 2
        oy = gy * cell_h + (cell_h - h) // 2
        for y in range(h):
            for x in range(w):
                cell = grid[y][x]
                if isinstance(cell, tuple):
                    layer, idx = cell
                    c = (mantle_sp2_pal if layer == "mantle" else link_pal)[idx]
                else:
                    c = link_pal[cell]
                for sy in range(scale):
                    for sx in range(scale):
                        px[(ox + x) * scale + sx, (oy + y) * scale + sy] = c

    for block_idx, (blob, specs, pal, use_mantle) in enumerate((
        (mc_b, MC_SPECS, mc_pal, mantle_b),
        (fd_b, MC_SPECS, fd_pal, mantle_b),
        (gbc_b, GBC_SPECS, gbc_pal, None),
    )):
        for f_idx, spec in enumerate(specs):
            r = block_idx * 3 + f_idx // 5
            c = f_idx % 5
            canvas = _composite_in_game(
                blob[f_idx * 256:(f_idx + 1) * 256],
                spec,
                use_mantle,
                f_idx,
            )
            blit_cell(canvas, pal, c, r)

    # Bottom verification row: 2bpp HUD icon + MC Right H-flip + FD Right H-flip + Blue Mail Down + Red Mail Down
    def dec_2bpp(raw: bytes) -> list[list[int]]:
        t = [[0] * 8 for _ in range(8)]
        for y in range(8):
            b0, b1 = raw[y * 2], raw[y * 2 + 1]
            for x in range(8):
                b = 7 - x
                t[y][x] = ((b0 >> b) & 1) | (((b1 >> b) & 1) << 1)
        return t

    ig = [[0] * 16 for _ in range(16)]
    for qx, qy, qoff in ((0, 0, 0), (8, 0, 16), (0, 8, 32), (8, 8, 48)):
        t = dec_2bpp(icon_b[qoff:qoff + 16])
        for y in range(8):
            for x in range(8):
                ig[qy + y][qx + x] = t[y][x]
    blit_cell(ig, hud_pal, 0, 9)
    blit_cell(_composite_in_game(mc_b[2 * 256:3 * 256], MC_SPECS[2], mantle_b, 2, hflip_right=True), mc_pal, 1, 9)
    blit_cell(_composite_in_game(fd_b[2 * 256:3 * 256], MC_SPECS[2], mantle_b, 2, hflip_right=True), fd_pal, 2, 9)
    blue_pal = {**mc_pal, 9: (0, 0, 131, 255), 10: (0, 131, 197, 255), 11: (0, 65, 131, 255), 12: (0, 131, 255, 255)}
    red_pal = {**mc_pal, 9: (164, 0, 0, 255), 10: (255, 131, 131, 255), 11: (189, 0, 0, 255), 12: (255, 57, 57, 255)}
    blit_cell(_composite_in_game(mc_b[6 * 256:7 * 256], MC_SPECS[6], mantle_b, 6), blue_pal, 3, 9)
    blit_cell(_composite_in_game(mc_b[6 * 256:7 * 256], MC_SPECS[6], mantle_b, 6), red_pal, 4, 9)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--preview", type=Path)
    args = ap.parse_args()

    mc_b, fd_b, gbc_b, mantle_b, icon_b = build_all_bytes()

    targets = [
        (OUT_MC, mc_b),
        (OUT_FD, fd_b),
        (OUT_GBC, gbc_b),
        (OUT_MANTLE, mantle_b),
        (OUT_ICON, icon_b),
    ]
    if args.check:
        for p, expected in targets:
            if not p.is_file():
                print(f"MISSING: {p}", file=sys.stderr)
                return 1
            actual = p.read_bytes()
            if actual != expected:
                print(f"DRIFT: {p} ({len(actual)} != {len(expected)})", file=sys.stderr)
                return 1
        print("OK: cape_glide_{mc,fd,gbc}.4bpp + cape_mantle.4bpp + rocs_cape.2bpp match generator 100%")
    else:
        for p, data in targets:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
            print(f"Wrote {p} ({len(data)} B)")

    if args.preview:
        write_preview(args.preview, mc_b, fd_b, gbc_b, mantle_b, icon_b)
        print(f"Preview saved to {args.preview}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
