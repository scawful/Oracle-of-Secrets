#!/usr/bin/env python3
"""Score Oracle of Secrets dungeons against the 296-room vanilla ALTTP corpus.

Three-layer design validator & scorer:
  - Layer 1 (Hard Invariants): structural integrity, tag prerequisites, reachability,
    key-economy solvency, and sprite-slot limits (`--strict-l1` exits 1 on errors).
  - Layer 2 (Role- & Tier-Normalized Metrics): style consistency vs. same-role/tier
    vanilla ALTTP percentiles (with Oracle custom-mechanic ceiling exemption),
    BFS pacing curve, 4-pillar difficulty rating, and key-economy health.
  - Layer 3 (Divergence Classifier): separates Justified Oracle Divergences
    (custom tags, $07:D7D8 collision mechanics, compact shrines, detailed floors)
    from Actionable Design Smells with concrete repair advice.
"""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import statistics
import sys
from typing import Any

ROOMS_DIR = Path(__file__).resolve().parent
REPO_ROOT = ROOMS_DIR.parents[1]
if str(ROOMS_DIR) not in sys.path:
    sys.path.insert(0, str(ROOMS_DIR))

import alttp_room_corpus as corpus_mod  # noqa: E402
import dungeon_route_audit as route_audit  # noqa: E402

DEFAULT_CORPUS = REPO_ROOT / "Data" / "benchmarks" / "alttp_vanilla_corpus.json"
DEFAULT_DUNGEONS_JSON = REPO_ROOT / "Docs" / "Dev" / "Planning" / "dungeons.json"

ORACLE_DUNGEON_TIERS: dict[str, dict[str, str]] = {
    "SOP": {"tier": "shrine", "ref_tier": "early"},
    "SOC": {"tier": "shrine", "ref_tier": "early"},
    "SOW": {"tier": "shrine", "ref_tier": "early"},
    "D1": {"tier": "early", "ref_tier": "early"},
    "D2": {"tier": "early", "ref_tier": "early"},
    "D3": {"tier": "mid", "ref_tier": "mid"},
    "D4": {"tier": "mid", "ref_tier": "mid"},
    "D5": {"tier": "mid", "ref_tier": "mid"},
    "D6": {"tier": "late", "ref_tier": "late"},
    "D7": {"tier": "late", "ref_tier": "late"},
    "FOS": {"tier": "endgame", "ref_tier": "endgame"},
}

TIER_ORDER = ("shrine", "early", "mid", "late", "endgame")

STYLE_METRIC_WEIGHTS: dict[str, float] = {
    "objects_total": 0.18,
    "enemy_count": 0.20,
    "distinct_enemy_types": 0.12,
    "interior_walkable_ratio": 0.20,
    "hazard_sprite_count": 0.15,
    "complexity_score": 0.15,
}
ORACLE_HIGH_CEILING_EXEMPT_METRICS = frozenset({"objects_total", "complexity_score"})


def _parse_hex_id(val: Any) -> int:
    if isinstance(val, int):
        return val
    return int(str(val), 0)


def load_oracle_dungeon_specs(
    dungeons_json: Path,
    selected: str = "all",
) -> list[dict[str, Any]]:
    """Load Oracle dungeon definitions & declared room metadata from dungeons.json."""
    raw = json.loads(dungeons_json.read_text(encoding="utf-8"))
    dungeons = raw.get("dungeons", [])
    want = None
    if selected.lower() != "all":
        want = {tok.strip().upper() for tok in selected.split(",") if tok.strip()}

    specs: list[dict[str, Any]] = []
    for d in dungeons:
        did = str(d["id"]).upper()
        if want is not None and did not in want and str(d.get("name", "")).upper() not in want:
            continue
        tier_info = ORACLE_DUNGEON_TIERS.get(did, {"tier": "mid", "ref_tier": "mid"})
        room_specs: dict[int, dict[str, Any]] = {}
        entrances: list[int] = []
        bosses: set[int] = set()
        minibosses: set[int] = set()
        for r in d.get("rooms", []):
            rid = _parse_hex_id(r["id"])
            rtype = str(r.get("type", "normal")).lower()
            if rtype == "entrance" and rid not in entrances:
                entrances.append(rid)
            elif rtype == "boss":
                bosses.add(rid)
            elif rtype in ("mini_boss", "miniboss"):
                minibosses.add(rid)
            room_specs[rid] = {
                "room_id": rid,
                "name": str(r.get("name", f"Room 0x{rid:03X}")),
                "type": rtype,
            }
        specs.append({
            "dungeon_id": did,
            "name": str(d.get("name", did)),
            "tier": tier_info["tier"],
            "ref_tier": tier_info["ref_tier"],
            "room_specs": room_specs,
            "room_ids": sorted(room_specs),
            "entrances": entrances,
            "bosses": bosses,
            "minibosses": minibosses,
        })
    if want is not None and not specs:
        raise ValueError(f"No Oracle dungeons matched --dungeon={selected!r}")
    return specs


def _select_reference_bucket(
    corpus: dict[str, Any],
    *,
    ref_tier: str,
    role: str,
) -> tuple[str, dict[str, Any]]:
    baselines = corpus.get("baselines", {})
    by_tier_role = baselines.get("by_tier_role", {})
    by_role = baselines.get("by_role", {})
    by_tier = baselines.get("by_tier", {})

    tr_key = f"{ref_tier}:{role}"
    if tr_key in by_tier_role and by_tier_role[tr_key].get("room_count", 0) >= 5:
        return tr_key, by_tier_role[tr_key]
    if role in by_role and by_role[role].get("room_count", 0) >= 3:
        return f"role:{role}", by_role[role]
    if ref_tier in by_tier:
        return f"tier:{ref_tier}", by_tier[ref_tier]
    if by_role:
        first_key = sorted(by_role)[0]
        return f"fallback:{first_key}", by_role[first_key]
    return "empty", {"room_count": 0, "metrics": {}}


def _score_against_distribution(value: float, dist: dict[str, Any]) -> float:
    """Score a scalar metric on 15..100 relative to vanilla p10/p25/p50/p75/p90 bands."""
    if not dist or dist.get("count", 0) == 0:
        return 100.0
    p10 = float(dist.get("p10", 0.0))
    p25 = float(dist.get("p25", p10))
    p50 = float(dist.get("p50", p25))
    p75 = float(dist.get("p75", p50))
    p90 = float(dist.get("p90", p75))

    if p25 <= value <= p75:
        return 100.0
    if value < p25:
        if value >= p10:
            span = max(1e-6, p25 - p10)
            return round(70.0 + 30.0 * (value - p10) / span, 2)
        tail_scale = max(1.0, p50 - p10, p90 - p10)
        penalty = min(55.0, ((p10 - value) / tail_scale) * 55.0)
        return round(max(15.0, 70.0 - penalty), 2)
    # value > p75
    if value <= p90:
        span = max(1e-6, p90 - p75)
        return round(70.0 + 30.0 * (p90 - value) / span, 2)
    tail_scale = max(1.0, p90 - p50, p90 - p10)
    penalty = min(55.0, ((value - p90) / tail_scale) * 55.0)
    return round(max(15.0, 70.0 - penalty), 2)


def room_has_oracle_custom_mechanic(room: dict[str, Any]) -> bool:
    """True when room uses Oracle custom tags, custom $07:D7D8 collision vectors, or overlays."""
    hdr = room.get("header", {})
    t1c = str(hdr.get("tag1_category", ""))
    t2c = str(hdr.get("tag2_category", ""))
    tiles = room.get("tiles", {})
    return bool(
        t1c.startswith("oracle_custom_")
        or t2c.startswith("oracle_custom_")
        or tiles.get("custom_vector_cells", 0) > 0
        or tiles.get("has_custom_collision", False)
    )


def score_room_style(
    room: dict[str, Any],
    corpus: dict[str, Any],
    *,
    ref_tier: str,
) -> dict[str, Any]:
    """Compute Layer 2 role- & tier-normalized style consistency for one room."""
    ref_label, bucket = _select_reference_bucket(corpus, ref_tier=ref_tier, role=room["role"])
    metrics_map = bucket.get("metrics", {})
    has_oracle_custom = room_has_oracle_custom_mechanic(room)
    healthy_floor = float(room.get("interior_walkable_ratio", 0.0)) >= 0.45
    exemption_active = has_oracle_custom and healthy_floor

    subscores: dict[str, float] = {}
    weighted_sum = 0.0
    total_w = 0.0
    for metric, weight in STYLE_METRIC_WEIGHTS.items():
        dist = metrics_map.get(metric, {})
        val = float(room.get(metric, 0.0))
        sc = _score_against_distribution(val, dist)
        if exemption_active and metric in ORACLE_HIGH_CEILING_EXEMPT_METRICS:
            p75 = float(dist.get("p75", val))
            if val > p75:
                sc = max(sc, 90.0)
        subscores[metric] = sc
        weighted_sum += weight * sc
        total_w += weight

    overall = round(weighted_sum / max(1e-6, total_w), 1)
    return {
        "reference_bucket": ref_label,
        "reference_room_count": int(bucket.get("room_count", 0)),
        "style_consistency": overall,
        "oracle_ceiling_exemption_applied": exemption_active,
        "metric_subscores": subscores,
    }


def evaluate_layer1_invariants(
    dungeon_summary: dict[str, Any],
    rooms: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Run Layer 1 Hard Invariants over a dungeon and its extracted rooms."""
    findings: list[dict[str, Any]] = []
    dungeon_uses_custom_warp = any(
        r["object_buckets"].get("warp_tile", 0) > 0
        or r["header"].get("tag1") in (0x39, 0x3A)
        or r["header"].get("tag2") in (0x39, 0x3A)
        for r in rooms
    )

    for r in rooms:
        rid_hex = r["room_hex"]
        hdr = r["header"]
        buckets = r["object_buckets"]
        pots = r.get("pot_items", {})
        tiles = r["tiles"]
        sprites = r["sprites"]
        has_interactive_vec = bool(
            tiles.get("interactive_custom_vector_hit")
            if "interactive_custom_vector_hit" in tiles
            else tiles.get("custom_vector_cells", 0) > 0
        )
        # Only interactive $07:D7D8 custom vectors (conditional/interaction) satisfy
        # switch/push-block prerequisites; non-interactive custom collision overlays do not.
        has_custom_tile = has_interactive_vec
        switch_support = (
            buckets.get("switch_floor_plate", 0)
            + buckets.get("switch_crystal", 0)
            + pots.get("switches", 0)
            + sprites.get("interactive_prop_count", 0)
            + (1 if tiles.get("switch_tile_cells", 0) > 0 else 0)
            + (1 if has_custom_tile else 0)
        )
        torch_support = buckets.get("torch", 0) + (1 if tiles.get("torch_cells", 0) > 0 else 0)

        # L1_TAG_PREREQ_MISSING: evaluate per tag slot so an Oracle/water tag in tag1
        # never masks a broken vanilla tag in tag2.
        checked_vanilla_cats = []
        for cat in (hdr.get("tag1_category", "none"), hdr.get("tag2_category", "none")):
            if cat == "none" or cat.startswith("oracle_custom_") or cat == "water_level":
                continue
            if cat not in checked_vanilla_cats:
                checked_vanilla_cats.append(cat)

        cats_to_check = set(checked_vanilla_cats)
        if (cats_to_check & {"kill_shutter", "kill_chest", "kill_push_block"}) and r["enemy_count"] == 0:
            findings.append({
                "code": "L1_TAG_PREREQ_MISSING",
                "severity": "error",
                "room_hex": rid_hex,
                "room_name": r["room_name"],
                "message": (
                    f"Room {rid_hex} uses kill-gated tag ({hdr['tag1_hex']}/{hdr['tag2_hex']}) "
                    "but has 0 enemy sprites — tag cannot trigger."
                ),
            })
        if "torch_puzzle" in cats_to_check and torch_support == 0:
            findings.append({
                "code": "L1_TAG_PREREQ_MISSING",
                "severity": "error",
                "room_hex": rid_hex,
                "room_name": r["room_name"],
                "message": (
                    f"Room {rid_hex} uses torch puzzle tag ({hdr['tag1_hex']}/{hdr['tag2_hex']}) "
                    "but has 0 torch objects or torch collision tiles (0xC0..0xCF)."
                ),
            })
        if "switch_shutter" in cats_to_check and switch_support == 0:
            findings.append({
                "code": "L1_TAG_PREREQ_MISSING",
                "severity": "warning",
                "room_hex": rid_hex,
                "room_name": r["room_name"],
                "message": (
                    f"Room {rid_hex} uses switch/lever tag ({hdr['tag1_hex']}/{hdr['tag2_hex']}) "
                    "without a detectable switch plate, crystal peg, pot switch, or interactive prop."
                ),
            })
        if "push_block" in cats_to_check and buckets.get("push_block", 0) == 0 and not has_custom_tile:
            findings.append({
                "code": "L1_TAG_PREREQ_MISSING",
                "severity": "warning",
                "room_hex": rid_hex,
                "room_name": r["room_name"],
                "message": (
                    f"Room {rid_hex} uses push-block tag ({hdr['tag1_hex']}/{hdr['tag2_hex']}) "
                    "with 0 standard push-block objects."
                ),
            })

        # L1_SHUTTER_WITHOUT_TAG
        has_double_shutter = any(int(d["type_id"], 16) in (0x18, 0x44) for d in r.get("doors", []))
        if has_double_shutter and hdr["tag1"] == 0 and hdr["tag2"] == 0 and switch_support == 0:
            findings.append({
                "code": "L1_SHUTTER_WITHOUT_TAG",
                "severity": "warning",
                "room_hex": rid_hex,
                "room_name": r["room_name"],
                "message": (
                    f"Room {rid_hex} has double-sided shutter door(s) but tag1=0x00, tag2=0x00, "
                    "and no detected switch trigger."
                ),
            })

        # L1_SPRITE_SLOT_OVERFLOW
        sp_total = int(sprites.get("total", 0))
        if sp_total >= 15:
            findings.append({
                "code": "L1_SPRITE_SLOT_OVERFLOW",
                "severity": "error",
                "room_hex": rid_hex,
                "room_name": r["room_name"],
                "message": f"Room {rid_hex} has {sp_total} static sprites (>= 15 risks ALTTP 16-slot overflow/despawn).",
            })
        elif sp_total == 14:
            findings.append({
                "code": "L1_SPRITE_SLOT_OVERFLOW",
                "severity": "warning",
                "room_hex": rid_hex,
                "room_name": r["room_name"],
                "message": f"Room {rid_hex} has 14 static sprites (leaves <= 2 dynamic slots for projectiles/drops).",
            })

    # L1_UNREACHABLE_ROOM
    rooms_by_hex = {r["room_hex"]: r for r in rooms}
    for u_hex in dungeon_summary.get("unreachable_rooms", []):
        ur = rooms_by_hex.get(u_hex)
        uses_warp = dungeon_uses_custom_warp or (ur and ur["object_buckets"].get("warp_tile", 0) > 0)
        findings.append({
            "code": "L1_UNREACHABLE_ROOM",
            "severity": "warning" if uses_warp else "error",
            "room_hex": u_hex,
            "room_name": ur["room_name"] if ur else u_hex,
            "message": (
                f"Room {u_hex} is unreachable from declared entrance(s) "
                f"{dungeon_summary.get('entrance_rooms')} via ROM doors/stairs/directed drops"
                + (" (dungeon uses custom tags/warp pads)." if uses_warp else ".")
            ),
        })

    # L1_KEY_ECONOMY_IMBALANCE
    ke = dungeon_summary.get("key_economy", {})
    bk_doors = int(ke.get("big_key_doors", 0))
    bk_src = int(ke.get("total_big_key_sources", ke.get("big_key_chests", 0)))
    if bk_doors > 0 and bk_src == 0:
        findings.append({
            "code": "L1_KEY_ECONOMY_IMBALANCE",
            "severity": "error",
            "room_hex": "DUNGEON",
            "room_name": dungeon_summary["name"],
            "message": f"{dungeon_summary['dungeon_id']} has {bk_doors} Big Key door(s) but 0 Big Key chest/drop sources.",
        })
    sk_doors = int(ke.get("unique_small_key_doors", 0))
    sk_src = int(ke.get("total_small_key_sources", 0))
    if sk_doors > sk_src:
        findings.append({
            "code": "L1_KEY_ECONOMY_IMBALANCE",
            "severity": "warning",
            "room_hex": "DUNGEON",
            "room_name": dungeon_summary["name"],
            "message": (
                f"{dungeon_summary['dungeon_id']} has {sk_doors} unique small-key barriers vs. {sk_src} detected "
                f"sources (chests={ke.get('small_key_chests', 0)}, drops={ke.get('small_key_drops', 0)}, "
                f"pots={ke.get('pot_small_keys', 0)}, freestanding={ke.get('freestanding_small_keys', 0)})."
            ),
        })

    return findings


def score_dungeon_pacing(
    dungeon_summary: dict[str, Any],
    *,
    tier: str,
) -> dict[str, Any]:
    """Compute Layer 2 pacing score (0..100) cleanly normalized for compact shrines."""
    is_shrine = (tier == "shrine")
    pac = dungeon_summary["pacing"]
    top = dungeon_summary["topology"]
    n_rooms = max(1, int(dungeon_summary["room_count"]))
    unreach = len(dungeon_summary.get("unreachable_rooms", []))

    # 1. Escalation (0..30)
    slope = float(pac.get("escalation_slope", 0.0))
    if slope >= 0.0:
        escalation = 22.0 + 8.0 * min(1.0, slope / 1.5)
    else:
        floor = 14.0 if is_shrine or top.get("max_depth", 0) <= 2 else 6.0
        escalation = max(floor, 22.0 + slope * 6.0)

    # 2. Breather cadence (0..30)
    br = float(pac.get("breather_ratio", 0.5))
    if 0.38 <= br <= 0.78:
        breather_comp = 22.0
    elif br < 0.38:
        breather_comp = max(4.0, 22.0 * (br / 0.38))
    else:
        breather_comp = max(12.0, 22.0 - (br - 0.78) * 30.0)
    consec = int(pac.get("max_consecutive_high_threat_depths", 0))
    streak_comp = max(0.0, 8.0 - 4.0 * max(0, consec - 1))
    breather_score = breather_comp + streak_comp

    # 3. Topology & Exploration (0..20)
    reach_ratio = max(0.0, (n_rooms - unreach) / n_rooms)
    reach_comp = 10.0 * reach_ratio
    loops = int(top.get("loop_count", 0))
    hubs = int(top.get("hub_rooms", 0))
    loop_comp = 5.0 if (loops >= 1 or is_shrine) else (3.5 if hubs >= 1 else 2.0)
    de_ratio = float(top.get("dead_end_ratio", 0.0))
    de_comp = 5.0 if de_ratio <= 0.50 else max(1.5, 5.0 - (de_ratio - 0.50) * 10.0)
    topo_score = reach_comp + loop_comp + de_comp

    # 4. Variety (0..20)
    role_target = 4.0 if is_shrine else 5.0
    puz_target = 4.0 if is_shrine else 6.0
    role_comp = 10.0 * min(1.0, len(dungeon_summary.get("role_mix", {})) / role_target)
    puz_comp = 10.0 * min(1.0, float(dungeon_summary.get("puzzle_diversity", 0)) / puz_target)
    variety_score = role_comp + puz_comp

    total = round(min(100.0, escalation + breather_score + topo_score + variety_score), 1)
    return {
        "pacing_score": total,
        "components": {
            "escalation": round(escalation, 1),
            "breather_cadence": round(breather_score, 1),
            "topology_exploration": round(topo_score, 1),
            "role_mechanic_variety": round(variety_score, 1),
        },
    }


def evaluate_tier_alignment(
    difficulty_rating: float,
    corpus: dict[str, Any],
    *,
    tier: str,
    ref_tier: str,
) -> dict[str, Any]:
    """Compare Oracle dungeon difficulty against its vanilla ALTTP tier target band."""
    tier_summary = corpus.get("tier_progression_summary", {}).get(ref_tier, {})
    target_mean = float(tier_summary.get("mean_difficulty", 5.5))
    target_min = float(tier_summary.get("min_difficulty", target_mean - 0.8))
    target_max = float(tier_summary.get("max_difficulty", target_mean + 0.8))
    delta = round(difficulty_rating - target_mean, 2)

    low_bound = target_min - (1.2 if tier == "shrine" else 0.5)
    high_bound = target_max + (0.5 if tier == "shrine" else 0.6)
    if difficulty_rating < low_bound and delta < -1.0:
        alignment = "under_tuned"
    elif difficulty_rating > high_bound and delta > 1.0:
        alignment = "over_tuned"
    else:
        alignment = "on_target"

    return {
        "tier": tier,
        "vanilla_reference_tier": ref_tier,
        "vanilla_tier_mean": round(target_mean, 2),
        "vanilla_tier_range": [round(target_min, 2), round(target_max, 2)],
        "tier_difficulty_delta": delta,
        "tier_alignment": alignment,
    }


def evaluate_key_economy_health(dungeon_summary: dict[str, Any]) -> str:
    ke = dungeon_summary["key_economy"]
    bk_ok = (ke["big_key_doors"] == 0) or (ke.get("total_big_key_sources", ke["big_key_chests"]) >= 1)
    if not bk_ok:
        return "deficit"
    margin = int(ke.get("total_small_key_sources", 0)) - int(ke.get("unique_small_key_doors", 0))
    if margin < 0:
        return "deficit"
    if margin >= 4:
        return "excess"
    return "balanced"


def classify_layer3_divergences(
    dungeon_summary: dict[str, Any],
    rooms: list[dict[str, Any]],
    room_styles: dict[str, dict[str, Any]],
    l1_findings: list[dict[str, Any]],
    tier_eval: dict[str, Any],
    corpus: dict[str, Any],
    *,
    tier: str,
    ref_tier: str,
) -> dict[str, list[dict[str, Any]]]:
    """Separate justified Oracle innovations from actionable design smells."""
    justified: list[dict[str, Any]] = []
    smells: list[dict[str, Any]] = []
    did = dungeon_summary["dungeon_id"]

    # Track justified Oracle innovations per room
    custom_tag_rooms: list[str] = []
    custom_tile_rooms: list[str] = []
    multi_mech_rooms: list[str] = []
    high_detail_rooms: list[str] = []

    for r in rooms:
        rhex = r["room_hex"]
        hdr = r["header"]
        tiles = r["tiles"]
        cats = (hdr["tag1_category"], hdr["tag2_category"])
        has_otag = any(c.startswith("oracle_custom_") for c in cats)
        has_ctile = bool(tiles.get("custom_vector_cells", 0) > 0 or tiles.get("has_custom_collision") or tiles.get("rail_cells", 0) > 0)

        if has_otag:
            custom_tag_rooms.append(rhex)
        if has_ctile:
            custom_tile_rooms.append(rhex)
        if (has_otag or has_ctile or "water_control" in r["puzzle_types"]) and len(r["puzzle_types"]) >= 2:
            if has_otag or has_ctile:
                multi_mech_rooms.append(rhex)

        _, bucket = _select_reference_bucket(corpus, ref_tier=ref_tier, role=r["role"])
        p90_obj = float(bucket.get("metrics", {}).get("objects_total", {}).get("p90", 999.0))
        if r["objects_total"] > p90_obj and r["interior_walkable_ratio"] >= 0.45:
            high_detail_rooms.append(rhex)

    if custom_tag_rooms:
        justified.append({
            "code": "ORACLE_CUSTOM_TAG_SYSTEM",
            "rooms": custom_tag_rooms,
            "summary": f"Uses Oracle custom room tags (Holes0..Holes8) in {len(custom_tag_rooms)} room(s): {', '.join(custom_tag_rooms)}.",
        })
    if custom_tile_rooms:
        justified.append({
            "code": "ORACLE_CUSTOM_TILE_MECHANIC",
            "rooms": custom_tile_rooms,
            "summary": f"Uses Oracle custom $07:D7D8 vectors, custom collision overlays, or minecart rails in {len(custom_tile_rooms)} room(s).",
        })
    if multi_mech_rooms:
        justified.append({
            "code": "ORACLE_MULTI_MECHANIC_SIGNATURE",
            "rooms": multi_mech_rooms,
            "summary": f"Combines custom Oracle mechanics with multi-step puzzle interactions across {len(multi_mech_rooms)} room(s).",
        })
    if tier == "shrine" and dungeon_summary["puzzle_diversity"] >= 3:
        justified.append({
            "code": "ORACLE_COMPACT_SHRINE",
            "rooms": [r["room_hex"] for r in rooms],
            "summary": (
                f"Compact {dungeon_summary['room_count']}-room Shrine design delivering "
                f"{dungeon_summary['puzzle_diversity']} distinct puzzle types without filler padding."
            ),
        })
    if high_detail_rooms:
        justified.append({
            "code": "ORACLE_HIGHER_ROOM_DETAIL",
            "rooms": high_detail_rooms,
            "summary": (
                f"{len(high_detail_rooms)} room(s) exceed vanilla object p90 for their role while preserving "
                ">= 45% interior walkable floor space."
            ),
        })

    # Convert blocking/warning tag mismatches to structured smells
    for f in l1_findings:
        if f["code"] in ("L1_TAG_PREREQ_MISSING", "L1_SHUTTER_WITHOUT_TAG"):
            smells.append({
                "code": "TAG_WITHOUT_MECHANISM",
                "severity": "high",
                "room_hex": f["room_hex"],
                "room_name": f["room_name"],
                "metric": "tag_prerequisite",
                "observed": f["code"],
                "vanilla_p10_p90": "100% prerequisite match in vanilla ALTTP",
                "explanation": f["message"],
                "recommendation": "Verify room tag matches actual enemies/torches/switches or switch to the appropriate Oracle tag.",
            })

    # Per-room Layer 3 design smells
    for r in rooms:
        rhex = r["room_hex"]
        _, bucket = _select_reference_bucket(corpus, ref_tier=ref_tier, role=r["role"])
        b_metrics = bucket.get("metrics", {})

        sp_total = int(r["sprites"]["total"])
        if sp_total >= 13:
            smells.append({
                "code": "SPRITE_SLOT_PRESSURE",
                "severity": "high",
                "room_hex": rhex,
                "room_name": r["room_name"],
                "metric": "sprites.total",
                "observed": sp_total,
                "vanilla_p10_p90": "runtime limit 16 slots (safe <= 12)",
                "explanation": f"Room has {sp_total} static sprites, leaving <= {max(0, 16 - sp_total)} slots for shots/drops/particles.",
                "recommendation": "Trim 2-4 redundant enemies or decorative sprites so OAM/sprite slots do not fail to spawn.",
            })

        iwr = float(r["interior_walkable_ratio"])
        threats = int(r["enemy_count"] + r["hazard_sprite_count"])
        walk_dist = b_metrics.get("interior_walkable_ratio", {})
        if iwr < 0.25 and threats >= 5:
            smells.append({
                "code": "OVER_CROWDED_FLOOR",
                "severity": "medium",
                "room_hex": rhex,
                "room_name": r["room_name"],
                "metric": "interior_walkable_ratio",
                "observed": f"{iwr:.2f} with {threats} threats",
                "vanilla_p10_p90": f"{walk_dist.get('p10', 0.30):.2f}..{walk_dist.get('p90', 0.75):.2f}",
                "explanation": f"Only {iwr*100:.0f}% interior walkable floor space paired with {threats} enemies/hazards.",
                "recommendation": "Open 1-2 Tile16 walkways around obstacle clusters or remove 1-2 hazards/enemies.",
            })

        max_one = int(r["sprites"].get("max_single_enemy_count", 0))
        top_eid = r["sprites"].get("max_single_enemy_id")
        if r["role"] not in ("boss", "miniboss") and max_one >= 6:
            ene_dist = b_metrics.get("enemy_count", {})
            smells.append({
                "code": "ENEMY_CLONE_SPAM",
                "severity": "medium",
                "room_hex": rhex,
                "room_name": r["room_name"],
                "metric": "max_single_enemy_count",
                "observed": f"{max_one}x {top_eid}",
                "vanilla_p10_p90": f"total enemies {ene_dist.get('p10', 1):.0f}..{ene_dist.get('p90', 9):.0f} with multi-type mix",
                "explanation": f"Contains {max_one} identical copies of sprite {top_eid} without enemy role variety.",
                "recommendation": "Replace 2-3 clones with a ranged/armored or tactical companion enemy.",
            })

        if (
            r["role"] not in ("safe_or_npc", "reward_vault", "entrance")
            and r["objects_total"] < 10
            and len(r.get("stair_targets", ())) == 0
            and r["object_buckets"].get("staircase_intraroom", 0) == 0
            and r["enemy_count"] == 0
            and r["chest_count"] == 0
            and r["sprites"].get("npc_count", 0) == 0
            and len(r["puzzle_types"]) == 0
            and r["header"]["tag1"] == 0
            and r["header"]["tag2"] == 0
        ):
            obj_dist = b_metrics.get("objects_total", {})
            smells.append({
                "code": "UNDER_POPULATED_OR_EMPTY_ROOM",
                "severity": "medium",
                "room_hex": rhex,
                "room_name": r["room_name"],
                "metric": "objects_total/events",
                "observed": f"{r['objects_total']} objs, 0 enemies/chests/puzzles",
                "vanilla_p10_p90": f"{obj_dist.get('p10', 18):.0f}..{obj_dist.get('p90', 95):.0f}",
                "explanation": "Inert room with very sparse geometry and no active encounter, treasure, NPC, or tag.",
                "recommendation": "Verify room is intentional scenery/connector or add a landmark, enemy ambush, or secret pot/switch.",
            })

    # Dungeon-level smells
    pac = dungeon_summary["pacing"]
    consec = int(pac.get("max_consecutive_high_threat_depths", 0))
    br = float(pac.get("breather_ratio", 0.0))
    slope = float(pac.get("escalation_slope", 0.0))
    if consec >= 2 or (br < 0.25 and dungeon_summary["room_count"] >= 6) or (slope < -1.8 and len(pac.get("intensity_by_bfs_depth", [])) >= 3):
        smells.append({
            "code": "FLAT_PACING_OR_NO_BREATHER",
            "severity": "medium",
            "room_hex": "DUNGEON",
            "room_name": dungeon_summary["name"],
            "metric": "pacing",
            "observed": f"consec_high={consec}, breather={br:.2f}, slope={slope:+.2f}",
            "vanilla_p10_p90": "breather 0.41..0.82, consec_high <= 1",
            "explanation": "Combat intensity spikes early or runs across multiple BFS depths without puzzle/reward breathers.",
            "recommendation": "Interleave a puzzle/connector breather room between consecutive combat/gauntlet rooms.",
        })

    top = dungeon_summary["topology"]
    if dungeon_summary["room_count"] >= 10 and float(top.get("dead_end_ratio", 0.0)) > 0.50:
        smells.append({
            "code": "UNBALANCED_DEAD_ENDS",
            "severity": "low",
            "room_hex": "DUNGEON",
            "room_name": dungeon_summary["name"],
            "metric": "dead_end_ratio",
            "observed": f"{top['dead_end_ratio']:.2f} ({top['dead_end_count']}/{dungeon_summary['room_count']})",
            "vanilla_p10_p90": "0.10..0.45",
            "explanation": "Over half of dungeon rooms are topological dead ends, increasing backtracking.",
            "recommendation": "Consider adding a return one-way drop or shortcut stair connecting deep wing back toward hub.",
        })

    if tier_eval["tier_alignment"] != "on_target" and (tier == "shrine" or abs(tier_eval["tier_difficulty_delta"]) > 1.5):
        smells.append({
            "code": "DIFFICULTY_TIER_SPIKE",
            "severity": "medium",
            "room_hex": "DUNGEON",
            "room_name": dungeon_summary["name"],
            "metric": "difficulty_rating",
            "observed": f"{dungeon_summary['difficulty_index']:.2f} ({tier_eval['tier_alignment']}, delta {tier_eval['tier_difficulty_delta']:+.2f})",
            "vanilla_p10_p90": f"tier {ref_tier} range {tier_eval['vanilla_tier_range'][0]:.2f}..{tier_eval['vanilla_tier_range'][1]:.2f}",
            "explanation": f"{did} difficulty diverges materially from its vanilla ALTTP '{ref_tier}' tier benchmark.",
            "recommendation": (
                "Tune enemy tiers/hazards/key locks down for smoother progression."
                if tier_eval["tier_alignment"] == "over_tuned"
                else "Add higher-tier enemies, hazard pressure, or an extra puzzle layer to match intended tier weight."
            ),
        })

    return {"justified_oracle_divergences": justified, "actionable_design_smells": smells}


def score_oracle_dungeon(
    spec: dict[str, Any],
    room_bundles: dict[int, tuple[dict[str, Any], dict[str, Any]]],
    raw_rom: bytes,
    corpus: dict[str, Any],
    *,
    custom_vectors: set[int] | None = None,
    interactive_custom_vectors: set[int] | None = None,
    sprite_catalog: dict[int, dict[str, Any]] | None = None,
    route_reports: dict[int, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Score one complete Oracle dungeon across Layers 1, 2, and 3."""
    did = spec["dungeon_id"]
    tier = spec["tier"]
    ref_tier = spec["ref_tier"]
    room_specs = spec["room_specs"]
    ivecs = interactive_custom_vectors if interactive_custom_vectors is not None else (custom_vectors or set())

    rooms: list[dict[str, Any]] = []
    room_styles: dict[str, dict[str, Any]] = {}
    for rid in spec["room_ids"]:
        desc, tt = room_bundles[rid]
        rspec = room_specs[rid]
        # Prefer authoritative Oracle room label from dungeons.json when ROM slot name is vanilla-inherited
        desc_patched = dict(desc)
        if rspec["name"]:
            desc_patched["room_name"] = rspec["name"]
        feat = corpus_mod.extract_room_features(
            rid,
            desc_patched,
            tt,
            raw_rom,
            dungeon_id=did,
            tier=tier,
            is_oracle=True,
            is_entrance_override=(rid in spec["entrances"]),
            is_boss_override=(rid in spec["bosses"]),
            is_miniboss_override=(rid in spec["minibosses"]),
            custom_vectors=custom_vectors,
            sprite_catalog=sprite_catalog,
        )
        upper_hexes = {int(h, 16) for h in feat["tiles"].get("upper_type_hexes", ())}
        feat["tiles"]["interactive_custom_vector_hit"] = bool(upper_hexes & ivecs)
        if route_reports and rid in route_reports:
            feat["route_audit_has_findings"] = bool(route_audit.report_has_findings(route_reports[rid]))
            feat["route_audit_baseline"] = route_reports[rid].get("baseline", {}).get("summary", {})
        rooms.append(feat)
        room_styles[feat["room_hex"]] = score_room_style(feat, corpus, ref_tier=ref_tier)

    summary = corpus_mod.compute_dungeon_summary(
        did,
        spec["name"],
        tier,
        rooms,
        spec["entrances"] or ([spec["room_ids"][0]] if spec["room_ids"] else []),
    )
    l1 = evaluate_layer1_invariants(summary, rooms)
    pacing_eval = score_dungeon_pacing(summary, tier=tier)
    tier_eval = evaluate_tier_alignment(summary["difficulty_index"], corpus, tier=tier, ref_tier=ref_tier)
    key_health = evaluate_key_economy_health(summary)
    mean_style = round(statistics.fmean(s["style_consistency"] for s in room_styles.values()), 1) if room_styles else 0.0
    l3 = classify_layer3_divergences(
        summary,
        rooms,
        room_styles,
        l1,
        tier_eval,
        corpus,
        tier=tier,
        ref_tier=ref_tier,
    )

    l1_errors = sum(1 for f in l1 if f["severity"] == "error")
    l1_warnings = sum(1 for f in l1 if f["severity"] == "warning")

    return {
        "dungeon_id": did,
        "name": spec["name"],
        "tier": tier,
        "vanilla_reference_tier": ref_tier,
        "room_count": summary["room_count"],
        "entrance_rooms": summary["entrance_rooms"],
        "unreachable_rooms": summary["unreachable_rooms"],
        "summary": summary,
        "layer1_invariants": {
            "error_count": l1_errors,
            "warning_count": l1_warnings,
            "findings": l1,
        },
        "layer2_scores": {
            "style_consistency": mean_style,
            "pacing_score": pacing_eval["pacing_score"],
            "pacing_components": pacing_eval["components"],
            "difficulty_rating": summary["difficulty_index"],
            **tier_eval,
            "key_economy_health": key_health,
            "room_styles": room_styles,
        },
        "layer3_divergences": l3,
        "rooms": rooms,
    }


def render_markdown_report(report: dict[str, Any]) -> str:
    """Format multi-dungeon scorer JSON report as an actionable Markdown scorecard."""
    lines: list[str] = []
    lines.append("# Oracle of Secrets — Dungeon Design & Vanilla ALTTP Parity Benchmark\n")
    lines.append(f"- Generated: `{report['generated_utc']}`")
    lines.append(f"- Structure ROM: `{report['rom_path']}` (SHA-256: `{report['rom_sha256'][:16]}...`)")
    if report.get("compiled_rom_path"):
        lines.append(
            f"- Compiled Collision/Dispatch ROM: `{report['compiled_rom_path']}` "
            f"(SHA-256: `{report['compiled_rom_sha256'][:16]}...`, custom `$07:D7D8` vectors={report['custom_vector_count']})"
        )
    lines.append(f"- Reference Corpus: `alttp_vanilla_corpus.json` (SHA-256: `{report['corpus_rom_sha256'][:16]}...`, 296 rooms / 13 dungeons)\n")

    lines.append("## 1. Vanilla ALTTP 5-Tier Difficulty Calibration Reference\n")
    lines.append("| Vanilla Tier | Mean Difficulty | Range | Reference Dungeons |")
    lines.append("|---|---:|---|---|")
    for t in ("intro", "early", "mid", "late", "endgame"):
        ts = report["vanilla_tier_progression"].get(t)
        if ts:
            lines.append(
                f"| `{t}` | {ts['mean_difficulty']:.2f} | {ts['min_difficulty']:.2f}..{ts['max_difficulty']:.2f} | "
                f"{', '.join(ts['dungeons'])} |"
            )

    lines.append("\n## 2. Oracle Dungeon Scorecard Overview\n")
    lines.append("| ID | Dungeon | Tier | Rooms | Unreach | Style | Pacing | Diff (Target) | ΔTier | Alignment | Keys (SK/Src, BK) | L1 Err/Warn | Justified / Smells |")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---|---|---:|---:|")
    for d in report["dungeons"]:
        l1 = d["layer1_invariants"]
        l2 = d["layer2_scores"]
        l3 = d["layer3_divergences"]
        ke = d["summary"]["key_economy"]
        ke_str = f"{ke['unique_small_key_doors']}/{ke['total_small_key_sources']} BK:{ke['big_key_doors']}/{ke['total_big_key_sources']} ({l2['key_economy_health']})"
        lines.append(
            f"| `{d['dungeon_id']}` | {d['name']} | `{d['tier']}` | {d['room_count']} | {len(d['unreachable_rooms'])} | "
            f"{l2['style_consistency']:.1f} | {l2['pacing_score']:.1f} | "
            f"{l2['difficulty_rating']:.2f} ({l2['vanilla_tier_mean']:.2f}) | {l2['tier_difficulty_delta']:+.2f} | "
            f"`{l2['tier_alignment']}` | {ke_str} | {l1['error_count']}/{l1['warning_count']} | "
            f"{len(l3['justified_oracle_divergences'])} / {len(l3['actionable_design_smells'])} |"
        )

    lines.append("\n## 3. Per-Dungeon Design Findings\n")
    for d in report["dungeons"]:
        l1 = d["layer1_invariants"]
        l2 = d["layer2_scores"]
        l3 = d["layer3_divergences"]
        s = d["summary"]
        lines.append(f"### {d['dungeon_id']} — {d['name']} (`{d['tier']}`)")
        lines.append(
            f"- **Metrics:** Rooms `{d['room_count']}`, Max BFS Depth `{s['topology']['max_depth']}`, "
            f"Loops `{s['topology']['loop_count']}`, Dead-End Ratio `{s['topology']['dead_end_ratio']:.2f}`, "
            f"Escalation Slope `{s['pacing']['escalation_slope']:+.2f}`, Breather Ratio `{s['pacing']['breather_ratio']:.2f}`, "
            f"Distinct Puzzles `{s['puzzle_diversity']}` ({', '.join(s['distinct_puzzles']) or 'none'})"
        )
        lines.append(f"- **Role Mix:** `{json.dumps(s['role_mix'])}`")
        if d["unreachable_rooms"]:
            lines.append(f"- **Unreachable from {d['entrance_rooms']}:** `{', '.join(d['unreachable_rooms'])}`")
        if l3["justified_oracle_divergences"]:
            lines.append("- **Justified Oracle Divergences:**")
            for j in l3["justified_oracle_divergences"]:
                lines.append(f"  - `{j['code']}`: {j['summary']}")
        if l1["findings"]:
            lines.append("- **Layer 1 Hard Invariants:**")
            for f in l1["findings"]:
                lines.append(f"  - `[{f['severity'].upper()}] {f['code']}` ({f['room_hex']}): {f['message']}")
        if l3["actionable_design_smells"]:
            lines.append("- **Actionable Design Smells:**")
            for sm in l3["actionable_design_smells"]:
                lines.append(
                    f"  - `[{sm['severity'].upper()}] {sm['code']}` ({sm['room_hex']}): "
                    f"{sm['explanation']} *Fix:* {sm['recommendation']}"
                )
    lines.append("")
    if report.get("diff"):
        lines.append(render_diff_markdown(report["diff"]))
    return "\n".join(lines).rstrip() + "\n"


def _finding_sig(f: dict[str, Any]) -> tuple[str, str, str, str]:
    detail = str(f.get("message", f.get("explanation", "")))
    # Ignore tag-pair hex displays like `(0x01/0x3E)` so resolving one tag slot
    # doesn't look like the still-broken other tag slot changed.
    detail = re.sub(r"\(0x[0-9A-Fa-f]+/0x[0-9A-Fa-f]+\)", "", detail)
    return (
        str(f.get("code", "")),
        str(f.get("room_hex", "")),
        str(f.get("severity", "")),
        detail,
    )


def _diff_finding_lists(
    before_list: list[dict[str, Any]],
    after_list: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (resolved, introduced) preserving multiplicity across same-room findings."""
    before_counts = Counter(_finding_sig(f) for f in before_list)
    after_counts = Counter(_finding_sig(f) for f in after_list)
    rem_after = Counter(after_counts)
    resolved: list[dict[str, Any]] = []
    for f in before_list:
        sig = _finding_sig(f)
        if rem_after[sig] > 0:
            rem_after[sig] -= 1
        else:
            resolved.append(f)
    rem_before = Counter(before_counts)
    introduced: list[dict[str, Any]] = []
    for f in after_list:
        sig = _finding_sig(f)
        if rem_before[sig] > 0:
            rem_before[sig] -= 1
        else:
            introduced.append(f)
    return resolved, introduced


def compute_diff_report(before_report: dict[str, Any], after_report: dict[str, Any]) -> dict[str, Any]:
    """Compare two scorer reports room-by-room and dungeon-by-dungeon."""
    before_by_did = {d["dungeon_id"]: d for d in before_report.get("dungeons", [])}
    after_dids = {d["dungeon_id"] for d in after_report.get("dungeons", [])}
    dungeons_added = sorted(after_dids - set(before_by_did))
    dungeons_removed = sorted(set(before_by_did) - after_dids)
    dungeon_diffs: list[dict[str, Any]] = []

    for ad in after_report.get("dungeons", []):
        did = ad["dungeon_id"]
        bd = before_by_did.get(did)
        if not bd:
            continue
        bl2, al2 = bd["layer2_scores"], ad["layer2_scores"]
        l1_resolved, l1_introduced = _diff_finding_lists(
            bd["layer1_invariants"]["findings"],
            ad["layer1_invariants"]["findings"],
        )
        smells_resolved, smells_introduced = _diff_finding_lists(
            bd["layer3_divergences"]["actionable_design_smells"],
            ad["layer3_divergences"]["actionable_design_smells"],
        )

        b_rooms = {r["room_hex"]: r for r in bd.get("rooms", [])}
        a_rooms = {r["room_hex"]: r for r in ad.get("rooms", [])}
        rooms_added = sorted(set(a_rooms) - set(b_rooms))
        rooms_removed = sorted(set(b_rooms) - set(a_rooms))
        room_changes: list[dict[str, Any]] = []
        for ar in ad.get("rooms", []):
            rh = ar["room_hex"]
            br = b_rooms.get(rh)
            if not br:
                continue
            b_style = bl2["room_styles"].get(rh, {}).get("style_consistency", 0.0)
            a_style = al2["room_styles"].get(rh, {}).get("style_consistency", 0.0)
            d_style = round(a_style - b_style, 1)
            d_walk = round(ar["interior_walkable_ratio"] - br["interior_walkable_ratio"], 3)
            d_sp = int(ar["sprites"]["total"]) - int(br["sprites"]["total"])
            d_en = int(ar["enemy_count"]) - int(br["enemy_count"])
            d_obj = int(ar["objects_total"]) - int(br["objects_total"])
            if d_style or abs(d_walk) >= 0.005 or d_sp or d_en or d_obj:
                room_changes.append({
                    "room_hex": rh,
                    "room_name": ar["room_name"],
                    "delta_style": d_style,
                    "delta_walkable": d_walk,
                    "delta_sprites": d_sp,
                    "delta_enemies": d_en,
                    "delta_objects": d_obj,
                })

        dungeon_diffs.append({
            "dungeon_id": did,
            "name": ad["name"],
            "delta_style": round(al2["style_consistency"] - bl2["style_consistency"], 1),
            "delta_pacing": round(al2["pacing_score"] - bl2["pacing_score"], 1),
            "delta_difficulty": round(al2["difficulty_rating"] - bl2["difficulty_rating"], 2),
            "delta_sprites": sum(int(r["sprites"]["total"]) for r in ad["rooms"]) - sum(int(r["sprites"]["total"]) for r in bd["rooms"]),
            "delta_enemies": sum(int(r["enemy_count"]) for r in ad["rooms"]) - sum(int(r["enemy_count"]) for r in bd["rooms"]),
            "l1_resolved": l1_resolved,
            "l1_introduced": l1_introduced,
            "smells_resolved": smells_resolved,
            "smells_introduced": smells_introduced,
            "rooms_added": rooms_added,
            "rooms_removed": rooms_removed,
            "changed_rooms": room_changes,
        })

    return {
        "before_rom": before_report.get("rom_path"),
        "before_rom_sha256": before_report.get("rom_sha256"),
        "after_rom": after_report.get("rom_path"),
        "after_rom_sha256": after_report.get("rom_sha256"),
        "dungeons_added": dungeons_added,
        "dungeons_removed": dungeons_removed,
        "dungeons": dungeon_diffs,
    }


def render_diff_markdown(diff_report: dict[str, Any]) -> str:
    """Format a Before vs. After scorer diff section in Markdown."""
    lines = ["## 4. Before vs. After Edit Delta\n"]
    lines.append(
        f"- Baseline ROM: `{diff_report.get('before_rom')}` (`{str(diff_report.get('before_rom_sha256', ''))[:16]}...`)"
    )
    lines.append(
        f"- Candidate ROM: `{diff_report.get('after_rom')}` (`{str(diff_report.get('after_rom_sha256', ''))[:16]}...`)\n"
    )
    if diff_report.get("dungeons_added") or diff_report.get("dungeons_removed"):
        lines.append(
            f"- Dungeon Membership Delta: added `{', '.join(diff_report.get('dungeons_added', [])) or 'none'}` | "
            f"removed `{', '.join(diff_report.get('dungeons_removed', [])) or 'none'}`\n"
        )
    lines.append("| ID | Dungeon | ΔStyle | ΔPacing | ΔDiff | ΔSprites | ΔEnemies | L1 Resolved/New | Smells Resolved/New | Rooms Changed |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for dd in diff_report.get("dungeons", []):
        lines.append(
            f"| `{dd['dungeon_id']}` | {dd['name']} | {dd['delta_style']:+.1f} | {dd['delta_pacing']:+.1f} | "
            f"{dd['delta_difficulty']:+.2f} | {dd['delta_sprites']:+d} | {dd['delta_enemies']:+d} | "
            f"+{len(dd['l1_resolved'])}/-{len(dd['l1_introduced'])} | "
            f"+{len(dd['smells_resolved'])}/-{len(dd['smells_introduced'])} | {len(dd['changed_rooms'])} |"
        )
    mem_notes = [
        f"`{dd['dungeon_id']}` (+{', '.join(dd['rooms_added']) or '0'} / -{', '.join(dd['rooms_removed']) or '0'})"
        for dd in diff_report.get("dungeons", [])
        if dd.get("rooms_added") or dd.get("rooms_removed")
    ]
    if mem_notes:
        lines.append(f"\n- Room Membership Changes: {'; '.join(mem_notes)}")
    return "\n".join(lines) + "\n"


def _extract_custom_vector_sets(
    rom_bytes: bytes,
    compiled_rom_path: Path | None,
) -> tuple[str | None, set[int], set[int]]:
    compiled_sha256 = None
    all_vecs: set[int] = set()
    interactive_vecs: set[int] = set()
    target = rom_bytes
    if compiled_rom_path is not None:
        comp_bytes = compiled_rom_path.read_bytes()
        compiled_sha256 = hashlib.sha256(comp_bytes).hexdigest()
        target = route_audit.strip_smc_header(comp_bytes)
    try:
        _, meta = route_audit.inspect_tile_dispatch(target)
        for k, v in meta.get("custom_vectors", {}).items():
            attr = int(k, 16)
            all_vecs.add(attr)
            if isinstance(v, dict) and v.get("kind") in ("conditional", "interaction"):
                interactive_vecs.add(attr)
    except ValueError:
        pass
    return compiled_sha256, all_vecs, interactive_vecs


def run_scoring(
    *,
    rom_path: Path,
    compiled_rom_path: Path | None,
    corpus_path: Path,
    dungeons_json: Path,
    dungeon_arg: str = "all",
    rooms_arg: str | None = None,
    tier_override: str = "mid",
    with_route_audit: bool = False,
    z3ed: str = corpus_mod.DEFAULT_Z3ED,
    workers: int = 8,
) -> dict[str, Any]:
    """Execute end-to-end Oracle dungeon design scoring."""
    raw_bytes = rom_path.read_bytes()
    rom_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    raw_rom = route_audit.strip_smc_header(raw_bytes)
    corpus = json.loads(corpus_path.read_text(encoding="utf-8"))
    catalog = corpus_mod.load_sprite_catalog()
    compiled_sha256, custom_vectors, interactive_custom_vectors = _extract_custom_vector_sets(raw_rom, compiled_rom_path)

    if rooms_arg:
        rids = [int(t.strip(), 16) for t in rooms_arg.split(",") if t.strip()]
        ref_t = "early" if tier_override == "shrine" else tier_override
        specs = [{
            "dungeon_id": "CUSTOM",
            "name": "Custom Room Selection",
            "tier": tier_override,
            "ref_tier": ref_t,
            "room_specs": {rid: {"room_id": rid, "name": "", "type": "normal"} for rid in rids},
            "room_ids": sorted(set(rids)),
            "entrances": rids[:1],
            "bosses": set(),
            "minibosses": set(),
        }]
    else:
        specs = load_oracle_dungeon_specs(dungeons_json, selected=dungeon_arg)

    all_room_ids = sorted({rid for s in specs for rid in s["room_ids"]})
    tile_rom = compiled_rom_path or rom_path

    def fetch_one(rid: int):
        return corpus_mod.fetch_room_z3ed_bundle(z3ed, rom_path, rid, tile_rom_path=tile_rom)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        fetched = list(ex.map(fetch_one, all_room_ids))
    room_bundles = {rid: (desc, tt) for rid, desc, tt in fetched}

    route_reports: dict[int, dict[str, Any]] | None = None
    if with_route_audit:
        collision_cache = route_audit.export_all_custom_collision(z3ed, tile_rom)
        route_reports = {}
        for rid in all_room_ids:
            route_reports[rid] = route_audit.audit(
                rom_path,
                rid,
                z3ed,
                {},
                None,
                None,
                compiled_rom=compiled_rom_path,
                auto_baseline=True,
                custom_collision_cache=collision_cache,
            )

    scored_dungeons = [
        score_oracle_dungeon(
            spec,
            room_bundles,
            raw_rom,
            corpus,
            custom_vectors=custom_vectors,
            interactive_custom_vectors=interactive_custom_vectors,
            sprite_catalog=catalog,
            route_reports=route_reports,
        )
        for spec in specs
    ]

    total_errors = sum(d["layer1_invariants"]["error_count"] for d in scored_dungeons)
    total_warnings = sum(d["layer1_invariants"]["warning_count"] for d in scored_dungeons)

    return {
        "schema_version": 1,
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rom_path": str(rom_path),
        "rom_sha256": rom_sha256,
        "compiled_rom_path": str(compiled_rom_path) if compiled_rom_path else None,
        "compiled_rom_sha256": compiled_sha256,
        "custom_vector_count": len(custom_vectors),
        "interactive_custom_vector_count": len(interactive_custom_vectors),
        "corpus_path": str(corpus_path),
        "corpus_rom_sha256": str(corpus.get("rom_sha256", "")),
        "vanilla_tier_progression": corpus.get("tier_progression_summary", {}),
        "totals": {
            "dungeons": len(scored_dungeons),
            "rooms": len(all_room_ids),
            "l1_errors": total_errors,
            "l1_warnings": total_warnings,
            "smells": sum(len(d["layer3_divergences"]["actionable_design_smells"]) for d in scored_dungeons),
            "justified_divergences": sum(len(d["layer3_divergences"]["justified_oracle_divergences"]) for d in scored_dungeons),
        },
        "dungeons": scored_dungeons,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score Oracle of Secrets dungeons vs. 296-room vanilla ALTTP corpus.")
    parser.add_argument("--rom", type=Path, required=True, help="Structure/base ROM (e.g., Roms/oos168.sfc)")
    parser.add_argument("--compiled-rom", type=Path, default=None, help="Compiled ROM supplying $07:D7D8 vectors & custom collision")
    parser.add_argument("--diff-rom", type=Path, default=None, help="Optional baseline ROM to compute Before vs. After deltas")
    parser.add_argument("--diff-compiled-rom", type=Path, default=None, help="Optional baseline compiled ROM for --diff-rom")
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS, help="Vanilla ALTTP corpus JSON")
    parser.add_argument("--dungeons-json", type=Path, default=DEFAULT_DUNGEONS_JSON, help="Oracle dungeons.json registry")
    parser.add_argument("--dungeon", default="all", help="Dungeon ID, comma-separated IDs, or 'all'")
    parser.add_argument("--rooms", default=None, help="Optional comma-separated hex room IDs (overrides --dungeon)")
    parser.add_argument("--tier", default="mid", choices=TIER_ORDER, help="Target tier for --rooms mode")
    parser.add_argument("--out-json", type=Path, default=None, help="Write full machine-readable report JSON")
    parser.add_argument("--out-md", type=Path, default=None, help="Write human-readable Markdown scorecard")
    parser.add_argument("--strict-l1", action="store_true", help="Exit 1 if any Layer 1 error invariant fails")
    parser.add_argument("--with-route-audit", action="store_true", help="Include dungeon_route_audit baseline checks")
    parser.add_argument("--z3ed", default=corpus_mod.DEFAULT_Z3ED, help="Path to z3ed binary")
    parser.add_argument("--workers", type=int, default=8, help="Parallel z3ed worker threads")
    args = parser.parse_args(argv)

    if not args.rom.exists():
        print(f"ERROR: ROM not found: {args.rom}", file=sys.stderr)
        return 2
    if args.diff_rom is not None and not args.diff_rom.exists():
        print(f"ERROR: --diff-rom not found: {args.diff_rom}", file=sys.stderr)
        return 2
    if not args.corpus.exists():
        print(f"ERROR: Corpus JSON not found: {args.corpus}", file=sys.stderr)
        return 2

    report = run_scoring(
        rom_path=args.rom,
        compiled_rom_path=args.compiled_rom,
        corpus_path=args.corpus,
        dungeons_json=args.dungeons_json,
        dungeon_arg=args.dungeon,
        rooms_arg=args.rooms,
        tier_override=args.tier,
        with_route_audit=args.with_route_audit,
        z3ed=args.z3ed,
        workers=args.workers,
    )
    if args.diff_rom is not None:
        before_report = run_scoring(
            rom_path=args.diff_rom,
            compiled_rom_path=args.diff_compiled_rom,
            corpus_path=args.corpus,
            dungeons_json=args.dungeons_json,
            dungeon_arg=args.dungeon,
            rooms_arg=args.rooms,
            tier_override=args.tier,
            with_route_audit=args.with_route_audit,
            z3ed=args.z3ed,
            workers=args.workers,
        )
        report["diff"] = compute_diff_report(before_report, report)
    md = render_markdown_report(report)

    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.out_md:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(md, encoding="utf-8")

    if not args.out_md:
        print(md)
    else:
        t = report["totals"]
        print(
            f"Scored {t['dungeons']} dungeons ({t['rooms']} rooms) | "
            f"L1={t['l1_errors']} errors/{t['l1_warnings']} warnings | "
            f"Justified={t['justified_divergences']} | Smells={t['smells']}"
        )

    if args.strict_l1 and report["totals"]["l1_errors"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
