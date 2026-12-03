#!/usr/bin/env python3
"""Build Wing 3 MC 4-tile kits: Light World Houses ($A0), Ranch ($A1), Fortune/Smith ($A2)."""
from __future__ import annotations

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

HOUSES_A0_ROOMS = [
    0x0AB, 0x0E9, 0x0F2, 0x0F3, 0x103, 0x104, 0x106, 0x109,
    0x10F, 0x118, 0x119, 0x11A, 0x11D, 0x11F, 0x128, 0x14F,
]
RANCH_A1_ROOMS = [0x101, 0x108]
FORTUNE_A2_ROOMS = [0x111, 0x121]
ALL_W3_ROOMS = HOUSES_A0_ROOMS + RANCH_A1_ROOMS + FORTUNE_A2_ROOMS

# Harmonized Wing 3 Palettes (R5/R6): fixes Row 4 LO neon blue (#4131CD/#7B6AFF) & cyan spikes!
W3_SPECS = {
    "lw_houses_timber": {
        "sync_style": "0xA0",
        "bs": "0x03",
        "pal": "0x04",
        "copy_offset": "0x0168",
        "row2": [0x0843, 0x1087, 0x190B, 0x256F, 0x3614, 0x4ED9, 0x6FBE],  # warm honey-cedar timber
        "row3_hi": [0x0843, 0x1486, 0x1D0A, 0x298E, 0x3A33, 0x4ED8, 0x677D],  # warm bronze/oak shutters & keys
        "row4_lo": [0x14A7, 0x214F, 0x21B3, 0x3258, 0x46BC, 0x5B5E, 0x73FF],  # warm oak furniture preserved + amber-cream replacing #4131CD neon blue!
        "row4_hi": [0x0843, 0x14A6, 0x210A, 0x2D6E, 0x3612, 0x4296, 0x5F3A],
        "row5_lo": None,  # keep pal $04 warm golden-pine tables/chairs/beds intact!
        "rooms": HOUSES_A0_ROOMS,
        "note": "Wing 3 Light World Houses & Link's House ($A0, 16 rooms incl. 11F/128/14F, Bank $66): minish_inside_04 4-tile timber + DFR1 doors + fixed Row 4 LO.",
    },
    "lw_ranch_timber": {
        "sync_style": "0xA1",
        "bs": "0x03",
        "pal": "0x14",
        "copy_offset": "0x0708",
        "row2": [0x0C43, 0x14A7, 0x1D2C, 0x29B0, 0x3A55, 0x4EF9, 0x6FBE],  # warm golden barn oak
        "row3_hi": [0x0C43, 0x18A6, 0x252B, 0x35B0, 0x4654, 0x56F9, 0x6F9E],
        "row4_lo": [0x0C43, 0x14A7, 0x1D2B, 0x29B0, 0x3A54, 0x4AD8, 0x635B],
        "row5_lo": None,
        "rooms": RANCH_A1_ROOMS,
        "note": "Wing 3 Ranch Interiors ($A1, rooms 101/108): sync_streams sharing $A0 Slots 1/2/3 (0 B ROM) + golden barn palette.",
    },
    "lw_fortune_smith_timber": {
        "sync_style": "0xA2",
        "bs": "0x11",
        "pal": "0x1E",
        "copy_offset": "0x0A8C",
        "row2": [0x0843, 0x14A6, 0x210B, 0x2D90, 0x3E55, 0x52FA, 0x6F9E],  # harmonized mahogany-slate walls
        "row3_hi": [0x0843, 0x1486, 0x1D0A, 0x298E, 0x3A33, 0x4ED8, 0x677D],
        "row4_lo": [0x1084, 0x24EA, 0x252F, 0x39D3, 0x4E57, 0x5EDE, 0x739E],  # warm mahogany preserved + parchment replacing electric blue #2929CD/#6262FF
        "row4_hi": [0x0C43, 0x18A7, 0x252B, 0x31AF, 0x3E33, 0x4EB7, 0x677C],
        "row5_hi": [0x0C43, 0x18A6, 0x252A, 0x35CE, 0x4673, 0x5B18, 0x739E],  # removes blinding cyan #00DEFF
        "rooms": FORTUNE_A2_ROOMS,
        "note": "Wing 3 Fortune & Smithy Interiors ($A2, rooms 111/121): sync_streams sharing $A0 Slots 1/2/3 (0 B ROM) + tamed mahogany/forge palette.",
    },
}


def _blank_tile() -> list[list[int]]:
    return [[0] * 8 for _ in range(8)]


def _synthesize_inner_nw(
    n_2x4: list[list[list[list[int]]]],
    w_4x2: list[list[list[list[int]]]],
    nw_out: list[list[list[list[int]]]],
) -> list[list[list[list[int]]]]:
    """Build seamless 4x4 NW_inner from straight N/W walls + miter diagonal of NW_outer."""
    grid: list[list[list[list[int]]]] = [[None] * 4 for _ in range(4)]  # type: ignore[list-item]
    for r in range(4):
        for c in range(4):
            if r == c:
                # Diagonal miter joins N[r] (above-right) and W[c] (below-left) along x == y
                nt = n_2x4[r][c % 2]
                wt = w_4x2[r % 2][c]
                t = [[nt[y][x] if x >= y else wt[y][x] for x in range(8)] for y in range(8)]
                grid[r][c] = t
            elif r < c:
                grid[r][c] = [list(row) for row in n_2x4[r][c % 2]]
            else:
                grid[r][c] = [list(row) for row in w_4x2[r % 2][c]]
    return grid


def _clear_throat_tiles(grid: list[list[list[list[int]]]], coords: list[tuple[int, int]]) -> list[list[list[list[int]]]]:
    out = [[list(row) for row in r] for r in grid]
    for r, c in coords:
        out[r][c] = _blank_tile()
    return out


def finish_open_passages(
    atlas: imc.TileAtlas,
    donor: Image.Image,
    ramp: list[tuple[int, int, int]],
    passages: dict[str, list[list[str]]],
) -> None:
    """Paint the donor's shadow and sill over the four room-sampling cells."""
    # Slot 1 is common to all four house styles. Pin these three donor glyphs
    # after the original art allocation so the saved Yaze sheets stay stable.
    north = imc.crop_patch_grid(donor, 256, 144, 2, 2, ramp)
    west = imc.crop_patch_grid(donor, 208, 208, 2, 2, ramp)
    glyphs = {}
    for char, tile in [(0x072, north[0][0]), (0x073, north[1][0]), (0x074, west[0][1])]:
        if char in atlas.allocated[1]:
            raise ValueError(f"House threshold overlaps allocated tile ${char:03X}")
        key, canonical, _, _ = imc.canonical_hv_tile(tile)
        atlas.put_fixed_char(char, canonical)
        glyphs[key] = char

    # South reflects north vertically. East reflects west horizontally.
    # Only fill floor-sample cells. Locks, shutters and stairs retain their
    # own inserts, and unrelated furnishings keep their original tile words.
    for face, cells, grid in [
        ("N", (2, 2), north),
        ("S", (0, 2), imc.crop_patch_grid(donor, 256, 144, 2, 2, ramp, vflip=True)),
        ("W", (2, 2), west),
        ("E", (2, 0), imc.crop_patch_grid(donor, 208, 208, 2, 2, ramp, hflip=True)),
    ]:
        row, col = cells
        for dy, tiles in enumerate(grid):
            for dx, tile in enumerate(tiles):
                key, _, hf, vf = imc.canonical_hv_tile(tile)
                if passages[face][row + dy][col + dx] != "$FFFF":
                    raise ValueError(f"Unexpected {face} house threshold position")
                passages[face][row + dy][col + dx] = mck.make_word(glyphs[key], 2, hf, vf)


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


def build_wing3() -> dict[str, object]:
    """Build Wing 3 Light World Houses/Ranch/Fortune MC 4-tile kits."""
    rom = imc.resolve_base_rom()
    mi04 = Image.open(imc.resolve_donor("minish_inside_04.png"))
    mi01 = Image.open(imc.resolve_donor("minish_inside_01.png"))
    mc01 = Image.open(imc.resolve_donor("minish_castle_01.png"))

    spec_a0 = W3_SPECS["lw_houses_timber"]
    ramp_wall = swk.ramp_rgb_from_words(spec_a0["row2"])  # type: ignore[arg-type]
    ramp_key = swk.ramp_rgb_from_words(spec_a0["row3_hi"])  # type: ignore[arg-type]

    # Common safe slots [1, 2] = [$01, $13] across all 20 Wing 3 rooms (41+36=77 of 100 free -> 2 sheets only!)
    pools = imc.compute_safe_free_pool(
        ALL_W3_ROOMS,
        [1, 2],
        extra_reserve={0x072, 0x073, 0x074, 0x09D, 0x0B8, 0x0B9},
        rom=rom,
    )
    print(f"[W3] Common intersection safe cells: S1={len(pools[1])}, S2={len(pools[2])}")

    atlas = imc.TileAtlas(rom, {1: 0x01, 2: 0x13}, pools)

    # ---- 1. Crisp 4-tile Timber Walls, Corners, Diagonals & Trims (Slot 1 -> Slot 3) ----
    n_2x4 = imc.crop_patch_grid(mi04, 256, 192, 2, 4, ramp_wall)
    s_2x4 = imc.crop_patch_grid(mi04, 256, 192, 2, 4, ramp_wall, vflip=True)
    w_4x2 = imc.crop_patch_grid(mi04, 352, 32, 4, 2, ramp_wall)
    e_4x2 = imc.crop_patch_grid(mi04, 352, 32, 4, 2, ramp_wall, hflip=True)
    nw_out = imc.crop_patch_grid(mi04, 192, 32, 4, 4, ramp_wall)
    sw_out = imc.crop_patch_grid(mi04, 192, 32, 4, 4, ramp_wall, vflip=True)
    nw_in = _synthesize_inner_nw(n_2x4, w_4x2, nw_out)

    # Warm sunlit floor shadow tile for diagonals (dark oak edge matching indoor floors)
    diag_floor = [[2 if x + y <= 4 else 1 for x in range(8)] for y in range(8)]

    wall_classes = imc.build_4tile_wall_classes(
        atlas,
        slot_order=[1, 2],
        pal=2,
        north_2x4=n_2x4,
        south_2x4=s_2x4,
        west_4x2=w_4x2,
        east_4x2=e_4x2,
        nw_outer_4x4=nw_out,
        sw_outer_4x4=sw_out,
        nw_inner_4x4=nw_in,
        diag_pal=2,
        diag_floor_tile=diag_floor,
        include_timber_trims=True,
    )

    # ---- 2. Warm Sunlit MC Window Upgrade ($09D/$0B8/$0B9 in Slot 2 $13) for 0x138/0x139 ----
    win_2x2 = imc.crop_patch_grid(mi01, 224, 0, 2, 2, ramp_wall)
    atlas.put_fixed_char(0x09D, win_2x2[0][0])
    atlas.put_fixed_char(0x0B8, win_2x2[1][0])
    atlas.put_fixed_char(0x0B9, win_2x2[1][1])

    # ---- 3. Full House DFR1 Doors in Slot 2 ($13) + overflow to Slot 1 ($01) ----
    door_slots = [2, 1]
    pass_n_raw = imc.crop_patch_grid(mi04, 240, 128, 6, 4, ramp_wall)
    pass_n_grid = _clear_throat_tiles(pass_n_raw, [(2, 2), (2, 3), (3, 2), (3, 3)])
    pass_s_raw = imc.crop_patch_grid(mi04, 240, 128, 6, 4, ramp_wall, vflip=True)
    pass_s_grid = _clear_throat_tiles(pass_s_raw, [(0, 2), (0, 3), (1, 2), (1, 3)])

    # West timber side door = mi04 [192,192,32,48] (rail column included; the MC door pair is
    # centred on x=224, so [216,..] was one column off). East = hflip(West); MC's own [224,..] half matches.
    pass_w_grid = imc.crop_patch_grid(mi04, 192, 192, 4, 6, ramp_wall)
    pass_w_grid = _clear_throat_tiles(pass_w_grid, [(2, 2), (2, 3), (3, 2), (3, 3)])

    def hflip_stamp(words: list[list[str]]) -> list[list[str]]:
        return [[w if w == "$FFFF" else mck.flip_word(w, fh=True) for w in reversed(row)] for row in words]

    w_pass_n = atlas.alloc_grid(pass_n_grid, 2, door_slots, transparent_word="$FFFF")
    w_pass_s = atlas.alloc_grid(pass_s_grid, 2, door_slots, transparent_word="$FFFF")
    w_pass_w = atlas.alloc_grid(pass_w_grid, 2, door_slots, transparent_word="$FFFF")
    w_pass_e = hflip_stamp(w_pass_w)

    # mc01 Key & Shutter inserts (fixing magenta edge transparency & [448,160] W / [448,208] E orientation!)
    mc_magenta = {(255, 0, 255), (248, 0, 248)}
    key_n_full = imc.crop_patch_grid(mc01, 320, 128, 6, 4, ramp_wall, transparent_colors=mc_magenta)
    key_w_full = imc.crop_patch_grid(mc01, 448, 160, 4, 6, ramp_wall, transparent_colors=mc_magenta)
    key_e_full = imc.crop_patch_grid(mc01, 448, 208, 4, 6, ramp_wall, transparent_colors=mc_magenta)

    key_n_badge = imc.crop_patch_grid(mc01, 336, 144, 2, 2, ramp_key, transparent_colors=mc_magenta)
    key_w_badge = imc.crop_patch_grid(mc01, 464, 176, 2, 2, ramp_key, transparent_colors=mc_magenta)
    key_e_badge = imc.crop_patch_grid(mc01, 448, 224, 2, 2, ramp_key, transparent_colors=mc_magenta)
    shut_badge = imc.crop_patch_grid(mc01, 384, 144, 2, 2, ramp_key, transparent_colors=mc_magenta)

    def patch_2x2(
        base_words: list[list[str]],
        cells: list[tuple[int, int]],
        badge_grid: list[list[list[list[int]]]],
        pal: int,
    ) -> list[list[str]]:
        wg = [list(r) for r in base_words]
        bw = atlas.alloc_grid(badge_grid, pal, door_slots, transparent_word="$FFFF")
        for i, (r, c) in enumerate(cells):
            wg[r][c] = bw[i // 2][i % 2]
        return wg

    n_cells = [(2, 2), (2, 3), (3, 2), (3, 3)]
    s_cells = [(0, 2), (0, 3), (1, 2), (1, 3)]
    w_cells = [(2, 2), (2, 3), (3, 2), (3, 3)]
    e_cells = [(2, 0), (2, 1), (3, 0), (3, 1)]

    # Use crisp timber Passage frames + genuine mc01 W/E/N badges (S keeps keyhole upright!)
    w_key_n = patch_2x2(w_pass_n, n_cells, key_n_badge, 3)
    w_key_s = patch_2x2(w_pass_s, s_cells, key_n_badge, 3)
    w_key_w = patch_2x2(w_pass_w, w_cells, key_w_badge, 3)
    w_key_e = hflip_stamp(w_key_w)

    # Barred double-panel wooden door for Shutter & Sealed (`108` S tp=$2E, `11D` N tp=$2E)
    shut_v = [[imc.flip_tile8(shut_badge[c][r], False, False) for c in range(2)] for r in range(2)]
    w_shut_n = patch_2x2(w_pass_n, n_cells, shut_badge, 3)
    w_shut_s = patch_2x2(w_pass_s, s_cells, shut_badge, 3)
    w_shut_w = patch_2x2(w_pass_w, w_cells, shut_v, 3)
    w_shut_e = hflip_stamp(w_shut_w)

    # Bombable Cracked Timber (`103` West tp=$28): shares exact `001`/`061` wall words outside center 2x2!
    n_col = wall_classes["001"]
    w_row = wall_classes["061"]
    n_wall_w = [[n_col[(c % 2) * 4 + r] for c in range(6)] for r in range(4)]
    w_wall_w = [[w_row[(r % 2) * 4 + c] for c in range(4)] for r in range(6)]
    cr_n_2x2 = [row[2:4] for row in _overlay_cracks([[n_2x4[r][c % 2] for c in range(6)] for r in range(4)], n_cells, True)[2:4]]
    cr_w_2x2 = [row[2:4] for row in _overlay_cracks([[w_4x2[r % 2][c] for c in range(4)] for r in range(6)], w_cells, False)[2:4]]
    w_cr_n = patch_2x2(n_wall_w, n_cells, cr_n_2x2, 2)
    w_cr_s = [[mck.flip_word(w, fv=True) for w in row] for row in reversed(w_cr_n)]
    w_cr_w = patch_2x2(w_wall_w, w_cells, cr_w_2x2, 2)
    w_cr_e = [[mck.flip_word(w, fh=True) for w in reversed(row)] for row in w_cr_w]

    # Touch-check unused key_n_full/key_w_full/key_e_full were only checked for magenta consistency; keep stamps clean!
    _ = (key_n_full, key_w_full, key_e_full, key_e_badge, e_cells)

    finish_open_passages(atlas, mi04, ramp_wall, {
        "N": w_pass_n, "S": w_pass_s, "W": w_pass_w, "E": w_pass_e,
    })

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
        "Sealed_N": w_shut_n,
        "Sealed_S": w_shut_s,
        "Sealed_W": w_shut_w,
        "Sealed_E": w_shut_e,
        "Blasted_N": w_pass_n,
        "Blasted_S": w_pass_s,
        "Blasted_W": w_pass_w,
        "Blasted_E": w_pass_e,
    }
    stair_up, stair_dn = imc.make_stair_door_grids(w_pass_n, wall_classes["001"])
    grand_s = imc.make_grandexit_s_from_passage_s(w_pass_s)
    # The first two rows of a fancy exit extend onto the approach floor.
    # Keep the six central approach cells at the room's floor phase, with
    # one sill at the wall between the existing side rails.
    for approach in grand_s[:2]:
        approach[2:-2] = ["$FFFF"] * 6
    house_door_frames = imc.write_door_frames_bundle(
        "lw_houses_timber",
        "LwHouse",
        "A0",
        "$66AE00",
        "$66B500",
        stamps,
        grand_exit_s=grand_s,
        stair_up_n=stair_up,
        stair_down_n=stair_dn,
    )

    print(
        f"[W3] Slot usage: S1={len(atlas.allocated[1])}/{len(pools[1])}, "
        f"S2={len(atlas.allocated[2])}/{len(pools[2])}"
    )

    sheets_a0 = imc.write_kit_sheets("lw_houses_timber", atlas)
    lz2_a0 = sum((imc.KITS_DIR / f"lw_houses_timber.slot{sl}.lz2").stat().st_size for sl in (1, 2))
    print(f"[W3] lw_houses_timber Bank $66 stream bytes: {lz2_a0} B (2 sheets)")
    assert lz2_a0 <= 0x2000, f"Bank $66 stream space tight: {lz2_a0} B"

    in_place_w3 = sorted({f"{c:03X}" for sl in (1, 2) for c in atlas.allocated[sl]})
    # Walls/corners/diags solid ($01), windows $09D/$0B8/$0B9 walkable/preserve.
    # $049/$04A are floor ($00), as in d6_goron_timber: they draw the 4th
    # (room-facing) row of the 4-tile walls, one row into the vanilla floor.
    # A south door's attributes only cover the 3 native rows below it, so a
    # solid 4th row blocks every south exit (Link's House $104 could not be
    # left). Their default type is $01, so they need an explicit $00.
    tile_types_w3 = atlas.build_tile_types(wall_slots=[1, 2])
    for ch in ("072", "073", "074", "09D", "0B8", "0B9"):
        tile_types_w3.pop(ch, None)
    tile_types_w3.update({"049": "0x00", "04A": "0x00"})

    for kit_id, spec in W3_SPECS.items():
        splices_map: dict[int, tuple[list[int] | None, list[int] | None]] = {
            2: (spec["row2"], spec["row2"]),  # type: ignore[dict-item]
            3: (None, spec["row3_hi"]),  # type: ignore[dict-item]
        }
        if spec.get("row4_lo") or spec.get("row4_hi"):
            splices_map[4] = (spec.get("row4_lo"), spec.get("row4_hi"))  # type: ignore[assignment]
        if spec.get("row5_lo") or spec.get("row5_hi"):
            splices_map[5] = (spec.get("row5_lo"), spec.get("row5_hi"))  # type: ignore[assignment]

        is_root = kit_id == "lw_houses_timber"
        kdoc: dict[str, object] = {
            "kit": kit_id,
            "inventory_id": f"W3_{spec['sync_style']}",
            "verdict": "routed",
            "profile": kit_id,
            "stream_bank": "0x66",
            "sync_style": spec["sync_style"],
            "rooms": [f"{r:03X}" for r in spec["rooms"]],  # type: ignore[attr-defined]
            "base_blockset": spec["bs"],
            "base_palette": spec["pal"],
            "private_row": None,
            "sheets": sheets_a0 if is_root else [],
            "char_map": {},
            "in_place": in_place_w3,
            "tile_types": tile_types_w3,
            "palette": None,
            "expanded_palette": {
                "copy_of": spec["pal"],
                "copy_offset": spec["copy_offset"],
                "splices": imc.make_expanded_palette_splices(splices_map),
            },
            "door_frames": house_door_frames,
            "note": spec["note"],
        }
        if not is_root:
            kdoc["sync_streams"] = [
                {"remap_from": "0x01", "symbol": "WallSel_KitRemap_lw_houses_timber_slot1"},
                {"remap_from": "0x13", "symbol": "WallSel_KitRemap_lw_houses_timber_slot2"},
            ]
        (imc.KITS_DIR / f"{kit_id}.kit.json").write_text(json.dumps(kdoc, indent=1) + "\n", encoding="utf-8")
        imc.write_words_json(kit_id, wall_classes, f"Wing 3 MC 4-tile words ({kit_id}).", rom)

    imc.pack_yaze_editable_mc_kit(
        "lw_houses_timber",
        "Wing 3 Light World Houses, Ranch & Shops — MC 4-Tile Timber Walls, Doors & Windows (2p 3BPP)",
        [
            (1, "primary", "Slot 1 ($01) — MC 4-Tile Timber Walls, Corners & Diagonals ($040-$07F)", atlas.slots_tiles[1]),
            (2, "windows", "Slot 2 ($13) — MC Doors, Locks, Shutters & Sunlit Windows ($080-$0BF)", atlas.slots_tiles[2]),
        ],
        spec_a0["row2"],  # type: ignore[arg-type]
        {"windows": [0x14E9, 0x21B1, 0x3657, 0x3A9A, 0x77BD, 0x56D9, 0x4A77], "bronze": spec_a0["row3_hi"]},  # type: ignore[dict-item]
        "Light World Houses Row 2 Warm Cedar (3BPP 0..7) + Row 3 Bronze + Row 5 Pine",
        "Scripts/Generate/build_lw_houses_mc_kits.py",
    )
    return {"houses_lz2_bytes": lz2_a0}


if __name__ == "__main__":
    build_wing3()
