#!/usr/bin/env python3
"""Static difficulty profile: Oracle of Secrets stops vs vanilla ALTTP dungeons.

Phase 1 of the AI playtester (AFS handoffs/ai_playtester_design_2026-11-24/DESIGN.md).
Read-only. Runs z3ed on both ROMs (or reads cached JSON), computes per-dungeon
static metrics, then maps each Oracle stop onto the vanilla difficulty scale.

The vanilla scale is the 1-10 estimate table in AFS
handoffs/difficulty_scaling_2026-11-06/alttp_vs_pw_research.md section 3.
The Oracle targets are the decided curve (decisions.org "Difficulty target curve",
2026-11-06). Equivalent scores are a least-squares fit of vanilla score on each
metric; they are a static estimate, not a playtest.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

# owner id -> (name, research score 1-10). Sewers/Hyrule Castle left out (tutorial).
VANILLA_STOPS = {
    "ID04": ("Eastern Palace", 2),
    "ID06": ("Desert Palace", 3),
    "ID14": ("Tower of Hera", 3),
    "ID08": ("Agahnim's Tower", 3),
    "ID0C": ("Palace of Darkness", 4),
    "ID0A": ("Swamp Palace", 4),
    "ID10": ("Skull Woods", 5),
    "ID16": ("Thieves' Town", 5),
    "ID12": ("Ice Palace", 7),
    "ID0E": ("Misery Mire", 7),
    "ID18": ("Turtle Rock", 8),
    "ID1A": ("Ganon's Tower", 9),
}

# Oracle stop -> (a room the stop owns, decided target). The stop's group is the
# z3ed owner of that room. Entrance dungeon_id is not used: D3's entrance says
# 0x10 but its rooms group under ID02. D8 is located by its boss room 0x096.
ORACLE_STOPS = [
    ("D1 Mushroom Grotto", "room:0x04A", 2),
    ("D2 Tail Palace", "room:0x05F", 3),
    ("D3 Kalyxo Castle", "room:0x056", 4),
    ("S1 Shrine of Wisdom", "room:0x0CA", 3),
    ("D4 Zora Temple", "room:0x028", 5),
    ("D5 Glacia Estate", "room:0x0DB", 6),
    ("S2 Shrine of Power", "room:0x084", 5),
    ("D6 Goron Mines", "room:0x098", 7),
    ("D7 Dread Galleon", "room:0x0D6", 7),
    ("S3 Shrine of Courage", "room:0x053", 7),
    ("D8 Aether Spire", "room:0x096", 8),
    ("Fortress of Secrets", "room:0x00C", 9),
]

NON_ENEMY = re.compile(
    r"switch|target|smoke|transform|orb|npc|chest|sign|minecart|cart|block|statue|"
    r"keeper|maiden|zora(?!.*(enemy|warrior))|goron|follower|platform|fairy|heart|"
    r"rupee|key|bomb ?shop|merchant|villager|elder|princess|owl|kiki",
    re.I,
)

METRICS = [
    ("enemies", "enemy count"),
    ("hp_per_enemy", "mean HP per enemy (boss excluded)"),
    ("mean_class", "mean bump-damage class"),
    ("high_class_share", "share of enemies at class >= 5"),
    ("boss_hp", "max single-enemy HP (boss proxy)"),
    ("dark_rooms", "dark rooms"),
]


def run_z3ed(rom: Path, args: list[str], cache: Path) -> dict:
    if cache.is_file() and cache.stat().st_size > 2:
        return json.loads(cache.read_text())
    res = subprocess.run(
        ["z3ed", *args, f"--rom={rom}", "--format=json"],
        capture_output=True, text=True, timeout=1800,
    )
    out = res.stdout.strip()
    if not out or out == "{}":
        err = [l for l in res.stderr.splitlines() if "Error" in l][-3:]
        raise RuntimeError(f"z3ed {args[0]} failed on {rom.name}: {err}")
    cache.write_text(out)
    return json.loads(out)


def is_enemy(e: dict) -> bool:
    return e.get("hp", 0) > 0 and not NON_ENEMY.search(e.get("name", ""))


def owner_profiles(census: dict, keys: dict, dark: dict) -> dict[str, dict]:
    dark_rooms = {r["room"] for r in dark["Dungeon Find"]["rows"] if r.get("is_dark")}
    kb = {d["owner"]: d for d in keys["Dungeon Key Balance"]["dungeons"]}
    rooms_by_owner: dict[str, list[dict]] = {}
    for r in census["rooms"]:
        rooms_by_owner.setdefault(r["owner_id"], []).append(r)
    out = {}
    for owner in set(kb) | set(rooms_by_owner):
        enemies = []  # (hp, class) per placed enemy
        for r in rooms_by_owner.get(owner, []):
            for e in r["enemies"]:
                if is_enemy(e):
                    enemies += [(e["hp"], e["damage"])] * e["count"]
        all_rooms = set(kb.get(owner, {}).get("rooms", [])) | {
            r["room"] for r in rooms_by_owner.get(owner, [])
        }
        if not enemies:
            out[owner] = {"rooms": sorted(all_rooms), "enemies": 0}
            continue
        boss_hp = max(h for h, _ in enemies)
        rest = sorted(h for h, _ in enemies)[:-1] or [boss_hp]
        k = kb.get(owner, {})
        out[owner] = {
            "rooms": sorted(all_rooms),
            "room_count": len(all_rooms),
            "enemies": len(enemies),
            "hp_per_enemy": round(statistics.mean(rest), 2),
            "mean_class": round(statistics.mean(c for _, c in enemies), 2),
            "high_class_share": round(sum(c >= 5 for _, c in enemies) / len(enemies), 3),
            "boss_hp": boss_hp,
            "dark_rooms": len(all_rooms & dark_rooms),
            "small_keys": k.get("small_keys"),
            "small_key_doors": k.get("small_key_doors"),
            "key_status": k.get("status"),
        }
    return out


def fit(xs: list[float], ys: list[float]) -> tuple[float, float, float]:
    """Least squares y = a + b x; returns (a, b, r)."""
    mx, my = statistics.mean(xs), statistics.mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    if sxx == 0 or syy == 0:
        return my, 0.0, 0.0
    b = sxy / sxx
    return my - b * mx, b, sxy / (sxx * syy) ** 0.5


def load_rom(rom: Path, tag: str, cache_dir: Path) -> dict[str, dict]:
    census = run_z3ed(rom, ["dungeon-encounter-census", "--no-overworld"], cache_dir / f"{tag}_census.json")
    keys = run_z3ed(rom, ["dungeon-key-balance"], cache_dir / f"{tag}_keys.json")
    dark = run_z3ed(rom, ["dungeon-find", "--dark", "--kind=header"], cache_dir / f"{tag}_dark.json")
    return owner_profiles(census, keys, dark)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--vanilla", type=Path, required=True, help="Vanilla US ALTTP ROM")
    ap.add_argument("--oracle", type=Path, required=True, help="Patched Oracle ROM (e.g. a DevBuilds oos168x.sfc)")
    ap.add_argument("--cache-dir", type=Path, required=True, help="Where z3ed JSON is cached")
    ap.add_argument("--json-out", type=Path)
    ap.add_argument("--md-out", type=Path)
    args = ap.parse_args(argv)
    args.cache_dir.mkdir(parents=True, exist_ok=True)

    van = load_rom(args.vanilla, "van", args.cache_dir)
    oos = load_rom(args.oracle, "oos", args.cache_dir)

    vrows = [(o, n, s, van[o]) for o, (n, s) in VANILLA_STOPS.items() if van.get(o, {}).get("enemies")]
    fits = {}
    for key, _ in METRICS:
        a, b, r = fit([p[key] for *_, p in vrows], [s for _, _, s, _ in vrows])
        fits[key] = {"a": a, "b": b, "r": round(r, 3)}

    results = []
    for stop, ref, target in ORACLE_STOPS:
        owner = ref
        if ref.startswith("room:"):
            room = ref[5:]
            owner = next((o for o, p in oos.items() if room in p.get("rooms", []) and o != "INT"), None)
        p = oos.get(owner or "", {})
        row = {"stop": stop, "owner": owner, "target": target, "metrics": p}
        if p.get("enemies"):
            eq = {}
            for key, _ in METRICS:
                f = fits[key]
                if abs(f["r"]) >= 0.5:  # only metrics that track the vanilla scale
                    eq[key] = round(max(1.0, min(10.0, f["a"] + f["b"] * p[key])), 1)
            row["equivalent"] = eq
            row["static_score"] = round(statistics.median(eq.values()), 1) if eq else None
            row["delta"] = round(row["static_score"] - target, 1) if row["static_score"] else None
        results.append(row)

    report = {
        "vanilla_rom": str(args.vanilla),
        "oracle_rom": str(args.oracle),
        "fits": fits,
        "vanilla": [{"owner": o, "name": n, "score": s, "metrics": p} for o, n, s, p in vrows],
        "oracle": results,
    }
    if args.json_out:
        args.json_out.write_text(json.dumps(report, indent=2))

    lines = ["| Stop | Target | Static est. | Delta | Enemies | HP/enemy | Mean class | Class>=5 | Boss HP | Dark | Keys/doors |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        m = r["metrics"]
        if not m.get("enemies"):
            lines.append(f"| {r['stop']} | {r['target']} | no data ({r['owner']}) | | | | | | | | |")
            continue
        lines.append(
            f"| {r['stop']} | {r['target']} | {r.get('static_score')} | {r.get('delta'):+} | {m['enemies']} | "
            f"{m['hp_per_enemy']} | {m['mean_class']} | {m['high_class_share']:.0%} | {m['boss_hp']} | "
            f"{m['dark_rooms']} | {m['small_keys']}/{m['small_key_doors']} |"
        )
    lines += ["", "Vanilla reference:", "",
              "| Dungeon | Score | Enemies | HP/enemy | Mean class | Class>=5 | Boss HP | Dark | Keys/doors |",
              "|---|---|---|---|---|---|---|---|---|"]
    for o, n, s, m in vrows:
        lines.append(f"| {n} | {s} | {m['enemies']} | {m['hp_per_enemy']} | {m['mean_class']} | "
                     f"{m['high_class_share']:.0%} | {m['boss_hp']} | {m['dark_rooms']} | {m['small_keys']}/{m['small_key_doors']} |")
    lines += ["", "Metric fit vs vanilla score (r; |r| >= 0.5 used):", ""]
    lines += [f"- {label}: r = {fits[k]['r']}" for k, label in METRICS]
    md = "\n".join(lines)
    if args.md_out:
        args.md_out.write_text(md + "\n")
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
