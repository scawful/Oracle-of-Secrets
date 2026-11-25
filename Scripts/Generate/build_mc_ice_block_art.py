#!/usr/bin/env python3
"""Deterministic Yaze-Editable 4BPP Forge for the Minish Cap Temple of Droplets Ice Block.

Extracts the literal 16x24 translucent pushable ice cube donor from:
  ReferenceLibrary/.../_MC Style/minish_dungeon_04.png (x=384..399, y=40..63)

Maps all 7 tonal steps to Oracle's Universal OAM SP2 palette ($1BD236, attr $25):
  0: transparent      (.)
  1: #FFFFFF          (W) - frosted top rim & bottom highlight
  6: #8BD5FF          (S) - luminous sky-ice top & specular streaks
 12: #94ACEE          (L) - pale translucent ice inner sheen
  7: #7B94FF          (B) - crisp periwinkle edge frame
 11: #526AAC          (M) - slate-cobalt front bevel border
  2: #4A52D5          (D) - deep sapphire front face
  8: #000000          (K) - 1px base contact line

Outputs:
  - Data/graphics/sprites/mc_ice_block.4bpp (192 B = 6 row-major 4BPP tiles:
      +$00 TL ($E8), +$20 TR ($E9), +$40 ML ($F8), +$60 MR ($F9),
      +$80 BL ($E0), +$A0 BR ($F0))
  - Data/graphics/editable/mc_ice_block/mc_ice_block_editable.png (128x32 + 8px strip)
  - Data/graphics/editable/mc_ice_block/mc_ice_block_yaze_4bpp.bin (2,048 B page)
  - Data/graphics/editable/mc_ice_block/mc_ice_block_yaze_palette.pal (32 B BGR555)

Usage:
  python3 Scripts/Generate/build_mc_ice_block_art.py
  python3 Scripts/Generate/build_mc_ice_block_art.py --from-donor
  python3 Scripts/Generate/build_mc_ice_block_art.py --from-png
  python3 Scripts/Generate/build_mc_ice_block_art.py --check
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import yaze_4bpp_kit as kit  # noqa: E402

ASSET_ID = "mc_ice_block"
COMPILED_BYTES = 192
SHEET_WIDTH = 128
SHEET_HEIGHT = 32
ALLOWED_INDICES = (0, 1, 2, 6, 7, 8, 11, 12)
PALETTE_KEY = "lw_sp2_universal"

OUT_4BPP = ROOT / "Data/graphics/sprites/mc_ice_block.4bpp"
OUT_PNG = ROOT / "Data/graphics/editable/mc_ice_block/mc_ice_block_editable.png"
OUT_BIN = ROOT / "Data/graphics/editable/mc_ice_block/mc_ice_block_yaze_4bpp.bin"
OUT_PAL = ROOT / "Data/graphics/editable/mc_ice_block/mc_ice_block_yaze_palette.pal"

MC_DONOR_PNG = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/SePH Folder/"
    "Christmas_Present_2/_MC Style/minish_dungeon_04.png"
)

BLOCK_SPEC = kit.BlockSpec(
    name="ice_block_16x24",
    src_offset=0,
    sheet_x=0,
    sheet_y=0,
    width=16,
    height=24,
    palette="primary",
    allowed_indices=ALLOWED_INDICES,
)

# Exact 16x24 index legend matching Universal OAM SP2 ($1BD236)
LEGEND_TO_INDEX: dict[str, int] = {
    ".": 0,   # transparent
    "W": 1,   # #FFFFFF
    "D": 2,   # #4A52D5
    "S": 6,   # #8BD5FF
    "B": 7,   # #7B94FF
    "K": 8,   # #000000
    "M": 11,  # #526AAC
    "L": 12,  # #94ACEE
}

DONOR_RGB_TO_LEGEND: dict[tuple[int, int, int], str] = {
    (255, 0, 255): ".",
    (248, 248, 248): "W",
    (184, 216, 248): "S",
    (112, 152, 240): "L",
    (96, 136, 232): "B",
    (64, 80, 184): "M",
    (56, 72, 152): "D",
    (0, 0, 0): "K",
}

# Literal 16x24 Minish Cap Temple of Droplets pushable ice cube
BUILTIN_ROWS: tuple[str, ...] = (
    "................",
    "BBBBBBBBBBBBBBBB",
    "BWWWWWWWWWWWWWWB",
    "BWWWSSSLLSSSSSWB",
    "BWWSSLBBBBLLSSWB",
    "BWSSLBBBBBBLLSWB",
    "BWSSBBBBBBBLLSWB",
    "BWSSBBBBLBLSLSWB",
    "BWSSLBBSBLSLSWWB",
    "BWSSSSSLLSLSWWWB",
    "BWSSSWSSSSSWWSWB",
    "BWSSWSSWSSWWSWWB",
    "BWWWSSWSWWWSWWWB",
    "BWWWWWWWWWWWWWWB",
    "MSSSSSSLLLLLLLSM",
    "MSSSLLBMDDLLLLSM",
    "MSSLLBDDDLLLBLSM",
    "MSSLBDDDLBMDBLSM",
    "DSLBDDDBDDDMBSSD",
    "DSBDDDBDDDMBSLSD",
    "DSMMMBMDDDBLBLSD",
    "DSLBBBBBBLLBBLSD",
    "DSSLLLLLLLLLSSSD",
    "KKKKKKKKKKKKKKKK",
)


def rows_to_grid(rows: tuple[str, ...] = BUILTIN_ROWS) -> kit.Grid:
    if len(rows) != 24 or any(len(r) != 16 for r in rows):
        raise ValueError("Ice block grid must be 16x24")
    grid = kit.new_grid(SHEET_WIDTH, SHEET_HEIGHT, 0)
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch not in LEGEND_TO_INDEX:
                raise ValueError(f"Unknown legend char {ch!r} at ({x},{y})")
            grid[y][x] = LEGEND_TO_INDEX[ch]
    return grid


def extract_donor_rows(donor_path: Path = MC_DONOR_PNG) -> tuple[str, ...]:
    from PIL import Image

    im = Image.open(donor_path).convert("RGB")
    rows: list[str] = []
    for y in range(40, 64):
        chars: list[str] = []
        for x in range(384, 400):
            rgb = im.getpixel((x, y))
            if rgb not in DONOR_RGB_TO_LEGEND:
                raise ValueError(f"Unexpected donor RGB {rgb} at ({x},{y}) in {donor_path}")
            chars.append(DONOR_RGB_TO_LEGEND[rgb])
        rows.append("".join(chars))
    return tuple(rows)


def _strip_palette() -> list[kit.Rgb]:
    words = kit.BUILTIN_PALETTES_BGR555[PALETTE_KEY]
    preferred = set(ALLOWED_INDICES) - {0}
    return kit.make_unique_strip_palette(words, preferred_indices=preferred)


def encode_compiled(grid: kit.Grid) -> bytes:
    return kit.sheet_to_compiled_4bpp(
        grid,
        [BLOCK_SPEC],
        compiled_bytes=COMPILED_BYTES,
        allowed_indices=ALLOWED_INDICES,
        strict_gutters=True,
    )


def write_outputs(grid: kit.Grid) -> bytes:
    compiled = encode_compiled(grid)
    OUT_4BPP.parent.mkdir(parents=True, exist_ok=True)
    OUT_4BPP.write_bytes(compiled)

    OUT_PNG.parent.mkdir(parents=True, exist_ok=True)
    kit.save_editable_png(grid, OUT_PNG, _strip_palette(), include_strip=True)
    OUT_BIN.write_bytes(kit.encode_yaze_4bpp_sheet(grid))
    OUT_PAL.write_bytes(kit.encode_bgr555_pal(kit.BUILTIN_PALETTES_BGR555[PALETTE_KEY]))
    return compiled


def check_outputs(grid: kit.Grid) -> int:
    expected_compiled = encode_compiled(grid)
    expected_bin = kit.encode_yaze_4bpp_sheet(grid)
    expected_pal = kit.encode_bgr555_pal(kit.BUILTIN_PALETTES_BGR555[PALETTE_KEY])

    errors: list[str] = []
    if not OUT_4BPP.is_file() or OUT_4BPP.read_bytes() != expected_compiled:
        errors.append(f"stale or missing {OUT_4BPP}")
    if not OUT_BIN.is_file() or OUT_BIN.read_bytes() != expected_bin:
        errors.append(f"stale or missing {OUT_BIN}")
    if not OUT_PAL.is_file() or OUT_PAL.read_bytes() != expected_pal:
        errors.append(f"stale or missing {OUT_PAL}")
    if not OUT_PNG.is_file():
        errors.append(f"missing {OUT_PNG}")
    else:
        decoded_png = kit.decode_editable_png(OUT_PNG, SHEET_HEIGHT, fallback_palette_rgb=_strip_palette())
        if decoded_png != grid:
            errors.append(f"stale {OUT_PNG} pixel content")

    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    print(f"OK: {ASSET_ID} ({len(expected_compiled)} B compiled, {len(expected_bin)} B yaze sheet)")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--from-donor", action="store_true", help="Re-extract literal pixels from Minish Cap donor PNG")
    mode.add_argument("--from-png", action="store_true", help="Import edits from Yaze editable PNG")
    ap.add_argument("--check", action="store_true", help="Verify all generated artifacts match deterministically")
    args = ap.parse_args(argv)

    if args.from_donor:
        rows = extract_donor_rows()
        if rows != BUILTIN_ROWS:
            raise AssertionError("Donor PNG rows diverged from embedded BUILTIN_ROWS")
        grid = rows_to_grid(rows)
    elif args.from_png:
        grid = kit.decode_editable_png(OUT_PNG, SHEET_HEIGHT, fallback_palette_rgb=_strip_palette())
    else:
        grid = rows_to_grid(BUILTIN_ROWS)

    if args.check:
        return check_outputs(grid)

    compiled = write_outputs(grid)
    print(f"Wrote {OUT_4BPP} ({len(compiled)} B) and Yaze editable assets under {OUT_PNG.parent}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
