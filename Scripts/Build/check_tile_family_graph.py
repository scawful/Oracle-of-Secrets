#!/usr/bin/env python3
"""Validate and query the Oracle of Secrets Tile16 family, provenance & join graph."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

_BUILD_DIR = Path(__file__).resolve().parent
_SCRIPTS_DIR = _BUILD_DIR.parent
for _p in (_BUILD_DIR, _SCRIPTS_DIR / "Tools", _SCRIPTS_DIR / "Overworld"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from check_overworld_seams import classify_tiletype  # type: ignore
from check_ow_grammar import GrammarContext  # type: ignore
from check_tile16_pins import decode_all_maps_usage, extract_overlay_stream_refs  # type: ignore
from scene_intent_common import (  # type: ignore
    PC_ZS_ANIM_GFX_ARR,
    PC_ZS_ANIM_GFX_EN,
    PC_ZS_TILE_GFX_ARR,
    PC_ZS_TILE_GFX_EN,
    load_rom_bytes,
    parse_hex_int,
)

DEFAULT_GRAPH_REL = "Data/graphs/tile_family_graph.json"
DEFAULT_KIT_PATH = Path(
    "/Users/scawful/.context/projects/oracle-of-secrets/scratchpad/handoffs/"
    "minish_cap_cliff_patterns_2026-11-22/kit/cliff-kit.json"
)
WORLD_RANGES = {
    "kalyxo": range(0x00, 0x40),
    "abyss_gbc": range(0x40, 0x80),
    "special_lyra": range(0x80, 0xC0),
}


def world_for_map(map_id: int) -> str:
    if map_id < 0x40:
        return "kalyxo"
    if map_id < 0x80:
        return "abyss_gbc"
    return "special_lyra"


def decode_tile16_entry(ctx: GrammarContext, map_id: int, tile_id: int, graph: dict[str, Any] | None = None) -> dict[str, Any]:
    """Decode one Tile16 on a given map into 4 Tile8 quadrants and TileTypes."""
    words = ctx.tile16_words(map_id, tile_id)
    tts = ctx.tile16_quadrant_types(map_id, tile_id)
    tt_classes = [classify_tiletype(t) for t in tts]

    quadrants = []
    for label, word, tt, tclass in zip(("TL", "TR", "BL", "BR"), words, tts, tt_classes):
        char_id = word & 0x03FF
        pal = (word >> 10) & 0x07
        prio = bool(word & 0x2000)
        hflip = bool(word & 0x4000)
        vflip = bool(word & 0x8000)
        quadrants.append(
            {
                "quadrant": label,
                "word": f"0x{word:04X}",
                "char": f"0x{char_id:03X}",
                "palette": pal,
                "priority": prio,
                "hflip": hflip,
                "vflip": vflip,
                "tiletype": f"0x{tt:02X}",
                "tiletype_class": tclass,
            }
        )

    all_walkable = all(t in (0x00, 0x20) for t in tts)
    tid_hex = f"0x{tile_id:04X}"
    tid_short = f"0x{tile_id:03X}".upper().replace("0X", "0x")
    meta = ctx.area_metadata(map_id)

    info: dict[str, Any] = {
        "tile16": tid_hex,
        "map_id": f"0x{map_id:02X}",
        "world_family": world_for_map(map_id),
        "walkable_all_quadrants": all_walkable,
        "walkable_land_0x00": all(t == 0x00 for t in tts),
        "raw_tiletypes": [f"0x{t:02X}" for t in tts],
        "tiletype_classes": tt_classes,
        "quadrants": quadrants,
        "area_sheets": {
            "anim_gfx": f"0x{meta['anim_gfx']:02X}",
            "gfx8": [f"0x{g:02X}" for g in meta["gfx8"]],
            "main_pal": f"0x{meta['main_pal']:02X}",
            "pal_set": f"0x{meta['pal_set']:02X}",
        },
    }

    if graph is not None:
        broken = graph.get("known_broken_tiles", {})
        if tid_hex in broken:
            info["known_broken"] = broken[tid_hex]
        elif tid_short in broken:
            info["known_broken"] = broken[tid_short]

        handed = None
        for pair in graph.get("verified_handed_pairs", []):
            p_ids = [parse_hex_int(pair["west"]), parse_hex_int(pair["east"])]
            if tile_id in p_ids:
                handed = pair
                break
        if handed:
            info["handed_pair"] = handed

        # Provenance lookup if recorded
        notes = graph.get("notable_tiles", {})
        if tid_hex in notes:
            info["provenance"] = notes[tid_hex]

    return info


def compute_rom_census(rom: bytes, root: Path) -> dict[str, Any]:
    """Compute exact 192-map sheet consumer counts & TileType collision census."""
    ctx = GrammarContext(rom, root)
    anim_raw: Counter[str] = Counter()
    anim_resolved: Counter[str] = Counter()
    gfx7_raw: Counter[str] = Counter()
    gfx7_resolved: Counter[str] = Counter()
    world_sheets: dict[str, dict[str, Counter[str]]] = {}
    world_tt: dict[str, Counter[str]] = {}
    overall_tt: Counter[str] = Counter()
    sheet_5a_5b_consumers: dict[str, dict[str, list[str]]] = {
        "anim_0x5A": {"maps": []},
        "anim_0x5B": {"maps": []},
        "static_gfx_0x5A": {"maps": []},
        "static_gfx_0x5B": {"maps": []},
    }

    for wname, rng in WORLD_RANGES.items():
        w_anim: Counter[str] = Counter()
        w_gfx7: Counter[str] = Counter()
        w_tt: Counter[str] = Counter()
        for m in rng:
            meta = ctx.area_metadata(m)
            raw_anim_b = rom[PC_ZS_ANIM_GFX_ARR + m]
            raw_gfx7_b = rom[PC_ZS_TILE_GFX_ARR + m * 8 + 7]
            res_anim_h = f"0x{meta['anim_gfx']:02X}"
            res_gfx7_h = f"0x{meta['gfx8'][7]:02X}"

            anim_raw[f"0x{raw_anim_b:02X}"] += 1
            anim_resolved[res_anim_h] += 1
            gfx7_raw[f"0x{raw_gfx7_b:02X}"] += 1
            gfx7_resolved[res_gfx7_h] += 1
            w_anim[res_anim_h] += 1
            w_gfx7[res_gfx7_h] += 1

            if meta["anim_gfx"] == 0x5A:
                sheet_5a_5b_consumers["anim_0x5A"]["maps"].append(f"0x{m:02X}")
            elif meta["anim_gfx"] == 0x5B:
                sheet_5a_5b_consumers["anim_0x5B"]["maps"].append(f"0x{m:02X}")
            if 0x5A in meta["gfx8"]:
                sheet_5a_5b_consumers["static_gfx_0x5A"]["maps"].append(f"0x{m:02X}")
            if 0x5B in meta["gfx8"]:
                sheet_5a_5b_consumers["static_gfx_0x5B"]["maps"].append(f"0x{m:02X}")

            grid = ctx.screen_grid(m)
            for row in grid:
                for tid in row:
                    for tt in ctx.tile16_quadrant_types(m, tid):
                        tth = f"0x{tt:02X}"
                        w_tt[tth] += 1
                        overall_tt[tth] += 1

        world_sheets[wname] = {
            "anim_resolved": dict(sorted(w_anim.items())),
            "gfx8_slot7_resolved": dict(sorted(w_gfx7.items())),
        }
        world_tt[wname] = w_tt

    return {
        "zs_flags": {
            "anim_gfx_enabled_byte": f"0x{rom[PC_ZS_ANIM_GFX_EN]:02X}",
            "tile_gfx_enabled_byte": f"0x{rom[PC_ZS_TILE_GFX_EN]:02X}",
        },
        "sheet_5a_5b_consumers": {
            k: {"count": len(v["maps"]), "maps": v["maps"]}
            for k, v in sheet_5a_5b_consumers.items()
        },
        "anim_raw_histogram": dict(sorted(anim_raw.items())),
        "anim_resolved_histogram": dict(sorted(anim_resolved.items())),
        "gfx7_raw_histogram": dict(sorted(gfx7_raw.items())),
        "gfx7_resolved_histogram": dict(sorted(gfx7_resolved.items())),
        "world_sheets": world_sheets,
        "collision_census": {
            "total_quadrants": sum(overall_tt.values()),
            "overall_tiletypes": dict(overall_tt.most_common()),
            "by_world": {w: dict(c.most_common()) for w, c in world_tt.items()},
        },
    }


def scan_cross_world_and_tiles(rom: bytes, root: Path, graph: dict[str, Any]) -> dict[str, Any]:
    ctx = GrammarContext(rom, root)
    capacity, usage = decode_all_maps_usage(rom)
    overlay_refs = extract_overlay_stream_refs(rom)

    findings: list[dict[str, Any]] = []

    def add_finding(severity: str, code: str, message: str, detail: dict[str, Any] | None = None) -> None:
        item: dict[str, Any] = {"severity": severity, "code": code, "message": message}
        if detail:
            item["detail"] = detail
        findings.append(item)

    # 1. Verify handed pairs have exact H-mirror symmetry in ROM
    handed_checks = []
    for pair in graph.get("verified_handed_pairs", []):
        w_id = parse_hex_int(pair["west"])
        e_id = parse_hex_int(pair["east"])
        ref_map = parse_hex_int(pair.get("reference_map", "0x00"))
        w_words = ctx.tile16_words(ref_map, w_id)
        e_words = ctx.tile16_words(ref_map, e_id)
        # H-mirror swaps TL<->TR and BL<->BR and toggles bit 0x4000
        expected_e = (w_words[1] ^ 0x4000, w_words[0] ^ 0x4000, w_words[3] ^ 0x4000, w_words[2] ^ 0x4000)
        symmetric = e_words == expected_e
        handed_checks.append(
            {
                "west": f"0x{w_id:04X}",
                "east": f"0x{e_id:04X}",
                "reference_map": f"0x{ref_map:02X}",
                "h_mirror_symmetric": symmetric,
            }
        )
        if not symmetric:
            add_finding(
                "error",
                "HANDED_PAIR_ASYMMETRIC",
                f"Handed pair 0x{w_id:04X}/0x{e_id:04X} on map 0x{ref_map:02X} breaks H-flip symmetry",
                {"west_words": [f"0x{x:04X}" for x in w_words], "east_words": [f"0x{x:04X}" for x in e_words]},
            )

    # 2. Scan for known_broken_tiles in live maps
    broken_hits: dict[str, list[dict[str, Any]]] = {}
    for tid_str, reason in graph.get("known_broken_tiles", {}).items():
        tid = parse_hex_int(tid_str)
        hits = []
        for m in range(capacity):
            grid = ctx.screen_grid(m)
            coords = [
                [x, y]
                for y, row in enumerate(grid)
                for x, val in enumerate(row)
                if val == tid
            ]
            if coords:
                hits.append({"map_id": f"0x{m:02X}", "count": len(coords), "sample_coords": coords[:8]})
        if hits:
            broken_hits[f"0x{tid:04X}"] = hits
            add_finding(
                "warning",
                "KNOWN_BROKEN_TILE_IN_ROM",
                f"Known broken Tile16 0x{tid:04X} ({reason}) used on {len(hits)} map(s)",
                {"tile16": f"0x{tid:04X}", "maps": [h["map_id"] for h in hits]},
            )

    # 3. Cross-world Tile16 reuse & family boundary check
    tile_worlds: dict[int, set[str]] = {}
    tile_maps: dict[int, set[int]] = {}
    for m in range(capacity):
        wf = world_for_map(m)
        for row in ctx.screen_grid(m):
            for tid in row:
                tile_worlds.setdefault(tid, set()).add(wf)
                tile_maps.setdefault(tid, set()).add(m)

    # Identify tiles shared across multiple worlds, especially abyss_gbc <-> kalyxo or special_lyra
    cross_world_tiles = sorted(tid for tid, ws in tile_worlds.items() if len(ws) > 1)
    sw_donor_tiles = {
        parse_hex_int(t)
        for t in graph.get("minish_cap_donor_tiles", [])
    }
    donor_leaks = [
        {
            "tile16": f"0x{tid:04X}",
            "worlds": sorted(tile_worlds[tid]),
            "maps": sorted(f"0x{m:02X}" for m in tile_maps[tid]),
        }
        for tid in sorted(sw_donor_tiles)
        if tid in tile_worlds and not tile_worlds[tid].issubset({"special_lyra"})
    ]
    if donor_leaks:
        add_finding(
            "warning",
            "CROSS_WORLD_DONOR_LEAK",
            f"{len(donor_leaks)} Minish Cap donor tiles appear outside special_lyra",
            {"leaks": donor_leaks},
        )

    # 4. Verify live census matches recorded graph expectations (non-strict warning if stale)
    census = compute_rom_census(rom, root)
    expected_5a5b = graph.get("sheet_consumers_5A_5B", {})
    for key in ("anim_0x5A", "anim_0x5B", "static_gfx_0x5A", "static_gfx_0x5B"):
        exp = expected_5a5b.get(key, {}).get("count")
        act = census["sheet_5a_5b_consumers"][key]["count"]
        if exp is not None and exp != act:
            add_finding(
                "warning",
                "SHEET_CONSUMER_COUNT_DRIFT",
                f"{key} consumer count mismatch: graph={exp} vs rom={act}",
            )

    errors = [f for f in findings if f["severity"] == "error"]
    warnings = [f for f in findings if f["severity"] == "warning"]
    return {
        "schema_version": 1,
        "rom_path": str(ctx),  # replaced below
        "ok": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "handed_pair_checks": handed_checks,
        "known_broken_hits": broken_hits,
        "cross_world_summary": {
            "unique_tile16_used": len(tile_worlds),
            "cross_world_shared_tile16_count": len(cross_world_tiles),
            "cross_world_shared_sample": [f"0x{t:04X}" for t in cross_world_tiles[:20]],
            "minish_cap_donor_leaks": donor_leaks,
            "overlay_tile16_ref_count": len(overlay_refs),
        },
        "census": census,
        "findings": findings,
    }


def build_snapshot_dict(rom: bytes, root: Path, kit_path: Path) -> dict[str, Any]:
    """Build tile_family_graph.json from base ROM + Minish Cap cliff kit."""
    ctx = GrammarContext(rom, root)
    census = compute_rom_census(rom, root)

    kit_data: dict[str, Any] = {}
    donor_tiles: list[str] = []
    kit_notes: dict[str, Any] = {}
    if kit_path.is_file():
        kit = json.loads(kit_path.read_text(encoding="utf-8"))
        for mat_name, mat in kit.get("materials", {}).items():
            mat_tiles = sorted(mat.get("tiles", {}).keys())
            kit_data[mat_name] = {
                "profile_screen": mat.get("profile_screen"),
                "reference_screens": mat.get("reference_screens", []),
                "tile_count": len(mat_tiles),
                "tiles": mat_tiles,
            }
            donor_tiles.extend(mat_tiles)
            for tid_s, tinfo in mat.get("tiles", {}).items():
                kit_notes[f"0x{parse_hex_int(tid_s):04X}"] = {
                    "family": "minish_cap",
                    "material": mat_name,
                    "role": tinfo.get("role"),
                }

    # Include notable 0x0432 on 0x4F
    t0432 = decode_tile16_entry(ctx, 0x4F, 0x0432)
    notable = {
        "0x0432": {
            "family": "legends_of_hyrule",
            "verified_map": "0x4F",
            "words": [q["word"] for q in t0432["quadrants"]],
            "chars": [q["char"] for q in t0432["quadrants"]],
            "palette": 6,
            "tiletypes": t0432["raw_tiletypes"],
            "walkable_land": t0432["walkable_land_0x00"],
        },
        **kit_notes,
    }

    return {
        "schema_version": 1,
        "sources": [
            "Scripts/Tools/scene_intent_common.py",
            "Scripts/Build/check_tile16_pins.py",
            "Scripts/Overworld/check_ow_grammar.py",
            str(kit_path),
        ],
        "world_families": {
            "kalyxo": {
                "map_range": "0x00..0x3F",
                "world_byte": "0x00",
                "default_anim_gfx": "0x5B",
                "default_slot7_gfx": "0x5B",
            },
            "abyss_gbc": {
                "map_range": "0x40..0x7F",
                "world_byte": "0x40",
                "default_anim_gfx": "0x5B",
                "default_slot7_gfx": "0x59",
            },
            "special_lyra": {
                "map_range": "0x80..0xBF",
                "world_byte": "0x80",
                "default_anim_gfx": "0x5B",
                "default_slot7_gfx": "0x5B",
                "note": "Sky islands $80-$8F also use sheet 0x59 / 0xF1 profiles",
            },
            "minish_cap": {
                "donor_source": str(kit_path),
                "target_world_family": "special_lyra",
                "materials": kit_data,
            },
            "legends_of_hyrule": {
                "role": "Donor and vanilla/H-series overworld Tile16 art family (e.g. abyss/mountain terrain such as 0x0432 on 0x4F)",
                "notable_tiles": ["0x0432"],
            },
        },
        "verified_handed_pairs": [
            {
                "id": "minish_cap_grass_serration",
                "family": "minish_cap",
                "west": "0x08BF",
                "east": "0x08D7",
                "reference_map": "0x8F",
            },
            {
                "id": "minish_cap_snow_serration",
                "family": "minish_cap",
                "west": "0x01C5",
                "east": "0x01D5",
                "reference_map": "0x87",
            },
        ],
        "known_broken_tiles": {
            "0x08DC": "non-handed inside corner error",
        },
        "sheet_consumers_5A_5B": census["sheet_5a_5b_consumers"],
        "sheet_fallback_note": {
            "Pool_DefaultGFXGroups_sheet7": {"LW": "0x5B", "DW": "0x59", "SW": "0x5B"},
            "scene_intent_common_legacy_anim_fallback": "0x5B if parent < 0x40 else 0x5A (when ZSCustomOverworld anim disabled)",
            "rom_zs_anim_gfx_enabled": census["zs_flags"]["anim_gfx_enabled_byte"],
        },
        "collision_census_192_maps": census["collision_census"],
        "minish_cap_donor_tiles": sorted({f"0x{parse_hex_int(t):04X}" for t in donor_tiles}),
        "notable_tiles": notable,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2], help="Repo root")
    parser.add_argument("--rom", type=Path, required=True, help="ROM path to inspect")
    parser.add_argument("--graph", type=Path, default=None, help="Path to tile_family_graph.json")
    parser.add_argument("--query-tile16", default=None, help="Single Tile16 hex ID to decode (e.g. 0x432)")
    parser.add_argument("--map", dest="map_id", default=None, help="Area/map hex ID for --query-tile16 (e.g. 0x4F)")
    parser.add_argument("--check-cross-world", action="store_true", help="Audit cross-world families, handed pairs & broken tiles")
    parser.add_argument("--write-snapshot", type=Path, default=None, help="Write freshly derived tile_family_graph.json snapshot")
    parser.add_argument("--kit", type=Path, default=DEFAULT_KIT_PATH, help="Path to Minish Cap cliff-kit.json")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero on warnings too")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    rom_path = args.rom.resolve()
    rom = load_rom_bytes(rom_path)

    if args.write_snapshot is not None:
        snap = build_snapshot_dict(rom, root, args.kit)
        args.write_snapshot.parent.mkdir(parents=True, exist_ok=True)
        args.write_snapshot.write_text(json.dumps(snap, indent=2) + "\n", encoding="utf-8")
        if args.json:
            print(json.dumps({"written": str(args.write_snapshot), "total_quadrants": snap["collision_census_192_maps"]["total_quadrants"]}, indent=2))
        else:
            print(f"Wrote {args.write_snapshot}")
        return 0

    graph_path = (args.graph or (root / DEFAULT_GRAPH_REL)).resolve()
    graph = json.loads(graph_path.read_text(encoding="utf-8")) if graph_path.is_file() else {}

    if args.query_tile16 is not None:
        if args.map_id is None:
            parser.error("--query-tile16 requires --map <hex_map>")
        tid = parse_hex_int(args.query_tile16)
        mid = parse_hex_int(args.map_id)
        ctx = GrammarContext(rom, root)
        result = decode_tile16_entry(ctx, mid, tid, graph)
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            print(
                f"Tile16 {result['tile16']} on map {result['map_id']} ({result['world_family']}): "
                f"TT={result['raw_tiletypes']} walkable_land={result['walkable_land_0x00']}"
            )
            for q in result["quadrants"]:
                print(
                    f"  {q['quadrant']}: word={q['word']} char={q['char']} pal={q['palette']} "
                    f"tt={q['tiletype']} ({q['tiletype_class']})"
                )
        return 0

    report = scan_cross_world_and_tiles(rom, root, graph)
    report["rom_path"] = str(rom_path)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Tile Family Graph: ok={report['ok']} errors={report['error_count']} "
            f"warnings={report['warning_count']} used_tiles={report['cross_world_summary']['unique_tile16_used']}"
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
