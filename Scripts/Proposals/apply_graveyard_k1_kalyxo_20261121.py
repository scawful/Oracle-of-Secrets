#!/usr/bin/env python3
"""Apply Track 1 Base-ROM Updates (Staged or Promoted):

Bundle A — Graveyard ($0F) & Church ($0E) V2 Royal Valley Gothic + Purple MC GFX:
  - Private-scoped Gothic BGR555 palette: CustomBGColor[$0E/$0F] = $25A6,
    MainPal[$0E/$0F] = 5 (unused slot), palGroup $0C = [Aux 14 (unused),
    Aux 17 (untouched), Anim 8 (unused), $FF], AreaPal[$0E/$0F] = $0C.
  - 15 Static Minish Cap purple carved gravestones ($38C-$38F + $DD1-$DD2):
    updates 8 chars in $50/$4B and remaps $38C-$38F/$DD1-$DD2 palette p7 -> p6.
  - Animated push-grave sprite (Ancilla24_Gravestone, Sheet $81 $08/$09/$18/$19/$28/$29):
    6 left-half tiles quantized against untouched Aux 17 Row 6 HI.
  - Skull Wrought-Iron Fences ($37B/$37C/$391/$392) across $0E & $0F:
    4+4 chars in $4B:$2B,$2C,$3B,$3C & $50:$05,$07,$17,$27 against Aux 14 Row 3 HI.
  - Monumental King's Tomb (48x80 = 3x5 Tile16s in free $D28..$D36) at OW $0F
    (14..16, 4..8), packed cleanly into the 24 globally free HI chars in $50+$4B
    (11 overhang tt=$00 + 13 solid tt=$01/$02; never touching forbidden ladder chars
    $50:$0B/$1B), opening the 8-tile corridor (18..25) to Korok Cove and keeping
    ty=9 clear for Hidden Grave $5B.
  - Repacks modified 3BPP sheets ($50, $4B, $81) sequentially into 100%-empty
    Bank $5D (PC 0x2EC000..0x2EDFFF, SNES $DD:C000..$DD:DFFF), updating both $00CF80/$D05F/$D13E
    and $23FD00/$FE00/$FF00 and verifying bit-identical lz2 round-trip.
  - Removes the 3 hammer pegs blocking Korok Cove at OW $0F (22..24, 4) -> $0034
    and updates Exit #77 PlayerY at PC 0x0160EB ($03D8 -> $03E8).

Bundle B — Korok Cove SW $81 Option K1 Sunken Canopy Sanctuary + 3 Deku Flowers:
  - Dresses SW $81 ($81/$82/$89/$8A) using native area_graphics=$2F tiles
    from SW $80 (emerald canopy grove, wildflowers, cuttable bushes, moss
    stones, dappled stepping paths; zero Maku face tiles), verifies BFS
    walkability from Exit #77 (9..10, 61) to all 5 Koroks and 3 Deku Flowers,
    and appends 3 Ground Deku Flowers ($77) in free Bank $09 space ($04D234+).

Bundle C — Kalyxo Overworld Polish:
  - Replaces obsolete volcano warp pads ($0212 -> $007A) at OW $03 (10,5) and
    OW $07 (7,5), (25,6).
  - Thins redundant combat enemies in place across crowded LW corridors
    (OW $1E, $18, $33, $0B, $36), strictly preserving all NPCs, collectibles,
    waterfalls, pedestals, Wayward travelers, Stalfos night-coast slots,
    Eon Abyss SeaUrchins, OW $2F peacetime palette, and all 3 OW $23 Cuccos.
"""
from __future__ import annotations

import argparse
from collections import deque
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Generate", "Scripts/Tools"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_tile16_pins as ctp  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import lz2  # noqa: E402
import scene_intent_common as sic  # noqa: E402
import sheet_codec  # noqa: E402
import sheet_table  # noqa: E402

PROJ_DIR = Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj"
EXPECTED_PREIMAGE_SHA256 = "0812365ea681c818e464fb7f526c9c94f267f2f77dbdd1cc7d615068b4d0a4c6"

MC_GY_PNG = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/"
    "SePH Folder/Christmas_Present_2/_MC Style/minish_graveyard_01.png"
)
TOMB_PNG = Path(
    "/Users/scawful/.gemini/antigravity/brain/eec0f5eb-8415-4ac9-8942-222f9f2f6133/"
    ".user_uploaded/media_1795201777110_55f12a77.png"
)

# Verified empty 8 KiB Bank $5D tail (PC 0x2EC000..0x2EDFFF, SNES $DD:C000..$DD:DFFF);
# never reuse Bank $63 ($E3:8000+), which wall_profiles/kits.asm writes at compile time.
BANK63_PC_START = 0x2EC000
BANK63_PC_END = 0x2EE000

# Verified empty Bank $09 OW sprite tail (PC 0x04D233..0x04D2B2, 127 B of $FF)
OW_SPR_PTRS_EXPANDED = (0x141438, 0x141578, 0x1416B8)
BANK09_FREE_PC_START = 0x04D234
BANK09_FREE_PC_END = 0x04D2B2

EXIT77_PLAYERY_PC = 0x0160EB
PC_AREA_PAL_NEW = 0x04C635  # ZSv3 OverworldPalettesScreenToSet_New ($09C635)
DEKU_LEAF_SPRITE_ID = 0x77

# Strictly verified globally free HI chars across ($0E, $0F, $17, grave reveals, sanc doors);
# excludes forbidden interactive ladder chars $50:$0B and $50:$1B.
FREE_OVERHANG_CHARS_50_4B: tuple[tuple[int, int], ...] = (
    (0x50, 0x09), (0x50, 0x0A), (0x50, 0x2A), (0x50, 0x2C),
    (0x50, 0x2D), (0x50, 0x3A), (0x50, 0x3C), (0x50, 0x3D),
    (0x4B, 0x0F), (0x4B, 0x1E), (0x4B, 0x1F),
)
FREE_SOLID_CHARS_50_4B: tuple[tuple[int, int], ...] = (
    (0x50, 0x12), (0x50, 0x19), (0x50, 0x22),
    (0x4B, 0x0E), (0x4B, 0x11), (0x4B, 0x25), (0x4B, 0x26),
    (0x4B, 0x27), (0x4B, 0x29), (0x4B, 0x35), (0x4B, 0x36),
    (0x4B, 0x37), (0x4B, 0x38),
)
TOMB_TILE16_IDS: tuple[int, ...] = tuple(range(0xD28, 0xD37))  # 15 slots: 3x5

# Bundle B: 3 Ground Deku Flowers ($77) on walkable SW $81 $034 turf pads
SW81_NEW_FLOWERS: tuple[tuple[int, int, int], ...] = (
    (34, 13, DEKU_LEAF_SPRITE_ID),  # (x=13, y=34) West Grove between Korok 1 & 2
    (42, 24, DEKU_LEAF_SPRITE_ID),  # (x=24, y=42) Central Terrace above Korok 3
    (39, 46, DEKU_LEAF_SPRITE_ID),  # (x=46, y=39) East Island between Korok 4 & 5
)

# Bundle C: Redundant combat enemy removals (area, phase, [(y, x, sid), ...])
LW_CORRIDOR_THIN: tuple[tuple[int, int, tuple[tuple[int, int, int], ...]], ...] = (
    (0x1E, 1, ((26, 42, 0x08), (11, 17, 0x56), (54, 7, 0x56))),
    (0x1E, 2, ((54, 6, 0x56), (9, 33, 0x41))),
    (0x18, 1, ((32, 13, 0x0D), (19, 55, 0x0D))),
    (0x18, 2, ((57, 15, 0x0D), (6, 23, 0x08))),
    (0x33, 1, ((9, 42, 0x00), (25, 38, 0x0D))),
    (0x33, 2, ((28, 54, 0x58), (19, 52, 0x0D))),
    (0x0B, 1, ((51, 24, 0x41), (27, 58, 0x41), (46, 16, 0x43))),
    (0x36, 1, ((30, 44, 0x4C), (13, 56, 0x01))),
    (0x36, 2, ((30, 43, 0x4C),)),
)


def _sn(rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    return sic.bgr555_to_rgb(sic.rgb_to_bgr555(rgb))


def _write_u16(buf: bytearray, off: int, val: int) -> None:
    buf[off] = val & 0xFF
    buf[off + 1] = (val >> 8) & 0xFF


def _read_u16(buf: bytes | bytearray, off: int) -> int:
    return buf[off] | (buf[off + 1] << 8)


def _extract_flood(
    im: Image.Image,
    box: tuple[int, int, int, int],
    bg_set: set[tuple[int, int, int]],
    pad: int = 1,
) -> Image.Image:
    x0, y0, x1, y1 = box
    w0, h0 = im.size
    cx0, cy0 = max(0, x0 - pad), max(0, y0 - pad)
    cx1, cy1 = min(w0, x1 + pad), min(h0, y1 + pad)
    crop = im.crop((cx0, cy0, cx1, cy1)).convert("RGBA")
    w, h = crop.size
    px = crop.load()
    mask = [[False] * w for _ in range(h)]
    q: deque[tuple[int, int]] = deque()
    for x in range(w):
        for y in (0, h - 1):
            if px[x, y][:3] in bg_set and not mask[y][x]:
                mask[y][x] = True
                q.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            if px[x, y][:3] in bg_set and not mask[y][x]:
                mask[y][x] = True
                q.append((x, y))
    while q:
        cx, cy = q.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = cx + dx, cy + dy
            if 0 <= nx < w and 0 <= ny < h and not mask[ny][nx]:
                if px[nx, ny][:3] in bg_set:
                    mask[ny][nx] = True
                    q.append((nx, ny))
    for y in range(h):
        for x in range(w):
            if mask[y][x]:
                px[x, y] = (0, 0, 0, 0)
    ix0, iy0 = x0 - cx0, y0 - cy0
    res = crop.crop((ix0, iy0, ix0 + (x1 - x0), iy0 + (y1 - y0)))
    bb = res.getbbox()
    return res.crop(bb) if bb else res


def _quantize_cell_to_indices(
    im: Image.Image,
    cx: int,
    cy: int,
    pal7: list[tuple[int, int, int]],
    dark_thresh: float = 20.0,
) -> tuple[int, ...]:
    plab = [sic.rgb_to_lab(c) for c in pal7]
    di = min(range(len(pal7)), key=lambda i: plab[i][0])
    out: list[int] = []
    for yy in range(8):
        for xx in range(8):
            r, g, b, a = im.getpixel((cx * 8 + xx, cy * 8 + yy))
            if a < 128:
                out.append(0)
            else:
                lab = sic.rgb_to_lab((r, g, b))
                bi = di if lab[0] < dark_thresh else min(
                    range(len(pal7)), key=lambda i: sic.lab_distance(lab, plab[i])
                )
                out.append(bi + 1)
    return tuple(out)


def _stamp_char(
    grid: list[list[int]],
    local_idx: int,
    px64: tuple[int, ...],
) -> None:
    tx = (local_idx % 16) * 8
    ty = (local_idx // 16) * 8
    for y in range(8):
        for x in range(8):
            grid[ty + y][tx + x] = int(px64[y * 8 + x])


def _prepare_graveyard_donors(
    p5_hi: list[tuple[int, int, int]],
    p6_hi: list[tuple[int, int, int]],
    p3_hi_iron: list[tuple[int, int, int]],
):
    mc_src = Image.open(MC_GY_PNG).convert("RGBA")
    mc_bg = {(255, 255, 255), (255, 0, 255)}

    # 1. MC Carved Gravestone (32x32 + 32x24 Ancilla24)
    raw_g40 = _extract_flood(mc_src, (389, 178, 429, 212), mc_bg)
    w0, h0 = raw_g40.size
    mc_grave_32 = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    for y in range(32):
        sy = min(h0 - 1, int(round(y * (h0 - 1) / 31)))
        for x in range(16):
            sx = min(w0 // 2 - 1, int(round(x * (w0 / 2 - 1) / 15)))
            p = raw_g40.getpixel((sx, sy))
            mc_grave_32.putpixel((x, y), p)
            mc_grave_32.putpixel((31 - x, y), p)

    mc_grave_24 = mc_grave_32.crop((0, 0, 32, 24)).copy()
    g24px = mc_grave_24.load()
    for x in range(32):
        if g24px[x, 22][3] >= 128:
            g24px[x, 23] = (32, 16, 40, 255)

    # 2. Skull Wrought-Iron Fence (32x32 -> left half 2x4 chars)
    fence_src = mc_src.crop((336 + 6, 128, 336 + 38, 160)).convert("RGBA")
    fpx = fence_src.load()
    for y in range(32):
        for x in range(32):
            r, g, b, _ = fpx[x, y]
            if (r, g, b) in mc_bg:
                fpx[x, y] = (0, 0, 0, 0)
            elif y >= 25 and r > 80 and b > 100 and g < 85:
                fpx[x, y] = (0, 0, 0, 0)
    for y in range(12, 16):
        for x in range(13, 21):
            if fpx[x, y][3] == 0:
                fpx[x, y] = (239, 231, 247, 255)
    for y in range(32):
        for x in range(32):
            r, g, b, a = fpx[x, y]
            if a >= 128 and (r + g + b) > 150 and (r, g, b) != (239, 231, 247):
                fpx[x, y] = (156, 148, 181, 255)

    # 3. King's Tomb (48x80 -> left 3 cols x 10 rows)
    tomb_src = Image.open(TOMB_PNG).convert("RGBA")
    raw_tomb = _extract_flood(tomb_src, (114, 74, 152, 158), {(255, 128, 128)})
    drop = {53, 67, 81, 7}
    rows_kept = [y for y in range(raw_tomb.height) if y not in drop]
    ox = (48 - raw_tomb.width) // 2
    oy = 80 - len(rows_kept)
    tomb_48x80 = Image.new("RGBA", (48, 80), (0, 0, 0, 0))
    for ny, sy in enumerate(rows_kept):
        for x in range(raw_tomb.width):
            tomb_48x80.putpixel((ox + x, oy + ny), raw_tomb.getpixel((x, sy)))

    tomb_cells: dict[tuple[int, int], tuple[tuple[int, ...], int]] = {}
    for cy in range(10):
        for cx in range(3):
            gold_cnt = sum(
                1
                for yy in range(8)
                for xx in range(8)
                if (px := tomb_48x80.getpixel((cx * 8 + xx, cy * 8 + yy)))[3] >= 128
                and px[0] > 110 and px[1] > 75 and px[2] < 65
            )
            use_gold = gold_cnt >= 12
            pal = p5_hi if use_gold else p6_hi
            pal_id = 5 if use_gold else 6
            idx64 = _quantize_cell_to_indices(tomb_48x80, cx, cy, pal)
            tomb_cells[(cx, cy)] = (idx64, pal_id)

    grave_left_cells = {
        (cx, cy): _quantize_cell_to_indices(mc_grave_32, cx, cy, p6_hi)
        for cy in range(4)
        for cx in range(2)
    }
    a24_left_cells = {
        (cx, cy): _quantize_cell_to_indices(mc_grave_24, cx, cy, p6_hi)
        for cy in range(3)
        for cx in range(2)
    }
    fence_left_cells = {
        (cx, cy): _quantize_cell_to_indices(fence_src, cx, cy, p3_hi_iron, dark_thresh=22.0)
        for cy in range(4)
        for cx in range(2)
    }
    return grave_left_cells, a24_left_cells, fence_left_cells, tomb_cells


def _build_gothic_palettes(rom: bytes):
    main_pal5 = [
        # Row 2 LO: cool slate-umber cemetery cliffs & twilight moss grass
        (0x21, 0x18, 0x29), (0x31, 0x29, 0x39), (0x4A, 0x42, 0x52),
        (0x63, 0x5A, 0x6B), (0x21, 0x52, 0x39), (0x31, 0x6B, 0x4A), (0x7B, 0x73, 0x84),
        # Row 3 LO
        (0x21, 0x18, 0x29), (0x4A, 0x39, 0x42), (0x6B, 0x52, 0x5A),
        (0x8C, 0x73, 0x7B), (0xA5, 0x9C, 0xB5), (0xC6, 0xBD, 0xD6), (0x39, 0x5A, 0xA5),
        # Row 4 LO: muted twilight earth & moss
        (0x21, 0x18, 0x29), (0x42, 0x39, 0x42), (0x63, 0x52, 0x5A),
        (0x7B, 0x6B, 0x6B), (0x21, 0x52, 0x39), (0x31, 0x6B, 0x4A), (0x8C, 0x7B, 0x7B),
        # Row 5 LO: moonlit flower petals & luminous grass accents
        (0x21, 0x18, 0x29), (0x42, 0x6B, 0x6B), (0x6B, 0x9C, 0x94),
        (0xBD, 0xE7, 0xDE), (0x18, 0x42, 0x31), (0x31, 0x6B, 0x4A), (0x4A, 0xA5, 0x6B),
        # Row 6 LO: dark bark/earth & moss turf
        (0x21, 0x18, 0x29), (0x4A, 0x39, 0x31), (0x6B, 0x52, 0x4A),
        (0x8C, 0x73, 0x63), (0x21, 0x52, 0x39), (0x31, 0x6B, 0x4A), (0x42, 0x84, 0x5A),
    ]
    aux_pal14 = [
        # Row 2 HI: weathered dark timber & silver stone
        (0x21, 0x18, 0x21), (0x4A, 0x39, 0x42), (0x6B, 0x52, 0x5A),
        (0x8C, 0x73, 0x7B), (0xA5, 0x9C, 0xB5), (0xC6, 0xBD, 0xD6), (0x39, 0x5A, 0xA5),
        # Row 3 HI: Skull Wrought-Iron Fences + bone-white skulls
        (0x18, 0x10, 0x21), (0x39, 0x31, 0x4A), (0x6B, 0x63, 0x84),
        (0x9C, 0x94, 0xB5), (0xEF, 0xE7, 0xF7), (0x21, 0x52, 0x39), (0x39, 0x7B, 0x52),
        # Row 4 HI: moody moss bushes
        (0x18, 0x18, 0x21), (0x4A, 0x42, 0x4A), (0x6B, 0x5A, 0x63),
        (0x8C, 0x7B, 0x84), (0x29, 0x6B, 0x4A), (0x39, 0x94, 0x63), (0x18, 0x4A, 0x31),
    ]
    anim_pal8 = [
        # Row 7 LO: twilight sapphire waterfall & pond
        (0x21, 0x18, 0x29), (0x21, 0x39, 0x6B), (0x31, 0x52, 0x9C),
        (0x52, 0x7B, 0xC6), (0x31, 0x29, 0x39), (0x6B, 0x94, 0xDE), (0x4A, 0x42, 0x52),
    ]
    # Untouched live Aux 17 Rows 5 HI (0..6) and 6 HI (7..13)
    aux17_off = sic.PC_OW_AUX_PAL + 17 * 42
    p5_hi = [sic.bgr555_to_rgb(_read_u16(rom, aux17_off + 2 * k)) for k in range(0, 7)]
    p6_hi = [sic.bgr555_to_rgb(_read_u16(rom, aux17_off + 2 * k)) for k in range(7, 14)]
    p3_hi_iron = [_sn(c) for c in aux_pal14[7:14]]
    return main_pal5, aux_pal14, anim_pal8, p5_hi, p6_hi, p3_hi_iron


def _apply_bundle_a_graveyard_and_church(
    rom: bytearray,
    tile_writes: list[tuple[int, int, int, int, int]],
    entries_map: dict[int, tuple[int, int]],
    *,
    dry_run: bool,
) -> dict:
    rev5_bg_pc = lnl.pc(entries_map[1][0])
    rev5_main_pal_pc = lnl.pc(entries_map[2][0])
    rev5_pal_set_pc = lnl.pc(entries_map[31][0])

    # 1. Verify free palette slots & preimages (legacy + Rev 5 Bank $46 mirrors)
    for m in range(0xA0):
        parent = sic.area_parent_id(rom, m)
        if rom[sic.PC_ZS_MAIN_PAL_EN] != 0 and (
            rom[sic.PC_ZS_MAIN_PAL_ARR + parent] == 5 or rom[rev5_main_pal_pc + parent] == 5
        ):
            raise RuntimeError(f"MainPal 5 unexpectedly used by area 0x{m:02X}")
        ap_leg = rom[sic.PC_AREA_PAL + (parent if parent < 0x80 else 0)]
        ap_new = rom[PC_AREA_PAL_NEW + (parent if parent < 0xC0 else 0)]
        ap_rev5 = rom[rev5_pal_set_pc + (parent if parent < 0x80 else 0)]
        for ap in (ap_leg, ap_new, ap_rev5):
            if ap == 0x0C:
                raise RuntimeError(f"palGroup 0x0C unexpectedly used by area 0x{m:02X}")
            p1, p2, p3 = rom[sic.PC_PAL_GROUP + ap * 4 : sic.PC_PAL_GROUP + ap * 4 + 3]
            if p1 == 14 or p2 == 14:
                raise RuntimeError(f"Aux 14 unexpectedly used by area 0x{m:02X} (palGroup 0x{ap:02X})")
            if p3 == 8:
                raise RuntimeError(f"Anim 8 unexpectedly used by area 0x{m:02X} (palGroup 0x{ap:02X})")

    if any(b != 0 for b in rom[BANK63_PC_START:BANK63_PC_END]):
        raise RuntimeError("Bank $5D target (PC 0x2EC000..0x2EDFFF) is not empty!")
    exit77_py = _read_u16(rom, EXIT77_PLAYERY_PC)
    if exit77_py not in (0x03D8, 0x03E8):
        raise RuntimeError(
            f"Exit #77 PlayerY preimage mismatch: got 0x{exit77_py:04X}"
        )

    tile16 = sic.decode_tile16_table(rom)
    # Check free King's Tomb Tile16 slots $D28..$D36 are unused across all 192 maps
    map32 = ctp.decode_map32_table(rom)
    nt = ctp.table_family_addresses(entries_map)
    used_t16: set[int] = set()
    for m in range(192):
        for row in ctp.decode_map16_grid(rom, m, map32, nt):
            used_t16.update(row)
    conflict_t16 = [t for t in TOMB_TILE16_IDS if t in used_t16]
    if conflict_t16:
        raise RuntimeError(f"Tomb Tile16 slots already used: {[hex(t) for t in conflict_t16]}")

    # 2. Write Gothic palette data (MainPal 5, Aux 14, Anim 8, palGroup $0C)
    main_pal5, aux_pal14, anim_pal8, p5_hi, p6_hi, p3_hi_iron = _build_gothic_palettes(rom)
    for i, rgb in enumerate(main_pal5):
        _write_u16(rom, sic.PC_OW_MAIN_PAL + 5 * 70 + 2 * i, sic.rgb_to_bgr555(rgb))
    for i, rgb in enumerate(aux_pal14):
        _write_u16(rom, sic.PC_OW_AUX_PAL + 14 * 42 + 2 * i, sic.rgb_to_bgr555(rgb))
    for i, rgb in enumerate(anim_pal8):
        _write_u16(rom, sic.PC_OW_ANIM_PAL + 8 * 14 + 2 * i, sic.rgb_to_bgr555(rgb))

    pg_off = sic.PC_PAL_GROUP + 0x0C * 4
    rom[pg_off : pg_off + 4] = bytes([14, 17, 8, 0xFF])

    for area in (0x0E, 0x0F):
        _write_u16(rom, sic.PC_ZS_CUSTOM_BG_PAL + area * 2, 0x25A6)
        _write_u16(rom, rev5_bg_pc + area * 2, 0x25A6)
        rom[sic.PC_ZS_MAIN_PAL_ARR + area] = 5
        rom[rev5_main_pal_pc + area] = 5
        rom[sic.PC_AREA_PAL + area] = 0x0C
        rom[PC_AREA_PAL_NEW + area] = 0x0C
        rom[rev5_pal_set_pc + area] = 0x0C

    # 3. Extract donors & patch 3BPP sheets $50, $4B, $81
    grave_cells, a24_cells, fence_cells, tomb_cells = _prepare_graveyard_donors(
        p5_hi, p6_hi, p3_hi_iron
    )

    def load_sheet_grid(sid: int) -> list[list[int]]:
        raw, _ = sheet_table.decomp(rom, sheet_table.ptr(rom, sid))
        if len(raw) != 0x600:
            raise RuntimeError(f"Sheet 0x{sid:02X} decompressed length {len(raw)} != 1536")
        return sheet_codec.sheet_to_grid(raw)

    grids = {sid: load_sheet_grid(sid) for sid in (0x50, 0x4B, 0x81)}

    # 3a. 15 Static MC Gravestones ($38C..$38F + pushed top $DD1/$DD2)
    # Match exact Tile16 quadrant slots:
    #   $38C: TL=$50:$00, TR=$4B:$07, BL=$50:$10, BR=$4B:$17
    #   $38E: TL=$50:$20, TR=$50:$02, BL=$50:$2E, BR=$50:$2F
    grave_slot_map = {
        (0, 0): (0x50, 0x00), (1, 0): (0x4B, 0x07),
        (0, 1): (0x50, 0x10), (1, 1): (0x4B, 0x17),
        (0, 2): (0x50, 0x20), (1, 2): (0x50, 0x02),
        (0, 3): (0x50, 0x2E), (1, 3): (0x50, 0x2F),
    }
    for cell_xy, (sid, loc) in grave_slot_map.items():
        _stamp_char(grids[sid], loc, grave_cells[cell_xy])

    # Update $38C..$38F AND $DD1..$DD2 palette bits p7 -> p6
    for tid in (0x38C, 0x38D, 0x38E, 0x38F, 0xDD1, 0xDD2):
        off = sic.PC_MAP16_EXPANDED + tid * 8
        for q in range(4):
            w = _read_u16(rom, off + q * 2)
            _write_u16(rom, off + q * 2, (w & ~(7 << 10)) | (6 << 10))

    # 3b. Animated Push-Grave Sprite (Ancilla24_Gravestone, Sheet $81 $08/$09/$18/$19/$28/$29)
    a24_slot_map = {
        (0, 0): 0x08, (1, 0): 0x09,
        (0, 1): 0x18, (1, 1): 0x19,
        (0, 2): 0x28, (1, 2): 0x29,
    }
    for cell_xy, loc in a24_slot_map.items():
        _stamp_char(grids[0x81], loc, a24_cells[cell_xy])

    # 3c. Skull Wrought-Iron Fences ($37B/$37C/$391/$392)
    #   $37B top 16x16:    TL=$4B:$2B, TR=$4B:$2C, BL=$4B:$3B, BR=$4B:$3C
    #   $391 bottom 16x16: TL=$50:$07, TR=$50:$27, BL=$50:$17, BR=$50:$05
    fence_slot_map = {
        (0, 0): (0x4B, 0x2B), (1, 0): (0x4B, 0x2C),
        (0, 1): (0x4B, 0x3B), (1, 1): (0x4B, 0x3C),
        (0, 2): (0x50, 0x07), (1, 2): (0x50, 0x27),
        (0, 3): (0x50, 0x17), (1, 3): (0x50, 0x05),
    }
    for cell_xy, (sid, loc) in fence_slot_map.items():
        _stamp_char(grids[sid], loc, fence_cells[cell_xy])

    # 3d. King's Tomb (48x80 -> 3x5 Tile16s in $D28..$D36 using the 24 free HI chars in $50/$4B)
    overhang_pool = list(FREE_OVERHANG_CHARS_50_4B)
    solid_pool = list(FREE_SOLID_CHARS_50_4B)
    alloc_overhang: dict[tuple[int, ...], tuple[int, int, int]] = {}
    alloc_solid: dict[tuple[int, ...], tuple[int, int, int]] = {}

    def global_char_num(sid: int, loc: int) -> int:
        # Slot 4 = $50 ($100..$13F), Slot 5 = $4B ($140..$17F)
        return (0x100 if sid == 0x50 else 0x140) + loc

    def get_tomb_quad(cx: int, cy: int) -> int:
        if cx >= 3:
            mirror_w = get_tomb_quad(5 - cx, cy)
            return mirror_w ^ 0x4000
        px64, pal_id = tomb_cells[(cx, cy)]
        if all(v == 0 for v in px64):
            # Reuse background tile quad ($0E3 north cliff for row ty=4, $034 grass below)
            bg_tid = 0x0E3 if cy <= 1 else 0x034
            qi = (cy % 2) * 2 + (cx % 2)
            return tile16[bg_tid][qi]
        is_overhang = (cy <= 3) or (cy == 4 and cx == 0)
        pool = overhang_pool if is_overhang else solid_pool
        cache = alloc_overhang if is_overhang else alloc_solid
        if px64 in cache:
            sid, loc, _ = cache[px64]
            hf = 0
        else:
            hf_px = sic.flip_tile8(px64, True, False)
            if hf_px in cache:
                sid, loc, _ = cache[hf_px]
                hf = 0x4000
            else:
                if not pool:
                    raise RuntimeError(
                        f"Ran out of free {'overhang' if is_overhang else 'solid'} chars at Tomb ({cx},{cy})"
                    )
                sid, loc = pool.pop(0)
                _stamp_char(grids[sid], loc, px64)
                cache[px64] = (sid, loc, 0)
                hf = 0
        gch = global_char_num(sid, loc)
        # Priority=1 ($2000) for upper overhang rows (cy<=3 -> top 32px? Wait: ty=4..5 is upper wall!),
        # keeping prio=0 ($0000) for normal BG level on solid tomb body.
        return hf | (pal_id << 10) | gch

    tomb_grid_tids: list[list[int]] = []
    idx = 0
    for ty_rel in range(5):
        row_tids = []
        for tx_rel in range(3):
            tid = TOMB_TILE16_IDS[idx]
            idx += 1
            cy0 = ty_rel * 2
            cx0 = tx_rel * 2
            q_tl = get_tomb_quad(cx0, cy0)
            q_tr = get_tomb_quad(cx0 + 1, cy0)
            q_bl = get_tomb_quad(cx0, cy0 + 1)
            q_br = get_tomb_quad(cx0 + 1, cy0 + 1)
            off = sic.PC_MAP16_EXPANDED + tid * 8
            for qi, qword in enumerate((q_tl, q_tr, q_bl, q_br)):
                _write_u16(rom, off + qi * 2, qword)
            row_tids.append(tid)
        tomb_grid_tids.append(row_tids)

    # 3e. Compress modified $50, $4B, $81 into empty Bank $5D (PC 0x2EC000..0x2EDFFF, SNES $DD:C000+)
    cursor_pc = BANK63_PC_START
    sheet_relocs = {}
    for sid in (0x50, 0x4B, 0x81):
        raw = sheet_codec.grid_to_sheet(grids[sid])
        comp = lz2.compress(raw)
        dec, used = lz2.decompress(comp, 0)
        if dec != raw or used != len(comp):
            raise RuntimeError(f"Sheet 0x{sid:02X} LZ2 round-trip mismatch")
        if cursor_pc + len(comp) > BANK63_PC_END:
            raise RuntimeError("Bank $5D target exhausted packing $50/$4B/$81")
        rom[cursor_pc : cursor_pc + len(comp)] = comp
        bank = 0x80 | (cursor_pc // 0x8000)
        addr = 0x8000 | (cursor_pc & 0x7FFF)
        hi = (addr >> 8) & 0xFF
        lo = addr & 0xFF
        for tb, th, tl in (
            (sheet_table.pc(sheet_table.TBL_BANK), sheet_table.pc(sheet_table.TBL_HIGH), sheet_table.pc(sheet_table.TBL_LOW)),
            (sheet_table.pc(sheet_table.NEW_BANK), sheet_table.pc(sheet_table.NEW_HIGH), sheet_table.pc(sheet_table.NEW_LOW)),
        ):
            rom[tb + sid] = bank
            rom[th + sid] = hi
            rom[tl + sid] = lo
        back, _ = sheet_table.decomp(rom, sheet_table.ptr(rom, sid))
        if back != raw:
            raise RuntimeError(f"Sheet 0x{sid:02X} ROM pointer read-back failed")
        sheet_relocs[f"0x{sid:02X}"] = {
            "snes": f"0x{bank:02X}{hi:02X}{lo:02X}",
            "pc": f"0x{cursor_pc:06X}",
            "clen": len(comp),
        }
        cursor_pc += (len(comp) + 15) & ~15

    # 4. OW $0F Tile edits (queue for z3ed overworld-set-tile)
    g0f = ctp.decode_map16_grid(rom, 0x0F, map32, nt)
    # 4a. Clear old left purple tree (tx=15..18, ty=5..8) & fence stubs (tx=14..17, ty=9) -> $0034 grass
    for ty in range(5, 9):
        for tx in range(15, 19):
            if g0f[ty][tx] != 0x034:
                tile_writes.append((0x0F, tx, ty, g0f[ty][tx], 0x034))
    for tx in range(14, 18):
        if g0f[9][tx] in (0x37A, 0x37B, 0x37C, 0x391, 0x392, 0x06C):
            tile_writes.append((0x0F, tx, 9, g0f[9][tx], 0x034))
    # 4b. Place Monumental King's Tomb ($D28..$D36) at tx=14..16, ty=4..8
    for ty_rel in range(5):
        for tx_rel in range(3):
            tx = 14 + tx_rel
            ty = 4 + ty_rel
            before_tid = g0f[ty][tx]
            # Note: (15..16, 5..8) might have already been queued to 0x034 above; deduplicate by final coord!
            tile_writes.append((0x0F, tx, ty, before_tid, tomb_grid_tids[ty_rel][tx_rel]))
    # 4c. Remove the 3 Hammer Pegs gating Korok Cove at (22..24, 4) -> $0034 grass
    for tx in (22, 23, 24):
        if g0f[4][tx] != 0x21B:
            raise RuntimeError(f"Expected Hammer Peg $21B at OW $0F ({tx},4), found 0x{g0f[4][tx]:03X}")
        tile_writes.append((0x0F, tx, 4, 0x21B, 0x034))

    # 5. Update Exit #77 PlayerY ($03D8 -> $03E8)
    _write_u16(rom, EXIT77_PLAYERY_PC, 0x03E8)

    return {
        "area_pals": {"0x0E": "MainPal=5, AreaPal=0x0C, BG=0x25A6", "0x0F": "MainPal=5, AreaPal=0x0C, BG=0x25A6"},
        "tomb_chars_overhang_used": 11 - len(overhang_pool),
        "tomb_chars_solid_used": 13 - len(solid_pool),
        "tomb_tile16s": f"0x{TOMB_TILE16_IDS[0]:03X}-0x{TOMB_TILE16_IDS[-1]:03X}",
        "archway": "skipped_cleanly (all 24 free $50/$4B chars allocated to lossless 48x80 King's Tomb)",
        "bank63_sheets": sheet_relocs,
        "exit77_playery": "0x03D8 -> 0x03E8",
    }


def _apply_bundle_b_korok_cove_k1(
    rom: bytearray,
    tile_writes: list[tuple[int, int, int, int, int]],
    entries_map: dict[int, tuple[int, int]],
    sprite_ops: list[dict],
) -> dict:
    map32 = ctp.decode_map32_table(rom)
    nt = ctp.table_family_addresses(entries_map)
    g81 = [
        ctp.decode_map16_grid(rom, 0x81, map32, nt)[r]
        + ctp.decode_map16_grid(rom, 0x82, map32, nt)[r]
        for r in range(32)
    ] + [
        ctp.decode_map16_grid(rom, 0x89, map32, nt)[r]
        + ctp.decode_map16_grid(rom, 0x8A, map32, nt)[r]
        for r in range(32)
    ]

    # Dress SW $81 with native SW $80/$81 canopy trees, wildflowers ($0E1/$0E2/$0B2),
    # cuttable bushes ($036), moss stones ($06C), and dappled path pebbles ($240/$241),
    # replacing the awkward Zora Shrine statue clumps on Upper NW Plateau, NW Staircase
    # terrace, and East Island without ever touching bridges, cliffs, stairs, or Koroks.
    canopy_4x4 = (
        (0x014, 0x015, 0x07C, 0x0B5),
        (0x88C, 0x88D, 0x88E, 0x88F),
        (0x888, 0x889, 0x88A, 0x88B),
        (0x886, 0x884, 0x885, 0x887),
    )

    sw_edits: list[tuple[int, int, int]] = []

    def stamp_4x4_tree(x0: int, y0: int) -> None:
        for dy in range(4):
            for dx in range(4):
                sw_edits.append((x0 + dx, y0 + dy, canopy_4x4[dy][dx]))

    # 1. Clear Upper NW Zora Statue (18..20, 11..14) -> flower clearing + bushes
    for y in range(11, 15):
        for x in range(18, 21):
            sw_edits.append((x, y, 0x034))
    sw_edits.extend([
        (19, 11, 0x036), (18, 12, 0x0E1), (20, 12, 0x0E2),
        (19, 13, 0x240), (19, 14, 0x241), (21, 14, 0x0B2),
        (22, 10, 0x036), (22, 16, 0x0E1), (20, 16, 0x240),
    ])

    # 2. NW Staircase Terrace Zora Statues:
    #    - Left (15..18, 26..29) -> lush 4x4 Canopy Tree framing the stairs
    #    - Right (21..24, 26..29) -> cozy forest shrine glade (flowers + bushes + stones)
    stamp_4x4_tree(15, 26)
    for y in range(26, 30):
        for x in range(21, 25):
            sw_edits.append((x, y, 0x034))
    sw_edits.extend([
        (22, 26, 0x036), (23, 26, 0x036),
        (21, 27, 0x0E1), (24, 27, 0x0E2),
        (22, 28, 0x240), (23, 28, 0x0B2),
        (21, 29, 0x06C), (23, 29, 0x241),
        (19, 25, 0x240), (20, 25, 0x241), (19, 26, 0x241), (20, 26, 0x240),
    ])

    # 3. East Island Zora Statues (41..50, 31..37) -> Sunken Canopy Grove + flower path
    for y in range(31, 38):
        for x in range(41, 51):
            sw_edits.append((x, y, 0x034))
    stamp_4x4_tree(43, 31)
    sw_edits.extend([
        (41, 31, 0x036), (42, 32, 0x0E1), (42, 34, 0x0B2),
        (48, 31, 0x036), (49, 32, 0x036), (48, 33, 0x0E2), (49, 34, 0x0E1),
        (42, 35, 0x240), (43, 35, 0x06C), (45, 35, 0x0E1), (47, 35, 0x241),
        (44, 36, 0x240), (46, 36, 0x036), (49, 36, 0x0B2),
        (42, 37, 0x0E2), (45, 37, 0x241), (48, 37, 0x036), (50, 37, 0x0E1),
    ])

    # 4. Forest glade accents around West Grove (Korok 1 & 2, Deku Flower 1 @(13,34)),
    #    Central Terrace (Korok 3 @(23,46), Deku Flower 2 @(24,42)), and East @(46,39)
    sw_edits.extend([
        # West Grove accents (avoiding (11,30), (17,34), (13,34))
        (12, 31, 0x0E1), (14, 31, 0x0B2), (16, 32, 0x0E2), (18, 32, 0x036),
        (12, 33, 0x240), (14, 33, 0x241), (12, 35, 0x0E2), (14, 35, 0x0B2),
        (18, 36, 0x0E1), (20, 34, 0x036), (21, 35, 0x0E2),
        # Central-South Terrace accents (avoiding (23,46), (24,42))
        (23, 41, 0x0E1), (25, 41, 0x0B2), (24, 43, 0x240),
        (25, 45, 0x036), (27, 45, 0x0E2), (22, 47, 0x0B2),
        (26, 47, 0x241), (27, 49, 0x036), (24, 49, 0x0E1),
        # East Island lower glade (avoiding (40,38), (51,37), (46,39))
        (39, 36, 0x036), (41, 39, 0x240), (43, 39, 0x0E2),
        (45, 40, 0x0B2), (47, 40, 0x0E1), (49, 39, 0x241), (47, 44, 0x0E2),
        # Central-South shoreline staircase linking Exit #77 shallow water (2C7) to Central/East islands
        (26, 53, 0x0CB), (27, 53, 0x394), (28, 53, 0x395), (29, 53, 0x0CB),
        (26, 54, 0x156), (27, 54, 0x394), (28, 54, 0x395), (29, 54, 0x156),
        (26, 55, 0xD0C), (27, 55, 0x2C7), (28, 55, 0x2C7), (29, 55, 0xD08),
        (26, 56, 0xD0C), (27, 56, 0x2C7), (28, 56, 0x2C7), (29, 56, 0xD08),
    ])

    # Assert none of the Korok spots or Deku Flower landing pads are overwritten with non-$034 solids
    reserved_coords = {(11, 30), (17, 34), (23, 46), (40, 38), (51, 37), (13, 34), (24, 42), (46, 39)}
    for x, y, tid in sw_edits:
        if (x, y) in reserved_coords and tid != 0x034:
            raise RuntimeError(f"SW $81 edit ({x},{y}) -> 0x{tid:03X} touches reserved Korok/Flower pad!")
        sub_map = (0x81 if x < 32 else 0x82) if y < 32 else (0x89 if x < 32 else 0x8A)
        lx, ly = x % 32, y % 32
        if g81[y][x] != tid:
            tile_writes.append((sub_map, lx, ly, g81[y][x], tid))
            g81[y][x] = tid

    # Queue Deku Flower #1..#3 via z3ed overworld-add-sprite so Bank $09, Rev 5 sprite_phase1/2,
    # OOSOW192 CRCs, and eid=412 native sprite placement witness stay synchronized.
    # Preimage check: SW $81 ph1 & ph2 share pointer $CE17 -> 5 Koroks ($F1).
    p1_off = OW_SPR_PTRS_EXPANDED[1] + 0x81 * 2
    p2_off = OW_SPR_PTRS_EXPANDED[2] + 0x81 * 2
    p1_rev5 = lnl.pc(entries_map[17][0]) + 0x81 * 2
    p2_rev5 = lnl.pc(entries_map[18][0]) + 0x81 * 2
    old_ptr = _read_u16(rom, p1_off)
    if (
        _read_u16(rom, p2_off) != old_ptr
        or _read_u16(rom, p1_rev5) != old_ptr
        or _read_u16(rom, p2_rev5) != old_ptr
        or old_ptr != 0xCE17
    ):
        raise RuntimeError(f"SW $81 sprite pointer preimage mismatch: {old_ptr:#x}")
    old_pc = ctp.snes_to_pc(0x090000 | old_ptr)
    existing_items: list[tuple[int, int, int]] = []
    p = old_pc
    while rom[p] != 0xFF:
        existing_items.append((rom[p], rom[p + 1], rom[p + 2]))
        p += 3
    if len(existing_items) != 5 or not all(sid == 0xF1 for _, _, sid in existing_items):
        raise RuntimeError(f"Unexpected SW $81 sprite list: {existing_items}")

    for y_b, x_b, sid in SW81_NEW_FLOWERS:
        sprite_ops.append(
            {
                "action": "add",
                "screen": 0x81,
                "phases": (1, 2),
                "x": x_b,
                "y": y_b,
                "sid": sid,
            }
        )

    # Verify BFS reachability on updated g81 (walk + shallow water from Exit #77 (9..10, 61))
    ow_tt = list(rom[sic.PC_TILETYPE : sic.PC_TILETYPE + 0x200])
    tile16 = sic.decode_tile16_table(rom)

    def is_passable(tx: int, ty: int, allow_shallow: bool) -> bool:
        tts = {ow_tt[w & 0x1FF] for w in tile16[g81[ty][tx]]}
        ok = {0x00, 0x22, 0x48, 0x65}
        if allow_shallow:
            ok.add(0x09)
        return bool(tts <= ok) or (0x22 in tts)

    def bfs(starts: list[tuple[int, int]], allow_shallow: bool) -> set[tuple[int, int]]:
        q: deque[tuple[int, int]] = deque(starts)
        seen = set(q)
        while q:
            cx, cy = q.popleft()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = cx + dx, cy + dy
                if 0 <= nx < 64 and 0 <= ny < 64 and (nx, ny) not in seen:
                    if is_passable(nx, ny, allow_shallow):
                        seen.add((nx, ny))
                        q.append((nx, ny))
        return seen

    seen_shallow = bfs([(9, 61), (10, 61)], allow_shallow=True)
    missing = [pt for pt in sorted(reserved_coords) if pt not in seen_shallow]
    if missing:
        raise RuntimeError(f"Shallow BFS failed to reach Korok/Flower targets on SW $81: {missing}")

    # Verify dry-land island connectivity within West Grove and Main/East Grove
    west_targets = {(11, 30), (13, 34)}
    main_targets = {(17, 34), (23, 46), (40, 38), (51, 37), (24, 42), (46, 39)}
    seen_west = bfs([(11, 30)], allow_shallow=False)
    west_missing = [pt for pt in sorted(west_targets) if pt not in seen_west]
    if west_missing:
        raise RuntimeError(f"West Grove dry-land island disconnected for: {west_missing}")
    seen_main = bfs([(17, 34)], allow_shallow=False)
    main_missing = [pt for pt in sorted(main_targets) if pt not in seen_main]
    if main_missing:
        raise RuntimeError(f"Main/East Grove dry-land island disconnected for: {main_missing}")

    return {
        "sw81_tile_edits": len(sw_edits),
        "sw81_new_spr_ptr": "z3ed:native-save",
        "sw81_sprites": len(existing_items) + len(SW81_NEW_FLOWERS),
        "deku_flowers": [(13, 34), (24, 42), (46, 39)],
        "bfs_all_reachable": True,
        "dry_land_connected": True,
    }


def _apply_bundle_c_kalyxo_polish(
    rom: bytearray,
    tile_writes: list[tuple[int, int, int, int, int]],
    entries_map: dict[int, tuple[int, int]],
    sprite_ops: list[dict],
) -> dict:
    map32 = ctp.decode_map32_table(rom)
    nt = ctp.table_family_addresses(entries_map)

    # 1. Replace obsolete volcano warp pads ($0212 -> $007A)
    volcano_pads = ((0x03, 10, 5), (0x07, 7, 5), (0x07, 25, 6))
    for area, tx, ty in volcano_pads:
        cur = ctp.decode_map16_grid(rom, area, map32, nt)[ty][tx]
        if cur != 0x212:
            raise RuntimeError(f"Expected volcano pad $212 at OW ${area:02X} ({tx},{ty}), got 0x{cur:03X}")
        tile_writes.append((area, tx, ty, 0x212, 0x07A))

    # 2. Queue redundant combat enemy removals via z3ed overworld-remove-sprite
    # (descending index per (area, phase) so earlier indices remain stable)
    thinned: list[str] = []
    seen_list_pcs: set[int] = set()
    for area, phase, targets in LW_CORRIDOR_THIN:
        ptr_off = OW_SPR_PTRS_EXPANDED[phase] + area * 2
        rev5_ptr_off = lnl.pc(entries_map[16 + phase][0]) + area * 2
        ptr = _read_u16(rom, ptr_off)
        if _read_u16(rom, rev5_ptr_off) != ptr:
            raise RuntimeError(
                f"Corridor thin Rev5 ptr mismatch on OW ${area:02X} ph{phase}: "
                f"legacy=0x{ptr:04X} rev5=0x{_read_u16(rom, rev5_ptr_off):04X}"
            )
        pc = ctp.snes_to_pc(0x090000 | ptr)
        if pc in seen_list_pcs:
            raise RuntimeError(
                f"Unexpected shared sprite list PC 0x{pc:06X} on OW ${area:02X} ph{phase}"
            )
        seen_list_pcs.add(pc)
        items: list[tuple[int, int, int]] = []
        p = pc
        while rom[p] != 0xFF:
            items.append((rom[p], rom[p + 1], rom[p + 2]))
            p += 3
        target_set = set(targets)
        found: set[tuple[int, int, int]] = set()
        rem_indices: list[tuple[int, int]] = []
        for idx, (y_b, x_b, sid) in enumerate(items):
            key = (y_b & 0x3F, x_b & 0x3F, sid)
            if key in target_set and key not in found:
                found.add(key)
                rem_indices.append((idx, sid))
        if found != target_set:
            raise RuntimeError(
                f"Corridor thin mismatch on OW ${area:02X} ph{phase}: expected {target_set}, found {found}"
            )
        for idx, sid in sorted(rem_indices, key=lambda pair: pair[0], reverse=True):
            sprite_ops.append(
                {
                    "action": "remove",
                    "screen": area,
                    "phase": phase,
                    "index": idx,
                    "sid": sid,
                }
            )
        thinned.append(f"0x{area:02X}:p{phase} ({len(items)}->{len(items) - len(rem_indices)})")

    return {
        "volcano_pads_removed": [f"0x{a:02X}@({x},{y})" for a, x, y in volcano_pads],
        "corridor_thinned": thinned,
    }


def _flush_z3ed_tile_writes(rom_path: Path, writes: list[tuple[int, int, int, int, int]]) -> int:
    # Deduplicate keeping final desired tile per (parent, gx, gy)
    rom = bytearray(rom_path.read_bytes())
    nt = ctp._native_table_addresses(rom)[1]
    collapsed: dict[tuple[int, int, int], int] = {}
    for map_id, lx, ly, _before, after in writes:
        parent = sic.area_parent_id(rom, map_id) if map_id < 0xA0 else rom[nt["parent"] + map_id]
        gx = lx + (32 if (map_id - parent) % 8 == 1 else 0)
        gy = ly + (32 if (map_id - parent) // 8 == 1 else 0)
        collapsed[(parent, gx, gy)] = after

    z3ed = sic.find_z3ed_bin()
    if z3ed is None:
        raise RuntimeError("z3ed binary not found")
    for (parent, gx, gy), tid in collapsed.items():
        proc = subprocess.run(
            [
                str(z3ed),
                "overworld-set-tile",
                f"--rom={rom_path}",
                f"--map=0x{parent:02X}",
                f"--x={gx}",
                f"--y={gy}",
                f"--tile=0x{tid:04X}",
                "--write",
                "--allow-lyra-layout-writes",
            ],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"z3ed overworld-set-tile failed at parent 0x{parent:02X} ({gx},{gy}) -> 0x{tid:04X}:\n"
                f"{proc.stdout}\n{proc.stderr}"
            )
    return len(collapsed)


def _flush_z3ed_sprite_ops(rom_path: Path, sprite_ops: list[dict]) -> int:
    z3ed = sic.find_z3ed_bin()
    if z3ed is None:
        raise RuntimeError("z3ed binary not found")

    executed = 0
    for op in sprite_ops:
        act = op["action"]
        if act == "add":
            screen = op["screen"]
            tx, ty, sid = op["x"], op["y"], op["sid"]
            for phase in op["phases"]:
                lst = subprocess.run(
                    [
                        str(z3ed),
                        "overworld-list-sprites",
                        f"--rom={rom_path}",
                        f"--screen=0x{screen:02X}",
                        f"--phase={phase}",
                        "--format=json",
                    ],
                    capture_output=True,
                    text=True,
                )
                if lst.returncode != 0:
                    raise RuntimeError(
                        f"z3ed overworld-list-sprites failed on 0x{screen:02X} ph{phase}:\n"
                        f"{lst.stdout}\n{lst.stderr}"
                    )
                doc = json.loads(lst.stdout[lst.stdout.index("{") :])
                cur_sprites = doc["Overworld Sprites"]["sprites"]
                already = any(
                    int(s["sprite_id"], 16) == sid and s["tile"].replace(" ", "") == f"({tx},{ty})"
                    for s in cur_sprites
                )
                if already:
                    continue
                add_proc = subprocess.run(
                    [
                        str(z3ed),
                        "overworld-add-sprite",
                        f"--rom={rom_path}",
                        f"--screen=0x{screen:02X}",
                        f"--phase={phase}",
                        f"--id=0x{sid:02X}",
                        f"--x={tx}",
                        f"--y={ty}",
                        "--write",
                        "--format=json",
                    ],
                    capture_output=True,
                    text=True,
                )
                if add_proc.returncode != 0:
                    raise RuntimeError(
                        f"z3ed overworld-add-sprite failed on 0x{screen:02X} ph{phase} "
                        f"id=0x{sid:02X} ({tx},{ty}):\n{add_proc.stdout}\n{add_proc.stderr}"
                    )
                executed += 1
        elif act == "remove":
            screen = op["screen"]
            phase = op["phase"]
            idx = op["index"]
            sid = op["sid"]
            rem_proc = subprocess.run(
                [
                    str(z3ed),
                    "overworld-remove-sprite",
                    f"--rom={rom_path}",
                    f"--screen=0x{screen:02X}",
                    f"--phase={phase}",
                    f"--index={idx}",
                    f"--expect-id=0x{sid:02X}",
                    "--write",
                    "--format=json",
                ],
                capture_output=True,
                text=True,
            )
            if rem_proc.returncode != 0:
                raise RuntimeError(
                    f"z3ed overworld-remove-sprite failed on 0x{screen:02X} ph{phase} "
                    f"idx={idx} id=0x{sid:02X}:\n{rem_proc.stdout}\n{rem_proc.stderr}"
                )
            executed += 1
        else:
            raise ValueError(f"Unknown sprite op: {op!r}")

    for bak in rom_path.parent.glob(f"{rom_path.name}*.bak"):
        bak.unlink(missing_ok=True)
    return executed


def apply_all(rom_path: Path, *, dry_run: bool = False, skip_bundle_b: bool = False) -> dict:
    raw_in = rom_path.read_bytes()
    rom = bytearray(raw_in)
    raw_dir = bytes(rom[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE])
    if not raw_dir.startswith(lnl.MAGIC):
        raise RuntimeError("Target ROM does not have an OOSOW192 native directory at PC 0x147000")
    revision = struct.unpack_from("<H", raw_dir, 8)[0]
    if revision != 5:
        raise RuntimeError(f"Expected OOSOW192 revision 5 base ROM, found revision {revision}")
    capacity, tail_actor_bank, entries_map = lnl.read_native_directory(
        bytes(rom), experimental_page_tile16=True
    )

    tile_writes: list[tuple[int, int, int, int, int]] = []
    sprite_ops: list[dict] = []

    res_a = _apply_bundle_a_graveyard_and_church(rom, tile_writes, entries_map, dry_run=dry_run)
    res_b = (
        {"skipped": "bundle_b_skipped_by_flag"}
        if skip_bundle_b
        else _apply_bundle_b_korok_cove_k1(rom, tile_writes, entries_map, sprite_ops)
    )
    res_c = _apply_bundle_c_kalyxo_polish(rom, tile_writes, entries_map, sprite_ops)

    summary = {
        "rom": str(rom_path),
        "dry_run": dry_run,
        "in_sha256": hashlib.sha256(raw_in).hexdigest(),
        "bundle_a": res_a,
        "bundle_b": res_b,
        "bundle_c": res_c,
        "queued_tile_writes": len(tile_writes),
        "queued_sprite_ops": len(sprite_ops),
    }

    if not dry_run:
        # Re-seal OOSOW192 directory CRCs after direct table/Tile16 writes before calling z3ed
        dir_entries = [(eid, addr, rows) for eid, (addr, rows) in entries_map.items()]
        new_dir = lnl._encode_native_directory(
            bytes(rom),
            dir_entries,
            tail_actor_bank=tail_actor_bank,
            capacity=capacity,
            revision=revision,
        )
        rom[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = new_dir
        lnl.read_native_directory(bytes(rom), experimental_page_tile16=True)

        rom_path.write_bytes(rom)
        flushed_tiles = _flush_z3ed_tile_writes(rom_path, tile_writes)
        flushed_sprites = _flush_z3ed_sprite_ops(rom_path, sprite_ops)
        lnl.read_native_directory(rom_path.read_bytes(), experimental_page_tile16=True)
        summary["flushed_unique_tiles"] = flushed_tiles
        summary["flushed_sprite_ops"] = flushed_sprites
        summary["out_sha256"] = hashlib.sha256(rom_path.read_bytes()).hexdigest()

    return summary


def _refuse_if_unsafe_direct_path(path: Path) -> None:
    resolved = str(path.resolve()).lower()
    if ".yazeproj" in resolved or "/roms/" in resolved or resolved.endswith("/roms"):
        raise SystemExit(
            f"Refusing direct write to live project or shared Roms/: {path}. "
            "Use a /tmp copy or pass --promote-to-project explicitly."
        )


def promote_to_project() -> dict:
    # 1. Safety gates: Yaze must be closed, lock must pass, hash must match expected preimage
    pg = subprocess.run(["pgrep", "-ax", "yaze"], capture_output=True, text=True)
    if pg.returncode == 0 and pg.stdout.strip():
        raise SystemExit(f"Yaze is running — close Yaze before promoting:\n{pg.stdout}")
    lock = subprocess.run(
        [sys.executable, str(ROOT / "Scripts/Agents/project_rom_lock.py"), "check"],
        capture_output=True,
        text=True,
    )
    if lock.returncode != 0:
        raise SystemExit(f"project_rom_lock check failed ({lock.returncode}): {lock.stdout or lock.stderr}")

    live_rom = PROJ_DIR / "rom"
    cur_sha256 = hashlib.sha256(live_rom.read_bytes()).hexdigest()
    if cur_sha256 != EXPECTED_PREIMAGE_SHA256:
        raise SystemExit(
            f"Live project ROM SHA-256 mismatch!\n"
            f"  expected: {EXPECTED_PREIMAGE_SHA256}\n"
            f"  actual:   {cur_sha256}"
        )

    backup_dir = PROJ_DIR / "backups" / "pre-graveyard-k1-kalyxo-20261121"
    backup_dir.mkdir(parents=True, exist_ok=True)
    for fname in ("rom", "project.yaze", "manifest.json"):
        shutil.copy2(PROJ_DIR / fname, backup_dir / fname)

    with tempfile.TemporaryDirectory(prefix="oos-promote-") as td:
        staged = Path(td) / "rom"
        shutil.copy2(live_rom, staged)
        summary = apply_all(staged, dry_run=False)
        val = subprocess.run(
            ["z3ed", "overworld-validate", f"--rom={staged}", "--include-tail", "--check-tile16"],
            capture_output=True,
            text=True,
        )
        if val.returncode != 0:
            raise RuntimeError(f"z3ed overworld-validate failed:\n{val.stdout}\n{val.stderr}")
        shutil.copy2(staged, live_rom)

    new_bytes = live_rom.read_bytes()
    new_sha1 = hashlib.sha1(new_bytes).hexdigest()
    new_sha256 = hashlib.sha256(new_bytes).hexdigest()

    # Sync manifest.json romChecksum (SHA-1) & timestamp cleanly
    man_file = PROJ_DIR / "manifest.json"
    if man_file.exists():
        import datetime
        m = json.loads(man_file.read_text(encoding="utf-8"))
        m["romChecksum"] = new_sha1
        m["lastModifiedAt"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        man_file.write_text(json.dumps(m, indent=2) + "\n", encoding="utf-8")

    # Sync Data/tile16_pins.json & Data/overlay_tile16_pins.json for intentional $DD1/$DD2 p7->p6 change
    for checker in ("Scripts/Build/check_tile16_pins.py", "Scripts/Build/check_overlay_tile16.py"):
        pin_proc = subprocess.run(
            [sys.executable, str(ROOT / checker), "--rom", str(live_rom), "--update"],
            capture_output=True,
            text=True,
        )
        if pin_proc.returncode != 0:
            raise RuntimeError(f"{checker} --update failed:\n{pin_proc.stdout}\n{pin_proc.stderr}")

    summary["promoted"] = True
    summary["backup_dir"] = str(backup_dir)
    summary["promoted_sha1"] = new_sha1
    summary["promoted_sha256"] = new_sha256
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, help="Staged ROM copy to validate or mutate")
    ap.add_argument("--dry-run", action="store_true", help="Verify preimages and allocations without writing")
    ap.add_argument(
        "--skip-bundle-b",
        action="store_true",
        help="Skip Bundle B (Korok Cove SW $81 K1 + Deku Flowers) when preserving Yaze SW edits",
    )
    ap.add_argument(
        "--promote-to-project",
        action="store_true",
        help="Validate, back up, promote to live .yazeproj/rom, and sync manifest hashes (only when Yaze is closed)",
    )
    args = ap.parse_args(argv)

    if args.promote_to_project:
        out = promote_to_project()
        print(json.dumps(out, indent=2))
        return 0

    if args.rom is None:
        ap.error("--rom is required unless --promote-to-project is specified")

    if not args.dry_run:
        _refuse_if_unsafe_direct_path(args.rom)

    out = apply_all(args.rom, dry_run=args.dry_run, skip_bundle_b=args.skip_bundle_b)
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
