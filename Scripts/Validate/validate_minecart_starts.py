#!/usr/bin/env python3
"""Read-only comparison of compiled minecart starts, sprites, and stop tiles.

Supply the patched ROM and the WLA symbols from that exact build. This checks
initial placement prerequisites, not riding, return routes, or persistence.
Exit codes: 0 = checks passed, 1 = findings, 2 = invalid input.
"""
from __future__ import annotations

import argparse
from collections import deque
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys


GENERATE_DIR = Path(__file__).resolve().parents[1] / "Generate"
sys.path.insert(0, str(GENERATE_DIR))
from generate_water_gate_runtime_tables import (  # noqa: E402
    ROOM_COUNT,
    parse_room_sprites,
    snes_to_pc,
)
from generate_water_fill_table import parse_room_custom_collision  # noqa: E402


TRACK_COUNT = 32
MINECART_ID = 0xA3
STOP_TILES = {0xB7, 0xB8, 0xB9, 0xBA}
RAIL_TILES = frozenset((*range(0xB0, 0xBF), *range(0xD0, 0xD4)))
STOP_BUMPER_DIRS = {
    0xB7: (0, -1),  # North dead-end stop: bumper sits North (0, -1)
    0xB8: (0, 1),   # South dead-end stop: bumper sits South (0, +1)
    0xB9: (-1, 0),  # West dead-end stop: bumper sits West (-1, 0)
    0xBA: (1, 0),   # East dead-end stop: bumper sits East (+1, 0)
}
# Vertical / Horizontal / omni-capable rail subsets for corridor width checks.
VERT_RAIL_TILES = frozenset({0xB1, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6, 0xB7, 0xB8, 0xBB, 0xBC, 0xBD, 0xBE, 0xD0, 0xD1, 0xD2, 0xD3})
HORIZ_RAIL_TILES = frozenset({0xB0, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6, 0xB9, 0xBA, 0xBB, 0xBC, 0xBD, 0xBE, 0xD0, 0xD1, 0xD2, 0xD3})
DEFAULT_SOLID_OBSTACLES = frozenset({
    0x01, 0x02, 0x03, 0x04, 0x0B, 0x26, 0x27, 0x43,
    0x57, 0x58, 0x59, 0x5A, 0x5B, 0x5C, 0x5D, 0x67,
    0x6C, 0x6D, 0x6E, 0x6F, *range(0x70, 0x80),
})
OBJECT_TABLE_PC = 0x0F8000
UW_VECTORS = 0x3D7D8
TRACK_OBJ31_SIZES = frozenset({0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14})
TRACK_OBJ32_SIZES = frozenset(range(3, 11))
TABLE_SYMBOLS = {
    "room": "Oracle_Sprite_Minecart_Prep_TrackStartingRooms",
    "x": "Oracle_Sprite_Minecart_Prep_TrackStartingX",
    "y": "Oracle_Sprite_Minecart_Prep_TrackStartingY",
}


def parse_tracks(raw: str) -> list[int]:
    """Accept comma-separated decimal/0x IDs, inclusive ranges, or all."""
    if raw.strip().lower() == "all":
        return list(range(TRACK_COUNT))
    tracks = set()
    try:
        for token in raw.split(","):
            bounds = token.strip().split("-")
            if len(bounds) == 1:
                tracks.add(int(bounds[0], 0))
            elif len(bounds) == 2:
                start, end = (int(value, 0) for value in bounds)
                if start > end:
                    raise ValueError("reversed range")
                tracks.update(range(start, end + 1))
            else:
                raise ValueError("invalid range")
        if not tracks or min(tracks) < 0 or max(tracks) >= TRACK_COUNT:
            raise ValueError("track IDs must be 0 through 31")
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Invalid --tracks {raw!r}: {exc}") from exc
    return sorted(tracks)


def read_start_tables(data: bytes, symbols_text: str) -> tuple[list[dict], dict]:
    """Read all 32 entries from each required WLA label; never use ASM text."""
    labels = {}
    section = None
    for number, raw in enumerate(symbols_text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("["):
            section = line
            continue
        if section != "[labels]":
            continue
        match = re.fullmatch(r"([0-9a-fA-F]{2}):([0-9a-fA-F]{4})\s+(\S+)", line)
        if not match:
            raise ValueError(f"Malformed WLA label at line {number}")
        name = match[3]
        if name not in TABLE_SYMBOLS.values():
            continue
        address = int(match[1] + match[2], 16)
        if name in labels:
            raise ValueError(f"Duplicate WLA label: {name}")
        labels[name] = address

    tables, addresses = {}, {}
    for field, name in TABLE_SYMBOLS.items():
        if name not in labels:
            raise ValueError(f"Missing WLA label: {name}")
        address = labels[name]
        bank, offset = address >> 16, address & 0xFFFF
        if bank in (0x7E, 0x7F) or offset < 0x8000 or offset + TRACK_COUNT * 2 > 0x10000:
            raise ValueError(f"Table is not a contiguous LoROM span: {name}")
        pc = snes_to_pc(address)
        if pc + TRACK_COUNT * 2 > len(data):
            raise ValueError(f"Table extends beyond ROM: {name}")
        tables[field] = [int.from_bytes(data[pc + i * 2:pc + i * 2 + 2], "little")
                         for i in range(TRACK_COUNT)]
        addresses[field] = {"symbol": name, "snes_address": f"0x{address:06X}"}
    return ([{field: values[i] for field, values in tables.items()}
             for i in range(TRACK_COUNT)], addresses)


def collect_placements(data: bytes) -> list[dict]:
    placements = []
    for room in range(ROOM_COUNT):
        for index, sprite in enumerate(parse_room_sprites(data, room)):
            if sprite.spr_id == MINECART_ID:
                placements.append({
                    "room": room, "record_index": index, "subtype": sprite.subtype,
                    "layer": sprite.layer,
                    "x": (room % 16) * 512 + sprite.x * 16,
                    "y": (room // 16) * 512 + sprite.y * 16,
                })
    return placements


def _parse_room_track_objects(data: bytes, room: int) -> list[tuple[int, int]]:
    """Extract 2x2 Tile8 anchor coordinates of object-ID $31/$32 track pieces."""
    ptr_off = OBJECT_TABLE_PC + room * 3
    if ptr_off + 3 > len(data):
        return []
    snes = data[ptr_off] | (data[ptr_off + 1] << 8) | (data[ptr_off + 2] << 16)
    pc = snes_to_pc(snes)
    if pc < 0 or pc + 4 > len(data):
        return []
    pos = pc + 2  # Skip 2-byte floor/layout header.
    limit = min(len(data), pc + 4096)
    in_door_list = False
    layer = 0
    anchors = []
    while pos + 1 < limit and layer < 3:
        b1, b2 = data[pos], data[pos + 1]
        if b1 == 0xFF and b2 == 0xFF:
            pos += 2
            layer += 1
            in_door_list = False
            continue
        if layer == 2 and b1 == 0xF0 and b2 == 0xFF:
            pos += 2
            in_door_list = True
            continue
        if in_door_list:
            pos += 2
            continue
        if pos + 2 >= limit:
            break
        b3 = data[pos + 2]
        pos += 3
        if b1 < 0xFC and b3 < 0xF8 and b3 in (0x31, 0x32):
            size = ((b1 & 3) << 2) | (b2 & 3)
            if (b3 == 0x31 and size in TRACK_OBJ31_SIZES) or (b3 == 0x32 and size in TRACK_OBJ32_SIZES):
                anchors.append((b1 >> 2, b2 >> 2))
    return anchors


def build_rail_rooms(data: bytes) -> dict[int, dict[tuple[int, int], int]]:
    """Build per-room (col, row) rail maps combining custom collision and $31/$32 track objects."""
    rail_rooms: dict[int, dict[tuple[int, int], int]] = {}
    for room in range(ROOM_COUNT):
        pts: dict[tuple[int, int], int] = {}
        try:
            custom = parse_room_custom_collision(data, room)
        except (IndexError, ValueError):
            custom = {}
        for off, val in custom.items():
            if val in RAIL_TILES:
                pos = off & 0xFFF
                pts[(pos % 64, pos // 64)] = val
        for ax, ay in _parse_room_track_objects(data, room):
            for dx in (0, 1):
                for dy in (0, 1):
                    col, row = ax + dx, ay + dy
                    if 0 <= col < 64 and 0 <= row < 64:
                        pts.setdefault((col, row), 0xB0)
        if pts:
            rail_rooms[room] = pts
    return rail_rooms


def reachable_track_cells(rail_rooms: dict[int, dict[tuple[int, int], int]],
                          start_room: int, start_x: int, start_y: int) -> set[tuple[int, int, int]]:
    """Stop-aware BFS across intra-room rails and aligned dungeon room boundaries."""
    if start_room <= 0 or start_room >= ROOM_COUNT:
        return set()
    pts = rail_rooms.get(start_room, {})
    if not pts:
        return set()
    tx = (start_x - (start_room % 16) * 512) // 8
    ty = (start_y - (start_room // 16) * 512) // 8
    seeds = [
        (start_room, tx + dx, ty + dy)
        for dx in range(-2, 3) for dy in range(-2, 3)
        if (tx + dx, ty + dy) in pts
    ]
    seen = set(seeds)
    frontier = deque(seeds)
    while frontier:
        rm, x, y = frontier.popleft()
        cur = rail_rooms.get(rm, {})
        val = cur.get((x, y))
        stop_dir = STOP_BUMPER_DIRS.get(val)
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            if stop_dir == (dx, dy) and cur.get((x + dx, y + dy)) != val:
                continue
            nx, ny = x + dx, y + dy
            if (nx, ny) in cur:
                if (rm, nx, ny) not in seen:
                    seen.add((rm, nx, ny))
                    frontier.append((rm, nx, ny))
            elif rm < 0x100:
                if nx < 0 and (rm % 16) > 0:
                    nbr = (rm - 1, 63, ny)
                elif nx >= 64 and (rm % 16) < 15:
                    nbr = (rm + 1, 0, ny)
                elif ny < 0 and rm >= 0x10:
                    nbr = (rm - 0x10, nx, 63)
                elif ny >= 64 and rm + 0x10 < 0x100:
                    nbr = (rm + 0x10, nx, 0)
                else:
                    nbr = None
                if nbr is not None and (nbr[1], nbr[2]) in rail_rooms.get(nbr[0], {}) and nbr not in seen:
                    seen.add(nbr)
                    frontier.append(nbr)
    return seen


def check_track_room_bindings(starts: list[dict], placements: list[dict],
                              rail_rooms: dict[int, dict[tuple[int, int], int]],
                              tracks: list[int]) -> list[dict]:
    """Flag $A3 placements whose subtype's TrackStartingRooms mismatches or cannot reach that room."""
    track_set = set(tracks)
    reach_cache: dict[int, set[tuple[int, int, int]]] = {}
    issues = []
    for p in placements:
        subtype = p["subtype"]
        rm = p["room"]
        if subtype >= TRACK_COUNT:
            issues.append({
                "code": "invalid_minecart_subtype",
                "tracks": [subtype],
                "room": f"0x{rm:03X}",
                "placement": p,
                "message": f"Room $0x{rm:03X} $A3 sprite subtype {subtype} exceeds 0..31 track table",
            })
            continue
        if subtype not in track_set:
            continue
        start = starts[subtype]
        start_room = start["room"]
        if start_room == 0:
            issues.append({
                "code": "disabled_track_placement",
                "tracks": [subtype],
                "room": f"0x{rm:03X}",
                "placement": p,
                "message": f"Room 0x{rm:03X} places $A3 subtype {subtype}, but TrackStartingRooms[{subtype}] == $0000",
            })
            continue
        if rm == start_room:
            continue
        if subtype not in reach_cache:
            reach_cache[subtype] = reachable_track_cells(rail_rooms, start_room, start["x"], start["y"])
        seen = reach_cache[subtype]
        ptx = (p["x"] - (rm % 16) * 512) // 8
        pty = (p["y"] - (rm // 16) * 512) // 8
        connected = any((rm, ptx + dx, pty + dy) in seen for dx in range(-1, 3) for dy in range(-1, 3))
        if not connected:
            reachable_rooms = sorted({f"0x{r:03X}" for r, _, _ in seen})
            issues.append({
                "code": "track_room_mismatch",
                "tracks": [subtype],
                "room": f"0x{rm:03X}",
                "start_room": f"0x{start_room:03X}",
                "reachable_rooms": reachable_rooms,
                "placement": p,
                "message": (
                    f"Room 0x{rm:03X} places $A3 subtype {subtype}, but TrackStartingRooms[{subtype}] "
                    f"is 0x{start_room:03X} with no connected rail path to 0x{rm:03X}"
                ),
            })
    return issues


def _solid_obstacles_from_rom(data: bytes) -> frozenset[int]:
    if len(data) < UW_VECTORS + 512:
        return DEFAULT_SOLID_OBSTACLES
    vectors = [int.from_bytes(data[i:i + 2], "little")
               for i in range(UW_VECTORS, UW_VECTORS + 512, 2)]
    solid_vec = vectors[1]
    if solid_vec == 0:
        return DEFAULT_SOLID_OBSTACLES
    rom_solids = {attr for attr, vec in enumerate(vectors) if vec == solid_vec and attr not in RAIL_TILES}
    return DEFAULT_SOLID_OBSTACLES | rom_solids


def _read_room_base_grids_via_z3ed(z3ed: str, rom_path: Path, rooms: list[int]) -> tuple[dict[int, bytearray], str]:
    if not shutil.which(z3ed):
        return {}, "custom-collision-only (z3ed executable not found)"
    grids: dict[int, bytearray] = {}
    for room in rooms:
        result = subprocess.run(
            [z3ed, "dungeon-tile-types", f"--room=0x{room:X}", f"--rom={rom_path}", "--layer=both", "--format=json"],
            capture_output=True, text=True,
        )
        if result.returncode != 0 or "{" not in result.stdout:
            return {}, f"custom-collision-only (z3ed dungeon-tile-types failed on 0x{room:03X})"
        report = json.loads(result.stdout[result.stdout.index("{"):])
        upper = [layer for layer in report.get("layers", []) if layer.get("layer") == "upper"]
        if upper:
            grids[room] = bytearray(b"".join(bytes.fromhex(r) for r in upper[0]["rows"]))
    return grids, "combined dungeon-tile-types + custom collision"


def check_rail_clearance(grids_by_room: dict[int, bytes | bytearray],
                         custom_rails_by_room: dict[int, dict[tuple[int, int], int]],
                         solid_attrs: frozenset[int] = DEFAULT_SOLID_OBSTACLES) -> dict:
    """Inspect custom collision rails ($B0-$BE, $D0-$D3) against walls along Link's seated box."""
    findings = []
    rooms_checked = sorted(custom_rails_by_room)
    for room in rooms_checked:
        cc_rails = custom_rails_by_room[room]
        grid = grids_by_room.get(room)
        if grid is None or len(grid) != 4096:
            grid = bytearray(4096)
            for (cx, cy), val in cc_rails.items():
                if 0 <= cx < 64 and 0 <= cy < 64:
                    grid[cy * 64 + cx] = val

        def at(c: int, r: int) -> int:
            if 0 <= c < 64 and 0 <= r < 64:
                return grid[r * 64 + c]
            return 0x02

        def is_rail(c: int, r: int) -> bool:
            return (c, r) in cc_rails or at(c, r) in RAIL_TILES

        def is_solid(c: int, r: int) -> bool:
            return 0 <= c < 64 and 0 <= r < 64 and at(c, r) in solid_attrs

        seen_ports = set()
        for (x, y), rail_attr in sorted(cc_rails.items()):
            bumper_dir = STOP_BUMPER_DIRS.get(rail_attr)
            left_rail, right_rail = is_rail(x - 1, y), is_rail(x + 1, y)
            up_rail, down_rail = is_rail(x, y - 1), is_rail(x, y + 1)

            # 1) Narrow 2-Tile8 (16px) rim port bounded on both opposite flanks by solid walls.
            if (rail_attr in VERT_RAIL_TILES and not left_rail and right_rail and not is_rail(x + 2, y)
                    and is_solid(x - 1, y) and is_solid(x + 2, y)):
                key = (room, "V", x, y)
                if key not in seen_ports:
                    seen_ports.add(key)
                    findings.append({
                        "code": "narrow_rim_port",
                        "severity": "warning",
                        "room": f"0x{room:03X}",
                        "tile8": [x, y],
                        "rail_attr": f"0x{rail_attr:02X}",
                        "obstacle_tile8": [[x - 1, y], [x + 2, y]],
                        "obstacle_attrs": [f"0x{at(x - 1, y):02X}", f"0x{at(x + 2, y):02X}"],
                        "message": f"2-Tile8 vertical rim port at ({x},{y}) has 0px lateral DragPlayer margin between walls",
                    })
                    continue
            if (rail_attr in HORIZ_RAIL_TILES and not up_rail and down_rail and not is_rail(x, y + 2)
                    and is_solid(x, y - 1) and is_solid(x, y + 2)):
                key = (room, "H", x, y)
                if key not in seen_ports:
                    seen_ports.add(key)
                    findings.append({
                        "code": "narrow_rim_port",
                        "severity": "warning",
                        "room": f"0x{room:03X}",
                        "tile8": [x, y],
                        "rail_attr": f"0x{rail_attr:02X}",
                        "obstacle_tile8": [[x, y - 1], [x, y + 2]],
                        "obstacle_attrs": [f"0x{at(x, y - 1):02X}", f"0x{at(x, y + 2):02X}"],
                        "message": f"2-Tile8 horizontal rim port at ({x},{y}) pins Link vertically between walls",
                    })
                    continue

            # 2) Seated rider 1-Tile8 narrow corridor wall collision (16px body vs 8px track).
            if rail_attr in VERT_RAIL_TILES and not left_rail and not right_rail:
                for dx, label in ((-1, "W"), (1, "E")):
                    if bumper_dir != (dx, 0) and is_solid(x + dx, y):
                        findings.append({
                            "code": "rail_corridor_too_narrow",
                            "severity": "snag",
                            "room": f"0x{room:03X}",
                            "tile8": [x, y],
                            "rail_attr": f"0x{rail_attr:02X}",
                            "side": label,
                            "obstacle_tile8": [x + dx, y],
                            "obstacle_attr": f"0x{at(x + dx, y):02X}",
                            "message": f"1-Tile8 vertical rail at ({x},{y}) touches solid 0x{at(x + dx, y):02X} on {label} inside 16px body width",
                        })

            # 3) Minecart_SeatPlayer puts Link_Y = Cart_Y - 11: probes 3px into row (y - 1).
            if not up_rail and bumper_dir != (0, -1) and is_solid(x, y - 1):
                findings.append({
                    "code": "overhead_seat_clip",
                    "severity": "snag",
                    "room": f"0x{room:03X}",
                    "tile8": [x, y],
                    "rail_attr": f"0x{rail_attr:02X}",
                    "side": "N",
                    "obstacle_tile8": [x, y - 1],
                    "obstacle_attr": f"0x{at(x, y - 1):02X}",
                    "message": f"Seated Link probe (Cart_Y-3) at top rail edge ({x},{y}) clips overhead solid 0x{at(x, y - 1):02X} at ({x},{y - 1})",
                })

            # 4) Lateral/bottom wall directly adjacent to track edge (0px margin for DragPlayer +-2px).
            for dx, dy, label in ((-1, 0, "W"), (1, 0, "E"), (0, 1, "S")):
                if bumper_dir == (dx, dy) or is_rail(x + dx, y + dy):
                    continue
                if is_solid(x + dx, y + dy):
                    findings.append({
                        "code": "adjacent_wall_snag_risk",
                        "severity": "snag",
                        "room": f"0x{room:03X}",
                        "tile8": [x, y],
                        "rail_attr": f"0x{rail_attr:02X}",
                        "side": label,
                        "obstacle_tile8": [x + dx, y + dy],
                        "obstacle_attr": f"0x{at(x + dx, y + dy):02X}",
                        "message": f"Rail at ({x},{y}) abuts solid 0x{at(x + dx, y + dy):02X} on {label} with 0px DragPlayer clearance margin",
                    })

    snag_count = sum(1 for row in findings if row["severity"] == "snag")
    warning_count = sum(1 for row in findings if row["severity"] == "warning")
    return {
        "rooms_checked": [f"0x{r:03X}" for r in rooms_checked],
        "finding_count": len(findings),
        "snag_count": snag_count,
        "warning_count": warning_count,
        "findings": findings,
    }


def check_starts(starts: list[dict], placements: list[dict], collisions: dict,
                 tracks: list[int], rail_rooms: dict[int, dict[tuple[int, int], int]] | None = None) -> dict:
    """Keep initial matches separate from same-subtype return placements."""
    results, issues, tuples = [], [], {}
    for track in tracks:
        start = starts[track]
        room, x, y = (start[field] for field in ("room", "x", "y"))
        candidates = [p for p in placements if p["subtype"] == track]
        matches = [p for p in candidates if all(p[k] == start[k] for k in ("room", "x", "y"))]
        row = {"track": track, "start": start, "placements": candidates,
               "initial_matches": matches, "initial_match_count": len(matches),
               "status": "disabled" if room == 0 else "pass"}
        results.append(row)
        if room == 0:
            continue  # Room zero is the runtime's reserved/disabled sentinel.
        tuples.setdefault((room, x, y), []).append(track)
        local_issues = []
        if room >= ROOM_COUNT:
            local_issues.append(("invalid_start_room", f"Room ${room:04X} is outside the room table"))
        local_x, local_y = x - (room % 16) * 512, y - (room // 16) * 512
        valid_xy = 0 <= local_x < 512 and 0 <= local_y < 512 and x % 8 == 0 and y % 8 == 0
        if not valid_xy:
            local_issues.append(("invalid_start_coordinates", "Start is outside its room or not aligned to an 8px tile"))
        if not matches:
            local_issues.append(("missing_initial_placement", "No A3 sprite of this subtype matches the starting room and coordinates"))
        elif len(matches) > 1:
            local_issues.append(("multiple_initial_placements", "More than one A3 sprite matches this starting tuple"))
        if room < ROOM_COUNT and valid_xy:
            tile_x, tile_y = local_x // 8, local_y // 8
            row["tile"] = [tile_x, tile_y]
            # Custom collision offsets include the layer ($0000 or $1000).
            layers = sorted({p["layer"] for p in matches}) if matches else [0]
            row["stop_samples"] = [
                {"layer": layer, "collision": collisions.get(room, {}).get(layer * 0x1000 + tile_y * 64 + tile_x)}
                for layer in layers
            ]
            if any(sample["collision"] not in STOP_TILES for sample in row["stop_samples"]):
                local_issues.append(("initial_point_not_on_stop", "Initial point lacks an authored B7-BA stop on its placement layer"))
        if local_issues:
            row["status"] = "fail"
            issues.extend({"code": code, "tracks": [track], "message": message}
                          for code, message in local_issues)
    for start_tuple, owners in tuples.items():
        if len(owners) > 1:
            issues.append({"code": "duplicate_start_tuple", "tracks": owners,
                           "start": dict(zip(("room", "x", "y"), start_tuple)),
                           "message": "Selected tracks share the same nonzero initial room and coordinates"})
            for row in results:
                if row["track"] in owners:
                    row["status"] = "fail"
    stop_coords: dict[tuple[int, int, int, int], list[int]] = {}
    selected_set = set(tracks)
    for p in placements:
        stop_coords.setdefault((p["room"], p["x"], p["y"], p["layer"]), []).append(p["subtype"])
    for (rm, px, py, layer), subs in sorted(stop_coords.items()):
        distinct = sorted(set(subs))
        if len(distinct) > 1 and any(s in selected_set for s in distinct):
            flagged = [s for s in distinct if s in selected_set]
            issues.append({
                "code": "duplicate_stop_placement",
                "tracks": distinct,
                "room": f"0x{rm:03X}",
                "layer": layer,
                "message": (
                    f"Room 0x{rm:03X} layer {layer} places multiple distinct minecart subtypes "
                    f"{distinct} at the same stop ({px}, {py})"
                ),
            })
            for row in results:
                if row["track"] in flagged:
                    row["status"] = "fail"
    if rail_rooms is not None:
        binding_issues = check_track_room_bindings(starts, placements, rail_rooms, tracks)
        issues.extend(binding_issues)
        bad_tracks = {t for issue in binding_issues for t in issue["tracks"]}
        for row in results:
            if row["track"] in bad_tracks:
                row["status"] = "fail"
    return {"status": "fail" if issues else "pass", "selected_tracks": tracks,
            "tracks": results, "issues": issues, "issue_count": len(issues)}


def audit_rom(rom_path: Path, symbols_path: Path, tracks: list[int],
              check_clearance: bool = False, z3ed: str = "z3ed",
              base_grids: dict[int, bytes | bytearray] | None = None) -> dict:
    data, symbols = rom_path.read_bytes(), symbols_path.read_bytes()
    # Asar can extend Oracle past its original ROM size by a partial bank.
    # Bounds checks belong to the tables being read, not the whole-file size.
    starts, addresses = read_start_tables(data, symbols.decode("utf-8"))
    placements = collect_placements(data)
    collisions = {room: parse_room_custom_collision(data, room)
                  for room in {starts[t]["room"] for t in tracks} if 0 < room < ROOM_COUNT}
    rail_rooms = build_rail_rooms(data)
    report = check_starts(starts, placements, collisions, tracks, rail_rooms=rail_rooms)

    limits = [
        "Requires WLA symbols from this exact ROM build; freshness is not independently proven.",
        "Checks custom collision stops, initial placements, and stop-aware cross-room track connectivity.",
        "Only selected tracks participate in duplicate-start and track-room checks; room-zero tracks are disabled.",
    ]
    if check_clearance:
        custom_rails_by_room: dict[int, dict[tuple[int, int], int]] = {}
        for room in range(ROOM_COUNT):
            try:
                cc = parse_room_custom_collision(data, room)
            except (IndexError, ValueError):
                continue
            pts = {(off % 64, off // 64): val for off, val in cc.items()
                   if off < 0x1000 and val in RAIL_TILES}
            if pts:
                custom_rails_by_room[room] = pts
        target_rooms = sorted(custom_rails_by_room)
        if base_grids is not None:
            grids_by_room = {rm: bytearray(g) for rm, g in base_grids.items()}
            clearance_source = "caller-supplied room collision grids"
        else:
            grids_by_room, clearance_source = _read_room_base_grids_via_z3ed(z3ed, rom_path, target_rooms)
        for rm, pts in custom_rails_by_room.items():
            if rm in grids_by_room:
                for (cx, cy), val in pts.items():
                    grids_by_room[rm][cy * 64 + cx] = val
        clearance = check_rail_clearance(grids_by_room, custom_rails_by_room, _solid_obstacles_from_rom(data))
        clearance["source"] = clearance_source
        report["clearance"] = clearance
        if clearance["snag_count"] > 0:
            report["status"] = "fail"
            report["issues"].extend({
                "code": row["code"],
                "tracks": [],
                "room": row["room"],
                "tile8": row["tile8"],
                "message": row["message"],
            } for row in clearance["findings"] if row["severity"] == "snag")
            report["issue_count"] = len(report["issues"])
        limits.append(f"Clearance check inspects custom-collision rail tiles ({clearance_source}); dynamic switches/pegs require runtime state.")
    else:
        limits.append("Clearance and riding physics are unchecked unless --check-clearance is supplied.")

    report.update({
        "rom": str(rom_path.resolve()), "rom_sha256": hashlib.sha256(data).hexdigest(),
        "symbols": str(symbols_path.resolve()), "symbols_sha256": hashlib.sha256(symbols).hexdigest(),
        "compiled_track_count": TRACK_COUNT, "rooms_scanned": ROOM_COUNT,
        "minecart_placement_count": len(placements), "table_addresses": addresses,
        "limits": limits,
    })
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True, help="Patched, unheadered ROM to read")
    parser.add_argument("--symbols", type=Path, required=True, help="WLA .sym from this exact build")
    parser.add_argument("--tracks", type=parse_tracks, default=parse_tracks("0-3"), help="IDs/ranges or all (default: 0-3)")
    parser.add_argument("--check-clearance", action="store_true", help="Inspect custom rail tiles against adjacent solid walls along Link's seated box")
    parser.add_argument("--z3ed", default="z3ed", help="z3ed binary for base room collision expansion when --check-clearance is set")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args(argv)
    try:
        report = audit_rom(args.rom, args.symbols, args.tracks,
                           check_clearance=args.check_clearance, z3ed=args.z3ed)
    except (OSError, ValueError, IndexError) as exc:
        report = {"status": "error", "error": str(exc)}
    if args.json or args.format == "json":
        print(json.dumps(report, indent=2))
    elif report["status"] == "error":
        print(f"[error] {report['error']}", file=sys.stderr)
    else:
        for row in report["tracks"]:
            start = row["start"]
            print(f"[{row['status']}] track {row['track']}: room ${start['room']:04X}, "
                  f"X ${start['x']:04X}, Y ${start['y']:04X}; {row['initial_match_count']} initial match(es)")
        if "clearance" in report:
            cl = report["clearance"]
            print(f"[clearance] {len(cl['rooms_checked'])} room(s) ({cl['source']}): "
                  f"{cl['snag_count']} snag(s), {cl['warning_count']} port warning(s)")
        for issue in report["issues"]:
            print(f"[error] tracks {issue['tracks']}: {issue['code']}: {issue['message']}")
        print(f"{report['issue_count']} finding(s).")
    return {"pass": 0, "fail": 1, "error": 2}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
