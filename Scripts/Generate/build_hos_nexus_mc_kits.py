#!/usr/bin/env python3
"""Build Wing 1 MC 4-tile kits: Hall of Secrets ($87) + Root Nexus ($9C)."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import interiors_mc_common as imc  # noqa: E402
import stage_wall_kit as swk  # noqa: E402

HOS_ROOMS = [
    0x011, 0x012, 0x021, 0x022, 0x040, 0x041, 0x042,
    0x135, 0x136, 0x137, 0x138, 0x139, 0x13A,
]
NEXUS_ROOMS = [0x020]

# Warm Sacred Timber (Maku Heartwood) — fixes bright-green Pal 0x16 LO rows while
# keeping Row 2 LO == HI monotonic and preserving Row 6 LO chests & Row 7 LO water.
# Row 2 = heartwood bark ramp (MC Interior5 hollow-tree lobes; b4 cut, scawful 2026-11-22/23 + 2026-11-29
# "the hall of secrets needs the tree root interior walls" -> "2: MC hollow tree").
_BARK_RGB5 = [(3, 2, 4), (8, 3, 5), (11, 6, 7), (14, 9, 8), (18, 12, 9), (22, 15, 11), (26, 20, 14)]
HOS_ROW2_WORDS = [(b << 10) | (g << 5) | r for r, g, b in _BARK_RGB5]
HOS_OLD_TIMBER_WORDS = [0x0843, 0x0C87, 0x110C, 0x1591, 0x1E36, 0x2AFC, 0x577F]
HOS_ROW3_LO_METALLIC = [0x18C6, 0x2D6B, 0x5294, 0x77BD, 0x252F, 0x1AD5, 0x29F5]
HOS_ROW3_HI = [0x0C43, 0x1486, 0x1928, 0x21E9, 0x2E6C, 0x3F11, 0x5777]
HOS_ROW4_WORDS = [0x0C22, 0x0C45, 0x1487, 0x14CA, 0x190C, 0x1D4F, 0x29D2]
# Keep Row 2 LO matching walls (mahogany bark); put warm gilded oak in Row 5 LO/HI for Wing 1 Slot-0 doors & Slot-2 windows.
HOS_ROW5_LO = [0x0843, 0x0C66, 0x10A9, 0x190D, 0x2192, 0x2E37, 0x3EDD]
HOS_ROW5_HI = [0x0843, 0x0C66, 0x10A9, 0x190D, 0x2192, 0x2E37, 0x3EDD]
HOS_ROW7_HI = [0x0C42, 0x1505, 0x1D88, 0x2A0C, 0x3A91, 0x1043, 0x1043]


# Diagonal floor-side fill: old-timber plank (pal 5, the $022 floor) behind the 2px cast shadow,
# so bottom diagonals don't punch black stair-steps through the floor (scawful 2026-11-30 "B floor tone").
_DIAG_PLANK = ["22222222", "33344433", "44444444", "44444442", "33344444", "44444444", "44444444", "22222222"]


def _diag_plank_fill(north_2x4: list[list[list[list[int]]]]) -> list[list[int]]:
    w4 = imc.build_interior_4tile_diagonals(north_2x4)[4]
    return [[v or int(_DIAG_PLANK[y][x]) for x, v in enumerate(row)] for y, row in enumerate(w4)]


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
    """Stamp crisp 3BPP dark-crevice + pale-chip cracks across the middle wall throat."""
    out = [[[list(px) for px in t] for t in row] for row in wall_grid]
    for idx, (r, c) in enumerate(cells):
        t = out[r][c]
        if vertical:
            pts = [(1, 2), (2, 3), (3, 3), (4, 4), (5, 5), (6, 4), (7, 5)] if idx % 2 == 0 else [(0, 4), (1, 3), (2, 3), (3, 2), (4, 2), (5, 3), (6, 4)]
        else:
            pts = [(2, 1), (3, 2), (3, 3), (4, 4), (5, 5), (4, 6), (5, 7)] if idx % 2 == 0 else [(4, 0), (3, 1), (3, 2), (2, 3), (2, 4), (3, 5), (4, 6)]
        for py, px in pts:
            t[py][px] = 1
            if px + 1 < 8 and t[py][px + 1] > 2:
                t[py][px + 1] = max(2, t[py][px + 1] - 1)
    return out


def _overlay_bars(
    passage_grid: list[list[list[list[int]]]],
    cells: list[tuple[int, int]],
    bars_grid: list[list[list[list[int]]]],
) -> list[list[list[list[int]]]]:
    """Fill the open throat of a Passage grid with iron bars."""
    out = [[list(row) for row in r] for r in passage_grid]
    for br in range(2):
        for bc in range(2):
            tr, tc = cells[br * 2 + bc]
            out[tr][tc] = bars_grid[br][bc]
    return out


def _make_grid_6x4_from_walls(n_2x4: list[list[list[list[int]]]]) -> list[list[list[list[int]]]]:
    return [[n_2x4[r][c % 2] for c in range(6)] for r in range(4)]


def _make_grid_4x6_from_walls(w_4x2: list[list[list[list[int]]]]) -> list[list[list[list[int]]]]:
    return [[w_4x2[r % 2][c] for c in range(4)] for r in range(6)]


# ---- MC hollow-tree bark walls (Interior5 root-arch lobes) ----
BARK_DONOR = Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/Graphics/MCGFX/Interior5.png")
# Interior5 bark colours -> ramp index 1 (darkest) .. 7 (lightest)
BARK_MAP = {
    (8, 8, 40): 1, (72, 0, 40): 2, (80, 48, 96): 3, (112, 64, 80): 4, (120, 56, 104): 4,
    (160, 88, 104): 5, (184, 120, 88): 6, (192, 120, 104): 6, (208, 152, 96): 7, (224, 168, 136): 7,
}
BARK_LOBE_X0, BARK_LOBE_Y0 = 68, 7  # off-grid 16 px window, symmetric crowns cut (scawful 2026-11-22)
BARK_CAP_Y0 = 13  # lobe-body rows reused for the textured wall cap


def _bark_index(rgb: tuple[int, int, int]) -> int:
    """Ramp index of the nearest Interior5 bark colour."""
    if rgb in BARK_MAP:
        return BARK_MAP[rgb]
    return BARK_MAP[min(BARK_MAP, key=lambda k: sum((a - b) ** 2 for a, b in zip(k, rgb)))]


def _tiles(px: list[list[int]], tw: int, th: int) -> list[list[list[list[int]]]]:
    return [[[px[r * 8 + y][c * 8 : c * 8 + 8] for y in range(8)] for c in range(tw)] for r in range(th)]


def _bark_walls() -> dict[str, list[list[list[list[int]]]]]:
    """4-tile wall grids cut from the b4 bark lobe window.

    North depth (32 px, outer -> room): 8 cap rows (outline + darkened lobe bark), then 24 lobe rows (y7..30)
    whose bottom rows turn donor floor into crevice shadow. West = transpose of North,
    S = vflip(N), E = hflip(W); corners are mitred from the same N/W pixels.
    """
    p = Image.open(BARK_DONOR).convert("RGB").load()
    # Smooth organic bark cap: outer dark outline (y=0), soft shadowed rim (y=1..2), then rounded darkened lobe bark
    # without harsh idx-1 black pits or idx-6 spikes right against the dark ceiling.
    roof = [[1] * 16]
    for d in range(7):
        raw_row = [max(2, _bark_index(p[BARK_LOBE_X0 + a, BARK_CAP_Y0 + d]) - 1) for a in range(16)]
        if d == 0:
            raw_row = [min(3, v) for v in raw_row]
        elif d == 1:
            raw_row = [min(4, max(3, v)) for v in raw_row]
        else:
            raw_row = [min(5, v) for v in raw_row]
        roof.append(raw_row)
    lobe = [[_bark_index(p[BARK_LOBE_X0 + a, BARK_LOBE_Y0 + d]) for a in range(16)] for d in range(24)]
    for d in range(20, 24):
        lobe[d] = [(1 if d == 23 else 2) if v >= 6 else v for v in lobe[d]]
    N = roof + lobe  # N[depth][along], 32 x 16
    north = N
    west = [[N[x][y] for x in range(32)] for y in range(16)]  # [along][depth]
    outer = [[N[y][x % 16] if x > y else N[x][y % 16] if x < y else min(N[y][x % 16], N[x][y % 16]) for x in range(32)] for y in range(32)]
    inner = [[N[x][y % 16] if x > y else N[y][x % 16] if x < y else min(N[y][x % 16], N[x][y % 16]) for x in range(32)] for y in range(32)]
    vf = lambda px: px[::-1]  # noqa: E731
    hf = lambda px: [r[::-1] for r in px]  # noqa: E731
    return {
        "n": _tiles(north, 2, 4), "s": _tiles(vf(north), 2, 4),
        "w": _tiles(west, 4, 2), "e": _tiles(hf(west), 4, 2),
        "nw_out": _tiles(outer, 4, 4), "sw_out": _tiles(vf(outer), 4, 4),
        "nw_in": _tiles(inner, 4, 4),
        "north_px": north,
    }


LOG_POST = (0, 96, 16, 128)  # Interior5 olive log post: lit face + shaded side
LOG_BEAM_END = (120, 0, 136, 16)  # Interior5 log beam left end
LOG_BEAM_MID = (136, 0, 152, 16)  # Interior5 log beam middle


def _log_door_images(north: list[list[int]]) -> dict[str, Image.Image]:
    """MC hollow-tree log door frame (Interior5), set into the bark wall.

    scawful 2026-11-29: "minish cap style frame but tree root or vines, use mc as reference" /
    "the frame is already right there". N = 48 x 32: posts left + hflip right, beam across the
    outer 16 px, dark opening x16..31 from depth 12. S = vflip(N), W = transpose(N), E = hflip(W).
    """
    src = Image.open(BARK_DONOR).convert("RGB")
    n = Image.new("RGB", (48, 32))
    bark = [tuple(c * 8 + c // 4 for c in _BARK_RGB5[v - 1]) for v in range(1, 8)]
    for d in range(32):
        for x in range(48):
            n.putpixel((x, d), bark[north[d][x % 16] - 1])
    for d in range(12, 32):
        for x in range(16, 32):
            n.putpixel((x, d), (8, 8, 40))
    post = src.crop(LOG_POST)
    end = src.crop(LOG_BEAM_END)
    n.paste(post, (0, 0))
    n.paste(post.transpose(Image.FLIP_LEFT_RIGHT), (32, 0))
    n.paste(end, (0, 0))
    n.paste(src.crop(LOG_BEAM_MID), (16, 0))
    n.paste(end.transpose(Image.FLIP_LEFT_RIGHT), (32, 0))
    w = n.transpose(Image.TRANSPOSE)
    return {
        "n": n, "s": n.transpose(Image.FLIP_TOP_BOTTOM),
        "w": w, "e": w.transpose(Image.FLIP_LEFT_RIGHT),
    }


def build_wing1() -> dict[str, object]:
    """Build hos_timber_a ($87) + hos_nexus_020 ($9C) kits, words, DFR1 doors, and editable assets."""
    rom = imc.resolve_base_rom()
    md03 = Image.open(imc.resolve_donor("minish_dungeon_03.png"))
    mi04 = Image.open(imc.resolve_donor("minish_inside_04.png"))

    ramp_wall = swk.ramp_rgb_from_words(HOS_ROW2_WORDS)
    ramp_key = swk.ramp_rgb_from_words(HOS_ROW3_LO_METALLIC)

    all_w1_rooms = HOS_ROOMS + NEXUS_ROOMS
    # Reserve $09D, $0B8, $0B9 (windows), plus $008/$018/$02E/$02F/$03E/$03F/$019/$01A in Slot 0,
    # and preserve Wing 1 nonwall + floor chars strictly!
    free_pools = imc.compute_safe_free_pool(
        all_w1_rooms,
        [0, 1, 2],
        extra_reserve={0x09D, 0x0B8, 0x0B9, 0x000, 0x015, 0x060, 0x0C0},
        rom=rom,
    )
    print(
        f"[W1] Free pools: Slot0={len(free_pools[0])}, Slot1={len(free_pools[1])}, Slot2={len(free_pools[2])}"
    )

    atlas = imc.TileAtlas(rom, {0: 0x61, 1: 0x01, 2: 0x13}, free_pools)

    # ---- 1. Walls, corners, diagonals, trims strictly in Slot 1 ($01) so $9C 0x020 shares 100% ----
    bark = _bark_walls()
    n_2x4, s_2x4, w_4x2, e_4x2 = bark["n"], bark["s"], bark["w"], bark["e"]
    nw_out, sw_out, nw_in = bark["nw_out"], bark["sw_out"], bark["nw_in"]

    wall_classes = imc.build_4tile_wall_classes(
        atlas,
        slot_order=[1],
        pal=2,
        north_2x4=n_2x4,
        south_2x4=s_2x4,
        west_4x2=w_4x2,
        east_4x2=e_4x2,
        nw_outer_4x4=nw_out,
        sw_outer_4x4=sw_out,
        nw_inner_4x4=nw_in,
        diag_pal=5,
        diag_floor_tile=_diag_plank_fill(n_2x4),
        include_timber_trims=True,
    )
    s1_used = len(atlas.allocated[1])
    print(f"[W1] Wall/corner/diag/trim tiles in Slot 1 ($01): {s1_used}/64 used")

    # ---- 2. Crisp warm MC window trim upgrade in Slot 2 ($13) for 0x138/0x139 ($09D, $0B8, $0B9) ----
    # Crop warm sunlit 16x16 window frame from minish_inside_04 [224, 0, 16, 16]
    win_2x2 = imc.crop_patch_grid(mi04, 224, 0, 2, 2, ramp_wall)
    atlas.put_fixed_char(0x09D, win_2x2[0][0])
    atlas.put_fixed_char(0x0B8, win_2x2[1][0])
    atlas.put_fixed_char(0x0B9, win_2x2[1][1])

    # ---- 3. Full DFR1 Doors in Slot 0 ($61) ----
    door_slots = [0, 2]
    # MC log door frames (Interior5) in the old-timber ramp (pal 5); see _log_door_images.
    ramp_timber = swk.ramp_rgb_from_words(HOS_ROW5_LO)
    logs = _log_door_images(bark["north_px"])
    key_n_raw = imc.crop_patch_grid(logs["n"], 0, 0, 6, 4, ramp_timber)
    key_s_raw = imc.crop_patch_grid(logs["s"], 0, 0, 6, 4, ramp_timber)
    key_w_raw = imc.crop_patch_grid(logs["w"], 0, 0, 4, 6, ramp_timber)
    key_e_raw = imc.crop_patch_grid(logs["e"], 0, 0, 4, 6, ramp_timber)

    pass_n_grid = _clear_throat_tiles(key_n_raw, [(2, 2), (2, 3), (3, 2), (3, 3)])
    pass_s_grid = _clear_throat_tiles(key_s_raw, [(0, 2), (0, 3), (1, 2), (1, 3)])
    pass_w_grid = _clear_throat_tiles(key_w_raw, [(2, 2), (2, 3), (3, 2), (3, 3)])
    pass_e_grid = _clear_throat_tiles(key_e_raw, [(2, 0), (2, 1), (3, 0), (3, 1)])

    # Keyhole badges quantized with ramp_key (Pal 3) for crisp gold/bronze lock highlight
    key_n_badge = imc.crop_patch_grid(md03, 336 + 16, 128 + 16, 2, 2, ramp_key)
    key_s_badge = imc.crop_patch_grid(md03, 432 + 16, 128, 2, 2, ramp_key)
    key_w_badge = imc.crop_patch_grid(md03, 448 + 16, 80 + 16, 2, 2, ramp_key)
    key_e_badge = imc.crop_patch_grid(md03, 400, 80 + 16, 2, 2, ramp_key)

    # Shutter bars from md03 [304, 176, 16, 16] (N/S) and 90-deg rotated for W/E
    bars_h_patch = md03.convert("RGB").crop((304, 176, 320, 192))
    bars_h = imc.crop_patch_grid(md03, 304, 176, 2, 2, ramp_key)
    bars_v_img = bars_h_patch.rotate(90)
    bars_v = imc.crop_patch_grid(bars_v_img, 0, 0, 2, 2, ramp_key)

    def alloc_door_with_badge(
        base_grid: list[list[list[list[int]]]],
        badge_cells: list[tuple[int, int]],
        badge_grid: list[list[list[list[int]]]],
        badge_pal: int,
    ) -> list[list[str]]:
        wgrid = atlas.alloc_grid(base_grid, 5, door_slots)
        bwords = atlas.alloc_grid(badge_grid, badge_pal, door_slots)
        for idx, (r, c) in enumerate(badge_cells):
            wgrid[r][c] = bwords[idx // 2][idx % 2]
        return wgrid

    w_pass_n = atlas.alloc_grid(pass_n_grid, 5, door_slots)
    w_pass_s = atlas.alloc_grid(pass_s_grid, 5, door_slots)
    w_pass_w = atlas.alloc_grid(pass_w_grid, 5, door_slots)
    w_pass_e = atlas.alloc_grid(pass_e_grid, 5, door_slots)

    w_key_n = alloc_door_with_badge(key_n_raw, [(2, 2), (2, 3), (3, 2), (3, 3)], key_n_badge, 3)
    w_key_s = alloc_door_with_badge(key_s_raw, [(0, 2), (0, 3), (1, 2), (1, 3)], key_s_badge, 3)
    w_key_w = alloc_door_with_badge(key_w_raw, [(2, 2), (2, 3), (3, 2), (3, 3)], key_w_badge, 3)
    w_key_e = alloc_door_with_badge(key_e_raw, [(2, 0), (2, 1), (3, 0), (3, 1)], key_e_badge, 3)

    w_shut_n = alloc_door_with_badge(pass_n_grid, [(2, 2), (2, 3), (3, 2), (3, 3)], bars_h, 3)
    w_shut_s = alloc_door_with_badge(pass_s_grid, [(0, 2), (0, 3), (1, 2), (1, 3)], bars_h, 3)
    w_shut_w = alloc_door_with_badge(pass_w_grid, [(2, 2), (2, 3), (3, 2), (3, 3)], bars_v, 3)
    w_shut_e = alloc_door_with_badge(pass_e_grid, [(2, 0), (2, 1), (3, 0), (3, 1)], bars_v, 3)

    # Cracked & Sealed walls built over cardinal wall sections so bombable walls blend cleanly (R4)
    cr_n = _overlay_cracks(_make_grid_6x4_from_walls(n_2x4), [(2, 2), (2, 3), (3, 2), (3, 3)], vertical=True)
    cr_w = _overlay_cracks(_make_grid_4x6_from_walls(w_4x2), [(2, 2), (2, 3), (3, 2), (3, 3)], vertical=False)

    w_cr_n = atlas.alloc_grid(cr_n, 2, door_slots)
    w_cr_s = [[imc.flip_door_word(w, fv=True) for w in row] for row in reversed(w_cr_n)]
    w_cr_w = atlas.alloc_grid(cr_w, 2, door_slots)
    w_cr_e = [[imc.flip_door_word(w, fh=True) for w in reversed(row)] for row in w_cr_w]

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
        "Sealed_N": w_cr_n,
        "Sealed_S": w_cr_s,
        "Sealed_W": w_cr_w,
        "Sealed_E": w_cr_e,
        "Blasted_N": w_pass_n,
        "Blasted_S": w_pass_s,
        "Blasted_W": w_pass_w,
        "Blasted_E": w_pass_e,
    }
    stair_up_n, stair_down_n = imc.make_stair_door_grids(w_pass_n, None)
    # Match warm gilded oak MC log frame (Pal 5) and replace olive $09EF with dark hollow-tree throat ($140C).
    stair_up_n[2][2], stair_up_n[2][3] = "$142E", "$142F"
    stair_up_n[3][2], stair_up_n[3][3] = "$143E", "$143F"
    stair_down_n[2][2], stair_down_n[2][3] = w_pass_n[2][2], w_pass_n[2][3]
    stair_down_n[3][2], stair_down_n[3][3] = "$1419", "$141A"
    grand_exit_s = imc.make_grandexit_s_from_passage_s(w_pass_s)
    door_frames = imc.write_door_frames_bundle(
        "hos_timber_a",
        "Hos",
        "87",
        "$45B700",
        "$45BE00",
        stamps,
        grand_exit_s=grand_exit_s,
        stair_up_n=stair_up_n,
        stair_down_n=stair_down_n,
    )

    print(
        f"[W1] Final slot usage: Slot0={len(atlas.allocated[0])}/{len(free_pools[0])}, "
        f"Slot1={len(atlas.allocated[1])}/{len(free_pools[1])}, "
        f"Slot2={len(atlas.allocated[2])}/{len(free_pools[2])}"
    )

    sheets_spec = imc.write_kit_sheets("hos_timber_a", atlas)
    in_place = sorted({f"{c:03X}" for sl in (0, 1, 2) for c in atlas.allocated[sl]})
    tile_types = atlas.build_tile_types(wall_slots=[1])
    # Mark cracked door tiles solid ($01) and window trims ($09D/$0B8/$0B9) walkable/preserve ($00)
    for ch in ("09D", "0B8", "0B9"):
        tile_types.pop(ch, None)

    expanded_pal = {
        "copy_of": "0x16",
        "copy_offset": "0x07BC",
        "splices": imc.make_expanded_palette_splices({
            2: (None, HOS_ROW2_WORDS),
            3: (None, HOS_ROW3_HI),
            4: (HOS_ROW4_WORDS, HOS_ROW4_WORDS),
            5: (HOS_ROW5_LO, HOS_ROW5_HI),
            7: (None, HOS_ROW7_HI),
        }),
    }

    hos_kit = {
        "kit": "hos_timber_a",
        "inventory_id": "HOS4",
        "verdict": "routed",
        "profile": "hos_timber_a",
        "stream_bank": "0x45",
        "sync_style": "0x87",
        "rooms": [f"{r:03X}" for r in HOS_ROOMS],
        "base_blockset": "0x03",
        "base_palette": "0x16",
        "private_row": None,
        "sheets": sheets_spec,
        "sync_streams": [
            {"remap_from": "0x00", "symbol": "WallSel_KitRemap_hos_timber_a_slot0"},
            {"remap_from": "0x0A", "symbol": "WallSel_KitRemap_hos_timber_a_slot0"},
            {"remap_from": "0x10", "symbol": "WallSel_KitRemap_hos_timber_a_slot2"},
            {"remap_from": "0x15", "symbol": "WallSel_KitRemap_hos_timber_a_slot2"},
        ],
        "char_map": {},
        "in_place": in_place,
        "tile_types": tile_types,
        "palette": None,
        "expanded_palette": expanded_pal,
        "door_frames": door_frames,
        "note": (
            "Wing 1 Hall of Secrets MC 4-tile kit (sync $87, Bank $45 Slot 0/1/2). "
            "Replaces legacy 3-tile $0CAC/$0CAD walls with minish_dungeon_03 4-tile walls, corners, "
            "seamless diagonals, timber trims, warm 0x138/0x139 windows, full unclipped DFR1 doors, "
            "and monotonic Row 2/4/5 LO/HI timber palettes (fixing green furniture in 040/041/042)."
        ),
    }
    (imc.KITS_DIR / "hos_timber_a.kit.json").write_text(json.dumps(hos_kit, indent=1) + "\n", encoding="utf-8")

    # Root Nexus 0x020 ($9C): shares Slot 1 ($01) walls via sync_streams = 0 B ROM!
    nexus_kit = {
        "kit": "hos_nexus_020",
        "inventory_id": "HOSN",
        "verdict": "routed",
        "profile": "hos_nexus_020",
        "stream_bank": "0x45",
        "sync_style": "0x9C",
        "rooms": [f"{r:03X}" for r in NEXUS_ROOMS],
        "base_blockset": "0x02",
        "base_palette": "0x16",
        "private_row": None,
        "sheets": [],
        "sync_streams": [
            {"remap_from": "0x00", "symbol": "WallSel_KitRemap_hos_timber_a_slot0"},
            {"remap_from": "0x61", "symbol": "WallSel_KitRemap_hos_timber_a_slot0"},
            {"remap_from": "0x01", "symbol": "WallSel_KitRemap_hos_timber_a_slot1"},
            {"remap_from": "0x10", "symbol": "WallSel_KitRemap_hos_timber_a_slot2"},
            {"remap_from": "0x13", "symbol": "WallSel_KitRemap_hos_timber_a_slot2"},
        ],
        "char_map": {},
        "in_place": sorted({f"{c:03X}" for c in atlas.allocated[1]}),
        "tile_types": {f"{c:03X}": "0x01" for c in atlas.allocated[1]},
        "palette": None,
        "expanded_palette": expanded_pal,
        "door_frames": door_frames,
        "note": (
            "Wing 1 Root Nexus 0x020 MC 4-tile kit (sync $9C, 0 B streams): shares hos_timber_a "
            "Slot 1 ($01) 4-tile walls & harmonized Maku Heartwood expanded_palette."
        ),
    }
    (imc.KITS_DIR / "hos_nexus_020.kit.json").write_text(json.dumps(nexus_kit, indent=1) + "\n", encoding="utf-8")

    # Write .words.json for both profiles
    for pname in ("hos_timber_a", "hos_nexus_020"):
        imc.write_words_json(pname, wall_classes, f"Wing 1 MC 4-tile wall words ({pname}).", rom)

    # Export Yaze-editable pack under Data/graphics/editable/mc_kits/hos_timber_a/
    imc.pack_yaze_editable_mc_kit(
        "hos_timber_a",
        "Wing 1 Hall of Secrets — MC 4-Tile Timber Walls, Doors & Windows (3p 3BPP)",
        [
            (0, "primary", "Slot 0 ($61) — MC Doors, Locks & Shutters ($000-$03F)", atlas.slots_tiles[0]),
            (1, "primary", "Slot 1 ($01) — MC 4-Tile Walls, Corners, Diagonals & Trims ($040-$07F)", atlas.slots_tiles[1]),
            (2, "windows", "Slot 2 ($13) — MC Sunlit Wood Windows ($080-$0BF)", atlas.slots_tiles[2]),
        ],
        HOS_ROW2_WORDS,
        {"bronze_key": HOS_ROW3_HI, "windows": HOS_ROW5_LO},
        "HoS Warm Sacred Timber Row 2 (3BPP 0..7 walls/doors) + Row 3 Bronze + Row 5 Timber Furniture",
        "Scripts/Generate/build_hos_nexus_mc_kits.py",
    )

    lz2_total = sum((imc.KITS_DIR / f"hos_timber_a.slot{sl}.lz2").stat().st_size for sl in (0, 1, 2))
    print(f"[W1] hos_timber_a Bank $45 stream bytes: {lz2_total} B (3 sheets)")
    return {"hos_lz2_bytes": lz2_total}


if __name__ == "__main__":
    build_wing1()
