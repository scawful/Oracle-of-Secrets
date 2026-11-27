#!/usr/bin/env python3
"""Generate Yaze-editable 4BPP art & Hardware Option A concept sheets for Twin Cloud Mantas.

Hardware Option A ([DECIDED 2026-11-25], Room $0096 Tower of the Triforce):
  - Twin 64x32 H-flipped OAM Mantas sharing ONE 4BPP tileset inside VRAM $5000-$5FFF
    (8,192 B = 128x128 px = 64 x 16x16 hardware cells).
  - 8 OAM 16x16 entries per Manta (4 wide x 2 tall, right 32x32 half H-flipped) =
    16 OAM slots total for both Mantas.
  - TWO 15-color CGRAM rows (zero conflict with Link SP-7, Sword/Shield SP-5,
    Gust Jar SP-2/SP-4, Shadows SP-4, or Drops SP-1):
      * SP-6 (OAM pal $0C, $7EC4C0/$7EC6C0): Solar Gold Manta + sunlit Cloud Armor
      * SP-3 (OAM pal $06, $7EC460/$7EC660): Gale Azure Manta + silver-azure Cloud Armor
  - Shared 16x16 Arrghus/Helmasaur-style Cloud Armor puffs (normal, breathing,
    Gust Jar pulled), Solar/Aether energy orbs (normal & Mirror-reflected flare),
    wing-draft gale swirl, Sanctuary Cloud victory platform, and floor-blowout debris.

Usage:
  python3 Scripts/Generate/build_twin_cloud_mantas_art.py --concept-out <DIR>
  python3 Scripts/Generate/build_twin_cloud_mantas_art.py --export-editable
  python3 Scripts/Generate/build_twin_cloud_mantas_art.py --from-png [PATH]
  python3 Scripts/Generate/build_twin_cloud_mantas_art.py --from-yaze-4bpp [PATH]
  python3 Scripts/Generate/build_twin_cloud_mantas_art.py --emit-binaries
  python3 Scripts/Generate/build_twin_cloud_mantas_art.py --check
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import struct
import sys
from typing import Sequence

from PIL import Image, ImageDraw

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import yaze_4bpp_kit as kit  # noqa: E402

EDIT_DIR = ROOT / "Data/graphics/editable/twin_cloud_mantas"
EDIT_PNG = EDIT_DIR / "twin_cloud_mantas_editable.png"
EDIT_BIN = EDIT_DIR / "twin_cloud_mantas_yaze_4bpp.bin"
EDIT_SOLAR_PAL = EDIT_DIR / "twin_cloud_mantas_solar_sp6.pal"
EDIT_GALE_PAL = EDIT_DIR / "twin_cloud_mantas_gale_sp3.pal"

OUT_BIN = ROOT / "Sprites/Bosses/twin_cloud_mantas.4bpp"
OUT_SOLAR_PAL = ROOT / "Sprites/Bosses/twin_cloud_mantas_solar.pal"
OUT_GALE_PAL = ROOT / "Sprites/Bosses/twin_cloud_mantas_gale.pal"
OUT_ASM = ROOT / "Sprites/Bosses/twin_cloud_mantas_frames.asm"

SHEET_W = 128
SHEET_H = 128
SHEET_BYTES = 8192  # Full VRAM $5000-$5FFF Name Table 1 (64 x 16x16 cells)

# =============================================================================
# Two 15-Color CGRAM Rows (BGR555 words; index 0 is transparent)
# Shared index roles across BOTH palettes:
#   0 = Transparent
#   1 = Specular pure white (#FFFFFF)
#   2 = Crisp SNES dark outline (#201828 / #181830)
#   3 = Primary mantle/wing highlight
#   4 = Primary mantle/wing midtone
#   5 = Primary mantle/wing shadow
#   6 = Wing leading-edge / under-membrane glow
#   7 = Wing trailing-edge / deep feather shade
#   8 = Core crystal / fierce eye / orb bright glow (high contrast!)
#   9 = Core crystal / eye / orb deep shade
#   A = Armor horn / crest trim highlight
#   B = Armor horn / crest trim shade
#   C = Cumulus Cloud Armor pure top highlight
#   D = Cumulus Cloud Armor mid puff
#   E = Cumulus Cloud Armor underside shade
#   F = Cumulus Cloud Armor deep shadow
# =============================================================================
def rgb_word(r: int, g: int, b: int) -> int:
    return kit.rgb_to_bgr555(r, g, b)


SOLAR_GOLD_BGR555: tuple[int, ...] = (
    0x0000,               # 0: transparent
    0x7FFF,               # 1: #FFFFFF specular white
    rgb_word(34, 22, 42), # 2: #22162A crisp dark plum-ink outline
    rgb_word(248, 200, 48),  # 3: #F8C830 solar gold bright
    rgb_word(224, 136, 24),  # 4: #E08818 rich amber mid
    rgb_word(160, 72, 16),   # 5: #A04810 burnt amber shadow
    rgb_word(255, 240, 144), # 6: #FFF090 sunlit lemon-cream edge
    rgb_word(192, 88, 32),   # 7: #C05820 copper-terracotta trim
    rgb_word(248, 64, 96),   # 8: #F84060 blazing ruby-crimson core/eye
    rgb_word(152, 24, 56),   # 9: #981838 deep ruby shade
    rgb_word(232, 216, 176), # A: #E8D8B0 ivory-bronze horn crest
    rgb_word(136, 104, 72),  # B: #886848 bronze shade
    rgb_word(255, 252, 240), # C: #FFFCF0 warm sunlit cumulus top
    rgb_word(248, 224, 184), # D: #F8E0B8 soft cream cumulus body
    rgb_word(200, 160, 136), # E: #C8A088 warm rose-gold cloud underside
    rgb_word(120, 88, 96),   # F: #785860 warm slate-plum cloud shadow
)

GALE_AZURE_BGR555: tuple[int, ...] = (
    0x0000,               # 0: transparent
    0x7FFF,               # 1: #FFFFFF specular white
    rgb_word(24, 24, 48), # 2: #181830 crisp deep-navy outline
    rgb_word(88, 184, 248),  # 3: #58B8F8 sky-cerulean bright
    rgb_word(40, 120, 216),  # 4: #2878D8 royal azure mid (high contrast vs #7BACFF sky!)
    rgb_word(24, 64, 152),   # 5: #184098 deep cobalt shadow
    rgb_word(168, 240, 255), # 6: #A8F0FF ice-aqua leading edge
    rgb_word(56, 88, 184),   # 7: #3858B8 periwinkle wing trim
    rgb_word(64, 248, 200),  # 8: #40F8C8 electric jade-cyan core/eye
    rgb_word(16, 136, 120),  # 9: #108878 deep sea-emerald shade
    rgb_word(216, 228, 244), # A: #D8E4F4 cool silver-steel horn crest
    rgb_word(104, 120, 152), # B: #687898 steel slate shade
    rgb_word(244, 252, 255), # C: #F4FCFF cool alabaster cumulus top
    rgb_word(184, 224, 255), # D: #B8E0FF powder sky-ice cumulus body
    rgb_word(120, 168, 232), # E: #78A8E8 periwinkle cumulus underside
    rgb_word(72, 104, 168),  # F: #4868A8 deep sky-slate cloud shadow
)

HEX_TO_IDX = {c: i for i, c in enumerate(".123456789ABCDEF")}


def parse_hex_grid(rows: Sequence[str], w: int, h: int, name: str) -> kit.Grid:
    if len(rows) != h:
        raise ValueError(f"{name}: expected {h} rows, got {len(rows)}")
    out: kit.Grid = []
    for y, row in enumerate(rows):
        if len(row) != w:
            raise ValueError(f"{name} row {y}: expected width {w}, got {len(row)} ({row!r})")
        out.append([HEX_TO_IDX[ch] for ch in row])
    return out


# =============================================================================
# Pixel-Authored 32x32 Left-Half Manta Poses (Mirrored at x=31|32 -> 64x32!)
# Style: ALTTP + Minish Cap 3/4 top-down Sky Manta Ray (Gyorg Pair inspired):
#   - Broad diamond-swept pectoral wings with S-curve leading rim & scalloped trailing edge
#   - Forward cephalic manta lobes framing fierce glowing eyes
#   - Unified central spine, dorsal core crystal, and single tapered manta tail
# =============================================================================

# Pose 0: Glide Neutral — broad diamond-crescent sky manta silhouette, unified central tail
MANTA_GLIDE_LEFT = [
    "................................",
    "......................222.......",
    ".....................2AA12......",
    "....................2A33AA2.....",
    "...................2A3343AB2....",
    "..................26334444B2222.",
    "............2222.26344444452AA12",
    "........22226616263444444552A333",
    "....2222661133363344444554423444",
    "..226111333333334444455228144444",
    ".261333334444444445555289982444A",
    "261334444444444555555528892444AC",
    "233444443333444455555522224444AD",
    "23444436666634444555544444444A8D",
    "24444361AAAA16344445444444444A88",
    ".244436A8888A6344444444444444A89",
    ".25444366666634444444444444444B9",
    "..2544443333444444444444444554B5",
    "...25544444444444444444455555455",
    "....2755444444444444555555555455",
    ".....275554444445555555555555455",
    "......22755555555522225555554455",
    "........2277555522....2255554454",
    "..........222772........25554454",
    ".............22..........2554455",
    "..........................255455",
    "...........................25455",
    "............................2545",
    ".............................255",
    "..............................25",
    "..............................25",
    "...............................2",
]

# Pose 1: Wingbeat Upstroke — wings arched dramatically upward, body tucked low
MANTA_FLAP_UP_LEFT = [
    ".222............................",
    "261122..........................",
    "26131622........................",
    "2333331622......................",
    ".23334433622....................",
    ".2434444336622.......222........",
    "..24444444336622....2AA12.......",
    "..244433344443662..2A33AA2......",
    "...24366634444332.2A3344AB2.222.",
    "...25361A6344443326344444522AA12",
    "....2536A634444433344445542A3333",
    "....2536634444444444552281444444",
    ".....25433444444455552899824444A",
    ".....2544444444555555288924444AC",
    "......254444444455555522244444AD",
    "......27544444444555544444444A8D",
    ".......2755444444444444444444A88",
    "........275554444444444444444A89",
    ".........227555444444444444444B9",
    "...........2275554444444445554B5",
    ".............2275554444555555455",
    "...............22755555555555455",
    ".................225555555554454",
    "...................2225555544454",
    "......................2255544455",
    "........................25544555",
    ".........................2554455",
    "..........................255455",
    "...........................25455",
    "............................2555",
    ".............................255",
    "..............................22",
]

# Pose 2: Wingbeat Downstroke — shoulders hunched high, wings sweeping deep downward
MANTA_FLAP_DOWN_LEFT = [
    "................................",
    ".....................222........",
    "....................2AA12.......",
    "...................2A33AA2......",
    "..................2A3343AB2222..",
    ".................2633444452AA12.",
    "...............226344444552A3333",
    "............22266344445522234444",
    "..........2261133444555281444444",
    "........22613334445555289982444A",
    "......226133444445555528892444AC",
    ".....2613344433344555552224444AD",
    "....2613444366663444555444444A8D",
    "...2633444361AA16344444444444A88",
    "..263444436A8888A634444444444A89",
    ".26344444366666634444444444444B9",
    ".23444444433333444444444444554B5",
    "26344444444444444444444455555455",
    "23444444444445555555555555555455",
    "24444455555552222225555555554455",
    "2555522222222......2255555544454",
    ".2752................22555544454",
    "..22...................255544455",
    "........................25544555",
    ".........................2554555",
    "..........................254555",
    "...........................25455",
    "............................2555",
    ".............................255",
    "..............................22",
    "................................",
    "................................",
]

# Pose 3: Orb Charge / Maw Open — unified blazing solar/aether plasma core charging at center!
MANTA_CHARGE_LEFT = [
    "................................",
    "...................222..........",
    "..................2AA12.........",
    ".................2A33AA2........",
    "................2A3343AB2.......",
    "...............26334444B22......",
    ".........2222.263444445522222222",
    "......22266162634444455428811111",
    "...22266113333344445554281111111",
    ".2261113333344444552281281111111",
    "26133333444444455528998281111111",
    "23334444444455555528892288111111",
    "23444433334445555552224498881111",
    "24444366663444455554444429988881",
    "2444361AA16344444444444442299999",
    ".24436A88A6344444444444444422222",
    ".254436666344444444444444444B554",
    "..25444334444444444444445554B554",
    "...25544444444444444455555545544",
    "....2755444444444455555555545544",
    ".....275554444455555555555445544",
    "......22755555555222255555445455",
    "........227755522....22554445455",
    "..........22222........254445555",
    "........................25455555",
    ".........................2545555",
    "..........................255555",
    "...........................25555",
    "............................2555",
    ".............................255",
    "..............................22",
    "................................",
]

# Pose 4: Cloud-Armored Shell — sculpted dorsal cloud-chitin armor carapace & crest!
MANTA_ARMORED_LEFT = [
    "................................",
    "......................222.......",
    ".....................2AA12......",
    "....................2A33AA2.....",
    "...................2A3343AB2....",
    "..................26334444B22222",
    "............2222.26344444452CC1C",
    "........22226616263444444552CCC1",
    "....22226611333633444445544CCCDD",
    "..2261113333333344444552281CCDDD",
    ".26133333444444444555528998CDDDD",
    "2613344444444445555555288922DDDE",
    "2334444433334444555555222242DEEA",
    "2344443666663444455554444442FEAB",
    "244443CC11AA634444454444442CCCAB",
    ".2444CCCDDCC63444444444442CC11CB",
    ".2544CDDDEEC3444444444442CCDDDDB",
    "..254CEEFFF24444444444442DDEEEFB",
    "...25522222444444444445522222FFB",
    "....2755444444444445555555544554",
    ".....275554444445555555555554555",
    "......22755555555522225555554555",
    "........2277555522....2255544545",
    "..........222772........25544545",
    ".............22..........2544555",
    "..........................254555",
    "...........................25555",
    "............................2555",
    ".............................255",
    "..............................22",
    "................................",
    "................................",
]

# Pose 5: Staggered / Exposed Core — slumped wings, dazed eyes, blazing faceted diamond core!
MANTA_STAGGERED_LEFT = [
    "................................",
    "................................",
    "......................222.......",
    ".....................2AB2.......",
    "....................2A34B2......",
    "...................2A3444B2.....",
    "..................26344445222222",
    ".............2222.234444552AA11A",
    "..........22266162344455442A3333",
    "........226113333344452224422222",
    "......22613334444445528282428111",
    ".....261334444445555522822488111",
    "....2633444433344455528282481111",
    "...26344443666634445552224488111",
    "..263444361AAAA16344444444288811",
    ".26344436A8888A63444444442988881",
    ".2344444366666634444444429998888",
    "26344444443333444444444299999888",
    "23444444444444444444455299999988",
    "24444445555544444455555522999998",
    "25445522222255555522555554229999",
    ".2752.......227722..225554452222",
    "..22..........22.......255445455",
    "........................25445555",
    ".........................2545555",
    "..........................255555",
    "...........................25555",
    "............................2555",
    ".............................255",
    "..............................22",
    "................................",
    "................................",
]

# Pose 6: Hurt / Recoil — curled wings flaring back + cracked flashing core
MANTA_HURT_LEFT = [
    "................................",
    "......................222.......",
    ".....................21A12......",
    "....................2133AA2.....",
    "...............222.263344B2.....",
    "...........222261626344445222222",
    ".......22226111333344444552AA11A",
    "....22266133334444444555442A3333",
    "..226113334444444555222244222222",
    ".2613334444444555552218124281111",
    "26334444333444455552189812481111",
    "23444436666344445552221224488111",
    "263444361AA634444554444444288811",
    "23444436A88A63444444444442988898",
    "24444443666634444444444429998999",
    ".2544444333344444444444299999998",
    "..255444444444444444455529999888",
    "...27554444444444455555552299922",
    "....2275554444555555555544522222",
    "......22755555222255555444545544",
    "........227722....22554445554554",
    "..........22........225544454555",
    ".......................254455555",
    "........................25455555",
    ".........................2545555",
    "..........................255555",
    "...........................25555",
    "............................2555",
    ".............................255",
    "..............................22",
    "................................",
    "................................",
]

# Pose 7: Dive-Spin / High-Speed Spearhead Swoop
MANTA_SWOOP_LEFT = [
    "................................",
    "......................222.......",
    ".....................2AA12......",
    "....................2A33AA2.....",
    "...................2A3343AB2....",
    "..................26334444B22222",
    ".................26344444452AA12",
    "................263444444552A333",
    "...............26344445554423444",
    "..............263444552281444444",
    "............2263444552899824444A",
    "..........22613444555288924444AC",
    "........2261334444555522244444AD",
    "......22613344333445554444444A8D",
    "....2261334436666344444444444A88",
    "...26133444361AA1634444444444A89",
    "..26134444436A8886344444444444B9",
    ".26334444444366663444444444554B5",
    "26344444444443333444444455555455",
    "23444445555444444444555555555455",
    "24445552222555555522555555554455",
    ".275222....2277722..225555544454",
    "..22..................2555544454",
    ".......................255444555",
    "........................25445555",
    ".........................2545555",
    "..........................255555",
    "...........................25555",
    "............................2555",
    ".............................255",
    "..............................22",
    "................................",
]

# =============================================================================
# 16x16 Props: Arrghus/Helmasaur-style Cloud Armor Puffs, Orbs, Sanctuary Cloud
# =============================================================================

# Cell 32: Cloud Armor Puff A — scalloped 3-lobed Arrghus/MC cumulus sphere
PUFF_A_16 = [
    ".....222222.....",
    "...22CC11CC22...",
    "..2CC111111CC2..",
    ".2CC111111CCCD2.",
    ".2C111CC11CCDD2.",
    "22CC1CCCCCCCDBD2",
    "2CC11CCCDDCCDDD2",
    "2CCCCCCDDDDDDDE2",
    "2CCDDCDDDDDDDDE2",
    "2CDDDDDEEDDDDEE2",
    "2EDDDDDDDEEEEEF2",
    ".2EEDDDDEEEEEF2.",
    ".22EEEFFFFFF22..",
    "...222222222....",
    "................",
    "................",
]

# Cell 33: Cloud Armor Puff B — continuous rounded cumulus puff variant
PUFF_B_16 = [
    "....22222222....",
    "..22CC11111C22..",
    ".2CC1111CC111C2.",
    ".2C1111CCCC11CD2",
    "2CC111CCCCCCCBD2",
    "2CCCCCC11CCCDDD2",
    "2CCDDCCCCCCDDDD2",
    "2CDDDDCCCCDDDDE2",
    "2CDDDDDDDDDDEEE2",
    "2EEDDDDDDDEEEEE2",
    ".2EEEDDDDEEEEE2.",
    "..22EEEFFFFFF22.",
    "....222222222...",
    "................",
    "................",
    "................",
]

# Cell 34: Pulled / Suctioned Cloud Puff — elongated billowing tuft under Gust Jar pull
PUFF_PULLED_16 = [
    "......222222....",
    "....22CC11CC22..",
    "..22CC11111CCC2.",
    ".2CC11111CCCDD2.",
    "2CC11CC1CCDDDD2.",
    "2CCCCCCCDDDDDE2.",
    "2CCDDDDDDDDEEE2.",
    ".22EDDDDDDEEF2..",
    "..22EEDDDDEEF2..",
    "....22EEDEEF2...",
    ".....22EEEF22...",
    ".......2222.....",
    "....222.........",
    "..2CC1C2........",
    "..2DDD2.........",
    "...222..........",
]

# Cell 35: Solar / Aether Energy Orb A — rich radial plasma glow (1 -> 6 -> 8 -> 9)
ORB_A_16 = [
    "....6......6....",
    "...68.2222.86...",
    "....22866822....",
    "...2861111682...",
    "..286111111682..",
    ".28611111111682.",
    ".28611111111682.",
    "6288611111168826",
    ".29886111168892.",
    ".29988866888992.",
    "..299888888992..",
    "...2999889992...",
    "....22999922....",
    "...68......86...",
    "....6......6....",
    "................",
]

# Cell 36: Reflected Overcharged Energy Orb B — supercharged 4-point star flare
ORB_REFLECTED_16 = [
    ".......11.......",
    ".......88.......",
    "...6..8118..6...",
    "..68.281182.86..",
    "...2281111822...",
    "..288111111882..",
    "1181111111111811",
    "1181111111111811",
    "..288111111882..",
    "...2289119822...",
    "..68.298892.86..",
    "...6..9889..6...",
    ".......88.......",
    ".......11.......",
    "................",
    "................",
]

# Cell 37: Wing-Draft Gale Swirl — crisp spiral air-draft eddy
WING_DRAFT_16 = [
    ".....222222.....",
    "...22CC11CC22...",
    "..2C11166111C2..",
    ".2C1662222661C2.",
    "2C1622....2261C2",
    "2C162..11..261C2",
    "2D62..1661..26D2",
    "2D62..6116..26D2",
    ".2E62..22..26E2.",
    "..2E622..226E2..",
    "...22E6666E22...",
    ".....222222.....",
    "................",
    "................",
    "................",
    "................",
]

# Sanctuary Cloud (Victory golden-haloed cloud pad, H-mirrored 64x32 from Cells 38..41!)
# Cell 38 (Left Top) & Cell 39 (Center-Left Top) -> mirrored to 64x16 top half
SANCTUARY_TOP_LEFT = [
    "................",
    "..........222222",
    "........22CC1111",
    "......22CC111111",
    "....22CC11111111",
    "...2CC1111111111",
    "..2C111111111111",
    ".2C1111CC1111111",
    ".2C11CCCCCC11111",
    "2CC1CCCCCCCCCC11",
    "2CCCCCCCCCCCCCCC",
    "2CCDDCCCCCCCCCCC",
    "2CDDDDCCCCCCCDDD",
    "2CDDDDDDDDDDDDDD",
    "2EDDDDDDDDDDDDDD",
    ".2EEDDDDDDDDDDDD",
]
SANCTUARY_TOP_CENTER = [
    "......2222222222",
    "....22CC11111111",
    "..22CC1111111111",
    "11CC111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "1111111111111111",
    "CCCCCCCCCCCCCCCC",
    "CCCCCCCCCCCCCCCC",
    "DDDDCCCCCCCCCCCC",
    "DDDDDDDDDDDDDDDD",
    "DDDDDDDDDDDDDDDD",
    "DDDDDDDDDDDDDDDD",
]
SANCTUARY_BOT_LEFT = [
    "..22EEEDDDDDDDDD",
    "....22EEEEDDDDDD",
    "......222EEEEEEF",
    ".........22222FF",
    ".............222",
    "................",
    "................",
    "................",
    "................",
    "................",
    "................",
    "................",
    "................",
    "................",
    "................",
    "................",
]
SANCTUARY_BOT_CENTER = [
    "DDDDDDDDDDDDDDDD",
    "DDDDDDDDEEEEDDDD",
    "EEEEEEEEEEEEFFFF",
    "FFFFFFFFFFFFFFFF",
    "2222FFFFFFFF2222",
    "....22222222....",
    "................",
    "................",
    "................",
    "................",
    "................",
    "................",
    "................",
    "................",
    "................",
    "................",
]

# Cell 42: Trailing Manta Tail Spine / Whip (16x16)
TAIL_SPINE_16 = [
    "......2222......",
    ".....2A33A2.....",
    ".....2A44A2.....",
    "......2552......",
    "......2442......",
    "......2552......",
    ".......252......",
    ".......242......",
    "......2552......",
    ".....253352.....",
    "....253..352....",
    "...256....652...",
    "..252......252..",
    "..22........22..",
    "................",
    "................",
]

# Cell 43: Blowout Shattered Marble Chunk (16x16)
MARBLE_DEBRIS_16 = [
    "....222222......",
    "..22CC11CC22....",
    ".2CC11AA11CD2...",
    "2CC1AAAAAAADD2..",
    "2CCAAAAABBBDD2..",
    "2CDAAABBBBBDE2..",
    "2CDDDDBBBBBEE2..",
    ".2CDDDDDDEEEE2..",
    ".2EDDDDDEEEEF2..",
    "..2EEEDEEEFF2...",
    "...22FFFFF22....",
    ".....22222......",
    "................",
    "................",
    "................",
    "................",
]

# Cell 44: Abyssal Blast Burst Flash (16x16)
ABYSS_BLAST_16 = [
    ".......1........",
    "...8...1...8....",
    "....8..8..8.....",
    ".8...81118...8..",
    "..8..11111..8...",
    "...811111118....",
    "....1111111.....",
    "118111111111811.",
    "....1111111.....",
    "...811111118....",
    "..8..11111..8...",
    ".8...91119...8..",
    "....9..8..9.....",
    "...9...1...9....",
    ".......1........",
    "................",
]

MANTA_POSES: tuple[tuple[str, list[str]], ...] = (
    ("glide", MANTA_GLIDE_LEFT),
    ("flap_up", MANTA_FLAP_UP_LEFT),
    ("flap_down", MANTA_FLAP_DOWN_LEFT),
    ("charge", MANTA_CHARGE_LEFT),
    ("armored", MANTA_ARMORED_LEFT),
    ("staggered", MANTA_STAGGERED_LEFT),
    ("hurt", MANTA_HURT_LEFT),
    ("swoop", MANTA_SWOOP_LEFT),
)

PROPS_16: tuple[tuple[int, str, list[str]], ...] = (
    (32, "puff_a", PUFF_A_16),
    (33, "puff_b", PUFF_B_16),
    (34, "puff_pulled", PUFF_PULLED_16),
    (35, "orb_a", ORB_A_16),
    (36, "orb_reflected", ORB_REFLECTED_16),
    (37, "wing_draft", WING_DRAFT_16),
    (38, "sanctuary_tl", SANCTUARY_TOP_LEFT),
    (39, "sanctuary_tc", SANCTUARY_TOP_CENTER),
    (40, "sanctuary_bl", SANCTUARY_BOT_LEFT),
    (41, "sanctuary_bc", SANCTUARY_BOT_CENTER),
    (42, "tail_spine", TAIL_SPINE_16),
    (43, "marble_debris", MARBLE_DEBRIS_16),
    (44, "abyss_blast", ABYSS_BLAST_16),
)


def cell_chr(cell: int) -> int:
    return (cell % 8) * 2 + (cell // 8) * 0x20


def build_sheet_grid() -> kit.Grid:
    grid = kit.new_grid(SHEET_W, SHEET_H, 0)

    def blit(src: kit.Grid, dx: int, dy: int) -> None:
        for y, row in enumerate(src):
            grid[dy + y][dx : dx + len(row)] = row

    for idx, (name, rows) in enumerate(MANTA_POSES):
        pose_grid = parse_hex_grid(rows, 32, 32, f"pose:{name}")
        block_x = (idx % 4) * 32
        block_y = (idx // 4) * 32
        blit(pose_grid, block_x, block_y)

    for cell, name, rows in PROPS_16:
        prop_grid = parse_hex_grid(rows, 16, 16, f"prop:{name}")
        cx = (cell % 8) * 16
        cy = (cell // 8) * 16
        blit(prop_grid, cx, cy)

    return grid


def grid_to_4bpp(grid: kit.Grid) -> bytes:
    """Encode 128x128 sheet in SNES 16x16 hardware-CHR row order (8x8 tiles across 16x16 rows)."""
    out = bytearray()
    for ty in range(SHEET_H // 8):
        for tx in range(SHEET_W // 8):
            out.extend(kit.encode_tile_4bpp(grid, tx * 8, ty * 8))
    assert len(out) == SHEET_BYTES
    return bytes(out)


def bpp4_to_grid(data: bytes) -> kit.Grid:
    if len(data) != SHEET_BYTES:
        raise ValueError(f"Expected {SHEET_BYTES} B 4bpp sheet, got {len(data)}")
    grid = kit.new_grid(SHEET_W, SHEET_H, 0)
    for t in range(len(data) // 32):
        tx = (t % 16) * 8
        ty = (t // 16) * 8
        tile = kit.decode_tile_4bpp(data, t * 32)
        for y in range(8):
            grid[ty + y][tx : tx + 8] = tile[y]
    return grid


def make_editable_png(grid: kit.Grid, pal_words: Sequence[int]) -> Image.Image:
    pal_rgb = kit.make_unique_strip_palette(pal_words, preferred_indices=range(1, 16))
    im = Image.new("P", (SHEET_W, SHEET_H + 8), 0)
    flat = [c for rgb in pal_rgb for c in rgb] + [0] * (256 - 16) * 3
    im.putpalette(flat)
    im.info["transparency"] = 0
    px = im.load()
    for y in range(SHEET_H):
        for x in range(SHEET_W):
            px[x, y] = grid[y][x]
    for y in range(SHEET_H, SHEET_H + 8):
        for x in range(SHEET_W):
            px[x, y] = x // 8
    return im


def read_editable_png(path: Path) -> kit.Grid:
    im = Image.open(path)
    im.load()
    if im.mode != "P" or im.size not in ((SHEET_W, SHEET_H), (SHEET_W, SHEET_H + 8)):
        raise ValueError(f"{path}: expected {SHEET_W}x{SHEET_H}[+8] indexed PNG")
    px = im.load()
    grid = kit.new_grid(SHEET_W, SHEET_H, 0)
    for y in range(SHEET_H):
        for x in range(SHEET_W):
            v = int(px[x, y])
            if not 0 <= v <= 15:
                raise ValueError(f"{path}: pixel ({x},{y}) = {v} > 15")
            grid[y][x] = v
    return grid


def assemble_manta_64x32(grid: kit.Grid, pose_idx: int, pal_words: Sequence[int]) -> Image.Image:
    """Assemble one 64x32 Manta using 8 OAM 16x16 cells (left 32x32 + H-flipped right 32x32)."""
    pal_rgb = kit.palette_words_to_rgb(pal_words)
    bx = (pose_idx % 4) * 32
    by = (pose_idx // 4) * 32
    out = Image.new("RGBA", (64, 32), (0, 0, 0, 0))
    px = out.load()
    for y in range(32):
        for x in range(32):
            v = grid[by + y][bx + x]
            if v != 0:
                c = pal_rgb[v] + (255,)
                px[x, y] = c
                px[63 - x, y] = c
    return out


def render_cell_16(grid: kit.Grid, cell: int, pal_words: Sequence[int]) -> Image.Image:
    pal_rgb = kit.palette_words_to_rgb(pal_words)
    cx = (cell % 8) * 16
    cy = (cell // 8) * 16
    out = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    px = out.load()
    for y in range(16):
        for x in range(16):
            v = grid[cy + y][cx + x]
            if v != 0:
                px[x, y] = pal_rgb[v] + (255,)
    return out


def assemble_sanctuary_cloud_64x32(grid: kit.Grid, pal_words: Sequence[int]) -> Image.Image:
    pal_rgb = kit.palette_words_to_rgb(pal_words)
    out = Image.new("RGBA", (64, 32), (0, 0, 0, 0))
    px = out.load()
    blocks = (
        (38, 0, 0),
        (39, 16, 0),
        (40, 0, 16),
        (41, 16, 16),
    )
    for cell, ox, oy in blocks:
        cx = (cell % 8) * 16
        cy = (cell // 8) * 16
        for y in range(16):
            for x in range(16):
                v = grid[cy + y][cx + x]
                if v != 0:
                    c = pal_rgb[v] + (255,)
                    px[ox + x, oy + y] = c
                    px[63 - (ox + x), oy + y] = c
    return out


def render_skyroom_backdrop(w: int = 256, h: int = 224) -> Image.Image:
    """Render pixel-exact SkyRoom_Clouds backdrop from sky_room_sky_data.asm + sky_slot4_clouds_EB.png."""
    eb = Image.open(ROOT / "Data/graphics/editable/aether_spire/sky_slot4_clouds_EB.png")
    eb_px = eb.load()
    sky_cols = [
        (0, 0, 0),
        kit.bgr555_to_rgb(0x7EAF),
        kit.bgr555_to_rgb(0x7FD3),
        kit.bgr555_to_rgb(0x7FF7),
    ]
    txt = (ROOT / "Dungeons/sky_room_sky_data.asm").read_text()
    cells = {
        int(m.group(1), 16): int(m.group(2), 16)
        for m in re.finditer(r"dw \$([0-9A-F]{4}) : db \$([0-9A-F]{2})", txt)
    }
    tilemap = Image.new("RGB", (256, 256), sky_cols[1])
    bpx = tilemap.load()
    for ty in range(32):
        for tx in range(32):
            v = cells.get(ty * 128 + tx * 2, 0)
            tid, hf, vf = v & 0x3F, bool(v & 0x40), bool(v & 0x80)
            stx, sty = (tid & 0x0F) * 8, (tid >> 4) * 8
            for py in range(8):
                for px in range(8):
                    idx = eb_px[stx + (7 - px if hf else px), sty + (7 - py if vf else py)]
                    if 0 < idx < len(sky_cols):
                        bpx[tx * 8 + px, ty * 8 + py] = sky_cols[idx]
    out = Image.new("RGB", (w, h))
    for y0 in range(0, h, 256):
        for x0 in range(0, w, 256):
            out.paste(tilemap, (x0, y0))
    return out.crop((0, 0, w, h))


def render_mc_link_pose(pose: str = "down_idle") -> Image.Image:
    """Decode standing Minish Cap Link (SP-7 Green Mail) + Mirror Shield from Data/graphics/link/mc_link_sheet.4bpp."""
    raw = (ROOT / "Data/graphics/link/mc_link_sheet.4bpp").read_bytes()
    pal = kit.palette_words_to_rgb(kit.BUILTIN_PALETTES_BGR555["sp7_green_mail"])

    def get_cell(row: int, col: int) -> Image.Image:
        im = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
        px = im.load()
        base_tile = row * 16 + col * 2
        for ty_sub in range(2):
            for tx_sub in range(2):
                t_idx = base_tile + ty_sub * 16 + tx_sub
                g = kit.decode_tile_4bpp(raw, t_idx * 32)
                for y in range(8):
                    for x in range(8):
                        v = g[y][x]
                        if v != 0:
                            px[tx_sub * 8 + x, ty_sub * 8 + y] = pal[v] + (255,)
        return im

    # Wait: mc_link_sheet.4bpp is row-major 8 cells per row (16 tiles wide = 128px):
    # Row 0 (y=0..15): heads; Row 2 (y=32..47) or Row 1 (y=16..31): bodies!
    # Let's check exact cells: col 1 = Down head (row 0, col 1 -> tile 2,3 / 18,19);
    # col 3 = Down body (row 1 = tiles 32..63 -> col 3 = tile 38,39 / 54,55)
    canvas = Image.new("RGBA", (24, 28), (0, 0, 0, 0))
    # Shadow ellipse beneath Link
    sh = Image.new("RGBA", (16, 8), (0, 0, 0, 0))
    sh_d = ImageDraw.Draw(sh)
    sh_d.ellipse([2, 2, 13, 6], fill=(24, 32, 64, 150))
    canvas.alpha_composite(sh, (4, 19))

    head = get_cell(0, 1)  # Down facing MC Link head (tiles 2,3 + 18,19)
    body = get_cell(2, 3)  # Down idle MC Link body (row 1 in 16px = tile row 2, col 3)
    if pose == "right":
        head = get_cell(0, 0).transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        body = get_cell(2, 0).transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    canvas.alpha_composite(body, (4, 10))
    canvas.alpha_composite(head, (4, 2))
    return canvas


def draw_marble_deck_patch(canvas: Image.Image, x0: int, y0: int, w_px: int, h_px: int) -> None:
    """Draw a clean d8_spire_marble floating deck (floor1=13 flagstones + dark slate cliff rim)."""
    d = ImageDraw.Draw(canvas)
    # Dark outer drop-lip (cliff wall underside + crenellated pit rim matching w5_0093_updraft_flight.png)
    d.rectangle([x0, y0, x0 + w_px - 1, y0 + h_px - 1], fill=(56, 62, 82))
    d.rectangle([x0 + 2, y0 + 2, x0 + w_px - 3, y0 + h_px - 9], fill=(240, 242, 248))
    # 16x16 ivory marble flagstones
    for ty in range(y0 + 2, y0 + h_px - 10, 16):
        for tx in range(x0 + 2, x0 + w_px - 3, 16):
            tw = min(16, x0 + w_px - 2 - tx)
            th = min(16, y0 + h_px - 10 - ty)
            d.rectangle([tx, ty, tx + tw - 1, ty + th - 1], outline=(216, 222, 234))
            if tw >= 12 and th >= 12:
                d.rectangle([tx + 3, ty + 3, tx + tw - 4, ty + th - 4], outline=(230, 235, 244))
    # Crisp marble top bevel & bottom cliff overhang teeth
    d.line([(x0 + 1, y0 + 1), (x0 + w_px - 2, y0 + 1)], fill=(255, 255, 255))
    for cx in range(x0 + 2, x0 + w_px - 4, 4):
        d.rectangle([cx, y0 + h_px - 8, cx + 2, y0 + h_px - 3], fill=(96, 104, 128))
        d.point((cx + 1, y0 + h_px - 7), fill=(168, 176, 198))


def render_concept_sheets(grid: kit.Grid, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)

    # --- 1x SNES Native Scene (256x224) ---
    scene_1x = render_skyroom_backdrop(256, 224).convert("RGBA")
    # Two shattered marble floating decks over SkyRoom clouds
    draw_marble_deck_patch(scene_1x, 12, 146, 98, 66)
    draw_marble_deck_patch(scene_1x, 146, 146, 98, 66)

    link_im = render_mc_link_pose("down_idle")
    scene_1x.alpha_composite(link_im, (48, 160))

    # Solar Gold Manta (SP-6, Armored/Flap) on Left Sky w/ 4 orbiting 16x16 Cloud Armor puffs + Solar Orb
    solar_manta = assemble_manta_64x32(grid, 4, SOLAR_GOLD_BGR555)
    puff_sa = render_cell_16(grid, 32, SOLAR_GOLD_BGR555)
    puff_sb = render_cell_16(grid, 33, SOLAR_GOLD_BGR555)
    orb_s = render_cell_16(grid, 35, SOLAR_GOLD_BGR555)
    sh_m = Image.new("RGBA", (44, 12), (0, 0, 0, 0))
    ImageDraw.Draw(sh_m).ellipse([0, 0, 43, 11], fill=(24, 32, 64, 110))

    scene_1x.alpha_composite(sh_m, (38, 152))
    scene_1x.alpha_composite(puff_sb, (20, 42))
    scene_1x.alpha_composite(puff_sb, (84, 42))
    scene_1x.alpha_composite(solar_manta, (28, 52))
    scene_1x.alpha_composite(puff_sa, (24, 72))
    scene_1x.alpha_composite(puff_sa, (80, 72))
    scene_1x.alpha_composite(orb_s, (52, 108))

    # Gale Azure Manta (SP-3, Staggered/Exposed Core) on Right Sky w/ pulled puff + reflected orb
    gale_manta = assemble_manta_64x32(grid, 5, GALE_AZURE_BGR555)
    puff_gp = render_cell_16(grid, 34, GALE_AZURE_BGR555)
    orb_gr = render_cell_16(grid, 36, GALE_AZURE_BGR555)
    swirl_g = render_cell_16(grid, 37, GALE_AZURE_BGR555)
    scene_1x.alpha_composite(sh_m, (172, 152))
    scene_1x.alpha_composite(swirl_g, (186, 122))
    scene_1x.alpha_composite(gale_manta, (162, 62))
    scene_1x.alpha_composite(puff_gp, (132, 76))
    scene_1x.alpha_composite(orb_gr, (112, 114))

    p_1x = out_dir / "twin_cloud_mantas_concept_1x.png"
    scene_1x.convert("RGB").save(p_1x)

    # --- 2x Crisp Concept Proof Board (Hardware Option A Lineup + 2x Scene) ---
    # Top half: 2x native scene (512x448) at left + 2x pose/palette/props matrix on right
    board_w, board_h = 840, 480
    board = Image.new("RGB", (board_w, board_h), (24, 32, 52))
    bd = ImageDraw.Draw(board)

    scene_2x = scene_1x.resize((512, 448), Image.NEAREST).convert("RGB")
    board.paste(scene_2x, (16, 16))
    bd.rectangle([15, 15, 528, 464], outline=(140, 176, 224))

    # Right side panel over real SkyRoom_Clouds tile patch (296x448)
    sky_panel = render_skyroom_backdrop(296, 448).convert("RGBA")
    # Row 1: Solar Gold Glide (0) & Staggered (5)
    sky_panel.alpha_composite(assemble_manta_64x32(grid, 0, SOLAR_GOLD_BGR555).resize((128, 64), Image.NEAREST), (12, 18))
    sky_panel.alpha_composite(assemble_manta_64x32(grid, 5, SOLAR_GOLD_BGR555).resize((128, 64), Image.NEAREST), (156, 18))
    # Row 2: Gale Azure Armored (4) & Charge (3)
    sky_panel.alpha_composite(assemble_manta_64x32(grid, 4, GALE_AZURE_BGR555).resize((128, 64), Image.NEAREST), (12, 102))
    sky_panel.alpha_composite(assemble_manta_64x32(grid, 3, GALE_AZURE_BGR555).resize((128, 64), Image.NEAREST), (156, 102))
    # Row 3: Wingbeat Up (1) & Down (2) beside MC Link 2x
    sky_panel.alpha_composite(assemble_manta_64x32(grid, 1, SOLAR_GOLD_BGR555).resize((128, 64), Image.NEAREST), (12, 186))
    sky_panel.alpha_composite(assemble_manta_64x32(grid, 2, GALE_AZURE_BGR555).resize((128, 64), Image.NEAREST), (156, 186))
    # Row 4: 16x16 Puffs, Orbs, Swirl, Sanctuary Cloud, MC Link at 2x
    props_row = [
        render_cell_16(grid, 32, SOLAR_GOLD_BGR555),
        render_cell_16(grid, 33, GALE_AZURE_BGR555),
        render_cell_16(grid, 34, GALE_AZURE_BGR555),
        render_cell_16(grid, 35, SOLAR_GOLD_BGR555),
        render_cell_16(grid, 36, GALE_AZURE_BGR555),
        render_cell_16(grid, 37, GALE_AZURE_BGR555),
        render_cell_16(grid, 42, SOLAR_GOLD_BGR555),
    ]
    for i, prop in enumerate(props_row):
        sky_panel.alpha_composite(prop.resize((32, 32), Image.NEAREST), (12 + i * 38, 272))
    # Sanctuary Cloud 2x + MC Link 2x standing on it
    sanc_cloud = assemble_sanctuary_cloud_64x32(grid, SOLAR_GOLD_BGR555).resize((128, 64), Image.NEAREST)
    sky_panel.alpha_composite(sanc_cloud, (24, 348))
    sky_panel.alpha_composite(link_im.resize((48, 56), Image.NEAREST), (64, 318))
    sky_panel.alpha_composite(link_im.resize((48, 56), Image.NEAREST), (196, 344))

    # Palette swatches at bottom of right panel (SP-6 Solar Gold & SP-3 Gale Azure)
    sp = ImageDraw.Draw(sky_panel)
    for row_idx, pal_w in enumerate((SOLAR_GOLD_BGR555, GALE_AZURE_BGR555)):
        ry = 416 + row_idx * 14
        for ci in range(1, 16):
            rgb = kit.bgr555_to_rgb(pal_w[ci])
            sp.rectangle([12 + (ci - 1) * 18, ry, 12 + (ci - 1) * 18 + 16, ry + 11], fill=rgb, outline=(24, 24, 40))

    board.paste(sky_panel.convert("RGB"), (536, 16))
    bd.rectangle([535, 15, 832, 464], outline=(140, 176, 224))

    p_2x = out_dir / "twin_cloud_mantas_concept_2x.png"
    board.save(p_2x)
    return p_1x, p_2x


def export_editable(grid: kit.Grid) -> None:
    EDIT_DIR.mkdir(parents=True, exist_ok=True)
    make_editable_png(grid, SOLAR_GOLD_BGR555).save(EDIT_PNG)
    EDIT_BIN.write_bytes(grid_to_4bpp(grid))
    EDIT_SOLAR_PAL.write_bytes(kit.encode_bgr555_pal(SOLAR_GOLD_BGR555))
    EDIT_GALE_PAL.write_bytes(kit.encode_bgr555_pal(GALE_AZURE_BGR555))


def emit_binaries(grid: kit.Grid) -> None:
    OUT_BIN.parent.mkdir(parents=True, exist_ok=True)
    OUT_BIN.write_bytes(grid_to_4bpp(grid))
    OUT_SOLAR_PAL.write_bytes(kit.encode_bgr555_pal(SOLAR_GOLD_BGR555))
    OUT_GALE_PAL.write_bytes(kit.encode_bgr555_pal(GALE_AZURE_BGR555))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--concept-out", type=Path, help="Directory to write 1x/2x SNES concept proof PNGs")
    parser.add_argument("--export-editable", action="store_true", help="Write Yaze-editable PNG/4bpp/pal assets")
    parser.add_argument("--from-png", nargs="?", const="__DEFAULT__", help="Round-trip load from editable PNG")
    parser.add_argument("--from-yaze-4bpp", nargs="?", const="__DEFAULT__", help="Round-trip load from Yaze 4bpp BIN")
    parser.add_argument("--emit-binaries", action="store_true", help="Emit compiled Sprites/Bosses/twin_cloud_mantas.{4bpp,pal}")
    parser.add_argument("--check", action="store_true", help="Verify built-in art & editable round-trip match byte-for-byte")
    args = parser.parse_args()

    if args.from_png:
        src = EDIT_PNG if args.from_png == "__DEFAULT__" else Path(args.from_png)
        grid = read_editable_png(src)
    elif args.from_yaze_4bpp:
        src = EDIT_BIN if args.from_yaze_4bpp == "__DEFAULT__" else Path(args.from_yaze_4bpp)
        grid = bpp4_to_grid(src.read_bytes())
    else:
        grid = build_sheet_grid()

    if args.export_editable:
        export_editable(grid)
        print(f"Exported editable assets to {EDIT_DIR}")

    if args.emit_binaries:
        emit_binaries(grid)
        print(f"Emitted {OUT_BIN} ({OUT_BIN.stat().st_size} B)")

    if args.concept_out:
        p1, p2 = render_concept_sheets(grid, args.concept_out)
        print(f"Rendered 1x: {p1}")
        print(f"Rendered 2x: {p2}")

    if args.check:
        raw = grid_to_4bpp(grid)
        assert len(raw) == SHEET_BYTES
        assert bpp4_to_grid(raw) == grid
        if EDIT_BIN.is_file():
            assert EDIT_BIN.read_bytes() == raw, "Editable 4bpp BIN mismatch; run --export-editable or --from-yaze-4bpp"
        if EDIT_PNG.is_file():
            assert grid_to_4bpp(read_editable_png(EDIT_PNG)) == raw, "Editable PNG mismatch"
        print("Twin Cloud Mantas art check PASS (8,192 B VRAM $5000-$5FFF, 2x15-color CGRAM rows)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
