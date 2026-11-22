"""Tests for Shrine of Power 8-room guarded staging & Red Rock & Lava MC kit."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "Scripts/Proposals"))
sys.path.insert(0, str(REPO / "Scripts/Generate"))

import build_shrine_power_redrock_kit as kit  # noqa: E402
import mc_dungeon_kit as mck  # noqa: E402
import stage_shrine_of_power_20261122 as stage  # noqa: E402

SCRATCH_DIR = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-scratch/super-swarm-20261122/shrine-power-int"
)
EDITABLE_DIR = REPO / "Data/graphics/editable/mc_kits/shrine_power_redrock"
EDITABLE_BOULDERS_DIR = REPO / "Data/graphics/editable/mc_kits/shrine_power_earth_boulders"


def test_strict_8_room_scope_and_zero_overlap():
    shrine = set(stage.SHRINE_ROOMS)
    assert shrine == {0x73, 0x74, 0x75, 0x76, 0x83, 0x84, 0x85, 0x86}
    assert shrine.isdisjoint(stage.D6_FORBIDDEN)
    assert shrine.isdisjoint(stage.ABYSS_FORBIDDEN)
    assert {int(r, 16) for r in kit.SHRINE_ROOMS} == shrine
    assert shrine.isdisjoint(kit.D6_FORBIDDEN)
    assert shrine.isdisjoint(kit.ABYSS_VOLCANIC_EXCLUDED)
    assert set(kit.SHRINE_OUTER_CAVERNS) | set(kit.SHRINE_INNER_TEMPLE) == set(kit.SHRINE_ROOMS)
    assert set(kit.SHRINE_OUTER_CAVERNS).isdisjoint(set(kit.SHRINE_INNER_TEMPLE))

    # Light World Goron/Desert Caves ($0ED, $115, $0E7) must be 100% disjoint from Eon Abyss & D6
    lw_caves = {int(r, 16) for r in kit.LW_GORON_DESERT_CAVES}
    assert lw_caves == {0x0ED, 0x115, 0x0E7}
    assert lw_caves.isdisjoint(kit.ABYSS_ALL_FORBIDDEN)
    assert lw_caves.isdisjoint(kit.D6_FORBIDDEN)

    # Preview packing slices must strictly avoid lyra_native_loaders ($4E-$55),
    # Bank $5D (Yaze gfx relocation), shrine_power_lava ($699000-$699FFF), Bank $62, Bank $63, and $70-$7D.
    preview_banks = {bank for bank, _, _ in kit.PREVIEW_PACK_SLICES}
    forbidden_banks = {0x5D, 0x62, 0x63} | set(range(0x4E, 0x56)) | set(range(0x70, 0x7E))
    assert preview_banks.isdisjoint(forbidden_banks)
    for bank, start_pc, end_pc in kit.PREVIEW_PACK_SLICES:
        assert start_pc < end_pc
        if bank == 0x69:
            assert start_pc >= 0x34A000 and end_pc <= 0x34C000


def test_staging_safety_guards_reject_live_and_repo_targets(tmp_path: Path):
    for bad in [
        Path("/tmp/Oracle-of-Secrets.yazeproj/rom"),
        Path("/tmp/foo/Roms/oos168.sfc"),
        REPO / "staged_bad.sfc",
    ]:
        with pytest.raises(RuntimeError):
            stage.validate_safe_target(bad)

    # Private temp dir outside repo/Roms/.yazeproj is allowed
    stage.validate_safe_target(tmp_path / "staged.sfc")


def test_redrock_free_pool_preserves_all_pit_rims_and_nonwall_chars():
    pool = kit.SHRINE_FREE_POOL
    assert len(pool) == 86
    assert len(set(pool)) == len(pool), "Duplicate char in SHRINE_FREE_POOL"
    overlap = set(pool) & kit.SHRINE_PROTECTED_NONWALL
    assert not overlap, f"Free pool collides with protected non-wall chars: {sorted(hex(x) for x in overlap)}"

    # Explicit check for all 8 pit/lava rim chars + stairs/doors
    pit_rims = {0x045, 0x055, 0x06A, 0x06B, 0x06C, 0x07A, 0x07B, 0x07C}
    assert pit_rims.isdisjoint(set(pool))


def test_palette_options_monotonic_and_fix_sky_blue_lava():
    assert set(kit.PALETTE_OPTIONS.keys()) == {
        "option_a_volcanic_crimson",
        "option_b_obsidian_caldera",
        "option_c_crenel_terracotta",
    }
    for key, opt in kit.PALETTE_OPTIONS.items():
        splices = {sp["first"]: sp["words"] for sp in opt["splices"]}
        for row_first in (0, 8, 23, 38, 53, 75):
            assert row_first in splices, f"{key} missing splice first={row_first}"
            words = splices[row_first]
            assert len(words) == 7
            kit._verify_monotonic_luma(f"{key}:{row_first}", words)

        # Row 7 LO (first=75) MUST be warm magma (R > B on all 7 stops; fixes vanilla sky-blue $4D27/$61EC/$7E4E)
        for w_str in splices[75]:
            r, g, b = mck.bgr555_to_rgb(mck.parse_word(w_str))
            assert r > b, f"{key} lava color {w_str} is not warm red/orange: RGB=({r},{g},{b})"

        # Row 5 HI (first=53) MUST be unmistakable Red Rock (R > B on bright stops [2..6])
        for w_str in splices[53][2:]:
            r, g, b = mck.bgr555_to_rgb(mck.parse_word(w_str))
            assert r > b and r >= g, f"{key} wall color {w_str} drifted from Red Rock: RGB=({r},{g},{b})"

        # w85 magma crust != $0000 pitch-black, w87 Pendant carpet != $35A5 Turtle Rock teal
        assert mck.parse_word(splices[85][0]) != 0x0000
        assert mck.parse_word(splices[87][0]) != 0x35A5


def test_editable_kit_artifacts_exist_and_consistent():
    checks = [
        (EDITABLE_DIR, "shrine_power_redrock", "deepwood_lava", "minish_dungeon_01.png"),
        (EDITABLE_BOULDERS_DIR, "shrine_power_earth_boulders", "earth_boulders", "MinishCave2.png"),
    ]
    for base_dir, kit_id, expected_style, expected_donor in checks:
        required = [
            f"{kit_id}.kit_proposal.json",
            f"{kit_id}_editable.png",
            f"{kit_id}_yaze_4bpp.bin",
            f"{kit_id}.words.json",
            "walls_row5.pal",
            "doors_row2.pal",
            "lava_row7.pal",
            f"{kit_id}.slot0.txt",
            f"{kit_id}.slot1.txt",
            f"{kit_id}.slot2.txt",
            f"{kit_id}.slot3.txt",
            f"{kit_id}.slot5.txt",
        ]
        for name in required:
            p = base_dir / name
            assert p.exists(), f"Missing editable artifact: {p}"

        assert (base_dir / f"{kit_id}_yaze_4bpp.bin").stat().st_size == 5 * 64 * 32

        prop = json.loads((base_dir / f"{kit_id}.kit_proposal.json").read_text())
        assert prop["kit"] == kit_id
        assert prop["style"] == expected_style
        assert prop["donor"] == expected_donor
        assert prop["bank62_touched"] is False
        assert prop["bank63_touched"] is False
        assert prop["sync_style"] == "0x86"
        assert prop["base_blockset"] == "0x0D"
        assert prop["base_palette"] == "0x18"
        assert prop["rooms"] == ["073", "074", "075", "076", "083", "084", "085", "086"]
        assert set(prop["excluded_same_blockset_rooms"]) == {"004", "013", "014", "015", "023", "024", "10D"}
        assert prop["allocated_wall_chars"] == 65
        assert prop["free_chars_left"] == 21
        assert prop["expanded_palette"]["selected_option"] == "option_a_volcanic_crimson"


def test_lw_cave_palettes_preserve_fairy_water_and_monotonic_luma():
    for style in ("earth_boulders", "sandstone"):
        pals = kit.LW_CAVE_PALETTES[style]
        assert set(pals.keys()) == {"0x18", "0x01"}
        for phex, splices in pals.items():
            for sp in splices:
                if len(sp["words"]) == 7:
                    kit._verify_monotonic_luma(f"lw_caves:{style}:{phex}:w{sp['first']}", sp["words"])
        # Pal $01 MUST NOT overwrite Row 7 LO (first=75) so $115 Fairy Fountain blue water stays untouched
        pal01_firsts = {sp["first"] for sp in pals["0x01"]}
        assert 75 not in pal01_firsts


@pytest.mark.skipif(
    not (SCRATCH_DIR / "staged/staged_shrine_of_power.sfc").exists()
    or not (SCRATCH_DIR / "live_7338991e.sfc").exists(),
    reason="Private scratch staged ROM not present in CI environment",
)
def test_private_staged_rom_invariants_and_zero_bank62_63_diff():
    live = (SCRATCH_DIR / "live_7338991e.sfc").read_bytes()
    staged = (SCRATCH_DIR / "staged/staged_shrine_of_power.sfc").read_bytes()
    report = json.loads((SCRATCH_DIR / "staged/staged_shrine_of_power_report.json").read_text())

    # 0 bytes changed in Bank $62 (0x310000..0x317FFF) and Bank $63 (0x318000..0x31FFFF)
    assert live[0x310000:0x318000] == staged[0x310000:0x318000]
    assert live[0x318000:0x320000] == staged[0x318000:0x320000]

    # Also verify all Pass 2 scratch preview ROMs touch 0 bytes of Bank $62 or Bank $63
    for prev_name in (
        "preview_pass2/shrine_earth_boulders.sfc",
        "preview_pass2/shrine_deepwood_lava.sfc",
        "preview_pass2/lw_caves_earth_boulders.sfc",
        "preview_pass2/lw_caves_sandstone.sfc",
    ):
        prev_p = SCRATCH_DIR / prev_name
        if prev_p.exists():
            pb = prev_p.read_bytes()
            assert live[0x310000:0x318000] == pb[0x310000:0x318000], f"{prev_name} touched Bank $62!"
            assert live[0x318000:0x320000] == pb[0x318000:0x320000], f"{prev_name} touched Bank $63!"

    # Custom collision table ($25:8090): $84 cleared to $000000, $83 ($A5:8502) & $74 ($A5:84A0) preserved
    def cc_ptr(buf: bytes, room: int) -> int:
        off = stage.PC_CC_ROOM_PTRS + room * 3
        return buf[off] | (buf[off + 1] << 8) | (buf[off + 2] << 16)

    assert cc_ptr(staged, 0x84) == 0x000000
    assert cc_ptr(staged, 0x83) == cc_ptr(live, 0x83) == 0xA58502
    assert cc_ptr(staged, 0x74) == cc_ptr(live, 0x74) == 0xA584A0

    # UnderworldTileTypes preview parity ($055 & $07C == $20 pit)
    assert staged[stage.PC_UW_TILE_TYPES + 0x55] == 0x20
    assert staged[stage.PC_UW_TILE_TYPES + 0x7C] == 0x20

    # All 6 staged rooms succeeded in-place
    assert set(report["room_edits"].keys()) == {"0x83", "0x74", "0x75", "0x76", "0x73", "0x84"}
    for rhex, entry in report["room_edits"].items():
        assert entry["write_status"] == "success", f"Room {rhex} did not stage cleanly"
        assert entry["sig_before"] != entry["sig_after"]
    assert report["custom_collision"]["room_0x84_cc_after"] == "$000000"
    assert report["custom_collision"]["room_0x83_cc_preserved"] == "$A58502"
    assert report["custom_collision"]["room_0x74_cc_preserved"] == "$A584A0"
