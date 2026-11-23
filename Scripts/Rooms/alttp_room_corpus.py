#!/usr/bin/env python3
"""Extract and analyze ALTTP / Oracle of Secrets dungeon rooms via z3ed.

Builds a 296-room reference corpus from a vanilla ALTTP ROM (e.g., zelda3.sfc)
and exposes reusable per-room feature extraction, dungeon graph/BFS pacing
analysis, deduplicated key-economy accounting, and role/tier percentile
distributions for downstream scoring (`dungeon_design_scorer.py`).
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import subprocess
import sys
from typing import Any

ROOMS_DIR = Path(__file__).resolve().parent
REPO_ROOT = ROOMS_DIR.parents[1]
if str(ROOMS_DIR) not in sys.path:
    sys.path.insert(0, str(ROOMS_DIR))

import dungeon_route_audit as route_audit  # noqa: E402

TOTAL_VANILLA_ROOMS = 296
DEFAULT_Z3ED = "/Users/scawful/.local/bin/z3ed"
DEFAULT_SPRITE_CATALOG = REPO_ROOT / "Data" / "sprite_catalog.json"

# ---------------------------------------------------------------------------
# Canonical Vanilla ALTTP 13-Dungeon Taxonomy & Tiers
# ---------------------------------------------------------------------------
VANILLA_DUNGEONS: dict[str, dict[str, Any]] = {
    "hyrule_castle": {
        "name": "Hyrule Castle & Sewers",
        "tier": "intro",
        "order": 0,
        "prefixes": (
            "Hyrule Castle",
            "Sanctuary",
            "Behind Sanctuary",
            "Castle Secret Entrance",
        ),
        "default_entrances": [0x061, 0x060, 0x062, 0x055],
    },
    "eastern_palace": {
        "name": "Eastern Palace",
        "tier": "early",
        "order": 1,
        "prefixes": ("Eastern Palace",),
        "default_entrances": [0x0C9],
    },
    "desert_palace": {
        "name": "Desert Palace",
        "tier": "early",
        "order": 2,
        "prefixes": ("Desert Palace",),
        "default_entrances": [0x084, 0x083, 0x085, 0x063],
    },
    "tower_of_hera": {
        "name": "Tower of Hera",
        "tier": "early",
        "order": 3,
        "prefixes": ("Tower of Hera",),
        "default_entrances": [0x077],
    },
    "castle_tower": {
        "name": "Agahnim's Tower",
        "tier": "mid",
        "order": 4,
        "prefixes": ("Agahnim's Tower",),
        "default_entrances": [0x0E0],
    },
    "palace_of_darkness": {
        "name": "Palace of Darkness",
        "tier": "mid",
        "order": 5,
        "prefixes": ("Palace of Darkness",),
        "default_entrances": [0x04A],
    },
    "swamp_palace": {
        "name": "Swamp Palace",
        "tier": "mid",
        "order": 6,
        "prefixes": ("Swamp Palace",),
        "default_entrances": [0x028],
    },
    "skull_woods": {
        "name": "Skull Woods",
        "tier": "mid",
        "order": 7,
        "prefixes": ("Skull Woods",),
        "default_entrances": [0x058, 0x057, 0x059, 0x056],
    },
    "thieves_town": {
        "name": "Thieves' Town",
        "tier": "mid",
        "order": 8,
        "prefixes": ("Thieves Town",),
        "default_entrances": [0x0DB],
    },
    "ice_palace": {
        "name": "Ice Palace",
        "tier": "late",
        "order": 9,
        "prefixes": ("Ice Palace",),
        "default_entrances": [0x00E],
    },
    "misery_mire": {
        "name": "Misery Mire",
        "tier": "late",
        "order": 10,
        "prefixes": ("Misery Mire",),
        "default_entrances": [0x098],
    },
    "turtle_rock": {
        "name": "Turtle Rock",
        "tier": "late",
        "order": 11,
        "prefixes": ("Turtle Rock",),
        "default_entrances": [0x0D6, 0x023, 0x024, 0x0D5],
    },
    "ganons_tower": {
        "name": "Ganon's Tower",
        "tier": "endgame",
        "order": 12,
        "prefixes": ("Ganon's Tower", "Ganon"),
        "exclude_names": ("Ganon Evacuation Route",),
        "default_entrances": [0x00C],
    },
}

UNUSED_PREFIXES = ("Empty", "??")

# ---------------------------------------------------------------------------
# Room Tag Semantic Tables (Vanilla USDASM $00..$3F + Oracle Custom Hooks)
# ---------------------------------------------------------------------------
ORACLE_CUSTOM_TAGS: dict[int, tuple[str, str]] = {
    0x21: ("oracle_custom_floor_puzzle", "Oracle Floor Puzzle / StarFloorPuzzle (Holes0)"),
    0x23: ("oracle_custom_minish_switch", "Oracle Minish Switch (Holes1)"),
    0x24: ("oracle_custom_somaria_socket", "Oracle Somaria Socket Door (Holes2)"),
    0x34: ("oracle_custom_thin_ice_crumble", "Oracle Crumble Floor / Thin Ice (Holes3)"),
    0x36: ("oracle_custom_minish_shutter", "Oracle Minish Shutter Door (Holes5)"),
    0x37: ("oracle_custom_cart_shutters", "Oracle Cart-Required Shutters (Holes6)"),
    0x39: ("oracle_custom_handler", "Oracle CustomTag Dispatcher (Holes7: D6/D9/Dive/House)"),
    0x3A: ("oracle_custom_together_warp", "Oracle Together Warp Tag (Holes8)"),
}


def classify_room_tag(tag_id: int, *, is_oracle: bool = False) -> tuple[str, str]:
    """Return `(category, label)` for ALTTP or Oracle room tag ID `0..63`.

    Vanilla USDASM mapping follows `yaze/src/zelda3/dungeon/room.cc:280-343`.
    Oracle overrides in `ORACLE_CUSTOM_TAGS` (`Holes0..Holes8`) take precedence
    only when `is_oracle=True`.
    """
    if is_oracle and tag_id in ORACLE_CUSTOM_TAGS:
        return ORACLE_CUSTOM_TAGS[tag_id]
    if tag_id == 0x00:
        return ("none", "Nothing")
    if 0x01 <= tag_id <= 0x0A:
        if tag_id == 0x09:
            return ("kill_shutter", "Clear Quadrant to Open (0x09)")
        if tag_id == 0x0A:
            return ("kill_shutter", "Clear Full Tile to Open (0x0A)")
        return ("kill_shutter", f"Kill Enemy to Open (0x{tag_id:02X})")
    if 0x0B <= tag_id <= 0x13:
        return ("push_block", f"Push Block to Open (0x{tag_id:02X})")
    if tag_id in (0x14, 0x16, 0x17, 0x20, 0x28):
        return ("switch_shutter", f"Switch / Lever Trigger (0x{tag_id:02X})")
    if tag_id in (0x15, 0x25, 0x38, 0x3D, 0x3F):
        if tag_id == 0x3F:
            return ("boss_gate", "Kill Boss Again (0x3F)")
        return ("boss_gate", f"Boss / Prize / Clear Gate (0x{tag_id:02X})")
    if 0x18 <= tag_id <= 0x1B:
        return ("water_level", f"Water Control / Gate (0x{tag_id:02X})")
    if tag_id in (0x1C, 0x1D):
        return ("moving_floor_or_wall", f"Moving Wall (0x{tag_id:02X})")
    if tag_id in (0x1E, 0x1F):
        return ("other_tag", f"Unused / Crash Tag (0x{tag_id:02X})")
    if tag_id in (0x21, 0x23, 0x24, 0x34, 0x35, 0x36, 0x37, 0x39, 0x3A):
        return ("holes_trigger", f"Holes Trigger (0x{tag_id:02X})")
    if tag_id in (0x22, 0x3B):
        return ("chest_holes", f"Open Chest Holes (0x{tag_id:02X})")
    if tag_id == 0x26:
        return ("kill_push_block", "SE Kill Enemy to Push Block (0x26)")
    if tag_id == 0x27:
        return ("chest_spawn", "Trigger Switch Chest (0x27)")
    if 0x29 <= tag_id <= 0x32:
        return ("kill_chest", f"Kill Enemy for Chest (0x{tag_id:02X})")
    if tag_id in (0x33, 0x3E):
        return ("torch_puzzle", f"Light Torches to Open / for Chest (0x{tag_id:02X})")
    if tag_id == 0x3C:
        return ("push_block", "Push Block for Chest (0x3C)")
    return ("other_tag", f"Special Tag (0x{tag_id:02X})")


# ---------------------------------------------------------------------------
# Door Type Classification
# ---------------------------------------------------------------------------
SMALL_KEY_DOOR_IDS = {0x1C, 0x20, 0x22, 0x24, 0x26}
SMALL_KEY_STAIR_IDS = {0x20, 0x22, 0x24, 0x26}
BIG_KEY_DOOR_IDS = {0x1E, 0x2C}
SHUTTER_DOOR_IDS = {0x18, 0x36, 0x38, 0x44, 0x48, 0x4A}
BOMBABLE_DOOR_IDS = {0x28, 0x2A, 0x2E, 0x30}
SPECIAL_GATE_DOOR_IDS = {0x1A, 0x32}
EXIT_OR_MARKER_DOOR_IDS = {0x04, 0x0A, 0x0C, 0x0E, 0x10, 0x12, 0x14, 0x16}

CARDINAL_DELTA = {"North": -0x10, "South": 0x10, "West": -0x01, "East": 0x01}

# Pot / liftable secret item IDs (`yaze/src/zelda3/overworld/overworld_item.h:135-164`)
POT_ITEM_SMALL_KEY = 0x08
POT_ITEM_HOLE = 0x17
POT_ITEM_SWITCH = 0x1B


def is_outer_door(direction: str, position: int) -> bool:
    """Return True if a door sits on the outer room perimeter rather than an internal seam."""
    pos = position & 0x0F
    if direction in ("North", "West"):
        return pos < 6
    if direction in ("South", "East"):
        return pos >= 6
    return True

# ---------------------------------------------------------------------------
# Object & Tile Semantic Buckets
# ---------------------------------------------------------------------------
OBJECT_BUCKET_MAP: dict[int, str] = {
    # Chests
    0xF99: "chest_small",
    0xFF5: "chest_small",
    0xFB1: "chest_big",
    # Bombable / crack / exploding
    0xFC7: "bombable_wall",
    0xFC8: "bombable_wall",
    0xFE8: "bombable_wall",
    # Floor switches & push blocks
    0x035: "switch_floor_plate",  # RoomDraw_DoorSwitcherer (#_01913F)
    0x11E: "switch_floor_plate",
    0x11F: "switch_floor_plate",
    0xFD0: "switch_floor_plate",
    0x134: "push_block",
    0xFAC: "push_block",
    0x038: "push_block",
    # Torches & braziers
    0x03D: "torch",
    0x055: "torch",
    0x056: "torch",
    0x07F: "torch",
    0x080: "torch",
    0x087: "torch",
    0x11C: "torch",
    0x120: "torch",
    # Pits / holes
    0x0A4: "pit_or_hole",
    0x0C2: "pit_or_hole",
    0x0C3: "pit_or_hole",
    0xFE6: "pit_or_hole",
    0xF90: "pit_or_hole",
    0xF91: "pit_or_hole",
    0xFF9: "pit_or_hole",
    # Spikes / hazards
    0x0DE: "spike_or_bumper_hazard",
    0x0DF: "spike_or_bumper_hazard",
    0xFE4: "spike_or_bumper_hazard",
    0xFE5: "spike_or_bumper_hazard",
    # Water
    0x0C8: "water_or_deep",
    0x0C9: "water_or_deep",
    0x0D9: "water_or_deep",
    0x0E7: "water_or_deep",
    # Warp tiles
    0xFCA: "warp_tile",
    0xFCF: "warp_tile",
    # Conveyors / Ice
    0x0CA: "conveyor_or_ice",
    0x0D1: "conveyor_or_ice",
    0x0D2: "conveyor_or_ice",
    0x0E3: "conveyor_or_ice",
    0x0E4: "conveyor_or_ice",
    0x0E5: "conveyor_or_ice",
    0x0E6: "conveyor_or_ice",
    # Crystal pegs / switch crystal blockers
    0x092: "switch_crystal",
    0x093: "switch_crystal",
    0x0B8: "switch_crystal",
    0x0B9: "switch_crystal",
    # Somaria / Minecart paths
    0x050: "somaria_track",
    0x07C: "somaria_track",
    **{oid: "somaria_track" for oid in range(0xF83, 0xF90)},
    # Pots / Hammer pegs
    0xFAF: "pot_or_skull",
    0xF96: "pot_or_skull",
    # Staircases
    0x12D: "staircase_interroom",
    0x12E: "staircase_interroom",
    0x12F: "staircase_interroom",
    0x130: "staircase_interroom",
    0x138: "staircase_interroom",
    0x139: "staircase_interroom",
    0x13A: "staircase_interroom",
    0x13B: "staircase_interroom",
    0x131: "staircase_intraroom",
    0x132: "staircase_intraroom",
    0xF9C: "staircase_intraroom",
    0xF9D: "staircase_intraroom",
}

# ---------------------------------------------------------------------------
# Sprite Classification & Threat Weights (Grounded in Vanilla + Oracle Catalog)
# ---------------------------------------------------------------------------
BOSS_SPRITE_IDS = {
    0x09: 4.5,   # Moldorm (small/boss context) - checked alongside name
    0x53: 4.5,   # ArmosKnight
    0x54: 4.5,   # Lanmolas
    0x7A: 5.0,   # Agahnim
    0x88: 5.0,   # Mothula
    0x8C: 5.0,   # Arrghus
    0x92: 5.0,   # Helmasaur
    0xA2: 5.0,   # Kholdstare
    0xBD: 5.0,   # Vitreous
    0xCB: 5.0,   # Trinexx 1
    0xCC: 3.0,   # Trinexx 2
    0xCD: 3.0,   # Trinexx 3
    0xCE: 5.5,   # Blind
    0xD6: 6.0,   # Ganon
    0xBE: 4.5,   # Oracle GBC Miniboss (Big Tektite / Dodongo / Kholdstare / Gleeok)
}

MINIBOSS_SPRITE_IDS = {0xBE, 0x8C, 0x53, 0x54, 0x09}

HAZARD_SPRITE_IDS = {
    0x03, 0x15, 0x1C, 0x5B, 0x5C, 0x5D, 0x5F, 0x60, 0x61, 0x66, 0x67,
    0x68, 0x69, 0x7E, 0x7F, 0x8A, 0x95, 0x96, 0x97, 0xA3, 0xA4, 0xC3,
    0xC5, 0xC6, 0xC7,
}

INTERACTIVE_PROP_SPRITE_IDS = {
    0x04, 0x05, 0x06, 0x07, 0x1E, 0x21, 0x38, 0xA3, 0xAE, 0xAF, 0xB0,
    0xB1, 0xD1, 0xE4, 0xEB,
}

NPC_NEUTRAL_SPRITE_IDS = {
    0x0B, 0x1A, 0x1F, 0x25, 0x28, 0x31, 0x32, 0x33, 0x35, 0x37, 0x3A,
    0x65, 0x72, 0x73, 0x76, 0x78, 0x9A, 0xAD, 0xB2, 0xB5, 0xBB, 0xBC,
    0xC1, 0xC8, 0xE3, 0xE8, 0xE9, 0xEE, 0xF2,
}

ENEMY_TIER1_IDS = {
    0x23, 0x24, 0x42, 0x6D, 0x6E, 0x6F, 0x71, 0x81, 0x8F, 0x9D, 0x08,
    0x0A, 0x10, 0x17, 0x18, 0x19, 0x20, 0x29, 0x63, 0x64,
}

ENEMY_TIER3_IDS = {
    0x11, 0x16, 0x1D, 0x44, 0x47, 0x48, 0x49, 0x4B, 0x4D, 0x6A, 0x7C,
    0x83, 0x84, 0x86, 0x8B, 0x91, 0x9B, 0xA1, 0xA5, 0xA6, 0xB4, 0xCA,
}

NON_ENEMY_SPRITE_IDS = HAZARD_SPRITE_IDS | INTERACTIVE_PROP_SPRITE_IDS | NPC_NEUTRAL_SPRITE_IDS

# Oracle custom combat enemies (`Data/sprite_catalog.json`) whose sprite IDs
# overlap vanilla ALTTP switches, hazards, or Trinexx segments when `is_oracle=True`.
ORACLE_CUSTOM_COMBAT_SPRITES: dict[int, tuple[str, float]] = {
    0x05: ("enemy_tier1", 0.9),  # Sprite_HelmetChuchu
    0x1D: ("enemy_tier3", 2.4),  # Sprite_Darknut
    0x2C: ("enemy_tier2", 1.6),  # Sprite_Goriya
    0x86: ("enemy_tier3", 2.4),  # Sprite_DekuBaba
    0x9C: ("enemy_tier2", 1.6),  # Sprite_PigMoblin
    0xA4: ("enemy_tier2", 1.6),  # Sprite_PolsVoice
    0xA8: ("enemy_tier2", 1.6),  # Sprite_AntiKirby
    0xA9: ("enemy_tier3", 2.4),  # Sprite_Wolfos
    0xAB: ("enemy_tier1", 0.9),  # Sprite_CheepCheep
    0xAE: ("enemy_tier1", 0.9),  # Sprite_SeaUrchin
    0xB1: ("enemy_tier2", 1.6),  # Sprite_Puffstool
    0xB4: ("enemy_tier3", 2.4),  # Sprite_NightPoe
    0xCC: ("enemy_tier2", 1.6),  # Sprite_Booki
    0xCD: ("enemy_tier3", 2.4),  # Sprite_ThunderGhost
}

OBJECT_BUCKETS_ALL = (
    "small_key_door",
    "big_key_door",
    "shutter_door",
    "bombable_wall",
    "chest_small",
    "chest_big",
    "switch_crystal",
    "switch_floor_plate",
    "push_block",
    "torch",
    "pit_or_hole",
    "spike_or_bumper_hazard",
    "water_or_deep",
    "warp_tile",
    "conveyor_or_ice",
    "somaria_track",
    "pot_or_skull",
    "staircase_interroom",
    "staircase_intraroom",
)

ROOM_NUMERIC_METRICS = (
    "objects_total",
    "enemy_count",
    "hazard_sprite_count",
    "distinct_enemy_types",
    "weighted_threat",
    "door_count",
    "chest_count",
    "walkable_ratio",
    "interior_walkable_ratio",
    "pit_ratio",
    "hazard_ratio",
    "puzzle_type_count",
    "complexity_score",
    "threat_score",
)


def load_sprite_catalog(path: Path = DEFAULT_SPRITE_CATALOG) -> dict[int, dict[str, Any]]:
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    out: dict[int, dict[str, Any]] = {}
    for entry in raw.get("sprites", {}).values():
        dec = entry.get("id_dec")
        if isinstance(dec, int):
            out[dec] = entry
    return out


def classify_sprite(
    sprite_id: int,
    name: str,
    *,
    is_oracle: bool = False,
    is_boss_room_hint: bool = False,
    is_miniboss_room_hint: bool = False,
    catalog: dict[int, dict[str, Any]] | None = None,
) -> tuple[str, float]:
    """Return `(bucket, threat_weight)` for a room sprite."""
    if is_oracle and sprite_id in ORACLE_CUSTOM_COMBAT_SPRITES:
        return ORACLE_CUSTOM_COMBAT_SPRITES[sprite_id]
    lname = (name or "").lower()
    if sprite_id in BOSS_SPRITE_IDS:
        if sprite_id == 0x09 and not is_boss_room_hint and not is_miniboss_room_hint and "boss" not in lname:
            return ("enemy_tier2", 1.8)
        if sprite_id == 0xBE and "boss" not in lname:
            return ("miniboss", 3.5)
        if is_miniboss_room_hint and sprite_id in (0x09, 0x53, 0x54):
            return ("miniboss", 3.5)
        if sprite_id in (0x53, 0x54) and not is_boss_room_hint and "boss" not in lname:
            return ("miniboss", 3.2)
        return ("boss", BOSS_SPRITE_IDS[sprite_id])
    if sprite_id in HAZARD_SPRITE_IDS or any(
        k in lname for k in ("blade", "laser", "shooter", "spike", "cannon", "roller", "bubble")
    ):
        return ("hazard_sprite", 1.2)
    if sprite_id in INTERACTIVE_PROP_SPRITE_IDS or any(
        k in lname for k in ("switch", "pipe", "lever", "rail", "transform", "fairy")
    ):
        if sprite_id in (0xE3, 0xC8):
            return ("npc_or_neutral", 0.0)
        return ("interactive_prop", 0.0)
    if sprite_id in NPC_NEUTRAL_SPRITE_IDS or any(
        k in lname for k in ("fairy", "oldman", "woman", "shop", "zelda", "priest", "chicken")
    ):
        return ("npc_or_neutral", 0.0)
    if sprite_id in ENEMY_TIER3_IDS or any(
        k in lname for k in ("wizzrobe", "darknut", "knight", "lizard", "hinox", "lynel", "slug", "poe", "ghost")
    ):
        return ("enemy_tier3", 2.4)
    if sprite_id in ENEMY_TIER1_IDS:
        return ("enemy_tier1", 0.9)
    if catalog and sprite_id in catalog:
        gname = str(catalog[sprite_id].get("group", "")).lower()
        if any(k in gname for k in ("npc", "elder", "vendor", "fairy", "town", "village")):
            return ("npc_or_neutral", 0.0)
        if any(k in gname for k in ("switch", "lever", "track", "portal", "pad")):
            return ("interactive_prop", 0.0)
        if "boss" in gname:
            return ("boss", 4.5)
    return ("enemy_tier2", 1.6)


def classify_vanilla_room_dungeon(room_id: int, room_name: str) -> tuple[str, str]:
    """Return `(dungeon_id, tier)` for a vanilla ALTTP room."""
    clean = (room_name or "").strip()
    for did, meta in VANILLA_DUNGEONS.items():
        if clean in meta.get("exclude_names", ()):
            continue
        if any(clean.startswith(p) for p in meta["prefixes"]):
            return did, str(meta["tier"])
    if any(clean.startswith(p) for p in UNUSED_PREFIXES) or not clean:
        return ("unused_or_special", "non_dungeon")
    return ("overworld_cave_or_house", "non_dungeon")


def parse_z3ed_json(stdout: str) -> dict[str, Any]:
    idx = stdout.find("{")
    if idx < 0:
        raise ValueError(f"z3ed output missing JSON object: {stdout[:200]!r}")
    return json.loads(stdout[idx:])


def fetch_room_z3ed_bundle(
    z3ed: str,
    rom_path: Path,
    room_id: int,
    *,
    tile_rom_path: Path | None = None,
) -> tuple[int, dict[str, Any], dict[str, Any]]:
    """Fetch `dungeon-describe-room` and `dungeon-tile-types` for `room_id`."""
    desc_cmd = [
        z3ed,
        "dungeon-describe-room",
        f"--room=0x{room_id:03X}",
        f"--rom={rom_path}",
        "--format=json",
        "--include-objects",
        "--include-relationships",
        "--include-staircase-resolution",
    ]
    desc_res = subprocess.run(desc_cmd, capture_output=True, text=True, check=True)
    desc = parse_z3ed_json(desc_res.stdout)

    tt_rom = tile_rom_path or rom_path
    tt_cmd = [
        z3ed,
        "dungeon-tile-types",
        f"--room=0x{room_id:03X}",
        f"--rom={tt_rom}",
        "--layer=both",
        "--format=json",
    ]
    tt_res = subprocess.run(tt_cmd, capture_output=True, text=True, check=True)
    tt = parse_z3ed_json(tt_res.stdout)
    return room_id, desc, tt


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 4)
    idx = (len(sorted_vals) - 1) * pct
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return round(sorted_vals[lo], 4)
    frac = idx - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac, 4)


def summarize_distribution(values: list[float]) -> dict[str, float | int]:
    s = sorted(float(v) for v in values)
    if not s:
        return {"count": 0, "p10": 0.0, "p25": 0.0, "p50": 0.0, "p75": 0.0, "p90": 0.0, "mean": 0.0, "std": 0.0}
    mean = statistics.fmean(s)
    std = statistics.pstdev(s) if len(s) > 1 else 0.0
    return {
        "count": len(s),
        "p10": _percentile(s, 0.10),
        "p25": _percentile(s, 0.25),
        "p50": _percentile(s, 0.50),
        "p75": _percentile(s, 0.75),
        "p90": _percentile(s, 0.90),
        "mean": round(mean, 4),
        "std": round(std, 4),
    }


OPPOSITE_DIR = {"North": "South", "South": "North", "West": "East", "East": "West"}
WALK_BORDER_TILES = {0x00, 0x08, 0x09, 0x1C, 0x1D, 0x80, 0x81, 0x82, 0x83, 0x84, 0x8E}
WALL_FRAME_TILES = {0x01, 0x02, 0x04}


def _detect_open_borders(upper: dict[str, Any] | None, lower: dict[str, Any] | None) -> list[str]:
    """Detect half-aligned borderless multi-room passages & BG2 underpasses across N/S/W/E."""
    def parse_rows(ly: dict[str, Any] | None) -> list[bytes]:
        if not ly or "rows" not in ly:
            return []
        return [bytes.fromhex(r) for r in ly["rows"]]

    u_rows = parse_rows(upper)
    l_rows = parse_rows(lower)
    if len(u_rows) != 64:
        return []

    def strip_vals(rows: list[bytes], d: str, rng: range) -> list[int]:
        if d == "North":
            return [rows[y][x] for y in (0, 1) for x in rng]
        if d == "South":
            return [rows[y][x] for y in (62, 63) for x in rng]
        if d == "West":
            return [rows[y][x] for y in rng for x in (0, 1)]
        return [rows[y][x] for y in rng for x in (62, 63)]

    halves = (("a", range(4, 30)), ("b", range(34, 60)))
    open_dirs: list[str] = []
    for d in ("North", "South", "West", "East"):
        for half_label, rng in halves:
            uv = strip_vals(u_rows, d, rng)
            if sum(1 for v in uv if v in WALK_BORDER_TILES) >= 4:
                open_dirs.append(f"{d}:{half_label}")
                continue
            if len(l_rows) == 64:
                lv = strip_vals(l_rows, d, rng)
                if sum(1 for v in lv if v == 0x00) >= 4 and sum(1 for v in lv if v in WALL_FRAME_TILES) >= 4:
                    open_dirs.append(f"{d}:{half_label}")
    return open_dirs


def _extract_tile_metrics(tt: dict[str, Any], bg2_mode: int, custom_types: set[int] | None = None) -> dict[str, Any]:
    """Summarize strictly disjoint collision/terrain coverage across upper & active BG2."""
    layers = tt.get("layers", [])
    upper = next((ly for ly in layers if ly.get("layer") == "upper"), None)
    lower = next((ly for ly in layers if ly.get("layer") == "lower"), None)

    def count_layer(ly: dict[str, Any] | None) -> Counter[int]:
        c: Counter[int] = Counter()
        if not ly:
            return c
        for tc in ly.get("type_counts", []):
            tid = int(str(tc["type"]), 16)
            c[tid] += int(tc.get("cells", 0))
        return c

    uc = count_layer(upper)
    lc = count_layer(lower)
    total = max(1, sum(uc.values()))

    # Strictly disjoint terrain classes (no overlap between walkable, water, and interactive)
    dry_walkable_ids = {0x00, 0x10, 0x1C, 0x1D, 0x22, 0x23, 0x24, 0x25}
    shallow_water_ids = {0x08, 0x09, 0x0E, 0x0F}
    deep_water_ids = {0x40, 0x48, 0x49, 0x4A}
    water_ids = shallow_water_ids | deep_water_ids
    traversable_ids = dry_walkable_ids | shallow_water_ids
    pit_ids = {0x20}
    hazard_ids = {0x60, 0x61, 0x62, 0x63}
    interactive_ids = set(range(0x64, 0x80))
    torch_tile_ids = set(range(0xC0, 0xD0))
    switch_tile_ids = {0x23}
    rail_ids = set(route_audit.RAIL_ATTRS)
    void_wall_ids = {0x01, 0x02, 0x03, 0x04}

    bg2_active = bool(bg2_mode != 0 or any(tid != 0x00 and tid != 0x01 for tid in lc))

    walkable_cells = sum(uc[t] for t in traversable_ids)
    deep_water_cells = sum(uc[t] for t in deep_water_ids)
    pit_cells = sum(uc[t] for t in pit_ids)
    hazard_cells = sum(uc[t] for t in hazard_ids)
    water_cells = sum(uc[t] for t in water_ids)
    interactive_cells = sum(uc[t] for t in interactive_ids)
    torch_cells = sum(uc[t] for t in torch_tile_ids) + sum(lc[t] for t in torch_tile_ids)
    switch_tile_cells = sum(uc[t] for t in switch_tile_ids) + sum(lc[t] for t in switch_tile_ids)
    rail_cells = sum(uc[t] for t in rail_ids)
    custom_vec_cells = sum(uc[t] for t in (custom_types or set()))

    # Measure traversable fraction over active 24x24 quadrant interiors so walls, pillars,
    # statues, pits, hazards, and deep water are counted disjointly once per cell.
    u_rows = [bytes.fromhex(r) for r in upper["rows"]] if (upper and "rows" in upper) else []
    if len(u_rows) == 64:
        active_interior_cells = 0
        interior_traversable = 0
        for qy in (0, 32):
            for qx in (0, 32):
                q_cells = [u_rows[y][x] for y in range(qy + 4, qy + 28) for x in range(qx + 4, qx + 28)]
                non_void = sum(1 for v in q_cells if v not in void_wall_ids)
                if non_void >= 16:
                    active_interior_cells += len(q_cells)
                    interior_traversable += sum(1 for v in q_cells if v in traversable_ids)
        if active_interior_cells > 0:
            interior_walkable_ratio = round(interior_traversable / active_interior_cells, 4)
        else:
            interior_walkable_ratio = 0.0
    else:
        disjoint_den = max(1, walkable_cells + deep_water_cells + pit_cells + hazard_cells + interactive_cells)
        interior_walkable_ratio = round(walkable_cells / disjoint_den, 4)

    open_borders = _detect_open_borders(upper, lower)
    return {
        "total_cells": total,
        "walkable_cells": walkable_cells,
        "pit_cells": pit_cells,
        "hazard_cells": hazard_cells,
        "water_cells": water_cells,
        "interactive_cells": interactive_cells,
        "torch_cells": torch_cells,
        "switch_tile_cells": switch_tile_cells,
        "rail_cells": rail_cells,
        "custom_vector_cells": custom_vec_cells,
        "walkable_ratio": round(walkable_cells / total, 4),
        "interior_walkable_ratio": interior_walkable_ratio,
        "pit_ratio": round(pit_cells / total, 4),
        "hazard_ratio": round(hazard_cells / total, 4),
        "water_ratio": round(water_cells / total, 4),
        "interactive_ratio": round(interactive_cells / total, 4),
        "bg2_active": bg2_active,
        "open_borders": open_borders,
        "has_custom_collision": bool(tt.get("has_custom_collision", False)),
        "custom_collision_cells": int(tt.get("custom_collision_cells", 0)),
        "upper_type_hexes": sorted(f"0x{t:02X}" for t, cnt in uc.items() if cnt > 0),
    }


def _parse_stair_targets(desc: dict[str, Any], hdr: bytes, *, has_interroom_stair_obj: bool = False) -> list[int]:
    targets: list[int] = []
    res = desc.get("staircase_resolution", {}) or {}
    for entry in res.get("objects", []):
        if isinstance(entry, dict):
            tgt = (
                entry.get("destination_room")
                or entry.get("target_room")
                or entry.get("vanilla_destination_room")
            )
            if isinstance(tgt, int) and tgt not in targets:
                targets.append(tgt)
            elif isinstance(tgt, str) and tgt:
                val = int(tgt, 0)
                if val not in targets:
                    targets.append(val)
    for st in desc.get("staircases", []):
        m = re.search(r"To\s+(\d+|0x[0-9A-Fa-f]+)", str(st.get("label", "")))
        if m:
            val = int(m.group(1), 0)
            if val not in targets:
                targets.append(val)
    if len(hdr) >= 14:
        for sb in hdr[10:14]:
            if sb not in (0, 0xFF) and sb not in targets and (desc.get("staircases") or has_interroom_stair_obj):
                targets.append(sb)
    return targets


PRIMARY_PUZZLE_TYPES = frozenset({
    "push_block",
    "crystal_switch",
    "floor_switch",
    "torch_light",
    "water_control",
    "somaria_or_track",
    "minish_or_custom",
    "chest_reveal",
})

PUZZLE_TAG_CATS = frozenset({
    "switch_shutter",
    "torch_puzzle",
    "push_block",
    "water_level",
    "moving_floor_or_wall",
    "holes_trigger",
    "chest_holes",
    "chest_spawn",
    "oracle_custom_floor_puzzle",
    "oracle_custom_minish_switch",
    "oracle_custom_somaria_socket",
    "oracle_custom_thin_ice_crumble",
    "oracle_custom_minish_shutter",
    "oracle_custom_cart_shutters",
    "oracle_custom_handler",
})


def _classify_room_role(
    *,
    room_id: int,
    room_name: str,
    is_entrance: bool,
    is_boss_override: bool = False,
    is_miniboss_override: bool = False,
    tag1_cat: str,
    tag2_cat: str,
    enemy_count: int,
    hazard_sprite_count: int,
    boss_count: int,
    miniboss_count: int,
    npc_count: int,
    chest_total: int,
    big_chest: int,
    outer_door_count: int,
    stair_targets: list[int],
    puzzle_types: list[str],
    buckets: dict[str, int],
    tiles: dict[str, Any],
    is_dark: bool = False,
) -> str:
    lname = (room_name or "").lower()
    if is_miniboss_override or (miniboss_count > 0 and boss_count == 0) or "miniboss" in lname:
        return "miniboss"
    if is_boss_override or boss_count > 0 or "[boss]" in lname or (tag1_cat == "boss_gate" and enemy_count > 0):
        return "boss"
    if is_entrance:
        return "entrance"
    if npc_count > 0 and enemy_count == 0:
        return "safe_or_npc"
    cats = {tag1_cat, tag2_cat}
    has_primary_puzzle = any(p in PRIMARY_PUZZLE_TYPES for p in puzzle_types)
    has_puzzle_tag = bool(cats & PUZZLE_TAG_CATS)
    if (big_chest > 0 or chest_total > 0) and enemy_count <= 2 and buckets.get("shutter_door", 0) == 0 and not has_primary_puzzle and not has_puzzle_tag:
        return "reward_vault"
    if outer_door_count >= 4 or (outer_door_count >= 3 and len(stair_targets) >= 1 and enemy_count <= 3):
        return "hub"
    is_kill_gate = bool(cats & {"kill_shutter", "kill_chest", "kill_push_block"})
    if is_kill_gate and not has_puzzle_tag and not has_primary_puzzle:
        return "combat_arena"
    if (has_puzzle_tag or has_primary_puzzle) and enemy_count <= 5:
        return "puzzle_room"
    if (
        enemy_count + hazard_sprite_count >= 6
        or tiles["hazard_ratio"] >= 0.03
        or buckets.get("conveyor_or_ice", 0) > 0
        or (is_dark and enemy_count >= 2)
    ) and (enemy_count + hazard_sprite_count >= 2):
        return "gauntlet_corridor"
    if enemy_count >= 2 or is_kill_gate:
        return "combat_arena"
    return "connector_or_stairwell"


def extract_room_features(
    room_id: int,
    desc: dict[str, Any],
    tt: dict[str, Any],
    raw_rom: bytes,
    *,
    dungeon_id: str,
    tier: str,
    is_oracle: bool = False,
    is_entrance_override: bool = False,
    is_boss_override: bool = False,
    is_miniboss_override: bool = False,
    custom_vectors: set[int] | None = None,
    sprite_catalog: dict[int, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build normalized feature vector dict for a single dungeon/special room."""
    props = desc.get("properties", {}) or {}
    tag1 = int(props.get("tag1", 0))
    tag2 = int(props.get("tag2", 0))
    tag1_cat, tag1_label = classify_room_tag(tag1, is_oracle=is_oracle)
    tag2_cat, tag2_label = classify_room_tag(tag2, is_oracle=is_oracle)

    hdr_pc_raw = (desc.get("inspection") or {}).get("room_header_pc")
    hdr = b""
    if hdr_pc_raw is not None:
        hdr_pc = int(str(hdr_pc_raw), 0)
        if 0 <= hdr_pc <= len(raw_rom) - 14:
            hdr = raw_rom[hdr_pc:hdr_pc + 14]
    holewarp = int(hdr[9]) if len(hdr) >= 10 else 0

    buckets: dict[str, int] = {b: 0 for b in OBJECT_BUCKETS_ALL}
    for ob in desc.get("objects", []):
        oid = int(str(ob.get("object_id", "0")), 0)
        b = OBJECT_BUCKET_MAP.get(oid)
        if b:
            buckets[b] += 1

    doors_parsed: list[dict[str, Any]] = []
    outer_door_count = 0
    for dr in desc.get("doors", []):
        tid = int(str(dr.get("type_id", "0")), 0)
        direction = str(dr.get("direction", ""))
        position = int(dr.get("position", 0))
        outer = is_outer_door(direction, position)
        slot = (position & 0x0F) % 3
        if outer and tid not in EXIT_OR_MARKER_DOOR_IDS:
            outer_door_count += 1
        if tid in SMALL_KEY_DOOR_IDS:
            buckets["small_key_door"] += 1
        elif tid in BIG_KEY_DOOR_IDS:
            buckets["big_key_door"] += 1
        elif tid in SHUTTER_DOOR_IDS:
            buckets["shutter_door"] += 1
        elif tid in BOMBABLE_DOOR_IDS:
            buckets["bombable_wall"] += 1
        target = None
        if (
            outer
            and direction in CARDINAL_DELTA
            and room_id < 0x100
            and tid not in EXIT_OR_MARKER_DOOR_IDS
            and tid not in SMALL_KEY_STAIR_IDS
        ):
            target = room_id + CARDINAL_DELTA[direction]
            if not (0 <= target < 0x100):
                target = None
        elif (
            is_oracle
            and outer
            and 0x128 <= room_id < 0x140
            and direction in ("East", "West")
            and tid not in EXIT_OR_MARKER_DOOR_IDS
            and tid not in SMALL_KEY_STAIR_IDS
        ):
            cand = room_id + CARDINAL_DELTA[direction]
            if (cand >> 4) == (room_id >> 4) and 0x128 <= cand < 0x140:
                target = cand
        doors_parsed.append({
            "direction": direction,
            "type_id": f"0x{tid:02X}",
            "type": str(dr.get("type", "")),
            "position": position,
            "slot": slot,
            "is_outer": outer,
            "target_room": target,
            "is_small_key": tid in SMALL_KEY_DOOR_IDS,
            "is_big_key": tid in BIG_KEY_DOOR_IDS,
            "is_shutter": tid in SHUTTER_DOOR_IDS,
            "is_bombable": tid in BOMBABLE_DOOR_IDS,
            "is_special_gate": tid in SPECIAL_GATE_DOOR_IDS,
            "is_exit_marker": tid in EXIT_OR_MARKER_DOOR_IDS,
        })

    # Parse pot/liftable secrets (`0x08` Small Key, `0x17` Hole, `0x1B` Switch)
    pot_small_keys = 0
    pot_holes = 0
    pot_switches = 0
    for it in (desc.get("pot_items") or {}).get("items", []):
        iid = int(str(it.get("item_id", "0")), 0) & 0x7F
        if iid == POT_ITEM_SMALL_KEY:
            pot_small_keys += 1
        elif iid == POT_ITEM_HOLE:
            pot_holes += 1
        elif iid == POT_ITEM_SWITCH:
            pot_switches += 1

    room_name = str(desc.get("room_name", f"Room 0x{room_id:03X}"))
    is_miniboss_hint = is_miniboss_override or (tag1 == 0x3F or tag2 == 0x3F) or ("miniboss" in room_name.lower())
    is_boss_hint = (
        is_boss_override
        or ("[boss]" in room_name.lower())
        or (("boss_gate" in (tag1_cat, tag2_cat)) and not is_miniboss_hint)
    )

    sprites_raw = desc.get("sprites", [])
    sprite_counts: Counter[str] = Counter()
    enemy_type_counts: Counter[int] = Counter()
    clone_key_counts: Counter[str] = Counter()
    distinct_enemies: set[int] = set()
    weighted_threat = 0.0
    small_key_drops = 0
    big_key_drops = 0
    freestanding_small_keys = 0
    for sp in sprites_raw:
        sid = int(str(sp.get("sprite_id", "0")), 0)
        sname = str(sp.get("name", ""))
        subtype = int(sp.get("subtype", 0))
        kd = int(sp.get("key_drop", 0))
        if kd == 1:
            small_key_drops += 1
        elif kd == 2:
            big_key_drops += 1
        elif sid == 0xE4:
            freestanding_small_keys += 1
        sbucket, wt = classify_sprite(
            sid,
            sname,
            is_oracle=is_oracle,
            is_boss_room_hint=is_boss_hint,
            is_miniboss_room_hint=is_miniboss_hint,
            catalog=sprite_catalog,
        )
        sprite_counts[sbucket] += 1
        weighted_threat += wt
        if sbucket.startswith("enemy") or sbucket in ("boss", "miniboss"):
            distinct_enemies.add(sid)
            if sbucket.startswith("enemy"):
                enemy_type_counts[sid] += 1
                # Sprite $EF (Poltergeist) dispatches 18 distinct haunted furniture props by subtype.
                clone_key = f"0x{sid:02X}:sub0x{subtype:02X}" if sid == 0xEF else f"0x{sid:02X}"
                clone_key_counts[clone_key] += 1

    max_single_enemy_id = None
    max_single_enemy_count = 0
    if clone_key_counts:
        max_single_enemy_id, max_single_enemy_count = clone_key_counts.most_common(1)[0]

    key_drop_count = small_key_drops + big_key_drops
    enemy_count = (
        sprite_counts["enemy_tier1"]
        + sprite_counts["enemy_tier2"]
        + sprite_counts["enemy_tier3"]
        + sprite_counts["boss"]
        + sprite_counts["miniboss"]
    )

    chests_list = desc.get("chests", [])
    small_key_chests = sum(1 for c in chests_list if "small key" in str(c.get("item_name", "")).lower())
    big_key_chests = sum(1 for c in chests_list if "big key" in str(c.get("item_name", "")).lower())
    big_chest_count = buckets["chest_big"]
    small_chest_count = buckets["chest_small"]
    chest_total = max(len(chests_list), small_chest_count + big_chest_count)

    stair_targets = _parse_stair_targets(
        desc, hdr, has_interroom_stair_obj=(buckets["staircase_interroom"] > 0)
    )
    bg2_mode = int(props.get("bg2_mode", 0))
    tiles = _extract_tile_metrics(tt, bg2_mode, custom_types=custom_vectors)
    is_dark = bool(props.get("is_dark", False))

    # Multi-label puzzle derivation
    puzzle_types: list[str] = []
    cats = {tag1_cat, tag2_cat}
    if cats & {"kill_shutter", "kill_chest", "kill_push_block"}:
        puzzle_types.append("kill_all")
    if "push_block" in cats or "kill_push_block" in cats or buckets["push_block"] > 0:
        puzzle_types.append("push_block")
    if buckets["switch_crystal"] > 0:
        puzzle_types.append("crystal_switch")
    if buckets["switch_floor_plate"] > 0 or pot_switches > 0 or "switch_shutter" in cats:
        puzzle_types.append("floor_switch")
    if "torch_puzzle" in cats or (buckets["torch"] > 0 and is_dark):
        puzzle_types.append("torch_light")
    if buckets["bombable_wall"] > 0:
        puzzle_types.append("bomb_wall")
    if holewarp != 0 and holewarp != room_id and (tiles["pit_cells"] > 0 or buckets["pit_or_hole"] > 0 or pot_holes > 0):
        puzzle_types.append("multi_floor_drop")
    if "water_level" in cats or (buckets["water_or_deep"] > 0 and tiles["water_ratio"] > 0.04):
        puzzle_types.append("water_control")
    if buckets["somaria_track"] > 0 or tiles["rail_cells"] > 0 or "oracle_custom_somaria_socket" in cats or "oracle_custom_cart_shutters" in cats:
        puzzle_types.append("somaria_or_track")
    if buckets["conveyor_or_ice"] > 0 or "oracle_custom_thin_ice_crumble" in cats:
        puzzle_types.append("ice_or_conveyor")
    if is_dark:
        puzzle_types.append("dark_room")
    if any(c.startswith("oracle_custom_minish") or c == "oracle_custom_handler" for c in cats):
        puzzle_types.append("minish_or_custom")
    if not puzzle_types and cats & {"chest_spawn", "chest_holes"}:
        puzzle_types.append("chest_reveal")

    objects_total = int(props.get("object_count", len(desc.get("objects", []))))
    door_count = len(doors_parsed)

    # Threat & complexity scores (empirical 0..10 scale)
    raw_threat = (
        weighted_threat
        + 8.0 * tiles["hazard_ratio"]
        + 4.0 * tiles["pit_ratio"]
        + (1.5 if is_dark and enemy_count > 0 else 0.0)
    )
    threat_score = round(min(10.0, raw_threat / 2.2), 3)
    raw_complexity = (
        objects_total / 40.0
        + len(puzzle_types) * 1.15
        + (1.0 if tag1 != 0 else 0.0)
        + (0.75 if tag2 != 0 else 0.0)
        + door_count * 0.45
        + (0.8 if tiles["bg2_active"] else 0.0)
    )
    complexity_score = round(min(10.0, raw_complexity), 3)

    role = _classify_room_role(
        room_id=room_id,
        room_name=room_name,
        is_entrance=is_entrance_override,
        is_boss_override=is_boss_override,
        is_miniboss_override=is_miniboss_override,
        tag1_cat=tag1_cat,
        tag2_cat=tag2_cat,
        enemy_count=enemy_count,
        hazard_sprite_count=sprite_counts["hazard_sprite"],
        boss_count=sprite_counts["boss"],
        miniboss_count=sprite_counts["miniboss"],
        npc_count=sprite_counts["npc_or_neutral"],
        chest_total=chest_total,
        big_chest=big_chest_count,
        outer_door_count=outer_door_count,
        stair_targets=stair_targets,
        puzzle_types=puzzle_types,
        buckets=buckets,
        tiles=tiles,
        is_dark=is_dark,
    )

    return {
        "room_id": room_id,
        "room_hex": f"0x{room_id:03X}",
        "room_name": room_name,
        "dungeon_id": dungeon_id,
        "tier": tier,
        "role": role,
        "header": {
            "blockset": int(props.get("blockset", 0)),
            "spriteset": int(props.get("spriteset", 0)),
            "palette": int(props.get("palette", 0)),
            "layout": int(props.get("layout", 0)),
            "bg2": bg2_mode,
            "collision": int(props.get("collision_mode", 0)),
            "effect": int(props.get("effect", 0)),
            "is_dark": is_dark,
            "tag1": tag1,
            "tag2": tag2,
            "tag1_hex": f"0x{tag1:02X}",
            "tag2_hex": f"0x{tag2:02X}",
            "tag1_category": tag1_cat,
            "tag2_category": tag2_cat,
            "tag1_label": tag1_label,
            "tag2_label": tag2_label,
            "holewarp": holewarp,
            "holewarp_hex": f"0x{holewarp:03X}" if holewarp else "0x000",
        },
        "objects_total": objects_total,
        "object_buckets": buckets,
        "doors": doors_parsed,
        "door_count": door_count,
        "outer_door_count": outer_door_count,
        "locked_small_count": buckets["small_key_door"],
        "locked_big_count": buckets["big_key_door"],
        "shutter_count": buckets["shutter_door"],
        "bombable_count": buckets["bombable_wall"],
        "stair_targets": stair_targets,
        "chests": {
            "small_count": small_chest_count,
            "big_count": big_chest_count,
            "total": chest_total,
            "small_key_chests": small_key_chests,
            "big_key_chests": big_key_chests,
            "items": [c.get("item_name", "") for c in chests_list],
        },
        "pot_items": {
            "small_keys": pot_small_keys,
            "holes": pot_holes,
            "switches": pot_switches,
        },
        "sprites": {
            "total": len(sprites_raw),
            "enemy_count": enemy_count,
            "enemy_tier1": sprite_counts["enemy_tier1"],
            "enemy_tier2": sprite_counts["enemy_tier2"],
            "enemy_tier3": sprite_counts["enemy_tier3"],
            "hazard_sprite_count": sprite_counts["hazard_sprite"],
            "boss_count": sprite_counts["boss"],
            "miniboss_count": sprite_counts["miniboss"],
            "npc_count": sprite_counts["npc_or_neutral"],
            "interactive_prop_count": sprite_counts["interactive_prop"],
            "distinct_enemy_types": len(distinct_enemies),
            "enemy_type_counts": {f"0x{k:02X}": v for k, v in sorted(enemy_type_counts.items())},
            "max_single_enemy_id": max_single_enemy_id,
            "max_single_enemy_count": max_single_enemy_count,
            "weighted_threat": round(weighted_threat, 3),
            "key_drop_count": key_drop_count,
            "small_key_drops": small_key_drops,
            "big_key_drops": big_key_drops,
            "freestanding_small_keys": freestanding_small_keys,
        },
        "tiles": tiles,
        "puzzle_types": puzzle_types,
        "tag_pair": [tag1, tag2],
        "complexity_score": complexity_score,
        "threat_score": threat_score,
        # Aliases promoted for clean metric lookup
        "enemy_count": enemy_count,
        "hazard_sprite_count": sprite_counts["hazard_sprite"],
        "distinct_enemy_types": len(distinct_enemies),
        "weighted_threat": round(weighted_threat, 3),
        "chest_count": chest_total,
        "walkable_ratio": tiles["walkable_ratio"],
        "interior_walkable_ratio": tiles["interior_walkable_ratio"],
        "pit_ratio": tiles["pit_ratio"],
        "hazard_ratio": tiles["hazard_ratio"],
        "puzzle_type_count": len(puzzle_types),
    }


def _deduplicate_small_key_doors(rooms_by_id: dict[int, dict[str, Any]]) -> dict[str, Any]:
    """Count unique small-key barriers, excluding Big Key Door backsides and paired seams."""
    room_set = set(rooms_by_id)
    bk_outer: set[tuple[int, str, int]] = set()
    big_key_doors = 0
    for rid, r in sorted(rooms_by_id.items()):
        big_key_doors += r["locked_big_count"]
        for d in r["doors"]:
            if d["is_big_key"] and d.get("is_outer", True):
                bk_outer.add((rid, d["direction"], int(d.get("slot", 0))))

    seen_outer: set[tuple[int, int, str, int]] = set()
    seen_internal: set[tuple[int, str, int]] = set()
    unique_doors = 0
    raw_doors = 0
    big_key_backsides_excluded = 0
    for rid, r in sorted(rooms_by_id.items()):
        for d in r["doors"]:
            if not d["is_small_key"]:
                continue
            raw_doors += 1
            tid_hex = d.get("type_id", "0x1C")
            direction = d.get("direction", "")
            slot = int(d.get("slot", 0))
            outer = bool(d.get("is_outer", True))
            tgt = d.get("target_room")

            if tid_hex in ("0x20", "0x22", "0x24", "0x26"):
                unique_doors += 1
                continue
            if outer and tgt is not None and tgt in room_set:
                if (tgt, OPPOSITE_DIR.get(direction, ""), slot) in bk_outer:
                    big_key_backsides_excluded += 1
                    continue
                axis = "ns" if direction in ("North", "South") else "ew"
                edge_key = (min(rid, tgt), max(rid, tgt), axis, slot)
                if edge_key not in seen_outer:
                    seen_outer.add(edge_key)
                    unique_doors += 1
            elif not outer:
                axis = "int_ns" if direction in ("North", "South") else "int_ew"
                int_key = (rid, axis, slot)
                if int_key not in seen_internal:
                    seen_internal.add(int_key)
                    unique_doors += 1
            else:
                unique_doors += 1
    return {
        "raw_small_key_doors": raw_doors,
        "unique_small_key_doors": unique_doors,
        "big_key_backsides_excluded": big_key_backsides_excluded,
        "big_key_doors": big_key_doors,
    }


def compute_dungeon_summary(
    dungeon_id: str,
    name: str,
    tier: str,
    rooms: list[dict[str, Any]],
    entrance_rooms: list[int],
    *,
    extra_edges: list[tuple[int, int]] | None = None,
) -> dict[str, Any]:
    """Compute BFS pacing, topology, key economy, and difficulty rating for one dungeon."""
    rooms_by_id = {r["room_id"]: r for r in rooms}
    room_ids = set(rooms_by_id)
    adj: dict[int, set[int]] = {rid: set() for rid in room_ids}
    undirected_adj: dict[int, set[int]] = {rid: set() for rid in room_ids}
    undirected_edges: set[tuple[int, int]] = set()

    for rid, r in rooms_by_id.items():
        for d in r["doors"]:
            tgt = d.get("target_room")
            if tgt is not None and tgt in room_ids and tgt != rid:
                adj[rid].add(tgt)
                adj[tgt].add(rid)
                undirected_adj[rid].add(tgt)
                undirected_adj[tgt].add(rid)
                undirected_edges.add((min(rid, tgt), max(rid, tgt)))
        for st in r["stair_targets"]:
            if st in room_ids and st != rid:
                adj[rid].add(st)
                adj[st].add(rid)
                undirected_adj[rid].add(st)
                undirected_adj[st].add(rid)
                undirected_edges.add((min(rid, st), max(rid, st)))
        hw = r["header"]["holewarp"]
        has_hole_mechanism = (
            r["tiles"]["pit_cells"] > 0
            or r["object_buckets"]["pit_or_hole"] > 0
            or r["object_buckets"]["push_block"] > 0
            or r["object_buckets"]["pot_or_skull"] > 0
            or r.get("pot_items", {}).get("holes", 0) > 0
            or r["object_buckets"]["bombable_wall"] > 0
            or "hole" in r["room_name"].lower()
        )
        if hw in room_ids and hw != rid and has_hole_mechanism:
            # One-way downward pit drop only (never allow BFS to climb up pits)
            adj[rid].add(hw)
            undirected_adj[rid].add(hw)
            undirected_adj[hw].add(rid)
            undirected_edges.add((min(rid, hw), max(rid, hw)))
        if rid < 0x100:
            opp_borders = set(r["tiles"].get("open_borders", ()))
            for tok in opp_borders:
                if ":" in tok:
                    d_name, half = tok.split(":", 1)
                    match_tok = f"{OPPOSITE_DIR[d_name]}:{half}"
                else:
                    d_name = tok
                    match_tok = OPPOSITE_DIR[d_name]
                tgt = rid + CARDINAL_DELTA[d_name]
                if tgt in room_ids and match_tok in rooms_by_id[tgt]["tiles"].get("open_borders", ()):
                    adj[rid].add(tgt)
                    adj[tgt].add(rid)
                    undirected_adj[rid].add(tgt)
                    undirected_adj[tgt].add(rid)
                    undirected_edges.add((min(rid, tgt), max(rid, tgt)))

    for u, v in extra_edges or ():
        if u in room_ids and v in room_ids and u != v:
            adj[u].add(v)
            adj[v].add(u)
            undirected_adj[u].add(v)
            undirected_adj[v].add(u)
            undirected_edges.add((min(u, v), max(u, v)))

    seeds = [e for e in entrance_rooms if e in room_ids]
    if not seeds and rooms:
        seeds = [min(room_ids)]

    depth_map: dict[int, int] = {s: 0 for s in seeds}
    q = deque(seeds)
    while q:
        cur = q.popleft()
        for nxt in sorted(adj.get(cur, ())):
            if nxt not in depth_map:
                depth_map[nxt] = depth_map[cur] + 1
                q.append(nxt)

    unreachable = sorted(room_ids - set(depth_map))
    max_depth = max(depth_map.values()) if depth_map else 0
    avg_degree = statistics.fmean([len(adj[r]) for r in room_ids]) if room_ids else 0.0
    hub_rooms = sum(1 for r in room_ids if len(adj[r]) >= 3)
    dead_ends = [r for r in room_ids if len(adj[r]) <= 1 and r not in seeds]
    dead_end_ratio = round(len(dead_ends) / max(1, len(room_ids)), 4)

    # Cyclomatic number (loops in dungeon graph): E - V + CC over undirected skeleton
    visited_cc: set[int] = set()
    cc_count = 0
    for rid in room_ids:
        if rid in visited_cc:
            continue
        cc_count += 1
        stack = [rid]
        while stack:
            c = stack.pop()
            if c in visited_cc:
                continue
            visited_cc.add(c)
            stack.extend(undirected_adj[c] - visited_cc)
    loop_count = max(0, len(undirected_edges) - len(room_ids) + cc_count)

    # Pacing by BFS depth
    depth_buckets: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for rid, dp in depth_map.items():
        depth_buckets[dp].append(rooms_by_id[rid])
    intensity_by_depth: list[dict[str, Any]] = []
    for dp in sorted(depth_buckets):
        grp = depth_buckets[dp]
        intensity_by_depth.append({
            "depth": dp,
            "room_count": len(grp),
            "mean_threat": round(statistics.fmean(g["threat_score"] for g in grp), 3),
            "mean_complexity": round(statistics.fmean(g["complexity_score"] for g in grp), 3),
        })

    # Escalation slope: late-half depth threat minus early-half depth threat
    if len(intensity_by_depth) >= 2:
        mid_idx = len(intensity_by_depth) // 2
        early_th = statistics.fmean(b["mean_threat"] for b in intensity_by_depth[:mid_idx])
        late_th = statistics.fmean(b["mean_threat"] for b in intensity_by_depth[mid_idx:])
        escalation_slope = round(late_th - early_th, 3)
    else:
        escalation_slope = 0.0

    # Breather cadence: non-high-threat rooms following or mixed alongside high-threat rooms
    high_threat_threshold = 4.2
    breather_roles = {"puzzle_room", "reward_vault", "connector_or_stairwell", "safe_or_npc", "entrance"}
    breather_count = sum(1 for r in rooms if r["role"] in breather_roles or r["threat_score"] < 3.0)
    breather_ratio = round(breather_count / max(1, len(rooms)), 4)

    max_consec_high = 0
    cur_consec = 0
    for dp in sorted(depth_buckets):
        if any(g["threat_score"] >= high_threat_threshold and g["role"] not in breather_roles for g in depth_buckets[dp]) and all(
            g["threat_score"] >= high_threat_threshold for g in depth_buckets[dp]
        ):
            cur_consec += 1
            if cur_consec > max_consec_high:
                max_consec_high = cur_consec
        else:
            cur_consec = 0

    # Key economy
    key_counts = _deduplicate_small_key_doors(rooms_by_id)
    small_key_chests = sum(r["chests"]["small_key_chests"] for r in rooms)
    big_key_chests = sum(r["chests"]["big_key_chests"] for r in rooms)
    key_drops = sum(r["sprites"]["key_drop_count"] for r in rooms)
    small_key_drops = sum(r["sprites"].get("small_key_drops", r["sprites"]["key_drop_count"]) for r in rooms)
    big_key_drops = sum(r["sprites"].get("big_key_drops", 0) for r in rooms)
    freestanding_small_keys = sum(r["sprites"].get("freestanding_small_keys", 0) for r in rooms)
    pot_small_keys = sum(r.get("pot_items", {}).get("small_keys", 0) for r in rooms)
    total_small_key_sources = small_key_chests + small_key_drops + pot_small_keys + freestanding_small_keys
    total_big_key_sources = big_key_chests + big_key_drops
    total_chests = sum(r["chests"]["total"] for r in rooms)

    # Diversity metrics
    role_counts = Counter(r["role"] for r in rooms)
    role_mix = {k: round(v / max(1, len(rooms)), 4) for k, v in sorted(role_counts.items())}
    all_tags = {t for r in rooms for t in (r["header"]["tag1"], r["header"]["tag2"]) if t != 0}
    all_puzzles = sorted({p for r in rooms for p in r["puzzle_types"]})

    # Calibrated 4-pillar dungeon difficulty index (1.0..9.8)
    n = len(rooms)
    ku = key_counts["unique_small_key_doors"]
    hz_per_room = sum(r["sprites"]["hazard_sprite_count"] for r in rooms) / max(1, n)
    ice_som_dark_ratio = (
        sum(
            (
                1.0
                if ("ice_or_conveyor" in r["puzzle_types"] or "somaria_or_track" in r["puzzle_types"])
                else (
                    0.5
                    if ("dark_room" in r["puzzle_types"] and (r["enemy_count"] + r["sprites"]["hazard_sprite_count"]) >= 2)
                    else 0.0
                )
            )
            for r in rooms
        )
        / max(1, n)
    )
    mean_pit_haz = statistics.fmean(r["pit_ratio"] + 2.0 * r["hazard_ratio"] for r in rooms) if rooms else 0.0
    mean_threat = statistics.fmean(r["threat_score"] for r in rooms) if rooms else 0.0
    mean_comp = statistics.fmean(r["complexity_score"] for r in rooms) if rooms else 0.0
    scope_keys = 1.0 * min(1.0, n / 24.0) + 1.8 * min(1.0, ku / 8.0)
    env_haz = 1.4 * min(1.0, hz_per_room / 3.0) + 1.0 * min(1.0, ice_som_dark_ratio / 0.55) + 0.6 * min(1.0, mean_pit_haz / 0.12)
    combat = 2.4 * min(1.0, mean_threat / 6.0)
    mech = 1.0 * min(1.0, len(all_puzzles) / 10.0) + 0.6 * min(1.0, mean_comp / 8.0)
    difficulty_index = round(max(1.0, min(9.8, scope_keys + env_haz + combat + mech)), 2)

    return {
        "dungeon_id": dungeon_id,
        "name": name,
        "tier": tier,
        "room_count": len(rooms),
        "room_ids": sorted(room_ids),
        "entrance_rooms": [f"0x{s:03X}" for s in seeds],
        "unreachable_rooms": [f"0x{u:03X}" for u in unreachable],
        "topology": {
            "max_depth": max_depth,
            "avg_degree": round(avg_degree, 3),
            "hub_rooms": hub_rooms,
            "dead_end_count": len(dead_ends),
            "dead_end_ratio": dead_end_ratio,
            "loop_count": loop_count,
            "connected_components": cc_count,
        },
        "key_economy": {
            **key_counts,
            "small_key_chests": small_key_chests,
            "big_key_chests": big_key_chests,
            "sprite_key_drops": key_drops,
            "small_key_drops": small_key_drops,
            "big_key_drops": big_key_drops,
            "freestanding_small_keys": freestanding_small_keys,
            "pot_small_keys": pot_small_keys,
            "total_small_key_sources": total_small_key_sources,
            "total_big_key_sources": total_big_key_sources,
            "total_chests": total_chests,
        },
        "pacing": {
            "intensity_by_bfs_depth": intensity_by_depth,
            "escalation_slope": escalation_slope,
            "breather_ratio": breather_ratio,
            "max_consecutive_high_threat_depths": max_consec_high,
        },
        "role_mix": role_mix,
        "tag_diversity": len(all_tags),
        "distinct_tags": [f"0x{t:02X}" for t in sorted(all_tags)],
        "puzzle_diversity": len(all_puzzles),
        "distinct_puzzles": all_puzzles,
        "mean_threat_score": round(mean_threat, 3),
        "mean_complexity_score": round(mean_comp, 3),
        "difficulty_index": difficulty_index,
        "bfs_depth_by_room": {f"0x{k:03X}": v for k, v in sorted(depth_map.items())},
    }


def _compute_empirical_tag_rules(rooms: list[dict[str, Any]]) -> dict[str, Any]:
    tag_cooccurrence: Counter[str] = Counter()
    tag_stats: dict[str, dict[str, Any]] = {}
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for r in rooms:
        c1, c2 = r["header"]["tag1_category"], r["header"]["tag2_category"]
        if c1 != "none" and c2 != "none":
            a, b = sorted((c1, c2))
            tag_cooccurrence[f"{a} + {b}"] += 1
        for c in ({c1, c2} - {"none"}):
            grouped[c].append(r)

    for cat, rows in sorted(grouped.items()):
        n = len(rows)
        tag_stats[cat] = {
            "room_count": n,
            "pct_with_enemies": round(sum(1 for r in rows if r["enemy_count"] > 0) / n, 3),
            "pct_with_shutter": round(sum(1 for r in rows if r["shutter_count"] > 0) / n, 3),
            "pct_with_switch": round(
                sum(
                    1
                    for r in rows
                    if (
                        r["object_buckets"]["switch_floor_plate"]
                        + r["object_buckets"]["switch_crystal"]
                        + r.get("pot_items", {}).get("switches", 0)
                    ) > 0
                )
                / n,
                3,
            ),
            "pct_with_torch": round(sum(1 for r in rows if r["object_buckets"]["torch"] > 0) / n, 3),
            "pct_with_push_block": round(sum(1 for r in rows if r["object_buckets"]["push_block"] > 0) / n, 3),
            "pct_with_chest": round(sum(1 for r in rows if r["chests"]["total"] > 0) / n, 3),
        }

    return {
        "tag_cooccurrence": dict(tag_cooccurrence.most_common()),
        "object_tag_requirements": tag_stats,
    }


def build_baseline_distributions(rooms: list[dict[str, Any]]) -> dict[str, Any]:
    dungeon_rooms = [r for r in rooms if r["tier"] != "non_dungeon"]

    def group_metrics(key_fn) -> dict[str, dict[str, Any]]:
        buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in dungeon_rooms:
            k = key_fn(r)
            if k:
                buckets[k].append(r)
        out: dict[str, dict[str, Any]] = {}
        for k, rows in sorted(buckets.items()):
            out[k] = {
                "room_count": len(rows),
                "metrics": {m: summarize_distribution([float(row[m]) for row in rows]) for m in ROOM_NUMERIC_METRICS},
            }
        return out

    by_role = group_metrics(lambda r: r["role"])
    by_tier = group_metrics(lambda r: r["tier"])
    by_tier_role = group_metrics(lambda r: f"{r['tier']}:{r['role']}")
    empirical = _compute_empirical_tag_rules(dungeon_rooms)

    return {
        "dungeon_room_count": len(dungeon_rooms),
        "by_role": by_role,
        "by_tier": by_tier,
        "by_tier_role": {k: v for k, v in by_tier_role.items() if v["room_count"] >= 3},
        **empirical,
    }


def build_vanilla_corpus(
    rom_path: Path,
    *,
    z3ed: str = DEFAULT_Z3ED,
    workers: int = 8,
    room_limit: int = TOTAL_VANILLA_ROOMS,
) -> dict[str, Any]:
    raw_bytes = rom_path.read_bytes()
    rom_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    raw_rom = route_audit.strip_smc_header(raw_bytes)
    catalog = load_sprite_catalog()

    def worker(rid: int):
        return fetch_room_z3ed_bundle(z3ed, rom_path, rid)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        raw_bundles = list(ex.map(worker, range(room_limit)))

    rooms_out: list[dict[str, Any]] = []
    by_dungeon: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rid, desc, tt in raw_bundles:
        did, tier = classify_vanilla_room_dungeon(rid, str(desc.get("room_name", "")))
        is_ent = did in VANILLA_DUNGEONS and rid in VANILLA_DUNGEONS[did]["default_entrances"]
        feat = extract_room_features(
            rid,
            desc,
            tt,
            raw_rom,
            dungeon_id=did,
            tier=tier,
            is_oracle=False,
            is_entrance_override=is_ent,
            sprite_catalog=catalog,
        )
        rooms_out.append(feat)
        if tier != "non_dungeon":
            by_dungeon[did].append(feat)

    dungeons_out: dict[str, Any] = {}
    for did, meta in sorted(VANILLA_DUNGEONS.items(), key=lambda kv: kv[1]["order"]):
        d_rooms = by_dungeon.get(did, [])
        dungeons_out[did] = compute_dungeon_summary(
            did,
            meta["name"],
            meta["tier"],
            d_rooms,
            list(meta["default_entrances"]),
        )

    tier_difficulty: dict[str, list[float]] = defaultdict(list)
    for dsum in dungeons_out.values():
        tier_difficulty[dsum["tier"]].append(dsum["difficulty_index"])
    tier_summary = {
        t: {
            "dungeons": [k for k, v in dungeons_out.items() if v["tier"] == t],
            "mean_difficulty": round(statistics.fmean(vals), 3),
            "min_difficulty": min(vals),
            "max_difficulty": max(vals),
        }
        for t, vals in tier_difficulty.items()
    }

    baselines = build_baseline_distributions(rooms_out)
    return {
        "schema_version": 1,
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rom_path": str(rom_path),
        "rom_sha256": rom_sha256,
        "room_count": len(rooms_out),
        "dungeon_count": len(dungeons_out),
        "tier_progression_summary": tier_summary,
        "dungeons": dungeons_out,
        "baselines": baselines,
        "rooms": rooms_out,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build 296-room vanilla ALTTP reference corpus via z3ed.")
    parser.add_argument("--rom", type=Path, required=True, help="Vanilla ALTTP US 1.0 ROM (zelda3.sfc)")
    parser.add_argument("--out", type=Path, required=True, help="Output JSON corpus path")
    parser.add_argument("--z3ed", default=DEFAULT_Z3ED, help="Path to z3ed binary")
    parser.add_argument("--workers", type=int, default=8, help="Parallel z3ed worker threads")
    args = parser.parse_args(argv)

    if not args.rom.exists():
        print(f"ERROR: ROM not found: {args.rom}", file=sys.stderr)
        return 1

    corpus = build_vanilla_corpus(args.rom, z3ed=args.z3ed, workers=args.workers)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(corpus, indent=2) + "\n", encoding="utf-8")

    print(f"Wrote {args.out} | rom_sha256={corpus['rom_sha256'][:16]}... | rooms={corpus['room_count']} | dungeons={corpus['dungeon_count']}")
    for t in ("intro", "early", "mid", "late", "endgame"):
        ts = corpus["tier_progression_summary"].get(t)
        if ts:
            print(f"  tier={t:8s} mean_difficulty={ts['mean_difficulty']:.2f} range=[{ts['min_difficulty']:.2f}, {ts['max_difficulty']:.2f}] dungeons={ts['dungeons']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
