#!/usr/bin/env python3
"""Generate or verify Light World 16-bit 4BPP Switch Hook claw art.

Output:
  Data/graphics/items/switch_hook_claw_lw.4bpp (512 B = 4 x 128 B 16x16 poses)

Frames (1:1 match with Data/graphics/items/switch_hook_claw.4bpp & OAM Col21_SwitchHookTipDraw):
  0: V_OPEN  (16x16 pincer pointing Up; Y-flipped by vanilla OAM for Down)
  1: V_CLAMP (16x16 pincers snapped shut around target)
  2: H_OPEN  (16x16 pincer pointing Left; H-flipped by vanilla OAM for Right)
  3: H_CLAMP (16x16 pincers snapped shut horizontally)

Tile layout inside each 128 B frame matches Col21Items_NmiUpload (.do_dma16):
  +$00..$3F (64 B): TL 32 B + TR 32 B -> VRAM $4090..$40AF
  +$40..$7F (64 B): BL 32 B + BR 32 B -> VRAM $4190..$41AF

Palette: SP-2 Pal 2 (vanilla Hookshot/SwitchHook OAM attr $04):
  0 = transparent
  8 = #000000 jet black outer silhouette
  D = #292929 dark iron bevel shadow
  B = #526AAC medium brushed steel
  C = #94ACEE bright brushed steel top plane
  9 = #FFFFFF crisp metallic specular highlight
  E = #FFB452 warm amber-gold collar / pivot rivet
  F = #BD6229 bronze-gold shade
  6 = #8BD5FF bright aqua Switch-Gem highlight
  3 = #62BDC5 teal Switch-Gem body
  2 = #4A52D5 deep cobalt Switch-Gem shadow

Usage:
  python3 Scripts/Generate/build_switch_hook_lw_art.py [--check] [--preview OUT.png]
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT_4BPP = ROOT / "Data/graphics/items/switch_hook_claw_lw.4bpp"
ABYSS_4BPP = ROOT / "Data/graphics/items/switch_hook_claw.4bpp"

LEGEND: dict[str, int] = {
    ".": 0,
    "K": 8,   # #000000 outline
    "D": 13,  # #292929 dark iron bevel
    "B": 11,  # #526AAC medium brushed steel
    "C": 12,  # #94ACEE bright brushed steel
    "9": 9,   # #FFFFFF pure white highlight
    "E": 14,  # #FFB452 gold rivet / ferrule
    "F": 15,  # #BD6229 bronze shade
    "6": 6,   # #8BD5FF cyan crystal gleam
    "3": 3,   # #62BDC5 teal crystal
    "2": 2,   # #4A52D5 cobalt crystal core
}

V_OPEN = [
    "................",
    "................",
    "..9K........K9..",
    ".K9CK......KC9K.",
    ".KCBK......KBCK.",
    "K9CBK......KBC9K",
    "KCBDK......KDBCK",
    "KBDDK.KKKK.KDDKK",
    "KBEEKKE99EKEEBDK",
    ".KDFKB6332BFKDK.",
    ".KKKKKKKKKKKKKK.",
    "..K9CE632BFCEK..",
    "..KCBDF22BFDDK..",
    "...K9CBFFBB9K...",
    "....KKKEEFKK....",
    "......KKKK......",
]

V_CLAMP = [
    "................",
    "....KKK..KKK....",
    "...K99K..K99K...",
    "..K9CCK..KCC9K..",
    ".K9CBK....KBC9K.",
    ".KCBDK....KDBCK.",
    "K9CBK......KBC9K",
    "KCBEEK....KEEBKK",
    "KBDFFKKKKKKFFBDK",
    ".KDFKE9669EFKDK.",
    "..KDKB6332BFKDK.",
    "...KKCE22BFCDKK.",
    "....KKBFFEBDKK..",
    ".....K9BB9DK....",
    ".....KKEEFKK....",
    "......KKKK......",
]

H_OPEN = [
    "..KKKKKKKKK.....",
    ".K99CCCCCC9K....",
    ".KCCBBDDDDKKK...",
    "K9CBKKKKKKKK....",
    "KCBDK...........",
    "KBDDKKKKKK......",
    "KBEEDKB63EK.....",
    "K9F9K2366FK.....",
    "KBF9K223BFK.....",
    "KBFDKB22FFK.....",
    "KBDDKKKKKK......",
    "KCBDK...........",
    "K9CBKKKKKKKK....",
    ".KCCBBBBCC9KK...",
    ".K9CCBBBBDDK....",
    "..KKKKKKKKK.....",
]

H_CLAMP = [
    ".......KKKK.....",
    "......K99CCK....",
    "....KK9CCCBK....",
    "...K9CCCBBDDK...",
    "..K9CBBKKKKBDK..",
    ".KKKKKKK.KEEBK..",
    "K9CE96FK..KKKK..",
    "KCBF332K........",
    "KCBF22FK........",
    "KBDFFBKK..KKKK..",
    ".KKKKKKK.KEEBK..",
    "..K9CBBK.KCBK...",
    "...K9CCBBDDKK...",
    "....K9CBBDKK....",
    ".....K9DDKK.....",
    "......KKKK......",
]

FRAMES = [V_OPEN, V_CLAMP, H_OPEN, H_CLAMP]


def encode_tile_4bpp(grid: list[list[int]], ox: int, oy: int) -> bytes:
    tile = bytearray(32)
    for y in range(8):
        p0 = p1 = p2 = p3 = 0
        for x in range(8):
            v = grid[oy + y][ox + x]
            bit = 0x80 >> x
            if v & 1:
                p0 |= bit
            if v & 2:
                p1 |= bit
            if v & 4:
                p2 |= bit
            if v & 8:
                p3 |= bit
        tile[y * 2] = p0
        tile[y * 2 + 1] = p1
        tile[16 + y * 2] = p2
        tile[16 + y * 2 + 1] = p3
    return bytes(tile)


def build_4bpp() -> bytes:
    out = bytearray()
    for name, rows in zip(("V_OPEN", "V_CLAMP", "H_OPEN", "H_CLAMP"), FRAMES):
        assert len(rows) == 16 and all(len(r) == 16 for r in rows), f"{name}: must be 16x16"
        grid = [[LEGEND[ch] for ch in r] for r in rows]
        out += encode_tile_4bpp(grid, 0, 0)
        out += encode_tile_4bpp(grid, 8, 0)
        out += encode_tile_4bpp(grid, 0, 8)
        out += encode_tile_4bpp(grid, 8, 8)
    assert len(out) == 512
    return bytes(out)


def write_preview(out_path: Path, lw_bytes: bytes) -> None:
    from PIL import Image

    pal2 = {
        0: (28, 34, 48, 255),
        2: (74, 82, 213, 255),
        3: (98, 189, 197, 255),
        6: (139, 213, 255, 255),
        8: (0, 0, 0, 255),
        9: (255, 255, 255, 255),
        11: (82, 106, 172, 255),
        12: (148, 172, 238, 255),
        13: (41, 41, 41, 255),
        14: (255, 180, 82, 255),
        15: (189, 98, 41, 255),
    }

    def dec_tile(raw: bytes) -> list[list[int]]:
        px = [[0] * 8 for _ in range(8)]
        for y in range(8):
            b0, b1 = raw[y * 2], raw[y * 2 + 1]
            b2, b3 = raw[16 + y * 2], raw[16 + y * 2 + 1]
            for x in range(8):
                b = 7 - x
                px[y][x] = ((b0 >> b) & 1) | (((b1 >> b) & 1) << 1) | (((b2 >> b) & 1) << 2) | (((b3 >> b) & 1) << 3)
        return px

    def dec_frame(blob: bytes, f: int) -> list[list[int]]:
        g = [[0] * 16 for _ in range(16)]
        for qx, qy, q in ((0, 0, 0), (8, 0, 1), (0, 8, 2), (8, 8, 3)):
            t = dec_tile(blob[f * 128 + q * 32:f * 128 + (q + 1) * 32])
            for y in range(8):
                for x in range(8):
                    g[qy + y][qx + x] = t[y][x]
        return g

    abyss_b = ABYSS_4BPP.read_bytes()
    scale = 6
    cell = 20
    img = Image.new("RGBA", (4 * cell * scale, 2 * cell * scale), (28, 34, 48, 255))
    px = img.load()
    for row_idx, blob in enumerate((abyss_b, lw_bytes)):
        for f in range(4):
            g = dec_frame(blob, f)
            ox = f * cell + 2
            oy = row_idx * cell + 2
            for y in range(16):
                for x in range(16):
                    c = pal2.get(g[y][x], (255, 0, 255, 255))
                    for sy in range(scale):
                        for sx in range(scale):
                            px[(ox + x) * scale + sx, (oy + y) * scale + sy] = c
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--preview", type=Path)
    args = ap.parse_args()

    lw_bytes = build_4bpp()
    if args.check:
        if not OUT_4BPP.is_file() or OUT_4BPP.read_bytes() != lw_bytes:
            print(f"DRIFT/MISSING: {OUT_4BPP}", file=sys.stderr)
            return 1
        print("OK: switch_hook_claw_lw.4bpp matches generator 100%")
    else:
        OUT_4BPP.parent.mkdir(parents=True, exist_ok=True)
        OUT_4BPP.write_bytes(lw_bytes)
        print(f"Wrote {OUT_4BPP} ({len(lw_bytes)} B)")

    if args.preview:
        write_preview(args.preview, lw_bytes)
        print(f"Preview saved to {args.preview}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
