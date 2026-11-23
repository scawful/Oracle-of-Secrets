#!/usr/bin/env python3
"""Deterministically generate approved 4BPP world action sprites for Extra Masks & Col 21 Items:
  - Data/graphics/items/stalfos_bone.4bpp      (64 B  = 2x 8x8 literal vanilla ALTTP $2F/$3F bone tiles, SP-0)
  - Data/graphics/items/frog_tongue.4bpp       (128 B = 4x 8x8 mouth-anchored glossy tongue tiles, SP-0)
  - Data/graphics/items/clockwork_beetle.4bpp  (512 B = 4x 16x16 horned flapping scarab frames, SP-1)
  - Data/graphics/items/tempest_harp.4bpp      (128 B = 1x 16x16 Oracle Harp Option A w/ open strings, SP-1)

All pixel grids were visually audited & approved by scawful (2026-11-23).
Uses LW+DW-invariant SP-0 / SP-1 palette indices (8..15 + cyan 6) so visuals stay
consistent across Light World, Dark World, and Dungeons.

Usage:
  python3 Scripts/Generate/build_action_4bpp_sprites.py [--check]
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "Data/graphics/items"

# SP-0 (Prop 0, LW+DW invariant 8..15): 9=#fff, 11=#b42929 crimson, 12=#e67373 coral-pink,
# 13=#292929 outline, 14=#bdbdcd bone silver.
SP0_MAP = {".": 0, "K": 13, "W": 9, "R": 11, "P": 12, "S": 14}

# SP-1 (Prop 1, LW+DW invariant 8..15 + cyan 6): 9=#fff, 11=#526aac royal blue,
# 12=#94acee sky blue, 13=#292929 outline, 14=#ffb452 gold, 15=#bd6229 bronze, 6=#8bd5ff cyan.
SP1_MAP = {".": 0, "K": 13, "W": 9, "G": 14, "B": 15, "L": 12, "D": 11, "A": 6}


def encode_4bpp_8x8(rows: list[str], cmap: dict[str, int]) -> bytes:
    assert len(rows) == 8
    out = bytearray(32)
    for y, row in enumerate(rows):
        assert len(row) == 8, f"8x8 row {y} len {len(row)}: {row}"
        p0 = p1 = p2 = p3 = 0
        for x, ch in enumerate(row):
            v = cmap[ch]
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


def encode_4bpp_16x16(rows: list[str], cmap: dict[str, int]) -> bytes:
    """Encode 16x16 frame as 128 B in 2-row VRAM DMA layout: TL(32B), TR(32B), BL(32B), BR(32B)."""
    assert len(rows) == 16
    for y, row in enumerate(rows):
        assert len(row) == 16, f"16x16 row {y} len {len(row)}: {row}"
    tl = encode_4bpp_8x8([r[:8] for r in rows[:8]], cmap)
    tr = encode_4bpp_8x8([r[8:] for r in rows[:8]], cmap)
    bl = encode_4bpp_8x8([r[:8] for r in rows[8:]], cmap)
    br = encode_4bpp_8x8([r[8:] for r in rows[8:]], cmap)
    return tl + tr + bl + br


# ---------------------------------------------------------------------------
# 1. STALFOS BONE (64 B = 2x 8x8 tiles): Literal vanilla ALTTP Sheet $1F $2F/$3F
#    Used by SpriteDraw_StalfosBone (usdasm/bank_1E.asm:2769-2779) as 2 mirrored halves.
# ---------------------------------------------------------------------------
STALFOS_BONE_2F = [
    ".......K",
    ".....KKS",
    "..KKKWWW",
    ".KWWWWSS",
    ".KSWWSKK",
    "..KKWK..",
    "..KWWK..",
    "...KK...",
]
STALFOS_BONE_3F = [
    "........",
    "...KK...",
    ".KKSWK..",
    "KWKWWK..",
    "KWWWWK..",
    ".KKSWWK.",
    "...KSWK.",
    "...KSWSK",
]

# ---------------------------------------------------------------------------
# 2. FROG TONGUE V2 (128 B = 4x 8x8 tiles: 0=TIP_R, 1=SHAFT_H, 2=TIP_D, 3=SHAFT_V)
#    Uploaded as 64B top row ($4090: $09/$0A) + 64B bottom row ($4190: $19/$1A).
# ---------------------------------------------------------------------------
TONGUE_TIP_R = [
    "..KKKK..",
    "KKPPPPK.",
    "PPWWPPPK",
    "PPPPPPPK",
    "PPPRPPPK",
    "RRRRRRPK",
    "KKRRRRK.",
    "..KKKK..",
]
TONGUE_SHAFT_H = [
    "........",
    "KKKKKKKK",
    "PWWWWWWP",
    "PPPPPPPP",
    "PPPPPPPP",
    "RRRRRRRR",
    "KKKKKKKK",
    "........",
]
TONGUE_TIP_D = [
    ".KWPPRK.",
    "KPPWPPPK",
    "KPPWPPPK",
    "KPPPPPPK",
    "KPPPRPPK",
    "KPRRRRRK",
    ".KRRRRK.",
    "..KKKK..",
]
TONGUE_SHAFT_V = [
    ".KWPPRK.",
    ".KWPPRK.",
    ".KWPPRK.",
    ".KWPPRK.",
    ".KWPPRK.",
    ".KWPPRK.",
    ".KPPPRK.",
    ".KWPPRK.",
]

# ---------------------------------------------------------------------------
# 3. CLOCKWORK BEETLE V2 (512 B = 4x 16x16 frames: UP0, UP1, RT0, RT1)
#    Down uses V-flip ($80) of UP0/UP1; Left uses H-flip ($40) of RT0/RT1.
# ---------------------------------------------------------------------------
BEETLE_UP_F0 = [
    ".KKK........KKK.",
    "KGWWK......KWWGK",
    "KGGGK.KKKK.KGGGK",
    ".KBGKKLWWLKKGBK.",
    ".KWWKBDDDDKBWWK.",
    "KWWAKBWWWWBKAWWK",
    "KAAAKBLDDLBKAAAK",
    "KAAKBBLLLLBBKAAK",
    ".KKKBGDDDDGBKKK.",
    "...KBGGWWGGBK...",
    "...KBBGLLGBBK...",
    "....KBBGGBBK....",
    ".....KBBBBK.....",
    "......KKKK......",
    "................",
    "................",
]
BEETLE_UP_F1 = [
    ".KKK........KKK.",
    "KGWWK......KWWGK",
    "KGGGK.KKKK.KGGGK",
    ".KBGKKLWWLKKGBK.",
    "..KKKBDDDDKBKK..",
    "...KKBWWWWBKK...",
    "..KKKBLDDLBKKK..",
    ".KWWBBLLLLBBWWK.",
    "KAAKBGDDDDGBKAAK",
    "KAAKBGGWWGGBKAAK",
    ".KKKBBGLLGBBKKK.",
    "....KBBGGBBK....",
    ".....KBBBBK.....",
    "......KKKK......",
    "................",
    "................",
]
BEETLE_RT_F0 = [
    ".....KKKK.......",
    "....KWWAAK......",
    "...KWWAAAK......",
    "...KKKAAAK..KKK.",
    "....KKBBKKKGGWWK",
    "..KKBBGLLKKGWWGK",
    ".KBBGLLWWGGKKGGK",
    ".KBBGDDDDWWKK...",
    ".KBBGDDDDWWKK...",
    ".KBBGLLWWGGKKGGK",
    "..KKBBGLLKKGWWGK",
    "....KKBBKKKGGWWK",
    "...KKKAAAK..KKK.",
    "...KWWAAAK......",
    "....KWWAAK......",
    ".....KKKK.......",
]
BEETLE_RT_F1 = [
    "................",
    "................",
    "...KKKK.........",
    "..KWWAAK....KKK.",
    "..KKKBBKK.KGGWWK",
    ".KKBBGLLKKKGWWGK",
    "KBBGLLWWGGKKGGK.",
    "KBBGDDDDWWKK....",
    "KBBGDDDDWWKK....",
    "KBBGLLWWGGKKGGK.",
    ".KKBBGLLKKKGWWGK",
    "..KKKBBKK.KGGWWK",
    "..KWWAAK....KKK.",
    "...KKKK.........",
    "................",
    "................",
]

# ---------------------------------------------------------------------------
# 4. TEMPEST HARP OPTION A (128 B = 1x 16x16 frame, Oracle Harp silhouette!)
#    True index-0 transparency between all 3 strings; used for $1E cast & receipt.
# ---------------------------------------------------------------------------
TEMPEST_HARP_A = [
    "................",
    "....KKKK........",
    "...KWGGBKK......",
    "...KGB..KGGKK...",
    "...KG.W.L..KGGK.",
    "...KG.W.L.W.KBGK",
    "...KG.W.L.W.KBGK",
    "...KG.W.L.W.KBGK",
    "...KG.W.L.WKGBK.",
    "...KG.W.L.KGBK..",
    "...KG.W..KGBK...",
    "...KGB..KGBK....",
    "...KGGKKGBK.....",
    "...KBBBBBK......",
    "....KKKKK.......",
    "................",
]


def build_all() -> dict[str, bytes]:
    return {
        "stalfos_bone.4bpp": (
            encode_4bpp_8x8(STALFOS_BONE_2F, SP0_MAP)
            + encode_4bpp_8x8(STALFOS_BONE_3F, SP0_MAP)
        ),
        "frog_tongue.4bpp": (
            encode_4bpp_8x8(TONGUE_TIP_R, SP0_MAP)
            + encode_4bpp_8x8(TONGUE_SHAFT_H, SP0_MAP)
            + encode_4bpp_8x8(TONGUE_TIP_D, SP0_MAP)
            + encode_4bpp_8x8(TONGUE_SHAFT_V, SP0_MAP)
        ),
        "clockwork_beetle.4bpp": (
            encode_4bpp_16x16(BEETLE_UP_F0, SP1_MAP)
            + encode_4bpp_16x16(BEETLE_UP_F1, SP1_MAP)
            + encode_4bpp_16x16(BEETLE_RT_F0, SP1_MAP)
            + encode_4bpp_16x16(BEETLE_RT_F1, SP1_MAP)
        ),
        "tempest_harp.4bpp": encode_4bpp_16x16(TEMPEST_HARP_A, SP1_MAP),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="Verify generated 4BPP files match byte-exact")
    args = ap.parse_args(argv)

    assets = build_all()
    stale = []
    for fname, data in assets.items():
        path = OUT_DIR / fname
        if args.check:
            if not path.is_file() or path.read_bytes() != data:
                stale.append(str(path))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            print(f"Wrote {path} ({len(data)} B)")

    if args.check:
        if stale:
            print(f"STALE/MISSING action 4BPP assets: {', '.join(stale)}", file=sys.stderr)
            return 1
        summary = ", ".join(f"{k}={len(v)}B" for k, v in assets.items())
        print(f"OK: action 4BPP sprites match deterministic build ({summary})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
