#!/usr/bin/env python3
"""Build standalone SNES 4BPP assets for Minecarts ($40/$60, $42/$62) & SwitchTrack ($44).

Reads ``Data/graphics/spr0f.txt`` as the geometry baseline and stamps the 15-color
Iron, Brass & Emerald 4BPP artwork into:
  - ``Data/graphics/sprites/minecart_switch.4bpp`` (2,048 B linear 4BPP, 128x32)
  - ``Data/graphics/sprites/minecart_switch.pal`` (32 B BGR555 palette)
  - ``Data/graphics/editable/minecart_switch/minecart_switch_yaze_4bpp.bin``
  - ``Data/graphics/editable/minecart_switch/minecart_switch_yaze_palette.pal``
  - ``Data/graphics/editable/minecart_switch/minecart_switch_editable.png``

Usage:
  python3 Scripts/Generate/build_minecart_switch_4bpp.py
  python3 Scripts/Generate/build_minecart_switch_4bpp.py --check
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import sheet_codec  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402

SPR0F_TXT = REPO_ROOT / "Data" / "graphics" / "spr0f.txt"
MINECART_4BPP = REPO_ROOT / "Data" / "graphics" / "sprites" / "minecart_switch.4bpp"
MINECART_PAL = REPO_ROOT / "Data" / "graphics" / "sprites" / "minecart_switch.pal"
MINECART_EDIT_DIR = REPO_ROOT / "Data" / "graphics" / "editable" / "minecart_switch"

# Goron Mines aux3[10] SP6 palette indices 0..7 preserved + 8..15 expanded 4BPP.
MINECART_3BPP_WORDS: tuple[int, ...] = (
    0x0000, 0x7FFF, 0x10D0, 0x2991, 0x5F1A, 0x14A5, 0x231A, 0x0E33,
)
MINECART_4BPP_RGB: list[kit.Rgb] = [
    *[kit.bgr555_to_rgb(w) for w in MINECART_3BPP_WORDS],
    (58, 72, 92),     # 8: dark forged iron tub shadow
    (100, 122, 148),  # 9: mid riveted steel cart wall
    (164, 192, 222),  # 10: specular steel rim & switch rail highlight
    (198, 138, 36),   # 11: antiqued brass straps, corner brackets & axle
    (248, 212, 72),   # 12: bright brass rivets, wheel hub & pivot shine
    (20, 22, 30),     # 13: deep coal interior shadow
    (40, 172, 96),    # 14: active emerald switch indicator / lamp
    (104, 248, 152),  # 15: glowing emerald signal highlight
]
MINECART_4BPP_WORDS: tuple[int, ...] = (
    0x0000,
    *[kit.rgb_to_bgr555(*c) for c in MINECART_4BPP_RGB[1:]],
)

_MINECART_SIDE_4BPP: tuple[str, ...] = (
    # Top 16 rows ($40: x=0..15, y=0..15; left half of mirrored 32x32 cart)
    "................",
    "................",
    "................",
    "................",
    "................",
    "................",
    "...5555555555555",
    "..5BBBBAAAAAAAAA",
    "..5BAA8888888888",
    "..5BA5DDDDDDDDDD",
    "..5B95DDDDDDDDDD",
    "..5B95DDDDDDDDDD",
    "..5995DDDDDDDDDD",
    "..5995DDDDDDDDDD",
    "..5895DDDDDDDDDD",
    "..5885DDDDDDDDDD",
    # Bottom 16 rows ($60: x=0..15, y=16..31)
    "..599999B99999B9",
    "..59AA99B99AA9B9",
    "..599999C99999C9",
    "..588888B88888B8",
    "..55555555555555",
    "..53C333B3333333",
    "..522522B2222222",
    "...5555555555555",
    "...585AA88858888",
    "...55BC888885888",
    "....5BBC55585555",
    "....585AA555....",
    "....55588555....",
    ".....555555.....",
    "......5555......",
)

_MINECART_VERT_4BPP: tuple[str, ...] = (
    # Top 16 rows ($42: x=16..31, y=0..15; left half of mirrored 32x32 vertical cart)
    "................",
    "................",
    "................",
    "................",
    ".....55555555555",
    "....5BBBBAAAAAAA",
    "....5BAA88888888",
    "....5BA5DDDDDDDD",
    "....5B95DDDDDDDD",
    "....5B95DDDDDDDD",
    "....5995DDDDDDDD",
    "....5995DDDDDDDD",
    "....5995DDDDDDDD",
    "....5895DDDDDDDD",
    "....5885DDDDDDDD",
    "....5885DDDDDDDD",
    # Bottom 16 rows ($62: x=16..31, y=16..31)
    "....5999B8888888",
    "....5999B9999999",
    "....59AA999AA999",
    "....5889B9999999",
    "....5888C8888888",
    "....555555555555",
    "....53C333B33333",
    "....552252222222",
    ".....55556666666",
    ".....55557777777",
    ".....58C55555555",
    ".....58B55855555",
    "......53555.....",
    ".......55.......",
    "................",
    "................",
)

_SWITCH_TRACK_4BPP: tuple[str, ...] = (
    # $44 (x=32..47, y=0..15)
    "................",
    "................",
    "................",
    "......55...AAAAA",
    ".....59A5.A1111A",
    "....59A9AB985555",
    "...5899ABB85....",
    "...55AEF9855....",
    "....55FE955C5...",
    ".....5AC5BC8A5..",
    "....59A5CBC8BAAA",
    "...59A555BCAA11A",
    "...595..55AA9855",
    "...595...559858.",
    "...595...559585.",
    "...595....595...",
)

_HEX_MAP = {
    ".": 0,
    **{str(i): i for i in range(1, 10)},
    "A": 10,
    "B": 11,
    "C": 12,
    "D": 13,
    "E": 14,
    "F": 15,
}


def build_minecart_grids() -> tuple[kit.Grid, kit.Grid]:
    """Return (before_3bpp_grid_128x32, after_4bpp_grid_128x32) for spr0f.txt."""
    before = sheet_codec.text_to_grid(SPR0F_TXT.read_text())
    after = [row[:] for row in before]

    def stamp_hex(rows: tuple[str, ...], ox: int, oy: int) -> None:
        for yy, line in enumerate(rows):
            for xx, ch in enumerate(line):
                after[oy + yy][ox + xx] = _HEX_MAP[ch]

    stamp_hex(_MINECART_SIDE_4BPP, 0, 0)
    stamp_hex(_MINECART_VERT_4BPP, 16, 0)
    stamp_hex(_SWITCH_TRACK_4BPP, 32, 0)
    return before, after


def build_bytes() -> tuple[bytes, bytes, bytes]:
    """Build (linear_4bpp_bytes, yaze_4bpp_bin, pal_bytes) deterministically."""
    _, grid = build_minecart_grids()
    linear_4bpp = kit.sheet_to_linear_4bpp(
        grid, compiled_bytes=2048, allowed_indices=range(16)
    )
    yaze_bin = kit.encode_yaze_4bpp_sheet(grid)
    pal_bytes = kit.encode_bgr555_pal(MINECART_4BPP_WORDS)
    return linear_4bpp, yaze_bin, pal_bytes


def export_assets() -> tuple[bytes, bytes, bytes]:
    _, grid = build_minecart_grids()
    linear_4bpp, yaze_bin, pal_bytes = build_bytes()

    MINECART_4BPP.parent.mkdir(parents=True, exist_ok=True)
    MINECART_EDIT_DIR.mkdir(parents=True, exist_ok=True)
    MINECART_4BPP.write_bytes(linear_4bpp)
    MINECART_PAL.write_bytes(pal_bytes)
    (MINECART_EDIT_DIR / "minecart_switch_yaze_4bpp.bin").write_bytes(yaze_bin)
    (MINECART_EDIT_DIR / "minecart_switch_yaze_palette.pal").write_bytes(pal_bytes)

    strip_pal = kit.make_unique_strip_palette(MINECART_4BPP_WORDS)
    kit.save_editable_png(
        grid,
        MINECART_EDIT_DIR / "minecart_switch_editable.png",
        strip_pal,
        include_strip=True,
    )
    return linear_4bpp, yaze_bin, pal_bytes


def check_assets() -> None:
    exp_4bpp, exp_yaze, exp_pal = build_bytes()
    raw_4bpp = MINECART_4BPP.read_bytes()
    raw_pal = MINECART_PAL.read_bytes()
    raw_yaze = (MINECART_EDIT_DIR / "minecart_switch_yaze_4bpp.bin").read_bytes()
    raw_edit_pal = (MINECART_EDIT_DIR / "minecart_switch_yaze_palette.pal").read_bytes()

    if len(raw_4bpp) != 2048:
        raise ValueError(f"minecart_switch.4bpp expected 2048 B, got {len(raw_4bpp)}")
    if len(raw_yaze) != 2048:
        raise ValueError(f"minecart_switch_yaze_4bpp.bin expected 2048 B, got {len(raw_yaze)}")
    if len(raw_pal) != 32 or len(raw_edit_pal) != 32:
        raise ValueError("minecart_switch palette files must be 32 B")
    if raw_4bpp != exp_4bpp:
        raise ValueError("minecart_switch.4bpp does not match deterministic build")
    if raw_yaze != exp_yaze:
        raise ValueError("minecart_switch_yaze_4bpp.bin does not match deterministic build")
    if raw_pal != exp_pal or raw_edit_pal != exp_pal:
        raise ValueError("minecart_switch palette bytes do not match deterministic build")

    png_grid = kit.decode_editable_png(
        MINECART_EDIT_DIR / "minecart_switch_editable.png",
        32,
        kit.palette_words_to_rgb(MINECART_4BPP_WORDS),
    )
    if kit.encode_yaze_4bpp_sheet(png_grid) != raw_yaze:
        raise ValueError("minecart_switch PNG <-> Yaze 4BPP round-trip mismatch")
    if kit.sheet_to_linear_4bpp(png_grid, compiled_bytes=2048, allowed_indices=range(16)) != raw_4bpp:
        raise ValueError("minecart_switch PNG <-> linear 4BPP round-trip mismatch")
    if kit.linear_4bpp_to_sheet(raw_4bpp, sheet_height=32) != png_grid:
        raise ValueError("minecart_switch linear 4BPP -> PNG inverse mismatch")

    print(
        "Minecart/SwitchTrack 4BPP check PASS "
        f"(minecart_switch.4bpp={len(raw_4bpp)} B, pal={len(raw_pal)} B)"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify round-trips and byte parity")
    args = parser.parse_args()
    if args.check:
        check_assets()
    else:
        raw_4bpp, _, raw_pal = export_assets()
        print(f"Exported minecart_switch ({len(raw_4bpp)} B, pal={len(raw_pal)} B)")


if __name__ == "__main__":
    main()
