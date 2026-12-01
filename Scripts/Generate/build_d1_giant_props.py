#!/usr/bin/env python3
"""Pack the D1 Giant ChuChu arena giant props into one 3bpp BG sheet.

decisions.org 2026-11-30: "B Minish Cap trick" (arena drawn at Minish scale) and
"B big props" (acorn ~48x40, leaf ~64x48). Art: Minish Cap Minish Path acorn and
leaf, shaded onto existing D1 palette $22 rows (0 palette edits):
  acorn -> row 2 (LO == HI, kit door browns), leaf -> row 5 LO (D1 trees).
A props sheet in dungeon slots 4-7 reads the LO half, so both rows work there.

Inputs (editable, RGBA, exact palette colours only):
  Data/graphics/d1_giant_props/src/acorn_48x40.png
  Data/graphics/d1_giant_props/src/leaf_64x48.png
Outputs (Data/graphics/d1_giant_props/):
  sheet.txt      128x32 index grid (sheet_codec text), git-diffable
  sheet.bin      1536 B decoded 3bpp sheet (sheet_codec.grid_to_sheet)
  layout.json    per prop: 8x8 cell grid -> sheet index, hflip, palette row
Also: Dungeons/Data/kits/d1_giant_arena.kit.json (room sheet) and
Dungeons/Objects/Data/d1_giant_{acorn,leaf}{.bin,.grid.bin} (OOSO $01F/$020
draw bytecode + collision PatternGrid).
Binding: room $5B (the arena, D1 v4) loads this sheet in place of $24 in slot 5
(Dungeons/Data/kits/d1_giant_arena.kit.json room_sheets). $5B draws $24 tiles
50-51, so they stay at the same index (src/keep_sheet24_tiles50_51.txt).
Nothing here touches a ROM.

  python3 Scripts/Generate/build_d1_giant_props.py          # write outputs
  python3 Scripts/Generate/build_d1_giant_props.py --check  # verify outputs are current
  ... --preview <png>   also write the sheet at 4x in each tile's row colours (keep media out of the repo)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Scripts/Generate"))
import sheet_codec  # noqa: E402

OUT = REPO / "Data/graphics/d1_giant_props"
SRC = OUT / "src"


def _c555(word: int) -> tuple[int, int, int]:
    return ((word & 31) << 3, ((word >> 5) & 31) << 3, ((word >> 10) & 31) << 3)


# Palette $22 words (build_d1_grotto_kit.build_pal22_splices), colours 1..7.
ROW2 = [0x0822, 0x0C63, 0x10AA, 0x190E, 0x29B5, 0x3639, 0x4B1D]


def _bgr(r: int, g: int, b: int) -> int:
    return r | g << 5 | b << 10


ROW5_LO = [_bgr(9, 15, 6), _bgr(15, 10, 5), _bgr(5, 11, 6), _bgr(3, 7, 4),
           _bgr(5, 11, 6), _bgr(10, 6, 3), _bgr(4, 3, 3)]

# Sheet $24 tiles room $5B still draws from slot 5: copied to the same index.
KEEP = (50, 51)
KEEP_SRC = SRC / "keep_sheet24_tiles50_51.txt"

PROPS = (
    # name, source, palette row, colour words (index 1..7), OOSO collision type
    # Acorn: solid obstacle ($01). Leaf: lies flat, walkable floor ($00).
    ("acorn", "acorn_48x40.png", 2, ROW2, 0x01),
    ("leaf", "leaf_64x48.png", 5, ROW5_LO, 0x00),
)

KIT_JSON = REPO / "Dungeons/Data/kits/d1_giant_arena.kit.json"
OBJ_DIR = REPO / "Dungeons/Objects/Data"
CHAR_BASE = 0x140  # slot 5 chars $140-$17F


def _obj_bin(cells: list[list[dict | None]], row: int) -> bytes:
    """Custom-object stream (CustomObjectHandler format): per row a header word
    (count | $80 row stride << 8), then vhopppcc cccccccc words (0 = leave the
    tile under it); a $0000 header ends the object."""
    out = bytearray()
    for r in cells:
        out += (0x8000 | len(r)).to_bytes(2, "little")
        for c in r:
            w = 0 if c is None else (c["hflip"] << 14) | (row << 10) | (CHAR_BASE + c["tile"])
            out += w.to_bytes(2, "little")
    return bytes(out + b"\0\0")


def _grid_bin(cells: list[list[dict | None]], ttype: int) -> bytes:
    """OOSO PatternGrid: db width, height, then one type per cell ($FF = keep)."""
    out = bytearray([len(cells[0]), len(cells)])
    for r in cells:
        out += bytes(0xFF if c is None else ttype for c in r)
    return bytes(out)


def _index_map(words: list[int]) -> dict[tuple[int, int, int], int]:
    """Keyed by 5-bit SNES channels, so both v<<3 and (v<<3)|(v>>2) PNG expansions match."""
    out: dict[tuple[int, int, int], int] = {}
    for i, w in enumerate(words, start=1):
        out.setdefault((w & 31, (w >> 5) & 31, (w >> 10) & 31), i)  # duplicate words: first index wins
    return out


def _tiles(name: str, path: Path, words: list[int]) -> tuple[int, int, list[list[tuple[int, ...]]]]:
    im = Image.open(path).convert("RGBA")
    w, h = im.size
    if w % 8 or h % 8:
        raise SystemExit(f"{path}: size {w}x{h} must be a multiple of 8")
    cmap = _index_map(words)
    px = im.load()
    grid = [[0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a == 0:
                continue
            key = (r >> 3, g >> 3, b >> 3)
            if a != 255 or key not in cmap:
                raise SystemExit(f"{name}: pixel ({x},{y}) {r:02x}{g:02x}{b:02x}/{a} is not a palette colour")
            grid[y][x] = cmap[key]
    cells = [[tuple(grid[ty * 8 + y][tx * 8 + x] for y in range(8) for x in range(8))
              for tx in range(w // 8)] for ty in range(h // 8)]
    return w, h, cells


def _hflip(t: tuple[int, ...]) -> tuple[int, ...]:
    return tuple(t[y * 8 + (7 - x)] for y in range(8) for x in range(8))


def _keep_tiles() -> list[tuple[int, ...]]:
    rows = [ln for ln in KEEP_SRC.read_text().splitlines() if ln and not ln.startswith("#")]
    if len(rows) != 8 or any(len(r) != 8 * len(KEEP) for r in rows):
        raise SystemExit(f"{KEEP_SRC}: expected 8 rows of {8 * len(KEEP)} indices")
    return [tuple(int(rows[y][i * 8 + x]) for y in range(8) for x in range(8)) for i in range(len(KEEP))]


def build() -> dict[str, bytes]:
    sheet_tiles: dict[int, tuple[int, ...]] = dict(zip(KEEP, _keep_tiles()))
    seen: dict[tuple[int, ...], tuple[int, bool]] = {}
    layout: dict = {"schema_version": 2, "sheet_tiles": 64, "slot": 5, "char_base": 0x140,
                    "kept_tiles": {str(i): "sheet $24" for i in KEEP}, "props": []}
    tile_row: dict[int, int] = {}
    free = (i for i in range(64) if i not in KEEP)
    tile_type: dict[int, int] = {}
    objs: dict[str, bytes] = {}
    for name, src, row, words, ttype in PROPS:
        w, h, cells = _tiles(name, SRC / src, words)
        rows_out = []
        for cell_row in cells:
            out_row = []
            for t in cell_row:
                if not any(t):
                    out_row.append(None)
                    continue
                if t in seen:
                    idx, flip = seen[t]
                    if tile_row[idx] != row or tile_type[idx] != ttype:
                        raise SystemExit(f"{name}: tile shared across palette rows or tile types")
                    out_row.append({"tile": idx, "hflip": flip})
                    continue
                idx = next(free, None)
                if idx is None:
                    raise SystemExit("props need more than the free sheet tiles")
                sheet_tiles[idx] = t
                tile_row[idx] = row
                tile_type[idx] = ttype
                seen[t] = (idx, False)
                seen.setdefault(_hflip(t), (idx, True))
                out_row.append({"tile": idx, "hflip": False})
            rows_out.append(out_row)
        objs[name] = _obj_bin(rows_out, row)
        objs[f"{name}.grid"] = _grid_bin(rows_out, ttype)
        layout["props"].append({
            "name": name, "source": f"src/{src}",
            "source_sha256": hashlib.sha256((SRC / src).read_bytes()).hexdigest(),
            "width": w, "height": h, "palette_row": row, "cells": rows_out,
        })
    layout["tiles_used"] = len(sheet_tiles)
    layout["tile_palette_row"] = {str(i): r for i, r in sorted(tile_row.items())}
    grid = [[0] * sheet_codec.W for _ in range(sheet_codec.H)]
    for i, t in sheet_tiles.items():
        tx, ty = (i % 16) * 8, (i // 16) * 8
        for y in range(8):
            for x in range(8):
                grid[ty + y][tx + x] = t[y * 8 + x]
    sheet = sheet_codec.grid_to_sheet(grid)
    layout["sheet_sha256"] = hashlib.sha256(sheet).hexdigest()
    # Preview: each tile in its own row's colours.
    rgb = {2: [(0, 0, 0)] + [_c555(w) for w in ROW2], 5: [(0, 0, 0)] + [_c555(w) for w in ROW5_LO]}
    prev = Image.new("RGB", (sheet_codec.W, sheet_codec.H), (40, 36, 44))
    pp = prev.load()
    grey = [(0, 0, 0)] + [(32 * v, 32 * v, 32 * v) for v in range(1, 8)]
    for i, t in sheet_tiles.items():
        tx, ty = (i % 16) * 8, (i // 16) * 8
        for y in range(8):
            for x in range(8):
                v = t[y * 8 + x]
                if v:
                    pp[tx + x, ty + y] = rgb[tile_row[i]][v] if i in tile_row else grey[v]
    prev = prev.resize((sheet_codec.W * 4, sheet_codec.H * 4), Image.NEAREST)
    import io
    buf = io.BytesIO()
    prev.save(buf, format="PNG", optimize=False)
    kit = {
        "kit": "d1_giant_arena", "inventory_id": "N1G", "verdict": "routed",
        "note": ("D1 $5B Giant Helmet ChuChu arena (D1 v4): slot 5 loads the giant props sheet in place "
                 "of $24 (Minish Cap trick, decisions.org 2026-11-30 'B big props', 'Yes, pack v2'). "
                 "Swap loads only when BG sheets load (warp pad, hole, stairs, entrance): never give "
                 "$5B a plain door to a D1 room, or the wrong slot-5 sheet shows on one side. "
                 "GENERATED by Scripts/Generate/build_d1_giant_props.py."),
        "rooms": ["05B"], "base_blockset": "0x07", "stream_bank": "0x74",
        "room_sheets": [{
            "room": "05B", "slot": 5, "remap_from": "0x24", "copy_of": "0x24",
            "source": "../../../Data/graphics/d1_giant_props/sheet.txt",
            "decoded_sha256": layout["sheet_sha256"], "keep_tiles": list(KEEP),
        }],
    }
    return {
        "sheet.txt": sheet_codec.grid_to_text(grid).encode(),
        "sheet.bin": sheet,
        "layout.json": (json.dumps(layout, indent=1) + "\n").encode(),
        KIT_JSON.name: (json.dumps(kit, indent=1) + "\n").encode(),
        **{f"d1_giant_{n}.bin": b for n, b in objs.items()},
        "preview.png": buf.getvalue(),
    }


def _out_path(name: str) -> Path:
    if name == KIT_JSON.name:
        return KIT_JSON
    return OBJ_DIR / name if name.startswith("d1_giant_") else OUT / name


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="fail if outputs differ from a fresh build")
    ap.add_argument("--preview", type=Path, help="write a 4x sheet preview PNG here (outside the repo)")
    args = ap.parse_args()
    outs = build()
    preview = outs.pop("preview.png")
    if args.preview:
        args.preview.write_bytes(preview)
    stale = [n for n, data in outs.items()
             if (not _out_path(n).exists() or _out_path(n).read_bytes() != data)]
    if args.check:
        if stale:
            print("stale: " + ", ".join(stale), file=sys.stderr)
            return 1
        print("d1_giant_props: up to date")
        return 0
    for n, data in outs.items():
        _out_path(n).write_bytes(data)
    lay = json.loads(outs["layout.json"])
    print(json.dumps({"tiles_used": lay["tiles_used"], "sheet_sha256": lay["sheet_sha256"][:16]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
