#!/usr/bin/env python3
"""Build Wing 4 MC 4-tile kits: Zora/Jabu ($A3), Goron Storage ($A4), Triforce Sanctuary ($A5)."""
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

ZORA_JABU_ROOMS = [0x105, 0x130, 0x131, 0x132, 0x133, 0x134]
GORON_STORAGE_ROOMS = [0x10D]
TRIFORCE_ROOMS = [0x000, 0x010]

# Zora / Jabu Pal 0x0A: monotonic sea-teal stone walls (Row 2 LO == HI), bronze doors (Row 3 HI),
# preserving Row 7 LO water & Row 6 LO chests!
ZORA_ROW2 = [0x0842, 0x10A4, 0x1927, 0x25EB, 0x368E, 0x4F33, 0x6FDB]
ZORA_ROW3_HI = [0x0C62, 0x18E5, 0x2569, 0x360D, 0x46B1, 0x5B56, 0x73DC]
ZORA_ROW4_LO = [0x0842, 0x1084, 0x1907, 0x258B, 0x322F, 0x46B3, 0x5F58]

# Triforce Sanctuary Pal 0x20: royal cream-gold Minish Castle stone (preserves Row 7 royal carpet/emblem!)
TRI_ROW2 = [0x0C43, 0x18E7, 0x296B, 0x3DF0, 0x5295, 0x673A, 0x7BDF]
TRI_ROW3_HI = [0x0842, 0x14A5, 0x2549, 0x35EE, 0x4A93, 0x5F38, 0x77DE]


def _fancy_exit_chars(rom: bytes) -> frozenset[int]:
    """Chars of the native south fancy dungeon exit (obj2656, 10x8, door types $0A/$0C)."""
    first, count = 0x00C1A8, 80
    pc = imc._snes_pc(first)
    return frozenset(int.from_bytes(rom[pc + 2 * k:pc + 2 * k + 2], "little") & 0x3FF for k in range(count))


def _drop_grand_exit(kit_id: str, prefix: str, door_frames: dict[str, str]) -> None:
    """Restore the native fancy exit: no DFR1 Grandexit_S label, JSON entry or table pointer."""
    label = f"{prefix}Art_Grandexit_S"
    mc_dir = imc.MC_KITS_DIR / kit_id
    asm_path = mc_dir / f"{kit_id}_door_patterns.asm"
    lines = asm_path.read_text(encoding="utf-8").splitlines()
    assert f"{label}:" in lines and lines[lines.index(f"{label}:") + 1].endswith(":"), f"{label} not empty"
    asm_path.write_text("\n".join(ln for ln in lines if ln != f"{label}:") + "\n", encoding="utf-8")
    json_path = mc_dir / f"{kit_id}_door_frames.json"
    doc = json.loads(json_path.read_text(encoding="utf-8"))
    doc.pop("south_fancy_exit", None)
    json_path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    door_frames["grand_exit_s"] = None


def _blank_tile() -> list[list[int]]:
    return [[0] * 8 for _ in range(8)]


def _clear_throat(grid: list[list[list[list[int]]]], coords: list[tuple[int, int]]) -> list[list[list[list[int]]]]:
    out = [[list(row) for row in r] for r in grid]
    for r, c in coords:
        out[r][c] = imc.solid_void_tile()
    return out


def _fill_zero_as_void(grid: list[list[list[list[int]]]]) -> list[list[list[list[int]]]]:
    """Map index-0 mask pixels inside opaque door frames/portals to index-1 dark shadow."""
    return [[[ [1 if px == 0 else px for px in row] for row in t ] for t in row_list] for row_list in grid]


def _synthesize_inner_nw(n_2x4: list[list[list[list[int]]]], w_4x2: list[list[list[list[int]]]]) -> list[list[list[list[int]]]]:
    grid: list[list[list[list[int]]]] = [[None] * 4 for _ in range(4)]  # type: ignore[list-item]
    for r in range(4):
        for c in range(4):
            if r == c:
                nt, wt = n_2x4[r][c % 2], w_4x2[r % 2][c]
                grid[r][c] = [[wt[y][x] if x >= y else nt[y][x] for x in range(8)] for y in range(8)]
            elif r < c:
                grid[r][c] = [list(row) for row in w_4x2[r % 2][c]]
            else:
                grid[r][c] = [list(row) for row in n_2x4[r][c % 2]]
    return grid


def build_zora_jabu(rom: bytes, md03: Image.Image, md04: Image.Image) -> tuple[dict[str, object], int]:
    """Build $A3 zora_jabu_chambers (105, 130..134, bs=$01, pal=$0A) in Bank $65 slice 1."""
    pools = imc.compute_safe_free_pool(
        ZORA_JABU_ROOMS,
        [2, 3],
        extra_reserve={0x0C8, 0x0C9, 0x0D8, 0x0D9, 0x069, 0x0E1, 0x0E3},
        rom=rom,
    )
    atlas = imc.TileAtlas(rom, {2: 0x15, 3: 0x08}, pools)
    r_wall = swk.ramp_rgb_from_words(ZORA_ROW2)
    r_key = swk.ramp_rgb_from_words(ZORA_ROW3_HI)

    # 4-tile water-temple stone walls in Slot 2 ($15)
    n_2x4 = imc.crop_patch_grid(md03, 256, 0, 2, 4, r_wall)
    s_2x4 = imc.crop_patch_grid(md03, 256, 0, 2, 4, r_wall, vflip=True)
    w_4x2 = imc.crop_patch_grid(md03, 224, 0, 4, 2, r_wall)
    e_4x2 = imc.crop_patch_grid(md03, 224, 0, 4, 2, r_wall, hflip=True)
    nw_out = imc.crop_patch_grid(md03, 192, 64, 4, 4, r_wall)
    sw_out = imc.crop_patch_grid(md03, 192, 64, 4, 4, r_wall, vflip=True)
    nw_in = imc.crop_patch_grid(md03, 224, 160, 4, 4, r_wall)

    wall_classes = imc.build_4tile_wall_classes(
        atlas,
        slot_order=[2, 3],
        pal=2,
        north_2x4=n_2x4,
        south_2x4=s_2x4,
        west_4x2=w_4x2,
        east_4x2=e_4x2,
        nw_outer_4x4=nw_out,
        sw_outer_4x4=sw_out,
        nw_inner_4x4=nw_in,
        diag_pal=2,
        include_timber_trims=False,
    )

    # 0x130 South Cave Exit (tp=$0E, CaveMouth_26F6) keeps master's native mouth art:
    # $0C8/$0C9/$0D8/$0D9 stay reserved (extra_reserve above) and untouched.

    # Doors in Slot 3 ($08) from minish_dungeon_03 matching Zora/Jabu temple stone walls (Passage, Key, Shutter)
    door_slots = [3, 2]
    key_n_raw = imc.crop_patch_grid(md03, 336, 128, 6, 4, r_wall)
    key_w_raw = imc.crop_patch_grid(md03, 448, 80, 4, 6, r_wall)
    pass_n_g = _clear_throat(key_n_raw, [(2, 2), (2, 3), (3, 2), (3, 3)])
    pass_w_g = _clear_throat(key_w_raw, [(2, 2), (2, 3), (3, 2), (3, 3)])

    w_pass_n = atlas.alloc_grid(pass_n_g, 2, door_slots)
    w_pass_s = [[imc.flip_door_word(w, fv=True) for w in row] for row in reversed(w_pass_n)]
    w_pass_w = atlas.alloc_grid(pass_w_g, 2, door_slots)
    w_pass_e = [[imc.flip_door_word(w, fh=True) for w in reversed(row)] for row in w_pass_w]

    def patch_center(base_w: list[list[str]], cells: list[tuple[int, int]], badge: list[list[list[list[int]]]]) -> list[list[str]]:
        wg = [list(r) for r in base_w]
        bw = atlas.alloc_grid(badge, 3, door_slots)
        for i, (r, c) in enumerate(cells):
            wg[r][c] = bw[i // 2][i % 2]
        return wg

    n_cells = [(2, 2), (2, 3), (3, 2), (3, 3)]
    s_cells = [(0, 2), (0, 3), (1, 2), (1, 3)]
    w_cells = [(2, 2), (2, 3), (3, 2), (3, 3)]
    e_cells = [(2, 0), (2, 1), (3, 0), (3, 1)]

    w_key_n = patch_center(w_pass_n, n_cells, imc.crop_patch_grid(md03, 352, 144, 2, 2, r_key))
    w_key_s = patch_center(w_pass_s, s_cells, imc.crop_patch_grid(md03, 448, 128, 2, 2, r_key))
    w_key_w = patch_center(w_pass_w, w_cells, imc.crop_patch_grid(md03, 464, 96, 2, 2, r_key))
    w_key_e = patch_center(w_pass_e, e_cells, imc.crop_patch_grid(md03, 400, 96, 2, 2, r_key))

    bars_h = imc.crop_patch_grid(md03, 304, 176, 2, 2, r_key)
    bars_v = imc.crop_patch_grid(md03.convert("RGB").crop((304, 176, 320, 192)).rotate(90), 0, 0, 2, 2, r_key)
    w_shut_n = patch_center(w_pass_n, n_cells, bars_h)
    w_shut_s = patch_center(w_pass_s, s_cells, bars_h)
    w_shut_w = patch_center(w_pass_w, w_cells, bars_v)
    w_shut_e = patch_center(w_pass_e, e_cells, bars_v)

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
        "Cracked_N": w_shut_n,
        "Cracked_S": w_shut_s,
        "Cracked_W": w_shut_w,
        "Cracked_E": w_shut_e,
        "Sealed_N": w_shut_n,
        "Sealed_S": w_shut_s,
        "Sealed_W": w_shut_w,
        "Sealed_E": w_shut_e,
        "Blasted_N": w_pass_n,
        "Blasted_S": w_pass_s,
        "Blasted_W": w_pass_w,
        "Blasted_E": w_pass_e,
    }
    stair_up, stair_dn = imc.make_stair_door_grids(w_pass_n, None)
    stair_dn[2][2] = stair_dn[2][3] = void_w
    grand_s = imc.make_grandexit_s_from_passage_s(w_pass_s)
    door_frames = imc.write_door_frames_bundle(
        "zora_jabu_chambers",
        "ZoraJabu",
        "A3",
        "$66B500",
        "$66BB00",
        stamps,
        grand_exit_s=grand_s,
        stair_up_n=stair_up,
        stair_down_n=stair_dn,
    )

    sheets = imc.write_kit_sheets("zora_jabu_chambers", atlas)
    lz2_bytes = sum((imc.KITS_DIR / f"zora_jabu_chambers.slot{sl}.lz2").stat().st_size for sl in (2, 3))
    print(f"[W4 $A3] Zora/Jabu slots: S2={len(atlas.allocated[2])}/{len(pools[2])}, S3={len(atlas.allocated[3])}/{len(pools[3])+4}, lz2={lz2_bytes} B")

    in_place = sorted({f"{c:03X}" for sl in (2, 3) for c in atlas.allocated[sl]})
    tt = atlas.build_tile_types(wall_slots=[2, 3])
    # DFR1 Passage_* open doorway throat char must remain walkable (0x00).
    tt["0CB"] = "0x00"
    kdoc = {
        "kit": "zora_jabu_chambers",
        "inventory_id": "ZORA_J",
        "verdict": "routed",
        "profile": "zora_jabu_chambers",
        "stream_bank": "0x65",
        "stream_slice": 1,
        "sync_style": "0xA3",
        "rooms": [f"{r:03X}" for r in ZORA_JABU_ROOMS],
        "base_blockset": "0x01",
        "base_palette": "0x0A",
        "private_row": None,
        "sheets": sheets,
        "char_map": {},
        "in_place": in_place,
        "tile_types": tt,
        "palette": None,
        "expanded_palette": {
            "copy_of": "0x0A",
            "copy_offset": "0x0384",
            "splices": imc.make_expanded_palette_splices({
                2: (ZORA_ROW2, ZORA_ROW2),
                3: (None, ZORA_ROW3_HI),
                4: (ZORA_ROW4_LO, None),
                5: (None, ZORA_ROW2),
            }),
        },
        "door_frames": door_frames,
        "note": "Wing 4 Zora Shrine + Jabu-Jabu Chambers ($A3, Bank $65 slice 1): 4-tile water-stone walls, DFR1 doors; 0x130 Cave Exit keeps native mouth art.",
    }
    (imc.KITS_DIR / "zora_jabu_chambers.kit.json").write_text(json.dumps(kdoc, indent=1) + "\n", encoding="utf-8")
    imc.write_words_json("zora_jabu_chambers", wall_classes, "Wing 4 Zora/Jabu MC 4-tile words.", rom)
    imc.pack_yaze_editable_mc_kit(
        "zora_jabu_chambers",
        "Wing 4 Zora Shrine & Jabu Chambers ($A3) — MC 4-Tile Water Stone & Doors (2p 3BPP)",
        [
            (2, "primary", "Slot 2 ($15) — Water-Temple 4-Tile Walls & Corners ($080-$0BF)", atlas.slots_tiles[2]),
            (3, "bronze", "Slot 3 ($08) — MC Doors & Shutters ($0C0-$0FF)", atlas.slots_tiles[3]),
        ],
        ZORA_ROW2,
        {"bronze": ZORA_ROW3_HI},
        "Zora/Jabu Row 2 Sea-Teal Stone + Row 3 Bronze Locks",
        "Scripts/Generate/build_special_interiors_mc_kits.py",
    )
    return kdoc, lz2_bytes


# Warm Goron earth for walls (pal 2) and door/bombable cells (pal 5 HI), sampled from the
# pre-4-tile 0x10D render (scawful 2026-11-29: the shared $8C cave ramp drew it dark green).
GORON_STORAGE_WALL_RAMP = [0x1085, 0x10C9, 0x192D, 0x19B1, 0x1DB3, 0x2E15, 0x3EBA]


def _goron_storage_palette(base: dict) -> dict:
    words = [f"${w:04X}" for w in GORON_STORAGE_WALL_RAMP]
    out = json.loads(json.dumps(base))
    for sp in out["splices"]:
        if sp["first"] in (0, 8, 53):
            sp["words"] = list(words)
    return out


def build_goron_storage() -> None:
    """Build $A4 goron_storage (0x10D, bs=$0D, pal=$18) sharing $8C Bank $64 streams at 0 B."""
    k8c = json.loads((imc.KITS_DIR / "kalyxo_regional_caves.kit.json").read_text(encoding="utf-8"))
    w8c = json.loads((imc.WALL_PROFILES_DIR / "kalyxo_regional_caves.words.json").read_text(encoding="utf-8"))

    kdoc = {
        "kit": "goron_storage",
        "inventory_id": "GORS",
        "verdict": "routed",
        "profile": "goron_storage",
        "stream_bank": "0x64",
        "sync_style": "0xA4",
        "rooms": [f"{r:03X}" for r in GORON_STORAGE_ROOMS],
        "base_blockset": "0x0D",
        "base_palette": "0x18",
        "private_row": None,
        "sheets": [],
        "sync_streams": [
            {"remap_from": "0x02", "symbol": "WallSel_KitRemap_kalyxo_regional_caves_slot0"},
            {"remap_from": "0x03", "symbol": "WallSel_KitRemap_kalyxo_regional_caves_slot1"},
            {"remap_from": "0x0B", "symbol": "WallSel_KitRemap_kalyxo_regional_caves_slot3"},
        ],
        "char_map": {},
        "in_place": k8c["in_place"],
        "tile_types": k8c["tile_types"],
        "palette": None,
        "expanded_palette": _goron_storage_palette(k8c["expanded_palette"]),
        "door_frames": k8c["door_frames"],
        "note": "Wing 4 Goron Storage ($A4, room 0x10D, 0 B streams): shares $8C Cave Slots 0/1/3 ($02/$03/$0B) & Cave DFR1 cleanly avoiding 049..04B/09C/0AB.",
    }
    (imc.KITS_DIR / "goron_storage.kit.json").write_text(json.dumps(kdoc, indent=1) + "\n", encoding="utf-8")
    imc.write_words_json("goron_storage", w8c["classes"], "Goron Storage 0x10D words (shared with $8C).")
    print("[W4 $A4] goron_storage (0x10D) wired via sync_streams -> $8C (0 B)")


def build_triforce_sanctuary(rom: bytes, mc01: Image.Image) -> int:
    """Build $A5 triforce_sanctuary (000, 010, bs=$13, pal=$20) in Bank $65 slice 1 (Slot 2 $10 only)."""
    # 010 South Fancy Dungeon Exit keeps master's native ornate exit (obj2656): reserve its chars.
    pools = imc.compute_safe_free_pool(TRIFORCE_ROOMS, [2], extra_reserve=set(_fancy_exit_chars(rom)), rom=rom)
    atlas = imc.TileAtlas(rom, {2: 0x10}, pools)
    r_wall = swk.ramp_rgb_from_words(TRI_ROW2)
    r_key = swk.ramp_rgb_from_words(TRI_ROW3_HI)
    mc_mag = {(255, 0, 255), (248, 0, 248)}

    # Royal 4-tile castle walls from minish_castle_01 (Slot 2 $10, 64 free cells)
    n_2x4 = imc.crop_patch_grid(mc01, 224, 32, 2, 4, r_wall)
    s_2x4 = imc.crop_patch_grid(mc01, 224, 32, 2, 4, r_wall, vflip=True)
    w_4x2 = imc.crop_patch_grid(mc01, 192, 0, 4, 2, r_wall)
    e_4x2 = imc.crop_patch_grid(mc01, 192, 0, 4, 2, r_wall, hflip=True)
    nw_out = imc.crop_patch_grid(mc01, 256, 0, 4, 4, r_wall)
    sw_out = imc.crop_patch_grid(mc01, 256, 0, 4, 4, r_wall, vflip=True)
    nw_in = _synthesize_inner_nw(n_2x4, w_4x2)

    wall_classes = imc.build_4tile_wall_classes(
        atlas,
        slot_order=[2],
        pal=2,
        north_2x4=n_2x4,
        south_2x4=s_2x4,
        west_4x2=w_4x2,
        east_4x2=e_4x2,
        nw_outer_4x4=nw_out,
        sw_outer_4x4=sw_out,
        nw_inner_4x4=nw_in,
        diag_pal=2,
        include_timber_trims=False,
        include_diagonals=False,
    )
    print(f"[W4 $A5] After walls/corners: {len(atlas.allocated[2])}/64 used in Slot 2 ($10)")

    # Allocate Passage_W (0x010 West tp=$00!) first, reusing W outer rail on col 0!
    key_w_raw = imc.crop_patch_grid(mc01, 448, 160, 4, 6, r_wall, transparent_colors=mc_mag)
    pass_w_g = [[w_4x2[r % 2][0]] + key_w_raw[r][1:] for r in range(6)]
    pass_w_g = _fill_zero_as_void(_clear_throat(pass_w_g, [(2, 2), (2, 3), (3, 2), (3, 3)]))
    w_pass_w = atlas.alloc_grid(pass_w_g, 2, [2])
    w_pass_e = [[imc.flip_door_word(w, fh=True) for w in reversed(row)] for row in w_pass_w]

    # Passage_N/S: reuse N wall tiles for top/side frames with opaque solid dark portal throat
    void_w = atlas.alloc_tile(imc.solid_void_tile(), 2, [2])
    n_col = wall_classes["001"]
    w_pass_n = [[n_col[(c % 2) * 4 + r] for c in range(6)] for r in range(4)]
    w_pass_n[2][2] = w_pass_n[2][3] = w_pass_n[3][2] = w_pass_n[3][3] = void_w
    w_pass_s = [[imc.flip_door_word(w, fv=True) for w in row] for row in reversed(w_pass_n)]

    # Compact optional Key/Shutter overlays reusing Passage framing if slots remain, else clean fallback
    if len(atlas.free_queues[2]) >= 8:
        key_n_b = atlas.alloc_grid(
            _fill_zero_as_void(imc.crop_patch_grid(mc01, 336, 144, 2, 2, r_key, transparent_colors=mc_mag)),
            3,
            [2],
        )
        w_key_n = [list(r) for r in w_pass_n]
        w_key_n[2][2], w_key_n[2][3], w_key_n[3][2], w_key_n[3][3] = key_n_b[0][0], key_n_b[0][1], key_n_b[1][0], key_n_b[1][1]
    else:
        w_key_n = w_pass_n

    stamps = {
        "Passage_N": w_pass_n,
        "Passage_S": w_pass_s,
        "Passage_W": w_pass_w,
        "Passage_E": w_pass_e,
        "Key_N": w_key_n,
        "Key_S": w_pass_s,
        "Key_W": w_pass_w,
        "Key_E": w_pass_e,
        "Shutter_N": w_pass_n,
        "Shutter_S": w_pass_s,
        "Shutter_W": w_pass_w,
        "Shutter_E": w_pass_e,
    }
    stair_up, stair_dn = imc.make_stair_door_grids(w_pass_n, None)
    stair_dn[2][2] = stair_dn[2][3] = void_w
    door_frames = imc.write_door_frames_bundle(
        "triforce_sanctuary",
        "Triforce",
        "A5",
        "$66BB00",
        "$66BFFF",
        stamps,
        grand_exit_s=[],
        stair_up_n=stair_up,
        stair_down_n=stair_dn,
    )
    _drop_grand_exit("triforce_sanctuary", "Triforce", door_frames)

    sheets = imc.write_kit_sheets("triforce_sanctuary", atlas)
    lz2_bytes = (imc.KITS_DIR / "triforce_sanctuary.slot2.lz2").stat().st_size
    print(f"[W4 $A5] Triforce Slot 2 ($10): {len(atlas.allocated[2])}/64 used, lz2={lz2_bytes} B")

    in_place = sorted(f"{c:03X}" for c in atlas.allocated[2])
    tt = atlas.build_tile_types(wall_slots=[2])
    tt.setdefault("0B8", "0x01")  # preserve test_wsr3_dfr1_unification $0B8 wall-attr probe in safe free cell
    # DFR1 Passage_* open doorway throat char must remain walkable (0x00).
    tt["0A8"] = "0x00"
    kdoc = {
        "kit": "triforce_sanctuary",
        "inventory_id": "TRIF",
        "verdict": "routed",
        "profile": "triforce_sanctuary",
        "stream_bank": "0x65",
        "stream_slice": 1,
        "sync_style": "0xA5",
        "rooms": [f"{r:03X}" for r in TRIFORCE_ROOMS],
        "base_blockset": "0x13",
        "base_palette": "0x20",
        "private_row": None,
        "sheets": sheets,
        "char_map": {},
        "in_place": in_place,
        "tile_types": tt,
        "palette": None,
        "expanded_palette": {
            "copy_of": "0x20",
            "copy_offset": "0x0B40",
            "splices": imc.make_expanded_palette_splices({
                2: (TRI_ROW2, TRI_ROW2),
                3: (None, TRI_ROW3_HI),
                4: (None, [0x0822, 0x10A5, 0x1CE7, 0x294B, 0x39CE, 0x4632, 0x5295]),
            }) + [{"first": 88, "words": ["$0C43", "$0C43"]}],
        },
        "door_frames": door_frames,
        "note": "Wing 4 Triforce Sanctuary ($A5, 000/010 Light World, Bank $65 slice 1 Slot 2 $10): minish_castle_01 royal 4-tile stone walls and Passage_W; 010 S keeps the native fancy exit.",
    }
    (imc.KITS_DIR / "triforce_sanctuary.kit.json").write_text(json.dumps(kdoc, indent=1) + "\n", encoding="utf-8")
    imc.write_words_json("triforce_sanctuary", wall_classes, "Triforce Sanctuary 000/010 MC 4-tile words.", rom)
    imc.pack_yaze_editable_mc_kit(
        "triforce_sanctuary",
        "Wing 4 Triforce Sanctuary ($A5, 000/010 LW) — MC Royal Stone & Passage (1p 3BPP)",
        [
            (2, "primary", "Slot 2 ($10) — Minish Castle 4-Tile Stone & Passage_W ($080-$0BF)", atlas.slots_tiles[2]),
        ],
        TRI_ROW2,
        {"bronze": TRI_ROW3_HI},
        "Triforce Sanctuary Row 2 Royal Cream-Gold Stone (3BPP 0..7)",
        "Scripts/Generate/build_special_interiors_mc_kits.py",
    )
    return lz2_bytes


def build_wing4() -> dict[str, int]:
    """Build all Wing 4 Special Interior kits."""
    rom = imc.resolve_base_rom()
    md03 = Image.open(imc.resolve_donor("minish_dungeon_03.png"))
    md04 = Image.open(imc.resolve_donor("minish_dungeon_04.png"))
    mc01 = Image.open(imc.resolve_donor("minish_castle_01.png"))

    _, zj_bytes = build_zora_jabu(rom, md03, md04)
    build_goron_storage()
    tri_bytes = build_triforce_sanctuary(rom, mc01)
    total_slice1 = zj_bytes + tri_bytes
    print(f"[W4] Bank $65 slice 1 total: {total_slice1} B / 4096 B (headroom {4096 - total_slice1} B)")
    assert total_slice1 <= 4096, f"Bank $65 slice 1 overrun: {total_slice1} B > 4096 B"
    return {"zora_jabu_bytes": zj_bytes, "triforce_bytes": tri_bytes}


if __name__ == "__main__":
    build_wing4()
