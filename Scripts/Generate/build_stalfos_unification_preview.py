#!/usr/bin/env python3
"""Render Stalfos, Captain Kydrog, Pirate Crew & D4 Pressure Warden unification preview board.

Compares:
  1. Current Kydrog (`spr40/43/47`) vs Pepeztyle-palette Kydrog (`deep-teal / gold-emblem /
     burgundy-cape`) + extra boss poses (Crossed Arms, Beckon/Wave, Laugh/Command).
  2. 4BPP Blue & Red Bandana Pirate Crew from `pepeztyle_custom_pirates.png` on
     `lw_sp4_universal` with material-aware selective outlining (`sel-out`).
  3. FSA Stalfos Knight reference + Before-vs-After hand-pixelled Stalfos-unified
     D4 Pressure Warden (`d4_pressure_warden.4bpp`) preserving dual-green `13/14`
     Hydro Vent and ghastly spectral attack aura.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import build_d4_warden_4bpp as warden  # noqa: E402
import mc_lw_sp4_style as mc_style  # noqa: E402
import sheet_codec  # noqa: E402
import sheet_table  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402

PEPEZTYLE_PNG = REPO_ROOT / "Data/graphics/bosses/sources/pepeztyle_custom_pirates.png"
FSA_ENEMIES_PNG = Path(
    "/Users/scawful/Zelda/Graphics/Minish/"
    "Game Boy Advance - The Legend of Zelda_ Four Swords - Enemies & Bosses - Enemies.png"
)
ROM_READONLY_PATH = Path(
    "/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"
)
DEFAULT_OUT = Path(
    "/Users/scawful/.gemini/antigravity/brain/59fa44d7-c7e9-4216-b0c5-9723deaa62f9/media/"
    "stalfos_kydrog_warden_unification_preview.png"
)
ATLAS_OUT = Path(
    "/Users/scawful/.gemini/antigravity/brain/59fa44d7-c7e9-4216-b0c5-9723deaa62f9/media/"
    "ingame_skeleton_atlas_and_warden_variants.png"
)

LW_SP4_WORDS = list(kit.BUILTIN_PALETTES_BGR555["lw_sp4_universal"])
LW_SP4_RGB = kit.palette_words_to_rgb(LW_SP4_WORDS)

# Pepeztyle Kydrog 15-color SNES 4BPP palette (deep teal coat, gold emblem, burgundy cape, Stalfos bone)
KYDROG_PEPEZ_BGR555: tuple[int, ...] = (
    0x0000,                             # 0: transparent
    kit.rgb_to_bgr555(8, 10, 16),       # 1: #080A10 deep contact ink / eye void
    kit.rgb_to_bgr555(0, 29, 47),       # 2: #001D2F deep abyssal teal-navy outline
    kit.rgb_to_bgr555(0, 57, 84),       # 3: #003954 rich deep-teal coat & tricorn
    kit.rgb_to_bgr555(32, 92, 124),     # 4: #205C7C sunlit cerulean-teal rim
    kit.rgb_to_bgr555(43, 16, 14),      # 5: #2B100E deep burgundy cape shadow
    kit.rgb_to_bgr555(88, 39, 36),      # 6: #582724 rich burgundy pirate cape
    kit.rgb_to_bgr555(136, 58, 54),     # 7: #883A36 crimson-burgundy cape fold
    kit.rgb_to_bgr555(148, 137, 129),   # 8: #948981 warm bone shadow
    kit.rgb_to_bgr555(204, 193, 185),   # 9: #CCC1B9 ivory bone midtone
    kit.rgb_to_bgr555(251, 241, 234),   # A: #FBF1EA pure Stalfos skull highlight
    kit.rgb_to_bgr555(158, 112, 0),     # B: #9E7000 antique pirate gold shadow
    kit.rgb_to_bgr555(227, 173, 0),     # C: #E3AD00 rich pirate gold trim
    kit.rgb_to_bgr555(255, 212, 49),    # D: #FFD431 bright tricorn skull gold
    kit.rgb_to_bgr555(62, 93, 147),     # E: #3E5D93 steel cuff / trouser midtone
    kit.rgb_to_bgr555(138, 164, 213),   # F: #8AA4D5 forged steel hook highlight
)
KYDROG_PEPEZ_RGB = kit.palette_words_to_rgb(KYDROG_PEPEZ_BGR555)

PEPEZ_BG_SET = {(122, 196, 63), (255, 209, 226), (169, 193, 244)}


def _nearest_idx(rgb: tuple[int, int, int], pal: Sequence[tuple[int, int, int]], allowed: Sequence[int]) -> int:
    r, g, b = rgb
    best_i = allowed[0]
    best_d = 10**12
    for idx in allowed:
        pr, pg, pb = pal[idx]
        d = 2 * (r - pr) ** 2 + 4 * (g - pg) ** 2 + 3 * (b - pb) ** 2
        if d < best_d:
            best_d = d
            best_i = idx
    return best_i


def _extract_pepez_kydrog_rgba(im: Image.Image, box: tuple[int, int, int, int]) -> Image.Image:
    sub = im.crop(box).convert("RGBA")
    w, h = sub.size
    px = sub.load()
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    opx = out.load()
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 128 or (r, g, b) in PEPEZ_BG_SET:
                continue
            idx = _nearest_idx((r, g, b), KYDROG_PEPEZ_RGB, range(1, 16))
            opx[x, y] = KYDROG_PEPEZ_RGB[idx] + (255,)
    return out


def _extract_pepez_crew_4bpp(im: Image.Image, box: tuple[int, int, int, int]) -> kit.Grid:
    """Extract a Blue/Red Bandana Pirate Crew sprite onto LW SP4 with selective outlining."""
    sub = im.crop(box).convert("RGBA")
    w, h = sub.size
    px = sub.load()
    grid = kit.new_grid(w, h, 0)
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 128 or (r, g, b) in PEPEZ_BG_SET:
                continue
            # Map neutral skull bone cleanly to 1/4/3 (avoiding lavender 6 bleed on skulls),
            # and keep 6/7 strictly for blue bandanas/tunics and 2/10 for red bandanas/coats
            hi, lo = max(r, g, b), min(r, g, b)
            if hi <= 65:
                v = 5
            elif (hi - lo) <= 22 and lo >= 165:
                v = 1
            elif (hi - lo) <= 24 and lo >= 115:
                v = 4
            elif (hi - lo) <= 26 and lo >= 80:
                v = 3
            elif b > r + 35 and b >= 180:
                v = 6 if g >= 135 else 7
            elif b > r + 25:
                v = 7
            elif r >= 220 and g >= 180 and b <= 100:
                v = 14
            elif r >= 160 and g >= 110 and b <= 90:
                v = 15
            elif r >= 210 and (r - b) >= 120:
                v = 2
            elif r >= 110 and (r - b) >= 60:
                v = 10
            else:
                v = mc_style.quant_mc_lw_sp4_pixel(r, g, b, allow_greens=False)
            grid[y][x] = v

    # Protect skull eye cavities & apply artistic sel-out
    protect = {
        (x, y)
        for y in range(6, min(14, h))
        for x in range(w)
        if grid[y][x] == 5 and any(
            0 <= x + dx < w and 0 <= y + dy < h and grid[y + dy][x + dx] in (1, 6)
            for dx, dy in ((-1, 0), (1, 0), (0, 1))
        )
    }
    return mc_style.selective_accent_outline(
        grid,
        protect_coords=protect,
        head_fraction=0.44,
        soften_internal_seams=False,
        keep_bottom_charcoal_rows=4,
    )


def _grid_to_rgba(grid: kit.Grid, pal_rgb: Sequence[tuple[int, int, int]]) -> Image.Image:
    h, w = len(grid), len(grid[0])
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = im.load()
    for y in range(h):
        for x in range(w):
            v = grid[y][x]
            if v != 0:
                px[x, y] = pal_rgb[v] + (255,)
    return im


def _assemble_current_kydrog(frame_idx: int) -> Image.Image:
    before: kit.Grid = []
    for rel in ("spr40.txt", "spr43.txt", "spr47.txt"):
        before.extend(sheet_codec.text_to_grid((REPO_ROOT / "Data" / "graphics" / rel).read_text()))
    pal = kit.palette_words_to_rgb(kit.BUILTIN_PALETTES_BGR555["lw_sp4_universal"])
    frames = {
        0: [
            (-8, -23, 0x87, 0x39, 2), (8, -23, 0x87, 0x79, 2), (8, -7, 0xA7, 0x79, 2),
            (0, 1, 0x80, 0x39, 0), (8, 1, 0x81, 0x39, 0), (0, 9, 0xA4, 0x39, 2),
            (-8, 1, 0x93, 0x39, 0), (-8, 9, 0xA3, 0x39, 0), (16, 1, 0x96, 0x39, 0),
            (16, 9, 0xA6, 0x39, 0), (-8, -7, 0xA7, 0x39, 2),
        ],
        3: [
            (0, -18, 0xC9, 0x39, 2), (0, -2, 0xE9, 0x39, 0), (16, -2, 0xEB, 0x39, 0),
            (8, -2, 0xEA, 0x39, 0), (0, 6, 0xC0, 0x39, 2), (16, 6, 0xC2, 0x39, 0),
            (16, 14, 0xD2, 0x39, 0), (16, -18, 0xCB, 0x39, 0),
        ],
        9: [
            (0, -16, 0x89, 0x39, 2), (8, -16, 0x89, 0x79, 0), (8, -8, 0x99, 0x79, 0),
            (0, 4, 0x8E, 0x39, 2), (0, 0, 0xA9, 0x39, 0), (8, 0, 0xA9, 0x79, 0),
            (-8, -4, 0x82, 0x79, 0), (-8, 4, 0x92, 0x79, 0), (-8, 12, 0xA2, 0x79, 0),
            (16, 4, 0xB3, 0x79, 0), (16, -4, 0x83, 0x79, 0),
        ],
        13: [
            (0, -4, 0x6F, 0x39, 0), (-8, -20, 0x4E, 0x39, 2), (8, -20, 0x4E, 0x79, 2),
            (8, -4, 0x6F, 0x79, 0), (-8, -4, 0x47, 0x39, 2), (-8, 4, 0x57, 0x39, 2),
            (0, 12, 0x7C, 0x39, 0), (8, 12, 0x7D, 0x39, 0), (0, 4, 0xAA, 0x39, 0),
            (8, 4, 0xAB, 0x39, 0), (16, 4, 0x6E, 0x39, 0), (16, 12, 0x7E, 0x39, 0),
            (16, -4, 0x83, 0x79, 0),
        ],
    }
    im = Image.new("RGBA", (48, 56), (0, 0, 0, 0))
    for ox, oy, cid, prop, sz in reversed(frames[frame_idx]):
        hf = bool(prop & 0x40)
        rel = cid - 0x40
        tx, ty = (rel & 0x0F) * 8, (rel >> 4) * 8
        tw = 16 if sz == 2 else 8
        for yy in range(tw):
            for xx in range(tw):
                sx = tx + (tw - 1 - xx if hf else xx)
                sy = ty + yy
                if 0 <= sy < len(before) and 0 <= sx < 128:
                    v = before[sy][sx]
                    if v:
                        px_x, px_y = 16 + ox + xx, 26 + oy + yy
                        if 0 <= px_x < 48 and 0 <= px_y < 56:
                            im.putpixel((px_x, px_y), (*pal[v], 255))
    return im


def _scaled_paste(board: Image.Image, sp: Image.Image, x: int, y: int, scale: int) -> None:
    up = sp.resize((sp.width * scale, sp.height * scale), Image.Resampling.NEAREST)
    board.paste(up, (x, y), up)


def build_unification_preview(out_path: Path = DEFAULT_OUT) -> None:
    pepez = Image.open(PEPEZTYLE_PNG).convert("RGBA")
    fsa_enemies = Image.open(FSA_ENEMIES_PNG).convert("RGBA")
    frames_dict = json.loads((REPO_ROOT / "Data/graphics/d4_zora/frames.json").read_text())["frames"]

    # FSA Stalfos Knight reference crops (strip blue #0080FF bg)
    def _crop_fsa(box: tuple[int, int, int, int]) -> Image.Image:
        sub = fsa_enemies.crop(box)
        spx = sub.load()
        bg = spx[0, 0][:3]
        for yy in range(sub.height):
            for xx in range(sub.width):
                if spx[xx, yy][:3] == bg:
                    spx[xx, yy] = (0, 0, 0, 0)
        bb = sub.getbbox()
        return sub.crop(bb) if bb else sub

    fsa_down = _crop_fsa((340, 564, 361, 590))
    fsa_throw = _crop_fsa((591, 559, 618, 586))

    board = Image.new("RGBA", (1420, 960), (16, 20, 30, 255))
    draw = ImageDraw.Draw(board)
    font = ImageFont.load_default()

    draw.text((20, 12), "STALFOS, CAPTAIN KYDROG & D4 PRESSURE WARDEN UNIFICATION PREVIEW (IN-GAME $80/$8A + PEPEZTYLE + BODY-OUTLINE SEL-OUT)", fill=(255, 224, 130), font=font)
    draw.text((20, 28), "Panel 1: Current vs Pepeztyle Kydrog (deep-teal / gold-emblem / burgundy-cape) | Panel 2: Blue & Red Crew (#292929 bodies) | Panel 3: Restored Original Warden (94bd2a4c1)", fill=(185, 202, 226), font=font)

    # -------------------- PANEL 1: KYDROG --------------------
    draw.rectangle([20, 50, 1400, 340], fill=(22, 28, 40, 255), outline=(72, 110, 146, 255))
    draw.text((32, 60), "1. CAPTAIN KYDROG: CURRENT 3BPP (spr40/43/47) vs PEPEZTYLE 4BPP + EXTRA BOSS ANIMATION POSES", fill=(150, 212, 255), font=font)

    draw.rectangle([32, 84, 412, 290], fill=(30, 34, 46, 255), outline=(88, 86, 116, 255))
    draw.text((42, 92), "CURRENT (3BPP LW SP4: lavender skull, flat coat)", fill=(215, 195, 210), font=font)
    for i, (lbl, fidx) in enumerate((("Front", 0), ("Side", 3), ("Back", 9), ("Summon", 13))):
        sp = _assemble_current_kydrog(fidx)
        _scaled_paste(board, sp, 38 + i * 92, 124, 2)
        draw.text((58 + i * 92, 254), lbl, fill=(195, 200, 216), font=font)

    draw.rectangle([428, 84, 1388, 290], fill=(24, 34, 42, 255), outline=(82, 162, 136, 255))
    draw.text((438, 92), "PROPOSED PEPEZTYLE 4BPP: Deep-Teal Coat, Gold Skull Emblem, Burgundy Cape + Extra Animation Frames (2x)", fill=(145, 240, 198), font=font)
    pepez_kydrog_poses = [
        ("Walk Down", (12, 186, 39, 224)),
        ("Walk Side", (134, 188, 154, 225)),
        ("Walk Up", (12, 229, 39, 267)),
        ("Crossed Arms", (15, 277, 38, 314)),
        ("Beckon / Wave", (86, 278, 119, 306)),
        ("Command", (49, 325, 79, 362)),
        ("Hips Taunt", (14, 325, 39, 362)),
    ]
    kx = 446
    for lbl, box in pepez_kydrog_poses:
        sp = _extract_pepez_kydrog_rgba(pepez, box)
        _scaled_paste(board, sp, kx, 168 - sp.height, 2)
        draw.text((kx - 2, 254), lbl, fill=(215, 238, 232), font=font)
        kx += max(96, sp.width * 2 + 34)

    draw.text((428, 304), "Pepeztyle Kydrog 4BPP Palette (15c):", fill=(185, 215, 228), font=font)
    for i in range(1, 16):
        sx = 650 + (i - 1) * 24
        draw.rectangle([sx, 300, sx + 20, 320], fill=KYDROG_PEPEZ_RGB[i] + (255,), outline=(70, 82, 98, 255))
        draw.text((sx + 6, 322), f"{i:X}", fill=(160, 175, 192), font=font)

    # -------------------- PANEL 2: PIRATE CREW (SEL-OUT) --------------------
    draw.rectangle([20, 354, 1400, 560], fill=(24, 30, 42, 255), outline=(104, 146, 128, 255))
    draw.text((32, 364), "2. 4BPP BLUE & RED BANDANA PIRATE CREW (pepeztyle_custom_pirates.png -> lw_sp4_universal + Artistic Selective Outlining sel-out, 3x)", fill=(165, 238, 195), font=font)

    crew_specs = [
        ("Blue Down", (20, 17, 34, 41)),
        ("Blue Side", (91, 19, 109, 41)),
        ("Blue Up", (169, 18, 184, 41)),
        ("Blue Walk", (42, 47, 57, 72)),
        ("Red Down", (20, 79, 35, 107)),
        ("Red Side", (91, 81, 110, 106)),
        ("Red Up", (168, 80, 183, 106)),
        ("Red Walk", (41, 79, 54, 105)),
        ("Doubloon", (105, 281, 121, 297)),
        ("Skull Badge", (138, 276, 152, 294)),
    ]
    cx = 40
    for lbl, box in crew_specs:
        # Check doubloon/skull badge coordinates carefully
        if lbl == "Doubloon":
            box = (119, 276, 133, 293)
        g = _extract_pepez_crew_4bpp(pepez, box)
        sp = _grid_to_rgba(g, LW_SP4_RGB)
        draw.rectangle([cx - 6, 390, cx + 88, 514], fill=(44, 68, 56, 255), outline=(72, 106, 92, 255))
        _scaled_paste(board, sp, cx + (82 - sp.width * 3) // 2, 488 - sp.height * 3, 3)
        draw.text((cx + 8, 522), lbl, fill=(224, 240, 232), font=font)
        cx += 132

    # -------------------- PANEL 3: ORIGINAL BODY D4 WARDEN (94bd2a4c1) --------------------
    draw.rectangle([20, 574, 1400, 944], fill=(24, 24, 34, 255), outline=(146, 114, 78, 255))
    draw.text((32, 584), "3. D4 PRESSURE WARDEN: ORIGINAL BODY RESTORED (94bd2a4c1) + FIXED IVORY SKULL + DUAL-GREEN VENT + SPECTRAL AURA", fill=(255, 212, 132), font=font)

    # In-Game Stalfos Pirate Reference (Global $8A cols $0C-$0F/$1C-$1F + $80)
    draw.rectangle([32, 610, 224, 924], fill=(32, 42, 62, 255), outline=(88, 120, 168, 255))
    draw.text((40, 620), "IN-GAME STALFOS REF (3x)", fill=(155, 208, 255), font=font)
    if ROM_READONLY_PATH.exists():
        rom_bytes = ROM_READONLY_PATH.read_bytes()
        ig_down = _assemble_stalfos_pirate_3f(rom_bytes, 0)
        ig_side = _assemble_stalfos_pirate_3f(rom_bytes, 1)
        _scaled_paste(board, ig_down, 94, 652, 3)
        draw.text((54, 756), "$3F Pirate Down ($8A)", fill=(195, 216, 238), font=font)
        _scaled_paste(board, ig_side, 94, 788, 3)
        draw.text((54, 900), "$3F Pirate Side ($8A)", fill=(195, 216, 238), font=font)
    else:
        _scaled_paste(board, fsa_down, 56, 650, 3)

    # Before (v1 / 3BPP)
    wd_before_3bpp, _ = warden.build_warden_grids_v1_buggy()
    wd_3_armor = kit.palette_words_to_rgb(list(warden.WARDEN_ARMOR_3BPP_WORDS) + [0] * 8)
    wd_3_iron = kit.palette_words_to_rgb(list(warden.WARDEN_IRON_3BPP_WORDS) + [0] * 8)

    draw.rectangle([240, 610, 640, 924], fill=(34, 30, 38, 255), outline=(156, 86, 82, 255))
    draw.text((252, 620), "BEFORE (Raw 3BPP Original Body)", fill=(255, 152, 145), font=font)
    for i, (lbl, fname) in enumerate((("Front", "front_walk_0"), ("Side", "right_walk_0"), ("Vent", "front_vent"))):
        sp = warden._assemble_warden_frame(wd_before_3bpp, wd_3_armor, wd_3_iron, frames_dict, fname)
        px = 250 + i * 126
        _scaled_paste(board, sp, px, 646, 2)
        draw.text((px + 38, 782), lbl, fill=(224, 192, 188), font=font)
        h_crop = sp.crop((14, 12, 50, 40))
        _scaled_paste(board, h_crop, px + 20, 814, 2)

    # Official Approved Option C Diver Helmet on Original 94bd2a4c1 Body
    _, wd_fixed = warden.build_warden_grids(apply_diver_helmet=True)
    draw.rectangle([656, 610, 1388, 924], fill=(24, 34, 40, 255), outline=(204, 172, 84, 255))
    draw.text((668, 620), "APPROVED OPTION C: Vintage Brass Diver Helmet + 94bd2a4c1 Body + Dual-Green (13/14) Hydro Vent + Spectral Aura", fill=(255, 224, 132), font=font)
    after_poses = [
        ("Front", "front_walk_0"),
        ("Side Stride", "right_walk_0"),
        ("Hydro Vent", "front_vent"),
        ("Windup Aura", "front_slam_windup"),
        ("Slam Stuck", "front_slam_stuck"),
    ]
    for i, (lbl, fname) in enumerate(after_poses):
        sp = warden._assemble_warden_frame(wd_fixed, warden.WARDEN_ARMOR_4BPP_RGB, warden.WARDEN_IRON_4BPP_RGB, frames_dict, fname)
        px = 668 + i * 142
        _scaled_paste(board, sp, px, 646, 2)
        draw.text((px + 20, 782), lbl, fill=(215, 240, 232), font=font)
        if i < 4:
            h_crop = sp.crop((14, 12, 50, 40))
            _scaled_paste(board, h_crop, px + 22, 814, 2)
        else:
            v_crop = warden._assemble_warden_frame(wd_fixed, warden.WARDEN_ARMOR_4BPP_RGB, warden.WARDEN_IRON_4BPP_RGB, frames_dict, "front_vent").crop((34, 8, 58, 32))
            _scaled_paste(board, v_crop, px + 24, 814, 3)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)


_HEX_MAP = {".": None, **{str(i): i for i in range(10)}, "A": 10, "B": 11, "C": 12, "D": 13, "E": 14, "F": 15}


def _stamp_hex_patch(grid: kit.Grid, char_id: int, rows: Sequence[str], ox: int = 0, oy: int = 0) -> None:
    tx, ty = (char_id & 0x0F) * 8, (char_id >> 4) * 8
    for r_i, line in enumerate(rows):
        for c_i, ch in enumerate(line):
            v = _HEX_MAP[ch]
            if v is not None:
                grid[ty + oy + r_i][tx + ox + c_i] = v


def _apply_warden_head_variant(base_grid: kit.Grid, variant: str) -> kit.Grid:
    """Apply Option A (original), B (pirate bandana), or C (brass diver helmet) onto original Warden body."""
    g = [row[:] for row in base_grid]
    if variant == "original":
        return g
    if variant == "bandana":
        # Option B: Tattered crimson pirate bandana (C=bright red, 7=crimson mid, B=deep shadow, 8=ink, A=gold ring)
        _stamp_hex_patch(
            g,
            102,
            (
                "....888.........",
                "..88CC7788......",
                "..8CCCC77B8.....",
                ".8CC7CCCCC788...",
                "8CCC777CC77CB88.",
                "8B77BBBB77BBAC78",
                ".8889999988887B8",
            ),
        )
        # Side Stride (char 44 faces RIGHT: cols 6..10 = back, cols 11..15 = front face)
        # Wrap crown & tie fluttering crimson tails trailing off back-left (cols 3..7)
        _stamp_hex_patch(
            g,
            44,
            (
                "..........8888..",
                ".......888CC7788",
                "....8887ACCCC77B",
                "...8CC78CCC77CCC",
                "...8B78877BBBB7B",
                "......8888999999",
            ),
            oy=6,
        )
        # Side Charge (char 2 faces RIGHT) bandana top + trailing left tail
        _stamp_hex_patch(
            g,
            2,
            (
                "....88888.......",
                "..88CC77B8......",
                "887ACCCC7BB8....",
                "8B78B77BBB7C8...",
                "....888999998...",
            ),
            oy=1,
        )
        return g
    if variant == "diver_helmet":
        # Option C: Vintage brass diver helmet (A/4/3/2 brass, F steel rivets, D/E glowing 13/14 jade viewport)
        _stamp_hex_patch(
            g,
            102,
            (
                "....88A8........",
                "..88AA4388......",
                ".8AAF444328.....",
                ".8A448884328....",
                "8A488EDE88328...",
                "848ED8E8DE838...",
                "84888E8E88838...",
                "848ED8D8DD828...",
                "83888D8D88828...",
                "8328888888328...",
                ".8F33AAA43F8....",
                ".83344433228....",
                "..888888888.....",
            ),
        )
        # Side Stride diver helmet (char 44 faces RIGHT: glowing porthole faces RIGHT cols 10..15)
        _stamp_hex_patch(
            g,
            44,
            (
                "........88A88...",
                "......88AA4328..",
                ".....8AAF443328.",
                "....8A4448884328",
                "....84F48EDE8328",
                "....8448ED8E8228",
                "....8348ED8D8228",
                "....83388DDD828.",
                "....8F334888428.",
                ".....8833AAA328.",
            ),
            oy=6,
        )
        _stamp_hex_patch(
            g,
            64,
            (
                ".....8833AA4328.",
                ".....88223344328",
                "......8888888...",
            ),
            oy=0,
        )
        # Side Charge (char 2 faces RIGHT) diver helmet
        _stamp_hex_patch(
            g,
            2,
            (
                ".....88A88......",
                "...88AA4328.....",
                "..8AAF443328....",
                "..8A448884328...",
                "..84F8EDE8328...",
                "..8348ED8E828...",
                "..83388DDD828...",
                "..8F334888428...",
                "...8833AAA328...",
                "...8888888888...",
            ),
            oy=1,
        )
        return g
    raise ValueError(f"Unknown warden head variant: {variant}")


def _rom_3bpp_sheet_rgba(rom_bytes: bytes, global_sheet: int, pal_rgb: Sequence[tuple[int, int, int]]) -> Image.Image:
    raw, _ = sheet_table.decomp(rom_bytes, sheet_table.ptr(rom_bytes, global_sheet))
    grid = sheet_codec.sheet_to_grid(raw)
    return _grid_to_rgba(grid, pal_rgb)


def _assemble_stalfos_pirate_3f(rom_bytes: bytes, direction: int) -> Image.Image:
    """Assemble live in-game Stalfos Pirate from ROM Global $8A cols $0C-$0F / $1C-$1F (Down/Side) & $80 (Dungeon)."""
    raw8a, _ = sheet_table.decomp(rom_bytes, sheet_table.ptr(rom_bytes, 0x8A))
    raw80, _ = sheet_table.decomp(rom_bytes, sheet_table.ptr(rom_bytes, 0x80))
    g8a = sheet_codec.sheet_to_grid(raw8a)
    g80 = sheet_codec.sheet_to_grid(raw80)
    sh8a = _grid_to_rgba(g8a, LW_SP4_RGB)
    sh80 = _grid_to_rgba(g80, LW_SP4_RGB)

    im = Image.new("RGBA", (24, 30), (0, 0, 0, 0))
    if direction == 0:
        # Pirate Down: skull (96..112, 0..16) over torso (112..128, 0..16)
        body = sh8a.crop((112, 0, 128, 16))
        head = sh8a.crop((96, 0, 112, 16))
        im.paste(body, (4, 12), body)
        im.paste(head, (4, 1), head)
    elif direction == 1:
        # Pirate Side: skull (96..112, 16..32) over torso (112..128, 16..32)
        body = sh8a.crop((112, 16, 128, 32))
        head = sh8a.crop((96, 16, 112, 32))
        im.paste(body, (4, 12), body)
        im.paste(head, (4, 1), head)
    else:
        # Dungeon Stalfos ($80): skull (0..16, 0..16) over ribcage/legs (16..32, 0..16)
        body = sh80.crop((16, 0, 32, 16))
        head = sh80.crop((0, 0, 16, 16))
        im.paste(body, (4, 12), body)
        im.paste(head, (4, 1), head)
    bb = im.getbbox()
    return im.crop(bb) if bb else im


def _decode_4bpp_strip_rgba(path: Path, tiles_w: int, tiles_h: int, pal_rgb: Sequence[tuple[int, int, int]]) -> Image.Image:
    raw = path.read_bytes()
    grid = kit.new_grid(tiles_w * 8, tiles_h * 8, 0)
    idx = 0
    for ty in range(tiles_h):
        for tx in range(tiles_w):
            tgrid = kit.decode_tile_4bpp(raw, idx * 32)
            idx += 1
            for y in range(8):
                for x in range(8):
                    grid[ty * 8 + y][tx * 8 + x] = tgrid[y][x]
    return _grid_to_rgba(grid, pal_rgb)


# Bone/HUD Item 4BPP palette for stalfos_mask & stalfos_bone (uses indices 9, 13, 14)
ITEM_BONE_PAL_RGB: list[tuple[int, int, int]] = [
    (0, 0, 0),
    *([(255, 255, 255)] * 8),
    (216, 198, 170),  # 9: warm bone midtone
    (255, 255, 255),
    (255, 255, 255),
    (255, 255, 255),
    (41, 41, 41),     # 13: dark charcoal outline
    (255, 248, 232),  # 14: ivory bone highlight
    (255, 255, 255),
]


def build_ingame_skeleton_atlas_and_warden_variants(out_path: Path = ATLAS_OUT) -> None:
    """Build combined in-game Skeleton Atlas + Approved Crew + 3 Warden Head Options board."""
    pepez = Image.open(PEPEZTYLE_PNG).convert("RGBA")
    rom_bytes = ROM_READONLY_PATH.read_bytes()
    frames_dict = json.loads((REPO_ROOT / "Data/graphics/d4_zora/frames.json").read_text())["frames"]

    board = Image.new("RGBA", (1500, 1080), (16, 20, 30, 255))
    draw = ImageDraw.Draw(board)
    font = ImageFont.load_default()

    draw.text((20, 12), "IN-GAME SKELETON/STALFOS ATLAS + PEPEZTYLE PIRATE CREW + D4 WARDEN HEAD OPTIONS (A / B / C)", fill=(255, 224, 130), font=font)
    draw.text((20, 28), "Row 1: Live ROM Sheets ($80/$89/$8A/Kydrog) + Item 4BPP + Pepeztyle | Row 2: Pepeztyle Kydrog & Crew (#292929 bodies) | Row 3: 94bd2a4c1 Warden Head Variants", fill=(185, 202, 226), font=font)

    # -------------------- ROW 1: IN-GAME SKELETON ATLAS --------------------
    draw.rectangle([20, 50, 1480, 360], fill=(22, 28, 40, 255), outline=(88, 126, 176, 255))
    draw.text((32, 60), "1. IN-GAME SKELETON / STALFOS GRAPHICS ATLAS (Read-Only from Oracle-of-Secrets.yazeproj/rom + Data/graphics)", fill=(155, 212, 255), font=font)

    # Full 3BPP sheets ($80 Dungeon Stalfos, $89 Pirate Skull/Limbs, $8A $3F Pirate Guard)
    for idx, (g_id, title, note) in enumerate((
        (0x80, "Global $80 (Spr $0D): Dungeon Stalfos", "128x32 3BPP (1,536 B)"),
        (0x89, "Global $89 (Spr $16): Skull & Limbs", "Cols $0E/$1E + Legs"),
        (0x8A, "Global $8A (Spr $17): $3F Pirates", "Cols $0C-$0F / $1C-$1F"),
    )):
        sx = 34 + idx * 290
        sh = _rom_3bpp_sheet_rgba(rom_bytes, g_id, LW_SP4_RGB)
        draw.rectangle([sx - 4, 84, sx + 266, 194], fill=(30, 38, 52, 255), outline=(72, 98, 132, 255))
        draw.text((sx, 88), title, fill=(210, 232, 255), font=font)
        _scaled_paste(board, sh, sx + 2, 108, 2)
        draw.text((sx, 176), note, fill=(160, 182, 208), font=font)

    # Assembled In-Game Stalfos ($8A Pirates + $80 Dungeon Stalfos)
    draw.rectangle([906, 84, 1206, 194], fill=(28, 42, 48, 255), outline=(82, 146, 142, 255))
    draw.text((914, 88), "Assembled In-Game Stalfos ($8A + $80)", fill=(155, 240, 215), font=font)
    for idx, (lbl, d_idx) in enumerate((("Pirate Dn", 0), ("Pirate Sd", 1), ("Dgn $80", 2))):
        sp = _assemble_stalfos_pirate_3f(rom_bytes, d_idx)
        _scaled_paste(board, sp, 932 + idx * 92, 108, 2)
        draw.text((922 + idx * 92, 176), lbl, fill=(200, 230, 224), font=font)

    # stalfos_mask.4bpp + stalfos_bone.4bpp + Kydrog sheets $B3/$B6/$BA
    draw.rectangle([1218, 84, 1466, 194], fill=(32, 34, 48, 255), outline=(104, 104, 148, 255))
    draw.text((1226, 88), "Item 4BPP: Mask (128B) & Bone (64B)", fill=(232, 214, 255), font=font)
    mask_im = _decode_4bpp_strip_rgba(REPO_ROOT / "Data/graphics/item_receipts/stalfos_mask.4bpp", 2, 2, ITEM_BONE_PAL_RGB)
    bone_im = _decode_4bpp_strip_rgba(REPO_ROOT / "Data/graphics/items/stalfos_bone.4bpp", 2, 1, ITEM_BONE_PAL_RGB)
    _scaled_paste(board, mask_im, 1250, 112, 3)
    draw.text((1242, 176), "stalfos_mask", fill=(215, 205, 240), font=font)
    _scaled_paste(board, bone_im, 1368, 124, 3)
    draw.text((1360, 176), "stalfos_bone", fill=(215, 205, 240), font=font)

    # Second sub-row in Row 1: Live Kydrog ROM sheets ($B3/$B6/$BA) + Pepeztyle Source Strip
    for idx, (g_id, lbl) in enumerate(((0xB3, "Global $B3 (Spr $40): Kydrog 1"), (0xB6, "Global $B6 (Spr $43): Kydrog 2"), (0xBA, "Global $BA (Spr $47): Kydrog 3"))):
        sx = 34 + idx * 290
        sh = _rom_3bpp_sheet_rgba(rom_bytes, g_id, LW_SP4_RGB)
        draw.rectangle([sx - 4, 206, sx + 266, 316], fill=(32, 34, 48, 255), outline=(88, 86, 126, 255))
        draw.text((sx, 210), lbl, fill=(218, 204, 242), font=font)
        _scaled_paste(board, sh, sx + 2, 230, 2)
        draw.text((sx, 298), "3BPP LW SP4 (lavender skull)", fill=(180, 176, 204), font=font)

    draw.rectangle([906, 206, 1466, 316], fill=(24, 38, 42, 255), outline=(82, 162, 136, 255))
    draw.text((914, 210), "Pepeztyle Source Reference (Data/graphics/bosses/sources/pepeztyle_custom_pirates.png)", fill=(155, 242, 198), font=font)
    pepez_crop = pepez.crop((8, 12, 224, 112))
    board.paste(pepez_crop, (916, 232), pepez_crop)
    draw.text((1144, 238), "Shared MC/LA Bone Grammar:", fill=(225, 240, 232), font=font)
    draw.text((1144, 256), "- Warm ivory skulls, crisp #292929", fill=(195, 224, 212), font=font)
    draw.text((1144, 272), "  body/torso/boot outlines", fill=(195, 224, 212), font=font)
    draw.text((1144, 288), "- Head-tapered sel-out on", fill=(195, 224, 212), font=font)
    draw.text((1144, 304), "  bandanas & hats only", fill=(195, 224, 212), font=font)

    draw.text((34, 330), "Outline Synthesis: In-game $3F & Dungeon Stalfos ($80/$89/$8A) + Pepeztyle share crisp charcoal body outlines; Kydrog 4BPP & Crew match seamlessly.", fill=(210, 225, 242), font=font)

    # -------------------- ROW 2: APPROVED PEPEZTYLE KYDROG + FIXED PIRATE CREW --------------------
    draw.rectangle([20, 374, 1480, 628], fill=(24, 32, 42, 255), outline=(92, 166, 136, 255))
    draw.text((32, 384), "2. APPROVED PEPEZTYLE KYDROG (4BPP) + FIXED BODY-OUTLINED PIRATE CREW (Crisp #292929 Body Outlines, Sel-Out Bandanas Only)", fill=(155, 245, 200), font=font)

    kydrog_poses = [
        ("Kydrog Down", (12, 186, 39, 224)),
        ("Kydrog Side", (134, 188, 154, 225)),
        ("Kydrog Up", (12, 229, 39, 267)),
        ("Crossed Arms", (15, 277, 38, 314)),
        ("Beckon", (86, 278, 119, 306)),
        ("Command", (49, 325, 79, 362)),
    ]
    kx = 36
    for lbl, box in kydrog_poses:
        sp = _extract_pepez_kydrog_rgba(pepez, box)
        draw.rectangle([kx - 4, 410, kx + 92, 570], fill=(28, 42, 48, 255), outline=(72, 120, 126, 255))
        _scaled_paste(board, sp, kx + (88 - sp.width * 2) // 2, 550 - sp.height * 2, 2)
        draw.text((kx + 4, 582), lbl, fill=(215, 242, 232), font=font)
        kx += 104

    crew_poses = [
        ("Blue Down", (20, 17, 34, 41)),
        ("Blue Side", (91, 19, 109, 41)),
        ("Blue Up", (169, 18, 184, 41)),
        ("Blue Walk", (42, 47, 57, 72)),
        ("Red Down", (20, 79, 35, 107)),
        ("Red Side", (91, 81, 110, 106)),
        ("Red Up", (168, 80, 183, 106)),
        ("Red Walk", (41, 79, 54, 105)),
    ]
    cx = 674
    for lbl, box in crew_poses:
        g = _extract_pepez_crew_4bpp(pepez, box)
        sp = _grid_to_rgba(g, LW_SP4_RGB)
        draw.rectangle([cx - 4, 410, cx + 88, 570], fill=(44, 68, 56, 255), outline=(78, 118, 98, 255))
        _scaled_paste(board, sp, cx + (84 - sp.width * 3) // 2, 550 - sp.height * 3, 3)
        draw.text((cx + 8, 582), lbl, fill=(224, 242, 232), font=font)
        cx += 98

    # -------------------- ROW 3: D4 WARDEN ORIGINAL BODY + 3 HEAD OPTIONS --------------------
    draw.rectangle([20, 642, 1480, 1060], fill=(24, 26, 36, 255), outline=(176, 134, 82, 255))
    draw.text((32, 652), "3. D4 PRESSURE WARDEN (ORIGINAL 94bd2a4c1 BRASS ARMOR BODY, ANCHOR, DUAL-GREEN 13/14 VENT & AURA): 3 HEAD OPTIONS FOR DECISION", fill=(255, 214, 132), font=font)

    _, base_warden = warden.build_warden_grids(apply_diver_helmet=False)
    options = [
        (
            "original",
            "OPTION A: ORIGINAL IVORY SKULL (94bd2a4c1)",
            "Clean warm ivory skull (9/6) matching Side Stride",
            (88, 168, 136, 255),
            (150, 240, 200),
        ),
        (
            "bandana",
            "OPTION B: PIRATE BANDANA VARIANT",
            "Tattered crimson pirate bandana + tails over skull",
            (186, 98, 98, 255),
            (255, 178, 168),
        ),
        (
            "diver_helmet",
            "OPTION C: VINTAGE BRASS DIVER HELMET",
            "Riveted brass helmet + glowing 13/14 jade grille",
            (204, 172, 84, 255),
            (255, 224, 132),
        ),
    ]

    for idx, (var_key, title, subtitle, border_col, title_col) in enumerate(options):
        ox = 34 + idx * 482
        draw.rectangle([ox, 678, ox + 466, 1044], fill=(28, 32, 44, 255), outline=border_col)
        draw.text((ox + 12, 688), title, fill=title_col, font=font)
        draw.text((ox + 12, 704), subtitle, fill=(195, 205, 222), font=font)

        v_grid = _apply_warden_head_variant(base_warden, var_key)
        for p_idx, (plbl, fname) in enumerate((("Front", "front_walk_0"), ("Side Stride", "right_walk_0"), ("Hydro Vent", "front_vent"))):
            sp = warden._assemble_warden_frame(v_grid, warden.WARDEN_ARMOR_4BPP_RGB, warden.WARDEN_IRON_4BPP_RGB, frames_dict, fname)
            px = ox + 12 + p_idx * 150
            _scaled_paste(board, sp, px, 728, 2)
            draw.text((px + 32, 868), plbl, fill=(218, 228, 242), font=font)
            # 3x head detail zoom underneath
            h_crop = sp.crop((16, 12, 48, 38))
            _scaled_paste(board, h_crop, px + 18, 898, 3)
            draw.text((px + 30, 984), "3x Head", fill=(172, 185, 206), font=font)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--atlas-out", type=Path, default=ATLAS_OUT)
    args = parser.parse_args()
    build_unification_preview(args.out)
    print(f"Wrote Stalfos/Kydrog/Warden unification preview: {args.out}")
    if ROM_READONLY_PATH.exists():
        build_ingame_skeleton_atlas_and_warden_variants(args.atlas_out)
        print(f"Wrote In-Game Skeleton Atlas + Warden Head Variants: {args.atlas_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
