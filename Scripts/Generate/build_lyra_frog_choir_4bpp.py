#!/usr/bin/env python3
"""Generate 2,048-byte Slot-1 linear 4BPP art for the Lyra Sea $AA 5-Color Frog Choir.

Sourced 1:1 from scawful's set-aside Majora's Mask Frog Choir sprites in:
  - `Sprites/Project Files/majoras_mask_npcs.xcf` (Layer 4 `Pasted Layer`)
  - `/Users/scawful/Documents/Zelda/Graphics/MM.png` (identical pixel-for-pixel)

Output:
  - `Data/graphics/npcs/lyra_frog_choir.4bpp` (2,048 B = 128x32 linear 4BPP sheet,
    streamed across 8 x 256 B VBlank stages into OBJ Page 1 Slot 1 $5400..$57FF,
    CHR $40..$7F).

Sheet Layout (128x32 = 16 x 16x16 blocks; Row 0 = Sit, Row 1 = Croak/Sing +$20):
  - Col 0 ($40 / $60, SP-6 $3D): Grey/White Frog     (100% exact MM.png BGR555)
  - Col 1 ($42 / $62, SP-6 $3D): Yellow/Gold Frog    (exact MM.png BGR555)
  - Col 2 ($44 / $64, SP-1 $33): Red Frog            (invariant Global LW SP-1)
  - Col 3 ($46 / $66, SP-6 $3D): Teal/Cyan-Green Frog(100% exact MM.png BGR555)
  - Col 4 ($48 / $68, SP-6 $3D): Purple/Magenta Frog (100% exact MM.png BGR555)
  - Col 5 ($4A..$5B,  SP-6 $3D): 8x8 Accent Tiles:
      * $4A: Single eighth note (♪) in MM gold + #282828 outline
      * $4B: Beamed double eighth note (♫) in MM gold + #282828 outline
      * $5A: Compact oval hop ground shadow (C1 #282828)
      * $5B: Spare sparkle accent
  - Cols 6..7 ($4C/$4E/$6C/$6E): Spare artist blocks.

Palette Architecture:
  - Dedicated 15-color Day/Night-synced SP-6 (`PALB_SPR6A+2` / `PAL_SPR6A+2`,
    OAM attr `$3D`) loaded via `LoadDayNightPaletteEffect` on `$AA` (zero CGRAM
    conflict: `$AA` only places Raven $00, Crab $58, and Docked KoRL $C6, none
    of which use SP-6).
  - Red Frog uses invariant Global LW `SP-1` (OAM attr `$33`), giving all 5
    canonical MM Frog Choir hues simultaneously with 100% silhouette fidelity.

Usage:
  python3 Scripts/Generate/build_lyra_frog_choir_4bpp.py
  python3 Scripts/Generate/build_lyra_frog_choir_4bpp.py --check
  python3 Scripts/Generate/build_lyra_frog_choir_4bpp.py --preview /path/to/out.png
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT_PATH = ROOT / "Data/graphics/npcs/lyra_frog_choir.4bpp"
SHEET_W = 128
SHEET_H = 32
EXPECTED_BYTES = 2048

# Exact 15-color BGR555 SP-6 palette (C1..C15) sourced from MM.png Frog Choir union.
# Must match `FrogChoir_PaletteTable` in `Overworld/lyra_sea_quests.asm` word-for-word.
SP6_PALETTE_WORDS: tuple[int, ...] = (
    0x0000,  # C0 : transparent
    0x14A5,  # C1 : #282828 MM outline / eye pupils / hop shadow
    0x7FFF,  # C2 : #F8F8F8 MM square white eyes / note glint
    0x42DB,  # C3 : #D8B080 MM tan throat / chin
    0x150E,  # C4 : #704028 MM brown belly (+ Gold dark #784828 within 1 LSB)
    0x29A5,  # C5 : #286850 MM Teal dark
    0x4ACA,  # C6 : #50B090 MM Teal mid
    0x67B4,  # C7 : #A0E8C8 MM Teal light
    0x40B0,  # C8 : #802880 MM Purple/Magenta dark
    0x6CBB,  # C9 : #D828D8 MM Purple/Magenta mid
    0x7D7F,  # C10: #F858F8 MM Purple/Magenta light
    0x254B,  # C11: #585048 MM Grey/White dark
    0x35CF,  # C12: #787068 MM Grey/White mid
    0x4E95,  # C13: #A8A098 MM Grey/White light
    0x1639,  # C14: #C88828 MM Yellow/Gold mid (+ note shade)
    0x171E,  # C15: #F0C028 MM Yellow/Gold light (+ note highlight)
)

# Preview RGB reference for invariant Global LW SP-1 ($1BD218 row 0) used by Red Frog.
SP1_PREVIEW_RGB: dict[int, tuple[int, int, int]] = {
    1:  (0xF8, 0xF8, 0xF8),  # white eyes
    2:  (0xC8, 0x30, 0x10),  # rich red mid
    5:  (0x28, 0x28, 0x28),  # charcoal outline & pupils
    7:  (0xF8, 0x70, 0x30),  # vermilion-red highlight
    10: (0xC8, 0x58, 0x30),  # warm brown-rust belly
    11: (0xB0, 0x28, 0x28),  # crimson dark
    12: (0xE0, 0x70, 0x70),  # warm coral-tan throat
}

# Literal 1:1 14x12 Majora's Mask Frog Choir pixel matrix (identical across all 5 frogs
# in `Sprites/Project Files/majoras_mask_npcs.xcf` Layer 4 and `MM.png`), bottom-aligned
# and horizontally centered in a 16x16 OAM block (x=1..14, y=4..15).
# Roles: '.'=trans, 'K'=outline, 'W'=eye white, 'T'=tan throat, 'B'=brown belly,
#        '1'=skin dark, '2'=skin mid, '3'=skin light.
MM_FROG_SIT: tuple[str, ...] = (
    "................",
    "................",
    "................",
    "................",
    "....111..111....",
    "...1WWW11WWW1...",
    "...1WKW11WKW1...",
    "...1WWW22WWW1...",
    "...K12333321K...",
    "...K23322332K...",
    "..12K111111K21..",
    "..111KTTTTK111..",
    "..K1K1KBBK1K1K..",
    "..KKK2KBBK2KKK..",
    ".K11K22KK22K11K.",
    "..KK.KK..KK.KK..",
)

# Faithful MM.png croak/sing micro-frame: exact MM.png head/eyes/arms/feet, lifting the
# head 1px while opening a crisp dark singing mouth above the puffed tan vocal sac.
MM_FROG_CROAK: tuple[str, ...] = (
    "................",
    "................",
    "................",
    "....111..111....",
    "...1WWW11WWW1...",
    "...1WKW11WKW1...",
    "...1WWW22WWW1...",
    "...K12333321K...",
    "...K23322332K...",
    "..12K1KKKK1K21..",
    "..111KTTTTK111..",
    "..11KTTTTTTK11..",
    "..K1K1KBBK1K1K..",
    "..KKK2KBBK2KKK..",
    ".K11K22KK22K11K.",
    "..KK.KK..KK.KK..",
)

# Role -> 4BPP palette index mapping for each of the 5 canonical MM.png frogs.
FROG_ROLE_MAPS: tuple[tuple[str, str, dict[str, int]], ...] = (
    # Col 0 ($40 / $60): Grey/White (SP-6)
    ("Grey/White", "SP-6", {".": 0, "K": 1, "W": 2, "T": 3, "B": 4, "1": 11, "2": 12, "3": 13}),
    # Col 1 ($42 / $62): Yellow/Gold (SP-6)
    ("Yellow/Gold", "SP-6", {".": 0, "K": 1, "W": 2, "T": 3, "B": 4, "1": 4, "2": 14, "3": 15}),
    # Col 2 ($44 / $64): Red (invariant Global LW SP-1)
    ("Red", "SP-1", {".": 0, "K": 5, "W": 1, "T": 12, "B": 10, "1": 11, "2": 2, "3": 7}),
    # Col 3 ($46 / $66): Teal/Cyan-Green (SP-6)
    ("Teal/Cyan", "SP-6", {".": 0, "K": 1, "W": 2, "T": 3, "B": 4, "1": 5, "2": 6, "3": 7}),
    # Col 4 ($48 / $68): Purple/Magenta (SP-6)
    ("Purple/Mag", "SP-6", {".": 0, "K": 1, "W": 2, "T": 3, "B": 4, "1": 8, "2": 9, "3": 10}),
)

# 8x8 Accent Tiles (SP-6 $3D: K=1 outline, W=2 white glint, G=15 bright gold, B=14 deep gold)
ACCENT_MAP: dict[str, int] = {".": 0, "K": 1, "W": 2, "G": 15, "B": 14}

TILE_NOTE_SINGLE: tuple[str, ...] = (
    "...KKKK.",
    "...KGGK.",
    "...KGWKK",
    "...KGKK.",
    ".KKKGK..",
    "KGWGGK..",
    "KGGGBK..",
    ".KKKK...",
)

TILE_NOTE_DOUBLE: tuple[str, ...] = (
    "..KKKKKK",
    ".KGGGGGK",
    ".KGKKGGK",
    ".KGKKGGK",
    "KKGKKGGK",
    "KWGKWGGK",
    "KGGKGGBK",
    ".KK..KK.",
)

TILE_SHADOW: tuple[str, ...] = (
    "........",
    "........",
    "..KKKK..",
    ".KKKKKK.",
    "KKKKKKKK",
    ".KKKKKK.",
    "..KKKK..",
    "........",
)

TILE_SPARKLE: tuple[str, ...] = (
    "...KW...",
    "...WW...",
    "..KGGK..",
    "KWGWWGWK",
    "..KGGK..",
    "...WW...",
    "...WK...",
    "........",
)


def bgr555_to_rgb(w: int) -> tuple[int, int, int]:
    return (((w) & 0x1F) << 3, ((w >> 5) & 0x1F) << 3, ((w >> 10) & 0x1F) << 3)


def map_grid(rows: tuple[str, ...], cmap: dict[str, int], w: int, h: int) -> list[list[int]]:
    if len(rows) != h:
        raise ValueError(f"Expected {h} rows, got {len(rows)}")
    out: list[list[int]] = []
    for y, line in enumerate(rows):
        if len(line) != w:
            raise ValueError(f"Row {y}: expected {w} cols, got {len(line)}")
        out.append([cmap[ch] for ch in line])
    return out


def encode_tile_4bpp(grid: list[list[int]], ox: int, oy: int) -> bytes:
    """Encode one 8x8 tile at (ox, oy) to 32-byte SNES 4BPP planar format."""
    buf = bytearray(32)
    for r in range(8):
        b0 = b1 = b2 = b3 = 0
        row = grid[oy + r]
        for c in range(8):
            px = row[ox + c] & 0x0F
            bit = 7 - c
            if px & 1:
                b0 |= 1 << bit
            if px & 2:
                b1 |= 1 << bit
            if px & 4:
                b2 |= 1 << bit
            if px & 8:
                b3 |= 1 << bit
        buf[r * 2] = b0
        buf[r * 2 + 1] = b1
        buf[16 + r * 2] = b2
        buf[16 + r * 2 + 1] = b3
    return bytes(buf)


def build_sheet_grid() -> list[list[int]]:
    canvas = [[0] * SHEET_W for _ in range(SHEET_H)]

    def blit(src: list[list[int]], dx: int, dy: int) -> None:
        for y, row in enumerate(src):
            for x, val in enumerate(row):
                canvas[dy + y][dx + x] = val

    for idx, (_name, _pal, rmap) in enumerate(FROG_ROLE_MAPS):
        blit(map_grid(MM_FROG_SIT, rmap, 16, 16), idx * 16, 0)
        blit(map_grid(MM_FROG_CROAK, rmap, 16, 16), idx * 16, 16)

    # Col 5 (x=80..95, y=0..15): 8x8 accents ($4A, $4B, $5A, $5B)
    blit(map_grid(TILE_NOTE_SINGLE, ACCENT_MAP, 8, 8), 80, 0)
    blit(map_grid(TILE_NOTE_DOUBLE, ACCENT_MAP, 8, 8), 88, 0)
    blit(map_grid(TILE_SHADOW, ACCENT_MAP, 8, 8), 80, 8)
    blit(map_grid(TILE_SPARKLE, ACCENT_MAP, 8, 8), 88, 8)
    return canvas


def build_sheet_bytes() -> bytes:
    grid = build_sheet_grid()
    out = bytearray()
    for ty in range(SHEET_H // 8):
        for tx in range(SHEET_W // 8):
            out.extend(encode_tile_4bpp(grid, tx * 8, ty * 8))
    if len(out) != EXPECTED_BYTES:
        raise RuntimeError(f"Expected {EXPECTED_BYTES} bytes, got {len(out)}")
    return bytes(out)


def render_preview(out_png: Path, scale: int = 6) -> None:
    from PIL import Image

    grid = build_sheet_grid()
    sp6_rgb = {i: bgr555_to_rgb(w) for i, w in enumerate(SP6_PALETTE_WORDS)}

    # Draw 6 columns (5 frogs + accents) x 2 rows (Sit + Croak/Sing) on grassy $AA-like backdrop
    w = 96
    h = 32
    img = Image.new("RGBA", (w, h), (72, 136, 72, 255))
    px = img.load()
    for y in range(h):
        for x in range(w):
            v = grid[y][x]
            if v == 0:
                continue
            col = x // 16
            if col == 2:
                r, g, b = SP1_PREVIEW_RGB[v]
            else:
                r, g, b = sp6_rgb[v]
            px[x, y] = (r, g, b, 255)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.resize((w * scale, h * scale), Image.NEAREST).save(out_png)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="Verify committed 4BPP matches generator")
    ap.add_argument("--preview", type=Path, help="Render Nx preview PNG of all 5 MM frogs + accents")
    ap.add_argument("--scale", type=int, default=6, help="Preview upscale factor (default 6)")
    args = ap.parse_args()

    data = build_sheet_bytes()
    if args.preview:
        render_preview(args.preview, scale=args.scale)
        print(f"PREVIEW {args.preview}")
    if args.check:
        if not OUT_PATH.exists():
            print(f"MISSING: {OUT_PATH}", file=sys.stderr)
            return 1
        cur = OUT_PATH.read_bytes()
        if cur != data:
            print(f"DRIFT: {OUT_PATH} ({len(cur)} B) != generated ({len(data)} B)", file=sys.stderr)
            return 1
        print(f"OK: {OUT_PATH} ({len(data)} B) matches 1:1 MM.png Frog Choir generator")
        return 0

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_bytes(data)
    print(f"WROTE {OUT_PATH} ({len(data)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
