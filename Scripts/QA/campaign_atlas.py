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
import time

from lakesnes_gauntlet import find_z3ed

BUILD_SCRIPTS = Path(__file__).resolve().parents[1] / "Build"
if str(BUILD_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(BUILD_SCRIPTS))

from check_overworld_seams import OverworldContext
from check_world_topology import PROBE_OFFSETS, WALK_BASE_TYPES

DIRECTIONS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}
DOOR_CONTROLS = {"North": "up", "South": "down", "West": "left", "East": "right"}
EXIT_DOOR_TYPES = frozenset((0x0A, 0x0C, 0x0E, 0x10, 0x12))
ROUTABLE_DOORS = {"Normal Door": (0, 0), "Normal Door (Lower)": (1, 0),
                  "Small Key Door": (0, 1)}
POSITION = re.compile(r"\((\d+),(\d+)\)")
WALK_STEP = 8
WALK_BODY = ((0, 8), (15, 8), (0, 23), (15, 23))


def hex_id(value: str) -> int:
    return int(value, 16)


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


def read_json(binary: Path, rom: Path, timeout: float, *args: str) -> dict:
    command = [str(binary), *args, f"--rom={rom}", "--format=json"]
    process = subprocess.run(command, capture_output=True, timeout=timeout, text=True)
    if process.returncode:
        raise ValueError(f"z3ed {args[0]} failed ({process.returncode}): {process.stderr[-500:].strip()}")
    return json.loads(process.stdout)


def entrance_records(ow: dict, uw: dict, context: OverworldContext) -> list[dict]:
    dungeon = {hex_id(row["entrance"]): row for row in uw["Dungeon Entrances"]["entrances"]}
    entries = []
    for marker in ow["Overworld Warps"]["warps"]:
        if marker["type"] != "entrance" or marker["deleted"] or marker["is_hole"]:
            continue
        entrance = hex_id(marker["entrance_id"])
        if entrance not in dungeon:
            continue
        screen = hex_id(marker["map_id"])
        match = POSITION.fullmatch(marker["position"])
        if not match or not 0 <= screen < context.capacity:
            raise ValueError("Invalid overworld entrance coordinate or screen")
        x, y = map(int, match.groups())
        parent, _ = context.parent_and_size(screen)
        row = dungeon[entrance]
        entries.append({"entrance_id": entrance, "screen": screen, "area": parent, "x": x, "y": y,
                        "room": hex_id(row["room"]), "dungeon_id": hex_id(row["dungeon_id"]),
                        "name": marker.get("entrance_name", "")})
    return entries


class CampaignAtlas:
    """Resolve candidates from the exact ROM staged for this run."""

    def __init__(self, rom_path: Path, *, z3ed: Path | None = None, timeout: float = 8):
        self.rom_path = Path(rom_path).resolve()
        self.z3ed = z3ed or find_z3ed()
        if self.z3ed is None:
            raise ValueError("z3ed is needed for campaign atlas entrance and door readback")
        if not 0 < timeout <= 60:
            raise ValueError("Atlas command timeout must be between zero and 60 seconds")
        self.timeout = timeout
        rom = self.rom_path.read_bytes()
        self.rom_sha256 = hashlib.sha256(rom).hexdigest()
        self.context = OverworldContext(rom)
        self._entrances = None
        self._rooms = {}
        self._graphs = {}
        self._body_tiles = {}

    def entrances(self, entrance_id: int | None = None) -> list[dict]:
        if self._entrances is None:
            deadline = time.monotonic() + self.timeout
            ow = read_json(self.z3ed, self.rom_path, self.timeout, "overworld-list-warps")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Campaign atlas entrance deadline exhausted")
            uw = read_json(self.z3ed, self.rom_path, remaining, "dungeon-list-entrances")
            self._entrances = entrance_records(ow, uw, self.context)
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
                          "anchor": [row["x"], row["y"]], "rom_sha256": self.rom_sha256}}

    @staticmethod
    def _south_facing_markers() -> set[tuple[int, int, int, int]]:
        # Back-door FindEntrance index $11DA (cell x45, y35) and its right half.
        x, y = overworld_origin(0x23)
        return {(0x43, 0x23, x + cell * 16, y + 35 * 16) for cell in (45, 46)}

    def underworld_exits(self, room_id: int) -> list[dict]:
        """Read outside landing records. Landing pixels are not interior targets."""
        return [row for row in self.context.read_exits() if row["room_id"] == room_id]

    def room_description(self, room_id: int) -> dict:
        if room_id not in self._rooms:
            self._rooms[room_id] = read_json(
                self.z3ed, self.rom_path, self.timeout, "dungeon-describe-room",
                f"--room=0x{room_id:03X}", "--include-relationships")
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
                 for row in room["doors"] if hex_id(row["type_id"]) in EXIT_DOOR_TYPES}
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
                self._graphs[entrance_id] = read_json(
                    self.z3ed, self.rom_path, self.timeout, "dungeon-room-graph",
                    f"--entrance=0x{entrance_id:02X}", "--depth=10")["room_graph"]
            graph = self._graphs[entrance_id]
            choices = paired_door_paths(graph, room, target_room, layer=layer, keys=keys,
                                        blocked=set(blocked))
            origin_x, origin_y = dungeon_origin(room)
            if (choices and origin_x <= observed["x"] < origin_x + 512
                    and origin_y <= observed["y"] < origin_y + 512):
                doors = self.room_description(room)["doors"]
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

    def walkable(self, world: int, x: int, y: int) -> bool:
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
        return self._body_tiles[key][index] in WALK_BASE_TYPES

    def waypoints(self, observed: dict, goal: dict, *, blocked=(), max_nodes: int = 16000) -> list[dict] | None:
        """Bounded same-area normal-walk A*. The real motor still admits each edge."""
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
            return self.walkable(world, x // 8 * 8, y // 8 * 8)

        @lru_cache(maxsize=None)
        def fits_body(point):
            x, y = point
            return pose_in_scope(point) and all(walk_tile(x + px, y + py) for px, py in WALK_BODY)

        def estimated_steps(point):
            return sum((max(0, abs(a - b) - tolerance) + WALK_STEP - 1) // WALK_STEP
                       for a, b in zip(point, target))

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
            for direction, (dx, dy) in DIRECTIONS.items():
                if (x, y, direction) in blocked_edges:
                    continue
                end = x + WALK_STEP * dx, y + WALK_STEP * dy
                if cost + 1 >= distance.get(end, max_nodes + 1) or not fits_body(end):
                    continue
                if not all(walk_tile(x + dx * step + px, y + dy * step + py)
                           for step in (0, 4, 8) for px, py in PROBE_OFFSETS[direction]):
                    continue
                distance[end] = cost + 1
                came_from[end] = point, direction
                heapq.heappush(frontier, (cost + 1 + estimated_steps(end), cost + 1, end))
        return None

    def seam_goal(self, observed: dict, destination_area: int) -> dict | None:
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
