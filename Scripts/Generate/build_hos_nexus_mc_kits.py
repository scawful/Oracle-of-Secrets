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
HOS_ROW2_WORDS = [0x0843, 0x0C87, 0x110C, 0x1591, 0x1E36, 0x2AFC, 0x577F]
HOS_ROW3_LO_METALLIC = [0x18C6, 0x2D6B, 0x5294, 0x77BD, 0x252F, 0x1AD5, 0x29F5]
HOS_ROW3_HI = [0x0C43, 0x1486, 0x1928, 0x21E9, 0x2E6C, 0x3F11, 0x5777]
HOS_ROW4_WORDS = [0x0843, 0x10A6, 0x1509, 0x196C, 0x2610, 0x32B5, 0x4F39]
# Keep Row 2 LO untouched for 0x012 teal runner; put warm oak timber in Row 5 LO/HI for Wing 1 Slot-0 doors & Slot-2 windows.
HOS_ROW5_LO = list(HOS_ROW2_WORDS)
HOS_ROW5_HI = [0x0843, 0x0C87, 0x110C, 0x1591, 0x1E36, 0x2AFC, 0x475E]
HOS_ROW7_HI = [0x0C42, 0x1505, 0x1D88, 0x2A0C, 0x3A91, 0x4F16, 0x677B]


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
    n_2x4 = imc.crop_patch_grid(md03, 256, 0, 2, 4, ramp_wall)
    s_2x4 = imc.crop_patch_grid(md03, 256, 0, 2, 4, ramp_wall, vflip=True)
    w_4x2 = imc.crop_patch_grid(md03, 224, 0, 4, 2, ramp_wall)
    e_4x2 = imc.crop_patch_grid(md03, 224, 0, 4, 2, ramp_wall, hflip=True)
    nw_out = imc.crop_patch_grid(md03, 192, 64, 4, 4, ramp_wall)
    sw_out = imc.crop_patch_grid(md03, 192, 64, 4, 4, ramp_wall, vflip=True)
    nw_in = imc.crop_patch_grid(md03, 224, 160, 4, 4, ramp_wall)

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
        diag_pal=2,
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
    # Use matching md03 Key N/S/W/E arches as unified door frames for Passage/Key/Shutter
    # so jamb tiles 100% deduplicate across types and match the 4-tile stone wall relief.
    key_n_raw = imc.crop_patch_grid(md03, 336, 128, 6, 4, ramp_wall)
    key_s_raw = imc.crop_patch_grid(md03, 432, 128, 6, 4, ramp_wall)
    key_w_raw = imc.crop_patch_grid(md03, 448, 80, 4, 6, ramp_wall)
    key_e_raw = imc.crop_patch_grid(md03, 400, 80, 4, 6, ramp_wall)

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

    w_cr_n = atlas.alloc_grid(cr_n, 5, door_slots)
    w_cr_s = [[imc.flip_door_word(w, fv=True) for w in row] for row in reversed(w_cr_n)]
    w_cr_w = atlas.alloc_grid(cr_w, 5, door_slots)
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
    stair_up_n, stair_down_n = imc.make_stair_door_grids(w_pass_n, wall_classes["001"])
    grand_exit_s = imc.make_grandexit_s_from_passage_s(w_pass_s)
    door_frames = imc.write_door_frames_bundle(
        "hos_timber_a",
        "Hos",
        "87",
        "$45B700",
        "$45BFFF",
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
