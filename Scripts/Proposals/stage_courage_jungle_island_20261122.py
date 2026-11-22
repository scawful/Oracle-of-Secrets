#!/usr/bin/env python3
"""Reversible, idempotent overworld stager for Shrine of Courage Jungle Island
(SW $A6/$A7/$AE/$AF) — Polished Option B: Misty Temple Terraces & Sunken Ruin Walk.

Features:
  - Packs 66 bespoke Yaze-editable 3BPP chars (36 in Sheet $6D, 30 in Sheet $6E) into
    ASM-unowned Bank $5C PC 0x2E5800..0x2E6400 and defines 24 J3-cleared Tile16 IDs
    (0x08A2..0x08AC, 0x08AE..0x08B8, 0x08BA..0x08BB; zero Row 7R stark-white tiles).
  - Sculpts cohesive stepped native $A6 jungle cliffs along the NW/North massif and
    East massif (exact same native cliff tiles as Scawful's NE Shrine temple),
    while preserving 100% of Scawful's NE temple (48 tiles), stairs (6 tiles),
    all 24 palm trees & boardwalk bridges, and coastline geometry.
  - Syncs Entrance 0x0C (rows 16/122 -> cy=6 0x036A/0x036C) & Exit 6 (py - 0x10 -> cy=7)
    and idempotently places 3 Deku Flower ($77) sprites (Day p1 + Night p2) on verified
    walkable pads including the 112px natural East Bay hover.
  - Strictly refuses writes to live .yazeproj, Roms/, or DevBuilds/.
  - Supports --mode apply|revert|dry-run with exact bit-for-bit undo manifest rollback.
"""
from __future__ import annotations

import argparse
from collections import deque
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Generate", "Scripts/Tools", "Scripts/Proposals"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import apply_lane_b_deku_swamp_20261121 as laneb  # noqa: E402
import build_courage_jungle_ow_art as art  # noqa: E402
import check_overworld_seams as cos  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import scene_intent_common as sic  # noqa: E402
import sheet_table  # noqa: E402

TARGET_MAPS: tuple[int, ...] = (0xA6, 0xA7, 0xAE, 0xAF)
ATLAS_MIN_GAP = 64  # smallest blank gap in a Map32 stream bank worth using
Z3ED_BIN = Path("/Users/scawful/.local/bin/z3ed")

# Entrance 0x0C (rows 16/122) & Exit 6 (Room $53) table PC offsets
ENT_SCREEN_PC = 0x0DB96F
ENT_POS_PC = 0x0DBA71
EXIT_ROOM_PC = 0x015D8A
EXIT_PY_PC = 0x015EC6

# 3 verified walkable Deku Flower ($77) pads on SW $A6 (parent 64x64 coords), Day p1 + Night p2
DEKU_FLOWER_PADS: tuple[tuple[int, int], ...] = (
    (52, 33),  # West sand shore of Scawful's natural East Bay -> 112px E hover across lagoon
    (59, 33),  # East Bay Bluff Mossy Dais -> 112px W return hover
    (42, 10),  # North Meadow Mossy Dais overlook before temple forecourt
)

# Protected Scawful jungle palm & boardwalk Tile16 range (never overwrite!)
PROTECTED_PALM_BRIDGE_TILES: frozenset[int] = frozenset(range(0x0F2C, 0x0F57))

# Protected bank spans (must stay 100% bit-identical)
BANK62_PC = (0x310000, 0x318000)
BANK63_PC = (0x318000, 0x320000)


def assert_safe_output_path(path: Path) -> None:
    """Hard guardrail: refuse writes to live .yazeproj, shared Roms/, DevBuilds/, or main repo."""
    resolved = path.expanduser().resolve()
    parts = set(resolved.parts)
    low = str(resolved).lower()
    if any(p.endswith(".yazeproj") for p in parts) and "scratch" not in low and "/tmp/" not in low and "/var/" not in low:
        raise ValueError(f"Refusing write inside live .yazeproj bundle: {resolved}")
    if "Roms" in parts and "scratch" not in low and "/tmp/" not in low and "/var/" not in low:
        raise ValueError(f"Refusing write inside shared Roms/ directory: {resolved}")
    if "DevBuilds" in parts:
        raise ValueError(f"Refusing write inside DevBuilds/: {resolved}")
    main_repo = Path("/Users/scawful/src/hobby/oracle-of-secrets").resolve()
    try:
        resolved.relative_to(main_repo)
        raise ValueError(f"Refusing write inside main checkout {main_repo}: {resolved}")
    except ValueError as exc:
        if "Refusing write" in str(exc):
            raise


def _read_64x64_grid(rom_bytes: bytes) -> list[list[int]]:
    ctx = cos.OverworldContext(rom_bytes)
    grid = [[0] * 64 for _ in range(64)]
    for mid, ox, oy in ((0xA6, 0, 0), (0xA7, 32, 0), (0xAE, 0, 32), (0xAF, 32, 32)):
        sg = ctx.screen_grid(mid)
        for y in range(32):
            for x in range(32):
                grid[oy + y][ox + x] = sg[y][x]
    return grid


def build_courage_jungle_grid(base_grid: list[list[int]]) -> list[list[int]]:
    """Construct the Polished Option B 64x64 Tile16 grid atop Scawful's live island."""
    g = [row[:] for row in base_grid]

    # 1. Border & Hygiene Fixes ONLY (preserves y=0 north seam with $9E/$9F 100% verbatim!)
    for x in range(1, 13, 2):
        if g[1][x] == 0xC80:
            g[1][x] = 0x2C3
    for (hx, hy) in ((0, 31), (0, 33), (0, 63), (63, 63)):
        g[hy][hx] = 0x2C3

    # 2. Stepped Native $A6 Jungle Cliff Massif along NW/North Edge (x=18..45, y=1..6)
    #    Uses Scawful's exact native NE temple cliff tiles (0x152, 0x16B, 0x0CB, 0x0C9, 0x156,
    #    0x53E, 0x53F, 0x0C7, 0x0C8) so the entire upper island reads as one cohesive mountain massif!
    # 2a. NW Headland Bluff (x=18..26, y=1..5)
    g[1][18] = 0x53E; g[2][18] = 0x53E
    g[3][18] = 0x0C7; g[4][18] = 0x0C7
    g[1][26] = 0x53F; g[2][26] = 0x53F
    g[3][26] = 0x0C8; g[4][26] = 0x0C8
    for x in range(19, 26):
        g[1][x] = 0x152
        g[2][x] = 0x16B
        g[3][x] = art.T16_VINE_CLIFF_TOP if x in (21, 22) else 0x0CB
        g[4][x] = art.T16_VINE_CLIFF_WALL if x in (21, 22) else 0x0C9
        g[5][x] = 0x156

    # 2b. Recessed Misty Ruin Sanctuary Alcove cliff back-wall (x=27..38, y=1..3)
    for x in range(27, 39):
        g[1][x] = art.T16_VINE_CLIFF_TOP if x in (29, 30, 35, 36) else 0x0CB
        g[2][x] = art.T16_VINE_CLIFF_WALL if x in (29, 30, 35, 36) else 0x0C9
        g[3][x] = 0x156

    # 2c. Central-North Stepped Cliff Shoulder joining Scawful's NE Shrine plateau at x=46 (x=39..45, y=1..6)
    g[1][39] = 0x53E; g[2][39] = 0x53E; g[3][39] = 0x53E
    g[4][39] = 0x0C7; g[5][39] = 0x0C7
    for x in range(40, 46):
        g[1][x] = 0x152
        g[2][x] = 0x152
        g[3][x] = 0x16B
        g[4][x] = art.T16_VINE_CLIFF_TOP if x in (41, 42) else 0x0CB
        g[5][x] = art.T16_VINE_CLIFF_WALL if x in (41, 42) else 0x0C9
        g[6][x] = 0x156

    # 3. NE Shrine of Courage Cliff Flanks (y=7..8): native-rock vines seamlessly draped on 0x0CB/0x0C9!
    #    100% preserves all 48 temple tiles (x=50..57, y=1..6) and 6 stair tiles (x=53..54, y=7..9).
    for vx in (48, 49, 58, 59):
        g[7][vx] = art.T16_VINE_CLIFF_TOP
        g[8][vx] = art.T16_VINE_CLIFF_WALL

    # 4. Thick Stepped East Jungle Cliff Massif (x=59..63, y=6..50)
    # 4a. Seamless NE-to-East Cliff Wrap (x=61..62 extends the NE temple massif down y=6..23!)
    g[6][61] = 0x152; g[6][62] = 0x152
    for y in range(7, 23):
        g[y][61] = 0x53E
        g[y][62] = 0x152
        g[y][63] = 0x0CE

    # 4b. North East-Bay Cliff Spur (y=23..28, x=58..63) — AIRTIGHT natural North Bypass Seal!
    g[23][59] = 0x1C1; g[23][60] = 0x1C2; g[23][61] = 0x154; g[23][62] = 0x152; g[23][63] = 0x0CE
    g[24][59] = 0x53E; g[24][60] = 0x152; g[24][61] = 0x152; g[24][62] = 0x152; g[24][63] = 0x0CE
    g[25][59] = 0x53E; g[25][60] = 0x16B; g[25][61] = 0x16B; g[25][62] = 0x16B; g[25][63] = 0x0CE
    g[26][59] = 0x0C7; g[26][60] = art.T16_VINE_CLIFF_TOP; g[26][61] = 0x0CB; g[26][62] = 0x0CB; g[26][63] = 0x0CE
    g[27][58] = art.T16_MOSS_BOULDER  # flush against (57,27) 0xF65 East Bay rim — airtight!
    g[27][59] = 0x0C7; g[27][60] = art.T16_VINE_CLIFF_WALL; g[27][61] = 0x0C9; g[27][62] = 0x0C9; g[27][63] = 0x0CE
    g[28][60] = 0x156; g[28][61] = 0x156; g[28][62] = 0x53E; g[28][63] = 0x0CE

    # 4c. East Bay Sanctuary Bluff Back-Cliff Wall (y=29..39, x=62..63)
    #     Leaves x=58..61 wide open for the 112px Deku Flower hover landing & secret idol shrine!
    for y in range(29, 40):
        g[y][62] = 0x53E
        g[y][63] = 0x0CE

    # 4d. South East-Bay Cliff Spur & SE Massif (y=40..50, x=58..63) — AIRTIGHT South Bypass Seal!
    g[40][58] = art.T16_LOG_LEFT
    g[40][59] = art.T16_LOG_RIGHT
    g[40][60] = 0x1C1; g[40][61] = 0x1C2; g[40][62] = 0x154; g[40][63] = 0x0CE
    for y in range(41, 47):
        g[y][60] = 0x53E
        g[y][61] = 0x152
        g[y][62] = 0x152
        g[y][63] = 0x0CE
    g[47][60] = 0x53E; g[47][61] = 0x16B; g[47][62] = 0x16B; g[47][63] = 0x0CE
    g[48][60] = 0x0C7; g[48][61] = art.T16_VINE_CLIFF_TOP; g[48][62] = 0x0CB; g[48][63] = 0x0CE
    g[49][60] = 0x0C7; g[49][61] = art.T16_VINE_CLIFF_WALL; g[49][62] = 0x0C9; g[49][63] = 0x0CE
    g[50][61] = 0x156; g[50][62] = 0x156; g[50][63] = 0x0CE

    # 5. West Coastal Pinch Seal (organic shipwreck cask + warm mossy boulder on x=8..9, y=34)
    g[34][8] = art.T16_SAND_CASK
    g[34][9] = art.T16_MOSS_BOULDER

    # 6. South Wreck Cove (visual storytelling ONLY — zero theft! Preserves ALL 24 palms!)
    #    Nudges 8 south sand-bar tiles 1 row S at x=33..42 to nestle the 4x2 Capcom Shipwreck Bow + 2-tile Pier!
    for x in range(34, 42):
        g[56][x] = 0xC82
        g[57][x] = 0xB10
    g[55][33] = 0xC82; g[56][33] = 0xB07; g[57][33] = 0xB0E
    g[56][42] = 0x542; g[57][42] = 0xB08

    g[55][34] = art.T16_WRECK_TL
    g[55][35] = art.T16_WRECK_TC
    g[55][36] = art.T16_WRECK_TC_R
    g[55][37] = art.T16_WRECK_TR
    g[56][34] = art.T16_WRECK_BL
    g[56][35] = art.T16_WRECK_BC
    g[56][36] = art.T16_WRECK_BC_R
    g[56][37] = art.T16_WRECK_BR
    g[55][38] = art.T16_SAND_CASK
    # (39, 55) stays open walkable 0xC82 sand beside the 2-tile wooden boat pier (40..41, 56..57)!
    g[56][40] = 0xF57; g[56][41] = 0xF57
    g[57][40] = 0xF5B; g[57][41] = 0xF5B
    # Subtle shipwreck debris cask on SW sand pocket (21, 45)
    g[45][21] = art.T16_SAND_CASK

    # 7. Misty Ruin Sanctuary Alcove (x=28..37, y=4..8)
    g[4][32] = art.T16_IDOL_TOP; g[5][32] = art.T16_IDOL_BOT
    g[4][30] = art.T16_RUIN_COL_TOP; g[5][30] = art.T16_RUIN_COL_BOT
    g[4][34] = art.T16_RUIN_COL_TOP; g[5][34] = art.T16_RUIN_COL_BOT
    for (fx, fy) in ((31, 5), (33, 5), (31, 6), (32, 6), (33, 6)):
        g[fy][fx] = art.T16_MOSSY_FLAGSTONE

    # 8. NE Shrine of Courage Ruined Temple Colonnade & Forecourt (x=42..60, y=7..13)
    g[10][51] = art.T16_IDOL_TOP; g[11][51] = art.T16_IDOL_BOT
    g[10][56] = art.T16_IDOL_TOP; g[11][56] = art.T16_IDOL_BOT
    g[10][48] = art.T16_RUIN_COL_TOP; g[11][48] = art.T16_RUIN_COL_BOT
    g[10][59] = art.T16_RUIN_COL_TOP; g[11][59] = art.T16_RUIN_COL_BOT
    g[7][44] = art.T16_RUIN_COL_TOP; g[8][44] = art.T16_RUIN_COL_BOT
    # Organic octagonal Somaria Rune Plinth centered in the forecourt approach
    g[11][46] = art.T16_SOMARIA_PLINTH
    # Broken warm-sandstone Mossy Temple Flagstones framing the stair approach & plinth
    for (fx, fy) in (
        (52, 10), (53, 10), (54, 10), (55, 10),
        (52, 11), (53, 11), (54, 11), (55, 11),
        (53, 12), (54, 12), (49, 11), (47, 11), (45, 11), (44, 9),
    ):
        if g[fy][fx] == 0x034:
            g[fy][fx] = art.T16_MOSSY_FLAGSTONE

    # 9. Winding Warm Sandstone Stepping-Stone Walk (NW meadow -> Ruin Alcove -> Temple Forecourt)
    for (sx, sy) in (
        (23, 9), (25, 9), (27, 8), (29, 8), (32, 7), (35, 7),
        (37, 8), (39, 9), (41, 10), (43, 10), (50, 12), (57, 12),
    ):
        if g[sy][sx] == 0x034:
            g[sy][sx] = art.T16_STEPPING_STONES

    # 10. East Bay Secret Ruin Sanctuary (x=58..61, y=29..38 — rewarded via 112px Deku Hover!)
    g[31][60] = art.T16_IDOL_TOP; g[32][60] = art.T16_IDOL_BOT
    g[30][61] = art.T16_RUIN_COL_TOP; g[31][61] = art.T16_RUIN_COL_BOT
    for (fx, fy) in ((59, 32), (60, 33), (60, 34)):
        if g[fy][fx] == 0x034:
            g[fy][fx] = art.T16_MOSSY_FLAGSTONE

    # 11. Warm Sandstone Mossy Deku Daises on verified walkable grass
    g[33][59] = art.T16_DEKU_DAIS  # East Bay Bluff landing/return Dais
    g[10][42] = art.T16_DEKU_DAIS  # North Meadow overlook Dais
    g[7][20] = art.T16_DEKU_DAIS   # NW Meadow Dais under NW cliff bluff

    # 12. Natural Accent Boulders, Emerald Ferns & Crimson Hibiscus (strictly on open 0x034 grass!)
    for (bx, by) in ((19, 6), (27, 4), (60, 14), (58, 18)):
        if g[by][bx] == 0x034:
            g[by][bx] = art.T16_MOSS_BOULDER

    ferns = (
        (18, 5), (26, 5), (39, 6), (59, 28), (60, 50),
        (22, 6), (25, 6), (28, 5), (36, 4), (37, 5), (40, 7), (42, 7), (46, 9),
        (21, 9), (26, 10), (34, 9), (49, 10), (57, 10), (60, 12),
        (59, 15), (60, 17), (58, 20), (59, 21), (58, 30), (61, 34), (58, 36), (60, 37),
        (58, 43), (59, 46), (59, 49),
    )
    hibiscus = (
        (24, 7), (29, 6), (35, 6), (38, 7), (45, 9), (47, 10),
        (52, 12), (55, 12), (60, 13), (59, 19), (59, 35), (60, 36), (58, 45),
    )
    for (x, y) in ferns:
        if g[y][x] == 0x034:
            g[y][x] = art.T16_JUNGLE_FERN
    for (x, y) in hibiscus:
        if g[y][x] == 0x034:
            g[y][x] = art.T16_HIBISCUS

    return g


def verify_grid_invariants(
    base_grid: list[list[int]],
    new_grid: list[list[int]],
    rom_bytes: bytes,
) -> dict[str, Any]:
    """Verify protected landmarks, BFS reachability, sealed bypasses, and 112px East Bay hover."""
    # 1. NE Temple facade (48 tiles) + staircase (6 tiles) preserved 100% verbatim
    temple_ok = all(new_grid[y][x] == base_grid[y][x] for y in range(1, 7) for x in range(50, 58))
    stairs_ok = all(new_grid[y][x] == base_grid[y][x] for y in range(7, 10) for x in (53, 54))
    assert temple_ok, "NE Shrine of Courage temple facade (x=50..57, y=1..6) was modified!"
    assert stairs_ok, "NE Shrine of Courage staircase (x=53..54, y=7..9) was modified!"

    # 2. ALL 24 palms & boardwalk tiles preserved 100% verbatim
    palms_ok = True
    palm_count = 0
    for y in range(64):
        for x in range(64):
            if base_grid[y][x] in PROTECTED_PALM_BRIDGE_TILES:
                palm_count += 1
                if new_grid[y][x] != base_grid[y][x]:
                    palms_ok = False
    assert palms_ok, "Protected palm/boardwalk tile was overwritten!"

    # 3. North seam y=0 preserved 100% verbatim
    north_seam_ok = all(new_grid[0][x] == base_grid[0][x] for x in range(64))
    assert north_seam_ok, "North border seam y=0 was modified!"

    # 4. Walkability map from effective Tile16 words (global entry 400 + Rev 5 record 413 page_tile16)
    t16 = sic.decode_tile16_table(rom_bytes)
    page_t16 = cos.load_page_tile16_overrides(rom_bytes, 192)
    ow_tt = rom_bytes[sic.PC_TILETYPE : sic.PC_TILETYPE + 512]
    walk_ok_tts = {0x00, 0x48, 0x40}

    def page_for_xy(x: int, y: int) -> int:
        if y < 32:
            return 0xA6 if x < 32 else 0xA7
        return 0xAE if x < 32 else 0xAF

    def is_walkable_at(x: int, y: int) -> bool:
        tid = new_grid[y][x]
        words = page_t16.get((page_for_xy(x, y), tid), t16[tid])
        return all(ow_tt[w & 0x1FF] in walk_ok_tts for w in words)

    # BFS from South Wreck Cove beach landing (40, 55) -> NE Temple stair top (53, 7)
    start = (40, 55)
    goal = (53, 7)
    assert is_walkable_at(*start), f"Start {start} tile 0x{new_grid[start[1]][start[0]]:04X} not walkable!"
    assert is_walkable_at(*goal), f"Goal {goal} tile 0x{new_grid[goal[1]][goal[0]]:04X} not walkable!"

    seen: set[tuple[int, int]] = {start}
    q: deque[tuple[int, int]] = deque([start])
    while q:
        cx, cy = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = cx + dx, cy + dy
            if 0 <= nx < 64 and 0 <= ny < 64 and (nx, ny) not in seen:
                if is_walkable_at(nx, ny):
                    seen.add((nx, ny))
                    q.append((nx, ny))

    temple_reachable = goal in seen
    assert temple_reachable, "BFS failed: NE Temple stair top (53,7) not reachable from South Wreck Beach (40,55)!"

    # 5. East grass corridor x=58..63 sealed cleanly at BOTH north (y=27) & south (y=40) cliff spurs
    east_north_spur_sealed = all(not is_walkable_at(x, 27) for x in range(58, 64))
    east_south_spur_sealed = all(not is_walkable_at(x, 40) for x in range(58, 64))
    assert east_north_spur_sealed, "East massif north cliff spur (y=27, x=58..63) has a walkable gap!"
    assert east_south_spur_sealed, "East massif south cliff spur (y=40, x=58..63) has a walkable gap!"

    # 6. West coastal pinch (8..9, 34) sealed
    west_pinch_sealed = (not is_walkable_at(8, 34)) and (not is_walkable_at(9, 34))
    assert west_pinch_sealed, "West coastal bypass pinch (8..9, 34) is not sealed!"

    # 7. East Bay 112px Deku Flower Hover corridor (52, 33) <-> (59, 33):
    #    Both endpoints walkable, (52,33) reachable on foot, intermediate tiles (53..58, 33) have 0 solid blockers
    assert (52, 33) in seen, "East Bay west launch pad (52,33) not reachable on foot!"
    assert is_walkable_at(59, 33), "East Bay landing Dais (59,33) not walkable!"
    hover_span_px = (59 - 52) * 16
    assert hover_span_px == 112
    # Intermediate tiles at y=33, x=53..58 must be water/sand/rim (not solid cliff walls)
    solid_hover_blockers = [
        (x, hex(new_grid[33][x]))
        for x in range(53, 59)
        if new_grid[33][x] in (0x0CB, 0x0C9, 0x156, 0x53E, 0x0CE, art.T16_MOSS_BOULDER, art.T16_RUIN_COL_TOP, art.T16_RUIN_COL_BOT)
    ]
    assert not solid_hover_blockers, f"Solid blockers in 112px East Bay hover corridor: {solid_hover_blockers}"

    # 8. All 3 Deku Flower pads walkable
    for px, py in DEKU_FLOWER_PADS:
        assert is_walkable_at(px, py), f"Deku Flower pad ({px},{py}) tile 0x{new_grid[py][px]:04X} not walkable!"

    unchanged = sum(1 for y in range(64) for x in range(64) if new_grid[y][x] == base_grid[y][x])
    return {
        "temple_preserved": temple_ok,
        "stairs_preserved": stairs_ok,
        "palms_and_bridges_preserved": palms_ok,
        "protected_palm_bridge_tiles": palm_count,
        "north_seam_preserved": north_seam_ok,
        "bfs_temple_reachable": temple_reachable,
        "east_north_spur_sealed": east_north_spur_sealed,
        "east_south_spur_sealed": east_south_spur_sealed,
        "west_coastal_pinch_sealed": west_pinch_sealed,
        "east_bay_hover_px": hover_span_px,
        "preserved_tiles": unchanged,
        "changed_tiles": 4096 - unchanged,
        "preserved_pct": round(unchanged * 100.0 / 4096.0, 2),
    }


def _lz2_stream_len(buf: bytes | bytearray, pc: int) -> int:
    pos = pc
    while pos < len(buf):
        b = buf[pos]
        if b == 0xFF:
            return (pos - pc) + 1
        cmd = (b >> 5) & 7
        length = (b & 0x1F) + 1
        pos += 1
        if cmd == 7:
            cmd = (b >> 2) & 7
            length = (((b & 3) << 8) | buf[pos]) + 1
            pos += 1
        if cmd == 0:
            pos += length
        elif cmd == 1:
            pos += 1
        elif cmd == 2:
            pos += 2
        elif cmd == 3:
            pos += 1
        else:
            pos += 2
    raise ValueError("Unterminated LZ2 stream")


def _write_grid_and_entrances(buf: bytearray, after_grid: list[list[int]], before_bytes: bytes) -> dict[str, Any]:
    ctx = cos.OverworldContext(before_bytes)
    cap, tab, entries = lnl.read_native_directory(before_bytes, experimental_page_tile16=True)
    hi_base = ctx.native_tables["map32_high"]
    lo_base = ctx.native_tables["map32_low"]

    used_t32: set[int] = set()
    for m in range(ctx.capacity):
        p_hi = ctp.read_u24(buf, hi_base + m * 3) if m >= 0xA0 else ctp.read_u24(buf, ctp.MAP32_PTR_HI_PC + m * 3)
        p_lo = ctp.read_u24(buf, lo_base + m * 3) if m >= 0xA0 else ctp.read_u24(buf, ctp.MAP32_PTR_LO_PC + m * 3)
        if p_hi and p_lo:
            d_hi = ctp.lz2_decompress_ow(buf, ctp.snes_to_pc(p_hi), max_output=256)
            d_lo = ctp.lz2_decompress_ow(buf, ctp.snes_to_pc(p_lo), max_output=256)
            for idx in range(min(256, len(d_hi), len(d_lo))):
                used_t32.add((d_hi[idx] << 8) | d_lo[idx])

    m32_table = list(ctx.map32_table)
    m32_lookup: dict[tuple[int, int, int, int], int] = {}
    for idx, q in enumerate(m32_table):
        m32_lookup.setdefault(q, idx)
    free_t32 = [idx for idx in range(len(m32_table)) if idx not in used_t32]

    owners: dict[int, list[tuple[int, str]]] = {}
    for m in range(ctx.capacity):
        for label, base, leg in (("hi", hi_base, ctp.MAP32_PTR_HI_PC), ("lo", lo_base, ctp.MAP32_PTR_LO_PC)):
            p = ctp.read_u24(buf, base + m * 3) if m >= 0xA0 else ctp.read_u24(buf, leg + m * 3)
            if p:
                owners.setdefault(ctp.snes_to_pc(p), []).append((m, label))

    raw_spans: list[tuple[int, int, int]] = []
    for m in TARGET_MAPS:
        for base in (hi_base, lo_base):
            p = ctp.read_u24(buf, base + m * 3)
            if p:
                pc = ctp.snes_to_pc(p)
                if all(om in TARGET_MAPS for om, _ in owners.get(pc, [])):
                    raw_spans.append(((p >> 16) & 0xFF, pc, pc + _lz2_stream_len(buf, pc)))
    raw_spans.sort()
    slots: list[list[int]] = []
    for bank, s, e in raw_spans:
        if slots and slots[-1][0] == bank and slots[-1][2] == s:
            slots[-1][2] = e
        else:
            slots.append([bank, s, e])
    # Banks $4A/$4B are whole-bank Map32 stream storage (directory entries 212/213).
    # Every blank gap that no live stream covers is free, not only the gap after the
    # last stream: later landings append at the bank end and leave the tail empty.
    live_bytes: set[int] = set()
    for stream_pc in owners:
        live_bytes.update(range(stream_pc, stream_pc + _lz2_stream_len(buf, stream_pc)))
    for snes_bank, pc_start, pc_end in ((0xCA, 0x250000, 0x258000), (0xCB, 0x258000, 0x260000)):
        p = pc_start
        while p < pc_end:
            if p in live_bytes or buf[p] not in (0x00, 0xFF):
                p += 1
                continue
            gap_start = p
            while p < pc_end and p not in live_bytes and buf[p] in (0x00, 0xFF):
                p += 1
            # Same margin as before: start 16-aligned past the preceding data.
            cur = (gap_start + 15) & ~15 if gap_start > pc_start else gap_start
            if p - cur >= ATLAS_MIN_GAP:
                slots.append([snes_bank, cur, p])

    alloc_bytes = 0
    written_spans: list[tuple[int, int]] = []

    def alloc_atlas(comp: bytes) -> int:
        nonlocal alloc_bytes
        for slot in slots:
            if slot[1] + len(comp) <= slot[2]:
                pc = slot[1]
                buf[pc : pc + len(comp)] = comp
                written_spans.append((pc, pc + len(comp)))
                slot[1] += len(comp)
                alloc_bytes += len(comp)
                return (slot[0] << 16) | (0x8000 | (pc & 0x7FFF))
        raise RuntimeError("Atlas space exhausted")

    new_m32_allocs = 0
    for m_id, ox, oy in ((0xA6, 0, 0), (0xA7, 32, 0), (0xAE, 0, 32), (0xAF, 32, 32)):
        hi_bytes = bytearray(256)
        lo_bytes = bytearray(256)
        for idx in range(256):
            tx0, ty0 = (idx & 15) * 2, (idx >> 4) * 2
            quad = (
                after_grid[oy + ty0][ox + tx0],
                after_grid[oy + ty0][ox + tx0 + 1],
                after_grid[oy + ty0 + 1][ox + tx0],
                after_grid[oy + ty0 + 1][ox + tx0 + 1],
            )
            t32 = m32_lookup.get(quad)
            if t32 is None:
                t32 = free_t32.pop()
                laneb._set_map32_entry(buf, t32, quad)
                m32_table[t32] = quad
                m32_lookup[quad] = t32
                new_m32_allocs += 1
            hi_bytes[idx] = (t32 >> 8) & 0xFF
            lo_bytes[idx] = t32 & 0xFF
        for tbl_base, raw_plane in ((hi_base, bytes(hi_bytes)), (lo_base, bytes(lo_bytes))):
            comp = laneb._lz2_compress_ow(raw_plane)
            snes_ptr = alloc_atlas(comp)
            laneb._write_u24(buf, tbl_base + m_id * 3, snes_ptr)

    # Idempotently sync Entrance 0x0C (rows 16/122 -> cy=6 0x036A/0x036C) & Exit 6 py -> cy=7
    assert struct.unpack_from("<H", buf, ENT_SCREEN_PC + 16 * 2)[0] == 0x00A6
    assert struct.unpack_from("<H", buf, ENT_SCREEN_PC + 122 * 2)[0] == 0x00A6
    orig_ent16 = struct.unpack_from("<H", buf, ENT_POS_PC + 16 * 2)[0]
    struct.pack_into("<H", buf, ENT_POS_PC + 16 * 2, 0x036A)
    struct.pack_into("<H", buf, ENT_POS_PC + 122 * 2, 0x036C)

    assert struct.unpack_from("<H", buf, EXIT_ROOM_PC + 6 * 2)[0] == 0x0053
    cur_py = struct.unpack_from("<H", buf, EXIT_PY_PC + 6 * 2)[0]
    # Shift Exit 6 py -0x10 only if still at legacy cy=8 (idempotent across repeated apply!)
    if orig_ent16 != 0x036A:
        struct.pack_into("<H", buf, EXIT_PY_PC + 6 * 2, cur_py - 0x10)

    # Reseal Rev 5 native directory CRCs cleanly
    dir_entries = [(eid, addr, rows) for eid, (addr, rows) in entries.items()]
    new_dir = lnl._encode_native_directory(bytes(buf), dir_entries, tail_actor_bank=tab, capacity=cap, revision=5)
    buf[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = new_dir
    lnl.read_native_directory(bytes(buf), experimental_page_tile16=True)

    return {
        "new_map32_allocs": new_m32_allocs,
        "atlas_bytes_written": alloc_bytes,
        "written_spans": [[s, e] for s, e in written_spans],
        "entrance_0c_rows": {"16": "0x036A", "122": "0x036C"},
        "exit_6_py": f"0x{struct.unpack_from('<H', buf, EXIT_PY_PC + 6 * 2)[0]:04X}",
    }


def _existing_sprites_a6(rom_path: Path, phase: int) -> set[tuple[int, int, int]]:
    """Query existing sprites on screen 0xA6 for a phase so sprite placement is 100% idempotent."""
    r = subprocess.run(
        [str(Z3ED_BIN), "overworld-list-sprites", f"--rom={rom_path}", "--screen=0xA6", f"--phase={phase}", "--format=json"],
        capture_output=True,
        text=True,
    )
    found: set[tuple[int, int, int]] = set()
    if r.returncode != 0 or not r.stdout.strip():
        return found
    start_idx = r.stdout.find("{")
    if start_idx < 0:
        return found
    try:
        data = json.loads(r.stdout[start_idx:])
    except json.JSONDecodeError:
        return found
    if isinstance(data, dict) and "Overworld Sprites" in data:
        items = data["Overworld Sprites"].get("sprites", [])
    elif isinstance(data, dict):
        items = data.get("sprites", data.get("entries", []))
    else:
        items = data
    for sp in items:
        if not isinstance(sp, dict):
            continue
        sid = sp.get("sprite_id", sp.get("id"))
        if sid is None:
            continue
        sid_i = int(sid, 16) if isinstance(sid, str) else int(sid)
        tile_s = sp.get("tile")
        if isinstance(tile_s, str) and tile_s.startswith("(") and tile_s.endswith(")"):
            parts = tile_s[1:-1].split(",")
            if len(parts) == 2:
                found.add((sid_i, int(parts[0].strip()), int(parts[1].strip())))
                continue
        sx = sp.get("x", sp.get("game_x"))
        sy = sp.get("y", sp.get("game_y"))
        if sx is not None and sy is not None:
            found.add((sid_i, int(sx), int(sy)))
    return found


def _place_deku_flowers_idempotent(rom_path: Path) -> dict[str, Any]:
    """Place the 3 Deku Flower ($77) sprites in phases 1 & 2 without creating duplicates."""
    added = 0
    skipped = 0
    for ph in (1, 2):
        existing = _existing_sprites_a6(rom_path, ph)
        for px, py in DEKU_FLOWER_PADS:
            if (0x77, px, py) in existing:
                skipped += 1
                continue
            subprocess.run(
                [
                    str(Z3ED_BIN),
                    "overworld-add-sprite",
                    f"--rom={rom_path}",
                    "--screen=0xA6",
                    "--id=0x77",
                    f"--x={px}",
                    f"--y={py}",
                    f"--phase={ph}",
                    "--write",
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            added += 1
    return {"added": added, "skipped_existing": skipped, "pads": [list(p) for p in DEKU_FLOWER_PADS]}


def _build_undo_manifest(before: bytes, after: bytes) -> dict[str, Any]:
    """Record exact byte-level diff spans so --mode revert restores 100% bit-exact source ROM."""
    if len(before) != len(after):
        raise ValueError("ROM length changed unexpectedly")
    patches: list[dict[str, Any]] = []
    i = 0
    n = len(before)
    while i < n:
        if before[i] != after[i]:
            start = i
            while i < n and (before[i] != after[i] or (i + 1 < n and before[i + 1] != after[i + 1])):
                i += 1
            patches.append({
                "pc": f"0x{start:06X}",
                "len": i - start,
                "orig_hex": before[start:i].hex(),
            })
        else:
            i += 1
    return {
        "schema_version": 1,
        "biome": "courage_jungle_option_b_polished",
        "before_sha256": hashlib.sha256(before).hexdigest(),
        "after_sha256": hashlib.sha256(after).hexdigest(),
        "patch_count": len(patches),
        "total_changed_bytes": sum(p["len"] for p in patches),
        "patches": patches,
    }


def apply_undo_manifest(src_rom: Path, out_rom: Path, manifest_path: Path) -> dict[str, Any]:
    """Revert a staged ROM back to its exact pre-stage bytes using the undo manifest."""
    assert_safe_output_path(out_rom)
    manifest = json.loads(manifest_path.read_text())
    buf = bytearray(src_rom.read_bytes())
    for p in manifest["patches"]:
        pc = int(p["pc"], 16)
        orig = bytes.fromhex(p["orig_hex"])
        buf[pc : pc + len(orig)] = orig
    restored = bytes(buf)
    restored_sha = hashlib.sha256(restored).hexdigest()
    expected_sha = manifest["before_sha256"]
    if restored_sha != expected_sha:
        raise RuntimeError(f"Revert SHA mismatch: got {restored_sha}, expected {expected_sha}")
    out_rom.parent.mkdir(parents=True, exist_ok=True)
    out_rom.write_bytes(restored)
    return {
        "mode": "revert",
        "ok": True,
        "restored_sha256": restored_sha,
        "matches_before_sha256": True,
        "patches_reverted": len(manifest["patches"]),
    }


def stage_courage_jungle(
    src_rom: Path,
    out_rom: Path | None,
    *,
    mode: str = "apply",
    undo_manifest: Path | None = None,
    place_sprites: bool = True,
    verify: bool = True,
) -> dict[str, Any]:
    if mode == "revert":
        if out_rom is None or undo_manifest is None:
            raise ValueError("--mode revert requires both --out and --undo-manifest")
        return apply_undo_manifest(src_rom, out_rom, undo_manifest)

    if mode == "apply":
        if out_rom is None:
            raise ValueError("--mode apply requires --out")
        assert_safe_output_path(out_rom)

    art.check_canonical_assets()
    before_bytes = src_rom.read_bytes()
    b62_before = hashlib.sha256(before_bytes[BANK62_PC[0] : BANK62_PC[1]]).hexdigest()
    b63_before = hashlib.sha256(before_bytes[BANK63_PC[0] : BANK63_PC[1]]).hexdigest()
    g400_before = hashlib.sha256(before_bytes[0x1E8000 : 0x1F0000]).hexdigest()

    base_grid = _read_64x64_grid(before_bytes)
    new_grid = build_courage_jungle_grid(base_grid)

    buf = bytearray(before_bytes)
    art_meta = art.patch_courage_jungle_art(buf, allow_reapply=True)
    grid_meta = _write_grid_and_entrances(buf, new_grid, before_bytes)

    # Hard guards: Bank $62, Bank $63, AND global Tile16 entry 400 (0x1E8000..0x1F0000) MUST be 100% untouched!
    assert hashlib.sha256(buf[BANK62_PC[0] : BANK62_PC[1]]).hexdigest() == b62_before, "Bank $62 mutated!"
    assert hashlib.sha256(buf[BANK63_PC[0] : BANK63_PC[1]]).hexdigest() == b63_before, "Bank $63 mutated!"
    assert hashlib.sha256(buf[0x1E8000 : 0x1F0000]).hexdigest() == g400_before, "Global entry 400 Tile16 table mutated!"

    inv_meta = verify_grid_invariants(base_grid, new_grid, bytes(buf)) if verify else {}

    result: dict[str, Any] = {
        "mode": mode,
        "biome": "courage_jungle_option_b_polished",
        "src_sha256": hashlib.sha256(before_bytes).hexdigest(),
        "art": art_meta,
        "grid_write": grid_meta,
        "invariants": inv_meta,
        "bank62_63_untouched": True,
    }

    if mode == "dry-run":
        result["ok"] = True
        return result

    assert out_rom is not None
    out_rom.parent.mkdir(parents=True, exist_ok=True)
    out_rom.write_bytes(bytes(buf))

    if place_sprites:
        if not Z3ED_BIN.is_file():
            raise FileNotFoundError(f"z3ed not found at {Z3ED_BIN}; pass --no-sprites to skip sprite writes")
        result["sprites"] = _place_deku_flowers_idempotent(out_rom)
    else:
        result["sprites"] = {"skipped_flag": True}

    after_bytes = out_rom.read_bytes()
    assert hashlib.sha256(after_bytes[BANK62_PC[0] : BANK62_PC[1]]).hexdigest() == b62_before, "Bank $62 mutated after sprites!"
    assert hashlib.sha256(after_bytes[BANK63_PC[0] : BANK63_PC[1]]).hexdigest() == b63_before, "Bank $63 mutated after sprites!"
    result["out_sha256"] = hashlib.sha256(after_bytes).hexdigest()

    if undo_manifest is not None:
        assert_safe_output_path(undo_manifest)
        manifest = _build_undo_manifest(before_bytes, after_bytes)
        undo_manifest.parent.mkdir(parents=True, exist_ok=True)
        undo_manifest.write_text(json.dumps(manifest, indent=2) + "\n")
        result["undo_manifest"] = {
            "path": str(undo_manifest),
            "patch_count": manifest["patch_count"],
            "total_changed_bytes": manifest["total_changed_bytes"],
        }

    result["ok"] = True
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Stage or revert Shrine of Courage Jungle Island (SW $A6/$A7/$AE/$AF) Polished Option B."
    )
    ap.add_argument("--src", type=Path, required=True, help="Input ROM (private copy only).")
    ap.add_argument("--out", type=Path, default=None, help="Output ROM path (refuses live .yazeproj/Roms/DevBuilds).")
    ap.add_argument("--mode", choices=("apply", "revert", "dry-run"), default="apply")
    ap.add_argument("--undo-manifest", type=Path, default=None, help="Undo manifest JSON path (write on apply, read on revert).")
    ap.add_argument("--no-sprites", action="store_true", help="Skip z3ed overworld-add-sprite placement.")
    ap.add_argument("--verify", action="store_true", default=True, help="Run built-in BFS & landmark invariants (default on).")
    ap.add_argument("--out-json", type=Path, default=None, help="Optional JSON receipt output path.")
    args = ap.parse_args(argv)

    res = stage_courage_jungle(
        args.src,
        args.out,
        mode=args.mode,
        undo_manifest=args.undo_manifest,
        place_sprites=not args.no_sprites,
        verify=args.verify,
    )
    if args.out_json is not None:
        assert_safe_output_path(args.out_json)
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(res, indent=2) + "\n")
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
