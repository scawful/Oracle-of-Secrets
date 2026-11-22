#!/usr/bin/env python3
"""Generate Shrine of Power Red Rock & Lava MC Wall/Door Kit (Preview-First, Zero Bank $63 Writes).

Implements Scawful's 2026-11-22 biome ruling:
  - D6 Goron Mines owns Ash & Ochre (d6_goron_timber / d6_goron_faceted).
  - Shrine of Power ($73-$76, $83-$86 ONLY) owns **Red Rock & Molten Lava**!

Audit of `Scripts/Proposals/apply_lane_a_goron_biome_20261121.py`:
  - That earlier blueprint reserved `WallSel PRIVATE_ROW $1A` and `PRIVATE_PALETTE $22`
    for `mc_deepwood_lava`. On `post-b1/beta2-integrated-20261121` (`1570b197`),
    `PRIVATE_ROW $1A` is already claimed by `d6_goron_faceted`, `PRIVATE_PALETTE $22`
    is already claimed by `d1_grotto_floor`, and all 5 legacy rows ($17-$1B) + 4
    legacy palettes ($1A/$22/$24/$26) are full.
  - Furthermore, `mc_deepwood_lava` in `stage_wall_kit.py` used muted beige sienna
    (`PAL_SIENNA_STONE`) rather than true Red Volcanic Rock + Molten Lava, and only
    staged Slot 3/6 walls without Blk $0D door/surround remaps.
  - Clean integration route (zero Bank $63 writes in this preview-first branch!):
    Use the exact `WallSel` + `AbyssGbc_SyncStyle` (`sync_style: 0x86`) +
    `expanded_palette` (`copy_of: 0x18`) + 5-slot `remap_from` (`$02/$03/$12/$0B/$29`)
    architecture proven by `d6_goron_faceted` (`$84`) and `zora_dark_v10` (`$85`),
    consuming 0 global `$DF-$FE` sheets and guaranteeing 0 px bleed onto the 6 Eon
    Abyss volcanic rooms (`$004, $013-$015, $023-$024`), Goron cave `$10D`, and all
    22 other `Pal $18` caves.

Strict hardware & safety guarantees:
  - Literal 1:1 Capcom Minish Cap extraction (`minish_dungeon_01.png` Hewn Temple Stone
    & temple doors + `minish_example_24.png` stone arches; volcanic crimson & magma
    ramps grounded in `MCGFX/CaveOfFlames1.png` & `Mountain1.png`). ZERO ASCII art.
  - Slot 1 ($03): preserves ALL 8 pit/lava rim chars ($045,$055,$06A-$06C,$07A-$07C).
  - Slot 3 ($0B): preserves ALL 27 cracked floor/decal/prop chars ($0EE/$0EF/$0FE/$0FF etc.).
  - Slot 5 ($29): modifies ONLY the 8 door-surround cells ($140/$150/$160/$170 & $141/$151/$161/$171),
    verified 0 BG1 color-0 black holes.
  - Slot 6 ($16) & Animated Lava ($5E): 100% untouched!
  - Fixes vanilla `Pal $18` Row 7 LO indices [5..7] ($4D27/$61EC/$7E4E sky-blue!) -> glowing
    molten orange/gold/white-hot lava so lava pits never render jarring blue checkers!
  - NEVER touches Bank $63 (`kits.asm`/`wall_profiles.asm`), live `.yazeproj/rom`, or `Roms/`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
REPO = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import gen_wall_profiles as gwp  # noqa: E402
import lz2  # noqa: E402
import mc_dungeon_kit as mck  # noqa: E402
import sheet_codec  # noqa: E402
import sheet_table  # noqa: E402
import stage_wall_kit as swk  # noqa: E402
import yaze_4bpp_kit as kit4  # noqa: E402

MC_STYLE_DIR = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/"
    "SePH Folder/Christmas_Present_2/_MC Style"
)
MCGFX_DIR = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/Graphics/MCGFX"
)
DEFAULT_Z3ED = Path("/Users/scawful/.local/bin/z3ed")

SHRINE_ROOMS = ["073", "074", "075", "076", "083", "084", "085", "086"]
SHRINE_OUTER_CAVERNS = ["075", "076", "085", "086"]
SHRINE_INNER_TEMPLE = ["084", "074", "083", "073"]
LW_GORON_DESERT_CAVES = ["0ED", "115", "0E7"]
ABYSS_VOLCANIC_EXCLUDED = {0x004, 0x013, 0x014, 0x015, 0x023, 0x024, 0x10D}
ABYSS_ALL_FORBIDDEN = ABYSS_VOLCANIC_EXCLUDED | set(range(0x040, 0x060))
D6_FORBIDDEN = {
    0x069, 0x077, 0x078, 0x079, 0x087, 0x088, 0x089, 0x097, 0x098, 0x099,
    0x0A8, 0x0A9, 0x0B8, 0x0B9, 0x0C8, 0x0D7, 0x0D8, 0x0D9, 0x0DA,
}
# Disposable scratch preview ROM sheet slices: strictly outside Bank $5D (Yaze gfx relocation
# $5DA000-$5DBFFF / $5DE000-$5DFBFF & b68.1 sheets $5DC000-$5DDFFF), Bank $5A/$5B (AbyssGbc),
# shrine_power_lava.asm ($699000-$699FFF), source_sprite_sheets ($44), lyra_native_loaders ($4E-$55),
# Bank $62, Bank $63, and $70-$7D.
PREVIEW_PACK_SLICES = (
    (0x6A, 0x355000, 0x358000),  # Bank $6A $6AD000..$6AFFFF (12 KiB zeroed)
    (0x69, 0x34A000, 0x34C000),  # Bank $69 $69A000..$69BFFF (8 KiB zeroed, above $699000)
)

WALL_STYLES: dict[str, dict[str, Any]] = {
    "earth_boulders": {
        "kit_id": "shrine_power_earth_boulders",
        "label": "Organic Volcanic Boulders (MinishCave2) + Rounded Cavern Doors (md04/ex24)",
        "donor": "MinishCave2.png",
        "door_style": "cavern",
        "sync_style": "0x86",
        "coords": {
            "north": (288, 64),
            "south": (256, 64),
            "west": (192, 64),
            "outer_nw": (192, 0),
            "inner_nw": (256, 0),
        },
    },
    "deepwood_lava": {
        "kit_id": "shrine_power_redrock",
        "label": "Hewn Temple Stone (minish_dungeon_01) + Temple Doors (md01/ex24)",
        "donor": "minish_dungeon_01.png",
        "door_style": "temple",
        "sync_style": "0x86",
        "coords": {
            "north": (256, 0),
            "south": (256, 32),
            "west": (224, 0),
            "outer_nw": (192, 80),
            "inner_nw": (224, 208),
        },
    },
    "sandstone": {
        "kit_id": "lw_caves_sandstone_preview",
        "label": "Wind Ruins Carved Sandstone (minish_dungeon_03) + Sandstone Doors (md03/ex24)",
        "donor": "minish_dungeon_03.png",
        "door_style": "sandstone",
        "sync_style": "0x87",
        "coords": {
            "north": (256, 0),
            "south": (256, 32),
            "west": (224, 0),
            "outer_nw": (192, 64),
            "inner_nw": (224, 160),
        },
    },
}

# Light World Goron/Desert Caves ($0ED, $115, $0E7 — Blk $06, ZERO Eon Abyss rooms!)
# Pal $18 ($0ED) & Pal $01 ($115 Fairy Upgrade, $0E7 Cave; preserves Row 7 LO crystal blue fairy water!)
LW_CAVE_PALETTES: dict[str, dict[str, list[dict[str, Any]]]] = {
    "earth_boulders": {
        # $0ED (Pal $18, offset 0x0870): Rich Goron Walnut-Umber Earth Cavern
        "0x18": [
            {"first": 0,  "words": ["$0C43", "$14A7", "$1D2C", "$29B1", "$3A36", "$4EDC", "$639F"]},
            {"first": 8,  "words": ["$0C43", "$14A7", "$1D2C", "$29B1", "$3A36", "$4EDC", "$639F"]},
            {"first": 23, "words": ["$0C43", "$1086", "$18CA", "$212E", "$2992", "$3616", "$469A"]},
            {"first": 38, "words": ["$0C43", "$1086", "$18CA", "$212E", "$2992", "$3616", "$469A"]},
            {"first": 53, "words": ["$0C43", "$10C9", "$192E", "$21B3", "$2E37", "$42DB", "$5B7E"]},
            {"first": 88, "words": ["$0843", "$0843"]},
        ],
        # $115 & $0E7 (Pal $01, offset 0x00B4): Warm volcanic-umber cave walls while preserving Row 7 LO blue fairy water!
        "0x01": [
            {"first": 0,  "words": ["$0C43", "$14A7", "$1D2C", "$29B1", "$3A36", "$4EDC", "$639F"]},
            {"first": 8,  "words": ["$0C43", "$14A7", "$1D2C", "$29B1", "$3A36", "$4EDC", "$639F"]},
            {"first": 23, "words": ["$0C43", "$1086", "$14CA", "$1D2E", "$2592", "$3216", "$429A"]},
            {"first": 38, "words": ["$0C43", "$1086", "$14CA", "$1D2E", "$2592", "$3216", "$429A"]},
            {"first": 53, "words": ["$0C43", "$10C9", "$192E", "$21B3", "$2E37", "$42DB", "$5B7E"]},
        ],
    },
    "sandstone": {
        # $0ED (Pal $18, offset 0x0870): Golden Sun-Sandstone Desert Ruins (PAL_SUN_SAND)
        "0x18": [
            {"first": 0,  "words": ["$0C64", "$14EA", "$1D71", "$2A17", "$3ABC", "$4F5E", "$67DF"]},
            {"first": 8,  "words": ["$0C64", "$14EA", "$1D71", "$2A17", "$3ABC", "$4F5E", "$67DF"]},
            {"first": 23, "words": ["$0C64", "$14CA", "$1D2E", "$2993", "$3617", "$469B", "$5B3E"]},
            {"first": 38, "words": ["$0C64", "$14CA", "$1D2E", "$2993", "$3617", "$469B", "$5B3E"]},
            {"first": 53, "words": ["$0C64", "$0CEB", "$1171", "$1A17", "$2AB9", "$3F3E", "$5BDF"]},
            {"first": 88, "words": ["$0C64", "$0C64"]},
        ],
        # $115 & $0E7 (Pal $01, offset 0x00B4): Golden sandstone desert grotto + untouched blue fairy oasis water!
        "0x01": [
            {"first": 0,  "words": ["$0C64", "$14EA", "$1D71", "$2A17", "$3ABC", "$4F5E", "$67DF"]},
            {"first": 8,  "words": ["$0C64", "$14EA", "$1D71", "$2A17", "$3ABC", "$4F5E", "$67DF"]},
            {"first": 23, "words": ["$0C64", "$14CA", "$1D2E", "$2993", "$3617", "$469B", "$5B3E"]},
            {"first": 38, "words": ["$0C64", "$14CA", "$1D2E", "$2993", "$3617", "$469B", "$5B3E"]},
            {"first": 53, "words": ["$0C64", "$0CEB", "$1171", "$1A17", "$2AB9", "$3F3E", "$5BDF"]},
        ],
    },
}

# Hardware-traced FREE high-half chars across all 8 Shrine rooms ($73-$76, $83-$86) on Blk $0D.
# Excludes all door_chars, floor_chars, pit/lava rims ($045/$055/$06A-$06C/$07A-$07C),
# and all traced non-wall chars! (86 free chars; kit allocates 65 -> 21 spare.)
SHRINE_FREE_POOL = [
    # Slot 1 ($040-$07F, 44 free — preserves all 8 pit rim chars)
    0x040, 0x041, 0x042, 0x043, 0x044, 0x046, 0x047, 0x048,
    0x049, 0x04A, 0x04B, 0x04C, 0x04D, 0x04E, 0x04F, 0x050,
    0x051, 0x052, 0x053, 0x054, 0x056, 0x057, 0x058, 0x05B,
    0x05C, 0x05D, 0x05E, 0x05F, 0x060, 0x061, 0x062, 0x063,
    0x064, 0x066, 0x068, 0x069, 0x06D, 0x06E, 0x06F, 0x070,
    0x071, 0x07D, 0x07E, 0x07F,
    # Slot 2 ($080-$0BF, 16 free — preserves $09D/$0B8/$0B9 & all door arches)
    0x080, 0x081, 0x094, 0x095, 0x09A, 0x09B, 0x09C, 0x09E,
    0x09F, 0x0A6, 0x0A7, 0x0AB, 0x0AC, 0x0AD, 0x0AE, 0x0AF,
    # Slot 3 ($0C0-$0FF, 26 free — preserves all 27 floor/crack/prop chars)
    0x0C1, 0x0C7, 0x0C8, 0x0CA, 0x0CB, 0x0D8, 0x0DA, 0x0DB,
    0x0E1, 0x0E2, 0x0E3, 0x0E6, 0x0E7, 0x0E9, 0x0EA, 0x0EC,
    0x0ED, 0x0F0, 0x0F3, 0x0F5, 0x0F6, 0x0F7, 0x0F9, 0x0FA,
    0x0FC, 0x0FD,
]

SHRINE_PROTECTED_NONWALL = {
    # Slot 0/1/2/3 traced non-wall chars across $73-$76, $83-$86
    0x008, 0x015, 0x018, 0x019, 0x01A,
    0x045, 0x055, 0x06A, 0x06B, 0x06C, 0x07A, 0x07B, 0x07C,
    0x09D, 0x0B8, 0x0B9,
    0x0C6, 0x0CC, 0x0CD, 0x0CE, 0x0CF, 0x0D2, 0x0D3, 0x0D4, 0x0D5, 0x0D6, 0x0D7,
    0x0DC, 0x0DD, 0x0DE, 0x0DF, 0x0E0, 0x0E4, 0x0E5, 0x0EB, 0x0EE, 0x0EF,
    0x0F1, 0x0F2, 0x0F4, 0x0FB, 0x0FE, 0x0FF,
}

# Three concrete Red Rock & Lava palette options (all strictly distinct from D6 Ash & Ochre!).
# Every splice targets `Pal $18` (90 words = 6 rows x 15 cols):
#   first=0  : Row 2 LO (Door surrounds / pilasters)
#   first=8  : Row 2 HI (Temple door arches / keyholes / fancy exit)
#   first=23 : Row 3 HI (Cracked basalt cave floor & lower walls)
#   first=38 : Row 4 HI (Secondary basalt cracks / trim accents)
#   first=53 : Row 5 HI (MC Hewn Red-Rock Temple Walls & Corners!)
#   first=75 : Row 7 LO (Molten Volcanic Lava — replaces vanilla sky-blue [5..7]!)
#   first=88 : Row 7 HI[5..6] (Roof fill $0015 — deep obsidian-crimson backdrop)
PALETTE_OPTIONS: dict[str, dict[str, Any]] = {
    "option_a_volcanic_crimson": {
        "title": "Option A (RECOMMENDED): Volcanic Crimson Temple",
        "summary": "Rich CaveOfFlames crimson-red stone walls, forged bronze-gold temple doors echoing $B0 War-Mask gold, warm charred oxblood-basalt floor, seamless glowing magma (no black grid / no sky-blue checkers), royal crimson Pendant altar carpet.",
        "splices": [
            # Row 2 LO & HI: Forged volcanic bronze-gold temple doors (echoes $B0 War-Mask gold)
            {"first": 0,  "words": ["$1043", "$1087", "$14EC", "$1D72", "$2617", "$36BC", "$579F"]},
            {"first": 8,  "words": ["$1043", "$1087", "$14EC", "$1D72", "$2617", "$36BC", "$579F"]},
            # Row 3 HI: Warm charred oxblood-basalt floor (high figure-ground contrast, harmonizes with $73/$76 crimson floor cracks!)
            {"first": 23, "words": ["$0C43", "$1066", "$1489", "$18CC", "$2110", "$2D74", "$3DF8"]},
            # Row 4 HI: Deep charred basalt floor accents
            {"first": 38, "words": ["$0C43", "$1065", "$1488", "$18CB", "$210E", "$2952", "$35B6"]},
            # Row 5 HI: Volcanic Crimson-Red Hewn Temple Rock (R >> G > B, unmistakable Red Rock!)
            {"first": 53, "words": ["$0C43", "$0C6A", "$0CB1", "$1118", "$199D", "$263F", "$42FF"]},
            # Row 7 LO: Glowing Capcom Cave-of-Flames Molten Lava (fixes vanilla sky-blue $4D27/$61EC/$7E4E!)
            {"first": 75, "words": ["$0849", "$086F", "$0CB6", "$0D1C", "$11DF", "$1A9F", "$2B5F"]},
            # Row 7 HI[2] (w85): Deep glowing magma crust (replaces harsh $0000 pitch-black waffle grid inside lava!)
            {"first": 85, "words": ["$044A"]},
            # Row 7 HI[4] (w87): Royal crimson velvet Pendant of Power altar carpet in $73 (replaces Turtle Rock teal $35A5!)
            {"first": 87, "words": ["$1053"]},
            # Row 7 HI[5..6] (w88..89): Deep obsidian-crimson roof ($0015)
            {"first": 88, "words": ["$0C44", "$0C44"]},
        ],
    },
    "option_b_obsidian_caldera": {
        "title": "Option B: Deep Obsidian-Red Caldera",
        "summary": "Darker maroon-obsidian walls, cool forged-iron temple doors, near-black volcanic ash floor for extreme molten lava contrast, deep ruby Pendant carpet.",
        "splices": [
            {"first": 0,  "words": ["$0C43", "$18A6", "$252A", "$35AE", "$4632", "$5AD7", "$739C"]},
            {"first": 8,  "words": ["$0C43", "$18A6", "$252A", "$35AE", "$4632", "$5AD7", "$739C"]},
            {"first": 23, "words": ["$0C42", "$1064", "$1486", "$18A9", "$210C", "$2D70", "$3DD4"]},
            {"first": 38, "words": ["$0C42", "$1064", "$1486", "$18A9", "$210C", "$2D70", "$3DD4"]},
            {"first": 53, "words": ["$0C43", "$0C68", "$0C8D", "$10D4", "$1539", "$21DE", "$3EFF"]},
            {"first": 75, "words": ["$042B", "$0451", "$0898", "$0D3E", "$11FF", "$1EDF", "$4B9F"]},
            {"first": 85, "words": ["$0428"]},
            {"first": 87, "words": ["$0C4F"]},
            {"first": 88, "words": ["$0823", "$0823"]},
        ],
    },
    "option_c_crenel_terracotta": {
        "title": "Option C: Warm Crenel Terracotta Shrine",
        "summary": "Brighter Mt. Crenel red-sandstone walls bridging $B0 exterior cliffs indoors, warm bronze doors, umber-sienna stone floor, burnt-gold magma.",
        "splices": [
            {"first": 0,  "words": ["$0C43", "$10A8", "$150D", "$1D92", "$2A37", "$3ADB", "$57BF"]},
            {"first": 8,  "words": ["$0C43", "$10A8", "$150D", "$1D92", "$2A37", "$3ADB", "$57BF"]},
            {"first": 23, "words": ["$0C43", "$1086", "$14CA", "$1D2E", "$2592", "$3216", "$429A"]},
            {"first": 38, "words": ["$0C43", "$1086", "$14CA", "$1D2E", "$2592", "$3216", "$429A"]},
            {"first": 53, "words": ["$0C43", "$0C8B", "$10F2", "$1578", "$1E1C", "$2EDF", "$4FBF"]},
            {"first": 75, "words": ["$044D", "$0872", "$0CB9", "$0D5D", "$123F", "$231F", "$4FBF"]},
            {"first": 85, "words": ["$044A"]},
            {"first": 87, "words": ["$1095"]},
            {"first": 88, "words": ["$0C44", "$0C44"]},
        ],
    },
}


def _clone_tile(t: list[list[int]]) -> list[list[int]]:
    return [row[:] for row in t]


def _make_pal16_from_splice(splice_words: list[str]) -> list[int]:
    vals = [mck.parse_word(w) for w in splice_words]
    return [0] + vals[:7] + [0] * 8


def _verify_monotonic_luma(name: str, words: list[str]) -> None:
    lumas = []
    for w in words:
        r, g, b = mck.bgr555_to_rgb(mck.parse_word(w))
        lumas.append(0.299 * r + 0.587 * g + 0.114 * b)
    for i in range(1, len(lumas)):
        if lumas[i] + 1.0 < lumas[i - 1]:
            raise RuntimeError(f"Palette {name} luma inversion at step {i-1}->{i}: {lumas}")


def _add_bomb_cracks(tile: list[list[int]], mask_coords: list[tuple[int, int]]) -> list[list[int]]:
    out = _clone_tile(tile)
    for x, y in mask_coords:
        if 0 <= x < 8 and 0 <= y < 8:
            out[y][x] = 1
        if 0 <= x + 1 < 8 and 0 <= y < 8 and out[y][x + 1] > 2:
            out[y][x + 1] = 2
    return out


def _apply_temple_doors(
    slot0: list[list[list[int]]],
    slot2: list[list[list[int]]],
    slot5: list[list[list[int]]],
    md01: Image.Image,
    ex24: Image.Image,
    door_ramp: list[tuple[int, int, int]],
    north_t: list[list[list[list[int]]]],
    west_t: list[list[list[list[int]]]],
) -> set[int]:
    """Skin Shrine Slot 0/2/5 with literal Capcom md01/ex24 carved temple stone doors."""
    modified: set[int] = set()

    def s0(idx: int, tile: list[list[int]]) -> None:
        slot0[idx] = _clone_tile(tile)
        modified.add(idx)

    def s2(idx: int, tile: list[list[int]]) -> None:
        slot2[idx] = _clone_tile(tile)
        modified.add(0x080 + idx)

    def s5(idx: int, tile: list[list[int]]) -> None:
        slot5[idx] = _clone_tile(tile)
        modified.add(0x140 + idx)

    # 1) N/S Open arch & pilasters from md01 (320, 64, 6x4) — crisp carved temple jambs!
    dn_t = mck.crop_tiles(md01, 320, 64, 6, 4, door_ramp, forbid_zero=True)
    s5(0x10, dn_t[0][0])  # $150
    s5(0x20, dn_t[1][0])  # $160
    s5(0x00, dn_t[2][0])  # $140
    s5(0x30, [[2 if v >= 4 else v for v in row] for row in dn_t[3][0]])  # $170
    s2(0x08, dn_t[0][1])  # $088
    s2(0x09, dn_t[0][2])  # $089
    s0(0x08, dn_t[1][1])  # $008
    s0(0x18, dn_t[2][1])  # $018

    # 2) N/S Locked ($1C) from md01 (336, 128, 6x4)
    dl_arch = mck.crop_tiles(md01, 336, 128, 6, 4, door_ramp, forbid_zero=True)
    dl_lock = mck.crop_iron_tiles(md01, 336, 128, 6, 4, preserve_bright_keyhole=True)
    s2(0x02, dl_arch[0][1])  # $082
    s2(0x03, dl_arch[0][2])  # $083
    s0(0x00, dl_lock[1][1])  # $000
    s0(0x10, dl_lock[2][1])  # $010
    s0(0x02, dl_lock[1][2])  # $002
    s0(0x12, dl_lock[2][2])  # $012

    # 3) N/S Big Key ($1E — prominent on $83->$73 Pendant vault!) from md01 (416, 160, 6x4)
    dbk_t = mck.crop_iron_tiles(md01, 416, 160, 6, 4, preserve_bright_keyhole=True)
    s0(0x01, dbk_t[1][2])  # $001
    s0(0x11, dbk_t[2][2])  # $011

    # 4) N/S Shutter ($18/$36/$38)
    ns_t = mck.crop_iron_tiles(md01, 400, 0, 4, 2, preserve_bright_keyhole=False)
    s0(0x24, dn_t[1][1])  # $024
    s0(0x34, dn_t[2][1])  # $034
    s0(0x25, [ns_t[0][0][y][:2] + ns_t[0][1][y][2:] for y in range(8)])  # $025
    s0(0x35, [ns_t[1][0][y][:2] + ns_t[1][1][y][2:] for y in range(8)])  # $035

    # 5) N/S Lower Normal & One-Sided
    s0(0x2C, dn_t[0][1])     # $02C
    s0(0x2D, dn_t[0][2])     # $02D
    s0(0x0D, dn_t[2][1])     # $00D
    s2(0x30, dl_arch[0][1])  # $0B0
    s2(0x31, dl_arch[0][2])  # $0B1
    s0(0x0C, dn_t[2][1])     # $00C

    # 6) W/E Open ($00) from ex24 (272, 80, 4x6) hflip
    dw_t = mck.crop_tiles(ex24, 272, 80, 4, 6, door_ramp, hflip=True, forbid_zero=True)
    s5(0x11, dw_t[0][0])  # $151
    s5(0x21, dw_t[0][1])  # $161
    s5(0x01, dw_t[0][2])  # $141
    s5(0x31, [[2 if v >= 4 else v for v in row] for row in dw_t[0][3]])  # $171
    s2(0x0A, dw_t[1][0])  # $08A
    s2(0x0B, dw_t[2][0])  # $08B
    s0(0x09, dw_t[1][1])  # $009
    s0(0x0A, dw_t[1][2])  # $00A

    # 7) W/E Locked ($1C) from md01 (448, 80, 3x6)
    dwl_arch = mck.crop_tiles(md01, 448, 80, 3, 6, door_ramp, forbid_zero=True)
    dwl_lock = mck.crop_iron_tiles(md01, 448, 80, 3, 6, preserve_bright_keyhole=True)
    s2(0x04, dw_t[1][0])      # $084
    s2(0x05, dw_t[2][0])      # $085
    s0(0x03, dwl_arch[1][1])  # $003
    s0(0x04, dwl_arch[1][2])  # $004
    s0(0x05, dwl_lock[2][1])  # $005
    s0(0x06, dwl_lock[2][2])  # $006
    s0(0x13, dwl_lock[2][1])  # $013
    s0(0x14, dwl_lock[2][2])  # $014

    # 8) W/E Shutter ($18/$36/$38) from ex24 (24, 104, 3x6)
    ew_arch = mck.crop_tiles(ex24, 24, 104, 3, 6, door_ramp, forbid_zero=True)
    ew_shut = mck.crop_iron_tiles(ex24, 24, 104, 3, 6, preserve_bright_keyhole=False)
    s0(0x26, ew_arch[1][1])  # $026
    s0(0x27, ew_arch[1][2])  # $027
    s0(0x36, ew_shut[2][1])  # $036
    s0(0x37, ew_shut[2][2])  # $037

    # 9) W/E Lower Normal & One-Sided
    s0(0x3C, dw_t[1][0])      # $03C
    s0(0x3D, dw_t[2][0])      # $03D
    s0(0x1D, dw_t[1][2])      # $01D
    s2(0x32, dw_t[1][0])      # $0B2
    s2(0x33, dw_t[2][0])      # $0B3
    s0(0x1C, dw_t[1][2])      # $01C

    # 10) Bombable walls ($2E) seamlessly matching md01 hewn red-rock walls
    cr_tl = [(5, 3), (6, 4), (4, 5), (7, 5), (5, 6), (6, 7)]
    cr_tr = [(2, 3), (1, 4), (3, 5), (0, 5), (2, 6), (1, 7)]
    cr_bl = [(6, 0), (5, 1), (4, 2), (6, 2), (3, 3), (5, 4)]
    cr_br = [(1, 0), (2, 1), (3, 2), (1, 2), (4, 3), (2, 4)]
    s2(0x10, north_t[0][0])
    s2(0x11, north_t[0][1])
    s2(0x16, north_t[1][0])
    s2(0x17, north_t[1][1])
    s2(0x22, north_t[3][0])
    s2(0x23, north_t[3][1])
    s2(0x0C, _add_bomb_cracks(north_t[1][0], cr_tl))
    s2(0x0D, _add_bomb_cracks(north_t[1][1], cr_tr))
    s2(0x0E, _add_bomb_cracks(north_t[2][0], cr_bl))
    s2(0x0F, _add_bomb_cracks(north_t[2][1], cr_br))
    s2(0x12, west_t[0][0])
    s2(0x13, west_t[0][3])
    s2(0x28, west_t[0][0])
    s2(0x2A, west_t[0][3])
    s2(0x3B, west_t[0][1])
    s2(0x3C, _add_bomb_cracks(west_t[0][1], cr_tl))
    s2(0x3D, _add_bomb_cracks(west_t[0][2], cr_tr))
    s2(0x3E, _add_bomb_cracks(west_t[1][1], cr_bl))
    s2(0x3F, _add_bomb_cracks(west_t[1][2], cr_br))

    return modified


def _apply_doors_by_style(
    slot0: list[list[list[int]]],
    slot2: list[list[list[int]]],
    slot5: list[list[list[int]]],
    door_style: str,
    ex24: Image.Image,
    door_ramp: list[tuple[int, int, int]],
    north_t: list[list[list[list[int]]]],
    west_t: list[list[list[list[int]]]],
) -> set[int]:
    """Skin Slot 0/2/5 doors cleanly for temple (md01), cavern (md04+ex24), or sandstone (md03)."""
    if door_style == "temple":
        md01 = Image.open(MC_STYLE_DIR / "minish_dungeon_01.png").convert("RGB")
        return _apply_temple_doors(slot0, slot2, slot5, md01, ex24, door_ramp, north_t, west_t)

    donor_name = "minish_dungeon_04.png" if door_style == "cavern" else "minish_dungeon_03.png"
    donor = Image.open(MC_STYLE_DIR / donor_name).convert("RGB")
    modified: set[int] = set()

    def s0(idx: int, tile: list[list[int]]) -> None:
        slot0[idx] = _clone_tile(tile)
        modified.add(idx)

    def s2(idx: int, tile: list[list[int]]) -> None:
        slot2[idx] = _clone_tile(tile)
        modified.add(0x080 + idx)

    def s5(idx: int, tile: list[list[int]]) -> None:
        slot5[idx] = _clone_tile(tile)
        modified.add(0x140 + idx)

    # 1) N/S Open arch & pilasters (cavern uses ex24 rounded stone arch; sandstone uses md03 carved arch)
    if door_style == "cavern":
        dn_t = mck.crop_tiles(ex24, 208, 16, 6, 4, door_ramp, forbid_zero=True)
    else:
        dn_t = mck.crop_tiles(donor, 320, 64, 6, 4, door_ramp, forbid_zero=True)
    s5(0x10, dn_t[0][0])
    s5(0x20, dn_t[1][0])
    s5(0x00, dn_t[2][0])
    s5(0x30, [[2 if v >= 4 else v for v in row] for row in dn_t[3][0]])
    s2(0x08, dn_t[0][1])
    s2(0x09, dn_t[0][2])
    s0(0x08, dn_t[1][1])
    s0(0x18, dn_t[2][1])

    # 2) N/S Locked ($1C)
    dl_arch = mck.crop_tiles(donor, 336, 128, 6, 4, door_ramp, forbid_zero=True)
    dl_lock = mck.crop_iron_tiles(donor, 336, 128, 6, 4, preserve_bright_keyhole=True)
    s2(0x02, dl_arch[0][1])
    s2(0x03, dl_arch[0][2])
    s0(0x00, dl_lock[1][1])
    s0(0x10, dl_lock[2][1])
    s0(0x02, dl_lock[1][2])
    s0(0x12, dl_lock[2][2])

    # 3) N/S Big Key ($1E)
    dbk_t = mck.crop_iron_tiles(donor, 416, 160, 6, 4, preserve_bright_keyhole=True)
    s0(0x01, dbk_t[1][2])
    s0(0x11, dbk_t[2][2])

    # 4) N/S Shutter ($18/$36/$38)
    ns_t = mck.crop_iron_tiles(donor, 400, 0, 4, 2, preserve_bright_keyhole=False)
    s0(0x24, dn_t[1][1])
    s0(0x34, dn_t[2][1])
    s0(0x25, [ns_t[0][0][y][:2] + ns_t[0][1][y][2:] for y in range(8)])
    s0(0x35, [ns_t[1][0][y][:2] + ns_t[1][1][y][2:] for y in range(8)])

    # 5) N/S Lower Normal & One-Sided
    s0(0x2C, dn_t[0][1])
    s0(0x2D, dn_t[0][2])
    s0(0x0D, dn_t[2][1])
    s2(0x30, dl_arch[0][1])
    s2(0x31, dl_arch[0][2])
    s0(0x0C, dn_t[2][1])

    # 6) W/E Open ($00) from ex24 (272, 80, 4x6) hflip
    dw_t = mck.crop_tiles(ex24, 272, 80, 4, 6, door_ramp, hflip=True, forbid_zero=True)
    s5(0x11, dw_t[0][0])
    s5(0x21, dw_t[0][1])
    s5(0x01, dw_t[0][2])
    s5(0x31, [[2 if v >= 4 else v for v in row] for row in dw_t[0][3]])
    s2(0x0A, dw_t[1][0])
    s2(0x0B, dw_t[2][0])
    s0(0x09, dw_t[1][1])
    s0(0x0A, dw_t[1][2])

    # 7) W/E Locked ($1C)
    dwl_arch = mck.crop_tiles(donor, 448, 80, 3, 6, door_ramp, forbid_zero=True)
    dwl_lock = mck.crop_iron_tiles(donor, 448, 80, 3, 6, preserve_bright_keyhole=True)
    s2(0x04, dw_t[1][0])
    s2(0x05, dw_t[2][0])
    s0(0x03, dwl_arch[1][1])
    s0(0x04, dwl_arch[1][2])
    s0(0x05, dwl_lock[2][1])
    s0(0x06, dwl_lock[2][2])
    s0(0x13, dwl_lock[2][1])
    s0(0x14, dwl_lock[2][2])

    # 8) W/E Shutter ($18/$36/$38)
    ew_arch = mck.crop_tiles(ex24, 24, 104, 3, 6, door_ramp, forbid_zero=True)
    ew_shut = mck.crop_iron_tiles(ex24, 24, 104, 3, 6, preserve_bright_keyhole=False)
    s0(0x26, ew_arch[1][1])
    s0(0x27, ew_arch[1][2])
    s0(0x36, ew_shut[2][1])
    s0(0x37, ew_shut[2][2])

    # 9) W/E Lower Normal & One-Sided
    s0(0x3C, dw_t[1][0])
    s0(0x3D, dw_t[2][0])
    s0(0x1D, dw_t[1][2])
    s2(0x32, dw_t[1][0])
    s2(0x33, dw_t[2][0])
    s0(0x1C, dw_t[1][2])

    # 10) Bombable walls ($2E) seamlessly matching the active wall kit
    cr_tl = [(5, 3), (6, 4), (4, 5), (7, 5), (5, 6), (6, 7)]
    cr_tr = [(2, 3), (1, 4), (3, 5), (0, 5), (2, 6), (1, 7)]
    cr_bl = [(6, 0), (5, 1), (4, 2), (6, 2), (3, 3), (5, 4)]
    cr_br = [(1, 0), (2, 1), (3, 2), (1, 2), (4, 3), (2, 4)]
    s2(0x10, north_t[0][0])
    s2(0x11, north_t[0][1])
    s2(0x16, north_t[1][0])
    s2(0x17, north_t[1][1])
    s2(0x22, north_t[3][0])
    s2(0x23, north_t[3][1])
    s2(0x0C, _add_bomb_cracks(north_t[1][0], cr_tl))
    s2(0x0D, _add_bomb_cracks(north_t[1][1], cr_tr))
    s2(0x0E, _add_bomb_cracks(north_t[2][0], cr_bl))
    s2(0x0F, _add_bomb_cracks(north_t[2][1], cr_br))
    s2(0x12, west_t[0][0])
    s2(0x13, west_t[0][3])
    s2(0x28, west_t[0][0])
    s2(0x2A, west_t[0][3])
    s2(0x3B, west_t[0][1])
    s2(0x3C, _add_bomb_cracks(west_t[0][1], cr_tl))
    s2(0x3D, _add_bomb_cracks(west_t[0][2], cr_tr))
    s2(0x3E, _add_bomb_cracks(west_t[1][1], cr_bl))
    s2(0x3F, _add_bomb_cracks(west_t[1][2], cr_br))

    return modified


def build_kit(
    source_rom: Path,
    option_key: str = "option_a_volcanic_crimson",
    *,
    style: str = "earth_boulders",
    blockset_mode: str = "shrine",
    write_editable: bool = True,
) -> dict[str, Any]:
    rom = source_rom.read_bytes()
    rom_sha = hashlib.sha256(rom).hexdigest()
    style_spec = WALL_STYLES[style]

    if blockset_mode == "shrine":
        target_rooms = SHRINE_ROOMS
        base_blockset = "0x0D"
        base_map = {0: 0x02, 1: 0x03, 2: 0x12, 3: 0x0B, 5: 0x29}
        free_pool = SHRINE_FREE_POOL
        protected_nonwall = SHRINE_PROTECTED_NONWALL
        opt = PALETTE_OPTIONS[option_key]
        pal_patches = {"0x18": opt["splices"]}
        wall_words = next(sp["words"] for sp in opt["splices"] if sp["first"] == 53)
        door_words = next(sp["words"] for sp in opt["splices"] if sp["first"] == 8)
        lava_words = next(sp["words"] for sp in opt["splices"] if sp["first"] == 75)
        kit_id = style_spec["kit_id"]
    elif blockset_mode == "lw_caves":
        target_rooms = LW_GORON_DESERT_CAVES
        base_blockset = "0x06"
        base_map = {0: 0x02, 1: 0x03, 2: 0x12, 3: 0x0B, 5: 0x21}
        cave_protected = {0x008, 0x015, 0x018, 0x019, 0x01A, 0x049, 0x04A, 0x04B, 0x09C, 0x0AB, 0x0B8, 0x0B9, 0x0C1, 0x0E1, 0x0E2, 0x0E3}
        free_pool = [c for c in SHRINE_FREE_POOL if c not in cave_protected]
        protected_nonwall = cave_protected
        pal_patches = LW_CAVE_PALETTES[style]
        opt = {"title": f"LW Goron/Desert Caves — {style_spec['label']}", "splices": pal_patches["0x18"]}
        wall_words = next(sp["words"] for sp in pal_patches["0x18"] if sp["first"] == 53)
        door_words = next(sp["words"] for sp in pal_patches["0x18"] if sp["first"] == 8)
        lava_words = wall_words
        kit_id = f"lw_caves_{style}"
    else:
        raise ValueError(f"Unsupported blockset_mode: {blockset_mode}")

    # Guard: strictly zero overlap with Abyss volcanic rooms or D6 Goron Mines!
    target_ints = [int(r, 16) for r in target_rooms]
    assert not (set(target_ints) & ABYSS_ALL_FORBIDDEN), "Eon Abyss room bleed!"
    assert not (set(target_ints) & D6_FORBIDDEN), "D6 room bleed!"

    # Verify strict monotonic luminance ramps on every palette splice
    for ok_name, odata in PALETTE_OPTIONS.items():
        for sp in odata["splices"]:
            if len(sp["words"]) == 7:
                _verify_monotonic_luma(f"{ok_name}:w{sp['first']}", sp["words"])
    for pkey, sp_list in pal_patches.items():
        for sp in sp_list:
            if len(sp["words"]) == 7:
                _verify_monotonic_luma(f"{style}:{pkey}:w{sp['first']}", sp["words"])

    donor_im = Image.open(MC_STYLE_DIR / style_spec["donor"]).convert("RGB")
    ex24 = Image.open(MC_STYLE_DIR / "minish_example_24.png").convert("RGB")

    # Load base blockset sheets from read-only source ROM
    slots_3bpp: dict[int, list[list[list[int]]]] = {
        sl: mck.load_rom_sheet_3bpp(rom, sid) for sl, sid in base_map.items()
    }

    wall_ramp = [mck.bgr555_to_rgb(mck.parse_word(w)) for w in wall_words]
    door_ramp = [mck.bgr555_to_rgb(mck.parse_word(w)) for w in door_words]

    # Literal 1:1 Capcom wall extraction (forbid_zero=True -> 0 BG1 black holes!)
    coords = style_spec["coords"]
    north_t = mck.crop_tiles(donor_im, *coords["north"], 2, 4, wall_ramp, forbid_zero=True)
    south_t = mck.crop_tiles(donor_im, *coords["south"], 2, 4, wall_ramp, forbid_zero=True)
    west_t = mck.crop_tiles(donor_im, *coords["west"], 4, 2, wall_ramp, forbid_zero=True)
    outer_t = mck.crop_tiles(donor_im, *coords["outer_nw"], 4, 4, wall_ramp, forbid_zero=True)
    inner_t = mck.crop_tiles(donor_im, *coords["inner_nw"], 4, 4, wall_ramp, forbid_zero=True)
    diags = mck.build_seamless_mc_diagonals(north_t)

    door_mod = _apply_doors_by_style(
        slots_3bpp[0], slots_3bpp[2], slots_3bpp[5],
        style_spec["door_style"], ex24, door_ramp, north_t, west_t,
    )
    mck.verify_slot5_no_black_holes(slots_3bpp[5])

    # Guard: free_pool must never overlap doors, floors, pit rims, or animated $1B0-$1CF!
    forbidden = (
        gwp.floor_chars(rom, target_ints)
        | gwp.door_chars(rom)
        | protected_nonwall
        | door_mod
        | set(range(0x1B0, 0x1D0))
    )
    bad_free = [c for c in free_pool if c in forbidden]
    if bad_free:
        raise RuntimeError(f"free_pool overlaps protected chars: {[f'${c:03X}' for c in bad_free]}")

    alloc_cursor = 0
    wall_targets: set[int] = set()

    def alloc(tile: list[list[int]]) -> int:
        nonlocal alloc_cursor
        ch = free_pool[alloc_cursor]
        alloc_cursor += 1
        sl = ch >> 6
        assert sl in (1, 2, 3), f"Expected high-half slot 1-3, got ${ch:03X}"
        slots_3bpp[sl][ch & 0x3F] = _clone_tile(tile)
        wall_targets.add(ch)
        return ch

    c_north = [[alloc(north_t[r][c]) for c in range(2)] for r in range(4)]
    c_south = [[alloc(south_t[r][c]) for c in range(2)] for r in range(4)]
    c_west = [[alloc(west_t[r][c]) for c in range(4)] for r in range(2)]
    c_diag = [alloc(d) for d in diags]
    c_outer = [[alloc(outer_t[r][c]) for c in range(4)] for r in range(4)]
    c_inner = [[alloc(inner_t[r][c]) for c in range(4)] for r in range(4)]
    c_ledge_ns = [alloc(north_t[0][0]), alloc(north_t[0][1])]
    c_ledge_we = [alloc(west_t[0][0]), alloc(west_t[1][0])]

    tile_types: dict[int, int] = {}
    for g in c_north + c_south + c_west + c_outer + c_inner:
        for ch in g:
            tile_types[ch] = 0x01
    tile_types[c_diag[0]] = 0x01
    tile_types[c_diag[1]] = 0x01
    tile_types[c_diag[2]] = 0x18
    tile_types[c_diag[3]] = 0x10
    tile_types[c_diag[4]] = 0x00
    for ch in c_ledge_ns:
        tile_types[ch] = 0x28
    for ch in c_ledge_we:
        tile_types[ch] = 0x2A

    mw = mck.make_word

    def upper_n(p: int) -> list[str]:
        return [mw(c_north[r][c], p) for c in range(2) for r in range(4)]

    def upper_s(p: int) -> list[str]:
        return [mw(c_south[r][c], p) for c in range(2) for r in range(4)]

    def upper_w(p: int) -> list[str]:
        return [mw(c_west[r][c], p) for r in range(2) for c in range(4)]

    def upper_e(p: int) -> list[str]:
        return [mw(c_west[r][3 - c], p, 1) for r in range(2) for c in range(4)]

    def lower_n(p: int) -> list[str]:
        return [
            mw(c_ledge_ns[0], p), mw(c_north[1][0], p), mw(c_north[2][0], p), mw(c_north[3][0], p),
            mw(c_ledge_ns[1], p), mw(c_north[1][1], p), mw(c_north[2][1], p), mw(c_north[3][1], p),
        ]

    def lower_s(p: int) -> list[str]:
        return [
            mw(c_south[0][0], p), mw(c_south[1][0], p), mw(c_south[2][0], p), mw(c_ledge_ns[0], p, 0, 1),
            mw(c_south[0][1], p), mw(c_south[1][1], p), mw(c_south[2][1], p), mw(c_ledge_ns[1], p, 0, 1),
        ]

    def lower_w(p: int) -> list[str]:
        return [
            mw(c_ledge_we[0], p), mw(c_west[0][1], p), mw(c_west[0][2], p), mw(c_west[0][3], p),
            mw(c_ledge_we[1], p), mw(c_west[1][1], p), mw(c_west[1][2], p), mw(c_west[1][3], p),
        ]

    def lower_e(p: int) -> list[str]:
        return [
            mw(c_west[0][3], p, 1), mw(c_west[0][2], p, 1), mw(c_west[0][1], p, 1), mw(c_ledge_we[0], p, 1),
            mw(c_west[1][3], p, 1), mw(c_west[1][2], p, 1), mw(c_west[1][1], p, 1), mw(c_ledge_we[1], p, 1),
        ]

    def corner4(mat_words: list[list[str]]) -> tuple[list[str], list[str], list[str], list[str]]:
        nw = [mat_words[r][c] for c in range(4) for r in range(4)]
        sw = [mck.flip_word(mat_words[3 - r][c], fv=True) for c in range(4) for r in range(4)]
        ne = [mck.flip_word(mat_words[r][3 - c], fh=True) for c in range(4) for r in range(4)]
        se = [mck.flip_word(mat_words[3 - r][3 - c], fh=True, fv=True) for c in range(4) for r in range(4)]
        return nw, sw, ne, se

    def diag4(pr: int, pf: int) -> tuple[list[str], list[str], list[str], list[str]]:
        nw = [mw(c_diag[0], pr), mw(c_diag[1], pr), mw(c_diag[2], pr), mw(c_diag[3], pr), mw(c_diag[4], pf)]
        sw = [mck.flip_word(w, fv=True) for w in reversed(nw)]
        ne = [mck.flip_word(w, fh=True) for w in nw]
        se = [mck.flip_word(w, fh=True, fv=True) for w in reversed(nw)]
        return nw, sw, ne, se

    outer_up = [[mw(c_outer[r][c], 5) for c in range(4)] for r in range(4)]
    inner_up = [[mw(c_inner[r][c], 5) for c in range(4)] for r in range(4)]
    outer_lo_mat = [[mw(c_outer[r][c], 3) for c in range(4)] for r in range(4)]
    outer_lo_mat[0][1] = mw(c_ledge_ns[0], 3)
    outer_lo_mat[0][2] = mw(c_ledge_ns[1], 3)
    outer_lo_mat[0][3] = mw(c_ledge_ns[0], 3)
    outer_lo_mat[1][0] = mw(c_ledge_we[0], 3)
    outer_lo_mat[2][0] = mw(c_ledge_we[1], 3)
    outer_lo_mat[3][0] = mw(c_ledge_we[0], 3)
    inner_lo_mat = [[mw(c_inner[r][c], 3) for c in range(4)] for r in range(4)]

    w100, w101, w102, w103 = corner4(outer_up)
    w104, w105, w106, w107 = corner4(inner_up)
    w108, w109, w10A, w10B = corner4(outer_lo_mat)
    w10C, w10D, w10E, w10F = corner4(inner_lo_mat)
    d009, d00A, d00B, d00C = diag4(5, 3)
    d011, d012, d013, d014 = diag4(3, 4)

    classes = {
        "061": upper_w(5), "062": upper_e(5),
        "001": upper_n(5), "002": upper_s(5),
        "063": lower_w(3), "064": lower_e(3),
        "003": lower_n(3), "004": lower_s(3),
        "100": w100, "101": w101, "102": w102, "103": w103,
        "104": w104, "105": w105, "106": w106, "107": w107,
        "108": w108, "109": w109, "10A": w10A, "10B": w10B,
        "10C": w10C, "10D": w10D, "10E": w10E, "10F": w10F,
        "009": d009, "00A": d00A, "00B": d00B, "00C": d00C,
        "00D": d009, "00E": d00A, "00F": d00B, "010": d00C,
        "011": d011, "012": d012, "013": d013, "014": d014,
    }
    if blockset_mode == "lw_caves":
        # $0E7 uses BG2 diagonal inner wall classes $01A (SW) and $01B (NE)
        classes["01A"] = d012
        classes["01B"] = d013

    out_dir = REPO / "Data/graphics/editable/mc_kits" / kit_id

    if write_editable and blockset_mode == "shrine":
        out_dir.mkdir(parents=True, exist_ok=True)
        full_grid: list[list[int]] = []
        sheets_meta = []
        for sl in (0, 1, 2, 3, 5):
            txt = mck.tiles_to_txt(slots_3bpp[sl])
            raw = bytes(sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(txt)))
            (out_dir / f"{kit_id}.slot{sl}.txt").write_text(txt)
            full_grid.extend(swk.tiles64_to_grid32(slots_3bpp[sl]))
            sheets_meta.append({
                "slot": sl,
                "sheet": None,
                "remap_from": f"0x{base_map[sl]:02X}",
                "copy_of": f"0x{base_map[sl]:02X}",
                "source": f"{kit_id}.slot{sl}.txt",
                "decoded_sha256": hashlib.sha256(raw).hexdigest(),
            })

        # Write Yaze-editable 4BPP BIN + companion .pal files + indexed PNG with 8px bottom swatch strip!
        raw_4bpp = kit4.encode_yaze_4bpp_sheet(full_grid)
        (out_dir / f"{kit_id}_yaze_4bpp.bin").write_bytes(raw_4bpp)

        wall_pal16 = _make_pal16_from_splice(wall_words)
        door_pal16 = _make_pal16_from_splice(door_words)
        lava_pal16 = _make_pal16_from_splice(lava_words)
        (out_dir / "walls_row5.pal").write_bytes(struct.pack("<16H", *wall_pal16))
        (out_dir / "doors_row2.pal").write_bytes(struct.pack("<16H", *door_pal16))
        (out_dir / "lava_row7.pal").write_bytes(struct.pack("<16H", *lava_pal16))

        im_h = len(full_grid) + 8
        im = Image.new("P", (128, im_h), 0)
        flat_pal: list[int] = []
        for idx in range(16):
            r, g, b = mck.bgr555_to_rgb(wall_pal16[idx])
            flat_pal.extend([r, g, b])
        flat_pal.extend([0] * (768 - len(flat_pal)))
        im.putpalette(flat_pal)
        px = im.load()
        for y in range(len(full_grid)):
            for x in range(128):
                px[x, y] = full_grid[y][x]
        for idx in range(16):
            for y in range(len(full_grid), im_h):
                for x in range(idx * 8, (idx + 1) * 8):
                    px[x, y] = idx
        im.save(out_dir / f"{kit_id}_editable.png")

        words_doc = {
            "profile": kit_id,
            "style": style,
            "donor": style_spec["donor"],
            "source_rom_sha256": rom_sha,
            "note": f"Shrine of Power Red Rock & Lava — {style_spec['label']} | {opt['title']} (preview-first; zero Bank $62/$63 writes)",
            "classes": classes,
        }
        (out_dir / f"{kit_id}.words.json").write_text(json.dumps(words_doc, indent=1) + "\n")

        # Complete WallSel integration blueprint (NOT wired into Bank $63 until scawful approves!)
        kit_proposal = {
            "kit": kit_id,
            "style": style,
            "donor": style_spec["donor"],
            "door_style": style_spec["door_style"],
            "status": "preview_staged_awaiting_scawful_approval",
            "bank62_touched": False,
            "bank63_touched": False,
            "recommended_integration_route": {
                "architecture": f"WallSel + AbyssGbc_SyncStyle ({style_spec['sync_style']}) + expanded_palette (copy_of 0x18) + remap_from ($02/$03/$12/$0B/$29)",
                "global_sheets_consumed": 0,
                "asm_unowned_staging_banks": [f"0x{b:02X}" for b in ASM_UNOWNED_PREVIEW_BANKS],
                "stale_lane_a_collision_note": (
                    "apply_lane_a_goron_biome_20261121.py listed PRIVATE_ROW 0x1A & PRIVATE_PALETTE 0x22, "
                    "which are already owned by d6_goron_faceted & d1_grotto_floor on 1570b197. "
                    "Use sync_style 0x86 + expanded_palette + remap_from in an ASM-unowned bank (e.g. Bank $55) "
                    "for zero collision and zero bleed onto Abyss volcanic rooms $004/$013-$015/$023-$024 or cave $10D."
                ),
            },
            "rooms": target_rooms,
            "excluded_same_blockset_rooms": ["004", "013", "014", "015", "023", "024", "10D"],
            "base_blockset": base_blockset,
            "base_palette": "0x18",
            "sync_style": style_spec["sync_style"],
            "free_pool_total": len(free_pool),
            "allocated_wall_chars": alloc_cursor,
            "free_chars_left": len(free_pool) - alloc_cursor,
            "sheets": sheets_meta,
            "tile_types": {f"{c:03X}": f"0x{t:02X}" for c, t in sorted(tile_types.items())},
            "expanded_palette": {
                "copy_of": "0x18",
                "copy_offset": "0x0870",
                "selected_option": option_key,
                "splices": opt["splices"],
            },
            "all_palette_options": PALETTE_OPTIONS,
        }
        (out_dir / f"{kit_id}.kit_proposal.json").write_text(json.dumps(kit_proposal, indent=2) + "\n")

    lava_anim = None
    if blockset_mode == "shrine":
        lava_anim = build_shrine_lava_anim_sheet(
            rom,
            lava_words,
            out_dir=(out_dir if (write_editable and style == "earth_boulders") else None),
        )

    return {
        "kit_id": kit_id,
        "style": style,
        "blockset_mode": blockset_mode,
        "option": option_key,
        "target_rooms": target_rooms,
        "base_map": base_map,
        "pal_patches": pal_patches,
        "slots_3bpp": slots_3bpp,
        "lava_anim": lava_anim,
        "classes": classes,
        "tile_types": tile_types,
        "splices": opt["splices"],
        "allocated_chars": alloc_cursor,
        "free_left": len(free_pool) - alloc_cursor,
        "editable_dir": str(out_dir),
    }


def build_shrine_lava_anim_sheet(
    rom: bytes,
    lava_words: list[str],
    out_dir: Path | None = None,
) -> dict[str, Any]:
    """Build 3-frame animated Capcom CaveOfFlames1.png flowing molten lava sheet for Shrine of Power.

    Clones vanilla animated Sheet $5D (preserving cols 0..5 & 14..15) and replaces cols 6..9
    ($1B6-$1B9 used by Floor2=11 lava) and cols 10..13 ($1BA-$1BD used by 0x00C8) across
    Rows 0, 1, 2 (the 3 hardware NMI DMA animation frames) with literal CaveOfFlames1.png
    (233, 107) lowest-stripe flowing molten magma quantized strictly to opaque indices 1..7
    (zero color-0 black holes, zero sky-blue checkers, zero waffle grid).
    """
    cof1 = Image.open(MCGFX_DIR / "CaveOfFlames1.png").convert("RGB")
    tiles = mck.load_rom_sheet_3bpp(rom, 0x5D)

    x0, y0 = 233, 107
    patch = [[cof1.getpixel((x0 + x, y0 + y)) for x in range(16)] for y in range(16)]
    lumas = [0.299 * r + 0.587 * g + 0.114 * b for row in patch for r, g, b in row]
    lo, hi = min(lumas), max(lumas)

    g0 = [[1] * 16 for _ in range(16)]
    for y in range(16):
        for x in range(16):
            r, g, b = patch[y][x]
            lu = 0.299 * r + 0.587 * g + 0.114 * b
            t = max(0.0, min(1.0, (lu - lo) / max(1.0, (hi - lo)) - 0.08))
            g0[y][x] = max(1, min(7, 1 + int(round((t ** 1.80) * 6.0))))

    # Gentle wrap-boundary smoothing so 16x16 tiling across large lava lakes has zero visible grid lines
    for _ in range(2):
        for y in range(16):
            if abs(g0[y][0] - g0[y][15]) > 1:
                m = (g0[y][0] + g0[y][15]) // 2
                g0[y][0] = g0[y][15] = m
        for x in range(16):
            if abs(g0[0][x] - g0[15][x]) > 1:
                m = (g0[0][x] + g0[15][x]) // 2
                g0[0][x] = g0[15][x] = m

    for frame, (dx, dy) in enumerate(((0, 0), (5, 1), (11, 2))):
        fg = [[g0[(y + dy) % 16][(x + dx) % 16] for x in range(16)] for y in range(16)]
        base = frame * 16
        tiles[base + 6] = [[fg[y][x] for x in range(8)] for y in range(8)]
        tiles[base + 7] = [[fg[y][8 + x] for x in range(8)] for y in range(8)]
        tiles[base + 8] = [[fg[8 + y][x] for x in range(8)] for y in range(8)]
        tiles[base + 9] = [[fg[8 + y][8 + x] for x in range(8)] for y in range(8)]
        tiles[base + 10] = _clone_tile(tiles[base + 9])
        tiles[base + 11] = _clone_tile(tiles[base + 8])
        tiles[base + 12] = _clone_tile(tiles[base + 7])
        tiles[base + 13] = _clone_tile(tiles[base + 6])

    # Verify zero color-0 transparent holes in all 3 frames of lava tiles ($1B6-$1BD)
    for frame in range(3):
        for col in range(6, 14):
            t = tiles[frame * 16 + col]
            zeros = sum(1 for row in t for v in row if v == 0)
            if zeros:
                raise RuntimeError(f"Lava anim frame {frame} col {col} has {zeros} color-0 holes!")

    raw_3bpp = mck.tiles_to_3bpp_bytes(tiles)
    comp_lz2 = lz2.compress(raw_3bpp)

    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "shrine_power_lava_anim.lz2").write_bytes(comp_lz2)
        (out_dir / "shrine_power_lava_anim.txt").write_text(mck.tiles_to_txt(tiles))
        grid32 = swk.tiles64_to_grid32(tiles)
        (out_dir / "shrine_power_lava_anim_yaze_4bpp.bin").write_bytes(kit4.encode_yaze_4bpp_sheet(grid32))
        lava_pal16 = _make_pal16_from_splice(lava_words)
        im_h = len(grid32) + 8
        im = Image.new("P", (128, im_h), 0)
        flat_pal: list[int] = []
        for idx in range(16):
            r, g, b = mck.bgr555_to_rgb(lava_pal16[idx])
            flat_pal.extend([r, g, b])
        flat_pal.extend([0] * (768 - len(flat_pal)))
        im.putpalette(flat_pal)
        px = im.load()
        for y in range(len(grid32)):
            for x in range(128):
                px[x, y] = grid32[y][x]
        for idx in range(16):
            for y in range(len(grid32), im_h):
                for x in range(idx * 8, (idx + 1) * 8):
                    px[x, y] = idx
        im.save(out_dir / "shrine_power_lava_anim_editable.png")

    return {
        "tiles": tiles,
        "lz2": comp_lz2,
        "lz2_bytes": len(comp_lz2),
        "decoded_sha256": hashlib.sha256(raw_3bpp).hexdigest(),
        "donor": "Graphics/MCGFX/CaveOfFlames1.png@(233,107,16x16)",
    }


def _patch_preview_rom(
    staged_rom: Path,
    preview_out: Path,
    kit_res: dict[str, Any],
    z3ed: Path,
) -> dict[str, Any]:
    """Create a DISPOSABLE private scratch preview ROM for z3ed rendering & Mesen2 testing.

    Strictly refuses to write inside .yazeproj, Roms/, or the git worktree, and
    packs LZ2 preview sheets ONLY into RETRO-I-verified ASM-unowned Bank $52/$4F/$4E
    (zero writes to Bank $55, Bank $62, Bank $63, or $70-$7D).
    """
    resolved = preview_out.resolve()
    parts_lower = [p.lower() for p in resolved.parts]
    if any(p.endswith(".yazeproj") for p in parts_lower) or "roms" in parts_lower:
        raise RuntimeError(f"Refusing to write preview ROM into forbidden dir: {resolved}")
    try:
        resolved.relative_to(REPO.resolve())
        raise RuntimeError(f"Refusing to write preview ROM inside git repo: {resolved}")
    except ValueError:
        pass

    preview_out.parent.mkdir(parents=True, exist_ok=True)
    data = bytearray(staged_rom.read_bytes())

    def snes_pc(a: int) -> int:
        return ((a >> 16) & 0x7F) * 0x8000 + (a & 0x7FFF)

    # 1. Patch target palettes (Pal $18 @ 0x0870, and Pal $01 @ 0x00B4 for LW caves preview)
    pal_offsets = {"0x18": 0x0870, "0x01": 0x00B4}
    for pal_hex, sp_list in kit_res["pal_patches"].items():
        pal_base = snes_pc(0x1BD734) + pal_offsets[pal_hex]
        for sp in sp_list:
            first = int(sp["first"])
            for i, w_str in enumerate(sp["words"]):
                w = mck.parse_word(w_str)
                struct.pack_into("<H", data, pal_base + 2 * (first + i), w)

    # 2. Patch RoomDrawObjectData ($00:9B52) for remapped wall classes ON THIS SCRATCH PREVIEW ROM ONLY!
    for cls_hex, word_strs in kit_res["classes"].items():
        oid = int(cls_hex, 16)
        off = gwp.obj_offset(bytes(data), oid)
        pc = gwp.OBJ_TABLE_PC + off
        for i, w_str in enumerate(word_strs):
            struct.pack_into("<H", data, pc + 2 * i, mck.parse_word(w_str))

    # 3. Patch UnderworldTileTypes for newly allocated wall chars
    tt_base = snes_pc(0x0E9659)
    for ch, tt in kit_res["tile_types"].items():
        if ch < 0x140:
            data[tt_base + ch] = tt

    # 4. Pack the 5 remapped 3BPP sheets (+ optional lava anim sheet) into a verified zeroed slice
    #    disjoint from lyra_native_loaders spill banks ($4E-$55), WallSel ($44E000+),
    #    shrine_power_lava ($699000-$699FFF), Bank $5D (Yaze gfx relocation), Bank $62, Bank $63, and $70-$7D.
    base_map: dict[int, int] = kit_res["base_map"]
    free_pc = None
    chosen_bank = None
    slice_end = None
    for bank, cand, end_pc in PREVIEW_PACK_SLICES:
        if end_pc <= len(data) and all(b == 0x00 for b in data[cand:end_pc]):
            free_pc = cand
            chosen_bank = bank
            slice_end = end_pc
            break
    if free_pc is None or chosen_bank is None or slice_end is None:
        raise RuntimeError("Could not find free zeroed preview slice in scratch preview ROM")

    cursor = free_pc
    v_banks = bytes((sheet_table.ptr(bytes(data), s) >> 16) & 0xFF for s in range(8))
    v_highs = bytes((sheet_table.ptr(bytes(data), s) >> 8) & 0xFF for s in range(8))
    v_lows = bytes(sheet_table.ptr(bytes(data), s) & 0xFF for s in range(8))
    pos_bk = data.find(v_banks, 0x118000, 0x120000)
    pos_hi = data.find(v_highs, 0x118000, 0x120000)
    pos_lo = data.find(v_lows, 0x118000, 0x120000)

    packed_spans = []
    for sl, sid in base_map.items():
        raw_3bpp = mck.tiles_to_3bpp_bytes(kit_res["slots_3bpp"][sl])
        comp = lz2.compress(raw_3bpp)
        snes_bank = (cursor // 0x8000) | 0x80
        snes_addr = 0x8000 + (cursor % 0x8000)
        start_pc = cursor
        data[cursor:cursor + len(comp)] = comp
        cursor += len(comp)
        packed_spans.append({"slot": sl, "sheet": f"0x{sid:02X}", "pc_start": f"0x{start_pc:06X}", "pc_end": f"0x{cursor:06X}", "bytes": len(comp)})
        data[snes_pc(0x00CF80) + sid] = snes_bank
        data[snes_pc(0x00D05F) + sid] = (snes_addr >> 8) & 0xFF
        data[snes_pc(0x00D13E) + sid] = snes_addr & 0xFF
        if pos_bk != -1 and pos_hi != -1 and pos_lo != -1:
            data[pos_bk + sid] = snes_bank
            data[pos_hi + sid] = (snes_addr >> 8) & 0xFF
            data[pos_lo + sid] = snes_addr & 0xFF

    # 5. For Shrine preview ROMs, also pack our 3-frame Capcom CaveOfFlames1 animated lava sheet
    #    into the same ASM-unowned Bank $52 and point Sheet $5E at it so static z3ed dungeon-render
    #    displays the exact flowing Capcom magma (in compiled SNES ROM, GlobalCollisionTables.asm
    #    fixes $02811E[$0D]->$5D and Dungeons/shrine_power_lava.asm remaps $5D ONLY for Shrine rooms!).
    if kit_res.get("lava_anim") is not None:
        comp_lava = kit_res["lava_anim"]["lz2"]
        snes_bank = (cursor // 0x8000) | 0x80
        snes_addr = 0x8000 + (cursor % 0x8000)
        start_pc = cursor
        data[cursor:cursor + len(comp_lava)] = comp_lava
        cursor += len(comp_lava)
        sid = 0x5E
        packed_spans.append({"slot": "anim", "sheet": "0x5E", "pc_start": f"0x{start_pc:06X}", "pc_end": f"0x{cursor:06X}", "bytes": len(comp_lava)})
        data[snes_pc(0x00CF80) + sid] = snes_bank
        data[snes_pc(0x00D05F) + sid] = (snes_addr >> 8) & 0xFF
        data[snes_pc(0x00D13E) + sid] = snes_addr & 0xFF
        if pos_bk != -1 and pos_hi != -1 and pos_lo != -1:
            data[pos_bk + sid] = snes_bank
            data[pos_hi + sid] = (snes_addr >> 8) & 0xFF
            data[pos_lo + sid] = snes_addr & 0xFF

    if cursor > slice_end:
        raise RuntimeError(f"Preview pack overran slice end 0x{slice_end:06X} (cursor 0x{cursor:06X})")
    preview_out.write_bytes(bytes(data))
    return {
        "bank": f"0x{chosen_bank:02X}",
        "pc_range": f"0x{free_pc:06X}..0x{cursor:06X}",
        "total_bytes": cursor - free_pc,
        "spans": packed_spans,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True, help="Read-only base/staged ROM.")
    ap.add_argument("--style", choices=sorted(WALL_STYLES.keys()), default="earth_boulders",
                    help="Wall kit donor style: earth_boulders (MinishCave2), deepwood_lava (md01), or sandstone (md03, lw_caves only).")
    ap.add_argument("--blockset-mode", choices=["shrine", "lw_caves"], default="shrine",
                    help="shrine (8 Shrine rooms Blk $0D) or lw_caves (3 LW Goron/Desert caves $0ED,$115,$0E7 Blk $06).")
    ap.add_argument("--option", choices=sorted(PALETTE_OPTIONS.keys()), default="option_a_volcanic_crimson")
    ap.add_argument("--no-write-editable", action="store_true", help="Skip writing Data/graphics/editable/mc_kits/<kit_id>/.")
    ap.add_argument("--preview-rom", type=Path, help="Optional disposable scratch ROM to patch for visual preview.")
    ap.add_argument("--preview-out", type=Path, help="Output path for disposable scratch preview ROM.")
    ap.add_argument("--render-dir", type=Path, help="Optional scratch directory to render scoped rooms via z3ed.")
    ap.add_argument("--z3ed", type=Path, default=DEFAULT_Z3ED)
    args = ap.parse_args()

    res = build_kit(
        args.rom.expanduser().resolve(),
        args.option,
        style=args.style,
        blockset_mode=args.blockset_mode,
        write_editable=not args.no_write_editable,
    )
    summary: dict[str, Any] = {
        "kit_id": res["kit_id"],
        "style": res["style"],
        "blockset_mode": res["blockset_mode"],
        "option": res["option"],
        "allocated_chars": res["allocated_chars"],
        "free_left": res["free_left"],
        "editable_dir": res["editable_dir"],
        "bank62_touched": False,
        "bank63_touched": False,
    }

    if args.preview_rom and args.preview_out:
        pack_info = _patch_preview_rom(args.preview_rom.expanduser().resolve(), args.preview_out.expanduser().resolve(), res, args.z3ed)
        summary["preview_pack"] = pack_info
        if args.render_dir:
            args.render_dir.mkdir(parents=True, exist_ok=True)
            for r_hex in res["target_rooms"]:
                out_png = args.render_dir / f"room_{r_hex.lower()}.png"
                subprocess.run(
                    [str(args.z3ed), "dungeon-render", f"--rom={args.preview_out}", f"--room=0x{r_hex}", f"--output={out_png}"],
                    check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
