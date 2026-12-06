#!/usr/bin/env python3
"""ROM-verified Lyra Sea Overworld Biome & Multi-Tile Stamp Catalog.

Loads, builds, and verifies ``Data/overworld/lyra_biome_catalog.json`` for
Oracle of Secrets Special Overworld Lyra Sea area sets:
  - ``lyra_std`` (``sw-lyra-sea``: sheets 3A,3B,3C,3D,47,48,3E,5B)
  - ``lyra_jng`` (``sw-courage-jungle``: sheets 69,3B,3C,6C,6D,6E,96,5B)

Strictly read-only with respect to ROM files: never mutates any ROM bytes.
Reuses ``Scripts/Build/check_overworld_seams.py`` (``OverworldContext``) for
accurate OOSOW192 / rev5 Tile16 and OverworldTileTypes inspection.

Usage:
  python3 Scripts/Overworld/lyra_biome_catalog.py --verify --rom <rom.sfc>
  python3 Scripts/Overworld/lyra_biome_catalog.py --generate --rom <rom.sfc> --out Data/overworld/lyra_biome_catalog.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Tools"):
    _p = str(REPO_ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

DEFAULT_CATALOG_PATH = REPO_ROOT / "Data" / "overworld" / "lyra_biome_catalog.json"

SCHEMA_NAME = "oos_overworld_biome_catalog_v1"
SCHEMA_VERSION = 1

# Tiles that represent stray screen-border reef crumbs unless explicitly walled.
BORDER_CRUMB_TILES: tuple[int, ...] = (0xC80, 0xC7C, 0x387)


def parse_hex_tile(value: str | int | None) -> int | None:
    if value is None:
        return None
    if isinstance(value, int):
        return value
    s = str(value).strip()
    if s.startswith("$"):
        return int(s[1:], 16)
    return int(s, 0)


def fmt_tile(tid: int) -> str:
    return f"0x{tid:03X}"


def fmt_tile4(tid: int) -> str:
    return f"0x{tid:04X}"


def _summarize_cell_collision(cats: list[str]) -> str:
    unique = set(cats)
    if unique == {"walkable"}:
        return "walkable"
    if unique == {"solid"}:
        return "solid"
    if unique == {"deep_water"}:
        return "deep_water"
    if unique == {"shallow_water"}:
        return "shallow_water"
    if unique == {"interactive"}:
        return "interactive"
    if "solid" in unique:
        return "mixed_solid"
    if "deep_water" in unique:
        return "mixed_deep"
    if "shallow_water" in unique:
        return "mixed_shallow"
    return "mixed"


def _hex_grid(rows: list[list[int | None]]) -> list[list[str | None]]:
    return [[fmt_tile(v) if v is not None else None for v in row] for row in rows]


def _shared_coast_terrain() -> dict[str, Any]:
    """Deep/shallow/sand/grass transitions identical across Std and Jng."""
    return {
        "deep_water": {
            "fill": fmt_tile(0x2C3),
            "rough_water": fmt_tile(0x81A),
            "strong_current_w": fmt_tile(0x7F4),
            "strong_current_e": fmt_tile(0x7F6),
            "reef_pillar": fmt_tile(0x2F9),
            "closed_wall": fmt_tile(0xC80),
        },
        "shallow_water": {
            "fill": fmt_tile(0x2BC),
            "edges_to_deep": {
                "N": fmt_tile(0x2D9),
                "S": fmt_tile(0x2F6),
                "W": fmt_tile(0x2F5),
                "E": fmt_tile(0x2DD),
                "outer_NW": fmt_tile(0x2D8),
                "outer_NW_steep": fmt_tile(0x2DB),
                "outer_NE": fmt_tile(0x2D7),
                "outer_NE_steep": fmt_tile(0x2DC),
                "outer_SW": fmt_tile(0x2DA),
                "outer_SW_diag": fmt_tile(0xB13),
                "outer_SE": fmt_tile(0xB04),
                "outer_SE_diag": fmt_tile(0xB12),
                "inner_NW": fmt_tile(0x2BC),
                "inner_NE": fmt_tile(0x2BC),
                "inner_SW": fmt_tile(0x2BC),
                "inner_SE": fmt_tile(0x2BC),
            },
        },
        "sand": {
            "fill": fmt_tile(0xC82),
            "alt_flat": fmt_tile(0xAFD),
            "edges_to_shallow": {
                "N": fmt_tile(0xC90),
                "S": fmt_tile(0xB10),
                "W": fmt_tile(0xB14),
                "E": fmt_tile(0xAFF),
                "outer_NW": fmt_tile(0xB09),
                "outer_NE": fmt_tile(0xC91),
                "outer_SW": fmt_tile(0xB11),
                "outer_SW_cap": fmt_tile(0xB0E),
                "outer_SE": fmt_tile(0xB0F),
                "outer_SE_cap": fmt_tile(0xB08),
                "inner_NW": fmt_tile(0xC88),
                "inner_NE": fmt_tile(0xC92),
                "inner_SW": fmt_tile(0xB07),
                "inner_SE": fmt_tile(0x542),
                "cove_S_left": fmt_tile(0xB02),
                "cove_S_right": fmt_tile(0xB0A),
            },
        },
        "grass": {
            "fill": fmt_tile(0x034),
            "edges_to_sand": {
                "N": fmt_tile(0xF62),
                "S": fmt_tile(0xF60),
                "W": fmt_tile(0xF61),
                "E": fmt_tile(0xF63),
                "outer_NW": fmt_tile(0xF6B),
                "outer_NE": fmt_tile(0xF6A),
                "outer_SW": fmt_tile(0xF69),
                "outer_SE": fmt_tile(0xF68),
                "inner_NW": fmt_tile(0xF67),
                "inner_NE": fmt_tile(0xF66),
                "inner_SW": fmt_tile(0xF65),
                "inner_SE": fmt_tile(0xF64),
            },
        },
    }


def _dirt_path_def() -> dict[str, Any]:
    """Warm sandy-earth path on grass (verified crisp in Lyra Std $BD via Dev z3ed)."""
    return {
        "style": "autotile_8",
        "allowed_ground": ["grass", "cliff_top"],
        "fill": fmt_tile(0x0C6),
        "edges": {
            "N": fmt_tile(0x09F),
            "S": fmt_tile(0x0A5),
            "W": fmt_tile(0x0A9),
            "E": fmt_tile(0x179),
            "outer_NW": fmt_tile(0x09E),
            "outer_NE": fmt_tile(0x0A0),
            "outer_SW": fmt_tile(0x0AD),
            "outer_SE": fmt_tile(0x0A6),
            "inner_NW": fmt_tile(0x0A3),
            "inner_NE": fmt_tile(0x1FF),
            "inner_SW": fmt_tile(0x0A4),
            "inner_SE": fmt_tile(0x0A1),
        },
    }


def _stone_plaza_def() -> dict[str, Any]:
    """Diamond-inlaid warm stone sanctuary tiles (0xAFD, verified crisp in Lyra Std $BD)."""
    return {
        "style": "single_tile",
        "allowed_ground": ["grass", "sand", "cliff_top"],
        "fill": fmt_tile(0xAFD),
    }


def _raw_catalog_spec() -> dict[str, Any]:
    """Return canonical Lyra Sea Std & Jng terrain + stamp definitions."""
    std_terrain = _shared_coast_terrain()
    std_terrain["cliff_plateau"] = {
        "style": "raised_grass_cliff",
        "min_width": 5,
        "min_height": 6,
        "top_nw": fmt_tile(0x1C1),
        "top_n": fmt_tile(0x1C2),
        "top_ne": fmt_tile(0x218),
        "lip_nw_outer": fmt_tile(0x234),
        "lip_nw_inner": fmt_tile(0x231),
        "lip_n": fmt_tile(0x225),
        "lip_ne_inner": fmt_tile(0x273),
        "lip_ne_outer": fmt_tile(0x0D7),
        "side_w_outer": fmt_tile(0x0CE),
        "side_w_lip": fmt_tile(0x124),
        "interior": fmt_tile(0x034),
        "side_e_lip": fmt_tile(0x15B),
        "side_e_outer": fmt_tile(0x0D5),
        "south_rim_sw_outer": fmt_tile(0x965),
        "south_rim_sw_inner": fmt_tile(0x155),
        "south_rim": fmt_tile(0x274),
        "south_rim_se_inner": fmt_tile(0x154),
        "south_rim_se_outer": fmt_tile(0x183),
        "south_wall_sw": fmt_tile(0x0C7),
        "south_wall": fmt_tile(0x0C9),
        "south_wall_alt": fmt_tile(0x0CB),
        "south_wall_se": fmt_tile(0x0C8),
        "south_foot_sw": fmt_tile(0x0DB),
        "south_foot": fmt_tile(0x156),
        "south_foot_shadow": fmt_tile(0x0E3),
        "south_foot_se": fmt_tile(0x0CA),
        "stairs": {
            "post_l": fmt_tile(0x333),
            "post_r": fmt_tile(0x335),
            "rim_l": fmt_tile(0x277),
            "top_l": fmt_tile(0x46D),
            "top_r": fmt_tile(0x434),
            "rim_r": fmt_tile(0x276),
            "step_l": fmt_tile(0x184),
            "step_r": fmt_tile(0x185),
        },
    }
    std_terrain["paths"] = {
        "dirt_path": _dirt_path_def(),
        "meadow_path": _dirt_path_def(),
        "stone_plaza": _stone_plaza_def(),
        "stepping_stones": {
            "style": "single_tile",
            "allowed_ground": ["grass", "cliff_top"],
            "fill": fmt_tile(0xC77),
        },
    }

    jng_terrain = _shared_coast_terrain()
    jng_terrain["cliff_plateau"] = {
        "style": "jungle_terrace",
        "min_width": 3,
        "min_height": 3,
        "fill": fmt_tile(0xF2C),
        "edges": {
            "N": fmt_tile(0xF40),
            "S": fmt_tile(0xF39),
            "W": fmt_tile(0xF4C),
            "E": fmt_tile(0xF3B),
            "outer_NW": fmt_tile(0xF3F),
            "outer_NE": fmt_tile(0xF41),
            "outer_SW": fmt_tile(0xF4E),
            "outer_SE": fmt_tile(0xF4F),
            "inner_NW": fmt_tile(0xF45),
            "inner_NE": fmt_tile(0xF44),
            "inner_SW": fmt_tile(0xF4B),
            "inner_SE": fmt_tile(0xF38),
        },
    }
    jng_terrain["paths"] = {
        "jungle_boardwalk": {
            "style": "boardwalk_2row",
            "allowed_ground": ["grass", "sand", "shallow", "deep", "cliff_top"],
            "top_l": fmt_tile(0xF51),
            "top_r": fmt_tile(0xF5B),
            "bot_l": fmt_tile(0xF50),
            "bot_r": fmt_tile(0xF57),
            "vert_l": fmt_tile(0xF58),
            "vert_r": fmt_tile(0xF5A),
        },
    }

    stamps: dict[str, dict[str, Any]] = {
        "oak_tree_4x4": {
            "id": "oak_tree_4x4",
            "name": "Standard Oak Tree (4x4 on grass)",
            "category": "tree",
            "biomes": ["lyra_std"],
            "source_map": "0xBD",
            "width": 4,
            "height": 4,
            "allowed_ground": ["grass", "cliff_top"],
            "tiles": _hex_grid([
                [0x0B0, 0x014, 0x015, 0x0A8],
                [0x089, 0x01C, 0x01D, 0x076],
                [0x0F1, 0x04E, 0x04F, 0x0D9],
                [0x09A, 0x09B, 0x09C, 0x095],
            ]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": None,
                "blocks_walk": True,
            },
            "notes": "Classic ALTTP 4x4 oak canopy; solid trunk/core, walkable grass skirt on outer corners.",
        },
        "beach_palm_4x5": {
            "id": "beach_palm_4x5",
            "name": "Giant Beach Palm (4x5 on sand)",
            "category": "tree",
            "biomes": ["lyra_std"],
            "source_map": "0x32",
            "width": 4,
            "height": 5,
            "allowed_ground": ["sand"],
            "tiles": _hex_grid([
                [0xCDB, 0xC9B, 0xCDE, 0xCDF],
                [0xCA2, 0xCAB, 0xCAE, 0xCD2],
                [0xCA3, 0xCAC, 0xCAD, 0xCD9],
                [0xCFF, 0xCA5, 0xCFB, 0xD0E],
                [0xCE4, 0xCE5, 0xD26, 0xD16],
            ]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": None,
                "blocks_walk": True,
            },
            "notes": "Iconic 4x5 coastal palm verified on Maku Beach ($32, identical Std sheets + palette).",
        },
        "small_beach_palm_2x2": {
            "id": "small_beach_palm_2x2",
            "name": "Small Beach Palm (2x2 on sand)",
            "category": "tree",
            "biomes": ["lyra_std"],
            "source_map": "0x32",
            "width": 2,
            "height": 2,
            "allowed_ground": ["sand"],
            "tiles": _hex_grid([
                [0xC74, 0xC75],
                [0xC7E, 0xC7F],
            ]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": None,
                "blocks_walk": True,
            },
            "notes": "Compact 2x2 solid palm on sand (verified on $32/$B6/$A5).",
        },
        "jungle_palm_4x5": {
            "id": "jungle_palm_4x5",
            "name": "Jungle Palm Tree (4x5 on grass/terrace)",
            "category": "tree",
            "biomes": ["lyra_jng"],
            "source_map": "0xA3",
            "width": 4,
            "height": 5,
            "allowed_ground": ["grass", "cliff_top"],
            "tiles": _hex_grid([
                [0xF34, 0xF35, 0xF42, 0xF43],
                [0xF36, 0xF2F, 0xF30, 0xF48],
                [0xF37, 0xF31, 0xF32, 0xF33],
                [0xF2D, 0xF46, 0xF47, 0xF3A],
                [0xF2E, 0xF49, 0xF4A, 0xF3D],
            ]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": None,
                "blocks_walk": True,
            },
            "notes": "4x5 Courage/Lyra Jungle palm verified on $A3 and $AC (uses Jng slots 0 and 3).",
        },
        "jungle_mini_palm_2x2": {
            "id": "jungle_mini_palm_2x2",
            "name": "Jungle Mini-Palm Sapling (2x2)",
            "category": "tree",
            "biomes": ["lyra_jng"],
            "source_map": "0xAC",
            "width": 2,
            "height": 2,
            "allowed_ground": ["grass", "cliff_top"],
            "tiles": _hex_grid([
                [0xF53, 0xF54],
                [0xF55, 0xF56],
            ]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": None,
                "blocks_walk": True,
            },
            "notes": "2x2 Courage/Lyra Jungle sapling verified on $AC and $A7.",
        },
        "round_bush_2x2": {
            "id": "round_bush_2x2",
            "name": "Round Hedge Bush (2x2 on grass)",
            "category": "foliage",
            "biomes": ["lyra_std"],
            "source_map": "0xAB",
            "width": 2,
            "height": 2,
            "allowed_ground": ["grass", "cliff_top"],
            "tiles": _hex_grid([
                [0x000, 0x001],
                [0x002, 0x007],
            ]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": None,
                "blocks_walk": True,
            },
            "notes": "Zero-hazard 2x2 decorative hedge bush (verified on $AB). Prefer over 0xC86/0xC87 which carry 0x65 TileType.",
        },
        "cuttable_bush_1x1": {
            "id": "cuttable_bush_1x1",
            "name": "Cuttable Bush (1x1)",
            "category": "foliage",
            "biomes": ["lyra_std"],
            "source_map": "0x32",
            "width": 1,
            "height": 1,
            "allowed_ground": ["grass", "cliff_top"],
            "tiles": _hex_grid([[0x036]]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": None,
                "blocks_walk": True,
            },
            "notes": "Interactive cuttable bush (TileType 0x50, Slot 6 sheet 0x3E).",
        },
        "wildflowers_1x1": {
            "id": "wildflowers_1x1",
            "name": "White Wildflowers (1x1 walkable)",
            "category": "decor",
            "biomes": ["lyra_std", "lyra_jng"],
            "source_map": "0x32",
            "width": 1,
            "height": 1,
            "allowed_ground": ["grass", "cliff_top"],
            "tiles": _hex_grid([[0x0E2]]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": None,
                "blocks_walk": False,
            },
            "notes": "Crisp white wildflowers on grass (walkable 0x48; slots 2 & 7 shared across Std & Jng).",
        },
        "flagstones_1x1": {
            "id": "flagstones_1x1",
            "name": "Mini Flagstones (1x1 walkable)",
            "category": "decor",
            "biomes": ["lyra_std"],
            "source_map": "0x32",
            "width": 1,
            "height": 1,
            "allowed_ground": ["grass", "cliff_top"],
            "tiles": _hex_grid([[0xC77]]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": None,
                "blocks_walk": False,
            },
            "notes": "Walkable stepping-stone cluster on grass (TileType 0x00, Slot 4 sheet 0x47).",
        },
        "pebble_tuft_1x1": {
            "id": "pebble_tuft_1x1",
            "name": "Coastal Pebble Tuft (1x1 solid)",
            "category": "rock",
            "biomes": ["lyra_std"],
            "source_map": "0x32",
            "width": 1,
            "height": 1,
            "allowed_ground": ["grass", "cliff_top"],
            "tiles": _hex_grid([[0xC79]]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": None,
                "blocks_walk": True,
            },
            "notes": "Solid coastal pebble/stone tuft on grass (Slot 4 sheet 0x47).",
        },
        "double_pebble_1x1": {
            "id": "double_pebble_1x1",
            "name": "Double Pebble Accent (1x1)",
            "category": "rock",
            "biomes": ["lyra_std"],
            "source_map": "0x32",
            "width": 1,
            "height": 1,
            "allowed_ground": ["grass", "cliff_top"],
            "tiles": _hex_grid([[0xC8B]]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": None,
                "blocks_walk": True,
            },
            "notes": "Small coastal pebble cluster on grass (mixed solid/walkable, slots 2 & 4).",
        },
        "liftable_rock_1x1": {
            "id": "liftable_rock_1x1",
            "name": "Small Liftable Rock (1x1)",
            "category": "rock",
            "biomes": ["lyra_std"],
            "source_map": "0x33",
            "width": 1,
            "height": 1,
            "allowed_ground": ["grass", "cliff_top"],
            "tiles": _hex_grid([[0x101]]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": None,
                "blocks_walk": True,
            },
            "notes": "Interactive liftable boulder (TileType 0x54, Slot 6 sheet 0x3E).",
        },
        "driftwood_a_1x1": {
            "id": "driftwood_a_1x1",
            "name": "Driftwood Twigs A (1x1 solid)",
            "category": "decor",
            "biomes": ["lyra_std"],
            "source_map": "0x32",
            "width": 1,
            "height": 1,
            "allowed_ground": ["grass", "cliff_top"],
            "tiles": _hex_grid([[0xC73]]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": None,
                "blocks_walk": True,
            },
            "notes": "Fallen driftwood accent on coastal grass (Slot 4 sheet 0x47).",
        },
        "driftwood_b_1x1": {
            "id": "driftwood_b_1x1",
            "name": "Driftwood Twigs B (1x1 solid)",
            "category": "decor",
            "biomes": ["lyra_std"],
            "source_map": "0x32",
            "width": 1,
            "height": 1,
            "allowed_ground": ["grass", "cliff_top"],
            "tiles": _hex_grid([[0xC71]]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": None,
                "blocks_walk": True,
            },
            "notes": "Alternate fallen driftwood twigs on coastal grass (Slot 4 sheet 0x47).",
        },
        "coconut_1x1": {
            "id": "coconut_1x1",
            "name": "Beach Coconut (1x1 on sand)",
            "category": "decor",
            "biomes": ["lyra_std"],
            "source_map": "0x32",
            "width": 1,
            "height": 1,
            "allowed_ground": ["sand"],
            "tiles": _hex_grid([[0xC6A]]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": None,
                "blocks_walk": True,
            },
            "notes": "Solid beach coconut prop on sand (Slot 4 sheet 0x47).",
        },
        "conch_1x1": {
            "id": "conch_1x1",
            "name": "Conch Shell (1x1 on sand)",
            "category": "decor",
            "biomes": ["lyra_std"],
            "source_map": "0x32",
            "width": 1,
            "height": 1,
            "allowed_ground": ["sand"],
            "tiles": _hex_grid([[0xC76]]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": None,
                "blocks_walk": True,
            },
            "notes": "Solid conch shell prop on sand (Slot 4 sheet 0x47).",
        },
        "sea_rock_1x1": {
            "id": "sea_rock_1x1",
            "name": "Sea Rock Pillar (1x1 in deep water)",
            "category": "rock",
            "biomes": ["lyra_std", "lyra_jng"],
            "source_map": "0x32",
            "width": 1,
            "height": 1,
            "allowed_ground": ["deep"],
            "tiles": _hex_grid([[0x2F9]]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": None,
                "blocks_walk": True,
            },
            "notes": "Solid sea rock / shoal marker in deep water (Slot 7 sheet 0x5B).",
        },
        "stone_pier_4x4": {
            "id": "stone_pier_4x4",
            "name": "Inlaid Stone Sanctuary Pad (4x4 walkable)",
            "category": "pier",
            "biomes": ["lyra_std"],
            "source_map": "0xBD",
            "width": 4,
            "height": 4,
            "allowed_ground": ["grass", "sand", "shallow", "deep", "cliff_top"],
            "tiles": _hex_grid([
                [0xAFD, 0xAFD, 0xAFD, 0xAFD],
                [0xAFD, 0xAFD, 0xAFD, 0xAFD],
                [0xAFD, 0xAFD, 0xAFD, 0xAFD],
                [0xAFD, 0xAFD, 0xAFD, 0xAFD],
            ]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": None,
                "blocks_walk": False,
            },
            "notes": "Walkable diamond-inlaid stone plaza/quay (0xAFD, Slot 5 sheet 0x48; visually verified in Lyra Std $BD via Dev z3ed).",
        },
        "wood_pier_h_3x3": {
            "id": "wood_pier_h_3x3",
            "name": "Wooden Bridge / Pier Segment (3x3 horizontal)",
            "category": "pier",
            "biomes": ["lyra_std"],
            "source_map": "0x33",
            "width": 3,
            "height": 3,
            "allowed_ground": ["grass", "sand", "shallow", "deep"],
            "tiles": _hex_grid([
                [0xA4B, 0xA4B, 0xA4B],
                [0xA4A, 0xA4A, 0xA4A],
                [0xA43, 0xA43, 0xA43],
            ]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": None,
                "blocks_walk": False,
            },
            "notes": "Horizontal wooden plank bridge/pier (Slot 3 sheet 0x3D): rail N (0xA4B), walkable deck (0xA4A), rail S (0xA43).",
        },
        "jungle_boardwalk_2x2": {
            "id": "jungle_boardwalk_2x2",
            "name": "Jungle Boardwalk Segment (2x2 walkable)",
            "category": "pier",
            "biomes": ["lyra_jng"],
            "source_map": "0xA6",
            "width": 2,
            "height": 2,
            "allowed_ground": ["grass", "sand", "shallow", "deep", "cliff_top"],
            "tiles": _hex_grid([
                [0xF51, 0xF5B],
                [0xF50, 0xF57],
            ]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": None,
                "blocks_walk": False,
            },
            "notes": "Courage Jungle walkable wooden boardwalk segment (Slot 0 sheet 0x69).",
        },
        "chest_hut_5x5": {
            "id": "chest_hut_5x5",
            "name": "Lyra Island Chest Hut (5x5 on grass)",
            "category": "landmark",
            "biomes": ["lyra_std"],
            "source_map": "0xAB",
            "width": 5,
            "height": 5,
            "allowed_ground": ["grass", "cliff_top"],
            "tiles": _hex_grid([
                [0x0EA, 0x0EA, 0x0EA, 0x0E9, 0x0EC],
                [0x0ED, 0x0EE, 0x0EF, 0x0EE, 0x0F0],
                [0x0F3, 0x0F5, 0x0F6, 0x0F4, 0x0F0],
                [0x0F9, 0x0FB, 0x0FC, 0x0FE, 0x0FF],
                [None,  0x102, 0x103, None,  None],
            ]),
            "clearance": {
                "padding": 1,
                "front_walkable_rect": [1, 4, 2, 2],
                "blocks_walk": True,
            },
            "notes": "5x5 Lyra Chest Hut verified on $AB (Slot 3 sheet 0x3D + Slot 2 grass shadow). Preserves 2x2 walkable doorstep.",
        },
        "cliff_stairs_4x4": {
            "id": "cliff_stairs_4x4",
            "name": "Wooden Cliff Stairs + Flanking Posts (4x4)",
            "category": "stairs",
            "biomes": ["lyra_std"],
            "source_map": "0x32",
            "width": 4,
            "height": 4,
            "allowed_ground": ["grass", "cliff_top", "cliff_wall"],
            "tiles": _hex_grid([
                [None,  0x333, 0x335, None],
                [0x277, 0x46D, 0x434, 0x276],
                [0x0C9, 0x184, 0x185, 0x0C9],
                [0x156, 0x184, 0x185, 0x156],
            ]),
            "clearance": {
                "padding": 0,
                "front_walkable_rect": [1, 4, 2, 2],
                "blocks_walk": False,
            },
            "notes": "2-wide walkable wooden stairs (TileType 0x22) cutting cleanly through a 3-row south cliff face (verified on $32).",
        },
        "stele_4x4": {
            "id": "stele_4x4",
            "name": "Pearl-Slate Inscription Stele Slot (4x4 monument)",
            "category": "landmark",
            "biomes": ["lyra_std", "lyra_jng"],
            "source_map": "allocated",
            "parameterized": True,
            "width": 4,
            "height": 4,
            "allowed_ground": ["grass", "cliff_top", "path"],
            "tiles": _hex_grid([
                [0xAFD, 0xAFD, 0xAFD, 0xAFD],
                [0xAFD, 0xAFD, 0xAFD, 0xAFD],
                [0xAFD, 0xAFD, 0xAFD, 0xAFD],
                [0xAFD, 0xAFD, 0xAFD, 0xAFD],
            ]),
            "clearance": {
                "padding": 1,
                "front_walkable_rect": [0, 4, 4, 3],
                "blocks_walk": True,
            },
            "notes": (
                "4x4 monument footprint with mandatory 4x3 walkable reading plaza in front and 1-tile tree/prop breathing room. "
                "Supply explicit 4x4 'tiles' or 'base_tile16' in the blueprint for ROM-allocated Pearl-Slate Tile16 IDs "
                "(e.g. from z3ed overworld-tile16-define); defaults to a clean 4x4 diamond-inlaid stone plinth pad (0xAFD) for layout studies."
            ),
        },
    }

    return {
        "schema": SCHEMA_NAME,
        "schema_version": SCHEMA_VERSION,
        "border_crumb_tiles": [fmt_tile(t) for t in BORDER_CRUMB_TILES],
        "biomes": {
            "lyra_std": {
                "id": "lyra_std",
                "name": "Lyra Sea Standard",
                "area_set": "sw-lyra-sea",
                "sheets": [f"0x{s:02X}" for s in (0x3A, 0x3B, 0x3C, 0x3D, 0x47, 0x48, 0x3E, 0x5B)],
                "anim_sheet": "0x5B",
                "main_palette": "0x00",
                "palette_set": "0x01",
                "maps": [f"0x{m:02X}" for m in (0x9A, 0xA2, 0xA4, 0xA5, 0xAA, 0xAB, 0xB3, 0xB4, 0xB6, 0xB7, 0xBB, 0xBC, 0xBD)],
                "reference_maps": ["0x32", "0x33", "0xBD"],
                "terrain": std_terrain,
            },
            "lyra_jng": {
                "id": "lyra_jng",
                "name": "Lyra Sea Jungle",
                "area_set": "sw-courage-jungle",
                "sheets": [f"0x{s:02X}" for s in (0x69, 0x3B, 0x3C, 0x6C, 0x6D, 0x6E, 0x96, 0x5B)],
                "anim_sheet": "0x5B",
                "main_palette": "0x00",
                "palette_set": "0x01",
                "maps": [f"0x{m:02X}" for m in (0xA3, 0xA6, 0xA7, 0xAC, 0xAE, 0xAF)],
                "reference_maps": ["0xA3", "0xAC", "0xA6"],
                "display_word_overrides": {
                    "note": (
                        "0xF68..0xF6B (3944..3947) use Tile8 0x070 with pal=4 in global Tile16, "
                        "which renders cyan-grey under aux1=0x0A on $A3/$AC/$A4. Overriding ONLY "
                        "0x070 to pal=2 matches 0xF60..0xF63 seamlessly with 0 CHRs and 0 blast radius."
                    ),
                    "0xF68": ["0x8870", "0x494C", "0x495B", "0x495C"],
                    "0xF69": ["0x494B", "0xC870", "0x495B", "0x495C"],
                    "0xF6A": ["0x494B", "0x494C", "0x0870", "0x495C"],
                    "0xF6B": ["0x494B", "0x494C", "0x495B", "0x4870"],
                },
                "terrain": jng_terrain,
            },
        },
        "stamps": stamps,
    }


def _collect_all_tile_ids(obj: Any, out: set[int]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in (
                "maps",
                "reference_maps",
                "sheets",
                "source_map",
                "anim_sheet",
                "main_palette",
                "palette_set",
                "display_word_overrides",
                "grass_sand_edges",
            ):
                continue
            _collect_all_tile_ids(v, out)
    elif isinstance(obj, list):
        for item in obj:
            _collect_all_tile_ids(item, out)
    elif isinstance(obj, str) and obj.startswith("0x") and len(obj) in (5, 6):
        try:
            out.add(int(obj, 16))
        except ValueError:
            pass


def build_verified_catalog(rom_path: Path) -> dict[str, Any]:
    """Build catalog and populate ROM-verified Tile16 collision/slot metadata."""
    import check_overworld_seams as cos  # noqa: E402

    rom_bytes = rom_path.read_bytes()
    rom_sha256 = hashlib.sha256(rom_bytes).hexdigest()
    ctx = cos.OverworldContext(rom_bytes)

    catalog = _raw_catalog_spec()
    catalog["verified_against_rom_sha256"] = rom_sha256

    tile_ids: set[int] = set(BORDER_CRUMB_TILES)
    _collect_all_tile_ids(catalog["biomes"], tile_ids)
    _collect_all_tile_ids(catalog["stamps"], tile_ids)

    tile_metadata: dict[str, dict[str, Any]] = {}
    for tid in sorted(tile_ids):
        # Reference $BD (Std) for global Tile16 definitions; $A3 for Jng-specific tiles.
        ref_map = 0xA3 if (0xF20 <= tid <= 0xF5F) else 0xBD
        qtypes = list(ctx.tile16_quadrant_types(ref_map, tid))
        qcats = [cos.classify_tiletype(t) for t in qtypes]
        words = list(ctx.tile16_words(ref_map, tid))
        slots = sorted({(w & 0x3FF) // 64 for w in words})
        tile_metadata[fmt_tile(tid)] = {
            "tile16": fmt_tile(tid),
            "quadrant_types": [f"0x{t:02X}" for t in qtypes],
            "quadrant_categories": qcats,
            "collision": _summarize_cell_collision(qcats),
            "slots": slots,
            "hazard_64": 0x64 in qtypes,
            "hazard_65": 0x65 in qtypes,
        }

    catalog["tile_metadata"] = tile_metadata

    # Populate per-stamp collision footprints directly from ROM TileTypes.
    for stamp in catalog["stamps"].values():
        footprint: list[list[str]] = []
        used_slots: set[int] = set()
        for row in stamp["tiles"]:
            frow: list[str] = []
            for cell in row:
                if cell is None:
                    frow.append("transparent")
                else:
                    meta = tile_metadata[cell]
                    frow.append(meta["collision"])
                    used_slots.update(meta["slots"])
            footprint.append(frow)
        stamp["collision_footprint"] = footprint
        stamp["slots_used"] = sorted(used_slots)

    # Exact 2-subtile visual border signatures (N, S, W, E) for grass/sand tiles.
    # Used by ow_sculpt.py's deterministic terrain corner/seam auditor.
    catalog["grass_sand_edges"] = {
        "0x034": {"N": "GG", "S": "GG", "W": "GG", "E": "GG"},
        "0xC82": {"N": "SS", "S": "SS", "W": "SS", "E": "SS"},
        "0xF60": {"N": "GG", "S": "SS", "W": "GS", "E": "GS"},
        "0xF61": {"N": "SG", "S": "SG", "W": "SS", "E": "GG"},
        "0xF62": {"N": "SS", "S": "GG", "W": "SG", "E": "SG"},
        "0xF63": {"N": "GS", "S": "GS", "W": "GG", "E": "SS"},
        "0xF64": {"N": "GG", "S": "GS", "W": "GG", "E": "GS"},
        "0xF65": {"N": "GG", "S": "SG", "W": "GS", "E": "GG"},
        "0xF66": {"N": "GS", "S": "GG", "W": "GG", "E": "SG"},
        "0xF67": {"N": "SG", "S": "GG", "W": "SG", "E": "GG"},
        "0xF68": {"N": "GS", "S": "SS", "W": "GS", "E": "SS"},
        "0xF69": {"N": "SG", "S": "SS", "W": "SS", "E": "GS"},
        "0xF6A": {"N": "SS", "S": "GS", "W": "SG", "E": "SS"},
        "0xF6B": {"N": "SS", "S": "SG", "W": "SS", "E": "SG"},
    }

    return catalog


def verify_catalog_against_rom(catalog: dict[str, Any], rom_path: Path) -> list[str]:
    """Return list of mismatch/error strings comparing catalog against a ROM."""
    import check_overworld_seams as cos  # noqa: E402

    rom_bytes = rom_path.read_bytes()
    ctx = cos.OverworldContext(rom_bytes)
    errors: list[str] = []

    tile_ids: set[int] = set()
    _collect_all_tile_ids(catalog.get("biomes", {}), tile_ids)
    _collect_all_tile_ids(catalog.get("stamps", {}), tile_ids)
    for t_str in catalog.get("border_crumb_tiles", []):
        val = parse_hex_tile(t_str)
        if val is not None:
            tile_ids.add(val)

    meta_map = catalog.get("tile_metadata", {})
    for tid in sorted(tile_ids):
        key = fmt_tile(tid)
        if key not in meta_map:
            errors.append(f"Missing tile_metadata entry for {key}")
            continue
        ref_map = 0xA3 if (0xF20 <= tid <= 0xF5F) else 0xBD
        qtypes = [f"0x{t:02X}" for t in ctx.tile16_quadrant_types(ref_map, tid)]
        qcats = [cos.classify_tiletype(int(t, 16)) for t in qtypes]
        words = list(ctx.tile16_words(ref_map, tid))
        slots = sorted({(w & 0x3FF) // 64 for w in words})
        entry = meta_map[key]
        if entry.get("quadrant_types") != qtypes:
            errors.append(f"{key}: quadrant_types catalog={entry.get('quadrant_types')} rom={qtypes}")
        if entry.get("slots") != slots:
            errors.append(f"{key}: slots catalog={entry.get('slots')} rom={slots}")
        if entry.get("collision") != _summarize_cell_collision(qcats):
            errors.append(f"{key}: collision catalog={entry.get('collision')} rom={_summarize_cell_collision(qcats)}")
        if entry.get("hazard_64"):
            errors.append(f"{key}: forbidden 0x64 portal hazard tile in biome catalog")

    # Verify stamp dimensions and collision footprints.
    for sid, stamp in catalog.get("stamps", {}).items():
        tiles = stamp.get("tiles", [])
        h = len(tiles)
        w = len(tiles[0]) if h else 0
        if h != stamp.get("height") or w != stamp.get("width") or any(len(r) != w for r in tiles):
            errors.append(f"Stamp {sid}: declared {stamp.get('width')}x{stamp.get('height')} != grid {w}x{h}")
        fp = stamp.get("collision_footprint", [])
        if len(fp) != h or any(len(r) != w for r in fp):
            errors.append(f"Stamp {sid}: collision_footprint dimensions mismatch")

    return errors


def load_catalog(path: Path | None = None) -> dict[str, Any]:
    target = Path(path) if path else DEFAULT_CATALOG_PATH
    return json.loads(target.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True, help="Read-only ROM path for Tile16 verification")
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG_PATH, help="Catalog JSON path")
    parser.add_argument("--generate", action="store_true", help="Generate/refresh catalog JSON from spec + ROM")
    parser.add_argument("--verify", action="store_true", help="Verify catalog JSON against ROM")
    parser.add_argument("--out", type=Path, help="Output path when using --generate (defaults to --catalog)")
    args = parser.parse_args(argv)

    if not args.generate and not args.verify:
        parser.error("Specify --generate and/or --verify")
    if not args.rom.is_file():
        parser.error(f"ROM not found: {args.rom}")

    if args.generate:
        cat = build_verified_catalog(args.rom)
        out_path = args.out or args.catalog
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(cat, indent=2) + "\n", encoding="utf-8")
        print(
            f"Generated {out_path}: {len(cat['biomes'])} biomes, "
            f"{len(cat['stamps'])} stamps, {len(cat['tile_metadata'])} ROM-verified Tile16s"
        )

    if args.verify:
        cat_path = (args.out or args.catalog) if args.generate else args.catalog
        cat = load_catalog(cat_path)
        errs = verify_catalog_against_rom(cat, args.rom)
        if errs:
            print(f"FAIL: {len(errs)} catalog verification error(s):", file=sys.stderr)
            for e in errs:
                print(f"  - {e}", file=sys.stderr)
            return 1
        print(
            f"PASS: {cat_path} verified against {args.rom.name} "
            f"({len(cat['tile_metadata'])} Tile16s, {len(cat['stamps'])} stamps, 0 errors)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
