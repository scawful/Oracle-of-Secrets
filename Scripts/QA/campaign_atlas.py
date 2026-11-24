"""Read-only ROM geography for informed controller goals.

Static approaches are candidates. Only a controller run can establish that
the current save's terrain, entrance conditions and story gates permit them.
"""
from __future__ import annotations

from collections import defaultdict, deque
import hashlib
from functools import lru_cache
import heapq
import json
from pathlib import Path
import re
import subprocess
import sys

from lakesnes_gauntlet import find_z3ed

BUILD_SCRIPTS = Path(__file__).resolve().parents[1] / "Build"
if str(BUILD_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(BUILD_SCRIPTS))

from check_overworld_seams import OverworldContext
from check_world_topology import PROBE_OFFSETS, is_quadrant_passable

DIRECTIONS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}
DOOR_CONTROLS = {"North": "up", "South": "down", "West": "left", "East": "right"}
EXIT_DOOR_TYPES = frozenset((0x0A, 0x0C, 0x0E, 0x10, 0x12))
ROUTABLE_DOORS = {"Normal Door": (0, 0), "Normal Door (Lower)": (1, 0),
                  "Small Key Door": (0, 1)}
POSITION = re.compile(r"\((\d+),(\d+)\)")
WALK_STEP = 8
WALK_BODY = ((0, 8), (15, 8), (0, 23), (15, 23))


def hex_id(value: str | int) -> int:
    return value if type(value) is int else int(value, 16)


def overworld_origin(screen: int) -> tuple[int, int]:
    local = screen & 0x3F
    return (local % 8) * 512, (local // 8) * 512


def dungeon_origin(room: int) -> tuple[int, int]:
    return (room & 0xF) * 512, (room >> 4) * 512


def dungeon_approach(room: int, direction: str, bounds: tuple[int, int, int, int]) -> tuple[int, int]:
    x, y, width, height = bounds
    origin_x, origin_y = dungeon_origin(room)
    dx, dy = DIRECTIONS[direction]
    approach_x = x + width // 2 - 8 if not dx else x - 16 if dx > 0 else x + width
    approach_y = y + height // 2 - 16 if not dy else y - 16 if dy > 0 else y + height
    return origin_x + approach_x, origin_y + approach_y


def door_bounds(row: dict) -> tuple[int, int, int, int]:
    return tuple(row["bounds_px"][key] for key in ("x", "y", "width", "height"))


def paired_door_paths(graph: dict, room: int, target: int, *, layer: int, keys: int,
                      blocked) -> list[dict]:
    """Return possible first edges in path order, retaining live key budget."""
    ports = defaultdict(list)
    for edge in graph["door_edges"]:
        if (edge["strong"] and edge.get("kind") == "door" and edge["role"] == "neighbor"
                and not edge["is_exit"]):
            source = hex_id(edge["from"])
            ports[source, edge["type"], edge["tile_x"], edge["tile_y"]].append(edge)

    room_edges = defaultdict(list)
    for (source, _, x, y), options in ports.items():
        pairs = {(edge["to"], edge["door_type"]) for edge in options}
        if len(pairs) != 1 or (source, x, y) in blocked:
            continue
        edge = options[0]
        required = ROUTABLE_DOORS.get(edge["door_type"])
        if required is None or required[0] != layer:
            continue
        room_edges[source].append((hex_id(edge["to"]), required[1], edge))

    choices = []
    for neighbor, spend, first in room_edges[room]:
        if spend > keys:
            continue
        queue = deque([(neighbor, keys - spend, 1)])
        best_keys = {room: keys}
        while queue:
            current, inventory, depth = queue.popleft()
            if inventory <= best_keys.get(current, -1):
                continue
            if current == target:
                choices.append((depth, keys - inventory, first))
                break
            best_keys[current] = inventory
            for destination, cost, _ in room_edges[current]:
                if cost <= inventory and inventory - cost > best_keys.get(destination, -1):
                    queue.append((destination, inventory - cost, depth + 1))
    return [edge for _, _, edge in sorted(choices, key=lambda item: item[:2])]


def read_json(binary: Path | None, rom: Path, timeout: float, *args: str) -> dict:
    if binary is None:
        raise ValueError("No z3ed available for optional atlas geometry (set OOS_Z3ED_BIN)")
    command = [str(binary), *args, f"--rom={rom}", "--format=json"]
    process = subprocess.run(command, capture_output=True, timeout=timeout, text=True)
    if process.returncode:
        raise ValueError(f"z3ed {args[0]} failed ({process.returncode}): {process.stderr[-500:].strip()}")
    return json.loads(process.stdout)


def native_entrance_rows(context: OverworldContext):
    """Extend the shared 129-row scanner for the game's expanded entrance planes."""
    rom = context.rom
    expanded = rom[0x01599F:0x0159A6] == b"\x22\x08\xF0\x0F\xBD\x00\x80"
    dungeon_table = 0x79800 if expanded else 0x1548B
    for row in context.read_entrances():
        yield row, dungeon_table, "native_regular_entrance_table"
    if not expanded:
        return

    def word(pc):
        return int.from_bytes(rom[pc:pc + 2], "little")

    def read_rows(screens, tiles, ids, count, *, minimum_id=0):
        for index in range(count):
            screen, tile = word(screens + 2 * index), word(tiles + 2 * index)
            eid = rom[ids + index]
            if eid < minimum_id or screen >= context.capacity or tile == 0xFFFF:
                continue
            parent, size = context.parent_and_size(screen)
            cell = (tile & 0x7FFF) // 2
            yield {"entrance_id": eid, "room_id": word(0x78000 + 2 * eid), "map_id": screen,
                   "parent_id": parent, "size": size, "tile_cell": tile,
                   "local_tile_x": cell % 64, "local_tile_y": cell // 64}

    # The shared survey stops at the old entrance-ID ceiling, even when a
    # vanilla marker row references a regular expanded room-loader slot.
    for row in read_rows(0x0DB96F, 0x0DBA71, 0x0DBB73, 129, minimum_id=133):
        yield row, dungeon_table, "native_regular_entrance_table"

    # OOSX v1 vouches for the overflow planes used by FindEntrance:
    # 127 rows in $5E:8000 / $5E:8100 / $5E:8200 alongside 129 base rows.
    metadata = rom[0x342000:0x342040]
    if (len(rom) >= 0x2F0300 and metadata[:6] == b"OOSX\x01\x00"
            and metadata[0x0A:0x0C] == b"\x00\x01"
            and metadata[0x11:0x14] == b"\x81\x00\x01"
            and metadata[0x1C:0x20] == b"\x00\x80\x5E\x00"):
        for row in read_rows(0x2F0000, 0x2F0100, 0x2F0200, 127):
            yield row, dungeon_table, "native_oosx_entrance_table"


def entrance_records(context: OverworldContext) -> list[dict]:
    """Read normal triggers in parent-area tile space and convert to world pixels."""
    entries = []
    dimensions = ((32, 32), (64, 64), (64, 32), (32, 64))
    for row, dungeon_table, source in native_entrance_rows(context):
        parent, size = row["parent_id"], row["size"]
        screen, room, eid = row["map_id"], row["room_id"], row["entrance_id"]
        tile_x, tile_y = row["local_tile_x"], row["local_tile_y"]
        if (not 0 <= size < len(dimensions) or not 0 <= parent < context.capacity
                or not 0 <= room < 0x150 or row["tile_cell"] & 0x8000
                or parent // 64 != screen // 64):
            continue
        width, height = dimensions[size]
        if not (0 <= tile_x < width and 0 <= tile_y < height):
            continue
        # Cells are relative to the parent area's 64-cell-stride buffer.
        origin_x, origin_y = overworld_origin(parent)
        x, y = origin_x + tile_x * 16, origin_y + tile_y * 16
        if not (0 <= x < 4096 and 0 <= y < 4096):
            continue
        entries.append({"entrance_id": eid, "screen": screen, "area": parent,
                        "x": x, "y": y, "room": room, "dungeon_id": context.rom[dungeon_table + eid],
                        "name": "", "source": source})
    return entries


class CampaignAtlas:
    """Resolve candidates from the exact ROM staged for this run."""

    def __init__(self, rom_path: Path, *, z3ed: Path | None = None, timeout: float = 8):
        self.rom_path = Path(rom_path).resolve()
        self.z3ed = z3ed or find_z3ed()
        if not 0 < timeout <= 60:
            raise ValueError("Atlas command timeout must be between zero and 60 seconds")
        self.timeout = timeout
        rom = self.rom_path.read_bytes()
        self.rom_sha256 = hashlib.sha256(rom).hexdigest()
        self.context = OverworldContext(rom)
        self._entrances = None
        self.geometry_issues = {}
        self._rooms = {}
        self._graphs = {}
        self._body_tiles = {}
        self._sprites = {}

    def entrances(self, entrance_id: int | None = None) -> list[dict]:
        if self._entrances is None:
            self._entrances = entrance_records(self.context)
        return [dict(row) for row in self._entrances
                if entrance_id is None or row["entrance_id"] == entrance_id]

    def available_entrances(self, observed: dict) -> list[dict]:
        if observed["indoors"] or not 0 <= observed["area"] < self.context.capacity:
            return []
        area, _ = self.context.parent_and_size(observed["area"])
        return [row for row in self.entrances() if row["area"] == area]

    def world_entrances(self, observed: dict) -> list[dict]:
        if observed["indoors"] or not 0 <= observed["area"] < self.context.capacity:
            return []
        return [row for row in self.entrances() if row["screen"] // 64 == observed["area"] // 64]

    def entrance_goal(self, entrance_id: int, observed: dict) -> dict | None:
        """Approach a registered ordinary north-trigger door on this live area."""
        available = [row for row in self.available_entrances(observed)
                     if row["entrance_id"] == entrance_id]
        if not available:
            return None
        # E43's south-facing Tavern entrance is explicitly exceptional in
        # Overworld/entrances.asm. Other ordinary entrance checks require UP.
        # E43 also has a normal front entrance. Avoid assuming a direction on
        # the back trigger without separately recognizing its exact marker.
        ordinary = [row for row in available if (row["entrance_id"], row["area"], row["x"], row["y"])
                    not in self._south_facing_markers()]
        if not ordinary:
            return None
        row = min(ordinary, key=lambda item: abs(observed["x"] - item["x"])
                  + abs(observed["y"] - item["y"]))
        # Engine checks $20+7 and adjacent X half-tiles. Aim below the ROM
        # trigger, aligned to the join between the two 16px door halves.
        return {"kind": "transition", "x": row["x"] + 8, "y": row["y"] + 12,
                "tolerance": 6, "direction": "up",
                "scope": {"indoors": 0, "area": observed["area"]},
                "destination": {"indoors": 1, "room": row["room"]},
                "atlas": {"kind": "overworld_entrance", "entrance_id": entrance_id,
                          "anchor": [row["x"], row["y"]], "rom_sha256": self.rom_sha256,
                          "source": row.get("source", "registered_entrance")}}

    @staticmethod
    def _south_facing_markers() -> set[tuple[int, int, int, int]]:
        # Back-door FindEntrance index $11DA (cell x45, y35) and its right half.
        x, y = overworld_origin(0x23)
        return {(0x43, 0x23, x + cell * 16, y + 35 * 16) for cell in (45, 46)}

    def underworld_exits(self, room_id: int) -> list[dict]:
        """Read outside landing records. Landing pixels are not interior targets."""
        return [row for row in self.context.read_exits() if row["room_id"] == room_id]

    def _geometry_json(self, channel: str, key: int, *args: str) -> dict:
        if "dungeon_descriptor" in self.geometry_issues:
            return {}
        try:
            found = read_json(self.z3ed, self.rom_path, self.timeout, channel, *args)
            if not isinstance(found, dict):
                raise ValueError("Expected a z3ed object")
            return found
        except (ValueError, OSError, subprocess.TimeoutExpired) as error:
            diagnostic = str(error)
            issue = ("dungeon_descriptor" if "unsupported descriptor version" in diagnostic.lower()
                     else f"{channel}:0x{key:03X}")
            self.geometry_issues[issue] = diagnostic
            return {}

    def room_description(self, room_id: int) -> dict:
        if room_id not in self._rooms:
            result = self._geometry_json("dungeon-describe-room", room_id,
                                         f"--room=0x{room_id:03X}", "--include-relationships")
            reported_id = result.get("room_id")
            if isinstance(reported_id, str) and re.fullmatch(r"(?:0[xX])?[0-9a-fA-F]+", reported_id):
                reported_id = hex_id(reported_id)
            if result and (reported_id != room_id or not isinstance(result.get("doors"), list)):
                self.geometry_issues[f"dungeon-describe-room:0x{room_id:03X}"] = (
                    "Room readback lacks the requested identity or door list")
                result = {}
            self._rooms[room_id] = result
        return self._rooms[room_id]

    def underworld_exit_goal(self, observed: dict) -> dict | None:
        """Use a unique explicit interior exit with a unique outside area."""
        if not observed["indoors"] or not 0 <= observed["room"] < 0x150:
            return None
        room_id = observed["room"]
        areas = {row["parent_id"] for row in self.underworld_exits(room_id)}
        if len(areas) != 1:
            return None
        room = self.room_description(room_id)
        doors = {(DOOR_CONTROLS.get(row["direction"]), door_bounds(row))
                 for row in room.get("doors", []) if hex_id(row["type_id"]) in EXIT_DOOR_TYPES}
        if len(doors) != 1:
            return None
        direction, bounds = doors.pop()
        if direction not in DIRECTIONS:
            return None
        origin_x, origin_y = dungeon_origin(room_id)
        # A direct entrance on the selected ROM checks the room pixel-space
        # mapping. Extended or custom rooms may use a different origin.
        entries = room.get("direct_entrances", {}).get("entrances", [])
        if not any(origin_x <= row["x"] < origin_x + 512 and
                   origin_y <= row["y"] < origin_y + 512 for row in entries):
            return None
        x, y = dungeon_approach(room_id, direction, bounds)
        return {"kind": "transition", "x": x, "y": y,
                "tolerance": 7, "direction": direction, "scope": {"indoors": 1, "room": room_id},
                "destination": {"indoors": 0, "area": next(iter(areas))},
                "atlas": {"kind": "underworld_exit", "door_bounds": list(bounds),
                          "rom_sha256": self.rom_sha256}}

    def sprite_positions(self, area: int, phase: int, sprite: int):
        key = area, phase
        if key not in self._sprites:
            found = read_json(self.z3ed, self.rom_path, self.timeout, "overworld-list-sprites",
                              f"--screen=0x{area:02X}", f"--phase={phase}")
            self._sprites[key] = found["Overworld Sprites"]["sprites"]
        positions = []
        for row in self._sprites[key]:
            if hex_id(row["sprite_id"]) == sprite:
                match = POSITION.fullmatch(row["position"])
                if match:
                    positions.append(tuple(map(int, match.groups())))
        return positions

    def dungeon_rooms(self, entrance: int) -> list[int]:
        if entrance not in self._graphs:
            result = self._geometry_json("dungeon-room-graph", entrance,
                                         f"--entrance=0x{entrance:02X}", "--depth=10")
            graph = result.get("room_graph")
            if (not isinstance(graph, dict) or not isinstance(graph.get("rooms"), list)
                    or not isinstance(graph.get("door_edges"), list)):
                if result:
                    self.geometry_issues[f"dungeon-room-graph:0x{entrance:03X}"] = (
                        "Graph readback lacks the room or door list")
                graph = {"rooms": [], "door_edges": []}
            self._graphs[entrance] = graph
        return [hex_id(row["room_id"]) for row in self._graphs[entrance].get("rooms", [])]

    def dungeon_goal(self, observed: dict, target_room: int, *, entrance_id: int | None = None,
                     keys: int | None = None, blocked=(), escape: bool = False) -> dict | None:
        """Plan the next paired ordinary door, or a unique local exit if requested.

        Supply the actual entrance ID after moving beyond its direct room.
        A blocked edge is (room_id, tile_x, tile_y) in room-local Tile8 units.
        """
        room = observed["room"]
        if not observed["indoors"] or room == target_room or not 0 <= target_room < 0x150:
            return None
        if entrance_id is None:
            starts = {row["entrance_id"] for row in self.entrances() if row["room"] == room}
            if len(starts) == 1:
                entrance_id = starts.pop()
        layer = observed.get("link_layer", 0)
        keys = observed.get("keys", 0) if keys is None else keys
        # A missing layer is enough to propose a normal primary-floor door,
        # but spending a key demands a known floor as well as a known count.
        if "link_layer" not in observed or type(keys) is not int or not 0 <= keys <= 99:
            keys = 0
        if entrance_id is not None and layer in (0, 1):
            if entrance_id not in self._graphs:
                self.dungeon_rooms(entrance_id)
            graph = self._graphs[entrance_id]
            choices = paired_door_paths(graph, room, target_room, layer=layer, keys=keys,
                                        blocked=set(blocked))
            origin_x, origin_y = dungeon_origin(room)
            if (choices and origin_x <= observed["x"] < origin_x + 512
                    and origin_y <= observed["y"] < origin_y + 512):
                doors = self.room_description(room).get("doors", [])
                for edge in choices:
                    directions = {name: button for name, button in DOOR_CONTROLS.items()
                                  if edge["type"] == "door_" + name.lower()}
                    matches = [row for row in doors if row["direction"] in directions
                               and row["tile_x"] == edge["tile_x"] and row["tile_y"] == edge["tile_y"]]
                    if len(matches) != 1 or matches[0]["type"] != edge["door_type"]:
                        continue
                    found = matches[0]
                    direction = directions[found["direction"]]
                    bounds = door_bounds(found)
                    x, y = dungeon_approach(room, direction, bounds)
                    return {"kind": "transition", "x": x, "y": y, "direction": direction,
                            "tolerance": 6, "scope": {"indoors": 1, "room": room},
                            "destination": {"indoors": 1, "room": hex_id(edge["to"])},
                            "atlas": {"kind": "dungeon_paired_door", "target_room": target_room,
                                      "entrance_id": entrance_id, "door_type": hex_id(found["type_id"]),
                                      "door_tile": [edge["tile_x"], edge["tile_y"]],
                                      "door_bounds": list(bounds), "rom_sha256": self.rom_sha256}}
        goal = self.underworld_exit_goal(observed) if escape else None
        if goal is not None:
            goal["atlas"]["fallback"] = "no_qualified_dungeon_route"
        return goal

    def walkable(self, world: int, x: int, y: int, *, mode: str = "normal") -> bool:
        if not 0 <= x < 4096 or not 0 <= y < 4096:
            return False
        screen = world + x // 512 + 8 * (y // 512)
        if screen >= self.context.capacity:
            return False
        tx, ty = x % 512 // 16, y % 512 // 16
        key = screen, tx, ty
        if key not in self._body_tiles:
            tile = self.context.screen_grid(screen)[ty][tx]
            self._body_tiles[key] = self.context.tile16_quadrant_types(screen, tile)
        index = ((x % 16) // 8) + 2 * ((y % 16) // 8)
        quadrants = self._body_tiles[key]
        return is_quadrant_passable(quadrants[index], quadrants, mode)

    def waypoints(self, observed: dict, goal: dict, *, blocked=(), max_nodes: int = 16000) -> list[dict] | None:
        """Bounded same-area A* using the observed form. The motor admits each edge."""
        if not 1 <= max_nodes <= 48000:
            raise ValueError("A* node budget must be from 1 to 48000")
        if observed["indoors"] or not 0 <= observed["area"] < 0x80:
            return None
        world = observed["area"] & 0x40
        area = self.context.parent_and_size(observed["area"])[0]
        scope = {"indoors": 0, "area": observed["area"]}
        if any(observed.get(key) != value for key, value in goal.get("scope", {}).items()):
            return None
        start = observed["x"], observed["y"]
        target = goal["x"], goal["y"]
        tolerance = goal.get("tolerance", 6)

        def pose_in_scope(point):
            x, y = point
            if not 0 <= x < 4096 or not 0 <= y < 4096:
                return False
            screen = world + x // 512 + 8 * (y // 512)
            return self.context.parent_and_size(screen)[0] == area

        if not pose_in_scope(start) or not pose_in_scope(target):
            return None

        # Align observed blocked coordinates to this search's 8px lattice.
        blocked_edges = {
            (start[0] + round((x - start[0]) / WALK_STEP) * WALK_STEP,
             start[1] + round((y - start[1]) / WALK_STEP) * WALK_STEP, direction)
            for x, y, direction in blocked
        }

        @lru_cache(maxsize=None)
        def walk_tile(x, y):
            if observed.get("current_form") == 5:
                return self.walkable(world, x * WALK_STEP, y * WALK_STEP, mode="minish_nocut")
            return self.walkable(world, x * WALK_STEP, y * WALK_STEP)

        # Every node has the same pixel offset within its Tile8. Convert
        # the body and edge samples to relative Tile8 indices once per search.
        phase_x, phase_y = start[0] % WALK_STEP, start[1] % WALK_STEP

        def tile_offsets(samples):
            return tuple(dict.fromkeys(((phase_x + x) // WALK_STEP, (phase_y + y) // WALK_STEP)
                                       for x, y in samples))

        body_tiles = tile_offsets(WALK_BODY)
        edge_tiles = {direction: tile_offsets((dx * step + px, dy * step + py)
                                               for step in (0, 4, 8)
                                               for px, py in PROBE_OFFSETS[direction])
                      for direction, (dx, dy) in DIRECTIONS.items()}

        @lru_cache(maxsize=None)
        def fits_body(point):
            x, y = point[0] // WALK_STEP, point[1] // WALK_STEP
            return pose_in_scope(point) and all(walk_tile(x + px, y + py) for px, py in body_tiles)

        target_x, target_y = target

        def estimated_steps(point):
            dx = max(0, abs(point[0] - target_x) - tolerance)
            dy = max(0, abs(point[1] - target_y) - tolerance)
            return (dx + WALK_STEP - 1) // WALK_STEP + (dy + WALK_STEP - 1) // WALK_STEP

        frontier = [(estimated_steps(start), 0, start)]
        distance = {start: 0}
        came_from = {}
        explored = 0
        while frontier and explored < max_nodes:
            _, cost, point = heapq.heappop(frontier)
            if cost != distance[point]:
                continue
            explored += 1
            if estimated_steps(point) == 0:
                path = []
                while point != start:
                    earlier, direction = came_from[point]
                    path.append((point, direction))
                    point = earlier
                path.reverse()
                evidence = {"kind": "overworld_walk", "rom_sha256": self.rom_sha256,
                            "terrain_only": True}
                return waypoint_goals(path, scope, atlas=evidence)
            x, y = point
            tile_x, tile_y = x // WALK_STEP, y // WALK_STEP
            for direction, (dx, dy) in DIRECTIONS.items():
                if (x, y, direction) in blocked_edges:
                    continue
                end = x + WALK_STEP * dx, y + WALK_STEP * dy
                if cost + 1 >= distance.get(end, max_nodes + 1) or not fits_body(end):
                    continue
                if not all(walk_tile(tile_x + px, tile_y + py) for px, py in edge_tiles[direction]):
                    continue
                distance[end] = cost + 1
                came_from[end] = point, direction
                heapq.heappush(frontier, (cost + 1 + estimated_steps(end), cost + 1, end))
        return None

    def seam_goal(self, observed: dict, destination_area: int, *, avoid=()) -> dict | None:
        """Offer a normal on-foot, same-world seam candidate from ROM Tile8 types."""
        if observed["indoors"] or not 0 <= observed["area"] < 0x80:
            return None
        world = observed["area"] & 0x40
        if not world <= destination_area < world + 64:
            return None
        source, _ = self.context.parent_and_size(observed["area"])
        target, _ = self.context.parent_and_size(destination_area)
        if target == source:
            return None
        candidates = []
        for physical in range(world, world + 64):
            if self.context.parent_and_size(physical)[0] != source:
                continue
            map_x, map_y = overworld_origin(physical)
            for direction, (dx, dy) in DIRECTIONS.items():
                near_x, near_y = map_x + dx * 512, map_y + dy * 512
                if not 0 <= near_x < 4096 or not 0 <= near_y < 4096:
                    continue
                neighbor = world + near_x // 512 + 8 * (near_y // 512)
                if self.context.parent_and_size(neighbor)[0] != target:
                    continue
                for lane in range(16, 497, 8):
                    x = map_x + (512 if dx > 0 else 0) - dx * 24 if dx else map_x + lane
                    y = map_y + (512 if dy > 0 else 0) - dy * 24 if dy else map_y + lane
                    if any(abs(x - ax) + abs(y - ay) <= 64 for ax, ay in avoid):
                        continue
                    if all(self.walkable(world, x + dx * step + px, y + dy * step + py)
                           for step in range(0, 49, 8) for px, py in PROBE_OFFSETS[direction]):
                        distance = abs(observed["x"] - x) + abs(observed["y"] - y)
                        candidates.append((distance, x, y, direction, physical, neighbor))
        # A walkable seam segment can still be separated from the current
        # position by a cliff. Try a bounded set of distinct approach lanes.
        for _, x, y, direction, physical, neighbor in sorted(candidates)[:16]:
            goal = {"kind": "transition", "x": x, "y": y, "tolerance": 4, "direction": direction,
                    "scope": {"indoors": 0, "area": observed["area"]},
                    "destination": {"indoors": 0, "area": target},
                    "atlas": {"kind": "overworld_seam", "screens": [physical, neighbor],
                              "terrain_only": True, "rom_sha256": self.rom_sha256}}
            if self.waypoints(observed, goal, max_nodes=6000) is not None:
                return goal
        return None


def waypoint_goals(path: list, scope: dict, *, atlas: dict) -> list[dict]:
    goals = []
    straight = 0
    for index, ((x, y), direction) in enumerate(path):
        straight += 1
        if index + 1 == len(path) or path[index + 1][1] != direction or straight == 8:
            goals.append({"kind": "waypoint", "x": x, "y": y, "tolerance": 3,
                          "scope": scope, "atlas": atlas})
            straight = 0
    return goals
