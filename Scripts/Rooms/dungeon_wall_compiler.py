#!/usr/bin/env python3
"""Compile and verify a closed rectilinear lower-wall loop in Tile8 units."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from dungeon_layout_preflight import final_writes, read_trace
from dungeon_pit_compiler import _extract_cw_polygon, parse_int
from dungeon_route_audit import GRID, read_z3ed, rectangle_cells


DEPTH = 4
STRAIGHTS = {(1, 0): 0x003, (0, 1): 0x064, (-1, 0): 0x004, (0, -1): 0x063}
QUADRANTS = {(-1, -1): 0, (-1, 1): 1, (1, -1): 2, (1, 1): 3}
LAYOUT_WALL_TYPES = frozenset({1, 2, 3, 4, *range(0x28, 0x30)})
REVIEW_WALL_TYPES = frozenset({
    *STRAIGHTS.values(), *range(0x108, 0x110),
    0x007, 0x008, 0x067, 0x068, *range(0x118, 0x11C), *range(0xFA2, 0xFA6),
})


def rect_union(rects):
    return set().union(*(rectangle_cells(rect) for rect in rects))


def coordinate(pair, name):
    if len(pair) != 2 or any(type(v) is not int or not 0 <= v <= GRID for v in pair):
        raise ValueError(f"{name} requires a Tile8 coordinate pair in the room")
    return tuple(pair)


def wall_piece(oid, x, y, width, height, authored_list, size=0):
    bounds = [x, y, x + width, y + height]
    if not (0 <= x < bounds[2] <= GRID and 0 <= y < bounds[3] <= GRID):
        raise ValueError(f"Wall footprint {bounds} leaves the 64×64 room. Fit it to the layout or move the floor inward")
    return {"bounds_tile8": bounds,
            "object": {"id": oid, "x": x, "y": y, "size": size, "list": authored_list}}


def corner_at(point, floor, authored_list):
    x, y = point
    inside = {(dx, dy) for dx, dy in QUADRANTS
              if (x + min(dx, 0), y + min(dy, 0)) in floor}
    if len(inside) == 1:
        dx, dy = next(iter(inside))
        outer = (-dx, -dy)
        family, run_trim = 0x108, 0
    elif len(inside) == 3:
        outer, = QUADRANTS.keys() - inside
        family, run_trim = 0x10C, DEPTH
    else:
        raise ValueError(f"Invalid corner at {point}")
    ox, oy = outer
    return wall_piece(family + QUADRANTS[outer], x + min(ox, 0) * DEPTH,
                      y + min(oy, 0) * DEPTH, DEPTH, DEPTH, authored_list), run_trim


def runs_between(start, end, start_trim, end_trim, authored_list):
    x, y = start
    length = abs(end[0] - x) + abs(end[1] - y)
    dx, dy = (end[0] - x) // length, (end[1] - y) // length
    count = length - start_trim - end_trim
    if count < 0 or count % 2:
        raise ValueError(f"Edge {start} to {end} cannot fit the native two-tile runs and four-tile corner returns")
    # The outward normal lies to the left of the clockwise edge.
    ox, oy = dy, -dx
    for offset in range(0, count, 32):
        span = min(32, count - offset)
        step = start_trim + offset
        x0 = x + dx * step + min(dx, 0) * span + min(ox, 0) * DEPTH
        y0 = y + dy * step + min(dy, 0) * span + min(oy, 0) * DEPTH
        yield wall_piece(STRAIGHTS[dx, dy], x0, y0, span if dx else DEPTH,
                         span if dy else DEPTH, authored_list, span // 2 - 1)


def layout_cells(snapshot, layer):
    rows, = (plane["rows"] for plane in snapshot["layers"] if plane["layer"] == layer)
    grid = [row.split() for row in rows]
    if len(grid) != GRID or any(len(row) != GRID for row in grid):
        raise ValueError("Layout snapshot must include complete 64×64 Tile8 rows")
    return {(x, y) for y, row in enumerate(grid) for x, value in enumerate(row)
            if int(value, 16) in LAYOUT_WALL_TYPES}


def compile_loop(spec, layout):
    room = parse_int(spec["room_id"], "room_id")
    layout_id = spec["layout_id"]
    if int(layout["room_id"], 0) != room or layout["layout_id"] != layout_id:
        raise ValueError("Layout-only snapshot does not match the declared room and layout")
    authoring_list = spec.get("object_list", 1)
    if type(authoring_list) is not int or not 0 <= authoring_list <= 1:
        raise ValueError("Lower wall object_list must be 0 or 1 so stairs can follow it")
    floor = rect_union(spec["floor_rects_tile8"])
    loop = _extract_cw_polygon(floor)
    corners, trims = zip(*(corner_at(point, floor, authoring_list) for point in loop))
    pieces = list(corners)
    for i, start in enumerate(loop):
        j = (i + 1) % len(loop)
        pieces.extend(runs_between(start, loop[j], trims[i], trims[j], authoring_list))

    owned = {}
    for piece in pieces:
        for point in rectangle_cells(piece["bounds_tile8"]):
            if point in floor or point in owned:
                raise ValueError(f"Wall return at {point} intersects the floor or another wall")
            owned[point] = piece
    if conflict := owned.keys() & rect_union(spec.get("clear_wall_rects_tile8", [])):
        raise ValueError(f"Wall crosses a declared clear strip at {sorted(conflict)[:8]}")

    # The underlying template's upper plane locates its structural walls.
    # An inherited BG2 wall must have a floor-blocking face on BG2 too.
    blocked = layout_cells(layout, "upper")
    if conflict := floor & blocked:
        raise ValueError(f"Floor crosses underlying layout walls at {sorted(conflict)[:8]}; reshape it or use a different layout")
    allowed_joins = rect_union(spec.get("layout_join_rects_tile8", []))
    inherited = rect_union(spec.get("inherit_wall_rects_tile8", []))
    if inherited - owned.keys() or allowed_joins - owned.keys():
        raise ValueError("Layout joins and inherited walls must lie within the generated wall footprint")
    if inherited - layout_cells(layout, "lower"):
        raise ValueError("An inherited wall must be present on the layout-only lower plane")
    if conflict := (owned.keys() & blocked) - allowed_joins - inherited:
        raise ValueError(f"Wall overlaps the layout at {sorted(conflict)[:8]}; declare the join or reshape it")
    for piece in pieces:
        cells = rectangle_cells(piece["bounds_tile8"])
        if cells & inherited:
            if cells - inherited:
                raise ValueError("Layout inheritance must cover a complete native wall piece")
            piece["inherited"] = True

    stairs = []
    for stair in spec.get("south_stairs_tile8", []):
        x, y = coordinate(stair, "South stair")
        piece = wall_piece(0xF9C, x, y, DEPTH, DEPTH, 2, size=3)
        cells = rectangle_cells(piece["bounds_tile8"])
        if any(pt not in owned or owned[pt].get("inherited") or owned[pt]["object"]["id"] != 0x004
               for pt in cells):
            raise ValueError(f"South stair at {[x, y]} must cut a full four-tile south wall, clear of corners")
        if any(cells & rectangle_cells(other["bounds_tile8"]) for other in stairs):
            raise ValueError("Stair mouths overlap")
        stairs.append(piece)

    return {"room_id": room, "layout_id": layout_id, "floor_loop_tile8": loop,
            "walls": pieces, "stairs": stairs,
            "review_room": spec.get("review_room", False),
            "layout_join_cells": sorted(blocked & allowed_joins),
            "objects": [piece["object"] for piece in pieces + stairs if not piece.get("inherited")]}


def object_key(obj):
    return obj["id"], obj["x"], obj["y"], obj["size"], obj["list"]


def trace_key(obj):
    return (obj["object_id_dec"], obj["object_x"], obj["object_y"], obj["size"], obj["object_layer"])


def verify_loop(loop, objects):
    planned = loop["walls"] + loop["stairs"]
    actual = final_writes(objects)
    by_key = {}
    for index, obj in objects.items():
        by_key.setdefault(trace_key(obj), []).append(index)

    problems, expected = [], {}
    for piece in planned:
        key = object_key(piece["object"])
        bounds = rectangle_cells(piece["bounds_tile8"])
        observed = by_key.get(key, [])
        if piece.get("inherited"):
            index = None
        elif len(observed) != 1:
            index = None
            problems.append({"piece": key, "reason": "expected one native instance", "found": observed})
        else:
            index, = observed
            paint = {(tile["x_tile"], tile["y_tile"]) for tile in objects[index]["tiles"]
                     if tile["layer"] == 1}
            if paint != bounds:
                problems.append({"piece": key, "reason": "unexpected BG2 extent",
                                 "missing": sorted(bounds - paint), "extra": sorted(paint - bounds)})
        expected.update({cell: (index, key) for cell in bounds})

    mismatches = []
    for (x, y), (index, key) in sorted(expected.items()):
        owner = actual.get((1, x, y))
        owner_index = owner[0]["object_index"] if owner else None
        if owner_index != index:
            mismatches.append({"tile8": [x, y], "expected": key,
                               "actual": trace_key(owner[0]) if owner else None})
    stray = []
    if loop.get("review_room"):
        accepted = {object_key(piece["object"]) for piece in loop["walls"] if not piece.get("inherited")}
        other = {object_key(obj) for obj in loop.get("other_wall_objects", [])}
        accepted.update(other)
        for key in sorted(other):
            matches = by_key.get(key, [])
            if len(matches) != 1:
                problems.append({"piece": key, "reason": "expected one separate wall instance", "found": matches})
        stray = [trace_key(obj) for obj in objects.values()
                 if obj["object_id_dec"] in REVIEW_WALL_TYPES and trace_key(obj) not in accepted]
    return {"status": "finding" if problems or mismatches or stray else "passed",
            "checked_bg2_cells": len(expected), "piece_errors": problems, "owner_errors": mismatches,
            "unbound_walls": stray}


def probe_layout(rom, room, z3ed, manifest=None, experimental=False):
    """Read the actual template using a disposable copy with no authored objects."""
    source = rom.read_bytes()
    digest = sha256(source).hexdigest()
    with TemporaryDirectory(prefix="dungeon-wall-layout-") as temporary:
        directory = Path(temporary)
        probe = directory / "layout.sfc"
        probe.write_bytes(source)
        initial = read_z3ed(z3ed, probe, room, "dungeon-describe-room", "--include-relationships")
        edits = []
        for record in initial["objects"]:
            before = {"id": int(record["object_id"], 16), "x": record["x"], "y": record["y"],
                      "size": record["size"], "list": record["object_list"]}
            edits.append({"op": "remove", "index": record["decoded_object_index"], "before": before})
        if edits:
            plan = directory / "layout-plan.json"
            plan.write_text(json.dumps({"version": 1, "room": room, "rom_sha256": digest, "edits": edits}))
            options = [f"--object-plan={plan}", "--write"]
            if manifest is not None:
                options.append(f"--manifest={manifest.resolve()}")
            if experimental:
                options.append("--experimental-page-tile16")
            receipt = read_z3ed(z3ed, probe, room, "dungeon-apply-object-plan", *options)
            if not receipt["verified_reload"]:
                raise ValueError("The layout-only copy did not reopen successfully")
        stripped = read_z3ed(z3ed, probe, room, "dungeon-describe-room", "--include-relationships")
        if stripped.get("objects") or stripped["properties"]["layout"] != initial["properties"]["layout"]:
            raise ValueError("The layout copy still has authored objects or has a different layout")
        if stripped["doors"] != initial["doors"]:
            raise ValueError("The layout probe changed door records")
        result = read_z3ed(z3ed, probe, room, "dungeon-tile-types")
    if rom.read_bytes() != source:
        raise ValueError("Source ROM changed during the layout probe")
    return result | {"layout_probe": {"source_rom_sha256": digest, "objects_after": 0,
                                      "removed_objects": len(edits)}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    compile_cmd = commands.add_parser("compile", help="Derive native runs and returns from a lower floor")
    compile_cmd.add_argument("--spec", type=Path, required=True)
    compile_cmd.add_argument("--layout-tiles", type=Path, required=True)
    check_cmd = commands.add_parser("check", help="Verify the final BG2 painters of a compiled loop")
    check_cmd.add_argument("--loop", type=Path, required=True)
    check_cmd.add_argument("--trace", type=Path, required=True)
    probe_cmd = commands.add_parser("probe-layout", help="Read the selected room with its authored objects stripped")
    probe_cmd.add_argument("--rom", type=Path, required=True)
    probe_cmd.add_argument("--room", type=lambda value: int(value, 0), required=True)
    probe_cmd.add_argument("--z3ed", default="z3ed")
    probe_cmd.add_argument("--manifest", type=Path)
    probe_cmd.add_argument("--experimental-page-tile16", action="store_true")
    for command in (compile_cmd, check_cmd, probe_cmd):
        command.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "probe-layout":
            report = probe_layout(args.rom, args.room, args.z3ed, args.manifest, args.experimental_page_tile16)
        elif args.command == "compile":
            layout_data = args.layout_tiles.read_bytes()
            layout = json.loads(layout_data)
            if layout.get("layout_probe", {}).get("objects_after") != 0:
                raise ValueError("Capture the layout-only snapshot with probe-layout")
            report = compile_loop(json.loads(args.spec.read_text()), layout)
            report["source_rom_sha256"] = layout["layout_probe"]["source_rom_sha256"]
            report["layout_tiles_sha256"] = sha256(layout_data).hexdigest()
        else:
            loop = json.loads(args.loop.read_text())
            trace_sha = sha256(args.trace.read_bytes()).hexdigest()
            objects, room, _, _ = read_trace(args.trace, trace_sha)
            if room != loop["room_id"]:
                raise ValueError("Trace belongs to a different room")
            report = verify_loop(loop, objects) | {"trace_sha256": trace_sha}
        args.out.write_text(json.dumps(report, indent=2) + "\n")
        return int(report.get("status") == "finding")
    except (ValueError, KeyError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except subprocess.CalledProcessError as exc:
        print((exc.stderr or exc.stdout or str(exc)).strip(), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
