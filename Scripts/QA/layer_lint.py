#!/usr/bin/env python3
"""Sprite-layer and kill-tag static linter for ALTTP / Oracle of Secrets rooms.

Also exports a reusable COLMAPA/COLMAPB reader API (RoomCollisionMaps,
load_room_colmaps, parse_tile_types_json) consumed by Wave 2 tools such as
block_solver.py (Lane T8).

Engine references (usdasm):
  - COLMAPA ($7F2000, upper/BG1/layer 0) & COLMAPB ($7F3000, lower/BG2/layer 1):
    Underworld_LoadAttributeTable (#_01B8BF), TileDetection_Execute_underworld (#_07D9FC)
  - Separate-layer stairs ($1E/$1F north, $3E/$3F south): bank_01.asm #_01BB44/#_01BD30
  - Sprite layer bit 7 -> $0F20,X: bank_09.asm #_09C38C-#_09C395
  - Sprite-vs-Link layer check ($EE == $0F20,X): bank_06.asm #_06F2BB, #_06EB76
  - Room kill tags ($01-$0A doors, $26 block, $29-$32 chests, $3F boss):
    bank_01.asm #_01C27D-#_01C2FB, #_01C432-#_01C4DB
  - CheckIfScreenIsClear / CheckIfRoomIsClear ($0F60,X & $40 = ignore):
    bank_09.asm #_09AF32-#_09AF74; SpriteData_HitBox at $0DB44C (PC 0x6B44C)
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable, Optional, Sequence

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import vanilla_profile  # noqa: E402

COLMAP_SIZE = 64
DEFAULT_Z3ED = Path.home() / ".local/yaze/dev/current/z3ed"

# LoROM PC offset of SpriteData_HitBox ($0DB44C in bank $0D -> 0x0D*0x8000 + 0x344C)
SPRITE_HITBOX_TABLE_PC = 0x6B44C
SPRITE_HITBOX_IGNORE_KILL_BIT = 0x40

# Walkable floor tile attribute bytes (from yaze zelda3/common.cc & usdasm)
WALKABLE_TILE_TYPES: frozenset[int] = frozenset(
    {
        0x00,  # Standard floor
        0x05,
        0x06,
        0x07,
        0x09,  # Shallow water
        0x0A,
        0x0D,  # Spike floor
        0x0E,  # GT ice
        0x0F,  # Ice palace ice
        0x14,
        0x15,
        0x16,
        0x17,
        0x1D,  # North single-layer auto stairs
        0x1E,  # North layer-swap auto stairs
        0x1F,  # North layer-swap auto stairs
        0x21,
        0x22,  # Manual stairs
        0x23,  # Pot switch
        0x24,  # Pressure switch
        0x25,
        0x3A,  # Star tile (inactive)
        0x3B,  # Star tile (active)
        0x3C,
        0x3D,  # South single-layer auto stairs
        0x3E,  # South layer-swap auto stairs
        0x3F,  # South layer-swap auto stairs
        0x40,  # Thick grass
        0x41,
        0x45,
        0x47,
        0x48,  # Diggable ground
        0x49,
        0x4A,  # Diggable ground
        0x4B,  # Warp tile
        0x60,  # Rupee tile
        0x61,
        0x62,  # Bombable floor
        0x64,
        0x65,
        0x66,  # Crystal peg down
        0x68,  # Upwards conveyor
        0x69,  # Downwards conveyor
        0x6A,  # Leftwards conveyor
        0x6B,  # Rightwards conveyor
        # Somaria / minecart track tiles (walkable floor with track overlay)
        *range(0xB0, 0xBF),
    }
)

# Solid wall / void / overlay / pit tile attribute bytes
SOLID_OR_VOID_TILE_TYPES: frozenset[int] = frozenset(
    {
        0x01,  # Wall / collision
        0x02,  # Wall / collision
        0x03,  # Wall / collision
        0x04,  # Wall / collision
        0x0B,  # Collision
        0x0C,  # Overlay mask
        0x10,  # Slope
        0x11,
        0x12,
        0x13,
        0x18,
        0x19,
        0x1A,
        0x1B,
        0x1C,  # Layer 2 overlay (transparent BG1 cutout exposing BG2)
        0x20,  # Pit
        0x26,  # Stair collision
        0x27,  # Brazier / Fence / Statue / Block
        *range(0x28, 0x30),  # Ledges
        0x44,  # Spike
        *range(0x50, 0x5E),  # Bushes / rocks / signs / chests
        0x67,  # Crystal peg up
        *range(0x70, 0x80),  # Pots / push blocks
        *range(0xC0, 0xD0),  # Torches
        *range(0xF0, 0x100),  # Locked door / junk
    }
)

LAYER2_OVERLAY_TYPES: frozenset[int] = frozenset({0x0C, 0x1C})
LAYER_SWAP_STAIR_TYPES: frozenset[int] = frozenset({0x1E, 0x1F, 0x3E, 0x3F})
PIT_TILE_TYPE = 0x20
DEEP_WATER_TILE_TYPE = 0x08

# Sprites that intentionally mount on walls, hover over pits, or are non-floor objects
# (not flagged for sitting on solid wall/pit unless directly on a 0x1C BG2 cutout).
WALL_OR_AIR_SPRITE_IDS: frozenset[int] = frozenset(
    {
        0x15,  # Antifaery
        0x1B,  # Arrow / Wall Cannon
        0x2B,  # Wallmaster
        0x65,  # Wall Cannon / Medallion
        0x66,  # Wall Cannon (vertical)
        0x67,  # Wall Cannon (horizontal)
        0x68,  # Wall Cannon
        0x69,  # Wall Cannon
        0x79,  # Bee / Flying
        0x7B,  # Flying Tile
        0x7C,  # Floor Tile / Falling
        0x7D,  # Spike Trap
        0x7E,  # Firebar (clockwise)
        0x7F,  # Firebar (counter-clockwise)
        0x80,  # Firesnake
        0x87,  # Floor tile / Fireball
        0x88,  # Mothula / Flying
        0x91,  # Stalfos Knight / Ceiling
        0x94,  # Pirogusu / Water
        0x95,  # Laser Eye (left)
        0x96,  # Laser Eye (right)
        0x97,  # Laser Eye (top)
        0x98,  # Laser Eye (bottom)
        0xA3,  # Minecart / Track object
        0xA5,  # Hovering / Spark
        0xA6,  # Spark (clockwise)
        0xA7,  # Spark (counter-clockwise)
        0xC5,  # Medusa / Wall Shooter
        0xC6,  # Four-way Fireball Shooter
        0xD5,  # Ice Block / Push Block (Oracle)
    }
)

# Utility/non-enemy sprites that should not be counted as kill-tag targets even if
# their ROM HitBox byte lacks bit 6 ($40) because their prep routine sets it at runtime.
NON_KILL_TARGET_SPRITE_IDS: frozenset[int] = frozenset(
    {
        0xA3,  # Minecart
        0xD5,  # Ice Block / Push Block
        0xE4,  # Small Key
        0xE5,  # Big Key
    }
)

# Kill-enemy room tags (usdasm bank_01.asm #_01C27D-#_01C2FB)
# Maps tag_id -> (scope_region, tag_name)
KILL_ROOM_TAGS: dict[int, tuple[str, str]] = {
    0x01: ("NW", "Kill enemies (NW) -> Open door"),
    0x02: ("NE", "Kill enemies (NE) -> Open door"),
    0x03: ("SW", "Kill enemies (SW) -> Open door"),
    0x04: ("SE", "Kill enemies (SE) -> Open door"),
    0x05: ("W", "Kill enemies (W half) -> Open door"),
    0x06: ("E", "Kill enemies (E half) -> Open door"),
    0x07: ("N", "Kill enemies (N half) -> Open door"),
    0x08: ("S", "Kill enemies (S half) -> Open door"),
    0x09: ("QUADRANT", "Kill enemies (quadrant) -> Open door"),
    0x0A: ("ROOM", "Kill enemies (room) -> Open door"),
    0x26: ("ROOM", "Kill enemies (room) -> Move block"),
    0x29: ("NW", "Kill enemies (NW) -> Reveal chest"),
    0x2A: ("NE", "Kill enemies (NE) -> Reveal chest"),
    0x2B: ("SW", "Kill enemies (SW) -> Reveal chest"),
    0x2C: ("SE", "Kill enemies (SE) -> Reveal chest"),
    0x2D: ("W", "Kill enemies (W half) -> Reveal chest"),
    0x2E: ("E", "Kill enemies (E half) -> Reveal chest"),
    0x2F: ("N", "Kill enemies (N half) -> Reveal chest"),
    0x30: ("S", "Kill enemies (S half) -> Reveal chest"),
    0x31: ("QUADRANT", "Kill enemies (quadrant) -> Reveal chest"),
    0x32: ("ROOM", "Kill enemies (room) -> Reveal chest"),
    0x3F: ("ROOM", "Rekillable boss (room)"),
}

# Lower-layer door type IDs (vanilla ALTTP / z3ed door types where lower bit is set)
LOWER_DOOR_TYPE_IDS: frozenset[int] = frozenset(
    {
        0x02,  # Normal Door (Lower)
        0x04,  # Normal Door (Lower alt)
        0x06,
        0x42,  # Lower one-sided
        0x44,  # Double Shutter (Lower)
        0x46,  # Shutter (Lower)
        0x48,  # Shutter (Lower)
    }
)

# Beta room groups (D1, D5, D6, Act I caves)
BETA_ROOM_GROUPS: dict[str, list[int]] = {
    "D1_mushroom_grotto": [
        0x07, 0x09, 0x0A, 0x0B, 0x17, 0x19, 0x1A, 0x1B,
        0x2A, 0x2B, 0x32, 0x33, 0x3A, 0x3B, 0x43, 0x4A,
        0x4B, 0x53, 0x5A, 0x5B, 0x63, 0x6A,
    ],
    "D5_glacia_estate": [
        0x9E, 0x9F, 0xAC, 0xAD, 0xAE, 0xAF, 0xBB, 0xBC,
        0xBD, 0xBE, 0xBF, 0xCB, 0xCC, 0xCD, 0xCE, 0xCF,
        0xDB, 0xDC, 0xDD,
    ],
    "D6_goron_mines": [
        0x69, 0x77, 0x78, 0x79, 0x87, 0x88, 0x89, 0x97,
        0x98, 0x99, 0xA8, 0xA9, 0xB8, 0xB9, 0xC8, 0xD7,
        0xD8, 0xD9, 0xDA,
    ],
    "Act1_caves": [
        0xD0, 0xD1, 0xD2,  # abyss_lava_cave
        0xD3, 0xD4, 0xE4, 0xE5, 0xEE, 0xEF,  # frostpeak_cave
        0xE6, 0xE7,  # tail_cave_route
        0xE8,  # mountain_cave
        0xFD, 0xFE,  # village_cave
        0x10A,  # zeniea_cave
        0x113,  # crypt (Lens of Truth)
        0x117,  # spike_cave
        0x120,  # wolfos_cave
        0x14C,  # abyss moon pearl cave
    ],
}


def classify_tile(tile_type: int) -> str:
    """Classify a single COLMAPA/B tile attribute byte."""
    if tile_type in LAYER2_OVERLAY_TYPES:
        return "overlay"
    if tile_type == PIT_TILE_TYPE:
        return "pit"
    if tile_type == DEEP_WATER_TILE_TYPE:
        return "deep_water"
    if tile_type in WALKABLE_TILE_TYPES:
        return "floor"
    if tile_type in SOLID_OR_VOID_TILE_TYPES:
        return "wall"
    if 0x80 <= tile_type <= 0xAF:
        return "door"
    return "other"


def region_bounds_tile8(region: str) -> tuple[int, int, int, int]:
    """Return (x0, y0, x1, y1) exclusive bounds in 64x64 Tile8 coordinates."""
    r = region.upper()
    if r == "NW":
        return (0, 0, 32, 32)
    if r == "NE":
        return (32, 0, 64, 32)
    if r == "SW":
        return (0, 32, 32, 64)
    if r == "SE":
        return (32, 32, 64, 64)
    if r == "W":
        return (0, 0, 32, 64)
    if r == "E":
        return (32, 0, 64, 64)
    if r == "N":
        return (0, 0, 64, 32)
    if r == "S":
        return (0, 32, 64, 64)
    return (0, 0, 64, 64)


def tile8_in_region(tx: int, ty: int, region: str) -> bool:
    """Return True if Tile8 coordinate (tx, ty) falls inside the named region."""
    x0, y0, x1, y1 = region_bounds_tile8(region)
    return x0 <= tx < x1 and y0 <= ty < y1


# ---------------------------------------------------------------------------
# Reusable COLMAPA/B Reader API (exported for Wave 2 Lane T8 block_solver.py)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RoomCollisionMaps:
    """64x64 Tile8 collision maps for a single dungeon room.

    Attributes:
        room_id: Room index (0x000..0x14F).
        colmapa: 64x64 grid for upper layer / BG1 / $7F2000 (layer 0), indexed [y][x].
        colmapb: 64x64 grid for lower layer / BG2 / $7F3000 (layer 1), indexed [y][x].
        blockset: Room blockset ID.
        layout_id: Room layout ID.
        has_custom_collision: True if room has Oracle custom collision overrides.
        custom_collision_cells: Number of custom collision cells applied.
    """

    room_id: int
    colmapa: tuple[tuple[int, ...], ...]
    colmapb: tuple[tuple[int, ...], ...]
    blockset: int = 0
    layout_id: int = 0
    has_custom_collision: bool = False
    custom_collision_cells: int = 0

    def grid(self, layer: int) -> tuple[tuple[int, ...], ...]:
        """Return COLMAPA for layer 0 or COLMAPB for layer 1."""
        if layer == 0:
            return self.colmapa
        if layer == 1:
            return self.colmapb
        raise ValueError(f"Invalid layer {layer!r}; expected 0 (upper) or 1 (lower)")

    def tile_at(self, layer: int, tx: int, ty: int) -> int:
        """Return the tile attribute byte at Tile8 (tx, ty) on the given layer.

        Out-of-bounds coordinates return 0x01 (solid wall).
        """
        if not (0 <= tx < COLMAP_SIZE and 0 <= ty < COLMAP_SIZE):
            return 0x01
        return self.grid(layer)[ty][tx]

    def footprint_tiles(
        self, layer: int, tx: int, ty: int, width: int = 2, height: int = 2
    ) -> list[int]:
        """Return tile attribute bytes covering a (width x height) Tile8 footprint."""
        return [
            self.tile_at(layer, tx + dx, ty + dy)
            for dy in range(height)
            for dx in range(width)
        ]

    def is_walkable(self, layer: int, tx: int, ty: int) -> bool:
        """Return True if Tile8 (tx, ty) on `layer` is walkable floor."""
        return self.tile_at(layer, tx, ty) in WALKABLE_TILE_TYPES

    def is_solid_or_void(self, layer: int, tx: int, ty: int) -> bool:
        """Return True if Tile8 (tx, ty) on `layer` is wall, pit, or overlay cutout."""
        return self.tile_at(layer, tx, ty) in SOLID_OR_VOID_TILE_TYPES

    def is_layer2_overlay(self, tx: int, ty: int) -> bool:
        """Return True if COLMAPA at (tx, ty) is a Layer 2 overlay cutout ($1C/$0C)."""
        return self.tile_at(0, tx, ty) in LAYER2_OVERLAY_TYPES

    def count_in_region(
        self, layer: int, predicate, region: str = "ROOM"
    ) -> int:
        """Count tiles matching `predicate(tile_byte)` inside `region`."""
        x0, y0, x1, y1 = region_bounds_tile8(region)
        g = self.grid(layer)
        return sum(
            1
            for y in range(y0, y1)
            for x in range(x0, x1)
            if predicate(g[y][x])
        )

    def has_bg2_geometry(self, region: str = "ROOM") -> bool:
        """Return True if COLMAPB has non-zero tiles (drawn geometry) in `region`."""
        return self.count_in_region(1, lambda v: v != 0x00, region) > 0

    def has_overlay_cutout(self, region: str = "ROOM") -> bool:
        """Return True if COLMAPA has any Layer 2 overlay cutout ($1C/$0C) in `region`."""
        return self.count_in_region(0, lambda v: v in LAYER2_OVERLAY_TYPES, region) > 0

    def has_layer_swap_stairs(self, region: str = "ROOM") -> bool:
        """Return True if COLMAPA or COLMAPB contains separate-layer stairs ($1E/$1F/$3E/$3F)."""
        return (
            self.count_in_region(0, lambda v: v in LAYER_SWAP_STAIR_TYPES, region) > 0
            or self.count_in_region(1, lambda v: v in LAYER_SWAP_STAIR_TYPES, region) > 0
        )


def _extract_json_object(raw_output: str) -> dict:
    """Extract the first JSON object from z3ed stdout (skipping INFO log lines)."""
    start = raw_output.find("{")
    if start < 0:
        raise ValueError(f"No JSON object found in z3ed output: {raw_output[:200]!r}")
    return json.loads(raw_output[start:])


def _run_z3ed_json(
    args: Sequence[str],
    *,
    z3ed_path: Path | str = DEFAULT_Z3ED,
    timeout: int = 30,
) -> dict:
    """Run a z3ed subcommand and return its parsed JSON payload."""
    cmd = [str(z3ed_path), *args]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"z3ed command failed (rc={proc.returncode}): {' '.join(cmd)}\n"
            f"stderr={proc.stderr.strip()[:400]}\nstdout={proc.stdout.strip()[:400]}"
        )
    return _extract_json_object(proc.stdout)


def _parse_hex_int(value: int | str) -> int:
    if isinstance(value, int):
        return value
    return int(str(value).strip(), 0)


def _parse_row_grid(rows: Sequence[str]) -> tuple[tuple[int, ...], ...]:
    if len(rows) != COLMAP_SIZE:
        raise ValueError(f"Expected {COLMAP_SIZE} collision rows, got {len(rows)}")
    parsed: list[tuple[int, ...]] = []
    for idx, row in enumerate(rows):
        cells = tuple(int(tok, 16) for tok in row.split())
        if len(cells) != COLMAP_SIZE:
            raise ValueError(
                f"Expected {COLMAP_SIZE} cells in row {idx}, got {len(cells)}"
            )
        parsed.append(cells)
    return tuple(parsed)


def parse_tile_types_json(payload: dict) -> RoomCollisionMaps:
    """Parse JSON emitted by `z3ed dungeon-tile-types --layer both --format json`."""
    room_id = _parse_hex_int(payload["room_id"])
    layers = payload.get("layers", [])
    upper_grid: Optional[tuple[tuple[int, ...], ...]] = None
    lower_grid: Optional[tuple[tuple[int, ...], ...]] = None

    for layer_obj in layers:
        layer_name = str(layer_obj.get("layer", "")).lower()
        rows = layer_obj.get("rows")
        if not rows:
            continue
        if layer_name == "upper":
            upper_grid = _parse_row_grid(rows)
        elif layer_name == "lower":
            lower_grid = _parse_row_grid(rows)

    if upper_grid is None or lower_grid is None:
        raise ValueError(
            f"Missing upper or lower collision grid in tile-types JSON for room 0x{room_id:02X}"
        )

    return RoomCollisionMaps(
        room_id=room_id,
        colmapa=upper_grid,
        colmapb=lower_grid,
        blockset=int(payload.get("blockset", 0)),
        layout_id=int(payload.get("layout_id", 0)),
        has_custom_collision=bool(payload.get("has_custom_collision", False)),
        custom_collision_cells=int(payload.get("custom_collision_cells", 0)),
    )


def load_room_colmaps(
    rom_path: Path | str,
    room_id: int,
    *,
    z3ed_path: Path | str = DEFAULT_Z3ED,
    timeout: int = 30,
) -> RoomCollisionMaps:
    """Load 64x64 COLMAPA (upper) and COLMAPB (lower) for `room_id` via z3ed."""
    payload = _run_z3ed_json(
        [
            "dungeon-tile-types",
            "--rom",
            str(rom_path),
            "--room",
            f"{room_id:X}",
            "--layer",
            "both",
            "--format",
            "json",
        ],
        z3ed_path=z3ed_path,
        timeout=timeout,
    )
    return parse_tile_types_json(payload)


# ---------------------------------------------------------------------------
# Room, Sprite, and Door Data Structures
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SpriteEntry:
    index: int
    sprite_id: int
    name: str
    x: int  # Tile16 coordinate (0..31)
    y: int  # Tile16 coordinate (0..31)
    subtype: int
    layer: int  # 0 = upper/COLMAPA, 1 = lower/COLMAPB

    @property
    def tile8_x(self) -> int:
        return self.x * 2

    @property
    def tile8_y(self) -> int:
        return self.y * 2


@dataclass(frozen=True)
class DoorEntry:
    index: int
    direction: str
    type_name: str
    type_id: int
    tile_x: int
    tile_y: int

    @property
    def is_lower_layer(self) -> bool:
        return (
            self.type_id in LOWER_DOOR_TYPE_IDS
            or "lower" in self.type_name.lower()
        )


@dataclass(frozen=True)
class RoomData:
    room_id: int
    name: str
    tag1: int
    tag2: int
    bg2_mode: int
    collision_mode: int
    layout: int
    sprites: tuple[SpriteEntry, ...]
    doors: tuple[DoorEntry, ...]


def parse_sprite_list_json(payload: dict) -> list[SpriteEntry]:
    """Parse JSON from `z3ed dungeon-list-sprites --format json`."""
    container = payload.get("Dungeon Room Sprites", payload)
    raw_sprites = container.get("sprites", [])
    result: list[SpriteEntry] = []
    for idx, sp in enumerate(raw_sprites):
        result.append(
            SpriteEntry(
                index=int(sp.get("index", idx)),
                sprite_id=_parse_hex_int(sp["sprite_id"]),
                name=str(sp.get("name", f"0x{_parse_hex_int(sp['sprite_id']):02X}")),
                x=int(sp["x"]),
                y=int(sp["y"]),
                subtype=int(sp.get("subtype", 0)),
                layer=int(sp.get("layer", 0)),
            )
        )
    return result


def parse_room_export_json(payload: dict) -> RoomData:
    """Parse JSON from `z3ed dungeon-export-room --format json`."""
    props = payload.get("properties", {})
    sprites = tuple(parse_sprite_list_json(payload))
    doors: list[DoorEntry] = []
    for idx, d in enumerate(payload.get("doors", [])):
        doors.append(
            DoorEntry(
                index=int(d.get("index", idx)),
                direction=str(d.get("direction", "")),
                type_name=str(d.get("type", "")),
                type_id=_parse_hex_int(d.get("type_id", 0)),
                tile_x=int(d.get("tile_x", 0)),
                tile_y=int(d.get("tile_y", 0)),
            )
        )
    return RoomData(
        room_id=_parse_hex_int(payload["room_id"]),
        name=str(payload.get("room_name", payload.get("name", ""))).strip(),
        tag1=int(props.get("tag1", 0)),
        tag2=int(props.get("tag2", 0)),
        bg2_mode=int(props.get("bg2_mode", 0)),
        collision_mode=int(props.get("collision_mode", 0)),
        layout=int(props.get("layout", 0)),
        sprites=sprites,
        doors=tuple(doors),
    )


def load_room_data(
    rom_path: Path | str,
    room_id: int,
    *,
    z3ed_path: Path | str = DEFAULT_Z3ED,
    timeout: int = 30,
) -> RoomData:
    """Load room header, doors, and sprites for `room_id` via z3ed.

    Uses `dungeon-describe-room` (covers both vanilla 0x000-0x127 and expanded
    0x128-0x14F rooms without failing on pot-item table bounds).
    """
    payload = _run_z3ed_json(
        [
            "dungeon-describe-room",
            "--rom",
            str(rom_path),
            "--room",
            f"{room_id:X}",
            "--format",
            "json",
        ],
        z3ed_path=z3ed_path,
        timeout=timeout,
    )
    return parse_room_export_json(payload)


def read_sprite_hitbox_table(rom_path: Path | str) -> bytes:
    """Read the 256-byte SpriteData_HitBox table ($0DB44C / PC 0x6B44C) from ROM."""
    data = Path(rom_path).read_bytes()
    end = SPRITE_HITBOX_TABLE_PC + 256
    if len(data) < end:
        return b""
    return data[SPRITE_HITBOX_TABLE_PC:end]


def is_kill_target_sprite(
    sprite: SpriteEntry,
    hitbox_table: Optional[bytes] = None,
    *,
    vanilla: bool = False,
) -> bool:
    """Return True if `sprite` counts toward CheckIfScreenIsClear/CheckIfRoomIsClear."""
    non_kill = (
        vanilla_profile.VANILLA_NON_KILL_TARGET_SPRITE_IDS
        if vanilla
        else NON_KILL_TARGET_SPRITE_IDS
    )
    if sprite.sprite_id in non_kill:
        return False
    if hitbox_table and 0 <= sprite.sprite_id < len(hitbox_table):
        if hitbox_table[sprite.sprite_id] & SPRITE_HITBOX_IGNORE_KILL_BIT:
            return False
    return True


# ---------------------------------------------------------------------------
# Lint Findings and Rules
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LintFinding:
    rule: str  # "sprite_layer_mismatch" | "kill_tag_layer_mismatch"
    severity: str  # "error" | "warning"
    room_id: int
    message: str
    sprite_index: Optional[int] = None
    sprite_id: Optional[str] = None
    sprite_name: Optional[str] = None
    sprite_layer: Optional[int] = None
    sprite_pos: Optional[tuple[int, int]] = None
    tile8_pos: Optional[tuple[int, int]] = None
    own_layer_tiles: tuple[str, ...] = ()
    other_layer_tiles: tuple[str, ...] = ()
    tag_id: Optional[str] = None
    tag_region: Optional[str] = None
    link_reachable_layers: tuple[int, ...] = ()
    affected_sprite_indices: tuple[int, ...] = ()


@dataclass(frozen=True)
class RoomLintResult:
    room_id: int
    room_name: str
    sprite_count: int
    tags: tuple[int, int]
    findings: tuple[LintFinding, ...] = field(default_factory=tuple)

    @property
    def clean(self) -> bool:
        return len(self.findings) == 0


def _region_bg2_active(
    room: RoomData, colmaps: RoomCollisionMaps, region: str
) -> bool:
    """Return True if BG2 (COLMAPB / layer 1) is an active playable layer in `region`."""
    if colmaps.has_overlay_cutout(region):
        return True
    if colmaps.has_layer_swap_stairs(region):
        return True
    if any(
        d.is_lower_layer and tile8_in_region(d.tile_x, d.tile_y, region)
        for d in room.doors
    ):
        return True
    if colmaps.has_bg2_geometry(region):
        return True
    return False


def infer_link_reachable_layers(
    room: RoomData, colmaps: RoomCollisionMaps, region: str
) -> set[int]:
    """Infer which layer(s) {0, 1} Link can occupy in `region`.

    Layer 0 (COLMAPA) is reachable if COLMAPA has walkable floor in `region`.
    Layer 1 (COLMAPB) is reachable if BG2 is active in `region` AND COLMAPB has
    walkable floor in `region`.
    """
    layers: set[int] = set()
    upper_walk = colmaps.count_in_region(
        0, lambda v: v in WALKABLE_TILE_TYPES, region
    )
    lower_walk = colmaps.count_in_region(
        1, lambda v: v in WALKABLE_TILE_TYPES, region
    )
    bg2_active = _region_bg2_active(room, colmaps, region)

    if upper_walk > 0:
        layers.add(0)
    if bg2_active and lower_walk > 0:
        layers.add(1)

    # Fallback: if neither layer has walkable floor counted, assume layer 0
    if not layers:
        layers.add(0)
    return layers


def _sprite_region_half(sprite: SpriteEntry) -> str:
    """Return the N/S room half containing the sprite."""
    return "N" if sprite.tile8_y < 32 else "S"


def _check_sprite_layer_mismatch(
    room: RoomData, colmaps: RoomCollisionMaps, *, vanilla: bool = False
) -> list[LintFinding]:
    """Rule 1: Flag sprites whose spawn footprint is wall/void/overlay on their own
    layer while the opposite layer is walkable floor."""
    findings: list[LintFinding] = []
    wall_or_air = (
        WALL_OR_AIR_SPRITE_IDS - vanilla_profile.VANILLA_ORACLE_ONLY_LAYER_EXEMPT_IDS
        if vanilla
        else WALL_OR_AIR_SPRITE_IDS
    )

    for sp in room.sprites:
        tx, ty = sp.tile8_x, sp.tile8_y
        own_layer = sp.layer
        other_layer = 1 - own_layer

        own_tiles = colmaps.footprint_tiles(own_layer, tx, ty, 2, 2)
        other_tiles = colmaps.footprint_tiles(other_layer, tx, ty, 2, 2)

        own_all_blocked = all(t in SOLID_OR_VOID_TILE_TYPES for t in own_tiles)
        other_all_floor = all(t in WALKABLE_TILE_TYPES for t in other_tiles)
        own_has_overlay = any(t in LAYER2_OVERLAY_TYPES for t in own_tiles)
        half = _sprite_region_half(sp)

        if own_layer == 1 and not _region_bg2_active(room, colmaps, half) and other_all_floor:
            reason = (
                f"sprite {sp.index} (0x{sp.sprite_id:02X} {sp.name}) at "
                f"({sp.x},{sp.y}) [tile8 ({tx},{ty})] is on layer 1 in a single-layer "
                f"room half ({half}) with no active BG2 while COLMAPA is floor "
                f"({','.join(f'0x{t:02X}' for t in other_tiles)})"
            )
            findings.append(
                LintFinding(
                    rule="sprite_layer_mismatch",
                    severity="error",
                    room_id=room.room_id,
                    message=reason,
                    sprite_index=sp.index,
                    sprite_id=f"0x{sp.sprite_id:02X}",
                    sprite_name=sp.name,
                    sprite_layer=own_layer,
                    sprite_pos=(sp.x, sp.y),
                    tile8_pos=(tx, ty),
                    own_layer_tiles=tuple(f"0x{t:02X}" for t in own_tiles),
                    other_layer_tiles=tuple(f"0x{t:02X}" for t in other_tiles),
                )
            )
            continue

        if not (own_all_blocked and other_all_floor):
            continue

        if own_layer == 0:
            # Layer 0 sprite on wall/void/overlay while COLMAPB is floor.
            # Guard against single-layer rooms where COLMAPB is blank 0x00 everywhere:
            # require either an explicit 0x1C/0x0C overlay cutout at the sprite, OR
            # active BG2 in this room half (and not a wall/air-mounted sprite).
            if own_has_overlay:
                reason = (
                    f"sprite {sp.index} (0x{sp.sprite_id:02X} {sp.name}) at "
                    f"({sp.x},{sp.y}) [tile8 ({tx},{ty})] is on layer 0 over BG2 "
                    f"overlay cutout ({','.join(f'0x{t:02X}' for t in own_tiles)}) "
                    f"while COLMAPB is floor ({','.join(f'0x{t:02X}' for t in other_tiles)})"
                )
                findings.append(
                    LintFinding(
                        rule="sprite_layer_mismatch",
                        severity="error",
                        room_id=room.room_id,
                        message=reason,
                        sprite_index=sp.index,
                        sprite_id=f"0x{sp.sprite_id:02X}",
                        sprite_name=sp.name,
                        sprite_layer=own_layer,
                        sprite_pos=(sp.x, sp.y),
                        tile8_pos=(tx, ty),
                        own_layer_tiles=tuple(f"0x{t:02X}" for t in own_tiles),
                        other_layer_tiles=tuple(f"0x{t:02X}" for t in other_tiles),
                    )
                )
            elif (
                sp.sprite_id not in wall_or_air
                and _region_bg2_active(room, colmaps, half)
                and colmaps.has_overlay_cutout(half)
            ):
                reason = (
                    f"sprite {sp.index} (0x{sp.sprite_id:02X} {sp.name}) at "
                    f"({sp.x},{sp.y}) [tile8 ({tx},{ty})] is on layer 0 inside "
                    f"wall/void ({','.join(f'0x{t:02X}' for t in own_tiles)}) "
                    f"while active COLMAPB is floor ({','.join(f'0x{t:02X}' for t in other_tiles)})"
                )
                findings.append(
                    LintFinding(
                        rule="sprite_layer_mismatch",
                        severity="warning",
                        room_id=room.room_id,
                        message=reason,
                        sprite_index=sp.index,
                        sprite_id=f"0x{sp.sprite_id:02X}",
                        sprite_name=sp.name,
                        sprite_layer=own_layer,
                        sprite_pos=(sp.x, sp.y),
                        tile8_pos=(tx, ty),
                        own_layer_tiles=tuple(f"0x{t:02X}" for t in own_tiles),
                        other_layer_tiles=tuple(f"0x{t:02X}" for t in other_tiles),
                    )
                )
        else:
            # Layer 1 sprite on COLMAPB wall/void while COLMAPA is walkable floor.
            if sp.sprite_id in wall_or_air and not own_has_overlay:
                continue
            reason = (
                f"sprite {sp.index} (0x{sp.sprite_id:02X} {sp.name}) at "
                f"({sp.x},{sp.y}) [tile8 ({tx},{ty})] is on layer 1 inside "
                f"COLMAPB wall/void ({','.join(f'0x{t:02X}' for t in own_tiles)}) "
                f"while COLMAPA is floor ({','.join(f'0x{t:02X}' for t in other_tiles)})"
            )
            findings.append(
                LintFinding(
                    rule="sprite_layer_mismatch",
                    severity="error",
                    room_id=room.room_id,
                    message=reason,
                    sprite_index=sp.index,
                    sprite_id=f"0x{sp.sprite_id:02X}",
                    sprite_name=sp.name,
                    sprite_layer=own_layer,
                    sprite_pos=(sp.x, sp.y),
                    tile8_pos=(tx, ty),
                    own_layer_tiles=tuple(f"0x{t:02X}" for t in own_tiles),
                    other_layer_tiles=tuple(f"0x{t:02X}" for t in other_tiles),
                )
            )

    return findings


def _check_kill_tag_layer_mismatch(
    room: RoomData,
    colmaps: RoomCollisionMaps,
    hitbox_table: Optional[bytes] = None,
    *,
    vanilla: bool = False,
) -> list[LintFinding]:
    """Rule 2: Flag kill tags ($01-$0A, $26, $29-$32, $3F) whose kill-target enemies
    are on a layer Link cannot share in that region."""
    findings: list[LintFinding] = []
    seen_tags: set[int] = set()

    for tag_id in (room.tag1, room.tag2):
        if tag_id not in KILL_ROOM_TAGS or tag_id in seen_tags:
            continue
        seen_tags.add(tag_id)
        scope, tag_name = KILL_ROOM_TAGS[tag_id]

        regions = ["NW", "NE", "SW", "SE"] if scope == "QUADRANT" else [scope]
        for region in regions:
            region_enemies = [
                sp
                for sp in room.sprites
                if tile8_in_region(sp.tile8_x, sp.tile8_y, region)
                and is_kill_target_sprite(sp, hitbox_table, vanilla=vanilla)
            ]
            if not region_enemies:
                continue

            link_layers = infer_link_reachable_layers(room, colmaps, region)
            unreachable_enemies = [
                sp for sp in region_enemies if sp.layer not in link_layers
            ]
            if not unreachable_enemies:
                continue

            all_unreachable = len(unreachable_enemies) == len(region_enemies)
            severity = "error" if all_unreachable else "warning"
            indices = tuple(sp.index for sp in unreachable_enemies)
            enemy_layers = sorted({sp.layer for sp in unreachable_enemies})
            link_layers_sorted = tuple(sorted(link_layers))

            quantifier = "all" if all_unreachable else f"{len(unreachable_enemies)}/{len(region_enemies)}"
            reason = (
                f"tag 0x{tag_id:02X} ({tag_name}) in region {region}: {quantifier} "
                f"kill-target enemies (indices {list(indices)}, layer(s) {enemy_layers}) "
                f"cannot be damaged by Link (reachable layer(s) {list(link_layers_sorted)})"
            )
            findings.append(
                LintFinding(
                    rule="kill_tag_layer_mismatch",
                    severity=severity,
                    room_id=room.room_id,
                    message=reason,
                    tag_id=f"0x{tag_id:02X}",
                    tag_region=region,
                    link_reachable_layers=link_layers_sorted,
                    affected_sprite_indices=indices,
                )
            )

    return findings


def lint_room(
    room: RoomData,
    colmaps: RoomCollisionMaps,
    *,
    hitbox_table: Optional[bytes] = None,
    vanilla: bool = False,
) -> RoomLintResult:
    """Run all sprite-layer and kill-tag lint checks on one room."""
    findings: list[LintFinding] = []
    findings.extend(_check_sprite_layer_mismatch(room, colmaps, vanilla=vanilla))
    findings.extend(_check_kill_tag_layer_mismatch(room, colmaps, hitbox_table, vanilla=vanilla))
    return RoomLintResult(
        room_id=room.room_id,
        room_name=room.name,
        sprite_count=len(room.sprites),
        tags=(room.tag1, room.tag2),
        findings=tuple(findings),
    )


def lint_rom_rooms(
    rom_path: Path | str,
    room_ids: Iterable[int],
    *,
    z3ed_path: Path | str = DEFAULT_Z3ED,
    timeout: int = 30,
    vanilla: bool = False,
) -> list[RoomLintResult]:
    """Lint a sequence of rooms against a ROM copy using z3ed."""
    hitbox_table = read_sprite_hitbox_table(rom_path)
    results: list[RoomLintResult] = []
    for rid in room_ids:
        room = load_room_data(rom_path, rid, z3ed_path=z3ed_path, timeout=timeout)
        colmaps = load_room_colmaps(rom_path, rid, z3ed_path=z3ed_path, timeout=timeout)
        results.append(lint_room(room, colmaps, hitbox_table=hitbox_table, vanilla=vanilla))
    return results


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _parse_room_spec(spec: str) -> list[int]:
    rooms: list[int] = []
    for part in spec.split(","):
        tok = part.strip()
        if not tok:
            continue
        if tok.lower().startswith("0x"):
            rooms.append(int(tok, 16))
        else:
            rooms.append(int(tok, 16))
    return rooms


def _format_text(results: Sequence[RoomLintResult], only_issues: bool) -> str:
    lines: list[str] = []
    total_findings = 0
    rooms_with_issues = 0
    for res in results:
        if res.findings:
            rooms_with_issues += 1
            total_findings += len(res.findings)
        elif only_issues:
            continue
        status = "CLEAN" if res.clean else f"{len(res.findings)} FINDING(S)"
        lines.append(
            f"Room 0x{res.room_id:02X} ({res.room_name or 'unnamed'}) "
            f"[sprites={res.sprite_count}, tags=0x{res.tags[0]:02X}/0x{res.tags[1]:02X}]: {status}"
        )
        for f in res.findings:
            lines.append(f"  [{f.severity.upper()}] {f.rule}: {f.message}")
    lines.append(
        f"Summary: {len(results)} room(s) checked, {rooms_with_issues} with issues, "
        f"{total_findings} total finding(s)."
    )
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Lint dungeon rooms for sprite-layer and kill-tag layer mismatches."
    )
    parser.add_argument("--rom", required=True, help="Path to a ROM COPY (never live/backup).")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--room", help="Single room hex ID (e.g. CD or 0xCD).")
    group.add_argument("--rooms", help="Comma-separated room hex IDs (e.g. CD,DD,CE).")
    group.add_argument(
        "--beta",
        action="store_true",
        help="Check all beta rooms (D1, D5, D6, Act I caves), or all vanilla dungeons with --vanilla.",
    )
    parser.add_argument(
        "--group",
        help="Optional single group when using --beta (beta group or vanilla dungeon ID with --vanilla).",
    )
    parser.add_argument(
        "--vanilla",
        action="store_true",
        help="Vanilla ALTTP profile (disable Oracle $A3/$D5 exemptions; --beta/--group use vanilla dungeons).",
    )
    parser.add_argument(
        "--z3ed",
        default=str(DEFAULT_Z3ED),
        help=f"Path to z3ed binary (default: {DEFAULT_Z3ED}).",
    )
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Output format (default: text).",
    )
    parser.add_argument(
        "--only-issues",
        action="store_true",
        help="Only print rooms that have findings.",
    )
    parser.add_argument(
        "--no-fail",
        action="store_true",
        help="Exit 0 even when findings are present.",
    )
    args = parser.parse_args(argv)

    group_map = vanilla_profile.VANILLA_ROOM_GROUPS if args.vanilla else BETA_ROOM_GROUPS
    if args.room:
        room_ids = _parse_room_spec(args.room)
    elif args.rooms:
        room_ids = _parse_room_spec(args.rooms)
    else:
        if args.group:
            key = args.group.upper() if args.vanilla else args.group
            if key not in group_map:
                parser.error(f"Unknown group {args.group!r}; choices: {sorted(group_map.keys())}")
            room_ids = list(group_map[key])
        else:
            seen: set[int] = set()
            room_ids = []
            for grp_rooms in group_map.values():
                for rid in grp_rooms:
                    if rid not in seen:
                        seen.add(rid)
                        room_ids.append(rid)

    results = lint_rom_rooms(args.rom, room_ids, z3ed_path=args.z3ed, vanilla=args.vanilla)

    if args.format == "json":
        payload = {
            "profile": "vanilla" if args.vanilla else "oracle",
            "rom": str(args.rom),
            "rooms_checked": len(results),
            "rooms_with_issues": sum(1 for r in results if not r.clean),
            "total_findings": sum(len(r.findings) for r in results),
            "rooms": [
                {
                    "room_id": f"0x{r.room_id:02X}",
                    "room_name": r.room_name,
                    "sprite_count": r.sprite_count,
                    "tags": [f"0x{r.tags[0]:02X}", f"0x{r.tags[1]:02X}"],
                    "clean": r.clean,
                    "findings": [asdict(f) for f in r.findings],
                }
                for r in results
                if (not args.only_issues or not r.clean)
            ],
        }
        print(json.dumps(payload, indent=2))
    else:
        print(_format_text(results, only_issues=args.only_issues))

    has_findings = any(not r.clean for r in results)
    return 0 if (args.no_fail or not has_findings) else 1


if __name__ == "__main__":
    sys.exit(main())
