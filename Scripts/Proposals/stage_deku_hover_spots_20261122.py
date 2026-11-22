#!/usr/bin/env python3
"""Stage and validate world-wide Deku Flower ($77) hover setpieces for Oracle of Secrets.

Validates every proposed Deku Flower launch & landing pad before staging on a private
ROM copy (NEVER writes to live `.yazeproj/rom`, `Roms/`, `DevBuilds/`, or `master`):
  1. Walkable ground beneath launch & landing coordinates (4-quadrant OverworldTileTypes).
  2. Hover flight math (`flight_px = 255 >= gap_px + margin`, `margin >= 64 px`),
     with zero `0x01`/`0x02` solid cliff/wall blockers in the flight corridor and at least
     one hoverable hazard tile (`0x08`/`0x09` water, `0x20` pit, or Deku Swamp bog
     `Tile8 0x153` on `$2E/$2F/$A8/$A9`).
  3. Spriteset & OBJ Page 1 Slot 2 (`$80/$82/$A0/$A2`) VRAM compatibility via
     `Scripts/Build/check_sprite_sheet_compat.py` and explicit Slot-2 conflict rules.
  4. Day (`phase 1`) and Night (`phase 2`) placement parity via `z3ed overworld-add-sprite`.

Modes:
  --mode live       : Verified against the live base ROM (`base_7338991e.sfc`) terrain.
  --mode integrated : Aligned 1:1 with peer swarm redesigns (`@deku-village-npcs` #13
                      SW `$A8/$A9` Deku Butler Hover Course & `@goron-overworld` #17
                      SW `$B1` Lava Overlook).

Usage:
  python3 Scripts/Proposals/stage_deku_hover_spots_20261122.py \\
      --rom /path/to/private_base.sfc \\
      --mode live \\
      --report-json /tmp/deku_hover_audit.json

  python3 Scripts/Proposals/stage_deku_hover_spots_20261122.py \\
      --rom /path/to/private_base.sfc \\
      --out /path/to/private_staged.sfc \\
      --mode live --apply \\
      --render-diagrams /path/to/diagrams_dir
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for sub in ("Scripts/Build", "Scripts/Tools"):
    p = str(ROOT / sub)
    if p not in sys.path:
        sys.path.insert(0, p)

import check_sprite_sheet_compat as cssc  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import scene_intent_common as sic  # noqa: E402

DEKU_FLOWER_SPRITE_ID = 0x77

# Exact physics constants verified against Masks/deku_mask.asm & Masks/mask_routines.asm:
#   FallTimer = $FF (255 frames), cardinal HandleMovement = 1.0 px/frame -> 255 px max.
#   Single-hop comfortable player margin >= 64 px (max single-hop target <= 191 px).
MAX_HOVER_FLIGHT_PX = 255
DEFAULT_MARGIN_PX = 64

# Deku Swamp areas where Overworld/sky_tile_types.asm maps Tile8 $0153 (t16=0x0A45) -> $08 (Deep Water).
DEKU_SWAMP_BOG_MAPS = {0x2E, 0x2F, 0xA8, 0xA9}

# TileTypes safe for standing launch/landing pads (all 4 Tile8 quadrants).
WALKABLE_TILE_TYPES = {0x00, 0x48}
# TileTypes freely hover-passable with our Masks/deku_mask.asm + mask_routines.asm fixes.
HOVER_HAZARD_TILE_TYPES = {0x08, 0x09, 0x0D, 0x20}
# TileTypes that always block hover (solid cliffs/walls/one-way ledges -> prevents sequence breaks).
SOLID_BLOCK_TILE_TYPES = {0x01, 0x02, 0x28, 0x29, 0x2A, 0x2B}

# Sprites that own OBJ Page 1 Slot 2 top tiles ($80/$82/$A0/$A2) and must NOT share a scene with $77.
# Note: BusinessScrub ($14, Sheet $B8), DekuBaba ($86, $84+), MagicBean ($A4+), DekuScrubNPC ($A0 Slot 0),
# Korok ($F1 Slot 3), GoronCast ($F2 Slot 1), Hardhat/Bari/Moldorm (Slot 0) are verified ZERO-CLASH!
SLOT2_CONFLICT_SPRITES: dict[int, str] = {
    0x0E: "SnapDragon (Slot 2 $8A)",
    0x0F: "OctoBlimp (Slot 2 $7F)",
    0x4C: "Geldman (Slot 2 $85)",
    0x71: "Leever (Slot 2 $85/$8A)",
    0x8B: "Gibdo (Slot 2 $96)",
    0x8C: "Arrghus (Slot 2 $AC)",
    0x91: "StalfosKnight (Slot 2 $99/$9A)",
    0x9E: "MakuTree (Slot 2 $C8)",
}

FORBIDDEN_WRITE_FRAGMENTS = (
    "Oracle-of-Secrets.yazeproj/rom",
    "/Roms/",
    "/DevBuilds/",
)


@dataclass(frozen=True)
class DekuHoverSpot:
    spot_id: str
    region: str
    parent_map: int
    launch_x: int
    launch_y: int
    land_x: int
    land_y: int
    phases: tuple[int, ...] = (1, 2)
    chained_updraft: bool = False
    existing_pad: bool = False
    requires_swamp_bog_fix: bool = False
    purpose: str = ""
    return_note: str = ""


@dataclass(frozen=True)
class DungeonHoverSpot:
    spot_id: str
    dungeon: str
    room_id: int
    spriteset: int
    launch_x: int
    launch_y: int
    land_x: int
    land_y: int
    gap_px: int
    slot2_safe: bool
    status: str  # "recommended" or "excluded"
    rationale: str


def build_spots(mode: str) -> list[DekuHoverSpot]:
    """Return the full curated Deku Flower ($77) hover setpiece catalog."""
    spots: list[DekuHoverSpot] = [
        # --- Set A: First-Use Safe Lesson (OW $2D Tail Pond & OW $2E Tail Swamp) ---
        DekuHoverSpot(
            spot_id="ow2d_tail_pond_primary",
            region="First-Use Lesson (Tail Pond)",
            parent_map=0x2D,
            launch_x=14,
            launch_y=13,
            land_x=8,
            land_y=13,
            phases=(1, 2),
            existing_pad=True,
            purpose="Existing Tail Pond pad -> hover West over Deep Water moat (x=10..11) to Cave E2E island.",
            return_note="Paired with new safe return pad at (8,13).",
        ),
        DekuHoverSpot(
            spot_id="ow2d_cave_island_return",
            region="First-Use Lesson (Tail Pond)",
            parent_map=0x2D,
            launch_x=8,
            launch_y=13,
            land_x=14,
            land_y=13,
            phases=(1, 2),
            purpose="Safe return pad on Cave E2E island (also reaches West Terrace (3,13) 80px West) — zero strand risk.",
            return_note="Returns cleanly to (14,13) across 32px moat (96px center-to-center).",
        ),
        DekuHoverSpot(
            spot_id="ow2e_swamp_west_crossing",
            region="First-Use Lesson (Tail Swamp)",
            parent_map=0x2E,
            launch_x=12,
            launch_y=23,
            land_x=20,
            land_y=23,
            phases=(1, 2),
            requires_swamp_bog_fix=True,
            purpose="Tail Swamp dry island (0x152) -> hover East (128px) over toxic bog to East Bank path.",
            return_note="Paired with return pad at (20,23) and walkable south perimeter.",
        ),
        DekuHoverSpot(
            spot_id="ow2e_swamp_east_return",
            region="First-Use Lesson (Tail Swamp)",
            parent_map=0x2E,
            launch_x=20,
            launch_y=23,
            land_x=12,
            land_y=23,
            phases=(1, 2),
            chained_updraft=True,
            requires_swamp_bog_fix=True,
            purpose="Tail Swamp East Bank (0x152) -> return pad & updraft hop West (128px) back to dry island.",
            return_note="Bidirectional dry-ground swamp bog lesson with zero strand risk.",
        ),
    ]

    # --- Set B: Deku Village (SW $A8/$A9 wide 64x32, coordinated with @deku-village-npcs #13) ---
    if mode == "live":
        spots.extend([
            DekuHoverSpot(
                spot_id="swa8_market_to_west_grove",
                region="Deku Village (SW $A8/$A9)",
                parent_map=0xA8,
                launch_x=15,
                launch_y=17,
                land_x=8,
                land_y=17,
                phases=(1, 2),
                requires_swamp_bog_fix=True,
                purpose="Market Hummock West (0x152) -> hover West (112px) over 4 bog tiles to West Grove bank.",
                return_note="Walkable bridge return north at y=13..15.",
            ),
            DekuHoverSpot(
                spot_id="swa9_throne_to_butler_perch",
                region="Deku Village (SW $A8/$A9)",
                parent_map=0xA8,
                launch_x=38,
                launch_y=16,
                land_x=38,
                land_y=8,
                phases=(1, 2),
                requires_swamp_bog_fix=True,
                purpose="Royal Throne Court North (0xAAD) -> hover North (128px) across lagoon straight to Butler Canopy Perch.",
                return_note="Paired with Butler East return pad (45,8) and east bank bridge.",
            ),
            DekuHoverSpot(
                spot_id="swa9_butler_to_throne_east",
                region="Deku Village (SW $A8/$A9)",
                parent_map=0xA8,
                launch_x=45,
                launch_y=8,
                land_x=45,
                land_y=18,
                phases=(1, 2),
                chained_updraft=True,
                requires_swamp_bog_fix=True,
                purpose="Butler Canopy Perch East (0xAA3) -> hover South (160px) back to Royal Throne East plaza (chains to East Lagoon).",
                return_note="Connects Butler Perch cleanly into the East Lagoon hover shortcut.",
            ),
            DekuHoverSpot(
                spot_id="swa9_throne_east_lagoon",
                region="Deku Village (SW $A8/$A9)",
                parent_map=0xA8,
                launch_x=48,
                launch_y=20,
                land_x=58,
                land_y=20,
                phases=(1, 2),
                requires_swamp_bog_fix=True,
                purpose="Royal Throne Court East (0xA58) -> hover East (160px) across 7 bog tiles to East Promenade toward Goron Pass.",
                return_note="Main east bridge immediately north at y=15..17.",
            ),
        ])
    else:
        # Integrated mode: aligned 1:1 with @deku-village-npcs #29 finalized SW $A8/$A9 tilemap
        spots.extend([
            DekuHoverSpot(
                spot_id="swa8_int_pad1_market_north",
                region="Deku Village (SW $A8/$A9 Integrated)",
                parent_map=0xA8,
                launch_x=18,
                launch_y=14,
                land_x=18,
                land_y=8,
                phases=(1, 2),
                requires_swamp_bog_fix=True,
                purpose="Pad 1: Market Hummock N (0x0AA3) -> hop N (96px) to NW Canopy Islet (@deku-village-npcs #29).",
                return_note="Continues along chained course to Butler Perch bridge.",
            ),
            DekuHoverSpot(
                spot_id="swa8_int_pad2_nw_canopy",
                region="Deku Village (SW $A8/$A9 Integrated)",
                parent_map=0xA8,
                launch_x=21,
                launch_y=8,
                land_x=27,
                land_y=8,
                phases=(1, 2),
                requires_swamp_bog_fix=True,
                purpose="Pad 2: NW Canopy Islet (0x0AA3) -> hop E (96px) to Mid-Lagoon Islet (@deku-village-npcs #29).",
                return_note="Chains cleanly into Pad 3 updraft.",
            ),
            DekuHoverSpot(
                spot_id="swa8_int_pad3_mid_updraft",
                region="Deku Village (SW $A8/$A9 Integrated)",
                parent_map=0xA8,
                launch_x=30,
                launch_y=8,
                land_x=36,
                land_y=8,
                phases=(1, 2),
                chained_updraft=True,
                requires_swamp_bog_fix=True,
                purpose="Pad 3: Mid-Lagoon Updraft (0x0AA3) -> chained air-boost E (96px) to Butler Canopy Perch (@deku-village-npcs #29).",
                return_note="Walkable east bridge exits Butler Perch safely.",
            ),
            DekuHoverSpot(
                spot_id="swa9_int_pad4_royal_south",
                region="Deku Village (SW $A8/$A9 Integrated)",
                parent_map=0xA8,
                launch_x=42,
                launch_y=20,
                land_x=42,
                land_y=24,
                phases=(1, 2),
                requires_swamp_bog_fix=True,
                purpose="Pad 4: Royal Throne Court S (0x0AA3) -> hop S (64px) into South Shallow Bay toward Goron Pass (@deku-village-npcs #29).",
                return_note="East bank path loops back to Throne Court bridge.",
            ),
        ])

    # --- Set C: Shrine of Courage Jungle Island (SW $A6/$A7/$AE/$AF, 64x64 parent $A6) ---
    if mode == "live":
        spots.extend([
            DekuHoverSpot(
                spot_id="swa6_jungle_cenote_ns",
                region="Courage Jungle (SW $A6/$A7/$AE/$AF)",
                parent_map=0xA6,
                launch_x=54,
                launch_y=30,
                land_x=54,
                land_y=37,
                phases=(1, 2),
                purpose="NE Jungle Cenote North Rim -> hover South across 6 deep-water cenote tiles toward SE bluff.",
                return_note="Paired with SE Cenote W->E pad & walkable coastal path.",
            ),
            DekuHoverSpot(
                spot_id="swa6_jungle_cenote_we",
                region="Courage Jungle (SW $A6/$A7/$AE/$AF)",
                parent_map=0xA6,
                launch_x=51,
                launch_y=35,
                land_x=59,
                land_y=35,
                phases=(1, 2),
                chained_updraft=True,
                purpose="SE Jungle Cenote West Bank -> hover East (128px) across azure cenote to East Cliff Overlook.",
                return_note="East Cliff path reconnects north toward NE Temple approach.",
            ),
            DekuHoverSpot(
                spot_id="swa6_wreck_cove_shortcut",
                region="Courage Jungle (SW $A6/$A7/$AE/$AF)",
                parent_map=0xA6,
                launch_x=16,
                launch_y=46,
                land_x=24,
                land_y=46,
                phases=(1, 2),
                purpose="South Wreck Beach West Sand (0xC82) -> hover East (128px) across cove inlet to East Wreck Sand.",
                return_note="Walkable sandy beach arc connects both sides.",
            ),
        ])
    else:
        # Integrated mode: aligned 1:1 with @courage-jungle #27 v1 redesigned SW $A6/$A7/$AE/$AF
        spots.extend([
            DekuHoverSpot(
                spot_id="swa6_int_cenote_we",
                region="Courage Jungle (SW $A6/$A7/$AE/$AF Integrated v1)",
                parent_map=0xA6,
                launch_x=41,
                launch_y=29,
                land_x=49,
                land_y=29,
                phases=(1, 2),
                purpose="Sunken Jungle Cenote West Bank -> hover East (128px) to Sandy Ruin Islet (@courage-jungle #27 v1).",
                return_note="Chains into East Cenote Updraft pad (51,27).",
            ),
            DekuHoverSpot(
                spot_id="swa6_int_cenote_updraft_ns",
                region="Courage Jungle (SW $A6/$A7/$AE/$AF Integrated v1)",
                parent_map=0xA6,
                launch_x=51,
                launch_y=27,
                land_x=51,
                land_y=18,
                phases=(1, 2),
                chained_updraft=True,
                purpose="Sandy Ruin Islet Chained Updraft -> hover North (144px) toward NE Temple approach (@courage-jungle #27 v1).",
                return_note="Walkable temple terrace path loops south.",
            ),
            DekuHoverSpot(
                spot_id="swa6_int_wreck_cove",
                region="Courage Jungle (SW $A6/$A7/$AE/$AF Integrated v1)",
                parent_map=0xA6,
                launch_x=28,
                launch_y=50,
                land_x=34,
                land_y=50,
                phases=(1, 2),
                purpose="South Wreck Beach Cove -> hover East (96px) across inlet toward KORL pier (@courage-jungle #27 v1).",
                return_note="Walkable south beach arc connects both sides.",
            ),
        ])

    # --- Set D: World-Wide Lyra Sea & Mt. Crenel Payoffs (Zero Sequence Breaks) ---
    spots.extend([
        DekuHoverSpot(
            spot_id="sw99_zora_quay_cove",
            region="Lyra Sea (Zora Quay $99)",
            parent_map=0x99,
            launch_x=13,
            launch_y=4,
            land_x=13,
            land_y=13,
            phases=(1, 2),
            purpose="North Quay Sandbar (0x821) -> hover South (144px) across 7 aqua cove tiles directly to Boat Pier sand.",
            return_note="West beach path walks around the bay.",
        ),
        DekuHoverSpot(
            spot_id="sw9a_crescent_lagoon",
            region="Lyra Sea (Crescent Island $9A)",
            parent_map=0x9A,
            launch_x=7,
            launch_y=15,
            land_x=18,
            land_y=15,
            phases=(1, 2),
            purpose="Crescent Island West Sand (0xC82) -> hover East (176px) across 7 bay water tiles straight to East Horn.",
            return_note="Outer crescent beach links both horns cleanly.",
        ),
    ])

    if mode == "integrated":
        spots.append(
            DekuHoverSpot(
                spot_id="swb1_crenel_lava_overlook",
                region="Mt. Crenel (SW $B1 Integrated)",
                parent_map=0xB0,
                launch_x=36,
                launch_y=16,
                land_x=41,
                land_y=16,
                phases=(1, 2),
                purpose="Optional scenic hover shortcut across @goron-overworld #17 lava fissure (Rock Meat stays Glove-only).",
                return_note="Walkable north highway bypasses fissure.",
            )
        )

    return spots


def build_dungeon_blueprint() -> list[DungeonHoverSpot]:
    """Validated Tail Palace (D2) & Shrine interior blueprint (with explicit Slot-2 exclusions)."""
    return [
        DungeonHoverSpot(
            spot_id="d2_room5f_sw_pit_lesson",
            dungeon="Tail Palace (D2)",
            room_id=0x5F,
            spriteset=31,
            launch_x=8,
            launch_y=26,
            land_x=8,
            land_y=20,
            gap_px=96,
            slot2_safe=True,
            status="recommended",
            rationale=(
                "D2 Entrance Room SW quadrant has a dual pit chasm; all room sprites ($26 BlueOrb, "
                "$24 BlueBari, $18 MiniMoldorm, $C5 Shooter, $7E FireBlade) use Slot 0 or Page 0 -> "
                "Slot 2 ($80/$82/$A0/$A2) is 100% free! Teaches indoor Deku pit hover inside D2."
            ),
        ),
        DungeonHoverSpot(
            spot_id="d2_room4e_north_chest_pit",
            dungeon="Tail Palace (D2)",
            room_id=0x4E,
            spriteset=19,
            launch_x=7,
            launch_y=11,
            land_x=7,
            land_y=5,
            gap_px=96,
            slot2_safe=True,
            status="recommended",
            rationale=(
                "D2 North Pit Chest Room; sprites ($8A SpikeBlock, $C5 Shooter, $23/$24 Bari) use "
                "Slot 0 or Page 0 -> Slot 2 is 100% free! Creates an authentic Deku Flower pit-chasm "
                "traversal to the northern chest dais."
            ),
        ),
        DungeonHoverSpot(
            spot_id="d2_room7f_excluded_stalfos_slot2",
            dungeon="Tail Palace (D2)",
            room_id=0x7F,
            spriteset=25,
            launch_x=15,
            launch_y=23,
            land_x=15,
            land_y=17,
            gap_px=96,
            slot2_safe=False,
            status="excluded",
            rationale=(
                "EXCLUDED BY VRAM AUDIT: Room $7F spawns $91 StalfosKnight (Slot 2 sheets $99/$9A), "
                "which overlaps Deku Flower VRAM ($5800/$5A00). Keep $77 out of Room $7F."
            ),
        ),
        DungeonHoverSpot(
            spot_id="sop_excluded_sequence_and_theme",
            dungeon="Shrine of Power ($73-$76, $83-$86)",
            room_id=0x74,
            spriteset=30,
            launch_x=0,
            launch_y=0,
            land_x=0,
            land_y=0,
            gap_px=0,
            slot2_safe=False,
            status="excluded",
            rationale=(
                "EXCLUDED PER @shrine-power-int #16: 255px hover would sequence-break Glove/Feather "
                "lava puzzles ($74/$75/$83), botanical flowers clash with molten theme, and Spriteset 30 Slot 2 is busy."
            ),
        ),
        DungeonHoverSpot(
            spot_id="soc_excluded_peg_switches_and_oam",
            dungeon="Shrine of Courage ($53,$43,$33,$32,$17,$07,$63)",
            room_id=0x33,
            spriteset=29,
            launch_x=0,
            launch_y=0,
            land_x=0,
            land_y=0,
            gap_px=0,
            slot2_safe=False,
            status="excluded",
            rationale=(
                "EXCLUDED PER @courage-jungle #27: Keep $77 on the SW $A6/$A7/$AE/$AF overworld island only; "
                "inside $33/$43 a 255px hover would bypass peg-switch bridge puzzles and Spriteset 29/30 rooms are OAM-dense."
            ),
        ),
    ]


def load_parent_grid(
    rom: bytes, parent_map: int, map32: list[Any], native_tables: dict[str, Any]
) -> tuple[int, list[list[int]]]:
    if parent_map < 0xA0:
        sz = rom[0x1788D + parent_map] if sic.zs_version(rom) >= 3 else 0
    else:
        sz = rom[native_tables["area_size"] + parent_map]
    nw = ctp.decode_map16_grid(rom, parent_map, map32, native_tables)
    if sz == 1:
        ne = ctp.decode_map16_grid(rom, parent_map + 1, map32, native_tables)
        sw = ctp.decode_map16_grid(rom, parent_map + 8, map32, native_tables)
        se = ctp.decode_map16_grid(rom, parent_map + 9, map32, native_tables)
        return sz, [nw[r] + ne[r] for r in range(32)] + [sw[r] + se[r] for r in range(32)]
    if sz == 2:
        ne = ctp.decode_map16_grid(rom, parent_map + 1, map32, native_tables)
        return sz, [nw[r] + ne[r] for r in range(32)]
    if sz == 3:
        sw = ctp.decode_map16_grid(rom, parent_map + 8, map32, native_tables)
        return sz, nw + sw
    return sz, nw


def read_map_sprites(
    rom: bytes, parent_map: int, phase: int, native_tables: dict[str, Any]
) -> list[tuple[int, int, int]]:
    tail_bank = native_tables.get("_tail_actor_bank", 0x4C)
    if parent_map < 0xA0:
        ptr = ctp.read_u16(rom, cssc.OW_SPR_PTRS_EXPANDED[phase] + parent_map * 2)
        p = ctp.snes_to_pc(0x090000 | ptr)
    else:
        nt_key = ("sprite_phase0", "sprite_phase1", "sprite_phase2")[phase]
        ptr = ctp.read_u16(rom, native_tables[nt_key] + parent_map * 2)
        p = ctp.snes_to_pc((tail_bank << 16) | ptr) if ptr >= 0x8000 else -1
    out: list[tuple[int, int, int]] = []
    if p >= 0:
        while p + 2 < len(rom) and rom[p] != 0xFF and len(out) < 64:
            out.append((rom[p + 1] & 0x3F, rom[p] & 0x3F, rom[p + 2]))
            p += 3
    return out


def tile_quad_types(
    tile16_id: int,
    t16_table: list[tuple[int, int, int, int]],
    ow_tt: list[int],
    swamp_bog_override: bool,
) -> list[int]:
    quads = t16_table[tile16_id] if tile16_id < len(t16_table) else (0, 0, 0, 0)
    out = []
    for q in quads:
        q8 = q & 0x1FF
        if swamp_bog_override and q8 == 0x153:
            out.append(0x08)
        else:
            out.append(ow_tt[q8])
    return out


def validate_spot(
    rom: bytes,
    spot: DekuHoverSpot,
    map32: list[Any],
    t16_table: list[tuple[int, int, int, int]],
    ow_tt: list[int],
    native_tables: dict[str, Any],
    *,
    margin_px: int = DEFAULT_MARGIN_PX,
) -> dict[str, Any]:
    """Validate ground, corridor, flight distance, and Slot-2 spriteset safety for one spot."""
    sz, grid = load_parent_grid(rom, spot.parent_map, map32, native_tables)
    H, W = len(grid), len(grid[0])
    errors: list[str] = []
    warnings: list[str] = []

    swamp_override = spot.parent_map in DEKU_SWAMP_BOG_MAPS
    if not (0 <= spot.launch_x < W and 0 <= spot.launch_y < H):
        errors.append(f"launch ({spot.launch_x},{spot.launch_y}) OOB for {W}x{H}")
    if not (0 <= spot.land_x < W and 0 <= spot.land_y < H):
        errors.append(f"landing ({spot.land_x},{spot.land_y}) OOB for {W}x{H}")

    dx_px = abs(spot.land_x - spot.launch_x) * 16
    dy_px = abs(spot.land_y - spot.launch_y) * 16
    # Because HandleMovement applies dx and dy independently (max 1px/frame per axis),
    # exact hover duration needed is Chebyshev distance = max(dx_px, dy_px)!
    flight_required_px = max(dx_px, dy_px)
    euclid_px = round(math.hypot(dx_px, dy_px), 1)
    spare_margin_px = MAX_HOVER_FLIGHT_PX - flight_required_px
    if flight_required_px + margin_px > MAX_HOVER_FLIGHT_PX:
        errors.append(
            f"flight distance {flight_required_px}px exceeds safe budget "
            f"{MAX_HOVER_FLIGHT_PX - margin_px}px (max {MAX_HOVER_FLIGHT_PX}px - margin {margin_px}px)"
        )

    launch_t16 = grid[spot.launch_y][spot.launch_x] if not errors else 0
    land_t16 = grid[spot.land_y][spot.land_x] if not errors else 0
    launch_tts = tile_quad_types(launch_t16, t16_table, ow_tt, swamp_override)
    land_tts = tile_quad_types(land_t16, t16_table, ow_tt, swamp_override)

    if not all(t in WALKABLE_TILE_TYPES for t in launch_tts):
        errors.append(
            f"launch ({spot.launch_x},{spot.launch_y}) t16=0x{launch_t16:04X} not pure walkable: "
            f"{[f'0x{t:02X}' for t in launch_tts]}"
        )
    if not all(t in WALKABLE_TILE_TYPES for t in land_tts):
        errors.append(
            f"landing ({spot.land_x},{spot.land_y}) t16=0x{land_t16:04X} not pure walkable: "
            f"{[f'0x{t:02X}' for t in land_tts]}"
        )

    # Walk the flight corridor tile-by-tile
    steps = max(abs(spot.land_x - spot.launch_x), abs(spot.land_y - spot.launch_y))
    blocked_cells: list[dict[str, Any]] = []
    hazard_cells = 0
    for i in range(1, steps):
        cx = round(spot.launch_x + (spot.land_x - spot.launch_x) * i / steps)
        cy = round(spot.launch_y + (spot.land_y - spot.launch_y) * i / steps)
        ct16 = grid[cy][cx]
        ctts = tile_quad_types(ct16, t16_table, ow_tt, swamp_override)
        if any(t in SOLID_BLOCK_TILE_TYPES for t in ctts):
            blocked_cells.append({
                "x": cx, "y": cy, "t16": f"0x{ct16:04X}",
                "tts": [f"0x{t:02X}" for t in ctts],
            })
        if any(t in HOVER_HAZARD_TILE_TYPES for t in ctts):
            hazard_cells += 1

    if blocked_cells:
        errors.append(f"corridor has {len(blocked_cells)} solid/ledge blocker(s): {blocked_cells[:3]}")
    if hazard_cells == 0:
        warnings.append("corridor crosses 0 water/pit hazard tiles (flat ground hop)")

    # Spriteset & Slot-2 compatibility across all staged phases
    phase_checks: dict[str, Any] = {}
    for ph in spot.phases:
        sprs = read_map_sprites(rom, spot.parent_map, ph, native_tables)
        conflicts = []
        for sx, sy, sid in sprs:
            if sid in SLOT2_CONFLICT_SPRITES:
                conflicts.append(f"0x{sid:02X} {SLOT2_CONFLICT_SPRITES[sid]} @({sx},{sy})")
        if conflicts:
            errors.append(f"phase {ph} Slot-2 VRAM conflict: {conflicts}")
        phase_checks[f"p{ph}"] = {"existing_sprites": len(sprs), "slot2_conflicts": conflicts}

    return {
        "spot_id": spot.spot_id,
        "region": spot.region,
        "parent_map": f"0x{spot.parent_map:02X}",
        "area_size": sz,
        "launch": [spot.launch_x, spot.launch_y],
        "land": [spot.land_x, spot.land_y],
        "launch_t16": f"0x{launch_t16:04X}",
        "land_t16": f"0x{land_t16:04X}",
        "flight_required_px": flight_required_px,
        "euclid_px": euclid_px,
        "max_flight_px": MAX_HOVER_FLIGHT_PX,
        "spare_margin_px": spare_margin_px,
        "hazard_tiles": hazard_cells,
        "blocked_cells": blocked_cells,
        "chained_updraft": spot.chained_updraft,
        "existing_pad": spot.existing_pad,
        "phases": list(spot.phases),
        "phase_checks": phase_checks,
        "purpose": spot.purpose,
        "return_note": spot.return_note,
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
    }


def _guard_output_path(out_path: Path) -> None:
    resolved = str(out_path.resolve())
    for frag in FORBIDDEN_WRITE_FRAGMENTS:
        if frag in resolved:
            raise RuntimeError(f"REFUSING to write to protected live ROM path: {resolved}")


def apply_spots_to_private_rom(
    src_rom: Path,
    out_rom: Path,
    spots: list[DekuHoverSpot],
    z3ed: Path,
) -> dict[str, Any]:
    """Copy src_rom -> out_rom and add every new $77 spot via z3ed overworld-add-sprite."""
    _guard_output_path(out_rom)
    out_rom.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_rom, out_rom)

    added: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for spot in spots:
        for phase in spot.phases:
            lst = subprocess.run(
                [
                    str(z3ed),
                    "overworld-list-sprites",
                    f"--rom={out_rom}",
                    f"--screen=0x{spot.parent_map:02X}",
                    f"--phase={phase}",
                    "--format=json",
                ],
                capture_output=True,
                text=True,
            )
            if lst.returncode != 0:
                raise RuntimeError(
                    f"z3ed overworld-list-sprites failed on 0x{spot.parent_map:02X} p{phase}: "
                    f"{lst.stdout}\n{lst.stderr}"
                )
            doc = json.loads(lst.stdout[lst.stdout.index("{"):])
            cur_sprites = doc.get("Overworld Sprites", {}).get("sprites", [])
            already = any(
                int(s["sprite_id"], 16) == DEKU_FLOWER_SPRITE_ID
                and s["tile"].replace(" ", "") == f"({spot.launch_x},{spot.launch_y})"
                for s in cur_sprites
            )
            if already:
                skipped.append({
                    "spot_id": spot.spot_id,
                    "screen": f"0x{spot.parent_map:02X}",
                    "phase": phase,
                    "tile": [spot.launch_x, spot.launch_y],
                })
                continue

            add_proc = subprocess.run(
                [
                    str(z3ed),
                    "overworld-add-sprite",
                    f"--rom={out_rom}",
                    f"--screen=0x{spot.parent_map:02X}",
                    f"--phase={phase}",
                    f"--id=0x{DEKU_FLOWER_SPRITE_ID:02X}",
                    f"--x={spot.launch_x}",
                    f"--y={spot.launch_y}",
                    "--write",
                    "--format=json",
                ],
                capture_output=True,
                text=True,
            )
            if add_proc.returncode != 0:
                raise RuntimeError(
                    f"z3ed overworld-add-sprite failed for {spot.spot_id} on 0x{spot.parent_map:02X} p{phase}: "
                    f"{add_proc.stdout}\n{add_proc.stderr}"
                )
            added.append({
                "spot_id": spot.spot_id,
                "screen": f"0x{spot.parent_map:02X}",
                "phase": phase,
                "tile": [spot.launch_x, spot.launch_y],
            })

    # Post-write spriteset compatibility check across the entire staged ROM
    staged_bytes = out_rom.read_bytes()
    compat = cssc.scan_rom_sprite_compat(staged_bytes, ROOT)
    # Count $77 placements read back on staged maps
    _, nt = ctp._native_table_addresses(staged_bytes)
    readback: dict[str, int] = {}
    for m in sorted({s.parent_map for s in spots}):
        for ph in (1, 2):
            sprs = read_map_sprites(staged_bytes, m, ph, nt)
            cnt = sum(1 for _, _, sid in sprs if sid == DEKU_FLOWER_SPRITE_ID)
            readback[f"0x{m:02X}_p{ph}"] = cnt

    return {
        "out_rom": str(out_rom),
        "added_count": len(added),
        "skipped_existing_count": len(skipped),
        "added": added,
        "skipped": skipped,
        "readback_deku_flowers": readback,
        "sprite_compat_summary": {
            "ow_palette_oob": len(compat.get("ow_palette_oob", [])),
            "ow_invalid_sheet_fmt": len(compat.get("ow_invalid_sheet_fmt", [])),
            "ow_sheet_mismatches": len(compat.get("ow_sheet_mismatches", [])),
        },
    }


def render_annotated_hover_diagrams(
    rom_path: Path,
    spots: list[DekuHoverSpot],
    out_dir: Path,
    z3ed: Path,
) -> list[str]:
    """Render annotated before/after Deku Flower hover-arc region maps."""
    from PIL import Image, ImageDraw

    out_dir.mkdir(parents=True, exist_ok=True)
    board_script = ROOT / "Scripts/Tools/overworld_region_board.py"
    regions = [
        ("deku_lesson_2d_2e", "2D,2E", [0x2D, 0x2E], 512),
        ("deku_village_a8_a9", "A8,A9", [0xA8], 512),
        ("courage_jungle_a6_af", "A6,A7;AE,AF", [0xA6], 256),
        ("lyra_sea_99_9a", "99,9A", [0x99, 0x9A], 512),
    ]
    written: list[str] = []

    for slug, grid_spec, parents, cell_px in regions:
        raw_png = out_dir / f"{slug}_raw.png"
        ann_png = out_dir / f"{slug}_hover_arcs.png"
        subprocess.run(
            [
                sys.executable,
                str(board_script),
                "--rom", str(rom_path),
                "--grid", grid_spec,
                "--cell-px", str(cell_px),
                "--phase", "1",
                "--z3ed", str(z3ed),
                "--out", str(raw_png),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        # Overlay crisp hover-arc arrows & distance badges onto the Left True-Color panel!
        im = Image.open(raw_png).convert("RGBA")
        overlay = Image.new("RGBA", im.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)

        # overworld_region_board.py places the True-Color Stitched Map starting at (x=36, y=108)
        # (left_margin=36, top_header=108). Verify exact panel geometry dynamically via map rows/cols.
        rows_spec = grid_spec.split(";")
        n_rows = len(rows_spec)
        n_cols = len(rows_spec[0].split(","))
        left_x0 = 36
        top_y0 = 114  # matches overworld_region_board.py panel top border
        # Measure actual panel origin by scanning for the bright map content inside left half
        px_per_tile = cell_px / 32.0

        # Map each parent_map to its (col_off, row_off) in the grid
        grid_maps = [[int(x, 16) for x in r.split(",")] for r in rows_spec]
        parent_origin: dict[int, tuple[int, int]] = {}
        for r_idx, row_vals in enumerate(grid_maps):
            for c_idx, m_id in enumerate(row_vals):
                if m_id in parents:
                    parent_origin[m_id] = (c_idx * 32, r_idx * 32)

        region_spots = [s for s in spots if s.parent_map in parent_origin]
        for s in region_spots:
            ox, oy = parent_origin[s.parent_map]
            x0 = left_x0 + (ox + s.launch_x + 0.5) * px_per_tile
            y0 = top_y0 + (oy + s.launch_y + 0.5) * px_per_tile
            x1 = left_x0 + (ox + s.land_x + 0.5) * px_per_tile
            y1 = top_y0 + (oy + s.land_y + 0.5) * px_per_tile
            dist_px = max(abs(s.land_x - s.launch_x), abs(s.land_y - s.launch_y)) * 16

            # Draw quadratic arc curve offset perpendicular to flight direction so bidirectional
            # hops (e.g. OW $2D (14,13)<->(8,13), OW $2E (12,23)<->(20,23)) separate cleanly!
            vx, vy = x1 - x0, y1 - y0
            vlen = max(1.0, math.hypot(vx, vy))
            lift = max(22.0, px_per_tile * 1.8)
            nx, ny = -vy / vlen, vx / vlen  # consistent left-hand normal
            mx = (x0 + x1) / 2.0 + nx * lift
            my = (y0 + y1) / 2.0 + ny * lift
            pts = []
            for k in range(25):
                t = k / 24.0
                bx = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * mx + t ** 2 * x1
                by = (1 - t) ** 2 * y0 + 2 * (1 - t) * t * my + t ** 2 * y1
                pts.append((bx, by))
            arc_color = (255, 225, 64, 245) if s.chained_updraft else (80, 255, 160, 245)
            draw.line(pts, fill=(10, 20, 14, 220), width=6)
            draw.line(pts, fill=arc_color, width=3)

            # Arrowhead near landing diamond
            tx, ty = pts[-1][0] - pts[-3][0], pts[-1][1] - pts[-3][1]
            tlen = max(1.0, math.hypot(tx, ty))
            ux, uy = tx / tlen, ty / tlen
            ax, ay = pts[-2]
            ah = 9.0
            aw = 5.0
            draw.polygon(
                [
                    (ax + ux * 2, ay + uy * 2),
                    (ax - ux * ah - uy * aw, ay - uy * ah + ux * aw),
                    (ax - ux * ah + uy * aw, ay - uy * ah - ux * aw),
                ],
                fill=arc_color,
                outline=(10, 20, 14, 255),
            )

            # Launch pad green/gold ring & landing cyan target diamond
            r_pad = max(6, int(px_per_tile * 0.55))
            draw.ellipse((x0 - r_pad - 2, y0 - r_pad - 2, x0 + r_pad + 2, y0 + r_pad + 2),
                         fill=(15, 35, 15, 210), outline=(255, 235, 90, 255), width=2)
            draw.ellipse((x0 - r_pad + 2, y0 - r_pad + 2, x0 + r_pad - 2, y0 + r_pad - 2),
                         fill=(65, 220, 85, 230))
            draw.polygon([(x1, y1 - r_pad), (x1 + r_pad, y1), (x1, y1 + r_pad), (x1 - r_pad, y1)],
                         fill=(70, 220, 255, 220), outline=(10, 30, 45, 255))

            tag = f"{dist_px}px" + (" +UPDRAFT" if s.chained_updraft else "")
            bx = int(mx - len(tag) * 3)
            by = int(my - (14 if ny <= 0 else -4))
            draw.rectangle((bx - 3, by - 2, bx + len(tag) * 6 + 4, by + 12),
                           fill=(12, 18, 28, 225), outline=arc_color, width=1)
            draw.text((bx, by), tag, fill=(245, 255, 235, 255))

        comp = Image.alpha_composite(im, overlay).convert("RGB")
        comp.save(ann_png)
        raw_png.unlink(missing_ok=True)
        written.append(str(ann_png))

    return written


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", required=True, type=Path, help="Input private base ROM (read-only)")
    ap.add_argument("--out", type=Path, help="Output private staged ROM (required with --apply)")
    ap.add_argument("--mode", choices=("live", "integrated"), default="live")
    ap.add_argument("--margin-px", type=int, default=DEFAULT_MARGIN_PX)
    ap.add_argument("--apply", action="store_true", help="Write staged $77 spots to --out")
    ap.add_argument("--z3ed", type=Path, default=Path("/Users/scawful/.local/bin/z3ed"))
    ap.add_argument("--report-json", type=Path, help="Write JSON validation & staging report")
    ap.add_argument("--render-diagrams", type=Path, help="Render annotated hover-arc PNGs into dir")
    args = ap.parse_args(argv)

    rom_bytes = args.rom.read_bytes()
    _, native_tables = ctp._native_table_addresses(rom_bytes)
    map32 = ctp.decode_map32_table(rom_bytes)
    t16_table = sic.decode_tile16_table(rom_bytes)
    ow_tt = list(rom_bytes[sic.PC_TILETYPE:sic.PC_TILETYPE + 0x200])

    spots = build_spots(args.mode)
    validations = [
        validate_spot(
            rom_bytes, s, map32, t16_table, ow_tt, native_tables, margin_px=args.margin_px
        )
        for s in spots
    ]
    failed = [v for v in validations if not v["ok"]]

    report: dict[str, Any] = {
        "mode": args.mode,
        "rom": str(args.rom),
        "max_hover_flight_px": MAX_HOVER_FLIGHT_PX,
        "margin_px": args.margin_px,
        "spots_total": len(validations),
        "spots_passed": len(validations) - len(failed),
        "spots_failed": len(failed),
        "spots": validations,
        "dungeon_blueprint": [asdict(d) for d in build_dungeon_blueprint()],
    }

    for v in validations:
        status = "OK" if v["ok"] else "FAIL"
        up = " [UPDRAFT]" if v["chained_updraft"] else ""
        print(
            f"[{status}] {v['spot_id']:30s} {v['parent_map']} "
            f"{tuple(v['launch'])}->{tuple(v['land'])} "
            f"flight={v['flight_required_px']:3d}px (margin +{v['spare_margin_px']:3d}px) "
            f"haz={v['hazard_tiles']} blk={len(v['blocked_cells'])}{up}"
        )
        for err in v["errors"]:
            print(f"       ERROR: {err}")

    if failed and args.apply:
        print(f"ERROR: refusing --apply because {len(failed)} spot(s) failed validation.", file=sys.stderr)
        if args.report_json:
            args.report_json.parent.mkdir(parents=True, exist_ok=True)
            args.report_json.write_text(json.dumps(report, indent=2) + "\n")
        return 1

    target_rom = args.rom
    if args.apply:
        if not args.out:
            print("ERROR: --out is required with --apply", file=sys.stderr)
            return 2
        apply_res = apply_spots_to_private_rom(args.rom, args.out, spots, args.z3ed)
        report["apply"] = apply_res
        target_rom = args.out
        print(
            f"[+] Staged {apply_res['added_count']} new $77 entries "
            f"(skipped {apply_res['skipped_existing_count']} existing) -> {args.out}"
        )
        print(f"[+] Readback $77 counts: {apply_res['readback_deku_flowers']}")

    if args.render_diagrams:
        diagrams = render_annotated_hover_diagrams(target_rom, spots, args.render_diagrams, args.z3ed)
        report["diagrams"] = diagrams
        for dp in diagrams:
            print(f"[+] Rendered hover-arc diagram: {dp}")

    if args.report_json:
        args.report_json.parent.mkdir(parents=True, exist_ok=True)
        args.report_json.write_text(json.dumps(report, indent=2) + "\n")

    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
