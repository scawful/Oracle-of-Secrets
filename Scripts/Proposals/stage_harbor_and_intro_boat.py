#!/usr/bin/env python3
"""Staged ROM patcher for Kalyxo Harbor & Intro Boat Overhaul (Locked R7 Docks + Barrel-Free 0x00AB/0x00E9).

Implements scawful's locked Harbor & Intro Boat changes (tabled Wayward Village / Tail Pond):
  1. Ferryman ($D0) P1-2 spriteset fixes across $30/$31, $99, $A0/$A1 + OOSOW192 CRC reseal:
       - sprSet $3C (PC 0x005C47): [56,57,62,63] -> [4B,57,62,56] (Slot 0 = $BE Shopkeeper)
       - sprSet $31 (PC 0x005C1B): [00,00,00,00] -> [4B,49,0C,44] + OW $99 legacy & OOSOW192 sprGfx $2F -> $31
       - sprSet $32 (PC 0x005C1F): [00,00,00,00] -> [4B,49,0C,11] + OW $A0/$A1 OOSOW192 ph2 sprGfx $04 -> $32
  2. In-place 3BPP graphics sheets from repo sources (0 palette ROM edits, $99 0 px diff):
       - Sheet 0xE3 (PC 0x236000, <= 1342 B): Data/graphics/docks/docks_gE3_slot6.txt (thick-edge MC cool driftwood + J1)
       - Sheet 0xE6 (PC 0x236F65, <= 1141 B): Data/graphics/docks/docks_gE6_slot5.txt (J1 rail + MC pilings + 2 swim ladders + H1-B drop hole)
  3. 32 Tile16 definitions (z3ed overworld-tile16-define) & 239 OW $30/$31 Map16 edits (z3ed overworld-set-tiles):
       - Option 2 West Travel Ship (cols 4..9, y=14..30) + West Pier boarding plank (10,21) = 0x0FC0
       - Barrel-Free expanded 6x17 East Boat (cols 41..46, y=15..31), J1 Jump-Right (46,19) = 0x0EE3,
         symmetric balustrade (y=20), H1-B Open Square Drop Hole at (43..44, 24..25) = 0x572/0x573/0x59D/0x5BF
       - Thick-edge MC driftwood planks, 2 playable swim ladders (0xEE9/0xEEA), MC pilings (0xEE7/0xEE8),
         13 mismatched decals stripped, Carpenters north pier gap preserved
  4. Entry E1 Pit Drop-In Wiring:
       - OverworldHoleTable Pit[4,6,7,9] -> OW $0030 (0x0C56, 0x0C58, 0x0CD6, 0x0CD8) -> Ent 0x08
       - Retire OWEnt[127] ($0BD6 -> 0xFFFF/0xFFFF/0x00)
       - EntranceEXP[0x08] -> 0x00AB SW quadrant teal drop-rug (XPos=0x1678, YPos=0x1588, XScroll=0x1600,
         YScroll=0x1510, CamX=0x007F, CamY=0x0187, ScrollEdge=1514151516161617, Scrolling=0x22, ScrollQuad=0x02)
  5. Barrel-Free Intro Boat Mini-Dungeon (0x00AB D1 Raised Loft & 0x00E9 Captain's Quarters):
       - 0x00AB: blk=3, pal=5, spr=25, layout=3, flr1=1, flr2=14, 0 doors, 61 objs (0 barrels, keeps 50R chest idx=105),
         3 sprites: Rat (0x6D,5,20), Blob (0x8F,10,20), Keese (0x6F,8,7)
       - 0x00E9: blk=3, pal=5, spr=25, layout=3, flr1=1, flr2=14, holewarp=0xAB (safe drop back to 0x00AB!),
         61 objs (0 barrels, west pit crates replaced by 2 open-throw 0xFAF supply pots at (13,35)/(13,37) for
         Part-0 bare-handed PegSwitch throw), South 6 Normal Door (0x00) + Exit Marker (0x12) -> Exit 0xE9,
         4 sprites: BlueMiri (0x24,7,7), Rat (0x6D,10,10), PegSwitch (0x1E,12,18), Keese (0x6F,8,19),
         RoomData_ChestItems[121] = (room=0x00E9, big=0, item=0x36 20 Rupees; no Boomerang duplication).

SAFETY CONTRACT:
  - Dry-run by default (ZERO writes unless --out is explicitly passed).
  - Refuses writing into .yazeproj, Roms/, DevBuilds/, ~/.yaze/, /Applications/, repo source, or --rom (exit 3).
  - Preimage-guarded and idempotent (re-running on an already-staged ROM performs 0 pending changes).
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

REPO_ROOT = Path(__file__).resolve().parents[2]
LIVE_YAZEPROJ = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj")
MANIFEST_PATH = REPO_ROOT / "Roms" / "hack_manifest.json"
GE3_TXT = REPO_ROOT / "Data" / "graphics" / "docks" / "docks_gE3_slot6.txt"
GE6_TXT = REPO_ROOT / "Data" / "graphics" / "docks" / "docks_gE6_slot5.txt"

sys.path.insert(0, str(REPO_ROOT / "Scripts" / "Build"))
sys.path.insert(0, str(REPO_ROOT / "Scripts" / "Generate"))
sys.path.insert(0, str(REPO_ROOT / "Scripts" / "Tools"))

import check_tile16_pins as ctp  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import lz2  # noqa: E402
import sheet_codec  # noqa: E402

# ROM constants
BANK47_PC_START = 0x238000
BANK47_PC_END = 0x240000
BANK23_B_PC = 0x11FD00
BANK23_H_PC = 0x11FE00
BANK23_L_PC = 0x11FF00
E3_SLOT_CAP = 1342
E6_SLOT_CAP = 1141

SPRITE_BLOCKSET_PC = 0x005B57
SPRSET_3C_PC = SPRITE_BLOCKSET_PC + 0x3C * 4  # 0x005C47
SPRSET_3C_BEFORE = bytes((0x56, 0x57, 0x62, 0x63))
SPRSET_3C_AFTER = bytes((0x4B, 0x57, 0x62, 0x56))

SPRSET_31_ID = 0x31
SPRSET_31_PC = SPRITE_BLOCKSET_PC + SPRSET_31_ID * 4  # 0x005C1B
SPRSET_31_BEFORE = bytes((0x00, 0x00, 0x00, 0x00))
SPRSET_31_AFTER = bytes((0x4B, 0x49, 0x0C, 0x44))

SPRSET_32_ID = 0x32
SPRSET_32_PC = SPRITE_BLOCKSET_PC + SPRSET_32_ID * 4  # 0x005C1F
SPRSET_32_BEFORE = bytes((0x00, 0x00, 0x00, 0x00))
SPRSET_32_AFTER = bytes((0x4B, 0x49, 0x0C, 0x11))

OW99_SW_GFX_PC = 0x0166E1 + (0x99 - 0x80)  # 0x0166FA

# OverworldHoleTable ($1B:B800 -> PC 0x0DB800)
HOLE_POS_PC = 0x0DB800
HOLE_AREA_PC = 0x0DB826
HOLE_ENT_PC = 0x0DB84C
HOLE_UPDATES: tuple[tuple[int, tuple[int, int, int], tuple[int, int, int]], ...] = (
    # (row_idx, (before_pos, before_area, before_ent), (after_pos, after_area, after_ent))
    (4, (0xFFFF, 0xFFFF, 0x7F), (0x0C56, 0x0030, 0x08)),
    (6, (0x15EE, 0x0023, 0x80), (0x0C58, 0x0030, 0x08)),
    (7, (0x15EE, 0x0023, 0x80), (0x0CD6, 0x0030, 0x08)),
    (9, (0x166E, 0x0023, 0x80), (0x0CD8, 0x0030, 0x08)),
)

# OWEnt[127] ($1B:B96F/$1B:BA71/$1B:BB73 -> PC 0x0DB96F/0x0DBA71/0x0DBB73)
OWENT_127_AREA_PC = 0x0DB96F + 127 * 2
OWENT_127_POS_PC = 0x0DBA71 + 127 * 2
OWENT_127_ENT_PC = 0x0DBB73 + 127

# EntranceEXP[0x08] (PC 0x078000..0x079FFF)
ENT_08 = 0x08
ENT08_PATCHES: tuple[tuple[str, int, bytes, bytes], ...] = (
    ("ent08_scroll_edge", 0x078200 + ENT_08 * 8, bytes.fromhex("1514151517161717"), bytes.fromhex("1514151516161617")),
    ("ent08_xscroll",     0x078A00 + ENT_08 * 2, struct.pack("<H", 0x1700), struct.pack("<H", 0x1600)),
    ("ent08_yscroll",     0x078C00 + ENT_08 * 2, struct.pack("<H", 0x1510), struct.pack("<H", 0x1510)),
    ("ent08_ypos",        0x078E00 + ENT_08 * 2, struct.pack("<H", 0x15D8), struct.pack("<H", 0x1588)),
    ("ent08_xpos",        0x079000 + ENT_08 * 2, struct.pack("<H", 0x1778), struct.pack("<H", 0x1678)),
    ("ent08_cam_y",       0x079200 + ENT_08 * 2, struct.pack("<H", 0x0187), struct.pack("<H", 0x0187)),
    ("ent08_cam_x",       0x079400 + ENT_08 * 2, struct.pack("<H", 0x017F), struct.pack("<H", 0x007F)),
    ("ent08_scrolling",   0x079B00 + ENT_08,     bytes([0x20]),             bytes([0x22])),
    ("ent08_scroll_quad", 0x079C00 + ENT_08,     bytes([0x12]),             bytes([0x02])),
)

# RoomData_ChestItems ($01:E96E -> PC 0x00E96E), dynamic append with CHEST_LEN_PC ($01:EBF6 -> PC 0x00EBF6)
CHEST_TABLE_PC = 0x00E96E
CHEST_LEN_PC = 0x00EBF6
CHEST_PTR1_PC = 0x00EBFB
NATIVE_CHEST_SNES_BASE = 0x01E96E
MAX_CHEST_BYTES = 168 * 3
CHEST_0E9_ROOM = 0x00E9
CHEST_0E9_ITEM = 0x36  # 20 Rupees (no Boomerang $0C duplication; Boomerang stays canon in D1 $002A)

# Room 0x00E9 door tail swap (identical 8-byte length: South8 0x0A + West8 0x00 -> South6 0x00 + South6 0x12)
ROOM_0E9_DOORS_BEFORE = bytes.fromhex("f0ff810a8200ffff")
ROOM_0E9_DOORS_AFTER = bytes.fromhex("f0ff61006112ffff")

# Room headers & sprites
ROOM_0AB_PROPS = {"blockset": 0x03, "palette": 0x05, "spriteset": 0x19, "layout": 0x03, "floor1": 0x01, "floor2": 0x0E}
ROOM_0E9_PROPS = {"blockset": 0x03, "palette": 0x05, "spriteset": 0x19, "layout": 0x03, "floor1": 0x01, "floor2": 0x0E, "holewarp": 0xAB}

ROOM_0AB_SPRITES: tuple[tuple[int, int, int, int, int], ...] = (
    # (sprite_id, x, y, subtype, layer)
    (0x6D, 5, 20, 0, 0),   # Rat
    (0x8F, 10, 20, 0, 0),  # Blob
    (0x6F, 8, 7, 0, 0),    # Keese
)
ROOM_0E9_SPRITES: tuple[tuple[int, int, int, int, int], ...] = (
    (0x24, 7, 7, 0, 0),    # BlueMiri
    (0x6D, 10, 10, 0, 0),  # Rat
    (0x1E, 12, 18, 0, 0),  # PegSwitch
    (0x6F, 8, 19, 0, 0),   # Keese
)

TILE16_DEFS: tuple[tuple[int, tuple[int, int, int, int], tuple[int, int, int, int]], ...] = (
    (0x504, (0x08EC, 0x0D95, 0x0907, 0x0910), (0x08EC, 0x48E7, 0x0907, 0x0910)),
    (0x572, (0x0923, 0x0926, 0x0914, 0x08FE), (0x0948, 0x094B, 0x095D, 0x09EE)),
    (0x573, (0x4926, 0x4923, 0x48FE, 0x4914), (0x494B, 0x4948, 0x09EE, 0x495D)),
    (0x59D, (0x0927, 0x094B, 0x893E, 0x0948), (0x095D, 0x09EE, 0x095E, 0x095F)),
    (0x5BF, (0x494B, 0x094B, 0x0948, 0xC93E), (0x09EE, 0x495D, 0x495F, 0x495E)),
    (0xEA8, (0x1D7F, 0x1D4B, 0x1D4C, 0x1D4D), (0x08FD, 0x08EC, 0x08DE, 0x094C)),
    (0xEA9, (0x1D4F, 0x5D7F, 0x1D56, 0x5D4C), (0x08EC, 0x48FD, 0x494C, 0x48DE)),
    (0xEAA, (0x9D4C, 0x1D63, 0x9D7F, 0x1D64), (0x08E9, 0x094D, 0x090A, 0x094F)),
    (0xEAB, (0x1D66, 0xDD4C, 0x1D67, 0xDD7F), (0x494D, 0x48E9, 0x494F, 0x090A)),
    (0xEAC, (0x1D55, 0x5D55, 0x1D65, 0x5D65), (0x490C, 0x151C, 0x490C, 0x151C)),
    (0xEAD, (0x1D7D, 0x5D7D, 0x1D7D, 0x5D7D), (0x490C, 0x151C, 0x490C, 0x0925)),
    (0xEAE, (0x1D7D, 0x5D7D, 0x1D7C, 0x1D7B), (0x4905, 0x0901, 0x4945, 0x0943)),
    (0xEAF, (0x1D7D, 0x5D7D, 0x5D7B, 0x5D7C), (0x4919, 0x4940, 0x4900, 0x490F)),
    (0xEB0, (0x1D7A, 0x5D7A, 0x1D79, 0x5D79), (0x4944, 0x0952, 0x0929, 0x090C)),
    (0xEE3, (0x942C, 0x942D, 0x142E, 0x142F), (0x1995, 0x0941, 0x1995, 0x0942)),
    (0xEE5, (0x14C8, 0x54C8, 0x14CD, 0x54CD), (0x08FD, 0x08FD, 0x08DE, 0x08DE)),
    (0xEE6, (0x14DA, 0x54DA, 0x14DA, 0x54DA), (0x48FD, 0x48FD, 0x48DE, 0x48DE)),
    (0xEE7, (0x14DA, 0x54DA, 0x14E2, 0x14E5), (0x1556, 0x5556, 0x1557, 0x5557)),
    (0xEE8, (0x14DA, 0x54DA, 0x54E5, 0x54E2), (0x1556, 0x5556, 0x155A, 0x555A)),
    (0xEE9, (0x14E7, 0x54E7, 0x14E9, 0x54E9), (0x118B, 0x1193, 0x11BF, 0x51BF)),
    (0xEEA, (0x14F0, 0x54F0, 0x14FC, 0x54FC), (0x195B, 0x595B, 0x195C, 0x595C)),
    (0xFC0, (0x0D8B, 0x0D93, 0x0D93, 0x0D8B), (0x118B, 0x1193, 0x1193, 0x118B)),
    (0xFC1, (0x0D93, 0x0D8B, 0x0D8B, 0x0D93), (0x1193, 0x118B, 0x118B, 0x1193)),
    (0xFC2, (0x0D8B, 0x0D9B, 0x0D93, 0x0D8B), (0x118B, 0x119B, 0x1193, 0x118B)),
    (0xFC4, (0x0DAA, 0x4DAA, 0x0D8B, 0x0D93), (0x11AA, 0x51AA, 0x118B, 0x1193)),
    (0xFC5, (0x0D8B, 0x0D93, 0x8DAA, 0xCDAA), (0x118B, 0x1193, 0x11BA, 0x51BA)),
    (0xFC6, (0x0DAB, 0x0D8B, 0x0DAB, 0x0D93), (0x11AB, 0x118B, 0x11AB, 0x1193)),
    (0xFC7, (0x0D8B, 0x4DAB, 0x0D93, 0x4DAB), (0x118B, 0x51AB, 0x1193, 0x51AB)),
    (0xFC8, (0x0DAF, 0x0DAA, 0x0DAB, 0x0D8B), (0x11AF, 0x11AA, 0x11AB, 0x118B)),
    (0xFC9, (0x0DAA, 0x4DAF, 0x0D8B, 0x4DAB), (0x11AA, 0x51AF, 0x118B, 0x51AB)),
    (0xFCA, (0x0DAB, 0x0D8B, 0x8DAF, 0x8DAA), (0x11AB, 0x118B, 0x11BB, 0x11BA)),
    (0xFCB, (0x0D8B, 0x4DAB, 0x8DAA, 0xCDAF), (0x118B, 0x51AB, 0x51BA, 0x51BB)),
)

OW30_CELL_EDITS: tuple[tuple[int, int, int, int], ...] = (
    (15, 12, 0x0FC2, 0x0FC1), (31, 12, 0x0FC2, 0x0FC1), (49, 12, 0x0FC2, 0x0FC1), (55, 12, 0x0FDD, 0x0FC1),
    (29, 13, 0x0FC2, 0x0FC0), (63, 13, 0x0FC2, 0x0FC0), (4, 14, 0x0FD6, 0x03CF), (5, 14, 0x0FD7, 0x03D3),
    (6, 14, 0x0FD6, 0x03D5), (7, 14, 0x0FD6, 0x03D5), (8, 14, 0x0FD7, 0x03D9), (9, 14, 0x0FD6, 0x03DA),
    (17, 14, 0x0FC5, 0x0EE9), (26, 14, 0x0FC2, 0x0FC0), (4, 15, 0x02CD, 0x03DB), (5, 15, 0x02CD, 0x03DD),
    (6, 15, 0x02CD, 0x03ED), (7, 15, 0x02CD, 0x03ED), (8, 15, 0x02CD, 0x03EE), (9, 15, 0x02CD, 0x03F4),
    (14, 15, 0x0FD6, 0x0EE7), (15, 15, 0x0FD6, 0x0EE7), (16, 15, 0x0FD7, 0x0EE8), (17, 15, 0x0FD6, 0x0EEA),
    (18, 15, 0x0FD6, 0x0EE7), (19, 15, 0x0FD6, 0x0EE7), (20, 15, 0x0FD7, 0x0EE8), (21, 15, 0x0FD6, 0x0EE7),
    (22, 15, 0x0FD6, 0x0EE7), (27, 15, 0x0FD6, 0x0EE7), (28, 15, 0x0FD7, 0x0EE8), (29, 15, 0x0FD6, 0x0EE7),
    (30, 15, 0x0FD6, 0x0EE7), (31, 15, 0x0FD6, 0x0EE7), (32, 15, 0x0FD7, 0x0EE8), (33, 15, 0x0FD6, 0x0EE7),
    (34, 15, 0x0FD6, 0x0EE7), (35, 15, 0x0FD6, 0x0EE7), (36, 15, 0x0FD7, 0x0EE8), (37, 15, 0x0FD6, 0x0EE7),
    (38, 15, 0x0FD6, 0x0EE7), (39, 15, 0x0FD6, 0x0EE7), (40, 15, 0x0FD6, 0x0EE7), (51, 15, 0x0FD6, 0x0EE7),
    (52, 15, 0x0FD7, 0x0EE8), (53, 15, 0x0FD6, 0x0EE7), (54, 15, 0x0FD6, 0x0EE7), (55, 15, 0x0FD6, 0x0EE7),
    (56, 15, 0x0FD7, 0x0EE8), (57, 15, 0x0FD6, 0x0EE7), (58, 15, 0x0FD6, 0x0EE7), (59, 15, 0x0FD6, 0x0EE7),
    (60, 15, 0x0FD7, 0x0EE8), (61, 15, 0x0FD6, 0x0EE7), (62, 15, 0x0FD6, 0x0EE7), (63, 15, 0x0FD6, 0x0EE7),
    (4, 16, 0x02CD, 0x03F5), (5, 16, 0x02CD, 0x042D), (6, 16, 0x02CD, 0x042E), (7, 16, 0x02CD, 0x0463),
    (8, 16, 0x02CD, 0x047B), (9, 16, 0x02CD, 0x0483), (4, 17, 0x02CD, 0x04BD), (5, 17, 0x02CD, 0x04CB),
    (6, 17, 0x02CD, 0x04F2), (7, 17, 0x02CD, 0x04F3), (8, 17, 0x02CD, 0x04F4), (9, 17, 0x02CD, 0x083E),
    (4, 18, 0x02CD, 0x04F7), (5, 18, 0x02CD, 0x04F9), (6, 18, 0x02CD, 0x04FA), (7, 18, 0x02CD, 0x04FB),
    (8, 18, 0x02CD, 0x04F9), (9, 18, 0x02CD, 0x0843), (48, 18, 0x0FC2, 0x0FC0), (4, 19, 0x02CD, 0x0501),
    (5, 19, 0x02CD, 0x0EE5), (6, 19, 0x02CD, 0x0EA8), (7, 19, 0x02CD, 0x0EA9), (8, 19, 0x02CD, 0x0EE6),
    (9, 19, 0x02CD, 0x084C), (46, 19, 0x0843, 0x0EE3), (4, 20, 0x02CD, 0x0851), (5, 20, 0x02CD, 0x0853),
    (6, 20, 0x02CD, 0x0EAA), (7, 20, 0x02CD, 0x0EAB), (8, 20, 0x02CD, 0x085B), (9, 20, 0x02CD, 0x085C),
    (25, 20, 0x0FC2, 0x0FC1), (42, 20, 0x0502, 0x0EE5), (43, 20, 0x0502, 0x0EE5), (44, 20, 0x0502, 0x0EE6), (45, 20, 0x0503, 0x0EE6),
    (46, 20, 0x0504, 0x084C), (4, 21, 0x02CD, 0x0EAE), (5, 21, 0x02CD, 0x0EAF), (6, 21, 0x02CD, 0x0867),
    (7, 21, 0x02CD, 0x0547), (8, 21, 0x02CD, 0x0547), (9, 21, 0x02CD, 0x0EAC), (10, 21, 0x0FC6, 0x0FC0),
    (22, 21, 0x0FDD, 0x0FC1), (23, 21, 0x0FDD, 0x0FC0), (43, 21, 0x0519, 0x050F), (44, 21, 0x0519, 0x050F),
    (45, 21, 0x0519, 0x050F), (46, 21, 0x0525, 0x085C), (48, 21, 0x0FDF, 0x0FC1), (4, 22, 0x02CD, 0x0EB0),
    (5, 22, 0x02CD, 0x0869), (6, 22, 0x02CD, 0x0547), (7, 22, 0x02CD, 0x0547), (8, 22, 0x02CD, 0x0547),
    (9, 22, 0x02CD, 0x0EAC), (10, 22, 0x0FC6, 0x0FC0), (43, 22, 0x054A, 0x0547), (44, 22, 0x054A, 0x0547),
    (45, 22, 0x054A, 0x0547), (46, 22, 0x054B, 0x0649), (4, 23, 0x02CD, 0x0534), (5, 23, 0x02CD, 0x0547),
    (6, 23, 0x02CD, 0x0547), (7, 23, 0x02CD, 0x0547), (8, 23, 0x02CD, 0x0547), (9, 23, 0x02CD, 0x0EAD),
    (30, 23, 0x0FDE, 0x0FC1), (41, 23, 0x054E, 0x0597), (43, 23, 0x0572, 0x0547), (44, 23, 0x0573, 0x0547),
    (45, 23, 0x058A, 0x0547), (46, 23, 0x0525, 0x0649), (47, 23, 0x0FC0, 0x0FC6), (4, 24, 0x02CD, 0x0534),
    (5, 24, 0x02CD, 0x0547), (6, 24, 0x02CD, 0x0547), (7, 24, 0x02CD, 0x0547), (8, 24, 0x02CD, 0x0547),
    (9, 24, 0x02CD, 0x0649), (43, 24, 0x059D, 0x0572), (44, 24, 0x05BF, 0x0573), (46, 24, 0x054B, 0x0649),
    (47, 24, 0x0FC1, 0x0FC6), (4, 25, 0x02CD, 0x0534), (5, 25, 0x02CD, 0x0547), (6, 25, 0x02CD, 0x05CB),
    (7, 25, 0x02CD, 0x05F6), (8, 25, 0x02CD, 0x0547), (9, 25, 0x02CD, 0x0649), (25, 25, 0x0FC5, 0x0EE9),
    (43, 25, 0x05CB, 0x059D), (44, 25, 0x05F6, 0x05BF), (46, 25, 0x0525, 0x0649), (4, 26, 0x02CD, 0x0534),
    (5, 26, 0x02CD, 0x0870), (6, 26, 0x02CD, 0x060B), (7, 26, 0x02CD, 0x0637), (8, 26, 0x02CD, 0x0646),
    (9, 26, 0x02CD, 0x0649), (10, 26, 0x0FD6, 0x0EE7), (11, 26, 0x0FD7, 0x0EE8), (12, 26, 0x0FD6, 0x0EE7),
    (13, 26, 0x0FD6, 0x0EE7), (21, 26, 0x0FD6, 0x0EE7), (22, 26, 0x0FD6, 0x0EE7), (23, 26, 0x0FD6, 0x0EE7),
    (24, 26, 0x0FD7, 0x0EE8), (25, 26, 0x0FD6, 0x0EEA), (26, 26, 0x0FD6, 0x0EE7), (27, 26, 0x0FD6, 0x0EE7),
    (28, 26, 0x0FD7, 0x0EE8), (29, 26, 0x0FD6, 0x0EE7), (30, 26, 0x0FD6, 0x0EE7), (31, 26, 0x0FD6, 0x0EE7),
    (32, 26, 0x0FD7, 0x0EE8), (33, 26, 0x0FD7, 0x0EE8), (34, 26, 0x0FD6, 0x0EE7), (35, 26, 0x0FD6, 0x0EE7),
    (36, 26, 0x0FD7, 0x0EE8), (37, 26, 0x0FD6, 0x0EE7), (38, 26, 0x0FD6, 0x0EE7), (39, 26, 0x0FD7, 0x0EE8),
    (40, 26, 0x0FD6, 0x0EE7), (42, 26, 0x05FD, 0x0547), (43, 26, 0x060B, 0x05CB), (44, 26, 0x0637, 0x05F6),
    (45, 26, 0x0646, 0x0547), (47, 26, 0x0FD6, 0x0EE7), (48, 26, 0x0FD7, 0x0EE8), (49, 26, 0x0FD6, 0x0EE7),
    (50, 26, 0x0FD6, 0x0EE7), (4, 27, 0x02CD, 0x0650), (5, 27, 0x02CD, 0x0655), (6, 27, 0x02CD, 0x0657),
    (7, 27, 0x02CD, 0x065D), (8, 27, 0x02CD, 0x065E), (9, 27, 0x02CD, 0x065F), (41, 27, 0x0650, 0x0534),
    (42, 27, 0x0655, 0x05FD), (43, 27, 0x0657, 0x060B), (44, 27, 0x065D, 0x0637), (45, 27, 0x065E, 0x0646),
    (46, 27, 0x065F, 0x0649), (4, 28, 0x02CD, 0x0666), (5, 28, 0x02CD, 0x0667), (6, 28, 0x02CD, 0x066F),
    (7, 28, 0x02CD, 0x0671), (8, 28, 0x02CD, 0x0672), (9, 28, 0x02CD, 0x0675), (41, 28, 0x0666, 0x0650),
    (42, 28, 0x0667, 0x0655), (43, 28, 0x066F, 0x0657), (44, 28, 0x0671, 0x065D), (45, 28, 0x0672, 0x065E),
    (46, 28, 0x0675, 0x065F), (4, 29, 0x02CD, 0x067D), (5, 29, 0x02CD, 0x067E), (6, 29, 0x02CD, 0x0685),
    (7, 29, 0x02CD, 0x0689), (8, 29, 0x02CD, 0x068B), (9, 29, 0x02CD, 0x068C), (41, 29, 0x067D, 0x0666),
    (42, 29, 0x067E, 0x0667), (43, 29, 0x0685, 0x066F), (44, 29, 0x0689, 0x0671), (45, 29, 0x068B, 0x0672),
    (46, 29, 0x068C, 0x0675), (5, 30, 0x02CD, 0x069A), (6, 30, 0x02CD, 0x069D), (7, 30, 0x02CD, 0x06AD),
    (8, 30, 0x02CD, 0x06B8), (41, 30, 0x02CD, 0x067D), (42, 30, 0x069A, 0x067E), (43, 30, 0x069D, 0x0685),
    (44, 30, 0x06AD, 0x0689), (45, 30, 0x06B8, 0x068B), (46, 30, 0x02CD, 0x068C), (42, 31, 0x02CD, 0x069A),
    (43, 31, 0x02CD, 0x069D), (44, 31, 0x02CD, 0x06AD), (45, 31, 0x02CD, 0x06B8),
)

ROOM_0AB_OBJECTS: tuple[tuple[int, int, int, int, int], ...] = (
    (0x00E0, 6, 8, 15, 0), (0x00E0, 22, 8, 3, 0), (0x00E0, 6, 22, 15, 0),
    (0x00E0, 22, 22, 3, 0), (0x00E0, 6, 36, 15, 0), (0x00E0, 22, 36, 3, 0),
    (0x00E0, 6, 44, 15, 0), (0x00E0, 22, 44, 3, 0), (0x00A0, 32, 0, 12, 0),
    (0x00A3, 32, 15, 12, 0), (0x00A0, 48, 0, 12, 0), (0x00A3, 48, 15, 12, 0),
    (0x00A0, 32, 16, 12, 0), (0x00A3, 32, 31, 12, 0), (0x00A0, 48, 16, 12, 0),
    (0x00A3, 48, 31, 12, 0), (0x00A0, 32, 32, 12, 0), (0x00A3, 32, 47, 12, 0),
    (0x00A0, 48, 32, 12, 0), (0x00A3, 48, 47, 12, 0), (0x00A0, 32, 48, 12, 0),
    (0x00A3, 32, 62, 12, 0), (0x00A0, 48, 48, 12, 0), (0x00A3, 48, 62, 12, 0),
    (0x000E, 2, 50, 2, 0), (0x0010, 22, 57, 2, 0), (0x00A1, 2, 55, 4, 0),
    (0x00A3, 23, 61, 4, 0), (0x0078, 2, 15, 0, 0), (0x007B, 28, 15, 0, 0),
    (0x0078, 2, 41, 0, 0), (0x007B, 28, 41, 0, 0), (0x0138, 14, 4, 0, 0),
    (0x003E, 8, 4, 1, 0), (0x00C5, 11, 10, 5, 0), (0x00C5, 13, 10, 5, 0),
    (0x00C5, 11, 17, 5, 0), (0x00C5, 13, 17, 5, 0), (0x0034, 10, 9, 9, 0),
    (0x0071, 10, 9, 14, 0), (0x0071, 21, 9, 14, 0), (0x0FAF, 24, 16, 15, 0),
    (0x0FAF, 24, 18, 15, 0), (0x0022, 6, 25, 4, 0), (0x0022, 18, 25, 4, 0),
    (0x0003, 6, 26, 3, 0), (0x0132, 14, 26, 0, 0), (0x0003, 18, 26, 3, 0),
    (0x00B2, 14, 47, 0, 0), (0x00B3, 13, 46, 3, 0), (0x00B4, 13, 51, 3, 0),
    (0x008D, 13, 47, 3, 0), (0x008E, 18, 47, 3, 0), (0x0120, 10, 49, 0, 0),
    (0x0120, 20, 49, 0, 0), (0x0FAF, 7, 44, 15, 0), (0x0FAF, 7, 46, 15, 0),
    (0x0FAF, 23, 44, 15, 0), (0x0FAF, 23, 46, 15, 0), (0x0F99, 6, 10, 6, 0),
    (0x0FDE, 24, 10, 11, 0),
)

ROOM_0E9_OBJECTS: tuple[tuple[int, int, int, int, int], ...] = (
    (0x00E0, 6, 8, 15, 0), (0x00E0, 22, 8, 3, 0), (0x00E0, 6, 22, 15, 0),
    (0x00E0, 22, 22, 3, 0), (0x00E0, 6, 36, 15, 0), (0x00E0, 22, 36, 3, 0),
    (0x00E0, 6, 44, 15, 0), (0x00E0, 22, 44, 3, 0), (0x00A0, 32, 0, 12, 0),
    (0x00A3, 32, 15, 12, 0), (0x00A0, 48, 0, 12, 0), (0x00A3, 48, 15, 12, 0),
    (0x00A0, 32, 16, 12, 0), (0x00A3, 32, 31, 12, 0), (0x00A0, 48, 16, 12, 0),
    (0x00A3, 48, 31, 12, 0), (0x00A0, 32, 32, 12, 0), (0x00A3, 32, 47, 12, 0),
    (0x00A0, 48, 32, 12, 0), (0x00A3, 48, 47, 12, 0), (0x00A0, 32, 48, 12, 0),
    (0x00A3, 32, 62, 12, 0), (0x00A0, 48, 48, 12, 0), (0x00A3, 48, 62, 12, 0),
    (0x000E, 2, 50, 2, 0), (0x0010, 22, 57, 2, 0), (0x00A1, 2, 55, 4, 0),
    (0x00A3, 23, 61, 4, 0), (0x0078, 2, 15, 0, 0), (0x007B, 28, 15, 0, 0),
    (0x0078, 2, 38, 0, 0), (0x007B, 28, 38, 0, 0), (0x0081, 2, 45, 0, 0),
    (0x0082, 27, 45, 0, 0), (0x0139, 14, 4, 0, 0), (0x0FDC, 6, 4, 3, 0),
    (0x012A, 19, 5, 0, 0), (0x004F, 22, 4, 0, 0), (0x0128, 6, 12, 0, 0),
    (0x00DD, 19, 12, 4, 0), (0x0FDA, 20, 12, 10, 0), (0x0127, 21, 16, 0, 0),
    (0x0FAF, 8, 22, 15, 0), (0x0FAF, 8, 24, 15, 0), (0x00B2, 14, 22, 0, 0),
    (0x00B3, 13, 21, 3, 0), (0x00B4, 13, 26, 3, 0), (0x008D, 13, 22, 3, 0),
    (0x008E, 18, 22, 3, 0), (0x0F99, 15, 23, 6, 0), (0x004C, 6, 44, 2, 0),
    (0x0FD2, 14, 44, 8, 0), (0x0FD2, 16, 44, 8, 0), (0x004C, 18, 44, 2, 0),
    (0x00A4, 17, 34, 3, 0), (0x0FAF, 11, 35, 15, 0), (0x0FAF, 11, 37, 15, 0),
    (0x0120, 11, 52, 0, 0), (0x0120, 19, 52, 0, 0), (0x0FDE, 24, 32, 11, 0),
    (0x0FDE, 24, 39, 11, 0),
)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pc_to_snes(pc: int) -> int:
    bank = (pc // 0x8000) | 0x80
    offset = (pc % 0x8000) | 0x8000
    return (bank << 16) | offset


def snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def find_z3ed(explicit: str | None = None) -> str:
    if explicit:
        return explicit
    for cand in (
        shutil.which("z3ed"),
        str(Path.home() / ".local" / "bin" / "z3ed"),
    ):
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


def _sheet_pc(rom: bytes, sheet_id: int) -> int:
    b = rom[BANK23_B_PC + sheet_id]
    h = rom[BANK23_H_PC + sheet_id]
    l = rom[BANK23_L_PC + sheet_id]
    return snes_to_pc((b << 16) | (h << 8) | l)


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


def _apply_chest_0e9(buf: bytearray, *, apply: bool) -> dict[str, Any]:
    ptr = int.from_bytes(buf[CHEST_PTR1_PC : CHEST_PTR1_PC + 3], "little")
    if ptr != NATIVE_CHEST_SNES_BASE:
        raise RuntimeError(f"Unexpected chest ptr @ 0x{CHEST_PTR1_PC:06X}: 0x{ptr:06X}")
    cur_len = struct.unpack_from("<H", buf, CHEST_LEN_PC)[0]
    if cur_len % 3 != 0 or cur_len > MAX_CHEST_BYTES:
        raise RuntimeError(f"Invalid chest table length @ 0x{CHEST_LEN_PC:06X}: 0x{cur_len:04X}")
    for idx in range(cur_len // 3):
        rword, item = struct.unpack_from("<HB", buf, CHEST_TABLE_PC + idx * 3)
        if (rword & 0x7FFF) == CHEST_0E9_ROOM:
            if rword == CHEST_0E9_ROOM and item == CHEST_0E9_ITEM:
                return {"name": "chest_00e9_20r", "slot": idx, "len": f"0x{cur_len:04X}", "status": "already_applied"}
            raise RuntimeError(f"Existing chest row idx={idx} for 0x00E9 mismatch: room=0x{rword:04X} item=0x{item:02X}")
    if cur_len + 3 > MAX_CHEST_BYTES:
        raise RuntimeError(f"Chest table full ({cur_len // 3}/168); cannot append 0x00E9 chest")
    slot_idx = cur_len // 3
    slot_pc = CHEST_TABLE_PC + cur_len
    slot_w, slot_item = struct.unpack_from("<HB", buf, slot_pc)
    if (slot_w, slot_item) != (0xFFFF, 0xFF):
        raise RuntimeError(f"Next chest slot {slot_idx} @ 0x{slot_pc:06X} not free: (0x{slot_w:04X}, 0x{slot_item:02X})")
    if apply:
        struct.pack_into("<HB", buf, slot_pc, CHEST_0E9_ROOM, CHEST_0E9_ITEM)
        struct.pack_into("<H", buf, CHEST_LEN_PC, cur_len + 3)
    return {
        "name": "chest_00e9_20r",
        "slot": slot_idx,
        "pc": f"0x{slot_pc:06X}",
        "before_len": f"0x{cur_len:04X}",
        "after_len": f"0x{cur_len + 3:04X}",
        "status": "applied" if apply else "pending_apply",
    }


def _patch_sheet_from_txt(
    buf: bytearray,
    *,
    sheet_id: int,
    txt_path: Path,
    slot_cap: int,
    apply: bool,
) -> dict[str, Any]:
    sheet_pc = _sheet_pc(bytes(buf), sheet_id)
    cur_raw, _ = lz2.decompress(bytes(buf), sheet_pc)
    target_raw = sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(txt_path.read_text(encoding="utf-8")))
    comp = lz2.compress(target_raw)
    if len(comp) > slot_cap:
        raise RuntimeError(f"Sheet 0x{sheet_id:02X} compressed {len(comp)} B > slot cap {slot_cap} B")
    rt, rt_len = lz2.decompress(comp, 0)
    if rt != target_raw or rt_len != len(comp):
        raise RuntimeError(f"Sheet 0x{sheet_id:02X} LZ2 round-trip mismatch")
    if cur_raw == target_raw:
        status = "already_applied"
    else:
        status = "applied" if apply else "pending_apply"
        if apply:
            buf[sheet_pc : sheet_pc + slot_cap] = comp + bytes([0xFF] * (slot_cap - len(comp)))
            chk_raw, chk_len = lz2.decompress(bytes(buf), sheet_pc)
            if chk_raw != target_raw or chk_len != len(comp):
                raise RuntimeError(f"Sheet 0x{sheet_id:02X} post-write verify failed")
    return {
        "sheet": f"0x{sheet_id:02X}",
        "pc": f"0x{sheet_pc:06X}",
        "compressed_bytes": len(comp),
        "slot_cap": slot_cap,
        "decoded_sha256": hashlib.sha256(target_raw).hexdigest(),
        "status": status,
    }


def _find_room_stream_pc(rom: bytes, room_id: int) -> tuple[int, int]:
    tbl_snes = rom[0x00874C] | (rom[0x00874D] << 8) | (rom[0x00874E] << 16)
    tbl_pc = snes_to_pc(tbl_snes)
    p = tbl_pc + room_id * 3
    snes = rom[p] | (rom[p + 1] << 8) | (rom[p + 2] << 16)
    pc = snes_to_pc(snes)
    pos = pc + 2
    lists = 0
    while lists < 3 and pos < pc + 2048:
        w = rom[pos] | (rom[pos + 1] << 8)
        if w == 0xFFFF:
            lists += 1
            pos += 2
        elif w == 0xFFF0:
            pos += 2
            while pos < pc + 2048:
                dw = rom[pos] | (rom[pos + 1] << 8)
                pos += 2
                if dw == 0xFFFF:
                    lists += 1
                    break
        else:
            pos += 3
    return pc, pos - pc


def _sync_room_objects(
    z3ed: str,
    rom_path: Path,
    room_id: int,
    target_objs: tuple[tuple[int, int, int, int, int], ...],
    apply: bool,
) -> dict[str, Any]:
    cur_data = run_z3ed(z3ed, ["dungeon-list-objects", f"--rom={rom_path}", f"--room=0x{room_id:04X}", "--format=json"])
    raw_objs = cur_data.get("Dungeon Room Objects", cur_data).get("objects", [])
    cur_tuples = [
        (int(o["id"], 16) if isinstance(o["id"], str) else int(o["id"]),
         int(o["x"]), int(o["y"]), int(o["size"]), int(o.get("layer", o.get("list", 0))))
        for o in raw_objs
    ]
    if tuple(cur_tuples) == target_objs:
        return {"room": f"0x{room_id:04X}", "count": len(target_objs), "status": "already_applied"}
    if not apply:
        return {"room": f"0x{room_id:04X}", "before_count": len(cur_tuples), "after_count": len(target_objs), "status": "pending_apply"}

    edits: list[dict[str, Any]] = []
    for idx in range(len(cur_tuples) - 1, -1, -1):
        oid, x, y, sz, lst = cur_tuples[idx]
        edits.append({"op": "remove", "index": idx, "before": {"id": oid, "x": x, "y": y, "size": sz, "list": lst}})
    for oid, x, y, sz, lst in target_objs:
        edits.append({"op": "append", "object": {"id": oid, "x": x, "y": y, "size": sz, "list": lst}})

    with tempfile.NamedTemporaryFile("w", suffix=f"_plan_{room_id:04X}.json", delete=False) as tf:
        json.dump({"version": 1, "room": room_id, "rom_sha256": sha256_file(rom_path), "edits": edits}, tf, indent=2)
        plan_path = Path(tf.name)
    try:
        run_z3ed(z3ed, [
            "dungeon-apply-object-plan",
            f"--rom={rom_path}",
            f"--room=0x{room_id:04X}",
            f"--object-plan={plan_path}",
            f"--manifest={MANIFEST_PATH}",
            "--write",
            "--experimental-page-tile16",
            "--format=json",
        ])
    finally:
        plan_path.unlink(missing_ok=True)
    return {"room": f"0x{room_id:04X}", "before_count": len(cur_tuples), "after_count": len(target_objs), "status": "applied"}


def _sync_room_sprites(
    z3ed: str,
    rom_path: Path,
    room_id: int,
    target_sprites: tuple[tuple[int, int, int, int, int], ...],
    apply: bool,
) -> dict[str, Any]:
    desc = run_z3ed(z3ed, ["dungeon-describe-room", f"--rom={rom_path}", f"--room=0x{room_id:04X}", "--format=json"])
    cur = [
        (int(s["sprite_id"], 16) if isinstance(s["sprite_id"], str) else int(s["sprite_id"]),
         int(s["x"]), int(s["y"]), int(s.get("subtype", 0)), int(s.get("layer", 0)))
        for s in desc.get("sprites", [])
    ]
    if tuple(cur) == target_sprites:
        return {"room": f"0x{room_id:04X}", "count": len(target_sprites), "status": "already_applied"}
    if not apply:
        return {"room": f"0x{room_id:04X}", "before_count": len(cur), "after_count": len(target_sprites), "status": "pending_apply"}

    for idx in range(len(cur) - 1, -1, -1):
        run_z3ed(z3ed, [
            "dungeon-remove-sprite",
            f"--rom={rom_path}",
            f"--room=0x{room_id:04X}",
            f"--index={idx}",
            f"--manifest={MANIFEST_PATH}",
            "--write",
            "--experimental-page-tile16",
            "--format=json",
        ])
    for sid, x, y, sub, lay in target_sprites:
        run_z3ed(z3ed, [
            "dungeon-place-sprite",
            f"--rom={rom_path}",
            f"--room=0x{room_id:04X}",
            f"--id=0x{sid:02X}",
            f"--x={x}",
            f"--y={y}",
            f"--subtype={sub}",
            f"--layer={lay}",
            f"--manifest={MANIFEST_PATH}",
            "--write",
            "--experimental-page-tile16",
            "--format=json",
        ])
    return {"room": f"0x{room_id:04X}", "before_count": len(cur), "after_count": len(target_sprites), "status": "applied"}


def stage_harbor_and_intro_boat(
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

    before_sha = hashlib.sha256(raw).hexdigest()
    revision = struct.unpack_from("<H", raw, lnl.DIRECTORY_PC + 8)[0]
    capacity, tail_actor_bank, entries_map = lnl.read_native_directory(raw, experimental_page_tile16=True)
    dir_entries = [(eid, addr, sz) for eid, (addr, sz) in sorted(entries_map.items())]
    native_tables = ctp.table_family_addresses(entries_map)
    pc_t16 = ctp.tile16_table_pc(raw)

    buf = bytearray(raw)
    byte_actions: list[dict[str, Any]] = []

    # 1. Ferryman P1-2 spritesets & OOSOW192 mirrors
    byte_actions.append(_apply_byte_patch(buf, name="sprset_3c", pc=SPRSET_3C_PC, before=SPRSET_3C_BEFORE, after=SPRSET_3C_AFTER, apply=apply_now))
    byte_actions.append(_apply_byte_patch(buf, name="sprset_31", pc=SPRSET_31_PC, before=SPRSET_31_BEFORE, after=SPRSET_31_AFTER, apply=apply_now))
    byte_actions.append(_apply_byte_patch(buf, name="ow99_sw_sprgfx", pc=OW99_SW_GFX_PC, before=bytes([0x2F]), after=bytes([SPRSET_31_ID]), apply=apply_now))
    for tbl_key in ("special_sprite_gfx", "special_sprite_gfx_phase1", "special_sprite_gfx_phase2"):
        byte_actions.append(_apply_byte_patch(buf, name=f"ow99_{tbl_key}", pc=native_tables[tbl_key] + 0x99, before=bytes([0x2F]), after=bytes([SPRSET_31_ID]), apply=apply_now))
    byte_actions.append(_apply_byte_patch(buf, name="sprset_32", pc=SPRSET_32_PC, before=SPRSET_32_BEFORE, after=SPRSET_32_AFTER, apply=apply_now))
    p2_base = native_tables["special_sprite_gfx_phase2"]
    for m in (0xA0, 0xA1):
        byte_actions.append(_apply_byte_patch(buf, name=f"ow{m:02x}_ph2_sprgfx", pc=p2_base + m, before=bytes([0x04]), after=bytes([SPRSET_32_ID]), apply=apply_now))

    # 2. OverworldHoleTable Pit[4,6,7,9], OWEnt[127] retirement, EntranceEXP[0x08], Chest[121]
    for row_idx, (bp, ba, be), (ap, aa, ae) in HOLE_UPDATES:
        byte_actions.append(_apply_byte_patch(buf, name=f"hole_{row_idx}_pos", pc=HOLE_POS_PC + row_idx * 2, before=struct.pack("<H", bp), after=struct.pack("<H", ap), apply=apply_now))
        byte_actions.append(_apply_byte_patch(buf, name=f"hole_{row_idx}_area", pc=HOLE_AREA_PC + row_idx * 2, before=struct.pack("<H", ba), after=struct.pack("<H", aa), apply=apply_now))
        byte_actions.append(_apply_byte_patch(buf, name=f"hole_{row_idx}_ent", pc=HOLE_ENT_PC + row_idx, before=bytes([be]), after=bytes([ae]), apply=apply_now))

    byte_actions.append(_apply_byte_patch(buf, name="owent_127_area", pc=OWENT_127_AREA_PC, before=struct.pack("<H", 0x0030), after=struct.pack("<H", 0xFFFF), apply=apply_now))
    byte_actions.append(_apply_byte_patch(buf, name="owent_127_pos", pc=OWENT_127_POS_PC, before=struct.pack("<H", 0x0BD6), after=struct.pack("<H", 0xFFFF), apply=apply_now))
    byte_actions.append(_apply_byte_patch(buf, name="owent_127_ent", pc=OWENT_127_ENT_PC, before=bytes([0x08]), after=bytes([0x00]), apply=apply_now))

    for pname, pc, bval, aval in ENT08_PATCHES:
        byte_actions.append(_apply_byte_patch(buf, name=pname, pc=pc, before=bval, after=aval, apply=apply_now))

    byte_actions.append(_apply_chest_0e9(buf, apply=apply_now))

    # 3. Sheet 0xE3 and Sheet 0xE6 in-place packs directly from git text sources
    sheet_e3 = _patch_sheet_from_txt(buf, sheet_id=0xE3, txt_path=GE3_TXT, slot_cap=E3_SLOT_CAP, apply=apply_now)
    sheet_e6 = _patch_sheet_from_txt(buf, sheet_id=0xE6, txt_path=GE6_TXT, slot_cap=E6_SLOT_CAP, apply=apply_now)

    # 4. Tile16 preimage check
    t16_pending: list[dict[str, Any]] = []
    t16_already = 0
    for tid, bq, aq in TILE16_DEFS:
        cur = struct.unpack_from("<4H", raw, pc_t16 + tid * 8)
        if cur == aq:
            t16_already += 1
        elif cur == bq:
            t16_pending.append({"id": f"0x{tid:03X}", "quads": [f"0x{q:04X}" for q in aq]})
        else:
            raise RuntimeError(f"Tile16 0x{tid:03X} preimage mismatch: got {[hex(x) for x in cur]}, expected {[hex(x) for x in bq]} or {[hex(x) for x in aq]}")

    # 5. OW $30/$31 Map16 cell preimage check
    map32_table = ctp.decode_map32_table(raw)
    g30 = ctp.decode_map16_grid(raw, 0x30, map32_table, native_tables)
    g31 = ctp.decode_map16_grid(raw, 0x31, map32_table, native_tables)
    live_grid = [g30[y] + g31[y] for y in range(32)]
    ow_pending: list[dict[str, Any]] = []
    ow_already = 0
    for x, y, btile, atile in OW30_CELL_EDITS:
        cur = live_grid[y][x]
        if cur == atile:
            ow_already += 1
        elif cur == btile:
            ow_pending.append({"map": "0x30", "x": x, "y": y, "before": f"0x{btile:04X}", "after": f"0x{atile:04X}"})
        else:
            raise RuntimeError(f"OW $30 ({x},{y}) preimage mismatch: got 0x{cur:04X}, expected 0x{btile:04X} or 0x{atile:04X}")

    # 6. Inspect 0x00AB & 0x00E9 headers, doors, objects, sprites
    desc_ab = run_z3ed(z3ed, ["dungeon-describe-room", f"--rom={rom_path}", "--room=0x00AB", "--format=json"])
    desc_e9 = run_z3ed(z3ed, ["dungeon-describe-room", f"--rom={rom_path}", "--room=0x00E9", "--format=json"])
    hdr_e9 = run_z3ed(z3ed, ["dungeon-room-header", f"--rom={rom_path}", "--room=0x00E9", "--format=json"])
    e9_holewarp_cur = int(hdr_e9["Room Header Debug"]["decoded"]["holewarp"])

    ab_prop_pending = {k: v for k, v in ROOM_0AB_PROPS.items() if int(desc_ab["properties"][k]) != v}
    e9_prop_pending = {
        k: v for k, v in ROOM_0E9_PROPS.items()
        if (e9_holewarp_cur != v if k == "holewarp" else int(desc_e9["properties"][k]) != v)
    }
    ab_doors_to_remove = [
        (int(d["tile_x"]), int(d["tile_y"]), d["type_id"])
        for d in desc_ab.get("doors", [])
    ]
    e9_pc, e9_len = _find_room_stream_pc(raw, 0x00E9)
    e9_tail = raw[e9_pc + e9_len - 8 : e9_pc + e9_len]
    if e9_tail == ROOM_0E9_DOORS_AFTER:
        e9_door_status = "already_applied"
    elif e9_tail == ROOM_0E9_DOORS_BEFORE:
        e9_door_status = "applied" if apply_now else "pending_apply"
    else:
        raise RuntimeError(f"Room 0x00E9 door tail mismatch: got {e9_tail.hex()}")

    ab_obj_rep = _sync_room_objects(z3ed, rom_path, 0x00AB, ROOM_0AB_OBJECTS, apply=False)
    e9_obj_rep = _sync_room_objects(z3ed, rom_path, 0x00E9, ROOM_0E9_OBJECTS, apply=False)
    ab_spr_rep = _sync_room_sprites(z3ed, rom_path, 0x00AB, ROOM_0AB_SPRITES, apply=False)
    e9_spr_rep = _sync_room_sprites(z3ed, rom_path, 0x00E9, ROOM_0E9_SPRITES, apply=False)

    pending_total = (
        sum(1 for a in byte_actions if a["status"] != "already_applied")
        + (0 if sheet_e3["status"] == "already_applied" else 1)
        + (0 if sheet_e6["status"] == "already_applied" else 1)
        + len(t16_pending)
        + len(ow_pending)
        + len(ab_prop_pending)
        + len(e9_prop_pending)
        + len(ab_doors_to_remove)
        + (0 if e9_door_status == "already_applied" else 1)
        + (0 if ab_obj_rep["status"] == "already_applied" else 1)
        + (0 if e9_obj_rep["status"] == "already_applied" else 1)
        + (0 if ab_spr_rep["status"] == "already_applied" else 1)
        + (0 if e9_spr_rep["status"] == "already_applied" else 1)
    )

    after_sha: str | None = None
    if apply_now:
        assert safe_out is not None
        safe_out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="oos-harbor-stage-") as td:
            work = Path(td) / "work.sfc"

            # Reseal OOSOW192 directory CRC cleanly after our byte patches
            new_dir = lnl._encode_native_directory(
                bytes(buf), dir_entries, tail_actor_bank=tail_actor_bank, capacity=capacity, revision=revision,
            )
            buf[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = new_dir
            lnl.read_native_directory(bytes(buf), experimental_page_tile16=True)
            work.write_bytes(bytes(buf))

            # Apply 32 Tile16 defs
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

            # Apply 239 OW $30/$31 Map16 edits
            if ow_pending:
                tiles_file = Path(td) / "ow30_tiles.json"
                tiles_file.write_text(json.dumps(ow_pending, indent=2) + "\n", encoding="utf-8")
                run_z3ed(z3ed, [
                    "overworld-set-tiles",
                    f"--rom={work}",
                    f"--changes={tiles_file}",
                    "--write",
                    "--experimental-page-tile16",
                    "--format=json",
                ])

            # Replace 0x00AB & 0x00E9 objects FIRST (Copy-On-Write via hack_manifest.json,
            # which also syncs room & door pointers cleanly before header/layout/door edits!)
            ab_obj_rep = _sync_room_objects(z3ed, work, 0x00AB, ROOM_0AB_OBJECTS, apply=True)
            e9_obj_rep = _sync_room_objects(z3ed, work, 0x00E9, ROOM_0E9_OBJECTS, apply=True)

            # Room 0x00AB & 0x00E9 properties (blockset, palette, spriteset, layout, floor1, floor2, holewarp)
            for rid, props in ((0x00AB, ab_prop_pending), (0x00E9, e9_prop_pending)):
                for prop_name, prop_val in props.items():
                    run_z3ed(z3ed, [
                        "dungeon-set-room-property",
                        f"--rom={work}",
                        f"--room=0x{rid:04X}",
                        f"--property={prop_name}",
                        f"--value=0x{prop_val:02X}",
                        f"--manifest={MANIFEST_PATH}",
                        "--experimental-page-tile16",
                        "--format=json",
                    ])

            # Remove 0x00AB old doors (0 doors target) cleanly inside its freshly allocated unique COW stream:
            # Replace tail `f0ff 810a 6000 ffff` with `ffff` (+ 6 bytes 0xFF pad) and point door_ptr[0xAB]
            # at that final `ffff` terminator (matching vanilla/Oracle 0-door rooms like 0x0002).
            if ab_doors_to_remove:
                wbuf = bytearray(work.read_bytes())
                ab_pc_w, ab_len_w = _find_room_stream_pc(bytes(wbuf), 0x00AB)
                ab_tail_off = ab_pc_w + ab_len_w - 8
                ab_tail = bytes(wbuf[ab_tail_off : ab_tail_off + 8])
                if ab_tail == bytes.fromhex("f0ff810a6000ffff"):
                    wbuf[ab_tail_off : ab_tail_off + 8] = bytes.fromhex("ffffffffffffffff")
                    dp_snes = pc_to_snes(ab_tail_off)
                    dp_off = 0x0F83C0 + 0x00AB * 3
                    wbuf[dp_off : dp_off + 3] = bytes((dp_snes & 0xFF, (dp_snes >> 8) & 0xFF, (dp_snes >> 16) & 0xFF))
                    work.write_bytes(bytes(wbuf))
                else:
                    raise RuntimeError(f"Post-plan 0x00AB door tail mismatch: {ab_tail.hex()}")

            # Update 0x00E9 door tail in-place (exact 8-byte CAS swap inside its allocated stream;
            # identical byte length preserves the exact door pointer written by z3ed!)
            if e9_door_status != "already_applied":
                wbuf = bytearray(work.read_bytes())
                e9_pc_w, e9_len_w = _find_room_stream_pc(bytes(wbuf), 0x00E9)
                tail_off = e9_pc_w + e9_len_w - 8
                cur_tail = bytes(wbuf[tail_off : tail_off + 8])
                if cur_tail == ROOM_0E9_DOORS_BEFORE:
                    wbuf[tail_off : tail_off + 8] = ROOM_0E9_DOORS_AFTER
                    work.write_bytes(bytes(wbuf))
                elif cur_tail != ROOM_0E9_DOORS_AFTER:
                    raise RuntimeError(f"Post-plan 0x00E9 door tail mismatch: {cur_tail.hex()}")

            # Sync 0x00AB & 0x00E9 sprites
            ab_spr_rep = _sync_room_sprites(z3ed, work, 0x00AB, ROOM_0AB_SPRITES, apply=True)
            e9_spr_rep = _sync_room_sprites(z3ed, work, 0x00E9, ROOM_0E9_SPRITES, apply=True)

            shutil.copy2(work, safe_out)
            after_sha = sha256_file(safe_out)

    return {
        "mode": "apply" if apply_now else "dry-run",
        "input_rom": str(rom_path),
        "input_sha256": before_sha,
        "output_rom": str(safe_out) if safe_out else None,
        "output_sha256": after_sha,
        "pending_ops": pending_total,
        "byte_patches_total": len(byte_actions),
        "byte_patches_pending": sum(1 for a in byte_actions if a["status"] != "already_applied"),
        "sheet_0xE3": sheet_e3,
        "sheet_0xE6": sheet_e6,
        "tile16": {"total": len(TILE16_DEFS), "pending": len(t16_pending), "already_applied": t16_already},
        "ow30_cells": {"total": len(OW30_CELL_EDITS), "pending": len(ow_pending), "already_applied": ow_already},
        "room_0x00AB": {"props_pending": ab_prop_pending, "doors_removed": len(ab_doors_to_remove), "objects": ab_obj_rep, "sprites": ab_spr_rep},
        "room_0x00E9": {"props_pending": e9_prop_pending, "doors_status": e9_door_status, "objects": e9_obj_rep, "sprites": e9_spr_rep},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True, help="Input unpatched Rev5 base ROM")
    ap.add_argument("--out", type=Path, default=None, help="Output staged ROM path (omit for dry-run)")
    ap.add_argument("--z3ed", type=str, default=None, help="Explicit path to z3ed binary")
    args = ap.parse_args(argv)
    try:
        report = stage_harbor_and_intro_boat(args.rom, out_path=args.out, z3ed_bin=args.z3ed)
    except PermissionError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 3
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
