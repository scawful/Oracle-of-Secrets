#!/usr/bin/env python3
"""Map a dungeon room's collision, interactions and declared walking gates."""

import argparse
from collections import Counter, deque
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from dungeon_layout_preflight import WALL_OBJECT_IDS, cells, final_writes, read_trace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Agents"))
from scene_director import pathfind

LAYERS = ("upper", "lower")
GRID = pathfind.GRID
CELL = pathfind.CELL
# $07:D7D8 is the US ALTTP underworld attribute jump table (LoROM).
UW_VECTORS = 0x3D7D8
# Separate-layer south stairs occupy a 4×4 Tile8 footprint on both planes.
SEPARATE_LAYER_SOUTH_STAIR = 0xF9C
RECTANGULAR_PIT_MASKS = {0xC2, 0xC3}
DEEP_RIM_CORNERS = {*range(0x118, 0x11C), *range(0xFA2, 0xFA6)}
DEEP_RIM_OBJECTS = {0x07, 0x08, 0x67, 0x68} | DEEP_RIM_CORNERS
INTERACTION_SPRITES = {
    0xA3: ("cart", "Board"),
    0xAF: ("lever", "Strike"),
    0xB0: ("rail_points", "Set with lever"),
}
# Ordinary ranged doors use the dossier's rendered bounds. Fancy exits have
# their own 10×8 stamp. Other special writers need separate qualification.
RANGED_DOORS = {0x00, 0x02, 0x18, 0x1C, 0x1E, 0x2E, 0x36, 0x38, 0x44, 0x48, 0x4A}
FANCY_EXITS = {0x0A, 0x0C}
# Objects that can occupy a doorway even when a collision preview or position
# marker makes it look clear. Do not treat floor paint as a prop.
DOOR_PROPS = {0x38, 0x39, 0x51, 0x52, 0x53, 0x95, 0xBC, 0xBD, 0xDD,
              0x150, 0xE00, 0xF99, 0xFAF, 0xFB1}
INWARD = {"North": (0, 1), "South": (0, -1), "West": (1, 0), "East": (-1, 0)}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_z3ed(z3ed, rom, room, command, *options):
    result = subprocess.run(
        [z3ed, command, f"--room=0x{room:X}", f"--rom={rom}", "--format=json", *options],
        capture_output=True, text=True, check=True,
    )
    return json.loads(result.stdout[result.stdout.index("{"):])


def tile_behaviors(rom):
    """Use the actual ROM handler for floor, pit and solid classification."""
    if len(rom) < UW_VECTORS + 512:
        raise ValueError("ROM is too short for the underworld collision dispatch table")
    vectors = [int.from_bytes(rom[i:i + 2], "little")
               for i in range(UW_VECTORS, UW_VECTORS + 512, 2)]
    if vectors[0] != 0xDC54 or vectors[0x20] != 0xDC8B:
        raise ValueError("Unrecognized underworld collision dispatch for US ALTTP / Oracle")
    kinds = {}
    for attr, vector in enumerate(vectors):
        if vector == 0xDC54:
            kinds[attr] = "rail" if 0xB0 <= attr <= 0xBE or 0xD0 <= attr <= 0xD3 else "floor"
        elif vector == 0xDC8B:
            kinds[attr] = "pit"
        elif 0x70 <= attr <= 0x7F:
            kinds[attr] = "interaction"
        elif pathfind.classify(attr) in ("door", "stairs"):
            kinds[attr] = pathfind.classify(attr)
        elif vector == vectors[1]:
            kinds[attr] = "solid"
        elif attr in pathfind.HAZARD:
            kinds[attr] = "hazard"
        else:
            kinds[attr] = "conditional"
    return kinds


def read_collision(z3ed, rom, room, attributes):
    if attributes:
        raw = attributes.read_bytes()
        if len(raw) != 2 * pathfind.LAYER_SIZE:
            raise ValueError("--attributes requires 8192 bytes, COLMAPA followed by COLMAPB")
        return {layer: raw[i * pathfind.LAYER_SIZE:(i + 1) * pathfind.LAYER_SIZE]
                for i, layer in enumerate(LAYERS)}, {
            "method": "supplied collision snapshot",
            "attributes_sha256": digest(raw),
            "state": "Caller-supplied room state",
        }
    report = read_z3ed(z3ed, rom, room, "dungeon-tile-types", "--layer=both")
    grids = {}
    for layer in report["layers"]:
        rows = [bytes.fromhex(row) for row in layer["rows"]]
        if len(rows) != GRID or any(len(row) != GRID for row in rows):
            raise ValueError("Expected a 64 by 64 attribute grid")
        grids[layer["layer"]] = bytearray(b"".join(rows))
    if set(grids) != set(LAYERS):
        raise ValueError("Both native collision layers must be present")
    if report["has_custom_collision"]:
        with TemporaryDirectory(prefix="oos-route-collision-") as directory:
            out = Path(directory) / "collision.json"
            read_z3ed(z3ed, rom, room, "dungeon-export-custom-collision-json", f"--out={out}")
            custom = json.loads(out.read_text())["rooms"]
        if len(custom) != 1 or int(custom[0]["room_id"], 16) != room:
            raise ValueError("Custom collision export does not match audited room")
        for index, attr in custom[0]["tiles"]:
            plane, position = divmod(index, pathfind.LAYER_SIZE)
            grids[LAYERS[plane]][position] = attr
    return grids, {
        "method": report["model"],
        "state": report["load_state"],
        "custom_tile_types": report["custom_tile_types"],
        "custom_collision_cells": report["custom_collision_cells"],
    }


def room_interactions(dossier):
    """Normalize z3ed records for the map. Positions are room-local pixels."""
    rows = []

    def add(kind, label, action, layer, bounds, **data):
        rows.append({"kind": kind, "label": label, "action": action,
                     "layer": layer, "bounds_px": bounds, **data})

    pot_data = dossier.get("pot_items", {})
    drops = {row["index"]: row["item_id"] for row in pot_data.get("items", [])}
    for slot in pot_data.get("liftables", {}).get("slots", []):
        kind = slot["kind"]
        action = {"hammer_peg": "Hammer", "pot": "Lift or break"}.get(kind, "Inspect")
        add(kind, kind.replace("_", " ").capitalize(), action, slot["plane"],
            [CELL * slot["tile_x"], CELL * slot["tile_y"], 16, 16],
            slot=slot["slot"], item=drops.get(slot.get("drop_index")),
            pairing=slot.get("drop"), slot_available=slot.get("reachable"))
    chests = [obj for obj in dossier.get("objects", [])
              if obj["object_id"] in ("0xF99", "0xFB1")]
    rewards = dossier.get("chests", [])
    for index, chest in enumerate(chests):
        big = chest["object_id"] == "0xFB1"
        # Preserve uncertain bindings when the ROM's chest data and draw list differ.
        reward = rewards[index] if len(chests) == len(rewards) and rewards[index]["is_big_chest"] == big else {}
        add("chest", reward.get("item_name", chest["name"]), "Open with Big Key" if big else "Open",
            "lower" if chest["object_list"] == 1 else "upper",
            [CELL * chest["x"], CELL * chest["y"], 32 if big else 16, 16],
            item=reward.get("item_id"), object_index=chest["stream_index"])
    for stair in dossier.get("staircase_resolution", {}).get("objects", []):
        layer = "lower" if stair["object_list"] == 1 else "upper"
        add("stairs", "Stair", "Traverse", layer,
            [CELL * stair["x"], CELL * stair["y"], 24, 24],
            destination=stair.get("vanilla_destination_room"), resolution=stair["status"])
    for obj in dossier.get("objects", []):
        if int(obj["object_id"], 16) == SEPARATE_LAYER_SOUTH_STAIR:
            add("stairs", "In-room stair", "Change floor", None,
                [CELL * obj["x"], CELL * obj["y"], 4 * CELL, 4 * CELL],
                object_index=obj["stream_index"])
    for door in dossier.get("doors", []):
        bounds = door["bounds_px"]
        add("door", f'{door["direction"]} · {door["type"]}', "Traverse", None,
            [bounds[key] for key in ("x", "y", "width", "height")],
            direction=door["direction"], type_id=door["type_id"])
    for sprite in dossier.get("sprites", []):
        role = INTERACTION_SPRITES.get(int(sprite["sprite_id"], 16))
        if role and sprite["coordinate_space"] == "room_tile16":
            kind, action = role
            add(kind, kind.replace("_", " ").capitalize(), action, LAYERS[sprite["layer"]],
                [16 * sprite["x"], 16 * sprite["y"], 16, 16], subtype=sprite["subtype"])
    return rows


def explore(grid):
    """Label connected 8-pixel-aligned stances using the shared Link footprint."""
    areas = [0] * pathfind.LAYER_SIZE
    component = 0
    allowed = {(x, y) for y in range(GRID) for x in range(GRID) if grid.node_fits(x, y)}
    for seed in sorted(allowed, key=lambda xy: (xy[1], xy[0])):
        if seed not in allowed:
            continue
        component += 1
        frontier = deque([seed])
        allowed.remove(seed)
        while frontier:
            x, y = frontier.popleft()
            areas[y * GRID + x] = component
            for node in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if node in allowed:
                    allowed.remove(node)
                    frontier.append(node)
    return areas


def interaction_approaches(interaction, areas):
    """Find stances within one Tile8 of the object bounds on each relevant plane."""
    x, y, width, height = interaction["bounds_px"]
    result = {}
    for layer in LAYERS:
        if interaction["layer"] not in (None, layer):
            continue
        nearby = set()
        for col in range(max(0, x // CELL - 3), min(GRID, (x + width) // CELL + 2)):
            for row in range(max(0, y // CELL - 3), min(GRID, (y + height) // CELL + 2)):
                left, top = col * CELL, row * CELL
                dx = max(x - (left + 16), left - (x + width), 0)
                dy = max(y - (top + 16), top - (y + height), 0)
                area = areas[layer][row * GRID + col]
                if dx + dy <= CELL and area:
                    nearby.add(area)
        result[layer] = sorted(nearby)
    return result


def check_route(check, grids, areas, preview_incomplete=False):
    layer = check["layer"]
    if type(check["expect_walk"]) is not bool:
        raise ValueError("Route expect_walk must be true or false")
    grid = grids[layer]
    endpoints = [tuple(check[key]) for key in ("from_px", "to_px")]
    if any(len(pos) != 2 or any(type(v) is not int or not 0 <= v < 512 for v in pos)
           for pos in endpoints):
        raise ValueError("Route endpoints must be [x,y] room-local pixel coordinates")
    nodes = [grid.snap(*pos) if grid.link_fits(*pos) else None for pos in endpoints]
    if None in nodes:
        return {**check, "status": "unresolved_endpoint", "path_px": []}
    # Snap only when the original stance can reach the grid along cardinal steps.
    for pos, node in zip(endpoints, nodes):
        x, y = pos
        nx, ny = pathfind.node_to_link(*node)
        if not (grid.link_fits(nx, y) or grid.link_fits(x, ny)):
            return {**check, "status": "unresolved_endpoint", "path_px": []}
    origin, destination = [areas[layer][y * GRID + x] for x, y in nodes]
    if origin != destination:
        status = "no_walk_route" if check["expect_walk"] else "walk_gate_holds"
        if preview_incomplete:
            status = "unverified_no_path"
        return {**check, "status": status, "from_area": origin, "to_area": destination, "path_px": []}
    start, goal = nodes
    sampled = pathfind._astar(grid, start, goal, transitions=False, turn_cost=4)
    path = [pathfind.node_to_link(*point) for point in [start, *pathfind._corners(sampled)]]
    status = "walk_route" if check["expect_walk"] else "unexpected_walk_access"
    return {**check, "status": status, "from_area": origin, "to_area": destination,
            "path_px": path}


def rectangle_cells(rect):
    if (len(rect) != 4 or any(type(v) is not int for v in rect)
            or not (0 <= rect[0] < rect[2] <= GRID and 0 <= rect[1] < rect[3] <= GRID)):
        raise ValueError("Pit mask bounds must be [left, top, right, bottom] in Tile8, with exclusive ends")
    left, top, right, bottom = rect
    return {(x, y) for y in range(top, bottom) for x in range(left, right)}


def rim_cells(points):
    """Rasterize a simple closed cardinal loop in Tile8 coordinates."""
    if (len(points) < 4 or any(len(point) != 2 or any(
            type(v) is not int or not 0 <= v < GRID for v in point) for point in points)):
        raise ValueError("Rim loop needs at least four Tile8 vertices")
    cells = set()
    for (x, y), (nx, ny) in zip(points, points[1:] + points[:1]):
        if (x == nx) == (y == ny):
            raise ValueError("Rim edges must be nonzero and cardinal")
        distance = abs(nx - x) + abs(ny - y)
        dx, dy = (nx - x) // distance, (ny - y) // distance
        edge = {(x + dx * step, y + dy * step) for step in range(distance)}
        if edge & cells:
            raise ValueError("Rim loop overlaps or crosses itself")
        cells.update(edge)
    return cells


def oriented_rim_corners(vertices):
    """Derive the native deep corner family and facing from the closed cut."""
    area2 = sum(x * ny - nx * y for (x, y), (nx, ny) in
                zip(vertices, vertices[1:] + vertices[:1]))
    if not area2:
        raise ValueError("Oriented rim needs a nonzero enclosed area")
    winding = 1 if area2 > 0 else -1
    result = {}
    for index, (x, y) in enumerate(vertices):
        px, py = vertices[index - 1]
        nx, ny = vertices[(index + 1) % len(vertices)]
        turn = (x - px) * (ny - y) - (y - py) * (nx - x)
        if not turn:
            raise ValueError("Oriented rim vertices must be turns")
        # With a convex pit corner, the two incident edges enclose the
        # opening. With a concave pit corner, they enclose solid rock.
        encloses_pit = turn * winding > 0
        solid_x, solid_y = px + nx - 2 * x, py + ny - 2 * y
        if encloses_pit:
            solid_x, solid_y = -solid_x, -solid_y
        facing = 2 * (solid_x > 0) + (solid_y > 0)
        result[(x, y)] = (0x118 if encloses_pit else 0xFA2) + facing
    return result


def check_rim(check, owners, objects=None):
    vertices = check["rim_loop_tile8"]
    loop = rim_cells(vertices)
    corners = {tuple(point) for point in vertices}
    ports = {}
    for port in check.get("rim_ports", []):
        points = rectangle_cells(port["bounds_tile8"])
        if points & ports.keys() or not points <= loop:
            raise ValueError("Rim ports must be disjoint parts of the declared loop")
        ports.update(dict.fromkeys(points, {int(value, 0) for value in port["object_ids"]}))
    gaps = sorted(point for point in loop if owners.get((0, *point)) not in
                  ports.get(point, DEEP_RIM_CORNERS if point in corners else DEEP_RIM_OBJECTS))
    result = dict(rim_cells=len(loop), rim_gap_tile8=gaps,
                  rim_gap_owners=[owners.get((0, *point)) for point in gaps])
    if check.get("verify_rim_orientation"):
        placements = {}
        for obj in (objects or {}).values():
            if obj["object_id_dec"] in DEEP_RIM_CORNERS and any(
                    tile["layer"] == 0 for tile in obj["tiles"]):
                point = (obj["object_x"], obj["object_y"])
                placements.setdefault(point, []).append(obj["object_id_dec"])
        issues = []
        for point, expected in oriented_rim_corners(vertices).items():
            placed = placements.get(point, [])
            visible = owners.get((0, *point))
            if placed != [expected] or (point not in ports and visible != expected):
                issues.append(dict(tile8=point, expected_object_id=expected,
                                   placed_object_ids=placed, visible_object_id=visible))
        result.update(rim_orientation_issues=issues,
                      rim_orientation_tile8=[issue["tile8"] for issue in issues])
    return result


def check_wall_contact(check, attrs, kinds):
    """Check the layout wall face and the terrain immediately beside it."""
    x, y = check["wall_tile8"]
    length = check["length"]
    dx, dy = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}[
        check["floor_side"]]
    if any(type(v) is not int for v in (x, y, length)) or not 0 < length <= GRID:
        raise ValueError("Wall contact requires an integer anchor and positive Tile8 length")
    walls = [(x + abs(dy) * i, y + abs(dx) * i) for i in range(length)]
    adjacent = [(col + dx, row + dy) for col, row in walls]
    if any(not (0 <= col < GRID and 0 <= row < GRID) for col, row in walls + adjacent):
        raise ValueError("Wall contact extends beyond the room")
    allowed = {"walkable": {"floor", "rail"}, "pit": {"pit"}}.get(
        check.get("adjacent", "walkable"))
    if allowed is None:
        raise ValueError("Wall contact adjacent terrain must be walkable or pit")
    grid = attrs[check["layer"]]
    mismatches = [cell for cells, expected in ((walls, {"solid"}), (adjacent, allowed))
                  for cell in cells if kinds[grid[cell[1] * GRID + cell[0]]] not in expected]
    return {**check, "wall_cells": walls, "adjacent_cells": adjacent, "mismatch_tile8": mismatches,
            "status": "finding" if mismatches else "passed"}


def check_door_access(check, doors, grids):
    """Check a straight body-width approach to an authored doorway."""
    index = check["door_index"]
    door = next((door for door in doors if door["index"] == index), None)
    if door is None:
        raise ValueError(f"Door {index} from the access intent is missing")
    if [door["tile_x"], door["tile_y"]] != check["door_tile8"]:
        raise ValueError(f"Door {index} anchor differs from the door access intent")
    start, end = (tuple(check[key]) for key in ("from_px", "to_px"))
    if any(len(point) != 2 or any(type(v) is not int or not 0 <= v < 512 for v in point)
           for point in (start, end)):
        raise ValueError("Door access endpoints must be room-local pixel coordinates")
    bounds = door["bounds_px"]
    left, top = bounds["x"], bounds["y"]
    right, bottom = left + bounds["width"], top + bounds["height"]
    x, y = end
    direction = door["direction"]
    if direction in ("North", "South"):
        aligned = left <= x and x + 16 <= right and start[0] == x
        gap = y + 8 - bottom if direction == "North" else top - (y + 24)
        aligned &= start[1] > y if direction == "North" else start[1] < y
    else:
        aligned = top <= y + 8 and y + 24 <= bottom and start[1] == y
        gap = x - right if direction == "West" else left - (x + 16)
        aligned &= start[0] > x if direction == "West" else start[0] < x
    if not aligned or not 0 <= gap <= CELL:
        raise ValueError(f"Door {index} access must end within one tile of its interior mouth")
    grid = grids[check["layer"]]
    poses = [(px, py) for py in range(min(start[1], y), max(start[1], y) + 1)
             for px in range(min(start[0], x), max(start[0], x) + 1)]
    blockers = sorted({cell for px, py in poses if not grid.link_fits(px, py)
                       for cell in pathfind.link_cells(px, py) if grid.kind(*cell) != "floor"})
    return {**check, "door_direction": direction, "blocked_tile8": blockers,
            "status": "passed" if not blockers else "finding"}


def inner_door(door):
    return (door["position"] >= 6) == (door["direction"] in ("North", "West"))


def door_faces(door, rom):
    """Yield the primary stamp and any automatically drawn middle partner."""
    direction, slot = door["direction"], door["position"]
    kind = int(door["type_id"], 16)
    if kind in FANCY_EXITS and direction == "South":
        yield direction, (door["tile_x"] - 3, door["tile_y"] - 4, 10, 8), False
    elif kind in RANGED_DOORS:
        bounds = door["bounds_px"]
        yield direction, tuple(bounds[key] // CELL for key in ("x", "y", "width", "height")), False
        # Native north/west middle door routines draw the opposite face
        # using the adjacent SouthMiddle/EastMiddle table at slot - 6.
        if 6 <= slot < 12 and direction in ("North", "West"):
            base, partner = (0x1996, "South") if direction == "North" else (0x19C6, "East")
            entry = base + 2 * (slot - 6)
            y, x = divmod(int.from_bytes(rom[entry:entry + 2], "little") // 2, GRID)
            box = (x, y + 1, 4, 3) if partner == "South" else (x + 1, y, 3, 4)
            yield partner, box, True


def inspect_door_props(doors, owners, rom):
    """Screen actual prop paint in each frame and the first two approach rows."""
    results = []
    for door in doors:
        for direction, box, partner in door_faces(door, rom):
            x, y, width, height = box
            dx, dy = INWARD[direction]
            frame = {(col, row) for col in range(x, x + width) for row in range(y, y + height)}
            # Follow the central two Tile8 cells into the playable side.
            cx = x + (width - 2) // 2 if dy else x + (width - 1 if dx > 0 else 0)
            cy = y + (height - 2) // 2 if dx else y + (height - 1 if dy > 0 else 0)
            apron = {(cx + abs(dy) * across + dx * depth,
                      cy + abs(dx) * across + dy * depth)
                     for across in range(2) for depth in (1, 2)}
            contacts = []
            for col, row in sorted(frame | apron, key=lambda pos: (pos[1], pos[0])):
                for bg in (0, 1):
                    write = owners.get((bg, col, row))
                    if write is None:
                        continue
                    obj, _ = write
                    object_id = obj["object_id_dec"]
                    if object_id in DOOR_PROPS:
                        contacts.append(dict(tile8=[col, row], bg=bg,
                                             object_id=f"0x{object_id:03X}",
                                             object_index=obj["object_index"],
                                             anchor_tile8=[obj["object_x"], obj["object_y"]]))
            results.append(dict(door_index=door["index"], type_id=door["type_id"],
                                direction=direction, partner=partner, frame_tile8=list(box),
                                contacts=contacts, status="finding" if contacts else "passed"))
    return results


def check_wall_join(check, objects, owners):
    """Measure the shared edge of two named wall pieces on one physical BG."""
    bg = check["bg"]
    side = check["first_side"]
    dx, dy = {name.lower(): (-x, -y) for name, (x, y) in INWARD.items()}[side]
    minimum = check["min_tile8"]
    if type(bg) is not int or bg not in (0, 1) or type(minimum) is not int or not 1 <= minimum <= GRID:
        raise ValueError("Wall join needs a physical BG (0/1) and a positive minimum edge length")
    footprints = []
    missing = []
    for role in ("first", "second"):
        member = check[role]
        object_id = int(member["object_id"], 0)
        if object_id not in WALL_OBJECT_IDS:
            raise ValueError("Wall join member must be a wall or corner")
        matched = [obj for obj in objects.values()
                   if obj["object_id_dec"] == object_id and
                   [obj["object_x"], obj["object_y"]] == member["anchor_tile8"] and
                   obj["object_layer"] == member["list"]]
        if len(matched) != 1:
            footprints.append(set())
            missing.append(role)
            continue
        obj, = matched
        footprints.append({(x, y) for plane, x, y in cells(obj) if plane == bg and
                           (plane, x, y) in owners and owners[(plane, x, y)][0] is obj})
    first, second = footprints
    edge = {(x, y) for x, y in first if (x + dx, y + dy) not in first}
    attached = {(x, y) for x, y in edge if (x + dx, y + dy) in second}
    # Require a continuous run. Two disconnected single-cell touches cannot
    # satisfy a two-cell join.
    longest = 0
    for x, y in attached:
        length = 0
        while (x, y) in attached:
            length += 1
            x, y = x + abs(dy), y + abs(dx)
        longest = max(longest, length)
    return {**check, "joined_tile8": sorted(attached), "missing_members": missing,
            "longest_join": longest, "status": "passed" if longest >= minimum else "finding"}


def inspect_construction(dossier, objects, rom, intent):
    owners = final_writes(objects)
    doors = dossier.get("doors", [])
    faces = inspect_door_props(doors, owners, rom)
    layout = dossier["properties"]["layout"]
    expected = intent.get("expect_layout")
    remaining_inner = [door["index"] for door in doors if inner_door(door)]
    bad_layout = (expected is not None and layout != expected) or (
        intent.get("outer_doors_only", False) and bool(remaining_inner))
    return dict(layout_id=layout, expected_layout=expected, inner_doors=remaining_inner,
                layout_status="finding" if bad_layout else "passed",
                door_faces=faces,
                unqualified_doors=[door["index"] for door in doors
                                  if not any(face["door_index"] == door["index"] for face in faces)],
                wall_joins=[check_wall_join(check, objects, owners)
                            for check in intent.get("wall_joins", [])])


def check_pit_mask(check, upper, kinds, painted, bed=()):
    bounds = rectangle_cells(check["bounds_tile8"])
    allowed = set().union(*(rectangle_cells(rect)
                            for rect in check.get("allow_overdraw_tile8", [])))
    if not allowed <= bounds:
        raise ValueError("Allowed pit mask overdraw must lie inside the check bounds")
    required = {(x, y) for x, y in bounds if kinds[upper[y * GRID + x]] == "pit"}
    coverage = painted & bounds
    missing = required - coverage
    overdraw = coverage - required - allowed
    bed_gaps = required.difference(bed) if check.get("bed_object_ids") else set()
    return {**check, "required_cells": len(required), "painted_cells": len(coverage),
            "missing_tile8": sorted(missing), "overdraw_tile8": sorted(overdraw),
            "bed_gap_tile8": sorted(bed_gaps),
            "status": "passed" if required and not (missing or overdraw or bed_gaps) else "finding"}


def check_walk_surface(check, upper, lower, kinds, owners):
    """Test the last drawn material on lower walkable cells exposed by the pit."""
    material_ids = {int(value, 0) for value in check["walk_surface_ids"]}
    cells = {(x, y) for x, y in rectangle_cells(check["bounds_tile8"])
             if kinds[upper[y * GRID + x]] == "pit"
             and kinds[lower[y * GRID + x]] == "floor"}
    missing = sorted(point for point in cells if owners.get((1, *point)) not in material_ids)
    return dict(walk_surface_cells=len(cells), walk_surface_gap_tile8=missing,
                walk_surface_gap_owners=[owners.get((1, *point)) for point in missing])


def room_paint(z3ed, rom, room, project_context):
    """Read a fresh room-bound trace of ordinary native object writes."""
    with TemporaryDirectory(prefix="oos-room-paint-") as directory:
        path = Path(directory) / "paint.json"
        options = [f"--project-context={project_context.resolve()}"] if project_context else []
        read_z3ed(z3ed, rom, room, "dungeon-object-validate", f"--trace-out={path}", *options)
        objects, trace_room, _, trace_sha = read_trace(path, digest(path.read_bytes()))
    if trace_room != room:
        raise ValueError("Object paint trace is bound to a different room")
    return objects, trace_sha


def inspect_pit_masks(objects, trace_sha, checks, upper, lower, kinds):
    painted = {(tile["x_tile"], tile["y_tile"]) for obj in objects.values()
               if obj["object_id_dec"] in RECTANGULAR_PIT_MASKS
               for tile in obj["tiles"] if tile["layer"] == 0}
    results = []
    owners = {key: obj["object_id_dec"] for key, (obj, _) in final_writes(objects).items()} if any(
        check.get("rim_loop_tile8") or check.get("walk_surface_ids") for check in checks) else {}
    for check in checks:
        bed_ids = {int(value, 0) for value in check.get("bed_object_ids", [])}
        bed = {(tile["x_tile"], tile["y_tile"]) for obj in objects.values()
               if obj["object_id_dec"] in bed_ids
               for tile in obj["tiles"] if tile["layer"] == 1}
        result = check_pit_mask(check, upper, kinds, painted, bed) | {"trace_sha256": trace_sha}
        if check.get("rim_loop_tile8"):
            result.update(check_rim(check, owners, objects))
            if result["rim_gap_tile8"] or result.get("rim_orientation_issues"):
                result["status"] = "finding"
        if check.get("walk_surface_ids"):
            result.update(check_walk_surface(check, upper, lower, kinds, owners))
            if not result["walk_surface_cells"] or result["walk_surface_gap_tile8"]:
                result["status"] = "finding"
        results.append(result)
    return results


def audit(rom, room, z3ed, intent, attributes, project_context=None, check_construction=False):
    raw_rom = rom.read_bytes()
    body = raw_rom
    if len(body) % 0x8000 == 512:
        body = body[512:]
    kinds = tile_behaviors(body)
    options = ["--include-objects", "--include-relationships", "--include-staircase-resolution"]
    if project_context:
        options.append(f"--project-context={project_context.resolve()}")
    dossier = read_z3ed(z3ed, rom, room, "dungeon-describe-room", *options)
    rom_sha = digest(body)
    if dossier["inspection"]["rom_body_sha256"] != rom_sha:
        raise ValueError("Room inspection is bound to a different ROM body")
    attrs, collision = read_collision(z3ed, rom, room, attributes)
    if intent and (intent["schema_version"] != 1 or int(intent["room_id"], 0) != room):
        raise ValueError("Intent schema or room ID does not match")
    check_construction = check_construction or any(
        key in intent for key in ("expect_layout", "outer_doors_only", "wall_joins"))
    interactions = room_interactions(dossier)
    # Normal walking admits only no-op handlers. Keep automatic transitions and
    # unknown behavior outside the foot graph, even if they share a background.
    grids = {layer: pathfind.Grid(bytes(0 if kinds[a] in ("floor", "rail") else 1
                                      for a in attrs[layer])) for layer in LAYERS}
    areas = {layer: explore(grid) for layer, grid in grids.items()}
    for interaction in interactions:
        interaction["nearby_areas"] = interaction_approaches(interaction, areas)
    preview_incomplete = "unrecognized" in collision.get("custom_tile_types", "")
    checks = [check_route(check, grids, areas, preview_incomplete)
              for check in intent.get("routes", [])]
    door_access = [check_door_access(check, dossier.get("doors", []), grids)
                   for check in intent.get("door_access", [])]
    wall_contacts = [check_wall_contact(check, attrs, kinds) for check in intent.get("wall_contacts", [])]
    pit_masks = []
    construction = {}
    if intent.get("pit_masks") or check_construction:
        objects, trace_sha = room_paint(z3ed, rom, room, project_context)
    if intent.get("pit_masks"):
        pit_masks = inspect_pit_masks(objects, trace_sha, intent["pit_masks"],
                                      attrs["upper"], attrs["lower"], kinds)
    if check_construction:
        construction["construction"] = inspect_construction(dossier, objects, body, intent) | {
            "trace_sha256": trace_sha,
        }
    if rom.read_bytes() != raw_rom:
        raise ValueError("ROM changed during inspection. Retry against a stable copy")
    return {
        "room": f"0x{room:03X}", "room_name": dossier["room_name"], "rom_sha256": rom_sha,
        "project_context": dossier["inspection"].get("project_context"),
        "collision": collision, "model": "Same-plane walking over 16×16 Link footprint at 8-pixel stances",
        "layers": {layer: {"attributes": list(attrs[layer]), "areas": areas[layer],
                           "area_sizes": dict(Counter(i for i in areas[layer] if i))}
                   for layer in LAYERS},
        "tile_kinds": kinds, "interactions": interactions, "routes": checks,
        "pit_masks": pit_masks, "door_access": door_access, "wall_contacts": wall_contacts,
        **construction,
        "limits": [
            "Geometry model. Mapped areas can include padding outside the room.",
            "Interaction markers show nearby walking areas. Effects, drops and transitions are not simulated.",
            "Cart movement, enemy motion, dynamic tile changes and sub-tile routes require separate evidence.",
        ] + (["Mask coverage uses renderer tile writes. Check final draw order, hardware priority and occlusion in a native frame."]
             if pit_masks else []) +
            (["Door contacts show ordinary object paint in the native frame or its approach. "
              "Confirm priority, actual occlusion and open/closed behavior in the room. "
              "Wall joins measure only the declared pieces on the selected physical BG."]
             if construction else []),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", required=True, type=Path)
    parser.add_argument("--room", required=True, type=lambda text: int(text, 16))
    parser.add_argument("--intent", type=Path, help="Optional room layout and route intent JSON")
    parser.add_argument("--attributes", type=Path, help="Optional binary snapshot of both collision maps")
    parser.add_argument("--check-construction", action="store_true",
                        help="Screen door frames and approaches for object paint and measure declared wall joins")
    parser.add_argument("--project-context", type=Path, help="Optional Yaze project descriptor for room metadata")
    parser.add_argument("--z3ed", default="z3ed")
    parser.add_argument("--json", type=Path, help="Write machine-readable report")
    parser.add_argument("--html", type=Path, help="Write a standalone interactive map")
    parser.add_argument("--fail-on-findings", action="store_true", help="Exit 1 on an unexpected or unresolved route")
    args = parser.parse_args(argv)
    try:
        inputs = [path.resolve() for path in (args.rom, args.intent, args.attributes, args.project_context) if path]
        outputs = [path.resolve() for path in (args.json, args.html) if path]
        if set(inputs) & set(outputs) or len(set(outputs)) != len(outputs) or any(
            output.exists() and source.exists() and output.samefile(source)
            for source in inputs for output in outputs
        ):
            raise ValueError("Report outputs must be separate from inputs and one another")
        intent = json.loads(args.intent.read_text()) if args.intent else {}
        report = audit(args.rom.resolve(), args.room, args.z3ed, intent, args.attributes,
                       args.project_context, args.check_construction)
        if args.html:
            template = Path(__file__).with_name("dungeon_route_map.html").read_text()
            payload = json.dumps(report, separators=(",", ":")).replace("<", r"\u003c")
            args.html.write_text(template.replace("/*AUDIT_DATA*/", payload), encoding="utf-8")
        if args.json:
            args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        if not outputs:
            print(json.dumps(report, indent=2))
        findings = {"unexpected_walk_access", "no_walk_route", "unresolved_endpoint",
                    "unverified_no_path"}
        failed = any(r["status"] in findings for r in report["routes"]) or any(
            r["status"] == "finding" for r in report["pit_masks"] + report["door_access"] + report["wall_contacts"])
        if "construction" in report:
            construction = report["construction"]
            failed |= construction["layout_status"] == "finding" or any(
                row["status"] == "finding" for row in construction["door_faces"] + construction["wall_joins"])
        return int(args.fail_on_findings and failed)
    except subprocess.CalledProcessError as error:
        print(f"Room inspection failed ({error.returncode}): {error.stderr.strip()}", file=sys.stderr)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        print(f"Dungeon route audit: {error}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
