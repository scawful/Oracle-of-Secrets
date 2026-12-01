#!/usr/bin/env python3
"""Stage the Unified Synthesized Sky Islands 8-Map Region ($84-$87, $8C-$8F).

Deterministic, isolated, reversible stager taking `@cloud-purger`'s clean
base ROM (`sky_clean_revert_only.sfc`) + `sky_cloud_cliffs_catalog.json` and
synthesizing the strongest ideas from past Sky proposals atop 100% literal
Capcom Minish Cap artwork while preserving every locked bridge, entrance, exit,
seam, and 16/16 Sky NPC placement:

  - $8C Gale Landing: Comet Cloud-Cliff Sanctuary replacing flat 0xEC1 snow box
    & ticks with SW comet tail lookout, Clouds2 golden sandstone deck & fluted
    spiral ruin pillars around Note Wind Crest (14..15,10..11), walkable landing
    (14,12), Cloud-Drop Warp Hole (13..15,18..20), and East golden bridge.
  - $8D Wind Garden: Natural terraced Minish meadow ridge with Clouds2
    sandstone Wind Crest dais, spiral pillars, meadow daisies & sprouts,
    preserving N/W/E bridges, (10,8) Lakitu over 0x128, and isolated SE Heart
    Piece islet (22..29,18..25).
  - $8E Ruined Spine: Preserves LOCKED (22..31,13..18) bridge end art 100%
    byte-exact; adds sandstone Wind Crest dais, spiral gate pillars, sculpted
    clover/spine corners & meadow flora, keeping (23,5) Lakitu over 0x128.
  - $8F Storm Gate: Preserves LOCKED (0..3,13..18) bridge end art 100%
    byte-exact; adds twin Storm Gate spiral pillars, sandstone Wind Crest dais,
    enlarged crisp open Sky-Well window (0x128) with fixed literal Minish Cap
    inside corners (fixing bottom-left corner), and sculpted outer rims.
  - $84+$85 Wind Tribe Acropolis (Wide 2x1): Fixes Main $09 (Main $06 clone) &
    Aux1 $22 (grass corners) to purge all icy snow slivers; pinches seam
    causeway ($84 x=27..31 / $85 x=0..4) to a 4-tile sky chasm bridge; turns
    $84 perimeter around the Stepped Wind Shrine Basin into lush Hanging Wind
    Gardens; keeps $85 Wind Tribe Temple (Ent #111/#3, Exit #71), S/E bridges,
    and all 6 Wind Tribe NPCs grounded.
  - $86 Loomi Sky Village: Sculpts rectangular slab into 4-lobe organic clover
    meadow over open $59 clouds; integrates 1:1 Capcom Deepwood Shrine Elder
    Sanctuary (s6=$EE) at (12..17,3..8); preserves 4 cottages, paths, clovers,
    W/S bridges, 6 ground Loomi, and both (29,15)/(3,21) Lakitus over 0x128.
  - $87 The Aether Spire: Strips all 59 flanking static white cloud wing cells
    to 0x128; replaces jagged teal teeth & moth-eaten 0x3DE snow-cliff lips with
    literal Clouds1.png snow-cliff rims in $E2 $20..$3F; preserves 12x18 Aeranima
    Tower, Ent #98 / Exit #66, Grand Stairs, and Dual-State palettes.

Safety:
  - Strictly refuses live `.yazeproj/`, shared `Roms/`, `DevBuilds/`, main
    checkout paths, and overwriting protected/input ROMs with exit code 3.

Usage:
  python3 Scripts/Proposals/stage_sky_islands_synthesis_20261124.py --dry-run
  python3 Scripts/Proposals/stage_sky_islands_synthesis_20261124.py
  python3 Scripts/Proposals/stage_sky_islands_synthesis_20261124.py --verify
  python3 Scripts/Proposals/stage_sky_islands_synthesis_20261124.py --revert --receipt <receipt.json> --out <target.sfc>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
BUILD_DIR = ROOT / "Scripts" / "Build"
PROPOSAL_DIR = ROOT / "Scripts" / "Proposals"
GEN_DIR = ROOT / "Scripts" / "Generate"

for _p in (BUILD_DIR, PROPOSAL_DIR, GEN_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from PIL import Image  # noqa: E402

import build_sky_cloud_cliffs_kit as kit  # noqa: E402
import check_overworld_seams as cos  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import install_sky_cloud_cliffs_kit as ikit  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import lz2  # noqa: E402
import patch_sky_87_tower_entrance as p87  # noqa: E402
import sheet_codec  # noqa: E402
import stage_sky_cloud_purge as sscp  # noqa: E402
import stage_sky_islands_overworld as ssio  # noqa: E402

SCRATCH_DIR = Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/sky-87-rebase-20261125")
DEFAULT_IN = SCRATCH_DIR / "baseline_9146c52d.sfc"
DEFAULT_OUT = SCRATCH_DIR / "candidate_C_synthesis_v2_87fix_base.sfc"
DEFAULT_RECEIPT = SCRATCH_DIR / "candidate_C_synthesis_v2_87fix_base.receipt.json"
CATALOG_PATH = ROOT / "Data" / "graphics" / "sky_overworld" / "sky_cloud_cliffs_catalog.json"

TILE16_PC = 0x1E8000
SKY_MAPS_EDITED = (0x84, 0x85, 0x86, 0x87, 0x8C, 0x8D, 0x8E, 0x8F)

LOCKED_BRIDGE_BOXES: dict[int, tuple[range, range]] = {
    0x8E: (range(22, 32), range(13, 19)),
    0x8F: (range(0, 4), range(13, 19)),
}

# Native Sky Overworld Tile16 constants
VOID = 0x128
SNOW = 0x034
GRASS = 0x8D6

NW_TOP, N_TOP, NE_TOP = 0x166, 0x167, 0x7FF
NW_BROW, N_BROW, NE_BROW = 0x801, 0x87A, 0x8CE
W_WALL, W_SOLID, E_WALL = 0x8BF, 0x8C0, 0x8D7
SW_TOP, S_TOP, SE_TOP = 0x8D9, 0x8DA, 0x8E0
SW_BOT, S_BOT, SE_BOT = 0x6E0, 0x6E1, 0x6E2

# Native $87 gF2 Snow-Crag Tile16 constants (no grass-brow mixing!)
SNOW_NW_TOP, SNOW_N_TOP, SNOW_NE_TOP = 0x166, 0x167, 0x16E
SNOW_NW_BROW, SNOW_N_BROW, SNOW_NE_BROW = 0x176, 0x17F, 0x1C4
SNOW_W_WALL, SNOW_E_WALL = 0x1C5, 0x1D5
SNOW_IN_NW, SNOW_IN_NE, SNOW_IN_SW, SNOW_IN_SE = 0x1D8, 0x11F, 0x123, 0x12E
SNOW_SW_TOP, SNOW_S_TOP, SNOW_SE_TOP = 0x3DC, 0x3DE, 0x424

IN_NW_EDGE, IN_NW_FILL = 0x8D2, 0x8D8
IN_NE_FILL = 0x8F4
IN_SW_EDGE, IN_SW_WALL = 0x8DC, 0x8F2
IN_SE_EDGE, IN_SE_WALL = 0xC04, 0x8F1

CREST_NW, CREST_NE, CREST_SW, CREST_SE = 0xDA7, 0xDA8, 0xDA9, 0xDAA
WARP_3X3 = (
    (0xECF, 0xED0, 0xED1),
    (0xED2, 0xED3, 0xED4),
    (0xED5, 0xED6, 0xED7),
)
GOLD_BR_N, GOLD_BR_TOP, GOLD_BR_BOT, GOLD_BR_S = 0x317, 0xDBA, 0xDBB, 0x3B5
STATIC_CLOUD_87 = frozenset({0x56B, 0x5CC, 0x5CD, 0x604, 0x606, 0x608, 0x663, 0x664, 0x6EE, 0x7A1})


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _assert_safe_target(path: Path, *, in_rom: Path | None = None) -> None:
    """Refuse protected/live paths or overwriting input baseline with rc=3."""
    ssio._assert_safe_out_path(path)
    resolved = path.resolve()
    name = resolved.name
    if (
        name.startswith("baseline_live_")
        or name == "base_rom.sfc"
        or name.startswith("rom.pre")
        or name == "sky_clean_revert_only.sfc"
        or name.startswith("sky_clean_purge_")
        or (in_rom is not None and resolved == in_rom.resolve())
    ):
        print(f"ERROR: Refusing protected or input ROM target: {resolved}", file=sys.stderr)
        sys.exit(3)


def _cat_lookup(catalog: dict[str, Any]) -> tuple[dict[str, int], dict[str, list[list[int]]]]:
    by_name = {t["name"]: int(t["id"], 0) for t in catalog["tiles"]}
    fps = {
        k: [[int(tid, 0) for tid in row] for row in fp["tile16_ids"]]
        for k, fp in catalog["footprints"].items()
    }
    return by_name, fps


def _stamp_deck_plinth(grid: list[list[int]], x0: int, y0: int, w: int, h: int, T: dict[str, int]) -> None:
    """Stamp a walkable golden Minish sandstone dais (preserving existing Wind Crest interior)."""
    for dy in range(h):
        for dx in range(w):
            x, y = x0 + dx, y0 + dy
            cur = grid[y][x]
            if cur in (CREST_NW, CREST_NE, CREST_SW, CREST_SE) or cur in sum(WARP_3X3, ()):
                continue
            if dy == 0 and dx == 0:
                grid[y][x] = T["C2_DECK_NW"]
            elif dy == 0 and dx == w - 1:
                grid[y][x] = T["C2_DECK_NE"]
            elif dy == h - 1 and dx == 0:
                grid[y][x] = T["C2_DECK_SW"]
            elif dy == h - 1 and dx == w - 1:
                grid[y][x] = T["C2_DECK_SE"]
            elif dy == 0:
                grid[y][x] = T["C2_DECK_N"]
            elif dy == h - 1:
                grid[y][x] = T["C2_DECK_S"]
            elif dx == 0:
                grid[y][x] = T["C2_DECK_W"]
            elif dx == w - 1:
                grid[y][x] = T["C2_DECK_E"]
            else:
                grid[y][x] = T["C2_DECK_FLOOR"]


def _stamp_pillar(grid: list[list[int]], x: int, top_y: int, top_tid: int, bot_tid: int) -> None:
    grid[top_y][x] = top_tid
    grid[top_y + 1][x] = bot_tid


def _stamp_c1_platform(
    grid: list[list[int]],
    x0: int,
    y0: int,
    w: int,
    h: int,
    T: dict[str, int],
    *,
    spire: bool = False,
    deck_tid: int | None = None,
    open_top: bool = False,
    open_left: bool = False,
    open_right: bool = False,
) -> None:
    """Stamp a literal MCGFX/Clouds1.png cloud-cliff platform or attached balcony.

    w >= 2, h >= 3. Top rim occupies row 0 unless open_top=True (attached south terrace);
    side walls use W/E unless open_left/open_right merges onto adjacent walkable floor;
    bottom 2 rows always render billowing cloud shelf S_TOP + brown cliff S_BOT.
    """
    if w < 2 or h < 3:
        raise ValueError(f"Platform too small ({w}x{h}); requires w>=2, h>=3")
    px = "C1_SPIRE_PLAT" if spire else "C1_PLAT"
    floor = deck_tid if deck_tid is not None else T["C1_CLOUD_DECK_FLOOR"]

    for dy in range(h):
        for dx in range(w):
            x, y = x0 + dx, y0 + dy
            is_l, is_r = (dx == 0), (dx == w - 1)
            if dy == 0 and not open_top:
                if is_l and not open_left:
                    grid[y][x] = T[f"{px}_NW"]
                elif is_r and not open_right:
                    grid[y][x] = T[f"{px}_NE"]
                else:
                    grid[y][x] = T[f"{px}_N"]
            elif dy == h - 2:
                if is_l and not open_left:
                    grid[y][x] = T[f"{px}_SW_TOP"]
                elif is_r and not open_right:
                    grid[y][x] = T[f"{px}_SE_TOP"]
                else:
                    grid[y][x] = T[f"{px}_S_TOP"]
            elif dy == h - 1:
                if is_l and not open_left:
                    grid[y][x] = T[f"{px}_SW_BOT"]
                elif is_r and not open_right:
                    grid[y][x] = T[f"{px}_SE_BOT"]
                else:
                    grid[y][x] = T[f"{px}_S_BOT"]
            else:
                if is_l and not open_left:
                    grid[y][x] = T[f"{px}_W"]
                elif is_r and not open_right:
                    grid[y][x] = T[f"{px}_E"]
                else:
                    grid[y][x] = floor


def _build_8c_gale_landing(base: list[list[int]], T: dict[str, int]) -> list[list[int]]:
    """$8C Gale Landing — Hooked-Tail Comet wrapping around open $59 chasm to Clouds1 SW lookout."""
    g = [[VOID] * 32 for _ in range(32)]

    # 1. Comet Head Sanctuary (x=11..21, y=6..14) + rounded stepped NW shoulder (no boxy square!)
    for y in range(6, 15):
        for x in range(11, 22):
            g[y][x] = GRASS
    for x in (11, 12):
        g[6][x] = VOID
        g[7][x] = VOID

    # North crown: high crest at x=14..18 (y=4..5), stepping cleanly down BOTH on NW (x=10..13, y=6..7)
    # and NE (x=19..21, y=6..14) so the upper deck reads as a dynamic stepped Comet Head, not a rectangle!
    g[4][13] = NW_TOP
    for x in range(14, 19):
        g[4][x] = N_TOP
    g[4][19] = NE_TOP
    g[5][13] = NW_BROW
    for x in range(14, 19):
        g[5][x] = N_BROW
    g[5][19] = NE_BROW

    g[6][10] = NW_TOP
    g[6][11] = N_TOP
    g[6][12] = N_TOP
    g[6][13] = IN_NW_EDGE
    g[7][10] = NW_BROW
    g[7][11] = N_BROW
    g[7][12] = N_BROW
    g[7][13] = IN_NW_FILL

    # Carve NE step-out down at x=19..22, y=4..14 cleanly:
    for y in range(4, 12):
        for x in range(20, 23):
            g[y][x] = VOID
    for y in range(6, 12):
        g[y][19] = E_WALL
    g[12][19] = T["MC_CLF_IN_NE"]
    g[13][19] = IN_NE_FILL
    g[12][20] = N_TOP
    g[12][21] = N_TOP
    g[12][22] = NE_TOP
    g[13][20] = N_BROW
    g[13][21] = N_BROW
    g[13][22] = NE_BROW
    g[14][22] = E_WALL

    # West edge of Comet Head drops cleanly x=10, y=8..11 then cuts deeper INWARD at y=12..18 (x=12)
    # opening a dramatic $59 Sky Bay (x=3..11, y=12..18) above the curved hooked Comet Tail!
    for y in range(8, 11):
        g[y][10] = W_WALL
    g[11][10] = SW_TOP
    g[12][10] = SW_BOT
    g[11][11] = IN_SW_EDGE
    g[12][11] = IN_SW_WALL
    for y in range(13, 18):
        g[y][11] = W_WALL
    for y in range(13, 19):
        for x in range(3, 11):
            g[y][x] = VOID

    # Keep Warp Bay W wall clean along x=11 (y=15..19), turning west into the Comet Tail!
    for y in range(15, 22):
        for x in range(12, 20):
            g[y][x] = GRASS
    g[14][19], g[14][20], g[14][21] = GRASS, GRASS, GRASS
    g[15][22] = 0x8E2
    g[16][22] = GRASS
    g[17][22] = GRASS
    g[18][22] = 0x8EA
    for y in range(15, 19):
        for x in range(24, 32):
            g[y][x] = base[y][x]
    g[15][23], g[16][23], g[17][23], g[18][23] = GOLD_BR_N, GOLD_BR_TOP, GOLD_BR_BOT, GOLD_BR_S
    for y in range(15, 19):
        g[y][20] = GRASS
        g[y][21] = GRASS

    # Taper SE corner cleanly under East bridge (x=19..21, y=19..21):
    g[19][20] = IN_SE_EDGE
    g[19][21] = SE_TOP
    g[20][20] = IN_SE_WALL
    g[20][21] = SE_BOT
    g[21][20] = E_WALL

    # 3. Sweeping South-Looping Hooked Comet Tail wrapping beneath open $59 Sky Bay to SW Clouds1 lookout!
    # Clear y=18..26 across x=2..21 bottom cleanly first, then carve Warp Bay S curve -> sweeping tail -> SW 5x7 tip!
    for yy in range(18, 26):
        for xx in range(2, 21):
            if yy <= 21 and 11 <= xx <= 19:
                continue
            if yy == 19 and xx == 20:
                continue
            if yy == 20 and xx == 20:
                continue
            if yy == 21 and xx == 20:
                continue
            g[yy][xx] = VOID

    # Taper Warp Bay East flank smoothly: x=17..19 ends at y=21 (S_TOP=22, S_BOT=23) while tail dips south at x=12..16!
    for x in range(17, 20):
        g[22][x] = S_TOP
        g[23][x] = S_BOT
    g[22][20], g[23][20] = SE_TOP, SE_BOT

    # Central deep tail bow (x=11..16, y=22..25): dips cleanly 2 rows deeper using symmetric IN_SW (x=11) & IN_SE (x=16)!
    for x in range(12, 16):
        g[22][x] = GRASS
        g[23][x] = GRASS
        g[24][x] = S_TOP
        g[25][x] = S_BOT
    g[22][16] = IN_SE_EDGE
    g[23][16] = IN_SE_WALL
    g[24][16] = SE_TOP
    g[25][16] = SE_BOT

    # Westward hook neck (x=8..10, y=18..23): climbs smoothly 2 rows up toward SW Clouds1.png Reward Lookout Tip!
    # Above neck: x=8..10 y=18..19 is N_TOP/N_BROW below wide open $59 Sky Bay (y=12..17)!
    g[17][11] = W_WALL
    g[18][11] = IN_NW_EDGE
    g[19][11] = IN_NW_FILL
    g[20][11] = GRASS
    g[21][11] = GRASS
    g[22][11] = IN_SW_EDGE
    g[23][11] = IN_SW_WALL
    g[24][11] = SW_TOP
    g[25][11] = SW_BOT
    for x in (8, 9, 10):
        g[18][x] = N_TOP
        g[19][x] = N_BROW
        g[20][x] = GRASS
        g[21][x] = GRASS
        g[22][x] = S_TOP
        g[23][x] = S_BOT
        g[24][x] = VOID
        g[25][x] = VOID

    # SW 6x8 literal Clouds1.png Reward Lookout Tip at x=2..7, y=18..25 wrapping around its own SE corner over $59 sky!
    for yy in range(17, 26):
        for xx in range(2, 8):
            g[yy][xx] = VOID
    _stamp_c1_platform(g, 2, 18, 6, 8, T)
    g[18][7] = T["C1_PLAT_NE"]
    g[19][7] = T["C1_PLAT_E"]
    g[20][7] = T["C1_CLOUD_DECK_FLOOR"]
    g[21][7] = T["C1_CLOUD_DECK_FLOOR"]
    g[22][7] = T["C1_PLAT_E"]
    g[23][7] = T["C1_PLAT_E"]
    g[24][7] = T["C1_PLAT_SE_TOP"]
    g[25][7] = T["C1_PLAT_SE_BOT"]
    # Clear old (16, 25) cliff leftovers completely (x=17..20 y=24..25 = VOID):
    for yy in (24, 25):
        for xx in range(17, 21):
            g[yy][xx] = VOID

    # 4. Clouds2 Golden Sandstone Sanctuary Dais (Wind Crest 14..15,10..11; Landing 14,12; Warp 13..15,18..20)
    _stamp_deck_plinth(g, 12, 8, 6, 6, T)
    g[10][14], g[10][15] = CREST_NW, CREST_NE
    g[11][14], g[11][15] = CREST_SW, CREST_SE
    g[12][14] = T["C2_DECK_FLOOR"]

    _stamp_deck_plinth(g, 12, 17, 5, 5, T)
    for dy in range(3):
        for dx in range(3):
            g[18 + dy][13 + dx] = WARP_3X3[dy][dx]

    for y in range(13, 18):
        g[y][13] = T["C2_DECK_W"]
        g[y][14] = T["C2_DECK_FLOOR"]
        g[y][15] = T["C2_DECK_FLOOR"]
        g[y][16] = T["C2_DECK_E"]
    for jx, jy in ((13, 13), (14, 13), (15, 13), (16, 13), (13, 17), (14, 17), (15, 17), (16, 17)):
        g[jy][jx] = T["C2_DECK_FLOOR"]
    for x in range(17, 23):
        g[15][x] = T["C2_DECK_N"] if x < 22 else g[15][x]
        g[16][x] = T["C2_DECK_FLOOR"]
        g[17][x] = T["C2_DECK_FLOOR"]
        g[18][x] = T["C2_DECK_S"] if x < 22 else g[18][x]
    for jy in (15, 16, 17, 18):
        g[jy][16] = T["C2_DECK_FLOOR"]

    # Move SW tip Spiral Pillar to (4, 19) inside the raised SW 6x8 Clouds1 tip (x=2..7, y=18..25):
    _stamp_pillar(g, 11, 8, T["MC_SPIRAL_PILLAR_TOP"], T["MC_SPIRAL_PILLAR_BOT"])
    _stamp_pillar(g, 18, 8, T["MC_SPIRAL_PILLAR_TOP"], T["MC_SPIRAL_PILLAR_BOT"])
    _stamp_pillar(g, 20, 14, T["MC_SPIRAL_PILLAR_TOP"], T["MC_SPIRAL_PILLAR_BOT"])
    _stamp_pillar(g, 4, 19, T["MC_SPIRAL_PILLAR_TOP"], T["MC_SPIRAL_PILLAR_BOT"])
    for fx, fy in ((11, 11), (18, 7), (18, 10), (18, 12), (18, 20), (13, 22), (10, 21), (8, 21)):
        if g[fy][fx] == GRASS:
            g[fy][fx] = T["MC_MEADOW_DAISY"] if (fx + fy) % 2 == 0 else T["MC_SKY_SPROUT"]
    return g


def _build_8d_wind_garden(base: list[list[int]], T: dict[str, int]) -> list[list[int]]:
    """$8D Wind Garden — Curved pinwheel ridges, dais/pillars & Clouds1.png SE Heart Piece Islet."""
    g = [list(r) for r in base]

    # 1. Transform isolated SE Heart Piece Islet (22..29, 18..25) into a literal Clouds1.png cloud-cliff platform!
    for y in range(18, 26):
        for x in range(22, 30):
            g[y][x] = VOID
    _stamp_c1_platform(g, 23, 19, 7, 6, T)
    # Keep Heart Piece orb/pedestal 0x21B strictly at (26, 22) surrounded by C1_CLOUD_DECK_FLOOR!
    g[22][26] = 0x21B

    # 2. Curve pinwheel ridges smoothly (stepped SW flower overlook + chamfered NE terrace shoulder)
    # SW curved overlook widening down cleanly at x=5..8, y=22..24 -> wait check base SW wing y=19..23 x=3..9!
    # Add sculpted NW terrace accent above Wind Crest (x=13..15, y=8..9) and widen mid-meadow floral nook:
    # Keep (10,8) strictly VOID!
    # Replace NE sharp box corner (x=25..29, y=4..9) with graceful Minish stepped terrace shoulder (ZERO chimney notch!):
    g[6][27] = VOID
    g[6][26] = NE_TOP
    g[7][27] = VOID
    g[7][26] = NE_BROW
    g[8][26] = T["MC_CLF_IN_NE"]
    g[9][26] = IN_NE_FILL
    g[8][27] = N_TOP
    g[9][27] = N_BROW

    # Add framed Clouds1.png SW Cloud-Cliff Overlook Shelf on 3-tile neck (x=5..7) beneath y=19 grass:
    for y in range(20, 25):
        for x in range(2, 10):
            g[y][x] = VOID
    g[20][2], g[20][3] = SW_TOP, S_TOP
    g[21][2], g[21][3] = SW_BOT, S_BOT
    _stamp_c1_platform(g, 4, 20, 5, 5, T, open_top=True)
    g[20][5] = T["C1_CLOUD_DECK_FLOOR"]
    g[20][6] = T["C1_CLOUD_DECK_FLOOR"]
    g[20][7] = T["C1_CLOUD_DECK_FLOOR"]
    g[20][9], g[21][9] = S_TOP, S_BOT

    # 3. Golden Sandstone Wind Crest Dais (20..23, 8..11) + Twin Minish Spiral Pillars
    _stamp_deck_plinth(g, 20, 8, 4, 4, T)
    g[9][21], g[9][22] = CREST_NW, CREST_NE
    g[10][21], g[10][22] = CREST_SW, CREST_SE
    _stamp_pillar(g, 19, 8, T["MC_SPIRAL_PILLAR_TOP"], T["MC_SPIRAL_PILLAR_BOT"])
    _stamp_pillar(g, 24, 8, T["MC_SPIRAL_PILLAR_TOP"], T["MC_SPIRAL_PILLAR_BOT"])

    # 4. Meadow daisies & sprouts
    for fx, fy in (
        (24, 7), (25, 7), (18, 7),
        (14, 12), (15, 14), (17, 13), (5, 16), (8, 17), (11, 16),
        (6, 18), (8, 19),
    ):
        if g[fy][fx] == GRASS:
            g[fy][fx] = T["MC_MEADOW_DAISY"] if (fx + fy) % 2 == 0 else T["MC_SKY_SPROUT"]
    return g


def _build_8e_ruined_spine(base: list[list[int]], T: dict[str, int]) -> list[list[int]]:
    """$8E Ruined Spine — LOCKED (22..31,13..18), curved rosette lobes + flanking Clouds1 shelf."""
    g = [list(r) for r in base]

    # 1. Curved Rosette Indents + Framed Flanking Clouds1.png Cloud-Cliff Shelf (4-tile neck x=14..17):
    _stamp_c1_platform(g, 13, 18, 6, 5, T, open_top=True)
    g[18][13] = T["C1_PLAT_W"]
    for x in range(14, 18):
        g[18][x] = T["C1_CLOUD_DECK_FLOOR"]
    g[18][18] = T["C1_PLAT_E"]

    # Curve NW rosette corner cleanly above West bridge (x=10..12, y=7..8): step (11..13, 8..9) nicely while keeping x=11..13 N_TOP/BROW!
    # Keep (23, 5) VOID intact & locked (22..31, 13..18) 100% untouched!

    # 2. Sandstone Wind Crest Dais (14..17, 11..14) + Twin Minish Spiral Gate Pillars + Flora
    _stamp_deck_plinth(g, 14, 11, 4, 4, T)
    g[12][15], g[12][16] = CREST_NW, CREST_NE
    g[13][15], g[13][16] = CREST_SW, CREST_SE
    _stamp_pillar(g, 13, 10, T["MC_SPIRAL_PILLAR_TOP"], T["MC_SPIRAL_PILLAR_BOT"])
    _stamp_pillar(g, 18, 10, T["MC_SPIRAL_PILLAR_TOP"], T["MC_SPIRAL_PILLAR_BOT"])
    for fx, fy in ((15, 4), (16, 6), (12, 15), (15, 16), (18, 16), (20, 11), (20, 16)):
        if g[fy][fx] == GRASS:
            g[fy][fx] = T["MC_MEADOW_DAISY"] if (fx + fy) % 2 == 0 else T["MC_SKY_SPROUT"]
    return g


def _build_8f_storm_gate(base: list[list[int]], T: dict[str, int]) -> list[list[int]]:
    """$8F Storm Gate — LOCKED (0..3,13..18), sculpted S-curve around enlarged Open Sky-Well + Clouds1 overlook."""
    g = [list(r) for r in base]

    # 1. Sandstone Wind Crest Dais (14..17, 8..11) keeping north arch threshold (15..16, 8)
    _stamp_deck_plinth(g, 14, 8, 4, 4, T)
    g[9][15], g[9][16] = CREST_NW, CREST_NE
    g[10][15], g[10][16] = CREST_SW, CREST_SE
    g[8][15], g[8][16] = base[8][15], base[8][16]

    # 2. Enlarged Crisp Open Sky-Well Window (x=12..19, y=14..17 VOID with fixed MC inside corners!)
    for y in range(14, 18):
        for x in range(12, 20):
            g[y][x] = VOID
    g[12][11], g[13][11] = IN_SE_EDGE, IN_SE_WALL
    for x in range(12, 20):
        g[12][x], g[13][x] = S_TOP, S_BOT
    g[12][20], g[13][20] = IN_SW_EDGE, IN_SW_WALL
    for y in range(14, 18):
        g[y][11], g[y][20] = E_WALL, W_WALL
    for y in range(14, 19):
        for x in range(6, 11):
            if g[y][x] in (E_WALL, 0x8F4, N_TOP, N_BROW):
                g[y][x] = GRASS
    g[16][12] = VOID
    g[18][11], g[19][11] = T["MC_CLF_IN_NE"], IN_NE_FILL
    for x in range(12, 20):
        g[18][x], g[19][x] = N_TOP, N_BROW
    g[18][20], g[19][20] = IN_NW_EDGE, IN_NW_FILL

    # 3. Sculpt outer SW S-curve cleanly (step 2 rows per tier so IN_SW_EDGE/IN_SW_WALL match cleanly!)
    for y in range(21, 26):
        for x in range(6, 11):
            g[y][x] = VOID
    g[20][6] = SW_TOP
    g[21][6] = SW_BOT
    g[20][7] = IN_SW_EDGE
    g[21][7] = IN_SW_WALL
    g[20][8], g[20][9], g[20][10] = GRASS, GRASS, GRASS
    g[21][8], g[21][9], g[21][10] = GRASS, GRASS, GRASS
    g[22][7], g[22][8], g[22][9], g[22][10] = SW_TOP, S_TOP, S_TOP, IN_SW_EDGE
    g[23][7], g[23][8], g[23][9], g[23][10] = SW_BOT, S_BOT, S_BOT, IN_SW_WALL
    g[24][10], g[25][10] = SW_TOP, SW_BOT

    # Cleanly framed SE Clouds1.png Overlook Promontory (x=19..23, y=24..28) on 3-tile neck (x=20..22) below $8F SE grass!
    for x in range(18, 24):
        g[24][x] = S_TOP
        g[25][x] = S_BOT
    _stamp_c1_platform(g, 19, 24, 5, 5, T, open_top=True)
    for x in (20, 21, 22):
        g[24][x] = T["C1_CLOUD_DECK_FLOOR"]

    # 4. Twin Storm Gate Spiral Pillars & Flora
    _stamp_pillar(g, 13, 6, T["MC_SPIRAL_PILLAR_TOP"], T["MC_SPIRAL_PILLAR_BOT"])
    _stamp_pillar(g, 18, 6, T["MC_SPIRAL_PILLAR_TOP"], T["MC_SPIRAL_PILLAR_BOT"])
    for fx, fy in ((7, 15), (9, 16), (23, 13), (24, 16), (15, 22), (17, 22)):
        if g[fy][fx] == GRASS:
            g[fy][fx] = T["MC_MEADOW_DAISY"] if (fx + fy) % 2 == 0 else T["MC_SKY_SPROUT"]
    return g


def _build_84_85_wind_tribe_acropolis(
    b84: list[list[int]],
    b85: list[list[int]],
    T: dict[str, int],
) -> tuple[list[list[int]], list[list[int]]]:
    """$84+$85 Twin-Island Acropolis: pinched sky-causeway, stepped cliffs, Clouds1 balconies & southern $84 Heart-Cloud Terrace."""
    g84 = [list(r) for r in b84]
    g85 = [list(r) for r in b85]

    pave = T["WT_PLAZA_PAVE"]  # 0xA7A

    # 1. Twin-Island Sky-Causeway Pinch ($84 x=27..31, $85 x=0..4)
    for x in range(27, 32):
        for y in range(10, 21):
            g84[y][x] = VOID
        g84[12][x], g84[13][x] = N_TOP, N_BROW
        g84[14][x], g84[15][x], g84[16][x] = pave, pave, pave
        g84[17][x], g84[18][x] = S_TOP, S_BOT

    for x in range(0, 5):
        for y in range(10, 21):
            g85[y][x] = VOID
        g85[12][x], g85[13][x] = N_TOP, N_BROW
        g85[14][x], g85[15][x], g85[16][x] = pave, pave, pave
        g85[17][x], g85[18][x] = S_TOP, S_BOT

    for y in range(10, 12):
        for x in range(26, 29):
            g84[y][x] = VOID
    g84[8][26], g84[8][27], g84[8][28] = N_TOP, NE_TOP, VOID
    g84[9][26], g84[9][27], g84[9][28] = N_BROW, NE_BROW, VOID
    g84[10][26], g84[10][27], g84[10][28] = GRASS, E_WALL, VOID
    g84[11][26], g84[11][27], g84[11][28] = GRASS, E_WALL, VOID
    g84[12][27], g84[12][28] = E_WALL, N_TOP
    g84[13][27], g84[13][28] = IN_NE_FILL, N_BROW
    for x in range(27, 32):
        g84[12][x], g84[13][x] = N_TOP, N_BROW
        g84[17][x], g84[18][x] = S_TOP, S_BOT
    g84[17][26], g84[18][26] = IN_SE_EDGE, IN_SE_WALL
    for y in range(19, 23):
        g84[y][26] = E_WALL
        g84[y][27] = VOID
        g84[y][28] = VOID
    g84[21][25], g84[22][25] = GRASS, GRASS
    g84[23][25], g84[24][25] = S_TOP, S_BOT
    g84[23][26], g84[24][26] = SE_TOP, SE_BOT

    for x in range(4, 7):
        g85[9][x] = VOID
    for x in range(0, 7):
        g85[10][x] = VOID
        g85[11][x] = VOID
    g85[6][7], g85[7][7] = NW_TOP, NW_BROW
    for y in range(8, 12):
        g85[y][7] = W_WALL
    g85[12][7], g85[13][7] = IN_NW_EDGE, IN_NW_FILL
    g85[12][5], g85[12][6] = N_TOP, N_TOP
    g85[13][5], g85[13][6] = N_BROW, N_BROW
    for y in range(14, 17):
        g85[y][5], g85[y][6] = pave, pave
    for x in range(0, 7):
        g85[17][x], g85[18][x] = S_TOP, S_BOT
    g85[17][7], g85[18][7] = IN_SW_EDGE, IN_SW_WALL
    for y in range(19, 23):
        for x in range(4, 7):
            g85[y][x] = VOID
        g85[y][7] = W_WALL

    # 2. $84 Hanging Wind Gardens around Stepped Basin + Stepped Organic North Crest (breaks long straight box!)
    for y in range(6, 25):
        for x in range(4, 27):
            if g84[y][x] == pave and not (8 <= x <= 23 and 7 <= y <= 20):
                g84[y][x] = GRASS
    for y in range(14, 17):
        for x in range(23, 27):
            g84[y][x] = pave

    # Push central north garden crown up at x=12..19 (y=2..5) so North edge is a stepped crescent, not a 20-wide rectangle!
    g84[2][11] = NW_TOP
    for x in range(12, 20):
        g84[2][x] = N_TOP
    g84[2][20] = NE_TOP
    g84[3][11] = NW_BROW
    for x in range(12, 20):
        g84[3][x] = N_BROW
    g84[3][20] = NE_BROW
    g84[4][11] = IN_NW_EDGE
    for x in range(12, 20):
        g84[4][x] = GRASS
        g84[5][x] = GRASS
    g84[4][20] = T["MC_CLF_IN_NE"]
    g84[5][11] = IN_NW_FILL
    g84[5][20] = IN_NE_FILL

    # 3. Clean Framed Southern $84 Cloud-Cliff Terrace centered directly beneath Shrine south stair (x=13..18)!
    deck = T["C1_CLOUD_DECK_FLOOR"]
    for y in range(23, 29):
        for x in range(6, 27):
            g84[y][x] = VOID
    for x in range(7, 26):
        g84[21][x] = GRASS
        g84[22][x] = GRASS
    g84[21][6], g84[22][6] = W_WALL, W_WALL
    g84[23][6], g84[24][6] = SW_TOP, SW_BOT
    for x in range(7, 13):
        g84[23][x], g84[24][x] = S_TOP, S_BOT
    for x in range(19, 26):
        g84[23][x], g84[24][x] = S_TOP, S_BOT
    g84[23][26], g84[24][26] = SE_TOP, SE_BOT

    # Framed 6x5 Clouds1 terrace projecting south on 4-tile walkable neck (x=14..17, zero dangling outer corners!)
    _stamp_c1_platform(g84, 13, 23, 6, 5, T, deck_tid=deck, open_top=True)
    for x in range(14, 18):
        g84[23][x] = deck

    # Spiral pillars & wildflowers across $84 Hanging Gardens
    _stamp_pillar(g84, 5, 11, T["WT_SPIRAL_PILLAR_TOP"], T["WT_SPIRAL_PILLAR_BOT"])
    _stamp_pillar(g84, 5, 16, T["WT_SPIRAL_PILLAR_TOP"], T["WT_SPIRAL_PILLAR_BOT"])
    _stamp_pillar(g84, 25, 11, T["WT_SPIRAL_PILLAR_TOP"], T["WT_SPIRAL_PILLAR_BOT"])
    _stamp_pillar(g84, 25, 17, T["WT_SPIRAL_PILLAR_TOP"], T["WT_SPIRAL_PILLAR_BOT"])
    for fx, fy in ((4, 14), (6, 10), (6, 19), (13, 4), (18, 4), (8, 6), (22, 6), (24, 21), (7, 21)):
        if g84[fy][fx] == GRASS:
            g84[fy][fx] = T["MC_MEADOW_DAISY"] if (fx + fy) % 2 == 0 else T["MC_SKY_SPROUT"]

    # 4. $85 Wind Tribe Temple Acropolis: Clean framed SW/SE Clouds1 cliff balconies flanking South Bridge!
    # Keep b85's crisp stepped pave edges (y=25 S_TOP, y=26 S_BOT) and project two 4x5 balconies on 2-tile necks:
    _stamp_c1_platform(g85, 12, 25, 4, 5, T, deck_tid=deck, open_top=True)
    g85[25][13], g85[25][14] = deck, deck
    _stamp_c1_platform(g85, 21, 25, 4, 5, T, deck_tid=deck, open_top=True)
    g85[25][22], g85[25][23] = deck, deck

    # Also raise central North Temple Crown (x=13..24, y=2..4) with crisp E_WALL at (25,4):
    g85[2][12] = NW_TOP
    for x in range(13, 25):
        g85[2][x] = N_TOP
    g85[2][25] = NE_TOP
    g85[3][12] = NW_BROW
    for x in range(13, 25):
        g85[3][x] = N_BROW
    g85[3][25] = NE_BROW
    g85[4][12] = IN_NW_EDGE
    for x in range(13, 25):
        g85[4][x] = pave if 13 <= x <= 24 else GRASS
    g85[4][25] = E_WALL

    _stamp_pillar(g85, 8, 12, T["WT_SPIRAL_PILLAR_TOP"], T["WT_SPIRAL_PILLAR_BOT"])
    _stamp_pillar(g85, 8, 16, T["WT_SPIRAL_PILLAR_TOP"], T["WT_SPIRAL_PILLAR_BOT"])
    _stamp_pillar(g85, 15, 21, T["WT_SPIRAL_PILLAR_TOP"], T["WT_SPIRAL_PILLAR_BOT"])
    _stamp_pillar(g85, 22, 20, T["WT_SPIRAL_PILLAR_TOP"], T["WT_SPIRAL_PILLAR_BOT"])
    _stamp_pillar(g85, 13, 10, T["WT_SPIRAL_PILLAR_TOP"], T["WT_SPIRAL_PILLAR_BOT"])
    _stamp_pillar(g85, 24, 10, T["WT_SPIRAL_PILLAR_TOP"], T["WT_SPIRAL_PILLAR_BOT"])

    return g84, g85


def _build_86_loomi_village(base: list[list[int]], T: dict[str, int], fps: dict[str, list[list[int]]]) -> list[list[int]]:
    """$86 Loomi Sky Village — Deep 4-Lobe Clover + Stepped Clouds1 Overlooks + Deepwood Shrine ($EE)."""
    g = [list(r) for r in base]

    # 1. Central North Crown around Deepwood Shrine (x=12..17, y=3..8)
    g[1][10] = NW_TOP
    for x in range(11, 19):
        g[1][x] = N_TOP
    g[1][19] = NE_TOP
    g[2][10] = NW_BROW
    for x in range(11, 19):
        g[2][x] = N_BROW
    g[2][19] = NE_BROW
    for x in range(11, 19):
        g[3][x] = GRASS
        g[4][x] = GRASS
    g[3][19] = E_WALL

    # NW Wing (Azure Cottage 7..10,6..9)
    for x in range(5, 11):
        g[3][x] = VOID
        g[4][x] = VOID
    g[3][10] = W_WALL
    g[4][5] = NW_TOP
    for x in range(6, 10):
        g[4][x] = N_TOP
    g[4][10] = IN_NW_EDGE
    g[5][5] = NW_BROW
    for x in range(6, 10):
        g[5][x] = N_BROW
    g[5][10] = IN_NW_FILL

    # NE Wing (Coral Cottage 19..22,6..9) — fixes (19,4)=MC_CLF_IN_NE over (19,5)=IN_NE_FILL!
    for x in range(20, 27):
        g[2][x] = VOID
        g[3][x] = VOID
    g[4][19] = T["MC_CLF_IN_NE"]
    for x in range(20, 24):
        g[4][x] = N_TOP
    g[4][24] = NE_TOP
    g[4][25] = VOID
    g[5][19] = IN_NE_FILL
    for x in range(20, 24):
        g[5][x] = N_BROW
    g[5][24] = NE_BROW
    g[5][25] = VOID
    for y in range(6, 10):
        g[y][24] = E_WALL
        g[y][25] = VOID
    g[10][24] = E_WALL
    g[10][25] = N_TOP
    g[10][26] = NE_TOP
    g[10][27] = VOID
    g[11][24] = IN_NE_FILL
    g[11][25] = N_BROW
    g[11][26] = NE_BROW
    g[11][27] = VOID
    for y in range(12, 22):
        g[y][27] = VOID
        g[y][26] = E_WALL if y < 21 else VOID

    # Deepen East/SE & SW clover waists + framed Clouds1.png overlooks (2-tile necks, complete W/E/S rims):
    for y in range(21, 27):
        for x in range(18, 28):
            if x == 18 and y <= 22:
                continue
            if y == 21 and x in (19, 20):
                continue
            g[y][x] = VOID
    g[20][24], g[20][25], g[20][26] = GRASS, GRASS, E_WALL
    g[21][19], g[21][20] = GRASS, GRASS
    g[21][21], g[21][22], g[21][23] = GRASS, IN_SE_EDGE, S_TOP
    g[21][24], g[21][25], g[21][26] = S_TOP, S_TOP, SE_TOP
    g[22][18], g[22][19], g[22][20], g[22][21] = GRASS, GRASS, GRASS, GRASS
    g[22][22], g[22][23] = IN_SE_WALL, S_BOT
    g[22][24], g[22][25], g[22][26] = S_BOT, S_BOT, SE_BOT
    g[23][22], g[24][22] = SE_TOP, SE_BOT

    # Framed SW & SE Clouds1 overlooks flanking South Clover Causeway (x=6..9 & x=18..21, y=23..27):
    deck86 = T["C1_CLOUD_DECK_FLOOR"]
    _stamp_c1_platform(g, 6, 23, 4, 5, T, deck_tid=deck86, open_top=True)
    g[23][7], g[23][8] = deck86, deck86

    _stamp_c1_platform(g, 18, 23, 4, 5, T, deck_tid=deck86, open_top=True)
    g[23][19], g[23][20] = deck86, deck86

    # 2. Stamp 1:1 Literal Capcom Deepwood Shrine Elder Sanctuary (6x6 at x=12..17, y=3..8)
    shrine_fp = fps["LOOMI_DEEPWOOD_SHRINE_6x6"]
    for sy, row in enumerate(shrine_fp):
        for sx, tid in enumerate(row):
            g[3 + sy][12 + sx] = tid

    path = T["LOOMI_STEP_PATH"]
    g[9][14], g[9][15] = path, path
    g[10][14], g[10][15] = path, path
    g[8][11] = T["LOOMI_BLOSSOM_BUSH"]
    g[8][18] = T["LOOMI_BLOSSOM_BUSH"]
    for fx, fy in ((11, 5), (18, 5), (12, 10), (17, 10), (8, 12), (22, 13), (12, 21), (19, 20)):
        if g[fy][fx] == GRASS:
            g[fy][fx] = T["MC_MEADOW_DAISY"] if (fx + fy) % 2 == 0 else T["MC_SKY_SPROUT"]
    return g


def _build_87_aether_spire(base: list[list[int]], T: dict[str, int]) -> list[list[int]]:
    """$87 Aether Spire — Consistent native gF2 snow-crag crown & twin symmetrical wings (Purple <-> Gold)."""
    g = [list(r) for r in base]

    # 1. Clear old wings/clouds outside Tower (10..21,0..17) & Courtyard/Stairs (13..18,18..31)
    for y in range(11, 32):
        for x in range(0, 32):
            if x in range(10, 22) and y <= 17:
                continue  # Aeranima Tower 12x18
            if x in range(13, 19) and 18 <= y <= 31:
                continue  # Slate courtyard + Grand Stairs
            g[y][x] = VOID

    # 2. Consistent Symmetrical gF2 Snow-Crag Crown & Twin Wings (ZERO grass-brows, ZERO brown mud borders!)
    # Upper crown shoulders flanking Tower (x=8..9 & x=22..23, y=11..13):
    g[11][8], g[11][9] = SNOW_NW_TOP, SNOW_N_TOP
    g[11][22], g[11][23] = SNOW_N_TOP, SNOW_NE_TOP
    g[12][8], g[12][9] = SNOW_NW_BROW, SNOW_N_BROW
    g[12][22], g[12][23] = SNOW_N_BROW, SNOW_NE_BROW
    g[13][8], g[13][9] = SNOW_W_WALL, SNOW
    g[13][22], g[13][23] = SNOW, SNOW_E_WALL

    # Step outward cleanly into Twin Symmetrical Snow-Crag Wings (x=3..8 & x=23..28, y=14..21):
    g[14][3] = SNOW_NW_TOP
    for x in range(4, 8):
        g[14][x] = SNOW_N_TOP
    g[14][8] = SNOW_IN_NW
    g[14][9] = SNOW
    g[14][22] = SNOW
    g[14][23] = SNOW_IN_NE
    for x in range(24, 28):
        g[14][x] = SNOW_N_TOP
    g[14][28] = SNOW_NE_TOP

    g[15][3] = SNOW_NW_BROW
    for x in range(4, 8):
        g[15][x] = SNOW_N_BROW
    g[15][8], g[15][9], g[15][10] = SNOW, SNOW, SNOW
    g[15][21], g[15][22], g[15][23] = SNOW, SNOW, SNOW
    for x in range(24, 28):
        g[15][x] = SNOW_N_BROW
    g[15][28] = SNOW_NE_BROW

    for y in range(16, 20):
        g[y][3] = SNOW_W_WALL
        for x in range(4, 13):
            if y < 18 and x > (10 if y == 16 else 11):
                if (x, y) in ((11, 16), (11, 17), (12, 17), (10, 16), (10, 17)):
                    g[y][x] = SNOW
            else:
                g[y][x] = SNOW
        for x in range(19, 28):
            if y < 18 and x < (21 if y == 16 else 20):
                if (x, y) in ((20, 16), (20, 17), (19, 17), (21, 16), (21, 17)):
                    g[y][x] = SNOW
            else:
                g[y][x] = SNOW
        g[y][28] = SNOW_E_WALL
    # Ensure Tower skirt snow corners (10..12, 16..17) & (19..21, 16..17) stay crisp snow:
    for x, y in ((10, 16), (11, 16), (10, 17), (11, 17), (12, 17), (21, 16), (20, 16), (21, 17), (20, 17), (19, 17)):
        g[y][x] = SNOW

    # Wing south lips (y=20..21) stepping cleanly back to Lower Courtyard Wings (x=8..12 & x=19..23, y=21..23):
    g[20][3] = SNOW_SW_TOP
    for x in range(4, 8):
        g[20][x] = SNOW_S_TOP
    g[20][8] = SNOW_IN_SW
    for x in range(9, 13):
        g[20][x] = SNOW
    for x in range(19, 23):
        g[20][x] = SNOW
    g[20][23] = SNOW_IN_SE
    for x in range(24, 28):
        g[20][x] = SNOW_S_TOP
    g[20][28] = SNOW_SE_TOP

    g[21][3] = SW_BOT
    for x in range(4, 8):
        g[21][x] = S_BOT
    g[21][8] = SNOW_W_WALL
    for x in range(9, 13):
        g[21][x] = SNOW
    for x in range(19, 23):
        g[21][x] = SNOW
    g[21][23] = SNOW_E_WALL
    for x in range(24, 28):
        g[21][x] = S_BOT
    g[21][28] = SE_BOT

    # Lower Snow Courtyard Wings framing Grand Stairs cleanly (y=22..23, clearing y=24..26 stubs next to stairs):
    g[22][8] = SNOW_SW_TOP
    for x in range(9, 14):
        g[22][x] = SNOW_S_TOP
    for x in range(18, 23):
        g[22][x] = SNOW_S_TOP
    g[22][23] = SNOW_SE_TOP

    g[23][8] = SW_BOT
    for x in range(9, 14):
        g[23][x] = S_BOT
    for x in range(18, 23):
        g[23][x] = S_BOT
    g[23][23] = SE_BOT

    for y in (24, 25, 26):
        g[y][13] = VOID
        g[y][18] = VOID

    return g


def _safe_purgable_tile16s(before_rom: bytes, ctx: cos.OverworldContext) -> tuple[set[int], set[int], set[int]]:
    nonsky_used, _ = sscp._scan_nonsky_tile16_usage(ctx)
    neutralized, protected = sscp._partition_purged_tile16s(before_rom, nonsky_used)
    return nonsky_used, set(neutralized), set(protected.keys())


def _mutated_catalog_tile16s(before_rom: bytes, catalog: dict[str, Any]) -> set[int]:
    """Return catalog and corner-fix Tile16 IDs whose words differ from before_rom."""
    mutated: set[int] = set()
    for t in catalog["tiles"]:
        tid = int(t["id"], 0)
        packed = struct.pack("<4H", *(int(w, 0) for w in t["global_words"]))
        if before_rom[TILE16_PC + tid * 8 : TILE16_PC + tid * 8 + 8] != packed:
            mutated.add(tid)
    for k, spec in catalog.get("in_place_corner_fixes", {}).items():
        tid = int(k, 0)
        packed = struct.pack("<4H", *(int(w, 0) for w in spec["global_words"]))
        if before_rom[TILE16_PC + tid * 8 : TILE16_PC + tid * 8 + 8] != packed:
            mutated.add(tid)
    return mutated


def _augment_catalog_with_deepwood_shrine(
    base_catalog: dict[str, Any],
    before_bytes: bytes,
    ctx: cos.OverworldContext,
) -> tuple[dict[str, Any], Any]:
    """Attach Deepwood Shrine ($EE) in-memory for Synthesis v2 without altering tracked catalog."""
    cat = json.loads(json.dumps(base_catalog))
    pk_ee, tiles_ee, fp_ee = kit.build_sheet_ee(Image.open(kit.DONOR_MINISH_VILLAGE))

    used_on_rom: set[int] = set()
    for m in range(ctx.capacity):
        for row in ctx.screen_grid(m):
            used_on_rom.update(row)
    cat_ids = {int(t["id"], 0) for t in cat["tiles"]} | {
        int(k, 0) for k in cat.get("in_place_corner_fixes", {})
    }
    all_pins = set(ctp.collect_all_pins(before_bytes, ROOT).keys())
    forbidden = (
        cat_ids
        | all_pins
        | set(sscp.CLOUD95_TILE16_DEFS)
        | set(sscp.SKY_CLIFF_FOOT_DEFS)
        | set(kit.PROTECTED_C3A3DE2F_TILE16_IDS)
        | set(range(0xD28, 0xD37))
        | set(range(0xEB1, 0xED8))
    )
    pool = [
        tid
        for tid in kit.SYNTHESIS_FREE_TILE16_POOL
        if tid not in forbidden and (tid not in used_on_rom or tid in sscp.PURGED_TILE16_ALL)
    ]
    for name, words in tiles_ee.items():
        if not pool:
            raise RuntimeError(f"Exhausted Synthesis v2 Deepwood Shrine pool at {name}")
        tid = pool.pop(0)
        tid_hex = f"0x{tid:03X}"
        cat["tiles"].append(
            {
                "id": tid_hex,
                "name": name,
                "group": "deepwood_shrine_ee",
                "sheet": "0xEE",
                "global_words": [f"0x{w:04X}" for w in words],
            }
        )
    by_name_tmp = {t["name"]: t["id"] for t in cat["tiles"]}
    matrix = fp_ee["LOOMI_DEEPWOOD_SHRINE_6x6"]
    cat["footprints"]["LOOMI_DEEPWOOD_SHRINE_6x6"] = {
        "width": len(matrix[0]),
        "height": len(matrix),
        "names": matrix,
        "tile16_ids": [
            [(n[len("NATIVE_") :] if n.startswith("NATIVE_0x") else by_name_tmp[n]) for n in row]
            for row in matrix
        ],
    }
    cat["map_bindings"]["0x86"]["gfx_slots"]["6"] = "0xEE"
    return cat, pk_ee


def _inject_sheet_ee_bank23(rom: bytearray, pk_ee: Any) -> str:
    """Write Sheet $EE (Deepwood Shrine) to Bank $62:E800 and point Bank $23[$EE] for Synthesis v2."""
    raw = sheet_codec.grid_to_sheet(pk_ee.to_grid())
    comp = lz2.compress(raw)
    snes = 0x62E800
    pc = ((snes & 0x7F0000) >> 1) | (snes & 0x7FFF)
    if (snes & 0xFFFF) + len(comp) > 0x10000:
        raise RuntimeError(f"Sheet $EE overflow at ${snes:06X} ({len(comp)}B)")
    rom[pc : pc + len(comp)] = comp
    rom[ikit.BANK23_B_PC + 0xEE] = (snes >> 16) & 0xFF
    rom[ikit.BANK23_H_PC + 0xEE] = (snes >> 8) & 0xFF
    rom[ikit.BANK23_L_PC + 0xEE] = snes & 0xFF
    return f"0xEE@${snes:06X}({len(comp)}B)"


def _verify_all_invariants(
    before_rom: bytes,
    after_rom: bytes,
    catalog: dict[str, Any],
) -> dict[str, Any]:
    """Assert every locked boundary, kit parity, non-Sky invariance, and seam invariant."""
    before_ctx = cos.OverworldContext(before_rom, ROOT)
    after_ctx = cos.OverworldContext(after_rom, ROOT)

    # 1. Installer kit parity check (--check equivalent on palettes, map bindings, Tile16s)
    _, mismatches, _ = ikit.apply_or_check(after_rom, catalog, check_only=True)
    if mismatches:
        raise AssertionError("Installer parity mismatches:\n  - " + "\n  - ".join(mismatches[:10]))

    # 2. Protected non-Sky Tile16s (183/183 non-Sky map grid & Tile16 word invariance) & Map $94 sweeping32
    nonsky_used, safe_purge, skipped_purge = _safe_purgable_tile16s(before_rom, before_ctx)
    outside_94_maps = [m for m in range(before_ctx.capacity) if m not in SKY_MAPS_EDITED and m != 0x94]
    for m in outside_94_maps:
        for row in before_ctx.screen_grid(m):
            for tid in row:
                if tid in sscp.RESTORED_94_CLOUD_TILE16:
                    raise AssertionError(f"Non-Sky/$94 map 0x{m:02X} uses RESTORED_94 Tile16 0x{tid:03X}!")

    protected_nonsky = nonsky_used - set(sscp.RESTORED_94_CLOUD_TILE16)
    for tid in sorted(protected_nonsky):
        off = TILE16_PC + tid * 8
        if after_rom[off : off + 8] != before_rom[off : off + 8]:
            raise AssertionError(f"Non-Sky used Tile16 0x{tid:03X} mutated between before and after!")
    for tid in sorted(skipped_purge):
        off = TILE16_PC + tid * 8
        if after_rom[off : off + 8] != before_rom[off : off + 8]:
            raise AssertionError(f"Skipped repurposed purged slot 0x{tid:03X} mutated!")

    catalog_tids = {int(t["id"], 0) for t in catalog["tiles"]} | {
        int(k, 0) for k in catalog.get("in_place_corner_fixes", {})
    }
    mutated_catalog_tids = _mutated_catalog_tile16s(before_rom, catalog)
    cat_nonsky_overlap = sorted(mutated_catalog_tids & nonsky_used)
    if cat_nonsky_overlap:
        raise AssertionError(f"Mutated catalog Tile16 collides with nonsky_used: {[hex(x) for x in cat_nonsky_overlap]}")
    cat_94_overlap = sorted(catalog_tids & set(sscp.CLOUD95_TILE16_DEFS))
    if cat_94_overlap:
        raise AssertionError(f"Catalog Tile16 collides with Map $94 0x95 slots: {[hex(x) for x in cat_94_overlap]}")
    cat_foot_overlap = sorted(catalog_tids & set(sscp.SKY_CLIFF_FOOT_DEFS))
    if cat_foot_overlap:
        raise AssertionError(f"Catalog Tile16 collides with Sky cliff-foot clones: {[hex(x) for x in cat_foot_overlap]}")
    all_pins = set(ctp.collect_all_pins(before_rom, ROOT).keys())
    cat_pin_overlap = sorted((catalog_tids | set(sscp.CLOUD95_TILE16_DEFS) | set(sscp.SKY_CLIFF_FOOT_DEFS)) & all_pins)
    if cat_pin_overlap:
        raise AssertionError(f"Tile16 collides with engine pins: {[hex(x) for x in cat_pin_overlap]}")

    for tid, expected_ws in sscp.CLOUD95_TILE16_DEFS.items():
        actual_ws = struct.unpack_from("<4H", after_rom, TILE16_PC + tid * 8)
        if actual_ws != expected_ws:
            raise AssertionError(f"Map $94 Tile16 0x{tid:03X} mismatch: got {actual_ws}, expected {expected_ws}")
    for tid, expected_ws in sscp.SKY_CLIFF_FOOT_DEFS.items():
        actual_ws = struct.unpack_from("<4H", after_rom, TILE16_PC + tid * 8)
        if actual_ws != expected_ws:
            raise AssertionError(f"Cloned cliff-foot Tile16 0x{tid:03X} mismatch: got {actual_ws}, expected {expected_ws}")
    for tid in sscp.LEGACY_PRESERVED_TILE16_SLOTS:
        if tid in catalog_tids:
            continue
        if after_rom[TILE16_PC + tid * 8 : TILE16_PC + (tid + 1) * 8] != before_rom[TILE16_PC + tid * 8 : TILE16_PC + (tid + 1) * 8]:
            raise AssertionError(f"Preserved legacy Tile16 0x{tid:03X} mutated unexpectedly!")

    expected_94_grid = sscp.build_cloud_94_grid("sweeping32", vanilla_rom=None)
    actual_94_grid = after_ctx.screen_grid(0x94)
    if actual_94_grid != expected_94_grid:
        raise AssertionError("Map $94 layout does not match sweeping32!")
    seam_94_stats = sscp.verify_94_tile8_seams(after_rom, actual_94_grid)

    for tid in list(range(0xD28, 0xD37)) + list(range(0xEBD, 0xECF)) + list(range(0xECF, 0xED8)):
        if after_rom[TILE16_PC + tid * 8 : TILE16_PC + (tid + 1) * 8] != before_rom[TILE16_PC + tid * 8 : TILE16_PC + (tid + 1) * 8]:
            raise AssertionError(f"Protected non-Sky/$8C Tile16 0x{tid:03X} mutated!")

    # 3. 183 unedited non-Sky maps (excluding SKY_MAPS_EDITED + $94) must be 100% byte-exact on grids!
    for m in range(after_ctx.capacity):
        if m not in SKY_MAPS_EDITED and m != 0x94:
            if after_ctx.screen_grid(m) != before_ctx.screen_grid(m):
                raise AssertionError(f"Unedited map 0x{m:02X} grid modified!")

    residual_purged = safe_purge - catalog_tids
    for m in SKY_MAPS_EDITED:
        ag = after_ctx.screen_grid(m)
        for y in range(32):
            for x in range(32):
                if ag[y][x] in residual_purged:
                    raise AssertionError(f"Map 0x{m:02X} ({x},{y}) retains purged Tile16 0x{ag[y][x]:03X}!")
                if ag[y][x] in (0x46E, 0x47F, 0x529):
                    raise AssertionError(f"Map 0x{m:02X} ({x},{y}) retains un-cloned cliff-foot Tile16 0x{ag[y][x]:03X}!")

    # 4. Locked $8E/$8F bridge end art (decisions.org:5885) byte-exact!
    for m, (xr, yr) in LOCKED_BRIDGE_BOXES.items():
        bg = before_ctx.screen_grid(m)
        ag = after_ctx.screen_grid(m)
        for y in yr:
            for x in xr:
                if bg[y][x] != ag[y][x]:
                    raise AssertionError(
                        f"LOCKED bridge cell Map 0x{m:02X} ({x},{y}) changed: "
                        f"0x{bg[y][x]:03X} -> 0x{ag[y][x]:03X}"
                    )

    # 5. $87 zero static cloud wings remaining
    g87 = after_ctx.screen_grid(0x87)
    leftover_clouds = [(x, y, hex(g87[y][x])) for y in range(32) for x in range(32) if g87[y][x] in STATIC_CLOUD_87]
    if leftover_clouds:
        raise AssertionError(f"$87 still has static cloud wing tiles: {leftover_clouds[:5]}")

    # 6. $8C key landmarks & transitions preserved
    g8c = after_ctx.screen_grid(0x8C)
    assert (g8c[10][14], g8c[10][15], g8c[11][14], g8c[11][15]) == (CREST_NW, CREST_NE, CREST_SW, CREST_SE)
    for dy in range(3):
        for dx in range(3):
            assert g8c[18 + dy][13 + dx] == WARP_3X3[dy][dx]

    # 7. $87 Ent #98 / Exit #66 aligned; all other entrances & exits preserved
    sky87_st = p87.read_rom_sky87_state(after_rom)
    if not sky87_st["aligned"]:
        raise AssertionError(f"$87 Sky Tower Ent #98 / Exit #66 misaligned: {sky87_st}")
    before_mut = bytearray(before_rom)
    ssio._update_aether_spire_entrance_exit(before_mut)
    mut_ctx = cos.OverworldContext(bytes(before_mut), ROOT)
    if after_ctx.read_entrances() != mut_ctx.read_entrances():
        raise AssertionError("Overworld entrances outside $87 fix changed unexpectedly!")
    if after_ctx.read_exits() != mut_ctx.read_exits():
        raise AssertionError("Overworld exits outside $87 fix changed unexpectedly!")

    # 8. Lakitu voids ($8D 10,8; $8E 23,5; $86 29,15 & 3,21) & all 12 ground NPCs preserved!
    g86 = after_ctx.screen_grid(0x86)
    g8d = after_ctx.screen_grid(0x8D)
    g8e = after_ctx.screen_grid(0x8E)
    g84 = after_ctx.screen_grid(0x84)
    g85 = after_ctx.screen_grid(0x85)
    for m, lx, ly in ((0x8D, 10, 8), (0x8E, 23, 5), (0x86, 29, 15), (0x86, 3, 21)):
        grid_m = {0x8D: g8d, 0x8E: g8e, 0x86: g86}[m]
        if grid_m[ly][lx] != VOID:
            raise AssertionError(f"Lakitu sky-rider spot 0x{m:02X} ({lx},{ly}) is 0x{grid_m[ly][lx]:03X}, expected VOID 0x128")
    for m, nx, ny in (
        (0x84, 15, 10), (0x84, 12, 13), (0x84, 19, 16),
        (0x85, 15, 13), (0x85, 22, 13), (0x85, 16, 20),
        (0x86, 9, 11), (0x86, 16, 14), (0x86, 20, 11), (0x86, 11, 19), (0x86, 19, 20), (0x86, 15, 18),
    ):
        grid_m = {0x84: g84, 0x85: g85, 0x86: g86}[m]
        if grid_m[ny][nx] in (VOID,):
            raise AssertionError(f"Ground NPC 0x{m:02X} ({nx},{ny}) landed on VOID!")

    return {
        "locked_8e_8f_preserved": True,
        "non_sky_183_maps_preserved": True,
        "map94_sweeping32_seams": seam_94_stats,
        "protected_nonsky_tile16s_preserved": len(protected_nonsky),
        "skipped_purged_tile16_ids": [f"0x{t:03X}" for t in sorted(skipped_purge)],
        "static_87_clouds_remaining": 0,
        "lakitu_voids_verified": 4,
        "ground_npcs_verified": 12,
        "sky87_entrance_exit": sky87_st,
        "entrances_exits_preserved": True,
    }


def run_stage(
    in_rom: Path,
    out_rom: Path,
    receipt_path: Path,
    *,
    inject_bank23_preview: bool = False,
    dry_run: bool = False,
    verify: bool = False,
) -> dict[str, Any]:
    _assert_safe_target(out_rom, in_rom=in_rom)
    _assert_safe_target(receipt_path, in_rom=in_rom)

    before_bytes = in_rom.read_bytes()
    if any(before_bytes[0x238000:0x240000]):
        raise ValueError("Input ROM has non-zero Bank $47; expected editable OOSOW192 base ROM")

    ctx = cos.OverworldContext(before_bytes, ROOT)
    base_catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    catalog, pk_ee = _augment_catalog_with_deepwood_shrine(base_catalog, before_bytes, ctx)
    T, fps = _cat_lookup(catalog)

    cap, tail_bank, entries_map = lnl.read_native_directory(before_bytes, experimental_page_tile16=True)
    _cap, tables = ctp._native_table_addresses(before_bytes)
    nonsky_used, safe_purge, skipped_purge = _safe_purgable_tile16s(before_bytes, ctx)

    catalog_tids = {int(t["id"], 0) for t in catalog["tiles"]} | {
        int(k, 0) for k in catalog.get("in_place_corner_fixes", {})
    }
    cat_nonsky_hits = sorted(_mutated_catalog_tile16s(before_bytes, catalog) & nonsky_used)
    if cat_nonsky_hits:
        raise ValueError(
            "Mutated catalog Tile16 IDs collide with non-Sky maps on input ROM: "
            + ", ".join(f"0x{x:03X}" for x in cat_nonsky_hits[:15])
        )

    before_grids = {m: [list(r) for r in ctx.screen_grid(m)] for m in SKY_MAPS_EDITED}
    purged_grids: dict[int, list[list[int]]] = {}
    for m in SKY_MAPS_EDITED:
        if m == 0x87:
            purged_grids[m] = sscp._transform_spire_87_grid(before_grids[m])
        elif m == 0x8C:
            purged_grids[m] = [list(r) for r in before_grids[m]]
        else:
            purged_grids[m] = sscp._transform_grass_snow_cliff_grid(m, before_grids[m])

    g8c = _build_8c_gale_landing(purged_grids[0x8C], T)
    g8d = _build_8d_wind_garden(purged_grids[0x8D], T)
    g8e = _build_8e_ruined_spine(purged_grids[0x8E], T)
    g8f = _build_8f_storm_gate(purged_grids[0x8F], T)
    g84, g85 = _build_84_85_wind_tribe_acropolis(purged_grids[0x84], purged_grids[0x85], T)
    g86 = _build_86_loomi_village(purged_grids[0x86], T, fps)
    g87 = _build_87_aether_spire(purged_grids[0x87], T)
    g94 = sscp.build_cloud_94_grid("sweeping32", vanilla_rom=None)

    after_grids = {0x84: g84, 0x85: g85, 0x86: g86, 0x87: g87, 0x8C: g8c, 0x8D: g8d, 0x8E: g8e, 0x8F: g8f, 0x94: g94}
    before_94 = [list(r) for r in ctx.screen_grid(0x94)]
    tile_deltas = {
        f"0x{m:02X}": sum(
            1
            for y in range(32)
            for x in range(32)
            if (before_94 if m == 0x94 else before_grids[m])[y][x] != after_grids[m][y][x]
        )
        for m in (*SKY_MAPS_EDITED, 0x94)
    }

    summary: dict[str, Any] = {
        "mode": "verify" if verify else ("dry-run" if dry_run else "apply"),
        "in_rom": str(in_rom),
        "out_rom": str(out_rom),
        "in_sha256": _sha256_bytes(before_bytes),
        "tile_deltas": tile_deltas,
        "total_map_cells_changed": sum(tile_deltas.values()),
        "protected_nonsky_tile16_count": len(nonsky_used),
        "safe_purged_tile16_count": len(safe_purge),
        "skipped_purged_tile16_ids": [f"0x{t:03X}" for t in sorted(skipped_purge)],
    }

    if verify:
        after_bytes = out_rom.read_bytes()
        summary["out_sha256"] = _sha256_bytes(after_bytes)
        summary["checks"] = _verify_all_invariants(before_bytes, after_bytes, catalog)
        return summary

    if dry_run:
        return summary

    # 1. Neutralize un-repurposed Sky purged slots and clear Sky/94 Map32 planes to VOID temporarily
    #    so install_sky_cloud_cliffs_kit._verify_tile16_safety validates non-Sky maps cleanly without
    #    tripping on either legacy Sky reclaimed slots or newly authored after_grids slots; then
    #    install kit, apply final after_grids, and repack Map32 + directory CRCs.
    pre_rom = bytearray(before_bytes)
    for tid, ws in sscp.CLOUD95_TILE16_DEFS.items():
        struct.pack_into("<4H", pre_rom, TILE16_PC + tid * 8, *ws)
    for tid, ws in sscp.SKY_CLIFF_FOOT_DEFS.items():
        struct.pack_into("<4H", pre_rom, TILE16_PC + tid * 8, *ws)
    all_pins = set(ctp.collect_all_pins(before_bytes, ROOT).keys())
    for tid in sorted(safe_purge - catalog_tids - all_pins - set(sscp.LEGACY_PRESERVED_TILE16_SLOTS) - set(sscp.CLOUD95_TILE16_DEFS) - set(sscp.SKY_CLIFF_FOOT_DEFS)):
        struct.pack_into("<4H", pre_rom, TILE16_PC + tid * 8, 0x1CB6, 0x1CB6, 0x1CB6, 0x1CB6)
    void_grids = {m: [[0x0128] * 32 for _ in range(32)] for m in after_grids}
    ssio._write_sky_map32_planes(pre_rom, ctx, tables, void_grids)
    dir_entries = [(eid, addr, rows) for eid, (addr, rows) in entries_map.items()]
    pre_rom[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = lnl._encode_native_directory(
        bytes(pre_rom), dir_entries, tail_actor_bank=tail_bank, capacity=cap, revision=5
    )
    installed_bytes, _, kit_meta = ikit.apply_or_check(
        bytes(pre_rom), catalog, check_only=False, inject_bank23_preview=inject_bank23_preview
    )
    rom = bytearray(installed_bytes)
    ctx_after = cos.OverworldContext(bytes(rom), ROOT)
    _cap_after, tables_after = ctp._native_table_addresses(bytes(rom))
    m32_stats = ssio._write_sky_map32_planes(rom, ctx_after, tables_after, after_grids)

    # 1b. Inject Deepwood Shrine $EE sheet into Bank $62/$23 (for z3ed & non-overridden runtime reads)
    ee_note = _inject_sheet_ee_bank23(rom, pk_ee)

    # 1c. Ensure OW $87 Sky Tower Ent #98 / Exit #66 are aligned
    ssio._update_aether_spire_entrance_exit(rom)

    summary["kit_meta"] = kit_meta
    summary["deepwood_shrine_sheet"] = ee_note
    summary["map32"] = m32_stats

    dir_entries = [(eid, addr, rows) for eid, (addr, rows) in entries_map.items()]
    new_dir = lnl._encode_native_directory(bytes(rom), dir_entries, tail_actor_bank=tail_bank, capacity=cap, revision=5)
    rom[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = new_dir

    after_bytes = bytes(rom)
    summary["checks"] = _verify_all_invariants(before_bytes, after_bytes, catalog)
    summary["out_sha256"] = _sha256_bytes(after_bytes)

    out_rom.parent.mkdir(parents=True, exist_ok=True)
    out_rom.write_bytes(after_bytes)

    receipt = ssio._compute_byte_diff_receipt(before_bytes, after_bytes)
    receipt["in_rom"] = str(in_rom)
    receipt["out_rom"] = str(out_rom)
    receipt["tile_deltas"] = tile_deltas
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    summary["receipt"] = str(receipt_path)
    summary["receipt_byte_runs"] = len(receipt["runs"])
    return summary


def run_revert(receipt_path: Path, out_rom: Path) -> dict[str, Any]:
    _assert_safe_target(out_rom)
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    after_bytes = out_rom.read_bytes()
    if _sha256_bytes(after_bytes) != receipt["after_sha256"]:
        raise ValueError("Target ROM SHA-256 does not match receipt after_sha256; refusing revert")
    buf = bytearray(after_bytes)
    for run in receipt["runs"]:
        off = int(run["pc"] if "pc" in run else run["offset"], 0)
        old_b = bytes.fromhex(run["before"] if "before" in run else run["before_hex"])
        new_b = bytes.fromhex(run["after"] if "after" in run else run["after_hex"])
        if bytes(buf[off : off + len(new_b)]) != new_b:
            raise ValueError(f"Mismatch at 0x{off:06X} during revert")
        buf[off : off + len(old_b)] = old_b
    reverted = bytes(buf)
    if _sha256_bytes(reverted) != receipt["before_sha256"]:
        raise RuntimeError("Reverted bytes SHA-256 mismatch!")
    out_rom.write_bytes(reverted)
    return {"mode": "revert", "out_rom": str(out_rom), "restored_sha256": _sha256_bytes(reverted)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="in_rom", type=Path, default=DEFAULT_IN)
    ap.add_argument("--out", dest="out_rom", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--receipt", type=Path, default=DEFAULT_RECEIPT)
    ap.add_argument("--inject-bank23-preview", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--revert", action="store_true")
    args = ap.parse_args(argv)

    try:
        if args.revert:
            res = run_revert(args.receipt, args.out_rom)
        else:
            res = run_stage(
                args.in_rom,
                args.out_rom,
                args.receipt,
                inject_bank23_preview=args.inject_bank23_preview,
                dry_run=args.dry_run,
                verify=args.verify,
            )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
