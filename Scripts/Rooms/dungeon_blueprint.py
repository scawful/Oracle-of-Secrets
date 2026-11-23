#!/usr/bin/env python3
"""Query vanilla ALTTP reference rooms and generate corpus-grounded dungeon blueprints.

Subcommands:
  - `similar`: find the closest vanilla ALTTP rooms in `alttp_vanilla_corpus.json`
    matching explicit parameters or an existing Oracle room (`--like-room`).
  - `generate`: emit a `DUNGEON_TEMPLATE.md`-compatible pre-authoring blueprint
    with target difficulty/pacing/key/sprite budgets and per-room vanilla ALTTP
    reference anchors.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any

ROOMS_DIR = Path(__file__).resolve().parent
REPO_ROOT = ROOMS_DIR.parents[1]
if str(ROOMS_DIR) not in sys.path:
    sys.path.insert(0, str(ROOMS_DIR))

import dungeon_design_scorer as scorer_mod  # noqa: E402
import enemy_roster_audit as roster_mod  # noqa: E402

DEFAULT_CORPUS = scorer_mod.DEFAULT_CORPUS

TIER_INDEX: dict[str, int] = {
    "intro": 0,
    "early": 1,
    "shrine": 1,
    "mid": 2,
    "late": 3,
    "endgame": 4,
    "non_dungeon": 1,
}

ROLE_AFFINITY: dict[frozenset[str], float] = {
    frozenset({"puzzle_room", "hub"}): 0.50,
    frozenset({"combat_arena", "gauntlet_corridor"}): 0.55,
    frozenset({"boss", "miniboss"}): 0.65,
    frozenset({"connector_or_stairwell", "safe_or_npc"}): 0.45,
    frozenset({"reward_vault", "safe_or_npc"}): 0.40,
    frozenset({"entrance", "hub"}): 0.35,
}


def find_similar_vanilla_rooms(
    corpus: dict[str, Any],
    *,
    role: str | None = None,
    tier: str | None = None,
    puzzles: list[str] | None = None,
    doors: int | None = None,
    walkable: float | None = None,
    enemies: int | None = None,
    objects_total: int | None = None,
    bg2_active: bool | None = None,
    is_dark: bool | None = None,
    top_k: int = 5,
    include_non_dungeon: bool = False,
) -> list[dict[str, Any]]:
    """Rank vanilla ALTTP rooms in `corpus` by weighted normalized similarity."""
    candidates = [
        r for r in corpus.get("rooms", [])
        if include_non_dungeon or r.get("tier") != "non_dungeon"
    ]
    q_puzzles = {p.strip() for p in (puzzles or []) if p.strip()}
    q_tier_idx = TIER_INDEX.get(tier, 1) if tier else None

    scored: list[tuple[float, dict[str, Any]]] = []
    for cand in candidates:
        score = 0.0
        max_weight = 0.0

        # 1. Role similarity (weight 0.25)
        if role:
            max_weight += 0.25
            c_role = str(cand.get("role", ""))
            if c_role == role:
                score += 0.25
            else:
                aff = ROLE_AFFINITY.get(frozenset({c_role, role}), 0.0)
                score += 0.25 * aff

        # 2. Puzzle overlap (weight 0.25)
        if puzzles is not None:
            max_weight += 0.25
            c_puz = set(cand.get("puzzle_types", []))
            if not q_puzzles and not c_puz:
                score += 0.25
            elif q_puzzles and c_puz:
                score += 0.25 * (len(q_puzzles & c_puz) / len(q_puzzles | c_puz))
            elif c_puz:
                score += 0.03

        # 3. Tier proximity (weight 0.12)
        if q_tier_idx is not None:
            max_weight += 0.12
            c_tier_idx = TIER_INDEX.get(str(cand.get("tier", "early")), 1)
            dist = abs(q_tier_idx - c_tier_idx)
            tier_sim = {0: 1.0, 1: 0.60, 2: 0.25}.get(dist, 0.05)
            score += 0.12 * tier_sim

        # 4. Walkable interior ratio proximity (weight 0.10)
        if walkable is not None:
            max_weight += 0.10
            diff = abs(float(cand.get("interior_walkable_ratio", 0.5)) - float(walkable))
            score += 0.10 * max(0.0, 1.0 - diff / 0.55)

        # 5. Enemy count proximity (weight 0.10)
        if enemies is not None:
            max_weight += 0.10
            diff = abs(int(cand.get("enemy_count", 0)) - int(enemies))
            score += 0.10 * max(0.0, 1.0 - diff / 8.0)

        # 6. Door count proximity (weight 0.08)
        if doors is not None:
            max_weight += 0.08
            diff = abs(int(cand.get("outer_door_count", cand.get("door_count", 1))) - int(doors))
            score += 0.08 * max(0.0, 1.0 - diff / 4.0)

        # 7. Object count proximity (weight 0.05)
        if objects_total is not None:
            max_weight += 0.05
            diff = abs(int(cand.get("objects_total", 40)) - int(objects_total))
            score += 0.05 * max(0.0, 1.0 - diff / 100.0)

        # 8. BG2 / Dark flags (weight 0.025 each)
        if bg2_active is not None:
            max_weight += 0.025
            if bool(cand.get("tiles", {}).get("bg2_active", False)) == bool(bg2_active):
                score += 0.025
        if is_dark is not None:
            max_weight += 0.025
            if bool(cand.get("header", {}).get("is_dark", False)) == bool(is_dark):
                score += 0.025

        sim = round(score / max(1e-6, max_weight), 3)
        scored.append((sim, cand))

    scored.sort(key=lambda pair: (-pair[0], pair[1]["room_id"]))
    results: list[dict[str, Any]] = []
    for sim, r in scored[:max(1, top_k)]:
        hdr = r.get("header", {})
        results.append({
            "similarity": sim,
            "room_id": r["room_id"],
            "room_hex": r["room_hex"],
            "room_name": r["room_name"],
            "dungeon_id": r["dungeon_id"],
            "tier": r["tier"],
            "role": r["role"],
            "puzzle_types": r.get("puzzle_types", []),
            "tags": [hdr.get("tag1_hex", "0x00"), hdr.get("tag2_hex", "0x00")],
            "objects_total": r["objects_total"],
            "door_count": r.get("outer_door_count", r["door_count"]),
            "enemy_count": r["enemy_count"],
            "interior_walkable_ratio": r["interior_walkable_ratio"],
            "threat_score": r["threat_score"],
            "complexity_score": r["complexity_score"],
            "bg2_active": bool(r.get("tiles", {}).get("bg2_active", False)),
            "is_dark": bool(hdr.get("is_dark", False)),
        })
    return results


def _allocate_role_plan(room_count: int, *, tier: str) -> list[str]:
    """Build an ordered progression sequence of N room roles from entrance to climax."""
    climax_role = "miniboss" if tier == "shrine" else "boss"
    if room_count <= 0:
        return []
    if room_count == 1:
        return ["entrance"]
    if room_count == 2:
        return ["entrance", climax_role]
    if room_count == 3:
        return ["entrance", "puzzle_room", climax_role]

    # Always open with entrance and finish on boss (or miniboss if shrine)
    roles: list[str] = ["entrance"]
    middle_n = room_count - 2
    cycle = (
        ["puzzle_room", "combat_arena", "puzzle_room", "reward_vault", "gauntlet_corridor", "hub"]
        if tier == "shrine"
        else [
            "puzzle_room",
            "hub",
            "combat_arena",
            "puzzle_room",
            "reward_vault",
            "gauntlet_corridor",
            "puzzle_room",
            "miniboss",
            "combat_arena",
            "connector_or_stairwell",
        ]
    )
    for idx in range(middle_n):
        cand_role = cycle[idx % len(cycle)]
        if cand_role == "miniboss" and roles.count("miniboss") >= 1:
            cand_role = "gauntlet_corridor"
        if cand_role == "hub" and roles.count("hub") >= max(1, room_count // 6):
            cand_role = "puzzle_room"
        roles.append(cand_role)
    roles.append(climax_role)
    return roles


def _build_blueprint_topology(
    slot_specs: list[dict[str, Any]],
    sk_budget: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build deterministic key-solvent spine edges, return loop(s), and key assignments."""
    n = len(slot_specs)
    edges: list[dict[str, Any]] = []
    if n <= 1:
        return edges, {"small_key_doors": [], "small_key_sources": []}

    # Choose up to sk_budget forward edges starting strictly after slot 0 -> 1 so
    # pre-lock rooms exist to hold every Small Key before its locked gate.
    candidate_indices = list(range(1, n - 1)) or [0]
    actual_locks = min(sk_budget, len(candidate_indices))
    if actual_locks == 1:
        lock_edge_indices = [candidate_indices[-1]]
    elif actual_locks > 1:
        step = (len(candidate_indices) - 1) / max(1, actual_locks - 1)
        lock_edge_indices = sorted({candidate_indices[int(round(k * step))] for k in range(actual_locks)})
    else:
        lock_edge_indices = []
    lock_num_by_edge = {edge_idx: k + 1 for k, edge_idx in enumerate(lock_edge_indices)}

    for idx in range(n - 1):
        src = slot_specs[idx]
        dst = slot_specs[idx + 1]
        if idx in lock_num_by_edge:
            gate = f"SK #{lock_num_by_edge[idx]} Small Key Door (0x1C)"
        elif dst["role"] in ("boss", "miniboss"):
            gate = "Kill-All / Puzzle Shutter (0x18, two-sided reopen trigger)"
        elif idx == 0:
            gate = "Open Door / Entry Switch"
        else:
            gate = "Normal / Switch Shutter (0x18)"
        edges.append({"from": src["slot"], "to": dst["slot"], "gate": gate})

    # Place at least actual_locks + 1 Small Key sources strictly before each lock.
    total_sources = max(1, actual_locks + 1)
    source_entries: list[dict[str, Any]] = []
    source_pool_indices = [i for i in range(max(1, lock_edge_indices[-1] + 1 if lock_edge_indices else n - 1))]
    if not source_pool_indices:
        source_pool_indices = [0]
    for s_idx in range(total_sources):
        if lock_edge_indices:
            max_pre_idx = lock_edge_indices[min(s_idx, len(lock_edge_indices) - 1)]
        else:
            max_pre_idx = n - 2
        room_idx = max(0, min(max_pre_idx, source_pool_indices[s_idx % len(source_pool_indices)]))
        source_entries.append({
            "source_index": s_idx + 1,
            "slot": slot_specs[room_idx]["slot"],
            "bfs_depth": slot_specs[room_idx]["target_bfs_depth"],
            "kind": "Small Key Chest" if s_idx < actual_locks else "Enemy Key Drop / Pot Reserve",
        })

    key_doors = [
        {
            "lock": f"SK #{lock_num_by_edge[eidx]}",
            "from": slot_specs[eidx]["slot"],
            "to": slot_specs[eidx + 1]["slot"],
        }
        for eidx in lock_edge_indices
    ]

    # Add return loop edge for >= 4 rooms
    if n >= 4:
        edges.append({
            "from": slot_specs[-1]["slot"],
            "to": slot_specs[0]["slot"],
            "gate": "One-Way Return Warp / Shortcut Ledge",
        })

    return edges, {"small_key_doors": key_doors, "small_key_sources": source_entries}


def generate_dungeon_blueprint(
    corpus: dict[str, Any],
    *,
    name: str,
    dungeon_id: str,
    tier: str,
    room_count: int,
    mechanics: list[str] | None = None,
    signature_enemies: list[str] | None = None,
    room_slots: list[str] | None = None,
    theme: str = "",
) -> dict[str, Any]:
    """Generate a pre-authoring dungeon blueprint grounded in vanilla ALTTP statistics."""
    ref_tier = "early" if tier == "shrine" else tier
    tier_stats = corpus.get("tier_progression_summary", {}).get(ref_tier, {})
    density_budget = roster_mod.TIER_DENSITY_BUDGETS.get(tier, roster_mod.TIER_DENSITY_BUDGETS["mid"])
    mech_list = [m.strip() for m in (mechanics or ["floor_switch", "push_block"]) if m.strip()]

    target_mean = float(tier_stats.get("mean_difficulty", 5.5))
    target_min = float(tier_stats.get("min_difficulty", round(target_mean - 0.7, 2)))
    target_max = float(tier_stats.get("max_difficulty", round(target_mean + 0.7, 2)))
    if tier == "shrine":
        target_range = [round(max(3.0, target_min - 0.3), 2), round(target_max, 2)]
    else:
        target_range = [round(target_min, 2), round(target_max, 2)]

    role_plan = _allocate_role_plan(room_count, tier=tier)
    max_depth = max(
        1,
        (room_count - 1) if room_count <= 5 else ((room_count + 1) // 2 if room_count <= 8 else (room_count // 3 + 1)),
    )

    # Build per-room target specs + top-2 vanilla references per slot
    slot_specs: list[dict[str, Any]] = []
    max_room_en = int(density_budget["max_room_enemies"])
    max_room_sp = int(density_budget["max_room_sprites"])

    for i, role in enumerate(role_plan):
        progress = i / max(1, len(role_plan) - 1)
        if room_count <= 5:
            target_depth = i
        else:
            target_depth = 0 if i == 0 else min(max_depth, 1 + int(round(progress * (max_depth - 1))))

        # Assign target enemy, threat, and floor targets by role
        if role == "entrance":
            tgt_en = min(3, max_room_en - 2)
            tgt_walk = 0.62
            tgt_threat = 1.8
            tgt_doors = 2
            slot_puzzles = mech_list[:1]
        elif role == "puzzle_room":
            tgt_en = min(3, max_room_en - 2)
            tgt_walk = 0.58
            tgt_threat = round(2.4 + progress * 1.4, 2)
            tgt_doors = 2
            slot_puzzles = [mech_list[i % len(mech_list)]] if mech_list else ["floor_switch"]
        elif role == "reward_vault" or role == "connector_or_stairwell":
            tgt_en = 1
            tgt_walk = 0.64
            tgt_threat = 1.1
            tgt_doors = 2
            slot_puzzles = []
        elif role == "hub":
            tgt_en = min(4, max_room_en - 1)
            tgt_walk = 0.54
            tgt_threat = round(3.0 + progress * 1.6, 2)
            tgt_doors = 3
            slot_puzzles = mech_list[:2]
        elif role == "combat_arena":
            tgt_en = min(max_room_en - 1, max(3, int(round(3 + progress * 2.5))))
            tgt_walk = 0.56
            tgt_threat = round(3.6 + progress * 2.4, 2)
            tgt_doors = 2
            slot_puzzles = ["kill_all"]
        elif role == "gauntlet_corridor":
            tgt_en = min(max_room_en, max(4, int(round(4 + progress * 2.5))))
            tgt_walk = 0.48
            tgt_threat = round(4.2 + progress * 2.6, 2)
            tgt_doors = 2
            slot_puzzles = mech_list[1:2] or mech_list[:1]
        elif role == "miniboss":
            tgt_en = 1
            tgt_walk = 0.64
            tgt_threat = round(4.8 + progress * 2.0, 2)
            tgt_doors = 2
            slot_puzzles = ["kill_all"]
            query_puzzles: list[str] | None = ["kill_all"]
        else:  # boss
            tgt_en = 1
            tgt_walk = 0.70
            tgt_threat = round(5.0 + (0.6 * TIER_INDEX.get(tier, 2)), 2)
            tgt_doors = 1
            slot_puzzles = ["boss_gate"]
            query_puzzles = None

        if role not in ("miniboss", "boss"):
            query_puzzles = slot_puzzles

        slot_hex = room_slots[i] if room_slots and i < len(room_slots) else f"SLOT_{i + 1:02d}"
        refs = find_similar_vanilla_rooms(
            corpus,
            role=role,
            tier=ref_tier,
            puzzles=query_puzzles,
            doors=tgt_doors,
            walkable=tgt_walk,
            enemies=tgt_en,
            top_k=2,
        )
        slot_specs.append({
            "index": i + 1,
            "slot": slot_hex,
            "role": role,
            "target_bfs_depth": target_depth,
            "puzzle_focus": slot_puzzles,
            "max_enemies": tgt_en,
            "max_sprites": min(max_room_sp, tgt_en + 3),
            "min_walkable_interior": round(max(0.40, tgt_walk - 0.12), 2),
            "target_threat": tgt_threat,
            "vanilla_references": refs,
        })

    # Suggested small-key lock count calibrated to room count & tier
    sk_budget = max(1, min(6, round(room_count / (4.5 if tier in ("intro", "early", "shrine") else 3.2))))
    if room_count <= 5:
        sk_budget = 1
    graph_edges, key_assignment_plan = _build_blueprint_topology(slot_specs, sk_budget)

    return {
        "schema_version": 1,
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "dungeon_id": dungeon_id,
        "name": name,
        "tier": tier,
        "vanilla_reference_tier": ref_tier,
        "theme": theme or name,
        "room_count": room_count,
        "mechanics": mech_list,
        "signature_enemies": list(signature_enemies or []),
        "budgets": {
            "difficulty_target_mean": round(target_mean, 2),
            "difficulty_target_range": target_range,
            "max_avg_enemies_per_room": float(density_budget["max_avg_enemies"]),
            "max_room_enemies": max_room_en,
            "max_room_sprites": max_room_sp,
            "min_median_walkable_interior": 0.55,
            "target_breather_ratio": [0.42, 0.68],
            "target_escalation_slope": ">= +1.2" if max_depth >= 3 else ">= +0.5",
            "suggested_unique_small_key_doors": sk_budget,
            "min_small_key_sources": sk_budget + 1,
            "target_loops": max(1, room_count // 5),
        },
        "role_counts": {r: role_plan.count(r) for r in dict.fromkeys(role_plan)},
        "room_plan": slot_specs,
        "graph_edges": graph_edges,
        "key_assignment_plan": key_assignment_plan,
    }


def render_similar_markdown(matches: list[dict[str, Any]], query_desc: str) -> str:
    lines = [f"# Vanilla ALTTP Reference Room Matches ({query_desc})\n"]
    lines.append("| Rank | Sim | Room | Dungeon | Tier | Role | Objs | En | Walk | Threat | Puzzles | Tags |")
    lines.append("|---:|---:|---|---|---|---:|---:|---:|---:|---:|---|---|")
    for idx, m in enumerate(matches, 1):
        lines.append(
            f"| {idx} | {m['similarity']:.3f} | `{m['room_hex']}` {m['room_name']} | "
            f"`{m['dungeon_id']}` | `{m['tier']}` | `{m['role']}` | {m['objects_total']} | "
            f"{m['enemy_count']} | {m['interior_walkable_ratio']:.2f} | {m['threat_score']:.2f} | "
            f"{', '.join(m['puzzle_types']) or 'none'} | `{'/'.join(m['tags'])}` |"
        )
    return "\n".join(lines) + "\n"


def render_blueprint_markdown(bp: dict[str, Any]) -> str:
    b = bp["budgets"]
    lines: list[str] = []
    lines.append(f"# {bp['name']} (`{bp['dungeon_id']}`) — Corpus-Grounded Dungeon Blueprint\n")
    lines.append(f"- **Tier:** `{bp['tier']}` (calibrated against vanilla ALTTP `{bp['vanilla_reference_tier']}`)")
    lines.append(f"- **Theme:** {bp['theme']}")
    lines.append(f"- **Planned Room Count:** `{bp['room_count']}` | **Role Mix:** `{json.dumps(bp['role_counts'])}`")
    lines.append(f"- **Target Difficulty:** `{b['difficulty_target_mean']:.2f}` (acceptable band `{b['difficulty_target_range'][0]:.2f}..{b['difficulty_target_range'][1]:.2f}`)")
    lines.append(
        f"- **Density Caps:** `<= {b['max_avg_enemies_per_room']:.1f}` avg enemies/room, "
        f"`<= {b['max_room_enemies']}` enemies/room, `<= {b['max_room_sprites']}` static sprites/room"
    )
    lines.append(
        f"- **Pacing & Keys:** Escalation `{b['target_escalation_slope']}`, "
        f"Breather `{b['target_breather_ratio'][0]:.2f}..{b['target_breather_ratio'][1]:.2f}`, "
        f"Small-Key Doors `{b['suggested_unique_small_key_doors']}` (place `>= {b['min_small_key_sources']}` key sources), "
        f"Min Loops `{b['target_loops']}`"
    )
    lines.append(f"- **Mechanics:** {', '.join(bp['mechanics'])}")
    if bp["signature_enemies"]:
        lines.append(f"- **Signature Enemy Palette:** {', '.join(bp['signature_enemies'])}")
    lines.append("")

    lines.append("## Required Three-Reference Study (`DUNGEON_TEMPLATE.md`)\n")
    lines.append("| Source | Build, room, and evidence | Design choice and its effect here |")
    lines.append("|---|---|---|")
    top_refs = [
        f"`{rm['vanilla_references'][0]['room_hex']}` {rm['vanilla_references'][0]['room_name']} ({rm['vanilla_references'][0]['similarity']:.2f})"
        for rm in bp["room_plan"][:3]
        if rm.get("vanilla_references")
    ]
    lines.append(
        f"| Oracle of Secrets | `{bp['dungeon_id']}` (`{bp['tier']}`, {bp['room_count']} rooms; mechanics: {', '.join(bp['mechanics'])}) | "
        f"Targets `difficulty {b['difficulty_target_mean']:.2f}` with `<= {b['max_avg_enemies_per_room']:.1f}` combat enemies/room and custom signature enemies. |"
    )
    lines.append(
        f"| Nintendo (Vanilla ALTTP) | `alttp_vanilla_corpus.json` (`{bp['vanilla_reference_tier']}` tier refs: {', '.join(top_refs) or 'n/a'}) | "
        f"Calibrates room sightlines, breather pacing (`{b['target_breather_ratio'][0]:.2f}..{b['target_breather_ratio'][1]:.2f}`), and key economy (`SK={b['suggested_unique_small_key_doors']}/{b['min_small_key_sources']}`). |"
    )
    lines.append(
        "| Zelda III Hacking Community | Community pacing / GBC dungeon conventions | "
        "Requires unambiguous switch/shutter two-sided triggers, positive hazard escalation, and a return shortcut from climax to entrance. |\n"
    )

    lines.append("## Room-by-Room Reference Plan\n")
    lines.append("| Slot | Role | BFS Depth | Mechanics | Max En/Sp | Min Walk | Target Threat | Closest Vanilla ALTTP Rooms (Top 2) |")
    lines.append("|---|---|---:|---|---:|---:|---:|---|")
    for rm in bp["room_plan"]:
        refs_str = "; ".join(
            f"`{r['room_hex']}` {r['room_name']} (sim {r['similarity']:.2f})"
            for r in rm["vanilla_references"]
        )
        lines.append(
            f"| `{rm['slot']}` | `{rm['role']}` | {rm['target_bfs_depth']} | "
            f"{', '.join(rm['puzzle_focus']) or 'breather/boss'} | {rm['max_enemies']}/{rm['max_sprites']} | "
            f"{rm['min_walkable_interior']:.2f} | {rm['target_threat']:.2f} | {refs_str} |"
        )
    lines.append("")

    kap = bp.get("key_assignment_plan", {})
    lines.append("## Graph Edges & Key-Lock Assignment\n")
    for e in bp.get("graph_edges", []):
        lines.append(f"- `{e['from']}` -> `{e['to']}`: {e['gate']}")
    if kap.get("small_key_sources"):
        src_str = "; ".join(
            f"Source #{s['source_index']} `{s['slot']}` (depth {s['bfs_depth']}, {s['kind']})"
            for s in kap["small_key_sources"]
        )
        lines.append(f"- Key Sources (`>= {len(kap.get('small_key_doors', [])) + 1}` pre-lock): {src_str}")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Find vanilla ALTTP reference rooms and generate Oracle dungeon blueprints.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sim = sub.add_parser("similar", help="Find closest vanilla ALTTP rooms to query criteria or an Oracle room.")
    p_sim.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    p_sim.add_argument("--benchmark-json", type=Path, default=None, help="Optional Oracle scorer JSON for --like-room")
    p_sim.add_argument("--like-room", default=None, help="Hex ID of existing Oracle room in --benchmark-json")
    p_sim.add_argument("--role", default=None)
    p_sim.add_argument("--tier", default=None)
    p_sim.add_argument("--puzzles", default=None, help="Comma-separated puzzle types")
    p_sim.add_argument("--doors", type=int, default=None)
    p_sim.add_argument("--walkable", type=float, default=None)
    p_sim.add_argument("--enemies", type=int, default=None)
    p_sim.add_argument("--bg2", action=argparse.BooleanOptionalAction, default=None)
    p_sim.add_argument("--dark", action=argparse.BooleanOptionalAction, default=None)
    p_sim.add_argument("--top-k", type=int, default=5)
    p_sim.add_argument("--include-non-dungeon", action="store_true")
    p_sim.add_argument("--out-json", type=Path, default=None)

    p_gen = sub.add_parser("generate", help="Generate a corpus-grounded pre-authoring dungeon blueprint.")
    p_gen.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    p_gen.add_argument("--name", required=True)
    p_gen.add_argument("--id", required=True)
    p_gen.add_argument("--tier", required=True, choices=("intro", "shrine", "early", "mid", "late", "endgame"))
    p_gen.add_argument("--rooms", type=int, required=True)
    p_gen.add_argument("--mechanics", default="floor_switch,push_block")
    p_gen.add_argument("--signature-enemies", default="")
    p_gen.add_argument("--room-slots", default="", help="Optional comma-separated target room hex IDs")
    p_gen.add_argument("--theme", default="")
    p_gen.add_argument("--out-json", type=Path, default=None)
    p_gen.add_argument("--out-md", type=Path, default=None)

    args = parser.parse_args(argv)
    corpus = json.loads(args.corpus.read_text(encoding="utf-8"))

    if args.cmd == "similar":
        role = args.role
        tier = args.tier
        puzzles = [t.strip() for t in args.puzzles.split(",") if t.strip()] if args.puzzles else None
        doors = args.doors
        walkable = args.walkable
        enemies = args.enemies
        bg2 = args.bg2
        dark = args.dark
        qdesc = args.like_room or f"role={role}, tier={tier}"

        if args.like_room:
            if args.benchmark_json is None:
                print("ERROR: --like-room requires --benchmark-json", file=sys.stderr)
                return 2
            rep = json.loads(args.benchmark_json.read_text(encoding="utf-8"))
            target_hex = f"0x{int(args.like_room, 16):03X}"
            found = next(
                (r for d in rep.get("dungeons", []) for r in d.get("rooms", []) if r["room_hex"] == target_hex),
                None,
            )
            if not found:
                print(f"ERROR: room {target_hex} not found in {args.benchmark_json}", file=sys.stderr)
                return 2
            role = role or found["role"]
            tier = tier or found["tier"]
            if puzzles is None:
                puzzles = found.get("puzzle_types", [])
            if doors is None:
                doors = found.get("outer_door_count", found["door_count"])
            if walkable is None:
                walkable = found["interior_walkable_ratio"]
            if enemies is None:
                enemies = found["enemy_count"]

        matches = find_similar_vanilla_rooms(
            corpus,
            role=role,
            tier=tier,
            puzzles=puzzles,
            doors=doors,
            walkable=walkable,
            enemies=enemies,
            bg2_active=bg2,
            is_dark=dark,
            top_k=args.top_k,
            include_non_dungeon=args.include_non_dungeon,
        )
        if args.out_json:
            args.out_json.parent.mkdir(parents=True, exist_ok=True)
            args.out_json.write_text(json.dumps(matches, indent=2) + "\n", encoding="utf-8")
        print(render_similar_markdown(matches, qdesc))
        return 0

    slots = [s.strip() for s in args.room_slots.split(",") if s.strip()] if args.room_slots else None
    sigs = [s.strip() for s in args.signature_enemies.split(",") if s.strip()] if args.signature_enemies else None
    mechs = [m.strip() for m in args.mechanics.split(",") if m.strip()]
    bp = generate_dungeon_blueprint(
        corpus,
        name=args.name,
        dungeon_id=args.id,
        tier=args.tier,
        room_count=args.rooms,
        mechanics=mechs,
        signature_enemies=sigs,
        room_slots=slots,
        theme=args.theme,
    )
    md = render_blueprint_markdown(bp)
    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(bp, indent=2) + "\n", encoding="utf-8")
    if args.out_md:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(md, encoding="utf-8")
    if not args.out_md:
        print(md)
    else:
        print(f"Generated blueprint {bp['dungeon_id']} ({bp['room_count']} rooms, target diff {bp['budgets']['difficulty_target_mean']:.2f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
