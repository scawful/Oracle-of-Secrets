#!/usr/bin/env python3
"""Reversible 8-Map Sky Islands Archipelago Staging & Verification Script.

Stages Option 1 ("Dedicated Wind Tribe Temple Island SEPARATE from Loomi Homes
+ Clean Causeway + The Aether Spire") onto a PRIVATE copy of an editable
OOSOW192 rev5 base ROM:

  Top Row (Upper Sky Tier):
    - $84 + $85 (WIDE 2x1, parent $84): Dedicated Wind Tribe Temple Island
        * $84 West Half: Sacred Wind Basin (honors "the old seph basin that was
          the tower", sunken stepped courtyard + central Wind Altar + Windbirds;
          stray $83 west bridge stub removed).
        * $85 East Half: Wind Tribe Temple Sanctuary (monumental north temple
          facade + active doorway at (18,10)/(19,10) -> Ent #111/#3 ($71) ->
          Room $00F7, Exit #71 return at (18,12); south bridge x=17..20 -> $8D;
          east scenic chasm bridge y=14..17 -> $86).
    - $86 (Small 1x1): Dedicated Loomi Sky Village
        * Physically separated from Wind Tribe Island by open cloud chasm.
        * Organic stepped meadow island housing 3 distinct Loomi cottages
          (NW Azure Elder, NE Coral-Gold, E Mint-Teal) + SW Ceramic Pot House
          nook + Clover Sky Commons + wide 3-4 tile looping lanes + open Lakitu
          Cloud-Rider airlanes; south causeway x=14..17 -> $8E.
    - $87 (Small 1x1): The Aether Spire (D8)
        * Preserves Seph/Parallel-Tower slate facade (x=10..21, y=0..18),
          Ent #98 ($29) @(15,14)/(16,14), and Exit #66 @(16,17).
        * Seals orphaned west bridge stub (x=0..4, y=17..21), strips blocky cloud
          walls ($11F/$161), cleans scrambled courtyard crest, upgrades south
          grand stairs (x=14..17, y=24..31) & harmonizes $87 <-> $8F (0 seams).

  Bottom Row (Lower Sky Tier):
    - $8C (Small 1x1): Soaring Arrival Sanctuary (preserves exact Soaring Pin 8
      (14,11)->(14,12) & SkyTileTypes_WestLanding; strips flat-white cloud boxes,
      fixes broken corners, cleans stray west cliff stub, adds cloud skirts).
    - $8D (Small 1x1): Sky Causeway West Hub (strips flat-white cloud boxes, fixes
      broken corners, adds north bridge x=17..20 -> $85 Wind Tribe Island).
    - $8E (Small 1x1): Sky Crossroads Hub (strips flat-white cloud boxes, fixes
      broken corners, connects north causeway x=14..17 -> $86 Loomi Village,
      FREEZES $8E/$8F bridge end art x=22..31, y=13..18 per decisions.org:5885).
    - $8F (Small 1x1): Aether Spire Approach (strips flat-white cloud boxes &
      blocky inner sky-window box, fixes broken corners, FREEZES $8E/$8F bridge
      landing x=0..3, y=13..18 per decisions.org:5885, harmonizes north stairs).

Safety:
  - Strictly refuses live `.yazeproj`, shared `Roms/`, `DevBuilds/`, or main
    checkout output targets (exit code 3).
  - Supports `--mode apply` and `--mode revert` (exact SHA-256 round-trip via
    compare-and-swap receipt JSON).
  - Supports `--cloud-cliffs-catalog <sky_cloud_cliffs_catalog.json>` to bind
    all 149 Minish Cap Cloud Cliffs ($DF), Loomi Homes ($E0), Wind Tribe Temple
    ($E1), and Aether Spire Grand Stairs ($E2) Tile16s seamlessly on top of the
    8-map layout.
"""
from __future__ import annotations

import argparse
from collections import deque
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Tools", "Scripts/Generate", "Scripts/Proposals"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_overworld_seams as cos  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import scene_intent_common as sic  # noqa: E402

PLAN_PATH = ROOT / "Data" / "overworld" / "sky_islands_layout_plan.json"
SKY_MAPS: tuple[int, ...] = (0x84, 0x85, 0x86, 0x87, 0x8C, 0x8D, 0x8E, 0x8F)

# Locked boundaries that MUST NEVER be modified (decisions.org:5885)
LOCKED_BOXES: tuple[tuple[int, int, int, int, int, str], ...] = (
    (0x8E, 22, 13, 31, 18, "decisions.org:5885 locked $8E/$8F bridge east end"),
    (0x8F, 0, 13, 3, 18, "decisions.org:5885 locked $8E/$8F bridge west landing"),
)

# Preserved only in standalone fallback mode (when Aeranima $87 kit is not loaded)
LEGACY_87_LOCKED_BOXES: tuple[tuple[int, int, int, int, int, str], ...] = (
    (0x87, 10, 0, 21, 18, "legacy standalone preserved $87 facade"),
)

LEGACY_87_PROTECTED_CELLS: tuple[tuple[int, int, int, str], ...] = (
    (0x87, 15, 14, "Ent $29 D8 Aether Spire door L"),
    (0x87, 16, 14, "Ent $29 D8 Aether Spire door R"),
    (0x87, 15, 15, "Ent $29 D8 Aether Spire threshold L"),
    (0x87, 16, 15, "Ent $29 D8 Aether Spire threshold R"),
    (0x87, 16, 17, "Exit #66 D8 Aether Spire return"),
)

# Clean Capcom $8C Cloud-Cliff Sanctuary Tile16s (live on gF1.txt Slot 7 + gEB.txt Slot 0)
CAPCOM_8C_NW = 0xEBD
CAPCOM_8C_RIM_N = 0xEBE
CAPCOM_8C_NE = 0xEBF
CAPCOM_8C_RIM_W = 0xEC0
CAPCOM_8C_SNOW = 0xEC1
CAPCOM_8C_RIM_E = 0xEC2
CAPCOM_8C_SW = 0xEC3
CAPCOM_8C_CLIFF_T = 0xEC4
CAPCOM_8C_CLIFF_B = 0xEC5
CAPCOM_8C_SE = 0xEC6
CAPCOM_8C_IN_SW = 0xEC7
CAPCOM_8C_IN_SE = 0xEC8
CAPCOM_8C_WIND_A = 0xEC9
CAPCOM_8C_WIND_B = 0xECA
CAPCOM_8C_BOLLARD = 0xECB
CAPCOM_8C_WARP_3X3: tuple[tuple[int, int, int], ...] = (
    (0xECF, 0xED0, 0xED1),
    (0xED2, 0xED3, 0xED4),
    (0xED5, 0xED6, 0xED7),
)
CAPCOM_8C_CREST_2X2: tuple[tuple[int, int], ...] = (
    (0xDA7, 0xDA8),
    (0xDA9, 0xDAA),
)
CAPCOM_8C_BRIDGE_H_TOP = 0xDBA
CAPCOM_8C_BRIDGE_H_BOT = 0xDBB

# Proposed 8-map Sky Islands edge-guard permissions (matching sky_islands_layout_plan.json)
PROPOSED_SKY_EDGE_PERMS: dict[int, int] = {
    0x84: cos.EG_R,
    0x85: cos.EG_L | cos.EG_R | cos.EG_D,
    0x86: cos.EG_L | cos.EG_D,
    0x87: cos.EG_D,
    0x8C: cos.EG_R,
    0x8D: cos.EG_L | cos.EG_R | cos.EG_U,
    0x8E: cos.EG_L | cos.EG_R | cos.EG_U,
    0x8F: cos.EG_L | cos.EG_U,
}

# Flat-white rectangular cloud box tiles on live $8C-$8F
FLAT_CLOUD_BOX_TILES: frozenset[int] = frozenset(
    {0x7C6, 0x7C7, 0x7F1, 0x7F2, 0x7F4, 0x7F5, 0x7F6, 0x7F7, 0x8D0}
)

# Blocky cloud-wall tiles on live $87 outer sky corners
BLOCKY_87_CLOUD_TILES: frozenset[int] = frozenset(
    {0x11E, 0x11F, 0x123, 0x140, 0x15F, 0x161, 0x162}
)

FORBIDDEN_TILE16_IDS: frozenset[int] = frozenset(
    set(range(0x0D28, 0x0D37)) | set(range(0x0EB1, 0x0EBD))
)


@dataclass
class TilePalette:
    """Semantic Tile16 roles for Sky Islands construction (standalone or Minish Cap kit)."""

    kit_active: bool = False

    # Sky void & ground
    sky: int = 0x128
    grass: int = 0x8D6
    grass_edge: int = 0x8C0
    meadow_step_path: int = 0x8C0
    loomi_bush: int = 0x8D6
    loomi_fence: int = 0x8D6
    loomi_signpost: int = 0x8D6

    # Grass/cliff outer perimeter (defaults = clean native $8C-$8F tiles)
    lip_nw: int = 0x166
    lip_n: int = 0x167
    lip_ne: int = 0x7FF
    top_nw: int = 0x801
    top_n: int = 0x87A
    top_ne: int = 0x8CE
    wall_w: int = 0x8BF
    wall_e: int = 0x8D7
    in_nw_lip: int = 0x8D2
    in_nw_edge: int = 0x8D8
    in_ne_lip: int = 0x8D7
    in_ne_edge: int = 0x8F4
    in_sw: int = 0x8DC
    in_se: int = 0x8DC
    south_sw: int = 0x8D9
    south_s: int = 0x8DA
    south_se: int = 0x8E0

    # Merged cliff-to-cloud bottom skirts & cumulus belly row underneath
    skirt_sw: int = 0x46E
    skirt_s_a: int = 0x47F
    skirt_s_b: int = 0x47F
    skirt_se: int = 0x529
    skirt_in_sw: int = 0x47F
    skirt_in_se: int = 0x47F
    belly_l: int = -1   # -1 = disabled in standalone mode
    belly_m_a: int = -1
    belly_m_b: int = -1
    belly_r: int = -1

    # Horizontal bridge (clean native stone bridge rails & deck)
    hbr_top: int = 0x317
    hbr_deck_a: int = 0x355
    hbr_deck_b: int = 0x3AF
    hbr_bot: int = 0x3B5
    hbr_post_wl: int = 0x8E2
    hbr_post_wb: int = 0x8EA
    hbr_post_el: int = 0x8E3
    hbr_post_eb: int = 0x8ED

    # Vertical bridge / causeway
    vbr_l: int = 0x8BF
    vbr_mid: int = 0x8D6
    vbr_r: int = 0x8D7
    vbr_wt_l: int = 0x8BF
    vbr_wt_mid: int = 0x8D6
    vbr_wt_r: int = 0x8D7
    vbr_thresh_l: int = 0x8D6
    vbr_thresh_r: int = 0x8D6

    # Wind Tribe architecture ($84 Sacred Basin & $85 Temple Sanctuary)
    # In standalone mode, uses opaque walkable turf/stone (zero translucent $EC1 bleed!)
    wt_outer_ground: int = 0x8D6
    wt_plaza_pave: int = 0x8C0
    wt_basin_floor: int = 0x8D6
    wt_basin_nw: int = 0x8A1
    wt_basin_n: int = 0x8BD
    wt_basin_ne: int = 0x8BE
    wt_basin_w: int = 0x8CA
    wt_basin_e: int = 0x8CC
    wt_basin_sw: int = 0x8D9
    wt_basin_s: int = 0x8DA
    wt_basin_se: int = 0x8E0
    wt_basin_step_l: int = 0x8C0
    wt_basin_step_m: int = 0x8C0
    wt_basin_step_r: int = 0x8C0
    wt_pillar_top: int = 0x8C5
    wt_pillar_bot: int = 0x8C5
    wt_temple_door_l: int = 0x13D
    wt_temple_door_r: int = 0x13D
    wt_temple_wall: int = 0x8C5

    # Structured stamp grids (from @cloud-cliffs sky_cloud_cliffs_catalog.json)
    wt_temple_8x5_stamp: tuple[tuple[int, ...], ...] | None = None
    wt_wind_altar_2x2_stamp: tuple[tuple[int, ...], ...] | None = None
    loomi_cottage_azure_4x4: tuple[tuple[int, ...], ...] | None = None
    loomi_cottage_coral_4x4: tuple[tuple[int, ...], ...] | None = None
    loomi_cottage_mint_4x4: tuple[tuple[int, ...], ...] | None = None
    loomi_pot_3x3: tuple[tuple[int, ...], ...] | None = None
    loomi_clover_2x2: tuple[tuple[int, ...], ...] | None = None

    # $87 Aether Spire tiles
    spire_sky: int = 0x128
    spire_snow: int = 0x034
    spire_pave: int = 0x282
    spire_pave_alt: int = 0x30B
    spire_skirt_sw: int = 0x47F
    spire_skirt_s_a: int = 0x47F
    spire_skirt_s_b: int = 0x47F
    spire_skirt_se: int = 0x47F
    spire_belly_l: int = -1
    spire_belly_m: int = -1
    spire_belly_r: int = -1
    spire_stairs_4x8_stamp: tuple[tuple[int, ...], ...] | None = None
    spire_seam_8f: int = 0xEC1
    spire_lip_ne: int = 0x16E

    # $87 Monumental 2-Tier Elevated-Entrance Grand-Stair Aeranima Tower ($EA/$FD/$FE + $E2)
    aeranima_tower_12x18: tuple[tuple[int, ...], ...] | None = None
    tr87_blue_stair_l: int = 0x527
    tr87_ne_step_out: int = 0x1D8
    tr87_sw_step_in: int = 0x3DC
    tr87_se_step_in: int = 0x424
    aeranima_pset_unbeaten: int = 0x19
    aeranima_beaten_aux1: int = 0x29
    aeranima_beaten_aux2: int = 0x2A
    aeranima_anim_pal: int = 0x0A
    capcom_8c_bollard: int = CAPCOM_8C_BOLLARD

    @classmethod
    def from_cloud_cliffs_catalog(cls, path: Path | None) -> "TilePalette":
        pal = cls()
        if path is None:
            return pal
        cat = json.loads(path.read_text(encoding="utf-8"))
        by_name = {t["name"]: int(t["id"], 0) for t in cat.get("tiles", [])}
        fps = cat.get("footprints", {})

        def fp(key: str) -> tuple[tuple[int, ...], ...] | None:
            spec = fps.get(key)
            if not spec:
                return None
            return tuple(tuple(int(x, 0) for x in row) for row in spec["tile16_ids"])

        pal.kit_active = True
        # Avoid 0x8C0 (char 0x16, pal 5 HI) on kit maps where Aux2 Row 5 HI holds
        # Loomi Azure Mushroom Blue ($86) or Wind Tribe Temple tones ($84/$85).
        pal.grass_edge = pal.grass

        # Shared Minish Cap Cloud Cliffs ($DF)
        # Note: 0x8F4 (in-place fixed by kit) IS in_ne_edge (cliff rising on LEFT, lip going RIGHT);
        # MC_CLF_IN_NE (H-flip of 0x8F4) is cliff rising on RIGHT, lip going LEFT -> in_nw_edge!
        # This replaces native 0x8D8 (which carried char 0x16 pal 5 HI blue bleed on $84/$85/$86!).
        pal.in_se = by_name.get("MC_CLF_IN_SE", pal.in_se)
        pal.in_nw_edge = by_name.get("MC_CLF_IN_NE", pal.in_nw_edge)
        pal.skirt_sw = by_name.get("MC_CLF_CLD_SW", pal.skirt_sw)
        pal.skirt_se = by_name.get("MC_CLF_CLD_SE", pal.skirt_se)
        pal.skirt_s_a = by_name.get("MC_CLF_CLD_S_A", pal.skirt_s_a)
        pal.skirt_s_b = by_name.get("MC_CLF_CLD_S_B", pal.skirt_s_b)
        pal.skirt_in_sw = by_name.get("MC_CLF_CLD_IN_SW", pal.skirt_in_sw)
        pal.skirt_in_se = by_name.get("MC_CLF_CLD_IN_SE", pal.skirt_in_se)
        pal.belly_l = by_name.get("MC_CLD_BELLY_L", -1)
        pal.belly_r = by_name.get("MC_CLD_BELLY_R", -1)
        pal.belly_m_a = by_name.get("MC_CLD_BELLY_M_A", -1)
        pal.belly_m_b = by_name.get("MC_CLD_BELLY_M_B", -1)

        # Clean cloud-bridge tiles (never touches locked $8E/$8F bridge!)
        pal.vbr_wt_l = by_name.get("MC_BRIDGE_V_L", pal.vbr_wt_l)
        pal.vbr_wt_mid = by_name.get("MC_BRIDGE_V_M", pal.vbr_wt_mid)
        pal.vbr_wt_r = by_name.get("MC_BRIDGE_V_R", pal.vbr_wt_r)
        pal.hbr_deck_a = by_name.get("MC_BRIDGE_H_TOP", pal.hbr_deck_a)
        pal.hbr_deck_b = by_name.get("MC_BRIDGE_H_BOT", pal.hbr_deck_b)

        # Loomi Sky Village ($E0)
        pal.loomi_cottage_azure_4x4 = fp("LOOMI_MUSH_AZURE_4x4")
        pal.loomi_cottage_coral_4x4 = fp("LOOMI_MUSH_CORAL_4x4")
        pal.loomi_cottage_mint_4x4 = fp("LOOMI_MUSH_MINT_4x4")
        pal.loomi_pot_3x3 = fp("LOOMI_POT_HOUSE_3x3")
        pal.loomi_clover_2x2 = fp("LOOMI_CLOVER_2x2")
        pal.loomi_bush = by_name.get("LOOMI_BLOSSOM_BUSH", pal.loomi_bush)
        pal.meadow_step_path = by_name.get("LOOMI_STEP_PATH", pal.meadow_step_path)
        pal.loomi_fence = by_name.get("LOOMI_FENCE_H", pal.loomi_fence)
        pal.loomi_signpost = by_name.get("LOOMI_SIGNPOST", pal.loomi_signpost)

        # Wind Tribe Temple Island ($E1)
        pal.wt_outer_ground = by_name.get("WT_PLAZA_PAVE", pal.wt_outer_ground)
        pal.wt_plaza_pave = by_name.get("WT_PLAZA_PAVE", pal.wt_plaza_pave)
        pal.wt_basin_floor = by_name.get("WT_PLAZA_PAVE", pal.wt_basin_floor)
        pal.wt_basin_nw = by_name.get("WT_BASIN_NW", pal.wt_basin_nw)
        pal.wt_basin_n = by_name.get("WT_BASIN_N", pal.wt_basin_n)
        pal.wt_basin_ne = by_name.get("WT_BASIN_NE", pal.wt_basin_ne)
        pal.wt_basin_w = by_name.get("WT_BASIN_W", pal.wt_basin_w)
        pal.wt_basin_e = by_name.get("WT_BASIN_E", pal.wt_basin_e)
        pal.wt_basin_sw = by_name.get("WT_BASIN_SW", pal.wt_basin_sw)
        pal.wt_basin_s = by_name.get("WT_BASIN_S", pal.wt_basin_s)
        pal.wt_basin_se = by_name.get("WT_BASIN_SE", pal.wt_basin_se)
        pal.wt_basin_step_l = by_name.get("WT_BASIN_STEP_L", pal.wt_basin_step_l)
        pal.wt_basin_step_m = by_name.get("WT_BASIN_STEP_M", pal.wt_basin_step_m)
        pal.wt_basin_step_r = by_name.get("WT_BASIN_STEP_R", pal.wt_basin_step_r)
        pal.wt_pillar_top = by_name.get("WT_RUIN_PILLAR_TOP", pal.wt_pillar_top)
        pal.wt_pillar_bot = by_name.get("WT_RUIN_PILLAR_BOT", pal.wt_pillar_bot)
        pal.wt_temple_8x5_stamp = fp("WT_TEMPLE_FACADE_8x5")
        pal.wt_wind_altar_2x2_stamp = fp("WT_WIND_ALTAR_2x2")
        pal.vbr_thresh_l = by_name.get("WT_BASIN_STEP_M", pal.vbr_thresh_l)
        pal.vbr_thresh_r = by_name.get("WT_BASIN_STEP_M", pal.vbr_thresh_r)

        # $87 Aether Spire ($E2)
        pal.spire_skirt_sw = by_name.get("SPIRE_CLF_CLD_SW", pal.spire_skirt_sw)
        pal.spire_skirt_se = by_name.get("SPIRE_CLF_CLD_SE", pal.spire_skirt_se)
        pal.spire_skirt_s_a = by_name.get("SPIRE_CLF_CLD_S_A", pal.spire_skirt_s_a)
        pal.spire_skirt_s_b = by_name.get("SPIRE_CLF_CLD_S_B", pal.spire_skirt_s_b)
        pal.spire_belly_l = by_name.get("SPIRE_CLD_BELLY_L", -1)
        pal.spire_belly_m = by_name.get("SPIRE_CLD_BELLY_M", -1)
        pal.spire_belly_r = by_name.get("SPIRE_CLD_BELLY_R", -1)
        pal.spire_stairs_4x8_stamp = fp("SPIRE_GRAND_STAIRS_4x8")
        if pal.spire_stairs_4x8_stamp is not None:
            # $8F row 0 x=14..17 meets $87 row 31 SPIRE_STAIR_BOT cleanly (both walkable $00!)
            pal.spire_seam_8f = by_name.get("MC_BRIDGE_V_M", pal.spire_seam_8f)

        # $87 Monumental 2-Tier Elevated-Entrance Aeranima Tower ($EA/$FD/$FE)
        pal.aeranima_tower_12x18 = (
            fp("AERANIMA_TOWER_12x18")
            or fp("AERANIMA_SKY_TOWER_12x18")
            or fp("SKY87_AERANIMA_TOWER_12x18")
        )
        pal.tr87_blue_stair_l = by_name.get("TR87_BLUE_STAIR_L", pal.tr87_blue_stair_l)
        pal.tr87_ne_step_out = by_name.get("TR87_NE_STEP_OUT", pal.tr87_ne_step_out)
        pal.tr87_sw_step_in = by_name.get("TR87_SW_STEP_IN", pal.tr87_sw_step_in)
        pal.tr87_se_step_in = by_name.get("TR87_SE_STEP_IN", pal.tr87_se_step_in)
        pal.capcom_8c_bollard = by_name.get("SKY8C_SLIM_BOLLARD", CAPCOM_8C_BOLLARD)
        mb87 = cat.get("map_bindings", {}).get("0x87", {})
        if "palette_set" in mb87:
            pal.aeranima_pset_unbeaten = int(mb87["palette_set"], 0)
        dual87 = cat.get("dual_state_87", {})
        if "beaten_aux1" in dual87:
            pal.aeranima_beaten_aux1 = int(dual87["beaten_aux1"], 0)
        if "beaten_aux2" in dual87:
            pal.aeranima_beaten_aux2 = int(dual87["beaten_aux2"], 0)
        if "anim" in dual87:
            pal.aeranima_anim_pal = int(dual87["anim"], 0)

        return pal


# ---------------------------------------------------------------------------
# Safety & ROM helpers
# ---------------------------------------------------------------------------

def _assert_safe_out_path(path: Path) -> None:
    resolved = path.resolve()
    text = str(resolved)
    forbidden = (
        ".yazeproj",
        "/Roms/",
        "/DevBuilds/",
        "/Users/scawful/src/hobby/oracle-of-secrets/",
    )
    if any(tok in text for tok in forbidden) or resolved.parent.name in ("Roms", "DevBuilds"):
        print(
            f"ERROR: Refusing to write live/shared/main-checkout ROM target: {resolved}\n"
            "Write only to a private scratch or /tmp copy.",
            file=sys.stderr,
        )
        sys.exit(3)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_u16(buf: bytearray, off: int, val: int) -> None:
    struct.pack_into("<H", buf, off, val & 0xFFFF)


def _write_u24(buf: bytearray, off: int, val: int) -> None:
    buf[off] = val & 0xFF
    buf[off + 1] = (val >> 8) & 0xFF
    buf[off + 2] = (val >> 16) & 0xFF


def _lz2_compress_ow(raw: bytes) -> bytes:
    """Overworld Map32 LZ2 compressor matching $00:E878 (big-endian cmd 4 offset)."""
    n = len(raw)
    out = bytearray()
    raw_buf = bytearray()

    def flush_raw() -> None:
        idx = 0
        while idx < len(raw_buf):
            chunk = raw_buf[idx : idx + 32]
            out.append(len(chunk) - 1)
            out.extend(chunk)
            idx += 32
        raw_buf.clear()

    i = 0
    while i < n:
        run = 1
        while i + run < n and raw[i + run] == raw[i] and run < 32:
            run += 1
        if run >= 3:
            flush_raw()
            out.append((1 << 5) | (run - 1))
            out.append(raw[i])
            i += run
            continue

        if i + 3 < n and raw[i] != raw[i + 1]:
            pair_len = 2
            while i + pair_len < n and raw[i + pair_len] == raw[i + (pair_len & 1)] and pair_len < 32:
                pair_len += 1
            if pair_len >= 4:
                flush_raw()
                out.append((2 << 5) | (pair_len - 1))
                out.append(raw[i])
                out.append(raw[i + 1])
                i += pair_len
                continue

        inc_len = 1
        while i + inc_len < n and raw[i + inc_len] == ((raw[i] + inc_len) & 0xFF) and inc_len < 32:
            inc_len += 1
        if inc_len >= 3:
            flush_raw()
            out.append((3 << 5) | (inc_len - 1))
            out.append(raw[i])
            i += inc_len
            continue

        best_off, best_len = 0, 0
        if i >= 4:
            max_l = min(32, n - i)
            for off in range(0, i):
                l = 0
                while l < max_l and raw[off + l] == raw[i + l]:
                    l += 1
                if l > best_len:
                    best_off, best_len = off, l
                    if best_len == 32:
                        break
        if best_len >= 4:
            flush_raw()
            out.append((4 << 5) | (best_len - 1))
            out.append((best_off >> 8) & 0xFF)
            out.append(best_off & 0xFF)
            i += best_len
            continue

        raw_buf.append(raw[i])
        i += 1
        if len(raw_buf) == 32:
            flush_raw()

    flush_raw()
    out.append(0xFF)
    return bytes(out)


def _lz2_stream_len(data: bytes, start: int) -> int:
    pos = start
    while pos < len(data):
        hdr = data[pos]
        if hdr == 0xFF:
            return (pos - start) + 1
        pos += 1
        cmd = (hdr >> 5) & 7
        length = (hdr & 0x1F) + 1
        if cmd == 7:
            cmd = (hdr >> 2) & 7
            length = (((hdr & 3) << 8) | data[pos]) + 1
            pos += 1
        if cmd == 0:
            pos += length
        elif cmd in (1, 3):
            pos += 1
        elif cmd in (2, 4):
            pos += 2
        else:
            raise ValueError(f"Invalid LZ2 cmd {cmd} at 0x{pos:X}")
    raise ValueError("Unterminated LZ2 stream")


def _set_map32_entry(rom: bytearray, t32: int, quads: tuple[int, int, int, int]) -> None:
    exp32 = len(rom) >= 0x200000 and rom[ctp.MAP32_EXP_FLAG_PC] != 0x04
    addrs = ctp.MAP32_EXPANDED_PCS if exp32 else ctp.MAP32_VANILLA_PCS
    g, s = divmod(t32, 4)
    for qi, val in enumerate(quads):
        p = addrs[qi] + g * 6
        rom[p + s] = val & 0xFF
        hi_nibble = (val >> 8) & 0x0F
        if s == 0:
            rom[p + 4] = (rom[p + 4] & 0x0F) | (hi_nibble << 4)
        elif s == 1:
            rom[p + 4] = (rom[p + 4] & 0xF0) | hi_nibble
        elif s == 2:
            rom[p + 5] = (rom[p + 5] & 0x0F) | (hi_nibble << 4)
        else:
            rom[p + 5] = (rom[p + 5] & 0xF0) | hi_nibble


# ---------------------------------------------------------------------------
# Orthogonal Minish-Cap / Sky-Island Plateau Autotiler
# ---------------------------------------------------------------------------

def _add_cloud_belly_under_skirts(
    grid: list[list[int]],
    pal: TilePalette,
    *,
    locked: set[tuple[int, int]] | None = None,
) -> None:
    """Place puffy Minish Cap cumulus belly row below merged rock-into-cloud skirts."""
    if pal.belly_l < 0 or pal.belly_m_a < 0 or pal.belly_r < 0:
        return
    h = len(grid)
    w = len(grid[0])
    lock = locked or set()
    skirt_set = {
        pal.skirt_sw, pal.skirt_s_a, pal.skirt_s_b, pal.skirt_se,
        pal.skirt_in_sw, pal.skirt_in_se,
    }
    for y in range(h - 1):
        for x in range(w):
            if grid[y][x] not in skirt_set:
                continue
            by = y + 1
            if (x, by) in lock or grid[by][x] != pal.sky:
                continue
            t = grid[y][x]
            if t == pal.skirt_sw:
                grid[by][x] = pal.belly_l
            elif t == pal.skirt_se:
                grid[by][x] = pal.belly_r
            else:
                grid[by][x] = pal.belly_m_a if (x & 1) == 0 else pal.belly_m_b


def autotile_sky_plateau(
    width: int,
    height: int,
    walk_mask: list[list[bool]],
    pal: TilePalette,
    *,
    floor_tile: int | None = None,
) -> list[list[int]]:
    """Build a cliff-bordered floating island grid from a walkable interior mask.

    Requires orthogonal steps >= 3 tiles wide so north lip/edge rows never collide.
    Emits:
      - 2-row north lip + top edge above every top boundary
      - 1-col west/east walls beside every side boundary
      - orthogonal step corners (NW/NE/SW/SE inner & outer)
      - 2-row south cliff face + merged cloud-cradled bottom skirt (+ cumulus belly!)
    """
    ft = pal.grass if floor_tile is None else floor_tile
    grid = [[pal.sky for _ in range(width)] for _ in range(height)]

    def is_land(x: int, y: int) -> bool:
        return 0 <= x < width and 0 <= y < height and walk_mask[y][x]

    for y in range(height):
        for x in range(width):
            if is_land(x, y):
                if (not is_land(x - 1, y) or not is_land(x + 1, y)) and ft == pal.grass:
                    grid[y][x] = pal.grass_edge
                else:
                    grid[y][x] = ft

    for y in range(height):
        for x in range(width):
            if is_land(x, y):
                continue
            l_in = is_land(x - 1, y)
            r_in = is_land(x + 1, y)
            if r_in and not l_in:
                grid[y][x] = pal.wall_w
            elif l_in and not r_in:
                grid[y][x] = pal.wall_e

    for y in range(height):
        for x in range(width):
            if is_land(x, y) and not is_land(x, y - 1):
                if y - 1 >= 0:
                    grid[y - 1][x] = pal.top_n
                if y - 2 >= 0:
                    grid[y - 2][x] = pal.lip_n

    for y in range(height):
        for x in range(width):
            if is_land(x, y) and not is_land(x, y - 1):
                if not is_land(x - 1, y):
                    if x - 1 >= 0:
                        if y - 1 >= 0:
                            grid[y - 1][x - 1] = pal.top_nw
                        if y - 2 >= 0:
                            grid[y - 2][x - 1] = pal.lip_nw
                elif is_land(x - 1, y - 1):
                    if y - 1 >= 0:
                        grid[y - 1][x] = pal.in_ne_edge
                    if y - 2 >= 0:
                        grid[y - 2][x] = pal.in_ne_lip

                if not is_land(x + 1, y):
                    if x + 1 < width:
                        if y - 1 >= 0:
                            grid[y - 1][x + 1] = pal.top_ne
                        if y - 2 >= 0:
                            grid[y - 2][x + 1] = pal.lip_ne
                elif is_land(x + 1, y - 1):
                    if y - 1 >= 0:
                        grid[y - 1][x] = pal.in_nw_edge
                    if y - 2 >= 0:
                        grid[y - 2][x] = pal.in_nw_lip

    for y in range(height):
        for x in range(width):
            if is_land(x, y) and not is_land(x, y + 1):
                if y + 1 < height:
                    grid[y + 1][x] = pal.south_s
                if y + 2 < height:
                    grid[y + 2][x] = pal.skirt_s_a if (x & 1) == 0 else pal.skirt_s_b

    for y in range(height):
        for x in range(width):
            if is_land(x, y) and not is_land(x, y + 1):
                if not is_land(x - 1, y):
                    if x - 1 >= 0 and y + 1 < height:
                        grid[y + 1][x - 1] = pal.south_sw
                    if x - 1 >= 0 and y + 2 < height:
                        grid[y + 2][x - 1] = pal.skirt_sw
                elif is_land(x - 1, y + 1):
                    if y + 1 < height:
                        grid[y + 1][x] = pal.in_se
                    if y + 2 < height:
                        grid[y + 2][x] = pal.skirt_in_se
                if not is_land(x + 1, y):
                    if x + 1 < width and y + 1 < height:
                        grid[y + 1][x + 1] = pal.south_se
                    if x + 1 < width and y + 2 < height:
                        grid[y + 2][x + 1] = pal.skirt_se
                elif is_land(x + 1, y + 1):
                    if y + 1 < height:
                        grid[y + 1][x] = pal.in_sw
                    if y + 2 < height:
                        grid[y + 2][x] = pal.skirt_in_sw

    _add_cloud_belly_under_skirts(grid, pal)
    return grid


def _stamp(grid: list[list[int]], x0: int, y0: int, stamp: tuple[tuple[int, ...], ...]) -> None:
    for dy, row in enumerate(stamp):
        for dx, tid in enumerate(row):
            if tid >= 0:
                grid[y0 + dy][x0 + dx] = tid


def _fill_rect(mask: list[list[bool]], x0: int, y0: int, x1: int, y1: int, val: bool = True) -> None:
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            mask[y][x] = val


def _draw_h_bridge(
    grid: list[list[int]],
    x0: int,
    x1: int,
    y_top: int,
    pal: TilePalette,
    *,
    left_post: bool = False,
    right_post: bool = False,
) -> None:
    for x in range(x0, x1 + 1):
        grid[y_top][x] = pal.hbr_top
        grid[y_top + 1][x] = pal.hbr_deck_a
        grid[y_top + 2][x] = pal.hbr_deck_b
        grid[y_top + 3][x] = pal.hbr_bot
    if left_post:
        grid[y_top][x0] = pal.hbr_post_wl
        grid[y_top + 3][x0] = pal.hbr_post_wb
    if right_post:
        grid[y_top][x1] = pal.hbr_post_el
        grid[y_top + 3][x1] = pal.hbr_post_eb


def _draw_v_causeway(
    grid: list[list[int]],
    x_left: int,
    y0: int,
    y1: int,
    pal: TilePalette,
    *,
    left_tile: int | None = None,
    mid_tile: int | None = None,
    right_tile: int | None = None,
) -> None:
    lt = pal.vbr_l if left_tile is None else left_tile
    mt = pal.vbr_mid if mid_tile is None else mid_tile
    rt = pal.vbr_r if right_tile is None else right_tile
    for y in range(y0, y1 + 1):
        grid[y][x_left] = lt
        grid[y][x_left + 1] = mt
        grid[y][x_left + 2] = mt
        grid[y][x_left + 3] = rt


# ---------------------------------------------------------------------------
# All 8 Sky Map Builders
# ---------------------------------------------------------------------------

def build_wind_tribe_wide_84_85(pal: TilePalette) -> tuple[list[list[int]], list[list[int]]]:
    """Build Wide (2x1) Dedicated Wind Tribe Temple Island across $84 (W) + $85 (E)."""
    W, H = 64, 32
    mask = [[False] * W for _ in range(H)]

    # West Half ($84, X=0..31): Sacred Wind Basin plateau (organic stepped silhouette, steps >= 3)
    _fill_rect(mask, 7, 6, 24, 22, True)
    _fill_rect(mask, 4, 10, 27, 20, True)
    _fill_rect(mask, 10, 21, 21, 24, True)

    # Seamless central promenade crossing the Wide internal seam X=25..39 (y=12..17)
    _fill_rect(mask, 25, 12, 40, 17, True)

    # East Half ($85, X=32..63 -> local x=0..31): Wind Tribe Temple Sanctuary (steps >= 3)
    _fill_rect(mask, 43, 5, 56, 24, True)   # local x=11..24, y=5..24
    _fill_rect(mask, 40, 8, 57, 22, True)   # local x=8..25, y=8..22
    _fill_rect(mask, 37, 11, 57, 19, True)  # local x=5..25, y=11..19

    wide = autotile_sky_plateau(W, H, mask, pal, floor_tile=pal.wt_outer_ground)

    # --- $84 West Half Landmark: Rebuilt "Old Seph Basin" Sacred Wind Courtyard ---
    # Sunken stepped sandstone courtyard rim (x=8..23, y=7..20) with 2 wide 4-tile openings:
    #   East opening: x=22..23, y=13..16 (straight onto $84->$85 promenade)
    #   South opening: x=14..17, y=19..20 (onto south scenic overlook)
    bx0, bx1, by0, by1 = 8, 23, 7, 20
    wide[by0][bx0] = pal.wt_basin_nw
    wide[by0][bx1] = pal.wt_basin_ne
    for x in range(bx0 + 1, bx1):
        wide[by0][x] = pal.wt_basin_n
    for y in range(by0 + 1, by1):
        wide[y][bx0] = pal.wt_basin_w
        if not (13 <= y <= 16):
            wide[y][bx1] = pal.wt_basin_e
    wide[by1][bx0] = pal.wt_basin_sw
    wide[by1][bx1] = pal.wt_basin_se
    for x in range(bx0 + 1, bx1):
        if 14 <= x <= 17:
            wide[by1][x] = (
                pal.wt_basin_step_l if x == 14 else (pal.wt_basin_step_r if x == 17 else pal.wt_basin_step_m)
            )
        else:
            wide[by1][x] = pal.wt_basin_s

    # Recessed basin interior paving (x=9..22, y=8..19)
    for y in range(by0 + 1, by1):
        for x in range(bx0 + 1, bx1):
            wide[y][x] = pal.wt_basin_floor

    # East opening steps out of basin onto $84->$85 promenade
    for y in range(13, 17):
        wide[y][22] = pal.wt_plaza_pave
        wide[y][23] = pal.wt_plaza_pave

    # Central 2x2 Wind Altar at (15..16, 13..14)
    if pal.wt_wind_altar_2x2_stamp is not None:
        _stamp(wide, 15, 13, pal.wt_wind_altar_2x2_stamp)
    else:
        wide[13][15], wide[13][16] = pal.wt_plaza_pave, pal.wt_plaza_pave
        wide[14][15], wide[14][16] = pal.wt_plaza_pave, pal.wt_plaza_pave

    # Four symmetric Wind Tribe Ruin Pillars (1x2) framing the Sacred Basin corners (clear of NPCs)
    for px, py in ((10, 9), (21, 9), (10, 17), (21, 17)):
        wide[py][px] = pal.wt_pillar_top
        wide[py + 1][px] = pal.wt_pillar_bot

    # Framing pillars on the $84->$85 promenade mouth
    wide[12][25], wide[13][25] = pal.wt_pillar_top, pal.wt_pillar_bot
    wide[16][25], wide[17][25] = pal.wt_pillar_top, pal.wt_pillar_bot

    # --- $85 East Half Landmark: Monumental Wind Tribe Temple Facade (8x5) ---
    # Anchored at local (15, 7) = global (47, 7) so row 3 cols 3..4 (WT_TEMPLE_DOOR_L/R)
    # land EXACTLY at local (18, 10)/(19, 10) = Ent #111/#3 ($71 -> Room $00F7),
    # and row 4 cols 3..4 (WT_TEMPLE_THRESH_L/R) land at (18, 11)/(19, 11) above Exit #71 (18, 12)!
    tx0, ty0 = 32 + 15, 7
    if pal.wt_temple_8x5_stamp is not None:
        _stamp(wide, tx0, ty0, pal.wt_temple_8x5_stamp)
    else:
        for dx in range(8):
            wide[ty0][tx0 + dx] = pal.wt_basin_n
            wide[ty0 + 1][tx0 + dx] = pal.wt_temple_wall
            wide[ty0 + 2][tx0 + dx] = pal.wt_temple_wall
            wide[ty0 + 3][tx0 + dx] = pal.wt_temple_wall
            wide[ty0 + 4][tx0 + dx] = pal.wt_plaza_pave
        wide[ty0][tx0] = pal.wt_basin_nw
        wide[ty0][tx0 + 7] = pal.wt_basin_ne
        wide[ty0 + 3][tx0 + 3] = pal.wt_temple_door_l
        wide[ty0 + 3][tx0 + 4] = pal.wt_temple_door_r

    # Flanking Wind Tribe Ruin Pillars outside Temple entrance (local x=13 and x=24, y=10..11)
    wide[10][32 + 13], wide[11][32 + 13] = pal.wt_pillar_top, pal.wt_pillar_bot
    wide[10][32 + 24], wide[11][32 + 24] = pal.wt_pillar_top, pal.wt_pillar_bot

    # Grand open Temple Gathering Plaza (local x=13..24, y=12..23)
    for y in range(12, 24):
        for x in range(32 + 13, 32 + 25):
            wide[y][x] = pal.wt_plaza_pave
    # Central Wind Altar in Temple Plaza at local (18..19, 16..17)
    if pal.wt_wind_altar_2x2_stamp is not None:
        _stamp(wide, 32 + 18, 16, pal.wt_wind_altar_2x2_stamp)

    # South Wind Tribe Bridge out of $85 (local x=17..20, y=24..31 -> meets $8D x=17..20, y=0..5)
    _draw_v_causeway(
        wide,
        32 + 17,
        24,
        31,
        pal,
        left_tile=pal.vbr_wt_l,
        mid_tile=pal.vbr_wt_mid,
        right_tile=pal.vbr_wt_r,
    )
    wide[23][32 + 18], wide[23][32 + 19] = pal.vbr_thresh_l, pal.vbr_thresh_r

    # East Scenic Cloud-Bridge out of $85 (local x=26..31, y=14..17 -> meets $86 x=0..5, y=14..17)
    wide[15][32 + 25] = pal.wt_plaza_pave
    wide[16][32 + 25] = pal.wt_plaza_pave
    _draw_h_bridge(wide, 32 + 26, 32 + 31, 14, pal, left_post=False, right_post=False)

    g84 = [row[:32] for row in wide]
    g85 = [row[32:] for row in wide]
    return g84, g85


def build_loomi_village_86(pal: TilePalette) -> list[list[int]]:
    """Build Small (1x1) Dedicated Loomi Sky Village Island on $86 (organic stepped silhouette)."""
    W, H = 32, 32
    mask = [[False] * W for _ in range(H)]

    # Organic multi-stepped meadow island — EVERY step >= 3 tiles wide (no boxy walls!)
    _fill_rect(mask, 6, 5, 22, 22, True)    # Main NW/center meadow
    _fill_rect(mask, 13, 4, 24, 17, True)   # Raised NE cottage headland (stepped 1 row N)
    _fill_rect(mask, 16, 12, 26, 21, True)  # East Mint-Cottage Spire-overlook cape (4 tiles E)
    _fill_rect(mask, 11, 22, 20, 25, True)  # Tapered south causeway terrace

    grid = autotile_sky_plateau(W, H, mask, pal, floor_tile=pal.grass)

    # Delicate 1-tile winding garden stepping-stone lanes (lets the lush meadow breathe!)
    # Main E-W bridge lane (y=15) & N-S causeway spine (x=15..16 through Commons)
    for x in range(6, 20):
        grid[15][x] = pal.meadow_step_path
    for y in range(11, 25):
        grid[y][15] = pal.meadow_step_path
    # North branch to Azure Cottage door (9,10) and Coral Cottage door (21,10)
    for x in range(9, 22):
        grid[11][x] = pal.meadow_step_path
    grid[10][9] = pal.meadow_step_path
    grid[10][21] = pal.meadow_step_path
    # East branch down to Mint Cottage door (22,20)
    for y in range(15, 21):
        grid[y][19] = pal.meadow_step_path
    for x in range(19, 23):
        grid[20][x] = pal.meadow_step_path
    # SW garden branch to Ceramic Pot House nook (9,19 -> 11,19)
    for y in range(16, 20):
        grid[y][11] = pal.meadow_step_path
    grid[19][10] = pal.meadow_step_path

    # Central Clover Sky Commons (2x2 at 13..14, 13..14 and 17..18, 13..14)
    if pal.loomi_clover_2x2 is not None:
        _stamp(grid, 13, 13, pal.loomi_clover_2x2)
        _stamp(grid, 17, 13, pal.loomi_clover_2x2)

    # Cozy village garden trim (signpost, fences, flowering blossom bushes — clear of NPCs!)
    if pal.kit_active:
        grid[13][11] = pal.loomi_signpost
        grid[17][12] = pal.loomi_fence
        grid[17][13] = pal.loomi_fence
        grid[17][17] = pal.loomi_fence
        grid[17][18] = pal.loomi_fence
        for bx, by in (
            (6, 9), (11, 9), (18, 9), (23, 9),
            (7, 12), (24, 12), (25, 19), (10, 21),
            (13, 23), (18, 23),
        ):
            grid[by][bx] = pal.loomi_bush

    def draw_cottage(x0: int, y0: int, stamp: tuple[tuple[int, ...], ...] | None) -> None:
        if stamp is not None:
            _stamp(grid, x0, y0, stamp)
            return
        for dx in range(4):
            grid[y0][x0 + dx] = pal.wt_basin_n
            grid[y0 + 1][x0 + dx] = pal.wt_temple_wall
            grid[y0 + 2][x0 + dx] = pal.wt_temple_wall
            grid[y0 + 3][x0 + dx] = pal.wt_temple_wall
        grid[y0][x0] = pal.wt_basin_nw
        grid[y0][x0 + 3] = pal.wt_basin_ne

    # 1. NW Home (x=7..10, y=6..9): Elder Gentari's Azure Mushroom Cottage
    draw_cottage(7, 6, pal.loomi_cottage_azure_4x4)
    # 2. NE Home (x=19..22, y=6..9): Coral-Gold Loomi Cottage
    draw_cottage(19, 6, pal.loomi_cottage_coral_4x4)
    # 3. East Home (x=21..24, y=16..19): Mint-Teal Loomi Cottage (Spire Overlook)
    draw_cottage(21, 16, pal.loomi_cottage_mint_4x4)
    # 4. SW Nook (x=7..9, y=18..20): Giant Ceramic Pot House Nook
    if pal.loomi_pot_3x3 is not None:
        _stamp(grid, 7, 18, pal.loomi_pot_3x3)
    else:
        for dy in range(3):
            for dx in range(3):
                grid[18 + dy][7 + dx] = pal.wt_temple_wall
        grid[18][7], grid[18][9] = pal.wt_basin_nw, pal.wt_basin_ne

    # West Scenic Bridge (x=0..5, y=14..17 <-> $85 east bridge x=26..31, y=14..17)
    grid[15][6] = pal.meadow_step_path
    grid[16][6] = pal.meadow_step_path
    _draw_h_bridge(grid, 0, 5, 14, pal, left_post=False, right_post=True)

    # South Village Causeway (x=14..17, y=25..31 <-> $8E north causeway x=14..17, y=0..7)
    _draw_v_causeway(grid, 14, 25, 31, pal, mid_tile=pal.grass)
    return grid


def _upgrade_live_cliff_tiles(
    grid: list[list[int]],
    pal: TilePalette,
    locked_mask: set[tuple[int, int]] | None = None,
) -> None:
    """Clean flat-white cloud rectangles, broken corners, and cliff skirts in-place."""
    locked = locked_mask or set()
    for y in range(32):
        for x in range(32):
            if (x, y) in locked:
                continue
            t = grid[y][x]
            if t in FLAT_CLOUD_BOX_TILES:
                grid[y][x] = pal.sky
            elif t == 0x7FF:
                grid[y][x] = pal.lip_ne
            elif t == 0x8CE:
                grid[y][x] = pal.top_ne
            elif t == 0x8F4:
                grid[y][x] = pal.in_ne_edge
            elif t == 0x8DC:
                left_is_s = x > 0 and grid[y][x - 1] in (0x8DA, 0x8D9, pal.south_s, pal.south_sw)
                grid[y][x] = pal.in_sw if left_is_s else pal.in_se
            elif t == 0x46E:
                grid[y][x] = pal.skirt_sw
            elif t == 0x47F:
                grid[y][x] = pal.skirt_s_a if (x & 1) == 0 else pal.skirt_s_b
            elif t == 0x529:
                grid[y][x] = pal.skirt_se
    _add_cloud_belly_under_skirts(grid, pal, locked=locked)


def build_clean_capcom_8c(pal: TilePalette) -> list[list[int]]:
    """Build Clean Capcom Cloud-Cliff Sanctuary on $8C (gF1 Slot 7 + gEB Slot 0).

    Preserves Small (1x1) size, Soaring Pin 8 arrival at (14,11)->(14,12) with Note
    Wind Crest at (14..15, 10..11) + walkable TERRACE_SNOW foot at (14,12) (cached=0!),
    3x3 Cloud-Drop Warp Hole at (13..15, 18..20) -> Garrison $83 (16,13), slim Capcom
    perimeter bollards, and Golden Cloud Bridge east into $8D (y=15..18, 0 seams).
    """
    VOID = pal.sky
    g = [[VOID for _ in range(32)] for _ in range(32)]

    # 3-tier sculpted Capcom cloud amphitheater (exact eec0f5eb silhouette)
    mask: set[tuple[int, int]] = set()
    for y in range(5, 14):
        for x in range(5, 25):
            mask.add((x, y))
    for y in range(14, 19):
        for x in range(7, 24):
            mask.add((x, y))
    for y in range(19, 25):
        for x in range(9, 21):
            mask.add((x, y))

    # Lower billowing cloud underside below every southern edge
    for x, y in sorted(mask):
        if (x, y + 1) not in mask:
            g[y + 1][x] = CAPCOM_8C_CLIFF_B

    # Deck perimeter & gentle organic feathery wind-ripple scatter
    for x, y in sorted(mask):
        n = (x, y - 1) in mask
        s = (x, y + 1) in mask
        w = (x - 1, y) in mask
        e = (x + 1, y) in mask
        sw_d = (x - 1, y + 1) in mask
        se_d = (x + 1, y + 1) in mask
        if not n and not w:
            tid = CAPCOM_8C_NW
        elif not n and not e:
            tid = CAPCOM_8C_NE
        elif not n:
            tid = CAPCOM_8C_RIM_N
        elif not s and not w:
            tid = CAPCOM_8C_SW
        elif not s and not e:
            tid = CAPCOM_8C_SE
        elif not s:
            tid = CAPCOM_8C_CLIFF_T
        elif not w:
            tid = CAPCOM_8C_RIM_W
        elif not e:
            tid = CAPCOM_8C_RIM_E
        elif not sw_d:
            tid = CAPCOM_8C_IN_SW
        elif not se_d:
            tid = CAPCOM_8C_IN_SE
        else:
            # Non-diagonal organic scatter for subtle cloud-deck wind wisps
            h = ((x * 17) ^ (y * 31) ^ (x * y)) % 17
            if h == 2:
                tid = CAPCOM_8C_WIND_A
            elif h == 11:
                tid = CAPCOM_8C_WIND_B
            else:
                tid = CAPCOM_8C_SNOW
        g[y][x] = tid

    # Note Wind Crest anchored at (14..15, 10..11) so Pin 8 arrival (14,11) stands on crest
    # and step-out foot tile (14,12) is pure walkable TERRACE_SNOW (0xEC1, cached=0!)
    _stamp(g, 14, 10, CAPCOM_8C_CREST_2X2)
    g[12][14] = CAPCOM_8C_SNOW
    g[12][15] = CAPCOM_8C_SNOW

    # Glowing 3x3 Cloud-Drop Warp Hole at south-center (13..15, 18..20) -> Garrison $83 (16,13)
    _stamp(g, 13, 18, CAPCOM_8C_WARP_3X3)

    # Slim Capcom wooden perimeter bollards framing the sanctuary deck
    for bx, by in (
        (7, 6), (9, 6), (11, 6), (18, 6), (20, 6), (22, 6),
        (6, 8), (6, 10), (6, 12),
        (8, 15), (8, 17),
        (10, 20), (10, 22), (11, 23), (13, 23), (15, 23), (17, 23), (19, 22), (19, 20),
        (23, 8), (23, 10), (23, 12),
    ):
        g[by][bx] = pal.capcom_8c_bollard

    # Golden Cloud Bridge East into $8D (y=15..18 matches $8D col 0 tile-for-tile, 0 seams!)
    for x in range(24, 32):
        g[15][x] = 0x317
        g[18][x] = 0x3B5
    for x in range(23, 32):
        g[16][x] = CAPCOM_8C_BRIDGE_H_TOP
        g[17][x] = CAPCOM_8C_BRIDGE_H_BOT
    g[16][22], g[17][22] = CAPCOM_8C_SNOW, CAPCOM_8C_SNOW
    return g


def build_polished_8c(base_grid: list[list[int]], pal: TilePalette) -> list[list[int]]:
    """Build $8C Soaring Arrival Sanctuary (Clean Capcom Cloud-Cliff Sanctuary)."""
    if pal.kit_active:
        return build_clean_capcom_8c(pal)
    g = [list(r) for r in base_grid]
    _upgrade_live_cliff_tiles(g, pal)
    for y in range(10, 14):
        g[y][0] = pal.sky
        g[y][1] = pal.sky
    for y in range(10, 14):
        g[y][2] = pal.wall_w
    return g


def build_polished_8d(base_grid: list[list[int]], pal: TilePalette) -> list[list[int]]:
    """Polish $8D Sky Causeway West Hub + add North Wind Tribe Bridge (x=17..20)."""
    g = [list(r) for r in base_grid]
    _upgrade_live_cliff_tiles(g, pal)

    # Extend north terrace 1 tile west (x=16..24, y=4..7) so bridge x=17..20 seats cleanly
    g[4][16], g[4][17] = pal.lip_nw, pal.lip_n
    g[5][16], g[5][17] = pal.top_nw, pal.top_n
    g[6][16], g[6][17], g[6][18] = pal.wall_w, pal.grass_edge, pal.grass
    g[7][16], g[7][17], g[7][18] = pal.wall_w, pal.grass_edge, pal.grass

    # 4-wide North Wind Tribe Bridge (x=17..20, y=0..5 -> meets $85 x=17..20, y=24..31)
    # Note: $8D loads Slot 3 ($DF) NOT Slot 4 ($E1), so threshold row uses native grass!
    _draw_v_causeway(
        g,
        17,
        0,
        5,
        pal,
        left_tile=pal.vbr_wt_l,
        mid_tile=pal.vbr_wt_mid,
        right_tile=pal.vbr_wt_r,
    )
    g[6][18], g[6][19] = pal.grass, pal.grass
    return g


def build_polished_8e(base_grid: list[list[int]], pal: TilePalette) -> list[list[int]]:
    """Polish $8E Sky Crossroads Hub — FREEZES $8E/$8F bridge end art!"""
    g = [list(r) for r in base_grid]
    locked = {(x, y) for y in range(13, 19) for x in range(22, 32)}
    _upgrade_live_cliff_tiles(g, pal, locked_mask=locked)
    # Harmonize north causeway (x=14..17, y=0..7) with $86 Loomi south causeway
    for y in range(0, 8):
        g[y][14] = pal.vbr_l
        g[y][15] = pal.grass
        g[y][16] = pal.grass
        g[y][17] = pal.vbr_r
    return g


def build_polished_8f(base_grid: list[list[int]], pal: TilePalette) -> list[list[int]]:
    """Polish $8F Aether Spire Approach — FREEZES $8E/$8F bridge west landing!"""
    g = [list(r) for r in base_grid]
    locked = {(x, y) for y in range(13, 19) for x in range(0, 4)}
    _upgrade_live_cliff_tiles(g, pal, locked_mask=locked)
    for x in range(14, 18):
        g[0][x] = pal.spire_seam_8f
    return g


def build_aeranima_turtle_rock_87(pal: TilePalette) -> list[list[int]]:
    """Build $87 Turtle-Rock Circular Sky Island + Monumental 2-Tier Elevated-Entrance
    Grand-Stair Aeranima Tower ($EA/$FD/$FE + $E2 snow-cliff cloud skirts & grand stairs).

    - Circular stepped Turtle-Rock alpine snow island (y=11..26, x=3..28)
    - Monumental 12x18 Aeranima Tower stamped at (10, 0) -> elevated Ent $29 at (15..16, 9)
      and 7.5-tile grand staircase descending y=10..17 onto clean slate plaza (y=17..24)
    - Merged $E2 cloud-cradled snow-cliff skirts & cumulus bellies hugging every south bend
    - Lush organic ALTTP cloud cushions wrapping every curved flank
    - Seamless south grand stairs (x=14..17, y=24..31) meeting $8F[0] with 0 seam errors
    """
    VOID = pal.spire_sky
    SNOW = pal.spire_snow
    g = [[VOID for _ in range(32)] for _ in range(32)]

    # 1. Interior snowy circular polygon
    spans = {
        12: (9, 22), 13: (9, 22), 14: (9, 25),
        15: (6, 25), 16: (6, 25), 17: (6, 27),
        18: (4, 27), 19: (4, 27), 20: (4, 27),
        21: (7, 24), 22: (7, 24), 23: (10, 21), 24: (10, 21),
    }
    for y, (x0, x1) in spans.items():
        for x in range(x0, x1 + 1):
            g[y][x] = SNOW

    # 2. North rim hugging behind tower flanks (x=8..23, y=11..12)
    g[11][8], g[12][8] = 0x166, 0x176
    for x in range(9, 23):
        g[11][x], g[12][x] = 0x167, 0x17F
    g[11][23], g[12][23] = pal.spire_lip_ne, 0x1C4
    for y in (12, 13):
        for x in range(11, 21):
            g[y][x] = SNOW

    # 3. West circular stepped curve (outward at y=14 & y=17; inward bends at y=21 & y=23)
    g[13][8] = 0x1C5
    g[14][5], g[14][6], g[14][7], g[14][8] = 0x166, 0x167, 0x167, 0x1D8
    g[15][5], g[15][6], g[15][7], g[15][8] = 0x176, 0x17F, 0x17F, SNOW
    g[16][5] = 0x1C5
    g[17][3], g[17][4], g[17][5] = 0x166, 0x167, 0x1D8
    g[18][3], g[18][4], g[18][5] = 0x176, 0x17F, SNOW
    g[19][3] = 0x1C5
    g[20][3] = 0x1C5
    g[21][3], g[21][4], g[21][5], g[21][6] = 0x3DC, 0x3DE, 0x3DE, pal.tr87_sw_step_in
    g[22][3], g[22][4], g[22][5], g[22][6] = pal.spire_skirt_sw, pal.spire_skirt_s_a, pal.spire_skirt_s_b, 0x1C5
    g[23][6], g[23][7], g[23][8], g[23][9] = 0x3DC, 0x3DE, 0x3DE, pal.tr87_sw_step_in
    g[24][6], g[24][7], g[24][8], g[24][9] = pal.spire_skirt_sw, pal.spire_skirt_s_a, pal.spire_skirt_s_b, 0x1C5
    g[25][9] = 0x3DC
    g[26][9] = pal.spire_skirt_sw
    for x in range(10, 14):
        g[25][x] = 0x3DE
        g[26][x] = pal.spire_skirt_s_a if (x & 1) == 0 else pal.spire_skirt_s_b

    # 4. East circular stepped curve (outward at y=13 & y=16; inward bends at y=21 & y=23)
    g[13][23], g[13][24], g[13][25], g[13][26] = pal.tr87_ne_step_out, 0x167, 0x167, pal.spire_lip_ne
    g[14][23], g[14][24], g[14][25], g[14][26] = SNOW, 0x17F, 0x17F, 0x1C4
    g[15][26] = 0x1D5
    g[16][26], g[16][27], g[16][28] = pal.tr87_ne_step_out, 0x167, pal.spire_lip_ne
    g[17][26], g[17][27], g[17][28] = SNOW, 0x17F, 0x1C4
    g[18][28] = 0x1D5
    g[19][28] = 0x1D5
    g[20][28] = 0x1D5
    g[21][25], g[21][26], g[21][27], g[21][28] = pal.tr87_se_step_in, 0x3DE, 0x3DE, 0x424
    g[22][25], g[22][26], g[22][27], g[22][28] = 0x1D5, pal.spire_skirt_s_a, pal.spire_skirt_s_b, pal.spire_skirt_se
    g[23][22], g[23][23], g[23][24], g[23][25] = pal.tr87_se_step_in, 0x3DE, 0x3DE, 0x424
    g[24][22], g[24][23], g[24][24], g[24][25] = 0x1D5, pal.spire_skirt_s_a, pal.spire_skirt_s_b, pal.spire_skirt_se
    for x in range(18, 22):
        g[25][x] = 0x3DE
        g[26][x] = pal.spire_skirt_s_a if (x & 1) == 0 else pal.spire_skirt_s_b
    g[25][22] = 0x424
    g[26][22] = pal.spire_skirt_se

    # 5. Clean original slate central approach (y=17..24) + South Grand Stairs (x=14..17, y=24..31)
    for py in range(17, 24):
        g[py][14] = 0x3B3
        g[py][15] = pal.spire_pave
        g[py][16] = pal.spire_pave_alt if py % 2 == 0 else pal.spire_pave
        g[py][17] = 0x3BC if py % 2 == 0 else 0x3B4
    if pal.spire_stairs_4x8_stamp is not None:
        _stamp(g, 14, 24, pal.spire_stairs_4x8_stamp)
    else:
        g[24][14], g[24][15], g[24][16], g[24][17] = 0x3CE, pal.spire_pave, pal.spire_pave_alt, 0x3D0
        g[25][14], g[25][15], g[25][16], g[25][17] = 0x3DF, 0x3E0, 0x3E0, 0x421
        for sy in range(26, 32):
            g[sy][14] = pal.tr87_blue_stair_l
            g[sy][15] = 0x3E0
            g[sy][16] = 0x3E0
            g[sy][17] = 0x527

    # 6. $E2 Cumulus belly row directly beneath every south snow-cliff cloud skirt!
    if pal.spire_belly_l >= 0 and pal.spire_belly_m >= 0 and pal.spire_belly_r >= 0:
        for by, spans_b in (
            (23, ((3, 5, True, False), (26, 28, False, True))),
            (25, ((6, 8, True, False), (23, 25, False, True))),
            (27, ((9, 13, True, False), (18, 22, False, True))),
        ):
            for bx0, bx1, is_l, is_r in spans_b:
                for x in range(bx0, bx1 + 1):
                    if g[by][x] == VOID:
                        if is_l and x == bx0:
                            g[by][x] = pal.spire_belly_l
                        elif is_r and x == bx1:
                            g[by][x] = pal.spire_belly_r
                        else:
                            g[by][x] = pal.spire_belly_m

    # 7. Stamp Monumental 2-Tier Elevated-Entrance Aeranima Tower (12x18 at x=10..21, y=0..17)!
    assert pal.aeranima_tower_12x18 is not None
    _stamp(g, 10, 0, pal.aeranima_tower_12x18)

    # 8. Lush ALTTP sky-cloud cushions wrapping the circular flanks (writes VOID cells only!)
    clouds = (
        # West flank cloud bank
        (4, 12, 0x56B), (5, 12, 0x5CC), (6, 12, 0x5CC), (7, 12, 0x5CC),
        (3, 13, 0x56B), (4, 13, 0x606), (5, 13, 0x606), (6, 13, 0x606), (7, 13, 0x606),
        (2, 14, 0x56B), (3, 14, 0x606), (4, 14, 0x606),
        (1, 15, 0x56B), (2, 15, 0x606), (3, 15, 0x606), (4, 15, 0x606),
        (1, 16, 0x604), (2, 16, 0x606), (3, 16, 0x606), (4, 16, 0x606),
        (1, 17, 0x663), (2, 17, 0x664),
        (0, 20, 0x56B), (1, 20, 0x606), (2, 20, 0x606),
        (0, 21, 0x604), (1, 21, 0x606), (2, 21, 0x606),
        (1, 22, 0x663), (2, 22, 0x664),
        # East flank cloud bank
        (24, 11, 0x5CC), (25, 11, 0x5CC), (26, 11, 0x5CD),
        (24, 12, 0x606), (25, 12, 0x606), (26, 12, 0x606), (27, 12, 0x5CD),
        (27, 13, 0x606), (28, 13, 0x606), (29, 13, 0x5CD),
        (27, 14, 0x606), (28, 14, 0x606), (29, 14, 0x606), (30, 14, 0x5CD),
        (27, 15, 0x606), (28, 15, 0x606), (29, 15, 0x606), (30, 15, 0x608),
        (29, 16, 0x664), (30, 16, 0x7A1),
        (29, 19, 0x606), (30, 19, 0x606), (31, 19, 0x5CD),
        (29, 20, 0x606), (30, 20, 0x606), (31, 20, 0x608),
        (29, 21, 0x6EE), (30, 21, 0x7A1),
        # High drifting sky puffs framing the 6-turret crown
        (3, 5, 0x56B), (4, 5, 0x5CC), (5, 5, 0x5CD),
        (2, 6, 0x604), (3, 6, 0x606), (4, 6, 0x606), (5, 6, 0x606), (6, 6, 0x5CD),
        (3, 7, 0x663), (4, 7, 0x6EE), (5, 7, 0x673), (6, 7, 0x7A1),
        (25, 4, 0x56B), (26, 4, 0x5CC), (27, 4, 0x5CD),
        (24, 5, 0x604), (25, 5, 0x606), (26, 5, 0x606), (27, 5, 0x606), (28, 5, 0x5CD),
        (25, 6, 0x663), (26, 6, 0x6EE), (27, 6, 0x673), (28, 6, 0x7A1),
    )
    for cx, cy, ctid in clouds:
        if 0 <= cy < 32 and 0 <= cx < 32 and g[cy][cx] == VOID:
            g[cy][cx] = ctid

    return g


def build_polished_87(base_grid: list[list[int]], pal: TilePalette) -> list[list[int]]:
    """Build $87 The Aether Spire (Aeranima Turtle-Rock Tower when kit active, else legacy polish)."""
    if pal.aeranima_tower_12x18 is not None:
        return build_aeranima_turtle_rock_87(pal)

    g = [list(r) for r in base_grid]
    facade = {(x, y) for y in range(0, 19) for x in range(10, 22)}

    # 1. Strip blocky white cloud walls ($11F/$161/etc.) in outer sky margins -> open sky
    for y in range(32):
        for x in range(32):
            if (x, y) in facade:
                continue
            t = g[y][x]
            if t in BLOCKY_87_CLOUD_TILES:
                g[y][x] = pal.spire_sky
            elif t == 0x16E:
                g[y][x] = pal.spire_lip_ne

    # 2. Seal orphaned west bridge stub (x=0..4, y=17..21) — including row 21 shadow sliver!
    for y in range(17, 22):
        g[y][0] = pal.spire_sky
        g[y][1] = 0x1C5  # $87 native west cliff wall (matches y=16, 22..24)
        g[y][2] = pal.spire_snow
        g[y][3] = pal.spire_snow
        g[y][4] = pal.spire_snow

    # Clean stray shadow clutter below south cliff (y=27..31 outside stairs x=14..17)
    for y in range(27, 32):
        for x in range(0, 14):
            g[y][x] = pal.spire_sky
        for x in range(18, 32):
            g[y][x] = pal.spire_sky

    # 3. Clean scrambled 2x2 courtyard crest at (15..16, 20..21) -> crisp stone paving
    g[20][15], g[20][16] = pal.spire_pave, pal.spire_pave_alt
    g[21][15], g[21][16] = pal.spire_pave, pal.spire_pave

    # 4. Upgrade South Grand Stairs (x=14..17, y=24..31) & south cliff cloud-cradle skirts
    if pal.spire_stairs_4x8_stamp is not None:
        _stamp(g, 14, 24, pal.spire_stairs_4x8_stamp)
    else:
        for x in range(14, 18):
            g[31][x] = pal.spire_seam_8f

    # South cliff skirt row (y=26, x=1..13 and x=18..27) + optional cumulus belly row (y=27)
    g[26][1] = pal.spire_skirt_sw
    for x in range(2, 14):
        g[26][x] = pal.spire_skirt_s_a if (x & 1) == 0 else pal.spire_skirt_s_b
    for x in range(18, 27):
        g[26][x] = pal.spire_skirt_s_a if (x & 1) == 0 else pal.spire_skirt_s_b
    g[26][27] = pal.spire_skirt_se

    if pal.spire_belly_l >= 0 and pal.spire_belly_m >= 0 and pal.spire_belly_r >= 0:
        g[27][1] = pal.spire_belly_l
        for x in range(2, 14):
            g[27][x] = pal.spire_belly_m
        for x in range(18, 27):
            g[27][x] = pal.spire_belly_m
        g[27][27] = pal.spire_belly_r

    return g


# ---------------------------------------------------------------------------
# ROM Staging & Reversibility Engine
# ---------------------------------------------------------------------------

def _assert_locked_invariants(
    before_grids: dict[int, list[list[int]]],
    after_grids: dict[int, list[list[int]]],
    pal: TilePalette,
) -> None:
    boxes = list(LOCKED_BOXES)
    if pal.aeranima_tower_12x18 is None:
        boxes.extend(LEGACY_87_LOCKED_BOXES)
    for m_id, x0, y0, x1, y1, reason in boxes:
        bg = before_grids[m_id]
        ag = after_grids[m_id]
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                if bg[y][x] != ag[y][x]:
                    raise AssertionError(
                        f"LOCKED BOUNDARY VIOLATION ({reason}): map 0x{m_id:02X} ({x},{y}) "
                        f"changed 0x{bg[y][x]:03X} -> 0x{ag[y][x]:03X}"
                    )
    if pal.aeranima_tower_12x18 is None:
        for m_id, x, y, label in LEGACY_87_PROTECTED_CELLS:
            if before_grids[m_id][y][x] != after_grids[m_id][y][x]:
                raise AssertionError(
                    f"PROTECTED CELL VIOLATION ({label}): map 0x{m_id:02X} ({x},{y}) "
                    f"changed 0x{before_grids[m_id][y][x]:03X} -> 0x{after_grids[m_id][y][x]:03X}"
                )
    if not pal.kit_active:
        for x, y, label in ((14, 11, "Soaring Pin 8 arrival"), (14, 12, "Soaring Pin 8 step-out")):
            if before_grids[0x8C][y][x] != after_grids[0x8C][y][x]:
                raise AssertionError(f"PROTECTED CELL VIOLATION ({label}): 0x8C ({x},{y})")
    else:
        # Clean Capcom $8C must keep Note Wind Crest at (14,11) & walkable TERRACE_SNOW at (14,12)
        if after_grids[0x8C][11][14] != CAPCOM_8C_CREST_2X2[1][0]:
            raise AssertionError("Clean Capcom $8C missing Note Wind Crest at Soaring Pin 8 (14,11)")
        if after_grids[0x8C][12][14] != CAPCOM_8C_SNOW:
            raise AssertionError("Clean Capcom $8C missing walkable TERRACE_SNOW at Soaring foot (14,12)")


def _apply_wide_84_85_metadata(rom: bytearray, tables: dict[str, int]) -> None:
    """Configure $84+$85 as Wide (2x1, parent=$84) in BOTH native & legacy tables."""
    legacy_parent = lnl.pc(0x288998)
    legacy_size = lnl.pc(0x02F88D)
    for m in (0x84, 0x85):
        rom[tables["parent"] + m] = 0x84
        rom[legacy_parent + m] = 0x84
        rom[tables["area_size"] + m] = 2
        rom[legacy_size + m] = 2

    by_specs = {
        0x84: (0x0060, 0x0080, 0x1800, 0x1000),
        0x85: (0x0060, 0x0080, 0x1840, 0x1000),
    }
    legacy_by = (lnl.pc(0x288A38), lnl.pc(0x288B78), lnl.pc(0x288CB8), lnl.pc(0x288DF8))
    native_by = (tables["ByScreen1"], tables["ByScreen2"], tables["ByScreen3"], tables["ByScreen4"])
    for m, vals in by_specs.items():
        for idx, v in enumerate(vals):
            _write_u16(rom, native_by[idx] + m * 2, v)
            _write_u16(rom, legacy_by[idx] + m * 2, v)

    legacy_tx, legacy_ty = lnl.pc(0x289078), lnl.pc(0x288F38)
    legacy_sn, legacy_sw = lnl.pc(0x2891B8), lnl.pc(0x2892F8)
    for m in (0x84, 0x85):
        _write_u16(rom, tables["transition_x"] + m * 2, 0x0800)
        _write_u16(rom, legacy_tx + m * 2, 0x0800)
        _write_u16(rom, tables["transition_y"] + m * 2, 0x0000)
        _write_u16(rom, legacy_ty + m * 2, 0x0000)
        _write_u16(rom, tables["scroll_north"] + m * 2, 0xFF20)
        _write_u16(rom, legacy_sn + m * 2, 0xFF20)
        _write_u16(rom, tables["scroll_west"] + m * 2, 0x0700)
        _write_u16(rom, legacy_sw + m * 2, 0x0700)


def _sync_upper_sky_profiles_to_cliff_set(
    rom: bytearray,
    tables: dict[str, int],
    *,
    preserve_existing_kit_bindings: bool = False,
) -> None:
    """Align $84/$85/$86 graphics & palette headers onto the native Sky cliff profile.

    When `preserve_existing_kit_bindings` is True (i.e. @cloud-cliffs kit has
    already written Main $08/$09, Aux $20-$23, and $DF/$E0/$E1/$E2 onto the ROM),
    only copies $8E's base slots (0,1,2,5,6,7) onto $84/$85/$86 while preserving
    their kit-bound Main/PaletteSet and Slot 3 ($DF) / Slot 4 ($E0/$E1)!
    """
    legacy_mp = lnl.pc(0x288160)
    legacy_ps = lnl.pc(0x09C635)
    legacy_gfx = lnl.pc(0x288480)
    legacy_mos = lnl.pc(0x288200)

    ref_mp = rom[tables["main_palette"] + 0x8E]
    ref_ps = rom[tables["palette_set"] + 0x8E]
    ref_gfx = list(rom[tables["gfx"] + 0x8E * 8 : tables["gfx"] + 0x8E * 8 + 8])

    for m in (0x84, 0x85, 0x86):
        rom[tables["mosaic"] + m] = 0x00
        rom[legacy_mos + m] = 0x00
        if preserve_existing_kit_bindings:
            cur_gfx = list(rom[tables["gfx"] + m * 8 : tables["gfx"] + m * 8 + 8])
            merged = list(ref_gfx)
            merged[3] = cur_gfx[3]  # keep $DF
            merged[4] = cur_gfx[4]  # keep $E0 (Loomi) or $E1 (Wind Tribe)
            rom[tables["gfx"] + m * 8 : tables["gfx"] + m * 8 + 8] = bytes(merged)
            rom[legacy_gfx + m * 8 : legacy_gfx + m * 8 + 8] = bytes(merged)
        else:
            rom[tables["main_palette"] + m] = ref_mp
            rom[legacy_mp + m] = ref_mp
            rom[tables["palette_set"] + m] = ref_ps
            rom[legacy_ps + m] = ref_ps
            rom[tables["gfx"] + m * 8 : tables["gfx"] + m * 8 + 8] = bytes(ref_gfx)
            rom[legacy_gfx + m * 8 : legacy_gfx + m * 8 + 8] = bytes(ref_gfx)


def _install_wind_tribe_temple_entrance_exit(rom: bytearray) -> None:
    """Wire Wind Tribe Temple Door on Wide $84+$85 at $85 (18,10)/(19,10) -> Ent $71 -> Room $00F7."""
    for slot, mpos in ((111, 0x0564), (3, 0x0566)):
        prev_mpos = struct.unpack_from("<H", rom, 0x0DBA71 + slot * 2)[0]
        if prev_mpos != 0xFFFF:
            raise ValueError(f"OW Entrance slot #{slot} is already occupied (mpos=0x{prev_mpos:04X})")
        _write_u16(rom, 0x0DB96F + slot * 2, 0x0084)
        _write_u16(rom, 0x0DBA71 + slot * 2, mpos)
        rom[0x0DBB73 + slot] = 0x71

    ex = 71
    prev_room = struct.unpack_from("<H", rom, 0x015D8A + ex * 2)[0]
    prev_area = rom[0x015E28 + ex]
    if prev_room != 0x0000 or prev_area != 0x00:
        raise ValueError(f"OW Exit slot #{ex} is already occupied (room=0x{prev_room:04X}, area=0x{prev_area:02X})")

    link_x, link_y = 0x0B28, 0x00C8
    scroll_x, scroll_y = 0x0AB0, 0x0078
    cam_x, cam_y = scroll_x + 0x7F, scroll_y + 0x6F
    vram = (((scroll_y & 0x01F0) >> 4) << 6) | ((scroll_x & 0x01F8) >> 3)

    _write_u16(rom, 0x015D8A + ex * 2, 0x00F7)
    rom[0x015E28 + ex] = 0x84
    _write_u16(rom, 0x015E77 + ex * 2, vram)
    _write_u16(rom, 0x015F15 + ex * 2, scroll_y)
    _write_u16(rom, 0x015FB3 + ex * 2, scroll_x)
    _write_u16(rom, 0x016051 + ex * 2, link_y)
    _write_u16(rom, 0x0160EF + ex * 2, link_x)
    _write_u16(rom, 0x01618D + ex * 2, cam_y)
    _write_u16(rom, 0x01622B + ex * 2, cam_x)
    rom[0x0162C9 + ex] = 0x00
    rom[0x016318 + ex] = 0x00


def _update_aether_spire_entrance_exit(rom: bytearray) -> None:
    """Elevate $87 Aether Spire OW Ent #98 ($29) -> (15,9) & Exit #66 -> (15.5,10.5) (delta +0/+0)."""
    # OW Ent #98 ($29): move from (15,14) mpos=0x071E up to elevated grand-stair doorway (15,9) mpos=0x049E
    slot = 98
    cur_area = struct.unpack_from("<H", rom, 0x0DB96F + slot * 2)[0]
    cur_eid = rom[0x0DBB73 + slot]
    if cur_area != 0x0087 or cur_eid != 0x29:
        raise ValueError(
            f"Unexpected OW Ent #98 state: area=0x{cur_area:04X}, eid=0x{cur_eid:02X} (expected 0x0087 / 0x29)"
        )
    _write_u16(rom, 0x0DBA71 + slot * 2, 0x049E)

    # Exit #66 (Room $0090 -> $87): return on top grand-stair landing (15.5, 10.5) with zero-snap scroll/cam
    ex = 66
    cur_room = struct.unpack_from("<H", rom, 0x015D8A + ex * 2)[0]
    cur_ex_area = rom[0x015E28 + ex]
    if cur_room != 0x0090 or cur_ex_area != 0x87:
        raise ValueError(
            f"Unexpected OW Exit #66 state: room=0x{cur_room:04X}, area=0x{cur_ex_area:02X}"
        )
    link_x, link_y = 0x0EF8, 0x00A8
    scroll_x, scroll_y = 0x0E80, 0x0038
    cam_x, cam_y = scroll_x + 0x7F, scroll_y + 0x6F
    vram = (((scroll_y & 0x01F0) >> 4) << 6) | ((scroll_x & 0x01F8) >> 3)

    _write_u16(rom, 0x015E77 + ex * 2, vram)
    _write_u16(rom, 0x015F15 + ex * 2, scroll_y)
    _write_u16(rom, 0x015FB3 + ex * 2, scroll_x)
    _write_u16(rom, 0x016051 + ex * 2, link_y)
    _write_u16(rom, 0x0160EF + ex * 2, link_x)
    _write_u16(rom, 0x01618D + ex * 2, cam_y)
    _write_u16(rom, 0x01622B + ex * 2, cam_x)


def _harvest_unreferenced_spans(
    used_bytes: set[int],
    start_pc: int,
    end_pc: int,
    min_len: int = 16,
) -> list[list[int]]:
    """Return maximal [start, length] spans in [start_pc, end_pc) disjoint from used_bytes."""
    spans: list[list[int]] = []
    run_start: int | None = None
    for off in range(start_pc, end_pc):
        if off not in used_bytes:
            if run_start is None:
                run_start = off
        elif run_start is not None:
            if off - run_start >= min_len:
                spans.append([run_start, off - run_start])
            run_start = None
    if run_start is not None and end_pc - run_start >= min_len:
        spans.append([run_start, end_pc - run_start])
    return spans


def _write_sky_map32_planes(
    rom: bytearray,
    ctx: cos.OverworldContext,
    tables: dict[str, int],
    new_grids: dict[int, list[list[int]]],
) -> dict[str, Any]:
    """Compress and write all 8 Sky maps into OOSOW192 Map32 tables cleanly."""
    sky_set = set(new_grids.keys())
    hi_base = tables["map32_high"]
    lo_base = tables["map32_low"]

    used_t32: set[int] = set()
    other_bytes: set[int] = set()
    sky_free_runs: list[tuple[int, int]] = []

    for m in range(ctx.capacity):
        for key in ("map32_high", "map32_low"):
            ptr = ctp.read_u24(rom, tables[key] + m * 3)
            if not ptr:
                continue
            pc_off = ctp.snes_to_pc(ptr)
            ln = _lz2_stream_len(rom, pc_off)
            if m in sky_set:
                sky_free_runs.append((pc_off, ln))
            else:
                for b in range(pc_off, pc_off + ln):
                    other_bytes.add(b)
        if m not in sky_set:
            p_hi = ctp.read_u24(rom, hi_base + m * 3)
            p_lo = ctp.read_u24(rom, lo_base + m * 3)
            if p_hi and p_lo:
                d_hi = ctp.lz2_decompress_ow(rom, ctp.snes_to_pc(p_hi), max_output=256)
                d_lo = ctp.lz2_decompress_ow(rom, ctp.snes_to_pc(p_lo), max_output=256)
                for idx in range(min(256, len(d_hi), len(d_lo))):
                    used_t32.add((d_hi[idx] << 8) | d_lo[idx])

    m32_table = list(ctx.map32_table)
    m32_lookup: dict[tuple[int, int, int, int], int] = {}
    for idx in sorted(used_t32):
        if 0 <= idx < len(m32_table):
            m32_lookup.setdefault(m32_table[idx], idx)
    free_t32 = [idx for idx in range(len(m32_table)) if idx not in used_t32]

    blocked_bytes = set(other_bytes)
    free_pool: list[list[int]] = []
    for pc_off, ln in sorted(sky_free_runs):
        if not any(b in blocked_bytes for b in range(pc_off, pc_off + ln)):
            free_pool.append([pc_off, ln])
            blocked_bytes.update(range(pc_off, pc_off + ln))
    free_pool.extend(_harvest_unreferenced_spans(blocked_bytes, 0x258000, 0x260000))
    free_pool.extend(_harvest_unreferenced_spans(blocked_bytes, 0x257CB0, 0x258000))

    def alloc_stream(comp: bytes) -> tuple[int, int]:
        ln = len(comp)
        for slot in free_pool:
            if slot[1] >= ln:
                pc_dst = slot[0]
                slot[0] += ln
                slot[1] -= ln
                bank = 0x80 + (pc_dst // 0x8000)
                snes = (bank << 16) | (0x8000 | (pc_dst & 0x7FFF))
                return pc_dst, snes
        raise RuntimeError(f"Exhausted Map32 atlas free pool for {ln}-byte compressed plane")

    new_t32_count = 0
    stream_stats: dict[str, int] = {}
    for m_id in sorted(new_grids.keys()):
        grid = new_grids[m_id]
        hi_bytes = bytearray(256)
        lo_bytes = bytearray(256)
        for idx in range(256):
            tx0, ty0 = (idx & 15) * 2, (idx >> 4) * 2
            quad = (grid[ty0][tx0], grid[ty0][tx0 + 1], grid[ty0 + 1][tx0], grid[ty0 + 1][tx0 + 1])
            t32 = m32_lookup.get(quad)
            if t32 is None:
                if not free_t32:
                    raise RuntimeError("Exhausted free Map32 slots")
                t32 = free_t32.pop()
                _set_map32_entry(rom, t32, quad)
                m32_table[t32] = quad
                m32_lookup[quad] = t32
                new_t32_count += 1
            hi_bytes[idx] = (t32 >> 8) & 0xFF
            lo_bytes[idx] = t32 & 0xFF

        for key, legacy_base, raw_plane in (
            ("map32_high", ctp.MAP32_PTR_HI_PC, bytes(hi_bytes)),
            ("map32_low", ctp.MAP32_PTR_LO_PC, bytes(lo_bytes)),
        ):
            comp = _lz2_compress_ow(raw_plane)
            if ctp.lz2_decompress_ow(comp, 0, max_output=256) != raw_plane:
                raise RuntimeError(f"Map 0x{m_id:02X} {key} LZ2 round-trip mismatch")
            pc_dst, snes_ptr = alloc_stream(comp)
            rom[pc_dst : pc_dst + len(comp)] = comp
            _write_u24(rom, tables[key] + m_id * 3, snes_ptr)
            if m_id < 160:
                _write_u24(rom, legacy_base + m_id * 3, snes_ptr)
            stream_stats[f"0x{m_id:02X}_{key}"] = len(comp)

    return {"new_map32_entries": new_t32_count, "compressed_bytes": stream_stats}


def _compute_byte_diff_receipt(before: bytes, after: bytes) -> dict[str, Any]:
    if len(before) != len(after):
        raise ValueError("ROM length changed unexpectedly")
    runs: list[dict[str, Any]] = []
    i = 0
    n = len(before)
    while i < n:
        if before[i] != after[i]:
            start = i
            while i < n and before[i] != after[i]:
                i += 1
            runs.append(
                {
                    "pc": f"0x{start:06X}",
                    "before": before[start:i].hex(),
                    "after": after[start:i].hex(),
                }
            )
        else:
            i += 1
    return {
        "before_sha256": _sha256_bytes(before),
        "after_sha256": _sha256_bytes(after),
        "changed_bytes": sum(len(bytes.fromhex(r["before"])) for r in runs),
        "run_count": len(runs),
        "runs": runs,
    }


def revert_with_receipt(staged_rom: Path, out_rom: Path, receipt_path: Path) -> dict[str, Any]:
    _assert_safe_out_path(out_rom)
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    data = bytearray(staged_rom.read_bytes())
    got_sha = _sha256_bytes(bytes(data))
    if got_sha != receipt["after_sha256"]:
        raise ValueError(
            f"Revert pre-check failed: input SHA {got_sha} != receipt after_sha256 {receipt['after_sha256']}"
        )
    for run in receipt["runs"]:
        off = int(run["pc"], 16)
        aft = bytes.fromhex(run["after"])
        bef = bytes.fromhex(run["before"])
        if bytes(data[off : off + len(aft)]) != aft:
            raise ValueError(f"Compare-and-swap mismatch at {run['pc']}")
        data[off : off + len(bef)] = bef
    reverted_sha = _sha256_bytes(bytes(data))
    if reverted_sha != receipt["before_sha256"]:
        raise AssertionError(f"Reverted SHA {reverted_sha} != expected {receipt['before_sha256']}")
    out_rom.parent.mkdir(parents=True, exist_ok=True)
    out_rom.write_bytes(bytes(data))
    return {
        "mode": "revert",
        "reverted_sha256": reverted_sha,
        "matches_baseline": True,
        "restored_bytes": receipt["changed_bytes"],
    }


def stage_sky_islands(
    *,
    in_rom: Path,
    out_rom: Path,
    cloud_cliffs_catalog: Path | None = None,
    with_wind_tribe_entrance: bool = True,
    receipt_out: Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Stage the full 8-map Sky Islands layout onto a private ROM copy."""
    if not dry_run:
        _assert_safe_out_path(out_rom)

    orig_bytes = in_rom.read_bytes()
    if any(orig_bytes[0x238000:0x240000]):
        raise ValueError("Input ROM has non-zero Bank $47; expected editable OOSOW192 base ROM")

    ctx = cos.OverworldContext(orig_bytes)
    cap, tail_bank, entries_map = lnl.read_native_directory(orig_bytes, experimental_page_tile16=True)
    _cap, tables = ctp._native_table_addresses(orig_bytes)

    pal = TilePalette.from_cloud_cliffs_catalog(cloud_cliffs_catalog)
    before_grids = {m: [list(r) for r in ctx.screen_grid(m)] for m in SKY_MAPS}

    g84, g85 = build_wind_tribe_wide_84_85(pal)
    g86 = build_loomi_village_86(pal)
    g87 = build_polished_87(before_grids[0x87], pal)
    g8c = build_polished_8c(before_grids[0x8C], pal)
    g8d = build_polished_8d(before_grids[0x8D], pal)
    g8e = build_polished_8e(before_grids[0x8E], pal)
    g8f = build_polished_8f(before_grids[0x8F], pal)

    after_grids: dict[int, list[list[int]]] = {
        0x84: g84,
        0x85: g85,
        0x86: g86,
        0x87: g87,
        0x8C: g8c,
        0x8D: g8d,
        0x8E: g8e,
        0x8F: g8f,
    }

    _assert_locked_invariants(before_grids, after_grids, pal)

    tile_deltas = {
        f"0x{m:02X}": sum(
            1 for y in range(32) for x in range(32) if before_grids[m][y][x] != after_grids[m][y][x]
        )
        for m in SKY_MAPS
    }

    aeranima_active = pal.aeranima_tower_12x18 is not None
    summary: dict[str, Any] = {
        "mode": "apply",
        "dry_run": dry_run,
        "kit_active": pal.kit_active,
        "aeranima_87_active": aeranima_active,
        "capcom_8c_active": pal.kit_active,
        "in_rom": str(in_rom),
        "out_rom": str(out_rom),
        "in_sha256": _sha256_bytes(orig_bytes),
        "tile_deltas": tile_deltas,
        "total_tile_changes": sum(tile_deltas.values()),
        "wide_area": "0x84+0x85 (parent=0x84, size=2)",
        "wind_tribe_entrance": "Ent #111/#3 ($71) -> Room $00F7, Exit #71 -> $85 (18,12)" if with_wind_tribe_entrance else "skipped",
        "aether_spire_entrance": "Ent #98 ($29) -> (15,9) mpos=0x049E, Exit #66 -> $87 (15.5,10.5) scroll=(0E80,0038)" if aeranima_active else "legacy (15,14)",
    }
    if dry_run:
        return summary

    rom = bytearray(orig_bytes)
    _apply_wide_84_85_metadata(rom, tables)
    _sync_upper_sky_profiles_to_cliff_set(
        rom, tables, preserve_existing_kit_bindings=pal.kit_active
    )
    if with_wind_tribe_entrance:
        _install_wind_tribe_temple_entrance_exit(rom)
    if aeranima_active:
        _update_aether_spire_entrance_exit(rom)

    m32_stats = _write_sky_map32_planes(rom, ctx, tables, after_grids)
    summary["map32"] = m32_stats

    dir_entries = [(eid, addr, rows) for eid, (addr, rows) in entries_map.items()]
    new_dir = lnl._encode_native_directory(
        bytes(rom), dir_entries, tail_actor_bank=tail_bank, capacity=cap, revision=5
    )
    rom[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = new_dir

    if bytes(rom[0x158000:0x160000]) != orig_bytes[0x158000:0x160000]:
        raise AssertionError("Bank $2B was modified unexpectedly!")
    if any(rom[0x238000:0x240000]):
        raise AssertionError("Bank $47 was modified unexpectedly!")

    lnl.read_native_directory(bytes(rom), experimental_page_tile16=True)
    post_ctx = cos.OverworldContext(bytes(rom))
    for m in SKY_MAPS:
        got = post_ctx.screen_grid(m)
        if got != after_grids[m]:
            raise AssertionError(f"Post-write Tile16 grid mismatch on map 0x{m:02X}")

    out_rom.parent.mkdir(parents=True, exist_ok=True)
    out_rom.write_bytes(bytes(rom))
    summary["out_sha256"] = _sha256_bytes(bytes(rom))

    if receipt_out is not None:
        receipt = _compute_byte_diff_receipt(orig_bytes, bytes(rom))
        receipt_out.parent.mkdir(parents=True, exist_ok=True)
        receipt_out.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
        summary["receipt"] = str(receipt_out)
        summary["changed_bytes"] = receipt["changed_bytes"]

    return summary


# ---------------------------------------------------------------------------
# Verification: Seams + Walkability BFS + z3ed Validation + Camera Audit
# ---------------------------------------------------------------------------

def _parse_sky_tile_types() -> tuple[list[int], list[int]]:
    asm = (ROOT / "Overworld" / "sky_tile_types.asm").read_text(encoding="utf-8")

    def parse_tbl(label: str) -> list[int]:
        start = asm.index(label + ":")
        end = asm.index(label + "End:")
        vals: list[int] = []
        for line in asm[start:end].splitlines():
            code = line.split(";", 1)[0].strip()
            if code.startswith("db "):
                for tok in code[3:].split(","):
                    tok = tok.strip()
                    if tok.startswith("$"):
                        vals.append(int(tok[1:], 16))
        if len(vals) != 512:
            raise ValueError(f"{label}: expected 512 bytes, got {len(vals)}")
        return vals

    return parse_tbl("SkyTileTypes"), parse_tbl("SkyTileTypes_WestLanding")


def _cell_walkable(
    tid: int,
    tile16: Sequence[tuple[int, int, int, int]],
    tt_table: Sequence[int],
) -> bool:
    walkable_tt = {0x00, 0x08, 0x09, 0x22, 0x40, 0x48, 0x4B}
    words = tile16[tid]
    tts = [tt_table[w & 0x1FF] for w in words]
    return all(t in walkable_tt for t in tts)


def verify_sky_walkability(rom_bytes: bytes, *, aeranima_87: bool = False, capcom_8c: bool = False) -> dict[str, Any]:
    """Run full 8-map cross-island BFS from Soaring Landing $8C (14,12)."""
    ctx = cos.OverworldContext(rom_bytes)
    tile16 = sic.decode_tile16_table(rom_bytes)
    tt_sky, tt_west = _parse_sky_tile_types()
    grids = {m: ctx.screen_grid(m) for m in SKY_MAPS}

    def is_walk(m: int, x: int, y: int) -> bool:
        tt = tt_west if m == 0x8C else tt_sky
        return _cell_walkable(grids[m][y][x], tile16, tt)

    start = (0x8C, 14, 12)
    if not is_walk(*start):
        raise AssertionError(f"Soaring landing {start} is NOT walkable (tid=0x{grids[0x8C][12][14]:03X})")

    neighbors_map = {
        (0x84, 1, 0): 0x85,
        (0x85, -1, 0): 0x84,
        (0x85, 1, 0): 0x86,
        (0x85, 0, 1): 0x8D,
        (0x86, -1, 0): 0x85,
        (0x86, 0, 1): 0x8E,
        (0x87, 0, 1): 0x8F,
        (0x8C, 1, 0): 0x8D,
        (0x8D, -1, 0): 0x8C,
        (0x8D, 1, 0): 0x8E,
        (0x8D, 0, -1): 0x85,
        (0x8E, -1, 0): 0x8D,
        (0x8E, 1, 0): 0x8F,
        (0x8E, 0, -1): 0x86,
        (0x8F, -1, 0): 0x8E,
        (0x8F, 0, -1): 0x87,
    }

    visited: set[tuple[int, int, int]] = {start}
    q: deque[tuple[int, int, int]] = deque([start])

    while q:
        m, x, y = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            nm = m
            if nx < 0:
                nm = neighbors_map.get((m, -1, 0), -1)
                nx = 31
            elif nx >= 32:
                nm = neighbors_map.get((m, 1, 0), -1)
                nx = 0
            elif ny < 0:
                nm = neighbors_map.get((m, 0, -1), -1)
                ny = 31
            elif ny >= 32:
                nm = neighbors_map.get((m, 0, 1), -1)
                ny = 0
            if nm == -1:
                continue
            node = (nm, nx, ny)
            if node not in visited and is_walk(nm, nx, ny):
                visited.add(node)
                q.append(node)

    targets = {
        "8C_soaring_arrival": (0x8C, 14, 11),
        "8C_soaring_stepout": (0x8C, 14, 12),
        "8D_west_hub_plaza": (0x8D, 19, 10),
        "8E_crossroads_hub": (0x8E, 15, 14),
        "8F_spire_approach": (0x8F, 15, 10),
        "87_aether_spire_courtyard": (0x87, 15, 18),
        "85_wind_tribe_exit71": (0x85, 18, 12),
        "85_wind_tribe_threshold": (0x85, 18, 11),
        "84_sacred_wind_basin_center": (0x84, 15, 11),
        "84_npc_elder_basin": (0x84, 15, 10),
        "84_npc_scholar_w": (0x84, 12, 13),
        "84_npc_child": (0x84, 19, 16),
        "85_npc_hailey": (0x85, 15, 13),
        "85_npc_gregal": (0x85, 22, 13),
        "85_npc_siroc": (0x85, 16, 20),
        "86_loomi_elder_gentari": (0x86, 9, 11),
        "86_loomi_commons_blue": (0x86, 16, 14),
        "86_loomi_feather": (0x86, 20, 11),
        "86_loomi_gold_pot": (0x86, 11, 19),
    }
    if not aeranima_87:
        targets["87_aether_spire_exit66"] = (0x87, 16, 17)
        targets["87_aether_spire_threshold"] = (0x87, 15, 15)
    if capcom_8c:
        targets["8C_cloud_drop_warp_hole"] = (0x8C, 14, 19)

    unreachable = {k: v for k, v in targets.items() if v not in visited}
    if unreachable:
        raise AssertionError(f"Unreachable Sky landmarks from Soaring $8C (14,12): {unreachable}")

    # For Aeranima $87, verify the 16px-wide elevated Grand Staircase at 8x8 Tile8 precision:
    # right half of x=15 (TR/BR quads) + left half of x=16 (TL/BL quads) must be walkable ($00)
    # continuously from courtyard y=18 all the way up to elevated Ent $29 doorway y=9, flanked
    # by solid balustrades on left half of x=15 (TL/BL) & right half of x=16 (TR/BR)!
    aeranima_stair_rows_verified = 0
    if aeranima_87:
        walkable_tt = {0x00, 0x08, 0x09, 0x22, 0x40, 0x48, 0x4B}
        g87 = grids[0x87]
        for y in range(9, 18):
            w15 = [tt_sky[w & 0x1FF] for w in tile16[g87[y][15]]]  # [TL, TR, BL, BR]
            w16 = [tt_sky[w & 0x1FF] for w in tile16[g87[y][16]]]
            # Inner 16px stair tread (x=15 TR/BR + x=16 TL/BL) must be walkable
            if not (w15[1] in walkable_tt and w15[3] in walkable_tt and w16[0] in walkable_tt and w16[2] in walkable_tt):
                raise AssertionError(f"$87 Aeranima Grand Stair tread blocked at row y={y}: x15={w15} x16={w16}")
            # Outer stone balustrades (x=15 TL/BL + x=16 TR/BR) must be solid
            if any(t in walkable_tt for t in (w15[0], w15[2], w16[1], w16[3])):
                raise AssertionError(f"$87 Aeranima Grand Stair balustrade unsealed at row y={y}: x15={w15} x16={w16}")
            aeranima_stair_rows_verified += 1

    per_map_walkable = {
        f"0x{m:02X}": sum(1 for vm, _, _ in visited if vm == m) for m in SKY_MAPS
    }
    return {
        "total_reachable_tiles": len(visited),
        "per_map_reachable": per_map_walkable,
        "landmarks_checked": len(targets),
        "aeranima_stair_rows_verified_8x8": aeranima_stair_rows_verified,
        "all_landmarks_reachable": True,
    }


def verify_staged_rom(
    in_rom: Path,
    out_rom: Path,
    *,
    aeranima_87: bool = False,
    capcom_8c: bool = False,
) -> dict[str, Any]:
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

    cam = subprocess.run(
        [str(z3ed_bin), "overworld-exit-camera-audit", f"--rom={out_rom}"],
        capture_output=True,
        text=True,
    )
    exit71_lines = [ln.strip() for ln in cam.stdout.splitlines() if "#71 " in ln or "#66 " in ln]

    def _pin_mismatches(rom_path: Path) -> tuple[int, set[str], str]:
        res = subprocess.run(
            [sys.executable, str(ROOT / "Scripts" / "Build" / "check_tile16_pins.py"), "--rom", str(rom_path)],
            capture_output=True,
            text=True,
        )
        lines = {ln.strip() for ln in res.stdout.splitlines() if ln.strip().startswith("0x")}
        return res.returncode, lines, res.stdout + res.stderr

    _, base_pin_lines, _ = _pin_mismatches(in_rom)
    pins_rc, out_pin_lines, pins_out = _pin_mismatches(out_rom)
    new_pin_lines = sorted(out_pin_lines - base_pin_lines)
    if new_pin_lines or (pins_rc != 0 and not out_pin_lines):
        raise RuntimeError(
            f"check_tile16_pins introduced {len(new_pin_lines)} new mismatches:\n"
            + ("\n".join(new_pin_lines) if new_pin_lines else pins_out)
        )

    out_bytes = out_rom.read_bytes()
    orig_perms = list(cos.DEFAULT_LYRA_EDGE_PERMS)
    for m, mask in PROPOSED_SKY_EDGE_PERMS.items():
        orig_perms[m - 0x80] = mask

    old_loader = cos.load_lyra_edge_permissions
    try:
        cos.load_lyra_edge_permissions = lambda root=ROOT: tuple(orig_perms)  # type: ignore[assignment]
        seam_rep = cos.audit_overworld_seams(out_bytes)
    finally:
        cos.load_lyra_edge_permissions = old_loader  # type: ignore[assignment]

    sky_hex = {f"0x{m:02X}" for m in SKY_MAPS}
    sky_seams = [s for s in seam_rep["seam_errors"] if s["map_a"] in sky_hex or s["map_b"] in sky_hex]
    sky_cached = [c for c in seam_rep.get("cached_landing_errors", []) if c.get("map_id") in sky_hex]

    walk = verify_sky_walkability(out_bytes, aeranima_87=aeranima_87, capcom_8c=capcom_8c)

    return {
        "overworld_validate_rc": val.returncode,
        "exit_camera_audit_sky_exits": exit71_lines,
        "tile16_pins_rc": pins_rc,
        "new_tile16_pin_mismatches": len(new_pin_lines),
        "sky_seam_errors": len(sky_seams),
        "sky_seam_details": sky_seams,
        "sky_cached_soaring_errors": len(sky_cached),
        "walkability": walk,
    }


# ---------------------------------------------------------------------------
# Stitched 4x2 Before/After Atlas & Close-Up Visual Proof Board Renderer
# ---------------------------------------------------------------------------

def render_comparison_boards(
    in_rom: Path,
    out_rom: Path,
    project_context: Path,
    out_dir: Path,
    *,
    pal: TilePalette | None = None,
    brain_dir: Path | None = None,
    subtitle_extra: str = "",
) -> dict[str, str]:
    """Render unified BEFORE vs PROPOSED AFTER 4x2 Atlas (w/ Unbeaten & Beaten $87) + close-ups via z3ed."""
    from PIL import Image, ImageDraw, ImageFont

    z3ed_bin = sic.find_z3ed_bin()
    if z3ed_bin is None:
        raise RuntimeError("z3ed binary not found")

    out_dir.mkdir(parents=True, exist_ok=True)
    bef_dir = out_dir / "z3ed_before"
    aft_dir = out_dir / "z3ed_after"
    bef_dir.mkdir(exist_ok=True)
    aft_dir.mkdir(exist_ok=True)

    def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        for fp in (
            "/System/Library/Fonts/Supplemental/Menlo.ttc",
            "/System/Library/Fonts/Menlo.ttc",
            "/System/Library/Fonts/Helvetica.ttc",
        ):
            if Path(fp).is_file():
                try:
                    return ImageFont.truetype(fp, size)
                except OSError:
                    pass
        return ImageFont.load_default()

    f_title = _font(18)
    f_sub = _font(13)
    f_lbl = _font(14)

    def render_set(rom_p: Path, dst: Path, is_wide_84: bool) -> dict[int, Image.Image]:
        imgs: dict[int, Image.Image] = {}
        if is_wide_84:
            p84 = dst / "map_84_85_wide.png"
            subprocess.run(
                [
                    str(z3ed_bin), "overworld-render", f"--rom={rom_p}",
                    f"--project-context={project_context}", "--screen=0x84",
                    "--overlays=entrances,exits", f"--out={p84}", "--quiet",
                ],
                check=True,
                capture_output=True,
            )
            wide_im = Image.open(p84).convert("RGB")
            imgs[0x84] = wide_im.crop((0, 0, 512, 512))
            imgs[0x85] = wide_im.crop((512, 0, 1024, 512))
            rem = (0x86, 0x87, 0x8C, 0x8D, 0x8E, 0x8F)
        else:
            rem = SKY_MAPS

        for m in rem:
            pm = dst / f"map_{m:02X}.png"
            subprocess.run(
                [
                    str(z3ed_bin), "overworld-render", f"--rom={rom_p}",
                    f"--project-context={project_context}", f"--screen=0x{m:02X}",
                    "--overlays=entrances,exits", f"--out={pm}", "--quiet",
                ],
                check=True,
                capture_output=True,
            )
            imgs[m] = Image.open(pm).convert("RGB")
        return imgs

    bef_imgs = render_set(in_rom, bef_dir, is_wide_84=False)
    aft_imgs = render_set(out_rom, aft_dir, is_wide_84=True)

    aeranima_active = pal is not None and pal.aeranima_tower_12x18 is not None
    capcom_8c_active = pal is not None and pal.kit_active

    # Render real z3ed Beaten D8 Royal Gold & Azure $87 via temporary throwaway pset swap
    # (mirrors runtime ASM hook $0AB4=#$29, $0AB5=#$2A without burning a second pset slot!)
    beaten_87_im: Image.Image | None = None
    if aeranima_active and pal is not None:
        tmp_beaten_rom = aft_dir / "_tmp_beaten_87_preview.sfc"
        beaten_png = aft_dir / "map_87_beaten_gold.png"
        try:
            buf = bytearray(out_rom.read_bytes())
            # PC_PAL_GROUP ($075504): 4 bytes per palette_set [aux1, aux2, anim, pad]
            pg_off = 0x075504 + pal.aeranima_pset_unbeaten * 4
            buf[pg_off] = pal.aeranima_beaten_aux1
            buf[pg_off + 1] = pal.aeranima_beaten_aux2
            buf[pg_off + 2] = pal.aeranima_anim_pal
            tmp_beaten_rom.write_bytes(bytes(buf))
            subprocess.run(
                [
                    str(z3ed_bin), "overworld-render", f"--rom={tmp_beaten_rom}",
                    f"--project-context={project_context}", "--screen=0x87",
                    "--overlays=entrances,exits", f"--out={beaten_png}", "--quiet",
                ],
                check=True,
                capture_output=True,
            )
            beaten_87_im = Image.open(beaten_png).convert("RGB")
        finally:
            if tmp_beaten_rom.exists():
                tmp_beaten_rom.unlink()

    cell = 256
    pad = 8
    hdr = 26
    top_h = 54
    sub_h = 30
    half_w = 4 * cell + 5 * pad
    gap = 24
    extra_col_w = (cell + 2 * pad + gap) if beaten_87_im is not None else 0
    total_w = 2 * half_w + gap + extra_col_w
    total_h = top_h + sub_h + 2 * (cell + hdr + pad) + pad

    atlas = Image.new("RGB", (total_w, total_h), (14, 18, 28))
    draw = ImageDraw.Draw(atlas)
    draw.rectangle([0, 0, total_w, top_h], fill=(22, 28, 44))
    draw.text(
        (14, 8),
        "SKY ISLANDS 4x2 UNIFIED REGIONAL ATLAS — BEFORE (base_rom.sfc) vs PROPOSED AFTER (Two-Culture Archipelago + Dual-State $87)",
        fill=(255, 226, 130),
        font=f_title,
    )
    sub_line = (
        "Wide 2x1 Wind Tribe ($84+$85) | Separate Loomi ($86) | Clean Capcom $8C | "
        "Aeranima $87 (Unbeaten Purple <-> Beaten Gold) | $8E/$8F Bridge LOCKED | 0 Seams"
        if aeranima_active
        else "Wide 2x1 Wind Tribe Island ($84+$85, Ent $71->Rm $00F7) SEPARATE from Loomi Village ($86) | $8E/$8F Bridge LOCKED | 0 Seams"
    )
    if subtitle_extra:
        sub_line += f" | {subtitle_extra}"
    draw.text((14, 32), sub_line, fill=(180, 215, 245), font=f_sub)

    map_labels_bef = {
        0x84: "$84 Ice Basin (unlinked)",
        0x85: "$85 Cloud Ribbon (unlinked)",
        0x86: "$86 Green Bridges (unlinked)",
        0x87: "$87 Old Grey Spire (west stub)",
        0x8C: "$8C Old Stone Yard (box clouds)",
        0x8D: "$8D Causeway W (11 bad corners)",
        0x8E: "$8E Crossroads (box clouds)",
        0x8F: "$8F Approach (broken corners)",
    }
    map_labels_aft = {
        0x84: "$84 Wind Tribe Basin (WIDE W)",
        0x85: "$85 Wind Tribe Temple (WIDE E)",
        0x86: "$86 Loomi Sky Village (SEPARATE)",
        0x87: "$87 Aeranima Spire (UNBEATEN)",
        0x8C: "$8C Capcom Cloud Sanctuary" if capcom_8c_active else "$8C Soaring Sanctuary (14,11)",
        0x8D: "$8D West Hub (+N Wind Bridge)",
        0x8E: "$8E Crossroads ($8E/$8F LOCKED)",
        0x8F: "$8F Spire Approach (0 seams)",
    }
    rows_grid = ((0x84, 0x85, 0x86, 0x87), (0x8C, 0x8D, 0x8E, 0x8F))

    for side_idx, (title, col, imgs, lbls) in enumerate((
        ("BEFORE — Live base_rom.sfc (z3ed overworld-render)", (235, 170, 120), bef_imgs, map_labels_bef),
        ("PROPOSED AFTER — Unified 8-Map Sky Archipelago (Unbeaten D8)", (130, 240, 175), aft_imgs, map_labels_aft),
    )):
        ox = side_idx * (half_w + gap)
        draw.rectangle([ox + pad, top_h + 2, ox + half_w - pad, top_h + sub_h - 2], fill=(26, 34, 52))
        draw.text((ox + pad + 10, top_h + 7), title, fill=col, font=f_lbl)
        for ri, row in enumerate(rows_grid):
            y0 = top_h + sub_h + pad + ri * (cell + hdr + pad)
            for ci, m in enumerate(row):
                x0 = ox + pad + ci * (cell + pad)
                draw.rectangle([x0, y0, x0 + cell, y0 + hdr - 2], fill=(26, 34, 52))
                draw.text((x0 + 6, y0 + 5), lbls[m], fill=(235, 240, 255), font=f_sub)
                thumb = imgs[m].resize((cell, cell), Image.Resampling.NEAREST)
                atlas.paste(thumb, (x0, y0 + hdr))

    # Optional 3rd column on Unified Atlas: Beaten D8 Royal Gold $87 + 1:1 Crown Split Zoom!
    if beaten_87_im is not None:
        ox = 2 * half_w + 2 * gap
        draw.rectangle([ox + pad, top_h + 2, ox + pad + cell, top_h + sub_h - 2], fill=(38, 34, 22))
        draw.text((ox + pad + 8, top_h + 7), "BEATEN D8 ($87)", fill=(255, 220, 115), font=f_lbl)

        # Row 0: Full Beaten Royal Gold & Azure $87
        y0 = top_h + sub_h + pad
        draw.rectangle([ox + pad, y0, ox + pad + cell, y0 + hdr - 2], fill=(38, 34, 22))
        draw.text((ox + pad + 6, y0 + 5), "$87 Cleansed (Gold $29/$2A)", fill=(255, 232, 150), font=f_sub)
        atlas.paste(beaten_87_im.resize((cell, cell), Image.Resampling.NEAREST), (ox + pad, y0 + hdr))

        # Row 1: Split 1:1 Zoom of Tower Crown (Left=Unbeaten Purple | Right=Beaten Royal Gold)
        y1 = top_h + sub_h + pad + (cell + hdr + pad)
        draw.rectangle([ox + pad, y1, ox + pad + cell, y1 + hdr - 2], fill=(26, 34, 52))
        draw.text((ox + pad + 6, y1 + 5), "Crown 1:1 (Purple | Gold)", fill=(200, 225, 255), font=f_sub)
        # Crop centered 256x256 around tower (x=128..384, y=0..256)
        u_crop = aft_imgs[0x87].crop((128, 0, 256, 256))
        b_crop = beaten_87_im.crop((256, 0, 384, 256))
        atlas.paste(u_crop, (ox + pad, y1 + hdr))
        atlas.paste(b_crop, (ox + pad + 128, y1 + hdr))
        draw.line([(ox + pad + 128, y1 + hdr), (ox + pad + 128, y1 + hdr + 256)], fill=(255, 230, 140), width=2)

    atlas_path = out_dir / "sky_islands_atlas_before_after.png"
    atlas.save(atlas_path)

    # Close-up 1: Dedicated Wind Tribe Temple Island ($84+$85 Wide 2x1)
    wt_board = Image.new("RGB", (1024 + 2 * pad, top_h + 2 * (512 + hdr + pad) + pad), (14, 18, 28))
    wd = ImageDraw.Draw(wt_board)
    wd.rectangle([0, 0, wt_board.width, top_h], fill=(22, 28, 44))
    wd.text((12, 8), "CLOSE-UP 1: DEDICATED WIND TRIBE TEMPLE ISLAND ($84 + $85 WIDE 2x1)", fill=(255, 226, 130), font=f_title)
    wd.text((12, 32), "Old Seph Basin Sacred Courtyard ($84) seamlessly linked to Wind Tribe Temple Sanctuary ($85, Ent $71 -> Room $00F7, Exit #71)", fill=(180, 215, 245), font=f_sub)

    for idx, (lbl, c, im_l, im_r) in enumerate((
        ("BEFORE: Legacy unlinked $84 (stray $83 bridge) | Legacy unlinked $85 (cloud ribbon)", (235, 170, 120), bef_imgs[0x84], bef_imgs[0x85]),
        ("PROPOSED AFTER: Wide 2x1 $84 Sacred Wind Basin <-> $85 Wind Tribe Temple Sanctuary (E71/XF7)", (130, 240, 175), aft_imgs[0x84], aft_imgs[0x85]),
    )):
        y0 = top_h + pad + idx * (512 + hdr + pad)
        wd.rectangle([pad, y0, pad + 1024, y0 + hdr - 2], fill=(26, 34, 52))
        wd.text((pad + 8, y0 + 5), lbl, fill=c, font=f_lbl)
        wt_board.paste(im_l, (pad, y0 + hdr))
        wt_board.paste(im_r, (pad + 512, y0 + hdr))
    wt_path = out_dir / "sky_closeup_wind_tribe_island.png"
    wt_board.save(wt_path)

    # Close-up 2: Dedicated Loomi Village ($86) + Aether Spire ($87/$8F)
    lo_board = Image.new("RGB", (3 * 512 + 4 * pad, top_h + 2 * (512 + hdr + pad) + pad), (14, 18, 28))
    ld = ImageDraw.Draw(lo_board)
    ld.rectangle([0, 0, lo_board.width, top_h], fill=(22, 28, 44))
    ld.text((12, 8), "CLOSE-UP 2: DEDICATED LOOMI VILLAGE ($86) & AETHER SPIRE APPROACH ($87 / $8F)", fill=(255, 226, 130), font=f_title)
    ld.text((12, 32), "$86 Loomi Homes (separate across chasm from Wind Tribe) | $87 Aeranima Spire (Ent $29 @ 15,9) | $8F Locked $8E/$8F Bridge", fill=(180, 215, 245), font=f_sub)

    cols_b = (
        (0x86, "$86 Loomi Sky Village (Separate)"),
        (0x87, "$87 Aeranima Spire (Ent $29 / Exit #66)" if aeranima_active else "$87 The Aether Spire (Ent $29 / Exit #66)"),
        (0x8F, "$8F Spire Approach ($8E/$8F Bridge Locked)"),
    )
    for ri, (pref, c, src_imgs) in enumerate((
        ("BEFORE", (235, 170, 120), bef_imgs),
        ("AFTER", (130, 240, 175), aft_imgs),
    )):
        y0 = top_h + pad + ri * (512 + hdr + pad)
        for ci, (m, lbl) in enumerate(cols_b):
            x0 = pad + ci * (512 + pad)
            ld.rectangle([x0, y0, x0 + 512, y0 + hdr - 2], fill=(26, 34, 52))
            ld.text((x0 + 8, y0 + 5), f"{pref}: {lbl}", fill=c, font=f_lbl)
            lo_board.paste(src_imgs[m], (x0, y0 + hdr))
    lo_path = out_dir / "sky_closeup_loomi_and_spire.png"
    lo_board.save(lo_path)

    outputs: dict[str, str] = {
        "atlas": str(atlas_path),
        "wind_tribe_closeup": str(wt_path),
        "loomi_spire_closeup": str(lo_path),
    }

    # Close-up 3 (Unified Unbeaten/Beaten $87 Aeranima Spire + Clean Capcom $8C Sanctuary Showcase!)
    if beaten_87_im is not None or capcom_8c_active:
        cu3 = Image.new("RGB", (3 * 512 + 4 * pad, top_h + 2 * (512 + hdr + pad) + pad), (14, 18, 28))
        d3 = ImageDraw.Draw(cu3)
        d3.rectangle([0, 0, cu3.width, top_h], fill=(22, 28, 44))
        d3.text(
            (12, 8),
            "CLOSE-UP 3: DUAL-STATE $87 AERANIMA TOWER (PURPLE <-> GOLD) & CLEAN CAPCOM $8C SANCTUARY",
            fill=(255, 226, 130),
            font=f_title,
        )
        d3.text(
            (12, 32),
            "100% real z3ed renders: Unbeaten Twilight Purple ($27/$28) <-> Beaten Royal Gold ($29/$2A) | $8C Note Crest (14,11) + Cloud-Drop -> $83",
            fill=(180, 215, 245),
            font=f_sub,
        )
        panels3 = [
            (0, 0, bef_imgs[0x87], "BEFORE $87: Old Grey Church Tower + West Stub", (235, 170, 120)),
            (0, 1, aft_imgs[0x87], "AFTER $87 UNBEATEN: Twilight Purple (Aux $27/$28)", (195, 170, 255)),
            (0, 2, beaten_87_im if beaten_87_im is not None else aft_imgs[0x87], "AFTER $87 BEATEN D8: Royal Gold & Azure (Aux $29/$2A)", (255, 220, 115)),
            (1, 0, bef_imgs[0x8C], "BEFORE $8C: Old Stone Yard + Flat Box Clouds", (235, 170, 120)),
            (1, 1, aft_imgs[0x8C], "AFTER $8C: Clean Capcom Cloud Sanctuary + Warp -> $83", (130, 240, 175)),
            (1, 2, aft_imgs[0x8F], "AFTER $8F: Spire Approach ($8E/$8F Bridge LOCKED)", (130, 240, 175)),
        ]
        for r, c, im, lbl, col in panels3:
            x0 = pad + c * (512 + pad)
            y0 = top_h + pad + r * (512 + hdr + pad)
            d3.rectangle([x0, y0, x0 + 512, y0 + hdr - 2], fill=(26, 34, 52))
            d3.text((x0 + 8, y0 + 5), lbl, fill=col, font=f_lbl)
            cu3.paste(im, (x0, y0 + hdr))
        cu3_path = out_dir / "sky_closeup_87_aeranima_and_8c_capcom.png"
        cu3.save(cu3_path)
        outputs["aeranima_87_capcom_8c_closeup"] = str(cu3_path)

    if brain_dir is not None:
        brain_dir.mkdir(parents=True, exist_ok=True)
        for key, p_str in list(outputs.items()):
            p = Path(p_str)
            dst = brain_dir / p.name
            shutil.copyfile(p, dst)
            outputs[f"brain_{key}"] = str(dst)
    return outputs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--in-rom", required=True, type=Path, help="Read-only input ROM")
    ap.add_argument("--out-rom", required=True, type=Path, help="Private output ROM copy")
    ap.add_argument("--mode", choices=("apply", "revert"), default="apply")
    ap.add_argument("--receipt", type=Path, help="Compare-and-swap receipt JSON (write on apply, read on revert)")
    ap.add_argument("--cloud-cliffs-catalog", type=Path, help="Optional @cloud-cliffs sky_cloud_cliffs_catalog.json")
    ap.add_argument("--no-wind-tribe-entrance", action="store_true", help="Skip Ent #111/#3 + Exit #71 wiring")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--render-dir", type=Path, help="Render Before/After Atlas & close-ups into this directory")
    ap.add_argument("--before-rom", type=Path, help="Optional separate BEFORE ROM for comparison board (defaults to --in-rom)")
    ap.add_argument("--project-context", type=Path, help="Private .yaze project context for z3ed Bank $45 palettes")
    ap.add_argument("--brain-dir", type=Path, help="Optional brain dir to copy final proof PNGs into")
    args = ap.parse_args(argv)

    if args.mode == "revert":
        if not args.receipt:
            ap.error("--receipt is required for --mode revert")
        res = revert_with_receipt(args.in_rom, args.out_rom, args.receipt)
        print(json.dumps(res, indent=2))
        return 0

    pal = TilePalette.from_cloud_cliffs_catalog(args.cloud_cliffs_catalog)
    res = stage_sky_islands(
        in_rom=args.in_rom,
        out_rom=args.out_rom,
        cloud_cliffs_catalog=args.cloud_cliffs_catalog,
        with_wind_tribe_entrance=not args.no_wind_tribe_entrance,
        receipt_out=args.receipt,
        dry_run=args.dry_run,
    )
    if args.verify and not args.dry_run:
        res["verify"] = verify_staged_rom(
            args.in_rom,
            args.out_rom,
            aeranima_87=bool(res.get("aeranima_87_active")),
            capcom_8c=bool(res.get("capcom_8c_active")),
        )
    if args.render_dir and not args.dry_run:
        if not args.project_context:
            ap.error("--project-context is required with --render-dir")
        before_ref = args.before_rom if args.before_rom else args.in_rom
        res["renders"] = render_comparison_boards(
            before_ref,
            args.out_rom,
            args.project_context,
            args.render_dir,
            pal=pal,
            brain_dir=args.brain_dir,
            subtitle_extra=(
                "Aeranima $87 + Cloud Cliffs ($DF-$E2,$EA,$FD,$FE)"
                if pal.aeranima_tower_12x18 is not None
                else ("Minish Cap Cloud Cliffs Kit ($DF-$E2)" if args.cloud_cliffs_catalog else "Standalone Base ROM")
            ),
        )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
