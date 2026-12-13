#!/usr/bin/env python3
"""Read-only nearest vanilla ALTTP donor lookup for Overworld screens and Dungeon rooms.

Builds a deterministic, cached feature index over a vanilla ALTTP ROM (overworld
screens $00-$9F via pure-ROM Map32/Tile16/OverworldTileTypes decoding, and
dungeon rooms $000-$127 via read-only `z3ed dungeon-describe-room` +
`dungeon-tile-types`) and ranks the closest vanilla donors for any Oracle of
Secrets overworld screen (`--ow`) or dungeon room (`--room`).

Feature vectors capture three complementary structural dimensions:
  1. Collision-class spatial grid (8x8 macro-cells over the 64x64 Tile8 map)
  2. Tile-type histogram (raw tile-type frequencies + semantic class mix)
  3. Exits descriptor (cardinal border openings / doors, cave entrances/exits,
     area footprint or staircases / holewarp / BG2)

For visual review, `query` emits exact `oracle-render` (Oracle target) and
channel `z3ed` (vanilla donors) commands and can compose a <=4-panel >=2x
side-by-side comparison PNG with ALTTP ROM-font captions (`rom_font_draw.py`).

Read-only tool: never mutates any ROM, project bundle, or repository file.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import math
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
from typing import Any, Callable, Iterable, Sequence

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Tools", "Scripts/Rooms"):
    _dir = ROOT / _rel
    if _dir.is_dir() and str(_dir) not in sys.path:
        sys.path.insert(0, str(_dir))

import alttp_room_corpus as arc  # noqa: E402
import check_overworld_seams as cos  # noqa: E402
import oracle_render  # noqa: E402
import rom_font_draw  # noqa: E402
import scene_intent_common as sic  # noqa: E402


SCHEMA_VERSION = 1
GRID_DIM = 8
TILE8_DIM = 64
DEFAULT_TOP_K = 3
DEFAULT_WEIGHTS: tuple[float, float, float] = (0.45, 0.30, 0.25)
DEFAULT_OW_COUNT = 0xA0  # Vanilla ALTTP: $00-$3F LW, $40-$7F DW, $80-$9F Special
DEFAULT_ROOM_COUNT = arc.TOTAL_VANILLA_ROOMS  # 296 ($000-$127)
CARDINAL_DIRS: tuple[str, ...] = ("N", "S", "E", "W")
DIR_LONG_TO_SHORT: dict[str, str] = {
    "North": "N",
    "South": "S",
    "East": "E",
    "West": "W",
    "N": "N",
    "S": "S",
    "E": "E",
    "W": "W",
}
AREA_SIZE_NAMES: dict[int, str] = {
    0: "small",
    1: "large",
    2: "wide",
    3: "tall",
}
AREA_FOOTPRINTS: dict[int, tuple[int, int]] = {
    0: (1, 1),
    1: (2, 2),
    2: (2, 1),
    3: (1, 2),
}

# Canonical disjoint collision classes (order defines spatial grid vector slots).
OW_CLASSES: tuple[str, ...] = (
    "walkable",
    "solid",
    "shallow_water",
    "deep_water",
    "ledge",
    "interactive",
    "pit",
)
DUNGEON_CLASSES: tuple[str, ...] = (
    "walkable",
    "solid",
    "pit",
    "water",
    "hazard",
    "interactive",
    "door",
    "stairs",
)
CLASS_GLYPHS: dict[str, str] = {
    "walkable": ".",
    "solid": "#",
    "shallow_water": "~",
    "deep_water": "W",
    "water": "~",
    "ledge": "L",
    "interactive": "I",
    "pit": "O",
    "hazard": "!",
    "door": "D",
    "stairs": "S",
}

# Underworld collision tile-type sets grounded in usdasm $07:D7D8,
# Scripts/Agents/scene_director/pathfind.py, and Scripts/Rooms/dungeon_route_audit.py.
_DUNGEON_DOOR_TT = frozenset({*range(0x80, 0xB0), *range(0xF0, 0x100)})
_DUNGEON_STAIRS_TT = frozenset({
    0x1D, 0x1E, 0x1F, 0x22, *range(0x30, 0x38), 0x3D, 0x3E, 0x3F, 0x4B,
})
_DUNGEON_PIT_TT = frozenset({0x20})
_DUNGEON_WATER_TT = frozenset({0x08, 0x09, 0x40, 0x48, 0x4A})
_DUNGEON_HAZARD_TT = frozenset({
    0x0C, 0x0D, 0x0E, 0x0F, 0x44, 0x60, 0x61, 0x62, 0x63, 0x68, 0x69, 0x6A, 0x6B,
})
_DUNGEON_INTERACTIVE_TT = frozenset({
    *range(0x28, 0x30),  # one-way ledges
    *range(0x50, 0x58),  # liftables / pots / pegs
    0x64, 0x65,          # Minish portal tiles / special pads
    0x67,                # crystal peg
    *range(0x70, 0x80),  # liftable / switch / push interactions
    *range(0xB0, 0xBF),  # minecart / special track attributes
    *range(0xD0, 0xE0),  # Somaria track attributes
})
_DUNGEON_WALKABLE_TT = frozenset({
    0x00, 0x05, 0x06, 0x07, 0x10, 0x14, 0x15, 0x16, 0x17, 0x1C,
    0x21, 0x23, 0x24, 0x25,
    *range(0x38, 0x3D),
    0x41, 0x42, 0x45, 0x47, 0x49, 0x4C, 0x4D, 0x4E, 0x4F,
    0x5E, 0x5F, 0x66, 0xBF,
    *range(0xE0, 0xF0),
})

_INTERROOM_STAIR_OBJS = frozenset({0x12D, 0x12E, 0x12F, 0x130, 0x138, 0x139, 0x13A, 0x13B})
_INTRAROOM_STAIR_OBJS = frozenset({0x131, 0x132, 0xF9C, 0xF9D})

# Canonical vanilla ALTTP overworld parent-area labels ($00-$9F).
VANILLA_OW_PARENT_NAMES: dict[int, str] = {
    # Light World ($00-$3F)
    0x00: "Lost Woods",
    0x02: "Lumberjack House",
    0x03: "West Death Mountain",
    0x05: "East Death Mountain",
    0x07: "Death Mountain Turtle Rock",
    0x0A: "Death Mountain Foot",
    0x0F: "Waterfall of Wishing",
    0x10: "Lost Woods Path",
    0x11: "Kakariko Fortune Teller",
    0x12: "Pond of Wishing",
    0x13: "Sanctuary",
    0x14: "Graveyard",
    0x15: "River Bend",
    0x16: "Witch's Hut",
    0x17: "East of Witch's Hut",
    0x18: "Kakariko Village",
    0x1A: "North of Haunted Grove",
    0x1B: "Hyrule Castle",
    0x1D: "Wooden Bridge",
    0x1E: "Eastern Palace",
    0x22: "Smith's House",
    0x25: "Octorok Field",
    0x28: "Kakariko Maze Race",
    0x29: "Kakariko Library",
    0x2A: "Haunted Grove",
    0x2B: "Central Field",
    0x2C: "Link's House",
    0x2D: "Eastern Bridge",
    0x2E: "South of Eastern Palace",
    0x2F: "Eastern Portal",
    0x30: "Desert of Mystery",
    0x32: "South of Haunted Grove",
    0x33: "Desert Swamp",
    0x34: "Great Swamp",
    0x35: "Lake Hylia",
    0x37: "Ice Rod Cave",
    0x3A: "Desert Pass",
    0x3B: "Dam",
    0x3C: "South of Great Swamp",
    0x3F: "Lake Hylia Southeast",
    # Dark World ($40-$7F)
    0x40: "Skull Woods",
    0x42: "Dark Lumberjack",
    0x43: "West Dark Death Mountain",
    0x45: "East Dark Death Mountain",
    0x47: "Turtle Rock",
    0x4A: "Bumper Cave",
    0x4F: "Catfish Lake",
    0x50: "Skull Woods South",
    0x51: "Outcast Fortune Teller",
    0x52: "Dark Pond",
    0x53: "Dark Chapel",
    0x54: "Dark Graveyard",
    0x55: "Qirn Jump",
    0x56: "Dark Potion Shop",
    0x57: "Dark East River",
    0x58: "Village of Outcasts",
    0x5A: "Shield Shop",
    0x5B: "Pyramid of Power",
    0x5D: "Broken Bridge",
    0x5E: "Palace of Darkness",
    0x62: "Hammer Pegs",
    0x65: "Dark Octorok Field",
    0x68: "Digging Game",
    0x69: "Frog Smith",
    0x6A: "Stumpy Grove",
    0x6B: "Archery Game",
    0x6C: "Bomb Shop",
    0x6D: "Hammer Bridge",
    0x6E: "Dark Palace South",
    0x6F: "Dark Eastern Portal",
    0x70: "Misery Mire",
    0x72: "Dark Swamp West",
    0x73: "Swamp of Evil West",
    0x74: "Swamp of Evil",
    0x75: "Ice Lake",
    0x77: "Dark Ice Rod Cave",
    0x7A: "Mire East",
    0x7B: "Swamp Palace",
    0x7C: "Dark South Swamp",
    0x7F: "Ice Lake Southeast",
    # Special Areas ($80-$9F)
    0x80: "Master Sword Glade",
    0x81: "Zora's Waterfall",
    0x88: "Triforce Glade",
    0x93: "Master Sword Underpass",
    0x94: "Master Sword Fog",
    0x95: "Zora Bridge Underpass",
    0x96: "Hobo Bridge Underpass",
}


# ---------------------------------------------------------------------------
# Path & Cache Helpers
# ---------------------------------------------------------------------------

def default_cache_dir() -> Path:
    """Return the default out-of-repo cache directory for vanilla donor indices."""
    xdg = os.environ.get("XDG_CACHE_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".cache"
    return base / "oracle-of-secrets" / "nearest_donor"


def default_index_path(vanilla_rom_sha256: str, cache_dir: Path | None = None) -> Path:
    root = cache_dir or default_cache_dir()
    return root / f"vanilla_{vanilla_rom_sha256[:12]}.json"


def resolve_vanilla_rom(explicit: Path | None = None) -> Path:
    """Locate a read-only vanilla ALTTP ROM without mutating it."""
    if explicit is not None:
        p = Path(explicit).expanduser().resolve()
        if not p.is_file():
            raise FileNotFoundError(f"Vanilla ROM not found: {p}")
        return p
    env_rom = os.environ.get("OOS_VANILLA_ROM")
    candidates: list[Path] = []
    if env_rom:
        candidates.append(Path(env_rom).expanduser())
    candidates.extend([
        sic.DEFAULT_VANILLA_ROM,
        ROOT / "Roms" / "zelda3.sfc",
        ROOT / "Roms" / "vanilla.sfc",
        Path.home() / "src/hobby/yaze/roms/zelda3.sfc",
    ])
    for cand in candidates:
        if cand.is_file():
            return cand.resolve()
    searched = ", ".join(str(c) for c in candidates)
    raise FileNotFoundError(
        f"Vanilla ALTTP ROM not found. Pass --vanilla-rom <path> or set OOS_VANILLA_ROM. Searched: {searched}"
    )


def resolve_oracle_rom(explicit: Path | None = None) -> Path:
    """Locate the Oracle of Secrets ROM to query against."""
    if explicit is not None:
        p = Path(explicit).expanduser().resolve()
        if not p.is_file():
            raise FileNotFoundError(f"Oracle ROM not found: {p}")
        return p
    candidates = [
        oracle_render.BUNDLE / "rom",
        sic.DEFAULT_PROJ_ROM,
        ROOT / "Roms" / "oos168x.sfc",
        ROOT / "Roms" / "oos168.sfc",
    ]
    for cand in candidates:
        if cand.is_file():
            return cand.resolve()
    searched = ", ".join(str(c) for c in candidates)
    raise FileNotFoundError(f"Oracle ROM not found. Pass --rom <path>. Searched: {searched}")


def resolve_z3ed_binary(explicit: Path | None = None) -> Path:
    """Resolve the channel `z3ed` binary via oracle_render -> scene_intent_common."""
    if explicit is not None:
        return oracle_render.resolve_tool(explicit)
    try:
        return oracle_render.resolve_tool(None)
    except (FileNotFoundError, ValueError):
        found = sic.find_z3ed_bin(None)
        if found is None:
            raise FileNotFoundError(
                "z3ed binary not found. Pass --z3ed <path> or set OOS_Z3ED_BIN."
            )
        return found


def load_oracle_labels(root: Path = ROOT) -> tuple[dict[int, str], dict[int, str]]:
    """Load optional Oracle overworld & room display labels from resource JSON."""
    ow_labels: dict[int, str] = {}
    room_labels: dict[int, str] = {}
    path = root / "Docs" / "Dev" / "Planning" / "oracle_resource_labels.json"
    if not path.is_file():
        return ow_labels, room_labels
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ow_labels, room_labels
    for k, v in (data.get("overworld_map") or {}).items():
        try:
            ow_labels[sic.parse_hex_int(k)] = str(v)
        except ValueError:
            pass
    for k, v in (data.get("room") or {}).items():
        try:
            room_labels[sic.parse_hex_int(k)] = str(v)
        except ValueError:
            pass
    return ow_labels, room_labels


def parse_id_spec(spec: str, *, min_id: int = 0, max_id: int = 0x1FF) -> list[int]:
    """Parse comma-separated hex/dec IDs and inclusive ranges (e.g. '0x00-0x3F,0x80')."""
    ids: set[int] = set()
    for part in spec.split(","):
        tok = part.strip()
        if not tok:
            continue
        if "-" in tok and not tok.startswith("-"):
            lo_s, hi_s = tok.split("-", 1)
            lo = sic.parse_hex_int(lo_s.strip())
            hi = sic.parse_hex_int(hi_s.strip())
            if lo > hi:
                raise ValueError(f"Inverted ID range: {tok!r}")
            for val in range(lo, hi + 1):
                if not (min_id <= val <= max_id):
                    raise ValueError(f"ID 0x{val:X} outside [{min_id:#x}, {max_id:#x}]")
                ids.add(val)
        else:
            val = sic.parse_hex_int(tok)
            if not (min_id <= val <= max_id):
                raise ValueError(f"ID 0x{val:X} outside [{min_id:#x}, {max_id:#x}]")
            ids.add(val)
    if not ids:
        raise ValueError(f"Empty ID specification: {spec!r}")
    return sorted(ids)


def parse_weights(spec: str) -> tuple[float, float, float]:
    """Parse 'grid,hist,exits' non-negative weights and normalize them to sum to 1.0."""
    parts = [p.strip() for p in spec.split(",")]
    if len(parts) != 3:
        raise ValueError(f"--weights must have 3 comma-separated numbers (grid,hist,exits), got {spec!r}")
    vals = [float(p) for p in parts]
    if any(not math.isfinite(v) or v < 0.0 for v in vals):
        raise ValueError(f"--weights values must be finite and >= 0, got {spec!r}")
    total = sum(vals)
    if total <= 0.0:
        raise ValueError("--weights sum must be > 0")
    return (vals[0] / total, vals[1] / total, vals[2] / total)


# ---------------------------------------------------------------------------
# Collision Classification & Feature Extraction (Pure, Deterministic)
# ---------------------------------------------------------------------------

def classify_ow_tiletype(tt: int) -> str:
    """Classify one OverworldTileTypes byte into a canonical disjoint OW class."""
    b = tt & 0xFF
    if b in cos.DEEP_WATER_TT:
        return "deep_water"
    if b in cos.SHALLOW_WATER_TT:
        return "shallow_water"
    if b in cos.PIT_TT:
        return "pit"
    if b in cos.WALKABLE_TT:
        return "walkable"
    if b in cos.LEDGE_TT:
        return "ledge"
    if b in cos.INTERACTIVE_TT:
        return "interactive"
    return "solid"


def classify_dungeon_tiletype(attr: int) -> str:
    """Classify one underworld collision byte into a canonical disjoint dungeon class."""
    b = attr & 0xFF
    if b in _DUNGEON_DOOR_TT:
        return "door"
    if b in _DUNGEON_STAIRS_TT:
        return "stairs"
    if b in _DUNGEON_PIT_TT:
        return "pit"
    if b in _DUNGEON_WATER_TT:
        return "water"
    if b in _DUNGEON_HAZARD_TT:
        return "hazard"
    if b in _DUNGEON_INTERACTIVE_TT:
        return "interactive"
    if b in _DUNGEON_WALKABLE_TT:
        return "walkable"
    return "solid"


def ow_world_name(map_id: int) -> str:
    if map_id < 0x40:
        return "light_world"
    if map_id < 0x80:
        return "dark_world"
    return "special"


def quadrant_label(map_id: int, parent_id: int, area_size: int) -> str:
    if area_size == 0:
        return "single"
    dx = (map_id % 8) - (parent_id % 8)
    dy = (map_id // 8) - (parent_id // 8)
    if area_size == 1:
        return {(0, 0): "NW", (1, 0): "NE", (0, 1): "SW", (1, 1): "SE"}.get((dx, dy), "NW")
    if area_size == 2:
        return "W" if dx == 0 else "E"
    if area_size == 3:
        return "N" if dy == 0 else "S"
    return "single"


def vanilla_ow_name(map_id: int, parent_id: int, area_size: int = 0) -> str:
    base = VANILLA_OW_PARENT_NAMES.get(parent_id) or VANILLA_OW_PARENT_NAMES.get(map_id)
    if not base:
        return f"Vanilla OW 0x{map_id:02X}"
    quad = quadrant_label(map_id, parent_id, area_size)
    if quad == "single":
        return base
    return f"{base} ({quad})"


def build_spatial_grid_and_histograms(
    tile_grid_64: Sequence[Sequence[int]],
    classes: tuple[str, ...],
    classifier: Callable[[int], str],
    grid_dim: int = GRID_DIM,
) -> dict[str, Any]:
    """Compute an 8x8 collision-class grid, raw tile-type histogram, and class histogram."""
    if len(tile_grid_64) != TILE8_DIM or any(len(row) != TILE8_DIM for row in tile_grid_64):
        raise ValueError(f"Expected a {TILE8_DIM}x{TILE8_DIM} tile-type grid")
    if TILE8_DIM % grid_dim != 0:
        raise ValueError(f"grid_dim {grid_dim} must evenly divide {TILE8_DIM}")

    block = TILE8_DIM // grid_dim
    block_cells = float(block * block)
    total_cells = float(TILE8_DIM * TILE8_DIM)
    cls_idx = {c: i for i, c in enumerate(classes)}
    n_cls = len(classes)

    raw_counts: Counter[int] = Counter()
    cls_counts: list[int] = [0] * n_cls
    grid_vec: list[list[float]] = []
    preview_rows: list[str] = []

    for gy in range(grid_dim):
        y0 = gy * block
        row_chars: list[str] = []
        for gx in range(grid_dim):
            x0 = gx * block
            cell_counts = [0] * n_cls
            for dy in range(block):
                row = tile_grid_64[y0 + dy]
                for dx in range(block):
                    tt = int(row[x0 + dx]) & 0xFF
                    raw_counts[tt] += 1
                    ci = cls_idx[classifier(tt)]
                    cell_counts[ci] += 1
                    cls_counts[ci] += 1
            grid_vec.append([round(cnt / block_cells, 6) for cnt in cell_counts])
            dom_idx = max(range(n_cls), key=lambda i: (cell_counts[i], -i))
            row_chars.append(CLASS_GLYPHS.get(classes[dom_idx], "?"))
        preview_rows.append("".join(row_chars))

    tile_hist = {
        f"0x{tt:02X}": round(cnt / total_cells, 6)
        for tt, cnt in sorted(raw_counts.items())
        if cnt > 0
    }
    class_hist = {
        classes[i]: round(cls_counts[i] / total_cells, 6)
        for i in range(n_cls)
    }
    return {
        "grid": grid_vec,
        "grid_preview": preview_rows,
        "tile_hist": tile_hist,
        "class_hist": class_hist,
    }


def extract_ow_edge_exits(
    tile_grid_64: Sequence[Sequence[int]],
    classifier: Callable[[int], str] = classify_ow_tiletype,
) -> dict[str, Any]:
    """Measure N/S/E/W passable border openness and >=16px Link-clear exit spans."""
    if len(tile_grid_64) != TILE8_DIM or any(len(row) != TILE8_DIM for row in tile_grid_64):
        raise ValueError(f"Expected a {TILE8_DIM}x{TILE8_DIM} tile-type grid")

    land_set = {"walkable", "interactive"}
    water_set = {"shallow_water", "deep_water"}
    pass_set = land_set | water_set

    cardinal_open: dict[str, float] = {}
    cardinal_walkable: dict[str, float] = {}
    cardinal_water: dict[str, float] = {}
    cardinal_spans: dict[str, int] = {}

    for d in CARDINAL_DIRS:
        slots: list[str] = []
        for i in range(TILE8_DIM):
            if d == "N":
                c0 = classifier(int(tile_grid_64[0][i]))
                c1 = classifier(int(tile_grid_64[1][i]))
            elif d == "S":
                c0 = classifier(int(tile_grid_64[TILE8_DIM - 1][i]))
                c1 = classifier(int(tile_grid_64[TILE8_DIM - 2][i]))
            elif d == "W":
                c0 = classifier(int(tile_grid_64[i][0]))
                c1 = classifier(int(tile_grid_64[i][1]))
            else:  # E
                c0 = classifier(int(tile_grid_64[i][TILE8_DIM - 1]))
                c1 = classifier(int(tile_grid_64[i][TILE8_DIM - 2]))

            if c0 in land_set and c1 in land_set:
                slots.append("land")
            elif c0 in pass_set and c1 in pass_set and (c0 in water_set or c1 in water_set):
                slots.append("water")
            else:
                slots.append("blocked")

        land_n = sum(1 for s in slots if s == "land")
        water_n = sum(1 for s in slots if s == "water")
        cardinal_walkable[d] = round(land_n / float(TILE8_DIM), 6)
        cardinal_water[d] = round(water_n / float(TILE8_DIM), 6)
        cardinal_open[d] = round((land_n + water_n) / float(TILE8_DIM), 6)

        spans = 0
        run = 0
        for s in slots:
            if s != "blocked":
                run += 1
            else:
                if run >= 2:
                    spans += 1
                run = 0
        if run >= 2:
            spans += 1
        cardinal_spans[d] = spans

    open_edges = sorted(d for d in CARDINAL_DIRS if cardinal_spans[d] > 0)
    return {
        "cardinal_open": cardinal_open,
        "cardinal_walkable": cardinal_walkable,
        "cardinal_water": cardinal_water,
        "cardinal_spans": cardinal_spans,
        "open_edges": open_edges,
    }


def extract_ow_screen_features(
    map_id: int,
    tile_grid_64: Sequence[Sequence[int]],
    *,
    parent_id: int | None = None,
    area_size: int = 0,
    entrance_count: int = 0,
    exit_count: int = 0,
    unique_tile16_count: int | None = None,
    name: str = "",
    world: str = "",
) -> dict[str, Any]:
    """Build the canonical feature vector dict for a single overworld physical screen."""
    parent = map_id if parent_id is None else parent_id
    spatial = build_spatial_grid_and_histograms(tile_grid_64, OW_CLASSES, classify_ow_tiletype)
    edge_exits = extract_ow_edge_exits(tile_grid_64, classify_ow_tiletype)
    size_name = AREA_SIZE_NAMES.get(area_size, "small")
    exits = {
        **edge_exits,
        "entrance_count": int(entrance_count),
        "exit_count": int(exit_count),
        "area_size": size_name,
    }
    if unique_tile16_count is not None:
        is_empty = unique_tile16_count <= 1 and entrance_count == 0 and exit_count == 0
    else:
        is_empty = (
            len(spatial["tile_hist"]) <= 1
            and next(iter(spatial["tile_hist"]), "0x00") in ("0x00", "0x01")
            and entrance_count == 0
            and exit_count == 0
        )

    return {
        "id": int(map_id),
        "id_hex": f"0x{map_id:02X}",
        "kind": "ow",
        "name": name or vanilla_ow_name(map_id, parent, area_size),
        "world": world or ow_world_name(map_id),
        "parent_id": int(parent),
        "parent_hex": f"0x{parent:02X}",
        "area_size": size_name,
        "quadrant": quadrant_label(map_id, parent, area_size),
        "is_empty": bool(is_empty),
        "grid_preview": spatial["grid_preview"],
        "grid": spatial["grid"],
        "tile_hist": spatial["tile_hist"],
        "class_hist": spatial["class_hist"],
        "exits": exits,
    }


def _index_ow_endpoints(ctx: cos.OverworldContext) -> tuple[dict[int, int], dict[int, int]]:
    """Attribute active OW entrances and exits to their physical screen ID."""
    entrances_by_map: Counter[int] = Counter()
    exits_by_map: Counter[int] = Counter()

    for ent in ctx.read_entrances():
        parent = int(ent["parent_id"])
        sz = int(ent["size"])
        cols, rows = AREA_FOOTPRINTS.get(sz, (1, 1))
        dx = max(0, min(cols - 1, int(ent["local_tile_x"]) // 32))
        dy = max(0, min(rows - 1, int(ent["local_tile_y"]) // 32))
        phys = parent + dy * 8 + dx
        entrances_by_map[phys] += 1

    for ex in ctx.read_exits():
        parent = int(ex["parent_id"])
        sz = int(ex["size"])
        cols, rows = AREA_FOOTPRINTS.get(sz, (1, 1))
        dx = max(0, min(cols - 1, int(ex["foot_tile_x"]) // 32))
        dy = max(0, min(rows - 1, int(ex["foot_tile_y"]) // 32))
        phys = parent + dy * 8 + dx
        exits_by_map[phys] += 1

    return dict(entrances_by_map), dict(exits_by_map)


def extract_ow_screen_from_context(
    ctx: cos.OverworldContext,
    map_id: int,
    *,
    is_oracle: bool,
    entrances_by_map: dict[int, int],
    exits_by_map: dict[int, int],
    name: str = "",
) -> dict[str, Any]:
    """Decode one 32x32 Tile16 screen from `OverworldContext` into its feature vector.

    IMPORTANT: Oracle-specific tile-type overrides (`effective_tile8_type` for
    Wayward/Sky/Swamp/Lyra) are applied ONLY when `is_oracle=True`. On vanilla
    ALTTP ROMs we read `ctx.ow_tt[char_id & 0x1FF]` directly.
    """
    parent_id, area_size = ctx.parent_and_size(map_id)
    grid32 = ctx.screen_grid(map_id)
    unique_t16 = len({tid for row in grid32 for tid in row})

    tile_grid_64: list[list[int]] = [[0] * TILE8_DIM for _ in range(TILE8_DIM)]
    ow_tt = ctx.ow_tt
    for ty in range(32):
        row32 = grid32[ty]
        y0 = ty * 2
        row_top = tile_grid_64[y0]
        row_bot = tile_grid_64[y0 + 1]
        for tx in range(32):
            w0, w1, w2, w3 = ctx.tile16_words(map_id, row32[tx])
            if is_oracle:
                t0 = cos.effective_tile8_type(map_id, w0, ow_tt)
                t1 = cos.effective_tile8_type(map_id, w1, ow_tt)
                t2 = cos.effective_tile8_type(map_id, w2, ow_tt)
                t3 = cos.effective_tile8_type(map_id, w3, ow_tt)
            else:
                t0 = ow_tt[w0 & 0x1FF]
                t1 = ow_tt[w1 & 0x1FF]
                t2 = ow_tt[w2 & 0x1FF]
                t3 = ow_tt[w3 & 0x1FF]
            x0 = tx * 2
            row_top[x0] = t0
            row_top[x0 + 1] = t1
            row_bot[x0] = t2
            row_bot[x0 + 1] = t3

    return extract_ow_screen_features(
        map_id,
        tile_grid_64,
        parent_id=parent_id,
        area_size=area_size,
        entrance_count=entrances_by_map.get(map_id, 0),
        exit_count=exits_by_map.get(map_id, 0),
        unique_tile16_count=unique_t16,
        name=name,
    )


def _parse_dungeon_layer_grid(layer: dict[str, Any] | None) -> list[list[int]]:
    if not layer or "rows" not in layer:
        raise ValueError("Missing collision layer 'rows' in dungeon-tile-types payload")
    rows = layer["rows"]
    if len(rows) != TILE8_DIM:
        raise ValueError(f"Expected {TILE8_DIM} rows in dungeon-tile-types layer, got {len(rows)}")
    out: list[list[int]] = []
    for raw in rows:
        b = bytes.fromhex(str(raw))
        if len(b) != TILE8_DIM:
            raise ValueError(f"Expected {TILE8_DIM} bytes per row, got {len(b)}")
        out.append(list(b))
    return out


def _grid_to_layer_dict(layer_name: str, grid: Sequence[Sequence[int]]) -> dict[str, Any]:
    return {
        "layer": layer_name,
        "rows": [" ".join(f"{v & 0xFF:02X}" for v in row) for row in grid],
    }


def _parse_int_field(val: Any, default: int = 0) -> int:
    if val is None or val == "":
        return default
    if isinstance(val, bool):
        return int(val)
    if isinstance(val, int):
        return val
    try:
        return sic.parse_hex_int(str(val))
    except ValueError:
        return default


def extract_dungeon_room_features(
    room_id: int,
    desc: dict[str, Any],
    tt: dict[str, Any],
    *,
    custom_tiles: Sequence[Sequence[int]] | None = None,
    raw_rom: bytes | None = None,
    is_oracle: bool = False,
    name_override: str = "",
) -> dict[str, Any]:
    """Build the canonical feature vector dict for one dungeon room from z3ed JSON."""
    layers = tt.get("layers", [])
    upper_raw = next((ly for ly in layers if ly.get("layer") == "upper"), None)
    lower_raw = next((ly for ly in layers if ly.get("layer") == "lower"), None)
    upper_grid = _parse_dungeon_layer_grid(upper_raw)
    lower_grid = _parse_dungeon_layer_grid(lower_raw) if lower_raw is not None else [[0] * TILE8_DIM for _ in range(TILE8_DIM)]

    if custom_tiles:
        for entry in custom_tiles:
            if len(entry) < 2:
                continue
            idx, attr = int(entry[0]), int(entry[1]) & 0xFF
            if idx < 0:
                continue
            plane, pos = divmod(idx, TILE8_DIM * TILE8_DIM)
            y, x = divmod(pos, TILE8_DIM)
            if plane == 0:
                upper_grid[y][x] = attr
            elif plane == 1:
                lower_grid[y][x] = attr

    spatial = build_spatial_grid_and_histograms(upper_grid, DUNGEON_CLASSES, classify_dungeon_tiletype)

    props = desc.get("properties", {}) or {}
    bg2_mode = _parse_int_field(props.get("bg2_mode", props.get("bg2", 0)), 0)
    bg2_active = bool(
        bg2_mode != 0
        or any(v not in (0x00, 0x01) for row in lower_grid for v in row)
    )

    outer_doors: dict[str, int] = {d: 0 for d in CARDINAL_DIRS}
    normal_doors = 0
    locked_doors = 0
    shutter_doors = 0
    bombable_doors = 0
    exit_doors = 0
    internal_doors = 0

    for dr in desc.get("doors", []):
        tid = _parse_int_field(dr.get("type_id", 0), 0)
        raw_dir = str(dr.get("direction", ""))
        short_dir = DIR_LONG_TO_SHORT.get(raw_dir)
        position = _parse_int_field(dr.get("position", 0), 0)
        outer = arc.is_outer_door(raw_dir, position)

        if tid in arc.EXIT_OR_MARKER_DOOR_IDS:
            exit_doors += 1
        elif outer and short_dir is not None:
            outer_doors[short_dir] += 1
            if tid in arc.SMALL_KEY_DOOR_IDS or tid in arc.BIG_KEY_DOOR_IDS:
                locked_doors += 1
            elif tid in arc.SHUTTER_DOOR_IDS:
                shutter_doors += 1
            elif tid in arc.BOMBABLE_DOOR_IDS:
                bombable_doors += 1
            else:
                normal_doors += 1
        else:
            internal_doors += 1

    open_border_tags = arc._detect_open_borders(
        _grid_to_layer_dict("upper", upper_grid),
        _grid_to_layer_dict("lower", lower_grid),
    )
    open_borders: dict[str, int] = {d: 0 for d in CARDINAL_DIRS}
    for tag in open_border_tags:
        raw_d = tag.split(":", 1)[0]
        sd = DIR_LONG_TO_SHORT.get(raw_d)
        if sd is not None:
            open_borders[sd] += 1

    cardinal_exits = {
        d: max(outer_doors[d], open_borders[d])
        for d in CARDINAL_DIRS
    }
    open_edges = sorted(d for d in CARDINAL_DIRS if cardinal_exits[d] > 0)

    obj_ids = [_parse_int_field(ob.get("object_id", 0), 0) for ob in desc.get("objects", [])]
    interroom_obj_stairs = sum(1 for oid in obj_ids if oid in _INTERROOM_STAIR_OBJS)
    intraroom_obj_stairs = sum(1 for oid in obj_ids if oid in _INTRAROOM_STAIR_OBJS)
    res_stairs = len(((desc.get("staircase_resolution") or {}).get("objects")) or [])
    desc_stairs = len(desc.get("staircases") or [])
    interroom_stairs = max(interroom_obj_stairs, res_stairs, desc_stairs)

    holewarp_val = _parse_int_field(props.get("holewarp", desc.get("holewarp", 0)), 0)
    if holewarp_val == 0 and raw_rom is not None:
        hdr_pc_raw = (desc.get("inspection") or {}).get("room_header_pc")
        hdr_pc = _parse_int_field(hdr_pc_raw, -1)
        if 0 <= hdr_pc <= len(raw_rom) - 14:
            holewarp_val = int(raw_rom[hdr_pc + 9])
    has_holewarp = bool(
        holewarp_val != 0
        and holewarp_val != room_id
        and spatial["class_hist"]["pit"] > 0.0
    )

    room_name = name_override or str(desc.get("room_name") or f"Room 0x{room_id:03X}")
    if is_oracle:
        dungeon_id, tier = ("oracle", "oracle")
    else:
        dungeon_id, tier = arc.classify_vanilla_room_dungeon(room_id, room_name)

    is_unused = bool(
        (not is_oracle and any(room_name.strip().startswith(p) for p in arc.UNUSED_PREFIXES))
        or (
            spatial["class_hist"]["walkable"] == 0.0
            and spatial["class_hist"]["door"] == 0.0
            and spatial["class_hist"]["stairs"] == 0.0
            and sum(cardinal_exits.values()) == 0
            and len(obj_ids) == 0
        )
    )

    return {
        "id": int(room_id),
        "id_hex": f"0x{room_id:03X}",
        "kind": "room",
        "name": room_name,
        "dungeon": dungeon_id,
        "tier": tier,
        "is_empty": is_unused,
        "grid_preview": spatial["grid_preview"],
        "grid": spatial["grid"],
        "tile_hist": spatial["tile_hist"],
        "class_hist": spatial["class_hist"],
        "exits": {
            "cardinal": cardinal_exits,
            "outer_doors": outer_doors,
            "open_borders": open_borders,
            "open_edges": open_edges,
            "normal_doors": normal_doors,
            "locked_doors": locked_doors,
            "shutter_doors": shutter_doors,
            "bombable_doors": bombable_doors,
            "exit_doors": exit_doors,
            "internal_doors": internal_doors,
            "interroom_stairs": interroom_stairs,
            "intraroom_stairs": intraroom_obj_stairs,
            "has_holewarp": has_holewarp,
            "bg2_active": bg2_active,
        },
    }


def _fetch_custom_collision_for_room(z3ed: Path, rom_path: Path, room_id: int) -> list[list[int]] | None:
    """Optionally read custom collision overlay tiles for one Oracle room."""
    with tempfile.TemporaryDirectory(prefix="oos_nd_cc_") as tmp:
        out = Path(tmp) / "cc.json"
        cmd = [
            str(z3ed),
            "dungeon-export-custom-collision-json",
            f"--rom={rom_path}",
            f"--room=0x{room_id:03X}",
            f"--out={out}",
            "--format=json",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0 or not out.is_file():
            return None
        try:
            payload = json.loads(out.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        for entry in payload.get("rooms", []):
            if _parse_int_field(entry.get("room_id", -1), -1) == room_id:
                return entry.get("tiles") or []
    return None


# ---------------------------------------------------------------------------
# Distance Metrics & Deterministic Nearest-Neighbor Ranking
# ---------------------------------------------------------------------------

def spatial_grid_distance(
    grid_a: Sequence[Sequence[float]],
    grid_b: Sequence[Sequence[float]],
) -> float:
    """Mean per-macro-cell Total Variation distance in [0.0, 1.0]."""
    if len(grid_a) != len(grid_b) or not grid_a:
        raise ValueError("Spatial grids must be non-empty and have matching cell counts")
    total = 0.0
    for ca, cb in zip(grid_a, grid_b):
        if len(ca) != len(cb):
            raise ValueError("Spatial grid cell class dimensions disagree")
        total += 0.5 * sum(abs(float(a) - float(b)) for a, b in zip(ca, cb))
    return min(1.0, max(0.0, total / float(len(grid_a))))


def tile_hist_distance(
    tile_hist_a: dict[str, float],
    class_hist_a: dict[str, float],
    tile_hist_b: dict[str, float],
    class_hist_b: dict[str, float],
    classes: tuple[str, ...],
) -> float:
    """Blended raw tile-type (60%) + semantic class (40%) Total Variation distance in [0.0, 1.0]."""
    all_keys = set(tile_hist_a) | set(tile_hist_b)
    raw_tv = 0.5 * sum(
        abs(float(tile_hist_a.get(k, 0.0)) - float(tile_hist_b.get(k, 0.0)))
        for k in all_keys
    )
    cls_tv = 0.5 * sum(
        abs(float(class_hist_a.get(c, 0.0)) - float(class_hist_b.get(c, 0.0)))
        for c in classes
    )
    return min(1.0, max(0.0, 0.60 * raw_tv + 0.40 * cls_tv))


def ow_exit_distance(ex_a: dict[str, Any], ex_b: dict[str, Any]) -> float:
    """Bounded [0.0, 1.0] distance between two overworld screen exit descriptors."""
    wa = ex_a.get("cardinal_walkable", {})
    wb = ex_b.get("cardinal_walkable", {})
    qa = ex_a.get("cardinal_water", {})
    qb = ex_b.get("cardinal_water", {})
    openness_d = sum(
        abs(float(wa.get(d, 0.0)) - float(wb.get(d, 0.0)))
        + abs(float(qa.get(d, 0.0)) - float(qb.get(d, 0.0)))
        for d in CARDINAL_DIRS
    ) / 8.0

    sa = ex_a.get("cardinal_spans", {})
    sb = ex_b.get("cardinal_spans", {})
    span_d = sum(min(1.0, abs(int(sa.get(d, 0)) - int(sb.get(d, 0))) / 3.0) for d in CARDINAL_DIRS) / 4.0
    ea = set(ex_a.get("open_edges", []))
    eb = set(ex_b.get("open_edges", []))
    edge_hamming = len(ea ^ eb) / 4.0
    topo_d = 0.5 * edge_hamming + 0.5 * span_d

    ent_d = min(1.0, abs(int(ex_a.get("entrance_count", 0)) - int(ex_b.get("entrance_count", 0))) / 4.0)
    exit_d = min(1.0, abs(int(ex_a.get("exit_count", 0)) - int(ex_b.get("exit_count", 0))) / 4.0)
    doorway_d = 0.5 * ent_d + 0.5 * exit_d

    size_d = 0.0 if ex_a.get("area_size") == ex_b.get("area_size") else 1.0
    return min(1.0, max(0.0, 0.45 * openness_d + 0.25 * topo_d + 0.20 * doorway_d + 0.10 * size_d))


def dungeon_exit_distance(ex_a: dict[str, Any], ex_b: dict[str, Any]) -> float:
    """Bounded [0.0, 1.0] distance between two dungeon room exit descriptors."""
    ca = ex_a.get("cardinal", {})
    cb = ex_b.get("cardinal", {})
    card_sum = 0.0
    for d in CARDINAL_DIRS:
        va = int(ca.get(d, 0))
        vb = int(cb.get(d, 0))
        pres = abs((1 if va > 0 else 0) - (1 if vb > 0 else 0))
        cnt = min(1.0, abs(va - vb) / 2.0)
        card_sum += 0.5 * pres + 0.5 * cnt
    card_d = card_sum / 4.0

    gated_a = (
        int(ex_a.get("locked_doors", 0))
        + int(ex_a.get("shutter_doors", 0))
        + int(ex_a.get("bombable_doors", 0))
    )
    gated_b = (
        int(ex_b.get("locked_doors", 0))
        + int(ex_b.get("shutter_doors", 0))
        + int(ex_b.get("bombable_doors", 0))
    )
    int_d = min(1.0, abs(int(ex_a.get("internal_doors", 0)) - int(ex_b.get("internal_doors", 0))) / 4.0)
    gate_d = min(1.0, abs(gated_a - gated_b) / 4.0)
    door_mech_d = 0.5 * int_d + 0.5 * gate_d

    stairs_a = int(ex_a.get("interroom_stairs", 0)) + int(ex_a.get("intraroom_stairs", 0))
    stairs_b = int(ex_b.get("interroom_stairs", 0)) + int(ex_b.get("intraroom_stairs", 0))
    stair_d = min(1.0, abs(stairs_a - stairs_b) / 3.0)
    hole_d = 0.0 if bool(ex_a.get("has_holewarp", False)) == bool(ex_b.get("has_holewarp", False)) else 1.0
    vert_d = 0.5 * stair_d + 0.5 * hole_d

    bg2_d = 0.0 if bool(ex_a.get("bg2_active", False)) == bool(ex_b.get("bg2_active", False)) else 1.0
    return min(1.0, max(0.0, 0.50 * card_d + 0.20 * door_mech_d + 0.20 * vert_d + 0.10 * bg2_d))


def compute_distance(
    query_entry: dict[str, Any],
    donor_entry: dict[str, Any],
    weights: tuple[float, float, float] = DEFAULT_WEIGHTS,
) -> dict[str, float]:
    """Compute composite and per-component distances in [0.0, 1.0]."""
    kind = query_entry.get("kind")
    if kind != donor_entry.get("kind"):
        raise ValueError(f"Cannot compare entries of different kinds: {kind!r} vs {donor_entry.get('kind')!r}")
    classes = OW_CLASSES if kind == "ow" else DUNGEON_CLASSES
    g_dist = spatial_grid_distance(query_entry["grid"], donor_entry["grid"])
    h_dist = tile_hist_distance(
        query_entry["tile_hist"],
        query_entry["class_hist"],
        donor_entry["tile_hist"],
        donor_entry["class_hist"],
        classes,
    )
    if kind == "ow":
        e_dist = ow_exit_distance(query_entry["exits"], donor_entry["exits"])
    else:
        e_dist = dungeon_exit_distance(query_entry["exits"], donor_entry["exits"])

    w_g, w_h, w_e = weights
    total = w_g * g_dist + w_h * h_dist + w_e * e_dist
    return {
        "total": round(total, 6),
        "grid": round(g_dist, 6),
        "tile_hist": round(h_dist, 6),
        "exits": round(e_dist, 6),
    }


def rank_donors(
    query_entry: dict[str, Any],
    candidates: Iterable[dict[str, Any]],
    *,
    top_k: int = DEFAULT_TOP_K,
    weights: tuple[float, float, float] = DEFAULT_WEIGHTS,
    include_unused: bool = False,
    world_filter: str | None = None,
    dungeon_filter: str | None = None,
    tier_filter: str | None = None,
    exclude_ids: set[int] | None = None,
) -> list[dict[str, Any]]:
    """Deterministically rank vanilla donor candidates closest to `query_entry`."""
    scored: list[tuple[tuple[float, float, float, float, int], dict[str, Any], dict[str, float]]] = []
    for cand in candidates:
        if not include_unused and cand.get("is_empty"):
            continue
        if exclude_ids and int(cand["id"]) in exclude_ids:
            continue
        if world_filter and cand.get("world") != world_filter:
            continue
        if dungeon_filter and cand.get("dungeon") != dungeon_filter:
            continue
        if tier_filter and cand.get("tier") != tier_filter:
            continue
        dist = compute_distance(query_entry, cand, weights=weights)
        sort_key = (dist["total"], dist["grid"], dist["tile_hist"], dist["exits"], int(cand["id"]))
        scored.append((sort_key, cand, dist))

    scored.sort(key=lambda item: item[0])
    results: list[dict[str, Any]] = []
    for rank, (_key, cand, dist) in enumerate(scored[: max(0, top_k)], start=1):
        rec: dict[str, Any] = {
            "rank": rank,
            "id": int(cand["id"]),
            "id_hex": cand["id_hex"],
            "kind": cand["kind"],
            "name": cand["name"],
            "distance": dist["total"],
            "components": {
                "grid": dist["grid"],
                "tile_hist": dist["tile_hist"],
                "exits": dist["exits"],
            },
            "exits": cand["exits"],
            "class_hist": cand["class_hist"],
            "grid_preview": cand["grid_preview"],
        }
        if cand["kind"] == "ow":
            rec["world"] = cand.get("world", "")
            rec["parent_id"] = int(cand.get("parent_id", cand["id"]))
            rec["parent_hex"] = cand.get("parent_hex", cand["id_hex"])
            rec["area_size"] = cand.get("area_size", "small")
            rec["quadrant"] = cand.get("quadrant", "single")
        else:
            rec["dungeon"] = cand.get("dungeon", "")
            rec["tier"] = cand.get("tier", "")
        results.append(rec)
    return results


# ---------------------------------------------------------------------------
# Deterministic Index Build, Serialization & Caching
# ---------------------------------------------------------------------------

def serialize_index(index: dict[str, Any]) -> str:
    """Serialize an index deterministically (sorted keys, stable formatting)."""
    return json.dumps(index, indent=2, sort_keys=True) + "\n"


def save_index(index: dict[str, Any], out_path: Path) -> Path:
    """Atomically write the deterministic index JSON to `out_path`."""
    out_path = Path(out_path).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = serialize_index(index)
    fd, tmp_name = tempfile.mkstemp(prefix=".nearest_donor_", suffix=".tmp", dir=str(out_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.replace(tmp_name, out_path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return out_path


def load_index(index_path: Path) -> dict[str, Any]:
    path = Path(index_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(
            f"Vanilla donor index not found: {path}. Run `python3 Scripts/Tools/nearest_donor.py index` first."
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(
            f"Index schema mismatch in {path}: expected {SCHEMA_VERSION}, got {data.get('schema_version')!r}. "
            "Rebuild with `--force`."
        )
    return data


def _index_matches_cache(
    existing: dict[str, Any],
    *,
    vanilla_sha256: str,
    ow_ids: Sequence[int],
    room_ids: Sequence[int],
) -> bool:
    if existing.get("schema_version") != SCHEMA_VERSION:
        return False
    meta = existing.get("meta") or {}
    if meta.get("vanilla_rom_sha256") != vanilla_sha256:
        return False
    existing_ow = [int(e["id"]) for e in existing.get("overworld", [])]
    existing_rooms = [int(e["id"]) for e in existing.get("rooms", [])]
    return existing_ow == list(ow_ids) and existing_rooms == list(room_ids)


def build_index_from_extractors(
    *,
    vanilla_rom_name: str,
    vanilla_rom_sha256: str,
    vanilla_rom_size: int,
    ow_ids: Sequence[int],
    room_ids: Sequence[int],
    ow_extractor: Callable[[int], dict[str, Any]] | None = None,
    room_fetcher: Callable[[int], tuple[dict[str, Any], dict[str, Any]]] | None = None,
    raw_rom: bytes | None = None,
    jobs: int = 1,
) -> dict[str, Any]:
    """Assemble a deterministic vanilla donor index using injectable extractors."""
    sorted_ow_ids = sorted(set(int(i) for i in ow_ids))
    sorted_room_ids = sorted(set(int(i) for i in room_ids))

    ow_entries: list[dict[str, Any]] = []
    if sorted_ow_ids and ow_extractor is not None:
        ow_entries = [ow_extractor(mid) for mid in sorted_ow_ids]
        ow_entries.sort(key=lambda e: int(e["id"]))

    room_entries: list[dict[str, Any]] = []
    if sorted_room_ids and room_fetcher is not None:
        if jobs <= 1 or len(sorted_room_ids) <= 1:
            for rid in sorted_room_ids:
                desc, tt = room_fetcher(rid)
                room_entries.append(
                    extract_dungeon_room_features(rid, desc, tt, raw_rom=raw_rom, is_oracle=False)
                )
        else:
            def _work(rid: int) -> dict[str, Any]:
                desc, tt = room_fetcher(rid)
                return extract_dungeon_room_features(rid, desc, tt, raw_rom=raw_rom, is_oracle=False)

            with ThreadPoolExecutor(max_workers=jobs) as pool:
                futs = {pool.submit(_work, rid): rid for rid in sorted_room_ids}
                for fut in as_completed(futs):
                    room_entries.append(fut.result())
        # Strict ID ordering guarantees byte-for-byte determinism regardless of worker completion order.
        room_entries.sort(key=lambda e: int(e["id"]))

    return {
        "schema_version": SCHEMA_VERSION,
        "grid_dim": GRID_DIM,
        "ow_classes": list(OW_CLASSES),
        "dungeon_classes": list(DUNGEON_CLASSES),
        "meta": {
            "vanilla_rom_name": vanilla_rom_name,
            "vanilla_rom_sha256": vanilla_rom_sha256,
            "vanilla_rom_size": int(vanilla_rom_size),
            "ow_count": len(ow_entries),
            "ow_non_empty_count": sum(1 for e in ow_entries if not e.get("is_empty")),
            "room_count": len(room_entries),
            "room_non_empty_count": sum(1 for e in room_entries if not e.get("is_empty")),
        },
        "overworld": ow_entries,
        "rooms": room_entries,
    }


def build_vanilla_index(
    vanilla_rom: Path | None = None,
    *,
    ow_ids: Sequence[int] | None = None,
    room_ids: Sequence[int] | None = None,
    include_ow: bool = True,
    include_rooms: bool = True,
    z3ed_bin: Path | None = None,
    jobs: int = 4,
    index_path: Path | None = None,
    force: bool = False,
) -> tuple[dict[str, Any], Path, bool]:
    """Build (or reuse cached) vanilla ALTTP donor index. Returns `(index, path, cache_hit)`."""
    rom_path = resolve_vanilla_rom(vanilla_rom)
    rom_sha256 = sic.sha256_file(rom_path)
    raw_bytes = sic.load_rom_bytes(rom_path)

    target_ow_ids = sorted(ow_ids) if (include_ow and ow_ids is not None) else (list(range(DEFAULT_OW_COUNT)) if include_ow else [])
    target_room_ids = sorted(room_ids) if (include_rooms and room_ids is not None) else (list(range(DEFAULT_ROOM_COUNT)) if include_rooms else [])

    out_path = Path(index_path).expanduser().resolve() if index_path is not None else default_index_path(rom_sha256)
    if not force and out_path.is_file():
        try:
            cached = load_index(out_path)
            if _index_matches_cache(cached, vanilla_sha256=rom_sha256, ow_ids=target_ow_ids, room_ids=target_room_ids):
                return cached, out_path, True
        except (OSError, ValueError, json.JSONDecodeError):
            pass

    ctx = cos.OverworldContext(raw_bytes) if target_ow_ids else None
    entrances_by_map, exits_by_map = _index_ow_endpoints(ctx) if ctx is not None else ({}, {})

    def _ow_extract(mid: int) -> dict[str, Any]:
        assert ctx is not None
        return extract_ow_screen_from_context(
            ctx,
            mid,
            is_oracle=False,
            entrances_by_map=entrances_by_map,
            exits_by_map=exits_by_map,
        )

    if target_room_ids:
        resolved_z3ed = resolve_z3ed_binary(z3ed_bin)
        with sic.staged_ro_rom(rom_path) as (ro_copy, _before_sha):
            def _room_fetch(rid: int) -> tuple[dict[str, Any], dict[str, Any]]:
                _rid, desc, tt = arc.fetch_room_z3ed_bundle(str(resolved_z3ed), ro_copy, rid)
                return desc, tt

            index = build_index_from_extractors(
                vanilla_rom_name=rom_path.name,
                vanilla_rom_sha256=rom_sha256,
                vanilla_rom_size=len(raw_bytes),
                ow_ids=target_ow_ids,
                room_ids=target_room_ids,
                ow_extractor=_ow_extract if target_ow_ids else None,
                room_fetcher=_room_fetch,
                raw_rom=raw_bytes,
                jobs=max(1, int(jobs)),
            )
    else:
        index = build_index_from_extractors(
            vanilla_rom_name=rom_path.name,
            vanilla_rom_sha256=rom_sha256,
            vanilla_rom_size=len(raw_bytes),
            ow_ids=target_ow_ids,
            room_ids=[],
            ow_extractor=_ow_extract if target_ow_ids else None,
            room_fetcher=None,
            jobs=1,
        )

    saved_path = save_index(index, out_path)
    return index, saved_path, False


# ---------------------------------------------------------------------------
# Render Command Planning & >=2x Side-by-Side Comparison Sheet Composition
# ---------------------------------------------------------------------------

def _screen_crop_box(map_id: int, parent_id: int, area_size: str) -> tuple[int, int, int, int]:
    dx = (map_id % 8) - (parent_id % 8)
    dy = (map_id // 8) - (parent_id // 8)
    size_code = {"small": 0, "large": 1, "wide": 2, "tall": 3}.get(area_size, 0)
    cols, rows = AREA_FOOTPRINTS[size_code]
    dx = max(0, min(cols - 1, dx))
    dy = max(0, min(rows - 1, dy))
    return (dx * 512, dy * 512, dx * 512 + 512, dy * 512 + 512)


def build_render_plan(
    query_entry: dict[str, Any],
    matches: Sequence[dict[str, Any]],
    *,
    oracle_rom: Path,
    vanilla_rom: Path,
    out_dir: Path,
    project_context: Path | None = None,
    compiled_receipt: Path | None = None,
    graphics_entrance: int | None = None,
    z3ed_bin: Path | str = "z3ed",
    oracle_z3ed: Path | str | None = None,
    oracle_render_cmd: Sequence[str] = ("oracle-render",),
) -> list[dict[str, Any]]:
    """Build exact render commands for Target (oracle-render) + Top Donors (channel z3ed)."""
    kind = query_entry["kind"]
    plan: list[dict[str, Any]] = []
    out_dir = Path(out_dir)

    # Panel 0: Oracle target rendered via oracle-render (preserves project & 4bpp bindings).
    target_png = out_dir / f"target_{kind}_{query_entry['id_hex'].lower()}.png"
    if kind == "ow":
        parent_id = int(query_entry.get("parent_id", query_entry["id"]))
        cmd = [
            *oracle_render_cmd,
            "overworld-render",
            f"--rom={oracle_rom}",
        ]
        if project_context is not None:
            cmd.append(f"--project-context={project_context}")
        if oracle_z3ed is not None:
            cmd.append(f"--z3ed={oracle_z3ed}")
        cmd.extend([
            f"--screen=0x{parent_id:02X}",
            f"--out={target_png}",
            "--scale=1",
            "--area-overlay=on",
            "--format=json",
        ])
        crop = _screen_crop_box(int(query_entry["id"]), parent_id, str(query_entry.get("area_size", "small")))
    else:
        cmd = [
            *oracle_render_cmd,
            "dungeon-render",
            f"--rom={oracle_rom}",
        ]
        if project_context is not None:
            cmd.append(f"--project-context={project_context}")
        if compiled_receipt is not None:
            cmd.append(f"--compiled-build-receipt={compiled_receipt}")
        if oracle_z3ed is not None:
            cmd.append(f"--z3ed={oracle_z3ed}")
        cmd.append(f"--room=0x{int(query_entry['id']):03X}")
        if graphics_entrance is not None:
            cmd.append(f"--graphics-entrance=0x{graphics_entrance:02X}")
        cmd.extend([f"--output={target_png}", "--format=json"])
        crop = (0, 0, 512, 512)

    plan.append({
        "role": "target",
        "rank": 0,
        "kind": kind,
        "id": int(query_entry["id"]),
        "id_hex": query_entry["id_hex"],
        "name": query_entry["name"],
        "output_png": str(target_png),
        "crop_box": list(crop),
        "argv": cmd,
        "shell_command": shlex.join(cmd),
    })

    # Panels 1..K: Vanilla ALTTP donors via resolved channel z3ed (vanilla has no .yazeproj).
    for match in matches:
        donor_png = out_dir / f"donor_{match['rank']}_{kind}_{match['id_hex'].lower()}.png"
        if kind == "ow":
            d_parent = int(match.get("parent_id", match["id"]))
            d_cmd = [
                str(z3ed_bin),
                "overworld-render",
                f"--rom={vanilla_rom}",
                f"--screen=0x{d_parent:02X}",
                f"--out={donor_png}",
                "--scale=1",
                "--area-overlay=on",
                "--format=json",
            ]
            d_crop = _screen_crop_box(int(match["id"]), d_parent, str(match.get("area_size", "small")))
        else:
            d_cmd = [
                str(z3ed_bin),
                "dungeon-render",
                f"--rom={vanilla_rom}",
                f"--room=0x{int(match['id']):03X}",
                f"--output={donor_png}",
                "--format=json",
            ]
            d_crop = (0, 0, 512, 512)

        plan.append({
            "role": f"donor_{match['rank']}",
            "rank": int(match["rank"]),
            "kind": kind,
            "id": int(match["id"]),
            "id_hex": match["id_hex"],
            "name": match["name"],
            "distance": match["distance"],
            "components": match["components"],
            "output_png": str(donor_png),
            "crop_box": list(d_crop),
            "argv": d_cmd,
            "shell_command": shlex.join(d_cmd),
        })

    return plan


def _format_panel_captions(
    query_entry: dict[str, Any],
    match: dict[str, Any] | None = None,
) -> list[str]:
    """Build two crisp ROM-font-safe caption lines (only A-Z 0-9 space - . : $)."""
    if match is None:
        kind_tag = "OW" if query_entry["kind"] == "ow" else "RM"
        id_tok = f"${query_entry['id']:02X}" if query_entry["kind"] == "ow" else f"${query_entry['id']:03X}"
        title = f"TARGET {kind_tag} {id_tok} - {query_entry['name']}"[:38]
        edges = " ".join(query_entry["exits"].get("open_edges") or ["NONE"])
        walk_pct = int(round(100.0 * float(query_entry["class_hist"].get("walkable", 0.0))))
        sub = f"EXITS:{edges}  WALK:{walk_pct} PCT"[:38]
        return [rom_font_draw.normalize_caption(title), rom_font_draw.normalize_caption(sub)]

    id_tok = f"${match['id']:02X}" if match["kind"] == "ow" else f"${match['id']:03X}"
    title = f"NO {match['rank']} VANILLA {id_tok} - {match['name']}"[:38]
    c = match["components"]
    sub = f"D:{match['distance']:.3f} G:{c['grid']:.2f} H:{c['tile_hist']:.2f} E:{c['exits']:.2f}"[:38]
    return [rom_font_draw.normalize_caption(title), rom_font_draw.normalize_caption(sub)]


def compose_comparison_sheet(
    panels: Sequence[tuple[Any, list[str], bool]],
    out_path: Path,
    *,
    scale: int = 2,
    layout: str = "grid",
    gutter: int = 16,
    caption_scale: int = 3,
) -> Path:
    """Compose up to 4 panels at >=2x nearest-neighbor zoom with ROM-font captions."""
    from PIL import Image, ImageDraw

    if not panels:
        raise ValueError("Cannot compose comparison sheet with zero panels")
    if scale < 1:
        raise ValueError("scale must be >= 1")

    rendered_panels: list[Image.Image] = []
    pad = 8
    line_h = 8 * caption_scale
    for raw_img, lines, is_target in panels:
        im = raw_img.convert("RGB")
        if scale != 1:
            im = im.resize((im.width * scale, im.height * scale), Image.Resampling.NEAREST)
        n_lines = max(1, len([ln for ln in lines if str(ln).strip()]))
        bar_h = pad * 2 + line_h * n_lines + (n_lines - 1) * 4
        border = 3
        panel = Image.new("RGB", (im.width + border * 2, im.height + bar_h + border * 2), (24, 24, 34))
        header_bg = (16, 48, 72) if is_target else (18, 22, 46)
        border_col = (90, 215, 255) if is_target else (165, 170, 190)

        header = Image.new("RGB", (im.width, bar_h), header_bg)
        rom_font_draw.draw_caption_bar(header, lines, scale=caption_scale, pad=pad, bg=header_bg)
        panel.paste(header, (border, border))
        panel.paste(im, (border, border + bar_h))
        draw = ImageDraw.Draw(panel)
        for b in range(border):
            draw.rectangle((b, b, panel.width - 1 - b, panel.height - 1 - b), outline=border_col)
        rendered_panels.append(panel)

    pw = max(p.width for p in rendered_panels)
    ph = max(p.height for p in rendered_panels)
    count = len(rendered_panels)
    if layout == "strip":
        cols, rows = count, 1
    else:
        cols = 2 if count > 1 else 1
        rows = (count + cols - 1) // cols

    sheet_w = gutter + cols * (pw + gutter)
    sheet_h = gutter + rows * (ph + gutter)
    canvas = Image.new("RGB", (sheet_w, sheet_h), (12, 12, 18))
    for idx, panel in enumerate(rendered_panels):
        r, c = divmod(idx, cols)
        x = gutter + c * (pw + gutter)
        y = gutter + r * (ph + gutter)
        canvas.paste(panel, (x, y))

    out_path = Path(out_path).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
    return out_path


def render_comparison_sheet(
    query_entry: dict[str, Any],
    matches: Sequence[dict[str, Any]],
    sheet_path: Path,
    *,
    oracle_rom: Path,
    vanilla_rom: Path,
    project_context: Path | None = None,
    compiled_receipt: Path | None = None,
    graphics_entrance: int | None = None,
    z3ed_bin: Path | None = None,
    scale: int = 2,
    layout: str = "grid",
) -> tuple[Path, list[dict[str, Any]]]:
    """Execute oracle-render (target) + channel z3ed (donors) and save the comparison PNG."""
    from PIL import Image

    resolved_z3ed = resolve_z3ed_binary(z3ed_bin)
    cmd_name = "overworld-render" if query_entry["kind"] == "ow" else "dungeon-render"
    oracle_render.check_capabilities(resolved_z3ed, cmd_name)

    oracle_render_py = Path(oracle_render.__file__).resolve()
    with sic.staged_ro_rom(vanilla_rom) as (ro_vanilla, _sha), tempfile.TemporaryDirectory(prefix="oos_nd_sheet_") as tmp:
        tmp_dir = Path(tmp)
        exec_plan = build_render_plan(
            query_entry,
            matches[:3],
            oracle_rom=oracle_rom,
            vanilla_rom=ro_vanilla,
            out_dir=tmp_dir,
            project_context=project_context,
            compiled_receipt=compiled_receipt,
            graphics_entrance=graphics_entrance,
            z3ed_bin=resolved_z3ed,
            oracle_z3ed=resolved_z3ed if z3ed_bin is not None else None,
            oracle_render_cmd=(sys.executable, str(oracle_render_py)),
        )
        panels: list[tuple[Image.Image, list[str], bool]] = []
        for idx, step in enumerate(exec_plan):
            proc = subprocess.run(step["argv"], capture_output=True, text=True)
            out_png = Path(step["output_png"])
            if proc.returncode != 0 or not out_png.is_file():
                err = (proc.stderr or proc.stdout).strip()[:400]
                raise RuntimeError(
                    f"Render failed for {step['role']} ({step['id_hex']}): rc={proc.returncode}: {err}"
                )
            with Image.open(out_png) as img:
                rgb = img.convert("RGB")
                x0, y0, x1, y1 = step["crop_box"]
                if rgb.width >= x1 and rgb.height >= y1 and (rgb.width != 512 or rgb.height != 512):
                    rgb = rgb.crop((x0, y0, x1, y1))
            match_rec = None if idx == 0 else matches[idx - 1]
            captions = _format_panel_captions(query_entry, match_rec)
            panels.append((rgb, captions, idx == 0))

        saved = compose_comparison_sheet(panels, sheet_path, scale=scale, layout=layout)
    return saved, exec_plan


# ---------------------------------------------------------------------------
# Query Orchestration & CLI
# ---------------------------------------------------------------------------

def _locate_index_for_query(explicit_index: Path | None, vanilla_rom: Path | None) -> Path:
    if explicit_index is not None:
        return Path(explicit_index).expanduser().resolve()
    cdir = default_cache_dir()
    if vanilla_rom is not None and vanilla_rom.is_file():
        cand = default_index_path(sic.sha256_file(vanilla_rom), cdir)
        if cand.is_file():
            return cand
    if cdir.is_dir():
        matches = sorted(cdir.glob("vanilla_*.json"))
        if matches:
            return matches[-1]
    raise FileNotFoundError(
        f"No cached vanilla donor index found in {cdir}. "
        "Run `python3 Scripts/Tools/nearest_donor.py index` or pass `--index <path>`."
    )


def extract_query_target(
    *,
    kind: str,
    target_id: int,
    oracle_rom: Path,
    z3ed_bin: Path | None = None,
    is_oracle: bool | None = None,
) -> dict[str, Any]:
    """Extract the feature vector for the queried Oracle overworld screen or dungeon room."""
    raw = sic.load_rom_bytes(oracle_rom)
    ow_labels, room_labels = load_oracle_labels()

    if kind == "ow":
        ctx = cos.OverworldContext(raw)
        if not (0 <= target_id < ctx.capacity):
            raise ValueError(f"Overworld screen 0x{target_id:02X} out of ROM capacity 0x{ctx.capacity:02X}")
        oracle_mode = (sic.zs_version(raw) > 0 or bool(ctx.native_tables)) if is_oracle is None else is_oracle
        entrances_by_map, exits_by_map = _index_ow_endpoints(ctx)
        return extract_ow_screen_from_context(
            ctx,
            target_id,
            is_oracle=oracle_mode,
            entrances_by_map=entrances_by_map,
            exits_by_map=exits_by_map,
            name=ow_labels.get(target_id, f"Oracle OW 0x{target_id:02X}"),
        )

    resolved_z3ed = resolve_z3ed_binary(z3ed_bin)
    oracle_mode = (len(raw) >= 0x200000) if is_oracle is None else is_oracle
    with sic.staged_ro_rom(oracle_rom) as (ro_copy, _sha):
        _rid, desc, tt = arc.fetch_room_z3ed_bundle(str(resolved_z3ed), ro_copy, target_id)
        custom_tiles = None
        if oracle_mode and tt.get("has_custom_collision"):
            custom_tiles = _fetch_custom_collision_for_room(resolved_z3ed, ro_copy, target_id)
    return extract_dungeon_room_features(
        target_id,
        desc,
        tt,
        custom_tiles=custom_tiles,
        raw_rom=raw,
        is_oracle=oracle_mode,
        name_override=room_labels.get(target_id, ""),
    )


def format_query_text(report: dict[str, Any]) -> str:
    """Render a concise human-readable report of the query target, top donors, and render commands."""
    q = report["query"]
    lines = [
        f"Target ({q['kind'].upper()}): {q['id_hex']} - {q['name']}",
        f"  Open edges: {', '.join(q['exits'].get('open_edges') or ['none'])}",
    ]
    if q["kind"] == "ow":
        lines.append(
            f"  World: {q['world']} | Parent: {q['parent_hex']} ({q['area_size']}, {q['quadrant']}) "
            f"| Entrances: {q['exits']['entrance_count']} | Exits: {q['exits']['exit_count']}"
        )
    else:
        ex = q["exits"]
        lines.append(
            f"  Cardinal exits: {ex['cardinal']} | Stairs: {ex['interroom_stairs']} inter / "
            f"{ex['intraroom_stairs']} intra | Holewarp: {ex['has_holewarp']} | BG2: {ex['bg2_active']}"
        )
    lines.append(
        f"  Weights (grid, hist, exits): {report['weights']} | Index: {report['index_path']}"
    )
    lines.append("")
    lines.append(f"Top {len(report['matches'])} vanilla ALTTP donors:")
    for m in report["matches"]:
        c = m["components"]
        extra = (
            f"{m['world']}, parent {m['parent_hex']} ({m['area_size']})"
            if m["kind"] == "ow"
            else f"{m['dungeon']} ({m['tier']})"
        )
        lines.append(
            f"  #{m['rank']}  {m['id_hex']}  {m['name']}  [{extra}]"
        )
        lines.append(
            f"      dist={m['distance']:.4f}  (grid={c['grid']:.4f}, hist={c['tile_hist']:.4f}, exits={c['exits']:.4f})  "
            f"open_edges={','.join(m['exits'].get('open_edges') or ['none'])}"
        )
    if report.get("sheet_path"):
        lines.append("")
        lines.append(f"Comparison sheet written: {report['sheet_path']}")
    if report.get("render_commands"):
        lines.append("")
        lines.append("Render commands:")
        for step in report["render_commands"]:
            lines.append(f"  [{step['role']}] {step['shell_command']}")
    return "\n".join(lines)


def _cmd_index(args: argparse.Namespace) -> int:
    ow_ids = parse_id_spec(args.ow_ids, min_id=0, max_id=0x9F) if args.ow_ids else None
    room_ids = parse_id_spec(args.room_ids, min_id=0, max_id=DEFAULT_ROOM_COUNT - 1) if args.room_ids else None
    index, path, cache_hit = build_vanilla_index(
        args.vanilla_rom,
        ow_ids=ow_ids,
        room_ids=room_ids,
        include_ow=not args.no_ow,
        include_rooms=not args.no_rooms,
        z3ed_bin=args.z3ed,
        jobs=args.jobs,
        index_path=args.index,
        force=args.force,
    )
    digest = sic.sha256_file(path)
    summary = {
        "status": "cache_hit" if cache_hit else "built",
        "index_path": str(path),
        "index_sha256": digest,
        "meta": index["meta"],
    }
    if args.json:
        print(json.dumps(summary, indent=2, sort_keys=True))
    else:
        m = index["meta"]
        print(
            f"nearest_donor index ({summary['status']}): {path}\n"
            f"  index_sha256:   {digest}\n"
            f"  vanilla_rom:    {m['vanilla_rom_name']} (sha256 {m['vanilla_rom_sha256'][:12]})\n"
            f"  overworld:      {m['ow_non_empty_count']}/{m['ow_count']} non-empty screens\n"
            f"  dungeon_rooms:  {m['room_non_empty_count']}/{m['room_count']} non-empty rooms"
        )
    return 0


def _cmd_query(args: argparse.Namespace) -> int:
    if (args.ow is None) == (args.room is None):
        raise ValueError("Specify exactly one of --ow <id> or --room <id>")
    kind = "ow" if args.ow is not None else "room"
    target_id = sic.parse_hex_int(args.ow if kind == "ow" else args.room)
    weights = parse_weights(args.weights)

    oracle_rom = resolve_oracle_rom(args.rom)
    vanilla_rom: Path | None = None
    try:
        vanilla_rom = resolve_vanilla_rom(args.vanilla_rom)
    except FileNotFoundError:
        if args.sheet is not None:
            raise

    index_path = _locate_index_for_query(args.index, vanilla_rom)
    index = load_index(index_path)
    pool = index.get("overworld", []) if kind == "ow" else index.get("rooms", [])
    if not pool:
        raise ValueError(
            f"Index {index_path} contains no {'overworld' if kind == 'ow' else 'room'} entries. "
            "Rebuild the index without --no-ow / --no-rooms."
        )

    query_entry = extract_query_target(
        kind=kind,
        target_id=target_id,
        oracle_rom=oracle_rom,
        z3ed_bin=args.z3ed,
    )
    matches = rank_donors(
        query_entry,
        pool,
        top_k=args.top,
        weights=weights,
        include_unused=args.include_unused,
        world_filter=args.world,
        dungeon_filter=args.dungeon,
        tier_filter=args.tier,
    )

    graphics_ent = sic.parse_hex_int(args.graphics_entrance) if args.graphics_entrance else None
    sheet_out: Path | None = None
    plan_out_dir = Path(args.sheet).expanduser().resolve().parent if args.sheet else Path("/tmp/nearest_donor_panels")
    display_vanilla = vanilla_rom or Path(index["meta"].get("vanilla_rom_name", "vanilla.sfc"))

    if args.sheet is not None:
        assert vanilla_rom is not None
        sheet_out, _exec_plan = render_comparison_sheet(
            query_entry,
            matches,
            Path(args.sheet),
            oracle_rom=oracle_rom,
            vanilla_rom=vanilla_rom,
            project_context=args.project_context,
            compiled_receipt=args.compiled_build_receipt,
            graphics_entrance=graphics_ent,
            z3ed_bin=args.z3ed,
            scale=args.scale,
            layout=args.layout,
        )

    render_commands = build_render_plan(
        query_entry,
        matches[:3],
        oracle_rom=oracle_rom,
        vanilla_rom=display_vanilla,
        out_dir=plan_out_dir,
        project_context=args.project_context,
        compiled_receipt=args.compiled_build_receipt,
        graphics_entrance=graphics_ent,
        z3ed_bin=str(args.z3ed) if args.z3ed else "z3ed",
        oracle_z3ed=str(args.z3ed) if args.z3ed else None,
        oracle_render_cmd=("oracle-render",),
    )

    report = {
        "schema_version": SCHEMA_VERSION,
        "index_path": str(index_path),
        "vanilla_rom_sha256": (index.get("meta") or {}).get("vanilla_rom_sha256", ""),
        "oracle_rom": str(oracle_rom),
        "weights": {
            "grid": round(weights[0], 6),
            "tile_hist": round(weights[1], 6),
            "exits": round(weights[2], 6),
        },
        "query": {
            k: v for k, v in query_entry.items() if k not in ("grid", "tile_hist")
        },
        "matches": matches,
        "sheet_path": str(sheet_out) if sheet_out is not None else None,
        "render_commands": render_commands if (args.print_render_commands or args.json or args.out_json) else [],
    }

    if args.out_json is not None:
        out_j = Path(args.out_json).expanduser().resolve()
        out_j.parent.mkdir(parents=True, exist_ok=True)
        out_j.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(format_query_text(report))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nearest_donor.py",
        description="Nearest vanilla ALTTP donor screen/room index and lookup tool (read-only).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_idx = sub.add_parser("index", help="Build a deterministic cached feature index from a vanilla ALTTP ROM.")
    p_idx.add_argument("--vanilla-rom", type=Path, default=None, help="Path to vanilla ALTTP USA ROM (.sfc)")
    p_idx.add_argument("--index", type=Path, default=None, help="Output index JSON path (default: out-of-repo cache dir)")
    p_idx.add_argument("--z3ed", type=Path, default=None, help="Explicit z3ed binary for dungeon room extraction")
    p_idx.add_argument("--ow-ids", type=str, default=None, help="Optional OW screen range/list (e.g. 0x00-0x7F)")
    p_idx.add_argument("--room-ids", type=str, default=None, help="Optional room ID range/list (e.g. 0x000-0x127)")
    p_idx.add_argument("--no-ow", action="store_true", help="Skip indexing overworld screens")
    p_idx.add_argument("--no-rooms", action="store_true", help="Skip indexing dungeon rooms")
    p_idx.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 4), help="Parallel z3ed workers for rooms")
    p_idx.add_argument("--force", action="store_true", help="Rebuild even if a matching cached index exists")
    p_idx.add_argument("--json", action="store_true", help="Emit machine-readable JSON summary")

    p_q = sub.add_parser("query", help="Find the top vanilla ALTTP donors for an Oracle OW screen or dungeon room.")
    target_grp = p_q.add_mutually_exclusive_group(required=True)
    target_grp.add_argument("--ow", type=str, default=None, help="Oracle overworld screen ID (e.g. 0x23 or $23)")
    target_grp.add_argument("--room", type=str, default=None, help="Oracle dungeon room ID (e.g. 0x04A or $04A)")
    p_q.add_argument("--rom", type=Path, default=None, help="Oracle ROM to inspect (default: project bundle ROM)")
    p_q.add_argument("--vanilla-rom", type=Path, default=None, help="Vanilla ALTTP ROM (needed for --sheet rendering)")
    p_q.add_argument("--index", type=Path, default=None, help="Cached vanilla index JSON path")
    p_q.add_argument("--project-context", type=Path, default=None, help="Matching project.yaze for oracle-render")
    p_q.add_argument("--compiled-build-receipt", type=Path, default=None, help="Verified build receipt for compiled dungeon-render")
    p_q.add_argument("--graphics-entrance", type=str, default=None, help="Entrance ID forwarded to oracle-render dungeon-render")
    p_q.add_argument("--z3ed", type=Path, default=None, help="Explicit z3ed binary")
    p_q.add_argument("--top", type=int, default=DEFAULT_TOP_K, help="Number of nearest donors to return (default: 3)")
    p_q.add_argument(
        "--weights",
        type=str,
        default="0.45,0.30,0.25",
        help="Comma-separated distance weights: grid,tile_hist,exits (default: 0.45,0.30,0.25)",
    )
    p_q.add_argument("--include-unused", action="store_true", help="Include empty/unused vanilla screens or rooms")
    p_q.add_argument("--world", choices=("light_world", "dark_world", "special"), default=None, help="Filter OW donors by world")
    p_q.add_argument("--dungeon", type=str, default=None, help="Filter room donors by vanilla dungeon key (e.g. swamp_palace)")
    p_q.add_argument("--tier", choices=("intro", "early", "mid", "late", "endgame", "non_dungeon"), default=None, help="Filter room donors by tier")
    p_q.add_argument("--sheet", type=Path, default=None, help="Render a <=4-panel >=2x side-by-side comparison PNG via oracle-render + z3ed")
    p_q.add_argument("--scale", type=int, default=2, help="Integer nearest-neighbor panel zoom for --sheet (default: 2 -> 1024px)")
    p_q.add_argument("--layout", choices=("grid", "strip"), default="grid", help="Sheet layout: 2x2 grid or 1x4 strip")
    p_q.add_argument("--print-render-commands", action="store_true", help="Print exact oracle-render / z3ed commands for target and top donors")
    p_q.add_argument("--out-json", type=Path, default=None, help="Write full query report JSON to path")
    p_q.add_argument("--json", action="store_true", help="Emit full query report JSON to stdout")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "index":
        return _cmd_index(args)
    if args.command == "query":
        return _cmd_query(args)
    parser.error(f"Unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, FileNotFoundError, RuntimeError) as exc:
        print(f"nearest_donor: {exc}", file=sys.stderr)
        raise SystemExit(1)
