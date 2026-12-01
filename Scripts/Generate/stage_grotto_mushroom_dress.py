#!/usr/bin/env python3
"""Dress OW $10 (D1 Mushroom Grotto exterior) with Minish Cap mushrooms on a PRIVATE ROM.

Runs on top of Scripts/Generate/stage_grotto_mushroom.py output (the mushroom
house ROM: $10 slot 3 = $ED). scawful approved the dressing 2026-11-27.

Shipping path (no vanilla sheet is edited):
  * slot 3: the 16 free chars of $ED (the $3D copy area $10 never draws) get
    dress art; Data/graphics/grotto_mushroom/gED.txt carries house + dress chars.
  * slots 4/5: $10 loads two new world-0 OOSG clones instead of $57/$4C:
      $EA = $57 + dress chars in indices $10/$9E/ov10 never draw (DEKU_FREE, slot 4)
      $EB = $4C + dress chars in indices $10/$9E/ov10 never draw (DEKU_FREE, slot 5)
    Sources Data/graphics/grotto_mushroom/gEA.txt / gEB.txt plus their
    source_sprite_sheets.json entries (packed by sheet_overrides.py). Every
    other map keeps $57/$4C, so neighbours render byte-identical.
  * `--emit-data` (re)writes gED/gEA/gEB.txt from the base ROM + gED house chars.
  * --out writes the $10 slot-4/5 bytes $57/$4C -> $EA/$EB in the ZS pool row
    (PC $140504/$140505) and the Lyra directory gfx row (CRCs resealed).

Art (literal donor pixels, keyed and quantized to $10's real CGRAM high halves):
  * spotted  red cap/cream spots   Mushroom.png cap (88,2) + stem/foot (84,52)/(84,61)
                                   row 2 HI, baked on forest floor $0004
                                   tall (cap+stem+foot), medium (cap+foot), button (cap)
  * tan      Minish Woods tan stack (176,80)-(192,112), row 2 HI, floor-baked
  * orange   Minish Woods toadstool trio (337,783), row 6 HI on grass (walk-over decor)
  * glow     Minish Village pot glowing caps (502,624), row 3 HI (mint) on grass
  * violet   Minish Village pot violet/teal caps (464,646), row 7 HI on grass
  * stool    Minish Village Elder yellow stool (174,175), row 6 HI on grass, solid base

Chars: the 16 $ED chars $10 does not draw (the $3D copy area) and 16 chars of
the $57 (slot 4) / $4C (slot 5) clones that neither $10 nor its $9E overlay draws. Char indices keep the
global tile-type table: solid-type indices for blocking stems, walkable-type
indices for decor and floor-locked art (a reachability check proves no floor
pocket opens).

Modes:
  --composite BASE_PNG OUT_PNG   palette-accurate composite over a 1x z3ed render
  --contact OUT_PNG              donor vs quantized stamp sheet
  --out ROM [--preview-rom ROM]  real Tile16 defs + cells + slot bytes; preview ROM
                                 packs $ED/$EA/$EB into bank $47 (render-only, never ship)
  --emit-data                    write gED/gEA/gEB.txt into Data/graphics/grotto_mushroom/
  --emit-sheets DIR              write the same text grids to a scratch DIR
Refuses to write the live project ROM or anything under Roms/.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts/Build"))
sys.path.insert(0, str(ROOT / "Scripts/Tools"))
sys.path.insert(0, str(ROOT / "Scripts/Generate"))
sys.path.insert(0, str(ROOT / "Scripts/Build"))
import check_overworld_seams as cos  # noqa: E402
import lz2  # noqa: E402
import scene_intent_common as sic  # noqa: E402
import sheet_codec  # noqa: E402

LIVE_PROJECT_ROM = Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"
MC = Path.home() / "Zelda/Graphics/Minish"
D_MUSH = MC / "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Miscellaneous - Mushroom.png"
D_WOODS = MC / "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Minish Woods.png"
D_VILLAGE = MC / "Game Boy Advance - The Legend of Zelda_ The Minish Cap - Maps - Minish Village.gif"

MAP = 0x10
FLOOR_T16, GRASS_T16 = 0x0004, 0x0034
FC_TXT = ROOT / "Data/graphics/grotto_mushroom/gED.txt"   # $10 slot-3 sheet (was $FC)
DATA_DIR = ROOT / "Data/graphics/grotto_mushroom"
SLOT_SHEETS = {3: 0xED, 4: 0xEA, 5: 0xEB}        # sheet each $10 slot loads after this stager
SLOT_BASE = {3: 0xED, 4: 0x57, 5: 0x4C}          # what the base ROM loads there
GFX_ROW_BEFORE = bytes([0x3A, 0x3B, 0x3C, 0xED, 0x57, 0x4C, 0xFF, 0x5B])
LYRA_GFX_FAMILY = 6
SHEET_NOTES = {
    0xED: "OW $10 slot-3 copy of sheet $3D: mushroom-house chars (stage_grotto_mushroom.py) + dress chars",
    0xEA: "OW $10 slot-4 copy of sheet $57 + dress chars that $10 and its $9E canopy overlay never draw",
    0xEB: "OW $10 slot-5 copy of sheet $4C + dress chars that $10 and its $9E canopy overlay never draw",
}
# Free chars: not drawn by the $10 map, its $9E canopy overlay or overlay stream ov10
# (asserted by overlay_safety()); Tile16 pins that read them belong to other maps.
FC_FREE = [0x0CF, 0x0D6, 0x0DD, 0x0DF, 0x0E3, 0x0E4, 0x0E8, 0x0EC, 0x0ED, 0x0EE, 0x0EF,
           0x0F7, 0x0FB, 0x0FC, 0x0FD, 0x0FF]
# Slot 4/5 chars in the $10-only clones $EA/$EB. The 2026-11-27 preview list also had
# $10C-$10F/$11C/$11F/$13E/$13F; the $9E canopy overlay draws those, so they are out.
DEKU_FREE = [0x104, 0x105, 0x114, 0x115, 0x11D, 0x11E, 0x128, 0x12F,
             0x153, 0x158, 0x15B, 0x15E, 0x16F, 0x174, 0x17A, 0x17D]
AREA_OVERLAY = 0x9E          # $10's area (canopy) overlay map, drawn with $10's slot sheets
RESERVED_TILE16 = {0x07F7, 0x07F9, 0x0FFC, 0x0FFD}


# ---------------------------------------------------------------------- donors
def _img(path):
    from PIL import Image
    return Image.open(path).convert("RGB")


def key_white(c):
    return c in ((255, 255, 255), (0, 0, 255), (255, 0, 0))


def key_green(c):
    r, g, b = c
    return (g > r + 8 and g >= b - 8) or b >= r + 0x28


def key_wood(c):
    r, g, b = c
    return r > g > b and b >= 0x30 and r - b >= 0x30


def keep_glow(c):
    r, g, b = c
    return b >= r + 0x28 and b + 24 >= g


def extract(path, box, *, key=None, keep=None, flood=False, min_part=1, largest=False):
    """Crop -> {(x,y): rgb} of kept pixels. key = background predicate (flood-filled
    from the crop border when flood=True); keep = foreground predicate. Connected
    parts smaller than min_part are dropped (largest=True keeps only the largest)."""
    pix, size = _extract(path, box, key=key, keep=keep, flood=flood)
    parts, seen = [], set()
    for p0 in pix:
        if p0 in seen:
            continue
        part, q = [p0], deque([p0])
        seen.add(p0)
        while q:
            x, y = q.popleft()
            for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if n in pix and n not in seen:
                    seen.add(n)
                    part.append(n)
                    q.append(n)
        parts.append(part)
    parts.sort(key=len, reverse=True)
    keep_parts = parts[:1] if largest else [pt for pt in parts if len(pt) >= min_part]
    return {p1: pix[p1] for pt in keep_parts for p1 in pt}, size


def _extract(path, box, *, key=None, keep=None, flood=False):
    im = _img(path).crop(box)
    w, h = im.size
    px = {(x, y): im.getpixel((x, y)) for y in range(h) for x in range(w)}
    if keep:
        return {p: c for p, c in px.items() if keep(c)}, (w, h)
    if not flood:
        return {p: c for p, c in px.items() if not key(c)}, (w, h)
    bg, q = set(), deque(p for p in px if (p[0] in (0, w - 1) or p[1] in (0, h - 1)) and key(px[p]))
    bg.update(q)
    while q:
        x, y = q.popleft()
        for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if n in px and n not in bg and key(px[n]):
                bg.add(n)
                q.append(n)
    return {p: c for p, c in px.items() if p not in bg}, (w, h)


# Donor colour -> palette index (1..7) of the stamp's CGRAM row (high half).
CM_SPOT = {  # row 2 HI: 1 293129, 2 735a42, 3 9c7b52, 4 bd9c6b, 5 6b3939, 6 945252, 7 bdb58c
    (0x00, 0x00, 0x00): 1, (0x70, 0x18, 0x10): 1, (0xa0, 0x28, 0x18): 5, (0xd0, 0x40, 0x20): 5,
    (0xf8, 0x50, 0x10): 6, (0xf8, 0xb8, 0x48): 4, (0xf8, 0xf8, 0xf8): 7, (0xe8, 0xd8, 0xd8): 7,
    (0xc0, 0xb0, 0xb0): 4, (0x98, 0x88, 0x88): 3, (0x70, 0x60, 0x60): 2, (0xf8, 0xe0, 0xb8): 7,
    (0xd0, 0xb0, 0x88): 4,
}
CM_SPOT6 = {  # row 6 HI (orange cap, pale-yellow spots)
    (0x00, 0x00, 0x00): 1, (0x70, 0x18, 0x10): 1, (0xa0, 0x28, 0x18): 2, (0xd0, 0x40, 0x20): 7,
    (0xf8, 0x50, 0x10): 5, (0xf8, 0xb8, 0x48): 5, (0xf8, 0xf8, 0xf8): 6, (0xe8, 0xd8, 0xd8): 6,
    (0xc0, 0xb0, 0xb0): 4, (0x98, 0x88, 0x88): 4, (0x70, 0x60, 0x60): 3, (0xf8, 0xe0, 0xb8): 6,
    (0xd0, 0xb0, 0x88): 4,
}
CM_SPOT_HOUSE = {  # row 2 HI, the approved house look (cream cap, red spots)
    (0x00, 0x00, 0x00): 1, (0x70, 0x18, 0x10): 1, (0xa0, 0x28, 0x18): 2, (0xd0, 0x40, 0x20): 3,
    (0xf8, 0x50, 0x10): 4, (0xf8, 0xb8, 0x48): 7, (0xf8, 0xf8, 0xf8): 6, (0xe8, 0xd8, 0xd8): 6,
    (0xc0, 0xb0, 0xb0): 7, (0x98, 0x88, 0x88): 3, (0x70, 0x60, 0x60): 2, (0xf8, 0xe0, 0xb8): 7,
    (0xd0, 0xb0, 0x88): 4,
}
_POT = {"hi": [(0xc0, 0xf8, 0xe8)], "pale": [(0xb8, 0xe8, 0xf8)],
        "mid": [(0x80, 0xd0, 0xf8), (0x70, 0xe0, 0xd0), (0x60, 0xb0, 0xe8)],
        "edge": [(0x48, 0xc0, 0xc0), (0x58, 0x90, 0xd0), (0x30, 0xa0, 0xa8), (0x30, 0x78, 0x90),
                 (0x30, 0x60, 0x78), (0x58, 0x58, 0xb0), (0x58, 0x38, 0x90)]}


def _pot_map(hi, pale, mid, edge):
    out = {}
    for k, v in (("hi", hi), ("pale", pale), ("mid", mid), ("edge", edge)):
        out.update({c: v for c in _POT[k]})
    return out


# row 3 HI: 1 293129, 2 528473, 3 7bbd94, 4 b5efbd, 5 d6f7d6 (mint glow)
CM_GLOW_MINT = _pot_map(5, 4, 3, 2)
# row 7 HI: 1 212110, 2 522973, 3 7b42a5, 5 e77bef, 6 39184a (violet glow, pink highlight)
CM_GLOW_VIOLET = _pot_map(5, 5, 3, 2)
CM_TAN = {
    (0xf0, 0xd8, 0xa0): 7, (0xe8, 0xb0, 0x88): 4, (0xc0, 0x78, 0x68): 6, (0x98, 0x50, 0x50): 5,
    (0x70, 0x60, 0x50): 2, (0x90, 0x80, 0x70): 3, (0xa8, 0x98, 0x88): 4, (0x58, 0x40, 0x48): 1,
    (0x30, 0x20, 0x40): 1, (0x40, 0x28, 0x28): 1,
}
CM_ORANGE = {  # row 6 HI: 1 212110, 2 523908, 3 6b5221, 4 8c7342, 5 d68410, 6 f7d67b, 7 a56308
    (0xf8, 0xc0, 0x68): 6, (0xf8, 0x98, 0x60): 5, (0xe0, 0x78, 0x48): 5, (0xb8, 0x58, 0x48): 7,
    (0x80, 0x40, 0x38): 2, (0x40, 0x28, 0x28): 1, (0x30, 0x20, 0x40): 1, (0x58, 0x40, 0x48): 1,
    (0x70, 0x60, 0x50): 3, (0x90, 0x80, 0x70): 4, (0xa8, 0x98, 0x88): 4, (0xb8, 0xd0, 0xc0): 6,
    (0xd8, 0xc0, 0xa8): 6,
}
CM_STOOL = {  # row 6 HI
    (0xe8, 0xb8, 0x20): 6, (0xd8, 0xa8, 0x20): 5, (0xb8, 0x90, 0x20): 7, (0xa0, 0x70, 0x28): 2,
    (0x30, 0x28, 0x28): 1, (0x40, 0x38, 0x38): 1, (0x50, 0x40, 0x40): 1, (0x58, 0x48, 0x48): 3,
    (0x70, 0x60, 0x58): 3, (0xa0, 0x88, 0x88): 4, (0xc8, 0xb0, 0xb8): 6, (0xb8, 0xa8, 0xa0): 4,
    (0xd8, 0xd0, 0xc8): 6, (0x90, 0x80, 0x78): 4,
}


def lum(c):
    return 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]


def ramp_map(colors, ramp):
    """Map donor colours onto an index ramp by luminance rank (dark -> light)."""
    cs = sorted(set(colors), key=lum)
    return {c: ramp[min(len(ramp) - 1, int(i * len(ramp) / len(cs)))] for i, c in enumerate(cs)}


def nearest(c, pal8):
    return min(range(1, 8), key=lambda i: (pal8[i][0] - c[0]) ** 2 * 3 + (pal8[i][1] - c[1]) ** 2 * 4
               + (pal8[i][2] - c[2]) ** 2 * 2)


class Stamp:
    """One mushroom formation: a canvas of palette indices (-1 = ground)."""

    def __init__(self, name, surface, row, w, h, layers, *, sym=False, solid_bands=(), outline=False,
                 pool="fc", note=""):
        self.name, self.surface, self.row, self.w, self.h = name, surface, row, w, h
        self.layers, self.sym, self.solid_bands, self.outline = layers, sym, set(solid_bands), outline
        self.pool, self.note = pool, note

    def build(self, pal128):
        pal8 = sic.palette8_for_subpal(pal128, self.row, True)
        W, H = self.w * 16, self.h * 16
        cv = [[-1] * W for _ in range(H)]
        self.donor_pixels = []
        for lay in self.layers:
            pix, size = extract(lay["donor"], lay["box"], **lay.get("extract", {}))
            cmap = dict(lay.get("cmap", {}))
            if "ramp" in lay:
                cmap.update(ramp_map([c for c in pix.values() if c not in cmap], lay["ramp"]))
            dx, dy = lay["at"]
            for (x, y), c in pix.items():
                if 0 <= x + dx < W and 0 <= y + dy < H:
                    cv[y + dy][x + dx] = cmap.get(c) or nearest(c, pal8)
            self.donor_pixels.append((lay, pix, size))
        if self.sym:
            lw = W // 2
            for y in range(H):
                for x in range(lw):
                    cv[y][W - 1 - x] = cv[y][x]
        if self.outline:
            edge = [(x, y) for y in range(H) for x in range(W) if cv[y][x] < 0 and any(
                0 <= x + a < W and 0 <= y + b < H and cv[y + b][x + a] > 1
                for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1)))]
            for x, y in edge:
                cv[y][x] = 1
        self.canvas = cv
        return cv


def stamps():
    def spot(cmap):
        return (dict(donor=D_MUSH, box=(88, 2, 104, 18), extract=dict(key=key_white), cmap=cmap),
                dict(donor=D_MUSH, box=(84, 52, 92, 60), extract=dict(key=key_white), cmap=cmap),
                dict(donor=D_MUSH, box=(84, 61, 92, 69), extract=dict(key=key_white), cmap=cmap))
    cap, stem, foot = spot(CM_SPOT6)
    hcap = spot(CM_SPOT_HOUSE)[0]
    glow_box = dict(donor=D_VILLAGE, box=(498, 626, 514, 642), extract=dict(keep=keep_glow, largest=True), at=(0, 0))
    glow = [dict(glow_box, cmap=CM_GLOW_MINT)]
    violet = [dict(glow_box, cmap=CM_GLOW_VIOLET)]
    return {
        "spot_tall": Stamp("spot_tall", "grass", 6, 1, 2,
                           [dict(cap, at=(0, 0)), dict(stem, at=(4, 16)), dict(foot, at=(4, 24))],
                           sym=True, solid_bands={1, 2, 3}, note="tall spotted (Mushroom.png cap + stem + foot)"),
        "spot_med": Stamp("spot_med", "grass", 6, 1, 2, [dict(cap, at=(0, 8)), dict(foot, at=(4, 24))],
                          sym=True, solid_bands={2, 3}, note="medium spotted (cap + foot), same chars as tall"),
        "spot_btn": Stamp("spot_btn", "grass", 6, 1, 1, [dict(cap, at=(0, 0))], sym=True,
                          solid_bands={1}, note="button spotted (cap), same chars as tall"),
        "spot_floor": Stamp("spot_floor", "floor", 2, 1, 1, [dict(hcap, at=(0, 0))], sym=True,
                            pool="deku", note="house-colour button baked on forest floor $0004"),
        "tan": Stamp("tan", "floor", 2, 1, 2,
                     [dict(donor=D_WOODS, box=(176, 80, 194, 116), extract=dict(key=key_green, min_part=8),
                           cmap=CM_TAN, at=(-1, -2))], solid_bands={2, 3}, pool="deku",
                     note="tan stack (Minish Woods) on floor $0004, solid lower cell"),
        "orange": Stamp("orange", "grass", 6, 1, 1,
                        [dict(donor=D_WOODS, box=(337, 783, 354, 800), extract=dict(key=key_green, flood=True, min_part=6),
                              cmap=CM_ORANGE, at=(0, 0))], note="orange toadstool trio (Minish Woods), walk-over"),
        "glow": Stamp("glow", "grass", 3, 1, 1, glow, outline=True,
                      note="mint glowing cap (Minish Village pot), walk-over"),
        "violet": Stamp("violet", "grass", 7, 1, 1, violet, outline=True, pool="deku",
                        note="violet glowing cap (same pot cap, CGRAM row 7 ramp)"),
        "stool": Stamp("stool", "grass", 6, 1, 1,
                       [dict(donor=D_VILLAGE, box=(174, 176, 190, 192), extract=dict(key=key_wood, flood=True),
                             cmap=CM_STOOL, at=(0, 0))], sym=True, solid_bands={1}, pool="deku",
                       note="yellow Elder stool (Minish Village), solid base"),
    }


# Grass stamps replace a whole all-walkable grass Tile16 (plain $0034 or its flower /
# tiny-mushroom variants); floor stamps replace plain forest floor $0004 only.
GRASS_OK = {0x0034, 0x006C, 0x003A, 0x0240, 0x0241, 0x00E1, 0x00E2}
FLOOR_OK = {0x0004}

# (stamp, x, y, hflip) top-left Tile16 cell on $10.
PLACEMENTS: list[tuple[str, int, int, bool]] = [
    # --- guiding trail: south log mouth -> log tunnel -> diagonal lane -> house door
    ("orange", 20, 27, False), ("glow", 22, 26, False), ("violet", 19, 26, False),
    ("glow", 20, 22, False), ("orange", 15, 22, True), ("violet", 16, 21, False),
    ("glow", 17, 13, False), ("orange", 14, 12, False), ("violet", 12, 10, False),
    ("glow", 11, 11, False), ("orange", 10, 9, True), ("glow", 9, 8, False),
    ("violet", 4, 6, False),
    ("spot_tall", 5, 5, False), ("glow", 10, 4, False),                # door flanks
    ("tan", 4, 8, False), ("spot_floor", 3, 10, False), ("spot_floor", 5, 10, False),
    ("spot_floor", 10, 2, False), ("spot_floor", 12, 3, False),
    # --- clusters around the map
    ("spot_tall", 9, 16, False), ("spot_btn", 10, 17, False), ("orange", 8, 17, False),     # west meadow
    ("stool", 10, 21, False), ("glow", 12, 20, False), ("violet", 9, 20, False),
    ("spot_tall", 25, 25, False), ("spot_med", 24, 24, False), ("glow", 26, 26, False),     # east field
    ("violet", 27, 25, True), ("stool", 21, 26, False), ("orange", 23, 27, True),
    ("stool", 24, 13, False), ("stool", 26, 14, False), ("orange", 25, 13, False),         # east meadow
    ("spot_med", 26, 2, False), ("stool", 25, 3, False), ("glow", 27, 3, False),           # NE nook
    ("violet", 18, 5, False), ("orange", 15, 7, False), ("glow", 19, 6, False),            # N clearing
    ("tan", 15, 16, False), ("tan", 6, 21, False), ("tan", 17, 25, False),
    ("spot_floor", 2, 12, False), ("spot_floor", 14, 15, False),
    ("spot_floor", 22, 9, False), ("spot_floor", 21, 10, False), ("spot_floor", 22, 16, False),
    ("spot_floor", 16, 26, False), ("spot_floor", 12, 30, False), ("spot_floor", 29, 2, False),
]


# ------------------------------------------------------------------ the plan
class Plan:
    def __init__(self, rom: bytes, placements=None):
        self.rom = rom
        self.ctx = cos.OverworldContext(rom, ROOT)
        self.pal128 = sic.decode_overworld_palette_128(rom, MAP)
        self.tt = rom[sic.PC_TILETYPE:sic.PC_TILETYPE + 0x200]
        self.slots = sic.load_overworld_slot_chars(rom, MAP)
        self.slots[3] = self._fc_chars()
        self.stamps = stamps()
        for s in self.stamps.values():
            s.build(self.pal128)
        self.placements = list(placements if placements is not None else PLACEMENTS)
        used = {p[0] for p in self.placements} or set(self.stamps)
        self.used_stamps = [s for n, s in self.stamps.items() if n in used]
        self._assign()

    def _fc_chars(self):
        """gED.txt house chars, with the dress-owned chars reset to their $3D originals."""
        g = sheet_codec.text_to_grid(FC_TXT.read_text())
        chars = [tuple(g[(i // 16) * 8 + y][(i % 16) * 8 + x] for y in range(8) for x in range(8)) for i in range(64)]
        base3d = sic.decode_sheet_chars(self.rom, [0x3D])[0x3D]
        for c in FC_FREE:
            chars[c - 0xC0] = tuple(base3d[c - 0xC0])
        return chars

    def word_px(self, w):
        c = w & 0x3FF
        return sic.flip_tile8(self.slots[c // 64][c % 64], bool(w >> 14 & 1), bool(w >> 15 & 1))

    def _ground_word(self, s, cx, cy):
        t16 = FLOOR_T16 if s.surface == "floor" else GRASS_T16
        ws = self.ctx.tile16_words(MAP, t16)
        q = (cy % 2) * 2 + (cx % 2)
        if s.surface == "floor" and s.sym and cx >= s.w:  # mirror-symmetric floor bake
            lw = ws[(cy % 2) * 2 + (1 - cx % 2)]
            return lw ^ 0x4000
        return ws[q]

    def _assign(self):
        free_fc = list(FC_FREE)
        free_deku = list(DEKU_FREE)
        kind = lambda c: cos.classify_tiletype(self.tt[c & 0x1FF])  # noqa: E731
        index: dict[tuple, tuple[int, bool, bool]] = {}
        self.new_chars: dict[int, tuple] = {}
        self.char_owner: dict[int, list[str]] = {}
        self.stamp_words: dict[str, dict[tuple[int, int], int]] = {}
        for s in self.used_stamps:
            words = {}
            for cy in range(s.h * 2):
                for cx in range(s.w * 2):
                    gw = self._ground_word(s, cx, cy)
                    gpx = self.word_px(gw) if s.surface == "floor" else (0,) * 64
                    px, n = [], 0
                    for yy in range(8):
                        for xx in range(8):
                            v = s.canvas[cy * 8 + yy][cx * 8 + xx]
                            if v >= 0:
                                n += 1
                                px.append(v)
                            else:
                                px.append(gpx[yy * 8 + xx])
                    if not n:
                        words[(cx, cy)] = gw if s.surface == "floor" else self.ctx.tile16_words(MAP, GRASS_T16)[0]
                        continue
                    px = tuple(px)
                    need_solid = (cy in s.solid_bands)
                    hit = None
                    for hf in (False, True):
                        for vf in (False, True):
                            t = sic.flip_tile8(px, hf, vf)
                            if t in index:
                                c, h0, v0 = index[t]
                                if (kind(c) == "solid") == need_solid or (s.surface == "floor"):
                                    hit = (c, h0 ^ hf, v0 ^ vf)
                                    break
                        if hit:
                            break
                    if not hit:
                        pools = [free_fc, free_deku] if s.pool == "fc" else [free_deku, free_fc]
                        c = None
                        for pool in pools:
                            cand = [x for x in pool if (kind(x) == "solid") == need_solid]
                            if not cand and s.surface == "floor":
                                cand = list(pool)
                            if cand:
                                c = cand[0]
                                pool.remove(c)
                                break
                        if c is None:
                            raise SystemExit(f"char budget exhausted at stamp {s.name} ({cx},{cy}) solid={need_solid}")
                        self.new_chars[c] = px
                        index[px] = (c, False, False)
                        hit = (c, False, False)
                    self.char_owner.setdefault(hit[0], [])
                    if s.name not in self.char_owner[hit[0]]:
                        self.char_owner[hit[0]].append(s.name)
                    c, hf, vf = hit
                    words[(cx, cy)] = (c & 0x3FF) | (s.row << 10) | (int(hf) << 14) | (int(vf) << 15)
            self.stamp_words[s.name] = words
        self.free_left = free_fc + free_deku
        # sheets with new chars
        self.sheets = {}
        for slot, sid in SLOT_SHEETS.items():
            chars = list(self.slots[slot])
            for c, px in self.new_chars.items():
                if c // 64 == slot:
                    chars[c % 64] = px
            self.sheets[sid] = chars
        # cells
        self.cells: dict[tuple[int, int], tuple[int, int, int, int]] = {}
        self.cell_stamp: dict[tuple[int, int], str] = {}
        for name, x, y, hfl in self.placements:
            s, ws = self.stamps[name], self.stamp_words[name]
            for ty in range(s.h):
                for tx in range(s.w):
                    q = [ws[(tx * 2 + dx, ty * 2 + dy)] for dy in (0, 1) for dx in (0, 1)]
                    if hfl:
                        q = [q[1] ^ 0x4000, q[0] ^ 0x4000, q[3] ^ 0x4000, q[2] ^ 0x4000]
                    cell = (x + (s.w - 1 - tx if hfl else tx), y + ty)
                    if cell in self.cells:
                        raise SystemExit(f"overlapping placement at {cell}")
                    self.cells[cell] = tuple(q)
                    self.cell_stamp[cell] = name

    # --- checks ------------------------------------------------------------
    def overlay_safety(self):
        """Dress chars must not be drawn by $10, its canopy overlay or its overlay stream."""
        import check_tile16_pins as ctp
        tids = {t for row in self.ctx.screen_grid(MAP) for t in row}
        tids |= {t for row in self.ctx.screen_grid(AREA_OVERLAY) for t in row}
        tids |= {t for t, users in ctp.extract_overlay_stream_refs(self.rom).items() if f"ov{MAP:02X}" in users}
        drawn = {w & 0x3FF for t in tids for w in self.ctx.tile16_words(MAP, t)}
        return sorted(c for c in set(FC_FREE) | set(DEKU_FREE) if c in drawn)

    def before_problems(self):
        g = self.ctx.screen_grid(MAP)
        bad = []
        for (x, y), name in self.cell_stamp.items():
            ok = FLOOR_OK if self.stamps[name].surface == "floor" else GRASS_OK
            if g[y][x] not in ok:
                bad.append(f"{name} cell ({x},{y}) is {g[y][x]:04X}, expected one of "
                           + " ".join(f"{t:04X}" for t in sorted(ok)))
        return bad

    def walk_grid(self, cells=None):
        g = self.ctx.screen_grid(MAP)
        W = [[False] * 64 for _ in range(64)]
        for y in range(32):
            for x in range(32):
                if cells and (x, y) in cells:
                    cl = [cos.classify_tiletype(self.tt[w & 0x1FF]) for w in cells[(x, y)]]
                else:
                    cl = self.ctx.tile16_quadrant_classes(MAP, g[y][x])
                for q in range(4):
                    W[y * 2 + q // 2][x * 2 + q % 2] = cl[q] in ("walkable", "interactive", "shallow_water")
        return W

    @staticmethod
    def reach(W, seed):
        seeds = [seed] if isinstance(seed, tuple) else list(seed)
        seen, q = set(seeds), deque(seeds)
        while q:
            x, y = q.popleft()
            for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if 0 <= n[0] < 64 and 0 <= n[1] < 64 and n not in seen and W[n[1]][n[0]]:
                    seen.add(n)
                    q.append(n)
        return seen

    def reach_report(self):
        # Seeds: every walkable quarter on the map border (any neighbour-map arrival),
        # so a floor stamp that opens a pocket at a seam is caught too.
        Wb0, Wa0 = self.walk_grid(), self.walk_grid(self.cells)
        border = [(x, y) for x in range(64) for y in (0, 63)] + [(x, y) for y in range(64) for x in (0, 63)]
        b = self.reach(Wb0, [p for p in border if Wb0[p[1]][p[0]]])
        a = self.reach(Wa0, [p for p in border if Wa0[p[1]][p[0]]])
        edge_cells = sorted(c for c in self.cells if c[0] in (0, 31) or c[1] in (0, 31))
        door = (7 * 2, 4 * 2 + 1)
        Wa = self.walk_grid(self.cells)
        squeezed = []
        for (x, y) in self.cells:
            for qy in (y * 2, y * 2 + 1):
                for qx in (x * 2, x * 2 + 1):
                    if Wa[qy][qx] or (qx, qy) not in b:
                        continue
                    for nx, ny in ((qx + 1, qy), (qx - 1, qy), (qx, qy + 1), (qx, qy - 1)):
                        if not (0 <= nx < 64 and 0 <= ny < 64) or not Wa[ny][nx] or (nx, ny) not in a:
                            continue
                        h = 1 + sum(1 for _ in iter(lambda i=[nx]: (i.__setitem__(0, i[0] + 1) or (i[0] < 64 and Wa[ny][i[0]])), False))
                        h += sum(1 for _ in iter(lambda i=[nx]: (i.__setitem__(0, i[0] - 1) or (i[0] >= 0 and Wa[ny][i[0]])), False))
                        v = 1 + sum(1 for _ in iter(lambda i=[ny]: (i.__setitem__(0, i[0] + 1) or (i[0] < 64 and Wa[i[0]][nx])), False))
                        v += sum(1 for _ in iter(lambda i=[ny]: (i.__setitem__(0, i[0] - 1) or (i[0] >= 0 and Wa[i[0]][nx])), False))
                        if max(h, v) < 6:
                            squeezed.append(((x, y), (nx, ny), h, v))
        return {"squeezed": squeezed, "edge_cells": edge_cells, "reach_before": len(b), "reach_after": len(a), "opened": sorted(a - b), "blocked": len(b - a),
                "door_reachable_before": door in b, "door_reachable_after": door in a}


# ------------------------------------------------------------------ rendering
def render_cells(plan: Plan, base_png: Path, out_png: Path, blend=True):
    from PIL import Image
    img = Image.open(base_png).convert("RGB")
    slots = dict(plan.slots)
    for slot, sid in SLOT_SHEETS.items():
        slots[slot] = plan.sheets[sid]
    for (x, y), q in plan.cells.items():
        tile = sic.render_tile16_rgba(q, slots, plan.pal128).convert("RGB")
        if blend:  # z3ed's $9E canopy overlay on $10 measures as c/2 + (16,16,7)
            tile = tile.point(lambda v: v // 2 + 16)
            r, g, b = tile.split()
            tile = Image.merge("RGB", (r, g, b.point(lambda v: v - 9)))
        img.paste(tile, (x * 16, y * 16))
    img.save(out_png)


def contact(plan: Plan, out_png: Path):
    from PIL import Image, ImageDraw
    S = 6
    slots = dict(plan.slots)
    for slot, sid in SLOT_SHEETS.items():
        slots[slot] = plan.sheets[sid]
    tiles = []
    for s in plan.stamps.values():
        donor_im = Image.new("RGB", (s.w * 16, s.h * 16), (255, 0, 255))
        for lay, pix, _ in s.donor_pixels:
            for (x, y), c in pix.items():
                X, Y = x + lay["at"][0], y + lay["at"][1]
                if 0 <= X < s.w * 16 and 0 <= Y < s.h * 16:
                    donor_im.putpixel((X, Y), c)
        q_im = Image.new("RGB", (s.w * 16, s.h * 16))
        ws = plan.stamp_words.get(s.name)
        if ws:
            for ty in range(s.h):
                for tx in range(s.w):
                    q = tuple(ws[(tx * 2 + dx, ty * 2 + dy)] for dy in (0, 1) for dx in (0, 1))
                    q_im.paste(sic.render_tile16_rgba(q, slots, plan.pal128).convert("RGB"), (tx * 16, ty * 16))
        tiles.append((s, donor_im, q_im))
    cols = 5
    cw, ch = (32 * 2 + 12) * S, (32 + 6) * S
    img = Image.new("RGB", (cols * cw, ((len(tiles) + cols - 1) // cols) * ch), (24, 24, 32))
    d = ImageDraw.Draw(img)
    for i, (s, a, b) in enumerate(tiles):
        x, y = (i % cols) * cw + 4, (i // cols) * ch
        img.paste(a.resize((a.width * S, a.height * S), Image.NEAREST), (x, y + 14))
        img.paste(b.resize((b.width * S, b.height * S), Image.NEAREST), (x + 16 * S + 6, y + 14))
        d.text((x, y + 1), f"{s.name} (donor | row {s.row} HI)", fill=(255, 255, 255))
    img.save(out_png)


# ------------------------------------------------------------------ utilities
def find_z3ed() -> str:
    env = os.environ.get("OOS_Z3ED_BIN")
    if env:
        return env
    out = subprocess.run(["bash", "-c", f'source "{ROOT}/Scripts/Build/z3ed_locator.sh" && oos_find_z3ed "{ROOT}"'],
                         capture_output=True, text=True, check=True)
    return out.stdout.strip().splitlines()[-1]


def guard(path: Path) -> None:
    p = path.resolve()
    if LIVE_PROJECT_ROM.exists() and p == LIVE_PROJECT_ROM.resolve():
        sys.exit("refusing to write the live project ROM")
    if "Roms" in p.parts or p.name == "rom":
        sys.exit(f"refusing to write {p}")


def run_json(cmd):
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"{cmd[1]} failed rc={proc.returncode}: {proc.stderr[-800:]}\n{proc.stdout[-800:]}")
    i = proc.stdout.find("{")
    return json.loads(proc.stdout[i:]) if i >= 0 else {}


def free_tile16(z3ed, roms):
    sets = []
    for r in roms:
        t = subprocess.run([z3ed, "overworld-tile16-refs", f"--rom={r}", "--free", f"--asm-root={ROOT}",
                            f"--pins={ROOT}/Data/tile16_pins.json", "--format=json"],
                           capture_output=True, text=True).stdout
        d = json.loads(t[t.find("{"):])

        def find(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    if k.lower() == "free" and isinstance(v, list):
                        return v
                    x = find(v)
                    if x is not None:
                        return x
            return None
        sets.append({int(x, 16) if isinstance(x, str) else int(x) for x in (find(d) or [])})
    return sorted(set.intersection(*sets) - RESERVED_TILE16 - catalog_claimed_tile16(), reverse=True)


def catalog_claimed_tile16() -> set[int]:
    """Tile16 IDs named by kit catalogs (Data/graphics/**/*catalog*.json), e.g. korok_cove's
    $0DB4 step stone; a kit may claim IDs its installer has not written into this ROM yet."""
    import re
    out = set()
    for f in (ROOT / "Data/graphics").rglob("*catalog*.json"):
        out |= {int(m.group(1), 16) for m in re.finditer(r'"0x0?([0-9A-Fa-f]{3})"', f.read_text())}
    return out


def sheet_raw(chars):
    grid = [[0] * 128 for _ in range(32)]
    for i, t in enumerate(chars):
        for y in range(8):
            for x in range(8):
                grid[(i // 16) * 8 + y][(i % 16) * 8 + x] = t[y * 8 + x]
    return grid, sheet_codec.grid_to_sheet(grid)


def data_texts(plan: Plan) -> dict[int, tuple[Path, str, bytes]]:
    """sid -> (Data path, file text, raw 3bpp) for $ED/$EA/$EB."""
    out = {}
    for sid, chars in plan.sheets.items():
        grid, raw = sheet_raw(chars)
        slot = [k for k, v in SLOT_SHEETS.items() if v == sid][0]
        mine = sorted(c for c in plan.new_chars if c // 64 == slot)
        head = (f"# OOSG world-0 sheet ${sid:02X}: {SHEET_NOTES[sid]}.\n"
                + (f"# Dress chars: {' '.join(f'${c:03X}' for c in mine)}.\n" if mine else "")
                + "# Generated by Scripts/Generate/stage_grotto_mushroom_dress.py --emit-data; do not hand-edit.\n")
        if sid == SLOT_SHEETS[3]:
            keep = [ln for ln in FC_TXT.read_text().splitlines() if ln.startswith("#") and "Generated by" not in ln
                    and "Dress chars" not in ln and "OOSG world-0 sheet $" not in ln]
            head = head.replace("# Generated", "\n".join(keep) + "\n# Generated") if keep else head
        out[sid] = (DATA_DIR / f"g{sid:02X}.txt", head + sheet_codec.grid_to_text(grid), raw)
    return out


def check_data(plan: Plan) -> dict[int, str]:
    import hashlib
    spec = json.loads((ROOT / "Data/graphics/source_sprite_sheets.json").read_text())
    digests = {}
    for sid, (path, _text, raw) in data_texts(plan).items():
        if not path.exists() or sheet_codec.grid_to_sheet(sheet_codec.text_to_grid(path.read_text())) != raw:
            sys.exit(f"{path.relative_to(ROOT)} is missing or stale; run with --emit-data")
        d = hashlib.sha256(raw).hexdigest()
        entry = [e for e in spec["sheets"] if e.get("global_sheet", "").upper() == f"0X{sid:02X}"
                 and 0 in e.get("worlds", []) and not e.get("flag")]
        if not entry or entry[0]["decoded_sha256"] != d:
            sys.exit(f"source_sprite_sheets.json world-0 ${sid:02X} entry missing or decoded_sha256 != {d}")
        digests[sid] = d
    return digests


def write_slot_bytes(rom: bytearray) -> list[str]:
    import struct
    import lyra_native_loaders as lnl
    row_pc = 0x140480 + MAP * 8
    if bytes(rom[row_pc:row_pc + 8]) != GFX_ROW_BEFORE:
        sys.exit(f"$10 ZS gfx row @PC {row_pc:06X} is {rom[row_pc:row_pc + 8].hex()}, expected {GFX_ROW_BEFORE.hex()}")
    capacity, bank, entries = lnl.read_native_directory(bytes(rom), experimental_page_tile16=True)
    lyra_row = lnl.pc(entries[LYRA_GFX_FAMILY][0]) + MAP * 8
    if bytes(rom[lyra_row:lyra_row + 8]) != GFX_ROW_BEFORE:
        sys.exit(f"$10 Lyra gfx row @PC {lyra_row:06X} is {rom[lyra_row:lyra_row + 8].hex()}, expected {GFX_ROW_BEFORE.hex()}")
    out = []
    for slot in (4, 5):
        rom[row_pc + slot] = SLOT_SHEETS[slot]
        rom[lyra_row + slot] = SLOT_SHEETS[slot]
        out.append(f"$10 slot-{slot} sheet ${SLOT_BASE[slot]:02X}->${SLOT_SHEETS[slot]:02X} @PC {row_pc + slot:06X} (ZS) "
                   f"and {lyra_row + slot:06X} (Lyra)")
    revision = struct.unpack_from("<H", rom, lnl.DIRECTORY_PC + 8)[0]
    sealed = lnl._encode_native_directory(bytes(rom), [(eid, a, r) for eid, (a, r) in entries.items()],
                                          tail_actor_bank=bank, capacity=capacity, revision=revision)
    rom[lnl.DIRECTORY_PC:lnl.DIRECTORY_PC + len(sealed)] = sealed
    lnl.read_native_directory(bytes(rom), experimental_page_tile16=True)  # CRC re-check
    out.append(f"Lyra directory resealed at PC {lnl.DIRECTORY_PC:06X}")
    return out


def changed_ranges(a: bytes, b: bytes, gap: int = 0x400) -> list[tuple[int, int, int]]:
    """Differing bytes merged across gaps <= gap: (start, end, count)."""
    spans: list[list[int]] = []
    for k in range(len(b)):
        if a[k] != b[k]:
            if spans and k - spans[-1][1] <= gap:
                spans[-1][1] = k
                spans[-1][2] += 1
            else:
                spans.append([k, k, 1])
    return [tuple(x) for x in spans]


def write_preview_rom(plan: Plan, staged: bytes, path: Path):
    """PREVIEW ONLY: pack $ED/$EA/$EB into empty bank $47 and point the bank-$23 table at them."""
    guard(path)
    rom = bytearray(staged)
    pc, snes = 0x238000, 0x478000
    for sid in (0xED, 0xEA, 0xEB):
        stream = lz2.compress(sheet_raw(plan.sheets[sid])[1])
        if any(rom[pc:pc + len(stream)]):
            sys.exit("preview: bank $47 is not empty; refusing")
        rom[pc:pc + len(stream)] = stream
        rom[0x11FD00 + sid], rom[0x11FE00 + sid], rom[0x11FF00 + sid] = snes >> 16, (snes >> 8) & 0xFF, snes & 0xFF
        if sid < 0xDF:  # keep the vanilla table in step so readers still accept the bank-$23 table
            for tbl, val in ((0x00CF80, snes >> 16), (0x00D05F, (snes >> 8) & 0xFF), (0x00D13E, snes & 0xFF)):
                rom[sic.snes_to_pc(tbl) + sid] = val
        pc += len(stream)
        snes += len(stream)
    path.write_bytes(bytes(rom))
    print(f"preview ROM (render only, never ship) -> {path}")


def report(plan: Plan):
    print("stamps:")
    for s in plan.stamps.values():
        mine = sorted(c for c, o in plan.char_owner.items() if s.name in o)
        if s.name in plan.stamp_words:
            print(f"  {s.name:10s} row {s.row} HI {s.surface:5s} {s.w}x{s.h} cells; chars "
                  + " ".join(f"${c:03X}({cos.classify_tiletype(plan.tt[c])[0]})" for c in mine) + f"  {s.note}")
    fc = sorted(c for c in plan.new_chars if c < 0x100)
    dk = sorted(c for c in plan.new_chars if c >= 0x100)
    print(f"chars used {len(plan.new_chars)}/32: $ED {len(fc)}/16, deku {len(dk)}/16; left: "
          + " ".join(f"${c:03X}" for c in sorted(plan.free_left)))
    print(f"cells {len(plan.cells)}; unique quads {len(set(plan.cells.values()))}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True, type=Path, help="stage_grotto_mushroom.py output ROM")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--preview-rom", type=Path)
    ap.add_argument("--composite", nargs=2, type=Path, metavar=("BASE_RENDER_PNG", "OUT_PNG"))
    ap.add_argument("--no-blend", action="store_true", help="composite without the $9E overlay blend")
    ap.add_argument("--contact", type=Path)
    ap.add_argument("--emit-sheets", type=Path)
    ap.add_argument("--emit-data", action="store_true", help="(re)write gED/gEA/gEB.txt in Data/graphics/grotto_mushroom")
    ap.add_argument("--free-from", type=Path, action="append", default=[])
    args = ap.parse_args()

    base = args.base.read_bytes()
    plan = Plan(base)
    report(plan)
    bad = plan.before_problems()
    clash = plan.overlay_safety()
    if clash:
        bad.append("free chars drawn by $10 / overlay $9E / ov10: " + " ".join(f"${c:03X}" for c in clash))
    if bad:
        print("PLACEMENT PROBLEMS:\n  " + "\n  ".join(bad))
    rr = plan.reach_report()
    print("reachability:", {k: (v if k not in ("opened", "squeezed", "edge_cells") else len(v)) for k, v in rr.items()},
          "opened quarters:", rr["opened"][:12], "squeezed (cell, quarter, hrun, vrun):", rr["squeezed"][:12])
    if args.contact:
        contact(plan, args.contact)
    if args.composite:
        render_cells(plan, *args.composite, blend=not args.no_blend)
    if args.emit_sheets:
        args.emit_sheets.mkdir(parents=True, exist_ok=True)
        for sid, (path, text, _raw) in data_texts(plan).items():
            (args.emit_sheets / path.name).write_text(text)
    if args.emit_data:
        import hashlib
        for sid, (path, text, raw) in data_texts(plan).items():
            path.write_text(text)
            print(f"wrote {path.relative_to(ROOT)} (decoded_sha256 {hashlib.sha256(raw).hexdigest()})")
    if not args.out:
        return 0
    if bad or rr["opened"] or rr["edge_cells"] or rr["squeezed"] or not rr["door_reachable_after"]:
        sys.exit("refusing to stage: placement/reachability problems")
    guard(args.out)
    if base[0x140480 + MAP * 8 + 3] != SLOT_SHEETS[3]:
        sys.exit("base is not stage_grotto_mushroom.py output ($10 slot 3 != $ED)")
    digests = check_data(plan)
    print("sheets:", {f"${k:02X}": v[:16] for k, v in digests.items()})
    z3ed = find_z3ed()
    free = free_tile16(z3ed, [args.base] + args.free_from)
    uniq: dict[tuple, int] = {}
    for cell in sorted(plan.cells, key=lambda c: (c[1], c[0])):
        q = plan.cells[cell]
        if q not in uniq:
            uniq[q] = free.pop(0)
    defs = [{"id": f"0x{t:03X}", "quads": [f"0x{w:04X}" for w in q]} for q, t in uniq.items()]
    print(f"Tile16 defs {len(defs)}: " + " ".join(d["id"] for d in defs))
    with tempfile.TemporaryDirectory() as td:
        dp = Path(td) / "defs.json"
        dp.write_text(json.dumps(defs))
        r = run_json([z3ed, "overworld-tile16-define", f"--rom={args.base}", f"--defs={dp}", f"--out={args.out}"])
        print("tile16-define:", {k: r.get(k) for k in ("problem_count", "lyra_layout")})
        cp = Path(td) / "changes.json"
        cp.write_text(json.dumps([{"map": f"0x{MAP:02X}", "x": x, "y": y, "tile": f"0x{uniq[q]:04X}"}
                                  for (x, y), q in sorted(plan.cells.items())]))
        r = run_json([z3ed, "overworld-set-tiles", f"--rom={args.out}", "--changes", str(cp), "--write", "--format", "json"])
        info = r.get("Overworld Tiles Write", r)
        print("set-tiles:", {k: info.get(k) for k in ("verified_grid", "bytes_outside_save_ranges", "readback_mismatches")})
        if not info.get("verified_grid") or int(info.get("readback_mismatches", -1)) != 0:
            sys.exit("set-tiles safety check failed")
        for bak in args.out.parent.glob(args.out.name + "_backup_*"):
            bak.unlink()
    rom = bytearray(args.out.read_bytes())
    for line in write_slot_bytes(rom):
        print("wrote", line)
    args.out.write_bytes(bytes(rom))
    out = bytes(rom)
    octx = cos.OverworldContext(out, ROOT)
    og = octx.screen_grid(MAP)
    for (x, y), q in plan.cells.items():
        if og[y][x] != uniq[q] or octx.tile16_words(MAP, uniq[q]) != q:
            sys.exit(f"readback mismatch at ({x},{y})")
    tile_ids = {}
    for (x, y), q in plan.cells.items():
        tile_ids.setdefault(plan.cell_stamp[(x, y)], set()).add(uniq[q])
    for k, v in tile_ids.items():
        print(f"  Tile16 {k}: " + " ".join(f"${t:03X}" for t in sorted(v)))
    if args.preview_rom:
        write_preview_rom(plan, out, args.preview_rom)
    print("PC ranges written:")
    for a, b, n in changed_ranges(base, out):
        print(f"  {a:06X}-{b:06X} ({n} B differ)")
    print(f"staged {len(plan.cells)} cells -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
