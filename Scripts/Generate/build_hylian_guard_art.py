#!/usr/bin/env python3
"""Generate, verify, and Yaze round-trip the 4BPP Multi-Tier Minish Cap Hylian Spear Guard art.

Replaces Sheet $BC (Slot 1 == $49) Hylian soldiers ($41/$42/$43/$44/$45/$48/$4B) with
3 approved authentic Capcom Minish Cap Hylian Spear Guard tiers while leaving Sheet $80
(Slot 1 == $0D) Stalfos skeletons 100% untouched:
  - Tier 1: Iconic MC Emerald Royal Guard ($42/$4B) — Universal LW SP4 body + LW SP1 helm/halberd
  - Tier 2: Royal Cobalt & Silver Guard ($41/$44)   — Universal LW SP2 body + LW SP1 helm/halberd
  - Tier 3: Midnight Indigo Royal Elite ($43/$45/$48) — SP5 Low (C1..C7) body + LW SP1 helm/halberd

Outputs:
  - Data/graphics/enemies/hylian_guard.4bpp                      (2,048 B = 16 x 16x16 blocks)
  - Data/graphics/editable/hylian_guard/hylian_guard_editable.png (128x72 indexed 16c PNG + 8px strip)
  - Data/graphics/editable/hylian_guard/hylian_guard_yaze_4bpp.bin (4,096 B = 2 Yaze 128x32 pages)
  - Data/graphics/editable/hylian_guard/hylian_guard_yaze_palette.pal (32 B, Universal LW SP4)
  - Data/graphics/editable/hylian_guard/hylian_guard_sp1_palette.pal  (32 B, Universal LW SP1)

VRAM Block Map (OBJ Page 1 Slot 1 $5400-$57FF, CHR $40-$7F — streamed in 8 stages <= 256 B/f):
  Row 0 ($5400-$55FF):
    Blk  0 (+$000, CHR $40, SP1): Shared Steel Helmet Down (16x16)
    Blk  1 (+$080, CHR $42, SP1): Shared Steel Helmet Side L (16x16, H-flip R)
    Blk  2 (+$100, CHR $44, SP1): Shared Steel Helmet Up (16x16)
    Blk  3 (+$180, CHR $46, SP1): Shared Halberd Upright Top (16x16)
    Blk  4 (+$200, CHR $48, SP1): Shared Halberd Utility 4 x 8x8:
      - $48 (TL): Upright Lower Wood Shaft (8x8)
      - $49 (TR): Horiz Thrust Rear Shaft + Axe Blade (8x8, L; H-flip R)
      - $58 (BL): Horiz Thrust Extended Spearhead Tip (8x8, L; H-flip R)
      - $59 (BR): Vert Thrust Spearhead Tip (8x8, Up; V-flip Down)
    Blk  5 (+$280, CHR $4A, SP4): Tier 1 Emerald Body Down (16x16, H-flip walk step 2)
    Blk  6 (+$300, CHR $4C, SP4): Tier 1 Emerald Body Side Walk 1 (16x16, H-flip R)
    Blk  7 (+$380, CHR $4E, SP4): Tier 1 Emerald Body Side Walk 2 (16x16, H-flip R)
  Row 1 ($5600-$57FF):
    Blk  8 (+$400, CHR $60, SP4): Tier 1 Emerald Body Up (16x16, H-flip walk step 2)
    Blk  9 (+$480, CHR $62, SP2): Tier 2 Cobalt Body Down (16x16, H-flip walk step 2)
    Blk 10 (+$500, CHR $64, SP2): Tier 2 Cobalt Body Side Walk 1 (16x16, H-flip R)
    Blk 11 (+$580, CHR $66, SP2): Tier 2 Cobalt Body Side Walk 2 (16x16, H-flip R)
    Blk 12 (+$600, CHR $68, SP2): Tier 2 Cobalt Body Up (16x16, H-flip walk step 2)
    Blk 13 (+$680, CHR $6A, SP5): Tier 3 Indigo Body Down (16x16, C1..C7 only, H-flip step 2)
    Blk 14 (+$700, CHR $6C, SP5): Tier 3 Indigo Body Side (16x16, C1..C7 only, H-flip R)
    Blk 15 (+$780, CHR $6E, SP5): Tier 3 Indigo Body Up (16x16, C1..C7 only, H-flip step 2)

Usage:
  python3 Scripts/Generate/build_hylian_guard_art.py [--check]
  python3 Scripts/Generate/build_hylian_guard_art.py --from-builtin [--preview OUT.png]
  python3 Scripts/Generate/build_hylian_guard_art.py --from-png PATH
  python3 Scripts/Generate/build_hylian_guard_art.py --from-yaze-4bpp PATH
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from PIL import Image, ImageDraw

GEN_DIR = Path(__file__).resolve().parent
if str(GEN_DIR) not in sys.path:
    sys.path.insert(0, str(GEN_DIR))
import yaze_4bpp_kit as kit  # noqa: E402

ROOT = GEN_DIR.parents[1]
OUT_4BPP = ROOT / "Data/graphics/enemies/hylian_guard.4bpp"
EDIT_DIR = ROOT / "Data/graphics/editable/hylian_guard"
OUT_EDITABLE_PNG = EDIT_DIR / "hylian_guard_editable.png"
OUT_YAZE_4BPP = EDIT_DIR / "hylian_guard_yaze_4bpp.bin"
OUT_YAZE_PAL = EDIT_DIR / "hylian_guard_yaze_palette.pal"
OUT_SP1_PAL = EDIT_DIR / "hylian_guard_sp1_palette.pal"

COMPILED_BYTES = 2048
SHEET_HEIGHT = 64  # 2 Yaze 128x32 pages (Page 0: 3-tier bodies; Page 1: SP1 helmets+halberd)

# Exact live ROM Universal OAM palettes (BGR555 LE):
SP1_WORDS: tuple[int, ...] = kit.BUILTIN_PALETTES_BGR555["sp1_universal"]
LW_SP4_WORDS: tuple[int, ...] = kit.BUILTIN_PALETTES_BGR555["lw_sp4_universal"]
# ROM $1BD236 (PC 0x0DD236): Universal Light World OAM Palette 2 (LW SP2)
LW_SP2_WORDS: tuple[int, ...] = (
    0x0000, 0x7FFF, 0x6949, 0x62EC, 0x6FF4, 0x14A5, 0x7F51, 0x7E4F,
    0x0000, 0x7FFF, 0x5A1F, 0x55AA, 0x76B2, 0x14A5, 0x2ADF, 0x1597,
)
# Tier 3 Midnight Indigo SP5 Low (C1..C7 -> PALB_SPR5A+2 / PAL_SPR5A+2; C8..C15 untouched!)
INDIGO_SP5_WORDS: tuple[int, ...] = (
    0x0000,  # 0: transparent
    0x7FFF,  # 1: #FFFFFF white armor glint
    0x32FB,  # 2: #DEBD62 muted antique gold buckle
    0x1D93,  # 3: #9C6B39 dark brown leather boots & gauntlet
    0x369E,  # 4: #F6A46A Hylian peach skin (ZERO red face)
    0x14A5,  # 5: #292929 ALTTP charcoal outline & boot soles (ZERO red shoes)
    0x69AE,  # 6: #736BD6 royal indigo tunic highlight
    0x40E7,  # 7: #393984 deep midnight indigo tunic
    0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000,
)

# Declarative bijective Yaze editable block map (16 x 16x16 blocks = 2,048 B)
# Page 0 (y=0..31): Tier 1 Emerald (SP4) + Tier 2 Cobalt (SP2) + Tier 3 Indigo (SP5 C1..C7)
# Page 1 (y=32..63): Shared Steel Helmets & Halberd (SP1)
BLOCK_MAP: tuple[kit.BlockSpec, ...] = (
    kit.BlockSpec("helm_down",     0x000,   0, 32, 16, 16, palette="sp1"),
    kit.BlockSpec("helm_side",     0x080,  16, 32, 16, 16, palette="sp1"),
    kit.BlockSpec("helm_up",       0x100,  32, 32, 16, 16, palette="sp1"),
    kit.BlockSpec("halberd_top",   0x180,  48, 32, 16, 16, palette="sp1"),
    kit.BlockSpec("halberd_util",  0x200,  64, 32, 16, 16, palette="sp1"),
    kit.BlockSpec("t1_body_down",  0x280,   0,  0, 16, 16, palette="primary"),
    kit.BlockSpec("t1_body_side1", 0x300,  16,  0, 16, 16, palette="primary"),
    kit.BlockSpec("t1_body_side2", 0x380,  32,  0, 16, 16, palette="primary"),
    kit.BlockSpec("t1_body_up",    0x400,  48,  0, 16, 16, palette="primary"),
    kit.BlockSpec("t2_body_down",  0x480,  64,  0, 16, 16, palette="sp2"),
    kit.BlockSpec("t2_body_side1", 0x500,  80,  0, 16, 16, palette="sp2"),
    kit.BlockSpec("t2_body_side2", 0x580,  96,  0, 16, 16, palette="sp2"),
    kit.BlockSpec("t2_body_up",    0x600, 112,  0, 16, 16, palette="sp2"),
    kit.BlockSpec("t3_body_down",  0x680,   0, 16, 16, 16, palette="sp5", allowed_indices=tuple(range(8))),
    kit.BlockSpec("t3_body_side",  0x700,  16, 16, 16, 16, palette="sp5", allowed_indices=tuple(range(8))),
    kit.BlockSpec("t3_body_up",    0x780,  32, 16, 16, 16, palette="sp5", allowed_indices=tuple(range(8))),
)

# Token -> 4BPP palette index maps (zero red shoes, zero red faces!)
SP1_TOKENS: dict[str, int] = {
    ".": 0, "#": 5, "W": 1, "H": 14, "S": 14, "M": 15, "D": 15, "w": 10, "k": 5,
}
SP4_TOKENS: dict[str, int] = {
    ".": 0, "#": 5, "W": 1, "H": 1, "S": 6, "M": 7, "D": 5,
    "T": 12, "t": 11, "A": 14, "f": 4, "w": 15, "k": 5, "K": 3,
}
SP2_TOKENS: dict[str, int] = {
    ".": 0, "#": 5, "W": 1, "H": 12, "S": 12, "M": 11, "D": 11,
    "T": 7, "t": 2, "A": 14, "f": 14, "w": 15, "k": 5, "K": 11,
}
SP5_TOKENS: dict[str, int] = {
    ".": 0, "#": 5, "W": 1, "H": 1, "S": 6, "M": 7, "D": 5,
    "T": 6, "t": 7, "A": 2, "f": 4, "w": 3, "k": 5, "K": 3,
}

# ------------------------------------------------------------------------------
# Authentic Capcom Minish Cap Spear Guard V3 Grids (Surgically Polished:
# Smooth forged steel dome + #292929 ALTTP outline, 0% red shoes, 0% red faces)
# ------------------------------------------------------------------------------
HELM_DOWN_16X16: tuple[str, ...] = (
    "................",
    "................",
    "................",
    "................",
    ".......##.......",
    "......#HW#......",
    ".....#WWWH#.....",
    "....#WWWWHH#....",
    "...#WWWWWHHS#...",
    "...#HWWWWHSS#...",
    "..#SHHHHHHSSM#..",
    "..#SSHHHSSSMM#..",
    "..#SSSSSSSMMD#..",
    "..#DDDMMMMMDD#..",
    "...#DSSHHHSS#...",
    "...##DDSSSD##...",
)

HELM_SIDE_16X16: tuple[str, ...] = (
    "................",
    "................",
    "................",
    "................",
    ".......##.......",
    ".....##WH##.....",
    "....#WWWHHS#....",
    "...#WWWWHHSS#...",
    "...#WWWWWHSS#...",
    "..#HWWWWHHSSM#..",
    "..#HHHHHHSSSM#..",
    ".#SSHHHHSSSMMD#.",
    ".#SSSSSSSSMMDD#.",
    ".#DDDMMMMMMDDD#.",
    "..#DSSHHHHSSD#..",
    "...#DDSSSSDD#...",
)

HELM_UP_16X16: tuple[str, ...] = (
    "................",
    "................",
    "................",
    "................",
    "........##......",
    ".......#WH#.....",
    "......#WWHH#....",
    ".....#WWWHHS#...",
    "....#WWWWHHSS#..",
    "....#HWWWHHSS#..",
    "...#SHHHHHSSMD#.",
    "...#SSHHHSSSMD#.",
    "...#SSSSSSMMDD#.",
    "...#DDDMMMMDDD#.",
    "....#DSSHHSSD#..",
    "....##DDSSDD#...",
)

# Upright Halberd Top (16x16, SP1): wood shaft aligned cleanly at cols 8,9 ("w#")
# so HALB_SHAFT_8X8 (cols 4,5) aligns seamlessly at x_shaft = x_top + 4 both L and H-flip R!
HALB_TOP_16X16: tuple[str, ...] = (
    "........#.......",
    ".......#H#......",
    "......#SWS#.....",
    ".....#MHWHM#....",
    "....#MSWWWSM#...",
    ".....##SHS##....",
    ".......#S#......",
    ".....#..w#......",
    "....#W#.w#......",
    "...#WHMDw###....",
    "..#MWSSMw#MM#...",
    "..#MWSSMHHMD#...",
    "...#HSM#MMD#....",
    "....#H#.##......",
    ".....#..w#......",
    "........w#......",
)

# Halberd Utility 4 x 8x8 Block (CHR $48/$49/$58/$59, SP1)
HALB_SHAFT_8X8: tuple[str, ...] = (
    "....w#..",
    "....w#..",
    "....w#..",
    "....w#..",
    "....w#..",
    "....w#..",
    "....w#..",
    "....##..",
)

HALB_HTHRUST_AXE_8X8: tuple[str, ...] = (
    "..###...",
    ".#WWS#..",
    ".#WSD#..",
    "wwwwwwww",
    "########",
    "..#SD#..",
    "...##...",
    "........",
)

HALB_HTHRUST_TIP_8X8: tuple[str, ...] = (
    "........",
    "....##..",
    "..##WW#.",
    ".#WWWSww",
    ".#SSDD##",
    "..##DD#.",
    "....##..",
    "........",
)

HALB_VTHRUST_TIP_8X8: tuple[str, ...] = (
    "....#...",
    "...#W#..",
    "..#WWS#.",
    ".#WWSSD#",
    "..#WSD#.",
    "...#w#..",
    "....w#..",
    "....w#..",
)

# Authentic Capcom Unarmed Guard Bodies (rows 10..27 sliced into 16x16 with Hylian elf ears
# peeking at rows 0..1 beside the SP1 steel helmet and dark boots anchored at rows 13..15)
BODY_DOWN_16X16: tuple[str, ...] = (
    "#fw#........#wf.",
    ".#w##......##w#.",
    "..##w#kwwk#w##..",
    "..t#fkffffkf#t..",
    ".tt#wffffffw#Tt.",
    ".tTW#wffffw#Httt",
    ".tTSW#wwww#HSttt",
    ".#TtSHWWWWWHM#T#",
    ".#t#tSSHHHHM#tt#",
    ".tTt##MMMMM####.",
    ".tTTt##Aw##t#...",
    ".tTTt#SwwS#T#...",
    "..k###SSSM#T#...",
    "....######kk#...",
    ".........#KKK#..",
    "..........###...",
)

BODY_SIDE1_16X16: tuple[str, ...] = (
    "..#..........#..",
    "..##........#...",
    "..kw#kw#kwwk#...",
    "..kfkff#ff#k#...",
    "..#ffff#w#k#....",
    "...#ffw##w#D....",
    "...D#k#MWHHMD...",
    "...DSMHWStSSD...",
    "...DHWWStTtS#...",
    "...#MHH#tTt##...",
    "...#AMM##tt##...",
    "...#w##t#tTt#...",
    "...#MtTttTTt#...",
    "...#kkttk###....",
    "..#kKKk#........",
    "...####.........",
)

BODY_SIDE2_16X16: tuple[str, ...] = (
    "..#..........#..",
    "..##........#...",
    "..kw#kw#kwwk#...",
    "..kfkff#ff#k#...",
    "..#ffff#w#k#....",
    "...#ffw##w#D....",
    "...D#k#HHHHMD...",
    "...DMSHSTTSHD...",
    "...DWWStTt#H#...",
    "...#MH#TTt#S#...",
    "...#wM#tt##M#...",
    "...#w#tTT#t##...",
    ".###M#TTT#tM#...",
    "#kkk###kktt##...",
    "#kKkk###ttkKK#..",
    ".####...#kkKk#..",
)

BODY_UP_16X16: tuple[str, ...] = (
    "..kk#........#kk",
    "..fw##......##wf",
    "..#f#k######k#f#",
    "...###kkkkkk###.",
    "...tSD#kkkk#DSt.",
    "..tTHSD####DSSTt",
    ".tTtHWSMMMMSHSTt",
    ".tTtMHWHHHHWHMt#",
    "#ttt#SHWWWWWS#t#",
    "#Ttt#DSSHHHSM#t#",
    "#Ttt##DMMMMM###.",
    "#TT##t######t#..",
    ".##.#ttMMSMtt#..",
    "....#kk#..#TT#..",
    "..........#KKK#.",
    "..........#kkk#.",
)


def _parse_grid(rows: tuple[str, ...], tmap: dict[str, int], w: int, h: int, name: str) -> kit.Grid:
    if len(rows) != h:
        raise ValueError(f"{name}: expected {h} rows, got {len(rows)}")
    out: kit.Grid = []
    for y, r in enumerate(rows):
        if len(r) != w:
            raise ValueError(f"{name} row {y}: expected {w} chars, got {len(r)}")
        out.append([tmap[ch] for ch in r])
    return out


def _encode_16x16_block(rows: tuple[str, ...], tmap: dict[str, int], name: str) -> bytes:
    g = _parse_grid(rows, tmap, 16, 16, name)
    return (
        kit.encode_tile_4bpp(g, 0, 0)
        + kit.encode_tile_4bpp(g, 8, 0)
        + kit.encode_tile_4bpp(g, 0, 8)
        + kit.encode_tile_4bpp(g, 8, 8)
    )


def _encode_halberd_util_block() -> bytes:
    return (
        kit.encode_tile_4bpp(_parse_grid(HALB_SHAFT_8X8, SP1_TOKENS, 8, 8, "HALB_SHAFT_8X8"))
        + kit.encode_tile_4bpp(_parse_grid(HALB_HTHRUST_AXE_8X8, SP1_TOKENS, 8, 8, "HALB_HTHRUST_AXE_8X8"))
        + kit.encode_tile_4bpp(_parse_grid(HALB_HTHRUST_TIP_8X8, SP1_TOKENS, 8, 8, "HALB_HTHRUST_TIP_8X8"))
        + kit.encode_tile_4bpp(_parse_grid(HALB_VTHRUST_TIP_8X8, SP1_TOKENS, 8, 8, "HALB_VTHRUST_TIP_8X8"))
    )


def validate_compiled_guardrails(raw: bytes) -> None:
    """Enforce zero red shoes, zero red faces, and SP5 Low C1..C7 safety on compiled 4BPP."""
    if len(raw) != COMPILED_BYTES:
        raise ValueError(f"Expected {COMPILED_BYTES} bytes, got {len(raw)}")
    sheet = kit.compiled_4bpp_to_sheet(raw, BLOCK_MAP, sheet_height=SHEET_HEIGHT)
    # 1. Re-validate all BlockSpec constraints (including Tier 3 SP5 strictly in 0..7)
    repacked = kit.sheet_to_compiled_4bpp(sheet, BLOCK_MAP, compiled_bytes=COMPILED_BYTES, strict_gutters=True)
    if repacked != raw:
        raise ValueError("BlockSpec round-trip mismatch")

    # 2. Tier 1 Emerald (LW SP4): NEVER use coral/red indices 2 (#DE6262) or 10 (#CD3118) anywhere!
    for blk in BLOCK_MAP:
        if blk.name.startswith("t1_"):
            for y in range(blk.sheet_y, blk.sheet_y + blk.height):
                for x in range(blk.sheet_x, blk.sheet_x + blk.width):
                    v = sheet[y][x]
                    if v in (2, 10):
                        raise ValueError(f"Forbidden red/coral index {v} in {blk.name} at ({x},{y})")
        # 3. Tier 2 Cobalt (LW SP2): NEVER use bright magenta-pink/red index 10 (#FF41B4) anywhere!
        if blk.name.startswith("t2_"):
            for y in range(blk.sheet_y, blk.sheet_y + blk.height):
                for x in range(blk.sheet_x, blk.sheet_x + blk.width):
                    v = sheet[y][x]
                    if v == 10:
                        raise ValueError(f"Forbidden red/pink index {v} in {blk.name} at ({x},{y})")
        # 4. Tier 3 Indigo (SP5 Low): strictly 0..7 (never touches PALB_SPR5B Mirror Shield 8..15)
        if blk.name.startswith("t3_"):
            for y in range(blk.sheet_y, blk.sheet_y + blk.height):
                for x in range(blk.sheet_x, blk.sheet_x + blk.width):
                    v = sheet[y][x]
                    if v > 7:
                        raise ValueError(f"Tier 3 SP5 index {v} > 7 in {blk.name} at ({x},{y})")


def build_builtin_4bpp() -> bytes:
    """Assemble the exact 2,048-byte compiled 4BPP payload from built-in Capcom V3 grids."""
    payload = b"".join([
        # Row 0 ($5400-$55FF, CHR $40-$4E): Shared SP1 Helmets & Halberd + Tier 1 Emerald
        _encode_16x16_block(HELM_DOWN_16X16, SP1_TOKENS, "HELM_DOWN_16X16"),
        _encode_16x16_block(HELM_SIDE_16X16, SP1_TOKENS, "HELM_SIDE_16X16"),
        _encode_16x16_block(HELM_UP_16X16, SP1_TOKENS, "HELM_UP_16X16"),
        _encode_16x16_block(HALB_TOP_16X16, SP1_TOKENS, "HALB_TOP_16X16"),
        _encode_halberd_util_block(),
        _encode_16x16_block(BODY_DOWN_16X16, SP4_TOKENS, "T1_BODY_DOWN"),
        _encode_16x16_block(BODY_SIDE1_16X16, SP4_TOKENS, "T1_BODY_SIDE1"),
        _encode_16x16_block(BODY_SIDE2_16X16, SP4_TOKENS, "T1_BODY_SIDE2"),
        # Row 1 ($5600-$57FF, CHR $60-$6E): Tier 1 Up + Tier 2 Cobalt + Tier 3 Midnight Indigo
        _encode_16x16_block(BODY_UP_16X16, SP4_TOKENS, "T1_BODY_UP"),
        _encode_16x16_block(BODY_DOWN_16X16, SP2_TOKENS, "T2_BODY_DOWN"),
        _encode_16x16_block(BODY_SIDE1_16X16, SP2_TOKENS, "T2_BODY_SIDE1"),
        _encode_16x16_block(BODY_SIDE2_16X16, SP2_TOKENS, "T2_BODY_SIDE2"),
        _encode_16x16_block(BODY_UP_16X16, SP2_TOKENS, "T2_BODY_UP"),
        _encode_16x16_block(BODY_DOWN_16X16, SP5_TOKENS, "T3_BODY_DOWN"),
        _encode_16x16_block(BODY_SIDE1_16X16, SP5_TOKENS, "T3_BODY_SIDE"),
        _encode_16x16_block(BODY_UP_16X16, SP5_TOKENS, "T3_BODY_UP"),
    ])
    validate_compiled_guardrails(payload)
    return payload


def primary_strip_palette() -> list[kit.Rgb]:
    return kit.make_unique_strip_palette(
        LW_SP4_WORDS,
        preferred_indices=(1, 3, 4, 5, 6, 7, 11, 12, 14, 15),
    )


def write_all_outputs(raw_4bpp: bytes) -> None:
    """Write compiled .4bpp plus all 4 Yaze-editable companion files."""
    validate_compiled_guardrails(raw_4bpp)
    sheet = kit.compiled_4bpp_to_sheet(raw_4bpp, BLOCK_MAP, sheet_height=SHEET_HEIGHT)
    yaze_bin = kit.encode_yaze_4bpp_sheet(sheet)

    OUT_4BPP.parent.mkdir(parents=True, exist_ok=True)
    OUT_4BPP.write_bytes(raw_4bpp)

    EDIT_DIR.mkdir(parents=True, exist_ok=True)
    kit.save_editable_png(sheet, OUT_EDITABLE_PNG, primary_strip_palette(), include_strip=True)
    OUT_YAZE_4BPP.write_bytes(yaze_bin)
    OUT_YAZE_PAL.write_bytes(kit.encode_bgr555_pal(LW_SP4_WORDS))
    OUT_SP1_PAL.write_bytes(kit.encode_bgr555_pal(SP1_WORDS))


def build_4bpp_bytes(*, use_builtin: bool = False) -> bytes:
    if not use_builtin and OUT_EDITABLE_PNG.is_file():
        sheet = kit.decode_editable_png(OUT_EDITABLE_PNG, SHEET_HEIGHT, primary_strip_palette())
        raw = kit.sheet_to_compiled_4bpp(sheet, BLOCK_MAP, compiled_bytes=COMPILED_BYTES, strict_gutters=True)
        validate_compiled_guardrails(raw)
        return raw
    return build_builtin_4bpp()


def render_preview(raw_4bpp: bytes, out_path: Path) -> None:
    """Render a 4x truecolor preview board directly from the compiled 4BPP bytes."""
    pals = {
        "sp1": kit.palette_words_to_rgb(SP1_WORDS),
        "primary": kit.palette_words_to_rgb(LW_SP4_WORDS),
        "sp2": kit.palette_words_to_rgb(LW_SP2_WORDS),
        "sp5": kit.palette_words_to_rgb(INDIGO_SP5_WORDS),
    }

    def dec_block(idx: int, pal_name: str, hflip: bool = False, vflip: bool = False) -> Image.Image:
        off = idx * 128
        g = kit.new_grid(16, 16, 0)
        for qi, (ox, oy) in enumerate(((0, 0), (8, 0), (0, 8), (8, 8))):
            t = kit.decode_tile_4bpp(raw_4bpp, off + qi * 32)
            for y in range(8):
                g[oy + y][ox : ox + 8] = t[y]
        im = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
        px = im.load()
        pal = pals[pal_name]
        for y in range(16):
            for x in range(16):
                v = g[y][x]
                if v:
                    px[(15 - x) if hflip else x, (15 - y) if vflip else y] = pal[v] + (255,)
        return im

    def dec_util(q: int, hflip: bool = False, vflip: bool = False) -> Image.Image:
        t = kit.decode_tile_4bpp(raw_4bpp, 0x200 + q * 32)
        im = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
        px = im.load()
        pal = pals["sp1"]
        for y in range(8):
            for x in range(8):
                v = t[y][x]
                if v:
                    px[(7 - x) if hflip else x, (7 - y) if vflip else y] = pal[v] + (255,)
        return im

    def compose(tier: int, pose: str, armed: bool = True) -> Image.Image:
        # tier: 0=Emerald (SP4), 1=Cobalt (SP2), 2=Indigo (SP5)
        t_pal = ("primary", "sp2", "sp5")[tier]
        b_down = (5, 9, 13)[tier]
        b_s1 = (6, 10, 14)[tier]
        b_s2 = (7, 11, 14)[tier]
        b_up = (8, 12, 15)[tier]

        cv = Image.new("RGBA", (36, 40), (0, 0, 0, 0))
        ox, oy = 10, 14
        if pose == "DOWN":
            cv.alpha_composite(dec_block(b_down, t_pal), (ox, oy))
            cv.alpha_composite(dec_block(0, "sp1"), (ox, oy - 14))
            if armed:
                cv.alpha_composite(dec_util(0), (ox - 4, oy + 7))
                cv.alpha_composite(dec_block(3, "sp1"), (ox - 8, oy - 9))
        elif pose == "SIDE_L":
            cv.alpha_composite(dec_block(b_s1, t_pal), (ox, oy))
            cv.alpha_composite(dec_block(1, "sp1"), (ox, oy - 14))
            if armed:
                cv.alpha_composite(dec_util(0), (ox - 3, oy + 8))
                cv.alpha_composite(dec_block(3, "sp1"), (ox - 7, oy - 8))
        elif pose == "SIDE_R":
            cv.alpha_composite(dec_block(b_s2, t_pal, hflip=True), (ox, oy))
            cv.alpha_composite(dec_block(1, "sp1", hflip=True), (ox, oy - 14))
            if armed:
                cv.alpha_composite(dec_util(0, hflip=True), (ox + 11, oy + 8))
                cv.alpha_composite(dec_block(3, "sp1", hflip=True), (ox + 7, oy - 8))
        elif pose == "UP":
            if armed:
                cv.alpha_composite(dec_util(0, hflip=True), (ox + 10, oy + 7))
                cv.alpha_composite(dec_block(3, "sp1", hflip=True), (ox + 6, oy - 9))
            cv.alpha_composite(dec_block(b_up, t_pal), (ox, oy))
            cv.alpha_composite(dec_block(2, "sp1"), (ox, oy - 14))
        elif pose == "LUNGE_L":
            cv.alpha_composite(dec_block(b_s2, t_pal), (ox, oy))
            cv.alpha_composite(dec_block(1, "sp1"), (ox, oy - 14))
            cv.alpha_composite(dec_util(1), (ox - 4, oy + 5))
            cv.alpha_composite(dec_util(2), (ox - 12, oy + 5))
        elif pose == "LUNGE_D":
            cv.alpha_composite(dec_block(b_down, t_pal), (ox, oy))
            cv.alpha_composite(dec_block(0, "sp1"), (ox, oy - 14))
            cv.alpha_composite(dec_util(0), (ox - 4, oy + 8))
            cv.alpha_composite(dec_util(3, vflip=True), (ox - 4, oy + 16))
        return cv

    sheet = kit.compiled_4bpp_to_sheet(raw_4bpp, BLOCK_MAP, sheet_height=SHEET_HEIGHT)
    sheet_im = kit.render_sheet_truecolor_preview(
        sheet,
        BLOCK_MAP,
        pals,
        title="Yaze 128x64 Editable Sheet (Page 0: 3-Tier Bodies | Page 1: SP1 Steel Helmets & Halberd)",
        scale=3,
    )

    tiers = [
        ("Tier 1 -- Iconic MC Emerald Royal Guard ($42 / $4B | LW SP4 + SP1, 0 CGRAM writes)", (74, 150, 74, 255)),
        ("Tier 2 -- Royal Cobalt & Silver Guard ($41 / $44 | LW SP2 + SP1, 0 CGRAM writes)", (92, 96, 112, 255)),
        ("Tier 3 -- Midnight Indigo Royal Elite ($43 / $45 / $48 | SP5 C1..C7 + SP1)", (82, 86, 104, 255)),
    ]
    poses = [
        ("Down Patrol", "DOWN", True),
        ("Left Patrol", "SIDE_L", True),
        ("Right Patrol*", "SIDE_R", True),
        ("Up Patrol", "UP", True),
        ("Lunge Left", "LUNGE_L", True),
        ("Lunge Down", "LUNGE_D", True),
        ("Unarmed NPC", "DOWN", False),
    ]

    scale = 4
    cw, ch = 36 * scale + 12, 40 * scale + 28
    W = max(24 + len(poses) * cw, sheet_im.width + 32)
    H = 54 + len(tiers) * (ch + 26) + sheet_im.height + 24
    board = Image.new("RGBA", (W, H), (18, 22, 32, 255))
    dr = ImageDraw.Draw(board)
    dr.rectangle([0, 0, W, 42], fill=(12, 16, 24, 255))
    dr.text((16, 8), "MINISH CAP HYLIAN SPEAR GUARDS -- COMPILED 4BPP MULTI-TIER VERIFICATION (4x)", fill=(255, 222, 102, 255))
    dr.text((16, 24), "Sheet $BC (Slot 1 == $49) Only | 2,048 B -> VRAM $5400-$57FF (8 NMI Stages <= 256 B/f) | $80 Stalfos 100% Untouched | 0% Red Shoes / 0% Red Faces", fill=(176, 208, 232, 255))

    for ti, (tlabel, bg) in enumerate(tiers):
        ry = 52 + ti * (ch + 26)
        dr.text((16, ry), tlabel, fill=(196, 232, 255, 255))
        for pi, (plabel, pose, armed) in enumerate(poses):
            px0 = 16 + pi * cw
            py0 = ry + 18
            dr.rectangle([px0, py0, px0 + cw - 8, py0 + ch - 8], fill=bg, outline=(56, 66, 84, 255))
            dr.text((px0 + 5, py0 + 3), plabel, fill=(248, 250, 255, 255))
            fr = compose(ti, pose, armed=armed)
            board.alpha_composite(fr.resize((fr.width * scale, fr.height * scale), Image.Resampling.NEAREST), (px0 + 2, py0 + 18))

    sy = 54 + len(tiers) * (ch + 26)
    board.alpha_composite(sheet_im, (16, sy))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)


def check_sync() -> int:
    expected = build_4bpp_bytes(use_builtin=False)
    for req in (OUT_4BPP, OUT_EDITABLE_PNG, OUT_YAZE_4BPP, OUT_YAZE_PAL, OUT_SP1_PAL):
        if not req.is_file():
            print(f"MISSING: {req}", file=sys.stderr)
            return 1
    actual_4bpp = OUT_4BPP.read_bytes()
    if actual_4bpp != expected:
        print(f"DRIFT: {OUT_4BPP} differs from editable PNG / generator", file=sys.stderr)
        return 1
    validate_compiled_guardrails(actual_4bpp)

    sheet = kit.compiled_4bpp_to_sheet(actual_4bpp, BLOCK_MAP, sheet_height=SHEET_HEIGHT)
    expected_yaze = kit.encode_yaze_4bpp_sheet(sheet)
    if OUT_YAZE_4BPP.read_bytes() != expected_yaze:
        print(f"DRIFT: {OUT_YAZE_4BPP} differs from {OUT_4BPP}", file=sys.stderr)
        return 1
    if OUT_YAZE_PAL.read_bytes() != kit.encode_bgr555_pal(LW_SP4_WORDS):
        print(f"DRIFT: {OUT_YAZE_PAL} differs from LW SP4 palette", file=sys.stderr)
        return 1
    if OUT_SP1_PAL.read_bytes() != kit.encode_bgr555_pal(SP1_WORDS):
        print(f"DRIFT: {OUT_SP1_PAL} differs from LW SP1 palette", file=sys.stderr)
        return 1
    print(f"OK: {OUT_4BPP} ({len(actual_4bpp)} B) + Yaze editable kit bit-exact and guardrails clean")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify compiled .4bpp and all Yaze editable artifacts match")
    parser.add_argument("--from-builtin", action="store_true", help="Regenerate .4bpp and Yaze editable artifacts from built-in Capcom V3 grids")
    parser.add_argument("--from-png", type=Path, default=None, help="Repack .4bpp and Yaze .bin from an edited 128x64 / 128x72 PNG")
    parser.add_argument("--from-yaze-4bpp", type=Path, default=None, help="Repack .4bpp and editable PNG from an edited 4096 B Yaze .bin")
    parser.add_argument("--preview", type=Path, default=None, help="Optional 4x verification preview PNG output path")
    args = parser.parse_args(argv)

    if args.check:
        rc = check_sync()
        if rc == 0 and args.preview is not None:
            render_preview(OUT_4BPP.read_bytes(), args.preview)
        return rc

    if args.from_png is not None:
        sheet = kit.decode_editable_png(args.from_png, SHEET_HEIGHT, primary_strip_palette())
        raw = kit.sheet_to_compiled_4bpp(sheet, BLOCK_MAP, compiled_bytes=COMPILED_BYTES, strict_gutters=True)
    elif args.from_yaze_4bpp is not None:
        sheet = kit.decode_yaze_4bpp_sheet(args.from_yaze_4bpp.read_bytes(), expected_height=SHEET_HEIGHT)
        raw = kit.sheet_to_compiled_4bpp(sheet, BLOCK_MAP, compiled_bytes=COMPILED_BYTES, strict_gutters=True)
    else:
        raw = build_4bpp_bytes(use_builtin=args.from_builtin)

    write_all_outputs(raw)
    if args.preview is not None:
        render_preview(raw, args.preview)
    print(f"Wrote {OUT_4BPP} ({len(raw)} B) and Yaze editable kit under {EDIT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
