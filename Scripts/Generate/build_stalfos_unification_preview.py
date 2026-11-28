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
import yaze_4bpp_kit as kit  # noqa: E402

PEPEZTYLE_PNG = REPO_ROOT / "Data/graphics/bosses/sources/pepeztyle_custom_pirates.png"
FSA_ENEMIES_PNG = Path(
    "/Users/scawful/Zelda/Graphics/Minish/"
    "Game Boy Advance - The Legend of Zelda_ Four Swords - Enemies & Bosses - Enemies.png"
)
DEFAULT_OUT = Path(
    "/Users/scawful/.gemini/antigravity/brain/59fa44d7-c7e9-4216-b0c5-9723deaa62f9/media/"
    "stalfos_kydrog_warden_unification_preview.png"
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
            # Map warm bone/skull (white/grey) cleanly to 1/6/3, bandanas to 2/10 (red) or 6/7 (blue)
            hi, lo = max(r, g, b), min(r, g, b)
            if hi <= 65:
                v = 5
            elif (hi - lo) <= 22 and lo >= 200:
                v = 1
            elif (hi - lo) <= 22 and lo >= 140:
                v = 6
            elif (hi - lo) <= 26 and lo >= 85:
                v = 3
            elif b > r + 40 and b >= 180:
                v = 6 if g >= 140 else 7
            elif b > r + 30:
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
        soften_internal_seams=True,
        keep_bottom_charcoal_rows=3,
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

    draw.text((20, 12), "STALFOS, CAPTAIN KYDROG & D4 PRESSURE WARDEN UNIFICATION PREVIEW (PEPEZTYLE + FSA STALFOS + SEL-OUT)", fill=(255, 224, 130), font=font)
    draw.text((20, 28), "Panel 1: Current vs Pepeztyle Kydrog (deep-teal / gold-emblem / burgundy-cape) | Panel 2: Blue & Red Crew (sel-out) | Panel 3: Non-AI Stalfos-Unified Warden", fill=(185, 202, 226), font=font)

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

    # -------------------- PANEL 3: NON-AI STALFOS-UNIFIED D4 WARDEN --------------------
    draw.rectangle([20, 574, 1400, 944], fill=(24, 24, 34, 255), outline=(146, 114, 78, 255))
    draw.text((32, 584), "3. D4 PRESSURE WARDEN: FSA STALFOS REFERENCE vs BEFORE (AI-Noisy Skull) vs AFTER (Hand-Pixelled Stalfos Skull + Dual-Green Vent + Aura)", fill=(255, 212, 132), font=font)

    # Reference FSA Stalfos
    draw.rectangle([32, 610, 224, 924], fill=(32, 42, 62, 255), outline=(88, 120, 168, 255))
    draw.text((44, 620), "FSA STALFOS REF (3x)", fill=(155, 208, 255), font=font)
    _scaled_paste(board, fsa_down, 56, 650, 3)
    draw.text((66, 756), "Stalfos Down", fill=(195, 216, 238), font=font)
    _scaled_paste(board, fsa_throw, 50, 784, 3)
    draw.text((62, 900), "Stalfos Action", fill=(195, 216, 238), font=font)

    # Before (v1 / raw 3BPP-based skull with noisy speckles)
    wd_before_3bpp, wd_v1 = warden.build_warden_grids_v1_buggy()
    wd_3_armor = kit.palette_words_to_rgb(list(warden.WARDEN_ARMOR_3BPP_WORDS) + [0] * 8)
    wd_3_iron = kit.palette_words_to_rgb(list(warden.WARDEN_IRON_3BPP_WORDS) + [0] * 8)

    draw.rectangle([240, 610, 640, 924], fill=(34, 30, 38, 255), outline=(156, 86, 82, 255))
    draw.text((252, 620), "BEFORE (Raw 3BPP AI-Noisy Skull/Chest)", fill=(255, 152, 145), font=font)
    for i, (lbl, fname) in enumerate((("Front", "front_walk_0"), ("Side", "right_walk_0"), ("Vent", "front_vent"))):
        sp = warden._assemble_warden_frame(wd_before_3bpp, wd_3_armor, wd_3_iron, frames_dict, fname)
        px = 250 + i * 126
        _scaled_paste(board, sp, px, 646, 2)
        draw.text((px + 38, 782), lbl, fill=(224, 192, 188), font=font)
        h_crop = sp.crop((14, 12, 50, 40))
        _scaled_paste(board, h_crop, px + 20, 814, 2)

    # After (Hand-pixelled Stalfos-unified skull/jaw/chest + dual-green Hydro Vent + spectral aura)
    _, wd_fixed = warden.build_warden_grids()
    draw.rectangle([656, 610, 1388, 924], fill=(24, 34, 40, 255), outline=(88, 178, 140, 255))
    draw.text((668, 620), "AFTER: Hand-Pixelled Stalfos Skull/Jaw/Chest + Dual-Green (13/14) Hydro Vent + Ghastly Spectral Aura", fill=(145, 245, 200), font=font)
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
            # Show zoomed 13+14 Hydro Vent cloud in 5th slot
            v_crop = warden._assemble_warden_frame(wd_fixed, warden.WARDEN_ARMOR_4BPP_RGB, warden.WARDEN_IRON_4BPP_RGB, frames_dict, "front_vent").crop((34, 8, 58, 32))
            _scaled_paste(board, v_crop, px + 24, 814, 3)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    build_unification_preview(args.out)
    print(f"Wrote Stalfos/Kydrog/Warden unification preview: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
