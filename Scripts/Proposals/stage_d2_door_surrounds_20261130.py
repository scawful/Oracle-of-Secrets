#!/usr/bin/env python3
"""Remove the vanilla two-column door surrounds from D2 Tail Palace.

The Minish door frames now draw the whole doorway, so the paired wall
columns ($005/$006 north/south, $065/$066 west/east, size 1) that flanked
each door are redundant. Runs on a private ROM copy; z3ed removes each
object with exact identity guards (dry-run unless --apply).

Usage:
  stage_d2_door_surrounds_20261130.py --rom <private.sfc> [--apply]
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

FORBIDDEN_TOKENS = (".yazeproj/rom", "/Roms/", "/DevBuilds/")

# room -> [(object id, x, y)]; every entry is size 1, layer 0
SURROUNDS = {
    0x0E: [(0x005, 44, 4)],
    0x3E: [(0x006, 44, 26)],
    0x3F: [(0x005, 44, 36), (0x006, 12, 58), (0x006, 44, 58)],
    0x4F: [(0x005, 12, 4), (0x005, 44, 4), (0x006, 44, 26)],
    0x5F: [(0x005, 12, 36), (0x005, 44, 36), (0x005, 44, 4), (0x006, 44, 26),
           (0x065, 34, 45), (0x066, 26, 45)],
    0x6E: [(0x065, 2, 14)],
    0x6F: [(0x006, 44, 26)],
    0x7F: [(0x005, 12, 4), (0x005, 44, 4)],
    0x8E: [(0x005, 44, 4)],
    0x8F: [(0x006, 44, 26)],
}


def run(args: list[str]) -> str:
    result = subprocess.run(["z3ed", *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"z3ed failed: {' '.join(args)}\n{result.stdout}{result.stderr}")
    return result.stdout


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rom", required=True, type=Path)
    parser.add_argument("--apply", action="store_true")
    opts = parser.parse_args()
    rom = str(opts.rom.resolve())
    for token in FORBIDDEN_TOKENS:
        if token in rom:
            raise SystemExit(f"refusing protected path ({token}): {rom}")

    for room, wanted in SURROUNDS.items():
        listing = json.loads(run(["dungeon-list-objects", f"--room=0x{room:02X}", f"--rom={rom}", "--format=json"]))
        objects = listing["Dungeon Room Objects"]["objects"]
        hits = []
        for obj_id, x, y in wanted:
            found = [i for i, o in enumerate(objects)
                     if (o["id"], o["x"], o["y"], o["size"], o["layer"]) == (obj_id, x, y, 1, 0)]
            if len(found) != 1:
                raise SystemExit(f"room ${room:02X}: ${obj_id:03X} at ({x},{y}) matched {len(found)} objects")
            hits.append((found[0], obj_id, x, y))
        for index, obj_id, x, y in sorted(hits, reverse=True):
            args = ["dungeon-remove-object", f"--room=0x{room:02X}", f"--index={index}",
                    f"--expect-id=0x{obj_id:03X}", f"--expect-x={x}", f"--expect-y={y}",
                    "--expect-size=1", "--expect-layer=0", f"--rom={rom}", "--format=json"]
            if opts.apply:
                args.append("--write")
            run(args)
            print(f"room ${room:02X} remove ${obj_id:03X} at ({x},{y}) index {index}")
    print("applied" if opts.apply else "dry run: nothing written (pass --apply)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
