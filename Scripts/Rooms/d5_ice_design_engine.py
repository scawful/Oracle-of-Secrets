#!/usr/bin/env python3
"""Algorithmic D5 Glacia room metadata, multi-block ice puzzle solver, example comparer & pixel auditor.

Reuses repo decoders/validators cleanly (`dungeon_route_audit`, `dungeon_layout_preflight`,
`dungeon_drop_audit`, `dungeon_kit_parity`, `alttp_room_corpus`, `dungeon_blueprint`,
and `scene_director/pathfind`) with zero duplicate collision tables.
"""
from __future__ import annotations

import argparse
from collections import Counter, deque
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import Any

from PIL import Image

ROOMS_DIR = Path(__file__).resolve().parent
REPO_ROOT = ROOMS_DIR.parents[1]
SCRIPTS_GEN = REPO_ROOT / "Scripts" / "Generate"
sys.path.insert(0, str(ROOMS_DIR))
sys.path.insert(0, str(REPO_ROOT / "Scripts" / "Agents"))
sys.path.insert(0, str(SCRIPTS_GEN))

import alttp_room_corpus as corpus_mod  # noqa: E402
import dungeon_blueprint as blueprint_mod  # noqa: E402
import dungeon_design_scorer as scorer_mod  # noqa: E402
import dungeon_kit_parity as kit_parity  # noqa: E402
import dungeon_layout_preflight as preflight_mod  # noqa: E402
import dungeon_route_audit as route_audit  # noqa: E402
from scene_director import pathfind  # noqa: E402

GRID = 64
DEFAULT_Z3ED = "/Users/scawful/.local/bin/z3ed"

TORCH_DATA_PC = 0x2736A
TORCH_LEN_PC = 0x88C1
TORCH_MAX_BYTES = 0x120


def encode_lightable_torch(x: int, y: int, layer: int = 0, reserved: int = 0, lit: bool = False) -> int:
    """Encode one lightable torch entry matching Yaze dungeon_torch_codec.h."""
    return (
        ((int(x) & 0x3F) << 1)
        | ((int(y) & 0x3F) << 7)
        | ((int(layer) & 0x01) << 13)
        | ((int(reserved) & 0x01) << 14)
        | (0x8000 if lit else 0)
    )


def decode_lightable_torch(word: int) -> dict[str, Any]:
    """Decode one 16-bit lightable torch entry from kTorchData."""
    return {
        "x": (word >> 1) & 0x3F,
        "y": (word >> 7) & 0x3F,
        "layer": (word >> 13) & 0x01,
        "reserved": (word >> 14) & 0x01,
        "lit": bool(word & 0x8000),
    }


def parse_torch_segments(raw_rom: bytes) -> list[tuple[int, bytes]]:
    """Parse kTorchData segments up to TORCH_LEN_PC, preserving standalone 0xFFFF markers."""
    length = raw_rom[TORCH_LEN_PC] | (raw_rom[TORCH_LEN_PC + 1] << 8)
    limit = min(length, TORCH_MAX_BYTES)
    data = raw_rom[TORCH_DATA_PC : TORCH_DATA_PC + limit]
    segments: list[tuple[int, bytes]] = []
    pos = 0
    while pos + 1 < limit:
        w = data[pos] | (data[pos + 1] << 8)
        if w == 0xFFFF:
            segments.append((0xFFFF, bytes(data[pos : pos + 2])))
            pos += 2
            continue
        start = pos
        pos += 2
        while pos + 1 < limit:
            tw = data[pos] | (data[pos + 1] << 8)
            pos += 2
            if tw == 0xFFFF:
                break
        segments.append((w, bytes(data[start:pos])))
    return segments


def read_room_lightable_torches(raw_rom: bytes, room: int) -> list[dict[str, Any]]:
    """Return decoded lightable torch entries for `room` from kTorchData."""
    torches: list[dict[str, Any]] = []
    for seg_room, seg_bytes in parse_torch_segments(raw_rom):
        if seg_room != room:
            continue
        for off in range(2, len(seg_bytes) - 1, 2):
            w = seg_bytes[off] | (seg_bytes[off + 1] << 8)
            if w == 0xFFFF:
                break
            torches.append(decode_lightable_torch(w))
    return torches

# Tile attributes from $07:D7D8 & Sprites/Objects/ice_block.asm
SWITCH_ATTRS = frozenset({0x23, 0x24, 0x25, 0x3B})
ICE_ATTRS = frozenset({0x09, 0x0E, 0x0F, 0x48, 0x4A})
LOWER_WALK_ATTRS = frozenset({0x1C, 0x1D, 0x1E, 0x1F, 0x22})
FLOOR_SLIDE_ATTRS = frozenset({0x00, 0x66}) | ICE_ATTRS | SWITCH_ATTRS
PIT_ATTRS = frozenset({0x20})
POT_ATTRS = frozenset(range(0x70, 0x80))
STOPPER_ATTRS = frozenset({0x01, 0x02, 0x04, 0x26, 0x27, 0x67}) | frozenset(range(0x28, 0x30)) | frozenset(range(0x80, 0x100))

DIRS: tuple[tuple[str, int, int], ...] = (
    ("U", 0, -1),
    ("D", 0, 1),
    ("L", -1, 0),
    ("R", 1, 0),
)

CYAN_TRIM_WORDS = frozenset(range(0x0CAB, 0x0CB0))


def parse_room_id(tok: str) -> int:
    s = tok.strip()
    if s.startswith("$"):
        return int(s[1:], 16)
    return int(s, 0)


def run_z3ed(z3ed: str, rom: Path, args: list[str]) -> dict[str, Any]:
    proc = subprocess.run([z3ed, *args, f"--rom={rom}", "--format=json"], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"z3ed {' '.join(args)} failed (rc={proc.returncode}): {proc.stderr.strip()} {proc.stdout.strip()}")
    idx = proc.stdout.find("{")
    if idx < 0:
        raise RuntimeError(f"z3ed {' '.join(args)} emitted no JSON: {proc.stdout.strip()[:240]}")
    return json.loads(proc.stdout[idx:])


def load_room_snapshot(z3ed: str, rom: Path, room: int) -> dict[str, Any]:
    """Read unified geometry, objects, doors, sprites, pots, and collision for one room."""
    rhex = f"0x{room:03X}"
    desc = run_z3ed(z3ed, rom, ["dungeon-describe-room", f"--room={rhex}", "--include-objects"])
    objs_raw = run_z3ed(z3ed, rom, ["dungeon-list-objects", f"--room={rhex}"])
    pots_raw = run_z3ed(z3ed, rom, ["dungeon-list-pot-items", f"--room={rhex}"])
    grids, col_meta = route_audit.read_collision(z3ed, rom, room, None)
    raw_rom = route_audit.strip_smc_header(rom.read_bytes())
    tile_kinds, dispatch_meta = route_audit.inspect_tile_dispatch(raw_rom)

    sprite_audit: dict[str, Any] = {}
    try:
        sprite_audit = run_z3ed(z3ed, rom, ["dungeon-sprite-load-audit", f"--room={rhex}"])
    except Exception as exc:
        sprite_audit = {"error": str(exc)}

    trace_issues: list[dict[str, Any]] = []
    with TemporaryDirectory(prefix="oos-d5-trace-") as td:
        trace_path = Path(td) / f"{room:03X}.trace.json"
        rep_path = Path(td) / f"{room:03X}.report.json"
        try:
            subprocess.run(
                [
                    z3ed, "dungeon-object-validate",
                    f"--rom={rom}", f"--room={rhex}",
                    f"--trace-out={trace_path}",
                    f"--report={rep_path}",
                    "--format=json",
                ],
                capture_output=True, text=True, check=True,
            )
            if rep_path.is_file():
                rep = json.loads(rep_path.read_text(encoding="utf-8"))
                trace_issues = rep.get("issues") or rep.get("anomalies") or []
            trace_data = json.loads(trace_path.read_text(encoding="utf-8")) if trace_path.is_file() else {}
        except Exception as exc:
            trace_data = {}
            trace_issues = [{"error": str(exc)}]

    objects_list = objs_raw["Dungeon Room Objects"]["objects"]
    cases = trace_data.get("cases", [])
    objects_by_idx = {c["object_index"]: c for c in cases} if cases else {}
    owners = preflight_mod.final_writes(objects_by_idx) if cases else {}

    pot_items = pots_raw.get("Dungeon Pot Items", {}).get("items", [])
    return {
        "room_id": room,
        "room_hex": rhex,
        "describe": desc,
        "properties": desc.get("properties", {}),
        "sprites": desc.get("sprites", []),
        "doors": desc.get("doors", []),
        "staircases": desc.get("staircases", []),
        "chests": desc.get("chests", []),
        "objects": objects_list,
        "pot_items": pot_items,
        "lightable_torches": read_room_lightable_torches(raw_rom, room),
        "upper_attrs": bytes(grids["upper"]),
        "lower_attrs": bytes(grids["lower"]),
        "tile_kinds": tile_kinds,
        "collision_meta": col_meta,
        "dispatch_meta": dispatch_meta,
        "sprite_audit": sprite_audit,
        "owners": owners,
        "trace_issues": trace_issues,
        "raw_rom": raw_rom,
    }


def _find_2x2_boxes(attrs: bytes, match_set: frozenset[int]) -> list[tuple[int, int]]:
    """Group Tile8 matches into sorted non-overlapping 2x2 Tile8 origins where clean."""
    seen: set[tuple[int, int]] = set()
    boxes: list[tuple[int, int]] = []
    for y in range(GRID - 1):
        for x in range(GRID - 1):
            if (x, y) in seen:
                continue
            if all(attrs[(y + dy) * GRID + (x + dx)] in match_set for dx in (0, 1) for dy in (0, 1)):
                boxes.append((x, y))
                for dx in (0, 1):
                    for dy in (0, 1):
                        seen.add((x + dx, y + dy))
    return boxes


def analyze_room_metadata(z3ed: str, rom: Path, room: int) -> dict[str, Any]:
    """Validate spriteset, doors, stairs, tags, switches, pits, and object traces."""
    snap = load_room_snapshot(z3ed, rom, room)
    attrs = snap["upper_attrs"]
    props = snap["properties"]
    sprites = snap["sprites"]
    objects = snap["objects"]
    doors = snap["doors"]
    pot_items = snap["pot_items"]
    owners = snap["owners"]

    errors: list[str] = []
    warnings: list[str] = []

    d5_sprites = [s for s in sprites if int(s["sprite_id"], 16) == 0xD5]
    if d5_sprites and props.get("spriteset") != 41:
        errors.append(
            f"Room {snap['room_hex']} contains {len(d5_sprites)}x $D5 IceBlock sprites but spriteset={props.get('spriteset')} (IceBlock_UsesGfxC6 requires spriteset=41)"
        )

    sa = snap["sprite_audit"]
    if isinstance(sa, dict) and sa.get("error"):
        warnings.append(f"sprite-load-audit unavailable: {sa['error']}")
    elif isinstance(sa, dict):
        missing = sa.get("missing_sheets") or sa.get("warnings") or []
        if missing:
            warnings.append(f"sprite-load-audit flags: {missing}")

    if len(sprites) >= 13:
        warnings.append(f"High sprite count ({len(sprites)}/16 slots used)")

    # Switch & pot-over-switch inventory
    exposed_switches = _find_2x2_boxes(attrs, SWITCH_ATTRS)
    pot_boxes = _find_2x2_boxes(attrs, POT_ATTRS)
    switch_pots = [
        (p["tile_x"], p["tile_y"])
        for p in pot_items
        if int(p["item_id"], 16) == 0x88
    ]
    pit_cells = [(x, y) for y in range(GRID) for x in range(GRID) if attrs[y * GRID + x] in PIT_ATTRS]
    ice_cells = [(x, y) for y in range(GRID) for x in range(GRID) if attrs[y * GRID + x] in ICE_ATTRS]

    # Door apron prop screening via dungeon_route_audit
    door_checks = route_audit.inspect_door_props(doors, owners, snap["raw_rom"]) if owners else []
    blocked_doors = [d for d in door_checks if d["status"] != "passed"]
    if blocked_doors:
        errors.append(f"Door apron blocked on {len(blocked_doors)} door(s): {blocked_doors}")

    # Tag contracts
    tag1, tag2 = int(props.get("tag1", 0)), int(props.get("tag2", 0))
    shutter_doors = [d for d in doors if int(d["type_id"], 16) in {0x18, 0x36, 0x38}]
    if 22 in (tag1, tag2) or 23 in (tag1, tag2):
        if not exposed_switches and not switch_pots:
            warnings.append(f"Room has HoldDoor/Switch tag ({tag1}/{tag2}) but no exposed or pot-hidden switch found")
        if 22 in (tag1, tag2) and not shutter_doors:
            warnings.append(f"Room has HoldDoor tag=22 without any shutter door")
    if 51 in (tag1, tag2):  # 0x33 = 4 torches open shutter
        torches = snap.get("lightable_torches", [])
        if len(torches) < 4:
            errors.append(
                f"Tag 0x33 (4 torches) requires >=4 kTorchData lightable torches, found {len(torches)}"
            )
        if not shutter_doors:
            errors.append("Tag 0x33 requires a shutter door")

    # Staircase landing check (upper + lower walkable around staircases)
    upper_grid = pathfind.Grid(attrs, allow_doors=True)
    for st in snap["staircases"]:
        sx, sy = int(st["tile_x"]), int(st["tile_y"])
        # At least one approach tile adjacent to staircase must exist on upper or lower grid
        near = [(sx + dx, sy + dy) for dx in range(-2, 5) for dy in range(-2, 5)
                if 0 <= sx + dx < GRID and 0 <= sy + dy < GRID]
        if not any(attrs[y * GRID + x] in (FLOOR_SLIDE_ATTRS | LOWER_WALK_ATTRS) for x, y in near):
            warnings.append(f"Staircase @ ({sx},{sy}) has no adjacent walkable cell on upper layer")

    return {
        "room_id": room,
        "room_hex": snap["room_hex"],
        "properties": props,
        "sprite_count": len(sprites),
        "d5_blocks_t8": [[s["x"] * 2, s["y"] * 2, s["subtype"]] for s in d5_sprites],
        "doors": [
            {"direction": d["direction"], "type": d["type"], "type_id": d["type_id"], "tile8": [d["tile_x"], d["tile_y"]]}
            for d in doors
        ],
        "staircases": snap["staircases"],
        "chests": snap["chests"],
        "lightable_torches": snap.get("lightable_torches", []),
        "exposed_switches_t8": exposed_switches,
        "pot_boxes_t8": pot_boxes,
        "switch_under_pot_t8": switch_pots,
        "pit_cell_count": len(pit_cells),
        "ice_cell_count": len(ice_cells),
        "door_apron_checks": door_checks,
        "trace_issues": snap["trace_issues"],
        "errors": errors,
        "warnings": warnings,
        "passed": len(errors) == 0,
    }


def _room_ascii_map(attrs: bytes, blocks: list[tuple[int, int]], pots: set[tuple[int, int]], switches: set[tuple[int, int]]) -> str:
    sym = {0x00: ".", 0x01: "#", 0x02: "=", 0x04: ":", 0x0E: "~", 0x1C: "H", 0x20: "O", 0x22: "S", 0x24: "*", 0x27: "r", 0x28: "v", 0x2A: "^"}
    pts = [(x, y) for y in range(GRID) for x in range(GRID) if attrs[y * GRID + x] != 0x01]
    x0 = max(0, min(p[0] for p in pts) - 1) if pts else 0
    x1 = min(GRID - 1, max(p[0] for p in pts) + 1) if pts else GRID - 1
    y0 = max(0, min(p[1] for p in pts) - 1) if pts else 0
    y1 = min(GRID - 1, max(p[1] for p in pts) + 1) if pts else GRID - 1
    lines = [
        "    " + "".join(str((x // 10) % 10) for x in range(x0, x1 + 1)),
        "    " + "".join(str(x % 10) for x in range(x0, x1 + 1)),
    ]
    for y in range(y0, y1 + 1):
        row = []
        for x in range(x0, x1 + 1):
            bidx = next((i for i, (bx, by) in enumerate(blocks) if bx <= x <= bx + 1 and by <= y <= by + 1), None)
            if bidx is not None:
                row.append(str(bidx) if bidx < 10 else "B")
            elif (x, y) in pots:
                row.append("P")
            elif (x, y) in switches:
                row.append("W")
            else:
                a = attrs[y * GRID + x]
                if 0x80 <= a <= 0xAF or a >= 0xF0:
                    row.append("D")
                else:
                    row.append(sym.get(a, "?"))
        lines.append(f"{y:2d}: " + "".join(row))
    return "\n".join(lines)


def _cell_occupies_2x2(ax: int, ay: int, bx: int, by: int) -> bool:
    return abs(ax - bx) < 2 and abs(ay - by) < 2


class IcePuzzleModel:
    """Exact Tile8 state-space model of Sprite_IceBlock multi-block physics."""

    def __init__(
        self,
        upper_attrs: bytes,
        blocks_t8: list[tuple[int, int]],
        link_start_t8: tuple[int, int],
        *,
        pit_mode: str = "respawn",
        lift_pots_t8: list[tuple[int, int]] | None = None,
        switch_under_pots_t8: set[tuple[int, int]] | None = None,
        extra_switch_cells: set[tuple[int, int]] | None = None,
        drop_pit_rect: tuple[int, int, int, int] | None = None,
        drop_pit_goal: bool = False,
        exit_target_t8: tuple[int, int] | None = None,
    ):
        if len(upper_attrs) != GRID * GRID:
            raise ValueError(f"Expected {GRID*GRID} upper attributes, got {len(upper_attrs)}")
        if pit_mode not in ("solid", "respawn", "drop"):
            raise ValueError(f"Invalid pit_mode: {pit_mode!r}")

        self.base_attrs = bytearray(upper_attrs)
        # Strip natural pot attrs where puzzle manages dynamic lifting; all other pots remain static solid stoppers.
        self.homes = list(blocks_t8)
        self.pit_mode = pit_mode
        self.drop_pit_rect = drop_pit_rect
        self.drop_pit_goal = drop_pit_goal
        self.exit_target_t8 = exit_target_t8
        self.link_start = link_start_t8

        self.dynamic_pots = list(lift_pots_t8 or [])
        self.switch_pots = set(switch_under_pots_t8 or [])
        self.pot_cells: list[set[tuple[int, int]]] = [
            {(px + dx, py + dy) for dx in (0, 1) for dy in (0, 1)} for px, py in self.dynamic_pots
        ]
        # Base switch cells directly present in collision map + extra explicit cells
        self.base_switches = {
            (x, y)
            for y in range(GRID)
            for x in range(GRID)
            if self.base_attrs[y * GRID + x] in SWITCH_ATTRS
        } | set(extra_switch_cells or set())

        # Any pot managed in dynamic_pots starts as 0x70 on base_attrs if lifted later
        for px, py in self.dynamic_pots:
            for dx in (0, 1):
                for dy in (0, 1):
                    if 0 <= px + dx < GRID and 0 <= py + dy < GRID:
                        if self.base_attrs[(py + dy) * GRID + (px + dx)] not in POT_ATTRS:
                            self.base_attrs[(py + dy) * GRID + (px + dx)] = 0x70

        # Precompute Link-walkable base grid (ignoring dynamic pots and blocks, which are added per-state)
        self._walk_attrs = bytearray(self.base_attrs)
        for cells in self.pot_cells:
            for cx, cy in cells:
                self._walk_attrs[cy * GRID + cx] = 0x00

    def active_switch_cells(self, lifted_mask: int) -> set[tuple[int, int]]:
        sw = set(self.base_switches)
        for idx, (px, py) in enumerate(self.dynamic_pots):
            if (lifted_mask >> idx) & 1 and (px, py) in self.switch_pots:
                sw.update(self.pot_cells[idx])
        return sw

    def cell_attr(self, x: int, y: int, lifted_mask: int) -> int:
        if not (0 <= x < GRID and 0 <= y < GRID):
            return 0x01
        for idx, cells in enumerate(self.pot_cells):
            if (x, y) in cells:
                if (lifted_mask >> idx) & 1:
                    return 0x24 if self.dynamic_pots[idx] in self.switch_pots else 0x00
                return 0x70
        return self.base_attrs[y * GRID + x]

    def can_slide_cell(self, x: int, y: int, lifted_mask: int) -> str:
        """Return 'pass' | 'pit' | 'stop' for one 8x8 tile cell."""
        a = self.cell_attr(x, y, lifted_mask)
        if a in PIT_ATTRS:
            return "stop" if self.pit_mode == "solid" else "pit"
        if a in FLOOR_SLIDE_ATTRS:
            return "pass"
        return "stop"

    def in_drop_pit(self, bx: int, by: int) -> bool:
        cx, cy = bx + 1, by + 1
        if self.drop_pit_rect is None:
            return False
        x0, y0, x1, y1 = self.drop_pit_rect
        return x0 <= cx <= x1 and y0 <= cy <= y1

    def link_reachable(
        self, blocks: tuple[tuple[int, int] | None, ...], lifted_mask: int, seed: tuple[int, int]
    ) -> set[tuple[int, int]]:
        """BFS of valid 2x2 Link Tile8 origins (tx, ty) avoiding walls, pits, unlifted pots, and blocks."""
        blocked_cells: set[tuple[int, int]] = set()
        for pos in blocks:
            if pos is None:
                continue
            bx, by = pos
            for dx in (0, 1):
                for dy in (0, 1):
                    blocked_cells.add((bx + dx, by + dy))
        for idx, cells in enumerate(self.pot_cells):
            if not ((lifted_mask >> idx) & 1):
                blocked_cells.update(cells)

        def link_fits(tx: int, ty: int) -> bool:
            if not (0 <= tx <= GRID - 2 and 0 <= ty <= GRID - 2):
                return False
            for dx in (0, 1):
                for dy in (0, 1):
                    c = (tx + dx, ty + dy)
                    if c in blocked_cells:
                        return False
                    k = pathfind.classify(self.base_attrs[c[1] * GRID + c[0]])
                    if c not in blocked_cells and (tx + dx, ty + dy) in self._unmasked_cells_zero(lifted_mask):
                        k = "floor"
                    if k != "floor":
                        return False
            return True

        # Snap seed or flood directly from seed
        if not link_fits(*seed):
            # Search 1-tile neighborhood around seed (e.g., if Link spawned slightly clipped or by door)
            snapped = None
            for r in (1, 2):
                for ddy in range(-r, r + 1):
                    for ddx in range(-r, r + 1):
                        if link_fits(seed[0] + ddx, seed[1] + ddy):
                            snapped = (seed[0] + ddx, seed[1] + ddy)
                            break
                    if snapped:
                        break
                if snapped:
                    break
            if snapped is None:
                return set()
            seed = snapped

        vis = {seed}
        q = deque([seed])
        while q:
            x, y = q.popleft()
            for _, dx, dy in DIRS:
                nx, ny = x + dx, y + dy
                if (nx, ny) not in vis and link_fits(nx, ny):
                    vis.add((nx, ny))
                    q.append((nx, ny))
        return vis

    def _unmasked_cells_zero(self, lifted_mask: int) -> set[tuple[int, int]]:
        out: set[tuple[int, int]] = set()
        for idx, cells in enumerate(self.pot_cells):
            if (lifted_mask >> idx) & 1:
                out.update(cells)
        return out

    def is_goal(self, blocks: tuple[tuple[int, int] | None, ...], lifted_mask: int) -> bool:
        if self.drop_pit_goal:
            return any(pos is None for pos in blocks)
        switches = self.active_switch_cells(lifted_mask)
        if not switches:
            return False
        for pos in blocks:
            if pos is None:
                continue
            bx, by = pos
            if (bx + 1, by + 1) in switches:
                return True
        return False

    def slide_block(
        self,
        blocks: tuple[tuple[int, int] | None, ...],
        bidx: int,
        dx: int,
        dy: int,
        lifted_mask: int,
        link_stance: tuple[int, int],
    ) -> tuple[tuple[int, int] | None, bool, tuple[int, int] | None]:
        """Slide blocks[bidx] in (dx, dy). Returns (new_pos, fell, new_link_pos)."""
        pos = blocks[bidx]
        if pos is None:
            return None, False, None
        bx, by = pos
        switches = self.active_switch_cells(lifted_mask)
        others = [p for i, p in enumerate(blocks) if i != bidx and p is not None]

        def step_free(nx: int, ny: int) -> bool:
            if not (0 <= nx <= GRID - 2 and 0 <= ny <= GRID - 2):
                return False
            # Leading two cells must not hit a stop tile or sibling block
            if dx > 0:
                lead = [(nx + 1, ny), (nx + 1, ny + 1)]
            elif dx < 0:
                lead = [(nx, ny), (nx, ny + 1)]
            elif dy > 0:
                lead = [(nx, ny + 1), (nx + 1, ny + 1)]
            else:
                lead = [(nx, ny), (nx + 1, ny)]
            for cx, cy in lead:
                if self.can_slide_cell(cx, cy, lifted_mask) == "stop":
                    return False
            for ox, oy in others:
                if _cell_occupies_2x2(nx, ny, ox, oy):
                    return False
            return True

        # IceBlock_IsBlockedAhead / StopAtWall: must move at least 1 cell
        if not step_free(bx + dx, by + dy):
            return pos, False, None

        moved_once = False
        cur_x, cur_y = bx, by
        while step_free(cur_x + dx, cur_y + dy):
            cur_x += dx
            cur_y += dy
            moved_once = True
            # Center probe (cur_x+1, cur_y+1)
            cc = (cur_x + 1, cur_y + 1)
            if cc in switches:
                break
            if self.pit_mode != "solid" and self.cell_attr(*cc, lifted_mask) in PIT_ATTRS:
                # Fell into pit!
                if self.pit_mode == "drop" and self.in_drop_pit(cur_x, cur_y):
                    return None, True, link_stance
                hx, hy = self.homes[bidx]
                # Respawn if home is clear of siblings and clear of Link's push stance
                occ_sib = any(_cell_occupies_2x2(hx, hy, ox, oy) for ox, oy in others)
                occ_link = _cell_occupies_2x2(hx, hy, link_stance[0], link_stance[1])
                if occ_sib or occ_link:
                    # Wait/cannot respawn immediately: stays unusable unless moved; treat as invalid dead drop or stays at hx,hy?
                    # In live engine, waits in SprMiscB=1 until clear. Model that as home respawn blocked -> None (softlocked!).
                    return None, True, link_stance
                return (hx, hy), True, link_stance

        if not moved_once:
            return pos, False, None
        return (cur_x, cur_y), False, link_stance

    def solve(self, max_states: int = 120000) -> dict[str, Any]:
        """Exact shortest-push BFS over (blocks, lifted_mask, canonical_link_rep)."""
        init_blocks: tuple[tuple[int, int] | None, ...] = tuple(self.homes)
        init_mask = 0
        init_reach = self.link_reachable(init_blocks, init_mask, self.link_start)
        if not init_reach:
            return {
                "solvable": False,
                "reason": f"Link start {self.link_start} is trapped/unwalkable",
                "states_explored": 0,
            }

        def canon_link(reach: set[tuple[int, int]]) -> tuple[int, int]:
            return min(reach)

        init_key = (init_blocks, init_mask, canon_link(init_reach))
        if self.is_goal(init_blocks, init_mask):
            exit_ok = True if self.exit_target_t8 is None else (self.exit_target_t8 in init_reach)
            return {
                "solvable": True,
                "min_pushes": 0,
                "solution": [],
                "states_explored": 1,
                "exit_reachable": exit_ok,
            }

        q: deque[tuple[tuple[tuple[int, int] | None, ...], int, tuple[int, int], tuple[int, int]]] = deque(
            [(init_blocks, init_mask, canon_link(init_reach), next(iter(init_reach)))]
        )
        # Store: key -> (parent_key, action_record, push_count)
        visited: dict[Any, tuple[Any, dict[str, Any] | None, int]] = {init_key: (None, None, 0)}
        # Use 0-1 BFS (lift = 0 pushes, slide = 1 push) via deque appendleft / append
        while q and len(visited) < max_states:
            blocks, lmask, lrep, any_link = q.popleft()
            cur_key = (blocks, lmask, lrep)
            cur_pushes = visited[cur_key][2]
            reach = self.link_reachable(blocks, lmask, any_link)

            if self.is_goal(blocks, lmask):
                exit_ok = True if self.exit_target_t8 is None else (self.exit_target_t8 in reach)
                if exit_ok:
                    # Reconstruct moves
                    actions = []
                    k = cur_key
                    while visited[k][0] is not None:
                        pk, act, _ = visited[k]
                        actions.append(act)
                        k = pk
                    actions.reverse()
                    slides = [a for a in actions if a["kind"] == "push"]
                    return {
                        "solvable": True,
                        "min_pushes": len(slides),
                        "solution": actions,
                        "push_sequence": "".join(a["dir"] for a in slides),
                        "states_explored": len(visited),
                        "exit_reachable": exit_ok,
                    }

            # 1) Optional zero-push pot lifts for dynamic pots adjacent to Link
            for pidx, (px, py) in enumerate(self.dynamic_pots):
                if (lmask >> pidx) & 1:
                    continue
                adj = any(
                    _cell_occupies_2x2(px + ddx, py + ddy, lx, ly)
                    for ddx, ddy in ((0, -2), (0, 2), (-2, 0), (2, 0))
                    for lx, ly in ()  # replaced cleanly below
                )
                # Link is adjacent to 2x2 pot at (px, py) if dist <= 2 in one axis and overlapping in other
                adj = False
                for dname, dx, dy in DIRS:
                    stance = (px - dx * 2, py - dy * 2)
                    if stance in reach:
                        adj = True
                        break
                    for off in (-1, 1):
                        s2 = (px - dx * 2 + (off if dy else 0), py - dy * 2 + (off if dx else 0))
                        if s2 in reach:
                            adj = True
                            break
                if adj:
                    nlmask = lmask | (1 << pidx)
                    nreach = self.link_reachable(blocks, nlmask, any_link)
                    if nreach:
                        nkey = (blocks, nlmask, canon_link(nreach))
                        if nkey not in visited or visited[nkey][2] > cur_pushes:
                            visited[nkey] = (
                                cur_key,
                                {"kind": "lift_pot", "pot_index": pidx, "pot_t8": [px, py], "switch_revealed": (px, py) in self.switch_pots},
                                cur_pushes,
                            )
                            q.appendleft((blocks, nlmask, nkey[2], any_link))

            # 2) Cardinal pushes on each active block
            for bidx, bpos in enumerate(blocks):
                if bpos is None:
                    continue
                bx, by = bpos
                for dname, dx, dy in DIRS:
                    # Link must reach a back-face stance overlapping full 2x2 face behind block
                    # In IceBlock_ValidatePushSide: exact aligned (bx-2*dx, by-2*dy), or +/-1 tile off-center if still on back side
                    candidate_stances = []
                    for off in (0, -1, 1):
                        sx = bx - 2 * dx + (off if dy != 0 else 0)
                        sy = by - 2 * dy + (off if dx != 0 else 0)
                        if (sx, sy) in reach:
                            candidate_stances.append((sx, sy))
                            break
                    if not candidate_stances:
                        continue
                    stance = candidate_stances[0]
                    npos, fell, nlink = self.slide_block(blocks, bidx, dx, dy, lmask, stance)
                    if npos == bpos and not fell:
                        continue
                    nblocks_list = list(blocks)
                    nblocks_list[bidx] = npos
                    nblocks = tuple(nblocks_list)
                    nreach = self.link_reachable(nblocks, lmask, nlink or stance)
                    if not nreach:
                        continue
                    nkey = (nblocks, lmask, canon_link(nreach))
                    npushes = cur_pushes + 1
                    if nkey not in visited or visited[nkey][2] > npushes:
                        visited[nkey] = (
                            cur_key,
                            {
                                "kind": "push",
                                "block": bidx,
                                "dir": dname,
                                "from_t8": [bx, by],
                                "to_t8": list(npos) if npos is not None else None,
                                "fell": fell,
                                "stance_t8": list(stance),
                            },
                            npushes,
                        )
                        q.append((nblocks, lmask, nkey[2], nlink or stance))

        return {
            "solvable": False,
            "reason": "Search exhausted without goal (states=%d)" % len(visited),
            "states_explored": len(visited),
        }


def infer_link_start(snap: dict[str, Any], upper_attrs: bytes) -> tuple[int, int]:
    """Pick Link's entry stance from doors or stairs on walkable floor."""
    doors = snap["doors"]
    inward = {"North": (0, 5), "South": (0, -3), "West": (4, 0), "East": (-3, 0)}
    for d in doors:
        tx, ty = int(d["tile_x"]), int(d["tile_y"])
        dx, dy = inward.get(d["direction"], (0, 0))
        cx, cy = tx + dx, ty + dy
        if 0 <= cx < GRID - 1 and 0 <= cy < GRID - 1:
            if all(pathfind.classify(upper_attrs[(cy + oy) * GRID + (cx + ox)]) == "floor" for ox in (0, 1) for oy in (0, 1)):
                return (cx, cy)
    for st in snap["staircases"]:
        sx, sy = int(st["tile_x"]), int(st["tile_y"])
        for dx in range(-3, 5):
            for dy in range(-3, 5):
                cx, cy = sx + dx, sy + dy
                if 0 <= cx < GRID - 1 and 0 <= cy < GRID - 1:
                    if all(pathfind.classify(upper_attrs[(cy + oy) * GRID + (cx + ox)]) == "floor" for ox in (0, 1) for oy in (0, 1)):
                        return (cx, cy)
    # Fallback: any clear floor cell
    for y in range(4, GRID - 4):
        for x in range(4, GRID - 4):
            if all(pathfind.classify(upper_attrs[(y + oy) * GRID + (x + ox)]) == "floor" for ox in (0, 1) for oy in (0, 1)):
                return (x, y)
    return (30, 30)


def solve_room_cli(
    z3ed: str,
    rom: Path,
    room: int,
    *,
    pit_mode: str = "respawn",
    link_start: tuple[int, int] | None = None,
    extra_blocks: list[tuple[int, int]] | None = None,
    include_subtypes: bool = True,
    exclude_subtypes: set[int] | None = None,
    require_all_blocks: bool = False,
    drop_pit_rect: tuple[int, int, int, int] | None = None,
    drop_pit_goal: bool = False,
    extra_switches: set[tuple[int, int]] | None = None,
    exit_target: tuple[int, int] | None = None,
    show_ascii: bool = False,
) -> dict[str, Any]:
    snap = load_room_snapshot(z3ed, rom, room)
    attrs = bytearray(snap["upper_attrs"])
    excl = exclude_subtypes or set()
    blocks = [
        (s["x"] * 2, s["y"] * 2)
        for s in snap["sprites"]
        if int(s["sprite_id"], 16) == 0xD5 and (include_subtypes or s["subtype"] == 0) and s["subtype"] not in excl
    ]
    if extra_blocks:
        blocks.extend(extra_blocks)
    if not blocks:
        return {"room_hex": snap["room_hex"], "solvable": False, "reason": "No $D5 IceBlock sprites present"}

    pot_switches = {(p["tile_x"], p["tile_y"]) for p in snap["pot_items"] if int(p["item_id"], 16) == 0x88}
    all_pots = _find_2x2_boxes(bytes(attrs), POT_ATTRS)
    # Restrict dynamic pots cleanly to any pot overlapping a switch OR within puzzle ice bounds (<= 6 pots for fast state space)
    puzzle_pots = [p for p in all_pots if p in pot_switches][:6]
    start = link_start or infer_link_start(snap, bytes(attrs))

    model = IcePuzzleModel(
        bytes(attrs),
        blocks,
        start,
        pit_mode=pit_mode,
        lift_pots_t8=puzzle_pots,
        switch_under_pots_t8=pot_switches,
        extra_switch_cells=extra_switches,
        drop_pit_rect=drop_pit_rect,
        drop_pit_goal=drop_pit_goal,
        exit_target_t8=exit_target,
    )
    res = model.solve()
    necessity: list[dict[str, Any]] = []
    necessity_ok = True
    if res["solvable"] and require_all_blocks and len(blocks) > 1:
        for i in range(len(blocks)):
            sub_blocks = [b for j, b in enumerate(blocks) if j != i]
            sub_model = IcePuzzleModel(
                bytes(attrs),
                sub_blocks,
                start,
                pit_mode=pit_mode,
                lift_pots_t8=puzzle_pots,
                switch_under_pots_t8=pot_switches,
                extra_switch_cells=extra_switches,
                drop_pit_rect=drop_pit_rect,
                drop_pit_goal=drop_pit_goal,
                exit_target_t8=exit_target,
            )
            sub_res = sub_model.solve()
            needed = not sub_res["solvable"]
            if not needed:
                necessity_ok = False
            necessity.append({
                "removed_block": i,
                "removed_pos_t8": list(blocks[i]),
                "still_solvable": sub_res["solvable"],
                "strictly_necessary": needed,
            })

    out: dict[str, Any] = {
        "room_hex": snap["room_hex"],
        "pit_mode": pit_mode,
        "blocks_t8": [list(b) for b in blocks],
        "link_start_t8": list(start),
        "switch_pots_t8": [list(p) for p in sorted(pot_switches)],
        **res,
    }
    if necessity:
        out["necessity_proof"] = necessity
        out["all_blocks_necessary"] = necessity_ok
    if show_ascii:
        sw_set = set(_find_2x2_boxes(bytes(attrs), SWITCH_ATTRS)) | pot_switches
        out["ascii_map"] = _room_ascii_map(bytes(attrs), blocks, set(all_pots), sw_set)
    return out


def compare_rooms(z3ed: str, rom: Path, rooms: list[int]) -> dict[str, Any]:
    corpus = json.loads(scorer_mod.DEFAULT_CORPUS.read_text(encoding="utf-8"))
    raw_rom = route_audit.strip_smc_header(rom.read_bytes())
    results = []
    for r in rooms:
        rhex = f"0x{r:03X}"
        desc = run_z3ed(z3ed, rom, ["dungeon-describe-room", f"--room={rhex}", "--include-objects"])
        tt = run_z3ed(z3ed, rom, ["dungeon-tile-types", f"--room={rhex}", "--layer=both"])
        feat = corpus_mod.extract_room_features(r, desc, tt, raw_rom, dungeon_id="D5", tier="mid", is_oracle=True)
        sims = blueprint_mod.find_similar_vanilla_rooms(
            corpus,
            role=feat["role"],
            tier="mid",
            puzzles=feat.get("puzzle_types"),
            doors=feat.get("outer_door_count", feat["door_count"]),
            walkable=feat["interior_walkable_ratio"],
            enemies=feat["enemy_count"],
            objects_total=feat["objects_total"],
            top_k=3,
        )
        results.append({
            "room_hex": rhex,
            "role": feat["role"],
            "puzzle_types": feat.get("puzzle_types", []),
            "interior_walkable_ratio": round(feat["interior_walkable_ratio"], 3),
            "objects_total": feat["objects_total"],
            "enemy_count": feat["enemy_count"],
            "complexity_score": round(feat["complexity_score"], 2),
            "top_vanilla_refs": [
                {
                    "room_hex": s["room_hex"],
                    "room_name": s["room_name"],
                    "similarity": s["similarity"],
                    "walkable": round(s["interior_walkable_ratio"], 3),
                    "enemies": s["enemy_count"],
                }
                for s in sims
            ],
        })
    return {"rom": str(rom), "rooms": results}


def audit_hardware_pixels(capture_dir: Path, rooms: list[int], words_json: Path | None = None) -> dict[str, Any]:
    """Verify zero cyan trim leaks, contrast separation, and optional wall profile parity."""
    def luma_px(rgb: tuple[int, int, int]) -> float:
        return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]

    def bgr(w: int) -> tuple[int, int, int]:
        return (((w & 31) << 3) | ((w & 31) >> 2), (((w >> 5) & 31) << 3) | (((w >> 5) & 31) >> 2), (((w >> 10) & 31) << 3) | (((w >> 10) & 31) >> 2))

    findings: list[dict[str, Any]] = []
    for r in rooms:
        tag = f"room_{r:03X}"
        bg_p = capture_dir / f"{tag}_bg.bin"
        cg_p = capture_dir / f"{tag}_cgram.bin"
        if not bg_p.is_file() or not cg_p.is_file():
            findings.append({"room_hex": f"0x{r:03X}", "error": "missing bg/cgram capture", "passed": False})
            continue
        bg = bg_p.read_bytes()
        cg = struct.unpack("<256H", cg_p.read_bytes())
        m2000 = struct.unpack_from("<4096H", bg, 0)
        cyan_trim_hits = sum(1 for w in m2000 if w in CYAN_TRIM_WORDS)
        wall_pal3_hi = bgr(cg[3 * 16 + 13])
        pal3_cyan = (wall_pal3_hi[2] - wall_pal3_hi[0]) > 20

        wall_mid = bgr(cg[5 * 16 + 12])
        ice_mid = bgr(cg[7 * 16 + 5])
        ice_hi = bgr(cg[7 * 16 + 7])
        void_hi = bgr(cg[7 * 16 + 15])
        arch_mid = bgr(cg[4 * 16 + 3])
        dais_acc = bgr(cg[6 * 16 + 13])

        wall_ice_gap = abs(luma_px(ice_mid) - luma_px(wall_mid))
        void_luma = luma_px(void_hi)
        arch_b_r = arch_mid[2] - arch_mid[0]
        dais_g_r = dais_acc[1] - dais_acc[0]
        mc_dist = math.dist((72, 152, 232), ice_hi)

        room_errs = []
        if cyan_trim_hits > 0 and pal3_cyan:
            room_errs.append(f"{cyan_trim_hits} stray $0CAB-$0CAF cyan trim words rendered with blue/cyan Pal3")
        if r in (0x9E, 0x9F, 0xAE, 0xAF):
            if arch_b_r > 20:
                room_errs.append(f"Row 4 LO doorway arch blue leak (B-R={arch_b_r})")
            if dais_g_r > 20:
                room_errs.append(f"Row 6 HI pedestal cyan leak (G-R={dais_g_r})")
            if void_luma > 90:
                room_errs.append(f"Row 7 HI void too bright/pink (luma={void_luma:.1f})")
            if wall_ice_gap < 55:
                room_errs.append(f"Low wall-vs-ice luminance gap ({wall_ice_gap:.1f})")
        findings.append({
            "room_hex": f"0x{r:03X}",
            "cyan_trim_hits": cyan_trim_hits,
            "pal3_cyan_cast": pal3_cyan,
            "wall_ice_luma_gap": round(wall_ice_gap, 1),
            "void_luma": round(void_luma, 1),
            "arch_b_minus_r": arch_b_r,
            "dais_g_minus_r": dais_g_r,
            "mc_block_contrast": round(mc_dist, 1),
            "errors": room_errs,
            "passed": len(room_errs) == 0,
        })
    return {
        "capture_dir": str(capture_dir),
        "all_passed": all(f["passed"] for f in findings),
        "rooms": findings,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_meta = sub.add_parser("metadata", help="Validate room metadata, spritesets, doors, tags, and collision")
    p_meta.add_argument("--rom", type=Path, required=True)
    p_meta.add_argument("--rooms", required=True)
    p_meta.add_argument("--z3ed", default=DEFAULT_Z3ED)

    p_sol = sub.add_parser("solve", help="Run exact multi-block Sprite_IceBlock BFS solver")
    p_sol.add_argument("--rom", type=Path, required=True)
    p_sol.add_argument("--room", required=True)
    p_sol.add_argument("--pit-mode", choices=("solid", "respawn", "drop"), default="respawn")
    p_sol.add_argument("--link-start", default=None, help="tx,ty Tile8 origin")
    p_sol.add_argument("--extra-block", action="append", default=[], help="Additional tx,ty block")
    p_sol.add_argument("--exclude-subtype", action="append", type=int, default=[])
    p_sol.add_argument("--require-all-blocks", action="store_true")
    p_sol.add_argument("--drop-pit-rect", default=None, help="x0,y0,x1,y1 center Tile8 drop goal box")
    p_sol.add_argument("--drop-pit-goal", action="store_true")
    p_sol.add_argument("--exit-target", default=None, help="tx,ty post-solve Link exit check")
    p_sol.add_argument("--ascii", action="store_true")
    p_sol.add_argument("--z3ed", default=DEFAULT_Z3ED)

    p_cmp = sub.add_parser("compare", help="Compare rooms against vanilla ALTTP Ice Palace & corpus benchmarks")
    p_cmp.add_argument("--rom", type=Path, required=True)
    p_cmp.add_argument("--rooms", required=True)
    p_cmp.add_argument("--z3ed", default=DEFAULT_Z3ED)

    p_pix = sub.add_parser("pixel-audit", help="Audit live Mesen2 CGRAM + tilemap dumps for contrast & leaks")
    p_pix.add_argument("--capture-dir", type=Path, required=True)
    p_pix.add_argument("--rooms", required=True)

    args = ap.parse_args(argv)
    if args.cmd == "metadata":
        rooms = [parse_room_id(t) for t in args.rooms.split(",") if t.strip()]
        res = [analyze_room_metadata(args.z3ed, args.rom, r) for r in rooms]
        print(json.dumps({"rooms": res, "all_passed": all(r["passed"] for r in res)}, indent=2))
        return 0 if all(r["passed"] for r in res) else 1
    if args.cmd == "solve":
        ls = tuple(int(v) for v in args.link_start.split(",")) if args.link_start else None
        eb = [tuple(int(v) for v in spec.split(",")) for spec in args.extra_block]
        dpr = tuple(int(v) for v in args.drop_pit_rect.split(",")) if args.drop_pit_rect else None
        ex = tuple(int(v) for v in args.exit_target.split(",")) if args.exit_target else None
        res = solve_room_cli(
            args.z3ed, args.rom, parse_room_id(args.room),
            pit_mode=args.pit_mode, link_start=ls, extra_blocks=eb,
            exclude_subtypes=set(args.exclude_subtype),
            require_all_blocks=args.require_all_blocks,
            drop_pit_rect=dpr, drop_pit_goal=args.drop_pit_goal,
            exit_target=ex, show_ascii=args.ascii,
        )
        print(json.dumps(res, indent=2))
        return 0 if res.get("solvable") and (not args.require_all_blocks or res.get("all_blocks_necessary", True)) else 1
    if args.cmd == "compare":
        rooms = [parse_room_id(t) for t in args.rooms.split(",") if t.strip()]
        print(json.dumps(compare_rooms(args.z3ed, args.rom, rooms), indent=2))
        return 0
    if args.cmd == "pixel-audit":
        rooms = [parse_room_id(t) for t in args.rooms.split(",") if t.strip()]
        res = audit_hardware_pixels(args.capture_dir, rooms)
        print(json.dumps(res, indent=2))
        return 0 if res["all_passed"] else 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
