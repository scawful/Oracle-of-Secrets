#!/usr/bin/env python3
"""Reversible Wind Tribe Clouds Sky Islands ($8C-$8F + $87) Makeover Proposal.

Upgrades the southern Sky Islands causeway ($8C Soaring Landing, $8D Causeway Isle,
$8E Crossroads Sanctuary, $8F Tower Approach) and Sky Tower Plaza ($87) using the
104 Wind Tribe Clouds Tile16s already installed by `install_wind_tribe_kit.py`:

  1. $8C Soaring Landing Sanctuary:
     - Installs the 3x3 Wind Tribe Soaring Crest Pad ($ECF-$ED7) centered at the
       exact Special Soaring landing (14,11)->(14,12), framed by Wind Swirl tiles
       ($EC9/$ECA) and symmetric Windbird Guardian statues ($ED8/$ED9) along the
       north railing (zero walkway obstruction).
     - Upgrades the east bridge deck ($8C -> $8D) to Wind Tribe Isle Cloud Bridge
       ($DBA/$DBB) while keeping solid guardrails ($317/$3B5) intact.
  2. $8D Causeway Isle:
     - Upgrades west & east bridge decks ($DBA/$DBB) and embeds a 2x2 Golden Wind
       Crest ($DA7-$DAA) framed by Wind Swirls ($EC9/$ECA) in the upper courtyard.
  3. $8E Crossroads Sanctuary:
     - Upgrades west & east bridge decks ($DBA/$DBB), embeds a 2x2 Golden Wind
       Crest ($DA7-$DAA) + Wind Swirls in the central plaza, and places Isle Steps
       ($DB7-$DB9) + Thresholds ($DB5/$DB6) framing the north causeway to $86.
  4. $8F Sky Tower Approach & $87 <-> $8F Seam Fix:
     - Upgrades the west bridge deck ($DBA/$DBB), embeds a 2x2 Golden Wind Crest
       ($DA7-$DAA) in the north plaza, upgrades the north causeway to Wind Tribe
       Vertical Cloud Bridge ($DBC/$D3F/$DBD) with Isle Statue Plinths ($DB3) +
       Windbird Guardians ($ED8/$ED9) flanking the existing solid borders, and
       harmonizes the $87[31] <-> $8F[0] seam (x=14..17) with Terrace Snow ($EC1),
       eliminating the sole Sky seam error (1 -> 0).
  5. $87 Sky Tower Sanctuary Plaza (preserves Ent $29 @(15,14)/(16,14) & Exit #66 @(16,17)):
     - Embeds the 2x2 Tower Wind Crest ($EA8-$EAB) in the lower courtyard (y=20..21),
       adds symmetric Tower Pillars ($EAC/$EAD/$EAE/$EAF) on the outer grass flanks
       (x=12 and x=19, well clear of the walkway), upgrades the south grand stairway
       to Tower Steps ($CE7/$CE8/$CE9) + Threshold ($CEA/$CEB), and harmonizes row 31
       (x=14..17) with $EC1 to match $8F[0].

Safety:
  - Strictly refuses live `.yazeproj/rom` and shared `Roms/` output targets (exit 3).
  - Compare-and-swap precondition check on every single tile edit (`--mode apply|revert`).
  - Zero edits to sprites, entrances, exits, overlays, or Bank $47.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from typing import Sequence

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Tools", "Scripts/Generate"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_overworld_seams as cos  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import install_wind_tribe_kit as iwtk  # noqa: E402
import scene_intent_common as sic  # noqa: E402


@dataclass(frozen=True)
class TileEdit:
    map_id: int
    lx: int
    ly: int
    before_tid: int
    after_tid: int


@dataclass(frozen=True)
class MakeoverZone:
    zone_id: str
    map_id: int
    label: str
    x0: int
    y0: int
    before_grid: tuple[tuple[int, ...], ...]
    after_grid: tuple[tuple[int, ...], ...]

    @property
    def edits(self) -> tuple[TileEdit, ...]:
        items: list[TileEdit] = []
        for dy, (brow, arow) in enumerate(zip(self.before_grid, self.after_grid)):
            for dx, (btid, atid) in enumerate(zip(brow, arow)):
                if btid != atid:
                    items.append(TileEdit(self.map_id, self.x0 + dx, self.y0 + dy, btid, atid))
        return tuple(items)


# Installed Wind Tribe Clouds Tile16 IDs (Data/graphics/sky_overworld/wind_tribe_tile16_catalog.json)
SOAR_NW, SOAR_N, SOAR_NE = 0xECF, 0xED0, 0xED1
SOAR_W, SOAR_CTR, SOAR_E = 0xED2, 0xED3, 0xED4
SOAR_SW, SOAR_S, SOAR_SE = 0xED5, 0xED6, 0xED7

TERRACE_SNOW = 0xEC1
TERRACE_WIND_A, TERRACE_WIND_B = 0xEC9, 0xECA
WINDBIRD_L, WINDBIRD_R = 0xED8, 0xED9

ISLE_CREST_TL, ISLE_CREST_TR = 0xDA7, 0xDA8
ISLE_CREST_BL, ISLE_CREST_BR = 0xDA9, 0xDAA
ISLE_STATUE_PLINTH = 0xDB3
ISLE_THRESH_L, ISLE_THRESH_R = 0xDB5, 0xDB6
ISLE_STEP_L, ISLE_STEP_M, ISLE_STEP_R = 0xDB7, 0xDB8, 0xDB9
ISLE_BRIDGE_DECK = 0xD3F
ISLE_BRIDGE_H_TOP, ISLE_BRIDGE_H_BOT = 0xDBA, 0xDBB
ISLE_BRIDGE_V_L, ISLE_BRIDGE_V_R = 0xDBC, 0xDBD

TOWER_CREST_TL, TOWER_CREST_TR = 0xEA8, 0xEA9
TOWER_CREST_BL, TOWER_CREST_BR = 0xEAA, 0xEAB
TOWER_PILLAR_CAP, TOWER_PILLAR_SHAFT = 0xEAC, 0xEAD
TOWER_PILLAR_BASE_L, TOWER_PILLAR_BASE_R = 0xEAE, 0xEAF
TOWER_STEP_L, TOWER_STEP_M, TOWER_STEP_R = 0xCE7, 0xCE8, 0xCE9
TOWER_THRESH_L, TOWER_THRESH_R = 0xCEA, 0xCEB


SKY_ZONES: tuple[MakeoverZone, ...] = (
    # ---- OW $8C: Sky Soaring Landing Sanctuary ----
    MakeoverZone(
        zone_id="sky_8c_soaring_pad",
        map_id=0x8C,
        label="OW $8C Soaring Pad (14,11)->(14,12) Wind Tribe Crest",
        x0=12,
        y0=9,
        before_grid=(
            (0x37E, 0x036, 0x37E, 0x37E, 0x37E),
            (0x37E, 0x37E, 0x37E, 0x37E, 0x37E),
            (0x37E, 0x37E, 0x37E, 0x37E, 0x37E),
            (0x37E, 0x37E, 0x37E, 0x37E, 0x036),
            (0x37E, 0x37E, 0x37E, 0x37E, 0x37E),
        ),
        after_grid=(
            (0x37E, 0x036, TERRACE_WIND_A, 0x37E, 0x37E),
            (0x37E, SOAR_NW, SOAR_N, SOAR_NE, 0x37E),
            (TERRACE_WIND_B, SOAR_W, SOAR_CTR, SOAR_E, TERRACE_WIND_A),
            (0x37E, SOAR_SW, SOAR_S, SOAR_SE, 0x036),
            (0x37E, 0x37E, TERRACE_WIND_B, 0x37E, 0x37E),
        ),
    ),
    MakeoverZone(
        zone_id="sky_8c_north_windbirds",
        map_id=0x8C,
        label="OW $8C North Deck Windbird Guardian Statues",
        x0=10,
        y0=5,
        before_grid=((0x034, 0x034, 0x034, 0x034, 0x034, 0x034, 0x034, 0x034),),
        after_grid=((WINDBIRD_L, WINDBIRD_R, 0x034, 0x034, 0x034, 0x034, WINDBIRD_L, WINDBIRD_R),),
    ),
    MakeoverZone(
        zone_id="sky_8c_east_bridge_span1",
        map_id=0x8C,
        label="OW $8C Inner East Bridge Deck",
        x0=23,
        y0=16,
        before_grid=(
            (0x355, 0x385, 0x355, 0x355),
            (0x8E4, 0x3AE, 0x3AF, 0x3B0),
        ),
        after_grid=(
            (ISLE_BRIDGE_H_TOP, ISLE_BRIDGE_H_TOP, ISLE_BRIDGE_H_TOP, ISLE_BRIDGE_H_TOP),
            (ISLE_BRIDGE_H_BOT, ISLE_BRIDGE_H_BOT, ISLE_BRIDGE_H_BOT, ISLE_BRIDGE_H_BOT),
        ),
    ),
    MakeoverZone(
        zone_id="sky_8c_east_bridge_span2",
        map_id=0x8C,
        label="OW $8C Outer East Bridge Deck ($8C -> $8D)",
        x0=29,
        y0=16,
        before_grid=(
            (0x355, 0x385, 0x355),
            (0x8E4, 0x3AE, 0x3AF),
        ),
        after_grid=(
            (ISLE_BRIDGE_H_TOP, ISLE_BRIDGE_H_TOP, ISLE_BRIDGE_H_TOP),
            (ISLE_BRIDGE_H_BOT, ISLE_BRIDGE_H_BOT, ISLE_BRIDGE_H_BOT),
        ),
    ),
    # ---- OW $8D: Wind Tribe Causeway Isle ----
    MakeoverZone(
        zone_id="sky_8d_west_bridge",
        map_id=0x8D,
        label="OW $8D West Bridge Deck ($8C -> $8D)",
        x0=0,
        y0=16,
        before_grid=(
            (0x385, 0x355, 0x355),
            (0x3AE, 0x3AF, 0x3B0),
        ),
        after_grid=(
            (ISLE_BRIDGE_H_TOP, ISLE_BRIDGE_H_TOP, ISLE_BRIDGE_H_TOP),
            (ISLE_BRIDGE_H_BOT, ISLE_BRIDGE_H_BOT, ISLE_BRIDGE_H_BOT),
        ),
    ),
    MakeoverZone(
        zone_id="sky_8d_upper_crest",
        map_id=0x8D,
        label="OW $8D Upper Island Wind Crest Courtyard",
        x0=20,
        y0=8,
        before_grid=(
            (0x8D6, 0x8D6, 0x8D6, 0x8D6),
            (0x8D6, 0x8D6, 0x8D6, 0x8D6),
            (0x8D6, 0x8D6, 0x8D6, 0x8D6),
            (0x8D6, 0x8D6, 0x8D6, 0x8D6),
        ),
        after_grid=(
            (0x8D6, TERRACE_WIND_A, TERRACE_WIND_B, 0x8D6),
            (TERRACE_WIND_B, ISLE_CREST_TL, ISLE_CREST_TR, TERRACE_WIND_A),
            (TERRACE_WIND_A, ISLE_CREST_BL, ISLE_CREST_BR, TERRACE_WIND_B),
            (0x8D6, TERRACE_WIND_B, TERRACE_WIND_A, 0x8D6),
        ),
    ),
    MakeoverZone(
        zone_id="sky_8d_east_bridge",
        map_id=0x8D,
        label="OW $8D East Bridge Deck ($8D -> $8E)",
        x0=29,
        y0=10,
        before_grid=(
            (0x355, 0x385, 0x355),
            (0x8E4, 0x3AE, 0x3AF),
        ),
        after_grid=(
            (ISLE_BRIDGE_H_TOP, ISLE_BRIDGE_H_TOP, ISLE_BRIDGE_H_TOP),
            (ISLE_BRIDGE_H_BOT, ISLE_BRIDGE_H_BOT, ISLE_BRIDGE_H_BOT),
        ),
    ),
    # ---- OW $8E: Sky Crossroads Sanctuary ----
    MakeoverZone(
        zone_id="sky_8e_west_bridge",
        map_id=0x8E,
        label="OW $8E West Bridge Deck ($8D -> $8E)",
        x0=0,
        y0=10,
        before_grid=(
            (0x385, 0x385, 0x385, 0x385, 0x385, 0x385, 0x385, 0x355, 0x385, 0x355, 0x355),
            (0x3AE, 0x3AE, 0x3AE, 0x3AE, 0x3AE, 0x3AE, 0x3AE, 0x3AF, 0x3AE, 0x3AF, 0x3B0),
        ),
        after_grid=(
            (ISLE_BRIDGE_H_TOP,) * 11,
            (ISLE_BRIDGE_H_BOT,) * 11,
        ),
    ),
    MakeoverZone(
        zone_id="sky_8e_north_threshold",
        map_id=0x8E,
        label="OW $8E North Causeway Steps toward $86",
        x0=15,
        y0=8,
        before_grid=(
            (0x8D6, 0x8D6),
            (0x8D6, 0x8D6),
        ),
        after_grid=(
            (ISLE_THRESH_L, ISLE_THRESH_R),
            (ISLE_STEP_L, ISLE_STEP_R),
        ),
    ),
    MakeoverZone(
        zone_id="sky_8e_center_crest",
        map_id=0x8E,
        label="OW $8E Central Crossroads Wind Crest Plaza",
        x0=14,
        y0=11,
        before_grid=(
            (0x8D6, 0x8D6, 0x8D6, 0x8D6),
            (0x8D6, 0x8D6, 0x8D6, 0x8D6),
            (0x8D6, 0x8D6, 0x8D6, 0x8D6),
            (0x8D6, 0x8D6, 0x8D6, 0x8D6),
        ),
        after_grid=(
            (0x8D6, TERRACE_WIND_A, TERRACE_WIND_B, 0x8D6),
            (TERRACE_WIND_B, ISLE_CREST_TL, ISLE_CREST_TR, TERRACE_WIND_A),
            (TERRACE_WIND_A, ISLE_CREST_BL, ISLE_CREST_BR, TERRACE_WIND_B),
            (0x8D6, TERRACE_WIND_B, TERRACE_WIND_A, 0x8D6),
        ),
    ),
    MakeoverZone(
        zone_id="sky_8e_east_bridge",
        map_id=0x8E,
        label="OW $8E East Bridge Deck ($8E -> $8F)",
        x0=23,
        y0=15,
        before_grid=(
            (0x355, 0x385, 0x355, 0x385, 0x355, 0x385, 0x355, 0x355, 0x355),
            (0x8E4, 0x3AE, 0x3AF, 0x3AE, 0x3AF, 0x3AE, 0x3AF, 0x3AF, 0x3AF),
        ),
        after_grid=(
            (ISLE_BRIDGE_H_TOP,) * 9,
            (ISLE_BRIDGE_H_BOT,) * 9,
        ),
    ),
    # ---- OW $8F: Sky Tower Approach & $87 <-> $8F Seam Fix ----
    MakeoverZone(
        zone_id="sky_8f_west_bridge",
        map_id=0x8F,
        label="OW $8F West Bridge Deck ($8E -> $8F)",
        x0=0,
        y0=15,
        before_grid=(
            (0x355, 0x355, 0x355),
            (0x3AF, 0x3AF, 0x3B0),
        ),
        after_grid=(
            (ISLE_BRIDGE_H_TOP, ISLE_BRIDGE_H_TOP, ISLE_BRIDGE_H_TOP),
            (ISLE_BRIDGE_H_BOT, ISLE_BRIDGE_H_BOT, ISLE_BRIDGE_H_BOT),
        ),
    ),
    MakeoverZone(
        zone_id="sky_8f_north_causeway_and_plaza",
        map_id=0x8F,
        label="OW $8F North Cloud Causeway, Seam Fix (row 0) & Wind Crest Plaza",
        x0=14,
        y0=0,
        before_grid=(
            (0x8D6, 0x034, 0x034, 0x8D6),
            (0x8D6, 0x034, 0x034, 0x8D6),
            (0x8D6, 0x034, 0x034, 0x8D6),
            (0x21B, 0x034, 0x034, 0x21B),
            (0x8D6, 0x034, 0x034, 0x8D6),
            (0x8E1, 0x034, 0x034, 0x8E1),
            (0x8D6, 0x034, 0x034, 0x8D6),
            (0x8D6, 0x034, 0x034, 0x8D6),
            (0x8D6, 0x034, 0x034, 0x8D6),
            (0x8D6, 0x8D6, 0x8D6, 0x8D6),
            (0x8D6, 0x8D6, 0x8D6, 0x8D6),
            (0x8D6, 0x8D6, 0x8D6, 0x8D6),
        ),
        after_grid=(
            (TERRACE_SNOW, TERRACE_SNOW, TERRACE_SNOW, TERRACE_SNOW),
            (ISLE_BRIDGE_V_L, ISLE_BRIDGE_DECK, ISLE_BRIDGE_DECK, ISLE_BRIDGE_V_R),
            (ISLE_BRIDGE_V_L, ISLE_BRIDGE_DECK, ISLE_BRIDGE_DECK, ISLE_BRIDGE_V_R),
            (WINDBIRD_L, ISLE_BRIDGE_DECK, ISLE_BRIDGE_DECK, WINDBIRD_R),
            (ISLE_BRIDGE_V_L, ISLE_BRIDGE_DECK, ISLE_BRIDGE_DECK, ISLE_BRIDGE_V_R),
            (ISLE_STATUE_PLINTH, ISLE_BRIDGE_DECK, ISLE_BRIDGE_DECK, ISLE_STATUE_PLINTH),
            (ISLE_BRIDGE_V_L, ISLE_BRIDGE_DECK, ISLE_BRIDGE_DECK, ISLE_BRIDGE_V_R),
            (ISLE_STEP_L, ISLE_STEP_M, ISLE_STEP_M, ISLE_STEP_R),
            (0x8D6, ISLE_THRESH_L, ISLE_THRESH_R, 0x8D6),
            (TERRACE_WIND_B, ISLE_CREST_TL, ISLE_CREST_TR, TERRACE_WIND_A),
            (TERRACE_WIND_A, ISLE_CREST_BL, ISLE_CREST_BR, TERRACE_WIND_B),
            (0x8D6, TERRACE_WIND_B, TERRACE_WIND_A, 0x8D6),
        ),
    ),
    # ---- OW $87: Sky Tower Sanctuary Plaza (preserves Ent $29 & Exit #66) ----
    MakeoverZone(
        zone_id="sky_87_courtyard_crest_and_pillars",
        map_id=0x87,
        label="OW $87 Courtyard Tower Wind Crest & Flanking Pillars",
        x0=12,
        y0=19,
        before_grid=(
            (0x034, 0x034, 0x3B3, 0x282, 0x282, 0x3B4, 0x034, 0x034),
            (0x034, 0x034, 0x3B3, 0x282, 0x30B, 0x3BC, 0x034, 0x034),
            (0x034, 0x034, 0x3B3, 0x282, 0x282, 0x3B4, 0x034, 0x034),
            (0x034, 0x034, 0x3B3, 0x282, 0x30B, 0x3BC, 0x034, 0x034),
        ),
        after_grid=(
            (TOWER_PILLAR_CAP, 0x034, 0x3B3, 0x282, 0x282, 0x3B4, 0x034, TOWER_PILLAR_CAP),
            (TOWER_PILLAR_SHAFT, 0x034, 0x3B3, TOWER_CREST_TL, TOWER_CREST_TR, 0x3BC, 0x034, TOWER_PILLAR_SHAFT),
            (TOWER_PILLAR_BASE_L, 0x034, 0x3B3, TOWER_CREST_BL, TOWER_CREST_BR, 0x3B4, 0x034, TOWER_PILLAR_BASE_R),
            (0x034, 0x034, 0x3B3, 0x282, 0x30B, 0x3BC, 0x034, 0x034),
        ),
    ),
    MakeoverZone(
        zone_id="sky_87_south_grand_steps_and_seam",
        map_id=0x87,
        label="OW $87 South Grand Steps & Seam Fix at row 31 (x=14..17)",
        x0=14,
        y0=24,
        before_grid=(
            (0x3CE, 0x282, 0x30B, 0x3D0),
            (0x3DF, 0x3E0, 0x3E0, 0x421),
            (0x3E0, 0x3E0, 0x3E0, 0x527),
            (0x3E0, 0x3E0, 0x3E0, 0x527),
            (0x3E0, 0x3E0, 0x3E0, 0x527),
            (0x3E0, 0x3E0, 0x3E0, 0x527),
            (0x3E0, 0x3E0, 0x3E0, 0x527),
            (0x3E0, 0x3E0, 0x3E0, 0x527),
        ),
        after_grid=(
            (0x3CE, TOWER_THRESH_L, TOWER_THRESH_R, 0x3D0),
            (0x3DF, TOWER_STEP_M, TOWER_STEP_M, 0x421),
            (TOWER_STEP_L, TOWER_STEP_M, TOWER_STEP_M, TOWER_STEP_R),
            (TOWER_STEP_L, TOWER_STEP_M, TOWER_STEP_M, TOWER_STEP_R),
            (TOWER_STEP_L, TOWER_STEP_M, TOWER_STEP_M, TOWER_STEP_R),
            (TOWER_STEP_L, TOWER_STEP_M, TOWER_STEP_M, TOWER_STEP_R),
            (TOWER_STEP_L, TOWER_STEP_M, TOWER_STEP_M, TOWER_STEP_R),
            (TERRACE_SNOW, TERRACE_SNOW, TERRACE_SNOW, TERRACE_SNOW),
        ),
    ),
)

PROTECTED_CELLS: tuple[tuple[int, int, int, str], ...] = (
    (0x87, 15, 14, "Ent $29 D8 Sky Tower door L"),
    (0x87, 16, 14, "Ent $29 D8 Sky Tower door R"),
    (0x87, 15, 15, "Ent $29 D8 Sky Tower threshold L"),
    (0x87, 16, 15, "Ent $29 D8 Sky Tower threshold R"),
    (0x87, 16, 17, "Exit #66 D8 Sky Tower return"),
)


def _assert_safe_out_path(path: Path) -> None:
    resolved = path.resolve()
    text = str(resolved)
    if ".yazeproj" in text or "/Roms/" in text or resolved.parent.name == "Roms":
        print(
            f"ERROR: Refusing to write live/shared ROM target: {resolved}\n"
            "Write to a private copy (e.g. /tmp/...) for review first.",
            file=sys.stderr,
        )
        sys.exit(3)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _set_tile_z3ed(z3ed_bin: Path, rom_path: Path, map_id: int, lx: int, ly: int, tid: int) -> None:
    proc = subprocess.run(
        [
            str(z3ed_bin),
            "overworld-set-tile",
            f"--rom={rom_path}",
            f"--map=0x{map_id:02X}",
            f"--x={lx}",
            f"--y={ly}",
            f"--tile=0x{tid:04X}",
            "--write",
            "--allow-lyra-layout-writes",
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"z3ed overworld-set-tile failed on 0x{map_id:02X} ({lx},{ly}) -> 0x{tid:03X}: "
            f"{proc.stderr or proc.stdout}"
        )


def apply_zones(
    *,
    in_rom: Path,
    out_rom: Path,
    zones: Sequence[MakeoverZone] = SKY_ZONES,
    mode: str = "apply",
    dry_run: bool = False,
) -> dict:
    if not dry_run:
        _assert_safe_out_path(out_rom)

    # Confirm the 104 Wind Tribe Tile16s & Bank $45 palettes are installed on input ROM
    kit_check = subprocess.run(
        [sys.executable, str(ROOT / "Scripts" / "Generate" / "install_wind_tribe_kit.py"), "--rom", str(in_rom), "--check"],
        capture_output=True,
        text=True,
    )
    if kit_check.returncode != 0:
        raise RuntimeError(f"Wind Tribe Sky Kit is not installed on {in_rom}:\n{kit_check.stdout}\n{kit_check.stderr}")

    rom_bytes = in_rom.read_bytes()
    ctx = cos.OverworldContext(rom_bytes)

    edits: list[TileEdit] = []
    protected_set = {(m, x, y): lbl for m, x, y, lbl in PROTECTED_CELLS}
    for z in zones:
        for ed in z.edits:
            if (ed.map_id, ed.lx, ed.ly) in protected_set:
                raise AssertionError(
                    f"Zone {z.zone_id} attempted to touch protected cell {protected_set[(ed.map_id, ed.lx, ed.ly)]}"
                )
            expected = ed.before_tid if mode == "apply" else ed.after_tid
            target = ed.after_tid if mode == "apply" else ed.before_tid
            actual = ctx.screen_grid(ed.map_id)[ed.ly][ed.lx]
            if actual != expected:
                raise ValueError(
                    f"Pre-check mismatch in {z.zone_id} map 0x{ed.map_id:02X} ({ed.lx},{ed.ly}): "
                    f"expected 0x{expected:03X}, found 0x{actual:03X}"
                )
            edits.append(TileEdit(ed.map_id, ed.lx, ed.ly, actual, target))

    summary = {
        "mode": mode,
        "dry_run": dry_run,
        "in_rom": str(in_rom),
        "out_rom": str(out_rom),
        "in_sha256": _sha256(in_rom),
        "zone_count": len(zones),
        "tile_edits": len(edits),
        "zones": [z.zone_id for z in zones],
    }
    if dry_run:
        return summary

    z3ed_bin = sic.find_z3ed_bin()
    if z3ed_bin is None or not z3ed_bin.is_file():
        raise RuntimeError("z3ed binary not found")

    out_rom.parent.mkdir(parents=True, exist_ok=True)
    if out_rom.resolve() != in_rom.resolve():
        shutil.copyfile(in_rom, out_rom)

    for ed in edits:
        _set_tile_z3ed(z3ed_bin, out_rom, ed.map_id, ed.lx, ed.ly, ed.after_tid)

    # Read back all patched cells to verify exact persistence
    post_ctx = cos.OverworldContext(out_rom.read_bytes())
    for ed in edits:
        got = post_ctx.screen_grid(ed.map_id)[ed.ly][ed.lx]
        if got != ed.after_tid:
            raise AssertionError(
                f"Post-write verification failed on 0x{ed.map_id:02X} ({ed.lx},{ed.ly}): "
                f"expected 0x{ed.after_tid:03X}, got 0x{got:03X}"
            )
    summary["out_sha256"] = _sha256(out_rom)
    return summary


def verify_roms(in_rom: Path, out_rom: Path) -> dict:
    z3ed_bin = sic.find_z3ed_bin()
    if z3ed_bin is None:
        raise RuntimeError("z3ed binary not found")
    val = subprocess.run(
        [str(z3ed_bin), "overworld-validate", f"--rom={out_rom}", "--include-tail", "--check-tile16"],
        capture_output=True,
        text=True,
    )
    if val.returncode != 0:
        raise RuntimeError(f"z3ed overworld-validate failed:\n{val.stdout}\n{val.stderr}")

    pre_seams = cos.audit_overworld_seams(in_rom.read_bytes())
    post_seams = cos.audit_overworld_seams(out_rom.read_bytes())

    def sky_seam_errors(rep: dict) -> list[dict]:
        sky = {"0x84", "0x85", "0x86", "0x87", "0x8C", "0x8D", "0x8E", "0x8F"}
        return [s for s in rep["seam_errors"] if s["map_a"] in sky or s["map_b"] in sky]

    def seam_sigs(rep: dict) -> set[tuple]:
        out = set()
        for pair in rep["seam_errors"]:
            for idx in pair["error_tiles"]:
                out.add((pair["map_a"], pair["map_b"], pair["axis"], idx))
        return out

    new_seams = seam_sigs(post_seams) - seam_sigs(pre_seams)
    fixed_seams = seam_sigs(pre_seams) - seam_sigs(post_seams)

    pins = subprocess.run(
        [sys.executable, str(ROOT / "Scripts" / "Build" / "check_tile16_pins.py"), "--rom", str(out_rom)],
        capture_output=True,
        text=True,
    )
    ov = subprocess.run(
        [sys.executable, str(ROOT / "Scripts" / "Build" / "check_overlay_tile16.py"), "--rom", str(out_rom)],
        capture_output=True,
        text=True,
    )
    if pins.returncode != 0:
        raise RuntimeError(f"check_tile16_pins failed:\n{pins.stdout}\n{pins.stderr}")
    if ov.returncode != 0:
        raise RuntimeError(f"check_overlay_tile16 failed:\n{ov.stdout}\n{ov.stderr}")

    return {
        "overworld_validate_rc": val.returncode,
        "tile16_pins_rc": pins.returncode,
        "overlay_tile16_rc": ov.returncode,
        "sky_seam_errors_before": len(sky_seam_errors(pre_seams)),
        "sky_seam_errors_after": len(sky_seam_errors(post_seams)),
        "seams_fixed": sorted(fixed_seams),
        "seams_new_regressions": sorted(new_seams),
    }


def render_before_after_board(in_rom: Path, out_rom: Path, board_png: Path) -> None:
    """Render pixel-accurate Bank $45 before | after comparison board for $8C-$8F & $87."""
    from PIL import Image, ImageDraw

    cat = json.loads((ROOT / "Data" / "graphics" / "sky_overworld" / "wind_tribe_tile16_catalog.json").read_text())
    sheet_high = {int(k, 16): (v["palette_half"] == "HIGH") for k, v in cat["sheets"].items()}

    def bgr555(w: int) -> tuple[int, int, int]:
        return (((w & 31) * 255) // 31, (((w >> 5) & 31) * 255) // 31, (((w >> 10) & 31) * 255) // 31)

    def render_maps(rom_bytes: bytes, map_ids: Sequence[int]) -> dict[int, Image.Image]:
        ctx = cos.OverworldContext(rom_bytes)
        _cap, tables = ctp._native_table_addresses(rom_bytes)
        tile16 = sic.decode_tile16_table(rom_bytes)
        all_sheets: set[int] = set()
        for m in map_ids:
            p = rom_bytes[tables["parent"] + m]
            all_sheets.update(rom_bytes[tables["gfx"] + p * 8 : tables["gfx"] + p * 8 + 8])
        sc = sic.decode_sheet_chars(rom_bytes, all_sheets)

        def read_pal(pc: int, n: int) -> list[tuple[int, int, int]]:
            return [bgr555(struct.unpack_from("<H", rom_bytes, pc + i * 2)[0]) for i in range(n)]

        out_imgs: dict[int, Image.Image] = {}
        for m in map_ids:
            p = rom_bytes[tables["parent"] + m]
            gfx = list(rom_bytes[tables["gfx"] + p * 8 : tables["gfx"] + p * 8 + 8])
            bg = bgr555(struct.unpack_from("<H", rom_bytes, tables["bg_color"] + m * 2)[0])
            mp_id = rom_bytes[tables["main_palette"] + m]
            ps_id = rom_bytes[tables["palette_set"] + m]
            aux1_id, aux2_id, anim_id, _ = rom_bytes[0x075504 + ps_id * 4 : 0x075504 + ps_id * 4 + 4]
            mp_pc = (0x0DE6C8 + mp_id * 70) if mp_id < 6 else (0x22F400 + (mp_id - 6) * 70)
            aux1_pc = (0x0DE86C + aux1_id * 42) if aux1_id < 0x14 else (0x22F900 + (aux1_id - 0x14) * 42)
            aux2_pc = (0x0DE86C + aux2_id * 42) if aux2_id < 0x14 else (0x22F900 + (aux2_id - 0x14) * 42)
            anim_pc = 0x0DE604 + anim_id * 14
            main_c, aux1_c, aux2_c, anim_c = (
                read_pal(mp_pc, 35),
                read_pal(aux1_pc, 21),
                read_pal(aux2_pc, 21),
                read_pal(anim_pc, 7),
            )
            cgram = [[bg] * 16 for _ in range(8)]
            for r in range(5):
                cgram[2 + r][1:8] = main_c[r * 7 : (r + 1) * 7]
            cgram[7][1:8] = anim_c[0:7]
            for r in range(3):
                cgram[2 + r][9:16] = aux1_c[r * 7 : (r + 1) * 7]
                cgram[5 + r][9:16] = aux2_c[r * 7 : (r + 1) * 7]
            cgram[1][1:8] = main_c[0:7]
            cgram[1][9:16] = aux1_c[0:7]

            grid = ctx.screen_grid(m)
            im = Image.new("RGB", (512, 512))
            px = im.load()
            for ty in range(32):
                for tx in range(32):
                    words = tile16[grid[ty][tx]]
                    for qi, w in enumerate(words):
                        ch = w & 0x1FF
                        pal = (w >> 10) & 7
                        hf, vf = bool(w & 0x4000), bool(w & 0x8000)
                        slot = ch // 64
                        sid = gfx[slot]
                        use_high = sheet_high.get(sid, slot in (0, 3, 4, 5))
                        tpx = sc[sid][ch % 64]
                        ox, oy = tx * 16 + (qi & 1) * 8, ty * 16 + (qi >> 1) * 8
                        prow = cgram[pal]
                        for y8 in range(8):
                            sy = (7 - y8) if vf else y8
                            for x8 in range(8):
                                sx = (7 - x8) if hf else x8
                                c = tpx[sy * 8 + sx]
                                if c and use_high:
                                    c += 8
                                px[ox + x8, oy + y8] = prow[c]
            out_imgs[m] = im
        return out_imgs

    maps = [0x8C, 0x8D, 0x8E, 0x8F, 0x87]
    before_imgs = render_maps(in_rom.read_bytes(), maps)
    after_imgs = render_maps(out_rom.read_bytes(), maps)

    # Compose 5 columns x 2 rows (Row 0 = BEFORE, Row 1 = AFTER) at 0.5x scale (256x256 per map)
    tile_sz = 256
    pad = 8
    header_h = 30
    board_w = len(maps) * (tile_sz + pad) + pad
    board_h = 2 * (tile_sz + header_h + pad) + pad
    canvas = Image.new("RGB", (board_w, board_h), (14, 18, 28))
    draw = ImageDraw.Draw(canvas)
    labels = {
        0x8C: "$8C Soaring Pad",
        0x8D: "$8D Causeway Isle",
        0x8E: "$8E Crossroads",
        0x8F: "$8F Tower Approach",
        0x87: "$87 Sky Tower Plaza",
    }
    for row_idx, (prefix, imgs, col_hdr) in enumerate(
        (("BEFORE", before_imgs, (220, 170, 120)), ("AFTER ", after_imgs, (130, 235, 175)))
    ):
        y0 = pad + row_idx * (tile_sz + header_h + pad)
        for col_idx, m in enumerate(maps):
            x0 = pad + col_idx * (tile_sz + pad)
            draw.rectangle([x0, y0, x0 + tile_sz, y0 + header_h - 2], fill=(24, 30, 44))
            draw.text((x0 + 6, y0 + 7), f"{prefix} · {labels[m]}", fill=col_hdr)
            thumb = imgs[m].resize((tile_sz, tile_sz), Image.Resampling.NEAREST)
            canvas.paste(thumb, (x0, y0 + header_h))
    board_png.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(board_png)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--in-rom", required=True, type=Path, help="Input ROM (read-only)")
    ap.add_argument("--out-rom", required=True, type=Path, help="Private output ROM copy")
    ap.add_argument("--mode", choices=("apply", "revert"), default="apply")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--render-board", type=Path, help="Optional before|after comparison PNG path")
    args = ap.parse_args(argv)

    summary = apply_zones(in_rom=args.in_rom, out_rom=args.out_rom, mode=args.mode, dry_run=args.dry_run)
    if args.verify and not args.dry_run:
        summary["verify"] = verify_roms(args.in_rom, args.out_rom)
    if args.render_board and not args.dry_run:
        render_before_after_board(args.in_rom, args.out_rom, args.render_board)
        summary["board_png"] = str(args.render_board)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
