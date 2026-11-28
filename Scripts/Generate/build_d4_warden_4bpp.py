#!/usr/bin/env python3
"""Build SNES 4BPP D4 Pressure Warden assets & side-face color fix proof board.

Reads `Data/graphics/d4_zora/atlas-DF..E2.txt` and `frames.json`, preserves 100%
of existing tile IDs, shared Protector tiles, dimensions (`128x128` = `8,192 B`),
and OAM frame geometry across all 64 frames while upgrading Warden armor/skull/
hydro/anchor tiles to dual 15-color SNES 4BPP (`warden_armor` + `warden_iron`).

Root-cause fix vs `build_kydrog_warden_minecart_4bpp.py`:
  1. `right_walk_0..3` / `left_walk_0..3` ("Side Stride") assemble their upper
     head+torso from `char 44` (`0x2C`) and `char 64` (`0x40`), which are tagged
     `"part": "side_base"` in `frames.json` rather than `"head"`. Previously
     `side_base` was excluded from `is_skull` and routed to brass highlight `10`,
     turning the entire side-walk skull yellow brass instead of ivory bone (`9`/`6`).
  2. `weapon_arm` (`0, 14, 36, 100, 198`) and `char 160` + `char 64` rows 10..14
     are skeletal bone arms/hands (`6`/`9`), previously misclassified as brass (`10`).
  3. Raw 128x128 neighbor checks crossed unrelated 16x16 OAM tile borders (e.g.
     `char 44` row 15 read into `char 76` `warden_iron` below it instead of `char 64`).
     Neighbor checks now respect 16x16 OAM cell boundaries with explicit `44<->64`
     vertical continuity.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[2]
GENERATE_DIR = REPO_ROOT / "Scripts" / "Generate"
if str(GENERATE_DIR) not in sys.path:
    sys.path.insert(0, str(GENERATE_DIR))

import sheet_codec  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402

PREVIEW_PATH = Path(
    "/Users/scawful/.gemini/antigravity/brain/"
    "59fa44d7-c7e9-4216-b0c5-9723deaa62f9/media/d4_warden_side_face_fix_preview.png"
)

WARDEN_4BPP = REPO_ROOT / "Data" / "graphics" / "bosses" / "d4_pressure_warden.4bpp"
WARDEN_ARMOR_PAL = REPO_ROOT / "Data" / "graphics" / "bosses" / "d4_pressure_warden_armor.pal"
WARDEN_IRON_PAL = REPO_ROOT / "Data" / "graphics" / "bosses" / "d4_pressure_warden_iron.pal"
WARDEN_EDIT_DIR = REPO_ROOT / "Data" / "graphics" / "editable" / "d4_pressure_warden"

WARDEN_ARMOR_3BPP_WORDS: tuple[int, ...] = (
    0x0000, 0x0C63, 0x0CCA, 0x1172, 0x229B, 0x3AB7, 0x5BBE, 0x18D2,
)
WARDEN_IRON_3BPP_WORDS: tuple[int, ...] = (
    0x0000, 0x0C63, 0x2929, 0x4E73, 0x0CCA, 0x1172, 0x3AB7, 0x5BBE,
)
WARDEN_4BPP_SHARED_8_TO_15: list[kit.Rgb] = [
    (8, 8, 16),       # 8: deep iron-black ink outline (frees 1 for suit creases)
    (255, 246, 214),  # 9: pure ivory skull highlight
    (255, 208, 82),   # 10: burnished specular brass dome/pauldron shine
    (96, 16, 24),     # 11: deep crimson kilt shadow
    (204, 42, 48),    # 12: bright crimson kilt fold
    (24, 112, 108),   # 13: deep verdigris patina / tank shadow
    (56, 232, 196),   # 14: glowing hydro-pressure cyan-jade (tank/steam/gauge)
    (180, 214, 246),  # 15: cold forged steel specular (anchor/chain/rivets)
]
WARDEN_ARMOR_4BPP_RGB: list[kit.Rgb] = [
    *[kit.bgr555_to_rgb(w) for w in WARDEN_ARMOR_3BPP_WORDS],
    *WARDEN_4BPP_SHARED_8_TO_15,
]
WARDEN_IRON_4BPP_RGB: list[kit.Rgb] = [
    *[kit.bgr555_to_rgb(w) for w in WARDEN_IRON_3BPP_WORDS],
    *WARDEN_4BPP_SHARED_8_TO_15,
]
WARDEN_ARMOR_4BPP_WORDS = (
    0x0000,
    *[kit.rgb_to_bgr555(*c) for c in WARDEN_ARMOR_4BPP_RGB[1:]],
)
WARDEN_IRON_4BPP_WORDS = (
    0x0000,
    *[kit.rgb_to_bgr555(*c) for c in WARDEN_IRON_4BPP_RGB[1:]],
)

# Exact tile-role classifications in atlas-DF..E2 (16x16 OAM cells)
SKULL_HEAD_CHARS = {2, 44, 102, 204}
BONE_ARM_CHARS = {0, 14, 36, 100, 108, 160, 174, 198, 200}

# Ghastly spectral pressure-aura wisps (index 13 = deep jade, index 14 = glowing seafoam)
# placed in empty border space of attack-only & nozzle/steam cells so skull/brass/kilt stay crisp.
SPECTRAL_AURA_WISPS: dict[int, tuple[tuple[int, int, int], ...]] = {
    # Hydro Vent clouds (38, 40): drifting spectral wisps around billowing steam
    38: ((1, 2, 13), (2, 1, 14), (11, 2, 13), (12, 5, 13), (3, 7, 13), (10, 9, 13), (5, 13, 14)),
    40: ((1, 1, 13), (0, 3, 13), (11, 1, 14), (13, 4, 13), (2, 8, 13), (12, 9, 13), (4, 12, 14)),
    # Front tank top nozzle (138 armor, 140 iron): subtle pressurized spectral vapor
    138: ((5, 0, 13), (6, 0, 14), (7, 1, 13), (9, 2, 14)),
    140: ((4, 0, 13), (5, 1, 14), (8, 0, 13)),
    # Side tank top valve (8 armor): subtle escaping jade steam wisp
    8: ((6, 0, 13), (7, 1, 14), (8, 2, 13)),
    # Attack-only Anchor Windup (98): spectral aura enveloping swung anchor blades
    98: (
        (3, 0, 13), (4, 0, 14), (2, 1, 13), (1, 2, 14), (0, 4, 13),
        (0, 7, 13), (1, 9, 14), (2, 11, 13), (3, 12, 14), (4, 13, 13),
        (9, 1, 13), (11, 2, 14), (13, 3, 13), (13, 9, 13), (11, 10, 14),
    ),
    # Attack-only Overhead Anchor Held (142): ghastly aura along raised flukes & crown
    142: (
        (3, 0, 13), (7, 0, 13), (2, 1, 14), (8, 1, 14),
        (0, 3, 13), (10, 3, 13), (0, 7, 14), (11, 7, 14),
        (1, 9, 13), (10, 9, 13), (3, 12, 13), (8, 12, 13),
    ),
    # Attack-only Floor Impact Crack (42): spectral ground shockwave wisps
    42: (
        (1, 1, 13), (2, 0, 14), (12, 0, 14), (13, 1, 13),
        (0, 4, 13), (14, 4, 13), (3, 7, 14), (11, 7, 14),
    ),
    # Attack-only Raised Gauntlet & Windup Arms (108, 110, 100, 174, 0, 14, 36): subtle spectral trail
    108: ((0, 0, 13), (1, 0, 14), (9, 1, 13), (10, 2, 14), (9, 5, 13)),
    110: ((0, 1, 13), (7, 0, 14), (8, 2, 13)),
    100: ((0, 0, 13), (4, 0, 14), (10, 2, 13), (9, 5, 14)),
    174: ((1, 0, 13), (10, 1, 14), (11, 3, 13)),
    0: ((3, 0, 13), (4, 1, 14), (8, 4, 13), (9, 6, 14)),
    14: ((3, 1, 13), (4, 0, 14), (11, 2, 13), (8, 5, 14)),
    36: ((5, 0, 13), (12, 1, 14), (11, 3, 13), (2, 5, 14)),
}


def load_warden_base_grid() -> kit.Grid:
    before: kit.Grid = []
    for name in ("atlas-DF.txt", "atlas-E0.txt", "atlas-E1.txt", "atlas-E2.txt"):
        before.extend(
            sheet_codec.text_to_grid((REPO_ROOT / "Data" / "graphics" / "d4_zora" / name).read_text())
        )
    return before


def _warden_tile_parts() -> dict[int, set[tuple[str, str]]]:
    data = json.loads((REPO_ROOT / "Data" / "graphics" / "d4_zora" / "frames.json").read_text())
    roles: dict[int, set[tuple[str, str]]] = {}
    for fdata in data["frames"].values():
        for entry in fdata["oam"]:
            roles.setdefault(entry["char"], set()).add(
                (entry["palette"], entry.get("part", ""))
            )
    return roles


def _cell_neighbors4(
    grid: kit.Grid,
    tx: int,
    ty: int,
    xx: int,
    yy: int,
    *,
    top_link: tuple[int, int] | None = None,
    bottom_link: tuple[int, int] | None = None,
    right_link: tuple[int, int] | None = None,
) -> tuple[int, int, int, int]:
    """Read 4-neighbors clamped strictly inside a 16x16 OAM sprite cell (no cross-tile bleed)."""
    gx, gy = tx + xx, ty + yy
    if yy > 0:
        u = grid[gy - 1][gx]
    elif top_link is not None:
        u = grid[top_link[1] + 15][top_link[0] + xx]
    else:
        u = 0

    if yy < 15:
        d = grid[gy + 1][gx]
    elif bottom_link is not None:
        d = grid[bottom_link[1]][bottom_link[0] + xx]
    else:
        d = 0

    l = grid[gy][gx - 1] if xx > 0 else 0

    if xx < 15:
        r = grid[gy][gx + 1]
    elif right_link is not None:
        r = grid[right_link[1] + yy][right_link[0]]
    else:
        r = 0

    return u, d, l, r


def _is_bone_pixel(char_id: int, xx: int, yy: int) -> bool:
    """Return True if pixel (xx, yy) inside a warden_armor 16x16 cell is skull/skeletal bone."""
    if char_id in (44, 102, 204):
        return True
    if char_id == 2:
        # Row 10 col 12 (`234643`) is the brass collar glint; everything else in char 2 is skull
        return not (yy == 10 and xx >= 11)
    if char_id == 64:
        # Side walk lower cell: rows 0..2 cols 0..10 = skull jaw; rows 9..15 = skeletal forearm/hand;
        # col 15 row 1 = brass shoulder glint connecting to char 66
        if yy <= 2 and xx <= 10:
            return True
        if yy >= 9:
            return True
        return False
    if char_id in BONE_ARM_CHARS:
        return True
    return False


def build_warden_grids_v1_buggy() -> tuple[kit.Grid, kit.Grid]:
    """Reproduce original v1 logic for Side Stride Before vs Fixed comparison."""
    before = load_warden_base_grid()
    after = [row[:] for row in before]
    roles = _warden_tile_parts()

    def _raw_nb4(x: int, y: int) -> tuple[int, int, int, int]:
        u = before[y - 1][x] if y > 0 else 0
        d = before[y + 1][x] if y + 1 < 128 else 0
        l = before[y][x - 1] if x > 0 else 0
        r = before[y][x + 1] if x + 1 < 128 else 0
        return u, d, l, r

    for char_id, pal_parts in roles.items():
        if not any(p in ("warden_armor", "warden_iron") for p, _ in pal_parts):
            continue
        is_iron = all(p == "warden_iron" for p, _ in pal_parts)
        parts = {part for _, part in pal_parts}
        is_skull = "head" in parts or "right_arm" in parts
        is_tank_steam = bool(parts & {"tank", "hose", "back_tank", "vent_steam"})
        is_hips = "hips" in parts or "side_base" in parts

        tx = (char_id & 0x0F) * 8
        ty = (char_id >> 4) * 8
        for yy in range(16):
            for xx in range(16):
                gx, gy = tx + xx, ty + yy
                if gx >= 128 or gy >= 128:
                    continue
                v = before[gy][gx]
                if v == 0:
                    continue
                u, d, l, r = _raw_nb4(gx, gy)
                if v == 1:
                    if 0 in (u, d, l, r):
                        after[gy][gx] = 8
                elif "vent_steam" in parts:
                    after[gy][gx] = 14 if v in (5, 6) else 13
                elif is_iron:
                    if is_tank_steam and v in (3, 7):
                        after[gy][gx] = 14 if (3 <= xx <= 12 and 4 <= yy <= 11 and u == v and d == v) else 15
                    elif v == 3 and (u in (1, 0, 2) or l in (1, 0, 2)):
                        after[gy][gx] = 15
                    elif v == 6 and not is_tank_steam:
                        after[gy][gx] = 10
                else:
                    if v == 6:
                        if is_skull and (u in (1, 0, 5) or l in (1, 0, 5)):
                            after[gy][gx] = 9
                        elif not is_skull:
                            after[gy][gx] = 10
                    elif v == 4:
                        if u == 1 or l == 1:
                            after[gy][gx] = 10
                    elif v == 7 and is_hips:
                        after[gy][gx] = 11 if (d in (1, 0) or r in (1, 0)) else 12
                    elif is_tank_steam and v in (4, 5):
                        after[gy][gx] = 14 if v == 5 else 13
                    elif "chest" in parts and (6 <= xx <= 9 and 5 <= yy <= 9) and v in (4, 5, 6):
                        after[gy][gx] = 14 if v == 6 else 13

    return before, after


_HEX_MAP = {
    ".": None,
    **{str(i): i for i in range(10)},
    "A": 10,
    "B": 11,
    "C": 12,
    "D": 13,
    "E": 14,
    "F": 15,
}

# Approved Option C: Vintage Brass Diver Helmet overlays across all 4 head cells
# (A/4/3/2 burnished brass dome, F steel rivets, D/E glowing 13/14 jade viewport grille, 8 iron ink)
_DIVER_HELMET_PATCHES: tuple[tuple[int, int, tuple[str, ...]], ...] = (
    # char 102: Front Diver Helmet (front_walk_*, front_vent, front_slam_*)
    (
        102,
        0,
        (
            "....88A8........",
            "..88AA4388......",
            ".8AAF444328.....",
            ".8A448884328....",
            "8A488EDE88328...",
            "848ED8E8DE838...",
            "84888E8E88838...",
            "848ED8D8DD828...",
            "83888D8D88828...",
            "8328888888328...",
            ".8F33AAA43F8....",
            ".83344433228....",
            "..888888888.....",
        ),
    ),
    # char 44 + char 64 rows 0..2: Side Stride Diver Helmet (faces RIGHT, porthole right cols 10..15)
    (
        44,
        6,
        (
            "........88A88...",
            "......88AA4328..",
            ".....8AAF443328.",
            "....8A4448884328",
            "....84F48EDE8328",
            "....8448ED8E8228",
            "....8348ED8D8228",
            "....83388DDD828.",
            "....8F334888428.",
            ".....8833AAA328.",
        ),
    ),
    (
        64,
        0,
        (
            ".....8833AA4328.",
            ".....88223344328",
            "......8888888...",
        ),
    ),
    # char 2: Side Charge / Slam Diver Helmet (faces RIGHT)
    (
        2,
        1,
        (
            ".....88A88......",
            "...88AA4328.....",
            "..8AAF443328....",
            "..8A448884328...",
            "..84F8EDE8328...",
            "..8348ED8E828...",
            "..83388DDD828...",
            "..8F334888428...",
            "...8833AAA328...",
            "...8888888888...",
        ),
    ),
    # char 204: Rear Diver Helmet (rear_walk_*, rear_vent) w/ riveted brass plate & jade status strip
    (
        204,
        0,
        (
            "....88A8........",
            "..88AA4388......",
            ".8AAF444328.....",
            ".8A443334328....",
            "8A44F444F3328...",
            "8444333333328...",
            "844F3DEDE3328...",
            "8333333333228...",
            "833F3AAA43F28...",
            ".83344433228....",
            "..822AAA328.....",
            "...8833328......",
            "....88888.......",
        ),
    ),
)


def _apply_vintage_brass_diver_helmet(grid: kit.Grid) -> None:
    """Replace Warden skull head cells (102, 44/64, 2, 204) with Option C Vintage Brass Diver Helmet."""
    for char_id, oy, rows in _DIVER_HELMET_PATCHES:
        tx, ty = (char_id & 0x0F) * 8, (char_id >> 4) * 8
        for r_i, line in enumerate(rows):
            for c_i, ch in enumerate(line):
                v = _HEX_MAP[ch]
                if v is not None:
                    grid[ty + oy + r_i][tx + c_i] = v


def build_warden_grids(*, apply_diver_helmet: bool = True) -> tuple[kit.Grid, kit.Grid]:
    """Return (before_3bpp_grid_128x128, fixed_4bpp_grid_128x128) for D4 Warden."""
    before = load_warden_base_grid()
    after = [row[:] for row in before]
    roles = _warden_tile_parts()

    # Explicit OAM continuity links for side-walk split cells (char 44 <-> 46 / 64)
    cell_links: dict[int, dict[str, tuple[int, int]]] = {
        44: {"bottom_link": (0, 32), "right_link": (112, 16)},  # 44 -> 64 below, 46 right
        64: {"top_link": (96, 16), "right_link": (16, 32)},      # 64 -> 44 above, 66 right
    }

    for char_id, pal_parts in roles.items():
        # Never touch shared Protector tiles; upgrade only Warden tiles
        if not any(p in ("warden_armor", "warden_iron") for p, _ in pal_parts):
            continue
        is_iron = all(p == "warden_iron" for p, _ in pal_parts)
        parts = {part for _, part in pal_parts}
        is_tank_steam = bool(parts & {"tank", "hose", "back_tank", "vent_steam"})
        is_hips = "hips" in parts or "side_base" in parts

        tx = (char_id & 0x0F) * 8
        ty = (char_id >> 4) * 8
        links = cell_links.get(char_id, {})

        for yy in range(16):
            for xx in range(16):
                gx, gy = tx + xx, ty + yy
                if gx >= 128 or gy >= 128:
                    continue
                v = before[gy][gx]
                if v == 0:
                    continue
                u, d, l, r = _cell_neighbors4(before, tx, ty, xx, yy, **links)

                if v == 1:
                    # Deep iron ink on outer boundary; keep 1 for interior suit creases
                    if 0 in (u, d, l, r):
                        after[gy][gx] = 8
                elif "vent_steam" in parts:
                    # Dual-green billowing spectral steam:
                    #   13 = deep jade outer/underside puff shadow & curl crease
                    #   14 = glowing seafoam inner core highlight
                    if v == 5:
                        after[gy][gx] = 13
                    elif v == 6:
                        is_rim_shadow = (d in (0, 1, 5) or r in (0, 1, 5) or yy in (4, 8))
                        after[gy][gx] = 13 if is_rim_shadow else 14
                    else:
                        after[gy][gx] = 13
                elif is_iron:
                    if is_tank_steam and v in (3, 7):
                        after[gy][gx] = 14 if (3 <= xx <= 12 and 4 <= yy <= 11 and u == v and d == v) else 15
                    elif v == 3 and (u in (1, 0, 2) or l in (1, 0, 2)):
                        after[gy][gx] = 15
                    elif v == 6 and not is_tank_steam:
                        after[gy][gx] = 10
                else:
                    # warden_armor: skull/bone vs brass armor vs crimson kilt vs pressure chest
                    is_bone = _is_bone_pixel(char_id, xx, yy)
                    if v == 6:
                        if is_bone:
                            # Consistent ivory bone across ALL front/side/rear skulls & bone arms:
                            # Pure ivory highlight (9) on top/left lit bone crown & brow edges;
                            # warm ivory (6) on lower/interior jaw & shaded bone planes (NEVER brass 10!)
                            is_lit_bone = (
                                u in (1, 0, 5)
                                or l in (1, 0, 5)
                                or (char_id in SKULL_HEAD_CHARS and d not in (2, 3, 4) and yy <= 10)
                            )
                            after[gy][gx] = 9 if is_lit_bone else 6
                        elif "floor_crack" in parts:
                            after[gy][gx] = 14  # glowing spectral energy inside floor fissure!
                        else:
                            after[gy][gx] = 10  # burnished specular brass shine
                    elif v == 4:
                        if is_bone:
                            # Keep facial brow/cheek shadow warm tan-bone (4) rather than specular brass (10)
                            after[gy][gx] = 4
                        elif u == 1 or l == 1:
                            after[gy][gx] = 10  # upper brass bevel
                    elif v == 7 and is_hips:
                        after[gy][gx] = 11 if (d in (1, 0) or r in (1, 0)) else 12
                    elif is_tank_steam and v in (4, 5):
                        after[gy][gx] = 14 if v == 5 else 13
                    elif "chest" in parts and (6 <= xx <= 9 and 5 <= yy <= 9) and v in (4, 5, 6):
                        after[gy][gx] = 14 if v == 6 else 13
                    elif "floor_crack" in parts and v in (3, 4, 5):
                        after[gy][gx] = 13

        # Apply ghastly spectral aura wisps in empty margin pixels of attack/vent/nozzle cells
        for wx, wy, wval in SPECTRAL_AURA_WISPS.get(char_id, ()):
            gx, gy = tx + wx, ty + wy
            if 0 <= gx < 128 and 0 <= gy < 128 and before[gy][gx] == 0:
                after[gy][gx] = wval

    if apply_diver_helmet:
        _apply_vintage_brass_diver_helmet(after)

    return before, after


def _assemble_warden_frame(
    sheet: kit.Grid,
    armor_pal: list[kit.Rgb],
    iron_pal: list[kit.Rgb],
    frames_dict: dict,
    frame_name: str,
) -> Image.Image:
    im = Image.new("RGBA", (64, 68), (0, 0, 0, 0))
    for entry in reversed(frames_dict[frame_name]["oam"]):
        cid = entry["char"]
        ox = entry["x"]
        oy = entry["y"]
        hf = bool(entry.get("flip_x", False))
        pal = iron_pal if entry["palette"] == "warden_iron" else armor_pal
        tx = (cid & 0x0F) * 8
        ty = (cid >> 4) * 8
        for yy in range(16):
            for xx in range(16):
                sx = tx + (15 - xx if hf else xx)
                sy = ty + yy
                if 0 <= sy < 128 and 0 <= sx < 128:
                    v = sheet[sy][sx]
                    if v:
                        px_x, px_y = 18 + ox + xx, 16 + oy + yy
                        if 0 <= px_x < 64 and 0 <= px_y < 68:
                            im.putpixel((px_x, px_y), (*pal[v], 255))
    return im


def _scaled_paste(board: Image.Image, sp: Image.Image, x: int, y: int, scale: int) -> None:
    up = sp.resize((sp.width * scale, sp.height * scale), Image.NEAREST)
    board.paste(up, (x, y), up)


def build_preview(
    wd_before: kit.Grid,
    wd_skull_94bd: kit.Grid,
    wd_diver: kit.Grid,
    out_path: Path = PREVIEW_PATH,
) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    frames_dict = json.loads((REPO_ROOT / "Data" / "graphics" / "d4_zora" / "frames.json").read_text())["frames"]
    pal3_armor = kit.palette_words_to_rgb(list(WARDEN_ARMOR_3BPP_WORDS) + [0] * 8)
    pal3_iron = kit.palette_words_to_rgb(list(WARDEN_IRON_3BPP_WORDS) + [0] * 8)

    board = Image.new("RGB", (1340, 680), (16, 18, 26))
    draw = ImageDraw.Draw(board)
    draw.text(
        (20, 14),
        "D4 PRESSURE WARDEN: APPROVED OPTION C VINTAGE BRASS DIVER HELMET (d4_pressure_warden.4bpp | 8,192 B)",
        fill=(255, 224, 140),
    )
    draw.text(
        (20, 32),
        "Riveted brass diver helmet (10/4/3/2, rivets F) + glowing 13/14 jade viewport grille across Front, Side Stride, Side Charge & Rear, keeping 94bd2a4c1 body/vent/aura.",
        fill=(185, 200, 220),
    )

    # Top Band: Left = Legacy 3BPP + 94bd2a4c1 Ivory Skull | Right = Official Diver Helmet Across All 4 Directions
    draw.rectangle([20, 56, 400, 412], fill=(24, 28, 38), outline=(92, 108, 142))
    draw.text((32, 66), "1. REFERENCE: 3BPP BEFORE vs 94bd2a4c1 SKULL", fill=(165, 208, 255))
    ref_poses = [
        ("3BPP Front", "front_walk_0", wd_before, pal3_armor, pal3_iron),
        ("Skull Front", "front_walk_0", wd_skull_94bd, WARDEN_ARMOR_4BPP_RGB, WARDEN_IRON_4BPP_RGB),
    ]
    for i, (lbl, fname, gr, pa, pi) in enumerate(ref_poses):
        sp = _assemble_warden_frame(gr, pa, pi, frames_dict, fname)
        bx = 34 + i * 180
        draw.rectangle([bx, 90, bx + 168, 372], fill=(32, 36, 48), outline=(56, 66, 84))
        _scaled_paste(board, sp, bx + 20, 102, 2)
        draw.text((bx + 42, 242), lbl, fill=(224, 232, 240))
        head_crop = sp.crop((12, 12, 52, 42))
        draw.rectangle([bx + 24, 266, bx + 144, 356], fill=(22, 26, 36), outline=(48, 56, 72))
        _scaled_paste(board, head_crop, bx + 44, 280, 2)
    draw.text((34, 384), "Original brass body, anchor & vent/aura preserved 100%", fill=(180, 200, 224))

    draw.rectangle([416, 56, 1320, 412], fill=(24, 32, 40), outline=(204, 172, 84))
    draw.text((428, 66), "2. OFFICIAL DIVER HELMET SHEET: ALL 4 HEAD DIRECTIONS (char 102 / 44+64 / 2 / 204)", fill=(255, 224, 132))
    diver_dirs = [
        ("Front Idle", "front_walk_0"),
        ("Side Stride", "right_walk_0"),
        ("Side Charge", "right_charge_stride_a"),
        ("Rear Walk", "rear_walk_0"),
    ]
    for i, (lbl, fname) in enumerate(diver_dirs):
        sp = _assemble_warden_frame(wd_diver, WARDEN_ARMOR_4BPP_RGB, WARDEN_IRON_4BPP_RGB, frames_dict, fname)
        bx = 432 + i * 220
        draw.rectangle([bx, 90, bx + 204, 372], fill=(32, 38, 48), outline=(72, 118, 106))
        _scaled_paste(board, sp, bx + 38, 102, 2)
        draw.text((bx + 62, 242), lbl, fill=(225, 244, 234))
        head_crop = sp.crop((12, 12, 52, 42))
        draw.rectangle([bx + 42, 266, bx + 162, 356], fill=(22, 26, 36), outline=(56, 88, 82))
        _scaled_paste(board, head_crop, bx + 62, 280, 2)
    draw.text((428, 384), "FIXED: Riveted brass diving dome (10/4/3/2) + glowing 13/14 jade porthole grille + rear gauge strip", fill=(165, 238, 195))

    # Bottom Band: All Action Poses w/ Diver Helmet + Dual-Green Hydro Vent + Spectral Aura
    draw.rectangle([20, 426, 1320, 662], fill=(24, 28, 38), outline=(72, 138, 124))
    draw.text(
        (32, 436),
        "3. FULL ACTION & ATTACK POSES (Hydro Vent + Windup + Anchor Held + Anchor Strike + Slam Stuck + 4x Dual-Green Vent)",
        fill=(145, 240, 212),
    )

    extra = [
        ("Hydro Vent", "front_vent", wd_diver),
        ("Windup (Aura)", "front_slam_windup", wd_diver),
        ("Anchor Held", "front_slam_held", wd_diver),
        ("Anchor Strike", "front_slam_strike", wd_diver),
        ("Slam Stuck", "front_slam_stuck", wd_diver),
    ]
    for i, (lbl, fname, grid) in enumerate(extra):
        sp = _assemble_warden_frame(grid, WARDEN_ARMOR_4BPP_RGB, WARDEN_IRON_4BPP_RGB, frames_dict, fname)
        px = 38 + i * 164
        _scaled_paste(board, sp, px, 468, 2)
        draw.text((px + 18, 608), lbl, fill=(210, 232, 228))

    vent_crop = _assemble_warden_frame(wd_diver, WARDEN_ARMOR_4BPP_RGB, WARDEN_IRON_4BPP_RGB, frames_dict, "front_vent").crop((34, 8, 58, 32))
    draw.rectangle([886, 468, 994, 576], fill=(18, 22, 32), outline=(64, 128, 112))
    _scaled_paste(board, vent_crop, 892, 474, 4)
    draw.text((886, 584), "4x Vent (13+14)", fill=(155, 238, 215))

    draw.text((1020, 472), "warden_armor 4BPP (15c):", fill=(215, 225, 235))
    for i in range(1, 16):
        sx = 1020 + (i - 1) * 19
        draw.rectangle([sx, 496, sx + 16, 520], fill=WARDEN_ARMOR_4BPP_RGB[i], outline=(70, 78, 92))
        draw.text((sx + 5, 524), f"{i:X}", fill=(170, 180, 196))

    draw.text((1020, 552), "warden_iron 4BPP (15c):", fill=(215, 225, 235))
    for i in range(1, 16):
        sx = 1020 + (i - 1) * 19
        draw.rectangle([sx, 576, sx + 16, 600], fill=WARDEN_IRON_4BPP_RGB[i], outline=(70, 78, 92))

    board.save(out_path)


def export_all() -> tuple[bytes, bytes]:
    _, wd_after = build_warden_grids()
    compiled_bytes = 8192
    linear_4bpp = kit.sheet_to_linear_4bpp(
        wd_after, compiled_bytes=compiled_bytes, allowed_indices=range(16)
    )
    yaze_bin = kit.encode_yaze_4bpp_sheet(wd_after)
    armor_pal_b = kit.encode_bgr555_pal(WARDEN_ARMOR_4BPP_WORDS)
    iron_pal_b = kit.encode_bgr555_pal(WARDEN_IRON_4BPP_WORDS)

    WARDEN_4BPP.parent.mkdir(parents=True, exist_ok=True)
    WARDEN_EDIT_DIR.mkdir(parents=True, exist_ok=True)

    WARDEN_4BPP.write_bytes(linear_4bpp)
    WARDEN_ARMOR_PAL.write_bytes(armor_pal_b)
    WARDEN_IRON_PAL.write_bytes(iron_pal_b)

    (WARDEN_EDIT_DIR / "d4_pressure_warden_yaze_4bpp.bin").write_bytes(yaze_bin)
    (WARDEN_EDIT_DIR / "d4_pressure_warden_yaze_palette.pal").write_bytes(armor_pal_b)
    (WARDEN_EDIT_DIR / "d4_pressure_warden_iron_palette.pal").write_bytes(iron_pal_b)

    strip_pal = kit.make_unique_strip_palette(WARDEN_ARMOR_4BPP_WORDS)
    kit.save_editable_png(wd_after, WARDEN_EDIT_DIR / "d4_pressure_warden_editable.png", strip_pal, include_strip=True)
    return linear_4bpp, yaze_bin


def check_all() -> None:
    _, wd_after = build_warden_grids()
    raw_4bpp = WARDEN_4BPP.read_bytes()
    raw_yaze = (WARDEN_EDIT_DIR / "d4_pressure_warden_yaze_4bpp.bin").read_bytes()
    assert len(raw_4bpp) == 8192
    assert len(raw_yaze) == 8192
    assert len(WARDEN_ARMOR_PAL.read_bytes()) == 32
    assert len(WARDEN_IRON_PAL.read_bytes()) == 32
    assert kit.linear_4bpp_to_sheet(raw_4bpp, sheet_height=128) == wd_after
    png_grid = kit.decode_editable_png(
        WARDEN_EDIT_DIR / "d4_pressure_warden_editable.png",
        128,
        kit.palette_words_to_rgb(WARDEN_ARMOR_4BPP_WORDS),
    )
    assert png_grid == wd_after
    assert kit.encode_yaze_4bpp_sheet(png_grid) == raw_yaze
    assert kit.sheet_to_linear_4bpp(png_grid, compiled_bytes=8192, allowed_indices=range(16)) == raw_4bpp
    print(f"D4 Pressure Warden 4BPP check PASS ({len(raw_4bpp)} B)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify round-trips & sizes without writing")
    parser.add_argument("--preview", type=Path, default=PREVIEW_PATH, help="Output proof board PNG")
    args = parser.parse_args()

    if not args.check:
        export_all()
        wd_before, wd_skull_94bd = build_warden_grids(apply_diver_helmet=False)
        _, wd_diver = build_warden_grids(apply_diver_helmet=True)
        build_preview(wd_before, wd_skull_94bd, wd_diver, args.preview)
        print(f"Exported D4 Warden Diver Helmet 4BPP (8,192 B) + preview {args.preview}")

    check_all()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
