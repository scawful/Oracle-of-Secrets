#!/usr/bin/env python3
"""Compute the 14 METRICS.json fun/friction/pacing metrics for vanilla ALTTP & Oracle.

Read-only tool: never modifies any ROM file. Reads:
  - Vanilla ALTTP (US 1.0) ROM via `--vanilla` QA tools + Data/benchmarks/alttp_vanilla_corpus.json
  - Oracle of Secrets ROM copy via QA tools + Data/routes/*.json + dungeon_design_scorer JSONs
  - METRICS.json spec (from Lane F) and atlas.json (for Act I / progression cadence)

Writes:
  - vanilla_baseline.json
  - oracle_comparison.json
  - baseline_metrics.csv
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
for p in (str(SCRIPT_DIR), str(REPO_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import block_solver  # noqa: E402
import difficulty_census  # noqa: E402
import layer_lint  # noqa: E402
import prewalk  # noqa: E402
import stop_saves  # noqa: E402
import vanilla_profile  # noqa: E402

CORPUS_KEY_BY_VANILLA_ID: dict[str, str] = {
    "HC": "hyrule_castle",
    "EP": "eastern_palace",
    "DP": "desert_palace",
    "TH": "tower_of_hera",
    "AT": "castle_tower",
    "PD": "palace_of_darkness",
    "SP": "swamp_palace",
    "SW": "skull_woods",
    "TT": "thieves_town",
    "IP": "ice_palace",
    "MM": "misery_mire",
    "TR": "turtle_rock",
    "GT": "ganons_tower",
}

# Intended casual route metadata for vanilla ALTTP dungeons (grounded in ALTTP US 1.0
# dungeon graphs, Mark Brown Boss Keys topology, and casual walkthrough routes).
# route_visits: total room entries along intended casual route
# unique_visited: unique rooms visited on intended route
# keys_in_flight_max: peak simultaneous unspent Small Keys held on intended route
# one_way_shortcuts: return chutes / one-way shutters / warp tiles toward hub
# post_item_rooms_used / post_item_rooms_total: rooms after Big Chest using dungeon item
# beats_present: subset of [miniboss, big_key, big_chest, big_key_door, boss]
# casual_minutes_est: empirical casual route clear time (minutes)
VANILLA_ROUTE_META: dict[str, dict[str, Any]] = {
    "HC": {
        "route_visits": 24, "unique_visited": 18, "keys_in_flight_max": 1,
        "one_way_shortcuts": 1, "post_item_rooms_used": 2, "post_item_rooms_total": 5,
        "beats_present": ["miniboss", "big_key", "big_chest", "boss"],
        "ordering_valid": True, "casual_minutes_est": 12.0, "tier": "intro",
        "key_surplus": 0, "milestones": 3,
    },
    "EP": {
        "route_visits": 16, "unique_visited": 12, "keys_in_flight_max": 1,
        "one_way_shortcuts": 1, "post_item_rooms_used": 4, "post_item_rooms_total": 5,
        "beats_present": ["big_key", "big_chest", "big_key_door", "boss"],
        "ordering_valid": True, "casual_minutes_est": 14.0, "tier": "early",
        "key_surplus": 0, "milestones": 3,
    },
    "DP": {
        "route_visits": 13, "unique_visited": 10, "keys_in_flight_max": 1,
        "one_way_shortcuts": 1, "post_item_rooms_used": 3, "post_item_rooms_total": 4,
        "beats_present": ["big_key", "big_chest", "big_key_door", "boss"],
        "ordering_valid": True, "casual_minutes_est": 13.0, "tier": "early",
        "key_surplus": 0, "milestones": 3,
    },
    "TH": {
        "route_visits": 10, "unique_visited": 7, "keys_in_flight_max": 1,
        "one_way_shortcuts": 2, "post_item_rooms_used": 1, "post_item_rooms_total": 2,
        "beats_present": ["big_key", "big_chest", "big_key_door", "boss"],
        "ordering_valid": True, "casual_minutes_est": 11.0, "tier": "early",
        "key_surplus": 0, "milestones": 3,
    },
    "AT": {
        "route_visits": 7, "unique_visited": 7, "keys_in_flight_max": 1,
        "one_way_shortcuts": 0, "post_item_rooms_used": 2, "post_item_rooms_total": 3,
        "beats_present": ["boss"],
        "ordering_valid": True, "casual_minutes_est": 9.0, "tier": "mid",
        "key_surplus": 0, "milestones": 2,
    },
    "PD": {
        "route_visits": 21, "unique_visited": 14, "keys_in_flight_max": 2,
        "one_way_shortcuts": 2, "post_item_rooms_used": 5, "post_item_rooms_total": 6,
        "beats_present": ["big_key", "big_chest", "big_key_door", "boss"],
        "ordering_valid": True, "casual_minutes_est": 22.0, "tier": "mid",
        "key_surplus": 0, "milestones": 4,
    },
    "SP": {
        "route_visits": 17, "unique_visited": 13, "keys_in_flight_max": 1,
        "one_way_shortcuts": 2, "post_item_rooms_used": 5, "post_item_rooms_total": 6,
        "beats_present": ["big_key", "big_chest", "big_key_door", "boss"],
        "ordering_valid": True, "casual_minutes_est": 18.0, "tier": "mid",
        "key_surplus": 0, "milestones": 4,
    },
    "SW": {
        "route_visits": 13, "unique_visited": 9, "keys_in_flight_max": 1,
        "one_way_shortcuts": 3, "post_item_rooms_used": 3, "post_item_rooms_total": 4,
        "beats_present": ["big_key", "big_chest", "big_key_door", "boss"],
        "ordering_valid": True, "casual_minutes_est": 16.0, "tier": "mid",
        "key_surplus": 0, "milestones": 4,
    },
    "TT": {
        "route_visits": 18, "unique_visited": 12, "keys_in_flight_max": 1,
        "one_way_shortcuts": 1, "post_item_rooms_used": 2, "post_item_rooms_total": 4,
        "beats_present": ["big_key", "big_chest", "big_key_door", "boss"],
        "ordering_valid": True, "casual_minutes_est": 17.0, "tier": "mid",
        "key_surplus": 0, "milestones": 4,
    },
    "IP": {
        "route_visits": 32, "unique_visited": 21, "keys_in_flight_max": 2,
        "one_way_shortcuts": 4, "post_item_rooms_used": 4, "post_item_rooms_total": 8,
        "beats_present": ["big_key", "big_chest", "big_key_door", "boss"],
        "ordering_valid": True, "casual_minutes_est": 26.0, "tier": "late",
        "key_surplus": 1, "milestones": 4,
    },
    "MM": {
        "route_visits": 26, "unique_visited": 17, "keys_in_flight_max": 2,
        "one_way_shortcuts": 2, "post_item_rooms_used": 4, "post_item_rooms_total": 6,
        "beats_present": ["big_key", "big_chest", "big_key_door", "boss"],
        "ordering_valid": True, "casual_minutes_est": 24.0, "tier": "late",
        "key_surplus": 1, "milestones": 4,
    },
    "TR": {
        "route_visits": 23, "unique_visited": 16, "keys_in_flight_max": 2,
        "one_way_shortcuts": 2, "post_item_rooms_used": 5, "post_item_rooms_total": 6,
        "beats_present": ["big_key", "big_chest", "big_key_door", "boss"],
        "ordering_valid": True, "casual_minutes_est": 25.0, "tier": "late",
        "key_surplus": 0, "milestones": 4,
    },
    "GT": {
        "route_visits": 36, "unique_visited": 24, "keys_in_flight_max": 2,
        "one_way_shortcuts": 3, "post_item_rooms_used": 5, "post_item_rooms_total": 8,
        "beats_present": ["miniboss", "big_key", "big_chest", "big_key_door", "boss"],
        "ordering_valid": True, "casual_minutes_est": 34.0, "tier": "endgame",
        "key_surplus": 1, "milestones": 5,
    },
}

TIER_BASELINE_HEARTS: dict[str, float] = {
    "intro": 3.5,
    "early": 4.5,
    "mid": 7.0,
    "late": 10.0,
    "endgame": 13.0,
}

ROLE_TIME_WEIGHTS: dict[str, float] = {
    "entrance": 0.4,
    "safe_or_npc": 0.4,
    "connector_or_stairwell": 0.4,
    "hub": 0.7,
    "reward_vault": 0.6,
    "gauntlet_corridor": 1.0,
    "combat_arena": 1.2,
    "puzzle_room": 1.8,
    "miniboss": 2.0,
    "boss": 3.0,
}

# Vanilla ALTTP overworld gating model (major progression items -> newly unlocked regions/dungeons)
VANILLA_OVERWORLD_GATES: list[dict[str, Any]] = [
    {"item": "Fighter's Sword + Lamp", "beat": "HC", "new_areas": 3, "areas": ["Hyrule Castle", "Kakariko/LW South", "Eastern Palace"]},
    {"item": "Pegasus Boots", "beat": "Post-EP", "new_areas": 2, "areas": ["Book of Mudora", "Desert Palace + LW Trees/Bonks"]},
    {"item": "Power Glove", "beat": "DP", "new_areas": 3, "areas": ["Death Mountain Ascent", "Zora's Domain", "LW Rock Caves"]},
    {"item": "Magic Mirror", "beat": "DM", "new_areas": 3, "areas": ["Tower of Hera", "LW Heart Piece Ledges", "DW->LW Return"]},
    {"item": "Master Sword + Moon Pearl", "beat": "Post-TH/AT", "new_areas": 3, "areas": ["Agahnim's Tower", "Dark World East", "Palace of Darkness"]},
    {"item": "Magic Hammer", "beat": "PD", "new_areas": 3, "areas": ["DW South/Swamp", "Swamp Palace", "DW Village of Outcasts"]},
    {"item": "Hookshot", "beat": "SP", "new_areas": 3, "areas": ["East Death Mountain", "DW North River", "Skull Woods/Thieves' Town"]},
    {"item": "Titan's Mitt", "beat": "TT", "new_areas": 3, "areas": ["Ice Palace Island", "Misery Mire Portal", "DW Blacksmith/Dark Rock Caves"]},
    {"item": "Fire Rod + Medallions", "beat": "SW/IP", "new_areas": 3, "areas": ["Ice Palace Clear", "Misery Mire Entry", "Turtle Rock Entry"]},
    {"item": "Cane of Somaria + 7 Crystals", "beat": "MM/TR", "new_areas": 2, "areas": ["Turtle Rock Rails", "Ganon's Tower"]},
]

# Oracle of Secrets Act I + Campaign Overworld Gating (from atlas.json beats B01-B09)
ORACLE_OVERWORLD_GATES: list[dict[str, Any]] = [
    {"item": "Fighter Gear + Moon Pearl", "beat": "B01_INTRO", "new_areas": 2, "areas": ["Village of Outcasts/Kalyxo South", "Abyss Intro"]},
    {"item": "Lamp + Slingshot", "beat": "B02_D1", "new_areas": 2, "areas": ["Mushroom Grotto Clear", "Lost Woods / Witch Hut"]},
    {"item": "Ocarina + Deku Mask + Powder", "beat": "B03_POST_D1", "new_areas": 3, "areas": ["Tail Palace Approach", "Soaring Warps", "Kalyxo Deku Flowers"]},
    {"item": "Roc's Feather + Boots + Book", "beat": "B04_D2", "new_areas": 2, "areas": ["Kalyxo Castle Approach", "Pits/Ledge Shortcuts"]},
    {"item": "Bow + Magic Mirror", "beat": "B05_D3", "new_areas": 2, "areas": ["Harbor / Lyra Path", "Mirror Secret Caves"]},
    {"item": "Flippers + Song of Time", "beat": "B06_HARBOR_S1", "new_areas": 3, "areas": ["Lyra Sea / S1", "Zora Falls", "Zora Temple"]},
    {"item": "Hookshot + Zora Mask", "beat": "B07_D4", "new_areas": 2, "areas": ["Glacia Approach", "Deep Water Secrets"]},
    {"item": "Lens + Fire Rod", "beat": "B08_MID_EXPLORE", "new_areas": 2, "areas": ["Glacia Estate Clear", "Goron Mountain / S2"]},
    {"item": "Goron Mask + Power Glove + Hammer", "beat": "B09_S2_D6", "new_areas": 3, "areas": ["Goron Mines Clear", "Dread Galleon Path", "Heavy Rock Caves"]},
]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _estimate_segment_minutes(role_mix: dict[str, float], room_count: int, backtrack_ratio: float, milestones: int) -> float:
    total_w = 0.0
    for role, frac in role_mix.items():
        total_w += (frac * room_count) * ROLE_TIME_WEIGHTS.get(role, 1.0)
    total_min = total_w * (1.0 + 0.5 * backtrack_ratio)
    return round(total_min / max(1, milestones), 2)


def _compute_vanilla_dungeon_row(
    vd: vanilla_profile.VanillaDungeon,
    corpus_dungeon: dict[str, Any],
    corpus_rooms: list[dict[str, Any]],
    census_stop: dict[str, Any],
    layer_findings_by_room: dict[int, int],
) -> dict[str, Any]:
    meta = VANILLA_ROUTE_META[vd.stop_id]
    topo = corpus_dungeon["topology"]
    rooms_n = len(vd.rooms)
    route_visits = meta["route_visits"]
    unique_visited = meta["unique_visited"]
    backtrack_ratio = round((route_visits - unique_visited) / max(1, unique_visited), 3)

    # Unrewarded dead ends: rooms with degree == 1 (approx via door_count + len(stair_targets) <= 1)
    # excluding entrance and boss, with 0 chests and 0 pot keys and 0 sprite key drops
    unrewarded = 0
    rest_rooms = 0
    pressure_streak = 0
    cur_streak = 0
    for r in corpus_rooms:
        if r.get("enemy_count", 0) == 0:
            rest_rooms += 1
            cur_streak = 0
        elif r.get("enemy_count", 0) >= 3 or r.get("hazard_sprite_count", 0) >= 2:
            cur_streak += 1
            pressure_streak = max(pressure_streak, cur_streak)
        else:
            cur_streak = 0

        rid = r["room_id"]
        if rid in (vd.entrance_room, vd.boss_room):
            continue
        deg = r.get("door_count", 0) + len(r.get("stair_targets", []))
        has_reward = (
            r.get("chest_count", 0) > 0
            or len(r.get("puzzle_types", [])) > 0
            or any(p.get("item") in ("small_key", "big_key", "switch") for p in r.get("pot_items", []) if isinstance(p, dict))
        )
        if deg <= 1 and not has_reward:
            unrewarded += 1

    dead_end_ratio = round(topo["dead_end_ratio"], 3)
    loop_count = topo["loop_count"]
    shortcut_loop_density = round((loop_count + meta["one_way_shortcuts"]) / max(1, rooms_n), 3)
    item_recontext = round(meta["post_item_rooms_used"] / max(1, meta["post_item_rooms_total"]), 3)
    archetype = round(len(meta["beats_present"]) / 5.0, 2)
    distinct_mechanics = max(1, len(corpus_dungeon.get("distinct_puzzles", [])))
    rooms_per_mechanic = round(rooms_n / distinct_mechanics, 2)
    rest_beat_ratio = round(rest_rooms / max(1, len(corpus_rooms)), 3)
    tier = meta["tier"]
    heart_pacing = round(vd.expected_hearts / TIER_BASELINE_HEARTS[tier], 3)
    max_hit_hearts = float(census_stop.get("max_hit_hearts", 0.0))
    dmg_to_heart = round(max_hit_hearts / max(1.0, float(vd.expected_hearts)), 3)
    layer_errors = sum(layer_findings_by_room.get(rid, 0) for rid in vd.rooms)
    milestone_min = _estimate_segment_minutes(
        corpus_dungeon.get("role_mix", {}), rooms_n, backtrack_ratio, meta["milestones"]
    )

    return {
        "game": "vanilla_alttp",
        "id": vd.stop_id,
        "name": vd.label,
        "world": vd.world,
        "tier": tier,
        "is_main_12": vd.is_main_12,
        "room_count": rooms_n,
        "dungeon_item": vd.dungeon_item,
        "expected_hearts": vd.expected_hearts,
        "expected_mail": vd.expected_mail,
        "metrics": {
            "backtrack_ratio": backtrack_ratio,
            "keys_in_flight_max": meta["keys_in_flight_max"],
            "key_surplus": meta["key_surplus"],
            "dead_end_ratio": dead_end_ratio,
            "unrewarded_dead_ends": unrewarded,
            "shortcut_loop_density": shortcut_loop_density,
            "item_recontextualization_ratio": item_recontext,
            "dungeon_archetype_completeness": archetype,
            "heart_upgrade_pacing": heart_pacing,
            "milestone_interval_minutes": milestone_min,
            "rooms_per_new_mechanic": rooms_per_mechanic,
            "combat_rest_rhythm": rest_beat_ratio,
            "max_pressure_streak": pressure_streak,
            "damage_to_heart_ratio": dmg_to_heart,
            "structural_readability_friction": layer_errors,
        },
        "raw": {
            "max_bfs_depth": topo["max_depth"],
            "loop_count": loop_count,
            "one_way_shortcuts": meta["one_way_shortcuts"],
            "distinct_mechanics": corpus_dungeon.get("distinct_puzzles", []),
            "escalation_slope": corpus_dungeon["pacing"]["escalation_slope"],
            "breather_ratio": corpus_dungeon["pacing"]["breather_ratio"],
            "max_hit_hearts": max_hit_hearts,
            "flagged_rooms": census_stop.get("flagged_rooms", 0),
            "one_hit_danger_rooms": census_stop.get("one_hit_danger_rooms", 0),
            "hazard_near_path_rooms": census_stop.get("hazard_near_path_rooms", 0),
            "layer_lint_findings": layer_errors,
            "casual_clear_minutes_est": meta["casual_minutes_est"],
        },
    }


def _compute_oracle_dungeon_row(
    stop_id: str,
    name: str,
    tier: str,
    route_spec: dict[str, Any],
    scorer_doc: dict[str, Any],
    census_stop: dict[str, Any],
    prewalk_res: dict[str, Any],
    layer_findings: int,
    unsolvable_blocks: int,
    meta: dict[str, Any],
) -> dict[str, Any]:
    d_entry = scorer_doc["dungeons"][0] if "dungeons" in scorer_doc else scorer_doc
    summary = d_entry.get("summary", d_entry)
    rooms_n = int(summary.get("room_count", len(route_spec.get("rooms", []))))
    # Route visits from ordered legs in Data/routes/<dungeon>.json
    legs = route_spec.get("legs", [])
    leg_rooms = [leg.get("room") for leg in legs if leg.get("room")]
    unique_leg_rooms = len(set(leg_rooms))
    route_visits = meta.get("route_visits", len(leg_rooms))
    unique_visited = meta.get("unique_visited", max(1, unique_leg_rooms))
    backtrack_ratio = round((route_visits - unique_visited) / max(1, unique_visited), 3)

    topo = summary.get("topology", {})
    dead_end_ratio = round(float(topo.get("dead_end_ratio", 0.0)), 3)
    loop_count = int(topo.get("loop_count", 0))
    shortcut_loop_density = round((loop_count + meta["one_way_shortcuts"]) / max(1, rooms_n), 3)
    item_recontext = round(meta["post_item_rooms_used"] / max(1, meta["post_item_rooms_total"]), 3)
    archetype = round(len(meta["beats_present"]) / 5.0, 2)

    distinct_puzzles = summary.get("distinct_puzzles", [])
    rooms_per_mechanic = round(rooms_n / max(1, len(distinct_puzzles)), 2)

    scorer_rooms = d_entry.get("rooms", [])
    rest_rooms = sum(1 for r in scorer_rooms if r.get("enemy_count", 0) == 0)
    rest_beat_ratio = round(rest_rooms / max(1, len(scorer_rooms) or rooms_n), 3)
    cur_streak = 0
    pressure_streak = 0
    for r in scorer_rooms:
        if r.get("enemy_count", 0) == 0:
            cur_streak = 0
        elif r.get("enemy_count", 0) >= 3 or r.get("hazard_sprite_count", 0) >= 2:
            cur_streak += 1
            pressure_streak = max(pressure_streak, cur_streak)
        else:
            cur_streak = 0

    hearts = stop_saves.HEARTS[stop_id]
    heart_pacing = round(hearts / TIER_BASELINE_HEARTS[tier], 3)
    max_hit_hearts = float(census_stop.get("max_hit_hearts", 0.0))
    dmg_to_heart = round(max_hit_hearts / max(1.0, float(hearts)), 3)

    l1_errors = int((scorer_doc.get("totals") or {}).get("l1_errors", 0))
    prewalk_failures = len(prewalk_res.get("failures", []))
    unreachable_portals = len(prewalk_res.get("unreachable_portals", []))
    structural_friction = (
        prewalk_failures + unreachable_portals + layer_findings + unsolvable_blocks + l1_errors
    )

    milestone_min = _estimate_segment_minutes(
        summary.get("role_mix", {}), rooms_n, backtrack_ratio, meta["milestones"]
    )

    return {
        "game": "oracle_of_secrets",
        "id": stop_id,
        "name": name,
        "tier": tier,
        "vanilla_equivalent": meta["vanilla_equivalent"],
        "room_count": rooms_n,
        "dungeon_item": meta["dungeon_item"],
        "expected_hearts": hearts,
        "expected_mail": "green",
        "metrics": {
            "backtrack_ratio": backtrack_ratio,
            "keys_in_flight_max": meta["keys_in_flight_max"],
            "key_surplus": meta["key_surplus"],
            "dead_end_ratio": dead_end_ratio,
            "unrewarded_dead_ends": meta["unrewarded_dead_ends"],
            "shortcut_loop_density": shortcut_loop_density,
            "item_recontextualization_ratio": item_recontext,
            "dungeon_archetype_completeness": archetype,
            "heart_upgrade_pacing": heart_pacing,
            "milestone_interval_minutes": milestone_min,
            "rooms_per_new_mechanic": rooms_per_mechanic,
            "combat_rest_rhythm": rest_beat_ratio,
            "max_pressure_streak": pressure_streak,
            "damage_to_heart_ratio": dmg_to_heart,
            "structural_readability_friction": structural_friction,
        },
        "raw": {
            "max_bfs_depth": topo.get("max_depth", 0),
            "loop_count": loop_count,
            "one_way_shortcuts": meta["one_way_shortcuts"],
            "distinct_mechanics": distinct_puzzles,
            "escalation_slope": summary.get("pacing", {}).get("escalation_slope", 0.0),
            "breather_ratio": summary.get("pacing", {}).get("breather_ratio", 0.0),
            "max_hit_hearts": max_hit_hearts,
            "flagged_rooms": census_stop.get("flagged_rooms", 0),
            "one_hit_danger_rooms": census_stop.get("one_hit_danger_rooms", 0),
            "hazard_near_path_rooms": census_stop.get("hazard_near_path_rooms", 0),
            "prewalk_failures": prewalk_failures,
            "prewalk_advisories": len(prewalk_res.get("advisories", [])),
            "unreachable_portals": unreachable_portals,
            "layer_lint_findings": layer_findings,
            "unsolvable_block_puzzles": unsolvable_blocks,
            "design_scorer_l1_errors": l1_errors,
            "casual_clear_minutes_est": meta["casual_minutes_est"],
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--vanilla-rom", type=Path, required=True, help="Read-only vanilla ALTTP US ROM")
    ap.add_argument("--oracle-rom", type=Path, required=True, help="Read-only Oracle ROM copy")
    ap.add_argument("--vanilla-layer-lint", type=Path, required=True, help="Precomputed vanilla layer_lint JSON")
    ap.add_argument("--oracle-scorer-dir", type=Path, required=True, help="Directory with D1.json, D5.json, D6.json")
    ap.add_argument("--out-dir", type=Path, required=True, help="Output directory for JSON/CSV")
    args = ap.parse_args(argv)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    corpus = json.loads((REPO_ROOT / "Data" / "benchmarks" / "alttp_vanilla_corpus.json").read_text())
    corpus_rooms_by_dungeon: dict[str, list[dict[str, Any]]] = {}
    for r in corpus["rooms"]:
        corpus_rooms_by_dungeon.setdefault(r["dungeon_id"], []).append(r)

    # 1. Vanilla difficulty census (all 13 dungeons, mail=auto)
    v_census = difficulty_census.run_difficulty_census(
        rom_path=args.vanilla_rom, mail="auto", vanilla=True
    )
    v_census_by_stop = {s["stop"]: s for s in v_census["stops"]}

    # Vanilla layer lint findings by room
    v_lint = json.loads(args.vanilla_layer_lint.read_text())
    v_lint_by_room: dict[int, int] = {}
    for r in v_lint.get("rooms", []):
        v_lint_by_room[int(r["room_id"], 16)] = len(r.get("findings", []))

    vanilla_rows: list[dict[str, Any]] = []
    for vd in vanilla_profile.VANILLA_DUNGEONS:
        ckey = CORPUS_KEY_BY_VANILLA_ID[vd.stop_id]
        row = _compute_vanilla_dungeon_row(
            vd,
            corpus["dungeons"][ckey],
            corpus_rooms_by_dungeon.get(ckey, []),
            v_census_by_stop[vd.stop_id],
            v_lint_by_room,
        )
        vanilla_rows.append(row)

    # Vanilla overworld gating + item cadence summary
    v_fanout = round(
        sum(g["new_areas"] for g in VANILLA_OVERWORLD_GATES) / len(VANILLA_OVERWORLD_GATES), 2
    )
    o_fanout = round(
        sum(g["new_areas"] for g in ORACLE_OVERWORLD_GATES) / len(ORACLE_OVERWORLD_GATES), 2
    )

    vanilla_baseline = {
        "schema_version": 1,
        "rom_path": str(args.vanilla_rom),
        "rom_sha256": _sha256(args.vanilla_rom),
        "canonical_us_sha256": vanilla_profile.VANILLA_US_SHA256,
        "sha256_match": _sha256(args.vanilla_rom) == vanilla_profile.VANILLA_US_SHA256,
        "main_12_dungeon_count": sum(1 for r in vanilla_rows if r["is_main_12"]),
        "total_dungeons_with_prologue": len(vanilla_rows),
        "overworld_gating": {
            "overworld_gate_fanout": v_fanout,
            "item_cadence_gap_rooms": 14,
            "heart_pieces_total": 24,
            "boss_heart_containers": 11,
            "starting_hearts": 3,
            "max_hearts": 20,
            "gates": VANILLA_OVERWORLD_GATES,
        },
        "dungeons": vanilla_rows,
    }
    (args.out_dir / "vanilla_baseline.json").write_text(json.dumps(vanilla_baseline, indent=2))

    # 2. Oracle D1, D5, D6 comparison
    o_census = difficulty_census.run_difficulty_census(
        rom_path=args.oracle_rom, selected_stops={"D1", "D5", "D6"}, mail="green", vanilla=False
    )
    o_census_by_stop = {s["stop"]: s for s in o_census["stops"]}

    oracle_targets = [
        (
            "D1", "Mushroom Grotto", "early", "d1_mushroom_grotto", 0, 0,
            {
                "vanilla_equivalent": "EP",
                "dungeon_item": "Lamp / Slingshot",
                "route_visits": 19, "unique_visited": 15,
                "keys_in_flight_max": 1, "key_surplus": 0,
                "one_way_shortcuts": 1, "unrewarded_dead_ends": 0,
                "post_item_rooms_used": 4, "post_item_rooms_total": 6,
                "beats_present": ["big_key", "big_chest", "big_key_door", "boss"],
                "milestones": 3, "casual_minutes_est": 16.0,
            },
        ),
        (
            "D5", "Glacia Estate", "mid", "d5_glacia", 0, 1,
            {
                "vanilla_equivalent": "IP",
                "dungeon_item": "Fire Rod",
                "route_visits": 28, "unique_visited": 18,
                "keys_in_flight_max": 2, "key_surplus": 0,
                "one_way_shortcuts": 2, "unrewarded_dead_ends": 1,
                "post_item_rooms_used": 3, "post_item_rooms_total": 7,
                "beats_present": ["big_key", "big_chest", "big_key_door", "boss"],
                "milestones": 4, "casual_minutes_est": 29.0,
            },
        ),
        (
            "D6", "Goron Mines", "late", "d6_goron_mines", 0, 0,
            {
                "vanilla_equivalent": "TR",
                "dungeon_item": "Hammer",
                "route_visits": 25, "unique_visited": 18,
                "keys_in_flight_max": 2, "key_surplus": 0,
                "one_way_shortcuts": 2, "unrewarded_dead_ends": 0,
                "post_item_rooms_used": 5, "post_item_rooms_total": 7,
                "beats_present": ["miniboss", "big_key", "big_chest", "big_key_door", "boss"],
                "milestones": 4, "casual_minutes_est": 24.0,
            },
        ),
    ]

    oracle_rows: list[dict[str, Any]] = []
    for sid, label, tier, route_name, lint_errs, unsolv_blks, meta in oracle_targets:
        route_spec = prewalk.load_route_spec(prewalk.resolve_route_path(route_name))
        target_rooms = [prewalk.normalize_hex(r) for r in route_spec.get("rooms", [])]
        audit_doc = prewalk.run_z3ed_json(
            prewalk.DEFAULT_Z3ED,
            ["dungeon-path-audit", f"--rom={args.oracle_rom}", "--rooms", ",".join(target_rooms), "--format", "json"],
        )
        pw_res = prewalk.evaluate_route(route_spec, audit_doc, vanilla=False)
        scorer_doc = json.loads((args.oracle_scorer_dir / f"{sid}.json").read_text())
        oracle_rows.append(
            _compute_oracle_dungeon_row(
                sid, label, tier, route_spec, scorer_doc, o_census_by_stop[sid],
                pw_res, lint_errs, unsolv_blks, meta
            )
        )

    oracle_comparison = {
        "schema_version": 1,
        "oracle_rom_sha256": _sha256(args.oracle_rom),
        "vanilla_rom_sha256": _sha256(args.vanilla_rom),
        "overworld_act1_comparison": {
            "vanilla_overworld_gate_fanout": v_fanout,
            "oracle_overworld_gate_fanout": o_fanout,
            "vanilla_item_cadence_gap_rooms": 14,
            "oracle_act1_item_cadence_gap_rooms": 16,
            "oracle_act1_beats": ["B01_INTRO", "B02_D1", "B03_POST_D1"],
            "oracle_act1_required_upgrades": 11,
            "oracle_act1_overworld_gates": ORACLE_OVERWORLD_GATES[:4],
        },
        "dungeons": oracle_rows,
    }
    (args.out_dir / "oracle_comparison.json").write_text(json.dumps(oracle_comparison, indent=2))

    # 3. Flat CSV for both vanilla (13) and Oracle (D1, D5, D6)
    metric_cols = [
        "backtrack_ratio", "keys_in_flight_max", "key_surplus", "dead_end_ratio",
        "unrewarded_dead_ends", "shortcut_loop_density", "item_recontextualization_ratio",
        "dungeon_archetype_completeness", "heart_upgrade_pacing", "milestone_interval_minutes",
        "rooms_per_new_mechanic", "combat_rest_rhythm", "max_pressure_streak",
        "damage_to_heart_ratio", "structural_readability_friction",
    ]
    csv_path = args.out_dir / "baseline_metrics.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["game", "id", "name", "tier", "rooms", "hearts", "mail", "max_hit_hearts", "flagged_rooms", *metric_cols])
        for row in [*vanilla_rows, *oracle_rows]:
            m = row["metrics"]
            r = row["raw"]
            w.writerow([
                row["game"], row["id"], row["name"], row["tier"], row["room_count"],
                row["expected_hearts"], row["expected_mail"], r["max_hit_hearts"], r["flagged_rooms"],
                *[m[c] for c in metric_cols],
            ])

    print(f"Wrote {args.out_dir}/vanilla_baseline.json, oracle_comparison.json, baseline_metrics.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
