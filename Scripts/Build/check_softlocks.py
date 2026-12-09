#!/usr/bin/env python3
"""Static dungeon softlock lint.

Room sets come from Data/dungeon_metadata.json, Data/location_registry.json and
Data/dungeons/expanded_dungeons.json. Doors, chests, pots, sprite keys, stairs
and hole bytes are not in those files; they are read from a ROM with read-only
z3ed commands. This script never writes a ROM.

Pits in RoomsWithPitDamage(_Ext) rooms cost a heart and do not drop, unless
the room has warp tiles, $E3 ForcedDropPit tiles (both read the hole byte) or
custom collision (which can hold $E3 cells this reader does not see).

Rules, per dungeon:
  key_deficit        obtainable small keys < unique small-key doors
  key_behind_lock    a small-key door is never opened; its keys sit behind it
  big_key_missing    a big-key door or big chest has no big key
  big_key_late       the big key is only behind a big-key door, or inside the big chest
  one_way_trap       a pit/hole, one-way shutter or ledge lands with no path
                     to an exit or a forward goal (the boss, when one is known)
  unreachable_room   no door, stair or warp from the entrance reaches the room
  unreachable_reward a chest or key sits in an unreachable room

"fact" is a closed reading of the graph. "suspect" means a describe failed
(D4 water rooms need a runtime water state z3ed will not assume), a hole byte
has no pit, a ledge was inferred from rim tiles, or a one-sided shutter's
facing was not traced. Intra-room pockets are not proven. Bomb, dash and
kill-shutter requirements are not modeled; those doors count as passable.

Allowlist: ALLOWLIST below. Each entry needs dungeon, rule and a non-empty
reason. room may be an int, "$HH", or omitted. Allowlisted rows are printed
and do not fail the process.

  python3 Scripts/Build/check_softlocks.py
  python3 Scripts/Build/check_softlocks.py --json
  python3 Scripts/Build/check_softlocks.py --dungeon D1_mushroom_grotto
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Sequence

_BUILD = Path(__file__).resolve().parent
_REPO = _BUILD.parents[1]
_QA = _REPO / "Scripts" / "QA"
_ROOMS = _REPO / "Scripts" / "Rooms"
for _path in (_BUILD, _QA, _ROOMS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from check_progression_graph import parse_hex  # noqa: E402
import layer_lint  # noqa: E402
from alttp_room_corpus import (  # noqa: E402
    BIG_KEY_DOOR_IDS,
    CARDINAL_DELTA,
    EXIT_OR_MARKER_DOOR_IDS,
    OBJECT_BUCKET_MAP,
    POT_ITEM_SMALL_KEY,
    SMALL_KEY_DOOR_IDS,
    SMALL_KEY_STAIR_IDS,
    is_outer_door,
)

# layer_lint.PIT_TILE_TYPE is the underworld pit. Ledges are 0x28-0x2F there.
# player2.asm names 0x28 north, 0x29 south, and 0x2A/0x2B as side hops.
PIT_TILE = layer_lint.PIT_TILE_TYPE
LEDGE_NORTH = 0x28
LEDGE_SOUTH = 0x29
LEDGE_SIDE = frozenset({0x2A, 0x2B})
PIT_OBJECTS = frozenset(oid for oid, bucket in OBJECT_BUCKET_MAP.items() if bucket == "pit_or_hole")
ONE_WAY_SHUTTER_IDS = frozenset({0x34, 0x36, 0x38, 0x48, 0x4A})
DOUBLE_SHUTTER_IDS = frozenset({0x18, 0x42, 0x44})
PLAIN_DOOR_IDS = frozenset({0x00, 0x02, 0x08, 0x28, 0x2A, 0x2E, 0x30, 0x32, 0x1A, 0x40})
EXPLICIT_ROOM_DOOR = 0x46
SPRITE_SMALL_KEY = 0xE4
SPRITE_BIG_KEY = 0xE5
BIG_CHEST_OBJECT = 0xFB1
LEDGE_RIM_SUSPECT = 16
# Rooms whose pits cost a heart and respawn Link in-room instead of using the
# hole byte. Dungeons/sky_pit_damage.asm moves the table to $33:F860 (zero
# terminated in the free bank); an unpatched ROM keeps 57 words at $00:990C.
PIT_DAMAGE_EXT_PC = 0x19F860
PIT_DAMAGE_BASE_PC = 0x00190C
PIT_DAMAGE_BASE_WORDS = 57
PIT_DAMAGE_MAX_WORDS = 128
# Sky rooms list pit damage but their $E3 ForcedDropPit tiles still drop.
FORCED_DROP_PIT_TILE = 0xE3
# Warp tiles read the same hole byte and skip the pit-damage test.
WARP_TILE = 0x4B
WARP_OBJECTS = frozenset(oid for oid, bucket in OBJECT_BUCKET_MAP.items() if bucket == "warp_tile")
MAX_SEARCH_STATES = 250_000
DEFAULT_ROM = Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168x.sfc")
GAP_RULES = frozenset({
    "key_deficit",
    "key_behind_lock",
    "big_key_missing",
    "big_key_late",
    "unreachable_room",
    "unreachable_reward",
})

# Intended exceptions. A finding is suppressed when dungeon, rule and room
# match. `room` may be omitted to match every room. `reason` is required and
# is copied into the report. Example:
# {"dungeon": "D1_mushroom_grotto", "rule": "one_way_trap", "room": "$009",
#  "reason": "Red turnstile drop is the designed shortcut back to the hub."}
ALLOWLIST: tuple[dict[str, Any], ...] = (
    {
        "dungeon": "D3_kalyxo_castle",
        "rule": "big_key_missing",
        "room": "$029",
        "reason": "Kalyxo Castle Big Key (item 0x32) lives in basement room $0080, outside this 14-room set.",
    },
    {
        "dungeon": "D5_glacia_estate",
        "rule": "stair_unresolved",
        "room": "$0CC",
        "reason": "Stair index 1 at (50,41) targets expanded room $012F via OOSR 16-bit stair override (Tests/test_oosr_16bit_stairs.py).",
    },
)


@dataclass(frozen=True)
class Edge:
    src: int
    dst: int
    kind: str
    lock: str | None = None
    one_way: bool = False
    key_id: str | None = None
    certain: bool = True


@dataclass(frozen=True)
class KeySource:
    room: int
    kind: str
    origin: str
    certain: bool = True
    in_big_chest: bool = False


@dataclass(frozen=True)
class Reward:
    room: int
    name: str
    needs_big_key: bool = False
    certain: bool = True


@dataclass
class DungeonSpec:
    dungeon_id: str
    name: str
    rooms: set[int]
    entrance: int | None
    boss_room: int | None = None
    big_chest_room: int | None = None
    object_counts: dict[int, int] = field(default_factory=dict)


@dataclass
class DungeonGraph:
    dungeon_id: str
    name: str
    rooms: set[int]
    entrance: int
    exits: set[int]
    goals: set[int]
    edges: list[Edge]
    keys: list[KeySource]
    rewards: list[Reward]
    internal_barriers: list[Edge] = field(default_factory=list)
    incomplete_rooms: set[int] = field(default_factory=set)
    notes: list["Finding"] = field(default_factory=list)
    search_truncated: bool = False
    connectivity_loaded: bool = True
    entrance_assumed: bool = False


@dataclass(frozen=True)
class Finding:
    dungeon: str
    rule: str
    room: int | None
    status: str
    message: str
    allowlisted: bool = False
    allow_reason: str | None = None

    @property
    def room_hex(self) -> str:
        return "-" if self.room is None else f"${self.room:03X}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "dungeon": self.dungeon,
            "rule": self.rule,
            "room": self.room_hex,
            "room_id": self.room,
            "status": self.status,
            "message": self.message,
            "allowlisted": self.allowlisted,
            "allow_reason": self.allow_reason,
        }


def room_hex(room: int) -> str:
    return f"${room:03X}"


def _hex_id(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return parse_hex(value)
    except (TypeError, ValueError):
        return None


def _as_int(value: Any, default: int = 0) -> int:
    if value is None or value == "":
        return default
    if isinstance(value, int):
        return value
    try:
        return int(str(value).strip(), 0)
    except ValueError:
        return default


def validate_allowlist(rows: Sequence[dict[str, Any]]) -> None:
    for row in rows:
        if not str(row.get("reason", "")).strip():
            raise ValueError(f"allowlist entry needs a reason: {row!r}")
        if "dungeon" not in row or "rule" not in row:
            raise ValueError(f"allowlist entry needs dungeon and rule: {row!r}")


def _allow_room(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if text in ("", "*", "-"):
        return None
    return parse_hex(text)


def allow_reason(finding: Finding, allowlist: Sequence[dict[str, Any]]) -> str | None:
    for row in allowlist:
        if row["dungeon"] not in (finding.dungeon, "*"):
            continue
        if row["rule"] not in (finding.rule, "*"):
            continue
        room = _allow_room(row.get("room"))
        if room is not None and room != finding.room:
            continue
        return str(row["reason"]).strip()
    return None


def apply_allowlist(
    findings: Sequence[Finding], allowlist: Sequence[dict[str, Any]] | None = None
) -> list[Finding]:
    rows = ALLOWLIST if allowlist is None else allowlist
    validate_allowlist(rows)
    applied: list[Finding] = []
    for finding in findings:
        reason = allow_reason(finding, rows)
        if reason:
            applied.append(replace(finding, allowlisted=True, allow_reason=reason))
        else:
            applied.append(finding)
    return applied


def _popcount(mask: int) -> int:
    return bin(mask).count("1")


def _note(graph: DungeonGraph, rule: str, room: int | None, message: str) -> None:
    graph.notes.append(Finding(graph.dungeon_id, rule, room, "suspect", message))


def explore(graph: DungeonGraph) -> dict[str, Any]:
    """Spend one small key per barrier. The big key is a boolean, never taken from a big chest."""
    small_keys = [key for key in graph.keys if key.kind == "small" and not key.in_big_chest]
    room_keys: dict[int, int] = defaultdict(int)
    for index, key in enumerate(small_keys):
        room_keys[key.room] |= 1 << index
    big_rooms = {key.room for key in graph.keys if key.kind == "big" and not key.in_big_chest}
    ordered_ids = sorted({edge.key_id for edge in graph.edges if edge.lock == "small_key" and edge.key_id})
    barrier_bit = {key_id: 1 << index for index, key_id in enumerate(ordered_ids)}
    outgoing: dict[int, list[Edge]] = defaultdict(list)
    for edge in graph.edges:
        outgoing[edge.src].append(edge)
        if not edge.one_way and edge.src != edge.dst:
            outgoing[edge.dst].append(edge)

    start = (graph.entrance, 0, room_keys.get(graph.entrance, 0), graph.entrance in big_rooms)
    seen = {start}
    queue: deque[tuple[int, int, int, bool]] = deque([start])
    reached = {graph.entrance}
    opened: set[str] = set()
    got_big = start[3]
    truncated = False
    while queue:
        if len(seen) > MAX_SEARCH_STATES:
            truncated = True
            break
        room, opened_mask, key_mask, has_big = queue.popleft()
        for edge in outgoing[room]:
            if room == edge.src:
                nxt = edge.dst
            elif room == edge.dst and not edge.one_way:
                nxt = edge.src
            else:
                continue
            next_opened = opened_mask
            if edge.lock == "big_key" and not has_big:
                continue
            if edge.lock == "small_key" and edge.key_id:
                bit = barrier_bit[edge.key_id]
                if not (opened_mask & bit):
                    if _popcount(key_mask) - _popcount(opened_mask) < 1:
                        continue
                    next_opened |= bit
            state = (nxt, next_opened, key_mask | room_keys.get(nxt, 0), has_big or nxt in big_rooms)
            if state in seen:
                continue
            seen.add(state)
            queue.append(state)
            reached.add(nxt)
            got_big = got_big or state[3]
            if edge.key_id and next_opened != opened_mask:
                opened.add(edge.key_id)
    graph.search_truncated = truncated
    return {"reached": reached, "opened": opened, "got_big": got_big, "truncated": truncated}


def _structural_reach(graph: DungeonGraph, origin: int) -> set[int]:
    """Directed walk. Locks are ignored: a key door is still a way out."""
    outgoing: dict[int, list[int]] = defaultdict(list)
    for edge in graph.edges:
        outgoing[edge.src].append(edge.dst)
        if not edge.one_way and edge.src != edge.dst:
            outgoing[edge.dst].append(edge.src)
    seen = {origin}
    queue = deque([origin])
    while queue:
        room = queue.popleft()
        for nxt in outgoing.get(room, ()):
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return seen


def lint_graph(graph: DungeonGraph) -> list[Finding]:
    if not graph.connectivity_loaded:
        return []
    findings: list[Finding] = []
    dungeon = graph.dungeon_id
    gaps = bool(graph.incomplete_rooms) or graph.search_truncated or graph.entrance_assumed

    def add(rule: str, room: int | None, certain: bool, message: str) -> None:
        status = "fact" if certain else "suspect"
        if gaps and rule in GAP_RULES:
            status = "suspect"
        if rule == "one_way_trap" and room in graph.incomplete_rooms:
            status = "suspect"
        findings.append(Finding(dungeon, rule, room, status, message))

    small_keys = [key for key in graph.keys if key.kind == "small" and not key.in_big_chest]
    small_doors = [edge for edge in graph.edges + graph.internal_barriers if edge.lock == "small_key" and edge.key_id]
    door_ids = sorted({edge.key_id for edge in small_doors})
    certain_keys = sum(1 for key in small_keys if key.certain)
    certain_doors = len({edge.key_id for edge in small_doors if edge.certain})
    if door_ids and certain_keys < certain_doors:
        add(
            "key_deficit",
            None,
            True,
            f"small keys {certain_keys} < small-key doors {certain_doors} "
            f"(resolved only; all sources {len(small_keys)}, all doors {len(door_ids)})",
        )
    elif len(small_keys) < len(door_ids):
        add(
            "key_deficit",
            None,
            False,
            f"small keys {len(small_keys)} < small-key doors {len(door_ids)} "
            f"once uncertain sources or doors are included",
        )

    search = explore(graph)
    reached: set[int] = search["reached"]
    for edge in graph.edges:
        if edge.lock != "small_key" or not edge.key_id or edge.src == edge.dst:
            continue
        if edge.key_id in search["opened"]:
            continue
        if edge.src not in reached and edge.dst not in reached:
            continue
        add(
            "key_behind_lock",
            edge.src,
            edge.certain and all(key.certain for key in small_keys),
            f"small-key door {edge.key_id} {room_hex(edge.src)} -> {room_hex(edge.dst)} "
            f"is never opened",
        )

    big_edges = [edge for edge in graph.edges if edge.lock == "big_key"]
    big_chests = [reward for reward in graph.rewards if reward.needs_big_key]
    usable_big = [key for key in graph.keys if key.kind == "big" and not key.in_big_chest]
    chest_big = [key for key in graph.keys if key.kind == "big" and key.in_big_chest]
    if (big_edges or big_chests) and not usable_big and not chest_big:
        room = big_edges[0].src if big_edges else big_chests[0].room
        add("big_key_missing", room, True, "big-key door or big chest has no big key in this dungeon")
    elif (big_edges or big_chests) and not usable_big and chest_big:
        add(
            "big_key_late",
            chest_big[0].room,
            True,
            "the only big key is inside a big chest, which itself needs the big key",
        )
    elif (big_edges or big_chests) and usable_big and not search["got_big"]:
        add(
            "big_key_late",
            usable_big[0].room,
            all(key.certain for key in usable_big),
            f"big key in {room_hex(usable_big[0].room)} is not reachable without crossing a big-key door",
        )

    goals = set(graph.goals) | set(graph.exits)
    for edge in graph.edges:
        if not edge.one_way or edge.kind not in ("hole", "ledge", "one_way_shutter"):
            continue
        if _structural_reach(graph, edge.dst) & goals:
            continue
        add(
            "one_way_trap",
            edge.dst,
            edge.certain,
            f"{edge.kind} {room_hex(edge.src)} -> {room_hex(edge.dst)} has no path to an exit or boss",
        )

    for room in sorted(graph.rooms):
        if room in reached or room == graph.entrance:
            continue
        add(
            "unreachable_room",
            room,
            room not in graph.incomplete_rooms and not graph.search_truncated,
            "no door, stair or warp from the entrance reaches this room",
        )
    for reward in graph.rewards:
        if reward.room in reached:
            continue
        add(
            "unreachable_reward",
            reward.room,
            reward.certain and reward.room not in graph.incomplete_rooms and not graph.search_truncated,
            f"{reward.name} is in an unreachable room",
        )
    for key in graph.keys:
        if key.room in reached or key.in_big_chest or key.origin in ("chest", "big_chest"):
            continue
        add(
            "unreachable_reward",
            key.room,
            key.certain and key.room not in graph.incomplete_rooms and not graph.search_truncated,
            f"{key.origin} {key.kind} key is in an unreachable room",
        )
    return findings


def lint_dungeon(
    graph: DungeonGraph, allowlist: Sequence[dict[str, Any]] | None = None
) -> list[Finding]:
    return apply_allowlist(list(graph.notes) + lint_graph(graph), allowlist)


def _item_kind(name: str) -> str | None:
    text = name.lower()
    if "big key" in text or "bigkey" in text:
        return "big"
    if "small key" in text:
        return "small"
    return None


def _holewarp(payload: dict[str, Any], rom: bytes | None, room: int) -> int | None:
    """Hole landing, or None when the header byte is inert.

    $00, $FF and the room's own low byte are not drops. The room corpus treats
    $00 as unset; Oracle pit hygiene uses the room id as the inert value.
    """
    inspection = payload.get("inspection") if isinstance(payload.get("inspection"), dict) else {}
    header_pc = _hex_id(inspection.get("room_header_pc"))
    if rom is None or header_pc is None or header_pc < 0 or header_pc + 10 > len(rom):
        return None
    hole = rom[header_pc + 9]
    if hole in (0, 0xFF) or hole == (room & 0xFF):
        return None
    return hole


def pit_damage_rooms(rom: bytes | None) -> frozenset[int]:
    """RoomsWithPitDamage(_Ext) from the ROM: pits there do not use the hole byte."""
    if not rom:
        return frozenset()

    def words(pc: int, count: int, stop_at_zero: bool) -> list[int]:
        out: list[int] = []
        for index in range(count):
            at = pc + index * 2
            if at + 2 > len(rom):
                break
            value = rom[at] | (rom[at + 1] << 8)
            if stop_at_zero and value == 0:
                break
            out.append(value)
        return out

    ext = words(PIT_DAMAGE_EXT_PC, PIT_DAMAGE_MAX_WORDS, True)
    # The moved table starts with the base table's first entry ($000B).
    if ext and ext[0] == 0x000B and all(value < 0x200 for value in ext):
        return frozenset(ext)
    base = words(PIT_DAMAGE_BASE_PC, PIT_DAMAGE_BASE_WORDS, False)
    if base and base[0] == 0x000B and all(value < 0x200 for value in base):
        return frozenset(base)
    return frozenset()


def summarize_tiles(payload: dict[str, Any]) -> dict[str, Any]:
    """Pit-cell count and per-side rim ledge counts from dungeon-tile-types."""
    pit_layers: list[int] = []
    forced_drop = 0
    rims = {"north": 0, "south": 0, "west": 0, "east": 0}
    for layer in payload.get("layers") or []:
        grid: list[list[int]] = []
        for row in layer.get("rows") or []:
            grid.append([int(tok, 16) for tok in str(row).split()])
        if len(grid) < 64 or any(len(row) < 64 for row in grid[:64]):
            continue
        pit_layers.append(sum(cell == PIT_TILE for row in grid[:64] for cell in row[:64]))
        forced_drop = max(forced_drop, sum(cell in (FORCED_DROP_PIT_TILE, WARP_TILE) for row in grid[:64] for cell in row[:64]))
        north = south = west = east = 0
        for x in range(64):
            if grid[0][x] == LEDGE_NORTH or grid[1][x] == LEDGE_NORTH:
                north += 1
            if grid[62][x] == LEDGE_SOUTH or grid[63][x] == LEDGE_SOUTH:
                south += 1
        for y in range(64):
            if grid[y][0] in LEDGE_SIDE or grid[y][1] in LEDGE_SIDE:
                west += 1
            if grid[y][62] in LEDGE_SIDE or grid[y][63] in LEDGE_SIDE:
                east += 1
        rims["north"] = max(rims["north"], north)
        rims["south"] = max(rims["south"], south)
        rims["west"] = max(rims["west"], west)
        rims["east"] = max(rims["east"], east)
    return {
        "pit_cells": max(pit_layers) if pit_layers else 0,
        "forced_drop_cells": forced_drop,
        "rims": rims,
        "custom_collision": bool(payload.get("has_custom_collision")),
    }


def _ledge_edges(room: int, rooms: set[int], summary: dict[str, Any], door_sides: set[str]) -> list[Edge]:
    if room >= 0x100:
        return []
    deltas = {"north": (-0x10, "North"), "south": (0x10, "South"), "west": (-1, "West"), "east": (1, "East")}
    edges: list[Edge] = []
    for side, count in (summary.get("rims") or {}).items():
        if count < LEDGE_RIM_SUSPECT or side in door_sides:
            continue
        delta, _name = deltas[side]
        dest = room + delta
        if side in ("west", "east") and (room & 0xF0) != (dest & 0xF0):
            continue
        if dest in rooms and dest != room:
            edges.append(Edge(room, dest, "ledge", one_way=True, certain=False))
    return edges


def graph_from_room_payloads(
    spec: DungeonSpec,
    payloads: dict[int, dict[str, Any]],
    rom: bytes | None = None,
    tile_summaries: dict[int, dict[str, Any]] | None = None,
    describe_errors: dict[int, str] | None = None,
) -> DungeonGraph:
    """Build a dungeon graph from z3ed describe payloads and optional ROM headers."""
    rooms = set(spec.rooms)
    entrance = spec.entrance if spec.entrance is not None else (min(rooms) if rooms else 0)
    if spec.boss_room is not None:
        rooms.add(spec.boss_room)
    if entrance not in rooms:
        rooms.add(entrance)
    graph = DungeonGraph(
        dungeon_id=spec.dungeon_id,
        name=spec.name,
        rooms=rooms,
        entrance=entrance,
        exits={entrance},
        goals={entrance},
        edges=[],
        keys=[],
        rewards=[],
    )
    if spec.entrance is None:
        graph.entrance_assumed = True
        _note(graph, "entrance_assumed", entrance, "no authored entrance; using the lowest room id")
    if spec.boss_room is not None:
        graph.goals.add(spec.boss_room)
    errors = describe_errors or {}
    tiles = tile_summaries or {}
    damage_rooms = pit_damage_rooms(rom)

    @dataclass
    class Portal:
        room: int
        direction: str
        type_id: int
        slot: int
        target: int

    portals: list[Portal] = []
    # (src, dest) -> resolution is certain
    stair_decl: dict[tuple[int, int], bool] = {}
    key_stair_slots: dict[int, int] = {}
    door_sides: dict[int, set[str]] = defaultdict(set)

    for room in sorted(rooms):
        payload = payloads.get(room)
        if room in errors or payload is None or payload.get("_incomplete"):
            graph.incomplete_rooms.add(room)
            detail = errors.get(room) or str((payload or {}).get("_error") or "room was not described")
            _note(graph, "room_describe_incomplete", room, detail[:180])
            continue
        for door in payload.get("doors") or []:
            direction = str(door.get("direction") or "")
            type_id = _as_int(door.get("type_id"))
            position = _as_int(door.get("position"))
            if direction not in CARDINAL_DELTA:
                continue
            outer = is_outer_door(direction, position)
            if outer:
                door_sides[room].add(direction.lower())
            slot = (position & 0x0F) % 3
            if type_id in EXIT_OR_MARKER_DOOR_IDS or type_id in (0x04, 0x06):
                graph.exits.add(room)
                graph.goals.add(room)
                continue
            if type_id == EXPLICIT_ROOM_DOOR:
                _note(graph, "door_unresolved", room, "explicit room door (0x46) has no destination in the describe payload")
                continue
            if type_id in SMALL_KEY_STAIR_IDS:
                key_stair_slots[room] = slot
                continue
            if not outer:
                if type_id in SMALL_KEY_DOOR_IDS:
                    graph.internal_barriers.append(
                        Edge(room, room, "door", lock="small_key", key_id=f"sk:{room:03X}:{direction}:{slot}:int")
                    )
                continue
            target = room + CARDINAL_DELTA[direction]
            if direction in ("East", "West") and (room & 0xF0) != (target & 0xF0):
                continue
            if target not in rooms:
                # The far room is outside this dungeon's set, so it is not an
                # in-set softlock. Missing-room links stay out of the graph.
                continue
            portals.append(Portal(room, direction, type_id, slot, target))

        for stair in (payload.get("staircase_resolution") or {}).get("objects") or []:
            dest = _hex_id(stair.get("destination_room") or stair.get("vanilla_destination_room"))
            status = str(stair.get("status") or "")
            if dest in (None, 0, 0xFF):
                _note(
                    graph,
                    "stair_unresolved",
                    room,
                    f"stair object {stair.get('object_id', '?')} has no landing ({status or 'missing'})",
                )
                continue
            assert dest is not None
            if dest not in rooms:
                continue
            certain = status == "resolved"
            previous = stair_decl.get((room, dest))
            stair_decl[(room, dest)] = certain if previous is None else previous and certain

        for chest in payload.get("chests") or []:
            name = str(chest.get("item_name") or "chest")
            big = bool(chest.get("is_big_chest"))
            kind = _item_kind(name)
            named = bool(chest.get("item_name"))
            if kind == "small":
                graph.keys.append(KeySource(room, "small", "chest", certain=named))
            elif kind == "big" and not big:
                graph.keys.append(KeySource(room, "big", "chest", certain=named))
            elif kind == "big" and big:
                graph.keys.append(KeySource(room, "big", "big_chest", certain=named, in_big_chest=True))
            graph.rewards.append(Reward(room, name, needs_big_key=big, certain=named))
        if not payload.get("chests"):
            for obj in payload.get("objects") or []:
                if _as_int(obj.get("object_id")) == BIG_CHEST_OBJECT:
                    graph.rewards.append(Reward(room, "big chest (item unresolved)", needs_big_key=True, certain=False))
        for item in (payload.get("pot_items") or {}).get("items") or []:
            if (_as_int(item.get("item_id")) & 0x7F) == POT_ITEM_SMALL_KEY:
                graph.keys.append(KeySource(room, "small", "pot"))
        for sprite in payload.get("sprites") or []:
            sid = _as_int(sprite.get("sprite_id"))
            drop = _as_int(sprite.get("key_drop"))
            if drop == 1 or (drop == 0 and sid == SPRITE_SMALL_KEY):
                graph.keys.append(KeySource(room, "small", "sprite"))
            elif drop == 2 or (drop == 0 and sid == SPRITE_BIG_KEY):
                graph.keys.append(KeySource(room, "big", "sprite"))

        hole = _holewarp(payload, rom, room)
        summary = tiles.get(room) or {}
        warp_objects = any(_as_int(obj.get("object_id")) in WARP_OBJECTS for obj in payload.get("objects") or [])
        if (
            hole is not None
            and room in damage_rooms
            and not warp_objects
            and not int(summary.get("forced_drop_cells") or 0)
            and not summary.get("custom_collision")
        ):
            # A fall costs a heart and respawns Link in this room; no warp
            # tile or forced-drop pit reads the hole byte.
            hole = None
        pit_cells = int(summary.get("pit_cells") or 0)
        pit_objects = any(_as_int(obj.get("object_id")) in PIT_OBJECTS for obj in payload.get("objects") or [])
        pit_tiles_trusted = pit_cells > 0 and not summary.get("custom_collision")
        # An inert hole byte is not a drop. A destination with no pit evidence
        # is kept only inside the dungeon, and only as an uncertain edge, so a
        # stale header does not by itself become a finding.
        certain = pit_objects or pit_tiles_trusted
        if hole is not None and hole in rooms:
            graph.edges.append(Edge(room, hole, "hole", one_way=True, certain=certain))
        elif hole is not None and certain:
            graph.exits.add(room)
            _note(graph, "hole_leaves_set", room, f"pit drop lands in {room_hex(hole)}, outside this dungeon")
        for ledge in _ledge_edges(room, rooms, summary, door_sides.get(room, set())):
            graph.edges.append(ledge)

    grouped: dict[tuple[int, int, str, int], list[Portal]] = defaultdict(list)
    for portal in portals:
        axis = "ns" if portal.direction in ("North", "South") else "ew"
        pair = (min(portal.room, portal.target), max(portal.room, portal.target), axis, portal.slot)
        grouped[pair].append(portal)
    for (lo, hi, axis, slot), group in grouped.items():
        types = {portal.type_id for portal in group}
        big = bool(types & BIG_KEY_DOOR_IDS)
        small = bool(types & (SMALL_KEY_DOOR_IDS - SMALL_KEY_STAIR_IDS)) and not big
        lock = "big_key" if big else "small_key" if small else None
        shutter_only = bool(types) and types <= ONE_WAY_SHUTTER_IDS
        key_id = f"sk:{lo:03X}-{hi:03X}:{axis}:{slot}" if lock == "small_key" else None
        if shutter_only:
            src = group[0].room
            graph.edges.append(
                Edge(src, group[0].target, "one_way_shutter", lock=lock, one_way=True, key_id=key_id, certain=False)
            )
        else:
            graph.edges.append(Edge(lo, hi, "door", lock=lock, key_id=key_id, certain=True))

    pairs: dict[tuple[int, int], dict[str, Any]] = {}
    for (src, dest), certain in stair_decl.items():
        pair = (min(src, dest), max(src, dest))
        rec = pairs.setdefault(pair, {"dirs": set(), "certain": True})
        rec["dirs"].add((src, dest))
        rec["certain"] = rec["certain"] and certain
    claimed: set[tuple[int, int]] = set()
    for room, slot in key_stair_slots.items():
        touching = [pair for pair in pairs if room in pair]
        if len(touching) != 1:
            _note(graph, "stair_unresolved", room, "small-key stair does not match exactly one landing")
            graph.internal_barriers.append(
                Edge(room, room, "stair", lock="small_key", key_id=f"sk-stair:{room:03X}:{slot}", certain=False)
            )
            continue
        pair = touching[0]
        claimed.add(pair)
        dest = pair[1] if pair[0] == room else pair[0]
        both = (room, dest) in pairs[pair]["dirs"] and (dest, room) in pairs[pair]["dirs"]
        graph.edges.append(
            Edge(
                room,
                dest,
                "stair",
                lock="small_key",
                key_id=f"sk-stair:{room:03X}:{slot}",
                certain=bool(pairs[pair]["certain"] and both),
            )
        )
    for pair, rec in pairs.items():
        if pair in claimed:
            continue
        both = (pair[0], pair[1]) in rec["dirs"] and (pair[1], pair[0]) in rec["dirs"]
        graph.edges.append(Edge(pair[0], pair[1], "stair", certain=bool(rec["certain"] and both)))
    return graph


def load_specs(root: Path) -> list[DungeonSpec]:
    """Room sets from dungeon metadata, the location registry, and expanded ids."""
    meta = json.loads((root / "Data/dungeon_metadata.json").read_text(encoding="utf-8"))
    registry = json.loads((root / "Data/location_registry.json").read_text(encoding="utf-8")).get("dungeons", {})
    expanded = json.loads((root / "Data/dungeons/expanded_dungeons.json").read_text(encoding="utf-8"))
    specs: list[DungeonSpec] = []
    for key in list(meta) + [key for key in registry if key not in meta]:
        meta_entry = meta.get(key) or {}
        reg_entry = registry.get(key) or {}
        rooms: set[int] = set()
        counts: dict[int, int] = {}
        for room_key, room_val in (meta_entry.get("rooms") or {}).items():
            room = parse_hex(room_key)
            rooms.add(room)
            if isinstance(room_val, dict) and "object_count" in room_val:
                counts[room] = int(room_val["object_count"])
        for room_key in reg_entry.get("rooms") or {}:
            rooms.add(parse_hex(room_key))
        entrance = _hex_id(meta_entry.get("entrance_room") or reg_entry.get("entrance_room"))
        boss_raw = reg_entry.get("boss")
        boss = _hex_id(boss_raw.get("room")) if isinstance(boss_raw, dict) else None
        if not rooms and entrance is None:
            continue
        specs.append(
            DungeonSpec(
                key,
                str(meta_entry.get("name") or reg_entry.get("name") or key),
                rooms,
                entrance,
                boss,
                _hex_id(reg_entry.get("big_chest_room")),
                counts,
            )
        )
    for entry in expanded.get("dungeons") or []:
        if entry.get("tier") == "reserved" or not entry.get("rooms"):
            continue
        specs.append(
            DungeonSpec(
                f"expanded_{entry['id']}",
                str(entry.get("name") or entry["id"]),
                {parse_hex(room) for room in entry["rooms"]},
                None,
            )
        )
    return specs


def find_z3ed(root: Path) -> str:
    script = root / "Scripts/Tools/oracle_render.py"
    proc = subprocess.run([sys.executable, str(script), "which"], capture_output=True, text=True, check=False)
    if proc.returncode == 0 and proc.stdout.strip():
        return proc.stdout.strip().splitlines()[-1]
    raise RuntimeError(proc.stderr.strip() or "z3ed locator failed")


def _run_z3ed(z3ed: str, args: Sequence[str], timeout: int = 60) -> dict[str, Any]:
    proc = subprocess.run([z3ed, *args], capture_output=True, text=True, timeout=timeout, check=False)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        lines = [line for line in detail.splitlines() if line.strip() and "Use --help" not in line]
        raise RuntimeError(lines[-1] if lines else f"z3ed exit {proc.returncode}")
    start = proc.stdout.find("{")
    if start < 0:
        raise RuntimeError(proc.stdout[:200] or "z3ed returned no JSON")
    payload, _ = json.JSONDecoder().raw_decode(proc.stdout[start:])
    if not isinstance(payload, dict):
        raise RuntimeError("z3ed JSON was not an object")
    return payload


def _describe_room(z3ed: str, rom: Path, room: int) -> dict[str, Any]:
    base = ["--rom", str(rom), "--format", "json", f"--room=0x{room:03X}"]
    full = ["dungeon-describe-room", *base, "--include-objects", "--include-relationships", "--include-staircase-resolution"]
    try:
        return _run_z3ed(z3ed, full)
    except RuntimeError as exc:
        if "water state" not in str(exc).lower():
            raise
        # Relationships parse the object stream and refuse D4 water rooms.
        # The plain payload has no doors; keep the error and do not trust it.
        return {"_incomplete": True, "_error": str(exc), "room_id": room}


def load_graphs(
    root: Path,
    rom_path: Path | None,
    *,
    z3ed: str | None = None,
    dungeon_ids: Sequence[str] | None = None,
    workers: int = 8,
    with_tiles: bool = True,
) -> list[DungeonGraph]:
    specs = load_specs(root)
    if dungeon_ids:
        wanted = set(dungeon_ids)
        specs = [spec for spec in specs if spec.dungeon_id in wanted]
        missing = wanted - {spec.dungeon_id for spec in specs}
        if missing:
            raise SystemExit(f"unknown dungeon: {', '.join(sorted(missing))}")
    if rom_path is None:
        graphs = []
        for spec in specs:
            entrance = spec.entrance if spec.entrance is not None else min(spec.rooms)
            graph = DungeonGraph(
                dungeon_id=spec.dungeon_id,
                name=spec.name,
                rooms=set(spec.rooms),
                entrance=entrance,
                exits={entrance},
                goals={entrance},
                edges=[],
                keys=[],
                rewards=[],
                connectivity_loaded=False,
            )
            graph.notes.append(
                Finding(
                    spec.dungeon_id,
                    "connectivity_missing",
                    entrance,
                    "suspect",
                    "doors and chests are not in repo data; pass the read-only ROM",
                )
            )
            graphs.append(graph)
        return graphs

    tool = z3ed or find_z3ed(root)
    rom_bytes = rom_path.read_bytes()
    room_ids = sorted({room for spec in specs for room in spec.rooms if spec.boss_room is None or True})
    for spec in specs:
        if spec.boss_room is not None:
            room_ids.append(spec.boss_room)
    room_ids = sorted(set(room_ids))
    payloads: dict[int, dict[str, Any]] = {}
    errors: dict[int, str] = {}

    def fetch(room: int) -> tuple[int, dict[str, Any] | None, str | None]:
        try:
            return room, _describe_room(tool, rom_path, room), None
        except (RuntimeError, subprocess.TimeoutExpired, OSError) as exc:
            return room, None, str(exc)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for room, payload, error in pool.map(fetch, room_ids):
            if payload is not None:
                payloads[room] = payload
            if error:
                errors[room] = error

    tile_summaries: dict[int, dict[str, Any]] = {}
    if with_tiles:
        def fetch_tiles(room: int) -> tuple[int, dict[str, Any] | None]:
            try:
                payload = _run_z3ed(
                    tool,
                    ["dungeon-tile-types", f"--room=0x{room:03X}", f"--rom={rom_path}", "--layer=both", "--format=json"],
                )
            except (RuntimeError, subprocess.TimeoutExpired, OSError):
                return room, None
            return room, summarize_tiles(payload)

        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            for room, summary in pool.map(fetch_tiles, room_ids):
                if summary is not None:
                    tile_summaries[room] = summary

    graphs = []
    for spec in specs:
        spec_errors = {room: errors[room] for room in spec.rooms if room in errors}
        spec_payloads = {room: payloads[room] for room in spec.rooms if room in payloads}
        spec_tiles = {room: tile_summaries[room] for room in spec.rooms if room in tile_summaries}
        graphs.append(graph_from_room_payloads(spec, spec_payloads, rom_bytes, spec_tiles, spec_errors))
    return graphs


def graph_summary(graph: DungeonGraph) -> dict[str, Any]:
    reached: set[int] = set()
    if graph.connectivity_loaded:
        reached = explore(graph)["reached"] & graph.rooms
    small_keys = [key for key in graph.keys if key.kind == "small" and not key.in_big_chest]
    doors = {edge.key_id for edge in graph.edges + graph.internal_barriers if edge.lock == "small_key" and edge.key_id}
    big_keys = [key for key in graph.keys if key.kind == "big" and not key.in_big_chest]
    return {
        "dungeon": graph.dungeon_id,
        "name": graph.name,
        "entrance": room_hex(graph.entrance),
        "rooms": len(graph.rooms),
        "reachable": len(reached),
        "small_keys": len(small_keys),
        "small_key_doors": len(doors),
        "big_keys": len(big_keys),
        "big_key_doors": sum(1 for edge in graph.edges if edge.lock == "big_key"),
        "incomplete_rooms": [room_hex(room) for room in sorted(graph.incomplete_rooms)],
    }


def build_report(
    graphs: Sequence[DungeonGraph], allowlist: Sequence[dict[str, Any]] | None = None
) -> dict[str, Any]:
    findings: list[Finding] = []
    for graph in graphs:
        findings.extend(lint_dungeon(graph, allowlist))
    findings.sort(key=lambda item: (item.dungeon, item.room is None, item.room or 0, item.rule, item.status))
    failing = [item for item in findings if not item.allowlisted]
    return {
        "ok": not failing,
        "findings": [item.to_dict() for item in findings],
        "failing": len(failing),
        "dungeons": [graph_summary(graph) for graph in graphs],
    }


def format_report(report: dict[str, Any]) -> str:
    lines = []
    for row in report.get("dungeons") or []:
        gap = f" incomplete {','.join(row['incomplete_rooms'])}" if row["incomplete_rooms"] else ""
        lines.append(
            f"{row['dungeon']:<28} rooms {row['rooms']:<3} reachable {row['reachable']:<3} "
            f"small {row['small_keys']}/{row['small_key_doors']}  big {row['big_keys']}/{row['big_key_doors']}{gap}"
        )
    findings = report.get("findings") or []
    if not findings:
        lines.append("no softlock findings")
    else:
        lines.append(f"{'status':<8} {'dungeon':<28} {'room':<6} {'rule':<24} message")
        for finding in findings:
            mark = "allow" if finding["allowlisted"] else finding["status"]
            lines.append(
                f"{mark:<8} {finding['dungeon']:<28} {finding['room']:<6} {finding['rule']:<24} {finding['message']}"
            )
    lines.append(f"{report['failing']} failing finding(s)")
    return "\n".join(lines)


def exit_code(report: dict[str, Any]) -> int:
    return 0 if report["ok"] else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Static dungeon softlock lint")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    parser.add_argument("--root", type=Path, default=_REPO)
    parser.add_argument("--rom", type=Path, default=None, help="read-only ROM (default: main checkout oos168x.sfc)")
    parser.add_argument("--no-rom", action="store_true", help="repo room sets only; connectivity stays suspect")
    parser.add_argument("--dungeon", action="append", default=[], help="dungeon id to check (repeatable)")
    parser.add_argument("--z3ed", type=Path, default=None)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--no-tiles", action="store_true", help="skip collision grids")
    args = parser.parse_args(argv)
    rom = None
    if not args.no_rom:
        rom = args.rom or (DEFAULT_ROM if DEFAULT_ROM.is_file() else None)
        if rom is None:
            raise SystemExit(f"ROM not found at {DEFAULT_ROM}; pass --rom or --no-rom")
    graphs = load_graphs(
        args.root,
        rom,
        z3ed=str(args.z3ed) if args.z3ed else None,
        dungeon_ids=args.dungeon,
        workers=args.workers,
        with_tiles=not args.no_tiles,
    )
    report = build_report(graphs)
    if args.json:
        json.dump(report, sys.stdout, indent=2)
        sys.stdout.write("\n")
    else:
        print(format_report(report))
    return exit_code(report)


if __name__ == "__main__":
    raise SystemExit(main())
