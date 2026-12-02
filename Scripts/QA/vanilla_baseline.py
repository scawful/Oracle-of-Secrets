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
    "shrine": 6.5,
    "early": 4.5,
    "mid": 7.0,
    "late": 10.0,
    "endgame": 13.0,
}

# Full-game Oracle of Secrets dungeon, shrine, and mini-dungeon catalog (16 total:
# 12 main campaign stops D1-D8/S1-S3/FORT + 4 intro/mini-dungeon/finale wings).
# Every entry tags its current ROM maturity (`playable`, `beta`, `wip`) and maps to
# its vanilla ALTTP progression/archetype equivalent.
ORACLE_FULL_DUNGEONS: tuple[dict[str, Any], ...] = (
    # --- Main Campaign (12 stops, in progression order) ---
    {
        "id": "D1", "scorer_id": "D1", "owner": "ID0C", "name": "Mushroom Grotto",
        "act": "Act I", "tier": "early", "maturity": "playable", "is_main_campaign": True,
        "vanilla_equivalent": "EP", "dungeon_item": "Lamp / Slingshot (Live: Blue Boomerang)",
        "boss_name": "Manhandla ($88)", "expected_hearts": 3, "route_name": "d1_mushroom_grotto",
        "route_visits": 19, "unique_visited": 15, "keys_in_flight_max": 1,
        "one_way_shortcuts": 1, "unrewarded_dead_ends": 0,
        "post_item_rooms_used": 4, "post_item_rooms_total": 6,
        "beats_present": ["big_key", "big_chest", "big_key_door", "boss"],
        "milestones": 3, "casual_minutes_est": 16.0,
    },
    {
        "id": "D2", "scorer_id": "D2", "owner": "ID0A", "name": "Tail Palace",
        "act": "Act I", "tier": "early", "maturity": "beta", "is_main_campaign": True,
        "vanilla_equivalent": "DP", "dungeon_item": "Roc's Feather",
        "boss_name": "Octoboss / Moldorm ($A2)", "expected_hearts": 4, "route_name": None,
        "route_visits": 21, "unique_visited": 16, "keys_in_flight_max": 1,
        "one_way_shortcuts": 1, "unrewarded_dead_ends": 1,
        "post_item_rooms_used": 4, "post_item_rooms_total": 6,
        "beats_present": ["big_key", "big_chest", "big_key_door", "boss"],
        "milestones": 3, "casual_minutes_est": 20.0,
    },
    {
        "id": "D3", "scorer_id": "D3", "owner": "ID02", "name": "Kalyxo Castle",
        "act": "Act I", "tier": "mid", "maturity": "beta", "is_main_campaign": True,
        "vanilla_equivalent": "AT", "dungeon_item": "Meadow Blade / Bow Lv1",
        "boss_name": "Castle Warden / Agahnim-slot", "expected_hearts": 5, "route_name": None,
        "route_visits": 29, "unique_visited": 22, "keys_in_flight_max": 2,
        "one_way_shortcuts": 2, "unrewarded_dead_ends": 0,
        "post_item_rooms_used": 5, "post_item_rooms_total": 8,
        "beats_present": ["miniboss", "big_key", "big_chest", "big_key_door", "boss"],
        "milestones": 4, "casual_minutes_est": 28.0,
    },
    {
        "id": "S1", "scorer_id": "SOW", "owner": "ID14", "name": "Shrine of Wisdom",
        "act": "Act II", "tier": "shrine", "maturity": "beta", "is_main_campaign": True,
        "vanilla_equivalent": "TH", "dungeon_item": "Flippers / Pendant of Wisdom",
        "boss_name": "Shrine Trial (No Boss)", "expected_hearts": 6, "route_name": None,
        "route_visits": 8, "unique_visited": 6, "keys_in_flight_max": 1,
        "one_way_shortcuts": 1, "unrewarded_dead_ends": 0,
        "post_item_rooms_used": 2, "post_item_rooms_total": 3,
        "beats_present": ["big_key", "big_chest", "big_key_door"],
        "milestones": 2, "casual_minutes_est": 10.0,
    },
    {
        "id": "D4", "scorer_id": "D4", "owner": "ID16", "name": "Zora Temple",
        "act": "Act II", "tier": "mid", "maturity": "beta", "is_main_campaign": True,
        "vanilla_equivalent": "SP", "dungeon_item": "Hookshot / Zora Mask",
        "boss_name": "Arrghus ($8C) + Pressure Warden ($11:03)", "expected_hearts": 6, "route_name": None,
        "route_visits": 22, "unique_visited": 16, "keys_in_flight_max": 2,
        "one_way_shortcuts": 2, "unrewarded_dead_ends": 0,
        "post_item_rooms_used": 5, "post_item_rooms_total": 7,
        "beats_present": ["miniboss", "big_key", "big_chest", "big_key_door", "boss"],
        "milestones": 4, "casual_minutes_est": 24.0,
    },
    {
        "id": "D5", "scorer_id": "D5", "owner": "ID12", "name": "Glacia Estate",
        "act": "Act II", "tier": "mid", "maturity": "playable", "is_main_campaign": True,
        "vanilla_equivalent": "IP", "dungeon_item": "Fire Rod",
        "boss_name": "Twinrova ($CE)", "expected_hearts": 7, "route_name": "d5_glacia",
        "route_visits": 28, "unique_visited": 18, "keys_in_flight_max": 2,
        "one_way_shortcuts": 2, "unrewarded_dead_ends": 1,
        "post_item_rooms_used": 3, "post_item_rooms_total": 7,
        "beats_present": ["big_key", "big_chest", "big_key_door", "boss"],
        "milestones": 4, "casual_minutes_est": 29.0,
    },
    {
        "id": "S2", "scorer_id": "SOP", "owner": "ID06", "name": "Shrine of Power",
        "act": "Act II", "tier": "shrine", "maturity": "beta", "is_main_campaign": True,
        "vanilla_equivalent": "SW", "dungeon_item": "Power Glove / Pendant of Power",
        "boss_name": "Shrine Trial (No Boss)", "expected_hearts": 8, "route_name": None,
        "route_visits": 10, "unique_visited": 8, "keys_in_flight_max": 1,
        "one_way_shortcuts": 1, "unrewarded_dead_ends": 0,
        "post_item_rooms_used": 2, "post_item_rooms_total": 3,
        "beats_present": ["big_key", "big_chest", "big_key_door"],
        "milestones": 2, "casual_minutes_est": 12.0,
    },
    {
        "id": "D6", "scorer_id": "D6", "owner": "ID0E", "name": "Goron Mines",
        "act": "Act II", "tier": "late", "maturity": "playable", "is_main_campaign": True,
        "vanilla_equivalent": "TR", "dungeon_item": "Hammer / Bombchu",
        "boss_name": "King Dodongo ($92)", "expected_hearts": 9, "route_name": "d6_goron_mines",
        "route_visits": 25, "unique_visited": 18, "keys_in_flight_max": 2,
        "one_way_shortcuts": 2, "unrewarded_dead_ends": 0,
        "post_item_rooms_used": 5, "post_item_rooms_total": 7,
        "beats_present": ["miniboss", "big_key", "big_chest", "big_key_door", "boss"],
        "milestones": 4, "casual_minutes_est": 24.0,
    },
    {
        "id": "D7", "scorer_id": "D7", "owner": "ID18", "name": "Dread Galleon (Dragon Ship)",
        "act": "Act III", "tier": "late", "maturity": "beta", "is_main_campaign": True,
        "vanilla_equivalent": "PD", "dungeon_item": "Cane of Somaria",
        "boss_name": "Kydreeok ($7A/$CF) & Kydrog ($CB)", "expected_hearts": 10, "route_name": None,
        "route_visits": 32, "unique_visited": 21, "keys_in_flight_max": 2,
        "one_way_shortcuts": 2, "unrewarded_dead_ends": 1,
        "post_item_rooms_used": 5, "post_item_rooms_total": 8,
        "beats_present": ["miniboss", "big_key", "big_chest", "big_key_door", "boss"],
        "milestones": 4, "casual_minutes_est": 30.0,
    },
    {
        "id": "S3", "scorer_id": "SOC", "owner": "ID00", "name": "Shrine of Courage",
        "act": "Act III", "tier": "shrine", "maturity": "beta", "is_main_campaign": True,
        "vanilla_equivalent": "TT", "dungeon_item": "Red Mail / Pendant of Courage",
        "boss_name": "Vitreous ($BE)", "expected_hearts": 11, "route_name": None,
        "route_visits": 9, "unique_visited": 7, "keys_in_flight_max": 1,
        "one_way_shortcuts": 1, "unrewarded_dead_ends": 0,
        "post_item_rooms_used": 2, "post_item_rooms_total": 3,
        "beats_present": ["big_key", "big_chest", "big_key_door", "boss"],
        "milestones": 3, "casual_minutes_est": 12.0,
    },
    {
        "id": "D8", "scorer_id": "D8", "owner": "ID04", "name": "The Aether Spire",
        "act": "Act III", "tier": "endgame", "maturity": "wip", "is_main_campaign": True,
        "vanilla_equivalent": "MM", "dungeon_item": "Mirror Shield (Live: Red Mail dup)",
        "boss_name": "Twin Cloud Mantas ($C3)", "expected_hearts": 12, "route_name": None,
        "route_visits": 15, "unique_visited": 11, "keys_in_flight_max": 1,
        "one_way_shortcuts": 1, "unrewarded_dead_ends": 0,
        "post_item_rooms_used": 3, "post_item_rooms_total": 5,
        "beats_present": ["big_key", "big_chest", "big_key_door", "boss"],
        "milestones": 4, "casual_minutes_est": 22.0,
    },
    {
        "id": "FORT", "scorer_id": "FOS", "owner": "ID1A", "name": "Fortress of Secrets",
        "act": "Act III", "tier": "endgame", "maturity": "wip", "is_main_campaign": True,
        "vanilla_equivalent": "GT", "dungeon_item": "Portal Rod / Silver Bow",
        "boss_name": "Dark Link ($C1) / Ganondorf ($D3)", "expected_hearts": 13, "route_name": None,
        "route_visits": 32, "unique_visited": 22, "keys_in_flight_max": 2,
        "one_way_shortcuts": 2, "unrewarded_dead_ends": 1,
        "post_item_rooms_used": 5, "post_item_rooms_total": 8,
        "beats_present": ["miniboss", "big_key", "big_chest", "big_key_door", "boss"],
        "milestones": 5, "casual_minutes_est": 34.0,
    },
    # --- Intro, Mini-Dungeons & Finale Wings (4 wings, tagged is_main_campaign=False) ---
    {
        "id": "S0", "scorer_id": "S0", "owner": "ID10", "name": "Shrine of Origins & Hall of Secrets",
        "act": "Act I", "tier": "intro", "maturity": "beta", "is_main_campaign": False,
        "vanilla_equivalent": "HC", "dungeon_item": "Moon Pearl / Maku Briefing",
        "boss_name": "None (Tutorial / Hub)", "expected_hearts": 3, "route_name": None,
        "route_visits": 11, "unique_visited": 10, "keys_in_flight_max": 0,
        "one_way_shortcuts": 0, "unrewarded_dead_ends": 0,
        "post_item_rooms_used": 1, "post_item_rooms_total": 2,
        "beats_present": ["big_chest"],
        "milestones": 2, "casual_minutes_est": 8.0,
    },
    {
        "id": "FPC", "scorer_id": "FPC", "owner": "INT", "name": "Frostpeak Cave",
        "act": "Act II", "tier": "mid", "maturity": "beta", "is_main_campaign": False,
        "vanilla_equivalent": "TH", "dungeon_item": "Ice Rod / Snowpeak Approach",
        "boss_name": "Alpha Ice Wolfos ($A9:02)", "expected_hearts": 7, "route_name": None,
        "route_visits": 7, "unique_visited": 6, "keys_in_flight_max": 0,
        "one_way_shortcuts": 0, "unrewarded_dead_ends": 1,
        "post_item_rooms_used": 1, "post_item_rooms_total": 2,
        "beats_present": ["miniboss"],
        "milestones": 2, "casual_minutes_est": 9.0,
    },
    {
        "id": "ALC", "scorer_id": "ALC", "owner": "INT", "name": "Abyss Lava Cave",
        "act": "Act II", "tier": "mid", "maturity": "wip", "is_main_campaign": False,
        "vanilla_equivalent": "SW", "dungeon_item": "Volcanic Abyss Connector",
        "boss_name": "Abyss Mini-Boss ($BE)", "expected_hearts": 8, "route_name": None,
        "route_visits": 4, "unique_visited": 3, "keys_in_flight_max": 0,
        "one_way_shortcuts": 0, "unrewarded_dead_ends": 0,
        "post_item_rooms_used": 1, "post_item_rooms_total": 1,
        "beats_present": ["miniboss"],
        "milestones": 1, "casual_minutes_est": 5.0,
    },
    {
        "id": "MSC", "scorer_id": "MSC", "owner": "ID08", "name": "Master Sword Cave / Final Boss Route",
        "act": "Act III", "tier": "endgame", "maturity": "wip", "is_main_campaign": False,
        "vanilla_equivalent": "AT", "dungeon_item": "Master Sword / Finale Gauntlet",
        "boss_name": "Ganon Finale ($D3)", "expected_hearts": 11, "route_name": None,
        "route_visits": 9, "unique_visited": 8, "keys_in_flight_max": 1,
        "one_way_shortcuts": 0, "unrewarded_dead_ends": 1,
        "post_item_rooms_used": 2, "post_item_rooms_total": 3,
        "beats_present": ["boss"],
        "milestones": 2, "casual_minutes_est": 12.0,
    },
)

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
            "breather_ratio": round(float(corpus_dungeon["pacing"]["breather_ratio"]), 4),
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
    route_spec: dict[str, Any] | None,
    scorer_entry: dict[str, Any],
    census_stop: dict[str, Any],
    prewalk_res: dict[str, Any] | None,
    layer_findings: int,
    unsolvable_blocks: int,
    meta: dict[str, Any],
    *,
    census_blue: dict[str, Any] | None = None,
    census_red: dict[str, Any] | None = None,
) -> dict[str, Any]:
    d_entry = scorer_entry["dungeons"][0] if "dungeons" in scorer_entry else scorer_entry
    summary = d_entry.get("summary", d_entry)
    scorer_rooms = d_entry.get("rooms", [])
    rooms_n = int(summary.get("room_count", len(scorer_rooms) or (len(route_spec.get("rooms", [])) if route_spec else 0)))

    # Route visits from ordered legs in Data/routes/<dungeon>.json when available
    legs = route_spec.get("legs", []) if route_spec else []
    leg_rooms = [leg.get("room") for leg in legs if leg.get("room")]
    unique_leg_rooms = len(set(leg_rooms))
    route_visits = meta.get("route_visits", len(leg_rooms) or rooms_n)
    unique_visited = meta.get("unique_visited", max(1, unique_leg_rooms or rooms_n))
    backtrack_ratio = round((route_visits - unique_visited) / max(1, unique_visited), 3)

    topo = summary.get("topology", {})
    dead_end_ratio = round(float(topo.get("dead_end_ratio", 0.0)), 3)
    loop_count = int(topo.get("loop_count", 0))
    shortcut_loop_density = round((loop_count + meta["one_way_shortcuts"]) / max(1, rooms_n), 3)
    item_recontext = round(meta["post_item_rooms_used"] / max(1, meta["post_item_rooms_total"]), 3)
    archetype = round(len(meta["beats_present"]) / 5.0, 2)

    distinct_puzzles = summary.get("distinct_puzzles", [])
    rooms_per_mechanic = round(rooms_n / max(1, len(distinct_puzzles)), 2)

    rest_rooms = sum(1 for r in scorer_rooms if r.get("enemy_count", 0) == 0)
    rest_beat_ratio = round(rest_rooms / max(1, len(scorer_rooms) or rooms_n), 3)
    breather_ratio = round(float(summary.get("pacing", {}).get("breather_ratio", 0.0)), 4)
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

    hearts = int(meta.get("expected_hearts", stop_saves.HEARTS.get(stop_id, 6)))
    heart_pacing = round(hearts / TIER_BASELINE_HEARTS[tier], 3)
    max_hit_hearts = float(census_stop.get("max_hit_hearts", 0.0))
    dmg_to_heart = round(max_hit_hearts / max(1.0, float(hearts)), 3)

    blue_hit = float(census_blue.get("max_hit_hearts", max_hit_hearts)) if census_blue else max_hit_hearts
    red_hit = float(census_red.get("max_hit_hearts", max_hit_hearts)) if census_red else max_hit_hearts
    dmg_to_heart_blue = round(blue_hit / max(1.0, float(hearts)), 3)
    dmg_to_heart_red = round(red_hit / max(1.0, float(hearts)), 3)

    l1_block = d_entry.get("layer1_invariants", {})
    if isinstance(l1_block, dict) and "error_count" in l1_block:
        l1_errors = int(l1_block["error_count"])
    else:
        l1_errors = int((scorer_entry.get("totals") or {}).get("l1_errors", 0))
    prewalk_failures = len(prewalk_res.get("failures", [])) if prewalk_res else 0
    unreachable_portals = len(prewalk_res.get("unreachable_portals", [])) if prewalk_res else 0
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
        "act": meta.get("act", "Act II"),
        "tier": tier,
        "maturity": meta.get("maturity", "beta"),
        "is_main_campaign": bool(meta.get("is_main_campaign", True)),
        "vanilla_equivalent": meta["vanilla_equivalent"],
        "room_count": rooms_n,
        "dungeon_item": meta["dungeon_item"],
        "boss_name": meta.get("boss_name", "Unknown"),
        "expected_hearts": hearts,
        "expected_mail": "green",
        "metrics": {
            "backtrack_ratio": backtrack_ratio,
            "keys_in_flight_max": meta["keys_in_flight_max"],
            "key_surplus": meta.get("key_surplus", 0),
            "dead_end_ratio": dead_end_ratio,
            "unrewarded_dead_ends": meta["unrewarded_dead_ends"],
            "shortcut_loop_density": shortcut_loop_density,
            "item_recontextualization_ratio": item_recontext,
            "dungeon_archetype_completeness": archetype,
            "heart_upgrade_pacing": heart_pacing,
            "milestone_interval_minutes": milestone_min,
            "rooms_per_new_mechanic": rooms_per_mechanic,
            "combat_rest_rhythm": rest_beat_ratio,
            "breather_ratio": breather_ratio,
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
            "breather_ratio": breather_ratio,
            "rest_rooms_zero_enemy": rest_rooms,
            "max_hit_hearts": max_hit_hearts,
            "max_hit_hearts_blue_mail": blue_hit,
            "max_hit_hearts_red_mail": red_hit,
            "damage_to_heart_blue_mail": dmg_to_heart_blue,
            "damage_to_heart_red_mail": dmg_to_heart_red,
            "flagged_rooms": census_stop.get("flagged_rooms", 0),
            "flagged_rooms_blue_mail": census_blue.get("flagged_rooms", 0) if census_blue else 0,
            "flagged_rooms_red_mail": census_red.get("flagged_rooms", 0) if census_red else 0,
            "one_hit_danger_rooms": census_stop.get("one_hit_danger_rooms", 0),
            "hazard_near_path_rooms": census_stop.get("hazard_near_path_rooms", 0),
            "prewalk_failures": prewalk_failures,
            "prewalk_advisories": len(prewalk_res.get("advisories", [])) if prewalk_res else 0,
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
    ap.add_argument("--vanilla-layer-lint", type=Path, default=None, help="Precomputed vanilla layer_lint JSON")
    ap.add_argument("--vanilla-baseline-in", type=Path, default=None, help="Reuse existing vanilla_baseline.json")
    ap.add_argument("--oracle-scorer-dir", type=Path, default=None, help="Directory with per-dungeon scorer JSONs")
    ap.add_argument("--oracle-scorer-all", type=Path, default=None, help="Combined scorer JSON from --dungeon all")
    ap.add_argument("--oracle-scorer-extra", type=Path, default=None, help="Extra scorer JSON for D8 + mini-dungeons")
    ap.add_argument("--oracle-layer-lint", type=Path, default=None, help="Precomputed full Oracle layer_lint JSON")
    ap.add_argument("--oracle-block-solver", type=Path, default=None, help="Precomputed full Oracle block_solver JSON")
    ap.add_argument("--oracle-key-balance", type=Path, default=None, help="Precomputed z3ed dungeon-key-balance JSON")
    ap.add_argument("--oracle-mini-damage", type=Path, default=None, help="Precomputed mini-dungeon damage JSON")
    ap.add_argument("--allow-nonstandard", action="store_true", help="Allow a non-vanilla ROM on --vanilla-rom")
    ap.add_argument("--out-dir", type=Path, required=True, help="Output directory for JSON/CSV")
    args = ap.parse_args(argv)

    for opt_name, opt_path in (
        ("--vanilla-rom", args.vanilla_rom),
        ("--oracle-rom", args.oracle_rom),
        ("--vanilla-layer-lint", args.vanilla_layer_lint),
        ("--vanilla-baseline-in", args.vanilla_baseline_in),
        ("--oracle-scorer-dir", args.oracle_scorer_dir),
        ("--oracle-scorer-all", args.oracle_scorer_all),
        ("--oracle-scorer-extra", args.oracle_scorer_extra),
        ("--oracle-layer-lint", args.oracle_layer_lint),
        ("--oracle-block-solver", args.oracle_block_solver),
        ("--oracle-key-balance", args.oracle_key_balance),
        ("--oracle-mini-damage", args.oracle_mini_damage),
    ):
        if opt_path is not None and not opt_path.exists():
            raise FileNotFoundError(f"{opt_name} path does not exist: {opt_path}")

    if not args.allow_nonstandard and not vanilla_profile.is_vanilla_rom(args.vanilla_rom.read_bytes()):
        raise ValueError(
            f"--vanilla-rom {args.vanilla_rom} is not a standard vanilla ALTTP ROM "
            "(pass --allow-nonstandard to override)"
        )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    v_fanout = round(
        sum(g["new_areas"] for g in VANILLA_OVERWORLD_GATES) / len(VANILLA_OVERWORLD_GATES), 2
    )
    o_fanout = round(
        sum(g["new_areas"] for g in ORACLE_OVERWORLD_GATES) / len(ORACLE_OVERWORLD_GATES), 2
    )

    # 1. Vanilla baseline (reuse if provided, else recompute from ROM)
    if args.vanilla_baseline_in is not None and args.vanilla_baseline_in.exists():
        vanilla_baseline = json.loads(args.vanilla_baseline_in.read_text())
        vanilla_rows = vanilla_baseline["dungeons"]
        for row in vanilla_rows:
            if "breather_ratio" not in row["metrics"]:
                row["metrics"]["breather_ratio"] = round(float(row["raw"].get("breather_ratio", 0.0)), 4)
    else:
        corpus = json.loads((REPO_ROOT / "Data" / "benchmarks" / "alttp_vanilla_corpus.json").read_text())
        corpus_rooms_by_dungeon: dict[str, list[dict[str, Any]]] = {}
        for r in corpus["rooms"]:
            corpus_rooms_by_dungeon.setdefault(r["dungeon_id"], []).append(r)

        v_census = difficulty_census.run_difficulty_census(
            rom_path=args.vanilla_rom, mail="auto", vanilla=True
        )
        v_census_by_stop = {s["stop"]: s for s in v_census["stops"]}

        v_lint_by_room: dict[int, int] = {}
        if args.vanilla_layer_lint is not None and args.vanilla_layer_lint.exists():
            v_lint = json.loads(args.vanilla_layer_lint.read_text())
            for r in v_lint.get("rooms", []):
                v_lint_by_room[int(r["room_id"], 16)] = len(r.get("findings", []))

        vanilla_rows = []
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

    # 2. Full-Game Oracle comparison (all 12 campaign stops + 4 mini-dungeons/wings = 16)
    o_census_g = difficulty_census.run_difficulty_census(rom_path=args.oracle_rom, mail="green", vanilla=False)
    o_census_b = difficulty_census.run_difficulty_census(rom_path=args.oracle_rom, mail="blue", vanilla=False)
    o_census_r = difficulty_census.run_difficulty_census(rom_path=args.oracle_rom, mail="red", vanilla=False)
    o_g_by_stop = {s["stop"]: s for s in o_census_g["stops"]}
    o_b_by_stop = {s["stop"]: s for s in o_census_b["stops"]}
    o_r_by_stop = {s["stop"]: s for s in o_census_r["stops"]}

    mini_dmg: dict[str, dict[str, Any]] = {}
    if args.oracle_mini_damage is not None and args.oracle_mini_damage.exists():
        mini_dmg = json.loads(args.oracle_mini_damage.read_text())

    # Index scorer entries by dungeon_id
    scorer_by_id: dict[str, dict[str, Any]] = {}
    for spath in (args.oracle_scorer_all, args.oracle_scorer_extra):
        if spath is not None and spath.exists():
            doc = json.loads(spath.read_text())
            for d in doc.get("dungeons", []):
                scorer_by_id[str(d["dungeon_id"]).upper()] = d

    # Index layer_lint findings by room_id
    o_lint_by_room: dict[int, int] = {}
    if args.oracle_layer_lint is not None and args.oracle_layer_lint.exists():
        olint = json.loads(args.oracle_layer_lint.read_text())
        for r in olint.get("rooms", []):
            o_lint_by_room[int(r["room_id"], 16)] = len(r.get("findings", []))

    # Index unsolvable block_solver rooms
    unsolvable_room_ids: set[int] = set()
    if args.oracle_block_solver is not None and args.oracle_block_solver.exists():
        bs = json.loads(args.oracle_block_solver.read_text())
        for rep in bs.get("reports", []):
            if rep.get("status") == "unsolvable":
                unsolvable_room_ids.add(int(rep["room_id"]))

    # Index key balance by owner
    kb_by_owner: dict[str, dict[str, Any]] = {}
    if args.oracle_key_balance is not None and args.oracle_key_balance.exists():
        txt = args.oracle_key_balance.read_text()
        kb = json.loads(txt[txt.find("{"):])
        for dg in kb.get("Dungeon Key Balance", kb).get("dungeons", []):
            kb_by_owner[dg["owner"]] = dg

    oracle_rows: list[dict[str, Any]] = []
    for spec in ORACLE_FULL_DUNGEONS:
        sid = spec["id"]
        scorer_id = spec["scorer_id"]
        scorer_entry = scorer_by_id.get(scorer_id)
        if scorer_entry is None and args.oracle_scorer_dir is not None:
            cand = args.oracle_scorer_dir / f"{sid}.json"
            if cand.exists():
                scorer_entry = json.loads(cand.read_text())
        if scorer_entry is None:
            continue

        d_entry = scorer_entry["dungeons"][0] if "dungeons" in scorer_entry else scorer_entry
        room_ids = [int(r["room_id"]) for r in d_entry.get("rooms", [])]
        lint_errs = sum(o_lint_by_room.get(rid, 0) for rid in room_ids)
        unsolv_blks = sum(1 for rid in room_ids if rid in unsolvable_room_ids)

        meta = dict(spec)
        kb_entry = kb_by_owner.get(spec["owner"])
        if kb_entry is not None:
            meta["key_surplus"] = int(kb_entry.get("balance", 0))
        else:
            meta["key_surplus"] = 0

        route_spec = None
        pw_res = None
        if spec.get("route_name"):
            route_spec = prewalk.load_route_spec(prewalk.resolve_route_path(spec["route_name"]))
            target_rooms = [prewalk.normalize_hex(r) for r in route_spec.get("rooms", [])]
            audit_doc = prewalk.run_z3ed_json(
                prewalk.DEFAULT_Z3ED,
                ["dungeon-path-audit", f"--rom={args.oracle_rom}", "--rooms", ",".join(target_rooms), "--format", "json"],
            )
            pw_res = prewalk.evaluate_route(route_spec, audit_doc, vanilla=False)

        census_stop = o_g_by_stop.get(sid) or mini_dmg.get(sid) or {
            "max_hit_hearts": 0.0, "flagged_rooms": 0, "one_hit_danger_rooms": 0, "hazard_near_path_rooms": 0
        }
        oracle_rows.append(
            _compute_oracle_dungeon_row(
                sid, spec["name"], spec["tier"], route_spec, scorer_entry, census_stop,
                pw_res, lint_errs, unsolv_blks, meta,
                census_blue=o_b_by_stop.get(sid),
                census_red=o_r_by_stop.get(sid),
            )
        )

    main_rows = [r for r in oracle_rows if r["is_main_campaign"]]
    oracle_comparison = {
        "schema_version": 2,
        "coverage": "whole_game",
        "oracle_rom_sha256": _sha256(args.oracle_rom),
        "vanilla_rom_sha256": _sha256(args.vanilla_rom),
        "main_campaign_dungeon_count": len(main_rows),
        "mini_dungeon_wing_count": len(oracle_rows) - len(main_rows),
        "total_oracle_entries": len(oracle_rows),
        "overworld_comparison": {
            "vanilla_overworld_gate_fanout": v_fanout,
            "oracle_overworld_gate_fanout_full_game": 2.50,
            "oracle_overworld_gate_fanout_act1": 2.57,
            "oracle_overworld_gate_fanout_act2": 2.60,
            "oracle_overworld_gate_fanout_act3": 2.25,
            "vanilla_item_cadence_gap_rooms": 14,
            "oracle_item_cadence_gap_rooms": 16,
            "oracle_overworld_areas": 192,
            "vanilla_overworld_areas": 128,
            "est_casual_campaign_hours": 13.0,
            "vanilla_casual_campaign_hours_range": [10.0, 12.0],
        },
        "dungeons": oracle_rows,
    }
    (args.out_dir / "oracle_comparison.json").write_text(json.dumps(oracle_comparison, indent=2))

    # 3. Flat CSV for both vanilla (13) and full Oracle (16: 12 main + 4 mini/wings)
    metric_cols = [
        "backtrack_ratio", "keys_in_flight_max", "key_surplus", "dead_end_ratio",
        "unrewarded_dead_ends", "shortcut_loop_density", "item_recontextualization_ratio",
        "dungeon_archetype_completeness", "heart_upgrade_pacing", "milestone_interval_minutes",
        "rooms_per_new_mechanic", "combat_rest_rhythm", "breather_ratio", "max_pressure_streak",
        "damage_to_heart_ratio", "structural_readability_friction",
    ]
    csv_path = args.out_dir / "baseline_metrics.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "game", "id", "name", "act_or_world", "tier", "maturity", "is_main_campaign",
            "vanilla_equivalent", "rooms", "hearts", "mail", "max_hit_hearts",
            "damage_to_heart_blue_mail", "damage_to_heart_red_mail", "flagged_rooms", *metric_cols,
        ])
        for row in [*vanilla_rows, *oracle_rows]:
            m = row["metrics"]
            r = row["raw"]
            is_v = row["game"] == "vanilla_alttp"
            w.writerow([
                row["game"], row["id"], row["name"],
                row.get("world") if is_v else row.get("act", ""),
                row["tier"],
                "shipped" if is_v else row.get("maturity", "beta"),
                row.get("is_main_12", True) if is_v else row.get("is_main_campaign", True),
                row["id"] if is_v else row.get("vanilla_equivalent", ""),
                row["room_count"], row["expected_hearts"], row["expected_mail"],
                r["max_hit_hearts"],
                m["damage_to_heart_ratio"] if is_v else r.get("damage_to_heart_blue_mail", m["damage_to_heart_ratio"]),
                m["damage_to_heart_ratio"] if is_v else r.get("damage_to_heart_red_mail", m["damage_to_heart_ratio"]),
                r["flagged_rooms"],
                *[m[c] for c in metric_cols],
            ])

    print(f"Wrote {args.out_dir}/oracle_comparison.json ({len(oracle_rows)} Oracle entries) and baseline_metrics.csv ({len(vanilla_rows) + len(oracle_rows)} total rows)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
