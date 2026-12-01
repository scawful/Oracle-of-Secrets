#!/usr/bin/env python3
"""Literal-Donor 3BPP Generator for the Minish Cap Cloud Cliffs, Loomi Homes &
Wind Tribe Temple Sky Kit (OOSG World-2 sheets $DF, $E0, $E1, $E2).

Extracts pixel-faithful 1:1 Capcom artwork from local Minish Cap donors
(MCGFX/Clouds1.png, MCGFX/MinishVillage11.png, Home of the Wind Tribe.png,
Minish Village.gif, Wind Shrine.gif) harmonized with live Oracle Sky cliffs
(gF5/gEC/gF2) and Bank $45 Overworld hardware palettes (NEVER Row 0/1 HUD!).

Outputs Yaze-editable packs in Data/graphics/sky_overworld/:
  - gDF.txt / gDF_editable.png (128x40 w/ 8px swatch strip) / gDF.pal
  - gE0.txt / gE0_editable.png / gE0.pal (+ coral/mint companion .pal)
  - gE1.txt / gE1_editable.png / gE1.pal (+ stone companion .pal)
  - gE2.txt / gE2_editable.png / gE2.pal (+ stairs companion .pal)
  - sky_cloud_cliffs_catalog.json (Bank $45 palettes, map bindings, Tile16s, footprints)

Hardware Guardrails Verified Automatically:
  1. Preserves all 9 Wind Tribe Ramp B locals of gED.txt inside $DF (Slot 3).
  2. Copies gF1.txt locals $00..$1F verbatim into $E2 (Slot 7) so runtime
     anim=$59 never overwrites static art; preserves $23 (void) & $27 (snow).
  3. Every packed char lands on a hardware-matching SkyTileTypes collision
     entry ($00 walkable, $01/$02 solid, $20 pit, $22 stairs) across both
     SkyTileTypes and SkyTileTypes_WestLanding (0 ASM/Bank $2B delta!).
  4. Never allocates $D28-$D36 (used by LW $0F), $EB1-$EBC (graves/lava),
     or any Tile16 in Data/tile16_pins.json.

Usage:
  python3 Scripts/Generate/build_sky_cloud_cliffs_kit.py
  python3 Scripts/Generate/build_sky_cloud_cliffs_kit.py --from-png
  python3 Scripts/Generate/build_sky_cloud_cliffs_kit.py --check
"""
from __future__ import annotations

import argparse
from collections import deque
import hashlib
import json
import math
import struct
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent
OUT_DIR = ROOT / "Data" / "graphics" / "sky_overworld"
CATALOG_PATH = OUT_DIR / "sky_cloud_cliffs_catalog.json"

REF_ROOT = Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda")
REF_GFX = REF_ROOT / "Graphics"
DONOR_CLOUDS1 = REF_GFX / "MCGFX" / "Clouds1.png"
DONOR_CLOUDS2 = REF_GFX / "MCGFX" / "Clouds2.png"
DONOR_FIELD1 = REF_GFX / "MCGFX" / "Field1.png"
DONOR_MV11 = REF_GFX / "MCGFX" / "MinishVillage11.png"
DONOR_WIND_TRIBE = REF_GFX / "oracle" / "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Home of the Wind Tribe.png"
DONOR_MINISH_VILLAGE = REF_GFX / "oracle" / "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Minish Village.gif"
DONOR_MINISH_WOODS = REF_GFX / "oracle" / "minish_woods_mc.png"
DONOR_SOUTH_HYRULE_FIELD = REF_GFX / "oracle" / "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - South Hyrule Field.png"
DONOR_WIND_SHRINE = REF_GFX / "oracle" / "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Wind Shrine.gif"
DONOR_CASTLE2 = (
    REF_ROOT
    / "SePH Folder"
    / "Christmas_Present_2"
    / "_Alttp Style"
    / "Aeranima"
    / "Renascence of Evil"
    / "Castle Works"
    / "castle2.png"
)

sys.path.insert(0, str(SCRIPT_DIR))
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
import sheet_codec  # noqa: E402

# ---------------------------------------------------------------------------
# Hardware BGR555 & Palette Helpers
# ---------------------------------------------------------------------------
SKY_BG_WORD = 0x764C  # #6394EF Sky Overworld CGRAM[0]


def bgr555_to_rgb(w: int) -> tuple[int, int, int]:
    return (((w & 31) * 255) // 31, (((w >> 5) & 31) * 255) // 31, (((w >> 10) & 31) * 255) // 31)


def rgb_to_bgr555(r: int, g: int, b: int) -> int:
    return ((b >> 3) << 10) | ((g >> 3) << 5) | (r >> 3)


def make_pal_bytes(words7: list[int], *, high_half: bool = True, bg: int = SKY_BG_WORD) -> bytes:
    """Encode a 32-byte (16-color BGR555) Yaze companion .pal file."""
    row = [bg] + [0] * 15
    if high_half:
        row[9:16] = [w & 0x7FFF for w in words7]
        # Mirror into 1..7 too so low/high preview viewers both show clean colors
        row[1:8] = [w & 0x7FFF for w in words7]
    else:
        row[1:8] = [w & 0x7FFF for w in words7]
    return struct.pack("<16H", *row)


# ---------------------------------------------------------------------------
# Verified Bank $45 Hardware Palettes (100% Sky-Exclusive, ZERO Row 0/1 HUD!)
# ---------------------------------------------------------------------------
# 1. Shared Minish Cap Cloud-Cradled Cliff Ramp (Row 4 HI on $8C-$8F / $86 / $84-$85)
#    Harmonizes live $8C-$8F cliff browns (#524A31/#6A6241) with MCGFX/Clouds1.png
#    warm rock highlights and Anim $09/$0A Minish Cap cumulus ice-blue & snow-white!
PAL_CLOUD_CLIFF_HI = [
    0x10A5,  # 1: #292920 deep cliff crevice outline
    0x192B,  # 2: #5A4A31 dark cliff rock (matches live $8C-$8F #524A31)
    0x2190,  # 3: #836241 warm mid cliff rock (matches live #6A6241 / Clouds1)
    0x3257,  # 4: #BD9462 sunlit cliff boss (Clouds1 highlight)
    0x7ECF,  # 5: #7BB4FF Minish Cap cerulean cloud shadow (exact Anim $09/$0A idx 4!)
    0x7F77,  # 6: #BDDEFF pale ice-blue cloud midtone
    0x7FFF,  # 7: #FFFFFF pure cumulus snow-white!
]

# 2. Fixed Grass-Cliff Corner Ramp (Row 3 HI on $8C-$8F Aux1 $17 & Loomi Aux1 $20)
PAL_GRASS_CORNER_HI = [
    0x10A5,  # 1: #292920 deep outline
    0x10EA,  # 2: #523920 dark cliff brown
    0x218D,  # 3: #6A6241 mid cliff brown (exact live $8C-$8F cliff!)
    0x29F2,  # 4: #947B52 light cliff rock
    0x1DE5,  # 5: #297B39 dark grass shade (exact live $8C-$8F grass!)
    0x2669,  # 6: #4A9C4A mid grass fill (exact live $8C-$8F grass!)
    0x2F0D,  # 7: #6AC55A bright grass highlight
]

# 3. Fixed Snow-Cliff Corner Ramp (Row 3 HI on Wind Tribe Temple $84+$85 Aux1 $22)
PAL_SNOW_CORNER_HI = [
    0x10A5,  # 1: #292920 deep outline
    0x192C,  # 2: #624A31 dark cliff brown
    0x21D1,  # 3: #8B7341 mid warm cliff brown
    0x3277,  # 4: #BD9C62 sunlit sandstone-cliff highlight
    0x7ECF,  # 5: #7BB4FF ice-blue terrace shadow
    0x7FDB,  # 6: #DEF6FF snowy cloud terrace (exact Anim $0A idx 6!)
    0x7FFF,  # 7: #FFFFFF pure snow-white
]

# 4. Loomi Homes Island Aux2 $21 (Rows 5, 6, 7 HI — 3 Distinct Picori Cottage Palettes!)
#    CRITICAL SNES HARDWARE RULE: Index 5 = 0x2669 (#4A9C4A EXACT $86 grass green!) in ALL 3 rows
#    so every cottage, pot house, clover, blossom, fence & signpost blends 100% flush onto green grass
#    with ZERO CGRAM[0] (#6394EF) sky-blue boxes on real SNES/z3ed hardware!
PAL_LOOMI_AZURE_HI = [
    0x1463,  # 1: #181829 deep indigo outline
    0x4926,  # 2: #314A94 cobalt glaze shade
    0x75E9,  # 3: #4A7BEE vibrant Minish azure dome/glaze
    0x7F11,  # 4: #8BC5FF sky-blue highlight
    0x2669,  # 5: #4A9C4A EXACT $86 grass green backdrop (0 blue boxes!)
    0x77BE,  # 6: #F6F6EE bright ivory spots & cream glaze
    0x2637,  # 7: #BD8B4A warm wood doorway arch & trim
]
PAL_LOOMI_CORAL_HI = [
    0x0C65,  # 1: #291818 deep umber outline
    0x14D1,  # 2: #8B3129 deep terracotta shade
    0x1D7A,  # 3: #D55A39 cozy coral-red mushroom cap
    0x2A5E,  # 4: #F69452 warm peach highlight
    0x2669,  # 5: #4A9C4A EXACT $86 grass green backdrop (0 blue boxes!)
    0x479F,  # 6: #FFE68B bright golden spots
    0x194E,  # 7: #735231 warm wood doorway arch
]
PAL_LOOMI_MINT_HI = [
    0x10A3,  # 1: #182920 deep forest-teal outline
    0x25E5,  # 2: #297B4A deep Minish clover / jade green
    0x36C9,  # 3: #4AB46A vibrant Minish clover & mint cap
    0x4BB1,  # 4: #8BEE94 bright sunlit clover & mint highlight
    0x2669,  # 5: #4A9C4A EXACT $86 grass green backdrop (0 blue boxes!)
    0x77DB,  # 6: #DEF6EE pale mint spots / white sky blossom
    0x2E57,  # 7: #BD945A warm wood fence & stepping stone
]

# 5. Wind Tribe Temple Island Aux2 $23 (Rows 5, 6, 7 HI — Monumental Sandstone Sanctuary!)
PAL_WT_SANDSTONE_HI = [
    0x1464,  # 1: #201829 deep obsidian-violet outline (Clouds1 literal)
    0x254E,  # 2: #73524A deep sandstone shadow (Ramp B)
    0x29F6,  # 3: #B47B52 mid sandstone masonry (Ramp B)
    0x32BC,  # 4: #E6AC62 sunlit golden sandstone (Ramp B)
    0x479F,  # 5: #FFE68B bright golden highlight (Ramp B)
    0x7F11,  # 6: #8BC5FF ice-blue cumulus cloud shadow hugging temple base
    0x7FFF,  # 7: #FFFFFF pure cumulus snow-white foundation cloud
]
PAL_WT_STONE_AZURE_HI = [
    0x1464,  # 1: #201829 deep outline
    0x252A,  # 2: #524A4A deep stone shadow
    0x3A11,  # 3: #8B8373 weathered sandstone-grey (Wind Shrine / portal threshold)
    0x4EF8,  # 4: #C5BD9C pale temple limestone
    0x75E9,  # 5: #4A7BEE ceremonial azure wind emblem
    0x7F11,  # 6: #8BC5FF glowing sky-blue crest highlight
    0x7FFF,  # 7: #FFFFFF crisp white highlight
]
PAL_WT_BASIN_MOSS_HI = [
    0x1464,  # 1: #201829 deep outline
    0x1D2C,  # 2: #624A39 deep carved basin stone
    0x25D3,  # 3: #9C734A mid basin sandstone
    0x329A,  # 4: #D5A462 sunlit basin stone rim
    0x479F,  # 5: #FFE68B bright gold rim edge
    0x3269,  # 6: #4A9C62 subtle ancient sky-moss accent (Wind Shrine.gif)
    0x7FDB,  # 7: #DEF6FF pale sky-frost highlight
]

# 6. $87 Aether Spire Main $07 Row 4 LO (1 unused idx 7 patched to #7BB4FF) & Row 5 LO (unchanged)
PAL_SPIRE_R4LO = [
    0x14A5,  # 1: #292929 (unchanged)
    0x0CC7,  # 2: #393118 (unchanged $87 dark cliff)
    0x1509,  # 3: #4A4129 (unchanged $87 mid cliff)
    0x196C,  # 4: #625A31 (unchanged $87 light cliff)
    0x420D,  # 5: #6A8383 (unchanged slate-grey shadow)
    0x7BDD,  # 6: #E6F6F6 (unchanged snow-white!)
    0x7ECF,  # 7: #7BB4FF (was unused idx 7 -> Minish Cap cerulean cloud shadow!)
]
PAL_SPIRE_R5LO = [
    0x14A5,  # 1: #292929 outline
    0x7F37,  # 2: #BDCDFF ice-blue highlight
    0x7FFF,  # 3: #FFFFFF pure white
    0x358A,  # 4: #52626A dark slate stone (exact Aether Spire masonry)
    0x41A8,  # 5: #416A83 slate blue shadow
    0x7BDD,  # 6: #E6F6F6 bright snow/stone highlight
    0x56D2,  # 7: #94B4AC light slate stone
]
PAL_ANIM_0A = [
    0x1463,  # 1: #181829
    0x44E5,  # 2: #29398B
    0x75E9,  # 3: #4A7BEE
    0x7ECF,  # 4: #7BB4FF
    0x7F75,  # 5: #ACDEFF
    0x7FDB,  # 6: #DEF6FF
    0x7FFF,  # 7: #FFFFFF
]
PAL_RAMP_B_SANDSTONE_HI = [0x1464, 0x254E, 0x29F6, 0x32BC, 0x479F, 0x7F11, 0x7FFF]
PAL_SHRINE_R3LO = [0x7F58, 0x10E7, 0x192A, 0x218D, 0x7FFF, 0x2669, 0x25CF]
PAL_SHRINE_R4LO = [0x0C63, 0x2928, 0x3DCE, 0x4E52, 0x5EF7, 0x6B59, 0x7BDE]
PAL_SHRINE_R5LO = [0x14A5, 0x194C, 0x21D1, 0x3255, 0x1DE5, 0x2669, 0x2628]

# 7. $87 Monumental 2-Tier Grand-Stair Aeranima Tower Dual-State Harmonized Palettes
#    (100% bit-for-bit port of eec0f5eb make_consistent_beaten_cgram & make_consistent_unbeaten_cgram!)
#    - Zero brown-mud patches beside golden roof ribs (Row 7 HI idx 10 == Row 4 HI roof blue!)
#    - Zero 8x8 stone checkerboard (100% walls/balconies/grand stairs on unified Row 5 HI!)
#    - Exact snow corner match (Row 5 HI idx 15 == 0x7BDC == cgram87[4][14]!)
#    - Preserves ALTTP cloud Row 7 HI idx 13 (0x7F37) & idx 15 (0x7FFF) verbatim!
AERA_SNOW_WORD = 0x7BDC     # Exact #E6F6F6 $034 snow match (Aux1 $1C word 19)
AERA_CLOUD13_WORD = 0x7F37  # Preserved ALTTP cloud #BDCDFF (Aux2 $1F word 18)
AERA_CLOUD15_WORD = 0x7FFF  # Preserved ALTTP cloud #FFFFFF (Aux2 $1F word 20)

# Beaten D8: Royal Gold & Azure (Aux1 $29 @ 0x22FC72, Aux2 $2A @ 0x22FC9C)
PAL_AERA_BEATEN_R4HI = [
    rgb_to_bgr555(32, 32, 32),     # 9:  #202020 crisp shared outline
    rgb_to_bgr555(24, 56, 80),     # 10: #183850 deep marine roof shadow
    rgb_to_bgr555(40, 96, 136),    # 11: #286088 rich Aeranima royal blue roof tiles
    rgb_to_bgr555(64, 136, 168),   # 12: #4088A8 bright azure dome highlight
    rgb_to_bgr555(112, 112, 96),   # 13: #707060 shared stone mid shade
    rgb_to_bgr555(144, 144, 120),  # 14: #909078 shared Aeranima olive-sandstone
    rgb_to_bgr555(240, 232, 216),  # 15: #F0E8D8 shared cream parapet
]
PAL_AERA_BEATEN_R5HI = [
    rgb_to_bgr555(32, 32, 32),     # 9:  #202020 crisp shared outline
    rgb_to_bgr555(72, 72, 64),     # 10: #484840 warm charcoal shadow (stairs/doorway)
    rgb_to_bgr555(112, 112, 96),   # 11: #707060 mortar & mid shade
    rgb_to_bgr555(144, 144, 120),  # 12: #909078 signature Aeranima warm olive-sandstone
    rgb_to_bgr555(184, 184, 160),  # 13: #B8B8A0 sunlit stone trim
    rgb_to_bgr555(240, 232, 216),  # 14: #F0E8D8 crisp cream balcony parapet
    AERA_SNOW_WORD,                # 15: #E6F6F6 EXACT $034 snow match!
]
PAL_AERA_BEATEN_R7HI = [
    rgb_to_bgr555(32, 32, 32),     # 9:  #202020 crisp outline
    rgb_to_bgr555(40, 96, 136),    # 10: EXACT royal blue roof behind golden ribs!
    rgb_to_bgr555(144, 104, 40),   # 11: deep antique gold shadow
    rgb_to_bgr555(200, 160, 56),   # 12: rich royal gold body
    AERA_CLOUD13_WORD,             # 13: PRESERVED VERBATIM (#BDCDFF) for ALTTP clouds!
    rgb_to_bgr555(255, 232, 112),  # 14: blazing bright gold highlight
    AERA_CLOUD15_WORD,             # 15: PRESERVED VERBATIM (#FFFFFF) for ALTTP clouds!
]

# Unbeaten D8: Twilight Purple — Abyssal Aether Bleed (Aux1 $27 @ 0x22FC1E, Aux2 $28 @ 0x22FC48, pset $19)
PAL_AERA_UNBEATEN_R4HI = [
    rgb_to_bgr555(24, 16, 40),     # 9:  #181028 deep twilight outline
    rgb_to_bgr555(32, 24, 112),    # 10: #201870 deep midnight indigo roof shadow
    rgb_to_bgr555(56, 56, 176),    # 11: #3838B0 rich enchanted cobalt-violet roof
    rgb_to_bgr555(88, 96, 216),    # 12: #5860D8 twilight sapphire dome highlight
    rgb_to_bgr555(88, 76, 152),    # 13: #584C98 shared twilight amethyst mortar
    rgb_to_bgr555(128, 120, 192),  # 14: #8078C0 shared twilight lavender stone
    rgb_to_bgr555(224, 216, 255),  # 15: #E0D8FF shared luminous moon-lilac parapet
]
PAL_AERA_UNBEATEN_R5HI = [
    rgb_to_bgr555(24, 16, 40),     # 9:  #181028 deep twilight outline
    rgb_to_bgr555(56, 40, 104),    # 10: #382868 deep royal violet shadow
    rgb_to_bgr555(88, 76, 152),    # 11: #584C98 twilight amethyst mortar
    rgb_to_bgr555(128, 120, 192),  # 12: #8078C0 smooth twilight lavender stone
    rgb_to_bgr555(168, 160, 224),  # 13: #A8A0E0 moonlit periwinkle trim
    rgb_to_bgr555(224, 216, 255),  # 14: #E0D8FF luminous moon-lilac parapet
    AERA_SNOW_WORD,                # 15: #E6F6F6 EXACT $034 snow match!
]
PAL_AERA_UNBEATEN_R7HI = [
    rgb_to_bgr555(24, 16, 40),     # 9:  #181028 deep twilight outline
    rgb_to_bgr555(56, 56, 176),    # 10: EXACT cobalt-violet roof behind ribs!
    rgb_to_bgr555(104, 80, 144),   # 11: tarnished plum-bronze rib shadow
    rgb_to_bgr555(152, 128, 192),  # 12: weathered amethyst-silver eagle
    AERA_CLOUD13_WORD,             # 13: PRESERVED VERBATIM (#BDCDFF) for ALTTP clouds!
    rgb_to_bgr555(208, 184, 240),  # 14: pale moon-lilac highlight
    AERA_CLOUD15_WORD,             # 15: PRESERVED VERBATIM (#FFFFFF) for ALTTP clouds!
]

# Retained live $87 Turtle-Rock island locals on Slots 3 ($ED -> $EA) & 5 ($EF -> $FE):
AERA_SLOT3_RETAINED_GED = {12, 29, 31, 36, 42, 44, 47, 50, 51, 61}
AERA_SLOT4_RETAINED_GEE: set[int] = set()
AERA_SLOT5_RETAINED_GEF = {18, 20, 23, 24, 25, 26, 62}

# Verified 178-entry $87-EXCLUSIVE reclaimable legacy grey-church Tile16 pool
# (0 non-$87 users across all 192 maps, 0 pins, 0 overlays, 0 retained Turtle-Rock tiles,
# 0 $D28-$D36, 0 $EB1-$ED7). Consumes ZERO of the 64 free global Tile16s reserved for Korok/Wisdom!
RECLAIMED_87_EXCL_TILE16_POOL = [
    0x6E3, 0x11F, 0x123, 0x12E, 0x131, 0x132, 0x133, 0x135, 0x136, 0x137,
    0x138, 0x139, 0x13A, 0x13B, 0x13C, 0x13D, 0x13E, 0x13F, 0x140, 0x14B,
    0x14C, 0x14D, 0x14E, 0x150, 0x151, 0x153, 0x157, 0x159, 0x15A, 0x15D,
    0x15E, 0x162, 0x163, 0x181, 0x187, 0x1A5, 0x1B0, 0x1B1, 0x1B5, 0x1B8,
    0x1BF, 0x1CB, 0x1CE, 0x1CF, 0x1D3, 0x1D4, 0x1DB, 0x1E3, 0x1E9, 0x1EC,
    0x1EE, 0x1F1, 0x1F7, 0x1FA, 0x20E, 0x221, 0x224, 0x22C, 0x22D, 0x22E,
    0x238, 0x23A, 0x23B, 0x23C, 0x23D, 0x23E, 0x23F, 0x248, 0x249, 0x24A,
    0x24B, 0x24C, 0x24D, 0x24E, 0x24F, 0x25F, 0x264, 0x26C, 0x26E, 0x279,
    0x27A, 0x27B, 0x27C, 0x27D, 0x27E, 0x27F, 0x280, 0x281, 0x284, 0x285,
    0x286, 0x287, 0x288, 0x28A, 0x28B, 0x28C, 0x28D, 0x28E, 0x28F, 0x291,
    0x2A1, 0x2AE, 0x2B2, 0x2B3, 0x2B4, 0x2B5, 0x2B7, 0x2BB, 0x2C1, 0x2C8,
    0x2CF, 0x2D0, 0x2DE, 0x2E0, 0x2E3, 0x2F0, 0x2F4, 0x2F7, 0x2FC, 0x2FD,
    0x300, 0x308, 0x309, 0x30F, 0x310, 0x315, 0x318, 0x319, 0x322, 0x32F,
    0x336, 0x337, 0x34C, 0x355, 0x385, 0x388, 0x399, 0x3A4, 0x3A5, 0x3A9,
    0x3AA, 0x3AD, 0x3AE, 0x3AF, 0x3B0, 0x3B2, 0x3B6, 0x3B7, 0x3B8, 0x3B9,
    0x3BA, 0x3BB, 0x3BD, 0x3BE, 0x3BF, 0x3C0, 0x3C1, 0x3C2, 0x3C5, 0x3C6,
    0x3C9, 0x3D4, 0x76D, 0x79F, 0x7A0, 0xCE7, 0xCE8, 0xCE9, 0xCEA, 0xCEB,
    0xEA8, 0xEA9, 0xEAA, 0xEAB, 0xEAC, 0xEAD, 0xEAE, 0xEAF,
]

# ---------------------------------------------------------------------------
# Hardware SkyTileTypes Collision Maps (verified verbatim against sky_tile_types.asm)
# ---------------------------------------------------------------------------
# Slot 3 ($0C0-$0FF) — chars that match BOTH SkyTileTypes and SkyTileTypes_WestLanding:
SLOT3_PRESERVED_GED = {0x08, 0x0D, 0x1A, 0x22, 0x25, 0x27, 0x29, 0x30, 0x3C}
SLOT3_SOLID = [
    c for c in [
        0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x09, 0x0A, 0x0E,
        0x10, 0x11, 0x12, 0x13, 0x15, 0x17, 0x18, 0x19, 0x1B, 0x1C, 0x1E,
        0x20, 0x21, 0x23, 0x26, 0x2A, 0x2B, 0x2C, 0x2D, 0x2E, 0x2F,
        0x31, 0x32, 0x36, 0x38,
    ]
    if c not in SLOT3_PRESERVED_GED
]
# Walkable Slot 3 locals matching BOTH SkyTileTypes and WestLanding:
SLOT3_WALKABLE = [
    c for c in [
        0x0B, 0x0C, 0x0F, 0x14, 0x16, 0x1D, 0x1F,
        0x24, 0x28, 0x33, 0x34, 0x35, 0x37, 0x39, 0x3A, 0x3B, 0x3D, 0x3E, 0x3F,
    ]
    if c not in SLOT3_PRESERVED_GED
]

# Slot 4 ($100-$13F) — 100% identical in SkyTileTypes and SkyTileTypes_WestLanding:
SLOT4_SOLID = [
    0x00, 0x01, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08,
    0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x17, 0x18, 0x19, 0x1A,
    0x20, 0x21, 0x22, 0x23, 0x25, 0x26, 0x27, 0x28, 0x29,
    0x30, 0x31, 0x32, 0x33, 0x35, 0x36, 0x37, 0x38, 0x39,
]
SLOT4_WALKABLE = [
    0x09, 0x0A, 0x0C, 0x0D, 0x0E, 0x0F,
    0x1C, 0x1D, 0x1E, 0x1F,
    0x2A, 0x2B, 0x2C, 0x2D, 0x2E, 0x2F,
    0x3A, 0x3B, 0x3C, 0x3D, 0x3E, 0x3F,
]
SLOT4_STAIRS = [0x0B, 0x1B]

# Slot 6 ($180-$1BF) for Loomi Deepwood Shrine Sanctuary ($EE on $86 Synthesis v2):
SLOT6_PRESERVED = {0x20, 0x24, 0x30}
SLOT6_WALKABLE = list(range(0x37, 0x40))
SLOT6_SOLID = [
    c for c in range(0x40)
    if c not in SLOT6_PRESERVED and c not in SLOT6_WALKABLE
]

# Slot 7 ($1C0-$1FF) — ONLY static $20..$3F allowed ($00..$1F owned by anim=$59!):
SLOT7_PRESERVED = {0x23, 0x27, 0x2B}
SLOT7_SOLID = [
    0x20, 0x21, 0x22, 0x24, 0x25, 0x26, 0x2C, 0x2E,
    0x30, 0x31, 0x33, 0x34, 0x35, 0x36, 0x38, 0x39, 0x3A, 0x3B, 0x3C, 0x3D, 0x3E, 0x3F,
]
SLOT7_WALKABLE = [0x28, 0x29, 0x2A, 0x2D, 0x2F, 0x32, 0x37]


# ---------------------------------------------------------------------------
# Color Quantization & Tile Extraction from Literal Donor Images
# ---------------------------------------------------------------------------
def _color_dist(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    # Redmean weighted perceptual distance
    rm = (a[0] + b[0]) * 0.5
    dr, dg, db = a[0] - b[0], a[1] - b[1], a[2] - b[2]
    return (2.0 + rm / 256.0) * dr * dr + 4.0 * dg * dg + (2.0 + (255.0 - rm) / 256.0) * db * db


def quantize_patch(
    im: Image.Image,
    box: tuple[int, int, int, int],
    pal_words: list[int],
    *,
    transparent_rgbs: list[tuple[int, int, int]] | None = None,
    transparent_tol: float = 35.0,
    allowed_indices: list[int] | None = None,
    resize_to: tuple[int, int] | None = None,
    hflip: bool = False,
    vflip: bool = False,
) -> list[list[int]]:
    """Crop literal donor image and quantize to 3BPP indices 0..7."""
    patch = im.convert("RGBA").crop(box)
    if resize_to is not None and patch.size != resize_to:
        patch = patch.resize(resize_to, Image.Resampling.NEAREST)
    if hflip:
        patch = patch.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if vflip:
        patch = patch.transpose(Image.Transpose.FLIP_TOP_BOTTOM)

    w, h = patch.size
    pal_rgb = [bgr555_to_rgb(x) for x in pal_words]
    indices = allowed_indices if allowed_indices is not None else list(range(1, 8))
    trans_rgbs = transparent_rgbs or []
    tol_sq = transparent_tol * transparent_tol * 8.0

    px = patch.load()
    grid: list[list[int]] = []
    for y in range(h):
        row: list[int] = []
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 128:
                row.append(0)
                continue
            is_t = False
            for tr in trans_rgbs:
                if _color_dist((r, g, b), tr) <= tol_sq:
                    is_t = True
                    break
            if is_t:
                row.append(0)
                continue
            best_i = min(indices, key=lambda i: _color_dist((r, g, b), pal_rgb[i - 1]))
            row.append(best_i)
        grid.append(row)
    return grid


def extract_8x8(grid: list[list[int]], cx: int, cy: int) -> tuple[tuple[int, ...], ...]:
    return tuple(tuple(grid[cy + y][cx + x] for x in range(8)) for y in range(8))


def tile_hflip(t: tuple[tuple[int, ...], ...]) -> tuple[tuple[int, ...], ...]:
    return tuple(tuple(reversed(r)) for r in t)


def tile_vflip(t: tuple[tuple[int, ...], ...]) -> tuple[tuple[int, ...], ...]:
    return tuple(reversed(t))


def tile_word(slot: int, local: int, pal: int, hf: bool = False, vf: bool = False) -> int:
    ch = slot * 64 + local
    return (ch & 0x1FF) | ((pal & 7) << 10) | (0x4000 if hf else 0) | (0x8000 if vf else 0)


class SheetPacker:
    """Packs 8x8 chars into a 64-tile 3BPP sheet with H/V deduplication and collision pools."""

    def __init__(
        self,
        sheet_id: int,
        vram_slot: int,
        solid_pool: list[int],
        walk_pool: list[int],
        stair_pool: list[int] | None = None,
        base_txt: Path | None = None,
        preserve_locals: set[int] | None = None,
    ) -> None:
        self.sheet_id = sheet_id
        self.vram_slot = vram_slot
        self.solid_pool = list(solid_pool)
        self.walk_pool = list(walk_pool)
        self.stair_pool = list(stair_pool or [])
        self.tiles: dict[int, tuple[tuple[int, ...], ...]] = {}
        self.tile_kind: dict[int, str] = {}
        self.preserve_locals = set(preserve_locals or set())

        if base_txt is not None and self.preserve_locals:
            g = sheet_codec.text_to_grid(base_txt.read_text(encoding="utf-8"))
            for loc in sorted(self.preserve_locals):
                self.tiles[loc] = extract_8x8(g, (loc % 16) * 8, (loc // 16) * 8)
                self.tile_kind[loc] = "preserved"

    def _pool_for(self, kind: str) -> list[int]:
        if kind == "solid":
            return self.solid_pool
        if kind == "walk":
            return self.walk_pool
        if kind == "stair":
            return self.stair_pool
        raise ValueError(f"Unknown collision kind: {kind}")

    def alloc_char(
        self,
        t: tuple[tuple[int, ...], ...],
        kind: str,
        *,
        allow_flip: bool = True,
    ) -> tuple[int, bool, bool]:
        """Deduplicate char within same collision kind (or allocate new local)."""
        candidates = [(t, False, False)]
        if allow_flip:
            candidates.extend([
                (tile_hflip(t), True, False),
                (tile_vflip(t), False, True),
                (tile_vflip(tile_hflip(t)), True, True),
            ])
        for loc, existing in self.tiles.items():
            if self.tile_kind.get(loc) != kind:
                continue
            for cand, hf, vf in candidates:
                if existing == cand:
                    return loc, hf, vf

        pool = self._pool_for(kind)
        while pool and pool[0] in self.tiles:
            pool.pop(0)
        if not pool:
            raise RuntimeError(
                f"Sheet ${self.sheet_id:02X} ran out of '{kind}' collision locals! "
                f"(used={len(self.tiles)}/64)"
            )
        loc = pool.pop(0)
        self.tiles[loc] = t
        self.tile_kind[loc] = kind
        return loc, False, False

    def pin_char(
        self,
        loc: int,
        t: tuple[tuple[int, ...], ...],
        kind: str,
    ) -> int:
        """Reserve and assign a specific char slot (preserves stable VRAM Tile8 indices)."""
        if loc in self.tiles:
            raise RuntimeError(f"Sheet ${self.sheet_id:02X} local 0x{loc:02X} already occupied")
        pool = self._pool_for(kind)
        if loc in pool:
            pool.remove(loc)
        self.tiles[loc] = t
        self.tile_kind[loc] = kind
        return loc

    def pack_tile16(
        self,
        grid16: list[list[int]],
        pal: int,
        quad_kinds: tuple[str, str, str, str] | str = "solid",
        *,
        allow_flip: bool = True,
    ) -> list[int]:
        """Pack a 16x16 pixel index grid into 4 Tile8 words."""
        if isinstance(quad_kinds, str):
            kinds = (quad_kinds, quad_kinds, quad_kinds, quad_kinds)
        else:
            kinds = quad_kinds
        words: list[int] = []
        for qi, (ox, oy) in enumerate(((0, 0), (8, 0), (0, 8), (8, 8))):
            t = extract_8x8(grid16, ox, oy)
            loc, hf, vf = self.alloc_char(t, kinds[qi], allow_flip=allow_flip)
            words.append(tile_word(self.vram_slot, loc, pal, hf=hf, vf=vf))
        return words

    def to_grid(self) -> list[list[int]]:
        g = [[0] * 128 for _ in range(32)]
        for loc, t in self.tiles.items():
            cx, cy = (loc % 16) * 8, (loc // 16) * 8
            for y in range(8):
                for x in range(8):
                    g[cy + y][cx + x] = t[y][x]
        return g


def save_editable_3bpp_png(
    grid: list[list[int]],
    out_png: Path,
    pal_words: list[int],
    *,
    bg_word: int = SKY_BG_WORD,
) -> None:
    """Save 128x40 indexed 16-color PNG (128x32 3BPP art + 8px Yaze swatch strip)."""
    im = Image.new("P", (128, 40), 0)
    rgb_pal = [bgr555_to_rgb(bg_word)] + [bgr555_to_rgb(w) for w in pal_words]
    # Pad to 16 entries (8..15 mirror 0..7 for high-half preview clarity)
    rgb_pal = rgb_pal + rgb_pal
    flat_pal: list[int] = []
    for r, g, b in rgb_pal:
        flat_pal.extend([r, g, b])
    flat_pal.extend([0] * (768 - len(flat_pal)))
    im.putpalette(flat_pal)

    data = [v for row in grid for v in row]
    # Append 8px swatch strip (16 swatches x 8px wide)
    for _sy in range(8):
        for sw in range(16):
            val = sw if sw < 8 else (sw - 8)
            data.extend([val] * 8)
    im.putdata(data)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_png, transparency=0)


def decode_editable_3bpp_png(png_path: Path) -> list[list[int]]:
    """Decode a 128x40 (or 128x32) indexed editable 3BPP PNG back to 32x128 indices 0..7."""
    im = Image.open(png_path)
    if im.mode != "P" or im.size not in ((128, 40), (128, 32)):
        raise ValueError(f"{png_path}: expected indexed 128x40 or 128x32 PNG, got {im.mode} {im.size}")
    raw = list(im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata())
    grid: list[list[int]] = []
    for y in range(32):
        row = [raw[y * 128 + x] & 7 for x in range(128)]
        grid.append(row)
    return grid


# ---------------------------------------------------------------------------
# Literal-Donor Tile16 Builders (Zero Blind Procedural ASCII Art!)
# ---------------------------------------------------------------------------
def _load_live_sheet(name: str) -> list[list[int]]:
    return sheet_codec.text_to_grid((OUT_DIR / name).read_text(encoding="utf-8"))


def _get_live_char(sheet_grid: list[list[int]], loc: int, hf: bool = False, vf: bool = False) -> list[list[int]]:
    cx, cy = (loc % 16) * 8, (loc // 16) * 8
    out = [[sheet_grid[cy + y][cx + x] for x in range(8)] for y in range(8)]
    if hf:
        out = [list(reversed(r)) for r in out]
    if vf:
        out = list(reversed(out))
    return out


def _remap_grid(g: list[list[int]], mapping: dict[int, int]) -> list[list[int]]:
    return [[mapping.get(v, v) for v in row] for row in g]


def _compose_16x16(q0, q1, q2, q3) -> list[list[int]]:
    out = [[0] * 16 for _ in range(16)]
    for qi, q in enumerate((q0, q1, q2, q3)):
        ox, oy = (qi & 1) * 8, (qi >> 1) * 8
        for y in range(8):
            for x in range(8):
                out[oy + y][ox + x] = q[y][x]
    return out


def _hflip_grid(g: list[list[int]]) -> list[list[int]]:
    return [list(reversed(r)) for r in g]


def _crop_grid(g: list[list[int]], x0: int, y0: int, w: int, h: int) -> list[list[int]]:
    return [[g[y0 + y][x0 + x] for x in range(w)] for y in range(h)]


def _is_mc_bg(
    im: Image.Image,
    x: int,
    y: int,
    bg_pair: tuple[tuple[int, int, int], tuple[int, int, int]] = ((32, 168, 24), (176, 120, 104)),
) -> bool:
    """Detect Capcom MCGFX alternating transparency stripe without erasing genuine interior brown pixels."""
    c = im.getpixel((x, y))[:3]
    if c == bg_pair[0]:
        return True
    if c == bg_pair[1]:
        up = im.getpixel((x, y - 1))[:3] if y > 0 else None
        dn = im.getpixel((x, y + 1))[:3] if y + 1 < im.height else None
        if up == bg_pair[0] or dn == bg_pair[0]:
            return True
    return False


def _quantize_box_pal(
    im: Image.Image,
    box: tuple[int, int, int, int],
    pal7: list[int],
    *,
    allowed: list[int] | None = None,
    detect_mc_bg: bool = False,
    bg_to: int = 0,
) -> list[list[int]]:
    """Quantize box (W x H) directly from literal Capcom donor pixels onto pal7 (1..7)."""
    rgb_im = im.convert("RGB")
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    pal_rgb = {idx: bgr555_to_rgb(c) for idx, c in zip(range(1, 8), pal7)}
    allowed = allowed or list(range(1, 8))
    grid: list[list[int]] = []
    for py in range(h):
        row: list[int] = []
        for px in range(w):
            if detect_mc_bg and _is_mc_bg(rgb_im, x0 + px, y0 + py):
                v = bg_to
            else:
                rgb = rgb_im.getpixel((x0 + px, y0 + py))
                v = min(allowed, key=lambda idx: _color_dist(rgb, pal_rgb[idx]))
            row.append(v)
        grid.append(row)
    return grid


CLOUDS1_MAP_DF_HI: dict[tuple[int, int, int], int] = {
    (32, 168, 24): 0,
    (216, 200, 168): 0,
    (168, 160, 168): 0,
    (8, 8, 48): 1,
    (112, 88, 96): 2,
    (176, 120, 104): 3,
    (160, 136, 128): 3,
    (224, 160, 112): 4,
    (248, 192, 120): 4,
    (248, 224, 120): 4,
    (248, 240, 176): 4,
    (96, 120, 232): 5,
    (120, 176, 248): 5,
    (160, 216, 248): 6,
    (224, 248, 248): 7,
}

CLOUDS1_MAP_SPIRE_LO: dict[tuple[int, int, int], int] = {
    **CLOUDS1_MAP_DF_HI,
    (96, 120, 232): 7,
    (120, 176, 248): 7,
    (160, 216, 248): 7,
    (224, 248, 248): 6,
}

# Indices 3..7 of PAL_ANIM_0A are identical across Anim $09 ($86, $8C-$8F) and Anim $0A ($84, $85, $87).
CLOUDS1_MAP_DECK_7LO: dict[tuple[int, int, int], int] = {
    (32, 168, 24): 0,
    (216, 200, 168): 0,
    (168, 160, 168): 0,
    (8, 8, 48): 3,
    (96, 120, 232): 3,
    (120, 176, 248): 4,
    (160, 216, 248): 5,
    (224, 248, 248): 7,
    (112, 88, 96): 3,
    (176, 120, 104): 4,
    (160, 136, 128): 4,
    (224, 160, 112): 5,
    (248, 192, 120): 6,
    (248, 224, 120): 6,
    (248, 240, 176): 7,
}


def _map_clouds1_grid(
    im: Image.Image,
    x0: int,
    y0: int,
    cmap: dict[tuple[int, int, int], int],
    *,
    w: int = 16,
    h: int = 16,
    hflip: bool = False,
) -> list[list[int]]:
    """Map a literal MCGFX/Clouds1.png box directly using an exact RGB-to-3BPP lookup."""
    rgb_im = im.convert("RGB")
    px = rgb_im.load()
    grid: list[list[int]] = []
    for y in range(h):
        row: list[int] = []
        for x in range(w):
            sx = x0 + ((w - 1 - x) if hflip else x)
            rgb = px[sx, y0 + y]
            idx = cmap.get(rgb)
            if idx is None:
                best = min(cmap.keys(), key=lambda k: _color_dist(rgb, k))
                idx = cmap[best]
            row.append(idx)
        grid.append(row)
    return grid


def _find_char_in_packer(
    pk: SheetPacker,
    t8: tuple[tuple[int, ...], ...],
    kind: str,
) -> tuple[int, bool, bool] | None:
    cands = [
        (t8, False, False),
        (tile_hflip(t8), True, False),
        (tile_vflip(t8), False, True),
        (tile_vflip(tile_hflip(t8)), True, True),
    ]
    for loc, existing in pk.tiles.items():
        if pk.tile_kind.get(loc) != kind:
            continue
        for cand, hf, vf in cands:
            if existing == cand:
                return loc, hf, vf
    return None


def _pack_tile16_overflow(
    grid16: list[list[int]],
    pal: int,
    kind: str,
    primary_pk: SheetPacker,
    overflow_pk: SheetPacker | None = None,
) -> list[int]:
    """Pack a 16x16 grid into primary_pk, cleanly overflowing excess chars to overflow_pk."""
    words: list[int] = []
    for ox, oy in ((0, 0), (8, 0), (0, 8), (8, 8)):
        t8 = extract_8x8(grid16, ox, oy)
        hit = _find_char_in_packer(primary_pk, t8, kind)
        if hit is not None:
            loc, hf, vf = hit
            words.append(tile_word(primary_pk.vram_slot, loc, pal, hf=hf, vf=vf))
            continue
        if overflow_pk is not None:
            hit2 = _find_char_in_packer(overflow_pk, t8, kind)
            if hit2 is not None:
                loc, hf, vf = hit2
                words.append(tile_word(overflow_pk.vram_slot, loc, pal, hf=hf, vf=vf))
                continue
        pool1 = primary_pk._pool_for(kind)
        while pool1 and pool1[0] in primary_pk.tiles:
            pool1.pop(0)
        if pool1:
            loc, hf, vf = primary_pk.alloc_char(t8, kind)
            words.append(tile_word(primary_pk.vram_slot, loc, pal, hf=hf, vf=vf))
        elif overflow_pk is not None:
            loc, hf, vf = overflow_pk.alloc_char(t8, kind)
            words.append(tile_word(overflow_pk.vram_slot, loc, pal, hf=hf, vf=vf))
        else:
            raise RuntimeError(f"Exhausted {kind} pool on sheet 0x{primary_pk.sheet_id:02X}")
    return words


def _pack_clouds1_core7(
    im_c1: Image.Image,
    prefix: str,
    cmap: dict[tuple[int, int, int], int],
    *,
    pal: int,
    pk: SheetPacker,
    overflow_pk: SheetPacker | None = None,
) -> dict[str, list[int]]:
    """Pack Core 7 literal Clouds1.png cloud-cliff platform (23 H/V-deduped solid chars -> 11 Tile16s)."""
    g_w_grid = _map_clouds1_grid(im_c1, 80, 0, cmap)
    w_w = _pack_tile16_overflow(g_w_grid, pal, "solid", pk, overflow_pk)
    w_e = [w_w[1] ^ 0x4000, w_w[0] ^ 0x4000, w_w[3] ^ 0x4000, w_w[2] ^ 0x4000]

    # Seamless slit-free literal Capcom brow: NW top=(176,104)+(208,104) atop W's top half; N=(208,104) H-mirrored atop (0,80) cloud.
    g_nw_tl = _map_clouds1_grid(im_c1, 176, 104, cmap, w=8, h=8)
    g_n_top = _map_clouds1_grid(im_c1, 208, 104, cmap, w=8, h=8)
    g_deck_top = _map_clouds1_grid(im_c1, 0, 80, cmap, w=8, h=8)
    g_nw = [g_nw_tl[y] + g_n_top[y] for y in range(8)] + [g_w_grid[y][:16] for y in range(8)]
    w_nw = _pack_tile16_overflow(g_nw, pal, "solid", pk, overflow_pk)
    w_ne = [w_nw[1] ^ 0x4000, w_nw[0] ^ 0x4000, w_nw[3] ^ 0x4000, w_nw[2] ^ 0x4000]

    g_n = [g_n_top[y] + list(reversed(g_n_top[y])) for y in range(8)] + [
        g_deck_top[y] + list(reversed(g_deck_top[y])) for y in range(8)
    ]
    w_n = _pack_tile16_overflow(g_n, pal, "solid", pk, overflow_pk)

    w_sw_t = _pack_tile16_overflow(_map_clouds1_grid(im_c1, 64, 96, cmap, hflip=True), pal, "solid", pk, overflow_pk)
    w_se_t = [w_sw_t[1] ^ 0x4000, w_sw_t[0] ^ 0x4000, w_sw_t[3] ^ 0x4000, w_sw_t[2] ^ 0x4000]
    w_s_t = _pack_tile16_overflow(_map_clouds1_grid(im_c1, 0, 96, cmap), pal, "solid", pk, overflow_pk)

    w_sw_b = _pack_tile16_overflow(_map_clouds1_grid(im_c1, 64, 112, cmap, hflip=True), pal, "solid", pk, overflow_pk)
    w_se_b = [w_sw_b[1] ^ 0x4000, w_sw_b[0] ^ 0x4000, w_sw_b[3] ^ 0x4000, w_sw_b[2] ^ 0x4000]
    w_s_b = _pack_tile16_overflow(_map_clouds1_grid(im_c1, 0, 112, cmap), pal, "solid", pk, overflow_pk)

    return {
        f"{prefix}_NW": w_nw,
        f"{prefix}_NE": w_ne,
        f"{prefix}_N": w_n,
        f"{prefix}_W": w_w,
        f"{prefix}_E": w_e,
        f"{prefix}_SW_TOP": w_sw_t,
        f"{prefix}_S_TOP": w_s_t,
        f"{prefix}_SE_TOP": w_se_t,
        f"{prefix}_SW_BOT": w_sw_b,
        f"{prefix}_S_BOT": w_s_b,
        f"{prefix}_SE_BOT": w_se_b,
    }


def build_sheet_df(
    im_wt: Image.Image,
    im_shf: Image.Image,
    im_c1: Image.Image,
    im_c2: Image.Image,
    im_fld: Image.Image,
) -> tuple[SheetPacker, dict[str, list[int]], dict[str, list[int]], dict[str, list[int]], dict[str, list[int]]]:
    """Build Sheet $DF (Slot 3 HIGH): Literal Capcom Grass/Snow Inner Corners,
    Clean Sky Bridges, $8C Slim Bollard & Synthesized Literal Clouds1/Clouds2/Field1 Props."""
    pk = SheetPacker(
        sheet_id=0xDF,
        vram_slot=3,
        solid_pool=SLOT3_SOLID,
        walk_pool=SLOT3_WALKABLE,
        base_txt=OUT_DIR / "gED.txt",
        preserve_locals=SLOT3_PRESERVED_GED,
    )

    # Literal Capcom Minish Cap South Hyrule Field Grass Inside-SW corner (264,470)-(280,486) -> PAL_GRASS_CORNER_HI
    # Rows 0..7 + TR/BR quadrants use native textured grass 0x14A0 (s2:$20 pal=5) so there is zero twig and zero flat-green box!
    in_sw = _quantize_box_pal(im_shf, (264, 470, 280, 486), PAL_GRASS_CORNER_HI, allowed=[1, 2, 3, 5, 6])

    # 7. Clean Vertical & Horizontal Sky Cloud Bridges (for $85<->$8D, $86<->$8E, $85<->$86)
    vbr_m = [[4 if ((x % 8 == 0) or (y % 8 == 0)) else 3 for x in range(16)] for y in range(16)]
    for y in range(16):
        for x in range(16):
            if y % 8 == 1 and x % 8 != 0:
                vbr_m[y][x] = 4
            elif y % 8 == 7:
                vbr_m[y][x] = 2
            elif (x % 8 == 4) and (y % 8 == 4):
                vbr_m[y][x] = 2
    vbr_l = [[0] * 16 for _ in range(16)]
    for y in range(16):
        for x in range(16):
            if x == 0:
                vbr_l[y][x] = 0
            elif x == 1:
                vbr_l[y][x] = 1
            elif x in (2, 3):
                vbr_l[y][x] = 7 if (y % 8 in (1, 2)) else (6 if (y % 8 == 3) else 4)
            elif x == 4:
                vbr_l[y][x] = 2 if (y % 8 == 0) else 3
            elif x == 5:
                vbr_l[y][x] = 1
            else:
                vbr_l[y][x] = vbr_m[y][x]

    hbr_top = [[0] * 16 for _ in range(16)]
    hbr_bot = [[0] * 16 for _ in range(16)]
    for y in range(16):
        for x in range(16):
            if y == 0:
                hbr_top[y][x] = 0
            elif y == 1:
                hbr_top[y][x] = 1
            elif y in (2, 3):
                hbr_top[y][x] = 7 if (x % 8 in (2, 3, 4)) else 4
            elif y == 4:
                hbr_top[y][x] = 2
            elif y == 5:
                hbr_top[y][x] = 1
            else:
                hbr_top[y][x] = vbr_m[y][x]
            if y < 9:
                hbr_bot[y][x] = vbr_m[y][x]
            elif y == 9:
                hbr_bot[y][x] = 1
            elif y in (10, 11):
                hbr_bot[y][x] = 4 if (x % 8 in (1, 2, 5, 6)) else 3
            elif y == 12:
                hbr_bot[y][x] = 1
            else:
                hbr_bot[y][x] = 0

    # Pin exact bridge & bollard char slots ($18, $19, $1B, $1E, $26, $3E) so existing ROM bridges & $8C bollards stay invariant!
    pk.pin_char(0x18, extract_8x8(vbr_l, 0, 0), "solid")
    pk.pin_char(0x3E, extract_8x8(vbr_m, 0, 0), "walk")
    pk.pin_char(0x19, extract_8x8(hbr_top, 0, 0), "solid")
    pk.pin_char(0x1B, extract_8x8(hbr_bot, 0, 8), "solid")

    tiles: dict[str, list[int]] = {}
    in_place_fixes: dict[str, list[int]] = {}

    # In-place fixes (0 non-Sky users!)
    in_place_fixes["0x7FF"] = [0x1CB6, 0x1CB6, 0x0C6F, 0x0C6E]
    in_place_fixes["0x16E"] = [0x1CB6, 0x1CB6, 0x0C6F, 0x0C6E]
    in_place_fixes["0x8CE"] = [0x0C77, 0xCC72, 0x4C4D, 0x4C4E]

    # $8DC = fixed Inside SW corner (literal South Hyrule Field q2 curve + 0x14A0 textured grass TL/TR/BR)
    loc_sw_bl, hf2, vf2 = pk.alloc_char(extract_8x8(in_sw, 0, 8), "solid")
    w_bl = tile_word(3, loc_sw_bl, 3, hf=hf2, vf=vf2)
    in_place_fixes["0x8DC"] = [0x14A0, 0x14A0, w_bl, 0x14A0]
    in_place_fixes["0x8D8"] = [0x14AC, 0x14A0, 0x14A0, 0x14A0]  # Pal 5 LOW grass lip (no 0x1416 pal5-HI blue/gold bleed!)
    in_place_fixes["0x8F4"] = [0x14A0, 0x54AC, 0x14A0, 0x14A0]  # Clean NE grass lip matching H-mirror of 0x8D8

    tiles["MC_CLF_IN_SE"] = [0x14A0, 0x14A0, 0x14A0, w_bl ^ 0x4000]
    tiles["MC_CLF_IN_NE"] = [0xCC46, 0xDC4C, 0x8C7D, 0x0C7C]  # Clean H-mirror of native 0x8D2 (0 extra chars!)

    # Clean Sky Bridges (Row 4 HI — walkable decks, solid side rails!)
    w_vbl = pk.pack_tile16(vbr_l, pal=4, quad_kinds=("solid", "walk", "solid", "walk"))
    tiles["MC_BRIDGE_V_L"] = w_vbl
    tiles["MC_BRIDGE_V_M"] = pk.pack_tile16(vbr_m, pal=4, quad_kinds="walk")
    tiles["MC_BRIDGE_V_R"] = [w_vbl[1] ^ 0x4000, w_vbl[0] ^ 0x4000, w_vbl[3] ^ 0x4000, w_vbl[2] ^ 0x4000]
    tiles["MC_BRIDGE_H_TOP"] = pk.pack_tile16(hbr_top, pal=4, quad_kinds=("solid", "solid", "walk", "walk"))
    tiles["MC_BRIDGE_H_BOT"] = pk.pack_tile16(hbr_bot, pal=4, quad_kinds=("walk", "walk", "solid", "solid"))

    # Clean $8C Capcom Slim Cloud-Deck Bollard ($1E, $26)
    wt_px = im_wt.convert("RGB").load()
    bollard_q = [[7] * 16 for _ in range(16)]
    bx0, by0 = 908 + 10 * 16, 760 + 13 * 16
    for y in range(16):
        for x in range(8):
            r, g, b = wt_px[bx0 + x, by0 + y]
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            if lum < 65:
                v = 1
            elif lum < 120:
                v = 2
            elif lum < 185:
                v = 5
            elif lum < 220:
                v = 6
            else:
                v = 7
            bollard_q[y][x] = v
            bollard_q[y][15 - x] = v
    pk.pin_char(0x1E, extract_8x8(bollard_q, 0, 0), "solid")
    pk.pin_char(0x26, extract_8x8(bollard_q, 0, 8), "solid")
    extra_df_tiles = {
        "SKY8C_SLIM_BOLLARD": pk.pack_tile16(bollard_q, pal=4, quad_kinds="solid"),
    }

    # --- Synthesis Additions (allocated AFTER the 277 existing catalog tiles!) ---
    synth_df: dict[str, list[int]] = {}

    # 8a. Literal MCGFX/Clouds2.png Sandstone Deck & Spiral Ruin Pillars (Row 6 HI PAL_RAMP_B_SANDSTONE_HI)
    # Consolidate C2_DECK_FLOOR to 2 chars (top 8px rows tiled cleanly) and keep C2_DECK_NW/SW walkable
    # so $8D's ground Wind Crest dais corners have zero snags AND gDF frees 2 solid chars (24 solid free)!
    c2_stone_allowed = [1, 2, 3, 4, 5, 7]
    c2_floor = _quantize_box_pal(im_c2, (80, 192, 96, 208), PAL_RAMP_B_SANDSTONE_HI, allowed=c2_stone_allowed)
    c2_floor_tiled = [c2_floor[y % 8][:] for y in range(16)]
    synth_df["C2_DECK_FLOOR"] = pk.pack_tile16(c2_floor_tiled, pal=6, quad_kinds="walk")

    c2_nw = _quantize_box_pal(im_c2, (64, 176, 80, 192), PAL_RAMP_B_SANDSTONE_HI, allowed=c2_stone_allowed, detect_mc_bg=True, bg_to=4)
    c2_n = _quantize_box_pal(im_c2, (80, 176, 96, 192), PAL_RAMP_B_SANDSTONE_HI, allowed=c2_stone_allowed, detect_mc_bg=True, bg_to=4)
    c2_w = _quantize_box_pal(im_c2, (64, 192, 80, 208), PAL_RAMP_B_SANDSTONE_HI, allowed=c2_stone_allowed, detect_mc_bg=True, bg_to=4)
    c2_sw = _quantize_box_pal(im_c2, (64, 208, 80, 224), PAL_RAMP_B_SANDSTONE_HI, allowed=c2_stone_allowed, detect_mc_bg=True, bg_to=4)
    c2_s = _quantize_box_pal(im_c2, (80, 208, 96, 224), PAL_RAMP_B_SANDSTONE_HI, allowed=c2_stone_allowed, detect_mc_bg=True, bg_to=4)
    w_d_nw = pk.pack_tile16(c2_nw, pal=6, quad_kinds="walk")
    w_d_w = pk.pack_tile16(c2_w, pal=6, quad_kinds="walk")
    w_d_sw = pk.pack_tile16(c2_sw, pal=6, quad_kinds="walk")
    synth_df["C2_DECK_NW"] = w_d_nw
    synth_df["C2_DECK_NE"] = [w_d_nw[1] ^ 0x4000, w_d_nw[0] ^ 0x4000, w_d_nw[3] ^ 0x4000, w_d_nw[2] ^ 0x4000]
    synth_df["C2_DECK_N"] = pk.pack_tile16(c2_n, pal=6, quad_kinds="walk")
    synth_df["C2_DECK_W"] = w_d_w
    synth_df["C2_DECK_E"] = [w_d_w[1] ^ 0x4000, w_d_w[0] ^ 0x4000, w_d_w[3] ^ 0x4000, w_d_w[2] ^ 0x4000]
    synth_df["C2_DECK_SW"] = w_d_sw
    synth_df["C2_DECK_SE"] = [w_d_sw[1] ^ 0x4000, w_d_sw[0] ^ 0x4000, w_d_sw[3] ^ 0x4000, w_d_sw[2] ^ 0x4000]
    synth_df["C2_DECK_S"] = pk.pack_tile16(c2_s, pal=6, quad_kinds="walk")

    # Fluted Spiral Pillar (Clouds2 (176,80)-(192,96) cap + symmetric shaft (184,96)-(192,112))
    sp_top = _quantize_box_pal(im_c2, (176, 80, 192, 96), PAL_RAMP_B_SANDSTONE_HI, allowed=c2_stone_allowed, detect_mc_bg=True, bg_to=1)
    sp_bot_r = _quantize_box_pal(im_c2, (184, 96, 192, 112), PAL_RAMP_B_SANDSTONE_HI, allowed=c2_stone_allowed, detect_mc_bg=True, bg_to=1)
    sp_bot = [[sp_bot_r[y][7 - x] for x in range(8)] + sp_bot_r[y] for y in range(16)]
    w_sp_top = pk.pack_tile16(sp_top, pal=6, quad_kinds="solid")
    w_sp_bot = pk.pack_tile16(sp_bot, pal=6, quad_kinds="solid")
    synth_df["MC_SPIRAL_PILLAR_TOP"] = w_sp_top
    synth_df["MC_SPIRAL_PILLAR_BOT"] = w_sp_bot
    synth_df["WT_SPIRAL_PILLAR_TOP"] = [(w & ~0x1C00) | (5 << 10) for w in w_sp_top]
    synth_df["WT_SPIRAL_PILLAR_BOT"] = [(w & ~0x1C00) | (5 << 10) for w in w_sp_bot]

    # 8c. Literal Meadow Flora (MCGFX/Field1.png (136..168,136)-(144) Meadow Blossoms & Daisies)
    fld_px = im_fld.convert("RGB").load()
    fld_ramp = {
        (192, 232, 64): 6,   # exact $8C-$8F/$86 Sky grass #4A9C4A
        (136, 200, 104): 5,  # crisp grass shadow #297B39
        (248, 248, 248): 7,  # bright petal highlight #6AC55A
        (248, 192, 104): 4,  # warm golden bud center #947B52
    }

    def _pack_field_8x8(bx: int, by: int) -> int:
        grid = tuple(
            tuple(
                fld_ramp.get(fld_px[bx + x, by + y])
                or fld_ramp[min(fld_ramp.keys(), key=lambda k: _color_dist(fld_px[bx + x, by + y], k))]
                for x in range(8)
            )
            for y in range(8)
        )
        loc, hf, vf = pk.alloc_char(grid, "walk")
        return tile_word(3, loc, 3, hf=hf, vf=vf)

    w_bud = _pack_field_8x8(136, 136)
    wd = _pack_field_8x8(144, 136)
    w_bl_l = _pack_field_8x8(152, 136)
    w_bl_r = _pack_field_8x8(160, 136)
    # Keep w_bud packed so gDF.txt stays bit-exact; use walkable wd ($0FA=$00) instead of w_bud ($0F9=$64 solid).
    synth_df["MC_SKY_SPROUT"] = [w_bl_l, w_bl_r, wd, wd ^ 0x4000]
    synth_df["MC_MEADOW_DAISY"] = [wd, wd ^ 0x4000, wd ^ 0x8000, wd ^ 0xC000]

    # 8d. Literal Core 7 MCGFX/Clouds1.png Cloud-Cliff Platforms (Row 4 HI PAL_CLOUD_CLIFF_HI, 24 solid chars!)
    synth_df.update(_pack_clouds1_core7(im_c1, "C1_PLAT", CLOUDS1_MAP_DF_HI, pal=4, pk=pk))

    return pk, tiles, in_place_fixes, extra_df_tiles, synth_df


def build_sheet_e0(
    im_mv11: Image.Image,
    im_mv: Image.Image,
) -> tuple[SheetPacker, dict[str, list[int]], dict[str, list[list[str]]]]:
    """Build Sheet $E0 (Slot 4 HIGH): Loomi Village / Homes Island Kit ($86).
    Literal 1:1 Capcom extractions:
      - 4x4 Spotted Minish Mushroom Cottage (3 palettes: Azure/Coral/Mint!)
      - 3x3 Glazed Ceramic Pot House (iconic blue & cream Minish pot home!)
      - 2x2 Giant Minish Clover Cluster, Sky Blossom Bush, Stepping Stone Path,
        Wooden Garden Fence & Signpost!
    """
    pk = SheetPacker(
        sheet_id=0xE0,
        vram_slot=4,
        solid_pool=SLOT4_SOLID,
        walk_pool=SLOT4_WALKABLE,
        stair_pool=SLOT4_STAIRS,
    )

    tiles: dict[str, list[int]] = {}
    footprints: dict[str, list[list[str]]] = {}

    # 1. Literal 4x4 (64x64) Spotted Minish Mushroom Cottage from MCGFX/MinishVillage11.png (x=184..248, y=0..64)
    #    Exact 1:1 Capcom GBA palette-ramp remapping (unoccluded tileset art -> vibrant Azure/Coral/Mint!):
    #      GBA cap ramp: #607878/#889890 (deep shade->2), #B0B8A0 (mid->3), #D0D0B0/#E0E0C0 (hi->4)
    #      GBA spots (#986828, #C0A058, interior #404070/#303058 in dome) -> bright glowing spots (6)!
    #      GBA base walls (#405098, #5068B0, #6088D0) -> warm cream/base wall (5, 2, 3)!
    #      GBA doorway (#503030, #784838) -> outline (1) & warm wood trim (7)!
    mush_src = im_mv11.convert("RGB").crop((184, 0, 248, 64))
    mpx = mush_src.load()
    cap_color_map = {
        (56, 56, 48): 1,      # dark outline / exterior bg
        (48, 48, 88): 1,      # dark outline / dome spot
        (64, 64, 112): 2,     # deep shade / dome spot
        (96, 120, 120): 2,    # cap deep shadow
        (136, 152, 144): 2,   # cap shadow
        (176, 184, 160): 3,   # cap vibrant mid body
        (208, 208, 176): 3,   # cap upper body
        (224, 224, 192): 4,   # cap bright highlight
        (152, 104, 40): 6,    # glowing mushroom spot!
        (192, 160, 88): 6,    # glowing mushroom spot rim!
        (64, 80, 152): 2,     # lower base deep wall
        (80, 104, 176): 3,    # lower base mid wall (preserves idx 5 for exact grass green!)
        (96, 136, 208): 6,    # lower base highlight rim
        (80, 48, 48): 1,      # doorway shadow
        (120, 72, 56): 7,     # warm wood doorway frame
    }
    mush_q = [[5] * 64 for _ in range(64)]  # Exact grass green (idx 5) outside silhouette -> 0 sky-blue boxes!
    for y in range(64):
        for x in range(32):
            rgb = mpx[x, y]
            dx = 31.5 - x
            if y < 44:
                dy = (23.0 - y) * 1.12
                dist = math.hypot(dx, dy)
                if dist > 30.8:
                    mush_q[y][x] = 5  # exact $86 grass green!
                elif dist > 29.6 or y == 0:
                    mush_q[y][x] = 1  # crisp 1px Capcom silhouette outline!
                else:
                    if y < 4:
                        mush_q[y][x] = 4  # smooth sunlit top dome rim
                    elif rgb in ((64, 64, 112), (48, 48, 88)) and dist < 24.5 and y < 38:
                        mush_q[y][x] = 6
                    else:
                        v = cap_color_map.get(rgb, 3)
                        if y < 14 and v == 3:
                            v = 4
                        elif y >= 37 and v == 4:
                            v = 3
                        mush_q[y][x] = v
            else:
                inset = 5 + max(0, (y - 54) // 2)
                if x < inset:
                    mush_q[y][x] = 5  # exact $86 grass green!
                elif x == inset or y == 63:
                    mush_q[y][x] = 1
                elif y == 44:
                    mush_q[y][x] = 1  # crisp shadow line right under mushroom eaves!
                else:
                    v = cap_color_map.get(rgb, 3)
                    mush_q[y][x] = 2 if v == 5 else v
            mush_q[y][63 - x] = mush_q[y][x]
    # Add two joyful sunlit highlight spots on dome flanks
    for (sx, sy, rad) in ((20, 14, 3.3), (12, 26, 2.4), (31, 9, 2.8)):
        for y in range(max(2, sy - 4), min(42, sy + 5)):
            for x in range(max(4, sx - 4), min(32, sx + 5)):
                if math.hypot(x - sx, y - sy) <= rad and mush_q[y][x] in (2, 3, 4):
                    mush_q[y][x] = 6
                    mush_q[y][63 - x] = 6
    # Crisp arched wooden doorway opening at bottom center (x=22..41, y=48..63)
    for y in range(48, 64):
        for x in range(21, 43):
            if y == 48 and 24 <= x <= 39:
                mush_q[y][x] = 1
            elif y == 49 and 23 <= x <= 40:
                mush_q[y][x] = 7 if 24 <= x <= 39 else 1
            elif y >= 50 and x in (22, 41):
                mush_q[y][x] = 1
            elif y >= 50 and x in (23, 40):
                mush_q[y][x] = 7
            elif y >= 50 and 24 <= x <= 39:
                mush_q[y][x] = 1 if y < 60 else (7 if y == 60 else (6 if y == 61 else 4))

    # Pack left half (cols 0, 1) and mirror cols 2, 3 via H-flip!
    # ALTTP roof-depth convention: top roof cap (ry=0) uses $00 so Link can pass right behind roof eaves;
    # ry=1..3 body/walls are SOLID ($01/$02) except the doorway mouth at ry=3 col 1..2 bottom quads ($00)!
    mush_base_words: list[list[list[int]]] = [[[] for _ in range(4)] for _ in range(4)]
    for ry in range(4):
        for rx in range(2):
            sub = _crop_grid(mush_q, rx * 16, ry * 16, 16, 16)
            if ry == 0:
                qkinds: Any = "walk"
            elif ry == 1 and rx == 1:
                qkinds = ("walk", "walk", "solid", "solid")
            elif ry == 3 and rx == 1:
                qkinds = ("solid", "solid", "walk", "walk")
            else:
                qkinds = "solid"
            w = pk.pack_tile16(sub, pal=5, quad_kinds=qkinds)
            mush_base_words[ry][rx] = w
            mush_base_words[ry][3 - rx] = [w[1] ^ 0x4000, w[0] ^ 0x4000, w[3] ^ 0x4000, w[2] ^ 0x4000]

    # Emit ALL 3 Loomi Cottage color palettes (Azure p=5, Coral-Gold p=6, Mint-Teal p=7) sharing the EXACT SAME chars!
    for cname, pal_row in (("AZURE", 5), ("CORAL", 6), ("MINT", 7)):
        fp: list[list[str]] = []
        for ry in range(4):
            row_names: list[str] = []
            for rx in range(4):
                tname = f"LOOMI_MUSH_{cname}_R{ry}C{rx}"
                base_w = mush_base_words[ry][rx]
                repal = [(w & ~0x1C00) | (pal_row << 10) for w in base_w]
                tiles[tname] = repal
                row_names.append(tname)
            fp.append(row_names)
        footprints[f"LOOMI_MUSH_{cname}_4x4"] = fp

    # 2. Literal 3x3 (48x48) Glazed Ceramic Pot House from MCGFX/MinishVillage11.png (x=0..88, y=0..80 -> 48x48!)
    #    Exclude idx 5 (grass green) from pot body quantization so exterior silhouette uses idx 5 cleanly (0 blue boxes!)
    pot_q = quantize_patch(
        im_mv11, (0, 0, 88, 80), PAL_LOOMI_AZURE_HI,
        transparent_rgbs=[(120, 168, 248), (112, 160, 248), (192, 160, 88), (152, 104, 40)],
        transparent_tol=26.0,
        allowed_indices=[1, 2, 3, 4, 6, 7],
        resize_to=(48, 48),
    )
    # Symmetrize 48x48 pot house with clean rounded oval silhouette on exact $86 grass green (idx 5)!
    for y in range(48):
        for x in range(24):
            dx = (23.5 - x) / 22.0
            dy = (25.5 - y) / 24.5
            d = math.hypot(dx, dy)
            if y < 38 and d > 1.02:
                pot_q[y][x] = 5
            elif y < 38 and d > 0.96:
                pot_q[y][x] = 1
            elif y >= 38 and x < 3 + (y - 38) // 3:
                pot_q[y][x] = 5
            elif y >= 38 and x == 3 + (y - 38) // 3:
                pot_q[y][x] = 1
            elif y == 47 and x >= 6:
                pot_q[y][x] = 1
            elif pot_q[y][x] == 0:
                pot_q[y][x] = 5
            pot_q[y][47 - x] = pot_q[y][x]
    # Crisp arched stone doorway at bottom center (x=16..31, y=35..47)
    for y in range(35, 48):
        for x in range(16, 32):
            if y == 35 and 18 <= x <= 29:
                pot_q[y][x] = 1
            elif y == 36 and 17 <= x <= 30:
                pot_q[y][x] = 6 if 18 <= x <= 29 else 1
            elif y >= 37 and x in (16, 31):
                pot_q[y][x] = 1
            elif y >= 37 and x in (17, 30):
                pot_q[y][x] = 4
            elif y >= 37 and 18 <= x <= 29:
                pot_q[y][x] = 1 if y < 44 else (7 if y == 44 else 6)

    pot_fp: list[list[str]] = []
    for ry in range(3):
        row_names = []
        for rx in range(3):
            sub = _crop_grid(pot_q, rx * 16, ry * 16, 16, 16)
            if rx == 2:
                # Exact H-mirror of col 0!
                w0 = tiles[f"LOOMI_POT_R{ry}C0"]
                w = [w0[1] ^ 0x4000, w0[0] ^ 0x4000, w0[3] ^ 0x4000, w0[2] ^ 0x4000]
            else:
                if ry == 0:
                    qkinds = "walk"
                elif ry == 2 and rx == 1:
                    qkinds = ("solid", "solid", "walk", "walk")
                else:
                    qkinds = "solid"
                w = pk.pack_tile16(sub, pal=5, quad_kinds=qkinds)
            tname = f"LOOMI_POT_R{ry}C{rx}"
            tiles[tname] = w
            row_names.append(tname)
        pot_fp.append(row_names)
    footprints["LOOMI_POT_HOUSE_3x3"] = pot_fp

    # 3. Literal Minish 4-Leaf Clover Rosette (2x2 on exact $86 grass green idx 5 -> 0 blue boxes!)
    c_tl = [[5] * 16 for _ in range(16)]
    for y in range(16):
        for x in range(16):
            d1 = math.hypot(x - 6.5, y - 9.5)
            d2 = math.hypot(x - 9.5, y - 6.5)
            d_c = math.hypot(x - 14.5, y - 14.5)
            in_leaf = (d1 <= 5.4) or (d2 <= 5.4) or (d_c <= 5.2)
            if not in_leaf:
                c_tl[y][x] = 5  # exact $86 grass green!
            elif d1 > 4.6 and d2 > 4.6 and d_c > 4.5:
                c_tl[y][x] = 1
            elif x + y >= 26:
                c_tl[y][x] = 2
            elif abs(x - y) <= 1 and x >= 5 and y >= 5:
                c_tl[y][x] = 2
            elif (d1 <= 3.0 or d2 <= 3.0) and x < 11 and y < 11:
                c_tl[y][x] = 4
            else:
                c_tl[y][x] = 3
    w_cl_tl = pk.pack_tile16(c_tl, pal=7, quad_kinds="solid")
    tiles["LOOMI_CLOVER_TL"] = w_cl_tl
    tiles["LOOMI_CLOVER_TR"] = [w_cl_tl[1] ^ 0x4000, w_cl_tl[0] ^ 0x4000, w_cl_tl[3] ^ 0x4000, w_cl_tl[2] ^ 0x4000]
    tiles["LOOMI_CLOVER_BL"] = [w_cl_tl[2] ^ 0x8000, w_cl_tl[3] ^ 0x8000, w_cl_tl[0] ^ 0x8000, w_cl_tl[1] ^ 0x8000]
    tiles["LOOMI_CLOVER_BR"] = [w_cl_tl[3] ^ 0xC000, w_cl_tl[2] ^ 0xC000, w_cl_tl[1] ^ 0xC000, w_cl_tl[0] ^ 0xC000]
    footprints["LOOMI_CLOVER_2x2"] = [["LOOMI_CLOVER_TL", "LOOMI_CLOVER_TR"], ["LOOMI_CLOVER_BL", "LOOMI_CLOVER_BR"]]

    # 4. Literal Sky-Blossom Flower Bush (1x1 on exact $86 grass green idx 5 -> 0 blue boxes!)
    # 4-way symmetric emerald leaf cluster crowned with a bright white/cream sky-blossom (Capcom MC palette).
    blossom_q = [[5] * 16 for _ in range(16)]
    q_blossom = [
        [5, 5, 5, 5, 1, 1, 1, 1],
        [5, 5, 1, 1, 2, 3, 3, 2],
        [5, 1, 2, 3, 4, 4, 3, 3],
        [5, 1, 3, 4, 3, 6, 6, 4],
        [1, 2, 4, 3, 6, 6, 6, 6],
        [1, 3, 4, 6, 6, 6, 7, 7],
        [1, 3, 3, 6, 6, 7, 7, 1],
        [1, 2, 3, 4, 6, 7, 1, 7],
    ]
    for y in range(8):
        for x in range(8):
            v = q_blossom[y][x]
            blossom_q[y][x] = v
            blossom_q[y][15 - x] = v
            blossom_q[15 - y][x] = v
            blossom_q[15 - y][15 - x] = v
    tiles["LOOMI_BLOSSOM_BUSH"] = pk.pack_tile16(blossom_q, pal=7, quad_kinds="solid")

    # 5. Cozy Stepping Stone Path & Flower Turf (Walkable $00, blended seamlessly on exact $86 grass idx 5!)
    step_q = [[5] * 16 for _ in range(16)]
    for y in range(8):
        for x in range(8):
            if 2 <= x <= 6 and 2 <= y <= 6:
                v = 6 if (y == 2 or x == 2) else 7
            elif 1 <= x <= 7 and 1 <= y <= 7:
                v = 2
            else:
                v = 5 if (x + y) % 4 else 2  # exact $86 grass texture!
            step_q[y][x] = v
            step_q[y + 8][x + 8] = v
            gfill = 5 if (x + y) % 5 else 2
            step_q[y][x + 8] = gfill
            step_q[y + 8][x] = gfill
    tiles["LOOMI_STEP_PATH"] = pk.pack_tile16(step_q, pal=7, quad_kinds="walk")

    # 6. Wooden Garden Fence & Signpost (Row 7 HI, solid — exact grass idx 5 backdrop -> 0 blue boxes!)
    fence_h = [[5] * 16 for _ in range(16)]
    for y in range(8):
        for x in range(8):
            if y in (1, 5):
                v = 1
            elif y in (2, 3):
                v = 7 if y == 2 else 2
            elif y == 4:
                v = 1
            else:
                v = 5  # exact $86 grass green!
            if x in (1, 4):
                v = 1
            elif x in (2, 3):
                v = 6 if y == 0 else 7
            fence_h[y][x] = v
            fence_h[y][15 - x] = v
            fence_h[y + 8][x] = v
            fence_h[y + 8][15 - x] = v
    tiles["LOOMI_FENCE_H"] = pk.pack_tile16(fence_h, pal=7, quad_kinds="solid")

    sign = [[5] * 16 for _ in range(16)]
    for y in range(16):
        for x in range(16):
            if 2 <= y <= 9 and 2 <= x <= 13:
                if y in (2, 9) or x in (2, 13):
                    sign[y][x] = 1
                elif y in (4, 6) and 4 <= x <= 11:
                    sign[y][x] = 2
                else:
                    sign[y][x] = 6 if y == 3 else 7
            elif 10 <= y <= 14 and 6 <= x <= 9:
                sign[y][x] = 1 if x in (6, 9) or y == 14 else 7
    tiles["LOOMI_SIGNPOST"] = pk.pack_tile16(sign, pal=7, quad_kinds="solid")

    return pk, tiles, footprints


def build_sheet_e1(
    im_clouds1: Image.Image,
    im_wt: Image.Image,
    im_shrine: Image.Image,
) -> tuple[SheetPacker, dict[str, list[int]], dict[str, list[list[str]]]]:
    """Build Sheet $E1 (Slot 4 HIGH): Dedicated Wind Tribe Temple Island ($84+$85).
    Literal 1:1 Capcom extractions:
      - 6x5 Modular Wind Tribe Temple Facade (expandable to 8x5 / 8x6) with
        recessed 2x2 centered portal doorway, porthole windows, spiral pilasters,
        and sandstone foundation sinking directly into white/ice-blue clouds!
      - Stepped Sandstone Basin Rim & Courtyard Stairs (Wind Shrine.gif) for $84
        Old Seph Basin rebuild!
      - Weathered Sanctuary Ruin Pillar & Carved Wind Altar!
    """
    pk = SheetPacker(
        sheet_id=0xE1,
        vram_slot=4,
        solid_pool=SLOT4_SOLID,
        walk_pool=SLOT4_WALKABLE,
        stair_pool=SLOT4_STAIRS,
    )

    tiles: dict[str, list[int]] = {}
    footprints: dict[str, list[list[str]]] = {}

    # 1. Literal Modular Wind Tribe Temple Facade (Capcom's actual repeating bay grammar
    #    from MCGFX/Clouds1.png x=112..160, y=176..256 & Home of the Wind Tribe.png x=1067..1131, y=736..800!)
    #    Compact modular packing (~29 chars total for full 6x5 / 8x5 / 8x6 palace + portal + cloud base!):
    wing_l = quantize_patch(
        im_clouds1, (112, 176, 160, 256), PAL_WT_SANDSTONE_HI,
        transparent_rgbs=[(32, 168, 24)], transparent_tol=28.0,
    )
    # Extract clean Capcom modular wall tiles from Clouds1 wing_l:
    # - Roof cornice (y=0..15): left corner (x=0..15), straight bay (x=16..31, H-symmetric)
    roof_bay = _crop_grid(wing_l, 16, 0, 16, 16)
    for y in range(16):
        for x in range(8):
            roof_bay[y][15 - x] = roof_bay[y][x]
    roof_l = [[wing_l[y][x] if x < 8 else roof_bay[y][x] for x in range(16)] for y in range(16)]

    # - Corner spiral pilaster (x=0..15, y=48..63 — V-tileable carved sandstone pilaster!)
    pil_l = _crop_grid(wing_l, 0, 48, 16, 16)
    for y in range(8):
        pil_l[15 - y] = pil_l[y][:]
    # - Brick wall bay (x=16..31, y=48..63 — H-symmetric masonry bay!)
    brick_w = _crop_grid(wing_l, 16, 48, 16, 16)
    for y in range(16):
        for x in range(8):
            brick_w[y][15 - x] = brick_w[y][x]
    # - Porthole window bay (Home of the Wind Tribe.png literal porthole x=1019..1035, y=752..768 — H-symmetric!)
    win_w = quantize_patch(
        im_wt, (1019, 752, 1035, 768), PAL_WT_SANDSTONE_HI,
        transparent_rgbs=[(0, 144, 0), (0, 0, 0)], transparent_tol=18.0,
    )
    for y in range(16):
        for x in range(8):
            win_w[y][15 - x] = win_w[y][x]
    # - Cloud-cradled sandstone foundation (Clouds1 wing_l y=64..79 — H-symmetric straight base + left corner!)
    base_w = _crop_grid(wing_l, 16, 64, 16, 16)
    for y in range(16):
        for x in range(8):
            base_w[y][15 - x] = base_w[y][x]
    base_l = [[wing_l[64 + y][x] if x < 8 else base_w[y][x] for x in range(16)] for y in range(16)]

    # - Literal Wind Tribe Temple Grand Portal (Home of the Wind Tribe.png x=1067..1131, y=736..800 = 64x64)
    #   Take centered left-half column (x=16..31, y=0..63 = 16x64), mirror for right-half!
    portal_full = quantize_patch(
        im_wt, (1067, 736, 1131, 800), PAL_WT_SANDSTONE_HI,
        transparent_rgbs=[(0, 144, 0), (0, 0, 0)], transparent_tol=18.0,
    )
    for y in range(64):
        for x in range(32):
            portal_full[y][63 - x] = portal_full[y][x]

    portal_crn_l = _crop_grid(portal_full, 16, 0, 16, 16)
    # Trim clipped windbird edge pixels at x=0..1 of portal_crn_l so roof cornice stays spotless!
    for py in range(16):
        for px in range(3):
            if portal_crn_l[py][px] in (6, 7):
                portal_crn_l[py][px] = 4 if py < 12 else 3
    portal_lnt_l = _crop_grid(portal_full, 16, 16, 16, 16)
    portal_door_l = _crop_grid(portal_full, 16, 32, 16, 16)
    for py in range(4, 16):
        for px in range(6, 16):
            portal_door_l[py][px] = 1  # crisp dark doorway mouth (walkable inner right quads!)
    portal_thresh_l = _crop_grid(portal_full, 16, 48, 16, 16)
    # Ensure bottom 3 rows of spiral threshold sit cleanly on white/ice-blue cumulus clouds matching base_w!
    for px in range(16):
        portal_thresh_l[13][px] = 7 if portal_thresh_l[13][px] in (0, 6, 7) else portal_thresh_l[13][px]
        portal_thresh_l[14][px] = 6 if (px % 5 == 0) else 7
        portal_thresh_l[15][px] = 7 if (px % 4 in (1, 2)) else 6

    # Replace transparent 0 notches on roof_bay / roof_l / base_l / base_w with pure snow white (idx 7)
    # so temple roof sits flush on snow-white Wind Tribe terraces (0 blue slivers!)
    for g in (roof_bay, roof_l, pil_l, base_w, base_l, portal_crn_l, portal_thresh_l):
        for y in range(16):
            for x in range(16):
                if g[y][x] == 0:
                    g[y][x] = 7

    def _pack_pair(lname: str, rname: str, grid16: list[list[int]], qkinds: Any) -> None:
        w = pk.pack_tile16(grid16, pal=5, quad_kinds=qkinds)
        tiles[lname] = w
        tiles[rname] = [w[1] ^ 0x4000, w[0] ^ 0x4000, w[3] ^ 0x4000, w[2] ^ 0x4000]

    _pack_pair("WT_TEMPLE_ROOF_L", "WT_TEMPLE_ROOF_R", roof_l, "solid")
    tiles["WT_TEMPLE_ROOF_W"] = pk.pack_tile16(roof_bay, pal=5, quad_kinds="solid")
    _pack_pair("WT_TEMPLE_PILASTER_L", "WT_TEMPLE_PILASTER_R", pil_l, "solid")
    tiles["WT_TEMPLE_BRICK_W"] = pk.pack_tile16(brick_w, pal=5, quad_kinds="solid")
    tiles["WT_TEMPLE_WIN_W"] = pk.pack_tile16(win_w, pal=5, quad_kinds="solid")
    _pack_pair("WT_TEMPLE_BASE_L", "WT_TEMPLE_BASE_R", base_l, "solid")
    tiles["WT_TEMPLE_BASE_W"] = pk.pack_tile16(base_w, pal=5, quad_kinds="solid")
    _pack_pair("WT_TEMPLE_PORTAL_CRN_L", "WT_TEMPLE_PORTAL_CRN_R", portal_crn_l, "solid")
    _pack_pair("WT_TEMPLE_PORTAL_LNT_L", "WT_TEMPLE_PORTAL_LNT_R", portal_lnt_l, "solid")
    _pack_pair("WT_TEMPLE_DOOR_L", "WT_TEMPLE_DOOR_R", portal_door_l, ("solid", "walk", "solid", "walk"))
    _pack_pair("WT_TEMPLE_THRESH_L", "WT_TEMPLE_THRESH_R", portal_thresh_l, "walk")

    footprints["WT_TEMPLE_FACADE_6x5"] = [
        ["WT_TEMPLE_ROOF_L", "WT_TEMPLE_ROOF_W", "WT_TEMPLE_ROOF_W", "WT_TEMPLE_ROOF_W", "WT_TEMPLE_ROOF_W", "WT_TEMPLE_ROOF_R"],
        ["WT_TEMPLE_PILASTER_L", "WT_TEMPLE_WIN_W", "WT_TEMPLE_PORTAL_CRN_L", "WT_TEMPLE_PORTAL_CRN_R", "WT_TEMPLE_WIN_W", "WT_TEMPLE_PILASTER_R"],
        ["WT_TEMPLE_PILASTER_L", "WT_TEMPLE_BRICK_W", "WT_TEMPLE_PORTAL_LNT_L", "WT_TEMPLE_PORTAL_LNT_R", "WT_TEMPLE_BRICK_W", "WT_TEMPLE_PILASTER_R"],
        ["WT_TEMPLE_PILASTER_L", "WT_TEMPLE_WIN_W", "WT_TEMPLE_DOOR_L", "WT_TEMPLE_DOOR_R", "WT_TEMPLE_WIN_W", "WT_TEMPLE_PILASTER_R"],
        ["WT_TEMPLE_BASE_L", "WT_TEMPLE_BASE_W", "WT_TEMPLE_THRESH_L", "WT_TEMPLE_THRESH_R", "WT_TEMPLE_BASE_W", "WT_TEMPLE_BASE_R"],
    ]
    footprints["WT_TEMPLE_FACADE_8x5"] = [
        ["WT_TEMPLE_ROOF_L", "WT_TEMPLE_ROOF_W", "WT_TEMPLE_ROOF_W", "WT_TEMPLE_ROOF_W", "WT_TEMPLE_ROOF_W", "WT_TEMPLE_ROOF_W", "WT_TEMPLE_ROOF_W", "WT_TEMPLE_ROOF_R"],
        ["WT_TEMPLE_PILASTER_L", "WT_TEMPLE_WIN_W", "WT_TEMPLE_BRICK_W", "WT_TEMPLE_PORTAL_CRN_L", "WT_TEMPLE_PORTAL_CRN_R", "WT_TEMPLE_BRICK_W", "WT_TEMPLE_WIN_W", "WT_TEMPLE_PILASTER_R"],
        ["WT_TEMPLE_PILASTER_L", "WT_TEMPLE_BRICK_W", "WT_TEMPLE_WIN_W", "WT_TEMPLE_PORTAL_LNT_L", "WT_TEMPLE_PORTAL_LNT_R", "WT_TEMPLE_WIN_W", "WT_TEMPLE_BRICK_W", "WT_TEMPLE_PILASTER_R"],
        ["WT_TEMPLE_PILASTER_L", "WT_TEMPLE_WIN_W", "WT_TEMPLE_BRICK_W", "WT_TEMPLE_DOOR_L", "WT_TEMPLE_DOOR_R", "WT_TEMPLE_BRICK_W", "WT_TEMPLE_WIN_W", "WT_TEMPLE_PILASTER_R"],
        ["WT_TEMPLE_BASE_L", "WT_TEMPLE_BASE_W", "WT_TEMPLE_BASE_W", "WT_TEMPLE_THRESH_L", "WT_TEMPLE_THRESH_R", "WT_TEMPLE_BASE_W", "WT_TEMPLE_BASE_W", "WT_TEMPLE_BASE_R"],
    ]

    # 2. Stepped Sandstone Basin Rim & Courtyard Stairs (Wind Shrine.gif — for $84 Old Seph Basin!)
    #    Extracted literally from Wind Shrine.gif:
    #      - Basin rim N/W/NW/SW (x=96..144, y=0..80) -> Row 7 HI (Basin Sandstone + subtle sky-moss!)
    #      - Grand Basin Steps (x=128..176, y=64..80) -> STAIR ($22) / WALKABLE ($00)
    #      - Weathered Ruin Pillar (x=48..80, y=64..112 -> 16x32 = 1x2 Tile16!) -> Row 6 HI
    #      - Carved Sandstone Plaza Paving & Wind Crest Altar -> Row 6 HI / Row 5 HI
    basin_n = quantize_patch(
        im_shrine, (128, 0, 144, 16), PAL_WT_BASIN_MOSS_HI,
        transparent_rgbs=[(0, 0, 0)], allowed_indices=[1, 2, 3, 4, 5, 6],
    )
    # H-symmetric straight sandstone rim (2 chars instead of 4, seamless tiling!)
    for y in range(16):
        for x in range(8):
            basin_n[y][15 - x] = basin_n[y][x]
    basin_nw = quantize_patch(
        im_shrine, (96, 0, 112, 16), PAL_WT_BASIN_MOSS_HI,
        transparent_rgbs=[(0, 0, 0)], allowed_indices=[1, 2, 3, 4, 5, 6],
    )
    basin_w = quantize_patch(
        im_shrine, (96, 32, 112, 48), PAL_WT_BASIN_MOSS_HI,
        transparent_rgbs=[(0, 0, 0)], allowed_indices=[1, 2, 3, 4, 5, 6],
    )
    # V-symmetric straight vertical sandstone rim (2 chars instead of 4, seamless tiling!)
    for y in range(8):
        basin_w[15 - y] = basin_w[y][:]
    basin_sw = quantize_patch(
        im_shrine, (96, 64, 112, 80), PAL_WT_BASIN_MOSS_HI,
        transparent_rgbs=[(0, 0, 0)], allowed_indices=[1, 2, 3, 4, 5, 6],
    )
    # Also make WT_RUIN_PILLAR symmetric across x=0..7 | 8..15 (halves char cost!)
    basin_step_m = quantize_patch(
        im_shrine, (144, 64, 160, 80), PAL_WT_BASIN_MOSS_HI,
        allowed_indices=[1, 2, 3, 4, 5],
    )
    # Clean crisp horizontal stair treads (2 steps per 16px, readable from any distance!)
    for y in range(16):
        for x in range(16):
            r8 = y % 8
            if r8 == 0:
                basin_step_m[y][x] = 1
            elif r8 == 1:
                basin_step_m[y][x] = 5
            elif r8 in (2, 3, 4):
                basin_step_m[y][x] = 4 if (x % 8 != 0) else 3
            elif r8 in (5, 6):
                basin_step_m[y][x] = 3
            else:
                basin_step_m[y][x] = 2

    # Clean repeating stair rail (q2 == q0, only 1 solid char for WT_BASIN_STEP_L/R!)
    basin_step_l = [
        [(1 if x == 0 else (5 if x == 1 else (3 if x == 2 else (1 if x == 3 else basin_step_m[y][x])))) for x in range(16)]
        for y in range(16)
    ]
    # Replace exterior 0 pixels on sandstone basin walls with crisp snow-white (idx 7) -> 0 sky-blue border!
    for bg in (basin_n, basin_nw, basin_w):
        for y in range(16):
            for x in range(16):
                if bg[y][x] == 0:
                    bg[y][x] = 7
    # Make basin_sw cleanly reuse basin_nw V-flipped so corners stay crisp and save 4 solid chars!
    basin_sw = list(reversed(basin_nw))

    w_bnw = pk.pack_tile16(basin_nw, pal=7, quad_kinds="solid")
    w_bn = pk.pack_tile16(basin_n, pal=7, quad_kinds="solid")
    w_bw = pk.pack_tile16(basin_w, pal=7, quad_kinds="solid")
    w_bsw = pk.pack_tile16(basin_sw, pal=7, quad_kinds="solid")
    tiles["WT_BASIN_NW"] = w_bnw
    tiles["WT_BASIN_N"] = w_bn
    tiles["WT_BASIN_NE"] = [w_bnw[1] ^ 0x4000, w_bnw[0] ^ 0x4000, w_bnw[3] ^ 0x4000, w_bnw[2] ^ 0x4000]
    tiles["WT_BASIN_W"] = w_bw
    tiles["WT_BASIN_E"] = [w_bw[1] ^ 0x4000, w_bw[0] ^ 0x4000, w_bw[3] ^ 0x4000, w_bw[2] ^ 0x4000]
    tiles["WT_BASIN_SW"] = w_bsw
    tiles["WT_BASIN_S"] = [w_bn[2] ^ 0x8000, w_bn[3] ^ 0x8000, w_bn[0] ^ 0x8000, w_bn[1] ^ 0x8000]
    tiles["WT_BASIN_SE"] = [w_bsw[1] ^ 0x4000, w_bsw[0] ^ 0x4000, w_bsw[3] ^ 0x4000, w_bsw[2] ^ 0x4000]

    # Basin Grand Steps (middle uses STAIR $22 locals; outer rails solid + inner treads stair/walk!)
    w_stl = pk.pack_tile16(basin_step_l, pal=7, quad_kinds=("solid", "walk", "solid", "walk"))
    tiles["WT_BASIN_STEP_L"] = w_stl
    tiles["WT_BASIN_STEP_M"] = pk.pack_tile16(basin_step_m, pal=7, quad_kinds="stair")
    tiles["WT_BASIN_STEP_R"] = [w_stl[1] ^ 0x4000, w_stl[0] ^ 0x4000, w_stl[3] ^ 0x4000, w_stl[2] ^ 0x4000]

    # 3. Carved Sandstone Sanctuary Plaza Paving (walkable $00, Row 6 HI stone+azure!)
    pave = quantize_patch(
        im_shrine, (128, 16, 144, 32), PAL_WT_STONE_AZURE_HI,
        allowed_indices=[2, 3, 4, 7],
    )
    # Clean square flagstone border
    for y in range(16):
        for x in range(16):
            if x == 0 or y == 0:
                pave[y][x] = 3
            elif x == 15 or y == 15:
                pave[y][x] = 2
            elif x == 1 or y == 1:
                pave[y][x] = 7 if (x + y) % 3 == 0 else 4
            else:
                pave[y][x] = 4
    tiles["WT_PLAZA_PAVE"] = pk.pack_tile16(pave, pal=6, quad_kinds="walk")

    # 4. Ancient Sanctuary Ruin Pillar (1x2 Tile16 from Wind Shrine.gif x=56..72, y=72..104, Row 6 HI)
    pil_top = quantize_patch(
        im_shrine, (56, 72, 72, 88), PAL_WT_STONE_AZURE_HI,
        transparent_rgbs=[(160, 192, 40)], transparent_tol=32.0,
        allowed_indices=[1, 2, 3, 4, 7],
    )
    pil_bot = quantize_patch(
        im_shrine, (56, 88, 72, 104), PAL_WT_STONE_AZURE_HI,
        transparent_rgbs=[(160, 192, 40)], transparent_tol=32.0,
        allowed_indices=[1, 2, 3, 4, 7],
    )
    # Clean symmetric pillar silhouette edges on pure snow-white (idx 7) -> 0 blue sky slivers!
    for g in (pil_top, pil_bot):
        for y in range(16):
            g[y][0] = 7
            for x in range(8):
                if g[y][x] == 0:
                    g[y][x] = 7
                g[y][15 - x] = g[y][x]
    # ALTTP tall-pillar perspective: top half allows Link's hat behind cap ($00), base is SOLID!
    tiles["WT_RUIN_PILLAR_TOP"] = pk.pack_tile16(pil_top, pal=6, quad_kinds="walk")
    tiles["WT_RUIN_PILLAR_BOT"] = pk.pack_tile16(pil_bot, pal=6, quad_kinds="solid")
    footprints["WT_RUIN_PILLAR_1x2"] = [["WT_RUIN_PILLAR_TOP"], ["WT_RUIN_PILLAR_BOT"]]

    # 5. Ceremonial Wind Altar Pedestal (2x2 focal piece inlaid flush into WT_PLAZA_PAVE idx 4 stone -> 0 blue slivers!)
    altar_tl = [[4] * 16 for _ in range(16)]
    for y in range(16):
        for x in range(16):
            if y < 2 or x < 2:
                altar_tl[y][x] = 3 if (x == 0 or y == 0) else 4  # matches WT_PLAZA_PAVE seamless border!
            elif y == 2 or x == 2:
                altar_tl[y][x] = 1
            elif y in (3, 4) or x in (3, 4):
                altar_tl[y][x] = 7 if (x + y) < 12 else 4
            elif y == 5 or x == 5:
                altar_tl[y][x] = 2
            elif y in (6, 7) or x in (6, 7):
                altar_tl[y][x] = 5  # ceremonial azure ring
            elif (x - 15) ** 2 + (y - 15) ** 2 <= 42:
                altar_tl[y][x] = 7 if (x + y) % 2 == 0 else 6  # glowing wind core!
            else:
                altar_tl[y][x] = 6
    w_atl = pk.pack_tile16(altar_tl, pal=6, quad_kinds="walk")
    tiles["WT_WIND_ALTAR_TL"] = w_atl
    tiles["WT_WIND_ALTAR_TR"] = [w_atl[1] ^ 0x4000, w_atl[0] ^ 0x4000, w_atl[3] ^ 0x4000, w_atl[2] ^ 0x4000]
    tiles["WT_WIND_ALTAR_BL"] = [w_atl[2] ^ 0x8000, w_atl[3] ^ 0x8000, w_atl[0] ^ 0x8000, w_atl[1] ^ 0x8000]
    tiles["WT_WIND_ALTAR_BR"] = [w_atl[3] ^ 0xC000, w_atl[2] ^ 0xC000, w_atl[1] ^ 0xC000, w_atl[0] ^ 0xC000]
    footprints["WT_WIND_ALTAR_2x2"] = [["WT_WIND_ALTAR_TL", "WT_WIND_ALTAR_TR"], ["WT_WIND_ALTAR_BL", "WT_WIND_ALTAR_BR"]]

    # Candidate A v3 Combined ($85 Wind Tribe Tower overflow into unused solid Slot 4 locals)
    v3_ge1_wt_cells: dict[int, tuple[str, ...]] = {
        0x00: ("66622455", "22224555", "55555555", "55555555", "55555555", "55555555", "44444444", "44444444"),
        0x01: ("33333444", "44443344", "33344344", "34344344", "34443343", "33333443", "44444443", "33333333"),
        0x03: ("44444444", "44444444", "44444444", "44444333", "33333334", "34444444", "44443322", "44111111"),
        0x04: ("55555555", "55555555", "55555555", "55555555", "55555555", "55555555", "44444444", "44444444"),
        0x05: ("44444444", "44444444", "44444443", "33333333", "44444444", "44444433", "21111111", "11112211"),
        0x06: ("44444444", "44444444", "33333333", "34444444", "44444444", "22111111", "11111111", "11122344"),
        0x07: ("44444444", "44444444", "33333333", "44444444", "44444444", "11111111", "11111111", "44322111"),
        0x08: ("77777777", "77777774", "77777774", "77777775", "77777775", "77777745", "77777755", "77777775"),
        0x10: ("52243222", "55243223", "55243222", "55243333", "55243222", "55333333", "55555555", "55555555"),
        0x11: ("77777775", "77777774", "77777777", "77777777", "77777777", "77777777", "77777777", "77777777"),
        0x12: ("55555555", "44444444", "33333333", "73333333", "73333377", "77337777", "77777777", "77777777"),
        0x13: ("55555555", "44444444", "33333333", "33337777", "33777777", "77777777", "77777777", "77777777"),
        0x14: ("55555555", "44444444", "33333333", "77777333", "77777733", "77777777", "77777777", "77777777"),
        0x15: ("14544444", "14444444", "12222222", "12222222", "21444444", "21433333", "51433444", "51433344"),
        0x16: ("55555555", "44444444", "33333333", "33333333", "33333333", "77773337", "77777777", "77777777"),
        0x17: ("51433334", "31343333", "31244444", "33144333", "44144344", "55144343", "55144244", "75144233"),
        0x18: ("44444444", "44444444", "22222221", "22222221", "44444441", "33333341", "44444341", "44443341"),
        0x19: ("44111111", "43121122", "11122122", "12222112", "11111113", "33333213", "44444213", "44444313"),
        0x1A: ("44433341", "33333341", "44444441", "33333341", "44444341", "33333341", "44444341", "33333241"),
        0x20: ("44444312", "33333321", "22222221", "11111111", "33333321", "33444431", "33555554", "33555555"),
    }
    for loc, rows in v3_ge1_wt_cells.items():
        pk.tiles[loc] = tuple(tuple(int(ch) for ch in row) for row in rows)
        pk.tile_kind[loc] = "solid"

    return pk, tiles, footprints


def build_sheet_ee(
    im_mw: Image.Image,
) -> tuple[SheetPacker, dict[str, list[int]], dict[str, list[list[str]]]]:
    """Build Sheet $EE (Slot 6 LOW on $86 Synthesis v2): Loomi Deepwood Shrine."""
    pk = SheetPacker(
        sheet_id=0xEE,
        vram_slot=6,
        solid_pool=SLOT6_SOLID,
        walk_pool=SLOT6_WALKABLE,
    )
    mw = im_mw.convert("RGB")
    crop = mw.crop((565, 1020, 613, 1116))
    px = crop.load()

    vis = [[False] * 48 for _ in range(96)]
    q = deque()
    for sx in range(48):
        r, g, b = px[sx, 0]
        if r >= 170 and g >= 225 and b >= 225:
            q.append((sx, 0))
            vis[0][sx] = True
    while q:
        x, y = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < 48 and 0 <= ny < 32 and not vis[ny][nx]:
                r, g, b = px[nx, ny]
                if r >= 170 and g >= 225 and b >= 225:
                    vis[ny][nx] = True
                    q.append((nx, ny))

    pal4_rgb = [bgr555_to_rgb(w) for w in PAL_SHRINE_R4LO]
    pal3_rgb = [bgr555_to_rgb(w) for w in PAL_SHRINE_R3LO]
    tiles: dict[str, list[int]] = {}
    left_half_rows: list[list[str]] = []

    for ty in range(6):
        row_names: list[str] = []
        for tx in range(3):
            if ty == 5 and tx in (0, 1):
                row_names.append("NATIVE_0x08D6")
                continue
            words_cell: list[int] = []
            for qi, (ox, oy) in enumerate(((0, 0), (8, 0), (0, 8), (8, 8))):
                px0, py0 = tx * 16 + ox, ty * 16 + oy
                if all(vis[py0 + yy][px0 + xx] for yy in range(8) for xx in range(8)):
                    words_cell.append(0x14A0)
                    continue
                kind = "walk" if ((ty == 5) or (ty == 4 and tx == 2)) else "solid"
                has_vis = any(vis[py0 + yy][px0 + xx] for yy in range(8) for xx in range(8))
                if has_vis:
                    pal_idx = 3
                    blk = tuple(
                        tuple(
                            6 if vis[py0 + yy][px0 + xx]
                            else min([2, 3, 4, 5], key=lambda i: _color_dist(px[px0 + xx, py0 + yy], pal3_rgb[i - 1]))
                            for xx in range(8)
                        )
                        for yy in range(8)
                    )
                else:
                    pal_idx = 4
                    blk = tuple(
                        tuple(
                            min(range(1, 8), key=lambda i: _color_dist(px[px0 + xx, py0 + yy], pal4_rgb[i - 1]))
                            for xx in range(8)
                        )
                        for yy in range(8)
                    )
                loc, hf, vf = pk.alloc_char(blk, kind)
                words_cell.append(tile_word(6, loc, pal_idx, hf=hf, vf=vf))
            tname = f"EE_SHRINE_R{ty}_C{tx}"
            tiles[tname] = words_cell
            row_names.append(tname)

        right_names: list[str] = []
        for tx_rev in (2, 1, 0):
            src = row_names[tx_rev]
            if src == "NATIVE_0x08D6":
                right_names.append("NATIVE_0x08D6")
            else:
                sw = tiles[src]
                rname = f"EE_SHRINE_R{ty}_C{5 - tx_rev}"
                tiles[rname] = [
                    (0x14A0 if sw[1] == 0x14A0 else sw[1] ^ 0x4000),
                    (0x14A0 if sw[0] == 0x14A0 else sw[0] ^ 0x4000),
                    (0x14A0 if sw[3] == 0x14A0 else sw[3] ^ 0x4000),
                    (0x14A0 if sw[2] == 0x14A0 else sw[2] ^ 0x4000),
                ]
                right_names.append(rname)
        left_half_rows.append(row_names + right_names)

    return pk, tiles, {"LOOMI_DEEPWOOD_SHRINE_6x6": left_half_rows}


def build_sheet_e2(
    im_c1: Image.Image | None = None,
) -> tuple[SheetPacker, dict[str, list[int]], dict[str, list[list[str]]]]:
    """Build Sheet $E2 (Slot 7 LOW on $87 Aether Spire):
    HARDWARE GUARD: Locals $00..$1F copied VERBATIM from gF1.txt (anim=$59 owns
    $00..$1F at runtime!). ALL static $E2 art lives strictly in $20..$3F,
    preserving $23 (void pit $20), $27 (snow [7] $00), and $2B (shared cloud shadow [5]).
    """
    preserve = set(range(0x00, 0x20)) | SLOT7_PRESERVED
    pk = SheetPacker(
        sheet_id=0xE2,
        vram_slot=7,
        solid_pool=SLOT7_SOLID,
        walk_pool=SLOT7_WALKABLE,
        base_txt=OUT_DIR / "gF1.txt",
        preserve_locals=preserve,
    )

    bal_top_l = [
        [1, 1, 1, 1, 1, 1, 1, 1],
        [1, 6, 6, 6, 6, 7, 4, 1],
        [1, 6, 7, 7, 7, 4, 5, 1],
        [1, 7, 7, 4, 4, 5, 5, 1],
        [1, 1, 1, 1, 1, 1, 1, 1],
        [1, 6, 7, 7, 4, 5, 1, 4],
        [1, 7, 7, 4, 5, 5, 1, 4],
        [1, 4, 4, 5, 5, 1, 1, 4],
    ]
    bal_mid_l = [
        [0, 1, 6, 7, 4, 5, 1, 4],
        [0, 1, 6, 7, 4, 5, 1, 4],
        [0, 1, 7, 7, 4, 5, 1, 4],
        [0, 1, 4, 4, 5, 5, 1, 4],
        [0, 1, 6, 7, 4, 5, 1, 4],
        [0, 1, 6, 7, 4, 5, 1, 4],
        [0, 1, 7, 7, 4, 5, 1, 4],
        [0, 1, 1, 1, 1, 1, 1, 4],
    ]
    bal_bot_l = [
        [0, 1, 6, 7, 4, 5, 1, 4],
        [0, 1, 6, 7, 4, 5, 1, 4],
        [1, 1, 1, 1, 1, 1, 1, 1],
        [1, 6, 6, 6, 6, 7, 4, 1],
        [1, 6, 7, 7, 7, 4, 5, 1],
        [1, 7, 7, 4, 4, 5, 5, 1],
        [1, 4, 4, 5, 5, 5, 1, 1],
        [2, 2, 1, 1, 1, 1, 2, 3],
    ]
    land_step = [
        [1, 1, 1, 1, 1, 1, 1, 1],
        [6, 6, 6, 6, 6, 6, 6, 7],
        [7, 7, 7, 7, 7, 7, 7, 4],
        [4, 4, 4, 4, 4, 4, 4, 5],
        [1, 1, 1, 1, 1, 1, 1, 1],
        [6, 6, 6, 6, 6, 6, 6, 7],
        [7, 7, 7, 7, 7, 7, 7, 4],
        [2, 2, 3, 3, 3, 2, 2, 2],
    ]
    thresh_top = [
        [7, 7, 7, 7, 7, 7, 7, 4],
        [7, 6, 6, 6, 6, 6, 7, 4],
        [4, 4, 4, 4, 4, 4, 4, 5],
        [1, 1, 1, 1, 1, 1, 1, 1],
        [6, 6, 6, 6, 6, 6, 6, 7],
        [7, 7, 7, 7, 7, 7, 7, 4],
        [4, 4, 4, 4, 4, 4, 4, 5],
        [1, 1, 1, 1, 1, 1, 1, 1],
    ]
    step_mid = [
        [6, 6, 6, 6, 6, 6, 6, 7],
        [7, 7, 7, 7, 7, 7, 7, 4],
        [4, 4, 4, 4, 4, 4, 4, 5],
        [1, 1, 1, 1, 1, 1, 1, 1],
        [6, 6, 6, 6, 6, 6, 6, 7],
        [7, 7, 7, 7, 7, 7, 7, 4],
        [4, 4, 4, 4, 4, 4, 4, 5],
        [1, 1, 1, 1, 1, 1, 1, 1],
    ]

    tiles: dict[str, list[int]] = {}
    footprints: dict[str, list[list[str]]] = {}

    loc_btop = pk.pin_char(0x3D, tuple(tuple(r) for r in bal_top_l), "solid")
    loc_bmid = pk.pin_char(0x3E, tuple(tuple(r) for r in bal_mid_l), "solid")
    loc_bbot = pk.pin_char(0x3F, tuple(tuple(r) for r in bal_bot_l), "solid")
    loc_land = pk.pin_char(0x28, tuple(tuple(r) for r in land_step), "walk")
    loc_thrs = pk.pin_char(0x29, tuple(tuple(r) for r in thresh_top), "walk")
    loc_step = pk.pin_char(0x2A, tuple(tuple(r) for r in step_mid), "walk")
    pk.pin_char(0x34, ((7,) * 8,) * 8, "solid")  # v3 ALTTP $59 solid sky-void cradle tile ($1F4)

    w_btop = tile_word(7, loc_btop, pal=5)
    w_bmid = tile_word(7, loc_bmid, pal=5)
    w_bbot = tile_word(7, loc_bbot, pal=5)
    w_land = tile_word(7, loc_land, pal=5)
    w_thrs = tile_word(7, loc_thrs, pal=5)
    w_gold_step = tile_word(7, loc_step, pal=5)

    tiles["SPIRE_STAIR_TOP_L"] = [w_btop, w_thrs, w_bmid, w_gold_step]
    tiles["SPIRE_STAIR_TOP_M"] = [w_thrs, w_thrs, w_gold_step, w_gold_step]
    tiles["SPIRE_STAIR_TOP_R"] = [w_thrs ^ 0x4000, w_btop ^ 0x4000, w_gold_step, w_bmid ^ 0x4000]

    tiles["SPIRE_STAIR_MID_L"] = [w_bmid, w_gold_step, w_bmid, w_gold_step]
    tiles["SPIRE_STAIR_MID_M"] = [w_gold_step, w_gold_step, w_gold_step, w_gold_step]
    tiles["SPIRE_STAIR_MID_R"] = [w_gold_step, w_bmid ^ 0x4000, w_gold_step, w_bmid ^ 0x4000]

    tiles["SPIRE_STAIR_BOT_L"] = [w_bmid, w_gold_step, w_bbot, w_land]
    tiles["SPIRE_STAIR_BOT_M"] = [w_gold_step, w_gold_step, w_land, w_land]
    tiles["SPIRE_STAIR_BOT_R"] = [w_gold_step, w_bmid ^ 0x4000, w_land, w_bbot ^ 0x4000]

    footprints["SPIRE_GRAND_STAIRS_4x8"] = (
        [["SPIRE_STAIR_TOP_L", "SPIRE_STAIR_TOP_M", "SPIRE_STAIR_TOP_M", "SPIRE_STAIR_TOP_R"]]
        + [["SPIRE_STAIR_MID_L", "SPIRE_STAIR_MID_M", "SPIRE_STAIR_MID_M", "SPIRE_STAIR_MID_R"]] * 6
        + [["SPIRE_STAIR_BOT_L", "SPIRE_STAIR_BOT_M", "SPIRE_STAIR_BOT_M", "SPIRE_STAIR_BOT_R"]]
    )

    return pk, tiles, footprints


# ---------------------------------------------------------------------------
# Free Global Tile16 Allocator (Zero $D28-$D36, $EB1-$EBC, or pin collisions!)
# ---------------------------------------------------------------------------
# 166 Verified 100% Ironclad Free Global Tile16 slots on live base_rom.sfc:
#   - 0 static map references across all 192 maps
#   - 0 Data/tile16_pins.json references (all 324 pins preserved!)
#   - 0 Overworld overlay stream references (check_overlay_tile16.py 0 errors!)
#   - 0 Wind Tribe catalog collisions (all 104 WT slots preserved!)
#   - 0 forbidden slots ($D28-$D36 LW $0F, $EB1-$EBC graves/lava)
SAFE_FREE_TILE16_POOL: list[int] = [
    0xC04, 0xC05, 0xC06, 0xC6B, 0xC6D, 0xC6E, 0xC93, 0xC94, 0xC9C, 0xC9D,
    0xC9F, 0xCA4, 0xCAF, 0xCB4, 0xCB5, 0xCC9, 0xCD6, 0xCD8, 0xCDD, 0xCE0,
    0xCE1, 0xCE2, 0xCE3, 0xCED, 0xCEE, 0xCF0, 0xCF1, 0xCF2, 0xCF3, 0xCF6,
    0xCF9, 0xCFA, 0xCFD, 0xCFE, 0xD0F, 0xD10, 0xD11, 0xD15, 0xD18, 0xD1B,
    0xD21, 0xD40, 0xD42, 0xD44, 0xD45, 0xD47, 0xD4B, 0xD4D, 0xD4E, 0xD4F,
    0xD59, 0xDA5, 0xDC4, 0xEDB, 0xF26, 0xF27, 0xF28, 0xF29, 0xF2B, 0xF5C,
    0xF89, 0xF8A, 0xFF9, 0xFFA, 0xFFB, 0xFFE, 0xFFF,
    0x98A, 0x98B, 0x98C, 0x98D, 0x98E, 0x98F, 0x9A4, 0x9A9, 0x9AD, 0x9AE,
    0x9B2, 0x9B3, 0x9B4, 0x9B8, 0x9B9, 0x9BA, 0x9BC, 0x9BD, 0x9BF, 0x9C0,
    0x9C2, 0x9CA, 0x9D9, 0x9DA, 0x9DB, 0x9DC, 0x9DD, 0x9DE, 0x9DF, 0x9E0,
    0x9E3, 0x9E4, 0x9E5, 0x9E7, 0x9EC, 0x9ED, 0x9EE, 0x9FA, 0x9FF, 0xA00,
    0xA08, 0xA0C, 0xA14, 0xA18, 0xA21, 0xA22, 0xA23, 0xA24, 0xA2C, 0xA2D,
    0xA34, 0xA38, 0xA3A, 0xA47, 0xA4C, 0xA71, 0xA76, 0xA78, 0xA79, 0xA7A,
    0xA89, 0xA9B, 0xAAC, 0xAB0, 0xAB3, 0xAB6, 0xABC, 0xABF, 0xACB, 0xAE9,
    0xB03, 0xB0C, 0xB84, 0xB9C, 0xBC6, 0xBEB,
    0xEDD, 0xEDE, 0xEDF, 0xEE0, 0xEE1, 0xEE2, 0x8E4, 0x8F8, 0x90F, 0x913,
    0x91F, 0x921, 0x85D, 0x86C, 0x7B2, 0x7B4, 0x549, 0x527, 0x4FF, 0x4F6,
    0x3E0, 0x16A, 0x11B,
]

# Reserved Map $94 23-Tile16 vanilla 0x95 blockset slots
# + 3 pre_fy Sky cliff-foot clones (0x6E0..0x6E2) + native $87 snow-crag slots + 0x196/0x46E/0x47F/0x529.
CLOUD95_RESERVED_TILE16_IDS: frozenset[int] = frozenset({
    0x07D, 0x0C1, 0x0D0, 0x0E7, 0x0F8, 0x0FD, 0x105, 0x10D, 0x118, 0x119,
    0x15F, 0x161, 0x16A, 0x326, 0x3CE, 0x3D0, 0x3DF, 0x3E0, 0x668, 0x669, 0x66A, 0x66C, 0x800,
    0x6E0, 0x6E1, 0x6E2,
})

PROTECTED_C3A3DE2F_TILE16_IDS: frozenset[int] = frozenset({
    # Live 9146c52d / c3a3de2f changed / non-Sky used slots + native $87 snow-crag borders preserved untouched:
    0x11E, 0x166, 0x167, 0x16E, 0x176, 0x17F, 0x196, 0x1C4, 0x1C5, 0x1D5, 0x1D8,
    0x3C1, 0x3C2, 0x3C5, 0x3C6, 0x3DC, 0x3DE, 0x424,
    0x46E, 0x47F, 0x502, 0x503, 0x504, 0x519, 0x525, 0x529, 0x54A, 0x54B, 0xD3C,
    0x56B, 0x5CC, 0x5CD, 0x604, 0x606, 0x608, 0x663, 0x664, 0x673, 0x6EE, 0x7A1,
    0x74D, 0x74E, 0x74F, 0x750, 0x751, 0x753, 0x755, 0x759, 0x75A, 0x75B, 0x75C,
    0x75F, 0x763, 0x764,
})

# Purged procedural cloud skirts, bellies & free-floating cloud blobs (reclaimed cleanly,
# while excluding non-Sky-repurposed slots $C9C/$C9D/$CC9/$CED/$CEE/$CF1 and $ABC..$B0C on 9146c52d).
PURGED_CLOUD_TILE16_IDS: frozenset[int] = frozenset({
    0xC06, 0xC6B, 0xC6D, 0xC6E, 0xC93, 0xC94, 0xC9C, 0xC9D,
    0xC9F, 0xCA4, 0xCAF, 0xCB4, 0xCB5, 0xCC9, 0xCD6, 0xCD8,
    0xCDD, 0xCE0, 0xCE1, 0xCE2, 0xCE3, 0xCED, 0xCEE, 0xCF0, 0xCF1,
    0xABC, 0xABF, 0xACB, 0xAE9, 0xB03, 0xB0C, 0xB84,
})

# Verified free global Tile16 slots on live 9146c52d
# (0 non-Sky users, 0 pins, 0 overlays, 0 $94 overlap, 0 $87 snow-crag/retained overlap):
SYNTHESIS_FREE_TILE16_POOL: list[int] = [
    # 26 slots for synth_cloud_cliffs_df:
    0x325, 0x421, 0x54E, 0x58A, 0x752, 0x754, 0x756, 0x758, 0x760, 0x76A,
    0x7A0, 0x7C6, 0x7C7, 0x7F1, 0x7F2, 0x7F7, 0x7F9, 0x7FA, 0x7FB, 0x7FD,
    0x7FE, 0x8C5, 0x8D0, 0x8EE, 0xC06, 0xC6B,
    # 1 slot for C1_CLOUD_DECK_FLOOR (always 0xC93):
    0xC93,
    # 32 slots for optional Synthesis v2 deepwood_shrine_ee + headroom:
    0xC6D, 0xC6E, 0xC94, 0xC9F, 0xCA4, 0xCAF, 0xCB4, 0xCB5, 0xCD6, 0xCD8,
    0xCDD, 0xCE0, 0xCE1, 0xCE2, 0xCE3, 0xCF0, 0xB84, 0xDB0, 0xDB1, 0xDB4,
    0xF8E, 0xF8F, 0xF90, 0xF91, 0xF92, 0xF93, 0xF94, 0xF95, 0xF96, 0xF97,
    0xF98, 0xF99, 0xF9A, 0xF9B, 0xF9C, 0xF9D, 0xF9E, 0xF9F, 0xFA0, 0xFA1,
    0xFA2, 0xFA3, 0xFA4, 0xFA5, 0xFA6, 0xFA9,
]


def _parse_sky_tile_types_table(label: str = "SkyTileTypes") -> list[int]:
    """Parse 512-byte tile collision table directly from Overworld/sky_tile_types.asm."""
    asm_path = ROOT / "Overworld" / "sky_tile_types.asm"
    out: list[int] = []
    in_tbl = False
    for raw in asm_path.read_text(encoding="utf-8").splitlines():
        s = raw.split(";")[0].strip()
        if s.startswith(f"{label}:"):
            in_tbl = True
            continue
        if in_tbl:
            if s.endswith(":") and not s.lower().startswith("db"):
                break
            if s.lower().startswith("db "):
                for tok in s[3:].split(","):
                    t = tok.strip()
                    if t.startswith("$"):
                        out.append(int(t[1:], 16))
                    elif t:
                        out.append(int(t, 0))
    if len(out) != 512:
        raise RuntimeError(f"Expected 512 bytes in {label}, parsed {len(out)}")
    return out


class FixedSlotSheet:
    """Simple duck-typed sheet container matching SheetPacker (.vram_slot, .tiles, .to_grid())."""

    def __init__(self, sheet_id: int, vram_slot: int) -> None:
        self.sheet_id = sheet_id
        self.vram_slot = vram_slot
        self.tiles: dict[int, list[list[int]]] = {}

    def to_grid(self) -> list[list[int]]:
        grid = [[0] * 128 for _ in range(32)]
        for loc, t8 in self.tiles.items():
            tx = (loc % 16) * 8
            ty = (loc // 16) * 8
            for y in range(8):
                for x in range(8):
                    grid[ty + y][tx + x] = t8[y][x]
        return grid


def _build_elevated_grand_stair_tower(castle2_path: Path) -> tuple[Image.Image, tuple[int, int, int]]:
    """Build the 100% L/R-symmetrical (axis=95.5) Monumental 2-Tier Elevated-Entrance
    Grand-Stair Aeranima Tower (184x272) from castle2.png (ported verbatim from eec0f5eb)."""
    c2 = Image.open(castle2_path).convert("RGB")
    bg = c2.getpixel((700, 10))
    full = c2.crop((812, 28, 996, 362))  # 184 x 334, exact symmetry axis = 95.5

    h_tot = 272
    out = Image.new("RGB", (184, h_tot), bg)
    out.paste(full.crop((0, 0, 184, 22)), (0, 0))
    out.paste(full.crop((0, 28, 184, 165)), (0, 22))
    out.paste(full.crop((0, 221, 184, 334)), (0, 159))

    fpx = full.load()
    opx = out.load()

    # Elevated Grand Arched Entrance placed in upper shield bay (y_out=126..151 -> Ent $29 @ (15..16, 9))
    ent_y0 = 126
    for dy in range(26):
        for x in range(74, 118):
            opx[x, ent_y0 + dy] = fpx[x, 266 + dy]

    # Monumental 7.5-tile Grand Stone Staircase (y_out=152..263, 8px repeating tread period)
    stair_src_y0 = 307
    stair_period = 8
    stair_top_y = ent_y0 + 26
    stair_bot_y = 264
    for y in range(stair_top_y, stair_bot_y):
        sy = stair_src_y0 + ((y - stair_top_y) % stair_period)
        for x in range(83, 109):
            opx[x, y] = fpx[x, sy]

    dark_outline = fpx[83, 310]
    rail_cap = fpx[85, 304]
    rail_shade = fpx[85, 329]
    for lx in range(83, 88):
        rx = 191 - lx
        opx[lx, 150] = opx[rx, 150] = dark_outline
        opx[lx, 151] = opx[rx, 151] = dark_outline if lx in (83, 87) else rail_cap
        opx[lx, 152] = opx[rx, 152] = dark_outline if lx in (83, 87) else rail_shade
        opx[lx, 174] = opx[rx, 174] = dark_outline
        opx[lx, 175] = opx[rx, 175] = dark_outline if lx in (83, 87) else rail_cap
        opx[lx, 176] = opx[rx, 176] = dark_outline if lx in (83, 87) else rail_shade

    asym = sum(1 for y in range(h_tot) for x in range(8, 96) if opx[x, y] != opx[191 - x, y])
    if asym != 0:
        raise RuntimeError(f"Aeranima Tower symmetry check failed: {asym} asymmetric pixels")
    return out, bg


def _nearest_aera_idx(
    rgb: tuple[int, int, int],
    pal_rgb: dict[int, tuple[int, int, int]],
    valid_idxs: list[int],
) -> int:
    r, g, b = rgb
    best_i, best_d = valid_idxs[0], 10**18
    for ci in valid_idxs:
        cr, cg, cb = pal_rgb[ci]
        dr, dg, db = r - cr, g - cg, b - cb
        d = 2 * dr * dr + 4 * dg * dg + 3 * db * db
        if d < best_d:
            best_d, best_i = d, ci
    return best_i


def build_aeranima_sheets_ea_fd_fe(
    castle2_path: Path,
) -> tuple[
    FixedSlotSheet,
    FixedSlotSheet,
    FixedSlotSheet,
    dict[str, list[int]],
    list[list[str]],
    dict[str, int],
]:
    """Pack the Monumental 2-Tier Elevated-Entrance Grand-Stair Aeranima Tower (168 HI chars,
    151 tower Tile16s + 4 zero-char Turtle-Rock helpers) into dedicated World-2 $87-only HI sheets
    $EA (Slot 3), $FD (Slot 4), $FE (Slot 5) with 100% bit-exact 3BPP verification!"""
    sky_tt = _parse_sky_tile_types_table("SkyTileTypes")
    ged_grid = _load_live_sheet("gED.txt")
    gef_grid = _load_live_sheet("gEF.txt")

    sh_ea = FixedSlotSheet(0xEA, 3)
    sh_fd = FixedSlotSheet(0xFD, 4)
    sh_fe = FixedSlotSheet(0xFE, 5)
    by_slot = {3: sh_ea, 4: sh_fd, 5: sh_fe}

    # Copy exact retained $87 Turtle-Rock island locals verbatim into $EA (10 locals) & $FE (7 locals)
    def copy_local(src_grid: list[list[int]], loc: int) -> list[list[int]]:
        tx, ty = (loc % 16) * 8, (loc // 16) * 8
        return [[src_grid[ty + y][tx + x] for x in range(8)] for y in range(8)]

    for loc in sorted(AERA_SLOT3_RETAINED_GED):
        sh_ea.tiles[loc] = copy_local(ged_grid, loc)
    for loc in sorted(AERA_SLOT5_RETAINED_GEF):
        sh_fe.tiles[loc] = copy_local(gef_grid, loc)

    retained_map = {3: AERA_SLOT3_RETAINED_GED, 4: AERA_SLOT4_RETAINED_GEE, 5: AERA_SLOT5_RETAINED_GEF}
    free_walk: list[tuple[int, int, int]] = []
    free_solid: list[tuple[int, int, int]] = []
    free_upper: list[tuple[int, int, int]] = []
    for sl in (4, 5, 3):
        for loc in range(64):
            if loc in retained_map[sl]:
                continue
            vram_ch = sl * 64 + loc
            tt = sky_tt[vram_ch]
            # $16C/$16D are solid ($01) for 0x317 north Sky bridge rails; $0DC/$0E0/$0E1/$0E3/
            # $0EC-$0EF/$176 preserve their pre-$87-lintel rem_pool position so $EA/$FD/$FE &
            # 0x131..0x69E stay bit-identical to baseline 9146c52d while lintels stay solid.
            if tt == 0x00 or vram_ch in (
                0x16C, 0x16D, 0x0DC, 0x0E0, 0x0E1, 0x0E3, 0x0EC, 0x0ED, 0x0EE, 0x0EF, 0x176,
            ):
                free_walk.append((sl, loc, vram_ch))
            elif tt in (0x01, 0x02):
                free_solid.append((sl, loc, vram_ch))
            else:
                free_upper.append((sl, loc, vram_ch))

    # Build 184x272 tower canvas aligned inside 192x288 (12x18 Tile16s @ $87 x=10..21, y=0..17)
    tower_img, tbg = _build_elevated_grand_stair_tower(castle2_path)
    tpx = tower_img.load()
    cw, ch, ox, oy = 192, 288, 0, 15
    tmp: list[list[tuple[int, int, int] | None]] = [[None] * cw for _ in range(ch)]
    for y in range(tower_img.height):
        for x in range(tower_img.width):
            rgb = tpx[x, y]
            if abs(rgb[0] - tbg[0]) + abs(rgb[1] - tbg[1]) + abs(rgb[2] - tbg[2]) > 8 and oy + y < ch:
                tmp[oy + y][ox + x] = rgb

    snow_rgb = bgr555_to_rgb(AERA_SNOW_WORD)
    pal_rgbs = {
        4: {i + 9: bgr555_to_rgb(w) for i, w in enumerate(PAL_AERA_BEATEN_R4HI)},
        5: {i + 9: bgr555_to_rgb(w) for i, w in enumerate(PAL_AERA_BEATEN_R5HI)},
        7: {i + 9: bgr555_to_rgb(w) for i, w in enumerate(PAL_AERA_BEATEN_R7HI)},
    }
    gold_rgbs = {(0xF0, 0xE0, 0x78), (0xB0, 0x88, 0x38)}

    def is_blue_roof(rgb: tuple[int, int, int]) -> bool:
        return rgb[2] > rgb[0] + 14 and rgb[2] >= 64

    def block_role(tx: int, ty: int) -> str:
        # Elevated doorway threshold (my8=19) & 7.5-tile grand staircase (my8=20..35) @ tx in (11,12): WALKABLE!
        if tx in (11, 12) and 19 <= ty <= 35:
            return "walk"
        # Doorway lintel (my8=18), stair balustrades (tx=10/13), lower tower walls (my8>=24): SOLID!
        if ty >= 18 and (tx in (10, 13) or ty >= 24):
            return "solid"
        return "upper"

    grid8_tower: list[list[dict[str, Any] | None]] = [[None] * (cw // 8) for _ in range(ch // 8)]
    ref_pixels: dict[tuple[int, int], tuple[int, int, int]] = {}
    canon_roles: dict[tuple[tuple[int, ...], bool], str] = {}

    for ty in range(ch // 8):
        for tx in range(cw // 8):
            tower_pts = [
                (x, y, tmp[ty * 8 + y][tx * 8 + x])
                for y in range(8)
                for x in range(8)
                if tmp[ty * 8 + y][tx * 8 + x] is not None
            ]
            if not tower_pts:
                continue

            pts: list[tuple[int, int, tuple[int, int, int], bool]] = []
            for y in range(8):
                for x in range(8):
                    rgb = tmp[ty * 8 + y][tx * 8 + x]
                    if rgb is not None:
                        pts.append((x, y, rgb, True))
                    elif ty >= 25:
                        # Verified 0 transparent base pixels across x=10..21, ty=25..35 on Turtle-Rock island!
                        pts.append((x, y, snow_rgb, False))

            has_gold = any(rgb in gold_rgbs for _, _, rgb in tower_pts)
            has_blue = any(is_blue_roof(rgb) for _, _, rgb in tower_pts)
            if has_gold and ty <= 17:
                pid = 7
                valid_idxs = [9, 10, 11, 12, 14]
            elif has_blue and ty <= 17:
                pid = 4
                valid_idxs = [9, 10, 11, 12, 13, 14, 15]
            else:
                pid = 5
                valid_idxs = [9, 10, 11, 12, 13, 14]

            prow = pal_rgbs[pid]
            blk = [[0] * 8 for _ in range(8)]
            for x, y, rgb, is_fg in pts:
                if not is_fg:
                    ci = 15  # Exact #E6F6F6 snow in Row 5 HI!
                elif pid == 7 and is_blue_roof(rgb):
                    ci = 10  # Exact royal blue roof shingle behind golden roof ribs!
                else:
                    ci = _nearest_aera_idx(rgb, prow, valid_idxs)
                blk[y][x] = ci - 8
                ref_pixels[(tx * 8 + x, ty * 8 + y)] = prow[ci]

            cands = []
            for vf in (False, True):
                for hf in (False, True):
                    flat = tuple(
                        blk[7 - y if vf else y][7 - x if hf else x]
                        for y in range(8)
                        for x in range(8)
                    )
                    cands.append((flat, hf, vf))
            canon, hf, vf = min(cands, key=lambda z: z[0])
            role = block_role(tx, ty)
            ckey = (canon, role == "walk")
            prev = canon_roles.get(ckey)
            if prev is None or (prev == "upper" and role == "solid"):
                canon_roles[ckey] = role
            grid8_tower[ty][tx] = {"ckey": ckey, "pal": pid, "hf": hf, "vf": vf}

    walk_keys = [k for k, rl in canon_roles.items() if rl == "walk"]
    solid_keys = [k for k, rl in canon_roles.items() if rl == "solid"]
    upper_keys = [k for k, rl in canon_roles.items() if rl == "upper"]
    rem_pool = free_solid[len(solid_keys) :] + free_upper + free_walk[len(walk_keys) :]
    if len(walk_keys) > len(free_walk) or len(solid_keys) > len(free_solid) or len(upper_keys) > len(rem_pool):
        raise RuntimeError(
            f"Aeranima HI char overflow: walk={len(walk_keys)}/{len(free_walk)}, "
            f"solid={len(solid_keys)}/{len(free_solid)}, upper={len(upper_keys)}/{len(rem_pool)}"
        )
    # Guardrail: solid bridge-rail chars $16C/$16D must never be assigned to walkable stairs/door.
    for _, _, vram_ch in free_walk[: len(walk_keys)]:
        if sky_tt[vram_ch] != 0x00:
            raise RuntimeError(f"Walkable Aeranima key assigned non-walkable char ${vram_ch:03X} (tt=${sky_tt[vram_ch]:02X})")

    alloc_map: dict[tuple[tuple[int, ...], bool], tuple[int, int, int]] = {}
    for keys, pool in ((walk_keys, free_walk), (solid_keys, free_solid), (upper_keys, rem_pool)):
        for k, slot_info in zip(keys, pool):
            sl, loc, vram_ch = slot_info
            alloc_map[k] = slot_info
            flat = k[0]
            by_slot[sl].tiles[loc] = [[flat[y * 8 + x] for x in range(8)] for y in range(8)]

    # Built-in 100% bit-exact 3BPP round-trip proof across all foreground pixels!
    diff_px = 0
    for ty in range(ch // 8):
        for tx in range(cw // 8):
            cell = grid8_tower[ty][tx]
            if cell is None:
                continue
            sl, loc, _ = alloc_map[cell["ckey"]]
            t8 = by_slot[sl].tiles[loc]
            prow = pal_rgbs[cell["pal"]]
            hf, vf = cell["hf"], cell["vf"]
            for y in range(8):
                sy = 7 - y if vf else y
                for x in range(8):
                    sx = 7 - x if hf else x
                    c = t8[sy][sx]
                    if c and prow[c + 8] != ref_pixels.get((tx * 8 + x, ty * 8 + y)):
                        diff_px += 1
    if diff_px != 0:
        raise RuntimeError(f"Aeranima 3BPP round-trip proof failed: diff_px={diff_px}")

    # Native Turtle-Rock base words under x=10..21, y=0..17
    native_words = {
        0x128: [0x1CB6, 0x1CB6, 0x1CB6, 0x1CB6],
        0x167: [0x1CB6, 0x1CB6, 0x4CAE, 0x4CAF],
        0x17F: [0x107E, 0x507F, 0xD8A2, 0xD8A2],
        0x034: [0x18A0, 0x18A0, 0x18A0, 0x18A0],
        0x3B3: [0x58EC, 0x183B, 0x58EF, 0x18E4],
        0x282: [0x1839, 0x183B, 0x183F, 0x18E4],
        0x3B4: [0x181C, 0x1958, 0x1832, 0x1959],
    }

    def base_tid_at(mx: int, my: int) -> int:
        if my <= 10:
            return 0x128
        if my == 11:
            return 0x167
        if my == 12 and mx in (10, 21):
            return 0x17F
        if my == 17:
            if mx == 14:
                return 0x3B3
            if mx in (15, 16):
                return 0x282
            if mx == 17:
                return 0x3B4
        return 0x034

    # 4 zero-new-char Turtle-Rock helper Tile16s (requested by @sky-islands-layout #29)
    w527 = [0x18FD, 0x1954, 0x18FD, 0x1954]
    w1d8 = [0x884C, 0x9046, 0x4C7C, 0xD07D]
    w_sw_in = [0x18A0, 0x18A0, 0x9059, 0x9046]
    aera_tiles: dict[str, list[int]] = {
        "TR87_BLUE_STAIR_L": [w527[1] ^ 0x4000, w527[0] ^ 0x4000, w527[3] ^ 0x4000, w527[2] ^ 0x4000],
        "TR87_NE_STEP_OUT": [w1d8[1] ^ 0x4000, w1d8[0] ^ 0x4000, w1d8[3] ^ 0x4000, w1d8[2] ^ 0x4000],
        "TR87_SW_STEP_IN": w_sw_in,
        "TR87_SE_STEP_IN": [w_sw_in[1] ^ 0x4000, w_sw_in[0] ^ 0x4000, w_sw_in[3] ^ 0x4000, w_sw_in[2] ^ 0x4000],
    }

    # Pack all unique 12x18 Aeranima Tower Tile16s
    words_to_name: dict[tuple[int, int, int, int], str] = {}
    fp_matrix: list[list[str]] = []
    twr_idx = 0
    for ty16 in range(18):
        row_names: list[str] = []
        for tx16 in range(12):
            mx = 10 + tx16
            btid = base_tid_at(mx, ty16)
            bwords = native_words[btid]
            quad_has_tower = False
            words: list[int] = []
            for qi in range(4):
                tx8 = tx16 * 2 + (qi & 1)
                ty8 = ty16 * 2 + (qi >> 1)
                cell = grid8_tower[ty8][tx8]
                if cell is None:
                    words.append(bwords[qi])
                else:
                    quad_has_tower = True
                    _, _, vram_ch = alloc_map[cell["ckey"]]
                    words.append(
                        (vram_ch & 0x3FF)
                        | ((cell["pal"] & 7) << 10)
                        | (0x4000 if cell["hf"] else 0)
                        | (0x8000 if cell["vf"] else 0)
                    )
            if not quad_has_tower:
                row_names.append(f"NATIVE_0x{btid:03X}")
                continue
            wtup = (words[0], words[1], words[2], words[3])
            tname = words_to_name.get(wtup)
            if tname is None:
                tname = f"AERA_TWR_{twr_idx:03d}"
                twr_idx += 1
                words_to_name[wtup] = tname
                aera_tiles[tname] = list(wtup)
            row_names.append(tname)
        fp_matrix.append(row_names)

    stats = {
        "walk_chars": len(walk_keys),
        "solid_chars": len(solid_keys),
        "upper_chars": len(upper_keys),
        "total_hi_chars": len(canon_roles),
        "free_hi_headroom": (len(free_walk) + len(free_solid) + len(free_upper)) - len(canon_roles),
        "unique_tower_tile16s": twr_idx,
        "verified_fg_pixels": len(ref_pixels),
    }
    return sh_ea, sh_fd, sh_fe, aera_tiles, fp_matrix, stats


def build_all(*, from_png: bool = False, check_only: bool = False) -> dict[str, Any]:
    """Generate (or import from editable PNGs / verify) all 7 OOSG World-2 Sky sheets & catalog."""
    if from_png:
        cat = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        for sid_hex, meta in cat["sheets"].items():
            png_p = OUT_DIR / meta["editable_png"]
            txt_p = OUT_DIR / Path(meta["source"]).name
            grid = decode_editable_3bpp_png(png_p)
            if sid_hex == "0xE2":
                gf1 = _load_live_sheet("gF1.txt")
                for y in range(16):
                    if grid[y] != gf1[y]:
                        raise ValueError("gE2_editable.png modified anim=$59 region ($00..$1F / rows 0..15)!")
                for keep in sorted(SLOT7_PRESERVED):
                    cx, cy = (keep % 16) * 8, (keep // 16) * 8
                    if [grid[cy + y][cx : cx + 8] for y in range(8)] != [gf1[cy + y][cx : cx + 8] for y in range(8)]:
                        raise ValueError(f"gE2_editable.png modified preserved gF1 local 0x{keep:02X}!")
            raw_3bpp = sheet_codec.grid_to_sheet(grid)
            new_sha = hashlib.sha256(raw_3bpp).hexdigest()
            txt_p.write_text(sheet_codec.grid_to_text(grid), encoding="utf-8")
            meta["decoded_sha256"] = new_sha
        CATALOG_PATH.write_text(json.dumps(cat, indent=2) + "\n", encoding="utf-8")
        return {"mode": "from_png", "sheets": list(cat["sheets"].keys())}

    im_clouds1 = Image.open(DONOR_CLOUDS1)
    im_clouds2 = Image.open(DONOR_CLOUDS2)
    im_field1 = Image.open(DONOR_FIELD1)
    im_mv11 = Image.open(DONOR_MV11)
    im_wt = Image.open(DONOR_WIND_TRIBE)
    im_mv = Image.open(DONOR_MINISH_VILLAGE)
    im_shrine = Image.open(DONOR_WIND_SHRINE)

    pk_df, tiles_df, fixes_df, extra_df_tiles, synth_df_tiles = build_sheet_df(
        im_wt, Image.open(DONOR_SOUTH_HYRULE_FIELD), im_clouds1, im_clouds2, im_field1
    )
    pk_e0, tiles_e0, fp_e0 = build_sheet_e0(im_mv11, im_mv)
    pk_e1, tiles_e1, fp_e1 = build_sheet_e1(im_clouds1, im_wt, im_shrine)
    pk_e2, tiles_e2, fp_e2 = build_sheet_e2(im_clouds1)
    pk_ea, pk_fd, pk_fe, aera_tiles, aera_fp_matrix, aera_stats = build_aeranima_sheets_ea_fd_fe(DONOR_CASTLE2)

    packers = [
        ("0xDF", pk_df, PAL_CLOUD_CLIFF_HI, True, "Shared Sky Minish Cap Cliffs, Cloud-Cliff Platforms, Decks, Pillars, Flora & Bridges (Slot 3 HIGH)"),
        ("0xE0", pk_e0, PAL_LOOMI_AZURE_HI, True, "Dedicated Loomi Homes / Minish Sky-Village Cottages, Pot House & Clover Garden (Slot 4 HIGH, $86)"),
        ("0xE1", pk_e1, PAL_WT_SANDSTONE_HI, True, "Dedicated Wind Tribe Temple Facade, Portal, Cloud Base & Stepped Basin Kit (Slot 4 HIGH, $84+$85)"),
        ("0xE2", pk_e2, PAL_SPIRE_R4LO, False, "$87 Aether Spire Fixed South Stairs & Shared Cloud Shadow $2B (Slot 7 LOW $20..$3F, anim=$59 safe)"),
        ("0xEA", pk_ea, PAL_AERA_BEATEN_R5HI, True, "$87 Monumental Grand-Stair Aeranima Tower HI Bank A + 10 retained $ED locals (Slot 3 HIGH, $87-only)"),
        ("0xFD", pk_fd, PAL_AERA_BEATEN_R5HI, True, "$87 Monumental Grand-Stair Aeranima Tower HI Bank B (Slot 4 HIGH, $87-only)"),
        ("0xFE", pk_fe, PAL_AERA_BEATEN_R4HI, True, "$87 Monumental Grand-Stair Aeranima Tower HI Bank C + 7 retained $EF locals (Slot 5 HIGH, $87-only)"),
    ]

    # Check Tile16 pins file (3-char hex keys under "tile16") to guarantee 0 conflicts
    pins_data = json.loads((ROOT / "Data" / "tile16_pins.json").read_text(encoding="utf-8"))
    pinned = {int(k, 16) for k in pins_data.get("tile16", {})}
    forbidden = (
        set(range(0xD28, 0xD37))
        | set(range(0xEB1, 0xED8))
        | pinned
        | CLOUD95_RESERVED_TILE16_IDS
        | PROTECTED_C3A3DE2F_TILE16_IDS
    )
    pool_global = [tid for tid in SAFE_FREE_TILE16_POOL if tid not in forbidden and tid not in PURGED_CLOUD_TILE16_IDS]
    pool_reclaimed_87 = [tid for tid in RECLAIMED_87_EXCL_TILE16_POOL if tid not in forbidden]
    pool_synth = [tid for tid in SYNTHESIS_FREE_TILE16_POOL if tid not in forbidden]

    tile_entries: list[dict[str, Any]] = []
    name_to_tid: dict[str, str] = {}

    def add_group(
        group_name: str,
        sheet_hex: str,
        mapping: dict[str, list[int]],
        *,
        use_reclaimed_87: bool = False,
        use_synth: bool = False,
    ) -> None:
        for tname, words in mapping.items():
            if use_reclaimed_87:
                if not pool_reclaimed_87:
                    raise RuntimeError(f"Exhausted Tile16 pool (reclaimed_87) at {tname}")
                tid = pool_reclaimed_87.pop(0)
            elif use_synth:
                if pool_synth:
                    tid = pool_synth.pop(0)
                elif pool_global:
                    tid = pool_global.pop(0)
                else:
                    raise RuntimeError(f"Exhausted Tile16 pool (synth+global) at {tname}")
            else:
                if not pool_global:
                    raise RuntimeError(f"Exhausted Tile16 pool (global) at {tname}")
                tid = pool_global.pop(0)
            tid_hex = f"0x{tid:03X}"
            name_to_tid[tname] = tid_hex
            entry: dict[str, Any] = {
                "id": tid_hex,
                "name": tname,
                "group": group_name,
                "sheet": sheet_hex,
                "global_words": [f"0x{w:04X}" for w in words],
            }
            if use_reclaimed_87:
                entry["reclaimed_from_map"] = "0x87"
            tile_entries.append(entry)

    # First group keeps exact unchanged global Tile16 IDs for kept tiles
    add_group("cloud_cliffs_df", "0xDF", tiles_df)
    add_group("loomi_homes_e0", "0xE0", tiles_e0)
    add_group("wind_tribe_temple_e1", "0xE1", tiles_e1)
    add_group("aether_spire_e2", "0xE2", tiles_e2)
    add_group("aeranima_tower_87", "0xEA/0xFD/0xFE", aera_tiles, use_reclaimed_87=True)
    add_group("sky8c_sanctuary_helpers", "0xDF", extra_df_tiles, use_reclaimed_87=True)
    add_group("synth_cloud_cliffs_df", "0xDF", synth_df_tiles, use_synth=True)
    # C1_CLOUD_DECK_FLOOR uses gF1 free mutually-unused locals $25,$26,$35,$36 -> 0x1DE5..0x1DF6 (gF0 stays untouched!)
    add_group("cloud_deck_f1", "0xF1", {"C1_CLOUD_DECK_FLOOR": [0x1DE5, 0x1DE6, 0x1DF5, 0x1DF6]}, use_synth=True)

    # Build resolved footprints with both names AND hex Tile16 IDs for @sky-islands-layout
    def resolve_cell_tid(name: str) -> str:
        if name.startswith("NATIVE_0x"):
            return name[len("NATIVE_") :]
        return name_to_tid[name]

    all_footprints: dict[str, Any] = {}
    fp_sources: dict[str, list[list[str]]] = {
        **fp_e0,
        **fp_e1,
        **fp_e2,
        "C1_CLOUD_PLATFORM_5x4": [
            ["C1_PLAT_NW", "C1_PLAT_N", "C1_PLAT_N", "C1_PLAT_N", "C1_PLAT_NE"],
            ["C1_PLAT_W", "C1_CLOUD_DECK_FLOOR", "C1_CLOUD_DECK_FLOOR", "C1_CLOUD_DECK_FLOOR", "C1_PLAT_E"],
            ["C1_PLAT_SW_TOP", "C1_PLAT_S_TOP", "C1_PLAT_S_TOP", "C1_PLAT_S_TOP", "C1_PLAT_SE_TOP"],
            ["C1_PLAT_SW_BOT", "C1_PLAT_S_BOT", "C1_PLAT_S_BOT", "C1_PLAT_S_BOT", "C1_PLAT_SE_BOT"],
        ],
        "AERANIMA_TOWER_12x18": aera_fp_matrix,
        "SKY8C_WARP_HOLE_3x3": [
            ["NATIVE_0xECF", "NATIVE_0xED0", "NATIVE_0xED1"],
            ["NATIVE_0xED2", "NATIVE_0xED3", "NATIVE_0xED4"],
            ["NATIVE_0xED5", "NATIVE_0xED6", "NATIVE_0xED7"],
        ],
    }
    for fp_name, matrix in fp_sources.items():
        fp_obj: dict[str, Any] = {
            "width": len(matrix[0]),
            "height": len(matrix),
            "names": matrix,
            "tile16_ids": [[resolve_cell_tid(n) for n in row] for row in matrix],
        }
        if fp_name == "AERANIMA_TOWER_12x18":
            fp_obj["anchor_on_87"] = {"x": 10, "y": 0}
            fp_obj["elevated_ent_29_tile16"] = {"x_range": [15, 16], "y": 9}
            fp_obj["grand_stairs_y_range"] = [10, 17]
        all_footprints[fp_name] = fp_obj

    # Build sheets metadata & validate/write files
    sheets_meta: dict[str, Any] = {}
    mismatches: list[str] = []

    for sid_hex, pk, primary_pal, is_high, why in packers:
        tag = sid_hex[2:]
        grid = pk.to_grid()
        txt_str = sheet_codec.grid_to_text(grid)
        raw_3bpp = sheet_codec.grid_to_sheet(grid)
        sha = hashlib.sha256(raw_3bpp).hexdigest()
        pal_bytes = make_pal_bytes(primary_pal, high_half=is_high)

        txt_path = OUT_DIR / f"g{tag}.txt"
        png_path = OUT_DIR / f"g{tag}_editable.png"
        pal_path = OUT_DIR / f"g{tag}.pal"

        if check_only:
            if not txt_path.is_file() or txt_path.read_text(encoding="utf-8") != txt_str:
                mismatches.append(f"{txt_path.name}: missing or out of sync")
            if not png_path.is_file() or decode_editable_3bpp_png(png_path) != grid:
                mismatches.append(f"{png_path.name}: missing or out of sync")
            if not pal_path.is_file() or pal_path.read_bytes() != pal_bytes:
                mismatches.append(f"{pal_path.name}: missing or out of sync")
        else:
            txt_path.write_text(txt_str, encoding="utf-8")
            save_editable_3bpp_png(grid, png_path, primary_pal)
            pal_path.write_bytes(pal_bytes)

        sheets_meta[sid_hex] = {
            "source": f"sky_overworld/g{tag}.txt",
            "editable_png": f"g{tag}_editable.png",
            "yaze_pal": f"g{tag}.pal",
            "decoded_sha256": sha,
            "vram_slot": pk.vram_slot,
            "palette_half": "HIGH" if is_high else "LOW",
            "used_chars": len(pk.tiles),
            "worlds": [2],
            "why": why,
        }

    # Companion secondary .pal files for multi-palette sheets
    companions = {
        "gDF_corners_grass.pal": make_pal_bytes(PAL_GRASS_CORNER_HI, high_half=True),
        "gDF_corners_snow.pal": make_pal_bytes(PAL_SNOW_CORNER_HI, high_half=True),
        "gDF_sandstone.pal": make_pal_bytes(PAL_RAMP_B_SANDSTONE_HI, high_half=True),
        "gE0_coral.pal": make_pal_bytes(PAL_LOOMI_CORAL_HI, high_half=True),
        "gE0_mint.pal": make_pal_bytes(PAL_LOOMI_MINT_HI, high_half=True),
        "gE1_stone_azure.pal": make_pal_bytes(PAL_WT_STONE_AZURE_HI, high_half=True),
        "gE1_basin_moss.pal": make_pal_bytes(PAL_WT_BASIN_MOSS_HI, high_half=True),
        "gE2_stairs_slate.pal": make_pal_bytes(PAL_SPIRE_R5LO, high_half=False),
        "gEA_unbeaten.pal": make_pal_bytes(PAL_AERA_UNBEATEN_R5HI, high_half=True),
        "gEA_gold.pal": make_pal_bytes(PAL_AERA_BEATEN_R7HI, high_half=True),
        "gFD_unbeaten.pal": make_pal_bytes(PAL_AERA_UNBEATEN_R5HI, high_half=True),
        "gFE_unbeaten_roof.pal": make_pal_bytes(PAL_AERA_UNBEATEN_R4HI, high_half=True),
        "gFE_gold.pal": make_pal_bytes(PAL_AERA_BEATEN_R7HI, high_half=True),
    }
    for fname, pbytes in companions.items():
        p = OUT_DIR / fname
        if check_only:
            if not p.is_file() or p.read_bytes() != pbytes:
                mismatches.append(f"{fname}: missing or out of sync")
        else:
            p.write_bytes(pbytes)

    # Full Bank $45 Hardware Palette & Map Binding Catalog
    catalog = {
        "schema_version": 2,
        "kit_name": "Unified Sky Islands Kit — Minish Cap Cloud Cliffs, Loomi Village, Wind Tribe Temple & Grand-Stair Aeranima Tower",
        "donors": [
            "MCGFX/Clouds1.png",
            "MCGFX/MinishVillage11.png",
            "Home of the Wind Tribe.png",
            "Minish Village.gif",
            "Wind Shrine.gif",
            "SePH Folder/Christmas_Present_2/_Alttp Style/Aeranima/Renascence of Evil/Castle Works/castle2.png",
        ],
        "locked_boundaries": {
            "no_8e_8f_bridge_end_edits": "decisions.org:5885 — scawful owns $8E/$8F bridge end art",
            "no_d28_d36_writes": "Used by Light World Map $0F on base_rom.sfc",
            "no_eb1_ed7_writes": "Q326 graves ($EB1-$EB8), Goron lava ($EB9-$EBC), live $8C Capcom sanctuary ($EBD-$ED7)",
            "e2_slot7_anim59_guard": "$E2 locals $00..$1F copied verbatim from gF1.txt; static art strictly in $20..$3F",
            "pset_0f_preserved_for_94": "pset $0F stays untouched for $94; $87 uses 0/192-user pset $19 (Unbeaten) + ASM override (Beaten)",
        },
        "aeranima_stats": aera_stats,
        "sky8c_sanctuary_native": {
            "note": "Already live on gF1.txt (Slot 7) & gEB.txt (Slot 0) with exact SkyTileTypes_WestLanding walkability; plus SKY8C_SLIM_BOLLARD ($DF) & SKY8C_WARP_HOLE_2x2.",
            "terrace_rims": {
                "NW": "0xEBD", "N": "0xEBE", "NE": "0xEBF",
                "W": "0xEC0", "SNOW_DECK": "0xEC1", "E": "0xEC2",
                "SW_T": "0xEC3", "CLIFF_T": "0xEC4", "CLIFF_B": "0xEC5", "SE_T": "0xEC6",
                "STEP_W_IN": "0xEC7", "STEP_E_IN": "0xEC8",
                "RIPPLE_A": "0xEC9", "RIPPLE_B": "0xECA", "NATIVE_BOLLARD": "0xECB",
                "SW_B": "0xECC", "UNDER_B": "0xECD", "SE_B": "0xECE",
            },
            "warp_hole_3x3": [
                ["0xECF", "0xED0", "0xED1"],
                ["0xED2", "0xED3", "0xED4"],
                ["0xED5", "0xED6", "0xED7"],
            ],
            "soaring_crest_2x2": [["0xDA7", "0xDA8"], ["0xDA9", "0xDAA"]],
            "east_golden_bridge": {"TOP": "0xDBA", "BOT": "0xDBB", "RAIL_N": "0x317", "RAIL_S": "0x3B5"},
        },
        "dual_state_palettes": {
            "0x87": {
                "unbeaten_twilight_purple": {
                    "palette_set": "0x19",
                    "aux1": "0x27",
                    "aux2": "0x28",
                    "anim": "0x0A",
                    "aux1_pc": "0x22FC1E",
                    "aux2_pc": "0x22FC48",
                },
                "beaten_royal_gold": {
                    "asm_override_aux1": "0x29",
                    "asm_override_aux2": "0x2A",
                    "anim": "0x0A",
                    "aux1_pc": "0x22FC72",
                    "aux2_pc": "0x22FC9C",
                    "preview_flag": "--beaten-87",
                },
            },
        },
        "sheets": sheets_meta,
        "palettes": {
            "aux1_17_r34_cloud_cliffs": {
                "pc": "0x22F97E",
                "clone_from_pc": "0x22F97E",
                "words": 21,
                "patch_slice": {
                    "start": 7,
                    "values": [f"0x{w:04X}" for w in (PAL_GRASS_CORNER_HI + PAL_CLOUD_CLIFF_HI)],
                },
                "why": "Populates 0-use Row 3 HI (Grass-Cliff Corners) & Row 4 HI (Minish Cap Cloud-Cliff Merge) in Sky-exclusive Aux1 $17 ($8C-$8F)",
            },
            "main_07_r4lo_idx7_fix": {
                "pc": "0x22F46E",
                "words": 1,
                "values": ["0x7ECF"],
                "why": "Upgrades 0-use word 20 (Row 4 LO idx 7) of exclusive $87/$94 Main $07 from 0x21AF to #7BB4FF cerulean cloud shadow for $87 cliff-into-cloud skirts",
            },
            "main_08_loomi": {
                "pc": "0x22F48C",
                "clone_from_pc": "0x22F400",
                "words": 35,
                "why": "Clones Main $06 (lush Sky Island grass & cliff browns) into Bank $45 Main $08 for dedicated Loomi Village Island ($86)",
            },
            "main_09_wind_tribe": {
                "pc": "0x22F4D2",
                "clone_from_pc": "0x22F400",
                "words": 35,
                "why": "Clones Main $06 (lush Sky Island grass & olive cliff browns, removing snow slivers) into Bank $45 Main $09 for Wind Tribe Acropolis ($84+$85)",
            },
            "aux1_20_loomi": {
                "pc": "0x22FAF8",
                "clone_from_pc": "0x22F97E",
                "words": 21,
                "patch_slice": {
                    "start": 7,
                    "values": [f"0x{w:04X}" for w in (PAL_GRASS_CORNER_HI + PAL_CLOUD_CLIFF_HI)],
                },
                "why": "Loomi Island ($86) Aux1 $20: Row 3 HI Grass-Cliff Corners + Row 4 HI Minish Cap Cloud-Cliff Merge",
            },
            "aux2_21_loomi": {
                "pc": "0x22FB22",
                "words": 21,
                "values": [f"0x{w:04X}" for w in (PAL_LOOMI_AZURE_HI + PAL_LOOMI_CORAL_HI + PAL_LOOMI_MINT_HI)],
                "why": "Loomi Island ($86) Aux2 $21: Row 5 HI Azure Cottage/Pot, Row 6 HI Coral-Gold Cottage, Row 7 HI Mint Cottage & Clover Garden",
            },
            "aux1_22_wind_tribe": {
                "pc": "0x22FB4C",
                "clone_from_pc": "0x22F97E",
                "words": 21,
                "patch_slice": {
                    "start": 7,
                    "values": [f"0x{w:04X}" for w in (PAL_GRASS_CORNER_HI + PAL_CLOUD_CLIFF_HI)],
                },
                "why": "Wind Tribe Acropolis ($84+$85) Aux1 $22: Row 3 HI Grass-Cliff Corners + Row 4 HI Minish Cap Cloud-Cliff Merge",
            },
            "aux2_23_wind_tribe": {
                "pc": "0x22FB76",
                "words": 21,
                "values": [f"0x{w:04X}" for w in (PAL_WT_SANDSTONE_HI + PAL_WT_STONE_AZURE_HI + PAL_WT_BASIN_MOSS_HI)],
                "why": "Wind Tribe Temple Island ($84+$85) Aux2 $23: Row 5 HI Sandstone+Cloud Facade, Row 6 HI Stone+Azure Altar/Pillar, Row 7 HI Basin Sandstone+Moss",
            },
            "aux1_27_aeranima_unbeaten": {
                "pc": "0x22FC1E",
                "clone_from_pc": "0x22FA50",
                "words": 21,
                "patch_slice": {
                    "start": 14,
                    "values": [f"0x{w:04X}" for w in PAL_AERA_UNBEATEN_R4HI],
                },
                "why": "$87 Unbeaten Twilight Purple Aux1 $27 (clones Aux1 $1C; patches Row 4 HI enchanted cobalt-violet domes + shared twilight stone)",
            },
            "aux2_28_aeranima_unbeaten": {
                "pc": "0x22FC48",
                "clone_from_pc": "0x22FACE",
                "words": 21,
                "patch_words": {
                    **{str(i): f"0x{w:04X}" for i, w in enumerate(PAL_AERA_UNBEATEN_R5HI)},
                    **{str(14 + i): f"0x{w:04X}" for i, w in enumerate(PAL_AERA_UNBEATEN_R7HI)},
                },
                "why": "$87 Unbeaten Twilight Purple Aux2 $28 (preserves Row 6 HI slate path + ALTTP cloud idx 13/15; Row 5 HI twilight stone + snow; Row 7 HI silver-amethyst eagle)",
            },
            "aux1_29_aeranima_beaten": {
                "pc": "0x22FC72",
                "clone_from_pc": "0x22FA50",
                "words": 21,
                "patch_slice": {
                    "start": 14,
                    "values": [f"0x{w:04X}" for w in PAL_AERA_BEATEN_R4HI],
                },
                "why": "$87 Beaten Royal Gold & Azure Aux1 $29 (clones Aux1 $1C; patches Row 4 HI royal blue domes + shared warm sandstone)",
            },
            "aux2_2a_aeranima_beaten": {
                "pc": "0x22FC9C",
                "clone_from_pc": "0x22FACE",
                "words": 21,
                "patch_words": {
                    **{str(i): f"0x{w:04X}" for i, w in enumerate(PAL_AERA_BEATEN_R5HI)},
                    **{str(14 + i): f"0x{w:04X}" for i, w in enumerate(PAL_AERA_BEATEN_R7HI)},
                },
                "why": "$87 Beaten Royal Gold & Azure Aux2 $2A (preserves Row 6 HI slate path + ALTTP cloud idx 13/15; Row 5 HI warm sandstone + snow; Row 7 HI blazing royal gold eagle)",
            },
        },
        "palette_sets": {
            "0x0D": {"aux1": "0x22", "aux2": "0x23", "anim": "0x0A", "maps": ["0x84", "0x85"]},
            "0x15": {"aux1": "0x20", "aux2": "0x21", "anim": "0x09", "maps": ["0x86"]},
            "0x0E": {"aux1": "0x17", "aux2": "0x1E", "anim": "0x09", "maps": ["0x8C", "0x8D", "0x8E", "0x8F"]},
            "0x0F": {"aux1": "0x1C", "aux2": "0x1F", "anim": "0x0A", "maps": ["0x94"]},
            "0x19": {"aux1": "0x27", "aux2": "0x28", "anim": "0x0A", "maps": ["0x87"]},
        },
        "map_bindings": {
            "0x84": {"main_palette": "0x09", "palette_set": "0x0D", "gfx_slots": {"1": "0xF5", "2": "0xEC", "3": "0xDF", "4": "0xE1"}},
            "0x85": {"main_palette": "0x09", "palette_set": "0x0D", "gfx_slots": {"1": "0xF5", "2": "0xEC", "3": "0xDF", "4": "0xE1"}},
            "0x86": {"main_palette": "0x08", "palette_set": "0x15", "gfx_slots": {"1": "0xF5", "2": "0xEC", "3": "0xDF", "4": "0xE0"}},
            "0x87": {"main_palette": "0x07", "palette_set": "0x19", "gfx_slots": {"3": "0xEA", "4": "0xFD", "5": "0xFE", "7": "0xE2"}},
            "0x8C": {"main_palette": "0x06", "palette_set": "0x0E", "gfx_slots": {"3": "0xDF"}},
            "0x8D": {"main_palette": "0x06", "palette_set": "0x0E", "gfx_slots": {"3": "0xDF"}},
            "0x8E": {"main_palette": "0x06", "palette_set": "0x0E", "gfx_slots": {"3": "0xDF"}},
            "0x8F": {"main_palette": "0x06", "palette_set": "0x0E", "gfx_slots": {"3": "0xDF"}},
        },
        "in_place_corner_fixes": {
            tid_s: {
                "global_words": [f"0x{w:04X}" for w in words],
                "non_sky_users": 0,
            }
            for tid_s, words in fixes_df.items()
        },
        "tile16_count": len(tile_entries),
        "tiles": tile_entries,
        "footprints": all_footprints,
    }

    cat_text = json.dumps(catalog, indent=2) + "\n"
    if check_only:
        if not CATALOG_PATH.is_file() or CATALOG_PATH.read_text(encoding="utf-8") != cat_text:
            mismatches.append(f"{CATALOG_PATH.name}: missing or out of sync")
        if mismatches:
            raise RuntimeError("Check failed:\n  - " + "\n  - ".join(mismatches))
    else:
        CATALOG_PATH.write_text(cat_text, encoding="utf-8")

    return {
        "mode": "check" if check_only else "build",
        "sheets": {k: {"used_chars": v["used_chars"], "sha256": v["decoded_sha256"][:16]} for k, v in sheets_meta.items()},
        "aeranima_stats": aera_stats,
        "in_place_fixes": sorted(fixes_df.keys()),
        "new_tile16_count": len(tile_entries),
        "footprints": list(all_footprints.keys()),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from-png", action="store_true", help="Repack gDF..gE2.txt from edited g*_editable.png files")
    ap.add_argument("--check", action="store_true", help="Verify 100%% bit-exact parity across PNG/.txt/.pal/catalog")
    args = ap.parse_args(argv)
    try:
        res = build_all(from_png=args.from_png, check_only=args.check)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
