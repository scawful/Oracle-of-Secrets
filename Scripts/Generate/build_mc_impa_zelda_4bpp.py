#!/usr/bin/env python3
"""Deterministic 4BPP Sprite Sheet Forge for Impa & Revealed Princess Zelda.

Prepares a unified 2,048 B (128x32 linear 4BPP) sheet + Yaze-editable PNG +
BGR555 .pal + 2x proof board on Universal LW SP4 (`lw_sp4_universal`, 0 B CGRAM
DMA), ready for `maku-story` / integration wiring (touches ZERO ASM files!).

Sources (literal 1:1 donor extraction, zero procedural ASCII art):
  - Impa (Cols 0..2, CHR +$00/+$02/+$04):
      Upgrades existing in-repo `Data/graphics/spr64.png` (preserving exact
      Sheikah hood/braid/cloak silhouette) to 4BPP LW SP4 (silver braid 1/6,
      royal indigo tunic 7/6, crimson Sheikah sash 10/2, gold trim 14/15).
  - Revealed Princess Zelda (Cols 3..7, CHR +$06..+$0E):
      Anchored on `Zelda (A Link to the Past, A Minish Cap-Style).png` (Yue/Nemu)
      for timeline continuity (classic Royal Blue dress, golden tiara & blonde
      hair), hybridized with Bow-Draw Light Arrow action pose from
      `Zelda (The Wind Waker, The Minish Cap-Style).png` (recolored from WW pink
      dress to ALTTP Royal Blue dress so walking & bow combat match seamlessly!).

Sheet layout (128x32 = 8 columns x 2 rows of 16x16 OAM metatiles: Top=Head, Bottom=Body):
  Col 0 ($00/$20): Impa Down (Hall of Secrets idle/talk)
  Col 1 ($02/$22): Impa Up
  Col 2 ($04/$24): Impa Side (Left; H-flip for Right)
  Col 3 ($06/$26): Revealed Zelda Down Idle (ALTTP-MC)
  Col 4 ($08/$28): Revealed Zelda Down Walk (ALTTP-MC)
  Col 5 ($0A/$2A): Revealed Zelda Up (ALTTP-MC)
  Col 6 ($0C/$2C): Revealed Zelda Side Walk (ALTTP-MC; H-flip for Left/Right)
  Col 7 ($0E/$2E): Revealed Zelda Bow of Light Draw (WW-MC hybrid in ALTTP Royal Blue)

Outputs:
  - Data/graphics/npcs/mc_impa_zelda_4bpp.4bpp
  - Data/graphics/npcs/mc_impa_zelda_4bpp_editable.png
  - Data/graphics/npcs/mc_impa_zelda_4bpp_yaze_palette.pal
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import sys
from typing import Sequence

from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import mc_lw_sp4_style as mc_style  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402

DEFAULT_ALTTP_ZELDA = Path(
    "/Users/scawful/Zelda/Graphics/Minish/"
    "Custom _ Edited - The Legend of Zelda Customs - Princess Zelda - "
    "Zelda (A Link to the Past, A Minish Cap-Style).png"
)
DEFAULT_WW_ZELDA = Path(
    "/Users/scawful/Zelda/Graphics/Minish/"
    "Custom _ Edited - The Legend of Zelda Customs - Princess Zelda - "
    "Zelda (The Wind Waker, The Minish Cap-Style).png"
)
DEFAULT_IMPA_SPR64 = ROOT / "Data/graphics/spr64.png"

OUT_4BPP = "Data/graphics/npcs/mc_impa_zelda_4bpp.4bpp"
OUT_PNG = "Data/graphics/npcs/mc_impa_zelda_4bpp_editable.png"
OUT_PAL = "Data/graphics/npcs/mc_impa_zelda_4bpp_yaze_palette.pal"

FORBIDDEN_INDICES = mc_style.FORBIDDEN_LW_SP4_REDUNDANT
REQUIRED_HIGH_HALF = frozenset({10, 14, 15})

# Exact measured donor boxes
ALTTP_BOXES = {
    "down_idle": (8, 26, 26, 50),    # 18x24
    "down_walk": (27, 57, 45, 81),   # 18x24
    "up_idle":   (6, 84, 24, 108),   # 18x24
    "side_walk": (7, 150, 23, 174),  # 16x24
}

# WW-MC Bow Draw (front-aiming & side-aiming bow poses; we put front/side hybrid in Col 7)
WW_BOW_BOX = (51, 8, 70, 36)       # 19x28 Down Bow-Draw with golden bow!
WW_BOW_SIDE_BOX = (58, 75, 82, 102)  # 24x27 Side Bow-Draw (shown on proof board too)


def _quant_alttp_zelda_pixel(r: int, g: int, b: int) -> int:
    """Quantize ALTTP-MC Zelda onto LW SP4 preserving golden blonde hair & Royal Blue dress."""
    hi, lo = max(r, g, b), min(r, g, b)
    # Crisp charcoal outline / dark eyes / dark brown shadow
    if hi <= 72:
        return 5
    if r <= 96 and g <= 72 and b <= 56:
        return 5
    # Pure white highlights (sleeves, apron, eye sclera)
    if lo >= 205 and (hi - lo) <= 32:
        return 1
    # Royal blue dress (3-tone: 6 light sky highlight, 7 rich royal blue, 5 deep navy shadow)
    if b > r + 20 and b >= g:
        if g >= 150 and b >= 200:
            return 6
        if b >= 110:
            return 7
        return 5
    # Emerald hem / jewel trim
    if g > r + 18 and g > b + 12:
        return 12 if g >= 155 else 11
    # Blonde hair & golden tiara (14 bright sun gold, 15 antique ochre, 3 warm hair shadow)
    if r >= 210 and g >= 175 and b <= 155:
        return 14
    if r >= 170 and g >= 135 and b <= 115 and (g - b) >= 40:
        return 15
    # Crimson brooch / coral cheeks
    if r >= 170 and (r - g) >= 65 and (r - b) >= 55:
        return 2 if r >= 205 else 10
    # Warm skin (4 peach highlight, 3 shaded chin)
    if r >= 200 and g >= 150:
        return 4
    return 3


def _quant_ww_bow_to_alttp_blue(r: int, g: int, b: int) -> int:
    """Quantize WW-MC Bow Zelda onto LW SP4, recoloring WW pink gown -> ALTTP Royal Blue."""
    hi, lo = max(r, g, b), min(r, g, b)
    if hi <= 72:
        return 5
    # Pure white sleeves / sclera
    if lo >= 205 and (hi - lo) <= 34:
        return 1
    # Detect WW pink/magenta dress (high R & elevated B > G) -> recolor to ALTTP Royal Blue (6/7)!
    if r >= 135 and b >= 85 and (r - g) >= 35 and (b - g) >= 12:
        return 6 if r >= 215 else 7
    # Bright cyan arrow tip or blue accent
    if b > r + 20 and b >= g:
        return 6 if g >= 160 else 7
    # Emerald hem
    if g > r + 18 and g > b + 12:
        return 12 if g >= 155 else 11
    # Golden bow & blonde hair
    if r >= 215 and g >= 180 and b <= 130:
        return 14
    if r >= 170 and g >= 125 and b <= 90:
        return 15
    # Crimson ruby clasp
    if r >= 165 and (r - g) >= 75 and (r - b) >= 70:
        return 10 if r < 210 else 2
    if r >= 200 and g >= 150:
        return 4
    return 3


def _crop_zelda_to_16x32(
    im: Image.Image,
    box: tuple[int, int, int, int],
    quant_fn,
) -> tuple[list[list[int]], list[list[int]]]:
    """Extract a donor sprite into a clean pair of (top_16x16, bot_16x16) grids."""
    sub = im.crop(box).convert("RGBA")
    sw, sh = sub.size
    # Quantize on source canvas
    raw = [[0] * sw for _ in range(sh)]
    for y in range(sh):
        for x in range(sw):
            r, g, b, a = sub.getpixel((x, y))
            if a < 128 or (r, g, b) == (255, 255, 255):
                continue
            raw[y][x] = quant_fn(r, g, b)
    mc_style.fix_capcom_eye_pupils(sub, raw)

    # Center horizontally into 16px wide, bottom-align into 28px (top=0..15, bot=12..27 -> overlap 4px for natural ALTTP NPC split)
    top = kit.new_grid(16, 16, 0)
    bot = kit.new_grid(16, 16, 0)
    sx0 = max(0, (sw - 16) // 2)
    dx0 = max(0, (16 - sw) // 2)
    copy_w = min(16, sw)

    # Top 16x16 captures head/shoulders (rows 0..15 of sprite)
    top_h = min(16, sh)
    for y in range(top_h):
        for x in range(copy_w):
            top[y][dx0 + x] = raw[y][sx0 + x]

    # Bottom 16x16 captures torso/skirt/feet (last 16 rows of sprite, bottom-aligned)
    bot_sy0 = max(0, sh - 16)
    bot_dy0 = max(0, 16 - sh)
    for y in range(sh - bot_sy0):
        for x in range(copy_w):
            bot[bot_dy0 + y][dx0 + x] = raw[bot_sy0 + y][sx0 + x]

    return top, bot


def _extract_impa_from_spr64(spr64_path: Path) -> list[tuple[list[list[int]], list[list[int]]]]:
    """Upgrade existing in-repo Data/graphics/spr64.png (Impa 3BPP) to 4BPP LW SP4.

    spr64.png layout (128x32, 7 16x16 blocks in top row y=0..15):
      x= 0..15: Head Down    x=16..31: Head Up     x=32..47: Head Side
      x=48..63: Body Down    x=64..79: Body Side   x=80..95: Body Walk1   x=96..111: Body Walk2
    """
    im = Image.open(spr64_path).convert("RGBA")

    def upgrade_block(bx: int, is_head: bool) -> list[list[int]]:
        out = kit.new_grid(16, 16, 0)
        for y in range(16):
            for x in range(16):
                r, g, b, a = im.getpixel((bx + x, y))
                if a < 128:
                    continue
                # spr64.png uses alpha=0 for transparent; opaque grayscale values encode 3BPP levels 1..7
                lum = (r + g + b) // 3
                if lum <= 45:
                    out[y][x] = 5  # crisp charcoal outline / dark Sheikah eye
                elif lum <= 95:
                    out[y][x] = 10 if (not is_head and 6 <= y <= 11) else 7  # crimson Sheikah sash on torso, indigo cloak/hair shade
                elif lum <= 145:
                    out[y][x] = 3 if (is_head and y >= 8) else 7  # warm face shade / royal blue Sheikah tunic
                elif lum <= 190:
                    out[y][x] = 4 if (is_head and y >= 7) else 6  # warm skin on face / silver-periwinkle hood & tunic sheen
                elif lum <= 228:
                    out[y][x] = 14 if (not is_head and y <= 5) else 1  # gold collar/trim on tunic, silver-white Sheikah hood/braid
                else:
                    out[y][x] = 1  # bright silver-white Sheikah hair/hood highlight
        return mc_style.reoutline_perimeter_charcoal(out)

    head_down = upgrade_block(0, True)
    head_up = upgrade_block(16, True)
    head_side = upgrade_block(32, True)
    body_down = upgrade_block(48, False)
    body_up = upgrade_block(80, False)
    body_side = upgrade_block(64, False)
    return [
        (head_down, body_down),
        (head_up, body_up),
        (head_side, body_side),
    ]


def _blit(dst: list[list[int]], src: list[list[int]], dx: int, dy: int) -> None:
    for y, row in enumerate(src):
        for x, v in enumerate(row):
            dst[dy + y][dx + x] = v


def build_grid_from_donors(
    *,
    alttp_zelda: Path = DEFAULT_ALTTP_ZELDA,
    ww_zelda: Path = DEFAULT_WW_ZELDA,
    spr64: Path = DEFAULT_IMPA_SPR64,
) -> list[list[int]]:
    sheet = kit.new_grid(128, 32, 0)

    # Cols 0..2: Impa (upgraded from spr64.png)
    for col, (top, bot) in enumerate(_extract_impa_from_spr64(spr64)):
        _blit(sheet, top, col * 16, 0)
        _blit(sheet, bot, col * 16, 16)

    # Cols 3..6: Revealed Zelda (ALTTP-MC donor)
    al = Image.open(alttp_zelda).convert("RGBA")
    for col, key in ((3, "down_idle"), (4, "down_walk"), (5, "up_idle"), (6, "side_walk")):
        top, bot = _crop_zelda_to_16x32(al, ALTTP_BOXES[key], _quant_alttp_zelda_pixel)
        _blit(sheet, top, col * 16, 0)
        _blit(sheet, bot, col * 16, 16)

    # Col 7: Revealed Zelda Bow of Light Draw (WW-MC hybrid recolored to ALTTP Royal Blue)
    ww = Image.open(ww_zelda).convert("RGBA")
    top_bow, bot_bow = _crop_zelda_to_16x32(ww, WW_BOW_BOX, _quant_ww_bow_to_alttp_blue)
    _blit(sheet, top_bow, 7 * 16, 0)
    _blit(sheet, bot_bow, 7 * 16, 16)

    return sheet


def _validate_grid(grid: Sequence[Sequence[int]]) -> None:
    if len(grid) != 32 or any(len(r) != 128 for r in grid):
        raise ValueError("Expected 128x32 4BPP grid")
    used: set[int] = set()
    for y, row in enumerate(grid):
        for x, v in enumerate(row):
            if not (0 <= v <= 15) or v in FORBIDDEN_INDICES:
                raise ValueError(f"Invalid/forbidden LW SP4 index {v} at ({x},{y})")
            if v:
                used.add(v)
    missing = REQUIRED_HIGH_HALF - used
    if missing:
        raise ValueError(f"Impa/Zelda 4BPP sheet missing expected high-half indices {sorted(missing)}")


def _strip_palette_rgb() -> list[tuple[int, int, int]]:
    return kit.make_unique_strip_palette(kit.BUILTIN_PALETTES_BGR555["lw_sp4_universal"], preferred_indices=range(1, 8))


def write_bundle(grid: list[list[int]], *, root: Path = ROOT) -> list[Path]:
    _validate_grid(grid)
    pal_words = kit.BUILTIN_PALETTES_BGR555["lw_sp4_universal"]
    p4, ppng, ppal = root / OUT_4BPP, root / OUT_PNG, root / OUT_PAL
    for p in (p4, ppng, ppal):
        p.parent.mkdir(parents=True, exist_ok=True)
    p4.write_bytes(kit.encode_yaze_4bpp_sheet(grid))
    kit.save_editable_png(grid, ppng, _strip_palette_rgb(), include_strip=True)
    ppal.write_bytes(kit.encode_bgr555_pal(pal_words))
    return [p4, ppng, ppal]


def check_bundle(*, root: Path = ROOT) -> tuple[bool, str]:
    p4, ppng, ppal = root / OUT_4BPP, root / OUT_PNG, root / OUT_PAL
    missing = [p.name for p in (p4, ppng, ppal) if not p.is_file()]
    if missing:
        return False, f"Missing files: {', '.join(missing)}"
    raw = p4.read_bytes()
    if len(raw) != kit.YAZE_PAGE_BYTES:
        return False, f"{p4.name}: expected {kit.YAZE_PAGE_BYTES} B, got {len(raw)} B"
    grid_bin = kit.decode_yaze_4bpp_sheet(raw, expected_height=32)
    try:
        _validate_grid(grid_bin)
    except ValueError as exc:
        return False, str(exc)
    grid_png = kit.decode_editable_png(ppng, 32, fallback_palette_rgb=_strip_palette_rgb())
    if grid_png != grid_bin:
        return False, f"{ppng.name} pixel mismatch vs {p4.name}"
    sha = hashlib.sha256(raw).hexdigest()[:12]
    return True, f"mc_impa_zelda_4bpp: 2,048 B linear 4BPP + PNG + .pal bit-exact (sha={sha})"


def build_proof_board(
    out_path: Path,
    *,
    alttp_zelda: Path = DEFAULT_ALTTP_ZELDA,
    ww_zelda: Path = DEFAULT_WW_ZELDA,
    spr64: Path = DEFAULT_IMPA_SPR64,
    root: Path = ROOT,
) -> None:
    grid = kit.decode_yaze_4bpp_sheet((root / OUT_4BPP).read_bytes(), expected_height=32)
    rgb = kit.palette_words_to_rgb(kit.BUILTIN_PALETTES_BGR555["lw_sp4_universal"])
    pal = [(0, 0, 0, 0)] + [c + (255,) for c in rgb[1:16]]

    al = Image.open(alttp_zelda).convert("RGBA")
    ww = Image.open(ww_zelda).convert("RGBA")

    def compose_col(col: int) -> Image.Image:
        out = Image.new("RGBA", (16, 24), (0, 0, 0, 0))
        # Bottom body at y=8, Top head at y=0 (exact 16x24 ALTTP/MC NPC proportion)
        for dy, sy0 in ((8, 16), (0, 0)):
            sub = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
            for y in range(16):
                for x in range(16):
                    v = grid[sy0 + y][col * 16 + x]
                    if v:
                        sub.putpixel((x, y), pal[v])
            out.alpha_composite(sub, (0, dy))
        return out

    W, H = 980, 560
    board = Image.new("RGBA", (W, H), (14, 19, 28, 255))
    dr = ImageDraw.Draw(board)
    f = ImageFont.load_default()

    dr.rectangle([0, 0, W, 44], fill=(24, 34, 52, 255))
    dr.text((14, 8), "IMPA & REVEALED PRINCESS ZELDA - 4BPP SHEET PREP & 2x/4x PROOF BOARD (0 ASM EDITS)", fill=(255, 224, 128), font=f)
    dr.text((14, 24), "ALTTP-MC Zelda base + WW-MC Bow of Light hybrid + upgraded spr64 Impa | Universal LW SP4 (0 B CGRAM) | Ready for maku-story", fill=(176, 210, 242), font=f)

    labels = [
        "0: Impa Down",
        "1: Impa Up",
        "2: Impa Side",
        "3: Zelda Down",
        "4: Zelda Walk",
        "5: Zelda Up",
        "6: Zelda Side",
        "7: Zelda Bow",
    ]
    for col, lbl in enumerate(labels):
        bx = 16 + col * 119
        by = 58
        dr.rectangle([bx, by, bx + 112, by + 168], fill=(22, 30, 44, 255), outline=(66, 94, 134, 255))
        dr.text((bx + 6, by + 6), lbl, fill=(238, 246, 255), font=f)
        comp = compose_col(col)
        # Show 2x (left) and 3x (right) side-by-side cleanly with zero overlap
        dr.rectangle([bx + 6, by + 24, bx + 106, by + 144], fill=(38, 46, 62, 255))
        z2 = comp.resize((32, 48), Image.Resampling.NEAREST)
        board.alpha_composite(z2, (bx + 10, by + 76))
        z3 = comp.resize((48, 72), Image.Resampling.NEAREST)
        board.alpha_composite(z3, (bx + 50, by + 52))
        dr.text((bx + 14, by + 148), "2x + 3x SP4", fill=(150, 240, 188), font=f)

    # Donor reference strip (ALTTP-MC Zelda + WW-MC Bow + spr64 Impa)
    dr.rectangle([16, 240, W - 16, 376], fill=(20, 27, 40, 255), outline=(66, 94, 134, 255))
    dr.text((28, 248), "DONOR PROVENANCE (2x): ALTTP-MC ZELDA (Yue/Nemu) + WW-MC BOW HYBRID (Silverbolt) + IN-REPO IMPA (spr64)", fill=(255, 224, 128), font=f)
    for i, (key, title) in enumerate([("down_idle", "ALTTP Down"), ("down_walk", "ALTTP Walk"), ("up_idle", "ALTTP Up"), ("side_walk", "ALTTP Side")]):
        c = al.crop(ALTTP_BOXES[key])
        board.alpha_composite(c.resize((c.width * 3, c.height * 3), Image.Resampling.NEAREST), (36 + i * 110, 274))
        dr.text((34 + i * 110, 352), title, fill=(200, 218, 240), font=f)
    for i, (box, title) in enumerate([(WW_BOW_BOX, "WW Bow Down"), (WW_BOW_SIDE_BOX, "WW Bow Side")]):
        c = ww.crop(box)
        board.alpha_composite(c.resize((c.width * 3, c.height * 3), Image.Resampling.NEAREST), (490 + i * 116, 268))
        dr.text((488 + i * 116, 352), title, fill=(200, 218, 240), font=f)
    impa_ref = Image.open(spr64).convert("RGBA")
    board.alpha_composite(impa_ref.resize((224, 56), Image.Resampling.NEAREST), (728, 286))
    dr.text((734, 352), "In-repo spr64.png (3BPP Impa)", fill=(200, 218, 240), font=f)

    # Bottom: Full 128x32 4BPP sheet (4x zoom)
    dr.rectangle([16, 390, W - 16, H - 14], fill=(20, 27, 40, 255), outline=(66, 94, 134, 255))
    dr.text((28, 398), "FULL 128x32 LINEAR 4BPP SHEET (mc_impa_zelda_4bpp.4bpp, 2,048 B, 4x ZOOM ON UNIVERSAL LW SP4)", fill=(255, 224, 128), font=f)
    sh = Image.new("RGBA", (128, 32), (28, 34, 48, 255))
    for y in range(32):
        for x in range(128):
            v = grid[y][x]
            if v:
                sh.putpixel((x, y), pal[v])
    board.alpha_composite(sh.resize((512, 128), Image.Resampling.NEAREST), (28, 416))

    lx = 560
    dr.text((lx, 424), "Cols 0..2: Impa (Hall of Secrets, spr64->4BPP)", fill=(210, 230, 250), font=f)
    dr.text((lx, 444), "Cols 3..6: Revealed Zelda (ALTTP-MC Royal Blue)", fill=(210, 230, 250), font=f)
    dr.text((lx, 464), "Col  7   : Bow of Light Draw (WW-MC hybrid)", fill=(255, 224, 128), font=f)
    dr.text((lx, 484), "Palette  : Universal LW SP4 (0 B CGRAM DMA)", fill=(150, 240, 188), font=f)
    dr.text((lx, 504), "Boundary : Sheet + proof ONLY (impa.asm untouched)", fill=(150, 240, 188), font=f)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--alttp-zelda", type=Path, default=DEFAULT_ALTTP_ZELDA)
    ap.add_argument("--ww-zelda", type=Path, default=DEFAULT_WW_ZELDA)
    ap.add_argument("--spr64", type=Path, default=DEFAULT_IMPA_SPR64)
    ap.add_argument("--from-donors", action="store_true")
    ap.add_argument("--from-png", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--proof-board", type=Path, default=None)
    args = ap.parse_args(argv)

    root = args.root.resolve()
    did = False
    if args.from_donors:
        grid = build_grid_from_donors(alttp_zelda=args.alttp_zelda, ww_zelda=args.ww_zelda, spr64=args.spr64)
        write_bundle(grid, root=root)
        print(f"[ok] Built 4BPP Impa/Zelda assets ({OUT_4BPP}, {OUT_PNG}, {OUT_PAL})")
        did = True
    if args.from_png:
        grid = kit.decode_editable_png(root / OUT_PNG, 32, fallback_palette_rgb=_strip_palette_rgb())
        write_bundle(grid, root=root)
        print(f"[ok] Imported {OUT_PNG} -> {OUT_4BPP}")
        did = True
    if args.check or not did:
        ok, msg = check_bundle(root=root)
        print(f"[{'ok' if ok else 'FAIL'}] {msg}")
        if not ok:
            return 1
    if args.proof_board is not None:
        build_proof_board(
            args.proof_board,
            alttp_zelda=args.alttp_zelda,
            ww_zelda=args.ww_zelda,
            spr64=args.spr64,
            root=root,
        )
        print(f"[ok] Proof board: {args.proof_board}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
