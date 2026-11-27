#!/usr/bin/env python3
"""
Generate Minish Cap Gyorg-style BG2 112x64 (7x8 Tile8 left half mirrored) artwork + palette
for D8 Boss Solar Mother Manta (`Sprites/Bosses/solar_manta_bg2.4bpp` and `solar_manta_bg2.pal`).

Design goals (authentic Minish Cap Gyorg Male giant sky-ray):
- Sleek forward-swept curved wing leading edges sweeping outward to sharp angled wingtips (u=53, y=28)
- Scalloped concave posterior trailing wing curve + twin forked tail streamers
- Flowing backward-swept cephalic horns & glowing emerald brow eyes integrated into the mantle
- Sunlit armored golden dorsal deck for Link to stand/cape across
- Multi-faceted hexagonal Solar Gem core (crisp asymmetric glint, no buck-tooth mirror block)
- Trailing cumulus cloud puffs nestled under the wingtips
"""
from __future__ import annotations

import math
from pathlib import Path
from PIL import Image

REPO = Path("/Users/scawful/src/hobby/oracle-of-secrets-worktrees/agy-sky-arc-integrated-20261126")
OUT_4BPP = REPO / "Sprites/Bosses/solar_manta_bg2.4bpp"
OUT_PAL = REPO / "Sprites/Bosses/solar_manta_bg2.pal"
OUT_PNG = Path("/Users/scawful/.gemini/antigravity/brain/107800d3-0f0d-458f-91d7-ec5ac73a148c/scratch/solar_manta_bg2_preview_2x.png")

PAL_RGB = [
    (0, 0, 0),         # 0: transparent
    (36, 16, 14),      # 1: deep umber-black crisp outline
    (88, 34, 16),      # 2: dark bronze plate shadow
    (142, 66, 22),     # 3: russet armor shade
    (194, 108, 36),    # 4: warm amber-ochre body
    (232, 162, 58),    # 5: bright solar gold
    (248, 208, 108),   # 6: sunlit pale gold dorsal deck
    (255, 240, 184),   # 7: champagne ivory wing/crest bevel
    (120, 18, 32),     # 8: deep crimson jewel shadow
    (198, 42, 54),     # 9: rich scarlet ruby facet
    (248, 106, 108),   # 10: rose-coral inner glow
    (52, 232, 188),    # 11: glowing emerald-cyan eye
    (64, 104, 152),    # 12: slate cerulean cloud shadow
    (138, 190, 236),   # 13: mist blue cloud tone
    (226, 244, 255),   # 14: sunlit cumulus body
    (255, 255, 255),   # 15: pure white specular glint
]


def rgb_to_bgr555(r: int, g: int, b: int) -> int:
    return ((b >> 3) << 10) | ((g >> 3) << 5) | (r >> 3)


def draw_solar_manta_half() -> list[list[int]]:
    """Draw left half (56x64); SNES tilemap H-mirrors onto x=56..111 cleanly."""
    W, H = 56, 64
    body = [[0] * W for _ in range(H)]      # 0=sky, 1=manta, 2=cloud tuft
    half = [[0] * W for _ in range(H)]

    for y in range(H):
        for x in range(W):
            u = 55.5 - x  # 0.5 at center seam -> 55.5 at outer left margin
            in_manta = False

            # (A) Sleek swept manta ray wing delta from center spine (u=0) out to sharp wingtip (u=53.5)
            if u <= 53.5:
                wt = max(0.0, (u - 10.0) / 43.5)  # 0 across body core, 1 at outer tip
                if u <= 11.0:
                    # Smooth rounded anterior prow with subtle central brow notch
                    lead_y = 14.2 + 0.04 * (u - 5.0) ** 2 - 1.2 * math.exp(-((u - 9.0) / 3.0) ** 2)
                    trail_y = 44.5 - 0.08 * u
                else:
                    # Anterior wing sweeps forward-then-out to sharp backward tip around (u=53.5, y=31)
                    lead_y = (
                        14.0
                        - 2.2 * math.sin(wt * math.pi * 0.85)
                        + 17.5 * (wt ** 2.15)
                    )
                    # Posterior trailing wing scallops smoothly inward toward waist then arcs outward to tip
                    scallop = -2.4 * math.sin(wt * math.pi * 1.4) * (1.0 - 0.4 * wt)
                    trail_y = (
                        44.0
                        - 9.5 * (wt ** 1.1)
                        + scallop
                        - 4.5 * (wt ** 3.2)
                    )
                if lead_y <= y <= trail_y:
                    in_manta = True

            # (B) Swept curved cephalic crest fins flaring gracefully diagonally back (not straight ears!)
            if 5.0 <= y <= 16.5:
                ht = (16.5 - y) / 11.5  # 0 at brow base, 1 at horn tip
                horn_cx = 12.5 + 7.2 * (ht ** 1.15)  # flares diagonally outward & back!
                horn_hw = 3.2 * (1.0 - 0.72 * ht)
                if abs(u - horn_cx) <= horn_hw:
                    in_manta = True

            # (C) Twin swept tail ribbons trailing cleanly from lower body
            if 42.0 <= y <= 60.5:
                tt = (y - 42.0) / 18.5
                tail_cx = 5.5 + 5.8 * (tt ** 1.1)
                tail_hw = 3.4 * (1.0 - 0.76 * tt)
                if abs(u - tail_cx) <= tail_hw:
                    in_manta = True

            if in_manta:
                body[y][x] = 1

    # Step 2: Soft tucked cloud puffs riding along trailing wing curves
    wisps = [
        (16, 40, 6.2, 4.0),
        (22, 42, 5.0, 3.6),
        (11, 41, 4.2, 3.2),
        (36, 48, 5.2, 3.3),
        (31, 49, 4.2, 2.8),
    ]
    for y in range(H):
        for x in range(W):
            if body[y][x] != 0:
                continue
            for cx, cy, rx, ry in wisps:
                if ((x + 0.5 - cx) / rx) ** 2 + ((y + 0.5 - cy) / ry) ** 2 <= 1.0:
                    body[y][x] = 2
                    break

    # Step 3: Render outlines, curved scale armor ribs, dorsal riding carapace, and wisps
    for y in range(H):
        for x in range(W):
            b = body[y][x]
            if b == 0:
                continue
            u = 55.5 - x

            def nb(nx: int, ny: int) -> int:
                if nx < 0 or ny < 0 or ny >= H:
                    return 0
                if nx >= W:
                    return body[ny][W - 1]
                return body[ny][nx]

            if b == 2:
                if nb(x - 1, y) == 0 or nb(x + 1, y) == 0 or nb(x, y - 1) == 0 or nb(x, y + 1) == 0:
                    half[y][x] = 1 if nb(x, y + 1) == 0 else 12
                elif nb(x, y - 1) != 2:
                    half[y][x] = 15
                elif y >= 43 and nb(x, y + 2) != 2:
                    half[y][x] = 12
                elif y >= 40 and nb(x, y + 3) != 2:
                    half[y][x] = 13
                else:
                    half[y][x] = 14
                continue

            # Crisp 1px outer silhouette border
            if nb(x - 1, y) == 0 or nb(x + 1, y) == 0 or nb(x, y - 1) == 0 or nb(x, y + 1) == 0:
                half[y][x] = 1
                continue

            # Edge bevels inside silhouette
            if nb(x, y + 1) != 1 or nb(x, y + 2) != 1:
                half[y][x] = 2
            elif nb(x, y - 1) != 1:
                half[y][x] = 7 if u < 34 else 6
            elif nb(x, y - 2) != 1:
                half[y][x] = 6 if u < 36 else 5
            else:
                if u <= 19.5:
                    # Sunlit armored dorsal deck for Link (`d_core` oval)
                    d_core = (u / 17.0) ** 2 + ((y - 26.5) / 13.0) ** 2
                    if d_core <= 0.42:
                        half[y][x] = 6 if y < 27 else 5
                    elif d_core <= 0.78:
                        half[y][x] = 5 if y < 32 else 4
                    else:
                        half[y][x] = 4 if y < 39 else 3
                    # Dorsal spinal scale chevrons along upper armor deck (y=17..23)
                    if 16 <= y <= 22 and u < 14 and (abs(u - (22 - y) * 1.4) < 0.8):
                        half[y][x] = 3
                else:
                    # Swept diagonal wing armor bands radiating cleanly out toward wingtip!
                    r = math.hypot(u - 13.0, (y - 25.0) * 1.35)
                    band = int(r / 7.2)
                    seam = abs((r % 7.2) - 0.4) < 0.7
                    if seam and u < 49:
                        half[y][x] = 2
                    elif u >= 41.0:
                        # Wingtip champagne/gold pinion stripes
                        half[y][x] = 7 if (y < 27 and int(r) % 3 == 0) else (5 if y < 29 else 3)
                    elif band % 2 == 0:
                        half[y][x] = 5 if y < 26 else 4
                    else:
                        half[y][x] = 4 if y < 31 else 3

            # Cephalic horn golden trim ridge
            if 6.0 <= y <= 15.5 and u >= 12.0:
                ht = (15.5 - y) / 9.5
                if abs(u - (12.5 + 7.2 * (ht ** 1.15))) <= 1.1:
                    half[y][x] = 7 if y <= 9 else 6

    # Step 4: Ornate Faceted Crimson-Ruby Weakpoint Medallion in center (u in 0..8.5, y in 23..35)
    # Kept clean & jewel-like with a single crisp center-top highlight dot (no buck-tooth squares!)
    for y in range(21, 38):
        for x in range(45, W):
            u = 55.5 - x
            d_oct = max(abs(u) / 8.8, abs(y - 29.0) / 6.6, (abs(u) / 10.5 + abs(y - 29.0) / 8.2) * 0.78)
            if d_oct <= 1.0 and body[y][x] == 1:
                if d_oct >= 0.85:
                    half[y][x] = 1
                elif d_oct >= 0.70:
                    half[y][x] = 7 if y <= 28 else 2  # beveled gold setting top, dark bronze bottom
                else:
                    inner = (u / 6.0) ** 2 + ((y - 29.0) / 4.4) ** 2
                    if inner >= 0.72:
                        half[y][x] = 8
                    elif inner >= 0.25:
                        half[y][x] = 9 if y <= 29 else 8
                    else:
                        half[y][x] = 10
                    # Single diamond specular line along upper ridge (not double block teeth)
                    if 26 <= y <= 27 and u <= 2.2:
                        half[y][x] = 15

    # Step 5: Fierce Slanted Glowing Emerald-Cyan Brow Eyes (u in 11.5..18.5, y in 13..18)
    for y in range(12, 20):
        for x in range(35, 46):
            u = 55.5 - x
            ey = y - (15.5 + 0.25 * (u - 15.0))
            if 11.8 <= u <= 18.2 and abs(ey) <= 2.0 and body[y][x] == 1:
                if abs(ey) >= 1.3 or u < 12.6 or u > 17.4:
                    half[y][x] = 1
                elif ey <= -0.1 and 13.5 <= u <= 15.0:
                    half[y][x] = 15
                else:
                    half[y][x] = 11

    # Final outline crispness lock against sky/clouds
    for y in range(H):
        for x in range(W):
            if half[y][x] != 0 and body[y][x] == 1:
                if any(
                    0 <= nx < W and (ny < 0 or ny >= H or body[ny][nx] == 0)
                    for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
                ):
                    half[y][x] = 1

    return half


def encode_4bpp(half: list[list[int]]) -> bytes:
    out = bytearray()
    for ty in range(8):
        for tx in range(7):
            x0, y0 = tx * 8, ty * 8
            tile = bytearray(32)
            for y in range(8):
                p0 = p1 = p2 = p3 = 0
                for x in range(8):
                    c = half[y0 + y][x0 + x] & 0x0F
                    bit = 7 - x
                    p0 |= ((c >> 0) & 1) << bit
                    p1 |= ((c >> 1) & 1) << bit
                    p2 |= ((c >> 2) & 1) << bit
                    p3 |= ((c >> 3) & 1) << bit
                tile[y * 2] = p0
                tile[y * 2 + 1] = p1
                tile[16 + y * 2] = p2
                tile[16 + y * 2 + 1] = p3
            out.extend(tile)
    assert len(out) == 1792
    return bytes(out)


def main() -> None:
    half = draw_solar_manta_half()
    raw = encode_4bpp(half)
    OUT_4BPP.write_bytes(raw)

    pal_bytes = bytearray()
    for r, g, b in PAL_RGB:
        pal_bytes.extend(rgb_to_bgr555(r, g, b).to_bytes(2, "little"))
    OUT_PAL.write_bytes(bytes(pal_bytes))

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
