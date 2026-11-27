#!/usr/bin/env python3
"""Generate or verify Roc's Cape glide 4BPP sheets, billowing mantle 4BPP, and 2BPP icon.

Outputs:
  Data/graphics/link/cape_glide_mc.4bpp  (3,840 B = 15 x 256 B Link poses)
  Data/graphics/link/cape_glide_fd.4bpp  (3,840 B = 15 x 256 B Fierce Deity poses)
  Data/graphics/link/cape_glide_gbc.4bpp (3,840 B = 15 x 256 B GBC Link poses)
  Data/graphics/link/cape_mantle.4bpp    (1,152 B =  9 x 128 B Region-B cape mantle, CHR $07)
  Data/graphics/items/rocs_cape.2bpp     (   64 B =  4 x 8x8 2BPP TL/TR/BL/BR icon)

Each 256-byte Link pose matches FeatherFlip / TapRoll VRAM-contiguous 2-burst DMA:
  +$00..$7F (128 B): Tile 0 Top (TL 32B, TR 32B) + Tile 1 Top (TL 32B, TR 32B) -> $4000..$403F
  +$80..$FF (128 B): Tile 0 Bot (BL 32B, BR 32B) + Tile 1 Bot (BL 32B, BR 32B) -> $4100..$413F

Each 128-byte cape_mantle.4bpp frame matches Region-A/B CHR $07 split-row DMA:
  +$00..$3F ( 64 B): Top row (TL 32B + TR 32B) -> VRAM $4070..$408F
  +$40..$7F ( 64 B): Bot row (BL 32B + BR 32B) -> VRAM $4170..$418F
  Frames 0..2: Side two-piece billowing white/cobalt cape (Region A in front of Link's shoulder/torso,
               facing Left -> dx=0, dy=+1; H-flipped around Link centerline at dx=0, dy=+1 for Right).
  Frames 3..5: Down symmetric diagonal wing-fins half (Region B behind Link, dx=-8 / dx=+8 H-flipped, dy=+1+bob).
  Frames 6..8: Up symmetric 3-lobed manta-wing cloak half (Region A in front of Link's torso,
               dx=-8 / dx=+8 H-flipped, dy=+7).

Art provenance:
  - MC Link poses (MC_SIDE / MC_DOWN / MC_UP) and mantle frames (`cape_mantle.4bpp`)
    are deterministically converted via color-LUT from Capcom GBA Minish Cap Roc's Cape frames
    (`mc_link_rocs_cape_strip.png`, `Down` F02..F04, `Side` F07..F09, `Up` F12..F14):
      * Down/Up capes are 100% H-symmetric left-half -> mirrored right-half across dx=+7.5.
      * Up uses full unmasked Capcom back frames with Region A `UP_WING` in front so zero
        tunic/shoulder pixels show while Link's cap stays cleanly above and boots below.
  - Fierce Deity poses derive 1:1 from MC Link poses following `build_mc_fierce_deity.py`:
    blue eyes -> glowing white, boot rows -> gunmetal boots, plus cheek warpaint under eyes.
  - GBC Link poses (`cape_glide_gbc.4bpp`) adapt Capcom's exact 16x16 Oracle of Seasons
    `Glide` sprites (Down, Up, Side Left) with the cape tinted crimson/gold in `GameboyLinkPalette`.

Usage:
  python3 Scripts/Generate/build_rocs_cape_art.py [--check] [--preview OUT.png] [--verify-mc-strip PATH]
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
OUT_RECEIPT = ROOT / "Data/graphics/item_receipts/rocs_cape.4bpp"

FRAME_COUNT = 15
BYTES_PER_FRAME = 256
MANTLE_FRAMES = 9
BYTES_PER_MANTLE = 128
EXPECTED_4BPP_SIZE = FRAME_COUNT * BYTES_PER_FRAME
EXPECTED_MANTLE_SIZE = MANTLE_FRAMES * BYTES_PER_MANTLE
EXPECTED_2BPP_SIZE = 64
EXPECTED_RECEIPT_SIZE = 128

# 16x16 SP-2 high-half Blue/White/Gold Roc's Cape chest-receipt icon (matches cape_mantle.4bpp).
RECEIPT_SP2_GRID: list[str] = [
    "................",
    ".....kkkkkk.....",
    "....klwwwwlk....",
    "....kwkkkkwk....",
    "...kwwoyyowwk...",
    "...kwwwwwwwwk...",
    "..klwwwllwwwlk..",
    "..kwwwwkkwwwwk..",
    ".kllwwlkklwwllk.",
    ".kllwwbkkbwwllk.",
    ".klwwlkbbklwwlk.",
    ".klwlbkbbkblwlk.",
    ".kblbkkbbkkblbk.",
    ".kbkbk.kk.kbkbk.",
    "..k.k......k.k..",
    "................",
]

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
# 1. CAPCOM GBA MINISH CAP LINK GLIDE POSES (0..14) — Deterministic LUT Extraction
#    Source: mc_link_rocs_cape_strip.png (Side F07..F09, Down F02..F04, Up F12..F14)
#    Must match RocsCape_Tile0X/Y & RocsCape_Tile1X/Y in Items/rocs_cape.asm!
# =========================================================================

CAPCOM_MC_LINK_RGB_MAP: dict[tuple[int, int, int], str] = {
    (0, 0, 1): "k",
    (16, 120, 40): "d",
    (64, 160, 40): "g",
    (16, 248, 8): "G",
    (184, 248, 160): "L",
    (248, 248, 0): "y",
    (216, 168, 80): "o",
    (248, 224, 184): "f",
    (208, 176, 136): "s",
    (160, 120, 64): "t",
    (112, 64, 32): "b",
    (216, 40, 40): "r",
    (120, 16, 40): "b",
    (48, 80, 248): "u",
    (248, 248, 248): "w",
}

CAPCOM_MC_CAPE_RGB_MAP: dict[tuple[int, int, int], str] = {
    (248, 248, 248): "w",
    (208, 216, 232): "w",
    (160, 176, 192): "l",
    (112, 136, 144): "l",
    (72, 208, 248): "l",
    (40, 160, 240): "l",
    (32, 104, 200): "b",
    (24, 48, 144): "k",
}

MC_SIDE_CRUISE_A = [
    "...tyytGGGGgdd..........",
    ".tyyyyyGGGGGGGggdd......",
    "byyytbttGGGGGGGgggdd....",
    ".btbboyyGGGGGGggggggddk.",
    "...bsoyyyGGgggggggggggkk",
    "...ksstytdgggggddkkkkk..",
    "...kbkftobdgdddkk.......",
    "..ksuwfbyksffkk.........",
    "..ksuwfbykffskgkkkkk....",
    "...ksffbyksskbGGobkbk...",
    "....kssbokkkgbGGfrsktk..",
    "...kkkkkkddgGbGGfrsskk..",
    "..kffLLLLLtggbGgtbrssk..",
    "..kffLLLLLkdyyGkkkbrrk..",
    "...kkkkkkk.kkkgk..kkk...",
    "..............k.........",
]
MC_SIDE_CRUISE_B = [
    "....tbGGGgdd.........",
    "..tyyyGGGGGGggdd.....",
    ".tyysttGGGGGGGggdk...",
    "tyytyyyGGGGGGggggdk..",
    "btbbsyyyGGGGggggggdk.",
    "..bsstytdggggggggggk.",
    "..kbkftobdgddddkkkkdk",
    ".ksuwfbyksffkkk....kk",
    ".ksuwfbykffskdgkkkk..",
    "..ksffbyksskbGGsbkbk.",
    "...kssbokkkgbGGfrsktk",
    "..kkkkkkddgGbGGfrsskk",
    ".kffLLLLLtggbGgtbrssk",
    ".kffLLLLLkdyyggkkbrrk",
    "..kkkkkkk.kkkkk..kkk.",
]
MC_SIDE_CRUISE_C = [
    "....tbGGGGgd.........",
    "..tyyyGGGGGGgdd......",
    ".tyyyotGGGGGGGgd.....",
    "tyyytyyGGGGGGgggd....",
    "bytbsyyyGGGGgggggd...",
    ".bkssyytdgggggggggk..",
    "..kbkftobdgdddddgggk.",
    ".ksuwfbyksffkdkkkdgdk",
    ".ksuwfbykffskkdkkkkk.",
    "..ksffbyksskdbGsbkbk.",
    "...kssbokkkdgbGfrsktk",
    "..kkkkbkddggbGGfrsskk",
    ".kffLLLLLtggbGgtbrssk",
    ".kffLLLLLkdyyggkkkrrk",
    "..kkkkkkk.kkkkk...kk.",
]
MC_DOWN_CRUISE_A = [
    "......kggggk......",
    ".....kgGGGGgk.....",
    "....kgGGGGGGgk....",
    "....kgGGGGGGGk....",
    "...kgGGGGGGGGGk...",
    "..kgGGGGGGGGGGgk..",
    "..kgGtyyyyyytGgk..",
    "tsbbtyyyyyyyytbbt.",
    "bfftyyoyyyyyyytfb.",
    ".bsbybyyyyotyytsb.",
    "..btooyyyotsttyb..",
    "..kybooyobsssbyk..",
    "..kobkbobssbkbok..",
    "...kkwubsfbuwkk...",
    "..kLkfuwffwufkLk..",
    "..kLktfffffftkLk..",
    ".ksffkbssssbkffsk.",
    ".kfffk.kkkk.kfffk.",
    "..kkk........kkk..",
]
MC_DOWN_CRUISE_B = [
    "......kggggk......",
    ".....kgGGGGgk.....",
    "....kgGGGGGGgk....",
    "...kgGGGGGGGGgk...",
    "...kgGGGGGGGGgk...",
    "..kgGtyyyyyytGgk..",
    "tsbbtyyyyyyyytbbst",
    "bfftoyyyyyyyyytffb",
    ".bsbyyoyyyyttytsb.",
    "..bbybyyyyosfbyb..",
    "..kyboyyyobsstyk..",
    "..kokbooobsbkkok..",
    "...kkwuobsbuwkk...",
    "..kLkfuwffwufkLk..",
    "..kLktfffffftkLk..",
    ".ksffkbssssbkffsk.",
    "..kffk.kkkk.kfffk.",
    "..kkk........kkk..",
]
MC_DOWN_CRUISE_C = [
    ".......kddk.......",
    "......kggggk......",
    ".....kgGGGGgk.....",
    "....kgGGGGGGgk....",
    "...kgGGGGGGGGgk...",
    "...kgtyyyyyytgk...",
    "tsbgtyyyyyyyytbbst",
    "bffbyytyyyyyyytffb",
    ".bsyyoyyyyyotytsb.",
    "..bbtyyyyyotsbyb..",
    "..kyboyyyybsftyk..",
    "..kybboyyotbkbyk..",
    "...bbwuobtbuwbb...",
    "..kLkfuwffwufkLk..",
    "..kLktfffffftkLk..",
    ".ksffkbssssbkffsk.",
    "..kffk.kkkk.kfffk.",
    "..kkk........kkk..",
]
MC_UP_CRUISE_A = [
    "......boyyb.....",
    ".....kGGGGyb....",
    "....kGGGGGGyk...",
    "...kGGGGGGGGdk..",
    "..kgGGGGGGGGgk..",
    "..kggGGGGGGggk..",
    ".tkdggGGGGggdkt.",
    "bffkdggGGggdkffb",
    ".bsdkdggggdkdsb.",
    ".kbydkdggdkdybk.",
    ".kLLLdkkkkdLLLk.",
    "..kLLkbbbbkLLk..",
    "...kkkkkkkkkk...",
    "....ktsttstk....",
    "...kbffssffbk...",
    "...kfffbbfffk...",
    "..ktfffkkffftk..",
    "..ksfftkktffsk..",
    "...kssk..kssk...",
    "....kk....kk....",
]
MC_UP_CRUISE_B = [
    "......boob......",
    ".....bGGGGb.....",
    "....kGGGGGGk....",
    "...kgGGGGGGgk...",
    "...kgGGGGGGgk...",
    "..kggGGGGGGggk..",
    ".tkgdGGGGGGdgkt.",
    "bffdkgGGGGgkdffb",
    ".tsdkdGGGGdkdst.",
    ".kbydkgGGgkdytk.",
    ".kLLdkdggdkdLLk.",
    "..kLLdkddkdLLk..",
    "...kbkkkkkkbk...",
    "....ktfttftk....",
    "....kffssffk....",
    "...kfffbbfffk...",
    "..ktfffkkffftk..",
    "..ksfftkktffsk..",
    "...kssk..kssk...",
    "....kk....kk....",
]
MC_UP_CRUISE_C = [
    "......dggd......",
    "....kGGGGGGk....",
    "...kgGGGGGGgk...",
    "...kGGGGGGGGk...",
    "..kdgGGGGGGgdk..",
    ".tdkgGGGGGGgkdt.",
    "bffdkGGGGGGkdffb",
    ".tsdkgGGGGgkdst.",
    ".kbtkdGGGGdktbk.",
    ".ktLdkgGGgkdLtk.",
    "..kLLkdGGdkLLk..",
    "...kLgkddkgLk...",
    "....ktfkkftk....",
    "....kffssffk....",
    "...kfffbbfffk...",
    "..ktfffkkffftk..",
    "..ksfftkktffsk..",
    "...kssk..kssk...",
    "....kk....kk....",
]
MC_UP_TAPER = MC_UP_CRUISE_C
SIDE_MANTLE_0 = [
    "................",
    ".........kb.....",
    "........lwlk....",
    "........wwwb....",
    ".......lwwwl....",
    "........wwwlbk..",
    "............wlk.",
    "..........lbbbk.",
    "........lwwlb...",
    ".......lwwwwl...",
    ".......wwwwwlbbk",
    "......wwwwwwwwwb",
    ".....lwwwwwwwwlk",
    ".....lwwwwwwwwk.",
    ".....lwwwwwwll..",
    "......llllll....",
]
SIDE_MANTLE_1 = [
    "...........k....",
    ".........llk....",
    "........lwwb....",
    ".......lwwwl....",
    ".........wwl....",
    "..........wb....",
    "............lk..",
    "...........llk..",
    "........llwwwlk.",
    "......lwwwwwwlk.",
    "....lwwwwwwwwb..",
    "....wwwwwwwwlk..",
    "....wwwwwwwwwlk.",
    "....wwwwwwwwwwbk",
    "....llwwwwwwlbk.",
    "........llllk...",
]
SIDE_MANTLE_2 = [
    "................",
    "................",
    "...........kk...",
    ".........lwwl...",
    "........lwwwl...",
    ".........wwwb...",
    "..........wwk...",
    "...........l....",
    "............wk..",
    ".......lllllwwlk",
    ".....llwwwwwwwlk",
    "....lwwwwwwwwwb.",
    "....wwwwwwwwwbk.",
    "....wwwwwwwwwwl.",
    "....lllwwwwwwwlk",
    "........lllllkk.",
]
DOWN_WING_0 = [
    "................",
    "................",
    "................",
    "................",
    "................",
    "................",
    ".....kkblll.....",
    ".....bwwwwwl....",
    "....kblwllll....",
    ".kblwwwww.......",
    "klwwwwwwww......",
    ".kwwwwwwwwl.....",
    "....lllwwww.....",
    "................",
    "................",
    "................",
]
DOWN_WING_1 = [
    "................",
    "................",
    "................",
    "................",
    "................",
    "................",
    "......kbbb......",
    "......bwwwl.....",
    "......lwwwl.....",
    ".kbblwwwwwl.....",
    "klwwwwwllll.....",
    ".lwwwwwwl.......",
    "...lwwwww.......",
    ".....lwwwl......",
    ".........l......",
    "................",
]
DOWN_WING_2 = [
    "................",
    "................",
    "................",
    "................",
    "................",
    "................",
    ".......kk.......",
    "......klllk.....",
    "......bwwww.....",
    "...kblwwwwwl....",
    "...lwwwwwwwl....",
    "....lwwwllll....",
    ".....lwwwl......",
    ".......lww......",
    ".........ll.....",
    "................",
]
UP_WING_0 = [
    "................",
    "................",
    "........lllll...",
    "....llwwwwwwwwll",
    ".klwwwwwwwwwwwwl",
    "kkbbllwwwwwwwwww",
    "....kkblwwwwwwww",
    ".......blllbbblw",
    ".......kkk..kkbl",
    "..............kk",
    "................",
    "................",
    "................",
    "................",
    "................",
    "................",
]
UP_WING_1 = [
    "................",
    "................",
    "...........ll...",
    "........llwwwll.",
    ".....llwwwwwwwwl",
    "...lwwwwwwwwwwww",
    "..kllwwwwwwwwwww",
    ".kkkkkbbbwwwllbb",
    ".........bbkkkkb",
    ".........b.....k",
    "................",
    "................",
    "................",
    "................",
    "................",
    "................",
]
UP_WING_2 = [
    "................",
    "................",
    "...........ll...",
    ".........lwwwl..",
    "......llwwwwwwl.",
    "....llwwwwwwwwwl",
    "...lwwwwwwwwwwww",
    "..kbbbbbklwwwlbw",
    ".........llbkkkb",
    "..........k....k",
    "................",
    "................",
    "................",
    "................",
    "................",
    "................",
]

MC_SPECS: list[CapeFrameSpec] = [
    CapeFrameSpec("mc_side0_unfurl",  MC_SIDE_CRUISE_A, -4, 2, (0, 0), (8, 0)),
    CapeFrameSpec("mc_side1_cruiseA", MC_SIDE_CRUISE_A, -4, 2, (0, 0), (8, 0)),
    CapeFrameSpec("mc_side2_cruiseB", MC_SIDE_CRUISE_B, -3, 2, (0, 0), (5, 0)),
    CapeFrameSpec("mc_side3_cruiseC", MC_SIDE_CRUISE_C, -3, 2, (0, 0), (5, 0)),
    CapeFrameSpec("mc_side4_taper",   MC_SIDE_CRUISE_C, -3, 2, (0, 0), (5, 0)),
    CapeFrameSpec("mc_down0_unfurl",  MC_DOWN_CRUISE_A, -1, 1, (0, 0), (1, 3)),
    CapeFrameSpec("mc_down1_cruiseA", MC_DOWN_CRUISE_A, -1, 1, (0, 0), (1, 3)),
    CapeFrameSpec("mc_down2_cruiseB", MC_DOWN_CRUISE_B, -1, 1, (0, 0), (2, 2)),
    CapeFrameSpec("mc_down3_cruiseC", MC_DOWN_CRUISE_C, -1, 1, (0, 0), (2, 2)),
    CapeFrameSpec("mc_down4_taper",   MC_DOWN_CRUISE_C, -1, 1, (0, 0), (2, 2)),
    CapeFrameSpec("mc_up0_unfurl",    MC_UP_CRUISE_A,    0, 0, (0, 0), (0, 4)),
    CapeFrameSpec("mc_up1_cruiseA",   MC_UP_CRUISE_A,    0, 0, (0, 0), (0, 4)),
    CapeFrameSpec("mc_up2_cruiseB",   MC_UP_CRUISE_B,    0, 0, (0, 0), (0, 4)),
    CapeFrameSpec("mc_up3_cruiseC",   MC_UP_CRUISE_C,    0, 0, (0, 0), (0, 3)),
    CapeFrameSpec("mc_up4_taper",     MC_UP_TAPER,       0, 0, (0, 0), (0, 3)),
]

# =========================================================================
# 2. REGION-B MINISH CAP ICE-WHITE/COBALT MANTLE (9 x 128 B = 1,152 B -> CHR $07)
#    Strictly SP-2 high-half indices {9, 11, 12, 13} (zero warm gold, zero 1..8/10)
#    for 100% Light World / Dark World / Dungeon / Red Mail / Bunny palette invariance.
# =========================================================================
MANTLE_SPECS = [
    SIDE_MANTLE_0, SIDE_MANTLE_1, SIDE_MANTLE_2,
    DOWN_WING_0,   DOWN_WING_1,   DOWN_WING_2,
    UP_WING_0,     UP_WING_1,     UP_WING_2,
]


def verify_against_mc_strip(strip_path: Path) -> None:
    """Deterministically re-extract Capcom GBA frames from mc_link_rocs_cape_strip.png and assert 1:1 parity."""
    from PIL import Image
    im = Image.open(strip_path).convert("RGBA")
    px = im.load()

    cols = [any(px[x, y][3] > 0 for y in range(im.height)) for x in range(im.width)]
    boxes: list[tuple[int, int]] = []
    s = None
    for i, v in enumerate(cols):
        if v and s is None:
            s = i
        elif not v and s is not None:
            boxes.append((s, i))
            s = None
    if s is not None:
        boxes.append((s, len(cols)))
    assert len(boxes) == 15, f"Expected 15 strip spans, found {len(boxes)}"

    def ext(idx: int, y_min: int, y_max: int, rgb_map: dict[tuple[int, int, int], str]) -> list[str]:
        cx0, cx1 = boxes[idx]
        pts = [(x, y) for y in range(y_min, y_max) for x in range(cx0, cx1) if px[x, y][3] > 0]
        x0, x1 = min(x for x, _ in pts), max(x for x, _ in pts) + 1
        y0, y1 = min(y for _, y in pts), max(y for _, y in pts) + 1
        return [
            "".join("." if px[x, y][3] == 0 else rgb_map[px[x, y][:3]] for x in range(x0, x1))
            for y in range(y0, y1)
        ]

    def clamp2(rows: list[str], t0: tuple[int, int], t1: tuple[int, int]) -> list[str]:
        h, w = len(rows), len(rows[0])
        g = [list(r) for r in rows]
        x0, y0 = t0; x1, y1 = t1
        cov = lambda x, y: (x0 <= x < x0 + 16 and y0 <= y < y0 + 16) or (x1 <= x < x1 + 16 and y1 <= y < y1 + 16)
        for y in range(h):
            for x in range(w):
                if g[y][x] != "." and not cov(x, y):
                    ch = g[y][x]; g[y][x] = "."
                    for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                        if 0 <= nx < w and 0 <= ny < h and cov(nx, ny):
                            if ch in ("k", "b", "t") and g[ny][nx] not in (".", "k", "b"):
                                g[ny][nx] = "k" if ch == "k" else ch
                            break
        return ["".join(r) for r in g]

    def ext_side_mantle(idx: int, dx0: int) -> list[str]:
        cx0, cx1 = boxes[idx]
        c = [list("." * 16) for _ in range(16)]
        for y in range(36, 52):
            for x in range(cx0, cx1):
                if px[x, y][3] == 0:
                    continue
                ch = CAPCOM_MC_CAPE_RGB_MAP[px[x, y][:3]]
                c[y - 36][(x - cx0) + dx0] = ch
        if idx == 7:
            # Close 1px enclosed pinhole in row 7 (lbk.k -> lbbbk.) so zero bg leaks behind cap
            c[7][12] = "b"
            c[7][13] = "b"
            c[7][14] = "k"
            c[7][15] = "."
        return ["".join(r) for r in c]

    def ext_wing(idx: int, dy: int) -> list[str]:
        rows = ext(idx, 33, 57, CAPCOM_MC_CAPE_RGB_MAP)
        h, w = len(rows), len(rows[0])
        pl = (32 - w) // 2
        full = ["." * pl + r + "." * (32 - w - pl) for r in rows]
        c = [list("." * 16) for _ in range(16)]
        for y in range(h):
            for x in range(16):
                assert full[y][x] == full[y][31 - x]
                c[dy + y][x] = full[y][x]
        return ["".join(r) for r in c]

    assert MC_UP_CRUISE_A == ext(12, 0, 33, CAPCOM_MC_LINK_RGB_MAP)
    assert MC_UP_CRUISE_B == ext(13, 0, 33, CAPCOM_MC_LINK_RGB_MAP)
    assert MC_UP_CRUISE_C == ext(14, 0, 33, CAPCOM_MC_LINK_RGB_MAP)
    assert MC_UP_TAPER == ext(14, 0, 33, CAPCOM_MC_LINK_RGB_MAP)
    for i, (idx, dx0) in enumerate(((7, -4), (8, -3), (9, -3))):
        assert MANTLE_SPECS[i] == ext_side_mantle(idx, dx0)
    for i, idx in enumerate((2, 3, 4)):
        assert MANTLE_SPECS[3 + i] == ext_wing(idx, 6)
    for i, idx in enumerate((12, 13, 14)):
        assert MANTLE_SPECS[6 + i] == ext_wing(idx, 2)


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
    - Bottom boot rows ONLY (y >= h-3) red shoes (7) -> gunmetal boots (14).
    - Cheek crimson (7) & cobalt (8) warpaint dynamically anchored to eye coordinates.
    """
    h, w = len(mc_grid), len(mc_grid[0])
    eye_pts = [(x, y) for y in range(h) for x in range(w) if mc_grid[y][x] == 8]
    out = [list(r) for r in mc_grid]
    boot_start_y = h - 3
    for y in range(h):
        for x in range(w):
            v = out[y][x]
            if v == 8:
                out[y][x] = 1
            elif v == 7 and y >= boot_start_y:
                out[y][x] = 14

    if eye_pts:
        y_bot = max(y for _, y in eye_pts)
        if "down" in spec.name:
            lx = min(x for x, _ in eye_pts)
            rx = max(x for x, _ in eye_pts)
            if lx - 1 >= 0 and out[y_bot][lx - 1] in (3, 4):
                out[y_bot][lx - 1] = 7
            if rx + 1 < w and out[y_bot][rx + 1] in (3, 4):
                out[y_bot][rx + 1] = 8
        elif "side" in spec.name:
            ex = min(x for x, _ in eye_pts)
            cy = y_bot + 1
            if cy < h:
                if ex + 1 < w and out[cy][ex + 1] in (3, 4):
                    out[cy][ex + 1] = 7
                if ex + 2 < w and out[cy][ex + 2] in (3, 4):
                    out[cy][ex + 2] = 8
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


def build_receipt_bytes() -> bytes:
    """Build 128 B 16x16 SP-2 White/Cobalt/Gold Roc's Cape receipt sprite."""
    assert len(RECEIPT_SP2_GRID) == 16 and all(len(r) == 16 for r in RECEIPT_SP2_GRID)
    grid = parse_rows(RECEIPT_SP2_GRID, MANTLE_SP2_LEGEND, "rocs_cape_receipt")
    for y, row in enumerate(grid):
        for x, val in enumerate(row):
            if val != 0:
                assert val in MANTLE_ALLOWED_INDICES, f"receipt ({x},{y})={val} outside SP-2 high-half"
    out = encode_16x16_rowmajor(grid)
    assert len(out) == EXPECTED_RECEIPT_SIZE
    return out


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
    Down uses Region B mantle BEHIND Link; Side & Up use Region A mantle IN FRONT of Link.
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

    def draw_mantle() -> None:
        if mantle_b is None:
            return
        m_sub = (0, 0, 1, 2, 2)[f_idx % 5]
        bobs = (0, -1, 1)
        bob = bobs[m_sub]
        if "side" in spec.name:
            mgrid = _dec_16x16_rowmajor(mantle_b[m_sub * 128:(m_sub + 1) * 128])
            if hflip_right:
                draw_16(mgrid, 0, 1, "mantle", hflip=True)
            else:
                draw_16(mgrid, 0, 1, "mantle", hflip=False)
        elif "down" in spec.name:
            mgrid = _dec_16x16_rowmajor(mantle_b[(3 + m_sub) * 128:(4 + m_sub) * 128])
            draw_16(mgrid, -8, 1 + bob, "mantle", hflip=False)
            draw_16(mgrid, 8, 1 + bob, "mantle", hflip=True)
        else:
            mgrid = _dec_16x16_rowmajor(mantle_b[(6 + m_sub) * 128:(7 + m_sub) * 128])
            draw_16(mgrid, -8, 7, "mantle", hflip=False)
            draw_16(mgrid, 8, 7, "mantle", hflip=True)

    # Down: Region B mantle strictly behind Link
    if "down" in spec.name:
        draw_mantle()

    # Link Tile 1 then Tile 0 (SP-7)
    t0, t1 = _dec_pair(link256)
    dx0, dy0, dx1, dy1 = spec.oam_offsets
    if hflip_right:
        dx0 = -dx0
        dx1 = -dx1
    draw_16(t1, dx1, dy1, "link", hflip=hflip_right)
    draw_16(t0, dx0, dy0, "link", hflip=hflip_right)

    # Side & Up: Region A mantle strictly in front of Link
    if "down" not in spec.name:
        draw_mantle()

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
    ap.add_argument("--verify-mc-strip", type=Path, help="Verify embedded frames match Capcom mc_link_rocs_cape_strip.png")
    args = ap.parse_args()

    if args.verify_mc_strip:
        verify_against_mc_strip(args.verify_mc_strip)
        print(f"OK: all MC/mantle grids verified 1:1 against {args.verify_mc_strip}")

    mc_b, fd_b, gbc_b, mantle_b, icon_b = build_all_bytes()
    receipt_b = build_receipt_bytes()

    targets = [
        (OUT_MC, mc_b),
        (OUT_FD, fd_b),
        (OUT_GBC, gbc_b),
        (OUT_MANTLE, mantle_b),
        (OUT_ICON, icon_b),
        (OUT_RECEIPT, receipt_b),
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
        print("OK: cape_glide_{mc,fd,gbc}.4bpp + cape_mantle.4bpp + rocs_cape.{2bpp,4bpp} match generator 100%")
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
