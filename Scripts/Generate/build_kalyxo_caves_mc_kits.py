#!/usr/bin/env python3
"""Build Wing 2 MC 4-tile kits: Kalyxo Caves ($8C-$8E, $9D-$9F) + Graveyard Cavern ($A6)."""
from __future__ import annotations

import argparse
from collections import deque
import hashlib
import json
import sys
from pathlib import Path
from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import interiors_mc_common as imc  # noqa: E402
import mc_dungeon_kit as mck  # noqa: E402
import stage_wall_kit as swk  # noqa: E402

CAVES_8C_ROOMS = [
    0x03C, 0x0E0, 0x0E1, 0x0E2, 0x0E8, 0x0EA, 0x0ED, 0x0F0, 0x0F1,
    0x0F8, 0x0F9, 0x0FA, 0x0FD, 0x0FE, 0x0FF, 0x10A, 0x10C,
    0x02C, 0x02F, 0x126, 0x13C, 0x13D, 0x13E,
]
CAVES_8D_ROOMS = [0x0E6, 0x0E7, 0x11B, 0x003, 0x115]
CAVES_8E_ROOMS = [0x0E3, 0x127]
CAVES_9D_ROOMS = [0x0DF, 0x0EB, 0x0EC, 0x0EE, 0x0EF, 0x0FB, 0x0FC, 0x120]
CAVES_9E_ROOMS = [0x0D3, 0x0D4, 0x0E4, 0x0E5]
CAVES_9F_ROOMS = [0x008]
GRAVEYARD_A6_ROOMS = [0x113]

# Note: $A4 goron_storage (0x10D) also sync_streams to $8C Slots 0/1/3, so include 0x10D in audit!
ALL_SHARED_CAVE_ROOMS = (
    CAVES_8C_ROOMS + CAVES_8D_ROOMS + CAVES_8E_ROOMS
    + CAVES_9D_ROOMS + CAVES_9E_ROOMS + CAVES_9F_ROOMS + [0x10D]
)

# Palette definitions: monotonic Row 2 LO==HI (doors) & Row 5 HI (walls), harmonized Row 4 LO (no neon!)
CAVE_PALS: dict[str, dict[str, object]] = {
    "kalyxo_regional_caves": {
        "sync_style": "0x8C",
        "bs": "0x06",
        "pal": "0x18",
        "copy_offset": "0x0870",
        "row2": [0x0842, 0x10A5, 0x1908, 0x216A, 0x2DCE, 0x3E52, 0x52D6],  # olive-stone cavern doors harmonized with MinishCave2 walls
        "row3_hi": [0x0842, 0x1485, 0x1D08, 0x298B, 0x3A2F, 0x4ED5, 0x677B],  # bronze/stone lock
        "row4_lo": [0x0C43, 0x14A6, 0x1D09, 0x256C, 0x2DCF, 0x3E54, 0x56D8],  # neutral clay (replaces neon yellow!)
        "row5_hi": [0x0842, 0x10A5, 0x1908, 0x216A, 0x2DCE, 0x4273, 0x677B],  # rich MinishCave2 rock (keep Row 5 LO intact!)
        "rooms": CAVES_8C_ROOMS,
        "note": "Kalyxo Light World Regional Caves ($8C, 23 rooms, Bank $64): MinishCave2 walls + Cave DFR1 doors + Cavern Arch.",
    },
    "kalyxo_regional_caves_p02": {
        "sync_style": "0x8D",
        "bs": "0x06",
        "pal": "0x02",
        "copy_offset": "0x00B4",
        "row2": [0x1042, 0x1C84, 0x2907, 0x356A, 0x460D, 0x5AB2, 0x6F57],  # cool slate matching walls without chalky highlight
        "row3_hi": [0x1064, 0x20C8, 0x316C, 0x4210, 0x52B4, 0x6739, 0x7BDE],
        "row4_lo": [0x1463, 0x24A7, 0x390B, 0x49AF, 0x5A33, 0x66B7, 0x777B],
        "row5_hi": [0x1042, 0x1C84, 0x2907, 0x356A, 0x4E0E, 0x62B3, 0x7B9C],
        "rooms": CAVES_8D_ROOMS,
        "note": "Kalyxo Indigo-Slate Caves ($8D, 5 rooms incl. 003/115): sync_streams to $8C + Cave DFR1.",
    },
    "kalyxo_regional_caves_p0e": {
        "sync_style": "0x8E",
        "bs": "0x06",
        "pal": "0x0E",
        "copy_offset": "0x04EC",
        "row2": [0x0844, 0x0C89, 0x14EE, 0x1D73, 0x2DF8, 0x467D, 0x635F],  # warm rust-ochre stone
        "row3_hi": [0x0843, 0x1087, 0x1D0B, 0x298F, 0x3E34, 0x52D9, 0x6F7E],
        "row4_lo": [0x0843, 0x1086, 0x1D0A, 0x296E, 0x35F2, 0x4E77, 0x631B],  # replaces neon green Row4 LO
        "row5_hi": [0x0842, 0x0C86, 0x14E9, 0x214D, 0x31F2, 0x4E97, 0x677D],
        "rooms": CAVES_8E_ROOMS,
        "note": "Kalyxo Rust-Red Caves ($8E, rooms 0E3/127): sync_streams to $8C + Cave DFR1.",
    },
    "kalyxo_caves_ice_slate": {
        "sync_style": "0x9D",
        "bs": "0x06",
        "pal": "0x08",
        "copy_offset": "0x02D0",
        "row2": [0x2062, 0x30C5, 0x4169, 0x520D, 0x5E72, 0x6AD6, 0x775A],  # sapphire/glacier ice matching walls
        "row3_hi": [0x2062, 0x34E6, 0x496A, 0x5A0E, 0x6AB3, 0x7758, 0x7FDE],
        "row4_lo": [0x1C63, 0x2CE6, 0x416A, 0x520E, 0x6292, 0x7337, 0x7FBD],  # removes orange/neon purple
        "row5_hi": [0x2462, 0x38E5, 0x4D8A, 0x622E, 0x6EB4, 0x7B59, 0x7FFF],
        "rooms": CAVES_9D_ROOMS,
        "note": "Kalyxo Ice & Slate Caves ($9D, 8 rooms): sync_streams to $8C + sapphire ice palette + Cave DFR1.",
    },
    "frostpeak_caves": {
        "sync_style": "0x9E",
        "bs": "0x14",
        "pal": "0x08",
        "copy_offset": "0x02D0",
        "row2": [0x2062, 0x30C5, 0x4169, 0x520D, 0x5E72, 0x6AD6, 0x775A],
        "row3_hi": [0x2062, 0x34E6, 0x496A, 0x5A0E, 0x6AB3, 0x7758, 0x7FDE],
        "row4_lo": [0x1C63, 0x2CE6, 0x416A, 0x520E, 0x6292, 0x7337, 0x7FBD],
        "row5_hi": [0x2462, 0x38E5, 0x4D8A, 0x622E, 0x6EB4, 0x7B59, 0x7FFF],
        "rooms": CAVES_9E_ROOMS,
        "note": "Frostpeak Ice Caves ($9E, bs=$14 rooms 0D3/0D4/0E4/0E5): shares $8C Slots 0/1/3 + Cave DFR1.",
    },
    "kalyxo_fairy_fountain": {
        "sync_style": "0x9F",
        "bs": "0x06",
        "pal": "0x06",
        "copy_offset": "0x021C",
        "row2": [0x0C83, 0x14E5, 0x1946, 0x25C8, 0x324C, 0x3AB0, 0x5359],  # light jade from the pre-4-tile 0x008 render (preserves Row 7 LO water!)
        "row3_hi": None,  # keep the room's own blue floor (pal 3 HI = floor ramp); the olive cave floor read wrong here
        "row4_lo": [0x0C42, 0x14A4, 0x1D27, 0x29AA, 0x362E, 0x46B2, 0x6357],
        "row5_hi": [0x0C83, 0x14E5, 0x1946, 0x25C8, 0x324C, 0x3AB0, 0x5359],
        "rooms": CAVES_9F_ROOMS,
        "note": "Kalyxo Fairy Fountain ($9F, 0x008): shares $8C Slots 0/1/3 + emerald moss + Cave DFR1 (Row 7 water preserved).",
    },
}

GRAVEYARD_ROW2 = [0x0C62, 0x14C5, 0x1D27, 0x298A, 0x360D, 0x46B1, 0x5735]  # weathered forest-slate doors matching crypt stone
GRAVEYARD_ROW3_HI = [0x0C62, 0x18C5, 0x2548, 0x35CC, 0x4650, 0x5AF5, 0x737B]
GRAVEYARD_ROW5_HI = [0x0C62, 0x14C5, 0x2148, 0x31CC, 0x4250, 0x56F5, 0x739B]
GRAVEYARD_ROW7_DARK_HI = [0x0842, 0x1084, 0x14C6, 0x1D08, 0x214A, 0x0842, 0x0842]  # dark crypt void for $015 Ceiling (fixes green #84ad73)
CAVE_ROW3_LO_METALLIC = [0x18C6, 0x2D6B, 0x5294, 0x77BD, 0x252F, 0x1AD5, 0x29F5]
CAVE2_EXTERIOR_BG = {(255, 239, 114)}
# Authored NW-facing floor speckle and cast shadow from the regional $009 fill.
REGIONAL_DIAGONAL_FLOOR = [
    [1, 1, 2, 3, 2, 3, 4, 3], [1, 2, 3, 3, 2, 3, 3, 4],
    [2, 3, 4, 4, 3, 3, 3, 3], [4, 4, 3, 3, 3, 3, 3, 3],
    [3, 3, 3, 3, 2, 3, 3, 3], [2, 2, 3, 4, 3, 2, 3, 3],
    [4, 4, 3, 4, 3, 2, 3, 3], [3, 3, 3, 3, 4, 3, 3, 3],
]


def _crop_ex24_sculpted(
    ex24: Image.Image,
    x: int,
    y: int,
    cols: int,
    rows: int,
    *,
    hflip: bool = False,
    vflip: bool = False,
) -> list[list[list[list[int]]]]:
    """Map lilac minish_example_24 stone tones cleanly across indices 1..7 so caves keep sculpted contrast."""
    rgb = ex24.convert("RGB")
    patch = rgb.crop((x, y, x + cols * 8, y + rows * 8))
    if hflip:
        patch = patch.transpose(Image.FLIP_LEFT_RIGHT)
    if vflip:
        patch = patch.transpose(Image.FLIP_TOP_BOTTOM)
    px = patch.load()
    grid = [[[[0] * 8 for _ in range(8)] for _ in range(cols)] for _ in range(rows)]
    for tr in range(rows):
        for tc in range(cols):
            for py in range(8):
                for px_i in range(8):
                    r, g, b = px[tc * 8 + px_i, tr * 8 + py]
                    lum = 0.299 * r + 0.587 * g + 0.114 * b
                    if lum < 64:
                        idx = 1
                    elif lum < 96:
                        idx = 2
                    elif lum < 126:
                        idx = 3
                    elif lum < 155:
                        idx = 4
                    elif lum < 185:
                        idx = 5
                    elif lum < 218:
                        idx = 6
                    else:
                        idx = 6 if (tr == 0 and tc in (0, cols - 1)) else 7
                    grid[tr][tc][py][px_i] = idx
    return grid


def _crop_cave2(
    cave2: Image.Image,
    x: int,
    y: int,
    cols: int,
    rows: int,
    ramp: list[tuple[int, int, int]],
    *,
    hflip: bool = False,
    vflip: bool = False,
) -> list[list[list[list[int]]]]:
    """Keep the donor face at native size and back its exterior lip with opaque stone."""
    cleaned = imc.crop_patch_grid(
        cave2, x, y, cols, rows, ramp,
        transparent_colors=CAVE2_EXTERIOR_BG, flood_exterior=True, exterior_tol=18,
    )
    # The donor's yellow plateau and its connected grass fringe fall outside the rock.
    # Use an intact 16x8 strip from the same rock face to back that silhouette where
    # dungeon BG layers overlap. Leave the textured foot and side in donor coordinates.
    backing = imc.crop_patch_grid(cave2, 288, 80, 2, 1, ramp)
    width, height = cols * 8, rows * 8
    exterior = {(px, py) for py in range(height) for px in range(width)
                if cleaned[py // 8][px // 8][py % 8][px % 8] == 0}
    queue = deque(exterior)
    while queue:
        px, py = queue.popleft()
        for nx, ny in ((px - 1, py), (px + 1, py), (px, py - 1), (px, py + 1)):
            if 0 <= nx < width and 0 <= ny < height and (nx, ny) not in exterior:
                if cleaned[ny // 8][nx // 8][ny % 8][nx % 8] >= 5:
                    exterior.add((nx, ny))
                    queue.append((nx, ny))
    for px, py in exterior:
        cleaned[py // 8][px // 8][py % 8][px % 8] = backing[0][(px // 8) % 2][py % 8][px % 8]
    if vflip:
        cleaned = [[imc.flip_tile8(t, False, True) for t in row] for row in reversed(cleaned)]
    if hflip:
        cleaned = [[imc.flip_tile8(t, True, False) for t in reversed(row)] for row in cleaned]
    return cleaned


def _build_cave2_inner_corner(
    c_n: list[list[list[list[int]]]],
    c_w: list[list[list[list[int]]]],
) -> list[list[list[list[int]]]]:
    """Miter 4-tile N wall and W wall cleanly into a seamless 32x32 NW inner corner ($104/$10C)."""
    cn_px = [[c_n[y // 8][(x // 8) % 2][y % 8][x % 8] for x in range(16)] for y in range(32)]
    cw_px = [[c_w[(y // 8) % 2][x // 8][y % 8][x % 8] for x in range(32)] for y in range(16)]
    buf = [[cn_px[y][x % 16] if x <= y else cw_px[y % 16][x] for x in range(32)] for y in range(32)]
    for y in range(4, 7):
        for x in range(2, 7):
            if buf[y][x] == 0:
                buf[y][x] = 2 if (x >= 3 and y >= 5) else 1
    return [[[[buf[tr * 8 + py][tc * 8 + px] for px in range(8)] for py in range(8)] for tc in range(4)] for tr in range(4)]


def _blank_tile() -> list[list[int]]:
    return [[0] * 8 for _ in range(8)]


def _clear_throat_tiles(grid: list[list[list[list[int]]]], coords: list[tuple[int, int]]) -> list[list[list[list[int]]]]:
    out = [[list(row) for row in r] for r in grid]
    for r, c in coords:
        out[r][c] = imc.solid_void_tile()
    return out


def _overlay_cracks(
    wall_grid: list[list[list[list[int]]]],
    cells: list[tuple[int, int]],
    vertical: bool,
) -> list[list[list[list[int]]]]:
    out = [[[list(px) for px in t] for t in row] for row in wall_grid]
    for idx, (r, c) in enumerate(cells):
        t = out[r][c]
        pts = (
            [(1, 2), (2, 3), (3, 3), (4, 4), (5, 5), (6, 4), (7, 5)]
            if vertical
            else [(2, 1), (3, 2), (3, 3), (4, 4), (5, 5), (4, 6), (5, 7)]
        ) if idx % 2 == 0 else (
            [(0, 4), (1, 3), (2, 3), (3, 2), (4, 2), (5, 3), (6, 4)]
            if vertical
            else [(4, 0), (3, 1), (3, 2), (2, 3), (2, 4), (3, 5), (4, 6)]
        )
        for py, px in pts:
            t[py][px] = 1
            if px + 1 < 8 and t[py][px + 1] > 2:
                t[py][px + 1] = max(2, t[py][px + 1] - 1)
    return out


def _remap_word_char(w_str: str, char_remap: dict[int, int]) -> str:
    val = int(w_str.lstrip("$"), 16)
    cid = val & 0x03FF
    if cid in char_remap:
        val = (val & ~0x03FF) | char_remap[cid]
    return f"${val:04X}"


def _build_cave_dfr1(
    atlas: imc.TileAtlas,
    door_slots: list[int],
    kit_id: str,
    prefix: str,
    room_style: str,
    org_hex: str,
    limit_hex: str,
    ramp_wall: list[tuple[int, int, int]],
    ramp_key: list[tuple[int, int, int]],
    md04: Image.Image,
    cave2: Image.Image,
    wall_classes: dict[str, list[str]],
    door_pal: int = 2,
    key_pal: int = 3,
    include_sealed: bool = True,
    ex24: Image.Image | None = None,
    stair_in_wall: bool = True,
) -> dict[str, str]:
    """Extract unified Cave DFR1 doors from ex24 + md04 badges + wall-matched Cracked faces."""
    ex24_img = ex24 if ex24 is not None else Image.open(imc.resolve_donor("minish_example_24.png"))
    # True Minish Cap rounded cavern archways (hflip=True for West; N/W reflected cleanly to S/E).
    open_n_raw = _crop_ex24_sculpted(ex24_img, 208, 16, 6, 4)
    open_w_raw = _crop_ex24_sculpted(ex24_img, 272, 80, 4, 6, hflip=True)

    pass_n_grid = _clear_throat_tiles(open_n_raw, [(2, 2), (2, 3), (3, 2), (3, 3)])
    pass_w_grid = _clear_throat_tiles(open_w_raw, [(2, 2), (2, 3), (3, 2), (3, 3)])

    w_pass_n = atlas.alloc_grid(pass_n_grid, door_pal, door_slots)
    w_pass_s = [[imc.flip_door_word(w, fv=True) for w in row] for row in reversed(w_pass_n)]
    w_pass_w = atlas.alloc_grid(pass_w_grid, door_pal, door_slots)
    w_pass_e = [[imc.flip_door_word(w, fh=True) for w in reversed(row)] for row in w_pass_w]

    key_n_badge = imc.crop_patch_grid(md04, 336 + 16, 128 + 16, 2, 2, ramp_key)
    key_s_badge = imc.crop_patch_grid(md04, 432 + 16, 128, 2, 2, ramp_key)
    key_w_badge = imc.crop_patch_grid(md04, 448 + 16, 80 + 16, 2, 2, ramp_key)
    key_e_badge = imc.crop_patch_grid(md04, 400, 80 + 16, 2, 2, ramp_key)

    # md04 barred gate: (304,176) caught the gate's bevelled top-left corner (a dark diagonal that
    # read as an open doorway); (312,190) is inside the gate on its vertical bars, so shutters read as bars.
    bars_h_patch = md04.convert("RGB").crop((312, 190, 328, 206))
    bars_h = imc.crop_patch_grid(md04, 312, 190, 2, 2, ramp_key)
    bars_v = imc.crop_patch_grid(bars_h_patch.rotate(90), 0, 0, 2, 2, ramp_key)

    def patch_center_2x2(
        base_words: list[list[str]],
        cells: list[tuple[int, int]],
        badge_grid: list[list[list[list[int]]]],
        pal: int,
    ) -> list[list[str]]:
        wg = [list(r) for r in base_words]
        bw = atlas.alloc_grid(badge_grid, pal, door_slots)
        for i, (r, c) in enumerate(cells):
            wg[r][c] = bw[i // 2][i % 2]
        return wg

    n_cells = [(2, 2), (2, 3), (3, 2), (3, 3)]
    s_cells = [(0, 2), (0, 3), (1, 2), (1, 3)]
    w_cells = [(2, 2), (2, 3), (3, 2), (3, 3)]
    e_cells = [(2, 0), (2, 1), (3, 0), (3, 1)]

    w_key_n = patch_center_2x2(w_pass_n, n_cells, key_n_badge, key_pal)
    w_key_s = patch_center_2x2(w_pass_s, s_cells, key_s_badge, key_pal)
    w_key_w = patch_center_2x2(w_pass_w, w_cells, key_w_badge, key_pal)
    w_key_e = patch_center_2x2(w_pass_e, e_cells, key_e_badge, key_pal)

    w_shut_n = patch_center_2x2(w_pass_n, n_cells, bars_h, key_pal)
    w_shut_s = patch_center_2x2(w_pass_s, s_cells, bars_h, key_pal)
    w_shut_w = patch_center_2x2(w_pass_w, w_cells, bars_v, key_pal)
    w_shut_e = patch_center_2x2(w_pass_e, e_cells, bars_v, key_pal)

    # Bombable cracked cave walls reuse exact wall_classes["001"]/["061"] tiles outside the center 2x2!
    n_col = wall_classes["001"]  # 2x4 col-major
    w_row = wall_classes["061"]  # 4x2 row-major
    n_wall_words = [[n_col[(c % 2) * 4 + r] for c in range(6)] for r in range(4)]
    w_wall_words = [[w_row[(r % 2) * 4 + c] for c in range(4)] for r in range(6)]

    n_2x4_p = _crop_cave2(cave2, 288, 64, 2, 4, ramp_wall)
    w_4x2_p = _crop_cave2(cave2, 192, 64, 4, 2, ramp_wall)
    cr_n_2x2 = [row[2:4] for row in _overlay_cracks([[n_2x4_p[r][c % 2] for c in range(6)] for r in range(4)], n_cells, True)[2:4]]
    wall_pal = (int(n_col[0].lstrip("$"), 16) >> 10) & 7
    w_cr_n = patch_center_2x2(n_wall_words, n_cells, cr_n_2x2, wall_pal)
    w_cr_s = [[imc.flip_door_word(w, fv=True) for w in row] for row in reversed(w_cr_n)]
    if include_sealed:
        cr_w_2x2 = [row[2:4] for row in _overlay_cracks([[w_4x2_p[r % 2][c] for c in range(4)] for r in range(6)], w_cells, False)[2:4]]
        w_cr_w = patch_center_2x2(w_wall_words, w_cells, cr_w_2x2, wall_pal)
        w_cr_e = [[imc.flip_door_word(w, fh=True) for w in reversed(row)] for row in w_cr_w]
    else:
        cr_w_rot = [[imc.flip_tile8(cr_n_2x2[c][r], False, False) for c in range(2)] for r in range(2)]
        w_cr_w = patch_center_2x2(w_wall_words, w_cells, cr_w_rot, wall_pal)
        w_cr_e = [[imc.flip_door_word(w, fh=True) for w in reversed(row)] for row in w_cr_w]

    # "Sealed_*" is DOOR_PATTERN_FAMILIES' name for obj281E/2AE0/2D2A/2F2A, i.e. door type $2E
    # (bombable door). A closed bombable door must read as cracked wall, not as a framed opening
    # plugged with a pale md04 seal badge (or as shutter bars), so it reuses the Cracked faces.
    w_seal_n, w_seal_s, w_seal_w, w_seal_e = w_cr_n, w_cr_s, w_cr_w, w_cr_e

    stamps = {
        "Passage_N": w_pass_n,
        "Passage_S": w_pass_s,
        "Passage_W": w_pass_w,
        "Passage_E": w_pass_e,
        "Key_N": w_key_n,
        "Key_S": w_key_s,
        "Key_W": w_key_w,
        "Key_E": w_key_e,
        "Shutter_N": w_shut_n,
        "Shutter_S": w_shut_s,
        "Shutter_W": w_shut_w,
        "Shutter_E": w_shut_e,
        "Cracked_N": w_cr_n,
        "Cracked_S": w_cr_s,
        "Cracked_W": w_cr_w,
        "Cracked_E": w_cr_e,
        "Sealed_N": w_seal_n,
        "Sealed_S": w_seal_s,
        "Sealed_W": w_seal_w,
        "Sealed_E": w_seal_e,
        "Blasted_N": w_pass_n,
        "Blasted_S": w_pass_s,
        "Blasted_W": w_pass_w,
        "Blasted_E": w_pass_e,
    }
    # stair_in_wall: the stair is a hole in the cave wall; otherwise it sits in the kit's
    # N door frame like the other MC kits (Kalyxo caves, scawful 2026-11-30).
    stair_up, stair_dn = imc.make_stair_door_grids(w_pass_n, wall_classes["001"] if stair_in_wall else None)
    grand_s = imc.make_grandexit_s_from_passage_s(w_pass_s)
    return imc.write_door_frames_bundle(
        kit_id,
        prefix,
        room_style,
        org_hex,
        limit_hex,
        stamps,
        grand_exit_s=grand_s,
        stair_up_n=stair_up,
        stair_down_n=stair_dn,
    )


def build_wing2() -> dict[str, object]:
    """Build $8C..$8E/$9D..$9F shared cave kits + $A6 graveyard cavern kit."""
    rom = imc.resolve_base_rom()
    md04 = Image.open(imc.resolve_donor("minish_dungeon_04.png"))
    ex24 = Image.open(imc.resolve_donor("minish_example_24.png"))
    cave2 = Image.open(imc.resolve_donor("MinishCave2.png"))

    # ---- PART A: $8C kalyxo_regional_caves + 5 siblings ($8D/$8E/$9D/$9E/$9F) ----
    pools = imc.compute_safe_free_pool(
        ALL_SHARED_CAVE_ROOMS,
        [0, 1, 3],
        extra_reserve={0x062, 0x063, *imc.CAVEMOUTH_TOP_CHARS},
        rom=rom,
    )
    atlas = imc.TileAtlas(rom, {0: 0x02, 1: 0x03, 3: 0x0B}, pools)

    ramp_c8c_wall = swk.ramp_rgb_from_words(CAVE_PALS["kalyxo_regional_caves"]["row5_hi"])  # type: ignore[arg-type]
    ramp_c8c_door = swk.ramp_rgb_from_words(CAVE_PALS["kalyxo_regional_caves"]["row2"])  # type: ignore[arg-type]
    ramp_c8c_key = swk.ramp_rgb_from_words(CAVE_ROW3_LO_METALLIC)

    c_n = _crop_cave2(cave2, 288, 64, 2, 4, ramp_c8c_wall)
    c_s = _crop_cave2(cave2, 288, 64, 2, 4, ramp_c8c_wall, vflip=True)
    c_w = _crop_cave2(cave2, 192, 64, 4, 2, ramp_c8c_wall)
    c_e = _crop_cave2(cave2, 192, 64, 4, 2, ramp_c8c_wall, hflip=True)
    c_nwo = _crop_cave2(cave2, 192, 0, 4, 4, ramp_c8c_wall)
    c_swo = _crop_cave2(cave2, 192, 0, 4, 4, ramp_c8c_wall, vflip=True)
    c_nwi = _build_cave2_inner_corner(c_n, c_w)
    remapped_classes = imc.build_4tile_wall_classes(
        atlas,
        slot_order=[1, 3],
        pal=5,
        north_2x4=c_n,
        south_2x4=c_s,
        west_4x2=c_w,
        east_4x2=c_e,
        nw_outer_4x4=c_nwo,
        sw_outer_4x4=c_swo,
        nw_inner_4x4=c_nwi,
        diag_pal=3,
        diag_floor_tile=REGIONAL_DIAGONAL_FLOOR,
        include_timber_trims=False,
    )

    # Add 0x05D rock divider (used in 0E8, 0EC)
    div_4x2 = _crop_cave2(cave2, 288, 64, 2, 2, ramp_c8c_wall)
    w_div = atlas.alloc_grid(div_4x2, 5, [1, 3])
    remapped_classes["05D"] = [
        w_div[0][0], w_div[0][1], w_div[1][0],
        imc.flip_door_word(w_div[0][0], fh=True),
        imc.flip_door_word(w_div[0][1], fh=True),
        imc.flip_door_word(w_div[1][0], fh=True),
        w_div[1][1], imc.flip_door_word(w_div[1][1], fh=True),
    ]

    # CaveMouth_26F6 ($0C8,$0C9,$0D8,$0D9 in Slot 3 $0B) is the native lit cave exit (door types
    # $04/$0E/$10): those chars carry the bright outside-light gradient. Keep them native (reserved
    # above, never overwritten) so "S Cave Exit" doors still read as a lit exit, with native collision.

    # Build Cave DFR1 Doors across Slot 0 ($02), spilling only if needed into Slot 1/3
    cave_door_frames = _build_cave_dfr1(
        atlas,
        [0, 1, 3],
        "kalyxo_regional_caves",
        "KalyxoCave",
        "8C",
        "$66A700",
        "$66AE00",
        ramp_c8c_door,
        ramp_c8c_key,
        md04,
        cave2,
        remapped_classes,
        door_pal=2,
        key_pal=3,
        ex24=ex24,
    )
    print(
        f"[W2 $8C] Slot usage: Slot0(doors)={len(atlas.allocated[0])}/{len(pools[0])}, "
        f"Slot1={len(atlas.allocated[1])}/{len(pools[1])}, Slot3={len(atlas.allocated[3])}/{len(pools[3])}"
    )

    # Verify LZ2 budget for Bank $64 (headroom = 4,119 B); compact unused free Slot 0 cells if needed
    sheets_8c = imc.write_kit_sheets("kalyxo_regional_caves", atlas)
    lz2_8c = sum((imc.KITS_DIR / f"kalyxo_regional_caves.slot{sl}.lz2").stat().st_size for sl in (0, 1, 3))
    print(f"[W2 $8C] Raw Bank $64 LZ2 total: {lz2_8c} B (headroom 4119 B)")
    if lz2_8c > 4060:
        for cid in list(atlas.free_queues[0]):
            atlas.slots_tiles[0][cid & 0x3F] = _blank_tile()
        sheets_8c = imc.write_kit_sheets("kalyxo_regional_caves", atlas)
        lz2_8c = sum((imc.KITS_DIR / f"kalyxo_regional_caves.slot{sl}.lz2").stat().st_size for sl in (0, 1, 3))
        print(f"[W2 $8C] Compacted Bank $64 LZ2 total (unused free Slot 0 cells zeroed): {lz2_8c} B")
    assert lz2_8c <= 4119, f"Bank $64 overrun: {lz2_8c} B > 4119 B"

    base_tt = atlas.build_tile_types(wall_slots=[1, 3])
    in_place_8c = sorted({f"{c:03X}" for sl in (0, 1, 3) for c in atlas.allocated[sl]})

    # Write $8C + 5 siblings ($8D/$8E/$9D/$9E/$9F)
    for kit_id, spec in CAVE_PALS.items():
        splices_dict: dict[int, tuple[list[int] | None, list[int] | None]] = {
            2: (spec["row2"], spec["row2"]),  # type: ignore[dict-item]
            3: (None, spec.get("row3_hi")),  # type: ignore[dict-item]
            4: (spec["row4_lo"], None),  # type: ignore[dict-item]
            5: (spec.get("row5_lo"), spec["row5_hi"]),  # type: ignore[dict-item]
        }
        exp_pal = {
            "copy_of": spec["pal"],
            "copy_offset": spec["copy_offset"],
            "splices": imc.make_expanded_palette_splices(splices_dict),
        }
        is_root = kit_id == "kalyxo_regional_caves"
        sync_entries = [
            {"remap_from": "0x0A", "symbol": "WallSel_KitRemap_kalyxo_regional_caves_slot0"},
            {"remap_from": "0x01", "symbol": "WallSel_KitRemap_kalyxo_regional_caves_slot1"},
        ]
        if not is_root:
            sync_entries = [
                {"remap_from": "0x02", "symbol": "WallSel_KitRemap_kalyxo_regional_caves_slot0"},
                {"remap_from": "0x03", "symbol": "WallSel_KitRemap_kalyxo_regional_caves_slot1"},
                {"remap_from": "0x0B", "symbol": "WallSel_KitRemap_kalyxo_regional_caves_slot3"},
            ] + sync_entries
        kdoc: dict[str, object] = {
            "kit": kit_id,
            "inventory_id": f"KRC_{spec['sync_style']}",
            "verdict": "routed",
            "profile": kit_id,
            "stream_bank": "0x64",
            "sync_style": spec["sync_style"],
            "rooms": [f"{r:03X}" for r in spec["rooms"]],  # type: ignore[attr-defined]
            "base_blockset": spec["bs"],
            "base_palette": spec["pal"],
            "private_row": None,
            "sheets": sheets_8c if is_root else [],
            "sync_streams": sync_entries,
            "char_map": {},
            "in_place": in_place_8c,
            "tile_types": base_tt,
            "palette": None,
            "expanded_palette": exp_pal,
            "door_frames": cave_door_frames,
            "note": spec["note"],
        }
        (imc.KITS_DIR / f"{kit_id}.kit.json").write_text(json.dumps(kdoc, indent=1) + "\n", encoding="utf-8")
        imc.write_words_json(kit_id, remapped_classes, f"Wing 2 MC 4-tile cave words ({kit_id}).", rom)

    # Export editable pack for $8C
    imc.pack_yaze_editable_mc_kit(
        "kalyxo_regional_caves",
        "Wing 2 Kalyxo & Frostpeak Caves — MC 4-Tile Rock Walls, CaveMouth & Doors (3p 3BPP)",
        [
            (0, "doors", "Slot 0 ($02) — MC Cavern DFR1 Doors ($000-$03F)", atlas.slots_tiles[0]),
            (1, "primary", "Slot 1 ($03) — MinishCave2 Corners, Rims & Dividers ($040-$07F)", atlas.slots_tiles[1]),
            (3, "primary", "Slot 3 ($0B) — MinishCave2 Rock Walls, Diagonals & CaveMouth ($0C0-$0FF)", atlas.slots_tiles[3]),
        ],
        CAVE_PALS["kalyxo_regional_caves"]["row5_hi"],  # type: ignore[arg-type]
        {
            "doors": CAVE_PALS["kalyxo_regional_caves"]["row2"],  # type: ignore[dict-item]
            "bronze": CAVE_PALS["kalyxo_regional_caves"]["row3_hi"],  # type: ignore[dict-item]
        },
        "Kalyxo Caves Row 5 HI Earth Boulders + Row 2 HI Cavern Doors (3BPP 0..7)",
        "Scripts/Generate/build_kalyxo_caves_mc_kits.py",
    )

    # ---- PART B: $A6 Graveyard Cavern (0x113, bs=$10, main_bs=$01 Entrance $5B, pal=$06) in Bank $65 Slice 0 ($65A000..$65AFFF) ----
    # Use Slot 1 ($01) + Slot 3 ($07): both bs=$10 and Entrance $5B load $01/$07 identically,
    # leaving Slot 2 ($15 cave stairs/steps vs $13) untouched with zero cross-blockset mismatch!
    g_pools = imc.compute_safe_free_pool(GRAVEYARD_A6_ROOMS, [1, 3], rom=rom)
    g_atlas = imc.TileAtlas(rom, {1: 0x01, 3: 0x07}, g_pools)
    r_g_wall = swk.ramp_rgb_from_words(GRAVEYARD_ROW5_HI)
    r_g_door = swk.ramp_rgb_from_words(GRAVEYARD_ROW2)
    r_g_key = swk.ramp_rgb_from_words(CAVE_ROW3_LO_METALLIC)

    g_n = _crop_cave2(cave2, 288, 64, 2, 4, r_g_wall)
    g_s = _crop_cave2(cave2, 288, 64, 2, 4, r_g_wall, vflip=True)
    g_w = _crop_cave2(cave2, 192, 64, 4, 2, r_g_wall)
    g_e = _crop_cave2(cave2, 192, 64, 4, 2, r_g_wall, hflip=True)
    g_nwo = _crop_cave2(cave2, 192, 0, 4, 4, r_g_wall)
    g_swo = _crop_cave2(cave2, 192, 0, 4, 4, r_g_wall, vflip=True)
    g_nwi = _build_cave2_inner_corner(g_n, g_w)

    g_classes = imc.build_4tile_wall_classes(
        g_atlas,
        slot_order=[1, 3],
        pal=5,
        north_2x4=g_n,
        south_2x4=g_s,
        west_4x2=g_w,
        east_4x2=g_e,
        nw_outer_4x4=g_nwo,
        sw_outer_4x4=g_swo,
        nw_inner_4x4=g_nwi,
        diag_pal=5,
        include_timber_trims=False,
    )
    g_door_frames = _build_cave_dfr1(
        g_atlas,
        [3, 1],
        "graveyard_cavern",
        "Graveyard",
        "A6",
        "$65AA40",
        "$65B000",
        r_g_door,
        r_g_key,
        md04,
        cave2,
        g_classes,
        door_pal=2,
        key_pal=3,
        include_sealed=False,
        ex24=ex24,
    )
    g_sheets = imc.write_kit_sheets("graveyard_cavern", g_atlas)
    lz2_a6 = sum((imc.KITS_DIR / f"graveyard_cavern.slot{sl}.lz2").stat().st_size for sl in (1, 3))
    print(
        f"[W2 $A6] Graveyard 0x113 slots: S1={len(g_atlas.allocated[1])}/{len(g_pools[1])}, "
        f"S3={len(g_atlas.allocated[3])}/{len(g_pools[3])}, Bank $65 slice0={lz2_a6} B"
    )
    assert lz2_a6 <= 0xA40, f"Bank $65 slice 0 overrun: {lz2_a6} B"

    g_in_place = sorted({f"{c:03X}" for sl in (1, 3) for c in g_atlas.allocated[sl]})
    g_tt = g_atlas.build_tile_types(wall_slots=[1, 3])
    # DFR1 Passage_* open doorway throat char must remain walkable (0x00), else South/N/E/W exits softlock.
    g_tt["0CD"] = "0x00"
    g_kit = {
        "kit": "graveyard_cavern",
        "inventory_id": "GRVC",
        "verdict": "routed",
        "profile": "graveyard_cavern",
        "stream_bank": "0x65",
        "stream_slice": 0,
        "sync_style": "0xA6",
        "rooms": ["113"],
        "base_blockset": "0x10",
        "base_palette": "0x06",
        "private_row": None,
        "sheets": g_sheets,
        "sync_streams": [],
        "char_map": {},
        "in_place": g_in_place,
        "tile_types": g_tt,
        "palette": None,
        "expanded_palette": {
            "copy_of": "0x06",
            "copy_offset": "0x021C",
            "splices": imc.make_expanded_palette_splices({
                2: (GRAVEYARD_ROW2, GRAVEYARD_ROW2),
                3: (None, GRAVEYARD_ROW3_HI),
                5: (None, GRAVEYARD_ROW5_HI),
                7: (None, GRAVEYARD_ROW7_DARK_HI),
            }),
        },
        "door_frames": g_door_frames,
        "note": "Wing 2 Below Graveyard ($A6, room 0x113, Bank $65 slice 0): MinishCave2 crypt walls + Graveyard DFR1 doors.",
    }
    (imc.KITS_DIR / "graveyard_cavern.kit.json").write_text(json.dumps(g_kit, indent=1) + "\n", encoding="utf-8")
    imc.write_words_json("graveyard_cavern", g_classes, "Graveyard 0x113 MC 4-tile words.", rom)

    imc.pack_yaze_editable_mc_kit(
        "graveyard_cavern",
        "Wing 2 Graveyard Cavern (0x113) — MC 4-Tile Crypt/Rock Walls & Doors (2p 3BPP)",
        [
            (1, "primary", "Slot 1 ($01) — Graveyard Crypt Walls & Corners ($040-$07F)", g_atlas.slots_tiles[1]),
            (3, "doors", "Slot 3 ($07) — Graveyard DFR1 Doors & Wall Overflow ($0C0-$0FF)", g_atlas.slots_tiles[3]),
        ],
        GRAVEYARD_ROW5_HI,
        {"doors": GRAVEYARD_ROW2, "bronze": GRAVEYARD_ROW3_HI},
        "Graveyard Crypt Slate Row 5 HI + Row 2 HI Doors (3BPP 0..7)",
        "Scripts/Generate/build_kalyxo_caves_mc_kits.py",
    )
    return {"caves_lz2_bytes": lz2_8c, "graveyard_lz2_bytes": lz2_a6}


def refresh_wall_art() -> None:
    """Re-cut the donor into the existing placements, retaining Yaze edits to adjacent art."""
    import kit_hand_edits as edits

    donor = Image.open(imc.resolve_donor("MinishCave2.png"))
    for kit, colors in (("kalyxo_regional_caves", CAVE_PALS["kalyxo_regional_caves"]["row5_hi"]),
                        ("graveyard_cavern", GRAVEYARD_ROW5_HI)):
        manifest, words = edits._kit_words(imc.REPO, kit)
        ramp = swk.ramp_rgb_from_words(colors)
        north = _crop_cave2(donor, 288, 64, 2, 4, ramp)
        west = _crop_cave2(donor, 192, 64, 4, 2, ramp)
        corner = _crop_cave2(donor, 192, 0, 4, 4, ramp)
        miter = _build_cave2_inner_corner(north, west)
        placements = []
        for key, rows in (("001", zip(*north)), ("061", west),
                          ("100", zip(*corner)), ("104", zip(*miter))):
            tiles = [tile for row in rows for tile in row]
            if len(words[key]) != len(tiles):
                raise ValueError(
                    f"{kit} wall class {key} length mismatch: {len(words[key])} words vs {len(tiles)} tiles"
                )
            placements.extend(zip(words[key], tiles))

        diagonal = imc.build_interior_4tile_diagonals(north)
        # Word five carries the hand-painted floor and its contact shadow.
        diag_words, diag_tiles = words["009"][:4], diagonal[:4]
        if len(diag_words) != len(diag_tiles):
            raise ValueError(
                f"{kit} diagonal wall length mismatch: {len(diag_words)} words vs {len(diag_tiles)} tiles"
            )
        placements.extend(zip(diag_words, diag_tiles))
        if kit == "kalyxo_regional_caves":
            # The first three source chars of $05D are shared with the authored Veil Falls
            # bombable plug. Only the last divider tile still belongs to the donor cut.
            divider = _crop_cave2(donor, 288, 64, 2, 2, ramp)
            placements.append((words["05D"][6], divider[1][1]))
        else:
            frames = json.loads((imc.REPO / manifest["door_frames"]["json"]).read_text())
            stamp = frames["stamps"]["GraveyardArt_Cracked_N"]
            door_face = _crop_cave2(donor, 288, 64, 2, 4, swk.ramp_rgb_from_words(GRAVEYARD_ROW2))
            center = [(r, c) for r in (2, 3) for c in (2, 3)]
            cracked = _overlay_cracks([row * 3 for row in door_face], center, vertical=True)
            placements.extend((stamp[r][c], cracked[r][c]) for r, c in center)

        cells = {}
        protected = {int(words["009"][-1][1:], 16) & 0x3FF}
        if kit == "kalyxo_regional_caves":
            protected.update(imc.CAVEMOUTH_TOP_CHARS)
        for word, tile in placements:
            value = int(word[1:], 16)
            char = value & 0x3FF
            stored = imc.flip_tile8(tile, bool(value & 0x4000), bool(value & 0x8000))
            if char in protected or (char in cells and cells[char] != stored):
                raise ValueError(f"{kit} wall placements conflict at char ${char:03X}")
            cells[char] = stored
        sheets = {s["slot"]: s["source"] for s in manifest["sheets"]}
        for slot in sorted({char // 64 for char in cells}):
            grid = edits._read_grid(imc.REPO, sheets[slot])
            for char, tile in cells.items():
                if char // 64 == slot:
                    edits._put_cell(grid, char % 64, ["".join(map(str, row)) for row in tile])
            edits._write_sheet(imc.REPO, sheets[slot], grid)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-wall-art", action="store_true",
                        help="Refresh the authored wall cells only. Then run gen_wall_profiles.py build.")
    if parser.parse_args().refresh_wall_art:
        refresh_wall_art()
    else:
        build_wing2()
