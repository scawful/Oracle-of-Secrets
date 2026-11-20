#!/usr/bin/env python3
"""Build & verify Minish Cap Temple of Droplets corners and frost-stone doors for D5 Glacia Caves.

Generates and checks offline-reproducible 3bpp sheet text grids and LC-LZ2 streams:
  - Dungeons/Data/glacia_cave/glacia_cave_art17.slot0.txt / .lz2  (cave-only remap of Sheet $61)
  - Dungeons/Data/glacia_cave/glacia_cave_art17.slot2.txt / .lz2  (cave-only remap of Sheet $14)

When invoked with --build, reads base ROM sheets $61 and $14 plus the Minish Cap
Temple of Droplets reference sheet (minish_dungeon_04.png) to author:
  1. Carved frost-stone cave doorways (open, shutter, locked, cave, big/bomb) across
     North/South/West/East in Row 2 HIGH palette order [1, 2, 7, 6, 3, 4, 5],
     eliminating vanilla Ice Palace's solid-white snowbank door cutout.
  2. Smooth 4x4 radial cave boulder outer corners in 15 verified-unused solid-$01
     high-palette chars ($086,$092,$093,$098,$099,$0A8,$0B4-$0B7,$0BA-$0BD in Slot 2
     plus $001 in Slot 0 — zero overlap with char_map, doors, or non-wall objects)
     in monotonic Row 5/3 HIGH palette order [1..7].

When invoked with --check, verifies offline that checked-in .lz2 streams match
recompressed .txt grids byte-for-byte with zero external PNG dependency.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lz2  # noqa: E402
import sheet_codec as sc  # noqa: E402
import sheet_table as st  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
OUT_DIR = REPO / "Dungeons" / "Data" / "glacia_cave"
SLOT0_TXT = OUT_DIR / "glacia_cave_art17.slot0.txt"
SLOT0_LZ2 = OUT_DIR / "glacia_cave_art17.slot0.lz2"
SLOT2_TXT = OUT_DIR / "glacia_cave_art17.slot2.txt"
SLOT2_LZ2 = OUT_DIR / "glacia_cave_art17.slot2.lz2"

DEFAULT_ROM = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")
DEFAULT_MC_DROPLETS = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/"
    "SePH Folder/Christmas_Present_2/_MC Style/minish_dungeon_04.png"
)

# Glacia palette $24 luminance-sorted 3bpp indices (1..7):
#   Row 5 HIGH (upper walls/corners) and Row 3 HIGH (lower walls/corners): monotonic 1..7.
WALL_INDICES = (1, 2, 3, 4, 5, 6, 7)
#   Row 2 HIGH (doors): 1=(32,40,72), 2=(80,104,160), 7=(96,104,152),
#                       6=(136,144,184), 3=(144,176,208), 4=(200,224,240), 5=(240,248,248)
DOOR_INDICES = (1, 2, 7, 6, 3, 4, 5)

# 15 verified-unused solid-$01 high-palette chars (14 in Slot 2 + $001 in Slot 0)
# assigned in COLMAJ order to the 15 non-trim cells of $100 (NW 4x4 outer corner;
# cell [15] = (col=3, row=3) stays $0CAE). Zero overlap with char_map, $09E, doors,
# or any non-wall object in the 11 Glacia Cave rooms.
CORNER_SLOTS_COLMAJ = [
    # col 0 (r0..r3)
    0x086, 0x092, 0x093, 0x098,
    # col 1 (r0..r3)
    0x099, 0x0A8, 0x0B4, 0x0B5,
    # col 2 (r0..r3)
    0x0B6, 0x0B7, 0x0BA, 0x0BB,
    # col 3 (r0..r2); r3 is $0CAE trim
    0x0BC, 0x0BD, 0x001,
]


def _luma(rgb: tuple[int, int, int]) -> float:
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def _quantize_patch(img, box: tuple[int, int, int, int], indices: tuple[int, ...],
                    lo_pct: float = 0.04, hi_pct: float = 0.98,
                    cap_top: int | None = None) -> list[list[int]]:
    patch = img.crop(box).convert("RGB")
    w, h = patch.size
    get_px = getattr(patch, "get_flattened_data", patch.getdata)
    px = list(get_px())
    lums = [_luma(c) for c in px]
    sl = sorted(lums)
    lo = sl[int(len(sl) * lo_pct)]
    hi = sl[min(len(sl) - 1, int(len(sl) * hi_pct))]
    span = max(1.0, hi - lo)
    max_level = (len(indices) - 1) if cap_top is None else min(len(indices) - 1, cap_top)
    grid: list[list[int]] = []
    for y in range(h):
        row = []
        for x in range(w):
            v = lums[y * w + x]
            # Preserve pure dark outlines as index 1
            if v < 36.0:
                row.append(indices[0])
            else:
                lvl = int(round(((v - lo) / span) * max_level))
                lvl = max(0, min(max_level, lvl))
                row.append(indices[lvl])
        grid.append(row)
    return grid


def _put_tile(sheet_grid: list[list[int]], local_char: int, tile8: list[list[int]]) -> None:
    tx = (local_char % 16) * 8
    ty = (local_char // 16) * 8
    for y in range(8):
        for x in range(8):
            sheet_grid[ty + y][tx + x] = tile8[y][x]


def _slice8(grid: list[list[int]], gx: int, gy: int) -> list[list[int]]:
    return [[grid[gy + y][gx + x] for x in range(8)] for y in range(8)]


def _rot90_cw(grid: list[list[int]]) -> list[list[int]]:
    h = len(grid)
    w = len(grid[0])
    return [[grid[h - 1 - x][y] for x in range(h)] for y in range(w)]


def _rot90_ccw(grid: list[list[int]]) -> list[list[int]]:
    h = len(grid)
    w = len(grid[0])
    return [[grid[x][w - 1 - y] for x in range(h)] for y in range(w)]


def _flip_h(grid: list[list[int]]) -> list[list[int]]:
    return [row[::-1] for row in grid]


def _flip_v(grid: list[list[int]]) -> list[list[int]]:
    return grid[::-1]


def _build_north_open_left_half(mc_img) -> list[list[int]]:
    """Build crisp 16x24 left half of a carved frost-stone open cave door (North).

    In ALTTP, North doors draw at wall rows r1..r3 (y=8..31, directly below the r0
    icy cliff lip), so row 0 of the door (088/089) meets the mid-blue rock face:
      col 0: 088 (beveled frost-stone corner keystone), 008 (mid jamb), 018 (lower jamb)
      col 1: 089 (carved frost-stone lintel arch), [1EF black passage], [078 dark shadow]
    """
    # Carved frost-stone arch pillar & lintel in Row 2 HIGH luminance order [1, 2, 7, 6, 3, 4, 5].
    # Keep max highlight at index 4 (light frost-blue, never glaring snowbox index 5).
    # Top 8x8 keystone (088, x=0..7, y=0..7) frames the arch corner cleanly against rocky r1 wall.
    keystone = [
        "11122221",  # y=0: dark inset mortar meeting r0 ice lip above
        "12763362",  # y=1: beveled frost-stone upper rim
        "17634436",  # y=2: crisp carved stone highlight
        "17344336",  # y=3: stone face
        "17333362",  # y=4: lower chamfer
        "12666622",  # y=5: recessed stone bevel
        "12222221",  # y=6: mortar groove above jamb pillar
        "11111111",  # y=7: crisp shadow line
    ]
    # Lintel (089, x=8..15, y=0..7) spans smoothly over the black doorway opening
    lintel = [
        "12222222",  # y=0: top recessed edge under r0 lip
        "27666666",  # y=1: upper frost bevel
        "26333333",  # y=2: carved stone fascia
        "23344444",  # y=3: light frost ridge
        "23333333",  # y=4: lower fascia
        "26666666",  # y=5: underside bevel
        "12222222",  # y=6: arch shadow
        "11111111",  # y=7: black doorway lip
    ]
    # Vertical carved stone jamb (008 + 018, x=0..7, y=8..23) with Minish Cap stone blocks
    jamb = [
        "12763432",  # y=8  upper block top
        "17634436",  # y=9
        "17634336",  # y=10
        "17633362",  # y=11
        "17633362",  # y=12
        "12766621",  # y=13
        "12222221",  # y=14 mortar joint
        "11222211",  # y=15
        "12763432",  # y=16 lower block top
        "17634436",  # y=17
        "17634336",  # y=18
        "17633362",  # y=19
        "17633362",  # y=20
        "12766621",  # y=21 base plinth
        "12222221",  # y=22 floor contact shadow
        "11111111",  # y=23
    ]
    out = [[1] * 16 for _ in range(24)]
    for y in range(8):
        for x in range(8):
            out[y][x] = int(keystone[y][x])
            out[y][8 + x] = int(lintel[y][x])
    for y in range(16):
        for x in range(8):
            out[8 + y][x] = int(jamb[y][x])
    return out


def _build_north_locked_left_half(open_half: list[list[int]]) -> list[list[int]]:
    """Build 16x24 left half of carved frost-stone locked door (North $1C):
      col 0: 082, 000, 010  |  col 1: 083, 002, 012
    """
    out = [row[:] for row in open_half]
    # Fill inner doorway (x=8..15, y=8..23) with bold Minish Cap iron-bound keyhole doorplate!
    # Pattern (left half, H-mirrored across x=15|16):
    #   y=8..23, x=8..15 -> stone threshold border + dark iron door + silver keyhole at center (x=13..15)
    plate = [
        "12222222",  # y=8
        "12666666",  # y=9
        "12633333",  # y=10
        "12632222",  # y=11
        "12632111",  # y=12  keyhole top rim
        "12632144",  # y=13  keyhole head (bright!)
        "12632141",  # y=14  keyhole center black dot
        "12632144",  # y=15  keyhole neck
        "12632114",  # y=16
        "12632114",  # y=17  keyhole shaft
        "12632114",  # y=18
        "12632111",  # y=19  keyhole base
        "12632222",  # y=20
        "12666666",  # y=21
        "12222222",  # y=22
        "11111111",  # y=23
    ]
    for dy, row_s in enumerate(plate):
        for dx, ch in enumerate(row_s):
            out[8 + dy][8 + dx] = int(ch)
    return out


def _build_north_shutter_left_half(open_half: list[list[int]]) -> list[list[int]]:
    """Build 16x24 left half of carved frost-stone shutter door (North $18/$36):
      col 0: 082, 024, 034  |  col 1: 083, 025, 035
    """
    out = [row[:] for row in open_half]
    bars = [
        "12222222",  # y=8   top crossbar
        "17634367",  # y=9
        "12222222",  # y=10
        "12134121",  # y=11  vertical icy-iron bars
        "12134121",  # y=12
        "12134121",  # y=13
        "12134121",  # y=14
        "12222222",  # y=15  mid crossbar
        "17634367",  # y=16
        "12222222",  # y=17
        "12134121",  # y=18
        "12134121",  # y=19
        "12134121",  # y=20
        "12134121",  # y=21
        "12222222",  # y=22  bottom bar
        "11111111",  # y=23
    ]
    for dy, row_s in enumerate(bars):
        for dx, ch in enumerate(row_s):
            out[8 + dy][8 + dx] = int(ch)
    return out


def _build_west_top_half(north_left_half: list[list[int]]) -> list[list[int]]:
    """Rotate 16x24 North left-half 90 deg CCW -> 24x16 West top-half!

    North left-half has:
      row 0 (y=0..7) = outer wall cap -> becomes West col 0 (x=0..7, outer wall cap!)
      col 0 (x=0..7) = stone jamb pillar -> becomes West row 0 (y=0..7, top stone jamb!)
      col 1 (x=8..15) = inner passage/plate -> becomes West row 1 (y=8..15, passage/plate!)
    Wait: CCW puts North row 0 (top) at West col 0 (left), and North col 0 (left) at West row 1 (bottom).
    So we rotate CCW and flip vertically -> North row 0 at West col 0 (left), North col 0 at West row 0 (top)!
    """
    rot = _rot90_ccw(north_left_half)  # 16 rows -> 16 cols? Wait: (h=24, w=16) -> rot90_ccw is (h=16, w=24)
    # Verify: rot[y][x] = src[x][15 - y].
    # At y=0 (top), x=0..23 -> src[0..23][15] (inner center!). We want src[0..23][0] (jamb) at y=0 (top)!
    # So flip vertically: out[y][x] = src[x][y] (simple transpose!).
    h_src = len(north_left_half)    # 24
    w_src = len(north_left_half[0]) # 16
    return [[north_left_half[x][y] for x in range(h_src)] for y in range(w_src)]


def _build_radial_corner_32x32(mc_img) -> list[list[int]]:
    """Extract & quantize Minish Cap Temple of Droplets NW 32x32 radial boulder corner
    (x=192..224, y=64..96) into Glacia Pal $24 monotonic wall ramp [1..6].

    Caps top highlight at index 6 (matching glacia_cave_art17 straight walls $001/$061
    which use 5/6 frost lip and never pure white 7) and blends the outer 8px frost rim
    continuously into $001 (right edge x=31) and $061 (bottom edge y=31) with zero seam.
    """
    corner = _quantize_patch(mc_img, (192, 64, 224, 96), WALL_INDICES, lo_pct=0.03, hi_pct=0.98, cap_top=5)

    # Blend outer 8px frost-lip smoothly along top edge (y=0..7) and left edge (x=0..7)
    # so the icy rim wraps seamlessly around the 90-deg corner into $001/$061 (rows/cols 0..7 = 5/6 frost,
    # transitioning cleanly into 4 rocky bevel at row/col 8!).
    for y in range(32):
        for x in range(32):
            # Distance from the outer frost rim edge (top or left)
            d = min(x, y)
            # In the outer 6px band (d <= 5), match $001/$061's smooth icy frost rim (mostly 6,
            # with subtle organic 5 shadow flecks along Minish Cap's dark boulder grooves — no hatch lines).
            if d <= 5:
                if corner[y][x] <= 1:
                    corner[y][x] = 5
                elif corner[y][x] == 2 and ((x ^ y) & 1) == 0:
                    corner[y][x] = 5
                else:
                    corner[y][x] = 6
            elif d == 6:
                corner[y][x] = 6 if corner[y][x] >= 4 else 5
            elif d == 7:
                # Crisp icy cliff-edge lip stepping down from 5/6 to 4 rock face
                corner[y][x] = 5 if corner[y][x] >= 5 else (4 if corner[y][x] >= 3 else 3)

    # Ensure exact match on the 24px cliff edges touching $001 (x=31) and $061 (y=31)
    # and crisp 1px dark cave shadow rim along y=23 (x=24..31) & x=23 (y=24..31) meeting $0CAE trim.
    for k in range(24, 32):
        corner[22][k] = min(corner[22][k], 2)
        corner[23][k] = 1
        corner[k][22] = min(corner[k][22], 2)
        corner[k][23] = 1
    # Smooth diagonal inner corner lip at (23, 23) meeting $0CAE trim corner cleanly
    corner[23][23] = 1
    corner[22][23] = 1
    corner[23][22] = 1
    # Soften the 8x8 tile below/right of the inner rock shadow (y=24..31, x=24..31 is $0CAE trim anyway;
    # cells (col=3, row=2) = y=16..23, x=24..31 and (col=2, row=3) = y=24..31, x=16..23 sit adjacent to trim):
    # Ensure y=24..31 along x=8..22 (col 1..2 row 3) matches $061's vertical cliff shading (x=8..15=4, x=16..21=3, x=22..23=2/1)
    # and x=24..31 along y=8..22 (col 3 row 1..2) matches $001's horizontal cliff shading!
    for y in range(25, 32):
        if corner[y][8] < 4:
            corner[y][8] = 4
        if corner[y][23] > 1:
            corner[y][23] = 1
    for x in range(25, 32):
        if corner[8][x] < 4:
            corner[8][x] = 4
        if corner[23][x] > 1:
            corner[23][x] = 1
    return corner


def cmd_build(rom_path: Path, mc_path: Path) -> int:
    from PIL import Image

    rom = rom_path.read_bytes()
    mc_img = Image.open(mc_path).convert("RGB")

    # Decode vanilla base sheets $61 (Slot 0) and $14 (Slot 2)
    raw61, _ = st.decomp(rom, st.ptr(rom, 0x61))
    raw14, _ = st.decomp(rom, st.ptr(rom, 0x14))
    g0 = sc.sheet_to_grid(bytes(raw61[:0x600]))
    g2 = sc.sheet_to_grid(bytes(raw14[:0x600]))

    # 1. Build carved frost-stone doors (North/South + West/East)
    n_open = _build_north_open_left_half(mc_img)
    n_lock = _build_north_locked_left_half(n_open)
    n_shut = _build_north_shutter_left_half(n_open)

    w_open = _build_west_top_half(n_open)
    w_lock = _build_west_top_half(n_lock)
    w_shut = _build_west_top_half(n_shut)

    # Stamp North/South door tiles into Slot 0 (local 0x00..0x3F) and Slot 2 (local 0x00..0x3F = $080..$0BF)
    # Open ($00/$38): col0=[088,008,018], col1=[089,1EF,078]
    _put_tile(g2, 0x88 - 0x80, _slice8(n_open, 0, 0))
    _put_tile(g2, 0x89 - 0x80, _slice8(n_open, 8, 0))
    _put_tile(g0, 0x08, _slice8(n_open, 0, 8))
    _put_tile(g0, 0x18, _slice8(n_open, 0, 16))
    # Cave ($40): col0=[02C,008,00D], col1=[02D,1EF,078]
    _put_tile(g0, 0x2C, _slice8(n_open, 0, 0))
    _put_tile(g0, 0x2D, _slice8(n_open, 8, 0))
    _put_tile(g0, 0x0D, _slice8(n_open, 0, 16))
    # Shutter ($18/$36): col0=[082,024,034], col1=[083,025,035]
    _put_tile(g2, 0x82 - 0x80, _slice8(n_shut, 0, 0))
    _put_tile(g2, 0x83 - 0x80, _slice8(n_shut, 8, 0))
    _put_tile(g0, 0x24, _slice8(n_shut, 0, 8))
    _put_tile(g0, 0x34, _slice8(n_shut, 0, 16))
    _put_tile(g0, 0x25, _slice8(n_shut, 8, 8))
    _put_tile(g0, 0x35, _slice8(n_shut, 8, 16))
    # Locked ($1C): col0=[082,000,010], col1=[083,002,012]
    _put_tile(g0, 0x00, _slice8(n_lock, 0, 8))
    _put_tile(g0, 0x10, _slice8(n_lock, 0, 16))
    _put_tile(g0, 0x02, _slice8(n_lock, 8, 8))
    _put_tile(g0, 0x12, _slice8(n_lock, 8, 16))
    # Big/Bomb ($44): col0=[0B0,024,00C], col1=[0B1,025,035]
    _put_tile(g2, 0xB0 - 0x80, _slice8(n_shut, 0, 0))
    _put_tile(g2, 0xB1 - 0x80, _slice8(n_shut, 8, 0))
    _put_tile(g0, 0x0C, _slice8(n_shut, 0, 16))

    # Stamp West/East door tiles (24x16 top-half: col0=outer, col1=mid, col2=inner)
    # Open ($00/$38): col0=[08A,08B], col1=[009,1EF], col2=[00A,079]
    _put_tile(g2, 0x8A - 0x80, _slice8(w_open, 0, 0))
    _put_tile(g2, 0x8B - 0x80, _slice8(w_open, 0, 8))
    _put_tile(g0, 0x09, _slice8(w_open, 8, 0))
    _put_tile(g0, 0x0A, _slice8(w_open, 16, 0))
    # Cave ($40): col0=[03C,03D], col1=[009,1EF], col2=[01D,079]
    _put_tile(g0, 0x3C, _slice8(w_open, 0, 0))
    _put_tile(g0, 0x3D, _slice8(w_open, 0, 8))
    _put_tile(g0, 0x1D, _slice8(w_open, 16, 0))
    # Shutter ($18/$36): col0=[084,085], col1=[026,036], col2=[027,037]
    _put_tile(g2, 0x84 - 0x80, _slice8(w_shut, 0, 0))
    _put_tile(g2, 0x85 - 0x80, _slice8(w_shut, 0, 8))
    _put_tile(g0, 0x26, _slice8(w_shut, 8, 0))
    _put_tile(g0, 0x36, _slice8(w_shut, 8, 8))
    _put_tile(g0, 0x27, _slice8(w_shut, 16, 0))
    _put_tile(g0, 0x37, _slice8(w_shut, 16, 8))
    # Locked ($1C): col0=[084,085], col1=[003,005], col2=[004,006]
    _put_tile(g0, 0x03, _slice8(w_lock, 8, 0))
    _put_tile(g0, 0x05, _slice8(w_lock, 8, 8))
    _put_tile(g0, 0x04, _slice8(w_lock, 16, 0))
    _put_tile(g0, 0x06, _slice8(w_lock, 16, 8))
    # Big/Bomb ($44): col0=[0B2,0B3], col1=[026,036], col2=[01C,037]
    _put_tile(g2, 0xB2 - 0x80, _slice8(w_shut, 0, 0))
    _put_tile(g2, 0xB3 - 0x80, _slice8(w_shut, 0, 8))
    _put_tile(g0, 0x1C, _slice8(w_shut, 16, 0))

    # 2. Stamp 1:1 Minish Cap Temple of Droplets 32x32 NW radial boulder corner into
    #    15 verified-unused solid-$01 high-palette chars (14 in Slot 2 + $001 in Slot 0)
    corner32 = _build_radial_corner_32x32(mc_img)
    colmaj_coords = [(c, r) for c in range(4) for r in range(4) if not (c == 3 and r == 3)]
    for char_id, (col, row) in zip(CORNER_SLOTS_COLMAJ, colmaj_coords):
        tile8 = _slice8(corner32, col * 8, row * 8)
        if char_id < 0x80:
            _put_tile(g0, char_id, tile8)
        else:
            _put_tile(g2, char_id - 0x80, tile8)

    # Write deterministic .txt grids and LC-LZ2 streams
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for txt_path, lz2_path, grid, tag in (
        (SLOT0_TXT, SLOT0_LZ2, g0, "glacia_cave_art17 slot0 (Sheet $61 cave frost-stone doors)"),
        (SLOT2_TXT, SLOT2_LZ2, g2, "glacia_cave_art17 slot2 (Sheet $14 cave door tops + MC radial corners)"),
    ):
        txt = f"# {tag}\n" + sc.grid_to_text(grid)
        txt_path.write_text(txt, encoding="utf-8")
        raw = sc.grid_to_sheet(grid)
        comp = lz2.compress(raw)
        lz2_path.write_bytes(comp)
        print(f"Wrote {txt_path.name} + {lz2_path.name} ({len(comp)} B LZ2)")
    return 0


def cmd_check() -> int:
    ok = True
    for txt_path, lz2_path in ((SLOT0_TXT, SLOT0_LZ2), (SLOT2_TXT, SLOT2_LZ2)):
        if not txt_path.is_file() or not lz2_path.is_file():
            print(f"[FAIL] Missing {txt_path} or {lz2_path}")
            ok = False
            continue
        grid = sc.text_to_grid(txt_path.read_text(encoding="utf-8"))
        expected = lz2.compress(sc.grid_to_sheet(grid))
        actual = lz2_path.read_bytes()
        if expected != actual:
            print(f"[FAIL] Drift in {lz2_path.name}: checked-in ({len(actual)} B) != recompressed ({len(expected)} B)")
            ok = False
        else:
            print(f"[OK] {lz2_path.name}: {len(actual)} B LZ2 matches {txt_path.name}")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--build", action="store_true")
    mode.add_argument("--check", action="store_true")
    ap.add_argument("--rom", type=Path, default=DEFAULT_ROM)
    ap.add_argument("--mc-droplets", type=Path, default=DEFAULT_MC_DROPLETS)
    args = ap.parse_args()
    if args.build:
        return cmd_build(args.rom, args.mc_droplets)
    return cmd_check()


if __name__ == "__main__":
    raise SystemExit(main())
