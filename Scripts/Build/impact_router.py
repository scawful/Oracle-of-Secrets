#!/usr/bin/env python3
"""Deterministic git-diff impact router for Oracle of Secrets verification.

Maps changed repository paths (from ``git diff --name-only <base>..HEAD`` plus
optional ``--include-dirty`` working tree changes, or explicit ``--paths``) into
a structured verification plan covering T0 static/topology gates, T1 unit and
compiled LakeSnes tests, T2 Mesen2 runtime scenes/scenarios, and T3 high-risk
shared-header / save-format escalation.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]

TIER_ORDER = {"T0": 0, "T1": 1, "T2": 2, "T3": 3}

SHARED_HEADERS = frozenset({
    "Core/ram.asm",
    "Core/symbols.asm",
    "Core/structs.asm",
    "Util/macros.asm",
    "Oracle_main.asm",
})

SHARED_SYSTEM_FILES = frozenset({
    "Core/sram.asm",
    "Core/patches.asm",
    "Config/feature_flags.asm",
    "Config/module_flags.asm",
    "Config/allocation_ownership.json",
})

SUBSYSTEM_PROFILES: dict[str, dict[str, Any]] = {
    "Masks": {
        "tier": "T2",
        "fast_asm_eligible": True,
        "t0_gates": [
            "Scripts/Build/verify_feature_flags.py",
            "Scripts/Build/check_intro_containment.py",
            "Scripts/Build/check_overworld_seams.py",
            "Scripts/Build/check_progression_graph.py",
            "Scripts/Build/check_tile_family_graph.py",
        ],
        "optional_t0_gates": [
            "Scripts/Build/check_world_topology.py",
        ],
        "t1_tests": [
            "Tests/test_mask_environment_palette_compiled.py",
            "Tests/test_minish_and_enemy_fixes.py",
            "Tests/test_startup_gbc_spawn.py",
            "Tests/test_zora_dispatch_and_palette.py",
            "Tests/test_zora_swim_dive.py",
            "Tests/test_horse_bush_trample.py",
            "Tests/test_horse_charge_compiled.py",
            "Tests/test_horse_overhaul_compiled.py",
            "Tests/test_horse_q319_compiled.py",
            "Tests/test_horse_vblank_budget.py",
            "Tests/test_korl_mount.py",
            "Tests/test_farore_playable.py",
            "Tests/test_wolfos_combat.py",
            "Tests/test_b68_hotfix_routines.py",
        ],
        "t2_scenes": [
            "Tests/suites/beta_smoke.json#vblank_deku_hover",
            "Tests/suites/beta_smoke.json#vblank_epona_ranch",
            "Tests/suites/beta_smoke.json#vblank_korl_quay",
            "Tests/suites/beta_smoke.json#soar_abyss_moosh",
            "Tests/suites/beta_smoke.json#sq_abyss_pre_farore",
            "Tests/suites/beta_smoke.json#sq_abyss_post_farore",
        ],
    },
    "Sprites": {
        "tier": "T2",
        "fast_asm_eligible": True,
        "t0_gates": [
            "Scripts/Validate/validate_sprite_registry.py",
            "Scripts/Build/check_sprite_sheet_compat.py",
            "Scripts/Build/check_sheet_reveal_safety.py",
        ],
        "t1_tests": [
            "Tests/test_sprite_registry.py",
            "Tests/test_tile16_sprite_guardrails.py",
            "Tests/test_custom_sprite_death_audit.py",
            "Tests/test_b68_hotfix_routines.py",
            "Tests/test_sprites_switchhook_sweep.py",
            "Tests/test_bosses_sfx_polish.py",
            "Tests/test_wolfos_combat.py",
            "Tests/test_hylian_guard.py",
            "Tests/test_deku_baba.py",
            "Tests/test_deku_polish.py",
            "Tests/test_dog_scrub_polish.py",
            "Tests/test_pig_moblin.py",
            "Tests/test_night_poe.py",
            "Tests/test_korok_polish.py",
            "Tests/test_wayward_living.py",
            "Tests/test_wayward_travelers.py",
            "Tests/test_toadstool_inhabitants.py",
            "Tests/test_workspace_npcs.py",
            "Tests/test_chain_chomp_opt.py",
            "Tests/test_darknut_weapon_geometry.py",
            "Tests/test_honeycomb_swarm.py",
            "Tests/test_lyra_sea_enemies.py",
            "Tests/test_runner_epona.py",
            "Tests/test_ranch_milk_compiled.py",
            "Tests/test_farore_d8_follow_compiled.py",
            "Tests/test_farore_d8_graphics_compiled.py",
            "Tests/test_farore_d8_presence_compiled.py",
            "Tests/test_farore_d8_stone_gate_compiled.py",
            "Tests/test_player2_suspension_compiled.py",
            "Tests/test_finale_boss_access.py",
            "Tests/test_finale_breach_pacing.py",
            "Tests/test_finale_ganon_credits.py",
            "Tests/test_dream_and_warp_fixes.py",
            "Tests/test_maple_event_sprite.py",
            "Tests/test_abyss_gbc_enemies.py",
            "Tests/test_abyss_gbc_minibosses.py",
            "Tests/test_abyss_gbc_npcs.py",
        ],
        "t2_scenes": [
            "Tests/suites/beta_smoke.json#wolfos_blue",
            "Tests/suites/beta_smoke.json#wolfos_grey",
            "Tests/suites/beta_smoke.json#wolfos_ice",
            "Tests/suites/beta_smoke.json#urchin_killable",
            "Tests/suites/beta_smoke.json#vblank_chain_chomp",
        ],
    },
    "Overworld": {
        "tier": "T2",
        "fast_asm_eligible": True,
        "t0_gates": [
            "Scripts/Build/check_intro_containment.py",
            "Scripts/Build/check_overworld_seams.py",
            "Scripts/Build/check_tile16_pins.py",
            "Scripts/Build/check_overlay_tile16.py",
            "Scripts/Build/check_sheet_reveal_safety.py",
            "Scripts/Build/check_sprite_sheet_compat.py",
            "Scripts/Build/check_progression_graph.py",
            "Scripts/Build/check_tile_family_graph.py",
            "Scripts/Build/check_topology_extensions.py",
        ],
        "optional_t0_gates": [
            "Scripts/Build/check_world_topology.py",
        ],
        "t1_tests": [
            "Tests/test_intro_containment.py",
            "Tests/test_special_ow_quality.py",
            "Tests/test_special_ow_transitions.py",
            "Tests/test_ow_grammar_checker.py",
            "Tests/test_tile16_sprite_guardrails.py",
            "Tests/test_kalyxo_boat_fixes.py",
            "Tests/test_liftables_palette.py",
            "Tests/test_magic_bean_network_compiled.py",
            "Tests/test_consumable_harvest.py",
            "Tests/test_consumable_islands_plan.py",
            "Tests/test_abyss_world_map.py",
            "Tests/test_hud_clock_12h.py",
            "Tests/test_webs_and_lilypads.py",
            "Tests/test_whirlpool_gfx_backdrop.py",
            "Tests/test_ferry_native_cache_contract.py",
            "Tests/test_eon_owl_crystal_compat.py",
            "Tests/test_finale_breach_pacing.py",
        ],
        "t2_scenes": [
            "Tests/suites/beta_smoke.json#warp_whirlpool_33_15",
            "Tests/suites/beta_smoke.json#soar_kalyxo",
            "Tests/suites/beta_smoke.json#soar_lyra",
            "Tests/suites/beta_smoke.json#sq_lw_link",
        ],
    },
    "Items": {
        "tier": "T2",
        "fast_asm_eligible": True,
        "t0_gates": [
            "Scripts/Build/verify_feature_flags.py",
        ],
        "t1_tests": [
            "Tests/test_item_bindings_compiled.py",
            "Tests/test_item_bindings_adapter_compiled.py",
            "Tests/test_xbind_extended_items_compiled.py",
            "Tests/test_items_cursor_memory.py",
            "Tests/test_bugfix_rod_menu_swords.py",
            "Tests/test_bombchu_receipt.py",
            "Tests/test_deku_stick.py",
            "Tests/test_feather_flip.py",
            "Tests/test_fire_burn_bushes.py",
            "Tests/test_gust_jar_garo_glide.py",
            "Tests/test_heavy_sword_hurricane.py",
            "Tests/test_hook_swap_brothers.py",
            "Tests/test_mirror_shield_palette.py",
            "Tests/test_portal_warp_context.py",
            "Tests/test_sfx_ocarina_hotfixes.py",
            "Tests/test_sky_watch_log_compiled.py",
            "Tests/test_special_soaring_compiled.py",
            "Tests/test_tap_roll.py",
            "Tests/test_windmill_shields.py",
            "Tests/test_abyss_gbc_items_fx.py",
        ],
        "t2_scenes": [
            "Scripts/Agents/scenes/bombchu_d3_58.json",
            "Tests/suites/beta_smoke.json#rod_after_equipment",
            "Tests/suites/beta_smoke.json#sword_lv4_goronblade",
        ],
    },
    "Menu": {
        "tier": "T2",
        "fast_asm_eligible": True,
        "t0_gates": [
            "Scripts/Build/verify_feature_flags.py",
        ],
        "t1_tests": [
            "Tests/test_menu_map_input_routing.py",
            "Tests/test_menu_v5_overhaul.py",
            "Tests/test_equipment_cell_tables.py",
            "Tests/test_equipment_menu_sfx.py",
            "Tests/test_minimap_special_names.py",
            "Tests/test_hud_clock_12h.py",
            "Tests/test_bugfix_rod_menu_swords.py",
            "Tests/test_quest_essence_layout.py",
            "Tests/test_essence_count_contract.py",
            "Tests/test_map_supplies.py",
            "Tests/test_minigame_prizes.py",
            "Tests/test_perf_tier1_blackbars.py",
        ],
        "t2_scenes": [
            "Scripts/Agents/scenes/menu_tour.json",
            "Tests/suites/beta_smoke.json#rod_after_equipment",
        ],
    },
    "Dungeons": {
        "tier": "T2",
        "fast_asm_eligible": True,
        "t0_gates": [
            "Scripts/Generate/validate_custom_collision_source.py",
            "Scripts/Validate/validate_minecart_starts.py",
            "Scripts/Build/check_zscream_overlap.py",
        ],
        "t1_tests": [
            "Tests/test_abyss_gbc_interiors.py",
            "Tests/test_abyss_gbc_wall_profiles.py",
            "Tests/test_beta1_intro_doors_polish.py",
            "Tests/test_cart_shutter_local.py",
            "Tests/test_cart_shutter_native_fixture.py",
            "Tests/test_d6_chu_gate_97_compiled.py",
            "Tests/test_d6_goron_walls.py",
            "Tests/test_d8_fractured_spire_proposal.py",
            "Tests/test_d8_normal_link_compiled.py",
            "Tests/test_door_surrounds.py",
            "Tests/test_dungeon_contact_translator.py",
            "Tests/test_dungeon_doorways.py",
            "Tests/test_dungeon_gfx_wkpm.py",
            "Tests/test_dungeon_layout_preflight.py",
            "Tests/test_glacia_estate_house_polish.py",
            "Tests/test_goron97_drag_binding.py",
            "Tests/test_goron97_intraroom_reconstruction.py",
            "Tests/test_mc_dungeon_kit.py",
            "Tests/test_minecart_follower_retirement.py",
            "Tests/test_minecart_speed_seating.py",
            "Tests/test_pot_item_bank_migration.py",
            "Tests/test_seashore_temple_collision.py",
            "Tests/test_sky_d8_award_contract.py",
            "Tests/test_sky_d8_room_writer.py",
            "Tests/test_sky_room_sky_fixes.py",
            "Tests/test_sky_somaria_lesson.py",
            "Tests/test_sky_tower_backdrop.py",
            "Tests/test_somaria_native_fixture.py",
            "Tests/test_somaria_offscreen_retention.py",
            "Tests/test_somaria_socket_door.py",
        ],
        "t2_scenes": [
            "Tests/suites/beta_smoke.json#ent_d1_grotto",
            "Tests/suites/beta_smoke.json#ent_d2_tail",
            "Tests/suites/beta_smoke.json#ent_d4_zora",
            "Tests/suites/beta_smoke.json#ent_d5_glacia",
            "Tests/suites/beta_smoke.json#ent_d6_goron",
            "Tests/suites/beta_smoke.json#ent_d7_dragon",
            "Tests/suites/beta_smoke.json#ent_d8_fortress",
            "Tests/suites/beta_smoke.json#ent_d8_sky",
        ],
    },
    "Music": {
        "tier": "T1",
        "fast_asm_eligible": True,
        "t0_gates": [
            "Scripts/Build/check_bank_overlap.py",
        ],
        "t1_tests": [
            "Tests/test_music_mix.py",
        ],
        "t2_scenes": [],
    },
    "Core": {
        "tier": "T2",
        "fast_asm_eligible": True,
        "t0_gates": [
            "Scripts/Build/verify_feature_flags.py",
            "Scripts/Generate/validate_expanded_message_source.py",
            "Scripts/Build/check_intro_containment.py",
            "Scripts/Build/check_progression_graph.py",
        ],
        "t1_tests": [
            "Tests/test_startup_gbc_spawn.py",
            "Tests/test_beta1_intro_doors_polish.py",
            "Tests/test_beta1_temp_unlocks.py",
            "Tests/test_b68_hotfix_routines.py",
            "Tests/test_dream_and_warp_fixes.py",
            "Tests/test_quest_essence_layout.py",
            "Tests/test_essence_count_contract.py",
            "Tests/test_sfx_ocarina_hotfixes.py",
            "Tests/test_finale_boss_access.py",
            "Tests/test_finale_breach_pacing.py",
            "Tests/test_finale_ganon_credits.py",
            "Tests/test_intro_containment.py",
            "Tests/test_early_game_intro_fixes.py",
        ],
        "t2_scenes": [
            "Tests/suites/beta_smoke.json#dlg_boot_intro_box",
            "Tests/suites/beta_smoke.json#sq_lw_link",
            "Tests/native/intro_smoke.json#intro_beach_to_village_mosaic_gs0",
            "Tests/native/intro_smoke.json#intro_impa_beach_spawn",
            "Tests/native/intro_smoke.json#intro_impa_beach_talk_joins_follower",
            "Tests/native/intro_smoke.json#intro_impa_post_talk_revive_retains_follower",
            "Tests/native/intro_smoke.json#intro_links_house_open_gs0",
            "Tests/native/intro_smoke.json#intro_village_music_and_doors_locked_gs0",
            "Tests/native/intro_smoke.json#intro_fd_north_stair_gated_gs0",
            "Tests/native/intro_smoke.json#intro_village_hole_80_checkpoint",
        ],
    },
    "Data/graphics": {
        "tier": "T1",
        "fast_asm_eligible": True,
        "t0_gates": [
            "Scripts/Build/check_sheet_reveal_safety.py",
            "Scripts/Build/check_sprite_sheet_compat.py",
        ],
        "t1_tests": [
            "Tests/test_yaze_editable_art.py",
            "Tests/test_link_and_deku_sheets.py",
            "Tests/test_fly_daynight_spritesheet.py",
            "Tests/test_interior_furniture_gfx.py",
            "Tests/test_mirror_shield_palette.py",
            "Tests/test_zora_dispatch_and_palette.py",
            "Tests/test_dungeon_gfx_wkpm.py",
            "Tests/test_render_review_sheet.py",
        ],
        "t2_scenes": [],
    },
}


def _dedupe_ordered(items: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _max_tier(current: str, candidate: str) -> str:
    return candidate if TIER_ORDER[candidate] > TIER_ORDER[current] else current


def _verify_reference_exists(ref: str, repo_root: Path) -> bool:
    file_part = ref.split("#", 1)[0]
    target = repo_root / file_part
    if not target.is_file():
        return False
    if "#" in ref and target.suffix == ".json":
        scenario_id = ref.split("#", 1)[1]
        try:
            doc = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        scenarios = doc.get("scenarios")
        if isinstance(scenarios, list):
            return any(isinstance(item, dict) and item.get("id") == scenario_id for item in scenarios)
    return True


def collect_changed_paths(
    repo_root: Path = REPO_ROOT,
    *,
    base: str = "HEAD~1",
    head: str = "HEAD",
    include_dirty: bool = False,
) -> list[str]:
    """Collect normalized changed relative paths from git diff and optional working tree."""
    paths: set[str] = set()
    diff_spec = f"{base}..{head}" if head else base
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "diff", "--name-only", diff_spec],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"git diff --name-only {diff_spec} failed (rc={proc.returncode}): {proc.stderr.strip()}"
        )
    for line in proc.stdout.splitlines():
        cleaned = line.strip().replace("\\", "/")
        if cleaned:
            paths.add(cleaned)

    if include_dirty:
        dirty_cmds = [
            ["git", "-C", str(repo_root), "diff", "--name-only"],
            ["git", "-C", str(repo_root), "diff", "--name-only", "--cached"],
            ["git", "-C", str(repo_root), "ls-files", "--others", "--exclude-standard"],
        ]
        for cmd in dirty_cmds:
            dproc = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if dproc.returncode != 0:
                raise RuntimeError(f"{' '.join(cmd)} failed: {dproc.stderr.strip()}")
            for line in dproc.stdout.splitlines():
                cleaned = line.strip().replace("\\", "/")
                if cleaned:
                    paths.add(cleaned)

    return sorted(paths)


def _is_doc_path(norm: str) -> bool:
    if norm.startswith(("Docs/", "Data/planning/")):
        return True
    if "/" not in norm and norm.endswith((".md", ".txt", ".org")):
        return True
    return norm in ("AGENTS.md", "CLAUDE.md", "README.md", "Z3CLI.md")


def _all_subsystem_fanout(repo_root: Path) -> tuple[list[str], list[str], list[str]]:
    gates: list[str] = []
    tests: list[str] = []
    scenes: list[str] = []
    for name, profile in SUBSYSTEM_PROFILES.items():
        gates.extend(profile.get("t0_gates", []))
        for opt in profile.get("optional_t0_gates", []):
            if (repo_root / opt).is_file():
                gates.append(opt)
        tests.extend(profile.get("t1_tests", []))
        if name != "Core":
            scenes.extend(profile.get("t2_scenes", []))
    gates.extend([
        "Scripts/Build/check_zscream_overlap.py",
        "Scripts/Build/check_bank_overlap.py",
        "Scripts/Build/bank_headroom.py",
    ])
    return _dedupe_ordered(gates), _dedupe_ordered(tests), _dedupe_ordered(scenes)


def route_paths(
    changed_paths: Sequence[str],
    *,
    repo_root: Path = REPO_ROOT,
    base: str = "HEAD~1",
    validate_paths: bool = True,
) -> dict[str, Any]:
    """Map changed repository paths into a structured verification plan."""
    repo_root = repo_root.resolve()
    normalized = sorted({p.strip().replace("\\", "/").lstrip("./") for p in changed_paths if p.strip()})

    tier = "T0"
    reasons: list[str] = []
    t0_gates: list[str] = []
    t1_tests: list[str] = []
    t2_scenes: list[str] = []
    categories: list[str] = []
    shared_header_fanout = False
    asm_touched = False
    fast_asm_blocked = False

    if not normalized:
        reasons.append("No changed files detected; defaulting to T0 static baseline.")
    else:
        for path in normalized:
            if path in SHARED_HEADERS or path in SHARED_SYSTEM_FILES:
                shared_header_fanout = True
                asm_touched = True
                fast_asm_blocked = True
                tier = _max_tier(tier, "T3")
                categories.append("SharedCore")
                reasons.append(
                    f"Shared header/system file {path} requires T3 escalation, full build, and broad subsystem fan-out"
                )
                fan_gates, fan_tests, fan_scenes = _all_subsystem_fanout(repo_root)
                t0_gates.extend(fan_gates)
                t1_tests.extend(fan_tests)
                t2_scenes.extend(fan_scenes)
                continue

            if _is_doc_path(path):
                categories.append("Docs")
                reasons.append(f"Documentation path {path} stays at T0")
                if path == "Docs/Technical/Sprite_Subtype_Catalog.md":
                    t0_gates.append("Scripts/Validate/validate_sprite_registry.py")
                continue

            if path.startswith("Tests/"):
                categories.append("Tests")
                tier = _max_tier(tier, "T1")
                if path.endswith(".py") and (repo_root / path).is_file():
                    if path.startswith("Tests/test_") or Path(path).name.startswith(("d3_", "d4_")):
                        t1_tests.append(path)
                if path in ("Tests/_lakesnes_cache.py", "Tests/run_fast_tests.py"):
                    t1_tests.append("Tests/test_lakesnes_cache.py")
                if path.startswith(("Tests/suites/", "Tests/smoke/", "Tests/regression/", "Tests/native/")) or path == "Tests/manifest.json":
                    t1_tests.append("Tests/test_suite_runner.py")
                    if path == "Tests/native/beta1_gauntlet.py":
                        t1_tests.append("Tests/test_beta1_gauntlet.py")
                reasons.append(f"Test asset {path} triggers T1 targeted test run")
                continue

            if path.startswith("Scripts/"):
                categories.append("Scripts")
                tier = _max_tier(tier, "T1")
                if path in (
                    "Scripts/Build/build_rom.sh",
                    "Scripts/Build/build_checks.sh",
                    "Scripts/Build/build_receipt.py",
                    "Scripts/Build/package_beta_bps.py",
                    "Scripts/Generate/generate_hack_manifest.py",
                    "Scripts/Generate/generate_hooks_json.py",
                    "Scripts/Generate/export_symbols.py",
                ):
                    fast_asm_blocked = True
                    t0_gates.append("Scripts/Build/verify_feature_flags.py")
                    t1_tests.extend([
                        "Tests/test_verify_dag.py",
                        "Scripts/Build/tests/test_build_pipeline_receipt.py",
                        "Scripts/Build/tests/test_build_verification.py",
                        "Scripts/Build/tests/test_build_receipt.py",
                    ])
                    reasons.append(f"Build/release script {path} triggers build verification suite (full build required)")
                elif path.startswith("Scripts/Build/"):
                    t0_gates.append("Scripts/Build/verify_feature_flags.py")
                    t1_tests.extend([
                        "Tests/test_verify_dag.py",
                        "Scripts/Build/tests/test_build_verification.py",
                    ])
                    if path == "Scripts/Build/check_world_topology.py":
                        t1_tests.append("Tests/test_world_topology.py")
                    reasons.append(f"Build script {path} triggers T1 build tests")
                elif path.startswith("Scripts/Agents/"):
                    t1_tests.extend([
                        "Tests/test_heavy_lock.py",
                        "Tests/test_mesen_turbo.py",
                        "Tests/test_scene_director.py",
                        "Tests/test_suite_runner.py",
                        "Tests/test_proof_audit.py",
                        "Tests/test_beta1_gauntlet.py",
                    ])
                    reasons.append(f"Agent runner script {path} triggers T1 agent/runner tests")
                elif path.startswith("Scripts/Workflows/"):
                    t1_tests.append("Tests/test_hillclimb_workflows.py")
                    reasons.append(f"Workflow script {path} triggers T1 hillclimb workflow tests")
                elif path.startswith("Scripts/Generate/"):
                    t0_gates.extend([
                        "Scripts/Generate/validate_expanded_message_source.py",
                        "Scripts/Generate/validate_custom_collision_source.py",
                    ])
                    t1_tests.extend([
                        "Tests/test_yaze_editable_art.py",
                        "Tests/test_render_review_sheet.py",
                        "Tests/test_sky_d8_room_writer.py",
                    ])
                    reasons.append(f"Generator script {path} triggers T1 source-contract and art tests")
                elif path.startswith("Scripts/Validate/"):
                    t0_gates.append("Scripts/Validate/validate_sprite_registry.py")
                    t1_tests.extend([
                        "Tests/test_sprite_registry.py",
                        "Tests/test_suite_runner.py",
                    ])
                    reasons.append(f"Validator script {path} triggers T1 validator tests")
                elif path.startswith("Scripts/Rooms/"):
                    t1_tests.extend([
                        "Tests/test_dungeon_contact_translator.py",
                        "Tests/test_seashore_temple_collision.py",
                        "Tests/test_mc_dungeon_kit.py",
                    ])
                    reasons.append(f"Room script {path} triggers T1 dungeon room tests")
                else:
                    t1_tests.extend([
                        "Tests/test_verify_dag.py",
                        "Tests/test_suite_runner.py",
                    ])
                    reasons.append(f"Script {path} triggers T1 script sanity tests")
                continue

            matched_subsystem = None
            for prefix in ("Data/graphics", "Masks", "Sprites", "Overworld", "Items", "Menu", "Dungeons", "Music", "Core"):
                if path.startswith(prefix + "/") or path == prefix:
                    matched_subsystem = prefix
                    break

            if matched_subsystem is not None:
                profile = SUBSYSTEM_PROFILES[matched_subsystem]
                categories.append(matched_subsystem)
                asm_touched = True
                tier = _max_tier(tier, profile["tier"])
                t0_gates.extend(profile.get("t0_gates", []))
                for opt in profile.get("optional_t0_gates", []):
                    if (repo_root / opt).is_file():
                        t0_gates.append(opt)
                t1_tests.extend(profile.get("t1_tests", []))
                t2_scenes.extend(profile.get("t2_scenes", []))
                reasons.append(f"{matched_subsystem} file {path} routed to {profile['tier']}")
                if matched_subsystem == "Core" and path.startswith("Core/sprite_"):
                    spr = SUBSYSTEM_PROFILES["Sprites"]
                    t0_gates.extend(spr["t0_gates"])
                    t1_tests.extend(spr["t1_tests"])
                    reasons.append(f"Core sprite table/macro {path} fans out to Sprites suite")
                continue

            if path.startswith("Data/"):
                categories.append("Data")
                asm_touched = True
                tier = _max_tier(tier, "T1")
                if "dialogue" in path or "message" in path:
                    t0_gates.append("Scripts/Generate/validate_expanded_message_source.py")
                if "collision" in path or "room_state" in path:
                    t0_gates.append("Scripts/Generate/validate_custom_collision_source.py")
                    t0_gates.append("Scripts/QA/prewalk.py")
                    tier = _max_tier(tier, "T2")
                    t1_tests.append("Tests/test_dungeon_contact_translator.py")
                elif path.startswith(("Data/Rooms/", "Data/dungeons/", "Data/routes/")):
                    t0_gates.append("Scripts/QA/prewalk.py")
                if "tile16" in path or "overworld" in path or "location_registry" in path:
                    t0_gates.extend([
                        "Scripts/Build/check_tile16_pins.py",
                        "Scripts/Build/check_overlay_tile16.py",
                        "Scripts/Build/check_tile_family_graph.py",
                    ])
                    tier = _max_tier(tier, "T2")
                    t1_tests.append("Tests/test_tile16_sprite_guardrails.py")
                if "progression_graph" in path or "dungeon_metadata" in path:
                    t0_gates.append("Scripts/Build/check_progression_graph.py")
                if "tile_family_graph" in path:
                    t0_gates.append("Scripts/Build/check_tile_family_graph.py")
                if "sprite_catalog" in path:
                    t0_gates.append("Scripts/Validate/validate_sprite_registry.py")
                    t1_tests.append("Tests/test_sprite_registry.py")
                reasons.append(f"Data asset {path} triggers T0 contract gates and targeted T1 checks")
                continue

            # Conservative fallback for unknown non-doc files (Config/, root configs, etc.)
            categories.append("Other")
            tier = _max_tier(tier, "T1")
            fast_asm_blocked = True
            t0_gates.append("Scripts/Build/verify_feature_flags.py")
            t1_tests.append("Tests/test_suite_runner.py")
            reasons.append(f"Unmapped non-doc file {path} conservatively routed to T1")

    optional_extension_gates = {
        "Scripts/Build/check_progression_graph.py",
        "Scripts/Build/check_tile_family_graph.py",
        "Scripts/Build/check_topology_extensions.py",
    }
    if repo_root.resolve() != REPO_ROOT.resolve():
        t0_gates = [
            g for g in t0_gates
            if g not in optional_extension_gates or _verify_reference_exists(g, repo_root)
        ]

    t0_gates = _dedupe_ordered(t0_gates)
    t1_tests = _dedupe_ordered(t1_tests)
    t2_scenes = _dedupe_ordered(t2_scenes)
    reasons = _dedupe_ordered(reasons)
    categories = _dedupe_ordered(categories)

    missing_references: list[str] = []
    if validate_paths:
        for collection in (t0_gates, t1_tests, t2_scenes):
            for ref in collection:
                if not _verify_reference_exists(ref, repo_root):
                    missing_references.append(ref)
        if missing_references:
            raise FileNotFoundError(
                f"impact_router referenced missing repo path(s): {', '.join(missing_references)}"
            )

    # fast_asm is eligible only when ASM/graphics build is warranted and no
    # shared header / save format / build-manifest infrastructure changed.
    fast_asm_eligible = bool(asm_touched and not fast_asm_blocked and tier in ("T1", "T2"))

    return {
        "schema_version": 1,
        "base": base,
        "changed_files": normalized,
        "categories": categories,
        "tier": tier,
        "reasons": reasons,
        "t0_gates": t0_gates,
        "t1_tests": t1_tests,
        "t2_scenes": t2_scenes,
        "fast_asm_eligible": fast_asm_eligible,
        "shared_header_fanout": shared_header_fanout,
        "missing_references": missing_references,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="HEAD~1", help="Git base ref for diff (default: HEAD~1)")
    parser.add_argument("--head", default="HEAD", help="Git head ref for diff (default: HEAD)")
    parser.add_argument("--include-dirty", action="store_true", help="Include uncommitted/untracked working tree changes")
    parser.add_argument("--paths", nargs="*", help="Explicit changed paths instead of git diff")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="Repository root (default: auto)")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON plan")
    args = parser.parse_args(argv)

    repo_root = args.root.resolve()
    try:
        if args.paths is not None:
            changed = list(args.paths)
        else:
            changed = collect_changed_paths(
                repo_root,
                base=args.base,
                head=args.head,
                include_dirty=args.include_dirty,
            )
        plan = route_paths(changed, repo_root=repo_root, base=args.base)
    except (OSError, RuntimeError, FileNotFoundError) as exc:
        print(f"impact_router: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(plan, indent=2))
    else:
        print(f"Tier: {plan['tier']} | fast_asm_eligible={plan['fast_asm_eligible']} | changed={len(plan['changed_files'])}")
        for reason in plan["reasons"]:
            print(f"  - {reason}")
        print(f"T0 gates ({len(plan['t0_gates'])}): {', '.join(plan['t0_gates']) or 'none'}")
        print(f"T1 tests ({len(plan['t1_tests'])}): {', '.join(plan['t1_tests']) or 'none'}")
        print(f"T2 scenes ({len(plan['t2_scenes'])}): {', '.join(plan['t2_scenes']) or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
