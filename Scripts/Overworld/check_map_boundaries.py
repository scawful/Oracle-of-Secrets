#!/usr/bin/env python3
"""Check terrain and directional transition permissions around a special-overworld parent."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Build"))
from check_overworld_seams import EG_D, EG_L, EG_R, EG_U, OverworldContext
from check_tile16_pins import snes_to_pc

DIRECTIONS = {
    "north": (0, -1, EG_U),
    "east": (1, 0, EG_R),
    "south": (0, 1, EG_D),
    "west": (-1, 0, EG_L),
}
OPPOSITE = {"north": "south", "south": "north", "east": "west", "west": "east"}


def edge_quarters(ctx, page, direction):
    grid = ctx.screen_grid(page)
    result = []
    for i in range(32):
        x, y, first, second = {
            "north": (i, 0, 0, 1),
            "south": (i, 31, 2, 3),
            "west": (0, i, 0, 2),
            "east": (31, i, 1, 3),
        }[direction]
        classes = ctx.tile16_quadrant_classes(page, grid[y][x])
        result.extend((classes[first], classes[second]))
    return result


def compiled_permissions(rom, symbols):
    names = (
        "LyraCall_EdgeGuard",
        "Oracle_SpecialOverworldEdgeGuard",
        "Oracle_SpecialOverworldEdgeGuard_Permissions",
    )
    labels = {}
    for line in symbols.splitlines():
        match = re.fullmatch(r"([\da-fA-F]{2}):([\da-fA-F]{4})\s+(\S+)", line.strip())
        if match and match[3] in names:
            labels[match[3]] = int(match[1] + match[2], 16)
    if labels.keys() != set(names):
        raise ValueError("missing edge-guard labels in the build's WLA symbols")
    call, guard, table = (labels[name] for name in names)
    pos = snes_to_pc(call)
    if rom[pos : pos + 5] != b"\x22" + guard.to_bytes(3, "little") + b"\xb0":
        raise ValueError(
            "compiled transition caller does not invoke this guard and branch on carry"
        )
    pos = snes_to_pc(guard)
    if rom[pos : pos + 4] != bytes.fromhex("22 39 F4 07"):
        raise ValueError(
            "guard does not call vanilla Player_IsScreenTransitionPermitted"
        )
    pos = snes_to_pc(table)
    permissions = rom[pos : pos + 64]
    if len(permissions) != 64 or any(mask > 15 for mask in permissions):
        raise ValueError("invalid compiled special-overworld permission table")
    return permissions


def audit(ctx, map_id, closed, permissions=None):
    if not 0x80 <= map_id < min(ctx.capacity, 0xC0):
        raise ValueError(
            "the directional permission table covers special-overworld maps $80–$BF"
        )
    parent, _, grid = ctx.area_grid(map_id)
    columns, rows = len(grid[0]) // 32, len(grid) // 32
    pages = {parent + y * 8 + x for y in range(rows) for x in range(columns)}
    results, issues = [], []
    for page in sorted(pages):
        for direction, (dx, dy, bit) in DIRECTIONS.items():
            px, py = (page - 0x80) % 8 + dx, (page - 0x80) // 8 + dy
            neighbor = 0x80 + py * 8 + px if 0 <= px < 8 and 0 <= py < 8 else None
            interior = neighbor in pages
            blocked = direction in closed and not interior
            permission = bool(
                (ctx.edge_perms if permissions is None else permissions)[page - 0x80]
                & bit
            )
            this = edge_quarters(ctx, page, direction)
            exposed = [i for i, value in enumerate(this) if value != "solid"]
            opposite = OPPOSITE[direction]
            record = {
                "page": page,
                "direction": direction,
                "neighbor": neighbor,
                "interior": interior,
                "expected_closed": blocked,
                "permission": permission,
                "exposed_8px_positions": exposed,
            }
            if blocked and (exposed or permission):
                issues.append(
                    f"${page:02X} {direction} needs solid terrain and a denied outward transition"
                )
            if not blocked:
                if not permission or neighbor is None:
                    issues.append(
                        f"${page:02X} {direction} has no permitted grid destination"
                    )
                else:
                    other = edge_quarters(ctx, neighbor, opposite)
                    # A 16px traveler needs two consecutive compatible 8px contacts on each side.
                    modes = {"walkable", "shallow_water", "deep_water"}
                    contacts = [a in modes and b in modes for a, b in zip(this, other)]
                    record["aligned_16px_windows"] = sum(
                        a and b for a, b in zip(contacts, contacts[1:])
                    )
                    if not record["aligned_16px_windows"]:
                        issues.append(
                            f"${page:02X} {direction} has no aligned 16px terrain window"
                        )
            results.append(record)
    return {
        "parent": parent,
        "physical_pages": sorted(pages),
        "edges": results,
        "issues": issues,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True)
    parser.add_argument(
        "--symbols",
        type=Path,
        help="matching compiled WLA symbols to check the actual hook and masks",
    )
    parser.add_argument("--map", type=lambda s: int(s, 0), required=True)
    parser.add_argument(
        "--closed",
        choices=DIRECTIONS,
        nargs="*",
        required=True,
        help="closed outer sides; other sides are expected to have a grid crossing",
    )
    args = parser.parse_args()
    rom = args.rom.read_bytes()
    permissions = (
        compiled_permissions(rom, args.symbols.read_text()) if args.symbols else None
    )
    result = audit(OverworldContext(rom), args.map, set(args.closed), permissions)
    result["permission_source"] = (
        "compiled hook and table" if args.symbols else "checkout permission table"
    )
    print(json.dumps(result, indent=2))
    return bool(result["issues"])


if __name__ == "__main__":
    sys.exit(main())
