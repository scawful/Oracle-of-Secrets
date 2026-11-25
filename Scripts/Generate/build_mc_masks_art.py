#!/usr/bin/env python3
"""Generate Minish-Cap-overhauled 4BPP playable sprite sheets for Wolf Link,
Bunny Link, and Frog Mask.

Replaces vanilla ALTTP Link bodies across all 221 cells with palette-LUT-remapped
Minish Cap proportions from `Data/graphics/link/mc_link_sheet.4bpp` plus direct
pixel-converted frames from Capcom's full Minish Cap Link sprite sheet
(`/Users/scawful/Zelda/ReferenceLibrary/organized/minish-cap/sprites/playable/mc_link_cap_full_6369.png`):

  1. Wolf Link (`Masks/gfx/wolf_link.4bpp`):
     - Preserves Wolf Link's signature grey wolf heads, ears, snout, and tail.
     - Remaps MC Link torso/arms/legs cleanly into `WolfPalette` (sage tunic,
       slate/silver wolf fur, charcoal paws).
     - Converts Capcom's Mole Mitts digging/claw frames (Down, Side, Up, Swipe)
       into Wolf Link's Side Dig (`R03C7`, `R05C5`, `R02C7`), Down Dig (`R22C0..2`),
       Up Dig (`R22C3..5`), and Pounce swipe (`R15C4..6`).
  2. Bunny Link (`Masks/gfx/bunny_link.4bpp`):
     - Preserves Bunny Link's pink bunny heads/ears and fluffy white cotton tail.
     - Remaps MC Link body proportions and Capcom MC Roll/Jump poses into
       `bunny_palette` (sage tunic, pink paws, peach accents, brown boots).
  3. Frog Mask (`Data/graphics/link/mc_frog.4bpp` -> `02_frog.4bpp` Bank `$7C`):
     - Upgrades the Frog Mask heads to crisp Capcom Minish-Cap-style proportions
       derived from Capcom's MC Frog dome silhouette (`B74 #7`), preserving
       `FrogTongue` mouth anchor alignment and Frog's `$7C:F000` SP-7 palette.
     - Remaps MC Link bodies into Frog's cool teal tunic, chartreuse/olive hands,
       and brown boots.

Usage:
  python3 Scripts/Generate/build_mc_masks_art.py
"""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Callable

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MC_SHEET = REPO_ROOT / "Data/graphics/link/mc_link_sheet.4bpp"
DEFAULT_MC_FULL_PNG = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/organized/minish-cap/sprites/playable/mc_link_cap_full_6369.png"
)
DEFAULT_WOLF_OUT = REPO_ROOT / "Masks/gfx/wolf_link.4bpp"
DEFAULT_BUNNY_OUT = REPO_ROOT / "Masks/gfx/bunny_link.4bpp"
DEFAULT_FROG_OUT = REPO_ROOT / "Data/graphics/link/mc_frog.4bpp"

SHEET_BYTES = 0x7000  # 28,672 bytes = 896 8x8 tiles = 28x8 (minus 3) 16x16 cells

# Exact SP-7 BGR555 palettes (word 0 = $0000 transparent)
WOLF_SP7_PALETTE = (
    0x0000, 0x7FFF, 0x2F7D, 0x19B5, 0x3A9C, 0x14A5, 0x1A3D, 0x14B6,
    0x4650, 0x362A, 0x3F4E, 0x162B, 0x318A, 0x39CC, 0x1CE7, 0x76D1,
)
BUNNY_SP7_PALETTE = (
    0x0000, 0x7FFF, 0x2F7D, 0x19B5, 0x3A9C, 0x14A5, 0x19FD, 0x14B6,
    0x55BB, 0x362A, 0x3F4E, 0x162B, 0x22D0, 0x2E5A, 0x1970, 0x7616,
)
FROG_SP7_PALETTE = (
    0x0000, 0x7FFF, 0x237E, 0x11B7, 0x369E, 0x14A5, 0x01FF, 0x1078,
    0x599D, 0x3647, 0x3B68, 0x0A4A, 0x12EF, 0x2A5C, 0x1571, 0x7A18,
)

# Palette LUTs: `mc_link_sheet.4bpp` indices (0..15) -> each mask's exact SP-7 indices
MC_TO_WOLF_LUT: dict[int, int] = {
    0: 0,
    1: 1,   # White highlight
    2: 2,   # Gold belt / buckle
    3: 12,  # Wolf slate grey fur shadow (arms/hands)
    4: 8,   # Wolf light silver-grey fur highlight (hands)
    5: 5,   # Charcoal outline
    6: 2,   # Belt / cuff gold trim
    7: 14,  # Dark charcoal wolf boots / sole
    8: 15,  # Ice-blue accent
    9: 9,   # Tunic darkest shadow (sage)
    10: 10, # Tunic bright highlight
    11: 9,  # Tunic mid-dark -> sage
    12: 10, # Tunic mid-bright -> light green
    13: 12, # Fur/boot mid slate
    14: 14, # Charcoal boot/fur dark
    15: 15, # Magic / FX gleam
}

MC_TO_BUNNY_LUT: dict[int, int] = {
    0: 0,
    1: 1,   # White highlight / tail
    2: 2,   # Gold belt / buckle
    3: 8,   # Pink bunny paws / fur
    4: 4,   # Warm peach paw/face highlight
    5: 5,   # Charcoal outline
    6: 2,   # Gold trim
    7: 14,  # Dark brown boot sole
    8: 8,   # Bunny pink accent
    9: 9,   # Tunic darkest shadow (sage)
    10: 10, # Tunic bright highlight
    11: 9,  # Tunic mid-dark -> sage
    12: 10, # Tunic mid-bright -> light green
    13: 3,  # Mid brown boots
    14: 14, # Dark brown boots
    15: 15, # Magic / lavender FX
}

MC_TO_FROG_LUT: dict[int, int] = {
    0: 0,
    1: 1,   # White highlight
    2: 2,   # Gold belt / buckle
    3: 11,  # Frog olive green hands / skin shadow
    4: 12,  # Frog lime green hands / skin highlight
    5: 5,   # Charcoal outline
    6: 6,   # Amber trim
    7: 14,  # Dark brown boot sole
    8: 8,   # Pink accent
    9: 9,   # Tunic dark teal-green
    10: 10, # Tunic bright teal-green
    11: 9,  # Tunic mid-dark -> teal
    12: 10, # Tunic mid-bright -> bright teal
    13: 13, # Tan-brown boot mid
    14: 14, # Dark brown boots
    15: 15, # Purple FX
}

# Pure 16x16 Body cells (full cell replaced from `mc_link_sheet.4bpp`)
PURE_BODY_CELLS: list[tuple[int, int]] = (
    [(1, c) for c in range(7)]
    + [(2, c) for c in range(8)]
    + [(3, c) for c in range(5)]
    + [(3, 7)]
    + [(4, 0), (4, 1)]
    + [(5, 5), (5, 6), (5, 7)]
    + [(6, 7)]
    + [(7, 5), (7, 6)]
    + [(8, 0), (8, 1), (8, 2), (8, 5), (8, 6)]
    + [(9, 2), (9, 3), (9, 4), (9, 5), (9, 6)]
    + [(10, 2), (10, 6)]
    + [(11, 0), (11, 2), (11, 3), (11, 4)]
    + [(r, c) for r in range(12, 17) for c in range(8) if not (r == 15 and c == 0)]
    + [(17, c) for c in range(3, 8)]
    + [(18, c) for c in range(3, 8)]
    + [(19, c) for c in range(8)]
    + [(20, c) for c in range(3, 8)]
    + [(21, c) for c in range(8)]
    + [(22, c) for c in range(8)]
    + [(23, c) for c in range(2, 8)]
    + [(24, c) for c in range(6)]
    + [(25, 4)]
    + [(26, 7)]
    + [(27, c) for c in range(5)]
)

# Multi-part Head+Body cells split horizontally along collar seam y
COMBO_BODY_PREDICATES: dict[tuple[int, int], Callable[[int], bool]] = {
    (5, 0): lambda y: y >= 13,
    (5, 1): lambda y: y >= 13,
    (5, 2): lambda y: y >= 14,
    (5, 3): lambda y: y >= 13,
    (5, 4): lambda y: y >= 13,
    (6, 0): lambda y: y <= 7,
    (6, 1): lambda y: y <= 7,
    (6, 2): lambda y: y <= 7,
    (6, 3): lambda y: y <= 7,
    (17, 1): lambda y: y >= 13,
    (17, 2): lambda y: y >= 11,
    (18, 1): lambda y: y <= 6,
    (18, 2): lambda y: y <= 4,
    (24, 6): lambda y: y <= 7,
}

# Capcom `mc_link_cap_full_6369.png` index -> target mask LUTs
CAP_TO_WOLF_MITTS: dict[int, int] = {
    15: 5,               # Outline
    169: 9, 164: 9,      # Tunic shadow
    163: 10, 170: 10,    # Tunic light
    150: 14,             # Dark leather / dark shadow
    7: 3,                # Mole Mitts mid leather brown
    149: 2,              # Gold-tan Mole Mitts cuff
    106: 2,              # Gold buckle / trim
    8: 8,                # Silver-grey shaded claw base
    9: 4,                # Ivory claw highlight
    14: 1,               # White razor claw tip
    143: 14, 144: 14,    # Dark charcoal boots
    112: 15,             # Blue accent
}

CAP_TO_BUNNY_ROLL: dict[int, int] = {
    15: 5,
    169: 9, 164: 9,
    163: 10, 170: 10,
    150: 14,
    7: 8,
    149: 4,
    106: 2,
    8: 8,
    9: 4,
    14: 1,
    143: 14, 144: 14,
    112: 15,
}

# Wolf bushy tail pixel stamps on MC walk/dash cells
WOLF_TAIL_SIDE: list[tuple[int, int, int]] = [
    (0, 5, 5), (1, 4, 5), (1, 5, 8), (2, 5, 5),
    (0, 6, 5), (1, 6, 12), (2, 6, 8), (3, 6, 5),
    (0, 7, 5), (1, 7, 12), (2, 7, 8), (3, 7, 5),
    (1, 8, 5), (2, 8, 12), (3, 8, 5),
    (1, 9, 5), (2, 9, 14), (3, 9, 5),
]
# Sits cleanly at lower tunic skirt (y=10..12) so back belt stays intact
WOLF_TAIL_UP: list[tuple[int, int, int]] = [
    (7, 10, 5), (8, 10, 8), (9, 10, 12), (10, 10, 5),
    (7, 11, 5), (8, 11, 12), (9, 11, 14), (10, 11, 5),
    (8, 12, 5), (9, 12, 5),
]

BUNNY_TAIL_SIDE: list[tuple[int, int, int]] = [
    (1, 8, 5), (2, 8, 5),
    (1, 9, 5), (2, 9, 1), (3, 9, 5),
    (1, 10, 5), (2, 10, 1), (3, 10, 1), (4, 10, 5),
    (2, 11, 5), (3, 11, 5),
]
BUNNY_TAIL_UP: list[tuple[int, int, int]] = [
    (7, 9, 5), (8, 9, 5),
    (6, 10, 5), (7, 10, 1), (8, 10, 1), (9, 10, 5),
    (7, 11, 5), (8, 11, 1), (9, 11, 5),
    (7, 12, 5), (8, 12, 5),
]

SIDE_TAIL_CELLS = [(1, 0), (1, 1), (1, 2), (12, 6), (12, 7), (21, 1), (16, 7), (17, 6)]
UP_TAIL_CELLS = [
    (2, 1), (1, 6), (2, 0), (18, 7),
    (19, 3), (19, 4), (19, 5), (19, 6), (19, 7),
    (12, 3), (12, 4), (12, 5),
]

# Crisp Minish-Cap-styled Frog heads grounded in Capcom B74 #7 dome silhouette
# Palette roles: 5=outline, b=11(mid olive), c=12(bright lime), 9=9(deep emerald),
# 2=2(gold jaw), 4=4(cream jaw highlight), 1=1(white eye), 8=8(pink cheek), 7=7(mouth red)
def _parse_ascii(rows: list[str]) -> list[list[int]]:
    cmap = {".": 0}
    for ch in "123456789abcdef":
        cmap[ch] = int(ch, 16)
    if len(rows) != 16 or any(len(r) != 16 for r in rows):
        raise ValueError("Expected 16x16 ASCII grid")
    return [[cmap[ch] for ch in r] for r in rows]


FROG_HEAD_DOWN = _parse_ascii([
    "................",
    "................",
    "................",
    "....555..555....",
    "...511b55b115...",
    "...5155cc5515...",
    "..5ccbbbbbbcc5..",
    ".5cccccccccccc5.",
    ".5cbbbbbbbbbbc5.",
    ".58bb422224bb85.",
    "..5b22444422b5..",
    "..594225522495..",
    "...5599999955...",
    ".....555555.....",
    "................",
    "................",
])

FROG_HEAD_DOWN_OPEN = _parse_ascii([
    "................",
    "................",
    "................",
    "....555..555....",
    "...511b55b115...",
    "...5155cc5515...",
    "..5ccbbbbbbcc5..",
    ".5cccccccccccc5.",
    ".5cbbbbbbbbbbc5.",
    ".58bb422224bb85.",
    "..5b27788772b5..",
    "..594777777495..",
    "...5599999955...",
    ".....555555.....",
    "................",
    "................",
])

FROG_HEAD_SLEEP = _parse_ascii([
    "................",
    "................",
    "................",
    "................",
    "....555..555....",
    "...5ccb55bcc5...",
    "..555bbccbb555..",
    ".5cccccccccccc5.",
    ".5cbbbbbbbbbbc5.",
    ".58bb422224bb85.",
    "..5b22444422b5..",
    "..594222222495..",
    "...5599999955...",
    ".....555555.....",
    "................",
    "................",
])

# Side head facing RIGHT; snout/mouth edge at x=12..14, y=9..11 aligns with FrogTongue (+12, +8)
FROG_HEAD_SIDE = _parse_ascii([
    "................",
    "................",
    "................",
    "......555.555...",
    ".....5cc55b115..",
    "...55ccc55b515..",
    "..5bcccccccccc5.",
    "..5bbbbbbbbbbb5.",
    "..5bb4bbbbbb85..",
    "..59b22242225...",
    "...592255525....",
    "....5999995.....",
    ".....55555......",
    "................",
    "................",
    "................",
])

# Up head extended cleanly down to y=14 so neck meets Up body R02C1 with 0 gap
FROG_HEAD_UP = _parse_ascii([
    "................",
    "................",
    "................",
    "....555..555....",
    "...5cc5555cc5...",
    "..5bccccccccb5..",
    ".5bbccccccccbb5.",
    ".5bbbbbbbbbbbb5.",
    ".5bbbbbbbbbbbb5.",
    "..59bbbbbbbb95..",
    "..599bbbbbb995..",
    "...5999999995...",
    "....55999955....",
    ".....555555.....",
    "................",
    "................",
])


def decode_4bpp_cells(data: bytes) -> list[list[list[list[int]]]]:
    if len(data) != SHEET_BYTES:
        raise ValueError(f"Expected {SHEET_BYTES} bytes, got {len(data)}")
    cells = [[[[0] * 16 for _ in range(16)] for _ in range(8)] for _ in range(28)]
    for t in range(len(data) // 32):
        r = (t // 16) // 2
        c = (t % 16) // 2
        ty = ((t // 16) % 2) * 8
        tx = (t % 2) * 8
        off = t * 32
        for y in range(8):
            b0, b1 = data[off + y * 2], data[off + y * 2 + 1]
            b2, b3 = data[off + 16 + y * 2], data[off + 16 + y * 2 + 1]
            for x in range(8):
                bit = 7 - x
                cells[r][c][ty + y][tx + x] = (
                    ((b0 >> bit) & 1)
                    | (((b1 >> bit) & 1) << 1)
                    | (((b2 >> bit) & 1) << 2)
                    | (((b3 >> bit) & 1) << 3)
                )
    return cells


def encode_4bpp_cells(cells: list[list[list[list[int]]]]) -> bytes:
    out = bytearray(SHEET_BYTES)
    total_tiles = SHEET_BYTES // 32  # 896 tiles
    for t in range(total_tiles):
        r = (t // 16) // 2
        c = (t % 16) // 2
        ty = ((t // 16) % 2) * 8
        tx = (t % 2) * 8
        off = t * 32
        for y in range(8):
            b0 = b1 = b2 = b3 = 0
            for x in range(8):
                v = cells[r][c][ty + y][tx + x] & 0xF
                bit = 7 - x
                b0 |= (v & 1) << bit
                b1 |= ((v >> 1) & 1) << bit
                b2 |= ((v >> 2) & 1) << bit
                b3 |= ((v >> 3) & 1) << bit
            out[off + y * 2] = b0
            out[off + y * 2 + 1] = b1
            out[off + 16 + y * 2] = b2
            out[off + 16 + y * 2 + 1] = b3
    return bytes(out)


def remap_cell(cell: list[list[int]], lut: dict[int, int]) -> list[list[int]]:
    return [[lut.get(cell[y][x], cell[y][x]) for x in range(16)] for y in range(16)]


def clone_cells(cells: list[list[list[list[int]]]]) -> list[list[list[list[int]]]]:
    return [[[[cells[r][c][y][x] for x in range(16)] for y in range(16)] for c in range(8)] for r in range(28)]


def apply_mc_bodies(
    orig: list[list[list[list[int]]]],
    mc: list[list[list[list[int]]]],
    lut: dict[int, int],
) -> list[list[list[list[int]]]]:
    res = clone_cells(orig)
    for r, c in PURE_BODY_CELLS:
        res[r][c] = remap_cell(mc[r][c], lut)
    for (r, c), pred in COMBO_BODY_PREDICATES.items():
        mc_c = remap_cell(mc[r][c], lut)
        for y in range(16):
            if pred(y):
                res[r][c][y] = mc_c[y][:]
    # Replace ALTTP/Mario Pearlless Bunny bodies (`R25C7`, `R26C0..C6`) cleanly with MC bodies
    res[25][7] = remap_cell(mc[1][4], lut)
    res[26][0] = remap_cell(mc[1][3], lut)
    res[26][2] = remap_cell(mc[2][1], lut)
    res[26][3] = remap_cell(mc[1][6], lut)
    res[26][5] = remap_cell(mc[1][0], lut)
    res[26][6] = remap_cell(mc[1][1], lut)
    return res


class CapDonorSheet:
    """Pixel-exact extractor from Capcom's full Minish Cap Link indexed PNG."""

    def __init__(self, path: Path) -> None:
        im = Image.open(path)
        self.px = im.load()
        self.bg = self.px[0, 0]

    def extract_region(
        self,
        box: tuple[int, int, int, int],
        lut: dict[int, int],
        flip_x: bool = False,
        erase_roles: Callable[[int, int, int, int], bool] | None = None,
    ) -> list[list[int]]:
        x0, y0, x1, y1 = box
        w, h = x1 - x0, y1 - y0
        grid = [[0] * w for _ in range(h)]
        for y in range(h):
            for x in range(w):
                sx = x0 + (w - 1 - x if flip_x else x)
                raw = self.px[sx, y0 + y]
                if raw == self.bg:
                    continue
                if erase_roles is not None and erase_roles(x, y, raw, w):
                    continue
                grid[y][x] = lut.get(raw, 5)
        return grid

    @staticmethod
    def compose_16x16(
        base: list[list[int]] | None = None,
        layers: list[tuple[list[list[int]], int, int]] | None = None,
    ) -> list[list[int]]:
        out = [row[:] for row in base] if base is not None else [[0] * 16 for _ in range(16)]
        for src, dst_x, dst_y in layers or ():
            sh = len(src)
            sw = len(src[0]) if sh else 0
            for sy in range(sh):
                dy = dst_y + sy
                if not (0 <= dy < 16):
                    continue
                for sx in range(sw):
                    dx = dst_x + sx
                    if 0 <= dx < 16 and src[sy][sx] != 0:
                        out[dy][dx] = src[sy][sx]
        return out


def _cap_strip_head(x: int, y: int, raw: int, head_cutoff_y: int) -> bool:
    """Strip Link's human hair/hat/eyes above the collar so Wolf/Bunny heads sit cleanly."""
    if y < head_cutoff_y:
        return True
    if y < head_cutoff_y + 3 and raw in (106, 149, 112, 163, 164, 169, 170, 8, 9):
        return True
    return False


def build_wolf_sheet(
    mc_cells: list[list[list[list[int]]]],
    wolf_orig_cells: list[list[list[list[int]]]],
    cap: CapDonorSheet,
) -> bytes:
    wolf = apply_mc_bodies(wolf_orig_cells, mc_cells, MC_TO_WOLF_LUT)

    # Keep Wolf heads across Pose $21 slots instead of residual bunny ears
    wolf[25][5] = [r[:] for r in wolf_orig_cells[0][1]]
    wolf[26][1] = [r[:] for r in wolf_orig_cells[0][2]]
    wolf[26][4] = [r[:] for r in wolf_orig_cells[0][0]]

    # Restore Wolf bushy grey tail behind MC side/up walk & dash bodies
    for r, col in SIDE_TAIL_CELLS:
        for x, y, val in WOLF_TAIL_SIDE:
            if wolf[r][col][y][x] == 0:
                wolf[r][col][y][x] = val
    for r, col in UP_TAIL_CELLS:
        for x, y, val in WOLF_TAIL_UP:
            wolf[r][col][y][x] = val

    # --- Capcom Mole Mitts Digging Claws ---
    # 1) Down Dig (R22 C0=f0 cocked crouch, C1=f1 plunge claws, C2=f2 follow-through)
    b58_cock = cap.extract_region(
        (235, 2016, 261, 2032),
        CAP_TO_WOLF_MITTS,
        erase_roles=lambda x, y, raw, w: y < 2 and raw in (106, 149, 8, 9),
    )
    wolf[22][0] = cap.compose_16x16(base=None, layers=[(b58_cock, -5, 0)])

    down_torso = remap_cell(mc_cells[14][3], MC_TO_WOLF_LUT)

    b58_dig1 = cap.extract_region(
        (78, 2018, 98, 2036),
        CAP_TO_WOLF_MITTS,
        erase_roles=lambda x, y, raw, w: y < 2 and raw in (106, 149, 8, 9),
    )
    wolf[22][1] = cap.compose_16x16(base=down_torso, layers=[(b58_dig1, -2, -1)])

    b58_dig2 = cap.extract_region(
        (174, 2017, 194, 2036),
        CAP_TO_WOLF_MITTS,
        erase_roles=lambda x, y, raw, w: y < 2 and raw in (106, 149, 8, 9),
    )
    wolf[22][2] = cap.compose_16x16(base=down_torso, layers=[(b58_dig2, -2, -1)])

    # 2) Side Dig (R03C7=f0 cocked claws, R05C5=f1 forward thrust, R02C7=f2 low scoop)
    b59_f0_body = cap.extract_region((48, 2117, 67, 2128), CAP_TO_WOLF_MITTS, flip_x=True)
    b59_f0_claw = cap.extract_region(
        (48, 2106, 60, 2117),
        CAP_TO_WOLF_MITTS,
        flip_x=True,
        erase_roles=lambda x, y, raw, w: raw in (163, 164, 169, 170, 106, 149, 8, 9) and x < 5,
    )
    wolf[3][7] = cap.compose_16x16(
        base=None,
        layers=[(b59_f0_body, -1, 4), (b59_f0_claw, 5, 2)],
    )

    b59_f1_body = cap.extract_region((72, 2120, 97, 2128), CAP_TO_WOLF_MITTS, flip_x=True)
    b59_f1_claw = cap.extract_region(
        (72, 2112, 84, 2120),
        CAP_TO_WOLF_MITTS,
        flip_x=True,
        erase_roles=lambda x, y, raw, w: (x < 3 and raw in (163, 164, 169, 170, 106, 149, 8, 9)) or raw == 170,
    )
    wolf[5][5] = cap.compose_16x16(
        base=None,
        layers=[(b59_f1_body, -4, 7), (b59_f1_claw, 4, 4)],
    )

    # f2: B59#8 (272,2111,293,2136 flip_x=True) low sweeping ground claw (cleanly framed!)
    b59_f2_body = cap.extract_region((272, 2124, 293, 2136), CAP_TO_WOLF_MITTS, flip_x=True)
    b59_f2_claw = cap.extract_region(
        (272, 2123, 285, 2136),
        CAP_TO_WOLF_MITTS,
        flip_x=True,
        erase_roles=lambda x, y, raw, w: raw in (163, 164, 169, 170, 106, 149) and y < 2,
    )
    wolf[2][7] = cap.compose_16x16(
        base=None,
        layers=[(b59_f2_body, -3, 3), (b59_f2_claw, 3, 2)],
    )
    for dig_cell in (wolf[3][7], wolf[5][5], wolf[2][7]):
        for x, y, val in WOLF_TAIL_SIDE:
            if dig_cell[y][x] == 0:
                dig_cell[y][x] = val

    # 3) Up Dig (R22 C3=f0 wide out, R22 C4=f1 high up dig, R22 C5=f2 follow-through)
    # Place twin Mole Mitts claws cleanly at left/right outer shoulders so torso back stays crisp!
    up_torso = remap_cell(mc_cells[2][1], MC_TO_WOLF_LUT)
    for x, y, val in WOLF_TAIL_UP:
        up_torso[y][x] = val
    b60_wide_l = cap.extract_region(
        (80, 2152, 89, 2167),
        CAP_TO_WOLF_MITTS,
        erase_roles=lambda x, y, raw, w: raw in (163, 164, 169, 170),
    )
    b60_wide_r = cap.extract_region(
        (105, 2155, 114, 2170),
        CAP_TO_WOLF_MITTS,
        erase_roles=lambda x, y, raw, w: raw in (163, 164, 169, 170),
    )
    b60_up_l = cap.extract_region(
        (120, 2152, 128, 2163),
        CAP_TO_WOLF_MITTS,
        erase_roles=lambda x, y, raw, w: raw in (163, 164, 169, 170),
    )
    b60_up_r = cap.extract_region(
        (137, 2161, 146, 2173),
        CAP_TO_WOLF_MITTS,
        erase_roles=lambda x, y, raw, w: x == 0 and raw in (163, 164, 169, 170),
    )
    b60_swp_r = cap.extract_region(
        (325, 2147, 336, 2162),
        CAP_TO_WOLF_MITTS,
        erase_roles=lambda x, y, raw, w: x < 2 and raw in (163, 164, 169, 170),
    )
    wolf[22][3] = cap.compose_16x16(base=up_torso, layers=[(b60_wide_l, -2, 2), (b60_wide_r, 9, 2)])
    wolf[22][4] = cap.compose_16x16(base=up_torso, layers=[(b60_up_l, -1, 0), (b60_up_r, 8, 1)])
    wolf[22][5] = cap.compose_16x16(base=up_torso, layers=[(b60_up_l, 0, 3), (b60_swp_r, 7, 0)])
    wolf[22][6] = remap_cell(mc_cells[22][6], MC_TO_WOLF_LUT)
    wolf[22][7] = remap_cell(mc_cells[22][7], MC_TO_WOLF_LUT)

    # 4) Wolf Pounce (Pose $1C f2: R15C4 Down, R15C5 Up, R15C6 Side) -> clean swipe claws!
    b58_swp_body = cap.extract_region(
        (16, 2067, 40, 2083),
        CAP_TO_WOLF_MITTS,
        erase_roles=lambda x, y, raw, w: (y < 3 and raw in (106, 149, 8, 9))
        or (x > 13 and y < 5 and raw in (8, 9, 14, 15, 7, 150, 149)),
    )
    wolf[15][4] = cap.compose_16x16(base=None, layers=[(b58_swp_body, -2, 0)])
    wolf[15][5] = wolf[22][4]
    b59_swp_body = cap.extract_region((272, 2124, 293, 2136), CAP_TO_WOLF_MITTS, flip_x=True)
    b59_swp_claw = cap.extract_region(
        (272, 2123, 285, 2136),
        CAP_TO_WOLF_MITTS,
        flip_x=True,
        erase_roles=lambda x, y, raw, w: raw in (163, 164, 169, 170, 106, 149) and y < 2,
    )
    wolf[15][6] = cap.compose_16x16(base=None, layers=[(b59_swp_body, -3, 3), (b59_swp_claw, 3, 2)])
    for x, y, val in WOLF_TAIL_SIDE:
        if wolf[15][6][y][x] == 0:
            wolf[15][6][y][x] = val

    return encode_4bpp_cells(wolf)


def build_bunny_sheet(
    mc_cells: list[list[list[list[int]]]],
    bunny_orig_cells: list[list[list[list[int]]]],
    cap: CapDonorSheet,
) -> bytes:
    bunny = apply_mc_bodies(bunny_orig_cells, mc_cells, MC_TO_BUNNY_LUT)

    # Restore Bunny Link's signature fluffy white cotton tail on MC side/up walk & dash cells
    for r, col in SIDE_TAIL_CELLS:
        for x, y, val in BUNNY_TAIL_SIDE:
            if bunny[r][col][y][x] == 0:
                bunny[r][col][y][x] = val
    for r, col in UP_TAIL_CELLS:
        for x, y, val in BUNNY_TAIL_UP:
            bunny[r][col][y][x] = val

    # Pixel-convert Capcom MC Roll/Jump torso+legs cleanly (base=None to avoid limb ghosting)
    # B94#0 (12,3238,32,3265): y=14..26 is splayed crouch/jump body+legs (no head/hair)
    b94_down_leap = cap.extract_region((14, 3251, 30, 3265), CAP_TO_BUNNY_ROLL)
    bunny[15][4] = cap.compose_16x16(base=None, layers=[(b94_down_leap, 0, 2)])

    # B94#11 (408,3242,425,3263): y=10..21 is compact up-tucked roll/jump body+legs
    b94_up_leap = cap.extract_region(
        (408, 3251, 425, 3263),
        CAP_TO_BUNNY_ROLL,
        erase_roles=lambda x, y, raw, w: y < 2 and raw in (163, 164, 169, 170),
    )
    bunny[15][5] = cap.compose_16x16(base=None, layers=[(b94_up_leap, -1, 4)])
    for x, y, val in BUNNY_TAIL_UP:
        bunny[15][5][y][x] = val

    # B94#4 (164,3241,184,3263) compact side leap torso+legs (y=10..21) cleanly framed
    b94_side_leap = cap.extract_region(
        (164, 3251, 184, 3263),
        CAP_TO_BUNNY_ROLL,
        flip_x=True,
        erase_roles=lambda x, y, raw, w: y < 2 and raw in (106, 149, 8, 9),
    )
    bunny[15][6] = cap.compose_16x16(base=None, layers=[(b94_side_leap, -2, 3)])
    for x, y, val in BUNNY_TAIL_SIDE:
        if bunny[15][6][y][x] == 0:
            bunny[15][6][y][x] = val

    return encode_4bpp_cells(bunny)


def build_frog_sheet(
    mc_cells: list[list[list[list[int]]]],
    frog_orig_cells: list[list[list[list[int]]]],
) -> bytes:
    frog = apply_mc_bodies(frog_orig_cells, mc_cells, MC_TO_FROG_LUT)

    # Upgrade all Frog head cells to crisp Minish-Cap-styled Frog heads (derived from B74 #7 dome proportions)
    head_map: dict[tuple[int, int], list[list[int]]] = {
        (0, 0): FROG_HEAD_SIDE,
        (0, 1): FROG_HEAD_DOWN,
        (0, 2): FROG_HEAD_UP,
        (0, 3): FROG_HEAD_DOWN_OPEN,
        (0, 4): FROG_HEAD_DOWN,
        (0, 5): FROG_HEAD_SLEEP,
        (0, 6): FROG_HEAD_SLEEP,
        (0, 7): FROG_HEAD_DOWN_OPEN,
        (1, 7): FROG_HEAD_SIDE,
        (4, 2): FROG_HEAD_SIDE,
        (4, 3): FROG_HEAD_DOWN,
        (4, 4): FROG_HEAD_UP,
        (4, 7): FROG_HEAD_DOWN,
        (6, 5): FROG_HEAD_SIDE,
        (6, 6): FROG_HEAD_DOWN,
        (7, 7): FROG_HEAD_DOWN,
        (8, 3): FROG_HEAD_UP,
        (8, 4): FROG_HEAD_DOWN,
        (8, 7): FROG_HEAD_SIDE,
        (9, 0): FROG_HEAD_DOWN,
        (9, 1): FROG_HEAD_SIDE,
        (9, 7): FROG_HEAD_DOWN_OPEN,
        (10, 0): FROG_HEAD_UP,
        (10, 1): FROG_HEAD_UP,
        (10, 3): FROG_HEAD_SIDE,
        (10, 4): FROG_HEAD_SIDE,
        (11, 1): FROG_HEAD_DOWN,
        (11, 5): FROG_HEAD_DOWN,
        (11, 6): FROG_HEAD_SIDE,
        (11, 7): FROG_HEAD_SIDE,
        (20, 0): FROG_HEAD_DOWN,
        (20, 1): FROG_HEAD_SIDE,
        (20, 2): FROG_HEAD_UP,
        (23, 1): FROG_HEAD_UP,
        (25, 0): FROG_HEAD_UP,
        (25, 2): FROG_HEAD_DOWN_OPEN,
        (25, 3): FROG_HEAD_SIDE,
        (25, 5): FROG_HEAD_DOWN,
        (26, 1): FROG_HEAD_UP,
        (26, 4): FROG_HEAD_SIDE,
    }
    for (r, c), head in head_map.items():
        frog[r][c] = [row[:] for row in head]

    # Combo head tops on R05 C0..C4
    for c, head in [
        (0, FROG_HEAD_SIDE),
        (1, FROG_HEAD_UP),
        (2, FROG_HEAD_DOWN),
        (3, FROG_HEAD_SIDE),
        (4, FROG_HEAD_UP),
    ]:
        for y in range(13):
            frog[5][c][y] = head[y][:]

    # Falling tilted Frog sprite on R04 C5/C6 cleanly derived from FROG_HEAD_DOWN
    frog[4][5] = [row[:] for row in FROG_HEAD_DOWN]
    frog[4][6] = [[FROG_HEAD_DOWN[y][x] if y < 12 else 0 for x in range(16)] for y in range(16)]

    # Tall Prayer / Bow combo halves (R17 C1, C2 and R18 C1, C2)
    for y in range(13):
        frog[17][1][y] = FROG_HEAD_DOWN[y][:]
    for y in range(11):
        frog[17][2][y] = FROG_HEAD_SIDE[y + 2][:] if y + 2 < 16 else [0] * 16
    for y in range(8, 16):
        frog[18][1][y] = FROG_HEAD_DOWN[y - 5][:]
        frog[18][2][y] = FROG_HEAD_SIDE[y - 5][:]

    # Switch-pull head top on R24 C6 bottom half
    for y in range(8, 16):
        frog[24][6][y] = FROG_HEAD_UP[y - 5][:]

    return encode_4bpp_cells(frog)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mc-sheet", type=Path, default=DEFAULT_MC_SHEET)
    parser.add_argument("--mc-full-png", type=Path, default=DEFAULT_MC_FULL_PNG)
    parser.add_argument("--wolf-out", type=Path, default=DEFAULT_WOLF_OUT)
    parser.add_argument("--bunny-out", type=Path, default=DEFAULT_BUNNY_OUT)
    parser.add_argument("--frog-out", type=Path, default=DEFAULT_FROG_OUT)
    parser.add_argument("--wolf-src", type=Path, default=DEFAULT_WOLF_OUT)
    parser.add_argument("--bunny-src", type=Path, default=DEFAULT_BUNNY_OUT)
    parser.add_argument(
        "--frog-src",
        type=Path,
        default=REPO_ROOT / "Core/Generated/extra_masks/02_frog.4bpp",
    )
    args = parser.parse_args(argv)

    mc_cells = decode_4bpp_cells(args.mc_sheet.read_bytes())
    wolf_orig = decode_4bpp_cells(args.wolf_src.read_bytes())
    bunny_orig = decode_4bpp_cells(args.bunny_src.read_bytes())
    frog_orig = decode_4bpp_cells(args.frog_src.read_bytes())
    cap = CapDonorSheet(args.mc_full_png)

    wolf_bytes = build_wolf_sheet(mc_cells, wolf_orig, cap)
    bunny_bytes = build_bunny_sheet(mc_cells, bunny_orig, cap)
    frog_bytes = build_frog_sheet(mc_cells, frog_orig)

    args.wolf_out.parent.mkdir(parents=True, exist_ok=True)
    args.bunny_out.parent.mkdir(parents=True, exist_ok=True)
    args.frog_out.parent.mkdir(parents=True, exist_ok=True)

    args.wolf_out.write_bytes(wolf_bytes)
    args.bunny_out.write_bytes(bunny_bytes)
    args.frog_out.write_bytes(frog_bytes)
    print(f"[+] Wrote {args.wolf_out} ({len(wolf_bytes)} B)")
    print(f"[+] Wrote {args.bunny_out} ({len(bunny_bytes)} B)")
    print(f"[+] Wrote {args.frog_out} ({len(frog_bytes)} B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
