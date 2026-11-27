#!/usr/bin/env python3
"""Deterministic, idempotent label & metadata graph syncer for Oracle of Secrets `project.yaze`.

Synchronizes the seven Yaze `[labels_*]` sections (`labels_overworld_map`,
`labels_entrance`, `labels_sprite`, `labels_music`, `labels_item`,
`labels_item_receipt`, `labels_room`) against repository metadata,
`hack_manifest.json`, and optional `oracle.plan.json` while preserving all
unrelated `[project]`/`[build]`/`[workspace]`/`[files]`/`[graphics_sheets]`
sections, comments, and valid scawful/project names.

Usage:
  python3 Scripts/Generate/sync_project_labels.py --project <path/to/project.yaze> --dry-run --diff
  python3 Scripts/Generate/sync_project_labels.py --project <path/to/project.yaze> --out-proposed <out.yaze> --diff-out <diff.md>
  python3 Scripts/Generate/sync_project_labels.py --project <path/to/project.yaze> --apply
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

MANAGED_SECTIONS: tuple[str, ...] = (
    "labels_overworld_map",
    "labels_entrance",
    "labels_sprite",
    "labels_music",
    "labels_item",
    "labels_item_receipt",
    "labels_room",
)

DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LIVE_PROJECT = Path(
    "/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/project.yaze"
)
DEFAULT_PLAN_PATH = Path(
    "/Users/scawful/.context/projects/oracle-of-secrets/scratchpad/planning/oracle.plan.json"
)

# ---------------------------------------------------------------------------
# Vanilla / baseline reference tables (kept local so tool runs standalone)
# ---------------------------------------------------------------------------

# Source: yaze/src/zelda3/zelda3_labels.cc GetItemReceiptNames() ($09836C-$0983B7)
# with verified Oracle of Secrets replacements on $14/$1D/$21/$25/$33/$37-$39/$4A.
BASE_ITEM_RECEIPTS: tuple[str, ...] = (
    "Fighter Sword",                 # 0x00 (0)
    "Master Sword",                  # 0x01 (1)
    "Tempered Sword",                # 0x02 (2)
    "Golden Sword",                  # 0x03 (3)
    "Fighter Shield",                # 0x04 (4)
    "Fire Shield",                   # 0x05 (5)
    "Mirror Shield",                 # 0x06 (6)
    "Fire Rod",                      # 0x07 (7)
    "Ice Rod",                       # 0x08 (8)
    "Hammer",                        # 0x09 (9)
    "Hookshot",                      # 0x0A (10)
    "Bow",                           # 0x0B (11)
    "Boomerang",                     # 0x0C (12)
    "Powder",                        # 0x0D (13)
    "Bottle Refill (Bee)",           # 0x0E (14)
    "Bombos Medallion",              # 0x0F (15)
    "Ether Medallion",               # 0x10 (16)
    "Quake Medallion",               # 0x11 (17)
    "Lamp",                          # 0x12 (18)
    "Shovel",                        # 0x13 (19)
    "Ocarina",                       # 0x14 (20) - Oracle Flute replacement
    "Cane of Somaria",               # 0x15 (21)
    "Bottle",                        # 0x16 (22)
    "Piece of Heart",                # 0x17 (23)
    "Cane of Byrna",                 # 0x18 (24)
    "Cape",                          # 0x19 (25)
    "Magic Mirror",                  # 0x1A (26)
    "Power Glove",                   # 0x1B (27)
    "Titan's Mitt",                  # 0x1C (28)
    "Book of Secrets",               # 0x1D (29) - Oracle Book of Mudora replacement
    "Flippers",                      # 0x1E (30)
    "Moon Pearl",                    # 0x1F (31)
    "Crystal",                       # 0x20 (32)
    "Roc's Feather",                 # 0x21 (33) - Oracle Bug Net replacement
    "Blue Mail",                     # 0x22 (34)
    "Red Mail",                      # 0x23 (35)
    "Small Key",                     # 0x24 (36)
    "Treasure Key (Compass)",        # 0x25 (37)
    "Heart Container (Four Pieces)", # 0x26 (38)
    "Bomb",                          # 0x27 (39)
    "3 Bombs",                       # 0x28 (40)
    "Mushroom",                      # 0x29 (41)
    "Red Boomerang",                 # 0x2A (42)
    "Bottle (Red Potion)",           # 0x2B (43)
    "Bottle (Green Potion)",         # 0x2C (44)
    "Bottle (Blue Potion)",          # 0x2D (45)
    "Red Potion Refill",             # 0x2E (46)
    "Green Potion Refill",           # 0x2F (47)
    "Blue Potion Refill",            # 0x30 (48)
    "10 Bombs",                      # 0x31 (49)
    "Big Key",                       # 0x32 (50)
    "Secret Scroll (Map)",           # 0x33 (51)
    "1 Rupee",                       # 0x34 (52)
    "5 Rupees",                      # 0x35 (53)
    "20 Rupees",                     # 0x36 (54)
    "Green Pendant (Courage)",       # 0x37 (55)
    "Blue Pendant (Wisdom)",         # 0x38 (56)
    "Red Pendant (Power)",           # 0x39 (57)
    "Tossed Bow",                    # 0x3A (58)
    "Silver Arrows",                 # 0x3B (59)
    "Bottle (Bee)",                  # 0x3C (60)
    "Bottle (Fairy)",                # 0x3D (61)
    "Heart Container (Boss)",        # 0x3E (62)
    "Heart Container (Sanctuary)",   # 0x3F (63)
    "100 Rupees",                    # 0x40 (64)
    "50 Rupees",                     # 0x41 (65)
    "Heart",                         # 0x42 (66)
    "1 Arrow",                       # 0x43 (67)
    "10 Arrows",                     # 0x44 (68)
    "Small Magic",                   # 0x45 (69)
    "300 Rupees",                    # 0x46 (70)
    "20 Rupees (Green)",             # 0x47 (71)
    "Bottle (Good Bee)",             # 0x48 (72)
    "Tossed Fighter Sword",          # 0x49 (73)
    "Ocarina (Activated)",           # 0x4A (74)
    "Pegasus Boots",                 # 0x4B (75)
)

# Clean vanilla ALTTP sprite names (0x00..0xFF), normalized from
# yaze/src/zelda3/sprite/sprite.cc kSpriteDefaultNames.
VANILLA_SPRITE_NAMES: tuple[str, ...] = (
    "Raven",                                  # 0x00
    "Vulture",                                # 0x01
    "Flying Stalfos Head",                    # 0x02
    "No Pointer (Empty)",                     # 0x03
    "Pull Switch (Good)",                     # 0x04
    "Pull Switch (Unused)",                   # 0x05
    "Pull Switch (Bad)",                      # 0x06
    "Pull Switch (Unused Alt)",               # 0x07
    "Octorok (One-Way)",                      # 0x08
    "Moldorm (Boss)",                         # 0x09
    "Octorok (Four-Way)",                     # 0x0A
    "Chicken / Cucco",                        # 0x0B
    "Octorok (Special)",                      # 0x0C
    "Buzzblob",                               # 0x0D
    "Snapdragon",                             # 0x0E
    "Octoballoon",                            # 0x0F
    "Octoballoon Hatchlings",                 # 0x10
    "Hinox",                                  # 0x11
    "Moblin",                                 # 0x12
    "Mini Helmasaur",                         # 0x13
    "Gargoyle's Domain Gate",                 # 0x14
    "Antifairy",                              # 0x15
    "Sahasrahla / Aginah",                    # 0x16
    "Bush Hoarder",                           # 0x17
    "Mini Moldorm",                           # 0x18
    "Poe",                                    # 0x19
    "Dwarves",                                # 0x1A
    "Arrow in Wall",                          # 0x1B
    "Statue",                                 # 0x1C
    "Weathervane",                            # 0x1D
    "Crystal Switch",                         # 0x1E
    "Bug-Catching Kid",                       # 0x1F
    "Sluggula",                               # 0x20
    "Push Switch",                            # 0x21
    "Ropa",                                   # 0x22
    "Red Bari",                               # 0x23
    "Blue Bari",                              # 0x24
    "Talking Tree",                           # 0x25
    "Hardhat Beetle",                         # 0x26
    "Deadrock",                               # 0x27
    "Storytellers (Dark World)",              # 0x28
    "Blind Hideout Attendant",                # 0x29
    "Sweeping Lady",                          # 0x2A
    "Hobo / Tent Storyteller",                # 0x2B
    "Lumberjacks",                            # 0x2C
    "Telepathic Stones",                      # 0x2D
    "Flute Boy",                              # 0x2E
    "Race NPC",                               # 0x2F
    "Village Person",                         # 0x30
    "Fortune Teller",                         # 0x31
    "Angry Brothers",                         # 0x32
    "Pull For Items",                         # 0x33
    "Scared Girl",                            # 0x34
    "Innkeeper",                              # 0x35
    "Witch",                                  # 0x36
    "Waterfall",                              # 0x37
    "Arrow Target",                           # 0x38
    "Average Middle-Aged Man",                # 0x39
    "Half Magic Bat",                         # 0x3A
    "Dash Item",                              # 0x3B
    "Village Kid",                            # 0x3C
    "Signs / Chicken Lady",                   # 0x3D
    "Rock Hoarder",                           # 0x3E
    "Tutorial Soldier",                       # 0x3F
    "Lightning Lock",                         # 0x40
    "Blue Sword Soldier",                     # 0x41
    "Green Sword Soldier",                    # 0x42
    "Red Spear Soldier",                      # 0x43
    "Assault Sword Soldier",                  # 0x44
    "Green Spear Soldier",                    # 0x45
    "Blue Archer",                            # 0x46
    "Green Archer",                           # 0x47
    "Red Javelin Soldier",                    # 0x48
    "Red Javelin Soldier 2",                  # 0x49
    "Red Bomb Soldier",                       # 0x4A
    "Green Soldier Recruit",                  # 0x4B
    "Geldman",                                # 0x4C
    "Rabbit",                                 # 0x4D
    "Popo",                                   # 0x4E
    "Popo 2",                                 # 0x4F
    "Cannon Balls",                           # 0x50
    "Armos",                                  # 0x51
    "Giant Zora",                             # 0x52
    "Armos Knights (Boss)",                   # 0x53
    "Lanmolas (Boss)",                        # 0x54
    "Fireball Zora",                          # 0x55
    "Walking Zora",                           # 0x56
    "Desert Palace Barriers",                 # 0x57
    "Crab",                                   # 0x58
    "Bird",                                   # 0x59
    "Squirrel",                               # 0x5A
    "Spark (Left to Right)",                  # 0x5B
    "Spark (Right to Left)",                  # 0x5C
    "Roller (Vertical Down)",                 # 0x5D
    "Roller (Vertical Up)",                   # 0x5E
    "Roller",                                 # 0x5F
    "Roller (Horizontal)",                    # 0x60
    "Beamos",                                 # 0x61
    "Master Sword",                           # 0x62
    "Devalant (Non-Shooter)",                 # 0x63
    "Devalant (Shooter)",                     # 0x64
    "Shooting Gallery Proprietor",            # 0x65
    "Moving Cannon Ball Shooter (Right)",     # 0x66
    "Moving Cannon Ball Shooter (Left)",      # 0x67
    "Moving Cannon Ball Shooter (Down)",      # 0x68
    "Moving Cannon Ball Shooter (Up)",        # 0x69
    "Ball N' Chain Trooper",                  # 0x6A
    "Cannon Soldier",                         # 0x6B
    "Mirror Portal",                          # 0x6C
    "Rat",                                    # 0x6D
    "Rope",                                   # 0x6E
    "Keese",                                  # 0x6F
    "Helmasaur King Fireball",                # 0x70
    "Leever",                                 # 0x71
    "Pond Item Activator",                    # 0x72
    "Uncle / Priest",                         # 0x73
    "Running Man",                            # 0x74
    "Bottle Salesman",                        # 0x75
    "Princess Zelda",                         # 0x76
    "Antifairy (Alternate)",                  # 0x77
    "Village Elder",                          # 0x78
    "Bee",                                    # 0x79
    "Agahnim",                                # 0x7A
    "Agahnim Energy Ball",                    # 0x7B
    "Hyu",                                    # 0x7C
    "Big Spike Trap",                         # 0x7D
    "Guruguru Bar (Clockwise)",               # 0x7E
    "Guruguru Bar (Counter-Clockwise)",       # 0x7F
    "Winder",                                 # 0x80
    "Water Tektite",                          # 0x81
    "Antifairy Circle",                       # 0x82
    "Green Eyegore",                          # 0x83
    "Red Eyegore",                            # 0x84
    "Yellow Stalfos",                         # 0x85
    "Kodongo",                                # 0x86
    "Flames",                                 # 0x87
    "Mothula (Boss)",                         # 0x88
    "Mothula's Beam",                         # 0x89
    "Spike Trap",                             # 0x8A
    "Gibdo",                                  # 0x8B
    "Arrghus (Boss)",                         # 0x8C
    "Arrghus Spawn",                          # 0x8D
    "Terrorpin",                              # 0x8E
    "Slime",                                  # 0x8F
    "Wallmaster",                             # 0x90
    "Stalfos Knight",                         # 0x91
    "Helmasaur King",                         # 0x92
    "Bumper",                                 # 0x93
    "Swimmers",                               # 0x94
    "Eye Laser (Right)",                      # 0x95
    "Eye Laser (Left)",                       # 0x96
    "Eye Laser (Down)",                       # 0x97
    "Eye Laser (Up)",                         # 0x98
    "Pengator",                               # 0x99
    "Kyameron",                               # 0x9A
    "Wizzrobe",                               # 0x9B
    "Tadpoles (Group)",                       # 0x9C
    "Tadpoles (Single)",                      # 0x9D
    "Ostrich (Haunted Grove)",                # 0x9E
    "Flute (Haunted Grove)",                  # 0x9F
    "Birds (Haunted Grove)",                  # 0xA0
    "Freezor",                                # 0xA1
    "Kholdstare (Boss)",                      # 0xA2
    "Kholdstare's Shell",                     # 0xA3
    "Falling Ice",                            # 0xA4
    "Zazak Fireball",                         # 0xA5
    "Red Zazak",                              # 0xA6
    "Stalfos",                                # 0xA7
    "Bomber (Dark World)",                    # 0xA8
    "Bomber 2 (Dark World)",                  # 0xA9
    "Pikit",                                  # 0xAA
    "Maiden",                                 # 0xAB
    "Apple",                                  # 0xAC
    "Lost Old Man",                           # 0xAD
    "Down Pipe",                              # 0xAE
    "Up Pipe",                                # 0xAF
    "Right Pipe",                             # 0xB0
    "Left Pipe",                              # 0xB1
    "Good Bee",                               # 0xB2
    "Hylian Inscription",                     # 0xB3
    "Thief's Chest",                          # 0xB4
    "Bomb Salesman",                          # 0xB5
    "Kiki",                                   # 0xB6
    "Blind Maiden",                           # 0xB7
    "Monologue Testing Sprite",               # 0xB8
    "Feuding Friends",                        # 0xB9
    "Whirlpool",                              # 0xBA
    "Salesman / Chest Game NPC",              # 0xBB
    "Drunk in the Inn",                       # 0xBC
    "Vitreous (Large Eyeball)",               # 0xBD
    "Vitreous (Small Eyeball)",               # 0xBE
    "Vitreous' Lightning",                    # 0xBF
    "Catfish / Quake Monster",                # 0xC0
    "Agahnim (Teleporting Zelda)",            # 0xC1
    "Boulders",                               # 0xC2
    "Gibo",                                   # 0xC3
    "Thief",                                  # 0xC4
    "Medusa",                                 # 0xC5
    "Four-Way Fireball Spitter",              # 0xC6
    "Hokku-Bokku",                            # 0xC7
    "Big Fairy (Healer)",                     # 0xC8
    "Tektite",                                # 0xC9
    "Chain Chomp",                            # 0xCA
    "Trinexx (Body)",                         # 0xCB
    "Trinexx (Head 1)",                       # 0xCC
    "Trinexx (Head 2)",                       # 0xCD
    "Blind the Thief (Boss)",                 # 0xCE
    "Swamola",                                # 0xCF
    "Lynel",                                  # 0xD0
    "Bunny Beam",                             # 0xD1
    "Flopping Fish",                          # 0xD2
    "Stal",                                   # 0xD3
    "Landmine",                               # 0xD4
    "Digging Game Proprietor",                # 0xD5
    "Ganon",                                  # 0xD6
    "Copy of Ganon",                          # 0xD7
    "Heart",                                  # 0xD8
    "Green Rupee",                            # 0xD9
    "Blue Rupee",                             # 0xDA
    "Red Rupee",                              # 0xDB
    "Bomb Refill (1)",                        # 0xDC
    "Bomb Refill (4)",                        # 0xDD
    "Bomb Refill (8)",                        # 0xDE
    "Small Magic Refill",                     # 0xDF
    "Full Magic Refill",                      # 0xE0
    "Arrow Refill (5)",                       # 0xE1
    "Arrow Refill (10)",                      # 0xE2
    "Fairy",                                  # 0xE3
    "Key",                                    # 0xE4
    "Big Key",                                # 0xE5
    "Shield",                                 # 0xE6
    "Mushroom",                               # 0xE7
    "Fake Master Sword",                      # 0xE8
    "Magic Shop Keeper",                      # 0xE9
    "Heart Container",                        # 0xEA
    "Heart Piece",                            # 0xEB
    "Bushes",                                 # 0xEC
    "Cane of Somaria Platform",               # 0xED
    "Mantle",                                 # 0xEE
    "Cane of Somaria Platform (Unused 1)",    # 0xEF
    "Cane of Somaria Platform (Unused 2)",    # 0xF0
    "Cane of Somaria Platform (Unused 3)",    # 0xF1
    "Medallion Tablet",                       # 0xF2
    "Reserved Sprite $F3",                    # 0xF3
    "Falling Rocks",                          # 0xF4
    "Reserved Sprite $F5",                    # 0xF5
    "Reserved Sprite $F6",                    # 0xF6
    "Reserved Sprite $F7",                    # 0xF7
    "Reserved Sprite $F8",                    # 0xF8
    "Reserved Sprite $F9",                    # 0xF9
    "Reserved Sprite $FA",                    # 0xFA
    "Reserved Sprite $FB",                    # 0xFB
    "Reserved Sprite $FC",                    # 0xFC
    "Reserved Sprite $FD",                    # 0xFD
    "Reserved Sprite $FE",                    # 0xFE
    "Reserved Sprite $FF",                    # 0xFF
)

# Special Overworld ($80..$BF, decimal 128..191) canonical layout combining
# Sky v3 4-map separation ($84..$87), edge_guard.asm, SpecialAreas/index.md,
# and overworld_region_board.py.
SPECIAL_OVERWORLD_LABELS: dict[int, str] = {
    0x80: "Forest Glade (Kydrog encounter)",
    0x81: "Zora Falls West",
    0x82: "Zora Falls East",
    0x83: "Garrison Top (Cliff Terrace)",
    0x84: "Expanded Grey Temple",
    0x85: "Wind Tribe Tower",
    0x86: "Loomi Village",
    0x87: "Sky Tower",
    0x88: "Dark Curtain Room (Special)",
    0x89: "Korok Cove SW",
    0x8A: "Korok Cove SE",
    0x8B: "Garrison Bottom",
    0x8C: "Sky Soaring Sanctuary",
    0x8D: "Sky West Hub",
    0x8E: "Sky Crossroads Hub",
    0x8F: "Sky Spire Approach",
    0x90: "Sea Zora Temple",
    0x91: "Shrine of Wisdom",
    0x92: "North Reef",
    0x93: "Overlay - Triforce Curtain",
    0x94: "Overlay - Sky Bridge Clouds",
    0x95: "Overlay - Sky BG",
    0x96: "Overlay - Pyramid BG",
    0x97: "Overlay - Fog 1",
    0x98: "Sea Zora Lagoon",
    0x99: "Zora Quay",
    0x9A: "C-Island",
    0x9B: "Reserved Fortress Slot",
    0x9C: "Overlay - Lava BG / Fortress Reserved",
    0x9D: "Overlay - Fog 2 / Fortress Reserved",
    0x9E: "Overlay - Tree Canopy",
    0x9F: "Overlay - Rain",
    0xA0: "Zora Coast West",
    0xA1: "Zora Coast East",
    0xA2: "Lyra Sea",
    0xA3: "Twin-Tree Island",
    0xA4: "Twin Sandbars",
    0xA5: "Lost Sea (Tiny Atoll)",
    0xA6: "Shrine of Courage NW",
    0xA7: "Shrine of Courage NE",
    0xA8: "Deku Grove West",
    0xA9: "Deku Grove East",
    0xAA: "Square Island",
    0xAB: "Hut Island",
    0xAC: "Green Island West",
    0xAD: "Green Island East",
    0xAE: "Shrine of Courage SW",
    0xAF: "Shrine of Courage SE",
    0xB0: "Goron Desert Coast NW",
    0xB1: "Goron Desert Coast NE",
    0xB2: "Lyra Sea Cliff",
    0xB3: "Crescent Atoll NW",
    0xB4: "Crescent Atoll NE",
    0xB5: "Tower Island North",
    0xB6: "Lyra Sandbar",
    0xB7: "Crescent Sandbar",
    0xB8: "Goron Desert Coast SW",
    0xB9: "Goron Desert Coast SE",
    0xBA: "Harbor / Lyra Sea",
    0xBB: "Crescent Atoll SW",
    0xBC: "Crescent Atoll SE",
    0xBD: "Tower Island South",
    0xBE: "Snow Island West",
    0xBF: "Snow Island East",
}

# Supplementary Eon Abyss ($40..$7F) labels for screens missing from sparse JSONs.
EON_ABYSS_SUPPLEMENTAL: dict[int, str] = {
    0x42: "Pyramid of Eons",
    0x48: "Temporal Gate",
    0x49: "Temporal Gate",
    0x4A: "Lupo Waterfall",
    0x52: "Eon Abyss ($52)",
    0x57: "Lava Lands (Volcano Hole)",
    0x5A: "Eon Abyss ($5A)",
    0x5B: "Eon Village",
    0x5C: "Eon Abyss ($5C)",
    0x5D: "Maple's Dream Hut",
    0x5F: "Fortress Approach",
    0x62: "Forest of Dreams (East)",
    0x65: "Eon Abyss ($65)",
    0x66: "The Fortress",
    0x67: "The Fortress",
    0x6D: "Eon Abyss ($6D)",
    0x6E: "Eon Abyss ($6E)",
    0x6F: "Deku Grove (Eon Abyss $6F)",
}

# Authored room labels for D8, Wind Tribe Temple, Jabu-Jabu, Root Nexus,
# Coastal Grotto, and Loomi Homes (from ShrineofSky.md + Scripts/Proposals/).
AUTHORED_ROOMS: dict[int, tuple[str, str]] = {
    0x005: ("Shrine of Origins — Room $005", "Masks/shrine_origins.asm & oracle.plan.json"),
    0x01F: ("Maple's Home", "oracle_room_labels.json"),
    0x022: ("Hall of Secrets Root Nexus — Antechamber", "stage_upcoming_dungeons_20261123.py"),
    0x090: ("D8 Fractured Spire — Entry Hall (1F)", "ShrineofSky.md"),
    0x091: ("D8 Fractured Spire — Loomi Archive (1F)", "ShrineofSky.md"),
    0x092: ("D8 Fractured Spire — Mirror Shield Vault (1F)", "ShrineofSky.md"),
    0x093: ("D8 Fractured Spire — Open Sky Steps (B1)", "ShrineofSky.md"),
    0x094: ("D8 Fractured Spire — Fissure Bridge (B1)", "ShrineofSky.md"),
    0x095: ("D8 Fractured Spire — Twin Stair Hall (B1)", "ShrineofSky.md"),
    0x096: ("D8 Fractured Spire — Boss Arena (B3)", "ShrineofSky.md"),
    0x0A0: ("D8 Fractured Spire — Pipe Skyway (B2)", "ShrineofSky.md"),
    0x0A6: ("D8 Fractured Spire — Fairy Antechamber (B3)", "ShrineofSky.md"),
    0x0A7: ("D8 Fractured Spire — Fairy Alcove (B2)", "ShrineofSky.md"),
    0x0B0: ("D8 Fractured Spire — Big Key Vault (B2)", "ShrineofSky.md"),
    0x0E3: ("Half Magic / Mad Batter — Room $0E3", "oracle.plan.json"),
    0x0F7: ("Wind Tribe Temple — 1F Main Sanctuary", "stage_wind_tribe_temple_room.py"),
    0x12A: ("Loomi Sky Village — Home ($12A)", "stage_upcoming_dungeons_20261123.py"),
    0x12B: ("Loomi Sky Village — Home ($12B)", "stage_upcoming_dungeons_20261123.py"),
    0x12C: ("Loomi Sky Village — Home ($12C)", "stage_upcoming_dungeons_20261123.py"),
    0x12D: ("Loomi Sky Village — Home ($12D)", "stage_upcoming_dungeons_20261123.py"),
    0x12E: ("Wind Tribe Temple — Room $12E", "expanded_dungeons.json"),
    0x12F: ("Wind Tribe Temple — Room $12F", "expanded_dungeons.json"),
    0x130: ("Inside Lord Jabu-Jabu — 1F Aquatic Entrance", "stage_jabu_ooa_and_pearl_cave.py"),
    0x131: ("Inside Lord Jabu-Jabu — 1F Water Valve Hub", "stage_jabu_ooa_and_pearl_cave.py"),
    0x132: ("Inside Lord Jabu-Jabu — 1F Switch Hook Vault", "stage_jabu_ooa_and_pearl_cave.py"),
    0x133: ("Inside Lord Jabu-Jabu — 1F Pre-Boss Flooded Arena", "stage_jabu_ooa_and_pearl_cave.py"),
    0x134: ("Inside Lord Jabu-Jabu — 1F Mini-Boss Climax", "stage_jabu_ooa_and_pearl_cave.py"),
    0x135: ("Hall of Secrets Root Nexus — Root Hub", "stage_upcoming_dungeons_20261123.py"),
    0x136: ("Hall of Secrets Root Nexus — Torch Puzzle", "stage_upcoming_dungeons_20261123.py"),
    0x137: ("Hall of Secrets Root Nexus — Root Arena", "stage_upcoming_dungeons_20261123.py"),
    0x138: ("Hall of Secrets Root Nexus — Relic Vault", "stage_upcoming_dungeons_20261123.py"),
    0x139: ("Hall of Secrets Root Nexus — Minish Torch Gauntlet", "stage_upcoming_dungeons_20261123.py"),
    0x13A: ("Hall of Secrets Root Nexus — Root Sentinel Climax", "stage_upcoming_dungeons_20261123.py"),
    0x13B: ("OOSR v1 — Reserved Room $13B", "stage_expanded_rooms_and_ent85.py"),
    0x13C: ("Intro Docks Coastal Grotto — Push-Block Puzzle", "stage_upcoming_dungeons_20261123.py"),
    0x13D: ("Intro Docks Coastal Grotto — Current Hub", "stage_upcoming_dungeons_20261123.py"),
    0x13E: ("Intro Docks Coastal Grotto — Mini-Boss Climax", "stage_upcoming_dungeons_20261123.py"),
    0x13F: ("OOSR v1 — Reserved Room $13F", "stage_expanded_rooms_and_ent85.py"),
    0x140: ("Inside Lord Jabu-Jabu — B1 West Sump", "stage_jabu_ooa_and_pearl_cave.py"),
    0x141: ("Inside Lord Jabu-Jabu — B1 Current Channel", "stage_jabu_ooa_and_pearl_cave.py"),
    0x142: ("Inside Lord Jabu-Jabu — B1 Switch-Hook Basin", "stage_jabu_ooa_and_pearl_cave.py"),
    0x143: ("Inside Lord Jabu-Jabu — B1 Sunken Conduit", "stage_jabu_ooa_and_pearl_cave.py"),
    0x144: ("Inside Lord Jabu-Jabu — B1 Pearl Sanctuary", "stage_jabu_ooa_and_pearl_cave.py"),
    0x145: ("OOSR v2 — Reserved Room $145", "stage_jabu_ooa_and_pearl_cave.py"),
    0x146: ("OOSR v2 — Reserved Room $146", "stage_jabu_ooa_and_pearl_cave.py"),
    0x147: ("OOSR v2 — Reserved Room $147", "stage_jabu_ooa_and_pearl_cave.py"),
    0x148: ("OOSR v2 — Reserved Room $148", "stage_jabu_ooa_and_pearl_cave.py"),
    0x149: ("OOSR v2 — Reserved Room $149", "stage_jabu_ooa_and_pearl_cave.py"),
    0x14A: ("OOSR v2 — Reserved Room $14A", "stage_jabu_ooa_and_pearl_cave.py"),
    0x14B: ("OOSR v2 — Reserved Room $14B", "stage_jabu_ooa_and_pearl_cave.py"),
    0x14C: ("OOSR v2 — Reserved Room $14C", "stage_jabu_ooa_and_pearl_cave.py"),
    0x14D: ("OOSR v2 — Reserved Room $14D", "stage_jabu_ooa_and_pearl_cave.py"),
    0x14E: ("OOSR v2 — Reserved Room $14E", "stage_jabu_ooa_and_pearl_cave.py"),
    0x14F: ("OOSR v2 — Reserved Room $14F", "stage_jabu_ooa_and_pearl_cave.py"),
}

# Verified extended entrances beyond CSV 0..132.
EXTENDED_ENTRANCES: dict[int, tuple[str, str]] = {
    133: ("Wayward Village House (Ent $85)", "stage_expanded_rooms_and_ent85.py"),
    134: ("Wayward NE House", "stage_expanded_rooms_and_ent85.py"),
    158: ("Inside Lord Jabu-Jabu (Maw Entrance)", "stage_eon_jabu_quest.py"),
}

# Cross-check expectations for entrances 0..132 that currently retain vanilla/stale
# labels in project.yaze (reported as reviewable conflicts without clobbering).
ENTRANCE_CROSS_CHECKS: dict[int, tuple[str, str]] = {
    0x29: ("D8 Fractured Spire (Sky Tower Entrance)", "ShrineofSky.md"),
    0x71: ("Wind Tribe Temple (Entrance)", "stage_wind_tribe_temple_room.py"),
}

# Cross-check expectations for rooms where newer OOSR/OOSD proposals assign an
# alternate role while project.yaze holds a distinct valid label.
ROOM_CROSS_CHECKS: dict[int, tuple[str, str]] = {
    0x065: ("Wind Tribe Temple — 2F ($065)", "Data/dungeons/expanded_dungeons.json"),
    0x117: ("Submerged Sacred Pearl Grotto ($117)", "stage_jabu_ooa_and_pearl_cave.py"),
    0x128: ("Wayward NE House ($128)", "stage_expanded_rooms_and_ent85.py"),
    0x129: ("Loomi Sky Village — Home ($129)", "stage_upcoming_dungeons_20261123.py"),
}

# Vanilla-compatible item IDs 0..73 (matches extract_resource_labels.ITEM_LABELS)
BASE_ITEM_LABELS: dict[int, str] = {
    0x00: "Fighter Sword / Shield",
    0x01: "Master Sword",
    0x02: "Tempered Sword",
    0x03: "Golden Sword",
    0x04: "Fighter Shield",
    0x05: "Fire Shield",
    0x06: "Mirror Shield",
    0x07: "Fire Rod",
    0x08: "Ice Rod",
    0x09: "Hammer",
    0x0A: "Goldstar / Hookshot",
    0x0B: "Bow",
    0x0C: "Boomerang",
    0x0D: "Powder",
    0x0E: "Bee (Bottle)",
    0x0F: "Bombos",
    0x10: "Ether",
    0x11: "Quake",
    0x12: "Lamp",
    0x13: "Shovel",
    0x14: "Ocarina",
    0x15: "Roc's Feather",
    0x16: "Book of Secrets",
    0x17: "Bottle",
    0x18: "Cane of Somaria",
    0x19: "Cane of Byrna",
    0x1A: "Magic Cape",
    0x1B: "Magic Mirror / Mirror of Time",
    0x1C: "Portal Rod / Fishing Rod",
    0x1D: "Bombs (1)",
    0x1E: "Mushroom",
    0x1F: "Red Boomerang",
    0x20: "Red Potion (Bottle)",
    0x21: "Green Potion (Bottle)",
    0x22: "Blue Potion (Bottle)",
    0x23: "Red Potion",
    0x24: "Green Potion",
    0x25: "Blue Potion",
    0x26: "Bombs (10)",
    0x27: "Arrows (3)",
    0x28: "Arrows (10)",
    0x29: "Ether Magic",
    0x2A: "Bombs (30)",
    0x2B: "Arrows (30)",
    0x2C: "Silver Arrows",
    0x2D: "Rupees (20)",
    0x2E: "Pendant of Courage",
    0x2F: "Pendant of Power",
    0x30: "Pendant of Wisdom",
    0x31: "Bow and Silver Arrows",
    0x32: "Bottle (Medicine)",
    0x33: "Fairy (Bottle)",
    0x34: "Heart Container",
    0x35: "Heart Container (Sanctuary)",
    0x36: "Rupees (100)",
    0x37: "Rupees (50)",
    0x38: "Heart",
    0x39: "Arrow",
    0x3A: "Magic (10)",
    0x3B: "Rupees (300)",
    0x3C: "Rupees (20)",
    0x3D: "Bee (Good)",
    0x3E: "Crystal",
    0x3F: "Map",
    0x40: "Compass",
    0x41: "Big Key",
    0x42: "Small Key",
    0x43: "Piece of Heart",
    0x44: "Zora Mask",
    0x45: "Deku Mask",
    0x46: "Bunny Hood",
    0x47: "Stone Mask",
    0x48: "Wolf Mask",
    0x49: "Minish Mask",
}

BASE_MUSIC_LABELS: dict[int, str] = {
    0x01: "Triforce Opening",
    0x02: "Light World Overture",
    0x03: "Rain / Deku Tree Theme",
    0x04: "Bunny Link",
    0x05: "Kalyxo Village",
    0x06: "Legends Theme (Attract)",
    0x07: "Kakariko Village",
    0x08: "Mirror Warp",
    0x09: "Dark World (Eon Abyss)",
    0x0A: "Pulling the Master Sword",
    0x0B: "Fairy Theme",
    0x0C: "Chase / Fugitive",
    0x0D: "Skull Woods March",
    0x0E: "Minigame Theme",
    0x0F: "Intro Fanfare",
    0x10: "Hyrule Castle",
    0x11: "Light World Dungeon",
    0x12: "Cave Theme",
    0x13: "Boss Fanfare",
    0x14: "Sanctuary / Hall of Secrets",
    0x15: "Boss Battle",
    0x16: "Dark World Dungeon",
    0x17: "Fortune Teller",
    0x18: "Cave Theme (Alt)",
    0x19: "Zelda Rescue",
    0x1A: "Crystal Theme",
    0x1B: "Fairy Theme (Arpeggio)",
    0x1C: "Pre-Agahnim",
    0x1D: "Agahnim Escape",
    0x1E: "Pre-Ganon",
    0x1F: "Ganondorf the Thief",
    0xF1: "Fade Out",
}

# Bank-split custom song overrides documented in Music/all_music.asm and
# Overworld/great_sea_music.asm for explicit conflict/cross-check reporting.
MUSIC_BANK_NOTES: dict[int, str] = {
    0x0C: "UW slot $0C = WW Ganondorf Battle (OW $0C = Chase / Fugitive)",
    0x0D: "UW slot $0D = Custom Dungeon Theme (OW $0D = Skull Woods March)",
    0x0F: "UW slot $0F = Stone Tower Temple v2",
    0x10: "OW APU alias $10 = Great Sea (UW $10 = Hyrule Castle)",
    0x11: "OW APU alias $11 = Frozen Hyrule / Snowpeak (UW $11 = Light World Dungeon)",
    0x12: "OW APU alias $12 = Great Deku Tree Theme (UW $12 = Cave Theme)",
}


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class CandidateLabel:
    value: str
    source: str
    stale_patterns: tuple[re.Pattern[str], ...] = ()
    allow_replace_placeholder: bool = True


@dataclass
class LabelChange:
    section: str
    item_id: int
    kind: str  # "added" | "filled_placeholder" | "fixed_stale" | "conflict" | "normalized_key"
    old_value: str | None
    new_value: str
    source: str
    note: str = ""


@dataclass
class IniSection:
    name: str | None  # None for file preamble before first [section]
    header_line: str
    raw_lines: list[str]
    entries: dict[int, str] = field(default_factory=dict)
    legacy_hex_keys: list[tuple[str, int, str]] = field(default_factory=list)
    comments: list[str] = field(default_factory=list)


@dataclass
class SyncResult:
    project_path: Path
    before_counts: dict[str, int]
    after_counts: dict[str, int]
    changes: list[LabelChange]
    notes: list[str]
    proposed_text: str
    changed_text: bool
    manifest_path: Path | None
    plan_path: Path | None


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------

_SECTION_RE = re.compile(r"^\s*\[([^\]]+)\]\s*$")
_PLACEHOLDER_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "labels_overworld_map": (
        re.compile(r"^Special Area \d+$", re.I),
        re.compile(r"^Map [0-9A-Fa-f]+$", re.I),
        re.compile(r"^(?:Unassigned|Unused|Reserved)\b", re.I),
    ),
    "labels_room": (
        re.compile(r"^Room \$[0-9A-Fa-f]{3,4}$", re.I),
        re.compile(r"^Unassigned\s+[—-]\s+Room \$[0-9A-Fa-f]+$", re.I),
        re.compile(r"^Sky Tower\s+[—-]\s+Reserved Room \$[0-9A-Fa-f]+$", re.I),
        re.compile(r"^OOSR v[12]\s+[—-]\s+Reserved Room \$[0-9A-Fa-f]+$", re.I),
        re.compile(r"^(?:Unused|Empty|Unknown)\b", re.I),
    ),
    "labels_sprite": (
        re.compile(r"^Sprite [0-9A-Fa-f]+$", re.I),
        re.compile(r"^Reserved Sprite \$[0-9A-Fa-f]+$", re.I),
        re.compile(r"^Unused$", re.I),
    ),
    "labels_entrance": (
        re.compile(r"^Entrance [0-9A-Fa-f]+$", re.I),
        re.compile(r"^Empty(?:\s+Clone)?$", re.I),
    ),
    "labels_item": (re.compile(r"^(?:Item [0-9A-Fa-f]+|Null Item|Unused)$", re.I),),
    "labels_item_receipt": (re.compile(r"^(?:Receipt|Item) [0-9A-Fa-f]+$", re.I),),
    "labels_music": (re.compile(r"^(?:Music [0-9A-Fa-f]+|Unused)$", re.I),),
}

# Stale values that should always be upgraded to canonical names when matched.
_STALE_OVERRIDES: dict[str, dict[int, tuple[tuple[str, ...], str]]] = {
    "labels_overworld_map": {
        0x57: (
            ("Final Boss Chamber", "Final Area"),
            "Map $57 is Eon Abyss Lava Lands / Volcano Hole; Final Boss Kydreeok lives in Room $00 (Menu/menu_map_names.asm & oracle.plan.json).",
        ),
        0x84: (
            (
                "Sky Islands",
                "Sky Island",
                "Sky island drafts",
                "Wind Tribe Sacred Basin",
                "Wind Tribe Acropolis",
                "Special Area 5",
            ),
            "Sky v3 4-map separation designates $84 (decimal 132) as Expanded Grey Temple.",
        ),
        0x85: (
            (
                "Sky Islands",
                "Sky island drafts",
                "Wind Tribe Temple",
                "Wind Tribe Temple Sanctuary",
                "Special Area 6",
            ),
            "Sky v3 4-map separation designates $85 (decimal 133) as Wind Tribe Tower.",
        ),
        0x86: (
            (
                "Sky Islands",
                "Sky island drafts",
                "Loomi Sky Village",
                "Lava Lands",
                "Special Area 7",
            ),
            "Sky v3 4-map separation designates $86 (decimal 134) as Loomi Village.",
        ),
        0x87: (
            (
                "Sky Islands",
                "Sky island drafts",
                "The Aether Spire",
                "Aether Spire",
                "Final Boss Chamber",
                "Watchers building",
                "Special Area 8",
            ),
            "Sky v3 4-map separation designates $87 (decimal 135) as Sky Tower.",
        ),
    },
    "labels_item_receipt": {
        0x4D: (
            ("Switch Hook",),
            "Receipt $4D was reassigned to Gust Jar (extended_receipts.json legacy SwitchHookReceipt_Id alias); Switch Hook moved to Col 21 receipt $50 (80).",
        ),
    },
}


def parse_id(raw: str | int) -> int:
    """Parse decimal, 0x-prefixed, or $-prefixed integer IDs."""
    if isinstance(raw, int):
        return raw
    s = raw.strip()
    if s.lower().startswith("0x"):
        return int(s, 16)
    if s.startswith("$"):
        return int(s[1:], 16)
    return int(s, 10)


def is_placeholder_label(section: str, label: str) -> bool:
    """Return True when `label` is blank or an auto-generated placeholder."""
    stripped = label.strip()
    if not stripped:
        return True
    for pat in _PLACEHOLDER_PATTERNS.get(section, ()):
        if pat.match(stripped):
            return True
    return False


def parse_yaze_project(text: str) -> list[IniSection]:
    """Parse a `.yaze` INI file losslessly into ordered sections."""
    if "\r" in text.replace("\r\n", ""):
        raise ValueError("Input project file contains lone carriage returns (\\r); refusing unsafe write.")

    sections: list[IniSection] = []
    current = IniSection(name=None, header_line="", raw_lines=[])
    sections.append(current)

    for raw_line in text.splitlines():
        m = _SECTION_RE.match(raw_line)
        if m:
            sec_name = m.group(1).strip()
            current = IniSection(name=sec_name, header_line=raw_line, raw_lines=[])
            sections.append(current)
            continue

        current.raw_lines.append(raw_line)
        if current.name in MANAGED_SECTIONS:
            stripped = raw_line.strip()
            if not stripped:
                continue
            if stripped.startswith(("#", ";")):
                current.comments.append(raw_line)
                continue
            if "=" in raw_line:
                raw_k, raw_v = raw_line.split("=", 1)
                k_str = raw_k.strip()
                v_str = raw_v.strip()
                if k_str.lstrip("-").isdigit():
                    current.entries[int(k_str, 10)] = v_str
                else:
                    try:
                        parsed_k = parse_id(k_str)
                        current.legacy_hex_keys.append((k_str, parsed_k, v_str))
                    except ValueError:
                        current.comments.append(raw_line)

    return sections


def serialize_yaze_project(sections: list[IniSection]) -> str:
    """Serialize parsed sections deterministically while preserving unmanaged sections verbatim."""
    chunks: list[str] = []
    for idx, sec in enumerate(sections):
        if sec.name is None:
            chunks.extend(sec.raw_lines)
            continue

        if idx > 0 and chunks and chunks[-1] != "":
            chunks.append("")
        chunks.append(sec.header_line)

        if sec.name in MANAGED_SECTIONS:
            chunks.extend(sec.comments)
            for key_id in sorted(sec.entries):
                chunks.append(f"{key_id}={sec.entries[key_id]}")
        else:
            # Preserve exact unmanaged section contents (strip trailing blank padding; handled above)
            body = list(sec.raw_lines)
            while body and body[-1] == "":
                body.pop()
            chunks.extend(body)

    while chunks and chunks[-1] == "":
        chunks.pop()
    return "\n".join(chunks) + "\n"


def _read_json_if_exists(path: Path | None) -> Any | None:
    if path is None or not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Metadata graph collection
# ---------------------------------------------------------------------------

def _load_menu_map_asm(repo_root: Path) -> tuple[dict[int, str], dict[int, str]]:
    """Parse OverworldLocationNames & DarkWorldLocationNames from Menu/menu_map_names.asm."""
    asm_path = repo_root / "Menu" / "menu_map_names.asm"
    lw: dict[int, str] = {}
    dw: dict[int, str] = {}
    if not asm_path.is_file():
        return lw, dw

    table: str | None = None
    lw_idx = 0
    dw_idx = 0
    for line in asm_path.read_text(encoding="utf-8", errors="replace").splitlines():
        code = line.split(";", 1)[0].strip()
        if not code:
            continue
        if code.startswith("OverworldLocationNames:"):
            table = "lw"
            continue
        if code.startswith("DarkWorldLocationNames:"):
            table = "dw"
            continue
        if code.startswith("DungeonLocationNames:"):
            break
        if table in ("lw", "dw") and not code.startswith("macro "):
            m = re.search(r'"([^"]+)"', code)
            if not m:
                continue
            raw_txt = m.group(1)
            if table == "dw" and raw_txt == "_":
                continue
            cleaned = raw_txt.replace("_", " ").strip()
            cleaned = " ".join(w.capitalize() if w.isupper() else w for w in cleaned.split())
            if table == "lw" and lw_idx < 64:
                if cleaned:
                    lw[lw_idx] = cleaned
                lw_idx += 1
            elif table == "dw" and dw_idx < 64:
                if cleaned:
                    dw[0x40 + dw_idx] = cleaned
                dw_idx += 1
    return lw, dw


def _collect_overworld_labels(
    repo_root: Path,
    plan_data: dict[str, Any] | None,
) -> tuple[dict[int, CandidateLabel], list[str]]:
    candidates: dict[int, CandidateLabel] = {}
    notes: list[str] = []

    loc_reg = _read_json_if_exists(repo_root / "Data" / "location_registry.json") or {}
    ow_plan = _read_json_if_exists(repo_root / "Docs" / "Dev" / "Planning" / "overworld.json") or {}
    asm_lw, asm_dw = _load_menu_map_asm(repo_root)

    # 1. Start with Menu/menu_map_names.asm baseline for 0x00..0x7F
    for mid, name in asm_lw.items():
        candidates[mid] = CandidateLabel(name, "Menu/menu_map_names.asm")
    for mid, name in asm_dw.items():
        candidates[mid] = CandidateLabel(name, "Menu/menu_map_names.asm")

    # 2. Data/location_registry.json (canonical repo map registry)
    ow_areas = loc_reg.get("overworld_areas", {})
    for hex_id, name in ow_areas.get("light_world", {}).items():
        mid = parse_id(hex_id)
        candidates[mid] = CandidateLabel(name, "Data/location_registry.json")
    for hex_id, name in ow_areas.get("dark_world", {}).items():
        local = parse_id(hex_id)
        mid = local + 0x40 if local < 0x40 else local
        candidates[mid] = CandidateLabel(name, "Data/location_registry.json")

    # 3. Docs/Dev/Planning/overworld.json (captures 0x51 Connector, 0x58/0x60 Forest of Dreams, 0x75 Octobos, etc.)
    for area in ow_plan.get("areas", []):
        raw_id = area.get("area_id")
        name = (area.get("name") or "").strip()
        if raw_id is None or not name:
            continue
        mid = parse_id(raw_id)
        if mid == 0x57 and name == "Final Boss Chamber":
            # Stale legacy name in overworld.json — do not re-introduce it
            continue
        if mid not in candidates or mid in (0x51, 0x58, 0x59, 0x5E, 0x60, 0x61, 0x68, 0x69, 0x6A, 0x75):
            candidates[mid] = CandidateLabel(name, "Docs/Dev/Planning/overworld.json")

    # 4. Supplemental Eon Abyss entries (including 0x57 Volcano Hole fix, 0x5B, 0x5D, 0x6F)
    for mid, name in EON_ABYSS_SUPPLEMENTAL.items():
        if mid == 0x57 or mid not in candidates:
            candidates[mid] = CandidateLabel(name, "Eon Abyss / oracle.plan.json / Menu/menu_map_names.asm")

    # 5. Special Overworld 0x80..0xBF (including Sky v3 Combined 4-map separation $84..$87)
    for mid, name in SPECIAL_OVERWORLD_LABELS.items():
        src = (
            "Sky v3 4-map separation ($84-$87)"
            if 0x84 <= mid <= 0x87
            else "Overworld/special_overworld/edge_guard.asm & SpecialAreas/index.md"
        )
        candidates[mid] = CandidateLabel(name, src)

    # Record cross-check notes from oracle.plan.json if available
    if plan_data:
        for marker in plan_data.get("overworld", {}).get("markers", []):
            if marker.get("kind") == "planned" and marker.get("map"):
                notes.append(
                    f"Plan note for OW {marker['map']}: {marker.get('label')} ({marker.get('detail', '')[:80]})"
                )

    return candidates, notes


def _collect_sprite_labels(repo_root: Path) -> dict[int, CandidateLabel]:
    candidates: dict[int, CandidateLabel] = {}
    for sid, vname in enumerate(VANILLA_SPRITE_NAMES):
        candidates[sid] = CandidateLabel(vname, "ALTTP/Yaze vanilla sprite table")

    # Prefer live Sprites/registry.csv via generate_sprite_registry if available
    csv_path = repo_root / "Sprites" / "registry.csv"
    catalog_path = repo_root / "Data" / "sprite_catalog.json"
    yaze_custom: dict[str, str] = {}

    if csv_path.is_file():
        gen_dir = str(repo_root / "Scripts" / "Generate")
        if gen_dir not in sys.path:
            sys.path.insert(0, gen_dir)
        try:
            import generate_sprite_registry as gsr  # type: ignore

            catalog = gsr.build_catalog(gsr.load_registry(csv_path))
            yaze_custom = catalog.get("yaze_labels_sprite", {})
        except Exception:
            yaze_custom = {}

    if not yaze_custom:
        cat = _read_json_if_exists(catalog_path) or {}
        yaze_custom = cat.get("yaze_labels_sprite", {})

    for sid_str, label in yaze_custom.items():
        sid = int(sid_str)
        candidates[sid] = CandidateLabel(label, "Sprites/registry.csv (sprite_catalog)")

    return candidates


def _collect_item_receipt_labels(repo_root: Path) -> dict[int, CandidateLabel]:
    candidates: dict[int, CandidateLabel] = {}
    for rid, name in enumerate(BASE_ITEM_RECEIPTS):
        candidates[rid] = CandidateLabel(name, "ALTTP/Oracle receipt table ($00-$4B)")

    ext = _read_json_if_exists(repo_root / "Data" / "items" / "extended_receipts.json") or {}
    for rec in ext.get("receipts", []):
        rid = parse_id(rec["id"])
        name = (rec.get("name") or "").strip()
        if name:
            candidates[rid] = CandidateLabel(name, "Data/items/extended_receipts.json")
    return candidates


def _collect_item_labels(
    repo_root: Path,
    manifest_data: dict[str, Any] | None,
) -> tuple[dict[int, CandidateLabel], list[str]]:
    candidates: dict[int, CandidateLabel] = {
        iid: CandidateLabel(name, "Oracle item label table ($00-$49)")
        for iid, name in BASE_ITEM_LABELS.items()
    }
    ext = _read_json_if_exists(repo_root / "Data" / "items" / "extended_receipts.json") or {}
    for rec in ext.get("receipts", []):
        iid = parse_id(rec["id"])
        name = (rec.get("name") or "").strip()
        if name:
            candidates[iid] = CandidateLabel(name, "Data/items/extended_receipts.json ($4C-$5C)")

    notes: list[str] = []
    if manifest_data:
        sram_names = {
            v.get("name")
            for v in manifest_data.get("sram", {}).get("variables", [])
            if isinstance(v, dict)
        }
        for sym in (
            "GoldstarOwned",
            "GustJarOwned",
            "ClockworkBeetleOwned",
            "SwitchHookCol21Owned",
            "LensOfTruthOwned",
            "TempestHarpOwned",
            "BombchuOwned",
            "PortalRodOwned",
        ):
            if sym in sram_names:
                notes.append(f"hack_manifest.json verified SRAM symbol `{sym}`")
    return candidates, notes


def _collect_room_labels(
    repo_root: Path,
    plan_data: dict[str, Any] | None,
) -> tuple[dict[int, CandidateLabel], list[str]]:
    candidates: dict[int, CandidateLabel] = {}
    notes: list[str] = []

    # 1. Docs/Dev/Planning/oracle_room_labels.json (legacy baseline)
    orl = _read_json_if_exists(repo_root / "Docs" / "Dev" / "Planning" / "oracle_room_labels.json") or {}
    for k, v in orl.items():
        if not str(k).startswith("_") and isinstance(v, str) and v.strip():
            rid = parse_id(k)
            if not is_placeholder_label("labels_room", v):
                candidates[rid] = CandidateLabel(v.strip(), "Docs/Dev/Planning/oracle_room_labels.json")

    # 2. Data/location_registry.json dungeons / shrines / fortress / caves / special / houses / fairy_fountains
    loc_reg = _read_json_if_exists(repo_root / "Data" / "location_registry.json") or {}
    for dval in loc_reg.get("dungeons", {}).values():
        dname = dval.get("name", "")
        for rhex, rinfo in dval.get("rooms", {}).items():
            rid = parse_id(rhex)
            rname = (rinfo.get("name") or "").strip()
            rname = re.sub(r"\bRoom\s+0x([0-9A-Fa-f]+)\b", lambda m: f"Room ${int(m.group(1), 16):03X}", rname)
            if rname:
                candidates[rid] = CandidateLabel(f"{dname} — {rname}" if "—" not in rname and dname not in rname else rname, "Data/location_registry.json")
    for grp in ("shrines", "fortress", "caves", "special", "houses", "fairy_fountains"):
        for entry in loc_reg.get(grp, {}).values():
            if not isinstance(entry, dict):
                continue
            ename = (entry.get("name") or "").strip()
            if not ename:
                continue
            room_single = entry.get("room") or entry.get("entrance_room")
            if room_single is not None:
                rid = parse_id(room_single)
                candidates.setdefault(rid, CandidateLabel(f"{ename} — Room ${rid:03X}", "Data/location_registry.json"))
            rooms_val = entry.get("rooms")
            if isinstance(rooms_val, list):
                for rhex in rooms_val:
                    rid = parse_id(rhex)
                    candidates.setdefault(rid, CandidateLabel(f"{ename} — Room ${rid:03X}", "Data/location_registry.json"))

    # 3. Docs/Dev/Planning/dungeons.json (authoritative D1-D7, FOS, SOP, SOC, SOW names)
    dj = _read_json_if_exists(repo_root / "Docs" / "Dev" / "Planning" / "dungeons.json") or {}
    for d in dj.get("dungeons", []):
        dname = (d.get("name") or "").strip()
        for r in d.get("rooms", []):
            rid = parse_id(r["id"])
            rname = (r.get("name") or "").strip()
            if rname:
                candidates[rid] = CandidateLabel(rname, "Docs/Dev/Planning/dungeons.json")
            elif dname:
                candidates.setdefault(rid, CandidateLabel(f"{dname} — Room ${rid:03X}", "Docs/Dev/Planning/dungeons.json"))

    # 4. Data/dungeons/expanded_dungeons.json (OOSD wings; do not overwrite existing specific names)
    exp_d = _read_json_if_exists(repo_root / "Data" / "dungeons" / "expanded_dungeons.json") or {}
    for d in exp_d.get("dungeons", []):
        dname = (d.get("name") or "").strip()
        for rhex in d.get("rooms", []):
            rid = parse_id(rhex)
            if dname and rid not in candidates:
                candidates[rid] = CandidateLabel(f"{dname} — Room ${rid:03X}", "Data/dungeons/expanded_dungeons.json")

    # 5. Highest-specificity authored rooms (D8 Fractured Spire, Wind Tribe Temple, Jabu-Jabu,
    # Hall of Secrets Root Nexus, Intro Docks Coastal Grotto, Loomi Homes, Maple's Home)
    for rid, (name, src) in AUTHORED_ROOMS.items():
        candidates[rid] = CandidateLabel(name, src)

    if plan_data:
        route_obj = plan_data.get("route", {})
        items_list = route_obj.get("items", []) if isinstance(route_obj, dict) else []
        for item in items_list:
            if not isinstance(item, dict):
                continue
            where = item.get("where", "")
            m = re.search(r"\$([0-9A-Fa-f]{2,3})\b", where)
            if m and item.get("name"):
                rid = int(m.group(1), 16)
                if rid not in candidates:
                    notes.append(f"Plan route item `{item['name']}` references unmapped room `${rid:03X}` (`{where}`)")

    return candidates, notes


def _collect_entrance_labels(repo_root: Path) -> dict[int, CandidateLabel]:
    candidates: dict[int, CandidateLabel] = {}
    csv_path = repo_root / "Docs" / "Technical" / "Sheets" / "Oracle of Secrets Data Sheet - Rooms and Entrances.csv"
    if csv_path.is_file():
        with csv_path.open(encoding="utf-8", errors="replace") as f:
            reader = csv.reader(f)
            next(reader, None)
            for row in reader:
                if len(row) >= 2 and row[0].strip() and row[1].strip():
                    try:
                        eid = int(row[0].strip(), 16)
                    except ValueError:
                        continue
                    candidates[eid] = CandidateLabel(
                        row[1].strip(),
                        "Docs/Technical/Sheets/Oracle of Secrets Data Sheet - Rooms and Entrances.csv",
                    )

    for eid, (name, src) in EXTENDED_ENTRANCES.items():
        candidates[eid] = CandidateLabel(name, src)

    return candidates


def _collect_music_labels() -> tuple[dict[int, CandidateLabel], list[str]]:
    candidates = {
        mid: CandidateLabel(name, "Oracle/ALTTP music ID table")
        for mid, name in BASE_MUSIC_LABELS.items()
    }
    notes = [f"Music ${mid:02X} ({mid}): {note}" for mid, note in sorted(MUSIC_BANK_NOTES.items())]
    return candidates, notes


# ---------------------------------------------------------------------------
# Sync / merge engine
# ---------------------------------------------------------------------------

def _is_stale_match(section: str, item_id: int, existing_val: str) -> str | None:
    stale_spec = _STALE_OVERRIDES.get(section, {}).get(item_id)
    if not stale_spec:
        return None
    patterns, reason = stale_spec
    norm = existing_val.strip().lower()
    if any(norm == p.lower() for p in patterns):
        return reason
    return None


def sync_project_data(
    project_text: str,
    *,
    project_path: Path,
    repo_root: Path,
    manifest_path: Path | None = None,
    plan_path: Path | None = None,
) -> SyncResult:
    """Compute idempotent label sync against `project_text` without mutating disk."""
    manifest_data = _read_json_if_exists(manifest_path)
    plan_data = _read_json_if_exists(plan_path)

    sections = parse_yaze_project(project_text)
    by_name: dict[str, IniSection] = {s.name: s for s in sections if s.name is not None}

    # Ensure all 7 managed sections exist in canonical placement (right before [build]/[music] or end)
    if any(name not in by_name for name in MANAGED_SECTIONS):
        insert_idx = len(sections)
        for idx, s in enumerate(sections):
            if s.name in ("build", "music"):
                insert_idx = idx
                break
        for name in MANAGED_SECTIONS:
            if name not in by_name:
                new_sec = IniSection(name=name, header_line=f"[{name}]", raw_lines=[])
                sections.insert(insert_idx, new_sec)
                by_name[name] = new_sec
                insert_idx += 1

    ow_cand, ow_notes = _collect_overworld_labels(repo_root, plan_data)
    ent_cand = _collect_entrance_labels(repo_root)
    spr_cand = _collect_sprite_labels(repo_root)
    mus_cand, mus_notes = _collect_music_labels()
    itm_cand, itm_notes = _collect_item_labels(repo_root, manifest_data)
    rec_cand = _collect_item_receipt_labels(repo_root)
    rm_cand, rm_notes = _collect_room_labels(repo_root, plan_data)

    section_candidates: dict[str, dict[int, CandidateLabel]] = {
        "labels_overworld_map": ow_cand,
        "labels_entrance": ent_cand,
        "labels_sprite": spr_cand,
        "labels_music": mus_cand,
        "labels_item": itm_cand,
        "labels_item_receipt": rec_cand,
        "labels_room": rm_cand,
    }

    before_counts: dict[str, int] = {}
    after_counts: dict[str, int] = {}
    changes: list[LabelChange] = []

    for sec_name in MANAGED_SECTIONS:
        sec = by_name[sec_name]
        before_counts[sec_name] = len(sec.entries) + len(sec.legacy_hex_keys)

        # Normalize any legacy hex keys (`0x86`, `$86`) to canonical decimal keys first
        for raw_key, parsed_id, raw_val in sec.legacy_hex_keys:
            if parsed_id not in sec.entries:
                sec.entries[parsed_id] = raw_val
            changes.append(
                LabelChange(
                    section=sec_name,
                    item_id=parsed_id,
                    kind="normalized_key",
                    old_value=f"{raw_key}={raw_val}",
                    new_value=f"{parsed_id}={sec.entries[parsed_id]}",
                    source="Yaze decimal key normalization",
                    note="Converted non-decimal key to canonical decimal ID",
                )
            )
        sec.legacy_hex_keys.clear()

        candidates = section_candidates[sec_name]
        for item_id, cand in sorted(candidates.items()):
            existing = sec.entries.get(item_id)
            if existing is None or not existing.strip():
                sec.entries[item_id] = cand.value
                changes.append(
                    LabelChange(
                        section=sec_name,
                        item_id=item_id,
                        kind="added",
                        old_value=None,
                        new_value=cand.value,
                        source=cand.source,
                    )
                )
                continue

            if existing == cand.value:
                continue

            stale_reason = _is_stale_match(sec_name, item_id, existing)
            if stale_reason:
                sec.entries[item_id] = cand.value
                changes.append(
                    LabelChange(
                        section=sec_name,
                        item_id=item_id,
                        kind="fixed_stale",
                        old_value=existing,
                        new_value=cand.value,
                        source=cand.source,
                        note=stale_reason,
                    )
                )
                continue

            if cand.allow_replace_placeholder and is_placeholder_label(sec_name, existing):
                sec.entries[item_id] = cand.value
                changes.append(
                    LabelChange(
                        section=sec_name,
                        item_id=item_id,
                        kind="filled_placeholder",
                        old_value=existing,
                        new_value=cand.value,
                        source=cand.source,
                    )
                )
                continue

            # Valid existing scawful/project name differs from canonical source -> preserve & report conflict
            changes.append(
                LabelChange(
                    section=sec_name,
                    item_id=item_id,
                    kind="conflict",
                    old_value=existing,
                    new_value=cand.value,
                    source=cand.source,
                    note="Preserved existing project.yaze label; review recommended.",
                )
            )

        # Extra cross-checks for entrances/rooms where CSV/OOSD proposals differ from kept names
        cross_checks = (
            ENTRANCE_CROSS_CHECKS
            if sec_name == "labels_entrance"
            else (ROOM_CROSS_CHECKS if sec_name == "labels_room" else {})
        )
        for cid, (expected_name, src) in sorted(cross_checks.items()):
            existing = sec.entries.get(cid)
            if existing and existing != expected_name:
                changes.append(
                    LabelChange(
                        section=sec_name,
                        item_id=cid,
                        kind="conflict",
                        old_value=existing,
                        new_value=expected_name,
                        source=src,
                        note="Preserved existing project.yaze label; Oracle doc/proposal names an alternate role.",
                    )
                )

        after_counts[sec_name] = len(sec.entries)

    notes = ow_notes + mus_notes + itm_notes + rm_notes
    proposed_text = serialize_yaze_project(sections)
    return SyncResult(
        project_path=project_path,
        before_counts=before_counts,
        after_counts=after_counts,
        changes=changes,
        notes=notes,
        proposed_text=proposed_text,
        changed_text=(proposed_text != project_text),
        manifest_path=manifest_path if manifest_data is not None else None,
        plan_path=plan_path if plan_data is not None else None,
    )


# ---------------------------------------------------------------------------
# Diff formatting & atomic file I/O
# ---------------------------------------------------------------------------

def render_diff_markdown(result: SyncResult) -> str:
    """Format a concise, complete Markdown diff & conflict review report."""
    lines: list[str] = [
        "# Oracle of Secrets `project.yaze` Label Sync Diff & Audit",
        "",
        f"- **Target inspected:** `{result.project_path}`",
        f"- **Manifest cross-checked:** `{result.manifest_path}`" if result.manifest_path else "- **Manifest cross-checked:** _(none)_",
        f"- **Plan cross-checked:** `{result.plan_path}`" if result.plan_path else "- **Plan cross-checked:** _(none)_",
        f"- **Text changed:** `{result.changed_text}`",
        "",
        "> [!NOTE]",
        "> Yaze (`LookupProjectLabel` in `zelda3/resource_labels.cc`) indexes `[labels_*]` keys in **decimal** (`std::to_string(id)` first). In `[labels_overworld_map]`, key `86` is Eon Abyss `$56` (`Lava Lands`, kept) and `87` is Eon Abyss `$57` (`Final Boss Chamber` -> updated to `Lava Lands (Volcano Hole)`), while Sky v3 maps `$84..$87` are decimal keys `132=Expanded Grey Temple`, `133=Wind Tribe Tower`, `134=Loomi Village`, and `135=Sky Tower`.",
        "",
        "## Section Counts (Before -> After)",
        "",
        "| Section | Before | After | Added | Filled Placeholder | Fixed Stale | Conflicts (Preserved) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]

    for sec in MANAGED_SECTIONS:
        sec_changes = [c for c in result.changes if c.section == sec]
        lines.append(
            f"| `[{sec}]` | {result.before_counts[sec]} | {result.after_counts[sec]} | "
            f"{sum(c.kind == 'added' for c in sec_changes)} | "
            f"{sum(c.kind == 'filled_placeholder' for c in sec_changes)} | "
            f"{sum(c.kind == 'fixed_stale' for c in sec_changes)} | "
            f"{sum(c.kind == 'conflict' for c in sec_changes)} |"
        )

    for title, kind in (
        ("Stale / Legacy Labels Fixed", "fixed_stale"),
        ("Placeholder / Reserved Labels Replaced", "filled_placeholder"),
        ("Normalized Non-Decimal Keys", "normalized_key"),
        ("Conflicts & Reviewable Renames (Existing Labels Preserved)", "conflict"),
        ("Newly Populated Labels", "added"),
    ):
        matched = [c for c in result.changes if c.kind == kind]
        if not matched:
            continue
        lines.extend(["", f"## {title} ({len(matched)})", ""])
        by_sec: dict[str, list[LabelChange]] = {}
        for c in matched:
            by_sec.setdefault(c.section, []).append(c)
        for sec, items in by_sec.items():
            lines.append(f"### `[{sec}]` ({len(items)})")
            lines.append("")
            for c in items:
                hex_str = f"0x{c.item_id:03X}" if sec == "labels_room" else f"0x{c.item_id:02X}"
                if c.kind == "added":
                    lines.append(f"- `{c.item_id}` (`{hex_str}`): `+ {c.new_value}` _({c.source})_")
                elif c.kind == "conflict":
                    lines.append(
                        f"- `{c.item_id}` (`{hex_str}`): kept **`{c.old_value}`** vs candidate **`{c.new_value}`** _({c.source})_"
                        + (f" — {c.note}" if c.note else "")
                    )
                else:
                    lines.append(
                        f"- `{c.item_id}` (`{hex_str}`): `{c.old_value}` -> **`{c.new_value}`** _({c.source})_"
                        + (f" — {c.note}" if c.note else "")
                    )
            lines.append("")

    if result.notes:
        lines.extend(["## Cross-Check Notes (Music Bank Splits / Manifest / Plan)", ""])
        for note in result.notes:
            lines.append(f"- {note}")
        lines.append("")

    return "\n".join(lines)


def _atomic_write_text(dest: Path, text: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", dir=str(dest.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, dest)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def apply_sync(project_path: Path, proposed_text: str) -> Path | None:
    """Atomically write `proposed_text` to `project_path` after creating a `.bak` backup."""
    existing = project_path.read_text(encoding="utf-8")
    if existing == proposed_text:
        return None
    backup_path = project_path.with_name(project_path.name + ".bak")
    shutil.copy2(project_path, backup_path)
    _atomic_write_text(project_path, proposed_text)
    return backup_path


# ---------------------------------------------------------------------------
# CLI discovery & entrypoint
# ---------------------------------------------------------------------------

def resolve_manifest_path(explicit: Path | None, project_path: Path, repo_root: Path) -> Path | None:
    if explicit is not None:
        return explicit if explicit.is_file() else None
    candidates = [
        project_path.parent / "source-native" / "Roms" / "hack_manifest.json",
        project_path.parent / "Roms" / "hack_manifest.json",
        repo_root / "Roms" / "hack_manifest.json",
    ]
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def resolve_plan_path(explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit if explicit.is_file() else None
    return DEFAULT_PLAN_PATH if DEFAULT_PLAN_PATH.is_file() else None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--project",
        type=Path,
        default=DEFAULT_LIVE_PROJECT,
        help="Path to target project.yaze file",
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=DEFAULT_REPO_ROOT,
        help="Path to oracle-of-secrets repo root",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Optional path to hack_manifest.json",
    )
    parser.add_argument(
        "--plan",
        type=Path,
        default=None,
        help="Optional path to oracle.plan.json",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Check and compute sync without writing --project",
    )
    parser.add_argument(
        "--diff",
        action="store_true",
        help="Print human-readable Markdown diff report to stdout",
    )
    parser.add_argument(
        "--diff-out",
        type=Path,
        default=None,
        help="Write Markdown diff report to file",
    )
    parser.add_argument(
        "--out-proposed",
        type=Path,
        default=None,
        help="Write proposed synced project.yaze to an isolated path without modifying --project",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Atomically write synced labels back to --project (creates <project>.bak backup)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print machine-readable summary JSON to stdout",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.dry_run and args.apply:
        parser.error("--dry-run and --apply are mutually exclusive")

    project_path: Path = args.project.resolve()
    if not project_path.is_file():
        parser.error(f"Project file does not exist: {project_path}")

    repo_root: Path = args.repo_root.resolve()
    manifest_path = resolve_manifest_path(args.manifest, project_path, repo_root)
    plan_path = resolve_plan_path(args.plan)

    project_text = project_path.read_text(encoding="utf-8")
    result = sync_project_data(
        project_text,
        project_path=project_path,
        repo_root=repo_root,
        manifest_path=manifest_path,
        plan_path=plan_path,
    )

    diff_md = render_diff_markdown(result)

    if args.out_proposed is not None:
        _atomic_write_text(args.out_proposed, result.proposed_text)

    if args.diff_out is not None:
        _atomic_write_text(args.diff_out, diff_md)

    backup_written: Path | None = None
    if args.apply:
        backup_written = apply_sync(project_path, result.proposed_text)

    if args.diff:
        print(diff_md)
    elif args.json:
        payload = {
            "project": str(result.project_path),
            "changed": result.changed_text,
            "before_counts": result.before_counts,
            "after_counts": result.after_counts,
            "change_summary": {
                kind: sum(1 for c in result.changes if c.kind == kind)
                for kind in ("added", "filled_placeholder", "fixed_stale", "normalized_key", "conflict")
            },
            "backup": str(backup_written) if backup_written else None,
        }
        print(json.dumps(payload, indent=2))
    else:
        applied_str = (
            f"applied (backup={backup_written})"
            if args.apply and backup_written
            else ("applied (no-op, already synced)" if args.apply else "dry-run")
        )
        print(f"sync_project_labels [{applied_str}]: {project_path} changed={result.changed_text}")
        for sec in MANAGED_SECTIONS:
            print(f"  [{sec}]: {result.before_counts[sec]} -> {result.after_counts[sec]}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
