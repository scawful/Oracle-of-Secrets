#!/usr/bin/env python3
"""Generate D6 Goron Mines Split Wall/Door Kits & Yaze-Editable Art.

Implements Scawful's approved D6 Goron Mines art direction:
  - Floor (Row 6 HI[0..3]): Ash & ochre dusty sand ($25B0, $2DF2, $3634, $3A77)
  - F1 Upper Rooms (9 rooms: 077-079, 087-089, 097-099):
      Kit `d6_goron_timber` (Row $19, Pal $1A, Sync Style $83, Bank $63):
      Capcom MC Cave of Flames mine-timber walls (md02) + wood-beam doors.
  - B1/B2 Lower Rooms + Boss (10 rooms: 069, 0A8-0A9, 0B8-0B9, 0C8, 0D7-0DA):
      Kit `d6_goron_faceted` (Row $1A, expanded pal copy_of $0E, Sync Style $84, Bank $63):
      Capcom MC faceted deep rock walls (md04) + carved stone doors.

Strict hardware & safety guarantees:
  - 0 global $DF-$FE sheets consumed (WallSel_RemapBg in Bank $63).
  - 0 Bank $45 overlap with glacia_* ($458000-$459223), zora_dark_v10, or
    glacia_estate_doors ($45C000+).
  - Slot 6 ($180-$1BF) left 100% vanilla ($0DD tortoise boulders, $0DC Big Key
    chest, Rm $00B9 $13F objects, animated band $1B0-$1BF).
  - Slot 5 keeps the minecart tracks, eight door surround cells and four
    private rockfall cells. The common lamp graphics remain vanilla.
  - Floor fills ($0C1, $0CA-$0CB, $0DA-$0DB, $0EE-$0EF, $0FE-$0FF) untouched.
  - Lower sunken basin walls ($003/$004/$063/$064/$108-$10B) preserve $28/$2A jumps.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

SCRIPT_DIR = Path(__file__).resolve().parent
REPO = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import gen_wall_profiles as gwp  # noqa: E402
import mc_dungeon_kit as mck  # noqa: E402
import sheet_codec  # noqa: E402
import stage_wall_kit as swk  # noqa: E402
import sync_yaze_editable_art as ysync  # noqa: E402
import yaze_4bpp_kit as kit4  # noqa: E402

MC_STYLE_DIR = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/"
    "SePH Folder/Christmas_Present_2/_MC Style"
)
DEFAULT_BASE_ROM = REPO / "Roms/oos168.sfc"

F1_ROOMS = ["077", "078", "079", "087", "088", "089", "097", "098", "099"]
B_ROOMS = ["069", "0A8", "0A9", "0B8", "0B9", "0C8", "0D7", "0D8", "0D9", "0DA"]

# Proven FREE high-half chars in Slots 1, 2, 3 from full 19-room z3ed object traces.
# Excludes all door_chars, floor_chars (including $0C1), and non-wall traced chars.
F1_FREE_POOL = [
    # Slot 1 (34 free)
    0x040, 0x041, 0x042, 0x043, 0x044, 0x046, 0x047, 0x048,
    0x049, 0x04A, 0x04B, 0x04C, 0x04F, 0x050, 0x051, 0x052,
    0x053, 0x054, 0x056, 0x057, 0x058, 0x05B, 0x05C, 0x05F,
    0x060, 0x061, 0x064, 0x066, 0x068, 0x069, 0x06F, 0x070,
    0x071, 0x07F,
    # Slot 2 (16 free)
    0x080, 0x081, 0x094, 0x095, 0x09A, 0x09B, 0x09C, 0x09E,
    0x09F, 0x0A6, 0x0A7, 0x0AB, 0x0AC, 0x0AD, 0x0AE, 0x0AF,
    # Slot 3 (18 free)
    0x0C7, 0x0CE, 0x0CF, 0x0D2, 0x0D3, 0x0D4, 0x0D5, 0x0D6,
    0x0D7, 0x0DE, 0x0DF, 0x0E9, 0x0EA, 0x0EB, 0x0F5, 0x0F9,
    0x0FA, 0x0FB,
]

B_FREE_POOL = [
    # Slot 1 (42 free)
    0x040, 0x041, 0x042, 0x043, 0x044, 0x046, 0x047, 0x048,
    0x049, 0x04A, 0x04B, 0x04C, 0x04D, 0x04E, 0x04F, 0x050,
    0x051, 0x052, 0x053, 0x054, 0x056, 0x057, 0x058, 0x05B,
    0x05C, 0x05D, 0x05E, 0x05F, 0x060, 0x061, 0x064, 0x066,
    0x068, 0x069, 0x06D, 0x06E, 0x06F, 0x070, 0x071, 0x07D,
    0x07E, 0x07F,
    # Slot 2 (15 free — $0AC reserved for obj $FF4 in Rm $00D8)
    0x080, 0x081, 0x094, 0x095, 0x09A, 0x09B, 0x09C, 0x09E,
    0x09F, 0x0A6, 0x0A7, 0x0AB, 0x0AD, 0x0AE, 0x0AF,
    # Slot 3 (14 free — $0C1 + $0E9/$0EA/$0F9/$0FA reserved)
    0x0C7, 0x0CE, 0x0CF, 0x0D2, 0x0D3, 0x0D4, 0x0D5, 0x0D6,
    0x0D7, 0x0DE, 0x0DF, 0x0EB, 0x0F5, 0x0FB,
]

# Non-wall traced chars per tier (extra defensive check in addition to floor_chars/door_chars)
F1_PROTECTED_NONWALL = {
    0x008, 0x015, 0x018, 0x019, 0x01A,
    0x045, 0x04D, 0x04E, 0x055, 0x05D, 0x05E, 0x062, 0x063,
    0x06A, 0x06B, 0x06C, 0x06D, 0x06E, 0x07A, 0x07B, 0x07C, 0x07D, 0x07E,
    0x0B8, 0x0B9,
    0x0C6, 0x0C8, 0x0C9, 0x0CA, 0x0CB, 0x0CC, 0x0CD, 0x0D8, 0x0D9, 0x0DA,
    0x0DB, 0x0DC, 0x0DD, 0x0E0, 0x0E1, 0x0E2, 0x0E3, 0x0E4, 0x0E5, 0x0E6,
    0x0E7, 0x0EC, 0x0ED, 0x0EE, 0x0EF, 0x0F0, 0x0F1, 0x0F2, 0x0F3, 0x0F4,
    0x0F6, 0x0F7, 0x0FC, 0x0FD, 0x0FE, 0x0FF,
}

B_PROTECTED_NONWALL = {
    0x008, 0x015, 0x018, 0x02E, 0x02F, 0x03E, 0x03F,
    0x045, 0x055, 0x062, 0x063, 0x06A, 0x06B, 0x06C, 0x07A, 0x07B, 0x07C,
    0x09D, 0x0AC, 0x0B8, 0x0B9,
    0x0C6, 0x0C8, 0x0C9, 0x0CA, 0x0CB, 0x0CC, 0x0CD, 0x0D0, 0x0D8, 0x0D9,
    0x0DA, 0x0DB, 0x0DC, 0x0DD, 0x0E0, 0x0E1, 0x0E2, 0x0E3, 0x0E4, 0x0E5,
    0x0E6, 0x0E7, 0x0E9, 0x0EA, 0x0EC, 0x0ED, 0x0EE, 0x0EF, 0x0F0, 0x0F1,
    0x0F2, 0x0F3, 0x0F4, 0x0F6, 0x0F7, 0x0F9, 0x0FA, 0x0FC, 0x0FD, 0x0FE,
    0x0FF,
}

# Slot 5 chars reserved for 0x31 minecart tracks + switch/chest props (never alter!)
D6_SLOT5_TRACK_RESERVE = set(range(0x142, 0x150)) | set(range(0x152, 0x160)) | set(range(0x162, 0x170)) | set(range(0x172, 0x180))

# Private to the Goron profiles. These wall-decoration / Somaria cells are
# absent from the mine's rooms and its track objects. Slot 5 uses low colors.
D6_RUBBLE_CHARS = {
    "loose_rubble": (0x142, 0x152),
    "cracked_rubble": (0x143, 0x153),
}


def install_rubble(sheet_tiles: list[list[list[int]]]) -> None:
    folder = REPO / "Dungeons/Objects/Data"
    for name, (top, bottom) in D6_RUBBLE_CHARS.items():
        with Image.open(folder / f"{name}.png") as image:
            if image.mode != "P" or image.size != (16, 16) or image.getextrema()[1] > 7:
                raise ValueError(f"{name} requires a 16x16 indexed 3bpp image")
            for y_origin, char in ((0, top), (8, bottom)):
                tile = []
                for y in range(y_origin, y_origin + 8):
                    row = [image.getpixel((x, y)) for x in range(16)]
                    if row[:8] != row[8:][::-1]:
                        raise ValueError(f"{name} must match the object's horizontal flip")
                    tile.append(row[:8])
                sheet_tiles[char & 0x3F] = tile
        # Both stages use BG palette row 7 and the native two-row drawing format.
        words = (0x8002, 0x1C00 | top, 0x5C00 | top,
                 0x0002, 0x1C00 | bottom, 0x5C00 | bottom, 0)
        (folder / f"{name}.bin").write_bytes(struct.pack("<7H", *words))


D6_SAND_WORDS = ["$25B0", "$2DF2", "$3634", "$3A77"]

D6_SPECS: list[dict[str, Any]] = [
    {
        "kit": "d6_goron_timber",
        "profile": "d6_goron_timber",
        "group": "d6_goron_f1",
        "label": "D6 Goron Mines F1 — MC Mine Timber Walls, Wood Doors — Ash & Ochre",
        "inventory_id": "D6F1",
        "private_row": "0x19",
        "palette_id": "0x1A",
        "sync_style": "0x83",
        "rooms": F1_ROOMS,
        "free_pool": F1_FREE_POOL,
        "protected_nonwall": F1_PROTECTED_NONWALL,
        "donor": "minish_dungeon_02.png",
        "donor_wall_ramp": [0x0864, 0x10EC, 0x1972, 0x2617, 0x3ABB, 0x533E, 0x6BDF],
        "donor_door_ramp": [0x0843, 0x10A8, 0x1930, 0x25D4, 0x3678, 0x4B1B, 0x5F9E],
        "wall_coords": {
            "north": (256, 0),
            "south": (256, 32),
            "west": (224, 0),
        },
        "door_theme": "timber",
        "pal_splices": [
            {"first": 0, "words": ["$14A6", "$18E9", "$1D2B", "$216E", "$29D1", "$3234", "$3E76"]},
            {"first": 8, "words": ["$14A6", "$18E9", "$1D2B", "$216E", "$29D1", "$3234", "$3E76"]},
            # Row 3 low, colors 3 and 4: metal on retained mine fixtures.
            {"first": 17, "words": ["$3611", "$4AB6"]},
            {"first": 23, "words": ["$10A6", "$18E9", "$1D2C", "$258E", "$2DD1", "$3A33", "$4296"]},
            {"first": 38, "words": ["$0843", "$10A7", "$190B", "$216F", "$14C8", "$29B1", "$190C"]},
            {"first": 53, "words": ["$10A6", "$18E9", "$1D4C", "$258F", "$2DF2", "$3A55", "$42B7"]},
            {"first": 68, "words": D6_SAND_WORDS},
            {"first": 83, "words": ["$0C63", "$14A7", "$1D0B", "$254F", "$29B3", "$0843", "$0843"]},
        ],
    },
    {
        "kit": "d6_goron_faceted",
        "profile": "d6_goron_faceted",
        "group": "d6_goron_lower",
        "label": "D6 Goron Mines B1/B2 — MC Faceted Rock Walls, Stone Doors — Ash & Ochre",
        "inventory_id": "D6B",
        "private_row": "0x1A",
        "palette_id": None,
        "sync_style": "0x84",
        "rooms": B_ROOMS,
        "free_pool": B_FREE_POOL,
        "protected_nonwall": B_PROTECTED_NONWALL,
        "donor": "minish_dungeon_04.png",
        "donor_wall_ramp": [0x0864, 0x10CA, 0x192F, 0x25B4, 0x3658, 0x46FC, 0x5F9E],
        "donor_door_ramp": [0x0864, 0x14A8, 0x1D0E, 0x2993, 0x3A37, 0x4ADB, 0x5F5E],
        "wall_coords": {
            "north": (256, 0),
            "south": (256, 32),
            "west": (224, 0),
        },
        "door_theme": "stone",
        "pal_splices": [
            {"first": 0, "words": ["$14A5", "$1CE7", "$252A", "$2D6D", "$31AF", "$3A12", "$4675"]},
            {"first": 8, "words": ["$14A5", "$1CE7", "$252A", "$2D6D", "$31AF", "$3A12", "$4675"]},
            {"first": 17, "words": ["$39EF", "$52D6"]},
            {"first": 23, "words": ["$14A5", "$1CE7", "$252A", "$296C", "$31AE", "$3A11", "$4274"]},
            {"first": 38, "words": ["$0843", "$10A7", "$190B", "$216F", "$14C8", "$29B1", "$190C"]},
            {"first": 53, "words": ["$18A6", "$1D08", "$254B", "$2D8E", "$35D0", "$3A32", "$4675"]},
            {"first": 68, "words": D6_SAND_WORDS},
            {"first": 83, "words": ["$0C63", "$14A7", "$1D0B", "$254F", "$29B3", "$0843", "$0843"]},
        ],
    },
]


def _make_pal16_from_splice(splice_words: list[str]) -> list[int]:
    vals = [mck.parse_word(w) for w in splice_words]
    if len(vals) < 7:
        vals.extend([0] * (7 - len(vals)))
    return [0] + vals[:7] + [0] * 8


def _clone_tile(t: list[list[int]]) -> list[list[int]]:
    return [row[:] for row in t]


def _add_bomb_cracks(tile: list[list[int]], mask_coords: list[tuple[int, int]]) -> list[list[int]]:
    out = _clone_tile(tile)
    for x, y in mask_coords:
        if 0 <= x < 8 and 0 <= y < 8:
            out[y][x] = 1
        if 0 <= x + 1 < 8 and 0 <= y < 8 and out[y][x + 1] > 2:
            out[y][x + 1] = 2
    return out


def _apply_timber_doors(
    slot0: list[list[list[int]]],
    slot2: list[list[list[int]]],
    slot5: list[list[list[int]]],
    donors: dict[str, Image.Image],
    door_ramp: list[tuple[int, int, int]],
    north_t: list[list[list[list[int]]]],
    west_t: list[list[list[list[int]]]],
) -> set[int]:
    """Skin D6 Slot 0/2/5 with literal Capcom md02 wooden-beam doors & bomb cracks."""
    md02 = donors["minish_dungeon_02.png"]
    modified: set[int] = set()

    def s0(idx: int, tile: list[list[int]]) -> None:
        slot0[idx] = _clone_tile(tile)
        modified.add(idx)

    def s2(idx: int, tile: list[list[int]]) -> None:
        slot2[idx] = _clone_tile(tile)
        modified.add(0x080 + idx)

    def s5(idx: int, tile: list[list[int]]) -> None:
        slot5[idx] = _clone_tile(tile)
        modified.add(0x140 + idx)

    # 1) N/S Open (0x00, 0x0A Fancy Exit arch, 0x36/0x38) from md02 (320, 64, 6x4)
    dn_t = mck.crop_tiles(md02, 320, 64, 6, 4, door_ramp, forbid_zero=True)
    s5(0x10, dn_t[0][0])  # $150
    s5(0x20, dn_t[1][0])  # $160
    s5(0x00, dn_t[2][0])  # $140
    s5(0x30, [[2 if v >= 4 else v for v in row] for row in dn_t[3][0]])  # $170
    s2(0x08, dn_t[0][1])  # $088
    s2(0x09, dn_t[0][2])  # $089
    s0(0x08, dn_t[1][1])  # $008
    s0(0x18, dn_t[2][1])  # $018

    # 2) N/S Locked (0x1C) from md02 (336, 128, 6x4)
    dl_arch = mck.crop_tiles(md02, 336, 128, 6, 4, door_ramp, forbid_zero=True)
    dl_lock = mck.crop_iron_tiles(md02, 336, 128, 6, 4, preserve_bright_keyhole=True)
    s2(0x02, dl_arch[0][1])  # $082
    s2(0x03, dl_arch[0][2])  # $083
    s0(0x00, dl_lock[1][1])  # $000
    s0(0x10, dl_lock[2][1])  # $010
    s0(0x02, dl_lock[1][2])  # $002
    s0(0x12, dl_lock[2][2])  # $012

    # 3) N/S Big Key (0x1E) from md02 (416, 160, 6x4)
    dbk_t = mck.crop_iron_tiles(md02, 416, 160, 6, 4, preserve_bright_keyhole=True)
    s0(0x01, dbk_t[1][2])  # $001
    s0(0x11, dbk_t[2][2])  # $011

    # 4) N/S Shutter (0x18, 0x36, 0x38) — wood jambs + horizontal slats
    ns_t = mck.crop_iron_tiles(md02, 400, 0, 4, 2, preserve_bright_keyhole=False)
    s0(0x24, dn_t[1][1])  # $024
    s0(0x34, dn_t[2][1])  # $034
    s0(0x25, [ns_t[0][0][y][:2] + ns_t[0][1][y][2:] for y in range(8)])  # $025
    s0(0x35, [ns_t[1][0][y][:2] + ns_t[1][1][y][2:] for y in range(8)])  # $035

    # 5) N/S Lower Normal (0x02) & One-Sided Shutter
    s0(0x2C, dn_t[0][1])     # $02C
    s0(0x2D, dn_t[0][2])     # $02D
    s0(0x0D, dn_t[2][1])     # $00D
    s2(0x30, dl_arch[0][1])  # $0B0
    s2(0x31, dl_arch[0][2])  # $0B1
    s0(0x0C, dn_t[2][1])     # $00C

    # 6) W/E Open (0x00) from md02 (352, 160, 4x6) hflip
    dw_t = mck.crop_tiles(md02, 352, 160, 4, 6, door_ramp, hflip=True, forbid_zero=True)
    s5(0x11, dw_t[0][0])  # $151
    s5(0x21, dw_t[0][1])  # $161
    s5(0x01, dw_t[0][2])  # $141
    s5(0x31, [[2 if v >= 4 else v for v in row] for row in dw_t[0][3]])  # $171
    s2(0x0A, dw_t[1][0])  # $08A
    s2(0x0B, dw_t[2][0])  # $08B
    s0(0x09, dw_t[1][1])  # $009
    s0(0x0A, dw_t[1][2])  # $00A

    # 7) W/E Locked (0x1C) from md02 (448, 80, 3x6)
    dwl_arch = mck.crop_tiles(md02, 448, 80, 3, 6, door_ramp, forbid_zero=True)
    dwl_lock = mck.crop_iron_tiles(md02, 448, 80, 3, 6, preserve_bright_keyhole=True)
    s2(0x04, dw_t[1][0])      # $084
    s2(0x05, dw_t[2][0])      # $085
    s0(0x03, dwl_arch[1][1])  # $003
    s0(0x04, dwl_arch[1][2])  # $004
    s0(0x05, dwl_lock[2][1])  # $005
    s0(0x06, dwl_lock[2][2])  # $006
    s0(0x13, dwl_lock[2][1])  # $013
    s0(0x14, dwl_lock[2][2])  # $014

    # 8) W/E Shutter (0x18, 0x36, 0x38) from md02 (384, 0, 2x4)
    ew_s = mck.crop_iron_tiles(md02, 384, 0, 2, 4, preserve_bright_keyhole=False)
    s0(0x26, dw_t[1][1])  # $026
    s0(0x27, dw_t[1][2])  # $027
    s0(0x36, ew_s[0][0])  # $036
    s0(0x37, ew_s[0][1])  # $037

    # 9) W/E Lower Normal (0x02) & One-Sided ($03C/$03D/$01D/$0B2/$0B3/$01C/$01B)
    s0(0x3C, dw_t[1][0])      # $03C
    s0(0x3D, dw_t[2][0])      # $03D
    s0(0x1D, dw_t[1][2])      # $01D
    s2(0x32, dw_t[1][0])      # $0B2
    s2(0x33, dw_t[2][0])      # $0B3
    s0(0x1C, dw_t[1][2])      # $01C

    # 10) Bombable Walls (0x2E) N/S & W/E — seamless wood beams + dark crack center
    cr_tl = [(5, 3), (6, 4), (4, 5), (7, 5), (5, 6), (6, 7)]
    cr_tr = [(2, 3), (1, 4), (3, 5), (0, 5), (2, 6), (1, 7)]
    cr_bl = [(6, 0), (5, 1), (4, 2), (6, 2), (3, 3), (5, 4)]
    cr_br = [(1, 0), (2, 1), (3, 2), (1, 2), (4, 3), (2, 4)]
    s2(0x10, north_t[0][0])  # $090
    s2(0x11, north_t[0][1])  # $091
    s2(0x16, north_t[1][0])  # $096
    s2(0x17, north_t[1][1])  # $097
    s2(0x22, north_t[3][0])  # $0A2
    s2(0x23, north_t[3][1])  # $0A3
    s2(0x0C, _add_bomb_cracks(north_t[1][0], cr_tl))  # $08C
    s2(0x0D, _add_bomb_cracks(north_t[1][1], cr_tr))  # $08D
    s2(0x0E, _add_bomb_cracks(north_t[2][0], cr_bl))  # $08E
    s2(0x0F, _add_bomb_cracks(north_t[2][1], cr_br))  # $08F

    s2(0x12, west_t[0][0])  # $092
    s2(0x13, west_t[0][3])  # $093
    s2(0x28, west_t[0][0])  # $0A8
    s2(0x2A, west_t[0][3])  # $0AA
    s2(0x3B, west_t[0][1])  # $0BB
    s2(0x3C, _add_bomb_cracks(west_t[0][1], cr_tl))  # $0BC
    s2(0x3D, _add_bomb_cracks(west_t[0][2], cr_tr))  # $0BD
    s2(0x3E, _add_bomb_cracks(west_t[1][1], cr_bl))  # $0BE
    s2(0x3F, _add_bomb_cracks(west_t[1][2], cr_br))  # $0BF

    return modified


def _apply_stone_doors(
    slot0: list[list[list[int]]],
    slot2: list[list[list[int]]],
    slot5: list[list[list[int]]],
    donors: dict[str, Image.Image],
    door_ramp: list[tuple[int, int, int]],
    north_t: list[list[list[list[int]]]],
    west_t: list[list[list[list[int]]]],
) -> set[int]:
    """Skin B1/B2 Slot 0/2/5 with literal Capcom md04/ex24 carved stone doors & bomb cracks."""
    md04 = donors["minish_dungeon_04.png"]
    ex24 = donors["minish_example_24.png"]
    modified: set[int] = set()

    def s0(idx: int, tile: list[list[int]]) -> None:
        slot0[idx] = _clone_tile(tile)
        modified.add(idx)

    def s2(idx: int, tile: list[list[int]]) -> None:
        slot2[idx] = _clone_tile(tile)
        modified.add(0x080 + idx)

    def s5(idx: int, tile: list[list[int]]) -> None:
        slot5[idx] = _clone_tile(tile)
        modified.add(0x140 + idx)

    # 1) N/S Open from ex24 (208, 16, 6x4)
    dn_t = mck.crop_tiles(ex24, 208, 16, 6, 4, door_ramp, forbid_zero=True)
    s5(0x10, dn_t[0][0])  # $150
    s5(0x20, dn_t[1][0])  # $160
    s5(0x00, dn_t[2][0])  # $140
    s5(0x30, [[2 if v >= 4 else v for v in row] for row in dn_t[3][0]])  # $170
    s2(0x08, dn_t[0][1])  # $088
    s2(0x09, dn_t[0][2])  # $089
    s0(0x08, dn_t[1][1])  # $008
    s0(0x18, dn_t[2][1])  # $018

    # 2) N/S Locked ($1C) from md04 (336, 128, 6x4)
    dl_arch = mck.crop_tiles(md04, 336, 128, 6, 4, door_ramp, forbid_zero=True)
    dl_lock = mck.crop_iron_tiles(md04, 336, 128, 6, 4, preserve_bright_keyhole=True)
    s2(0x02, dl_arch[0][1])  # $082
    s2(0x03, dl_arch[0][2])  # $083
    s0(0x00, dl_lock[1][1])  # $000
    s0(0x10, dl_lock[2][1])  # $010
    s0(0x02, dl_lock[1][2])  # $002
    s0(0x12, dl_lock[2][2])  # $012

    # 3) N/S Big Key ($1E) from md04 (416, 160, 6x4)
    dbk_t = mck.crop_iron_tiles(md04, 416, 160, 6, 4, preserve_bright_keyhole=True)
    s0(0x01, dbk_t[1][2])  # $001
    s0(0x11, dbk_t[2][2])  # $011

    # 4) N/S Shutter ($18/$36/$38)
    ns_t = mck.crop_iron_tiles(md04, 400, 0, 4, 2, preserve_bright_keyhole=False)
    s0(0x24, dn_t[1][1])  # $024
    s0(0x34, dn_t[2][1])  # $034
    s0(0x25, [ns_t[0][0][y][:2] + ns_t[0][1][y][2:] for y in range(8)])  # $025
    s0(0x35, [ns_t[1][0][y][:2] + ns_t[1][1][y][2:] for y in range(8)])  # $035

    # 5) N/S Lower Normal ($02)
    s0(0x2C, dn_t[0][1])     # $02C
    s0(0x2D, dn_t[0][2])     # $02D
    s0(0x0D, dn_t[2][1])     # $00D
    s2(0x30, dl_arch[0][1])  # $0B0
    s2(0x31, dl_arch[0][2])  # $0B1
    s0(0x0C, dn_t[2][1])     # $00C

    # 6) W/E Open ($00) from ex24 (272, 80, 4x6) hflip
    dw_t = mck.crop_tiles(ex24, 272, 80, 4, 6, door_ramp, hflip=True, forbid_zero=True)
    s5(0x11, dw_t[0][0])  # $151
    s5(0x21, dw_t[0][1])  # $161
    s5(0x01, dw_t[0][2])  # $141
    s5(0x31, [[2 if v >= 4 else v for v in row] for row in dw_t[0][3]])  # $171
    s2(0x0A, dw_t[1][0])  # $08A
    s2(0x0B, dw_t[2][0])  # $08B
    s0(0x09, dw_t[1][1])  # $009
    s0(0x0A, dw_t[1][2])  # $00A

    # 7) W/E Locked ($1C) from md04 (448, 80, 3x6)
    dwl_arch = mck.crop_tiles(md04, 448, 80, 3, 6, door_ramp, forbid_zero=True)
    dwl_lock = mck.crop_iron_tiles(md04, 448, 80, 3, 6, preserve_bright_keyhole=True)
    s2(0x04, dw_t[1][0])      # $084
    s2(0x05, dw_t[2][0])      # $085
    s0(0x03, dwl_arch[1][1])  # $003
    s0(0x04, dwl_arch[1][2])  # $004
    s0(0x05, dwl_lock[2][1])  # $005
    s0(0x06, dwl_lock[2][2])  # $006
    s0(0x13, dwl_lock[2][1])  # $013
    s0(0x14, dwl_lock[2][2])  # $014

    # 8) W/E Shutter ($18/$36/$38) from ex24 (24, 104, 3x6)
    ew_arch = mck.crop_tiles(ex24, 24, 104, 3, 6, door_ramp, forbid_zero=True)
    ew_shut = mck.crop_iron_tiles(ex24, 24, 104, 3, 6, preserve_bright_keyhole=False)
    s0(0x26, ew_arch[1][1])  # $026
    s0(0x27, ew_arch[1][2])  # $027
    s0(0x36, ew_shut[2][1])  # $036
    s0(0x37, ew_shut[2][2])  # $037

    # 9) W/E Lower Normal ($02)
    s0(0x3C, dw_t[1][0])      # $03C
    s0(0x3D, dw_t[2][0])      # $03D
    s0(0x1D, dw_t[1][2])      # $01D
    s2(0x32, dw_t[1][0])      # $0B2
    s2(0x33, dw_t[2][0])      # $0B3
    s0(0x1C, dw_t[1][2])      # $01C

    # 10) Bombable Walls ($2E) in Rm $00D9 East / Rm $00DA West (carved stone cracks!)
    cr_tl = [(5, 3), (6, 4), (4, 5), (7, 5), (5, 6), (6, 7)]
    cr_tr = [(2, 3), (1, 4), (3, 5), (0, 5), (2, 6), (1, 7)]
    cr_bl = [(6, 0), (5, 1), (4, 2), (6, 2), (3, 3), (5, 4)]
    cr_br = [(1, 0), (2, 1), (3, 2), (1, 2), (4, 3), (2, 4)]
    s2(0x10, north_t[0][0])  # $090
    s2(0x11, north_t[0][1])  # $091
    s2(0x16, north_t[1][0])  # $096
    s2(0x17, north_t[1][1])  # $097
    s2(0x22, north_t[3][0])  # $0A2
    s2(0x23, north_t[3][1])  # $0A3
    s2(0x0C, _add_bomb_cracks(north_t[1][0], cr_tl))  # $08C
    s2(0x0D, _add_bomb_cracks(north_t[1][1], cr_tr))  # $08D
    s2(0x0E, _add_bomb_cracks(north_t[2][0], cr_bl))  # $08E
    s2(0x0F, _add_bomb_cracks(north_t[2][1], cr_br))  # $08F

    s2(0x12, west_t[0][0])  # $092
    s2(0x13, west_t[0][3])  # $093
    s2(0x28, west_t[0][0])  # $0A8
    s2(0x2A, west_t[0][3])  # $0AA
    s2(0x3B, west_t[0][1])  # $0BB
    s2(0x3C, _add_bomb_cracks(west_t[0][1], cr_tl))  # $0BC
    s2(0x3D, _add_bomb_cracks(west_t[0][2], cr_tr))  # $0BD
    s2(0x3E, _add_bomb_cracks(west_t[1][1], cr_bl))  # $0BE
    s2(0x3F, _add_bomb_cracks(west_t[1][2], cr_br))  # $0BF

    return modified


def _wall_motifs(north_tiles, south_tiles, west_tiles, floor_tile):
    """Adapt the selected straight donor faces to the native corner, slope and pit drawers."""
    def pixels(tiles):
        return [[pixel for tile in band for pixel in tile[y]]
                for band in tiles for y in range(8)]

    north = pixels(north_tiles)
    south = pixels(south_tiles)
    west = pixels(west_tiles)

    def tile(sample, left=0, top=0):
        return [[sample(left + x, top + y) for x in range(8)] for y in range(8)]

    def miter(horizontal, vertical, concave):
        def sample(x, y):
            use_north_face = (x >= y) == concave
            return horizontal(x, y) if use_north_face else vertical(x, y)
        return sample

    # The north and south are different donor drawings. Mirroring a complete
    # NW corner reverses both the face lighting and the straight strip phase.
    # Only the four diagonal tiles per orientation need a unique character.
    def corner_seams(concave):
        seams = []
        for east, south_facing in [(False, False), (False, True), (True, False), (True, True)]:
            horizontal = south if south_facing else north
            def sample(x, y):
                u = 31 - x if east else x
                v = 31 - y if south_facing else y
                if (u >= v) == concave:
                    return horizontal[y][x % 16]
                return west[y % 16][u]
            seams.append([tile(sample, (3 - i if east else i) * 8,
                               (3 - i if south_facing else i) * 8) for i in range(4)])
        return seams

    # $018C58 draws just five Tile8s before stepping one column east and one
    # north. The depth stays constant across a join and one motif fits 8px.
    def diagonal(x, y):
        depth = x + y
        if y < 8:
            # The ceiling-facing half of word 0 shares the dark roof color.
            # Keep the remaining wedge in the five brown row-7 material tones.
            return 7 if depth < 7 else min(5, north[depth][(2 * x) % 16])
        if y < 32:
            return north[min(31, depth)][(2 * x) % 16]
        # Walkable word 4 touches floor 9 at all eight authored upper slopes.
        # Retain the native sand grain and soften its first diagonal pixels.
        sand = floor_tile[y & 7][x]
        shadow = x + (y & 7)
        return max(1, sand - max(0, 4 - shadow))

    # Native deep objects repeat one 8px motif. Their private row-7 graphic
    # keeps the visible wall at its contact and opens into the existing pit.
    def pit_shade(index, depth):
        if depth >= 14:
            return 0
        if depth >= 12:
            return int(index >= 4)
        return max(1, min(5, index - 1))

    def deep_north(x, y):
        return pit_shade(north[min(31, 2 * y)][(2 * x) % 16], y)

    def deep_west(x, y):
        return pit_shade(west[(2 * y) % 16][min(31, 2 * x)], x)

    inside = miter(deep_north, deep_west, True)
    outside = miter(deep_north, deep_west, False)
    # Shared by $007/$008/$067/$068, $118..$11B and $FA2..$FA5.
    # Preserve native object words, including their H/V bits and tile types.
    pit = {
        0x06A: tile(deep_north), 0x07A: tile(deep_north, top=8),
        0x06B: tile(deep_west), 0x06C: tile(deep_west, left=8),
        0x07B: tile(inside), 0x045: tile(inside, 8, 8),
        0x07C: tile(outside), 0x055: tile(outside, 8, 8),
    }
    diagonal_column = [tile(diagonal, top=8 * row) for row in range(5)]
    return corner_seams(True), corner_seams(False), diagonal_column, pit


def _build_cart_stop_tiles() -> list[list[list[int]]]:
    """Draw the 16x16 $00DA cart buffer stop (indices 1..7) split into 4 8x8 tiles."""
    art = Image.new("P", (16, 16), 5)
    draw = ImageDraw.Draw(art)
    draw.rectangle((0, 0, 15, 15), fill=4)
    draw.rectangle((1, 1, 14, 13), fill=5)
    draw.rectangle((1, 13, 14, 15), fill=2)
    draw.rectangle((2, 2, 13, 12), fill=1)
    draw.rectangle((3, 3, 12, 11), fill=4)
    draw.rectangle((3, 4, 4, 12), fill=3)
    draw.rectangle((11, 4, 12, 12), fill=3)
    draw.rectangle((3, 6, 12, 8), fill=2)
    draw.rectangle((4, 6, 11, 6), fill=6)
    draw.rectangle((5, 7, 10, 7), fill=4)
    draw.point([(4, 3), (11, 3), (4, 9), (11, 9)], fill=7)
    tiles: list[list[list[int]]] = []
    for i in range(4):
        ox, oy = (i % 2) * 8, (i // 2) * 8
        tiles.append([[int(art.getpixel((ox + dx, oy + dy))) for dx in range(8)] for dy in range(8)])
    return tiles


def _build_one_kit(
    spec: dict[str, Any],
    rom: bytes,
    rom_sha: str,
    donors: dict[str, Image.Image],
    manifest: dict[str, Any],
) -> None:
    kit_name = spec["kit"]
    prof_name = spec["profile"]
    free_pool = list(spec["free_pool"])
    protected_nw = set(spec["protected_nonwall"])

    # Load base blk=$04 sheets ($02, $03, $12, $09, $29) cleanly from read-only base ROM
    slots_3bpp: dict[int, list[list[list[int]]]] = {
        0: mck.load_rom_sheet_3bpp(rom, 0x02),
        1: mck.load_rom_sheet_3bpp(rom, 0x03),
        2: mck.load_rom_sheet_3bpp(rom, 0x12),
        3: mck.load_rom_sheet_3bpp(rom, 0x09),
        5: mck.load_rom_sheet_3bpp(rom, 0x29),
    }

    # Quantize donor pixels against the authored tile indices. Runtime colors
    # and editor swatches can change without changing the packed wall patterns.
    wall_ramp = [mck.bgr555_to_rgb(word) for word in spec["donor_wall_ramp"]]
    door_ramp = [mck.bgr555_to_rgb(word) for word in spec["donor_door_ramp"]]

    donor_im = donors[spec["donor"]]
    wc = spec["wall_coords"]
    north_t = mck.crop_tiles(donor_im, *wc["north"], 2, 4, wall_ramp, forbid_zero=True)
    south_t = mck.crop_tiles(donor_im, *wc["south"], 2, 4, wall_ramp, forbid_zero=True)
    west_t = mck.crop_tiles(donor_im, *wc["west"], 4, 2, wall_ramp, forbid_zero=True)
    sand_char = gwp.rom_word(rom, gwp.OBJ_TABLE_PC + 9 * 16) & 0x3FF
    sand_tile = slots_3bpp[sand_char >> 6][sand_char & 0x3F]
    outer_t, inner_t, diags, deep_glyphs = _wall_motifs(north_t, south_t, west_t, sand_tile)
    for ch, glyph in deep_glyphs.items():
        slots_3bpp[1][ch & 0x3F] = glyph

    # ALTTP mirrors the center half of the closed lock in each orientation.
    # Preserve the centered Small Key/Big Key indicators and shared door
    # art $013/$014. Ordinary floor edging $049 and boss trim also draw $014.
    # The donor jamb, lintel and the independently drawn open/shutter states
    # continue to use this room's timber or carved-stone surfaces.
    key_centers = {ch: slots_3bpp[0][ch] for ch in
                   (0x01, 0x11, 0x02, 0x12, 0x05, 0x06, 0x13, 0x14)}

    # Apply themed doors into Slot 0, Slot 2 door cells, Slot 5 surround cells
    if spec["door_theme"] == "timber":
        door_mod = _apply_timber_doors(
            slots_3bpp[0], slots_3bpp[2], slots_3bpp[5], donors, door_ramp, north_t, west_t
        )
    else:
        door_mod = _apply_stone_doors(
            slots_3bpp[0], slots_3bpp[2], slots_3bpp[5], donors, door_ramp, north_t, west_t
        )

    for ch, centered_lock in key_centers.items():
        slots_3bpp[0][ch] = centered_lock

    mck.verify_slot5_no_black_holes(slots_3bpp[5])
    install_rubble(slots_3bpp[5])
    rubble_chars = {ch for pair in D6_RUBBLE_CHARS.values() for ch in pair}
    if door_mod & D6_SLOT5_TRACK_RESERVE:
        bad = sorted(door_mod & D6_SLOT5_TRACK_RESERVE)
        raise RuntimeError(f"{kit_name}: door_mod touched Slot-5 tracks {[f'{x:03X}' for x in bad]}")

    # Guard: free_pool must not intersect doors, floors, animated $1B0-$1CF, or tier non-wall chars!
    rooms_int = [int(r, 16) for r in spec["rooms"]]
    forbidden = (
        gwp.floor_chars(rom, rooms_int)
        | gwp.door_chars(rom)
        | protected_nw
        | door_mod
        | set(range(0x1B0, 0x1D0))
    )
    bad_free = [c for c in free_pool if c in forbidden]
    if bad_free:
        raise RuntimeError(f"{kit_name}: free_pool overlaps protected chars {[f'{c:03X}' for c in bad_free]}")

    # Allocate 65 high-half wall/corner/diag/ledge chars cleanly out of free_pool
    alloc_cursor = 0
    wall_targets: set[int] = set()

    def alloc(tile: list[list[int]]) -> int:
        nonlocal alloc_cursor
        if alloc_cursor >= len(free_pool):
            raise RuntimeError(f"{kit_name}: exhausted free_pool ({len(free_pool)} chars)")
        ch = free_pool[alloc_cursor]
        alloc_cursor += 1
        sl = ch >> 6
        assert sl in (1, 2, 3), f"Expected high-half slot 1-3, got slot {sl} (${ch:03X})"
        slots_3bpp[sl][ch & 0x3F] = _clone_tile(tile)
        wall_targets.add(ch)
        return ch

    # Upper walls + dedicated lower jumpable ledge rim glyphs
    c_north = [[alloc(north_t[r][c]) for c in range(2)] for r in range(4)]
    c_south = [[alloc(south_t[r][c]) for c in range(2)] for r in range(4)]
    c_west = [[alloc(west_t[r][c]) for c in range(4)] for r in range(2)]
    c_diag = [alloc(d) for d in diags]  # d0..d3 solid/slope, d4 walkable floor shadow
    c_outer = [[alloc(outer_t[r][c]) for c in range(4)] for r in range(4)]
    c_inner = [[alloc(inner_t[r][c]) for c in range(4)] for r in range(4)]
    # Dedicated jumpable ledge clones for $003/$004 ($28 N/S) & $063/$064 ($2A W/E)
    c_ledge_ns = [alloc(north_t[0][0]), alloc(north_t[0][1])]
    c_ledge_we = [alloc(west_t[0][0]), alloc(west_t[1][0])]

    tile_types: dict[int, int] = {}
    for g in c_north + c_south + c_west + c_outer + c_inner:
        for ch in g:
            tile_types[ch] = 0x01
    # Preserve vanilla 0x00 walkable inner wall-lip tile_types (e625641d):
    # required so north stairs ($138/$139) and south shutters ($18) stay unblocked.
    for ch in (
        c_north[3][0], c_north[3][1],
        c_south[0][0], c_south[0][1],
        c_west[0][3], c_west[1][3],
    ):
        tile_types[ch] = 0x00
    for ori in range(4):
        tile_types[c_outer[ori][3]] = 0x00
        tile_types[c_inner[ori][3]] = 0x00
    tile_types[c_diag[0]] = 0x01
    tile_types[c_diag[1]] = 0x01
    tile_types[c_diag[2]] = 0x18
    tile_types[c_diag[3]] = 0x10
    tile_types[c_diag[4]] = 0x00
    for ch in c_ledge_ns:
        tile_types[ch] = 0x28
    for ch in c_ledge_we:
        tile_types[ch] = 0x2A

    extra_free_used = 0
    cart_stop_chars: tuple[int, ...] = ()
    if kit_name == "d6_goron_faceted":
        cart_stop_chars = (0x0DF, 0x0EB, 0x0F5, 0x0FB)
        remaining = free_pool[alloc_cursor:]
        assert set(cart_stop_chars).issubset(remaining), (
            f"{kit_name}: cart_stop chars {[f'{c:03X}' for c in cart_stop_chars]} not in remaining free_pool"
        )
        for ch, tile in zip(cart_stop_chars, _build_cart_stop_tiles()):
            slots_3bpp[3][ch & 0x3F] = tile
            tile_types[ch] = 0x00
        extra_free_used = len(cart_stop_chars)
        cart_stop_words = [0x1400 + c for c in cart_stop_chars]
        (REPO / "Dungeons/Objects/Data/cart_stop.bin").write_bytes(
            struct.pack("<7H", 0x8002, *cart_stop_words[:2], 0x8002, *cart_stop_words[2:], 0)
        )

    mw = mck.make_word

    def upper_n(p: int) -> list[str]:
        return [mw(c_north[r][c], p) for c in range(2) for r in range(4)]

    def upper_s(p: int) -> list[str]:
        return [mw(c_south[r][c], p) for c in range(2) for r in range(4)]

    def upper_w(p: int) -> list[str]:
        return [mw(c_west[r][c], p) for r in range(2) for c in range(4)]

    def upper_e(p: int) -> list[str]:
        return [mw(c_west[r][3 - c], p, 1) for r in range(2) for c in range(4)]

    def lower_n(p: int) -> list[str]:
        return [
            mw(c_ledge_ns[0], p), mw(c_north[1][0], p), mw(c_north[2][0], p), mw(c_north[3][0], p),
            mw(c_ledge_ns[1], p), mw(c_north[1][1], p), mw(c_north[2][1], p), mw(c_north[3][1], p),
        ]

    def lower_s(p: int) -> list[str]:
        # [0..3]: inner sunken floor at [0] (solid), outer raised walkway ledge at [3] ($28 v-flipped)
        return [
            mw(c_south[0][0], p), mw(c_south[1][0], p), mw(c_south[2][0], p), mw(c_ledge_ns[0], p, 0, 1),
            mw(c_south[0][1], p), mw(c_south[1][1], p), mw(c_south[2][1], p), mw(c_ledge_ns[1], p, 0, 1),
        ]

    def lower_w(p: int) -> list[str]:
        return [
            mw(c_ledge_we[0], p), mw(c_west[0][1], p), mw(c_west[0][2], p), mw(c_west[0][3], p),
            mw(c_ledge_we[1], p), mw(c_west[1][1], p), mw(c_west[1][2], p), mw(c_west[1][3], p),
        ]

    def lower_e(p: int) -> list[str]:
        return [
            mw(c_west[0][3], p, 1), mw(c_west[0][2], p, 1), mw(c_west[0][1], p, 1), mw(c_ledge_we[0], p, 1),
            mw(c_west[1][3], p, 1), mw(c_west[1][2], p, 1), mw(c_west[1][1], p, 1), mw(c_ledge_we[1], p, 1),
        ]

    def corner_words(seams, concave, palette, jumpable=False):
        result = []
        for orientation, (east, south_facing) in enumerate([(0, 0), (0, 1), (1, 0), (1, 1)]):
            words = []
            for col in range(4):
                for row in range(4):
                    u = 3 - col if east else col
                    v = 3 - row if south_facing else row
                    if jumpable and v == 0 and u:
                        word = mw(c_ledge_ns[col % 2], palette, 0, south_facing)
                    elif jumpable and u == 0 and v:
                        word = mw(c_ledge_we[row % 2], palette, east, 0)
                    elif u == v:
                        word = mw(seams[orientation][u], palette)
                    elif (u > v) == concave:
                        horizontal = c_south if south_facing else c_north
                        word = mw(horizontal[row][col % 2], palette)
                    else:
                        word = mw(c_west[row % 2][u], palette, east)
                    words.append(word)
            result.append(words)
        return result

    def diag4(pr: int, pf: int) -> tuple[list[str], list[str], list[str], list[str]]:
        nw = [mw(c_diag[0], 7), mw(c_diag[1], pr), mw(c_diag[2], pr), mw(c_diag[3], pr), mw(c_diag[4], pf)]
        sw = [mck.flip_word(w, fv=True) for w in reversed(nw)]
        ne = [mck.flip_word(w, fh=True) for w in nw]
        se = [mck.flip_word(w, fh=True, fv=True) for w in reversed(nw)]
        return nw, sw, ne, se

    w100, w101, w102, w103 = corner_words(c_outer, True, 5)
    w104, w105, w106, w107 = corner_words(c_inner, False, 5)
    w108, w109, w10A, w10B = corner_words(c_outer, True, 3, jumpable=True)
    w10C, w10D, w10E, w10F = corner_words(c_inner, False, 3)
    d009, d00A, d00B, d00C = diag4(5, 6)
    d011, d012, d013, d014 = diag4(3, 6)

    classes = {
        # These one-word drawers share the native carpet border glyph. Row 5
        # low uses worn brown metal in place of the door highlight on row 2.
        "034": [mw(0x173, 5)], "071": [mw(0x173, 5)],
        "061": upper_w(5), "062": upper_e(5),
        "001": upper_n(5), "002": upper_s(5),
        "063": lower_w(3), "064": lower_e(3),
        "003": lower_n(3), "004": lower_s(3),
        "100": w100, "101": w101, "102": w102, "103": w103,
        "104": w104, "105": w105, "106": w106, "107": w107,
        "108": w108, "109": w109, "10A": w10A, "10B": w10B,
        "10C": w10C, "10D": w10D, "10E": w10E, "10F": w10F,
        "009": d009, "00A": d00A, "00B": d00B, "00C": d00C,
        "00D": d009, "00E": d00A, "00F": d00B, "010": d00C,
        "011": d011, "012": d012, "013": d013, "014": d014,
    }

    words_doc = {
        "profile": prof_name,
        "source_rom_sha256": rom_sha,
        "base_rom_sha256": rom_sha,
        "reference_rom_sha256": None,
        "note": spec["label"],
        "classes": classes,
    }
    (gwp.DATA_DIR / f"{prof_name}.words.json").write_text(json.dumps(words_doc, indent=1) + "\n")

    # Emit 5 .slot{0,1,2,3,5}.txt streams & build sheet descriptors
    base_map = {0: 0x02, 1: 0x03, 2: 0x12, 3: 0x09, 5: 0x29}
    sheets_meta: list[dict[str, Any]] = []
    for sl in (0, 1, 2, 3, 5):
        txt = mck.tiles_to_txt(slots_3bpp[sl])
        raw = bytes(sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(txt)))
        assert raw == mck.tiles_to_3bpp_bytes(slots_3bpp[sl])
        src_name = f"{kit_name}.slot{sl}.txt"
        (gwp.KITS_DIR / src_name).write_text(txt)
        sheets_meta.append({
            "slot": sl,
            "sheet": None,
            "remap_from": f"0x{base_map[sl]:02X}",
            "copy_of": f"0x{base_map[sl]:02X}",
            "source": src_name,
            "decoded_sha256": hashlib.sha256(raw).hexdigest(),
        })

    kit_doc = {
        "kit": kit_name,
        "inventory_id": spec["inventory_id"],
        "verdict": "routed",
        "profile": prof_name,
        "stream_bank": "0x63",
        "sync_style": spec["sync_style"],
        "source_rom_sha256": rom_sha,
        "origin_rom_sha256": rom_sha,
        "base_rom_sha256": rom_sha,
        "rooms": spec["rooms"],
        "base_blockset": "0x04",
        "base_palette": "0x0E",
        "private_row": spec["private_row"],
        "sheets": sheets_meta,
        "char_map": {},
        "in_place": [f"{ch:03X}" for ch in sorted(wall_targets | door_mod | deep_glyphs.keys() | set(cart_stop_chars) | rubble_chars)],
        "tile_types": {f"{ch:03X}": f"0x{tt:02X}" for ch, tt in sorted(tile_types.items())},
        "palette": ({
            "id": spec["palette_id"],
            "copy_of": "0x0E",
            "copy_offset": "0x04EC",
            "splices": spec["pal_splices"],
        } if spec["palette_id"] is not None else None),
        "expanded_palette": (None if spec["palette_id"] is not None else {
            "copy_of": "0x0E",
            "copy_offset": "0x04EC",
            "splices": spec["pal_splices"],
        }),
        "blocked": [],
        "free_chars_left": len(free_pool) - alloc_cursor - extra_free_used,
        "note": spec["label"],
        "classes": list(classes.keys()),
    }
    (gwp.KITS_DIR / f"{kit_name}.kit.json").write_text(json.dumps(kit_doc, indent=1) + "\n")

    # Export 5-page Yaze-editable PNG + 4bpp + .pal under Data/graphics/editable/mc_kits/<kit>/
    edit_rel = f"Data/graphics/editable/mc_kits/{kit_name}"
    edit_dir = REPO / edit_rel
    edit_dir.mkdir(parents=True, exist_ok=True)
    grid_5p: list[list[int]] = []
    for sl in (0, 1, 2, 3, 5):
        grid_5p.extend(swk.tiles64_to_grid32(slots_3bpp[sl]))
    bin_rel = f"{edit_rel}/{kit_name}_yaze_4bpp.bin"
    png_rel = f"{edit_rel}/{kit_name}_editable.png"
    pal_walls_rel = f"{edit_rel}/walls_row5.pal"
    pal_doors_rel = f"{edit_rel}/doors_row2.pal"
    pal_sand_rel = f"{edit_rel}/sand_row6.pal"
    (REPO / bin_rel).write_bytes(kit4.encode_yaze_4bpp_sheet(grid_5p))

    pages = [
        {"offset": 0, "hex": "0x0000", "palette": "doors",
         "label": f"Slot 0 ($02 remap) — {kit_name} Door Jambs, Key Plates & Shutters"},
        {"offset": 2048, "hex": "0x0800", "palette": "primary",
         "label": f"Slot 1 ($03 remap) — {kit_name} Walls & Corners (34-42 Free High-Half Cells)"},
        {"offset": 4096, "hex": "0x1000", "palette": "primary",
         "label": f"Slot 2 ($12 remap) — {kit_name} Wall Cells, Bomb Cracks & Door Arches"},
        {"offset": 6144, "hex": "0x1800", "palette": "primary",
         "label": f"Slot 3 ($09 remap) — {kit_name} Wall/Diag Cells (Preserves Floors & $0C1)"},
        {"offset": 8192, "hex": "0x2000", "palette": "doors",
         "label": f"Slot 5 ($29 remap) — Door Surrounds, Rockfall and Minecart Tracks"},
    ]
    wall_words = next(sp["words"] for sp in spec["pal_splices"] if sp["first"] == 53)
    door_words = next(sp["words"] for sp in spec["pal_splices"] if sp["first"] == 8)
    sand_words = next(sp["words"] for sp in spec["pal_splices"] if sp["first"] == 68)
    entry = {
        "id": kit_name,
        "category": "dungeon_kits",
        "label": spec["label"],
        "compiled_4bpp": bin_rel,
        "compiled_extra": [],
        "editable_png": png_rel,
        "yaze_4bpp_bin": bin_rel,
        "yaze_pal": pal_walls_rel,
        "companion_pals": {
            "doors": pal_doors_rel,
            "sand": pal_sand_rel,
        },
        "generator_script": "Scripts/Generate/build_d6_goron_kits.py",
        "sync_command": f"python3 Scripts/Generate/sync_yaze_editable_art.py --import {kit_name} --from-png",
        "palette_spec": {
            "primary": f"{kit_name}_row5",
            "bgr555_words": _make_pal16_from_splice(wall_words),
            "secondary": {
                "doors": _make_pal16_from_splice(door_words),
                "sand": _make_pal16_from_splice(sand_words),
            },
            "label": f"{kit_name} Row 5 HI Walls + Row 2 HI Doors + Ash & Ochre Row 6 HI Sand (3BPP 0..7)",
            "editable_palette": False,
        },
        "tile_layout": {
            "kind": "linear_4bpp",
            "sheet_width": 128,
            "sheet_height": 160,
            "compiled_bytes": 10240,
            "pages": pages,
        },
        "guardrails": {
            "max_bytes": 10240,
            "allowed_indices": [0, 1, 2, 3, 4, 5, 6, 7],
            "dma_budget": "5x 3BPP Bank-$63 WallSel_RemapBg sheets (0 global $DF-$FE sheets used)",
            "strict_gutters": True,
        },
    }
    swk.upsert_manifest_asset(manifest, entry)
    ysync.export_asset(entry, root=REPO)
    print(f"[OK] {kit_name}: {alloc_cursor}/{len(free_pool)} wall glyphs allocated "
          f"({len(free_pool) - alloc_cursor - extra_free_used} free left), {len(door_mod)} door glyphs skinned, "
          f"Row {spec['private_row']}, Pal {spec['palette_id']}")


def _upsert_wall_profiles_json() -> None:
    cfg = json.loads(gwp.CONFIG.read_text())
    by_name = {p["name"]: i for i, p in enumerate(cfg["profiles"])}
    next_id = max(p["id"] for p in cfg["profiles"]) + 1
    for s in D6_SPECS:
        idx = by_name.get(s["profile"])
        if idx is not None:
            pid = cfg["profiles"][idx]["id"]
            cfg["profiles"][idx] = {
                "id": pid,
                "name": s["profile"],
                "words": f"{s['profile']}.words.json",
                "kit": s["kit"],
            }
        else:
            cfg["profiles"].append({
                "id": next_id,
                "name": s["profile"],
                "words": f"{s['profile']}.words.json",
                "kit": s["kit"],
            })
            next_id += 1

    group_by_name = {g["name"]: i for i, g in enumerate(cfg["groups"])}
    for s in D6_SPECS:
        entry = {
            "name": s["group"],
            "kind": "dungeon",
            "profile": s["profile"],
            "rooms": s["rooms"],
        }
        g_idx = group_by_name.get(s["group"])
        if g_idx is not None:
            cfg["groups"][g_idx] = entry
        else:
            cfg["groups"].append(entry)
    gwp.CONFIG.write_text(json.dumps(cfg, indent=1) + "\n")
    print(f"[OK] Updated {gwp.CONFIG.relative_to(REPO)} ({len(cfg['profiles'])} profiles, {len(cfg['groups'])} groups)")


def cmd_check() -> int:
    manifest = ysync.load_manifest()
    for s in D6_SPECS:
        entry = ysync.get_asset_entry(s["kit"], manifest)
        ok, detail = ysync.check_asset(entry, root=REPO)
        if not ok:
            print(f"[FAIL] {detail}", file=sys.stderr)
            return 1
        print(f"[OK] {detail}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, default=DEFAULT_BASE_ROM, help="Read-only base ROM (default: Roms/oos168.sfc)")
    ap.add_argument("--check", action="store_true", help="Verify D6 editable assets are bit-exact without writing")
    args = ap.parse_args()

    if args.check:
        return cmd_check()

    if not args.rom.is_file():
        raise SystemExit(f"Missing base ROM: {args.rom}")
    rom = args.rom.read_bytes()
    rom_sha = hashlib.sha256(rom).hexdigest()

    donors: dict[str, Image.Image] = {}
    for fn in ("minish_dungeon_02.png", "minish_dungeon_04.png", "minish_example_24.png"):
        p = MC_STYLE_DIR / fn
        if not p.is_file():
            raise SystemExit(f"Missing donor PNG: {p}")
        donors[fn] = Image.open(p).convert("RGB")

    manifest = ysync.load_manifest()
    for spec in D6_SPECS:
        _build_one_kit(spec, rom, rom_sha, donors, manifest)
    swk.MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n")
    _upsert_wall_profiles_json()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
