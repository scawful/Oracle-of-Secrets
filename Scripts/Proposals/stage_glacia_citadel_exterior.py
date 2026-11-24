#!/usr/bin/env python3
"""Staged ROM patcher for D5 Glacia Citadel $06 Exterior (glacia-citadel-exterior-v1 rev 4).

Lands Scawful's approved D5 Glacia Citadel overworld overhaul onto an unpatched
Rev5 base ROM (e.g., a private copy of Oracle-of-Secrets.yazeproj/rom):
  1. Writes the 3 verified World-0 3BPP sheets directly into Base ROM Bank $23
     (PC 0x11BE3E..0x11D000, pointers in Bank $23 rows $E8/$E9/$F4 -> $A3:xxxx)
     so native Yaze / z3ed rendering matches the repo World-0 OOSG build:
       - 0xE8 (Slot 3 HIGH, copy of 0x3D): Data/graphics/glacia_citadel/glacia_citadel_gE8_slot3.txt
       - 0xE9 (Slot 5 HIGH, copy of 0x2E): Data/graphics/glacia_citadel/glacia_citadel_gE9_slot5.txt
       - 0xF4 (Slot 6 LOW,  copy of 0x3E): Data/graphics/glacia_citadel/glacia_citadel_gF4_slot6.txt
  2. Binds Area $06 custom tile GFX slots 3, 5, 6 -> 0xE8, 0xE9, 0xF4 in BOTH
     legacy PC_ZS_TILE_GFX_ARR (PC 0x1404B0) and OOSOW192 native gfx[0x06]
     (PC 0x230570), resealing OOSOW192 directory CRC cleanly:
       3A 2D 3C FF 37 2E FF 5B  ->  3A 2D 3C E8 37 E9 F4 5B
     Leaves neighboring Snowpeak areas $03/$04/$05/$07 untouched.
  3. Defines 63 previously-unused Tile16 entries (>= 0x800) via z3ed overworld-tile16-define.
  4. Places 171 changed Map16 cells on Area $06 (west plateau 1-tile shift x=3..6 -> x=2..5,
     y=8..31 + full 160px PW tribute Glacia Citadel with PW $07 stone arch & radiant shields).

SAFETY CONTRACT:
  - Dry-run by default (ZERO writes unless --out is explicitly passed).
  - Refuses writing into .yazeproj, Roms/, DevBuilds/, ~/.yaze/, /Applications/, repo source, or --rom (exit 3).
  - Preimage-guarded and idempotent (re-running on an already-staged ROM performs 0 pending ops).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
LIVE_YAZEPROJ = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj")
GFX_DIR = REPO_ROOT / "Data" / "graphics" / "glacia_citadel"

SHEETS_SPEC: tuple[tuple[int, Path], ...] = (
    (0xE8, GFX_DIR / "glacia_citadel_gE8_slot3.txt"),
    (0xE9, GFX_DIR / "glacia_citadel_gE9_slot5.txt"),
    (0xF4, GFX_DIR / "glacia_citadel_gF4_slot6.txt"),
)

sys.path.insert(0, str(REPO_ROOT / "Scripts" / "Build"))
sys.path.insert(0, str(REPO_ROOT / "Scripts" / "Generate"))

import check_tile16_pins as ctp  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import lz2  # noqa: E402
import sheet_codec  # noqa: E402

BANK47_PC_START = 0x238000
BANK47_PC_END = 0x240000
BANK23_B_PC = 0x11FD00
BANK23_H_PC = 0x11FE00
BANK23_L_PC = 0x11FF00
BANK23_ALLOC_START = 0x118000
BANK23_ALLOC_END = 0x11FC00

PC_ZS_TILE_GFX_ARR = 0x140480
AREA_06 = 0x06
GFX06_BEFORE = bytes((0x3A, 0x2D, 0x3C, 0xFF, 0x37, 0x2E, 0xFF, 0x5B))
GFX06_AFTER = bytes((0x3A, 0x2D, 0x3C, 0xE8, 0x37, 0xE9, 0xF4, 0x5B))

TILE16_DEFS: tuple[tuple[int, tuple[int, int, int, int], tuple[int, int, int, int]], ...] = (
    (0x8A1, (0x4909, 0x0908, 0x0905, 0x0925), (0x18C7, 0x18D3, 0x18C7, 0x18D3)),
    (0x8BD, (0x0907, 0x0908, 0x4928, 0x0928), (0x18D7, 0x18EA, 0x1942, 0x1949)),
    (0x8BE, (0x0908, 0x0909, 0x4925, 0x4905), (0x58EA, 0x58D7, 0x5949, 0x5942)),
    (0x8C2, (0x0905, 0x4885, 0x0915, 0x8880), (0x5958, 0x5942, 0x5959, 0x5954)),
    (0x8C4, (0x091A, 0x491A, 0x48A4, 0x490B), (0x58C9, 0x58E7, 0x58FC, 0x58E7)),
    (0x8C8, (0x091A, 0x491A, 0x090B, 0x08A4), (0x58F1, 0x58DC, 0x58F4, 0x58E1)),
    (0x8C9, (0x0885, 0x4915, 0xC880, 0x4915), (0x1944, 0x194A, 0x1945, 0x5945)),
    (0x8CA, (0x0905, 0x8880, 0x0915, 0x0880), (0x594A, 0x5944, 0x1945, 0x5945)),
    (0x8CC, (0xC880, 0x4905, 0x4880, 0x4915), (0x1955, 0x195A, 0x1956, 0x1960)),
    (0x8E1, (0x18B2, 0x18B2, 0x18BA, 0x18BA), (0x18C8, 0x18D7, 0x18C9, 0x18D8)),
    (0x8E5, (0x0905, 0x8880, 0x0915, 0x4895), (0x58D7, 0x58C8, 0x58D8, 0x58C9)),
    (0x8E6, (0x4884, 0x0918, 0x4894, 0x0928), (0x18EA, 0x58EA, 0x18F2, 0x18F2)),
    (0x8E7, (0x4918, 0x0918, 0x4928, 0x0928), (0x18EA, 0x58EA, 0x58F2, 0x58F2)),
    (0x8E8, (0x4918, 0x0884, 0x4928, 0x0894), (0x1945, 0x1950, 0x198B, 0x198B)),
    (0x8E9, (0xC880, 0x4905, 0x0895, 0x4915), (0x5950, 0x5945, 0x598B, 0x598B)),
    (0x8EF, (0x0923, 0x0924, 0x090A, 0x090A), (0x58D9, 0x58CA, 0x58DA, 0x58CD)),
    (0x8F0, (0x4913, 0x4902, 0x4923, 0x4912), (0x19A1, 0x59A1, 0x19A4, 0x59A4)),
    (0x921, (0x08AA, 0x090F, 0x08AA, 0x0924), (0x18CD, 0x18DB, 0x18CE, 0x18DE)),
    (0xC9C, (0x50C4, 0x10D0, 0x50C6, 0x10D1), (0x4848, 0x4847, 0x4868, 0x0868)),
    (0xC9D, (0x50D0, 0x10C4, 0x50D1, 0x10C6), (0x1951, 0x1957, 0x1953, 0x18E7)),
    (0xCC9, (0x10FB, 0x10FB, 0x10F7, 0x10F7), (0x5957, 0x5951, 0x58E7, 0x5953)),
    (0xCE6, (0x1D78, 0x5D78, 0x1D77, 0x5D77), (0x485A, 0x18F9, 0x18E0, 0x18FA)),
    (0xCE7, (0x1D68, 0x1D69, 0x1D68, 0x1D69), (0x58F9, 0x085A, 0x58FA, 0x58E0)),
    (0xCE8, (0x1D69, 0x1D69, 0x1D69, 0x1D69), (0x18D1, 0x18F0, 0x18D5, 0x18E7)),
    (0xCE9, (0x1D69, 0x5D68, 0x1D69, 0x5D68), (0x58F0, 0x58D1, 0x58E7, 0x58D5)),
    (0xCEA, (0x1D6A, 0x1D69, 0x1D76, 0x1D69), (0x18D5, 0x18E7, 0x18D3, 0x18E7)),
    (0xCEB, (0x1D69, 0x5D6A, 0x1D69, 0x5D76), (0x58E7, 0x58D5, 0x58E7, 0x58D3)),
    (0xCED, (0x10D2, 0x10D3, 0x10D5, 0x10D7), (0x18D3, 0x18E7, 0x18D3, 0x18E7)),
    (0xCF1, (0xD0D7, 0xD0D5, 0xD0D3, 0xD0D2), (0x58E7, 0x58D3, 0x58E7, 0x58D3)),
    (0xD37, (0x141F, 0x5426, 0x141F, 0x5426), (0x18C3, 0x18D0, 0x18C6, 0x18D2)),
    (0xD38, (0x1427, 0x1427, 0x1428, 0x1428), (0x58D0, 0x58C3, 0x58D2, 0x58C6)),
    (0xD39, (0x1428, 0x1428, 0x1429, 0x1429), (0x18E2, 0x18C7, 0x18E7, 0x18C7)),
    (0xD3A, (0x142B, 0x1428, 0x142B, 0x1428), (0x58C7, 0x58E2, 0x58C7, 0x58E7)),
    (0xD3B, (0x5428, 0x542B, 0x5428, 0x542B), (0x18D3, 0x18E7, 0x18D3, 0x18E9)),
    (0xD41, (0x4CB0, 0x0DD9, 0x0DD9, 0x0CBF), (0x58E7, 0x58D3, 0x58E9, 0x58D3)),
    (0xD43, (0x4DD9, 0x4CB0, 0x0CBF, 0x4DD9), (0x18D3, 0x18E9, 0x18D7, 0x18EA)),
    (0xD46, (0x4DCE, 0x4DDB, 0x4DDB, 0x4CB0), (0x58E9, 0x58D3, 0x58EA, 0x58D7)),
    (0xD48, (0x0CBF, 0x0DD7, 0x0DD7, 0x4DCE), (0x58D3, 0x58C7, 0x58D3, 0x58C7)),
    (0xD49, (0x4DD7, 0x0CBF, 0x4DCE, 0x4DD7), (0x18E7, 0x18C7, 0x18E7, 0x18C8)),
    (0xD4A, (0x0DD8, 0x4DD8, 0x0DD6, 0x4DD6), (0x58C7, 0x58E7, 0x58C8, 0x58E7)),
    (0xD4C, (0x4DCE, 0x4DDB, 0x4DCE, 0x4DDC), (0x1942, 0x1958, 0x1954, 0x1959)),
    (0xD50, (0x0DDB, 0x4DCE, 0x0DDC, 0x4DCE), (0x18E7, 0x18C9, 0x18E7, 0x18FC)),
    (0xD51, (0x4DCE, 0x4DDD, 0x4DCE, 0x4DD7), (0x18DC, 0x18F1, 0x18E1, 0x18F4)),
    (0xD53, (0x0DDD, 0x4DCE, 0x0DD7, 0x4DCE), (0x595A, 0x5955, 0x5960, 0x5956)),
    (0xD54, (0x0DDA, 0x4DDB, 0x0CB0, 0x0CB0), (0x18E7, 0x58E7, 0x18E9, 0x58E9)),
    (0xD55, (0x0DDA, 0x4DDA, 0x0CB0, 0x0CB0), (0x58D3, 0x18F5, 0x58D3, 0x58C7)),
    (0xD56, (0x0DDB, 0x4DCE, 0x0CB0, 0x0DDB), (0x58F5, 0x18D3, 0x18C7, 0x18D3)),
    (0xD5A, (0x0CB0, 0x0CB0, 0x0CB0, 0x0CB0), (0x1945, 0x194E, 0x1945, 0x1950)),
    (0xDAB, (0xCD4A, 0xCD4B, 0xD54C, 0xCD4D), (0x594E, 0x5945, 0x5950, 0x5945)),
    (0xDAC, (0xCD4E, 0x0D4F, 0xCD58, 0xCD59), (0x14C0, 0x14FE, 0x14C1, 0x14FE)),
    (0xDAD, (0x0D4F, 0x8D4E, 0x8D59, 0x8D58), (0x54FE, 0x54C0, 0x54FE, 0x54C1)),
    (0xDAE, (0x8D4B, 0x8D4A, 0x8D4D, 0x955A), (0x14CF, 0x14D4, 0x1993, 0x199B)),
    (0xDAF, (0x98ED, 0x090F, 0xD55B, 0x091F), (0x54D4, 0x54CF, 0x599B, 0x5993)),
    (0xDB2, (0x18DA, 0x58DA, 0x58E5, 0x58E2), (0x18CA, 0x18D9, 0x18CD, 0x18DA)),
    (0xE53, (0x48F8, 0xDC12, 0x48F8, 0x4813), (0x0847, 0x0848, 0x4868, 0x18E5)),
    (0xE6B, (0x48F8, 0x4813, 0x48F8, 0x4813), (0x4848, 0x4847, 0x58E5, 0x0868)),
    (0xE6D, (0x081F, 0x0820, 0x081F, 0x0820), (0x0847, 0x1946, 0x1941, 0x1947)),
    (0xE6F, (0x4820, 0x481F, 0x4820, 0x481F), (0x5946, 0x4847, 0x5947, 0x5941)),
    (0xEE4, (0xD42D, 0xD42C, 0x542F, 0x542E), (0x58A0, 0x58A0, 0x58A0, 0x58A0)),
    (0xEEB, (0x141B, 0x141F, 0x1420, 0x141F), (0x58DB, 0x58CD, 0x58DE, 0x58CE)),
    (0xF74, (0xD120, 0x10A1, 0x10A1, 0x10A1), (0x19AD, 0x59AD, 0x18F3, 0x58F3)),
    (0xF7F, (0x10A1, 0x1130, 0x10A1, 0xD112), (0x58DB, 0x58CD, 0x18DE, 0x1940)),
    (0xFDF, (0x18ED, 0x18EE, 0x18EF, 0x18F7), (0x18CD, 0x18DB, 0x5940, 0x58DE)),
)

# Intermediate preimages from the initial 0a69ea26 Glacia Citadel write (before
# Lyra currents claimed 0x818..0x81B -> d3756781 and Ent$34 portal moved to 0x0FE).
LEGACY_T16_PREIMAGES: dict[int, tuple[int, int, int, int]] = {
    0xDAC: (0x14C0, 0x14C2, 0x14C1, 0x14C2),
    0xDAD: (0x54C2, 0x54C0, 0x54C2, 0x54C1),
}
LEGACY_OW06_PREIMAGES: dict[tuple[int, int], int] = {
    (8, 9): 0x0818,
    (9, 9): 0x081A,
    (12, 9): 0x081B,
    (13, 9): 0x0819,
}

OW06_CELL_EDITS: tuple[tuple[int, int, int, int], ...] = (
    ( 2,  8, 0x08F3, 0x07B8),
    ( 3,  8, 0x07B8, 0x031A),
    ( 2,  9, 0x08F3, 0x0234),
    ( 3,  9, 0x0234, 0x07B0),
    ( 4,  9, 0x07B0, 0x07B8),
    ( 5,  9, 0x07B8, 0x031A),
    ( 8,  9, 0x031A, 0x0E53),
    ( 9,  9, 0x031A, 0x0E6D),
    (10,  9, 0x031A, 0x0C9D),
    (11,  9, 0x031A, 0x0CC9),
    (12,  9, 0x031A, 0x0E6F),
    (13,  9, 0x031A, 0x0E6B),
    (14,  9, 0x031A, 0x0C9C),
    (15,  9, 0x031A, 0x0C9C),
    ( 2, 10, 0x08F3, 0x00CE),
    ( 3, 10, 0x00CE, 0x0124),
    ( 4, 10, 0x0124, 0x0234),
    ( 5, 10, 0x0234, 0x07B0),
    ( 6, 10, 0x07B0, 0x0225),
    ( 7, 10, 0x0225, 0x0CE6),
    ( 8, 10, 0x0225, 0x0CE8),
    ( 9, 10, 0x0225, 0x0CEA),
    (10, 10, 0x0225, 0x0CED),
    (11, 10, 0x0225, 0x0CF1),
    (12, 10, 0x0225, 0x0CEB),
    (13, 10, 0x0225, 0x0CE9),
    (14, 10, 0x0225, 0x0CE7),
    ( 2, 11, 0x08F3, 0x00CE),
    ( 3, 11, 0x00CE, 0x0124),
    ( 4, 11, 0x0124, 0x00CE),
    ( 5, 11, 0x00CE, 0x0124),
    ( 6, 11, 0x0124, 0x0D37),
    ( 7, 11, 0x0758, 0x0D39),
    ( 8, 11, 0x0764, 0x0CED),
    ( 9, 11, 0x0759, 0x0D3B),
    (10, 11, 0x0764, 0x0D43),
    (11, 11, 0x0764, 0x0D46),
    (12, 11, 0x0764, 0x0D41),
    (13, 11, 0x0764, 0x0CF1),
    (14, 11, 0x0753, 0x0D3A),
    (15, 11, 0x0034, 0x0D38),
    ( 2, 12, 0x08F3, 0x00CE),
    ( 3, 12, 0x00CE, 0x0124),
    ( 4, 12, 0x0124, 0x00CE),
    ( 5, 12, 0x00CE, 0x0124),
    ( 6, 12, 0x0124, 0x08A1),
    ( 7, 12, 0x074D, 0x0D49),
    ( 8, 12, 0x074E, 0x0D43),
    ( 9, 12, 0x074E, 0x08BD),
    (10, 12, 0x074E, 0x0D4C),
    (11, 12, 0x074E, 0x08C2),
    (12, 12, 0x074E, 0x08BE),
    (13, 12, 0x074E, 0x0D46),
    (14, 12, 0x0754, 0x0D4A),
    (15, 12, 0x0034, 0x0D48),
    ( 2, 13, 0x08F3, 0x00CE),
    ( 3, 13, 0x00CE, 0x0124),
    ( 4, 13, 0x0124, 0x00CE),
    ( 5, 13, 0x00CE, 0x0124),
    ( 6, 13, 0x0124, 0x08A1),
    ( 7, 13, 0x074F, 0x0D50),
    ( 8, 13, 0x0750, 0x0D51),
    ( 9, 13, 0x0750, 0x08C9),
    (10, 13, 0x0750, 0x08CC),
    (11, 13, 0x0750, 0x0D53),
    (12, 13, 0x0750, 0x08CA),
    (13, 13, 0x0750, 0x08C8),
    (14, 13, 0x0755, 0x08C4),
    (15, 13, 0x0034, 0x0D48),
    ( 2, 14, 0x08F3, 0x00CE),
    ( 3, 14, 0x00CE, 0x0124),
    ( 4, 14, 0x0124, 0x00CE),
    ( 5, 14, 0x00CE, 0x0124),
    ( 6, 14, 0x0124, 0x08A1),
    ( 7, 14, 0x0751, 0x0D54),
    ( 8, 14, 0x0752, 0x0D55),
    ( 9, 14, 0x0752, 0x0D5A),
    (10, 14, 0x075A, 0x0DAC),
    (11, 14, 0x075B, 0x0DAD),
    (12, 14, 0x0752, 0x0DAB),
    (13, 14, 0x0752, 0x0D56),
    (14, 14, 0x0756, 0x0D54),
    (15, 14, 0x0034, 0x0D48),
    ( 2, 15, 0x08F3, 0x00CE),
    ( 3, 15, 0x00CE, 0x0124),
    ( 4, 15, 0x0124, 0x00CE),
    ( 5, 15, 0x00CE, 0x0124),
    ( 6, 15, 0x0124, 0x08E1),
    ( 7, 15, 0x075C, 0x08E6),
    ( 8, 15, 0x075F, 0x08E5),
    ( 9, 15, 0x075F, 0x08E8),
    (10, 15, 0x075D, 0x0DAE),
    (11, 15, 0x075E, 0x0DAF),
    (12, 15, 0x075F, 0x08E9),
    (13, 15, 0x075F, 0x08E1),
    (14, 15, 0x0760, 0x08E7),
    (15, 15, 0x0034, 0x08E5),
    ( 2, 16, 0x08F3, 0x00CE),
    ( 3, 16, 0x00CE, 0x0124),
    ( 4, 16, 0x0124, 0x00CE),
    ( 5, 16, 0x00CE, 0x0124),
    ( 6, 16, 0x0124, 0x0DB2),
    ( 7, 16, 0x0763, 0x08F0),
    ( 8, 16, 0x0763, 0x08EF),
    ( 9, 16, 0x0763, 0x0034),
    (10, 16, 0x0757, 0x0034),
    (11, 16, 0x0729, 0x0EE4),
    (12, 16, 0x0763, 0x0EE4),
    (13, 16, 0x0763, 0x0DB2),
    (14, 16, 0x0763, 0x08F0),
    (15, 16, 0x0034, 0x08EF),
    ( 2, 17, 0x08F3, 0x00CE),
    ( 3, 17, 0x00CE, 0x0124),
    ( 4, 17, 0x0124, 0x00CE),
    ( 5, 17, 0x00CE, 0x0124),
    ( 6, 17, 0x0124, 0x0921),
    ( 7, 17, 0x00E1, 0x0F74),
    ( 8, 17, 0x00E1, 0x0F7F),
    ( 9, 17, 0x00E1, 0x0034),
    (11, 17, 0x0034, 0x0EE4),
    (12, 17, 0x00E1, 0x0EE4),
    (13, 17, 0x00E1, 0x0FDF),
    (14, 17, 0x00E1, 0x0F74),
    (15, 17, 0x0034, 0x0EEB),
    ( 2, 18, 0x08F3, 0x00CE),
    ( 3, 18, 0x00CE, 0x0124),
    ( 4, 18, 0x0124, 0x00CE),
    ( 5, 18, 0x00CE, 0x0124),
    ( 6, 18, 0x0124, 0x0034),
    ( 2, 19, 0x08F3, 0x00CE),
    ( 3, 19, 0x00CE, 0x0124),
    ( 4, 19, 0x0124, 0x00CE),
    ( 5, 19, 0x00CE, 0x0124),
    ( 6, 19, 0x0124, 0x0034),
    ( 2, 20, 0x08F3, 0x00CE),
    ( 3, 20, 0x00CE, 0x0124),
    ( 4, 20, 0x0124, 0x0965),
    ( 5, 20, 0x0965, 0x0155),
    ( 6, 20, 0x0155, 0x0274),
    ( 2, 21, 0x08F3, 0x00CE),
    ( 3, 21, 0x00CE, 0x0124),
    ( 4, 21, 0x0124, 0x07B7),
    ( 5, 21, 0x07B7, 0x00C9),
    ( 2, 22, 0x08F3, 0x00CE),
    ( 3, 22, 0x00CE, 0x0124),
    ( 4, 22, 0x0124, 0x07BF),
    ( 5, 22, 0x07BF, 0x00E3),
    ( 2, 23, 0x08F3, 0x00CE),
    ( 3, 23, 0x00CE, 0x0124),
    ( 4, 23, 0x0124, 0x00E1),
    ( 5, 23, 0x00E1, 0x0034),
    ( 2, 24, 0x08F3, 0x00CE),
    ( 3, 24, 0x00CE, 0x0124),
    ( 4, 24, 0x0124, 0x0034),
    ( 2, 25, 0x07DB, 0x00CE),
    ( 3, 25, 0x00CE, 0x0124),
    ( 4, 25, 0x0124, 0x0034),
    ( 2, 26, 0x07D3, 0x00CE),
    ( 3, 26, 0x00CE, 0x0124),
    ( 4, 26, 0x0124, 0x0034),
    ( 2, 27, 0x07D1, 0x0965),
    ( 3, 27, 0x0965, 0x0155),
    ( 4, 27, 0x0155, 0x0274),
    ( 2, 28, 0x07D3, 0x07B7),
    ( 3, 28, 0x07B7, 0x07CA),
    ( 2, 29, 0x07D1, 0x07B7),
    ( 3, 29, 0x07B7, 0x07C2),
    ( 2, 30, 0x07D3, 0x07B7),
    ( 3, 30, 0x07B7, 0x07CA),
    ( 2, 31, 0x07D1, 0x07B7),
    ( 3, 31, 0x07B7, 0x07C2),
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def pc_to_snes(pc: int) -> int:
    bank = (pc // 0x8000) | 0x80
    offset = (pc % 0x8000) | 0x8000
    return (bank << 16) | offset


def snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def find_z3ed(explicit: str | None = None) -> str:
    if explicit:
        return explicit
    for cand in (shutil.which("z3ed"), str(Path.home() / ".local" / "bin" / "z3ed")):
        if cand and Path(cand).is_file():
            return cand
    raise RuntimeError("z3ed binary not found")


def validate_safe_output(out_path: Path, rom_path: Path) -> Path:
    resolved = out_path.expanduser().resolve()
    rom_res = rom_path.expanduser().resolve()
    if resolved == rom_res:
        raise PermissionError(f"Refusing in-place overwrite of input ROM: {resolved}")
    forbidden_roots = (
        LIVE_YAZEPROJ.resolve(),
        (REPO_ROOT / "Roms").resolve(),
        (REPO_ROOT / "DevBuilds").resolve(),
        (REPO_ROOT / "Scripts").resolve(),
        (REPO_ROOT / "Core").resolve(),
        (REPO_ROOT / "Overworld").resolve(),
        (REPO_ROOT / "Sprites").resolve(),
        (REPO_ROOT / "Data").resolve(),
        (Path.home() / ".yaze").resolve(),
        Path("/Applications").resolve(),
    )
    for root in forbidden_roots:
        if resolved == root or root in resolved.parents:
            raise PermissionError(f"Refusing protected output target inside {root}: {resolved}")
    if any(part.endswith(".yazeproj") for part in resolved.parts):
        raise PermissionError(f"Refusing output inside .yazeproj bundle: {resolved}")
    return resolved


def run_z3ed(z3ed: str, args: list[str]) -> dict[str, Any]:
    res = subprocess.run([z3ed, *args], capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(
            f"z3ed {args[0]} failed (rc={res.returncode}):\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
        )
    txt = res.stdout.strip()
    start = txt.find("{")
    if start >= 0:
        try:
            return json.loads(txt[start:])
        except json.JSONDecodeError:
            pass
    return {"raw_stdout": txt}


def _sheet_snes(rom: bytes, sheet_id: int) -> int:
    b = rom[BANK23_B_PC + sheet_id]
    h = rom[BANK23_H_PC + sheet_id]
    l = rom[BANK23_L_PC + sheet_id]
    return (b << 16) | (h << 8) | l


def _find_free_bank23_span(buf: bytearray, occupied: list[tuple[int, int]], size: int) -> int:
    for reg_start, reg_end in ((0x11BE00, 0x11D000), (BANK23_ALLOC_START, BANK23_ALLOC_END)):
        cursor = reg_start
        while cursor + size <= reg_end:
            conflict = next((e for s, e in occupied if cursor < e and s < cursor + size), None)
            if conflict is not None:
                cursor = conflict
                continue
            window = buf[cursor : cursor + size]
            if all(b in (0x00, 0xFF) for b in window):
                return cursor
            cursor += 1
    raise RuntimeError(f"No {size}-byte free span inside Bank $23")


def _occupied_sheet_extents(rom: bytes) -> list[tuple[int, int]]:
    occ: list[tuple[int, int]] = []
    for tb, th, tl, cnt in (
        (0x004F80, 0x00505F, 0x00513E, 0xDF),
        (BANK23_B_PC, BANK23_H_PC, BANK23_L_PC, 0xFF),
    ):
        for sid in range(cnt):
            snes = (rom[tb + sid] << 16) | (rom[th + sid] << 8) | rom[tl + sid]
            if snes in (0, 0xFFFFFF) or (snes & 0xFFFF) < 0x8000 or ((snes >> 16) & 0x7F) >= 0x7E:
                continue
            pc = snes_to_pc(snes)
            if 115 <= sid <= 126:
                occ.append((pc, pc + 0x600))
            else:
                try:
                    _, used = lz2.decompress(rom, pc)
                    occ.append((pc, pc + used))
                except Exception:
                    continue
    return occ


def _stage_bank23_sheets(buf: bytearray, *, apply: bool) -> list[dict[str, Any]]:
    occ = _occupied_sheet_extents(bytes(buf))
    reports: list[dict[str, Any]] = []
    for sid, txt_path in SHEETS_SPEC:
        target_raw = sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(txt_path.read_text(encoding="utf-8")))
        assert len(target_raw) == 0x600
        comp = lz2.compress(target_raw)
        rt, rt_len = lz2.decompress(comp, 0)
        if rt != target_raw or rt_len != len(comp):
            raise RuntimeError(f"Sheet 0x{sid:02X} LZ2 round-trip mismatch")

        snes = _sheet_snes(bytes(buf), sid)
        if snes not in (0, 0xFFFFFF) and (snes & 0xFFFF) >= 0x8000 and ((snes >> 16) & 0x7F) < 0x7E:
            cur_pc = snes_to_pc(snes)
            cur_raw, _ = lz2.decompress(bytes(buf), cur_pc)
            if cur_raw == target_raw:
                reports.append({
                    "sheet": f"0x{sid:02X}",
                    "snes": f"${snes:06X}",
                    "pc": f"0x{cur_pc:06X}",
                    "compressed_bytes": len(comp),
                    "decoded_sha256": sha256_bytes(target_raw),
                    "status": "already_applied",
                })
                continue
            raise RuntimeError(f"Sheet 0x{sid:02X} already points to different stream at ${snes:06X}")

        span_pc = _find_free_bank23_span(buf, occ, len(comp))
        new_snes = pc_to_snes(span_pc)
        occ.append((span_pc, span_pc + len(comp)))
        if apply:
            buf[span_pc : span_pc + len(comp)] = comp
            buf[BANK23_B_PC + sid] = (new_snes >> 16) & 0xFF
            buf[BANK23_H_PC + sid] = (new_snes >> 8) & 0xFF
            buf[BANK23_L_PC + sid] = new_snes & 0xFF
            chk_raw, chk_len = lz2.decompress(bytes(buf), span_pc)
            if chk_raw != target_raw or chk_len != len(comp):
                raise RuntimeError(f"Sheet 0x{sid:02X} post-write verify failed")
        reports.append({
            "sheet": f"0x{sid:02X}",
            "snes": f"${new_snes:06X}",
            "pc": f"0x{span_pc:06X}",
            "compressed_bytes": len(comp),
            "decoded_sha256": sha256_bytes(target_raw),
            "status": "applied" if apply else "pending_apply",
        })
    return reports


def _apply_byte_patch(
    buf: bytearray,
    *,
    name: str,
    pc: int,
    before: bytes,
    after: bytes,
    apply: bool,
) -> dict[str, Any]:
    cur = bytes(buf[pc : pc + len(before)])
    if cur == after:
        status = "already_applied"
    elif cur == before:
        status = "applied" if apply else "pending_apply"
        if apply:
            buf[pc : pc + len(after)] = after
    else:
        raise RuntimeError(
            f"Preimage mismatch for {name} @ PC 0x{pc:06X}: "
            f"got {cur.hex()}, expected before={before.hex()} or after={after.hex()}"
        )
    return {"name": name, "pc": f"0x{pc:06X}", "status": status}


def stage_glacia_citadel_exterior(
    rom_path: Path,
    *,
    out_path: Path | None = None,
    z3ed_bin: str | None = None,
) -> dict[str, Any]:
    apply_now = out_path is not None
    safe_out: Path | None = None
    if apply_now:
        assert out_path is not None
        safe_out = validate_safe_output(out_path, rom_path)

    z3ed = find_z3ed(z3ed_bin)
    raw = rom_path.read_bytes()
    if len(raw) < 0x200000 or len(raw) % 0x8000 != 0:
        raise ValueError(f"Expected unheadered LoROM >= 2 MiB; got {len(raw)} bytes")
    if any(raw[BANK47_PC_START:BANK47_PC_END]):
        raise ValueError("Bank $47 is non-zero; refusing compiled/patched ROM")
    if raw[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + 8] != lnl.MAGIC:
        raise ValueError("Missing OOSOW192 native directory at PC 0x147000")

    before_sha = sha256_bytes(raw)
    revision = struct.unpack_from("<H", raw, lnl.DIRECTORY_PC + 8)[0]
    capacity, tail_actor_bank, entries_map = lnl.read_native_directory(raw, experimental_page_tile16=True)
    dir_entries = [(eid, addr, sz) for eid, (addr, sz) in sorted(entries_map.items())]
    native_tables = ctp.table_family_addresses(entries_map)
    pc_t16 = ctp.tile16_table_pc(raw)

    buf = bytearray(raw)

    # 1. Stage Bank $23 3bpp sheets 0xE8, 0xE9, 0xF4
    sheet_reports = _stage_bank23_sheets(buf, apply=apply_now)

    # 2. Area $06 custom tile GFX slots 3, 5, 6 in legacy + OOSOW192 tables
    byte_actions = [
        _apply_byte_patch(
            buf,
            name="zs_tile_gfx_06",
            pc=PC_ZS_TILE_GFX_ARR + AREA_06 * 8,
            before=GFX06_BEFORE,
            after=GFX06_AFTER,
            apply=apply_now,
        ),
        _apply_byte_patch(
            buf,
            name="oosow192_gfx_06",
            pc=native_tables["gfx"] + AREA_06 * 8,
            before=GFX06_BEFORE,
            after=GFX06_AFTER,
            apply=apply_now,
        ),
    ]

    # 3. 63 Tile16 defs preimage check
    t16_pending: list[dict[str, Any]] = []
    t16_already = 0
    for tid, bq, aq in TILE16_DEFS:
        cur = struct.unpack_from("<4H", raw, pc_t16 + tid * 8)
        if cur == aq:
            t16_already += 1
        elif cur == bq or cur == LEGACY_T16_PREIMAGES.get(tid):
            t16_pending.append({"id": f"0x{tid:03X}", "quads": [f"0x{q:04X}" for q in aq]})
        else:
            raise RuntimeError(
                f"Tile16 0x{tid:03X} preimage mismatch: got {[hex(x) for x in cur]}, "
                f"expected {[hex(x) for x in bq]} or {[hex(x) for x in aq]}"
            )

    # 4. 171 OW $06 Map16 cell edits preimage check
    map32_table = ctp.decode_map32_table(raw)
    g06 = ctp.decode_map16_grid(raw, AREA_06, map32_table, native_tables)
    ow_pending: list[dict[str, Any]] = []
    ow_already = 0
    for x, y, btile, atile in OW06_CELL_EDITS:
        cur = g06[y][x]
        if cur == atile:
            ow_already += 1
        elif cur == btile or cur == LEGACY_OW06_PREIMAGES.get((x, y)):
            ow_pending.append({"map": "0x06", "x": x, "y": y, "tile": f"0x{atile:04X}"})
        else:
            raise RuntimeError(
                f"OW $06 ({x},{y}) preimage mismatch: got 0x{cur:04X}, "
                f"expected 0x{btile:04X} or 0x{atile:04X}"
            )

    pending_total = (
        sum(1 for s in sheet_reports if s["status"] != "already_applied")
        + sum(1 for a in byte_actions if a["status"] != "already_applied")
        + len(t16_pending)
        + len(ow_pending)
    )

    after_sha: str | None = None
    if apply_now:
        assert safe_out is not None
        safe_out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="oos-glacia-ext-stage-") as td:
            work = Path(td) / "work.sfc"
            new_dir = lnl._encode_native_directory(
                bytes(buf), dir_entries, tail_actor_bank=tail_actor_bank, capacity=capacity, revision=revision,
            )
            buf[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = new_dir
            lnl.read_native_directory(bytes(buf), experimental_page_tile16=True)
            work.write_bytes(bytes(buf))

            if t16_pending:
                defs_file = Path(td) / "tile16_defs.json"
                defs_file.write_text(json.dumps(t16_pending, indent=2) + "\n", encoding="utf-8")
                next_work = Path(td) / "work_t16.sfc"
                run_z3ed(z3ed, [
                    "overworld-tile16-define",
                    f"--rom={work}",
                    f"--defs={defs_file}",
                    f"--out={next_work}",
                    "--experimental-page-tile16",
                ])
                shutil.move(str(next_work), str(work))

            if ow_pending:
                tiles_file = Path(td) / "ow06_tiles.json"
                tiles_file.write_text(json.dumps(ow_pending, indent=2) + "\n", encoding="utf-8")
                run_z3ed(z3ed, [
                    "overworld-set-tiles",
                    f"--rom={work}",
                    f"--changes={tiles_file}",
                    "--write",
                    "--experimental-page-tile16",
                    "--format=json",
                ])

            # Cold readback check on staged output before copying out
            chk = work.read_bytes()
            _, _, chk_entries = lnl.read_native_directory(chk, experimental_page_tile16=True)
            chk_tables = ctp.table_family_addresses(chk_entries)
            chk_t16 = ctp.tile16_table_pc(chk)
            assert chk[PC_ZS_TILE_GFX_ARR + AREA_06 * 8 : PC_ZS_TILE_GFX_ARR + AREA_06 * 8 + 8] == GFX06_AFTER
            assert chk[chk_tables["gfx"] + AREA_06 * 8 : chk_tables["gfx"] + AREA_06 * 8 + 8] == GFX06_AFTER
            for tid, _, aq in TILE16_DEFS:
                assert struct.unpack_from("<4H", chk, chk_t16 + tid * 8) == aq
            chk_m32 = ctp.decode_map32_table(chk)
            chk_g06 = ctp.decode_map16_grid(chk, AREA_06, chk_m32, chk_tables)
            for x, y, _, atile in OW06_CELL_EDITS:
                assert chk_g06[y][x] == atile

            shutil.copy2(work, safe_out)
            after_sha = sha256_file(safe_out)

    return {
        "mode": "apply" if apply_now else "dry-run",
        "input_rom": str(rom_path),
        "input_sha256": before_sha,
        "output_rom": str(safe_out) if safe_out else None,
        "output_sha256": after_sha,
        "pending_ops": pending_total,
        "sheets": sheet_reports,
        "byte_patches": byte_actions,
        "tile16": {"total": len(TILE16_DEFS), "pending": len(t16_pending), "already_applied": t16_already},
        "ow06_cells": {"total": len(OW06_CELL_EDITS), "pending": len(ow_pending), "already_applied": ow_already},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True, help="Input unpatched Rev5 base ROM")
    ap.add_argument("--out", type=Path, default=None, help="Output staged ROM path (omit for dry-run)")
    ap.add_argument("--z3ed", type=str, default=None, help="Explicit path to z3ed binary")
    args = ap.parse_args(argv)
    try:
        report = stage_glacia_citadel_exterior(args.rom, out_path=args.out, z3ed_bin=args.z3ed)
    except PermissionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 3
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
