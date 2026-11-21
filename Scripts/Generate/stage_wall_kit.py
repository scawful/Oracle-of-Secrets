#!/usr/bin/env python3
"""Stage, export, preview, and Yaze-sync Minish Cap dungeon wall-kit templates.

Registers active and staged dungeon wall kits (3BPP tiles stored inside
Yaze-compatible 2048 B 4BPP pages with `allowed_indices: [0..7]`) in
`Data/graphics/yaze_editable_manifest.json` under category `"dungeon_kits"`,
and emits `.words.json` pattern files with distinct outer (`$100-$103`) and
inner (`$104-$107`) corners so Yaze's Wall-Kit Studio Pattern Editor and
Graphics Scratch Editor can manipulate both patterns and pixel art cleanly.

Usage:
  python3 Scripts/Generate/stage_wall_kit.py export-templates
  python3 Scripts/Generate/stage_wall_kit.py sync <kit_id>
  python3 Scripts/Generate/stage_wall_kit.py stage --id <new_id> --template <tpl_id> [--label "..."] [--register-profile] [--room 099]
  python3 Scripts/Generate/stage_wall_kit.py preview-templates <out.png>
"""
from __future__ import annotations

import argparse
import json
import re
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

SCRIPT_DIR = Path(__file__).resolve().parent
REPO = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import mc_dungeon_kit as mck  # noqa: E402
import sync_yaze_editable_art as ysync  # noqa: E402
import yaze_4bpp_kit as kit4  # noqa: E402

MANIFEST_PATH = REPO / "Data/graphics/yaze_editable_manifest.json"
WALL_PROFILES_JSON = REPO / "Dungeons/Data/wall_profiles/wall_profiles.json"
MC_STYLE_DIR = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/"
    "SePH Folder/Christmas_Present_2/_MC Style"
)

SAFE_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,47}$")


def rgb_to_bgr555(r: int, g: int, b: int) -> int:
    return ((b >> 3) << 10) | ((g >> 3) << 5) | (r >> 3)


def make_pal16(seven_bgr555: list[int]) -> list[int]:
    assert len(seven_bgr555) == 7
    return [0] + [int(w) & 0x7FFF for w in seven_bgr555] + [0] * 8


def ramp_rgb_from_words(seven_bgr555: list[int]) -> list[tuple[int, int, int]]:
    return [mck.bgr555_to_rgb(w) for w in seven_bgr555]


# Warm SNES BGR555 7-color wall ramps (strict R > G > B earth ramps, zero pink cast)
PAL_TERRACOTTA = [
    rgb_to_bgr555(32, 24, 16),
    rgb_to_bgr555(80, 48, 32),
    rgb_to_bgr555(128, 72, 40),
    rgb_to_bgr555(168, 104, 56),
    rgb_to_bgr555(208, 144, 88),
    rgb_to_bgr555(232, 184, 128),
    rgb_to_bgr555(248, 224, 176),
]
PAL_SUN_SAND = [
    rgb_to_bgr555(32, 24, 16),
    rgb_to_bgr555(88, 56, 24),
    rgb_to_bgr555(136, 88, 32),
    rgb_to_bgr555(184, 128, 48),
    rgb_to_bgr555(216, 168, 80),
    rgb_to_bgr555(240, 200, 120),
    rgb_to_bgr555(248, 232, 176),
]
PAL_SIENNA_STONE = [
    rgb_to_bgr555(24, 24, 24),
    rgb_to_bgr555(64, 48, 40),
    rgb_to_bgr555(104, 72, 56),
    rgb_to_bgr555(144, 104, 72),
    rgb_to_bgr555(184, 144, 104),
    rgb_to_bgr555(216, 184, 144),
    rgb_to_bgr555(240, 224, 192),
]
PAL_WALNUT_UMBER = [
    rgb_to_bgr555(24, 16, 16),
    rgb_to_bgr555(72, 48, 32),
    rgb_to_bgr555(112, 72, 48),
    rgb_to_bgr555(152, 104, 64),
    rgb_to_bgr555(184, 136, 88),
    rgb_to_bgr555(216, 176, 128),
    rgb_to_bgr555(240, 216, 168),
]
PAL_IRON_DOOR = [
    rgb_to_bgr555(24, 24, 24),
    rgb_to_bgr555(64, 56, 48),
    rgb_to_bgr555(104, 96, 88),
    rgb_to_bgr555(144, 136, 120),
    rgb_to_bgr555(184, 176, 160),
    rgb_to_bgr555(216, 216, 200),
    rgb_to_bgr555(248, 248, 240),
]


# Verified pixel-exact coordinates from grid_{md01,md02,md03,mcave2}.png:
#   - outer_nw (32x32): convex room NW corner (ceiling top+left, dark floor bottom-right -> ALTTP $100)
#   - inner_nw (32x32): concave pillar SE corner (ceiling top-left, dark floor bottom+right -> ALTTP $104)
#   - north (16x32): ceiling top, dark floor bottom -> ALTTP $001
#   - south (16x32): dark floor top, ceiling bottom -> ALTTP $002
#   - west  (32x16): ceiling left, dark floor right -> ALTTP $061
MC_WALL_TEMPLATES: dict[str, dict[str, Any]] = {
    "mc_mine_timber": {
        "label": "MC Wall Kit Template: Cave of Flames Mine Timber (md02)",
        "donor": "minish_dungeon_02.png",
        "wall_pal": PAL_TERRACOTTA,
        "door_pal": PAL_IRON_DOOR,
        "pal_label": "Muted Terracotta Earth Ramp (Row 5 HI, 3BPP indices 0-7)",
        "north": (256, 0),
        "south": (256, 32),
        "west": (224, 0),
        "outer_nw": (192, 80),
        "inner_nw": (224, 208),
        "door_n_open": (320, 64),
        "door_n_key": (336, 128),
    },
    "mc_sandstone": {
        "label": "MC Wall Kit Template: Wind Ruins Sandstone (md03)",
        "donor": "minish_dungeon_03.png",
        "wall_pal": PAL_SUN_SAND,
        "door_pal": PAL_IRON_DOOR,
        "pal_label": "Golden Sun-Sandstone Ramp (Row 5 HI, 3BPP indices 0-7)",
        "north": (256, 0),
        "south": (256, 32),
        "west": (224, 0),
        "outer_nw": (192, 64),
        "inner_nw": (224, 160),
        "door_n_open": (320, 64),
        "door_n_key": (336, 128),
    },
    "mc_deepwood_lava": {
        "label": "MC Wall Kit Template: Hewn Temple Stone (md01)",
        "donor": "minish_dungeon_01.png",
        "wall_pal": PAL_SIENNA_STONE,
        "door_pal": PAL_IRON_DOOR,
        "pal_label": "Burnt Sienna Hewn Stone Ramp (Row 5 HI, 3BPP indices 0-7)",
        "north": (256, 0),
        "south": (256, 32),
        "west": (224, 0),
        "outer_nw": (192, 80),
        "inner_nw": (224, 208),
        "door_n_open": (320, 64),
        "door_n_key": (336, 128),
    },
    "mc_earth_boulders": {
        "label": "MC Wall Kit Template: Natural Earth Boulders (MinishCave2)",
        "donor": "MinishCave2.png",
        "wall_pal": PAL_WALNUT_UMBER,
        "door_pal": None,
        "pal_label": "Rich Walnut-Umber Cave Ramp (Row 5 HI, 3BPP indices 0-7)",
        "north": (288, 64),
        "south": (256, 64),
        "west": (192, 64),
        "outer_nw": (192, 0),
        "inner_nw": (256, 0),
        "door_n_open": None,
        "door_n_key": None,
    },
}


def tiles64_to_grid32(tiles: list[list[list[int]]]) -> list[list[int]]:
    """Convert 64 8x8 tiles (indices 0..7) into a 32x128 pixel grid."""
    assert len(tiles) == 64
    grid = [[0] * 128 for _ in range(32)]
    for idx, tile in enumerate(tiles):
        tr, tc = divmod(idx, 16)
        for y in range(8):
            for x in range(8):
                grid[tr * 8 + y][tc * 8 + x] = tile[y][x]
    return grid


def grid32_to_tiles64(grid: list[list[int]], page_idx: int) -> list[list[list[int]]]:
    """Slice one 128x32 page out of a stacked pixel grid into 64 8x8 tiles."""
    y0 = page_idx * 32
    tiles: list[list[list[int]]] = []
    for tr in range(4):
        for tc in range(16):
            tile = [[grid[y0 + tr * 8 + y][tc * 8 + x] for x in range(8)] for y in range(8)]
            tiles.append(tile)
    return tiles


def build_template_words_json(profile_id: str) -> dict[str, Any]:
    """Build a complete 36-class `.words.json` using distinct Slot 3 & Slot 6 tiles.

    Layout inside Slot 3 ($0C0-$0FF) & Slot 6 ($180-$1AF):
      - North wall 2x4:  $0C0-$0C1 (row 0), $0D0-$0D1 (row 1), $0E0-$0E1 (row 2), $0F0-$0F1 (row 3)
      - South wall 2x4:  $0C2-$0C3 (row 0), $0D2-$0D3 (row 1), $0E2-$0E3 (row 2), $0F2-$0F3 (row 3)
      - West wall  4x2:  $0C4-$0C7 (row 0), $0D4-$0D7 (row 1)
      - Diagonals  5x1:  $0E4 (w0), $0E5 (w1), $0E6 (w2), $0E7 (w3), $0F4 (w4 floor shadow)
      - Outer NW   4x4:  $180-$183 (row 0), $190-$193 (row 1), $1A0-$1A3 (row 2), $184-$187 (row 3)
      - Inner NW   4x4:  $188-$18B (row 0), $198-$19B (row 1), $1A8-$1AB (row 2), $18C-$18F (row 3)
    """
    mw = mck.make_word

    def straight_n(pal: int) -> list[str]:
        return [
            mw(0x0C0, pal), mw(0x0D0, pal), mw(0x0E0, pal), mw(0x0F0, pal),
            mw(0x0C1, pal), mw(0x0D1, pal), mw(0x0E1, pal), mw(0x0F1, pal),
        ]

    def straight_s(pal: int) -> list[str]:
        return [
            mw(0x0C2, pal), mw(0x0D2, pal), mw(0x0E2, pal), mw(0x0F2, pal),
            mw(0x0C3, pal), mw(0x0D3, pal), mw(0x0E3, pal), mw(0x0F3, pal),
        ]

    def straight_w(pal: int) -> list[str]:
        return [
            mw(0x0C4, pal), mw(0x0C5, pal), mw(0x0C6, pal), mw(0x0C7, pal),
            mw(0x0D4, pal), mw(0x0D5, pal), mw(0x0D6, pal), mw(0x0D7, pal),
        ]

    def straight_e(pal: int) -> list[str]:
        return [
            mw(0x0C7, pal, 1), mw(0x0C6, pal, 1), mw(0x0C5, pal, 1), mw(0x0C4, pal, 1),
            mw(0x0D7, pal, 1), mw(0x0D6, pal, 1), mw(0x0D5, pal, 1), mw(0x0D4, pal, 1),
        ]

    def build_corner_4(mat: list[list[str]]) -> tuple[list[str], list[str], list[str], list[str]]:
        nw = [mat[r][c] for c in range(4) for r in range(4)]
        sw = [mck.flip_word(mat[3 - r][c], fv=True) for c in range(4) for r in range(4)]
        ne = [mck.flip_word(mat[r][3 - c], fh=True) for c in range(4) for r in range(4)]
        se = [mck.flip_word(mat[3 - r][3 - c], fh=True, fv=True) for c in range(4) for r in range(4)]
        return nw, sw, ne, se

    outer_ids = [
        [0x180, 0x181, 0x182, 0x183],
        [0x190, 0x191, 0x192, 0x193],
        [0x1A0, 0x1A1, 0x1A2, 0x1A3],
        [0x184, 0x185, 0x186, 0x187],
    ]
    inner_ids = [
        [0x188, 0x189, 0x18A, 0x18B],
        [0x198, 0x199, 0x19A, 0x19B],
        [0x1A8, 0x1A9, 0x1AA, 0x1AB],
        [0x18C, 0x18D, 0x18E, 0x18F],
    ]

    def corner_mat(ids: list[list[int]], pal: int) -> list[list[str]]:
        return [[mw(ids[r][c], pal) for c in range(4)] for r in range(4)]

    def diag_quad(pal_rock: int, pal_floor: int) -> tuple[list[str], list[str], list[str], list[str]]:
        nw = [
            mw(0x0E4, pal_rock), mw(0x0E5, pal_rock), mw(0x0E6, pal_rock),
            mw(0x0E7, pal_rock), mw(0x0F4, pal_floor),
        ]
        sw = [mck.flip_word(w, fv=True) for w in reversed(nw)]
        ne = [mck.flip_word(w, fh=True) for w in nw]
        se = [mck.flip_word(w, fh=True, fv=True) for w in reversed(nw)]
        return nw, sw, ne, se

    w100, w101, w102, w103 = build_corner_4(corner_mat(outer_ids, 5))
    w104, w105, w106, w107 = build_corner_4(corner_mat(inner_ids, 5))
    w108, w109, w10A, w10B = build_corner_4(corner_mat(outer_ids, 3))
    w10C, w10D, w10E, w10F = build_corner_4(corner_mat(inner_ids, 3))
    d009, d00A, d00B, d00C = diag_quad(5, 3)
    d011, d012, d013, d014 = diag_quad(3, 4)

    return {
        "profile": profile_id,
        "note": (
            f"Staged Minish Cap wall kit pattern template ({profile_id}) with "
            "distinct 4x4 outer corners ($100-$103) and 4x4 inner corners ($104-$107). "
            "Edit patterns in Yaze Wall-Kit Studio -> Pattern Editor."
        ),
        "classes": {
            "061": straight_w(5), "062": straight_e(5),
            "001": straight_n(5), "002": straight_s(5),
            "063": straight_w(3), "064": straight_e(3),
            "003": straight_n(3), "004": straight_s(3),
            "100": w100, "101": w101, "102": w102, "103": w103,
            "104": w104, "105": w105, "106": w106, "107": w107,
            "108": w108, "109": w109, "10A": w10A, "10B": w10B,
            "10C": w10C, "10D": w10D, "10E": w10E, "10F": w10F,
            "009": d009, "00A": d00A, "00B": d00B, "00C": d00C,
            "00D": d009, "00E": d00A, "00F": d00B, "010": d00C,
            "011": d011, "012": d012, "013": d013, "014": d014,
        },
    }


def upsert_manifest_asset(manifest: dict[str, Any], entry: dict[str, Any]) -> None:
    assets = manifest["assets"]
    for i, existing in enumerate(assets):
        if existing["id"] == entry["id"]:
            assets[i] = entry
            return
    assets.append(entry)


def _export_active_mc_kit_to_manifest(
    manifest: dict[str, Any],
    *,
    kit_id: str,
    label: str,
    pal_label: str,
    pal_primary: str,
    page_defs: list[tuple[str, str, str]],
) -> dict[str, Any]:
    """Pack an active *.mc_kit.json's editable PNGs into a multi-page Yaze asset."""
    spec_path = REPO / f"Dungeons/Data/mc_kits/{kit_id}.mc_kit.json"
    spec = json.loads(spec_path.read_text())
    edit_dir = REPO / spec["editable_dir"]

    full_grid: list[list[int]] = []
    for fname, _, _ in page_defs:
        tiles = mck.import_editable_png(edit_dir / fname)
        full_grid.extend(tiles64_to_grid32(tiles))

    bin_rel = f"Data/graphics/editable/mc_kits/{kit_id}/{kit_id}_yaze_4bpp.bin"
    png_rel = f"Data/graphics/editable/mc_kits/{kit_id}/{kit_id}_editable.png"
    pal_walls_rel = f"Data/graphics/editable/mc_kits/{kit_id}/walls_row5.pal"
    pal_doors_rel = f"Data/graphics/editable/mc_kits/{kit_id}/doors_row2.pal"
    pal_ice_rel = f"Data/graphics/editable/mc_kits/{kit_id}/ice_row7.pal"

    raw_4bpp = kit4.encode_yaze_4bpp_sheet(full_grid)
    (REPO / bin_rel).write_bytes(raw_4bpp)

    pal_walls = list(struct.unpack("<16H", (REPO / pal_walls_rel).read_bytes()))
    pal_doors = list(struct.unpack("<16H", (REPO / pal_doors_rel).read_bytes()))
    companion_pals = {"doors": pal_doors_rel}
    secondary_words = {"doors": pal_doors}
    if (REPO / pal_ice_rel).is_file():
        pal_ice = list(struct.unpack("<16H", (REPO / pal_ice_rel).read_bytes()))
        companion_pals["ice"] = pal_ice_rel
        secondary_words["ice"] = pal_ice

    pages = [
        {
            "offset": idx * 2048,
            "hex": f"0x{idx * 2048:04X}",
            "palette": pal_key,
            "label": plabel,
        }
        for idx, (_, pal_key, plabel) in enumerate(page_defs)
    ]
    sheet_h = 32 * len(page_defs)
    compiled_bytes = 2048 * len(page_defs)

    entry = {
        "id": kit_id,
        "category": "dungeon_kits",
        "label": label,
        "compiled_4bpp": bin_rel,
        "compiled_extra": [],
        "editable_png": png_rel,
        "yaze_4bpp_bin": bin_rel,
        "yaze_pal": pal_walls_rel,
        "companion_pals": companion_pals,
        "generator_script": "Scripts/Generate/stage_wall_kit.py",
        "sync_command": f"python3 Scripts/Generate/stage_wall_kit.py sync {kit_id}",
        "palette_spec": {
            "primary": pal_primary,
            "bgr555_words": pal_walls,
            "secondary": secondary_words,
            "label": pal_label,
            "editable_palette": False,
        },
        "tile_layout": {
            "kind": "linear_4bpp",
            "sheet_width": 128,
            "sheet_height": sheet_h,
            "compiled_bytes": compiled_bytes,
            "pages": pages,
        },
        "guardrails": {
            "max_bytes": compiled_bytes,
            "allowed_indices": [0, 1, 2, 3, 4, 5, 6, 7],
            "dma_budget": f"{len(page_defs)}x 3BPP LZ2 dungeon sheets (indices 0..7 only)",
            "strict_gutters": True,
        },
    }
    upsert_manifest_asset(manifest, entry)
    ysync.export_asset(entry, root=REPO)
    return entry


def export_glacia_to_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    """Pack the 6 shipped Glacia Droplets Cave editable PNGs into a 6-page Yaze asset."""
    return _export_active_mc_kit_to_manifest(
        manifest,
        kit_id="glacia_droplets_cave",
        label="D5 Glacia Caves — MC Temple of Droplets Wall, Door & Crystal Ice Kit (6p 3BPP)",
        pal_label="Glacia Caves Row 5 HI Walls + Row 2 HI Marble Doors + Row 7 LO Crystal Ice (3BPP indices 0-7)",
        pal_primary="glacia_walls_row5",
        page_defs=[
            ("slot3_walls_editable.png", "primary", "Slot 3 — Faceted Walls & Trimless Curbs ($0C0-$0FF)"),
            ("slot6_walls_editable.png", "primary", "Slot 6 — Outer/Inner Corners & 45-Deg Diagonals ($180-$1BF)"),
            ("slot0_doors_editable.png", "doors", "Slot 0 — MC Doors, Iron Shutters & Keyholes ($000-$03F)"),
            ("slot2_doors_editable.png", "doors", "Slot 2 — MC Door Arches & Overlays ($080-$0BF)"),
            ("slot5_surrounds_editable.png", "doors", "Slot 5 — Door Buttresses & Rock Dividers ($140-$17F)"),
            ("anim5d_ice_editable.png", "ice", "Anim $5D — 3-Frame Glossy Crystal Ice ($1BA-$1BD)"),
        ],
    )


def export_glacia_estate_to_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    """Pack the 5 shipped Glacia Estate Timber editable PNGs into a 5-page Yaze asset."""
    return _export_active_mc_kit_to_manifest(
        manifest,
        kit_id="glacia_estate_timber",
        label="D5 Glacia Estate — MC Frozen-Timber Walls, Doors & House Pilasters Kit (5p 3BPP)",
        pal_label="Glacia Estate Row 5 HI Frozen-Timber Walls + Row 2 Frozen-Timber Doors & Pilasters (3BPP indices 0-7)",
        pal_primary="glacia_estate_walls_row5",
        page_defs=[
            ("slot3_walls_editable.png", "primary", "Slot 3 — Frozen-Timber Straight Walls & Beams ($0C0-$0FF)"),
            ("slot6_walls_editable.png", "primary", "Slot 6 — Outer/Inner Corners & 45-Deg Diagonals ($180-$1BF)"),
            ("slot0_doors_editable.png", "doors", "Slot 0 — MC Timber Doors, Shutters & Keyholes ($000-$03F)"),
            ("slot2_doors_editable.png", "doors", "Slot 2 — MC Timber Arches & Bombable Planks ($080-$0BF)"),
            ("slot5_surrounds_editable.png", "doors", "Slot 5 — Timber Pilasters & Preserved Gargoyles ($140-$17F)"),
        ],
    )


def export_mc_template(kit_id: str, tpl: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    """Extract one Capcom MC wall-kit template with DISTINCT outer & inner corners."""
    donor_path = MC_STYLE_DIR / tpl["donor"]
    if not donor_path.is_file():
        raise FileNotFoundError(f"Missing donor PNG: {donor_path}")
    donor_im = Image.open(donor_path).convert("RGB")
    wall_rgb = ramp_rgb_from_words(tpl["wall_pal"])

    blank = [[0] * 8 for _ in range(8)]
    slot3 = [ [row[:] for row in blank] for _ in range(64) ]
    slot6 = [ [row[:] for row in blank] for _ in range(64) ]

    # Straight walls: North 2x4, South 2x4, West 4x2
    nx, ny = tpl["north"]
    sx, sy = tpl["south"]
    wx, wy = tpl["west"]
    north_t = mck.crop_tiles(donor_im, nx, ny, 2, 4, wall_rgb, forbid_zero=True)
    south_t = mck.crop_tiles(donor_im, sx, sy, 2, 4, wall_rgb, forbid_zero=True)
    west_t = mck.crop_tiles(donor_im, wx, wy, 4, 2, wall_rgb, forbid_zero=True)

    for r in range(4):
        for c in range(2):
            slot3[r * 16 + c] = north_t[r][c]          # $0C0-$0F1
            slot3[r * 16 + 2 + c] = south_t[r][c]      # $0C2-$0F3
    for r in range(2):
        for c in range(4):
            slot3[r * 16 + 4 + c] = west_t[r][c]       # $0C4-$0D7

    # Seamless 45-degree diagonals synthesized from the kit's own north wall profile!
    d0, d1, d2, d3, d4 = mck.build_seamless_mc_diagonals(north_t)
    slot3[0x24] = d0  # $0E4
    slot3[0x25] = d1  # $0E5
    slot3[0x26] = d2  # $0E6
    slot3[0x27] = d3  # $0E7
    slot3[0x34] = d4  # $0F4

    # Outer Corner NW ($100, 4x4) -> Slot 6 ($180..$183, $190..$193, $1A0..$1A3, $184..$187)
    ox, oy = tpl["outer_nw"]
    outer_t = mck.crop_tiles(donor_im, ox, oy, 4, 4, wall_rgb, forbid_zero=True)
    outer_slots = [
        [0x00, 0x01, 0x02, 0x03],
        [0x10, 0x11, 0x12, 0x13],
        [0x20, 0x21, 0x22, 0x23],
        [0x04, 0x05, 0x06, 0x07],
    ]
    for r in range(4):
        for c in range(4):
            slot6[outer_slots[r][c]] = outer_t[r][c]

    # TRUE DISTINCT Inner Corner NW ($104, 4x4) -> Slot 6 ($188..$18B, $198..$19B, $1A8..$1AB, $18C..$18F)
    ix, iy = tpl["inner_nw"]
    inner_t = mck.crop_tiles(donor_im, ix, iy, 4, 4, wall_rgb, forbid_zero=True)
    inner_slots = [
        [0x08, 0x09, 0x0A, 0x0B],
        [0x18, 0x19, 0x1A, 0x1B],
        [0x28, 0x29, 0x2A, 0x2B],
        [0x0C, 0x0D, 0x0E, 0x0F],
    ]
    for r in range(4):
        for c in range(4):
            slot6[inner_slots[r][c]] = inner_t[r][c]

    full_grid = tiles64_to_grid32(slot3) + tiles64_to_grid32(slot6)
    pages = [
        {
            "offset": 0,
            "hex": "0x0000",
            "palette": "primary",
            "label": "Slot 3 — Straight Walls (N/S/W) & Seamless 45-Deg Diagonals ($0C0-$0FF)",
        },
        {
            "offset": 2048,
            "hex": "0x0800",
            "palette": "primary",
            "label": "Slot 6 — Outer Corners ($180-$1A3) & Inner Corners ($188-$1AB)",
        },
    ]

    companion_pals: dict[str, str] = {}
    secondary_pals: dict[str, list[int]] = {}
    if tpl.get("door_n_open") is not None and tpl.get("door_pal") is not None:
        door_sheet = [ [row[:] for row in blank] for _ in range(64) ]
        door_rgb = ramp_rgb_from_words(tpl["door_pal"])
        dx, dy = tpl["door_n_open"]
        dopen = mck.crop_tiles(donor_im, dx, dy, 6, 4, door_rgb, forbid_zero=True)
        for r in range(4):
            for c in range(6):
                door_sheet[r * 16 + c] = dopen[r][c]
        if tpl.get("door_n_key") is not None:
            kx, ky = tpl["door_n_key"]
            dkey = mck.crop_tiles(donor_im, kx, ky, 6, 4, door_rgb, forbid_zero=True)
            for r in range(4):
                for c in range(6):
                    door_sheet[r * 16 + 8 + c] = dkey[r][c]
        full_grid.extend(tiles64_to_grid32(door_sheet))
        pages.append({
            "offset": 4096,
            "hex": "0x1000",
            "palette": "doors",
            "label": "Door Stencil — Literal Capcom Open & Key Doors (cols 0-5 & 8-13)",
        })
        companion_pals["doors"] = f"Data/graphics/editable/mc_kits/{kit_id}/doors_row2.pal"
        secondary_pals["doors"] = make_pal16(tpl["door_pal"])

    out_dir = REPO / "Data/graphics/editable/mc_kits" / kit_id
    out_dir.mkdir(parents=True, exist_ok=True)
    bin_rel = f"Data/graphics/editable/mc_kits/{kit_id}/{kit_id}_yaze_4bpp.bin"
    png_rel = f"Data/graphics/editable/mc_kits/{kit_id}/{kit_id}_editable.png"
    pal_rel = f"Data/graphics/editable/mc_kits/{kit_id}/walls_row5.pal"
    words_rel = f"Data/graphics/editable/mc_kits/{kit_id}/{kit_id}.words.json"

    raw_4bpp = kit4.encode_yaze_4bpp_sheet(full_grid)
    (REPO / bin_rel).write_bytes(raw_4bpp)
    (REPO / words_rel).write_text(json.dumps(build_template_words_json(kit_id), indent=1) + "\n")

    wall_pal16 = make_pal16(tpl["wall_pal"])
    sheet_h = len(pages) * 32
    compiled_bytes = len(pages) * 2048

    entry = {
        "id": kit_id,
        "category": "dungeon_kits",
        "label": tpl["label"],
        "compiled_4bpp": bin_rel,
        "compiled_extra": [],
        "editable_png": png_rel,
        "yaze_4bpp_bin": bin_rel,
        "yaze_pal": pal_rel,
        "companion_pals": companion_pals,
        "generator_script": "Scripts/Generate/stage_wall_kit.py",
        "sync_command": f"python3 Scripts/Generate/stage_wall_kit.py sync {kit_id}",
        "palette_spec": {
            "primary": f"{kit_id}_row5",
            "bgr555_words": wall_pal16,
            "secondary": secondary_pals,
            "label": tpl["pal_label"],
            "editable_palette": False,
        },
        "tile_layout": {
            "kind": "linear_4bpp",
            "sheet_width": 128,
            "sheet_height": sheet_h,
            "compiled_bytes": compiled_bytes,
            "pages": pages,
        },
        "guardrails": {
            "max_bytes": compiled_bytes,
            "allowed_indices": [0, 1, 2, 3, 4, 5, 6, 7],
            "dma_budget": f"{len(pages)}x 3BPP staged dungeon template pages (indices 0..7 only)",
            "strict_gutters": True,
        },
    }
    upsert_manifest_asset(manifest, entry)
    ysync.export_asset(entry, root=REPO)
    return entry


def export_horse_mask_to_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    """Ensure Horse Form (`Masks/gfx/horse_sparse.4bpp`, !CurrentMask=$09) is editable in Yaze."""
    horse_pal_raw = (REPO / "Masks/gfx/horse_palette.bin").read_bytes()
    sp3_horse = list(struct.unpack("<7H", horse_pal_raw))
    link_sp7 = list(kit4.BUILTIN_PALETTES_BGR555["sp7_green_mail"])
    # Slots 0..8 = Link SP-7, Slots 9..15 = Horse SP-3[9..15] from horse_palette.bin
    combined_pal = link_sp7[:9] + sp3_horse
    pages = [
        {
            "offset": p * 2048,
            "hex": f"0x{p * 2048:04X}",
            "palette": "primary",
            "label": f"Horse Sparse Page {p} (y={p * 32}..{p * 32 + 31})",
        }
        for p in range(7)
    ]
    entry = {
        "id": "horse_form",
        "category": "masks",
        "label": "Horse Mount Form — Sparse Dictionary Sheet (7p 13.5 KB 4BPP, Bank $53)",
        "compiled_4bpp": "Masks/gfx/horse_sparse.4bpp",
        "compiled_extra": [],
        "editable_png": "Data/graphics/editable/horse_form/horse_form_editable.png",
        "yaze_4bpp_bin": "Data/graphics/editable/horse_form/horse_form_yaze_4bpp.bin",
        "yaze_pal": "Data/graphics/editable/horse_form/horse_form_yaze_palette.pal",
        "companion_pals": {},
        "generator_script": "Scripts/Generate/sync_yaze_editable_art.py",
        "sync_command": "python3 Scripts/Generate/sync_yaze_editable_art.py --import horse_form --from-yaze-4bpp",
        "palette_spec": {
            "primary": "horse_combined",
            "bgr555_words": combined_pal,
            "label": "Link SP-7[1..8] + Horse SP-3[9..15] (Masks/gfx/horse_palette.bin)",
            "editable_palette": False,
        },
        "tile_layout": {
            "kind": "linear_4bpp",
            "sheet_width": 128,
            "sheet_height": 224,
            "compiled_bytes": 13824,
            "pages": pages,
        },
        "guardrails": {
            "max_bytes": 13824,
            "allowed_indices": list(range(16)),
            "dma_budget": "13824 B sparse horse tile dictionary in Bank $53 (last 16 tiles padded 0)",
            "strict_gutters": True,
        },
    }
    upsert_manifest_asset(manifest, entry)
    ysync.export_asset(entry, root=REPO)
    return entry


def cmd_export_templates() -> int:
    manifest = ysync.load_manifest(MANIFEST_PATH)
    export_horse_mask_to_manifest(manifest)
    print("[ok] Registered horse_form (masks)")
    export_glacia_to_manifest(manifest)
    print("[ok] Registered glacia_droplets_cave (dungeon_kits, 6p 3BPP)")
    export_glacia_estate_to_manifest(manifest)
    print("[ok] Registered glacia_estate_timber (dungeon_kits, 5p 3BPP)")
    for kit_id, tpl in MC_WALL_TEMPLATES.items():
        export_mc_template(kit_id, tpl, manifest)
        print(f"[ok] Registered {kit_id} (dungeon_kits, distinct outer & inner corners)")
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"[ok] Updated {MANIFEST_PATH} ({len(manifest['assets'])} total assets)")
    return 0


def cmd_sync(kit_id: str) -> int:
    manifest = ysync.load_manifest(MANIFEST_PATH)
    entry = ysync.get_asset_entry(kit_id, manifest)
    bin_path = REPO / entry["yaze_4bpp_bin"]
    res = ysync.import_asset(entry, from_yaze_4bpp=bin_path, root=REPO)
    print(f"[ok] Synced {res['id']}: {res['compiled_bytes']} B ({res['detail']})")

    # If this kit has an active *.mc_kit.json (e.g., glacia_droplets_cave),
    # propagate the 6 Yaze pages straight back into its individual PNGs, .txt, .lz2, and kits.asm!
    spec_path = REPO / "Dungeons/Data/mc_kits" / f"{kit_id}.mc_kit.json"
    if spec_path.is_file():
        spec = json.loads(spec_path.read_text())
        edit_dir = REPO / spec["editable_dir"]
        ramps = mck.build_palette_ramps(spec)
        sheet_h = int(entry["tile_layout"]["sheet_height"])
        grid = kit4.decode_yaze_4bpp_sheet(bin_path.read_bytes(), expected_height=sheet_h)
        page_targets = [
            ("slot3_walls_editable.png", "Row5_HI"),
            ("slot6_walls_editable.png", "Row5_HI"),
            ("slot0_doors_editable.png", "Row2_HI"),
            ("slot2_doors_editable.png", "Row2_HI"),
            ("slot5_surrounds_editable.png", "Row2_LO"),
            ("anim5d_ice_editable.png", "Row7_LO"),
        ]
        for idx, (fname, rkey) in enumerate(page_targets):
            if (idx + 1) * 32 <= sheet_h:
                tiles = grid32_to_tiles64(grid, idx)
                mck.export_editable_png(tiles, ramps[rkey], edit_dir / fname)
        mck.repack_from_png(spec)
        subprocess.run(
            [sys.executable, str(REPO / "Scripts/Generate/gen_wall_profiles.py"), "build"],
            cwd=str(REPO),
            check=True,
        )
        print(f"[ok] Repacked active mc_kit '{kit_id}' and rebuilt wall_profiles.asm + kits.asm")
    return 0


def cmd_stage(
    new_id: str,
    template_id: str,
    label: str | None,
    register_profile: bool,
    room_hex: str | None,
) -> int:
    if not SAFE_ID_RE.match(new_id):
        raise ValueError(f"Invalid kit id '{new_id}' (must match {SAFE_ID_RE.pattern})")
    manifest = ysync.load_manifest(MANIFEST_PATH)
    existing_ids = {a["id"] for a in manifest["assets"]}
    if new_id in existing_ids:
        raise ValueError(f"Kit id '{new_id}' already exists in yaze_editable_manifest.json")

    out_dir = REPO / "Data/graphics/editable/mc_kits" / new_id
    out_dir.mkdir(parents=True, exist_ok=True)
    bin_rel = f"Data/graphics/editable/mc_kits/{new_id}/{new_id}_yaze_4bpp.bin"
    png_rel = f"Data/graphics/editable/mc_kits/{new_id}/{new_id}_editable.png"
    pal_rel = f"Data/graphics/editable/mc_kits/{new_id}/walls_row5.pal"
    words_out = REPO / "Dungeons/Data/wall_profiles" / f"{new_id}.words.json"

    if template_id == "blank":
        pages = [
            {"offset": 0, "hex": "0x0000", "palette": "primary", "label": "Slot 3 — Straight Walls & Diagonals ($0C0-$0FF)"},
            {"offset": 2048, "hex": "0x0800", "palette": "primary", "label": "Slot 6 — Outer & Inner Corners ($180-$1BF)"},
        ]
        raw_4bpp = bytes(4096)
        pal_words = make_pal16(PAL_TERRACOTTA)
        companion_pals: dict[str, str] = {}
        secondary_pals: dict[str, list[int]] = {}
        words_doc = build_template_words_json(new_id)
    else:
        tpl_entry = ysync.get_asset_entry(template_id, manifest)
        raw_4bpp = (REPO / tpl_entry["yaze_4bpp_bin"]).read_bytes()
        pages = json.loads(json.dumps(tpl_entry["tile_layout"]["pages"]))
        pal_words = list(ysync._entry_primary_palette_words(tpl_entry, root=REPO))
        companion_pals = {}
        secondary_pals = {}
        for comp_k, comp_rel in tpl_entry.get("companion_pals", {}).items():
            dst_comp = f"Data/graphics/editable/mc_kits/{new_id}/{Path(comp_rel).name}"
            companion_pals[comp_k] = dst_comp
            sec_raw = (REPO / comp_rel).read_bytes()
            secondary_pals[comp_k] = list(struct.unpack("<16H", sec_raw))
        # Locate template .words.json either in editable/mc_kits/<tpl>/ or Dungeons/Data/wall_profiles/
        cand_words = [
            REPO / f"Data/graphics/editable/mc_kits/{template_id}/{template_id}.words.json",
            REPO / f"Dungeons/Data/wall_profiles/{template_id}.words.json",
            REPO / "Dungeons/Data/wall_profiles/glacia_cave_art17.words.json",
        ]
        src_words = next((p for p in cand_words if p.is_file()), None)
        if src_words is not None:
            words_doc = json.loads(src_words.read_text())
            words_doc["profile"] = new_id
            words_doc["note"] = f"Staged from {template_id}; edit in Yaze Wall-Kit Studio -> Pattern Editor."
        else:
            words_doc = build_template_words_json(new_id)

    (REPO / bin_rel).write_bytes(raw_4bpp)
    words_out.write_text(json.dumps(words_doc, indent=1) + "\n")

    entry = {
        "id": new_id,
        "category": "dungeon_kits",
        "label": label or f"Staged Wall Kit: {new_id} (from {template_id})",
        "compiled_4bpp": bin_rel,
        "compiled_extra": [],
        "editable_png": png_rel,
        "yaze_4bpp_bin": bin_rel,
        "yaze_pal": pal_rel,
        "companion_pals": companion_pals,
        "generator_script": "Scripts/Generate/stage_wall_kit.py",
        "sync_command": f"python3 Scripts/Generate/stage_wall_kit.py sync {new_id}",
        "palette_spec": {
            "primary": f"{new_id}_row5",
            "bgr555_words": pal_words,
            "secondary": secondary_pals,
            "label": f"Wall Kit {new_id} Row 5 HI (3BPP indices 0-7)",
            "editable_palette": False,
        },
        "tile_layout": {
            "kind": "linear_4bpp",
            "sheet_width": 128,
            "sheet_height": len(pages) * 32,
            "compiled_bytes": len(raw_4bpp),
            "pages": pages,
        },
        "guardrails": {
            "max_bytes": len(raw_4bpp),
            "allowed_indices": [0, 1, 2, 3, 4, 5, 6, 7],
            "dma_budget": f"{len(pages)}x 3BPP staged dungeon kit pages (indices 0..7 only)",
            "strict_gutters": True,
        },
    }
    upsert_manifest_asset(manifest, entry)
    ysync.export_asset(entry, root=REPO)
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n")

    if register_profile:
        wp = json.loads(WALL_PROFILES_JSON.read_text())
        if not any(p["name"] == new_id for p in wp["profiles"]):
            next_id = max((int(p["id"]) for p in wp["profiles"]), default=0) + 1
            wp["profiles"].append({
                "id": next_id,
                "name": new_id,
                "words": f"{new_id}.words.json",
            })
        if room_hex:
            norm_room = f"{int(room_hex.lstrip('$').replace('0x', '').replace('0X', ''), 16):03X}"
            wp["groups"].append({
                "name": new_id,
                "kind": "room_group",
                "profile": new_id,
                "rooms": [norm_room],
            })
        WALL_PROFILES_JSON.write_text(json.dumps(wp, indent=1) + "\n")

    print(f"[ok] Staged wall kit '{new_id}' from '{template_id}' -> {words_out.relative_to(REPO)}")
    return 0


def render_tile8(tile: list[list[int]], pal_rgb: list[tuple[int, int, int]], fh: bool, fv: bool) -> Image.Image:
    im = Image.new("RGB", (8, 8))
    px = im.load()
    for y in range(8):
        sy = 7 - y if fv else y
        for x in range(8):
            sx = 7 - x if fh else x
            v = tile[sy][sx]
            px[x, y] = pal_rgb[v] if v < len(pal_rgb) else (0, 0, 0)
    return im


def cmd_preview_templates(out_png: Path) -> int:
    """Render a 2x2 proof sheet of all 4 MC templates showing BOTH outer corners AND an inner pillar!"""
    manifest = ysync.load_manifest(MANIFEST_PATH)
    cell_w, cell_h = 340, 290
    board = Image.new("RGB", (cell_w * 2 + 24, cell_h * 2 + 52), (18, 18, 26))
    dr = ImageDraw.Draw(board)
    dr.text(
        (16, 12),
        "YAZE GFX WORKFLOW — 4 STAGED MINISH CAP WALL KITS (VERIFIED OUTER $100-$103 + INNER $104-$107 CORNERS)",
        fill=(245, 225, 160),
    )

    for idx, kit_id in enumerate(MC_WALL_TEMPLATES.keys()):
        entry = ysync.get_asset_entry(kit_id, manifest)
        words = json.loads((REPO / f"Data/graphics/editable/mc_kits/{kit_id}/{kit_id}.words.json").read_text())["classes"]
        raw = (REPO / entry["yaze_4bpp_bin"]).read_bytes()
        grid = kit4.decode_yaze_4bpp_sheet(raw, expected_height=int(entry["tile_layout"]["sheet_height"]))
        slot3 = grid32_to_tiles64(grid, 0)
        slot6 = grid32_to_tiles64(grid, 1)
        pal_words = ysync._entry_primary_palette_words(entry, root=REPO)
        pal_rgb = [mck.bgr555_to_rgb(w) for w in pal_words]
        floor_rgb = pal_rgb[2]

        # Compose a 16x14 tile (128x112 px) mini-room:
        #   - Perimeter walls: $100/$102/$101/$103 outer corners + $001/$002/$061/$062 straight walls
        #   - Center 8x8 pillar: $107 (top-left of pillar = SE inner), $105 (top-right = SW inner),
        #     $106 (bottom-left = NE inner), $104 (bottom-right = NW inner) — proving true inner corners!
        room_im = Image.new("RGB", (16 * 8, 14 * 8), floor_rgb)

        def stamp_word(tx: int, ty: int, w_str: str) -> None:
            w = mck.parse_word(w_str)
            cid = w & 0x3FF
            fh = bool(w & 0x4000)
            fv = bool(w & 0x8000)
            if 0x0C0 <= cid < 0x100:
                t = slot3[cid - 0x0C0]
            elif 0x180 <= cid < 0x1C0:
                t = slot6[cid - 0x180]
            else:
                return
            room_im.paste(render_tile8(t, pal_rgb, fh, fv), (tx * 8, ty * 8))

        def stamp_corner(x0: int, y0: int, cls: str) -> None:
            ws = words[cls]
            for c in range(4):
                for r in range(4):
                    stamp_word(x0 + c, y0 + r, ws[c * 4 + r])

        # Perimeter outer corners
        stamp_corner(0, 0, "100")
        stamp_corner(12, 0, "102")
        stamp_corner(0, 10, "101")
        stamp_corner(12, 10, "103")
        # North & South walls
        for bx in (4, 6, 8, 10):
            for c in range(2):
                for r in range(4):
                    stamp_word(bx + c, r, words["001"][c * 4 + r])
                    stamp_word(bx + c, 10 + r, words["002"][c * 4 + r])
        # West & East walls
        for by in (4, 6, 8):
            for r in range(2):
                for c in range(4):
                    stamp_word(c, by + r, words["061"][r * 4 + c])
                    stamp_word(12 + c, by + r, words["062"][r * 4 + c])
        # Center pillar using TRUE INNER CORNERS ($107 TL, $105 TR, $106 BL, $104 BR -> wait:
        # $104 has ceiling top-left & floor bottom-right, so $104 is the BR corner of a solid pillar!)
        stamp_corner(4, 3, "107")   # TL of pillar: floor on top & left, ceiling at BR
        stamp_corner(8, 3, "105")   # TR of pillar: floor on top & right, ceiling at BL
        stamp_corner(4, 7, "106")   # BL of pillar: floor on bottom & left, ceiling at TR
        stamp_corner(8, 7, "104")   # BR of pillar: floor on bottom & right, ceiling at TL

        gx, gy = idx % 2, idx // 2
        px0 = 12 + gx * cell_w
        py0 = 40 + gy * cell_h
        dr.rectangle([px0, py0, px0 + cell_w - 8, py0 + cell_h - 8], outline=(80, 90, 110), fill=(26, 28, 38))
        dr.text((px0 + 10, py0 + 8), f"{kit_id} ({MC_WALL_TEMPLATES[kit_id]['donor']})", fill=(170, 245, 200))
        dr.text((px0 + 10, py0 + 24), "Outer room corners ($100-$103) + Inner center pillar ($104-$107)", fill=(200, 205, 220))
        zoomed = room_im.resize((room_im.width * 2, room_im.height * 2), Image.NEAREST)
        board.paste(zoomed, (px0 + (cell_w - 8 - zoomed.width) // 2, py0 + 46))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_png)
    print(f"[ok] Saved template verification board: {out_png}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Stage and sync Minish Cap dungeon wall kits for Yaze.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("export-templates", help="Export Glacia + 4 MC templates + Horse mask to yaze_editable_manifest.json")
    p_sync = sub.add_parser("sync", help="Sync a Yaze-edited dungeon_kits asset back to PNG and active kit streams")
    p_sync.add_argument("kit_id")
    p_stage = sub.add_parser("stage", help="Stage a brand-new wall GFX type from a template")
    p_stage.add_argument("--id", required=True, dest="new_id")
    p_stage.add_argument("--template", default="mc_mine_timber")
    p_stage.add_argument("--label", default=None)
    p_stage.add_argument("--register-profile", action="store_true")
    p_stage.add_argument("--room", default=None)
    p_prev = sub.add_parser("preview-templates", help="Render visual proof sheet of all 4 MC templates")
    p_prev.add_argument("out_png", type=Path)

    args = ap.parse_args()
    if args.cmd == "export-templates":
        return cmd_export_templates()
    if args.cmd == "sync":
        return cmd_sync(args.kit_id)
    if args.cmd == "stage":
        return cmd_stage(args.new_id, args.template, args.label, args.register_profile, args.room)
    if args.cmd == "preview-templates":
        return cmd_preview_templates(args.out_png)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
