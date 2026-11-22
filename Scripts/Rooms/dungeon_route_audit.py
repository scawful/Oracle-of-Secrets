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
RAIL_ATTRS = frozenset((*range(0xB0, 0xBF), *range(0xD0, 0xD4)))
# In vanilla ALTTP, $B0-$BD point to TileBehavior_Pit while $BE and $D0-$D3 are Nothing.
VANILLA_PIT_RAILS = frozenset(range(0xB0, 0xBE))
LIFTABLE_ATTRS = frozenset((*range(0x50, 0x57), *range(0x70, 0x80)))
GATE_CATEGORIES = (
    ("crystal_peg", frozenset({0x67})),
    ("crumble_bridge", frozenset({0x0C})),
    ("minish_tile", frozenset({0x64, 0x65})),
    ("one_way_ledge", frozenset(range(0x28, 0x30))),
    ("water_ice_or_terrain", frozenset({0x08, 0x09, 0x0E, 0x0F, 0x40, 0x48, 0x4A, *range(0x68, 0x6C)})),
    ("stairs_transition", frozenset(pathfind.STAIRS)),
    ("door_apron", frozenset(pathfind.DOOR)),
)
ALL_GATE_ATTRS = frozenset().union(*(attrs for _, attrs in GATE_CATEGORIES))
# Key, shutter, eye, dash, bombable, exploding, and curtain doors can be closed on static loads.
GATED_DOOR_TYPES = frozenset({*range(0x18, 0x34, 2), *range(0x34, 0x46, 2), 0x48, 0x4A})
SMALL_KEY_DOOR = 0x1C
PERSISTENT_DOOR_SLOTS = 4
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


def strip_smc_header(raw_rom):
    return raw_rom[512:] if len(raw_rom) % 0x8000 == 512 else raw_rom


def read_z3ed(z3ed, rom, room, command, *options):
    result = subprocess.run(
        [z3ed, command, f"--room=0x{room:X}", f"--rom={rom}", "--format=json", *options],
        capture_output=True, text=True, check=True,
    )
    return json.loads(result.stdout[result.stdout.index("{"):])


def inspect_tile_dispatch(rom):
    """Inspect $07:D7D8 handlers, accepting valid custom bank-$07 hooks cleanly."""
    if len(rom) < UW_VECTORS + 512:
        raise ValueError("ROM is too short for the underworld collision dispatch table")
    vectors = [int.from_bytes(rom[i:i + 2], "little")
               for i in range(UW_VECTORS, UW_VECTORS + 512, 2)]
    floor_vector = vectors[0]
    solid_vector = vectors[1]
    pit_vector = vectors[0x20]
    if (floor_vector < 0x8000 or pit_vector < 0x8000
            or floor_vector == pit_vector or solid_vector in (floor_vector, pit_vector)):
        raise ValueError("Unrecognized underworld collision dispatch for US ALTTP / Oracle")
    kinds = {}
    custom_vectors = {}
    for attr, vector in enumerate(vectors):
        if vector == floor_vector:
            kinds[attr] = "rail" if attr in RAIL_ATTRS else "floor"
        elif vector == pit_vector:
            kinds[attr] = "pit"
        elif 0x70 <= attr <= 0x7F:
            kinds[attr] = "interaction"
        elif pathfind.classify(attr) in ("door", "stairs"):
            kinds[attr] = pathfind.classify(attr)
        elif vector == solid_vector:
            kinds[attr] = "solid"
        elif attr in RAIL_ATTRS:
            # Custom non-pit bank-$07 hook on a rail tile (e.g. directional/spur handler).
            kinds[attr] = "conditional"
        elif attr in pathfind.HAZARD:
            kinds[attr] = "conditional" if vector >= 0xF000 else "hazard"
        else:
            kinds[attr] = "conditional"

        is_custom_base = (attr == 0 and vector != 0xDC54) or (attr == 0x20 and vector != 0xDC8B)
        is_patched_rail = attr in VANILLA_PIT_RAILS and vector != pit_vector
        if is_custom_base or is_patched_rail or vector >= 0xF000:
            custom_vectors[f"0x{attr:02X}"] = {"vector": f"0x{vector:04X}", "kind": kinds[attr]}

    meta = {
        "table_snes": "$07:D7D8",
        "floor_vector": f"0x{floor_vector:04X}",
        "solid_vector": f"0x{solid_vector:04X}",
        "pit_vector": f"0x{pit_vector:04X}",
        "custom_base_vectors": {
            key: val for key, val in (
                ("0x00", None if floor_vector == 0xDC54 else f"0x{floor_vector:04X}"),
                ("0x20", None if pit_vector == 0xDC8B else f"0x{pit_vector:04X}"),
            ) if val is not None
        },
        "custom_vectors": custom_vectors,
        "has_compiled_hooks": bool(custom_vectors),
    }
    return kinds, meta


def tile_behaviors(rom):
    """Use the actual ROM handler for floor, pit and solid classification."""
    return inspect_tile_dispatch(rom)[0]


def export_all_custom_collision(z3ed, rom):
    """Export all rooms' custom collision overlays once for batch runs."""
    with TemporaryDirectory(prefix="oos-route-collision-all-") as directory:
        out = Path(directory) / "collision_all.json"
        result = subprocess.run(
            [z3ed, "dungeon-export-custom-collision-json", f"--rom={rom}", f"--out={out}", "--format=json"],
            capture_output=True, text=True, check=True,
        )
        _ = result.stdout
        rooms = json.loads(out.read_text()).get("rooms", [])
    return {int(entry["room_id"], 16): entry["tiles"] for entry in rooms}


def read_collision(z3ed, rom, room, attributes, compiled_rom=None, custom_collision_cache=None):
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
    target_rom = compiled_rom or rom
    report = read_z3ed(z3ed, target_rom, room, "dungeon-tile-types", "--layer=both")
    grids = {}
    for layer in report["layers"]:
        rows = [bytes.fromhex(row) for row in layer["rows"]]
        if len(rows) != GRID or any(len(row) != GRID for row in rows):
            raise ValueError("Expected a 64 by 64 attribute grid")
        grids[layer["layer"]] = bytearray(b"".join(rows))
    if set(grids) != set(LAYERS):
        raise ValueError("Both native collision layers must be present")
    if report["has_custom_collision"]:
        if custom_collision_cache is not None:
            tiles = custom_collision_cache.get(room)
            if tiles is None:
                raise ValueError("Custom collision cache is missing the audited room")
        else:
            with TemporaryDirectory(prefix="oos-route-collision-") as directory:
                out = Path(directory) / "collision.json"
                read_z3ed(z3ed, target_rom, room, "dungeon-export-custom-collision-json", f"--out={out}")
                custom = json.loads(out.read_text())["rooms"]
            if len(custom) != 1 or int(custom[0]["room_id"], 16) != room:
                raise ValueError("Custom collision export does not match audited room")
            tiles = custom[0]["tiles"]
        for index, attr in tiles:
            plane, position = divmod(index, pathfind.LAYER_SIZE)
            grids[LAYERS[plane]][position] = attr
    meta = {
        "method": report["model"],
        "state": report["load_state"],
        "custom_tile_types": report["custom_tile_types"],
        "custom_collision_cells": report["custom_collision_cells"],
    }
    if compiled_rom is not None:
        meta["source_rom"] = str(compiled_rom)
    return grids, meta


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
            direction=door["direction"], type_id=door["type_id"],
            door_index=door.get("index"), door_tile8=[door["tile_x"], door["tile_y"]])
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
        raise ValueError("Bounds must be [left, top, right, bottom] in Tile8, with exclusive ends")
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
    # The loader preserves $F000 of room state and sets $0F00 on entry
    # ($01:B807–$01:B811). Slots 4–7 therefore arrive open.
    key_slots = [
        dict(door_index=door["index"], direction=door["direction"],
             tile8=[door["tile_x"], door["tile_y"]],
             status="passed" if door["index"] < PERSISTENT_DOOR_SLOTS else "finding")
        for door in doors if int(door["type_id"], 16) == SMALL_KEY_DOOR
    ]
    return dict(layout_id=layout, expected_layout=expected, inner_doors=remaining_inner,
                layout_status="finding" if bad_layout else "passed",
                door_faces=faces,
                key_door_slots=key_slots,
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


def check_terrain_region(check, attrs, kinds, owners):
    """Check a declared surface or hazard independently of a pit reveal mask."""
    expected = check["kind"]
    if expected not in ("floor", "pit", "solid"):
        raise ValueError("Terrain region kind must be floor, pit, or solid")
    cells = sorted(rectangle_cells(check["bounds_tile8"]))
    attributes = attrs[check["layer"]]
    collision = []
    for x, y in cells:
        attribute = attributes[y * GRID + x]
        if kinds[attribute] != expected:
            collision.append({"tile8": [x, y], "attribute": attribute, "kind": kinds[attribute]})

    draw = []
    if "paint" in check:
        paint = check["paint"]
        background = {"BG1": 0, "BG2": 1}[paint["background"]]
        allowed = {int(oid, 0) for oid in paint["object_ids"]}
        if not allowed:
            raise ValueError("Terrain region paint requires at least one object ID")
        for x, y in cells:
            owner = owners.get((background, x, y))
            visible = owner[0]["object_id_dec"] if owner else None
            if visible not in allowed:
                draw.append({"tile8": [x, y], "object_id": visible})

    return {**check, "cell_count": len(cells), "collision_mismatches": collision,
            "paint_mismatches": draw, "status": "finding" if collision or draw else "passed"}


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


def _nearby_seed_nodes(bounds_px, grid):
    x, y, width, height = bounds_px
    seeds = []
    for col in range(max(0, x // CELL - 3), min(GRID, (x + width) // CELL + 2)):
        for row in range(max(0, y // CELL - 3), min(GRID, (y + height) // CELL + 2)):
            left, top = col * CELL, row * CELL
            dx = max(x - (left + 16), left - (x + width), 0)
            dy = max(y - (top + 16), top - (y + height), 0)
            if dx + dy <= CELL and grid.node_fits(col, row):
                seeds.append((col, row))
    return seeds


def _relaxed_reach_from_walkable(bounds_px, attrs_layer, kinds, base_areas, extra_attrs):
    grid = pathfind.Grid(bytes(
        0 if (kinds[a] in ("floor", "rail") or a in extra_attrs) else 1
        for a in attrs_layer
    ))
    seeds = _nearby_seed_nodes(bounds_px, grid)
    if not seeds:
        return None
    frontier = deque(seeds)
    visited = set(seeds)
    touched_attrs = set()
    while frontier:
        col, row = frontier.popleft()
        if base_areas[row * GRID + col]:
            return sorted(touched_attrs)
        lx, ly = pathfind.node_to_link(col, row)
        for cx, cy in pathfind.link_cells(lx, ly):
            attr = attrs_layer[cy * GRID + cx]
            if attr in extra_attrs:
                touched_attrs.add(attr)
        for ncol, nrow in ((col - 1, row), (col + 1, row), (col, row - 1), (col, row + 1)):
            if (ncol, nrow) not in visited and grid.node_fits(ncol, nrow):
                visited.add((ncol, nrow))
                frontier.append((ncol, nrow))
    return None


def _door_baseline_check(door, grids, areas, attrs, kinds):
    bounds = door["bounds_px"]
    left, top = bounds["x"], bounds["y"]
    right, bottom = left + bounds["width"], top + bounds["height"]
    direction = door["direction"]
    type_id = int(door["type_id"], 0) if isinstance(door["type_id"], str) else int(door["type_id"])
    prefer_lower = "(Lower)" in door.get("type", "") or type_id in (0x02, 0x04, 0x06, 0x0C, 0x10)
    layer_order = ("lower", "upper") if prefer_lower else LAYERS

    if direction in ("North", "South"):
        aligns = [x for x in (left + CELL, left, left + 2 * CELL) if left <= x and x + 16 <= right]
    else:
        aligns = [y for y in (top, top - CELL, top + CELL) if top <= y + CELL and y + 24 <= bottom]

    for layer in layer_order:
        grid = grids[layer]
        area_map = areas[layer]
        layer_attrs = attrs[layer]
        for align in aligns:
            blocked_ray = False
            for gap in range(0, 5 * CELL, CELL):
                if direction == "North":
                    px, py = align, bottom - CELL + gap
                elif direction == "South":
                    px, py = align, top - 24 - gap
                elif direction == "West":
                    px, py = right + gap, align
                else:
                    px, py = left - 16 - gap, align
                if px < 0 or px + 15 >= GRID * CELL or py + CELL < 0 or py + 23 >= GRID * CELL:
                    break
                cells = pathfind.link_cells(px, py)
                cell_kinds = [kinds[layer_attrs[cy * GRID + cx]] for cx, cy in cells]
                if any(kind not in ("floor", "rail", "door") for kind in cell_kinds):
                    blocked_ray = True
                    break
                if all(kind in ("floor", "rail") for kind in cell_kinds) and grid.link_fits(px, py):
                    col, row = px // CELL, (py + CELL) // CELL
                    area = area_map[row * GRID + col]
                    if area:
                        return {
                            "door_index": door["index"],
                            "door_tile8": [door["tile_x"], door["tile_y"]],
                            "door_direction": direction,
                            "door_type": door["type"],
                            "door_type_id": door["type_id"],
                            "layer": layer,
                            "to_px": [px, py],
                            "gap_px": gap,
                            "area": area,
                            "status": "passed",
                        }
            if blocked_ray:
                continue

    # Summarize mouth blockers at gap=0 on the preferred plane for diagnostics.
    diag_layer = layer_order[0]
    align = aligns[0] if aligns else (left + CELL if direction in ("North", "South") else top)
    if direction == "North":
        px, py = align, min(GRID * CELL - 24, bottom - CELL)
    elif direction == "South":
        px, py = align, max(-CELL, top - 24)
    elif direction == "West":
        px, py = min(GRID * CELL - 16, right), align
    else:
        px, py = max(0, left - 16), align
    blockers = sorted(
        (cx, cy) for cx, cy in pathfind.link_cells(px, py)
        if 0 <= cx < GRID and 0 <= cy < GRID
        and kinds[attrs[diag_layer][cy * GRID + cx]] not in ("floor", "rail", "door")
    )
    return {
        "door_index": door["index"],
        "door_tile8": [door["tile_x"], door["tile_y"]],
        "door_direction": direction,
        "door_type": door["type"],
        "door_type_id": door["type_id"],
        "layer": diag_layer,
        "blocked_tile8": blockers,
        "status": "door_gated" if type_id in GATED_DOOR_TYPES else "door_blocked",
    }


def _interaction_baseline_check(interaction, areas, attrs, kinds, dispatch_meta):
    nearby = interaction["nearby_areas"]
    base_entry = {
        "kind": interaction["kind"],
        "label": interaction["label"],
        "layer": interaction["layer"],
        "bounds_px": interaction["bounds_px"],
        "nearby_areas": nearby,
    }
    if any(nearby.values()):
        return {**base_entry, "status": "reachable"}

    planes = LAYERS if interaction["layer"] is None else (interaction["layer"],)
    for layer in planes:
        if _relaxed_reach_from_walkable(
            interaction["bounds_px"], attrs[layer], kinds, areas[layer], LIFTABLE_ATTRS
        ) is not None:
            return {**base_entry, "status": "liftable_chained", "resolved_layer": layer}

    gate_passable = LIFTABLE_ATTRS | ALL_GATE_ATTRS
    for layer in planes:
        touched = _relaxed_reach_from_walkable(
            interaction["bounds_px"], attrs[layer], kinds, areas[layer], gate_passable
        )
        if touched is not None:
            touched_set = set(touched)
            reasons = [name for name, cat_attrs in GATE_CATEGORIES if touched_set & cat_attrs]
            if touched_set & LIFTABLE_ATTRS:
                reasons.append("liftable_or_peg")
            return {
                **base_entry,
                "status": "gated_interaction",
                "resolved_layer": layer,
                "gate_reasons": reasons or ["gated_tile"],
            }

    if interaction["kind"] in ("cart", "rail_points") and not dispatch_meta["has_compiled_hooks"]:
        for layer in planes:
            if _relaxed_reach_from_walkable(
                interaction["bounds_px"], attrs[layer], kinds, areas[layer], LIFTABLE_ATTRS | RAIL_ATTRS
            ) is not None:
                return {**base_entry, "status": "rail_uncompiled_pit", "resolved_layer": layer}

    return {**base_entry, "status": "isolated_interaction"}


def run_auto_baseline(dossier, interactions, grids, areas, attrs, kinds, dispatch_meta):
    """Synthesize baseline interior door and interaction reachability checks."""
    door_checks = [_door_baseline_check(door, grids, areas, attrs, kinds)
                   for door in dossier.get("doors", [])]
    interaction_checks = [_interaction_baseline_check(item, areas, attrs, kinds, dispatch_meta)
                          for item in interactions if item["kind"] != "door"]
    door_counts = Counter(row["status"] for row in door_checks)
    inter_counts = Counter(row["status"] for row in interaction_checks)
    return {
        "enabled": True,
        "doors": door_checks,
        "interactions": interaction_checks,
        "summary": {
            "door_total": len(door_checks),
            "door_passed": door_counts["passed"],
            "door_gated": door_counts["door_gated"],
            "door_blocked": door_counts["door_blocked"],
            "interaction_total": len(interaction_checks),
            "interaction_reachable": inter_counts["reachable"],
            "interaction_liftable_chained": inter_counts["liftable_chained"],
            "interaction_gated": inter_counts["gated_interaction"],
            "interaction_rail_uncompiled_pit": inter_counts["rail_uncompiled_pit"],
            "interaction_isolated": inter_counts["isolated_interaction"],
        },
    }


def parse_rooms_arg(raw):
    rooms = []
    seen = set()
    for token in raw.split(","):
        text = token.strip()
        if not text:
            continue
        room = int(text, 16)
        if not 0 <= room < 0x128:
            raise ValueError(f"Room 0x{room:X} out of valid range 0x000..0x127")
        if room not in seen:
            seen.add(room)
            rooms.append(room)
    if not rooms:
        raise ValueError("--rooms must contain at least one room ID")
    return rooms


def resolve_dungeon_rooms(target, rom, z3ed, repo_root=None):
    """Resolve dungeon ID/name from Oracle planning/registry tables, then z3ed dungeon-group."""
    root = repo_root or Path(__file__).resolve().parents[2]
    query = target.strip()
    norm = query.lower().replace("-", "_").replace(" ", "_")
    aliases = {"d8": "fos", "hos": "hall_of_secrets"}
    norm_alias = aliases.get(norm, norm)

    dungeons_path = root / "Docs" / "Dev" / "Planning" / "dungeons.json"
    if dungeons_path.exists():
        data = json.loads(dungeons_path.read_text())
        for entry in data.get("dungeons", []):
            did = str(entry.get("id", "")).lower()
            dname = str(entry.get("name", "")).lower().replace("-", "_").replace(" ", "_")
            if norm_alias == did or norm == did or norm in dname or norm_alias in dname:
                rooms = [int(r["id"], 16) for r in entry.get("rooms", [])]
                if rooms:
                    return entry["id"], rooms

    registry_path = root / "Data" / "location_registry.json"
    if registry_path.exists():
        reg = json.loads(registry_path.read_text())
        for section in ("special", "shrines", "fortress", "dungeons"):
            for key, entry in reg.get(section, {}).items():
                if not isinstance(entry, dict) or "rooms" not in entry:
                    continue
                k_norm = key.lower()
                n_norm = str(entry.get("name", "")).lower().replace("-", "_").replace(" ", "_")
                if norm_alias == k_norm or norm == k_norm or norm in n_norm or norm_alias in n_norm:
                    raw_rooms = entry["rooms"]
                    if isinstance(raw_rooms, list):
                        return key, [int(r, 16) for r in raw_rooms]
                    if isinstance(raw_rooms, dict):
                        return key, [int(r, 16) for r in raw_rooms]

    result = subprocess.run(
        [z3ed, "dungeon-group", f"--dungeon={query}", f"--rom={rom}", "--format=json"],
        capture_output=True, text=True, check=True,
    )
    group = json.loads(result.stdout[result.stdout.index("{"):])
    rooms = []
    for key in ("rooms", "room_ids"):
        if key in group:
            for item in group[key]:
                rid = item["id"] if isinstance(item, dict) else item
                rooms.append(int(rid, 16) if isinstance(rid, str) else int(rid))
            break
    if not rooms:
        raise ValueError(f"Unknown dungeon or empty group: {target!r}")
    return query, rooms


def report_has_findings(report):
    route_findings = {"unexpected_walk_access", "no_walk_route", "unresolved_endpoint",
                      "unverified_no_path"}
    if any(r["status"] in route_findings for r in report["routes"]):
        return True
    if any(
        row["status"] == "finding"
        for key in ("pit_masks", "door_access", "wall_contacts", "terrain_regions")
        for row in report.get(key, [])
    ):
        return True
    construction = report.get("construction")
    if construction:
        if construction["layout_status"] == "finding" or any(
            row["status"] == "finding"
            for row in (construction["door_faces"] + construction["wall_joins"]
                        + construction["key_door_slots"])
        ):
            return True
    baseline = report.get("baseline")
    if baseline:
        if any(d["status"] == "door_blocked" for d in baseline.get("doors", [])):
            return True
        if any(i["status"] == "isolated_interaction" for i in baseline.get("interactions", [])):
            return True
    return False


def write_room_html(report, dest_path):
    template = Path(__file__).with_name("dungeon_route_map.html").read_text()
    payload = json.dumps(report, separators=(",", ":")).replace("<", r"\u003c")
    dest_path.write_text(template.replace("/*AUDIT_DATA*/", payload), encoding="utf-8")


def write_batch_html_index(out_dir, summary):
    rows_html = []
    for entry in summary["rooms"]:
        link = f'<a href="{entry["html"]}">{entry["room"]}</a>' if entry.get("html") else entry["room"]
        base = entry.get("baseline", {})
        door_str = (f'{base.get("door_passed", 0)}/{base.get("door_total", 0)} '
                    f'(gated {base.get("door_gated", 0)}, blocked {base.get("door_blocked", 0)})'
                    if base else "—")
        inter_str = (f'{base.get("interaction_reachable", 0)}/{base.get("interaction_total", 0)} '
                     f'(chained {base.get("interaction_liftable_chained", 0)}, '
                     f'gated {base.get("interaction_gated", 0)}, isolated {base.get("interaction_isolated", 0)})'
                     if base else "—")
        err = entry.get("error", "")
        rows_html.append(
            f'<tr class="{entry["status"]}">'
            f'<td>{link}</td><td>{entry.get("room_name", "")}</td>'
            f'<td>{entry["status"]}</td><td>{door_str}</td><td>{inter_str}</td>'
            f'<td>{err}</td></tr>'
        )
    html = "\n".join([
        "<!doctype html>",
        "<html lang=\"en\"><meta charset=\"utf-8\">",
        "<title>Dungeon Route Audit Batch Summary</title>",
        "<style>",
        "body { font: 14px system-ui, sans-serif; background: #121519; color: #e9e8e0; margin: 24px; }",
        "table { border-collapse: collapse; width: 100%; }",
        "th, td { border: 1px solid #39444d; padding: 6px 10px; text-align: left; }",
        "tr.finding td { color: #ffb371; }",
        "tr.inspection_error td { color: #f28b82; }",
        "a { color: #8ab4f8; }",
        "</style>",
        f"<h1>Dungeon Route Audit Batch ({summary.get('dungeon') or len(summary['requested_rooms'])} rooms)</h1>",
        f"<p>ROM SHA256: <code>{summary['rom_sha256'][:12]}</code> · Audited: {summary['audited_count']} · Findings: {summary['finding_count']} · Inspection errors: {summary['inspection_error_count']}</p>",
        "<table><thead><tr><th>Room</th><th>Name</th><th>Status</th><th>Baseline Doors</th><th>Baseline Interactions</th><th>Notes</th></tr></thead>",
        "<tbody>",
        *rows_html,
        "</tbody></table></html>",
    ])
    index_path = out_dir / "index.html"
    index_path.write_text(html, encoding="utf-8")
    return index_path


def audit(rom, room, z3ed, intent, attributes, project_context=None,
          check_construction=False, *, compiled_rom=None, auto_baseline=False,
          custom_collision_cache=None):
    raw_rom = rom.read_bytes()
    body = strip_smc_header(raw_rom)
    rom_sha = digest(body)
    if compiled_rom is not None:
        raw_compiled = compiled_rom.read_bytes()
        compiled_body = strip_smc_header(raw_compiled)
        compiled_sha = digest(compiled_body)
        kinds, dispatch_meta = inspect_tile_dispatch(compiled_body)
    else:
        raw_compiled = compiled_sha = None
        kinds, dispatch_meta = inspect_tile_dispatch(body)

    options = ["--include-objects", "--include-relationships", "--include-staircase-resolution"]
    if project_context:
        options.append(f"--project-context={project_context.resolve()}")
    dossier = read_z3ed(z3ed, rom, room, "dungeon-describe-room", *options)
    if dossier["inspection"]["rom_body_sha256"] != rom_sha:
        raise ValueError("Room inspection is bound to a different ROM body")
    attrs, collision = read_collision(
        z3ed, rom, room, attributes, compiled_rom=compiled_rom,
        custom_collision_cache=custom_collision_cache,
    )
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

    custom_warning = "unrecognized" in collision.get("custom_tile_types", "")
    all_classified = all(
        attr in kinds for layer in LAYERS for attr in attrs[layer]
    )
    if custom_warning and (compiled_rom is not None or dispatch_meta["has_compiled_hooks"]) and all_classified:
        preview_incomplete = False
        collision["dispatch_resolved"] = True
        collision["vanilla_hook_warning_suppressed"] = True
    else:
        preview_incomplete = custom_warning
        if custom_warning:
            collision["dispatch_resolved"] = False

    checks = [check_route(check, grids, areas, preview_incomplete)
              for check in intent.get("routes", [])]
    door_access = [check_door_access(check, dossier.get("doors", []), grids)
                   for check in intent.get("door_access", [])]
    wall_contacts = [check_wall_contact(check, attrs, kinds) for check in intent.get("wall_contacts", [])]
    pit_masks = []
    construction = {}
    terrain_checks = intent.get("terrain_regions", [])
    needs_terrain_paint = any("paint" in check for check in terrain_checks)
    terrain_owners = {}
    if intent.get("pit_masks") or check_construction or needs_terrain_paint:
        objects, trace_sha = room_paint(z3ed, rom, room, project_context)
    if needs_terrain_paint:
        terrain_owners = final_writes(objects)
    terrain_regions = [check_terrain_region(check, attrs, kinds, terrain_owners) for check in terrain_checks]
    if intent.get("pit_masks"):
        pit_masks = inspect_pit_masks(objects, trace_sha, intent["pit_masks"],
                                      attrs["upper"], attrs["lower"], kinds)
    if check_construction:
        construction["construction"] = inspect_construction(dossier, objects, body, intent) | {
            "trace_sha256": trace_sha,
        }
    baseline = None
    if auto_baseline:
        baseline = run_auto_baseline(dossier, interactions, grids, areas, attrs, kinds, dispatch_meta)

    if rom.read_bytes() != raw_rom or (compiled_rom is not None and compiled_rom.read_bytes() != raw_compiled):
        raise ValueError("ROM changed during inspection. Retry against a stable copy")
    limits = [
        "Geometry model. Mapped areas can include padding outside the room.",
        "Interaction markers show nearby walking areas. Effects, drops and transitions are not simulated.",
        "Cart movement, enemy motion, dynamic tile changes and sub-tile routes require separate evidence.",
        "Compiled $07:D7D8 dispatch and custom-collision overlays resolve static tiles; live Mesen2 RAM snapshots (--attributes) are still required for room-scoped ASM dynamic tile swaps (D4 water gates, WallSel $7EFE00+ kit char patches, crumble floors, switch/pegs, shutters).",
    ]
    if pit_masks:
        limits.append("Mask coverage uses renderer tile writes. Check final draw order, hardware priority and occlusion in a native frame.")
    if construction:
        limits.append(
            "Door contacts show ordinary object paint in the native frame or its approach. "
            "Confirm priority, actual occlusion and open/closed behavior in the room. "
            "Wall joins measure only the declared pieces on the selected physical BG."
        )
    report = {
        "room": f"0x{room:03X}", "room_name": dossier["room_name"], "rom_sha256": rom_sha,
        "project_context": dossier["inspection"].get("project_context"),
        "collision": collision, "dispatch": dispatch_meta,
        "model": "Same-plane walking over 16×16 Link footprint at 8-pixel stances",
        "layers": {layer: {"attributes": list(attrs[layer]), "areas": areas[layer],
                           "area_sizes": dict(Counter(i for i in areas[layer] if i))}
                   for layer in LAYERS},
        "tile_kinds": kinds, "interactions": interactions, "routes": checks,
        "pit_masks": pit_masks, "door_access": door_access, "wall_contacts": wall_contacts,
        "terrain_regions": terrain_regions,
        **construction,
        "limits": limits,
    }
    if compiled_rom is not None:
        report["compiled_rom"] = str(compiled_rom)
        report["compiled_rom_sha256"] = compiled_sha
    if baseline is not None:
        report["baseline"] = baseline
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", required=True, type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--room", type=lambda text: int(text, 16))
    group.add_argument("--rooms", help="Comma-separated hex room IDs for batch mode")
    group.add_argument("--dungeon", help="Dungeon ID/name (e.g. D6, FOS, HoS, 'Goron Mines') for batch mode")
    parser.add_argument("--compiled-rom", type=Path, help="Optional compiled ROM supplying $07:D7D8 dispatch and custom collision")
    parser.add_argument("--auto-baseline", action="store_true", help="Synthesize baseline interior door and interaction reachability checks")
    parser.add_argument("--check-construction", action="store_true",
                        help="Screen door frames and approaches for object paint and measure declared wall joins")
    parser.add_argument("--intent", type=Path, help="Optional room layout and route intent JSON (single-room)")
    parser.add_argument("--attributes", type=Path, help="Optional binary snapshot of both collision maps (single-room)")
    parser.add_argument("--project-context", type=Path, help="Optional Yaze project descriptor for room metadata")
    parser.add_argument("--z3ed", default="z3ed")
    parser.add_argument("--json", type=Path, help="Write machine-readable report (or batch summary)")
    parser.add_argument("--html", type=Path, help="Write a standalone interactive map (or batch index)")
    parser.add_argument("--out-dir", type=Path, help="Batch output directory for summary.json and per-room reports")
    parser.add_argument("--emit-html", action="store_true", help="In batch mode with --out-dir, write per-room HTML maps and index.html")
    parser.add_argument("--fail-on-findings", action="store_true",
                        help="Exit 1 on a route, terrain, or construction finding")
    args = parser.parse_args(argv)
    try:
        inputs = [path.resolve() for path in (args.rom, args.compiled_rom, args.intent, args.attributes, args.project_context) if path]
        outputs = [path.resolve() for path in (args.json, args.html, args.out_dir) if path]
        if set(inputs) & set(outputs) or len(set(outputs)) != len(outputs) or any(
            output.exists() and source.exists() and output.samefile(source)
            for source in inputs for output in outputs
        ):
            raise ValueError("Report outputs must be separate from inputs and one another")
        rom_path = args.rom.resolve()
        compiled_path = args.compiled_rom.resolve() if args.compiled_rom else None

        if args.room is not None and args.out_dir is None:
            intent = json.loads(args.intent.read_text()) if args.intent else {}
            report = audit(
                rom_path, args.room, args.z3ed, intent, args.attributes,
                args.project_context, check_construction=args.check_construction,
                compiled_rom=compiled_path, auto_baseline=args.auto_baseline,
            )
            if args.html:
                write_room_html(report, args.html)
            if args.json:
                args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            if not outputs:
                print(json.dumps(report, indent=2))
            return int(args.fail_on_findings and report_has_findings(report))

        if args.intent or args.attributes:
            raise ValueError("--intent and --attributes are only supported for single-room audits")
        if args.rooms:
            dungeon_label = None
            rooms = parse_rooms_arg(args.rooms)
        elif args.dungeon:
            dungeon_label, rooms = resolve_dungeon_rooms(args.dungeon, rom_path, args.z3ed)
        else:
            dungeon_label = None
            rooms = [args.room]

        collision_source = compiled_path or rom_path
        custom_cache = export_all_custom_collision(args.z3ed, collision_source)
        rom_body = strip_smc_header(rom_path.read_bytes())
        rom_sha = digest(rom_body)
        compiled_sha = digest(strip_smc_header(compiled_path.read_bytes())) if compiled_path else None

        if args.out_dir:
            args.out_dir.mkdir(parents=True, exist_ok=True)
            rooms_dir = args.out_dir / "rooms"
            rooms_dir.mkdir(parents=True, exist_ok=True)
        else:
            rooms_dir = None

        emit_html = bool(args.emit_html or (args.html and args.out_dir))
        room_summaries = []
        totals = Counter()
        finding_count = 0
        error_count = 0

        for rm in rooms:
            tag = f"0x{rm:03X}"
            try:
                report = audit(
                    rom_path, rm, args.z3ed, {}, None, args.project_context,
                    check_construction=args.check_construction,
                    compiled_rom=compiled_path, auto_baseline=args.auto_baseline,
                    custom_collision_cache=custom_cache,
                )
                has_finding = report_has_findings(report)
                if has_finding:
                    finding_count += 1
                entry = {
                    "room": report["room"],
                    "room_name": report["room_name"],
                    "status": "finding" if has_finding else "passed",
                }
                if report.get("baseline"):
                    base_sum = report["baseline"]["summary"]
                    entry["baseline"] = base_sum
                    for k, v in base_sum.items():
                        totals[k] += v
                if rooms_dir is not None:
                    json_rel = f"rooms/room_{tag}.json"
                    (args.out_dir / json_rel).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
                    entry["json"] = json_rel
                    if emit_html:
                        html_rel = f"rooms/room_{tag}.html"
                        write_room_html(report, args.out_dir / html_rel)
                        entry["html"] = html_rel
            except subprocess.CalledProcessError as err:
                error_count += 1
                detail = (err.stderr or err.stdout or str(err)).strip().splitlines()
                entry = {
                    "room": tag,
                    "status": "inspection_error",
                    "error": detail[-1] if detail else f"exit {err.returncode}",
                }
            room_summaries.append(entry)

        summary = {
            "rom": str(rom_path),
            "rom_sha256": rom_sha,
            "compiled_rom": str(compiled_path) if compiled_path else None,
            "compiled_rom_sha256": compiled_sha,
            "dungeon": dungeon_label,
            "requested_rooms": [f"0x{r:03X}" for r in rooms],
            "audited_count": len(rooms) - error_count,
            "inspection_error_count": error_count,
            "finding_count": finding_count,
            "baseline_enabled": bool(args.auto_baseline),
            "totals": dict(totals),
            "rooms": room_summaries,
        }
        if args.out_dir:
            (args.out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
            if emit_html:
                index_file = write_batch_html_index(args.out_dir, summary)
                if args.html and args.html.resolve() != index_file.resolve():
                    args.html.write_text(index_file.read_text(), encoding="utf-8")
        if args.json:
            args.json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        if not outputs:
            print(json.dumps(summary, indent=2))
        if error_count == len(rooms):
            return 2
        return int(args.fail_on_findings and finding_count > 0)
    except subprocess.CalledProcessError as error:
        print(f"Room inspection failed ({error.returncode}): {error.stderr.strip()}", file=sys.stderr)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        print(f"Dungeon route audit: {error}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
