#!/usr/bin/env python3
"""Overworld (192-map, 3-phase) + Dungeon (296/320-room) Sprite-Sheet, Sprite-Palette,
Water-Enemy Terrain, and Runtime VRAM Compatibility Auditor.

Decodes:
  - All 192 overworld maps ($00-$BF, phases 0/1/2) including rev5 OOSOW192 tail maps ($A0-$BF)
  - Dungeon rooms advertised by legacy, OOSR v1, and split-table OOSR v2 layouts
  - Loaded 4-sheet SpriteBlockset ($00DB57 -> global sheet = byte + $73) and sprite palette IDs
  - OOSG v1 per-world ($DF-$FE) 3bpp window metadata ($0FFED0 + Data/graphics/source_sprite_sheets.json)
  - ASM-derived runtime VRAM / sheet overrides (GirlMaku, KydrogAmbush, EonOwl_ArrivalSheet,
    Wolfos_ApplyGraphics, ApplyKorokSpriteSheets, NMI Slot 1/2/3 streamers, boss DMAs)

Checks:
  1. sprite_palette_oob        : OW sprite palette >= $14 (past 20-entry $0ED580 table)
  2. sprite_sheet_invalid_fmt  : SpriteBlockset loads 2bpp ($71-$72, $DA-$DE), 3bpp BG sheet ($DF-$FE),
                                 or world-restricted $DF-$FE sprite sheet in the wrong world
  3. sprite_sheet_mismatch     : Placed sprite's required OAM slot/sheets missing from active spriteset
  4. sprite_unmapped           : Placed non-overlord sprite missing an explicit rule (no silent pass)
  5. runtime_vram_collision    : Mid-scene VRAM / sheet overwrite colliding with co-present sprites
  6. water_enemy_on_dry_land   : Water-only enemy placed on non-water OverworldTileTypes
  7. phase_palette_parity      : Advisory warning for day/night/peacetime palette drift
  8. weather_swap_unbacked     : Overworld/weather_dynamic.asm Weather_SpriteSwapTable entry whose
                                 req_sheet cannot back dst, or an OW area x phase (TEMPERATE/COASTAL
                                 biome, src placed, req_sheet loaded) where dst's sheet rule fails;
                                 also unknown sprites and malformed/unterminated tables

Usage:
  python3 Scripts/Build/check_sprite_sheet_compat.py --rom <rom.sfc> [--out-json <p>] [--out-md <p>] [--strict]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
sys.path.insert(0, str(ROOT / "Scripts" / "Tools"))

import check_tile16_pins as ctp  # noqa: E402
from check_overworld_seams import effective_tile8_type  # noqa: E402
import scene_intent_common as sic  # noqa: E402
from dungeon_room_layout import LEGACY_ROOM_COUNT, METADATA_PC, V2_BASE, RoomLayout, lorom_span

SPRITE_BLOCKSET_PC = 0x005B57  # $00:DB57 (4 bytes per spriteset; global = byte + $73 if nonzero)
OW_SPR_GFX_PC = 0x007A41       # LW ph0 (+0), LW ph1 (+$40), LW ph2 (+$80), DW (+$80)
OW_SPR_PAL_PC = 0x007B41
SW_SPR_GFX_PC = 0x0166E1       # $02:E6E1 ($80-$9F, 32B)
SW_SPR_PAL_PC = 0x016701       # $02:E701 ($80-$9F, 32B)
OW_SPR_PTRS_EXPANDED = (0x141438, 0x141578, 0x1416B8)
ROOMS_SPRITE_PTR_PC = 0x04C298  # Operand of LDA.w RoomData_SpritePointers,Y at $09:C297
OOSR_META_PC = METADATA_PC        # Expanded rooms metadata ($0F:FE80)
OOSG_META_PC = 0x07FED0        # OOSG v1 per-world $DF-$FE window metadata ($0F:FED0)

MAX_VALID_OW_SPR_PAL = 0x14    # $0ED580 table has 20 entries ($00-$13)
MAX_VALID_SPRITE_BLOCKSET = 0x90  # $00DB57 has 144 entries ($00-$8F)
INVALID_2BPP_SHEETS = {0x71, 0x72, 0xDA, 0xDB, 0xDC, 0xDD, 0xDE}
# Custom 3bpp sprite sheets allocated in extended range ($DF-$FE)
# via Data/graphics/source_sprite_sheets.json.
# World IDs follow OOSG v1: 0=LightWorld, 1=DarkWorld, 2=SpecialWorld, 3=Dungeon.
CUSTOM_3BPP_SPRITE_SOURCE_PREFIXES = ("d4_zora/", "sprites/", "editable/")
DEFAULT_CUSTOM_3BPP_SPRITE_WORLDS: dict[int, set[int]] = {
    0xDF: {3},
    0xE0: {3},
    0xE1: {3},
    0xE2: {3},
    0xE7: {2, 3},
    0xF7: {2, 3},
    0xF8: {2, 3},
    0xFA: {0, 1, 3},
    0xFB: {1, 3},
}
DEFAULT_CUSTOM_3BPP_SPRITE_SHEETS = set(DEFAULT_CUSTOM_3BPP_SPRITE_WORLDS)
DEFAULT_CUSTOM_3BPP_SPRITE_SHEETS_BY_WORLD: dict[int, set[int]] = {
    w: {sid for sid, ws in DEFAULT_CUSTOM_3BPP_SPRITE_WORLDS.items() if w in ws}
    for w in range(4)
}
WATER_TILE_TYPES = {0x08, 0x09, 0x0C, 0x0D, 0x0E, 0x0F, 0x4A, *range(0x68, 0x70), 0x80}

# Water-only enemies (error if placed on non-water tile) & coastal enemies (warn)
WATER_ONLY_SPRITES: dict[int, str] = {
    0x55: "FireBallZora",
    0x56: "WalkingZora",
    0x81: "WaterBug_Hover",
    0x82: "FourBubbles",
    0xAB: "CheepCheep_Blooper",
}
COASTAL_WATER_SPRITES: dict[int, str] = {
    0xAE: "SeaUrchin",
}

# Light World areas that switch to phase-0 peacetime sprite lists once their
# governing dungeon crystal is obtained (LoadPeacetimeSprites in Overworld/time_system.asm).
PEACETIME_OW_MAPS = {0x1E, 0x2E, 0x2F}

# Sprites that draw strictly from Page 0 ($4000-$4FFF static/HUD/FX/object sheets)
# or are invisible trigger/spawner sprites that do not read Page 1 sprite blockset slots.
PAGE0_INDEPENDENT_SPRITES: dict[int, str] = {
    0x03: "Portal",               # Sprites/Objects/portal_sprite.asm ($EE prop $24/$E4/$22)
    0x1B: "Arrow",                # SpriteData_OAMProp nt=0 (Page 0)
    0x2D: "HorseNPC_Floater",     # DMA $5000/$5100 or fishing rod Page 0 swap
    0x33: "RupeePull",            # Invisible trigger / RupeePull
    0x63: "DebirandoPit",         # Page 0 / sand pit
    0x64: "Debirando",            # SpriteData_OAMProp nt=0
    0x6C: "MirrorPortal",         # Page 0 global portal FX
    0x8E: "SwapDiamond",          # Sprites/Objects/swap_diamond.asm ($E9 prop $28)
    0xAC: "Apple",                # SpriteData_OAMProp nt=0 (Page 0)
    0xAD: "LilyPad",              # Sprites/Objects/lily_pad.asm (DMA $4420/$4520/$4800 prop $22)
    0xB3: "Pedestal",             # Sprites/Objects/pedestal.asm (invisible plaque trigger)
    0xB6: "Kiki",                 # Handled via Page 0/shared monkey sprite or OW companion
    0xB7: "DungeonWeb",           # Sprites/Objects/dungeon_web.asm (DMA $44C0/$45C0 prop $22)
    0xC2: "Boulder",              # SpriteData_OAMProp nt=0 (Page 0 rocks)
    0xC5: "Medusa",               # Room BG/Page 0 fireball emitter
    0xC6: "FourWayShooter",       # Room BG/Page 0 turret
    0xD1: "BunnyBeam_Smoke",      # Page 0 global smoke/transform
    0xD2: "CloudBridge",          # Sprites/Objects/cloud_bridge.asm ($42/$4C prop $12)
    0xD4: "Landmine",             # Page 0 bomb/mine
    0xD5: "IceBlock",             # Sprites/Objects/ice_block.asm ($E9 prop $24)
    0xD8: "Heart",                # Page 0 absorbable
    0xD9: "GreenRupee",           # Page 0 absorbable
    0xDA: "BlueRupee",            # Page 0 absorbable
    0xDB: "RedRupee",             # Page 0 absorbable
    0xDC: "BombRefill1",          # Page 0 absorbable
    0xDD: "BombRefill4",          # Page 0 absorbable
    0xDE: "BombRefill8",          # Page 0 absorbable
    0xDF: "SmallMagicDecanter",   # Page 0 absorbable
    0xE0: "LargeMagicDecanter",   # Page 0 absorbable
    0xE1: "ArrowRefill5",         # Page 0 absorbable
    0xE2: "ArrowRefill10",        # Page 0 absorbable
    0xE3: "Fairy",                # Page 0 absorbable
    0xE4: "SmallKey",             # Page 0 absorbable
    0xE5: "BigKey",               # Page 0 absorbable
    0xE7: "Mushroom",             # Page 0 absorbable
    0xEA: "HeartContainer",       # Page 0 absorbable
    0xEB: "HeartPiece",           # Page 0 absorbable
    0xEC: "ThrownItem",           # Page 0 thrown prop
}

# Sprites backed by staged NMI VRAM uploaders or dedicated room-wide DMA engines.
# Their slot/tile allocations are checked dynamically in runtime VRAM collision analysis.
DYNAMIC_VRAM_SPRITES: dict[int, dict[str, Any]] = {
    0x2E: {"name": "GlaciaWitches",   "reads_slots": set(), "vram_slots": {2}, "tiles": {
        0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0xA6, 0xA7,
        0xB0, 0xB1, 0xB2, 0xB3, 0xB4, 0xB5, 0xB6, 0xB7,
    }},
    0x30: {"name": "WaywardVillager", "reads_slots": set(), "vram_slots": {1}},
    0x46: {"name": "GanonBall",       "reads_slots": set(), "vram_slots": set(), "boss_dma": True},
    0x47: {"name": "TorchFreezeSlug", "reads_slots": set(), "vram_slots": {1}},
    0x49: {"name": "Caromadillo",     "reads_slots": set(), "vram_slots": {1}},
    0x4D: {"name": "TheyGhost",       "reads_slots": set(), "vram_slots": {1}},
    0x66: {"name": "StretchMushroom", "reads_slots": set(), "vram_slots": {2}, "full_slots": {2}},
    0x77: {"name": "DekuLeaf",        "reads_slots": set(), "vram_slots": {2}, "tiles": {
        0x80, 0x81, 0x82, 0x83, 0x90, 0x91, 0x92, 0x93,
        0xA0, 0xA1, 0xA2, 0xA3, 0xB0, 0xB1, 0xB2, 0xB3,
    }},
    0x7A: {"name": "Kydreeok",        "reads_slots": set(), "vram_slots": {0, 1}, "boss_dma": True},
    0x86: {"name": "DekuBaba",        "reads_slots": set(), "vram_slots": {2}, "tiles": (
        # Four 256-byte stages in DekuBaba_NmiUpload. Each DMA row is two CHRs.
        set(range(0x84, 0x90)) | set(range(0x94, 0xA0))
        | set(range(0xAA, 0xAE)) | set(range(0xBA, 0xBE))
    )},
    0x88: {"name": "Manhandla",       "reads_slots": set(), "vram_slots": {0, 1}, "boss_dma": True},
    0x9C: {"name": "PigMoblin",       "reads_slots": set(), "vram_slots": {3}, "tiles": (
        # Stages 1-3: $C0-$C7/$CC-$CF (bot $D0-$D7/$DC-$DF); Stages 4-5: $C8-$CB/$EA-$ED (bot $D8-$DB/$FA-$FD)
        set(range(0xC0, 0xE0)) | {0xEA, 0xEB, 0xEC, 0xED, 0xFA, 0xFB, 0xFC, 0xFD}
    )},
    0xA9: {"name": "Wolfos",          "reads_slots": set(), "vram_slots": {2, 3}, "full_slots": {2, 3}},
    0xAB: {"name": "CheepCheep_Blooper", "reads_slots": set(), "vram_slots": {3}, "tiles": (
        {0xC8, 0xC9, 0xCA, 0xCB, 0xD8, 0xD9, 0xDA, 0xDB, 0xE8, 0xE9, 0xEA, 0xEB, 0xF8, 0xF9, 0xFA, 0xFB}
    )},
    0xB4: {"name": "NightPoe",        "reads_slots": set(), "vram_slots": {3}, "tiles": {
        0xEC, 0xED, 0xEE, 0xEF, 0xFC, 0xFD, 0xFE, 0xFF,
    }},
    0xC1: {"name": "DarkLink",        "reads_slots": set(), "vram_slots": {0, 1}, "boss_dma": True},
    0xC3: {"name": "D8SkyBoss",       "reads_slots": set(), "vram_slots": {0, 1, 2, 3}, "boss_dma": True},
    0xCB: {"name": "KydrogBoss",      "reads_slots": set(), "vram_slots": {1, 2, 3}, "boss_dma": True},
    0xCE: {"name": "Twinrova",        "reads_slots": set(), "vram_slots": {0, 1}, "boss_dma": True},
    0xCF: {"name": "KydreeokHead",    "reads_slots": set(), "vram_slots": {0, 1, 3}, "boss_dma": True},
    0xD3: {"name": "Ganondorf",       "reads_slots": set(), "vram_slots": {0, 3}, "boss_dma": True},
    0xD6: {"name": "Ganon",           "reads_slots": set(), "vram_slots": {2, 3}, "boss_dma": True},
    0xF1: {"name": "Korok",           "reads_slots": set(), "vram_slots": {0, 1, 2}, "full_slots": {0, 1, 2}},
}

# Verified Sprite -> Required (slot_index, allowed_global_sheets, label, scope)
# scope: "both", "ow", or "dungeon"
# Each rule checks the exact OAM VRAM slot(s) (0..3 -> Page 1 $00/$40/$80/$C0)
# that the sprite draws from in usdasm + Sprites/**/*.asm.
SPRITE_SHEET_RULES: dict[int, dict[str, Any]] = {
    # --- Overworld / Shared Fauna & Hazards ---
    0x00: {"name": "Raven",               "slot": 3, "sheets": {0x84, 0x8C, 0xC9}, "alt_slot": (2, {0xBD}), "scope": "both"},
    0x01: {"name": "Vulture",             "slot": 2, "sheets": {0x85, 0x8C}, "scope": "ow"},
    0x02: {"name": "StalfosHead",         "slot": 0, "sheets": {0x92}, "alt_slot": (2, {0x95, 0x98, 0x9A, 0x9C}), "scope": "both"},
    0x04: {"name": "PullSwitch_Good",     "slot": 0, "sheets": {0x92}, "scope": "dungeon"},
    0x05: {"name": "HelmetChuchu",        "slot": 0, "sheets": {0xB0, 0xB1}, "alt_slot": (1, {0xB0, 0xB1}), "scope": "both"},
    0x06: {"name": "PullSwitch_Bad",      "slot": 0, "sheets": {0x92}, "scope": "dungeon"},
    0x07: {"name": "BeanVendor",          "slot": 2, "sheets": {0xBD, 0xBF}, "scope": "both"},
    0x08: {"name": "Octorok",             "slot": 2, "sheets": {0x7F, 0x8B}, "scope": "both"},
    0x09: {"name": "Moldorm",             "slot": 1, "sheets": {0x91}, "scope": "dungeon"},
    0x0A: {"name": "EonOwl",              "slot": 3, "sheets": {0xB5}, "scope": "both"},
    0x0B: {"name": "Cucco",               "slot": 3, "sheets": {0x88, 0xC3, 0xC9}, "scope": "both"},
    0x0C: {"name": "OctorokStone",        "slot": 2, "sheets": {0x7F, 0x8B}, "scope": "both"},
    0x0D: {"name": "Buzzblob",            "slot": 3, "sheets": {0x84, 0x8C}, "alt_slot": (1, {0xBC}), "scope": "both"},
    0x0E: {"name": "Piratian_SnapDragon", "slot": 2, "sheets": {0x8A}, "scope": "both"},
    0x0F: {"name": "Octoballoon",         "slot": 2, "sheets": {0x7F, 0x8B}, "scope": "both"},
    0x10: {"name": "OctoballoonBaby",     "slot": 2, "sheets": {0x7F, 0x8B, 0xA1}, "alt_slot": (0, {0xA2}), "scope": "both"},
    0x11: {"name": "VampireBat_Keese",    "slot": 2, "sheets": {0xA7, 0x8D, 0xE1}, "alt_slot": (3, {0xA7, 0xC5, 0xE1, 0xE2}), "scope": "both"},
    0x12: {"name": "Moblin",              "slot": 2, "sheets": {0x8A}, "scope": "both"},
    # $06:A409 -> SpriteDraw_SingleLarge: CHR $64/$66/$68/$6A in OBJ page 1.
    # All 11 vanilla rooms containing Mini Helmasaurs load $91 into slot 1.
    0x13: {"name": "MiniHelmasaur",       "slot": 1, "sheets": {0x91}, "scope": "dungeon"},
    0x14: {"name": "BusinessScrub",       "slot": 2, "sheets": {0xB8}, "scope": "both"},
    0x15: {"name": "Antifairy",           "slot": 0, "sheets": {0x8D, 0x90, 0x92}, "scope": "dungeon"},
    0x16: {"name": "Sahasrahla_Aginah",   "slot": 0, "sheets": {0xBE, 0xBF}, "alt_slot": (2, {0xBF}), "scope": "both"},
    0x17: {"name": "Hoarder",             "slot": 3, "sheets": {0x84, 0x88, 0x8C, 0xC9}, "scope": "ow"},
    0x18: {"name": "MiniMoldorm",         "slot": 0, "sheets": {0x92, 0x81}, "scope": "dungeon"},
    0x19: {"name": "Poe",                 "slot": 3, "sheets": {0x81, 0x88}, "scope": "both"},
    0x1A: {"name": "Smithy",              "slot": 2, "sheets": {0xBD, 0x8B}, "alt_slot": (0, {0xBE, 0xB2}), "scope": "both"},
    0x1C: {"name": "Statue",              "slot": 0, "sheets": {0x92, 0xA2}, "scope": "dungeon"},
    0x1D: {"name": "Darknut",             "slot": 3, "sheets": {0x8E}, "scope": "both"},
    0x1E: {"name": "CrystalSwitch",       "slot": 3, "sheets": {0xC5, 0xC6, 0xA4, 0xAE}, "scope": "dungeon"},
    0x1F: {"name": "SickKid",             "slot": 0, "sheets": {0xC4, 0xBD}, "scope": "dungeon"},
    0x20: {"name": "Sluggula",            "slot": 2, "sheets": {0x98}, "scope": "dungeon"},
    0x21: {"name": "WaterSwitch",         "slot": 3, "sheets": {0xC5, 0xC6}, "alt_slot": (0, {0x92}), "scope": "dungeon"},
    0x22: {"name": "Tingle",              "slot": 3, "sheets": {0xC9, 0xFB}, "scope": "both"},
    0x23: {"name": "RedBari",             "slot": 0, "sheets": {0x92}, "scope": "dungeon"},
    0x24: {"name": "BlueBari",            "slot": 0, "sheets": {0x92}, "scope": "dungeon"},
    0x25: {"name": "VillageDog",          "slot": 0, "sheets": {0x9E}, "scope": "both"},
    0x26: {"name": "HardhatBeetle",       "slot": 0, "sheets": {0x92}, "scope": "dungeon"},
    0x27: {"name": "Deadrock",            "slot": 3, "sheets": {0x83, 0x8E}, "scope": "both"},
    0x28: {"name": "DarkWorldHintNPC",    "slot": 0, "sheets": {0xBE, 0xC1, 0xC2, 0xC4}, "scope": "both"},
    0x29: {"name": "Adult",               "slot": 2, "sheets": {0xBD, 0xBF}, "alt_slot": (0, {0xC2}), "scope": "both"},
    0x2A: {"name": "SweepingLady",        "slot": 3, "sheets": {0xC3}, "scope": "both"},
    0x2B: {"name": "Hobo",                "slot": 2, "sheets": {0xC8, 0xBD, 0x8B}, "scope": "both"},
    0x2C: {"name": "Goriya",              "slot": 3, "sheets": {0xAB}, "scope": "both"},
    0x2D: {"name": "Unused_2D",           "slot": 0, "sheets": {0xB5}, "scope": "both"},
    # 0x2E GlaciaWitches handled dynamically via DYNAMIC_VRAM_SPRITES (Slot 2 $A0-$A7/$B0-$B7).
    0x2F: {"name": "SkyLoomi",            "slot": 1, "sheets": {0xF7}, "scope": "both"},
    0x31: {"name": "FortuneTeller",       "slot": 0, "sheets": {0xBE, 0xC3}, "scope": "dungeon"},
    0x32: {"name": "ArgueBros",           "slot": 0, "sheets": {0xC2, 0xBD}, "scope": "dungeon"},
    0x34: {"name": "RiverZora",           "slot": 3, "sheets": {0x84, 0x8C, 0xB7, 0xC9}, "scope": "both"},
    0x35: {"name": "Innkeeper",           "slot": 3, "sheets": {0xC3}, "scope": "dungeon"},
    0x36: {"name": "Witch",               "slot": 2, "sheets": {0xBF}, "scope": "both"},
    0x37: {"name": "Waterfall",           "slot": 3, "sheets": {0x83, 0x84, 0x8E, 0xB7, 0x81, 0xC9}, "scope": "both"},
    0x38: {"name": "EyeStatue",           "slot": 3, "sheets": {0xC5, 0xC6}, "alt_slot": (0, {0x92}), "scope": "dungeon"},
    0x39: {"name": "ZoraBaby",            "slot": 3, "sheets": {0xC5, 0xC6, 0xE7, 0xC9}, "alt_slot": (2, {0xA1, 0x95}), "scope": "both"},
    0x3A: {"name": "MagicBat",            "slot": 3, "sheets": {0x90, 0x83}, "scope": "dungeon"},
    0x3B: {"name": "BonkItem",            "slot": 0, "sheets": {0xC1, 0xBB}, "scope": "both"},
    0x3C: {"name": "KidInKak",            "slot": 3, "sheets": {0xC3}, "scope": "both"},
    0x3D: {"name": "OldSnitch",           "slot": 2, "sheets": {0xBD}, "scope": "both"},
    0x3E: {"name": "SkyWindTribe",        "slot": 2, "sheets": {0xF8}, "scope": "both"},
    0x3F: {"name": "TutorialGuard",       "slot": 1, "sheets": {0x80, 0xBC}, "scope": "both"},
    0x40: {"name": "LightningGate",       "slot": 3, "sheets": {0x90}, "scope": "dungeon"},
    # --- Soldiers: OoS overwrote sheet $80 with Skeleton Soldiers, so ONLY $BC is valid ---
    # (IntroPatrol exception on OW $23 phase 0 is handled explicitly in _check_sprite_rule.)
    0x41: {"name": "BlueSoldier",         "slot": 1, "sheets": {0xBC}, "scope": "both"},
    0x42: {"name": "GreenSoldier",        "slot": 1, "sheets": {0xBC}, "scope": "both"},
    0x43: {"name": "RedSpearSoldier",     "slot": 1, "sheets": {0xBC}, "scope": "both"},
    0x44: {"name": "BlueTrooper",         "slot": 1, "sheets": {0xBC}, "scope": "both"},
    0x45: {"name": "BlueSoldier_Fast",    "slot": 1, "sheets": {0xBC}, "scope": "both"},
    0x47: {"name": "GreenGrassArcher",    "slot": 1, "sheets": {0xBC}, "scope": "both"},
    0x48: {"name": "RedSpearKnight",      "slot": 1, "sheets": {0xBC}, "scope": "both"},
    0x49: {"name": "RedGrassSpear",       "slot": 1, "sheets": {0xBC}, "scope": "both"},
    0x4A: {"name": "RedBombKnight",       "slot": 1, "sheets": {0xBC}, "scope": "both"},
    0x4B: {"name": "Knight",              "slot": 1, "sheets": {0xBC}, "scope": "both"},
    # --- Desert / Palace / World Sprites ---
    0x4C: {"name": "Geldman",             "slot": 2, "sheets": {0x85}, "scope": "both"},
    0x4D: {"name": "Toppo",               "slot": 3, "sheets": {0x84, 0xC9}, "scope": "both"},
    0x4E: {"name": "Popo",                "slot": 1, "sheets": {0x9F, 0x93}, "scope": "dungeon"},
    0x4F: {"name": "Popo2",               "slot": 1, "sheets": {0x9F, 0x93}, "scope": "dungeon"},
    0x50: {"name": "Cannonball",          "slot": 2, "sheets": {0x9B, 0xA1}, "scope": "dungeon"},
    0x51: {"name": "ArmosStatue",         "slot": 3, "sheets": {0x83, 0x8E}, "scope": "both"},
    0x52: {"name": "Collectible",         "slot": 3, "sheets": {0x83, 0x84}, "scope": "both"},
    0x53: {"name": "ArmosKnight",         "slot": 3, "sheets": {0x90}, "scope": "dungeon"},
    0x54: {"name": "Lanmolas",            "slot": 2, "sheets": {0xA1}, "scope": "dungeon"},
    0x55: {"name": "FireBallZora",        "slot": 3, "sheets": {0x84, 0x87, 0x88, 0x8C, 0x8D, 0x8E, 0xB7, 0xC9}, "scope": "ow", "alt_slot": (2, {0x7F, 0x8B})},
    0x56: {"name": "WalkingZora",         "slot": 3, "sheets": {0x84, 0x87, 0x88, 0x8C, 0x8D, 0x8E, 0xB7, 0xC9}, "scope": "ow", "alt_slot": (2, {0x7F, 0x8B})},
    0x57: {"name": "DesertGaro_Statue",   "slot": 2, "sheets": {0x85}, "scope": "both"},
    0x58: {"name": "Crab",                "slot": 3, "sheets": {0x84, 0x8C, 0xB7, 0xC9}, "scope": "ow", "alt_slot": (2, {0x7F, 0x8B})},
    0x59: {"name": "LostWoodsBird",       "slot": 3, "sheets": {0xA9, 0xB5}, "scope": "both"},
    0x5A: {"name": "LostWoodsSquirrel",   "slot": 3, "sheets": {0xA9, 0xB5}, "scope": "both"},
    0x5B: {"name": "Spark_CW",            "slot": 2, "sheets": {0x95, 0x9A, 0x9B, 0xA1, 0xB0}, "alt_slot": (0, {0x92}), "scope": "dungeon"},
    0x5C: {"name": "Spark_CCW",           "slot": 2, "sheets": {0x95, 0x9A, 0x9B, 0xA1, 0xB0}, "alt_slot": (0, {0x92}), "scope": "dungeon"},
    0x5D: {"name": "Roller_Down",         "slot": 2, "sheets": {0x9A, 0x95}, "scope": "dungeon"},
    0x5E: {"name": "Roller_Up",           "slot": 2, "sheets": {0x9A, 0x95}, "scope": "dungeon"},
    0x5F: {"name": "Roller_Right",        "slot": 2, "sheets": {0x9A, 0x95}, "scope": "dungeon"},
    0x60: {"name": "Roller_Left",         "slot": 2, "sheets": {0x9A, 0x95}, "scope": "dungeon"},
    0x61: {"name": "Beamos",              "slot": 2, "sheets": {0x98, 0x9B, 0xA1, 0xA7}, "alt_slot": (0, {0x92, 0xA2}), "scope": "dungeon"},
    0x62: {"name": "MasterSword",         "slot": 2, "sheets": {0xAA, 0xA9}, "scope": "both"},
    0x65: {"name": "ArcheryGuy",          "slot": 0, "sheets": {0xBE, 0xBD}, "scope": "both"},
    # 0x66 StretchMushroom handled dynamically via DYNAMIC_VRAM_SPRITES (Slot 2 full $5800-$5BFF).
    0x67: {"name": "WallCannon_VRight",   "slot": 0, "sheets": {0xA2}, "scope": "dungeon"},
    0x68: {"name": "WallCannon_HTop",     "slot": 0, "sheets": {0xA2}, "scope": "dungeon"},
    0x69: {"name": "WallCannon_HBot",     "slot": 0, "sheets": {0xA2}, "scope": "dungeon"},
    0x6A: {"name": "BallNChain",          "slot": 2, "sheets": {0x86, 0x8F}, "scope": "both"},
    0x6B: {"name": "CannonTrooper",       "slot": 0, "sheets": {0xB9}, "scope": "both"},
    0x6D: {"name": "Rat",                 "slot": 2, "sheets": {0x8F, 0x9A}, "scope": "dungeon"},
    0x6E: {"name": "Snake",               "slot": 2, "sheets": {0x8F}, "scope": "dungeon"},
    0x6F: {"name": "Keese",               "slot": 2, "sheets": {0x8F, 0x9A}, "scope": "dungeon"},
    0x70: {"name": "HelmasaurFireball",   "slot": 2, "sheets": {0xAD}, "alt_slot": (3, {0xB1}), "scope": "dungeon"},
    0x71: {"name": "Leever",              "slot": 2, "sheets": {0x85, 0x8A, 0x8B, 0xA1}, "scope": "both"},
    0x72: {"name": "FairyPondTrigger",    "slot": 3, "sheets": {0xA9}, "alt_slot": (2, {0xAC}), "scope": "dungeon"},
    0x73: {"name": "Farore",              "slot": 2, "sheets": {0xC8}, "scope": "both"},
    0x74: {"name": "RunningMan",          "slot": 0, "sheets": {0xC2}, "scope": "both"},
    0x75: {"name": "BottleMerchant",      "slot": 0, "sheets": {0xAA, 0xBB, 0x9E}, "alt_slot": (2, {0xBD}), "scope": "ow"},
    0x76: {"name": "Impa_Zelda",          "slot": 0, "sheets": {0x88, 0xBB, 0xBE}, "scope": "both"},
    0x78: {"name": "SahasrahlasWife",     "slot": 0, "sheets": {0xBE, 0xC2}, "scope": "dungeon"},
    0x79: {"name": "Bee",                 "slot": 3, "sheets": {0xC9, 0x84}, "scope": "both"},
    0x7B: {"name": "KydrogNPC",           "slot": 3, "sheets": {0xB5}, "scope": "ow"},
    0x7C: {"name": "GreenStalfos",        "slot": 0, "sheets": {0x92}, "scope": "dungeon"},
    0x7D: {"name": "BigSpike",            "slot": 2, "sheets": {0x98, 0xA1}, "alt_slot": (0, {0x92}), "scope": "dungeon"},
    0x7E: {"name": "Firebar_CW",          "slot": 0, "sheets": {0x92}, "scope": "dungeon"},
    0x7F: {"name": "Firebar_CCW",         "slot": 0, "sheets": {0x92}, "scope": "dungeon"},
    0x80: {"name": "Firesnake",           "slot": 2, "sheets": {0x95, 0x98, 0x99, 0x9A, 0xA1, 0xA7}, "scope": "dungeon"},
    0x81: {"name": "WaterBug_Hover",      "slot": 2, "sheets": {0x95, 0x7F, 0x8B, 0x9F}, "alt_slot": (3, {0xC5, 0xC6, 0x84}), "scope": "both"},
    0x82: {"name": "FourBubbles",         "slot": 2, "sheets": {0x95, 0x7F, 0x8B}, "alt_slot": (3, {0xC5, 0xC6, 0x84}), "scope": "both"},
    0x83: {"name": "GreenEyegore",        "slot": 2, "sheets": {0xA1}, "scope": "dungeon"},
    0x84: {"name": "RedEyegore",          "slot": 2, "sheets": {0xA1}, "scope": "dungeon"},
    0x85: {"name": "YellowStalfos",       "slot": 2, "sheets": {0x9C}, "scope": "dungeon"},
    0x87: {"name": "KodongoFire",         "slot": 1, "sheets": {0x9E, 0x91}, "scope": "dungeon"},
    0x89: {"name": "MothulaBeam",         "slot": 1, "sheets": {0x9E, 0x91}, "scope": "dungeon"},
    0x8A: {"name": "SpikeBlock",          "slot": 2, "sheets": {0x8F, 0x95, 0x99, 0x9A, 0x9C}, "alt_slot": (3, {0xC5, 0xC6}), "scope": "dungeon"},
    0x8B: {"name": "Gibdo",               "slot": 2, "sheets": {0x98}, "scope": "dungeon"},
    0x8C: {"name": "Arrghus",             "slot": 2, "sheets": {0xAC}, "scope": "dungeon"},
    0x8D: {"name": "Arrghi",              "slot": 2, "sheets": {0xAC}, "scope": "dungeon"},
    0x8F: {"name": "Blob",                "slot": 1, "sheets": {0x93, 0x91, 0x9F, 0x80}, "scope": "dungeon"},
    0x90: {"name": "Wallmaster",          "slot": 2, "sheets": {0x96}, "scope": "dungeon"},
    0x91: {"name": "StalfosKnight",       "slot": 1, "sheets": {0x93}, "scope": "dungeon"},
    0x92: {"name": "KingHelmasaur",       "slot": 2, "sheets": {0xAD}, "alt_slot": (3, {0xB1}), "scope": "dungeon"},
    0x93: {"name": "Bumper",              "slot": 2, "sheets": {0x8F, 0x9A}, "scope": "dungeon"},
    0x94: {"name": "Pirogusu",            "slot": 2, "sheets": {0x95}, "scope": "dungeon"},
    0x95: {"name": "LaserEye_Left",       "slot": 3, "sheets": {0xC5, 0xC6}, "scope": "dungeon"},
    0x96: {"name": "LaserEye_Right",      "slot": 3, "sheets": {0xC5, 0xC6}, "scope": "dungeon"},
    0x97: {"name": "LaserEye_Top",        "slot": 3, "sheets": {0xC5, 0xC6}, "scope": "dungeon"},
    0x98: {"name": "LaserEye_Bot",        "slot": 3, "sheets": {0xC5, 0xC6}, "scope": "dungeon"},
    0x99: {"name": "Pengator",            "slot": 2, "sheets": {0x99}, "scope": "dungeon"},
    0x9A: {"name": "Kyameron",            "slot": 2, "sheets": {0x95}, "scope": "dungeon"},
    0x9B: {"name": "Wizzrobe",            "slot": 2, "sheets": {0x98, 0x9C}, "scope": "dungeon"},
    0x9D: {"name": "Babasu",              "slot": 2, "sheets": {0x95, 0x99}, "scope": "dungeon"},
    0x9E: {"name": "MakuTree",            "slot": 2, "sheets": {0xC8}, "scope": "both"},
    0x9F: {"name": "HauntedGroveRabbit",  "slot": 2, "sheets": {0xC1}, "scope": "both"},
    0xA0: {"name": "DekuScrubNPC",        "slot": 0, "sheets": {0xA6}, "scope": "both"},
    0xA1: {"name": "Freezor",             "slot": 2, "sheets": {0x99}, "scope": "dungeon"},
    0xA2: {"name": "Octoboss",            "slot": 0, "sheets": {0x89, 0xBB}, "scope": "both"},
    0xA3: {"name": "Minecart",            "slot": 1, "sheets": {0x82}, "scope": "both"},
    0xA4: {"name": "PolsVoice",           "slot": 1, "sheets": {0x82}, "scope": "both"},
    0xA5: {"name": "BlueZazak",           "slot": 2, "sheets": {0x9B}, "scope": "dungeon"},
    0xA6: {"name": "RedZazak",            "slot": 2, "sheets": {0x9B}, "scope": "dungeon"},
    0xA7: {"name": "Stalfos",             "slot": 0, "sheets": {0x92}, "scope": "dungeon"},
    0xA8: {"name": "AntiKirby",           "slot": 0, "sheets": {0xB2}, "scope": "both"},
    0xAA: {"name": "Pikit",               "slot": 3, "sheets": {0x8E}, "scope": "both"},
    0xAE: {"name": "SeaUrchin",           "slot": 3, "sheets": {0x84, 0x8C, 0xB7, 0xC9}, "scope": "both"},
    0xAF: {"name": "Mineswitch",          "slot": 1, "sheets": {0x82}, "scope": "dungeon"},
    0xB0: {"name": "SwitchTrack",         "slot": 1, "sheets": {0x82}, "scope": "dungeon"},
    0xB1: {"name": "Puffstool",           "slot": 3, "sheets": {0xAE, 0xC3}, "scope": "both"},
    0xB2: {"name": "WindmillGuy",         "slot": 3, "sheets": {0xAB}, "scope": "dungeon"},
    0xB5: {"name": "BombShopGuy",         "slot": 1, "sheets": {0xC0}, "alt_slot": (2, {0xBD}), "scope": "dungeon"},
    0xB8: {"name": "SeaZora_ZoraPrincess", "slot": 3, "sheets": {0xC9, 0xE7, 0xB7}, "scope": "both"},
    0xB9: {"name": "Bully_PinkBall",      "slot": 2, "sheets": {0x8A}, "alt_slot": (3, {0x87, 0x88}), "scope": "ow"},
    0xBA: {"name": "Whirlpool",           "slot": 3, "sheets": {0xB7, 0x84, 0x88}, "scope": "both"},
    0xBB: {"name": "Shopkeeper",          "slot": 1, "sheets": {0xC0, 0x91}, "alt_slot": (3, {0xC3, 0xCD}), "scope": "dungeon"},
    0xBC: {"name": "Drunkard",            "slot": 2, "sheets": {0xBD}, "alt_slot": (0, {0xC2}), "scope": "dungeon"},
    0xBD: {"name": "Vitreous",            "slot": 3, "sheets": {0xAF}, "scope": "dungeon"},
    0xBE: {"name": "VitreousEye",         "slot": 3, "sheets": {0xAF}, "scope": "dungeon"},
    0xBF: {"name": "Lightning",           "slot": 3, "sheets": {0xAF}, "scope": "dungeon"},
    0xC0: {"name": "Catfish",             "slot": 2, "sheets": {0xAB}, "scope": "ow"},
    0xC4: {"name": "Thief",               "slot": 0, "sheets": {0x81}, "scope": "both"},
    0xC7: {"name": "Pokey",               "slot": 2, "sheets": {0x9A}, "scope": "dungeon"},
    0xC8: {"name": "GreatFairy",          "slot": 2, "sheets": {0xAC, 0xA9}, "scope": "both"},
    0xC9: {"name": "Tektite",             "slot": 3, "sheets": {0x83, 0x8E, 0xC9}, "scope": "ow"},
    0xCA: {"name": "ChainChomp",          "slot": 2, "sheets": {0x9A}, "scope": "dungeon"},
    0xCC: {"name": "Booki",               "slot": 0, "sheets": {0xB0}, "scope": "both"},
    0xCD: {"name": "ThunderGhost",        "slot": 0, "sheets": {0xAF, 0xB0}, "scope": "both"},
    0xD0: {"name": "Lynel",               "slot": 3, "sheets": {0x87, 0x88}, "scope": "ow"},
    0xD7: {"name": "Vasu",                "slot": 0, "sheets": {0xC4}, "alt_slot": (2, {0xB5}), "scope": "dungeon"},
    0xE6: {"name": "StolenShield",        "slot": 1, "sheets": {0x81, 0x91}, "scope": "both"},
    0xE8: {"name": "MaskSalesman",        "slot": 2, "sheets": {0xC1}, "scope": "both"},
    0xE9: {"name": "MagicShopAssistant",  "slot": 3, "sheets": {0xCD}, "alt_slot": (2, {0xBD}), "scope": "dungeon"},
    0xED: {"name": "SomariaPlatform",     "slot": 3, "sheets": {0xC5, 0xC6}, "scope": "dungeon"},
    0xEE: {"name": "CastleMantle",        "slot": 2, "sheets": {0xB5}, "scope": "dungeon"},
    0xEF: {"name": "Poltergeist",         "slot": 0, "sheets": {0x8D}, "scope": "dungeon"},
    0xF0: {"name": "Mermaid_Maple",       "slot": 0, "sheets": {0xB2, 0xB0, 0xC1}, "scope": "both"},
    0xF2: {"name": "Goron",               "slot": 2, "sheets": {0x85, 0x8A, 0x8B}, "scope": "both"},
}


def load_custom_3bpp_sprite_sheets_by_world(root: Path = ROOT) -> dict[int, set[int]]:
    """Load OOSG per-world ($DF-$FE) custom 3bpp sprite sheet IDs from source_sprite_sheets.json."""
    by_world: dict[int, set[int]] = {
        w: set(s) for w, s in DEFAULT_CUSTOM_3BPP_SPRITE_SHEETS_BY_WORLD.items()
    }
    manifest = root / "Data" / "graphics" / "source_sprite_sheets.json"
    if manifest.exists():
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            parsed: dict[int, set[int]] = {0: set(), 1: set(), 2: set(), 3: set()}
            for entry in data.get("sheets", []):
                g = entry.get("global_sheet")
                src = entry.get("source", "")
                if not g or not src.startswith(CUSTOM_3BPP_SPRITE_SOURCE_PREFIXES):
                    continue
                gid = int(str(g), 0)
                worlds = entry.get("worlds")
                if isinstance(worlds, list) and worlds:
                    for w in worlds:
                        if isinstance(w, int) and w in parsed:
                            parsed[w].add(gid)
                else:
                    for w in parsed:
                        parsed[w].add(gid)
            return parsed
        except Exception:
            pass
    return by_world


def load_custom_3bpp_sprite_sheets(root: Path = ROOT) -> set[int]:
    """Load union of extended ($DF-$FE) custom 3bpp sprite sheet IDs across all worlds."""
    by_world = load_custom_3bpp_sprite_sheets_by_world(root)
    return set().union(*by_world.values())


def load_custom_3bpp_sprite_sheet_worlds(root: Path = ROOT) -> dict[int, set[int]]:
    """Load allowed OOSG v1 world IDs (0=LW, 1=DW, 2=Special, 3=Dungeon) per $DF-$FE sprite sheet."""
    by_world = load_custom_3bpp_sprite_sheets_by_world(root)
    worlds: dict[int, set[int]] = {}
    for w, sids in by_world.items():
        for sid in sids:
            worlds.setdefault(sid, set()).add(w)
    return worlds


def load_custom_sprite_names(root: Path = ROOT) -> dict[int, str]:
    out: dict[int, str] = {}
    csv_path = root / "Sprites" / "registry.csv"
    if not csv_path.exists():
        return out
    with csv_path.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                sid = int(row["id"].lstrip("$"), 16)
            except Exception:
                continue
            out.setdefault(sid, row["name"])
    return out


def decode_sprite_blockset(rom: bytes, blockset_id: int) -> list[int]:
    off = SPRITE_BLOCKSET_PC + blockset_id * 4
    if off + 4 > len(rom):
        return [0, 0, 0, 0]
    raw = rom[off:off + 4]
    return [(b + 0x73) if b != 0 else 0 for b in raw]


def _decode_oosg_header(rom: bytes) -> dict[str, Any] | None:
    if len(rom) < OOSG_META_PC + 32 or rom[OOSG_META_PC:OOSG_META_PC + 4] != b"OOSG":
        return None
    version = ctp.read_u16(rom, OOSG_META_PC + 4)
    win_base = rom[OOSG_META_PC + 6]
    win_count = rom[OOSG_META_PC + 7]
    world_count = rom[OOSG_META_PC + 8]
    stride = ctp.read_u16(rom, OOSG_META_PC + 10)
    wb_snes = rom[OOSG_META_PC + 12] | (rom[OOSG_META_PC + 13] << 8) | (rom[OOSG_META_PC + 14] << 16)
    wb_pc = ctp.snes_to_pc(wb_snes) if wb_snes else -1
    if wb_pc < 0 or wb_pc + stride * 3 > len(rom):
        wb_pc = -1
    return {
        "version": version,
        "window_base": win_base,
        "window_count": win_count,
        "world_count": world_count,
        "stride": stride,
        "window_bank_pc": wb_pc,
    }


def _world_id_for_ow(map_id: int) -> int:
    if map_id < 0x40:
        return 0
    if map_id < 0x80:
        return 1
    return 2


def _check_sheet_format(
    sheets: list[int],
    custom_spr_sheets: set[int],
    world_id: int | None = None,
    sheet_worlds: dict[int, set[int]] | None = None,
    oosg_info: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    bad: list[dict[str, Any]] = []
    for slot, sid in enumerate(sheets):
        if sid == 0:
            continue
        if sid in INVALID_2BPP_SHEETS:
            bad.append({"slot": slot, "sheet": f"0x{sid:02X}", "reason": "2bpp_font_hud_sheet_in_sprite_slot"})
        elif sid >= 0xDF:
            if sid not in custom_spr_sheets:
                bad.append({"slot": slot, "sheet": f"0x{sid:02X}", "reason": "3bpp_bg_or_unmapped_sheet_in_sprite_slot"})
                continue
            if world_id is not None and sheet_worlds is not None:
                allowed_w = sheet_worlds.get(sid)
                if allowed_w is not None and world_id not in allowed_w:
                    bad.append({
                        "slot": slot,
                        "sheet": f"0x{sid:02X}",
                        "reason": f"3bpp_sheet_wrong_world_{world_id}",
                    })
                    continue
            if oosg_info is not None and world_id is not None and oosg_info["window_bank_pc"] >= 0:
                base = oosg_info["window_base"]
                cnt = oosg_info["window_count"]
                if base <= sid < base + cnt and 0 <= world_id < oosg_info["world_count"]:
                    idx = world_id * cnt + (sid - base)
                    if idx < oosg_info["stride"] and rom_byte_zero(oosg_info, idx):
                        bad.append({
                            "slot": slot,
                            "sheet": f"0x{sid:02X}",
                            "reason": f"oosg_window_unallocated_world_{world_id}",
                        })
    return bad


def rom_byte_zero(oosg_info: dict[str, Any], idx: int) -> bool:
    # Populated dynamically when OOSG window bank bytes are attached.
    bank_bytes = oosg_info.get("bank_bytes")
    if bank_bytes is None or idx >= len(bank_bytes):
        return False
    return bank_bytes[idx] == 0


def _make_mismatch(
    sid: int,
    label: str,
    slot: int,
    allowed: set[int],
    sheets: list[int],
) -> dict[str, Any]:
    return {
        "sprite_id": f"0x{sid:02X}",
        "sprite_name": label,
        "required_slot": slot,
        "loaded_sheet": f"0x{sheets[slot]:02X}",
        "expected_sheets": [f"0x{x:02X}" for x in sorted(allowed)],
        "all_loaded_sheets": [f"0x{x:02X}" for x in sheets],
    }


def _resolve_sprite_requirement(
    sid: int,
    scope: str,
    context_id: int = -1,
    phase: int = -1,
    spr_gfx: int = -1,
    sheets: list[int] | None = None,
    contracts: dict[str, Any] | None = None,
) -> tuple[str, int, set[int], tuple[int, set[int]] | None] | None:
    """Return (label, primary_slot, allowed_sheets, alt_slot) or None if Page-0/dynamic."""
    if sid in PAGE0_INDEPENDENT_SPRITES:
        return None
    if sid in DYNAMIC_VRAM_SPRITES:
        return None

    # --- Context-sensitive / World-variant Oracle sprites ---
    if sid == 0x05 and scope == "dungeon" and context_id == 0x005B:
        # Giant Helmet ChuChu miniboss ($05 sub $01) uploads its own Slots 2-3 via Graphics_Transfer.
        return None

    if sid == 0x0A:
        if scope == "ow" and context_id == 0x0E:
            return ("KaeporaGaebora", 2, {0xAA}, None)
        if scope == "ow" and context_id == 0x40 and spr_gfx == 0x18:
            # EonOwl_ArrivalSheet overrides Slot 0 (0x89 -> 0xB5) when Area $40 loads SS $18.
            return ("EonOwl_ArrivalSheet", 0, {0xB5}, None)
        return ("EonOwl", 3, {0xB5}, None)

    if sid == 0x14 and scope == "ow":
        if 0x40 <= context_id < 0x80:
            return ("EonScrub", 0, {0x89}, None)
        return ("BusinessScrub", 2, {0xB8}, None)

    if sid == 0x25 and scope == "ow":
        if 0x40 <= context_id < 0x80:
            return ("EonDog", 3, {0x8C}, None)
        return ("VillageDog", 0, {0x9E}, None)

    if sid == 0x42 and scope == "ow" and context_id == 0x23 and phase == 0:
        # IntroPatrol in Kalyxo Castle / Courtyard Phase 0 intentionally uses Skeleton Patrol ($80).
        return ("IntroPatrol", 1, {0x80, 0xBC}, None)

    if sid == 0x52 and scope == "ow":
        if context_id == 0x58:
            # Sprite_SwordShield_Draw draws $EC/$EF/$FC/$FF from Sheet 0x8E (OW $58 SS 0x13 Slot 3).
            return ("Collectible_SwordShield", 3, {0x8E}, None)
        if context_id in {0x5E, 0xB0, 0xB1, 0xB8, 0xB9}:
            return ("Collectible_RockSirloin", 2, {0x8A, 0x8B}, None)
        return ("Collectible_Pineapple", 3, {0x84}, None)

    if sid == 0x9E:
        gm_area = contracts.get("girl_maku_area", 0x5A)
        if scope == "ow" and context_id in {gm_area, 0x80}:
            # OW !GirlMakuArea ($5A) runs GirlMaku_Draw via GirlMaku DMA; SW $80 MakuTree uses BG map geometry.
            return None

    if sid == 0x07:
        if scope == "ow" and context_id == 0x00:
            return None  # Wayward Elder uses WaywardNpc NMI Slot 1
        if sheets is not None and sheets[2] != 0xBD:
            return None  # Non-ranch BeanVendor/Flower runs MagicBean dynamic NMI

    if sid == 0xB8:
        if scope == "ow":
            if context_id in _get_sea_zora_cast_ow_areas(contracts):
                return None  # SeaZoraCast streams custom 4bpp GFX into Slot 1 ($5400-$57FF) via NMI
            if 0x40 <= context_id < 0x80:
                return ("EonZora", 1, {0xCA}, None)
        if scope == "dungeon" and context_id == 0x0046:
            return ("D4Warden_ZoraProtector", 3, {0xE2}, None)
        return ("SeaZora_ZoraPrincess", 3, {0xC9, 0xE7, 0xB7}, None)

    if sid == 0xF0 and scope == "dungeon":
        if context_id == 0x000F:
            return ("Maple", 0, {0xC4}, None)
        if context_id == 0x0107:
            return ("Librarian", 0, {0xC1}, None)

    if sid == 0xBB and scope == "dungeon" and context_id in {0x011E, 0x0124, 0x0125}:
        # SpritePrep_Shopkeeper routes $011E/$0124/$0125 to NiceThief (SpriteDraw_Thief, Slot 0 $81).
        return ("Shopkeeper_NiceThief", 0, {0x81}, None)

    if sid == 0xA8 and scope == "dungeon":
        if context_id == 0x00A8 and spr_gfx == 0x4A:
            return ("AntiKirby", 3, {0xB2}, (0, {0xB2}))
        if context_id == 0x00A9 and spr_gfx == 0x4A:
            return ("AntiKirby", 1, {0xB2}, (0, {0xB2}))

    if sid == 0xF2 and scope == "ow" and context_id in {0x4D, 0x55}:
        # Eon Gorons include GoronCast / PunchingGoron subtypes as well as Slot 2 Goron.
        return ("Goron", 2, {0x85, 0x8A, 0x8B}, None)

    rule = SPRITE_SHEET_RULES.get(sid)
    if rule is None:
        return ("UNMAPPED", -1, set(), None)
    if rule["scope"] != "both" and rule["scope"] != scope:
        # Cross-scope fallback still enforces the same OAM slot contract if placed there.
        pass
    return (rule["name"], rule["slot"], rule["sheets"], rule.get("alt_slot"))


def _check_sprite_rule(
    sid: int,
    sheets: list[int],
    scope: str,
    context_id: int = -1,
    phase: int = -1,
    spr_gfx: int = -1,
    *,
    effective_sheets: list[int] | None = None,
    contracts: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    resolved = _resolve_sprite_requirement(sid, scope, context_id, phase, spr_gfx, sheets, contracts)
    if resolved is None:
        return None
    label, slot, allowed, alt = resolved
    if slot < 0:
        return None
    active = effective_sheets if effective_sheets is not None else sheets
    if active[slot] in allowed:
        return None
    if alt is not None:
        alt_slot, alt_allowed = alt
        if active[alt_slot] in alt_allowed:
            return None
    return _make_mismatch(sid, label, slot, allowed, active)


def _sprite_consumed_slots_and_tiles(
    sid: int,
    sheets: list[int],
    scope: str,
    context_id: int,
    phase: int,
    spr_gfx: int,
    contracts: dict[str, Any] | None = None,
) -> list[tuple[str, int, set[int], set[int] | None]]:
    """Return list of (label, slot_idx, allowed_sheets, specific_tiles_or_None) read by sid."""
    if sid in PAGE0_INDEPENDENT_SPRITES or sid in DYNAMIC_VRAM_SPRITES:
        return []
    resolved = _resolve_sprite_requirement(sid, scope, context_id, phase, spr_gfx, sheets, contracts)
    if resolved is None:
        return []
    label, slot, allowed, alt = resolved
    if slot < 0:
        return []
    # Check if alt_slot is currently satisfied in static sheets instead of primary
    if sheets[slot] not in allowed and alt is not None and sheets[alt[0]] in alt[1]:
        return [(label, alt[0], alt[1], _specific_tiles_for_sprite(sid, alt[0], scope, context_id, spr_gfx))]
    tiles = _specific_tiles_for_sprite(sid, slot, scope, context_id, spr_gfx)
    return [(label, slot, allowed, tiles)]


def _specific_tiles_for_sprite(sid: int, slot: int, scope: str, context_id: int, spr_gfx: int) -> set[int] | None:
    """Return exact Page 1 tile numbers for sprites whose OAM table is known, else None (whole slot)."""
    # SpriteDraw_Roller ($05:8EA1). The moving bar is perpendicular to
    # its travel. Each 16x16 OAM entry reads chr, +1, +$10 and +$11.
    if slot == 2 and sid in (0x5D, 0x5E):
        return {0x88, 0x89, 0x8A, 0x98, 0x99, 0x9A}
    if slot == 2 and sid in (0x5F, 0x60):
        return {0x8E, 0x8F, 0x9E, 0x9F, 0xAE, 0xAF}
    if sid == 0x0A and slot == 3:
        # EonOwl standing ($C2/$D2) and flight ($C3/$C4/$D3/$D4, $C7/$C8/$D7/$D8, $C9/$CA/$D9/$DA).
        return {0xC2, 0xD2, 0xC3, 0xC4, 0xD3, 0xD4, 0xC7, 0xC8, 0xD7, 0xD8, 0xC9, 0xCA, 0xD9, 0xDA}
    if sid == 0x14 and slot == 2:
        return {0x84, 0x94, 0xA6, 0xB4, 0xB5}
    if sid == 0x7B and slot == 3:
        return {0xC8, 0xC9, 0xCA, 0xCB, 0xCC, 0xCD, 0xCE, 0xCF, 0xD8, 0xD9, 0xDA, 0xDB, 0xDC, 0xDD, 0xDE, 0xDF, 0xE8, 0xEA, 0xEC, 0xEE, 0xF8, 0xFA, 0xFC, 0xFE}
    if sid == 0x1D and slot == 3:
        # Darknut (.chr in Sprites/Enemies/darknut.asm): 16x16 $E0/$E2/$E4/$E6/$E8 + 8x8 $EF/$FF
        return {
            0xE0, 0xE1, 0xE2, 0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8, 0xE9, 0xEF,
            0xF0, 0xF1, 0xF2, 0xF3, 0xF4, 0xF5, 0xF6, 0xF7, 0xF8, 0xF9, 0xFF,
        }
    if sid == 0x73 and slot == 2:
        return {0xA8, 0xA9, 0xAA, 0xAB, 0xB8, 0xB9, 0xBA, 0xBB}
    return None


def _parse_hex_tokens(line: str) -> list[int]:
    return [int(m, 16) for m in re.findall(r"\$([0-9A-Fa-f]{2,4})", line)]


_DEFAULT_SEA_ZORA_CAST_OW_AREAS = frozenset({0xA6})
_CACHED_SEA_ZORA_CAST_OW_AREAS: set[int] | None = None


def _parse_sea_zora_cast_ow_areas(root: Path = ROOT) -> set[int]:
    """Parse active area IDs from SeaZoraCast_OwAreaTable in Sprites/NPCs/sea_zora_cast.asm."""
    szc_path = root / "Sprites" / "NPCs" / "sea_zora_cast.asm"
    if szc_path.exists():
        txt = szc_path.read_text(encoding="utf-8", errors="ignore")
        m_tbl = re.search(
            r"SeaZoraCast_OwAreaTable:(.*?)SeaZoraCast_OwAreaTableEnd:",
            txt,
            re.S,
        )
        if m_tbl:
            areas = {
                int(m.group(1), 16)
                for m in re.finditer(
                    r"db\s+\$([0-9A-Fa-f]{2}),\s*!Sub_SeaZora_",
                    m_tbl.group(1),
                )
            }
            if areas:
                return areas
    return set(_DEFAULT_SEA_ZORA_CAST_OW_AREAS)


def _get_sea_zora_cast_ow_areas(contracts: dict[str, Any] | None = None) -> set[int]:
    global _CACHED_SEA_ZORA_CAST_OW_AREAS
    if contracts is not None and "sea_zora_cast_ow_areas" in contracts:
        return contracts["sea_zora_cast_ow_areas"]
    if _CACHED_SEA_ZORA_CAST_OW_AREAS is None:
        _CACHED_SEA_ZORA_CAST_OW_AREAS = _parse_sea_zora_cast_ow_areas(ROOT)
    return _CACHED_SEA_ZORA_CAST_OW_AREAS


def parse_runtime_vram_contracts(root: Path = ROOT) -> dict[str, Any]:
    """Parse runtime VRAM / sheet override specs directly from ASM files (with safe fallback)."""
    contracts: dict[str, Any] = {
        "girl_maku_area": 0x5A,
        "girl_maku_vram": [0x5000, 0x5200, 0x5C00, 0x5CC0, 0x5D00, 0x5DC0],
        "girl_maku_slots": {0, 1, 2, 3},
        "kydrog_stalfos_slots": [(0, 0xBB), (3, 0x80)],
        # Glade ambush: Kydrog draws from Slot 1 sheet $43 (global $B6) via
        # KydrogBossSheet43_Draw; KydrogAmbush_ClearAnimals removes $59/$5A first.
        "kydrog_ambush_area": 0x80,
        "kydrog_ambush_draw": (1, 0xB6),
        "kydrog_ambush_cleared": {0x59, 0x5A},
        "eon_owl_arrival": {"area": 0x40, "spriteset": 0x18, "slot": 0, "sheet": 0xB5},
        "wolfos_slots": {2, 3},
        "korok_slots": {0, 1, 2},
        "sea_zora_cast_ow_areas": _parse_sea_zora_cast_ow_areas(root),
    }

    sym_path = root / "Core" / "symbols.asm"
    if sym_path.exists():
        m_gm_area = re.search(r"!GirlMakuArea\s*=\s*\$([0-9A-Fa-f]{2})", sym_path.read_text(encoding="utf-8", errors="ignore"))
        if m_gm_area:
            contracts["girl_maku_area"] = int(m_gm_area.group(1), 16)

    gm_path = root / "Overworld" / "girl_maku_gfx.asm"
    if gm_path.exists():
        txt = gm_path.read_text(encoding="utf-8", errors="ignore")
        addrs: list[int] = []
        slots: set[int] = set()
        for m in re.finditer(r"%ApplyGraphicsSpan\([^,]+,\s*\$([0-9A-Fa-f]{4}),\s*\$([0-9A-Fa-f]{4})\)", txt):
            dest = int(m.group(1), 16)
            byte_len = int(m.group(2), 16)
            word_end = dest + (byte_len // 2)
            addrs.append(dest)
            for sl in range(4):
                sl_start, sl_end = 0x5000 + sl * 0x400, 0x5400 + sl * 0x400
                if dest < sl_end and word_end > sl_start:
                    slots.add(sl)
        if addrs:
            contracts["girl_maku_vram"] = addrs
            contracts["girl_maku_slots"] = slots

    ky_path = root / "Sprites" / "Bosses" / "kydrog.asm"
    if ky_path.exists():
        txt = ky_path.read_text(encoding="utf-8", errors="ignore")
        m = re.search(
            r"KydrogAmbush_LoadStalfosArt:.*?db\s+\$([0-9A-Fa-f]{2}),\s*\$([0-9A-Fa-f]{2}).*?db\s+\$([0-9A-Fa-f]{2}),\s*\$([0-9A-Fa-f]{2})",
            txt,
            re.S,
        )
        if m:
            sh0, sh3 = int(m.group(1), 16) + 0x73, int(m.group(2), 16) + 0x73
            v0 = ((int(m.group(3), 16) << 8) - 0x5000) >> 10
            v3 = ((int(m.group(4), 16) << 8) - 0x5000) >> 10
            contracts["kydrog_stalfos_slots"] = [(v0, sh0), (v3, sh3)]
        m_area = re.search(
            r"\$8A\s*:\s*CMP\.b\s+#\$([0-9A-Fa-f]{2})\s*:\s*BNE\s+\.not_glade", txt
        )
        if m_area:
            contracts["kydrog_ambush_area"] = int(m_area.group(1), 16)
        m_draw = re.search(r"^KydrogBossSheet([0-9A-Fa-f]{2})_Draw:", txt, re.M)
        if m_draw:
            raw = int(m_draw.group(1), 16)
            m_slot = re.search(r"Kydrog switches to Slot (\d) \(\$" + m_draw.group(1), txt)
            d_slot = int(m_slot.group(1)) if m_slot else contracts["kydrog_ambush_draw"][0]
            contracts["kydrog_ambush_draw"] = (d_slot, raw + 0x73)
        # Sprites removed before the art swap only count when ClearAnimals runs first.
        cleared: set[int] = set()
        m_clear = re.search(r"^KydrogAmbush_ClearAnimals:\s*\{(.*?)^\}", txt, re.S | re.M)
        i_clear = txt.find("JSR KydrogAmbush_ClearAnimals")
        i_load = txt.find("JSR KydrogAmbush_LoadStalfosArt")
        if m_clear and 0 <= i_clear < i_load:
            cleared = {
                int(x, 16)
                # A comparison that hides a sprite leaves its state active.
                for x in re.findall(
                    r"CMP\.b\s+#\$([0-9A-Fa-f]{2})\s*:\s*"
                    r"(?:BEQ\s+\.clear\b|BNE\s+\.next\s+\.clear\s+STZ\.w\s+SprState)",
                    m_clear.group(1),
                )
            }
        contracts["kydrog_ambush_cleared"] = cleared

    wf_path = root / "Sprites" / "Bosses" / "wolfos.asm"
    if wf_path.exists():
        txt = wf_path.read_text(encoding="utf-8", errors="ignore")
        if "$5800" in txt and "$5FFF" in txt:
            contracts["wolfos_slots"] = {2, 3}

    eo_path = root / "Sprites" / "NPCs" / "eon_owl.asm"
    if eo_path.exists():
        txt = eo_path.read_text(encoding="utf-8", errors="ignore")
        m_ss = re.search(r"EonOwl_ArrivalSheet:.*?\$0AA3\s*:\s*CMP\.b\s+#\$([0-9A-Fa-f]{2}).*?\$8A\s*:\s*CMP\.b\s+#\$([0-9A-Fa-f]{2}).*?LDY\.b\s+#\$([0-9A-Fa-f]{2})", txt, re.S)
        if m_ss:
            contracts["eon_owl_arrival"] = {
                "area": int(m_ss.group(2), 16),
                "spriteset": int(m_ss.group(1), 16),
                "slot": 0,
                "sheet": int(m_ss.group(3), 16) + 0x73,
            }

    return contracts


def _compute_effective_sheets(
    sheets: list[int],
    scope: str,
    context_id: int,
    spr_gfx: int,
    spr_ids: set[int],
    contracts: dict[str, Any],
) -> list[int]:
    """Compute effective Slot 0..3 sheets after non-destructive load-time overrides (e.g. EonOwl_ArrivalSheet)."""
    eff = list(sheets)
    arr = contracts["eon_owl_arrival"]
    if scope == "ow" and context_id == arr["area"] and spr_gfx == arr["spriteset"] and 0x0A in spr_ids:
        eff[arr["slot"]] = arr["sheet"]
    # D6 Goron Mines AntiKirby ($B2) slot-isolated overrides (Core/part00.asm + Dungeons/d3_prison_blade.asm):
    # $00A8 loads $B2 into unused Slot 3; $00A9 loads $B2 into unused Slot 1 (preserving Slot 0 $A2 for Debirando/Leever).
    if scope == "dungeon" and spr_gfx == 0x4A:
        if context_id == 0x00A8 and eff[3] == 0xC5:
            eff[3] = 0xB2
        elif context_id == 0x00A9 and eff[1] == 0x82:
            eff[1] = 0xB2
    # D4 Zora Temple $0131 (Sprites/NPCs/dream_power.asm): Slot 2 ($95 -> $8F) for Rat ($6D) + Keese ($6F)
    # while preserving Slot 0 ($92 BlueBari) and Slot 3 ($C6 CrystalSwitch).
    if scope == "dungeon" and context_id == 0x0131 and spr_gfx == 0x51:
        eff[2] = 0x8F
    return eff


def _detect_runtime_vram_collisions(
    spr_list: list[tuple[int, int, int]],
    sheets: list[int],
    scope: str,
    context_id: int,
    phase: int,
    spr_gfx: int,
    contracts: dict[str, Any],
) -> list[dict[str, Any]]:
    """Detect mid-scene Slot 0..3 VRAM / sheet collisions against co-present sprites."""
    spr_ids = {s[2] for s in spr_list}
    eff_sheets = _compute_effective_sheets(sheets, scope, context_id, spr_gfx, spr_ids, contracts)
    writers: list[dict[str, Any]] = []

    # 1. Overworld !GirlMakuArea ($5A): GirlMaku_BlankedGraphics / GirlMaku_ScrollSprites
    gm_area = contracts.get("girl_maku_area", 0x5A)
    if scope == "ow" and context_id == gm_area:
        writers.append({
            "writer": "GirlMaku_BlankedGraphics/ScrollSprites (Overworld/girl_maku_gfx.asm)",
            "trigger_sprite": "0x9E" if 0x9E in spr_ids else f"area_hook_0x{gm_area:02X}",
            "slots": {sl: None for sl in contracts["girl_maku_slots"]},
            "tiles": None,
            "targets": [f"0x{x:04X}" for x in contracts["girl_maku_vram"]],
            "self_exempt": {0x9E},
        })

    # 2. SW $80 glade ambush (0x7B KydrogNPC): KydrogAmbush_LoadStalfosArt
    if scope == "ow" and 0x7B in spr_ids and context_id == contracts.get("kydrog_ambush_area", 0x80):
        k_slots = {sl: sh for sl, sh in contracts["kydrog_stalfos_slots"]}
        d_slot, d_sheet = contracts.get("kydrog_ambush_draw", (1, 0xB6))
        writers.append({
            "writer": "KydrogAmbush_LoadStalfosArt (Sprites/Bosses/kydrog.asm)",
            "trigger_sprite": "0x7B",
            "slots": k_slots,
            "tiles": None,
            "targets": [f"${0x5000 + sl * 0x400:04X}->0x{sh:02X}" for sl, sh in contracts["kydrog_stalfos_slots"]],
            # KydrogAmbush_ClearAnimals removes these before the swap.
            "self_exempt": set(contracts.get("kydrog_ambush_cleared", set())),
            # During the ambush Kydrog draws from KydrogBossSheet43_Draw, not his Slot 3 NPC art;
            # that sheet must be loaded and must survive the swap.
            "reader_overrides": {0x7B: [("KydrogNPC_AmbushSheet", d_slot, {d_sheet}, None)]},
        })

    # 3. OW $40 ss=$18: EonOwl_ArrivalSheet overrides Slot 0 (0x89 -> 0xB5)
    arr = contracts["eon_owl_arrival"]
    if scope == "ow" and context_id == arr["area"] and spr_gfx == arr["spriteset"] and 0x0A in spr_ids:
        writers.append({
            "writer": "EonOwl_ArrivalSheet (Sprites/NPCs/eon_owl.asm)",
            "trigger_sprite": "0x0A",
            "slots": {arr["slot"]: arr["sheet"]},
            "tiles": None,
            "targets": [f"Slot{arr['slot']}->0x{arr['sheet']:02X}"],
            "self_exempt": {0x0A},
        })

    # 4. Wolfos_ApplyGraphics ($5800..$5FFF Slots 2 & 3)
    if 0xA9 in spr_ids:
        writers.append({
            "writer": "Wolfos_ApplyGraphics (Sprites/Bosses/wolfos.asm)",
            "trigger_sprite": "0xA9",
            "slots": {sl: -1 for sl in contracts["wolfos_slots"]},
            "tiles": None,
            "targets": ["$5800-$5FFF (Slots 2 & 3)"],
            "self_exempt": {0xA9},
        })

    # 5. ApplyKorokSpriteSheets ($5000-$5BFF Slots 0, 1, 2 on OW $81 or 0xF1 Korok)
    if (scope == "ow" and context_id == 0x81) or 0xF1 in spr_ids:
        writers.append({
            "writer": "ApplyKorokSpriteSheets (Overworld/custom_gfx.asm)",
            "trigger_sprite": "0xF1" if 0xF1 in spr_ids else "area_hook_0x81",
            "slots": {sl: -1 for sl in contracts["korok_slots"]},
            "tiles": None,
            "targets": ["$5000-$5BFF (Slots 0..2)"],
            "self_exempt": {0xF1},
        })

    # 5b. SeaZoraCast Slot 1 ($5400-$57FF) NMI uploader on listed OW areas
    if (
        scope == "ow"
        and context_id in _get_sea_zora_cast_ow_areas(contracts)
        and 0xB8 in spr_ids
    ):
        writers.append({
            "writer": "SeaZoraCast_EnsureVram (Sprites/NPCs/sea_zora_cast.asm)",
            "trigger_sprite": "0xB8",
            "slots": {1: -1},
            "tiles": None,
            "targets": ["$5400-$57FF (Slot 1)"],
            "self_exempt": {0xB8},
        })

    # 6. Staged NMI Slot 2/3 tile uploaders co-present with static slot consumers
    for dyn_id in sorted(spr_ids & set(DYNAMIC_VRAM_SPRITES)):
        dyn = DYNAMIC_VRAM_SPRITES[dyn_id]
        tiles = dyn.get("tiles")
        if not tiles or dyn.get("boss_dma"):
            continue
        writers.append({
            "writer": f"{dyn['name']} NMI VRAM uploader",
            "trigger_sprite": f"0x{dyn_id:02X}",
            "slots": {sl: -1 for sl in dyn["vram_slots"]},
            "tiles": tiles,
            "targets": [f"Slot{sl} tiles({len(tiles)})" for sl in sorted(dyn["vram_slots"])],
            "self_exempt": {dyn_id},
        })

    if not writers:
        return []

    collisions: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, int, int]] = set()
    for w in writers:
        overrides = w.get("reader_overrides", {})
        for _sy, _sx, sid in spr_list:
            if sid in w["self_exempt"]:
                continue
            reads = overrides.get(sid)
            if reads is None:
                reads = _sprite_consumed_slots_and_tiles(
                    sid, eff_sheets, scope, context_id, phase, spr_gfx, contracts
                )
            for v_name, slot, allowed, v_tiles in reads:
                if slot not in w["slots"]:
                    if sid in overrides and eff_sheets[slot] not in allowed:
                        # Scene-specific art the writer's scene needs is not loaded at all.
                        pair_key = (w["writer"], sid, slot)
                        if pair_key not in seen_pairs:
                            seen_pairs.add(pair_key)
                            collisions.append({
                                "writer": w["writer"],
                                "trigger_sprite": w["trigger_sprite"],
                                "vram_targets": w["targets"],
                                "victim_sprite_id": f"0x{sid:02X}",
                                "victim_sprite_name": v_name,
                                "colliding_slot": slot,
                                "overwritten_with": "scene_sheet_not_loaded",
                                "expected_sheets": [f"0x{x:02X}" for x in sorted(allowed)],
                                "all_loaded_sheets": [f"0x{x:02X}" for x in eff_sheets],
                            })
                    continue
                new_sheet = w["slots"][slot]
                # If writer wrote the exact sheet the reader expects (e.g., Squirrel 0x5A Spot 0 0xB5 on OW $40? Wait check!),
                # check if new_sheet satisfies allowed:
                if new_sheet is not None and new_sheet >= 0 and new_sheet in allowed:
                    continue
                # If writer only touches specific NMI tile numbers and victim's OAM tiles are disjoint, safe:
                if w["tiles"] is not None and v_tiles is not None and w["tiles"].isdisjoint(v_tiles):
                    continue
                pair_key = (w["writer"], sid, slot)
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)
                collisions.append({
                    "writer": w["writer"],
                    "trigger_sprite": w["trigger_sprite"],
                    "vram_targets": w["targets"],
                    "victim_sprite_id": f"0x{sid:02X}",
                    "victim_sprite_name": v_name,
                    **({"overlapping_tiles": [f"0x{t:02X}" for t in sorted(w["tiles"] & v_tiles)]}
                       if w["tiles"] is not None and v_tiles is not None else {}),
                    "colliding_slot": slot,
                    "overwritten_with": (
                        f"0x{new_sheet:02X}"
                        if (new_sheet is not None and new_sheet >= 0)
                        else "custom_vram_dma"
                    ),
                    "expected_sheets": [f"0x{x:02X}" for x in sorted(allowed)],
                    "all_loaded_sheets": [f"0x{x:02X}" for x in eff_sheets],
                })
    return collisions


# --- Weather_SpriteSwapTable (Overworld/weather_dynamic.asm) ---------------------------------
WEATHER_ASM_REL = Path("Overworld") / "weather_dynamic.asm"
WEATHER_SWAP_CLASSES = {1, 2}  # !WB_TEMPERATE, !WB_COASTAL (Weather_IsAmbientRainHere)
WEATHER_SWAP_TIERS = (2, 3)    # Rain, Storm
WEATHER_BIOME_COUNT = 0xC0     # OW $00-$BF


def _asm_db_values(body: str) -> list[int] | None:
    """Parse one `db a, b, ...` operand list ($hex or decimal). None if any token is not a byte."""
    vals: list[int] = []
    for tok in body.split(","):
        tok = tok.strip()
        if re.fullmatch(r"\$[0-9A-Fa-f]{1,2}", tok):
            vals.append(int(tok[1:], 16))
        elif re.fullmatch(r"\d{1,3}", tok) and int(tok) <= 0xFF:
            vals.append(int(tok))
        else:
            return None
    return vals


def _asm_label_lines(lines: list[str], label: str) -> tuple[int, list[tuple[int, str]]] | None:
    """Return (label_line_no, [(line_no, comment-stripped text), ...]) after `label:`."""
    for i, raw in enumerate(lines):
        if raw.split(";", 1)[0].strip() == f"{label}:":
            out = [(j + 1, lines[j].split(";", 1)[0].strip()) for j in range(i + 1, len(lines))]
            return i + 1, out
    return None


def parse_weather_swap_asm(text: str) -> dict[str, Any]:
    """Parse Weather_SpriteSwapTable + Weather_BiomeClass. Structural problems go in `errors`."""
    lines = text.splitlines()
    spec: dict[str, Any] = {"present": True, "entries": [], "biome_class": [], "errors": []}
    errors = spec["errors"]

    biome = _asm_label_lines(lines, "Weather_BiomeClass")
    if biome is None:
        errors.append({"kind": "biome_class_missing", "detail": "Weather_BiomeClass: label not found"})
    else:
        for line_no, body in biome[1]:
            if not body:
                continue
            m = re.match(r"db\s+(.*)$", body, re.I)
            if not m:
                break
            vals = _asm_db_values(m.group(1))
            if vals is None:
                errors.append({"kind": "biome_class_malformed", "line": line_no, "detail": body})
                break
            spec["biome_class"].extend(vals)
        if len(spec["biome_class"]) != WEATHER_BIOME_COUNT:
            errors.append({
                "kind": "biome_class_size",
                "detail": f"{len(spec['biome_class'])} bytes, expected {WEATHER_BIOME_COUNT}",
            })

    table = _asm_label_lines(lines, "Weather_SpriteSwapTable")
    if table is None:
        errors.append({"kind": "swap_table_missing", "detail": "Weather_SpriteSwapTable: label not found"})
        return spec
    terminated = False
    for line_no, body in table[1]:
        if not body:
            continue
        m = re.match(r"db\s+(.*)$", body, re.I)
        if not m:
            break  # next label / directive before $FF
        vals = _asm_db_values(m.group(1))
        if vals is None or not vals:
            errors.append({"kind": "malformed_entry", "line": line_no, "detail": body})
            continue
        if vals[0] == 0xFF:  # Weather_SwapSpriteID stops on req_sheet == $FF
            terminated = True
            if len(vals) != 1:
                errors.append({"kind": "malformed_entry", "line": line_no, "detail": f"terminator with extra bytes: {body}"})
            break
        if len(vals) != 4:
            errors.append({
                "kind": "malformed_entry",
                "line": line_no,
                "detail": f"{len(vals)} bytes, expected 4 (req_sheet, src, dst, min_tier): {body}",
            })
            continue
        req, src, dst, tier = vals
        spec["entries"].append({"line": line_no, "req_sheet": req, "src": src, "dst": dst, "min_tier": tier})
    if not terminated:
        errors.append({"kind": "unterminated_table", "line": table[0], "detail": "no `db $FF` terminator"})
    return spec


def load_weather_swap_spec(root: Path = ROOT) -> dict[str, Any]:
    path = root / WEATHER_ASM_REL
    if not path.exists():
        return {"present": False, "entries": [], "biome_class": [], "errors": []}
    return parse_weather_swap_asm(path.read_text(encoding="utf-8", errors="ignore"))


def _weather_entry_fields(e: dict[str, Any]) -> dict[str, Any]:
    return {
        "line": e["line"],
        "req_sheet": f"0x{e['req_sheet']:02X}",
        "src_sprite": f"0x{e['src']:02X}",
        "dst_sprite": f"0x{e['dst']:02X}",
        "min_tier": e["min_tier"],
    }


def validate_weather_swaps(
    spec: dict[str, Any],
    area_records: list[dict[str, Any]],
    contracts: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Static check that every Weather_SpriteSwapTable swap that can fire has its dst sheet loaded."""
    if not spec.get("present"):
        return []
    findings: list[dict[str, Any]] = [{"source": str(WEATHER_ASM_REL), **err} for err in spec["errors"]]
    known = set(SPRITE_SHEET_RULES) | set(PAGE0_INDEPENDENT_SPRITES) | set(DYNAMIC_VRAM_SPRITES)
    for e in spec["entries"]:
        fields = _weather_entry_fields(e)
        if e["min_tier"] not in WEATHER_SWAP_TIERS:
            findings.append({"kind": "malformed_entry", **fields, "detail": "min_tier must be 2 (Rain) or 3 (Storm)"})
        if not 0x74 <= e["req_sheet"] <= 0xFE:
            findings.append({"kind": "malformed_entry", **fields, "detail": "req_sheet is not a global sprite sheet ($74-$FE)"})
        if e["src"] not in known or e["src"] >= 0xF3:
            findings.append({"kind": "unknown_sprite", **fields, "detail": "src_sprite has no sprite rule"})
        rule = SPRITE_SHEET_RULES.get(e["dst"])
        if rule is None:
            findings.append({"kind": "unknown_sprite", **fields, "detail": "dst_sprite has no SPRITE_SHEET_RULES entry"})
            continue
        backing = set(rule["sheets"]) | (set(rule["alt_slot"][1]) if rule.get("alt_slot") else set())
        if e["req_sheet"] not in backing:
            findings.append({
                "kind": "req_sheet_cannot_back_dst",
                **fields,
                "dst_name": rule["name"],
                "expected_sheets": [f"0x{x:02X}" for x in sorted(backing)],
            })

    biome = spec.get("biome_class") or []
    entries = spec["entries"]
    seen: set[tuple[int, int, int]] = set()
    for rec in area_records:
        m = rec["map_id"]
        if m >= WEATHER_BIOME_COUNT or m >= len(biome) or biome[m] not in WEATHER_SWAP_CLASSES:
            continue
        if rec["spr_gfx"] >= MAX_VALID_SPRITE_BLOCKSET:
            continue  # Weather_IsSheetLoaded refuses $0AA3 >= $90
        loaded = set(rec["sheets"]) - {0}
        for sid in sorted(rec["sprite_ids"]):
            for tier in WEATHER_SWAP_TIERS:
                # Weather_SwapSpriteID applies the first matching entry only.
                hit = next(
                    (
                        (i, e) for i, e in enumerate(entries)
                        if e["src"] == sid and tier >= e["min_tier"] and e["req_sheet"] in loaded
                    ),
                    None,
                )
                if hit is None:
                    continue
                idx, e = hit
                key = (m, rec["phase"], idx)
                if key in seen or e["dst"] not in SPRITE_SHEET_RULES:
                    continue
                seen.add(key)
                mm = _check_sprite_rule(
                    e["dst"], rec["sheets"], "ow", m, rec["phase"], rec["spr_gfx"],
                    effective_sheets=rec.get("effective_sheets"), contracts=contracts,
                )
                if mm is not None:
                    findings.append({
                        "kind": "area_missing_dst_sheet",
                        **_weather_entry_fields(e),
                        "map_id": f"0x{m:02X}",
                        "parent_id": f"0x{rec['parent_id']:02X}",
                        "phase": rec["phase"],
                        "biome_class": biome[m],
                        "spr_gfx": f"0x{rec['spr_gfx']:02X}",
                        "dst_name": mm["sprite_name"],
                        "required_slot": mm["required_slot"],
                        "loaded_sheet": mm["loaded_sheet"],
                        "expected_sheets": mm["expected_sheets"],
                        "all_loaded_sheets": mm["all_loaded_sheets"],
                    })
    return findings


def _catalog_placement(
    sid: int, subtype: int, layer: int, x: int, y: int, overlord: bool,
    scene: dict[str, Any], contracts: dict[str, Any],
) -> dict[str, Any]:
    """Describe the existing checker's rule, including its alternate slot."""
    record = {"id": sid, "subtype": subtype, "layer": layer, "x": x, "y": y}
    if overlord:
        return {**record, "sheet_status": "overlord"}
    sheets = scene["loaded_sheets"]
    args = (sid, scene["scope"], scene["area"], scene["phase"], scene["spriteset"])
    rule = _resolve_sprite_requirement(*args, sheets, contracts)
    if rule is None:
        if sid in PAGE0_INDEPENDENT_SPRITES:
            # The placed mine wedge checks the cart sheet, with a static-chip fallback.
            if sid == 0xB7 and subtype in (3, 4) and scene["scope"] == "dungeon" and scene["area"] != 0xBB:
                return {**record, "sheet_status": "fallback_capable",
                        "art": "cart_sheet" if sheets[1] == 0x82 else "fixed_sheet_chips"}
            return {**record, "sheet_status": "fixed_page", "rule_name": PAGE0_INDEPENDENT_SPRITES[sid]}
        return {**record, "sheet_status": "runtime_graphics"}
    name, slot, allowed, alt = rule
    if slot < 0:
        return {**record, "sheet_status": "unmapped"}
    choices = [{"slot": slot, "sheets": sorted(allowed)}]
    if alt:
        choices.append({"slot": alt[0], "sheets": sorted(alt[1])})
    mismatch = _check_sprite_rule(sid, sheets, *args[1:],
                                  effective_sheets=scene["effective_sheets"], contracts=contracts)
    return {**record, "sheet_status": "mismatch" if mismatch else "matches_rule",
            "rule_name": name, "accepted_slots": choices}


def scan_rom_sprite_compat(
    rom: bytes,
    root: Path = ROOT,
    weather_spec: dict[str, Any] | None = None,
    *, catalog: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run complete overworld (192 maps x 3 phases) + dungeon (296/320-room) audit."""
    custom_names = load_custom_sprite_names(root)
    custom_spr_sheets = load_custom_3bpp_sprite_sheets(root)
    sheet_worlds = load_custom_3bpp_sprite_sheet_worlds(root)
    contracts = parse_runtime_vram_contracts(root)
    oosg_info = _decode_oosg_header(rom)
    if oosg_info is not None and oosg_info["window_bank_pc"] >= 0:
        wb = oosg_info["window_bank_pc"]
        oosg_info["bank_bytes"] = rom[wb:wb + oosg_info["stride"]]
    capacity, native_tables = ctp._native_table_addresses(rom)
    tail_bank = native_tables.get("_tail_actor_bank", 0x4C)
    map32 = ctp.decode_map32_table(rom)
    tile16 = sic.decode_tile16_table(rom)
    ow_tt = list(rom[sic.PC_TILETYPE:sic.PC_TILETYPE + 0x200])

    # Pre-cache parent area grids for terrain checks
    area_grid_cache: dict[int, tuple[list[list[int]], int]] = {}

    def get_parent_and_grid(m: int) -> tuple[int, int, list[list[int]]]:
        if m < 0xA0:
            parent = sic.area_parent_id(rom, m)
            sz = rom[0x1788D + parent] if sic.zs_version(rom) >= 3 else 0
        else:
            parent = rom[native_tables["parent"] + m]
            sz = rom[native_tables["area_size"] + parent]
        if parent in area_grid_cache:
            g, cached_sz = area_grid_cache[parent]
            return parent, cached_sz, g
        nw = ctp.decode_map16_grid(rom, parent, map32, native_tables)
        if sz == 1:
            ne = ctp.decode_map16_grid(rom, parent + 1, map32, native_tables)
            sw = ctp.decode_map16_grid(rom, parent + 8, map32, native_tables)
            se = ctp.decode_map16_grid(rom, parent + 9, map32, native_tables)
            g = [nw[r] + ne[r] for r in range(32)] + [sw[r] + se[r] for r in range(32)]
        elif sz == 2:
            ne = ctp.decode_map16_grid(rom, parent + 1, map32, native_tables)
            g = [nw[r] + ne[r] for r in range(32)]
        elif sz == 3:
            sw = ctp.decode_map16_grid(rom, parent + 8, map32, native_tables)
            g = nw + sw
        else:
            g = nw
        area_grid_cache[parent] = (g, sz)
        return parent, sz, g

    def ow_spr_meta(m: int, parent: int, phase: int) -> tuple[int, int]:
        if parent < 0x40:
            sg = rom[OW_SPR_GFX_PC + parent + phase * 0x40]
            sp = rom[OW_SPR_PAL_PC + parent + phase * 0x40]
        elif parent < 0x80:
            sg = rom[OW_SPR_GFX_PC + parent + 0x80]
            sp = rom[OW_SPR_PAL_PC + parent + 0x80]
        elif parent < 0xA0:
            sg = rom[SW_SPR_GFX_PC + (parent - 0x80)]
            sp = rom[SW_SPR_PAL_PC + (parent - 0x80)]
        else:
            gk = ("special_sprite_gfx", "special_sprite_gfx_phase1", "special_sprite_gfx_phase2")[phase]
            pk = ("special_sprite_palettes", "special_sprite_palettes_phase1", "special_sprite_palettes_phase2")[phase]
            sg = rom[native_tables[gk] + parent]
            sp = rom[native_tables[pk] + parent]
        return sg, sp

    ow_palette_oob: list[dict[str, Any]] = []
    ow_invalid_sheet_fmt: list[dict[str, Any]] = []
    ow_sheet_mismatches: list[dict[str, Any]] = []
    ow_unmapped_sprites: list[dict[str, Any]] = []
    ow_runtime_vram_collisions: list[dict[str, Any]] = []
    ow_water_terrain: list[dict[str, Any]] = []
    ow_phase_palette_parity: list[dict[str, Any]] = []
    special_ow_table: list[dict[str, Any]] = []
    ow_area_records: list[dict[str, Any]] = []

    seen_pal_oob: set[tuple[int, int]] = set()
    seen_fmt: set[tuple[int, int, int]] = set()

    for m in range(capacity):
        parent, sz, grid = get_parent_and_grid(m)
        world_id = _world_id_for_ow(m)
        is_special = m >= 0x80
        sw_phases: dict[str, Any] = {}
        phase_sids: dict[int, set[int]] = {}
        phase_pal: dict[int, int] = {}

        for phase in range(3):
            sg, sp = ow_spr_meta(m, parent, phase)
            sheets = decode_sprite_blockset(rom, sg)
            phase_pal[phase] = sp

            # Check 1: Sprite palette OOB (>= $14)
            if sp >= MAX_VALID_OW_SPR_PAL and (m, phase) not in seen_pal_oob:
                seen_pal_oob.add((m, phase))
                ow_palette_oob.append({
                    "map_id": f"0x{m:02X}",
                    "parent_id": f"0x{parent:02X}",
                    "phase": phase,
                    "spr_pal": f"0x{sp:02X}",
                    "max_valid": f"0x{MAX_VALID_OW_SPR_PAL - 1:02X}",
                })

            # Check 2: Invalid 2bpp/3bpp sheet format or OOB spriteset index
            if sg >= MAX_VALID_SPRITE_BLOCKSET:
                fkey = (m, phase, -1)
                if fkey not in seen_fmt:
                    seen_fmt.add(fkey)
                    ow_invalid_sheet_fmt.append({
                        "map_id": f"0x{m:02X}",
                        "parent_id": f"0x{parent:02X}",
                        "phase": phase,
                        "spr_gfx": f"0x{sg:02X}",
                        "slot": -1,
                        "sheet": "OOB",
                        "reason": "sprite_blockset_index_oob",
                        "all_loaded_sheets": [f"0x{x:02X}" for x in sheets],
                    })
            for b in _check_sheet_format(sheets, custom_spr_sheets, world_id, sheet_worlds, oosg_info):
                fkey = (m, phase, b["slot"])
                if fkey not in seen_fmt:
                    seen_fmt.add(fkey)
                    ow_invalid_sheet_fmt.append({
                        "map_id": f"0x{m:02X}",
                        "parent_id": f"0x{parent:02X}",
                        "phase": phase,
                        "spr_gfx": f"0x{sg:02X}",
                        **b,
                        "all_loaded_sheets": [f"0x{x:02X}" for x in sheets],
                    })

            # Read sprite list for (m, phase), separating OW overlords/spawners ($F3-$FF)
            sprs: list[tuple[int, int, int]] = []
            if m < 0xA0:
                ptr = ctp.read_u16(rom, OW_SPR_PTRS_EXPANDED[phase] + m * 2)
                p = ctp.snes_to_pc(0x090000 | ptr) if ptr >= 0x8000 else -1
            else:
                nt_key = ("sprite_phase0", "sprite_phase1", "sprite_phase2")[phase]
                if nt_key in native_tables:
                    ptr = ctp.read_u16(rom, native_tables[nt_key] + m * 2)
                    p = ctp.snes_to_pc((tail_bank << 16) | ptr) if ptr >= 0x8000 else -1
                else:
                    p = -1

            catalog_actors = []
            if p >= 0:
                while p + 2 < len(rom) and rom[p] != 0xFF and len(sprs) < 64:
                    sy, sx, sid = rom[p] & 0x3F, rom[p + 1] & 0x3F, rom[p + 2]
                    p += 3
                    if catalog is not None:
                        catalog_actors.append((sid, 0, 0, sx, sy, sid >= 0xF3))
                    if sid >= 0xF3:
                        continue  # OW Overlord / Boulder spawner ($F3-$FF)
                    sprs.append((sy, sx, sid))
            phase_sids[phase] = {s[2] for s in sprs}
            eff_sheets = _compute_effective_sheets(sheets, "ow", m, sg, phase_sids[phase], contracts)
            if catalog is not None:
                scene = {"scope": "ow", "area": m, "parent_map": parent, "phase": phase, "spriteset": sg,
                         "loaded_sheets": sheets, "effective_sheets": eff_sheets}
                if p < 0 or p >= len(rom) or rom[p] != 0xFF:
                    scene["read_error"] = "invalid or unterminated sprite stream"
                scene["actors"] = [_catalog_placement(*actor, scene, contracts) for actor in catalog_actors]
                catalog.append(scene)
            ow_area_records.append({
                "map_id": m,
                "parent_id": parent,
                "phase": phase,
                "spr_gfx": sg,
                "sheets": sheets,
                "effective_sheets": eff_sheets,
                "sprite_ids": phase_sids[phase],
            })

            if is_special:
                sw_phases[f"p{phase}"] = {
                    "spr_gfx": f"0x{sg:02X}",
                    "sheets": [f"0x{x:02X}" for x in sheets],
                    "spr_pal": f"0x{sp:02X}",
                    "sprites": [f"0x{s[2]:02X}@({s[1]},{s[0]})" for s in sprs],
                }

            for sy, sx, sid in sprs:
                resolved = _resolve_sprite_requirement(sid, "ow", m, phase, sg, eff_sheets, contracts)
                if resolved is not None and resolved[1] < 0:
                    ow_unmapped_sprites.append({
                        "map_id": f"0x{m:02X}",
                        "parent_id": f"0x{parent:02X}",
                        "phase": phase,
                        "spr_gfx": f"0x{sg:02X}",
                        "pos": [sx, sy],
                        "sprite_id": f"0x{sid:02X}",
                        "sprite_name": custom_names.get(sid, f"Unknown_0x{sid:02X}"),
                        "all_loaded_sheets": [f"0x{x:02X}" for x in eff_sheets],
                    })
                else:
                    mm = _check_sprite_rule(
                        sid, sheets, "ow", m, phase, sg, effective_sheets=eff_sheets, contracts=contracts
                    )
                    if mm is not None:
                        ow_sheet_mismatches.append({
                            "map_id": f"0x{m:02X}",
                            "parent_id": f"0x{parent:02X}",
                            "phase": phase,
                            "spr_gfx": f"0x{sg:02X}",
                            "pos": [sx, sy],
                            **mm,
                        })

                # Check 4: Water-enemy terrain compatibility
                if sid in WATER_ONLY_SPRITES or sid in COASTAL_WATER_SPRITES:
                    is_strict_water = sid in WATER_ONLY_SPRITES
                    name = WATER_ONLY_SPRITES.get(sid) or COASTAL_WATER_SPRITES[sid]
                    if 0 <= sy < len(grid) and 0 <= sx < len(grid[0]):
                        tid = grid[sy][sx]
                        tts = [effective_tile8_type(m, w, ow_tt) for w in tile16[tid]]
                        if not any(t in WATER_TILE_TYPES for t in tts):
                            ow_water_terrain.append({
                                "severity": "error" if is_strict_water else "warn",
                                "map_id": f"0x{m:02X}",
                                "parent_id": f"0x{parent:02X}",
                                "area_size": sz,
                                "phase": phase,
                                "sprite_id": f"0x{sid:02X}",
                                "sprite_name": name,
                                "pos": [sx, sy],
                                "tile16": f"0x{tid:03X}",
                                "tile_types": [f"0x{t:02X}" for t in tts],
                                "reason": "placed_on_dry_land",
                            })
                    else:
                        ow_water_terrain.append({
                            "severity": "error",
                            "map_id": f"0x{m:02X}",
                            "parent_id": f"0x{parent:02X}",
                            "area_size": sz,
                            "phase": phase,
                            "sprite_id": f"0x{sid:02X}",
                            "sprite_name": name,
                            "pos": [sx, sy],
                            "tile16": "OOB",
                            "tile_types": [],
                            "reason": f"coords_oob_for_grid_{len(grid[0])}x{len(grid)}",
                        })

            # Check 5: Runtime VRAM / sheet override collisions on (m, phase)
            for col in _detect_runtime_vram_collisions(
                sprs, sheets, "ow", m, phase, sg, contracts
            ):
                ow_runtime_vram_collisions.append({
                    "map_id": f"0x{m:02X}",
                    "parent_id": f"0x{parent:02X}",
                    "phase": phase,
                    "spr_gfx": f"0x{sg:02X}",
                    **col,
                })

        # Check 6 (advisory): Day/Night/Peacetime sprite-palette parity audit
        all_sids = sorted({sid for s in phase_sids.values() for sid in s})
        shared_diffs: list[dict[str, Any]] = []
        for sid in all_sids:
            ph_pals = {ph: phase_pal[ph] for ph in range(3) if sid in phase_sids.get(ph, ())}
            if len(set(ph_pals.values())) > 1:
                sname = (
                    custom_names.get(sid)
                    or (SPRITE_SHEET_RULES[sid]["name"] if sid in SPRITE_SHEET_RULES else f"Spr_0x{sid:02X}")
                )
                shared_diffs.append({
                    "sprite_id": f"0x{sid:02X}",
                    "sprite_name": sname,
                    "phase_palettes": {f"p{ph}": f"0x{pal:02X}" for ph, pal in sorted(ph_pals.items())},
                })
        if shared_diffs:
            ow_phase_palette_parity.append({
                "severity": "warn",
                "kind": "multi_phase_sprite_pal_drift",
                "map_id": f"0x{m:02X}",
                "parent_id": f"0x{parent:02X}",
                "is_peacetime_map": m in PEACETIME_OW_MAPS,
                "phase_palettes": {f"p{ph}": f"0x{phase_pal[ph]:02X}" for ph in range(3)},
                "sprites": shared_diffs,
            })
        elif m in PEACETIME_OW_MAPS and phase_sids.get(0) and (
            phase_pal[0] != phase_pal[1] or phase_pal[0] != phase_pal[2]
        ):
            p0_list = []
            for sid in sorted(phase_sids[0]):
                sname = (
                    custom_names.get(sid)
                    or (SPRITE_SHEET_RULES[sid]["name"] if sid in SPRITE_SHEET_RULES else f"Spr_0x{sid:02X}")
                )
                p0_list.append({
                    "sprite_id": f"0x{sid:02X}",
                    "sprite_name": sname,
                    "phase_palettes": {"p0": f"0x{phase_pal[0]:02X}"},
                })
            ow_phase_palette_parity.append({
                "severity": "warn",
                "kind": "peacetime_pal_divergence",
                "map_id": f"0x{m:02X}",
                "parent_id": f"0x{parent:02X}",
                "is_peacetime_map": True,
                "phase_palettes": {f"p{ph}": f"0x{phase_pal[ph]:02X}" for ph in range(3)},
                "sprites": p0_list,
            })

        if is_special:
            if m < 0xA0:
                main_pal = rom[sic.PC_ZS_MAIN_PAL_ARR + m]
                pal_set = rom[0x4C635 + m]
                bg_col = ctp.read_u16(rom, sic.PC_ZS_CUSTOM_BG_PAL + m * 2)
                music_b = rom[0x14403 + (m - 0x40)]
            else:
                main_pal = rom[native_tables["main_palette"] + m]
                pal_set = rom[native_tables["palette_set"] + m]
                bg_col = ctp.read_u16(rom, native_tables["bg_color"] + m * 2)
                music_b = rom[native_tables["music_phase1"] + m]
            special_ow_table.append({
                "map_id": f"0x{m:02X}",
                "parent_id": f"0x{parent:02X}",
                "area_size": sz,
                "main_pal": f"0x{main_pal:02X}",
                "pal_set": f"0x{pal_set:02X}",
                "bg_color": f"0x{bg_col:04X}",
                "music_rom": f"0x{music_b:02X}",
                **sw_phases,
            })

    # --- Dungeon Rooms ($000-$127, or $000-$13F/$14F under OOSR v1/v2) ---
    dun_invalid_sheet_fmt: list[dict[str, Any]] = []
    dun_sheet_mismatches: list[dict[str, Any]] = []
    dun_unmapped_sprites: list[dict[str, Any]] = []
    dun_runtime_vram_collisions: list[dict[str, Any]] = []
    layout = RoomLayout.read(rom)
    total_rooms = layout.count
    spr_tbl_pc = lorom_span(rom, 0x090000 | ctp.read_u16(rom, ROOMS_SPRITE_PTR_PC), LEGACY_ROOM_COUNT * 2)
    sprite_tables = [(0, spr_tbl_pc)]
    for start, end, address in (
        (LEGACY_ROOM_COUNT, min(V2_BASE, total_rooms), layout.sprite_table_v1),
        (V2_BASE, total_rooms, layout.sprite_table_v2),
    ):
        if end > start:
            if (address >> 16) & 0x7F != 0x09:
                raise ValueError(f"Invalid OOSR sprite table bank at ${address:06X}")
            sprite_tables.append((start, lorom_span(rom, address, (end - start) * 2)))

    unreadable_headers = []
    for room_id in range(total_rooms):
        rh = sic.read_room_header(rom, room_id, layout)
        if not rh:
            unreadable_headers.append(room_id)
            continue
        ss = rh["spriteset"]
        effective_ss = ss if (room_id == 0x00C9 and ss == 0x22) else (ss + 0x40)
        sheets = decode_sprite_blockset(rom, effective_ss)
        for b in _check_sheet_format(sheets, custom_spr_sheets, 3, sheet_worlds, oosg_info):
            dun_invalid_sheet_fmt.append({
                "room_id": f"0x{room_id:04X}",
                "spriteset": f"0x{ss:02X}",
                **b,
                "all_loaded_sheets": [f"0x{x:02X}" for x in sheets],
            })
        first_room, table = next(row for row in reversed(sprite_tables) if row[0] <= room_id)
        ptr = ctp.read_u16(rom, table + 2 * (room_id - first_room))
        p = ctp.snes_to_pc(0x090000 | ptr) + 1  # skip sort byte
        eff_sheets = _compute_effective_sheets(sheets, "dungeon", room_id, effective_ss, set(), contracts)
        scene = {"scope": "dungeon", "area": room_id, "phase": -1, "spriteset": effective_ss,
                 "room_spriteset": ss,
                 "loaded_sheets": sheets, "effective_sheets": eff_sheets, "actors": []}
        seen_in_room = 0
        room_sprs: list[tuple[int, int, int]] = []
        while p + 2 < len(rom) and rom[p] != 0xFF and seen_in_room < 64:
            b0, b1, sid = rom[p], rom[p + 1], rom[p + 2]
            sy, sx = b0 & 0x1F, b1 & 0x1F
            seen_in_room += 1
            p += 3
            if sid == 0xE4 and b0 in (0xFD, 0xFE):
                continue  # BigKey ($FD) / SmallKey ($FE) drop marker attached to previous sprite
            if catalog is not None:
                subtype = ((b1 >> 5) & 7) | ((b0 & 0x60) >> 2)
                scene["actors"].append(_catalog_placement(
                    sid, subtype, b0 >> 7, sx, sy, b1 >= 0xE0, scene, contracts))
            if b1 >= 0xE0:
                continue  # Underworld Overlord ($09:C353 CMP #$E0)
            room_sprs.append((sy, sx, sid))
            resolved = _resolve_sprite_requirement(sid, "dungeon", room_id, -1, effective_ss, sheets, contracts)
            if resolved is not None and resolved[1] < 0:
                dun_unmapped_sprites.append({
                    "room_id": f"0x{room_id:04X}",
                    "spriteset": f"0x{ss:02X}",
                    "blockset": rh["blockset"],
                    "palette": rh["palette"],
                    "pos": [sx, sy],
                    "sprite_id": f"0x{sid:02X}",
                    "sprite_name": custom_names.get(sid, f"Unknown_0x{sid:02X}"),
                    "all_loaded_sheets": [f"0x{x:02X}" for x in sheets],
                })
                continue
            mm = _check_sprite_rule(sid, sheets, "dungeon", room_id, -1, effective_ss, effective_sheets=eff_sheets, contracts=contracts)
            if mm is not None:
                dun_sheet_mismatches.append({
                    "room_id": f"0x{room_id:04X}",
                    "spriteset": f"0x{ss:02X}",
                    "blockset": rh["blockset"],
                    "palette": rh["palette"],
                    "pos": [sx, sy],
                    **mm,
                })

        if catalog is not None:
            if ptr < 0x8000 or p >= len(rom) or rom[p] != 0xFF:
                scene["read_error"] = "invalid or unterminated sprite stream"
            catalog.append(scene)
        for col in _detect_runtime_vram_collisions(
            room_sprs, sheets, "dungeon", room_id, -1, effective_ss, contracts
        ):
            dun_runtime_vram_collisions.append({
                "room_id": f"0x{room_id:04X}",
                "spriteset": f"0x{ss:02X}",
                "blockset": rh["blockset"],
                "palette": rh["palette"],
                **col,
            })

    if weather_spec is None:
        weather_spec = load_weather_swap_spec(root)
    weather_swap_unbacked = validate_weather_swaps(weather_spec, ow_area_records, contracts)

    return {
        "overworld_maps_scanned": capacity,
        "dungeon_room_capacity": total_rooms,
        "dungeon_rooms_scanned": total_rooms - len(unreadable_headers),
        "dungeon_room_headers_unreadable": unreadable_headers,
        "weather_swap_table_present": bool(weather_spec.get("present")),
        "weather_swap_entries": len(weather_spec.get("entries", [])),
        "summary": {
            "ow_palette_oob": len(ow_palette_oob),
            "ow_invalid_sheet_fmt": len(ow_invalid_sheet_fmt),
            "ow_sheet_mismatches": len(ow_sheet_mismatches),
            "ow_unmapped_sprites": len(ow_unmapped_sprites),
            "ow_runtime_vram_collisions": len(ow_runtime_vram_collisions),
            "ow_water_terrain_errors": sum(1 for x in ow_water_terrain if x["severity"] == "error"),
            "ow_water_terrain_warns": sum(1 for x in ow_water_terrain if x["severity"] == "warn"),
            "ow_phase_palette_parity_warns": len(ow_phase_palette_parity),
            "dungeon_invalid_sheet_fmt": len(dun_invalid_sheet_fmt),
            "dungeon_sheet_mismatches": len(dun_sheet_mismatches),
            "dungeon_unmapped_sprites": len(dun_unmapped_sprites),
            "dungeon_runtime_vram_collisions": len(dun_runtime_vram_collisions),
            "weather_swap_unbacked": len(weather_swap_unbacked),
        },
        "ow_palette_oob": ow_palette_oob,
        "ow_invalid_sheet_fmt": ow_invalid_sheet_fmt,
        "ow_sheet_mismatches": ow_sheet_mismatches,
        "ow_unmapped_sprites": ow_unmapped_sprites,
        "ow_runtime_vram_collisions": ow_runtime_vram_collisions,
        "ow_water_terrain": ow_water_terrain,
        "ow_phase_palette_parity": ow_phase_palette_parity,
        "dungeon_invalid_sheet_fmt": dun_invalid_sheet_fmt,
        "dungeon_sheet_mismatches": dun_sheet_mismatches,
        "dungeon_unmapped_sprites": dun_unmapped_sprites,
        "dungeon_runtime_vram_collisions": dun_runtime_vram_collisions,
        "weather_swap_unbacked": weather_swap_unbacked,
        "special_ow_audit": special_ow_table,
    }


def format_markdown(report: dict[str, Any]) -> str:
    s = report["summary"]
    lines = [
        "# Sprite-Sheet, Sprite-Palette, Runtime VRAM & Terrain Compatibility Audit",
        "",
        f"- **Overworld maps scanned:** {report['overworld_maps_scanned']} (all 3 phases)",
        f"- **Dungeon rooms scanned:** {report['dungeon_rooms_scanned']} of {report['dungeon_room_capacity']}",
        f"- **OW Sprite Palette OOB (`>= $14`):** {s['ow_palette_oob']}",
        f"- **OW Invalid Sprite Sheet Format (2bpp/3bpp/world):** {s['ow_invalid_sheet_fmt']}",
        f"- **OW Sprite-Sheet Mismatches:** {s['ow_sheet_mismatches']}",
        f"- **OW Unmapped Sprites:** {s.get('ow_unmapped_sprites', 0)}",
        f"- **OW Runtime VRAM Collisions:** {s.get('ow_runtime_vram_collisions', 0)}",
        f"- **OW Water Enemies on Dry Land:** {s['ow_water_terrain_errors']} errors, {s['ow_water_terrain_warns']} coastal warns",
        f"- **OW Day/Night/Peacetime Palette Parity:** {s['ow_phase_palette_parity_warns']} warns",
        f"- **Dungeon Invalid Sprite Sheet Format:** {s['dungeon_invalid_sheet_fmt']}",
        f"- **Dungeon Sprite-Sheet Mismatches:** {s['dungeon_sheet_mismatches']}",
        f"- **Dungeon Unmapped Sprites:** {s.get('dungeon_unmapped_sprites', 0)}",
        f"- **Dungeon Runtime VRAM Collisions:** {s.get('dungeon_runtime_vram_collisions', 0)}",
        f"- **Weather Swaps Unbacked (`Weather_SpriteSwapTable`):** {s.get('weather_swap_unbacked', 0)}",
        "",
    ]

    if report.get("weather_swap_unbacked"):
        lines += [
            "## Weather Sprite Swaps Unbacked (`Overworld/weather_dynamic.asm`)",
            "",
            "| Kind | Line | Entry (req/src/dst/tier) | Map | Phase | Loaded | Detail |",
            "|---|---|---|---|---|---|---|",
        ]
        for r in report["weather_swap_unbacked"]:
            entry = (
                f"`{r['req_sheet']}/{r['src_sprite']}/{r['dst_sprite']}/{r['min_tier']}`"
                if "req_sheet" in r else ""
            )
            detail = r.get("detail") or (
                f"expects {'/'.join(r.get('expected_sheets', []))}" if r.get("expected_sheets") else ""
            )
            lines.append(
                f"| {r['kind']} | {r.get('line', '')} | {entry} | `{r.get('map_id', '')}` | {r.get('phase', '')} | "
                f"`{'/'.join(r.get('all_loaded_sheets', []))}` | {detail} |"
            )
        lines.append("")

    if report["ow_palette_oob"]:
        lines += ["## Overworld Out-of-Bounds Sprite Palettes (`>= $14`)", "", "| Map | Parent | Phase | SprPal |", "|---|---|---|---|"]
        seen = set()
        for r in report["ow_palette_oob"]:
            key = (r["map_id"], r["spr_pal"])
            if key in seen:
                continue
            seen.add(key)
            lines.append(f"| `{r['map_id']}` | `{r['parent_id']}` | {r['phase']} | `{r['spr_pal']}` |")
        lines.append("")

    if report["ow_invalid_sheet_fmt"]:
        lines += ["## Overworld Invalid Sprite Sheet Formats (2bpp / 3bpp / World)", "", "| Map | Phase | SprGfx | Slot | Sheet | Reason |", "|---|---|---|---|---|---|"]
        seen = set()
        for r in report["ow_invalid_sheet_fmt"]:
            key = (r["map_id"], r["spr_gfx"], r["slot"], r["sheet"], r["reason"])
            if key in seen:
                continue
            seen.add(key)
            lines.append(f"| `{r['map_id']}` | {r['phase']} | `{r['spr_gfx']}` | {r['slot']} | `{r['sheet']}` | {r['reason']} |")
        lines.append("")

    if report["ow_sheet_mismatches"]:
        lines += ["## Overworld Sprite-Sheet Mismatches", "", "| Map | Phase | Pos | Sprite | SprGfx | Slot | Loaded | Expected |", "|---|---|---|---|---|---|---|---|"]
        for r in report["ow_sheet_mismatches"]:
            lines.append(
                f"| `{r['map_id']}` | {r['phase']} | ({r['pos'][0]},{r['pos'][1]}) | "
                f"`{r['sprite_id']}` ({r['sprite_name']}) | `{r['spr_gfx']}` | {r['required_slot']} | "
                f"`{r['loaded_sheet']}` | `{'/'.join(r['expected_sheets'])}` |"
            )
        lines.append("")

    if report.get("ow_runtime_vram_collisions"):
        lines += ["## Overworld Runtime VRAM / Sheet Collisions", "", "| Map | Phase | SprGfx | Writer | Victim | Slot | Overwrite | Expected |", "|---|---|---|---|---|---|---|---|"]
        for r in report["ow_runtime_vram_collisions"]:
            lines.append(
                f"| `{r['map_id']}` | {r['phase']} | `{r['spr_gfx']}` | {r['writer']} | "
                f"`{r['victim_sprite_id']}` ({r['victim_sprite_name']}) | {r['colliding_slot']} | "
                f"`{r['overwritten_with']}` | `{'/'.join(r['expected_sheets'])}` |"
            )
        lines.append("")

    if report.get("ow_unmapped_sprites"):
        lines += ["## Overworld Unmapped Sprites", "", "| Map | Phase | Pos | Sprite | SprGfx | Loaded Sheets |", "|---|---|---|---|---|---|"]
        for r in report["ow_unmapped_sprites"]:
            lines.append(
                f"| `{r['map_id']}` | {r['phase']} | ({r['pos'][0]},{r['pos'][1]}) | "
                f"`{r['sprite_id']}` ({r['sprite_name']}) | `{r['spr_gfx']}` | `{'/'.join(r['all_loaded_sheets'])}` |"
            )
        lines.append("")

    if report["ow_water_terrain"]:
        lines += ["## Water Enemies on Dry Land / OOB", "", "| Severity | Map | Phase | Pos | Sprite | Tile16 | TileTypes | Reason |", "|---|---|---|---|---|---|---|---|"]
        for r in report["ow_water_terrain"]:
            lines.append(
                f"| {r['severity'].upper()} | `{r['map_id']}` | {r['phase']} | ({r['pos'][0]},{r['pos'][1]}) | "
                f"`{r['sprite_id']}` ({r['sprite_name']}) | `{r['tile16']}` | `{','.join(r['tile_types'])}` | {r['reason']} |"
            )
        lines.append("")

    if report.get("ow_phase_palette_parity"):
        lines += [
            "## Day/Night/Peacetime Sprite-Palette Parity Warnings",
            "",
            "| Map | Kind | p0 Pal | p1 (Day) Pal | p2 (Night) Pal | Affected Sprites |",
            "|---|---|---|---|---|---|",
        ]
        for r in report["ow_phase_palette_parity"]:
            pp = r["phase_palettes"]
            spr_txt = ", ".join(f"`{x['sprite_id']}` ({x['sprite_name']})" for x in r["sprites"])
            lines.append(
                f"| `{r['map_id']}` | {r['kind']} | `{pp['p0']}` | `{pp['p1']}` | `{pp['p2']}` | {spr_txt} |"
            )
        lines.append("")

    if report["dungeon_invalid_sheet_fmt"]:
        lines += ["## Dungeon Invalid Sprite Sheet Formats", "", "| Room | Spriteset | Slot | Sheet | Reason |", "|---|---|---|---|---|"]
        for r in report["dungeon_invalid_sheet_fmt"]:
            lines.append(f"| `{r['room_id']}` | `{r['spriteset']}` | {r['slot']} | `{r['sheet']}` | {r['reason']} |")
        lines.append("")

    if report["dungeon_sheet_mismatches"]:
        lines += ["## Dungeon Sprite-Sheet Mismatches", "", "| Room | Spriteset | Pos | Sprite | Slot | Loaded | Expected |", "|---|---|---|---|---|---|---|"]
        for r in report["dungeon_sheet_mismatches"]:
            lines.append(
                f"| `{r['room_id']}` | `{r['spriteset']}` | ({r['pos'][0]},{r['pos'][1]}) | "
                f"`{r['sprite_id']}` ({r['sprite_name']}) | {r['required_slot']} | "
                f"`{r['loaded_sheet']}` | `{'/'.join(r['expected_sheets'])}` |"
            )
        lines.append("")

    if report.get("dungeon_runtime_vram_collisions"):
        lines += ["## Dungeon Runtime VRAM / Sheet Collisions", "", "| Room | Spriteset | Writer | Victim | Slot | Overwrite | Expected |", "|---|---|---|---|---|---|---|"]
        for r in report["dungeon_runtime_vram_collisions"]:
            lines.append(
                f"| `{r['room_id']}` | `{r['spriteset']}` | {r['writer']} | "
                f"`{r['victim_sprite_id']}` ({r['victim_sprite_name']}) | {r['colliding_slot']} | "
                f"`{r['overwritten_with']}` | `{'/'.join(r['expected_sheets'])}` |"
            )
        lines.append("")

    if report.get("dungeon_unmapped_sprites"):
        lines += ["## Dungeon Unmapped Sprites", "", "| Room | Spriteset | Pos | Sprite | Loaded Sheets |", "|---|---|---|---|---|"]
        for r in report["dungeon_unmapped_sprites"]:
            lines.append(
                f"| `{r['room_id']}` | `{r['spriteset']}` | ({r['pos'][0]},{r['pos'][1]}) | "
                f"`{r['sprite_id']}` ({r['sprite_name']}) | `{'/'.join(r['all_loaded_sheets'])}` |"
            )
        lines.append("")

    return "\n".join(lines)


def report_dungeon_art(report: dict[str, Any]) -> int:
    """Group identical art requirements, keeping every affected room visible."""
    rooms_by_issue: dict[str, set[str]] = {}
    for row in report["dungeon_sheet_mismatches"]:
        issue = (f"{row['sprite_name']} ({row['sprite_id']}) needs slot {row['required_slot']} "
                 f"{'/'.join(row['expected_sheets'])}, loaded {row['loaded_sheet']}")
        rooms_by_issue.setdefault(issue, set()).add(row["room_id"])
    for row in report["dungeon_runtime_vram_collisions"]:
        issue = (f"{row['writer']} overwrites {row['victim_sprite_name']} "
                 f"({row['victim_sprite_id']}) slot {row['colliding_slot']}")
        if row.get("overlapping_tiles"):
            issue += " CHR " + ",".join(row["overlapping_tiles"])
        rooms_by_issue.setdefault(issue, set()).add(row["room_id"])
    for issue, rooms in sorted(rooms_by_issue.items()):
        print(f"[sprite art] {issue} in rooms {', '.join(sorted(rooms))}")
    return int(bool(rooms_by_issue))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--rom", required=True, type=Path)
    ap.add_argument("--check-dungeon-art", action="store_true",
                    help="print affected dungeon rooms and exit 1 for sheet or runtime VRAM conflicts")
    ap.add_argument("--emit-sheet-catalog", action="store_true", help="write z3ed ROM-bound scene/slot JSON to stdout")
    ap.add_argument("--out-json", type=Path, help="write full JSON audit report")
    ap.add_argument("--out-md", type=Path, help="write Markdown audit report")
    ap.add_argument("--strict", action="store_true", help="exit 1 if any error finding exists")
    args = ap.parse_args(argv)

    rom = args.rom.read_bytes()
    if args.emit_sheet_catalog:
        scenes: list[dict[str, Any]] = []
        report = scan_rom_sprite_compat(rom, catalog=scenes)
        for scope, prefix, area_key in (("ow", "ow", "map_id"), ("dungeon", "dungeon", "room_id")):
            by_scene = {(s["area"], s["phase"]): s for s in scenes if s["scope"] == scope}
            for check in ("invalid_sheet_fmt", "runtime_vram_collisions"):
                for finding in report[f"{prefix}_{check}"]:
                    key = int(finding[area_key], 16), finding.get("phase", -1)
                    by_scene[key].setdefault("findings", []).append({"check": check, **finding})
        print(json.dumps({"schema": "oracle.sprite_sheet_evidence.v1",
                          "rom_sha256": hashlib.sha256(rom).hexdigest(),
                          "room_capacity": report["dungeon_room_capacity"],
                          "map_capacity": report["overworld_maps_scanned"],
                          "unreadable_room_headers": report["dungeon_room_headers_unreadable"],
                          "scenes": scenes}, separators=(",", ":")))
        return 0
    report = scan_rom_sprite_compat(rom)

    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.out_md:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(format_markdown(report), encoding="utf-8")

    if args.check_dungeon_art:
        return report_dungeon_art(report)

    s = report["summary"]
    print(
        f"[*] Scanned {report['overworld_maps_scanned']} OW maps (3 phases) + "
        f"{report['dungeon_rooms_scanned']} dungeon rooms:"
    )
    print(f"    OW sprite palette OOB (>= $14) : {s['ow_palette_oob']}")
    print(f"    OW invalid sprite sheet format : {s['ow_invalid_sheet_fmt']}")
    print(f"    OW sprite-sheet mismatches     : {s['ow_sheet_mismatches']}")
    print(f"    OW unmapped sprites            : {s['ow_unmapped_sprites']}")
    print(f"    OW runtime VRAM collisions     : {s['ow_runtime_vram_collisions']}")
    print(f"    OW water enemies on dry land   : {s['ow_water_terrain_errors']} errors, {s['ow_water_terrain_warns']} warns")
    print(f"    OW day/night/peace pal parity  : {s['ow_phase_palette_parity_warns']} warns")
    print(f"    Dungeon invalid sheet format   : {s['dungeon_invalid_sheet_fmt']}")
    print(f"    Dungeon sprite-sheet mismatches: {s['dungeon_sheet_mismatches']}")
    print(f"    Dungeon unmapped sprites       : {s['dungeon_unmapped_sprites']}")
    print(f"    Dungeon runtime VRAM collisions: {s['dungeon_runtime_vram_collisions']}")
    print(f"    Weather swaps unbacked         : {s['weather_swap_unbacked']}")

    if args.strict:
        errs = (
            s["ow_palette_oob"]
            + s["ow_invalid_sheet_fmt"]
            + s["ow_sheet_mismatches"]
            + s["ow_unmapped_sprites"]
            + s["ow_runtime_vram_collisions"]
            + s["ow_water_terrain_errors"]
            + s["dungeon_invalid_sheet_fmt"]
            + s["dungeon_sheet_mismatches"]
            + s["dungeon_unmapped_sprites"]
            + s["dungeon_runtime_vram_collisions"]
            + s["weather_swap_unbacked"]
        )
        return 1 if errs else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
