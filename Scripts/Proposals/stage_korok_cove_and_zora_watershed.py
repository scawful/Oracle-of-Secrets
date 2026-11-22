#!/usr/bin/env python3
"""Reversible Regional Stager for Korok Cove (KC-1), Sea Zora Watershed Fixes,
and SW $A4 Twin Sandbars Early Gust Jar Islet.

Stages onto a PRIVATE copy of an editable OOSOW192 rev5 base ROM:
  A. Korok Cove KC-1 (SW $81/$82/$89/$8A):
     - Bank $45 palettes: Main $0A, Aux1 $25, Aux2 $26, Anim $10 via free pset $18.
     - OOSG World-2 bindings: Slot 3 = $E9 (preserves 6 live $3D locals),
       Slot 5 = $E8, plus 42 conflict-free Tile16 definitions.
     - Replaces harsh vanilla 0x2CD Zora rapids with calm spring pool (0x2C3)
       + lotus blossoms/lily-pad stepping chain.
     - Upgrades both main wooden bridges to Minish Horizontal Log Bridges.
     - Sculpts barren NE $82 plateau with 4x4 Golden Acorn Wind-Seed Shrine,
       amber lanterns, clover canopies, and sunlit wind-blossom courtyard;
       closes dead $82 <-> $83 east cliff seam.
     - Sculpts SE $8A terrace with 2x2 Hollow Tree-Stump nook, Deepwood
       ivy-stone Garrison transition plinths, timber overlook deck, and
       lakeside timber pier + water ladder.
     - Preserves all 5 live 0xF1 Koroks, Exit $0182, $AD return, $B9 stair,
       $8A <-> $8B (11t water highway), and $8A <-> $92 (8t Wisdom outflow).
     - Adds 4x 0x77 Deku Flowers (ph1 & ph2 parity) on verified walkable ground.
  B. Sea Zora Watershed (ZERO tile/layout edits to locked SW $90/$98!):
     - Fixes SW $90/$98 ph2 Night sprite parity (copies ph1 2x 0xB8 Sea Zoras).
     - Fixes all 31 Zora Coast/Quay seam errors strictly on $A0 y=0..2,
       $A1 y=0..2, and $99 (0,30) with zero writes to locked $90/$98.
     - Removes $99 x=31 29-tile 0xC80 sea-fence, cleans $9A y=31 warnings,
       polishes $9A C-lagoon, curves boxy $A1 headland with Loom Beach diagonal
       water-edge grammar, adds ph1/ph2 0xB8 Sea Zoras on $99 & $A1 (sprGfx=$8E).
  C. SW $A4 Twin Sandbars (Early Gust Jar Islet):
     - Sculpts organic curved Loom Beach Twin Sandbars separated by a calm
       deep-water strait (0 border warnings vs $A3/$A5/$AC).
     - Places 0x52 (Sprite_Collectible -> Early Gust Jar $4D) on West Islet
       and 0xAD (Sprite_LilyPad) in the central strait (ph1 & ph2 parity).

Safety Guardrails:
  - Strictly refuses live `.yazeproj`, shared `Roms/`, `DevBuilds/`, or
    `base_rom*.sfc` targets (exit code 3).
  - Never modifies Bank $47 or Bank $5D ($5DC000..$5DDFFF Graveyard sheets).
  - Explicitly asserts locked SW $90/$98 map grids remain byte-for-byte identical.
  - Supports `--mode apply`, `--mode revert` (exact SHA-256 round-trip via
    compare-and-swap receipt), and `--check`.
  - Optional `--inject-bank23-preview` packs gE8/gE9 into Bank $62:F000
    (PC 0x317000, disjoint from Sky's $62:A000..$62:DC00) for native z3ed renders.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Tools", "Scripts/Generate", "Scripts/Proposals"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_overworld_seams as cos  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import install_sky_cloud_cliffs_kit as sky_kit  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import lz2  # noqa: E402
import sheet_codec  # noqa: E402
import stage_sky_islands_overworld as sky_stage  # noqa: E402

DEFAULT_CATALOG = ROOT / "Data" / "graphics" / "korok_cove" / "korok_cove_kit_catalog.json"
DEFAULT_Z3ED = "/Users/scawful/.local/bin/z3ed"

BANK47_PC_START = 0x238000
BANK47_PC_END = 0x240000
BANK5D_GUARD_START = 0x2EC000  # $5D:C000..$5D:DFFF Graveyard/Church/Bean-Vendor sheets
BANK5D_GUARD_END = 0x2EE000
BANK23_B_PC = 0x11FD00
BANK23_H_PC = 0x11FE00
BANK23_L_PC = 0x11FF00
KOROK_PREVIEW_BANK62_SNES = 0x62F000  # PC 0x317000..0x317FFF (4 KiB; disjoint from Sky $62:A000..$62:DC00!)

KOROK_MAPS = (0x81, 0x82, 0x89, 0x8A)
LOCKED_SEA_ZORA_MAPS = (0x90, 0x98)
EDITED_MAPS = (0x81, 0x82, 0x89, 0x8A, 0x99, 0x9A, 0xA0, 0xA1, 0xA4)

# Preserved Korok Cove landmarks & sprites
LIVE_KOROK_COORDS = ((11, 30), (17, 34), (23, 46), (40, 38), (51, 37))
DEKU_FLOWER_COORDS = (
    (21, 16),  # NW $81 upper meadow across from NE bridge
    (40, 18),  # NE $82 Wind-Seed Shrine west lawn
    (24, 35),  # SW $89 bridge approach clearing
    (46, 46),  # SE $8A terrace south overlook above spring pool
)

# Loom Beach verified coastal grammar (from OW $3B/$3C)
T_DEEP = 0x2C3
T_SHALLOW = 0x2BC
T_SAND = 0xC82
T_GRASS = 0x034
T_CLIFF_WALL = 0x0D5
T_CLIFF_CREST = 0x0CB
T_CLIFF_CORNER = 0x0C8
T_CLIFF_FACE = 0x0C9
T_SEA_ROCK = 0xC80
T_REEF_L = 0x387
T_REEF_R = 0xC7C
T_SHELL = 0xC76
T_PEBBLE = 0xC6F

# Shallow-to-deep edges
T_SD_NW = 0x2D8
T_SD_N = 0x2D9
T_SD_NE = 0x2D7
T_SD_W = 0x2F5
T_SD_E = 0x2DD
T_SD_SW = 0x2DA
T_SD_S = 0x2F6
T_SD_SE = 0xB12
T_SD_SW_DIAG = 0xB13

# Sand-to-shallow shore edges & Loom Beach rounded corners (verified from live $A4 & OW $3B/$3C)
T_SS_NW = 0xB09
T_SS_N = 0xC90
T_SS_NE_L = 0xC91
T_SS_NE_R = 0xC92
T_SS_W = 0xB14
T_SS_E = 0xAFF
T_SS_SW_L = 0xB0E
T_SS_SW_R = 0xB07
T_SS_SW_IN = 0xB0E
T_SS_S = 0xB10
T_SS_SE_L = 0xB0F
T_SS_SE_R = 0xB08
T_SS_SE_IN = 0xB08

# Coconut palms (Loom Beach 2x4 tall & 2x2 bush)
PALM_TALL_2X4 = (
    (0xCDB, 0xC9B),
    (0xCA2, 0xCAB),
    (0xCA3, 0xCAC),
    (0xCFF, 0xCA5),
)
PALM_BUSH_2X2 = (
    (0xC74, 0xC75),
    (0xC7E, 0xC7F),
)


def _hex(val: str | int) -> int:
    return int(val, 0) if isinstance(val, str) else int(val)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _snes_to_pc(snes: int) -> int:
    return ((snes & 0x7F0000) >> 1) | (snes & 0x7FFF)


def assert_safe_target_rom(path: Path) -> None:
    resolved = path.resolve()
    text = str(resolved)
    name = resolved.name
    if (
        ".yazeproj" in text
        or "/Roms/" in text
        or resolved.parent.name == "Roms"
        or "DevBuilds" in text
        or name.startswith("base_rom")
        or text.startswith("/Users/scawful/src/hobby/oracle-of-secrets/")
    ):
        print(
            f"ERROR: Refusing to modify protected/live/shared ROM target: {resolved}\n"
            "Write only to a private scratch/tmp copy.",
            file=sys.stderr,
        )
        sys.exit(3)


def _stamp_2d(grid: list[list[int]], x0: int, y0: int, pattern: list[list[int]] | tuple[tuple[int, ...], ...]) -> None:
    for dy, row in enumerate(pattern):
        for dx, tid in enumerate(row):
            if tid is not None:
                grid[y0 + dy][x0 + dx] = tid


def _build_korok_cove_grids(
    orig: dict[int, list[list[int]]],
    catalog: dict[str, Any],
) -> dict[int, list[list[int]]]:
    fp = catalog["footprints"]
    shrine = [[_hex(c) for c in row] for row in fp["KOROK_SHRINE_4x4"]]
    stump = [[_hex(c) for c in row] for row in fp["KOROK_STUMP_2x2"]]
    lb = {k: _hex(v) for k, v in fp["KOROK_LOG_BRIDGE_ROW"].items()}
    pr = {k: _hex(v) for k, v in fp["KOROK_PIER"].items()}
    pp = {k: _hex(v) for k, v in fp["KOROK_PROPS"].items()}

    g81 = [row[:] for row in orig[0x81]]
    g82 = [row[:] for row in orig[0x82]]
    g89 = [row[:] for row in orig[0x89]]
    g8A = [row[:] for row in orig[0x8A]]

    # 1. Replace harsh 0x2CD Zora rapids across all 4 Korok maps with calm spring pool (0x2C3)
    for g in (g81, g82, g89, g8A):
        for y in range(32):
            for x in range(32):
                if g[y][x] == 0x2CD:
                    g[y][x] = T_DEEP

    # 2. Match dead $82 <-> $83 east cliff corner ($83 (0,0)=0x2B9 solid, (0,1)=0x2C0 TL=solid/BL=walk -> 0x001 TR=solid/BR=walk; edge_guard also blocks E)
    g82[0][31] = T_CLIFF_WALL
    g82[1][31] = 0x001

    # 3. Upgrade main horizontal bridge connecting NW $81 <-> NE $82 (y=15..17)
    #    Check live $81 x=27..31 and $82 x=0..4 where A4B/A4A/A43 sit!
    for x in range(26, 32):
        if g81[15][x] == 0xA4B:
            g81[15][x] = lb["top"]
        if g81[16][x] == 0xA4A:
            g81[16][x] = lb["arch_l"] if (x == 26 or g81[16][x - 1] != 0xA4A and g81[16][x - 1] != lb["deck"] and g81[16][x - 1] != lb["arch_l"]) else lb["deck"]
        if g81[17][x] == 0xA43:
            g81[17][x] = lb["bot"]
    for x in range(0, 6):
        if g82[15][x] == 0xA4B:
            g82[15][x] = lb["top"]
        if g82[16][x] == 0xA4A:
            g82[16][x] = lb["arch_r"] if (x + 1 < 32 and g82[16][x + 1] != 0xA4A) else lb["deck"]
        if g82[17][x] == 0xA43:
            g82[17][x] = lb["bot"]

    # 4. Sculpt barren NE $82 plateau (x=5..20, y=15..19) into Wind-Seed Shrine Sanctuary
    #    4x4 Golden Acorn Shrine centered at x=11..14, y=15..18
    _stamp_2d(g82, 11, 15, shrine)
    # Amber lanterns flanking Shrine doorway porch
    g82[18][10] = pp["lantern"]
    g82[18][15] = pp["lantern"]
    # Lush clover canopies framing back corners
    g82[15][9] = pp["clover_canopy"]
    g82[15][16] = pp["clover_canopy"]
    # Sunlit Wind-Crest threshold & stepping-stone courtyard right in front of Shrine (y=19, walkable!)
    g82[19][12] = pp["wind_crest"]
    g82[19][13] = pp["wind_crest"]
    for x in (10, 11, 14, 15):
        g82[19][x] = pp["mossy_pave"]
    # Breathable stepping stones from bridge (x=5, y=16) across west lawn to Shrine & Deku Flower (8,18)
    for x, y in ((6, 16), (7, 16), (8, 16), (9, 17), (9, 18), (9, 19)):
        g82[y][x] = pp["step_stone"]
    # Wind-blossom wildflower accents on east & west lawn margins (all walkable!)
    for x, y in ((6, 18), (7, 19), (17, 16), (18, 17), (19, 16), (18, 19), (19, 18)):
        g82[y][x] = pp["wind_blossom"]
    # Warm lantern on east meadow overlook
    g82[15][19] = pp["lantern"]

    # 5. Upgrade FULL SE horizontal bridge ($89 x=28..31 + $8A x=0..4, y=5..7) to Minish Log Bridge!
    for x in range(28, 32):
        if g89[5][x] == 0xA4B:
            g89[5][x] = lb["top"]
        if g89[6][x] == 0xA4A:
            g89[6][x] = lb["arch_l"] if x == 28 else lb["deck"]
        if g89[7][x] == 0xA43:
            g89[7][x] = lb["bot"]
    for x in range(0, 5):
        if g8A[5][x] == 0xA4B:
            g8A[5][x] = lb["top"]
        if g8A[6][x] == 0xA4A:
            g8A[6][x] = lb["arch_r"] if x == 4 else lb["deck"]
        if g8A[7][x] == 0xA43:
            g8A[7][x] = lb["bot"]

    # 6. Sculpt SE $8A Korok Terrace (preserving Korok #4 @(8,6) & #5 @(19,5) with wide clearings!)
    #    2x2 Hollow Tree-Stump Korok Nook at (8..9, 9..10) + lantern at (7,10)
    _stamp_2d(g8A, 8, 9, stump)
    g8A[10][7] = pp["lantern"]
    #    Deepwood Ivy-Stone Garrison Transition Plinths along east ridge facing Garrison $8B
    g8A[3][21] = pp["ivy_plinth_top"]
    g8A[4][21] = pp["ivy_plinth_bot"]
    g8A[7][21] = pp["ivy_plinth_top"]
    g8A[8][21] = pp["ivy_plinth_bot"]
    #    Mossy stone pavers & wind-crest framing east Garrison overlook (walkable!)
    for x, y in ((18, 6), (19, 6), (20, 6), (20, 7), (19, 8)):
        g8A[y][x] = pp["mossy_pave"]
    g8A[6][21] = pp["wind_crest"]
    #    Warm sunlit blossom & stepping-stone meadow trail from bridge to south overlook
    for x, y in ((6, 6), (7, 7), (10, 6), (11, 7), (12, 8), (13, 9), (14, 10), (14, 11), (14, 12)):
        g8A[y][x] = pp["step_stone"]
    for x, y in ((7, 4), (10, 4), (16, 4), (15, 7), (11, 10), (16, 12)):
        g8A[y][x] = pp["wind_blossom"]
    #    Timber Overlook Deck on $8A southern promontory (x=13..16, y=15..16, walkable!),
    #    leaving (14,14) clean 0x034 walkable for Deku Flower #4!
    for x in (13, 14, 15, 16):
        g8A[15][x] = pr["deck"]
        g8A[16][x] = pr["deck"]
    g8A[14][12] = pp["lantern"]
    g8A[14][16] = pp["lantern"]
    #    Lakeside Timber Pier + Water Ladder sitting directly in calm SE spring lagoon ($8A x=20..23, y=15..16)
    #    (strictly north of the y=18..28 Garrison water highway so the 11t swim lane stays 100% open!)
    for x in (20, 21, 22, 23):
        g8A[15][x] = pr["deck"]
        g8A[16][x] = pr["post"] if x == 22 else pr["edge_s"]

    # 7. Calm Spring Pool Lotus Blossoms & Floating Lily-Pad Stepping Chain
    #    SE $8A west calm spring pool (x=2..8, y=14..19) & lower lagoon (y=20..22)
    for x, y, tid in (
        (3, 15, pp["lotus_pair"]),
        (6, 15, pp["lotus_bloom"]),
        (4, 17, pp["lily_step"]),
        (5, 17, pp["lily_step"]),
        (7, 18, pp["carved_lily"]),
        (3, 19, pp["lotus_bloom"]),
        (11, 20, pp["lotus_pair"]),
        (15, 20, pp["carved_lily"]),
        (18, 21, pp["lotus_bloom"]),
        (21, 20, pp["lotus_pair"]),
    ):
        if g8A[y][x] == T_DEEP:
            g8A[y][x] = tid

    #    NE $82 calm water pool lotus accents (strictly on open 0x2C3 cells)
    for x, y, tid in (
        (5, 12, pp["lotus_pair"]),
        (10, 12, pp["lotus_bloom"]),
        (18, 12, pp["carved_lily"]),
        (25, 13, pp["lotus_pair"]),
        (26, 17, pp["lotus_bloom"]),
        (12, 28, pp["lotus_pair"]),
        (18, 28, pp["lotus_bloom"]),
    ):
        if g82[y][x] == T_DEEP:
            g82[y][x] = tid

    # 8. SW $89 X182 Arrival Sanctuary Dressing (preserving X182 @(9.875,30.5) & $AD return x=8..11, y=30..31!)
    #    Lotus blossoms framing the arrival pool (y=27..28) + lantern & blossom path along y=31 bank
    for x, y, tid in (
        (13, 27, pp["lotus_pair"]),
        (16, 28, pp["lotus_bloom"]),
        (19, 28, pp["carved_lily"]),
    ):
        if g89[y][x] == T_DEEP:
            g89[y][x] = tid
    g89[31][14] = pp["wind_blossom"]
    g89[31][17] = pp["step_stone"]
    g89[31][18] = pp["step_stone"]
    g89[31][21] = pp["wind_blossom"]
    #    SW $89 mid-clearing accents (north of Korok #3 @(23,46), east of Korok #2 @(17,34))
    g89[5][22] = pp["lantern"]
    for x, y in ((22, 3), (23, 4), (25, 4), (26, 5), (27, 6), (28, 6)):
        if g89[y][x] == T_GRASS:
            g89[y][x] = pp["step_stone"] if (x + y) % 2 == 0 else pp["wind_blossom"]

    # 9. NW $81 Upper Meadow Dressing (preserving $B9 stair @(20,22..24) & Korok #1 @(11,30)!)
    for x, y in ((19, 15), (20, 17), (22, 17), (23, 16), (24, 16)):
        if g81[y][x] == T_GRASS:
            g81[y][x] = pp["step_stone"] if y == 16 else pp["wind_blossom"]
    if g81[14][23] == T_GRASS:
        g81[14][23] = pp["lantern"]
    for x, y, tid in ((10, 14, pp["lotus_pair"]), (12, 16, pp["lotus_bloom"]), (28, 12, pp["carved_lily"])):
        if g81[y][x] == T_DEEP:
            g81[y][x] = tid

    # Preserve exact open channels $8A <-> $8B (x=31, y=18..28) & $8A <-> $92 (x=16..23, y=31)
    for y in range(18, 29):
        assert g8A[y][31] == orig[0x8A][y][31], f"Altered $8A<->$8B channel at y={y}!"
    for x in range(16, 24):
        assert g8A[31][x] == orig[0x8A][31][x], f"Altered $8A<->$92 outflow at x={x}!"
    # Preserve $AD return (x=8..11, y=30..31) on $89
    for y in (30, 31):
        for x in range(8, 12):
            assert g89[y][x] == orig[0x89][y][x], f"Altered $AD return at $89 ({x},{y})!"

    return {0x81: g81, 0x82: g82, 0x89: g89, 0x8A: g8A}


def _build_sea_zora_grids(orig: dict[int, list[list[int]]]) -> dict[int, list[list[int]]]:
    g99 = [row[:] for row in orig[0x99]]
    g9A = [row[:] for row in orig[0x9A]]
    gA0 = [row[:] for row in orig[0xA0]]
    gA1 = [row[:] for row in orig[0xA1]]
    gA2 = orig[0xA2]  # read-only neighbor reference

    # --- SW $99 (Sea Zora Quay) ---
    # 1. Fix $98 <-> $99 (0, 30) walkable_into_solid error ($98 (31,30) is locked 0x1EA solid)
    g99[30][0] = T_CLIFF_WALL
    # 2. Remove the 29-tile vertical 0xC80 sea-fence on $99 x=31 (y=1..29) -> open sea 0x2C3!
    #    Keep y=0 (0xC80) and y=30..31 (0xC80) matching $9A x=0 exactly!
    for y in range(1, 30):
        g99[y][31] = T_DEEP
    #    Soften blocky NE corner 0xC80 clump (x=26..30, y=0..2) into open sea + natural reef rock pair
    for y in range(1, 3):
        for x in range(26, 31):
            if g99[y][x] == T_SEA_ROCK:
                g99[y][x] = T_DEEP
    g99[2][28] = T_REEF_L
    g99[2][29] = T_REEF_R
    #    Natural reef rock pair south of dock framing open bay toward $9A
    g99[27][28] = T_REEF_L
    g99[27][29] = T_REEF_R

    # --- SW $9A (C-Island Pearl Lagoon) ---
    # 1. Clean all 11 $9A <-> $A2 south border warning tiles ($9A y=31) to match $A2 y=0 exact class
    for x in range(32):
        if gA2[0][x] == T_SEA_ROCK:
            g9A[31][x] = T_SEA_ROCK
        elif gA2[0][x] == T_DEEP:
            g9A[31][x] = T_DEEP
    # 2. Polish C-Island beaches with Loom Beach shells, pebbles, tall coconut palm & lagoon reef pair
    if g9A[11][10] == T_SAND and g9A[12][10] == T_SAND:
        _stamp_2d(g9A, 8, 9, PALM_BUSH_2X2)
    for x, y, tid in (
        (11, 13, T_SHELL),
        (18, 13, T_SHELL),
        (21, 12, T_PEBBLE),
        (9, 23, T_SHELL),
        (13, 24, T_PEBBLE),
    ):
        if g9A[y][x] == T_SAND:
            g9A[y][x] = tid
    # Natural reef rock pair guarding the C-lagoon east mouth (in deep water)
    if g9A[19][22] == T_DEEP and g9A[19][23] == T_DEEP:
        g9A[19][22] = T_REEF_L
        g9A[19][23] = T_REEF_R

    # --- Wide SW $A0/$A1 (Zora Coast) — ZERO writes to locked $90/$98! ---
    # 1. Fix ALL 26 $98 <-> $A0 seam errors + OW $27 <-> $A0 (0,0) error strictly on $A0 y=0..2:
    #    - (0,0)  = 0x1C2 (walk,walk,solid,solid) matches $98 (0,31)=0x11C AND OW $27 (31,0)=0x1C2!
    #    - (10,0) = 0x0B0 (walk,solid,walk,solid) matches $98 (10,31)=0x2AB (BL=walk, BR=solid)!
    #    - y=0 rest = 0x034 walkable grass matching $98 y=31 walkable bottom edge!
    #    - y=1: cliff crest 0x0CB (with 0x0D5 at x=0..1 matching OW $27 cliff; open 0x034 road x=11..16!)
    #    - y=2: cliff face 0x0C9 (with 0x0D5 at x=0..1; open 0x034 road x=11..16!)
    for x in range(32):
        if x == 0:
            gA0[0][x] = 0x1C2
        elif x == 10:
            gA0[0][x] = 0x0B0
        else:
            gA0[0][x] = T_GRASS
        if 11 <= x <= 16:
            gA0[1][x] = T_GRASS
            gA0[2][x] = T_GRASS
        elif x <= 1:
            gA0[1][x] = T_CLIFF_WALL
            gA0[2][x] = T_CLIFF_WALL
        else:
            gA0[1][x] = T_CLIFF_CREST
            gA0[2][x] = T_CLIFF_FACE

    # 2. Fix ALL 4 $99 <-> $A1 seam errors strictly on $A1 y=0..2, x=0..3 + $A1 (31,1) vs $A2 (0,1):
    for x in range(4):
        gA1[0][x] = T_GRASS
        gA1[1][x] = T_CLIFF_CORNER if x == 3 else T_CLIFF_CREST
        gA1[2][x] = T_CLIFF_CORNER if x == 3 else T_CLIFF_FACE
    gA1[1][31] = T_DEEP

    # 3. Tighten boxy $A1 shallow-water outer bulge (y=3..6, x=14..24) into a crisp curved Loom Beach cove
    #    while preserving $A1's existing dry sand spit at y=7..9 (x=17..20) 100% intact!
    for y in range(3, 7):
        for x in range(11, 26):
            if gA1[y][x] in (T_SHALLOW, T_SD_N, T_SD_NW, T_SD_NE, T_SD_W, T_SD_E, T_SD_S, T_SD_SW, T_SD_SE, 0x2DB, 0x2DC, 0xB04, 0xD09):
                gA1[y][x] = T_DEEP
    #    Rebuild clean diagonal shallow apron closely hugging the y=7..9 sand spit
    cove_shallow = (
        (11, 6, T_SD_N), (12, 6, T_SD_N), (13, 6, T_SD_N), (14, 6, T_SD_N),
        (15, 6, T_SD_NW), (16, 5, T_SD_NW), (17, 5, T_SD_N), (18, 5, T_SD_N),
        (19, 5, T_SD_N), (20, 5, T_SD_N), (21, 5, T_SD_NE),
        (16, 6, T_SHALLOW), (17, 6, T_SHALLOW), (18, 6, T_SHALLOW), (19, 6, T_SHALLOW),
        (20, 6, T_SHALLOW), (21, 6, T_SHALLOW), (22, 6, T_SD_NE),
        (22, 7, T_SHALLOW), (23, 7, T_SD_NE),
    )
    for x, y, tid in cove_shallow:
        gA1[y][x] = tid
    #    Natural reef rock pairs out in the clean open bay
    gA1[3][17] = T_REEF_L
    gA1[3][18] = T_REEF_R
    gA1[4][24] = T_REEF_L
    gA1[4][25] = T_REEF_R
    #    Coastal shells & pebbles along $A1 sunlit beach overlooking the cove
    for x, y, tid in ((14, 10, T_SHELL), (19, 11, T_PEBBLE), (18, 8, T_SHELL)):
        if gA1[y][x] in (T_SAND, T_GRASS):
            gA1[y][x] = tid

    return {0x99: g99, 0x9A: g9A, 0xA0: gA0, 0xA1: gA1}


def _build_a4_twin_sandbars_grid(orig: dict[int, list[list[int]]]) -> list[list[int]]:
    """Sculpt SW $A4 (Twin Sandbars — Early Gust Jar Islet) with Loom Beach
    diagonal coastal grammar, palms, shells, calm central strait for Lily Pad $AD,
    and 0 border warnings against $A3, $A5, and $AC."""
    g = [[T_DEEP for _ in range(32)] for _ in range(32)]

    # 1. Exact border parity with $A3 (x=0), $A5 (x=31), $AC (y=31), and $9C north edge (y=0)
    for x in range(32):
        g[0][x] = T_SEA_ROCK
    # Match $A3 x=31 right-edge class (y=0 solid C80; y=1 & y=30 C7C right-edge is deep_water -> 2C3!)
    # Match $A5 x=0 left-edge class (y=0,1,31 solid C80; y=30 387 left-edge is deep_water -> 2C3!)
    g[1][31] = T_SEA_ROCK
    g[31][31] = T_SEA_ROCK
    # Match $AC y=0 top-edge class (x=0 387, x=1 C7C, x=30 387)
    g[31][0] = T_REEF_L
    g[31][1] = T_REEF_R
    g[31][30] = T_REEF_L
    # Scatter natural north reef pairs along y=2 (well inside $A4, framing the sky horizon)
    for x in (4, 10, 16, 22):
        g[2][x] = T_REEF_L
        g[2][x + 1] = T_REEF_R

    # 2. Helper to paint a sculpted Loom Beach oval/diagonal sandbar islet:
    #    outer shallow-to-deep ring + shallow apron + curved sand-to-shallow rim + dry sand core
    def paint_islet(
        cx: float, cy: float, rx_sand: float, ry_sand: float, tilt: float = 0.0
    ) -> None:
        # Classify each cell by smooth elliptical distance (dry sand <= 1.0, shallow <= 1.38)
        sand_mask = [[False] * 32 for _ in range(32)]
        shal_mask = [[False] * 32 for _ in range(32)]
        for y in range(4, 29):
            for x in range(2, 30):
                dx = (x - cx) + tilt * (y - cy)
                dy = y - cy
                d_sand = (dx / rx_sand) ** 2 + (dy / ry_sand) ** 2
                d_shal = (dx / (rx_sand + 1.45)) ** 2 + (dy / (ry_sand + 1.45)) ** 2
                if d_sand <= 1.0:
                    sand_mask[y][x] = True
                    shal_mask[y][x] = True
                elif d_shal <= 1.0:
                    shal_mask[y][x] = True

        # Layer 1: Shallow apron & shallow-to-deep rim tiles
        for y in range(4, 29):
            for x in range(2, 30):
                if not shal_mask[y][x]:
                    continue
                n = shal_mask[y - 1][x]
                s = shal_mask[y + 1][x]
                w = shal_mask[y][x - 1]
                e = shal_mask[y][x + 1]
                if n and s and w and e:
                    g[y][x] = T_SHALLOW
                elif not n and not w:
                    g[y][x] = T_SD_NW
                elif not n and not e:
                    g[y][x] = T_SD_NE
                elif not s and not w:
                    g[y][x] = T_SD_SW
                elif not s and not e:
                    g[y][x] = T_SD_SE
                elif not n:
                    g[y][x] = T_SD_N
                elif not s:
                    g[y][x] = T_SD_S
                elif not w:
                    g[y][x] = T_SD_W
                elif not e:
                    g[y][x] = T_SD_E
                else:
                    g[y][x] = T_SHALLOW

        # Layer 2: Dry sand core & Loom Beach diagonal sand-to-shallow shore tiles
        for y in range(4, 29):
            for x in range(2, 30):
                if not sand_mask[y][x]:
                    continue
                n = sand_mask[y - 1][x]
                s = sand_mask[y + 1][x]
                w = sand_mask[y][x - 1]
                e = sand_mask[y][x + 1]
                if n and s and w and e:
                    g[y][x] = T_SAND
                elif not n and not w:
                    g[y][x] = T_SS_NW
                elif not n and not e:
                    g[y][x] = T_SS_NE_L
                elif not s and not w:
                    g[y][x] = T_SS_SW_L
                elif not s and not e:
                    g[y][x] = T_SS_SE_R
                elif not n:
                    g[y][x] = T_SS_N
                elif not s:
                    g[y][x] = T_SS_S
                elif not w:
                    g[y][x] = T_SS_W
                elif not e:
                    g[y][x] = T_SS_E
                else:
                    g[y][x] = T_SAND

    # West Islet (Gust Jar Sandbar): slightly north-west, gentle organic tilt, wide dry center @(9,16)
    paint_islet(cx=8.2, cy=15.2, rx_sand=3.6, ry_sand=5.6, tilt=-0.12)
    # East Islet (Lily-Pad Landing Sandbar): shifted south-east for asymmetric natural island feel
    paint_islet(cx=23.6, cy=17.4, rx_sand=3.7, ry_sand=5.8, tilt=0.14)

    # Guarantee calm deep-water central strait at x=15..17, y=13..20 for Rideable Lily Pad ($AD @(16,16))
    for y in range(13, 21):
        for x in (15, 16, 17):
            g[y][x] = T_DEEP

    # Guarantee clear dry sand clearing around Early Gust Jar ($52 @(9,16))
    for y in range(15, 18):
        for x in range(8, 11):
            g[y][x] = T_SAND

    # Tall Coconut Palm on NW crown of West Islet (x=6..7, y=11..14)
    _stamp_2d(g, 6, 11, PALM_TALL_2X4)
    # 2x2 Coastal Bush Palm on SE crest of East Islet (x=24..25, y=18..19)
    _stamp_2d(g, 24, 18, PALM_BUSH_2X2)
    # Tall Coconut Palm on NE crown of East Islet (x=23..24, y=13..16)
    _stamp_2d(g, 23, 13, PALM_TALL_2X4)

    # Seashells & shoreline pebbles (strictly on open dry sand, away from (9,16) Gust Jar spot!)
    for x, y, tid in (
        (9, 13, T_SHELL),
        (7, 18, T_SHELL),
        (10, 18, T_PEBBLE),
        (22, 17, T_SHELL),
        (22, 20, T_PEBBLE),
        (25, 16, T_SHELL),
    ):
        if g[y][x] == T_SAND:
            g[y][x] = tid

    # Natural reef rock pairs framing the north & south approaches to the strait
    g[8][15] = T_REEF_L
    g[8][16] = T_REEF_R
    g[25][15] = T_REEF_L
    g[25][16] = T_REEF_R

    return g


def _write_watershed_map32_planes(
    rom: bytearray,
    ctx: cos.OverworldContext,
    tables: dict[str, int],
    new_grids: dict[int, list[list[int]]],
) -> dict[str, Any]:
    """Compress and write edited maps into OOSOW192 Map32 tables cleanly,
    coexisting with other Map32 stagers (e.g. Sky Islands) inside Bank $4B."""
    edit_set = set(new_grids.keys())
    hi_base = tables["map32_high"]
    lo_base = tables["map32_low"]

    used_t32: set[int] = set()
    other_bytes: set[int] = set()
    reclaim_runs: list[tuple[int, int]] = []

    for m in range(ctx.capacity):
        for key in ("map32_high", "map32_low"):
            ptr = ctp.read_u24(rom, tables[key] + m * 3)
            if not ptr:
                continue
            pc_off = ctp.snes_to_pc(ptr)
            ln = sky_stage._lz2_stream_len(rom, pc_off)
            if m in edit_set:
                reclaim_runs.append((pc_off, ln))
            else:
                for b in range(pc_off, pc_off + ln):
                    other_bytes.add(b)
        if m not in edit_set:
            p_hi = ctp.read_u24(rom, hi_base + m * 3)
            p_lo = ctp.read_u24(rom, lo_base + m * 3)
            if p_hi and p_lo:
                d_hi = ctp.lz2_decompress_ow(rom, ctp.snes_to_pc(p_hi), max_output=256)
                d_lo = ctp.lz2_decompress_ow(rom, ctp.snes_to_pc(p_lo), max_output=256)
                for idx in range(min(256, len(d_hi), len(d_lo))):
                    used_t32.add((d_hi[idx] << 8) | d_lo[idx])

    m32_table = list(ctx.map32_table)
    m32_lookup: dict[tuple[int, int, int, int], int] = {}
    for idx, q in enumerate(m32_table):
        m32_lookup.setdefault(q, idx)
    free_t32 = [idx for idx in range(len(m32_table)) if idx not in used_t32]

    blocked_bytes = set(other_bytes)
    free_pool: list[list[int]] = []
    for pc_off, ln in sorted(reclaim_runs):
        if not any(b in blocked_bytes for b in range(pc_off, pc_off + ln)):
            free_pool.append([pc_off, ln])
            blocked_bytes.update(range(pc_off, pc_off + ln))
    # Harvest all maximal unreferenced spans in Bank $4B (PC 0x258000..0x260000),
    # fitting cleanly alongside both earlier staged tail maps and top-of-bank LW pads.
    b4b_gaps = sky_stage._harvest_unreferenced_spans(blocked_bytes, 0x258000, 0x260000)
    b4b_free_start = b4b_gaps[0][0] if b4b_gaps else 0x260000
    free_pool.extend(b4b_gaps)

    def alloc_stream(comp: bytes) -> tuple[int, int]:
        ln = len(comp)
        for slot in free_pool:
            if slot[1] >= ln:
                pc_dst = slot[0]
                slot[0] += ln
                slot[1] -= ln
                bank = 0x80 + (pc_dst // 0x8000)
                snes = (bank << 16) | (0x8000 | (pc_dst & 0x7FFF))
                return pc_dst, snes
        raise RuntimeError(f"Exhausted Map32 atlas free pool for {ln}-byte compressed plane")

    new_t32_count = 0
    stream_stats: dict[str, int] = {}
    for m_id in sorted(new_grids.keys()):
        grid = new_grids[m_id]
        hi_bytes = bytearray(256)
        lo_bytes = bytearray(256)
        for idx in range(256):
            tx0, ty0 = (idx & 15) * 2, (idx >> 4) * 2
            quad = (grid[ty0][tx0], grid[ty0][tx0 + 1], grid[ty0 + 1][tx0], grid[ty0 + 1][tx0 + 1])
            t32 = m32_lookup.get(quad)
            if t32 is None:
                if not free_t32:
                    raise RuntimeError("Exhausted free Map32 slots")
                t32 = free_t32.pop()
                sky_stage._set_map32_entry(rom, t32, quad)
                m32_table[t32] = quad
                m32_lookup[quad] = t32
                new_t32_count += 1
            hi_bytes[idx] = (t32 >> 8) & 0xFF
            lo_bytes[idx] = t32 & 0xFF

        for key, legacy_base, raw_plane in (
            ("map32_high", ctp.MAP32_PTR_HI_PC, bytes(hi_bytes)),
            ("map32_low", ctp.MAP32_PTR_LO_PC, bytes(lo_bytes)),
        ):
            comp = sky_stage._lz2_compress_ow(raw_plane)
            if ctp.lz2_decompress_ow(comp, 0, max_output=256) != raw_plane:
                raise RuntimeError(f"Map 0x{m_id:02X} {key} LZ2 round-trip mismatch")
            pc_dst, snes_ptr = alloc_stream(comp)
            rom[pc_dst : pc_dst + len(comp)] = comp
            sky_stage._write_u24(rom, tables[key] + m_id * 3, snes_ptr)
            if m_id < 160:
                sky_stage._write_u24(rom, legacy_base + m_id * 3, snes_ptr)
            stream_stats[f"0x{m_id:02X}_{key}"] = len(comp)

    return {"new_map32_entries": new_t32_count, "compressed_bytes": stream_stats, "b4b_free_start": f"0x{b4b_free_start:06X}"}


def _inject_korok_bank23_preview(out: bytearray) -> list[str]:
    """Private scratch preview ONLY: LZ2-pack World-2 Korok gE8 & gE9 into Bank $62:F000
    (PC 0x317000..0x317FFF, disjoint from Sky's $62:A000..$62:DC00) and repoint Bank $23."""
    korok_dir = ROOT / "Data" / "graphics" / "korok_cove"
    snes_cursor = KOROK_PREVIEW_BANK62_SNES
    injected: list[str] = []
    for sid in (0xE8, 0xE9):
        txt_path = korok_dir / f"g{sid:02X}.txt"
        raw = sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(txt_path.read_text(encoding="utf-8")))
        comp = lz2.compress(raw)
        dec = lz2.decompress(comp, 0, max_output=0x600)
        dec_bytes = dec[0] if isinstance(dec, tuple) else dec
        if bytes(dec_bytes) != raw:
            raise RuntimeError(f"LZ2 round-trip mismatch for Korok sheet 0x{sid:02X}")
        if (snes_cursor & 0xFFFF) + len(comp) > 0x10000:
            raise RuntimeError(f"Preview Bank $62:F000 overflow at sheet 0x{sid:02X}")
        pc_dst = _snes_to_pc(snes_cursor)
        out[pc_dst : pc_dst + len(comp)] = comp
        out[BANK23_B_PC + sid] = (snes_cursor >> 16) & 0xFF
        out[BANK23_H_PC + sid] = (snes_cursor >> 8) & 0xFF
        out[BANK23_L_PC + sid] = snes_cursor & 0xFF
        injected.append(f"0x{sid:02X}@${snes_cursor:06X}({len(comp)}B)")
        snes_cursor += len(comp)
    return injected


def _apply_sprites_with_z3ed(rom_path: Path, z3ed_bin: str) -> list[dict[str, Any]]:
    """Use z3ed overworld-add-sprite --write so native rev5 actor lists & CRCs stay 100% valid."""
    desired: list[tuple[int, int, int, int, int, str]] = [
        # 1. Locked SW $90/$98 ph2 Night parity (copies ph1 2x 0xB8 Sea Zoras)
        (0x90, 2, 0xB8, 16, 10, "Sea Zora North Night parity"),
        (0x90, 2, 0xB8, 15, 44, "Sea Zora South Night parity"),
        # 2. Korok Cove 4x 0x77 Deku Flowers (ph1 & ph2 parity)
        *[(0x81, ph, 0x77, x, y, f"Korok Deku Flower ph{ph}") for ph in (1, 2) for (x, y) in DEKU_FLOWER_COORDS],
        # 3. SW $99 Sea Zora Quay Dockmaster (ph1 & ph2 parity, near Ferry Stop 1 (23,19))
        (0x99, 1, 0xB8, 21, 18, "Sea Zora Dockmaster Day"),
        (0x99, 2, 0xB8, 21, 18, "Sea Zora Dockmaster Night"),
        # 4. Wide SW $A0/$A1 Zora Coast Watcher (area coord (49,10) = $A1 (17,10), ph1 & ph2 parity)
        (0xA0, 1, 0xB8, 49, 10, "Sea Zora Coast Watcher Day"),
        (0xA0, 2, 0xB8, 49, 10, "Sea Zora Coast Watcher Night"),
        # 5. SW $A4 Twin Sandbars Early Gust Jar ($52) + Rideable Lily Pad ($AD) (ph1 & ph2 parity)
        (0xA4, 1, 0x52, 9, 16, "Early Gust Jar pickup Day"),
        (0xA4, 2, 0x52, 9, 16, "Early Gust Jar pickup Night"),
        (0xA4, 1, 0xAD, 16, 16, "Gust Jar Rideable Lily Pad Day"),
        (0xA4, 2, 0xAD, 16, 16, "Gust Jar Rideable Lily Pad Night"),
    ]
    rom_bytes = rom_path.read_bytes()
    ow = cos.OverworldContext(rom_bytes)
    applied: list[dict[str, Any]] = []
    for screen, phase, spr_id, x, y, label in desired:
        existing = ow.read_sprites(screen, phase)
        if (x, y, spr_id) in existing:
            applied.append({"screen": f"0x{screen:02X}", "phase": phase, "id": f"0x{spr_id:02X}", "x": x, "y": y, "status": "already_present", "label": label})
            continue
        cmd = [
            z3ed_bin, "overworld-add-sprite",
            "--rom", str(rom_path),
            "--screen", f"0x{screen:02X}",
            "--phase", str(phase),
            "--id", f"0x{spr_id:02X}",
            "--x", str(x),
            "--y", str(y),
            "--write", "--format", "json",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if res.returncode != 0:
            raise RuntimeError(f"z3ed overworld-add-sprite failed ({label}): {res.stderr[-500:]}\n{res.stdout[-500:]}")
        applied.append({"screen": f"0x{screen:02X}", "phase": phase, "id": f"0x{spr_id:02X}", "x": x, "y": y, "status": "added", "label": label})
        # Refresh context for idempotency check
        ow = cos.OverworldContext(rom_path.read_bytes())
    return applied


def _compute_diff_runs(before: bytes, after: bytes) -> list[dict[str, Any]]:
    if len(before) != len(after):
        raise ValueError("ROM size changed unexpectedly")
    runs: list[dict[str, Any]] = []
    i = 0
    n = len(before)
    while i < n:
        if before[i] != after[i]:
            start = i
            while i < n and before[i] != after[i]:
                i += 1
            runs.append({
                "offset": start,
                "before": before[start:i].hex(),
                "after": after[start:i].hex(),
            })
        else:
            i += 1
    return runs


def apply_stage(
    rom_path: Path,
    *,
    catalog_path: Path = DEFAULT_CATALOG,
    receipt_path: Path | None = None,
    inject_bank23_preview: bool = False,
    z3ed_bin: str = DEFAULT_Z3ED,
) -> dict[str, Any]:
    assert_safe_target_rom(rom_path)
    before_bytes = rom_path.read_bytes()
    before_sha = _sha256(before_bytes)

    if any(before_bytes[BANK47_PC_START:BANK47_PC_END]):
        raise ValueError("Bank $47 is non-zero; refusing compiled/patched ROM")
    bank5d_before = before_bytes[BANK5D_GUARD_START:BANK5D_GUARD_END]

    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    ow_before = cos.OverworldContext(before_bytes)
    orig_grids = {m: ow_before.screen_grid(m) for m in (EDITED_MAPS + LOCKED_SEA_ZORA_MAPS + (0xA2,))}

    # 1. Install Bank $45 palettes, pset $18, Korok headers ($81/$82/$89/$8A), and 42 Tile16s
    mid_bytes, mismatches, kit_meta = sky_kit.apply_or_check(
        before_bytes, catalog, check_only=False, inject_bank23_preview=False
    )
    if mismatches:
        raise RuntimeError(f"Unexpected mismatches during Korok kit install: {mismatches[:5]}")
    out = bytearray(mid_bytes)

    # 2. Rebind spriteset $8E (Sea Zora, pal $01) on SW $99 and Wide SW $A0/$A1
    capacity, tail_actor_bank, entries_map = lnl.read_native_directory(bytes(out), experimental_page_tile16=True)
    ow_mid = cos.OverworldContext(bytes(out))
    tables = ow_mid.native_tables
    for m in (0x99, 0xA0, 0xA1):
        for k in ("special_sprite_gfx", "special_sprite_gfx_phase1", "special_sprite_gfx_phase2"):
            out[tables[k] + m] = 0x8E
        for k in ("special_sprite_palettes", "special_sprite_palettes_phase1", "special_sprite_palettes_phase2"):
            out[tables[k] + m] = 0x01

    # 3. Build & write Map32 planes for Korok Cove ($81/$82/$89/$8A), Sea Zora ($99/$9A/$A0/$A1), & SW $A4
    new_grids: dict[int, list[list[int]]] = {}
    new_grids.update(_build_korok_cove_grids(orig_grids, catalog))
    new_grids.update(_build_sea_zora_grids(orig_grids))
    new_grids[0xA4] = _build_a4_twin_sandbars_grid(orig_grids)

    # Double-check locked $90/$98 are NOT in new_grids!
    for locked_m in LOCKED_SEA_ZORA_MAPS:
        if locked_m in new_grids:
            raise RuntimeError(f"Refusing to modify locked Sea Zora map 0x{locked_m:02X}!")

    map32_meta = _write_watershed_map32_planes(out, ow_mid, tables, new_grids)

    # 4. Optional private Bank $23 / Bank $62:F000 preview sheet injection
    preview_sheets: list[str] = []
    if inject_bank23_preview:
        preview_sheets = _inject_korok_bank23_preview(out)

    # 5. Re-encode OOSOW192 rev5 directory CRCs
    dir_entries = [(eid, addr, rows) for eid, (addr, rows) in entries_map.items()]
    new_dir = lnl._encode_native_directory(
        bytes(out),
        dir_entries,
        tail_actor_bank=tail_actor_bank,
        capacity=capacity,
        revision=5,
    )
    out[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = new_dir

    # Atomic write before running z3ed native sprite placement
    fd, tmp_name = tempfile.mkstemp(prefix=".korok_stage_", dir=str(rom_path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(out)
        os.replace(tmp_name, rom_path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise

    # 6. Place sprites via z3ed overworld-add-sprite --write (native-save + CRC valid)
    sprites_applied = _apply_sprites_with_z3ed(rom_path, z3ed_bin)

    # 7. Post-stage invariants verification
    after_bytes = rom_path.read_bytes()
    after_sha = _sha256(after_bytes)
    if any(after_bytes[BANK47_PC_START:BANK47_PC_END]):
        raise RuntimeError("Post-stage assertion failed: Bank $47 became non-zero!")
    if after_bytes[BANK5D_GUARD_START:BANK5D_GUARD_END] != bank5d_before:
        raise RuntimeError("Post-stage assertion failed: Bank $5D ($5DC000..$5DDFFF) altered!")
    lnl.read_native_directory(after_bytes, experimental_page_tile16=True)

    ow_after = cos.OverworldContext(after_bytes)
    for locked_m in LOCKED_SEA_ZORA_MAPS:
        if ow_after.screen_grid(locked_m) != orig_grids[locked_m]:
            raise RuntimeError(f"Post-stage assertion failed: locked Sea Zora map 0x{locked_m:02X} grid changed!")
    # Verify all 5 live 0xF1 Koroks preserved in ph1 & ph2
    for ph in (1, 2):
        sprs = set(ow_after.read_sprites(0x81, ph))
        for kx, ky in LIVE_KOROK_COORDS:
            if (kx, ky, 0xF1) not in sprs:
                raise RuntimeError(f"Post-stage assertion failed: lost Korok ({kx},{ky}) on $81 ph{ph}!")

    summary: dict[str, Any] = {
        "mode": "apply",
        "rom": str(rom_path),
        "before_sha256": before_sha,
        "after_sha256": after_sha,
        "kit_meta": kit_meta,
        "map32_meta": map32_meta,
        "preview_sheets": preview_sheets,
        "sprites": sprites_applied,
        "locked_90_98_unchanged": True,
        "bank47_zero": True,
        "bank5d_preserved": True,
    }
    if receipt_path is not None:
        receipt = {
            "schema_version": 1,
            "before_sha256": before_sha,
            "after_sha256": after_sha,
            "diff_runs": _compute_diff_runs(before_bytes, after_bytes),
        }
        receipt_path.parent.mkdir(parents=True, exist_ok=True)
        receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        summary["receipt"] = str(receipt_path)
        summary["diff_run_count"] = len(receipt["diff_runs"])
    return summary


def revert_stage(rom_path: Path, receipt_path: Path) -> dict[str, Any]:
    assert_safe_target_rom(rom_path)
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    cur = bytearray(rom_path.read_bytes())
    cur_sha = _sha256(bytes(cur))
    if cur_sha != receipt["after_sha256"]:
        raise RuntimeError(
            f"Compare-and-swap revert mismatch: ROM sha {cur_sha[:12]} != receipt after_sha {receipt['after_sha256'][:12]}"
        )
    for run in receipt["diff_runs"]:
        off = int(run["offset"])
        bef = bytes.fromhex(run["before"])
        aft = bytes.fromhex(run["after"])
        if bytes(cur[off : off + len(aft)]) != aft:
            raise RuntimeError(f"Compare-and-swap mismatch at PC 0x{off:06X}")
        cur[off : off + len(bef)] = bef
    reverted_sha = _sha256(bytes(cur))
    if reverted_sha != receipt["before_sha256"]:
        raise RuntimeError(
            f"Revert failed to reproduce before_sha256: got {reverted_sha} expected {receipt['before_sha256']}"
        )
    rom_path.write_bytes(cur)
    return {
        "mode": "revert",
        "rom": str(rom_path),
        "reverted_sha256": reverted_sha,
        "restored_runs": len(receipt["diff_runs"]),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True, help="Private target ROM copy")
    ap.add_argument("--mode", choices=("apply", "revert", "check"), default="apply")
    ap.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    ap.add_argument("--receipt", type=Path, default=None)
    ap.add_argument("--inject-bank23-preview", action="store_true")
    ap.add_argument("--z3ed", default=DEFAULT_Z3ED)
    args = ap.parse_args(argv)

    if args.mode == "revert":
        if args.receipt is None:
            ap.error("--mode revert requires --receipt <path>")
        res = revert_stage(args.rom, args.receipt)
        print(json.dumps(res, indent=2))
        return 0

    if args.mode == "check":
        catalog = json.loads(args.catalog.read_text(encoding="utf-8"))
        _, mismatches, meta = sky_kit.apply_or_check(args.rom.read_bytes(), catalog, check_only=True)
        if mismatches:
            print(f"FAIL ({len(mismatches)} kit mismatches):", file=sys.stderr)
            for m in mismatches[:15]:
                print("  -", m, file=sys.stderr)
            return 1
        print(json.dumps({"mode": "check", "status": "PASS", "kit_meta": meta}, indent=2))
        return 0

    res = apply_stage(
        args.rom,
        catalog_path=args.catalog,
        receipt_path=args.receipt,
        inject_bank23_preview=args.inject_bank23_preview,
        z3ed_bin=args.z3ed,
    )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
