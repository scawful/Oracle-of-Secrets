#!/usr/bin/env python3
"""Generate or verify Minish Cap–style rideable lily pad OBJ tiles ($42/$43/$52/$53).

Source look: Capcom Minish Cap LakeHylia1 / DeepwoodShrine1 lily pads, remapped to
ALTTP Universal OAM Palette 1 (emerald leaf + charcoal outline). The live
runtime embeds the same 128 bytes in Sprites/Objects/lily_pad.asm
(LilyPad_Tile42/43/52/53) and uploads them via LilyPad_UploadTiles to VRAM
words $4420 / $4520 (never $47C0 — vanilla 16x16 shadow $6C lower half).

Output:
  Data/graphics/sprites/lily_pad.4bpp (128 bytes = 4 x 8x8 4bpp tiles)

Tile map (row-major, left 16x16 half; right half is H-flipped at draw time):
  +$00 Tile $42 — top-left rim + curve
  +$20 Tile $43 — top-inner + center V-notch
  +$40 Tile $52 — mid-left rim + veins
  +$60 Tile $53 — mid-inner leaf hub
Draw reuses V-flipped $42/$43 for the bottom 8px row so CHR $7C/$7D stays clean.

Usage:
  python3 Scripts/Generate/build_lily_pad_art.py
  python3 Scripts/Generate/build_lily_pad_art.py --check
  python3 Scripts/Generate/build_lily_pad_art.py --check-asm
  python3 Scripts/Generate/build_lily_pad_art.py --preview /tmp/lily_pad.png
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT_4BPP = ROOT / "Data/graphics/sprites/lily_pad.4bpp"
ASM_PATH = ROOT / "Sprites/Objects/lily_pad.asm"

# Universal OAM Palette 1 (SP1): matches lily_pad.asm header comments.
LEGEND: dict[str, int] = {
    ".": 0,  # transparent
    "g": 3,  # #388038 deep emerald leaf
    "l": 4,  # #50B090 sunlit mint rim & veins
    "k": 5,  # #282828 charcoal outline
}

SP1_RGB: dict[int, tuple[int, int, int, int]] = {
    0: (0, 0, 0, 0),
    3: (56, 128, 56, 255),
    4: (80, 176, 144, 255),
    5: (40, 40, 40, 255),
}

# Built-in 8x8 grids (exact byte match to LilyPad_Tile42..53 on master).
TILE_42: tuple[str, ...] = (
    ".....kkk",
    "...kklll",
    "..klllll",
    ".kllgggg",
    ".klggggl",
    "klgggggg",
    "klggllgg",
    "klggggll",
)
TILE_43: tuple[str, ...] = (
    "kkkk....",
    "llllk...",
    "lllllk..",
    "ggggllk.",
    "gggggllk",
    "lggggglk",
    "glgggggk",
    "gglggggk",
)
TILE_52: tuple[str, ...] = (
    "klgggggg",
    "kggggggg",
    "kgglllgg",
    "kgggggll",
    "kggggggg",
    "kgggggll",
    "kgggllgg",
    "kggggggg",
)
TILE_53: tuple[str, ...] = (
    "lgglgggl",
    "glgglgll",
    "gglggllg",
    "lggllggg",
    "gllgggll",
    "ggglglgg",
    "gglggggg",
    "glgggggg",
)

TILES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("42", TILE_42),
    ("43", TILE_43),
    ("52", TILE_52),
    ("53", TILE_53),
)


def encode_8x8_4bpp(rows: tuple[str, ...]) -> bytes:
    if len(rows) != 8 or any(len(r) != 8 for r in rows):
        raise ValueError("tile grid must be 8x8")
    out = bytearray(32)
    for y, row in enumerate(rows):
        p0 = p1 = p2 = p3 = 0
        for x, ch in enumerate(row):
            if ch not in LEGEND:
                raise ValueError(f"unknown legend {ch!r} at ({x},{y})")
            c = LEGEND[ch]
            bit = 7 - x
            p0 |= ((c >> 0) & 1) << bit
            p1 |= ((c >> 1) & 1) << bit
            p2 |= ((c >> 2) & 1) << bit
            p3 |= ((c >> 3) & 1) << bit
        out[y * 2] = p0
        out[y * 2 + 1] = p1
        out[16 + y * 2] = p2
        out[16 + y * 2 + 1] = p3
    return bytes(out)


def build_4bpp_bytes() -> bytes:
    payload = b"".join(encode_8x8_4bpp(rows) for _, rows in TILES)
    if len(payload) != 128:
        raise AssertionError(f"expected 128 bytes, got {len(payload)}")
    return payload


def parse_asm_tiles(asm_path: Path = ASM_PATH) -> dict[str, bytes]:
    text = asm_path.read_text(encoding="utf-8")
    out: dict[str, bytes] = {}
    for name, _ in TILES:
        match = re.search(
            rf"LilyPad_Tile{name}:[^\n]*\n((?:\s*db[^\n]+\n){{2}})",
            text,
        )
        if not match:
            raise AssertionError(f"missing LilyPad_Tile{name} in {asm_path}")
        raw = bytes(int(h, 16) for h in re.findall(r"\$([0-9A-Fa-f]{2})", match.group(1)))
        if len(raw) != 32:
            raise AssertionError(f"LilyPad_Tile{name} has {len(raw)} bytes, need 32")
        out[name] = raw
    return out


def write_preview(out_path: Path, payload: bytes) -> None:
    from PIL import Image

    # Compose the drawn 32x24 pad: top/mid from tiles, bottom = V-flip of top.
    canvas = Image.new("RGBA", (160, 120), (28, 36, 48, 255))
    pad = Image.new("RGBA", (32, 24), (0, 0, 0, 0))
    px = pad.load()

    def blit_tile(tile: bytes, ox: int, oy: int, *, hflip: bool = False, vflip: bool = False) -> None:
        for y in range(8):
            p0, p1 = tile[2 * y], tile[2 * y + 1]
            p2, p3 = tile[16 + 2 * y], tile[17 + 2 * y]
            for x in range(8):
                bit = 0x80 >> x
                c = (
                    (1 if p0 & bit else 0)
                    + (2 if p1 & bit else 0)
                    + (4 if p2 & bit else 0)
                    + (8 if p3 & bit else 0)
                )
                dx = 7 - x if hflip else x
                dy = 7 - y if vflip else y
                px[ox + dx, oy + dy] = SP1_RGB[c]

    t42, t43, t52, t53 = payload[0:32], payload[32:64], payload[64:96], payload[96:128]
    blit_tile(t42, 0, 0)
    blit_tile(t43, 8, 0)
    blit_tile(t42, 16, 0, hflip=True)
    blit_tile(t43, 24, 0, hflip=True)
    blit_tile(t52, 0, 8)
    blit_tile(t53, 8, 8)
    blit_tile(t52, 16, 8, hflip=True)
    blit_tile(t53, 24, 8, hflip=True)
    blit_tile(t42, 0, 16, vflip=True)
    blit_tile(t43, 8, 16, vflip=True)
    blit_tile(t42, 16, 16, hflip=True, vflip=True)
    blit_tile(t43, 24, 16, hflip=True, vflip=True)

    canvas.alpha_composite(pad.resize((128, 96), Image.Resampling.NEAREST), (16, 12))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify Data/graphics/sprites/lily_pad.4bpp matches generator",
    )
    parser.add_argument(
        "--check-asm",
        action="store_true",
        help="Verify Sprites/Objects/lily_pad.asm tile bytes match generator",
    )
    parser.add_argument("--preview", type=Path, default=None, help="Optional PNG preview path")
    args = parser.parse_args(argv)

    payload = build_4bpp_bytes()

    if args.preview is not None:
        write_preview(args.preview, payload)
        print(f"Wrote preview {args.preview}")

    if args.check_asm:
        asm_tiles = parse_asm_tiles()
        expected = {
            "42": payload[0:32],
            "43": payload[32:64],
            "52": payload[64:96],
            "53": payload[96:128],
        }
        for name, want in expected.items():
            got = asm_tiles[name]
            if got != want:
                print(
                    f"DRIFT: LilyPad_Tile{name} differs from build_lily_pad_art.py",
                    file=sys.stderr,
                )
                return 1
        print(f"OK: {ASM_PATH} tiles match generator (128 bytes)")
        if not args.check:
            return 0

    if args.check:
        if not OUT_4BPP.is_file():
            print(f"MISSING: {OUT_4BPP}", file=sys.stderr)
            return 1
        actual = OUT_4BPP.read_bytes()
        if actual != payload:
            print(
                f"DRIFT: {OUT_4BPP} differs from generator "
                f"({len(actual)} vs {len(payload)} bytes)",
                file=sys.stderr,
            )
            return 1
        print(f"OK: {OUT_4BPP} matches generator ({len(payload)} bytes)")
        return 0

    OUT_4BPP.parent.mkdir(parents=True, exist_ok=True)
    OUT_4BPP.write_bytes(payload)
    print(f"Wrote {OUT_4BPP} ({len(payload)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
