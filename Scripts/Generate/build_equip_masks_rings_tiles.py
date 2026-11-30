#!/usr/bin/env python3
"""Deterministic 2bpp tile builder for Equipment 3x3 Masks (#7-#9) + 9 Unique-Corner Ring Crests.

Generates Data/graphics/items/equip_masks_rings.2bpp (17 tiles x 16 B = 272 B)
for the optional `equip_masks_rings_tiles` block in Data/graphics/menu_icons.json:
  - Stalfos Mask (4t, Pal 2 Warm Ivory; AHE $066/$067/$076/$077): $01C, $028, $02D, $030
  - Frog Mask (2t H-flip, Pal 7; original cute orig_frog):        $048, $050
  - Fierce Deity Mask (2t H-flip, Pal 3; bigger 14px Thunder Wool shape): $056, $061
  - 9 Unique Top-Left-Corner Ring Crests (1t each on shared $049/$04A band):
      1. Power (Sword)         $09C   2. Armor (Shield)    $0BF   3. Heart (Heart)    $0CF
      4. Light (Star)          $0D7   5. Blast (Bomb)      $129   6. Steadfast (Anch) $12A
      7. Mana (Magic Drop)     $148   8. Charge (Bolt)     $16E   9. Whisp (Ward)     $16F

Encoding matches SNES BG3 Menu_Palette (Menu/menu.asm):
  '1' -> color index 1 (primary)
  '2' -> color index 2 (highlight/white)
  '.' -> color index 3 (opaque black $0000)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from planar_source import publish_artwork

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO_ROOT / "Data/graphics/items/equip_masks_rings.2bpp"


def encode_2bpp_8x8(rows: list[str]) -> bytes:
    """Encode an 8x8 ASCII grid ('1'->1, '2'->2, '.'->3 opaque black) to 16 B SNES 2bpp."""
    assert len(rows) == 8 and all(len(r) == 8 for r in rows), "Expected 8x8 tile grid"
    out = bytearray(16)
    for y, row in enumerate(rows):
        p0 = 0
        p1 = 0
        for x, ch in enumerate(row):
            ci = 1 if ch == "1" else (2 if ch == "2" else 3)
            bit = 7 - x
            if ci & 1:
                p0 |= 1 << bit
            if ci & 2:
                p1 |= 1 << bit
        out[y * 2] = p0
        out[y * 2 + 1] = p1
    return bytes(out)


# Goron Mask (scawful's original symmetric 2bpp icon from menu.png @ 144,368; Pal 2)
ORIG_GORON = [
    "................",
    ".......22.......",
    "......2222......",
    "....22111122....",
    "...1111111111...",
    "..111111111111..",
    "..111111111111..",
    ".11.21111112.11.",
    ".1.2111111112.1.",
    ".1121.1111.1211.",
    ".11...1111...11.",
    ".11..111111..11.",
    "..111111111111..",
    "...1........1...",
    "....11111111....",
    "................",
]

# Frog Mask (orig_frog, horizontally symmetric -> 2t TL/BL with H-flip for TR/BR, Pal 7)
ORIG_FROG = [
    "................",
    "...111....111...",
    "..12221..12221..",
    "..12.211112.21..",
    "..122211112221..",
    ".11111111111111.",
    ".11112222221111.",
    ".11111111111111.",
    ".11211111111211.",
    "..112222222211..",
    "..111222222111..",
    "...1112222111...",
    "....11111111....",
    ".....11..11.....",
    "................",
    "................",
]

# Fierce Deity Mask (bigger 14px shape credited to Thunder Wool, H-flip -> 2t TL/BL, Pal 3)
FD_BIG = [
    "................",
    ".....122221.....",
    "...1122222211...",
    "...1..2222..1...",
    "..1.222..222.1..",
    "..122221122221..",
    "..22211..11222..",
    "..21...11...12..",
    ".221.2.22.2.122.",
    ".221...22...122.",
    "..11...22...11..",
    "...1122222211...",
    "....12222221....",
    ".....122221.....",
    "......1221......",
    "................",
]

# 9 Unique Top-Left-Corner Ring Crests (8x8 each, seamlessly joining $049/$04A ring band)
RING_TL_GRIDS: tuple[tuple[str, int, list[str]], ...] = (
    ("ring_tl_power", 0x09C, [
        ".....22.",
        "....221.",
        "...221..",
        ".1.21...",
        "..11..11",
        ".1211...",
        "112.....",
        ".11.....",
    ]),
    ("ring_tl_armor", 0x0BF, [
        ".22222..",
        ".21212..",
        ".21212..",
        ".21112..",
        "..212.11",
        "...2....",
        ".11.....",
        ".12.....",
    ]),
    ("ring_tl_heart", 0x0CF, [
        ".11.11..",
        "1211111.",
        "1211111.",
        ".11111..",
        "..111.11",
        "...1....",
        ".11.....",
        ".12.....",
    ]),
    ("ring_tl_light", 0x0D7, [
        "...2....",
        "...2....",
        ".2.2.2..",
        "2221222.",
        "..121.11",
        "...2....",
        ".11.....",
        ".12.....",
    ]),
    ("ring_tl_blast", 0x129, [
        "....22..",
        "...2....",
        "..111...",
        ".12111..",
        ".11111.1",
        "..111...",
        ".11.....",
        ".12.....",
    ]),
    ("ring_tl_steadfast", 0x12A, [
        "...2....",
        "..222...",
        "...2....",
        ".2.2.2..",
        "..222.11",
        "...2....",
        ".11.....",
        ".12.....",
    ]),
    ("ring_tl_mana", 0x148, [
        "...2....",
        "..221...",
        ".22111..",
        ".21111..",
        "..111.11",
        "........",
        ".11.....",
        ".12.....",
    ]),
    ("ring_tl_charge", 0x16E, [
        "....22..",
        "...22...",
        "..2222..",
        "....22..",
        "...22.11",
        "..2.....",
        ".11.....",
        ".12.....",
    ]),
    ("ring_tl_whisp", 0x16F, [
        "..222...",
        ".21212..",
        ".22222..",
        "..2.2...",
        "..222.11",
        "........",
        ".11.....",
        ".12.....",
    ]),
)


def build_tiles_bytes() -> tuple[list[tuple[str, int]], bytes]:
    # Verify horizontal symmetry for 2-tile H-flip masks
    for label, grid in (("orig_goron", ORIG_GORON), ("orig_frog", ORIG_FROG), ("fd_big", FD_BIG)):
        assert len(grid) == 16 and all(len(r) == 16 for r in grid), label
        for y, row in enumerate(grid):
            assert row == row[::-1], f"{label} row {y} is not horizontally symmetric"

    entries: list[tuple[str, int, bytes]] = [
        ("goron_mask_tl", 0x01C, encode_2bpp_8x8([r[:8] for r in ORIG_GORON[:8]])),
        ("goron_mask_tr", 0x028, encode_2bpp_8x8([r[8:] for r in ORIG_GORON[:8]])),
        ("goron_mask_bl", 0x02D, encode_2bpp_8x8([r[:8] for r in ORIG_GORON[8:]])),
        ("goron_mask_br", 0x030, encode_2bpp_8x8([r[8:] for r in ORIG_GORON[8:]])),
        ("frog_mask_tl", 0x048, encode_2bpp_8x8([r[:8] for r in ORIG_FROG[:8]])),
        ("frog_mask_bl", 0x050, encode_2bpp_8x8([r[:8] for r in ORIG_FROG[8:]])),
        ("fierce_deity_mask_tl", 0x056, encode_2bpp_8x8([r[:8] for r in FD_BIG[:8]])),
        ("fierce_deity_mask_bl", 0x061, encode_2bpp_8x8([r[:8] for r in FD_BIG[8:]])),
    ]
    for name, tile, grid in RING_TL_GRIDS:
        entries.append((name, tile, encode_2bpp_8x8(grid)))

    assert len(entries) == 17
    payload = b"".join(raw for _, _, raw in entries)
    assert len(payload) == 17 * 16
    return [(name, tile) for name, tile, _ in entries], payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--from-builtin", action="store_true", help="Use the original reference pixels instead of the edited artwork")
    args = parser.parse_args(argv)

    try:
        artwork = publish_artwork(args.out, build_tiles_bytes()[1],
                                  check=args.check, from_builtin=args.from_builtin)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    print(f"{args.out} ({len(artwork)} bytes, 17 mask and ring tiles)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
