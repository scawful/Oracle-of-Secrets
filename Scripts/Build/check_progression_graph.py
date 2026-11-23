#!/usr/bin/env python3
"""Validate Oracle of Secrets progression state graph against ASM, data, and ROM."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_BUILD_DIR = Path(__file__).resolve().parent
if str(_BUILD_DIR) not in sys.path:
    sys.path.insert(0, str(_BUILD_DIR))

from check_intro_containment import parse_intro_permissions  # type: ignore
from check_overworld_seams import OverworldContext  # type: ignore
from scene_intent_common import load_rom_bytes  # type: ignore


DEFAULT_GRAPH_REL = "Data/graphs/progression_graph.json"

_DEFINE_RE = re.compile(r"^\s*!([A-Za-z0-9_]+)\s*=\s*\$([0-9A-Fa-f]+)\b")
_EQU_RE = re.compile(r"^\s*([A-Za-z0-9_]+)\s*=\s*\$([0-9A-Fa-f]+)\b")

DUNGEON_ALIASES = {
    "d1": "D1_mushroom_grotto",
    "mushroom_grotto": "D1_mushroom_grotto",
    "d2": "D2_tail_palace",
    "tail_palace": "D2_tail_palace",
    "d3": "D3_kalyxo_castle",
    "kalyxo_castle": "D3_kalyxo_castle",
    "d4": "D4_zora_temple",
    "zora_temple": "D4_zora_temple",
    "d5": "D5_glacia_estate",
    "glacia_estate": "D5_glacia_estate",
    "d6": "D6_goron_mines",
    "goron_mines": "D6_goron_mines",
    "d7": "D7_dragon_ship",
    "dragon_ship": "D7_dragon_ship",
    "d8": "D8_sky_sanctum",
    "sky_sanctum": "D8_sky_sanctum",
    "fortress": "D8_fortress_of_secrets",
    "fortress_of_secrets": "D8_fortress_of_secrets",
}


def parse_hex(val: Any) -> int:
    if isinstance(val, int):
        return val
    s = str(val).strip()
    if s.startswith("$"):
        return int(s[1:], 16)
    return int(s, 16) if s.lower().startswith("0x") else int(s)


def parse_sram_symbols(root: Path) -> tuple[dict[str, int], dict[str, int]]:
    sram_path = root / "Core/sram.asm"
    defines: dict[str, int] = {}
    symbols: dict[str, int] = {}
    for line in sram_path.read_text(encoding="utf-8", errors="replace").splitlines():
        m_def = _DEFINE_RE.match(line)
        if m_def:
            defines[m_def.group(1)] = int(m_def.group(2), 16)
            continue
        m_eq = _EQU_RE.match(line)
        if m_eq:
            symbols[m_eq.group(1)] = int(m_eq.group(2), 16)
    return defines, symbols


def parse_intro_raw_bytes(root: Path) -> list[int]:
    """Return exact 64 permission bytes of .IntroPermissions via check_intro_containment."""
    return list(parse_intro_permissions(root))


def normalize_dungeon_key(name: str, timeline: dict[str, Any]) -> str | None:
    if name in timeline:
        return name
    low = name.strip().lower().replace("-", "_").replace(" ", "_")
    if low in DUNGEON_ALIASES and DUNGEON_ALIASES[low] in timeline:
        return DUNGEON_ALIASES[low]
    for k in timeline:
        if k.lower() == low or k.lower().startswith(low + "_"):
            return k
    return None


def query_dungeon_item(graph: dict[str, Any], dungeon: str, item: str) -> dict[str, Any]:
    timeline = graph.get("dungeon_item_timeline", {})
    canonical_dungeon = normalize_dungeon_key(dungeon, timeline)
    if canonical_dungeon is None:
        return {
            "found": False,
            "error": f"Unknown dungeon {dungeon!r}",
            "known_dungeons": sorted(timeline.keys()),
        }
    entry = timeline[canonical_dungeon]
    item_norm = item.strip().lower().replace(" ", "_")
    avail = [x.lower() for x in entry.get("available_items", [])]
    not_owned = [x.lower() for x in entry.get("not_yet_owned", [])]
    acquired = [x.lower() for x in entry.get("acquired_inside", [])]

    if item_norm in avail:
        status = "available"
    elif item_norm in not_owned:
        status = "not_yet_owned"
    else:
        status = "unspecified"

    return {
        "found": True,
        "dungeon": canonical_dungeon,
        "item": item_norm,
        "status": status,
        "available_on_entry": item_norm in avail,
        "not_yet_owned_on_entry": item_norm in not_owned,
        "acquired_inside": item_norm in acquired,
        "entry": entry,
    }


def validate_progression_graph(
    root: Path,
    graph_path: Path,
    rom_path: Path | None = None,
) -> dict[str, Any]:
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    reg = json.loads((root / "Data/location_registry.json").read_text(encoding="utf-8"))
    dmeta = json.loads((root / "Data/dungeon_metadata.json").read_text(encoding="utf-8"))

    defines, sram_syms = parse_sram_symbols(root)
    intro_perm_vec = list(parse_intro_permissions(root))
    intro_raw_bytes = parse_intro_raw_bytes(root)
    intro_allowed_actual = [m for m, val in enumerate(intro_perm_vec) if val != 0]

    findings: list[dict[str, Any]] = []
    checks: dict[str, Any] = {}

    def add_finding(severity: str, code: str, message: str, detail: dict[str, Any] | None = None) -> None:
        item: dict[str, Any] = {"severity": severity, "code": code, "message": message}
        if detail:
            item["detail"] = detail
        findings.append(item)

    # 1. Verify phase0_invariants vs edge_guard.asm .IntroPermissions
    p0 = graph.get("phase0_invariants", {})
    expected_maps = [parse_hex(m) for m in p0.get("allowed_intro_maps", [])]
    checks["phase0_allowed_maps_actual"] = [f"0x{m:02X}" for m in intro_allowed_actual]
    checks["phase0_allowed_maps_expected"] = [f"0x{m:02X}" for m in expected_maps]
    if sorted(intro_allowed_actual) != sorted(expected_maps):
        add_finding(
            "error",
            "PHASE0_MAP_MISMATCH",
            "phase0_invariants.allowed_intro_maps does not match edge_guard.asm .IntroPermissions",
            {"actual": checks["phase0_allowed_maps_actual"], "expected": checks["phase0_allowed_maps_expected"]},
        )

    if len(intro_raw_bytes) == 64:
        # Check north cave / Wayward north edge lock (0x23/0x24 must have bit 0x08 U clear)
        for m_id in (0x23, 0x24):
            if intro_raw_bytes[m_id] & 0x08:
                add_finding("error", "NORTH_EDGE_NOT_LOCKED", f"IntroPermissions map 0x{m_id:02X} allows north exit")
        # Check east Loom Beach edge lock (0x34/0x3C must have bit 0x01 R clear)
        for m_id in (0x34, 0x3C):
            if intro_raw_bytes[m_id] & 0x01:
                add_finding("error", "EAST_BEACH_NOT_LOCKED", f"IntroPermissions map 0x{m_id:02X} allows east exit")
        checks["intro_edge_bits"] = {
            f"0x{m:02X}": f"0x{intro_raw_bytes[m]:02X}" for m in intro_allowed_actual if m < len(intro_raw_bytes)
        }
    else:
        add_finding("error", "INTRO_TABLE_LEN", f".IntroPermissions parsed {len(intro_raw_bytes)} entries, expected 64")

    # 2. Verify crystal symbols and SRAM flags against Core/sram.asm
    timeline = graph.get("dungeon_item_timeline", {})
    reg_dungeons = reg.get("dungeons", {})
    matched_dungeons = 0
    sram_mismatches = 0
    for dkey, entry in timeline.items():
        csym = entry.get("crystal_symbol")
        cbit = entry.get("crystal_bit")
        if csym:
            sname = csym.lstrip("!")
            if sname not in defines:
                add_finding("error", "UNKNOWN_SRAM_DEFINE", f"{dkey} crystal_symbol {csym} not in Core/sram.asm")
                sram_mismatches += 1
            elif cbit is not None and parse_hex(cbit) != defines[sname]:
                add_finding(
                    "error",
                    "CRYSTAL_BIT_MISMATCH",
                    f"{dkey} {csym} bit mismatch: graph={cbit} vs sram=0x{defines[sname]:02X}",
                    {"sram_hex": f"0x{defines[sname]:02X}"},
                )
                sram_mismatches += 1

        # Cross-reference location_registry.json & dungeon_metadata.json
        if dkey in reg_dungeons:
            matched_dungeons += 1
            rentry = reg_dungeons[dkey]
            er_graph = entry.get("entrance_room")
            er_reg = rentry.get("entrance_room")
            if er_graph and er_reg and parse_hex(er_graph) != parse_hex(er_reg):
                add_finding(
                    "error",
                    "ENTRANCE_ROOM_MISMATCH",
                    f"{dkey} entrance_room {er_graph} != location_registry {er_reg}",
                )
        elif dkey != "D8_sky_sanctum":
            add_finding("warning", "MISSING_IN_LOCATION_REGISTRY", f"{dkey} not found in location_registry.json")

        if dkey in dmeta:
            dm_er = dmeta[dkey].get("entrance_room")
            er_graph = entry.get("entrance_room")
            if dm_er and er_graph and parse_hex(dm_er) != parse_hex(er_graph):
                add_finding(
                    "error",
                    "DMETA_ENTRANCE_MISMATCH",
                    f"{dkey} entrance_room {er_graph} != dungeon_metadata {dm_er}",
                )

    # Check explicit D4 hookshot rule
    d4_q = query_dungeon_item(graph, "D4_zora_temple", "hookshot")
    if d4_q.get("status") != "not_yet_owned":
        add_finding("error", "D4_HOOKSHOT_TIMELINE", "D4_zora_temple must list hookshot under not_yet_owned")

    # 3. Verify ASM gating invariants across source modules
    asm_checks = {
        "kalyxo_boat_gate": ("Overworld/kalyxo_boat.asm", r"Boat_TravelBlocked\s*:"),
        "deku_scrub_d2_gate": ("Sprites/NPCs/deku_scrub.asm", r"Crystal_D2_TailPalace"),
        "part00_checkpoint": ("Core/part00.asm", r"!Part00_RouteRoomA\s*=\s*\$FE"),
        "part00_revive_gate": ("Core/part00.asm", r"Part00_ReviveGate\s*:"),
        "part00_impa_greeting": ("Core/part00.asm", r"Part00_ImpaGreeting\s*:"),
        "impa_beach_spawn": ("Sprites/NPCs/impa.asm", r"Zelda_BecomeFollower"),
        "castle_door_gamestate4": ("Overworld/entrances.asm", r"CMP\.w #\$0004"),
        "lupo_pad_volcano_gate": ("Overworld/lupo_pad_gate.asm", r"CMP\.b #\$07\s*:\s*BEQ\s*\.refuse"),
        "world_map_d5_d6_d4": ("Overworld/world_map.asm", r"!MapTimeline_D5\s*=\s*!Crystal_D5_GlaciaEstate"),
    }
    asm_verified = {}
    for cname, (rel, pat) in asm_checks.items():
        fpath = root / rel
        if not fpath.is_file():
            add_finding("error", "MISSING_ASM_SOURCE", f"Missing source file {rel} for {cname}")
            asm_verified[cname] = False
            continue
        text = fpath.read_text(encoding="utf-8", errors="replace")
        ok = bool(re.search(pat, text, re.MULTILINE))
        asm_verified[cname] = ok
        if not ok:
            add_finding("error", "ASM_INVARIANT_MISSING", f"Pattern {pat!r} not found in {rel} ({cname})")

    # Verify named stages cover required landmarks
    required_stages = {"Part0_Intro", "Post_Kydrog", "Post_D1", "Post_D2", "Post_D3", "Post_D4", "Post_D5", "Post_D6", "Post_D7", "Post_D7_Rescue", "Post_D8"}
    stage_ids = {s.get("id") for s in graph.get("stages", [])}
    missing_stages = sorted(required_stages - stage_ids)
    if missing_stages:
        add_finding("error", "MISSING_STAGES", f"Missing required progression stages: {missing_stages}")

    # Verify linked_region_pairs includes volcanic_abyss <-> mount_snowpeak <-> D5_glacia_estate
    pairs = graph.get("linked_region_pairs", [])
    pair_ids = {p.get("id") for p in pairs}
    if "volcanic_abyss_snowpeak_glacia" not in pair_ids:
        add_finding("error", "MISSING_LINKED_REGION_PAIR", "Missing volcanic_abyss_snowpeak_glacia in linked_region_pairs")

    # 4. Optional live ROM validation
    rom_checks: dict[str, Any] = {}
    if rom_path is not None:
        rom = load_rom_bytes(rom_path)
        ctx = OverworldContext(rom, root)
        ents = ctx.read_entrances()
        exits = ctx.read_exits()

        # Verify entrance 0x34 -> room 0xDB on map 0x06 (D5_glacia_estate)
        d5_ents = [e for e in ents if e["map_id"] == 0x06 and e["room_id"] == 0xDB]
        if not d5_ents:
            add_finding("error", "ROM_D5_ENTRANCE_MISSING", "No ROM entrance found on map 0x06 -> room 0xDB (Glacia Estate)")

        # Verify map 0x17 Ancient Shrine has 0x4B warp pad linking to 0x57 Volcanic Abyss
        grid_17 = ctx.screen_grid(0x17)
        warp_17 = sum(
            1
            for row in grid_17
            for tid in row
            if 0x4B in ctx.tile16_quadrant_types(0x17, tid)
        )
        if warp_17 == 0:
            add_finding("warning", "ROM_WARP_17_MISSING", "No TileType 0x4B warp tile found on map 0x17")

        # Verify Part 00 route room 0xFE entrance exists on map 0x23
        p0_ents = [e for e in ents if e["map_id"] == 0x23 and e["room_id"] == 0xFE]
        if not p0_ents:
            add_finding("error", "ROM_PART0_HOLE_MISSING", "No ROM entrance on map 0x23 -> room 0xFE (Part0 route room A)")

        rom_checks = {
            "d5_glacia_map06_roomDB_entrances": len(d5_ents),
            "ancient_shrine_17_warp_0x4B_cells": warp_17,
            "wayward_23_roomFE_entrances": len(p0_ents),
            "entrance_count": len(ents),
            "exit_count": len(exits),
        }

    errors = [f for f in findings if f["severity"] == "error"]
    warnings = [f for f in findings if f["severity"] == "warning"]
    return {
        "schema_version": 1,
        "graph_path": str(graph_path),
        "rom_path": str(rom_path) if rom_path else None,
        "ok": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "summary": {
            "stage_count": len(graph.get("stages", [])),
            "dungeon_timeline_count": len(timeline),
            "matched_location_registry_dungeons": matched_dungeons,
            "linked_region_pair_count": len(pairs),
            "sram_crystal_defines": {
                k: f"0x{defines[k]:02X}"
                for k in sorted(defines)
                if k.startswith("Crystal_") or k.startswith("Pendant_") or k.startswith("Story")
            },
        },
        "checks": checks,
        "asm_verified": asm_verified,
        "rom_checks": rom_checks,
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2], help="Repo root path")
    parser.add_argument("--graph", type=Path, default=None, help="Path to progression_graph.json")
    parser.add_argument("--rom", type=Path, default=None, help="Optional ROM path for live entrance/warp checks")
    parser.add_argument(
        "--check-dungeon-item",
        nargs=2,
        metavar=("DUNGEON", "ITEM"),
        default=None,
        help="Query whether ITEM is available, not_yet_owned, or acquired_inside for DUNGEON",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    parser.add_argument("--strict", action="store_true", help="Fail on warnings as well as errors")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    graph_path = (args.graph or (root / DEFAULT_GRAPH_REL)).resolve()

    if args.check_dungeon_item:
        graph = json.loads(graph_path.read_text(encoding="utf-8"))
        q = query_dungeon_item(graph, args.check_dungeon_item[0], args.check_dungeon_item[1])
        if args.json:
            print(json.dumps(q, indent=2))
        else:
            if not q["found"]:
                print(f"ERROR: {q['error']}")
            else:
                print(
                    f"{q['dungeon']} | item={q['item']} | status={q['status']} "
                    f"(on_entry={q['available_on_entry']}, acquired_inside={q['acquired_inside']})"
                )
        return 0 if q.get("found") else 1

    report = validate_progression_graph(root, graph_path, args.rom)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Progression Graph: ok={report['ok']} errors={report['error_count']} "
            f"warnings={report['warning_count']} stages={report['summary']['stage_count']}"
        )
        for f in report["findings"]:
            print(f"  [{f['severity'].upper()}] {f['code']}: {f['message']}")

    if report["error_count"] > 0:
        return 1
    if args.strict and report["warning_count"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
