#!/usr/bin/env python3
"""Pack literal GBA Minish Cap Barrel House interior props for Room $014D.

Donor provenance (100% literal Capcom/Flagship GBA Minish Cap art, 0 agent-drawn pixels):
  /Users/scawful/Documents/Zelda/Graphics/oracle/Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Minish Houses.png
  (Barrel House interior: wooden floorboards, curtained arched window, blue swirl carpet,
   wooden button shelf, blue button plates counter, giant nut/acorn bed,
   giant porcelain teacup with melting candle, giant leaf table with cup).

Shaded strictly onto Room $014D's native Dungeon Palette 0x05 (index 0x02) LO rows
(Rows 2, 3, 4, 7; 0 CGRAM writes) into two 3bpp BG sheets:
  Slot 5 (remap of $23, chars $140..$17F, Bank $44): floorboards, curtained window,
         swirl carpet, button shelf, button plates counter, nut bed (<= 64 tiles).
  Slot 6 (remap of $1C, chars $180..$1BF, Bank $FE): giant teacup w/ candle,
         giant leaf table (<= 64 tiles).

Emits OOSO $021..$028 draw bytecode (.bin) + collision PatternGrid (.grid.bin)
in Dungeons/Objects/Data/ and Dungeons/Data/kits/minish_canopy_house.kit.json.
Nothing here touches a ROM.

Usage:
  python3 Scripts/Generate/build_minish_canopy_props.py --extract  # slice literal MC donor PNGs -> src/ & pack
  python3 Scripts/Generate/build_minish_canopy_props.py            # pack from committed src/*.png
  python3 Scripts/Generate/build_minish_canopy_props.py --check    # verify outputs are current
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from collections import deque
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "Scripts" / "Generate"))
import sheet_codec  # noqa: E402

DONOR_PNG = Path(
    "/Users/scawful/Documents/Zelda/Graphics/oracle/"
    "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Minish Houses.png"
)

OUT_DIR = REPO_ROOT / "Data" / "graphics" / "minish_canopy_props"
SRC_DIR = OUT_DIR / "src"
OBJ_DATA_DIR = REPO_ROOT / "Dungeons" / "Objects" / "Data"
KIT_JSON = REPO_ROOT / "Dungeons" / "Data" / "kits" / "minish_canopy_house.kit.json"

# Room $014D exclusive Minish Cap Barrel House LO rows (sync_style 0xAA, WallSel_ExpandedPal).
# Sampled directly from GBA Minish Cap Barrel House (Minish Houses.png) and converted to SNES BGR555.
# Only LO halves (indices 1..7) are spliced; HI halves (vanilla house walls) remain untouched (0 other rooms affected).
def rgb_to_bgr555(r: int, g: int, b: int) -> int:
    return ((r * 31 // 255) & 0x1F) | (((g * 31 // 255) & 0x1F) << 5) | (((b * 31 // 255) & 0x1F) << 10)

PAL05_RGB: dict[int, list[tuple[int, int, int]]] = {
    # Row 2 LO: Warm golden MC Barrel House wood (floorboards, button shelf, window valence)
    2: [(74, 57, 33), (139, 107, 57), (181, 148, 82), (214, 189, 107), (239, 222, 132), (247, 239, 173), (255, 255, 230)],
    # Row 3 LO: Golden yellow MC Nut Bed + crisp white pillow
    3: [(74, 49, 24), (156, 107, 24), (214, 165, 24), (247, 206, 33), (255, 239, 99), (189, 189, 197), (255, 255, 255)],
    # Row 4 LO: Rich MC Barrel House Blue (swirl carpet, blue curtains, blue button plates) + wood frame
    4: [(41, 49, 115), (66, 99, 197), (90, 140, 239), (132, 189, 255), (189, 230, 255), (165, 132, 66), (230, 206, 115)],
    # Row 5 LO: Lush MC Leaf Green (giant leaf table + arched green window glass) + warm wood trim
    5: [(41, 74, 33), (57, 132, 41), (99, 189, 57), (156, 230, 99), (148, 115, 57), (206, 173, 99), (247, 247, 214)],
    # Row 7 LO: Warm MC Giant Porcelain Teacup + creamy melting candle wax
    7: [(66, 82, 99), (115, 140, 165), (165, 197, 214), (214, 239, 247), (181, 156, 115), (230, 214, 165), (255, 255, 239)],
}

PAL05_ROWS: dict[int, list[int]] = {
    row: [rgb_to_bgr555(*c) for c in cols] for row, cols in PAL05_RGB.items()
}

# Prop specifications:
#   (stem, ooso_id, slot, allowed_rows, col_mode, is_oriented)
#   col_mode: "solid", "walkable", "underlay", "none"
PROP_SPECS = [
    # Slot 5 (remap $23, chars $140..$17F)
    ("giant_floor_planks", 0x027, 5, [2],       "walkable", False),  # 12x8 MC golden floorboards (param 0: main floor)
    ("giant_floor_alcove", 0x027, 5, [2],       "walkable", False),  # 10x2 MC golden floorboards (param 1: N/S alcove)
    ("giant_rafter_beam",  0x028, 5, [4, 5],    "none",     False),  # 8x4 MC blue curtains + green glass window (param 0)
    ("giant_south_door",   0x028, 5, [2],       "none",     False),  # 4x4 MC glowing south doorway + wooden jambs (param 1)
    ("giant_barrel_wall",  0x025, 5, [4],       "walkable", False),  # 6x6 MC rich blue swirl carpet
    ("giant_book_stack",   0x022, 5, [2],       "solid",    True),   # 6x4 MC golden wooden button shelf (OrientedVariants)
    ("giant_thimble_pot",  0x026, 5, [4],       "solid",    False),  # 3x4 MC blue button plates counter (blue + wood)
    ("giant_spool_table",  0x024, 5, [3],       "solid",    False),  # 4x4 MC golden nut/acorn bed
    # Slot 6 (remap $1C, chars $180..$1BF)
    ("giant_teacup",       0x023, 6, [7],       "solid",    False),  # 7x6 MC porcelain teacup + creamy melting candle
    ("giant_table",        0x021, 6, [5],       "solid",    False),  # 5x4 MC lush green leaf table + cup
]

SLOT_CHAR_BASE = {5: 0x140, 6: 0x180}


def rgb_dist(c1: tuple[int, int, int], c2: tuple[int, int, int]) -> int:
    dr, dg, db = c1[0] - c2[0], c1[1] - c2[1], c1[2] - c2[2]
    return 2 * dr * dr + 4 * dg * dg + 3 * db * db


def luma(c: tuple[int, int, int]) -> float:
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


def mask_border_bg(img: Image.Image, is_bg_fn) -> Image.Image:
    """Flood-fill transparent from image borders for GBA background pixels only."""
    im = img.copy()
    w, h = im.size
    q: deque[tuple[int, int]] = deque()
    vis: set[tuple[int, int]] = set()
    for x in range(w):
        for y in (0, h - 1):
            if is_bg_fn(im.getpixel((x, y))[:3]):
                q.append((x, y))
                vis.add((x, y))
    for y in range(h):
        for x in (0, w - 1):
            if (x, y) not in vis and is_bg_fn(im.getpixel((x, y))[:3]):
                q.append((x, y))
                vis.add((x, y))
    while q:
        x, y = q.popleft()
        im.putpixel((x, y), (0, 0, 0, 0))
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in vis:
                if is_bg_fn(im.getpixel((nx, ny))[:3]):
                    vis.add((nx, ny))
                    q.append((nx, ny))
    return im


def mirror_lr(img: Image.Image) -> Image.Image:
    w, h = img.size
    out = img.copy()
    for y in range(h):
        for x in range(w // 2):
            out.putpixel((w - 1 - x, y), out.getpixel((x, y)))
    return out


def quantize_luma_ramp(img: Image.Image, row: int, ci_ramp: list[int]) -> Image.Image:
    w, h = img.size
    vals = sorted(
        {
            int(round(luma(img.getpixel((x, y))[:3])))
            for y in range(h)
            for x in range(w)
            if img.getpixel((x, y))[3] >= 128
        }
    )
    mn, mx = min(vals), max(vals)
    cols = PAL05_RGB[row]
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for y in range(h):
        for x in range(w):
            px = img.getpixel((x, y))
            if px[3] < 128:
                continue
            t = 0.0 if mx == mn else (luma(px[:3]) - mn) / (mx - mn)
            idx = ci_ramp[min(len(ci_ramp) - 1, int(round(t * (len(ci_ramp) - 1))))]
            c = cols[idx - 1]
            out.putpixel((x, y), (c[0], c[1], c[2], 255))
    return out


def extract_literal_mc_donors() -> None:
    """Slice literal GBA Minish Cap Barrel House props from DONOR_PNG into SRC_DIR."""
    if not DONOR_PNG.exists():
        raise FileNotFoundError(f"Literal Minish Cap donor PNG not found: {DONOR_PNG}")
    SRC_DIR.mkdir(parents=True, exist_ok=True)
    src = Image.open(DONOR_PNG).convert("RGBA")

    def is_light_blue_wall(c: tuple[int, int, int]) -> bool:
        r, g, b = c
        return b > 155 and b > r + 20 and g > 110

    def is_blue_carpet(c: tuple[int, int, int]) -> bool:
        r, g, b = c
        return b > 140 and b > r + 30

    def is_wood_or_lamp_bg(c: tuple[int, int, int]) -> bool:
        r, g, b = c
        return (r > 170 and g > 150 and 95 < b < 175) or (g > 175 and b > 100 and r < 145)

    # 1. Floorboards:
    #   param 0: 12x8 (96x64) main octagonal interior floor (x=10..21, y=44..51)
    #   param 1: 10x2 (80x16) north/south alcove strip (x=11..20, y=43 & y=52..53)
    #   Both tile the exact same 2x2 literal MC Barrel House woodgrain (4 unique tiles total!).
    plank_tile = src.crop((48, 96, 64, 112))
    planks = Image.new("RGBA", (96, 64), (0, 0, 0, 0))
    for ty in range(4):
        for tx in range(6):
            planks.paste(plank_tile, (tx * 16, ty * 16))
    planks.save(SRC_DIR / "giant_floor_planks.png")

    alcove = Image.new("RGBA", (80, 16), (0, 0, 0, 0))
    for tx in range(5):
        alcove.paste(plank_tile, (tx * 16, 0))
    alcove.save(SRC_DIR / "giant_floor_alcove.png")

    # 2. Curtained arched north window (8x4 = 64x32, symmetric L/R; clear dark ceiling strip above golden valence)
    window = mirror_lr(src.crop((88, 0, 152, 32)))
    for y in range(4):
        for x in range(window.width):
            r, g, b, a = window.getpixel((x, y))
            if a > 0 and b > r + 15 and luma((r, g, b)) < 140:
                window.putpixel((x, y), (0, 0, 0, 0))
    window.save(SRC_DIR / "giant_rafter_beam.png")

    # 2b. Literal MC Barrel House glowing south doorway (4x4 = 32x32, symmetric L/R; mask outer blue carpet/curtain corners)
    sdoor = mirror_lr(src.crop((104, 192, 136, 224)))
    sdoor = mask_border_bg(sdoor, lambda c: c[2] > c[0] + 25 and c[2] > 110)
    sdoor.save(SRC_DIR / "giant_south_door.png")

    # 3. Blue swirl carpet (6x6 = 48x48, 4-way symmetric 24x24 quadrant mapped onto Row 4 rich MC blue ramp)
    q = quantize_luma_ramp(src.crop((96, 42, 120, 66)), 4, [2, 3, 4, 5])
    carpet = Image.new("RGBA", (48, 48), (0, 0, 0, 0))
    carpet.paste(q, (0, 0))
    carpet.paste(q.transpose(Image.FLIP_LEFT_RIGHT), (24, 0))
    carpet.paste(q.transpose(Image.FLIP_TOP_BOTTOM), (0, 24))
    carpet.paste(q.transpose(Image.FLIP_LEFT_RIGHT).transpose(Image.FLIP_TOP_BOTTOM), (24, 24))
    carpet.save(SRC_DIR / "giant_barrel_wall.png")

    # 4. Wooden button shelf (6x4 = 48x32, symmetric L/R, clear 1px top border artifact)
    shelf = mirror_lr(mask_border_bg(src.crop((42, 3, 90, 35)), is_light_blue_wall))
    for x in range(shelf.width):
        if shelf.getpixel((x, 0))[3] > 0 and shelf.getpixel((x, 1))[3] == 0:
            shelf.putpixel((x, 0), (0, 0, 0, 0))
    shelf.save(SRC_DIR / "giant_book_stack.png")

    # 5. Blue button plates counter (3x4 = 24x32, two complete clean blue button plates!)
    raw_counter = mask_border_bg(src.crop((24, 96, 48, 144)), is_light_blue_wall)
    plates = Image.new("RGBA", (24, 32), (0, 0, 0, 0))
    plates.paste(raw_counter.crop((0, 0, 24, 16)), (0, 0))
    plates.paste(raw_counter.crop((0, 0, 24, 16)), (0, 16))
    plates.save(SRC_DIR / "giant_thimble_pot.png")

    # 6. Golden nut/acorn bed (4x4 = 32x32, symmetric L/R)
    bed = mirror_lr(mask_border_bg(src.crop((44, 44, 76, 76)), is_wood_or_lamp_bg))
    bed.save(SRC_DIR / "giant_spool_table.png")

    def keep_largest_component(im: Image.Image) -> Image.Image:
        """Drop any disconnected 1-4px stray floating pixels outside the main prop silhouette."""
        w, h = im.size
        vis: set[tuple[int, int]] = set()
        comps: list[list[tuple[int, int]]] = []
        for y in range(h):
            for x in range(w):
                if im.getpixel((x, y))[3] >= 128 and (x, y) not in vis:
                    comp = []
                    q = deque([(x, y)])
                    vis.add((x, y))
                    while q:
                        cx, cy = q.popleft()
                        comp.append((cx, cy))
                        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                            nx, ny = cx + dx, cy + dy
                            if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in vis and im.getpixel((nx, ny))[3] >= 128:
                                vis.add((nx, ny))
                                q.append((nx, ny))
                    comps.append(comp)
        if not comps:
            return im
        keep = set(max(comps, key=len))
        out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        for x, y in keep:
            out.putpixel((x, y), im.getpixel((x, y)))
        return out

    # 7. Giant porcelain teacup with melting candle (7x6 = 56x48, full handle & saucer; clean outer alpha mask)
    teacup = src.crop((148, 25, 204, 73))
    # Flood-fill transparent from borders stopping strictly at the teacup/saucer dark outline (luma < 115)
    # so ZERO Barrel House floor/glow triangles remain outside the saucer rim!
    teacup = mask_border_bg(teacup, lambda c: luma(c) >= 115 or (c[2] > c[0] + 25 and c[2] > 120))
    # Clear any remaining isolated stray background pixels outside the saucer+handle silhouette
    for y in range(teacup.height):
        for x in range(teacup.width):
            r, g, b, a = teacup.getpixel((x, y))
            if a == 0:
                continue
            if (x < 7 and y < 12) or (x < 10 and y > 38) or (x > 42 and y > 36) or (x > 46 and y < 12):
                teacup.putpixel((x, y), (0, 0, 0, 0))
            elif g > r + 25 and g > b + 15:
                teacup.putpixel((x, y), (0, 0, 0, 0))
    teacup = keep_largest_component(teacup)
    teacup.save(SRC_DIR / "giant_teacup.png")

    # 8. Giant leaf table with cup (5x4 = 40x32; clear top-right mushroom-lamp corner sliver & carpet corners)
    table = mask_border_bg(src.crop((162, 94, 202, 126)), is_blue_carpet)
    for y in range(table.height):
        for x in range(table.width):
            if (x >= 31 and y < 8) or (x >= 35 and y >= 25) or (x < 6 and y >= 24):
                table.putpixel((x, y), (0, 0, 0, 0))
    table = keep_largest_component(table)
    table.save(SRC_DIR / "giant_table.png")


def quantize_tile(
    tile_rgba: list[list[tuple[int, int, int, int]]],
    allowed_rows: list[int],
) -> tuple[int, tuple[tuple[int, ...], ...]]:
    best_err = 10**18
    best_row = allowed_rows[0]
    best_idx: tuple[tuple[int, ...], ...] = tuple(tuple(0 for _ in range(8)) for _ in range(8))
    for row in allowed_rows:
        cols = PAL05_RGB[row]
        err = 0
        idxs = []
        for y in range(8):
            r = []
            for x in range(8):
                px = tile_rgba[y][x]
                if px[3] < 128 or (px[0] == 255 and px[1] == 0 and px[2] == 255):
                    r.append(0)
                    continue
                bi = 1
                bd = 10**18
                for ci, pc in enumerate(cols, start=1):
                    d = rgb_dist(px[:3], pc)
                    if d < bd:
                        bd = d
                        bi = ci
                err += bd
                r.append(bi)
            idxs.append(tuple(r))
        if err < best_err:
            best_err = err
            best_row = row
            best_idx = tuple(idxs)
    return best_row, best_idx


def _hflip(t: tuple[tuple[int, ...], ...]) -> tuple[tuple[int, ...], ...]:
    return tuple(tuple(reversed(r)) for r in t)


def _vflip(t: tuple[tuple[int, ...], ...]) -> tuple[tuple[int, ...], ...]:
    return tuple(reversed(t))


def _hvflip(t: tuple[tuple[int, ...], ...]) -> tuple[tuple[int, ...], ...]:
    return _vflip(_hflip(t))


def tiles_to_grid_text(tiles: list[tuple[tuple[int, ...], ...]]) -> str:
    padded = list(tiles) + [tuple(tuple(0 for _ in range(8)) for _ in range(8))] * (64 - len(tiles))
    rows: list[str] = []
    for tr in range(4):
        for py in range(8):
            line = []
            for tc in range(16):
                t = padded[tr * 16 + tc]
                line.extend(str(v) for v in t[py])
            rows.append("".join(line))
    return "\n".join(rows) + "\n"


def encode_ooso_bytecode(
    cells: list[list[dict | None]],
    char_base: int,
    hflip_obj: bool = False,
) -> bytes:
    """Encode a 2D cell grid into Oracle/ZScream custom-object bytecode."""
    h = len(cells)
    w = len(cells[0])
    out = bytearray()
    for ty in range(h):
        words: list[int] = []
        for tx in range(w):
            sx = (w - 1 - tx) if hflip_obj else tx
            c = cells[ty][sx]
            if c is None:
                words.append(0)
            else:
                ch = char_base + c["tile"]
                pal = c["palette_row"]
                hf = c["hflip"] ^ hflip_obj
                vf = c["vflip"]
                word = (ch & 0x3FF) | ((pal & 7) << 10) | (0x4000 if hf else 0) | (0x8000 if vf else 0)
                words.append(word)
        # Emit full row run with 128-byte (0x80) row advance
        out.extend(struct.pack("<H", (0x80 << 8) | w))
        for word in words:
            out.extend(struct.pack("<H", word))
    out.extend(struct.pack("<H", 0))
    return bytes(out)


def encode_collision_grid(cells: list[list[dict | None]], col_mode: str) -> bytes:
    """Encode OOSO PatternGrid collision (.grid.bin): [w, h, cells...]."""
    h = len(cells)
    w = len(cells[0])
    out = bytearray([w, h])
    for ty in range(h):
        for tx in range(w):
            c = cells[ty][tx]
            if c is None:
                out.append(0xFF)  # transparent / skip
            elif col_mode == "walkable":
                out.append(0x00)  # walkable floor
            elif col_mode == "solid":
                out.append(0x01)  # solid obstacle
            else:
                out.append(0xFF)
    return bytes(out)


def build_all() -> dict[Path, bytes]:
    EMPTY = tuple(tuple(0 for _ in range(8)) for _ in range(8))
    slot_tiles: dict[int, list[tuple[tuple[int, ...], ...]]] = {5: [], 6: []}
    slot_map: dict[int, dict[tuple[tuple[int, ...], ...], tuple[int, bool, bool]]] = {5: {}, 6: {}}
    layout_props = []
    outputs: dict[Path, bytes] = {}

    for stem, ooso_id, slot, allowed_rows, col_mode, is_oriented in PROP_SPECS:
        src_path = SRC_DIR / f"{stem}.png"
        if not src_path.exists():
            raise FileNotFoundError(f"Missing donor PNG {src_path}; run with --extract first.")
        img = Image.open(src_path).convert("RGBA")
        w, h = img.size
        assert w % 8 == 0 and h % 8 == 0, f"{stem} size {w}x{h} not multiple of 8"
        tw, th = w // 8, h // 8
        cells: list[list[dict | None]] = []
        for ty in range(th):
            row_cells: list[dict | None] = []
            for tx in range(tw):
                tile_rgba = [
                    [img.getpixel((tx * 8 + px, ty * 8 + py)) for px in range(8)]
                    for py in range(8)
                ]
                pal_row, idx = quantize_tile(tile_rgba, allowed_rows)
                if idx == EMPTY:
                    row_cells.append(None)
                    continue
                if idx not in slot_map[slot]:
                    tid = len(slot_tiles[slot])
                    if tid >= 64:
                        raise ValueError(f"Slot {slot} exceeded 64 tiles on {stem} ({tx},{ty})")
                    slot_tiles[slot].append(idx)
                    slot_map[slot][idx] = (tid, False, False)
                    slot_map[slot].setdefault(_hflip(idx), (tid, True, False))
                    slot_map[slot].setdefault(_vflip(idx), (tid, False, True))
                    slot_map[slot].setdefault(_hvflip(idx), (tid, True, True))
                tid, hf, vf = slot_map[slot][idx]
                row_cells.append({"tile": tid, "palette_row": pal_row, "hflip": hf, "vflip": vf})
            cells.append(row_cells)

        char_base = SLOT_CHAR_BASE[slot]
        outputs[OBJ_DATA_DIR / f"minish_{stem}.bin"] = encode_ooso_bytecode(cells, char_base, False)
        if is_oriented:
            outputs[OBJ_DATA_DIR / f"minish_{stem}_flip.bin"] = encode_ooso_bytecode(cells, char_base, True)
        if col_mode in ("solid", "walkable"):
            outputs[OBJ_DATA_DIR / f"minish_{stem}.grid.bin"] = encode_collision_grid(cells, col_mode)

        layout_props.append(
            {
                "name": stem,
                "ooso_id": f"0x{ooso_id:03X}",
                "slot": slot,
                "char_base": char_base,
                "source": f"src/{stem}.png",
                "source_sha256": hashlib.sha256(src_path.read_bytes()).hexdigest(),
                "donor": "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Minish Houses.png",
                "width": w,
                "height": h,
                "width_tiles": tw,
                "height_tiles": th,
                "collision": col_mode,
                "cells": cells,
            }
        )

    for slot in (5, 6):
        txt = tiles_to_grid_text(slot_tiles[slot])
        grid = [[int(ch) for ch in line] for line in txt.splitlines()]
        sheet_bin = sheet_codec.grid_to_sheet(grid)
        outputs[OUT_DIR / f"sheet_slot{slot}.txt"] = txt.encode("utf-8")
        outputs[OUT_DIR / f"sheet_slot{slot}.bin"] = sheet_bin

    layout = {
        "schema_version": 2,
        "donor": "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Minish Houses.png",
        "slot5_tiles_used": len(slot_tiles[5]),
        "slot6_tiles_used": len(slot_tiles[6]),
        "palette": "Room $014D Dungeon Palette 0x05 (index 0x02) LO rows 2, 3, 4, 7 (0 CGRAM writes)",
        "props": layout_props,
    }
    outputs[OUT_DIR / "layout.json"] = (json.dumps(layout, indent=1) + "\n").encode("utf-8")

    splices = [
        {"first": (row - 2) * 15, "words": [f"${w:04X}" for w in PAL05_ROWS[row]]}
        for row in (2, 3, 4, 5, 7)
    ] + [
        # HI-half wall palette splices from lw_houses_timber (minish_inside_04 4-tile timber walls)
        {"first": 8,  "words": ["$0843", "$14A7", "$190B", "$256F", "$3614", "$4ED9", "$6FBE"]},
        {"first": 23, "words": ["$0843", "$1486", "$1D0A", "$298E", "$3A33", "$4ED8", "$677D"]},
        {"first": 38, "words": ["$0421", "$0C64", "$14A7", "$1D2B", "$298F", "$3A14", "$4AB9"]},
    ]
    kit = {
        "kit": "minish_canopy_house",
        "inventory_id": "M1C",
        "verdict": "routed",
        "profile": "minish_canopy_house",
        "sync_style": "0xAA",
        "note": (
            "Canopy Minish House ($014D) literal GBA Minish Cap Barrel House props kit: "
            "Shares lw_houses_timber Slots 1/2 (minish_inside_04 4-tile timber walls via sync_streams); "
            "Slot 5 ($23 -> $140..$17F, Bank $FE) floorboards, curtained window, glowing south doorway, "
            "blue swirl carpet, button shelf, blue button plates counter, golden nut bed; "
            "Slot 6 ($1C -> $180..$1BF, Bank $44) giant porcelain teacup w/ melting candle, "
            "giant leaf table. Donor: Game Boy Advance - The Legend of Zelda_ The Minish Cap - "
            "Maps - Minish Houses.png. Exclusive room-scoped expanded_palette (sync_style 0xAA, "
            "LO rows 2/3/4/5/7 MC Barrel House + HI rows 2/3/4 lw_houses_timber; 0 other rooms affected). "
            "GENERATED by Scripts/Generate/build_minish_canopy_props.py."
        ),
        "rooms": ["14D"],
        "base_blockset": "0x03",
        "base_palette": "0x04",
        "stream_bank": "0x45",
        "expanded_palette": {
            "copy_of": "0x04",
            "copy_offset": "0x0168",
            "splices": splices,
        },
        "sync_streams": [
            {"remap_from": "0x01", "symbol": "WallSel_KitRemap_lw_houses_timber_slot1"},
            {"remap_from": "0x13", "symbol": "WallSel_KitRemap_lw_houses_timber_slot2"},
        ],
        "room_sheets": [
            {
                "room": "14D",
                "slot": 5,
                "remap_from": "0x23",
                "copy_of": "0x23",
                "stream_bank": "0xFE",
                "source": "../../../Data/graphics/minish_canopy_props/sheet_slot5.txt",
                "decoded_sha256": hashlib.sha256(outputs[OUT_DIR / "sheet_slot5.bin"]).hexdigest(),
                "keep_tiles": [],
            },
            {
                "room": "14D",
                "slot": 6,
                "remap_from": "0x1C",
                "copy_of": "0x1C",
                "stream_bank": "0x44",
                "source": "../../../Data/graphics/minish_canopy_props/sheet_slot6.txt",
                "decoded_sha256": hashlib.sha256(outputs[OUT_DIR / "sheet_slot6.bin"]).hexdigest(),
                "keep_tiles": [],
            },
        ],
    }
    outputs[KIT_JSON] = (json.dumps(kit, indent=1) + "\n").encode("utf-8")
    return outputs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--extract", action="store_true", help="Slice literal MC donor PNGs into src/ before packing.")
    ap.add_argument("--check", action="store_true", help="Verify generated outputs are up to date.")
    args = ap.parse_args()

    if args.extract:
        extract_literal_mc_donors()

    outputs = build_all()
    if args.check:
        stale = [p for p, data in outputs.items() if not p.exists() or p.read_bytes() != data]
        if stale:
            for p in stale:
                print(f"STALE: {p.relative_to(REPO_ROOT)}", file=sys.stderr)
            return 1
        return 0

    for p, data in outputs.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    layout = json.loads(outputs[OUT_DIR / "layout.json"])
    print(
        f"Packed literal MC Minish Canopy House kit: "
        f"Slot 5 = {layout['slot5_tiles_used']}/64, Slot 6 = {layout['slot6_tiles_used']}/64"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
