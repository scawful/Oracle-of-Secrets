#!/usr/bin/env python3
"""Perceptual color-theory palette synthesizer for Oracle of Secrets dungeons.

Maps each dungeon and Kalyxo regional cave to its actual ROM overworld
exterior biome (verified from /private/tmp/oos-phase2-20261128/oos168x.sfc),
synthesizes SNES BGR555 3BPP 7-tone ramps in Oklab/Oklch space with hue shifting
and monotonic lightness, enforces wall-vs-floor and door/interactable figure-
ground separation without muddy olive collapse, and renders harmony swatch
sheets plus ready-to-splice JSON blocks for Gate 3 audition boards.
"""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_JSON_OUT = REPO_ROOT / "Data/graphics/mcgfx_catalog/exterior_color_theory.json"

# Fixed CaveOfFlames1 lava palette (CGRAM Row 7 LO, slots 75..81) inside Shrine of Power.
SHRINE_OF_POWER_LAVA_ROW7: tuple[int, ...] = (
    0x044D,
    0x0872,
    0x0CB9,
    0x0D5D,
    0x123F,
    0x231F,
    0x4FBF,
)

# Verified Toadstool Woods grass slots inside D1 Row 3 HI (first=23 -> indices 24 and 27).
# Phase 2 preserved vanilla $19C6/$2669; Phase 3 replaces them with toned-down organic moss/fern pairs.
D1_PRESERVED_GRASS_SLOTS: dict[int, int] = {
    1: 0x19C6,  # global word 24 (legacy vanilla deep moss grass)
    4: 0x2669,  # global word 27 (legacy vanilla bright neon turf)
}

# Phase 3 D1 alternate animated water Row 7 LO palettes:
# [0..3] (words 75..78) = muted stone/peat shore border; [4..6] (words 79..81) = 3 animated water shades.
D1_WATER_ALTERNATES: dict[str, dict[str, Any]] = {
    "woodland_spring_teal_blue": {
        "label": "Woodland Spring Teal-Blue Water",
        "rationale": (
            "Cool dappled forest-spring cerulean/teal water ([4..6] words 79..81) inside muted "
            "woodland pebble-earth coping ([0..3] words 75..78); cleanly separated from moss grass & bark."
        ),
        "row7_lo": (0x1084, 0x18E7, 0x254A, 0x2DCE, 0x4DA5, 0x6288, 0x7770),
    },
    "deep_shaded_emerald_teal": {
        "label": "Deep Shaded Canopy Emerald-Teal Water",
        "rationale": (
            "Shaded deep grotto emerald-teal spring water ([4..6] words 79..81) contrasting dark "
            "red-toadstool & terracotta masonry without bright royal-blue pool glare."
        ),
        "row7_lo": (0x1084, 0x18E6, 0x2149, 0x29CC, 0x4563, 0x5A65, 0x6F6D),
    },
}

# Nov 22 RAMP_MOSSY_STONE (from build_d1_proto.py) audited for muddy yellow-olive collapse.
NOV22_RAMP_MOSSY_STONE_RGB: tuple[tuple[int, int, int], ...] = (
    (24, 24, 16),
    (48, 56, 32),
    (72, 80, 48),
    (104, 112, 64),
    (136, 144, 88),
    (168, 176, 112),
    (200, 208, 144),
)

# Existing D6 kit words (from Dungeons/Data/kits/d6_goron_*.kit.json) audited for low door/wall contrast.
EXISTING_D6_RAMPS: dict[str, dict[str, tuple[int, ...]]] = {
    "d6_goron_timber": {
        "walls_row5": (0x10A6, 0x14E9, 0x214C, 0x29B0, 0x2E12, 0x3674, 0x42B7),
        "doors_row2": (0x14A6, 0x18E9, 0x214B, 0x29AE, 0x2E11, 0x3653, 0x3E76),
        "lower_row3": (0x10A6, 0x14E9, 0x1D4C, 0x25AE, 0x2DF1, 0x3A54, 0x4296),
        "floor_accent": (0x0843, 0x10A7, 0x190B, 0x216F, 0x14C8, 0x29B1, 0x190C),
    },
    "d6_goron_faceted": {
        "walls_row5": (0x18A6, 0x20EB, 0x252D, 0x2D90, 0x31F1, 0x3E53, 0x4675),
        "doors_row2": (0x14A5, 0x1CC9, 0x252C, 0x296E, 0x31D0, 0x3A33, 0x4675),
        "lower_row3": (0x14A5, 0x1CC9, 0x210B, 0x296E, 0x31CF, 0x3631, 0x4274),
    },
}

# Verified vanilla/ROM base palettes relevant to cave & D6 isolation audits.
CAVE_PALETTE_AUDITS: dict[str, dict[str, Any]] = {
    "vanilla_18_kalyxo_grottos": {
        "rom_pal_id": "0x0C ($18)",
        "rooms": [
            "0x03C", "0x0E0", "0x0E1", "0x0E2", "0x0E8", "0x0EA", "0x0ED", "0x0F0",
            "0x0F1", "0x0F8", "0x0F9", "0x0FA", "0x0FD", "0x0FE", "0x0FF", "0x10A", "0x10C",
        ],
        "walls_row5": (0x1085, 0x14C9, 0x18EB, 0x212E, 0x2DB2, 0x4298, 0x67BF),
        "row7_lo": (0x14A5, 0x0C72, 0x109C, 0x11FF, 0x4D27, 0x61EC, 0x7E4E),
        "finding": "Shared across 17 regional hill/field grottos; Row 5 washes pale cream near doors and Row 7 LO carries sky-blue tail artifacts ($4D27/$61EC/$7E4E).",
    },
    "vanilla_02_oasis_caves": {
        "rom_pal_id": "0x01 ($02)",
        "rooms": ["0x0E6", "0x0E7", "0x11B"],
        "walls_row5": (0x0C86, 0x10C8, 0x190A, 0x214C, 0x3635, 0x4B1C, 0x6FBF),
        "row7_lo": (0x1463, 0x6507, 0x6949, 0x7F51, 0x44E7, 0x5D69, 0x7E4F),
        "finding": "Tail Cave Route & Rock Heart Piece caves; Row 7 LO carries live fairy-oasis blue water and must remain preserved.",
    },
    "vanilla_0E_half_magic_shared_d6": {
        "rom_pal_id": "0x07 ($0E)",
        "rooms": ["0x0E3 (and vanilla D6)"],
        "finding": "Room 0x0E3 shares base pal_id 0x07 ($0E) with D6; expanded palette IDs (like 0x1A) isolate D6 Goron Mines edits from breaking 0x0E3.",
    },
}


def clamp_int(val: int, lo: int = 0, hi: int = 255) -> int:
    return lo if val < lo else hi if val > hi else val


def parse_hex_word(word: str | int) -> int:
    """Parse a '$XXXX' or '0xXXXX' or integer BGR555 word into 0..0x7FFF."""
    if isinstance(word, int):
        return word & 0x7FFF
    cleaned = word.strip().lstrip("$")
    base = 16
    if cleaned.lower().startswith("0x"):
        cleaned = cleaned[2:]
    return int(cleaned, base) & 0x7FFF


def format_hex_word(word: int) -> str:
    """Format a 15-bit BGR555 word as '$XXXX'."""
    return f"${word & 0x7FFF:04X}"


def bgr555_to_srgb(word: int | str) -> tuple[int, int, int]:
    """Expand 15-bit SNES BGR555 word to exact 8-bit sRGB channels."""
    w = parse_hex_word(word) if isinstance(word, str) else (word & 0x7FFF)
    r5 = w & 0x1F
    g5 = (w >> 5) & 0x1F
    b5 = (w >> 10) & 0x1F
    return (
        (r5 << 3) | (r5 >> 2),
        (g5 << 3) | (g5 >> 2),
        (b5 << 3) | (b5 >> 2),
    )


def srgb_to_bgr555(r: int, g: int, b: int) -> int:
    """Quantize 8-bit sRGB channels to nearest 15-bit SNES BGR555 word."""
    r5 = (clamp_int(int(round(r))) * 31 + 127) // 255
    g5 = (clamp_int(int(round(g))) * 31 + 127) // 255
    b5 = (clamp_int(int(round(b))) * 31 + 127) // 255
    return ((b5 & 0x1F) << 10) | ((g5 & 0x1F) << 5) | (r5 & 0x1F)


def srgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return f"#{clamp_int(rgb[0]):02X}{clamp_int(rgb[1]):02X}{clamp_int(rgb[2]):02X}"


def bgr555_to_hex(word: int | str) -> str:
    return srgb_to_hex(bgr555_to_srgb(word))


def hex_to_srgb(hex_color: str) -> tuple[int, int, int]:
    s = hex_color.strip().lstrip("#")
    if len(s) != 6:
        raise ValueError(f"Expected 6-digit hex color, got {hex_color!r}")
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


def srgb_to_linear(c_norm: float) -> float:
    """IEC 61966-2-1 sRGB inverse companding."""
    if c_norm <= 0.04045:
        return c_norm / 12.92
    return ((c_norm + 0.055) / 1.055) ** 2.4


def linear_to_srgb(c_lin: float) -> float:
    """IEC 61966-2-1 sRGB forward companding."""
    if c_lin <= 0.0:
        return 0.0
    if c_lin >= 1.0:
        return 1.0
    if c_lin <= 0.0031308:
        return 12.92 * c_lin
    return 1.055 * (c_lin ** (1.0 / 2.4)) - 0.055


def relative_luminance(rgb: tuple[int, int, int]) -> float:
    """WCAG 2.1 relative luminance in [0.0, 1.0]."""
    r = srgb_to_linear(rgb[0] / 255.0)
    g = srgb_to_linear(rgb[1] / 255.0)
    b = srgb_to_linear(rgb[2] / 255.0)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(rgb1: tuple[int, int, int], rgb2: tuple[int, int, int]) -> float:
    """WCAG 2.1 luminance contrast ratio in [1.0, 21.0]."""
    l1 = relative_luminance(rgb1)
    l2 = relative_luminance(rgb2)
    hi, lo = (l1, l2) if l1 >= l2 else (l2, l1)
    return (hi + 0.05) / (lo + 0.05)


def srgb_to_oklab(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    """Convert 8-bit sRGB to perceptual Oklab (L in [0..1], a, b)."""
    r = srgb_to_linear(rgb[0] / 255.0)
    g = srgb_to_linear(rgb[1] / 255.0)
    b = srgb_to_linear(rgb[2] / 255.0)

    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b

    l_ = math.copysign(abs(l) ** (1.0 / 3.0), l)
    m_ = math.copysign(abs(m) ** (1.0 / 3.0), m)
    s_ = math.copysign(abs(s) ** (1.0 / 3.0), s)

    return (
        0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
        1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
        0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_,
    )


def _oklab_to_linear_rgb(L: float, a: float, b: float) -> tuple[float, float, float]:
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b

    l = l_ * l_ * l_
    m = m_ * m_ * m_
    s = s_ * s_ * s_

    return (
        +4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
        -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
        -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s,
    )


def oklab_to_srgb(L: float, a: float, b: float) -> tuple[int, int, int]:
    """Convert Oklab to in-gamut 8-bit sRGB, preserving L and hue via chroma bisection."""
    L_c = max(0.0, min(1.0, L))
    lin = _oklab_to_linear_rgb(L_c, a, b)
    if min(lin) < -1e-5 or max(lin) > 1.0 + 1e-5:
        lo, hi = 0.0, 1.0
        for _ in range(20):
            mid = 0.5 * (lo + hi)
            test = _oklab_to_linear_rgb(L_c, a * mid, b * mid)
            if min(test) >= 0.0 and max(test) <= 1.0:
                lo = mid
            else:
                hi = mid
        lin = _oklab_to_linear_rgb(L_c, a * lo, b * lo)

    return tuple(
        clamp_int(int(round(linear_to_srgb(max(0.0, min(1.0, c))) * 255.0)))
        for c in lin
    )


def oklab_to_oklch(L: float, a: float, b: float) -> tuple[float, float, float]:
    """Convert Oklab to cylindrical Oklch (L, C, hue_deg in [0, 360))."""
    C = math.hypot(a, b)
    h = math.degrees(math.atan2(b, a)) % 360.0 if C > 1e-7 else 0.0
    return (L, C, h)


def oklch_to_oklab(L: float, C: float, h_deg: float) -> tuple[float, float, float]:
    """Convert Oklch (L, C, hue_deg) to Oklab (L, a, b)."""
    rad = math.radians(h_deg % 360.0)
    return (L, C * math.cos(rad), C * math.sin(rad))


def srgb_to_oklch(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    return oklab_to_oklch(*srgb_to_oklab(rgb))


def oklch_to_srgb(L: float, C: float, h_deg: float) -> tuple[int, int, int]:
    return oklab_to_srgb(*oklch_to_oklab(L, C, h_deg))


def srgb_to_hsl(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    """Convert 8-bit sRGB to HSL (h in [0, 360), s in [0, 1], l in [0, 1])."""
    r, g, b = rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0
    cmax = max(r, g, b)
    cmin = min(r, g, b)
    delta = cmax - cmin
    l = 0.5 * (cmax + cmin)
    if delta < 1e-9:
        return (0.0, 0.0, l)
    s = delta / (1.0 - abs(2.0 * l - 1.0))
    if cmax == r:
        h = 60.0 * (((g - b) / delta) % 6.0)
    elif cmax == g:
        h = 60.0 * (((b - r) / delta) + 2.0)
    else:
        h = 60.0 * (((r - g) / delta) + 4.0)
    return (h % 360.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, l)))


def hsl_to_srgb(h_deg: float, s: float, l: float) -> tuple[int, int, int]:
    """Convert HSL (h in [0, 360), s, l in [0, 1]) to 8-bit sRGB."""
    s = max(0.0, min(1.0, s))
    l = max(0.0, min(1.0, l))
    c = (1.0 - abs(2.0 * l - 1.0)) * s
    h_prime = (h_deg % 360.0) / 60.0
    x = c * (1.0 - abs((h_prime % 2.0) - 1.0))
    m = l - 0.5 * c
    if 0.0 <= h_prime < 1.0:
        r1, g1, b1 = c, x, 0.0
    elif 1.0 <= h_prime < 2.0:
        r1, g1, b1 = x, c, 0.0
    elif 2.0 <= h_prime < 3.0:
        r1, g1, b1 = 0.0, c, x
    elif 3.0 <= h_prime < 4.0:
        r1, g1, b1 = 0.0, x, c
    elif 4.0 <= h_prime < 5.0:
        r1, g1, b1 = x, 0.0, c
    else:
        r1, g1, b1 = c, 0.0, x
    return (
        clamp_int(int(round((r1 + m) * 255.0))),
        clamp_int(int(round((g1 + m) * 255.0))),
        clamp_int(int(round((b1 + m) * 255.0))),
    )


def oklab_delta_e(rgb1: tuple[int, int, int], rgb2: tuple[int, int, int]) -> float:
    """Euclidean perceptual distance in Oklab space."""
    l1, a1, b1 = srgb_to_oklab(rgb1)
    l2, a2, b2 = srgb_to_oklab(rgb2)
    return math.sqrt((l1 - l2) ** 2 + (a1 - a2) ** 2 + (b1 - b2) ** 2)


def angular_diff_deg(h1: float, h2: float) -> float:
    """Smallest absolute angular difference in degrees [0, 180]."""
    d = abs((h1 - h2) % 360.0)
    return 360.0 - d if d > 180.0 else d


def is_olive_mud(rgb: tuple[int, int, int]) -> bool:
    """Detect muddy yellow-olive collapse typical of naive darkened greens.

    Flags midtones where Oklch hue sits in the yellow-olive band (96..130 deg)
    with non-trivial chroma and flat R~G/low-B compression (G >= R >= 0.72*G).
    """
    L, C, h = srgb_to_oklch(rgb)
    if L < 0.22 or L > 0.78 or C < 0.024:
        return False
    if not (96.0 <= h <= 130.0):
        return False
    r, g, b = rgb
    return g >= r and r >= int(0.72 * g) and (g - b) >= 16


def count_olive_mud_tones(colors: list[int] | tuple[int, ...] | list[tuple[int, int, int]]) -> int:
    """Count olive-collapsed tones across BGR555 words or sRGB tuples."""
    count = 0
    for c in colors:
        rgb = bgr555_to_srgb(c) if isinstance(c, (int, str)) else c
        if is_olive_mud(rgb):
            count += 1
    return count


def interpolate_hue_deg(
    h_start: float,
    h_end: float,
    t: float,
    via: str = "away_from_olive",
) -> float:
    """Interpolate hue along the shortest circular arc (breaking near-180 ties away from olive).

    Never wraps around a >180 deg backwards arc for ordinary within-family shifts.
    Only breaks near-opposite (>=165 deg) transitions away from 113 deg olive.
    """
    h0 = h_start % 360.0
    h1 = h_end % 360.0
    ccw_delta = (h1 - h0) % 360.0
    cw_delta = ccw_delta - 360.0  # in [-360, 0)
    short_delta = ccw_delta if ccw_delta <= 180.0 else cw_delta

    if via == "ccw":
        delta = ccw_delta
    elif via == "cw":
        delta = cw_delta
    elif via == "away_from_olive" and abs(short_delta) >= 165.0:
        mid_ccw = (h0 + 0.5 * ccw_delta) % 360.0
        mid_cw = (h0 + 0.5 * cw_delta) % 360.0
        delta = (
            ccw_delta
            if angular_diff_deg(mid_ccw, 113.0) >= angular_diff_deg(mid_cw, 113.0)
            else cw_delta
        )
    else:
        delta = short_delta

    return (h0 + t * delta) % 360.0


def _interpolate_oklab_chroma_hue(
    L: float,
    h0: float,
    C0: float,
    h1: float,
    C1: float,
    u: float,
    chroma_val: float,
    via: str,
) -> tuple[float, float, float]:
    """Interpolate Oklab cleanly, switching to Cartesian (a, b) on wide >105 deg shifts."""
    if angular_diff_deg(h0, h1) > 105.0:
        _, a0, b0 = oklch_to_oklab(L, C0, h0)
        _, a1, b1 = oklch_to_oklab(L, C1, h1)
        return (L, a0 + u * (a1 - a0), b0 + u * (b1 - b0))
    h_target = interpolate_hue_deg(h0, h1, u, via=via)
    return oklch_to_oklab(L, chroma_val, h_target)


def quantize_oklab_to_bgr555(
    L: float,
    a: float,
    b: float,
    min_L: float = 0.0,
    max_L: float = 1.0,
    avoid_olive: bool = True,
) -> int:
    """Quantize target Oklab color onto the 5-bit SNES lattice cleanly.

    Searches the 5x5x5 neighbor lattice around direct sRGB quantization so
    low-lightness tones remain strictly monotonic and avoid olive mud traps.
    """
    ideal_rgb = oklab_to_srgb(L, a, b)
    base_w = srgb_to_bgr555(*ideal_rgb)
    r0 = base_w & 0x1F
    g0 = (base_w >> 5) & 0x1F
    b0 = (base_w >> 10) & 0x1F

    best_w: int | None = None
    best_cost = float("inf")
    _, ideal_C, ideal_h = oklab_to_oklch(L, a, b)

    for dr in (-2, -1, 0, 1, 2):
        r5 = r0 + dr
        if not (0 <= r5 <= 31):
            continue
        for dg in (-2, -1, 0, 1, 2):
            g5 = g0 + dg
            if not (0 <= g5 <= 31):
                continue
            for db in (-2, -1, 0, 1, 2):
                b5 = b0 + db
                if not (0 <= b5 <= 31):
                    continue
                if r5 == 0 and g5 == 0 and b5 == 0:
                    continue  # Never emit index-0 black ($0000) inside a 7-tone ramp
                w = (b5 << 10) | (g5 << 5) | r5
                cand_rgb = bgr555_to_srgb(w)
                cL, ca, cb = srgb_to_oklab(cand_rgb)
                if cL < min_L or cL > max_L:
                    continue
                if avoid_olive and is_olive_mud(cand_rgb):
                    continue
                _, cC, ch = oklab_to_oklch(cL, ca, cb)
                de = math.sqrt((cL - L) ** 2 + (ca - a) ** 2 + (cb - b) ** 2)
                hue_pen = (
                    0.0005 * min(cC, ideal_C) * angular_diff_deg(ch, ideal_h)
                    if ideal_C > 0.02
                    else 0.0
                )
                cost = de + hue_pen
                if cost < best_cost:
                    best_cost = cost
                    best_w = w

    if best_w is not None:
        return best_w

    # Fallback without strict L upper cap if lattice neighborhood was constrained,
    # still obeying min_L monotonicity and non-zero word.
    for w_fallback in _ordered_5bit_candidates(r0, g0, b0):
        cL, _, _ = srgb_to_oklab(bgr555_to_srgb(w_fallback))
        if cL >= min_L and (not avoid_olive or not is_olive_mud(bgr555_to_srgb(w_fallback))):
            return w_fallback
    return max(base_w, 0x0421)


def _ordered_5bit_candidates(r0: int, g0: int, b0: int) -> list[int]:
    cands: list[tuple[int, int]] = []
    for dr in range(-3, 4):
        for dg in range(-3, 4):
            for db in range(-3, 4):
                r5, g5, b5 = r0 + dr, g0 + dg, b0 + db
                if 0 <= r5 <= 31 and 0 <= g5 <= 31 and 0 <= b5 <= 31 and (r5 or g5 or b5):
                    dist2 = dr * dr + dg * dg + db * db
                    cands.append((dist2, (b5 << 10) | (g5 << 5) | r5))
    cands.sort(key=lambda x: (x[0], x[1]))
    return [w for _, w in cands]


@dataclass(frozen=True)
class RampSpec:
    """Declarative perceptual specification for a 7-tone SNES 3BPP ramp."""

    L_stops: tuple[float, float, float, float, float, float, float]
    hue_shadow: float
    hue_mid: float
    hue_high: float
    C_shadow: float
    C_mid: float
    C_high: float
    hue_path: str = "away_from_olive"
    avoid_olive: bool = True
    min_step_L: float = 0.042
    role_note: str = ""


def synthesize_ramp(spec: RampSpec) -> list[int]:
    """Synthesize a 7-word monotonic BGR555 ramp from a perceptual RampSpec."""
    if len(spec.L_stops) != 7:
        raise ValueError(f"Expected 7 L_stops, got {len(spec.L_stops)}")
    words: list[int] = []
    prev_L = 0.0
    for idx in range(7):
        t = idx / 6.0
        L_target = spec.L_stops[idx]
        if t <= 0.5:
            u = t / 0.5
            # Smooth chroma rise from shadow to rich midtone body
            C_target = spec.C_shadow + (spec.C_mid - spec.C_shadow) * math.sin(u * math.pi * 0.5)
            La, a, b = _interpolate_oklab_chroma_hue(
                L_target,
                spec.hue_shadow,
                spec.C_shadow,
                spec.hue_mid,
                spec.C_mid,
                u,
                C_target,
                spec.hue_path,
            )
        else:
            u = (t - 0.5) / 0.5
            C_target = spec.C_mid + (spec.C_high - spec.C_mid) * (u ** 1.15)
            La, a, b = _interpolate_oklab_chroma_hue(
                L_target,
                spec.hue_mid,
                spec.C_mid,
                spec.hue_high,
                spec.C_high,
                u,
                C_target,
                spec.hue_path,
            )
        min_allowed_L = (prev_L + spec.min_step_L) if idx > 0 else 0.12
        # Reserve enough headroom for remaining tones to rise monotonically.
        remaining = 6 - idx
        max_allowed_L = min(0.985, 0.99 - remaining * spec.min_step_L)
        if min_allowed_L > max_allowed_L:
            min_allowed_L = prev_L + 0.025

        w = quantize_oklab_to_bgr555(
            La,
            a,
            b,
            min_L=min_allowed_L,
            max_L=max_allowed_L,
            avoid_olive=spec.avoid_olive,
        )
        words.append(w)
        prev_L, _, _ = srgb_to_oklab(bgr555_to_srgb(w))
    return words


def synthesize_accent_ramp(
    base_hue: float,
    high_hue: float,
    shadow_hue: float | None = None,
    L_stops: tuple[float, float, float, float, float, float, float] = (
        0.18, 0.30, 0.43, 0.56, 0.68, 0.78, 0.87
    ),
    C_shadow: float = 0.045,
    C_mid: float = 0.135,
    C_high: float = 0.095,
    hue_path: str = "away_from_olive",
    avoid_olive: bool = True,
) -> list[int]:
    """Synthesize a high-clarity door/stair/lock interactable accent ramp."""
    h_sh = shadow_hue if shadow_hue is not None else (base_hue - 18.0) % 360.0
    spec = RampSpec(
        L_stops=L_stops,
        hue_shadow=h_sh,
        hue_mid=base_hue,
        hue_high=high_hue,
        C_shadow=C_shadow,
        C_mid=C_mid,
        C_high=C_high,
        hue_path=hue_path,
        avoid_olive=avoid_olive,
    )
    return synthesize_ramp(spec)


def analyze_ramp(words: list[int] | tuple[int, ...]) -> dict[str, Any]:
    """Compute perceptual & hardware audit statistics for a 7-word BGR555 ramp."""
    rgbs = [bgr555_to_srgb(w) for w in words]
    oklchs = [srgb_to_oklch(rgb) for rgb in rgbs]
    Ls = [x[0] for x in oklchs]
    Cs = [x[1] for x in oklchs]
    hs = [x[2] for x in oklchs]
    diffs = [Ls[i + 1] - Ls[i] for i in range(len(Ls) - 1)]
    return {
        "words": [format_hex_word(w) for w in words],
        "srgb_hex": [srgb_to_hex(rgb) for rgb in rgbs],
        "oklab_L": [round(L, 4) for L in Ls],
        "oklch_C": [round(C, 4) for C in Cs],
        "oklch_h_deg": [round(h, 1) for h in hs],
        "is_monotonic_L": all(d > 0.0 for d in diffs),
        "min_L_step": round(min(diffs), 4) if diffs else 0.0,
        "max_L_step": round(max(diffs), 4) if diffs else 0.0,
        "hue_shift_deg": round(angular_diff_deg(hs[0], hs[-1]), 1),
        "mean_chroma": round(sum(Cs) / len(Cs), 4),
        "olive_mud_count": count_olive_mud_tones(words),
    }


def pair_contrast_metrics(
    ramp_a: list[int] | tuple[int, ...],
    ramp_b: list[int] | tuple[int, ...],
) -> dict[str, float]:
    """Measure Oklab separation and value/hue contrast between two 7-tone ramps."""
    rgbs_a = [bgr555_to_srgb(w) for w in ramp_a]
    rgbs_b = [bgr555_to_srgb(w) for w in ramp_b]
    body = slice(2, 6)  # core midtone surface colors
    de_body = [oklab_delta_e(a, b) for a, b in zip(rgbs_a[body], rgbs_b[body])]
    de_all = [oklab_delta_e(a, b) for a, b in zip(rgbs_a, rgbs_b)]
    l_a = [srgb_to_oklab(c)[0] for c in rgbs_a[body]]
    l_b = [srgb_to_oklab(c)[0] for c in rgbs_b[body]]
    mean_dL = abs(sum(l_a) / len(l_a) - sum(l_b) / len(l_b))
    h_a = srgb_to_oklch(rgbs_a[3])[2]
    h_b = srgb_to_oklch(rgbs_b[3])[2]
    return {
        "midtone_mean_delta_e": round(sum(de_body) / len(de_body), 4),
        "full_mean_delta_e": round(sum(de_all) / len(de_all), 4),
        "midtone_abs_dL": round(mean_dL, 4),
        "midtone_hue_sep_deg": round(angular_diff_deg(h_a, h_b), 1),
    }


@dataclass(frozen=True)
class ExteriorBiome:
    key: str
    label: str
    ow_maps: list[str]
    entrances: list[str]
    dungeon_rooms: list[str]
    base_pal_ids: list[str]
    swatches: list[dict[str, str]]
    theme_summary: str


@dataclass(frozen=True)
class AuditionSpec:
    palette_id: str
    group: str
    biome_key: str
    target_kit_or_profile: str
    title: str
    polarity: str
    rationale: str
    walls_row5: RampSpec
    doors_row2: RampSpec
    lower_row3: RampSpec
    floor_accent: RampSpec
    exterior_ref_words: tuple[int, int, int, int, int]
    system: str = "kalyxo_light_world"
    preserve_d1_grass: bool = False
    is_shrine_of_power: bool = False
    d1_grass_pair: tuple[int, int] | None = None
    water_key: str | None = None
    bark_kit_specs: dict[str, RampSpec] | None = None
    kit_notes: str = ""


EXTERIOR_BIOMES: list[ExteriorBiome] = [
    ExteriorBiome(
        key="D1_mushroom_grotto",
        label="D1 Mushroom Grotto <-> Toadstool Woods",
        ow_maps=["0x10 (Toadstool Woods N)", "0x2A (Toadstool Woods S)"],
        entrances=["0x26 -> room 0x04A"],
        dungeon_rooms=["0x04A", "0x03A", "0x03B", "0x01A", "0x00A"],
        base_pal_ids=["0x08 ($10)"],
        swatches=[
            {"word": "$19C6", "role": "Deep Toadstool Moss"},
            {"word": "$2669", "role": "Lit Moss Turf"},
            {"word": "$216E", "role": "Walnut Bark"},
            {"word": "$2952", "role": "Coral Toadstool Cap"},
            {"word": "$0A1A", "role": "Golden Spore Amber"},
        ],
        theme_summary=(
            "Dense moss-green turf ($19C6/$2669), warm walnut/cedar bark ($216E/$29F3), "
            "and coral-red & golden-amber fungal accents ($2952/$0A1A). No flat yellow-olive."
        ),
    ),
    ExteriorBiome(
        key="D2_tail_palace",
        label="D2 Tail Palace <-> Tail Pond",
        ow_maps=["0x2F (Tail Palace)", "0x2D (Tail Pond)", "0x2E (Tail Approach)"],
        entrances=["0x15 -> room 0x05F"],
        dungeon_rooms=["0x05F", "0x04F", "0x03F", "0x07E", "0x07F"],
        base_pal_ids=["0x06 ($0C)"],
        swatches=[
            {"word": "$4200", "role": "Deep Pond Teal"},
            {"word": "$5587", "role": "Cobalt Water"},
            {"word": "$366E", "role": "Lilystone Sage"},
            {"word": "$3A95", "role": "Sunlit Shore Buff"},
            {"word": "$510F", "role": "Palace Banner Plum"},
        ],
        theme_summary=(
            "Wet blue-teal pond & cobalt moat ($4200/$5587) framing weathered lilystone sage "
            "($366E) against warm sunlit shore buff ($3A95) and Tail Palace plum accents."
        ),
    ),
    ExteriorBiome(
        key="D3_kalyxo_castle",
        label="D3 Kalyxo Castle / Prison <-> Castle Keep",
        ow_maps=["0x0B (Kalyxo Castle Grounds)"],
        entrances=["0x28/0x2A/0x2B/0x32 -> 0x056/0x058/0x059/0x055", "0x0A -> 0x068"],
        dungeon_rooms=["0x055", "0x056", "0x058", "0x059", "0x068"],
        base_pal_ids=["0x02 ($04)", "0x11 ($22)"],
        swatches=[
            {"word": "$73DF", "role": "Ivory Keep Stone"},
            {"word": "$5B19", "role": "Parchment Ashlar"},
            {"word": "$39CD", "role": "Cool Dungeon Slate"},
            {"word": "$2D77", "role": "Royal Rose Crimson"},
            {"word": "$26BD", "role": "Crest Gold"},
        ],
        theme_summary=(
            "Warm ivory-limestone keep upper works ($73DF/$5B19) paired with cool iron-slate "
            "prison floors ($39CD) and royal rose-crimson/gold castle trim."
        ),
    ),
    ExteriorBiome(
        key="D4_zora_temple",
        label="D4 Zora Temple <-> Zora Coast / Sunken City",
        ow_maps=["0x1E (Zora Falls)", "0x90 (East Kalyxo)", "0xA0 (Zora Coast)"],
        entrances=["0x25 -> room 0x028", "0x4E -> room 0x10B"],
        dungeon_rooms=["0x028", "0x018", "0x008", "0x10B"],
        base_pal_ids=["0x0B ($16)"],
        swatches=[
            {"word": "$3D26", "role": "Cascade Indigo"},
            {"word": "$5587", "role": "Zora Falls Blue"},
            {"word": "$25AB", "role": "Wet Tidal Sea-Moss"},
            {"word": "$4717", "role": "Sunlit Coral Stone"},
            {"word": "$2952", "role": "Reef Coral Trim"},
        ],
        theme_summary=(
            "Cascade indigo-blue falls ($3D26/$5587) meeting tidal sea-moss masonry ($25AB), "
            "weathered coral limestone ($4717), and warm reef-coral accents."
        ),
    ),
    ExteriorBiome(
        key="D5_glacia_estate",
        label="D5 Glacia Estate <-> Snowpeak / Frostpeak",
        ow_maps=["0x06 (Snowpeak Summit)", "0x05 (Frost Approaches)"],
        entrances=["0x34 -> room 0x0DB"],
        dungeon_rooms=["0x0DB", "0x0CB", "0x0BB", "0x0AB"],
        base_pal_ids=["0x0A ($14)", "0x05 ($0A)"],
        swatches=[
            {"word": "$2525", "role": "Frost Basalt Slate"},
            {"word": "$3DE8", "role": "Glacial Teal Crag"},
            {"word": "$62F0", "role": "Frozen Ice Blue"},
            {"word": "$7BDC", "role": "Snowpeak Rim"},
            {"word": "$2192", "role": "Hearth Cedar Bridge"},
        ],
        theme_summary=(
            "Frost-teal crag & glacial ice blues ($3DE8/$62F0/$7BDC) contrasted with "
            "warm cedar timber manor trim ($2192) and hearth-brass doors."
        ),
    ),
    ExteriorBiome(
        key="D6_goron_mines",
        label="D6 Goron Mines <-> Red Rock / Mt. Goron",
        ow_maps=["0x36 (Red Rock / Mt. Goron)"],
        entrances=["0x27 -> room 0x098"],
        dungeon_rooms=["0x098", "0x088", "0x078", "0x069", "0x077", "0x097"],
        base_pal_ids=["0x07 ($0E)", "0x1A (d6_goron_timber)"],
        swatches=[
            {"word": "$14AD", "role": "Deep Ironstone Cliff"},
            {"word": "$1D13", "role": "Redrock Terracotta"},
            {"word": "$2618", "role": "Copper Mesa Rim"},
            {"word": "$19F3", "role": "Ochre Mine Timber"},
            {"word": "$535B", "role": "Canyon Buff Sand"},
        ],
        theme_summary=(
            "Oxidized ironstone & redrock cliffs ($14AD/$1D13/$2618), dark basalt shadows, "
            "and ochre-gold mine timber/metal fixtures ($19F3/$2656) over canyon sand."
        ),
    ),
    ExteriorBiome(
        key="D8_aether_spire",
        label="D8 Aether Spire <-> Sky / Wind Ruins",
        ow_maps=["0x87 (Aether Peak)", "0x8C (Cloud Sea)", "0x84 (Wind Tribe)", "0x94"],
        entrances=["0x29 -> room 0x090", "0x71 -> room 0x0F7"],
        dungeon_rooms=["0x090", "0x080", "0x070", "0x0F7"],
        base_pal_ids=["0x0F ($1E)", "0x10 ($20)"],
        swatches=[
            {"word": "$58E7", "role": "Twilight Indigo Spire"},
            {"word": "$61F0", "role": "Aether Violet Stone"},
            {"word": "$7BDC", "role": "Cloud Ivory Marble"},
            {"word": "$7ECF", "role": "High Sky Azure"},
            {"word": "$32BC", "role": "Wind Tribe Gold"},
        ],
        theme_summary=(
            "Twilight violet-indigo masonry ($58E7/$61F0), cloud-ivory marble ($7BDC), "
            "sky azure ($7ECF), and Wind Tribe burnished solar gold ($32BC/$479F)."
        ),
    ),
    ExteriorBiome(
        key="shrine_of_power",
        label="Shrine of Power <-> Volcanic Caldera",
        ow_maps=["0xB0 (Lyra Volcanic Caldera)", "0x36 (Red Rock Approach)"],
        entrances=["0x09/0x0B/0x03/0x05 -> 0x084/0x083/0x076/0x086"],
        dungeon_rooms=["0x073", "0x074", "0x075", "0x076", "0x083", "0x084", "0x085", "0x086"],
        base_pal_ids=["0x0C ($18)", "0x1B (shrine_power_lava)"],
        swatches=[
            {"word": "$1D13", "role": "Caldera Redrock"},
            {"word": "$25CF", "role": "Volcanic Ochre Shelf"},
            {"word": "$3D26", "role": "Caldera Deep Cobalt"},
            {"word": "$36DB", "role": "Gilded Shrine Trim"},
            {"word": "$123F", "role": "CaveOfFlames1 Magma"},
        ],
        theme_summary=(
            "High-energy CaveOfFlames1 magma Row 7 ($044D..$4FBF) demands cool or muted "
            "figure-ground separation: obsidian/ash-red/umber/sandstone walls & dark caldera floors."
        ),
    ),
    ExteriorBiome(
        key="kalyxo_regional_caves",
        label="Kalyxo Regional Caves <-> Light World Hills & Coast",
        ow_maps=["0x0A, 0x0B, 0x0D, 0x15, 0x16, 0x18, 0x1D, 0x23, 0x25, 0x2D, 0x2E, 0x30, 0x36, 0x91, 0xA6, 0xA8"],
        entrances=["21 Light/Special OW cave rooms (see regional audit)"],
        dungeon_rooms=[
            "0x03C", "0x0E0-0x0E3", "0x0E6-0x0E8", "0x0EA", "0x0ED", "0x0F0-0x0F1",
            "0x0F8-0x0FA", "0x0FD-0x0FF", "0x10A", "0x10C", "0x11B",
        ],
        base_pal_ids=["0x0C ($18)", "0x01 ($02)", "0x07 ($0E for 0x0E3)"],
        swatches=[
            {"word": "$39CE", "role": "Hillside Limestone"},
            {"word": "$5B19", "role": "Dry Meadow Buff"},
            {"word": "$21AF", "role": "Warm Loam Soil"},
            {"word": "$2669", "role": "Grotto Moss"},
            {"word": "$7F51", "role": "Fairy Oasis Water ($02)"},
        ],
        theme_summary=(
            "Warm Light World limestone/earth walls ($39CE/$21AF), deep loam floors, "
            "moss/copper-timber door accents, and preserved Row 7 fairy oasis water in $02."
        ),
    ),
    ExteriorBiome(
        key="LW_root_nexus",
        label="Light World Root Nexus <-> Maku Tree Grove (SNES/MC)",
        ow_maps=["0x80 (Old Maku Tree Grove / House)", "0x2A (Maku Meadow edge)"],
        entrances=["0x02 (ow_idx 0x2D on 0x80) -> 0x012"],
        dungeon_rooms=["0x012", "0x022", "0x135", "0x136", "0x137", "0x138", "0x139", "0x13A"],
        base_pal_ids=["0x11 (pal=17 / hos_timber_a sync $87 row $1C)"],
        swatches=[
            {"word": "$21D1", "role": "Ancient Heartwood"},
            {"word": "$535B", "role": "Warm Sanctum Plaster"},
            {"word": "$3AE4", "role": "Maku Canopy Emerald"},
            {"word": "$1D82", "role": "Deep Sacred Foliage"},
            {"word": "$19F3", "role": "Amber Root Lantern"},
        ],
        theme_summary=(
            "Strictly Light World SNES/MC system separate from Eon Abyss GBC: luminous Maku emerald "
            "canopy ($3AE4/$1D82), warm golden heartwood bark ($21D1/$535B), and sacred amber trim."
        ),
    ),
    ExteriorBiome(
        key="abyss_jabu_jabu",
        label="Eon Abyss GBC: Inside Lord Jabu-Jabu <-> Underwater Sanctuary",
        ow_maps=["0x7A (Jabu Sanctuary)", "0x75 (Reef Court)", "0x70 (Coral Depths)"],
        entrances=["0x9E (Jabu Maw on OW 0x7A) -> 0x130..0x134, 0x140..0x144"],
        dungeon_rooms=["0x130", "0x131", "0x132", "0x133", "0x134", "0x140", "0x141", "0x142", "0x143", "0x144"],
        base_pal_ids=["Dungeon $20 / room pal=9 ($12) + eon_jabu_data CGRAM"],
        swatches=[
            {"word": "$1800", "role": "Abyssal Trench Indigo"},
            {"word": "$5526", "role": "Underwater Reef Cobalt"},
            {"word": "$76AB", "role": "Bioluminescent Sea Glint"},
            {"word": "$0515", "role": "Jabu Hide / Coral Plum"},
            {"word": "$0E9F", "role": "Maw Amber Gill Highlight"},
        ],
        theme_summary=(
            "Underwater GBC bio-dungeon anchored in OW 0x7A cobalt-indigo water ($1800/$5526) "
            "contrasting plum-violet organic walls and coral/gold maw sphincter doors."
        ),
    ),
    ExteriorBiome(
        key="abyss_fortress_of_secrets",
        label="Eon Abyss GBC: Fortress of Secrets <-> Abyss Citadel & Finale",
        ow_maps=["0x4B (Fortress Courtyard)", "0x46 (Endgame Route)", "0x56 (Crimson Border)", "0x58"],
        entrances=["0x37 -> 0x00C (plus 0x010/0x00D/0x002/0x08C..0x09D)"],
        dungeon_rooms=[
            "0x00C", "0x01C", "0x04C", "0x05C", "0x06B", "0x06C", "0x06D", "0x04D", "0x05D",
            "0x07B", "0x07C", "0x07D", "0x08B", "0x08C", "0x08D", "0x09B", "0x09C", "0x09D",
            "0x00D", "0x01D", "0x02D", "0x03D", "0x000", "0x010", "0x002",
        ],
        base_pal_ids=["abyss_gbc_interiors ($EE styles: onox, rites, fire, frost, kydreeok, finale)"],
        swatches=[
            {"word": "$14A5", "role": "Obsidian Citadel Iron"},
            {"word": "$21D1", "role": "Weathered Bronze Wall"},
            {"word": "$228D", "role": "Blighted Turf Green"},
            {"word": "$086D", "role": "Volcanic Perimeter"},
            {"word": "$3F5E", "role": "Triforce Sacred Gold"},
        ],
        theme_summary=(
            "Dark GBC iron-obsidian fortress walls and midnight-slate/indigo floors framing Beat 1 Rites, "
            "Beat 2 Kydreeok, and Beat 3 Royal Triforce Gold finale contrast."
        ),
    ),
    ExteriorBiome(
        key="abyss_dream_root",
        label="Eon Abyss GBC: Dream Root (Eon Maku) <-> OW 0x5A Moon Grove",
        ow_maps=["0x5A (Eon Dream Root / Girl Maku Sanctuary)"],
        entrances=["OW 0x5A -> OOSR $014C (Eon Maku Tree interior)"],
        dungeon_rooms=["0x14C"],
        base_pal_ids=["OOSR $014C / GBC Dream Root style"],
        swatches=[
            {"word": "$3D26", "role": "Twin Moon Pool Cobalt"},
            {"word": "$2A04", "role": "Dream Canopy Jade"},
            {"word": "$190C", "role": "Shadowed Root Bark"},
            {"word": "$1E6E", "role": "Golden Meadow Moss"},
            {"word": "$7BDC", "role": "Moon-Pearl Accent"},
        ],
        theme_summary=(
            "Distinct from Light World Root Nexus: cool twilight plum-ebony root bark against deep "
            "dream-pool indigo floors ($3D26) and pale moon-pearl shrine doors."
        ),
    ),
    ExteriorBiome(
        key="abyss_goron_volcanic",
        label="Eon Abyss GBC: Eon Goron (0x5E) & Volcanic Caves (0x43/0x4B)",
        ow_maps=["0x5E (Lupo / Eon Goron Mt.)", "0x43 (Abyss Lava Lands W)", "0x4B (Lava Citadel)"],
        entrances=["0x5A -> 0x112 (Eon Goron)", "0x4F/0x2D/0x24/0x18/0x19 -> 0x004..0x024, 0x0D0"],
        dungeon_rooms=["0x004", "0x013", "0x014", "0x015", "0x023", "0x024", "0x0AC", "0x112"],
        base_pal_ids=["abyss_gbc ($EE volcanic / cave styles)"],
        swatches=[
            {"word": "$5671", "role": "Lupo Ash-Blue Slate"},
            {"word": "$5A54", "role": "Twilight Lavender Ash"},
            {"word": "$2192", "role": "Eon Goron Redrock"},
            {"word": "$086D", "role": "Quenched Magma Basalt"},
            {"word": "$19FF", "role": "Abyssal Lava Orange"},
        ],
        theme_summary=(
            "Eon Goron pairs OW 0x5E ash-lavender slate floors with warm terracotta stone; Volcanic caves "
            "quench walls to deep garnet-obsidian so orange Subrosia magma glows cleanly."
        ),
    ),
    ExteriorBiome(
        key="abyss_houses_caves",
        label="Eon Abyss GBC: Houses, Windmill, Caves, Origins & Fire Fairy",
        ow_maps=["0x40 (Shrine of Origins)", "0x58/0x63/0x76 (Abyss Village)", "0x4D/0x70"],
        entrances=["0x76->0x005", "0x63->0x116", "0x33->0x0C9", "0x3C/0x0F/0x10/0x4A/0x57->houses"],
        dungeon_rooms=[
            "0x005", "0x116", "0x0C9", "0x00F", "0x01F", "0x0F4", "0x0F5", "0x100", "0x102",
            "0x107", "0x110", "0x11C", "0x122", "0x0D0", "0x0D1", "0x0D2", "0x0F6", "0x10E",
            "0x114", "0x117", "0x11E", "0x123", "0x124", "0x125",
        ],
        base_pal_ids=["abyss_gbc ($EC house/windmill/palace, $EE cave)"],
        swatches=[
            {"word": "$45EE", "role": "Origins Steel Slate"},
            {"word": "$0A1A", "role": "Shrine Pyramid Gold"},
            {"word": "$216E", "role": "Village Walnut Timber"},
            {"word": "$5587", "role": "Canal Cobalt"},
            {"word": "$1E6E", "role": "Mossy Grotto Edge"},
        ],
        theme_summary=(
            "Harmonized GBC house wood/plaster, cool mossy-indigo Abyss caves, and Origins/Fire Fairy "
            "Ages-palace teal & solar gold."
        ),
    ),
    ExteriorBiome(
        key="LW_witch_hut",
        label="Witch's Hut <-> Interior5.png Plum-Bark & Toadstool Woods",
        ow_maps=["0x0D (Current Potion Shop)", "0x22 (Proposed Toadstool Woods East)"],
        entrances=["0x4C -> room 0x109"],
        dungeon_rooms=["0x109"],
        base_pal_ids=["0x05 ($0A)", "MCGFX/Interior5.png bark kit"],
        swatches=[
            {"word": "$1409", "role": "Deep Twilight Plum Shadow"},
            {"word": "$30CA", "role": "Interior5 Plum-Violet Bark"},
            {"word": "$3573", "role": "Mauve Rose-Bark Midtone"},
            {"word": "$3259", "role": "Golden Herb/Plank Rim"},
            {"word": "$2669", "role": "Toadstool Woods Moss"},
        ],
        theme_summary=(
            "Grounded directly in MCGFX/Interior5.png Witch's Hut plum-mauve hollow tree bark "
            "($30CA/$3573) paired with Toadstool Woods twilight moss and warm herb/plank accents."
        ),
    ),
    ExteriorBiome(
        key="LW_houses",
        label="Light World Houses <-> Kalyxo Village / Coast / Ranch Exteriors",
        ow_maps=["0x33 (Loom/Maku Beach)", "0x00 (Kalyxo Village N)", "0x0E (Library)", "0x23 (Ranch)"],
        entrances=["0x01->0x104", "0x3E/0x4B->0x101/0x108", "0x5D->0x11A", "0x49/0x61->0x107/0x119"],
        dungeon_rooms=["0x101", "0x104", "0x107", "0x108", "0x119", "0x11A"],
        base_pal_ids=["0x15 ($2A)", "0x16 ($2C)", "0x02 ($04)"],
        swatches=[
            {"word": "$3639", "role": "Warm Cottage Cedar"},
            {"word": "$4F5E", "role": "Sunlit Plaster Cream"},
            {"word": "$4640", "role": "Coastal Teal Rug"},
            {"word": "$5AF4", "role": "Library Sage Wall"},
            {"word": "$2A99", "role": "Ranch Harvest Pine"},
        ],
        theme_summary=(
            "Cozy Minish Cap interiors (minish_inside_01..05) matched to Kalyxo Coast/Beach, "
            "Village/Library, and Pastoral Ranch exteriors."
        ),
    ),
]


AUDITION_SPECS: list[AuditionSpec] = [
    # ------------------------------------------------------------------
    # 1. D1 Nov 8 d1_grotto_v6 (3 Toadstool Woods harmonized palettes)
    # ------------------------------------------------------------------
    AuditionSpec(
        palette_id="d1_v6_tw_spores_bark",
        group="d1_grotto_v6",
        biome_key="D1_mushroom_grotto",
        target_kit_or_profile="d1_grotto_v6",
        title="D1 v6 #1: Toadstool Spores & Bark",
        polarity="recessed_floor",
        rationale=(
            "Echoes Toadstool Woods walnut bark ($216E/$29F3) on beveled walls with cool plum-slate "
            "crevice shadows and crisp spore-cream rims; dark forest-slate floor recesses cleanly "
            "under Link and grass ($19C6/$2669); golden gill-amber doors signal DFR1 interactables."
        ),
        walls_row5=RampSpec(
            L_stops=(0.16, 0.25, 0.36, 0.47, 0.58, 0.69, 0.78),
            hue_shadow=336.0,
            hue_mid=34.0,
            hue_high=56.0,
            C_shadow=0.026,
            C_mid=0.068,
            C_high=0.044,
        ),
        doors_row2=RampSpec(
            L_stops=(0.20, 0.34, 0.48, 0.62, 0.74, 0.84, 0.92),
            hue_shadow=44.0,
            hue_mid=74.0,
            hue_high=92.0,
            C_shadow=0.048,
            C_mid=0.148,
            C_high=0.095,
        ),
        lower_row3=RampSpec(
            L_stops=(0.15, 0.22, 0.30, 0.38, 0.46, 0.54, 0.62),
            hue_shadow=225.0,
            hue_mid=182.0,
            hue_high=155.0,
            C_shadow=0.018,
            C_mid=0.042,
            C_high=0.032,
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.32, 0.41, 0.50, 0.59, 0.68),
            hue_shadow=240.0,
            hue_mid=172.0,
            hue_high=152.0,
            C_shadow=0.020,
            C_mid=0.055,
            C_high=0.040,
        ),
        exterior_ref_words=(0x19C6, 0x2669, 0x216E, 0x2952, 0x0A1A),
        preserve_d1_grass=True,
        kit_notes="Git 03bf048be->58f679258: lock Row3 HI [1]=$19C6,[4]=$2669 for grass; use doors_row2 only when DFR1 doors replace vanilla Row2 tiles.",
    ),
    AuditionSpec(
        palette_id="d1_v6_tw_moss_grove",
        group="d1_grotto_v6",
        biome_key="D1_mushroom_grotto",
        target_kit_or_profile="d1_grotto_v6",
        title="D1 v6 #2: Toadstool Moss Grove",
        polarity="recessed_floor",
        rationale=(
            "Crisp emerald-moss masonry swinging from cool indigo-teal shadows (208 deg) through "
            "true forest emerald (152 deg -> 144 deg, staying clear of yellow-olive), grounded over "
            "dark roasted soil floors and coral-red mushroom cap doors (26 deg split complement)."
        ),
        walls_row5=RampSpec(
            L_stops=(0.17, 0.27, 0.38, 0.50, 0.61, 0.72, 0.82),
            hue_shadow=208.0,
            hue_mid=154.0,
            hue_high=142.0,
            C_shadow=0.032,
            C_mid=0.088,
            C_high=0.055,
            hue_path="shortest",
        ),
        doors_row2=RampSpec(
            L_stops=(0.19, 0.31, 0.44, 0.56, 0.67, 0.78, 0.87),
            hue_shadow=8.0,
            hue_mid=28.0,
            hue_high=48.0,
            C_shadow=0.050,
            C_mid=0.135,
            C_high=0.092,
        ),
        lower_row3=RampSpec(
            L_stops=(0.15, 0.21, 0.28, 0.35, 0.43, 0.51, 0.59),
            hue_shadow=340.0,
            hue_mid=36.0,
            hue_high=56.0,
            C_shadow=0.018,
            C_mid=0.044,
            C_high=0.032,
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.23, 0.31, 0.39, 0.47, 0.56, 0.65),
            hue_shadow=215.0,
            hue_mid=165.0,
            hue_high=146.0,
            C_shadow=0.022,
            C_mid=0.058,
            C_high=0.042,
            hue_path="shortest",
        ),
        exterior_ref_words=(0x19C6, 0x2669, 0x216E, 0x2952, 0x0A1A),
        preserve_d1_grass=True,
        kit_notes="Emerald-moss stone complements coral toadstool doors without olive midtone mud.",
    ),
    AuditionSpec(
        palette_id="d1_v6_tw_toadstool_amber",
        group="d1_grotto_v6",
        biome_key="D1_mushroom_grotto",
        target_kit_or_profile="d1_grotto_v6",
        title="D1 v6 #3: Toadstool Cap & Amber",
        polarity="recessed_floor",
        rationale=(
            "Sun-warmed terracotta toadstool-cap stone ($2952/$1CED lineage) shifting from plum-umber "
            "shadows to warm sandstone mortar over deep teal-pine floors; luminous honey-gold doors "
            "give instant stair/keyhole/doorway separation."
        ),
        walls_row5=RampSpec(
            L_stops=(0.17, 0.27, 0.39, 0.51, 0.62, 0.73, 0.83),
            hue_shadow=332.0,
            hue_mid=26.0,
            hue_high=48.0,
            C_shadow=0.032,
            C_mid=0.088,
            C_high=0.055,
        ),
        doors_row2=RampSpec(
            L_stops=(0.20, 0.33, 0.46, 0.59, 0.71, 0.81, 0.90),
            hue_shadow=45.0,
            hue_mid=74.0,
            hue_high=92.0,
            C_shadow=0.048,
            C_mid=0.145,
            C_high=0.095,
        ),
        lower_row3=RampSpec(
            L_stops=(0.15, 0.22, 0.29, 0.37, 0.45, 0.53, 0.61),
            hue_shadow=225.0,
            hue_mid=168.0,
            hue_high=148.0,
            C_shadow=0.020,
            C_mid=0.048,
            C_high=0.036,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.32, 0.40, 0.49, 0.57, 0.66),
            hue_shadow=335.0,
            hue_mid=24.0,
            hue_high=42.0,
            C_shadow=0.020,
            C_mid=0.052,
            C_high=0.036,
        ),
        exterior_ref_words=(0x19C6, 0x2669, 0x216E, 0x2952, 0x0A1A),
        preserve_d1_grass=True,
        kit_notes="Pairs directly with OW 0x10 red soil and golden mushroom lanterns.",
    ),
    # ------------------------------------------------------------------
    # 1B. D1 Phase 3 Overhaul (Red Toadstool + Toned-Down Grass + Water Alternates)
    # ------------------------------------------------------------------
    AuditionSpec(
        palette_id="d1_p3_red_toadstool_crimson",
        group="d1_phase3_toadstool",
        biome_key="D1_mushroom_grotto",
        target_kit_or_profile="d1_grotto_v6 / minish_dungeon_01",
        title="D1 P3 #1: Red Toadstool & Lush Moss",
        polarity="recessed_floor",
        rationale=(
            "Phase 3 approved D1 look matching OW 0x10 red toadstool caps ($2952/$1CED): rich "
            "crimson-terracotta grotto masonry (336->38 deg) over cool dark forest-loam floor "
            "(232->158 deg), replacing neon $19C6/$2669 turf with velvety lush moss-fern grass and "
            "weathered bark-bronze doors (0 floor/water bleed)."
        ),
        walls_row5=RampSpec(
            L_stops=(0.15, 0.24, 0.34, 0.44, 0.55, 0.65, 0.75),
            hue_shadow=334.0,
            hue_mid=14.0,
            hue_high=38.0,
            C_shadow=0.036,
            C_mid=0.095,
            C_high=0.056,
        ),
        doors_row2=RampSpec(
            L_stops=(0.19, 0.32, 0.46, 0.60, 0.72, 0.82, 0.90),
            hue_shadow=44.0,
            hue_mid=70.0,
            hue_high=88.0,
            C_shadow=0.022,
            C_mid=0.052,
            C_high=0.032,
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.19, 0.25, 0.32, 0.39, 0.46, 0.54),
            hue_shadow=232.0,
            hue_mid=185.0,
            hue_high=158.0,
            C_shadow=0.020,
            C_mid=0.042,
            C_high=0.030,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.32, 0.41, 0.50, 0.59, 0.68),
            hue_shadow=340.0,
            hue_mid=28.0,
            hue_high=50.0,
            C_shadow=0.020,
            C_mid=0.050,
            C_high=0.034,
        ),
        exterior_ref_words=(0x2952, 0x1CED, 0x216E, 0x19C6, 0x0A1A),
        d1_grass_pair=(
            quantize_oklab_to_bgr555(*oklch_to_oklab(0.38, 0.066, 148.0)),
            quantize_oklab_to_bgr555(*oklch_to_oklab(0.49, 0.075, 144.0)),
        ),
        water_key="deep_shaded_emerald_teal",
        kit_notes="Replaces neon $19C6/$2669 grass in Row3 HI [24,27]; pairs with deep_shaded_emerald_teal Row7 water.",
    ),
    AuditionSpec(
        palette_id="d1_p3_spore_terracotta_bark",
        group="d1_phase3_toadstool",
        biome_key="D1_mushroom_grotto",
        target_kit_or_profile="d1_grotto_v6 / minish_dungeon_01",
        title="D1 P3 #2: Spore Terracotta & Pine Turf",
        polarity="recessed_floor",
        rationale=(
            "Warm clay-terracotta mushroom stem & spore masonry (344->52 deg) grounding shaded "
            "pine-slate floor (218->154 deg), paired with shaded pine-fern interior grass and crisp "
            "limestone-bronze temple doors (clean Row 2 isolation)."
        ),
        walls_row5=RampSpec(
            L_stops=(0.16, 0.26, 0.37, 0.48, 0.60, 0.70, 0.80),
            hue_shadow=344.0,
            hue_mid=26.0,
            hue_high=52.0,
            C_shadow=0.032,
            C_mid=0.082,
            C_high=0.050,
        ),
        doors_row2=RampSpec(
            L_stops=(0.17, 0.28, 0.40, 0.52, 0.64, 0.75, 0.85),
            hue_shadow=228.0,
            hue_mid=188.0,
            hue_high=166.0,
            C_shadow=0.022,
            C_mid=0.044,
            C_high=0.028,
            hue_path="shortest",
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.19, 0.25, 0.32, 0.39, 0.46, 0.54),
            hue_shadow=222.0,
            hue_mid=176.0,
            hue_high=154.0,
            C_shadow=0.020,
            C_mid=0.042,
            C_high=0.030,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.32, 0.41, 0.50, 0.59, 0.68),
            hue_shadow=342.0,
            hue_mid=34.0,
            hue_high=56.0,
            C_shadow=0.020,
            C_mid=0.048,
            C_high=0.034,
        ),
        exterior_ref_words=(0x2952, 0x1CED, 0x216E, 0x19C6, 0x0A1A),
        d1_grass_pair=(
            quantize_oklab_to_bgr555(*oklch_to_oklab(0.37, 0.064, 154.0)),
            quantize_oklab_to_bgr555(*oklch_to_oklab(0.48, 0.072, 146.0)),
        ),
        water_key="woodland_spring_teal_blue",
        kit_notes="Limestone-bronze doors avoid Row 2 yellow-gold floor checkerboard bleed.",
    ),
    AuditionSpec(
        palette_id="d1_p3_toadstool_bark_fern",
        group="d1_phase3_toadstool",
        biome_key="D1_mushroom_grotto",
        target_kit_or_profile="d1_grotto_v6 / minish_dungeon_01",
        title="D1 P3 #3: Toadstool Bark & Soft Sage",
        polarity="recessed_floor",
        rationale=(
            "Deep roasted Toadstool chestnut-bark walls (336->58 deg) framing shaded indigo-fern "
            "floor (225->156 deg) and soft lichen-sage interior grass (clear of muddy olive collapse) "
            "with weathered crimson-cap copper doors."
        ),
        walls_row5=RampSpec(
            L_stops=(0.15, 0.24, 0.35, 0.45, 0.56, 0.66, 0.76),
            hue_shadow=336.0,
            hue_mid=38.0,
            hue_high=60.0,
            C_shadow=0.026,
            C_mid=0.068,
            C_high=0.044,
        ),
        doors_row2=RampSpec(
            L_stops=(0.19, 0.32, 0.46, 0.60, 0.72, 0.83, 0.91),
            hue_shadow=40.0,
            hue_mid=66.0,
            hue_high=84.0,
            C_shadow=0.022,
            C_mid=0.046,
            C_high=0.030,
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.19, 0.25, 0.31, 0.38, 0.45, 0.53),
            hue_shadow=228.0,
            hue_mid=182.0,
            hue_high=156.0,
            C_shadow=0.020,
            C_mid=0.042,
            C_high=0.030,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.32, 0.40, 0.49, 0.58, 0.67),
            hue_shadow=340.0,
            hue_mid=36.0,
            hue_high=58.0,
            C_shadow=0.018,
            C_mid=0.046,
            C_high=0.032,
        ),
        exterior_ref_words=(0x2952, 0x1CED, 0x216E, 0x19C6, 0x0A1A),
        d1_grass_pair=(
            quantize_oklab_to_bgr555(*oklch_to_oklab(0.39, 0.056, 136.0)),
            quantize_oklab_to_bgr555(*oklch_to_oklab(0.50, 0.064, 134.0)),
        ),
        water_key="woodland_spring_teal_blue",
        kit_notes="Soft lichen-sage turf harmonizes with chestnut bark and woodland spring water.",
    ),
    AuditionSpec(
        palette_id="d1_p3_deepwood_mineral_stone",
        group="d1_phase3_toadstool",
        biome_key="D1_mushroom_grotto",
        target_kit_or_profile="minish_dungeon_01 / DeepwoodShrine alt",
        title="D1 P3 #4: Deepwood Stone & Fern",
        polarity="recessed_floor",
        rationale=(
            "Minish-Dungeon / Deepwood Shrine mineral stone alternative for D1: cool slate-moss "
            "masonry (215->150 deg, 0 olive mud) over dark roasted umber-loam floor (345->50 deg), "
            "paired with shaded forest-moss grass and weathered crimson-terracotta stone doors."
        ),
        walls_row5=RampSpec(
            L_stops=(0.16, 0.25, 0.35, 0.46, 0.56, 0.67, 0.77),
            hue_shadow=216.0,
            hue_mid=168.0,
            hue_high=150.0,
            C_shadow=0.030,
            C_mid=0.072,
            C_high=0.046,
            hue_path="shortest",
        ),
        doors_row2=RampSpec(
            L_stops=(0.17, 0.29, 0.41, 0.54, 0.66, 0.77, 0.86),
            hue_shadow=10.0,
            hue_mid=26.0,
            hue_high=50.0,
            C_shadow=0.038,
            C_mid=0.084,
            C_high=0.052,
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.19, 0.25, 0.32, 0.39, 0.46, 0.54),
            hue_shadow=345.0,
            hue_mid=32.0,
            hue_high=52.0,
            C_shadow=0.018,
            C_mid=0.042,
            C_high=0.030,
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.32, 0.41, 0.50, 0.59, 0.68),
            hue_shadow=215.0,
            hue_mid=164.0,
            hue_high=148.0,
            C_shadow=0.020,
            C_mid=0.050,
            C_high=0.036,
            hue_path="shortest",
        ),
        exterior_ref_words=(0x2952, 0x1CED, 0x216E, 0x19C6, 0x0A1A),
        d1_grass_pair=(
            quantize_oklab_to_bgr555(*oklch_to_oklab(0.36, 0.068, 156.0)),
            quantize_oklab_to_bgr555(*oklch_to_oklab(0.47, 0.076, 148.0)),
        ),
        water_key="deep_shaded_emerald_teal",
        kit_notes="Includes Minish-Dungeon/Deepwood cool stone option with mushroom terracotta doors & emerald-teal water.",
    ),
    # ------------------------------------------------------------------
    # 2. D1 Nov 22 Option B minish_dungeon_01 (3 darker non-olive palettes)
    # ------------------------------------------------------------------
    AuditionSpec(
        palette_id="d1_optb_dark_walnut_spore",
        group="d1_option_b_minish",
        biome_key="D1_mushroom_grotto",
        target_kit_or_profile="minish_dungeon_01",
        title="D1 Opt-B #1: Dark Walnut & Spore",
        polarity="recessed_floor",
        rationale=(
            "Replaces Nov 22 muddy olive RAMP_MOSSY_STONE with moody dark walnut bark masonry "
            "(L 0.16..0.74, shadow 342 deg plum-charcoal -> mid 38 deg roasted chestnut -> rim 58 deg) "
            "over darker slate-loam floors and luminous spore-amber DFR1 doors. Zero olive mud."
        ),
        walls_row5=RampSpec(
            L_stops=(0.16, 0.25, 0.35, 0.46, 0.56, 0.66, 0.75),
            hue_shadow=342.0,
            hue_mid=38.0,
            hue_high=58.0,
            C_shadow=0.024,
            C_mid=0.068,
            C_high=0.046,
        ),
        doors_row2=RampSpec(
            L_stops=(0.19, 0.31, 0.44, 0.57, 0.69, 0.80, 0.88),
            hue_shadow=36.0,
            hue_mid=68.0,
            hue_high=88.0,
            C_shadow=0.048,
            C_mid=0.145,
            C_high=0.095,
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.20, 0.26, 0.33, 0.40, 0.47, 0.54),
            hue_shadow=238.0,
            hue_mid=205.0,
            hue_high=175.0,
            C_shadow=0.016,
            C_mid=0.036,
            C_high=0.028,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.15, 0.22, 0.29, 0.37, 0.45, 0.53, 0.61),
            hue_shadow=345.0,
            hue_mid=40.0,
            hue_high=60.0,
            C_shadow=0.018,
            C_mid=0.048,
            C_high=0.035,
        ),
        exterior_ref_words=(0x19C6, 0x2669, 0x216E, 0x2952, 0x0A1A),
        preserve_d1_grass=True,
        kit_notes="Option B minish_dungeon_01 slot layout: splice Row5 HI first=53, Row2 doors first=0/8, lock Row3 [24]=$19C6 & [27]=$2669, keep Row7 water.",
    ),
    AuditionSpec(
        palette_id="d1_optb_deep_pine_slate",
        group="d1_option_b_minish",
        biome_key="D1_mushroom_grotto",
        target_kit_or_profile="minish_dungeon_01",
        title="D1 Opt-B #2: Deep Pine & Cool Slate",
        polarity="recessed_floor",
        rationale=(
            "Dark shaded cavern atmosphere inspired by Toadstool Woods canopy shadows: cool "
            "blue-slate shadow (218 deg) shifting cleanly into crisp dark spruce/pine (158->146 deg, "
            "never crossing into 96..130 deg olive mud) over dark bark-loam floors and red-cap doors."
        ),
        walls_row5=RampSpec(
            L_stops=(0.16, 0.24, 0.34, 0.44, 0.54, 0.64, 0.74),
            hue_shadow=218.0,
            hue_mid=162.0,
            hue_high=146.0,
            C_shadow=0.028,
            C_mid=0.072,
            C_high=0.048,
            hue_path="shortest",
        ),
        doors_row2=RampSpec(
            L_stops=(0.19, 0.31, 0.44, 0.56, 0.68, 0.79, 0.87),
            hue_shadow=5.0,
            hue_mid=25.0,
            hue_high=44.0,
            C_shadow=0.052,
            C_mid=0.140,
            C_high=0.095,
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.20, 0.26, 0.33, 0.40, 0.47, 0.54),
            hue_shadow=345.0,
            hue_mid=34.0,
            hue_high=52.0,
            C_shadow=0.018,
            C_mid=0.040,
            C_high=0.030,
        ),
        floor_accent=RampSpec(
            L_stops=(0.15, 0.22, 0.30, 0.38, 0.46, 0.54, 0.62),
            hue_shadow=215.0,
            hue_mid=165.0,
            hue_high=148.0,
            C_shadow=0.020,
            C_mid=0.052,
            C_high=0.038,
            hue_path="shortest",
        ),
        exterior_ref_words=(0x19C6, 0x2669, 0x216E, 0x2952, 0x0A1A),
        preserve_d1_grass=True,
        kit_notes="Solves muddy olive by anchoring midtones in cool evergreen pine (158..162 deg) against warm bark floor.",
    ),
    AuditionSpec(
        palette_id="d1_optb_umbrage_cedar_moss",
        group="d1_option_b_minish",
        biome_key="D1_mushroom_grotto",
        target_kit_or_profile="minish_dungeon_01",
        title="D1 Opt-B #3: Umbrage Cedar & Pine Moss",
        polarity="recessed_floor",
        rationale=(
            "Deep plum-cedar shaded brick (340->28 deg) harmonizing with OW 0x10 red soil and "
            "mushroom trunks, set against cool deep-pine moss floors (176->152 deg) and high-visibility "
            "gilded spore-bronze doors (68 deg) with zero olive tones."
        ),
        walls_row5=RampSpec(
            L_stops=(0.16, 0.25, 0.35, 0.46, 0.56, 0.66, 0.76),
            hue_shadow=338.0,
            hue_mid=18.0,
            hue_high=42.0,
            C_shadow=0.028,
            C_mid=0.076,
            C_high=0.048,
        ),
        doors_row2=RampSpec(
            L_stops=(0.20, 0.32, 0.45, 0.58, 0.70, 0.80, 0.89),
            hue_shadow=40.0,
            hue_mid=70.0,
            hue_high=88.0,
            C_shadow=0.045,
            C_mid=0.135,
            C_high=0.090,
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.20, 0.27, 0.34, 0.41, 0.48, 0.55),
            hue_shadow=198.0,
            hue_mid=164.0,
            hue_high=148.0,
            C_shadow=0.020,
            C_mid=0.045,
            C_high=0.032,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.15, 0.22, 0.30, 0.38, 0.46, 0.54, 0.62),
            hue_shadow=340.0,
            hue_mid=22.0,
            hue_high=44.0,
            C_shadow=0.020,
            C_mid=0.050,
            C_high=0.034,
        ),
        exterior_ref_words=(0x19C6, 0x2669, 0x216E, 0x2952, 0x0A1A),
        preserve_d1_grass=True,
        kit_notes="Moodiest D1 Opt-B candidate; warm cedar brick cleanly separates from Toadstool grass greens.",
    ),
    # ------------------------------------------------------------------
    # 3. D2 Tail Palace Option B minish_dungeon_01 (2 Tail Pond palettes)
    # ------------------------------------------------------------------
    AuditionSpec(
        palette_id="d2_tail_pond_lilystone_teal",
        group="d2_tail_palace_minish",
        biome_key="D2_tail_palace",
        target_kit_or_profile="minish_dungeon_01",
        title="D2 Tail #1: Wet Lilystone & Shore Buff",
        polarity="lit_terrace",
        rationale=(
            "Mirrors OW 0x2F/0x2D Tail Pond directly: cool wet blue-teal lilystone walls "
            "(235 deg cobalt-slate shadow -> 186 deg water-teal rim) framing warm sunlit shore-buff "
            "limestone floors (62->80 deg, clearly lighter than D1 grottos) and burnished copper-coral "
            "palace doors (36->62 deg) with strong chromatic and value figure-ground read."
        ),
        walls_row5=RampSpec(
            L_stops=(0.16, 0.24, 0.34, 0.44, 0.55, 0.66, 0.77),
            hue_shadow=238.0,
            hue_mid=196.0,
            hue_high=180.0,
            C_shadow=0.040,
            C_mid=0.088,
            C_high=0.055,
            hue_path="shortest",
        ),
        doors_row2=RampSpec(
            L_stops=(0.19, 0.31, 0.44, 0.57, 0.69, 0.80, 0.88),
            hue_shadow=18.0,
            hue_mid=42.0,
            hue_high=68.0,
            C_shadow=0.050,
            C_mid=0.135,
            C_high=0.095,
        ),
        lower_row3=RampSpec(
            L_stops=(0.27, 0.39, 0.51, 0.61, 0.71, 0.80, 0.88),
            hue_shadow=48.0,
            hue_mid=74.0,
            hue_high=88.0,
            C_shadow=0.020,
            C_mid=0.044,
            C_high=0.032,
        ),
        floor_accent=RampSpec(
            L_stops=(0.19, 0.28, 0.37, 0.47, 0.56, 0.66, 0.75),
            hue_shadow=235.0,
            hue_mid=182.0,
            hue_high=158.0,
            C_shadow=0.025,
            C_mid=0.062,
            C_high=0.044,
            hue_path="shortest",
        ),
        exterior_ref_words=(0x4200, 0x5587, 0x366E, 0x3A95, 0x510F),
        kit_notes="Pairs cleanly with D2 base water Row 7 LO ($28A5..$720E); sunlit buff floor highlights water moat hazards.",
    ),
    AuditionSpec(
        palette_id="d2_tail_shore_moss_buff",
        group="d2_tail_palace_minish",
        biome_key="D2_tail_palace",
        target_kit_or_profile="minish_dungeon_01",
        title="D2 Tail #2: Sunlit Shore Buff & Deep Pond",
        polarity="recessed_floor",
        rationale=(
            "Inverts figure-ground polarity from Variant #1 for true Gate 3 comparison: sunlit "
            "coastal buff-limestone masonry walls (54->84 deg with cool slate shadows) enclosing "
            "recessed deep-pond teal-cobalt floors (228->194 deg) and Tail Palace plum-gold doors "
            "(320->48 deg) echoing the exterior palace banner accent ($510F)."
        ),
        walls_row5=RampSpec(
            L_stops=(0.19, 0.30, 0.42, 0.54, 0.66, 0.77, 0.86),
            hue_shadow=250.0,
            hue_mid=66.0,
            hue_high=86.0,
            C_shadow=0.022,
            C_mid=0.062,
            C_high=0.040,
        ),
        doors_row2=RampSpec(
            L_stops=(0.18, 0.30, 0.43, 0.56, 0.68, 0.79, 0.88),
            hue_shadow=295.0,
            hue_mid=332.0,
            hue_high=48.0,
            C_shadow=0.055,
            C_mid=0.130,
            C_high=0.095,
        ),
        lower_row3=RampSpec(
            L_stops=(0.15, 0.22, 0.30, 0.39, 0.47, 0.56, 0.65),
            hue_shadow=240.0,
            hue_mid=204.0,
            hue_high=182.0,
            C_shadow=0.026,
            C_mid=0.062,
            C_high=0.042,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.17, 0.25, 0.34, 0.43, 0.52, 0.61, 0.70),
            hue_shadow=215.0,
            hue_mid=162.0,
            hue_high=146.0,
            C_shadow=0.024,
            C_mid=0.058,
            C_high=0.040,
            hue_path="shortest",
        ),
        exterior_ref_words=(0x4200, 0x5587, 0x366E, 0x3A95, 0x510F),
        kit_notes="Warmer exterior-sunlit limestone look with aquatic recessed floor; preserves D2 Row 7 water.",
    ),
    # ------------------------------------------------------------------
    # 4. Shrine of Power (4 caldera exterior-grounded harmonies vs CaveOfFlames1 lava)
    # ------------------------------------------------------------------
    AuditionSpec(
        palette_id="sop_earth_boulders",
        group="shrine_of_power",
        biome_key="shrine_of_power",
        target_kit_or_profile="shrine_power_earth_boulders",
        title="SoP #1: Obsidian Basalt (Row-2 Iron Doors)",
        polarity="recessed_floor",
        rationale=(
            "Phase 3 Row-2 isolation fix: eliminates magma-orange bleed from Row 2 doors/stairs. "
            "Cool indigo-slate basalt boulder walls (254->212 deg) over dark scorched charcoal-plum "
            "floor maximize figure-ground glow against CaveOfFlames1 Row 7 magma ($044D..$4FBF), while "
            "Row 2 is isolated purely for crisp weathered dark-iron/obsidian-stone MC doors & stairs."
        ),
        walls_row5=RampSpec(
            L_stops=(0.15, 0.23, 0.32, 0.42, 0.52, 0.63, 0.73),
            hue_shadow=256.0,
            hue_mid=224.0,
            hue_high=200.0,
            C_shadow=0.026,
            C_mid=0.052,
            C_high=0.032,
            hue_path="shortest",
        ),
        doors_row2=RampSpec(
            L_stops=(0.16, 0.29, 0.43, 0.57, 0.70, 0.81, 0.89),
            hue_shadow=250.0,
            hue_mid=225.0,
            hue_high=205.0,
            C_shadow=0.010,
            C_mid=0.018,
            C_high=0.012,
            hue_path="shortest",
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.19, 0.25, 0.31, 0.38, 0.45, 0.53),
            hue_shadow=295.0,
            hue_mid=348.0,
            hue_high=24.0,
            C_shadow=0.018,
            C_mid=0.034,
            C_high=0.024,
        ),
        floor_accent=RampSpec(
            L_stops=(0.15, 0.22, 0.30, 0.38, 0.47, 0.56, 0.65),
            hue_shadow=255.0,
            hue_mid=225.0,
            hue_high=200.0,
            C_shadow=0.018,
            C_mid=0.035,
            C_high=0.024,
            hue_path="shortest",
        ),
        exterior_ref_words=(0x1D13, 0x25CF, 0x3D26, 0x36DB, 0x123F),
        is_shrine_of_power=True,
        kit_notes="Row 2 strictly neutral dark-iron/obsidian-stone; Row 7 LO fixed CaveOfFlames1 magma ($044D..$4FBF).",
    ),
    AuditionSpec(
        palette_id="sop_redrock_caldera",
        group="shrine_of_power",
        biome_key="shrine_of_power",
        target_kit_or_profile="shrine_power_redrock",
        title="SoP #2: Plum-Redrock (Row-2 Iron Doors)",
        polarity="recessed_floor",
        rationale=(
            "Phase 3 Row-2 isolation fix: honors OW 0xB0 crimson caldera cliffs ($14AD/$1D13) "
            "via muted plum-garnet walls (332->32 deg, L 0.15..0.74) over dark volcanic slate floors, "
            "while isolating Row 2 strictly to crisp weathered charcoal-iron MC doors & stairs (0 orange bleed)."
        ),
        walls_row5=RampSpec(
            L_stops=(0.15, 0.23, 0.33, 0.43, 0.54, 0.64, 0.74),
            hue_shadow=332.0,
            hue_mid=8.0,
            hue_high=32.0,
            C_shadow=0.032,
            C_mid=0.080,
            C_high=0.048,
        ),
        doors_row2=RampSpec(
            L_stops=(0.16, 0.29, 0.43, 0.57, 0.70, 0.81, 0.89),
            hue_shadow=250.0,
            hue_mid=225.0,
            hue_high=205.0,
            C_shadow=0.010,
            C_mid=0.018,
            C_high=0.012,
            hue_path="shortest",
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.19, 0.25, 0.31, 0.38, 0.45, 0.53),
            hue_shadow=252.0,
            hue_mid=228.0,
            hue_high=208.0,
            C_shadow=0.020,
            C_mid=0.038,
            C_high=0.026,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.15, 0.23, 0.31, 0.39, 0.48, 0.57, 0.66),
            hue_shadow=325.0,
            hue_mid=12.0,
            hue_high=36.0,
            C_shadow=0.022,
            C_mid=0.052,
            C_high=0.034,
        ),
        exterior_ref_words=(0x1D13, 0x25CF, 0x3D26, 0x36DB, 0x123F),
        is_shrine_of_power=True,
        kit_notes="Row 2 strictly neutral dark-iron/obsidian-stone; zero magma orange/gold on stairs or frames.",
    ),
    AuditionSpec(
        palette_id="sop_mc_deepwood_lava",
        group="shrine_of_power",
        biome_key="shrine_of_power",
        target_kit_or_profile="mc_deepwood_lava",
        title="SoP #3: Charred Umber (Row-2 Iron Doors)",
        polarity="recessed_floor",
        rationale=(
            "Phase 3 Row-2 isolation fix for mc_deepwood_lava inside Shrine of Power: smoky charred "
            "bronze-umber walls (316->44 deg) cooled against quenched cobalt-teal caldera floors, "
            "with weathered pewter-iron MC doors & stairs on Row 2 (zero magma bleed)."
        ),
        walls_row5=RampSpec(
            L_stops=(0.15, 0.23, 0.33, 0.43, 0.54, 0.64, 0.74),
            hue_shadow=316.0,
            hue_mid=24.0,
            hue_high=44.0,
            C_shadow=0.024,
            C_mid=0.062,
            C_high=0.040,
        ),
        doors_row2=RampSpec(
            L_stops=(0.16, 0.29, 0.43, 0.57, 0.70, 0.81, 0.89),
            hue_shadow=35.0,
            hue_mid=55.0,
            hue_high=72.0,
            C_shadow=0.010,
            C_mid=0.020,
            C_high=0.014,
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.19, 0.25, 0.32, 0.39, 0.46, 0.54),
            hue_shadow=240.0,
            hue_mid=208.0,
            hue_high=190.0,
            C_shadow=0.022,
            C_mid=0.045,
            C_high=0.030,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.15, 0.23, 0.31, 0.40, 0.49, 0.58, 0.67),
            hue_shadow=325.0,
            hue_mid=25.0,
            hue_high=48.0,
            C_shadow=0.020,
            C_mid=0.048,
            C_high=0.032,
        ),
        exterior_ref_words=(0x1D13, 0x25CF, 0x3D26, 0x36DB, 0x123F),
        is_shrine_of_power=True,
        kit_notes="Row 2 strictly muted pewter-ironstone; magma orange remains solely on Row 7 LO.",
    ),
    AuditionSpec(
        palette_id="sop_mc_sandstone",
        group="shrine_of_power",
        biome_key="shrine_of_power",
        target_kit_or_profile="mc_sandstone",
        title="SoP #4: Caldera Sandstone (Row-2 Bronze)",
        polarity="recessed_floor",
        rationale=(
            "Phase 3 Row-2 isolation fix for Caldera Golden Sandstone: eliminates neon cyan bleed "
            "from Audition 1 by replacing Row 2 with warm carved sandstone-bronze MC doors & stairs "
            "(28->68 deg, darker muted stone-bronze C<=0.056) against sunlit travertine sandstone walls "
            "and quenched obsidian-slate caldera floors."
        ),
        walls_row5=RampSpec(
            L_stops=(0.18, 0.30, 0.43, 0.56, 0.68, 0.79, 0.88),
            hue_shadow=265.0,
            hue_mid=66.0,
            hue_high=84.0,
            C_shadow=0.020,
            C_mid=0.068,
            C_high=0.045,
        ),
        doors_row2=RampSpec(
            L_stops=(0.15, 0.24, 0.34, 0.44, 0.55, 0.66, 0.76),
            hue_shadow=26.0,
            hue_mid=50.0,
            hue_high=70.0,
            C_shadow=0.022,
            C_mid=0.052,
            C_high=0.034,
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.20, 0.26, 0.33, 0.40, 0.47, 0.55),
            hue_shadow=250.0,
            hue_mid=222.0,
            hue_high=205.0,
            C_shadow=0.020,
            C_mid=0.040,
            C_high=0.028,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.33, 0.42, 0.51, 0.60, 0.69),
            hue_shadow=270.0,
            hue_mid=55.0,
            hue_high=78.0,
            C_shadow=0.018,
            C_mid=0.046,
            C_high=0.032,
        ),
        exterior_ref_words=(0x1D13, 0x25CF, 0x3D26, 0x36DB, 0x123F),
        is_shrine_of_power=True,
        kit_notes="Row 2 warm carved sandstone-bronze (0 cyan, 0 fiery magma); crisp contrast vs Row 5 travertine & Row 7 lava.",
    ),
    # ------------------------------------------------------------------
    # 5. D6 Goron Mines & Kalyxo Regional Caves (contrast fixes & audits)
    # ------------------------------------------------------------------
    AuditionSpec(
        palette_id="d6_goron_timber_harmonized",
        group="d6_goron_mines",
        biome_key="D6_goron_mines",
        target_kit_or_profile="d6_goron_timber",
        title="D6 #1: Goron Mines Timber (Contrasted Doors)",
        polarity="recessed_floor",
        rationale=(
            "Audited existing d6_goron_timber: Row 2 doors ($14A6..$3E76) had <0.04 dE/dL vs Row 5 "
            "slate walls ($10A6..$42B7). Preserves dark cool mine-basalt walls and OW 0x36 canyon-ash "
            "floors while replacing Row 2 doors with forged Goron ochre-copper timber (42->74 deg) "
            "for bold figure-ground stair/door contrast. Leave Row 6 HI canyon sand ($25B0..$3A77) intact."
        ),
        walls_row5=RampSpec(
            L_stops=(0.16, 0.25, 0.35, 0.45, 0.55, 0.65, 0.75),
            hue_shadow=258.0,
            hue_mid=222.0,
            hue_high=198.0,
            C_shadow=0.022,
            C_mid=0.042,
            C_high=0.026,
            hue_path="shortest",
        ),
        doors_row2=RampSpec(
            L_stops=(0.19, 0.32, 0.45, 0.58, 0.70, 0.80, 0.89),
            hue_shadow=22.0,
            hue_mid=52.0,
            hue_high=76.0,
            C_shadow=0.052,
            C_mid=0.140,
            C_high=0.095,
        ),
        lower_row3=RampSpec(
            L_stops=(0.15, 0.21, 0.28, 0.35, 0.42, 0.50, 0.58),
            hue_shadow=340.0,
            hue_mid=32.0,
            hue_high=55.0,
            C_shadow=0.018,
            C_mid=0.045,
            C_high=0.032,
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.23, 0.31, 0.39, 0.47, 0.55, 0.64),
            hue_shadow=250.0,
            hue_mid=38.0,
            hue_high=62.0,
            C_shadow=0.018,
            C_mid=0.046,
            C_high=0.032,
        ),
        exterior_ref_words=(0x14AD, 0x1D13, 0x2618, 0x19F3, 0x535B),
        kit_notes="Expanded palette 0x1A; keep Row 6 HI [68..71] canyon sand ($25B0/$2DF2/$3634/$3A77) and Row 3 LO metal fixtures.",
    ),
    AuditionSpec(
        palette_id="d6_goron_faceted_harmonized",
        group="d6_goron_mines",
        biome_key="D6_goron_mines",
        target_kit_or_profile="d6_goron_faceted",
        title="D6 #2: Goron Mines Faceted (Ironstone & Brass)",
        polarity="recessed_floor",
        rationale=(
            "Harmonizes faceted ironstone chambers directly with OW 0x36 Mt. Goron: oxidized "
            "redrock-ironstone walls (342->28 deg, deep basalt shadows) over cool recessed slate "
            "minecart-bed floors (230->202 deg), paired with high-luminance forged Goron brass doors "
            "(48->82 deg) to fix the near-identical Row 2/Row 5 collision in the old kit."
        ),
        walls_row5=RampSpec(
            L_stops=(0.16, 0.26, 0.36, 0.47, 0.58, 0.68, 0.78),
            hue_shadow=338.0,
            hue_mid=16.0,
            hue_high=36.0,
            C_shadow=0.030,
            C_mid=0.072,
            C_high=0.046,
        ),
        doors_row2=RampSpec(
            L_stops=(0.20, 0.33, 0.46, 0.60, 0.72, 0.82, 0.90),
            hue_shadow=44.0,
            hue_mid=74.0,
            hue_high=90.0,
            C_shadow=0.048,
            C_mid=0.145,
            C_high=0.095,
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.20, 0.27, 0.34, 0.41, 0.49, 0.57),
            hue_shadow=248.0,
            hue_mid=220.0,
            hue_high=198.0,
            C_shadow=0.020,
            C_mid=0.040,
            C_high=0.028,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.32, 0.40, 0.49, 0.58, 0.67),
            hue_shadow=340.0,
            hue_mid=28.0,
            hue_high=50.0,
            C_shadow=0.020,
            C_mid=0.052,
            C_high=0.036,
        ),
        exterior_ref_words=(0x14AD, 0x1D13, 0x2618, 0x19F3, 0x535B),
        kit_notes="Fixes old d6_goron_faceted Row2==Row5 monotony while matching Mt. Goron terracotta exterior.",
    ),
    AuditionSpec(
        palette_id="d6_goron_sandstone_paired",
        group="d6_goron_mines",
        biome_key="D6_goron_mines",
        target_kit_or_profile="mc_sandstone (0x098/0x0DA paired audition)",
        title="D6 #3: Goron Sandstone & Forged Copper",
        polarity="recessed_floor",
        rationale=(
            "Phase 3 paired sandstone audition for Goron Mines (0x098/0x0DA): sunlit OW 0x36 "
            "canyon golden sandstone walls (344->74 deg) contrasted sharply against deep obsidian "
            "basalt shadows & recessed slate floors (248->205 deg) and forged copper/bronze doors "
            "& mine rails — cleanly distinct from Regional Caves mc_earth_boulders and paired deliberately with Shrine Sandstone."
        ),
        walls_row5=RampSpec(
            L_stops=(0.18, 0.31, 0.44, 0.57, 0.70, 0.81, 0.90),
            hue_shadow=344.0,
            hue_mid=58.0,
            hue_high=80.0,
            C_shadow=0.022,
            C_mid=0.072,
            C_high=0.046,
        ),
        doors_row2=RampSpec(
            L_stops=(0.15, 0.24, 0.33, 0.43, 0.54, 0.66, 0.77),
            hue_shadow=350.0,
            hue_mid=20.0,
            hue_high=44.0,
            C_shadow=0.048,
            C_mid=0.115,
            C_high=0.076,
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.20, 0.26, 0.33, 0.40, 0.48, 0.55),
            hue_shadow=252.0,
            hue_mid=222.0,
            hue_high=200.0,
            C_shadow=0.020,
            C_mid=0.036,
            C_high=0.024,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.32, 0.41, 0.50, 0.59, 0.68),
            hue_shadow=338.0,
            hue_mid=22.0,
            hue_high=46.0,
            C_shadow=0.022,
            C_mid=0.058,
            C_high=0.038,
        ),
        exterior_ref_words=(0x14AD, 0x1D13, 0x2618, 0x19F3, 0x535B),
        kit_notes="Keep Row 6 HI canyon sand ($25B0/$2DF2/$3634/$3A77) intact; dark basalt floor grounds cart rails.",
    ),
    AuditionSpec(
        palette_id="kalyxo_caves_hill_grottos",
        group="kalyxo_regional_caves",
        biome_key="kalyxo_regional_caves",
        target_kit_or_profile="mc_earth_boulders_caves_18",
        title="Regional Caves #1: Kalyxo Hill Grottos ($18)",
        polarity="lit_walls",
        rationale=(
            "Replaces pale washed vanilla $18 across 17 Light World grottos (0x03C..0x10C): warm "
            "hillside sandstone-limestone walls (38->68 deg with slate shadows) contrast cleanly with "
            "dark loam-slate cave floors (225->195 deg) and crisp oxidized copper-emerald / timber doors "
            "(168->148 deg or brass), ensuring entrances read effortlessly."
        ),
        walls_row5=RampSpec(
            L_stops=(0.17, 0.27, 0.39, 0.50, 0.62, 0.72, 0.82),
            hue_shadow=342.0,
            hue_mid=42.0,
            hue_high=66.0,
            C_shadow=0.024,
            C_mid=0.068,
            C_high=0.044,
        ),
        doors_row2=RampSpec(
            L_stops=(0.18, 0.30, 0.43, 0.56, 0.68, 0.79, 0.88),
            hue_shadow=198.0,
            hue_mid=158.0,
            hue_high=144.0,
            C_shadow=0.042,
            C_mid=0.118,
            C_high=0.075,
            hue_path="shortest",
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.20, 0.27, 0.34, 0.42, 0.50, 0.58),
            hue_shadow=240.0,
            hue_mid=214.0,
            hue_high=196.0,
            C_shadow=0.018,
            C_mid=0.036,
            C_high=0.024,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.32, 0.40, 0.49, 0.57, 0.66),
            hue_shadow=345.0,
            hue_mid=48.0,
            hue_high=70.0,
            C_shadow=0.018,
            C_mid=0.048,
            C_high=0.034,
        ),
        exterior_ref_words=(0x39CE, 0x5B19, 0x21AF, 0x2669, 0x7F51),
        kit_notes="Also removes $18 vanilla Row 7 LO sky-blue leakage; copper-emerald doors pop cleanly against warm limestone.",
    ),
    AuditionSpec(
        palette_id="kalyxo_caves_oasis",
        group="kalyxo_regional_caves",
        biome_key="kalyxo_regional_caves",
        target_kit_or_profile="caves_oasis_02",
        title="Regional Caves #2: Oasis & Fairy Caves ($02)",
        polarity="recessed_floor",
        rationale=(
            "Harmonized for 0x0E6/0x0E7/0x11B Tail/Rock oasis grottos ($02): wet coastal sage-slate "
            "stone (198->156 deg) over warm dark earth floors, paired with torchlit amber-gold doors "
            "that frame and preserve Row 7 LO fairy-oasis blue water ($1463..$7E4F)."
        ),
        walls_row5=RampSpec(
            L_stops=(0.17, 0.27, 0.38, 0.49, 0.60, 0.71, 0.81),
            hue_shadow=218.0,
            hue_mid=168.0,
            hue_high=150.0,
            C_shadow=0.030,
            C_mid=0.072,
            C_high=0.045,
            hue_path="shortest",
        ),
        doors_row2=RampSpec(
            L_stops=(0.20, 0.32, 0.45, 0.58, 0.70, 0.80, 0.89),
            hue_shadow=34.0,
            hue_mid=62.0,
            hue_high=82.0,
            C_shadow=0.048,
            C_mid=0.140,
            C_high=0.095,
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.21, 0.28, 0.35, 0.42, 0.50, 0.58),
            hue_shadow=340.0,
            hue_mid=34.0,
            hue_high=56.0,
            C_shadow=0.018,
            C_mid=0.042,
            C_high=0.030,
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.32, 0.41, 0.49, 0.58, 0.67),
            hue_shadow=228.0,
            hue_mid=192.0,
            hue_high=168.0,
            C_shadow=0.022,
            C_mid=0.052,
            C_high=0.036,
            hue_path="shortest",
        ),
        exterior_ref_words=(0x39CE, 0x5B19, 0x21AF, 0x2669, 0x7F51),
        kit_notes="Must preserve Row 7 LO ($1463,$6507,$6949,$7F51,$44E7,$5D69,$7E4F) oasis water.",
    ),
    # ------------------------------------------------------------------
    # 6. D3, D4, D5, D8 (complete dungeon spectrum harmonization)
    # ------------------------------------------------------------------
    AuditionSpec(
        palette_id="d3_kalyxo_castle_royal",
        group="d3_kalyxo_castle",
        biome_key="D3_kalyxo_castle",
        target_kit_or_profile="castle_beam / d3_kalyxo_throne_059",
        title="D3: Kalyxo Castle Ivory & Royal Rose",
        polarity="recessed_floor",
        rationale=(
            "Harmonizes with OW 0x0B ivory limestone keep ($73DF/$5B19): bright parchment-ivory walls "
            "anchored by cool blue-slate shadows over recessed dungeon-slate stone floors and regal "
            "rose-crimson / gilt-trimmed doors ($2D77/$26BD lineage)."
        ),
        walls_row5=RampSpec(
            L_stops=(0.19, 0.31, 0.43, 0.56, 0.68, 0.79, 0.89),
            hue_shadow=248.0,
            hue_mid=74.0,
            hue_high=88.0,
            C_shadow=0.020,
            C_mid=0.036,
            C_high=0.024,
        ),
        doors_row2=RampSpec(
            L_stops=(0.17, 0.29, 0.41, 0.54, 0.66, 0.77, 0.86),
            hue_shadow=342.0,
            hue_mid=14.0,
            hue_high=44.0,
            C_shadow=0.058,
            C_mid=0.156,
            C_high=0.098,
        ),
        lower_row3=RampSpec(
            L_stops=(0.15, 0.22, 0.30, 0.38, 0.46, 0.54, 0.62),
            hue_shadow=252.0,
            hue_mid=228.0,
            hue_high=208.0,
            C_shadow=0.020,
            C_mid=0.042,
            C_high=0.028,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.17, 0.25, 0.34, 0.43, 0.52, 0.61, 0.70),
            hue_shadow=342.0,
            hue_mid=22.0,
            hue_high=60.0,
            C_shadow=0.022,
            C_mid=0.068,
            C_high=0.045,
        ),
        exterior_ref_words=(0x73DF, 0x5B19, 0x39CD, 0x2D77, 0x26BD),
    ),
    AuditionSpec(
        palette_id="d4_zora_cascade_jade",
        group="d4_zora_temple",
        biome_key="D4_zora_temple",
        target_kit_or_profile="d4_zora_dark",
        title="D4: Zora Temple Cascade & Coral",
        polarity="recessed_floor",
        rationale=(
            "Grounded in OW 0x1E/0xA0 Zora Falls & Coast: tidal sea-jade and marine stone walls "
            "(212->158 deg) over deep abyssal cascade-indigo floors (252->220 deg), with vivid warm "
            "reef-coral & shell-gold doors (18->52 deg) providing unmistakable navigation contrast."
        ),
        walls_row5=RampSpec(
            L_stops=(0.17, 0.27, 0.38, 0.49, 0.60, 0.71, 0.81),
            hue_shadow=238.0,
            hue_mid=182.0,
            hue_high=158.0,
            C_shadow=0.036,
            C_mid=0.078,
            C_high=0.050,
            hue_path="shortest",
        ),
        doors_row2=RampSpec(
            L_stops=(0.19, 0.31, 0.44, 0.57, 0.69, 0.80, 0.88),
            hue_shadow=6.0,
            hue_mid=28.0,
            hue_high=56.0,
            C_shadow=0.052,
            C_mid=0.140,
            C_high=0.092,
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.21, 0.28, 0.36, 0.44, 0.52, 0.60),
            hue_shadow=260.0,
            hue_mid=238.0,
            hue_high=215.0,
            C_shadow=0.026,
            C_mid=0.062,
            C_high=0.042,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.33, 0.42, 0.51, 0.60, 0.69),
            hue_shadow=228.0,
            hue_mid=196.0,
            hue_high=176.0,
            C_shadow=0.024,
            C_mid=0.058,
            C_high=0.040,
            hue_path="shortest",
        ),
        exterior_ref_words=(0x3D26, 0x5587, 0x25AB, 0x4717, 0x2952),
    ),
    AuditionSpec(
        palette_id="d5_glacia_frostpeak",
        group="d5_glacia_estate",
        biome_key="D5_glacia_estate",
        target_kit_or_profile="glacia_estate_timber",
        title="D5: Glacia Estate Frostpeak & Hearth",
        polarity="recessed_floor",
        rationale=(
            "Matches OW 0x06 Snowpeak summit: crisp frost-teal to glacial snow walls (232->196 deg, "
            "L up to 0.90) contrasted with warm deep hearth-cedar manor floors (345->34 deg) and "
            "burnished hearth-brass / amber doors (52->78 deg) welcoming the player in icy halls."
        ),
        walls_row5=RampSpec(
            L_stops=(0.18, 0.29, 0.41, 0.54, 0.67, 0.79, 0.90),
            hue_shadow=250.0,
            hue_mid=214.0,
            hue_high=196.0,
            C_shadow=0.036,
            C_mid=0.068,
            C_high=0.035,
            hue_path="shortest",
        ),
        doors_row2=RampSpec(
            L_stops=(0.19, 0.31, 0.44, 0.57, 0.69, 0.80, 0.89),
            hue_shadow=24.0,
            hue_mid=52.0,
            hue_high=78.0,
            C_shadow=0.050,
            C_mid=0.135,
            C_high=0.092,
        ),
        lower_row3=RampSpec(
            L_stops=(0.15, 0.22, 0.29, 0.37, 0.45, 0.53, 0.61),
            hue_shadow=342.0,
            hue_mid=26.0,
            hue_high=44.0,
            C_shadow=0.022,
            C_mid=0.055,
            C_high=0.038,
        ),
        floor_accent=RampSpec(
            L_stops=(0.17, 0.25, 0.34, 0.43, 0.52, 0.62, 0.72),
            hue_shadow=265.0,
            hue_mid=238.0,
            hue_high=215.0,
            C_shadow=0.024,
            C_mid=0.052,
            C_high=0.036,
            hue_path="shortest",
        ),
        exterior_ref_words=(0x2525, 0x3DE8, 0x62F0, 0x7BDC, 0x2192),
    ),
    AuditionSpec(
        palette_id="d8_aether_twilight_spire",
        group="d8_aether_spire",
        biome_key="D8_aether_spire",
        target_kit_or_profile="d8_spire_marble / d8_aether_sandstone",
        title="D8: Aether Spire Twilight & Solar Gold",
        polarity="recessed_floor",
        rationale=(
            "Echoes OW 0x87/0x8C Aether Peak & Wind Tribe ruins: luminous violet-lavender to "
            "cloud-marble walls (282->260 deg, L up to 0.90) framed over deep twilight-indigo floors "
            "(268->245 deg) with blazing Wind Tribe solar-gold doors (68->88 deg)."
        ),
        walls_row5=RampSpec(
            L_stops=(0.18, 0.30, 0.42, 0.55, 0.68, 0.80, 0.90),
            hue_shadow=278.0,
            hue_mid=284.0,
            hue_high=255.0,
            C_shadow=0.042,
            C_mid=0.072,
            C_high=0.032,
            hue_path="shortest",
        ),
        doors_row2=RampSpec(
            L_stops=(0.20, 0.33, 0.46, 0.60, 0.72, 0.82, 0.91),
            hue_shadow=44.0,
            hue_mid=74.0,
            hue_high=92.0,
            C_shadow=0.050,
            C_mid=0.148,
            C_high=0.095,
        ),
        lower_row3=RampSpec(
            L_stops=(0.15, 0.22, 0.30, 0.38, 0.46, 0.54, 0.63),
            hue_shadow=268.0,
            hue_mid=248.0,
            hue_high=225.0,
            C_shadow=0.028,
            C_mid=0.060,
            C_high=0.042,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.17, 0.25, 0.34, 0.43, 0.53, 0.62, 0.72),
            hue_shadow=250.0,
            hue_mid=215.0,
            hue_high=196.0,
            C_shadow=0.024,
            C_mid=0.058,
            C_high=0.038,
            hue_path="shortest",
        ),
        exterior_ref_words=(0x58E7, 0x61F0, 0x7BDC, 0x7ECF, 0x32BC),
    ),
    # ------------------------------------------------------------------
    # 7. Section A (Separate): Light World Root Nexus (0x012, 0x022, 0x135..0x13A)
    # ------------------------------------------------------------------
    AuditionSpec(
        palette_id="lw_root_maku_heartwood",
        group="light_world_root_nexus",
        biome_key="LW_root_nexus",
        target_kit_or_profile="hos_timber_a (0x012, 0x022, 0x135..0x13A)",
        title="LW Root Nexus #1: Golden Heartwood & Honey-Oak",
        polarity="recessed_floor",
        system="light_world_root_nexus",
        rationale=(
            "Phase 3 Tree Interior alignment (strictly Light World SNES/MC separate from Eon Abyss): "
            "Golden Heartwood Bark walls (344->74 deg) echoing OW 0x80 ($21D1/$535B) with warm "
            "honey-oak plank floor in build_bark.py Row 5 HI and emerald-jade sanctum arches; also "
            "routes dark forest-moss lower floor for standard WallSel renderers."
        ),
        walls_row5=RampSpec(
            L_stops=(0.17, 0.28, 0.40, 0.53, 0.65, 0.77, 0.87),
            hue_shadow=344.0,
            hue_mid=50.0,
            hue_high=74.0,
            C_shadow=0.024,
            C_mid=0.072,
            C_high=0.048,
        ),
        doors_row2=RampSpec(
            L_stops=(0.18, 0.30, 0.43, 0.56, 0.68, 0.79, 0.88),
            hue_shadow=196.0,
            hue_mid=154.0,
            hue_high=142.0,
            C_shadow=0.045,
            C_mid=0.125,
            C_high=0.082,
            hue_path="shortest",
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.20, 0.26, 0.33, 0.40, 0.48, 0.56),
            hue_shadow=205.0,
            hue_mid=154.0,
            hue_high=142.0,
            C_shadow=0.024,
            C_mid=0.056,
            C_high=0.040,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.32, 0.41, 0.50, 0.59, 0.68),
            hue_shadow=342.0,
            hue_mid=44.0,
            hue_high=66.0,
            C_shadow=0.022,
            C_mid=0.068,
            C_high=0.044,
        ),
        exterior_ref_words=(0x21D1, 0x535B, 0x3AE4, 0x1D82, 0x19F3),
        bark_kit_specs={
            "row2_hi_bark_lobes": RampSpec(
                L_stops=(0.17, 0.28, 0.40, 0.53, 0.65, 0.77, 0.87),
                hue_shadow=344.0,
                hue_mid=50.0,
                hue_high=74.0,
                C_shadow=0.024,
                C_mid=0.072,
                C_high=0.048,
            ),
            "row5_hi_oak_plank_floor": RampSpec(
                L_stops=(0.24, 0.36, 0.48, 0.60, 0.71, 0.81, 0.90),
                hue_shadow=28.0,
                hue_mid=56.0,
                hue_high=76.0,
                C_shadow=0.036,
                C_mid=0.085,
                C_high=0.054,
            ),
            "row7_hi_dark_bark_roof": RampSpec(
                L_stops=(0.14, 0.20, 0.27, 0.34, 0.41, 0.49, 0.57),
                hue_shadow=338.0,
                hue_mid=36.0,
                hue_high=56.0,
                C_shadow=0.018,
                C_mid=0.042,
                C_high=0.028,
            ),
        },
        kit_notes="Includes bark_kit_rows for build_bark.py (Row2 HI golden heartwood, Row5 HI honey-oak planks, Row7 HI canopy roof); keep Row7 LO water.",
    ),
    AuditionSpec(
        palette_id="witch_hut_twilight_moss",
        group="witch_hut_and_lw_houses",
        biome_key="LW_witch_hut",
        target_kit_or_profile="Interior5.png Bark / Room 0x109 (Ent 0x4C)",
        title="Witch's Hut ($109): Twilight-Moss & Plum-Bark",
        polarity="recessed_floor",
        system="light_world_houses",
        rationale=(
            "Grounded directly in MCGFX/Interior5.png palette bar ($1409->$30CA->$3573->$469B) "
            "plus Toadstool Woods twilight moss: cozy mauve-plum hollow tree bark (296->348 deg) "
            "enclosing shaded toadstool moss floors (205->144 deg), herb-ochre worktable accents, "
            "and enchanted amber cottage doors."
        ),
        walls_row5=RampSpec(
            L_stops=(0.16, 0.26, 0.37, 0.49, 0.60, 0.71, 0.81),
            hue_shadow=296.0,
            hue_mid=338.0,
            hue_high=24.0,
            C_shadow=0.036,
            C_mid=0.072,
            C_high=0.046,
        ),
        doors_row2=RampSpec(
            L_stops=(0.19, 0.31, 0.44, 0.57, 0.69, 0.80, 0.88),
            hue_shadow=30.0,
            hue_mid=62.0,
            hue_high=84.0,
            C_shadow=0.042,
            C_mid=0.118,
            C_high=0.076,
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.20, 0.26, 0.33, 0.40, 0.48, 0.56),
            hue_shadow=206.0,
            hue_mid=158.0,
            hue_high=142.0,
            C_shadow=0.024,
            C_mid=0.056,
            C_high=0.038,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.33, 0.42, 0.51, 0.60, 0.69),
            hue_shadow=34.0,
            hue_mid=64.0,
            hue_high=82.0,
            C_shadow=0.022,
            C_mid=0.058,
            C_high=0.040,
        ),
        exterior_ref_words=(0x1409, 0x30CA, 0x3573, 0x3259, 0x2669),
        bark_kit_specs={
            "row2_hi_bark_lobes": RampSpec(
                L_stops=(0.16, 0.26, 0.37, 0.49, 0.60, 0.71, 0.81),
                hue_shadow=296.0,
                hue_mid=338.0,
                hue_high=24.0,
                C_shadow=0.036,
                C_mid=0.072,
                C_high=0.046,
            ),
            "row5_hi_oak_plank_floor": RampSpec(
                L_stops=(0.20, 0.31, 0.43, 0.54, 0.65, 0.75, 0.84),
                hue_shadow=330.0,
                hue_mid=42.0,
                hue_high=66.0,
                C_shadow=0.028,
                C_mid=0.068,
                C_high=0.044,
            ),
            "row7_hi_dark_bark_roof": RampSpec(
                L_stops=(0.13, 0.18, 0.24, 0.31, 0.38, 0.46, 0.54),
                hue_shadow=292.0,
                hue_mid=318.0,
                hue_high=345.0,
                C_shadow=0.024,
                C_mid=0.044,
                C_high=0.028,
                hue_path="shortest",
            ),
        },
        kit_notes="Ready for Interior5.png build_bark.py (0x109 Witch's Hut) in both OW 0x0D and proposed OW 0x22 Toadstool East.",
    ),
    AuditionSpec(
        palette_id="lw_house_links_coastal",
        group="witch_hut_and_lw_houses",
        biome_key="LW_houses",
        target_kit_or_profile="minish_inside_01 (Link's House 0x104, OW 0x33)",
        title="LW House #1: Link's Coastal Cottage ($104)",
        polarity="recessed_floor",
        system="light_world_houses",
        rationale=(
            "Warm Minish Cap home interior (minish_inside_01) tailored to Link's House on OW 0x33 "
            "Loom/Maku Beach: airy cream-limestone & pine-trim walls (248->74 deg) over cozy darker "
            "walnut floorboards (342->56 deg), vibrant coastal-teal parlor rug accents, and warm mahogany doors."
        ),
        walls_row5=RampSpec(
            L_stops=(0.18, 0.30, 0.43, 0.56, 0.68, 0.79, 0.88),
            hue_shadow=250.0,
            hue_mid=64.0,
            hue_high=84.0,
            C_shadow=0.018,
            C_mid=0.046,
            C_high=0.030,
        ),
        doors_row2=RampSpec(
            L_stops=(0.14, 0.23, 0.33, 0.43, 0.54, 0.66, 0.76),
            hue_shadow=10.0,
            hue_mid=32.0,
            hue_high=54.0,
            C_shadow=0.040,
            C_mid=0.095,
            C_high=0.064,
        ),
        lower_row3=RampSpec(
            L_stops=(0.15, 0.22, 0.29, 0.37, 0.45, 0.53, 0.62),
            hue_shadow=342.0,
            hue_mid=34.0,
            hue_high=56.0,
            C_shadow=0.022,
            C_mid=0.062,
            C_high=0.042,
        ),
        floor_accent=RampSpec(
            L_stops=(0.17, 0.26, 0.36, 0.46, 0.56, 0.66, 0.76),
            hue_shadow=218.0,
            hue_mid=182.0,
            hue_high=166.0,
            C_shadow=0.032,
            C_mid=0.088,
            C_high=0.056,
            hue_path="shortest",
        ),
        exterior_ref_words=(0x3639, 0x4F5E, 0x4640, 0x5AF4, 0x2A99),
        kit_notes="Coastal teal rug on Row4 echoes OW 0x33 sea breeze while dark oak planks ground furniture.",
    ),
    AuditionSpec(
        palette_id="lw_house_village_library",
        group="witch_hut_and_lw_houses",
        biome_key="LW_houses",
        target_kit_or_profile="minish_inside_02/03 (Village/Library 0x101,0x108,0x11A)",
        title="LW House #2: Village, Tavern & Library ($101/11A)",
        polarity="recessed_floor",
        system="light_world_houses",
        rationale=(
            "Cozy study/tavern atmosphere inspired by minish_inside_02/03 and Kalyxo Village/Library "
            "exteriors (OW 0x00/0x0E): cool sunlit sage-plaster masonry walls (224->156 deg) framing "
            "warm varnished walnut floors (340->54 deg), royal cobalt-indigo rugs, and honey-maple wood doors."
        ),
        walls_row5=RampSpec(
            L_stops=(0.18, 0.29, 0.42, 0.54, 0.67, 0.78, 0.88),
            hue_shadow=228.0,
            hue_mid=178.0,
            hue_high=154.0,
            C_shadow=0.022,
            C_mid=0.042,
            C_high=0.026,
            hue_path="shortest",
        ),
        doors_row2=RampSpec(
            L_stops=(0.18, 0.30, 0.43, 0.56, 0.68, 0.79, 0.88),
            hue_shadow=20.0,
            hue_mid=46.0,
            hue_high=70.0,
            C_shadow=0.044,
            C_mid=0.116,
            C_high=0.076,
        ),
        lower_row3=RampSpec(
            L_stops=(0.15, 0.21, 0.29, 0.36, 0.44, 0.52, 0.60),
            hue_shadow=340.0,
            hue_mid=32.0,
            hue_high=54.0,
            C_shadow=0.022,
            C_mid=0.060,
            C_high=0.040,
        ),
        floor_accent=RampSpec(
            L_stops=(0.17, 0.26, 0.36, 0.46, 0.56, 0.66, 0.76),
            hue_shadow=272.0,
            hue_mid=252.0,
            hue_high=226.0,
            C_shadow=0.036,
            C_mid=0.092,
            C_high=0.056,
            hue_path="shortest",
        ),
        exterior_ref_words=(0x3639, 0x4F5E, 0x4640, 0x5AF4, 0x2A99),
        kit_notes="Pairs crisp sage-stone plaster with warm oak wood trim and study-cobalt runners.",
    ),
    AuditionSpec(
        palette_id="lw_house_ranch_forest",
        group="witch_hut_and_lw_houses",
        biome_key="LW_houses",
        target_kit_or_profile="minish_inside_04/05 (Ranch/Forest 0x107,0x119)",
        title="LW House #3: Ranch & Forest Homestead ($107/119)",
        polarity="recessed_floor",
        system="light_world_houses",
        rationale=(
            "Sunlit pastoral barn-timber walls (346->76 deg) matched to OW 0x23/0x2B/0x2C Ranch & "
            "Forest exteriors and minish_inside_04/05 hay/wood rooms, paired with cool slate-hearth "
            "stone floors (248->194 deg) and rich barn-terracotta wood doors."
        ),
        walls_row5=RampSpec(
            L_stops=(0.18, 0.29, 0.41, 0.53, 0.65, 0.76, 0.85),
            hue_shadow=346.0,
            hue_mid=52.0,
            hue_high=78.0,
            C_shadow=0.024,
            C_mid=0.072,
            C_high=0.046,
        ),
        doors_row2=RampSpec(
            L_stops=(0.14, 0.22, 0.31, 0.41, 0.51, 0.62, 0.73),
            hue_shadow=348.0,
            hue_mid=18.0,
            hue_high=42.0,
            C_shadow=0.042,
            C_mid=0.105,
            C_high=0.068,
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.20, 0.27, 0.34, 0.42, 0.50, 0.58),
            hue_shadow=248.0,
            hue_mid=216.0,
            hue_high=194.0,
            C_shadow=0.020,
            C_mid=0.036,
            C_high=0.024,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.33, 0.42, 0.51, 0.60, 0.69),
            hue_shadow=205.0,
            hue_mid=158.0,
            hue_high=144.0,
            C_shadow=0.022,
            C_mid=0.056,
            C_high=0.038,
            hue_path="shortest",
        ),
        exterior_ref_words=(0x3639, 0x4F5E, 0x4640, 0x5AF4, 0x2A99),
        kit_notes="Dark slate hearth floor keeps pastoral golden furniture and hay bales readable.",
    ),
    AuditionSpec(
        palette_id="lw_root_canopy_vault",
        group="light_world_root_nexus",
        biome_key="LW_root_nexus",
        target_kit_or_profile="hos_timber_a wing alt (0x135..0x13A)",
        title="LW Root Nexus #2: Canopy Bark & Sanctum Amber",
        polarity="recessed_floor",
        system="light_world_root_nexus",
        rationale=(
            "Alternative mood for deeper Light World Root Nexus chambers (0x135..0x13A): living Maku "
            "emerald canopy-bark walls (196->148 deg) framing dark heartwood plank floors (28->52 deg) "
            "and warm gilded amber rootway arches."
        ),
        walls_row5=RampSpec(
            L_stops=(0.17, 0.27, 0.38, 0.50, 0.61, 0.72, 0.82),
            hue_shadow=198.0,
            hue_mid=154.0,
            hue_high=142.0,
            C_shadow=0.032,
            C_mid=0.082,
            C_high=0.052,
            hue_path="shortest",
        ),
        doors_row2=RampSpec(
            L_stops=(0.20, 0.32, 0.45, 0.58, 0.70, 0.81, 0.90),
            hue_shadow=36.0,
            hue_mid=66.0,
            hue_high=86.0,
            C_shadow=0.048,
            C_mid=0.142,
            C_high=0.095,
        ),
        lower_row3=RampSpec(
            L_stops=(0.15, 0.21, 0.28, 0.36, 0.44, 0.52, 0.60),
            hue_shadow=342.0,
            hue_mid=36.0,
            hue_high=56.0,
            C_shadow=0.020,
            C_mid=0.052,
            C_high=0.036,
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.33, 0.42, 0.51, 0.60, 0.69),
            hue_shadow=210.0,
            hue_mid=162.0,
            hue_high=146.0,
            C_shadow=0.022,
            C_mid=0.056,
            C_high=0.040,
            hue_path="shortest",
        ),
        exterior_ref_words=(0x21D1, 0x535B, 0x3AE4, 0x1D82, 0x19F3),
        kit_notes="Pairs cleanly with OW 0x80 Maku Grove greens while preserving Light World SNES craft identity.",
    ),
    # ------------------------------------------------------------------
    # 8. Section B (Separate): Eon Abyss GBC Passes
    # ------------------------------------------------------------------
    AuditionSpec(
        palette_id="abyss_jabu_interior",
        group="eon_abyss_gbc",
        biome_key="abyss_jabu_jabu",
        target_kit_or_profile="Dungeon $20 (0x130..0x134, 0x140..0x144)",
        title="Abyss GBC #1: Inside Lord Jabu-Jabu ($20)",
        polarity="recessed_floor",
        system="eon_abyss_gbc",
        rationale=(
            "Harmonized with OW 0x7A Abyss underwater sanctuary & eon_jabu_maw: deep midnight-indigo "
            "shadows rising through organic coral-plum ribs (305->14 deg) over cool abyssal trench-cobalt "
            "membrane floors (252->218 deg), lit by high-contrast maw-amber / gill-gold valve doors."
        ),
        walls_row5=RampSpec(
            L_stops=(0.16, 0.26, 0.37, 0.48, 0.59, 0.70, 0.80),
            hue_shadow=302.0,
            hue_mid=345.0,
            hue_high=24.0,
            C_shadow=0.042,
            C_mid=0.095,
            C_high=0.058,
        ),
        doors_row2=RampSpec(
            L_stops=(0.20, 0.32, 0.45, 0.58, 0.70, 0.81, 0.89),
            hue_shadow=34.0,
            hue_mid=62.0,
            hue_high=84.0,
            C_shadow=0.052,
            C_mid=0.145,
            C_high=0.096,
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.21, 0.28, 0.35, 0.43, 0.51, 0.59),
            hue_shadow=268.0,
            hue_mid=242.0,
            hue_high=215.0,
            C_shadow=0.032,
            C_mid=0.072,
            C_high=0.048,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.33, 0.42, 0.51, 0.60, 0.69),
            hue_shadow=240.0,
            hue_mid=198.0,
            hue_high=180.0,
            C_shadow=0.028,
            C_mid=0.068,
            C_high=0.045,
            hue_path="shortest",
        ),
        exterior_ref_words=(0x1800, 0x5526, 0x76AB, 0x0515, 0x0E9F),
        kit_notes="Provides full 7-tone CGRAM words plus GBC 3-tone triads ([1,3,5]) anchored to OW 0x7A sea & maw.",
    ),
    AuditionSpec(
        palette_id="abyss_fos_citadel",
        group="eon_abyss_gbc",
        biome_key="abyss_fortress_of_secrets",
        target_kit_or_profile="abyss_gbc $EE (onox/rites 0x00C..0x09D)",
        title="Abyss GBC #2: Fortress Citadel (Onox/Rites)",
        polarity="recessed_floor",
        system="eon_abyss_gbc",
        rationale=(
            "Harmonizes Fortress of Secrets main stone & Dark Link wing with OW 0x4B/0x56 fortress "
            "outer perimeter: dark storm-obsidian & twilight-slate ashlar walls (262->226 deg) over "
            "deep volcanic-charcoal courtyard flagstones, punctuated by burning Fortress amber-gold doors."
        ),
        walls_row5=RampSpec(
            L_stops=(0.16, 0.26, 0.37, 0.48, 0.59, 0.70, 0.80),
            hue_shadow=265.0,
            hue_mid=244.0,
            hue_high=218.0,
            C_shadow=0.034,
            C_mid=0.058,
            C_high=0.034,
            hue_path="shortest",
        ),
        doors_row2=RampSpec(
            L_stops=(0.20, 0.32, 0.45, 0.58, 0.70, 0.81, 0.90),
            hue_shadow=34.0,
            hue_mid=66.0,
            hue_high=86.0,
            C_shadow=0.052,
            C_mid=0.145,
            C_high=0.095,
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.20, 0.27, 0.34, 0.41, 0.49, 0.57),
            hue_shadow=310.0,
            hue_mid=348.0,
            hue_high=24.0,
            C_shadow=0.020,
            C_mid=0.038,
            C_high=0.026,
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.32, 0.41, 0.50, 0.59, 0.68),
            hue_shadow=275.0,
            hue_mid=255.0,
            hue_high=232.0,
            C_shadow=0.026,
            C_mid=0.055,
            C_high=0.036,
            hue_path="shortest",
        ),
        exterior_ref_words=(0x14A5, 0x21D1, 0x228D, 0x086D, 0x3F5E),
        kit_notes="Unifies onox (c3/4 slate/teal) and rites (purple obsidian) under OW 0x4B/0x46 contrast.",
    ),
    AuditionSpec(
        palette_id="abyss_fos_rites_finale",
        group="eon_abyss_gbc",
        biome_key="abyss_fortress_of_secrets",
        target_kit_or_profile="abyss_gbc $EE (finale 0x000,0x010,kydreeok 0x002)",
        title="Abyss GBC #3: Fortress Finale & Sacred Gold",
        polarity="recessed_floor",
        system="eon_abyss_gbc",
        rationale=(
            "Preserves Beat 3 Finale sacred gold brick (44->76 deg) & Beat 2 royal copper dignity while "
            "darkening obsidian-lapis flagstones (262->235 deg) and adding high-contrast royal cobalt "
            "& sapphire-blue Triforce dais/door accents."
        ),
        walls_row5=RampSpec(
            L_stops=(0.18, 0.29, 0.41, 0.54, 0.66, 0.77, 0.87),
            hue_shadow=28.0,
            hue_mid=58.0,
            hue_high=84.0,
            C_shadow=0.044,
            C_mid=0.118,
            C_high=0.082,
        ),
        doors_row2=RampSpec(
            L_stops=(0.18, 0.30, 0.42, 0.55, 0.67, 0.78, 0.88),
            hue_shadow=268.0,
            hue_mid=248.0,
            hue_high=215.0,
            C_shadow=0.055,
            C_mid=0.145,
            C_high=0.095,
            hue_path="shortest",
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.21, 0.28, 0.35, 0.43, 0.51, 0.59),
            hue_shadow=278.0,
            hue_mid=260.0,
            hue_high=240.0,
            C_shadow=0.024,
            C_mid=0.048,
            C_high=0.032,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.33, 0.42, 0.51, 0.60, 0.69),
            hue_shadow=342.0,
            hue_mid=16.0,
            hue_high=44.0,
            C_shadow=0.030,
            C_mid=0.092,
            C_high=0.058,
        ),
        exterior_ref_words=(0x14A5, 0x21D1, 0x228D, 0x086D, 0x3F5E),
        kit_notes="Royal Lapis Row2 pairs with Sacred Gold walls & Crimson sanctuary carpet accent.",
    ),
    AuditionSpec(
        palette_id="abyss_dream_root_twilight",
        group="eon_abyss_gbc",
        biome_key="abyss_dream_root",
        target_kit_or_profile="OOSR $014C / OW $5A (Dream Root GBC)",
        title="Abyss GBC #4: Dream Root Twilight & Moon-Pearl",
        polarity="recessed_floor",
        system="eon_abyss_gbc",
        rationale=(
            "Visually opposite Light World Root Nexus warm tan oak: GBC twilight root-bark walls "
            "(298 deg violet-ebony shadow warming subtly to shaded dusk-bark 348 deg) over deep "
            "moon-pool indigo & dream-canopy floors (235->192 deg) and pale pearlescent moon-pearl doors."
        ),
        walls_row5=RampSpec(
            L_stops=(0.15, 0.24, 0.34, 0.44, 0.54, 0.65, 0.75),
            hue_shadow=264.0,
            hue_mid=278.0,
            hue_high=305.0,
            C_shadow=0.046,
            C_mid=0.092,
            C_high=0.056,
            hue_path="shortest",
        ),
        doors_row2=RampSpec(
            L_stops=(0.21, 0.35, 0.49, 0.63, 0.75, 0.85, 0.93),
            hue_shadow=215.0,
            hue_mid=182.0,
            hue_high=166.0,
            C_shadow=0.042,
            C_mid=0.088,
            C_high=0.048,
            hue_path="shortest",
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.19, 0.25, 0.31, 0.38, 0.45, 0.52),
            hue_shadow=210.0,
            hue_mid=168.0,
            hue_high=148.0,
            C_shadow=0.024,
            C_mid=0.056,
            C_high=0.038,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.32, 0.41, 0.50, 0.59, 0.68),
            hue_shadow=222.0,
            hue_mid=172.0,
            hue_high=152.0,
            C_shadow=0.024,
            C_mid=0.056,
            C_high=0.038,
            hue_path="shortest",
        ),
        exterior_ref_words=(0x3D26, 0x2A04, 0x190C, 0x1E6E, 0x7BDC),
        kit_notes="Strictly GBC Dream Root style anchored to OW 0x5A twin moon pools & shaded sanctuary.",
    ),
    AuditionSpec(
        palette_id="abyss_eon_goron_lupo",
        group="eon_abyss_gbc",
        biome_key="abyss_goron_volcanic",
        target_kit_or_profile="Eon Goron Caves (OW $5E / Lupo 0x112)",
        title="Abyss GBC #5: Eon Goron / Lupo Ash & Ironstone",
        polarity="recessed_floor",
        system="eon_abyss_gbc",
        rationale=(
            "Harmonized directly with OW 0x5E Lupo Mountain: warm terracotta-iron cliff walls "
            "($190C/$2192, 342->36 deg) framing cool blue-lavender volcanic-ash floors ($5671/$5A54, "
            "250->225 deg) and bright Lupo forge-gold GBC doors."
        ),
        walls_row5=RampSpec(
            L_stops=(0.16, 0.26, 0.37, 0.48, 0.59, 0.70, 0.80),
            hue_shadow=340.0,
            hue_mid=20.0,
            hue_high=44.0,
            C_shadow=0.032,
            C_mid=0.078,
            C_high=0.048,
        ),
        doors_row2=RampSpec(
            L_stops=(0.20, 0.33, 0.46, 0.59, 0.71, 0.81, 0.90),
            hue_shadow=40.0,
            hue_mid=72.0,
            hue_high=90.0,
            C_shadow=0.048,
            C_mid=0.145,
            C_high=0.095,
        ),
        lower_row3=RampSpec(
            L_stops=(0.15, 0.22, 0.30, 0.38, 0.46, 0.54, 0.62),
            hue_shadow=265.0,
            hue_mid=244.0,
            hue_high=222.0,
            C_shadow=0.024,
            C_mid=0.048,
            C_high=0.032,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.32, 0.41, 0.50, 0.59, 0.68),
            hue_shadow=250.0,
            hue_mid=222.0,
            hue_high=200.0,
            C_shadow=0.020,
            C_mid=0.042,
            C_high=0.028,
            hue_path="shortest",
        ),
        exterior_ref_words=(0x5671, 0x5A54, 0x2192, 0x086D, 0x19FF),
        kit_notes="Distinguishes Lupo/Eon Goron caves visually from Light World D6 canyon sand.",
    ),
    AuditionSpec(
        palette_id="abyss_volcanic_caves",
        group="eon_abyss_gbc",
        biome_key="abyss_goron_volcanic",
        target_kit_or_profile="abyss_gbc volcanic ($2A: 0x004, 0x013..0x024)",
        title="Abyss GBC #6: Volcanic Caves ($2A vs 0x43/0x4B)",
        polarity="recessed_floor",
        system="eon_abyss_gbc",
        rationale=(
            "Adapted for Subrosia volcanic GBC rooms (0x004..0x024) anchored in OW 0x43 Lava Lands: "
            "deep quenched garnet-basalt walls (325->14 deg, controlled chroma) over dark soot-cobalt "
            "floors (245->215 deg) so glowing magma trenches ($046D/$267F/$47FF) and molten-gold doors pop."
        ),
        walls_row5=RampSpec(
            L_stops=(0.16, 0.25, 0.35, 0.45, 0.56, 0.66, 0.76),
            hue_shadow=324.0,
            hue_mid=358.0,
            hue_high=24.0,
            C_shadow=0.028,
            C_mid=0.068,
            C_high=0.044,
        ),
        doors_row2=RampSpec(
            L_stops=(0.20, 0.33, 0.46, 0.59, 0.71, 0.81, 0.90),
            hue_shadow=36.0,
            hue_mid=66.0,
            hue_high=86.0,
            C_shadow=0.052,
            C_mid=0.145,
            C_high=0.095,
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.20, 0.26, 0.33, 0.40, 0.47, 0.55),
            hue_shadow=252.0,
            hue_mid=226.0,
            hue_high=205.0,
            C_shadow=0.022,
            C_mid=0.044,
            C_high=0.028,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.33, 0.42, 0.51, 0.60, 0.69),
            hue_shadow=10.0,
            hue_mid=34.0,
            hue_high=56.0,
            C_shadow=0.045,
            C_mid=0.125,
            C_high=0.085,
        ),
        exterior_ref_words=(0x5671, 0x5A54, 0x2192, 0x086D, 0x19FF),
        kit_notes="Pairs with OW 0x43 obsidian crimson without red-orange magma edge bleed.",
    ),
    AuditionSpec(
        palette_id="abyss_gbc_houses_cottages",
        group="eon_abyss_gbc",
        biome_key="abyss_houses_caves",
        target_kit_or_profile="abyss_gbc $EC (house/windmill 0x00F..0x122,0x0C9)",
        title="Abyss GBC #7: Houses, Cottages & Windmill",
        polarity="recessed_floor",
        system="eon_abyss_gbc",
        rationale=(
            "Grounded in Abyss Village OW 0x58/0x63/0x76 warm timber cottages ($216E/$29F3) and canal "
            "slate: sunlit GBC cream-walnut timber walls (34->66 deg) over deeper dark hearth-slate "
            "planks (238->205 deg) with vivid teal-cobalt hearth & entry contrast."
        ),
        walls_row5=RampSpec(
            L_stops=(0.18, 0.29, 0.41, 0.53, 0.65, 0.76, 0.86),
            hue_shadow=340.0,
            hue_mid=44.0,
            hue_high=70.0,
            C_shadow=0.025,
            C_mid=0.072,
            C_high=0.046,
        ),
        doors_row2=RampSpec(
            L_stops=(0.18, 0.30, 0.43, 0.55, 0.67, 0.78, 0.87),
            hue_shadow=228.0,
            hue_mid=188.0,
            hue_high=166.0,
            C_shadow=0.045,
            C_mid=0.118,
            C_high=0.076,
            hue_path="shortest",
        ),
        lower_row3=RampSpec(
            L_stops=(0.15, 0.21, 0.28, 0.35, 0.43, 0.51, 0.59),
            hue_shadow=248.0,
            hue_mid=222.0,
            hue_high=200.0,
            C_shadow=0.020,
            C_mid=0.040,
            C_high=0.028,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.32, 0.41, 0.50, 0.59, 0.68),
            hue_shadow=342.0,
            hue_mid=32.0,
            hue_high=56.0,
            C_shadow=0.022,
            C_mid=0.062,
            C_high=0.040,
        ),
        exterior_ref_words=(0x45EE, 0x0A1A, 0x216E, 0x5587, 0x1E6E),
        kit_notes="Gives GBC house/windmill interiors sharp floor-to-furniture-to-wall separation.",
    ),
    AuditionSpec(
        palette_id="abyss_gbc_caves_general",
        group="eon_abyss_gbc",
        biome_key="abyss_houses_caves",
        target_kit_or_profile="abyss_gbc $EE (cave 0x0D0..0x125)",
        title="Abyss GBC #8: Abyss GBC Caves ($D0..$125)",
        polarity="recessed_floor",
        system="eon_abyss_gbc",
        rationale=(
            "Harmonized GBC cavern stone across Abyss grottos (0x0D0..0x125): cool deep spruce-teal "
            "cave rock (222->172 deg) over dark earthy charcoal soil (24->48 deg) and warm torchlit "
            "amber cave doors while preserving Row 7 GBC teal water ($3983/$5735/$5E88)."
        ),
        walls_row5=RampSpec(
            L_stops=(0.16, 0.26, 0.37, 0.48, 0.59, 0.70, 0.80),
            hue_shadow=228.0,
            hue_mid=182.0,
            hue_high=162.0,
            C_shadow=0.032,
            C_mid=0.072,
            C_high=0.045,
            hue_path="shortest",
        ),
        doors_row2=RampSpec(
            L_stops=(0.20, 0.32, 0.45, 0.58, 0.70, 0.80, 0.89),
            hue_shadow=32.0,
            hue_mid=60.0,
            hue_high=82.0,
            C_shadow=0.050,
            C_mid=0.142,
            C_high=0.095,
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.20, 0.27, 0.34, 0.41, 0.49, 0.57),
            hue_shadow=342.0,
            hue_mid=32.0,
            hue_high=52.0,
            C_shadow=0.018,
            C_mid=0.042,
            C_high=0.030,
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.32, 0.41, 0.50, 0.59, 0.68),
            hue_shadow=225.0,
            hue_mid=188.0,
            hue_high=168.0,
            C_shadow=0.022,
            C_mid=0.052,
            C_high=0.036,
            hue_path="shortest",
        ),
        exterior_ref_words=(0x45EE, 0x0A1A, 0x216E, 0x5587, 0x1E6E),
        kit_notes="Preserves GBC pal 5 teal cave water in Row 7.",
    ),
    AuditionSpec(
        palette_id="abyss_gbc_palace_origins_fairy",
        group="eon_abyss_gbc",
        biome_key="abyss_houses_caves",
        target_kit_or_profile="abyss_gbc palace & fire_fairy (0x005, 0x116)",
        title="Abyss GBC #9: Shrine of Origins & Fire Fairy",
        polarity="recessed_floor",
        system="eon_abyss_gbc",
        rationale=(
            "Harmonized with OW 0x40 Shrine of Origins courtyard ($45EE steel blue + $0A1A/$3F5E gold): "
            "Ages sea-teal & emerald palace masonry (198->158 deg) over deep twilight indigo checker "
            "floors (256->228 deg) and radiant Origins pyramid-gold doors."
        ),
        walls_row5=RampSpec(
            L_stops=(0.17, 0.27, 0.38, 0.50, 0.62, 0.73, 0.83),
            hue_shadow=218.0,
            hue_mid=172.0,
            hue_high=152.0,
            C_shadow=0.036,
            C_mid=0.088,
            C_high=0.056,
            hue_path="shortest",
        ),
        doors_row2=RampSpec(
            L_stops=(0.20, 0.33, 0.46, 0.59, 0.71, 0.81, 0.90),
            hue_shadow=38.0,
            hue_mid=68.0,
            hue_high=88.0,
            C_shadow=0.050,
            C_mid=0.148,
            C_high=0.095,
        ),
        lower_row3=RampSpec(
            L_stops=(0.14, 0.21, 0.28, 0.36, 0.44, 0.52, 0.60),
            hue_shadow=268.0,
            hue_mid=246.0,
            hue_high=224.0,
            C_shadow=0.026,
            C_mid=0.056,
            C_high=0.038,
            hue_path="shortest",
        ),
        floor_accent=RampSpec(
            L_stops=(0.16, 0.24, 0.33, 0.42, 0.51, 0.60, 0.70),
            hue_shadow=338.0,
            hue_mid=12.0,
            hue_high=40.0,
            C_shadow=0.028,
            C_mid=0.082,
            C_high=0.052,
        ),
        exterior_ref_words=(0x45EE, 0x0A1A, 0x216E, 0x5587, 0x1E6E),
        kit_notes="Distinct from Light World Shrines; bridges OW 0x40 steel/gold and Ages Palace $5A teal.",
    ),
]


def _build_kit_splices(
    walls: list[int],
    doors: list[int],
    lower: list[int],
    accent: list[int],
    preserve_d1_grass: bool,
    is_shrine_of_power: bool,
    d1_grass_pair: tuple[int, int] | None = None,
    water_row7_lo: tuple[int, ...] | None = None,
) -> dict[str, Any]:
    """Build exact 90-word CGRAM splice blocks compatible with *.kit.json."""
    row3_hi_safe = list(lower)
    preserved_slots: dict[str, str] = {}
    if d1_grass_pair is not None:
        row3_hi_safe[1] = d1_grass_pair[0]
        row3_hi_safe[4] = d1_grass_pair[1]
        preserved_slots["row3_hi+1 (word 24, grass dark)"] = format_hex_word(d1_grass_pair[0])
        preserved_slots["row3_hi+4 (word 27, grass lit)"] = format_hex_word(d1_grass_pair[1])
    elif preserve_d1_grass:
        for offset, word in D1_PRESERVED_GRASS_SLOTS.items():
            row3_hi_safe[offset] = word
            preserved_slots[f"row3_hi+{offset} (word {23 + offset})"] = format_hex_word(word)

    blocks: list[dict[str, Any]] = [
        {"first": 0, "role": "doors_row2_lo", "words": [format_hex_word(w) for w in doors]},
        {"first": 8, "role": "doors_row2_hi", "words": [format_hex_word(w) for w in doors]},
        {"first": 23, "role": "lower_row3_hi", "words": [format_hex_word(w) for w in row3_hi_safe]},
        {"first": 38, "role": "floor_accent_row4_hi", "words": [format_hex_word(w) for w in accent]},
        {"first": 53, "role": "walls_row5_hi", "words": [format_hex_word(w) for w in walls]},
    ]
    if is_shrine_of_power:
        blocks.append(
            {
                "first": 75,
                "role": "cave_of_flames_lava_row7_lo (fixed)",
                "words": [format_hex_word(w) for w in SHRINE_OF_POWER_LAVA_ROW7],
            }
        )
    elif water_row7_lo is not None:
        blocks.append(
            {
                "first": 75,
                "role": "water_row7_lo (shore[0..3] + animated_water[4..6])",
                "words": [format_hex_word(w) for w in water_row7_lo],
            }
        )
        blocks.append(
            {
                "first": 79,
                "role": "water_row7_lo_animated_only (3 water shades)",
                "words": [format_hex_word(w) for w in water_row7_lo[4:7]],
            }
        )
    return {
        "preserved_slots": preserved_slots,
        "cgram_blocks": blocks,
    }


def _shrine_row2_bleed_audit(doors: list[int]) -> dict[str, Any]:
    """Verify Shrine Row 2 doors stay isolated from magma orange and neon cyan."""
    orange_bleed = []
    cyan_bleed = []
    for w in doors:
        L, C, h = srgb_to_oklch(bgr555_to_srgb(w))
        if 20.0 <= h <= 82.0 and C >= 0.075:
            orange_bleed.append(format_hex_word(w))
        if 170.0 <= h <= 255.0 and C >= 0.055:
            cyan_bleed.append(format_hex_word(w))
    return {
        "magma_orange_bleed_words": orange_bleed,
        "neon_cyan_bleed_words": cyan_bleed,
        "is_isolated": not orange_bleed and not cyan_bleed,
    }


def build_audition_entry(spec: AuditionSpec) -> dict[str, Any]:
    """Synthesize and analyze one complete dungeon/cave palette audition."""
    walls = synthesize_ramp(spec.walls_row5)
    doors = synthesize_ramp(spec.doors_row2)
    lower = synthesize_ramp(spec.lower_row3)
    accent = synthesize_ramp(spec.floor_accent)
    water_words = (
        D1_WATER_ALTERNATES[spec.water_key]["row7_lo"]
        if spec.water_key is not None
        else None
    )

    contrast: dict[str, Any] = {
        "wall_vs_floor": pair_contrast_metrics(walls, lower),
        "door_vs_wall": pair_contrast_metrics(doors, walls),
        "door_vs_floor": pair_contrast_metrics(doors, lower),
        "door_highlight_wcag_vs_wall_mid": round(
            contrast_ratio(bgr555_to_srgb(doors[5]), bgr555_to_srgb(walls[3])), 2
        ),
    }
    if spec.is_shrine_of_power:
        contrast["wall_vs_lava"] = pair_contrast_metrics(walls, SHRINE_OF_POWER_LAVA_ROW7)
        contrast["floor_vs_lava"] = pair_contrast_metrics(lower, SHRINE_OF_POWER_LAVA_ROW7)
        contrast["door_vs_lava"] = pair_contrast_metrics(doors, SHRINE_OF_POWER_LAVA_ROW7)
        contrast["row2_isolation_audit"] = _shrine_row2_bleed_audit(doors)
    if water_words is not None:
        # Compare lower/door body tones against the 3 animated water shades ([4..6], words 79..81).
        water_body = water_words[4:7]
        lower_rgbs = [bgr555_to_srgb(w) for w in lower[2:5]]
        door_rgbs = [bgr555_to_srgb(w) for w in doors[2:5]]
        w_rgbs = [bgr555_to_srgb(w) for w in water_body]
        contrast["floor_vs_water"] = {
            "midtone_mean_delta_e": round(
                sum(oklab_delta_e(a, b) for a, b in zip(lower_rgbs, w_rgbs)) / len(w_rgbs), 4
            )
        }
        contrast["door_vs_water"] = {
            "midtone_mean_delta_e": round(
                sum(oklab_delta_e(a, b) for a, b in zip(door_rgbs, w_rgbs)) / len(w_rgbs), 4
            )
        }

    entry: dict[str, Any] = {
        "palette_id": spec.palette_id,
        "system": spec.system,
        "group": spec.group,
        "biome_key": spec.biome_key,
        "target_kit_or_profile": spec.target_kit_or_profile,
        "title": spec.title,
        "polarity": spec.polarity,
        "is_shrine_of_power": spec.is_shrine_of_power,
        "rationale": spec.rationale,
        "kit_notes": spec.kit_notes,
        "exterior_ref_words": [format_hex_word(w) for w in spec.exterior_ref_words],
        "ramps": {
            "walls_row5": [format_hex_word(w) for w in walls],
            "doors_row2": [format_hex_word(w) for w in doors],
            "lower_row3": [format_hex_word(w) for w in lower],
            "floor_accent": [format_hex_word(w) for w in accent],
        },
        "ramp_analysis": {
            "walls_row5": analyze_ramp(walls),
            "doors_row2": analyze_ramp(doors),
            "lower_row3": analyze_ramp(lower),
            "floor_accent": analyze_ramp(accent),
        },
        "contrast_audit": contrast,
        "kit_splices": _build_kit_splices(
            walls,
            doors,
            lower,
            accent,
            preserve_d1_grass=spec.preserve_d1_grass,
            is_shrine_of_power=spec.is_shrine_of_power,
            d1_grass_pair=spec.d1_grass_pair,
            water_row7_lo=water_words,
        ),
    }
    if spec.d1_grass_pair is not None:
        entry["d1_refined_grass"] = {
            "row3_hi_word24_dark": format_hex_word(spec.d1_grass_pair[0]),
            "row3_hi_word27_lit": format_hex_word(spec.d1_grass_pair[1]),
            "srgb_hex": [bgr555_to_hex(w) for w in spec.d1_grass_pair],
            "olive_mud_count": count_olive_mud_tones(list(spec.d1_grass_pair)),
        }
    if spec.water_key is not None and water_words is not None:
        entry["water_alternate"] = {
            "key": spec.water_key,
            "label": D1_WATER_ALTERNATES[spec.water_key]["label"],
            "row7_lo": [format_hex_word(w) for w in water_words],
            "animated_water_words_79_81": [format_hex_word(w) for w in water_words[4:7]],
        }
    if spec.bark_kit_specs is not None:
        entry["bark_kit_rows"] = {
            name: [format_hex_word(w) for w in synthesize_ramp(rspec)]
            for name, rspec in spec.bark_kit_specs.items()
        }
    if spec.system == "eon_abyss_gbc":
        entry["gbc_3tone_triads"] = {
            name: [format_hex_word(r[1]), format_hex_word(r[3]), format_hex_word(r[5])]
            for name, r in (
                ("walls_row5", walls),
                ("doors_row2", doors),
                ("lower_row3", lower),
                ("floor_accent", accent),
            )
        }
    return entry


def _build_audits(entries_by_id: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Compile comparative hardware/color-theory audits across legacy & new palettes."""
    # D1 Nov 22 olive audit
    olive_legacy_words = [srgb_to_bgr555(*rgb) for rgb in NOV22_RAMP_MOSSY_STONE_RGB]
    d1_optb_ids = [
        "d1_optb_dark_walnut_spore",
        "d1_optb_deep_pine_slate",
        "d1_optb_umbrage_cedar_moss",
    ]

    # D6 existing vs harmonized door/wall contrast audit
    d6_old_comparison: dict[str, Any] = {}
    for kit_name, ramps in EXISTING_D6_RAMPS.items():
        d6_old_comparison[kit_name] = {
            "existing_walls_row5": [format_hex_word(w) for w in ramps["walls_row5"]],
            "existing_doors_row2": [format_hex_word(w) for w in ramps["doors_row2"]],
            "existing_door_vs_wall": pair_contrast_metrics(
                ramps["doors_row2"], ramps["walls_row5"]
            ),
        }

    return {
        "d1_v6_git_history_audit": {
            "commits_checked": ["03bf048be", "58f679258"],
            "summary": (
                "Commit 03bf048be patched Row 2 LO/HI (first=1,9) and word 88 ($360E); commit "
                "58f679258 dropped first=1,9 and w88 because vanilla D1 tiles shared Row 2 with "
                "floor/water and w88 painted over $015 roof fills. For Gate 3 with DFR1 doors on "
                "surround-stripped D1 rooms, splice doors_row2 safely into first=0/8; for vanilla "
                "door fallback, restrict to walls_row5 + floor_accent and lock Row3 HI [24]=$19C6, [27]=$2669."
            ),
        },
        "d1_option_b_olive_audit": {
            "legacy_ramp_name": "Nov 22 build_d1_proto.py RAMP_MOSSY_STONE",
            "legacy_analysis": analyze_ramp(olive_legacy_words),
            "new_option_b_olive_counts": {
                pid: {
                    ramp_k: entries_by_id[pid]["ramp_analysis"][ramp_k]["olive_mud_count"]
                    for ramp_k in ("walls_row5", "doors_row2", "lower_row3", "floor_accent")
                }
                for pid in d1_optb_ids
            },
        },
        "shrine_of_power_lava_audit": {
            "fixed_lava_row7_lo": [format_hex_word(w) for w in SHRINE_OF_POWER_LAVA_ROW7],
            "variants": {
                pid: {
                    "wall_vs_lava": entries_by_id[pid]["contrast_audit"]["wall_vs_lava"],
                    "floor_vs_lava": entries_by_id[pid]["contrast_audit"]["floor_vs_lava"],
                }
                for pid in (
                    "sop_earth_boulders",
                    "sop_redrock_caldera",
                    "sop_mc_deepwood_lava",
                    "sop_mc_sandstone",
                )
            },
        },
        "d6_goron_mines_audit": {
            "existing_kits": d6_old_comparison,
            "harmonized_fixes": {
                pid: {
                    "walls_row5": entries_by_id[pid]["ramps"]["walls_row5"],
                    "doors_row2": entries_by_id[pid]["ramps"]["doors_row2"],
                    "door_vs_wall": entries_by_id[pid]["contrast_audit"]["door_vs_wall"],
                }
                for pid in ("d6_goron_timber_harmonized", "d6_goron_faceted_harmonized", "d6_goron_sandstone_paired")
            },
            "sandstone_vs_regional_caves_dE": pair_contrast_metrics(
                [parse_hex_word(w) for w in entries_by_id["d6_goron_sandstone_paired"]["ramps"]["walls_row5"]],
                [parse_hex_word(w) for w in entries_by_id["kalyxo_caves_hill_grottos"]["ramps"]["walls_row5"]],
            ),
            "preserved_slots": "Keep Row 6 HI [68..71] canyon sand ($25B0,$2DF2,$3634,$3A77) and Row 3 LO [17..22] mine metal.",
        },
        "kalyxo_regional_caves_audit": {
            "vanilla_palettes": {
                k: {
                    **{kk: vv for kk, vv in v.items() if kk not in ("walls_row5", "row7_lo")},
                    **(
                        {"walls_row5": [format_hex_word(w) for w in v["walls_row5"]]}
                        if "walls_row5" in v
                        else {}
                    ),
                    **(
                        {"row7_lo": [format_hex_word(w) for w in v["row7_lo"]]}
                        if "row7_lo" in v
                        else {}
                    ),
                }
                for k, v in CAVE_PALETTE_AUDITS.items()
            },
            "harmonized_replacements": {
                pid: {
                    "walls_row5": entries_by_id[pid]["ramps"]["walls_row5"],
                    "doors_row2": entries_by_id[pid]["ramps"]["doors_row2"],
                    "lower_row3": entries_by_id[pid]["ramps"]["lower_row3"],
                    "door_vs_wall": entries_by_id[pid]["contrast_audit"]["door_vs_wall"],
                }
                for pid in ("kalyxo_caves_hill_grottos", "kalyxo_caves_oasis")
            },
        },
        "light_world_root_nexus_audit": {
            "strict_separation_from_abyss_gbc": True,
            "ow_exterior": "OW 0x80 Old Maku Tree Grove",
            "routed_rooms": ["0x012", "0x022"],
            "unrouted_expanded_rooms": ["0x135", "0x136", "0x137", "0x138", "0x139", "0x13A"],
            "room_header_pal_blk": "palette=17 ($22/$11), blockset=3 across 0x012,0x022,0x135..0x13A",
            "finding": (
                "Rooms 0x135..0x13A share Light World Maku Tree palette=17 & blockset=3 with 0x012/0x022 "
                "but lack hos_timber_a entries in wall_profiles.json; preserve Row 7 LO sanctuary blue water "
                "and keep warm heartwood/emerald SNES identity separate from Eon Abyss Dream Root (0x14C)."
            ),
        },
        "eon_abyss_gbc_audit": {
            "strict_separation_from_light_world_root": True,
            "systems_covered": [
                "Inside Lord Jabu-Jabu ($20: 0x130..0x134, 0x140..0x144 vs OW 0x7A)",
                "Fortress of Secrets ($EE onox/rites/fire/frost/kydreeok/finale vs OW 0x4B/0x56)",
                "Dream Root (OOSR $014C vs OW 0x5A twilight moon grove)",
                "Eon Goron Caves (OW 0x5E / Lupo 0x112) & Volcanic Caves ($2A: 0x004..0x024 vs OW 0x43)",
                "Abyss GBC Houses ($EC 0x00F..0x122, 0x0C9), Caves ($EE 0x0D0..0x125), Origins/Fairy (0x005, 0x116)",
            ],
            "note": "Each Eon Abyss entry includes both full 7-word CGRAM ramps and 3-tone GBC triads ([1,3,5]).",
        },
    }


def build_exterior_color_theory_catalog() -> dict[str, Any]:
    """Generate the complete Data/graphics/mcgfx_catalog/exterior_color_theory.json document."""
    biomes_dict = {
        b.key: {
            "label": b.label,
            "ow_maps": b.ow_maps,
            "entrances": b.entrances,
            "dungeon_rooms": b.dungeon_rooms,
            "base_pal_ids": b.base_pal_ids,
            "swatches": [
                {
                    "word": format_hex_word(parse_hex_word(s["word"])),
                    "hex": bgr555_to_hex(s["word"]),
                    "role": s["role"],
                }
                for s in b.swatches
            ],
            "theme_summary": b.theme_summary,
        }
        for b in EXTERIOR_BIOMES
    }

    auditions = [build_audition_entry(spec) for spec in AUDITION_SPECS]
    entries_by_id = {entry["palette_id"]: entry for entry in auditions}

    grouped: dict[str, list[str]] = {}
    systems: dict[str, list[str]] = {}
    for entry in auditions:
        grouped.setdefault(entry["group"], []).append(entry["palette_id"])
        systems.setdefault(entry["system"], []).append(entry["palette_id"])

    return {
        "schema_version": "1.2.0",
        "rom_reference": "/private/tmp/oos-phase2-20261128/oos168x.sfc",
        "generator": "Scripts/Generate/color_theory_palettes.py",
        "cgram_slot_map": {
            "0": "Row 2 LO (doors/flanks $140-$171, 7 words)",
            "8": "Row 2 HI (doors/shutters/stairs/keyholes, 7 words)",
            "23": "Row 3 HI (BG2 lower wall & floor fl1=1; D1 grass words +1=24, +4=27)",
            "38": "Row 4 HI (floor_accent / diagonal border / trim, 7 words)",
            "53": "Row 5 HI (BG1 main walls/corners/diagonals, 7 words)",
            "68": "Row 6 HI (sand/carpeting; preserve on D6)",
            "75": "Row 7 LO (animated water/ice/lava; fixed CaveOfFlames1 in SoP; D1 water=[79..81])",
        },
        "exterior_biomes": biomes_dict,
        "d1_water_alternates": {
            key: {
                "label": val["label"],
                "rationale": val["rationale"],
                "row7_lo": [format_hex_word(w) for w in val["row7_lo"]],
                "shore_words_75_78": [format_hex_word(w) for w in val["row7_lo"][:4]],
                "animated_water_words_79_81": [format_hex_word(w) for w in val["row7_lo"][4:7]],
                "splices": [
                    {"first": 75, "words": [format_hex_word(w) for w in val["row7_lo"]]},
                    {"first": 79, "words": [format_hex_word(w) for w in val["row7_lo"][4:7]]},
                ],
            }
            for key, val in D1_WATER_ALTERNATES.items()
        },
        "systems": systems,
        "groups": grouped,
        "light_world_root_nexus": {
            "system": "light_world_root_nexus",
            "rooms": ["0x012", "0x022", "0x135", "0x136", "0x137", "0x138", "0x139", "0x13A"],
            "exterior_biome": "LW_root_nexus",
            "palettes": {
                pid: entries_by_id[pid] for pid in systems.get("light_world_root_nexus", [])
            },
        },
        "witch_hut_and_lw_houses": {
            "system": "light_world_houses",
            "rooms": ["0x109 (Witch's Hut)", "0x104", "0x101", "0x108", "0x11A", "0x107", "0x119"],
            "exterior_biomes": ["LW_witch_hut", "LW_houses"],
            "palettes": {
                pid: entries_by_id[pid] for pid in systems.get("light_world_houses", [])
            },
        },
        "eon_abyss_gbc": {
            "system": "eon_abyss_gbc",
            "exterior_biomes": [
                "abyss_jabu_jabu",
                "abyss_fortress_of_secrets",
                "abyss_dream_root",
                "abyss_goron_volcanic",
                "abyss_houses_caves",
            ],
            "palettes": {
                pid: entries_by_id[pid] for pid in systems.get("eon_abyss_gbc", [])
            },
        },
        "auditions": entries_by_id,
        "audits": _build_audits(entries_by_id),
    }


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        ["/System/Library/Fonts/Menlo.ttc", "/System/Library/Fonts/SFNSMono.ttf"]
        if not bold
        else ["/System/Library/Fonts/HelveticaNeue.ttc", "/System/Library/Fonts/Menlo.ttc"]
    )
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def render_swatch_sheet(catalog: dict[str, Any], out_path: Path) -> Path:
    """Render a crisp labeled harmony swatch PNG across all systems and auditions."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    auditions: dict[str, dict[str, Any]] = catalog["auditions"]
    ordered_ids = list(auditions.keys())

    section_titles = {
        "kalyxo_light_world": "SECTION 1 — KALYXO LIGHT WORLD DUNGEONS & CAVES (PHASE 3 D1 OVERHAUL, SHRINE ROW-2 ISOLATION, GORON SANDSTONE)",
        "light_world_root_nexus": "SECTION 2 — LIGHT WORLD ROOT NEXUS (0x012, 0x022, 0x135..0x13A — SEPARATE FROM EON ABYSS)",
        "light_world_houses": "SECTION 3 — WITCH'S HUT (INTERIOR5.PNG PLUM-BARK) & LIGHT WORLD HOUSES (0x104, 0x101/108/11A, 0x107/119)",
        "eon_abyss_gbc": "SECTION 4 — EON ABYSS GBC SYSTEM (JABU, FORTRESS, DREAM ROOT $014C, GORON, VOLCANIC, HOUSES/CAVES)",
    }
    section_colors = {
        "kalyxo_light_world": (242, 200, 96),
        "light_world_root_nexus": (110, 224, 148),
        "light_world_houses": (245, 168, 210),
        "eon_abyss_gbc": (146, 178, 255),
    }

    row_h = 84
    sec_h = 34
    header_h = 88
    footer_h = 46
    width = 1800

    # Compute exact canvas height with contiguous section headers
    sec_order = {
        "kalyxo_light_world": 0,
        "light_world_root_nexus": 1,
        "light_world_houses": 2,
        "eon_abyss_gbc": 3,
    }
    ordered_ids = sorted(ordered_ids, key=lambda k: sec_order.get(auditions[k]["system"], 99))
    items: list[tuple[str, Any]] = []
    seen_sys: str | None = None
    for pid in ordered_ids:
        sys_key = auditions[pid]["system"]
        if sys_key != seen_sys:
            items.append(("sec", sys_key))
            seen_sys = sys_key
        items.append(("row", pid))
    total_body = sum(sec_h if kind == "sec" else row_h for kind, _ in items)
    height = header_h + total_body + footer_h

    bg = (18, 20, 26)
    panel_even = (24, 27, 35)
    panel_odd = (29, 33, 42)
    border_col = (52, 58, 74)
    text_main = (236, 240, 248)
    text_dim = (165, 174, 194)
    accent_gold = (242, 200, 96)

    img = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(img)

    f_title = _load_font(22, bold=True)
    f_sub = _load_font(13)
    f_sec = _load_font(13, bold=True)
    f_row = _load_font(14, bold=True)
    f_meta = _load_font(11)
    f_col = _load_font(12, bold=True)

    draw.text(
        (24, 16),
        "Oracle of Secrets — Exterior-Matched Dungeon Color Theory Palettes (SNES 3BPP BGR555 / Oklab)",
        fill=text_main,
        font=f_title,
    )
    draw.text(
        (24, 46),
        "ROM ref: oos168x.sfc  |  Oklab hue-shifted ramps  |  Light World Root Nexus vs Eon Abyss GBC separated  |  Lava Row 7 & D1 Grass verified",
        fill=text_dim,
        font=f_sub,
    )

    col_x = {
        "label": 24,
        "ext": 484,
        "wall": 684,
        "floor": 964,
        "accent": 1244,
        "door": 1524,
    }
    headers = [
        ("DUNGEON / AUDITION", col_x["label"]),
        ("EXTERIOR REF (5)", col_x["ext"]),
        ("WALLS ROW 5 HI (7)", col_x["wall"]),
        ("FLOOR ROW 3 HI (7)", col_x["floor"]),
        ("FLOOR ACCENT ROW 4 (7)", col_x["accent"]),
        ("DOORS / STAIRS ROW 2 (7)", col_x["door"]),
    ]
    for title, x in headers:
        draw.text((x, 66), title, fill=accent_gold, font=f_col)

    sw_w = 34
    sw_h = 26
    y_cur = header_h
    row_counter = 0

    for kind, val in items:
        if kind == "sec":
            draw.rectangle([14, y_cur + 4, width - 14, y_cur + sec_h - 4], fill=(34, 38, 52), outline=(66, 74, 98))
            draw.text((24, y_cur + 9), section_titles[val], fill=section_colors[val], font=f_sec)
            y_cur += sec_h
            continue

        pid = val
        entry = auditions[pid]
        y0 = y_cur
        row_bg = panel_even if row_counter % 2 == 0 else panel_odd
        row_counter += 1
        draw.rectangle([14, y0 + 3, width - 14, y0 + row_h - 3], fill=row_bg, outline=border_col)

        draw.text((col_x["label"], y0 + 9), entry["title"][:50], fill=text_main, font=f_row)
        ca = entry["contrast_audit"]
        wf = ca["wall_vs_floor"]
        dw = ca["door_vs_wall"]
        olive_total = sum(
            entry["ramp_analysis"][rk]["olive_mud_count"]
            for rk in ("walls_row5", "doors_row2", "lower_row3", "floor_accent")
        )
        stat_line = (
            f"W/F dE:{wf['midtone_mean_delta_e']:.2f} dL:{wf['midtone_abs_dL']:.2f} | "
            f"D/W dE:{dw['midtone_mean_delta_e']:.2f} | Olive:{olive_total}"
        )
        draw.text((col_x["label"], y0 + 31), stat_line, fill=text_dim, font=f_meta)
        if entry["is_shrine_of_power"]:
            fl = ca["floor_vs_lava"]
            wl = ca["wall_vs_lava"]
            iso = "Row2 OK" if ca["row2_isolation_audit"]["is_isolated"] else "BLEED"
            sop_line = f"{entry['target_kit_or_profile']} | {iso} | Lava W:{wl['midtone_mean_delta_e']:.2f} F:{fl['midtone_mean_delta_e']:.2f}"
            draw.text((col_x["label"], y0 + 50), sop_line[:62], fill=(255, 168, 92), font=f_meta)
        elif "d1_refined_grass" in entry:
            dg = entry["d1_refined_grass"]
            wt = entry["water_alternate"]["key"]
            draw.text(
                (col_x["label"], y0 + 50),
                f"P3 Grass: {dg['row3_hi_word24_dark']}/{dg['row3_hi_word27_lit']} | {wt}",
                fill=(120, 220, 145),
                font=f_meta,
            )
        elif entry["kit_splices"]["preserved_slots"]:
            draw.text(
                (col_x["label"], y0 + 50),
                f"{entry['target_kit_or_profile']} | Grass locked: $19C6/$2669",
                fill=(120, 220, 130),
                font=f_meta,
            )
        else:
            draw.text((col_x["label"], y0 + 50), entry["target_kit_or_profile"][:58], fill=(140, 156, 185), font=f_meta)

        for j, w_hex in enumerate(entry["exterior_ref_words"]):
            x = col_x["ext"] + j * (sw_w + 2)
            rgb = bgr555_to_srgb(w_hex)
            draw.rectangle([x, y0 + 14, x + sw_w, y0 + 14 + sw_h], fill=rgb, outline=(90, 96, 114))
            draw.text((x, y0 + 44), w_hex[1:], fill=text_dim, font=f_meta)

        ramp_cols = [
            ("walls_row5", col_x["wall"]),
            ("lower_row3", col_x["floor"]),
            ("floor_accent", col_x["accent"]),
            ("doors_row2", col_x["door"]),
        ]
        for r_key, x0 in ramp_cols:
            words = entry["ramps"][r_key]
            for j, w_hex in enumerate(words):
                x = x0 + j * (sw_w + 2)
                rgb = bgr555_to_srgb(w_hex)
                draw.rectangle([x, y0 + 14, x + sw_w, y0 + 14 + sw_h], fill=rgb, outline=(80, 86, 104))
            first_last = f"{words[0]}..{words[-1]}"
            draw.text((x0, y0 + 44), first_last, fill=text_dim, font=f_meta)
            if r_key == "floor_accent" and entry["is_shrine_of_power"]:
                for j, lw in enumerate(SHRINE_OF_POWER_LAVA_ROW7):
                    lx = x0 + j * (sw_w + 2)
                    draw.rectangle(
                        [lx, y0 + 60, lx + sw_w, y0 + 70],
                        fill=bgr555_to_srgb(lw),
                        outline=(60, 40, 40),
                    )
            elif r_key == "lower_row3" and "d1_refined_grass" in entry:
                gwords = (
                    entry["d1_refined_grass"]["row3_hi_word24_dark"],
                    entry["d1_refined_grass"]["row3_hi_word27_lit"],
                )
                for j, gw in enumerate(gwords):
                    gx = x0 + j * (sw_w + 2)
                    draw.rectangle(
                        [gx, y0 + 60, gx + sw_w, y0 + 70],
                        fill=bgr555_to_srgb(gw),
                        outline=(60, 80, 60),
                    )
            elif r_key == "floor_accent" and "water_alternate" in entry:
                for j, ww in enumerate(entry["water_alternate"]["row7_lo"]):
                    wx = x0 + j * (sw_w + 2)
                    draw.rectangle(
                        [wx, y0 + 60, wx + sw_w, y0 + 70],
                        fill=bgr555_to_srgb(ww),
                        outline=(45, 70, 85),
                    )
        y_cur += row_h

    fy = y_cur + 12
    draw.text(
        (24, fy),
        "SoP rows include fixed CaveOfFlames1 Lava Row7 beneath Floor Accent ($044D..$4FBF). All ramps strictly monotonic Oklab L in BGR555.",
        fill=text_dim,
        font=f_meta,
    )

    img.save(out_path)
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--emit-json",
        type=Path,
        default=DEFAULT_JSON_OUT,
        help="Path to write exterior_color_theory.json",
    )
    parser.add_argument(
        "--render-swatch",
        type=Path,
        default=None,
        help="Optional output PNG path for palette harmony swatch sheet",
    )
    args = parser.parse_args()

    catalog = build_exterior_color_theory_catalog()
    args.emit_json.parent.mkdir(parents=True, exist_ok=True)
    args.emit_json.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {args.emit_json} ({len(catalog['auditions'])} auditions, {len(catalog['exterior_biomes'])} biomes)")

    if args.render_swatch is not None:
        out = render_swatch_sheet(catalog, args.render_swatch)
        print(f"Rendered {out}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
