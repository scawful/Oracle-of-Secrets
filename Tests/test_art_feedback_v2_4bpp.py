#!/usr/bin/env python3
"""Regression tests for art-feedback-v2 4BPP assets:
  1. MC Sheik-Style Impa (`impa_4bpp.4bpp` + `zelda_hybrid_4bpp.4bpp`)
  2. True Minish Cap Pixel-Art BG2 Solar Mother (`d8_solar_mother_bg2.4bpp` + `d8_gyorg_obj.4bpp`)
  3. D4 Pressure Warden Side-Face Skull Color Fix (`d4_pressure_warden.4bpp`)
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
GENERATE_DIR = REPO_ROOT / "Scripts" / "Generate"
if str(GENERATE_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATE_DIR))

import build_d4_warden_4bpp as warden  # noqa: E402
import build_d8_gyorg_manta_hybrid_4bpp as d8  # noqa: E402
import build_impa_sheik_4bpp as impa  # noqa: E402
import build_zelda_hybrid_4bpp as zelda  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402


def _assert_indices_in_range(grid: kit.Grid, allowed: set[int]) -> set[int]:
    used: set[int] = set()
    for y, row in enumerate(grid):
        for x, v in enumerate(row):
            assert 0 <= v <= 15, f"Out-of-range pixel index {v} at ({x},{y})"
            assert v in allowed, f"Disallowed palette index {v} at ({x},{y})"
            used.add(v)
    return used


def test_mc_sheik_impa_and_zelda_hybrid_roundtrip() -> None:
    npc_dir = REPO_ROOT / "Data" / "graphics" / "npcs"

    # Impa MC Sheik (4,096 B, 128x64)
    impa_raw = (npc_dir / "impa_4bpp.4bpp").read_bytes()
    impa_pal = (npc_dir / "impa_4bpp_yaze_palette.pal").read_bytes()
    assert len(impa_raw) == 4096
    assert len(impa_pal) == 32

    sheet_gen, raw_gen, pose_boxes = impa.build_impa_sheik_sheet()
    assert raw_gen == impa_raw

    dec_4bpp = kit.decode_yaze_4bpp_sheet(impa_raw, expected_height=64)
    dec_png = kit.decode_editable_png(npc_dir / "impa_4bpp_editable.png", expected_height=64)
    assert dec_4bpp == sheet_gen
    assert dec_png == sheet_gen
    assert kit.encode_yaze_4bpp_sheet(dec_png) == impa_raw

    allowed = set(impa.LW_SP4_ALLOWED)
    used = _assert_indices_in_range(dec_4bpp, allowed)
    assert impa.LW_SP4_FORBIDDEN.isdisjoint(used)
    # Must contain crimson Sheikah emblem (2) + indigo tunic (6/7) + white cowl (1) + gold/skin (3/4/14/15)
    assert {1, 2, 3, 4, 5, 6, 7, 14, 15}.issubset(used)

    # Row 0 ($00-$0E) all 8 blocks populated; Rows 1..3 all 10 poses populated
    for col in range(8):
        assert any(dec_4bpp[y][col * 16 + x] != 0 for y in range(16) for x in range(16))
    for name, (cx, cy, cw, ch) in pose_boxes.items():
        assert any(dec_4bpp[cy + y][cx + x] != 0 for y in range(ch) for x in range(cw)), name

    # Polished Zelda Hybrid (sel-out + emerald 11/12 & crimson 2/10 accents, 8,192 B, 128x128)
    zelda_raw = (npc_dir / "zelda_hybrid_4bpp.4bpp").read_bytes()
    zelda_pal = (npc_dir / "zelda_hybrid_4bpp_yaze_palette.pal").read_bytes()
    assert len(zelda_raw) == 8192
    assert len(zelda_pal) == 32
    z_gen_grid, z_gen_raw, z_boxes = zelda.build_zelda_hybrid_sheet()
    assert z_gen_raw == zelda_raw
    zelda_grid = kit.decode_yaze_4bpp_sheet(zelda_raw, expected_height=128)
    assert zelda_grid == z_gen_grid
    assert kit.decode_editable_png(npc_dir / "zelda_hybrid_4bpp_editable.png", 128) == zelda_grid
    z_used = _assert_indices_in_range(zelda_grid, allowed)
    # Must contain royal emerald (11/12) & crimson (2/10) trim accents + lower body #292929 (5) + white eyes (1)
    assert {1, 2, 10, 11, 12}.issubset(z_used)
    zx, zy, zw, zh = z_boxes[0][1]
    assert any(
        zelda_grid[zy + y][zx + x] == 5
        for y in range(zh // 2, zh)
        for x in range(zw)
    ), "Zelda stand_down lost lower body #292929 charcoal outlines"
    assert any(
        zelda_grid[zy + y][zx + x] == 1
        for y in range(18, 25)
        for x in range(8, zw - 8)
    ), "Zelda stand_down missing crisp white (1) eye sclera"

    # Impa side_idle tucked mask: zero protruding col-0 beak at mask rows 10..12
    sx, sy, sw, _ = pose_boxes["side_idle"]
    assert all(dec_4bpp[sy + r][sx + 5] == 0 for r in (10, 11, 12))  # centered 14px in 24px cell -> x=5 is col 0


def test_d8_solar_mother_mc_style_v2_and_obj_roundtrip() -> None:
    boss_dir = REPO_ROOT / "Data" / "graphics" / "bosses"
    edit_dir = REPO_ROOT / "Data" / "graphics" / "editable" / "d8_gyorg_manta_hybrid"

    bg2_raw = (boss_dir / "d8_solar_mother_bg2.4bpp").read_bytes()
    bg2_yaze = (edit_dir / "d8_solar_mother_bg2_yaze_4bpp.bin").read_bytes()
    bg2_pal = (boss_dir / "d8_solar_mother_bg2.pal").read_bytes()
    assert len(bg2_raw) == 3840  # 120 Tile8 < $01E9 budget
    assert len(bg2_yaze) == 6144
    assert len(bg2_pal) == 32

    bg2_half = d8.build_solar_manta_mc_style()
    bg2_sheet = d8.bg2_half_to_sheet(bg2_half)
    assert d8.bg2_sheet_to_compiled(bg2_sheet) == bg2_raw
    assert kit.encode_yaze_4bpp_sheet(bg2_sheet) == bg2_yaze

    dec_bg2_png = kit.decode_editable_png(edit_dir / "d8_solar_mother_bg2_editable.png", d8.BG2_H)
    assert dec_bg2_png == bg2_sheet
    assert d8.bg2_sheet_to_compiled(dec_bg2_png) == bg2_raw
    used_bg2 = _assert_indices_in_range(bg2_sheet, set(range(16)))
    # Must use selective maroon outline (1,2), coral wing ramp (3..7), carapace (8..11), turquoise eye (12), clouds (13..15)
    assert used_bg2 == set(range(16))

    # OBJ sheet (Blue Male Gyorg + Green Mini Gyorgs + props)
    obj_raw = (boss_dir / "d8_gyorg_obj.4bpp").read_bytes()
    assert len(obj_raw) == 8192
    assert len((boss_dir / "d8_gyorg_obj_gale_sp3.pal").read_bytes()) == 32
    assert len((boss_dir / "d8_gyorg_obj_solar_sp6.pal").read_bytes()) == 32
    obj_grid = kit.decode_yaze_4bpp_sheet(obj_raw, expected_height=128)
    assert kit.decode_editable_png(edit_dir / "d8_gyorg_obj_editable.png", 128) == obj_grid
    _assert_indices_in_range(obj_grid, set(range(16)))


def test_d4_warden_side_face_matches_front_ivory_skull() -> None:
    boss_dir = REPO_ROOT / "Data" / "graphics" / "bosses"
    edit_dir = REPO_ROOT / "Data" / "graphics" / "editable" / "d4_pressure_warden"

    raw_4bpp = (boss_dir / "d4_pressure_warden.4bpp").read_bytes()
    raw_yaze = (edit_dir / "d4_pressure_warden_yaze_4bpp.bin").read_bytes()
    assert len(raw_4bpp) == 8192
    assert len(raw_yaze) == 8192
    assert len((boss_dir / "d4_pressure_warden_armor.pal").read_bytes()) == 32
    assert len((boss_dir / "d4_pressure_warden_iron.pal").read_bytes()) == 32

    before, fixed = warden.build_warden_grids()
    grid_from_4bpp = kit.linear_4bpp_to_sheet(raw_4bpp, sheet_height=128)
    grid_from_png = kit.decode_editable_png(
        edit_dir / "d4_pressure_warden_editable.png",
        128,
        kit.palette_words_to_rgb(warden.WARDEN_ARMOR_4BPP_WORDS),
    )
    assert grid_from_4bpp == fixed
    assert grid_from_png == fixed
    assert kit.encode_yaze_4bpp_sheet(grid_from_png) == raw_yaze
    _assert_indices_in_range(fixed, set(range(16)))

    def _cell_vals(grid: kit.Grid, cid: int, y_range=range(16), x_range=range(16)) -> set[int]:
        tx, ty = (cid & 0x0F) * 8, (cid >> 4) * 8
        return {grid[ty + y][tx + x] for y in y_range for x in x_range if grid[ty + y][tx + x] != 0}

    # Approved Option C Diver Helmet on all 4 head tiles (102 front, 44 side_stride, 2 side_charge, 204 rear)
    # must carry brass dome (10, 4, 3, 2) + steel rivets (15) + glowing jade viewport/gauge (13, 14)
    for name, cid, y_r, x_r in (
        ("front_102", 102, range(13), range(14)),
        ("side_stride_44", 44, range(6, 16), range(4, 16)),
        ("side_charge_2", 2, range(1, 11), range(2, 14)),
        ("rear_204", 204, range(13), range(13)),
    ):
        vals = _cell_vals(fixed, cid, y_range=y_r, x_range=x_r)
        assert {10, 13, 14, 15}.issubset(vals), f"{name} Diver Helmet missing brass/rivets/jade {{10,13,14,15}}: {sorted(vals)}"

    # Verify non-helmet base skulls still retain clean ivory bone (9) and zero brass bleed (10)
    _, base_skull = warden.build_warden_grids(apply_diver_helmet=False)
    for name, cid, y_r, x_r in (
        ("base_front_102", 102, range(16), range(16)),
        ("base_side_44", 44, range(16), range(16)),
        ("base_charge_2", 2, range(11), range(8)),
        ("base_rear_204", 204, range(16), range(16)),
        ("base_jaw_64", 64, range(3), range(11)),
    ):
        vals = _cell_vals(base_skull, cid, y_range=y_r, x_range=x_r)
        assert 10 not in vals, f"{name} base skull contains yellow brass index 10: {sorted(vals)}"
        assert 9 in vals, f"{name} base skull missing pure ivory index 9: {sorted(vals)}"

    # Skeletal arms (including weapon_arm 0/14/36/100/198 & char 64 forearm) also never get brass 10
    for cid in warden.BONE_ARM_CHARS:
        vals = _cell_vals(fixed, cid)
        assert 10 not in vals, f"bone arm char {cid} contains brass index 10: {sorted(vals)}"
        assert vals & {6, 9}, f"bone arm char {cid} missing ivory bone {{6,9}}: {sorted(vals)}"

    # Hydro Vent clouds (char 38, 40) must use BOTH spectral green indices (13 + 14) for detail
    for vent_cid in (38, 40):
        v_vals = _cell_vals(fixed, vent_cid)
        assert {13, 14}.issubset(v_vals), f"vent_steam char {vent_cid} missing dual greens {{13,14}}: {sorted(v_vals)}"

    # Attack-only frames (anchor windup 98, anchor held 142, floor crack 42) carry spectral aura {13,14}
    for atk_cid in (98, 142, 42):
        a_vals = _cell_vals(fixed, atk_cid)
        assert {13, 14}.issubset(a_vals), f"attack char {atk_cid} missing spectral aura {{13,14}}: {sorted(a_vals)}"

    # Verify non-Warden shared Protector tiles in atlas-DF..E2 stayed byte-identical to 3BPP source
    frames_data = json.loads((REPO_ROOT / "Data" / "graphics" / "d4_zora" / "frames.json").read_text())
    warden_chars = {
        entry["char"]
        for fdata in frames_data["frames"].values()
        for entry in fdata["oam"]
        if entry["palette"] in ("warden_armor", "warden_iron")
    }
    warden_pixels = set()
    for cid in warden_chars:
        tx, ty = (cid & 0x0F) * 8, (cid >> 4) * 8
        for yy in range(16):
            for xx in range(16):
                if ty + yy < 128 and tx + xx < 128:
                    warden_pixels.add((tx + xx, ty + yy))
    for y in range(128):
        for x in range(128):
            if (x, y) not in warden_pixels:
                assert fixed[y][x] == before[y][x], f"Shared tile modified at ({x},{y})"


def test_selout_and_pepeztyle_crew_palette_bounds() -> None:
    import build_stalfos_unification_preview as stalfos  # noqa: E402
    from PIL import Image  # noqa: E402

    assert stalfos.PEPEZTYLE_PNG.is_file()
    pepez = Image.open(stalfos.PEPEZTYLE_PNG).convert("RGBA")
    allowed = set(impa.LW_SP4_ALLOWED)
    for box in ((20, 17, 34, 41), (20, 79, 35, 107), (138, 276, 152, 294)):
        crew_grid = stalfos._extract_pepez_crew_4bpp(pepez, box)
        used = _assert_indices_in_range(crew_grid, allowed)
        assert impa.LW_SP4_FORBIDDEN.isdisjoint(used)
        assert len(used) > 2
        if box[1] < 200:
            h = len(crew_grid)
            assert any(5 in row for row in crew_grid[h // 2 :]), f"Crew {box} lost lower body #292929 outline"

    _, base_warden = warden.build_warden_grids(apply_diver_helmet=False)
    for var in ("original", "bandana", "diver_helmet"):
        v_grid = stalfos._apply_warden_head_variant(base_warden, var)
        _assert_indices_in_range(v_grid, set(range(16)))
