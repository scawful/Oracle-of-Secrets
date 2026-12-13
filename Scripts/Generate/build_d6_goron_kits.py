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
import mcgfx_object_catalog as mcgfx  # noqa: E402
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


D6_PRESERVED_AUX_CHARS = frozenset({
    0x000, 0x008, 0x009, 0x00A, 0x013, 0x014, 0x018, 0x019,
    0x01A, 0x01D, 0x024, 0x025, 0x02E, 0x02F, 0x034, 0x035,
    0x03C, 0x03D, 0x03E, 0x03F, 0x078,
    0x082, 0x083, 0x088, 0x089, 0x08A, 0x08B,
})

# Fixed vanilla 2x2 spiral stair center glyphs inside the 6x4 MC arch frame
# (Row 0 = top arch crown, Row 1 = Passage_N lintel, Rows 2..3 cols 2..3 = vanilla 2x2 glyphs).
D6_FIXED_STAIR_WORDS: dict[tuple[str, int, int], int] = {
    ("StairUp_N", 2, 2): 0x082E,
    ("StairUp_N", 2, 3): 0x082F,
    ("StairUp_N", 3, 2): 0x083E,
    ("StairUp_N", 3, 3): 0x083F,
    ("StairDown_N", 2, 2): 0x09EF,
    ("StairDown_N", 2, 3): 0x09EF,
    ("StairDown_N", 3, 2): 0x0819,
    ("StairDown_N", 3, 3): 0x081A,
}

D6_DFR1_NATIVE_OFFSETS: dict[str, str] = {
    "2716": "Passage_N", "28F6": "Passage_N", "272E": "Passage_N",
    "29F0": "Passage_S", "2BB8": "Passage_S", "2A08": "Passage_S",
    "2C6A": "Passage_W", "2E02": "Passage_W", "2C82": "Passage_W",
    "2E6A": "Passage_E", "3002": "Passage_E", "2E82": "Passage_E",
    "275E": "Shutter_N", "284E": "Shutter_N", "3082": "Shutter_N",
    "2A38": "Shutter_S", "2B10": "Shutter_S", "30E2": "Shutter_S",
    "2CB2": "Shutter_W", "2D42": "Shutter_W", "2D5A": "Shutter_W", "3142": "Shutter_W",
    "2EB2": "Shutter_E", "2F42": "Shutter_E", "2F5A": "Shutter_E", "31A2": "Shutter_E",
    "278E": "Key_N", "306A": "Key_N",
    "2A68": "Key_S", "30CA": "Key_S",
    "2CE2": "Key_W", "312A": "Key_W", "2CFA": "Key_W",
    "2EE2": "Key_E", "318A": "Key_E", "2EFA": "Key_E",
    "27A6": "Bigkey_N",
    "2A80": "Bigkey_S",
    "281E": "Sealed_N", "290E": "Blasted_N",
    "2AE0": "Sealed_S", "2BD0": "Blasted_S",
    "2D2A": "Sealed_W", "2E1A": "Blasted_W",
    "2F2A": "Sealed_E", "301A": "Blasted_E",
}


def _make_pal16_from_splice(splice_words: list[str]) -> list[int]:
    vals = [mck.parse_word(w) for w in splice_words]
    if len(vals) < 7:
        vals.extend([0] * (7 - len(vals)))
    return [0] + vals[:7] + [0] * 8


def _clone_tile(t: list[list[int]] | None) -> list[list[int]] | None:
    return None if t is None else [row[:] for row in t]


def _hflip_tile(t: list[list[int]] | None) -> list[list[int]] | None:
    return None if t is None else [list(reversed(row)) for row in t]


def _vflip_tile(t: list[list[int]] | None) -> list[list[int]] | None:
    return None if t is None else [row[:] for row in reversed(t)]


def _rot90_ccw(t: list[list[int]] | None) -> list[list[int]] | None:
    return None if t is None else [[t[x][7 - y] for x in range(8)] for y in range(8)]


def _transpose_tile(t: list[list[int]] | None) -> list[list[int]] | None:
    return None if t is None else [[t[x][y] for x in range(8)] for y in range(8)]


def _transpose_grid(grid: list[list[Any]]) -> list[list[Any]]:
    """Turn a 6x4 north face into its 4x6 west face (outer row -> outer column).

    A transpose keeps the top-left light of the donor art on the top-left.
    """
    return [[_transpose_tile(grid[c][r]) for c in range(len(grid))] for r in range(len(grid[0]))]


# The opening reads as a dark passage, as the native door does: no floor
# sample ($FFFF) in the throat cell in front of the door.
_DARK_THROAT = [[1] * 8 for _ in range(8)]

# Native door-surround objects $05/$06 (N/S) and $65/$66 (W/E) flank every D6
# door. The DFR1 stamp covers all of their cells except the cap one tile past
# the door's outer edge ($150 N/S, $151 W/E). Keep that cap a plain dark cell
# so no vanilla pillar fragment shows outside the frame.
D6_SURROUND_CAP_CHARS = (0x150, 0x151)

# d6_goron_faceted keeps master's native lock art for Small Key W/E and Big Key
# N (rule 5): the restyled stamps lost their keyhole/big-lock read. These
# native lock chars stay out of the DFR1 stamp allocator.
D6_FACETED_NATIVE_LOCK_OFFSETS = ("27A6", "2CE2", "312A", "2EE2", "318A")
D6_FACETED_NATIVE_LOCK_CHARS = frozenset({
    0x000, 0x001, 0x010, 0x011,  # Big Key N centre (27A6)
    0x003, 0x004, 0x005, 0x006,  # Small Key W/E jamb + lock (2CE2/2EE2)
    0x022, 0x023, 0x032, 0x033,  # Small Key W/E unlock frame (312A/318A)
    0x084, 0x085,                # Small Key W/E outer column
})


def _paint_cracks(tile: list[list[int]], mask_coords: list[tuple[int, int]]) -> list[list[int]]:
    out = [row[:] for row in tile]
    for x, y in mask_coords:
        if 0 <= x < 8 and 0 <= y < 8:
            out[y][x] = 1
        if 0 <= x - 1 < 8 and 0 <= y < 8 and out[y][x - 1] != 1:
            out[y][x - 1] = min(6, out[y][x - 1] + 2)
        if 0 <= x + 1 < 8 and 0 <= y < 8 and out[y][x + 1] > 2:
            out[y][x + 1] = 2
    return out


def _mask_exterior_zero(
    png_path: str | Path,
    tiles: list[list[list[list[int]]]],
    seed_edge: str,
) -> None:
    """Restore SNES color-0 transparency for exterior (0,0,0) backdrop pixels."""
    im = Image.open(png_path).convert("RGB")
    w, h = im.size
    if seed_edge == "top":
        seeds = [(x, 0) for x in range(w) if im.getpixel((x, 0)) == (0, 0, 0)]
    else:
        seeds = [(0, y) for y in range(h) if im.getpixel((0, y)) == (0, 0, 0)]
    seen = set(seeds)
    stack = list(seeds)
    while stack:
        x, y = stack.pop()
        tiles[y // 8][x // 8][y % 8][x % 8] = 0
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in seen and im.getpixel((nx, ny)) == (0, 0, 0):
                seen.add((nx, ny))
                stack.append((nx, ny))


def _carve_blast_hole(base_grid: list[list[list[list[int]]]], side: str) -> list[list[list[list[int]] | None]]:
    """Carve a dark rounded bombable opening inside center 2x2/cols2..3 + $FFFF throat."""
    if side == "S":
        flipped = [[_vflip_tile(t) for t in row] for row in reversed(base_grid)]
        out_n = _carve_blast_hole(flipped, "N")
        return [[_vflip_tile(t) for t in row] for row in reversed(out_n)]
    if side == "E":
        flipped = [[_hflip_tile(t) for t in reversed(row)] for row in base_grid]
        out_w = _carve_blast_hole(flipped, "W")
        return [[_hflip_tile(t) for t in reversed(row)] for row in out_w]

    H, W = len(base_grid) * 8, len(base_grid[0]) * 8
    px = [[base_grid[y // 8][x // 8][y % 8][x % 8] for x in range(W)] for y in range(H)]
    if side == "N":
        for y in range(13, 32):
            for x in range(16, 32):
                if y >= 24:
                    continue
                dx = abs(x - 23.5)
                arch_w = 7.6 if y >= 21 else 7.6 * (max(0.0, y - 13.0) / 8.0) ** 0.55
                if dx <= arch_w - 0.5 and y >= 15:
                    px[y][x] = 1
                elif dx <= arch_w + 0.8 and y >= 14:
                    px[y][x] = 2
        throat = {(3, 2), (3, 3)}
    else:  # W
        for y in range(16, 32):
            for x in range(13, 32):
                if x >= 24:
                    continue
                dy = abs(y - 23.5)
                arch_h = 7.6 if x >= 21 else 7.6 * (max(0.0, x - 13.0) / 8.0) ** 0.55
                if dy <= arch_h - 0.5 and x >= 15:
                    px[y][x] = 1
                elif dy <= arch_h + 0.8 and x >= 14:
                    px[y][x] = 2
        throat = {(2, 3), (3, 3)}

    out: list[list[list[list[int]] | None]] = []
    for r in range(len(base_grid)):
        row_out: list[list[list[int]] | None] = []
        for c in range(len(base_grid[0])):
            if (r, c) in throat:
                row_out.append(None)
            else:
                row_out.append([[px[r * 8 + dy][c * 8 + dx] for dx in range(8)] for dy in range(8)])
        out.append(row_out)
    return out


def _build_d6_dfr1_stamps(
    spec: dict[str, Any],
    donors: dict[str, Image.Image],
    catalog_idx: dict[str, dict[str, Any]],
    door_ramp: list[tuple[int, int, int]],
    north_t: list[list[list[list[int]]]],
    south_t: list[list[list[list[int]]]],
    west_t: list[list[list[list[int]]]],
) -> dict[str, tuple[list[list[list[list[int]] | None]], int, str]]:
    """Build all 6x4 / 4x6 DFR1 door, bombable-wall, and spiral-stair stamps."""
    is_tim = spec["door_theme"] == "timber"
    pf = "md02" if is_tim else "md04"
    donor_sheet_name = "minish_dungeon_02.png" if is_tim else "minish_dungeon_04.png"
    donor_sheet = donors[donor_sheet_name]
    east_t = [[_hflip_tile(t) for t in reversed(row)] for row in west_t]

    def _mask_box_exterior_zero(
        im_crop: Image.Image,
        tiles: list[list[list[list[int]]]],
        seed_edge: str,
    ) -> None:
        w, h = im_crop.size
        if seed_edge == "top":
            seeds = [(x, 0) for x in range(w) if im_crop.getpixel((x, 0)) == (0, 0, 0)]
        elif seed_edge == "right":
            seeds = [(w - 1, y) for y in range(h) if im_crop.getpixel((w - 1, y)) == (0, 0, 0)]
        else:
            seeds = [(0, y) for y in range(h) if im_crop.getpixel((0, y)) == (0, 0, 0)]
        seen = set(seeds)
        stack = list(seeds)
        while stack:
            x, y = stack.pop()
            tiles[y // 8][x // 8][y % 8][x % 8] = 0
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in seen and im_crop.getpixel((nx, ny)) == (0, 0, 0):
                    seen.add((nx, ny))
                    stack.append((nx, ny))

    def _extract_catalog_or_rect(
        entry_id: str,
        want_bbox: tuple[int, int, int, int],
        *,
        preserve_bright_keyhole: bool = False,
        mask_edge: str | None = None,
    ) -> list[list[list[list[int]]]]:
        entry = catalog_idx.get(entry_id)
        x, y, w, h = want_bbox
        tw, th = w // 8, h // 8
        ramp_rgb = mcgfx.parse_ramp(door_ramp)
        if entry is not None and tuple(entry.get("bbox", ())) == want_bbox:
            tiles = mcgfx.extract_entry_tiles(
                entry, door_ramp, forbid_zero=True, preserve_bright_keyhole=preserve_bright_keyhole
            )
            if mask_edge is not None:
                _mask_box_exterior_zero(Image.open(mcgfx.resolve_rebuilt_png(entry)).convert("RGB"), tiles, mask_edge)
            return tiles
        crop_im = donor_sheet.crop((x, y, x + w, y + h))
        tiles = mcgfx.quantize_image_grid(
            crop_im, tw, th, ramp_rgb, forbid_zero=True, preserve_bright_keyhole=preserve_bright_keyhole
        )
        if mask_edge is not None:
            _mask_box_exterior_zero(crop_im, tiles, mask_edge)
        return tiles

    # North/South outer arch frame from Capcom Key_N [336, 128, 48, 32] with exterior corner transparency
    arch_frame_raw = _extract_catalog_or_rect(f"{pf}_door_key_n", (336, 128, 48, 32), mask_edge="top")
    arch_n = [[_clone_tile(t) for t in row] for row in arch_frame_raw]
    for c in (2, 3):
        arch_n[2][c] = [[2 if y < 2 else 1 for _ in range(8)] for y in range(8)]
        arch_n[3][c] = _clone_tile(_DARK_THROAT)
    arch_s = [[_vflip_tile(t) for t in row] for row in reversed(arch_n)]

    # West/East: [448, 80, 32, 48] on Capcom sheets has outer coping on LEFT (col 0) opening RIGHT (TRUE WEST);
    # [400, 80, 32, 48] has outer coping on RIGHT (col 3) opening LEFT (TRUE EAST).
    kw_raw = _extract_catalog_or_rect(
        f"{pf}_door_key_w", (448, 80, 32, 48), preserve_bright_keyhole=True, mask_edge="left"
    )
    passage_w = [[_clone_tile(t) for t in row] for row in kw_raw]
    # Replace col-1 lock-plate rim at rows 2..3 with clean inner doorway jamb for open W/E passages
    passage_w[2][1] = _rot90_ccw(arch_frame_raw[2][1])
    passage_w[3][1] = _vflip_tile(passage_w[2][1])
    for r in (2, 3):
        passage_w[r][2] = [[2 if x < 2 else 1 for x in range(8)] for _ in range(8)]
        passage_w[r][3] = _clone_tile(_DARK_THROAT)
    passage_e = [[_hflip_tile(t) for t in reversed(row)] for row in passage_w]

    kn_raw = _extract_catalog_or_rect(
        f"{pf}_door_key_n", (336, 128, 48, 32), preserve_bright_keyhole=True, mask_edge="top"
    )
    key_n = [[_clone_tile(t) for t in row] for row in arch_n]
    key_n[2][2], key_n[2][3] = _clone_tile(kn_raw[2][2]), _clone_tile(kn_raw[2][3])
    key_n[3][2], key_n[3][3] = _clone_tile(kn_raw[3][2]), _clone_tile(kn_raw[3][3])

    # R2: South doors keep native South outer arch with upright inner lock (never vflip-inverted keyhole!)
    key_s = [[_clone_tile(t) for t in row] for row in arch_s]
    key_s[0][2], key_s[0][3] = _clone_tile(kn_raw[2][2]), _clone_tile(kn_raw[2][3])
    key_s[1][2], key_s[1][3] = _clone_tile(kn_raw[3][2]), _clone_tile(kn_raw[3][3])

    key_w = [[_clone_tile(t) for t in row] for row in passage_w]
    for r in (2, 3):
        for c in (1, 2, 3):
            key_w[r][c] = _clone_tile(kw_raw[r][c])
    ke_raw = _extract_catalog_or_rect(
        f"{pf}_door_key_e", (400, 80, 32, 48), preserve_bright_keyhole=True, mask_edge="right"
    )
    key_e = [[_clone_tile(t) for t in row] for row in passage_e]
    for r in (2, 3):
        for c in (0, 1, 2):
            key_e[r][c] = _clone_tile(ke_raw[r][c])

    # Big Key North: [400, 208, 80, 48] on Capcom sheets is upright NORTH Big Key;
    # rows 3..4, cols 4..5 carry the upright golden horns/crest ring + keyhole plate!
    bkn_raw = _extract_catalog_or_rect(
        f"{pf}_door_bigkey_n", (400, 208, 80, 48), preserve_bright_keyhole=True
    )
    bigkey_n = [[_clone_tile(t) for t in row] for row in arch_n]
    bigkey_n[2][2], bigkey_n[2][3] = _clone_tile(bkn_raw[3][4]), _clone_tile(bkn_raw[3][5])
    bigkey_n[3][2], bigkey_n[3][3] = _clone_tile(bkn_raw[4][4]), _clone_tile(bkn_raw[4][5])
    # R2: Bigkey_S keeps South outer arch + upright inner Big Key lock
    bigkey_s = [[_clone_tile(t) for t in row] for row in arch_s]
    bigkey_s[0][2], bigkey_s[0][3] = _clone_tile(bigkey_n[2][2]), _clone_tile(bigkey_n[2][3])
    bigkey_s[1][2], bigkey_s[1][3] = _clone_tile(bigkey_n[3][2]), _clone_tile(bigkey_n[3][3])

    if is_tim:
        # md02 (400,0) row 1 cols 1..3 is corrupted by an adjacent boulder on the sheet;
        # extract the clean 4x2 iron shutter from md04 (400,0) into D6 Timber steel shutter.
        ns_iron = mck.crop_iron_tiles(donors["minish_dungeon_04.png"], 400, 0, 4, 2, preserve_bright_keyhole=False)
        steel_n = [[_clone_tile(t) for t in row] for row in arch_n]
        steel_n[2][2], steel_n[2][3] = _clone_tile(ns_iron[0][1]), _clone_tile(ns_iron[0][2])
        steel_n[3][2], steel_n[3][3] = _clone_tile(ns_iron[1][1]), _clone_tile(ns_iron[1][2])
        steel_s = [[_clone_tile(t) for t in row] for row in arch_s]
        steel_s[0][2], steel_s[0][3] = _clone_tile(steel_n[2][2]), _clone_tile(steel_n[2][3])
        steel_s[1][2], steel_s[1][3] = _clone_tile(steel_n[3][2]), _clone_tile(steel_n[3][3])
        # The pale md02 wood-plank shutter filled the opening. Shutters keep
        # the dark iron bars so the opening still reads as a passage.
        shutter_n = [[_clone_tile(t) for t in row] for row in steel_n]
    else:
        ns_iron = mck.crop_iron_tiles(donors["minish_dungeon_04.png"], 400, 0, 4, 2, preserve_bright_keyhole=False)
        shutter_n = [[_clone_tile(t) for t in row] for row in arch_n]
        shutter_n[2][2], shutter_n[2][3] = _clone_tile(ns_iron[0][1]), _clone_tile(ns_iron[0][2])
        shutter_n[3][2], shutter_n[3][3] = _clone_tile(ns_iron[1][1]), _clone_tile(ns_iron[1][2])
    shutter_s = [[_clone_tile(t) for t in row] for row in arch_s]
    shutter_s[0][2], shutter_s[0][3] = _clone_tile(shutter_n[2][2]), _clone_tile(shutter_n[2][3])
    shutter_s[1][2], shutter_s[1][3] = _clone_tile(shutter_n[3][2]), _clone_tile(shutter_n[3][3])

    ew_s = mck.crop_iron_tiles(donors["minish_dungeon_02.png"], 384, 0, 2, 4, preserve_bright_keyhole=False)
    shutter_w = [[_clone_tile(t) for t in row] for row in passage_w]
    shutter_w[2][2], shutter_w[2][3] = _clone_tile(ew_s[0][0]), _clone_tile(ew_s[0][1])
    shutter_w[3][2], shutter_w[3][3] = _vflip_tile(ew_s[0][0]), _vflip_tile(ew_s[0][1])
    shutter_e = [[_hflip_tile(t) for t in reversed(row)] for row in shutter_w]

    if is_tim:
        # The md02 key-door donor left a black, jagged outer column on W/E.
        # Timber W/E faces are the north log frame turned outward (rule 2).
        passage_w = _transpose_grid(arch_n)
        key_w = _transpose_grid(key_n)
        shutter_w = _transpose_grid(shutter_n)
        passage_e = [[_hflip_tile(t) for t in reversed(row)] for row in passage_w]
        key_e = [[_hflip_tile(t) for t in reversed(row)] for row in key_w]
        shutter_e = [[_hflip_tile(t) for t in reversed(row)] for row in shutter_w]

    # Spiral staircases (0x138 UP / 0x139 DOWN): keep Row 0 crown & Row 1 Passage_N lintel intact,
    # while leaving the 2x2 center (rows 2..3, cols 2..3) for vanilla Tile8 glyphs
    # emitted via D6_FIXED_STAIR_WORDS.
    stair_up = [[_clone_tile(t) for t in row] for row in arch_n]
    stair_down = [[_clone_tile(t) for t in row] for row in arch_n]
    for r in (2, 3):
        for c in (2, 3):
            stair_up[r][c] = None  # type: ignore[assignment]
            stair_down[r][c] = None  # type: ignore[assignment]

    bg_n = [[_clone_tile(north_t[r][c % 2]) for c in range(6)] for r in range(4)]
    bg_s = [[_clone_tile(south_t[r][c % 2]) for c in range(6)] for r in range(4)]
    bg_w = [[_clone_tile(west_t[r % 2][c]) for c in range(4)] for r in range(6)]
    bg_e = [[_clone_tile(east_t[r % 2][c]) for c in range(4)] for r in range(6)]

    cr_tl = [(5, 3), (6, 4), (4, 5), (7, 5), (5, 6), (6, 7), (4, 7)]
    cr_tr = [(2, 3), (1, 4), (3, 5), (0, 5), (2, 6), (1, 7), (3, 7)]
    cr_bl = [(6, 0), (5, 1), (4, 2), (6, 2), (3, 3), (5, 4), (4, 5)]
    cr_br = [(1, 0), (2, 1), (3, 2), (1, 2), (4, 3), (2, 4), (3, 5)]

    sealed_n = [[_clone_tile(t) for t in row] for row in bg_n]
    sealed_n[1][2] = _paint_cracks(bg_n[1][2], cr_tl)
    sealed_n[1][3] = _paint_cracks(bg_n[1][3], cr_tr)
    sealed_n[2][2] = _paint_cracks(bg_n[2][2], cr_bl)
    sealed_n[2][3] = _paint_cracks(bg_n[2][3], cr_br)
    sealed_s = [[_vflip_tile(t) for t in row] for row in reversed(sealed_n)]

    sealed_w = [[_clone_tile(t) for t in row] for row in bg_w]
    sealed_w[2][1] = _paint_cracks(bg_w[2][1], cr_tl)
    sealed_w[2][2] = _paint_cracks(bg_w[2][2], cr_tr)
    sealed_w[3][1] = _paint_cracks(bg_w[3][1], cr_bl)
    sealed_w[3][2] = _paint_cracks(bg_w[3][2], cr_br)
    sealed_e = [[_hflip_tile(t) for t in reversed(row)] for row in sealed_w]

    stamps: dict[str, tuple[list[list[list[list[int]] | None]], int, str]] = {
        "Passage_N": (arch_n, 2, "N"),
        "Passage_S": (arch_s, 2, "S"),
        "Passage_W": (passage_w, 2, "W"),
        "Passage_E": (passage_e, 2, "E"),
        "Key_N": (key_n, 2, "N"),
        "Key_S": (key_s, 2, "S"),
        "Key_W": (key_w, 2, "W"),
        "Key_E": (key_e, 2, "E"),
        "Bigkey_N": (bigkey_n, 2, "N"),
        "Bigkey_S": (bigkey_s, 2, "S"),
        "Shutter_N": (shutter_n, 2, "N"),
        "Shutter_S": (shutter_s, 2, "S"),
        "Shutter_W": (shutter_w, 2, "W"),
        "Shutter_E": (shutter_e, 2, "E"),
        "StairUp_N": (stair_up, 2, "N"),
        "StairDown_N": (stair_down, 2, "N"),
        "Sealed_N": (sealed_n, 5, "bomb"),
        "Sealed_S": (sealed_s, 5, "bomb"),
        "Blasted_N": (_carve_blast_hole(bg_n, "N"), 5, "bomb"),
        "Blasted_S": (_carve_blast_hole(bg_s, "S"), 5, "bomb"),
        "Sealed_W": (sealed_w, 5, "bomb"),
        "Sealed_E": (sealed_e, 5, "bomb"),
        "Blasted_W": (_carve_blast_hole(bg_w, "W"), 5, "bomb"),
        "Blasted_E": (_carve_blast_hole(bg_e, "E"), 5, "bomb"),
    }
    if not is_tim:
        # Big Key N/S and Small Key W/E 2CE2/2EE2/312A/318A use master's native art.
        for name in ("Bigkey_N", "Bigkey_S"):
            del stamps[name]
    if is_tim:
        stamps["Steelshutter_N"] = (steel_n, 2, "N")
        stamps["Steelshutter_S"] = (steel_s, 2, "S")
    return stamps


def _build_and_emit_d6_dfr1(
    kit_name: str,
    spec: dict[str, Any],
    rom: bytes,
    slots_3bpp: dict[int, list[list[list[int]]]],
    free_pool: list[int],
    protected_nw: set[int],
    c_north: list[list[int]],
    c_south: list[list[int]],
    c_west: list[list[int]],
    north_t: list[list[list[list[int]]]],
    south_t: list[list[list[list[int]]]],
    west_t: list[list[list[list[int]]]],
    donors: dict[str, Image.Image],
    catalog_idx: dict[str, dict[str, Any]],
) -> tuple[set[int], dict[str, Any]]:
    """Pack D6 DFR1 door/stair/bomb tiles into safe Slot 0/2 cells and write JSON + ASM."""
    rooms_int = [int(r, 16) for r in spec["rooms"]]
    is_tim = spec["door_theme"] == "timber"
    reserved = (
        gwp.floor_chars(rom, rooms_int)
        | protected_nw
        | set(free_pool)
        | D6_PRESERVED_AUX_CHARS
        | (set() if is_tim else D6_FACETED_NATIVE_LOCK_CHARS)
    )
    safe_door_cells = [
        c for c in list(range(0x000, 0x040)) + list(range(0x080, 0x0C0))
        if c not in reserved
    ]

    door_ramp = [mck.bgr555_to_rgb(w) for w in spec["donor_door_ramp"]]
    stamps = _build_d6_dfr1_stamps(
        spec, donors, catalog_idx, door_ramp, north_t, south_t, west_t
    )

    # Deduplicate pal-2 door/stair tiles cleanly into safe_door_cells
    door_positions: list[tuple[str, int, int, list[list[int]]]] = []
    bomb_positions: list[tuple[str, int, int, list[list[int]]]] = []
    for name, (grid, pal, _face) in stamps.items():
        dst = door_positions if pal == 2 else bomb_positions
        for r, row in enumerate(grid):
            for c, tile in enumerate(row):
                if tile is not None:
                    dst.append((name, r, c, tile))

    ud_tiles, ud_refs = mcgfx.deduplicate_tiles_with_flips([t for _, _, _, t in door_positions])

    wall_init_chars: list[int] = []
    wall_init_tiles: list[list[list[int]]] = []
    for cg, tg in ((c_north, north_t), (c_south, south_t), (c_west, west_t)):
        for r in range(len(cg)):
            for c in range(len(cg[0])):
                wall_init_chars.append(cg[r][c])
                wall_init_tiles.append(tg[r][c])

    ub_tiles, ub_refs = mcgfx.deduplicate_tiles_with_flips(
        [t for _, _, _, t in bomb_positions], initial_tiles=wall_init_tiles
    )
    new_bomb_count = len(ub_tiles) - len(wall_init_tiles)
    total_alloc = len(ud_tiles) + new_bomb_count
    if total_alloc > len(safe_door_cells):
        raise RuntimeError(
            f"{kit_name}: DFR1 needs {total_alloc} cells in Slot 0/2, only {len(safe_door_cells)} safe free"
        )

    door_mod: set[int] = set()
    door_chars_alloc = safe_door_cells[:len(ud_tiles)]
    for ch, tile in zip(door_chars_alloc, ud_tiles):
        slots_3bpp[ch >> 6][ch & 0x3F] = [row[:] for row in tile]
        door_mod.add(ch)

    bomb_chars_alloc = safe_door_cells[len(ud_tiles):total_alloc]
    for ch, tile in zip(bomb_chars_alloc, ub_tiles[len(wall_init_tiles):]):
        slots_3bpp[ch >> 6][ch & 0x3F] = [row[:] for row in tile]
        door_mod.add(ch)

    door_lookup: dict[tuple[str, int, int], tuple[int, bool, bool]] = {
        (n, r, c): (door_chars_alloc[idx], hf, vf)
        for (n, r, c, _), (idx, hf, vf) in zip(door_positions, ud_refs)
    }
    bomb_lookup: dict[tuple[str, int, int], tuple[int, bool, bool]] = {}
    for (n, r, c, _), (idx, hf, vf) in zip(bomb_positions, ub_refs):
        if idx < len(wall_init_chars):
            ch = wall_init_chars[idx]
        else:
            ch = bomb_chars_alloc[idx - len(wall_init_chars)]
        bomb_lookup[(n, r, c)] = (ch, hf, vf)

    prefix = "D6Timber" if is_tim else "D6Faceted"
    file_prefix = "d6_timber" if is_tim else "d6_faceted"

    def tile_word(ch: int, pal: int, hf: bool, vf: bool, prio: bool) -> int:
        return (
            (0x8000 if vf else 0)
            | (0x4000 if hf else 0)
            | (0x2000 if prio else 0)
            | ((pal & 7) << 10)
            | (ch & 0x3FF)
        )

    stamps_json: dict[str, dict[str, Any]] = {}
    asm_lines = [
        f"; Generated D6 Goron Mines DFR1 stamps & lookup ({kit_name}).",
        f"; Safe Slot 0/2 cells allocated: {total_alloc}/{len(safe_door_cells)} "
        f"({len(ud_tiles)} door/stair + {new_bomb_count} crack/blast).",
        "",
    ]
    for name, (grid, pal, face) in stamps.items():
        h, w = len(grid), len(grid[0])
        tbl = door_lookup if pal == 2 else bomb_lookup
        words: list[int] = []
        for r in range(h):
            for c in range(w):
                fixed_word = D6_FIXED_STAIR_WORDS.get((name, r, c))
                if fixed_word is not None:
                    words.append(fixed_word)
                    continue
                if grid[r][c] is None:
                    words.append(0xFFFF)
                    continue
                ch, hf, vf = tbl[(name, r, c)]
                prio = (
                    (face == "N" and r == 0)
                    or (face == "S" and r == h - 1)
                    or (face in ("W", "E") and r in (0, h - 1))
                )
                words.append(tile_word(ch, pal, hf, vf, prio))
        sym = f"{prefix}Art_{name}"
        stamps_json[sym] = {
            "width": w,
            "height": h,
            "words": [f"{wd:04X}" for wd in words],
        }
        asm_lines.append(f"{sym}:")
        for r in range(h):
            row_hex = ", ".join(f"${words[r * w + c]:04X}" for c in range(w))
            asm_lines.append(f"  dw {row_hex}")

    offsets_map = dict(D6_DFR1_NATIVE_OFFSETS)
    offsets_map["2836"] = "Steelshutter_N" if is_tim else "Shutter_N"
    offsets_map["2AF8"] = "Steelshutter_S" if is_tim else "Shutter_S"
    if not is_tim:
        for off in D6_FACETED_NATIVE_LOCK_OFFSETS:
            del offsets_map[off]
        # Native $2A80 draws the plain south passage; keep it on the passage stamp.
        offsets_map["2A80"] = "Passage_S"
    native_patterns = {
        off: f"{prefix}Art_{stamp_name}"
        for off, stamp_name in sorted(offsets_map.items(), key=lambda kv: int(kv[0], 16))
    }

    asm_lines.append(f"{prefix}Door_PatternLookup:")
    for off, sym in native_patterns.items():
        asm_lines.append(f"  dw ${off}, {sym}")
    asm_lines.append("  dw $FFFF")
    asm_lines.append("")

    df_dir = REPO / f"Dungeons/Data/mc_kits/{kit_name}"
    df_dir.mkdir(parents=True, exist_ok=True)
    df_json_rel = f"Dungeons/Data/mc_kits/{kit_name}/{file_prefix}_door_frames.json"
    df_asm_rel = f"Dungeons/Data/mc_kits/{kit_name}/{file_prefix}_door_patterns.asm"

    df_doc = {
        "format_version": 1,
        "material": kit_name,
        "room_styles": [spec["sync_style"].replace("0x", "").upper()],
        "placement": "native_door",
        "coordinate_unit": "tile8",
        "floor_word": "FFFF",
        "regular_faces": {
            "N": {"origin": [-1, 0], "size": [6, 4], "floor_sample": [0, 2]},
            "S": {"origin": [-1, 0], "size": [6, 4], "floor_sample": [0, -2]},
            "W": {"origin": [0, -1], "size": [4, 6], "floor_sample": [2, 0]},
            "E": {"origin": [0, -1], "size": [4, 6], "floor_sample": [-2, 0]},
        },
        "native_patterns": native_patterns,
        "stamps": stamps_json,
    }
    (REPO / df_json_rel).write_text(json.dumps(df_doc, indent=1) + "\n")
    (REPO / df_asm_rel).write_text("\n".join(asm_lines))

    door_frames_meta = {
        "pattern_lookup": f"Oracle_{prefix}Door_PatternLookup",
        "grand_exit_s": None,
        "stair_up_n": f"Oracle_{prefix}Art_StairUp_N",
        "stair_down_n": f"Oracle_{prefix}Art_StairDown_N",
        "json": df_json_rel,
    }
    return door_mod, door_frames_meta


def _apply_d6_native_door_cells(
    spec: dict[str, Any],
    slots_3bpp: dict[int, list[list[list[int]]]],
    donors: dict[str, Image.Image],
) -> set[int]:
    """Skin the native door cells the DFR1 stamps leave visible."""
    modified: set[int] = set()
    for ch in D6_SURROUND_CAP_CHARS:
        slots_3bpp[ch >> 6][ch & 0x3F] = _clone_tile(_DARK_THROAT)
        modified.add(ch)
    if spec["door_theme"] == "timber":
        return modified

    # Master's carved-stone native lock doors (d6_goron_faceted, rule 5).
    # Lock centres $001/$011/$005/$006 and the unlock frames stay base art.
    door_ramp = [mck.bgr555_to_rgb(w) for w in spec["donor_door_ramp"]]
    md04 = donors["minish_dungeon_04.png"]
    ex24 = donors["minish_example_24.png"]
    dl_arch = mck.crop_tiles(md04, 336, 128, 6, 4, door_ramp, forbid_zero=True)
    dl_lock = mck.crop_iron_tiles(md04, 336, 128, 6, 4, preserve_bright_keyhole=True)
    dwl_arch = mck.crop_tiles(md04, 448, 80, 3, 6, door_ramp, forbid_zero=True)
    dw_t = mck.crop_tiles(ex24, 272, 80, 4, 6, door_ramp, hflip=True, forbid_zero=True)
    native = {
        0x000: dl_lock[1][1], 0x010: dl_lock[2][1],    # Big Key N plate
        0x003: dwl_arch[1][1], 0x004: dwl_arch[1][2],  # Small Key W/E jambs
        0x082: dl_arch[0][1], 0x083: dl_arch[0][2],    # N/S lock outer row
        0x084: dw_t[1][0], 0x085: dw_t[2][0],          # W/E lock outer column
    }
    for ch, tile in native.items():
        slots_3bpp[ch >> 6][ch & 0x3F] = _clone_tile(tile)
        modified.add(ch)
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
    catalog_idx: dict[str, dict[str, Any]],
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

    mck.verify_slot5_no_black_holes(slots_3bpp[5])
    install_rubble(slots_3bpp[5])
    rubble_chars = {ch for pair in D6_RUBBLE_CHARS.values() for ch in pair}

    # Guard: free_pool must not intersect doors, floors, animated $1B0-$1CF, or tier non-wall chars!
    rooms_int = [int(r, 16) for r in spec["rooms"]]
    forbidden = (
        gwp.floor_chars(rom, rooms_int)
        | gwp.door_chars(rom)
        | protected_nw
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

    door_mod, door_frames_meta = _build_and_emit_d6_dfr1(
        kit_name,
        spec,
        rom,
        slots_3bpp,
        free_pool,
        protected_nw,
        c_north,
        c_south,
        c_west,
        north_t,
        south_t,
        west_t,
        donors,
        catalog_idx,
    )
    door_mod |= _apply_d6_native_door_cells(spec, slots_3bpp, donors)
    if door_mod & (wall_targets | D6_SLOT5_TRACK_RESERVE):
        bad = sorted(door_mod & (wall_targets | D6_SLOT5_TRACK_RESERVE))
        raise RuntimeError(f"{kit_name}: door_mod touched reserved chars {[f'{x:03X}' for x in bad]}")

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
        "door_frames": door_frames_meta,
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
         "label": f"Slot 5 ($29 remap) — Preserves Vanilla $29 & All 0x31 Tracks (DFR1 Doors)"},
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

    cats = mcgfx.load_all_catalogs(validate=False)
    catalog_idx = mcgfx.build_entry_index(cats)
    manifest = ysync.load_manifest()
    for spec in D6_SPECS:
        _build_one_kit(spec, rom, rom_sha, donors, catalog_idx, manifest)
    swk.MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n")
    _upsert_wall_profiles_json()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
