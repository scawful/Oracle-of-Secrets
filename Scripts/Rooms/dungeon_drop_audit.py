#!/usr/bin/env python3
"""Check a declared dungeon drop footprint and its walk to a return stance."""

import argparse
import json
from pathlib import Path
import re
import sys

from dungeon_route_audit import CELL, GRID, LAYERS, check_route, explore, pathfind

ROOM_PX = GRID * CELL
WALKABLE_KINDS = {"floor", "rail"}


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
    preview_incomplete = "unrecognized" in destination["collision"].get("custom_tile_types", "")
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Source dungeon route audit JSON")
    parser.add_argument("--destination", type=Path, required=True, help="Destination dungeon route audit JSON")
    parser.add_argument("--contract", type=Path, required=True, help="Drop footprint and return stance JSON")
    args = parser.parse_args(argv)
    try:
        source, destination, contract = (json.loads(path.read_text()) for path in
                                         (args.source, args.destination, args.contract))
        report = audit_drop(source, destination, contract)
        print(json.dumps(report, indent=2))
        return int(report["passed"] != report["sample_count"])
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        print(f"Dungeon drop audit: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
