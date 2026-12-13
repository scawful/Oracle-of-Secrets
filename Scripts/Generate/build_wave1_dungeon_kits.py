#!/usr/bin/env python3
"""Build Wave 1 Minish Cap 4-tile wall kits and un-clipped DFR1 door frames:
  - D2 Tail Palace (sync_style $90, Bank $60 $60D000..$60FFFF)
  - D4 Zora Temple (sync_style $85, Bank $6F $6FD000..$6FFFFF)

Design guarantees (Rules R1-R6):
  - Full 4-tile (32px) Minish Cap straight walls, seamless mitered 100..10F
    corners, 45-deg 009..014 diagonals, walkable inner lips (tile_type $00),
    and jumpable lower ledges (tile_type $28/$2A).
  - Un-clipped 6x4 / 4x6 DFR1 door frames + 10x6 Grandexit_S + 6x4 StairUp/Down
    + D2 27BE keyed-stair doorway:
      * West = [448, 80, 32, 48] (coping LEFT col 0, lock/opening RIGHT)
      * East = hflip(West) (coping RIGHT col 3, lock/opening LEFT)
      * North = [336, 128, 48, 32] (coping TOP row 0, lock/opening BELOW)
      * South = [432, 128, 48, 32] (upright inner lock TOP, coping BOTTOM)
      * Bigkey/Shutter inner locks/bars stay upright on South (never vflip'd).
      * Zero synthetic boxed black borders; natural floor bleed via $FFFF.
  - Monotonic Pal 2 LO == Pal 2 HI for doors across Slots 0/2/5, Pal 5 HI for
    upper walls, Pal 4 HI for lower ledges, and Pal 7 HI[5..6] dark MC void.
  - Zero private_row ($17..$1C full) and zero OOSG $DF..$FE sheet consumption.
  - Strict protection of floor_chars, nonwall_chars, trim chars ($142..$165),
    and $1B0..$1CF animated tiles.

Usage:
  python3 Scripts/Generate/build_wave1_dungeon_kits.py --preview /tmp/wave1_preview.png
  python3 Scripts/Generate/build_wave1_dungeon_kits.py --build --rom /path/to/base.sfc
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
REPO = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import build_d6_goron_kits as d6b  # noqa: E402
import gen_wall_profiles as gwp  # noqa: E402
import interiors_mc_common as imc  # noqa: E402
import lz2  # noqa: E402
import mc_dungeon_kit as mck  # noqa: E402
import mcgfx_object_catalog as mcgfx  # noqa: E402
import sheet_codec  # noqa: E402
import stage_wall_kit as swk  # noqa: E402
import sync_yaze_editable_art as ysync  # noqa: E402

WALL_PROFILES_JSON = REPO / "Dungeons/Data/wall_profiles/wall_profiles.json"
WALL_PROFILES_DIR = REPO / "Dungeons/Data/wall_profiles"
KITS_DIR = REPO / "Dungeons/Data/kits"
MC_KITS_DIR = REPO / "Dungeons/Data/mc_kits"
MANIFEST_PATH = REPO / "Data/graphics/yaze_editable_manifest.json"
DEFAULT_BASE_ROM = Path("/tmp/oos-mc4t-unported/base_168_f18b.sfc")

Tile8 = list[list[int]]
TileGrid = list[list[Tile8]]

# Verified RGB -> 1..7 quantization map for minish_dungeon_01.png walls/doors.
# Stone arch bevels ((144,152,160)->4, (168,168,192)->5, (208,192,184)->6) stay
# stepped below specular highlight 7 so door coping stays cohesive with walls.
MD01_WALL_RGB: dict[tuple[int, int, int], int] = {
    (0, 0, 0): 1,
    (8, 8, 40): 1,
    (16, 24, 64): 2,
    (48, 40, 24): 2,
    (32, 48, 104): 3,
    (40, 64, 128): 4,
    (104, 112, 80): 2,   # wall-base floor lip shadow (solid, zero black hole)
    (56, 104, 144): 5,
    (120, 176, 80): 5,   # mossy stone highlight (clean_moss maps -> 4)
    (128, 128, 168): 6,
    (144, 152, 160): 6,
    (168, 168, 192): 6,
    (208, 192, 184): 7,
    (240, 224, 208): 7,
    (248, 232, 232): 7,
    (248, 248, 248): 7,
}

MD01_DOOR_RGB: dict[tuple[int, int, int], int] = {
    **MD01_WALL_RGB,
    (112, 48, 32): 3,
    (120, 80, 0): 3,
    (128, 128, 168): 4,
    (144, 152, 160): 4,
    (168, 168, 192): 5,
    (176, 80, 56): 4,
    (184, 128, 24): 5,
    (224, 104, 72): 5,
    (192, 176, 200): 6,
    (192, 192, 168): 6,
    (208, 192, 184): 6,
    (232, 184, 32): 6,
    (248, 136, 88): 6,
    (248, 232, 40): 7,
    (208, 216, 232): 7,
    (240, 224, 208): 7,
    (232, 232, 208): 7,
    (248, 232, 232): 7,
    (247, 247, 247): 7,
    (248, 248, 248): 7,
}

# Slot-5 wall emblem tiles (03A/03B/076/077/081/082) are kept out of the DFR1
# pool so room wall medallions never corrupt. D4 leaves them vanilla; D2 redraws
# them in place as the triangle crest (see _build_wall_crest).
PRESERVED_TRIM_CHARS = frozenset({
    0x142, 0x143, 0x144, 0x145,
    0x152, 0x153, 0x154, 0x155,
    0x162, 0x163, 0x164, 0x165,
})

# Triangle crest for the D2 wall emblems (scawful's pick, 2026-11-30). Literal
# rows 5..20 of the 32x24 crest in ReferenceLibrary
# sources/documents-zelda/Graphics/zelda_3.png, crop (1480,872,2888,2720) then
# box (1152,704,1184,728). Left half only (the crest is H-symmetric). Digits are
# wall-ramp indices; the donor's red/orange fills map to 4/6. The donor's top
# band is dropped: the emblem's cap row is the wall's own cap tile.
# Cave rock rubble for bombable walls (scawful's pick A, 2026-12-01). Literal
# 16x10 cut of the in-game cave bombable wall in room $114 (z3ed dungeon-render,
# room pixels y305..314, left outline column dropped), shades mapped onto the
# wall ramp; '.' keeps the wall pixel under it, 1 is the dark outline.
SEALED_ROCKS = (
    "1111167761411461",
    "466447777416611.",
    "677743666167761.",
    "4776133311677741",
    "11111111.146641.",
    ".11117741.1111..",
    "177367771111411.",
    "47761661.1167741",
    "14411441.111661.",
    ".11..11..14111..",
)

D2_CREST_LEFT = (
    "7753211235555531",
    "7532333123333317",
    "5323333312222177",
    "3222222331111751",
    "3213777233217517",
    "3321355722175144",
    "3332135531751444",
    "3332212377516666",
    "3332321275555555",
    "2223321755711111",
    "3333217511571111",
    "2222175177157111",
    "1111751444415711",
    "2217514444441571",
    "2175166666666157",
    "2155555555555555",
)

# D2 pit rim chars (007/008/067/068/118..11B/FA2..FA5) -> upgraded to MC rims.
PIT_RIM_CHARS = frozenset({0x045, 0x055, 0x06A, 0x06B, 0x06C, 0x07A, 0x07B, 0x07C})


@dataclass(frozen=True)
class DungeonSpec:
    kit_id: str
    profile_id: int
    profile_name: str
    group_name: str
    inventory_id: str
    note: str
    label: str
    rooms: tuple[int, ...]
    base_blockset: int
    base_palette: int
    copy_offset: int
    sync_style: int
    stream_bank: int
    pattern_org: int
    pattern_end: int
    asm_prefix: str
    dfr_subdir: str
    dfr_json_name: str
    dfr_asm_name: str
    editable_asset_id: str
    slot_sources: dict[int, int]  # {slot: vanilla_sheet_id}
    clean_moss: bool
    theme_pits: bool
    floor_pal_idx: int  # 3 for D2 hex floor, 6 for D4 maroon floor
    pal_splices: list[dict[str, Any]]
    walls_ramp: list[str]
    doors_ramp: list[str]
    lower_ramp: list[str]
    nonwall_chars_by_slot: dict[int, frozenset[int]]
    extra_native_offsets: dict[str, str]
    # D4 door fixes (2026-11-29 kit review): solid dark passage openings with no
    # floor bleed, a Grandexit_S built from the kit's own South door + S wall,
    # and native chars blanked so they stop showing on the dark MC void.
    dark_passage: bool = False
    grandexit_style: str = "mdhc"  # "mdhc" | "south_door"
    blank_chars: tuple[int, ...] = ()
    # Wall bands wrap round convex corners (scawful, 2026-11-30: D2 outer
    # corners drew as flat boxes). D4 still uses the old layout.
    convex_corner_wrap: bool = False
    # Wall emblems 03A/03B/076/077/081/082 draw the triangle crest under the
    # wall's own cap line instead of the vanilla (Desert-derived) medallion.
    wall_crest: bool = False
    # Bombable walls (Sealed_*, also drawn by objects $FE7-$FEA) show the cave
    # rock rubble instead of the painted crack (scawful, 2026-12-01: pick A).
    sealed_rocks: bool = False
    # Inter-room stairs = the kit's own Passage_N frame around the vanilla stair
    # interiors (interiors_mc_common.vanilla_stair_words) instead of the md01 crops.
    vanilla_stairs: bool = False
    # "all": outer columns keep the room's wall; "corners": keep the kit's outer
    # door columns, room wall only in the two top corners.
    vanilla_stairs_outer: str = "all"


# Exact non-wall + floor + ceiling chars derived from full z3ed all-states traces
# across every room in D2 (16 rooms) and D4 (16 rooms).
D2_ROOMS = (
    0x00E, 0x01E, 0x02E, 0x03E, 0x03F, 0x04E, 0x04F, 0x05E,
    0x05F, 0x06E, 0x06F, 0x07E, 0x07F, 0x08E, 0x08F, 0x0DE,
)
D4_ROOMS = (
    0x006, 0x016, 0x018, 0x025, 0x026, 0x027, 0x028, 0x034,
    0x035, 0x036, 0x037, 0x038, 0x044, 0x045, 0x046, 0x10B,
)

# Color-theory grounded ramps (Pal 5 HI walls, Pal 4 HI lower ledges,
# Pal 2 LO==HI doors/rails/blocks, Pal 7 HI[5..6] dark void).
D2_WALLS_RAMP = ["$0C40", "$1880", "$2500", "$3180", "$3E05", "$4A6C", "$5AF1"]
# Doors, rails and blocks share the wall teal (scawful, 2026-11-30).
D2_DOORS_RAMP = list(D2_WALLS_RAMP)
D2_LOWER_RAMP = ["$0C62", "$18E5", "$2549", "$31AD", "$3A11", "$4674", "$52D8"]
D2_CEIL_FLOOR = ["$0C40", "$1880", "$2500", "$3180", "$3E05", "$0842", "$0842"]

D4_WALLS_RAMP = ["$1040", "$1CA0", "$2920", "$31A4", "$3E2A", "$4EAF", "$5B34"]
# D4 doors keep the room's own palette $0A row 2 (master teal/stone door ramp):
# the coral ramp clashed with the teal Zora walls (scawful, 2026-11-29).
D4_DOORS_RAMP = ["$0CA5", "$28A7", "$396A", "$460C", "$528E", "$5AF3", "$6B56"]
D4_LOWER_RAMP = ["$0821", "$1461", "$20A2", "$2D03", "$3566", "$41C8", "$460C"]
D4_CEIL_DARK  = ["$1040", "$1CA0", "$2920", "$31A4", "$3E2A", "$0842", "$0842"]

WAVE1_SPECS: tuple[DungeonSpec, ...] = (
    DungeonSpec(
        kit_id="d2_tail_palace",
        convex_corner_wrap=True,
        wall_crest=True,
        sealed_rocks=True,
        profile_id=21,
        profile_name="d2_tail_palace",
        group_name="d2_tail",
        inventory_id="D2A",
        note="D2 Tail Palace — MC Lilystone Teal 4-Tile Walls, Copper-Bronze Doors & Grand Exit",
        label="D2 Tail Palace — MC Lilystone Teal 4-Tile Walls & Doors (Pal 5/2 HI)",
        rooms=D2_ROOMS,
        base_blockset=0x05,
        base_palette=0x0C,
        copy_offset=0x0438,
        sync_style=0x90,
        stream_bank=0x60,
        pattern_org=0x60F300,
        pattern_end=0x610000,
        asm_prefix="Oracle_D2Tail",
        dfr_subdir="d2_tail_palace",
        dfr_json_name="d2_tail_door_frames.json",
        dfr_asm_name="d2_tail_door_patterns.asm",
        editable_asset_id="d2_tail_palace",
        slot_sources={0: 0x61, 1: 0x01, 2: 0x10, 3: 0x09, 5: 0x20},
        clean_moss=False,
        theme_pits=True,
        floor_pal_idx=3,
        pal_splices=[
            {"first": 0,  "words": D2_DOORS_RAMP},  # Pal 2 LO == HI
            {"first": 8,  "words": D2_DOORS_RAMP},
            {"first": 38, "words": D2_LOWER_RAMP},  # Pal 4 HI lower ledges + 0E0 trim
            {"first": 53, "words": D2_WALLS_RAMP},  # Pal 5 HI upper walls/corners/diags
            {"first": 83, "words": D2_CEIL_FLOOR},  # Pal 7 HI pit rims + dark MC ceiling
        ],
        walls_ramp=D2_WALLS_RAMP,
        doors_ramp=D2_DOORS_RAMP,
        lower_ramp=D2_LOWER_RAMP,
        nonwall_chars_by_slot={
            0: frozenset({0x008, 0x00D, 0x015, 0x018, 0x019, 0x01A, 0x02E, 0x02F, 0x03E, 0x03F}),
            1: frozenset({
                0x04C, 0x04D, 0x04E, 0x04F, 0x05D, 0x05E, 0x05F, 0x064, 0x066,
                0x06D, 0x06E, 0x06F, 0x07D, 0x07E, 0x07F,
            }) | PIT_RIM_CHARS,
            2: frozenset({
                0x08C, 0x08D, 0x08E, 0x08F, 0x090, 0x091, 0x092, 0x093, 0x096, 0x097,
                0x098, 0x099, 0x09D, 0x0A2, 0x0A3, 0x0A4, 0x0A5, 0x0B5, 0x0B7, 0x0B8,
                0x0B9, 0x0BC, 0x0BD, 0x0BE, 0x0BF,
            }),
            3: frozenset({
                # 0x0C0 = Grandexit_S (0x0A) carpet row 1; 0x0E5/0x0F2/0x0F4 = 0x05D balustrade
                0x0C0, 0x0C1, 0x0C6, 0x0C8, 0x0C9, 0x0CC, 0x0CD, 0x0D0, 0x0D2, 0x0D3, 0x0D8,
                0x0D9, 0x0DC, 0x0DD, 0x0E0, 0x0E1, 0x0E2, 0x0E3, 0x0E4, 0x0E5, 0x0E6, 0x0E7,
                0x0EB, 0x0EC, 0x0ED, 0x0EE, 0x0EF, 0x0F0, 0x0F1, 0x0F2, 0x0F3, 0x0F4, 0x0F6, 0x0F7,
                0x0FB, 0x0FC, 0x0FD, 0x0FE, 0x0FF,
            }),
            5: frozenset({
                # 0x173 = raised railing/platform ledge (0x034/0x071)
                0x140, 0x141, 0x14A, 0x14B, 0x14E, 0x150, 0x151, 0x15A, 0x15B, 0x15E,
                0x160, 0x161, 0x16A, 0x16B, 0x16E, 0x170, 0x171, 0x172, 0x173, 0x17A, 0x17B,
            }) | PRESERVED_TRIM_CHARS,
        },
        # Closed key stairs draw the key door (vanilla obj27BE == obj278E).
        extra_native_offsets={"27BE": "Key_N"},
        vanilla_stairs=True,
    ),
    DungeonSpec(
        kit_id="zora_dark_v10",
        convex_corner_wrap=True,  # same fix as D2 fd1925d9b; words patched in place 2026-12-02
        profile_id=10,
        profile_name="d4_zora_dark",
        group_name="d4_zora",
        inventory_id="D4A",
        note="D4 Zora Temple — MC Cascade Jade 4-Tile Walls, Teal-Stone Doors & Grand Exit",
        label="D4 Zora Temple — MC Cascade Jade 4-Tile Walls & Doors (Pal 5/2 HI)",
        rooms=D4_ROOMS,
        base_blockset=0x01,
        base_palette=0x0A,
        copy_offset=0x0384,
        sync_style=0x85,
        stream_bank=0x6F,
        pattern_org=0x6FF300,
        pattern_end=0x700000,
        asm_prefix="Oracle_D4Zora",
        dfr_subdir="d4_zora_temple",
        dfr_json_name="d4_zora_door_frames.json",
        dfr_asm_name="d4_zora_door_patterns.asm",
        editable_asset_id="d4_zora_temple",
        slot_sources={0: 0x0A, 1: 0x01, 2: 0x15, 3: 0x08, 5: 0x22},
        clean_moss=True,
        theme_pits=False,
        floor_pal_idx=6,
        pal_splices=[
            {"first": 0,  "words": D4_DOORS_RAMP},  # Pal 2 LO == HI
            {"first": 8,  "words": D4_DOORS_RAMP},
            {"first": 38, "words": D4_LOWER_RAMP},  # Pal 4 HI lower ledges + 0E0/112
            {"first": 53, "words": D4_WALLS_RAMP},  # Pal 5 HI upper walls/corners/diags
            {"first": 83, "words": D4_CEIL_DARK},   # Pal 7 HI diag edges + dark MC ceiling
        ],
        walls_ramp=D4_WALLS_RAMP,
        doors_ramp=D4_DOORS_RAMP,
        lower_ramp=D4_LOWER_RAMP,
        vanilla_stairs=True,
        vanilla_stairs_outer="corners",
        nonwall_chars_by_slot={
            0: frozenset({0x000, 0x008, 0x014, 0x015, 0x018, 0x019, 0x01A, 0x02E, 0x02F, 0x03E, 0x03F}),
            1: frozenset({
                0x043, 0x046, 0x047, 0x048, 0x04D, 0x04E, 0x050, 0x051, 0x053, 0x054,
                0x057, 0x058, 0x05D, 0x05E, 0x060, 0x061, 0x068, 0x069, 0x06D, 0x06E,
                0x070, 0x071, 0x07D, 0x07E,
            }),
            2: frozenset({0x092, 0x093, 0x098, 0x099, 0x09D, 0x0A4, 0x0A5, 0x0AC, 0x0AE, 0x0AF, 0x0B8, 0x0B9}),
            3: frozenset({
                # 0x0C0 = Grandexit_S (0x0A) carpet row 1; 0x0E5/0x0F2/0x0F4 = 0x05D balustrade
                0x0C0, 0x0C6, 0x0CA, 0x0CB, 0x0CC, 0x0CD, 0x0CE, 0x0CF, 0x0D0, 0x0DA, 0x0DB,
                0x0DC, 0x0DD, 0x0DE, 0x0DF, 0x0E0, 0x0E1, 0x0E2, 0x0E3, 0x0E4, 0x0E5, 0x0E9,
                0x0EA, 0x0EC, 0x0ED, 0x0EE, 0x0EF, 0x0F0, 0x0F1, 0x0F2, 0x0F3, 0x0F4, 0x0F9, 0x0FA,
                0x0FC, 0x0FD, 0x0FE, 0x0FF,
            }),
            5: frozenset({
                # 0x173 = raised railing/platform ledge (0x034/0x071)
                0x140, 0x141, 0x148, 0x149, 0x14A, 0x14B, 0x14E, 0x150, 0x151, 0x156,
                0x157, 0x158, 0x159, 0x15A, 0x15B, 0x15E, 0x160, 0x161, 0x166, 0x167,
                0x168, 0x169, 0x16A, 0x16B, 0x16E, 0x170, 0x171, 0x172, 0x173, 0x174, 0x17A,
                0x17B,
            }) | PRESERVED_TRIM_CHARS,
        },
        extra_native_offsets={},
        dark_passage=True,
        grandexit_style="south_door",
        # $150/$151 = native pale ceiling fillers placed beside doors (row above N,
        # column beside W/E, outside the 6x4/4x6 stamp). They matched master's pale
        # ceiling; on the dark MC void they drew pale tabs with black gaps.
        blank_chars=(0x150, 0x151),
    ),
)


def _donor_path(
    cat_name: str,
    key: str,
    *,
    catalog_dir: Path | None = None,
    repo_root: Path | None = None,
) -> Path:
    root = repo_root if repo_root is not None else REPO
    cdir = catalog_dir if catalog_dir is not None else (root / "Data/graphics/mcgfx_catalog")
    cat = json.loads((cdir / cat_name).read_text(encoding="utf-8"))
    return mcgfx.resolve_donor_path(cat["sheet_inventory"][key]["path"], root)


def _quant_tile(patch: Image.Image, rgb_map: dict[tuple[int, int, int], int], *, clean_moss: bool = False) -> Tile8:
    px = patch.load()
    g = [[0] * 8 for _ in range(8)]
    for y in range(8):
        for x in range(8):
            c = px[x, y]
            if clean_moss and c == (120, 176, 80):
                g[y][x] = 4
            elif c in rgb_map:
                g[y][x] = rgb_map[c]
            else:
                lum = 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]
                g[y][x] = (
                    1 if lum < 20 else
                    2 if lum < 45 else
                    3 if lum < 75 else
                    4 if lum < 110 else
                    5 if lum < 145 else
                    6 if lum < 190 else 7
                )
    return g


def _crop_md01(
    im: Image.Image, x: int, y: int, tw: int, th: int,
    rgb_map: dict[tuple[int, int, int], int], *,
    clean_moss: bool = False, hflip: bool = False,
) -> TileGrid:
    grid = [
        [_quant_tile(im.crop((x + tx * 8, y + ty * 8, x + (tx + 1) * 8, y + (ty + 1) * 8)), rgb_map, clean_moss=clean_moss)
         for tx in range(tw)]
        for ty in range(th)
    ]
    if hflip:
        grid = [[d6b._hflip_tile(grid[ty][tw - 1 - tx]) for tx in range(tw)] for ty in range(th)]
    return grid


def _quant_grandexit_tile(patch: Image.Image) -> Tile8:
    """Quantize MinishDarkHyruleCastle Grandexit_S preserving exterior alpha key -> 0."""
    rgba = patch.convert("RGBA")
    px = rgba.load()
    g = [[0] * 8 for _ in range(8)]
    # Dark outer background (25, 39, 61) outside the portal frame becomes 0 (ceiling bleed).
    for y in range(8):
        for x in range(8):
            r, gr, b, a = px[x, y]
            if a < 128 or (r, gr, b) == (25, 39, 61):
                g[y][x] = 0
            else:
                lum = 0.299 * r + 0.587 * gr + 0.114 * b
                g[y][x] = (
                    1 if lum < 30 else
                    2 if lum < 60 else
                    3 if lum < 92 else
                    4 if lum < 126 else
                    5 if lum < 162 else
                    6 if lum < 198 else 7
                )
    return g


def _build_lower_ledges(wn: TileGrid, ws: TileGrid, ww: TileGrid, we: TileGrid) -> tuple[TileGrid, TileGrid, TileGrid, TileGrid]:
    """Derive 4-tile lower jumpable ledges matching the upper MC wall masonry."""
    def clamp_ledge(t: Tile8, *, lip_top: bool = False, lip_bot: bool = False, lip_left: bool = False, lip_right: bool = False) -> Tile8:
        out = [[min(6, max(1, v)) for v in row] for row in t]
        for y in range(8):
            for x in range(8):
                if lip_top and y <= 1:
                    out[y][x] = 1 if y == 0 else 2
                elif lip_bot and y >= 6:
                    out[y][x] = 1 if y == 7 else 2
                elif lip_left and x <= 1:
                    out[y][x] = 1 if x == 0 else 2
                elif lip_right and x >= 6:
                    out[y][x] = 1 if x == 7 else 2
        return out

    ln = [[clamp_ledge(wn[r][c], lip_bot=(r == 3)) for c in range(2)] for r in range(4)]
    ls = [[clamp_ledge(ws[r][c], lip_top=(r == 0)) for c in range(2)] for r in range(4)]
    lw = [[clamp_ledge(ww[r][c], lip_right=(c == 3)) for c in range(4)] for r in range(2)]
    le = [[clamp_ledge(we[r][c], lip_left=(c == 0)) for c in range(4)] for r in range(2)]
    return ln, ls, lw, le


def _assemble_corner_4x4(
    hor: TileGrid, ver: TileGrid, seams: list[Tile8], pal: int, *,
    east: bool, south: bool,
) -> list[str]:
    """Build 16-word column-major 4x4 corner pattern with exact seam tiles."""
    # Caller registers tiles into an allocator; this returns raw (Tile8, pal) cells
    raise NotImplementedError  # Replaced by clean cell registry below


def _apply_dungeon_bg_tile_patches(sheets_by_sid: dict[int, list[Tile8]]) -> None:
    """Apply build-time dungeon_bg_sheets.json tile_8x8 patches so untouched
    slot glyphs match the compiled ROM's sheet_overrides output (e.g. $22 tile $33)."""
    cfg_path = REPO / "Data/graphics/dungeon_bg_sheets.json"
    if not cfg_path.exists():
        return
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    for patch in cfg.get("patches", []):
        if patch.get("kind") != "tile_8x8":
            continue
        sid = int(str(patch["sheet"]), 0)
        if sid not in sheets_by_sid:
            continue
        t_idx = int(str(patch["tile"]), 0)
        exp = [[int(ch) for ch in r] for r in patch["expected_rows"]]
        new_rows = [[int(ch) for ch in r] for r in patch["rows"]]
        cur = sheets_by_sid[sid][t_idx]
        if cur == exp or cur == new_rows:
            sheets_by_sid[sid][t_idx] = new_rows


class PoolAllocator:
    """Deduplicating H/V-flip-aware tile allocator over explicit safe free pools."""

    def __init__(self, spec: DungeonSpec, rom: bytes, slot_pools: dict[int, list[int]]):
        self.spec = spec
        self.rom = rom
        self.slot_pools = {s: list(chars) for s, chars in slot_pools.items()}
        loaded_by_slot: dict[int, list[Tile8]] = {
            slot: mck.load_rom_sheet_3bpp(rom, sid) for slot, sid in spec.slot_sources.items()
        }
        sid_to_tiles = {spec.slot_sources[slot]: loaded_by_slot[slot] for slot in loaded_by_slot}
        _apply_dungeon_bg_tile_patches(sid_to_tiles)
        self.sheets: dict[int, list[Tile8]] = loaded_by_slot
        self.allocated_chars: set[int] = set()
        self.tile_types: dict[int, int] = {}
        # Group pools by allowed domain: "wall" uses Slots 1/3/2 (HI), "door" uses 0/5/2
        self._dedup_by_group: dict[str, list[tuple[int, Tile8]]] = {"wall": [], "door": []}

    def _next_char(self, slot_order: tuple[int, ...]) -> int:
        for slot in slot_order:
            pool = self.slot_pools.get(slot, [])
            if pool:
                return pool.pop(0)
        raise RuntimeError(f"{self.spec.kit_id}: exhausted free cells in slots {slot_order}")

    @staticmethod
    def _matches(a: Tile8, b: Tile8) -> bool:
        return a == b

    def alloc_tile(
        self, tile: Tile8, pal: int, group: str, slot_order: tuple[int, ...], *,
        tile_type: int | None = None, prio: int = 0, allow_flip: bool = True,
    ) -> str:
        # Never merge tiles with differing collision types when tile_type is specified.
        candidates = self._dedup_by_group[group]
        for ch, existing in candidates:
            if tile_type is not None and self.tile_types.get(ch) not in (None, tile_type):
                continue
            flips = ((False, False), (True, False), (False, True), (True, True)) if allow_flip else ((False, False),)
            for fh, fv in flips:
                test = existing
                if fh:
                    test = d6b._hflip_tile(test)
                if fv:
                    test = d6b._vflip_tile(test)
                if test == tile:
                    if tile_type is not None and ch not in self.tile_types:
                        self.tile_types[ch] = tile_type
                    return mck.make_word(ch, pal, int(fh), int(fv), prio=prio)

        ch = self._next_char(slot_order)
        self.sheets[ch >> 6][ch & 0x3F] = [list(r) for r in tile]
        self.allocated_chars.add(ch)
        candidates.append((ch, [list(r) for r in tile]))
        if tile_type is not None:
            self.tile_types[ch] = tile_type
        return mck.make_word(ch, pal, 0, 0, prio=prio)

    def write_in_place_tile(self, ch: int, tile: Tile8, *, tile_type: int | None = None) -> None:
        self.sheets[ch >> 6][ch & 0x3F] = [list(r) for r in tile]
        self.allocated_chars.add(ch)
        if tile_type is not None:
            self.tile_types[ch] = tile_type


def _build_corner_grid(
    hor: TileGrid, ver: TileGrid, seams: list[Tile8], *,
    east: bool, south: bool, flip_hor: bool, flip_ver: bool, concave: bool = True,
) -> list[list[Tile8]]:
    """Build 4x4 Tile8 grid matching _wall_motifs miter corner orientation.

    A convex corner (floor wraps the wall block, $104-$107/$10C-$10F) takes its
    straight strips from the opposite triangles to a room corner, the same rule
    its seam tiles are drawn with.
    """
    grid: list[list[Tile8]] = [[None] * 4 for _ in range(4)]  # type: ignore[list-item]
    for y in range(4):
        for x in range(4):
            u = 3 - x if east else x
            v = 3 - y if south else y
            if u == v:
                grid[y][x] = seams[u]
            elif (u > v) == concave:
                t = hor[y][x % 2]
                grid[y][x] = d6b._hflip_tile(t) if flip_hor else t
            else:
                t = ver[y % 2][x]
                grid[y][x] = d6b._vflip_tile(t) if flip_ver else t
    return grid


def _mask_md01_door_corners(grid: TileGrid, side: str) -> list[list[Tile8 | None]]:
    """Keep underlying MC wall coping on outer door frame corners ($FFFF) and
    taper adjacent arch shoulder tiles cleanly with zero black notches."""
    th, tw = len(grid), len(grid[0])
    H, W = th * 8, tw * 8
    px = [[grid[y // 8][x // 8][y % 8][x % 8] for x in range(W)] for y in range(H)]

    if side in ("N", "S"):
        # Taper left/right shoulder inside col 1 & col 4 (x=8..11 / x=36..39)
        taper = {0: 3, 1: 2, 2: 1, 3: 0}
        for raw_y, dx in taper.items():
            y = (H - 1 - raw_y) if side == "S" else raw_y
            for off in range(dx + 1):
                val = 0 if (raw_y == 0 and off < dx) else (1 if off == dx else 2)
                px[y][8 + off] = val
                px[y][W - 1 - (8 + off)] = val
        # Crisp 1px outer dark rim along the arch crown (aligns with wall outline)
        y_edge = (H - 1) if side == "S" else 0
        for x in range(8 + taper[0], W - (8 + taper[0])):
            px[y_edge][x] = 1
    elif side in ("W", "E"):
        # Taper top/bottom shoulder inside row 1 & row 4 col 0/3 (y=8..12 / y=35..39)
        taper_y = {8: 3, 9: 2, 10: 1, 11: 1, 12: 1}
        for my, dx in taper_y.items():
            for y in (my, H - 1 - my):
                for off in range(dx + 1):
                    val = 0 if off == 0 and dx > 0 else (1 if off == dx else 2)
                    x = (W - 1 - off) if side == "E" else off
                    px[y][x] = val
        # Crisp 1px outer dark rim along the projecting W/E arch crown
        x_edge = (W - 1) if side == "E" else 0
        for y in range(13, H - 13):
            px[y][x_edge] = 1

    out: list[list[Tile8 | None]] = [
        [[[px[ty * 8 + py][tx * 8 + px_i] for px_i in range(8)] for py in range(8)]
         for tx in range(tw)]
        for ty in range(th)
    ]
    # Preserve underlying room MC wall coping at the 2 outer corner cells via $FFFF
    if side == "N":
        out[0][0] = None
        out[0][tw - 1] = None
    elif side == "S":
        out[th - 1][0] = None
        out[th - 1][tw - 1] = None
    elif side == "W":
        out[0][0] = None
        out[th - 1][0] = None
    elif side == "E":
        out[0][tw - 1] = None
        out[th - 1][tw - 1] = None
    return out


def _build_dfr1_stamps(
    md01: Image.Image, mdhc: Image.Image, dws1: Image.Image, alloc: PoolAllocator,
    spec: DungeonSpec, wall_grids: dict[str, TileGrid],
) -> tuple[dict[str, dict[str, Any]], dict[str, list[str]]]:
    """Build full un-clipped fixed-orientation 6x4 / 4x6 DFR1 stamps + Grandexit_S + Stairs."""
    # Genuine MC Key doors (verified pixel orientation in minish_dungeon_01.png)
    kn = _mask_md01_door_corners(_crop_md01(md01, 336, 128, 6, 4, MD01_DOOR_RGB, clean_moss=spec.clean_moss), "N")
    ks = _mask_md01_door_corners(_crop_md01(md01, 432, 128, 6, 4, MD01_DOOR_RGB, clean_moss=spec.clean_moss), "S")
    kw = _mask_md01_door_corners(_crop_md01(md01, 448, 80, 4, 6, MD01_DOOR_RGB, clean_moss=spec.clean_moss), "W")
    ke = _mask_md01_door_corners(_crop_md01(md01, 448, 80, 4, 6, MD01_DOOR_RGB, clean_moss=spec.clean_moss, hflip=True), "E")

    # Genuine MC StairUp_N [352,160,48,32] & StairDown_N [352,192,48,32]
    stn = _crop_md01(md01, 352, 160, 6, 4, MD01_DOOR_RGB, clean_moss=spec.clean_moss)
    std = _crop_md01(md01, 352, 192, 6, 4, MD01_DOOR_RGB, clean_moss=spec.clean_moss)

    # Upright 2x2 Bigkey gold lock center from md01 (432, 168, 16, 16) + 2x2 shutter bars
    bigkey_lock = _crop_md01(md01, 432, 168, 2, 2, MD01_DOOR_RGB, clean_moss=spec.clean_moss)
    # Authentic MC horizontal/vertical shutter bar slats from minish_dungeon_01.png:
    # (400, 0) = horizontal bars for N/S; (384, 0) = vertical bars for W/E.
    shut_ns = mck.crop_iron_tiles(md01, 400, 0, 2, 2, preserve_bright_keyhole=False)
    shut_we = mck.crop_iron_tiles(md01, 384, 0, 2, 2, preserve_bright_keyhole=False)

    def make_passage(base: TileGrid, hole_cells: set[tuple[int, int]], shadow_cells: set[tuple[int, int]]) -> list[list[Tile8 | None]]:
        out: list[list[Tile8 | None]] = [[d6b._clone_tile(t) for t in row] for row in base]
        if spec.dark_passage:
            # Whole opening (lintel shadow + room-facing threshold between the
            # jambs) is solid shade 1: a dark passage, no floor bleed inside.
            for r, c in hole_cells | shadow_cells:
                out[r][c] = [[1] * 8 for _ in range(8)]
            return out
        for r, c in hole_cells:
            out[r][c] = None
        for r, c in shadow_cells:
            # Dark lintel threshold shadow inside open passage
            out[r][c] = [[1 if py < 4 else 2 for _ in range(8)] for py in range(8)]
        return out

    def insert_2x2(base: TileGrid, center: TileGrid, r0: int, c0: int) -> list[list[Tile8 | None]]:
        out: list[list[Tile8 | None]] = [[d6b._clone_tile(t) for t in row] for row in base]
        for dr in range(2):
            for dc in range(2):
                out[r0 + dr][c0 + dc] = d6b._clone_tile(center[dr][dc])
        return out

    stamps_raw: dict[str, tuple[list[list[Tile8 | None]], int | list[list[int]]]] = {
        # Passage (open floor bleed via $FFFF on room-facing doorway opening)
        "Passage_N": (make_passage(kn, {(3, 2), (3, 3)}, {(2, 2), (2, 3)}), 2),
        "Passage_S": (make_passage(ks, {(0, 2), (0, 3)}, {(1, 2), (1, 3)}), 2),
        "Passage_W": (make_passage(kw, {(2, 3), (3, 3)}, {(2, 2), (3, 2)}), 2),
        "Passage_E": (make_passage(ke, {(2, 0), (3, 0)}, {(2, 1), (3, 1)}), 2),
        # Small Key (R2 fixed orientation)
        "Key_N": ([[t for t in row] for row in kn], 2),
        "Key_S": ([[t for t in row] for row in ks], 2),
        "Key_W": ([[t for t in row] for row in kw], 2),
        "Key_E": ([[t for t in row] for row in ke], 2),
        # Big Key (upright 2x2 lock in ALL directions — zero inverted South lock)
        "Bigkey_N": (insert_2x2(kn, bigkey_lock, 2, 2), 2),
        "Bigkey_S": (insert_2x2(ks, bigkey_lock, 0, 2), 2),
        # Shutters (upright inner gate bars in ALL directions)
        "Shutter_N": (insert_2x2(kn, shut_ns, 2, 2), 2),
        "Shutter_S": (insert_2x2(ks, shut_ns, 0, 2), 2),
        "Shutter_W": (insert_2x2(kw, shut_we, 2, 2), 2),
        "Shutter_E": (insert_2x2(ke, shut_we, 2, 0), 2),
        "Steelshutter_N": (insert_2x2(kn, shut_ns, 2, 2), 2),
        "Steelshutter_S": (insert_2x2(ks, shut_ns, 0, 2), 2),
        "Steelshutter_W": (insert_2x2(kw, shut_we, 2, 2), 2),
        "Steelshutter_E": (insert_2x2(ke, shut_we, 2, 0), 2),
        # Stairs (North 6x4 + 27BE keyed-stair doorway support)
        "StairUp_N": ([[t for t in row] for row in stn], 2),
        "StairDown_N": ([[t for t in row] for row in std], 2),
    }

    # Grandexit_S (10x6 portal from MinishDarkHyruleCastle [288,48,80,48])
    gex_tiles: list[list[Tile8 | None]] = [
        [_quant_grandexit_tile(mdhc.crop((288 + c * 8, 48 + r * 8, 288 + (c + 1) * 8, 48 + (r + 1) * 8)))
         for c in range(10)]
        for r in range(6)
    ]
    stamps_raw["Grandexit_S"] = (gex_tiles, 2)
    if spec.grandexit_style == "south_door":
        # D1-style grand exit: rows 0..1 floor ($FFFF); rows 2..5 = the kit's own
        # Passage_S (dark opening, coping on the bottom edge) flanked by 2 columns
        # of the Pal 5 S wall each side; Passage_S's outer coping corners use the
        # S wall so the coping runs unbroken.
        ws_g = wall_grids["ws"]
        pas_s = stamps_raw["Passage_S"][0]
        gex_grid: list[list[Tile8 | None]] = [[None] * 10 for _ in range(6)]
        gex_pal: list[list[int]] = [[2] * 10 for _ in range(6)]
        for r in range(4):
            for c in range(10):
                center = 2 <= c <= 7 and pas_s[r][c - 2] is not None
                if center:
                    gex_grid[2 + r][c] = d6b._clone_tile(pas_s[r][c - 2])
                else:
                    gex_grid[2 + r][c] = d6b._clone_tile(ws_g[r][c % 2])
                    gex_pal[2 + r][c] = 5
        stamps_raw["Grandexit_S"] = (gex_grid, gex_pal)

    # Sealed (bombable wall crack) & Blasted (blasted hole) using Wall Pal 5 HI
    wn = wall_grids["wn"]
    ws = wall_grids["ws"]
    ww = wall_grids["ww"]
    we = wall_grids["we"]
    base_sn = [[d6b._clone_tile(wn[r][c % 2]) for c in range(6)] for r in range(4)]
    base_ss = [[d6b._clone_tile(ws[r][c % 2]) for c in range(6)] for r in range(4)]
    base_sw = [[d6b._clone_tile(ww[r % 2][c]) for c in range(4)] for r in range(6)]
    base_se = [[d6b._clone_tile(we[r % 2][c]) for c in range(4)] for r in range(6)]

    crack_tl = [(5, 4), (6, 5), (6, 6), (7, 6), (7, 4), (7, 7)]
    crack_tr = [(4, 2), (5, 2), (6, 1), (6, 3), (7, 0), (7, 2)]
    crack_bl = [(0, 6), (1, 5), (1, 6), (2, 4), (2, 7), (3, 6)]
    crack_br = [(0, 0), (0, 2), (1, 1), (2, 2), (3, 1), (1, 3)]

    def with_cracks(grid: list[list[Tile8]], r0: int, c0: int) -> list[list[Tile8 | None]]:
        out: list[list[Tile8 | None]] = [[d6b._clone_tile(t) for t in row] for row in grid]
        out[r0][c0] = d6b._paint_cracks(out[r0][c0], crack_tl)
        out[r0][c0 + 1] = d6b._paint_cracks(out[r0][c0 + 1], crack_tr)
        out[r0 + 1][c0] = d6b._paint_cracks(out[r0 + 1][c0], crack_bl)
        out[r0 + 1][c0 + 1] = d6b._paint_cracks(out[r0 + 1][c0 + 1], crack_br)
        return out

    def with_rocks(
        grid: list[list[Tile8]], r0: int, c0: int, top: int | None = None
    ) -> list[list[Tile8 | None]]:
        """SEALED_ROCKS in the 2x2 tiles at (r0, c0), `top` pixels down (default
        centred); '.' keeps the wall pixel."""
        out: list[list[Tile8 | None]] = [[d6b._clone_tile(t) for t in row] for row in grid]
        if top is None:
            top = (16 - len(SEALED_ROCKS)) // 2
        for y, row in enumerate(SEALED_ROCKS):
            py = top + y
            for x, ch in enumerate(row):
                if ch != ".":
                    out[r0 + py // 8][c0 + x // 8][py % 8][x % 8] = int(ch)
        return out

    if spec.sealed_rocks:
        # Rubble sits at the foot of the 4-deep wall, on the floor side
        # (scawful, 2026-12-01: "lower it to the bottom of the wall").
        foot = 16 - len(SEALED_ROCKS) - 1
        stamps_raw["Sealed_N"] = (with_rocks(base_sn, 2, 2, foot), 5)
        stamps_raw["Sealed_S"] = (with_rocks(base_ss, 0, 2, 1), 5)
        stamps_raw["Sealed_W"] = (with_rocks(base_sw, 2, 2), 5)
        stamps_raw["Sealed_E"] = (with_rocks(base_se, 2, 0), 5)
    else:
        stamps_raw["Sealed_N"] = (with_cracks(base_sn, 1, 2), 5)
        stamps_raw["Sealed_S"] = (with_cracks(base_ss, 1, 2), 5)
        stamps_raw["Sealed_W"] = (with_cracks(base_sw, 2, 1), 5)
        stamps_raw["Sealed_E"] = (with_cracks(base_se, 2, 1), 5)

    stamps_raw["Blasted_N"] = (d6b._carve_blast_hole(base_sn, "N"), 5)
    stamps_raw["Blasted_S"] = (d6b._carve_blast_hole(base_ss, "S"), 5)
    stamps_raw["Blasted_W"] = (d6b._carve_blast_hole(base_sw, "W"), 5)
    stamps_raw["Blasted_E"] = (d6b._carve_blast_hole(base_se, "E"), 5)

    # Encode all stamps into Slot 0 -> Slot 5 -> Slot 2 (for Pal 2) or Wall Pool (for Sealed/Blasted Pal 5)
    stamps_json: dict[str, dict[str, Any]] = {}
    stamps_asm: dict[str, list[str]] = {}
    prefix = spec.asm_prefix.replace("Oracle_", "") + "Art"
    for sname, (grid, pal_spec) in stamps_raw.items():
        w = len(grid[0])
        h = len(grid)
        words: list[str] = []
        for r in range(h):
            for c in range(w):
                cell = grid[r][c]
                pal = pal_spec if isinstance(pal_spec, int) else pal_spec[r][c]
                if cell is None:
                    words.append("FFFF")
                elif pal == 5:
                    # Sealed/Blasted wall face tiles go in Wall HI slots (1, 3, 2)
                    word = alloc.alloc_tile(cell, 5, "wall", (1, 3, 2), prio=0)
                    words.append(word.lstrip("$"))
                else:
                    # Door/Grandexit tiles go in Slots 0, 5, 2 (Pal 2 LO == Pal 2 HI)
                    # Row 0 of N / Row 3 of S / Col 0 of W / Col 3 of E match wall priority
                    is_outer_coping = (
                        (sname.endswith("_N") and r == 0)
                        or (sname.endswith("_S") and r == h - 1)
                        or (sname.endswith("_W") and c == 0)
                        or (sname.endswith("_E") and c == w - 1)
                    )
                    word = alloc.alloc_tile(cell, 2, "door", (0, 5, 2), prio=1 if is_outer_coping else 0)
                    words.append(word.lstrip("$"))
        label = f"{prefix}_{sname}"
        stamps_json[label] = {"width": w, "height": h, "words": words}
        stamps_asm[label] = words
    if spec.vanilla_stairs:
        # The md01 crop tiles above stay allocated, so tile numbering is unchanged.
        up_w, dn_w = imc.vanilla_stair_words(
            stamps_asm[f"{prefix}_Passage_N"], outer=spec.vanilla_stairs_outer
        )
        for lab, words in ((f"{prefix}_StairUp_N", up_w), (f"{prefix}_StairDown_N", dn_w)):
            stamps_json[lab] = {**stamps_json[lab], "words": words}
            stamps_asm[lab] = words
    return stamps_json, stamps_asm


def _build_wall_crest(
    alloc: "PoolAllocator", wn: TileGrid, ws: TileGrid, ww: TileGrid, we: TileGrid,
) -> dict[str, list[str]]:
    """Words for wall emblems 03A/03B (4x3) and 076/077/081/082 (3x4).

    The cap row/column reuses the straight wall's cap tile (Pal 5, no new
    cell), so the wall's cap line runs through the emblem. The crest face is
    written in place over the vanilla emblem chars in Slot 5 and drawn with
    Pal 2, which this kit splices with the wall ramp.
    """
    face = [[int(ch) for ch in row] for row in D2_CREST_LEFT]  # 16 rows x 16 px

    def cut(grid: list[list[int]], tx: int, ty: int) -> Tile8:
        return [row[tx * 8:tx * 8 + 8] for row in grid[ty * 8:ty * 8 + 8]]

    # North: rows 1..2 of the emblem. Column a is the outer one.
    n_chars = {(0, 0): 0x162, (1, 0): 0x163, (0, 1): 0x152, (1, 1): 0x153}
    for (tx, ty), ch in n_chars.items():
        alloc.write_in_place_tile(ch, cut(face, tx, ty))
    # West: the same face turned so its top meets the wall cap on the left.
    side = [[face[x][y] for x in range(16)] for y in range(16)]
    w_chars = {(0, 0): 0x164, (0, 1): 0x165, (1, 0): 0x145, (1, 1): 0x155}
    for (tx, ty), ch in w_chars.items():
        alloc.write_in_place_tile(ch, cut(side, tx, ty))

    def cap(tile: Tile8) -> str:
        return alloc.alloc_tile(tile, 5, "wall", (1, 3, 2), tile_type=0x01)

    cap_n, cap_s, cap_w, cap_e = cap(wn[0][0]), cap(ws[3][0]), cap(ww[0][0]), cap(we[0][3])

    def face_word(ch: int, fh: bool, fv: bool) -> str:
        return mck.make_word(ch, 2, int(fh), int(fv))

    north: list[str] = []
    south: list[str] = []
    for col in range(4):  # column-major, 3 rows
        fh = col >= 2
        tx = 3 - col if fh else col
        north += [cap_n, face_word(n_chars[(tx, 0)], fh, False), face_word(n_chars[(tx, 1)], fh, False)]
        south += [face_word(n_chars[(tx, 1)], fh, True), face_word(n_chars[(tx, 0)], fh, True), cap_s]
    west: list[str] = []
    for tx in range(2):  # column-major, 4 rows; column 0 is the cap
        west += [face_word(w_chars[(tx, ty if ty < 2 else 3 - ty)], False, ty >= 2) for ty in range(4)]
    east = [mck.flip_word(w, fh=True) for tx in (1, 0) for w in west[tx * 4:tx * 4 + 4]]
    west = [cap_w] * 4 + west
    east = east + [cap_e] * 4
    return {"03A": north, "03B": south, "076": west, "077": east, "081": list(west), "082": list(east)}


def compact_lilystone_exit(
    alloc: PoolAllocator, stamps: dict[str, list[str]], classes: dict[str, list[str]],
    md01: Image.Image,
) -> list[str]:
    """Tail Palace's native lit runner, lilypad seals and the kit's full Minish Cap south frame."""
    import build_lily_pad_art as lily

    # Reuse cells that belonged only to the old royal exit. Slot 0 takes
    # the same lilystone colors as the arch. Slot 5 carries the outside light.
    relief_char = 0x037
    # The mirrored carpet cells use the same warm floor row, including
    # the selvage, so the projected light crosses the woven field cleanly.
    carpet_cells = (
        (0x146, 0x147, 0x148, 0x149), (0x14C, 0x14D, 0x14F, 0x156),
        (0x157, 0x158, 0x159, 0x15C), (0x168, 0x169, 0x16C, 0x16D),
    )
    # Left half of the 48x32 south-facing Minish Cap doorway. Both sides
    # use the same masonry. The two central ray tiles use the cloth palette.
    frame_cells = (
        (0x038, 0x039, 0x15F), (0x03A, 0x03B, 0x166),
        (0x03C, 0x03D, 0x08A), (0x08B, 0x094, 0x095),
    )
    reused = {relief_char, *(c for row in frame_cells + carpet_cells for c in row)}
    exit_stamp = "D2TailArt_Grandexit_S"
    other_patterns = [words for name, words in stamps.items() if name != exit_stamp]
    other_chars = {int(word.lstrip("$"), 16) & 0x3FF
                   for words in [*other_patterns, *classes.values()] for word in words}
    if reused & other_chars or not reused <= {int(w, 16) & 0x3FF for w in stamps[exit_stamp]}:
        raise ValueError("Tail Palace exit characters overlap another pattern or moved in the donor atlas")
    south_wall = classes["002"]
    rim = mck.load_rom_sheet_3bpp(alloc.rom, alloc.spec.slot_sources[3])
    # Use the complete donor, including its two outer coping tiles. The
    # ordinary open-door stamp masks those corners and substitutes a flat
    # two-color shadow for the lock. Trace the actual door leaf instead.
    door = md01.crop((432, 128, 480, 160))
    stone = _crop_md01(md01, 432, 128, 6, 4, MD01_WALL_RGB, clean_moss=True)
    wood = {(112, 48, 32), (176, 80, 56), (224, 104, 72), (248, 136, 88)}
    for cy, cells in enumerate(frame_cells):
        for cx, dest in enumerate(cells):
            tile = [row[:] for row in stone[cy][cx]]
            if cy < 2:
                light = rim[(0xC5, 0xE8)[cy] - 0xC0]
                for ty in range(8):
                    sy = cy * 8 + ty
                    # The first two lines show the floor lip and the leaf's
                    # outline. The rest widen with the actual wooden insert.
                    start = next((x for x in range(24) if door.getpixel((x, sy)) in wood),
                                 16 if sy == 0 else 14)
                    for tx in range(8):
                        sx = cx * 8 + tx
                        if sx < start:
                            continue
                        if cx == 2:
                            # Continue the central woven ray across the lip.
                            # Retain faint source diagonals inside the opening.
                            edge = 1 + (light[ty][tx] <= 4)
                            tile[ty][tx] = 3 if tx < edge else 4
                        else:
                            # The narrow return beside the ray reflects the
                            # same pale green as the brightest bevel on the wall.
                            tile[ty][tx] = 6 if sx == start else 7
            alloc.write_in_place_tile(dest, tile)

    # Sample the actual obj2656 weave at its full eight-column width. The
    # light fans inward from the narrow sill; slanted-thread highlights fade
    # across the approach. A small repeat in the selvedge marks its weave.
    # Native palette 3 stores its warm ramp out of brightness order.
    warm_ramp = (0, 1, 5, 7, 6, 3, 4, 4)
    for cy, cell_row in enumerate(carpet_cells):
        for cx, dest in enumerate(cell_row):
            tile = []
            for ty in range(8):
                py = cy * 8 + ty
                row = []
                for tx in range(8):
                    px = cx * 8 + tx
                    distance = 31 - px
                    source = 0xC0
                    if cx == 3:
                        source = (0xC0, 0xD1, 0xC3, 0xC5)[cy]
                    elif cx == 2 and cy >= 2:
                        source = 0xC2
                    thread = rim[source - 0xC0][ty][tx]
                    # Keep the feathered boundary and the mirrored rays
                    # on the same diagonal as the source carpet's stitching.
                    beam_width = 23 - (py // 2)
                    level = max(0, beam_width - distance)
                    color = 2 + (thread >= 3)
                    if level:
                        color += 1 + (py >= 10 and level > 3) + (py >= 21 and level > 5)
                        color += thread >= 4
                    if px <= 2 or py <= 2:
                        edge = min(px, py)
                        color = (1, 7 if (px + py) % 4 < 2 else 5, 4)[edge]
                    elif px in (4, 5) or py in (4, 5):
                        color = 4 if (px + py) % 4 < 2 else 3
                    ink = warm_ramp[min(color, 7)]
                    # Ease the optical center into the 16-pixel mouth. The
                    # thread shows through farther from the wall, then fades
                    # to the same silver edge and ivory core as the aperture.
                    if py >= 21 and distance < 8:
                        solid_depth = py - 21
                        if solid_depth >= 7 or thread <= solid_depth:
                            ink = 3 if distance >= 6 else 4
                    row.append(ink)
                tile.append(row)
            alloc.write_in_place_tile(dest, tile)

    # Reduce one 16x24 pad from the game's OBJ art to an 8x8 relief. The leaf
    # is cut into the existing south wall so it keeps that mortar underneath.
    top = [a + b for a, b in zip(lily.TILE_42, lily.TILE_43)]
    mid = [a + b for a, b in zip(lily.TILE_52, lily.TILE_53)]
    pad = top + mid + top[::-1]
    mount_word = int(south_wall[1].lstrip("$"), 16)
    mount = alloc.sheets[(mount_word & 0x3FF) >> 6][mount_word & 0x3F]
    if mount_word & 0x8000:
        mount = mount[::-1]
    if mount_word & 0x4000:
        mount = [row[::-1] for row in mount]
    colors = {"k": 1, "g": 4, "l": 7}
    relief = []
    for y in range(8):
        line = []
        for x in range(8):
            line.append(colors.get(pad[3 * y + 1][2 * x + 1], mount[y][x]))
        relief.append(line)
    alloc.write_in_place_tile(relief_char, relief)

    # Eight rows, anchored four rows north of the door. The lower four
    # retain the original opening and wall. Only the upper half is walk-on art.
    # Add one repeat of the quiet outer weave on each side. The central
    # beam stays aligned with the 16-pixel opening as the cloth reaches 80px.
    carpet_columns = (0, 1, 1, 2, 3, 3, 2, 1, 1, 0)
    words = []
    for y in range(8):
        for x in range(10):
            if y < 4:
                cell = carpet_cells[y][carpet_columns[x]]
                word = f"{(0x4000 if x >= 5 else 0) | 0x0C00 | cell:04X}"
            else:
                word = south_wall[(x % 2) * 4 + y - 4].lstrip("$")
                if 2 <= x <= 7:
                    cx = min(x - 2, 7 - x)
                    cell = frame_cells[y - 4][cx]
                    palette = 3 if y < 6 and cx == 2 else 5
                    # Keep the native foreground lip on the bottom course.
                    priority = 0x2000 if y == 7 else 0
                    word = f"{(0x4000 if x >= 5 else 0) | priority | palette << 10 | cell:04X}"
                elif y == 5 and x in (1, 8):
                    word = f"{(0x4000 if x == 8 else 0) | 0x1400 | relief_char:04X}"
            words.append(word)
    return words


def build_spec(spec: DungeonSpec, rom: bytes, md01: Image.Image, mdhc: Image.Image, dws1: Image.Image, *, write: bool) -> dict[str, Any]:
    """Generate and optionally write all artifacts for one Wave 1 dungeon."""
    # Compute exact unused free pools strictly avoiding floor_chars, nonwall_chars, and $1B0..$1CF
    f_chars = gwp.floor_chars(rom, list(spec.rooms))
    slot_pools: dict[int, list[int]] = {}
    for slot in (0, 1, 2, 3, 5):
        base = slot * 0x40
        protected = f_chars | spec.nonwall_chars_by_slot.get(slot, frozenset()) | set(range(0x1B0, 0x1D0))
        slot_pools[slot] = [c for c in range(base, base + 0x40) if c not in protected]

    alloc = PoolAllocator(spec, rom, slot_pools)

    # 1. Straight 4-tile MC walls (upper Pal 5 HI, lower Pal 4 HI)
    wn = _crop_md01(md01, 256, 0, 2, 4, MD01_WALL_RGB, clean_moss=spec.clean_moss)
    ws = _crop_md01(md01, 256, 32, 2, 4, MD01_WALL_RGB, clean_moss=spec.clean_moss)
    ww = _crop_md01(md01, 224, 0, 4, 2, MD01_WALL_RGB, clean_moss=spec.clean_moss)
    we = _crop_md01(md01, 192, 0, 4, 2, MD01_WALL_RGB, clean_moss=spec.clean_moss)
    ln, ls, lw, le = _build_lower_ledges(wn, ws, ww, we)

    floor_tile = [[3] * 8 for _ in range(8)]
    outer_t, inner_t, diags, deep_glyphs = d6b._wall_motifs(wn, ws, ww, floor_tile)
    l_outer_t, l_inner_t, l_diags, _ = d6b._wall_motifs(ln, ls, lw, floor_tile)

    def reg_wall_block(grid: TileGrid, pal: int, tt_fn, *, col_major: bool = True) -> list[str]:
        th, tw = len(grid), len(grid[0])
        words = []
        outer_iter = range(tw) if col_major else range(th)
        inner_iter = range(th) if col_major else range(tw)
        for a in outer_iter:
            for b in inner_iter:
                r, c = (b, a) if col_major else (a, b)
                words.append(alloc.alloc_tile(
                    grid[r][c], pal, "wall", (1, 3, 2),
                    tile_type=tt_fn(r, c), prio=0,
                ))
        return words

    # North/South walls are 2 cols x 4 rows (column-major); row 3 (N) / row 0 (S) = $00 walkable lip
    words_classes: dict[str, list[str]] = {}
    words_classes["001"] = reg_wall_block(wn, 5, lambda r, c: 0x00 if r == 3 else 0x01, col_major=True)
    words_classes["002"] = reg_wall_block(ws, 5, lambda r, c: 0x00 if r == 0 else 0x01, col_major=True)
    words_classes["061"] = reg_wall_block(ww, 5, lambda r, c: 0x00 if c == 3 else 0x01, col_major=False)
    words_classes["062"] = reg_wall_block(we, 5, lambda r, c: 0x00 if c == 0 else 0x01, col_major=False)

    # Lower jumpable walls ($28 N/S, $2A W/E on inner rim; $00 floor lip)
    words_classes["003"] = reg_wall_block(ln, 4, lambda r, c: 0x00 if r == 3 else (0x28 if r == 2 else 0x01), col_major=True)
    words_classes["004"] = reg_wall_block(ls, 4, lambda r, c: 0x00 if r == 0 else (0x28 if r == 1 else 0x01), col_major=True)
    words_classes["063"] = reg_wall_block(lw, 4, lambda r, c: 0x00 if c == 3 else (0x2A if c == 2 else 0x01), col_major=False)
    words_classes["064"] = reg_wall_block(le, 4, lambda r, c: 0x00 if c == 0 else (0x2A if c == 1 else 0x01), col_major=False)

    # Tail Palace keeps the native square border of the horizontal and vertical carpet trim.
    trim = [[4] * 8 for _ in range(8)]
    if spec.kit_id == "d2_tail_palace":
        trim = mck.load_rom_sheet_3bpp(rom, spec.slot_sources[5])[0x33]
    trim_word = alloc.alloc_tile(trim, 5, "wall", (1, 3, 2), tile_type=0x00)
    words_classes["034"] = [trim_word]
    words_classes["071"] = [trim_word]

    # Seamless 4x4 outer & inner corners ($100..$10F)
    # _wall_motifs yields [NW=(F,F), SW=(F,T), NE=(T,F), SE=(T,T)]
    corner_specs = [
        ("100", wn, ww, outer_t[0], False, False, False, False, 5),
        ("101", ws, ww, outer_t[1], False, True,  False, False, 5),
        ("102", wn, we, outer_t[2], True,  False, False, False, 5),
        ("103", ws, we, outer_t[3], True,  True,  False, False, 5),
        ("104", wn, ww, inner_t[0], False, False, False, False, 5),
        ("105", ws, ww, inner_t[1], False, True,  False, False, 5),
        ("106", wn, we, inner_t[2], True,  False, False, False, 5),
        ("107", ws, we, inner_t[3], True,  True,  False, False, 5),
        ("108", ln, lw, l_outer_t[0], False, False, False, False, 4),
        ("109", ls, lw, l_outer_t[1], False, True,  False, False, 4),
        ("10A", ln, le, l_outer_t[2], True,  False, False, False, 4),
        ("10B", ls, le, l_outer_t[3], True,  True,  False, False, 4),
        ("10C", ln, lw, l_inner_t[0], False, False, False, False, 4),
        ("10D", ls, lw, l_inner_t[1], False, True,  False, False, 4),
        ("10E", ln, le, l_inner_t[2], True,  False, False, False, 4),
        ("10F", ls, le, l_inner_t[3], True,  True,  False, False, 4),
    ]
    for cid, hor, ver, seams, east, south, fh, fv, pal in corner_specs:
        # $104-$107 and $10C-$10F are the convex corners.
        convex = spec.convex_corner_wrap and int(cid, 16) & 0x4 != 0
        cgrid = _build_corner_grid(
            hor, ver, seams, east=east, south=south, flip_hor=fh, flip_ver=fv, concave=not convex)
        cwords = []
        for col in range(4):
            for row in range(4):
                # Corner floor edges match straight wall walkable rim rule
                edge_tt = 0x00 if (
                    (not south and row == 3 and (east and col == 0 or not east and col == 3))
                    or (south and row == 0 and (east and col == 0 or not east and col == 3))
                ) else 0x01
                if convex:
                    # The floor-side row and column are the straight walls'
                    # walkable lip tiles; keep their type so they dedupe.
                    u = 3 - col if east else col
                    v = 3 - row if south else row
                    edge_tt = 0x00 if 3 in (u, v) else 0x01
                cwords.append(alloc.alloc_tile(cgrid[row][col], pal, "wall", (1, 3, 2), tile_type=edge_tt))
        words_classes[cid] = cwords

    # 45-degree 5-tile diagonals ($009..$014)
    # w0 uses Pal 7 (ceiling 7 matches dark void 0x015), w1..w3 use wall Pal 5/4,
    # w4 uses floor Pal (3 in D2, 6 in D4) with walkable tile_type $00.
    diag_tts = (0x01, 0x01, 0x18, 0x10, 0x00)
    upper_d_words = [
        alloc.alloc_tile(diags[0], 7, "wall", (1, 3, 2), tile_type=diag_tts[0]),
        alloc.alloc_tile(diags[1], 5, "wall", (1, 3, 2), tile_type=diag_tts[1]),
        alloc.alloc_tile(diags[2], 5, "wall", (1, 3, 2), tile_type=diag_tts[2]),
        alloc.alloc_tile(diags[3], 5, "wall", (1, 3, 2), tile_type=diag_tts[3]),
        alloc.alloc_tile(diags[4], spec.floor_pal_idx, "wall", (1, 3, 2), tile_type=diag_tts[4]),
    ]
    lower_d_words = [
        upper_d_words[0],
        alloc.alloc_tile(l_diags[1], 4, "wall", (1, 3, 2), tile_type=diag_tts[1]),
        alloc.alloc_tile(l_diags[2], 4, "wall", (1, 3, 2), tile_type=diag_tts[2]),
        alloc.alloc_tile(l_diags[3], 4, "wall", (1, 3, 2), tile_type=diag_tts[3]),
        upper_d_words[4],
    ]
    for grp_ids, base_dw in ((("009", "00A", "00B", "00C"), upper_d_words),
                             (("00D", "00E", "00F", "010"), upper_d_words),
                             (("011", "012", "013", "014"), lower_d_words)):
        words_classes[grp_ids[0]] = list(base_dw)
        words_classes[grp_ids[1]] = [mck.flip_word(w, fv=True) for w in reversed(base_dw)]
        words_classes[grp_ids[2]] = [mck.flip_word(w, fh=True) for w in base_dw]
        words_classes[grp_ids[3]] = [mck.flip_word(w, fh=True, fv=True) for w in reversed(base_dw)]

    # Optional D2 MC pit rims ($045/$055/$06A-$07C in Pal 7 HI)
    if spec.theme_pits:
        for ch, ptile in sorted(deep_glyphs.items()):
            alloc.write_in_place_tile(ch, ptile)

    if spec.wall_crest:
        words_classes.update(_build_wall_crest(alloc, wn, ws, ww, we))

    # 2. DFR1 door frames, stairs & Grandexit_S
    stamps_json, stamps_asm = _build_dfr1_stamps(
        md01, mdhc, dws1, alloc, spec, {"wn": wn, "ws": ws, "ww": ww, "we": we}
    )
    if spec.kit_id == "d2_tail_palace":
        # Compose after allocation so every other door, stair and breakable wall
        # retains its existing character IDs, including hand-edited Studio pages.
        prefix = spec.asm_prefix.removeprefix("Oracle_") + "Art"
        exit_label = prefix + "_Grandexit_S"
        words = compact_lilystone_exit(alloc, stamps_asm, words_classes, md01)
        stamps_json[exit_label]["height"] = 8
        stamps_json[exit_label]["words"] = words
        stamps_asm[exit_label] = words
    for ch in spec.blank_chars:
        alloc.write_in_place_tile(ch, [[0] * 8 for _ in range(8)])

    # Build native_patterns map (all 46 standard ALTTP door offsets + dungeon extras)
    native_patterns: dict[str, str] = {}
    art_prefix = spec.asm_prefix.replace("Oracle_", "") + "Art"
    for off_hex, base_stamp in d6b.D6_DFR1_NATIVE_OFFSETS.items():
        if base_stamp in ("StairUp_N", "StairDown_N"):
            native_patterns[off_hex] = f"{art_prefix}_{base_stamp}"
        else:
            native_patterns[off_hex] = f"{art_prefix}_{base_stamp}"
    for off_hex, base_stamp in spec.extra_native_offsets.items():
        native_patterns[off_hex] = f"{art_prefix}_{base_stamp}"

    summary = {
        "kit_id": spec.kit_id,
        "allocated_total": len(alloc.allocated_chars),
        "remaining_by_slot": {s: len(p) for s, p in slot_pools.items()},
        "allocated_by_slot": {s: sum(1 for c in alloc.allocated_chars if (c >> 6) == s) for s in (0, 1, 2, 3, 5)},
    }

    if not write:
        return {
            **summary,
            "sheets": alloc.sheets,
            "words_classes": words_classes,
            "stamps_json": stamps_json,
        }

    # 3. Emit slot*.txt + slot*.lz2 + kit.json + words.json
    sheets_meta: list[dict[str, Any]] = []
    lz2_total_bytes = 0
    for slot in sorted(spec.slot_sources):
        tiles = alloc.sheets[slot]
        txt_name = f"{spec.kit_id}.slot{slot}.txt"
        lz2_name = f"{spec.kit_id}.slot{slot}.lz2"
        txt_path = KITS_DIR / txt_name
        lz2_path = KITS_DIR / lz2_name
        txt_path.write_text(mck.tiles_to_txt(tiles), encoding="utf-8")
        raw_3bpp = mck.tiles_to_3bpp_bytes(tiles)
        compact_stream = spec.kit_id == "d2_tail_palace" and slot == 1
        comp = (lz2.compress_optimal if compact_stream else lz2.compress)(raw_3bpp)
        lz2_path.write_bytes(comp)
        lz2_total_bytes += len(comp)
        sheets_meta.append({
            "slot": slot,
            **({"stream_slice": 1} if spec.kit_id == "d2_tail_palace" and slot == 0 else {}),
            "sheet": None,
            "remap_from": f"0x{spec.slot_sources[slot]:02X}",
            "copy_of": f"0x{spec.slot_sources[slot]:02X}",
            "source": txt_name,
            **({"compact_stream": True} if compact_stream else {}),
            "decoded_sha256": hashlib.sha256(raw_3bpp).hexdigest(),
        })

    # Write DFR1 JSON & ASM in Dungeons/Data/mc_kits/<dfr_subdir>/
    dfr_dir = MC_KITS_DIR / spec.dfr_subdir
    dfr_dir.mkdir(parents=True, exist_ok=True)
    dfr_json_path = dfr_dir / spec.dfr_json_name
    dfr_asm_path = dfr_dir / spec.dfr_asm_name
    local_lookup = f"{spec.asm_prefix.removeprefix('Oracle_')}Door_PatternLookup"
    lookup_label = f"Oracle_{local_lookup}"

    dfr_doc = {
        "format_version": 1,
        "material": spec.kit_id,
        "room_styles": [f"{spec.sync_style:02X}"],
        "placement": "native_door",
        "coordinate_unit": "tile8",
        "floor_word": "FFFF",
        "regular_faces": {
            "N": {"origin": [-1, 0], "size": [6, 4], "floor_sample": [0, 2]},
            "S": {"origin": [-1, 0], "size": [6, 4], "floor_sample": [0, -2]},
            "W": {"origin": [0, -1], "size": [4, 6], "floor_sample": [2, 0]},
            "E": {"origin": [0, -1], "size": [4, 6], "floor_sample": [-2, 0]},
        },
        "south_fancy_exit": {
            "door_type": "0A",
            "stamp": f"{art_prefix}_Grandexit_S",
            "origin": [-3, 4 - stamps_json[f"{art_prefix}_Grandexit_S"]["height"]],
            "size": [10, stamps_json[f"{art_prefix}_Grandexit_S"]["height"]],
        },
        "native_patterns": native_patterns,
        "stamps": stamps_json,
    }
    dfr_json_path.write_text(json.dumps(dfr_doc, indent=1) + "\n", encoding="utf-8")

    asm_lines = [
        f"; Generated {spec.kit_id} DFR1 stamps & lookup (Bank ${spec.stream_bank:02X}).",
        f"; Allocated cells across Slots 0/1/2/3/5: {len(alloc.allocated_chars)} "
        f"(remaining: {summary['remaining_by_slot']}).",
        "",
        "pushpc",
        f"org ${spec.pattern_org:06X}",
        "",
    ]
    for slabel, swords in stamps_asm.items():
        w = stamps_json[slabel]["width"]
        asm_lines.append(f"{slabel}:")
        for r_off in range(0, len(swords), w):
            asm_lines.append("  dw " + ", ".join(f"${sw}" for sw in swords[r_off:r_off + w]))
    asm_lines.append(f"{local_lookup}:")
    for off_hex, slabel in native_patterns.items():
        asm_lines.append(f"  dw ${off_hex}, {slabel}")
    asm_lines.append("  dw $FFFF")
    asm_lines.extend([
        f'assert pc() <= ${spec.pattern_end:06X}, "{spec.dfr_asm_name} exceeded Bank ${spec.stream_bank:02X}"',
        "pullpc",
        "",
    ])
    dfr_asm_path.write_text("\n".join(asm_lines), encoding="utf-8")

    # Kit JSON
    kit_doc = {
        "kit": spec.kit_id,
        "inventory_id": spec.inventory_id,
        "verdict": "routed",
        "profile": spec.profile_name,
        "stream_bank": f"0x{spec.stream_bank:02X}",
        "sync_style": f"0x{spec.sync_style:02X}",
        "source_rom_sha256": hashlib.sha256(rom).hexdigest(),
        "origin_rom_sha256": hashlib.sha256(rom).hexdigest(),
        "base_rom_sha256": hashlib.sha256(rom).hexdigest(),
        "rooms": [f"{r:03X}" for r in spec.rooms],
        "base_blockset": f"0x{spec.base_blockset:02X}",
        "base_palette": f"0x{spec.base_palette:02X}",
        "private_row": None,
        "sheets": sheets_meta,
        "char_map": {},
        "in_place": [f"{c:03X}" for c in sorted(alloc.allocated_chars)],
        "tile_types": {f"{c:03X}": f"0x{t:02X}" for c, t in sorted(alloc.tile_types.items())},
        "palette": None,
        "expanded_palette": {
            "copy_of": f"0x{spec.base_palette:02X}",
            "copy_offset": f"0x{spec.copy_offset:04X}",
            "splices": spec.pal_splices,
        },
        "blocked": [],
        "free_chars_left": sum(len(p) for p in slot_pools.values()),
        "note": spec.note,
        "classes": sorted(words_classes.keys()),
        "door_frames": {
            "pattern_lookup": lookup_label,
            "grand_exit_s": f"Oracle_{art_prefix}_Grandexit_S",
            **({"grand_exit_height": 8} if spec.kit_id == "d2_tail_palace" else {}),
            "stair_up_n": f"Oracle_{art_prefix}_StairUp_N",
            "stair_down_n": f"Oracle_{art_prefix}_StairDown_N",
            "json": str(dfr_json_path.relative_to(REPO)),
        },
    }
    (KITS_DIR / f"{spec.kit_id}.kit.json").write_text(json.dumps(kit_doc, indent=1) + "\n", encoding="utf-8")

    # Words JSON
    words_doc = {
        "profile": spec.profile_name,
        "source_rom_sha256": hashlib.sha256(rom).hexdigest(),
        "base_rom_sha256": hashlib.sha256(rom).hexdigest(),
        "reference_rom_sha256": None,
        "note": spec.note,
        "classes": words_classes,
    }
    (WALL_PROFILES_DIR / f"{spec.kit_id}.words.json").write_text(json.dumps(words_doc, indent=1) + "\n", encoding="utf-8")

    summary["lz2_total_bytes"] = lz2_total_bytes
    return {**summary, "sheets": alloc.sheets}


def _upsert_wall_profiles(specs: tuple[DungeonSpec, ...]) -> None:
    cfg = json.loads(WALL_PROFILES_JSON.read_text(encoding="utf-8"))
    by_id = {p["id"]: p for p in cfg["profiles"]}
    by_name = {g["name"]: g for g in cfg["groups"]}
    for spec in specs:
        prof = {
            "id": spec.profile_id,
            "name": spec.profile_name,
            "words": f"{spec.kit_id}.words.json",
            "kit": spec.kit_id,
            "note": spec.note,
        }
        if spec.profile_id in by_id:
            by_id[spec.profile_id].clear()
            by_id[spec.profile_id].update(prof)
        else:
            cfg["profiles"].append(prof)
        grp = {
            "name": spec.group_name,
            "profile": spec.profile_name,
            "rooms": [f"{r:03X}" for r in spec.rooms],
        }
        if spec.group_name in by_name:
            by_name[spec.group_name].clear()
            by_name[spec.group_name].update(grp)
        else:
            cfg["groups"].append(grp)
    cfg["profiles"].sort(key=lambda p: p["id"])
    WALL_PROFILES_JSON.write_text(json.dumps(cfg, indent=1) + "\n", encoding="utf-8")


def _export_yaze_manifest(specs: tuple[DungeonSpec, ...], built: dict[str, dict[str, Any]]) -> None:
    manifest = ysync.load_manifest(MANIFEST_PATH)
    for spec in specs:
        sheets = built[spec.kit_id]["sheets"]
        # Pack Slots 0, 1, 2, 3, 5 into 128x160 (5 pages x 64 tiles = 320 tiles = 10,240 B)
        pages_order = [0, 1, 2, 3, 5]
        sheet_h = 32 * len(pages_order)
        grid = ysync.kit.new_grid(128, sheet_h, 0)
        pages_meta = []
        for idx, slot in enumerate(pages_order):
            slot_tiles = sheets[slot]
            for t_idx in range(64):
                tx = t_idx % 16
                ty = (idx * 4) + (t_idx // 16)
                tile = slot_tiles[t_idx]
                for py in range(8):
                    grid[ty * 8 + py][tx * 8 : tx * 8 + 8] = list(tile[py])
            role = (
                "Doors & Stairs" if slot == 0 else
                "Upper Walls & Corners" if slot == 1 else
                "Overflow Walls/Doors" if slot == 2 else
                "Corners, Diagonals & Floors" if slot == 3 else
                "Doors & Grand Exit"
            )
            pages_meta.append({
                "offset": idx * 2048,
                "hex": f"0x{idx * 2048:04X}",
                "palette": "primary" if slot in (1, 3) else "doors",
                "label": f"Slot {slot} — {spec.kit_id} {role}",
            })
        raw_4bpp = ysync.kit.encode_yaze_4bpp_sheet(grid)
        out_dir = REPO / f"Data/graphics/editable/mc_kits/{spec.editable_asset_id}"
        out_dir.mkdir(parents=True, exist_ok=True)
        bin_rel = f"Data/graphics/editable/mc_kits/{spec.editable_asset_id}/{spec.editable_asset_id}_yaze_4bpp.bin"
        png_rel = f"Data/graphics/editable/mc_kits/{spec.editable_asset_id}/{spec.editable_asset_id}_editable.png"
        pal_rel = f"Data/graphics/editable/mc_kits/{spec.editable_asset_id}/walls_row5.pal"
        doors_pal_rel = f"Data/graphics/editable/mc_kits/{spec.editable_asset_id}/doors_row2.pal"
        lower_pal_rel = f"Data/graphics/editable/mc_kits/{spec.editable_asset_id}/lower_row4.pal"
        (REPO / bin_rel).write_bytes(raw_4bpp)

        def _ramp_pal16(ramp: list[str]) -> list[int]:
            return swk.make_pal16([int(w.lstrip("$"), 16) for w in ramp])

        pal_words_p = _ramp_pal16(spec.walls_ramp)
        pal_words_d = _ramp_pal16(spec.doors_ramp)
        pal_words_l = _ramp_pal16(spec.lower_ramp)
        (REPO / pal_rel).write_bytes(ysync.kit.encode_bgr555_pal(pal_words_p))
        (REPO / doors_pal_rel).write_bytes(ysync.kit.encode_bgr555_pal(pal_words_d))
        (REPO / lower_pal_rel).write_bytes(ysync.kit.encode_bgr555_pal(pal_words_l))

        entry = {
            "id": spec.editable_asset_id,
            "category": "dungeon_kits",
            "label": spec.label,
            "compiled_4bpp": bin_rel,
            "compiled_extra": [],
            "editable_png": png_rel,
            "yaze_4bpp_bin": bin_rel,
            "yaze_pal": pal_rel,
            "companion_pals": {"doors": doors_pal_rel, "lower": lower_pal_rel},
            "generator_script": "Scripts/Generate/build_wave1_dungeon_kits.py",
            "sync_command": f"python3 Scripts/Generate/sync_yaze_editable_art.py --import {spec.editable_asset_id} --from-png",
            "palette_spec": {
                "primary": f"{spec.kit_id}_row5",
                "bgr555_words": pal_words_p,
                "secondary": {"doors": pal_words_d, "lower": pal_words_l},
                "label": f"{spec.kit_id} Row 5 HI Walls & Row 2 Doors",
                "editable_palette": False,
            },
            "tile_layout": {
                "kind": "linear_4bpp",
                "sheet_width": 128,
                "sheet_height": sheet_h,
                "compiled_bytes": 2048 * len(pages_order),
                "pages": pages_meta,
            },
            "guardrails": {
                "max_bytes": 2048 * len(pages_order),
                "allowed_indices": [0, 1, 2, 3, 4, 5, 6, 7],
                "dma_budget": (
                    f"5x 3BPP Bank-${spec.stream_bank:02X} WallSel_RemapBg sheets "
                    "(0 global $DF-$FE sheets used)"
                ),
                "strict_gutters": True,
            },
        }
        swk.upsert_manifest_asset(manifest, entry)
        ysync.export_asset(entry, root=REPO)

    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", type=Path, default=DEFAULT_BASE_ROM)
    ap.add_argument("--preview", type=Path, default=None)
    ap.add_argument("--build", action="store_true")
    args = ap.parse_args()

    rom = args.rom.read_bytes()
    md01 = Image.open(_donor_path("dungeons_catalog.json", "minish_dungeon_01.png")).convert("RGB")
    mdhc = Image.open(_donor_path("interiors_catalog.json", "_MC Style/MinishDarkHyruleCastle.png")).convert("RGB")
    dws1 = Image.open(_donor_path("dungeons_catalog.json", "DeepwoodShrine1.png")).convert("RGB")

    built: dict[str, dict[str, Any]] = {}
    for spec in WAVE1_SPECS:
        res = build_spec(spec, rom, md01, mdhc, dws1, write=args.build)
        built[spec.kit_id] = res
        print(
            f"[{spec.kit_id}] allocated={res['allocated_total']} "
            f"by_slot={res['allocated_by_slot']} remaining={res['remaining_by_slot']}"
            + (f" lz2={res.get('lz2_total_bytes')} B" if args.build else "")
        )

    if args.build:
        _upsert_wall_profiles(WAVE1_SPECS)
        _export_yaze_manifest(WAVE1_SPECS, built)
        print("Wrote D2 & D4 kits, words, DFR1 JSON/ASM, wall_profiles.json, and Yaze manifest entries.")
    elif args.preview:
        # Render quick visual sanity check of Key_N/S/W/E, Bigkey_N/S, Shutter_N/S, Grandexit_S, Stair_N, and walls
        args.preview.parent.mkdir(parents=True, exist_ok=True)
        W, H = 440, 260
        img = Image.new("RGB", (W, H), (16, 16, 20))
        px = img.load()
        for col_idx, spec in enumerate(WAVE1_SPECS):
            ox = 10 + col_idx * 220
            sheets = built[spec.kit_id]["sheets"]
            dfr = built[spec.kit_id]["stamps_json"]
            wpal = [(16, 16, 20)] + [mck.bgr555_to_rgb(int(w.lstrip("$"), 16)) for w in spec.walls_ramp]
            dpal = [(16, 16, 20)] + [mck.bgr555_to_rgb(int(w.lstrip("$"), 16)) for w in spec.doors_ramp]
            prefix = spec.asm_prefix.replace("Oracle_", "") + "Art"
            def draw_stamp(sx: int, sy: int, sname: str, pal_use: list[tuple[int, int, int]]) -> None:
                st = dfr[f"{prefix}_{sname}"]
                w, h, ws = st["width"], st["height"], st["words"]
                for r in range(h):
                    for c in range(w):
                        hw = ws[r * w + c]
                        if hw == "FFFF":
                            continue
                        val = int(hw, 16)
                        ch = val & 0x3FF
                        fh = bool(val & 0x4000)
                        fv = bool(val & 0x8000)
                        tile = sheets[ch >> 6][ch & 0x3F]
                        if fh: tile = d6b._hflip_tile(tile)
                        if fv: tile = d6b._vflip_tile(tile)
                        for py in range(8):
                            for px_i in range(8):
                                v = tile[py][px_i]
                                px[sx + c * 8 + px_i, sy + r * 8 + py] = (16, 16, 20) if v == 0 else pal_use[v]

            for i, sname in enumerate(("Passage_N", "Key_N", "Bigkey_N", "Shutter_N")):
                draw_stamp(ox + i * 52, 10, sname, dpal)
            for i, sname in enumerate(("Passage_S", "Key_S", "Bigkey_S", "Shutter_S")):
                draw_stamp(ox + i * 52, 48, sname, dpal)
            draw_stamp(ox, 88, "Key_W", dpal)
            draw_stamp(ox + 38, 88, "Key_E", dpal)
            draw_stamp(ox + 76, 88, "StairUp_N", dpal)
            draw_stamp(ox + 130, 88, "StairDown_N", dpal)
            draw_stamp(ox, 144, "Grandexit_S", dpal)
            draw_stamp(ox + 90, 144, "Sealed_N", wpal)
            draw_stamp(ox + 144, 144, "Blasted_N", wpal)
        img.resize((W * 2, H * 2), Image.NEAREST).save(args.preview)
        print(f"Saved preview -> {args.preview}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
