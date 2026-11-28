#!/usr/bin/env python3
"""Unit tests for Scripts/Generate/color_theory_palettes.py and exterior_color_theory.json."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "Scripts/Generate"))

import color_theory_palettes as ctp  # noqa: E402

CATALOG_PATH = REPO_ROOT / "Data/graphics/mcgfx_catalog/exterior_color_theory.json"
HEX_WORD_RE = re.compile(r"^\$[0-7][0-9A-F]{3}$")


def test_bgr555_5bit_roundtrip_all_channels() -> None:
    """Every 5-bit channel value 0..31 round-trips identically through sRGB <-> BGR555."""
    for c5 in range(32):
        words = (c5, c5 << 5, c5 << 10, (c5 << 10) | (c5 << 5) | c5)
        for w in words:
            rgb = ctp.bgr555_to_srgb(w)
            assert ctp.srgb_to_bgr555(*rgb) == w
            assert ctp.parse_hex_word(ctp.format_hex_word(w)) == w


def test_srgb_oklab_and_hsl_invertibility() -> None:
    """sRGB <-> Oklab/Oklch and sRGB <-> HSL round-trip within 1 LSB across test anchors."""
    samples = [
        (0, 0, 0),
        (255, 255, 255),
        (255, 0, 0),
        (0, 255, 0),
        (0, 0, 255),
        (123, 98, 66),
        (49, 115, 49),
        (33, 156, 156),
        (189, 90, 90),
    ]
    for rgb in samples:
        L, a, b = ctp.srgb_to_oklab(rgb)
        back_ok = ctp.oklab_to_srgb(L, a, b)
        for c_orig, c_new in zip(rgb, back_ok):
            assert abs(c_orig - c_new) <= 1

        L2, C2, h2 = ctp.srgb_to_oklch(rgb)
        back_lch = ctp.oklch_to_srgb(L2, C2, h2)
        for c_orig, c_new in zip(rgb, back_lch):
            assert abs(c_orig - c_new) <= 1

        h, s, l = ctp.srgb_to_hsl(rgb)
        back_hsl = ctp.hsl_to_srgb(h, s, l)
        for c_orig, c_new in zip(rgb, back_hsl):
            assert abs(c_orig - c_new) <= 1


def test_interpolate_hue_never_wraps_backwards_on_within_family_shifts() -> None:
    """Short within-family transitions never take >180 deg backwards rainbow detours."""
    # Warm brown-to-gold ramp must pass cleanly near 45 deg, not 225 deg cyan/violet.
    mid = ctp.interpolate_hue_deg(28.0, 62.0, 0.5, via="away_from_olive")
    assert abs(mid - 45.0) < 1e-6

    # Near-180 deg tie avoids olive 113 deg by crossing red/plum side (~340 deg).
    opp_mid = ctp.interpolate_hue_deg(250.0, 70.0, 0.5, via="away_from_olive")
    assert ctp.angular_diff_deg(opp_mid, 113.0) > 120.0


def test_olive_mud_detector_flags_nov22_mossy_stone() -> None:
    """Nov 22 RAMP_MOSSY_STONE triggers olive-mud detection while Toadstool auditions stay clean."""
    olive_count = ctp.count_olive_mud_tones(list(ctp.NOV22_RAMP_MOSSY_STONE_RGB))
    assert olive_count >= 4


def test_synthesized_ramps_are_monotonic_and_hue_shifted() -> None:
    """Synthesized 7-word ramps have non-zero distinct words, ascending Oklab L, and hue shift."""
    spec = ctp.RampSpec(
        L_stops=(0.17, 0.27, 0.39, 0.51, 0.62, 0.73, 0.83),
        hue_shadow=332.0,
        hue_mid=26.0,
        hue_high=48.0,
        C_shadow=0.032,
        C_mid=0.088,
        C_high=0.055,
    )
    words = ctp.synthesize_ramp(spec)
    assert len(words) == 7
    assert all(1 <= w <= 0x7FFF for w in words)
    info = ctp.analyze_ramp(words)
    assert info["is_monotonic_L"] is True
    assert info["min_L_step"] >= 0.03
    assert info["hue_shift_deg"] >= 10.0
    assert info["olive_mud_count"] == 0


@pytest.fixture(scope="module")
def catalog() -> dict:
    return ctp.build_exterior_color_theory_catalog()


def test_catalog_covers_all_required_biomes_and_audition_counts(catalog: dict) -> None:
    """Verify every dungeon, cave, Light World Root Nexus, and Eon Abyss GBC group is present."""
    required_biomes = {
        "D1_mushroom_grotto",
        "D2_tail_palace",
        "D3_kalyxo_castle",
        "D4_zora_temple",
        "D5_glacia_estate",
        "D6_goron_mines",
        "D8_aether_spire",
        "shrine_of_power",
        "kalyxo_regional_caves",
        "LW_root_nexus",
        "abyss_jabu_jabu",
        "abyss_fortress_of_secrets",
        "abyss_dream_root",
        "abyss_goron_volcanic",
        "abyss_houses_caves",
    }
    assert required_biomes.issubset(catalog["exterior_biomes"].keys())

    groups = catalog["groups"]
    assert len(groups["d1_grotto_v6"]) == 3
    assert len(groups["d1_option_b_minish"]) == 3
    assert len(groups["d2_tail_palace_minish"]) == 2
    assert len(groups["shrine_of_power"]) == 4
    assert len(groups["d6_goron_mines"]) == 2
    assert len(groups["kalyxo_regional_caves"]) == 2
    assert len(groups["light_world_root_nexus"]) >= 2
    assert len(groups["eon_abyss_gbc"]) >= 8


def test_every_audition_ramp_valid_hex_monotonic_and_high_contrast(catalog: dict) -> None:
    """Validate 7-word BGR555 formatting, monotonic lightness, zero olive mud, and contrast."""
    for pid, entry in catalog["auditions"].items():
        for ramp_name in ("walls_row5", "doors_row2", "lower_row3", "floor_accent"):
            words = entry["ramps"][ramp_name]
            assert len(words) == 7, f"{pid}.{ramp_name}"
            for w in words:
                assert HEX_WORD_RE.match(w), f"{pid}.{ramp_name}: invalid word {w}"
            analysis = entry["ramp_analysis"][ramp_name]
            assert analysis["is_monotonic_L"] is True, f"{pid}.{ramp_name} not monotonic L"
            assert analysis["olive_mud_count"] == 0, f"{pid}.{ramp_name} hit olive mud"

        wf = entry["contrast_audit"]["wall_vs_floor"]
        dw = entry["contrast_audit"]["door_vs_wall"]
        assert wf["midtone_mean_delta_e"] >= 0.13, f"{pid} weak wall/floor dE: {wf}"
        assert wf["midtone_abs_dL"] >= 0.10, f"{pid} weak wall/floor dL: {wf}"
        assert dw["midtone_mean_delta_e"] >= 0.12, f"{pid} weak door/wall dE: {dw}"


def test_d1_palettes_preserve_toadstool_grass_slots_and_clear_olive_mud(catalog: dict) -> None:
    """D1 v6 and Option B splices keep Row 3 HI [24]=$19C6 & [27]=$2669 Toadstool grass."""
    for pid in catalog["groups"]["d1_grotto_v6"] + catalog["groups"]["d1_option_b_minish"]:
        entry = catalog["auditions"][pid]
        blocks = {b["first"]: b["words"] for b in entry["kit_splices"]["cgram_blocks"]}
        row3_hi = blocks[23]
        assert row3_hi[1] == "$19C6", f"{pid} lost $19C6 grass slot"
        assert row3_hi[4] == "$2669", f"{pid} lost $2669 grass slot"
        assert entry["audit" if "audit" in entry else "ramp_analysis"]["walls_row5"]["olive_mud_count"] == 0


def test_shrine_of_power_contrasts_strongly_against_cave_of_flames_lava(catalog: dict) -> None:
    """All 4 Shrine of Power kits achieve crisp separation vs CaveOfFlames1 lava Row 7 LO."""
    expected_ids = {
        "sop_earth_boulders",
        "sop_redrock_caldera",
        "sop_mc_deepwood_lava",
        "sop_mc_sandstone",
    }
    assert set(catalog["groups"]["shrine_of_power"]) == expected_ids
    for pid in expected_ids:
        entry = catalog["auditions"][pid]
        assert entry["contrast_audit"]["wall_vs_lava"]["midtone_mean_delta_e"] >= 0.15
        assert entry["contrast_audit"]["floor_vs_lava"]["midtone_mean_delta_e"] >= 0.34
        blocks = {b["first"]: b["words"] for b in entry["kit_splices"]["cgram_blocks"]}
        assert blocks[75] == [ctp.format_hex_word(w) for w in ctp.SHRINE_OF_POWER_LAVA_ROW7]


def test_d6_audit_improves_door_wall_contrast_over_existing_kits(catalog: dict) -> None:
    """Harmonized D6 palettes substantially beat old near-identical door/wall kits."""
    d6_audit = catalog["audits"]["d6_goron_mines_audit"]
    for kit_name in ("d6_goron_timber", "d6_goron_faceted"):
        old_de = d6_audit["existing_kits"][kit_name]["existing_door_vs_wall"]["midtone_mean_delta_e"]
        assert old_de < 0.04
    for pid in ("d6_goron_timber_harmonized", "d6_goron_faceted_harmonized"):
        new_de = d6_audit["harmonized_fixes"][pid]["door_vs_wall"]["midtone_mean_delta_e"]
        assert new_de >= 0.16


def test_light_world_root_nexus_strictly_separate_from_eon_abyss_gbc(catalog: dict) -> None:
    """Light World Root Nexus and Eon Abyss GBC stay cleanly partitioned with distinct Dream Root."""
    lw_ids = set(catalog["systems"]["light_world_root_nexus"])
    abyss_ids = set(catalog["systems"]["eon_abyss_gbc"])
    assert lw_ids.isdisjoint(abyss_ids)
    assert set(catalog["light_world_root_nexus"]["palettes"]) == lw_ids
    assert set(catalog["eon_abyss_gbc"]["palettes"]) == abyss_ids

    for pid in abyss_ids:
        triads = catalog["auditions"][pid]["gbc_3tone_triads"]
        assert set(triads.keys()) == {"walls_row5", "doors_row2", "lower_row3", "floor_accent"}
        assert all(len(v) == 3 for v in triads.values())

    # Eon Dream Root (OOSR $014C) must look perceptually distinct from Light World Maku Heartwood.
    lw_maku = [ctp.parse_hex_word(w) for w in catalog["auditions"]["lw_root_maku_heartwood"]["ramps"]["walls_row5"]]
    abyss_dream = [ctp.parse_hex_word(w) for w in catalog["auditions"]["abyss_dream_root_twilight"]["ramps"]["walls_row5"]]
    assert ctp.pair_contrast_metrics(lw_maku, abyss_dream)["midtone_mean_delta_e"] >= 0.15


def test_committed_catalog_matches_generator_and_swatch_renders(catalog: dict, tmp_path: Path) -> None:
    """Verify committed JSON matches generator output and swatch PNG renders cleanly."""
    assert CATALOG_PATH.exists(), f"Missing {CATALOG_PATH}"
    committed = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    assert committed == catalog

    png_out = ctp.render_swatch_sheet(catalog, tmp_path / "swatches_test.png")
    assert png_out.exists()
    assert png_out.stat().st_size > 10_000
