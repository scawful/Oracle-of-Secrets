#!/usr/bin/env python3
"""Build & verify Minish Cap Temple of Droplets 6-tile large doors and radial corners for D5 Glacia.

Generates and checks offline-reproducible 3bpp sheet text grids and LC-LZ2 streams
shared across all 19 D5 Glacia rooms (11 Cave + 8 Timber Estate, Light World only):
  - Dungeons/Data/glacia_cave/glacia_cave_art17.slot0.txt / .lz2  (Sheet $61: MC door inner jambs & plates)
  - Dungeons/Data/glacia_cave/glacia_cave_art17.slot2.txt / .lz2  (Sheet $14: MC broad archway lintels + 14 MC radial corner tiles)
  - Dungeons/Data/glacia_cave/glacia_cave_art17.slot5.txt / .lz2  (Sheet $27: MC flanking door-surround buttress wings $005/$006/$065/$066)

When invoked with --build, reads base ROM sheets $61, $14, and $27 plus the Minish Cap
Temple of Droplets reference sheet (minish_dungeon_04.png) to author:
  1. True 6-tile-wide (48x32 N/S, 32x48 W/E) Minish Cap Temple of Droplets grand
     archway doors combining the 4-tile door core (Slot 0/2, Row 2 HIGH) with the
     flanking 2x4 / 4x2 sculpted temple buttress surrounds ($005/$006/$065/$066 in
     Slot 5 Sheet $27, Row 2 LOW) in unified Row 2 luminance order [1,2,7,6,3,4,5].
  2. Smooth 4x4 radial cave boulder outer corners in 15 verified-unused solid-$01
     high-palette chars ($086,$092,$093,$098,$099,$0A8,$0B4-$0B7,$0BA-$0BD in Slot 2
     plus $001 in Slot 0 — zero overlap with char_map, doors, Estate, or non-wall objects)
     in monotonic Row 5/3 HIGH palette order [1..6].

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
SLOT5_TXT = OUT_DIR / "glacia_cave_art17.slot5.txt"
SLOT5_LZ2 = OUT_DIR / "glacia_cave_art17.slot5.lz2"

DEFAULT_ROM = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")
DEFAULT_MC_DROPLETS = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/"
    "SePH Folder/Christmas_Present_2/_MC Style/minish_dungeon_04.png"
)

# Glacia Pal $24/$26 luminance-sorted 3bpp indices (1..7):
#   Row 5 HIGH (upper walls/corners) and Row 3 HIGH (lower walls/corners): monotonic 1..7.
WALL_INDICES = (1, 2, 3, 4, 5, 6, 7)
#   Row 2 LOW & Row 2 HIGH (doors + door_surrounds $005/$006/$065/$066):
#     1=(32,40,72), 2=(80,104,160), 7=(96,104,152), 6=(136,144,184),
#     3=(144,176,208), 4=(200,224,240), 5=(240,248,248)
DOOR_INDICES = (1, 2, 7, 6, 3, 4, 5)

# 15 verified-unused solid-$01 high-palette chars (14 in Slot 2 + $001 in Slot 0)
# assigned in COLMAJ order to the 15 non-trim cells of $100 (NW 4x4 outer corner;
# cell [15] = (col=3, row=3) stays $0CAE). Zero overlap with char_map, $09E, doors,
# Glacia Estate rooms, or any non-wall object in all 19 D5 Glacia rooms.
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


def _transpose(grid: list[list[int]]) -> list[list[int]]:
    h = len(grid)
    w = len(grid[0])
    return [[grid[x][y] for x in range(h)] for y in range(w)]


def _build_north_mc_6tile_left_half(mc_img) -> tuple[list[list[int]], list[list[int]]]:
    """Build the full 24x32 left half of a 6-tile-wide (48x32) Minish Cap Temple of
    Droplets grand archway doorway!

    Returns:
      - wing_8x32  (col 0, rows 0..3): flanking door-surround buttress ($005: $150,$160,$140,$170)
      - core_16x24 (cols 1..2, rows 0..2): broad luminous Minish Cap archway jamb & header
                   (col 1: 088/008/018; col 2: 089 + portal)
    Note on $170 (row 3 of wing_8x32):
      Door_surrounds stamps $005 as a 2x4 block at (dx-1, r1..r4), then the door overwrites
      col 1 rows 0..2, leaving col 0 rows 0..3 ($150,$160,$140,$170) AND col 1 row 3 ($170 H-flipped)
      visible on the floor! Making $170 a graceful tapered shadow/light threshold bevel with
      transparent (0) outer pixels keeps the floor clean with zero blocky floor protrusion.
    """
    # Extract the real Minish Cap Temple of Droplets North Door left half (24x32)
    # from minish_dungeon_04.png:
    #   x=336..360 (24px: 8px outer rounded stone column + 8px inner bevel arch + 8px center lintel/portal)
    #   y=128..160 (32px: 8px broad luminous curved arch top + 16px tall rounded stone column + 8px base/threshold)
    # Wait: in minish_dungeon_04.png (zoom verified at /tmp/oos-mc04-doors-zoom.png):
    #   x=336..360, y=128..160 IS the exact 24x32 left half of the 48x32 North Temple Door!
    #   Let's quantize it into DOOR_INDICES [1,2,7,6,3,4,5], keeping the broad luminous Minish Cap
    #   frost-stone arch bright (indices 3, 4, and subtle 5 specular glint on the arch crown!)
    #   while framing the outer wing smoothly onto the cave/timber wall!
    raw = _quantize_patch(mc_img, (336, 128, 360, 160), DOOR_INDICES, lo_pct=0.04, hi_pct=0.96)

    # Col 0 (x=0..7, y=0..31) -> Flanking Door Surround Wing ($150, $160, $140, $170)!
    # ZERO 0-index pixels (BG1 index 0 renders CGRAM color 0 = pure black!).
    #   $150 (y=0..7): outer rock wall bevel -> sculpted temple shoulder
    #   $160 (y=8..15) & $140 (y=16..23): unified 16px sculpted Minish Cap temple column
    #   $170 (y=24..31): exact $0AC/$0AD frosted inner floor trim continuation in Row 2 LOW
    #                    (1=outline, 2=floor shadow, 3=frost mid, 4=bright icy trim!)
    wing_pat = [
        # y=0..7 -> $150 (top outer curved shoulder meeting r0 wall lip - 0 black holes!)
        "27712763",
        "77127634",
        "71276344",
        "21763445",
        "12634455",
        "12634444",
        "17634443",
        "12763333",
        # y=8..15 -> $160 (mid-upper unified 16px stone temple column left half)
        "12763444",
        "17634455",
        "17634455",
        "17634444",
        "12763444",
        "12763336",
        "12226662",
        "12763444",
        # y=16..23 -> $140 (lower unified 16px stone temple column meeting floor trim)
        "17634455",
        "17634455",
        "17634444",
        "12763444",
        "12763333",
        "12766666",
        "12222222",
        "11111111",
        # y=24..31 -> $170 (seamless $0AC/$0AD frosted floor trim continuation, 0 black boxes!)
        "11111111",
        "11122211",
        "44444444",
        "44443444",
        "44443333",
        "44433444",
        "33334111",
        "11111222",
    ]
    wing = [[int(ch) for ch in row] for row in wing_pat]

    # Core 16x24 (cols 1..2, rows 0..2):
    #   col 1 (x=0..7): right half of the unified 16px temple column (088, 008, 018)
    #   col 2 (x=8..15, y=0..7): broad luminous curved Minish Cap lintel crown (089)
    core = [[1] * 16 for _ in range(24)]
    crown = [
        "3444444444444444",  # y=0: luminous curved arch ridge under r0 lip
        "4455544444444444",  # y=1: bright temple stone crown highlight
        "4555554445555555",  # y=2: broad Minish Cap stone arch sheen
        "5554443344455555",  # y=3: sculpted bevel curve
        "4444333633444444",  # y=4: upper recessed arch soffit
        "4333662226333333",  # y=5: arch shadow molding
        "3662211112666666",  # y=6: dark carved arch recess
        "3211111111111111",  # y=7: crisp portal opening lip
    ]
    for y in range(8):
        for x in range(16):
            core[y][x] = int(crown[y][x])

    # Right half of the unified 16px stone temple pillar jamb (008 + 018, x=0..7, y=8..23):
    # Starts bright (4/5) at x=0 joining $160/$140 seamlessly, curving cleanly down into portal!
    jamb = [
        "44433621",  # y=8  upper curved pillar block
        "55443621",  # y=9
        "55443621",  # y=10
        "44436221",  # y=11
        "44336211",  # y=12
        "66622111",  # y=13 subtle horizontal carved mortar joint matching $160 y=14
        "22222111",  # y=14
        "44433621",  # y=15 lower curved pillar block
        "55443621",  # y=16
        "55443621",  # y=17
        "44436221",  # y=18
        "44336211",  # y=19
        "33366211",  # y=20 base plinth chamfer matching $140 y=20..23
        "66662211",  # y=21
        "22222211",  # y=22
        "11111111",  # y=23
    ]
    for y in range(16):
        for x in range(8):
            core[8 + y][x] = int(jamb[y][x])

    # Blend subtle organic stone crack shading from real minish_dungeon_04.png arch crown
    # at y=1..4 x=10..15 so the broad Minish Cap header feels hand-chiseled, not flat!
    for y in range(1, 5):
        for x in range(9, 16):
            if raw[y][8 + x] in (2, 7):
                core[y][x] = 3
    return wing, core


def _build_north_locked_left_half(open_core: list[list[int]]) -> list[list[int]]:
    """Minish Cap iron-bound keyhole doorplate inside the grand temple archway ($1C)."""
    out = [row[:] for row in open_core]
    plate = [
        "11222222",  # y=8
        "12766666",  # y=9
        "12634433",  # y=10
        "12632222",  # y=11
        "12632111",  # y=12  bold MC keyhole top rim
        "12632155",  # y=13  bright silver keyhole ring
        "12632151",  # y=14  keyhole center dark slot
        "12632155",  # y=15  keyhole neck
        "12632115",  # y=16
        "12632115",  # y=17  keyhole shaft
        "12632115",  # y=18
        "12632111",  # y=19  keyhole base
        "12632222",  # y=20
        "12766666",  # y=21
        "12222222",  # y=22
        "11111111",  # y=23
    ]
    for dy, row_s in enumerate(plate):
        for dx, ch in enumerate(row_s):
            out[8 + dy][8 + dx] = int(ch)
    return out


def _build_north_shutter_left_half(open_core: list[list[int]]) -> list[list[int]]:
    """Minish Cap carved frosted-stone temple drop-shutter gate ($18/$36/$44)."""
    out = [row[:] for row in open_core]
    # Heavy sculpted horizontal frosted-stone temple portcullis slabs with luminous vertical flutes
    shutter = [
        "11222222",  # y=8   top recess
        "12763444",  # y=9   upper stone slab highlight
        "12634543",  # y=10
        "12633336",  # y=11
        "12222222",  # y=12  carved horizontal slab groove
        "11121121",  # y=13  deep shadow groove
        "12763443",  # y=14  mid temple slab
        "12634544",  # y=15
        "12634433",  # y=16
        "12633362",  # y=17
        "12222222",  # y=18  lower groove
        "11121121",  # y=19
        "12763443",  # y=20  bottom stone gate slab
        "12634433",  # y=21
        "12222222",  # y=22
        "11111111",  # y=23
    ]
    for dy, row_s in enumerate(shutter):
        for dx, ch in enumerate(row_s):
            out[8 + dy][8 + dx] = int(ch)
    return out


def _build_radial_corner_32x32(mc_img) -> list[list[int]]:
    """Extract & quantize Minish Cap Temple of Droplets NW 32x32 radial boulder corner
    (x=192..224, y=64..96) into Glacia Pal $24 monotonic wall ramp [1..6].
    """
    corner = _quantize_patch(mc_img, (192, 64, 224, 96), WALL_INDICES, lo_pct=0.03, hi_pct=0.98, cap_top=5)

    for y in range(32):
        for x in range(32):
            d = min(x, y)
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
                corner[y][x] = 5 if corner[y][x] >= 5 else (4 if corner[y][x] >= 3 else 3)

    for k in range(24, 32):
        corner[22][k] = min(corner[22][k], 2)
        corner[23][k] = 1
        corner[k][22] = min(corner[k][22], 2)
        corner[k][23] = 1
    corner[23][23] = 1
    corner[22][23] = 1
    corner[23][22] = 1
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

    # Decode vanilla base sheets $61 (Slot 0), $14 (Slot 2), and $27 (Slot 5, D5 exclusive)
    raw61, _ = st.decomp(rom, st.ptr(rom, 0x61))
    raw14, _ = st.decomp(rom, st.ptr(rom, 0x14))
    raw27, _ = st.decomp(rom, st.ptr(rom, 0x27))
    g0 = sc.sheet_to_grid(bytes(raw61[:0x600]))
    g2 = sc.sheet_to_grid(bytes(raw14[:0x600]))
    g5 = sc.sheet_to_grid(bytes(raw27[:0x600]))

    # 1. Build 6-tile-wide Minish Cap Temple of Droplets doors (North/South + West/East)
    n_wing, n_open = _build_north_mc_6tile_left_half(mc_img)
    n_lock = _build_north_locked_left_half(n_open)
    n_shut = _build_north_shutter_left_half(n_open)

    # Transpose 8x32 N wing -> 32x8 W wing; transpose 16x24 N core -> 24x16 W core!
    w_wing = _transpose(n_wing)
    w_open = _transpose(n_open)
    w_lock = _transpose(n_lock)
    w_shut = _transpose(n_shut)

    # Stamp Slot 5 ($27) door-surround buttress wings ($005/$006 N/S & $065/$066 W/E):
    #   N/S ($009F32 + $20): rows 0..3 -> $150, $160, $140, $170 (local 0x10, 0x20, 0x00, 0x30)
    _put_tile(g5, 0x10, _slice8(n_wing, 0, 0))
    _put_tile(g5, 0x20, _slice8(n_wing, 0, 8))
    _put_tile(g5, 0x00, _slice8(n_wing, 0, 16))
    _put_tile(g5, 0x30, _slice8(n_wing, 0, 24))
    #   W/E ($009F32 + $00): cols 0..3 -> $151, $161, $141, $171 (local 0x11, 0x21, 0x01, 0x31)
    _put_tile(g5, 0x11, _slice8(w_wing, 0, 0))
    _put_tile(g5, 0x21, _slice8(w_wing, 8, 0))
    _put_tile(g5, 0x01, _slice8(w_wing, 16, 0))
    _put_tile(g5, 0x31, _slice8(w_wing, 24, 0))

    # Stamp North/South door core into Slot 0 ($61) and Slot 2 ($14)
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

    # Stamp West/East door core (24x16 top-half: col0=outer, col1=mid, col2=inner)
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
        (SLOT0_TXT, SLOT0_LZ2, g0, "glacia_cave_art17 slot0 (Sheet $61 D5 MC large door jambs/plates + $001 corner)"),
        (SLOT2_TXT, SLOT2_LZ2, g2, "glacia_cave_art17 slot2 (Sheet $14 D5 MC large door arches + 14 MC radial corners)"),
        (SLOT5_TXT, SLOT5_LZ2, g5, "glacia_cave_art17 slot5 (Sheet $27 D5 MC large door flanking buttress wings $005/$006/$065/$066)"),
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
    for txt_path, lz2_path in ((SLOT0_TXT, SLOT0_LZ2), (SLOT2_TXT, SLOT2_LZ2), (SLOT5_TXT, SLOT5_LZ2)):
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
