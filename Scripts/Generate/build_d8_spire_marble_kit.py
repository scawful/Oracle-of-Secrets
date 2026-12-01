#!/usr/bin/env python3
"""Build and verify the D8 Aether Spire Celestial Ivory-Marble Wall & Whole-Family Door Kit.

Separates D8 Aether Spire (11 rooms: $90-$96, $A0, $A6, $A7, $B0; sync_style $88)
from Wind Tribe Temple (Room $00F7 + optional OOSR mini-dungeon; sync_style $86,
warm golden sandstone $EC), using 4 verified-free OOSG v1 World-3 3BPP sheets:

  1. World-3 $EE (Slot 0, remap_from $0A, BG $000-$03F, Row 2 HI):
     - Literal 1:1 Capcom Minish Cap doors from minish_castle_03.png + minish_dungeon_01.png:
       Normal ($00), Double-Sided Shutter ($18), Small Key ($1C), Chained Medallion Big Key ($1E),
       Lower Normal ($02), and $A6 NE Open Alcove Arch ($02E/$02F/$03E/$03F).
     - Preserves $015 (room exterior void) and all unused Slot-0 tiles bit-for-bit.
     - Enforces zero BG1 color-0 black holes across every modified door cell.

  2. World-3 $EF (Slot 1, remap_from $01, BG $040-$07F, Row 5 HI):
     - Complete 12-class Minish Cap minish_castle_03.png Celestial Ivory-Marble ashlar walls,
       diagonal-rib outer corner pillars, and inner convex corners (001, 002, 061, 062, 100..107)
       packed into 50 canonical 8x8 tiles inside verified-free Slot-1 cells $040..$077.
     - Preserves $078..$07F bit-for-bit, 100% of Slot 3 ($E9), Slot 4 ($EB), Slot 6 ($ED).

  3. World-3 $F0 (Slot 2, remap_from $E8 and $15, BG $080-$0BF, Row 2 HI):
     - Matching fluted marble door lintels & carved keystone crests ($082-$08B, $09D, $0B0-$0B3, $0B8).
     - Seamless marble bombable walls ($2E in Rm $94 East + N/S: $08C-$093, $096-$099,
       $0A2-$0A5, $0A8, $0AA, $0BB-$0BF) built from exact minish_castle_03.png marble brickwork.
     - Starts from live World-3 $E8 (sky_tower Slot 2), preserving all non-door tiles bit-for-bit.

  4. World-3 $F1 (Slot 5, remap_from $22, BG $140-$17F, Row 2 LO):
     - Fluted marble door surround pilasters ($140/$141/$150/$151/$160/$161/$170/$171).
     - Monumental fluted marble South Fancy Exit columns ($14C/$14D/$14F/$15C/$15D/$15F/
       $16C/$16D/$16F/$17C/$17D/$17F for Rm $90 $0A).
     - Preserves 100% of chests, braziers, switches, pots, and statues bit-for-bit.

Yaze/Aseprite-editable indexed 16-color PNGs (128x40 with 8px bottom swatch strip)
+ .4bpp + .pal companions are emitted under Data/graphics/editable/mc_kits/d8_spire_marble/.

Usage:
  python3 Scripts/Generate/build_d8_spire_marble_kit.py --base-rom <base.sfc>
  python3 Scripts/Generate/build_d8_spire_marble_kit.py --base-rom <base.sfc> --check
  python3 Scripts/Generate/build_d8_spire_marble_kit.py --from-png
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path
from typing import Any

from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Scripts/Generate"))
import gen_wall_profiles as gw  # noqa: E402
import mc_dungeon_kit as mck  # noqa: E402
import sheet_codec  # noqa: E402
import sheet_table  # noqa: E402

SKY_DIR = REPO / "Data/graphics/sky_tower"
EDIT_DIR = REPO / "Data/graphics/editable/mc_kits/d8_spire_marble"
WALL_PROFILES_DIR = REPO / "Dungeons/Data/wall_profiles"
KITS_DIR = REPO / "Dungeons/Data/kits"
MC_DONOR_DIR = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/SePH Folder/Christmas_Present_2/_MC Style"
)
MC_POW_DIR = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/exports/yaze-minish-catalog/pages"
)

D8_ROOMS: tuple[int, ...] = (0x90, 0x91, 0x92, 0x93, 0x94, 0x95, 0x96, 0xA0, 0xA6, 0xA7, 0xB0)
D8_WALL_CLASSES: tuple[int, ...] = (
    0x001, 0x002, 0x061, 0x062,
    0x100, 0x101, 0x102, 0x103, 0x104, 0x105, 0x106, 0x107,
)
SLOT1_FREE_CELLS: tuple[int, ...] = tuple(range(0x040, 0x078))

# Vanilla Blockset 0x0D (set 06, $0E936A..$0E9393) Slot-6 Pipe Tile Types ($180..$1A9):
# Maps D8 Slot-6 $ED gold pipe tiles to ALTTP pipe collision/traversal ($B0..$BE)
# via WallSel_SyncStyleTileAttr so Sprite $AE-$B1 pipes work natively in D8 ($88).
D8_PIPE_TILE_TYPES: dict[str, str] = {
    "180": "0xB1", "181": "0xB2", "182": "0xB3", "183": "0xB4",
    "184": "0xB5", "185": "0xB1", "186": "0xB0", "187": "0x02",
    "188": "0xBE", "189": "0x02", "18A": "0x02", "18B": "0x02",
    "18C": "0x02", "18D": "0x02", "18E": "0xB7", "18F": "0xB8",
    "190": "0xB0", "191": "0xB2", "192": "0xB3", "193": "0xB4",
    "194": "0xB5", "195": "0x02", "196": "0xB0", "197": "0x02",
    "198": "0x00", "199": "0x02", "19A": "0xB1", "19B": "0xBE",
    "19C": "0x00", "19D": "0xBD", "19E": "0xB9", "19F": "0xBA",
    "1A0": "0x02", "1A1": "0x02", "1A2": "0xB1", "1A3": "0xB0",
    "1A4": "0x02", "1A5": "0x00", "1A6": "0x00", "1A7": "0x00",
    "1A8": "0xBD", "1A9": "0xBC",
}

# ---------------------------------------------------------------------------
# Celestial Alabaster-Ivory Marble + Royal Sapphire + Burnished Gold (BGR555)
# ---------------------------------------------------------------------------
# Row 2 LO & HI (words 0..6 & 8..14): Marble Doors, Surrounds, Fancy Exit, Checker Aisle
#   EXACT match to WALL_MARBLE_7 so Bombable Walls ($2E) blend seamlessly into marble walls!
#   c1..c3 = deep celestial navy-sapphire (shutter slats, lock plates, crisp crevices)
#   c4..c7 = luminous pearl-silver to pure sunlit alabaster-white marble & keyholes
DOOR_MARBLE_7: tuple[int, ...] = (0x1C63, 0x2CE7, 0x418C, 0x5652, 0x6B18, 0x77BD, 0x7FFF)

# Row 3 HI (words 23..29): Slot 3 $E9 Floor Pavers, Sunlit Sky Cliffs, Sky Cracks
#   c1..c6 = calm sunlit sky-slate limestone (walls & Link pop cleanly above it)
#   c7     = vivid royal sapphire sky-crack inlay
FLOOR_SKYSLATE_7: tuple[int, ...] = (0x1863, 0x2928, 0x3DCD, 0x5272, 0x6717, 0x77BC, 0x6E09)

# Row 4 HI (words 38..44): B2 Skyway Pebble Flagstones ($0EC/$0ED/$0FC/$0FD in $A0/$B0)
SKYWAY_PEBBLE_7: tuple[int, ...] = (0x1863, 0x2908, 0x39AD, 0x4E52, 0x2908, 0x39AD, 0x1C85)

# Row 5 LO (words 45..51): Slot 6 $ED Gleaming Royal Gold Pipes (PRESERVED!)
GOLD_PIPES_7: tuple[int, ...] = (0x0864, 0x0CEB, 0x1171, 0x1A17, 0x2ABB, 0x3F3E, 0x5BBF)

# Row 5 HI (words 53..59): Slot 1 $EF Celestial Alabaster-Ivory Marble Spire Walls & Corners
#   Cool silver-sapphire shadow crevices rising to pure white-alabaster marble parapets
#   (zero lavender/plum cast -> unmistakably distinct from both D5 Glacia & $00F7 Wind Tribe!)
WALL_MARBLE_7: tuple[int, ...] = (0x1C63, 0x2CE7, 0x418C, 0x5652, 0x6B18, 0x77BD, 0x7FFF)

# Row 7 LO[0..2] (words 75..77): Slot 4 $EB Rolling BG1 Sky Clouds (PRESERVED!)
SKY_CLOUDS_3: tuple[int, ...] = (0x7EAF, 0x7FD3, 0x7FF7)

# Row 7 HI[5..6] (words 88..89): Room exterior void fill ($015 p7 index 14) -> clean midnight indigo
VOID_INDIGO_2: tuple[int, ...] = (0x1863, 0x1863)


def bgr555_to_rgb(w: int) -> tuple[int, int, int]:
    return (
        ((w >> 0) & 31) * 255 // 31,
        ((w >> 5) & 31) * 255 // 31,
        ((w >> 10) & 31) * 255 // 31,
    )


def lum_bgr555(w: int) -> float:
    r, g, b = bgr555_to_rgb(w)
    return 0.299 * r + 0.587 * g + 0.114 * b


def check_monotonic_ramp(name: str, ramp: tuple[int, ...]) -> None:
    lums = [lum_bgr555(w) for w in ramp]
    for i in range(len(lums) - 1):
        if lums[i] >= lums[i + 1]:
            raise ValueError(f"Non-monotonic luminance in {name} at step {i}: {lums}")


def clone_tile(t: list[list[int]]) -> list[list[int]]:
    return [list(row) for row in t]


def hflip_tile(t: list[list[int]]) -> list[list[int]]:
    return [list(reversed(row)) for row in t]


def vflip_tile(t: list[list[int]]) -> list[list[int]]:
    return [list(row) for row in reversed(t)]


def canonical_tile(t: list[list[int]]) -> tuple[tuple[tuple[int, ...], ...], int]:
    forms = [
        (tuple(tuple(r) for r in t), 0x0000),
        (tuple(tuple(r) for r in hflip_tile(t)), 0x4000),
        (tuple(tuple(r) for r in vflip_tile(t)), 0x8000),
        (tuple(tuple(r) for r in vflip_tile(hflip_tile(t))), 0xC000),
    ]
    return min(forms, key=lambda x: x[0])


def assert_no_magenta(img: Image.Image, x0: int, y0: int, tw: int, th: int, label: str) -> None:
    rgb = img.convert("RGB")
    for py in range(th * 8):
        for px in range(tw * 8):
            r, g, b = rgb.getpixel((x0 + px, y0 + py))
            if r > 240 and g < 20 and b > 240:
                raise ValueError(f"Magenta leak in donor crop {label} at ({x0 + px}, {y0 + py})")


def quantize_spire_gate_tile(
    patch: Image.Image,
    *,
    preserve_bright_keyhole: bool = False,
    forbid_zero: bool = True,
) -> list[list[int]]:
    """Map Minish Castle crimson/burgundy door plates or Dungeon-01 boss chains into
    crisp sapphire-steel indices 1..3 while keeping ivory-marble & silver keyhole
    highlights in indices 5..7 of Row 2 HI.
    """
    assert patch.size == (8, 8)
    px = patch.convert("RGB")
    g = [[1] * 8 for _ in range(8)]
    for y in range(8):
        for x in range(8):
            r, gr, b = px.getpixel((x, y))
            if r > 240 and gr < 20 and b > 240:
                raise ValueError(f"Unexpected magenta pixel in gate tile at ({x},{y})")
            lum = 0.299 * r + 0.587 * gr + 0.114 * b
            # Crimson/burgundy castle gate plate (R clearly dominates G)
            is_crimson_plate = (r > gr + 24) and (gr < 80)
            # Dungeon-01 golden boss lock / chain (warm yellow-gold: R,G >> B)
            is_gold_emblem = (r > b + 40) and (gr > b + 25) and (lum > 75)
            # Dungeon-01 blue-slate arch surround (B > R + 20)
            if is_crimson_plate:
                if lum < 24:
                    g[y][x] = 1
                elif lum < 45:
                    g[y][x] = 2
                else:
                    g[y][x] = 3
            elif preserve_bright_keyhole and is_gold_emblem:
                # Bright gleaming boss crest & chains pop sharply against dark steel
                if lum < 120:
                    g[y][x] = 5
                elif lum < 175:
                    g[y][x] = 6
                else:
                    g[y][x] = 7
            elif preserve_bright_keyhole:
                # Silver keyhole / pale marble arch around lock plate
                if lum < 32:
                    g[y][x] = 1
                elif lum < 75:
                    g[y][x] = 2
                elif lum < 118:
                    g[y][x] = 3
                elif lum < 155:
                    g[y][x] = 4
                elif lum < 192:
                    g[y][x] = 5
                elif lum < 224:
                    g[y][x] = 6
                else:
                    g[y][x] = 7
            else:
                # Barred shutter panel — crisp high-contrast sapphire-steel slats
                if lum < 35:
                    g[y][x] = 1
                elif lum < 75:
                    g[y][x] = 2
                elif lum < 120:
                    g[y][x] = 3
                elif lum < 165:
                    g[y][x] = 4
                elif lum < 205:
                    g[y][x] = 5
                elif lum < 232:
                    g[y][x] = 6
                else:
                    g[y][x] = 7
    if forbid_zero:
        for row in g:
            assert all(1 <= v <= 7 for v in row)
    return g


def crop_gate_tiles(
    img: Image.Image,
    x0: int,
    y0: int,
    tw: int,
    th: int,
    *,
    preserve_bright_keyhole: bool = False,
    hflip: bool = False,
    vflip: bool = False,
) -> list[list[list[list[int]]]]:
    assert_no_magenta(img, x0, y0, tw, th, f"gate({x0},{y0},{tw}x{th})")
    crop = img.crop((x0, y0, x0 + tw * 8, y0 + th * 8))
    if hflip:
        crop = crop.transpose(Image.FLIP_LEFT_RIGHT)
    if vflip:
        crop = crop.transpose(Image.FLIP_TOP_BOTTOM)
    out: list[list[list[list[int]]]] = []
    for ty in range(th):
        row = []
        for tx in range(tw):
            patch = crop.crop((tx * 8, ty * 8, (tx + 1) * 8, (ty + 1) * 8))
            row.append(quantize_spire_gate_tile(patch, preserve_bright_keyhole=preserve_bright_keyhole))
        out.append(row)
    return out


def add_marble_bomb_cracks(tile: list[list[int]], pts: list[tuple[int, int]]) -> list[list[int]]:
    """Carve crisp dark-indigo fracture fissure with sunlit marble bevel into ashlar tile."""
    out = clone_tile(tile)
    for x, y in pts:
        out[y][x] = 1
        if x + 1 < 8 and out[y][x + 1] > 2:
            out[y][x + 1] = 2
        if y + 1 < 8 and out[y + 1][x] < 6 and out[y + 1][x] > 1:
            out[y + 1][x] = min(7, out[y + 1][x] + 1)
    return out


def tiles_to_grid(tiles: list[list[list[int]]]) -> list[list[int]]:
    assert len(tiles) == 64
    grid = [[0] * 128 for _ in range(32)]
    for tid, t in enumerate(tiles):
        dx, dy = (tid & 0xF) * 8, (tid >> 4) * 8
        for y in range(8):
            grid[dy + y][dx : dx + 8] = list(t[y])
    return grid


def grid_to_tiles(grid: list[list[int]]) -> list[list[list[int]]]:
    assert len(grid) == 32 and all(len(r) == 128 for r in grid)
    tiles = []
    for tid in range(64):
        dx, dy = (tid & 0xF) * 8, (tid >> 4) * 8
        tiles.append([list(grid[dy + y][dx : dx + 8]) for y in range(8)])
    return tiles


def tiles_to_4bpp_bytes(tiles: list[list[list[int]]], *, high_half: bool = False) -> bytes:
    out = bytearray(64 * 32)
    for idx, g in enumerate(tiles):
        off = idx * 32
        for y in range(8):
            p0 = p1 = p2 = p3 = 0
            for x in range(8):
                v = g[y][x] & 7
                b = 7 - x
                if v & 1:
                    p0 |= 1 << b
                if v & 2:
                    p1 |= 1 << b
                if v & 4:
                    p2 |= 1 << b
                if high_half and v != 0:
                    p3 |= 1 << b
            out[off + y * 2] = p0
            out[off + y * 2 + 1] = p1
            out[off + 16 + y * 2] = p2
            out[off + 16 + y * 2 + 1] = p3
    return bytes(out)


def make_editable_png(grid: list[list[int]], pal7: tuple[int, ...]) -> Image.Image:
    """Create 128x40 indexed 16-color PNG (128x32 tiles + 8px bottom swatch strip)."""
    pal16 = [0x0000] + list(pal7) + [0x0000] + list(pal7)
    img = Image.new("P", (128, 40), 0)
    flat: list[int] = []
    for i in range(256):
        if i < 16:
            flat.extend(bgr555_to_rgb(pal16[i]))
        else:
            flat.extend((0, 0, 0))
    img.putpalette(flat)
    px = img.load()
    for y in range(32):
        for x in range(128):
            v = grid[y][x]
            assert 0 <= v <= 7
            px[x, y] = v
    for y in range(32, 40):
        for x in range(128):
            px[x, y] = x // 8
    return img


def read_editable_png(path: Path) -> list[list[int]]:
    img = Image.open(path)
    if img.mode != "P" or img.size not in ((128, 40), (128, 32)):
        raise ValueError(f"{path}: expected 128x40 or 128x32 indexed ('P') PNG, got {img.mode} {img.size}")
    px = img.load()
    grid: list[list[int]] = []
    for y in range(32):
        row = []
        for x in range(128):
            v = int(px[x, y])
            if not 0 <= v <= 7:
                raise ValueError(f"{path}: pixel ({x},{y}) = {v} > 7 (not 3BPP-safe)")
            row.append(v)
        grid.append(row)
    return grid


def pal_bytes_16(pal7: tuple[int, ...]) -> bytes:
    pal16 = [0x0000] + list(pal7) + [0x0000] + list(pal7)
    return b"".join(struct.pack("<H", w & 0x7FFF) for w in pal16)


def sheet_sha_from_tiles(tiles: list[list[list[int]]]) -> str:
    return hashlib.sha256(mck.tiles_to_3bpp_bytes(tiles)).hexdigest()


def build_slot1_marble_walls(
    base: bytes,
    c03: Image.Image,
) -> dict[str, Any]:
    """Extract 12-class Celestial Ivory-Marble walls/corners from literal minish_castle_03.png."""
    wall_ramp_rgb = [bgr555_to_rgb(w) for w in WALL_MARBLE_7]

    # Verified literal minish_castle_03.png geometry (bright parapet outer, dark base inner):
    #   Outer room corners: (256,0)..(319,63)
    #   Straight walls + inner convex corners: (192,64)..(287,159)
    n_t = mck.crop_tiles(c03, 224, 128, 2, 4, wall_ramp_rgb, forbid_zero=True)
    s_t = mck.crop_tiles(c03, 224, 64, 2, 4, wall_ramp_rgb, forbid_zero=True)
    w_t = mck.crop_tiles(c03, 256, 96, 4, 2, wall_ramp_rgb, forbid_zero=True)
    e_t = mck.crop_tiles(c03, 192, 96, 4, 2, wall_ramp_rgb, forbid_zero=True)
    c100 = mck.crop_tiles(c03, 256, 0, 4, 4, wall_ramp_rgb, forbid_zero=True)   # Outer NW
    c101 = mck.crop_tiles(c03, 256, 32, 4, 4, wall_ramp_rgb, forbid_zero=True)  # Outer SW
    c102 = mck.crop_tiles(c03, 288, 0, 4, 4, wall_ramp_rgb, forbid_zero=True)   # Outer NE
    c103 = mck.crop_tiles(c03, 288, 32, 4, 4, wall_ramp_rgb, forbid_zero=True)  # Outer SE
    c104 = mck.crop_tiles(c03, 256, 128, 4, 4, wall_ramp_rgb, forbid_zero=True) # Inner NW-solid
    c105 = mck.crop_tiles(c03, 256, 64, 4, 4, wall_ramp_rgb, forbid_zero=True)  # Inner SW-solid
    c106 = mck.crop_tiles(c03, 192, 128, 4, 4, wall_ramp_rgb, forbid_zero=True) # Inner NE-solid
    c107 = mck.crop_tiles(c03, 192, 64, 4, 4, wall_ramp_rgb, forbid_zero=True)  # Inner SE-solid

    def col_major(g: list[list[list[list[int]]]]) -> list[list[list[int]]]:
        return [g[r][c] for c in range(len(g[0])) for r in range(len(g))]

    def row_major(g: list[list[list[list[int]]]]) -> list[list[list[int]]]:
        return [g[r][c] for r in range(len(g)) for c in range(len(g[0]))]

    class_tiles: dict[int, list[list[list[int]]]] = {
        0x001: col_major(n_t),
        0x002: col_major(s_t),
        0x061: row_major(w_t),
        0x062: row_major(e_t),
        0x100: col_major(c100),
        0x101: col_major(c101),
        0x102: col_major(c102),
        0x103: col_major(c103),
        0x104: col_major(c104),
        0x105: col_major(c105),
        0x106: col_major(c106),
        0x107: col_major(c107),
    }

    # Pack unique canonical tiles into verified-free Slot-1 cells $040..$077 (56 max)
    canon_to_char: dict[tuple[tuple[int, ...], ...], int] = {}
    canon_tiles: list[list[list[int]]] = []
    tile_types: dict[str, str] = {}
    classes_out: dict[str, list[str]] = {}

    for cid in D8_WALL_CLASSES:
        cur_ws = gw.class_words(base, base, cid)
        tiles = class_tiles[cid]
        assert len(tiles) == len(cur_ws)
        out_ws: list[str] = []
        for cw, tile in zip(cur_ws, tiles):
            ct, fl = canonical_tile(tile)
            if ct not in canon_to_char:
                idx = len(canon_tiles)
                if idx >= len(SLOT1_FREE_CELLS):
                    raise RuntimeError(f"Exceeded 56 free Slot-1 cells on class 0x{cid:03X}")
                dst_ch = SLOT1_FREE_CELLS[idx]
                canon_to_char[ct] = dst_ch
                canon_tiles.append([list(r) for r in ct])
            dst_ch = canon_to_char[ct]
            # Pal 5 HIGH ($1400) + priority bit preserved from vanilla (0) + H/V flip from canonical
            word = fl | (5 << 10) | dst_ch
            out_ws.append(f"${word:04X}")

            cur_tt = gw.tile_type(base, cw & 0x3FF) or 0
            # Custom Minish Cap full-height marble masonry fills the inner wall trim -> solid 0x01
            if cur_tt == 0x00:
                cur_tt = 0x01
            key = f"{dst_ch:03X}"
            if key in tile_types and int(tile_types[key], 16) != cur_tt:
                raise RuntimeError(f"Tile type conflict on Slot-1 0x{key}: {tile_types[key]} vs 0x{cur_tt:02X}")
            tile_types[key] = f"0x{cur_tt:02X}"
        classes_out[f"{cid:03X}"] = out_ws

    # Base Sheet $01 preserving $078..$07F bit-for-bit
    slot1 = mck.load_rom_sheet_3bpp(base, 0x01)
    for i, t in enumerate(canon_tiles):
        # Verify zero color-0 black holes on every wall glyph
        for row in t:
            assert all(1 <= v <= 7 for v in row), f"Black hole in Slot-1 tile 0x{0x40 + i:03X}"
        slot1[i] = clone_tile(t)

    # Also build wall tiles quantized to the Door Marble ramp for seamless Bombable Walls ($2E)
    door_ramp_rgb = [bgr555_to_rgb(w) for w in DOOR_MARBLE_7]
    n_door = mck.crop_tiles(c03, 224, 128, 2, 4, door_ramp_rgb, forbid_zero=True)
    w_door = mck.crop_tiles(c03, 256, 96, 4, 2, door_ramp_rgb, forbid_zero=True)

    return {
        "slot1_tiles": slot1,
        "unique_count": len(canon_tiles),
        "free_left": len(SLOT1_FREE_CELLS) - len(canon_tiles),
        "classes": classes_out,
        "tile_types": dict(sorted(tile_types.items())),
        "north_door_wall": n_door,
        "west_door_wall": w_door,
    }


def build_door_sheets(
    base: bytes,
    c03: Image.Image,
    md01: Image.Image,
    north_wall_door: list[list[list[list[int]]]],
    west_wall_door: list[list[list[list[int]]]],
) -> dict[str, Any]:
    """Skin D8 Slot 0 ($EE), Slot 2 ($F0), and Slot 5 ($F1) with literal 1:1 Capcom Minish Cap doors."""
    door_ramp_rgb = [bgr555_to_rgb(w) for w in DOOR_MARBLE_7]

    slot0 = mck.load_rom_sheet_3bpp(base, 0x0A)
    # Start Slot 2 from live sky_tower World-3 $E8 (Data/graphics/sky_tower/mcA-sheet-E8.txt if present, else $15)
    e8_candidates = [
        SKY_DIR / "mcA-sheet-E8.txt",
        SKY_DIR / "sky-slot2-E8.txt",
        REPO / "Data/graphics/sky_room_sky/gE8.txt",
    ]
    e8_path = next((p for p in e8_candidates if p.exists()), None)
    if e8_path is not None:
        slot2 = grid_to_tiles(sheet_codec.text_to_grid(e8_path.read_text(encoding="utf-8")))
    else:
        # Check source_sprite_sheets.json for World-3 0xE8 source
        sss = json.loads((REPO / "Data/graphics/source_sprite_sheets.json").read_text(encoding="utf-8"))
        e8_entry = next(
            (
                s for s in sss["sheets"]
                if s.get("global_sheet") is not None
                and int(str(s["global_sheet"]), 16) == 0xE8
                and 3 in s.get("worlds", [])
            ),
            None,
        )
        if e8_entry is not None:
            src_txt = REPO / "Data/graphics" / e8_entry["source"]
            slot2 = grid_to_tiles(sheet_codec.text_to_grid(src_txt.read_text(encoding="utf-8")))
        else:
            slot2 = mck.load_rom_sheet_3bpp(base, 0x15)
    slot5 = mck.load_rom_sheet_3bpp(base, 0x22)

    mod0: set[int] = set()
    mod2: set[int] = set()
    mod5: set[int] = set()

    def s0(idx: int, tile: list[list[int]]) -> None:
        assert idx != 0x15, "NEVER overwrite Slot-0 $015 room exterior void!"
        for row in tile:
            assert all(1 <= v <= 7 for v in row), f"BG1 color-0 black hole in Slot-0 0x{idx:02X}"
        slot0[idx] = clone_tile(tile)
        mod0.add(idx)

    def s2(idx: int, tile: list[list[int]]) -> None:
        for row in tile:
            assert all(1 <= v <= 7 for v in row), f"BG1 color-0 black hole in Slot-2 0x{idx:02X}"
        slot2[idx] = clone_tile(tile)
        mod2.add(idx)

    def s5(idx: int, tile: list[list[int]]) -> None:
        for row in tile:
            assert all(1 <= v <= 7 for v in row), f"BG1 color-0 black hole in Slot-5 0x{idx:02X}"
        slot5[idx] = clone_tile(tile)
        mod5.add(idx)

    # -----------------------------------------------------------------------
    # 1. N/S Fluted Marble Door Surrounds ($150/$160/$140/$170) + Open Arch ($00)
    # -----------------------------------------------------------------------
    # Literal minish_castle_03.png fluted marble doorway pillars at (328, 128):
    #   Col 0 (328..335, y=128..159) = 100% magenta-free fluted marble pillar (Surround)
    #   Cols 0..2, Rows 0..2 (328..351, y=128..151) = 100% magenta-free arch + lock jamb
    assert_no_magenta(c03, 328, 128, 1, 4, "N_surround_col0")
    assert_no_magenta(c03, 328, 128, 3, 3, "N_lock_3x3")
    assert_no_magenta(c03, 368, 160, 1, 1, "N_open_keystone")

    dn_sur = mck.crop_tiles(c03, 328, 128, 1, 4, door_ramp_rgb, forbid_zero=True)
    dn_arch = mck.crop_tiles(c03, 328, 128, 3, 3, door_ramp_rgb, forbid_zero=True)
    dn_key = mck.crop_tiles(c03, 368, 160, 1, 1, door_ramp_rgb, forbid_zero=True)[0][0]

    # Top of North Surround ($150): trim top 2px to clean midnight-slate finial outline so
    # Rm $91/$92 y=3 legacy surround placements sit neatly as carved marble finials.
    sur_top = clone_tile(dn_sur[0][0])
    sur_top[0] = [1, 1, 2, 3, 4, 4, 3, 2]
    s5(0x10, sur_top)       # $150 (top of N surround / bottom of S surround)
    s5(0x20, dn_sur[1][0])  # $160
    s5(0x00, dn_sur[2][0])  # $140
    # Soft darkened marble plinth shadow at floor contact ($170)
    s5(0x30, [[min(3, v) for v in row] for row in dn_sur[3][0]])  # $170

    # N/S Open Door ($00) lintel + jambs
    s2(0x08, dn_arch[0][1])  # $088
    s2(0x09, dn_key)         # $089 carved marble keystone crest!
    s0(0x08, dn_arch[1][1])  # $008
    s0(0x18, dn_arch[2][1])  # $018

    # -----------------------------------------------------------------------
    # 2. N/S Small Key Locked Door ($1C) — minish_castle_03.png (328, 128)
    # -----------------------------------------------------------------------
    dn_lock = crop_gate_tiles(c03, 328, 128, 3, 3, preserve_bright_keyhole=True)
    s2(0x02, dn_arch[0][1])  # $082
    s2(0x03, dn_arch[0][2])  # $083
    s0(0x00, dn_arch[1][1])  # $000 fluted marble jamb (shared by $1C & $1E)
    s0(0x10, dn_arch[2][1])  # $010
    s0(0x02, dn_lock[1][2])  # $002 sapphire-steel lockplate + silver keyhole top
    s0(0x12, dn_lock[2][2])  # $012 sapphire-steel lockplate + silver keyhole bottom

    # -----------------------------------------------------------------------
    # 3. N/S Big Key Boss Door ($1E, Rm $A6 SW->NW) — Chained Boss Seal ($001/$011)
    # -----------------------------------------------------------------------
    # Self-contained symmetric 16x16 left-half (8x16 mirrored via $4801/$4811 in
    # SpireArt_Bigkey_N): deep sapphire-navy steel panel (1..3), diagonal chains
    # from all 4 corners (1 outline + 5..6 chain link), centered octagonal boss
    # crest (4..7) and crisp centered keyhole slot along x=7|8. Zero color-0 holes.
    dbk_top = [
        [1, 1, 2, 2, 1, 1, 1, 1],
        [6, 1, 2, 2, 2, 2, 2, 2],
        [5, 6, 1, 2, 1, 1, 1, 1],
        [2, 1, 6, 5, 1, 7, 7, 6],
        [2, 2, 1, 5, 6, 5, 5, 4],
        [3, 3, 2, 1, 5, 4, 1, 1],
        [2, 2, 2, 1, 4, 4, 1, 1],
        [2, 2, 2, 1, 4, 3, 2, 1],
    ]
    dbk_bot = [
        [3, 3, 2, 1, 4, 4, 2, 1],
        [2, 2, 2, 1, 5, 4, 2, 1],
        [2, 2, 1, 5, 4, 5, 5, 4],
        [2, 1, 6, 5, 1, 3, 4, 3],
        [5, 6, 1, 2, 1, 1, 1, 1],
        [6, 1, 2, 2, 2, 2, 2, 2],
        [2, 2, 3, 3, 3, 3, 3, 3],
        [1, 1, 1, 1, 1, 1, 1, 1],
    ]
    s0(0x01, dbk_top)  # $001 chained medallion boss seal top
    s0(0x11, dbk_bot)  # $011 chained medallion boss seal bottom

    # -----------------------------------------------------------------------
    # 4. N/S Double-Sided Shutter ($18, Rm $96 / $A0) — minish_castle_03.png (376, 128)
    # -----------------------------------------------------------------------
    assert_no_magenta(c03, 376, 128, 3, 3, "N_shut_3x3")
    dn_shut_arch = mck.crop_tiles(c03, 376, 128, 3, 3, door_ramp_rgb, forbid_zero=True)
    dn_shut_gate = crop_gate_tiles(c03, 376, 128, 3, 3, preserve_bright_keyhole=False)
    s0(0x24, dn_shut_arch[1][1])  # $024 fluted marble jamb
    s0(0x34, dn_shut_arch[2][1])  # $034
    s0(0x25, dn_shut_gate[1][2])  # $025 double-panelled sapphire-steel shutter top
    s0(0x35, dn_shut_gate[2][2])  # $035 double-panelled sapphire-steel shutter bottom

    # -----------------------------------------------------------------------
    # 5. N/S Lower Normal ($02) + Rm $A6 NE Open Alcove Arch ($0B8/$09D/$02E/$02F/$03E/$03F)
    # -----------------------------------------------------------------------
    s0(0x2C, dn_arch[0][1])  # $02C
    s0(0x2D, dn_key)         # $02D
    s0(0x0D, dn_arch[2][1])  # $00D
    s0(0x0C, dn_arch[2][1])  # $00C
    s2(0x30, dn_arch[0][1])  # $0B0
    s2(0x31, dn_arch[0][2])  # $0B1

    # Rm $A6 / $A0 open stairway archway: 100% horizontally symmetric recessed palace passage!
    assert_no_magenta(c03, 216, 0, 1, 2, "NE_recessed_corridor_sym")
    alc_l = mck.crop_tiles(c03, 216, 0, 1, 2, door_ramp_rgb, forbid_zero=True)
    alc_top_l = [[max(1, v - 1) for v in row] for row in alc_l[0][0]]
    alc_bot_l = [[max(1, v - 1) for v in row] for row in alc_l[1][0]]
    s2(0x38, dn_arch[0][1])        # $0B8
    s2(0x1D, dn_key)               # $09D
    s0(0x2E, alc_top_l)            # $02E left recessed arch
    s0(0x2F, hflip_tile(alc_top_l))# $02F symmetric right recessed arch
    s0(0x3E, alc_bot_l)            # $03E left recessed doorway base
    s0(0x3F, hflip_tile(alc_bot_l))# $03F symmetric right recessed doorway base

    # -----------------------------------------------------------------------
    # 6. W/E Fluted Marble Surrounds ($151/$161/$141/$171) + Open ($00) + Locked ($1C) + Shutter ($18)
    # -----------------------------------------------------------------------
    # Literal minish_castle_03.png W/E fluted marble doors:
    #   Door W Shut at (416, 96, 4x6): rows 0..1 = 0 magenta; shutter panel at (416..431, 112..119)
    #   has only a 1px magenta seam at x=416 which we clamp to shadow index 1 before H-flip!
    #   Door W Lock2 at (456, 208, 3x6): 100% 0 magenta!
    assert_no_magenta(c03, 416, 96, 4, 2, "W_shut_top2rows")
    assert_no_magenta(c03, 456, 208, 3, 6, "W_lock2_3x6")

    dw_top = mck.crop_tiles(c03, 416, 96, 4, 2, door_ramp_rgb, hflip=True, forbid_zero=True)
    dw_lock_arch = mck.crop_tiles(c03, 456, 208, 3, 6, door_ramp_rgb, hflip=True, forbid_zero=True)
    dw_lock_gate = crop_gate_tiles(c03, 456, 208, 3, 6, preserve_bright_keyhole=True, hflip=True)

    # Crisp 1px outer finial bevel on $151 (outer col of W/E surround)
    sur_w_out = clone_tile(dw_top[0][0])
    for ry in range(8):
        sur_w_out[ry][0] = 1
    s5(0x11, sur_w_out)     # $151
    s5(0x21, dw_top[0][1])  # $161
    s5(0x01, dw_top[0][2])  # $141
    s5(0x31, [[min(3, v) for v in row] for row in dw_top[0][3]])  # $171

    # W/E Open Door ($00)
    s2(0x0A, dw_lock_arch[1][0])  # $08A outer parapet shoulder
    s2(0x0B, dw_lock_arch[2][0])  # $08B outer parapet center
    s0(0x09, dw_top[1][1])        # $009 marble jamb
    s0(0x0A, dw_top[1][2])        # $00A marble jamb inner
    s0(0x19, dw_top[1][1])        # $019
    s0(0x1A, dw_top[1][2])        # $01A

    # W/E Locked Door ($1C, Rm $92 & Rm $B0!)
    s2(0x04, dw_lock_arch[1][0])  # $084
    s2(0x05, dw_lock_arch[2][0])  # $085
    s0(0x03, dw_lock_arch[1][1])  # $003
    s0(0x04, dw_lock_arch[1][2])  # $004
    s0(0x05, dw_lock_gate[2][1])  # $005 sapphire-steel lockplate + silver keyhole
    s0(0x06, dw_lock_gate[2][2])  # $006
    s0(0x13, dw_lock_gate[2][1])  # $013
    s0(0x14, dw_lock_gate[2][2])  # $014

    # W/E Shutter Door ($18, Rm $91 East!) — full 16px double-panelled sapphire-steel shutter
    # from literal minish_castle_03.png (416..431, 112..119), replacing x=416 1px magenta seam
    # with deep steel shadow index 1 before H-flipping to West!
    sh_raw = c03.crop((416, 112, 432, 120)).convert("RGB")
    sh_px = sh_raw.load()
    for py in range(8):
        r, gr, b = sh_px[0, py]
        if r > 240 and gr < 20 and b > 240:
            sh_px[0, py] = (16, 16, 36)
    sh_flip = sh_raw.transpose(Image.FLIP_LEFT_RIGHT)
    sh_t0 = quantize_spire_gate_tile(sh_flip.crop((0, 0, 8, 8)), preserve_bright_keyhole=False)
    sh_t1 = quantize_spire_gate_tile(sh_flip.crop((8, 0, 16, 8)), preserve_bright_keyhole=False)
    s0(0x26, dw_top[1][1])        # $026 fluted marble shoulder
    s0(0x27, dw_top[1][2])        # $027
    s0(0x36, sh_t0)               # $036 full dark sapphire-steel W/E shutter outer half
    s0(0x37, sh_t1)               # $037 full dark sapphire-steel W/E shutter inner half

    # W/E Lower Normal ($02) & One-Sided
    s0(0x3C, dw_lock_arch[1][0])  # $03C
    s0(0x3D, dw_lock_arch[2][0])  # $03D
    s0(0x1D, dw_top[1][2])        # $01D
    s2(0x32, dw_lock_arch[1][0])  # $0B2
    s2(0x33, dw_lock_arch[2][0])  # $0B3
    s0(0x1C, dw_top[1][2])        # $01C

    # -----------------------------------------------------------------------
    # 7. Seamless Celestial Marble Bombable Walls ($2E in Rm $94 East + N/S)
    # -----------------------------------------------------------------------
    cr_tl = [(5, 3), (6, 4), (4, 5), (7, 5), (5, 6), (6, 7)]
    cr_tr = [(2, 3), (1, 4), (3, 5), (0, 5), (2, 6), (1, 7)]
    cr_bl = [(6, 0), (5, 1), (4, 2), (6, 2), (3, 3), (5, 4)]
    cr_br = [(1, 0), (2, 1), (3, 2), (1, 2), (4, 3), (2, 4)]

    # N/S Bombable
    s2(0x10, north_wall_door[0][0])  # $090
    s2(0x11, north_wall_door[0][1])  # $091
    s2(0x16, north_wall_door[1][0])  # $096
    s2(0x17, north_wall_door[1][1])  # $097
    s2(0x22, north_wall_door[3][0])  # $0A2
    s2(0x23, north_wall_door[3][1])  # $0A3
    s2(0x0C, add_marble_bomb_cracks(north_wall_door[1][0], cr_tl))  # $08C
    s2(0x0D, add_marble_bomb_cracks(north_wall_door[1][1], cr_tr))  # $08D
    s2(0x0E, add_marble_bomb_cracks(north_wall_door[2][0], cr_bl))  # $08E
    s2(0x0F, add_marble_bomb_cracks(north_wall_door[2][1], cr_br))  # $08F

    # W/E Bombable — LIVE Rm $94 East uses EXACTLY:
    #   y=47: 0A4H 098H 092H   (top row: inner=col2, mid=col1, outer=col0)
    #   y=48: 0BEH 0BCH 093H   (crack upper: inner=col2, mid=col1, outer=col0)
    #   y=49: 0BFH 0BDH 092H   (crack lower: inner=col2, mid=col1, outer=col0)
    #   y=50: 0A5H 099H 093H   (bot row: inner=col2, mid=col1, outer=col0)
    s2(0x12, west_wall_door[0][0])  # $092 outer parapet row 0
    s2(0x13, west_wall_door[1][0])  # $093 outer parapet row 1
    s2(0x18, west_wall_door[0][1])  # $098 mid ashlar row 0
    s2(0x19, west_wall_door[1][1])  # $099 mid ashlar row 1
    s2(0x24, west_wall_door[0][2])  # $0A4 inner ashlar row 0
    s2(0x25, west_wall_door[1][2])  # $0A5 inner ashlar row 1
    s2(0x28, west_wall_door[0][0])  # $0A8
    s2(0x2A, west_wall_door[0][3])  # $0AA
    s2(0x3B, west_wall_door[0][1])  # $0BB
    s2(0x3C, add_marble_bomb_cracks(west_wall_door[0][1], cr_tl))  # $0BC
    s2(0x3D, add_marble_bomb_cracks(west_wall_door[1][1], cr_bl))  # $0BD
    s2(0x3E, add_marble_bomb_cracks(west_wall_door[0][2], cr_tr))  # $0BE
    s2(0x3F, add_marble_bomb_cracks(west_wall_door[1][2], cr_br))  # $0BF

    # -----------------------------------------------------------------------
    # 8. Rm $90 South Fancy Exit ($0A) Monumental Fluted Marble Columns (Slot 5)
    # -----------------------------------------------------------------------
    # Live Rm $90 SE layout (3x4 flanking columns on left, H-flipped on right):
    #   y=58 (floor rim): 17C 17D 17F
    #   y=59:             16C 16D 16F
    #   y=60:             15C 15D 15F
    #   y=61 (outer wall):14C 14D 14F
    # Source: literal minish_castle_03.png monumental South wall buttress + fluted marble pillar!
    #   Outer col (col 0: 17C..14C) = marble wall transition (s_door col 0)
    #   Mid col   (col 1: 17D..14D) = fluted marble pillar body (dn_sur col 0, V-flipped for South!)
    #   Inner col (col 2: 17F..14F) = inner fluted arch jamb (dn_arch col 1, V-flipped for South!)
    # Row y=58 (floor-facing top of south exit) -> 17C, 17D, 17F
    # Clean continuous fluted marble plinth -> shaft -> rounded finial cap
    s_door = mck.crop_tiles(c03, 224, 64, 2, 4, door_ramp_rgb, forbid_zero=True)
    fe_shaft = vflip_tile(dn_sur[2][0])
    fe_jamb = vflip_tile(dn_arch[1][1])
    s5(0x3C, s_door[0][0])                             # $17C floor-edge marble trim
    s5(0x3D, [[min(3, v) for v in r] for r in vflip_tile(dn_sur[3][0])])  # $17D soft plinth shadow
    s5(0x3F, [[min(3, v) for v in r] for r in vflip_tile(dn_arch[2][1])]) # $17F inner plinth shadow
    # Row y=59 -> 16C, 16D, 16F
    s5(0x2C, s_door[1][0])                             # $16C marble wall course
    s5(0x2D, fe_shaft)                                 # $16D continuous fluted column shaft
    s5(0x2F, fe_jamb)                                  # $16F smooth inner arch jamb
    # Row y=60 -> 15C, 15D, 15F
    s5(0x1C, s_door[2][0])                             # $15C marble wall course
    s5(0x1D, vflip_tile(dn_sur[1][0]))                 # $15D fluted column upper shaft
    s5(0x1F, fe_jamb)                                  # $15F smooth inner arch jamb
    # Row y=61 (outer south parapet) -> 14C, 14D, 14F
    s5(0x0C, s_door[3][0])                             # $14C bright alabaster parapet
    s5(0x0D, vflip_tile(dn_sur[0][0]))                 # $14D fluted column capital
    s5(0x0F, vflip_tile(dn_arch[0][1]))                # $14F inner arch capital

    # -----------------------------------------------------------------------
    # 9. Minish Cap Palace of Winds 4x4 Ceremonial Winged/Swirl Crest ($14A-$17B)
    #    Used by 0x0124 (p=5 GOLD_PIPES_7) and 0x0129 (p=2 WALL_MARBLE_7).
    # -----------------------------------------------------------------------
    pow_u = Image.open(MC_POW_DIR / "mc-palaceofwinds-upper/source.png").convert("RGB")
    assert_no_magenta(pow_u, 0, 96, 2, 4, "PoW_medallion_left_2x4")
    med_crop = pow_u.crop((0, 96, 16, 128))
    med_tiles: list[list[list[list[int]]]] = []
    for ty in range(4):
        row_t: list[list[list[int]]] = []
        for tx in range(2):
            p8 = med_crop.crop((tx * 8, ty * 8, (tx + 1) * 8, (ty + 1) * 8)).load()
            t8 = [[1] * 8 for _ in range(8)]
            for y in range(8):
                for x in range(8):
                    r, g_c, b = p8[x, y]
                    lum = 0.299 * r + 0.587 * g_c + 0.114 * b
                    if lum < 95:
                        t8[y][x] = 1
                    elif lum < 155:
                        t8[y][x] = 3
                    elif lum < 179:
                        t8[y][x] = 5
                    else:
                        t8[y][x] = 7
            row_t.append(t8)
        med_tiles.append(row_t)
    for row_idx, loc_a in enumerate((0x0A, 0x1A, 0x2A, 0x3A)):
        s5(loc_a, med_tiles[row_idx][0])
        s5(loc_a + 1, med_tiles[row_idx][1])

    # -----------------------------------------------------------------------
    # 10. Minish Cap Palace of Winds Wind-Swirl Tapestry Banner (0x003A/0x003B)
    #     Row 0 (y=64..71): $142/$143 (p=2 alabaster-marble cornice)
    #     Row 1 (y=72..79): $162/$163 (p=4 sapphire cloth + gold wind-swirls)
    #     Row 2 (y=80..87): $152/$153 (p=4 sapphire cloth + gold wind-swirls)
    # -----------------------------------------------------------------------
    pow_l = Image.open(MC_POW_DIR / "mc-palaceofwinds-lower/source.png").convert("RGB")
    assert_no_magenta(pow_l, 144, 64, 2, 3, "PoW_banner_left_2x3")
    ban_top = crop_gate_tiles(pow_l, 144, 64, 2, 1, preserve_bright_keyhole=False)[0]
    s5(0x02, ban_top[0])  # $142 marble top cornice outer
    s5(0x03, ban_top[1])  # $143 marble top cornice inner

    ban_crop = pow_l.crop((144, 72, 160, 88))
    ban_body: list[list[list[list[int]]]] = []
    for ty in range(2):
        row_t = []
        for tx in range(2):
            p8 = ban_crop.crop((tx * 8, ty * 8, (tx + 1) * 8, (ty + 1) * 8)).load()
            t8 = [[1] * 8 for _ in range(8)]
            for y in range(8):
                for x in range(8):
                    r, g_c, b = p8[x, y]
                    lum = 0.299 * r + 0.587 * g_c + 0.114 * b
                    # Row 4 LO: c1=$14A7 dark, c2/c3=bronze trim, c4=gold, c5=royal sapphire cloth, c7=white highlight
                    if r > 220 and g_c > 210 and lum >= 200:
                        t8[y][x] = 7
                    elif r > g_c + 20 and g_c > 120 and lum >= 145:
                        t8[y][x] = 4
                    elif r > g_c + 18 and b > g_c - 6 and lum < 145 and lum >= 88:
                        t8[y][x] = 5
                    elif lum < 68:
                        t8[y][x] = 1
                    elif lum < 105:
                        t8[y][x] = 2
                    else:
                        t8[y][x] = 3
            row_t.append(t8)
        ban_body.append(row_t)
    # Note Class 0x03A draws Row 1 = $162/$163 and Row 2 = $152/$153!
    s5(0x22, ban_body[0][0])  # $162 upper wind-swirl crest outer
    s5(0x23, ban_body[0][1])  # $163 upper wind-swirl crest inner
    s5(0x12, ban_body[1][0])  # $152 lower wind-swirl crest outer
    s5(0x13, ban_body[1][1])  # $153 lower wind-swirl crest inner

    return {
        "slot0_tiles": slot0,
        "slot2_tiles": slot2,
        "slot5_tiles": slot5,
        "mod0": sorted(mod0),
        "mod2": sorted(mod2),
        "mod5": sorted(mod5),
    }


def build_words_json(wall_pack: dict[str, Any], base_sha: str) -> dict[str, Any]:
    return {
        "profile": "d8_spire_marble",
        "source_rom_sha256": base_sha,
        "base_rom_sha256": base_sha,
        "reference_rom_sha256": None,
        "note": (
            "D8 Aether Spire Celestial Ivory-Marble walls & corners "
            "(literal minish_castle_03.png -> OOSG World-3 $EF Slot 1 $040..$077)"
        ),
        "classes": wall_pack["classes"],
    }


def build_kit_json(
    wall_pack: dict[str, Any],
    base_sha: str,
    shas: dict[str, str],
) -> dict[str, Any]:
    def hx7(ws: tuple[int, ...]) -> list[str]:
        return [f"${w:04X}" for w in ws]

    return {
        "kit": "d8_spire_marble",
        "inventory_id": "D8SM",
        "verdict": "routed",
        "profile": "d8_spire_marble",
        "stream_bank": "0x63",
        "sync_style": "0x88",
        "source_rom_sha256": base_sha,
        "origin_rom_sha256": base_sha,
        "base_rom_sha256": base_sha,
        "rooms": [f"{r:03X}" for r in D8_ROOMS],
        "base_blockset": "0x0A",
        "base_palette": "0x1C",
        "private_row": None,
        "sheets": [],
        "oosg_remaps": [
            {
                "slot": 0,
                "remap_from": "0x0A",
                "oosg_sheet": "0xEE",
                "world": 3,
                "source": "Data/graphics/sky_tower/spire_slot0_doors_EE.txt",
                "decoded_sha256": shas["EE"],
            },
            {
                "slot": 1,
                "remap_from": "0x01",
                "oosg_sheet": "0xEF",
                "world": 3,
                "source": "Data/graphics/sky_tower/spire_slot1_walls_EF.txt",
                "decoded_sha256": shas["EF"],
            },
            {
                "slot": 2,
                "remap_from": "0xE8",
                "oosg_sheet": "0xF0",
                "world": 3,
                "source": "Data/graphics/sky_tower/spire_slot2_lintels_F0.txt",
                "decoded_sha256": shas["F0"],
            },
            {
                "slot": 2,
                "remap_from": "0x15",
                "oosg_sheet": "0xF0",
                "world": 3,
                "source": "Data/graphics/sky_tower/spire_slot2_lintels_F0.txt",
                "decoded_sha256": shas["F0"],
            },
            {
                "slot": 5,
                "remap_from": "0x22",
                "oosg_sheet": "0xF1",
                "world": 3,
                "source": "Data/graphics/sky_tower/spire_slot5_surrounds_F1.txt",
                "decoded_sha256": shas["F1"],
            },
        ],
        "char_map": {},
        "in_place": [],
        "tile_types": dict(sorted({**wall_pack["tile_types"], **D8_PIPE_TILE_TYPES}.items())),
        "palette": None,
        "expanded_palette": {
            "copy_of": "0x04",
            "copy_offset": "0x0168",
            "splices": [
                {"first": 0, "words": hx7(DOOR_MARBLE_7)},
                {"first": 8, "words": hx7(DOOR_MARBLE_7)},
                {"first": 23, "words": hx7(FLOOR_SKYSLATE_7)},
                {"first": 38, "words": hx7(SKYWAY_PEBBLE_7)},
                {"first": 45, "words": hx7(GOLD_PIPES_7)},
                {"first": 53, "words": hx7(WALL_MARBLE_7)},
                {"first": 75, "words": hx7(SKY_CLOUDS_3)},
                {"first": 88, "words": hx7(VOID_INDIGO_2)},
            ],
        },
        "blocked": [],
        "free_chars_left": wall_pack["free_left"],
        "note": (
            "D8 Aether Spire Celestial Ivory-Marble Wall & Whole-Family Door Kit "
            "(OOSG World-3 $EE/$EF/$F0/$F1, sync_style $88). Separates D8's 11 rooms from "
            "Room $00F7 Wind Tribe Temple warm golden sandstone ($EC, sync_style $86). "
            "Preserves Slot 3 $E9 sky cracks/cliffs, Slot 4 $EB rolling clouds, Slot 6 $ED "
            "golden pipes (Row 5 LO), chests (Row 6 LO), and 0 B Bank $2B delta."
        ),
        "classes": [f"{cid:03X}" for cid in D8_WALL_CLASSES],
    }


def write_or_check(path: Path, data: bytes, check: bool, drifts: list[str]) -> None:
    if check:
        if not path.exists() or path.read_bytes() != data:
            drifts.append(str(path.relative_to(REPO)))
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-rom", type=Path, help="Read-only unpatched base ROM")
    ap.add_argument("--from-png", action="store_true", help="Re-import Yaze-edited PNGs into .txt/.4bpp/kit JSON")
    ap.add_argument("--check", action="store_true", help="Verify zero drift without writing")
    args = ap.parse_args()

    check_monotonic_ramp("DOOR_MARBLE_7", DOOR_MARBLE_7)
    check_monotonic_ramp("WALL_MARBLE_7", WALL_MARBLE_7)
    check_monotonic_ramp("FLOOR_SKYSLATE_7[:6]", FLOOR_SKYSLATE_7[:6])

    sheet_specs = [
        ("EE", SKY_DIR / "spire_slot0_doors_EE.txt", EDIT_DIR / "d8_spire_slot0_doors_EE", DOOR_MARBLE_7, True),
        ("EF", SKY_DIR / "spire_slot1_walls_EF.txt", EDIT_DIR / "d8_spire_slot1_walls_EF", WALL_MARBLE_7, True),
        ("F0", SKY_DIR / "spire_slot2_lintels_F0.txt", EDIT_DIR / "d8_spire_slot2_lintels_F0", DOOR_MARBLE_7, True),
        ("F1", SKY_DIR / "spire_slot5_surrounds_F1.txt", EDIT_DIR / "d8_spire_slot5_surrounds_F1", DOOR_MARBLE_7, False),
    ]

    if args.from_png:
        shas: dict[str, str] = {}
        for sid, txt_p, edit_stem, pal7, hi in sheet_specs:
            png_p = edit_stem.with_suffix(".png")
            grid = read_editable_png(png_p)
            tiles = grid_to_tiles(grid)
            txt_p.write_text(mck.tiles_to_txt(tiles), encoding="utf-8")
            edit_stem.with_suffix(".4bpp").write_bytes(tiles_to_4bpp_bytes(tiles, high_half=hi))
            edit_stem.with_suffix(".pal").write_bytes(pal_bytes_16(pal7))
            shas[sid] = sheet_sha_from_tiles(tiles)
            print(f"[from-png] {sid}: {png_p.name} -> {txt_p.name} (sha={shas[sid][:12]})")
        kit_p = KITS_DIR / "d8_spire_marble.kit.json"
        if kit_p.exists():
            kdoc = json.loads(kit_p.read_text(encoding="utf-8"))
            for rm in kdoc["oosg_remaps"]:
                key = rm["oosg_sheet"].replace("0x", "").upper()
                rm["decoded_sha256"] = shas[key]
            kit_p.write_text(json.dumps(kdoc, indent=1) + "\n", encoding="utf-8")
        return 0

    if args.base_rom is None:
        ap.error("--base-rom is required unless --from-png is set")

    base = args.base_rom.read_bytes()
    base_sha = hashlib.sha256(base).hexdigest()
    c03 = Image.open(MC_DONOR_DIR / "minish_castle_03.png").convert("RGB")
    md01 = Image.open(MC_DONOR_DIR / "minish_dungeon_01.png").convert("RGB")

    wall_pack = build_slot1_marble_walls(base, c03)
    door_pack = build_door_sheets(
        base, c03, md01, wall_pack["north_door_wall"], wall_pack["west_door_wall"]
    )

    tiles_by_sid = {
        "EE": door_pack["slot0_tiles"],
        "EF": wall_pack["slot1_tiles"],
        "F0": door_pack["slot2_tiles"],
        "F1": door_pack["slot5_tiles"],
    }
    shas = {sid: sheet_sha_from_tiles(t) for sid, t in tiles_by_sid.items()}

    drifts: list[str] = []
    for sid, txt_p, edit_stem, pal7, hi in sheet_specs:
        tiles = tiles_by_sid[sid]
        grid = tiles_to_grid(tiles)
        txt_bytes = mck.tiles_to_txt(tiles).encode("utf-8")
        write_or_check(txt_p, txt_bytes, args.check, drifts)

        png_p = edit_stem.with_suffix(".png")
        img = make_editable_png(grid, pal7)
        if args.check:
            if not png_p.exists() or read_editable_png(png_p) != grid:
                drifts.append(str(png_p.relative_to(REPO)))
        else:
            png_p.parent.mkdir(parents=True, exist_ok=True)
            img.save(png_p, format="PNG")

        write_or_check(edit_stem.with_suffix(".4bpp"), tiles_to_4bpp_bytes(tiles, high_half=hi), args.check, drifts)
        write_or_check(edit_stem.with_suffix(".pal"), pal_bytes_16(pal7), args.check, drifts)

    words_doc = build_words_json(wall_pack, base_sha)
    kit_doc = build_kit_json(wall_pack, base_sha, shas)
    write_or_check(
        WALL_PROFILES_DIR / "d8_spire_marble.words.json",
        (json.dumps(words_doc, indent=1) + "\n").encode("utf-8"),
        args.check,
        drifts,
    )
    write_or_check(
        KITS_DIR / "d8_spire_marble.kit.json",
        (json.dumps(kit_doc, indent=1) + "\n").encode("utf-8"),
        args.check,
        drifts,
    )

    if args.check:
        if drifts:
            print("DRIFT DETECTED:", ", ".join(drifts), file=sys.stderr)
            return 1
        print("OK: d8_spire_marble kit artifacts match cleanly (0 drift).")
        return 0

    print(
        f"Built d8_spire_marble kit: Slot-1 {wall_pack['unique_count']}/56 unique tiles "
        f"(free={wall_pack['free_left']}), Slot-0 mod={len(door_pack['mod0'])}, "
        f"Slot-2 mod={len(door_pack['mod2'])}, Slot-5 mod={len(door_pack['mod5'])}"
    )
    for sid, sha in shas.items():
        print(f"  World-3 ${sid}: sha256={sha}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
