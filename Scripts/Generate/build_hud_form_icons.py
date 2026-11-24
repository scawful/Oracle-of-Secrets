#!/usr/bin/env python3
"""Deterministic 2bpp asset builder for Option 2 Gameplay HUD.

Generates Menu/gfx/hud_form_icons.2bpp (800 bytes total):
  - Bytes 0x000..0x01F (32 B, 2 tiles): Contoured 1/2-meter style top-left 'X' ($1FE) & 'Y' ($1FF)
    header tiles in HUD Pal 2 ($28xx: 0=trans, 2=#ffffff, 3=#000000, no brass/tan fill).
  - Bytes 0x020..0x31F (768 B, 12 x 64 B): Form action 16x16 icons (TL, TR, BL, BR quadrants)
    strictly using $1BD660 2bpp HUD palettes (4 colors/tile including transparent):
      1  Wolf X      : Howl & Scent (Pal 4 wolf snout + Pal 3 sonic waves)
      2  Deku X      : Nut Flash (Pal 2 flash rays + Pal 5 rich amber nut)
      3  Deku Y      : Bubble Shot (Pal 7 emerald/white bubble)
      4  Zora X      : Electric Barrier (Pal 3 bolt + electric field)
      5  Zora Y      : Fin / Dive (Pal 3 aqua fin boomerang + ripple)
      6  Bunny X     : Sprint Leap (Pal 2 white/tan hood + Pal 7 emerald turf leap arc)
      7  Moosh Y     : Flutter (Pal 3 sky-blue spread wing + swoop)
      8  Garo Y      : Twin Blade Parry (Pal 4 crossed steel + Pal 5 gold hilts)
      9  Stalfos Y   : Bone Toss (Pal 2 ivory femur bone)
      10 Frog Y      : Tongue Lash (Pal 1 curled crimson/white tongue)
      11 FD Y        : Astral Helix Tempest (Pal 3 double-helix cyclone crescent)
      12 Wolf Y alt  : Claw Dig (Pal 4 silver claws + Pal 2 earth mound)
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO_ROOT / "Menu" / "gfx" / "hud_form_icons.2bpp"


def encode_2bpp(rows: list[str]) -> bytes:
    """Encode 8x8 ASCII grid ('.'=0, '1'=1, '2'=2, '3'=3) into 16 B SNES 2bpp."""
    assert len(rows) == 8 and all(len(r) == 8 for r in rows), f"Bad 8x8 grid: {rows}"
    mp = {".": 0, "1": 1, "2": 2, "3": 3}
    out = bytearray(16)
    for y, row in enumerate(rows):
        p0 = 0
        p1 = 0
        for x, ch in enumerate(row):
            v = mp[ch]
            bit = 7 - x
            if v & 1:
                p0 |= 1 << bit
            if v & 2:
                p1 |= 1 << bit
        out[y * 2] = p0
        out[y * 2 + 1] = p1
    return bytes(out)


# ==============================================================================
# 1. Contoured 1/2-Meter Top-Left 'X' and 'Y' Header Tiles (Pal 2: 2=#fff, 3=#000)
# Top rows 0..3 keep background transparent except tight 1px black contour around
# the white glyphs (no square tan box!); rows 4..7 have solid black HUD body so
# the upper wood rail seamlessly transitions through black into the dark interior.
# Row 4 of X steps in 2px on the left (`..333333`) to match $06C's corner bevel.
# ==============================================================================
HEADER_X = [
    "........",
    "..33.33.",
    ".323.323",
    "..32323.",
    "..332333",
    "33323233",
    "33233323",
    "33333333",
]

HEADER_Y = [
    "........",
    ".33.33..",
    "323.323.",
    ".32323..",
    "33323333",
    "33323333",
    "33323333",
    "33333333",
]


# ==============================================================================
# 2. Form Action Icons (12 x 4 quadrants = 48 tiles, valid $1BD660 palettes)
# Entry format: (id, name, [tl_pal, tr_pal, bl_pal, br_pal], (tl, tr, bl, br))
# ==============================================================================
ACTION_ICONS: list[tuple[int, str, tuple[int, int, int, int], tuple[list[str], list[str], list[str], list[str]]]] = [
    (
        1,
        "wolf_howl",
        (4, 3, 4, 3),
        (
            [  # TL: Wolf head tilted 45 deg howling upward + sleek ears (Pal 4)
                "....33..",
                "...3213.",
                "..32113.",
                "..3213..",
                ".32113..",
                ".32133..",
                "32113...",
                "3113....",
            ],
            [  # TR: Sonic howl crescent waves radiating upward-right (Pal 3)
                "...33...",
                "..3213..",
                ".3213.33",
                "3213.321",
                ".33..323",
                "......33",
                "..3333..",
                ".322113.",
            ],
            [  # BL: Wolf neck / shoulder
                "3113....",
                "32113...",
                ".32113..",
                ".32113..",
                "..3213..",
                "..333...",
                "........",
                "........",
            ],
            [  # BR: Expanding vocal sonar ring
                "........",
                "3213....",
                "32213...",
                ".33213..",
                "...3213.",
                "...313..",
                "..333...",
                "........",
            ],
        ),
    ),
    (
        2,
        "deku_nut",
        (2, 2, 5, 5),
        (
            [  # TL: Deku Nut with bright WHITE Pal 2 flash rays
                "..3...3.",
                ".323.323",
                "..3.3113",
                "..331211",
                ".3211211",
                ".3111111",
                "31121111",
                "31111111",
            ],
            [  # TR: Bright white flash rays + stem
                ".3...3..",
                "323.323.",
                "3113.3..",
                "121133..",
                "1122123.",
                "1112213.",
                "11111113",
                "11111113",
            ],
            [  # BL: Pal 5 rich amber body + warm shading
                "31111111",
                "31111111",
                ".3111111",
                ".3111111",
                "..311111",
                "...32111",
                "....3333",
                "........",
            ],
            [  # BR
                "11111113",
                "11111113",
                "1111113.",
                "1112213.",
                "112213..",
                "11123...",
                "3333....",
                "........",
            ],
        ),
    ),
    (
        3,
        "deku_bubble",
        (7, 7, 7, 7),
        (
            [
                "........",
                ".....333",
                "...33111",
                "..311221",
                ".3122211",
                ".3121111",
                "31111111",
                "31111111",
            ],
            [
                "........",
                "333.....",
                "11133...",
                "111113..",
                "1111113.",
                "1111113.",
                "11111113",
                "11111113",
            ],
            [
                "31111111",
                "31111111",
                ".3111111",
                ".3111111",
                "..311111",
                "...33111",
                ".....333",
                "........",
            ],
            [
                "11111113",
                "11111113",
                "1111113.",
                "1111213.",
                "111213..",
                "11133...",
                "333.....",
                "........",
            ],
        ),
    ),
    (
        4,
        "zora_barrier",
        (3, 3, 3, 3),
        (
            [  # TL: Crackling lightning bolt inside electric sphere (Pal 3)
                ".....333",
                "...33112",
                "..313.32",
                ".313.321",
                ".33.3222",
                "3...3211",
                "3...3332",
                "3.....32",
            ],
            [  # TR
                "333.....",
                "21133...",
                "23..13..",
                "13...13.",
                "3.....33",
                "23.....3",
                "213....3",
                "213....3",
            ],
            [  # BL
                "3....321",
                "3...3213",
                ".3..323.",
                ".31323..",
                "..313...",
                "...3333.",
                ".....333",
                "........",
            ],
            [  # BR
                "13.....3",
                "3......3",
                ".......3",
                "......3.",
                ".....31.",
                ".33333..",
                "333.....",
                "........",
            ],
        ),
    ),
    (
        5,
        "zora_fin",
        (3, 3, 3, 3),
        (
            [  # TL: Iconic curved twin Zora arm-fin boomerang
                "........",
                "....3333",
                "..332211",
                ".3221111",
                "32111133",
                "321133..",
                "3213....",
                ".323....",
            ],
            [  # TR
                "........",
                "333.....",
                "12233...",
                "111223..",
                "3311223.",
                "..331223",
                "....3123",
                ".....323",
            ],
            [  # BL
                ".313....",
                "..33....",
                "........",
                "...33...",
                "..3213..",
                "...33...",
                "........",
                "........",
            ],
            [  # BR
                ".....323",
                "....3123",
                "..331123",
                ".321123.",
                "322133..",
                ".333....",
                "........",
                "........",
            ],
        ),
    ),
    (
        6,
        "bunny_leap",
        (2, 2, 7, 7),
        (
            [  # TL: Bunny Hood ears + high speed leap arc (Pal 2 white/tan top, Pal 7 emerald turf trail bottom)
                "...33...",
                "..3213..",
                "..3213..",
                "...3213.",
                "....3213",
                "..333221",
                ".3222111",
                "321133..",
            ],
            [  # TR
                "..33....",
                ".3123...",
                ".3123...",
                "3123....",
                "3123....",
                "12233...",
                "111223..",
                "..33123.",
            ],
            [  # BL: Emerald spring leap arc + dust puff
                ".313....",
                "..3.....",
                ".....33.",
                "....3213",
                "...32113",
                "..3113..",
                ".3213...",
                "..33....",
            ],
            [  # BR
                "....313.",
                ".....3..",
                ".33.....",
                "3123....",
                "31123...",
                "..3113..",
                "...3123.",
                "....33..",
            ],
        ),
    ),
    (
        7,
        "moosh_flutter",
        (3, 3, 3, 3),
        (
            [  # TL: Sky-blue spread bear wing
                ".333....",
                "322233..",
                "3211223.",
                "32111223",
                ".3211112",
                "..311111",
                "...33111",
                ".....331",
            ],
            [  # TR
                "....333.",
                "..332223",
                ".3221123",
                "32211123",
                "21111123",
                "111113..",
                "11133...",
                "133.....",
            ],
            [  # BL: Downward flutter air wisps
                ".....331",
                "..33..31",
                ".3213..3",
                "3213....",
                ".33.....",
                "........",
                "........",
                "........",
            ],
            [  # BR
                "133.....",
                "13..33..",
                "3..3123.",
                "....3123",
                ".....33.",
                "........",
                "........",
                "........",
            ],
        ),
    ),
    (
        8,
        "garo_parry",
        (4, 4, 5, 5),
        (
            [  # TL: Crossed silver blades (Pal 4)
                ".33.....",
                "3223....",
                "31223...",
                ".31223..",
                "..31223.",
                "...31223",
                "....3123",
                ".....33.",
            ],
            [  # TR
                ".....33.",
                "....3223",
                "...32213",
                "..32213.",
                ".32213..",
                "32213...",
                "3213....",
                ".33.....",
            ],
            [  # BL: Gold hilts (Pal 5)
                "....333.",
                "...3223.",
                "..3233..",
                ".3223...",
                "3213....",
                "313.....",
                ".3......",
                "........",
            ],
            [  # BR
                ".333....",
                ".3223...",
                "..3323..",
                "...3223.",
                "....3123",
                ".....313",
                "......3.",
                "........",
            ],
        ),
    ),
    (
        9,
        "stalfos_bone",
        (2, 2, 2, 2),
        (
            [  # TL: Ivory femur bone (Pal 2)
                "..333...",
                ".32223..",
                "3221233.",
                "3212223.",
                ".3322213",
                "...33222",
                ".....332",
                ".......3",
            ],
            [  # TR
                "........",
                "........",
                "........",
                "........",
                "........",
                "3.......",
                "23......",
                "123.....",
            ],
            [  # BL
                "........",
                "........",
                "........",
                "........",
                "........",
                ".......3",
                "......32",
                ".....321",
            ],
            [  # BR
                "23......",
                "2233....",
                "122233..",
                ".322213.",
                ".3321223",
                "..322223",
                "...3333.",
                "........",
            ],
        ),
    ),
    (
        10,
        "frog_tongue",
        (1, 1, 1, 1),
        (
            [  # TL: Curled crimson frog tongue (Pal 1)
                "........",
                "........",
                ".....333",
                "...33221",
                "..322111",
                ".3211331",
                "3213...3",
                "313.....",
            ],
            [  # TR
                "........",
                "........",
                "333.....",
                "12233...",
                "111223..",
                "1331123.",
                "3...3123",
                ".....313",
            ],
            [  # BL
                "313.....",
                "3213....",
                ".31133..",
                "..311133",
                "...33111",
                ".....333",
                "........",
                "........",
            ],
            [  # BR
                ".....313",
                "....3123",
                "..33113.",
                ".31123..",
                ".3223...",
                "..33....",
                "........",
                "........",
            ],
        ),
    ),
    (
        11,
        "fd_tempest",
        (3, 3, 3, 3),
        (
            [  # TL: Double-helix cyan/white cyclone crescent (Pal 3)
                "....333.",
                "..332213",
                ".322113.",
                "32113...",
                "3213..33",
                "3213.322",
                ".313.321",
                "..3...33",
            ],
            [  # TR
                "........",
                "..3.....",
                ".323....",
                "32123...",
                "3.323.33",
                "23...321",
                "13...321",
                "3.....33",
            ],
            [  # BL
                "..3...33",
                ".313.321",
                "3213.322",
                "3213..33",
                "32113...",
                ".322113.",
                "..332213",
                "....333.",
            ],
            [  # BR
                "3.....33",
                "13...321",
                "23...321",
                "3.323.33",
                "32123...",
                ".323....",
                "..3.....",
                "........",
            ],
        ),
    ),
    (
        12,
        "wolf_dig_claws",
        (4, 4, 2, 2),
        (
            [  # TL: Wolf Claw Dig alt (Pal 4 claws + Pal 2 earth mound)
                "........",
                "..33..33",
                ".3213321",
                ".3213321",
                "..321321",
                "...32132",
                "....3333",
                "........",
            ],
            [  # TR
                "........",
                "3...33..",
                "3..3213.",
                "3..3213.",
                "3..3213.",
                "13..33..",
                "3.......",
                "........",
            ],
            [  # BL
                "........",
                "......33",
                "....3322",
                "..332111",
                ".3211111",
                "32111111",
                "31111111",
                "33333333",
            ],
            [  # BR
                "..33....",
                "33223...",
                "221123..",
                "1111123.",
                "11111123",
                "11111113",
                "11111113",
                "33333333",
            ],
        ),
    ),
]

def build_payload() -> bytes:
    buf = bytearray()
    # 0x000..0x01F: X ($1FE) & Y ($1FF) headers
    buf.extend(encode_2bpp(HEADER_X))
    buf.extend(encode_2bpp(HEADER_Y))
    assert len(buf) == 32

    # 0x020..0x31F: 12 x 64 B form action icons
    for idx, (aid, _, _, (tl, tr, bl, br)) in enumerate(ACTION_ICONS, start=1):
        assert aid == idx
        buf.extend(encode_2bpp(tl))
        buf.extend(encode_2bpp(tr))
        buf.extend(encode_2bpp(bl))
        buf.extend(encode_2bpp(br))
    assert len(buf) == 32 + 12 * 64
    return bytes(buf)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="Verify existing binary matches generator deterministically")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    payload = build_payload()
    if args.check:
        if not args.out.exists():
            print(f"MISSING: {args.out}", file=sys.stderr)
            return 1
        cur = args.out.read_bytes()
        if cur != payload:
            print(f"DRIFT: {args.out} ({len(cur)} B) differs from deterministic build ({len(payload)} B)", file=sys.stderr)
            return 1
        print(f"OK: {args.out} matches deterministically ({len(payload)} B, 2 headers + 12 form action icons)")
        return 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(payload)
    print(f"Wrote {args.out} ({len(payload)} B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
