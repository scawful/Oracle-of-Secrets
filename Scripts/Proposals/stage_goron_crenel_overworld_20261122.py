#!/usr/bin/env python3
"""Reversible Staging Script: Mt. Crenel Cliffs, Goron Desert/Village & Shrine of Power OW.

Stages the 2026-11-22 Super Swarm redesign onto a PRIVATE copy of live project ROM
`7338991e` (NEVER writes to live `.yazeproj/rom`, `Roms/`, `DevBuilds/`, `master`,
or Bank `$63`).

Scope:
  1. LW `$36/$37/$3E/$3F` (Mt. Crenel Approach, Amphitheater Goron Village,
     D6 Mines Forecourt, Garo Ruined Desert Dojo Terrace):
     - Option D1 pure Mt. Crenel sandstone NW `$36` (ZERO green Kalyxo grass/trees)
       with tightened canyon waterfall basin (`v1`) or softer oasis gorge (`v2`).
     - `.MosaicTable` canyon seams on `$35<->$36` and `$3D<->$3E` via `z3ed overworld-set-mosaic`.
     - Amphitheater Goron Village Plaza (`$3E`) + thinned track spam + wide lanes.
     - Garo Ruined Desert Dojo Terrace (`$3F`, `(47,44)`, open blink box `x=43..49, y=42..48`,
       centered south stairs) + Phase 2 (night) parity for `$57` Garo & `$F2` Foreman.
     - Closed seams (`$2F<->$37`, `$35<->$36`, `$3D<->$3E`, `$37<->$B0`, `$3F<->$B8`)
       and resolved `CURV-002`, `CURV-004`, `INT-002`, `LANE-001` warnings.
  2. SW `$B0/$B1/$B8/$B9` (+ `$B2/$BA` seam edges) — V2 Grand Caldera Polish:
     - Preserves all 4 Shrine of Power entrances (`0x0B->$83`, `0x09->$84` War-Mask
       `$F9` Row 5 gold, `0x05->$86`, `0x03->$76`) at exact W->E / B1->F1 elevations.
     - Embeds `0x0B (7,17)` into a real stepped western canyon cliff bastion.
     - Replaces neon-green-striped `0xF83..0xF86` lava borders with clean dark basalt
       volcanic cliff banks (`0x539`/`0x53E`/`0x0C7`/`0x0C8`).
     - Repairs BOTH broken bridges (East Caldera Bridge `786` choke + South Lava Bridge
       `2B8` hole) for full loop traversal.
     - Sculpts 5 varied, terrain-integrated Rock Meat (`0x52`) hiding spots — ALL
       BFS-verified reachable with basic Power Glove ONLY, loaded in BOTH Phase 1 (Day)
       AND Phase 2 (Night) with `$B0/$B1/$B8/$B9` `sprGfx=0x19` (Sheet `$8B` Rock Sirloin).
     - Closes `$37<->$B0`, `$3F<->$B8`, `$B1<->$B2`, `$B9<->$BA` seams and aligns
       `$B0/$B1 y=0` cleanly with `@deku-village-npcs`'s `$A8/$A9` pass (`$B1 lx=12..15`).

Variants:
  --variant v1  (Recommended Pick) Pure Mt. Crenel sandstone NW `$36` + NE Volcanic Mesa
                Obelisk Terrace `(48,13)` on `$B1`.
  --variant v2  (Alternative) Softer Crenel Oasis Gorge basin on `$36` + NE Obsidian
                Lava Promontory `(52,15)` jutting into `$B1`'s eastern lava gulf.
"""
from __future__ import annotations

import argparse
from collections import deque
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from typing import Any

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Generate", "Scripts/Tools", "Scripts/Overworld"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import build_mt_crenel_ow_art as mc_art  # noqa: E402
import check_overworld_seams as cos  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import scene_intent_common as sic  # noqa: E402

_PROPOSALS_DIR = str(ROOT / "Scripts/Proposals")
if _PROPOSALS_DIR not in sys.path:
    sys.path.insert(0, _PROPOSALS_DIR)
import apply_lane_b_deku_swamp_20261121 as _lane_b  # noqa: E402

EXPECTED_BASE_SHA256 = "7338991eab87282ade989dbfa6eb64ed240fd41c2b175735c9fecb3a61061b58"

# Protected ROM ranges that MUST stay 100% byte-identical (RETRO Change I):
# - Bank $62 (0x310000..0x317FFF): ASM-owned (minish_shrine_pots.asm + ship_c3_somaria_chest.asm)
# - Bank $63 (0x318000..0x31FFFF): ASM-owned (kits.asm + wall_profiles.asm)
# - Bank $5C high tail (0x2E7000..0x2E7FFF): @deku-village-npcs Sheet $2B slot
BANK_62_START_PC = 0x310000
BANK_62_END_PC = 0x318000
BANK_63_START_PC = 0x318000
BANK_63_END_PC = 0x320000
BANK_5C_DEKU_START_PC = 0x2E7000
BANK_5C_DEKU_END_PC = 0x2E8000

VANILLA_WOOD_LADDERS = frozenset({0x184, 0x185, 0x17E})
VANILLA_SOLID_CLIFFS = frozenset({0x158, 0x0C9, 0x0CB, 0x345, 0x0E3, 0x0C7, 0x0C8, 0x31A, 0x0CA, 0x0DB})
VANILLA_BROWN_CAVES = frozenset({0x0DF, 0x0E0, 0x223, 0x205})

# Locked Pass 4 Wolf Mask Dig Spots (1:1 synced with Masks/wolf_mask.asm WolfDig_CacheTable!)
# All 4 live in Link-only obstacle alcoves (keeping the 5 core Rock Meat pieces Glove-only!)
WOLF_DIG_SPOTS: list[dict[str, Any]] = [
    {"name": "Mt. Crenel NW Vine Overlook", "parent": 0x36, "gx": 21, "gy": 5,
     "flag": 0x02, "item": 0x36, "reward": "20 Rupees"},
    {"name": "Garo Desert East Switchback Ruin", "parent": 0x36, "gx": 57, "gy": 36,
     "flag": 0x04, "item": 0x41, "reward": "50 Rupees"},
    {"name": "Caldera NW Ridge Alcove", "parent": 0xB0, "gx": 9, "gy": 1,
     "flag": 0x08, "item": 0x31, "reward": "10 Bombs"},
    {"name": "Caldera SE Volcanic Shore Ruin", "parent": 0xB0, "gx": 50, "gy": 55,
     "flag": 0x10, "item": 0x40, "reward": "100 Rupees"},
]

# All green Kalyxo grass / tree Tile16 IDs purged from NW $36/$37 under Option D1
GREEN_GRASS_TILES = frozenset({
    0x034, 0x37E, 0x0E1, 0x0E2, 0x03A, 0x169, 0xC81, 0xC7B, 0xC7D, 0xD1A,
    0x37D, 0x382, 0x383, 0x384, 0x6E5, 0x6E8, 0x6EF, 0x09E, 0x0A0, 0x0A3,
    0x0A4, 0x0A5, 0x0A6, 0x0AC, 0x0C6, 0x09F, 0x241, 0x218, 0x036, 0x1C2,
    # Green Kalyxo tree canopy / trunk Tile16s
    0x014, 0x015, 0x01C, 0x01D, 0x04E, 0x04F, 0x076, 0x089, 0x095, 0x09A,
    0x09B, 0x09C, 0x0A8, 0x0B0, 0x0D9, 0x0F1,
})

# Full Pass 3 Boundary Mosaic Segmentation (Graveyard/Church pattern — symmetric on parents & child quadrants!)
# Valid bits (Overworld/ZSCustomOverworld.asm .MosaicTable): .... udlr (0x08=Up, 0x04=Down, 0x02=Left, 0x01=Right)
# Note: LW Col 7 ($37/$3F) <-> SW Col 0 ($B0/$B8) already triggers unconditional cross-world mosaic in ASM.
MOSAIC_STAGE_RULES: dict[int, tuple[int, str]] = {
    0x2E: (0x04, "South ($2E -> $36 north Mt. Crenel biome mosaic)"),
    0x2F: (0x04, "South ($2F -> $37 north Mt. Crenel biome mosaic)"),
    0x35: (0x01, "East ($35 -> $36 Option D1 wooden bridge-out canyon mosaic)"),
    0x36: (0x08 | 0x02, "North+West ($36 parent -> $2E/$2F & $35/$3D biome boundary mosaic)"),
    0x37: (0x08, "North ($37 -> $2F north Mt. Crenel boundary mosaic parity)"),
    0x3D: (0x01, "East ($3D -> $3E west desert cliff biome mosaic)"),
    0x3E: (0x02, "West ($3E -> $3D west desert cliff biome mosaic parity)"),
    0xA8: (0x04, "South ($A8 parent -> $B0/$B1 Deku Swamp to Caldera mosaic)"),
    0xA9: (0x04, "South ($A9 -> $B1 Deku Swamp to Caldera mosaic parity)"),
    0xB0: (0x08 | 0x01, "North+East ($B0 parent -> $A8/$A9 & $B2/$BA Caldera boundary mosaic)"),
    0xB1: (0x08 | 0x01, "North+East ($B1 -> $A9 & $B2 Caldera boundary mosaic parity)"),
    0xB2: (0x02, "West ($B2 -> $B1 Lyra Sea to Caldera mosaic)"),
    0xB9: (0x01, "East ($B9 -> $BA Caldera to Gate 3 headland mosaic parity)"),
    0xBA: (0x02, "West ($BA -> $B9 Gate 3 headland to Caldera mosaic)"),
}

# Protected legacy/Graveyard/TileType ranges (0 B diff guaranteed!)
PC_TILETYPE_START = 0x071459
PC_TILETYPE_END = 0x071659

# Locked shared coordinates (synced on board #17)
ROCK_MEAT_SPOTS_V1: list[dict[str, Any]] = [
    {"index": 0, "name": "NW Crenel Ridge Overlook", "map": "0xB0", "x": 6, "y": 6,
     "hook": "High stepped NW mesa overlook reached via stairs (12..14,4..7) + Glove boulder gate"},
    {"index": 1, "name": "Hidden North Fissure Alcove", "map": "0xB0", "x": 20, "y": 9,
     "hook": "Volcanic fissure recess under North cliff face, guarded by Glove boulder (20,11)"},
    {"index": 2, "name": "NE Volcanic Mesa Obelisk Terrace", "map": "0xB1", "x": 48, "y": 13,
     "hook": "Elevated sandstone mesa east of Deku pass, climbed via rock stairs (47..49,15..17)"},
    {"index": 3, "name": "SW Canyon Town Mining Alcove", "map": "0xB8", "x": 5, "y": 45,
     "hook": "Tucked mining alcove off west Canyon Town spur behind Glove boulder (7,45)"},
    {"index": 4, "name": "SE Lava-Rimmed Caldera Ruin Overlook", "map": "0xB9", "x": 45, "y": 54,
     "hook": "Twin-pillar sandstone ruin overlooking the southern lava sea via repaired bridges"},
]

ROCK_MEAT_SPOTS_V2: list[dict[str, Any]] = [
    ROCK_MEAT_SPOTS_V1[0],
    ROCK_MEAT_SPOTS_V1[1],
    {"index": 2, "name": "NE Obsidian Lava Promontory", "map": "0xB1", "x": 52, "y": 15,
     "hook": "Volcanic promontory jutting into eastern lava gulf across stepped basalt bridge"},
    ROCK_MEAT_SPOTS_V1[3],
    ROCK_MEAT_SPOTS_V1[4],
]

GORON_NPC_CLEARINGS: dict[str, list[dict[str, Any]]] = {
    "0x36": [
        {"role": "Mine Foreman (Rock Meat Keeper, $F2 Sub 0)", "x": 16, "y": 34},
        {"role": "NW Mt. Crenel Entry Greeter", "x": 12, "y": 13},
        {"role": "NE Switchback Mesa Scout", "x": 44, "y": 21},
        {"role": "Amphitheater Village Elder", "x": 13, "y": 39},
        {"role": "Amphitheater Punching Trainer", "x": 19, "y": 39},
        {"role": "Amphitheater Young Goron", "x": 15, "y": 44},
        {"role": "Amphitheater Curled Boulder Goron", "x": 21, "y": 45},
        {"role": "Desert Garo-Rumor Goron (West Bridge)", "x": 26, "y": 44},
        {"role": "Desert Garo-Rumor Goron (East Bank Alt)", "x": 36, "y": 44},
        {"role": "Garo Desert Watchman ($57)", "x": 47, "y": 44},
    ],
    "0xB0": [
        {"role": "West Shrine Terrace Scout (hints #1/#2)", "x": 11, "y": 18},
        {"role": "NE Highway Connoisseur (hints #3)", "x": 41, "y": 19},
        {"role": "Canyon Town Elder", "x": 11, "y": 36},
        {"role": "Canyon Town Villager", "x": 16, "y": 36},
        {"role": "Canyon Town Curled Boulder Goron", "x": 8, "y": 40},
        {"role": "SE Coast Scout (hints #4/#5)", "x": 38, "y": 40},
    ],
}

# Protected Shrine of Power & LW entrances (never overwrite or block approach)
PROTECTED_ENTRANCES_B0 = [
    ("0x09 -> $84 (B1 Main War-Mask Front)", 21, 21),
    ("0x0B -> $83 (B1 West Canyon Wall)", 7, 17),
    ("0x05 -> $86 (F1 North Wall West)", 29, 4),
    ("0x03 -> $76 (F1 North Wall East)", 32, 4),
]
PROTECTED_ENTRANCES_36 = [
    ("0x27 -> $98 (D6 Goron Mines Main)", 16, 29),
    ("0x1B -> $ED (West Cliff Cave)", 2, 28),
    ("0x5E -> $115 (Upper North Cave)", 19, 3),
    ("0x5F -> $10D (SW Desert Cave)", 7, 49),
]


def validate_safe_write_target(target: Path) -> None:
    """Strictly forbid writing inside live .yazeproj/, Roms/, DevBuilds/, or git tree."""
    resolved = target.resolve()
    parts_lower = [p.lower() for p in resolved.parts]
    if any(p.endswith(".yazeproj") for p in parts_lower):
        raise RuntimeError(f"Refusing to write inside live .yazeproj directory: {resolved}")
    if "roms" in parts_lower or "devbuilds" in parts_lower:
        raise RuntimeError(f"Refusing to write inside Roms/ or DevBuilds/: {resolved}")
    try:
        resolved.relative_to(ROOT.resolve())
        raise RuntimeError(f"Refusing to write staged artifacts inside git tree {ROOT}: {resolved}")
    except ValueError:
        pass


def _stitch_area(ctx: cos.OverworldContext, maps: tuple[int, int, int, int]) -> list[list[int]]:
    grid = [[0] * 64 for _ in range(64)]
    for idx, mid in enumerate(maps):
        ox = (idx % 2) * 32
        oy = (idx // 2) * 32
        sg = ctx.screen_grid(mid)
        for y in range(32):
            for x in range(32):
                grid[oy + y][ox + x] = sg[y][x]
    return grid


def _set_rect(grid: list[list[int]], xs, ys, tid: int) -> None:
    for y in ys:
        for x in xs:
            grid[y][x] = tid


def _place_vine_column(grid: list[list[int]], x: int, y_top: int, y_bot: int, *, grass: bool = False) -> None:
    """Stamp a V2 ground-rooted vine column (Top A grass or Top B bare rock -> Mid -> Rooted Base)."""
    assert y_bot - y_top >= 2
    grid[y_top][x] = mc_art.T16_VINE_TOP_GRASS if grass else mc_art.T16_VINE_TOP_ROCK
    for y in range(y_top + 1, y_bot):
        grid[y][x] = mc_art.T16_VINE_MID
    grid[y_bot][x] = mc_art.T16_VINE_BASE


def _place_climb_wall(grid: list[list[int]], xs, y_top: int, y_bot: int) -> None:
    """Stamp a Minish Cap dotted climbable terracotta rock wall (native OverworldTileTypes $22)."""
    assert y_bot - y_top >= 2
    for x in xs:
        grid[y_top][x] = mc_art.T16_MC_CLIMB_TOP
        for y in range(y_top + 1, y_bot):
            grid[y][x] = mc_art.T16_MC_CLIMB_MID
        grid[y_bot][x] = mc_art.T16_MC_CLIMB_BOT


def _reskin_mt_crenel_cliffs_and_ladders(
    grid: list[list[int]],
    *,
    protected_coords: set[tuple[int, int]] | None = None,
) -> None:
    """Upgrade vanilla olive cliffs & wooden ladders into packed Mt. Crenel 3BPP art.

    Preserves 100% of seam collision classes:
      - Only rewrites full-solid vanilla cliff tiles (`VANILLA_SOLID_CLIFFS`) into full-solid
        Mt. Crenel terracotta cliffs (`T16_MC_CLIFF_*`, Row 2R).
      - Replaces ALL vanilla wooden ladders (`0x184/0x17E/0x185`) with faceted sandstone
        mountain steps (`T16_MC_STEP_L/M/R`, Row 5R, `tt=0x00` walkable).
      - Never mutates half-walkable ledges (`0x16B`, `0x539`, `0x53E`, `0x303`), doors, bridges,
        or protected coordinates.
    """
    prot = protected_coords or set()
    snap = [row[:] for row in grid]

    # 1. Context-aware Mt. Crenel Crimson/Terracotta Cliff Auto-Tiler
    #    Keep outer-border seam rows/cols (0, 63) solid-identical; skip x==0/63 & y==0/63 ONLY if
    #    a tile wasn't already full-solid (every tile in VANILLA_SOLID_CLIFFS IS full-solid!).
    def is_cliff(x: int, y: int) -> bool:
        if not (0 <= x < 64 and 0 <= y < 64):
            return True
        return snap[y][x] in VANILLA_SOLID_CLIFFS

    # Precompute vertical run depth from top of each cliff column so multi-row walls alternate
    # TOP -> FACE -> SHELF -> BOT cleanly!
    top_dist = [[0] * 64 for _ in range(64)]
    for x in range(64):
        d = 0
        for y in range(64):
            if snap[y][x] in VANILLA_SOLID_CLIFFS:
                top_dist[y][x] = d
                d += 1
            else:
                d = 0

    for y in range(64):
        for x in range(64):
            if (x, y) in prot:
                continue
            orig = snap[y][x]
            if orig not in VANILLA_SOLID_CLIFFS:
                continue
            # Preserve exact map-edge tiles on outer world borders where neighbor maps expect
            # specific directional edges, EXCEPT clearly interior-facing solid walls.
            up = is_cliff(x, y - 1) if y > 0 else (orig != 0x31A)
            dn = is_cliff(x, y + 1) if y < 63 else True
            lt = is_cliff(x - 1, y) if x > 0 else True
            rt = is_cliff(x + 1, y) if x < 63 else True

            if orig == 0x31A and not up and not dn:
                grid[y][x] = mc_art.T16_MC_CLIFF_NRIM
            elif not up and dn:
                if not lt and rt:
                    grid[y][x] = mc_art.T16_MC_CLIFF_NW
                elif lt and not rt:
                    grid[y][x] = mc_art.T16_MC_CLIFF_NE
                else:
                    grid[y][x] = mc_art.T16_MC_CLIFF_TOP
            elif up and not dn:
                if not lt and rt:
                    grid[y][x] = mc_art.T16_MC_CLIFF_SW
                elif lt and not rt:
                    grid[y][x] = mc_art.T16_MC_CLIFF_SE
                else:
                    grid[y][x] = mc_art.T16_MC_CLIFF_BOT
            elif up and dn:
                if not lt and rt:
                    grid[y][x] = mc_art.T16_MC_CLIFF_SIDEW
                elif lt and not rt:
                    grid[y][x] = mc_art.T16_MC_CLIFF_SIDEE
                else:
                    # Rich Minish Cap geology: alternate striated face & ochre mid-strata shelf!
                    grid[y][x] = (
                        mc_art.T16_MC_CLIFF_SHELF
                        if (top_dist[y][x] % 3 == 2)
                        else mc_art.T16_MC_CLIFF_FACE
                    )
            else:
                # 1-row isolated ridge
                if orig == 0x0C7:
                    grid[y][x] = mc_art.T16_MC_CLIFF_SIDEW
                elif orig == 0x0C8:
                    grid[y][x] = mc_art.T16_MC_CLIFF_SIDEE
                elif orig in (0x345, 0x0E3):
                    grid[y][x] = mc_art.T16_MC_CLIFF_BOT
                else:
                    grid[y][x] = mc_art.T16_MC_CLIFF_TOP

    # 2. Replace ALL vanilla wooden ladders (0x184/0x17E/0x185) with faceted sandstone steps!
    for y in range(64):
        for x in range(64):
            t = snap[y][x]
            if t == 0x184:
                grid[y][x] = mc_art.T16_MC_STEP_L
            elif t == 0x17E:
                grid[y][x] = mc_art.T16_MC_STEP_M
            elif t == 0x185:
                grid[y][x] = mc_art.T16_MC_STEP_R


def _straighten_b0_lava_channels(grid: list[list[int]], variant: str) -> None:
    """Pass 4: Eliminate jagged diagonal staircase bends in SW $B0/$B1/$B8/$B9 lava!

    Carves bold, straight horizontal & vertical volcanic lava channels paired with crisp
    90-degree basalt headlands, preserving ALL 4 Shrine entrances, ALL 5 Rock Meat spots,
    ALL 6 NPC clearings, BOTH repaired bridges, and outer map seams.
    """
    LAVA_SET = {0xF80, 0xF81, 0xF82, 0xF83, 0xF84, 0xF85, 0xF86, 0xF87, 0xF88,
                mc_art.T16_LAVA_OTL, mc_art.T16_LAVA_OTR, mc_art.T16_LAVA_OBL, mc_art.T16_LAVA_OBR}

    # 1. Straight West Shrine Moat (x=14..16, y=14..25) + Straight North Shrine Canal (y=13..15, x=14..27)
    #    First clear crooked west-moat diagonals (x=13..18, y=13..26) back to clean ground 0x9C1
    for y in range(13, 27):
        for x in range(13, 19):
            if grid[y][x] in LAVA_SET or (x == 17 and y in (13, 14, 15, 25, 26)):
                grid[y][x] = 0x9C1
    # Clean crisp sandstone strip at x=12..13, y=18..24 beside West Wing 0x0B & NPC (11,18)
    for y in range(18, 25):
        for x in (12, 13):
            if grid[y][x] in LAVA_SET or grid[y][x] in (0x539, 0x53E):
                grid[y][x] = 0x9C1
    grid[18][13] = 0x9C1  # remove lone leftover cliff sliver floating beside straight West Moat!
    # Stamp razor-straight West Shrine Moat (x=14..16, y=13..25) & straight North Canal (y=13..15, x=14..27)
    _set_rect(grid, range(14, 17), range(13, 26), 0xF80)
    _set_rect(grid, range(14, 28), range(13, 16), 0xF80)
    # Clean Shrine island west basalt edge (x=17, y=16..24 -> 0x53E walkable right / solid left; x=18 -> 0x152/53E!)
    for y in range(16, 25):
        grid[y][17] = 0x9C1 if y >= 23 else 0x53E
    # Open wide walkable approach plaza south of Shrine steps (x=14..25, y=26..28)
    _set_rect(grid, range(14, 24), range(26, 29), 0x9C1)

    # 2. Straight Central Shrine-East Lava Canal + Straight Cross-Channel to East Caldera Bridge!
    #    Clear diagonal stair-step blob in (x=25..42, y=18..36) excluding East Bridge (x=37..42, y=24..27)
    for y in range(18, 37):
        for x in range(25, 43):
            if 24 <= y <= 27 and 37 <= x <= 42:
                continue  # keep repaired East Caldera Bridge intact!
            if y >= 29 and x <= 37:
                continue  # keep Canyon/Mid cliff wall & steps intact!
            if grid[y][x] in LAVA_SET or grid[y][x] in (0x539, 0x53E):
                grid[y][x] = 0x9C1
    # Carve razor-straight East Shrine vertical moat (x=26..28, y=13..26) + straight horizontal cross-channel
    # (y=20..22, x=26..41) + straight East Caldera Bridge channel (x=38..41, y=20..37, passing right under bridge!)
    # Keeping y=17..19 open walkable sandstone so NE Highway Connoisseur (41,19) stands cleanly above the lava lip!
    _set_rect(grid, range(26, 29), range(13, 27), 0xF80)
    _set_rect(grid, range(26, 42), range(20, 23), 0xF80)
    for y in range(20, 38):
        if 24 <= y <= 27:
            continue  # wooden bridge spans over x=38..41 at y=24..27!
        for x in range(38, 42):
            grid[y][x] = 0xF80
    # Restore crisp walkable landing west of East Bridge (x=29..37, y=23..28) & north of cross-channel (x=29..43, y=17..19)
    _set_rect(grid, range(29, 37), range(23, 27), 0x9C1)
    _set_rect(grid, range(29, 44), range(17, 20), 0x9C1)
    # Keep straight north feeder (x=24..27, y=1..13) aligned cleanly at x=24..27
    _set_rect(grid, range(24, 28), range(8, 14), 0xF80)
    # Keep clean basalt wall at x=25, y=16..24 east of Cave of Flames portal (x=19..24)
    for y in range(16, 24):
        grid[y][25] = 0x539

    # 3. Straight SE Mid-East Lava Basin (x=38..58, y=34..37) + Straight East Gulf Embankment (x=51..58, y=21..39)
    #    Clear diagonal stair-step teeth in (x=48..55, y=18..40) first
    for y in range(18, 41):
        for x in range(47, 55):
            if y >= 29 and y <= 32 and x <= 50:
                continue  # keep East Caldera Vertical Cliff Obstacle Wall (x=45..50, y=29..32)
            if variant == "v2" and 11 <= y <= 19 and 48 <= x <= 55:
                continue  # keep v2 Obsidian Promontory
            if grid[y][x] in LAVA_SET or grid[y][x] in (0x539, 0x53E):
                grid[y][x] = 0x9C1
    # Straight vertical East Gulf channel x=54..58 (y=10..20 in v1) and x=51..58 (y=21..39)
    if variant == "v1":
        _set_rect(grid, range(54, 59), range(10, 21), 0xF80)
        # Ensure crisp 1-tile sandstone walkway at x=53, y=10..20 between NE Mesa (45..52) and East Gulf (54..58)
        for y in range(10, 21):
            if grid[y][53] in LAVA_SET:
                grid[y][53] = 0x9C1
    _set_rect(grid, range(51, 59), range(21, 40), 0xF80)
    # Straight horizontal SE basin connecting East Caldera channel (x=38..41) -> East Gulf (x=51..58) at y=34..37!
    _set_rect(grid, range(38, 59), range(34, 38), 0xF80)
    # Clean continuous walkable terrace south of SE basin (y=38..40, x=36..54) eliminating LANE-002 enclosed pocket
    # at x=48..54 and straightening the East Gulf southern shore at y=39 (no diagonal lava tail at y=40..43!)
    _set_rect(grid, range(36, 51), range(38, 41), 0x9C1)
    _set_rect(grid, range(51, 55), range(40, 41), 0x9C1)
    for x in range(55, 59):
        grid[40][x] = 0x158
        grid[41][x] = 0x0C9
        grid[42][x] = 0x0C9
        grid[43][x] = 0x0C9

    # 4. Straight L-Turn South Lava Canyon ($B8):
    #    Clear crooked diagonal S-curve (x=13..27, y=35..56) excluding South Lava Bridge (x=16..24, y=43..46)!
    for y in range(35, 57):
        for x in range(13, 28):
            if 43 <= y <= 46 and 16 <= x <= 24:
                continue  # keep repaired South Lava Bridge intact!
            if grid[y][x] in LAVA_SET or grid[y][x] in (0x539, 0x53E):
                grid[y][x] = 0x9C1
    # Carve razor-straight vertical upper south channel (x=24..27, y=27..38) ->
    # straight 90-degree horizontal bend (y=37..39, x=18..27) ->
    # razor-straight vertical South Lava Gorge (x=18..22, y=38..56, passing cleanly beneath South Lava Bridge!)
    _set_rect(grid, range(24, 28), range(27, 39), 0xF80)
    _set_rect(grid, range(18, 28), range(37, 40), 0xF80)
    for y in range(38, 57):
        if 43 <= y <= 46:
            continue  # wooden bridge spans over x=18..22 at y=43..46!
        for x in range(18, 23):
            grid[y][x] = 0xF80
    # Align south volcanic lavafall cleanly with straight South Lava Gorge (x=18..22, y=57..63)
    # and seal the old displaced x=15..17 lavafall cleanly into the south crimson mountain rim!
    for x in range(15, 18):
        grid[57][x] = 0x158
        for y in range(58, 62):
            grid[y][x] = 0x0C9
        grid[62][x] = 0x345
        grid[63][x] = 0x158
    for x in range(18, 23):
        for y in range(57, 61):
            grid[y][x] = 0x313  # pouring volcanic lavafall!
        grid[61][x] = 0x2D6     # molten splash foam
        grid[62][x] = 0x2C4     # southern lava sea
        grid[63][x] = 0x2C4


def _apply_sunken_volcanic_lava_shores(
    grid: list[list[int]],
    base_grid: list[list[int]],
    *,
    protected_coords: set[tuple[int, int]] | None = None,
) -> None:
    """Auto-tile ALL 3/4 sunken obsidian+ember volcanic lava shores ($F81..$F88 + $FDB/$FDC/$ECC/$ECD).

    Operates cleanly across the full lava mask (including Pass 4 straightened channels),
    never overwriting wooden bridges, outer map seams, or protected cells.
    """
    prot = protected_coords or set()
    ALL_LAVA = frozenset({
        0xF80, 0xF81, 0xF82, 0xF83, 0xF84, 0xF85, 0xF86, 0xF87, 0xF88,
        mc_art.T16_LAVA_OTL, mc_art.T16_LAVA_OTR, mc_art.T16_LAVA_OBL, mc_art.T16_LAVA_OBR,
    })
    FLOW_TILES = frozenset({0xA4A, 0xA4B, 0xA43, 0x313, 0x2D6, 0x2C4})

    snap = [row[:] for row in grid]
    lava_mask = [[False] * 64 for _ in range(64)]
    for y in range(64):
        for x in range(64):
            if snap[y][x] in ALL_LAVA:
                lava_mask[y][x] = True

    def is_land(x: int, y: int) -> bool:
        if not (0 <= x < 64 and 0 <= y < 64):
            return False
        if lava_mask[y][x]:
            return False
        if snap[y][x] in FLOW_TILES:
            return False  # lava flows smoothly beneath wooden bridge decks & into lavafalls!
        return True

    for y in range(1, 63):
        for x in range(1, 63):
            if (x, y) in prot or not lava_mask[y][x]:
                continue
            ln = is_land(x, y - 1)
            ls = is_land(x, y + 1)
            lw = is_land(x - 1, y)
            le = is_land(x + 1, y)

            if ln and lw and not ls and not le:
                grid[y][x] = mc_art.T16_LAVA_TL
            elif ln and le and not ls and not lw:
                grid[y][x] = mc_art.T16_LAVA_TR
            elif ls and lw and not ln and not le:
                grid[y][x] = mc_art.T16_LAVA_BL
            elif ls and le and not ln and not lw:
                grid[y][x] = mc_art.T16_LAVA_BR
            elif ln and not ls:
                grid[y][x] = mc_art.T16_LAVA_N
            elif ls and not ln:
                grid[y][x] = mc_art.T16_LAVA_S
            elif lw and not le:
                grid[y][x] = mc_art.T16_LAVA_W
            elif le and not lw:
                grid[y][x] = mc_art.T16_LAVA_E
            elif not (ln or ls or lw or le):
                # Check diagonal land for convex volcanic island headlands!
                lse = is_land(x + 1, y + 1)
                lsw = is_land(x - 1, y + 1)
                lne = is_land(x + 1, y - 1)
                lnw = is_land(x - 1, y - 1)
                if lse and not lsw and not lne and not lnw:
                    grid[y][x] = mc_art.T16_LAVA_OTL
                elif lsw and not lse and not lne and not lnw:
                    grid[y][x] = mc_art.T16_LAVA_OTR
                elif lne and not lse and not lsw and not lnw:
                    grid[y][x] = mc_art.T16_LAVA_OBL
                elif lnw and not lse and not lsw and not lne:
                    grid[y][x] = mc_art.T16_LAVA_OBR
                else:
                    grid[y][x] = 0xF80
            else:
                grid[y][x] = 0xF80


def _build_b0_grid(
    ctx: cos.OverworldContext,
    variant: str,
) -> tuple[list[list[int]], dict[tuple[int, int, int], int]]:
    """Build redesigned 64x64 SW $B0/$B1/$B8/$B9 grid + neighbor seam cells ($B2/$BA)."""
    base = _stitch_area(ctx, (0xB0, 0xB1, 0xB8, 0xB9))
    g = [row[:] for row in base]

    # 1. Replace ALL neon-green-striped 0xF83..0xF86 vertical lava rims with dark basalt rock edges
    #    Choose orientation cleanly based on neighboring walkable vs lava tiles!
    def is_lava(tid: int) -> bool:
        return tid in (0xF80, 0xF81, 0xF82, 0xF87, 0xF88, 0x313, 0x2B8, 0x2C4)

    def is_walk(tid: int) -> bool:
        return tid in (0x9C1, 0x152)

    for y in range(64):
        for x in range(64):
            t = base[y][x]
            if t not in (0xF83, 0xF84, 0xF85, 0xF86):
                continue
            # Preserve solid seam tiles at map outer edges (y=0, x=63)
            if y == 0 or x == 63 or y == 63:
                g[y][x] = 0x0C7 if t in (0xF83, 0xF85) else 0x0C8
                continue
            left_t = base[y][x - 1] if x > 0 else 0x0C9
            right_t = base[y][x + 1] if x < 63 else 0x0C9
            if t == 0xF83:
                # Normally sand on left, lava on right -> 0x539 (wsws: walk left, solid right)
                g[y][x] = 0x539 if is_walk(left_t) and is_lava(right_t) else 0x0C7
            elif t == 0xF84:
                # Normally lava on left, sand on right -> 0x53E (swsw: solid left, walk right)
                g[y][x] = 0x53E if is_lava(left_t) and is_walk(right_t) else 0x0C8
            elif t == 0xF85:
                # NW volcanic rock corner above/left of lava
                g[y][x] = 0x0C7
            elif t == 0xF86:
                # NE volcanic rock corner above/right of lava
                g[y][x] = 0x0C8

    # 2. Repair BOTH broken bridges (wide 2-row walkable decks, ZERO 786 choke, ZERO 2B8 hole!)
    # 2a. East Caldera Bridge ($B1, x=37..42, y=24..27)
    g[24][37] = 0xBE1
    for x in range(38, 42):
        g[24][x] = 0xA4B
    g[24][42] = 0xBE1
    for y in (25, 26):
        g[y][37] = 0x9C1
        for x in range(38, 42):
            g[y][x] = 0xA4A
        g[y][42] = 0x9C1
    g[27][37] = 0xBE1
    for x in range(38, 42):
        g[27][x] = 0xA43
    g[27][42] = 0xBE1
    # Clean lava below bridge south rail
    for x in range(38, 42):
        g[28][x] = 0xF80
    g[28][37] = 0x539
    g[28][42] = 0x53E

    # 2b. South Lava Canyon Bridge ($B8, x=16..24, y=43..46)
    g[43][16] = 0xBE1
    for x in range(17, 24):
        g[43][x] = 0xA4B
    g[43][24] = 0xBE1
    for y in (44, 45):
        g[y][16] = 0x9C1
        for x in range(17, 24):
            g[y][x] = 0xA4A
        g[y][24] = 0x9C1
    g[46][16] = 0xBE1
    for x in range(17, 24):
        g[46][x] = 0xA43
    g[46][24] = 0xBE1
    # Ensure walkable landing both west (x=15) and east (x=25)
    for y in (44, 45):
        g[y][15] = 0x9C1
        g[y][25] = 0x9C1

    # 3. Embed Shrine of Power West Wing Door 0x0B -> $83 at (7,17) into a real stepped
    #    Mt. Crenel western canyon bastion (fixing the "floating arch on flat sand" look!)
    #    Keep exact door tiles FF3/FF4/FF5 at (7..9,16) and FF6/FF7/FF8 at (7..9,17)!
    g[12][9] = 0x152
    g[12][10] = 0x539
    g[13][2] = 0x303
    for x in range(3, 10):
        g[13][x] = 0x303
    g[13][10] = 0x694
    g[14][10] = 0x0C8
    g[15][10] = 0x0C8
    g[16][10] = 0x0C8
    g[17][10] = 0x345
    # Ensure crisp basalt cliff rising behind FF3/FF4/FF5
    for x in range(5, 10):
        g[14][x] = 0x158
    g[15][5] = 0x0C9
    g[15][6] = 0x0C9
    for x in range(7, 10):
        g[15][x] = 0x0C9
    # Keep (7..11, 18..20) open walkable approach & West Terrace NPC clearing (11,18)
    for y in (18, 19):
        for x in range(5, 13):
            g[y][x] = 0x9C1

    # 4. Upper F1 North Shrine Arches (0x05 at (29,4) & 0x03 at (32,4)) plateau framing
    #    Keep exact arch cells (29..34, 3..4) & north cliff wall (29..34, 0..2) untouched!
    g[7][29] = 0x762   # sandstone obelisk west flank
    g[7][34] = 0x762   # sandstone obelisk east flank
    # Fix INT-002 ledge traps on $B0 (17..18, 3 & 5)
    g[3][17] = 0x303
    g[3][18] = 0x303
    g[5][17] = 0x0C9
    g[5][18] = 0x0C9

    # 5. Rock Meat #1 — NW Crenel Ridge Overlook at (6,6) on $B0
    #    Reachable via existing stairs (12..14, 4..7) -> walk west along y=1..2 -> lift Glove boulders!
    #    Sculpt an organic U-shaped stepped volcanic rock bastion (x=2..9, y=3..9) with a cleft entry!
    _set_rect(g, range(4, 9), range(4, 9), 0x152)
    # West rock crag flank (x=2..3, y=3..8)
    g[3][2] = 0x0C7
    g[3][3] = 0x0C9
    g[3][4] = 0x158
    g[3][5] = 0x0C8
    for y in range(4, 9):
        g[y][2] = 0x0C7
        g[y][3] = 0x539
    g[9][2] = 0x345
    g[9][3] = 0x345
    # North cleft entry at (6..7, 3) guarded by 2 Power Glove boulders + east bastion flank (x=8..9)
    g[3][6] = 0x20F    # Basic Power Glove liftable boulder!
    g[3][7] = 0x20F    # Basic Power Glove liftable boulder!
    g[3][8] = 0x0C7
    g[3][9] = 0x0C8
    g[4][9] = 0x53E
    g[5][9] = 0x53E
    # Flanking ruin obelisks framing (6,6) overlook
    g[5][4] = 0x762
    g[5][8] = 0x762
    # Clear walking path from stairs (12..14,4..7) across y=1..2 to (6..7,2)->(6..7,3)
    _set_rect(g, range(5, 15), range(1, 3), 0x152)

    # 6. Rock Meat #2 — Hidden North Fissure Alcove at (20,9) on $B0
    #    Replace dead fake cave hole (21..22, 6..7) with authentic cliff strata
    g[6][21] = 0x0C9
    g[6][22] = 0x0C9
    g[7][20] = 0x345
    g[7][21] = 0x345
    g[7][22] = 0x345
    g[7][23] = 0x345
    # Replace the ugly vertical green-striped pillar at x=17..18, y=8..12 with a sculpted
    # dark basalt dividing rib (x=17..18, y=8..10) creating a dramatic tucked fissure cove!
    for y in range(8, 11):
        g[y][17] = 0x0C7
        g[y][18] = 0x0C8
    g[11][17] = 0x345
    g[11][18] = 0x345
    g[12][17] = 0x9C1
    g[12][18] = 0x9C1
    # Clean fissure cove floor x=19..23, y=8..11
    _set_rect(g, range(19, 24), range(8, 12), 0x9C1)
    # Guard fissure alcove mouth at y=11 with flanking boulders + 1 Glove boulder at (20,11)!
    g[11][19] = 0x76A
    g[11][20] = 0x20F   # Basic Power Glove liftable boulder!
    g[11][21] = 0x76A
    g[11][22] = 0x76A
    g[11][23] = 0x76A
    # Keep (19..23, 12) open walkable corridor along north lava rim
    for x in range(17, 24):
        g[12][x] = 0x9C1

    # 7. Rock Meat #3 — NE $B1 Overlook (V1 = Volcanic Mesa Obelisk Terrace (48,13);
    #                                     V2 = Obsidian Lava Promontory (52,15))
    #    First remove the lonely stray boulder PROP-001 at (39,11)
    g[11][39] = 0x9C1

    if variant == "v1":
        # Sculpt stepped NE Volcanic Mesa Overlook at x=45..52, y=10..17
        # North lip (y=10) — pure dark basalt 0x31A (ZERO green grass fringe!)
        g[10][45] = 0x0C7
        for x in range(46, 52):
            g[10][x] = 0x31A
        g[10][52] = 0x0C8
        # Elevated plateau top (y=11..14, x=46..51)
        _set_rect(g, range(46, 52), range(11, 15), 0x152)
        for y in range(11, 15):
            g[y][45] = 0x53E
            g[y][52] = 0x539
        # South cliff face (y=15..17, x=45..52) with 3-wide stairs carved at x=47..49!
        g[15][45] = 0x0C7
        g[16][45] = 0x0C7
        g[17][45] = 0x345
        g[15][46] = 0x158
        g[16][46] = 0x0C9
        g[17][46] = 0x345
        for y in range(15, 18):
            g[y][47] = 0x184
            g[y][48] = 0x17E
            g[y][49] = 0x185
        g[15][50] = 0x158
        g[16][50] = 0x0C9
        g[17][50] = 0x345
        g[15][51] = 0x158
        g[16][51] = 0x0C9
        g[17][51] = 0x345
        g[15][52] = 0x0C8
        g[16][52] = 0x0C8
        g[17][52] = 0x345
        # Twin sandstone ruin obelisks flanking Rock Meat #3 at (48,13)
        g[12][46] = 0x762
        g[12][50] = 0x762
        # Clear approach below stairs & around NE Highway Camp (41,19)
        _set_rect(g, range(39, 51), range(18, 22), 0x9C1)
    else:
        # Variant 2: NE Obsidian Lava Promontory jutting into eastern lava gulf at (50..54, 13..18)
        _set_rect(g, range(49, 56), range(11, 20), 0xF80)
        for y in range(11, 20):
            g[y][48] = 0xF83
        for x in range(49, 56):
            g[10][x] = 0xF81
        g[10][48] = 0xF85
        # 2-row wide basalt causeway bridge across lava at y=15..16 (x=48..50)
        g[14][48] = 0xBE1
        g[14][49] = 0xA4B
        g[14][50] = 0xBE1
        for y in (15, 16):
            g[y][48] = 0x9C1
            g[y][49] = 0xA4A
            g[y][50] = 0x9C1
        g[17][48] = 0xBE1
        g[17][49] = 0xA43
        g[17][50] = 0xBE1
        # Promontory platform (x=51..54, y=13..17) framed by 3/4 sunken volcanic basalt lips!
        for x in range(51, 55):
            g[12][x] = 0xF82
            g[18][x] = 0xF81
        for y in range(13, 18):
            g[y][55] = 0xF83
        g[12][55] = 0xF87
        g[18][55] = 0xF85
        _set_rect(g, range(51, 55), range(13, 18), 0x152)
        g[13][51] = 0xBE1
        g[13][54] = 0xBE1
        g[17][51] = 0x762
        g[17][54] = 0x762
        _set_rect(g, range(39, 46), range(17, 22), 0x9C1)

    # 8. Rock Meat #4 — SW Canyon Town Tucked Mining Alcove at (5,45) on $B8
    #    Carve out the unreachable dead strip (x=2..6, y=41..48) into a cozy hidden nook!
    #    North wall y=40..42
    for x in range(2, 8):
        g[40][x] = 0x0C9
        g[41][x] = 0x0C9
        g[42][x] = 0x345
    # West rock wall x=2, y=43..48
    for y in range(43, 49):
        g[y][2] = 0x0C7
    # Interior walkable sandstone alcove floor x=3..6, y=43..48
    _set_rect(g, range(3, 7), range(43, 49), 0x9C1)
    # East alcove wall x=7 with 1-tile Power Glove boulder entrance at (7,45)!
    g[43][7] = 0x0C8
    g[44][7] = 0x76A
    g[45][7] = 0x20F   # Basic Power Glove liftable boulder!
    g[46][7] = 0x76A
    g[47][7] = 0x0C8
    g[48][7] = 0x345
    # Ensure walkable mining approach outside alcove & Canyon Town Square clearings
    for y in range(43, 49):
        g[y][8] = 0x9C1
        g[y][9] = 0x9C1
    # Clean Canyon Town Square around (11,36), (16,36), (8,40)
    _set_rect(g, range(10, 19), range(35, 38), 0x9C1)
    _set_rect(g, range(7, 10), range(39, 42), 0x9C1)

    # 9. Rock Meat #5 — SE Lava-Rimmed Caldera Ruin Overlook at (45,54) on $B9
    #    Remove lonely stray boulder PROP-001 at (38,44)
    g[44][38] = 0x9C1
    # Ensure clean ruin floor x=41..49, y=53..58
    _set_rect(g, range(41, 50), range(53, 59), 0x9C1)
    # Twin tall sandstone ruin columns flanking the overlook
    for px in (42, 48):
        g[53][px] = 0xBE1
        g[54][px] = 0xBE2
        g[55][px] = 0xBE0
        g[57][px] = 0x762
    # Clean dark basalt volcanic rim along southern lava sea y=59..61 (removing jagged F85/F86 spikes)
    for x in range(37, 53):
        if g[59][x] in (0x0C7, 0x0C8, 0x539, 0x53E):
            g[59][x] = 0x9C1
    g[59][44] = 0xF81
    g[59][45] = 0xF81
    g[59][46] = 0xF81
    g[60][43] = 0x0C7
    g[60][44] = 0xF80
    g[60][45] = 0xF80
    g[60][46] = 0xF80
    g[60][47] = 0x0C8
    # Keep SE Coast Scout clearing (38,40) wide open
    _set_rect(g, range(36, 41), range(39, 42), 0x9C1)

    # 10. Fix ALL remaining $B0/$B1/$B8/$B9 grammar issues (INT-002, LANE-002)
    #     Use pure dark basalt 0x303 / 0x31A (ZERO green grass fringe on $B0!)
    # $B1 (lx=28..29, ly=14 & 24) -> gx=60..61, gy=14 & 24
    g[14][60] = 0x303
    g[14][61] = 0x303
    g[24][60] = 0x31A
    g[24][61] = 0x31A
    # $B9 (lx=9..13, ly=7 -> gx=41..45, gy=39; lx=14..21, ly=10 -> gx=46..53, gy=42; lx=22..26, ly=13 -> gx=54..58, gy=45)
    for x in range(41, 46):
        g[39][x] = 0x31A
    for x in range(46, 54):
        g[42][x] = 0x31A
    for x in range(54, 59):
        g[45][x] = 0x31A
    # Fix LANE-002 enclosed walkable pocket on $B9 around (lx=10, ly=1 -> gx=42, gy=33)
    # Fill cleanly with solid basalt cliff foot (0x345/0x0C9) instead of floating lava!
    for x in range(41, 46):
        g[33][x] = 0x345
    g[33][41] = 0x0C7

    # 11. Fix ALL seams on $B0/$B1/$B8/$B9 + $B2/$BA neighbor edge cells
    neighbor_cells: dict[tuple[int, int, int], int] = {}

    # 11a. $37 <-> $B0 (x=0 of $B0, y=22..25 -> 0x53E matching $37's cliff edge)
    for y in range(22, 26):
        g[y][0] = 0x53E

    # 11b. $3F <-> $B8 (x=0 of $B8 -> gy=32..63)
    #      Keep rail passes at y=33..34 (ly=1..2) & y=49..50 (ly=17..18) and sand at ly=3..5, 22..24
    g[32 + 13][0] = 0x16B   # matches $3F y=13 0x16B
    g[32 + 14][0] = 0x158   # matches $3F y=14 0x158
    g[32 + 15][0] = 0x158   # matches $3F y=15 0x158
    g[32 + 30][0] = 0x0C9   # matches $3F y=30 solid cliff (we align $3F y=30..31 too!)
    g[32 + 31][0] = 0x158

    # 11c. $B1 <-> $B2 (B1 x=63, y=0..3 vs B2 x=0, y=0..3)
    #      Keep lava at y=0..1 solid on B1 x=63, match B2 x=0 y=0..3 cleanly!
    g[0][63] = 0xF80
    g[1][63] = 0xF82
    g[2][63] = 0x3A6
    g[3][63] = 0x152
    neighbor_cells[(0xB2, 0, 0)] = 0xC80   # solid rock cliff meeting B1 lava rim (no open_sea_cutoff!)
    neighbor_cells[(0xB2, 0, 1)] = 0x0C8
    neighbor_cells[(0xB2, 0, 2)] = 0x3A6
    neighbor_cells[(0xB2, 0, 3)] = 0x152

    # 11d. $B9 <-> $BA (B9 x=63, gy=32..63 vs BA x=0, ly=0..31)
    #      Keep Gate 3 Headland walkable at ly=14..16 (gy=46..48)!
    neighbor_cells[(0xBA, 0, 12)] = 0x0C8  # matches B9 (31,12) 0x0C9 solid
    # Close B9/BA south edge ly=21..27 cleanly (no open_sea_cutoff, no walkable_into_solid)
    g[32 + 21][63] = 0x0C7
    g[32 + 22][63] = 0x0C7
    g[32 + 23][63] = 0x0C7
    g[32 + 24][63] = 0x0C7
    g[32 + 25][63] = 0x0C7
    g[32 + 26][63] = 0x0C7
    g[32 + 27][63] = 0x0C7
    for ly in range(21, 28):
        neighbor_cells[(0xBA, 0, ly)] = 0xC80

    # 11e. $A8/$A9 <-> $B0/$B1 y=0 (locked with @deku-village-npcs #13):
    #      $B0 x=0..22 = 0x152, x=23..27 = solid lava/basalt, x=28 = 0x152, x=29..34 = solid cliff,
    #      $B1 lx=3..11 = 0x152, lx=12..15 (gx=44..47) = 0x9C1 SANDY PASS, lx=16..20 = 0x152, lx=21..31 = solid basalt/lava
    g[0][23] = 0x0C7
    g[0][27] = 0x0C8
    g[0][53] = 0x0C7

    # 12. Pass 4 Cave of Flames 6x5 Portal + Straight Lava Channels + Vertical Climbable Obstacle Course!
    # 12a. Stamp full symmetric 6x5 Cave of Flames Sanctuary Mine Portal at x=19..24, y=17..21 (0x09 -> $84!)
    for ry, row_tids in enumerate(mc_art.COF_PORTAL_GRID_6X5):
        for rx, tid in enumerate(row_tids):
            g[17 + ry][19 + rx] = tid

    # 12b. Replace leftover sealed gray War-Mask walls on $B0/$B8 (x=14..22, y=29..32) with tall vertical
    #      Mt. Crenel crimson cliff obstacle wall (twin dotted climbable walls + center literal MC vine!)
    for y in range(29, 33):
        for x in range(14, 23):
            g[y][x] = 0x158 if y == 29 else (0x345 if y == 32 else 0x0C9)
    # Also clean up Canyon Town north terrace apron (y=33..34, x=14..23) with sandstone paving & twin lantern piers
    for x in range(14, 23):
        g[33][x] = 0x9C1
        g[34][x] = 0x9C1
    g[33][14] = 0xBE1
    g[33][22] = 0xBE1

    # 12c. Straighten ALL jagged diagonal lava bends into bold straight horizontal/vertical volcanic channels!
    _straighten_b0_lava_channels(g, variant)

    prot_b0: set[tuple[int, int]] = set()
    # Protect all 4 Shrine of Power arch footprints (including full 6x5 Cave of Flames Portal x=19..24, y=17..21!)
    for py in (16, 17):
        for px in (7, 8, 9):
            prot_b0.add((px, py))
    for py in range(17, 22):
        for px in range(19, 25):
            prot_b0.add((px, py))
    for py in (3, 4):
        for px in range(29, 35):
            prot_b0.add((px, py))
    # Protect outer map seam rows/cols that carry neighbor-matched half-solid or pass tiles
    for x in range(64):
        prot_b0.add((x, 0))
        prot_b0.add((x, 63))
    for y in range(64):
        prot_b0.add((0, y))
        prot_b0.add((63, y))
    for sp in (ROCK_MEAT_SPOTS_V1 if variant == "v1" else ROCK_MEAT_SPOTS_V2):
        prot_b0.add((sp["x"], sp["y"]))
    for npc in GORON_NPC_CLEARINGS["0xB0"]:
        prot_b0.add((npc["x"], npc["y"]))
    for wd in WOLF_DIG_SPOTS:
        if wd["parent"] == 0xB0:
            prot_b0.add((wd["gx"], wd["gy"]))

    _reskin_mt_crenel_cliffs_and_ladders(g, protected_coords=prot_b0)
    _apply_sunken_volcanic_lava_shores(g, base, protected_coords=prot_b0)

    # Hero Literal 1:1 Capcom Minish Cap Climbing Vines (ZERO green grass bleed, touching y=15 cleanly!)
    _place_vine_column(g, 16, 3, 7, grass=False)    # $B0 NW ridge beside Faceted Steps (12..14,4..7)
    _place_vine_column(g, 18, 29, 32, grass=False)  # $B0/$B8 Center vertical caldera obstacle wall above Canyon Town
    _place_vine_column(g, 46, 29, 32, grass=False)  # $B1 East caldera highway vertical cliff obstacle course

    # Hero Minish Cap Dotted Climbable Terracotta Rock Walls (native OverworldTileTypes $22 — Link-only tiers!)
    _place_climb_wall(g, (15, 16), 29, 32)          # $B0/$B8 Canyon Town west climb wall flanking vine
    _place_climb_wall(g, (20, 21), 29, 32)          # $B0/$B8 Canyon Town east climb wall flanking vine
    _place_climb_wall(g, (48, 49), 29, 32)          # $B1 East caldera climbing wall beside vine

    # Craggy terracotta cave jambs framing bottom doorway row of cliff-cut Shrine West Wing 0x0B (7,17)
    g[17][6] = mc_art.T16_MC_CAVE_L
    g[17][10] = mc_art.T16_MC_CAVE_R

    # Pointy Mt. Crenel volcanic ridge spires strictly on 1-row top-crown bastions (NW Rock Meat #1 ridge)
    for px, py in ((3, 3), (4, 3)):
        if g[py][px] not in (0x152, 0x9C1, 0x20F):
            g[py][px] = mc_art.T16_MC_POINTY

    # Sunlit Mt. Crenel sandstone pebble accents on elevated Rock Meat terraces, Canyon Town & Volcanic Shore
    pebble_b0 = [
        (5, 6), (7, 6), (6, 7), (16, 27), (21, 27), (13, 36), (14, 38), (18, 36),
        (43, 54), (47, 54), (45, 56), (49, 55), (50, 56),
    ]
    if variant == "v1":
        pebble_b0.extend([(47, 13), (49, 13), (48, 12)])
    else:
        pebble_b0.extend([(52, 14), (53, 15), (52, 16)])
    for px, py in pebble_b0:
        if (px, py) not in prot_b0 and g[py][px] in (0x152, 0x9C1):
            g[py][px] = mc_art.T16_MC_SAND_PEB

    # Stamp Pass 4 Link-only Wolf Mask Soft-Ash Dig Spots ($B0 (9,1) 10 Bombs & $B9 (50,55) 100 Rupees!)
    g[1][9] = mc_art.T16_WOLF_DIG_SPOT
    g[55][50] = mc_art.T16_WOLF_DIG_SPOT
    # Ensure open walkable adjacent tiles next to both SW Wolf Dig spots so Link can face & dig cleanly!
    g[1][10] = 0x152
    g[2][9] = 0x152
    g[55][49] = 0x9C1
    g[56][50] = 0x9C1

    return g, neighbor_cells


def _build_35_bridge_lip_grid(ctx: cos.OverworldContext) -> list[list[int]]:
    """Build Option D1 $35 east wooden bridge-out lip (ONLY 12 shared Slot-3 tiles: lx=29..31, ly=12..15).

    Keeps $35's green Kalyxo palette (MainPal 0, AreaPal 0x08) and $47/$48 sheets 100% untouched!
    Shared Slot-3 ($3D) tiles 0xA4B/0xA4A/0xA43 match $36 lx=0..1, ly=12..15 across the mid-bridge mosaic.
    """
    g35 = [row[:] for row in ctx.screen_grid(0x35)]
    for lx in (29, 30, 31):
        g35[12][lx] = 0xA4B  # North wooden bridge rail (ssww)
        g35[13][lx] = 0xA4A  # Walkable wooden bridge deck (wwww)
        g35[14][lx] = 0xA4A  # Walkable wooden bridge deck (wwww)
        g35[15][lx] = 0xA43  # South wooden bridge rail (ssss)
    return g35


def _build_36_grid(ctx: cos.OverworldContext, variant: str) -> list[list[int]]:
    """Build redesigned 64x64 LW $36/$37/$3E/$3F grid."""
    base = _stitch_area(ctx, (0x36, 0x37, 0x3E, 0x3F))
    g = [row[:] for row in base]

    # 1. Option D1 Pure Mt. Crenel NW Transformation (ZERO green Kalyxo grass/trees on $36/$37!)
    for y in range(6, 22):
        for x in range(0, 49):
            if g[y][x] in GREEN_GRASS_TILES:
                g[y][x] = 0x9C1

    # Option D1 West Arrival Wooden Canyon Bridge (lx=0..2, ly=12..15) meeting $35's east bridge-out lip
    # across the mid-bridge mosaic! Uses shared Slot-3 0xA4B/0xA4A/0xA43 + Mt. Crenel stone piers 0xBE1 at x=2.
    for lx in (0, 1):
        g[12][lx] = 0xA4B  # North wooden bridge rail (ssww)
        g[13][lx] = 0xA4A  # Walkable wooden bridge deck (wwww)
        g[14][lx] = 0xA4A  # Walkable wooden bridge deck (wwww)
        g[15][lx] = 0xA43  # South wooden bridge rail (ssss)
    g[12][2] = 0xBE1       # Mt. Crenel north sandstone bridgehead pier
    g[13][2] = 0x9C1       # Walkable sandstone arrival landing
    g[14][2] = 0x9C1       # Walkable sandstone arrival landing
    g[15][2] = 0xBE1       # Mt. Crenel south sandstone bridgehead pier
    # Match $35 (31,16) 0x1C2 (wwss) with pure sandstone rock lip 0x3A6 (wwss) -> 0 seam errors!
    g[16][0] = 0x3A6
    # Fix $35 <-> $36 seam water corner at (0,3) (match $35 (31,3) 0x325 dddd with 0x2CE dsds)
    g[3][0] = 0x2CE

    # Sculpt Mt. Crenel sandstone desert outcrops where the two green Kalyxo trees stood
    # Outcrop 1: NW boulder & cactus formation (x=7..10, y=8..10)
    g[8][8] = 0x669
    g[8][9] = 0x66C
    g[9][8] = 0x66A
    g[9][9] = 0x668
    g[9][10] = 0x766   # desert cactus
    g[10][7] = 0x76A   # framing stone
    # Outcrop 2: Mid-canyon desert cairn & obelisk (x=18..20, y=15..16)
    g[15][18] = 0x669
    g[15][19] = 0x66C
    g[16][18] = 0x66A
    g[16][19] = 0x668
    g[15][20] = 0x762  # sandstone trail obelisk guiding toward central stairs (22..24, 21..26)

    # Clear wide welcoming NW Entry Terrace around (12,13) for Goron Greeter NPC
    _set_rect(g, range(11, 15), range(12, 15), 0x9C1)

    # Sculpt the upper waterfall plunge basin (y=11..14, x=24..40)
    if variant == "v1":
        # Pure Option D1: tighten sprawling horizontal plunge pool to rocky canyon cascade (x=29..34, y=11..13)
        for x in range(24, 29):
            g[11][x] = 0x345
            g[12][x] = 0x9C1
            g[13][x] = 0x9C1
            g[14][x] = 0x9C1
        for x in range(35, 41):
            g[11][x] = 0x345
            g[12][x] = 0x9C1
            g[13][x] = 0x9C1
            g[14][x] = 0x9C1
        # Frame tightened canyon falls basin with volcanic rock banks
        g[12][29] = 0x539
        g[13][29] = 0x539
        g[12][34] = 0x53E
        g[13][34] = 0x53E
        for x in range(30, 34):
            g[12][x] = 0x2C4
            g[13][x] = 0x2C4
            g[14][x] = 0x3A6   # crisp rock lip below plunge basin
        g[14][29] = 0x76A
        g[14][34] = 0x76A
    else:
        # Variant 2 (Crenel Oasis Gorge): slightly wider stepped oasis basin x=27..36 with cacti accents
        for x in (24, 25, 26, 37, 38, 39, 40):
            g[11][x] = 0x345
            g[12][x] = 0x9C1
            g[13][x] = 0x9C1
            g[14][x] = 0x9C1
        g[12][27] = 0x539
        g[13][27] = 0x539
        g[12][36] = 0x53E
        g[13][36] = 0x53E
        for x in range(28, 36):
            g[14][x] = 0x3A6
        g[14][26] = 0x766
        g[14][37] = 0x766

    # Keep Hammer Pegs (0x21B) around upper-north stairs foot (44..48, 12..13) on pure sandstone!
    # (They were already preserved since 0x21B is not in GREEN_GRASS_TILES!)

    # Fix INT-002 on $36 (x=6..13, y=24 AND (5,26): ledges jumping into solid cliff wall!)
    for x in range(6, 21):
        if g[24][x] == 0x16B:
            g[24][x] = 0x303
    g[26][5] = 0x303

    # 2. SW $3E — Fix ALL 24 SEAM-001 errors on $3D <-> $3E + Sculpt Stepped West Canyon Wall
    #    $3D x=31: y=0 is 0xCDE (wwss), y=12 is 0xD26 (wsww -> right half sw), y=1..29 solid, y=30..31 deep water
    g[32 + 0][0] = 0x3A6   # wwss matching $3D (31,0) 0xCDE (wwss)!
    # Step the western canyon wall cleanly along $3E x=0..4, y=3..25 (gy=35..57)
    for ly in range(3, 26):
        gy = 32 + ly
        g[gy][0] = 0x0C9 if ly % 2 == 1 else 0x158
        g[gy][1] = 0x0C9 if ly % 2 == 0 else 0x158
    # Match $3D (31,12) 0xD26 right-half (solid, walkable) with grey cliff cap 0x784 (ssww)!
    g[32 + 12][0] = 0x784
    # Keep clean transition into SW Cave pocket (0x5F at (7,49)) & fix INT-002 at $3E (6,10) = (6,42)
    for x in range(2, 7):
        g[41][x] = 0x0C9
        g[42][x] = 0x0C9
    # Add stepped visual setbacks on west canyon wall (x=2..4)
    for gy in range(35, 41):
        g[gy][2] = 0x0C8
        g[gy][3] = 0x539
    for gy in range(43, 47):
        g[gy][2] = 0x539
    for gy in range(47, 56):
        g[gy][2] = 0x53E
    # Match $3D (31,30) deep water at $3E (0,30) = (0,62)
    g[62][0] = 0x2CD

    # 3. SW $3E — Amphitheater Goron Village Plaza (x=9..25, y=36..48)
    #    Thin redundant interior checkerboard minecart track grid so the village breathes!
    #    Keep D6 Mines Forecourt (16,29..34) & SW Cave track (y=49..50) & river bridge spur (y=33..34)!
    _set_rect(g, range(9, 25), range(36, 48), 0x9C1)
    # Keep crisp vertical rail link from Foreman (16,34) ONLY up to Mines entrance (y=32..35)
    # and clean plaza perimeter framing:
    for px, py in ((11, 37), (22, 37), (11, 46), (22, 46)):
        g[py][px] = 0x762   # sandstone amphitheater lantern/obelisk posts
    # Central Goron boulder hearth / gathering monument at (16..17, 41..42)
    g[41][16] = 0x669
    g[41][17] = 0x66C
    g[42][16] = 0x66A
    g[42][17] = 0x668
    # Keep vertical track on east edge x=25..27 cleared for open promenade to river bridge & Garo-Rumor spot (26,44)!
    _set_rect(g, range(25, 28), range(36, 48), 0x9C1)
    # Cleanly trim dangling vertical track stubs on $3E south line (y=48 & y=51..53 at x=15..17, x=25..27)
    _set_rect(g, range(15, 18), (48, 51, 52, 53), 0x9C1)
    _set_rect(g, range(25, 28), (48, 51, 52, 53), 0x9C1)
    for x in (15, 16, 17, 25, 26, 27):
        g[49][x] = 0x781
        g[50][x] = 0x77C
    # Also trim dangling vertical stubs on $3E far-east x=25..27 y=31..35 below upper mine tunnel?
    # Keep tunnel track (25..27, 31..35) neatly curving into bridge at y=33..34, cap y=35!
    for x in range(25, 28):
        g[35][x] = 0x9C1

    # 4. NE $37 — Fix $2F <-> $37 seam, CURV-002 straight east wall, and thin flat track grid
    # 4a. $2F <-> $37 seam at gx=61..62, y=0 ($37 lx=29..30, y=0)
    g[0][61] = 0x158   # matches $2F (29,31) 0x158
    g[0][62] = 0x53E   # matches $2F (30,31) 0x53E

    # 4b. Break up CURV-002 (20-tile straight east cliff wall at $37 lx=29, ly=1..20 -> gx=61)
    #     Create stepped Mt. Crenel cliff setbacks at y=5..10 and y=14..18!
    for y in range(6, 11):
        g[y][60] = 0x53E
        g[y][61] = 0x152
    g[5][60] = 0x0C7
    g[11][60] = 0x0E3
    for y in range(15, 19):
        g[y][60] = 0x53E
        g[y][61] = 0x152
    g[14][60] = 0x0C7
    g[19][60] = 0x0E3

    # 4c. Thin monotonous checkerboard track grid on $37 (x=38..52, y=18..28) -> Switchback Terrace!
    _set_rect(g, range(38, 53), range(18, 29), 0x9C1)
    # Trim dangling vertical track stubs on $37 below y=29..30 at x=41..43 (keep smooth horizontal track!)
    for x in (41, 42, 43):
        g[29][x] = 0x781
        g[30][x] = 0x77C
        g[31][x] = 0x9C1
        g[32][x] = 0x9C1
    # Add natural Mt. Crenel boulder outcrop & cactus storytelling cluster (keeping (41,21) Geldman & (44,21) 100% clear!)
    g[18][38] = 0x669
    g[18][39] = 0x66C
    g[19][38] = 0x66A
    g[19][39] = 0x668
    g[19][40] = 0x766
    g[24][47] = 0x669
    g[24][48] = 0x66C
    g[25][47] = 0x66A
    g[25][48] = 0x668
    g[23][49] = 0x762
    # Cleanly terminate east tunnel vertical track into y=29..30 horizontal haulage line
    for y in range(18, 29):
        g[y][53] = 0x78A
        g[y][54] = 0x790
        g[y][55] = 0x789

    # 4d. Fix $37 <-> $B0 seam at gx=63, y=22..25 (keep solid cliff edge matching $B0 x=0 = 0x53E!)
    g[22][63] = 0x0C8
    g[23][63] = 0x0C8
    g[24][63] = 0x0C8
    g[25][63] = 0x0C8

    # 5. SE $3F — Garo Ruined Desert Dojo Terrace around (47,44) (@garo-mask-seq #14)
    #    Clear stray clutter inside dueling arena x=43..49, y=42..48 -> 100% open walkable 0x9C1!
    _set_rect(g, range(43, 50), range(42, 49), 0x9C1)
    # Keep open west approach from river bridge through x=35..42, y=42..46 (Rumor Goron at (36,44))
    _set_rect(g, range(35, 43), range(42, 45), 0x9C1)
    # Symmetric sandstone ruin columns framing the Garo Dojo perimeter (x=42 & x=50, y=45..48)
    for px in (42, 50):
        g[45][px] = 0xBDF
        g[46][px] = 0xBE2
        g[47][px] = 0xBE0
        g[48][px] = 0xBE1
    # Remove awkward duplicate column next to west pillar
    g[46][43] = 0x9C1
    g[47][43] = 0x9C1
    g[48][43] = 0x9C1
    # Center 3-wide grand stairs on Garo's (47,44) vertical axis at x=46..48, y=51..53!
    for y in range(51, 54):
        g[y][46] = 0x184
        g[y][47] = 0x17E
        g[y][48] = 0x185
    # Cap old off-center stair at x=51..52, y=51..53 into clean cliff face
    g[51][51] = 0x31A
    g[51][52] = 0x31A
    g[52][51] = 0x0C9
    g[52][52] = 0x0C9
    g[53][51] = 0x345
    g[53][52] = 0x345

    # 6. South Coast ($3E/$3F, y=54..63): Fix LANE-001 (1-wide choke), CURV-002 (28-tile straight walls),
    #    CURV-004 (checkerboard row 63 water teeth), and $3F <-> $B8 seam!
    # 6a. Widen south promenade (y=54..57) to 3 walkable tiles & break straight south cliff wall (y=58..61)
    _set_rect(g, range(4, 29), range(54, 57), 0x9C1)
    _set_rect(g, range(35, 62), range(54, 57), 0x9C1)
    # Keep wooden south river bridge intact at x=29..34, y=54..57!
    # Step the south sea-cliff wall at y=57..61 with natural rocky coastal setbacks (breaking CURV-002!)
    for x in range(4, 29):
        g[57][x] = 0x31A
        g[58][x] = 0x0C9
        g[59][x] = 0x158
        g[60][x] = 0x0C9
        g[61][x] = 0x2D6
    for x in range(35, 63):
        g[57][x] = 0x31A
        g[58][x] = 0x0C9
        g[59][x] = 0x158
        g[60][x] = 0x0C9
        g[61][x] = 0x2D6
    # Introduce 4 rhythmic stepped headlands/coves along y=56..61 so no flat run exceeds 8 tiles!
    for seg_xs in (range(8, 13), range(20, 24), range(39, 44), range(52, 57)):
        for x in seg_xs:
            g[56][x] = 0x31A
            g[57][x] = 0x0C9
            g[58][x] = 0x158
            g[59][x] = 0x0C9
            g[60][x] = 0x2D6
            g[61][x] = 0x2C4
        g[56][seg_xs.start - 1] = 0x9C1
        g[56][seg_xs.stop] = 0x9C1

    # 6b. Replace row 63 checkerboard water teeth (CURV-004) with continuous deep ocean + small reef pairs
    for x in range(1, 63):
        if x in range(30, 34):
            continue  # keep river outlet
        g[62][x] = 0x2CD
        g[63][x] = 0x2CD
    # Add 3 tasteful organic 2-tile sea rock pairs (never alternating 1-tile checkerboard!)
    for rx in (11, 41, 54):
        g[63][rx] = 0x2F9
        g[63][rx + 1] = 0x2F9

    # 6c. Align $3F east edge (gx=63, y=61..63 -> $3F ly=29..31) with $B8 x=0 solid cliff!
    g[61][63] = 0x158
    g[62][63] = 0x0C9
    g[63][63] = 0x158

    # 7. Pass 4 Full Mt. Crenel 3BPP Biome Pack + Craggy Crimson Caves + D6 Mines & Village Polish + Wolf Dig!
    # 7a. Replace BOTH weird brown vanilla ALTTP caves (0x1B at (2..3,28..29) & 0x5E at (19..20,3..4))
    #     with cohesive 2x2 Minish Cap Craggy Crimson-Cliff Mountain Caves (0x04F6/0x04FF/0x0527/0x0549, exact collision parity!)
    for cx, cy in ((2, 28), (19, 3)):
        g[cy][cx] = mc_art.T16_MC_CRAG_CAVE_TL
        g[cy][cx + 1] = mc_art.T16_MC_CRAG_CAVE_TR
        g[cy + 1][cx] = mc_art.T16_MC_CRAG_CAVE_BL
        g[cy + 1][cx + 1] = mc_art.T16_MC_CRAG_CAVE_BR

    # Clean stray 0x786 obstruction at (22,6) on NW Vine Overlook terrace (making room for Wolf Dig Spot #1!)
    g[6][22] = 0x152
    # Clean stray 189/BE7 foot clutter directly beside 0x1B (2,28) & 0x5E (19,3) so crimson cliffs seat cleanly!
    g[29][1] = 0x345
    g[29][4] = 0x345
    g[4][18] = 0x345
    g[4][21] = 0x345

    prot_36: set[tuple[int, int]] = set()
    # Protect ONLY exact entrance portal tiles (NOT broken surrounding cliff tiles, so 0x0CB/0x0C9/0x158 reskin 100%!)
    for py in (28, 29):
        for px in (14, 15, 16, 17, 18):
            prot_36.add((px, py))
    for py in (28, 29):
        for px in (2, 3):
            prot_36.add((px, py))
    for py in (3, 4):
        for px in (19, 20):
            prot_36.add((px, py))
    for py in (48, 49):
        for px in (6, 7, 8, 9):
            prot_36.add((px, py))
    for x in range(64):
        prot_36.add((x, 0))
        prot_36.add((x, 63))
    for y in range(64):
        prot_36.add((0, y))
        prot_36.add((63, y))
    for npc in GORON_NPC_CLEARINGS["0x36"]:
        prot_36.add((npc["x"], npc["y"]))
    for wd in WOLF_DIG_SPOTS:
        if wd["parent"] == 0x36:
            prot_36.add((wd["gx"], wd["gy"]))

    _reskin_mt_crenel_cliffs_and_ladders(g, protected_coords=prot_36)

    # 7b. Elevate D6 Goron Mines Forecourt (0x27 -> $98 at (16,29)) & seamless 0x1B Craggy Cave shoulders:
    #     Eliminate abrupt side-edge seams beside 0x1B (2..3,28..29) and D6 Mines (14..18,28..29)!
    g[28][1] = mc_art.T16_MC_CLIFF_FACE
    g[28][4] = mc_art.T16_MC_CLIFF_FACE
    g[28][5] = mc_art.T16_MC_CLIFF_FACE
    g[29][5] = mc_art.T16_MC_CLIFF_BOT
    g[28][13] = mc_art.T16_MC_CLIFF_FACE
    g[29][13] = mc_art.T16_MC_CLIFF_BOT
    g[28][19] = mc_art.T16_MC_CLIFF_FACE
    g[29][19] = mc_art.T16_MC_CLIFF_BOT
    for fx in (12, 13, 19, 20):
        if g[30][fx] == 0xBE7:
            g[30][fx] = 0x9C1
    g[31][13] = 0xBE1
    g[31][19] = 0xBE1
    # Clean sandstone apron around Mine Foreman (16,34) & Amphitheater Village entrance
    for px, py in ((14, 33), (15, 33), (17, 33), (18, 33), (14, 34), (18, 34)):
        if g[py][px] in (0x9C1, 0x152):
            g[py][px] = mc_art.T16_MC_SAND_PEB

    # Hero Literal 1:1 Capcom Minish Cap Climbing Vines (ZERO green grass bleed, touching y=15!)
    _place_vine_column(g, 20, 7, 11, grass=False)    # $36 Hero NW Mt. Crenel ridge -> Upper Cave plateau
    _place_vine_column(g, 55, 38, 41, grass=False)   # $3F East upper ridge shortcut vine
    _place_vine_column(g, 52, 51, 53, grass=False)   # $3F Lower desert cliff vine east of Garo Dojo

    # Hero Minish Cap Dotted Climbable Terracotta Rock Walls (native OverworldTileTypes $22!)
    _place_climb_wall(g, (23, 24), 7, 11)            # $36 Hero NW Mt. Crenel dotted climb face
    _place_climb_wall(g, (45, 46), 38, 41)           # $3F Upper switchback cliff above Garo Dojo

    # Craggy terracotta cave jambs framing SW Desert Cave 0x5F (7,49)
    if g[48][5] in (mc_art.T16_MC_CLIFF_TOP, mc_art.T16_MC_CLIFF_FACE, mc_art.T16_MC_CLIFF_BOT, mc_art.T16_MC_CLIFF_SIDEW, mc_art.T16_MC_CLIFF_SIDEE):
        g[48][5] = mc_art.T16_MC_CAVE_L

    # Sunlit Mt. Crenel sandstone pebble accents along Option D1 NW road, Village Amphitheater & Garo Dojo
    for px, py in (
        (3, 13), (5, 14), (7, 13), (15, 13), (17, 12), (26, 13), (38, 13),
        (13, 41), (19, 41), (14, 45), (19, 45), (16, 38), (18, 38), (14, 41), (18, 41),
        (44, 43), (49, 43), (44, 47), (49, 47), (47, 46),
    ):
        if (px, py) not in prot_36 and g[py][px] in (0x152, 0x9C1):
            g[py][px] = mc_art.T16_MC_SAND_PEB

    # Stamp Pass 4 Link-only Wolf Mask Soft-Ash Dig Spots ($36 (21,5) 20 Rupees & $3F (57,36) 50 Rupees!)
    g[5][21] = mc_art.T16_WOLF_DIG_SPOT
    g[36][57] = mc_art.T16_WOLF_DIG_SPOT
    # Ensure open walkable adjacent tiles next to both LW Wolf Dig spots so Link can face & dig cleanly!
    g[5][20] = 0x152
    g[6][21] = 0x152
    g[36][56] = 0x9C1
    g[37][57] = 0x9C1

    return g


def _run_z3ed(z3ed: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run([str(z3ed), *args], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"z3ed {' '.join(args[:3])} failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}")
    return proc


def _apply_mt_crenel_art_sprgfx_and_reseal(
    rom_path: Path,
    maps: tuple[int, ...],
    spr_gfx_val: int,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    """Pack Mt. Crenel 3BPP sheets ($31/$32/$3C/$96) into Bank $5C, write 37 Tile16 defs,
    install Private Unified Biome Palette (MainPal 11, AuxPal 43, AreaPal 0x03, CustomBG 0x194D +
    SW $B0-$B9 entries[411] + Row 7L polish), arm ALL 14 boundary MosaicTable rules across BOTH
    legacy 0x140200 and Rev 5 entries[3], align sprGfx=0x19 p1/p2, and reseal OOSOW192 directory.
    """
    rom = bytearray(rom_path.read_bytes())
    raw_dir = bytes(rom[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE])
    if not raw_dir.startswith(lnl.MAGIC):
        raise RuntimeError("Target ROM missing OOSOW192 directory at PC 0x147000")
    revision = struct.unpack_from("<H", raw_dir, 8)[0]
    capacity, tail_actor_bank, entries_map = lnl.read_native_directory(bytes(rom), experimental_page_tile16=True)
    _, nt = ctp._native_table_addresses(bytes(rom))

    # 1. Pack Sheets $31/$32/$3C/$96 into ASM-unowned Bank $5C (0x2E4000..0x2E6FFF) + Tile16s + Unified Biome Palette
    art_log = mc_art.patch_mt_crenel_art(rom, entries_map=entries_map)

    # 2. Arm ALL 14 symmetric boundary MosaicTable rules in Rev 5 entries[3] (ALL maps) + legacy 0x140200 (< 0xA0)
    rev5_mos_pc = nt["mosaic"]
    mosaic_log: list[dict[str, Any]] = []
    for mid, (mask, note) in sorted(MOSAIC_STAGE_RULES.items()):
        r5_before = rom[rev5_mos_pc + mid]
        r5_after = r5_before | mask
        rom[rev5_mos_pc + mid] = r5_after
        leg_before = rom[0x140200 + mid] if mid < 0xA0 else None
        leg_after = (leg_before | mask) if leg_before is not None else None
        if leg_after is not None:
            rom[0x140200 + mid] = leg_after
        mosaic_log.append({
            "map": f"0x{mid:02X}",
            "rev5_before": f"0x{r5_before:02X}",
            "rev5_after": f"0x{r5_after:02X}",
            "legacy_before": f"0x{leg_before:02X}" if leg_before is not None else "n/a",
            "legacy_after": f"0x{leg_after:02X}" if leg_after is not None else "n/a",
            "note": note,
        })

    # 3. Align $B0/$B1/$B8/$B9 sprGfx = 0x19 (Sheet $8B Rock Sirloin!) across Phase 1 & Phase 2
    before: dict[str, dict[str, str]] = {}
    for m in maps:
        p1_pc = nt["special_sprite_gfx_phase1"] + m
        p2_pc = nt["special_sprite_gfx_phase2"] + m
        p0_pc = nt["special_sprite_gfx"] + m
        before[f"0x{m:02X}"] = {
            "p0_before": f"0x{rom[p0_pc]:02X}",
            "p1_before": f"0x{rom[p1_pc]:02X}",
            "p2_before": f"0x{rom[p2_pc]:02X}",
            "staged": f"0x{spr_gfx_val:02X}",
        }
        rom[p1_pc] = spr_gfx_val
        rom[p2_pc] = spr_gfx_val

    dir_entries = [(eid, addr, rows) for eid, (addr, rows) in entries_map.items()]
    new_dir = lnl._encode_native_directory(
        bytes(rom),
        dir_entries,
        tail_actor_bank=tail_actor_bank,
        capacity=capacity,
        revision=revision,
    )
    rom[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = new_dir
    lnl.read_native_directory(bytes(rom), experimental_page_tile16=True)
    rom_path.write_bytes(bytes(rom))
    return art_log, before, mosaic_log


def verify_bfs_reachability(rom_bytes: bytes, variant: str) -> dict[str, Any]:
    """BFS reachability proof for $B0/$B1/$B8/$B9 (Glove-only!) and $36/$37/$3E/$3F."""
    ctx = cos.OverworldContext(rom_bytes)

    CLIMBABLE_TILES = frozenset({
        0x184, 0x185, 0x17E, 0x793, 0xA4A, 0xA4B,
        mc_art.T16_MC_STEP_L, mc_art.T16_MC_STEP_M, mc_art.T16_MC_STEP_R,
        mc_art.T16_MC_SAND_PEB, mc_art.T16_WOLF_DIG_SPOT,
        mc_art.T16_VINE_TOP_GRASS, mc_art.T16_VINE_TOP_ROCK, mc_art.T16_VINE_MID, mc_art.T16_VINE_BASE,
        mc_art.T16_MC_CLIMB_TOP, mc_art.T16_MC_CLIMB_MID, mc_art.T16_MC_CLIMB_BOT,
    })

    def bfs_area(maps: tuple[int, int, int, int], starts: list[tuple[int, int]]) -> tuple[set[tuple[int, int]], list[list[int]]]:
        g = _stitch_area(ctx, maps)
        vis: set[tuple[int, int]] = set()
        q: deque[tuple[int, int]] = deque()
        for sx, sy in starts:
            vis.add((sx, sy))
            q.append((sx, sy))
        while q:
            x, y = q.popleft()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < 64 and 0 <= ny < 64 and (nx, ny) not in vis:
                    tid = g[ny][nx]
                    cls = ctx.tile16_quadrant_classes(maps[0], tid)
                    ok = False
                    if all(c in ("walkable", "interactive") for c in cls):
                        ok = True
                    elif tid == 0x20F:  # Basic Power Glove liftable boulder!
                        ok = True
                    elif tid in CLIMBABLE_TILES:
                        ok = True
                    elif dy == 1 and tid == 0x16B:
                        ok = True
                    if ok:
                        vis.add((nx, ny))
                        q.append((nx, ny))
        return vis, g

    spots = ROCK_MEAT_SPOTS_V1 if variant == "v1" else ROCK_MEAT_SPOTS_V2
    vis_b0, g_b0 = bfs_area((0xB0, 0xB1, 0xB8, 0xB9), [(45, 0), (0, 33)])
    b0_checks: dict[str, Any] = {}
    all_ok = True
    for sp in spots:
        px, py = sp["x"], sp["y"]
        reach = (px, py) in vis_b0
        cls = ctx.tile16_quadrant_classes(0xB0, g_b0[py][px])
        ok = reach and all(c == "walkable" for c in cls)
        all_ok = all_ok and ok
        b0_checks[f"RockMeat#{sp['index'] + 1} ({px},{py})"] = {
            "name": sp["name"], "reachable": reach, "tile": f"0x{g_b0[py][px]:03X}", "ok": ok
        }
    for label, px, py in PROTECTED_ENTRANCES_B0 + [("Gate3 East Headland", 62, 47), ("North Deku Pass", 45, 1)]:
        reach = (px, py) in vis_b0 or (px, py + 1) in vis_b0
        all_ok = all_ok and reach
        b0_checks[label] = {"coord": [px, py], "reachable": reach, "tile": f"0x{g_b0[py][px]:03X}"}
    for npc in GORON_NPC_CLEARINGS["0xB0"]:
        px, py = npc["x"], npc["y"]
        reach = (px, py) in vis_b0
        cls = ctx.tile16_quadrant_classes(0xB0, g_b0[py][px])
        ok = reach and all(c == "walkable" for c in cls)
        all_ok = all_ok and ok
        b0_checks[f"NPC:{npc['role']}"] = {"coord": [px, py], "reachable": reach, "ok": ok}

    vis_36, g_36 = bfs_area((0x36, 0x37, 0x3E, 0x3F), [(1, 14), (16, 31)])
    lw_checks: dict[str, Any] = {}
    for label, px, py in [("0x27 D6 Mines", 16, 29), ("0x5F SW Cave", 7, 49), ("East->B8 Pass", 63, 33)]:
        reach = (px, py) in vis_36 or (px, py + 1) in vis_36
        all_ok = all_ok and reach
        lw_checks[label] = {"coord": [px, py], "reachable": reach, "tile": f"0x{g_36[py][px]:03X}"}
    for npc in GORON_NPC_CLEARINGS["0x36"]:
        px, py = npc["x"], npc["y"]
        reach = (px, py) in vis_36
        cls = ctx.tile16_quadrant_classes(0x36, g_36[py][px])
        ok = reach and all(c == "walkable" for c in cls)
        all_ok = all_ok and ok
        lw_checks[f"NPC:{npc['role']}"] = {"coord": [px, py], "reachable": reach, "ok": ok}

    # Check zero green grass tiles remaining in NW $36/$37 (y=6..21, x=0..48)
    remaining_green = sum(
        1 for y in range(6, 22) for x in range(0, 49) if g_36[y][x] in GREEN_GRASS_TILES
    )
    all_ok = all_ok and (remaining_green == 0)

    # Check zero vanilla wooden ladders (0x184/0x185/0x17E) left on either 64x64 area!
    remaining_wood_ladders = (
        sum(1 for y in range(64) for x in range(64) if g_36[y][x] in VANILLA_WOOD_LADDERS)
        + sum(1 for y in range(64) for x in range(64) if g_b0[y][x] in VANILLA_WOOD_LADDERS)
    )
    all_ok = all_ok and (remaining_wood_ladders == 0)

    # Verify $F81..$F88 lava shores now point to Sheet $96 Row 7L (NO vanilla neon-green Sheet $31 chars!)
    lava_shores_upgraded = all(
        all(((w & 0x3FF) >= 0x180 and (w & 0x3FF) < 0x1C0 and ((w >> 10) & 7) == 7) for w in ctx.tile16_words(0xB0, tid))
        for tid in mc_art.REDEFINED_B0_LAVA_TILE16_IDS
    )
    all_ok = all_ok and lava_shores_upgraded

    # Verify Option D1 $35 <-> $36 wooden bridge-out lip continuity & $35 palette untouched!
    g_35 = ctx.screen_grid(0x35)
    bridge_35_ok = all(
        g_35[12][lx] == 0xA4B and g_35[13][lx] == 0xA4A and g_35[14][lx] == 0xA4A and g_35[15][lx] == 0xA43
        for lx in (29, 30, 31)
    ) and all(
        g_36[12][lx] == 0xA4B and g_36[13][lx] == 0xA4A and g_36[14][lx] == 0xA4A and g_36[15][lx] == 0xA43
        for lx in (0, 1)
    ) and g_36[12][2] == 0xBE1 and g_36[15][2] == 0xBE1
    all_ok = all_ok and bridge_35_ok

    # Verify Private Unified Mt. Crenel Biome Palette + Full Boundary Mosaic Segmentation!
    _, nt = ctp._native_table_addresses(rom_bytes)
    pal_36_ok = (
        all(rom_bytes[sic.PC_ZS_MAIN_PAL_ARR + a] == mc_art.MT_CRENEL_MAIN_PAL_ID for a in mc_art.LW_MT_CRENEL_AREAS)
        and all(rom_bytes[nt["main_palette"] + a] == mc_art.MT_CRENEL_MAIN_PAL_ID for a in mc_art.LW_MT_CRENEL_AREAS)
        and all(rom_bytes[mc_art.PC_AREA_PAL_NEW + a] == mc_art.MT_CRENEL_AREA_PAL_ID for a in mc_art.LW_MT_CRENEL_AREAS)
        and all(rom_bytes[nt["palette_set"] + a] == mc_art.MT_CRENEL_AREA_PAL_ID for a in mc_art.LW_MT_CRENEL_AREAS)
        and rom_bytes[sic.PC_PAL_GROUP + mc_art.MT_CRENEL_AREA_PAL_ID * 4] == mc_art.MT_CRENEL_AUX1_PAL_ID
        and rom_bytes[sic.PC_PAL_GROUP + mc_art.MT_CRENEL_AREA_PAL_ID * 4 + 1] == mc_art.MT_CRENEL_AUX2_PAL_ID
        and rom_bytes[sic.PC_ZS_MAIN_PAL_ARR + 0x35] == 0x00
        and rom_bytes[mc_art.PC_AREA_PAL_NEW + 0x35] == 0x08
    )
    mosaic_all_ok = all(
        (rom_bytes[nt["mosaic"] + mid] & mask) == mask
        and (mid >= 0xA0 or (rom_bytes[0x140200 + mid] & mask) == mask)
        for mid, (mask, _note) in MOSAIC_STAGE_RULES.items()
    )
    # Pass 4 checks: 0 interior vanilla cliff fragments (0x0CB/0x0C9/0x158), 0 vanilla brown caves,
    # LW $36-$3F Slot 3 == 0xF9, 6x5 Cave of Flames Portal stamped, and all 4 Wolf Dig spots reachable!
    remaining_interior_vanilla_cliffs = (
        sum(1 for y in range(1, 63) for x in range(1, 63) if g_36[y][x] in (0x0CB, 0x0C9, 0x158))
        + sum(1 for y in range(1, 63) for x in range(1, 63) if g_b0[y][x] in (0x0CB, 0x0C9, 0x158))
    )
    remaining_brown_caves = (
        sum(1 for y in range(64) for x in range(64) if g_36[y][x] in VANILLA_BROWN_CAVES)
        + sum(1 for y in range(64) for x in range(64) if g_b0[y][x] in VANILLA_BROWN_CAVES)
    )
    lw_slot3_f9_ok = all(
        rom_bytes[sic.PC_ZS_TILE_GFX_ARR + a * 8 + 3] == 0xF9 and rom_bytes[nt["gfx"] + a * 8 + 3] == 0xF9
        for a in mc_art.LW_MT_CRENEL_AREAS
    )
    wolf_dig_checks: dict[str, Any] = {}
    wolf_dig_all_ok = True
    for wd in WOLF_DIG_SPOTS:
        gx, gy = wd["gx"], wd["gy"]
        g_cur, vis_cur = (g_36, vis_36) if wd["parent"] == 0x36 else (g_b0, vis_b0)
        is_tile = g_cur[gy][gx] == mc_art.T16_WOLF_DIG_SPOT
        reach = (gx, gy) in vis_cur
        adj_walk = any((gx + dx, gy + dy) in vis_cur for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
        ok = is_tile and reach and adj_walk
        wolf_dig_all_ok = wolf_dig_all_ok and ok
        wolf_dig_checks[wd["name"]] = {"coord": [gx, gy], "tile": f"0x{g_cur[gy][gx]:03X}", "reachable": reach, "adj_walk": adj_walk, "ok": ok}

    all_ok = (
        all_ok
        and pal_36_ok
        and mosaic_all_ok
        and remaining_interior_vanilla_cliffs == 0
        and remaining_brown_caves == 0
        and lw_slot3_f9_ok
        and wolf_dig_all_ok
    )

    return {
        "all_passed": all_ok,
        "b0_reachable_tiles": len(vis_b0),
        "lw36_reachable_tiles": len(vis_36),
        "remaining_green_nw36": remaining_green,
        "remaining_wood_ladders": remaining_wood_ladders,
        "remaining_interior_vanilla_cliffs": remaining_interior_vanilla_cliffs,
        "remaining_brown_caves": remaining_brown_caves,
        "lw_slot3_f9_ok": lw_slot3_f9_ok,
        "lava_shores_upgraded_row7l": lava_shores_upgraded,
        "bridge_35_36_ok": bridge_35_ok,
        "unified_biome_palette_ok": pal_36_ok,
        "boundary_mosaic_all_ok": mosaic_all_ok,
        "wolf_dig_all_ok": wolf_dig_all_ok,
        "wolf_dig_checks": wolf_dig_checks,
        "b0_checks": b0_checks,
        "lw36_checks": lw_checks,
    }


def plan_edits(rom_bytes: bytes, variant: str, *, close_deku_seam: bool = False) -> dict[str, Any]:
    ctx = cos.OverworldContext(rom_bytes)
    base_b0 = _stitch_area(ctx, (0xB0, 0xB1, 0xB8, 0xB9))
    new_b0, neighbor_sw = _build_b0_grid(ctx, variant)
    base_35 = ctx.screen_grid(0x35)
    new_35 = _build_35_bridge_lip_grid(ctx)
    base_36 = _stitch_area(ctx, (0x36, 0x37, 0x3E, 0x3F))
    new_36 = _build_36_grid(ctx, variant)

    if close_deku_seam:
        # Optional preview closure matching @deku-village-npcs #13 on $A8/$A9 y=31
        for x in list(range(23, 28)) + [29, 30, 31]:
            neighbor_sw[(0xA8, x, 31)] = 0x158
        for x in [0, 1, 2] + list(range(21, 32)):
            neighbor_sw[(0xA9, x, 31)] = 0x158

    sw_diffs: list[dict[str, Any]] = []
    for idx, mid in enumerate((0xB0, 0xB1, 0xB8, 0xB9)):
        ox, oy = (idx % 2) * 32, (idx // 2) * 32
        for ly in range(32):
            for lx in range(32):
                b = base_b0[oy + ly][ox + lx]
                a = new_b0[oy + ly][ox + lx]
                if b != a:
                    sw_diffs.append({"map": mid, "lx": lx, "ly": ly, "gx": ox + lx, "gy": oy + ly, "before": b, "after": a})

    for (mid, lx, ly), a in sorted(neighbor_sw.items()):
        sg = ctx.screen_grid(mid)
        b = sg[ly][lx]
        if b != a:
            sw_diffs.append({"map": mid, "lx": lx, "ly": ly, "gx": lx, "gy": ly, "before": b, "after": a})

    lw_diffs: list[dict[str, Any]] = []
    for ly in range(32):
        for lx in range(32):
            b = base_35[ly][lx]
            a = new_35[ly][lx]
            if b != a:
                lw_diffs.append({"parent": 0x35, "gx": lx, "gy": ly, "before": b, "after": a})
    for gy in range(64):
        for gx in range(64):
            b = base_36[gy][gx]
            a = new_36[gy][gx]
            if b != a:
                lw_diffs.append({"parent": 0x36, "gx": gx, "gy": gy, "before": b, "after": a})

    spots = ROCK_MEAT_SPOTS_V1 if variant == "v1" else ROCK_MEAT_SPOTS_V2
    return {
        "variant": variant,
        "close_deku_seam": close_deku_seam,
        "in_sha256": hashlib.sha256(rom_bytes).hexdigest(),
        "sw_tile_edits": len(sw_diffs),
        "lw_tile_edits": len(lw_diffs),
        "sw_diffs": sw_diffs,
        "lw_diffs": lw_diffs,
        "new_b0_grid": new_b0,
        "neighbor_sw": neighbor_sw,
        "rock_meat_spots": spots,
        "goron_npc_clearings": GORON_NPC_CLEARINGS,
    }


def stage_rom(
    source_rom: Path,
    stage_dir: Path,
    variant: str,
    *,
    close_deku_seam: bool = False,
    allow_any_rom: bool = False,
    verify: bool = True,
) -> tuple[Path, dict[str, Any]]:
    validate_safe_write_target(stage_dir)
    rom_bytes = source_rom.read_bytes()
    in_sha = hashlib.sha256(rom_bytes).hexdigest()
    if not allow_any_rom and in_sha != EXPECTED_BASE_SHA256:
        raise RuntimeError(f"Expected base ROM sha256 {EXPECTED_BASE_SHA256}, got {in_sha} (pass --allow-any-rom to override)")

    z3ed = sic.find_z3ed_bin()
    if z3ed is None:
        raise RuntimeError("z3ed binary not found")

    stage_dir.mkdir(parents=True, exist_ok=True)
    out_rom = stage_dir / f"staged_goron_crenel_{variant}.sfc"
    shutil.copy2(source_rom, out_rom)

    plan = plan_edits(rom_bytes, variant, close_deku_seam=close_deku_seam)

    # 1. Batch-write ALL Special Overworld tile edits atomically via z3ed overworld-import-maps!
    exp = _run_z3ed(z3ed, [
        "overworld-export-native-source",
        f"--rom={out_rom}",
        "--allow-lyra-layout-writes",
        "--format=json",
    ])
    json_lines = [ln for ln in exp.stdout.splitlines() if not ln.startswith("[")]
    ns_bundle = json.loads("\n".join(json_lines))
    ns = ns_bundle["native_source"]

    # Mutate page tiles cleanly
    by_mid = {p["map_id"]: p for p in ns["pages"]}
    sw_maps_touched: set[int] = {0xB0, 0xB1, 0xB8, 0xB9}
    for d in plan["sw_diffs"]:
        mid = d["map"]
        by_mid[mid]["tiles"][d["ly"] * 32 + d["lx"]] = d["after"]
        sw_maps_touched.add(mid)

    ns_payload = json.dumps(ns, separators=(",", ":"), sort_keys=True).encode("utf-8")
    ns_sha = hashlib.sha256(ns_payload).hexdigest()
    ns_path = stage_dir / f"native_source_{variant}.json"
    ns_path.write_bytes(ns_payload)

    maps_arg = ",".join(f"{m:02X}" for m in sorted(sw_maps_touched))
    tmp_sw = stage_dir / f"_tmp_sw_{variant}.sfc"
    _run_z3ed(z3ed, [
        "overworld-import-maps",
        f"--rom={out_rom}",
        f"--native-source={ns_path}",
        f"--native-source-sha256={ns_sha}",
        "--allow-lyra-layout-writes",
        f"--maps={maps_arg}",
        f"--output={tmp_sw}",
        "--write",
        "--format=json",
    ])
    shutil.move(str(tmp_sw), str(out_rom))

    # 2. Batch-write LW $36/$37/$3E/$3F atomically via temporary donor -> z3ed overworld-import-maps!
    if plan["lw_diffs"]:
        donor_path = stage_dir / f"_tmp_lw_donor_{variant}.sfc"
        donor_rom = bytearray(out_rom.read_bytes())
        raw_dir = bytes(donor_rom[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE])
        revision = struct.unpack_from("<H", raw_dir, 8)[0]
        cap_d, tab_d, emap_d = lnl.read_native_directory(bytes(donor_rom), experimental_page_tile16=True)
        d_ctx = cos.OverworldContext(bytes(donor_rom))
        hi_base = d_ctx.native_tables["map32_high"]
        lo_base = d_ctx.native_tables["map32_low"]
        used_t32: set[int] = set()
        for m in range(d_ctx.capacity):
            p_hi = ctp.read_u24(donor_rom, hi_base + m * 3) if m >= 0xA0 else ctp.read_u24(donor_rom, ctp.MAP32_PTR_HI_PC + m * 3)
            p_lo = ctp.read_u24(donor_rom, lo_base + m * 3) if m >= 0xA0 else ctp.read_u24(donor_rom, ctp.MAP32_PTR_LO_PC + m * 3)
            if p_hi and p_lo:
                d_hi = ctp.lz2_decompress_ow(donor_rom, ctp.snes_to_pc(p_hi), max_output=256)
                d_lo = ctp.lz2_decompress_ow(donor_rom, ctp.snes_to_pc(p_lo), max_output=256)
                for idx in range(min(256, len(d_hi), len(d_lo))):
                    used_t32.add((d_hi[idx] << 8) | d_lo[idx])
        m32_table = list(d_ctx.map32_table)
        m32_lookup: dict[tuple[int, int, int, int], int] = {}
        for idx, q in enumerate(m32_table):
            m32_lookup.setdefault(q, idx)
        free_t32 = [idx for idx in range(len(m32_table)) if idx not in used_t32]

        def _lz2_stream_len(buf: bytearray, off: int) -> int:
            pos = off
            while buf[pos] != 0xFF:
                hdr = buf[pos]
                pos += 1
                cmd = hdr >> 5
                if cmd == 7:
                    cmd = (hdr >> 2) & 7
                    ln = (((hdr & 3) << 8) | buf[pos]) + 1
                    pos += 1
                else:
                    ln = (hdr & 31) + 1
                if cmd == 0:
                    pos += ln
                elif cmd in (1, 3):
                    pos += 1
                elif cmd in (2, 4):
                    pos += 2
            return pos - off + 1

        # Build edited LW grids ($35 12-tile bridge lip + 64x64 $36/$37/$3E/$3F) and bin-pack all 10
        # 32x32 LZ2 planes cleanly inside official OOSOW192 atlas banks (eid=210..213): the 10 freed
        # original slots of $35/$36/$37/$3E/$3F PLUS Bank $4A/$4B trailing pads!
        lw35_grid = _build_35_bridge_lip_grid(d_ctx)
        lw_grid = _build_36_grid(d_ctx, variant)
        lw_maps = (0x35, 0x36, 0x37, 0x3E, 0x3F)
        free_spans: list[list[int]] = []
        for m_id in lw_maps:
            for ptr_tbl_pc in (ctp.MAP32_PTR_HI_PC, ctp.MAP32_PTR_LO_PC):
                orig_pc = ctp.snes_to_pc(ctp.read_u24(donor_rom, ptr_tbl_pc + m_id * 3))
                orig_len = _lz2_stream_len(donor_rom, orig_pc)
                free_spans.append([orig_pc, orig_pc + orig_len])
        # Merge adjacent original spans (often hi+lo streams are contiguous!)
        free_spans.sort()
        merged_spans: list[list[int]] = []
        for s_pc, e_pc in free_spans:
            if merged_spans and s_pc <= merged_spans[-1][1]:
                merged_spans[-1][1] = max(merged_spans[-1][1], e_pc)
            else:
                merged_spans.append([s_pc, e_pc])
        for pad_s, pad_e in ((0x257CB0, 0x258000), (0x25FDC0, 0x260000)):
            if all(b in (0x00, 0xFF) for b in donor_rom[pad_s:pad_e]):
                merged_spans.append([pad_s, pad_e])

        # Prepare all 10 compressed planes first, then pack largest-first (best-fit decreasing)
        planes_to_pack: list[tuple[int, int, bytes]] = []
        lw_screen_grids: dict[int, list[list[int]]] = {
            0x35: lw35_grid,
            0x36: [lw_grid[y][0:32] for y in range(0, 32)],
            0x37: [lw_grid[y][32:64] for y in range(0, 32)],
            0x3E: [lw_grid[y][0:32] for y in range(32, 64)],
            0x3F: [lw_grid[y][32:64] for y in range(32, 64)],
        }
        for m_id in lw_maps:
            sg = lw_screen_grids[m_id]
            hi_bytes = bytearray(256)
            lo_bytes = bytearray(256)
            for idx in range(256):
                tx0, ty0 = (idx & 15) * 2, (idx >> 4) * 2
                quad = (
                    sg[ty0][tx0],
                    sg[ty0][tx0 + 1],
                    sg[ty0 + 1][tx0],
                    sg[ty0 + 1][tx0 + 1],
                )
                t32 = m32_lookup.get(quad)
                if t32 is None:
                    if not free_t32:
                        raise RuntimeError("Exhausted free Map32 slots in disposable LW donor")
                    t32 = free_t32.pop()
                    _lane_b._set_map32_entry(donor_rom, t32, quad)
                    m32_table[t32] = quad
                    m32_lookup[quad] = t32
                hi_bytes[idx] = (t32 >> 8) & 0xFF
                lo_bytes[idx] = t32 & 0xFF
            for ptr_tbl_pc, raw_plane in (
                (ctp.MAP32_PTR_HI_PC, bytes(hi_bytes)),
                (ctp.MAP32_PTR_LO_PC, bytes(lo_bytes)),
            ):
                comp = _lane_b._lz2_compress_ow(raw_plane)
                if ctp.lz2_decompress_ow(comp, 0, max_output=256) != raw_plane:
                    raise RuntimeError(f"LW map 0x{m_id:02X} LZ2 round-trip check failed")
                planes_to_pack.append((m_id, ptr_tbl_pc, comp))

        planes_to_pack.sort(key=lambda item: -len(item[2]))
        for m_id, ptr_tbl_pc, comp in planes_to_pack:
            chosen = None
            for sp in merged_spans:
                if sp[1] - sp[0] >= len(comp):
                    if chosen is None or (sp[1] - sp[0]) < (chosen[1] - chosen[0]):
                        chosen = sp
            if chosen is None:
                raise RuntimeError(
                    f"Atlas spans exhausted for LW map 0x{m_id:02X} ({len(comp)} B); "
                    f"remaining={[e - s for s, e in merged_spans]}"
                )
            dst_pc = chosen[0]
            chosen[0] += len(comp)
            donor_rom[dst_pc : dst_pc + len(comp)] = comp
            snes_bank = 0x80 | (dst_pc // 0x8000)
            snes_addr = 0x8000 | (dst_pc & 0x7FFF)
            snes_ptr = (snes_bank << 16) | snes_addr
            donor_rom[ptr_tbl_pc + m_id * 3] = snes_ptr & 0xFF
            donor_rom[ptr_tbl_pc + m_id * 3 + 1] = (snes_ptr >> 8) & 0xFF
            donor_rom[ptr_tbl_pc + m_id * 3 + 2] = (snes_ptr >> 16) & 0xFF
            nat_tbl = hi_base if ptr_tbl_pc == ctp.MAP32_PTR_HI_PC else lo_base
            donor_rom[nat_tbl + m_id * 3] = snes_ptr & 0xFF
            donor_rom[nat_tbl + m_id * 3 + 1] = (snes_ptr >> 8) & 0xFF
            donor_rom[nat_tbl + m_id * 3 + 2] = (snes_ptr >> 16) & 0xFF

        # Reseal OOSOW192 directory cleanly so z3ed opens & validates 192/192 maps!
        new_dir = lnl._encode_native_directory(
            bytes(donor_rom),
            [(eid, addr, rows) for eid, (addr, rows) in emap_d.items()],
            tail_actor_bank=tab_d,
            capacity=cap_d,
            revision=revision,
        )
        donor_rom[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = new_dir
        lnl.read_native_directory(bytes(donor_rom), experimental_page_tile16=True)
        out_rom.write_bytes(bytes(donor_rom))
        donor_path.unlink(missing_ok=True)

    # 3. Stage < 0xA0 legacy .MosaicTable rules via z3ed overworld-set-mosaic (Step 6 also syncs ALL 14 into Rev 5 entries[3]!)
    for mid, (mask, _note) in sorted(MOSAIC_STAGE_RULES.items()):
        if mid >= 0xA0:
            continue
        cur_val = out_rom.read_bytes()[0x140200 + mid]
        new_val = cur_val | mask
        if new_val != cur_val:
            tmp_m = stage_dir / f"_tmp_mos_{mid:02X}.sfc"
            _run_z3ed(z3ed, [
                "overworld-set-mosaic",
                f"--rom={out_rom}",
                f"--map=0x{mid:02X}",
                f"--value=0x{new_val:02X}",
                f"--output={tmp_m}",
                "--write",
                "--allow-lyra-layout-writes",
                "--format=json",
            ])
            shutil.move(str(tmp_m), str(out_rom))

    # 4. Reposition 5 Rock Meat (0x52) in $B0 Phase 1 AND mirror all 5 into Phase 2 (Night)
    spots = plan["rock_meat_spots"]
    for sp in spots:
        _run_z3ed(z3ed, [
            "overworld-move-sprite",
            f"--rom={out_rom}",
            "--screen=0xB0",
            "--phase=1",
            f"--index={sp['index']}",
            f"--x={sp['x']}",
            f"--y={sp['y']}",
            "--expect-id=0x52",
            "--write",
            "--format=json",
        ])
        _run_z3ed(z3ed, [
            "overworld-add-sprite",
            f"--rom={out_rom}",
            "--screen=0xB0",
            "--phase=2",
            "--id=0x52",
            f"--x={sp['x']}",
            f"--y={sp['y']}",
            "--write",
            "--format=json",
        ])

    # 5. Add $F2 Mine Foreman (16,34) & $57 Garo (47,44) to LW $36 Phase 2 (Night parity!)
    for sid, sx, sy in ((0xF2, 16, 34), (0x57, 47, 44)):
        _run_z3ed(z3ed, [
            "overworld-add-sprite",
            f"--rom={out_rom}",
            "--screen=0x36",
            "--phase=2",
            f"--id=0x{sid:02X}",
            f"--x={sx}",
            f"--y={sy}",
            "--write",
            "--format=json",
        ])

    # 6. Atomically pack Mt. Crenel 3BPP sheets ($31/$32/$3C/$96) into ASM-unowned Bank $5C
    #    (0x2E4000..0x2E6FFF), write 37 Tile16 defs, install Private Unified Biome Palette
    #    (MainPal 11, AuxPal 43, AreaPal 0x03, CustomBG 0x194D + $B0-$B9 entries[411] + Row 7L),
    #    sync ALL 14 boundary MosaicTable entries into Rev 5 entries[3], align sprGfx=0x19, and reseal!
    art_log, sprgfx_log, mosaic_log = _apply_mt_crenel_art_sprgfx_and_reseal(out_rom, (0xB0, 0xB1, 0xB8, 0xB9), 0x19)

    # 7. Hard RETRO Change I & zero-bleed protected-range guards (0 B diff in Bank $62, $63, $5C Deku tail, PC_TILETYPE & Graveyard!)
    final_bytes = out_rom.read_bytes()
    assert final_bytes[BANK_62_START_PC:BANK_62_END_PC] == rom_bytes[BANK_62_START_PC:BANK_62_END_PC], (
        "CRITICAL: ASM-owned Bank $62 bytes changed!"
    )
    assert final_bytes[BANK_63_START_PC:BANK_63_END_PC] == rom_bytes[BANK_63_START_PC:BANK_63_END_PC], (
        "CRITICAL: ASM-owned Bank $63 bytes changed!"
    )
    assert final_bytes[BANK_5C_DEKU_START_PC:BANK_5C_DEKU_END_PC] == rom_bytes[BANK_5C_DEKU_START_PC:BANK_5C_DEKU_END_PC], (
        "CRITICAL: Bank $5C high tail (0x2E7000..0x2E7FFF, @deku-village-npcs Sheet $2B) changed!"
    )
    assert final_bytes[PC_TILETYPE_START:PC_TILETYPE_END] == rom_bytes[PC_TILETYPE_START:PC_TILETYPE_END], (
        "CRITICAL: OverworldTileTypes table (0x071459..0x071659) mutated!"
    )
    # Graveyard MainPal 5 (0x0DE6C8 + 5*70), AuxPal 14 (0x0DE86C + 14*42), AreaPal 0x0C (0x075504 + 0x0C*4) untouched!
    assert final_bytes[sic.PC_OW_MAIN_PAL + 5 * 70 : sic.PC_OW_MAIN_PAL + 6 * 70] == rom_bytes[sic.PC_OW_MAIN_PAL + 5 * 70 : sic.PC_OW_MAIN_PAL + 6 * 70]
    assert final_bytes[sic.PC_OW_AUX_PAL + 14 * 42 : sic.PC_OW_AUX_PAL + 15 * 42] == rom_bytes[sic.PC_OW_AUX_PAL + 14 * 42 : sic.PC_OW_AUX_PAL + 15 * 42]
    assert final_bytes[sic.PC_PAL_GROUP + 0x0C * 4 : sic.PC_PAL_GROUP + 0x0D * 4] == rom_bytes[sic.PC_PAL_GROUP + 0x0C * 4 : sic.PC_PAL_GROUP + 0x0D * 4]

    receipt: dict[str, Any] = {
        "variant": variant,
        "pass": 4,
        "source_rom": str(source_rom),
        "in_sha256": in_sha,
        "staged_rom": str(out_rom),
        "out_sha256": hashlib.sha256(final_bytes).hexdigest(),
        "bank62_untouched": True,
        "bank63_untouched": True,
        "bank5c_deku_tail_untouched": True,
        "tiletypes_untouched": True,
        "graveyard_palette_untouched": True,
        "mt_crenel_art_pack": art_log,
        "sw_tile_edits": plan["sw_tile_edits"],
        "lw_tile_edits": plan["lw_tile_edits"],
        "mosaic_updates": mosaic_log,
        "b0_sprgfx_alignment": sprgfx_log,
        "rock_meat_spots": spots,
        "wolf_dig_spots": WOLF_DIG_SPOTS,
        "goron_npc_clearings": GORON_NPC_CLEARINGS,
    }

    if verify:
        val = _run_z3ed(z3ed, [
            "overworld-validate",
            f"--rom={out_rom}",
            "--include-tail",
            "--check-tile16",
            "--format=text",
        ])
        bfs = verify_bfs_reachability(final_bytes, variant)
        seams = cos.audit_overworld_seams(final_bytes)
        owned_maps = {0x35, 0x36, 0x37, 0x3D, 0x3E, 0x3F, 0xB0, 0xB1, 0xB2, 0xB8, 0xB9, 0xBA}
        owned_seam_errs = [
            f"{e['map_a']}<->{e['map_b']}:{e['error_tile_count']}"
            for e in seams["seam_errors"]
            if e["map_a_int"] in owned_maps and e["map_b_int"] in owned_maps
        ]
        receipt["verification"] = {
            "z3ed_validate_rc": val.returncode,
            "bfs_reachability": bfs,
            "owned_seam_errors": owned_seam_errs,
            "global_seam_error_pairs": seams["seam_error_pair_count"],
        }

    receipt_path = stage_dir / f"staged_goron_crenel_{variant}_receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n")
    return out_rom, receipt


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True, help="Private read-only copy of 7338991e base ROM")
    ap.add_argument("--variant", choices=("v1", "v2"), default="v1", help="Layout variant (default: v1 Recommended Pick)")
    ap.add_argument("--dry-run", action="store_true", help="Compute edit counts & print summary without writing")
    ap.add_argument("--stage-dir", type=Path, default=None, help="Disposable non-repo, non-.yazeproj output directory")
    ap.add_argument("--close-deku-seam", action="store_true", help="Also preview @deku-village-npcs #13 $A8/$A9 y=31 closure")
    ap.add_argument("--allow-any-rom", action="store_true", help="Skip strict 7338991e sha256 check")
    ap.add_argument("--no-verify", action="store_true", help="Skip post-stage validate/BFS/seam verification")
    args = ap.parse_args(argv)

    if args.dry_run:
        rom_bytes = args.rom.read_bytes()
        plan = plan_edits(rom_bytes, args.variant, close_deku_seam=args.close_deku_seam)
        summary = {
            "mode": "DRY-RUN",
            "variant": plan["variant"],
            "in_sha256": plan["in_sha256"],
            "sw_tile_edits": plan["sw_tile_edits"],
            "lw_tile_edits": plan["lw_tile_edits"],
            "rock_meat_spots": plan["rock_meat_spots"],
        }
        print(json.dumps(summary, indent=2))
        return 0

    if args.stage_dir is None:
        raise SystemExit("Pass --dry-run or --stage-dir <disposable_dir>")

    out_rom, receipt = stage_rom(
        args.rom,
        args.stage_dir,
        args.variant,
        close_deku_seam=args.close_deku_seam,
        allow_any_rom=args.allow_any_rom,
        verify=not args.no_verify,
    )
    print(f"[ok] Staged ({args.variant}): {out_rom} (sha256={receipt['out_sha256'][:16]})")
    print(f"     sw_edits={receipt['sw_tile_edits']} lw_edits={receipt['lw_tile_edits']} bank63_untouched={receipt['bank63_untouched']}")
    if "verification" in receipt:
        v = receipt["verification"]
        print(f"     validate_rc={v['z3ed_validate_rc']} bfs_all_passed={v['bfs_reachability']['all_passed']} "
              f"owned_seam_errors={v['owned_seam_errors']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
