#!/usr/bin/env python3
"""Preflight cardinal overworld waypoints with Oracle's player-state collision rules.

Coordinates are Link's top-left position in pixels, relative to the parent
area's NW corner. Pass an explicit form and equipment snapshot for the route.
This reads base terrain and checks the three ordinary movement probes plus
the center probe for terrain effects. Area
transitions, active overlays, movable objects, and scripted movement still need
controller proof. Exit 0 means clear in static terrain, 1 blocked, 2 native
verification required or invalid input.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

from check_overworld_seams import OverworldContext
from overworld_route_rules import RouteState, assess_contact


# Player's cardinal movement probes, vanilla SNES $07:CD7B–$07:CE84.
PROBE_OFFSETS = {
    "up": ((0, 8), (8, 8), (15, 8)),
    "down": ((0, 24), (8, 24), (15, 24)),
    "left": ((0, 8), (0, 16), (0, 23)),
    "right": ((15, 8), (15, 16), (15, 23)),
}
CENTER_EFFECT_TYPES = frozenset({0x08, 0x09, 0x0A, 0x20, 0x64, *range(0x68, 0x70)})
Point = tuple[int, int]


def route_positions(waypoints: list[Point]):
    if len(waypoints) < 2:
        raise ValueError("supply at least two waypoints")
    for start, end in zip(waypoints, waypoints[1:]):
        dx, dy = end[0] - start[0], end[1] - start[1]
        if (dx == 0) == (dy == 0):
            raise ValueError(f"waypoints must define distinct cardinal positions: {start} → {end}")
        step_x = (dx > 0) - (dx < 0)
        step_y = (dy > 0) - (dy < 0)
        direction = ("right" if dx > 0 else "left") if dx else ("down" if dy > 0 else "up")
        for distance in range(1, abs(dx) + abs(dy) + 1):
            yield start[0] + distance * step_x, start[1] + distance * step_y, direction


def audit_route(ctx: OverworldContext, area: int, waypoints: list[Point], state: RouteState) -> dict:
    if not 0 <= area < ctx.capacity:
        raise ValueError(f"area ${area:02X} is outside the ROM's map range")
    parent, _, grid = ctx.area_grid(area)
    if parent != area:
        raise ValueError(f"use parent area ${parent:02X} for map ${area:02X}")
    width, height = 16 * len(grid[0]), 16 * len(grid)

    def in_area(x, y):
        return 0 <= x < width and 0 <= y < height

    if not all(in_area(*point) for point in waypoints):
        raise ValueError(f"all waypoints must lie in area ${area:02X} ({width}×{height} px)")
    # Validate every segment before a collision can short-circuit the scan.
    positions = tuple(route_positions(waypoints))
    report = {
        "area": f"${area:02X}",
        "rom_sha256": sha256(ctx.rom).hexdigest(),
        "state": asdict(state),
        "waypoints": waypoints,
        "scope": "base terrain and ordinary cardinal movement probes",
        "status": "clear_static",
        "first_contact": None,
    }
    if area >= 0x80:
        report.update(status="requires_native", first_contact={
            "reason": "special overworld has runtime collision and transition rules",
        })
        return report

    for x, y, direction in positions:
        unresolved = None
        for ox, oy in (*PROBE_OFFSETS[direction], (8, 20)):
            px, py = x + ox, y + oy
            center = (ox, oy) == (8, 20)
            contact = {
                "link": [x, y], "probe": [px, py], "direction": direction,
                "probe_role": "terrain_effect" if center else "leading_edge",
            }
            if not in_area(px, py):
                reason = "movement probe leaves the current area"
                status = "requires_native"
            else:
                tx, ty = px // 16, py // 16
                physical = parent + tx // 32 + 8 * (ty // 32)
                tile = grid[ty][tx]
                if not 0 <= tile < len(ctx.tile16_table):
                    raise ValueError(f"invalid Tile16 ${tile:04X} at ({tx},{ty})")
                quadrants = ctx.tile16_quadrant_types(physical, tile)
                quadrant = ((py & 8) >> 2) | ((px & 8) >> 3)
                tile_type = quadrants[quadrant]
                if center and tile_type not in CENTER_EFFECT_TYPES:
                    continue
                status, reason = assess_contact(tile_type, quadrants, state, direction)
                contact.update(
                    screen=f"${physical:02X}", tile16=f"${tile:04X}", tile16_xy=[tx, ty],
                    tile8_quadrant=("TL", "TR", "BL", "BR")[quadrant], tile_type=f"${tile_type:02X}",
                )
            contact.update(reason=reason)
            if status == "blocked":
                report.update(status=status, first_contact=contact)
                return report
            if status == "requires_native" and unresolved is None:
                unresolved = contact
        if unresolved:
            # The next position could depend on swimming, an item action, or a jump.
            report.update(status="requires_native", first_contact=unresolved)
            return report
    return report


def parse_area(value: str) -> int:
    return int(value.removeprefix("$").removeprefix("0x"), 16)


def parse_point(value: str) -> Point:
    try:
        x, y = value.split(",")
        return int(x), int(y)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("waypoint must be X,Y in decimal pixels") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True)
    parser.add_argument("--area", type=parse_area, required=True, help="parent area in hex")
    parser.add_argument("--waypoint", action="append", type=parse_point, required=True)
    parser.add_argument("--form", choices=("human", "gbc", "minish", "moosh", "zora", "korl", "deku", "bunny"), required=True)
    parser.add_argument("--lift-level", type=int, choices=(0, 1, 2), required=True)
    parser.add_argument("--hammer", action=argparse.BooleanOptionalAction, required=True)
    parser.add_argument("--flippers", action=argparse.BooleanOptionalAction, required=True)
    args = parser.parse_args()
    try:
        state = RouteState(args.form, args.lift_level, args.hammer, args.flippers)
        report = audit_route(OverworldContext(args.rom.read_bytes()), args.area, args.waypoint, state)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2))
    return {"clear_static": 0, "blocked": 1, "requires_native": 2}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
