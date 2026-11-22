#!/usr/bin/env python3
"""Check a declared dungeon drop footprint and its walk to a return stance."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

from dungeon_route_audit import (
    CELL, GRID, LAYERS, audit as audit_room, check_route, explore,
    export_all_custom_collision, pathfind,
)

ROOM_PX = GRID * CELL
WALKABLE_KINDS = {"floor", "rail"}
CONTRACT_KEYS = {
    "schema_version", "name", "source_room", "destination_room",
    "source_layer", "destination_layer", "fall_origins_px",
    "arrival_offset_px", "return_stance_px",
}


def integers(value, length, label):
    if not isinstance(value, list) or len(value) != length or any(type(n) is not int for n in value):
        raise ValueError(f"{label} must contain {length} integer pixel values")
    return value


def room_number(value):
    return int(value, 16)


def collision_kinds(report, layer):
    attributes = report["layers"][layer]["attributes"]
    if len(attributes) != GRID * GRID:
        raise ValueError("Room report must contain a full attribute plane")
    return [report["tile_kinds"][str(attribute)] for attribute in attributes]


def audit_drop(source, destination, contract):
    if contract["schema_version"] != 1:
        raise ValueError("Unsupported drop contract version")
    rom_sha = source["rom_sha256"]
    if not re.fullmatch(r"[0-9a-f]{64}", rom_sha) or destination["rom_sha256"] != rom_sha:
        raise ValueError("Both room reports must describe the same ROM body")
    if (room_number(source["room"]) != room_number(contract["source_room"])
            or room_number(destination["room"]) != room_number(contract["destination_room"])):
        raise ValueError("Drop contract room IDs do not match the reports")

    source_layer = contract["source_layer"]
    landing_layer = contract["destination_layer"]
    if source_layer not in LAYERS or landing_layer not in LAYERS:
        raise ValueError("Both planes must be upper or lower")
    x, y, width, height = integers(contract["fall_origins_px"], 4, "fall_origins_px")
    if (min(x, y) < 0 or min(width, height) <= 0 or x + width > ROOM_PX or y + height > ROOM_PX
            or any(n % CELL for n in (x, y, width, height))):
        raise ValueError("Drop sample rectangle must be Tile8-aligned and fit the room")
    dx, dy = integers(contract["arrival_offset_px"], 2, "arrival_offset_px")
    goal = integers(contract["return_stance_px"], 2, "return_stance_px")
    if not all(0 <= value < ROOM_PX for value in goal):
        raise ValueError("Return stance must be in the destination room")

    source_tiles = collision_kinds(source, source_layer)
    landing_tiles = collision_kinds(destination, landing_layer)
    landing = pathfind.Grid(bytes(kind not in WALKABLE_KINDS for kind in landing_tiles))
    if not landing.link_fits(*goal):
        raise ValueError("Return stance does not have a clear walking footprint")
    grids, areas = {landing_layer: landing}, {landing_layer: explore(landing)}
    preview_incomplete = ("unrecognized" in destination["collision"].get("custom_tile_types", "")
                          and not destination["collision"].get("dispatch_resolved"))
    samples = []
    for sy in range(y, y + height, CELL):
        for sx in range(x, x + width, CELL):
            fx, fy = pathfind.feet_cell(sx, sy)
            source_kind = source_tiles[fy * GRID + fx] if 0 <= fx < GRID and 0 <= fy < GRID else "outside"
            arrival = [sx + dx, sy + dy]
            if source_kind != "pit":
                status = "source_feet_not_over_pit"
            elif not landing.link_fits(*arrival):
                status = "unsafe_landing"
            else:
                route = check_route({"layer": landing_layer, "from_px": arrival, "to_px": goal,
                                     "expect_walk": True}, grids, areas, preview_incomplete)
                status = route["status"]
            samples.append({"source_px": [sx, sy], "arrival_px": arrival,
                            "source_kind": source_kind, "status": status})

    passed = sum(row["status"] == "walk_route" for row in samples)
    return {
        "rom_sha256": rom_sha,
        "contract": contract,
        "source_collision": source["collision"],
        "destination_collision": destination["collision"],
        "passed": passed,
        "sample_count": len(samples),
        "samples": samples,
        "limits": [
            "Sampled Link origins in room-local pixels, at 8-pixel steps.",
            "Check uses the source feet cell, caller-declared arrival offset and a same-plane walking return.",
            "The report does not execute the fall, infer its destination, or model floor changes, stairs or carts.",
        ],
    }


def _resolve_manifest_path(raw_path, base_dir):
    candidate = Path(raw_path)
    if candidate.is_absolute() or base_dir is None:
        return candidate
    rel = base_dir / candidate
    return rel if rel.exists() else candidate


def _load_contract_entry(item, index, base_dir):
    contract_ref = item.get("contract")
    if isinstance(contract_ref, (str, Path)):
        contract = json.loads(_resolve_manifest_path(contract_ref, base_dir).read_text())
    elif isinstance(contract_ref, dict):
        contract = dict(contract_ref)
    elif "contract_path" in item:
        contract = json.loads(_resolve_manifest_path(item["contract_path"], base_dir).read_text())
    else:
        contract = {k: item[k] for k in CONTRACT_KEYS if k in item}
        contract.setdefault("schema_version", 1)
    name = item.get("name") or contract.get("name") or (
        f"drop_{index}_{contract.get('source_room', '?')}_to_{contract.get('destination_room', '?')}"
    )
    return name, contract


def audit_drop_batch(manifest, base_dir=None, rom=None, compiled_rom=None,
                     z3ed="z3ed", project_context=None):
    """Validate a manifest of paired vertical drops against room reports or a ROM."""
    if isinstance(manifest, list):
        manifest_obj = {"schema_version": 1, "drops": manifest}
    elif isinstance(manifest, dict):
        manifest_obj = manifest
        if manifest_obj.get("schema_version", 1) != 1:
            raise ValueError("Unsupported batch drop manifest version")
    else:
        raise ValueError("Drop batch manifest must be a JSON object or array")

    items = manifest_obj.get("drops")
    if items is None:
        items = manifest_obj.get("entries") or manifest_obj.get("contracts")
    if not isinstance(items, list) or not items:
        raise ValueError("Batch manifest must contain a non-empty drops list")

    rom_path = rom or (
        _resolve_manifest_path(manifest_obj["rom"], base_dir) if manifest_obj.get("rom") else None
    )
    comp_path = compiled_rom or (
        _resolve_manifest_path(manifest_obj["compiled_rom"], base_dir)
        if manifest_obj.get("compiled_rom") else None
    )
    ctx_path = project_context or (
        _resolve_manifest_path(manifest_obj["project_context"], base_dir)
        if manifest_obj.get("project_context") else None
    )
    report_index = manifest_obj.get("reports", {})
    report_cache = {}
    custom_cache = None

    def get_room_report(explicit_path, room_hex):
        nonlocal custom_cache
        room_id = room_number(room_hex)
        if explicit_path is not None:
            resolved = _resolve_manifest_path(explicit_path, base_dir)
            key = ("file", str(resolved.resolve()))
            if key not in report_cache:
                report_cache[key] = json.loads(resolved.read_text())
            return report_cache[key]
        if isinstance(report_index, dict):
            mapped = report_index.get(room_hex) or report_index.get(f"0x{room_id:03X}") or report_index.get(f"0x{room_id:02X}")
            if mapped is not None:
                resolved = _resolve_manifest_path(mapped, base_dir)
                key = ("file", str(resolved.resolve()))
                if key not in report_cache:
                    report_cache[key] = json.loads(resolved.read_text())
                return report_cache[key]
        if rom_path is None:
            raise ValueError(f"Drop referencing room {room_hex} lacks report path and no --rom was supplied")
        key = ("rom", room_id)
        if key not in report_cache:
            if custom_cache is None:
                custom_cache = export_all_custom_collision(z3ed, comp_path or rom_path)
            report_cache[key] = audit_room(
                rom_path.resolve(), room_id, z3ed, {}, None, ctx_path,
                compiled_rom=comp_path.resolve() if comp_path else None,
                custom_collision_cache=custom_cache,
            )
        return report_cache[key]

    results = []
    passed_drops = 0
    sample_total = 0
    sample_passed = 0
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError("Each batch drop item must be a JSON object")
        name, contract = _load_contract_entry(item, idx, base_dir)
        src_ref = item.get("source") or item.get("source_report")
        dst_ref = item.get("destination") or item.get("destination_report")
        src_report = get_room_report(src_ref, contract["source_room"])
        dst_report = get_room_report(dst_ref, contract["destination_room"])
        drop_report = audit_drop(src_report, dst_report, contract)
        ok = drop_report["passed"] == drop_report["sample_count"]
        passed_drops += int(ok)
        sample_total += drop_report["sample_count"]
        sample_passed += drop_report["passed"]
        results.append({
            "name": name,
            "status": "passed" if ok else "finding",
            "source_room": src_report["room"],
            "destination_room": dst_report["room"],
            "passed": drop_report["passed"],
            "sample_count": drop_report["sample_count"],
            "report": drop_report,
        })

    return {
        "schema_version": 1,
        "rom": str(rom_path.resolve()) if rom_path else None,
        "compiled_rom": str(comp_path.resolve()) if comp_path else None,
        "status": "passed" if passed_drops == len(results) else "finding",
        "drop_count": len(results),
        "passed_drops": passed_drops,
        "failed_drops": len(results) - passed_drops,
        "sample_total": sample_total,
        "sample_passed": sample_passed,
        "drops": results,
        "limits": [
            "Each drop validates sampled source pit origins, declared arrival offsets, and same-plane walking return.",
            "Batch summary aggregates drop contracts without executing falls or room-to-room transitions.",
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Source dungeon route audit JSON")
    parser.add_argument("--destination", type=Path, help="Destination dungeon route audit JSON")
    parser.add_argument("--contract", type=Path, help="Drop footprint and return stance JSON")
    parser.add_argument("--batch", type=Path, help="Batch drop manifest JSON")
    parser.add_argument("--rom", type=Path, help="ROM path when batch entries reference rooms without pre-exported JSONs")
    parser.add_argument("--compiled-rom", type=Path, help="Optional compiled ROM supplying $07:D7D8 dispatch and collision")
    parser.add_argument("--project-context", type=Path, help="Optional Yaze project descriptor")
    parser.add_argument("--z3ed", default="z3ed")
    parser.add_argument("--json", type=Path, help="Optional output file for JSON report")
    args = parser.parse_args(argv)
    try:
        if args.batch:
            if any((args.source, args.destination, args.contract)):
                raise ValueError("--batch cannot be combined with --source/--destination/--contract")
            manifest = json.loads(args.batch.read_text())
            report = audit_drop_batch(
                manifest, base_dir=args.batch.resolve().parent,
                rom=args.rom, compiled_rom=args.compiled_rom,
                z3ed=args.z3ed, project_context=args.project_context,
            )
            failed = report["passed_drops"] != report["drop_count"]
        else:
            if not all((args.source, args.destination, args.contract)):
                raise ValueError("Single-drop mode requires --source, --destination, and --contract (or use --batch)")
            source, destination, contract = (json.loads(path.read_text()) for path in
                                             (args.source, args.destination, args.contract))
            report = audit_drop(source, destination, contract)
            failed = report["passed"] != report["sample_count"]
        text = json.dumps(report, indent=2)
        if args.json:
            args.json.write_text(text + "\n", encoding="utf-8")
        else:
            print(text)
        return int(failed)
    except subprocess.CalledProcessError as error:
        print(f"Room inspection failed ({error.returncode}): {error.stderr.strip()}", file=sys.stderr)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        print(f"Dungeon drop audit: {error}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
