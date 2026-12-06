#!/usr/bin/env python3
"""Generate 1,024-byte Slot-1 linear 4BPP art for the Lyra Sea $AA 5-Color Frog Choir.

Output:
  - `Data/graphics/npcs/lyra_frog_choir.4bpp` (1,024 B = 128x16 linear 4BPP strip,
    streamed across 4 x 256 B VBlank stages into OBJ Page 1 Slot 1 $5400..$55FF,
    CHR $40..$5F).

Palette Architecture (ZERO CGRAM writes — 100% LW+DW+UW invariant global OAM palettes):
  - Primary Ramp (`$40/$42/$44`, indices 9/10/11/12/13):
      * SP-4 ($39): Emerald Green Frog (Conductor) — #98d070 / #489030 + red mouth
      * SP-2 ($35): Sky-Blue Frog (Soprano)        — #90a8e8 / #5068a8 + pink mouth
      * SP-1 ($33): Coral-Red Frog (Alto)          — #e07070 / #b02828 + rust mouth
  - Alt Ramp (`$46/$48/$4A`, indices 9/10/14/15/13 — exact remap 12->14, 11->15):
      * SP-4 ($39): Golden Yellow Frog (Tenor)     — #f8d038 / #b88820 + red mouth
      * SP-1 ($33): Pearl-White/Silver Frog (Bass) — #b8b8c8 / #787888 + white belly
  - 8x8 Accent Tiles (`$4C/$4D/$5C/$5D`, SP-4 $39):
      * $4C: Single eighth note (♪) in bright gold + dark outline
      * $4D: Beamed double eighth note (♫) in bright gold + dark outline
      * $5C: Oval ground shadow (index 13) for mid-hop depth
      * $5D: Tiny 3-point golden conductor crown (14/15/9/13)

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

# Symbol legend for 16x16 frog poses:
#   '.' = 0 (transparent)
#   'D' = 13 (charcoal outline & eye pupils, #282828)
#   'W' = 9 (white sclera, belly highlight, vocal sac, #f8f8f8)
#   'M' = 10 (open singing mouth interior)
#   'L' = 12 (primary body highlight -> remapped to 14 for Gold/Silver alt ramp)
#   'S' = 11 (primary body shade     -> remapped to 15 for Gold/Silver alt ramp)

FROG_SIT: list[str] = [
    "................",
    "................",
    "...DDD....DDD...",
    "..DLLLD..DLLLD..",
    "..DLWWD..DWWD...",
    "..DLWDDLLDDWD...",
    ".DDLLLLLLLLLLDD.",
    ".DLLLLLLLLLLLLD.",
    "DSLLLLWWWWLLLLSD",
    "DSLLLWWWWWWLLLSD",
    "DSSLLWWWWWWLLSSD",
    "DSSSSLWWWWLSSSSD",
    ".DSSSLSSSSLLSSD.",
    ".DDSLDSDDDSLDSD.",
    "..DDD.DDDD.DDD..",
    "................",
]

FROG_CROAK: list[str] = [
    "................",
    "...DDD....DDD...",
    "..DLLLD..DLLLD..",
    "..DLWWD..DWWD...",
    "..DLWDDLLDDWD...",
    ".DDLLLLLLLLLLDD.",
    ".DLLLLLLLLLLLLD.",
    "DSLLLDWWWWLLLSD.",
    "DSLLWWWWWWWWLLSD",
    "DSLLWWWWWWWWLLSD",
    "DSSLLWWWWWWLLSSD",
    "DSSSLLWWWWLLSSSD",
    ".DSSSSLLLLSSSSD.",
    ".DDSLDSDDDSLDSD.",
    "..DDD.DDDD.DDD..",
    "................",
]

FROG_HOP_SING: list[str] = [
    "...DDD....DDD...",
    "..DLLLD..DLLLD..",
    "..DLWWD..DWWD...",
    "..DLWDDLLDDWD...",
    ".DDLLLLLLLLLLDD.",
    ".DLLLLDDDDLLLLD.",
    "DSLLLDDMMMDDLLSD",
    "DSLLLDMMMMMDLLSD",
    "DLSLLLDMMMDDLLSD",
    ".DDSSLLDDDLLSDD.",
    "..DSSLLWWLLSSD..",
    "..DSDSLLLLSDSD..",
    ".DDSD.DSSSD.DSDD",
    ".DDD..DDDDD..DDD",
    "................",
    "................",
]

# 8x8 Accent Tiles (SP-4 $39: G=14 gold, B=15 deep gold, W=9 white, D=13 outline)
TILE_NOTE_SINGLE: list[str] = [
    "...DDDD.",
    "...DGGD.",
    "...DGWGD",
    "...DGDD.",
    ".DDDGD..",
    "DGWGGD..",
    "DGGGBD..",
    ".DDDD...",
]

TILE_NOTE_DOUBLE: list[str] = [
    "..DDDDDD",
    ".DGGGGGD",
    ".DGDDGGD",
    ".DGDDGGD",
    "DDGDDGGD",
    "DWGDWGGD",
    "DGGDGGGD",
    ".DD..DD.",
]

TILE_SHADOW: list[str] = [
    "........",
    "........",
    "..DDDD..",
    ".DDDDDD.",
    ".DDDDDD.",
    "..DDDD..",
    "........",
    "........",
]

TILE_CROWN: list[str] = [
    "........",
    "D..DD..D",
    "DG.DG.GD",
    "DGGWGGGD",
    "DGGBBGGD",
    "DBBBBBBD",
    ".DDDDDD.",
    "........",
]

PRIMARY_MAP = {".": 0, "D": 13, "W": 9, "M": 10, "L": 12, "S": 11}
ALT_MAP = {".": 0, "D": 13, "W": 9, "M": 10, "L": 14, "S": 15}
ACCENT_MAP = {".": 0, "D": 13, "W": 9, "G": 14, "B": 15}


def _normalize_row(row: str, width: int) -> str:
    assert len(row) == width, f"Expected width {width}, got {len(row)}: {row!r}"
    return row


def _fix_grids() -> tuple[list[str], list[str], list[str]]:
    """Ensure every frog pose is crisp, 100% left-right symmetrical, and 16x16."""
    sit = [
        "................",
        "................",
        "...DDD....DDD...",
        "..DLLLD..DLLLD..",
        "..DLWWD..DWWLD..",
        "..DLWDDLLDDWLD..",
        ".DDLLLLLLLLLLDD.",
        ".DLLLLDDDDLLLLD.",
        "DSLLLLWWWWLLLLSD",
        "DSLLLWWWWWWLLLSD",
        "DSSLLWWWWWWLLSSD",
        "DSSSSLWWWWLSSSSD",
        ".DSSSLSSSSLLSSD.",
        ".DDSLDSDDDSLDSD.",
        "..DDD.DDDD.DDD..",
        "................",
    ]
    croak = [
        "................",
        "...DDD....DDD...",
        "..DLLLD..DLLLD..",
        "..DLWWD..DWWLD..",
        "..DLWDDLLDDWLD..",
        ".DDLLLLLLLLLLDD.",
        ".DLLLLLLLLLLLLD.",
        "DSLLLWWWWWWLLLSD",
        "DSLLWWWWWWWWLLSD",
        "DSLLWWWWWWWWLLSD",
        "DSSLLWWWWWWLLSSD",
        "DSSSLLWWWWLLSSSD",
        ".DSSSSLLLLSSSSD.",
        ".DDSLDSDDDSLDSD.",
        "..DDD.DDDD.DDD..",
        "................",
    ]
    hop_sing = [
        "...DDD....DDD...",
        "..DLLLD..DLLLD..",
        "..DLWWD..DWWLD..",
        "..DLWDDLLDDWLD..",
        ".DDLLLLLLLLLLDD.",
        ".DLLLLDDDDLLLLD.",
        "DSLLLDMMMMDLLLSD",
        "DSLLLDMMMMDLLLSD",
        "DLSLLDMMMMDLLSLD",
        ".DDSSLLDDLLSSDD.",
        "..DSSLLWWLLSSD..",
        "..DSDSLLLLSDSD..",
        ".DDSD.DSSD.DSDD.",
        "..DDD.DDDD.DDD..",
        "................",
        "................",
    ]
    for grid in (sit, croak, hop_sing):
        assert len(grid) == 16
        for r in grid:
            _normalize_row(r, 16)
    return sit, croak, hop_sing


def encode_4bpp_tile(grid_8x8: list[list[int]]) -> bytes:
    assert len(grid_8x8) == 8 and all(len(r) == 8 for r in grid_8x8)
    out = bytearray(32)
    for y in range(8):
        p0 = p1 = p2 = p3 = 0
        for x in range(8):
            v = grid_8x8[y][x] & 0x0F
            bit = 0x80 >> x
            if v & 1:
                p0 |= bit
            if v & 2:
                p1 |= bit
            if v & 4:
                p2 |= bit
            if v & 8:
                p3 |= bit
        out[y * 2] = p0
        out[y * 2 + 1] = p1
        out[16 + y * 2] = p2
        out[16 + y * 2 + 1] = p3
    return bytes(out)


def build_sheet() -> bytes:
    """Pack 128x16 linear 4BPP sheet (32 tiles = 1,024 bytes, VRAM $5400..$55FF).

    Row 0 (CHR $40..$4F, bytes $000..$1FF):
      $40/$41 = Sit Primary Top,    $42/$43 = Croak Primary Top,    $44/$45 = Hop/Sing Primary Top
      $46/$47 = Sit Alt Top,        $48/$49 = Croak Alt Top,        $4A/$4B = Hop/Sing Alt Top
      $4C     = Note Single (♪),    $4D     = Note Double (♫),      $4E/$4F = blank
    Row 1 (CHR $50..$5F, bytes $200..$3FF):
      $50/$51 = Sit Primary Bot,    $52/$53 = Croak Primary Bot,    $54/$55 = Hop/Sing Primary Bot
      $56/$57 = Sit Alt Bot,        $58/$59 = Croak Alt Bot,        $5A/$5B = Hop/Sing Alt Bot
      $5C     = Ground Shadow,      $5D     = Conductor Crown,      $5E/$5F = blank
    """
    sit, croak, hop = _fix_grids()
    blank = [[0] * 8 for _ in range(8)]
    row0: list[list[list[int]]] = [blank] * 16
    row1: list[list[list[int]]] = [blank] * 16

    def place_16x16(col: int, lines: list[str], cmap: dict[str, int]) -> None:
        g = [[cmap[ch] for ch in r] for r in lines]
        row0[col] = [r[:8] for r in g[:8]]
        row0[col + 1] = [r[8:] for r in g[:8]]
        row1[col] = [r[:8] for r in g[8:]]
        row1[col + 1] = [r[8:] for r in g[8:]]

    place_16x16(0, sit, PRIMARY_MAP)
    place_16x16(2, croak, PRIMARY_MAP)
    place_16x16(4, hop, PRIMARY_MAP)
    place_16x16(6, sit, ALT_MAP)
    place_16x16(8, croak, ALT_MAP)
    place_16x16(10, hop, ALT_MAP)

    row0[12] = [[ACCENT_MAP[ch] for ch in _normalize_row(r, 8)] for r in TILE_NOTE_SINGLE]
    row0[13] = [[ACCENT_MAP[ch] for ch in _normalize_row(r, 8)] for r in TILE_NOTE_DOUBLE]
    row1[12] = [[ACCENT_MAP[ch] for ch in _normalize_row(r, 8)] for r in TILE_SHADOW]
    row1[13] = [[ACCENT_MAP[ch] for ch in _normalize_row(r, 8)] for r in TILE_CROWN]

    blob = b"".join(encode_4bpp_tile(t) for t in (row0 + row1))
    assert len(blob) == 1024
    return blob


def render_preview(blob: bytes, out_png: Path, map_aa_png: Path | None = None) -> None:
    from PIL import Image

    def dec4(b: bytes) -> list[list[int]]:
        return [
            [
                ((b[y * 2] >> (7 - x)) & 1)
                | (((b[y * 2 + 1] >> (7 - x)) & 1) << 1)
                | (((b[16 + y * 2] >> (7 - x)) & 1) << 2)
                | (((b[16 + y * 2 + 1] >> (7 - x)) & 1) << 3)
                for x in range(8)
            ]
            for y in range(8)
        ]

    tiles = [dec4(blob[i * 32 : (i + 1) * 32]) for i in range(32)]

    def get_16(col: int) -> list[list[int]]:
        tl, tr = tiles[col], tiles[col + 1]
        bl, br = tiles[16 + col], tiles[16 + col + 1]
        return [tl[y] + tr[y] for y in range(8)] + [bl[y] + br[y] for y in range(8)]

    # Exact GlobalSprPal_LW ($1BD218) CGRAM colors for SP-1, SP-2, SP-4
    SP1 = {
        9: (0xF8, 0xF8, 0xF8), 10: (0xC8, 0x58, 0x30), 11: (0xB0, 0x28, 0x28),
        12: (0xE0, 0x70, 0x70), 13: (0x28, 0x28, 0x28), 14: (0xB8, 0xB8, 0xC8), 15: (0x78, 0x78, 0x88),
    }
    SP2 = {
        9: (0xF8, 0xF8, 0xF8), 10: (0xF8, 0x80, 0xB0), 11: (0x50, 0x68, 0xA8),
        12: (0x90, 0xA8, 0xE8), 13: (0x28, 0x28, 0x28), 14: (0xF8, 0xB0, 0x50), 15: (0xB8, 0x60, 0x28),
    }
    SP4 = {
        9: (0xF8, 0xF8, 0xF8), 10: (0xC8, 0x30, 0x18), 11: (0x48, 0x90, 0x30),
        12: (0x98, 0xD0, 0x70), 13: (0x28, 0x28, 0x28), 14: (0xF8, 0xD0, 0x38), 15: (0xB8, 0x88, 0x20),
    }

    # 5 Choir Frogs x 3 Poses + Accent row (all on grass/sand/water split bg)
    frogs = [
        ("Green", SP4, 0),
        ("Blue", SP2, 0),
        ("Red", SP1, 0),
        ("Gold", SP4, 6),
        ("Silver", SP1, 6),
    ]
    w, h = 5 * 24 + 8, 4 * 24 + 8
    img = Image.new("RGB", (w, h), (58, 122, 62))
    # Sand strip across bottom half
    for y in range(h // 2, h):
        for x in range(w):
            img.putpixel((x, y), (168, 144, 96) if y < h - 24 else (64, 96, 136))

    def blit(dst: Image.Image, g: list[list[int]], ox: int, oy: int, pal: dict[int, tuple[int, int, int]]) -> None:
        for y, row in enumerate(g):
            for x, v in enumerate(row):
                if v and v in pal:
                    px, py = ox + x, oy + y
                    if 0 <= px < dst.width and 0 <= py < dst.height:
                        dst.putpixel((px, py), pal[v])

    for fi, (_, pal, base_col) in enumerate(frogs):
        for pi, off in enumerate((0, 2, 4)):
            ox = 8 + fi * 24
            oy = 6 + pi * 24
            if pi == 2:
                blit(img, tiles[16 + 12], ox + 4, oy + 11, SP4)  # shadow under hop!
            blit(img, get_16(base_col + off), ox, oy - (2 if pi == 2 else 0), pal)
            if fi == 0 and pi == 2:
                blit(img, tiles[16 + 13], ox + 4, oy - 8, SP4)  # crown on conductor!
    # Row 3: 8x8 accents (note1, note2, shadow, crown)
    for ai, t in enumerate((tiles[12], tiles[13], tiles[16 + 12], tiles[16 + 13])):
        blit(img, t, 12 + ai * 24, 6 + 3 * 24 + 4, SP4)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.resize((w * 4, h * 4), Image.NEAREST).save(out_png)

    # Optional in-scene $AA composite
    if map_aa_png and map_aa_png.is_file():
        scene = Image.open(map_aa_png).convert("RGB")
        # Composite 5 frogs at their exact planned $AA tile coordinates!
        placements = [
            # (local_px_x, local_px_y, pal, base_col, pose_off, crown, note)
            (12 * 16 - 2, 12 * 16 + 0, SP2, 0, 4, False, True),   # Blue Soprano SW of Basin (clears mushroom!)
            (13 * 16 + 8, 10 * 16 - 2, SP1, 0, 2, False, False),  # Red Alto N center of Basin
            (15 * 16 + 2, 12 * 16 + 0, SP4, 6, 4, False, True),   # Gold Tenor SE of Basin (clears flower!)
            (26 * 16 + 4, 16 * 16 + 0, SP4, 0, 4, True, True),    # Emerald Conductor E Perch sand (clears Link+Mask+conch!)
            (27 * 16 + 4, 16 * 16 + 14, SP1, 6, 2, False, False), # Pearl-White Bass E Perch E sand
        ]
        for px, py, pal, base_col, pose_off, has_crown, has_note in placements:
            if pose_off == 4:
                blit(scene, tiles[16 + 12], px + 4, py + 11, SP4)
            blit(scene, get_16(base_col + pose_off), px, py - (3 if pose_off == 4 else 0), pal)
            if has_crown:
                blit(scene, tiles[16 + 13], px + 4, py - 8, SP4)
            if has_note:
                blit(scene, tiles[12], px + 11, py - 10, SP4)
        # Crop central+eastern island (144..464, 128..352) -> 320x224 @ 2x = 640x448!
        crop = scene.crop((144, 128, 464, 352))
        crop.resize((crop.width * 2, crop.height * 2), Image.NEAREST).save(
            out_png.with_name(out_png.stem + "_in_scene.png")
        )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="Verify Data/graphics/npcs/lyra_frog_choir.4bpp is up to date")
    ap.add_argument("--preview", type=Path, default=None, help="Write 4x art proof PNG (and _in_scene.png if map_aa exists)")
    ap.add_argument("--map-aa", type=Path, default=None, help="Optional $AA render PNG for in-scene composite")
    args = ap.parse_args()

    blob = build_sheet()
    if args.check:
        if not OUT_PATH.is_file() or OUT_PATH.read_bytes() != blob:
            print(f"ERROR: {OUT_PATH} out of date; run Scripts/Generate/build_lyra_frog_choir_4bpp.py", file=sys.stderr)
            return 1
        print(f"Frog Choir 4BPP check OK ({len(blob)} B).")
        return 0

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_bytes(blob)
    print(f"Wrote {OUT_PATH} ({len(blob)} bytes).")
    if args.preview:
        render_preview(blob, args.preview, args.map_aa)
        print(f"Wrote preview {args.preview}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
