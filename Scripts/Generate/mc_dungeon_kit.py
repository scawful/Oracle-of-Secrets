#!/usr/bin/env python3
"""Universal Minish Cap Dungeon Interior Kit Builder & Yaze-Editable Round-Trip.

Extracts literal Capcom Minish Cap dungeon walls, corners, seamless 45-deg
diagonals, 6-tile pale-marble doors (open, iron-slat shutters, small key,
big key, lower-layer doors), surrounds, dynamic WallSel row-4 collision, and
half-row palettes from declarative Dungeons/Data/mc_kits/<theme>.mc_kit.json
specs into:
  1. Yaze/Aseprite-editable indexed 16-color PNGs (+ 8px bottom swatch strip)
     and 32-byte .pal companions under Data/graphics/editable/mc_kits/<theme>/.
  2. Standard WallSel kit artifacts (Dungeons/Data/kits/<kit>.{kit.json,slot3.txt,slot6.txt}
     + Dungeons/Data/wall_profiles/<profile>.words.json) for gen_wall_profiles.py.
  3. Room-scoped door/surround streams (slot0/slot2/slot5 .{txt,lz2}) under
     Dungeons/Data/mc_kits/<theme>/ with automated zero-black-hole BG1 checks.

Modes:
  --extract   Extract literal donor PNGs -> editable PNGs + kit txt/lz2/json.
  --from-png  Repack from user-edited Yaze/Aseprite indexed PNGs -> txt/lz2/json.
  --check     Verify zero drift between editable PNGs, .txt, and .lz2 streams.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Scripts/Generate"))
import lz2 as lz2_mod
import sheet_table


def bgr555_to_rgb(w: int) -> tuple[int, int, int]:
    return (((w & 31) * 255) // 31, (((w >> 5) & 31) * 255) // 31, (((w >> 10) & 31) * 255) // 31)


def parse_word(s: str) -> int:
    return int(str(s).replace("$", "").replace("0x", ""), 16)


def load_rom_sheet_3bpp(rom: bytes, sheet_id: int) -> list[list[list[int]]]:
    """Decompress one 64-tile 3bpp sheet from an unpatched LoROM base ROM."""
    raw_3bpp = sheet_table.decomp(rom, sheet_table.ptr(rom, sheet_id))[0]
    tiles = []
    for t in range(64):
        off = t * 24
        grid = [[0] * 8 for _ in range(8)]
        for y in range(8):
            p0 = raw_3bpp[off + y * 2]
            p1 = raw_3bpp[off + y * 2 + 1]
            p2 = raw_3bpp[off + 16 + y]
            for x in range(8):
                b = 7 - x
                grid[y][x] = ((p0 >> b) & 1) | (((p1 >> b) & 1) << 1) | (((p2 >> b) & 1) << 2)
        tiles.append(grid)
    return tiles


def tiles_to_txt(tiles: list[list[list[int]]]) -> str:
    """Serialize 64 8x8 tiles (0..7) into 32 lines x 128 chars (.1234567)."""
    lines = []
    for tr in range(4):
        for py in range(8):
            row_chars = []
            for tc in range(16):
                t = tiles[tr * 16 + tc]
                for px in range(8):
                    v = t[py][px]
                    row_chars.append("." if v == 0 else str(v))
            lines.append("".join(row_chars))
    return "\n".join(lines) + "\n"


def txt_to_tiles(text: str) -> list[list[list[int]]]:
    lines = [ln.rstrip("\r\n") for ln in text.splitlines() if ln.strip()]
    assert len(lines) == 32 and all(len(ln) == 128 for ln in lines), "Expected 32x128 sheet txt"
    tiles = []
    for tr in range(4):
        for tc in range(16):
            g = [[0] * 8 for _ in range(8)]
            for py in range(8):
                ln = lines[tr * 8 + py]
                for px in range(8):
                    ch = ln[tc * 8 + px]
                    g[py][px] = 0 if ch == "." else int(ch)
            tiles.append(g)
    return tiles


def tiles_to_3bpp_bytes(tiles: list[list[list[int]]]) -> bytes:
    out = bytearray(64 * 24)
    for idx, g in enumerate(tiles):
        off = idx * 24
        for y in range(8):
            p0 = p1 = p2 = 0
            for x in range(8):
                v = g[y][x] & 7
                b = 7 - x
                if v & 1: p0 |= 1 << b
                if v & 2: p1 |= 1 << b
                if v & 4: p2 |= 1 << b
            out[off + y * 2] = p0
            out[off + y * 2 + 1] = p1
            out[off + 16 + y] = p2
    return bytes(out)


def quantize_tile(patch: Image.Image, ramp_rgb: list[tuple[int, int, int]], forbid_zero: bool = True,
                  allow_black_zero: bool = False) -> list[list[int]]:
    """Quantize an 8x8 RGB patch into 3bpp indices 1..7 (or 0..7) against exact hardware BGR555 ramp."""
    assert patch.size == (8, 8)
    px = patch.convert("RGB")
    g = [[0] * 8 for _ in range(8)]
    for y in range(8):
        for x in range(8):
            r, gr, b = px.getpixel((x, y))
            if allow_black_zero and not forbid_zero and r < 16 and gr < 16 and b < 16:
                g[y][x] = 0
                continue
            best_i = 1
            best_d = 10**12
            for idx, (rr, gg, bb) in enumerate(ramp_rgb, start=1):
                dr, dg, db = r - rr, gr - gg, b - bb
                d = dr * dr * 2 + dg * dg * 4 + db * db * 3
                if d < best_d:
                    best_d = d
                    best_i = idx
            g[y][x] = best_i
    return g


def quantize_iron_door_tile(patch: Image.Image, *, preserve_bright_keyhole: bool = False) -> list[list[int]]:
    """Quantize a Capcom warm-iron/bronze shutter or locked door into dark frost-steel
    indices 1..5 of Row 2 HI so the closed gate pops with crisp contrast inside
    the pale frosted marble arch (indices 4..7).

    When preserve_bright_keyhole=True, cool neutral/silver pixels (keyhole ring & crest)
    keep high specular indices 5..7 while the red-bronze door plate maps into dark steel 1..4.
    """
    assert patch.size == (8, 8)
    px = patch.convert("RGB")
    g = [[1] * 8 for _ in range(8)]
    for y in range(8):
        for x in range(8):
            r, gr, b = px.getpixel((x, y))
            lum = 0.299 * r + 0.587 * gr + 0.114 * b
            is_warm_plate = (r > b + 28) and (r > gr + 12)
            if preserve_bright_keyhole and not is_warm_plate:
                # Silver keyhole / pale marble arch around the lock plate
                if lum < 40:
                    g[y][x] = 1
                elif lum < 105:
                    g[y][x] = 2
                elif lum < 155:
                    g[y][x] = 5
                elif lum < 205:
                    g[y][x] = 6
                else:
                    g[y][x] = 7
            else:
                # Heavy iron/frost-steel shutter slab & lock plate: dark recessed grooves (1) -> bevel (5)
                if lum < 42:
                    g[y][x] = 1
                elif lum < 88:
                    g[y][x] = 2
                elif lum < 126:
                    g[y][x] = 3
                elif lum < 165:
                    g[y][x] = 4
                else:
                    g[y][x] = 5
    return g


def crop_tiles(im: Image.Image, x: int, y: int, tw: int, th: int,
               ramp_rgb: list[tuple[int, int, int]], hflip: bool = False, vflip: bool = False,
               forbid_zero: bool = True) -> list[list[list[list[int]]]]:
    """Return [row][col] 2D grid of quantized 8x8 tiles."""
    sub = im.crop((x, y, x + tw * 8, y + th * 8))
    if hflip:
        sub = sub.transpose(Image.FLIP_LEFT_RIGHT)
    if vflip:
        sub = sub.transpose(Image.FLIP_TOP_BOTTOM)
    out = []
    for r in range(th):
        row = []
        for c in range(tw):
            tile_im = sub.crop((c * 8, r * 8, (c + 1) * 8, (r + 1) * 8))
            row.append(quantize_tile(tile_im, ramp_rgb, forbid_zero=forbid_zero))
        out.append(row)
    return out


def crop_iron_tiles(im: Image.Image, x: int, y: int, tw: int, th: int,
                    hflip: bool = False, vflip: bool = False,
                    preserve_bright_keyhole: bool = False) -> list[list[list[list[int]]]]:
    sub = im.crop((x, y, x + tw * 8, y + th * 8))
    if hflip:
        sub = sub.transpose(Image.FLIP_LEFT_RIGHT)
    if vflip:
        sub = sub.transpose(Image.FLIP_TOP_BOTTOM)
    out = []
    for r in range(th):
        row = []
        for c in range(tw):
            tile_im = sub.crop((c * 8, r * 8, (c + 1) * 8, (r + 1) * 8))
            row.append(quantize_iron_door_tile(tile_im, preserve_bright_keyhole=preserve_bright_keyhole))
        out.append(row)
    return out


def export_editable_png(tiles: list[list[list[int]]], ramp_rgb: list[tuple[int, int, int]], out_png: Path):
    """Export 128x40 indexed 16-color PNG (128x32 tiles + 8px bottom Yaze palette strip)."""
    out_png.parent.mkdir(parents=True, exist_ok=True)
    im = Image.new("P", (128, 40), 0)
    flat_pal = [0, 0, 0]  # index 0 = transparent/black
    for rgb in ramp_rgb[:7]:
        flat_pal.extend(rgb)
    while len(flat_pal) < 16 * 3:
        flat_pal.extend([0, 0, 0])
    flat_pal.extend([0] * (768 - len(flat_pal)))
    im.putpalette(flat_pal)
    px = im.load()
    for tr in range(4):
        for tc in range(16):
            g = tiles[tr * 16 + tc]
            for y in range(8):
                for x in range(8):
                    px[tc * 8 + x, tr * 8 + y] = g[y][x]
    for idx in range(16):
        for y in range(32, 40):
            for x in range(idx * 8, (idx + 1) * 8):
                px[x, y] = idx if idx < 8 else 0
    im.save(out_png)


def import_editable_png(in_png: Path) -> list[list[list[int]]]:
    im = Image.open(in_png)
    assert im.mode == "P", f"{in_png} must be indexed PNG (mode P), got {im.mode}"
    assert im.size in ((128, 32), (128, 40)), f"Unexpected sheet size {im.size}"
    px = im.load()
    tiles = []
    for tr in range(4):
        for tc in range(16):
            g = [[0] * 8 for _ in range(8)]
            for y in range(8):
                for x in range(8):
                    v = int(px[tc * 8 + x, tr * 8 + y])
                    assert 0 <= v <= 7, f"{in_png}: pixel ({tc*8+x},{tr*8+y}) index {v} exceeds 3bpp 0..7"
                    g[y][x] = v
            tiles.append(g)
    return tiles


def build_palette_ramps(spec: dict) -> dict[str, list[tuple[int, int, int]]]:
    ramps = {}
    for sp in spec["palette_splices"]:
        f = sp["first"]
        rgbs = [bgr555_to_rgb(parse_word(w)) for w in sp["words"]]
        if f == 0: ramps["Row2_LO"] = rgbs
        elif f == 8: ramps["Row2_HI"] = rgbs
        elif f == 23: ramps["Row3_HI"] = rgbs
        elif f == 38: ramps["Row4_HI"] = rgbs
        elif f == 53: ramps["Row5_HI"] = rgbs
        elif f == 75: ramps["Row7_LO"] = rgbs
        elif f == 88: ramps["Roof"] = rgbs
    return ramps


def make_word(char_id: int, pal: int, hflip: int = 0, vflip: int = 0, prio: int = 0) -> str:
    w = (char_id & 0x3FF) | ((pal & 7) << 10) | ((prio & 1) << 13) | ((hflip & 1) << 14) | ((vflip & 1) << 15)
    return f"${w:04X}"


def flip_word(w_str: str, fh: bool = False, fv: bool = False) -> str:
    w = parse_word(w_str)
    if fh: w ^= 0x4000
    if fv: w ^= 0x8000
    return f"${w:04X}"


def build_seamless_mc_diagonals(north_tiles: list[list[list[list[int]]]]) -> tuple[
    list[list[int]], list[list[int]], list[list[int]], list[list[int]], list[list[int]]
]:
    """Synthesize a mathematically seamless 5-tile 45-degree Minish Cap faceted rock
    diagonal column [w0, w1, w2, w3, w4] sampled directly from the md04 straight-wall
    profile along perpendicular coordinate d = 8*k + x + y and periodic seam u = (x - y) % 16.

    Because ALTTP RoomDraw_DrawDiagonalAcute steps (+1, -1) per column,
    ScreenX + ScreenY = 8*k + x + y is 100% invariant across all column boundaries,
    guaranteeing zero seams, zero stair-step gaps, and zero $0CAB cyan trim!
      - w0 (d=0..14):  pale frosted ceiling rim -> upper rounded rock lip (tt=$01)
      - w1 (d=8..22):  upper faceted boulder rock band (tt=$01)
      - w2 (d=16..30): lower faceted boulder rock band (tt=$18)
      - w3 (d=24..38): 45-deg cliff face + dark floor-edge shadow rim (tt=$10)
      - w4 (d=32..46): calm room floor ($0EE/$0EF color 3) + soft cast drop shadow (tt=$00)
    """
    # Unpack 16x32 md04 straight north wall profile as our texture reference!
    # Row 0..31 in north_tiles goes from pale ceiling rim (y=0) -> rock face -> dark floor shadow (y=31).
    profile = [[0] * 16 for _ in range(32)]
    for tr in range(4):
        for tc in range(2):
            for py in range(8):
                for px in range(8):
                    profile[tr * 8 + py][tc * 8 + px] = north_tiles[tr][tc][py][px]

    # Sample w0..w3 (k=0..3) continuously along d = 8*k + x + y (mapped onto y_ref in 0..31).
    # Perpendicular thickness of a 4-tile diagonal from d=0..37 is ~37/sqrt(2) = 26.2px;
    # mapping d in [0..36] -> y_ref in [0..31] preserves the exact md04 ceiling rim,
    # rounded boulder facets, and crisp dark cliff base!
    rock_tiles: list[list[list[int]]] = []
    for k in range(4):
        g = [[1] * 8 for _ in range(8)]
        for y in range(8):
            for x in range(8):
                d = k * 8 + x + y
                u = (x - y) & 15
                if d <= 2:
                    # Seamless blend into R1 frosted stone ceiling ($3C15 = color 7)
                    g[y][x] = 7 if d <= 1 else 6
                elif d >= 35:
                    # Dark base outline along bottom-right edge of w3 (meets w4 cast shadow)
                    g[y][x] = 1
                else:
                    y_ref = min(31, int((d - 2) * 31 / 33))
                    v = profile[y_ref][u]
                    # Keep crisp faceted ridge clarity on the cliff rim
                    if d in (33, 34) and v > 2:
                        v = 2
                    g[y][x] = v
        rock_tiles.append(g)

    # w4 (k=4, pal=3 upper / pal=4 lower, tt=$00 walkable):
    # Matches Sheet $0B floor tiles $0EE/$0EF (base color 3 + subtle 2/4 grain)
    # with a clean 2px 45-degree cast shadow right under w3 (x+y <= 2).
    w4 = [[3] * 8 for _ in range(8)]
    for y in range(8):
        for x in range(8):
            s = x + y
            if s == 0:
                w4[y][x] = 1  # crisp 1px crevice right against w3 cliff base
            elif s <= 2:
                w4[y][x] = 2  # subtle 2px cast shadow without sawtooth triangles
            else:
                # Subtle organic stone floor grain matching $0EE/$0EF
                h = (x * 5 + y * 3) & 7
                w4[y][x] = 4 if h == 0 else (2 if h == 5 and s <= 5 else 3)

    return rock_tiles[0], rock_tiles[1], rock_tiles[2], rock_tiles[3], w4


def _parse_8x8(rows: list[str]) -> list[list[int]]:
    assert len(rows) == 8 and all(len(r) == 8 for r in rows)
    return [[0 if ch == "." else int(ch) for ch in row] for row in rows]


def _transpose_8x8(g: list[list[int]]) -> list[list[int]]:
    return [[g[x][y] for x in range(8)] for y in range(8)]


def _flip_8x8(g: list[list[int]], fh: bool = False, fv: bool = False) -> list[list[int]]:
    return [
        [g[7 - y if fv else y][7 - x if fh else x] for x in range(8)]
        for y in range(8)
    ]


def build_crystal_ice_anim_sheet(base_5d: list[list[list[int]]]) -> list[list[list[int]]]:
    """Return a 64-tile D5-Glacia-only copy of animated dungeon Sheet $5D where
    cols 10..13 across all 3 frames ($0A-$0D, $1A-$1D, $2A-$2D -> VRAM $1BA-$1BD,
    used by $0C8 and $0D1 ice floors) are smooth glossy Capcom Temple-of-Droplets
    crystal ice with sleek 45-degree diagonal white specular glare streaks and
    subtle 3-frame diamond glints (zero horizontal water ripples!).
    All other animated tiles (torches/stars/waterfalls) stay 100% untouched.
    """
    out = [[row[:] for row in tile] for tile in base_5d]
    ice_base_16 = [
        "5555556765555555",
        "5555567655555555",
        "5555676555554455",
        "5556765555545555",
        "5567655555455555",
        "5566555555555555",
        "5555555555555565",
        "5555555555555675",
        "5555555555556765",
        "5555555555567655",
        "5545555555665555",
        "5455555555555555",
        "5555555555555555",
        "5555555566555555",
        "5555555676555555",
        "5555556765555555",
    ]
    # Delicate 1-tile crystal twinkle per frame (sleek frozen glass, zero noisy wave!)
    sparkles = [(12, 2), (2, 13), (8, 7)]
    for fi, (sx, sy) in enumerate(sparkles):
        buf = [[int(ch) for ch in row] for row in ice_base_16]
        for y in range(16):
            for x in range(16):
                if (x + y) == 21 and 8 <= x <= 13:
                    buf[y][x] = 4
                elif (x + y) == 5 and 1 <= x <= 3:
                    buf[y][x] = 4
        buf[sy][sx] = 7
        for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            nx, ny = (sx + dx) & 15, (sy + dy) & 15
            if buf[ny][nx] < 6:
                buf[ny][nx] = 6
        tl = [buf[y][0:8] for y in range(8)]
        tr = [buf[y][8:16] for y in range(8)]
        bl = [buf[y][0:8] for y in range(8, 16)]
        br = [buf[y][8:16] for y in range(8, 16)]
        row_off = fi * 16
        out[row_off + 0x0A] = tl
        out[row_off + 0x0B] = tr
        out[row_off + 0x0C] = bl
        out[row_off + 0x0D] = br
    return out


def apply_trimless_curbs_and_dividers(
    slot3: list[list[list[int]]],
    slot2: list[list[list[int]]],
    slot5: list[list[list[int]]],
    north_tiles: list[list[list[list[int]]]],
    west_tiles: list[list[list[list[int]]]],
) -> None:
    """Replace residual vanilla palace border trim on D5 Glacia Caves private sheets:
      - Slot 3 $0E0-$0E3, $0F0-$0F3 ($022 31x, $069 26x): smooth Minish Cap frosted stone curbs
      - Slot 5 $142-$145, $152-$155, $162-$165 ($03A/$03B/$076/$077/$081/$082 16x): chiseled rock dividers
      - Slot 5 $146-$149, $156-$159, $166-$169 + Slot 2 $0AC/$0AD ($090/$091/$0B6/$0B7 88x Freezor walls):
        harmonized frosted cave rock pockets so they blend cleanly into md04 cave walls!
    """
    # 1) Slot 3 $0E0-$0E3 & $0F0-$0F3 (local 0x20..0x23, 0x30..0x33):
    #    Clean faceted frosted stone ledge/curb (zero sharp palace border line trim!)
    curb_h = _parse_8x8([  # $0E1/$0E2 horizontal frosted curb
        "22222222",
        "45554554",
        "34443443",
        "33433343",
        "23332332",
        "22222222",
        "12221221",
        "11111111",
    ])
    curb_v = _transpose_8x8(curb_h)  # $0E3 vertical frosted curb
    curb_c_nw = _parse_8x8([  # $0E0 NW rounded stone curb corner
        "22222222",
        "24554554",
        "25443443",
        "25433343",
        "24332332",
        "24322222",
        "23221221",
        "22211111",
    ])
    curb_c_sw = _flip_8x8(curb_c_nw, fv=True)  # $0F0 SW rounded stone curb corner
    curb_cap = _parse_8x8([  # $0F1/$0F3 inner stone step bevel
        "33333333",
        "34443443",
        "34543453",
        "34443443",
        "23332332",
        "22322232",
        "12221221",
        "11111111",
    ])
    slot3[0x20] = curb_c_nw   # $0E0
    slot3[0x21] = curb_h      # $0E1
    slot3[0x22] = curb_h      # $0E2
    slot3[0x23] = curb_v      # $0E3
    slot3[0x30] = curb_c_sw   # $0F0
    slot3[0x31] = curb_cap    # $0F1
    slot3[0x33] = curb_cap    # $0F3

    # 2) Slot 5 $142-$145, $152-$155, $162-$165 ($03A/$03B/$076/$077/$081/$082 raised railings -> chiseled rock!)
    #    Sampled straight from md04 straight north/west wall facets (zero bright lilac palace trim!)
    def clamp_rock(g: list[list[int]], max_v: int = 5) -> list[list[int]]:
        return [[min(max_v, max(1, v)) for v in row] for row in g]

    # $03A/$03B horizontal divider (3 rows: $142/$143 top cap, $162/$163 mid face, $152/$153 base)
    slot5[0x02] = clamp_rock(north_tiles[0][0], 5)  # $142
    slot5[0x03] = clamp_rock(north_tiles[0][1], 5)  # $143
    slot5[0x22] = clamp_rock(north_tiles[1][0], 5)  # $162
    slot5[0x23] = clamp_rock(north_tiles[1][1], 5)  # $163
    slot5[0x12] = clamp_rock(north_tiles[2][0], 4)  # $152
    slot5[0x13] = clamp_rock(north_tiles[2][1], 4)  # $153
    # $076/$077/$081/$082 vertical divider (3 cols: $144/$154 outer, $164/$165 mid, $145/$155 inner)
    slot5[0x04] = clamp_rock(west_tiles[0][0], 5)   # $144
    slot5[0x14] = clamp_rock(west_tiles[1][0], 5)   # $154
    slot5[0x24] = clamp_rock(west_tiles[0][1], 5)   # $164
    slot5[0x25] = clamp_rock(west_tiles[1][1], 5)   # $165
    slot5[0x05] = clamp_rock(west_tiles[0][2], 4)   # $145
    slot5[0x15] = clamp_rock(west_tiles[1][2], 4)   # $155

    # 3) Slot 5 $146-$149, $156-$159, $166-$169 + Slot 2 $0AC/$0AD ($090/$091/$0B6/$0B7 Freezor walls):
    #    Harmonize into subtle frosted cave rock facets matching md04 straight walls (no clashing palace arches!)
    #    $0B6/$0B7 (N/S): $146/$147 top, $166/$167 mid, $156/$157 lower, $0AC base
    slot5[0x06] = clamp_rock(north_tiles[0][0], 5)  # $146
    slot5[0x07] = clamp_rock(north_tiles[0][1], 5)  # $147
    slot5[0x26] = clamp_rock(north_tiles[1][0], 5)  # $166
    slot5[0x27] = clamp_rock(north_tiles[1][1], 5)  # $167
    slot5[0x16] = clamp_rock(north_tiles[2][0], 4)  # $156
    slot5[0x17] = clamp_rock(north_tiles[2][1], 4)  # $157
    slot2[0x2C] = clamp_rock(north_tiles[3][0], 4)  # $0AC
    #    $090/$091 (W/E): $148/$149 outer, $168/$169 mid, $158/$159 inner, $0AD floor edge
    slot5[0x08] = clamp_rock(west_tiles[0][0], 5)   # $148
    slot5[0x09] = clamp_rock(west_tiles[1][0], 5)   # $149
    slot5[0x28] = clamp_rock(west_tiles[0][1], 5)   # $168
    slot5[0x29] = clamp_rock(west_tiles[1][1], 5)   # $169
    slot5[0x18] = clamp_rock(west_tiles[0][2], 4)   # $158
    slot5[0x19] = clamp_rock(west_tiles[1][2], 4)   # $159
    slot2[0x2D] = clamp_rock(west_tiles[0][3], 4)   # $0AD


def verify_slot5_no_black_holes(slot5: list[list[list[int]]]) -> None:
    for ch_idx in [0x00, 0x10, 0x20, 0x30, 0x01, 0x11, 0x21, 0x31]:
        zeros = sum(1 for row in slot5[ch_idx] for v in row if v == 0)
        assert zeros == 0, f"BG1 black-hole violation: Slot 5 tile ${ch_idx:02X} has {zeros} index-0 pixels!"


def extract_glacia_droplets(spec: dict, rom_path: Path):
    rom = rom_path.read_bytes()
    ramps = build_palette_ramps(spec)
    donors = {k: Image.open(v).convert("RGB") for k, v in spec["donors"].items()}

    kit_path = REPO / "Dungeons/Data/kits" / f"{spec['target_kit']}.kit.json"
    words_path = REPO / "Dungeons/Data/wall_profiles" / f"{spec['target_profile']}.words.json"
    kit = json.loads(kit_path.read_text())
    words_doc = json.loads(words_path.read_text())

    # 1. Load existing slot3 and slot6 base sheets (preserving all non-wall floor/prop/animated chars!)
    slot3_txt_path = REPO / "Dungeons/Data/kits" / kit["sheets"][0]["source"]
    slot6_txt_path = REPO / "Dungeons/Data/kits" / kit["sheets"][1]["source"]
    slot3 = txt_to_tiles(slot3_txt_path.read_text())
    slot6 = txt_to_tiles(slot6_txt_path.read_text())

    # Register 5 guaranteed-free static Slot-6 chars ($18C, $19B, $19C, $1AE, $1AF) for:
    #   - $07A -> $18C: diagonal w4 walkable floor-edge shadow (tt=$00, zero $0CAB cyan stripe!)
    #   - $07B -> $19B, $07C -> $19C: lower-ledge N/S jumpable outer rim (tt=$28)
    #   - $07D -> $1AE, $07E -> $1AF: lower-ledge W/E jumpable outer rim (tt=$2A)
    extra_cmap = {
        "07A": "18C",
        "07B": "19B",
        "07C": "19C",
        "07D": "1AE",
        "07E": "1AF",
        "09D": "0C1",
        "09E": "0C9",
    }
    for bk, pv in extra_cmap.items():
        kit["char_map"][bk] = pv

    cmap = {int(k, 16): int(v, 16) for k, v in kit["char_map"].items()}

    def set_kit_tile(base_char: int, grid: list[list[int]]):
        phys = base_char if base_char == 0x0F5 else cmap[base_char]
        if 0x0C0 <= phys <= 0x0FF:
            slot3[phys - 0x0C0] = grid
        elif 0x180 <= phys <= 0x1AF:
            slot6[phys - 0x180] = grid
        else:
            raise ValueError(f"Physical char ${phys:03X} outside Slot3/Slot6 static range")

    wall_ramp = ramps["Row5_HI"]

    # --- A. STRAIGHT NORTH WALL ($001: FULL 2 cols x 4 rows from md04 (256, 0) - ZERO vanilla $0CAC strip!) ---
    wd = spec["wall_donors"]["north_2x4"]
    north_tiles = crop_tiles(donors[wd["donor"]], wd["x"], wd["y"], 2, 4, wall_ramp, forbid_zero=True)
    n_base = [[0x01E, 0x0F5], [0x01F, 0x02A], [0x022, 0x02B], [0x023, 0x044]]
    for r in range(4):
        for c in range(2):
            set_kit_tile(n_base[r][c], north_tiles[r][c])

    # --- B. STRAIGHT SOUTH WALL ($002: FULL 2 cols x 4 rows from md04 (256, 32) - ZERO vanilla $8CAC strip!) ---
    sd = spec["wall_donors"]["south_2x4"]
    south_tiles = crop_tiles(donors[sd["donor"]], sd["x"], sd["y"], 2, 4, wall_ramp, forbid_zero=True)
    s_base = [[0x04A, 0x04B], [0x032, 0x03B], [0x033, 0x040], [0x03A, 0x049]]
    for r in range(4):
        for c in range(2):
            set_kit_tile(s_base[r][c], south_tiles[r][c])

    # --- C. STRAIGHT WEST WALL ($061: FULL 4 cols x 2 rows from md04 (224, 0) - ZERO $0CAD strip!) ---
    wwd = spec["wall_donors"]["west_4x2"]
    west_tiles = crop_tiles(donors[wwd["donor"]], wwd["x"], wwd["y"], 4, 2, wall_ramp, forbid_zero=True)
    w_base = [[0x041, 0x042, 0x043, 0x052], [0x081, 0x047, 0x048, 0x080]]
    for r in range(2):
        for c in range(4):
            set_kit_tile(w_base[r][c], west_tiles[r][c])

    # --- C2. LOWER-LEDGE JUMPABLE OUTER RIM CLONES ($003/$004 tt=$28, $063/$064 tt=$2A) ---
    # Preserves jump-down ledge collision in D5 rooms $0BE/$0CD/$0CE/$0CF/$0DD!
    set_kit_tile(0x07B, north_tiles[0][0])  # $19B (tt=$28)
    set_kit_tile(0x07C, north_tiles[0][1])  # $19C (tt=$28)
    set_kit_tile(0x07D, west_tiles[0][0])   # $1AE (tt=$2A)
    set_kit_tile(0x07E, west_tiles[1][0])   # $1AF (tt=$2A)

    # --- D. LITERAL 32x32 NW OUTER CORNER ($100: FULL 16/16 chars from md04 (192, 64)) ---
    cd = spec["wall_donors"]["corner_nw"]
    cnw_tiles = crop_tiles(donors[cd["donor"]], cd["x"], cd["y"], 4, 4, wall_ramp, forbid_zero=True)
    c_base_grid = [
        [0x053, 0x054, 0x056, 0x057],
        [0x058, 0x05C, 0x060, 0x061],
        [0x062, 0x063, 0x069, 0x070],
        [0x071, 0x094, 0x095, 0x09A],
    ]
    for r in range(4):
        for c in range(4):
            set_kit_tile(c_base_grid[r][c], cnw_tiles[r][c])

    # --- E. SEAMLESS MITERED INNER CORNER JOIN TILES ($104-$107 / $10C-$10F) ---
    # Synthesize 32x32 Inner NW miter directly from West wall (y < x) and North wall (y >= x)
    # so 001/002 and 061/062 meet cleanly at a 45-deg faceted rock seam with zero outer-corner turret artifacts.
    qn = [[north_tiles[ry // 8][cx // 8][ry % 8][cx % 8] for cx in range(16)] for ry in range(32)]
    qw = [[west_tiles[ry // 8][cx // 8][ry % 8][cx % 8] for cx in range(32)] for ry in range(16)]
    q104 = [[qw[y % 16][x] if y < x else qn[y][x % 16] for x in range(32)] for y in range(32)]
    for i in range(20, 30):
        q104[i][i] = 1
        if i + 1 < 30:
            q104[i][i + 1] = min(q104[i][i + 1], 2)
    for y in range(30, 32):
        for x in range(30, 32):
            q104[y][x] = 1 if (x == 31 or y == 31) else 2
    def sub8(ox: int, oy: int) -> list[list[int]]:
        return [q104[oy + y][ox : ox + 8] for y in range(8)]
    set_kit_tile(0x09C, sub8(0, 0))    # $1A4 (outer sky notch miter)
    set_kit_tile(0x09F, sub8(8, 8))    # $1A5 (mid rock miter)
    set_kit_tile(0x09D, sub8(16, 16))  # $0C1 (cliff shadow miter)
    set_kit_tile(0x09E, sub8(24, 24))  # $0C9 (inner floor-rim miter)

    # --- F. SEAMLESS 45-DEG MINISH CAP FACETED ROCK DIAGONALS ($009-$014: ZERO $0CAB CYAN STRIPE!) ---
    d_w0, d_w1, d_w2, d_w3, d_w4 = build_seamless_mc_diagonals(north_tiles)
    set_kit_tile(0x119, d_w0)  # $1A9 (tt=$01 solid ceiling->rock bevel, HIGH pal!)
    set_kit_tile(0x087, d_w1)  # $1A6 (tt=$01 upper faceted rock)
    set_kit_tile(0x08C, d_w2)  # $1A7 (tt=$18 lower faceted rock)
    set_kit_tile(0x08F, d_w3)  # $1A8 (tt=$10 45-deg slope cliff base)
    set_kit_tile(0x07A, d_w4)  # $18C (tt=$00 walkable slate-blue floor + soft cast shadow!)

    # --- G. REBUILD CLEAN WALL PROFILE WORDS (ALL 36 CLASSES: WALLS, CORNERS, & DIAGONALS!) ---
    def straight_n(pal: int, lower_ledge: bool = False) -> list[str]:
        r0c0, r0c1 = (0x07B, 0x07C) if lower_ledge else (0x01E, 0x0F5)
        return [
            make_word(r0c0, pal), make_word(0x01F, pal), make_word(0x022, pal), make_word(0x023, pal),
            make_word(r0c1, pal), make_word(0x02A, pal), make_word(0x02B, pal), make_word(0x044, pal),
        ]

    def straight_s(pal: int, lower_ledge: bool = False) -> list[str]:
        if lower_ledge:
            return [
                make_word(0x04A, pal), make_word(0x032, pal), make_word(0x033, pal), make_word(0x07B, pal, vflip=1),
                make_word(0x04B, pal), make_word(0x03B, pal), make_word(0x040, pal), make_word(0x07C, pal, vflip=1),
            ]
        return [
            make_word(0x04A, pal), make_word(0x032, pal), make_word(0x033, pal), make_word(0x03A, pal),
            make_word(0x04B, pal), make_word(0x03B, pal), make_word(0x040, pal), make_word(0x049, pal),
        ]

    def straight_w(pal: int, lower_ledge: bool = False) -> list[str]:
        c0r0, c0r1 = (0x07D, 0x07E) if lower_ledge else (0x041, 0x081)
        return [
            make_word(c0r0, pal), make_word(0x042, pal), make_word(0x043, pal), make_word(0x052, pal),
            make_word(c0r1, pal), make_word(0x047, pal), make_word(0x048, pal), make_word(0x080, pal),
        ]

    def straight_e(pal: int, lower_ledge: bool = False) -> list[str]:
        c3r0, c3r1 = (0x07D, 0x07E) if lower_ledge else (0x041, 0x081)
        return [
            make_word(0x052, pal, 1), make_word(0x043, pal, 1), make_word(0x042, pal, 1), make_word(c3r0, pal, 1),
            make_word(0x080, pal, 1), make_word(0x048, pal, 1), make_word(0x047, pal, 1), make_word(c3r1, pal, 1),
        ]

    w_001, w_002 = straight_n(5, False), straight_s(5, False)
    w_003, w_004 = straight_n(3, True), straight_s(3, True)
    w_061, w_062 = straight_w(5, False), straight_e(5, False)
    w_063, w_064 = straight_w(3, True), straight_e(3, True)

    def build_corner_4(mat_nw: list[list[str]]) -> tuple[list[str], list[str], list[str], list[str]]:
        def emit(mat):
            return [mat[r][c] for c in range(4) for r in range(4)]
        nw = emit(mat_nw)
        sw = emit([[flip_word(mat_nw[3 - r][c], fv=True) for c in range(4)] for r in range(4)])
        ne = emit([[flip_word(mat_nw[r][3 - c], fh=True) for c in range(4)] for r in range(4)])
        se = emit([[flip_word(mat_nw[3 - r][3 - c], fh=True, fv=True) for c in range(4)] for r in range(4)])
        return nw, sw, ne, se

    # Upper Outer Corners ($100-$103, Row 5 HI)
    mat_100 = [[make_word(c_base_grid[r][c], 5) for c in range(4)] for r in range(4)]
    w_100, w_101, w_102, w_103 = build_corner_4(mat_100)

    # Lower Outer Corners ($108-$10B, Row 3 HI, preserving jumpable outer rims $28/$2A!)
    mat_108 = [[make_word(c_base_grid[r][c], 3) for c in range(4)] for r in range(4)]
    mat_108[0][1] = make_word(0x07B, 3)  # tt=$28
    mat_108[0][2] = make_word(0x07C, 3)  # tt=$28
    mat_108[0][3] = make_word(0x07B, 3)  # tt=$28
    mat_108[1][0] = make_word(0x07D, 3)  # tt=$2A
    mat_108[2][0] = make_word(0x07E, 3)  # tt=$2A
    mat_108[3][0] = make_word(0x07D, 3)  # tt=$2A
    w_108, w_109, w_10A, w_10B = build_corner_4(mat_108)

    # Upper ($104-$107) & Lower ($10C-$10F) Inner Corners — seamless mitered 061 (r<c) / 001 (r>c) joins
    def inner_mat(pal_wall: int):
        return [
            [make_word(0x09C, pal_wall), make_word(0x042, pal_wall), make_word(0x043, pal_wall), make_word(0x052, pal_wall)],
            [make_word(0x01F, pal_wall), make_word(0x09F, pal_wall), make_word(0x048, pal_wall), make_word(0x080, pal_wall)],
            [make_word(0x022, pal_wall), make_word(0x02B, pal_wall), make_word(0x09D, pal_wall), make_word(0x052, pal_wall)],
            [make_word(0x023, pal_wall), make_word(0x044, pal_wall), make_word(0x023, pal_wall), make_word(0x09E, pal_wall)],
        ]
    w_104, w_105, w_106, w_107 = build_corner_4(inner_mat(5))
    w_10C, w_10D, w_10E, w_10F = build_corner_4(inner_mat(3))

    # Diagonals ($009-$014): 4 orientations per tier (NW-solid, SW-solid, NE-solid, SE-solid)
    # Upper tiers ($009-$00C, $00D-$010): rock on Row 5 HI (pal 5), floor shadow w4 ($07A->$18C) on Row 3 HI (pal 3)!
    # Lower tier  ($011-$014): rock on Row 3 HI (pal 3), floor shadow w4 ($07A->$18C) on Row 4 HI (pal 4)!
    def diag_quad(pal_rock: int, pal_floor: int) -> tuple[list[str], list[str], list[str], list[str]]:
        nw = [
            make_word(0x119, pal_rock, 0, 0),
            make_word(0x087, pal_rock, 0, 0),
            make_word(0x08C, pal_rock, 0, 0),
            make_word(0x08F, pal_rock, 0, 0),
            make_word(0x07A, pal_floor, 0, 0),
        ]
        sw = [flip_word(w, fv=True) for w in reversed(nw)]
        ne = [flip_word(w, fh=True) for w in nw]
        se = [flip_word(w, fh=True, fv=True) for w in reversed(nw)]
        return nw, sw, ne, se

    w_009, w_00A, w_00B, w_00C = diag_quad(5, 3)
    w_00D, w_00E, w_00F, w_010 = diag_quad(5, 3)
    w_011, w_012, w_013, w_014 = diag_quad(3, 4)

    classes = words_doc["classes"]
    updates = {
        "001": w_001, "002": w_002, "003": w_003, "004": w_004,
        "061": w_061, "062": w_062, "063": w_063, "064": w_064,
        "100": w_100, "101": w_101, "102": w_102, "103": w_103,
        "104": w_104, "105": w_105, "106": w_106, "107": w_107,
        "108": w_108, "109": w_109, "10A": w_10A, "10B": w_10B,
        "10C": w_10C, "10D": w_10D, "10E": w_10E, "10F": w_10F,
        "009": w_009, "00A": w_00A, "00B": w_00B, "00C": w_00C,
        "00D": w_00D, "00E": w_00E, "00F": w_00F, "010": w_010,
        "011": w_011, "012": w_012, "013": w_013, "014": w_014,
    }
    for k_cls, w_list in updates.items():
        classes[k_cls] = w_list

    # Every Slot-6 char owned by this kit (including $1A9 diagonal top & $18C diagonal floor & lower rims!)
    # uses the HIGH palette half via WKPM!
    kit["sheets"][1]["high_palette_chars"] = sorted(
        f"{v:03X}" for v in cmap.values() if 0x180 <= v <= 0x1AF
    )

    # --- G2. DYNAMIC WallSel TILE TYPES ($7EFE00 + char patched live on room load!) ---
    # Inner floor-lip chars (023/044/04A/04B/052/080) stay 0x00 in base kit and are patched to
    # SOLID 0x01 dynamically on D5 Glacia Caves via WallSel_KitPatch1 (keeps N stairs & S shutters open).
    row4_lip_chars = {0x023, 0x044, 0x04A, 0x04B, 0x052, 0x080}
    new_tt: dict[str, str] = {}
    solid_base_chars = [
        # Straight North (rows 1..3 + row-4 lip)
        0x01E, 0x01F, 0x022, 0x023, 0x02A, 0x02B, 0x044,
        # Straight South
        0x04A, 0x04B, 0x032, 0x03B, 0x033, 0x040, 0x03A, 0x049,
        # Straight West/East
        0x041, 0x042, 0x043, 0x052, 0x081, 0x047, 0x048, 0x080,
        # Outer Corners (all 16 tiles incl. inner vertex 09A!)
        0x053, 0x054, 0x056, 0x057, 0x058, 0x05C, 0x060, 0x061,
        0x062, 0x063, 0x069, 0x070, 0x071, 0x094, 0x095, 0x09A,
        # Inner Corners
        0x09C, 0x09F, 0x09D, 0x09E,
        # Diagonal solid bands (w0, w1)
        0x119, 0x087,
    ]
    for bc in solid_base_chars:
        new_tt[f"{cmap[bc]:03X}"] = "0x00" if bc in row4_lip_chars else "0x01"
    new_tt["0F5"] = "0x01"
    # Preserve stair/curb in_place tile types ($0D4/$0D5)
    for k_tt in ("0D4", "0D5"):
        if k_tt in kit.get("tile_types", {}):
            new_tt[k_tt] = kit["tile_types"][k_tt]
    # 2) Diagonal slope bands: w2 ($08C->$1A7) = $18, w3 ($08F->$1A8) = $10 (45-deg slope!), w4 ($07A->$18C) = $00 (floor)
    new_tt[f"{cmap[0x08C]:03X}"] = "0x18"
    new_tt[f"{cmap[0x08F]:03X}"] = "0x10"
    new_tt[f"{cmap[0x07A]:03X}"] = "0x00"
    # 3) Lower-ledge jumpable outer rims ($003/$004 = $28, $063/$064 = $2A)
    new_tt[f"{cmap[0x07B]:03X}"] = "0x28"
    new_tt[f"{cmap[0x07C]:03X}"] = "0x28"
    new_tt[f"{cmap[0x07D]:03X}"] = "0x2A"
    new_tt[f"{cmap[0x07E]:03X}"] = "0x2A"
    kit["tile_types"] = dict(sorted(new_tt.items()))

    # Declare in-place owned Slot-3 curb/wall glyphs ($0D4/$0D5, $0E0-$0E3, $0F0/$0F1/$0F3, $0F5)
    # so gen_wall_profiles.py verify_kit_glyph_ownership verifies explicit ownership!
    in_place = set(kit.get("in_place", []))
    in_place.update(["0D4", "0D5", "0E0", "0E1", "0E2", "0E3", "0F0", "0F1", "0F3", "0F5"])
    kit["in_place"] = sorted(in_place)

    # Mark metadata flags for audit_wall_kit_combos.py
    kit["mc_kit"] = spec["id"]
    if spec.get("allow_plum_wall_row"):
        kit["allow_plum_wall_row"] = True

    # Update kit palette splices from declarative mc_kit.json!
    kit["palette"]["splices"] = [
        {"first": sp["first"], "words": sp["words"]} for sp in spec["palette_splices"]
    ]
    kit["note"] = (
        f"Literal Minish Cap Temple of Droplets C1 kit ({spec['id']}): "
        "1:1 md04/ex24 full 4-tile trimless faceted rock walls with dynamic WallSel row-4 solid collision ($01), "
        "preserved lower-ledge jump rims ($28/$2A), seamless 45-deg rock diagonals (0 $0CAB cyan), "
        "6-tile pale-marble doors & iron-slat shutters, and R1 frosted stone ceiling ($3C15)."
    )

    # --- H. UNIFIED 6-TILE MINISH CAP PALE MARBLE DOORS, CONTINUOUS IRON SHUTTERS,
    #        TRIMLESS CURBS/DIVIDERS & REAL CRYSTAL ICE ($5D -> $1BA-$1BD) ---
    slot0 = load_rom_sheet_3bpp(rom, parse_word(spec["base_door_sheets"]["slot0"]))
    slot2 = load_rom_sheet_3bpp(rom, parse_word(spec["base_door_sheets"]["slot2"]))
    slot5 = load_rom_sheet_3bpp(rom, parse_word(spec["base_door_sheets"]["slot5"]))
    anim5d = build_crystal_ice_anim_sheet(load_rom_sheet_3bpp(rom, 0x5D))

    # Apply trimless frosted curbs (Slot 3 $0E0-$0F3), chiseled rock dividers (Slot 5 $142-$165),
    # and cave-harmonized Freezor wall pockets (Slot 5 $146-$169 + Slot 2 $0AC/$0AD)
    apply_trimless_curbs_and_dividers(slot3, slot2, slot5, north_tiles, west_tiles)

    # Write updated Slot 3 & Slot 6 .txt + .kit.json + .words.json!
    slot3_txt_path.write_text(tiles_to_txt(slot3))
    slot6_txt_path.write_text(tiles_to_txt(slot6))
    kit["sheets"][0]["decoded_sha256"] = hashlib.sha256(tiles_to_3bpp_bytes(slot3)).hexdigest()
    kit["sheets"][1]["decoded_sha256"] = hashlib.sha256(tiles_to_3bpp_bytes(slot6)).hexdigest()
    kit_path.write_text(json.dumps(kit, indent=1) + "\n")
    words_doc["notes"] = (
        "Literal Minish Cap Temple of Droplets C1 walls/corners/diagonals ($009-$014) "
        "with dynamic WallSel row-4 solid collision ($01), lower-ledge jump rims ($28/$2A), "
        "unified marble doors & continuous iron shutters, trimless curbs/dividers, "
        "sleek 3-frame crystal ice ($5D), and zero vanilla $0CAB-$0CAF cyan trim."
    )
    words_path.write_text(json.dumps(words_doc, indent=1) + "\n")

    # 1) 100% LITERAL CAPCOM MINISH CAP TEMPLE OF DROPLETS DOORS (ex24 + md04)
    #    North/South Open 6x4 from ex24 (208, 16) — exact Capcom pale-marble sweeping arch & buttresses!
    #    Row-3 surround $170 keeps Capcom's exact dark base rock without bright white teeth under jambs!
    door_ramp = ramps["Row2_HI"]
    dn = spec["door_donors"]["north_open_6x4"]
    dn_t = crop_tiles(donors[dn["donor"]], dn["x"], dn["y"], 6, 4, door_ramp, forbid_zero=True)
    slot5[0x10] = dn_t[0][0]  # $150: literal Capcom top outer marble buttress
    slot5[0x20] = dn_t[1][0]  # $160: literal Capcom upper outer marble buttress
    slot5[0x00] = dn_t[2][0]  # $140: literal Capcom lower outer marble buttress
    slot5[0x30] = [[2 if v >= 4 else v for v in row] for row in dn_t[3][0]]  # $170: flush shadow base (0 white fangs!)
    slot2[0x08] = dn_t[0][1]  # $088: literal Capcom open arch outer
    slot2[0x09] = dn_t[0][2]  # $089: literal Capcom open arch center
    slot0[0x08] = dn_t[1][1]  # $008: literal Capcom open upper jamb
    slot0[0x18] = dn_t[2][1]  # $018: literal Capcom open lower jamb

    # 2) North/South Locked ($1C) from md04 (336, 128, 6x4) — literal Capcom marble arch + lock plate + silver keyhole!
    dl = spec["door_donors"]["north_locked_6x4"]
    dl_arch = crop_tiles(donors[dl["donor"]], dl["x"], dl["y"], 6, 4, door_ramp, forbid_zero=True)
    dl_lock = crop_iron_tiles(donors[dl["donor"]], dl["x"], dl["y"], 6, 4, preserve_bright_keyhole=True)
    slot2[0x02] = dl_arch[0][1]  # $082: shared closed arch outer
    slot2[0x03] = dl_arch[0][2]  # $083: shared closed arch center
    slot0[0x00] = dl_lock[1][1]  # $000: literal Capcom lock plate outer upper
    slot0[0x10] = dl_lock[2][1]  # $010: literal Capcom lock plate outer lower
    slot0[0x02] = dl_lock[1][2]  # $002: literal Capcom keyhole upper
    slot0[0x12] = dl_lock[2][2]  # $012: literal Capcom keyhole lower

    # 3) North/South Big Key ($1E): upright North crest at md04 (432,235) -> $021/$022,
    #    upright South crest at md04 (432,162) -> Slot 2 $09E/$09F (0x1E/0x1F)
    dbk = spec["door_donors"]["north_bigkey_6x4"]
    bkn_t = crop_iron_tiles(donors[dbk["donor"]], dbk["x"] + 16, dbk["y"] + 16, 2, 2, preserve_bright_keyhole=True)
    slot0[0x21] = bkn_t[0][0]  # $021
    slot0[0x22] = bkn_t[1][0]  # $022
    dbks = spec["door_donors"]["south_bigkey_6x4"]
    bks_t = crop_iron_tiles(donors[dbks["donor"]], dbks["x"] + 16, dbks["y"] + 2, 2, 2, preserve_bright_keyhole=True)
    slot2[0x1E] = bks_t[0][0]  # $09E
    slot2[0x1F] = bks_t[1][0]  # $09F

    # 4) North/South Shutter ($18/$36/$38/$44) — literal Capcom ex24 marble jambs + md04 (400, 0) horizontal gate!
    #    Join left frame edge (x=0..1 of col 0) with seamless center slats (x=2..7 of col 1) so H-flip has 0 seam!
    dns = spec["door_donors"]["north_shutter_4x2"]
    ns_t = crop_iron_tiles(donors[dns["donor"]], dns["x"], dns["y"], 4, 2, preserve_bright_keyhole=False)
    slot0[0x24] = dn_t[1][1]  # $024: literal Capcom marble left jamb
    slot0[0x34] = dn_t[2][1]  # $034: literal Capcom marble lower-left jamb
    slot0[0x25] = [ns_t[0][0][y][:2] + ns_t[0][1][y][2:] for y in range(8)]  # $025: literal Capcom upper shutter
    slot0[0x35] = [ns_t[1][0][y][:2] + ns_t[1][1][y][2:] for y in range(8)]  # $035: literal Capcom lower shutter

    # 5) North/South Lower Normal ($40) & One-Sided Shutter ($44)
    slot0[0x2C] = dn_t[0][1]     # $02C
    slot0[0x2D] = dn_t[0][2]     # $02D
    slot0[0x0D] = dn_t[2][1]     # $00D
    slot2[0x30] = dl_arch[0][1]  # $0B0
    slot2[0x31] = dl_arch[0][2]  # $0B1
    slot0[0x0C] = dn_t[2][1]     # $00C

    # 6) West/East Open 4x6 from ex24 (272, 80) H-flipped to West — literal Capcom pale-marble arch & buttresses!
    de = spec["door_donors"]["east_open_4x6"]
    dw_t = crop_tiles(donors[de["donor"]], de["x"], de["y"], 4, 6, door_ramp, hflip=True, forbid_zero=True)
    slot5[0x11] = dw_t[0][0]  # $151: literal Capcom outer marble buttress col 0
    slot5[0x21] = dw_t[0][1]  # $161: literal Capcom outer marble buttress col 1
    slot5[0x01] = dw_t[0][2]  # $141: literal Capcom outer marble buttress col 2
    slot5[0x31] = [[2 if v >= 4 else v for v in row] for row in dw_t[0][3]]  # $171: flush shadow base (0 white fangs!)
    slot2[0x0A] = dw_t[1][0]  # $08A: literal Capcom open arch outer
    slot2[0x0B] = dw_t[2][0]  # $08B: literal Capcom open arch center
    slot0[0x09] = dw_t[1][1]  # $009: literal Capcom open inner jamb col 1
    slot0[0x0A] = dw_t[1][2]  # $00A: literal Capcom open inner jamb col 2

    # 7) West/East Locked ($1C) from md04 (448, 80, 3x6) — EXACT pixel-aligned literal Capcom West key door!
    #    col 0 = x=448 (marble arch), col 1 = x=456 (lock plate), col 2 = x=464 (gleaming silver keyhole)!
    dwl_arch = crop_tiles(donors["md04"], 448, 80, 3, 6, door_ramp, forbid_zero=True)
    dwl_lock = crop_iron_tiles(donors["md04"], 448, 80, 3, 6, preserve_bright_keyhole=True)
    slot2[0x04] = dw_t[1][0]      # $084: shared W/E closed arch outer (matches ex24 shutter & md04 key!)
    slot2[0x05] = dw_t[2][0]      # $085: shared W/E closed arch center
    slot0[0x03] = dwl_arch[1][1]  # $003: literal Capcom top marble jamb col 1
    slot0[0x04] = dwl_arch[1][2]  # $004: literal Capcom top marble jamb col 2
    slot0[0x05] = dwl_lock[2][1]  # $005: literal Capcom trapezoidal lock plate outer
    slot0[0x06] = dwl_lock[2][2]  # $006: literal Capcom gleaming silver keyhole!
    slot0[0x13] = dwl_lock[2][1]  # $013
    slot0[0x14] = dwl_lock[2][2]  # $014

    # 8) West/East Shutter ($18/$36/$38/$44) from ex24 (24, 104, 3x6) — EXACT literal Capcom West shutter door!
    ew_arch = crop_tiles(donors["ex24"], 24, 104, 3, 6, door_ramp, forbid_zero=True)
    ew_shut = crop_iron_tiles(donors["ex24"], 24, 104, 3, 6, preserve_bright_keyhole=False)
    slot0[0x26] = ew_arch[1][1]  # $026: literal Capcom West shutter upper marble jamb col 1
    slot0[0x27] = ew_arch[1][2]  # $027: literal Capcom West shutter upper marble jamb col 2
    slot0[0x36] = ew_shut[2][1]  # $036: literal Capcom West shutter vertical panel outer (V-mirrors seamlessly!)
    slot0[0x37] = ew_shut[2][2]  # $037: literal Capcom West shutter vertical panel inner (V-mirrors seamlessly!)

    # 9) West/East BigKey ($1E) & Lower Normal ($40) / One-Sided ($44)
    slot2[0x12] = dw_t[1][0]      # $092
    slot2[0x28] = dw_t[2][0]      # $0A8
    slot2[0x13] = dw_t[4][0]      # $093
    slot2[0x3B] = dwl_arch[1][1]  # $0BB
    slot2[0x3C] = dwl_lock[2][1]  # $0BC
    slot2[0x3D] = dwl_lock[3][1]  # $0BD
    slot2[0x2A] = dwl_arch[1][2]  # $0AA
    slot2[0x3E] = dwl_lock[2][2]  # $0BE
    slot2[0x3F] = dwl_lock[3][2]  # $0BF

    slot0[0x3C] = dw_t[1][0]      # $03C
    slot0[0x3D] = dw_t[2][0]      # $03D
    slot0[0x1D] = dw_t[1][2]      # $01D
    slot2[0x32] = dw_t[1][0]      # $0B2
    slot2[0x33] = dw_t[2][0]      # $0B3
    slot0[0x1C] = dw_t[1][2]      # $01C

    verify_slot5_no_black_holes(slot5)

    # Write door + animated crystal ice stream .txt + .lz2 under Dungeons/Data/mc_kits/<theme>/
    stream_pairs = [("slot0", slot0), ("slot2", slot2), ("slot5", slot5), ("anim5d", anim5d)]
    _save_mc_outputs(spec, ramps, slot3, slot6, stream_pairs)


def _save_mc_outputs(
    spec: dict,
    ramps: dict[str, list[tuple[int, int, int]]],
    slot3: list[list[list[int]]],
    slot6: list[list[list[int]]],
    stream_pairs: list[tuple[str, list[list[list[int]]]]],
) -> None:
    """Write .mc_kits streams (.txt/.lz2), Yaze-editable PNGs, and companion .pal files."""
    stream_dir = REPO / spec["stream_dir"]
    stream_dir.mkdir(parents=True, exist_ok=True)
    stream_map = dict(stream_pairs)
    for nm, tiles in stream_pairs:
        txt_p = stream_dir / f"{spec['id']}.{nm}.txt"
        lz2_p = stream_dir / f"{spec['id']}.{nm}.lz2"
        txt_p.write_text(tiles_to_txt(tiles))
        lz2_bytes = lz2_mod.compress(tiles_to_3bpp_bytes(tiles))
        lz2_p.write_bytes(lz2_bytes)
        print(f"[OK] {lz2_p.name}: {len(lz2_bytes)} B LZ2")

    edit_dir = REPO / spec["editable_dir"]
    edit_dir.mkdir(parents=True, exist_ok=True)
    export_editable_png(slot3, ramps["Row5_HI"], edit_dir / "slot3_walls_editable.png")
    export_editable_png(slot6, ramps["Row5_HI"], edit_dir / "slot6_walls_editable.png")
    export_editable_png(stream_map["slot0"], ramps["Row2_HI"], edit_dir / "slot0_doors_editable.png")
    export_editable_png(stream_map["slot2"], ramps["Row2_HI"], edit_dir / "slot2_doors_editable.png")
    export_editable_png(stream_map["slot5"], ramps["Row2_LO"], edit_dir / "slot5_surrounds_editable.png")
    pal_targets = [("walls_row5.pal", "Row5_HI"), ("doors_row2.pal", "Row2_HI")]
    if "anim5d" in stream_map and "Row7_LO" in ramps:
        export_editable_png(stream_map["anim5d"], ramps["Row7_LO"], edit_dir / "anim5d_ice_editable.png")
        pal_targets.append(("ice_row7.pal", "Row7_LO"))
    for pname, rkey in pal_targets:
        pal_words = [0] + [parse_word(w) for sp in spec["palette_splices"] if
                           (sp["first"] == 53 and rkey == "Row5_HI")
                           or (sp["first"] == 8 and rkey == "Row2_HI")
                           or (sp["first"] == 75 and rkey == "Row7_LO")
                           for w in sp["words"]]
        pal_words += [0] * (16 - len(pal_words))
        (edit_dir / pname).write_bytes(struct.pack("<16H", *pal_words[:16]))
    print(f"[OK] Exported {2 + len(stream_pairs)} Yaze-editable indexed PNGs + {len(pal_targets)} .pal files to {edit_dir}")


def _map_rgb_tile(patch: Image.Image, rgb_map: dict[tuple[int, int, int], int], fallback_ramp: list[tuple[int, int, int]]) -> list[list[int]]:
    """Map literal donor 8x8 RGB tile via exact RGB->index lookup with fallback ramp."""
    px = patch.convert("RGB")
    g = [[1] * 8 for _ in range(8)]
    for y in range(8):
        for x in range(8):
            c = px.getpixel((x, y))
            if c in rgb_map:
                g[y][x] = rgb_map[c]
            else:
                r, gr, b = c
                best_i = 1
                best_d = 10**12
                for idx, (rr, gg, bb) in enumerate(fallback_ramp, start=1):
                    d = (r - rr) ** 2 * 2 + (gr - gg) ** 2 * 4 + (b - bb) ** 2 * 3
                    if d < best_d:
                        best_d = d
                        best_i = idx
                g[y][x] = best_i
    return g


def _plank_for_row2(tile: list[list[int]]) -> list[list[int]]:
    """Re-tone Slot-3 Estate wall plank indices (Row5 HI) cleanly into Row2 HI door/plank shades."""
    lut = {0: 1, 1: 1, 2: 2, 3: 4, 4: 4, 5: 5, 6: 6, 7: 7}
    return [[lut.get(v, 4) for v in row] for row in tile]


def _overlay_bomb_crack(plank: list[list[int]], vanilla_crack: list[list[int]]) -> list[list[int]]:
    """Preserve vanilla bomb-crack fissure contrast cleanly over an Estate timber plank tile."""
    out = [row[:] for row in plank]
    for y in range(8):
        for x in range(8):
            v = vanilla_crack[y][x]
            if v <= 1:
                out[y][x] = 1
            elif v >= 5:
                out[y][x] = 7
    return out


def extract_glacia_estate(spec: dict, rom_path: Path) -> None:
    """Build Yaze-editable MC-A Gothic Stone door + pilaster sheets for Glacia Estate ($82)."""
    import build_glacia_estate_mca_kit as mca

    rom = rom_path.read_bytes()
    ramps = build_palette_ramps(spec)
    donors = {k: Image.open(v).convert("RGB") for k, v in spec["donors"].items()}

    kit_path = REPO / "Dungeons/Data/kits" / f"{spec['target_kit']}.kit.json"
    kit = json.loads(kit_path.read_text())
    slot3_txt_path = REPO / "Dungeons/Data/kits" / kit["sheets"][0]["source"]
    slot6_txt_path = REPO / "Dungeons/Data/kits" / kit["sheets"][1]["source"]
    slot3 = txt_to_tiles(slot3_txt_path.read_text())
    slot6 = txt_to_tiles(slot6_txt_path.read_text())

    # Update Row 2 LOW/HIGH splices in glacia_estate_timber.kit.json while preserving Row 5 & Row 7 diagonal fixes!
    by_first = {sp["first"]: sp for sp in kit["palette"]["splices"]}
    for sp in spec["palette_splices"]:
        if sp["first"] in (0, 8):
            by_first[sp["first"]] = {"first": sp["first"], "words": sp["words"]}
    kit["palette"]["splices"] = [by_first[k] for k in sorted(by_first)]
    kit_path.write_text(json.dumps(kit, indent=1) + "\n")

    slot0 = load_rom_sheet_3bpp(rom, parse_word(spec["base_door_sheets"]["slot0"]))
    slot2 = load_rom_sheet_3bpp(rom, parse_word(spec["base_door_sheets"]["slot2"]))
    slot5 = load_rom_sheet_3bpp(rom, parse_word(spec["base_door_sheets"]["slot5"]))
    vanilla_s2 = [row[:] if isinstance(row[0], int) else [r[:] for r in row] for row in slot2]

    # 1) Literal Minish Cap Dark Hyrule Castle gothic stone doorway arches & jambs (zero black holes)
    dhc = donors["dark_castle"]
    cal_strip = Image.new("RGB", (32 * 9, 32))
    for i, box in enumerate((
        (224, 208, 240, 240), (224, 160, 240, 192), (240, 192, 272, 208), (192, 192, 224, 208),
        (192, 96, 224, 128), (192, 128, 224, 160), (224, 96, 256, 128), (224, 128, 256, 160),
        (192, 160, 224, 192),
    )):
        cal_strip.paste(dhc.crop(box), (i * 32, 0))
    _, (lo, hi) = mca._quantize_stretch_7(cal_strip)

    def _q_stone_tile(x0: int, y0: int, *, clamp_max: int = 6) -> list[list[int]]:
        g = mca._quantize_stretch_7(dhc.crop((x0, y0, x0 + 8, y0 + 8)), lo=lo, hi=hi)[0]
        return [[min(clamp_max, max(1, v)) for v in row] for row in g]

    m_088 = _q_stone_tile(296, 14)
    m_088[0] = [6 if v >= 5 else v for v in m_088[0]]
    m_089 = _q_stone_tile(304, 14)
    m_008 = _q_stone_tile(296, 22)
    m_018 = _q_stone_tile(296, 30)

    # Normal N/S (0x00), Fancy Exit (0x0A), Top/Bottom Shutter arches
    slot2[0x08] = m_088  # $088
    slot2[0x09] = m_089  # $089
    slot0[0x08] = m_008  # $008
    slot0[0x18] = m_018  # $018
    slot2[0x02] = m_088  # $082 shared closed/key/shutter arch outer
    slot2[0x03] = m_089  # $083 shared closed/key/shutter arch center

    # N/S Key (0x1C) & Big Key (0x1E) using exact MC stone jambs + dark steel/silver lock panels
    dl_lock = crop_iron_tiles(donors["md04"], 336, 128, 6, 4, preserve_bright_keyhole=True)
    dbk_t = crop_iron_tiles(donors["md04"], 416, 160, 6, 4, preserve_bright_keyhole=True)
    slot0[0x00] = m_008         # $000 MC stone jamb upper
    slot0[0x10] = m_018         # $010 MC stone jamb lower
    slot0[0x02] = dl_lock[1][2] # $002 keyhole upper
    slot0[0x12] = dl_lock[2][2] # $012 keyhole lower
    slot0[0x01] = dbk_t[1][2]   # $001 Big Key crest upper (Rm $00BB)
    slot0[0x11] = dbk_t[2][2]   # $011 Big Key crest lower (Rm $00BB)

    # N/S Shutter (0x18 / 0x12 / 0x36 / 0x38) — MC stone jambs + seamless horizontal iron slats
    ns_t = crop_iron_tiles(donors["md04"], 400, 0, 4, 2, preserve_bright_keyhole=False)
    slot0[0x24] = m_008  # $024
    slot0[0x34] = m_018  # $034
    slot0[0x25] = [ns_t[0][0][y][:2] + ns_t[0][1][y][2:] for y in range(8)]  # $025
    slot0[0x35] = [ns_t[1][0][y][:2] + ns_t[1][1][y][2:] for y in range(8)]  # $035

    # N/S Lower Normal (0x40) & One-Sided Shutter (0x44)
    slot0[0x2C] = m_088  # $02C
    slot0[0x2D] = m_089  # $02D
    slot0[0x0D] = m_018  # $00D
    slot2[0x30] = m_088  # $0B0
    slot2[0x31] = m_089  # $0B1
    slot0[0x0C] = m_018  # $00C

    # 2) Rotated 90-deg CCW (exact transpose) W/E MC stone frames, keys & shutters
    m_08a = _transpose_8x8(m_088)
    m_08b = _transpose_8x8(m_089)
    m_009 = _transpose_8x8(m_008)
    m_00a = _transpose_8x8(m_018)
    slot2[0x0A] = m_08a  # $08A
    slot2[0x0B] = m_08b  # $08B
    slot0[0x09] = m_009  # $009
    slot0[0x0A] = m_00a  # $00A
    slot2[0x04] = m_08a  # $084
    slot2[0x05] = m_08b  # $085

    dwl_lock = crop_iron_tiles(donors["md04"], 448, 80, 3, 6, preserve_bright_keyhole=True)
    ew_shut = crop_iron_tiles(donors["ex24"], 24, 104, 3, 6, preserve_bright_keyhole=False)
    slot0[0x03] = m_009          # $003 W/E key top jamb outer
    slot0[0x04] = m_00a          # $004 W/E key top jamb inner
    slot0[0x05] = dwl_lock[2][1] # $005 W/E lock plate
    slot0[0x06] = dwl_lock[2][2] # $006 W/E keyhole
    slot0[0x13] = dwl_lock[2][1] # $013
    slot0[0x14] = dwl_lock[2][2] # $014

    slot0[0x26] = m_009          # $026 W/E shutter top jamb outer
    slot0[0x27] = m_00a          # $027 W/E shutter top jamb inner
    slot0[0x36] = ew_shut[2][1]  # $036 W/E shutter vertical slat outer
    slot0[0x37] = ew_shut[2][2]  # $037 W/E shutter vertical slat inner

    slot0[0x3C] = m_08a          # $03C W/E lower normal
    slot0[0x3D] = m_08b          # $03D
    slot0[0x1D] = m_00a          # $01D
    slot2[0x32] = m_08a          # $0B2 W/E one-sided shutter
    slot2[0x33] = m_08b          # $0B3
    slot0[0x1C] = m_00a          # $01C

    # 3) Bombable Walls (0x2E) N/S (Rm $00BD) & W/E (Rm $00CC, Rm $00CB)
    #    Decoded verbatim from glacia_frozen_timber class 001 (MC-A North wall stone masonry)
    #    + preserved vanilla crack fissures (Row 5 HI == Row 2 HI word values 1..7 identically)!
    wdoc = json.loads((REPO / "Dungeons/Data/wall_profiles/glacia_frozen_timber.words.json").read_text())
    cmap = {parse_word(k): parse_word(v) for k, v in kit.get("char_map", {}).items()}

    def _decode_wall_word(w_str: str) -> list[list[int]]:
        w = parse_word(w_str)
        ch = cmap.get(w & 0x3FF, w & 0x3FF)
        fh, fv = bool(w & 0x4000), bool(w & 0x8000)
        if 0x0C0 <= ch <= 0x0FF:
            base_t = slot3[ch - 0x0C0]
        elif 0x180 <= ch <= 0x1BF:
            base_t = slot6[ch - 0x180]
        else:
            raise RuntimeError(f"Unexpected char 0x{ch:03X} in class 001 for bombable wall")
        return _flip_8x8(base_t, fh=fh, fv=fv)

    dec_001 = [_decode_wall_word(ws) for ws in wdoc["classes"]["001"]]
    b_top0, b_top1 = dec_001[0], dec_001[4]
    b_mid0, b_mid1 = dec_001[1], dec_001[5]
    b_bot0, b_bot1 = dec_001[2], dec_001[6]
    c_8c = _overlay_bomb_crack(b_mid0, vanilla_s2[0x0C])
    c_8d = _overlay_bomb_crack(b_mid1, vanilla_s2[0x0D])
    c_8e = _overlay_bomb_crack(b_bot0, vanilla_s2[0x0E])
    c_8f = _overlay_bomb_crack(b_bot1, vanilla_s2[0x0F])

    slot2[0x10] = b_top0; slot2[0x11] = b_top1  # $090/$091 N/S outer coping
    slot2[0x16] = b_mid0; slot2[0x17] = b_mid1  # $096/$097 N/S flank brick
    slot2[0x22] = b_bot0; slot2[0x23] = b_bot1  # $0A2/$0A3 N/S flank base
    slot2[0x0C] = c_8c;   slot2[0x0D] = c_8d    # $08C/$08D N/S crack upper
    slot2[0x0E] = c_8e;   slot2[0x0F] = c_8f    # $08E/$08F N/S crack lower

    slot2[0x12] = _transpose_8x8(b_top0); slot2[0x13] = _transpose_8x8(b_top1)  # $092/$093 W/E outer
    slot2[0x18] = _transpose_8x8(b_mid0); slot2[0x19] = _transpose_8x8(b_mid1)  # $098/$099 W/E flank mid
    slot2[0x24] = _transpose_8x8(b_bot0); slot2[0x25] = _transpose_8x8(b_bot1)  # $0A4/$0A5 W/E flank inner
    slot2[0x3C] = _transpose_8x8(c_8c);   slot2[0x3D] = _transpose_8x8(c_8d)    # $0BC/$0BD W/E crack top/mid
    slot2[0x3E] = _transpose_8x8(c_8e);   slot2[0x3F] = _transpose_8x8(c_8f)    # $0BE/$0BF W/E crack inner

    # 4) Slot 5 ($27 base): Symmetrical carved MC-A gothic stone pilasters 0x00B6/B7/90/91 ($146-$169)
    #    while keeping crystal gargoyles ($142-$163) intact!
    pil_top_l = [row[:6] + [row[5], row[4]] for row in m_088]
    pil_top_l[0] = [3] + [6] * 7
    pil_top_l[1] = [4] + [5] * 7
    pil_mid_l = [[1 if x == 0 else (3 if x >= 6 else row[x]) for x in range(6)] + [5, 4] for row in m_008]
    pil_bot_l = [row[:6] + [4 if row[5] <= 2 else row[5], 4] for row in m_018]
    pil_bot_l[7] = [1] * 8

    pil_top_r = _flip_8x8(pil_top_l, fh=True)
    pil_mid_r = _flip_8x8(pil_mid_l, fh=True)
    pil_bot_r = _flip_8x8(pil_bot_l, fh=True)

    # N/S pilasters ($146/$147 top, $166/$167 mid, $156/$157 lower — verified at $00:2678)
    slot5[0x06] = pil_top_l; slot5[0x07] = pil_top_r  # $146/$147
    slot5[0x26] = pil_mid_l; slot5[0x27] = pil_mid_r  # $166/$167
    slot5[0x16] = pil_bot_l; slot5[0x17] = pil_bot_r  # $156/$157
    # W/E horizontal pilasters ($148/$149 outer, $168/$169 mid, $158/$159 inner — verified at $00:2698)
    slot5[0x08] = _transpose_8x8(pil_top_l); slot5[0x09] = _transpose_8x8(pil_top_r)  # $148/$149
    slot5[0x28] = _transpose_8x8(pil_mid_l); slot5[0x29] = _transpose_8x8(pil_mid_r)  # $168/$169
    slot5[0x18] = _transpose_8x8(pil_bot_l); slot5[0x19] = _transpose_8x8(pil_bot_r)  # $158/$159

    # Keep $140/$150/$160/$170 & $141/$151/$161/$171 free of index-0 black holes (door_surrounds disabled in Estate)
    slot5[0x00] = pil_bot_l; slot5[0x10] = pil_top_l; slot5[0x20] = pil_mid_l; slot5[0x30] = pil_bot_l
    slot5[0x01] = _transpose_8x8(pil_bot_l); slot5[0x11] = _transpose_8x8(pil_top_l)
    slot5[0x21] = _transpose_8x8(pil_mid_l); slot5[0x31] = _transpose_8x8(pil_bot_l)

    verify_slot5_no_black_holes(slot5)
    for mod_idx in (0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x08, 0x09, 0x0A, 0x0C, 0x0D,
                    0x10, 0x11, 0x12, 0x13, 0x14, 0x18, 0x1C, 0x1D, 0x24, 0x25, 0x26, 0x27,
                    0x2C, 0x2D, 0x34, 0x35, 0x36, 0x37, 0x3C, 0x3D):
        for row in slot0[mod_idx]:
            assert all(1 <= v <= 7 for v in row), f"Black hole in Slot-0 0x{mod_idx:02X}"
    for mod_idx in (0x02, 0x03, 0x04, 0x05, 0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x0E, 0x0F,
                    0x10, 0x11, 0x12, 0x13, 0x16, 0x17, 0x18, 0x19, 0x22, 0x23, 0x24, 0x25,
                    0x30, 0x31, 0x32, 0x33, 0x3C, 0x3D, 0x3E, 0x3F):
        for row in slot2[mod_idx]:
            assert all(1 <= v <= 7 for v in row), f"Black hole in Slot-2 0x{mod_idx:02X}"

    _save_mc_outputs(spec, ramps, slot3, slot6, [("slot0", slot0), ("slot2", slot2), ("slot5", slot5)])


def repack_from_png(spec: dict) -> None:
    """Repack edited Yaze/Aseprite indexed PNGs back into kit .txt/.kit.json & door/ice .txt/.lz2."""
    edit_dir = REPO / spec["editable_dir"]
    stream_dir = REPO / spec["stream_dir"]
    kit_path = REPO / "Dungeons/Data/kits" / f"{spec['target_kit']}.kit.json"
    kit = json.loads(kit_path.read_text())
    slot3_txt_path = REPO / "Dungeons/Data/kits" / kit["sheets"][0]["source"]
    slot6_txt_path = REPO / "Dungeons/Data/kits" / kit["sheets"][1]["source"]

    has_anim5d = bool(spec.get("has_anim5d", True))
    slot3 = import_editable_png(edit_dir / "slot3_walls_editable.png")
    slot6 = import_editable_png(edit_dir / "slot6_walls_editable.png")
    slot0 = import_editable_png(edit_dir / "slot0_doors_editable.png")
    slot2 = import_editable_png(edit_dir / "slot2_doors_editable.png")
    slot5 = import_editable_png(edit_dir / "slot5_surrounds_editable.png")
    verify_slot5_no_black_holes(slot5)

    slot3_txt_path.write_text(tiles_to_txt(slot3))
    slot6_txt_path.write_text(tiles_to_txt(slot6))
    kit["sheets"][0]["decoded_sha256"] = hashlib.sha256(tiles_to_3bpp_bytes(slot3)).hexdigest()
    kit["sheets"][1]["decoded_sha256"] = hashlib.sha256(tiles_to_3bpp_bytes(slot6)).hexdigest()
    kit_path.write_text(json.dumps(kit, indent=1) + "\n")

    stream_pairs = [("slot0", slot0), ("slot2", slot2), ("slot5", slot5)]
    if has_anim5d:
        stream_pairs.append(("anim5d", import_editable_png(edit_dir / "anim5d_ice_editable.png")))
    stream_dir.mkdir(parents=True, exist_ok=True)
    for nm, tiles in stream_pairs:
        (stream_dir / f"{spec['id']}.{nm}.txt").write_text(tiles_to_txt(tiles))
        (stream_dir / f"{spec['id']}.{nm}.lz2").write_bytes(lz2_mod.compress(tiles_to_3bpp_bytes(tiles)))
    print(f"[OK] Repacked all {2 + len(stream_pairs)} editable PNGs for {spec['id']}")


def check_sync(spec: dict) -> int:
    """Verify zero drift between editable PNGs, .txt, .kit.json hashes, and .lz2 streams."""
    edit_dir = REPO / spec["editable_dir"]
    stream_dir = REPO / spec["stream_dir"]
    kit_path = REPO / "Dungeons/Data/kits" / f"{spec['target_kit']}.kit.json"
    kit = json.loads(kit_path.read_text())

    has_anim5d = bool(spec.get("has_anim5d", True))
    pairs = [
        (edit_dir / "slot3_walls_editable.png", REPO / "Dungeons/Data/kits" / kit["sheets"][0]["source"], None, kit["sheets"][0]["decoded_sha256"]),
        (edit_dir / "slot6_walls_editable.png", REPO / "Dungeons/Data/kits" / kit["sheets"][1]["source"], None, kit["sheets"][1]["decoded_sha256"]),
        (edit_dir / "slot0_doors_editable.png", stream_dir / f"{spec['id']}.slot0.txt", stream_dir / f"{spec['id']}.slot0.lz2", None),
        (edit_dir / "slot2_doors_editable.png", stream_dir / f"{spec['id']}.slot2.txt", stream_dir / f"{spec['id']}.slot2.lz2", None),
        (edit_dir / "slot5_surrounds_editable.png", stream_dir / f"{spec['id']}.slot5.txt", stream_dir / f"{spec['id']}.slot5.lz2", None),
    ]
    if has_anim5d:
        pairs.append((edit_dir / "anim5d_ice_editable.png", stream_dir / f"{spec['id']}.anim5d.txt", stream_dir / f"{spec['id']}.anim5d.lz2", None))
    errors = []
    for png_p, txt_p, lz2_p, want_sha in pairs:
        if not png_p.is_file() or not txt_p.is_file():
            errors.append(f"Missing {png_p} or {txt_p}")
            continue
        png_tiles = import_editable_png(png_p)
        txt_tiles = txt_to_tiles(txt_p.read_text())
        if png_tiles != txt_tiles:
            errors.append(f"Drift between {png_p.name} and {txt_p.name}")
        raw = tiles_to_3bpp_bytes(png_tiles)
        if want_sha is not None:
            got_sha = hashlib.sha256(raw).hexdigest()
            if got_sha != want_sha:
                errors.append(f"SHA drift in kit.json for {txt_p.name}: {got_sha} != {want_sha}")
        if lz2_p is not None:
            if not lz2_p.is_file() or lz2_p.read_bytes() != lz2_mod.compress(raw):
                errors.append(f"LZ2 stream drift for {lz2_p.name}")
        if png_p.name == "slot5_surrounds_editable.png":
            verify_slot5_no_black_holes(png_tiles)
    if errors:
        for e in errors:
            print(f"[FAIL] {e}", file=sys.stderr)
        return 1
    print(f"[OK] {spec['id']}: all {len(pairs)} Yaze-editable PNGs, .txt, .kit.json hashes, and .lz2 streams IN SYNC (0 drift)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Minish Cap dungeon kit extractor & Yaze round-tripper.")
    ap.add_argument("spec", type=Path, help="Path to *.mc_kit.json")
    ap.add_argument("--rom", type=Path, help="Base unpatched ROM path (required for --extract)")
    ap.add_argument("--extract", action="store_true", help="Extract donor PNGs -> editable PNGs + kit artifacts")
    ap.add_argument("--from-png", action="store_true", help="Repack edited PNGs -> kit artifacts")
    ap.add_argument("--check", action="store_true", help="Verify zero drift across PNGs, .txt, and .lz2")
    args = ap.parse_args()
    spec = json.loads(args.spec.read_text())
    if args.extract:
        if not args.rom:
            ap.error("--extract requires --rom <base.sfc>")
        extractors = {
            "glacia_droplets_cave": extract_glacia_droplets,
            "glacia_estate_timber": extract_glacia_estate,
        }
        fn = extractors.get(spec.get("id"))
        if fn is None:
            ap.error(f"Unknown mc_kit extractor for id={spec.get('id')!r}")
        fn(spec, args.rom)
    elif args.from_png:
        repack_from_png(spec)
    elif args.check:
        return check_sync(spec)
    else:
        ap.error("Specify one of --extract, --from-png, or --check")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
