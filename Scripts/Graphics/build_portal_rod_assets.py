#!/usr/bin/env python3
"""Build 4BPP SNES Sprite Assets for Portal Rod V2 (LW 16-bit + Eon Abyss GBC),
GBC Clockwork Beetle, and Vanilla $EE VRAM Restore Tiles.

Outputs (all packed directly to native SNES 4bpp tile format):
  - Data/graphics/items/portal_rod_lw.4bpp          (1,920 B = 15x 16x16 blocks)
  - Data/graphics/items/portal_rod_gbc.4bpp         (1,920 B = 15x 16x16 blocks)
  - Data/graphics/items/clockwork_beetle_gbc.4bpp   (  512 B =  4x 16x16 blocks)
  - Data/graphics/items/portal_vanilla_ee_lw.4bpp   (  128 B =  1x 16x16 block)
  - Data/graphics/items/portal_vanilla_ee_gbc.4bpp  (  128 B =  1x 16x16 block)

Block index contract (shared by portal_rod_lw.4bpp & portal_rod_gbc.4bpp):
   0 = Held Hilt Down  (SP-4)
   1 = Held Hilt Up    (SP-4)
   2 = Held Hilt Left  (SP-4)
   3 = Held Hilt Right (SP-4)
   4 = Prong Flare     (SP-2 Blue / SP-1 Orange)
   5 = Reticle Valid   (SP-2 Blue / SP-1 Orange)
   6 = Reticle Invalid (SP-1 / SP-2 dark warning)
   7 = Rift Bolt H (R) (SP-2 Blue / SP-1 Orange; H-flips Left)
   8 = Rift Bolt V (D) (SP-2 Blue / SP-1 Orange; V-flips Up)
   9 = Bloom Frame 0   (SP-2 Blue / SP-1 Orange)
  10 = Bloom Frame 1   (SP-2 Blue / SP-1 Orange)
  11 = Bloom Frame 2   (SP-2 Blue / SP-1 Orange)
  12 = Portal Idle 0   (SP-2 Blue / SP-1 Orange)
  13 = Portal Idle 1   (SP-2 Blue / SP-1 Orange)
  14 = Portal Idle 2   (SP-2 Blue / SP-1 Orange)
"""

from __future__ import annotations

import argparse
import struct
from pathlib import Path
from typing import Dict, List, Sequence, Tuple
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
ROM_OOS = ROOT / "Roms" / "oos168x.sfc"
OUT_ITEMS = ROOT / "Data" / "graphics" / "items"
ABYSS_SPR07_3BPP = ROOT / "Data" / "graphics" / "editable" / "abyss_gbc_items_fx" / "abyss_spr07_fx2.3bpp"
LW_BEETLE_4BPP = OUT_ITEMS / "clockwork_beetle.4bpp"

CHAR_TO_IDX: Dict[str, int] = {
    ".": 0,
    "1": 1, "2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7,
    "8": 8, "9": 9, "a": 10, "b": 11, "c": 12, "d": 13, "e": 14, "f": 15,
}


def parse_grid(rows: Sequence[str], label: str) -> List[List[int]]:
    assert len(rows) == 16, f"{label}: expected 16 rows, got {len(rows)}"
    grid: List[List[int]] = []
    for r_i, row in enumerate(rows):
        assert len(row) == 16, f"{label} row {r_i}: expected 16 cols, got {len(row)} ({row!r})"
        grid.append([CHAR_TO_IDX[ch] for ch in row])
    return grid


def flip_h(grid: List[List[int]]) -> List[List[int]]:
    return [list(reversed(r)) for r in grid]


def flip_v(grid: List[List[int]]) -> List[List[int]]:
    return [list(r) for r in reversed(grid)]


def transpose_down(grid: List[List[int]]) -> List[List[int]]:
    """Rotate Right-pointing symmetric bolt 90 deg to Down-pointing."""
    return [[grid[x][y] for x in range(16)] for y in range(16)]


def encode_4bpp_tile(grid: List[List[int]], x0: int, y0: int) -> bytes:
    """Encode an 8x8 slice (x0..x0+7, y0..y0+7) into 32 bytes SNES 4bpp."""
    out = bytearray(32)
    for y in range(8):
        p0 = p1 = p2 = p3 = 0
        row = grid[y0 + y]
        for x in range(8):
            v = row[x0 + x] & 0x0F
            bit = 1 << (7 - x)
            if v & 1:
                p0 |= bit
            if v & 2:
                p1 |= bit
            if v & 4:
                p2 |= bit
            if v & 8:
                p3 |= bit
        out[y * 2] = p0
        out[y * 2 + 1] = p1
        out[16 + y * 2] = p2
        out[16 + y * 2 + 1] = p3
    return bytes(out)


def encode_16x16_block(grid: List[List[int]]) -> bytes:
    """Pack 16x16 grid into 128-byte SNES OBJ block: TL, TR, BL, BR (VRAM $40x0/$41x0)."""
    return (
        encode_4bpp_tile(grid, 0, 0)
        + encode_4bpp_tile(grid, 8, 0)
        + encode_4bpp_tile(grid, 0, 8)
        + encode_4bpp_tile(grid, 8, 8)
    )


def pack_blocks(blocks: Sequence[List[List[int]]]) -> bytes:
    return b"".join(encode_16x16_block(g) for g in blocks)


def decode_4bpp_tile(buf: bytes) -> List[List[int]]:
    out = [[0] * 8 for _ in range(8)]
    for y in range(8):
        p0, p1 = buf[y * 2], buf[y * 2 + 1]
        p2, p3 = buf[16 + y * 2], buf[16 + y * 2 + 1]
        for x in range(8):
            bit = 7 - x
            out[y][x] = (
                ((p0 >> bit) & 1)
                | (((p1 >> bit) & 1) << 1)
                | (((p2 >> bit) & 1) << 2)
                | (((p3 >> bit) & 1) << 3)
            )
    return out


def decode_16x16_block(buf: bytes) -> List[List[int]]:
    tl = decode_4bpp_tile(buf[0:32])
    tr = decode_4bpp_tile(buf[32:64])
    bl = decode_4bpp_tile(buf[64:96])
    br = decode_4bpp_tile(buf[96:128])
    return [tl[y] + tr[y] for y in range(8)] + [bl[y] + br[y] for y in range(8)]


def convert_3bpp_tile_to_4bpp_low(tile3: bytes) -> bytes:
    """Replicate ALTTP Do3To4Low (24 B 3bpp -> 32 B 4bpp with bit 3 = 0)."""
    out = bytearray(32)
    out[0:16] = tile3[0:16]
    for y in range(8):
        out[16 + y * 2] = tile3[16 + y]
        out[16 + y * 2 + 1] = 0
    return bytes(out)


def extract_vanilla_ee_16x16(sheet3bpp: bytes) -> bytes:
    """Extract tiles $EE/$EF/$FE/$FF (indices 46, 47, 62, 63 of 64-tile spr07) as 128 B 4bpp block."""
    assert len(sheet3bpp) >= 64 * 24
    return b"".join(convert_3bpp_tile_to_4bpp_low(sheet3bpp[t * 24 : (t + 1) * 24]) for t in (46, 47, 62, 63))


# ==============================================================================
# PORTAL ROD ART GRIDS (Longer Handle + Shorter Prongs per scawful feedback!)
# ==============================================================================
# SP-4 palette roles:
#   5=#292929 LW rim, 8=#000000 GBC ink rim, e=gold(#FFD539), f=bronze(#BD8B20),
#   1=silver/white, 6/7=Blue wing, 2/a=Red-Orange wing

LW_HILT_RIGHT = parse_grid([
    "................",
    "................",
    "........555.....",  # Wings slid right (x=8..11) for an even longer handle!
    ".......56675....",
    ".......56775555.",  # Top prong (shorter 3px tip + crisp air notch!)
    "......55555e115.",
    ".55f555fe5f555..",  # Long 9px handle (x=0..10), air notch x=13..15!
    "5feeeeeee5e1115.",  # Middle prong
    "5ffffffff5f7115.",
    ".555555ff5f555..",  # Air notch x=13..15!
    "......52255e115.",  # Bottom prong
    ".......52a55555.",
    ".......5aa25....",
    "........555.....",
    "................",
    "................",
], "LW_HILT_RIGHT")

LW_HILT_DOWN = parse_grid([
    "......5555......",  # Longer 10px shaft (y=0..9)
    ".....5feee5.....",
    ".....5fffe5.....",
    ".....5feee5.....",
    ".....5fffe5.....",
    ".....5feee5.....",
    ".....5fffe5.....",
    "..55555ee55555..",  # Wings & crossguard at y=7..10
    ".566775ef522aa5.",
    ".566755ee55aa25.",
    "..5555e11e5555..",
    "..5e5.5115.5e5..",  # Compact 3px shorter prongs (y=11..14)
    "..515.5715.515..",
    "..515.5115.515..",
    "..555.5555.555..",
    "................",
], "LW_HILT_DOWN")

LW_HILT_LEFT = flip_h(LW_HILT_RIGHT)
LW_HILT_UP = flip_v(LW_HILT_DOWN)

GBC_HILT_RIGHT = parse_grid([
    "................",
    "................",
    "........888.....",
    ".......86678....",
    ".......86788888.",
    "......88888e118.",
    ".88f888ee8f888..",
    "8eeeeeeee8e1118.",
    "8ffffffff8f1118.",
    ".888888ee8f888..",
    "......82288e118.",
    ".......82a88888.",
    ".......8aa28....",
    "........888.....",
    "................",
    "................",
], "GBC_HILT_RIGHT")

GBC_HILT_DOWN = parse_grid([
    "......8888......",
    ".....8feee8.....",
    ".....8fffe8.....",
    ".....8feee8.....",
    ".....8fffe8.....",
    ".....8feee8.....",
    ".....8fffe8.....",
    "..88888ee88888..",
    ".866778ef822aa8.",
    ".866788ee88aa28.",
    "..8888e11e8888..",
    "..8e8.8118.8e8..",
    "..818.8118.818..",
    "..818.8118.818..",
    "..888.8888.888..",
    "................",
], "GBC_HILT_DOWN")

GBC_HILT_LEFT = flip_h(GBC_HILT_RIGHT)
GBC_HILT_UP = flip_v(GBC_HILT_DOWN)

# Shared V3 approved FX / Reticles / Bolt / Bloom / Open Portals (LW + GBC)
LW_PRONG_FLARE = parse_grid([
    ".......1........",
    "......c6........",
    "......7...61....",
    "..1c..b...c6....",
    "...76..61.......",
    "..c...1..1...c..",
    ".61..........16.",
    "16............61",
    ".61..........16.",
    "..c...1..1...c..",
    ".......61..67...",
    "....6c...b..c1..",
    "....16...7......",
    "........6c......",
    "........1.......",
    "................",
], "LW_PRONG_FLARE")

LW_RETICLE_VALID = parse_grid([
    "................",
    "................",
    "................",
    "..1cc......cc1..",
    ".c16bb....bb61c.",
    ".61b........b16.",
    ".c.....61.....c.",
    "......1661......",
    ".c.....16.....c.",
    ".61b........b16.",
    ".c16bb....bb61c.",
    "..b55......55b..",
    "...88......88...",
    "................",
    "................",
    "................",
], "LW_RETICLE_VALID")

LW_RETICLE_INVALID = parse_grid([
    "................",
    "................",
    "................",
    "...55b....b55...",
    ".5b5........5b5.",
    ".b5..5c..c5..5b.",
    "......5115......",
    "......b88b......",
    "......5115......",
    ".b5..5c..c5..5b.",
    ".5b5........5b5.",
    "...55b....b55...",
    "....88....88....",
    "................",
    "................",
    "................",
], "LW_RETICLE_INVALID")

LW_RIFT_BOLT = parse_grid([
    "................",
    "................",
    "........6c......",
    "......c671c.....",
    "...c..676111c...",
    ".61...b76111116.",
    "c....b7611111111",
    ".b..c67111111111",
    "c....b7611111111",
    ".61...b76111116.",
    "...c..676111c...",
    "......c671c.....",
    "........6c......",
    "................",
    "................",
    "................",
], "LW_RIFT_BOLT")

LW_BLOOM_0 = parse_grid([
    ".......1........",
    "......c6........",
    ".......1........",
    "......b7c.......",
    "......561.......",
    ".....5b615......",
    ".....5711b5.....",
    ".....561175.....",
    ".....5711b5.....",
    ".....5b615......",
    "......561.......",
    "......b7c.......",
    ".......88.......",
    "................",
    "................",
    "................",
], "LW_BLOOM_0")

LW_BLOOM_1 = parse_grid([
    ".......6........",
    "................",
    "....55cc55......",
    "...5cb66bc5.....",
    "..5cb7117bc5....",
    ".5fb76bb67bf5...",
    ".5c61bbbb16c5...",
    ".5fb76bb67bf5...",
    "..5cb7117bc5....",
    "...5cb66bc5.....",
    "....58bb85......",
    ".....8888.......",
    "................",
    "................",
    "................",
    "................",
], "LW_BLOOM_1")

LW_BLOOM_2 = parse_grid([
    ".....1...6......",
    "................",
    "...55fc1cf55....",
    "..5fb76167bf5...",
    ".5fc71bbbb17cf5.",
    "5fb61b8888b16bf5",
    "5c17b88bb88b71c5",
    "5fb61b8888b16bf5",
    ".5fc71bbbb17cf5.",
    "..5fb76167bf5...",
    "...55fc1cf55....",
    "....88888888....",
    "................",
    "................",
    "................",
    "................",
], "LW_BLOOM_2")

LW_PORTAL_0 = parse_grid([
    "....6.....1.....",
    ".....c..........",
    "...555fc1f555...",
    "..5fb7761677bf5.",
    ".5fc617bbbb76cb5",
    "5fb71b88bb7671c5",
    "5c6b888bb6716bc5",
    ".5b717bbb7617bf5",
    ".5fb67611677bf55",
    "...555f1cf555...",
    "....88888888....",
    "................",
    "................",
    "................",
    "................",
    "................",
], "LW_PORTAL_0")

LW_PORTAL_1 = parse_grid([
    "....1...........",
    "..........6.....",
    "...555f1cf555...",
    "..5fb6177616bf5.",
    ".5fb76bbbb717cb5",
    "5f617bb88b76b1f5",
    "5fc7b888bb716bc5",
    ".5b6177bbb671cf5",
    ".5fb77166177bf55",
    "...555fc1f555...",
    "....88888888....",
    "................",
    "................",
    "................",
    "................",
    "................",
], "LW_PORTAL_1")

LW_PORTAL_2 = parse_grid([
    "......6.........",
    "....1......6....",
    "...555fc1f555...",
    "..5fb7611677bf5.",
    ".5fc67bbbb7617b5",
    "5fb61b88bb7671c5",
    "5c717bb888b16bf5",
    ".5fc617bbb771cb5",
    ".5fb76177617bf55",
    "...555f1cf555...",
    "....88888888....",
    "................",
    "................",
    "................",
    "................",
    "................",
], "LW_PORTAL_2")

GBC_PRONG_FLARE = parse_grid([
    ".......1........",
    "......61c.......",
    "..1.......61....",
    ".61c..b....c6...",
    "..c....11.......",
    ".....16..61.....",
    ".c6..........6c.",
    "11............11",
    ".c6..........6c.",
    ".....16..61.....",
    ".......11....c..",
    "...6c....b..c16.",
    "....16.......1..",
    ".......c16......",
    "........1.......",
    "................",
], "GBC_PRONG_FLARE")

GBC_RETICLE_VALID = parse_grid([
    "................",
    "................",
    "................",
    "..8888....8888..",
    ".811c6b..b6c118.",
    ".8c6b......b6c8.",
    ".8b....61....b8.",
    "......1661......",
    ".8b....16....b8.",
    ".8c6b......b6c8.",
    ".811c6b..b6c118.",
    "..8888....8888..",
    "................",
    "................",
    "................",
    "................",
], "GBC_RETICLE_VALID")

GBC_RETICLE_INVALID = parse_grid([
    "................",
    "................",
    "................",
    "...888....888...",
    ".8bb8......8bb8.",
    ".8b8..8888..8b8.",
    ".....8c88c8.....",
    "......8888......",
    ".....8c88c8.....",
    ".8b8..8888..8b8.",
    ".8bb8......8bb8.",
    "...888....888...",
    "................",
    "................",
    "................",
    "................",
], "GBC_RETICLE_INVALID")

GBC_RIFT_BOLT = parse_grid([
    "................",
    "................",
    ".......888......",
    ".....8c6168.....",
    "..8..8bc1168....",
    ".818.8b611118...",
    "8c8.8bc11111118.",
    ".8..8b6111111118",
    "8c8.8bc11111118.",
    ".818.8b611118...",
    "..8..8bc1168....",
    ".....8c6168.....",
    ".......888......",
    "................",
    "................",
    "................",
], "GBC_RIFT_BOLT")

GBC_BLOOM_0 = parse_grid([
    ".......1........",
    "......61........",
    ".......c........",
    "......b61.......",
    ".....8c118......",
    ".....86118......",
    ".....8c118......",
    ".....86118......",
    ".....8c118......",
    "......b61.......",
    ".......c........",
    "......888.......",
    "................",
    "................",
    "................",
    "................",
], "GBC_BLOOM_0")

GBC_BLOOM_1 = parse_grid([
    ".......6........",
    "................",
    "....8888888.....",
    "...8bcccccb8....",
    "..8bc1661cb8....",
    ".8bc6bbbb6cb8...",
    ".8c1bb88bb1c8...",
    ".8bc6bbbb6cb8...",
    "..8bc1661cb8....",
    "...8bbcccbb8....",
    "....8888888.....",
    "................",
    "................",
    "................",
    "................",
    "................",
], "GBC_BLOOM_1")

GBC_BLOOM_2 = parse_grid([
    ".....1...6......",
    "................",
    "...888118888....",
    "..8bbc616cbb8...",
    ".8bc61bbbb16cb8.",
    "8bc1bb8888bb1cb8",
    "8c16b88bb88b61c8",
    "8bc1bb8888bb1cb8",
    ".8bc61bbbb16cb8.",
    "..8bbc616cbb8...",
    "...888118888....",
    "....88888888....",
    "................",
    "................",
    "................",
    "................",
], "GBC_BLOOM_2")

GBC_PORTAL_0 = parse_grid([
    "....6.....1.....",
    ".....c..........",
    "...8888118888...",
    "..8bbc6161cbb8..",
    ".8bc16bbbb6c1b8.",
    "8c61bb888bbb6c18",
    "81c6b8888bb16cb8",
    ".8b61bbbbb61cbb8",
    "..8bbc1661cbb8..",
    "...8888118888...",
    "....88888888....",
    "................",
    "................",
    "................",
    "................",
    "................",
], "GBC_PORTAL_0")

GBC_PORTAL_1 = parse_grid([
    "..........6.....",
    "......1....c....",
    "...888c11c888...",
    "..8bb16cc61bb8..",
    ".8bc6cbbbb16cb8.",
    "8bc1bb888bb61cb8",
    "8c61b8888bbb1c18",
    ".8b611bbbbc61bb8",
    "..8bb16cc61bb8..",
    "...888c11c888...",
    "....88888888....",
    "................",
    "................",
    "................",
    "................",
    "................",
], "GBC_PORTAL_1")

GBC_PORTAL_2 = parse_grid([
    "......6.........",
    "....1......6....",
    "...8888118888...",
    "..8bbc1661cbb8..",
    ".8b61cbbbb61ccb8",
    "8c16bb888bb16bb8",
    "8bc6b8888bbb61c8",
    ".8b61cbbbb6c1bb8",
    "..8bbc1661cbb8..",
    "...8888118888...",
    "....88888888....",
    "................",
    "................",
    "................",
    "................",
    "................",
], "GBC_PORTAL_2")


# ==============================================================================
# EON ABYSS GBC CLOCKWORK BEETLE (SP-2 normal, SP-1 low-battery alert flash)
# Same 4-frame slot layout as clockwork_beetle.4bpp: 0=UP0, 1=UP1, 2=RT0, 3=RT1
# Uses 8=pure #000000 GBC ink outline, b/c=cobalt/sky-blue carapace (flash crimson/coral),
# e/f=amber-gold/bronze clockwork pincers & key (flash silver/slate), 6/9=bright GBC wings!
# ==============================================================================

GBC_BEETLE_UP0 = parse_grid([
    ".888........888.",
    "8e998......899e8",
    "8eee8.8888.8eee8",  # Chunky GBC pincers & helmet
    ".8ef88c99c88fe8.",
    ".89e8fbbbbff998.",
    "89968c9999f86998",  # 1px crisp black wing divider + white/seafoam wide Oracle wings
    "86698fcbbc889668",
    "8668feccccff8668",
    ".888febbbbef888.",
    "...8fee99eef8...",
    "...8ffecceff8...",
    "....8ffe8ff8....",
    ".....8e88e8.....",
    "......8888......",
    "................",
    "................",
], "GBC_BEETLE_UP0")

GBC_BEETLE_UP1 = parse_grid([
    ".888........888.",
    "8e998......899e8",
    "8eee8.8888.8eee8",
    ".8ef88c99c88fe8.",
    "..888fbbbbff88..",
    "...88c9999f88...",  # Wings swept down-inward for energetic GBC flap contrast
    "..888fcbbcf888..",
    ".8998fccccf8998.",
    "8668febbbbef8668",
    "8698fee99eef8968",
    ".888ffecceff888.",
    "....8ffe8ff8....",
    ".....8e88e8.....",
    "......8888......",
    "................",
    "................",
], "GBC_BEETLE_UP1")

GBC_BEETLE_RT0 = parse_grid([
    ".....8888.......",
    "....899668......",
    "...8996668......",
    "...8886668..888.",
    "....88ff888ee998",
    "..88ffecc88e99e8",
    ".8ffecc99ee88ee8",
    ".8ffebbbb9988...",
    ".8ffebbbb9988...",
    ".8ffecc99ee88ee8",
    "..88ffecc88e99e8",
    "....88ff888ee998",
    "...8886668..888.",
    "...8996668......",
    "....899668......",
    ".....8888.......",
], "GBC_BEETLE_RT0")

GBC_BEETLE_RT1 = parse_grid([
    "................",
    "................",
    "...8888.........",
    "..899668....888.",
    "..888ff88.8ee998",
    ".88ffecc888e99e8",
    "8ffecc99ee88ee8.",
    "8ffebbbb9988....",
    "8ffebbbb9988....",
    "8ffecc99ee88ee8.",
    ".88ffecc888e99e8",
    "..888ff88.8ee998",
    "..899668....888.",
    "...8888.........",
    "................",
    "................",
], "GBC_BEETLE_RT1")


def bgr555_to_rgb(word: int) -> Tuple[int, int, int]:
    return (((word & 0x1F) * 255) // 31, (((word >> 5) & 0x1F) * 255) // 31, (((word >> 10) & 0x1F) * 255) // 31)


def load_palettes(rom_bytes: bytes) -> Dict[str, Dict[int, List[Tuple[int, int, int]]]]:
    out = {}
    for name, base in [("lw", 0x0DD218), ("abyss", 0x0DD290)]:
        out[name] = {}
        for sp in range(1, 5):
            off = base + (sp - 1) * 30
            out[name][sp] = [(0, 0, 0)] + [bgr555_to_rgb(struct.unpack_from("<H", rom_bytes, off + i * 2)[0]) for i in range(15)]
    return out


def read_blocks(path: Path, count: int) -> List[List[List[int]]]:
    raw = path.read_bytes()
    if len(raw) != count * 128:
        raise ValueError(f"{path}: expected {count} 16x16 blocks, found {len(raw)} bytes")
    return [decode_16x16_block(raw[i:i + 128]) for i in range(0, len(raw), 128)]


def render_proof_png(pals: Dict[str, Dict[int, List[Tuple[int, int, int]]]], preview_path: Path) -> None:
    lw = pals["lw"]
    ab = pals["abyss"]
    lw_beetle = read_blocks(LW_BEETLE_4BPP, 4)
    gbc_beetle = read_blocks(OUT_ITEMS / "clockwork_beetle_gbc.4bpp", 4)
    lw_hilts = read_blocks(OUT_ITEMS / "portal_rod_lw.4bpp", 15)[:4]
    gbc_hilts = read_blocks(OUT_ITEMS / "portal_rod_gbc.4bpp", 15)[:4]
    directions = ("Down", "Up", "Left", "Right")

    W, H = 980, 440
    canvas = Image.new("RGB", (W, H), (20, 24, 34))
    draw = ImageDraw.Draw(canvas)
    draw.text((16, 12), "FINAL ASSET CHECK: LONGER-HANDLE / SHORTER-PRONG HILTS + EON ABYSS GBC CLOCKWORK BEETLE", fill=(255, 224, 130))

    def grid_to_img(g: List[List[int]], pal: List[Tuple[int, int, int]], bg: Tuple[int, int, int], scale: int) -> Image.Image:
        im = Image.new("RGB", (16, 16), bg)
        px = im.load()
        for y in range(16):
            for x in range(16):
                idx = g[y][x]
                if idx != 0:
                    px[x, y] = pal[idx]
        return im.resize((16 * scale, 16 * scale), Image.NEAREST)

    # Row 1: LW & GBC Updated Hilts (4 dirs each)
    draw.text((16, 44), "LW Updated Hilts (SP-4):", fill=(140, 220, 255))
    for i, (nm, g) in enumerate(zip(directions, lw_hilts)):
        x = 20 + i * 110
        canvas.paste(grid_to_img(g, lw[4], (58, 118, 52), 5), (x, 66))
        canvas.paste(grid_to_img(g, lw[4], (58, 118, 52), 1), (x + 84, 66))
        draw.text((x, 152), f"LW {nm}", fill=(220, 232, 244))

    draw.text((500, 44), "GBC Updated Hilts (Abyss SP-4):", fill=(164, 244, 178))
    for i, (nm, g) in enumerate(zip(directions, gbc_hilts)):
        x = 500 + i * 110
        canvas.paste(grid_to_img(g, ab[4], (112, 134, 52), 5), (x, 66))
        canvas.paste(grid_to_img(g, ab[4], (112, 134, 52), 1), (x + 84, 66))
        draw.text((x, 152), f"GBC {nm}", fill=(220, 232, 244))

    # Row 2: LW Clockwork Beetle vs Eon Abyss GBC Clockwork Beetle (Normal SP-2 + Low-Batt Flash SP-1)
    draw.text((16, 200), "LW Clockwork Beetle (Existing SP-2):", fill=(140, 220, 255))
    for i, (nm, g) in enumerate([("UP0", lw_beetle[0]), ("UP1", lw_beetle[1]), ("RT0", lw_beetle[2]), ("RT1", lw_beetle[3])]):
        x = 20 + i * 110
        canvas.paste(grid_to_img(g, lw[2], (58, 118, 52), 5), (x, 222))
        canvas.paste(grid_to_img(g, lw[2], (58, 118, 52), 1), (x + 84, 222))
        draw.text((x, 308), f"LW {nm}", fill=(220, 232, 244))

    draw.text((500, 200), "Eon Abyss GBC Clockwork Beetle (Abyss SP-2 + Low-Batt SP-1):", fill=(164, 244, 178))
    for i, (nm, g) in enumerate([("UP0", gbc_beetle[0]), ("UP1", gbc_beetle[1]), ("RT0", gbc_beetle[2]), ("RT1", gbc_beetle[3])]):
        x = 500 + i * 110
        canvas.paste(grid_to_img(g, ab[2], (112, 134, 52), 5), (x, 222))
        canvas.paste(grid_to_img(g, ab[1], (112, 134, 52), 3), (x + 28, 314))
        canvas.paste(grid_to_img(g, ab[2], (112, 134, 52), 1), (x + 84, 222))
        draw.text((x, 370), f"GBC {nm}", fill=(220, 232, 244))

    preview_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(preview_path)


def builtin_artwork(rom_bytes: bytes) -> Dict[str, bytes]:
    lw_blocks = [
        LW_HILT_DOWN, LW_HILT_UP, LW_HILT_LEFT, LW_HILT_RIGHT,
        LW_PRONG_FLARE, LW_RETICLE_VALID, LW_RETICLE_INVALID,
        LW_RIFT_BOLT, transpose_down(LW_RIFT_BOLT),
        LW_BLOOM_0, LW_BLOOM_1, LW_BLOOM_2,
        LW_PORTAL_0, LW_PORTAL_1, LW_PORTAL_2,
    ]
    gbc_blocks = [
        GBC_HILT_DOWN, GBC_HILT_UP, GBC_HILT_LEFT, GBC_HILT_RIGHT,
        GBC_PRONG_FLARE, GBC_RETICLE_VALID, GBC_RETICLE_INVALID,
        GBC_RIFT_BOLT, transpose_down(GBC_RIFT_BOLT),
        GBC_BLOOM_0, GBC_BLOOM_1, GBC_BLOOM_2,
        GBC_PORTAL_0, GBC_PORTAL_1, GBC_PORTAL_2,
    ]
    beetle_gbc_blocks = [GBC_BEETLE_UP0, GBC_BEETLE_UP1, GBC_BEETLE_RT0, GBC_BEETLE_RT1]

    lw_bin = pack_blocks(lw_blocks)
    gbc_bin = pack_blocks(gbc_blocks)
    beetle_bin = pack_blocks(beetle_gbc_blocks)

    assert len(lw_bin) == 1920
    assert len(gbc_bin) == 1920
    assert len(beetle_bin) == 512

    # Vanilla Sheet $7A ($119A00 -> PC 0x089A00) in oos168x.sfc holds OOS LW spr07!
    def snes_to_pc(a: int) -> int:
        return ((a >> 16) & 0x7F) * 0x8000 + (a & 0x7FFF)

    b = rom_bytes[snes_to_pc(0x23FD00) + 0x7A]
    h = rom_bytes[snes_to_pc(0x23FE00) + 0x7A]
    l = rom_bytes[snes_to_pc(0x23FF00) + 0x7A]
    lw_spr07_pc = snes_to_pc((b << 16) | (h << 8) | l)
    ee_lw_bin = extract_vanilla_ee_16x16(rom_bytes[lw_spr07_pc : lw_spr07_pc + 1536])
    ee_gbc_bin = extract_vanilla_ee_16x16(ABYSS_SPR07_3BPP.read_bytes())
    assert len(ee_lw_bin) == 128 and len(ee_gbc_bin) == 128

    return {
        "portal_rod_lw.4bpp": lw_bin,
        "portal_rod_gbc.4bpp": gbc_bin,
        "clockwork_beetle_gbc.4bpp": beetle_bin,
        "portal_vanilla_ee_lw.4bpp": ee_lw_bin,
        "portal_vanilla_ee_gbc.4bpp": ee_gbc_bin,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate the edited Portal Rod and Beetle art or initialize their source files.")
    parser.add_argument("--preview", type=Path, help="Render the current source artwork")
    parser.add_argument("--rom", type=Path, default=ROM_OOS, help="Compiled ROM supplying palettes and the LW restore tile")
    parser.add_argument("--from-builtin", action="store_true", help="Restore reference pixels to all five files")
    args = parser.parse_args()
    blocks = {"portal_rod_lw.4bpp": 15, "portal_rod_gbc.4bpp": 15,
              "clockwork_beetle_gbc.4bpp": 4, "portal_vanilla_ee_lw.4bpp": 1,
              "portal_vanilla_ee_gbc.4bpp": 1}
    targets = {name: OUT_ITEMS / name for name in blocks}
    missing = [name for name, path in targets.items() if not path.exists()]
    if args.from_builtin or missing:
        reference = builtin_artwork(args.rom.read_bytes())
        for name in (targets if args.from_builtin else missing):
            targets[name].write_bytes(reference[name])
    for name, path in targets.items():
        read_blocks(path, blocks[name])
    if args.preview:
        render_proof_png(load_palettes(args.rom.read_bytes()), args.preview)
    print("Validated both Portal Rod sheets, both restore tiles and the GBC Beetle.")


if __name__ == "__main__":
    main()
