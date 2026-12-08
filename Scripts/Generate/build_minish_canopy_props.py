#!/usr/bin/env python3
"""Pack the Minish Canopy House ($014D) large-object giant props into Slot 5 + Slot 6 3bpp BG sheets.

Follows Scripts/Generate/build_d1_giant_props.py conventions:
  - Shades strictly onto Room $014D's native Dungeon Palette 0x05 LO rows (0 CGRAM writes):
      * Row 2 LO: warm oak/chestnut wood browns -> creams (table, floor planks, barrel wall, rafter beam)
      * Row 3 LO: slate/silver grays + crimson/amber accents (book stack, spool table, thimble pot)
      * Row 4 LO: warm shadow + porcelain sky-blue/white (giant teacup)
  - Slot 5 ($6E -> chars $140..$17F, 64 tiles): structural giant props
      * minish.giant_table        ($021, 10x6, BG2_UNDERLAY, solid legs + walkable center)
      * minish.giant_barrel_wall  ($025, 8x6, solid)
      * minish.giant_floor_planks ($027, 8x4, walkable)
      * minish.giant_rafter_beam  ($028, 12x4, BG2_UNDERLAY, no collision)
  - Slot 6 ($6F -> chars $180..$1BF, 64 tiles): hero Minish furniture props
      * minish.giant_book_stack   ($022, 8x6, OrientedVariants 0/1, solid sides + walkable top)
      * minish.giant_teacup       ($023, 6x6, solid)
      * minish.giant_spool_table  ($024, 6x6, solid)
      * minish.giant_thimble_pot  ($026, 4x4, solid)
  - Outputs:
      * Data/graphics/minish_canopy_props/src/*.png (editable RGBA pixel studies)
      * Data/graphics/minish_canopy_props/sheet_slot{5,6}.{txt,bin}
      * Data/graphics/minish_canopy_props/layout.json
      * Dungeons/Data/kits/minish_canopy_house.kit.json
      * Dungeons/Objects/Data/minish_giant_*.{bin,grid.bin}

Nothing here touches a ROM.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Scripts/Generate"))
import sheet_codec  # noqa: E402

OUT = REPO / "Data/graphics/minish_canopy_props"
SRC = OUT / "src"
KIT_JSON = REPO / "Dungeons/Data/kits/minish_canopy_house.kit.json"
OBJ_DIR = REPO / "Dungeons/Objects/Data"

# Exact Dungeon Palette 0x05 LO rows (colors 1..7) from base ROM (0 CGRAM writes)
PAL05_ROWS: dict[int, list[int]] = {
    2: [0x14A7, 0x214F, 0x21B3, 0x3215, 0x3EBA, 0x56F8, 0x6B7C],  # rich oak wood -> cream
    3: [0x18C6, 0x2D6B, 0x5294, 0x77BD, 0x252F, 0x1ABA, 0x29F5],  # silver/slate (1-4) + crimson/amber/gold (5-7)
    4: [0x14A7, 0x214F, 0x21B3, 0x3258, 0x64C8, 0x7DAF, 0x7FFF],  # wood shadow + porcelain blue (5-6) + white (7)
}


def _c555(word: int) -> tuple[int, int, int]:
    return ((word & 31) << 3, ((word >> 5) & 31) << 3, ((word >> 10) & 31) << 3)


def _save_indexed_png(path: Path, grid: list[list[int]], words: list[int]) -> None:
    h, w = len(grid), len(grid[0])
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = im.load()
    cols = [(0, 0, 0, 0)] + [(*_c555(c), 255) for c in words]
    for y in range(h):
        for x in range(w):
            v = grid[y][x]
            if v:
                px[x, y] = cols[v]
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, format="PNG", optimize=False)


# ---------------------------------------------------------------------------
# Crisp Minish Cap-style giant prop pixel studies (strictly 1..7 palette idx)
# ---------------------------------------------------------------------------

def _draw_giant_floor_planks() -> list[list[int]]:
    """8x4 Tile8s (64x32 px), Row 2 warm oak floorboards with bevels & nail heads."""
    w, h = 64, 32
    g = [[0] * w for _ in range(h)]
    # 2 giant horizontal planks (16 px tall each), staggered vertical seam
    for py in range(h):
        plank_idx = py // 16
        ly = py % 16
        seam_x = 32 if plank_idx == 0 else 0
        for px in range(w):
            # Horizontal plank bevels
            if ly == 0:
                v = 1  # dark groove
            elif ly == 1:
                v = 6  # bright top bevel
            elif ly == 2:
                v = 5
            elif ly == 14:
                v = 3  # bottom shadow bevel
            elif ly == 15:
                v = 2
            else:
                # Subtle horizontal wood grain waves
                v = 4
                if (ly in (5, 10)) and ((px // 8 + plank_idx) % 2 == 0):
                    v = 5
                elif (ly in (7, 12)) and ((px // 8 + plank_idx) % 2 == 1):
                    v = 3
            # Vertical plank seam + giant iron nail heads on either side
            dx = (px - seam_x) % 64
            if dx == 0:
                v = 1
            elif dx == 1 and ly > 0:
                v = 5
            elif dx == 63 and ly > 0:
                v = 2
            # Oversized 3x3 nail heads near seam (top & bottom of plank)
            for nx in (3, 60):
                for ny in (4, 11):
                    if abs(dx - nx) <= 1 and abs(ly - ny) <= 1:
                        if dx == nx - 1 and ly == ny - 1:
                            v = 7  # metallic glint
                        elif dx == nx and ly == ny:
                            v = 2
                        else:
                            v = 1
            g[py][px] = v
    return g


def _draw_giant_table() -> list[list[int]]:
    """10x6 Tile8s (80x48 px), Row 2 chestnut wood giant table (BG2_UNDERLAY).
    Rows 0..3 (y=0..31): massive beveled tabletop + apron.
    Rows 4..5 (y=32..47): two chunky turned wooden legs at x=4..15 and x=64..75,
    open transparent center (x=16..63) so Link walks underneath!"""
    w, h = 80, 48
    g = [[0] * w for _ in range(h)]
    # Tabletop (y=0..23)
    for y in range(24):
        for x in range(w):
            # Rounded outer corners
            if (y == 0 or y == 23) and (x < 2 or x >= w - 2):
                continue
            if y == 0 or y == 23 or x == 0 or x == w - 1:
                v = 1
            elif y == 1 or y == 2:
                v = 7 if (y == 1 and 2 <= x < w - 2) else 6
            elif y >= 18:
                # Thick beveled front edge of giant tabletop
                if y == 18:
                    v = 2
                elif y == 19:
                    v = 5
                elif y in (20, 21):
                    v = 4
                else:
                    v = 2
            else:
                # Tabletop planks (3 horizontal giant boards)
                v = 5
                if y in (7, 13):
                    v = 3
                elif y in (8, 14):
                    v = 6
                elif x < 4 or x >= w - 4:
                    v = 4
            g[y][x] = v
    # Apron trim under tabletop (y=24..31, inset 4px)
    for y in range(24, 32):
        for x in range(4, w - 4):
            if x == 4 or x == w - 5 or y == 31:
                v = 1
            elif y == 24:
                v = 2  # cast shadow under lip
            elif y == 25:
                v = 3
            elif y == 30:
                v = 2
            else:
                v = 4 if (x % 8 != 0) else 3
            g[y][x] = v
    # Two chunky turned legs (y=32..47): left x=4..15, right x=64..75 (symmetric)
    for leg_x0 in (4, w - 16):
        for y in range(32, 48):
            for lx in range(12):
                x = leg_x0 + lx
                # Turned waist indentation at y=38..41
                inset = 1 if 38 <= y <= 41 else 0
                if lx < inset or lx >= 12 - inset:
                    continue
                if lx == inset or lx == 11 - inset or y == 47:
                    v = 1
                elif y == 32 or y == 33:
                    v = 2  # shadow under apron
                elif lx <= inset + 2:
                    v = 6 if y < 44 else 5  # left highlight
                elif lx <= inset + 5:
                    v = 4
                elif lx <= inset + 7:
                    v = 3
                else:
                    v = 2
                g[y][x] = v
    return g


def _draw_giant_barrel_wall() -> list[list[int]]:
    """8x6 Tile8s (64x48 px), Row 2 curved giant barrel stave wall with iron hoops."""
    w, h = 64, 48
    g = [[0] * w for _ in range(h)]
    for y in range(h):
        inset = 2 if (y < 2 or y >= h - 2) else (1 if (y < 4 or y >= h - 4) else 0)
        for x in range(inset, w - inset):
            if y == 0 or y == h - 1 or x == inset or x == w - 1 - inset:
                v = 1
            elif (8 <= y <= 15) or (32 <= y <= 39):
                # Giant dark iron barrel hoops (aligned to 8px tile rows for clean reuse!)
                hy = y % 8
                if hy in (0, 7):
                    v = 1
                elif hy == 1:
                    v = 6
                elif hy in (2, 3):
                    v = 4
                elif hy in (4, 5):
                    v = 3
                else:
                    v = 2
                if hy == 3 and (x % 8 == 4):
                    v = 7  # rivet glint
            else:
                # 8px vertical staves: outer cols (0, 7) darker, inner cols (1..6) repeat cleanly
                col = x // 8
                sx = x % 8
                is_edge = (col in (0, 7))
                if sx == 0:
                    v = 1
                elif sx == 1:
                    v = 4 if is_edge else 6
                elif sx == 7:
                    v = 2
                else:
                    v = 3 if is_edge else (5 if sx in (2, 3) else 4)
            g[y][x] = v
    return g


def _draw_giant_rafter_beam() -> list[list[int]]:
    """12x4 Tile8s (96x32 px), Row 2 massive overhead timber rafter beam (BG2_UNDERLAY)."""
    w, h = 96, 32
    g = [[0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            # Bracketed ends (x<8 or x>=88) extend full height; center beam is y=4..27
            is_bracket = (x < 8 or x >= w - 8)
            if not is_bracket and (y < 4 or y >= 28):
                continue
            if y == 0 or y == h - 1 or x == 0 or x == w - 1:
                v = 1
            elif not is_bracket and (y == 4 or y == 27):
                v = 1
            elif is_bracket:
                bx = x if x < 8 else (w - 1 - x)
                if bx == 7:
                    v = 1
                elif bx in (1, 2):
                    v = 6
                elif y in (6, 25) and bx == 4:
                    v = 7  # iron bolt head
                else:
                    v = 3 if y > 20 else 4
            else:
                # Massive horizontal timber with upper highlight, grain, and lower bevel
                if y == 5:
                    v = 7
                elif y in (6, 7):
                    v = 6
                elif y >= 23:
                    v = 2 if y >= 25 else 3
                elif y in (12, 18) and ((x // 16) % 2 == 0):
                    v = 3
                else:
                    v = 4 if y > 16 else 5
            g[y][x] = v
    return g


def _draw_giant_book_stack() -> list[list[int]]:
    """8x6 Tile8s (64x48 px), Row 3 giant stacked leather tomes (crimson/gold + cream pages)."""
    w, h = 64, 48
    g = [[0] * w for _ in range(h)]
    # Bottom giant tome (y=24..47, x=0..63): crimson leather cover + ribbed cream pages
    for y in range(24, 48):
        for x in range(w):
            if y == 24 or y == 47 or x == 0 or x == w - 1:
                v = 1
            elif y <= 27 or y >= 44:
                v = 6 if (y in (25, 45)) else 5
                if (x < 8 or x >= w - 8) and y in (26, 45):
                    v = 7  # gold corner clasps
            elif x < 8:
                v = 7 if (y in (31, 32, 39, 40)) else (6 if x in (2, 3) else 5)
            else:
                v = 4 if (y % 2 == 0) else 3
                if x == 8 or x == w - 2:
                    v = 2
            g[y][x] = v
    # Top giant tome (y=0..23, x=8..55): slate leather cover + right crimson/gold spine
    for y in range(0, 24):
        for x in range(8, w - 8):
            if y == 0 or y == 23 or x == 8 or x == w - 9:
                v = 1
            elif y <= 3 or y >= 20:
                v = 3 if y in (1, 21) else 2
                if y == 2 and (16 <= x < w - 16):
                    v = 7  # gold trim bar on top cover
            elif x >= w - 16:
                v = 7 if (y in (8, 9, 15, 16)) else (6 if x in (w - 12, w - 11) else 5)
            else:
                v = 4 if (y % 2 == 0) else 3
                if x == 9 or x == w - 17:
                    v = 2
            g[y][x] = v
    return g


def _draw_giant_teacup() -> list[list[int]]:
    """6x6 Tile8s (48x48 px), Row 4 glazed blue-and-white Minish Cap giant teacup."""
    w, h = 48, 48
    g = [[0] * w for _ in range(h)]
    # Symmetric cup body centered at x=19.5 (cols 0..4, x=2..37) + handle in col 5 (x=38..47)
    cx = 19.5
    for y in range(h):
        for x in range(w):
            # Elliptical top rim (y=0..15, rows 0..1)
            dx_rim = (x - cx) / 17.5
            dy_rim = (y - 7.5) / 6.0
            r_rim = dx_rim * dx_rim + dy_rim * dy_rim
            if y < 14 and r_rim <= 1.0:
                if r_rim > 0.78:
                    v = 1 if r_rim > 0.90 else 7
                else:
                    v = 2 if y < 7 else (3 if y < 10 else 4)
                g[y][x] = v
                continue
            # Cup wall (y=8..39): clean symmetric porcelain cylinder + blue decorative band (y=16..23)
            if 8 <= y <= 39:
                half_w = 17.5 if y < 28 else (17.5 - (y - 28) * 0.45)
                dx = abs(x - cx)
                if dx <= half_w:
                    if dx >= half_w - 1.2 or y == 39:
                        v = 1
                    elif 16 <= y <= 23:
                        # Porcelain blue motif band aligned to row 2 (y=16..23)
                        if y in (16, 23):
                            v = 5
                        else:
                            v = 6 if ((x % 4) != 0) else 7
                    else:
                        # Symmetric white porcelain highlight + soft blue edge shade
                        v = 7 if dx < 10.0 else (6 if dx < 14.5 else 5)
                    g[y][x] = v
            # Saucer base (y=40..47, row 5)
            if 40 <= y <= 47:
                dx_s = (x - cx) / 18.5
                dy_s = (y - 43.5) / 3.5
                rs = dx_s * dx_s + dy_s * dy_s
                if rs <= 1.0 and g[y][x] == 0:
                    g[y][x] = 1 if rs > 0.74 else (7 if y < 44 else 5)
            # C-shaped handle on right (x=37..47, y=16..31, rows 2..3 col 5)
            if 37 <= x <= 47 and 16 <= y <= 31:
                dhx = (x - 37.5) / 8.5
                dhy = (y - 23.5) / 7.5
                rh = dhx * dhx + dhy * dhy
                if 0.30 <= rh <= 1.0 and g[y][x] == 0:
                    if rh > 0.78 or rh < 0.45:
                        g[y][x] = 1
                    else:
                        g[y][x] = 7 if y < 24 else 5
    return g


def _draw_giant_spool_table() -> list[list[int]]:
    """6x6 Tile8s (48x48 px), Row 3 Minish Cap giant thread spool + 4-hole button tabletop."""
    w, h = 48, 48
    g = [[0] * w for _ in range(h)]
    cx = 23.5
    # Giant button tabletop (y=0..15, rows 0..1, symmetric L/R)
    for y in range(16):
        for x in range(w):
            dx = (x - cx) / 22.5
            dy = (y - 7.5) / 7.0
            r = dx * dx + dy * dy
            if r <= 1.0:
                if r > 0.86:
                    v = 1
                elif r > 0.68:
                    v = 4 if y < 9 else 2
                else:
                    v = 3 if y < 8 else 2
                    for hx, hy in ((18, 6), (29, 6), (18, 10), (29, 10)):
                        if (x - hx) ** 2 + (y - hy) ** 2 <= 3:
                            v = 1
                g[y][x] = v
    # Thread-wrapped spool cylinder (y=16..39, rows 2..4, x=8..39, symmetric & 8px periodic!)
    for y in range(16, 40):
        for x in range(8, 40):
            if x == 8 or x == 39:
                v = 1
            else:
                rib = y % 4
                dx = abs(x - cx)
                if rib == 0:
                    v = 5
                elif dx < 8.0:
                    v = 7 if rib == 1 else 6
                elif dx < 12.0:
                    v = 6
                else:
                    v = 5
            g[y][x] = v
    # Bottom spool flange (y=40..47, row 5, symmetric L/R)
    for y in range(40, 48):
        for x in range(4, 44):
            dx = (x - cx) / 19.5
            dy = (y - 43.5) / 3.8
            r = dx * dx + dy * dy
            if r <= 1.0:
                v = 1 if r > 0.78 else (4 if y <= 43 else 2)
                g[y][x] = v
    return g


def _draw_giant_thimble_pot() -> list[list[int]]:
    """4x4 Tile8s (32x32 px), Row 3 metallic dimpled giant thimble pot (symmetric L/R)."""
    w, h = 32, 32
    g = [[0] * w for _ in range(h)]
    cx = 15.5
    for y in range(1, 31):
        if y < 8:
            half_w = 11.5 * ((1.0 - ((8 - y) / 7.5) ** 2) ** 0.5)
        elif y < 24:
            half_w = 11.5
        else:
            half_w = 14.5 if y < 29 else 13.5
        for x in range(w):
            dx = abs(x - cx)
            if dx <= half_w:
                if dx >= half_w - 1.1 or y == 1 or y == 30:
                    v = 1
                elif y >= 24:
                    v = 4 if y in (24, 25) else (3 if y < 28 else 2)
                else:
                    # Symmetric metallic sheen + 4px dimple grid
                    v = 4 if dx < 5.0 else (3 if dx < 9.0 else 2)
                    if y >= 5 and (y % 4 == 2) and (int(dx) % 4 == 2):
                        v = 1
                g[y][x] = v
    return g


# Prop definitions: (name, slot, char_base, pal_row, generator_fn, collision_fn)
def _col_solid(tx: int, ty: int, w: int, h: int, nonempty: bool) -> int:
    return 0x01 if nonempty else 0xFF


def _col_walkable(tx: int, ty: int, w: int, h: int, nonempty: bool) -> int:
    return 0x00 if nonempty else 0xFF


def _col_table(tx: int, ty: int, w: int, h: int, nonempty: bool) -> int:
    # Only the 2 bottom corner legs (rows 4..5, cols 0..1 and 8..9) are solid;
    # everything under/around the tabletop is walkable ($00) so Link walks underneath!
    if ty >= 4 and (tx <= 1 or tx >= w - 2):
        return 0x01
    return 0x00 if nonempty else 0xFF


def _col_book_stack(tx: int, ty: int, w: int, h: int, nonempty: bool) -> int:
    if not nonempty:
        return 0xFF
    return 0x00 if ty == 0 else 0x01


SLOT_SPECS = [
    (5, 0x23, 0x140, [
        ("giant_table",        2, _draw_giant_table,        _col_table),
        ("giant_barrel_wall",  2, _draw_giant_barrel_wall,  _col_solid),
        ("giant_floor_planks", 2, _draw_giant_floor_planks, _col_walkable),
        ("giant_rafter_beam",  2, _draw_giant_rafter_beam,  None),  # no collision
    ]),
    (6, 0x1C, 0x180, [
        ("giant_book_stack",   3, _draw_giant_book_stack,   _col_book_stack),
        ("giant_teacup",       4, _draw_giant_teacup,       _col_solid),
        ("giant_spool_table",  3, _draw_giant_spool_table,  _col_solid),
        ("giant_thimble_pot",  3, _draw_giant_thimble_pot,  _col_solid),
    ]),
]


def _hflip(t: tuple[int, ...]) -> tuple[int, ...]:
    return tuple(t[y * 8 + (7 - x)] for y in range(8) for x in range(8))


def _vflip(t: tuple[int, ...]) -> tuple[int, ...]:
    return tuple(t[(7 - y) * 8 + x] for y in range(8) for x in range(8))


def _obj_bin(cells: list[list[dict | None]], char_base: int, row: int, *, mirror_x: bool = False) -> bytes:
    out = bytearray()
    for r in cells:
        row_cells = list(reversed(r)) if mirror_x else r
        out += (0x8000 | len(row_cells)).to_bytes(2, "little")
        for c in row_cells:
            if c is None:
                w = 0
            else:
                hf = (1 - c["hflip"]) if mirror_x else c["hflip"]
                vf = c.get("vflip", 0)
                w = (vf << 15) | (hf << 14) | (row << 10) | (char_base + c["tile"])
            out += w.to_bytes(2, "little")
    return bytes(out + b"\0\0")


def _grid_bin(cells: list[list[dict | None]], col_fn) -> bytes:
    h, w = len(cells), len(cells[0])
    out = bytearray([w, h])
    for ty, r in enumerate(cells):
        for tx, c in enumerate(r):
            out.append(col_fn(tx, ty, w, h, c is not None))
    return bytes(out)


def _index_map(words: list[int]) -> dict[tuple[int, int, int], int]:
    out: dict[tuple[int, int, int], int] = {}
    for i, w in enumerate(words, start=1):
        out.setdefault((w & 31, (w >> 5) & 31, (w >> 10) & 31), i)
    return out


def _tiles_from_png(name: str, path: Path, words: list[int]) -> tuple[int, int, list[list[tuple[int, ...]]]]:
    im = Image.open(path).convert("RGBA")
    w, h = im.size
    cmap = _index_map(words)
    px = im.load()
    grid = [[0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a == 0:
                continue
            key = (r >> 3, g >> 3, b >> 3)
            if a != 255 or key not in cmap:
                raise SystemExit(f"{name}: pixel ({x},{y}) {r:02x}{g:02x}{b:02x}/{a} not in palette")
            grid[y][x] = cmap[key]
    cells = [[tuple(grid[ty * 8 + y][tx * 8 + x] for y in range(8) for x in range(8))
              for tx in range(w // 8)] for ty in range(h // 8)]
    return w, h, cells


def generate_src_pngs() -> None:
    for _slot, _remap, _base, props in SLOT_SPECS:
        for name, row, draw_fn, _col_fn in props:
            grid = draw_fn()
            _save_indexed_png(SRC / f"{name}.png", grid, PAL05_ROWS[row])


def build() -> dict[Path, bytes]:
    outputs: dict[Path, bytes] = {}
    layout: dict = {"schema_version": 2, "room": "14D", "palette": "0x05", "slots": []}
    room_sheets = []

    for slot, remap_from, char_base, props in SLOT_SPECS:
        sheet_tiles: dict[int, tuple[int, ...]] = {}
        seen: dict[tuple[int, ...], tuple[int, int, int]] = {}
        tile_row: dict[int, int] = {}
        next_idx = 0
        slot_props = []

        for name, row, _draw_fn, col_fn in props:
            src_path = SRC / f"{name}.png"
            w, h, cells = _tiles_from_png(name, src_path, PAL05_ROWS[row])
            rows_out = []
            for cell_row in cells:
                out_row = []
                for t in cell_row:
                    if not any(t):
                        out_row.append(None)
                        continue
                    if t in seen:
                        idx, hf, vf = seen[t]
                        out_row.append({"tile": idx, "hflip": hf, "vflip": vf})
                        continue
                    if next_idx >= 64:
                        raise SystemExit(f"Slot {slot}: exceeded 64 tiles while packing {name}")
                    idx = next_idx
                    next_idx += 1
                    sheet_tiles[idx] = t
                    tile_row[idx] = row
                    seen[t] = (idx, 0, 0)
                    seen.setdefault(_hflip(t), (idx, 1, 0))
                    seen.setdefault(_vflip(t), (idx, 0, 1))
                    seen.setdefault(_hflip(_vflip(t)), (idx, 1, 1))
                    out_row.append({"tile": idx, "hflip": 0, "vflip": 0})
                rows_out.append(out_row)

            outputs[OBJ_DIR / f"minish_{name}.bin"] = _obj_bin(rows_out, char_base, row)
            if name == "giant_book_stack":
                outputs[OBJ_DIR / f"minish_{name}_flip.bin"] = _obj_bin(rows_out, char_base, row, mirror_x=True)
            if col_fn is not None:
                outputs[OBJ_DIR / f"minish_{name}.grid.bin"] = _grid_bin(rows_out, col_fn)

            slot_props.append({
                "name": name,
                "source": f"src/{name}.png",
                "source_sha256": hashlib.sha256(src_path.read_bytes()).hexdigest(),
                "width": w,
                "height": h,
                "palette_row": row,
            })

        grid = [[0] * sheet_codec.W for _ in range(sheet_codec.H)]
        for i, t in sheet_tiles.items():
            tx, ty = (i % 16) * 8, (i // 16) * 8
            for y in range(8):
                for x in range(8):
                    grid[ty + y][tx + x] = t[y * 8 + x]
        sheet_bin = sheet_codec.grid_to_sheet(grid)
        sheet_sha = hashlib.sha256(sheet_bin).hexdigest()
        outputs[OUT / f"sheet_slot{slot}.txt"] = sheet_codec.grid_to_text(grid).encode()
        outputs[OUT / f"sheet_slot{slot}.bin"] = sheet_bin
        layout["slots"].append({
            "slot": slot,
            "remap_from": f"0x{remap_from:02X}",
            "char_base": f"0x{char_base:03X}",
            "tiles_used": len(sheet_tiles),
            "sheet_sha256": sheet_sha,
            "props": slot_props,
        })
        room_sheets.append({
            "room": "14D",
            "slot": slot,
            "remap_from": f"0x{remap_from:02X}",
            "copy_of": f"0x{remap_from:02X}",
            "stream_bank": "0x44" if slot == 5 else "0xFE",
            "source": f"../../../Data/graphics/minish_canopy_props/sheet_slot{slot}.txt",
            "decoded_sha256": sheet_sha,
            "keep_tiles": [],
        })

    outputs[OUT / "layout.json"] = (json.dumps(layout, indent=1) + "\n").encode()
    kit = {
        "kit": "minish_canopy_house",
        "inventory_id": "M1C",
        "verdict": "routed",
        "note": (
            "Canopy Minish House ($014D) large-object giant props kit: Slot 5 ($6E -> $140..$17F) "
            "structural props + Slot 6 ($6F -> $180..$1BF) hero Minish furniture shaded strictly onto "
            "Room $014D Palette 0x05 LO rows (0 CGRAM writes). Entered via MinishDoor_WarpTable so "
            "room_sheets load cleanly on warp. GENERATED by Scripts/Generate/build_minish_canopy_props.py."
        ),
        "rooms": ["14D"],
        "base_blockset": "0x03",
        "stream_bank": "0x45",
        "room_sheets": room_sheets,
    }
    outputs[KIT_JSON] = (json.dumps(kit, indent=1) + "\n").encode()
    return outputs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="fail if generated outputs are stale")
    ap.add_argument("--generate-src", action="store_true", help="write editable src/*.png studies first")
    args = ap.parse_args()
    if args.generate_src or not (SRC / "giant_table.png").exists():
        generate_src_pngs()
    outs = build()
    stale = [p for p, data in outs.items() if (not p.exists() or p.read_bytes() != data)]
    if args.check:
        if stale:
            print("stale: " + ", ".join(str(p.relative_to(REPO)) for p in stale), file=sys.stderr)
            return 1
        return 0
    for p, data in outs.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    layout = json.loads(outs[OUT / "layout.json"])
    for s in layout["slots"]:
        print(f"Slot {s['slot']} ({s['remap_from']}): {s['tiles_used']}/64 tiles used (sha {s['sheet_sha256'][:12]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
