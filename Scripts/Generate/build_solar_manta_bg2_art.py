#!/usr/bin/env python3
"""
Generate the 112x64 (14x8 Tile8, H-mirrored 7x8 = 56 tiles = 1,792 B) SNES 4BPP
BG2 Solar Gold Mother Manta tileset and 32 B BGR555 palette (BG CGRAM row 5)
for D8 Room $0096 (Minish Cap Gyorg-Pair Option A1 ride-on-backs boss).

Outputs:
  - Sprites/Bosses/solar_manta_bg2.4bpp (1,792 B)
  - Sprites/Bosses/solar_manta_bg2.pal  (32 B = 16 BGR555 colors)
  - Brain preview PNG: solar_manta_bg2_preview_2x.png (for read_file visual check)
"""
from pathlib import Path
from PIL import Image, ImageDraw

REPO = Path("/Users/scawful/src/hobby/oracle-of-secrets-worktrees/agy-sky-arc-integrated-20261126")
OUT_4BPP = REPO / "Sprites/Bosses/solar_manta_bg2.4bpp"
OUT_PAL = REPO / "Sprites/Bosses/solar_manta_bg2.pal"
OUT_PNG = Path("/Users/scawful/.gemini/antigravity/brain/107800d3-0f0d-458f-91d7-ec5ac73a148c/scratch/solar_manta_bg2_preview_2x.png")

# 16-color palette (index 0 = transparent sky, 1..15 = Solar Gold + Coral Dorsal Crest + White Cloud Highlight)
PAL_RGB = [
    (0, 0, 0),          # 0: transparent
    (44, 22, 8),        # 1: crisp deep umber outline
    (96, 46, 12),       # 2: wing underside dark amber shadow
    (152, 74, 16),      # 3: warm burnt sienna wing rim
    (204, 108, 24),     # 4: mid orange-amber wing body
    (232, 152, 40),     # 5: bright solar marigold
    (248, 200, 76),     # 6: walkable sunlit golden plateau
    (255, 232, 148),    # 7: pale warm cream highlight (dorsal rim)
    (255, 250, 212),    # 8: pure ivory dorsal center sparkle
    (148, 28, 32),      # 9: dorsal Triforce/Gyorg crest shadow
    (212, 56, 52),      # 10: crimson-coral crest mid
    (248, 108, 84),     # 11: coral crest highlight
    (112, 160, 216),    # 12: outer tail sky-slate sheen
    (184, 224, 255),    # 13: frost-cloud wingtip highlight
    (240, 250, 255),    # 14: white cloud curl trim
    (64, 36, 16),       # 15: dark brown rib detail
]


def rgb_to_bgr555(r: int, g: int, b: int) -> int:
    return ((r * 31 // 255) & 31) | (((g * 31 // 255) & 31) << 5) | (((b * 31 // 255) & 31) << 10)


def build_half_manta_pixels() -> list[list[int]]:
    """Build left half (56x64) of symmetric 112x64 Solar Gold Mother Manta."""
    w, h = 56, 64
    # Centerline of full 112x64 sprite is x = 56 (between col 55 and mirrored col 56)
    cx = 56
    cy = 31

    grid = [[0] * w for _ in range(h)]

    def inside_wing(x: int, y: int) -> bool:
        dx = cx - x  # 0 at center -> 55 at left tip
        dy = y - cy  # -31 top -> +32 bottom
        # Leading front horn (x near cx-28..cx-18, y=2..12)
        if 15 <= dx <= 28 and -29 <= dy <= -12:
            # tapers upward like swept manta horn
            t = (-12 - dy) / 17.0
            mid = 20 + t * 5
            if abs(dx - mid) <= (4.8 - t * 3.4):
                return True
        # Trailing forked ribbon tail (y=+18..+30 near dx=4..13)
        if 3 <= dx <= 15 and 17 <= dy <= 31:
            t = (dy - 17) / 14.0
            mid = 6 + t * 5
            if abs(dx - mid) <= (4.2 - t * 3.0):
                return True
        # Main broad swept Gyorg wing disc (smooth scalloped silhouette)
        if dy < 0:
            # front wing curve slightly concave near horns, wide wingtip around y=28..35
            ry = 22.0
            rx = 53.0 if dy > -10 else 44.0
        else:
            ry = 21.0
            rx = 52.0 if dy < 10 else 40.0
        nx = dx / rx
        ny = dy / ry
        # Slight scalloped wing-wave ripple at mid wing
        ripple = 0.06 * (1.0 if 18 <= dx <= 38 else -0.3)
        return (nx * nx + ny * ny) <= (1.0 + ripple)

    # 1. Fill interior body & broad flat dorsal riding plateau
    for y in range(h):
        for x in range(w):
            if not inside_wing(x, y):
                continue
            dx = cx - x
            dy = y - cy
            # Radial/elliptical shading for clear walkable top plateau + beveled wing skirt
            d_plat = ((dx / 33.0) ** 2) + ((dy / 14.5) ** 2)
            d_core = ((dx / 21.0) ** 2) + ((dy / 9.0) ** 2)
            d_crest = ((dx / 10.5) ** 2) + ((dy / 6.5) ** 2)

            if y >= 48 and abs(dx - 8) < 7:
                # ribbon tail shading
                grid[y][x] = 3 if x % 2 else 4
            elif dy <= -16 and 14 <= dx <= 28:
                # head horns
                grid[y][x] = 5 if dx < 22 else 4
            elif d_crest <= 1.0:
                # Center Triforce/Gyorg Dorsal Socket (coral emblem rim around eye slot)
                if ((dx / 5.5) ** 2 + (dy / 3.5) ** 2) <= 1.0:
                    grid[y][x] = 11
                else:
                    grid[y][x] = 10 if dy < 2 else 9
            elif d_core <= 1.0:
                grid[y][x] = 8 if dy < 2 else 7
            elif d_plat <= 1.0:
                # Subtle golden flagstone/scale pattern signifier (walkable riding surface!)
                if (x + y) % 16 == 0 or ((dx % 10 == 0) and (abs(dy) < 11)):
                    grid[y][x] = 5
                else:
                    grid[y][x] = 6 if dy < 6 else 5
            else:
                # Outer wing slope
                if dy < -4:
                    grid[y][x] = 5
                elif dy < 10:
                    grid[y][x] = 4 if (dx < 44) else 13
                else:
                    grid[y][x] = 3 if (dy < 16) else 2

    # 2. Crisp 1px dark umber outline around silhouette
    out = [row[:] for row in grid]
    for y in range(h):
        for x in range(w):
            if grid[y][x] == 0:
                continue
            # Don't outline along right symmetry seam x == 55 (seamless mirror!)
            edge = False
            for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                if nx < 0 or ny < 0 or ny >= h:
                    edge = True
                elif nx < w and grid[ny][nx] == 0:
                    edge = True
            if edge:
                out[y][x] = 1

    # 3. Inner rib crease highlighting dorsal walkable plateau lip
    for y in range(14, 48):
        for x in range(14, w):
            if out[y][x] in (5, 6):
                dx = cx - x
                dy = y - cy
                d_plat = ((dx / 33.5) ** 2) + ((dy / 15.0) ** 2)
                if 0.92 <= d_plat <= 1.04 and dy > 1:
                    out[y][x] = 15

    # 4. Sculpted head-edge eye/sensor jewel (outer front)
    for ox, oy in ((28, 17), (29, 17), (28, 18), (29, 18)):
        out[oy][ox] = 14 if oy == 17 else 12

    return out


def encode_snes_4bpp_tile(grid: list[list[int]], tx: int, ty: int) -> bytes:
    """Encode one 8x8 tile at (tx*8, ty*8) into 32-byte SNES 4bpp format."""
    buf = bytearray(32)
    for row in range(8):
        p0 = p1 = p2 = p3 = 0
        for col in range(8):
            c = grid[ty * 8 + row][tx * 8 + col]
            bit = 1 << (7 - col)
            if c & 1:
                p0 |= bit
            if c & 2:
                p1 |= bit
            if c & 4:
                p2 |= bit
            if c & 8:
                p3 |= bit
        buf[row * 2] = p0
        buf[row * 2 + 1] = p1
        buf[16 + row * 2] = p2
        buf[16 + row * 2 + 1] = p3
    return bytes(buf)


def main():
    half = build_half_manta_pixels()
    raw = bytearray()
    for ty in range(8):
        for tx in range(7):
            raw += encode_snes_4bpp_tile(half, tx, ty)
    assert len(raw) == 7 * 8 * 32 == 1792
    OUT_4BPP.write_bytes(bytes(raw))

    pal_bytes = bytearray()
    for r, g, b in PAL_RGB:
        pal_bytes += rgb_to_bgr555(r, g, b).to_bytes(2, "little")
    assert len(pal_bytes) == 32
    OUT_PAL.write_bytes(bytes(pal_bytes))

    # Build 2x mirrored preview on sky blue backdrop for visual check
    im = Image.new("RGB", (112, 64), (104, 176, 248))
    px = im.load()
    for y in range(64):
        for x in range(56):
            c = half[y][x]
            if c != 0:
                rgb = PAL_RGB[c]
                px[x, y] = rgb
                px[111 - x, y] = rgb
    im2 = im.resize((224, 128), Image.NEAREST)
    OUT_PNG.parent.mkdir(parents=True, exist_ok=True)
    im2.save(OUT_PNG)
    print(f"WROTE {OUT_4BPP} ({len(raw)} B), {OUT_PAL} ({len(pal_bytes)} B), preview {OUT_PNG}")


if __name__ == "__main__":
    main()
