#!/usr/bin/env python3
"""Generate 6-frame 16x16 4BPP Wolf Mask ability VFX sprite sheet.

Output: Masks/gfx/wolf_vfx.4bpp ($0300 = 768 bytes)
Layout: 6 frames x 128 bytes each, matching DekuWings_NmiUpload / GaroGlide_NmiUpload
        split-row DMA into Shield VRAM slot $4070 (top 64B: TL+TR) and $4170 (bottom 64B: BL+BR),
        rendered via OAM tile $07 using Global OAM Pal 2 (PaletteData.sprite_01, attr $04):
  - Frame 0 (+$000): Side 3-Claw onset crescent (Right normal, Left H-flipped $40)
  - Frame 1 (+$080): Side 3-Claw full crescent sweep (Right normal, Left H-flipped $40)
  - Frame 2 (+$100): Vertical 3-Claw onset crescent (Down normal, Up V-flipped $80)
  - Frame 3 (+$180): Vertical 3-Claw full crescent sweep (Down normal, Up V-flipped $80)
  - Frame 4 (+$200): Howl Sonic Wave early compact twin arcs (( Left normal, )) Right H-flipped $40
  - Frame 5 (+$280): Howl Sonic Wave expanded tall twin arcs (( Left normal, )) Right H-flipped $40

Palette indices (Global OAM Pal 2 left-half, Do3To4Low pixels 0..7 in ROM $1BD236):
  0 = transparent
  1 = $7FFF (#F8F8F8) bright white core
  4 = $6FF4 (#A0F8D8) moonlit ice-aqua sheen
  6 = $7F51 (#88D0F8) crisp sky-cyan inner trail
  7 = $7E4F (#7890F8) twilight periwinkle mid trail
  2 = $6949 (#4850D0) deep midnight-blue outer shadow/outline
"""
from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_BIN = ROOT / "Masks/gfx/wolf_vfx.4bpp"

CH = {
    ".": 0,
    "W": 1,  # #F8F8F8 pure white core
    "2": 2,  # #4850D0 deep midnight-blue edge
    "A": 4,  # #A0F8D8 bright ice-aqua sheen
    "6": 6,  # #88D0F8 sky-cyan trail
    "B": 6,  # #88D0F8 sky-cyan trail
    "P": 7,  # #7890F8 periwinkle trail
}

PAL2_RGB = {
    1: (248, 248, 248),
    2: (74, 82, 213),
    4: (164, 255, 222),
    6: (139, 213, 255),
    7: (123, 148, 255),
}

# Frame 0: Side 3-Claw onset crescent (Right-facing: 3 cleanly separated upper/mid/lower claw streaks)
CLAW_SIDE_0 = [
    "................",
    "..2B............",
    "...PAW2.........",
    "....BWW2........",
    ".2....WW6.......",
    "..P6...WW2......",
    "...BW2..W6......",
    "....WW6.B2......",
    ".2...WW2........",
    "..P6..W6........",
    "...BW.B2........",
    "....WW2.........",
    "....B2..........",
    "................",
    "................",
    "................",
]

# Frame 1: Side 3-Claw full crescent swipe (Right-facing: 3 distinct curved blades with dark blue outline)
CLAW_SIDE_1 = [
    "................",
    "...2B2..........",
    "....PWW6........",
    ".....2WWW2......",
    "..2P...AWW6.....",
    "...BWW..BWW2....",
    "....2WW6.WWW....",
    ".2....WW..WW6...",
    "..P6..BWW.WW6...",
    "...BW..WW.WW2...",
    "....WW.WB.WB....",
    "....BWB2.2W6....",
    "...2P2...B2.....",
    ".........2......",
    "................",
    "................",
]

def rotate_cw(art: list[str]) -> list[str]:
    """Rotate 16x16 ASCII art 90 degrees clockwise so Right-facing claw becomes Down-facing claw."""
    return ["".join(art[15 - c][r] for c in range(16)) for r in range(16)]


# Frame 2 & 3: Vertical 3-Claw onset & full crescent sweep (Down-facing; V-flip $80 for Up)
CLAW_DOWN_0 = rotate_cw(CLAW_SIDE_0)
CLAW_DOWN_1 = rotate_cw(CLAW_SIDE_1)

# Frame 4: Wolf Howl Sonic Ripple early compact (( (Left side; H-flip $40 on Right -> )))
HOWL_WAVE_0 = [
    "................",
    "................",
    "......2B2.......",
    ".....2WWA.......",
    "....2WW6.26.....",
    "...2BWP.2WW2....",
    "...BWA..WW6.....",
    "...WWB.2WW......",
    "...WWB.2WW......",
    "...BWA..WW6.....",
    "...2BWP.2WW2....",
    "....2WW6.26.....",
    ".....2WWA.......",
    "......2B2.......",
    "................",
    "................",
]

# Frame 5: Wolf Howl Sonic Ripple expanded tall (( (Left side; H-flip $40 on Right -> )))
HOWL_WAVE_1 = [
    "......2P........",
    ".....2WW2.......",
    "....2WWA........",
    "...2WW6..2P2....",
    "..2BWP..2WWA....",
    "..BWA..2WW6.....",
    ".2WWB..WWB......",
    ".BWWB.2WW6......",
    ".BWWB.2WW6......",
    ".2WWB..WWB......",
    "..BWA..2WW6.....",
    "..2BWP..2WWA....",
    "...2WW6..2P2....",
    "....2WWA........",
    ".....2WW2.......",
    "......2P........",
]

FRAMES = [
    ("0: Claw Side Onset", CLAW_SIDE_0),
    ("1: Claw Side Sweep", CLAW_SIDE_1),
    ("2: Claw Down Onset", CLAW_DOWN_0),
    ("3: Claw Down Sweep", CLAW_DOWN_1),
    ("4: Howl Wave Early", HOWL_WAVE_0),
    ("5: Howl Wave Exp", HOWL_WAVE_1),
]


def encode_8x8_4bpp(grid: list[list[int]], ox: int, oy: int) -> bytes:
    """Encode an 8x8 tile at (ox, oy) into SNES 4BPP planar format (32 bytes)."""
    bp01 = bytearray(16)
    bp23 = bytearray(16)
    for y in range(8):
        b0 = b1 = b2 = b3 = 0
        for x in range(8):
            c = grid[oy + y][ox + x]
            bit = 7 - x
            if c & 1:
                b0 |= 1 << bit
            if c & 2:
                b1 |= 1 << bit
            if c & 4:
                b2 |= 1 << bit
            if c & 8:
                b3 |= 1 << bit
        bp01[y * 2] = b0
        bp01[y * 2 + 1] = b1
        bp23[y * 2] = b2
        bp23[y * 2 + 1] = b3
    return bytes(bp01 + bp23)


def build_bytes() -> bytes:
    out = bytearray()
    for idx, (_name, frame) in enumerate(FRAMES):
        if len(frame) != 16 or any(len(row) != 16 for row in frame):
            raise ValueError(f"Frame {idx} must be 16x16")
        grid = [[CH[ch] for ch in row] for row in frame]
        # Top row (64 B: TL + TR) -> VRAM $4070; bottom row (64 B: BL + BR) -> VRAM $4170
        out += encode_8x8_4bpp(grid, 0, 0)
        out += encode_8x8_4bpp(grid, 8, 0)
        out += encode_8x8_4bpp(grid, 0, 8)
        out += encode_8x8_4bpp(grid, 8, 8)
    assert len(out) == 0x300, f"Expected $0300 bytes, got {len(out)}"
    return bytes(out)


def render_preview(preview_path: Path) -> None:
    from PIL import Image, ImageDraw

    scale = 6
    cell = 16 * scale  # 96
    cols = len(FRAMES)
    pad = 16
    w = pad * 2 + cols * (cell + 14) - 14
    h = 40 + (cell + 34) * 2 + 16
    sheet = Image.new("RGB", (w, h), (22, 25, 31))
    draw = ImageDraw.Draw(sheet)
    draw.text((pad, 12), "Wolf VFX 6-Frame 16x16 Preview (OAM Pal 2: White / Aqua / Sky / Midnight)", fill=(240, 244, 250))

    bgs = [
        ("On Dark Cavern (#1E222A)", (30, 34, 42)),
        ("On Ranch Grass (#4C9440)", (76, 148, 64)),
    ]
    for r_idx, (bg_label, bg_rgb) in enumerate(bgs):
        y0 = 38 + r_idx * (cell + 34)
        draw.text((pad, y0), bg_label, fill=(200, 210, 224))
        for c_idx, (fname, art) in enumerate(FRAMES):
            x0 = pad + c_idx * (cell + 14)
            draw.rectangle([x0, y0 + 16, x0 + cell + 3, y0 + 16 + cell + 3], fill=bg_rgb, outline=(85, 95, 112))
            tile = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
            px = tile.load()
            for ry, row in enumerate(art):
                for rx, ch in enumerate(row):
                    ci = CH[ch]
                    if ci:
                        px[rx, ry] = (*PAL2_RGB[ci], 255)
            scaled = tile.resize((cell, cell), Image.NEAREST)
            sheet.paste(scaled, (x0 + 2, y0 + 18), scaled)
            if r_idx == 0:
                draw.text((x0, y0 + 16 + cell + 6), fname, fill=(220, 225, 236))
    preview_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(preview_path)
    print(f"Wrote preview {preview_path}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="Verify Masks/gfx/wolf_vfx.4bpp matches generator")
    ap.add_argument("--preview", type=Path, help="Optional PNG contact-sheet preview path")
    args = ap.parse_args()
    data = build_bytes()
    if args.preview:
        render_preview(args.preview)
    if args.check:
        if not OUT_BIN.exists():
            print(f"MISSING: {OUT_BIN}")
            return 1
        cur = OUT_BIN.read_bytes()
        if cur != data:
            print(f"DRIFT: {OUT_BIN} differs from generator ({len(cur)} vs {len(data)} bytes)")
            return 1
        print(f"OK: {OUT_BIN} matches ({len(data)} bytes, 6 frames)")
        return 0
    OUT_BIN.parent.mkdir(parents=True, exist_ok=True)
    OUT_BIN.write_bytes(data)
    print(f"Wrote {OUT_BIN} ({len(data)} bytes, 6 frames)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
