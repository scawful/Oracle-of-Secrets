#!/usr/bin/env python3
"""Cross-dungeon enemy density, repetition, and Jaccard overlap auditor.

Compares Oracle of Secrets' dungeon enemy rosters against the 296-room vanilla
ALTTP reference corpus (`alttp_vanilla_corpus.json`) and `Data/sprite_catalog.json`
to identify:
  - Over-repeated vanilla enemy types (e.g. Stalfos, Red/Blue Miri)
  - High pairwise Jaccard overlap between dungeons
  - Sprite-slot and enemy-density budget violations per tier
  - Concrete per-dungeon signature swap targets for custom Oracle enemies
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any

ROOMS_DIR = Path(__file__).resolve().parent
REPO_ROOT = ROOMS_DIR.parents[1]
if str(ROOMS_DIR) not in sys.path:
    sys.path.insert(0, str(ROOMS_DIR))

import alttp_room_corpus as corpus_mod  # noqa: E402
import dungeon_design_scorer as scorer_mod  # noqa: E402

DEFAULT_CORPUS = scorer_mod.DEFAULT_CORPUS
DEFAULT_DUNGEONS_JSON = scorer_mod.DEFAULT_DUNGEONS_JSON
DEFAULT_SPRITE_CATALOG = corpus_mod.DEFAULT_SPRITE_CATALOG

TIER_DENSITY_BUDGETS: dict[str, dict[str, float | int]] = {
    "intro": {"max_avg_enemies": 3.5, "max_room_enemies": 5, "max_room_sprites": 8},
    "early": {"max_avg_enemies": 4.0, "max_room_enemies": 6, "max_room_sprites": 10},
    "mid": {"max_avg_enemies": 5.0, "max_room_enemies": 7, "max_room_sprites": 10},
    "late": {"max_avg_enemies": 6.0, "max_room_enemies": 8, "max_room_sprites": 11},
    "endgame": {"max_avg_enemies": 6.5, "max_room_enemies": 9, "max_room_sprites": 12},
    "shrine": {"max_avg_enemies": 5.0, "max_room_enemies": 7, "max_room_sprites": 10},
}

NON_COMBAT_ENEMY_IDS: set[str] = {
    "0xEF",  # Sprite_Poltergeist (haunted furniture props)
    "0x14",  # Sprite_BusinessScrub (merchant / NPC scrub)
    "0xB8",  # Sprite_SeaZora / ZoraPrincess NPC
}

VANILLA_ENEMY_LABELS: dict[str, str] = {
    "0x02": "UnusedSlot02",
    "0x08": "Octorok",
    "0x09": "Mouldrum",
    "0x0A": "4WayOctorok",
    "0x0C": "HoveringRock",
    "0x0E": "SnapDragon",
    "0x11": "Hinox",
    "0x13": "MiniHelmasaur",
    "0x16": "Mutant",
    "0x18": "Moldorm",
    "0x19": "Poe/Ghini",
    "0x20": "BombSlug",
    "0x22": "HoppingBulb",
    "0x23": "RedMiri",
    "0x24": "BlueMiri",
    "0x26": "BlueOrb/Bari",
    "0x41": "BlueSoldier",
    "0x42": "GreenSoldier",
    "0x43": "RedSpearSoldier",
    "0x44": "Warrior",
    "0x46": "BlueArcher",
    "0x47": "GreenGrassArcher",
    "0x48": "RedSpearKnight",
    "0x4B": "Knight",
    "0x4D": "Bunny",
    "0x4E": "Tentacle2",
    "0x4F": "Tentacle",
    "0x63": "SandCrab1",
    "0x64": "SandCrab2",
    "0x6A": "MorningStar",
    "0x6D": "Rat",
    "0x6E": "Rope",
    "0x6F": "Keese",
    "0x71": "Leever",
    "0x7C": "StalfosHead",
    "0x80": "Lanmola",
    "0x81": "WaterBug",
    "0x83": "GreenRocklops",
    "0x84": "RedRocklops",
    "0x86": "Triceritops",
    "0x8B": "Gibdo",
    "0x8D": "ArrghusPuff",
    "0x8E": "Shell",
    "0x8F": "Blob",
    "0x91": "StalfosKnight",
    "0x92": "Helmasaur",
    "0x93": "RedOrb",
    "0x99": "Penguin",
    "0x9B": "Wizzrobe",
    "0x9D": "VRat",
    "0xA1": "Freezor",
    "0xA5": "GreenLizard",
    "0xA6": "RedLizard",
    "0xA7": "Stalfos",
    "0xB7": "KikiNPC",
    "0xB8": "SeaZoraNPC",
    "0xCA": "Chomp",
    "0xEF": "PoltergeistProp",
}

SUGGESTED_SIGNATURE_THEMES: dict[str, dict[str, Any]] = {
    "D1": {
        "theme": "Mushroom Grotto / Forest",
        "signature_candidates": ["0x05 HelmetChuchu", "0x86 DekuBaba", "0xB1 Puffstool"],
        "replace_vanilla": ["0xA7", "0x24"],
    },
    "D2": {
        "theme": "Tail Palace / Toad Sanctuary",
        "signature_candidates": ["0x05 HelmetChuchu", "0x86 DekuBaba", "0x18 Moldorm"],
        "replace_vanilla": ["0x8F", "0x23", "0x24"],
    },
    "D3": {
        "theme": "Kalyxo Castle / Garrison Fortress",
        "signature_candidates": ["0x1D Darknut", "0x43 RedSpearSoldier", "0x6A MorningStar"],
        "replace_vanilla": ["0x6F", "0x6E", "0x41"],
    },
    "D4": {
        "theme": "Zora Temple / Sunken Aqueduct",
        "signature_candidates": ["0xAE SeaUrchin", "0xAB CheepCheep", "0x81 WaterBug"],
        "replace_vanilla": ["0xA7", "0x23", "0x24"],
    },
    "D5": {
        "theme": "Glacia Estate / Haunted Cryo-Manor",
        "signature_candidates": ["0x99 Penguin", "0xB4 NightPoe", "0xA1 Freezor"],
        "replace_vanilla": ["0x23", "0x24"],
    },
    "D6": {
        "theme": "Goron Mines / Subterranean Forge",
        "signature_candidates": ["0xA8 AntiKirby", "0x64 BombChaser/SandCrab2", "0x71 Leever"],
        "replace_vanilla": ["0x23", "0x24"],
    },
    "D7": {
        "theme": "Dragon Ship / Haunted Pirate Galleon",
        "signature_candidates": ["0xA4 PolsVoice", "0xB4 NightPoe", "0x9B Wizzrobe"],
        "replace_vanilla": ["0xA7", "0x23", "0x24"],
    },
    "FOS": {
        "theme": "Fortress of Secrets / Twin Endgame Citadel",
        "signature_candidates": ["0x1D Darknut", "0xCD ThunderGhost", "0x2C Goriya"],
        "replace_vanilla": ["0x23", "0x24", "0x8F"],
    },
    "SOP": {
        "theme": "Shrine of Power / Martial Trial",
        "signature_candidates": ["0x1D Darknut", "0x9C PigMoblin", "0x91 StalfosKnight"],
        "replace_vanilla": ["0x23", "0x24"],
    },
    "SOC": {
        "theme": "Shrine of Courage / Precision Gauntlet",
        "signature_candidates": ["0x2C Goriya", "0xA9 Wolfos", "0xCD ThunderGhost"],
        "replace_vanilla": ["0x9B", "0x23", "0x8F"],
    },
    "SOW": {
        "theme": "Shrine of Wisdom / Aquatic Mind Trial",
        "signature_candidates": ["0xAE SeaUrchin", "0xCC Booki", "0xA4 PolsVoice"],
        "replace_vanilla": ["0x81", "0xA7"],
    },
}


def resolve_enemy_label(eid_hex: str, custom_enemies: dict[str, dict[str, Any]]) -> str:
    norm = f"0x{int(eid_hex, 16):02X}"
    if norm in custom_enemies:
        return str(custom_enemies[norm]["primary_name"])
    return VANILLA_ENEMY_LABELS.get(norm, norm)


def load_custom_enemy_catalog(sprite_catalog_path: Path) -> dict[str, dict[str, Any]]:
    """Return custom Oracle combat enemies keyed by normalized hex ID ('0x1D')."""
    if not sprite_catalog_path.exists():
        return {}
    raw = json.loads(sprite_catalog_path.read_text(encoding="utf-8"))
    out: dict[str, dict[str, Any]] = {}
    for entry in raw.get("sprites", {}).values():
        dec = entry.get("id_dec")
        paths = [str(p) for p in entry.get("paths", [])]
        if not isinstance(dec, int):
            continue
        eid_hex = f"0x{dec:02X}"
        if eid_hex in NON_COMBAT_ENEMY_IDS:
            continue
        # Include Wolfos (0xA9): its roving enemy subtypes share Sprites/Bosses/wolfos.asm.
        if any("Sprites/Enemies/" in p for p in paths) or dec == 0xA9:
            out[eid_hex] = {
                "id_hex": eid_hex,
                "primary_name": str(entry.get("primary_name", f"Sprite_0x{dec:02X}")),
                "group": str(entry.get("group", "")),
                "paths": paths,
            }
    return dict(sorted(out.items()))


def _room_combat_metrics(room: dict[str, Any]) -> dict[str, Any]:
    """Return combat-only enemy map and sprite counts, excluding non-combat props/NPCs."""
    raw_ec = room.get("sprites", {}).get("enemy_type_counts") or {}
    combat_ec: dict[str, int] = {}
    non_combat_n = 0
    for eid, cnt in raw_ec.items():
        norm = f"0x{int(eid, 16):02X}"
        c = int(cnt)
        if norm in NON_COMBAT_ENEMY_IDS:
            non_combat_n += c
        else:
            combat_ec[norm] = combat_ec.get(norm, 0) + c
    combat_enemies = max(0, int(room.get("enemy_count", 0)) - non_combat_n)
    combat_sprites = max(0, int(room.get("sprites", {}).get("total", 0)) - non_combat_n)
    return {
        "combat_ec": combat_ec,
        "non_combat_count": non_combat_n,
        "combat_enemies": combat_enemies,
        "combat_sprites": combat_sprites,
    }


def compute_jaccard_matrix(dungeon_enemy_sets: dict[str, set[str]]) -> tuple[dict[str, dict[str, float]], list[dict[str, Any]], float]:
    """Compute pairwise Jaccard overlap across dungeon enemy ID sets."""
    ids = list(dungeon_enemy_sets)
    matrix: dict[str, dict[str, float]] = {did: {} for did in ids}
    pairs: list[dict[str, Any]] = []
    pair_vals: list[float] = []

    for i, a in enumerate(ids):
        sa = dungeon_enemy_sets[a]
        for j, b in enumerate(ids):
            sb = dungeon_enemy_sets[b]
            if i == j:
                matrix[a][b] = 1.0 if sa or sb else 0.0
                continue
            union = sa | sb
            inter = sa & sb
            jac = round(len(inter) / len(union), 3) if union else 0.0
            matrix[a][b] = jac
            if i < j:
                pair_vals.append(jac)
                pairs.append({
                    "dungeon_a": a,
                    "dungeon_b": b,
                    "jaccard": jac,
                    "shared_count": len(inter),
                    "shared_ids": sorted(inter),
                })

    pairs.sort(key=lambda x: (-x["jaccard"], -x["shared_count"], x["dungeon_a"], x["dungeon_b"]))
    mean_jac = round(sum(pair_vals) / len(pair_vals), 3) if pair_vals else 0.0
    return matrix, pairs, mean_jac


def _summarize_room_group(rooms: list[dict[str, Any]]) -> dict[str, Any]:
    n = max(1, len(rooms))
    e_totals: Counter[str] = Counter()
    combat_en_sum = 0
    for r in rooms:
        cm = _room_combat_metrics(r)
        combat_en_sum += cm["combat_enemies"]
        for eid, cnt in cm["combat_ec"].items():
            e_totals[eid] += cnt
    total_e = sum(e_totals.values())
    top3 = e_totals.most_common(3)
    top3_share = round(sum(c for _, c in top3) / max(1, total_e), 3)
    sp_ge10 = sum(1 for r in rooms if int(r.get("sprites", {}).get("total", 0)) >= 10)
    sp_ge13 = sum(1 for r in rooms if int(r.get("sprites", {}).get("total", 0)) >= 13)
    return {
        "room_count": len(rooms),
        "avg_sprites_per_room": round(sum(int(r.get("sprites", {}).get("total", 0)) for r in rooms) / n, 2),
        "avg_enemies_per_room": round(combat_en_sum / n, 2),
        "avg_hazards_per_room": round(sum(int(r.get("hazard_sprite_count", 0)) for r in rooms) / n, 2),
        "rooms_ge_10_sprites": sp_ge10,
        "pct_ge_10_sprites": round(sp_ge10 / n, 3),
        "rooms_ge_13_sprites": sp_ge13,
        "distinct_enemy_ids": len(e_totals),
        "total_enemy_placements": total_e,
        "top3_concentration": top3_share,
        "top_enemies": [{"id": k, "count": v} for k, v in e_totals.most_common(12)],
    }


def analyze_enemy_roster(
    oracle_report: dict[str, Any],
    corpus: dict[str, Any],
    custom_enemies: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Audit Oracle dungeon enemy rosters against vanilla ALTTP baselines & budgets."""
    oracle_dungeons = oracle_report.get("dungeons", [])
    oracle_rooms = [r for d in oracle_dungeons for r in d.get("rooms", [])]
    vanilla_rooms = [r for r in corpus.get("rooms", []) if r.get("tier") != "non_dungeon"]

    oracle_overview = _summarize_room_group(oracle_rooms)
    vanilla_overview = _summarize_room_group(vanilla_rooms)

    # Vanilla per-dungeon Jaccard benchmark
    van_by_did: dict[str, set[str]] = defaultdict(set)
    van_counts: Counter[str] = Counter()
    van_dungeon_spread: dict[str, set[str]] = defaultdict(set)
    for r in vanilla_rooms:
        did = str(r["dungeon_id"])
        for eid, cnt in _room_combat_metrics(r)["combat_ec"].items():
            van_by_did[did].add(eid)
            van_counts[eid] += cnt
            van_dungeon_spread[eid].add(did)
    _, _, van_mean_jaccard = compute_jaccard_matrix(dict(sorted(van_by_did.items())))

    # Oracle per-dungeon roster stats & spread
    oos_enemy_sets: dict[str, set[str]] = {}
    oos_counts: Counter[str] = Counter()
    oos_dungeon_spread: dict[str, set[str]] = defaultdict(set)
    per_dungeon: list[dict[str, Any]] = []
    debloat_hitlist: list[dict[str, Any]] = []

    for d in oracle_dungeons:
        did = str(d["dungeon_id"])
        tier = str(d["tier"])
        budget = TIER_DENSITY_BUDGETS.get(tier, TIER_DENSITY_BUDGETS["mid"])
        d_rooms = d.get("rooms", [])
        ec: Counter[str] = Counter()
        combat_en_total = 0
        for r in d_rooms:
            cm = _room_combat_metrics(r)
            combat_en_total += cm["combat_enemies"]
            for eid, cnt in cm["combat_ec"].items():
                ec[eid] += cnt
                oos_counts[eid] += cnt
                oos_dungeon_spread[eid].add(did)

        eset = set(ec)
        oos_enemy_sets[did] = eset
        avg_sp = round(sum(int(r["sprites"]["total"]) for r in d_rooms) / max(1, len(d_rooms)), 2)
        avg_en = round(combat_en_total / max(1, len(d_rooms)), 2)
        over_budget_rooms: list[str] = []

        for r in d_rooms:
            if r.get("role") == "boss":
                continue  # Multi-part boss swarms (e.g. Arrghus 0x8D puffs) are required mechanics.
            cm = _room_combat_metrics(r)
            sp_n = cm["combat_sprites"]
            en_n = cm["combat_enemies"]
            max_sp = int(budget["max_room_sprites"])
            max_en = int(budget["max_room_enemies"])
            if sp_n > max_sp or en_n > max_en:
                over_budget_rooms.append(r["room_hex"])
                trim_sp = max(0, sp_n - max_sp)
                trim_en = max(0, en_n - max_en)
                debloat_hitlist.append({
                    "dungeon_id": did,
                    "tier": tier,
                    "room_hex": r["room_hex"],
                    "room_name": r["room_name"],
                    "role": r["role"],
                    "sprites_total": sp_n,
                    "raw_sprites_total": int(r["sprites"]["total"]),
                    "budget_max_sprites": max_sp,
                    "enemy_count": en_n,
                    "budget_max_enemies": max_en,
                    "suggested_trim": max(trim_sp, trim_en),
                    "top_room_enemies": sorted(
                        (
                            (
                                eid,
                                resolve_enemy_label(eid, custom_enemies),
                                v,
                            )
                            for eid, v in cm["combat_ec"].items()
                        ),
                        key=lambda x: -x[2],
                    )[:3],
                })

        custom_used = sorted(
            f"{eid} {custom_enemies[eid]['primary_name']} ({ec[eid]}x)"
            for eid in ec
            if eid in custom_enemies
        )
        theme_info = SUGGESTED_SIGNATURE_THEMES.get(did, {})
        per_dungeon.append({
            "dungeon_id": did,
            "name": d["name"],
            "tier": tier,
            "room_count": len(d_rooms),
            "avg_sprites": avg_sp,
            "avg_enemies": avg_en,
            "budget_max_avg_enemies": float(budget["max_avg_enemies"]),
            "over_avg_enemy_budget": avg_en > float(budget["max_avg_enemies"]),
            "distinct_enemies": len(eset),
            "over_budget_rooms": over_budget_rooms,
            "top_enemies": [
                {"id": k, "name": resolve_enemy_label(k, custom_enemies), "count": v}
                for k, v in ec.most_common(4)
            ],
            "custom_enemies_present": custom_used,
            "signature_recommendation": theme_info,
        })

    jaccard_matrix, jaccard_pairs, oos_mean_jaccard = compute_jaccard_matrix(oos_enemy_sets)

    # Over-repeated enemies game-wide
    total_oos_e = max(1, sum(oos_counts.values()))
    total_van_e = max(1, sum(van_counts.values()))
    over_repeated: list[dict[str, Any]] = []
    for eid, cnt in oos_counts.most_common():
        if eid == "0xEF":
            continue
        spread = len(oos_dungeon_spread[eid])
        share = round(cnt / total_oos_e, 3)
        if spread >= 5 or share >= 0.06:
            over_repeated.append({
                "id": eid,
                "name": resolve_enemy_label(eid, custom_enemies),
                "oracle_count": cnt,
                "oracle_share": share,
                "oracle_dungeons": spread,
                "oracle_dungeon_ids": sorted(oos_dungeon_spread[eid]),
                "vanilla_count": int(van_counts.get(eid, 0)),
                "vanilla_share": round(van_counts.get(eid, 0) / total_van_e, 3),
                "vanilla_dungeons": len(van_dungeon_spread.get(eid, set())),
            })

    # Custom enemy utilization audit across the 11 dungeons
    custom_utilization: list[dict[str, Any]] = []
    for eid, meta in sorted(custom_enemies.items()):
        cnt = int(oos_counts.get(eid, 0))
        dids = sorted(oos_dungeon_spread.get(eid, set()))
        custom_utilization.append({
            "id": eid,
            "primary_name": meta["primary_name"],
            "oracle_count": cnt,
            "oracle_dungeons": dids,
            "status": "active" if cnt > 0 else "unused_or_overworld_only",
        })

    debloat_hitlist.sort(key=lambda x: (-x["suggested_trim"], -x["sprites_total"], x["dungeon_id"], x["room_hex"]))

    return {
        "schema_version": 1,
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "oracle_overview": {**oracle_overview, "mean_pairwise_jaccard": oos_mean_jaccard},
        "vanilla_overview": {**vanilla_overview, "mean_pairwise_jaccard": van_mean_jaccard},
        "over_repeated_enemies": over_repeated,
        "jaccard_matrix": jaccard_matrix,
        "high_overlap_pairs": [p for p in jaccard_pairs if p["jaccard"] >= 0.30][:12],
        "per_dungeon": per_dungeon,
        "custom_enemy_utilization": custom_utilization,
        "debloat_hitlist": debloat_hitlist,
    }


def render_roster_markdown(audit: dict[str, Any]) -> str:
    """Render concise Markdown report for enemy roster, density, and swap recommendations."""
    oo = audit["oracle_overview"]
    vo = audit["vanilla_overview"]
    lines: list[str] = []
    lines.append("# Oracle of Secrets — Dungeon Enemy Roster & De-Bloat Audit\n")
    lines.append(f"- Generated: `{audit['generated_utc']}`\n")

    lines.append("## 1. Oracle vs. Vanilla ALTTP Density & Homogeneity\n")
    lines.append(
        f"| Metric | Vanilla ALTTP (`{vo['room_count']}` rooms / `13` dungeons) | "
        f"Oracle (`{oo['room_count']}` rooms / `{len(audit['per_dungeon'])}` dungeons) | Delta |"
    )
    lines.append("|---|---:|---:|---:|")
    lines.append(f"| Avg Static Sprites / Room | {vo['avg_sprites_per_room']:.2f} | {oo['avg_sprites_per_room']:.2f} | {oo['avg_sprites_per_room'] - vo['avg_sprites_per_room']:+.2f} |")
    lines.append(f"| Avg Enemies / Room | {vo['avg_enemies_per_room']:.2f} | {oo['avg_enemies_per_room']:.2f} | {oo['avg_enemies_per_room'] - vo['avg_enemies_per_room']:+.2f} |")
    lines.append(f"| Rooms `>= 10` Sprites | {vo['rooms_ge_10_sprites']} ({vo['pct_ge_10_sprites']*100:.0f}%) | {oo['rooms_ge_10_sprites']} ({oo['pct_ge_10_sprites']*100:.0f}%) | {oo['rooms_ge_10_sprites'] - vo['rooms_ge_10_sprites']:+d} |")
    lines.append(f"| Rooms `>= 13` Sprites | {vo['rooms_ge_13_sprites']} | {oo['rooms_ge_13_sprites']} | {oo['rooms_ge_13_sprites'] - vo['rooms_ge_13_sprites']:+d} |")
    lines.append(f"| Distinct Enemy IDs Game-Wide | {vo['distinct_enemy_ids']} | {oo['distinct_enemy_ids']} | {oo['distinct_enemy_ids'] - vo['distinct_enemy_ids']:+d} |")
    lines.append(f"| Top-3 Enemy Concentration | {vo['top3_concentration']*100:.1f}% | {oo['top3_concentration']*100:.1f}% | {(oo['top3_concentration'] - vo['top3_concentration'])*100:+.1f}% |")
    lines.append(f"| Mean Pairwise Dungeon Jaccard Overlap | {vo['mean_pairwise_jaccard']:.3f} | {oo['mean_pairwise_jaccard']:.3f} | {oo['mean_pairwise_jaccard'] - vo['mean_pairwise_jaccard']:+.3f} |\n")

    lines.append("## 2. Over-Repeated Enemies Across Oracle Dungeons\n")
    lines.append("| Enemy | Oracle Count (Share) | Oracle Dungeons | Vanilla Count (Share) | Vanilla Dungeons |")
    lines.append("|---|---:|---:|---:|---:|")
    for e in audit["over_repeated_enemies"]:
        lines.append(
            f"| `{e['id']}` {e['name']} | {e['oracle_count']} ({e['oracle_share']*100:.1f}%) | "
            f"{e['oracle_dungeons']}/11 ({', '.join(e['oracle_dungeon_ids'])}) | "
            f"{e['vanilla_count']} ({e['vanilla_share']*100:.1f}%) | {e['vanilla_dungeons']}/13 |"
        )

    lines.append("\n## 3. Highest Pairwise Dungeon Roster Overlap (`Jaccard >= 0.30`)\n")
    lines.append("| Pair | Jaccard | Shared Types | Shared Enemy IDs |")
    lines.append("|---|---:|---:|---|")
    for p in audit["high_overlap_pairs"]:
        lines.append(f"| `{p['dungeon_a']}` ↔ `{p['dungeon_b']}` | {p['jaccard']:.3f} | {p['shared_count']} | `{', '.join(p['shared_ids'])}` |")

    lines.append("\n## 4. Per-Dungeon Density Budgets & Signature Roster Targets\n")
    lines.append("| ID | Dungeon | Tier | Avg Sp | Avg En (Max) | Unique | Rooms Over Budget | Top Existing | Recommended Signature Roster |")
    lines.append("|---|---|---|---:|---:|---:|---:|---|---|")
    for d in audit["per_dungeon"]:
        top_str = ", ".join(f"{x['id']}({x['count']})" for x in d["top_enemies"][:3])
        sig = ", ".join(d["signature_recommendation"].get("signature_candidates", []))
        flag = " **OVER**" if d["over_avg_enemy_budget"] else ""
        lines.append(
            f"| `{d['dungeon_id']}` | {d['name']} | `{d['tier']}` | {d['avg_sprites']:.1f} | "
            f"{d['avg_enemies']:.1f} ({d['budget_max_avg_enemies']:.1f}){flag} | {d['distinct_enemies']} | "
            f"{len(d['over_budget_rooms'])} | {top_str} | {sig} |"
        )

    lines.append("\n## 5. Custom Oracle Enemy Utilization (`Data/sprite_catalog.json`)\n")
    lines.append("| Sprite | Primary Name | Dungeon Placements | Dungeons Present | Status |")
    lines.append("|---|---|---:|---|---|")
    for c in audit["custom_enemy_utilization"]:
        lines.append(
            f"| `{c['id']}` | `{c['primary_name']}` | {c['oracle_count']} | "
            f"{', '.join(c['oracle_dungeons']) or '-'} | `{c['status']}` |"
        )

    lines.append("\n## 6. Top Room De-Bloat Hitlist (`sprites > budget` or `enemies > budget`)\n")
    lines.append("| Dungeon | Room | Role | Sprites (Cap) | Enemies (Cap) | Trim | Dominant Enemies |")
    lines.append("|---|---|---|---:|---:|---:|---|")
    for h in audit["debloat_hitlist"][:25]:
        dom = ", ".join(f"{eid} {lbl} ({cnt})" for eid, lbl, cnt in h["top_room_enemies"])
        lines.append(
            f"| `{h['dungeon_id']}` | `{h['room_hex']}` {h['room_name']} | `{h['role']}` | "
            f"{h['sprites_total']} ({h['budget_max_sprites']}) | {h['enemy_count']} ({h['budget_max_enemies']}) | "
            f"-{h['suggested_trim']} | {dom} |"
        )

    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit Oracle enemy density, repetition, and dungeon overlap.")
    parser.add_argument("--benchmark-json", type=Path, default=None, help="Precomputed dungeon_design_scorer.py JSON report")
    parser.add_argument("--rom", type=Path, default=None, help="Structure ROM (required if --benchmark-json omitted)")
    parser.add_argument("--compiled-rom", type=Path, default=None, help="Optional compiled ROM")
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS, help="Vanilla ALTTP corpus JSON")
    parser.add_argument("--dungeons-json", type=Path, default=DEFAULT_DUNGEONS_JSON, help="Oracle dungeons.json")
    parser.add_argument("--sprite-catalog", type=Path, default=DEFAULT_SPRITE_CATALOG, help="Oracle sprite_catalog.json")
    parser.add_argument("--out-json", type=Path, default=None, help="Write roster audit JSON")
    parser.add_argument("--out-md", type=Path, default=None, help="Write roster audit Markdown")
    parser.add_argument("--z3ed", default=corpus_mod.DEFAULT_Z3ED)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args(argv)

    if args.benchmark_json is not None:
        oracle_report = json.loads(args.benchmark_json.read_text(encoding="utf-8"))
    elif args.rom is not None:
        oracle_report = scorer_mod.run_scoring(
            rom_path=args.rom,
            compiled_rom_path=args.compiled_rom,
            corpus_path=args.corpus,
            dungeons_json=args.dungeons_json,
            z3ed=args.z3ed,
            workers=args.workers,
        )
    else:
        print("ERROR: supply either --benchmark-json or --rom", file=sys.stderr)
        return 2

    corpus = json.loads(args.corpus.read_text(encoding="utf-8"))
    custom_enemies = load_custom_enemy_catalog(args.sprite_catalog)
    audit = analyze_enemy_roster(oracle_report, corpus, custom_enemies)
    md = render_roster_markdown(audit)

    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    if args.out_md:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(md, encoding="utf-8")
    if not args.out_md:
        print(md)
    else:
        oo = audit["oracle_overview"]
        print(
            f"Roster audit: avg_en={oo['avg_enemies_per_room']:.2f} "
            f"jaccard={oo['mean_pairwise_jaccard']:.3f} "
            f"over_repeated={len(audit['over_repeated_enemies'])} "
            f"debloat_rooms={len(audit['debloat_hitlist'])}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
