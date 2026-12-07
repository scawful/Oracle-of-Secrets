#!/usr/bin/env python3
"""Build Wave 2A standardized 4-tile MC + un-clipped DFR1 dungeon/shrine kits.

Builds and verifies four areas without touching Eon Abyss (`abyss_gbc_*`), `mc4t-d1`
D1 assets (`d1_grotto_v6` geometry/palettes), or OOSG source sheet hashes (`$EC`,
`$EE`, `$EF`, `$F0`, `$F1`):

  1. `s3_courage` (Shrine of Courage, 7 rooms `007, 017, 032, 033, 043, 053, 063`):
     - Split cleanly off `d1_grotto_v6` (`d1` retains 16 rooms).
     - Full 4-tile `minish_dungeon_03.png` walls, mitered `100..10F` corners,
       `009..014` diagonals, lower ledges `$28/$2A`, walkable inner lips `0x00`,
       monotonic Slot-3 banisters, and Deepwood emerald-limestone `expanded_palette`
       (`copy_of="0x10"`). `sync_style=$9B`, Bank `$70`-group streams + DFR1 `$63B800..$63BDFF`.

  2. `d8_spire_marble` (D8 Aether Spire, 11 rooms `090..096, 0A0, 0A6, 0A7, 0B0`):
     - Preserves OOSG World-3 `$EF` (Slot 1), `$F0` (Slot 2), `$F1` (Slot 5) hashes
       for Q-OOS-03 compatibility while upgrading `Slot 0 (0x0A/0x00)` & `Slot 3 (0xE9/0x0C)`
       in Bank `$70` (`sync_style=$88`, `dsr=0`).
     - Splits overlapping walkable inner corners (`04E/05B/05C/069`) out of solid `$EF`
       cells into dedicated `tile_type=0x00` Slot-3 cells, adds `003..014/108..10F/03A..`,
       and emits un-clipped `minish_castle_03` + `minish_dungeon_01` DFR1 doors at `$45B100..$45B6FF`.

  3. `d8_aether_sandstone` (Wind Tribe Temple, room `0F7`, `sync_style=$86`):
     - Fixes `rooms` to `["0F7"]`, preserves OOSG World-3 `$EC` (Slot 1), routes
       `Slot 0 (0x0A/0x00)` & `Slot 2 (0x15/0x11/0xE8)` in Bank `$70`, adds monotonic
       golden sandstone `Pal 2 LO == HI`, walkable corner separation, `44` wall classes,
       and un-clipped `PalaceOfWinds1/2` + `md03` DFR1 doors at `$58D800..$58DFFF`.

  4. `dragon_ship_timber` + `_bs09` + `_0c0` (D7 Dread Galleon, 22 rooms):
     - Three `(bs, pal)` sibling kits (`$97` 18 rooms `bs=$03 pal=$04`, `$98` 3 rooms
       `bs=$09 pal=$04`, `$99` room `0C0` `bs=$09 pal=$1E`) sharing one set of 3
       shared-slot `.lz2` streams (`Slot 1=0x01`, `Slot 2=0x13`, `Slot 3=0x07`) in
       `Bank $71` `stream_slice=1` (`$71C000..$71D5FF`) and one shared `minish_dungeon_02.png`
       DFR1 table (`$71D600..$71DFFF`) covering all D7 door types including `$02` Lower
       and `$22` Small Key Stairs (Down).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Scripts/Generate"))

import build_d1_grotto_kit as bd1  # noqa: E402
import build_d6_goron_kits as d6b  # noqa: E402
import build_d8_spire_marble_kit as bd8  # noqa: E402
import gen_wall_profiles as gwp  # noqa: E402
import interiors_mc_common as imc  # noqa: E402
import lz2  # noqa: E402
import mc_dungeon_kit as mck  # noqa: E402
import mcgfx_object_catalog as mcgfx  # noqa: E402
import sheet_codec  # noqa: E402
import stage_wall_kit as swk  # noqa: E402
import sync_yaze_editable_art as ysync  # noqa: E402
import yaze_4bpp_kit as kit4  # noqa: E402

OOSG_EF_BASE_CLASSES: dict[str, list[str]] = {
    "001": ["$D440", "$5441", "$9442", "$9443", "$9444", "$1445", "$D446", "$9443"],
    "002": ["$1443", "$1442", "$D441", "$5440", "$1443", "$5446", "$9445", "$1444"],
    "061": ["$D447", "$9448", "$5449", "$544A", "$544B", "$144C", "$144D", "$544A"],
    "062": ["$144A", "$1449", "$D448", "$9447", "$144A", "$544D", "$544C", "$144B"],
    "100": ["$144E", "$D44F", "$D450", "$544B", "$D451", "$D452", "$1453", "$1454", "$1455", "$1456", "$9457", "$5458", "$9444", "$1459", "$945A", "$14CD"],
    "101": ["$544B", "$5450", "$544F", "$14CE", "$9454", "$9453", "$5452", "$5451", "$D458", "$1457", "$9456", "$5455", "$545B", "$145A", "$9459", "$1444"],
    "102": ["$9444", "$5459", "$545A", "$945B", "$9455", "$5456", "$5457", "$1458", "$9451", "$9452", "$5453", "$5454", "$54CD", "$944F", "$9450", "$144B"],
    "103": ["$54CE", "$545A", "$D459", "$1444", "$9458", "$5457", "$D456", "$1455", "$1454", "$1453", "$1452", "$1451", "$144B", "$1450", "$144F", "$D44E"],
    "104": ["$D45C", "$545D", "$D45E", "$945F", "$D460", "$5461", "$5462", "$945F", "$5463", "$9464", "$9465", "$D466", "$5467", "$5467", "$D468", "$14CF"],
    "105": ["$145F", "$545E", "$D45D", "$14D1", "$145F", "$D462", "$D461", "$5460", "$5466", "$1465", "$1464", "$D463", "$1469", "$5468", "$5467", "$5467"],
    "106": ["$1467", "$1467", "$946A", "$D469", "$9463", "$D46B", "$D465", "$946C", "$946D", "$D46E", "$146F", "$945F", "$54CF", "$1471", "$D45E", "$945F"],
    "107": ["$54D1", "$1468", "$1467", "$1467", "$1466", "$5465", "$5464", "$9463", "$145F", "$9462", "$9461", "$1460", "$145F", "$145E", "$945D", "$145C"],
}

OOSG_EC_BASE_CLASSES: dict[str, list[str]] = {
    "001": ["$1440", "$1448", "$1450", "$1454", "$1441", "$1449", "$1451", "$1455"],
    "002": ["$1442", "$144A", "$1452", "$1456", "$1443", "$144B", "$1453", "$1457"],
    "061": ["$1444", "$1445", "$1446", "$1447", "$144C", "$144D", "$144E", "$144F"],
    "062": ["$5447", "$5446", "$5445", "$5444", "$544F", "$544E", "$544D", "$544C"],
    "100": ["$1458", "$1468", "$1470", "$145C", "$1459", "$1469", "$1471", "$145D", "$145A", "$146A", "$1472", "$145E", "$145B", "$146B", "$1473", "$1489"],
    "101": ["$945C", "$9470", "$9468", "$9458", "$945D", "$9471", "$9469", "$9459", "$945E", "$9472", "$946A", "$945A", "$945F", "$9473", "$946B", "$945B"],
    "102": ["$545B", "$546B", "$5473", "$545F", "$545A", "$546A", "$5472", "$545E", "$5459", "$5469", "$5471", "$545D", "$5458", "$5468", "$5470", "$545C"],
    "103": ["$548A", "$D473", "$D46B", "$D45B", "$D45E", "$D472", "$D46A", "$D45A", "$D45D", "$D471", "$D469", "$D459", "$D45C", "$D470", "$D468", "$D458"],
    "104": ["$1460", "$146C", "$1474", "$1464", "$1461", "$146D", "$1475", "$1465", "$1462", "$146E", "$1476", "$1466", "$1463", "$146F", "$1477", "$148B"],
    "105": ["$9464", "$9474", "$946C", "$148C", "$9465", "$9475", "$946D", "$9461", "$9466", "$9476", "$946E", "$9462", "$9467", "$9477", "$946F", "$9463"],
    "106": ["$5463", "$546F", "$5477", "$5467", "$5462", "$546E", "$5476", "$5466", "$5461", "$546D", "$5475", "$5465", "$548B", "$546C", "$5474", "$5464"],
    "107": ["$548C", "$D477", "$D46F", "$D463", "$D466", "$D476", "$D46E", "$D462", "$D465", "$D475", "$D46D", "$D461", "$D464", "$D474", "$D46C", "$D460"],
}

DEFAULT_ROM = Path("/tmp/oos-yaze-verifier/baseline/base_168_f18b.sfc")
MC_STYLE_DIR = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/"
    "SePH Folder/Christmas_Present_2/_MC Style"
)
MCGFX_DIR = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/Graphics/MCGFX"
)

D1_ONLY_ROOMS = [
    "009", "00A", "00B", "019", "01A", "01B", "02A", "02B",
    "031", "03A", "03B", "04A", "04B", "05A", "05B", "06A",
]
S3_ROOMS = ["007", "017", "032", "033", "043", "053", "063"]
D8_ROOMS = ["090", "091", "092", "093", "094", "095", "096", "0A0", "0A6", "0A7", "0B0"]
WT_ROOMS = ["0F7"]
# Slot-2 cells of the native south fancy exit (obj2656 bottom row A888/A889, $00:C1A8).
# Its other cells live in Slots 3-5, which these kits do not stream.
NATIVE_FANCY_EXIT_LOW_CHARS = frozenset({0x088, 0x089})
D7_BS03_ROOMS = [
    "0A1", "0A2", "0A3", "0A4", "0A5", "0B1", "0B2", "0B3", "0B4",
    "0B5", "0B6", "0C1", "0C2", "0C3", "0C4", "0C5", "0D5", "0D6",
]
D7_BS09_ROOMS = ["0B7", "0C6", "0C7"]
D7_0C0_ROOMS = ["0C0"]

WALL_CLASS_IDS: frozenset[int] = (
    {0x01, 0x02, 0x03, 0x04, 0x61, 0x62, 0x63, 0x64}
    | set(range(0x09, 0x15))
    | set(range(0x100, 0x110))
)
SPIRAL_STAIR_CHARS: frozenset[int] = frozenset({
    0x019, 0x01A, 0x029, 0x02A, 0x02E, 0x02F, 0x03E, 0x03F,
})
BANISTER_LOCALS: tuple[int, ...] = (0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x30, 0x31, 0x32, 0x33, 0x34)
BANISTER_CHARS: frozenset[int] = frozenset(0x0C0 + loc for loc in BANISTER_LOCALS)

WAVE2A_DFR1_OFFSETS: dict[str, str] = {
    **d6b.D6_DFR1_NATIVE_OFFSETS,
    "2836": "Shutter_N",   # 0x36 Bottom-Sided Shutter N
    "2AF8": "Shutter_S",   # 0x36 Bottom-Sided Shutter S
    "27BE": "Key_N",       # 0x22 Small Key Stairs (Down) N
    "2A98": "Key_S",       # 0x22 Small Key Stairs (Down) S
}

MD02_WOOD_RAMP: list[tuple[int, int, int]] = [
    (0, 0, 0),
    (56, 24, 16),
    (96, 40, 24),
    (112, 64, 56),
    (144, 96, 80),
    (184, 144, 112),
    (232, 192, 152),
]

SANDSTONE_WALL_WORDS: list[str] = [
    "$1884", "$2108", "$256B", "$2DAE", "$3A33", "$4AD8", "$5B5B",
]
# Runtime palette set 8 -> $1C ($09D8) after Dungeons/sky_tower_graphics.asm clones global $04 and
# splices the sky floor colours; read from a build of e15a918a2. The kit assert sees the base-ROM
# set byte $02, so the kit copies $02 and overrides all 90 words with these.
WT_ROOM_PAL_1C_WORDS: list[str] = [
    "$14A7", "$214F", "$21B3", "$3215", "$3EBA", "$56F8", "$6B7C", "$7FFF", "$14A7", "$214F", "$21B3", "$3215", "$3EBA", "$56F8", "$6B7C",
    "$18C6", "$2D6B", "$5294", "$77BD", "$252F", "$1ABA", "$29F5", "$7FFF", "$20C7", "$210C", "$21B4", "$2E79", "$473D", "$63BF", "$5DC7",
    "$14A7", "$214F", "$21B3", "$3258", "$64C8", "$7DAF", "$7FFF", "$7FFF", "$0CA5", "$192D", "$216F", "$29B1", "$192D", "$214F", "$18CA",
    "$14E9", "$21B1", "$3657", "$3A9A", "$77BD", "$56D9", "$4A77", "$7FFF", "$0CA5", "$192D", "$216F", "$29B1", "$192D", "$2193", "$1CEC",
    "$18C6", "$2110", "$35B8", "$739C", "$3D08", "$1ABA", "$5DCE", "$7FFF", "$0CA5", "$2504", "$3166", "$39A8", "$7FFF", "$214F", "$18CA",
    "$7EAF", "$7FD3", "$7FF7", "$4609", "$460A", "$5ED1", "$6B36", "$7FFF", "$0CA5", "$0885", "$14E8", "$2984", "$2984", "$14A7", "$14A7",
]
WT_GOLD_WALL_WORDS: list[str] = ["$0864", "$0CEB", "$1171", "$1A17", "$2ABB", "$3F3E", "$5BBF"]
FLOOR_SKYSLATE_WORDS: list[str] = [
    "$1863", "$2928", "$3DCD", "$5272", "$6717", "$77BC", "$6E09",
]
SKYWAY_PEBBLE_WORDS: list[str] = [
    "$1863", "$2908", "$39AD", "$4E52", "$2908", "$39AD", "$1C85",
]
GOLD_PIPES_WORDS: list[str] = [
    "$0864", "$0CEB", "$1171", "$1A17", "$2ABB", "$3F3E", "$5BBF",
]
SKY_ROOM_WORDS: list[str] = ["$7EAF", "$7FD3", "$7FF7"]


def _is_magenta(r: int, g: int, b: int) -> bool:
    return r > 240 and g < 20 and b > 240


def _quantize_ramp_box(
    im: Image.Image,
    x0: int,
    y0: int,
    tw: int,
    th: int,
    ramp_rgb: list[tuple[int, int, int]],
    *,
    exact_lut: dict[tuple[int, int, int], int] | None = None,
    mag_idx: int = 1,
    min_idx: int = 1,
    max_idx: int = 7,
) -> list[list[list[list[int]]]]:
    """Quantize a (tw*8 x th*8) crop against a 7-color ramp with clean magenta handling."""
    rgb_im = im.convert("RGB")
    grid: list[list[list[list[int]]]] = []
    for ty in range(th):
        row = []
        for tx in range(tw):
            tile = [[min_idx] * 8 for _ in range(8)]
            for py in range(8):
                for px in range(8):
                    rgb = rgb_im.getpixel((x0 + tx * 8 + px, y0 + ty * 8 + py))
                    if _is_magenta(*rgb):
                        tile[py][px] = mag_idx
                        continue
                    if exact_lut and rgb in exact_lut:
                        v = exact_lut[rgb]
                    else:
                        v = (
                            min(
                                range(len(ramp_rgb)),
                                key=lambda i: sum((rgb[k] - ramp_rgb[i][k]) ** 2 for k in range(3)),
                            )
                            + 1
                        )
                    tile[py][px] = max(min_idx, min(max_idx, v))
            row.append(tile)
        grid.append(row)
    return grid


def _quantize_lum_box(
    im: Image.Image,
    x0: int,
    y0: int,
    tw: int,
    th: int,
    *,
    thresholds: tuple[int, ...] = (22, 58, 96, 138, 178, 218),
    mag_idx: int = 1,
    min_idx: int = 1,
    max_idx: int = 7,
) -> list[list[list[list[int]]]]:
    """Quantize by perceptual luminance into 1..7."""
    rgb_im = im.convert("RGB")
    grid: list[list[list[list[int]]]] = []
    for ty in range(th):
        row = []
        for tx in range(tw):
            tile = [[min_idx] * 8 for _ in range(8)]
            for py in range(8):
                for px in range(8):
                    r, g, b = rgb_im.getpixel((x0 + tx * 8 + px, y0 + ty * 8 + py))
                    if _is_magenta(r, g, b):
                        tile[py][px] = mag_idx
                        continue
                    lum = 0.299 * r + 0.587 * g + 0.114 * b
                    v = 1 + sum(1 for t in thresholds if lum >= t)
                    tile[py][px] = max(min_idx, min(max_idx, v))
            row.append(tile)
        grid.append(row)
    return grid


def _quantize_gate_box(
    im: Image.Image,
    x0: int,
    y0: int,
    tw: int,
    th: int,
    *,
    preserve_bright_keyhole: bool = True,
    hflip: bool = False,
    vflip: bool = False,
) -> list[list[list[list[int]]]]:
    """Quantize gate/keyplate crop while preserving crisp ivory bevel shading (no white blowout)."""
    crop = im.crop((x0, y0, x0 + tw * 8, y0 + th * 8)).convert("RGB")
    if hflip:
        crop = crop.transpose(Image.FLIP_LEFT_RIGHT)
    if vflip:
        crop = crop.transpose(Image.FLIP_TOP_BOTTOM)
    w_px, h_px = tw * 8, th * 8
    px = crop.load()
    for py in range(h_px):
        for pxx in range(w_px):
            r, g, b = px[pxx, py]
            if _is_magenta(r, g, b):
                px[pxx, py] = (12, 12, 24)
    # Boundary-connected flood fill of md01 sheet background beige (208, 192, 184) ONLY
    bg_rgb = (208, 192, 184)
    ext_mask: set[tuple[int, int]] = set()
    stack: list[tuple[int, int]] = []
    for bx in range(w_px):
        for by in (0, h_px - 1):
            if px[bx, by] == bg_rgb and (bx, by) not in ext_mask:
                ext_mask.add((bx, by))
                stack.append((bx, by))
    for by in range(h_px):
        for bx in (0, w_px - 1):
            if px[bx, by] == bg_rgb and (bx, by) not in ext_mask:
                ext_mask.add((bx, by))
                stack.append((bx, by))
    while stack:
        cx, cy = stack.pop()
        for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
            if 0 <= nx < w_px and 0 <= ny < h_px and (nx, ny) not in ext_mask and px[nx, ny] == bg_rgb:
                ext_mask.add((nx, ny))
                stack.append((nx, ny))

    out: list[list[list[list[int]]]] = []
    for ty in range(th):
        row = []
        for tx in range(tw):
            patch = crop.crop((tx * 8, ty * 8, (tx + 1) * 8, (ty + 1) * 8))
            tile = bd8.quantize_spire_gate_tile(patch, preserve_bright_keyhole=preserve_bright_keyhole)
            # Re-grade monochrome stone bevels slightly so 200..240 stone faces keep 5/6 shading vs pure-white 7
            for py_i in range(8):
                for px_i in range(8):
                    if (tx * 8 + px_i, ty * 8 + py_i) in ext_mask:
                        tile[py_i][px_i] = 0
                        continue
                    r, gr, b = patch.getpixel((px_i, py_i))
                    lum = 0.299 * r + 0.587 * gr + 0.114 * b
                    is_crimson = (r > gr + 24) and (gr < 80)
                    is_gold = (r > b + 40) and (gr > b + 25) and (lum > 75)
                    if not is_crimson and not (preserve_bright_keyhole and is_gold):
                        if lum < 34:
                            v = 1
                        elif lum < 78:
                            v = 2
                        elif lum < 122:
                            v = 3
                        elif lum < 166:
                            v = 4
                        elif lum < 206:
                            v = 5
                        elif lum < 240:
                            v = 6
                        else:
                            v = 7
                        tile[py_i][px_i] = v
            row.append(tile)
        out.append(row)
    return out


def _quantize_grandexit_box(
    im: Image.Image,
    x0: int,
    y0: int,
    ramp_rgb: list[tuple[int, int, int]],
    *,
    exact_lut: dict[tuple[int, int, int], int] | None = None,
    corner_zero: bool = True,
    dark_cut: int = 12,
) -> list[list[list[list[int]]]]:
    """Quantize a 6x4 (48x32) sunlit Grand Exit archway cleanly."""
    sub = im.crop((x0, y0, x0 + 48, y0 + 32)).convert("RGB")
    # Flood-fill exterior bottom dark corners -> index 0 (BG transparent), keep top interior dark/magenta -> 1
    w, h = 48, 32
    outside_corner: set[tuple[int, int]] = set()
    if corner_zero:
        stack = [(0, h - 1), (w - 1, h - 1)]
        while stack:
            cx, cy = stack.pop()
            if (cx, cy) in outside_corner or not (0 <= cx < w and 0 <= cy < h):
                continue
            r, g, b = sub.getpixel((cx, cy))
            if max(r, g, b) <= dark_cut or _is_magenta(r, g, b):
                outside_corner.add((cx, cy))
                stack.extend([(cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)])

    grid = [[[[1] * 8 for _ in range(8)] for _ in range(6)] for _ in range(4)]
    for py in range(h):
        for px_i in range(w):
            tr, tc = py // 8, px_i // 8
            ty, tx = py % 8, px_i % 8
            if (px_i, py) in outside_corner:
                grid[tr][tc][ty][tx] = 0
                continue
            rgb = sub.getpixel((px_i, py))
            if _is_magenta(*rgb):
                grid[tr][tc][ty][tx] = 1
                continue
            if exact_lut and rgb in exact_lut:
                v = exact_lut[rgb]
            else:
                v = (
                    min(
                        range(len(ramp_rgb)),
                        key=lambda idx: sum((rgb[k] - ramp_rgb[idx][k]) ** 2 for k in range(3)),
                    )
                    + 1
                )
            grid[tr][tc][ty][tx] = min(7, max(1, v))
    return grid


def _audit_used_slot03_chars(
    rom: bytes,
    rooms: list[int],
    *,
    allow_banister_overwrite: bool = True,
    extra_protected: frozenset[int] = frozenset({0x0D0}),
) -> set[int]:
    """Audit Slot 0..3 ($000..$0FF) chars used by floors and non-wall objects in `rooms`."""
    used = set(gwp.floor_chars(rom, rooms))
    for oid in sorted(bd1._collect_rom_object_ids(rom, rooms)):
        if oid in WALL_CLASS_IDS or oid < 0:
            continue
        try:
            if oid < 0x140:
                if 0xF8 <= oid < 0x100:
                    continue
                pc = gwp.OBJ_TABLE_PC + gwp.obj_offset(rom, oid)
                n = 16 if oid >= 0x100 else gwp.span_words(oid)
            elif 0xF80 <= oid <= 0xFFF:
                sub3 = oid - 0xF80
                if sub3 == 0x7F:
                    continue
                pc = gwp.OBJ_TABLE_PC + gwp.rom_word(rom, 0x84F0 + sub3 * 2)
                n = 12 if sub3 in (0x67, 0x68, 0x69, 0x6A, 0x6C, 0x6D, 0x6E, 0x6F) else 16
            else:
                continue
            ws = [gwp.rom_word(rom, pc + 2 * i) for i in range(n)]
        except Exception:
            continue
        for wd in ws:
            ch = wd & 0x3FF
            if ch < 0x100:
                used.add(ch)
    used |= SPIRAL_STAIR_CHARS | extra_protected
    if allow_banister_overwrite:
        used -= BANISTER_CHARS
    return used


def _col_major_words(grid_refs: list[list[tuple[int, bool, bool]]], pal: int) -> list[str]:
    h, w = len(grid_refs), len(grid_refs[0])
    return [
        bd1._word_str(grid_refs[r][c][0], pal, grid_refs[r][c][1], grid_refs[r][c][2])
        for c in range(w)
        for r in range(h)
    ]


def _row_major_words(grid_refs: list[list[tuple[int, bool, bool]]], pal: int) -> list[str]:
    return [
        bd1._word_str(ch, pal, hf, vf)
        for row in grid_refs
        for ch, hf, vf in row
    ]


def _retag_decor_classes(rom: bytes) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for decor_cid in (0x03A, 0x03B, 0x076, 0x077, 0x081, 0x082):
        pc = gwp.OBJ_TABLE_PC + gwp.obj_offset(rom, decor_cid)
        n = gwp.span_words(decor_cid)
        words = []
        for idx in range(n):
            wd = gwp.rom_word(rom, pc + 2 * idx)
            if ((wd >> 10) & 7) == 4:
                wd = (wd & ~0x1C00) | (2 << 10)
            words.append(f"${wd:04X}")
        out[f"{decor_cid:03X}"] = words
    return out


def _pack_full_4tile_walls(
    rom: bytes,
    wn: list[list[list[list[int]]]],
    ws: list[list[list[list[int]]]],
    ww: list[list[list[list[int]]]],
    free_pool: list[int],
    slots_3bpp: dict[int, list[list[list[int]]]],
    *,
    custom_diags: list[list[list[int]]] | None = None,
) -> dict[str, Any]:
    """Pack complete 44-class 4-tile MC walls/corners/diagonals/ledges into `free_pool`."""
    corners = bd1.build_mitered_corners(wn, ws, ww)
    if custom_diags is not None:
        diags = custom_diags
    else:
        floor_sample = [[[3] * 8 for _ in range(8)]]
        _, _, diags, _ = d6b._wall_motifs(wn, ws, ww, floor_sample[0])

    solid_pool: list[list[list[int]]] = []
    solid_refs: dict[tuple[str, int, int], int] = {}

    def reg_solid(key: tuple[str, int, int], tile: list[list[int]]) -> None:
        solid_refs[key] = len(solid_pool)
        solid_pool.append(tile)

    for r in range(3):
        for c in range(2):
            reg_solid(("wn", r, c), wn[r][c])
    for r in range(1, 4):
        for c in range(2):
            reg_solid(("ws", r, c), ws[r][c])
    for r in range(2):
        for c in range(3):
            reg_solid(("ww", r, c), ww[r][c])
    for i in range(4):
        reg_solid(("diag", 0, i), diags[i])

    walkable_corner_keys = {
        ("100", 3, 3), ("101", 0, 3), ("102", 3, 0), ("103", 0, 0),
        ("104", 3, 3), ("105", 0, 3), ("106", 3, 0), ("107", 0, 0),
    }
    for k, (grid, _) in corners.items():
        for r in range(4):
            for c in range(4):
                on_seam = (r == c) if k in ("100", "103", "104", "107") else (r + c == 3)
                if on_seam and (k, r, c) not in walkable_corner_keys:
                    reg_solid((k, r, c), grid[r][c])

    u_solid, s_refs = mcgfx.deduplicate_tiles_with_flips(solid_pool)
    walkable_tiles: list[list[list[int]]] = [
        wn[3][0], wn[3][1],
        ws[0][0], ws[0][1],
        ww[0][3], ww[1][3],
        diags[4],
        corners["100"][0][3][3],
        corners["101"][0][0][3],
        corners["104"][0][3][3],
        corners["105"][0][0][3],
    ]
    ledge_ns_tiles = [wn[0][0], wn[0][1]]
    ledge_we_tiles = [ww[0][0], ww[1][0]]

    needed = len(u_solid) + len(walkable_tiles) + len(ledge_ns_tiles) + len(ledge_we_tiles)
    assert needed <= len(free_pool), f"Need {needed} wall cells, only {len(free_pool)} free"

    cursor = 0

    def alloc(tile: list[list[int]]) -> int:
        nonlocal cursor
        ch = free_pool[cursor]
        cursor += 1
        slots_3bpp[ch >> 6][ch & 0x3F] = [row[:] for row in tile]
        return ch

    solid_chars = [alloc(t) for t in u_solid]
    walk_chars = [alloc(t) for t in walkable_tiles]
    ledge_ns_chars = [alloc(t) for t in ledge_ns_tiles]
    ledge_we_chars = [alloc(t) for t in ledge_we_tiles]

    def get_solid(key: tuple[str, int, int]) -> tuple[int, bool, bool]:
        u_idx, hf, vf = s_refs[solid_refs[key]]
        return solid_chars[u_idx], hf, vf

    wn_ref = [[get_solid(("wn", r, c)) for c in range(2)] for r in range(3)] + [
        [(walk_chars[0], False, False), (walk_chars[1], False, False)]
    ]
    ws_ref = [[(walk_chars[2], False, False), (walk_chars[3], False, False)]] + [
        [get_solid(("ws", r, c)) for c in range(2)] for r in range(1, 4)
    ]
    ww_ref = [
        [get_solid(("ww", r, c)) for c in range(3)] + [(walk_chars[4 + r], False, False)]
        for r in range(2)
    ]
    we_ref = [[(ch, not hf, vf) for ch, hf, vf in reversed(row)] for row in ww_ref]

    wn_low = [[(ledge_ns_chars[0], False, False), (ledge_ns_chars[1], False, False)]] + wn_ref[1:]
    ws_low = ws_ref[:3] + [[(ledge_ns_chars[0], False, True), (ledge_ns_chars[1], False, True)]]
    ww_low = [[(ledge_we_chars[r], False, False)] + ww_ref[r][1:] for r in range(2)]
    we_low = [[(ch, not hf, vf) for ch, hf, vf in reversed(ww_low[r])] for r in range(2)]

    corner_walk_ref = {
        ("100", 3, 3): (walk_chars[7], False, False),
        ("102", 3, 0): (walk_chars[7], True, False),
        ("101", 0, 3): (walk_chars[8], False, False),
        ("103", 0, 0): (walk_chars[8], True, False),
        ("104", 3, 3): (walk_chars[9], False, False),
        ("106", 3, 0): (walk_chars[9], True, False),
        ("105", 0, 3): (walk_chars[10], False, False),
        ("107", 0, 0): (walk_chars[10], True, False),
    }

    def corner_refs(kind: str, *, sunken: bool = False) -> list[list[tuple[int, bool, bool]]]:
        n_src = wn_low if sunken else wn_ref
        s_src = ws_low if sunken else ws_ref
        w_src = ww_low if sunken else ww_ref
        e_src = we_low if sunken else we_ref
        out: list[list[tuple[int, bool, bool]]] = [[(0, False, False)] * 4 for _ in range(4)]
        for r in range(4):
            for c in range(4):
                on_seam = (r == c) if kind in ("100", "103", "104", "107") else (r + c == 3)
                if (kind, r, c) in corner_walk_ref:
                    out[r][c] = corner_walk_ref[(kind, r, c)]
                elif on_seam:
                    out[r][c] = get_solid((kind, r, c))
                elif kind == "100":
                    out[r][c] = n_src[r][c & 1] if c > r else w_src[r & 1][c]
                elif kind == "101":
                    out[r][c] = w_src[r & 1][c] if r + c < 3 else s_src[r][c & 1]
                elif kind == "102":
                    out[r][c] = n_src[r][c & 1] if r + c < 3 else e_src[r & 1][c]
                elif kind == "103":
                    out[r][c] = e_src[r & 1][c] if c > r else s_src[r][c & 1]
                elif kind == "104":
                    out[r][c] = w_src[r & 1][c] if c > r else n_src[r][c & 1]
                elif kind == "105":
                    out[r][c] = s_src[r][c & 1] if r + c < 3 else w_src[r & 1][c]
                elif kind == "106":
                    out[r][c] = e_src[r & 1][c] if r + c < 3 else n_src[r][c & 1]
                elif kind == "107":
                    out[r][c] = s_src[r][c & 1] if c > r else e_src[r & 1][c]
        return out

    c_diag = [get_solid(("diag", 0, i)) for i in range(4)] + [(walk_chars[6], False, False)]

    def diag_words(pal: int, hf: bool, vf: bool) -> list[str]:
        seq = list(reversed(c_diag)) if vf else list(c_diag)
        return [bd1._word_str(ch, pal, ch_hf ^ hf, ch_vf ^ vf) for ch, ch_hf, ch_vf in seq]

    classes: dict[str, list[str]] = {
        "034": ["$0973"],
        "071": ["$0973"],
        "001": _col_major_words(wn_ref, 5),
        "002": _col_major_words(ws_ref, 5),
        "061": _row_major_words(ww_ref, 5),
        "062": _row_major_words(we_ref, 5),
        "003": _col_major_words(wn_low, 4),
        "004": _col_major_words(ws_low, 4),
        "063": _row_major_words(ww_low, 4),
        "064": _row_major_words(we_low, 4),
    }
    for up_id, lo_id in zip(
        ("100", "101", "102", "103", "104", "105", "106", "107"),
        ("108", "109", "10A", "10B", "10C", "10D", "10E", "10F"),
    ):
        classes[up_id] = _col_major_words(corner_refs(up_id, sunken=False), 5)
        classes[lo_id] = _col_major_words(corner_refs(up_id, sunken=True), 4)

    classes["009"] = diag_words(5, False, False)
    classes["00A"] = diag_words(5, False, True)
    classes["00B"] = diag_words(5, True, False)
    classes["00C"] = diag_words(5, True, True)
    classes["00D"] = classes["009"]
    classes["00E"] = classes["00A"]
    classes["00F"] = classes["00B"]
    classes["010"] = classes["00C"]
    classes["011"] = diag_words(4, False, False)
    classes["012"] = diag_words(4, False, True)
    classes["013"] = diag_words(4, True, False)
    classes["014"] = diag_words(4, True, True)
    classes.update(_retag_decor_classes(rom))

    tile_types: dict[int, int] = {}
    for ch in solid_chars:
        tile_types[ch] = 0x01
    for ch in walk_chars:
        tile_types[ch] = 0x00
    for ch in ledge_ns_chars:
        tile_types[ch] = 0x28
    for ch in ledge_we_chars:
        tile_types[ch] = 0x2A

    lip_walk = {
        "n": [(walk_chars[0], False, False), (walk_chars[1], False, False)],
        "s": [(walk_chars[2], False, False), (walk_chars[3], False, False)],
        "w": [(walk_chars[4], False, False), (walk_chars[5], False, False)],
    }
    return {
        "classes": classes,
        "tile_types": tile_types,
        "solid_chars": solid_chars,
        "wall_targets": set(tile_types.keys()),
        "door_pool": free_pool[cursor:],
        "lip_walk": lip_walk,
    }


def _pack_oosg_extended_walls(
    rom: bytes,
    oosg_txt: Path,
    base_classes: dict[str, list[str]],
    wn: list[list[list[list[int]]]],
    ws: list[list[list[list[int]]]],
    ww: list[list[list[list[int]]]],
    free_pool: list[int],
    slots_3bpp: dict[int, list[list[list[int]]]],
    walk_overlap_chars: set[int],
    extra_solid_keep: set[int],
    upper_pal_new: int = 5,
    fix_unmapped_slot2: bool = False,
) -> dict[str, Any]:
    """Extend an existing OOSG Slot-1 12-class wall profile cleanly to 44 classes.

    Preserves the OOSG `.txt` sheet (`$EF`/`$EC`) 100% untouched by:
      - Keeping existing Slot-1 `$040..$07F` cells for straight/outer walls (`001/002/061/062/100..107`)
      - Replacing any corner walkable-lip char that collided with a solid outer wall cell
        via dedicated `tile_type=0x00` cells allocated from `free_pool`
      - Adding `009..014` diagonals, `003/004/063/064/108..10F` lower sunken walls (`$28/$2A`),
        `034/071`, and re-tagged `03A/03B/076/077/081/082`.
    """
    slot1_grid = sheet_codec.text_to_grid(oosg_txt.read_text(encoding="utf-8"))
    slot1_tiles = [
        [row[tx * 8 : (tx + 1) * 8] for row in slot1_grid[ty * 8 : (ty + 1) * 8]]
        for ty in range(4)
        for tx in range(16)
    ]

    walk_pos = {
        "001": {3, 7}, "002": {0, 4}, "061": {3, 7}, "062": {0, 4},
        "100": {15}, "101": {12}, "102": {3}, "103": {0},
        "104": {15}, "105": {12}, "106": {3}, "107": {0},
    }

    def parse_word(w: str) -> tuple[int, int, bool, bool]:
        val = int(w.lstrip("$"), 16)
        return val & 0x3FF, (val >> 10) & 7, bool(val & 0x4000), bool(val & 0x8000)

    def decode_slot1_tile(word_str: str) -> list[list[int]]:
        ch, _pal, hf, vf = parse_word(word_str)
        assert 0x40 <= ch < 0x80, f"Unexpected non-Slot-1 word {word_str}"
        t = [row[:] for row in slot1_tiles[ch - 0x40]]
        if hf:
            t = d6b._hflip_tile(t)
        if vf:
            t = d6b._vflip_tile(t)
        return t

    # Extract overlapping inner-corner tiles plus 4 diagonals & 1 walkable diag & 4 jumpable outer ledges (`$28/$2A`)
    floor_sample = [[[3] * 8 for _ in range(8)]]
    _, _, diags, _ = d6b._wall_motifs(wn, ws, ww, floor_sample[0])

    extra_solid = [diags[i] for i in range(4)]
    corner_walk_pairs = [
        ("100", 15, ("103", 0)),
        ("101", 12, ("102", 3)),
        ("104", 15, ("107", 0)),
        ("105", 12, ("106", 3)),
    ]
    extra_walk_diag = diags[4]
    ledge_ns_tiles = [wn[0][0], wn[0][1]]
    ledge_we_tiles = [ww[0][0], ww[1][0]]

    needed = len(extra_solid) + len(corner_walk_pairs) + 1 + 4 + (2 if fix_unmapped_slot2 else 0)
    assert needed <= len(free_pool), f"Need {needed} OOSG-ext cells, only {len(free_pool)} free"

    cursor = 0

    def alloc(tile: list[list[int]]) -> int:
        nonlocal cursor
        ch = free_pool[cursor]
        cursor += 1
        slots_3bpp[ch >> 6][ch & 0x3F] = [row[:] for row in tile]
        return ch

    diag_solid_chars = [alloc(t) for t in extra_solid]
    diag_walk_char = alloc(extra_walk_diag)
    ledge_ns_chars = [alloc(t) for t in ledge_ns_tiles]
    ledge_we_chars = [alloc(t) for t in ledge_we_tiles]

    classes: dict[str, list[str]] = {"034": ["$0973"], "071": ["$0973"]}
    tile_types: dict[int, int] = {}

    for cid in ("001", "002", "061", "062", "100", "101", "102", "103", "104", "105", "106", "107"):
        classes[cid] = list(base_classes[f"{int(cid, 16):03X}"])

    if fix_unmapped_slot2:
        # Replace legacy un-remapped Sheet $11 ($89..$8C) sandstone corner caps with smooth shaded miter tiles
        wt_conc_tile = [
            [1 if x + y < 3 else 2 for x in range(8)]
            for y in range(8)
        ]
        wt_conv_tile = [
            [1 if (x >= 5 and y >= 5) or (x + y >= 11) else 2 for x in range(8)]
            for y in range(8)
        ]
        wt_conc_ch = alloc(wt_conc_tile)
        wt_conv_ch = alloc(wt_conv_tile)
        classes["100"][15] = bd1._word_str(wt_conc_ch, upper_pal_new, False, False)
        classes["103"][0] = bd1._word_str(wt_conc_ch, upper_pal_new, True, True)
        classes["104"][15] = bd1._word_str(wt_conv_ch, upper_pal_new, False, False)
        classes["105"][3] = bd1._word_str(wt_conv_ch, upper_pal_new, False, True)
        classes["106"][12] = bd1._word_str(wt_conv_ch, upper_pal_new, True, False)
        classes["107"][0] = bd1._word_str(wt_conv_ch, upper_pal_new, True, True)
        tile_types[wt_conc_ch] = 0x00
        tile_types[wt_conv_ch] = 0x01

    # Seed tile_types (walkable for non-overlapping inner rim incl. Slot-3 $CD..$D1, solid for Slot-1 walls)
    ef_solid: set[int] = set(extra_solid_keep)
    ef_walk: set[int] = set()
    for cid in ("001", "002", "061", "062", "100", "101", "102", "103", "104", "105", "106", "107"):
        for idx, w in enumerate(classes[cid]):
            ch, _pal, _hf, _vf = parse_word(w)
            if idx in walk_pos[cid]:
                if ch not in walk_overlap_chars:
                    ef_walk.add(ch)
            elif 0x40 <= ch < 0x80:
                ef_solid.add(ch)

    # Replace any overlapping walkable corner positions with fresh Slot-0/2/3 walkable cells
    for c_a, i_a, (c_b, i_b) in corner_walk_pairs:
        ch_a, _, _hf_a, _vf_a = parse_word(classes[c_a][i_a])
        ch_b, _, _hf_b, _vf_b = parse_word(classes[c_b][i_b])
        if ((0x40 <= ch_a < 0x80 and ch_a in walk_overlap_chars) or
                (0x40 <= ch_b < 0x80 and ch_b in walk_overlap_chars)):
            src_word = classes[c_a][i_a] if 0x40 <= ch_a < 0x80 else classes[c_b][i_b]
            base_tile = decode_slot1_tile(src_word)
            # Pairs (100,103), (101,102), (104,107), (105,106) are diagonally opposite (hvflip!)
            if 0x40 <= ch_a < 0x80:
                new_ch = alloc(base_tile)
                classes[c_a][i_a] = bd1._word_str(new_ch, upper_pal_new, False, False)
                classes[c_b][i_b] = bd1._word_str(new_ch, upper_pal_new, True, True)
            else:
                new_ch = alloc(base_tile)
                classes[c_b][i_b] = bd1._word_str(new_ch, upper_pal_new, False, False)
                classes[c_a][i_a] = bd1._word_str(new_ch, upper_pal_new, True, True)
            tile_types[new_ch] = 0x00

    for ch in ef_solid:
        tile_types[ch] = 0x01
    for ch in ef_walk:
        if ch not in ef_solid:
            tile_types[ch] = 0x00
    for ch in diag_solid_chars:
        tile_types[ch] = 0x01
    tile_types[diag_walk_char] = 0x00
    for ch in ledge_ns_chars:
        tile_types[ch] = 0x28
    for ch in ledge_we_chars:
        tile_types[ch] = 0x2A

    def recolor_pal4(words: list[str], outer_indices: dict[int, tuple[int, bool, bool]] | None = None) -> list[str]:
        out: list[str] = []
        for idx, w in enumerate(words):
            if outer_indices and idx in outer_indices:
                ch, hf, vf = outer_indices[idx]
            else:
                ch, _pal, hf, vf = parse_word(w)
            out.append(bd1._word_str(ch, 4, hf, vf))
        return out

    # Sunken lower walls (003/004/063/064/108..10F): substitute jumpable ledges on outer rims
    classes["003"] = recolor_pal4(
        classes["001"],
        {0: (ledge_ns_chars[0], False, False), 4: (ledge_ns_chars[1], False, False)},
    )
    classes["004"] = recolor_pal4(
        classes["002"],
        {3: (ledge_ns_chars[0], False, True), 7: (ledge_ns_chars[1], False, True)},
    )
    classes["063"] = recolor_pal4(
        classes["061"],
        {0: (ledge_we_chars[0], False, False), 4: (ledge_we_chars[1], False, False)},
    )
    classes["064"] = recolor_pal4(
        classes["062"],
        {3: (ledge_we_chars[0], True, False), 7: (ledge_we_chars[1], True, False)},
    )

    lower_outer_map = {
        "108": {0: (ledge_we_chars[0], False, False), 1: (ledge_we_chars[1], False, False), 2: (ledge_we_chars[0], False, False), 3: (ledge_we_chars[1], False, False),
                4: (ledge_ns_chars[1], False, False), 8: (ledge_ns_chars[0], False, False), 12: (ledge_ns_chars[1], False, False)},
        "109": {0: (ledge_we_chars[0], False, False), 1: (ledge_we_chars[1], False, False), 2: (ledge_we_chars[0], False, False), 3: (ledge_we_chars[1], False, False),
                7: (ledge_ns_chars[1], False, True), 11: (ledge_ns_chars[0], False, True), 15: (ledge_ns_chars[1], False, True)},
        "10A": {0: (ledge_ns_chars[0], False, False), 4: (ledge_ns_chars[1], False, False), 8: (ledge_ns_chars[0], False, False),
                12: (ledge_ns_chars[1], False, False), 13: (ledge_we_chars[1], True, False), 14: (ledge_we_chars[0], True, False), 15: (ledge_we_chars[1], True, False)},
        "10B": {3: (ledge_ns_chars[0], False, True), 7: (ledge_ns_chars[1], False, True), 11: (ledge_ns_chars[0], False, True),
                12: (ledge_we_chars[0], True, False), 13: (ledge_we_chars[1], True, False), 14: (ledge_we_chars[0], True, False), 15: (ledge_we_chars[1], True, False)},
        "10C": {},
        "10D": {},
        "10E": {},
        "10F": {},
    }
    for up_id, lo_id in zip(
        ("100", "101", "102", "103", "104", "105", "106", "107"),
        ("108", "109", "10A", "10B", "10C", "10D", "10E", "10F"),
    ):
        classes[lo_id] = recolor_pal4(classes[up_id], lower_outer_map[lo_id])

    c_diag = [(c, False, False) for c in diag_solid_chars] + [(diag_walk_char, False, False)]

    def diag_words(pal: int, hf: bool, vf: bool) -> list[str]:
        seq = list(reversed(c_diag)) if vf else list(c_diag)
        return [bd1._word_str(ch, pal, ch_hf ^ hf, ch_vf ^ vf) for ch, ch_hf, ch_vf in seq]

    classes["009"] = diag_words(upper_pal_new, False, False)
    classes["00A"] = diag_words(upper_pal_new, False, True)
    classes["00B"] = diag_words(upper_pal_new, True, False)
    classes["00C"] = diag_words(upper_pal_new, True, True)
    classes["00D"] = classes["009"]
    classes["00E"] = classes["00A"]
    classes["00F"] = classes["00B"]
    classes["010"] = classes["00C"]
    classes["011"] = diag_words(4, False, False)
    classes["012"] = diag_words(4, False, True)
    classes["013"] = diag_words(4, True, False)
    classes["014"] = diag_words(4, True, True)
    classes.update(_retag_decor_classes(rom))

    # Build lip_walk using Slot-1's clean walkable inner wall chars (for Bombable/Grandexit lips)
    def slot1_pair(cid: str, idx0: int, idx1: int) -> list[tuple[int, bool, bool]]:
        ch0, _, hf0, vf0 = parse_word(classes[cid][idx0])
        ch1, _, hf1, vf1 = parse_word(classes[cid][idx1])
        return [(ch0, hf0, vf0), (ch1, hf1, vf1)]

    lip_walk = {
        "n": slot1_pair("001", 3, 7),
        "s": slot1_pair("002", 0, 4),
        "w": slot1_pair("061", 3, 7),
    }

    # Pre-seed existing Slot-1 solid wall chars (`<= $07F`) so Grandexit_S flanking reuses VRAM Slot 1!
    used_slot1_solid_idx = sorted(c - 0x40 for c in ef_solid if 0x40 <= c < 0x80)
    return {
        "classes": classes,
        "tile_types": tile_types,
        "solid_chars": [0x40 + i for i in used_slot1_solid_idx],
        "solid_tiles_for_reuse": [slot1_tiles[i] for i in used_slot1_solid_idx],
        "wall_targets": {c for c in tile_types if (c >> 6) != 1},
        "door_pool": free_pool[cursor:],
        "lip_walk": lip_walk,
    }


def _emit_dfr1_bundle(
    *,
    kit_name: str,
    prefix: str,
    df_basename: str,
    room_styles: list[str],
    stream_bank: str,
    org_snes: int,
    end_snes: int,
    stamps: dict[str, tuple[list[list[list[list[int]] | None]], Any, str]],
    lip_walk: dict[str, list[tuple[int, bool, bool]]],
    initial_solid_chars: list[int],
    initial_solid_tiles: list[list[list[int]]],
    free_door_pool: list[int],
    slots_3bpp: dict[int, list[list[list[int]]]],
    fallback_pal5_to_pal2: bool = False,
    shared_first_to_slot2: bool = False,
) -> tuple[set[int], dict[str, str], str]:
    """Deduplicate 25 DFR1 stamps into `free_door_pool` and emit JSON + ASM cleanly."""
    lip_bindings: dict[tuple[str, int, int], tuple[int, bool, bool]] = {}
    for c in range(6):
        lip_bindings[("Sealed_N", 3, c)] = lip_walk["n"][c & 1]
        lip_bindings[("Blasted_N", 3, c)] = lip_walk["n"][c & 1]
        lip_bindings[("Sealed_S", 0, c)] = lip_walk["s"][c & 1]
        lip_bindings[("Blasted_S", 0, c)] = lip_walk["s"][c & 1]
    for r in range(6):
        ch_w, hf_w, vf_w = lip_walk["w"][r & 1]
        lip_bindings[("Sealed_W", r, 3)] = (ch_w, hf_w, vf_w)
        lip_bindings[("Blasted_W", r, 3)] = (ch_w, hf_w, vf_w)
        lip_bindings[("Sealed_E", r, 0)] = (ch_w, not hf_w, vf_w)
        lip_bindings[("Blasted_E", r, 0)] = (ch_w, not hf_w, vf_w)
    for c in (0, 1, 8, 9):
        lip_bindings[("Grandexit_S", 2, c)] = lip_walk["s"][c & 1]

    fixed_words = dict(d6b.D6_FIXED_STAIR_WORDS)
    pos_pal5: list[tuple[str, int, int, list[list[int]]]] = []
    pos_shared: list[tuple[str, int, int, list[list[int]]]] = []
    pos_overflow: list[tuple[str, int, int, list[list[int]]]] = []
    for name, (grid, pal_spec, _face) in stamps.items():
        for r, row in enumerate(grid):
            for c, tile in enumerate(row):
                if (name, r, c) in fixed_words or (name, r, c) in lip_bindings or tile is None:
                    continue
                pal_v = pal_spec[r][c] if isinstance(pal_spec, list) else int(pal_spec)
                if pal_v == 5:
                    pos_pal5.append((name, r, c, tile))
                elif name.startswith(("Passage_", "Shutter_", "Stair")):
                    pos_shared.append((name, r, c, tile))
                else:
                    pos_overflow.append((name, r, c, tile))

    # Allocate Pal-5 wall/sealed/blasted center tiles strictly into Slots 1/3 (HI half -> Pal 5 HI) first!
    hi_pool = [c for c in free_door_pool if (c >> 6) in (1, 3)]
    slot2_pool = [c for c in free_door_pool if (c >> 6) == 2]
    slot0_pool = [c for c in free_door_pool if (c >> 6) == 0]
    lo_pool = [c for c in free_door_pool if (c >> 6) in (0, 2)]

    cur_seq = list(initial_solid_chars)
    cur_tiles = list(initial_solid_tiles)
    alloc_all: list[int] = []
    used_door_set: set[int] = set()
    lookup = dict(lip_bindings)

    def _alloc_batch(
        items: list[tuple[str, int, int, list[list[int]]]],
        pref_order: list[int],
        label: str,
    ) -> None:
        nonlocal cur_seq, cur_tiles
        avail = [c for c in pref_order if c not in used_door_set]
        u_res, refs = mcgfx.deduplicate_tiles_with_flips(
            [t for _, _, _, t in items],
            initial_tiles=cur_tiles,
        )
        new_tiles = u_res[len(cur_tiles):]
        assert len(new_tiles) <= len(avail), (
            f"{kit_name}: Need {len(new_tiles)} {label} cells, only {len(avail)} free"
        )
        batch_alloc = avail[:len(new_tiles)]
        for ch, tile in zip(batch_alloc, new_tiles):
            slots_3bpp[ch >> 6][ch & 0x3F] = [row[:] for row in tile]
        used_door_set.update(batch_alloc)
        alloc_all.extend(batch_alloc)
        cur_seq = cur_seq + batch_alloc
        cur_tiles = cur_tiles + new_tiles
        for (nm, rr, cc, _), (idx, hf, vf) in zip(items, refs):
            lookup[(nm, rr, cc)] = (cur_seq[idx], hf, vf)

    if shared_first_to_slot2:
        # D7: Reserve hi_pool (Slots 1/3) for Pal-5 Sealed/Blasted FIRST so zero cream Pal-2 bleed occurs,
        # then pack Passage/Shutter/Stair strictly inside shared Slots 1..3 (>= 0x40), overflow to Slot 0!
        _alloc_batch(pos_pal5, hi_pool, "D7 Pal-5 door")
        _alloc_batch(pos_shared, slot2_pool + hi_pool, "D7 shared door")
        _alloc_batch(pos_overflow, free_door_pool, "overflow door")
    else:
        _alloc_batch(pos_pal5, hi_pool + lo_pool, "Pal-5 door")
        _alloc_batch(pos_shared + pos_overflow, free_door_pool, "DFR1 door")

    door_alloc = alloc_all

    stamps_json: dict[str, Any] = {}
    asm_lines = [
        f"; Generated {kit_name} 4-tile MC DFR1 patterns & lookup.",
        f"; Strictly isolated inside Bank 0x{org_snes >> 16:02X} (${org_snes:06X}..${end_snes - 1:06X}).",
        "",
        "pushpc",
        f"org ${org_snes:06X} ; @manifest-org-bank=0x{org_snes >> 16:02X}",
        "",
    ]
    for name, (grid, pal_spec, face) in stamps.items():
        h, w = len(grid), len(grid[0])
        words: list[int] = []
        for r in range(h):
            for c in range(w):
                fw = fixed_words.get((name, r, c))
                if fw is not None:
                    words.append(fw)
                    continue
                if grid[r][c] is None:
                    words.append(0xFFFF)
                    continue
                ch, hf, vf = lookup[(name, r, c)]
                pal = pal_spec[r][c] if isinstance(pal_spec, list) else int(pal_spec)
                if fallback_pal5_to_pal2 and pal == 5 and (ch >> 6) in (0, 2):
                    pal = 2
                prio = (
                    (face == "N" and r == 0)
                    or (face == "S" and r == h - 1)
                    or (face in ("W", "E") and r in (0, h - 1))
                )
                words.append(bd1._tile_word(ch, pal, hf, vf, prio))
        sym = f"{prefix}Art_{name}"
        stamps_json[sym] = {"width": w, "height": h, "words": [f"{wd:04X}" for wd in words]}
        asm_lines.append(f"{sym}:")
        for r in range(h):
            asm_lines.append("  dw " + ", ".join(f"${words[r * w + c]:04X}" for c in range(w)))

    native_patterns = {
        off: f"{prefix}Art_{sname}"
        for off, sname in sorted(WAVE2A_DFR1_OFFSETS.items(), key=lambda kv: int(kv[0], 16))
    }
    asm_lines.append(f"{prefix}Door_PatternLookup:")
    for off, sym in native_patterns.items():
        asm_lines.append(f"  dw ${off}, {sym}")
    asm_lines.append("  dw $FFFF")
    asm_lines.append("")
    asm_lines.append(
        f'assert pc() <= ${end_snes:06X}, "{kit_name} DFR1 patterns exceeded '
        f'${org_snes:06X}-${end_snes - 1:06X}"'
    )
    asm_lines.append("pullpc")

    mc_dir = REPO / f"Dungeons/Data/mc_kits/{kit_name}"
    mc_dir.mkdir(parents=True, exist_ok=True)
    df_json_rel = f"Dungeons/Data/mc_kits/{kit_name}/{df_basename}_door_frames.json"
    df_asm_rel = f"Dungeons/Data/mc_kits/{kit_name}/{df_basename}_door_patterns.asm"
    df_doc = {
        "format_version": 1,
        "material": kit_name,
        "room_styles": room_styles,
        "placement": "native_door",
        "coordinate_unit": "tile8",
        "floor_word": "FFFF",
        "regular_faces": {
            "N": {"origin": [-1, 0], "size": [6, 4], "floor_sample": [0, 2]},
            "S": {"origin": [-1, 0], "size": [6, 4], "floor_sample": [0, -2]},
            "W": {"origin": [0, -1], "size": [4, 6], "floor_sample": [2, 0]},
            "E": {"origin": [0, -1], "size": [4, 6], "floor_sample": [-2, 0]},
        },
        **({"south_fancy_exit": {
            "door_type": "0A",
            "stamp": f"{prefix}Art_Grandexit_S",
            "origin": [-3, -2],
            "size": [10, 6],
        }} if "Grandexit_S" in stamps else {}),
        "native_patterns": native_patterns,
        "stamps": stamps_json,
    }
    (REPO / df_json_rel).write_text(json.dumps(df_doc, indent=1) + "\n", encoding="utf-8")
    (REPO / df_asm_rel).write_text("\n".join(asm_lines) + "\n", encoding="utf-8")

    edf = REPO / "Dungeons/estate_door_frames.asm"
    edf_txt = edf.read_text(encoding="utf-8")
    inc_line = f'incsrc "{df_asm_rel}"'
    if inc_line not in edf_txt:
        edf.write_text(edf_txt.rstrip() + "\n" + inc_line + "\n", encoding="utf-8")

    door_frames_meta = {
        "pattern_lookup": f"Oracle_{prefix}Door_PatternLookup",
        # No Grandexit_S stamp -> null: the native obj2656 fancy exit draws.
        "grand_exit_s": f"Oracle_{prefix}Art_Grandexit_S" if "Grandexit_S" in stamps else None,
        "stair_up_n": f"Oracle_{prefix}Art_StairUp_N",
        "stair_down_n": f"Oracle_{prefix}Art_StairDown_N",
        "json": df_json_rel,
    }
    return set(door_alloc), door_frames_meta, df_json_rel


def _assemble_bomb_and_grand(
    wn: list[list[list[list[int]]]],
    ws: list[list[list[list[int]]]],
    ww: list[list[list[list[int]]]],
    key_n: list[list[list[list[int]]]],
    key_s: list[list[list[list[int]]]],
    key_w: list[list[list[list[int]]]],
    bk_n_center: list[list[list[list[int]]]],
    bk_s_center: list[list[list[list[int]]]],
    sh_n_center: list[list[list[list[int]]]],
    sh_s_center: list[list[list[list[int]]]],
    sh_w_center: list[list[list[list[int]]]],
    ge_center: list[list[list[list[int]]]],
) -> dict[str, tuple[list[list[list[list[int]] | None]], Any, str]]:
    """Assemble the complete canonical 25-stamp un-clipped DFR1 family."""
    we = [[d6b._hflip_tile(t) for t in reversed(row)] for row in ww]
    key_e = [[d6b._hflip_tile(t) for t in reversed(row)] for row in key_w]

    passage_n = [[d6b._clone_tile(t) for t in row] for row in key_n]
    passage_s = [[d6b._clone_tile(t) for t in row] for row in key_s]
    passage_w = [[d6b._clone_tile(t) for t in row] for row in key_w]
    for c in (2, 3):
        passage_n[2][c] = None
        passage_n[3][c] = None
        passage_s[0][c] = None
        passage_s[1][c] = None
    for r in (2, 3):
        passage_w[r][2] = None
        passage_w[r][3] = None
    passage_e = [[None if t is None else d6b._hflip_tile(t) for t in reversed(row)] for row in passage_w]

    bigkey_n = [[d6b._clone_tile(t) for t in row] for row in key_n]
    for r in range(2):
        for c in range(2):
            bigkey_n[2 + r][2 + c] = d6b._clone_tile(bk_n_center[r][c])

    bigkey_s = [[d6b._clone_tile(t) for t in row] for row in key_s]
    for r in range(2):
        for c in range(2):
            bigkey_s[r][2 + c] = d6b._clone_tile(bk_s_center[r][c])
    for c in (2, 3):
        bigkey_s[0][c][0] = key_s[0][c][0][:]
        bigkey_s[0][c][1] = key_s[0][c][1][:]

    shutter_n = [[d6b._clone_tile(t) for t in row] for row in key_n]
    shutter_s = [[d6b._clone_tile(t) for t in row] for row in key_s]
    shutter_w = [[d6b._clone_tile(t) for t in row] for row in key_w]
    for r in range(2):
        for c in range(2):
            shutter_n[2 + r][2 + c] = d6b._clone_tile(sh_n_center[r][c])
            shutter_s[r][2 + c] = d6b._clone_tile(sh_s_center[r][c])
            shutter_w[2 + r][2 + c] = d6b._clone_tile(sh_w_center[r][c])
    shutter_e = [[d6b._hflip_tile(t) for t in reversed(row)] for row in shutter_w]

    stair_up = [[d6b._clone_tile(t) for t in row] for row in passage_n]
    stair_down = [[d6b._clone_tile(t) for t in row] for row in passage_n]
    for r in (2, 3):
        for c in (2, 3):
            stair_up[r][c] = None
            stair_down[r][c] = None

    bg_n = [[d6b._clone_tile(wn[r][c & 1]) for c in range(6)] for r in range(4)]
    bg_s = [[d6b._clone_tile(ws[r][c & 1]) for c in range(6)] for r in range(4)]
    bg_w = [[d6b._clone_tile(ww[r & 1][c]) for c in range(4)] for r in range(6)]
    bg_e = [[d6b._clone_tile(we[r & 1][c]) for c in range(4)] for r in range(6)]

    cr_tl = [(5, 3), (6, 4), (4, 5), (7, 5), (5, 6), (6, 7), (4, 7)]
    cr_tr = [(2, 3), (1, 4), (3, 5), (0, 5), (2, 6), (1, 7), (3, 7)]
    cr_bl = [(6, 0), (5, 1), (4, 2), (6, 2), (3, 3), (5, 4), (4, 5)]
    cr_br = [(1, 0), (2, 1), (3, 2), (1, 2), (4, 3), (2, 4), (3, 5)]

    sealed_n = [[d6b._clone_tile(t) for t in row] for row in bg_n]
    sealed_n[1][2] = d6b._paint_cracks(bg_n[1][2], cr_tl)
    sealed_n[1][3] = d6b._paint_cracks(bg_n[1][3], cr_tr)
    sealed_n[2][2] = d6b._paint_cracks(bg_n[2][2], cr_bl)
    sealed_n[2][3] = d6b._paint_cracks(bg_n[2][3], cr_br)

    sealed_s = [[d6b._clone_tile(t) for t in row] for row in bg_s]
    sealed_s[1][2] = d6b._paint_cracks(bg_s[1][2], cr_tl)
    sealed_s[1][3] = d6b._paint_cracks(bg_s[1][3], cr_tr)
    sealed_s[2][2] = d6b._paint_cracks(bg_s[2][2], cr_bl)
    sealed_s[2][3] = d6b._paint_cracks(bg_s[2][3], cr_br)

    sealed_w = [[d6b._clone_tile(t) for t in row] for row in bg_w]
    sealed_w[2][1] = d6b._paint_cracks(bg_w[2][1], cr_tl)
    sealed_w[2][2] = d6b._paint_cracks(bg_w[2][2], cr_tr)
    sealed_w[3][1] = d6b._paint_cracks(bg_w[3][1], cr_bl)
    sealed_w[3][2] = d6b._paint_cracks(bg_w[3][2], cr_br)
    sealed_e = [[d6b._hflip_tile(t) for t in reversed(row)] for row in sealed_w]

    grand_s: list[list[list[list[int]] | None]] = [[None for _ in range(10)] for _ in range(6)]
    grand_pal_grid: list[list[int]] = [[2 for _ in range(10)] for _ in range(6)]
    for r in range(4):
        for c in (0, 1):
            grand_s[2 + r][c] = d6b._clone_tile(ws[r][c & 1])
            grand_pal_grid[2 + r][c] = 5
        for c in range(6):
            grand_s[2 + r][2 + c] = d6b._clone_tile(ge_center[r][c])
            grand_pal_grid[2 + r][2 + c] = 2
        for c in (8, 9):
            grand_s[2 + r][c] = d6b._clone_tile(ws[r][c & 1])
            grand_pal_grid[2 + r][c] = 5

    return {
        "Passage_N": (passage_n, 2, "N"),
        "Passage_S": (passage_s, 2, "S"),
        "Passage_W": (passage_w, 2, "W"),
        "Passage_E": (passage_e, 2, "E"),
        "Shutter_N": (shutter_n, 2, "N"),
        "Shutter_S": (shutter_s, 2, "S"),
        "Shutter_W": (shutter_w, 2, "W"),
        "Shutter_E": (shutter_e, 2, "E"),
        "StairUp_N": (stair_up, 2, "N"),
        "StairDown_N": (stair_down, 2, "N"),
        "Key_N": (key_n, 2, "N"),
        "Key_S": (key_s, 2, "S"),
        "Key_W": (key_w, 2, "W"),
        "Key_E": (key_e, 2, "E"),
        "Bigkey_N": (bigkey_n, 2, "N"),
        "Bigkey_S": (bigkey_s, 2, "S"),
        "Sealed_N": (sealed_n, 5, "N"),
        "Sealed_S": (sealed_s, 5, "S"),
        "Blasted_N": (d6b._carve_blast_hole(bg_n, "N"), 5, "N"),
        "Blasted_S": (d6b._carve_blast_hole(bg_s, "S"), 5, "S"),
        "Sealed_W": (sealed_w, 5, "W"),
        "Sealed_E": (sealed_e, 5, "E"),
        "Blasted_W": (d6b._carve_blast_hole(bg_w, "W"), 5, "W"),
        "Blasted_E": (d6b._carve_blast_hole(bg_e, "E"), 5, "E"),
        "Grandexit_S": (grand_s, grand_pal_grid, "S"),
    }


def _preserve_outer_door_corners(
    stamps: dict[str, tuple[list[list[list[list[int]] | None]], Any, str]],
) -> None:
    """Preserve outer wall coping corners via $FFFF (`None`) on 6x4 / 4x6 DFR1 frames."""
    for dname, (grid, _pal, face) in stamps.items():
        if not dname.startswith(("Passage_", "Key_", "Bigkey_", "Shutter_")):
            continue
        if face == "N":
            grid[0][0] = None
            grid[0][5] = None
        elif face == "S":
            grid[3][0] = None
            grid[3][5] = None
        elif face == "W":
            grid[0][0] = None
            grid[5][0] = None
        elif face == "E":
            grid[0][3] = None
            grid[5][3] = None


def _fill_passage_openings_dark(
    stamps: dict[str, tuple[list[list[list[list[int]] | None]], Any, str]],
    *,
    color: int = 1,
    pal: int = 2,
) -> None:
    """Fill the open middle of Passage_* frames with one solid dark cell.

    `None` there is drawn as sampled room floor, so the doorway read as floor
    instead of the dark passage native doors show. The outer coping corners
    (`_preserve_outer_door_corners`) stay `None`.
    """
    dark = [[color] * 8 for _ in range(8)]
    for dname, (grid, pal_spec, _face) in stamps.items():
        if not dname.startswith("Passage_"):
            continue
        h, w = len(grid), len(grid[0])
        for r in range(h):
            for c in range(w):
                if grid[r][c] is not None or (r in (0, h - 1) and c in (0, w - 1)):
                    continue
                grid[r][c] = [row[:] for row in dark]
                if isinstance(pal_spec, list):
                    pal_spec[r][c] = pal


def _extract_oosg_straight_walls(
    base_classes: dict[str, list[str]],
    oosg_txt: Path,
) -> tuple[list[list[list[list[int]]]], list[list[list[list[int]]]], list[list[list[list[int]]]]]:
    """Decode OOSG Slot-1 `001` (wn), `002` (ws), `061` (ww) directly for exact door wall matching."""
    grid = sheet_codec.text_to_grid(oosg_txt.read_text(encoding="utf-8"))
    tiles = [
        [row[tx * 8 : (tx + 1) * 8] for row in grid[ty * 8 : (ty + 1) * 8]]
        for ty in range(4)
        for tx in range(16)
    ]

    def dec(w: str) -> list[list[int]]:
        v = int(w.lstrip("$"), 16)
        ch, hf, vf = v & 0x3FF, bool(v & 0x4000), bool(v & 0x8000)
        assert 0x40 <= ch < 0x80, f"Expected Slot-1 OOSG word, got {w}"
        t = [row[:] for row in tiles[ch - 0x40]]
        if hf:
            t = d6b._hflip_tile(t)
        if vf:
            t = d6b._vflip_tile(t)
        return t

    w001 = [dec(w) for w in base_classes["001"]]
    w002 = [dec(w) for w in base_classes["002"]]
    w061 = [dec(w) for w in base_classes["061"]]
    wn = [[w001[c * 4 + r] for c in range(2)] for r in range(4)]
    ws = [[w002[c * 4 + r] for c in range(2)] for r in range(4)]
    ww = [[w061[r * 4 + c] for c in range(4)] for r in range(2)]
    return wn, ws, ww


def _build_timber_diagonals() -> list[list[list[int]]]:
    """Build smooth 45-degree 5-tile ship-hull diagonals (`009..014`) with transparent outer void."""
    tiles: list[list[list[int]]] = []
    for tile_idx in range(5):
        tile = [[0] * 8 for _ in range(8)]
        y_off = tile_idx * 8
        for py in range(8):
            y = y_off + py
            for x in range(8):
                depth = x + y
                if y < 32:
                    if depth < 5:
                        v = 1
                    elif depth == 5:
                        v = 1
                    elif depth in (6, 7):
                        v = 6
                    elif depth == 8:
                        v = 5
                    elif depth == 9:
                        v = 2
                    elif depth < 29:
                        # Angled hull beams parallel to 45-deg edge with subtle diagonal rib seams
                        rel = depth - 10
                        band = rel % 5
                        rib = ((x - y) & 7) == 0
                        if band == 4:
                            v = 2
                        elif band == 0:
                            v = 4 if not rib else 3
                        else:
                            v = 3 if not rib else 2
                    elif depth == 29:
                        v = 2
                    elif depth in (30, 31):
                        v = 1
                    else:
                        v = 2
                else:
                    # Walkable tile `4` (tile_type=0x00): soft shadow border blending into deck floor
                    if depth <= 32:
                        v = 1
                    elif depth <= 34:
                        v = 2
                    else:
                        v = 3
                tile[py][x] = v
        tiles.append(tile)
    return tiles


def _patch_ship_sealed_and_blasted(
    stamps: dict[str, tuple[list[list[list[list[int]] | None]], Any, str]],
    wn: list[list[list[list[int]]]],
    ws: list[list[list[list[int]]]],
    ww: list[list[list[list[int]]]],
) -> None:
    """Replace D7 Sealed/Blasted with symmetric timber fissures and dark wood-framed breaches."""
    we = [[d6b._hflip_tile(t) for t in reversed(row)] for row in ww]

    bg_n = [[d6b._clone_tile(wn[r][c & 1]) for c in range(6)] for r in range(4)]
    bg_s = [[d6b._clone_tile(ws[r][c & 1]) for c in range(6)] for r in range(4)]
    bg_w = [[d6b._clone_tile(ww[r & 1][c]) for c in range(4)] for r in range(6)]
    bg_e = [[d6b._clone_tile(we[r & 1][c]) for c in range(4)] for r in range(6)]

    # Crisp symmetric crack seam for Sealed_* (`cols 2..3` N/S, `rows 2..3` W/E)
    def carve_ns_crack(grid: list[list[list[list[int]]]], base_rows: tuple[int, int]) -> list[list[list[list[int]]]]:
        out = [[d6b._clone_tile(t) for t in row] for row in grid]
        for rr in base_rows:
            t_l = out[rr][2]
            for py in range(8):
                cx = 6 if (py & 3) in (0, 3) else 5
                if 0 <= cx < 8:
                    t_l[py][cx] = 1
                if cx + 1 < 8:
                    t_l[py][cx + 1] = 2
            out[rr][3] = d6b._hflip_tile(t_l)
        return out

    def carve_we_crack(grid: list[list[list[list[int]]]]) -> list[list[list[list[int]]]]:
        out = [[d6b._clone_tile(t) for t in row] for row in grid]
        for cc in (1, 2):
            t_t = out[2][cc]
            for px in range(8):
                cy = 6 if (px & 3) in (0, 3) else 5
                t_t[cy][px] = 1
                if cy + 1 < 8:
                    t_t[cy + 1][px] = 2
            out[3][cc] = d6b._vflip_tile(t_t)
        return out

    def carve_ns_breach(grid: list[list[list[list[int]]]], is_south: bool) -> list[list[list[list[int]] | None]]:
        out: list[list[list[list[int]] | None]] = [[d6b._clone_tile(t) for t in row] for row in grid]
        rows_b = (1, 2)
        for rr in rows_b:
            # Draw left half in col 2 (`x=0..7`, x=7 is exact room doorway axis), mirror hflip into col 3!
            t_l = d6b._clone_tile(out[rr][2])
            for py in range(8):
                gy = rr * 8 + py
                dist_edge = (23 - gy) if is_south else (gy - 8)
                # Arch starts curving cleanly at dist_edge 0..4, then opens straight down through doorway
                half_w = 4 if dist_edge <= 0 else (5 if dist_edge <= 2 else 6)
                for px in range(8):
                    dx = 7 - px  # 0 at doorway center -> 7 at left edge of col 2
                    if dx < half_w - 1 and dist_edge >= 1:
                        t_l[py][px] = 1
                    elif dx == half_w - 1 or (dist_edge == 0 and dx < half_w):
                        t_l[py][px] = 2
                    elif dx == half_w and dist_edge >= 0:
                        t_l[py][px] = min(4, max(2, t_l[py][px]))
            out[rr][2] = t_l
            out[rr][3] = d6b._hflip_tile(t_l)
        throat_r = 0 if is_south else 3
        out[throat_r][2] = None
        out[throat_r][3] = None
        return out

    def carve_w_breach(grid: list[list[list[list[int]]]]) -> list[list[list[list[int]] | None]]:
        out: list[list[list[list[int]] | None]] = [[d6b._clone_tile(t) for t in row] for row in grid]
        for cc in (1, 2):
            t_t = d6b._clone_tile(out[2][cc])
            for px in range(8):
                gx = cc * 8 + px
                dist_edge = gx - 8
                half_h = 4 if dist_edge <= 0 else (5 if dist_edge <= 2 else 6)
                for py in range(8):
                    dy = 7 - py  # 0 at center axis -> 7 at top of row 2
                    if dy < half_h - 1 and dist_edge >= 1:
                        t_t[py][px] = 1
                    elif dy == half_h - 1 or (dist_edge == 0 and dy < half_h):
                        t_t[py][px] = 2
                    elif dy == half_h and dist_edge >= 0:
                        t_t[py][px] = min(4, max(2, t_t[py][px]))
            out[2][cc] = t_t
            out[3][cc] = d6b._vflip_tile(t_t)
        out[2][3] = None
        out[3][3] = None
        return out

    sealed_w = carve_we_crack(bg_w)
    sealed_e = [[d6b._hflip_tile(t) for t in reversed(row)] for row in sealed_w]
    blasted_w = carve_w_breach(bg_w)
    blasted_e = [[None if t is None else d6b._hflip_tile(t) for t in reversed(row)] for row in blasted_w]

    stamps["Sealed_N"] = (carve_ns_crack(bg_n, (1, 2)), 5, "N")
    stamps["Sealed_S"] = (carve_ns_crack(bg_s, (1, 2)), 5, "S")
    stamps["Sealed_W"] = (sealed_w, 5, "W")
    stamps["Sealed_E"] = (sealed_e, 5, "E")
    stamps["Blasted_N"] = (carve_ns_breach(bg_n, False), 5, "N")
    stamps["Blasted_S"] = (carve_ns_breach(bg_s, True), 5, "S")
    stamps["Blasted_W"] = (blasted_w, 5, "W")
    stamps["Blasted_E"] = (blasted_e, 5, "E")


def _emit_sheet_files(
    kit_name: str,
    slots_3bpp: dict[int, list[list[list[int]]]],
    slots_base: list[int],
    emit_slots: tuple[int, ...],
) -> list[dict[str, Any]]:
    sheets_meta: list[dict[str, Any]] = []
    for sl in emit_slots:
        txt = mck.tiles_to_txt(slots_3bpp[sl])
        raw = bytes(sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(txt)))
        assert raw == mck.tiles_to_3bpp_bytes(slots_3bpp[sl])
        src_name = f"{kit_name}.slot{sl}.txt"
        (gwp.KITS_DIR / src_name).write_text(txt, encoding="utf-8")
        sheets_meta.append({
            "slot": sl,
            "sheet": None,
            "remap_from": f"0x{slots_base[sl]:02X}",
            "copy_of": f"0x{slots_base[sl]:02X}",
            "source": src_name,
            "decoded_sha256": hashlib.sha256(raw).hexdigest(),
        })
    return sheets_meta


def _register_editable_4page(
    *,
    asset_id: str,
    label: str,
    slots_3bpp: dict[int, list[list[list[int]]]],
    page_slots: tuple[int, ...],
    page_labels: list[dict[str, Any]],
    wall_words: list[str],
    door_words: list[str],
    sunken_words: list[str],
    dma_budget: str,
) -> None:
    edit_rel = f"Data/graphics/editable/mc_kits/{asset_id}"
    edit_dir = REPO / edit_rel
    edit_dir.mkdir(parents=True, exist_ok=True)
    grid_p: list[list[int]] = []
    for sl in page_slots:
        grid_p.extend(swk.tiles64_to_grid32(slots_3bpp[sl]))
    bin_rel = f"{edit_rel}/{asset_id}_yaze_4bpp.bin"
    png_rel = f"{edit_rel}/{asset_id}_editable.png"
    pal_walls_rel = f"{edit_rel}/walls_row5.pal"
    pal_doors_rel = f"{edit_rel}/doors_row2.pal"
    pal_sunken_rel = f"{edit_rel}/sunken_row4.pal"
    (REPO / bin_rel).write_bytes(kit4.encode_yaze_4bpp_sheet(grid_p))

    h_px = 32 * len(page_slots)
    compiled_bytes = 2048 * len(page_slots)
    entry = {
        "id": asset_id,
        "category": "dungeon_kits",
        "label": label,
        "compiled_4bpp": bin_rel,
        "compiled_extra": [],
        "editable_png": png_rel,
        "yaze_4bpp_bin": bin_rel,
        "yaze_pal": pal_walls_rel,
        "companion_pals": {"doors": pal_doors_rel, "sunken": pal_sunken_rel},
        "generator_script": "Scripts/Generate/build_wave2a_kits.py",
        "sync_command": f"python3 Scripts/Generate/sync_yaze_editable_art.py --import {asset_id} --from-png",
        "palette_spec": {
            "primary": f"{asset_id}_row5",
            "bgr555_words": bd1._make_pal16_from_words(wall_words),
            "secondary": {
                "doors": bd1._make_pal16_from_words(door_words),
                "sunken": bd1._make_pal16_from_words(sunken_words),
            },
            "label": f"{asset_id} Row 5 HI Walls + Row 2 Doors + Row 4 HI Sunken (3BPP 0..7)",
            "editable_palette": False,
        },
        "tile_layout": {
            "kind": "linear_4bpp",
            "sheet_width": 128,
            "sheet_height": h_px,
            "compiled_bytes": compiled_bytes,
            "pages": page_labels,
        },
        "guardrails": {
            "max_bytes": compiled_bytes,
            "allowed_indices": [0, 1, 2, 3, 4, 5, 6, 7],
            "dma_budget": dma_budget,
            "strict_gutters": True,
        },
    }
    manifest = ysync.load_manifest()
    swk.upsert_manifest_asset(manifest, entry)
    swk.MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    ysync.export_asset(entry, root=REPO)


# ---------------------------------------------------------------------------
# 1. S3 Shrine of Courage (`s3_courage`, sync $9B, Bank $70)
# ---------------------------------------------------------------------------
def build_s3_courage(rom: bytes, rom_sha: str, wp_doc: dict[str, Any]) -> None:
    kit_name = "s3_courage"
    profile_name = "s3_courage"
    rooms_int = [int(r, 16) for r in S3_ROOMS]
    for r in rooms_int:
        assert gwp.room_blockset_palette(rom, r) == (0x07, 0x10)

    im3 = Image.open(MC_STYLE_DIR / "minish_dungeon_03.png").convert("RGBA")
    slots_base = gwp.effective_slots(rom, 0x07)  # [0x00, 0x01, 0x11, 0x0C]
    slots_3bpp = {sl: mck.load_rom_sheet_3bpp(rom, slots_base[sl]) for sl in (0, 1, 2, 3)}
    used_chars = _audit_used_slot03_chars(rom, rooms_int)

    # Monotonic md03 masonry banisters in Slot 3 ($0E0..$0E5, $0F0..$0F4)
    for loc, tile in bd1.extract_md03_banisters(im3).items():
        slots_3bpp[3][loc] = [row[:] for row in tile]

    free_pool = [
        c for lo in (0x0C0, 0x040, 0x080, 0x000) for c in range(lo, lo + 0x40)
        if c not in used_chars and c not in BANISTER_CHARS
    ]

    wn = bd1._quantize_md03_box(im3, 256, 0, 2, 4)
    ws = bd1._quantize_md03_box(im3, 256, 32, 2, 4)
    ww = bd1._quantize_md03_box(im3, 224, 0, 4, 2)
    wpk = _pack_full_4tile_walls(rom, wn, ws, ww, free_pool, slots_3bpp)

    stamps, _ = bd1.build_md03_dfr1_stamps(im3, wn, ws, ww)
    door_mod, df_meta, _ = _emit_dfr1_bundle(
        kit_name=kit_name,
        prefix="S3Courage",
        df_basename="s3_courage",
        room_styles=["9B"],
        stream_bank="0x70",
        org_snes=0x63AA00,  # kit-owned $63 tail; $6DE000.. is Track 5 Lane B
        end_snes=0x63B000,
        stamps=stamps,
        lip_walk=wpk["lip_walk"],
        initial_solid_chars=wpk["solid_chars"],
        initial_solid_tiles=[slots_3bpp[c >> 6][c & 0x3F] for c in wpk["solid_chars"]],
        free_door_pool=wpk["door_pool"],
        slots_3bpp=slots_3bpp,
        fallback_pal5_to_pal2=True,
    )

    # Deepwood Shrine emerald-moss stone & weathered silver-limestone palette (Pal $10 base)
    pal2_mono = ["$0C62", "$14C4", "$1D47", "$29EB", "$3690", "$4734", "$5BDA"]
    pal5_walls = ["$0C43", "$14A5", "$1D29", "$2DCE", "$3E73", "$5318", "$6B9C"]
    pal4_lower = ["$0822", "$1064", "$14C7", "$214B", "$2DCE", "$3E52", "$4EF6"]
    splices = [
        {"first": 0, "words": list(pal2_mono)},
        {"first": 8, "words": list(pal2_mono)},
        {"first": 38, "words": list(pal4_lower)},
        {"first": 53, "words": list(pal5_walls)},
    ]

    (gwp.DATA_DIR / f"{profile_name}.words.json").write_text(
        json.dumps({
            "profile": profile_name,
            "source_rom_sha256": rom_sha,
            "base_rom_sha256": rom_sha,
            "reference_rom_sha256": None,
            "note": "S3 Shrine of Courage 4-tile md03 Deepwood Jade-Limestone kit (split from D1).",
            "classes": wpk["classes"],
        }, indent=1) + "\n",
        encoding="utf-8",
    )

    sheets_meta = _emit_sheet_files(kit_name, slots_3bpp, slots_base, (0, 1, 2, 3))
    in_place = sorted(wpk["wall_targets"] | door_mod | BANISTER_CHARS)
    kit_doc = {
        "kit": kit_name,
        "inventory_id": "S3",
        "verdict": "routed",
        "profile": profile_name,
        "stream_bank": "0x70",
        "sync_style": "0x9B",
        "source_rom_sha256": rom_sha,
        "origin_rom_sha256": rom_sha,
        "base_rom_sha256": rom_sha,
        "rooms": list(S3_ROOMS),
        "base_blockset": "0x07",
        "base_palette": "0x10",
        "private_row": None,
        "sheets": sheets_meta,
        "char_map": {},
        "in_place": [f"{c:03X}" for c in in_place],
        "tile_types": {f"{c:03X}": f"0x{t:02X}" for c, t in sorted(wpk["tile_types"].items())},
        "palette": None,
        "expanded_palette": {
            "copy_of": "0x10",
            "copy_offset": "0x05A0",
            "splices": splices,
        },
        "blocked": [],
        "free_chars_left": len(wpk["door_pool"]) - len(door_mod),
        "note": "S3 Shrine of Courage 4-tile md03 Deepwood Shrine emerald-limestone kit + un-clipped DFR1 doors (Bank $70).",
        "classes": list(wpk["classes"].keys()),
        "door_frames": df_meta,
    }
    (gwp.KITS_DIR / f"{kit_name}.kit.json").write_text(json.dumps(kit_doc, indent=1) + "\n", encoding="utf-8")

    # Split d1_shrine23_extra cleanly off d1_grotto_v6
    d1_kit_p = gwp.KITS_DIR / "d1_grotto_v6.kit.json"
    d1_kit = json.loads(d1_kit_p.read_text(encoding="utf-8"))
    d1_kit["rooms"] = list(D1_ONLY_ROOMS)
    d1_kit_p.write_text(json.dumps(d1_kit, indent=1) + "\n", encoding="utf-8")

    if not any(p["name"] == profile_name for p in wp_doc["profiles"]):
        next_id = max(p["id"] for p in wp_doc["profiles"]) + 1
        wp_doc["profiles"].append({
            "id": next_id,
            "name": profile_name,
            "words": f"{profile_name}.words.json",
            "kit": kit_name,
        })
    for g in wp_doc["groups"]:
        if g["name"] == "d1_shrine23_extra":
            g["profile"] = profile_name
            g["rooms"] = list(S3_ROOMS)

    _register_editable_4page(
        asset_id=kit_name,
        label="S3 Shrine of Courage — 4-Tile MC md03 & Un-clipped Doors — Deepwood Jade Limestone",
        slots_3bpp=slots_3bpp,
        page_slots=(0, 1, 2, 3),
        page_labels=[
            {"offset": 0, "hex": "0x0000", "palette": "doors", "label": "Slot 0 ($00) — S3 Doors, Stairs & Key Plates"},
            {"offset": 2048, "hex": "0x0800", "palette": "primary", "label": "Slot 1 ($01) — S3 Walls & Corners"},
            {"offset": 4096, "hex": "0x1000", "palette": "doors", "label": "Slot 2 ($11) — S3 Arches, Grandexit & Overflows"},
            {"offset": 6144, "hex": "0x1800", "palette": "primary", "label": "Slot 3 ($0C) — S3 Walls, Ledges & Banisters"},
        ],
        wall_words=pal5_walls,
        door_words=pal2_mono,
        sunken_words=pal4_lower,
        dma_budget="4x 3BPP Bank-$70 WallSel_SyncStreamTable sheets (0 global $DF-$FE sheets used)",
    )
    print(f"[OK] {kit_name}: {len(wpk['wall_targets'])} wall + {len(door_mod)} door cells, sync=$9B, bank=$70")


# ---------------------------------------------------------------------------
# 2. D8 Aether Spire (`d8_spire_marble`, sync $88, OOSG $EF/$F0/$F1 + Bank $70)
# ---------------------------------------------------------------------------
def build_d8_spire_marble(rom: bytes, rom_sha: str, existing_d8_kit: dict[str, Any]) -> None:
    kit_name = "d8_spire_marble"
    c03 = Image.open(MC_STYLE_DIR / "minish_castle_03.png").convert("RGBA")
    md01 = Image.open(MC_STYLE_DIR / "minish_dungeon_01.png").convert("RGBA")

    rooms_int = [int(r, 16) for r in D8_ROOMS]
    slots_base = gwp.effective_slots(rom, 0x0A)  # [0x00, 0x01, 0x11, 0x0C] (editor view)
    # In game the D8 entrances load main blockset $08: Slot 0 = $0A, Slot 2 = $E8/$15.
    # Master showed OOSG $EE (Slot 0) and $F0 (Slot 2) there, so the private streams
    # start from those sheets. Slot 2 must stream too: a ($88,$E8/$15)->$F0 sync remap
    # is matched before WallSel_SyncStreamTable and would hide every Slot-2 door cell.
    slots_3bpp = {
        0: mck.txt_to_tiles((REPO / "Data/graphics/sky_tower/spire_slot0_doors_EE.txt").read_text(encoding="utf-8")),
        2: mck.txt_to_tiles((REPO / "Data/graphics/sky_tower/spire_slot2_lintels_F0.txt").read_text(encoding="utf-8")),
    }

    # Preserve D8 used Slot 0 & Slot 2 tiles (`allow_banister_overwrite=False`), keeping Slot 3 ($E9) untouched!
    used_chars = _audit_used_slot03_chars(rom, rooms_int, allow_banister_overwrite=False)
    free_pool = [
        c for lo in (0x080, 0x000) for c in range(lo, lo + 0x40)
        if c not in used_chars and c not in NATIVE_FANCY_EXIT_LOW_CHARS
    ]

    wall_ramp = [bd8.bgr555_to_rgb(w) for w in bd8.WALL_MARBLE_7]
    wn = _quantize_ramp_box(c03, 224, 128, 2, 4, wall_ramp)
    ws = _quantize_ramp_box(c03, 224, 64, 2, 4, wall_ramp)
    ww = _quantize_ramp_box(c03, 256, 96, 4, 2, wall_ramp)

    # Preserve OOSG World-3 $EF ($040..$05B) marble walls + split overlapping corners (`04E/05B/05C/05F/067/069`)
    # Route new Slot 0/2 corner lips & diagonals through Pal 2 (== Pal 5 HI) so Pal 5 LO stays Gold Pipes!
    oosg_ef_path = REPO / "Data/graphics/sky_tower/spire_slot1_walls_EF.txt"
    wpk = _pack_oosg_extended_walls(
        rom,
        oosg_ef_path,
        OOSG_EF_BASE_CLASSES,
        wn, ws, ww,
        free_pool, slots_3bpp,
        walk_overlap_chars=set(),
        extra_solid_keep=set(range(0x40, 0x78)) - {0x43, 0x4A, 0x70},
        upper_pal_new=2,
    )

    # Build un-clipped 6x4 / 4x6 / 10x6 Celestial Marble DFR1 doors (`minish_castle_03` + `minish_dungeon_01`)
    # Outer coping on LEFT for W, RIGHT for E, native S from md01, crystal shutters from c03
    key_n = _quantize_gate_box(md01, 336, 128, 6, 4, preserve_bright_keyhole=True)
    key_s = _quantize_gate_box(md01, 432, 128, 6, 4, preserve_bright_keyhole=True)
    key_w = _quantize_gate_box(md01, 448, 80, 4, 6, preserve_bright_keyhole=True)
    bk_n_center = _quantize_gate_box(md01, 432, 232, 2, 2, preserve_bright_keyhole=True)
    bk_s_center = _quantize_gate_box(md01, 432, 168, 2, 2, preserve_bright_keyhole=True)
    sh_n_center = _quantize_gate_box(md01, 400, 0, 2, 2, preserve_bright_keyhole=False)
    sh_s_center = _quantize_gate_box(md01, 416, 0, 2, 2, preserve_bright_keyhole=False)
    sh_w_center = _quantize_gate_box(md01, 384, 0, 2, 2, preserve_bright_keyhole=False)
    # Use md01 (416, 48, 48x32) sunlit Grand Exit arch matching D8 md01 stone jambs & coping cleanly
    ge_center = _quantize_grandexit_box(md01, 416, 48, wall_ramp, corner_zero=True, dark_cut=18)

    # Construct 4-tile wall backgrounds for Bombable / Grandexit using OOSG $EF tiles directly
    oosg_wn, oosg_ws, oosg_ww = _extract_oosg_straight_walls(OOSG_EF_BASE_CLASSES, oosg_ef_path)
    stamps = _assemble_bomb_and_grand(
        oosg_wn, oosg_ws, oosg_ww, key_n, key_s, key_w, bk_n_center, bk_s_center,
        sh_n_center, sh_s_center, sh_w_center, ge_center,
    )
    _preserve_outer_door_corners(stamps)
    # Master D8 openings are dark (Pal 2 colour 1 = $1C63), not sampled floor.
    _fill_passage_openings_dark(stamps)
    # The 10x6 Grandexit_S drew a dark blob over 090's ornate exit; keep the native one.
    stamps.pop("Grandexit_S")

    door_mod, df_meta, _ = _emit_dfr1_bundle(
        kit_name=kit_name,
        prefix="D8Spire",
        df_basename="d8_spire",
        room_styles=["88"],
        # Not $70F400: King Dodongo's 4BPP art (Sprites/Bosses/king_dodongo_4bpp.asm,
        # $70B400..$70F51B) is assembled after this table and overwrote Passage_N..
        # Shutter_W, so every D8 Normal Door / shutter drew Dodongo bytes as tile words.
        # Bank $45 above the kit streams, below hos_timber_a DFR1 ($45B700).
        stream_bank="0x45",
        org_snes=0x45B100,
        end_snes=0x45B700,
        stamps=stamps,
        lip_walk=wpk["lip_walk"],
        initial_solid_chars=wpk["solid_chars"],
        initial_solid_tiles=wpk["solid_tiles_for_reuse"],
        free_door_pool=wpk["door_pool"],
        slots_3bpp=slots_3bpp,
        fallback_pal5_to_pal2=True,
    )

    (gwp.DATA_DIR / "d8_spire_marble.words.json").write_text(
        json.dumps({
            "profile": "d8_spire_marble",
            "source_rom_sha256": rom_sha,
            "base_rom_sha256": rom_sha,
            "reference_rom_sha256": None,
            "note": "D8 Aether Spire Celestial Ivory-Marble 44-class walls + OOSG $EF + Bank $70 Slot 0/3 DFR1.",
            "classes": wpk["classes"],
        }, indent=1) + "\n",
        encoding="utf-8",
    )

    sheets_meta = _emit_sheet_files(kit_name, slots_3bpp, slots_base, (0, 2))
    # Preserve $EF/$F0/$F1 in oosg_remaps verbatim from existing kit; Bank $70 Slot 0 ($00) & Slot 2 ($11) override base bs=$0A!
    # $F0 now lives inside the Slot-2 stream (its base sheet), so no Slot-2 OOSG remap.
    preserved_oosg = [
        rm for rm in existing_d8_kit.get("oosg_remaps", [])
        if rm["slot"] in (1, 5)
    ]
    pal2_words = [f"${w:04X}" for w in bd8.DOOR_MARBLE_7]
    pal4_sunken = ["$1442", "$20A5", "$3129", "$41CD", "$5272", "$6316", "$737B"]
    splices = [
        {"first": 0, "words": list(pal2_words)},
        {"first": 8, "words": list(pal2_words)},
        {"first": 23, "words": list(FLOOR_SKYSLATE_WORDS)},
        {"first": 30, "words": list(pal4_sunken)},
        {"first": 38, "words": list(pal4_sunken)},
        {"first": 45, "words": list(GOLD_PIPES_WORDS)},
        {"first": 53, "words": [f"${w:04X}" for w in bd8.WALL_MARBLE_7]},
        {"first": 75, "words": list(SKY_ROOM_WORDS)},
        {"first": 88, "words": ["$1863", "$1863"]},
    ]

    # The streams start from $EE/$F0, so every cell that differs from the editor-view
    # copy_of sheet ($00/$11) is owned by this kit, not only the newly packed cells.
    base_diff = {
        sl * 64 + t
        for sl in (0, 2)
        for t, tile in enumerate(mck.load_rom_sheet_3bpp(rom, slots_base[sl]))
        if slots_3bpp[sl][t] != tile
    }
    in_place = sorted(wpk["wall_targets"] | door_mod | base_diff)
    kit_doc = {
        "kit": kit_name,
        "inventory_id": "D8SM",
        "verdict": "routed",
        "profile": "d8_spire_marble",
        "stream_bank": "0x70",
        "sync_style": "0x88",
        "source_rom_sha256": rom_sha,
        "origin_rom_sha256": rom_sha,
        "base_rom_sha256": rom_sha,
        "rooms": list(D8_ROOMS),
        "base_blockset": "0x0A",
        "base_palette": "0x02",
        "private_row": None,
        "sheets": sheets_meta,
        "oosg_remaps": preserved_oosg,
        "sync_streams": [
            {"remap_from": "0x0A", "symbol": f"WallSel_KitRemap_{kit_name}_slot0"},
            {"remap_from": "0x15", "symbol": f"WallSel_KitRemap_{kit_name}_slot2"},
            {"remap_from": "0xE8", "symbol": f"WallSel_KitRemap_{kit_name}_slot2"},
        ],
        "char_map": {},
        "in_place": [f"{c:03X}" for c in in_place],
        "tile_types": {f"{c:03X}": f"0x{t:02X}" for c, t in sorted(wpk["tile_types"].items())},
        "palette": None,
        "expanded_palette": {
            "copy_of": "0x02",
            "copy_offset": "0x00B4",
            "splices": splices,
        },
        "blocked": [],
        "free_chars_left": len(wpk["door_pool"]) - len(door_mod),
        "note": "D8 Aether Spire (dsr=0, 44-class walls preserving OOSG $EF/$F0/$F1/$E9, Bank $70 Slot 0/2 un-clipped DFR1 doors).",
        "classes": list(wpk["classes"].keys()),
        "door_frames": df_meta,
    }
    (gwp.KITS_DIR / f"{kit_name}.kit.json").write_text(json.dumps(kit_doc, indent=1) + "\n", encoding="utf-8")

    _register_editable_4page(
        asset_id="d8_spire_marble_bank70",
        label="D8 Aether Spire — Bank $70 Slot 0/2 MC Un-clipped Doors & Corner Extensions",
        slots_3bpp=slots_3bpp,
        page_slots=(0, 2),
        page_labels=[
            {"offset": 0, "hex": "0x0000", "palette": "doors", "label": "Slot 0 ($00/$0A) — D8 DFR1 Doors, Keyplates & Grandexit"},
            {"offset": 2048, "hex": "0x0800", "palette": "primary", "label": "Slot 2 ($11/$F0) — D8 Walkable Inner Corners, Diagonals & Doors"},
        ],
        wall_words=[f"${w:04X}" for w in bd8.WALL_MARBLE_7],
        door_words=pal2_words,
        sunken_words=pal4_sunken,
        dma_budget="2x 3BPP Bank-$70 WallSel_SyncStreamTable sheets + preserved OOSG $EF/$F0/$F1/$E9",
    )
    print(f"[OK] {kit_name}: {len(wpk['wall_targets'])} new wall/ledge + {len(door_mod)} door cells, sync=$88, bank=$70")


# ---------------------------------------------------------------------------
# 3. Wind Tribe Temple (`d8_aether_sandstone`, room 0F7, sync $86, Bank $70)
# ---------------------------------------------------------------------------
def build_wt_sandstone(rom: bytes, rom_sha: str, existing_wt_kit: dict[str, Any]) -> None:
    kit_name = "d8_aether_sandstone"
    im3 = Image.open(MC_STYLE_DIR / "minish_dungeon_03.png").convert("RGBA")
    pow2 = Image.open(MCGFX_DIR / "PalaceOfWinds2.png").convert("RGBA")

    rooms_int = [int(r, 16) for r in WT_ROOMS]
    slots_base = gwp.effective_slots(rom, 0x0A)  # [0x00, 0x01, 0x11, 0x0C] (editor view)
    # In game 0F7's entrance loads main blockset $01: Slot 0 = $0A, Slot 2 = $15, and both
    # stream from this kit. Start from those sheets so untouched cells (the native fancy
    # exit's $088/$089 among them) match master.
    slots_3bpp = {
        0: mck.load_rom_sheet_3bpp(rom, 0x0A),
        2: mck.load_rom_sheet_3bpp(rom, 0x15),
    }

    used_chars = _audit_used_slot03_chars(rom, rooms_int, allow_banister_overwrite=False)
    free_pool = [
        c for lo in (0x080, 0x000) for c in range(lo, lo + 0x40)
        if c not in used_chars and c not in NATIVE_FANCY_EXIT_LOW_CHARS
    ]

    sand_ramp = [bd8.bgr555_to_rgb(mck.parse_word(w)) for w in SANDSTONE_WALL_WORDS]
    wn = _quantize_ramp_box(im3, 256, 0, 2, 4, sand_ramp)
    ws = _quantize_ramp_box(im3, 256, 32, 2, 4, sand_ramp)
    ww = _quantize_ramp_box(im3, 224, 0, 4, 2, sand_ramp)

    # Preserve OOSG World-3 $EC (Slot 1) 100%, replace legacy Sheet $11 corners + overlapping corner lips in Slot 2/0
    oosg_ec_path = REPO / "Data/graphics/sky_tower/sky_slot1_sandstone_EC.txt"
    wpk = _pack_oosg_extended_walls(
        rom,
        oosg_ec_path,
        OOSG_EC_BASE_CLASSES,
        wn, ws, ww,
        free_pool, slots_3bpp,
        walk_overlap_chars={0x58, 0x5F, 0x60, 0x67},
        extra_solid_keep=set(range(0x40, 0x78)) - {0x42, 0x43, 0x47, 0x4F, 0x54, 0x55},
        fix_unmapped_slot2=True,
    )

    # Doors: md03 canonical un-clipped 6x4 / 4x6 + PalaceOfWinds2 sandstone gate styling + sunlit Grandexit_S
    pal2_words = ["$0C83", "$1906", "$258B", "$3230", "$42D6", "$575B", "$6BDF"]
    door_ramp = [bd8.bgr555_to_rgb(mck.parse_word(w)) for w in pal2_words]
    key_n = _quantize_ramp_box(im3, 336, 128, 6, 4, door_ramp)
    key_s = _quantize_ramp_box(im3, 432, 128, 6, 4, door_ramp)
    key_w = _quantize_ramp_box(im3, 448, 80, 4, 6, door_ramp)
    key_n_lock = bd1._quantize_md03_teal_key_center(im3, 352, 144)
    key_s_lock = bd1._quantize_md03_teal_key_center(im3, 448, 128)
    key_w_lock = bd1._quantize_md03_teal_key_center(im3, 464, 96)
    for r in range(2):
        for c in range(2):
            key_n[2 + r][2 + c] = key_n_lock[r][c]
            key_s[r][2 + c] = key_s_lock[r][c]
            key_w[2 + r][2 + c] = key_w_lock[r][c]

    bk_n_center = _quantize_lum_box(im3, 432, 232, 2, 2)
    bk_s_center = _quantize_lum_box(im3, 432, 168, 2, 2)
    sh_n_center = _quantize_lum_box(im3, 400, 0, 2, 2, max_idx=5)
    sh_s_center = _quantize_lum_box(im3, 416, 0, 2, 2, max_idx=5)
    sh_w_center = _quantize_lum_box(im3, 384, 0, 2, 2, max_idx=5)
    # Use PoW2 sandstone doorway arch accents at (24,192) or md03 sunlit portal mapped to warm golden sandstone
    ge_center = _quantize_grandexit_box(im3, 432, 48, door_ramp, corner_zero=True)
    # Stamp PalaceOfWinds2 winged wind crest subtly on row 0 top keystone of Grandexit_S (cols 2..3)
    pow_crest = _quantize_lum_box(pow2, 24, 192, 2, 1, thresholds=(40, 80, 120, 160, 200, 235))
    for c in range(2):
        # Preserve arch curve top-left/top-right while blending sandstone wing crest in center 16x8
        ge_center[0][2 + c] = pow_crest[0][c]

    oosg_wn, oosg_ws, oosg_ww = _extract_oosg_straight_walls(OOSG_EC_BASE_CLASSES, oosg_ec_path)
    stamps = _assemble_bomb_and_grand(
        oosg_wn, oosg_ws, oosg_ww, key_n, key_s, key_w, bk_n_center, bk_s_center,
        sh_n_center, sh_s_center, sh_w_center, ge_center,
    )
    _preserve_outer_door_corners(stamps)
    # The 10x6 Grandexit_S replaced 0F7's ornate golden exit with a grey/green blob; keep the native one.
    stamps.pop("Grandexit_S")

    door_mod, df_meta, _ = _emit_dfr1_bundle(
        kit_name=kit_name,
        prefix="WindTribe",
        df_basename="wind_tribe",
        room_styles=["86"],
        stream_bank="0x58",
        org_snes=0x58D800,
        end_snes=0x58E000,
        stamps=stamps,
        lip_walk=wpk["lip_walk"],
        initial_solid_chars=wpk["solid_chars"],
        initial_solid_tiles=wpk["solid_tiles_for_reuse"],
        free_door_pool=wpk["door_pool"],
        slots_3bpp=slots_3bpp,
    )

    (gwp.DATA_DIR / "d8_aether_sandstone.words.json").write_text(
        json.dumps({
            "profile": "d8_aether_sandstone",
            "source_rom_sha256": rom_sha,
            "base_rom_sha256": rom_sha,
            "reference_rom_sha256": None,
            "note": "Wind Tribe Temple ($00F7) 44-class Palace-of-Winds Sandstone + Bank $70 Slot 0/2 DFR1.",
            "classes": wpk["classes"],
        }, indent=1) + "\n",
        encoding="utf-8",
    )

    sheets_meta = _emit_sheet_files(kit_name, slots_3bpp, slots_base, (0, 2))
    pal4_sunken = ["$0862", "$10C4", "$1D27", "$29AA", "$362E", "$42D3", "$5357"]
    splices = [
        {"first": 0, "words": list(pal2_words)},
        {"first": 8, "words": list(pal2_words)},
        {"first": 23, "words": list(FLOOR_SKYSLATE_WORDS)},
        {"first": 38, "words": list(pal4_sunken)},
        {"first": 45, "words": list(SANDSTONE_WALL_WORDS)},
        {"first": 53, "words": list(SANDSTONE_WALL_WORDS)},
        {"first": 75, "words": list(SKY_ROOM_WORDS)},
    ]

    base_diff = {
        sl * 64 + t
        for sl in (0, 2)
        for t, tile in enumerate(mck.load_rom_sheet_3bpp(rom, slots_base[sl]))
        if slots_3bpp[sl][t] != tile
    }
    in_place = sorted(wpk["wall_targets"] | door_mod | base_diff)
    kit_doc = {
        "kit": kit_name,
        "inventory_id": "D8SP",
        "verdict": "routed",
        "profile": "d8_aether_sandstone",
        "stream_bank": "0x70",
        "sync_style": "0x86",
        "source_rom_sha256": rom_sha,
        "origin_rom_sha256": rom_sha,
        "base_rom_sha256": rom_sha,
        "rooms": list(WT_ROOMS),
        "base_blockset": "0x0A",
        "base_palette": "0x02",
        "private_row": None,
        "sheets": sheets_meta,
        "oosg_remaps": existing_wt_kit.get("oosg_remaps", []),
        "sync_streams": [
            {"remap_from": "0x0A", "symbol": f"WallSel_KitRemap_{kit_name}_slot0"},
            {"remap_from": "0x15", "symbol": f"WallSel_KitRemap_{kit_name}_slot2"},
            {"remap_from": "0xE8", "symbol": f"WallSel_KitRemap_{kit_name}_slot2"},
        ],
        "char_map": {},
        "in_place": [f"{c:03X}" for c in in_place],
        "tile_types": {f"{c:03X}": f"0x{t:02X}" for c, t in sorted(wpk["tile_types"].items())},
        "palette": None,
        # Room palette (header $08 -> runtime set $1C / $09D8, the gold-floor palette; see
        # WT_ROOM_PAL_1C_WORDS) as-is, except wall row 5 lo/hi (where the 4-tile walls draw) takes the
        # pre-f41c37aaf gold wall splice (scawful 2026-11-29: "put the wind tribe temple
        # back to its old palette", "why didnt we bring back the yellow wind tribe palette ?";
        # the grey sky-slate splices belong to ToTT).
        "expanded_palette": {
            "copy_of": "0x02",
            "copy_offset": "0x00B4",
            "splices": [{"first": 0, "words": WT_ROOM_PAL_1C_WORDS[:45] + WT_GOLD_WALL_WORDS + WT_ROOM_PAL_1C_WORDS[52:53] + WT_GOLD_WALL_WORDS + WT_ROOM_PAL_1C_WORDS[60:]}],
        },
        "blocked": [],
        "free_chars_left": len(wpk["door_pool"]) - len(door_mod),
        "note": "Wind Tribe Temple ($00F7 only) 44-class sandstone + OOSG $EC + Bank $70 Slot 0/2 un-clipped DFR1.",
        "classes": list(wpk["classes"].keys()),
        "door_frames": df_meta,
    }
    (gwp.KITS_DIR / f"{kit_name}.kit.json").write_text(json.dumps(kit_doc, indent=1) + "\n", encoding="utf-8")

    _register_editable_4page(
        asset_id="d8_aether_sandstone_bank70",
        label="Wind Tribe Temple ($00F7) — Bank $70 Slot 0/2 Sandstone DFR1 Doors & Walkable Lips",
        slots_3bpp=slots_3bpp,
        page_slots=(0, 2),
        page_labels=[
            {"offset": 0, "hex": "0x0000", "palette": "doors", "label": "Slot 0 ($0A/$00) — Wind Tribe Doors & Stairs"},
            {"offset": 2048, "hex": "0x0800", "palette": "primary", "label": "Slot 2 ($15/$11/$E8) — Wind Tribe Grandexit, Walkable Corners & Doors"},
        ],
        wall_words=SANDSTONE_WALL_WORDS,
        door_words=pal2_words,
        sunken_words=pal4_sunken,
        dma_budget="2x 3BPP Bank-$70 WallSel_SyncStreamTable sheets + preserved OOSG $EC",
    )
    print(f"[OK] {kit_name}: {len(wpk['wall_targets'])} new wall/ledge + {len(door_mod)} door cells, sync=$86, bank=$70")


# ---------------------------------------------------------------------------
# 4. D7 Dread Galleon (`dragon_ship_timber` $97, `_bs09` $98, `_0c0` $99, Bank $71 slice 1)
# ---------------------------------------------------------------------------
SHIP_HOUSE_RAMP_WORDS: list[int] = [0x0843, 0x1087, 0x190B, 0x256F, 0x3614, 0x4ED9, 0x6FBE]  # = lw_houses_timber row 2
HOUSE_TYPE4_PNG = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/sources/github/minish-resource-pack/data/tilesets/inside/House-Type4.tiles.png"
)


def _apply_house_type4_bombables(
    stamps: dict[str, tuple[list[list[list[list[int]] | None]], Any, str]],
    wn: list[list[list[list[int]]]],
    ws: list[list[list[list[int]]]],
    ww: list[list[list[list[int]]]],
) -> None:
    """Approved $0C2 MC House-Type4 cracked wall (sealed) and hole (blasted), drawn on the ship walls.

    Donor window x48 (sealed) / x96 (open), y1052-1069 -> stamp rows 8-25. S = vflip(N).
    N/S only ($0C2 N, $0B2 S). Base-row cells the hole crosses show the room floor (None).
    """
    don = Image.open(HOUSE_TYPE4_PNG).convert("RGB")
    navy = (8, 8, 40)
    rank = {navy: 1, (64, 24, 8): 2, (96, 48, 32): 3, (120, 64, 48): 4, (144, 104, 112): 5, (160, 104, 72): 5,
            (192, 136, 104): 6, (216, 160, 120): 7, (0, 0, 0): 1, (120, 80, 80): 4, (168, 136, 128): 5,
            (192, 160, 160): 6, (208, 176, 184): 7}
    boulder = {(96, 48, 32): 4, (120, 64, 48): 5, (160, 104, 72): 6, (192, 136, 104): 7}

    def overlay(state: str) -> dict[tuple[int, int], int | None]:
        out: dict[tuple[int, int], int | None] = {}
        x0 = 48 if state == "sealed" else 96
        for py in range(18):
            row = [don.getpixel((x0 + px, 1052 + py)) for px in range(48)]
            nv = [px for px, p in enumerate(row) if p == navy]
            y = 8 + py
            if state == "sealed":
                span = range(nv[0], nv[-1] + 1) if nv else range(18, 31)
                for px in span:
                    if nv or row[px] == (64, 24, 8):
                        out[(px, y)] = boulder.get(row[px], rank.get(row[px], 5))
            elif nv:
                base = y >= 24
                for px in range(nv[0], nv[-1] + 1):
                    out[(px, y)] = None if (base and row[px] == navy) else rank.get(row[px], 5)
                if not base:
                    for px in (nv[0] - 1, nv[-1] + 1):
                        if 0 <= px < 48:
                            out[(px, y)] = 1
        return out

    we = [[d6b._hflip_tile(t) for t in reversed(row)] for row in ww]
    bg = {
        "N": [[wn[r][c & 1] for c in range(6)] for r in range(4)],
        "S": [[ws[r][c & 1] for c in range(6)] for r in range(4)],
        "W": [[ww[r & 1][c] for c in range(4)] for r in range(6)],
        "E": [[we[r & 1][c] for c in range(4)] for r in range(6)],
    }
    for state, name in (("sealed", "Sealed"), ("open", "Blasted")):
        ov = overlay(state)
        for side in "NS":  # W/E have no ship user; they keep _patch_ship_sealed_and_blasted (pal-5 cells are short)
            base = bg[side]
            h, w = len(base), len(base[0])
            g = [[[row[:] for row in base[r][c]] for c in range(w)] for r in range(h)]
            holes: dict[tuple[int, int], int] = {}
            for (px, py), v in ov.items():
                x, y = (px, py) if side == "N" else (px, 31 - py) if side == "S" else (py, px)
                cell = (y // 8, x // 8)
                if v is None:
                    holes[cell] = holes.get(cell, 0) + 1
                    v = 1
                g[cell[0]][cell[1]][y % 8][x % 8] = v
            grid: list[list[list[list[int]] | None]] = [list(r) for r in g]
            for (r, c), n in holes.items():
                if n >= 4:
                    grid[r][c] = None
            stamps[f"{name}_{side}"] = (grid, 5, side)


def build_d7_dragon_ship(rom: bytes, rom_sha: str, wp_doc: dict[str, Any]) -> None:
    kit_name = "dragon_ship_timber"
    d02 = Image.open(MC_STYLE_DIR / "minish_dungeon_02.png").convert("RGBA")

    all_d7_int = [int(r, 16) for r in (D7_BS03_ROOMS + D7_BS09_ROOMS + D7_0C0_ROOMS)]
    bs03_int = [int(r, 16) for r in D7_BS03_ROOMS]
    # Slots 1=0x01, 2=0x13, 3=0x07 are 100% shared across ALL 22 D7 rooms; Slot 0=0x61 holds bs=$03 door overflow!
    slots_base = gwp.effective_slots(rom, 0x03)  # [0x61, 0x01, 0x13, 0x07]
    slots_3bpp = {sl: mck.load_rom_sheet_3bpp(rom, slots_base[sl]) for sl in (0, 1, 2)}
    bg07_path = REPO / "Core/Generated/dungeon_bg_sheets/sheets/bg07.bin"
    if bg07_path.exists():
        raw_07 = lz2.decompress(bg07_path.read_bytes())[0]
        slots_3bpp[3] = [
            [
                [
                    ((raw_07[t * 24 + y * 2] >> (7 - x)) & 1)
                    | (((raw_07[t * 24 + y * 2 + 1] >> (7 - x)) & 1) << 1)
                    | (((raw_07[t * 24 + 16 + y] >> (7 - x)) & 1) << 2)
                    for x in range(8)
                ]
                for y in range(8)
            ]
            for t in range(64)
        ]
    else:
        slots_3bpp[3] = mck.load_rom_sheet_3bpp(rom, slots_base[3])
    d7_prot = frozenset({0x0D0, 0x0D2, 0x0D3, 0x0EB, 0x0FB})
    used_shared = _audit_used_slot03_chars(rom, all_d7_int, allow_banister_overwrite=True, extra_protected=d7_prot)
    used_bs03 = _audit_used_slot03_chars(rom, bs03_int, allow_banister_overwrite=True, extra_protected=d7_prot)

    # Monotonic md02 timber banisters directly in Slot 3 ($0E0..$0E5, $0F0..$0F4)
    rh = _quantize_ramp_box(d02, 432, 0, 6, 2, MD02_WOOD_RAMP)
    rv = _quantize_ramp_box(d02, 368, 0, 2, 6, MD02_WOOD_RAMP)
    rh_flat = rh[0][2][0:3] + [rh[0][2][4], rh[1][2][2]] + rh[1][2][5:8]
    rv_cols = [0, 1, 2, 4]
    rv_flat = [
        [rv[2][0][py][cx] for cx in rv_cols] + [rv[2][1][py][7 - cx] for cx in reversed(rv_cols)]
        for py in range(8)
    ]
    pq = [[rh[0][0][py][px] for px in range(4)] for py in range(4)]
    p8 = [r + list(reversed(r)) for r in pq]
    p8 = p8 + [r[:] for r in reversed(p8)]
    par_mid = [
        rh[0][2][5][:], rh[0][2][5][:], rh[1][2][0][:], rh[1][2][1][:],
        rh[1][2][2][:], rh[1][2][2][:], rh[1][2][3][:], rh[1][2][3][:],
    ]
    d7_bans = {
        0x20: rv[0][0], 0x21: p8, 0x22: rh_flat, 0x23: rv_flat,
        0x24: d6b._vflip_tile(rv[0][0]), 0x25: rh[1][2],
        0x30: rv[1][0], 0x31: rv[2][0], 0x32: par_mid, 0x33: rv[2][0], 0x34: rh[0][2],
    }
    for loc, tile in d7_bans.items():
        slots_3bpp[3][loc] = [row[:] for row in tile]

    # Allocate walls strictly inside shared Slots 1/2/3 (`126` free cells)
    free_shared_pool = [
        c for lo in (0x0C0, 0x040, 0x080) for c in range(lo, lo + 0x40)
        if c not in used_shared and c not in BANISTER_CHARS
    ]
    free_bs03_slot0 = [c for c in range(0x000, 0x040) if c not in used_bs03]

    # Walls + doors: minish_inside_04 house grammar, same cuts as build_lw_houses_mc_kits.py
    # (scawful 2026-11-29: ship = LW house set; palette and objects make it a pirate ship).
    mi04 = Image.open(MC_STYLE_DIR / "minish_inside_04.png").convert("RGBA")
    mc01 = Image.open(MC_STYLE_DIR / "minish_castle_01.png").convert("RGBA")
    ramp = swk.ramp_rgb_from_words(SHIP_HOUSE_RAMP_WORDS)
    mag = {(255, 0, 255), (248, 0, 248)}

    def crop(im: Image.Image, x: int, y: int, tw: int, th: int, **kw: Any) -> list[list[list[list[int]]]]:
        return imc.crop_patch_grid(im, x, y, tw, th, ramp, **kw)

    wn = crop(mi04, 256, 192, 2, 4)
    ws = crop(mi04, 256, 192, 2, 4, vflip=True)
    ww = crop(mi04, 352, 32, 4, 2)
    wpk = _pack_full_4tile_walls(
        rom, wn, ws, ww, free_shared_pool, slots_3bpp,
        custom_diags=_build_timber_diagonals(),
    )

    # Key frames = house Passage frame + mc01 lock badge in the 2x2 throat; E = hflip(W) in the assembler.
    key_n = crop(mi04, 240, 128, 6, 4)
    key_s = crop(mi04, 240, 128, 6, 4, vflip=True)
    w_arch = crop(mi04, 192, 192, 3, 6)
    key_w = [[d6b._clone_tile(ww[r % 2][0])] + [d6b._clone_tile(t) for t in w_arch[r]] for r in range(6)]
    badge_n = crop(mc01, 336, 144, 2, 2, transparent_colors=mag)
    badge_w = crop(mc01, 464, 176, 2, 2, transparent_colors=mag)
    shut = crop(mc01, 384, 144, 2, 2, transparent_colors=mag)
    shut_w = [[shut[c][r] for c in range(2)] for r in range(2)]
    for r in range(2):
        for c in range(2):
            key_n[2 + r][2 + c] = d6b._clone_tile(badge_n[r][c])
            key_s[r][2 + c] = d6b._clone_tile(badge_n[r][c])
            key_w[2 + r][2 + c] = d6b._clone_tile(badge_w[r][c])

    bk_n_center = _quantize_lum_box(d02, 432, 232, 2, 2)
    bk_s_center = _quantize_lum_box(d02, 432, 168, 2, 2)
    ge_center = [[d6b._clone_tile(key_s[r][c]) for c in range(6)] for r in range(4)]
    for r in (0, 1):
        for c in (2, 3):
            ge_center[r][c] = [[1] * 8 for _ in range(8)]

    stamps = _assemble_bomb_and_grand(
        wn, ws, ww, key_n, key_s, key_w, bk_n_center, bk_s_center,
        shut, shut, shut_w, ge_center,
    )
    _patch_ship_sealed_and_blasted(stamps, wn, ws, ww)
    _apply_house_type4_bombables(stamps, wn, ws, ww)
    _preserve_outer_door_corners(stamps)

    combined_door_pool = list(wpk["door_pool"]) + free_bs03_slot0
    door_mod, df_meta, df_json_rel = _emit_dfr1_bundle(
        kit_name=kit_name,
        prefix="DragonShip",
        df_basename="dragon_ship",
        room_styles=["97", "98", "99"],
        stream_bank="0x71",
        org_snes=0x71D600,
        end_snes=0x71E000,
        stamps=stamps,
        lip_walk=wpk["lip_walk"],
        initial_solid_chars=wpk["solid_chars"],
        initial_solid_tiles=[slots_3bpp[c >> 6][c & 0x3F] for c in wpk["solid_chars"]],
        free_door_pool=combined_door_pool,
        slots_3bpp=slots_3bpp,
        fallback_pal5_to_pal2=False,
        shared_first_to_slot2=True,
    )

    # Verify every door style present in bs=$09 rooms (`0B7/0C0/0C6/0C7`) lives strictly in Slots 1..3!
    df_doc_chk = json.loads((REPO / df_json_rel).read_text(encoding="utf-8"))
    for sname in ("Passage_N", "Passage_S", "Passage_W", "Passage_E", "Shutter_N", "Shutter_S", "Shutter_W", "Shutter_E", "StairUp_N", "StairDown_N"):
        for w_str in df_doc_chk["stamps"][f"DragonShipArt_{sname}"]["words"]:
            wd = int(w_str, 16)
            if wd != 0xFFFF:
                ch = wd & 0x3FF
                assert ch >= 0x040 or ch in SPIRAL_STAIR_CHARS, (
                    f"{sname} spilled into Slot 0 (${ch:03X})!"
                )

    (gwp.DATA_DIR / "dragon_ship_timber.words.json").write_text(
        json.dumps({
            "profile": "dragon_ship_timber",
            "source_rom_sha256": rom_sha,
            "base_rom_sha256": rom_sha,
            "reference_rom_sha256": None,
            "note": "D7 Dread Galleon 4-tile minish_inside_04 house timber walls, corners, diagonals & ledges.",
            "classes": wpk["classes"],
        }, indent=1) + "\n",
        encoding="utf-8",
    )

    sheets_meta = _emit_sheet_files(kit_name, slots_3bpp, slots_base, (0, 1, 2, 3))

    pal2_deck = ["$0843", "$1087", "$190B", "$256F", "$3614", "$4ED9", "$6FBE"]
    pal5_deck = ["$0843", "$1087", "$190B", "$256F", "$3614", "$4ED9", "$6FBE"]
    pal4_deck = ["$0421", "$0C64", "$14A7", "$1D2B", "$298F", "$3A14", "$4AB9"]
    splices_deck = [
        {"first": 0, "words": list(pal2_deck)},
        {"first": 8, "words": list(pal2_deck)},
        {"first": 38, "words": list(pal4_deck)},
        {"first": 53, "words": list(pal5_deck)},
    ]

    pal2_0c0 = ["$0843", "$1087", "$190B", "$256F", "$3614", "$4ED9", "$6FBE"]
    pal5_0c0 = ["$0843", "$1087", "$190B", "$256F", "$3614", "$4ED9", "$6FBE"]
    pal4_0c0 = ["$0421", "$0C43", "$1485", "$1CEE", "$2551", "$31B5", "$3E38"]
    splices_0c0 = [
        {"first": 0, "words": list(pal2_0c0)},
        {"first": 8, "words": list(pal2_0c0)},
        {"first": 38, "words": list(pal4_0c0)},
        {"first": 53, "words": list(pal5_0c0)},
    ]

    shared_sync = [
        {"remap_from": "0x01", "symbol": "WallSel_KitRemap_dragon_ship_timber_slot1"},
        {"remap_from": "0x13", "symbol": "WallSel_KitRemap_dragon_ship_timber_slot2"},
        {"remap_from": "0x07", "symbol": "WallSel_KitRemap_dragon_ship_timber_slot3"},
    ]
    shared_all_chars = sorted(wpk["wall_targets"] | door_mod | BANISTER_CHARS)
    in_place_bs03 = [f"{c:03X}" for c in shared_all_chars]
    in_place_bs09 = [f"{c:03X}" for c in shared_all_chars if c >= 0x040]
    types_bs03 = {f"{c:03X}": f"0x{t:02X}" for c, t in sorted(wpk["tile_types"].items())}
    types_bs09 = {f"{c:03X}": f"0x{t:02X}" for c, t in sorted(wpk["tile_types"].items()) if c >= 0x040}

    specs = [
        (
            "dragon_ship_timber", "D7", "dragon_ship_timber", "0x97",
            D7_BS03_ROOMS, "0x03", "0x04", "0x04", "0x0168", splices_deck,
            sheets_meta, [], in_place_bs03, types_bs03,
            "D7 Dread Galleon main hull (18 rooms, bs=$03, pal=$04, Bank $71 slice 1).",
        ),
        (
            "dragon_ship_timber_bs09", "D7_BS09", "dragon_ship_timber_bs09", "0x98",
            D7_BS09_ROOMS, "0x09", "0x04", "0x04", "0x0168", splices_deck,
            [], shared_sync, in_place_bs09, types_bs09,
            "D7 Dread Galleon hold wing (3 rooms 0B7/0C6/0C7, bs=$09, pal=$04, shares Bank $71 slice 1).",
        ),
        (
            "dragon_ship_timber_0c0", "D7_0C0", "dragon_ship_timber_0c0", "0x99",
            D7_0C0_ROOMS, "0x09", "0x1E", "0x1E", "0x0A8C", splices_0c0,
            [], shared_sync, in_place_bs09, types_bs09,
            "D7 Dread Galleon abyss captain cabin (room 0C0, bs=$09, pal=$1E, shares Bank $71 slice 1).",
        ),
    ]

    for kname, inv, pname, sync, rms, bs, pal_id, cop_id, cop_off, spl, sh_list, syn_list, ip_list, tt_map, note in specs:
        doc = {
            "kit": kname,
            "inventory_id": inv,
            "verdict": "routed",
            "profile": pname,
            "stream_bank": "0x71",
            "stream_slice": 1,
            "sync_style": sync,
            "source_rom_sha256": rom_sha,
            "origin_rom_sha256": rom_sha,
            "base_rom_sha256": rom_sha,
            "rooms": list(rms),
            "base_blockset": bs,
            "base_palette": pal_id,
            "private_row": None,
            "sheets": sh_list,
            **({"sync_streams": syn_list} if syn_list else {}),
            "char_map": {},
            "in_place": list(ip_list),
            "tile_types": dict(tt_map),
            "palette": None,
            "expanded_palette": {
                "copy_of": cop_id,
                "copy_offset": cop_off,
                "splices": spl,
            },
            "blocked": [],
            "free_chars_left": len(combined_door_pool) - len(door_mod),
            "note": note,
            "classes": list(wpk["classes"].keys()),
            "door_frames": dict(df_meta),
        }
        (gwp.KITS_DIR / f"{kname}.kit.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")

        if not any(p["name"] == pname for p in wp_doc["profiles"]):
            next_id = max(p["id"] for p in wp_doc["profiles"]) + 1
            wp_doc["profiles"].append({
                "id": next_id,
                "name": pname,
                "words": "dragon_ship_timber.words.json",
                "kit": kname,
            })

    # Add/update D7 groups in wall_profiles.json
    d7_groups = [
        ("d7_dragon_ship_bs03", "dragon_ship_timber", D7_BS03_ROOMS),
        ("d7_dragon_ship_bs09", "dragon_ship_timber_bs09", D7_BS09_ROOMS),
        ("d7_dragon_ship_0c0", "dragon_ship_timber_0c0", D7_0C0_ROOMS),
    ]
    by_name = {g["name"]: g for g in wp_doc["groups"]}
    for gname, pname, rms in d7_groups:
        if gname in by_name:
            by_name[gname]["profile"] = pname
            by_name[gname]["rooms"] = list(rms)
        else:
            wp_doc["groups"].append({"name": gname, "profile": pname, "rooms": list(rms)})

    _register_editable_4page(
        asset_id="dragon_ship_timber",
        label="D7 Dread Galleon — 4-Tile MC House Timber Walls & Un-clipped Doors",
        slots_3bpp=slots_3bpp,
        page_slots=(0, 1, 2, 3),
        page_labels=[
            {"offset": 0, "hex": "0x0000", "palette": "doors", "label": "Slot 0 ($61) — D7 bs=$03 Overflow Key, Bigkey & Grandexit"},
            {"offset": 2048, "hex": "0x0800", "palette": "primary", "label": "Slot 1 ($01) — D7 Ship Timber Walls & Corners"},
            {"offset": 4096, "hex": "0x1000", "palette": "doors", "label": "Slot 2 ($13) — D7 Passages, Shutters & Stairs"},
            {"offset": 6144, "hex": "0x1800", "palette": "primary", "label": "Slot 3 ($07) — D7 Walls, Ledges & Banisters"},
        ],
        wall_words=pal5_deck,
        door_words=pal2_deck,
        sunken_words=pal4_deck,
        dma_budget="4x 3BPP Bank-$71 slice 1 WallSel_SyncStreamTable sheets ($71C000..$71D5FF)",
    )
    print(f"[OK] {kit_name} ($97/$98/$99): {len(wpk['wall_targets'])} wall + {len(door_mod)} door + {len(BANISTER_CHARS)} banister cells, {len(combined_door_pool) - len(door_mod)} free left, bank=$71 slice=1")


def build_all(rom_path: Path) -> int:
    rom = rom_path.read_bytes()
    rom_sha = hashlib.sha256(rom).hexdigest()

    wp_path = gwp.DATA_DIR / "wall_profiles.json"
    wp_doc = json.loads(wp_path.read_text(encoding="utf-8"))
    d8_kit_old = json.loads((gwp.KITS_DIR / "d8_spire_marble.kit.json").read_text(encoding="utf-8"))
    wt_kit_old = json.loads((gwp.KITS_DIR / "d8_aether_sandstone.kit.json").read_text(encoding="utf-8"))

    build_s3_courage(rom, rom_sha, wp_doc)
    build_d8_spire_marble(rom, rom_sha, d8_kit_old)
    build_wt_sandstone(rom, rom_sha, wt_kit_old)
    build_d7_dragon_ship(rom, rom_sha, wp_doc)

    wp_path.write_text(json.dumps(wp_doc, indent=1) + "\n", encoding="utf-8")
    print("[OK] Updated wall_profiles.json; now run gen_wall_profiles.py build + check_vram_layout.py")
    return 0


def check_all() -> int:
    manifest = ysync.load_manifest()
    for asset_id in ("s3_courage", "d8_spire_marble_bank70", "d8_aether_sandstone_bank70", "dragon_ship_timber"):
        entry = ysync.get_asset_entry(asset_id, manifest)
        ok, detail = ysync.check_asset(entry, root=REPO)
        if not ok:
            print(f"[FAIL] {asset_id}: {detail}", file=sys.stderr)
            return 1
    d1_rooms = json.loads((gwp.KITS_DIR / "d1_grotto_v6.kit.json").read_text(encoding="utf-8"))["rooms"]
    s3_rooms = json.loads((gwp.KITS_DIR / "s3_courage.kit.json").read_text(encoding="utf-8"))["rooms"]
    wt_rooms = json.loads((gwp.KITS_DIR / "d8_aether_sandstone.kit.json").read_text(encoding="utf-8"))["rooms"]
    assert set(d1_rooms) & set(s3_rooms) == set(), "D1 and S3 overlap"
    assert wt_rooms == WT_ROOMS, f"Expected WT rooms {WT_ROOMS}, got {wt_rooms}"
    print("[OK] --check passed across s3_courage, d8_spire_marble, d8_aether_sandstone, dragon_ship_timber")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, default=DEFAULT_ROM)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if args.check:
        return check_all()
    return build_all(args.rom)


if __name__ == "__main__":
    raise SystemExit(main())
