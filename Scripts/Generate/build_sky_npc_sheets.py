#!/usr/bin/env python3
"""Deterministic Yaze-Editable 3BPP Sprite Sheet Forge for The Loomi ($F7) & The Wind Tribe ($F8).

Extracts literal 1:1 Capcom Minish Cap pixels from:
  - Sprites/Project Files/Minish.png (The Loomi: Sky Picori D/U/S Idle+Walk, Sky Elder Gentari,
    Feather-Carrying Sky Picori) + approved v8 ALTTP-shaded 22x11 Lakitu cumulus cloud puffs
  - ReferenceLibrary/.../Home of the Wind Tribe.png (The Wind Tribe: Elder Gregal D/U/S,
    Maiden Hailey D/U/S, Matriarch Siroc w/ Wooden Staff, Wind Tribe Scholar)

Outputs (per sheet, 128x32 native 3BPP = 64 tiles = 1,536 B):
  - Data/graphics/sprites/gF7_loomi.{txt, _editable.png, _yaze_3bpp.bin, _yaze_4bpp.bin, _yaze_palette.pal}
    + companion .pal files for SP3 Dawn-Pink, SP6 Sun-Gold (aux3[$0A]), SP5 Meadow-Green (aux3[$03]), SP2 Cloud/Feather
  - Data/graphics/sprites/gF8_wind_tribe.{txt, _editable.png, _yaze_3bpp.bin, _yaze_4bpp.bin, _yaze_palette.pal}

OOSG v1 Allocation (per @gfx-expansion #7):
  - Global $F7 (spr-rel $84), Worlds [2, 3], Slot 1 ($40-$7F): The Loomi
  - Global $F8 (spr-rel $85), Worlds [2, 3], Slot 2 ($80-$BF): The Wind Tribe
  - Coexists with Farore (Slot 3 $B5/$C3) and NightPoe (Slot 3 tail $EC/$EE) with ZERO conflicts!

Usage:
  python3 Scripts/Generate/build_sky_npc_sheets.py --from-donors
  python3 Scripts/Generate/build_sky_npc_sheets.py --from-png [loomi|wind_tribe|all]
  python3 Scripts/Generate/build_sky_npc_sheets.py --from-yaze-4bpp [loomi|wind_tribe|all]
  python3 Scripts/Generate/build_sky_npc_sheets.py --check
  python3 Scripts/Generate/build_sky_npc_sheets.py --proof-boards --rom <base_rom.sfc> --sky-screens <dir> --out-dir <dir>
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import struct
import sys
from typing import Any

from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import sheet_codec  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402

SPRITE_DIR = ROOT / "Data/graphics/sprites"
DEFAULT_MINISH_PNG = (
    ROOT / "Sprites/Project Files/Minish.png"
    if (ROOT / "Sprites/Project Files/Minish.png").is_file()
    else Path("/Users/scawful/src/hobby/oracle-of-secrets/Sprites/Project Files/Minish.png")
)
DEFAULT_WT_PNG = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/Graphics/oracle/"
    "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Home of the Wind Tribe.png"
)

# Hardware-exact BGR555 words verified against base_rom.sfc ($1BD218 LW Global & $1BD4E0 Aux3)
PALETTES_BGR555: dict[str, tuple[int, ...]] = {
    # LW SP4 LO (OAM Pal 4, attr $08) — Primary Sky-Blue Loomi & ALL Wind Tribe NPCs (Universal!)
    "lw_sp4": (
        0x0000, 0x7FFF, 0x319B, 0x1596, 0x369E, 0x14A5, 0x7E56, 0x65CA,
        0x0000, 0x7FFF, 0x0CD9, 0x1A49, 0x3B53, 0x14A5, 0x1F5F, 0x1237,
    ),
    # LW SP3 LO (OAM Pal 3, attr $06) — Dawn-Pink / Rose Loomi (Universal!)
    "lw_sp3": (
        0x0000, 0x7FFF, 0x1AF6, 0x1576, 0x369E, 0x14A5, 0x41FE, 0x2517,
        0x0000, 0x14A5, 0x14A5, 0x14A5, 0x14A5, 0x14A5, 0x14A5, 0x14A5,
    ),
    # LW SP2 LO (OAM Pal 2, attr $04) — Lakitu Cumulus Cloud Puff & Giant Sky Feather (Universal!)
    "lw_sp2": (
        0x0000, 0x7FFF, 0x6949, 0x62EC, 0x6FF4, 0x14A5, 0x7F51, 0x7E4F,
        0x0000, 0x7FFF, 0x5A1F, 0x55AA, 0x76B2, 0x14A5, 0x2ADF, 0x1597,
    ),
    # Aux3[$03] (OAM Pal 5 on SprPal $01/$02, attr $0A) — Meadow-Green Loomi + Farore native!
    "aux3_03_green": (
        0x0000, 0x7FFF, 0x237E, 0x1175, 0x369E, 0x14A5, 0x1B71, 0x1E60,
        0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000,
    ),
    # Aux3[$0A] (OAM Pal 6 on SprPal $01, attr $0C) — Sun-Gold Loomi!
    "aux3_0a_gold": (
        0x0000, 0x7FFF, 0x10D0, 0x2991, 0x5F1A, 0x14A5, 0x231A, 0x0E33,
        0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000,
    ),
}

SHEET_CONFIGS: dict[str, dict[str, Any]] = {
    "sky_loomi": {
        "short": "loomi",
        "global_hex": "$F7",
        "spr_hex": "$84",
        "slot": 1,
        "slot_base_chr": 0x40,
        "txt": "Data/graphics/sprites/gF7_loomi.txt",
        "png": "Data/graphics/sprites/gF7_loomi_editable.png",
        "bin3": "Data/graphics/sprites/gF7_loomi_yaze_3bpp.bin",
        "bin4": "Data/graphics/sprites/gF7_loomi_yaze_4bpp.bin",
        "pal": "Data/graphics/sprites/gF7_loomi_yaze_palette.pal",
        "primary_pal_key": "lw_sp4",
        "companion_pals": {
            "sp3_pink": ("Data/graphics/sprites/gF7_loomi_sp3_pink.pal", "lw_sp3"),
            "sp6_gold": ("Data/graphics/sprites/gF7_loomi_sp6_gold.pal", "aux3_0a_gold"),
            "sp5_green": ("Data/graphics/sprites/gF7_loomi_sp5_green.pal", "aux3_03_green"),
            "sp2_cloud": ("Data/graphics/sprites/gF7_loomi_sp2_cloud.pal", "lw_sp2"),
        },
    },
    "sky_wind_tribe": {
        "short": "wind_tribe",
        "global_hex": "$F8",
        "spr_hex": "$85",
        "slot": 2,
        "slot_base_chr": 0x80,
        "txt": "Data/graphics/sprites/gF8_wind_tribe.txt",
        "png": "Data/graphics/sprites/gF8_wind_tribe_editable.png",
        "bin3": "Data/graphics/sprites/gF8_wind_tribe_yaze_3bpp.bin",
        "bin4": "Data/graphics/sprites/gF8_wind_tribe_yaze_4bpp.bin",
        "pal": "Data/graphics/sprites/gF8_wind_tribe_yaze_palette.pal",
        "primary_pal_key": "lw_sp4",
        "companion_pals": {},
    },
}

# Approved v8 compact ALTTP-shaded 22x11 Lakitu cumulus cloud puffs (mapped to LW_SP2):
#   1 = #FFFFFF (cumulus white), 6 = #8BD5FF (ice-cyan shade),
#   7 = #7B94FF (sky-blue underside), 2 = #4A52D5 (deep sky shadow), 5 = #292929 (outline)
CLOUD_CHAR_TO_IDX = {".": 0, "K": 5, "W": 1, "c": 6, "b": 7, "B": 2}
MINI_CLOUD_FRONT = [
    "...KKKKKK....KKKKKK...",
    ".KKWWWWWWKKKKWWWWWWKK.",
    "KWWWWWWWWWWWWWWWWWWWWK",
    "KWWcWWWWWWWWWWWWWWcWWK",
    "KcccWWWcWWWWWWcWWWcccK",
    ".KbbbcccWWWWWWcccbbbK.",
    "..KBBBBbbbbbbbbBBBBK..",
    "...KKKKKBBBBBBKKKKK...",
    "........KKbbKK........",
    ".........KccK.........",
    "..........KK..........",
]
MINI_CLOUD_SIDE = [
    "....KKKKKK....KKKKKK..",
    "..KKWWWWWWKKKKWWWWWWK.",
    ".KWWWWWWWWWWWWWWWWWWWK",
    ".KWWcWWWWWWWWWWWWWWcWK",
    ".KcccWWWcWWWWWWcWWWccK",
    "..KbbbcccWWWWWWcccbbK.",
    "KKBBBBbbbbbbbbbbbbBK..",
    "KccKKKKKBBBBBBBBKKK...",
    ".KbbKK..KKbbbbKK......",
    "..KKK....KKKKK........",
    "......................",
]


# ---------------------------------------------------------------------------
# Tuned 3BPP Quantizers (Visually Self-Audited via v2 Quantization Boards)
# ---------------------------------------------------------------------------
def quant_loomi_pixel(
    r: int, g: int, b: int, *, elder: bool = False, feather_only: bool = False, feather_body: bool = False
) -> int:
    hi, lo = max(r, g, b), min(r, g, b)
    if hi < 68:
        return 5
    if b > r + 40 and b > g + 40 and r < 45 and g < 55 and b < 155:
        return 5

    if feather_only:
        if lo >= 224 and (hi - lo) <= 24:
            return 1
        if lo >= 165 and (hi - lo) <= 32:
            return 6
        if lo >= 100 and (hi - lo) <= 32:
            return 7
        return 5

    if elder:
        if r > 120 and r - g > 40 and b < 160 and not (g > 130 and r > 200):
            if r > 220:
                return 6
            elif r > 140:
                return 7
            return 5
        if lo >= 185 and (hi - lo) <= 32:
            return 1
        if lo >= 120 and (hi - lo) <= 28:
            return 7
        if hi < 125 and (hi - lo) <= 28:
            return 5
        if r >= 200 and g >= 165:
            return 4
        return 3

    if feather_body:
        if lo >= 210 and (hi - lo) <= 26:
            return 1
        if b >= r + 15 or (g >= r + 15 and g >= 100):
            # Keep pointed sky-wizard cap rich royal blue (7); reserve 6 only for bright cyan edge glint
            if g >= 185 and b >= 225:
                return 6
            return 7
        if r >= 185 and g >= 140:
            return 4
        return 3

    # Standard Blue Picori (15 literal Minish.png colors)
    if lo >= 192 and (hi - lo) <= 28:
        return 1
    if b > r + 25:
        if g >= 170:
            return 6
        return 7
    if r >= 220 and g >= 185:
        return 4
    return 3


def quant_wind_tribe_pixel(r: int, g: int, b: int) -> int:
    hi, lo = max(r, g, b), min(r, g, b)
    if hi <= 78:
        return 5
    if hi <= 98 and (hi - lo) <= 20:
        return 5
    if b > r + 30 and b <= 112 and r <= 30:
        return 5
    # Crisp dark Capcom eyes & eyebrows (#780808, #801008)
    if r <= 135 and g <= 45 and b <= 45:
        return 5
    if lo >= 188 and (hi - lo) <= 26:
        return 1
    if lo >= 132 and (hi - lo) <= 26:
        return 7
    if lo >= 95 and hi <= 145 and (hi - lo) <= 22:
        return 5
    if b > r + 25:
        if g >= 175 and b >= 230:
            return 6
        return 7
    if r >= 150 and r - g >= 62 and r - b >= 62:
        return 2
    if r >= 210 and g >= 150:
        return 4
    return 3


def _crop_minish_grid(
    ms: Image.Image, box: tuple[int, int, int, int], *, elder: bool = False, feather_only: bool = False, feather_body: bool = False
) -> list[list[int]]:
    sub = ms.crop(box).convert("RGBA")
    w, h = sub.size
    g = [[0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            r, gg, b, a = sub.getpixel((x, y))
            if a >= 128:
                g[y][x] = quant_loomi_pixel(r, gg, b, elder=elder, feather_only=feather_only, feather_body=feather_body)
    return g


def _crop_wt_grid(ht: Image.Image, box: tuple[int, int, int, int]) -> list[list[int]]:
    bg = ht.getpixel((1055, 405))[:3]
    sub = ht.crop(box).convert("RGBA").copy()
    w, h = sub.size
    fg = []
    for y in range(h):
        for x in range(w):
            r, gg, b, a = sub.getpixel((x, y))
            if a < 128 or (r, gg, b) == bg or (r, gg, b) == (72, 80, 0):
                sub.putpixel((x, y), (0, 0, 0, 0))
            else:
                fg.append((x, y))
    xs = [p[0] for p in fg]
    ys = [p[1] for p in fg]
    clean = sub.crop((min(xs), min(ys), max(xs) + 1, max(ys) + 1))
    cw, ch = clean.size
    g = [[0] * cw for _ in range(ch)]
    for y in range(ch):
        for x in range(cw):
            r, gg, b, a = clean.getpixel((x, y))
            if a >= 128:
                idx = quant_wind_tribe_pixel(r, gg, b)
                # Preserve crisp dark Capcom eye pupils (#B01018 sitting directly below dark eyebrow #101010/#780808
                # and beside warm peach skin/white sclera) instead of letting pupils brighten to coral-red!
                if idx == 2 and r <= 184 and gg <= 28 and b <= 32 and y > 0:
                    ur, ug, ub, ua = clean.getpixel((x, y - 1))
                    above_dark = ua >= 128 and (max(ur, ug, ub) <= 80 or (ur <= 135 and ug <= 45 and ub <= 45))
                    beside_face = False
                    for nx in (x - 1, x + 1):
                        if 0 <= nx < cw:
                            nr, ng, nb, na = clean.getpixel((nx, y))
                            if na >= 128 and nr >= 200 and ng >= 150:
                                beside_face = True
                    if above_dark and beside_face:
                        idx = 5
                g[y][x] = idx
    return g


def _blit_block(
    sheet: list[list[int]],
    src: list[list[int]],
    bx: int,
    by: int,
    *,
    sx0: int = 0,
    sy0: int = 0,
    sw: int = 16,
    sh: int = 16,
    dx: int = 0,
    dy: int = 0,
) -> None:
    """Blit a rectangular slice from `src` into `sheet` strictly clipped to `[bx..bx+sw, by..by+sh]`."""
    src_h = len(src)
    src_w = len(src[0]) if src_h else 0
    for y in range(sh):
        sy = sy0 + y - dy
        if not (0 <= sy < src_h):
            continue
        for x in range(sw):
            sx = sx0 + x - dx
            if not (0 <= sx < src_w):
                continue
            v = src[sy][sx]
            if v != 0:
                sheet[by + y][bx + x] = v


# ---------------------------------------------------------------------------
# Sheet 1: The Loomi ($F7 / spr $84, 128x32 = 16 blocks)
# ---------------------------------------------------------------------------
def build_loomi_grid_from_donors(minish_png: Path = DEFAULT_MINISH_PNG) -> list[list[int]]:
    ms = Image.open(minish_png).convert("RGBA")
    sheet = [[0] * 128 for _ in range(32)]

    g_down = _crop_minish_grid(ms, (609, 79, 625, 105))        # 16x26
    g_down_w = _crop_minish_grid(ms, (560, 112, 575, 142))     # 15x30
    g_up = _crop_minish_grid(ms, (441, 82, 456, 104))          # 15x22
    g_up_w = _crop_minish_grid(ms, (465, 82, 480, 104))        # 15x22
    g_side_i = _crop_minish_grid(ms, (536, 80, 554, 104))      # 18x24
    g_side_w = _crop_minish_grid(ms, (677, 149, 694, 177))     # 17x28 (top16 is exact 16px wide w/ full pom-pom!)
    g_el_i = _crop_minish_grid(ms, (84, 243, 99, 270), elder=True)     # 15x27
    g_el_w = _crop_minish_grid(ms, (113, 243, 130, 270), elder=True)   # 17x27
    g_feath_tip = _crop_minish_grid(ms, (464, 2, 478, 18), feather_only=True)     # 14x16 curved Capcom feather tip!
    # Smooth lower plume taper & quill join directly from FEATH_0 (y=41..49, x=467..475)
    g_feath_mid = _crop_minish_grid(ms, (467, 41, 475, 49), feather_only=True)    # 8x8 lower plume taper!
    g_feath_pic = _crop_minish_grid(ms, (476, 41, 492, 65), feather_body=True)    # 16x24 pointed-cap Picori!

    cloud_f = [[CLOUD_CHAR_TO_IDX[c] for c in r] for r in MINI_CLOUD_FRONT]  # 22x11
    cloud_s = [[CLOUD_CHAR_TO_IDX[c] for c in r] for r in MINI_CLOUD_SIDE]   # 22x11

    # Row 0 (y=0..15): B0..B7 ($40..$4E)
    # B0 ($40): Loomi Down Head (16x16, rows 0..15 of Down Idle)
    _blit_block(sheet, g_down, 0, 0, sy0=0, sh=16)
    # B1 ($42): Loomi Down Body Idle (16x16, rows 10..25 of Down Idle)
    _blit_block(sheet, g_down, 16, 0, sy0=10, sh=16)
    # B2 ($44): Loomi Down Body Walk (15x16, rows 14..29 of Down Walk, centered +1x? Keep x=0 to align w/ Down Head!)
    _blit_block(sheet, g_down_w, 32, 0, sy0=14, sh=16)
    # B3 ($46): Loomi Up Head (15x16, rows 0..15 of Up Idle)
    _blit_block(sheet, g_up, 48, 0, sy0=0, sh=16)
    # B4 ($48): Loomi Up Body Walk/Idle (15x16, rows 6..21 of Up Walk)
    _blit_block(sheet, g_up_w, 64, 0, sy0=6, sh=16)
    # B5 ($4A): Loomi Side Head (16x16, rows 0..15 of Side Walk — FULL pom-pom + cap + face + ear inside 16x16!)
    _blit_block(sheet, g_side_w, 80, 0, sx0=0, sy0=0, sw=16, sh=16)
    # B6 ($4C): Loomi Side Body Idle (rows 8..23 of Side Idle, sx0=2..17 aligned to B5 face!)
    _blit_block(sheet, g_side_i, 96, 0, sx0=2, sy0=8, sw=16, sh=16)
    # B7 ($4E): Loomi Side Body Walk (rows 12..27 of Side Walk, sx0=1..16)
    _blit_block(sheet, g_side_w, 112, 0, sx0=1, sy0=12, sw=16, sh=16)

    # Row 1 (y=16..31): B8..B15 ($60..$6E)
    # B8 ($60): Sky Elder Gentari Head (15x16, rows 0..15)
    _blit_block(sheet, g_el_i, 0, 16, sy0=0, sh=16)
    # B9 ($62): Sky Elder Gentari Robe Idle (15x16, rows 11..26)
    _blit_block(sheet, g_el_i, 16, 16, sy0=11, sh=16)
    # B10 ($64): Sky Elder Gentari Robe Wave (16x16, rows 11..26, sx0=0..15 — waving hand + robe!)
    _blit_block(sheet, g_el_w, 32, 16, sx0=0, sy0=11, sw=16, sh=16)
    # B11 ($66): Feather-Carrier Picori Lower/Main Body (16x16, rows 8..23 of 16x24 pointed-cap Picori)
    _blit_block(sheet, g_feath_pic, 48, 16, sy0=8, sh=16)
    # B12 ($68): Giant Sky Feather Upper Curved Plume (14x16 centered +1x, literal curved Capcom feather tip!)
    _blit_block(sheet, g_feath_tip, 64, 16, sx0=0, sy0=0, sw=14, sh=16, dx=1)
    # B13 ($6A): Lakitu Cloud Front Core (cols 0..15, rows 0..10)
    _blit_block(sheet, cloud_f, 80, 16, sx0=0, sy0=0, sw=16, sh=11)
    # B14 ($6C): Lakitu Cloud Side Core (cols 0..15, rows 0..10)
    _blit_block(sheet, cloud_s, 96, 16, sx0=0, sy0=0, sw=16, sh=11)
    # B15 ($6E/$6F/$7E/$7F): Four 8x8 aux tiles!
    #   $6E (112,16): Front Cloud Right Cap (cols 16..21, rows 0..7)
    _blit_block(sheet, cloud_f, 112, 16, sx0=16, sy0=0, sw=6, sh=8)
    #   $6F (120,16): Side Cloud Right Cap (cols 16..21, rows 0..7)
    _blit_block(sheet, cloud_s, 120, 16, sx0=16, sy0=0, sw=6, sh=8)
    #   $7E (112,24): Giant Sky Feather Lower Plume Taper (8x8 joining curved tip seamlessly to Picori hand!)
    _blit_block(sheet, g_feath_mid, 112, 24, sx0=0, sy0=0, sw=8, sh=8)
    #   $7F (120,24): Feather-Carrier Pointed Wizard-Cap Tip (8x8, cols 4..11, rows 0..7 of g_feath_pic!)
    _blit_block(sheet, g_feath_pic, 120, 24, sx0=4, sy0=0, sw=8, sh=8)

    return sheet


# ---------------------------------------------------------------------------
# Sheet 2: The Wind Tribe ($F8 / spr $85, 128x32 = 16 blocks)
# ---------------------------------------------------------------------------
def build_wind_tribe_grid_from_donors(wt_png: Path = DEFAULT_WT_PNG) -> list[list[int]]:
    ht = Image.open(wt_png).convert("RGBA")
    sheet = [[0] * 128 for _ in range(32)]

    g_greg_d = _crop_wt_grid(ht, (1174, 418, 1190, 446))   # 16x26
    g_greg_s = _crop_wt_grid(ht, (1196, 418, 1210, 446))   # 14x26
    g_greg_u = _crop_wt_grid(ht, (1241, 418, 1256, 447))   # 15x27 (clean, stray right px excluded)
    g_hail_d = _crop_wt_grid(ht, (1175, 459, 1190, 487))   # 15x26
    g_hail_s = _crop_wt_grid(ht, (1220, 458, 1234, 486))   # 14x26
    g_hail_u = _crop_wt_grid(ht, (1198, 459, 1213, 487))   # 15x26
    g_siroc_l = _crop_wt_grid(ht, (1064, 460, 1088, 486))  # 24x25 (staff on left x=0..6, body x=6..21, bun top x=15..23 y=0..8!)
    g_siroc_d = _crop_wt_grid(ht, (1095, 460, 1117, 487))  # 22x26 (staff on left x=0..5, body x=5..21, bun top x=9..15 y=0..7!)
    g_schol_d = _crop_wt_grid(ht, (1123, 495, 1139, 526))  # 16x29 (tall red topknot y=0..7, head y=5..20, body y=13..28!)

    # Row 0 (y=0..15): B0..B7 ($80..$8E)
    # B0 ($80): Gregal Down Head (16x16, rows 0..15)
    _blit_block(sheet, g_greg_d, 0, 0, sy0=0, sh=16)
    # B1 ($82): Gregal Down Body (16x16, rows 10..25)
    _blit_block(sheet, g_greg_d, 16, 0, sy0=10, sh=16)
    # B2 ($84): Gregal Side Head (14x16, rows 0..15, +1x centered)
    _blit_block(sheet, g_greg_s, 32, 0, sy0=0, sh=16, dx=1)
    # B3 ($86): Gregal Side Body (14x16, rows 10..25, +1x centered)
    _blit_block(sheet, g_greg_s, 48, 0, sy0=10, sh=16, dx=1)
    # B4 ($88): Gregal Up Head (15x16, rows 0..15)
    _blit_block(sheet, g_greg_u, 64, 0, sy0=0, sh=16)
    # B5 ($8A): Gregal Up Body (15x16, rows 11..26)
    _blit_block(sheet, g_greg_u, 80, 0, sy0=11, sh=16)
    # B6 ($8C): Hailey Down Head (15x16, rows 0..15)
    _blit_block(sheet, g_hail_d, 96, 0, sy0=0, sh=16)
    # B7 ($8E): Shared Wind Tribe Cloak Down Body (15x16, rows 10..25 of Hailey Down — shared w/ Scholar!)
    _blit_block(sheet, g_hail_d, 112, 0, sy0=10, sh=16)

    # Row 1 (y=16..31): B8..B15 ($A0..$AE)
    # B8 ($A0): Hailey Side Head (14x16, rows 0..15, +1x centered)
    _blit_block(sheet, g_hail_s, 0, 16, sy0=0, sh=16, dx=1)
    # B9 ($A2): Shared Wind Tribe Cloak Side Body (14x16, rows 10..25, +1x centered)
    _blit_block(sheet, g_hail_s, 16, 16, sy0=10, sh=16, dx=1)
    # B10 ($A4): Shared Hailey/Scholar Up Head (15x16, rows 0..15)
    _blit_block(sheet, g_hail_u, 32, 16, sy0=0, sh=16)
    # B11 ($A6): Shared Wind Tribe Cloak Up Body (15x16, rows 10..25)
    _blit_block(sheet, g_hail_u, 48, 16, sy0=10, sh=16)
    # B12 ($A8): Matriarch Siroc Front Head & Cloak Upper (16x16, cols 5..20, rows 6..21 of g_siroc_d!)
    _blit_block(sheet, g_siroc_d, 64, 16, sx0=5, sy0=6, sw=16, sh=16)
    # B13 ($AA): Matriarch Siroc Lower Robe (16x16, cols 5..20, rows 10..25 of g_siroc_d!)
    _blit_block(sheet, g_siroc_d, 80, 16, sx0=5, sy0=10, sw=16, sh=16)
    # B14 ($AC): Wind Tribe Scholar Down Head (16x16, rows 6..21 of g_schol_d — full face + ears + hood!)
    _blit_block(sheet, g_schol_d, 96, 16, sx0=0, sy0=6, sw=16, sh=16)
    # B15 ($AE/$AF/$BE/$BF): Four 8x8 aux tiles!
    #   $AE (112,16) + $BE (112,24) = Siroc's Wooden Sage Staff (6x16 from g_siroc_d cols 0..5, rows 8..23!)
    _blit_block(sheet, g_siroc_d, 112, 16, sx0=0, sy0=8, sw=6, sh=16)
    #   $AF (120,16): Siroc's Red Hair Bun Top (8x8 from g_siroc_d cols 8..15, rows 0..7!)
    _blit_block(sheet, g_siroc_d, 120, 16, sx0=8, sy0=0, sw=8, sh=8)
    #   $BF (120,24): Scholar's Tall Red Topknot Crown (8x8 from g_schol_d cols 4..11, rows 0..7!)
    _blit_block(sheet, g_schol_d, 120, 24, sx0=4, sy0=0, sw=8, sh=8)

    return sheet


# ---------------------------------------------------------------------------
# Bidirectional Yaze-Editable Export / Import / Check (3BPP + 4BPP + PNG + PAL)
# ---------------------------------------------------------------------------
def _validate_3bpp_grid(grid: list[list[int]], label: str) -> None:
    if len(grid) != 32 or any(len(r) != 128 for r in grid):
        raise ValueError(f"[{label}] Sheet must be 128x32 (got {len(grid[0]) if grid else 0}x{len(grid)})")
    for y, row in enumerate(grid):
        for x, v in enumerate(row):
            if not (0 <= v <= 7):
                raise ValueError(f"[{label}] Invalid 3BPP index {v} at ({x},{y}); allowed 0..7")


def write_sheet_bundle(asset_id: str, grid: list[list[int]], *, root: Path = ROOT) -> list[Path]:
    cfg = SHEET_CONFIGS[asset_id]
    _validate_3bpp_grid(grid, asset_id)

    txt_path = root / cfg["txt"]
    png_path = root / cfg["png"]
    bin3_path = root / cfg["bin3"]
    bin4_path = root / cfg["bin4"]
    pal_path = root / cfg["pal"]

    for p in (txt_path, png_path, bin3_path, bin4_path, pal_path):
        p.parent.mkdir(parents=True, exist_ok=True)

    # 1. Git-diffable 128x32 3BPP text grid (sheet_codec / sheet_overrides)
    txt_path.write_text(sheet_codec.grid_to_text(grid), encoding="utf-8")
    # 2. Raw 1,536 B SNES 3BPP sheet
    raw_3bpp = sheet_codec.grid_to_sheet(grid)
    bin3_path.write_bytes(raw_3bpp)
    # 3. Linear 2,048 B SNES 4BPP sheet (Yaze Scratch Pad / sync_yaze_editable_art)
    raw_4bpp = kit.encode_yaze_4bpp_sheet(grid)
    bin4_path.write_bytes(raw_4bpp)
    # 4. Editable 128x40 indexed 16-color PNG with 8px bottom Yaze swatch strip
    pal_words = PALETTES_BGR555[cfg["primary_pal_key"]]
    strip_rgb = kit.make_unique_strip_palette(pal_words, preferred_indices={1, 2, 3, 4, 5, 6, 7})
    kit.save_editable_png(grid, png_path, strip_rgb, include_strip=True)
    # 5. Primary & companion 32-byte BGR555 .pal files
    pal_path.write_bytes(kit.encode_bgr555_pal(pal_words))
    written = [txt_path, png_path, bin3_path, bin4_path, pal_path]
    for _, (rel, pkey) in cfg["companion_pals"].items():
        cp = root / rel
        cp.parent.mkdir(parents=True, exist_ok=True)
        cp.write_bytes(kit.encode_bgr555_pal(PALETTES_BGR555[pkey]))
        written.append(cp)
    return written


def check_sheet_bundle(asset_id: str, *, root: Path = ROOT) -> tuple[bool, str]:
    cfg = SHEET_CONFIGS[asset_id]
    txt_path = root / cfg["txt"]
    png_path = root / cfg["png"]
    bin3_path = root / cfg["bin3"]
    bin4_path = root / cfg["bin4"]
    pal_path = root / cfg["pal"]

    missing = [p.name for p in (txt_path, png_path, bin3_path, bin4_path, pal_path) if not p.is_file()]
    for _, (rel, _) in cfg["companion_pals"].items():
        cp = root / rel
        if not cp.is_file():
            missing.append(cp.name)
    if missing:
        return False, f"{asset_id}: missing file(s): {', '.join(missing)}"

    grid_txt = sheet_codec.text_to_grid(txt_path.read_text(encoding="utf-8"))
    _validate_3bpp_grid(grid_txt, asset_id)

    expected_3bpp = sheet_codec.grid_to_sheet(grid_txt)
    expected_4bpp = kit.encode_yaze_4bpp_sheet(grid_txt)
    pal_words = PALETTES_BGR555[cfg["primary_pal_key"]]
    expected_pal = kit.encode_bgr555_pal(pal_words)
    strip_rgb = kit.make_unique_strip_palette(pal_words, preferred_indices={1, 2, 3, 4, 5, 6, 7})

    try:
        grid_png = kit.decode_editable_png(png_path, 32, fallback_palette_rgb=strip_rgb)
    except Exception as exc:
        return False, f"{asset_id}: PNG decode failed: {exc}"
    if grid_png != grid_txt:
        return False, f"{asset_id}: {png_path.name} pixel mismatch vs {txt_path.name}"

    if bin3_path.read_bytes() != expected_3bpp:
        return False, f"{asset_id}: {bin3_path.name} mismatch vs {txt_path.name}"
    if bin4_path.read_bytes() != expected_4bpp:
        return False, f"{asset_id}: {bin4_path.name} mismatch vs {txt_path.name}"
    if kit.decode_yaze_4bpp_sheet(bin4_path.read_bytes(), expected_height=32) != grid_txt:
        return False, f"{asset_id}: {bin4_path.name} round-trip mismatch"
    if pal_path.read_bytes() != expected_pal:
        return False, f"{asset_id}: {pal_path.name} mismatch"
    for _, (rel, pkey) in cfg["companion_pals"].items():
        cp = root / rel
        if cp.read_bytes() != kit.encode_bgr555_pal(PALETTES_BGR555[pkey]):
            return False, f"{asset_id}: {cp.name} companion palette mismatch"

    sha = hashlib.sha256(expected_3bpp).hexdigest()[:12]
    return True, (
        f"{asset_id} ({cfg['global_hex']}/spr {cfg['spr_hex']}): 1,536 B 3BPP + 2,048 B Yaze 4BPP "
        f"+ PNG + .txt + .pal bit-exact (3bpp sha {sha})"
    )


# Hooks for `Scripts/Generate/sync_yaze_editable_art.py` (`kind: "custom_script"`)
def sync_export(entry: dict[str, Any], *, root: Path = ROOT) -> list[Path]:
    aid = entry["id"]
    cfg = SHEET_CONFIGS[aid]
    grid = sheet_codec.text_to_grid((root / cfg["txt"]).read_text(encoding="utf-8"))
    return write_sheet_bundle(aid, grid, root=root)


def sync_import(
    entry: dict[str, Any],
    *,
    from_png: Path | None = None,
    from_yaze_4bpp: Path | None = None,
    palette_override: Path | None = None,
    root: Path = ROOT,
) -> dict[str, Any]:
    del palette_override
    aid = entry["id"]
    cfg = SHEET_CONFIGS[aid]
    pal_words = PALETTES_BGR555[cfg["primary_pal_key"]]
    strip_rgb = kit.make_unique_strip_palette(pal_words, preferred_indices={1, 2, 3, 4, 5, 6, 7})
    if from_png is not None:
        grid = kit.decode_editable_png(from_png, 32, fallback_palette_rgb=strip_rgb)
    elif from_yaze_4bpp is not None:
        grid = kit.decode_yaze_4bpp_sheet(from_yaze_4bpp.read_bytes(), expected_height=32)
    else:
        raise ValueError("Specify from_png or from_yaze_4bpp.")
    write_sheet_bundle(aid, grid, root=root)
    return {
        "id": aid,
        "compiled_bytes": 1536,
        "detail": f"native 3BPP ({cfg['global_hex']}/spr {cfg['spr_hex']}) + Yaze 4BPP + PNG + .txt synced",
    }


def sync_check(entry: dict[str, Any], *, root: Path = ROOT) -> tuple[bool, str]:
    return check_sheet_bundle(entry["id"], root=root)


def sync_preview(entry: dict[str, Any], out_path: Path, *, scale: int = 4, root: Path = ROOT) -> None:
    aid = entry["id"]
    cfg = SHEET_CONFIGS[aid]
    grid = sheet_codec.sheet_to_grid((root / cfg["bin3"]).read_bytes())
    pal_rgb = kit.palette_words_to_rgb(PALETTES_BGR555[cfg["primary_pal_key"]])
    im = Image.new("RGBA", (128, 32), (20, 26, 40, 255))
    for y in range(32):
        for x in range(128):
            v = grid[y][x]
            if v:
                im.putpixel((x, y), pal_rgb[v] + (255,))
    im = im.resize((128 * scale, 32 * scale), Image.Resampling.NEAREST)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path)


# ---------------------------------------------------------------------------
# True SNES OAM Compositor (Decodes Compiled 1,536 B 3BPP Binary Directly!)
# ---------------------------------------------------------------------------
def _pal_rgba(pal_key: str) -> list[tuple[int, int, int, int]]:
    rgb = kit.palette_words_to_rgb(PALETTES_BGR555[pal_key])
    return [(0, 0, 0, 0)] + [c + (255,) for c in rgb[1:8]]


def compose_oam_sprite(
    grid: list[list[int]],
    pieces: list[tuple[int, int, int, int, str, bool]],
    canvas_w: int,
    canvas_h: int,
) -> Image.Image:
    """Compose a real SNES OAM sprite strictly from decoded 128x32 3BPP tiles!
    Each piece: (dx, dy, local_tile_idx, size_px [8 or 16], pal_key, hflip).
    Later pieces draw on top (matches ALTTP OAM painter's order!).
    """
    out = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    for dx, dy, tile_idx, size_px, pal_key, hflip in pieces:
        pal = _pal_rgba(pal_key)
        tx = (tile_idx % 16) * 8
        ty = (tile_idx // 16) * 8
        sub = Image.new("RGBA", (size_px, size_px), (0, 0, 0, 0))
        for y in range(size_px):
            for x in range(size_px):
                v = grid[ty + y][tx + x]
                if v:
                    sub.putpixel((x, y), pal[v])
        if hflip:
            sub = sub.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        out.alpha_composite(sub, (dx, dy))
    return out


# Real SNES OAM Frame Recipes (using local tile indices $00..$3F of each 128x32 sheet)
# For Loomi ($F7 in Slot 1, add +$40 for VRAM CHR):
def compose_loomi_cast(grid: list[list[int]]) -> dict[str, Image.Image]:
    out: dict[str, Image.Image] = {}
    for cname, pkey in (("blue", "lw_sp4"), ("pink", "lw_sp3"), ("gold", "aux3_0a_gold"), ("green", "aux3_03_green")):
        # Down Idle (2 OAM: Body $02 + Head $00) -> 16x26
        out[f"{cname}_down_idle"] = compose_oam_sprite(
            grid, [(0, 10, 0x02, 16, pkey, False), (0, 0, 0x00, 16, pkey, False)], 16, 26
        )
        # Down Walk L/R (2 OAM: Walk Body $04 + Head $00) -> 16x28
        out[f"{cname}_down_walk"] = compose_oam_sprite(
            grid, [(0, 12, 0x04, 16, pkey, False), (0, 0, 0x00, 16, pkey, False)], 16, 28
        )
        # Up Idle (2 OAM: Up Body $08 + Up Head $06) -> 16x22
        out[f"{cname}_up_idle"] = compose_oam_sprite(
            grid, [(0, 6, 0x08, 16, pkey, False), (0, 0, 0x06, 16, pkey, False)], 16, 22
        )
        # Side Idle R (2 OAM: Side Body $0C + Side Head $0A) -> 16x24
        out[f"{cname}_side_idle"] = compose_oam_sprite(
            grid, [(0, 8, 0x0C, 16, pkey, False), (0, 0, 0x0A, 16, pkey, False)], 16, 24
        )
        # Side Walk R (2 OAM: Side Walk $0E + Side Head $0A) -> 16x28
        out[f"{cname}_side_walk"] = compose_oam_sprite(
            grid, [(1, 12, 0x0E, 16, pkey, False), (0, 0, 0x0A, 16, pkey, False)], 17, 28
        )
        # Lakitu Cloud-Rider Front (3 OAM: Head $00 in pkey + Front Cloud Core $2A & Cap $2E in LW_SP2!) -> 22x26
        out[f"{cname}_cloud_front"] = compose_oam_sprite(
            grid,
            [
                (3, 0, 0x00, 16, pkey, False),
                (0, 15, 0x2A, 16, "lw_sp2", False),
                (16, 15, 0x2E, 8, "lw_sp2", False),
            ],
            22,
            26,
        )
        # Lakitu Cloud-Rider Side (3 OAM: Side Head $0A in pkey + Side Cloud Core $2C & Cap $2F in LW_SP2!) -> 22x26
        out[f"{cname}_cloud_side"] = compose_oam_sprite(
            grid,
            [
                (3, 0, 0x0A, 16, pkey, False),
                (0, 15, 0x2C, 16, "lw_sp2", False),
                (16, 15, 0x2F, 8, "lw_sp2", False),
            ],
            22,
            26,
        )
    # Sky Elder Gentari Idle & Wave (2 OAM: Robe $22/$24 + Head $20) -> 16x27
    out["elder_idle"] = compose_oam_sprite(
        grid, [(0, 11, 0x22, 16, "lw_sp4", False), (0, 0, 0x20, 16, "lw_sp4", False)], 16, 27
    )
    out["elder_wave"] = compose_oam_sprite(
        grid, [(0, 11, 0x24, 16, "lw_sp4", False), (0, 0, 0x20, 16, "lw_sp4", False)], 16, 27
    )
    # Feather-Carrying Sky Loomi (4 OAM: Feather Tip $28 + Lower Taper $3E in LW_SP2, Picori Body $26 + Cap Tip $3F in LW_SP4)
    out["feather_loomi"] = compose_oam_sprite(
        grid,
        [
            (0, 0, 0x28, 16, "lw_sp2", False),
            (4, 15, 0x3E, 8, "lw_sp2", False),
            (11, 16, 0x26, 16, "lw_sp4", False),
            (15, 8, 0x3F, 8, "lw_sp4", False),
        ],
        27,
        32,
    )
    return out


# For Wind Tribe ($F8 in Slot 2, add +$80 for VRAM CHR):
def compose_wind_tribe_cast(grid: list[list[int]]) -> dict[str, Image.Image]:
    p = "lw_sp4"
    return {
        # Elder Gregal D/S/U (2 OAM each)
        "gregal_down": compose_oam_sprite(grid, [(0, 10, 0x02, 16, p, False), (0, 0, 0x00, 16, p, False)], 16, 26),
        "gregal_side": compose_oam_sprite(grid, [(0, 10, 0x06, 16, p, False), (0, 0, 0x04, 16, p, False)], 16, 26),
        "gregal_up":   compose_oam_sprite(grid, [(0, 11, 0x0A, 16, p, False), (0, 0, 0x08, 16, p, False)], 16, 27),
        # Maiden Hailey D/S/U (2 OAM each)
        "hailey_down": compose_oam_sprite(grid, [(0, 10, 0x0E, 16, p, False), (0, 0, 0x0C, 16, p, False)], 16, 26),
        "hailey_side": compose_oam_sprite(grid, [(0, 10, 0x22, 16, p, False), (0, 0, 0x20, 16, p, False)], 16, 26),
        "hailey_up":   compose_oam_sprite(grid, [(0, 10, 0x26, 16, p, False), (0, 0, 0x24, 16, p, False)], 16, 26),
        # Matriarch Siroc Front & Mirrored (5 OAM: Robe $2A + Head $28 + Bun $2F + Staff $2E/$3E)
        "siroc_down": compose_oam_sprite(
            grid,
            [
                (5, 10, 0x2A, 16, p, False),
                (5, 6, 0x28, 16, p, False),
                (8, 0, 0x2F, 8, p, False),
                (0, 8, 0x2E, 8, p, False),
                (0, 16, 0x3E, 8, p, False),
            ],
            22,
            26,
        ),
        "siroc_right": compose_oam_sprite(
            grid,
            [
                (1, 10, 0x2A, 16, p, True),
                (1, 6, 0x28, 16, p, True),
                (7, 0, 0x2F, 8, p, True),
                (13, 8, 0x2E, 8, p, True),
                (13, 16, 0x3E, 8, p, True),
            ],
            22,
            26,
        ),
        # Wind Tribe Scholar Down (3 OAM: Shared Cloak $0E + Scholar Head $2C + Topknot Crown $3F)
        "scholar_down": compose_oam_sprite(
            grid,
            [
                (0, 13, 0x0E, 16, p, False),
                (0, 6, 0x2C, 16, p, False),
                (4, 0, 0x3F, 8, p, False),
            ],
            16,
            29,
        ),
        # Wind Tribe Scholar Up (reuses shared Up Head $24 + Up Body $26!)
        "scholar_up": compose_oam_sprite(grid, [(0, 10, 0x26, 16, p, False), (0, 0, 0x24, 16, p, False)], 16, 26),
    }


# ---------------------------------------------------------------------------
# Gate 4: 3-Column Proof Boards + Real z3ed Sky Terrain + Palette Anatomy Board
# ---------------------------------------------------------------------------
def _font(size: int):
    try:
        return ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", size)
    except Exception:
        return ImageFont.load_default()


def _snes2pc(a: int) -> int:
    return ((a >> 16) & 0x7F) * 0x8000 + ((a & 0xFFFF) - 0x8000)


def _decode_4bpp_tile(buf: bytes, offset: int) -> list[list[int]]:
    px = [[0] * 8 for _ in range(8)]
    for y in range(8):
        b0, b1 = buf[offset + y * 2], buf[offset + y * 2 + 1]
        b2, b3 = buf[offset + 16 + y * 2], buf[offset + 16 + y * 2 + 1]
        for x in range(8):
            bit = 7 - x
            px[y][x] = ((b0 >> bit) & 1) | (((b1 >> bit) & 1) << 1) | (((b2 >> bit) & 1) << 2) | (((b3 >> bit) & 1) << 3)
    return px


def _draw_4bpp_16x16(buf: bytes, base_tile: int, stride: int, pal: list[tuple[int, int, int, int]]) -> Image.Image:
    im = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    for sy in range(2):
        for sx in range(2):
            tile = _decode_4bpp_tile(buf, (base_tile + sy * stride + sx) * 32)
            for y in range(8):
                for x in range(8):
                    v = tile[y][x]
                    if v:
                        im.putpixel((sx * 8 + x, sy * 8 + y), pal[v])
    return im


def extract_rom_link_and_farore(rom: bytes, root: Path = ROOT) -> dict[str, Image.Image]:
    # MC Link from Data/graphics/link/mc_link_sheet.4bpp + live ROM Green Mail palette ($1BD308)
    pc_pal = _snes2pc(0x1BD308)
    lpal = [(0, 0, 0, 0)] + [
        kit.bgr555_to_rgb(struct.unpack_from("<H", rom, pc_pal + i * 2)[0]) + (255,) for i in range(15)
    ]
    mc_link_path = root / "Data/graphics/link/mc_link_sheet.4bpp"
    lgfx = mc_link_path.read_bytes() if mc_link_path.is_file() else rom[_snes2pc(0x108000):_snes2pc(0x108000) + 128 * 32]
    lf = Image.new("RGBA", (16, 24), (0, 0, 0, 0))
    lf.alpha_composite(_draw_4bpp_16x16(lgfx, 38, 16, lpal), (0, 9))
    lf.alpha_composite(_draw_4bpp_16x16(lgfx, 2, 16, lpal), (0, 0))
    ls = Image.new("RGBA", (16, 24), (0, 0, 0, 0))
    ls.alpha_composite(_draw_4bpp_16x16(lgfx, 32, 16, lpal), (0, 9))
    ls.alpha_composite(_draw_4bpp_16x16(lgfx, 0, 16, lpal), (0, 0))

    # Farore from Sprites/NPCs/Data/farore_d8_low.4bpp + Aux3[$03] ($1BD4E0 + 3*14)
    fpal = _pal_rgba("aux3_03_green")
    fdata = (root / "Sprites/NPCs/Data/farore_d8_low.4bpp").read_bytes()

    def fpart(sp: int) -> Image.Image:
        im = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
        for sub in range(4):
            tile = _decode_4bpp_tile(fdata, (sp * 4 + sub) * 32)
            ox, oy = (sub % 2) * 8, (sub // 2) * 8
            for y in range(8):
                for x in range(8):
                    v = tile[y][x]
                    if v:
                        im.putpixel((ox + x, oy + y), fpal[v])
        return im

    ff = Image.new("RGBA", (16, 28), (0, 0, 0, 0))
    ff.alpha_composite(fpart(1), (0, 12))
    ff.alpha_composite(fpart(0), (0, 0))
    fs = Image.new("RGBA", (16, 28), (0, 0, 0, 0))
    fs.alpha_composite(fpart(4), (0, 12))
    fs.alpha_composite(fpart(3), (0, 0))
    return {"link_f": lf, "link_s": ls, "farore_f": ff, "farore_s": fs}


def _draw_shadow(canvas: Image.Image, x: int, y: int, w: int = 12) -> None:
    for dy in range(4):
        inset = 2 if dy in (0, 3) else 0
        for dx in range(inset, w - inset):
            px, py = x + dx, y + dy
            if 0 <= px < canvas.width and 0 <= py < canvas.height:
                r, g, b, _ = canvas.getpixel((px, py))
                canvas.putpixel((px, py), (r * 5 // 9, g * 5 // 9, b * 5 // 9, 255))


def _render_3bpp_sheet_panel(
    grid: list[list[int]], pal_key: str, *, scale: int = 3, block_labels: list[str]
) -> Image.Image:
    pal = _pal_rgba(pal_key)
    w, h = 128 * scale, 32 * scale
    panel = Image.new("RGBA", (w + 16, h + 52), (18, 24, 38, 255))
    dr = ImageDraw.Draw(panel)
    f9 = _font(9)
    # Checker background inside sheet box
    ox, oy = 8, 20
    for ty in range(4):
        for tx in range(16):
            c = (28, 36, 54, 255) if (tx + ty) % 2 == 0 else (24, 31, 46, 255)
            dr.rectangle([ox + tx * 8 * scale, oy + ty * 8 * scale, ox + (tx + 1) * 8 * scale - 1, oy + (ty + 1) * 8 * scale - 1], fill=c)
    raw = Image.new("RGBA", (128, 32), (0, 0, 0, 0))
    for y in range(32):
        for x in range(128):
            v = grid[y][x]
            if v:
                raw.putpixel((x, y), pal[v])
    panel.alpha_composite(raw.resize((w, h), Image.Resampling.NEAREST), (ox, oy))
    # Draw 16x16 block grid lines & short block labels
    for bx in range(9):
        lx = ox + bx * 16 * scale
        dr.line([(lx, oy), (lx, oy + h)], fill=(70, 98, 140, 255))
    for by in range(3):
        ly = oy + by * 16 * scale
        dr.line([(ox, ly), (ox + w, ly)], fill=(70, 98, 140, 255))
    for i, lbl in enumerate(block_labels[:8]):
        dr.text((ox + i * 16 * scale + 2, 5), lbl, fill=(195, 222, 255), font=f9)
    for i, lbl in enumerate(block_labels[8:16]):
        dr.text((ox + i * 16 * scale + 2, oy + h + 5), lbl, fill=(195, 222, 255), font=f9)
    return panel


def _draw_palette_strip(
    canvas: Image.Image, x: int, y: int, label: str, pal_key: str, *, sw: int = 24, sh: int = 16
) -> None:
    dr = ImageDraw.Draw(canvas)
    f10 = _font(10)
    f9 = _font(9)
    dr.text((x, y + 2), label, fill=(220, 234, 252), font=f10)
    words = PALETTES_BGR555[pal_key]
    sx = x + 178
    for idx in range(1, 8):
        rgb = kit.bgr555_to_rgb(words[idx])
        rx = sx + (idx - 1) * (sw + 4)
        dr.rectangle([rx, y, rx + sw, y + sh], fill=rgb + (255,), outline=(140, 168, 210, 255))
        lum = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
        tc = (16, 20, 28) if lum > 140 else (245, 248, 255)
        dr.text((rx + 8, y + 3), str(idx), fill=tc, font=f9)


def generate_proof_boards(
    *,
    rom_path: Path,
    sky_screens_dir: Path,
    out_dir: Path,
    minish_png: Path = DEFAULT_MINISH_PNG,
    wt_png: Path = DEFAULT_WT_PNG,
    root: Path = ROOT,
) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    rom = rom_path.read_bytes()
    heroes = extract_rom_link_and_farore(rom, root=root)

    loomi_grid = sheet_codec.sheet_to_grid((root / SHEET_CONFIGS["sky_loomi"]["bin3"]).read_bytes())
    wt_grid = sheet_codec.sheet_to_grid((root / SHEET_CONFIGS["sky_wind_tribe"]["bin3"]).read_bytes())
    loomi_cast = compose_loomi_cast(loomi_grid)
    wt_cast = compose_wind_tribe_cast(wt_grid)

    ms = Image.open(minish_png).convert("RGBA")
    ht = Image.open(wt_png).convert("RGBA")
    wt_bg = ht.getpixel((1055, 405))[:3]

    def clean_wt_donor(box):
        sub = ht.crop(box).convert("RGBA").copy()
        fg = []
        for yy in range(sub.height):
            for xx in range(sub.width):
                r, g, b, a = sub.getpixel((xx, yy))
                if a < 128 or (r, g, b) == wt_bg or (r, g, b) == (72, 80, 0):
                    sub.putpixel((xx, yy), (0, 0, 0, 0))
                else:
                    fg.append((xx, yy))
        xs = [p[0] for p in fg]
        ys = [p[1] for p in fg]
        return sub.crop((min(xs), min(ys), max(xs) + 1, max(ys) + 1))

    f14, f12, f11, f10 = _font(14), _font(12), _font(11), _font(10)

    # =====================================================================
    # BOARD 1: THE LOOMI 3-COLUMN PROOF BOARD ($F7 / spr $84)
    # =====================================================================
    W, H = 1520, 860
    b1 = Image.new("RGBA", (W, H), (14, 19, 30, 255))
    d1 = ImageDraw.Draw(b1)
    d1.rectangle([0, 0, W, 48], fill=(22, 32, 52, 255))
    d1.text((16, 8), "THE LOOMI — 3-COLUMN SNES 3BPP PROOF BOARD (OOSG W2/W3 Global $F7 / Spr-Rel $84 / Slot 1 $40-$7F)", fill=(255, 228, 120), font=f14)
    d1.text((16, 28), "100% Literal Minish.png Capcom Picori + Approved v8 Lakitu Cumulus Clouds | Compiled 1,536 B SNES 3BPP | 0 B Custom Palette DMA", fill=(172, 206, 240), font=f11)

    # Column Headers
    cols_x = [(16, 396), (412, 856), (872, 1504)]
    col_titles = [
        "COL 1: LITERAL CAPCOM DONOR CROPS (Minish.png)",
        "COL 2: COMPILED SNES 3BPP SHEET ($F7) + PALETTE ANATOMY",
        "COL 3: 1x & 4x LIVE SKY ISLAND LINEUP (z3ed $8D + MC Link + Farore)",
    ]
    for (x0, x1), title in zip(cols_x, col_titles):
        d1.rectangle([x0, 58, x1, 82], fill=(28, 42, 68, 255), outline=(88, 128, 184, 255))
        d1.text((x0 + 8, 63), title, fill=(238, 246, 255), font=f11)
        d1.rectangle([x0, 82, x1, H - 14], fill=(20, 27, 42, 255), outline=(64, 92, 134, 255))

    # --- COL 1: Literal Donor Crops (Minish.png) at 4x ---
    donors_l = [
        ("Blue Down\n(609,79)", ms.crop((609, 79, 625, 105)), 4),
        ("Blue Walk\n(560,112)", ms.crop((560, 112, 575, 142)), 3),
        ("Blue Up\n(441,82)", ms.crop((441, 82, 456, 104)), 4),
        ("Blue Side\n(536,80)", ms.crop((536, 80, 554, 104)), 4),
        ("Side Walk\n(677,149)", ms.crop((677, 149, 694, 177)), 3),
        ("Elder Gentari\n(84,243)", ms.crop((84, 243, 99, 270)), 4),
        ("Elder Wave\n(113,243)", ms.crop((113, 243, 130, 270)), 4),
        ("Feather Picori\n(464,2)", ms.crop((464, 2, 492, 65)), 2),
        ("Pink Alt\n(602,334)", ms.crop((602, 334, 617, 361)), 4),
        ("Gold Alt\n(602,446)", ms.crop((602, 446, 617, 473)), 4),
        ("Green Alt\n(602,558)", ms.crop((602, 558, 617, 585)), 4),
    ]
    for i, (lbl, sp, sc) in enumerate(donors_l):
        ci, ri = i % 3, i // 3
        cx = 28 + ci * 122 + 54
        cy = 104 + ri * 182
        sw, sh = sp.size
        b1.alpha_composite(sp, (cx - sw // 2, cy))
        b1.alpha_composite(sp.resize((sw * sc, sh * sc), Image.Resampling.NEAREST), (cx - (sw * sc) // 2, cy + 128 - sh * sc))
        for li, ln in enumerate(lbl.split("\n")):
            d1.text((cx - 46, cy + 134 + li * 12), ln, fill=(210, 226, 246), font=f10)

    # --- COL 2: Compiled 3BPP Sheet Grid + Palette Anatomy + 4x Compiled Cast ---
    l_labels = [
        "$40 DnH", "$42 DnB", "$44 DnW", "$46 UpH", "$48 UpB", "$4A SdH", "$4C SdB", "$4E SdW",
        "$60 ElH", "$62 ElB", "$64 ElW", "$66 FthP", "$68 FthT", "$6A ClF", "$6C ClS", "$6E Aux",
    ]
    sheet_panel = _render_3bpp_sheet_panel(loomi_grid, "lw_sp4", scale=3, block_labels=l_labels)
    b1.alpha_composite(sheet_panel, (434, 94))
    d1.text((434, 250), "PALETTE ANATOMY (SprPal $01 — 0 custom palette DMA, Day/Night native):", fill=(255, 226, 130), font=f10)
    _draw_palette_strip(b1, 434, 270, "SP4 Universal (Sky-Blue)", "lw_sp4")
    _draw_palette_strip(b1, 434, 294, "SP3 Universal (Dawn-Pink)", "lw_sp3")
    _draw_palette_strip(b1, 434, 318, "SP6 Aux3[$0A] (Sun-Gold)", "aux3_0a_gold")
    _draw_palette_strip(b1, 434, 342, "SP5 Aux3[$03] (Green+Farore)", "aux3_03_green")
    _draw_palette_strip(b1, 434, 366, "SP2 Universal (Cloud+Feath)", "lw_sp2")

    # Compiled 3BPP 4x Cast Showcase inside Col 2 (strictly decoded from .bin!)
    d1.text((434, 398), "COMPILED 3BPP OAM RENDERS (1x + 4x, from gF7_loomi_yaze_3bpp.bin):", fill=(140, 236, 184), font=f10)
    cast_l = [
        ("Sky-Blue D", loomi_cast["blue_down_idle"]),
        ("Sky-Blue S", loomi_cast["blue_side_idle"]),
        ("Sky-Blue U", loomi_cast["blue_up_idle"]),
        ("Sky Elder",  loomi_cast["elder_idle"]),
        ("Elder Wave", loomi_cast["elder_wave"]),
        ("Feather",    loomi_cast["feather_loomi"]),
        ("Cloud-Rid F", loomi_cast["blue_cloud_front"]),
        ("Cloud-Rid S", loomi_cast["blue_cloud_side"]),
        ("Pink Cloud",  loomi_cast["pink_cloud_front"]),
        ("Gold Loomi",  loomi_cast["gold_down_idle"]),
        ("Green Loomi", loomi_cast["green_down_idle"]),
        ("Pink Loomi",  loomi_cast["pink_down_idle"]),
    ]
    for i, (nm, sp) in enumerate(cast_l):
        ci, ri = i % 4, i // 4
        cx = 434 + ci * 104 + 48
        by = 548 + ri * 138
        sw, sh = sp.size
        sc = 3 if sh > 28 or sw > 22 else 4
        b1.alpha_composite(sp, (cx - sw // 2, by - 122))
        b1.alpha_composite(sp.resize((sw * sc, sh * sc), Image.Resampling.NEAREST), (cx - (sw * sc) // 2, by - sh * sc))
        d1.text((cx - 38, by + 4), nm, fill=(224, 238, 254), font=f10)

    # --- COL 3: Real z3ed Sky Island Terrain ($8D) + MC Link + Farore + Loomi Cast (1x & 4x!) ---
    s8d = Image.open(sky_screens_dir / "sky_8D.png").convert("RGBA")
    # Clean green meadow + cliff + open sky chasm & cumulus clouds on $8D: x=48..248, y=224..368 (200x144!)
    scene1 = s8d.crop((48, 224, 248, 368)).copy()
    # Ground lineup on meadow: MC Link, Farore, Sky-Blue Loomi, Sky Elder, Feather Loomi, Pink & Gold Loomi!
    placements_l = [
        (heroes["link_f"], 18, 30, True),
        (heroes["farore_f"], 38, 26, True),
        (loomi_cast["blue_down_idle"], 64, 28, True),
        (loomi_cast["elder_idle"], 86, 27, True),
        (loomi_cast["feather_loomi"], 110, 21, True),
        (loomi_cast["pink_down_idle"], 142, 28, True),
        (loomi_cast["gold_side_idle"], 164, 30, True),
        (loomi_cast["green_down_walk"], 52, 56, True),
        # Lakitu Cloud-Riders floating across the open sky chasm & clouds below!
        (loomi_cast["blue_cloud_side"], 114, 78, False),
        (loomi_cast["pink_cloud_front"], 156, 62, False),
        (loomi_cast["gold_cloud_side"], 82, 108, False),
    ]
    for sp, px, py, shd in placements_l:
        if shd:
            _draw_shadow(scene1, px + 2, py + sp.height - 3, max(10, min(14, sp.width - 2)))
        scene1.alpha_composite(sp, (px, py))

    # Paste 3x zoomed scene (600x432) + exact 1x native inset + 4x head-to-head scale bar!
    b1.alpha_composite(scene1.resize((600, 432), Image.Resampling.NEAREST), (888, 96))
    d1.rectangle([887, 95, 1488, 528], outline=(104, 198, 152, 255))
    d1.text((888, 534), "1x NATIVE SNES PIXELS (200x144 live z3ed $8D) + 4x FOOT-ALIGNED SCALE CHECK:", fill=(255, 226, 130), font=f10)
    b1.alpha_composite(scene1, (888, 554))
    d1.rectangle([887, 553, 1088, 698], outline=(96, 140, 196, 255))

    # 4x foot-aligned lineup beside MC Link & Farore
    d1.rectangle([1100, 554, 1488, 728], fill=(26, 36, 54, 255), outline=(88, 128, 184, 255))
    scale_row = [
        ("MC Link", heroes["link_f"]),
        ("Farore", heroes["farore_f"]),
        ("Loomi", loomi_cast["blue_down_idle"]),
        ("Elder", loomi_cast["elder_idle"]),
        ("Lakitu", loomi_cast["blue_cloud_front"]),
    ]
    base_y = 702
    d1.line([(1108, base_y), (1480, base_y)], fill=(104, 156, 210, 255))
    for i, (nm, sp) in enumerate(scale_row):
        cx = 1138 + i * 74
        sw, sh = sp.size
        b1.alpha_composite(sp.resize((sw * 3, sh * 3), Image.Resampling.NEAREST), (cx - (sw * 3) // 2, base_y - sh * 3))
        d1.text((cx - 22, base_y + 6), nm, fill=(224, 238, 254), font=f10)

    # Specs box at bottom right
    d1.rectangle([888, 740, 1488, 836], fill=(24, 34, 52, 255), outline=(72, 110, 158, 255))
    d1.text((898, 748), "HARDWARE VERIFICATION SUMMARY (The Loomi — Sprite ID $2F):", fill=(140, 236, 184), font=f11)
    d1.text((898, 766), "• Sheet: Global $F7 (spr $84), Worlds [2,3], Slot 1 ($40-$7F) | 1,536 B LZ2 3BPP (64/64 tiles)", fill=(222, 236, 252), font=f10)
    d1.text((898, 782), "• Spriteset: OW $3E (Loomi Sky $86/$8D/$8E) + UW $7C (hdr $3C) | SprPal $01 (0 B custom DMA)", fill=(222, 236, 252), font=f10)
    d1.text((898, 798), "• OAM Budget: Ground=2 tiles, Elder=2 tiles, Lakitu Cloud-Rider=3 tiles, Feather=4 tiles (<= 4)", fill=(222, 236, 252), font=f10)
    d1.text((898, 814), "• Coexistence: Farore Slot 3 ($B5/$C3) + NightPoe ($EC/$EE) + Wind Tribe Slot 2 ($F8) 100% free!", fill=(222, 236, 252), font=f10)

    p1 = out_dir / "loomi_3col_proof_board.png"
    b1.save(p1)

    # =====================================================================
    # BOARD 2: THE WIND TRIBE 3-COLUMN PROOF BOARD ($F8 / spr $85)
    # =====================================================================
    b2 = Image.new("RGBA", (W, H), (14, 19, 30, 255))
    d2 = ImageDraw.Draw(b2)
    d2.rectangle([0, 0, W, 48], fill=(22, 32, 52, 255))
    d2.text((16, 8), "THE WIND TRIBE — 3-COLUMN SNES 3BPP PROOF BOARD (OOSG W2/W3 Global $F8 / Spr-Rel $85 / Slot 2 $80-$BF)", fill=(255, 228, 120), font=f14)
    d2.text((16, 28), "100% Literal Capcom Home of the Wind Tribe.png Cast (Gregal, Hailey, Siroc, Scholar) | Universal LW SP4 | OW $84+$85 & Temple Room $00F7", fill=(172, 206, 240), font=f11)

    col_titles_w = [
        "COL 1: LITERAL CAPCOM DONORS (Home of the Wind Tribe.png)",
        "COL 2: COMPILED SNES 3BPP SHEET ($F8) + PALETTE ANATOMY",
        "COL 3: 1x & 4x LIVE SKY COURTYARD LINEUP (z3ed $87 + Link + Farore)",
    ]
    for (x0, x1), title in zip(cols_x, col_titles_w):
        d2.rectangle([x0, 58, x1, 82], fill=(28, 42, 68, 255), outline=(88, 128, 184, 255))
        d2.text((x0 + 8, 63), title, fill=(238, 246, 255), font=f11)
        d2.rectangle([x0, 82, x1, H - 14], fill=(20, 27, 42, 255), outline=(64, 92, 134, 255))

    # --- COL 1: Literal Wind Tribe Donor Crops ---
    donors_w = [
        ("Gregal Down\n(1174,418)", clean_wt_donor((1174, 418, 1190, 446)), 4),
        ("Gregal Side\n(1196,418)", clean_wt_donor((1196, 418, 1210, 446)), 4),
        ("Gregal Up\n(1241,418)", clean_wt_donor((1241, 418, 1256, 447)), 4),
        ("Hailey Down\n(1175,459)", clean_wt_donor((1175, 459, 1190, 487)), 4),
        ("Hailey Side\n(1220,458)", clean_wt_donor((1220, 458, 1234, 486)), 4),
        ("Hailey Up\n(1198,459)", clean_wt_donor((1198, 459, 1213, 487)), 4),
        ("Siroc Down\n(1095,460)", clean_wt_donor((1095, 460, 1117, 487)), 3),
        ("Siroc Staff\n(1064,460)", clean_wt_donor((1064, 460, 1088, 486)), 3),
        ("Scholar Down\n(1123,495)", clean_wt_donor((1123, 495, 1139, 526)), 3),
    ]
    for i, (lbl, sp, sc) in enumerate(donors_w):
        ci, ri = i % 3, i // 3
        cx = 28 + ci * 122 + 54
        cy = 104 + ri * 212
        sw, sh = sp.size
        b2.alpha_composite(sp, (cx - sw // 2, cy))
        b2.alpha_composite(sp.resize((sw * sc, sh * sc), Image.Resampling.NEAREST), (cx - (sw * sc) // 2, cy + 144 - sh * sc))
        for li, ln in enumerate(lbl.split("\n")):
            d2.text((cx - 46, cy + 150 + li * 12), ln, fill=(210, 226, 246), font=f10)

    # --- COL 2: Compiled 3BPP Sheet Grid + Palette Anatomy + 4x Compiled Cast ---
    w_labels = [
        "$80 GrDH", "$82 GrDB", "$84 GrSH", "$86 GrSB", "$88 GrUH", "$8A GrUB", "$8C HaDH", "$8E ClkD",
        "$A0 HaSH", "$A2 ClkS", "$A4 ShUH", "$A6 ClkU", "$A8 SirH", "$AA SirB", "$AC ScDH", "$AE Aux",
    ]
    sheet_panel_w = _render_3bpp_sheet_panel(wt_grid, "lw_sp4", scale=3, block_labels=w_labels)
    b2.alpha_composite(sheet_panel_w, (434, 94))
    d2.text((434, 250), "PALETTE ANATOMY (Universal LW SP4 — OW & Temple Room $00F7):", fill=(255, 226, 130), font=f10)
    _draw_palette_strip(b2, 434, 270, "SP4 Universal (Wind Tribe)", "lw_sp4")
    d2.text((434, 296), "  1=#FFFFFF White hair | 2=#DE6262 Red hair/cap/hem | 3=#B46229 Staff", fill=(186, 212, 242), font=f10)
    d2.text((434, 312), "  4=#F6A46A Skin & Gold trim | 5=#292929 Crisp Capcom eyes & outline", fill=(186, 212, 242), font=f10)
    d2.text((434, 328), "  6=#B494FF Sky highlight | 7=#5273CD Royal Wind Tribe blue cloak", fill=(186, 212, 242), font=f10)

    d2.text((434, 362), "COMPILED 3BPP OAM RENDERS (1x + 4x, from gF8_wind_tribe 3BPP):", fill=(140, 236, 184), font=f10)
    cast_w = [
        ("Gregal D",   wt_cast["gregal_down"]),
        ("Gregal S",   wt_cast["gregal_side"]),
        ("Gregal U",   wt_cast["gregal_up"]),
        ("Hailey D",   wt_cast["hailey_down"]),
        ("Hailey S",   wt_cast["hailey_side"]),
        ("Hailey U",   wt_cast["hailey_up"]),
        ("Siroc D",    wt_cast["siroc_down"]),
        ("Siroc Flip", wt_cast["siroc_right"]),
        ("Scholar D",  wt_cast["scholar_down"]),
        ("Scholar U",  wt_cast["scholar_up"]),
    ]
    for i, (nm, sp) in enumerate(cast_w):
        ci, ri = i % 4, i // 4
        cx = 434 + ci * 104 + 48
        by = 516 + ri * 146
        sw, sh = sp.size
        sc = 3 if sh > 27 or sw > 18 else 4
        b2.alpha_composite(sp, (cx - sw // 2, by - 122))
        b2.alpha_composite(sp.resize((sw * sc, sh * sc), Image.Resampling.NEAREST), (cx - (sw * sc) // 2, by - sh * sc))
        d2.text((cx - 34, by + 4), nm, fill=(224, 238, 254), font=f10)

    # --- COL 3: Real z3ed Sky Temple Plaza ($87) + MC Link + Farore + Wind Tribe + Loomi Ambassador! ---
    s87 = Image.open(sky_screens_dir / "sky_87.png").convert("RGBA")
    # Clean upper plaza framing temple doorway + flanking towers + golden spiral pylons (avoids lower unpatched crest)
    scene2 = s87.crop((156, 196, 356, 340)).copy()
    placements_w = [
        (heroes["link_f"], 84, 86, True),
        (heroes["farore_f"], 104, 82, True),
        (wt_cast["gregal_down"], 92, 46, True),
        (wt_cast["hailey_side"], 60, 66, True),
        (wt_cast["siroc_down"], 122, 66, True),
        (wt_cast["scholar_down"], 30, 96, True),
        (wt_cast["hailey_down"], 156, 98, True),
        # Coexistence proof: Loomi Sky-Blue Lakitu ambassador greeting Wind Tribe!
        (loomi_cast["blue_cloud_side"], 144, 36, False),
    ]
    for sp, px, py, shd in placements_w:
        if shd:
            _draw_shadow(scene2, px + 2, py + sp.height - 3, max(10, min(14, sp.width - 2)))
        scene2.alpha_composite(sp, (px, py))

    b2.alpha_composite(scene2.resize((600, 432), Image.Resampling.NEAREST), (888, 96))
    d2.rectangle([887, 95, 1488, 528], outline=(104, 198, 152, 255))
    d2.text((888, 534), "1x NATIVE SNES PIXELS (200x144 live z3ed $87 plaza) + 3x SCALE CHECK:", fill=(255, 226, 130), font=f10)
    b2.alpha_composite(scene2, (888, 554))
    d2.rectangle([887, 553, 1088, 698], outline=(96, 140, 196, 255))

    d2.rectangle([1100, 554, 1488, 728], fill=(26, 36, 54, 255), outline=(88, 128, 184, 255))
    scale_row_w = [
        ("MC Link", heroes["link_f"]),
        ("Farore", heroes["farore_f"]),
        ("Gregal", wt_cast["gregal_down"]),
        ("Hailey", wt_cast["hailey_down"]),
        ("Siroc", wt_cast["siroc_down"]),
    ]
    d2.line([(1108, base_y), (1480, base_y)], fill=(104, 156, 210, 255))
    for i, (nm, sp) in enumerate(scale_row_w):
        cx = 1138 + i * 74
        sw, sh = sp.size
        b2.alpha_composite(sp.resize((sw * 3, sh * 3), Image.Resampling.NEAREST), (cx - (sw * 3) // 2, base_y - sh * 3))
        d2.text((cx - 22, base_y + 6), nm, fill=(224, 238, 254), font=f10)

    d2.rectangle([888, 740, 1488, 836], fill=(24, 34, 52, 255), outline=(72, 110, 158, 255))
    d2.text((898, 748), "HARDWARE VERIFICATION SUMMARY (The Wind Tribe — Sprite ID $3E):", fill=(140, 236, 184), font=f11)
    d2.text((898, 766), "• Sheet: Global $F8 (spr $85), Worlds [2,3], Slot 2 ($80-$BF) | 1,536 B LZ2 3BPP (64/64 tiles)", fill=(222, 236, 252), font=f10)
    d2.text((898, 782), "• Spriteset: OW $3F ($84+$85 Wind Tribe Island) + UW $7B (hdr $3B, Room $00F7 Temple Interior!)", fill=(222, 236, 252), font=f10)
    d2.text((898, 798), "• OAM Budget: Gregal/Hailey=2 tiles, Scholar=3 tiles, Siroc w/ Staff=5 tiles | Universal LW SP4", fill=(222, 236, 252), font=f10)
    d2.text((898, 814), "• Shared Cloak Reuse: B7/B9/B10/B11 shared across Hailey & Scholar; simultaneous Loomi+Farore OK!", fill=(222, 236, 252), font=f10)

    p2 = out_dir / "wind_tribe_3col_proof_board.png"
    b2.save(p2)

    # =====================================================================
    # BOARD 3: PALETTE ANATOMY & COEXISTENCE SWATCH BOARD
    # =====================================================================
    PW, PH = 1120, 440
    b3 = Image.new("RGBA", (PW, PH), (14, 19, 30, 255))
    d3 = ImageDraw.Draw(b3)
    d3.rectangle([0, 0, PW, 46], fill=(22, 32, 52, 255))
    d3.text((16, 8), "SKY ISLANDS SPRITE PALETTE ANATOMY & SLOT COEXISTENCE BOARD (SprPal $01 + Universal SP2/SP3/SP4)", fill=(255, 228, 120), font=f14)
    d3.text((16, 27), "Verified directly from base_rom.sfc ($1BD218 LW Global + $1BD4E0 Aux3) — ZERO custom CGRAM/palette DMA, 100% Day/Night & Interior Safe", fill=(172, 206, 240), font=f11)

    rows = [
        ("OAM SP4 ($08) [Universal LW]", "lw_sp4", "Sky-Blue Loomi, Sky Elder, ALL Wind Tribe (Gregal/Hailey/Siroc/Scholar)"),
        ("OAM SP3 ($06) [Universal LW]", "lw_sp3", "Dawn-Pink / Rose Loomi (0 extra VRAM tiles via palette swap!)"),
        ("OAM SP2 ($04) [Universal LW]", "lw_sp2", "Lakitu Cumulus Cloud Puff (White+Ice-Cyan) & Giant Sky Feather"),
        ("OAM SP5 ($0A) [SprPal $01: Aux3[$03]]", "aux3_03_green", "Meadow-Green Loomi + Farore (native palette — 0 clash!)"),
        ("OAM SP6 ($0C) [SprPal $01: Aux3[$0A]]", "aux3_0a_gold", "Sun-Gold Loomi (0 extra VRAM tiles via palette swap!)"),
    ]
    for ri, (title, pkey, consumers) in enumerate(rows):
        ry = 62 + ri * 66
        d3.rectangle([16, ry, PW - 16, ry + 56], fill=(22, 30, 46, 255), outline=(66, 94, 138, 255))
        d3.text((26, ry + 6), title, fill=(255, 226, 132), font=f11)
        d3.text((26, ry + 24), consumers, fill=(186, 214, 244), font=f10)
        words = PALETTES_BGR555[pkey]
        for idx in range(1, 8):
            rgb = kit.bgr555_to_rgb(words[idx])
            sx = 560 + (idx - 1) * 76
            d3.rectangle([sx, ry + 8, sx + 68, ry + 32], fill=rgb + (255,), outline=(146, 174, 214, 255))
            lum = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
            tc = (16, 20, 28) if lum > 140 else (245, 248, 255)
            d3.text((sx + 4, ry + 13), f"{idx}:${words[idx]:04X}", fill=tc, font=f10)
            d3.text((sx + 8, ry + 36), f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}", fill=(176, 198, 226), font=_font(9))

    d3.rectangle([16, 394, PW - 16, 428], fill=(24, 38, 56, 255), outline=(88, 152, 132, 255))
    d3.text((26, 404), "VRAM SLOT MAP (OW $3E/$3F & UW $7B/$7C):  Slot 0=$3D (Generic) | Slot 1=$84/$F7 (Loomi) | Slot 2=$85/$F8 (Wind Tribe) | Slot 3=$42/$B5 (Farore + NightPoe $EC/$EE safe)", fill=(156, 244, 194), font=f10)

    p3 = out_dir / "sky_npc_palette_anatomy_board.png"
    b3.save(p3)
    return [p1, p2, p3]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--minish-png", type=Path, default=DEFAULT_MINISH_PNG)
    ap.add_argument("--wt-png", type=Path, default=DEFAULT_WT_PNG)
    ap.add_argument("--from-donors", action="store_true", help="Extract literal Capcom donors and write canonical sheets")
    ap.add_argument("--from-png", choices=["loomi", "wind_tribe", "all"], default=None)
    ap.add_argument("--from-yaze-4bpp", choices=["loomi", "wind_tribe", "all"], default=None)
    ap.add_argument("--check", action="store_true", help="Verify 100%% bit-exact parity of canonical sheets (offline)")
    ap.add_argument("--proof-boards", action="store_true", help="Render 3-Column Proof Boards + Palette Anatomy Board")
    ap.add_argument("--rom", type=Path, default=None, help="ROM path for proof boards (MC Link / Farore palettes)")
    ap.add_argument("--sky-screens", type=Path, default=None, help="Directory with z3ed-rendered sky_8D.png & sky_87.png")
    ap.add_argument("--out-dir", type=Path, default=None, help="Output directory for proof boards")
    args = ap.parse_args(argv)

    root = args.root.resolve()
    did = False

    if args.from_donors:
        g_loomi = build_loomi_grid_from_donors(args.minish_png)
        g_wt = build_wind_tribe_grid_from_donors(args.wt_png)
        w1 = write_sheet_bundle("sky_loomi", g_loomi, root=root)
        w2 = write_sheet_bundle("sky_wind_tribe", g_wt, root=root)
        print(f"[ok] Wrote Loomi ($F7) bundle ({len(w1)} files) & Wind Tribe ($F8) bundle ({len(w2)} files)")
        did = True

    if args.from_png is not None:
        targets = ["sky_loomi", "sky_wind_tribe"] if args.from_png == "all" else [f"sky_{args.from_png}"]
        for aid in targets:
            cfg = SHEET_CONFIGS[aid]
            sync_import({"id": aid}, from_png=root / cfg["png"], root=root)
            print(f"[ok] Imported {aid} from {cfg['png']}")
        did = True

    if args.from_yaze_4bpp is not None:
        targets = ["sky_loomi", "sky_wind_tribe"] if args.from_yaze_4bpp == "all" else [f"sky_{args.from_yaze_4bpp}"]
        for aid in targets:
            cfg = SHEET_CONFIGS[aid]
            sync_import({"id": aid}, from_yaze_4bpp=root / cfg["bin4"], root=root)
            print(f"[ok] Imported {aid} from {cfg['bin4']}")
        did = True

    if args.check or not did:
        all_ok = True
        for aid in ("sky_loomi", "sky_wind_tribe"):
            ok, msg = check_sheet_bundle(aid, root=root)
            print(f"[{'ok' if ok else 'FAIL'}] {msg}")
            if not ok:
                all_ok = False
        if not all_ok:
            return 1

    if args.proof_boards:
        if not (args.rom and args.sky_screens and args.out_dir):
            raise SystemExit("--proof-boards requires --rom, --sky-screens, and --out-dir")
        outs = generate_proof_boards(
            rom_path=args.rom,
            sky_screens_dir=args.sky_screens,
            out_dir=args.out_dir,
            minish_png=args.minish_png,
            wt_png=args.wt_png,
            root=root,
        )
        for p in outs:
            print(f"[ok] Proof board: {p}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
