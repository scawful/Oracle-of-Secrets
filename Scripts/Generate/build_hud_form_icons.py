#!/usr/bin/env python3
"""Deterministic 2bpp asset builder for Option 2 Gameplay HUD (v2).

Generates Menu/gfx/hud_form_icons.2bpp (928 bytes total):
  - Bytes 0x000..0x01F (32 B, 2 tiles): Contoured 1/2-meter style top-left 'X' ($1FE) & 'Y' ($1FF)
    header tiles in HUD Pal 2 ($28xx: 0=trans, 2=#ffffff, 3=#000000, no brass/tan fill).
  - Bytes 0x020..0x39F (896 B, 14 x 64 B): Form action 16x16 icons (TL, TR, BL, BR quadrants)
    strictly using opaque #000000 black background (`3`, ZERO transparent `.` pixels!) and
    valid $1BD660 2bpp HUD palettes (never Pal 6 whose c3 is red):
       1  Wolf X        : Howl & Scent (Pal 4 wolf silhouette + Pal 3 sonic waves)
       2  Deku X        : Nut Flash (Pal 2 flash rays/cap + Pal 5 rich amber nut shell)
       3  Deku Y        : Bubble Shot (Pal 7 glossy hollow emerald/white bubble)
       4  Zora X        : Electric Barrier (Pal 3 crackling ring + lightning bolt)
       5  Zora Y        : Fin / Dive (Pal 3 curved twin Zora arm-fin boomerang)
       6  Bunny X       : Sprint Leap (Pal 2 white/tan hood ears + Pal 7 emerald leap arc)
       7  Moosh Y       : Flutter (Pal 3 spread wings + downward flutter wisps)
       8  Garo Y        : Twin Blade Parry (Pal 4 crossed steel blades + Pal 5 gold hilts)
       9  Stalfos Y     : Bone Toss (Pal 2 chunky ivory/tan femur bone)
      10  Frog Y        : Tongue Lash (Pal 1 curled crimson/white spiral tongue)
      11  FD Y          : Astral Helix Tempest (Pal 3 bold double-helix cyclone)
      12  Wolf Y alt    : Claw Dig (Pal 4 silver claws + Pal 2 earth mound)
      13  Wolf Y        : Restored Vanilla Shovel (Pal 4 steel blade + Pal 2 wood handle)
      14  Unused X      : Field Map (Pal 2 folded parchment + Pal 1 crimson X landmark)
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


def split_quads(grid16: list[str]) -> tuple[list[str], list[str], list[str], list[str]]:
    """Split a 16x16 ASCII grid into (TL, TR, BL, BR) 8x8 quadrants."""
    assert len(grid16) == 16 and all(len(r) == 16 for r in grid16), f"Bad 16x16 grid: {grid16}"
    tl = [r[:8] for r in grid16[:8]]
    tr = [r[8:] for r in grid16[:8]]
    bl = [r[:8] for r in grid16[8:]]
    br = [r[8:] for r in grid16[8:]]
    return tl, tr, bl, br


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
# 2. Form Action Icons (14 x 4 quadrants = 56 tiles, valid $1BD660 palettes)
# Every 16x16 canvas uses ONLY '1', '2', '3' (index 3 = opaque #000000 black).
# Transparent '.' is forbidden so world terrain never bleeds into the HUD boxes.
# ==============================================================================
ACTION_ICONS_GRID16: list[tuple[int, str, tuple[int, int, int, int], list[str]]] = [
    (
        1,
        "wolf_howl",
        (4, 3, 4, 3),
        [  # Howling wolf head facing up-right (Pal 4) + clean concentric sonic waves (Pal 3)
            "3333333333333333",
            "3323332333332333",
            "3222322332331223",
            "3212122333233123",
            "3211213333233123",
            "3211132332331223",
            "3221121333332333",
            "3221113333333333",
            "3321111333333333",
            "3322111333333333",
            "3332111333333333",
            "3332211333333333",
            "3333211333333333",
            "3333221333333333",
            "3333333333333333",
            "3333333333333333",
        ],
    ),
    (
        2,
        "deku_nut",
        (2, 2, 5, 5),
        [  # White flash rays & textured cap (Pal 2) + rich golden acorn body (Pal 5)
            "3333333113333333",
            "3323333213333233",
            "3332333123332333",
            "3333311221133333",
            "3223121221213223",
            "3331212112121333",
            "3312121221212133",
            "3333333333333333",
            "3322111111111133",
            "3322211111111133",
            "3312211111111133",
            "3331111111111333",
            "3333111111113333",
            "3333311111133333",
            "3333333113333333",
            "3333333333333333",
        ],
    ),
    (
        3,
        "deku_bubble",
        (7, 7, 7, 7),
        [  # Hollow glossy emerald/white water bubble (Pal 7) on opaque black
            "3333333333333333",
            "3333311111133333",
            "3331111221111333",
            "3311122223311133",
            "3311223333331133",
            "3112233333333113",
            "3112333333333113",
            "3113333333333113",
            "3113333333333113",
            "3113333333323113",
            "3113333333223113",
            "3311333332111133",
            "3311133331111133",
            "3331111111111333",
            "3333311111133333",
            "3333333333333333",
        ],
    ),
    (
        4,
        "zora_barrier",
        (3, 3, 3, 3),
        [  # Crackling azure electric ring + bright white lightning bolt (Pal 3)
            "3333333333333333",
            "3333312221133333",
            "3331133223311333",
            "3311332213331133",
            "3313322133333133",
            "3113221333333113",
            "3213222222133123",
            "3213333222133123",
            "3113332213333113",
            "3133322133333313",
            "3313321333333133",
            "3311323333331133",
            "3331133333311333",
            "3333311221133333",
            "3333333333333333",
            "3333333333333333",
        ],
    ),
    (
        5,
        "zora_fin",
        (3, 3, 3, 3),
        [  # Iconic Majora curved double Zora arm-fin boomerang (Pal 3)
            "3333333333333333",
            "3333333333333333",
            "3222333333332223",
            "3212233333322123",
            "3211223333221123",
            "3321122332211233",
            "3322112222112233",
            "3332211221122333",
            "3333221111223333",
            "3333322112233333",
            "3333221221223333",
            "3332213333122333",
            "3322333333332233",
            "3333333333333333",
            "3333333333333333",
            "3333333333333333",
        ],
    ),
    (
        6,
        "bunny_leap",
        (2, 2, 7, 7),
        [  # White/tan Bunny Hood ears (Pal 2 top) + emerald leap arc & chevron (Pal 7 bottom)
            "3333333333333333",
            "3322333333332233",
            "3221233333321223",
            "3221223333221223",
            "3321123333211233",
            "3322122332212233",
            "3332212222122333",
            "3333222112223333",
            "3333333223333333",
            "3333332222333333",
            "3333322332233333",
            "3333223223223333",
            "3331132112311333",
            "3311311331131133",
            "3113333333333113",
            "3333333333333333",
        ],
    ),
    (
        7,
        "moosh_flutter",
        (3, 3, 3, 3),
        [  # Spread sky-blue winged beat + downward flutter wisps (Pal 3)
            "3333333333333333",
            "3223333333333223",
            "3212233333332212",
            "3211223333322112",
            "3321112232211123",
            "3332111222111233",
            "3222111111112223",
            "3321113111311123",
            "3332133313331233",
            "3333333333333333",
            "3333233333332333",
            "3332123333321233",
            "3321332333233123",
            "3333333333333333",
            "3333333333333333",
            "3333333333333333",
        ],
    ),
    (
        8,
        "garo_parry",
        (4, 4, 5, 5),
        [  # Crossed steel ninja blades (Pal 4 top) + gold crossguards/hilts (Pal 5 bottom)
            "3333333333333333",
            "3223333333333223",
            "3212333333332123",
            "3321233333321233",
            "3332123333212333",
            "3333212332123333",
            "3333321221233333",
            "3333332222333333",
            "3333332222333333",
            "3333222112223333",
            "3333321331233333",
            "3333213333123333",
            "3332133333312333",
            "3322333333332233",
            "3333333333333333",
            "3333333333333333",
        ],
    ),
    (
        9,
        "stalfos_bone",
        (2, 2, 2, 2),
        [  # Chunky ivory femur bone tilted diagonally (Pal 2) on opaque black
            "3333333333333333",
            "3332233333333333",
            "3322223333333333",
            "3222122333333333",
            "3221322233333333",
            "3333312223333333",
            "3333331222333333",
            "3333333122233333",
            "3333333312223333",
            "3333333331222333",
            "3333333333122323",
            "3333333333321222",
            "3333333333221222",
            "3333333333322223",
            "3333333333332233",
            "3333333333333333",
        ],
    ),
    (
        10,
        "frog_tongue",
        (1, 1, 1, 1),
        [  # Bold curled crimson spiral frog tongue whip + wet specular shine (Pal 1)
            "3333333333333333",
            "3333333333333333",
            "3333333111133333",
            "3333311222111333",
            "3333122111111133",
            "3331211133312113",
            "3312113331131113",
            "3311133312111133",
            "3111333311113333",
            "3111333333333333",
            "3211333333333333",
            "3221113333333333",
            "3311111333333333",
            "3331113333333333",
            "3333333333333333",
            "3333333333333333",
        ],
    ),
    (
        11,
        "fd_tempest",
        (3, 3, 3, 3),
        [  # Bold double-helix cyan/white cyclone vortex (Pal 3) on opaque black
            "3333333333333333",
            "3333322211333333",
            "3332221111233333",
            "3322113333122333",
            "3221332213312233",
            "3213322111331233",
            "3213213332131233",
            "3333213231233333",
            "3333321312333333",
            "3213312221331233",
            "3221333113312233",
            "3322113333112333",
            "3332211111223333",
            "3333311222333333",
            "3333333333333333",
            "3333333333333333",
        ],
    ),
    (
        12,
        "wolf_dig_claws",
        (4, 4, 2, 2),
        [  # Alt Wolf Y: triple silver claw slashes (Pal 4) over kicked earth mound (Pal 2)
            "3333333333333333",
            "3323332333233333",
            "3321332133213333",
            "3332133213321333",
            "3333213321332133",
            "3333321332133233",
            "3333332333233333",
            "3333333333333333",
            "3333332222333333",
            "3333221111223333",
            "3332111221112333",
            "3321111111111233",
            "3211111111111123",
            "3111111111111113",
            "3333333333333333",
            "3333333333333333",
        ],
    ),
    (
        13,
        "wolf_shovel",
        (4, 2, 4, 4),
        [  # Exact restored vanilla ALTTP Shovel ($D0/$D1/$E0/$E1): Pal 4 blade + Pal 2 handle
            "3333333333333333",
            "3333333333311333",
            "3333333333112133",
            "3333333333311113",
            "3333333333211113",
            "3333233332113133",
            "3332233321133333",
            "3322223111333333",
            "3322231113333333",
            "3222231133333333",
            "3222223323333333",
            "3232322222233333",
            "3233222222333333",
            "3223322223333333",
            "3322222333333333",
            "3333333333333333",
        ],
    ),
    (
        14,
        "field_map",
        (2, 1, 2, 2),
        [  # Folded 3-panel parchment Field Map (Pal 2) + crimson X pin in TR (Pal 1)
            "3333333333333333",
            "3333322232222233",
            "3222312232121233",
            "3212321232212233",
            "3211312232121233",
            "3212311232222233",
            "3121321232222233",
            "3111311232222233",
            "3111311231122233",
            "3121321132112133",
            "3111312131211233",
            "3112311231121133",
            "3111311131111133",
            "3222311131113333",
            "3333333333333333",
            "3333333333333333",
        ],
    ),
]

ACTION_ICONS: list[tuple[int, str, tuple[int, int, int, int], tuple[list[str], list[str], list[str], list[str]]]] = [
    (aid, name, pals, split_quads(grid16))
    for aid, name, pals, grid16 in ACTION_ICONS_GRID16
]


def build_payload() -> bytes:
    buf = bytearray()
    # 0x000..0x01F: X ($1FE) & Y ($1FF) headers
    buf.extend(encode_2bpp(HEADER_X))
    buf.extend(encode_2bpp(HEADER_Y))
    assert len(buf) == 32

    # 0x020..0x39F: 14 x 64 B form action icons (zero transparent pixels, never Pal 6)
    for idx, (aid, name, pals, (tl, tr, bl, br)) in enumerate(ACTION_ICONS, start=1):
        assert aid == idx, f"Icon ID {aid} out of order (expected {idx})"
        assert 6 not in pals, f"{name}: Pal 6 has red c3=#c50000 and cannot provide a black bg"
        assert "." not in "".join(tl + tr + bl + br), f"{name}: transparent '.' forbidden on action icons"
        buf.extend(encode_2bpp(tl))
        buf.extend(encode_2bpp(tr))
        buf.extend(encode_2bpp(bl))
        buf.extend(encode_2bpp(br))
    assert len(buf) == 32 + 14 * 64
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
        print(f"OK: {args.out} matches deterministically ({len(payload)} B, 2 headers + {len(ACTION_ICONS)} form action icons)")
        return 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(payload)
    print(f"Wrote {args.out} ({len(payload)} B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
