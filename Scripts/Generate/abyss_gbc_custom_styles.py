#!/usr/bin/env python3
"""Deterministic custom 8-bit GBC 3bpp room styles for gen_abyss_gbc.py.

Every generated 8x8 tile is strictly asserted to use <= 4 distinct palette
indices (SNES BGR555 6 BG rows 2..7 x 15 words = 90 words, index 0 = pure black).
"""
from __future__ import annotations


def rgb8_to_bgr555(rgb: tuple[int, int, int]) -> int:
    r = round(rgb[0] * 31 / 255)
    g = round(rgb[1] * 31 / 255)
    b = round(rgb[2] * 31 / 255)
    return (r & 31) | ((g & 31) << 5) | ((b & 31) << 10)


def make_pal_words(row_colors: dict[int, list[tuple[int, int, int]]]) -> list[int]:
    """Build 90-word SNES palette (rows 2..7, 15 words each; indices 1..7 mirrored to 9..15)."""
    words: list[int] = []
    for r in range(2, 8):
        cols7 = row_colors[r]
        assert len(cols7) == 7, f"Row {r} needs 7 RGB colors (indices 1..7)"
        half = [rgb8_to_bgr555(c) for c in cols7]
        words.extend(half + [0x0000] + half)
    assert len(words) == 90
    return words


def empty_sheet_grid() -> list[list[int]]:
    return [[0] * 128 for _ in range(32)]


def solid_tile(idx: int) -> list[list[int]]:
    return [[idx] * 8 for _ in range(8)]


def slice_canvas(canvas: list[list[int]], tx: int, ty: int) -> list[list[int]]:
    return [[canvas[ty * 8 + y][tx * 8 + x] for x in range(8)] for y in range(8)]


def tile_from_str_grid(rows: list[str], cmap: dict[str, int] | None = None) -> list[list[int]]:
    if cmap is None:
        cmap = {str(i): i for i in range(8)}
    return [[cmap[ch] for ch in r] for r in rows]


def put_tile(grid: list[list[int]], char_id: int, tile8: list[list[int]]) -> None:
    """Place an 8x8 index grid (values 0..7) into its slot-local char position."""
    t = char_id & 0x3F
    tx, ty = (t % 16) * 8, (t // 16) * 8
    uniq = {v for row in tile8 for v in row}
    assert len(uniq) <= 4, f"Tile 0x{char_id:03X} uses {len(uniq)} colors {sorted(uniq)} (>4 GBC limit!)"
    for y in range(8):
        for x in range(8):
            v = tile8[y][x]
            assert 0 <= v <= 7
            grid[ty + y][tx + x] = v


def assert_sheet_gbc_4color(grid: list[list[int]], label: str) -> list[int]:
    """Assert every 8x8 tile in a 128x32 sheet uses <= 4 colors; return non-empty tile indices."""
    non_empty: list[int] = []
    for t in range(64):
        tx, ty = (t % 16) * 8, (t // 16) * 8
        uniq = {grid[ty + y][tx + x] for y in range(8) for x in range(8)}
        assert len(uniq) <= 4, f"{label} tile #{t:02X} has {len(uniq)} colors {sorted(uniq)} (>4 GBC limit!)"
        if uniq != {0}:
            non_empty.append(t)
    return non_empty


def bind_wall_kit_slot2(
    s2: list[list[int]],
    *,
    north16: list[list[int]],
    west16: list[list[int]],
    nw_outer16: list[list[int]],
    nw_inner16: list[list[int]],
    floor_tile8: list[list[int]],
    void_idx: int,
    diag_tiles: list[list[list[int]]] | None = None,
) -> None:
    """Pack a crisp 16px single-course GBC wall kit into Slot 2 ($080..$0BF)."""
    void8 = solid_tile(void_idx)
    for ch in (0x090, 0x091, 0x092, 0x093, 0x094, 0x095):
        put_tile(s2, ch, void8)

    put_tile(s2, 0x096, slice_canvas(north16, 0, 0))
    put_tile(s2, 0x097, slice_canvas(north16, 1, 0))
    put_tile(s2, 0x0A2, slice_canvas(north16, 0, 1))
    put_tile(s2, 0x0A3, slice_canvas(north16, 1, 1))

    put_tile(s2, 0x098, slice_canvas(west16, 0, 0))
    put_tile(s2, 0x099, slice_canvas(west16, 0, 1))
    put_tile(s2, 0x0A4, slice_canvas(west16, 1, 0))
    put_tile(s2, 0x0A5, slice_canvas(west16, 1, 1))

    put_tile(s2, 0x09E, slice_canvas(nw_outer16, 0, 0))
    put_tile(s2, 0x0A6, slice_canvas(nw_outer16, 1, 1))

    put_tile(s2, 0x09F, slice_canvas(nw_inner16, 0, 0))
    put_tile(s2, 0x0A7, slice_canvas(nw_inner16, 1, 1))

    for ch in (0x0AC, 0x0AD, 0x0AE, 0x0AF):
        put_tile(s2, ch, floor_tile8)

    if diag_tiles is not None:
        for ch, tile in zip((0x080, 0x081, 0x09A, 0x09B, 0x0AB), diag_tiles):
            put_tile(s2, ch, tile)
    else:
        for ch in (0x080, 0x081, 0x09A, 0x09B):
            put_tile(s2, ch, void8)
        put_tile(s2, 0x0AB, floor_tile8)


def bind_2x2_full(s: list[list[int]], chars_tl_tr_bl_br: tuple[int, int, int, int], img16: list[list[int]]) -> None:
    """Bind a 16x16 (2x2, no H/V flip) graphic across 4 chars (TL, TR, BL, BR)."""
    tl, tr, bl, br = chars_tl_tr_bl_br
    put_tile(s, tl, slice_canvas(img16, 0, 0))
    put_tile(s, tr, slice_canvas(img16, 1, 0))
    put_tile(s, bl, slice_canvas(img16, 0, 1))
    put_tile(s, br, slice_canvas(img16, 1, 1))


def bind_obj_4x4_sym(s5: list[list[int]], left16x32: list[list[int]]) -> None:
    """Bind 0xFEB (4x4 H-symmetric, Row 3): $14A..$17B."""
    for r, (c0, c1) in enumerate(((0x14A, 0x14B), (0x15A, 0x15B), (0x16A, 0x16B), (0x17A, 0x17B))):
        put_tile(s5, c0, slice_canvas(left16x32, 0, r))
        put_tile(s5, c1, slice_canvas(left16x32, 1, r))


def bind_obj_03a_4x3(s5: list[list[int]], left16x24: list[list[int]]) -> None:
    """Bind 0x03A (4x3 H-symmetric, Row 2 top + Row 4 bot 2 rows): $142/$162/$152, $143/$163/$153."""
    for r, (c0, c1) in enumerate(((0x142, 0x143), (0x162, 0x163), (0x152, 0x153))):
        put_tile(s5, c0, slice_canvas(left16x24, 0, r))
        put_tile(s5, c1, slice_canvas(left16x24, 1, r))


def bind_obj_04c_4x3(s5: list[list[int]], left16x24: list[list[int]]) -> None:
    """Bind 0x04C (4x3 H-symmetric, Row 3 top 2 rows + Row 5 bot row): $146/$156/$17E, $147/$157/$17F."""
    for r, (c0, c1) in enumerate(((0x146, 0x147), (0x156, 0x157), (0x17E, 0x17F))):
        put_tile(s5, c0, slice_canvas(left16x24, 0, r))
        put_tile(s5, c1, slice_canvas(left16x24, 1, r))


def bind_obj_127_2x2(s5: list[list[int]], left8x16: list[list[int]]) -> None:
    """Bind 0x127 (2x2 H-symmetric, Row 5): $148 top, $149 bottom."""
    put_tile(s5, 0x148, slice_canvas(left8x16, 0, 0))
    put_tile(s5, 0x149, slice_canvas(left8x16, 0, 1))


def bind_obj_12a_4x2(s5: list[list[int]], left16x16: list[list[int]]) -> None:
    """Bind 0x12A (4x2 H-symmetric, Row 2, ROW-MAJOR): top=$168,$169; bot=$158,$159."""
    put_tile(s5, 0x168, slice_canvas(left16x16, 0, 0))
    put_tile(s5, 0x169, slice_canvas(left16x16, 1, 0))
    put_tile(s5, 0x158, slice_canvas(left16x16, 0, 1))
    put_tile(s5, 0x159, slice_canvas(left16x16, 1, 1))


def build_minish_house_v2() -> dict:
    """Wave 2 Variant 2 Hollow Tree Minish House ($014D, blockset 0x03).

    Exact Lane B Wave 2 playable-structure sheets & 90-word palette:
      - Slot 1 ($01): dropped (0 B; south doorway moved to walkable 0xFE3 in Slot 3 $07).
      - Slot 0 ($61), Slot 4 ($0E), Slot 6 ($1C), Anim ($5C/$5D): deduped against `house` (0 B net).
      - Slot 2 ($13): curved golden-oak bark walls, rounded corners, 45-deg bark diags (268 B LZ2).
      - Slot 3 ($07): 100% walkable floor ($0EC/$0ED/$0FC/$0FD), woven leaf rug 0x0C5 ($0CA-$0DB),
        cream-rimmed south bark doorway 0xFE3 ($0D4-$0D7), floor sunbeam 0xFC9 ($0CC-$0DD) (316 B LZ2).
      - Slot 5 ($23): recessed walnut/orange-leaf bed 0xFEB, leaf table + acorn stool 0x03A,
        giant crimson-thread spool 0x04C, giant 4-hole wooden coat button 0x127,
        and carved bark knothole window showing giant Forest grass 0x12A (423 B LZ2).
    """
    pal = make_pal_words({
        2: [
            (104, 60, 24),    # 1: dark bark/oak grain
            (184, 124, 48),   # 2: warm golden wood mid
            (240, 208, 120),  # 3: sunlit timber rim highlight
            (16, 64, 24),     # 4: deep forest green outline / grass shadow
            (56, 132, 44),    # 5: forest grass / leaf mid green
            (152, 216, 80),   # 6: sunlit bright giant grass / leaf highlight
            (196, 148, 84),   # 7: exact honey woodgrain floor base
        ],
        3: [
            (140, 92, 44),    # 1: dark bark jamb / wood grain shadow
            (196, 148, 84),   # 2: exact honey wood floor base
            (220, 176, 108),  # 3: warm light oak plank / sunlit step
            (248, 224, 160),  # 4: bright cream arch trim / sunbeam glow
            (160, 44, 32),    # 5: deep autumn-orange / crimson thread shade
            (224, 96, 40),    # 6: bright autumn leaf / coral thread
            (248, 192, 96),   # 7: walnut shell / cream pillow / spool flange highlight
        ],
        4: [
            (140, 92, 44),    # 1: wood plank grain
            (196, 148, 84),   # 2: exact honey wood floor base
            (220, 176, 108),  # 3: honey floor light
            (244, 212, 148),  # 4: floor cream highlight
            (96, 52, 20),     # 5: dark walnut table/stool wood
            (168, 104, 44),   # 6: medium acorn wood
            (232, 176, 96),   # 7: light wood rim
        ],
        5: [
            (96, 52, 20),     # 1: dark button/spool wood
            (168, 104, 44),   # 2: mid polished wood
            (236, 184, 104),  # 3: bright wood rim highlight
            (196, 148, 84),   # 4: exact honey floor base
            (16, 64, 24),     # 5: dark leaf outline
            (72, 144, 52),    # 6: leaf mid
            (152, 208, 80),   # 7: leaf highlight
        ],
        6: [
            (104, 60, 24),    # 1: spare oak dark
            (184, 124, 48),   # 2: spare oak mid
            (240, 208, 120),  # 3: spare oak highlight
            (16, 64, 24),     # 4: woven leaf rug deep outline
            (64, 128, 48),    # 5: woven leaf mid green
            (136, 192, 72),   # 6: woven leaf bright diamond
            (196, 148, 84),   # 7: exact honey wood floor base
        ],
        7: [(0, 0, 0)] * 7,
    })

    # Slot 2 ($13): Curved golden-oak hollow-tree bark walls & rounded inner corners
    n16 = tile_from_str_grid([
        "0000000000000000",
        "1112222222211122",
        "2223333333322233",
        "2233333333322333",
        "1111111111111111",
        "1223221223221223",
        "1223221223221223",
        "1222221222221222",
        "1222211222211222",
        "1222211222211222",
        "1122111122111122",
        "1122111122111122",
        "0111100111100111",
        "0111100111100111",
        "0011000011000011",
        "0000000000000000",
    ])
    w16 = tile_from_str_grid([
        "0122111111100000",
        "0123122221111000",
        "0123122322111100",
        "0123122322111100",
        "0122122222111000",
        "0122111111100000",
        "0123122221111000",
        "0123122322111100",
        "0123122322111100",
        "0123122322111100",
        "0122122222111000",
        "0122111111100000",
        "0123122221111000",
        "0123122322111100",
        "0123122221111000",
        "0122111111100000",
    ])
    nw_out16 = tile_from_str_grid([
        "0000000000000000",
        "0000000001112222",
        "0000000112233333",
        "0000011233333333",
        "0000123322111111",
        "0001233211223221",
        "0012332122223221",
        "0012321223222221",
        "0123212232222211",
        "0123212322222211",
        "0123212222112211",
        "0122122221112211",
        "0122122211011110",
        "0122122110011110",
        "0122121100001100",
        "0122111000000000",
    ])
    nw_in16 = tile_from_str_grid([
        "1223221222211110",
        "1223221223221110",
        "1222221223222110",
        "1222211222221100",
        "1122111222211000",
        "1223221122110000",
        "1223221111100000",
        "1222211111000000",
        "1122111122110777",
        "1122111021107777",
        "0111110011077777",
        "0111100010777777",
        "0011000007777777",
        "0000000077777777",
        "0000000077777777",
        "0000000077777777",
    ])
    floor16 = tile_from_str_grid([
        "2222222222222222",
        "2233322222233222",
        "2222222222222222",
        "2222221222222222",
        "2222222222222222",
        "2222333322222222",
        "2222222222222222",
        "1112111111111111",
        "2222222222222222",
        "2222222233322222",
        "2222222222222222",
        "2222222222221222",
        "2233222222222222",
        "2222222222222222",
        "2222222222222222",
        "1111111111121111",
    ])
    floor8_tl = slice_canvas(floor16, 0, 0)

    diag_tiles: list[list[list[int]]] = []
    for row in range(4):
        g = [[0] * 8 for _ in range(8)]
        for y in range(8):
            for x in range(8):
                d = 8 * row + x + y
                u = (x - y - 8 * row) & 7
                if d <= 14:
                    g[y][x] = 0
                elif d <= 16:
                    g[y][x] = 1
                elif d <= 19:
                    g[y][x] = 3 if u in (1, 2, 3, 5, 6) else 2
                elif d <= 26:
                    g[y][x] = 1 if u == 0 else (3 if u == 3 else 2)
                elif d <= 29:
                    g[y][x] = 1
                else:
                    g[y][x] = 0
        diag_tiles.append(g)
    diag_tiles.append(solid_tile(4))

    s2 = empty_sheet_grid()
    bind_wall_kit_slot2(
        s2, north16=n16, west16=w16, nw_outer16=nw_out16, nw_inner16=nw_in16,
        floor_tile8=floor8_tl, void_idx=0, diag_tiles=diag_tiles,
    )

    # Slot 3 ($07): 100% walkable floor, woven leaf rug (0x0C5), south bark doorway (0xFE3), sunbeam (0xFC9)
    s3 = empty_sheet_grid()
    bind_2x2_full(s3, (0x0EC, 0x0ED, 0x0FC, 0x0FD), floor16)

    rug_tile16 = tile_from_str_grid([
        "5555555665555555",
        "5555556666555555",
        "5555566556655555",
        "5555665445665555",
        "5556654554566555",
        "5566545665456655",
        "5665456556545665",
        "6654565445654566",
        "6654565445654566",
        "5665456556545665",
        "5566545665456655",
        "5556654554566555",
        "5555665445665555",
        "5555566556655555",
        "5555556666555555",
        "5555555665555555",
    ])
    bind_2x2_full(s3, (0x0CA, 0x0CB, 0x0DA, 0x0DB), rug_tile16)

    door_16x16 = tile_from_str_grid([
        "1000013333100001",
        "1011033443301101",
        "1010444444440101",
        "1010433333340101",
        "1010434444340101",
        "1010334444330101",
        "1010334444330101",
        "1010334444330101",
        "1010333443330101",
        "1010333333330101",
        "1010133333310101",
        "1010111111110101",
        "1010344444430101",
        "1010133333310101",
        "0000011111100000",
        "0000000000000000",
    ])
    bind_2x2_full(s3, (0x0D4, 0x0D5, 0x0D6, 0x0D7), door_16x16)

    sunbeam_16x16 = tile_from_str_grid([
        "2223344444433222",
        "2233443443443322",
        "2233333443333322",
        "2233334444333322",
        "2233333333333322",
        "2333343333433332",
        "2333333333333332",
        "1113113333113111",
        "2333333443333332",
        "2233333333333322",
        "2233333333333322",
        "2223333333333222",
        "2222333333332222",
        "2222233333322222",
        "2222222222222222",
        "1111111111121111",
    ])
    bind_2x2_full(s3, (0x0CC, 0x0CD, 0x0DC, 0x0DD), sunbeam_16x16)

    # Slot 5 ($23): Solid tiny-world furniture + Bark Knothole Window
    s5 = empty_sheet_grid()

    bed_rows = [
        "1331133113311331",
        "1331133113311331",
        "1111111000000000",
        "1111100777777777",
        "0111077777777777",
        "0110777111777777",
        "0007771177777777",
        "0007711777777777",
        "2205566677777777",
        "2205666677777777",
        "2205666657777777",
        "2205666665555555",
        "2205666666666665",
        "2205666666566665",
        "2205666666656665",
        "2205666666665665",
        "2205666666666565",
        "2205666665666655",
        "2205666666566665",
        "2205666666656665",
        "2205566666665665",
        "2220556666666555",
        "2220555666666555",
        "2222055555555555",
        "2220777777777777",
        "2222077111111111",
        "2222077777777777",
        "2222207777777777",
        "2222220111111111",
        "2222222000000000",
        "2222222222222222",
        "2222222222222222",
    ]
    bind_obj_4x4_sym(s5, tile_from_str_grid(bed_rows))

    leaf_table_rows = [
        "7777777777444444",
        "7777777744666666",
        "7777777466665666",
        "7777774666656666",
        "7777774665566666",
        "7777774656666655",
        "7777777455555555",
        "7777777744444444",
        "2222222077777777",
        "2222222055577775",
        "2222222055555555",
        "2222222205500555",
        "2222222207502205",
        "2222222205502200",
        "2222222200002222",
        "2222222222222222",
        "2222222222000000",
        "2222222220777777",
        "2222222220577777",
        "2222222220055555",
        "2222222222055000",
        "2222222222000222",
        "2222222222222222",
        "2222222222222222",
    ]
    bind_obj_03a_4x3(s5, tile_from_str_grid(leaf_table_rows))

    spool_rows = [
        "2222222222222222",
        "2222220000000000",
        "2222207777777777",
        "2222077111111111",
        "2222071777777777",
        "2222077777777777",
        "2222201111111111",
        "2222220000000000",
        "2222220666666666",
        "2222220555555555",
        "2222220666666666",
        "2222220556666666",
        "2222220666666666",
        "2222220555555555",
        "2222220666666666",
        "2222220555555555",
        "4444400000000000",
        "4444033333333333",
        "4444033111111111",
        "4444011111111111",
        "4444400000000000",
        "4444444444444444",
        "4444444444444444",
        "4444444444444444",
    ]
    bind_obj_04c_4x3(s5, tile_from_str_grid(spool_rows))

    button_left_8x16 = tile_from_str_grid([
        "44440000",
        "44003333",
        "40333311",
        "40311133",
        "03313333",
        "03133003",
        "03133003",
        "03133333",
        "03133333",
        "03133003",
        "03133003",
        "03313333",
        "40111111",
        "40011111",
        "44000000",
        "44444444",
    ])
    bind_obj_127_2x2(s5, button_left_8x16)

    knothole_left_16x16 = tile_from_str_grid([
        "0000000000000000",
        "1112222204455555",
        "2223333000444444",
        "2233330000666666",
        "1111100006666666",
        "1223000066566656",
        "1220000065566556",
        "1220000055465546",
        "1220000054565456",
        "1220000054555455",
        "1122000045545545",
        "1122100044544544",
        "0111110000444444",
        "0111111000000000",
        "0011000000000000",
        "0000000000000000",
    ])
    bind_obj_12a_4x2(s5, knothole_left_16x16)

    sheets = {0x13: s2, 0x07: s3, 0x23: s5}
    for sid, grid in sheets.items():
        assert_sheet_gbc_4color(grid, f"minish_house_v2.${sid:02X}")

    return {
        "pal_words": pal,
        "sheets": sheets,
        "dedupe_sheets": {0x61, 0x0E, 0x1C, 0x5C, 0x5D},
        "dedupe_aliases": {
            0x00: (0, 0x61),
            0x02: (0, 0x61),
            0x0A: (0, 0x61),
        },
        "sheet_aliases": {
            0x10: (2, 0x13),
            0x11: (2, 0x13),
            0x12: (2, 0x13),
            0x14: (2, 0x13),
            0x15: (2, 0x13),
        },
        "row_pal": {2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7},
    }


def _synthesize_slope45_from_north16(
    north16: list[list[int]],
    *,
    bright_idx: int,
    mid_idx: int,
    dark_idx: int,
    void_idx: int,
    floor_tile8: list[list[int]],
) -> list[list[list[int]]]:
    from collections import Counter

    rank_to_idx = [bright_idx, mid_idx, dark_idx, void_idx]
    idx_to_rank = {idx: r for r, idx in enumerate(rank_to_idx)}
    row_prof = [
        Counter(idx_to_rank.get(v, 1) for v in north16[v_row]).most_common(1)[0][0]
        for v_row in range(16)
    ]
    tiles: list[list[list[int]]] = []
    for row in range(4):
        g = [[void_idx] * 8 for _ in range(8)]
        for y in range(8):
            for x in range(8):
                d = 8 * row + x + y
                u = (x - y - 8 * row) & 15
                if d <= 14:
                    r_sh = 3
                elif d == 15 or d == 30:
                    r_sh = 3
                elif d <= 17:
                    r_sh = 1 if (u == 0 or u == 8) else 0
                elif d == 18:
                    r_sh = 2 if u == 0 else (0 if row_prof[3] == 0 else 1)
                elif d <= 26:
                    base = row_prof[d - 15]
                    seam_u = 2 if d < 22 else 10
                    if u == seam_u or u == ((seam_u + 5) & 15):
                        r_sh = min(3, max(2, base + 1))
                    elif u == ((seam_u + 1) & 15) and base >= 1:
                        r_sh = max(0, base - 1)
                    else:
                        r_sh = base
                elif d <= 29:
                    r_sh = 3 if (u == 8 and d == 29) else 2
                else:
                    r_sh = 2
                g[y][x] = rank_to_idx[r_sh]
        tiles.append(g)
    tiles.append(floor_tile8)
    return tiles


def build_maku_inside_v1() -> dict:
    """Wave 2 Girl Maku Inside ($014C) — V1 Pick: Emerald Heartwood Sanctuary (Lane C).

    Dedicated 8-bit GBC room style decoupled from shared `cave` ($117):
      - Slot 0 ($02, aliased $00/$0A/$61): deduped against `house.61` (0 B net; $013/$015 black on Row 7).
      - Slot 1 ($03, aliased $01): C4-inspired south arch 0x12E (69 B LZ2).
      - Slot 2 ($12, aliased $10/$11/$13/$14/$15): vertical-ribbed emerald living-bark walls + 45-deg root corners (286 B LZ2).
      - Slot 3 ($0B): sage-olive heartwood floor, serene moon-jade Pearl dais 0x0C5, lotus stepping stones 0x034 (194 B LZ2).
      - Slot 4 ($0E): carved moon-leaf sanctuary corners 0x0E1 + moon-jade border 0x0E2 (56 B LZ2).
      - Slot 5 ($21): mossy root outcrops 0x04D/0x03A, spirit-bud lanterns 0x127, Option 2 north door art 0x129/0x12A/0x0E8 (504 B LZ2).
      - Slot 7 ($0F): 4-color GBC Moon Pearl chest 0xF99 ($1E1/$1F1/$1E2/$1F2) + C4 scroll foot ($1F8/$1F9) (50 B LZ2).
    """
    pal = make_pal_words({
        2: [
            (20, 72, 48),     # 1: emerald bark dark
            (56, 136, 76),    # 2: emerald bark mid
            (152, 212, 148),  # 3: sunlit jade bark rim
            (88, 60, 36),     # 4: weathered C4 bark dark
            (152, 112, 68),   # 5: weathered C4 bark mid
            (232, 216, 152),  # 6: C4 highlight / crescent moon seal
            (92, 128, 84),    # 7: exact sage heartwood floor base
        ],
        3: [
            (60, 92, 60),
            (92, 128, 84),
            (120, 156, 104),
            (156, 192, 128),
            (20, 72, 48),
            (56, 136, 76),
            (152, 212, 148),
        ],
        4: [
            (60, 92, 60),
            (92, 128, 84),
            (120, 156, 104),
            (156, 192, 128),
            (28, 64, 44),
            (68, 116, 68),
            (140, 192, 120),
        ],
        5: [
            (32, 84, 68),
            (88, 160, 124),
            (184, 236, 200),
            (244, 252, 236),
            (92, 128, 84),
            (48, 76, 56),
            (144, 208, 168),
        ],
        6: [
            (64, 44, 28),
            (188, 136, 48),
            (248, 232, 152),
            (64, 112, 84),
            (120, 176, 140),
            (188, 232, 200),
            (240, 252, 236),
        ],
        7: [(0, 0, 0)] * 7,
    })

    n16 = tile_from_str_grid([
        "0000000000000000",
        "3332333332333323",
        "3221233221233212",
        "2211222211222212",
        "2112221212221211",
        "1222121122121122",
        "2212112221121221",
        "1122212112221122",
        "2121122212112212",
        "1221221221122121",
        "2112211212211211",
        "1121122111211212",
        "1211211121112111",
        "1112111211121111",
        "0111011101110111",
        "0000000000000000",
    ])
    w16 = [[n16[x][y] for x in range(16)] for y in range(16)]
    nw_out = tile_from_str_grid([
        "0000000000000000",
        "0333332333323332",
        "0332221233212221",
        "0322112222112212",
        "0321122121221211",
        "0212221122121122",
        "0322121221121221",
        "0321221112221122",
        "0212112212112212",
        "0321122121122121",
        "0322112112211211",
        "0211211111211212",
        "0321121121112111",
        "0321111211121111",
        "0211111101110110",
        "0000000000000000",
    ])
    nw_in = tile_from_str_grid([
        "0000000000000000",
        "0111011101110110",
        "0121112111211120",
        "0112121121121210",
        "0122112212112210",
        "0221211221211220",
        "0212221122122120",
        "0221122112212210",
        "0322121221122120",
        "0321221122121220",
        "0322212212212210",
        "0332112221122120",
        "0332221232212220",
        "0333222333223320",
        "0333333333333330",
        "0000000000000000",
    ])

    floor16 = tile_from_str_grid([
        "2222221222222222",
        "2223222222212222",
        "2222222222222232",
        "2122222232222222",
        "2222222222221222",
        "2222342222222222",
        "2222232221222222",
        "2212222222222222",
        "2222222222222122",
        "2222212222322222",
        "2232222222222222",
        "2222222122222322",
        "2222222222222221",
        "2122222222342222",
        "2222232222232222",
        "2222222212222222",
    ])
    floor8_tl = slice_canvas(floor16, 0, 0)
    diag_tiles = _synthesize_slope45_from_north16(
        n16, bright_idx=3, mid_idx=2, dark_idx=1, void_idx=0, floor_tile8=floor8_tl
    )

    dais16 = tile_from_str_grid([
        "4445555555555444",
        "4556666666666554",
        "4566555555556654",
        "5665555665555665",
        "5655566666655565",
        "5655666776665565",
        "5655667777665565",
        "5656677667766565",
        "5656677667766565",
        "5655667777665565",
        "5655666776665565",
        "5655566666655565",
        "5665555665555665",
        "4566555555556654",
        "4556666666666554",
        "4445555555555444",
    ])

    path8 = tile_from_str_grid([
        "77711777",
        "77122177",
        "71233217",
        "12322321",
        "12322321",
        "71233217",
        "77122177",
        "77711777",
    ])
    rosette8 = tile_from_str_grid([
        "77777771",
        "77777112",
        "77711223",
        "77122332",
        "77123322",
        "71233223",
        "71222233",
        "12322333",
    ])
    glow8 = tile_from_str_grid([
        "44555544",
        "45566554",
        "55655655",
        "56555565",
        "56555565",
        "55655655",
        "45566554",
        "44555544",
    ])

    c4_arch = tile_from_str_grid([
        "FFFF0000FFFFFFFF",
        "FFF0LLLL0FFFFFFF",
        "FF0LLDDDL0FFFFFF",
        "FF0LD00DL0MMMMMM",
        "FF0LDDDDL0LLLLLL",
        "FFF00DDD00MMMMMM",
        "FF00LDDD00000000",
        "FF0LLDDD00000000",
        "000LDDDM00000000",
        "000LDDDM00000000",
        "000LDDDM00000000",
        "000LMDMM00000000",
        "000LDDDM00000000",
        "000LDDDM00000000",
        "000LMDMM00000000",
        "000LDDDM00000000",
        "000LDDDM00000000",
        "000LDDDM00000000",
        "000LDDDM00000000",
        "000LMDMM00000000",
        "000LDDDM00000000",
        "000LDDDM00000000",
        "000LMDMM00000000",
        "000LDDDM00000000",
        "000LLDD000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
    ], {"F": 7, "0": 0, "D": 4, "M": 5, "L": 6})

    root_outcrop = tile_from_str_grid([
        "7777770000000000",
        "7777001122222111",
        "7770122221122222",
        "7701221122221122",
        "7012212221122211",
        "7012122112221122",
        "0122121222112221",
        "0121122211222112",
        "0122223322212332",
        "0123333221223322",
        "0123222112233211",
        "0122111222322112",
        "0112222332211221",
        "0122333221122110",
        "0123221112211001",
        "0012110011100112",
        "0011101122111221",
        "0122112222212210",
        "0122222222111100",
        "0122111211000000",
        "0011100110001110",
        "0001100000112210",
        "7000000001222100",
        "7700000000111007",
        "7777000000000777",
        "7777771777777777",
        "7777777777717777",
        "7177777777777777",
        "7777777777771777",
        "7777777771777777",
        "7717777777777777",
        "7777777777777177",
    ])
    root_knee = tile_from_str_grid([
        "7777700000000000",
        "7770011222211222",
        "7701222211222211",
        "7012211222211222",
        "0122122211222211",
        "0121121122211222",
        "0122222211222112",
        "0112211222112221",
        "0577557775577755",
        "0575577557775577",
        "0555775577557755",
        "2057750555057550",
        "2205500000055002",
        "2220022200000222",
        "2222222222222222",
        "2222222222222222",
        "2223222222212222",
        "2222222222222232",
        "2122222232222222",
        "2222222222221222",
        "2222322222222222",
        "2222222221222222",
        "2222222222222222",
        "2222222222222222",
    ])
    lantern_8x16 = tile_from_str_grid([
        "FFFFF000",
        "FFFF0MBB",
        "FFF0MBBB",
        "FF0MMBBB",
        "FF0MMMBB",
        "FFF0MMMM",
        "FFFF0000",
        "FFF00MMM",
        "FF0DDMMM",
        "FF0DDDDM",
        "FFF0DDDD",
        "FF0DDDDD",
        "FF00DDDD",
        "FFF00000",
        "FFFFFFFF",
        "FFFFFFFF",
    ], {"F": 5, "0": 0, "D": 6, "M": 2, "B": 4})
    shut_door = tile_from_str_grid([
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "32332000000LLLLL",
        "21232000LLLMMMMM",
        "221220LLMMDDDDDD",
        "122120LMMDD00000",
        "212120LMD000DDDD",
        "122210LMD00DDMMM",
        "221210LMD0DMDDDD",
        "121120LMD0DMDDDD",
        "212110LMD0DM0GGD",
        "122120LMD0DM0GG0",
        "211220LMD0DM0GG0",
        "112110LMD0DM0GGD",
        "121120LMD0DMD00G",
        "111210LMD0DMDDDD",
        "011100LMD00DDMMM",
        "000000LLD0000000",
        "FFFFFF0000000000",
        "FFFFFFFFFFFFFFFF",
        "FFFFFFFFFFFFFFFF",
        "FFFFFFFFFFFFFFFF",
        "FFFFFFFFFFFFFFFF",
        "FFFFFFFFFFFFFFFF",
        "FFFFFFFFFFFFFFFF",
        "FFFFFFFFFFFFFFFF",
    ], {"0": 0, "D": 1, "M": 2, "L": 3, "G": 6, "F": 7, "1": 1, "2": 2, "3": 3})
    open_lintel = tile_from_str_grid([
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "32332000000LLLLL",
        "21232000LLLMMMMM",
        "221220LLMMDDDDDD",
        "122120LMMDD00000",
        "212120LMD0000000",
        "122210LMD0000000",
        "221210LMD0000000",
        "121120LMD0000000",
    ], {"0": 0, "D": 1, "M": 2, "L": 3, "1": 1, "2": 2, "3": 3})
    e8_mouth = tile_from_str_grid([
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "0000000000000000",
        "00DDDDDDDDDDDD00",
        "0DBBBBBBBBBBBBD0",
        "00DDDDDDDDDDDD00",
        "FFFFFFFFFFFFFFFF",
        "FFFFFFFFFFFFFFFF",
        "FFFFFFFFFFFFFFFF",
        "FFFFFFFFFFFFFFFF",
    ], {"0": 0, "D": 1, "B": 3, "F": 5})

    # Exact 8-bit GBC small chest left halves ($1E1/$1F1 closed, $1E2/$1F2 open; mirrored by 0xF99)
    chest_cmap = {".": 0, "1": 1, "2": 2, "3": 3}
    chest_closed_top = tile_from_str_grid([
        "........",
        ".22....2",
        ".33.11.3",
        ".33.11.3",
        ".33.11.3",
        ".33.11.3",
        ".33.11.3",
        ".33.11.3",
    ], chest_cmap)
    chest_closed_bot = tile_from_str_grid([
        ".3333333",
        ".2222222",
        ".2222222",
        "......2.",
        ".22.1.22",
        ".22.....",
        ".2222222",
        "........",
    ], chest_cmap)
    chest_open_top = tile_from_str_grid([
        "........",
        ".3333333",
        ".3......",
        ".3.11111",
        ".3.11111",
        ".3......",
        ".3......",
        ".3......",
    ], chest_cmap)
    chest_open_bot = tile_from_str_grid([
        ".3333333",
        ".2222222",
        ".2222222",
        "......2.",
        ".22.1.22",
        ".22.....",
        ".2222222",
        "........",
    ], chest_cmap)

    s1 = empty_sheet_grid()
    s2 = empty_sheet_grid()
    s3 = empty_sheet_grid()
    s4 = empty_sheet_grid()
    s5 = empty_sheet_grid()
    s7 = empty_sheet_grid()

    # Slot 1 ($03) + Slot 7 ($0F) C4 south arch 0x12E
    put_tile(s1, 0x064, slice_canvas(c4_arch, 0, 0))
    put_tile(s1, 0x066, slice_canvas(c4_arch, 0, 1))
    put_tile(s1, 0x05F, slice_canvas(c4_arch, 1, 0))
    put_tile(s1, 0x06F, slice_canvas(c4_arch, 1, 1))
    put_tile(s1, 0x07F, slice_canvas(c4_arch, 1, 2))
    put_tile(s7, 0x1F8, slice_canvas(c4_arch, 0, 3))
    put_tile(s7, 0x1F9, slice_canvas(c4_arch, 1, 3))

    # Slot 7 ($0F) GBC Moon Pearl chest 0xF99
    put_tile(s7, 0x1E1, chest_closed_top)
    put_tile(s7, 0x1F1, chest_closed_bot)
    put_tile(s7, 0x1E2, chest_open_top)
    put_tile(s7, 0x1F2, chest_open_bot)

    # Slot 2 ($12) living emerald-bark walls & 45-deg root corners
    bind_wall_kit_slot2(
        s2, north16=n16, west16=w16, nw_outer16=nw_out, nw_inner16=nw_in,
        floor_tile8=floor8_tl, void_idx=0, diag_tiles=diag_tiles,
    )

    # Slot 3 ($0B) floor, Pearl dais, stepping stones
    bind_2x2_full(s3, (0x0EC, 0x0ED, 0x0FC, 0x0FD), floor16)
    bind_2x2_full(s3, (0x0CA, 0x0CB, 0x0DA, 0x0DB), dais16)
    put_tile(s3, 0x0D0, path8)

    # Slot 4 ($0E) sanctuary rosette & moon-jade border
    put_tile(s4, 0x10C, rosette8)
    put_tile(s4, 0x10F, glow8)

    # Slot 5 ($21) root outcrops, lanterns, Option 2 north door art
    for r, (c0, c1) in enumerate(((0x140, 0x141), (0x160, 0x161), (0x150, 0x151), (0x170, 0x171))):
        put_tile(s5, c0, slice_canvas(root_outcrop, 0, r))
        put_tile(s5, c1, slice_canvas(root_outcrop, 1, r))
    bind_obj_03a_4x3(s5, root_knee)
    bind_obj_127_2x2(s5, lantern_8x16)
    bind_obj_4x4_sym(s5, shut_door)
    bind_obj_12a_4x2(s5, open_lintel)
    bind_2x2_full(s5, (0x176, 0x177, 0x178, 0x179), e8_mouth)
    put_tile(s5, 0x173, path8)

    sheets = {0x03: s1, 0x12: s2, 0x0B: s3, 0x0E: s4, 0x21: s5, 0x0F: s7}
    for sid, grid in sheets.items():
        assert_sheet_gbc_4color(grid, f"maku_inside_v1.${sid:02X}")

    return {
        "pal_words": pal,
        "sheets": sheets,
        "sheet_slots": {0x03: 1, 0x12: 2, 0x0B: 3, 0x0E: 4, 0x21: 5, 0x0F: 7},
        "dedupe_sheets": {0x5C, 0x5D},
        "dedupe_aliases": {
            0x02: (0, 0x61),
            0x00: (0, 0x61),
            0x0A: (0, 0x61),
            0x61: (0, 0x61),
        },
        "sheet_aliases": {
            0x01: (1, 0x03),
            0x10: (2, 0x12),
            0x11: (2, 0x12),
            0x13: (2, 0x12),
            0x14: (2, 0x12),
            0x15: (2, 0x12),
        },
        "row_pal": {2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7},
    }


CUSTOM_BUILDERS = {
    "minish_house_v2": build_minish_house_v2,
    "maku_inside_v1": build_maku_inside_v1,
}


def build_custom_style(builder_name: str) -> dict:
    if builder_name not in CUSTOM_BUILDERS:
        raise ValueError(f"Unknown custom Abyss GBC style builder: {builder_name!r}")
    return CUSTOM_BUILDERS[builder_name]()
