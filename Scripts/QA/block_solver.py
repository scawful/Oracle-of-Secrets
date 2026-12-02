#!/usr/bin/env python3
"""Static BFS solver for pushable blocks and sliding ice blocks ($D5 / $1C).

Reuses the COLMAPA/COLMAPB reader API exported by `Scripts/QA/layer_lint.py`
(Lane T5) and models Oracle of Secrets' exact ice-block physics from
`Sprites/Objects/ice_block.asm` and `Sprites/Objects/ice_block_gfx.asm`:

  - Direction locking & side validation (`IceBlock_ValidatePushSide`):
    Link must stand on the opposite side of the block from the push direction.
  - Probe set 9 leading-edge collision (`SprTileDie |= $90`,
    `IceBlock_StopAtWall`, `IceBlock_StopAtRail`):
    Block slides in 8px (1 Tile8) steps until a solid wall, statue ($27),
    unlifted pot ($70-$7F), raised peg ($67), or sibling $D5/$1C stops it.
  - Center-point switch activation (`IceBlock_GetCenterAttr`,
    `Sprite_IceBlock_CheckForSwitch`):
    Checks `(bx + 1, by + 1)` against switch tiles `$23, $24, $25, $3B`
    (plus pot-hidden switches with pot_item `0x88` per `usdasm #_01E71E`).
  - Pit-only recovery (`IceBlock_IsPitRoom`, `IceBlock_PitStep`):
    In pit-recovery rooms (`$AF`, `$BF`), `$20` pit tiles are traversable on
    the leading edge and reset the block to its spawn position when its center
    enters `$20`. In `$CE` (`IceBlock_CE_PitDrop_Long`), entering `$20` drops
    the block to `$AF` below.
  - Movable statues (`$1C`): push/pull 1 Tile8 per step onto walkable floor.
  - Vanilla pushable blocks (`kind == "pushable_block"`): 1-step 16px push.
"""

from __future__ import annotations

import argparse
from collections import deque
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import subprocess
import sys
from typing import Iterable, Optional, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from Scripts.QA.layer_lint import (
    BETA_ROOM_GROUPS,
    COLMAP_SIZE,
    DEFAULT_Z3ED,
    PIT_TILE_TYPE,
    RoomCollisionMaps,
    RoomData,
    WALKABLE_TILE_TYPES,
    load_room_colmaps,
    load_room_data,
)
from Scripts.QA import vanilla_profile

ICE_BLOCK_SPRITE_ID = 0xD5
STATUE_SPRITE_ID = 0x1C

# Sprite_IceBlock_CheckForSwitch (Sprites/Objects/ice_block.asm:604-608)
SWITCH_TILE_TYPES: frozenset[int] = frozenset({0x23, 0x24, 0x25, 0x3B})

# RevealPotItem (usdasm/bank_01.asm #_01E71E): item_id == 0x88 reveals switch $23
POT_SWITCH_ITEM_ID = 0x88

# IceBlock_IsPitRoom (Sprites/Objects/ice_block.asm:433-438, !ENABLE_D5_GLACIA_CHUTES == 0)
PIT_RECOVERY_ROOMS: frozenset[int] = frozenset({0xAF, 0xBF})

# IceBlock_CE_PitDrop_Long (Sprites/Objects/ice_block_gfx.asm:344)
CROSS_FLOOR_DROP_ROOMS: frozenset[int] = frozenset({0xCE})

# Cardinal push directions: (label, dx_tile8, dy_tile8)
CARDINAL_DIRS: tuple[tuple[str, int, int], ...] = (
    ("R", 1, 0),
    ("L", -1, 0),
    ("D", 0, 1),
    ("U", 0, -1),
)


# ---------------------------------------------------------------------------
# Data Structures
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BlockEntity:
    """A pushable or sliding block in a dungeon room (Tile8 coordinates)."""

    index: int
    kind: str  # "ice_block" | "statue" | "pushable_block"
    layer: int  # 0 = COLMAPA (upper), 1 = COLMAPB (lower)
    x: int  # Tile8 top-left X (0..62)
    y: int  # Tile8 top-left Y (0..62)
    sprite_id: Optional[int] = None
    subtype: int = 0

    def footprint(self) -> tuple[tuple[int, int], ...]:
        return (
            (self.x, self.y),
            (self.x + 1, self.y),
            (self.x, self.y + 1),
            (self.x + 1, self.y + 1),
        )


@dataclass(frozen=True)
class SwitchTarget:
    """A floor switch target (visible in COLMAP or hidden under a 0x88 pot)."""

    index: int
    layer: int
    x: int  # Tile8 top-left X
    y: int  # Tile8 top-left Y
    tile_type: int
    source: str  # "colmap" | "pot_switch"
    cells: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class PushStep:
    """One player action in a shortest-path block solution."""

    direction: str  # "R" | "L" | "D" | "U"
    action: str  # "push" | "pull"
    from_pos: tuple[int, int]
    to_pos: tuple[int, int]
    outcome: str  # "slide" | "step" | "switch" | "pit_reset" | "pit_drop"


@dataclass(frozen=True)
class BlockReachSummary:
    """Reachability summary for a single block (regardless of switches)."""

    block_index: int
    block_kind: str
    block_layer: int
    spawn: tuple[int, int]
    visited_positions: int
    pit_resets_observed: int
    reachable_bounds_tile8: tuple[int, int, int, int]  # (min_x, min_y, max_x, max_y)
    reachable_bounds_px: tuple[int, int, int, int]  # (min_x*8, min_y*8, max_x*8, max_y*8)


@dataclass(frozen=True)
class BlockSwitchAttempt:
    """Result of attempting to reach one switch with one specific block."""

    block_index: int
    block_kind: str
    block_spawn: tuple[int, int]
    block_layer: int
    solvable: bool
    push_count: Optional[int]
    sequence: tuple[PushStep, ...]
    visited_positions: int
    pit_resets_observed: int


@dataclass(frozen=True)
class SwitchSolveResult:
    """Aggregated solvability result for one switch across all blocks in the room."""

    switch_index: int
    switch_layer: int
    switch_pos: tuple[int, int]
    switch_tile_type: str
    switch_source: str
    solvable: bool
    best_block_index: Optional[int]
    best_block_kind: Optional[str]
    min_pushes: Optional[int]
    shortest_sequence: tuple[PushStep, ...]
    attempts: tuple[BlockSwitchAttempt, ...]


@dataclass(frozen=True)
class RoomBlockReport:
    """Complete push/ice-block analysis for a single dungeon room."""

    room_id: int
    room_name: str
    pit_recovery: bool
    cross_floor_drop: bool
    blocks: tuple[BlockEntity, ...]
    switches: tuple[SwitchTarget, ...]
    block_reachability: tuple[BlockReachSummary, ...]
    switch_results: tuple[SwitchSolveResult, ...]
    status: str  # "solvable" | "unsolvable" | "no_switches" | "no_blocks"

    @property
    def all_switches_solvable(self) -> bool:
        return all(sr.solvable for sr in self.switch_results)


# ---------------------------------------------------------------------------
# z3ed Room Export Loader (pot switches + vanilla pushable blocks)
# ---------------------------------------------------------------------------


def _extract_json_object(raw_output: str) -> dict:
    start = raw_output.find("{")
    if start < 0:
        raise ValueError(f"No JSON object found in z3ed output: {raw_output[:200]!r}")
    return json.loads(raw_output[start:])


def _load_room_export_json(
    rom_path: Path | str,
    room_id: int,
    *,
    z3ed_path: Path | str = DEFAULT_Z3ED,
    timeout: int = 30,
) -> Optional[dict]:
    """Run `z3ed dungeon-export-room` for pot_items and liftable pushable blocks.

    Returns None only for expanded rooms (>0x127) where vanilla pot_items tables
    do not apply. Raises RuntimeError if z3ed fails or emits invalid JSON for a
    standard room (0x00..0x127), so pot switches (0x88) and pushable blocks can
    never vanish silently.
    """
    if room_id > 0x127:
        return None
    cmd = [
        str(z3ed_path),
        "dungeon-export-room",
        "--rom",
        str(rom_path),
        "--room",
        f"{room_id:X}",
        "--format",
        "json",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()[:240]
        raise RuntimeError(
            f"z3ed dungeon-export-room failed for room 0x{room_id:02X} "
            f"(rc={proc.returncode}): {detail}"
        )
    try:
        return _extract_json_object(proc.stdout)
    except (ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            f"z3ed dungeon-export-room returned invalid JSON for room 0x{room_id:02X}: {exc}"
        ) from exc


def parse_pot_switches_from_export(export_payload: Optional[dict]) -> list[tuple[int, int, int]]:
    """Return [(layer, tile_x, tile_y), ...] for paired pot items with item_id == 0x88."""
    if not export_payload:
        return []
    pot_items = export_payload.get("pot_items") or {}
    results: list[tuple[int, int, int]] = []
    for item in pot_items.get("items", []):
        if item.get("pair_status") == "orphaned":
            continue
        item_id = int(str(item.get("item_id", "0")), 0)
        if item_id != POT_SWITCH_ITEM_ID:
            continue
        plane = str(item.get("plane", "upper")).lower()
        layer = 1 if plane == "lower" else 0
        tx = int(item["tile_x"])
        ty = int(item["tile_y"])
        results.append((layer, tx, ty))
    return results


def parse_pushable_blocks_from_export(export_payload: Optional[dict]) -> list[BlockEntity]:
    """Extract vanilla pushable_block liftable slots from dungeon-export-room JSON."""
    if not export_payload:
        return []
    pot_items = export_payload.get("pot_items") or {}
    liftables = pot_items.get("liftables") or {}
    blocks: list[BlockEntity] = []
    for slot in liftables.get("slots", []):
        if slot.get("kind") != "pushable_block":
            continue
        plane = str(slot.get("plane", "upper")).lower()
        layer = 1 if plane == "lower" else 0
        blocks.append(
            BlockEntity(
                index=int(slot.get("slot", len(blocks))),
                kind="pushable_block",
                layer=layer,
                x=int(slot["tile_x"]),
                y=int(slot["tile_y"]),
                sprite_id=None,
                subtype=0,
            )
        )
    return blocks


# ---------------------------------------------------------------------------
# Extraction Helpers
# ---------------------------------------------------------------------------


def extract_blocks(
    room: RoomData,
    *,
    vanilla_push_blocks: Sequence[BlockEntity] = (),
    vanilla: bool = False,
) -> list[BlockEntity]:
    """Collect all $D5 ice blocks (Oracle only), $1C statues, and vanilla pushable blocks."""
    blocks: list[BlockEntity] = []
    for sp in room.sprites:
        if not vanilla and sp.sprite_id == ICE_BLOCK_SPRITE_ID:
            blocks.append(
                BlockEntity(
                    index=sp.index,
                    kind="ice_block",
                    layer=sp.layer,
                    x=sp.tile8_x,
                    y=sp.tile8_y,
                    sprite_id=sp.sprite_id,
                    subtype=sp.subtype,
                )
            )
        elif sp.sprite_id == STATUE_SPRITE_ID:
            blocks.append(
                BlockEntity(
                    index=sp.index,
                    kind="statue",
                    layer=sp.layer,
                    x=sp.tile8_x,
                    y=sp.tile8_y,
                    sprite_id=sp.sprite_id,
                    subtype=sp.subtype,
                )
            )
    blocks.extend(vanilla_push_blocks)
    return blocks


def extract_switches(
    colmaps: RoomCollisionMaps,
    *,
    pot_switches: Sequence[tuple[int, int, int]] = (),
) -> list[SwitchTarget]:
    """Find all floor switch clusters in COLMAPA/B plus pot-hidden switches."""
    switches: list[SwitchTarget] = []
    for layer in (0, 1):
        grid = colmaps.grid(layer)
        visited: set[tuple[int, int]] = set()
        for y in range(COLMAP_SIZE):
            for x in range(COLMAP_SIZE):
                t = grid[y][x]
                if t not in SWITCH_TILE_TYPES or (x, y) in visited:
                    continue
                # Flood-fill connected cells of the same switch tile type
                comp: list[tuple[int, int]] = []
                q = deque([(x, y)])
                visited.add((x, y))
                while q:
                    cx, cy = q.popleft()
                    comp.append((cx, cy))
                    for _, dx, dy in CARDINAL_DIRS:
                        nx, ny = cx + dx, cy + dy
                        if (
                            0 <= nx < COLMAP_SIZE
                            and 0 <= ny < COLMAP_SIZE
                            and (nx, ny) not in visited
                            and grid[ny][nx] == t
                        ):
                            visited.add((nx, ny))
                            q.append((nx, ny))
                comp.sort(key=lambda p: (p[1], p[0]))
                min_x = min(p[0] for p in comp)
                min_y = min(p[1] for p in comp)
                switches.append(
                    SwitchTarget(
                        index=len(switches),
                        layer=layer,
                        x=min_x,
                        y=min_y,
                        tile_type=t,
                        source="colmap",
                        cells=tuple(comp),
                    )
                )

    existing_cells = {(sw.layer, cell) for sw in switches for cell in sw.cells}
    for layer, tx, ty in pot_switches:
        footprint = tuple(
            (tx + dx, ty + dy)
            for dy in range(2)
            for dx in range(2)
            if 0 <= tx + dx < COLMAP_SIZE and 0 <= ty + dy < COLMAP_SIZE
        )
        if any((layer, c) in existing_cells for c in footprint):
            continue
        switches.append(
            SwitchTarget(
                index=len(switches),
                layer=layer,
                x=tx,
                y=ty,
                tile_type=0x23,
                source="pot_switch",
                cells=footprint,
            )
        )
    return switches


def build_effective_grid(
    colmaps: RoomCollisionMaps,
    layer: int,
    *,
    pot_switches: Sequence[tuple[int, int, int]] = (),
) -> list[list[int]]:
    """Build a mutable 64x64 Tile8 grid with pot-switch tiles revealed as 0x23."""
    grid = [list(row) for row in colmaps.grid(layer)]
    for sw_layer, tx, ty in pot_switches:
        if sw_layer != layer:
            continue
        for dy in range(2):
            for dx in range(2):
                nx, ny = tx + dx, ty + dy
                if 0 <= nx < COLMAP_SIZE and 0 <= ny < COLMAP_SIZE:
                    grid[ny][nx] = 0x23
    return grid


# ---------------------------------------------------------------------------
# Low-Level Physics & Reachability Primitives
# ---------------------------------------------------------------------------


def _tile_at(grid: Sequence[Sequence[int]], x: int, y: int) -> int:
    if 0 <= x < COLMAP_SIZE and 0 <= y < COLMAP_SIZE:
        return grid[y][x]
    return 0x01


def _leading_edge_cells(bx: int, by: int, dx: int, dy: int) -> tuple[tuple[int, int], tuple[int, int]]:
    """Probe set 9 leading-edge Tile8 cells immediately ahead of the 2x2 block."""
    if dx == 1:
        return ((bx + 2, by), (bx + 2, by + 1))
    if dx == -1:
        return ((bx - 1, by), (bx - 1, by + 1))
    if dy == 1:
        return ((bx, by + 2), (bx + 1, by + 2))
    return ((bx, by - 1), (bx + 1, by - 1))


def _push_side_cells(bx: int, by: int, dx: int, dy: int) -> tuple[tuple[int, int], tuple[int, int]]:
    """Opposite-side Tile8 cells where Link must stand to push in (dx, dy)."""
    if dx == 1:
        return ((bx - 1, by), (bx - 1, by + 1))
    if dx == -1:
        return ((bx + 2, by), (bx + 2, by + 1))
    if dy == 1:
        return ((bx, by - 1), (bx + 1, by - 1))
    return ((bx, by + 2), (bx + 1, by + 2))


def _pull_back_cells(bx: int, by: int, dx: int, dy: int) -> tuple[tuple[int, int], tuple[int, int]]:
    """Cells Link steps back into when pulling a $1C statue in direction (dx, dy)."""
    if dx == 1:
        return ((bx + 3, by), (bx + 3, by + 1))
    if dx == -1:
        return ((bx - 2, by), (bx - 2, by + 1))
    if dy == 1:
        return ((bx, by + 3), (bx + 1, by + 3))
    return ((bx, by - 2), (bx + 1, by - 2))


def _block_footprint(bx: int, by: int) -> tuple[tuple[int, int], ...]:
    return ((bx, by), (bx + 1, by), (bx, by + 1), (bx + 1, by + 1))


def slide_ice_block(
    grid: Sequence[Sequence[int]],
    bx: int,
    by: int,
    dx: int,
    dy: int,
    *,
    spawn: tuple[int, int],
    pit_recovery: bool = False,
    cross_floor_drop: bool = False,
    sibling_cells: frozenset[tuple[int, int]] = frozenset(),
) -> tuple[int, int, str]:
    """Simulate a single cardinal push of a $D5 ice block until it stops.

    Returns `(final_bx, final_by, outcome)` where outcome is one of:
      - "slide": stopped at a wall, statue, unlifted pot, or sibling block
      - "switch": stopped on a switch tile ($23/$24/$25/$3B)
      - "pit_reset": fell into a $20 pit in a pit-recovery room and returned to `spawn`
      - "pit_drop": fell into a $20 pit in a cross-floor drop room ($CE -> $AF)
    """
    cx, cy = bx, by
    pit_passable = pit_recovery or cross_floor_drop

    for _ in range(COLMAP_SIZE):
        lead = _leading_edge_cells(cx, cy, dx, dy)
        blocked = False
        for px, py in lead:
            if (px, py) in sibling_cells:
                blocked = True
                break
            t = _tile_at(grid, px, py)
            if t in WALKABLE_TILE_TYPES:
                continue
            if pit_passable and t == PIT_TILE_TYPE:
                continue
            blocked = True
            break
        if blocked:
            return (cx, cy, "slide")

        cx += dx
        cy += dy

        # Center probe (SprX + 8, SprY + 8) -> Tile8 (cx + 1, cy + 1)
        center_tile = _tile_at(grid, cx + 1, cy + 1)
        if pit_recovery and center_tile == PIT_TILE_TYPE:
            return (spawn[0], spawn[1], "pit_reset")
        if cross_floor_drop and center_tile == PIT_TILE_TYPE:
            return (cx, cy, "pit_drop")
        if center_tile in SWITCH_TILE_TYPES:
            return (cx, cy, "switch")

    return (cx, cy, "slide")


STAIR_AND_WARP_TILE_TYPES: frozenset[int] = frozenset({
    0x1D, 0x1E, 0x1F, 0x22, 0x3D, 0x3E, 0x3F, 0x4B,
})
# Link can walk through open doorway thresholds (0x80..0x8F) and lift normal room pots (0x70..0x7F)
LINK_TRAVERSABLE_EXTRA_TYPES: frozenset[int] = frozenset({
    *range(0x70, 0x80),
    *range(0x80, 0x90),
})


def _link_push_positions(bx: int, by: int, dx: int, dy: int) -> tuple[tuple[int, int], ...]:
    """Candidate 2x2 Link top-left Tile8 positions to push block at (bx, by) in (dx, dy)."""
    if dx == 1:
        return ((bx - 2, by), (bx - 2, by - 1), (bx - 2, by + 1))
    if dx == -1:
        return ((bx + 2, by), (bx + 2, by - 1), (bx + 2, by + 1))
    if dy == 1:
        return ((bx, by - 2), (bx - 1, by - 2), (bx + 1, by - 2))
    return ((bx, by + 2), (bx - 1, by + 2), (bx + 1, by + 2))


def _link_pull_positions(bx: int, by: int, dx: int, dy: int) -> tuple[tuple[int, int], tuple[int, int]]:
    """(stand_pos, step_back_pos) 2x2 Link top-left Tile8 positions to pull a $1C statue in (dx, dy)."""
    if dx == 1:
        return ((bx + 2, by), (bx + 3, by))
    if dx == -1:
        return ((bx - 2, by), (bx - 3, by))
    if dy == 1:
        return ((bx, by + 2), (bx, by + 3))
    return ((bx, by - 2), (bx, by - 3))


def _link_walkable(
    grid: Sequence[Sequence[int]],
    x: int,
    y: int,
    bx: int,
    by: int,
    sibling_cells: frozenset[tuple[int, int]],
) -> bool:
    """True when Link's full 2x2 (16x16 px) body at top-left (x, y) is walkable."""
    for dy in (0, 1):
        cy = y + dy
        for dx in (0, 1):
            cx = x + dx
            if bx <= cx < bx + 2 and by <= cy < by + 2:
                return False
            if (cx, cy) in sibling_cells:
                return False
            t = _tile_at(grid, cx, cy)
            if t not in WALKABLE_TILE_TYPES and t not in LINK_TRAVERSABLE_EXTRA_TYPES:
                return False
    return True


def _extract_room_entry_starts(
    room: RoomData,
    grid: Sequence[Sequence[int]],
    layer: int,
) -> tuple[list[tuple[int, int]], bool]:
    """Derive 2x2 Link entry positions from room doors and stair/warp tiles.

    Returns `(candidate_starts, has_room_entries)`. When `has_room_entries` is True,
    the solver MUST NOT fall back to seeding next to a walled-off block.
    """
    starts: list[tuple[int, int]] = []
    seen: set[tuple[int, int]] = set()

    def _add(lx: int, ly: int) -> None:
        if 0 <= lx < COLMAP_SIZE - 1 and 0 <= ly < COLMAP_SIZE - 1 and (lx, ly) not in seen:
            seen.add((lx, ly))
            starts.append((lx, ly))

    layer_doors = [
        d for d in room.doors
        if (1 if d.is_lower_layer else 0) == layer
    ]
    for d in layer_doors:
        direction = d.direction.lower()
        if direction == "north":
            for step in range(2, 6):
                for ox in (0, 1, 2):
                    _add(d.tile_x + ox, d.tile_y + step)
        elif direction == "south":
            for step in range(1, 5):
                for ox in (0, 1, 2):
                    _add(d.tile_x + ox, d.tile_y - step)
        elif direction == "west":
            for step in range(2, 6):
                for oy in (0, 1, 2):
                    _add(d.tile_x + step, d.tile_y + oy)
        elif direction == "east":
            for step in range(1, 5):
                for oy in (0, 1, 2):
                    _add(d.tile_x - step, d.tile_y + oy)

    has_stairs = False
    for y in range(COLMAP_SIZE - 1):
        row = grid[y]
        for x in range(COLMAP_SIZE - 1):
            if row[x] in STAIR_AND_WARP_TILE_TYPES:
                has_stairs = True
                for oy in (-1, 0, 1):
                    for ox in (-1, 0, 1):
                        _add(x + ox, y + oy)

    has_entries = bool(room.doors) or has_stairs
    return starts, has_entries


def _link_component(
    grid: Sequence[Sequence[int]],
    start_xy: tuple[int, int],
    bx: int,
    by: int,
    sibling_cells: frozenset[tuple[int, int]],
    cache: dict[tuple[int, int, int, int], frozenset[tuple[int, int]]],
) -> frozenset[tuple[int, int]]:
    """Compute Link's connected walkable Tile8 component with the block at (bx, by)."""
    key = (bx, by, start_xy[0], start_xy[1])
    cached = cache.get(key)
    if cached is not None:
        return cached
    if not _link_walkable(grid, start_xy[0], start_xy[1], bx, by, sibling_cells):
        empty: frozenset[tuple[int, int]] = frozenset()
        cache[key] = empty
        return empty
    vis = {start_xy}
    q = deque([start_xy])
    while q:
        x, y = q.popleft()
        for _, dx, dy in CARDINAL_DIRS:
            nx, ny = x + dx, y + dy
            if (nx, ny) not in vis and _link_walkable(grid, nx, ny, bx, by, sibling_cells):
                vis.add((nx, ny))
                q.append((nx, ny))
    frozen = frozenset(vis)
    rep = min(frozen)
    cache[key] = frozen
    cache[(bx, by, rep[0], rep[1])] = frozen
    return frozen


def _seed_link_components(
    grid: Sequence[Sequence[int]],
    block: BlockEntity,
    sibling_cells: frozenset[tuple[int, int]],
    cache: dict[tuple[int, int, int, int], frozenset[tuple[int, int]]],
    extra_link_starts: Sequence[tuple[int, int]] = (),
    room_entry_starts: Sequence[tuple[int, int]] = (),
    has_room_entries: bool = False,
) -> list[tuple[int, int]]:
    """Find canonical 2x2 Link component representatives from doors/stairs/explicit starts.

    Falls back to adjacent 2x2 walkable positions around the block ONLY for synthetic
    doorless/stairless unit-test grids with no explicit starts.
    """
    reps: set[tuple[int, int]] = set()
    explicit_or_entry = list(extra_link_starts) + list(room_entry_starts)
    if explicit_or_entry or has_room_entries:
        for lx, ly in explicit_or_entry:
            comp = _link_component(grid, (lx, ly), block.x, block.y, sibling_cells, cache)
            if comp:
                reps.add(min(comp))
        return sorted(reps)

    for _, dx, dy in CARDINAL_DIRS:
        for px, py in _link_push_positions(block.x, block.y, dx, dy):
            comp = _link_component(grid, (px, py), block.x, block.y, sibling_cells, cache)
            if comp:
                reps.add(min(comp))
        stand_xy, _ = _link_pull_positions(block.x, block.y, dx, dy)
        comp = _link_component(grid, stand_xy, block.x, block.y, sibling_cells, cache)
        if comp:
            reps.add(min(comp))
    return sorted(reps)


# ---------------------------------------------------------------------------
# Per-Block BFS Solvers
# ---------------------------------------------------------------------------


def _solve_block_against_switches(
    grid: Sequence[Sequence[int]],
    block: BlockEntity,
    switches: Sequence[SwitchTarget],
    *,
    pit_recovery: bool,
    cross_floor_drop: bool,
    sibling_cells: frozenset[tuple[int, int]],
    extra_link_starts: Sequence[tuple[int, int]] = (),
    room_entry_starts: Sequence[tuple[int, int]] = (),
    has_room_entries: bool = False,
    max_states: int = 20000,
) -> tuple[BlockReachSummary, dict[int, tuple[PushStep, ...]]]:
    """Run BFS for one block and return reachability + shortest path per switch."""
    spawn = (block.x, block.y)
    layer_switches = [sw for sw in switches if sw.layer == block.layer]
    switch_cell_map: dict[tuple[int, int], list[int]] = {}
    for sw in layer_switches:
        for cell in sw.cells:
            switch_cell_map.setdefault(cell, []).append(sw.index)

    comp_cache: dict[tuple[int, int, int, int], frozenset[tuple[int, int]]] = {}
    seed_reps = _seed_link_components(
        grid,
        block,
        sibling_cells,
        comp_cache,
        extra_link_starts=extra_link_starts,
        room_entry_starts=room_entry_starts,
        has_room_entries=has_room_entries,
    )

    visited_positions: set[tuple[int, int]] = {spawn}
    pit_resets = 0
    solutions: dict[int, tuple[PushStep, ...]] = {}

    # Check if block already starts on a switch
    start_center = (block.x + 1, block.y + 1)
    for sw_idx in switch_cell_map.get(start_center, ()):
        solutions[sw_idx] = ()

    # BFS queue stores (bx, by, link_rep, path_tuple)
    seen: set[tuple[int, int, tuple[int, int]]] = set()
    q: deque[tuple[int, int, tuple[int, int], tuple[PushStep, ...]]] = deque()
    for rep in seed_reps:
        st = (block.x, block.y, rep)
        seen.add(st)
        q.append((block.x, block.y, rep, ()))

    while q and len(seen) < max_states:
        bx, by, rep, path = q.popleft()
        comp = _link_component(grid, rep, bx, by, sibling_cells, comp_cache)

        if block.kind == "ice_block":
            for dname, dx, dy in CARDINAL_DIRS:
                valid_spots = [p for p in _link_push_positions(bx, by, dx, dy) if p in comp]
                if not valid_spots:
                    continue
                nbx, nby, outcome = slide_ice_block(
                    grid,
                    bx,
                    by,
                    dx,
                    dy,
                    spawn=spawn,
                    pit_recovery=pit_recovery,
                    cross_floor_drop=cross_floor_drop,
                    sibling_cells=sibling_cells,
                )
                if outcome == "pit_reset":
                    pit_resets += 1
                if outcome == "pit_drop":
                    continue
                if (nbx, nby) == (bx, by) and outcome == "slide":
                    continue

                visited_positions.add((nbx, nby))
                step = PushStep(
                    direction=dname,
                    action="push",
                    from_pos=(bx, by),
                    to_pos=(nbx, nby),
                    outcome=outcome,
                )
                npath = path + (step,)

                center = (nbx + 1, nby + 1)
                for sw_idx in switch_cell_map.get(center, ()):
                    if sw_idx not in solutions:
                        solutions[sw_idx] = npath

                # Link remains at a valid 2x2 push spot after the push
                for link_pos in valid_spots:
                    if not _link_walkable(grid, link_pos[0], link_pos[1], nbx, nby, sibling_cells):
                        continue
                    ncomp = _link_component(grid, link_pos, nbx, nby, sibling_cells, comp_cache)
                    if ncomp:
                        nrep = min(ncomp)
                        nst = (nbx, nby, nrep)
                        if nst not in seen:
                            seen.add(nst)
                            q.append((nbx, nby, nrep, npath))
                        break

        elif block.kind == "statue":
            # $1C movable statue: Link can push OR pull 1 Tile8 per step
            for dname, dx, dy in CARDINAL_DIRS:
                nbx, nby = bx + dx, by + dy
                lead = _leading_edge_cells(bx, by, dx, dy)
                if any(
                    (px, py) in sibling_cells or _tile_at(grid, px, py) not in WALKABLE_TILE_TYPES
                    for px, py in lead
                ):
                    continue

                # Push from opposite side (2x2 Link footprint)
                push_spots = [p for p in _link_push_positions(bx, by, dx, dy) if p in comp]
                if push_spots:
                    center = (nbx + 1, nby + 1)
                    outcome = "switch" if _tile_at(grid, center[0], center[1]) in SWITCH_TILE_TYPES else "step"
                    visited_positions.add((nbx, nby))
                    npath = path + (
                        PushStep(dname, "push", (bx, by), (nbx, nby), outcome),
                    )
                    for sw_idx in switch_cell_map.get(center, ()):
                        if sw_idx not in solutions:
                            solutions[sw_idx] = npath
                    for pspot in push_spots:
                        ncomp = _link_component(grid, pspot, nbx, nby, sibling_cells, comp_cache)
                        if ncomp:
                            nrep = min(ncomp)
                            nst = (nbx, nby, nrep)
                            if nst not in seen:
                                seen.add(nst)
                                q.append((nbx, nby, nrep, npath))
                            break

                # Pull from leading side (2x2 Link stands on stand_pos and steps back to pull_back_pos)
                stand_pos, pull_back_pos = _link_pull_positions(bx, by, dx, dy)
                if stand_pos in comp and _link_walkable(
                    grid, pull_back_pos[0], pull_back_pos[1], nbx, nby, sibling_cells
                ):
                    center = (nbx + 1, nby + 1)
                    outcome = "switch" if _tile_at(grid, center[0], center[1]) in SWITCH_TILE_TYPES else "step"
                    visited_positions.add((nbx, nby))
                    npath = path + (
                        PushStep(dname, "pull", (bx, by), (nbx, nby), outcome),
                    )
                    for sw_idx in switch_cell_map.get(center, ()):
                        if sw_idx not in solutions:
                            solutions[sw_idx] = npath
                    ncomp = _link_component(grid, pull_back_pos, nbx, nby, sibling_cells, comp_cache)
                    if ncomp:
                        nrep = min(ncomp)
                        nst = (nbx, nby, nrep)
                        if nst not in seen:
                            seen.add(nst)
                            q.append((nbx, nby, nrep, npath))

        elif block.kind == "pushable_block":
            # Vanilla ALTTP pushable block: moves once by 1 Tile16 (2 Tile8)
            if len(path) >= 1:
                continue
            for dname, dx, dy in CARDINAL_DIRS:
                spots = [p for p in _link_push_positions(bx, by, dx, dy) if p in comp]
                if not spots:
                    continue
                nbx, nby = bx + dx * 2, by + dy * 2
                dest_fp = _block_footprint(nbx, nby)
                if any(
                    (px, py) in sibling_cells or _tile_at(grid, px, py) not in WALKABLE_TILE_TYPES
                    for px, py in dest_fp
                ):
                    continue
                visited_positions.add((nbx, nby))
                center = (nbx + 1, nby + 1)
                outcome = "switch" if _tile_at(grid, center[0], center[1]) in SWITCH_TILE_TYPES else "step"
                npath = path + (PushStep(dname, "push", (bx, by), (nbx, nby), outcome),)
                for sw_idx in switch_cell_map.get(center, ()):
                    if sw_idx not in solutions:
                        solutions[sw_idx] = npath

    min_x = min(p[0] for p in visited_positions)
    min_y = min(p[1] for p in visited_positions)
    max_x = max(p[0] for p in visited_positions)
    max_y = max(p[1] for p in visited_positions)
    summary = BlockReachSummary(
        block_index=block.index,
        block_kind=block.kind,
        block_layer=block.layer,
        spawn=spawn,
        visited_positions=len(visited_positions),
        pit_resets_observed=pit_resets,
        reachable_bounds_tile8=(min_x, min_y, max_x, max_y),
        reachable_bounds_px=(min_x * 8, min_y * 8, max_x * 8, max_y * 8),
    )
    return summary, solutions


# ---------------------------------------------------------------------------
# Room-Level Solver API
# ---------------------------------------------------------------------------


def solve_room(
    room: RoomData,
    colmaps: RoomCollisionMaps,
    *,
    pot_switches: Sequence[tuple[int, int, int]] = (),
    vanilla_push_blocks: Sequence[BlockEntity] = (),
    pit_recovery: Optional[bool] = None,
    cross_floor_drop: Optional[bool] = None,
    extra_link_starts: Sequence[tuple[int, int]] = (),
    vanilla: bool = False,
) -> RoomBlockReport:
    """Solve all push/ice blocks against all floor switches in a single room."""
    if vanilla:
        is_pit_recovery = False if pit_recovery is None else pit_recovery
        is_cross_floor = False if cross_floor_drop is None else cross_floor_drop
    else:
        is_pit_recovery = (
            pit_recovery if pit_recovery is not None else (room.room_id in PIT_RECOVERY_ROOMS)
        )
        is_cross_floor = (
            cross_floor_drop
            if cross_floor_drop is not None
            else (room.room_id in CROSS_FLOOR_DROP_ROOMS)
        )

    blocks = extract_blocks(
        room, vanilla_push_blocks=vanilla_push_blocks, vanilla=vanilla
    )
    switches = extract_switches(colmaps, pot_switches=pot_switches)

    if not blocks:
        return RoomBlockReport(
            room_id=room.room_id,
            room_name=room.name,
            pit_recovery=is_pit_recovery,
            cross_floor_drop=is_cross_floor,
            blocks=(),
            switches=tuple(switches),
            block_reachability=(),
            switch_results=(),
            status="no_blocks",
        )

    grids = {
        0: build_effective_grid(colmaps, 0, pot_switches=pot_switches),
        1: build_effective_grid(colmaps, 1, pot_switches=pot_switches),
    }
    entry_starts_by_layer = {
        layer: _extract_room_entry_starts(room, grids[layer], layer)
        for layer in (0, 1)
    }

    reach_summaries: list[BlockReachSummary] = []
    # per_switch_attempts[sw.index] -> list[BlockSwitchAttempt]
    per_switch_attempts: dict[int, list[BlockSwitchAttempt]] = {sw.index: [] for sw in switches}

    for blk in blocks:
        siblings = frozenset(
            cell
            for other in blocks
            if other is not blk
            and other.layer == blk.layer
            and other.kind in ("ice_block", "statue")
            for cell in other.footprint()
        )
        room_starts, has_entries = entry_starts_by_layer[blk.layer]
        summary, sol_map = _solve_block_against_switches(
            grids[blk.layer],
            blk,
            switches,
            pit_recovery=is_pit_recovery,
            cross_floor_drop=is_cross_floor,
            sibling_cells=siblings,
            extra_link_starts=extra_link_starts,
            room_entry_starts=room_starts,
            has_room_entries=has_entries,
        )
        reach_summaries.append(summary)
        for sw in switches:
            seq = sol_map.get(sw.index)
            per_switch_attempts[sw.index].append(
                BlockSwitchAttempt(
                    block_index=blk.index,
                    block_kind=blk.kind,
                    block_spawn=(blk.x, blk.y),
                    block_layer=blk.layer,
                    solvable=seq is not None,
                    push_count=len(seq) if seq is not None else None,
                    sequence=seq if seq is not None else (),
                    visited_positions=summary.visited_positions,
                    pit_resets_observed=summary.pit_resets_observed,
                )
            )

    switch_results: list[SwitchSolveResult] = []
    for sw in switches:
        attempts = per_switch_attempts[sw.index]
        solved_attempts = [a for a in attempts if a.solvable and a.push_count is not None]
        if solved_attempts:
            best = min(solved_attempts, key=lambda a: a.push_count if a.push_count is not None else 10**9)
            switch_results.append(
                SwitchSolveResult(
                    switch_index=sw.index,
                    switch_layer=sw.layer,
                    switch_pos=(sw.x, sw.y),
                    switch_tile_type=f"0x{sw.tile_type:02X}",
                    switch_source=sw.source,
                    solvable=True,
                    best_block_index=best.block_index,
                    best_block_kind=best.block_kind,
                    min_pushes=best.push_count,
                    shortest_sequence=best.sequence,
                    attempts=tuple(attempts),
                )
            )
        else:
            switch_results.append(
                SwitchSolveResult(
                    switch_index=sw.index,
                    switch_layer=sw.layer,
                    switch_pos=(sw.x, sw.y),
                    switch_tile_type=f"0x{sw.tile_type:02X}",
                    switch_source=sw.source,
                    solvable=False,
                    best_block_index=None,
                    best_block_kind=None,
                    min_pushes=None,
                    shortest_sequence=(),
                    attempts=tuple(attempts),
                )
            )

    if not switches:
        status = "no_switches"
    elif all(sr.solvable for sr in switch_results):
        status = "solvable"
    else:
        status = "unsolvable"

    return RoomBlockReport(
        room_id=room.room_id,
        room_name=room.name,
        pit_recovery=is_pit_recovery,
        cross_floor_drop=is_cross_floor,
        blocks=tuple(blocks),
        switches=tuple(switches),
        block_reachability=tuple(reach_summaries),
        switch_results=tuple(switch_results),
        status=status,
    )


def solve_rom_room(
    rom_path: Path | str,
    room_id: int,
    *,
    z3ed_path: Path | str = DEFAULT_Z3ED,
    timeout: int = 30,
    vanilla: bool = False,
) -> RoomBlockReport:
    """Load room data, COLMAPA/B, and pot-switch/push-block metadata, then solve."""
    room = load_room_data(rom_path, room_id, z3ed_path=z3ed_path, timeout=timeout)
    colmaps = load_room_colmaps(rom_path, room_id, z3ed_path=z3ed_path, timeout=timeout)
    export_payload = _load_room_export_json(rom_path, room_id, z3ed_path=z3ed_path, timeout=timeout)
    pot_switches = parse_pot_switches_from_export(export_payload)
    vanilla_push_blocks = parse_pushable_blocks_from_export(export_payload)
    return solve_room(
        room,
        colmaps,
        pot_switches=pot_switches,
        vanilla_push_blocks=vanilla_push_blocks,
        vanilla=vanilla,
    )


def solve_rom_rooms(
    rom_path: Path | str,
    room_ids: Iterable[int],
    *,
    z3ed_path: Path | str = DEFAULT_Z3ED,
    timeout: int = 30,
    vanilla: bool = False,
) -> list[RoomBlockReport]:
    """Solve all rooms in `room_ids`."""
    return [
        solve_rom_room(
            rom_path, rid, z3ed_path=z3ed_path, timeout=timeout, vanilla=vanilla
        )
        for rid in room_ids
    ]


# ---------------------------------------------------------------------------
# Formatting & CLI
# ---------------------------------------------------------------------------


def _format_sequence(seq: Sequence[PushStep]) -> str:
    if not seq:
        return "(already on switch)"
    parts = []
    for st in seq:
        prefix = "pull-" if st.action == "pull" else ""
        tag = f"[{st.outcome}]" if st.outcome in ("switch", "pit_reset", "pit_drop") else ""
        parts.append(f"{prefix}{st.direction}({st.from_pos[0]},{st.from_pos[1]}->{st.to_pos[0]},{st.to_pos[1]}){tag}")
    return " -> ".join(parts)


def format_text_report(
    reports: Sequence[RoomBlockReport],
    *,
    only_block_rooms: bool = False,
) -> str:
    lines: list[str] = []
    shown = [r for r in reports if (not only_block_rooms or r.blocks)]
    solvable_rooms = [r for r in shown if r.status == "solvable"]
    unsolvable_rooms = [r for r in shown if r.status == "unsolvable"]
    no_switch_rooms = [r for r in shown if r.status == "no_switches"]

    lines.append(
        f"block_solver: scanned {len(reports)} room(s), "
        f"{len(solvable_rooms) + len(unsolvable_rooms) + len(no_switch_rooms)} with blocks "
        f"(solvable={len(solvable_rooms)}, unsolvable={len(unsolvable_rooms)}, "
        f"no_switches={len(no_switch_rooms)})"
    )
    for r in shown:
        flags = []
        if r.pit_recovery:
            flags.append("pit-recovery")
        if r.cross_floor_drop:
            flags.append("cross-floor-drop")
        flag_str = f" [{', '.join(flags)}]" if flags else ""
        lines.append(
            f"\nRoom 0x{r.room_id:02X} ({r.room_name}){flag_str}: {r.status.upper()} "
            f"(blocks={len(r.blocks)}, switches={len(r.switches)})"
        )
        for br in r.block_reachability:
            bx0, by0, bx1, by1 = br.reachable_bounds_tile8
            px0, py0, px1, py1 = br.reachable_bounds_px
            lines.append(
                f"  block[{br.block_index}] {br.block_kind} L{br.block_layer} "
                f"spawn={br.spawn}: visited={br.visited_positions} "
                f"bounds_t8=({bx0}..{bx1},{by0}..{by1}) bounds_px=({px0}..{px1},{py0}..{py1}) "
                f"pit_resets={br.pit_resets_observed}"
            )
        for sr in r.switch_results:
            verdict = "SOLVABLE" if sr.solvable else "UNSOLVABLE"
            lines.append(
                f"  switch[{sr.switch_index}] {sr.switch_tile_type} ({sr.switch_source}) "
                f"L{sr.switch_layer} at {sr.switch_pos}: {verdict}"
            )
            if sr.solvable:
                lines.append(
                    f"    best: block[{sr.best_block_index}] ({sr.best_block_kind}) "
                    f"in {sr.min_pushes} push(es): {_format_sequence(sr.shortest_sequence)}"
                )
    return "\n".join(lines)


def _parse_room_ids(raw: str) -> list[int]:
    ids: list[int] = []
    for tok in raw.split(","):
        tok = tok.strip()
        if not tok:
            continue
        if tok.lower().startswith("0x") or tok.startswith("$"):
            ids.append(int(tok.lstrip("$"), 16))
        else:
            ids.append(int(tok, 16))
    return ids


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Static BFS solver for pushable blocks and sliding ice blocks ($D5 / $1C)."
    )
    parser.add_argument("--rom", required=True, help="Path to a COPY of the ROM to inspect")
    parser.add_argument("--rooms", help="Comma-separated hex room IDs (e.g. DD,AF,CF)")
    parser.add_argument(
        "--groups",
        help=(
            "Comma-separated beta room groups from layer_lint.BETA_ROOM_GROUPS "
            "(e.g. D5_glacia_estate,D6_goron_mines)"
        ),
    )
    parser.add_argument(
        "--only-block-rooms",
        action="store_true",
        help="Only print rooms that contain at least one push/ice block",
    )
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--z3ed", default=str(DEFAULT_Z3ED), help="Path to z3ed binary")
    parser.add_argument(
        "--vanilla",
        action="store_true",
        help="Vanilla ALTTP profile (no Oracle $D5 ice blocks or pit-recovery hooks; --groups uses vanilla dungeon IDs)",
    )
    args = parser.parse_args(argv)

    group_map = vanilla_profile.VANILLA_ROOM_GROUPS if args.vanilla else BETA_ROOM_GROUPS
    room_ids: list[int] = []
    if args.rooms:
        room_ids.extend(_parse_room_ids(args.rooms))
    if args.groups:
        for g in args.groups.split(","):
            g = g.strip()
            key = g.upper() if args.vanilla else g
            if key not in group_map:
                parser.error(f"Unknown group {g!r}; choices: {sorted(group_map)}")
            room_ids.extend(group_map[key])
    if not room_ids:
        parser.error("Specify --rooms or --groups")

    # Deduplicate preserving order
    seen_ids: set[int] = set()
    ordered_ids = []
    for rid in room_ids:
        if rid not in seen_ids:
            seen_ids.add(rid)
            ordered_ids.append(rid)

    reports = solve_rom_rooms(
        args.rom, ordered_ids, z3ed_path=args.z3ed, vanilla=args.vanilla
    )

    if args.format == "json":
        shown = [r for r in reports if (not args.only_block_rooms or r.blocks)]
        payload = {
            "profile": "vanilla" if args.vanilla else "oracle",
            "rom": str(args.rom),
            "rooms_scanned": len(reports),
            "reports": [asdict(r) for r in shown],
        }
        print(json.dumps(payload, indent=2))
    else:
        print(format_text_report(reports, only_block_rooms=args.only_block_rooms))

    has_unsolvable = any(r.status == "unsolvable" for r in reports)
    return 1 if has_unsolvable else 0


if __name__ == "__main__":
    sys.exit(main())
