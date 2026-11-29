#!/usr/bin/env python3
"""Build D1 Mushroom Grotto 4-tile Minish Cap md03 kit + un-clipped DFR1 doors.

Generates the standardized Toadstool Crimson Stone D1 kit (`d1_grotto_v6` /
profile `d1_a3052e1d`, `sync_style=$8F`, `Pal $22`, `stream_bank=$74`) for all
23 D1/S3 rooms (`d1` + `d1_shrine23_extra`) without touching `abyss_gbc_*` or
any vanilla shared sheets:
  - Full 4-tile (32px) `minish_dungeon_03.png` walls (N=(256,0), S=(256,32),
    W=(224,0), E=hflip(W)) + seamless mitered `100..10F` corners + `009..014`
    diagonal joins + jumpable lower ledges (`$28`/`$2A`) + walkable inner lips
    (`tile_type=0x00`) packed strictly into audited free Slots 3/1/2/0 high-half
    cells (preserving `$0D0`, `$0E6..$0EF`, `$0F5..$0FF`, `$0EC..$0FD`,
    `$0EE..$0FF`, and spiral stairs `$019/$01A/$029/$02A/$02E/$02F/$03E/$03F`).
  - Monotonic `md03` masonry banisters in Slot 3 (`$0E0..$0E5, $0F0..$0F4`) with
    monotonic `Pal 2 LO == Pal 2 HI` (zero `MONO_TO_ROW2HI` permutation).
  - Full un-clipped `6x4`/`4x6` DFR1 door frames allowing natural ceiling bleed:
    North `(336,128)`, native South `(432,128)`, West `(448,80)`, East `hflip(W)`,
    Bigkey N `(416,208)` / Bigkey S `(416,160)`, Shutters `(400,0)` / `(416,0)`
    / `(384,0)`, `0x138/0x139` spiral stairs, `Pal 5` bombable walls, and
    monumental `10x6` `Grandexit_S` in Bank `$74` (`$74F800..$74FFFF`).
  - Registers `d1_grotto_v6` in `Data/graphics/yaze_editable_manifest.json` and
    exports 4-page Yaze-editable PNG + 4BPP + `.pal` files.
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

import build_d6_goron_kits as d6b  # noqa: E402
import gen_wall_profiles as gwp  # noqa: E402
import mc_dungeon_kit as mck  # noqa: E402
import mcgfx_object_catalog as mcgfx  # noqa: E402
import sheet_codec  # noqa: E402
import stage_wall_kit as swk  # noqa: E402
import sync_yaze_editable_art as ysync  # noqa: E402
import yaze_4bpp_kit as kit4  # noqa: E402

DEFAULT_ROM = Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc")
MD03_PNG = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/"
    "SePH Folder/Christmas_Present_2/_MC Style/minish_dungeon_03.png"
)

KIT_NAME = "d1_grotto_v6"
PROFILE_NAME = "d1_a3052e1d"
DFR1_PREFIX = "D1Grotto"
SYNC_STYLE = "0x8F"
STREAM_BANK = "0x74"
DFR1_ORG_SNES = 0x74F800
DFR1_END_SNES = 0x750000

D1_ROOMS = [
    "009", "00A", "00B", "019", "01A", "01B", "02A", "02B",
    "031", "03A", "03B", "04A", "04B", "05A", "05B", "06A",
    "007", "017", "032", "033", "043", "053", "063",
]

# Exact 7-shade stone ramp of minish_dungeon_03.png (index 1..7)
MD03_STONE_RAMP: list[tuple[int, int, int]] = [
    (0, 0, 0),
    (32, 32, 24),
    (56, 56, 16),
    (72, 72, 24),
    (112, 88, 40),
    (152, 120, 56),
    (184, 144, 104),
]

BANISTER_LOCALS: tuple[int, ...] = (
    0x20, 0x21, 0x22, 0x23, 0x24, 0x25,
    0x30, 0x31, 0x32, 0x33, 0x34,
)
BANISTER_CHARS: frozenset[int] = frozenset(0x0C0 + loc for loc in BANISTER_LOCALS)

# Non-wall Slot 0..3 assets that must never be overwritten across all 23 rooms
SPIRAL_STAIR_CHARS: frozenset[int] = frozenset({
    0x019, 0x01A, 0x029, 0x02A, 0x02E, 0x02F, 0x03E, 0x03F,
})
EXPLICIT_PROTECTED_CHARS: frozenset[int] = (
    SPIRAL_STAIR_CHARS
    | {0x0D0}
    | {0x0E6, 0x0E7, 0x0F6, 0x0F7}  # sconces/torches ($0E6..$0F7 2x2)
    | {0x0EE, 0x0EF, 0x0FE, 0x0FF}  # checkered floor ($0EE..$0FF 2x2)
    | {0x0EC, 0x0ED, 0x0FC, 0x0FD}  # 0x0E0 floor edge ($0EC..$0FD 2x2)
)


def _c555(r: int, g: int, b: int) -> str:
    return f"${(r | (g << 5) | (b << 10)):04X}"


def build_pal22_splices() -> list[dict[str, Any]]:
    """Return Toadstool Crimson Stone Pal $22 splices on top of Pal $10 (copy_offset=$05A0).

    Preserves Row 3 LO [15..21], Row 4 LO [30..36], Row 6 LO [60..66], and
    Row 6 HI [68..74] bit-for-bit from Pal $10.
    """
    pal2_mono = ["$0822", "$0C63", "$10AA", "$190E", "$29B5", "$3639", "$4B1D"]
    return [
        # Pal 2 LO == Pal 2 HI: crisp Toadstool Crimson doors, locks, banisters & 034/071
        {"first": 0, "words": list(pal2_mono)},
        {"first": 8, "words": list(pal2_mono)},
        # Pal 3 HI: approved D1 grass + stone accents
        {
            "first": 23,
            "words": [
                _c555(4, 2, 2), _c555(5, 9, 4), _c555(3, 6, 3), _c555(2, 3, 2),
                _c555(7, 12, 5), _c555(16, 9, 7), _c555(12, 6, 5),
            ],
        },
        # Pal 4 HI: monotonic darker crimson for lower sunken walls 003/004/063/064/108..10F & 0x0E0
        {"first": 38, "words": ["$0822", "$0C44", "$1066", "$14A9", "$1CED", "$2551", "$2DD4"]},
        # Pal 5 LO: approved D1 trees
        {
            "first": 45,
            "words": [
                _c555(7, 14, 7), _c555(15, 10, 5), _c555(5, 11, 6), _c555(3, 7, 4),
                _c555(5, 11, 6), _c555(10, 6, 3), _c555(4, 3, 3),
            ],
        },
        # Pal 5 HI: monotonic upper 4-tile walls, corners, bombable walls & checkered floor
        {"first": 53, "words": ["$0844", "$1088", "$14CC", "$190E", "$1D30", "$29B5", "$35F7"]},
        # Pal 7 LO: approved D1 water
        {
            "first": 75,
            "words": [
                _c555(3, 4, 5), _c555(9, 8, 7), _c555(13, 12, 10), _c555(19, 17, 13),
                _c555(4, 7, 13), _c555(6, 12, 18), _c555(11, 17, 23),
            ],
        },
        # Pal 7 HI: approved D1 pits / dark ceiling
        {
            "first": 83,
            "words": [
                _c555(2, 1, 2), _c555(6, 5, 6), "$0000", "$0000",
                _c555(15, 10, 6), _c555(3, 2, 3), _c555(3, 2, 3),
            ],
        },
    ]


def _make_pal16_from_words(hex_words: list[str]) -> list[int]:
    vals = [int(w.lstrip("$"), 16) for w in hex_words]
    return [0] + vals + [0] * (15 - len(vals))


def _quantize_md03_box(
    im: Image.Image,
    x: int,
    y: int,
    tw: int,
    th: int,
    *,
    clean_grass: bool = True,
) -> list[list[list[list[int]]]]:
    """Crop `(x, y, tw*8, th*8)` from `md03` and quantize into `1..7` stone indices."""
    sub = im.crop((x, y, x + tw * 8, y + th * 8)).convert("RGBA")
    px = sub.load()
    for py in range(th * 8):
        for px_i in range(tw * 8):
            r, g, b, _a = px[px_i, py]
            if (r, g, b) == (255, 0, 255):
                px[px_i, py] = (0, 0, 0, 255)
            elif clean_grass and (r, g, b) == (96, 112, 0):
                # Map MC green floor-lip bleed cleanly to dark outline shade 1
                px[px_i, py] = (0, 0, 0, 255)
    return mcgfx.quantize_image_grid(sub, tw, th, MD03_STONE_RAMP, mode="ramp", forbid_zero=True)


def _quantize_md03_teal_key_center(im: Image.Image, x: int, y: int) -> list[list[list[list[int]]]]:
    """Quantize a 16x16 md03 locked door center keeping silver keyhole bright (5..7)
    and teal plate medium-dark (1..4) for crisp contrast under Pal 2."""
    sub = im.crop((x, y, x + 16, y + 16)).convert("RGB")
    out: list[list[list[list[int]]]] = []
    for tr in range(2):
        row_t: list[list[list[int]]] = []
        for tc in range(2):
            tile = [[1] * 8 for _ in range(8)]
            for py in range(8):
                for px_i in range(8):
                    r, g, b = sub.getpixel((tc * 8 + px_i, tr * 8 + py))
                    lum = 0.299 * r + 0.587 * g + 0.114 * b
                    is_teal_plate = (g > r + 10) and (b < g + 20)
                    if not is_teal_plate and r >= 80 and g >= 80 and b >= 80:
                        if lum < 110:
                            tile[py][px_i] = 4
                        elif lum < 155:
                            tile[py][px_i] = 5
                        elif lum < 205:
                            tile[py][px_i] = 6
                        else:
                            tile[py][px_i] = 7
                    else:
                        if lum < 30:
                            tile[py][px_i] = 1
                        elif lum < 70:
                            tile[py][px_i] = 2
                        elif lum < 115:
                            tile[py][px_i] = 3
                        elif lum < 155:
                            tile[py][px_i] = 4
                        else:
                            tile[py][px_i] = 5
            row_t.append(tile)
        out.append(row_t)
    return out


def _quantize_luminance_box(
    im: Image.Image,
    x: int,
    y: int,
    tw: int,
    th: int,
    *,
    thresholds: tuple[int, int, int, int, int, int] = (28, 65, 102, 142, 182, 222),
    max_idx: int = 7,
) -> list[list[list[list[int]]]]:
    """Quantize a neutral/gold emblem or shutter region cleanly across indices 1..max_idx."""
    sub = im.crop((x, y, x + tw * 8, y + th * 8)).convert("RGB")
    out: list[list[list[list[int]]]] = []
    for tr in range(th):
        row_t: list[list[list[int]]] = []
        for tc in range(tw):
            tile = [[1] * 8 for _ in range(8)]
            for py in range(8):
                for px_i in range(8):
                    r, g, b = sub.getpixel((tc * 8 + px_i, tr * 8 + py))
                    lum = 0.299 * r + 0.587 * g + 0.114 * b
                    idx = 1
                    for thr in thresholds:
                        if lum >= thr:
                            idx += 1
                    tile[py][px_i] = min(max_idx, idx)
            row_t.append(tile)
        out.append(row_t)
    return out


def quantize_md03_grandexit_6x4(im: Image.Image) -> list[list[list[list[int]]]]:
    """Quantize un-clipped md03 Grandexit_S (432, 48, 48x32) with magenta->1 and exterior
    top-left/top-right rounded pier corner black->0 (zero synthetic rim/outline borders)."""
    sub = im.crop((432, 48, 480, 80)).convert("RGBA")
    w, h = sub.size  # 48 x 32

    # Exterior corner transparency: floodfill (0,0,0) ONLY within the rounded top-left & top-right
    # pier outer cutaways (x < 6 or x >= 42, y < 6) so inner archway shadow stays solid 1!
    outside_corner: set[tuple[int, int]] = set()
    seeds = [
        (px_i, py)
        for py in range(6)
        for px_i in list(range(6)) + list(range(42, 48))
        if (px_i in (0, 47) or py == 0) and sub.getpixel((px_i, py))[:3] == (0, 0, 0)
    ]
    stack = list(seeds)
    outside_corner.update(seeds)
    while stack:
        cx, cy = stack.pop()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = cx + dx, cy + dy
            if (0 <= nx < 6 or 42 <= nx < 48) and 0 <= ny < 6:
                if (nx, ny) not in outside_corner and sub.getpixel((nx, ny))[:3] == (0, 0, 0):
                    outside_corner.add((nx, ny))
                    stack.append((nx, ny))

    exact_lut: dict[tuple[int, int, int], int] = {
        (0, 0, 0): 1,
        (255, 0, 255): 1,
        (32, 32, 24): 2,
        (56, 56, 16): 3,
        (72, 72, 24): 4,
        (112, 88, 40): 5,
        (152, 120, 56): 6,
        (176, 128, 56): 6,
        (192, 152, 72): 6,
        (176, 184, 64): 6,
        (184, 144, 104): 7,
        (216, 168, 120): 7,
        (192, 208, 104): 7,
    }
    grid = [[[[1] * 8 for _ in range(8)] for _ in range(6)] for _ in range(4)]
    for py in range(h):
        for px_i in range(w):
            rgb = sub.getpixel((px_i, py))[:3]
            tr, tc = py // 8, px_i // 8
            ty, tx = py % 8, px_i % 8
            if (px_i, py) in outside_corner:
                grid[tr][tc][ty][tx] = 0
                continue
            val = exact_lut.get(rgb)
            if val is None:
                val = min(
                    range(len(MD03_STONE_RAMP)),
                    key=lambda idx: sum((rgb[k] - MD03_STONE_RAMP[idx][k]) ** 2 for k in range(3)),
                ) + 1
            grid[tr][tc][ty][tx] = min(7, max(1, val))
    return grid


def extract_md03_banisters(im: Image.Image) -> dict[int, list[list[int]]]:
    """Extract monotonic 1..7 md03 masonry banisters into Slot 3 ($0E0..$0E5, $0F0..$0F4).

    Tile roles in vanilla objects (0x022, 0x069, 0x088, 0x05D):
      - $0E1: 8x8 square corner post (0x022 / 0x069 endpoints)
      - $0E2: 8px horizontal rail (0x022 body)
      - $0E3: 8px vertical rail (0x069 body)
      - $0E0 / $0F0 / $0F1 / $0E4 / $0F3: left half of symmetric 16px stone pillar
        (paired horizontally with H-flip in 0x088 and 0x05D caps)
      - $0F4 / $0F2 / $0E5: 24px tall horizontal masonry parapet (0x05D rows 0..2)
    """
    rh = _quantize_md03_box(im, 432, 0, 6, 2)
    rv = _quantize_md03_box(im, 368, 0, 2, 6)

    rh_flat_rows = rh[0][2][0:3] + [rh[0][2][4], rh[1][2][2]] + rh[1][2][5:8]
    rv_cols = [0, 1, 2, 4]
    rv_flat: list[list[int]] = []
    for py in range(8):
        l4 = [rv[2][0][py][cx] for cx in rv_cols]
        r4 = [rv[2][1][py][7 - cx] for cx in reversed(rv_cols)]
        rv_flat.append(l4 + r4)

    post_q = [[rh[0][0][py][px] for px in range(4)] for py in range(4)]
    post_8 = [row + list(reversed(row)) for row in post_q]
    post_8 = post_8 + [r[:] for r in reversed(post_8)]

    # 24px horizontal parapet body matching 16px pillar height across rows 0..2 of 0x05D:
    # row 0 ($0F4) = top coping, row 1 ($0F2) = smooth brick stone face, row 2 ($0E5) = bottom bevel
    parapet_mid = [
        rh[0][2][5][:],
        rh[0][2][5][:],
        rh[1][2][0][:],
        rh[1][2][1][:],
        rh[1][2][2][:],
        rh[1][2][2][:],
        rh[1][2][3][:],
        rh[1][2][3][:],
    ]

    return {
        0x20: rv[0][0],                    # $0E0: pillar top-left cap (mirrors seamlessly via H-flip)
        0x21: post_8,                      # $0E1: 8x8 square post
        0x22: rh_flat_rows,                # $0E2: 8px horizontal rail
        0x23: rv_flat,                     # $0E3: 8px vertical rail
        0x24: d6b._vflip_tile(rv[0][0]),   # $0E4: pillar bottom-left base (matches $0E0/$0F1)
        0x25: rh[1][2],                    # $0E5: 24px horizontal parapet bottom bevel (0x05D row 2)
        0x30: rv[1][0],                    # $0F0: pillar upper-mid segment (0x088 top 2x2)
        0x31: rv[2][0],                    # $0F1: pillar mid-left segment (0x05D row 1 / 0x088 bot)
        0x32: parapet_mid,                 # $0F2: 24px horizontal parapet middle face (0x05D row 1)
        0x33: rv[2][0],                    # $0F3: pillar repeating body (0x088 shaft)
        0x34: rh[0][2],                    # $0F4: 24px horizontal parapet top coping (0x05D row 0)
    }


def _miter_tile(
    t_top_or_right: list[list[int]],
    t_bot_or_left: list[list[int]],
    *,
    anti: bool = False,
    top_right_first: bool = True,
) -> list[list[int]]:
    """Blend two 8x8 tiles cleanly along the 45-degree corner seam."""
    out = [[1] * 8 for _ in range(8)]
    for y in range(8):
        for x in range(8):
            diff = (x + y - 7) if anti else (x - y)
            if diff > 0:
                out[y][x] = t_top_or_right[y][x] if top_right_first else t_bot_or_left[y][x]
            elif diff < 0:
                out[y][x] = t_bot_or_left[y][x] if top_right_first else t_top_or_right[y][x]
            else:
                va = t_top_or_right[y][x]
                vb = t_bot_or_left[y][x]
                # Preserve dark mortar ridges cleanly along the 45-degree seam
                out[y][x] = max(1, min(va, vb)) if min(va, vb) <= 2 else max(va, vb)
    return out


def build_mitered_corners(
    wn: list[list[list[list[int]]]],
    ws: list[list[list[list[int]]]],
    ww: list[list[list[list[int]]]],
) -> dict[str, tuple[list[list[list[list[int]]]], list[list[tuple[bool, bool]]]]]:
    """Return all 8 corner tile grids (4x4 [r][c]) and H/V flip matrices so every
    straight wall edge matches N/S/W/E walls with 0 pixel mismatch."""
    we = [[d6b._hflip_tile(t) for t in reversed(row)] for row in ww]

    def make_grid(kind: str) -> tuple[list[list[list[list[int]]]], list[list[tuple[bool, bool]]]]:
        tiles: list[list[list[list[int]]]] = [[[[0] * 8 for _ in range(8)] for _ in range(4)] for _ in range(4)]
        flips: list[list[tuple[bool, bool]]] = [[(False, False) for _ in range(4)] for _ in range(4)]
        for r in range(4):
            for c in range(4):
                tn = wn[r][c & 1]
                ts = ws[r][c & 1]
                tw = ww[r & 1][c]
                te = we[r & 1][c]
                if kind == "100":  # Outer NW: c > r -> N, r > c -> W
                    if c > r:
                        tiles[r][c] = tn
                    elif r > c:
                        tiles[r][c] = tw
                    else:
                        tiles[r][c] = _miter_tile(tn, tw, anti=False, top_right_first=True)
                elif kind == "101":  # Outer SW: r + c < 3 -> W, r + c > 3 -> S
                    if r + c < 3:
                        tiles[r][c] = tw
                    elif r + c > 3:
                        tiles[r][c] = ts
                    else:
                        tiles[r][c] = _miter_tile(ts, tw, anti=True, top_right_first=True)
                elif kind == "102":  # Outer NE: r + c < 3 -> N, r + c > 3 -> E
                    if r + c < 3:
                        tiles[r][c] = tn
                    elif r + c > 3:
                        tiles[r][c] = te
                        flips[r][c] = (True, False)
                    else:
                        tiles[r][c] = _miter_tile(te, tn, anti=True, top_right_first=True)
                elif kind == "103":  # Outer SE: c > r -> E, r > c -> S
                    if c > r:
                        tiles[r][c] = te
                        flips[r][c] = (True, False)
                    elif r > c:
                        tiles[r][c] = ts
                    else:
                        tiles[r][c] = _miter_tile(te, ts, anti=False, top_right_first=True)
                elif kind == "104":  # Inner NW: c > r -> W, r > c -> N
                    if c > r:
                        tiles[r][c] = tw
                    elif r > c:
                        tiles[r][c] = tn
                    else:
                        tiles[r][c] = _miter_tile(tw, tn, anti=False, top_right_first=True)
                elif kind == "105":  # Inner SW: r + c < 3 -> S, r + c > 3 -> W
                    if r + c < 3:
                        tiles[r][c] = ts
                    elif r + c > 3:
                        tiles[r][c] = tw
                    else:
                        tiles[r][c] = _miter_tile(tw, ts, anti=True, top_right_first=True)
                elif kind == "106":  # Inner NE: r + c < 3 -> E, r + c > 3 -> N
                    if r + c < 3:
                        tiles[r][c] = te
                        flips[r][c] = (True, False)
                    elif r + c > 3:
                        tiles[r][c] = tn
                    else:
                        tiles[r][c] = _miter_tile(tn, te, anti=True, top_right_first=True)
                elif kind == "107":  # Inner SE: c > r -> S, r > c -> E
                    if c > r:
                        tiles[r][c] = ts
                    elif r > c:
                        tiles[r][c] = te
                        flips[r][c] = (True, False)
                    else:
                        tiles[r][c] = _miter_tile(ts, te, anti=False, top_right_first=True)
        return tiles, flips

    return {k: make_grid(k) for k in ("100", "101", "102", "103", "104", "105", "106", "107")}


def _collect_rom_object_ids(rom: bytes, rooms: list[int]) -> set[int]:
    """Parse all Type 1/2/3 object IDs placed across `rooms` directly from `rom`."""
    table = gwp.room_object_table(rom, rooms)
    oids: set[int] = set()
    for r in rooms:
        p = gwp.snes_pc(table + 3 * r)
        addr = int.from_bytes(rom[p : p + 3], "little")
        off = gwp.snes_pc(addr) + 2  # skip floor byte & layout byte
        layer = 0
        while layer < 3 and off + 1 < len(rom):
            b0, b1 = rom[off], rom[off + 1]
            if b0 == 0xFF and b1 == 0xFF:
                off += 2
                layer += 1
                continue
            if b0 == 0xF0 and b1 == 0xFF:
                break
            if off + 2 >= len(rom):
                break
            b2 = rom[off + 2]
            off += 3
            if b2 >= 0xF8:
                oid = 0xF80 | ((b2 - 0xF8) << 4) | ((b1 & 3) << 2) | (b0 & 3)
            elif b0 >= 0xFC:
                oid = 0x100 + (b2 & 0x3F)
            else:
                oid = b2
            oids.add(oid)
    return oids


def audit_d1_used_slot03_chars(rom: bytes) -> set[int]:
    """Return every Slot 0..3 ($000..$0FF) char drawn by non-wall objects or floors in D1."""
    rooms = [int(r, 16) for r in D1_ROOMS]
    wall_cids = {0x01, 0x02, 0x03, 0x04, 0x61, 0x62, 0x63, 0x64} | set(range(0x100, 0x110))
    used = set(gwp.floor_chars(rom, rooms))
    for oid in sorted(_collect_rom_object_ids(rom, rooms)):
        if oid in wall_cids or oid < 0:
            continue
        try:
            if oid < 0x140:
                if 0xF8 <= oid < 0x100:
                    continue
                pc = gwp.OBJ_TABLE_PC + gwp.obj_offset(rom, oid)
                n = 16 if oid >= 0x100 else gwp.span_words(oid)
            elif 0xF80 <= oid <= 0xFFF:
                pc = gwp.OBJ_TABLE_PC + gwp.rom_word(rom, 0x8470 + (oid - 0xF80) * 2)
                n = 16
            else:
                continue
            ws = [gwp.rom_word(rom, pc + 2 * i) for i in range(n)]
        except Exception:
            continue
        for w in ws:
            ch = w & 0x3FF
            if ch < 0x100:
                used.add(ch)
    used |= EXPLICIT_PROTECTED_CHARS
    used -= BANISTER_CHARS
    return used


def build_md03_dfr1_stamps(
    im: Image.Image,
    wn: list[list[list[list[int]]]],
    ws: list[list[list[list[int]]]],
    ww: list[list[list[list[int]]]],
) -> tuple[
    dict[str, tuple[list[list[list[list[int]] | None]], Any, str]],
    dict[tuple[str, int, int], int],
]:
    """Build un-clipped 6x4 / 4x6 / 10x6 md03 DFR1 stamps."""
    we = [[d6b._hflip_tile(t) for t in reversed(row)] for row in ww]

    # Native 6x4 / 4x6 small-key door frames (no boxed clipping, no synthetic borders)
    key_n = _quantize_md03_box(im, 336, 128, 6, 4)
    key_n_lock = _quantize_md03_teal_key_center(im, 352, 144)
    for r in range(2):
        for c in range(2):
            key_n[2 + r][2 + c] = key_n_lock[r][c]

    key_s = _quantize_md03_box(im, 432, 128, 6, 4)
    key_s_lock = _quantize_md03_teal_key_center(im, 448, 128)
    for r in range(2):
        for c in range(2):
            key_s[r][2 + c] = key_s_lock[r][c]

    key_w = _quantize_md03_box(im, 448, 80, 4, 6)
    key_w_lock = _quantize_md03_teal_key_center(im, 464, 96)
    for r in range(2):
        for c in range(2):
            key_w[2 + r][2 + c] = key_w_lock[r][c]
    key_e = [[d6b._hflip_tile(t) for t in reversed(row)] for row in key_w]

    # Open passages: preserve outer frame & threshold jambs while leaving inner floor open ($FFFF)
    passage_n = [[d6b._clone_tile(t) for t in row] for row in key_n]
    passage_s = [[d6b._clone_tile(t) for t in row] for row in key_s]
    passage_w = [[d6b._clone_tile(t) for t in row] for row in key_w]
    for c in (2, 3):
        passage_n[2][c] = None  # type: ignore[assignment]
        passage_n[3][c] = None  # type: ignore[assignment]
        passage_s[0][c] = None  # type: ignore[assignment]
        passage_s[1][c] = None  # type: ignore[assignment]
    for r in (2, 3):
        passage_w[r][2] = None  # type: ignore[assignment]
        passage_w[r][3] = None  # type: ignore[assignment]
    passage_e = [[None if t is None else d6b._hflip_tile(t) for t in reversed(row)] for row in passage_w]

    # Bigkey N from (416, 208) coping on top; Bigkey S from (416, 160) coping on bottom
    bk_n_center = _quantize_luminance_box(im, 432, 232, 2, 2)
    bigkey_n = [[d6b._clone_tile(t) for t in row] for row in key_n]
    for r in range(2):
        for c in range(2):
            bigkey_n[2 + r][2 + c] = bk_n_center[r][c]

    bk_s_center = _quantize_luminance_box(im, 432, 168, 2, 2)
    bigkey_s = [[d6b._clone_tile(t) for t in row] for row in key_s]
    for r in range(2):
        for c in range(2):
            bigkey_s[r][2 + c] = bk_s_center[r][c]
    # Keep top 2px threshold outline from Key_S so Bigkey_S separates cleanly from room floor
    for c in (2, 3):
        bigkey_s[0][c][0] = key_s[0][c][0][:]
        bigkey_s[0][c][1] = key_s[0][c][1][:]

    # Shutters: N=(400,0,16x16), S=(416,0,16x16), W=(384,0,16x16), E=hflip(W)
    sh_n_center = _quantize_luminance_box(im, 400, 0, 2, 2, thresholds=(28, 65, 105, 150, 195, 235), max_idx=5)
    shutter_n = [[d6b._clone_tile(t) for t in row] for row in key_n]
    for r in range(2):
        for c in range(2):
            shutter_n[2 + r][2 + c] = sh_n_center[r][c]

    sh_s_center = _quantize_luminance_box(im, 416, 0, 2, 2, thresholds=(28, 65, 105, 150, 195, 235), max_idx=5)
    shutter_s = [[d6b._clone_tile(t) for t in row] for row in key_s]
    for r in range(2):
        for c in range(2):
            shutter_s[r][2 + c] = sh_s_center[r][c]

    sh_w_center = _quantize_luminance_box(im, 384, 0, 2, 2, thresholds=(28, 65, 105, 150, 195, 235), max_idx=5)
    shutter_w = [[d6b._clone_tile(t) for t in row] for row in key_w]
    for r in range(2):
        for c in range(2):
            shutter_w[2 + r][2 + c] = sh_w_center[r][c]
    shutter_e = [[d6b._hflip_tile(t) for t in reversed(row)] for row in shutter_w]

    # Spiral stairs 0x138/0x139 (preserve vanilla center glyphs via D6_FIXED_STAIR_WORDS)
    stair_up = [[d6b._clone_tile(t) for t in row] for row in passage_n]
    stair_down = [[d6b._clone_tile(t) for t in row] for row in passage_n]
    for r in (2, 3):
        for c in (2, 3):
            stair_up[r][c] = None  # type: ignore[assignment]
            stair_down[r][c] = None  # type: ignore[assignment]

    # Bombable walls (Pal 5): straight wall texture + crisp crack / carved blast opening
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

    # Monumental 10x6 Grandexit_S: rows 0..1 = $FFFF; rows 2..5 flanked by Pal 5 md03_wall_s,
    # center 6x4 = un-clipped sunlit (432, 48, 48x32) in Pal 2!
    ge_center = quantize_md03_grandexit_6x4(im)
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

    stamps: dict[str, tuple[list[list[list[list[int]] | None]], Any, str]] = {
        "Passage_N": (passage_n, 2, "N"),
        "Passage_S": (passage_s, 2, "S"),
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
    return stamps, dict(d6b.D6_FIXED_STAIR_WORDS)


def _tile_word(ch: int, pal: int, hf: bool, vf: bool, prio: bool) -> int:
    return (
        (0x8000 if vf else 0)
        | (0x4000 if hf else 0)
        | (0x2000 if prio else 0)
        | ((pal & 7) << 10)
        | (ch & 0x3FF)
    )


def _word_str(ch: int, pal: int, hf: bool = False, vf: bool = False, prio: bool = False) -> str:
    return f"${_tile_word(ch, pal, hf, vf, prio):04X}"


def _build_d1(rom_path: Path) -> None:
    rom = rom_path.read_bytes()
    rom_sha = hashlib.sha256(rom).hexdigest()
    im3 = Image.open(MD03_PNG).convert("RGBA")

    # Verify all 23 D1/S3 rooms match base_blockset=0x07, base_palette=0x10
    rooms_int = [int(r, 16) for r in D1_ROOMS]
    for r in rooms_int:
        bs, pal = gwp.room_blockset_palette(rom, r)
        assert (bs, pal) == (0x07, 0x10), f"Room 0x{r:03X} unexpected header bs={bs:02X} pal={pal:02X}"

    slots_base = gwp.effective_slots(rom, 0x07)  # [0x00, 0x01, 0x11, 0x0C, ...]
    slots_3bpp: dict[int, list[list[list[int]]]] = {
        0: mck.load_rom_sheet_3bpp(rom, slots_base[0]),
        1: mck.load_rom_sheet_3bpp(rom, slots_base[1]),
        2: mck.load_rom_sheet_3bpp(rom, slots_base[2]),
        3: mck.load_rom_sheet_3bpp(rom, slots_base[3]),
    }

    # Audit used chars across Slots 0..3; reserve explicitly protected quads & spiral stairs
    used_chars = audit_d1_used_slot03_chars(rom)
    # Allocate walls/corners first across Slot 3 -> Slot 1 -> Slot 2 -> Slot 0
    free_wall_pool = [
        c
        for lo in (0x0C0, 0x040, 0x080, 0x000)
        for c in range(lo, lo + 0x40)
        if c not in used_chars and c not in BANISTER_CHARS
    ]

    # 1. Extract straight 4-tile md03 walls (zero $0CAC/$0CAD grass-fringe artifacts)
    wn = _quantize_md03_box(im3, 256, 0, 2, 4)
    ws = _quantize_md03_box(im3, 256, 32, 2, 4)
    ww = _quantize_md03_box(im3, 224, 0, 4, 2)

    # 2. Monotonic md03 masonry banisters directly in Slot 3 ($0E0..$0E5, $0F0..$0F4)
    ban_tiles = extract_md03_banisters(im3)
    for loc, tile in ban_tiles.items():
        slots_3bpp[3][loc] = [row[:] for row in tile]

    # 3. Seamless mitered corners (100..107) and 45-degree diagonals (009..014)
    corners = build_mitered_corners(wn, ws, ww)
    floor_sample = [[[3] * 8 for _ in range(8)]]
    _, _, diags, _ = d6b._wall_motifs(wn, ws, ww, floor_sample[0])

    # Keep tile_type buckets (solid=0x01, walkable=0x00, ledge_ns=0x28, ledge_we=0x2A)
    # strictly disjoint so deduplication never merges cells with different collision!
    solid_pool: list[list[list[int]]] = []
    solid_refs: dict[tuple[str, int, int], tuple[int, bool, bool]] = {}

    def reg_solid(key: tuple[str, int, int], tile: list[list[int]], base_hf: bool = False) -> None:
        solid_refs[key] = (len(solid_pool), base_hf, False)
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

    # Outer & inner corners diagonal & solid cells (straight edges already match wn/ws/ww)
    walkable_corner_keys = {("100", 3, 3), ("101", 0, 3), ("102", 3, 0), ("103", 0, 0),
                            ("104", 3, 3), ("105", 0, 3), ("106", 3, 0), ("107", 0, 0)}
    for k, (grid, flips) in corners.items():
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

    wall_cells_needed = len(u_solid) + len(walkable_tiles) + len(ledge_ns_tiles) + len(ledge_we_tiles)
    assert wall_cells_needed <= len(free_wall_pool), (
        f"Need {wall_cells_needed} wall cells, only {len(free_wall_pool)} free"
    )
    cursor = 0

    def alloc_wall_cell(tile: list[list[int]]) -> int:
        nonlocal cursor
        ch = free_wall_pool[cursor]
        cursor += 1
        slots_3bpp[ch >> 6][ch & 0x3F] = [row[:] for row in tile]
        return ch

    solid_chars = [alloc_wall_cell(t) for t in u_solid]
    walk_chars = [alloc_wall_cell(t) for t in walkable_tiles]
    ledge_ns_chars = [alloc_wall_cell(t) for t in ledge_ns_tiles]
    ledge_we_chars = [alloc_wall_cell(t) for t in ledge_we_tiles]

    wall_targets = set(solid_chars) | set(walk_chars) | set(ledge_ns_chars) | set(ledge_we_chars)

    def get_solid(key: tuple[str, int, int]) -> tuple[int, bool, bool]:
        pool_idx, _, _ = solid_refs[key]
        u_idx, hf, vf = s_refs[pool_idx]
        return solid_chars[u_idx], hf, vf

    # Straight tile-char grids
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
    we_ref = [
        [(ch, not hf, vf) for ch, hf, vf in reversed(row)]
        for row in ww_ref
    ]

    # Build WallSel classes
    def col_major_words(grid_refs: list[list[tuple[int, bool, bool]]], pal: int) -> list[str]:
        # Straight N/S are 2x4 column-major; corners are 4x4 column-major
        h, w = len(grid_refs), len(grid_refs[0])
        return [
            _word_str(grid_refs[r][c][0], pal, grid_refs[r][c][1], grid_refs[r][c][2])
            for c in range(w)
            for r in range(h)
        ]

    def row_major_words(grid_refs: list[list[tuple[int, bool, bool]]], pal: int) -> list[str]:
        return [
            _word_str(ch, pal, hf, vf)
            for row in grid_refs
            for ch, hf, vf in row
        ]

    # Sunken lower walls (003/004/063/064, pal=4) substitute jumpable ledges ($28/$2A) on outer rims
    wn_low = [[(ledge_ns_chars[0], False, False), (ledge_ns_chars[1], False, False)]] + wn_ref[1:]
    ws_low = ws_ref[:3] + [[(ledge_ns_chars[0], False, True), (ledge_ns_chars[1], False, True)]]
    ww_low = [[(ledge_we_chars[r], False, False)] + ww_ref[r][1:] for r in range(2)]
    we_low = [[(ch, not hf, vf) for ch, hf, vf in reversed(ww_low[r])] for r in range(2)]

    # Corner 4x4 reference matrices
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
        return [_word_str(ch, pal, ch_hf ^ hf, ch_vf ^ vf) for ch, ch_hf, ch_vf in seq]

    classes: dict[str, list[str]] = {
        "034": ["$0973"],
        "071": ["$0973"],
        "001": col_major_words(wn_ref, 5),
        "002": col_major_words(ws_ref, 5),
        "061": row_major_words(ww_ref, 5),
        "062": row_major_words(we_ref, 5),
        "003": col_major_words(wn_low, 4),
        "004": col_major_words(ws_low, 4),
        "063": row_major_words(ww_low, 4),
        "064": row_major_words(we_low, 4),
    }
    for upper_id, lower_id in zip(
        ("100", "101", "102", "103", "104", "105", "106", "107"),
        ("108", "109", "10A", "10B", "10C", "10D", "10E", "10F"),
    ):
        classes[upper_id] = col_major_words(corner_refs(upper_id, sunken=False), 5)
        classes[lower_id] = col_major_words(corner_refs(upper_id, sunken=True), 4)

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

    # Re-tag wall decor classes (03A/03B/076/077/081/082) from olive Pal 4 LO to Pal 2 crimson stone
    for decor_cid in (0x03A, 0x03B, 0x076, 0x077, 0x081, 0x082):
        pc = gwp.OBJ_TABLE_PC + gwp.obj_offset(rom, decor_cid)
        n = gwp.span_words(decor_cid)
        decor_words = []
        for idx in range(n):
            wd = gwp.rom_word(rom, pc + 2 * idx)
            if ((wd >> 10) & 7) == 4:
                wd = (wd & ~0x1C00) | (2 << 10)
            decor_words.append(f"${wd:04X}")
        classes[f"{decor_cid:03X}"] = decor_words

    # 4. Tile collision types
    tile_types: dict[int, int] = {}
    for ch in solid_chars:
        tile_types[ch] = 0x01
    for ch in walk_chars:
        tile_types[ch] = 0x00
    for ch in ledge_ns_chars:
        tile_types[ch] = 0x28
    for ch in ledge_we_chars:
        tile_types[ch] = 0x2A

    # 5. DFR1 door frames packed into remaining truly free cells across Slots 0/2/1/3
    free_door_pool = free_wall_pool[cursor:]
    stamps, fixed_words = build_md03_dfr1_stamps(im3, wn, ws, ww)
    # Pre-bind walkable inner floor-lip cells on bombable walls & Grandexit_S flanking
    # so they match straight walls 001/002/061/062 (tile_type=0x00) with 0 extra cells.
    lip_bindings: dict[tuple[str, int, int], tuple[int, bool, bool]] = {}
    for c in range(6):
        lip_bindings[("Sealed_N", 3, c)] = (walk_chars[c & 1], False, False)
        lip_bindings[("Blasted_N", 3, c)] = (walk_chars[c & 1], False, False)
        lip_bindings[("Sealed_S", 0, c)] = (walk_chars[2 + (c & 1)], False, False)
        lip_bindings[("Blasted_S", 0, c)] = (walk_chars[2 + (c & 1)], False, False)
    for r in range(6):
        lip_bindings[("Sealed_W", r, 3)] = (walk_chars[4 + (r & 1)], False, False)
        lip_bindings[("Blasted_W", r, 3)] = (walk_chars[4 + (r & 1)], False, False)
        lip_bindings[("Sealed_E", r, 0)] = (walk_chars[4 + (r & 1)], True, False)
        lip_bindings[("Blasted_E", r, 0)] = (walk_chars[4 + (r & 1)], True, False)
    for c in (0, 1, 8, 9):
        lip_bindings[("Grandexit_S", 2, c)] = (walk_chars[2 + (c & 1)], False, False)

    positions: list[tuple[str, int, int, list[list[int]]]] = []
    for name, (grid, _pal_spec, _face) in stamps.items():
        for r, row in enumerate(grid):
            for c, tile in enumerate(row):
                if (name, r, c) in fixed_words or (name, r, c) in lip_bindings or tile is None:
                    continue
                positions.append((name, r, c, tile))

    # Allow Pal-5 wall cells (solid_chars) to be shared by Grandexit_S flanking & Bomb walls,
    # keeping walkable/ledge cells strictly separated from general solid door tiles.
    initial_door_tiles = [slots_3bpp[ch >> 6][ch & 0x3F] for ch in solid_chars]
    u_all_door, d_refs = mcgfx.deduplicate_tiles_with_flips(
        [t for _, _, _, t in positions],
        initial_tiles=initial_door_tiles,
    )
    extra_door_tiles = u_all_door[len(initial_door_tiles) :]
    assert len(extra_door_tiles) <= len(free_door_pool), (
        f"Need {len(extra_door_tiles)} DFR1 door cells, only {len(free_door_pool)} free"
    )
    door_alloc = free_door_pool[: len(extra_door_tiles)]
    for ch, tile in zip(door_alloc, extra_door_tiles):
        slots_3bpp[ch >> 6][ch & 0x3F] = [row[:] for row in tile]
    door_char_seq = list(solid_chars) + door_alloc
    door_mod = set(door_alloc)

    lookup = dict(lip_bindings)
    for (name, r, c, _), (idx, hf, vf) in zip(positions, d_refs):
        lookup[(name, r, c)] = (door_char_seq[idx], hf, vf)

    stamps_json: dict[str, Any] = {}
    asm_lines = [
        f"; Generated {KIT_NAME} 4-tile md03 Toadstool Crimson DFR1 patterns & lookup.",
        f"; Strictly isolated inside Bank {STREAM_BANK} (${DFR1_ORG_SNES:06X}..${DFR1_END_SNES - 1:06X}).",
        "",
        "pushpc",
        f"org ${DFR1_ORG_SNES:06X} ; @manifest-org-bank={STREAM_BANK}",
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
                prio = (
                    (face == "N" and r == 0)
                    or (face == "S" and r == h - 1)
                    or (face in ("W", "E") and r in (0, h - 1))
                )
                words.append(_tile_word(ch, pal, hf, vf, prio))
        sym = f"{DFR1_PREFIX}Art_{name}"
        stamps_json[sym] = {"width": w, "height": h, "words": [f"{wd:04X}" for wd in words]}
        asm_lines.append(f"{sym}:")
        for r in range(h):
            asm_lines.append("  dw " + ", ".join(f"${words[r * w + c]:04X}" for c in range(w)))

    offsets_map = dict(d6b.D6_DFR1_NATIVE_OFFSETS)
    offsets_map["2836"] = "Shutter_N"
    offsets_map["2AF8"] = "Shutter_S"
    native_patterns = {
        off: f"{DFR1_PREFIX}Art_{sname}"
        for off, sname in sorted(offsets_map.items(), key=lambda kv: int(kv[0], 16))
    }
    asm_lines.append(f"{DFR1_PREFIX}Door_PatternLookup:")
    for off, sym in native_patterns.items():
        asm_lines.append(f"  dw ${off}, {sym}")
    asm_lines.append("  dw $FFFF")
    asm_lines.append("")
    asm_lines.append(
        f'assert pc() <= ${DFR1_END_SNES:06X}, "D1 grotto door patterns exceeded '
        f'${DFR1_ORG_SNES:06X}-${DFR1_END_SNES - 1:06X}"'
    )
    asm_lines.append("pullpc")

    mc_dir = REPO / f"Dungeons/Data/mc_kits/{KIT_NAME}"
    mc_dir.mkdir(parents=True, exist_ok=True)
    df_json_rel = f"Dungeons/Data/mc_kits/{KIT_NAME}/d1_grotto_door_frames.json"
    df_asm_rel = f"Dungeons/Data/mc_kits/{KIT_NAME}/d1_grotto_door_patterns.asm"
    df_doc = {
        "format_version": 1,
        "material": KIT_NAME,
        "room_styles": ["8F"],
        "placement": "native_door",
        "coordinate_unit": "tile8",
        "floor_word": "FFFF",
        "regular_faces": {
            "N": {"origin": [-1, 0], "size": [6, 4], "floor_sample": [0, 2]},
            "S": {"origin": [-1, 0], "size": [6, 4], "floor_sample": [0, -2]},
            "W": {"origin": [0, -1], "size": [4, 6], "floor_sample": [2, 0]},
            "E": {"origin": [0, -1], "size": [4, 6], "floor_sample": [-2, 0]},
        },
        "south_fancy_exit": {
            "door_type": "0A",
            "stamp": f"{DFR1_PREFIX}Art_Grandexit_S",
            "origin": [-3, -2],
            "size": [10, 6],
        },
        "native_patterns": native_patterns,
        "stamps": stamps_json,
    }
    (REPO / df_json_rel).write_text(json.dumps(df_doc, indent=1) + "\n")
    (REPO / df_asm_rel).write_text("\n".join(asm_lines) + "\n")

    # Wire include in Dungeons/estate_door_frames.asm
    edf = REPO / "Dungeons/estate_door_frames.asm"
    edf_txt = edf.read_text()
    inc_line = f'incsrc "{df_asm_rel}"'
    if inc_line not in edf_txt:
        edf.write_text(edf_txt.rstrip() + "\n" + inc_line + "\n")

    # 6. Emit .slot{0,1,2,3}.txt + words.json + kit.json + remove obsolete d1_grotto_floor
    words_doc = {
        "profile": PROFILE_NAME,
        "source_rom_sha256": rom_sha,
        "base_rom_sha256": rom_sha,
        "reference_rom_sha256": None,
        "note": (
            "D1 Mushroom Grotto 4-tile Minish Cap md03 Toadstool Crimson Stone "
            "(seamless mitered 100..10F corners, un-clipped DFR1 doors, Pal $22)."
        ),
        "classes": classes,
    }
    (gwp.DATA_DIR / f"{PROFILE_NAME}.words.json").write_text(json.dumps(words_doc, indent=1) + "\n")

    sheets_meta: list[dict[str, Any]] = []
    for sl in (0, 1, 2, 3):
        txt = mck.tiles_to_txt(slots_3bpp[sl])
        raw = bytes(sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(txt)))
        assert raw == mck.tiles_to_3bpp_bytes(slots_3bpp[sl])
        src_name = f"{KIT_NAME}.slot{sl}.txt"
        (gwp.KITS_DIR / src_name).write_text(txt)
        sheets_meta.append({
            "slot": sl,
            "sheet": None,
            "remap_from": f"0x{slots_base[sl]:02X}",
            "copy_of": f"0x{slots_base[sl]:02X}",
            "source": src_name,
            "decoded_sha256": hashlib.sha256(raw).hexdigest(),
        })

    pal_splices = build_pal22_splices()
    kit_doc = {
        "kit": KIT_NAME,
        "inventory_id": "N1",
        "verdict": "routed",
        "profile": PROFILE_NAME,
        "stream_bank": STREAM_BANK,
        "sync_style": SYNC_STYLE,
        "source_rom_sha256": rom_sha,
        "origin_rom_sha256": rom_sha,
        "base_rom_sha256": rom_sha,
        "rooms": list(D1_ROOMS),
        "base_blockset": "0x07",
        "base_palette": "0x10",
        "private_row": None,
        "sheets": sheets_meta,
        "char_map": {},
        "in_place": [f"{ch:03X}" for ch in sorted(wall_targets | door_mod | BANISTER_CHARS)],
        "tile_types": {f"{ch:03X}": f"0x{tt:02X}" for ch, tt in sorted(tile_types.items())},
        "palette": {
            "id": "0x22",
            "copy_of": "0x10",
            "copy_offset": "0x05A0",
            "splices": pal_splices,
        },
        "blocked": [],
        "free_chars_left": len(free_door_pool) - len(extra_door_tiles),
        "note": "D1 Mushroom Grotto 4-tile md03 Toadstool Crimson Stone + un-clipped DFR1 doors.",
        "classes": list(classes.keys()),
        "door_frames": {
            "pattern_lookup": f"Oracle_{DFR1_PREFIX}Door_PatternLookup",
            "grand_exit_s": f"Oracle_{DFR1_PREFIX}Art_Grandexit_S",
            "stair_up_n": f"Oracle_{DFR1_PREFIX}Art_StairUp_N",
            "stair_down_n": f"Oracle_{DFR1_PREFIX}Art_StairDown_N",
            "json": df_json_rel,
        },
    }
    (gwp.KITS_DIR / f"{KIT_NAME}.kit.json").write_text(json.dumps(kit_doc, indent=1) + "\n")

    for old_rel in (
        "Dungeons/Data/kits/d1_grotto_floor.kit.json",
        "Dungeons/Data/wall_profiles/d1_grotto_floor.words.json",
    ):
        old_p = REPO / old_rel
        if old_p.exists():
            old_p.unlink()

    # Update wall_profiles.json profile 1 -> d1_a3052e1d
    wp_path = gwp.DATA_DIR / "wall_profiles.json"
    wp_doc = json.loads(wp_path.read_text())
    for p in wp_doc["profiles"]:
        if p["id"] == 1:
            p["name"] = PROFILE_NAME
            p["words"] = f"{PROFILE_NAME}.words.json"
            p["kit"] = KIT_NAME
    for g in wp_doc["groups"]:
        if g["name"] in ("d1", "d1_shrine23_extra"):
            g["profile"] = PROFILE_NAME
    wp_path.write_text(json.dumps(wp_doc, indent=1) + "\n")

    # 7. Export 4-page Yaze-editable PNG + 4bpp + .pal & register in yaze_editable_manifest.json
    edit_rel = f"Data/graphics/editable/mc_kits/{KIT_NAME}"
    edit_dir = REPO / edit_rel
    edit_dir.mkdir(parents=True, exist_ok=True)
    grid_4p: list[list[int]] = []
    for sl in (0, 1, 2, 3):
        grid_4p.extend(swk.tiles64_to_grid32(slots_3bpp[sl]))
    bin_rel = f"{edit_rel}/{KIT_NAME}_yaze_4bpp.bin"
    png_rel = f"{edit_rel}/{KIT_NAME}_editable.png"
    pal_walls_rel = f"{edit_rel}/walls_row5.pal"
    pal_doors_rel = f"{edit_rel}/doors_row2.pal"
    pal_sunken_rel = f"{edit_rel}/sunken_row4.pal"
    (REPO / bin_rel).write_bytes(kit4.encode_yaze_4bpp_sheet(grid_4p))

    wall_words = pal_splices[5]["words"]  # Pal 5 HI
    door_words = pal_splices[0]["words"]  # Pal 2 LO == Pal 2 HI
    sunken_words = pal_splices[3]["words"]  # Pal 4 HI

    entry = {
        "id": KIT_NAME,
        "category": "dungeon_kits",
        "label": "D1 Mushroom Grotto — 4-Tile MC md03 Walls & Un-clipped Doors — Toadstool Crimson Stone",
        "compiled_4bpp": bin_rel,
        "compiled_extra": [],
        "editable_png": png_rel,
        "yaze_4bpp_bin": bin_rel,
        "yaze_pal": pal_walls_rel,
        "companion_pals": {
            "doors": pal_doors_rel,
            "sunken": pal_sunken_rel,
        },
        "generator_script": "Scripts/Generate/build_d1_grotto_kit.py",
        "sync_command": f"python3 Scripts/Generate/sync_yaze_editable_art.py --import {KIT_NAME} --from-png",
        "palette_spec": {
            "primary": f"{KIT_NAME}_row5",
            "bgr555_words": _make_pal16_from_words(wall_words),
            "secondary": {
                "doors": _make_pal16_from_words(door_words),
                "sunken": _make_pal16_from_words(sunken_words),
            },
            "label": "d1_grotto_v6 Row 5 HI Walls + Row 2 Doors/Banisters + Row 4 HI Sunken (3BPP 0..7)",
            "editable_palette": False,
        },
        "tile_layout": {
            "kind": "linear_4bpp",
            "sheet_width": 128,
            "sheet_height": 128,
            "compiled_bytes": 8192,
            "pages": [
                {"offset": 0, "hex": "0x0000", "palette": "doors",
                 "label": f"Slot 0 ($00 remap) — {KIT_NAME} Doors, Stairs & Key Plates"},
                {"offset": 2048, "hex": "0x0800", "palette": "primary",
                 "label": f"Slot 1 ($01 remap) — {KIT_NAME} Walls & Corners"},
                {"offset": 4096, "hex": "0x1000", "palette": "doors",
                 "label": f"Slot 2 ($11 remap) — {KIT_NAME} Door Arches, Grandexit & Overflows"},
                {"offset": 6144, "hex": "0x1800", "palette": "primary",
                 "label": f"Slot 3 ($0C remap) — {KIT_NAME} Walls, Ledges & Banisters"},
            ],
        },
        "guardrails": {
            "max_bytes": 8192,
            "allowed_indices": [0, 1, 2, 3, 4, 5, 6, 7],
            "dma_budget": "4x 3BPP Bank-$74 WallSel_SyncStreamTable sheets (0 global $DF-$FE sheets used)",
            "strict_gutters": True,
        },
    }

    manifest = ysync.load_manifest()
    swk.upsert_manifest_asset(manifest, entry)
    swk.MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n")
    ysync.export_asset(entry, root=REPO)

    print(
        f"[OK] {KIT_NAME}: {len(wall_targets)} wall cells + {len(BANISTER_CHARS)} banisters "
        f"+ {len(door_mod)} door cells ({len(free_door_pool) - len(extra_door_tiles)} free left), "
        f"sync={SYNC_STYLE}, stream_bank={STREAM_BANK}"
    )


def _check_d1() -> int:
    manifest = ysync.load_manifest()
    entry = ysync.get_asset_entry(KIT_NAME, manifest)
    ok, detail = ysync.check_asset(entry, root=REPO)
    if not ok:
        print(f"[FAIL] {detail}", file=sys.stderr)
        return 1
    kit_doc = json.loads((gwp.KITS_DIR / f"{KIT_NAME}.kit.json").read_text())
    words_doc = json.loads((gwp.DATA_DIR / f"{PROFILE_NAME}.words.json").read_text())
    assert kit_doc["stream_bank"] == STREAM_BANK
    assert kit_doc["sync_style"] == SYNC_STYLE
    assert kit_doc["private_row"] is None
    assert kit_doc["palette"]["id"] == "0x22"
    in_place = {int(c, 16) for c in kit_doc["in_place"]}
    bad_prot = sorted(in_place & EXPLICIT_PROTECTED_CHARS)
    assert not bad_prot, f"Protected chars clobbered: {[f'{c:03X}' for c in bad_prot]}"
    assert len(words_doc["classes"]) == 44, f"Expected 44 wall classes, got {len(words_doc['classes'])}"
    print(f"[OK] --check passed: {detail}; 44 classes; 0 protected collisions")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, default=DEFAULT_ROM)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if args.check:
        return _check_d1()
    _build_d1(args.rom)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
