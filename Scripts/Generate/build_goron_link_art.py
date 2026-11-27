#!/usr/bin/env python3
"""Deterministic generator and Yaze round-trip builder for Goron Link (Mask $0B, Bank $7B).

Produces 54 full-scale 32x32 4BPP frames packed in 512 B blocks (256 B top halves for
VRAM $4000..$407F + 256 B bottom halves for VRAM $4100..$417F), padded to 28,672 B ($7000):

  Frames  0..2  : Idle (Down, Up, Left; Right uses OAM H-flip)
  Frames  3..8  : Walk Down (6f)
  Frames  9..14 : Walk Up (6f)
  Frames 15..20 : Walk Left (6f; Right uses OAM H-flip)
  Frames 21..24 : Punch Down (4f L/R combo)
  Frames 25..28 : Punch Up (4f L/R combo)
  Frames 29..32 : Punch Left (4f L/R combo; Right uses OAM H-flip)
  Frames 33..34 : Curl / Uncurl transitions (2f)
  Frames 35..38 : Unspiked Goron Roll (Down/Up 2f, Left/Right 2f)
  Frames 39..42 : Spiked Goron Roll (Down/Up 2f, Left/Right 2f)
  Frames 43..45 : Damage Sit / Knockback (Down, Up, Left)
  Frames 46..48 : Zap / Electric X-Ray Shock (Down, Up, Left)
  Frame  49     : Item Get (30x32 raised fists)
  Frames 50..52 : Pit Fall shrinking sequence (3f)
  Frame  53     : Deep Water Sink / Splash

Outputs:
  - Data/graphics/link/goron_link_frames.4bpp         (28,672 B packed DMA frames)
  - Data/graphics/editable/goron_link/
      goron_link_editable.png                          (128x456 indexed PNG + 8px strip)
      goron_link_yaze_4bpp.bin                         (28,672 B linear 128x448 Yaze sheet)
      goron_link_yaze_palette.pal                      (32 B LE BGR555 SP-7 palette)

Usage:
  python3 Scripts/Generate/build_goron_link_art.py [--check]
  python3 Scripts/Generate/build_goron_link_art.py --from-png PATH
  python3 Scripts/Generate/build_goron_link_art.py --from-yaze-4bpp PATH
  python3 Scripts/Generate/build_goron_link_art.py --preview OUT.png
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path
import sys

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))
import yaze_4bpp_kit as kit  # noqa: E402

DEFAULT_SOURCE_SHEET = Path(
    "/Users/scawful/Zelda/Graphics/Minish/"
    "Custom _ Edited - The Legend of Zelda Customs - Link Forms - Goron Link (Minish Cap-Style).png"
)
SOURCE_BG_RGB = (0, 64, 128)

OUT_COMPILED_4BPP = ROOT / "Data/graphics/link/goron_link_frames.4bpp"
EDIT_DIR = ROOT / "Data/graphics/editable/goron_link"
OUT_EDIT_PNG = EDIT_DIR / "goron_link_editable.png"
OUT_EDIT_BIN = EDIT_DIR / "goron_link_yaze_4bpp.bin"
OUT_EDIT_PAL = EDIT_DIR / "goron_link_yaze_palette.pal"

FRAME_COUNT = 54
FRAME_SIZE = 32
FRAME_BYTES = 512
SHEET_BYTES = 0x7000  # 28,672 B ($7B:8000..$7B:EFFF)
EDIT_COLS = 4         # 4 * 32 = 128 px wide
EDIT_ROWS = 14        # 14 * 32 = 448 px tall (56 slots, last 2 pad)
EDIT_W = 128
EDIT_H = 448

# Curated 16-color SP-7 palette for Goron Link (0 = transparent, 1..15 BGR555).
# Covers all skin tones, Minish green cap/loincloth, grey stone hair/rock shell,
# crimson cuffs/eyes, purple Goron tattoos, gold buckle/lightning/spikes, and black outline.
GORON_SP7_WORDS: tuple[int, ...] = (
    0x0000,                        #  0: . transparent
    kit.rgb_to_bgr555(248, 240, 240),  #  1: W white (sclera, tusks, X-ray, spike edge)
    kit.rgb_to_bgr555(248, 216, 32),   #  2: Y gold yellow (buckle, shock bolts, spike gleam)
    kit.rgb_to_bgr555(184, 152, 80),   #  3: T goron tan mid
    kit.rgb_to_bgr555(224, 192, 120),  #  4: L goron tan highlight
    kit.rgb_to_bgr555(24, 24, 24),     #  5: K crisp charcoal outline
    kit.rgb_to_bgr555(144, 112, 40),   #  6: O goron ochre shade
    kit.rgb_to_bgr555(104, 72, 8),     #  7: B deep umber / warm bark
    kit.rgb_to_bgr555(184, 168, 168),  #  8: S light stone silver / hair
    kit.rgb_to_bgr555(16, 120, 40),    #  9: d forest emerald dark (cap/loincloth)
    kit.rgb_to_bgr555(16, 248, 8),     # 10: g lime emerald highlight
    kit.rgb_to_bgr555(64, 160, 40),    # 11: G leaf emerald mid
    kit.rgb_to_bgr555(224, 24, 40),    # 12: R crimson red (cuffs, eyes, ruby)
    kit.rgb_to_bgr555(128, 40, 160),   # 13: P goron violet tattoos
    kit.rgb_to_bgr555(64, 48, 48),     # 14: D dark basalt stone shadow
    kit.rgb_to_bgr555(144, 16, 48),    # 15: M deep burgundy cuff/red shade
)
GORON_SP7_RGB = kit.palette_words_to_rgb(GORON_SP7_WORDS)

IDX = {
    ".": 0, "W": 1, "Y": 2, "T": 3, "L": 4, "K": 5, "O": 6, "B": 7,
    "S": 8, "d": 9, "g": 10, "G": 11, "R": 12, "P": 13, "D": 14, "M": 15,
}

# Frame catalog: (index, label, source_crop_or_tag, align_mode)
# Bottom alignment places sprite bottom row at y=30 (leaving 2px margin inside 32x32,
# matching 32x32 ground contact with Link's 16x24 anchor). Center keeps 32x32 centered.
FRAME_SPECS: list[tuple[int, str, tuple[int, int, int, int] | str, str]] = [
    (0, "Idle Down", (123, 15, 149, 45), "bottom"),
    (1, "Idle Up", (175, 15, 201, 45), "bottom"),
    (2, "Idle Left", (99, 15, 121, 45), "bottom"),

    (3, "Walk Down 0", (53, 51, 79, 80), "bottom"),
    (4, "Walk Down 1", (81, 50, 107, 78), "bottom"),
    (5, "Walk Down 2", (109, 51, 135, 80), "bottom"),
    (6, "Walk Down 3", (137, 52, 163, 82), "bottom"),
    (7, "Walk Down 4", (165, 51, 191, 80), "bottom"),
    (8, "Walk Down 5", (193, 50, 219, 78), "bottom"),

    (9, "Walk Up 0", (46, 88, 72, 119), "bottom"),
    (10, "Walk Up 1", (75, 87, 101, 119), "bottom"),
    (11, "Walk Up 2", (106, 88, 132, 120), "bottom"),
    (12, "Walk Up 3", (136, 89, 162, 119), "bottom"),
    (13, "Walk Up 4", (169, 88, 195, 120), "bottom"),
    (14, "Walk Up 5", (200, 87, 226, 119), "bottom"),

    (15, "Walk Left 0", (56, 130, 78, 159), "bottom"),
    (16, "Walk Left 1", (80, 129, 102, 159), "bottom"),
    (17, "Walk Left 2", (104, 129, 126, 159), "bottom"),
    (18, "Walk Left 3", (128, 130, 150, 159), "bottom"),
    (19, "Walk Left 4", (152, 129, 174, 159), "bottom"),
    (20, "Walk Left 5", (176, 128, 198, 159), "bottom"),

    (21, "Punch Down 0 (L wind)", (64, 207, 89, 238), "bottom"),
    (22, "Punch Down 1 (L hit)", (93, 208, 121, 238), "bottom"),
    (23, "Punch Down 2 (R wind)", (152, 207, 177, 238), "bottom"),
    (24, "Punch Down 3 (R hit)", (181, 208, 209, 238), "bottom"),

    (25, "Punch Up 0 (L wind)", (43, 246, 66, 274), "bottom"),
    (26, "Punch Up 1 (L hit)", (70, 245, 99, 274), "bottom"),
    (27, "Punch Up 2 (R wind)", (182, 246, 205, 274), "bottom"),
    (28, "Punch Up 3 (R hit)", (209, 245, 238, 274), "bottom"),

    # Left punch extends forward left; keep slightly left-biased bottom alignment
    (29, "Punch Left 0 (F wind)", (66, 286, 90, 315), "bottom"),
    (30, "Punch Left 1 (F hit)", (120, 285, 148, 315), "bottom_left_reach"),
    (31, "Punch Left 2 (B wind)", (178, 286, 202, 315), "bottom"),
    (32, "Punch Left 3 (B hit)", (206, 286, 237, 315), "bottom_left_reach"),

    (33, "Curl Stage 1 (Crouch)", "custom_curl_0", "custom"),
    (34, "Curl Stage 2 (Tight Ball)", "custom_curl_1", "custom"),
    (35, "Roll V 0 (Unspiked)", "custom_roll_v0", "custom"),
    (36, "Roll V 1 (Unspiked)", "custom_roll_v1", "custom"),
    (37, "Roll H 0 (Unspiked)", "custom_roll_h0", "custom"),
    (38, "Roll H 1 (Unspiked)", "custom_roll_h1", "custom"),
    (39, "Spiked Roll V 0", "custom_spike_v0", "custom"),
    (40, "Spiked Roll V 1", "custom_spike_v1", "custom"),
    (41, "Spiked Roll H 0", "custom_spike_h0", "custom"),
    (42, "Spiked Roll H 1", "custom_spike_h1", "custom"),

    (43, "Damage Down", (63, 363, 91, 390), "bottom"),
    (44, "Damage Up", (121, 362, 149, 390), "bottom"),
    # Row8b[1] trimmed to y<390 to remove 2-px grid border artifact on sheet
    (45, "Damage Left", (95, 364, 117, 390), "bottom"),

    # Trim outer 4-px lightning tip tails so body fits cleanly inside 32x32
    (46, "Shock Down", (154, 399, 186, 431), "center"),
    (47, "Shock Up", (82, 399, 114, 431), "center"),
    (48, "Shock Left", (219, 399, 251, 431), "center"),

    (49, "Item Get", (134, 439, 164, 473), "item_get"),

    (50, "Pit Fall 0 (Flail)", "custom_pit_0", "custom"),
    (51, "Pit Fall 1 (Small)", "custom_pit_1", "custom"),
    (52, "Pit Fall 2 (Tiny)", "custom_pit_2", "custom"),
    (53, "Deep Water Sink", "custom_sink", "custom"),
]


def _quantize_rgb_to_sp7(r: int, g: int, b: int) -> int:
    """Perceptually weighted RGB match onto GORON_SP7_RGB[1..15] with hue guards."""
    # Guard pure bright yellow/gold against tan skin bleed
    if r >= 220 and g >= 165 and b <= 70:
        return 2  # Y gold
    # Guard bright lime greens
    if g > r + 35 and g > b + 20:
        if g >= 210:
            return 10  # g bright lime
        if r >= 45:
            return 11  # G leaf green
        return 9       # d deep green
    # Guard purple/violet Goron tribal tattoos
    if b > r + 5 and b > g + 25 and r >= 65:
        return 13      # P violet
    # Guard crisp white
    if r >= 230 and g >= 230 and b >= 225:
        return 1       # W white
    # Guard near-black outline
    if r <= 36 and g <= 36 and b <= 36:
        return 5       # K outline

    best_i = 5
    best_d = 1 << 30
    for idx in range(1, 16):
        pr, pg, pb = GORON_SP7_RGB[idx]
        dr = r - pr
        dg = g - pg
        db = b - pb
        # Slightly emphasize chroma separation so muted greys stay grey, reds stay red
        d = dr * dr * 3 + dg * dg * 4 + db * db * 2
        if d < best_d:
            best_d = d
            best_i = idx
    return best_i


def _crop_to_grid(src_img: Image.Image, box: tuple[int, int, int, int], align: str) -> kit.Grid:
    """Crop & align a Minish Cap Goron Link pose onto a 32x32 SP-7 index grid."""
    crop = src_img.crop(box)
    w, h = crop.size
    rows: list[list[int]] = []
    for y in range(h):
        r_idx: list[int] = []
        for x in range(w):
            px = crop.getpixel((x, y))
            if px == SOURCE_BG_RGB:
                r_idx.append(0)
            else:
                r_idx.append(_quantize_rgb_to_sp7(*px))
        rows.append(r_idx)

    if align == "item_get":
        # Remove 2 redundant middle scanlines (torso y=20, loincloth y=28) to fit 34 -> 32 cleanly
        rows = [row for yi, row in enumerate(rows) if yi not in (20, 28)]
        h = len(rows)

    grid = kit.new_grid(FRAME_SIZE, FRAME_SIZE, 0)
    if w > FRAME_SIZE or h > FRAME_SIZE:
        raise ValueError(f"Crop {box} aligned size {w}x{h} exceeds {FRAME_SIZE}x{FRAME_SIZE}")

    if align == "center":
        ox = (FRAME_SIZE - w) // 2
        oy = (FRAME_SIZE - h) // 2
    elif align == "item_get":
        ox = (FRAME_SIZE - w) // 2
        oy = max(0, FRAME_SIZE - h)
    elif align == "bottom_left_reach":
        # Keep right torso aligned near center-right while fist reaches left cleanly
        ox = max(0, (FRAME_SIZE - w) // 2 - 2)
        oy = max(0, 30 - h)
    else:  # "bottom"
        ox = (FRAME_SIZE - w) // 2
        oy = max(0, 30 - h)

    for y in range(h):
        for x in range(w):
            v = rows[y][x]
            if v:
                grid[oy + y][ox + x] = v
    return grid


def _stamp_ascii(rows: tuple[str, ...], oy: int = 0, ox: int = 0) -> kit.Grid:
    grid = kit.new_grid(FRAME_SIZE, FRAME_SIZE, 0)
    for y, line in enumerate(rows):
        for x, ch in enumerate(line):
            v = IDX.get(ch, 0)
            if v and 0 <= oy + y < FRAME_SIZE and 0 <= ox + x < FRAME_SIZE:
                grid[oy + y][ox + x] = v
    return grid


def _downsample_grid(src: kit.Grid, target_w: int, target_h: int) -> kit.Grid:
    """Nearest-sample crop of non-zero bounding box in `src` to `(target_w, target_h)`."""
    ys = [y for y in range(len(src)) if any(src[y])]
    xs = [x for y in range(len(src)) for x in range(len(src[0])) if src[y][x]]
    x0, x1 = min(xs), max(xs) + 1
    y0, y1 = min(ys), max(ys) + 1
    sw, sh = x1 - x0, y1 - y0
    out = kit.new_grid(FRAME_SIZE, FRAME_SIZE, 0)
    ox = (FRAME_SIZE - target_w) // 2
    oy = 17 - target_h // 2
    for dy in range(target_h):
        sy = y0 + int((dy + 0.5) * sh / target_h)
        for dx in range(target_w):
            sx = x0 + int((dx + 0.5) * sw / target_w)
            v = src[sy][sx]
            if v:
                out[oy + dy][ox + dx] = v
    return out


def _draw_roll_ball(
    *,
    vertical: bool,
    phase: int,
    spiked: bool,
) -> kit.Grid:
    """Procedural crisp pixel-art Goron Roll Sphere (Down/Up vs Left/Right, Unspiked vs Spiked)."""
    grid = kit.new_grid(FRAME_SIZE, FRAME_SIZE, 0)
    cx, cy = 15.5, 16.5 if spiked else 18.0
    radius = 10.0 if spiked else 10.6

    # 1. Core rocky Goron ball
    for y in range(FRAME_SIZE):
        for x in range(FRAME_SIZE):
            dx = x - cx
            dy = y - cy
            dist = math.hypot(dx, dy)
            if dist > radius + 0.6:
                continue
            if dist >= radius - 0.55:
                grid[y][x] = IDX["K"]
                continue

            ang = math.atan2(dy, dx)
            norm_y = dy / radius
            norm_x = dx / radius

            if vertical:
                # Spherical latitude projection so bands curve naturally around the boulder!
                arch_y = norm_y + 0.16 * (norm_x * norm_x)
                v_phase = -0.34 if phase == 0 else 0.34
                rel = arch_y - v_phase
                # Alternating organic rock facets on upper/lower hemisphere
                facet = (abs(int(round(norm_x * 3.2))) + int(round((arch_y + 1.0) * 2.5))) % 2
                if -0.22 <= rel <= 0.24 and abs(norm_x) <= 0.68:
                    # Tapered Minish Cap sash rolling across the front/back of the sphere
                    taper = 0.68 - abs(rel) * 0.9
                    if abs(norm_x) <= taper:
                        if norm_x < -0.15 and rel < 0.05:
                            grid[y][x] = IDX["g"]
                        elif rel > 0.10 or norm_x > 0.30:
                            grid[y][x] = IDX["d"]
                        else:
                            grid[y][x] = IDX["G"]
                    else:
                        grid[y][x] = IDX["K"]
                elif 0.24 < rel <= 0.68 and abs(norm_x) <= 0.72:
                    # Warm Goron tummy/arms tucked under the cap ridge
                    if norm_y < 0.0 and norm_x < 0.1:
                        grid[y][x] = IDX["L"]
                    elif norm_y > 0.35:
                        grid[y][x] = IDX["O"]
                    else:
                        grid[y][x] = IDX["T"]
                else:
                    # Craggy Goron rocky back plates wrapping round the sphere
                    seam = abs(((arch_y * 2.6 + (0.0 if phase == 0 else 0.5)) % 1.0) - 0.5)
                    if seam > 0.41 or (abs(abs(norm_x) - 0.38) < 0.07 and dist < radius - 1.5):
                        grid[y][x] = IDX["B"]
                    elif norm_y < -0.15 and abs(norm_x) < 0.55 and facet == 0:
                        grid[y][x] = IDX["S"]
                    elif norm_y > 0.35 or dist > radius - 1.7:
                        grid[y][x] = IDX["D"]
                    elif facet == 0:
                        grid[y][x] = IDX["T"]
                    else:
                        grid[y][x] = IDX["O"]
            else:
                # Side wheel roll: outer rocky tread segments, inner green+tan spiral wheel
                wheel_ang = ang + (phase * math.pi / 4.0)
                sector = int(math.floor(((wheel_ang + math.pi) / (2.0 * math.pi)) * 8.0)) % 8
                if dist < 5.0:
                    if dist < 2.1:
                        grid[y][x] = IDX["W"] if phase == 0 else IDX["Y"]
                    elif sector % 2 == 0:
                        grid[y][x] = IDX["g"] if dy < 0 else IDX["G"]
                    else:
                        grid[y][x] = IDX["d"]
                elif dist < 7.4:
                    grid[y][x] = IDX["L"] if (dy < 0 and dx < 2) else (IDX["T"] if sector % 2 == 0 else IDX["O"])
                else:
                    if dist >= radius - 1.4 and (sector % 2 == 0):
                        grid[y][x] = IDX["D"] if dy > 2 else IDX["B"]
                    elif sector % 2 == 0:
                        grid[y][x] = IDX["S"] if dy < 0 else IDX["O"]
                    else:
                        grid[y][x] = IDX["D"] if dy > 0 else IDX["T"]
                    seam_dist = abs(((wheel_ang + math.pi) % (math.pi / 4.0)) - (math.pi / 8.0))
                    if seam_dist > 0.33 and dist > 7.4:
                        grid[y][x] = IDX["K"]

    # 2. Spiked armor blades (golden-white gleaming Majora's Mask Goron spikes!)
    if spiked:
        if vertical:
            spike_specs = [
                (-90, 4.4 if phase == 0 else 2.8, 2.1),
                (-130, 3.0 if phase == 1 else 4.0, 1.85),
                (-50, 3.0 if phase == 1 else 4.0, 1.85),
                (180, 4.0 if phase == 0 else 2.9, 1.95),
                (0, 4.0 if phase == 0 else 2.9, 1.95),
                (140, 2.8 if phase == 0 else 3.7, 1.85),
                (40, 2.8 if phase == 0 else 3.7, 1.85),
                (90, 3.6 if phase == 1 else 2.6, 2.0),
            ]
        else:
            offset_deg = 0.0 if phase == 0 else 22.5
            spike_specs = [
                (k * 45.0 + offset_deg, 4.6 if (k % 2 == 0) else 3.2, 1.95)
                for k in range(8)
            ]

        for deg, slen, hwidth in spike_specs:
            rad = math.radians(deg)
            ux, uy = math.cos(rad), math.sin(rad)
            px, py = -uy, ux
            steps_along = int(slen * 6) + 8
            for ti in range(steps_along):
                t = ti / float(steps_along)
                r_curr = (radius - 1.1) + t * (slen + 1.3)
                half_w = (1.0 - t) * hwidth
                steps_w = int(half_w * 4) + 3
                for wi in range(-steps_w, steps_w + 1):
                    wf = (wi / float(max(1, steps_w))) * half_w
                    fx = int(round(cx + ux * r_curr + px * wf))
                    fy = int(round(cy + uy * r_curr + py * wf))
                    if not (0 <= fx < FRAME_SIZE and 0 <= fy < FRAME_SIZE):
                        continue
                    is_edge = abs(wf) >= half_w - 0.72 or t > 0.85
                    if is_edge:
                        if grid[fy][fx] == 0:
                            grid[fy][fx] = IDX["K"]
                    else:
                        if t > 0.62:
                            grid[fy][fx] = IDX["W"]
                        elif wf < 0:
                            grid[fy][fx] = IDX["Y"]
                        else:
                            grid[fy][fx] = IDX["S"] if t > 0.3 else IDX["O"]

    return grid


def _build_curl_frames() -> tuple[kit.Grid, kit.Grid]:
    """Build 2 crisp hand-authored Curl transitions (`33` crouch tuck, `34` tight sphere)."""
    curl0_rows = (
        "................................",
        "...........KKKKKK...............",
        ".........KKGGGGGGKK.............",
        "........KGGggGGGGGGK............",
        ".......KGgGSSSSSSSGdK...........",
        "......KGGSSWWWWWWSSKdK..........",
        "......KDSSWWSSSWWSSDDK..........",
        ".....KDDSSSSKKKKSSSDDDK.........",
        "....KDDDLLLTTTTTTTLLDDDK........",
        "....KDDLLTTTTTTTTTTTLDDK........",
        "...KDDLLTTPPPPPPPPPTTLDDK.......",
        "...KBBLTTTKKPPPPPKKTTTLBK.......",
        "..KBBLLTTLLLLLLLLLLLTTLLBK......",
        "..KBBLLTLLLLTTTTTLLLLTLLBK......",
        "..KBBOLLTTKLLLLLLLKTTLLOBK......",
        "..KBBBOOTTKTTTTTTTKTTTOOBK......",
        "...KBBBOOOKKKKKKKKKOOOBBK.......",
        "...KRRROOOBBBBBBBBBOOORRK.......",
        "....KMRRRKddddddddKRRRMK........",
        ".....KKKK.KddddddK.KKKK.........",
        "...........KKKKKK...............",
    )
    f33 = _stamp_ascii(curl0_rows, oy=10, ox=0)

    # Frame 34: Organic curved Goron cocoon sphere (rounded rock plates + tapered cap sash)
    grid = kit.new_grid(FRAME_SIZE, FRAME_SIZE, 0)
    cx, cy = 15.5, 19.5
    radius = 9.5
    for y in range(FRAME_SIZE):
        for x in range(FRAME_SIZE):
            dx, dy = x - cx, y - cy
            d = math.hypot(dx, dy)
            if d > radius + 0.55:
                continue
            nx, ny = dx / radius, dy / radius
            arch = ny + 0.18 * (nx * nx)
            if d >= radius - 0.65:
                grid[y][x] = IDX["K"]
            elif -0.32 <= arch <= -0.02 and abs(nx) <= 0.64:
                grid[y][x] = IDX["g"] if nx < -0.15 else (IDX["G"] if arch < -0.12 else IDX["d"])
            elif abs(arch - (-0.34)) < 0.07 and abs(nx) <= 0.66:
                grid[y][x] = IDX["K"]
            elif arch < -0.34:
                grid[y][x] = IDX["S"] if abs(nx) < 0.45 else IDX["T"]
            elif abs(nx) < 0.58 and arch < 0.42:
                grid[y][x] = IDX["L"] if arch < 0.15 else IDX["O"]
            else:
                grid[y][x] = IDX["D"] if arch > 0.5 else IDX["B"]
    return f33, grid


def _build_pit_and_sink_frames(idle_down: kit.Grid, item_get: kit.Grid) -> tuple[kit.Grid, kit.Grid, kit.Grid, kit.Grid]:
    """Generate Pit Fall (50..52) from panicking raised-fists pose and Deep Water Sink (53)."""
    # Frames 50..52 smoothly shrink the arms-raised Item Get silhouette into the abyss
    f50 = _downsample_grid(item_get, 21, 22)
    f51 = _downsample_grid(item_get, 14, 15)

    # Frame 52: Crisp 9x9 distant silhouette shrinking into darkness
    pit2 = (
        "..KKKKK..",
        ".KGGGGGK.",
        "KSSLLLSKK",
        "KLLTTTLLK",
        "KTTTOOTKK",
        ".KOgggdK.",
        "..KdddK..",
        "...KKK...",
    )
    f52 = _stamp_ascii(pit2, oy=13, ox=11)

    # Frame 53: Deep Water Sink — Goron head/shoulders submerged in churning foam ring
    f53 = kit.new_grid(FRAME_SIZE, FRAME_SIZE, 0)
    ys = [y for y in range(FRAME_SIZE) if any(idle_down[y])]
    top_y = min(ys)
    for dy in range(17):
        sy = top_y + dy
        if sy < FRAME_SIZE:
            for x in range(FRAME_SIZE):
                if idle_down[sy][x]:
                    f53[10 + dy][x] = idle_down[sy][x]
    ripple = (
        "..KW......KK..........KK......WK..",
        ".KWSSK..KWSSWK......KWSSWK..KSSWK.",
        "..KSSKWWSSSSSSWW..WWSSSSSSWWKSSK..",
        "...KKWWWWWWWWWWWWWWWWWWWWWWWWKK...",
        "....KSSSSSSSSSSSSSSSSSSSSSSSSK....",
        ".....KKKKDDDDDDDDDDDDDDDDKKKK.....",
    )
    for ry, line in enumerate(ripple):
        for rx, ch in enumerate(line):
            v = IDX.get(ch, 0)
            px = rx - 1
            if v and 0 <= px < FRAME_SIZE:
                f53[23 + ry][px] = v
    return f50, f51, f52, f53


def encode_frame_512(grid: kit.Grid) -> bytes:
    """Encode 32x32 frame into exact 512 B Goron NMI DMA block:
      +$000..$0FF (256 B -> VRAM $4000): TL top($00,$01), TR top($02,$03), BL top($04,$05), BR top($06,$07)
      +$100..$1FF (256 B -> VRAM $4100): TL bot($10,$11), TR bot($12,$13), BL bot($14,$15), BR bot($16,$17)
    """
    top_tiles = [
        (0, 0), (8, 0), (16, 0), (24, 0),
        (0, 16), (8, 16), (16, 16), (24, 16),
    ]
    bot_tiles = [
        (0, 8), (8, 8), (16, 8), (24, 8),
        (0, 24), (8, 24), (16, 24), (24, 24),
    ]
    chunks = [kit.encode_tile_4bpp(grid, ox, oy) for ox, oy in top_tiles + bot_tiles]
    out = b"".join(chunks)
    assert len(out) == FRAME_BYTES
    return out


def decode_frame_512(raw: bytes, offset: int = 0) -> kit.Grid:
    """Inverse of `encode_frame_512`: decode 512 B frame back into a 32x32 grid."""
    grid = kit.new_grid(FRAME_SIZE, FRAME_SIZE, 0)
    coords = [
        (0, 0), (8, 0), (16, 0), (24, 0),
        (0, 16), (8, 16), (16, 16), (24, 16),
        (0, 8), (8, 8), (16, 8), (24, 8),
        (0, 24), (8, 24), (16, 24), (24, 24),
    ]
    for ti, (ox, oy) in enumerate(coords):
        tile = kit.decode_tile_4bpp(raw, offset + ti * 32)
        for y in range(8):
            grid[oy + y][ox : ox + 8] = tile[y]
    return grid


def frames_to_sheet(frames: list[kit.Grid]) -> kit.Grid:
    """Arrange 54 32x32 frames into 4x14 Yaze-editable 128x448 grid."""
    if len(frames) != FRAME_COUNT:
        raise ValueError(f"Expected {FRAME_COUNT} frames, got {len(frames)}")
    sheet = kit.new_grid(EDIT_W, EDIT_H, 0)
    for idx, fgrid in enumerate(frames):
        col = idx % EDIT_COLS
        row = idx // EDIT_COLS
        ox = col * FRAME_SIZE
        oy = row * FRAME_SIZE
        for y in range(FRAME_SIZE):
            sheet[oy + y][ox : ox + FRAME_SIZE] = fgrid[y]
    return sheet


def sheet_to_frames(sheet: kit.Grid) -> list[kit.Grid]:
    """Extract 54 32x32 frames from a 128x448 Yaze-editable grid (asserting pad slots 54..55 clear)."""
    if len(sheet) != EDIT_H or len(sheet[0]) != EDIT_W:
        raise ValueError(f"Expected {EDIT_W}x{EDIT_H} sheet, got {len(sheet[0])}x{len(sheet)}")
    for pad_idx in range(FRAME_COUNT, EDIT_COLS * EDIT_ROWS):
        ox = (pad_idx % EDIT_COLS) * FRAME_SIZE
        oy = (pad_idx // EDIT_COLS) * FRAME_SIZE
        for y in range(FRAME_SIZE):
            for x in range(FRAME_SIZE):
                if sheet[oy + y][ox + x] != 0:
                    raise ValueError(f"Non-transparent pixel in trailing empty frame #{pad_idx}")
    frames: list[kit.Grid] = []
    for idx in range(FRAME_COUNT):
        ox = (idx % EDIT_COLS) * FRAME_SIZE
        oy = (idx // EDIT_COLS) * FRAME_SIZE
        fgrid = [sheet[oy + y][ox : ox + FRAME_SIZE] for y in range(FRAME_SIZE)]
        frames.append(fgrid)
    return frames


def compile_frames(frames: list[kit.Grid]) -> bytes:
    """Pack 54 frames (54 * 512 B = 27,648 B) + 1,024 B padding = 28,672 B."""
    blob = b"".join(encode_frame_512(f) for f in frames)
    pad = bytes(SHEET_BYTES - len(blob))
    out = blob + pad
    assert len(out) == SHEET_BYTES
    return out


def decompile_frames(raw_4bpp: bytes) -> list[kit.Grid]:
    if len(raw_4bpp) != SHEET_BYTES:
        raise ValueError(f"Expected {SHEET_BYTES} B compiled binary, got {len(raw_4bpp)} B")
    return [decode_frame_512(raw_4bpp, i * FRAME_BYTES) for i in range(FRAME_COUNT)]


def build_from_source(source_path: Path) -> list[kit.Grid]:
    src_img = Image.open(source_path).convert("RGB")
    frames: list[kit.Grid] = [kit.new_grid(FRAME_SIZE, FRAME_SIZE, 0)] * FRAME_COUNT

    # Extract photographic/pixel crops from GregarLink10 sheet first
    for idx, _label, spec, align in FRAME_SPECS:
        if isinstance(spec, tuple):
            frames[idx] = _crop_to_grid(src_img, spec, align)

    # Synthesize cohesive missing mechanics frames
    curl0, curl1 = _build_curl_frames()
    frames[33] = curl0
    frames[34] = curl1
    frames[35] = _draw_roll_ball(vertical=True, phase=0, spiked=False)
    frames[36] = _draw_roll_ball(vertical=True, phase=1, spiked=False)
    frames[37] = _draw_roll_ball(vertical=False, phase=0, spiked=False)
    frames[38] = _draw_roll_ball(vertical=False, phase=1, spiked=False)
    frames[39] = _draw_roll_ball(vertical=True, phase=0, spiked=True)
    frames[40] = _draw_roll_ball(vertical=True, phase=1, spiked=True)
    frames[41] = _draw_roll_ball(vertical=False, phase=0, spiked=True)
    frames[42] = _draw_roll_ball(vertical=False, phase=1, spiked=True)

    f50, f51, f52, f53 = _build_pit_and_sink_frames(frames[0], frames[49])
    frames[50] = f50
    frames[51] = f51
    frames[52] = f52
    frames[53] = f53
    return frames


def write_proof_board(frames: list[kit.Grid], out_path: Path) -> None:
    """Render 3x scaled visual contact sheet of all 54 frames with grid + labels."""
    scale = 3
    cell_w = FRAME_SIZE * scale + 24
    cell_h = FRAME_SIZE * scale + 26
    cols = 6
    rows = (FRAME_COUNT + cols - 1) // cols
    margin = 16
    hdr_h = 34
    img_w = margin * 2 + cols * cell_w
    img_h = margin * 2 + hdr_h + rows * cell_h

    canvas = Image.new("RGB", (img_w, img_h), (24, 28, 36))
    draw = ImageDraw.Draw(canvas)
    draw.text((margin, 10), "Goron Link ($0B / Bank $7B) — 54x 32x32 4BPP Proof Board", fill=(240, 224, 160))

    # Draw 16 SP-7 swatches in header
    for k, rgb in enumerate(GORON_SP7_RGB):
        sx = img_w - margin - (16 - k) * 14
        draw.rectangle([sx, 8, sx + 12, 24], fill=rgb, outline=(80, 88, 104))

    for idx, label, _spec, _align in FRAME_SPECS:
        col = idx % cols
        row = idx // cols
        x0 = margin + col * cell_w
        y0 = margin + hdr_h + row * cell_h
        # Checkerboard cell background for transparency inspection
        bx, by = x0 + 12, y0 + 2
        sz = FRAME_SIZE * scale
        draw.rectangle([bx - 1, by - 1, bx + sz, by + sz], fill=(38, 44, 56), outline=(72, 82, 98))
        # Ground baseline guide at y=30
        gy = by + 30 * scale
        draw.line([(bx, gy), (bx + sz - 1, gy)], fill=(64, 96, 72), width=1)
        fgrid = frames[idx]
        for py in range(FRAME_SIZE):
            for px in range(FRAME_SIZE):
                v = fgrid[py][px]
                if v:
                    rgb = GORON_SP7_RGB[v]
                    draw.rectangle(
                        [bx + px * scale, by + py * scale, bx + (px + 1) * scale - 1, by + (py + 1) * scale - 1],
                        fill=rgb,
                    )
        short = f"#{idx:02d} {label[:15]}"
        draw.text((x0 + 4, by + sz + 3), short, fill=(210, 218, 232))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG")


def write_all_outputs(frames: list[kit.Grid]) -> None:
    compiled = compile_frames(frames)
    sheet = frames_to_sheet(frames)
    yaze_bin = kit.encode_yaze_4bpp_sheet(sheet)
    yaze_pal = kit.encode_bgr555_pal(GORON_SP7_WORDS)

    OUT_COMPILED_4BPP.parent.mkdir(parents=True, exist_ok=True)
    OUT_COMPILED_4BPP.write_bytes(compiled)
    EDIT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_EDIT_BIN.write_bytes(yaze_bin)
    OUT_EDIT_PAL.write_bytes(yaze_pal)
    kit.save_editable_png(sheet, OUT_EDIT_PNG, GORON_SP7_RGB, include_strip=True)


def verify_all_outputs(source_path: Path | None) -> None:
    for p in (OUT_COMPILED_4BPP, OUT_EDIT_PNG, OUT_EDIT_BIN, OUT_EDIT_PAL):
        if not p.is_file():
            raise FileNotFoundError(f"Missing generated asset: {p}")

    compiled_bytes = OUT_COMPILED_4BPP.read_bytes()
    yaze_bin_bytes = OUT_EDIT_BIN.read_bytes()
    yaze_pal_bytes = OUT_EDIT_PAL.read_bytes()
    if len(compiled_bytes) != SHEET_BYTES:
        raise AssertionError(f"Compiled size {len(compiled_bytes)} != {SHEET_BYTES}")
    if len(yaze_bin_bytes) != SHEET_BYTES:
        raise AssertionError(f"Yaze .bin size {len(yaze_bin_bytes)} != {SHEET_BYTES}")
    if yaze_pal_bytes != kit.encode_bgr555_pal(GORON_SP7_WORDS):
        raise AssertionError("goron_link_yaze_palette.pal mismatch")

    png_sheet = kit.decode_editable_png(
        OUT_EDIT_PNG, expected_height=EDIT_H, fallback_palette_rgb=GORON_SP7_RGB
    )
    bin_sheet = kit.decode_yaze_4bpp_sheet(yaze_bin_bytes, expected_height=EDIT_H)
    if png_sheet != bin_sheet:
        raise AssertionError("Editable PNG pixel grid != goron_link_yaze_4bpp.bin")

    compiled_from_sheet = compile_frames(sheet_to_frames(png_sheet))
    if compiled_from_sheet != compiled_bytes:
        raise AssertionError("Editable PNG round-trip != goron_link_frames.4bpp")

    if source_path is not None and source_path.is_file():
        expected_compiled = compile_frames(build_from_source(source_path))
        if expected_compiled != compiled_bytes:
            raise AssertionError("goron_link_frames.4bpp out of sync with build_from_source()")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--source", type=Path, default=DEFAULT_SOURCE_SHEET, help="Source Minish Cap Goron Link PNG")
    ap.add_argument("--from-png", type=Path, help="Rebuild compiled .4bpp/.bin from Yaze-editable PNG")
    ap.add_argument("--from-yaze-4bpp", type=Path, help="Rebuild compiled .4bpp/PNG from Yaze 128x448 .bin")
    ap.add_argument("--preview", type=Path, help="Write proof board PNG to this path")
    ap.add_argument("--check", action="store_true", help="Verify round-trip and source sync without modifying files")
    args = ap.parse_args(argv)

    if args.check:
        verify_all_outputs(args.source if args.source.is_file() else None)
        print(f"OK: {OUT_COMPILED_4BPP.name} ({SHEET_BYTES} B, {FRAME_COUNT} frames) round-trip verified.")
        if args.preview:
            write_proof_board(decompile_frames(OUT_COMPILED_4BPP.read_bytes()), args.preview)
            print(f"Wrote preview board: {args.preview}")
        return 0

    if args.from_png:
        sheet = kit.decode_editable_png(
            args.from_png, expected_height=EDIT_H, fallback_palette_rgb=GORON_SP7_RGB
        )
        frames = sheet_to_frames(sheet)
    elif args.from_yaze_4bpp:
        sheet = kit.decode_yaze_4bpp_sheet(args.from_yaze_4bpp.read_bytes(), expected_height=EDIT_H)
        frames = sheet_to_frames(sheet)
    else:
        if not args.source.is_file():
            raise FileNotFoundError(f"Source Goron Link PNG not found: {args.source}")
        frames = build_from_source(args.source)

    write_all_outputs(frames)
    verify_all_outputs(None if (args.from_png or args.from_yaze_4bpp) else args.source)
    print(f"Generated {OUT_COMPILED_4BPP} + Yaze editable bundle ({FRAME_COUNT} frames, {SHEET_BYTES} B).")

    if args.preview:
        write_proof_board(frames, args.preview)
        print(f"Wrote preview board: {args.preview}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
