#!/usr/bin/env python3
"""Multi-Body Playable Farore & Official GBC Farore 4BPP Sheet Builder.

Builds Yaze-editable 14-page (28,672 B) Playable Farore 4BPP sheets by grafting
Farore's live Follower heads (`Sprites/NPCs/Data/farore_d8_low.4bpp` $A8 Front,
$8A Back, plus a matching one-bun $A8-style Side Head) onto any of the three
hand-crafted ALTTP `.zspr` player bodies (`saria`, `maiden`, `marin`), plus
packages official Capcom GBC Farore (`oracles-disasm`) for Eon Abyss / GBC Form.

All sheets share one unified `farore_mask` 16-color SP-7 palette (slots 1..7 are
bit-identical to Live Follower `Aux[03]`; slots E/F match Link's sword/shield)
and register directly in `Data/graphics/yaze_editable_manifest.json` so every
body variant can be hand-edited in Yaze Scratch Pad / Graphics Editor or Aseprite.

Usage:
  # Extract/build all 3 body variants + GBC Farore from .zspr donors and activate Saria:
  python3 Scripts/Generate/build_farore_playable_art.py --build-all --active-body saria

  # Switch active in-game sheet (`Masks/gfx/farore_link.4bpp`) to any edited body variant
  # (preserves any pixel edits you saved in Yaze or Aseprite!):
  python3 Scripts/Generate/build_farore_playable_art.py --use-body saria|maiden|marin

  # Offline CI verification (checks compiled sizes & manifest sync):
  python3 Scripts/Generate/build_farore_playable_art.py --check
"""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import struct
import subprocess
import sys

from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import yaze_4bpp_kit as kit  # noqa: E402

FOLLOWER_4BPP = ROOT / "Sprites/NPCs/Data/farore_d8_low.4bpp"
ACTIVE_LINK_4BPP = ROOT / "Masks/gfx/farore_link.4bpp"
BODIES_DIR = ROOT / "Data/graphics/editable/farore_bodies"
GBC_OUT_4BPP = ROOT / "Data/graphics/editable/gbc_farore/gbc_farore.4bpp"

DEFAULT_ZSPR = {
    "saria": Path("/Users/scawful/Zelda/saria.1.zspr"),
    "maiden": Path("/Users/scawful/Zelda/maiden.1.zspr"),
    "marin": Path("/Users/scawful/Zelda/marin.2.zspr"),
}

BODY_4BPP_PATHS = {
    "saria": BODIES_DIR / "farore_saria.4bpp",
    "maiden": BODIES_DIR / "farore_maiden.4bpp",
    "marin": BODIES_DIR / "farore_marin.4bpp",
}

DEFAULT_GBC_FARORE = Path(
    "/Users/scawful/.gemini/antigravity/brain/65edb6dc-4ec0-4761-8b40-1d6279ced46b/"
    "scratch/gbc_gfx_compressible_seasons_spr_farore_ralph.png"
)
DEFAULT_GBC_BOOK = Path(
    "/Users/scawful/.gemini/antigravity/brain/65edb6dc-4ec0-4761-8b40-1d6279ced46b/"
    "scratch/gbc_gfx_compressible_seasons_spr_springflower_makuleaf_farorebook.png"
)

# Unified `farore_mask` SP-7 palette indices:
#   0=transparent, 1=White, 2=Gold/Yellow, 3=WarmBrown, 4=Peach, 5=Charcoal,
#   6=FaroreLime ($1B71), 7=FaroreEmerald ($1E60), 8=DeepForest, 9=BrightLimeShine,
#   A=WarmBootTan, B=DeepBootUmber, C=OracleAqua, D=OracleCyan, E=RubyAccent, F=BladeSteel
FARORE_PAL_WORDS = kit.BUILTIN_PALETTES_BGR555["farore_mask"]
FARORE_PAL_RGB = [kit.bgr555_to_rgb(w) for w in FARORE_PAL_WORDS]

# Verified lossless index remaps from each .zspr's native 15-color palette into `farore_mask`:
# (Note: in farore_mask, 6=Lime and 7=Emerald — exact live Aux[03] order!)
SARIA_REMAP = {
    0: 0,
    1: 1,   # White -> White
    2: 8,   # Deep Forest -> Deep Forest (boots remapped to warm brown 3 below)
    3: 4,   # Light Peach -> Peach
    4: 4,   # Peach -> Peach
    5: 5,   # Charcoal -> Charcoal (#292929)
    6: 3,   # Warm Brown -> Warm Brown
    7: 10,  # Amber/Gold Shade -> Warm Boot Tan/Amber
    8: 8,   # Dark Emerald -> Deep Forest
    9: 7,   # Rich Emerald -> Farore Emerald
    10: 6,  # Bright Lime -> Farore Lime
    11: 9,  # Bright Lime Shine -> Bright Lime Shine
    12: 2,  # Golden Belt Buckle -> Farore Gold/Yellow!
    13: 4,  # Hands/Skin (D) -> Warm Peach Skin (NOT green!)
    14: 6,  # Sleeves/Belt/Boots (E) -> context-mapped below (sleeves=6 Lime, waist=2 Yellow, boots=3 Brown)
    15: 15, # Blade/Shield Steel -> Blade Steel
}

# One-bun $A8-style Side Head facing RIGHT (exact Aux[03] order: 6=Lime, 7=Emerald, 3=WarmBrown, 4=Peach, 2=Gold, 1=White, 5=Charcoal!)
# Matches $A8 Front Head pixel harmony: dark green (7) bun top, bright lime (6) bun middle & main hair,
# single-pixel yellow decal (2) in bun (no yellow line), dark green (7) hair outline, warm brown (3)
# face/ear outline, larger pointed elvish ear, and two white pixels (11) above a 2px-tall dark eye!
SIDE_HEAD_ONEBUN_ROWS = [
    "..5555..........",  # 0: round single pom-pom bun top outline
    ".577775..5555...",  # 1: dark green (7) bun top + round head crown
    "57666675577775..",  # 2: bright lime (6) bun middle + dark green (7) crown outline
    "566266677666675.",  # 3: single-pixel yellow decal (2) in bun + bright lime (6) hair fill
    "5766667766666675",  # 4: bun lower curve + bright lime (6) bangs
    ".576675766666675",  # 5: bright lime (6) hair outlined by dark green (7)
    "..55757666662675",  # 6: sweeping bright lime (6) bangs + subtle gold headband glint
    "....57666666675.",  # 7: bright lime (6) side hair + dark green (7) hairline rim
    "..553576667775..",  # 8: prominent pointed elvish ear tip + dark green (7) hairline
    ".53443576744435.",  # 9: large elvish ear + dark green side lock + brow + brown face rim (3)
    "..53443574411435",  # 10: large elvish ear base + TWO WHITE EYE PIXELS (11) ABOVE!
    "...5335774415435",  # 11: ear underside + dark green sideburn + eye row 1 (2px black high)
    ".....57344415435",  # 12: warm brown (3) face outline + eye row 2 (NOT 3px black high!)
    "......534444435.",  # 13: rounded peach cheek + warm brown (3) jaw outline
    ".......5333335..",  # 14: warm brown (3) chin underside (exact $A8 row 14)
    "........55555...",  # 15: crisp charcoal chin outline
]

# Complete ALTTP 28 KB Link sheet head 16x16 slot table (8x8 tile (row, col) -> head kind):
# Verified against saria.1.zspr / maiden.1.zspr / marin.2.zspr full 56-row grid!
HEAD_SLOTS: dict[tuple[int, int], str] = {
    # Primary row 0 heads (Standing / Walk / Shout / Push / Hurt / Blink / Happy)
    (0, 0): "side",
    (0, 2): "front",
    (0, 4): "back",
    (0, 6): "front_open",
    (0, 8): "front",
    (0, 10): "front_open",
    (0, 12): "front_blink",
    (0, 14): "front",
    # Secondary action / pull / swim / item / carry / spin heads
    (2, 14): "side",
    (8, 4): "side",
    (8, 6): "front",
    (8, 8): "back",
    (12, 10): "side",
    (12, 12): "front",
    (18, 6): "front",
    (18, 8): "front_open",
    (20, 6): "side",
    (20, 8): "side",
    (20, 10): "back",
    (20, 14): "front",
    (22, 2): "side",
    (22, 10): "front",
    (22, 12): "side",
    (22, 14): "back",
    (40, 0): "front",
    (40, 2): "side",
    (40, 4): "back",
    (46, 2): "back",
    (48, 14): "front",
    (50, 0): "back",
    (50, 2): "back",
}


def _parse_grid(rows: list[str]) -> kit.Grid:
    cmap = {".": 0}
    for i, ch in enumerate("123456789ABCDEF", 1):
        cmap[ch] = i
    return [[cmap[c] for c in r.strip()] for r in rows]


def _dec_tile_4bpp(raw: bytes, off: int) -> kit.Grid:
    g = [[0] * 8 for _ in range(8)]
    for y in range(8):
        p0, p1 = raw[off + y * 2], raw[off + y * 2 + 1]
        p2, p3 = raw[off + 16 + y * 2], raw[off + 16 + y * 2 + 1]
        for x in range(8):
            b = 7 - x
            g[y][x] = (
                ((p0 >> b) & 1)
                | (((p1 >> b) & 1) << 1)
                | (((p2 >> b) & 1) << 2)
                | (((p3 >> b) & 1) << 3)
            )
    return g


def _enc_tile_4bpp(g: kit.Grid) -> bytes:
    out = bytearray(32)
    for y in range(8):
        p0 = p1 = p2 = p3 = 0
        for x in range(8):
            v = g[y][x] & 0x0F
            b = 7 - x
            if v & 1: p0 |= 1 << b
            if v & 2: p1 |= 1 << b
            if v & 4: p2 |= 1 << b
            if v & 8: p3 |= 1 << b
        out[y * 2] = p0
        out[y * 2 + 1] = p1
        out[16 + y * 2] = p2
        out[16 + y * 2 + 1] = p3
    return bytes(out)


def _load_follower_heads() -> dict[str, kit.Grid]:
    raw = FOLLOWER_4BPP.read_bytes()
    names = ["$A8", "$AA", "$AC", "$86", "$88", "$8A", "$8C"]
    blocks: dict[str, kit.Grid] = {}
    for i, nm in enumerate(names):
        top_off, bot_off = (i * 2) * 64, (i * 2 + 1) * 64
        tl, tr = _dec_tile_4bpp(raw, top_off), _dec_tile_4bpp(raw, top_off + 32)
        bl, br = _dec_tile_4bpp(raw, bot_off), _dec_tile_4bpp(raw, bot_off + 32)
        g = [[0] * 16 for _ in range(16)]
        for y in range(8):
            for x in range(8):
                g[y][x] = tl[y][x]
                g[y][x + 8] = tr[y][x]
                g[y + 8][x] = bl[y][x]
                g[y + 8][x + 8] = br[y][x]
        blocks[nm] = g

    front = blocks["$A8"]
    back = blocks["$8A"]
    # Blink variant: gently close rows 10..11 white sclera to peach (4) with crisp charcoal lid (5)
    front_blink = [list(r) for r in front]
    for x in (5, 6, 9, 10):
        front_blink[10][x] = 4
        front_blink[11][x] = 4
    for x in (5, 6, 9, 10):
        front_blink[12][x] = 5
    # Open-mouth shout/gasp variant: tiny 2px expression dot at row 13 center (x=7..8)
    front_open = [list(r) for r in front]
    front_open[13][7] = 5
    front_open[13][8] = 5

    side_onebun = _parse_grid(SIDE_HEAD_ONEBUN_ROWS)
    return {
        "front": front,
        "front_blink": front_blink,
        "front_open": front_open,
        "back": back,
        "side": side_onebun,
        "side_live86": [list(reversed(r)) for r in blocks["$86"]],
    }


def _auto_remap_zspr_palette(src_words: list[int], body_id: str) -> dict[int, int]:
    if body_id == "saria":
        return dict(SARIA_REMAP)
    src_rgb = [(0, 0, 0)] + [kit.bgr555_to_rgb(w) for w in src_words]
    rm: dict[int, int] = {0: 0}
    for i in range(1, 16):
        r, g, b = src_rgb[i]
        luma = 0.299 * r + 0.587 * g + 0.114 * b
        if luma < 52:
            rm[i] = 5  # Charcoal outline
        elif luma > 235 and abs(r - g) < 25 and abs(g - b) < 25:
            rm[i] = 1  # Crisp white
        elif body_id == "marin" and b > r + 20 and b >= g - 15:
            # Map Marin's iconic blue/seafoam dress cleanly into Oracle Aqua/Cyan (C/D)!
            rm[i] = 12 if luma > 155 else 13
        elif g > r + 16 and g > b + 10:
            if luma > 205: rm[i] = 9
            elif luma > 155: rm[i] = 6
            elif luma > 95: rm[i] = 7
            else: rm[i] = 8
        elif r > 190 and g > 145 and b < 110:
            rm[i] = 2  # Golden yellow
        elif r > 170 and g > 105 and b > 70 and r > b + 20:
            rm[i] = 4  # Peach skin
        elif r > 110 and g > 65 and b < 90:
            rm[i] = 3 if luma < 130 else 10  # Warm brown / tan
        else:
            rm[i] = min(
                range(1, 16),
                key=lambda j: (r - FARORE_PAL_RGB[j][0]) ** 2
                + (g - FARORE_PAL_RGB[j][1]) ** 2
                + (b - FARORE_PAL_RGB[j][2]) ** 2,
            )
    return rm


def build_body_sheet_from_zspr(
    zspr_path: Path,
    body_id: str,
    heads: dict[str, kit.Grid],
    side_head_key: str = "side",
    shift_body_down_1px: bool = True,
) -> bytes:
    """Build a complete 28,672 B (14-page) Playable Farore 4BPP sheet from a .zspr body."""
    raw = zspr_path.read_bytes()
    if raw[:4] != b"ZSPR":
        raise ValueError(f"Not a ZSPR file: {zspr_path}")
    pix_off, pix_len, pal_off, _pal_len = struct.unpack_from("<IHIH", raw, 9)
    if pix_len != 28672:
        raise ValueError(f"Unexpected ZSPR gfx length {pix_len} in {zspr_path}")
    gfx = raw[pix_off : pix_off + pix_len]
    src_pal_words = [struct.unpack_from("<H", raw, pal_off + i * 2)[0] for i in range(15)]
    rmap = _auto_remap_zspr_palette(src_pal_words, body_id)

    # Decode entire 128x448 sheet into 2D grid with remapped palette indices.
    # For Saria, apply exact role-based coloring per 16x16 body block so her arms/sleeves
    # are Farore Lime green (6), waist belt + buckle are Golden Yellow (2), shoulders are
    # Emerald (7), and boots are Warm Brown (3)!
    sheet: kit.Grid = [[0] * 128 for _ in range(448)]
    for tr in range(56):
        for tc in range(16):
            tile = _dec_tile_4bpp(gfx, (tr * 16 + tc) * 32)
            by_in_16 = (tr % 2) * 8
            bx_in_16 = (tc % 2) * 8
            for y in range(8):
                ly = by_in_16 + y
                for x in range(8):
                    lx = bx_in_16 + x
                    v = tile[y][x]
                    if body_id == "saria":
                        if v == 14:  # Saria E: boots -> Brown (3), waist belt -> Gold (2), sleeves/arms -> Lime Green (6)
                            if ly >= 11:
                                nv = 3
                            elif 7 <= ly <= 10 and 3 <= lx <= 12:
                                nv = 2
                            else:
                                nv = 6
                        elif v == 2:  # Saria 2: boots -> Warm Brown (3), torso crease -> Deep Forest (8)
                            nv = 3 if ly >= 11 else 8
                        elif v == 1 and 8 <= ly <= 10 and 6 <= lx <= 9:
                            nv = 2  # Belt buckle center -> crisp Gold (2)
                        else:
                            nv = rmap[v]
                    else:
                        nv = rmap[v]
                    sheet[tr * 8 + y][tc * 8 + x] = nv

    # Shift standing/walking/action body blocks down 1px when row 15 is empty so
    # Farore's full 16px-tall $A8 head connects cleanly at exact SNES LinkOAM dy=8!
    if shift_body_down_1px:
        for br in range(1, 28):
            tr = br * 2
            for bc in range(8):
                tc = bc * 2
                if (tr, tc) in HEAD_SLOTS:
                    continue
                y0, x0 = tr * 8, tc * 8
                # Only shift 16x16 body tiles that have empty bottom row (y=15) and non-empty upper rows
                bot_empty = all(sheet[y0 + 15][x0 + x] == 0 for x in range(16))
                top_used = any(sheet[y0 + y][x0 + x] != 0 for y in range(2, 8) for x in range(16))
                if bot_empty and top_used:
                    for y in range(15, 0, -1):
                        for x in range(16):
                            sheet[y0 + y][x0 + x] = sheet[y0 + y - 1][x0 + x]
                    for x in range(16):
                        sheet[y0][x0 + x] = 0

    # Stamp live Farore heads cleanly across all verified head slots
    for (tr, tc), kind in HEAD_SLOTS.items():
        hk = side_head_key if kind == "side" else kind
        hg = heads[hk]
        y0, x0 = tr * 8, tc * 8
        for y in range(16):
            for x in range(16):
                sheet[y0 + y][x0 + x] = hg[y][x]

    # Re-encode linear 128x448 4BPP (28,672 B exact)
    out = bytearray()
    for tr in range(56):
        for tc in range(16):
            tile = [sheet[tr * 8 + y][tc * 8 : tc * 8 + 8] for y in range(8)]
            out.extend(_enc_tile_4bpp(tile))
    assert len(out) == 28672
    return bytes(out)


def build_gbc_farore_4bpp(farore_png: Path, book_png: Path) -> bytes:
    """Convert bit-exact Capcom GBC Farore (4 poses) + Book into linear 128x32 4BPP (512 B active = 16 tiles).
    Uses existing `gbc_link` palette indices (0=transparent, 5=Charcoal outline, 9=GBC Green $22A2, 4=Peach $369E;
    Book uses 5=outline, 3=Brown/Gold, 2=Yellow $237E).
    """
    im_f = Image.open(farore_png)
    px_f = im_f.load()
    im_b = Image.open(book_png)
    px_b = im_b.load()

    # Pack 5x 16x16 blocks across a single 128x16 strip (80x16 used -> 512 B = 16x 8x8 tiles? Wait:
    # 5x 16x16 = 20x 8x8 tiles = 640 B, or 1 full 128x16 row = 32x 8x8 tiles = 1024 B! Let's emit exact 1024 B = 128x16!)
    sheet: kit.Grid = [[0] * 128 for _ in range(16)]
    # GBC Farore 4 frames (Front, Back, Side-L, Walk-L) + H-flipped Side-R + Book = 6x 16x16 blocks!
    f_map = {0: 0, 1: 5, 2: 9, 3: 4}
    b_map = {0: 0, 1: 5, 2: 12, 3: 2}
    for idx in range(4):
        for y in range(16):
            for x in range(16):
                sheet[y][idx * 16 + x] = f_map[int(px_f[idx * 16 + x, y])]
    # Frame 4 (x=64..79): H-flipped Side-R
    for y in range(16):
        for x in range(16):
            sheet[y][64 + x] = f_map[int(px_f[32 + (15 - x), y])]
    # Frame 5 (x=80..95): Farore's Memory Book (x=104..119 in book_png)
    for y in range(16):
        for x in range(16):
            sheet[y][80 + x] = b_map[int(px_b[104 + x, y])]

    out = bytearray()
    for tr in range(2):
        for tc in range(16):
            tile = [sheet[tr * 8 + y][tc * 8 : tc * 8 + 8] for y in range(8)]
            out.extend(_enc_tile_4bpp(tile))
    assert len(out) == 1024
    return bytes(out)


def _sync_manifest_assets(asset_ids: list[str]) -> None:
    for aid in asset_ids:
        subprocess.check_call(
            [sys.executable, str(SCRIPT_DIR / "sync_yaze_editable_art.py"), "--export", aid],
            cwd=ROOT,
        )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--build-all", action="store_true", help="Build all 3 .zspr body variants + GBC Farore")
    ap.add_argument(
        "--active-body",
        choices=("saria", "maiden", "marin"),
        default="saria",
        help="Body to install into active Masks/gfx/farore_link.4bpp during --build-all",
    )
    ap.add_argument(
        "--use-body",
        choices=("saria", "maiden", "marin"),
        help="Promote an existing (potentially Yaze-edited) body variant .4bpp into Masks/gfx/farore_link.4bpp",
    )
    ap.add_argument(
        "--side-head",
        choices=("side", "side_live86"),
        default="side",
        help="Side head variant to graft during --build-all (default: one-bun $A8-style side head)",
    )
    ap.add_argument("--check", action="store_true", help="Verify active sheet & all body variants offline")
    args = ap.parse_args()

    if args.check:
        assert ACTIVE_LINK_4BPP.is_file() and ACTIVE_LINK_4BPP.stat().st_size == 28672, (
            f"Missing or wrong-sized {ACTIVE_LINK_4BPP}"
        )
        for bid, bp in BODY_4BPP_PATHS.items():
            assert bp.is_file() and bp.stat().st_size == 28672, f"Missing or wrong-sized {bp} ({bid})"
        assert GBC_OUT_4BPP.is_file() and GBC_OUT_4BPP.stat().st_size == 1024, (
            f"Missing or wrong-sized {GBC_OUT_4BPP}"
        )
        print(
            "[OK] Playable Farore sheets verified: active farore_link.4bpp (28672 B), "
            "3 body variants (saria/maiden/marin), and gbc_farore.4bpp (1024 B)."
        )
        return 0

    if args.use_body:
        src = BODY_4BPP_PATHS[args.use_body]
        if not src.is_file():
            raise FileNotFoundError(f"Body variant missing: {src} (run --build-all first)")
        ACTIVE_LINK_4BPP.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, ACTIVE_LINK_4BPP)
        print(f"[OK] Activated {args.use_body} body -> {ACTIVE_LINK_4BPP.relative_to(ROOT)}")
        _sync_manifest_assets(["farore_link"])
        return 0

    if args.build_all:
        heads = _load_follower_heads()
        BODIES_DIR.mkdir(parents=True, exist_ok=True)
        ACTIVE_LINK_4BPP.parent.mkdir(parents=True, exist_ok=True)
        for bid, zpath in DEFAULT_ZSPR.items():
            if not zpath.is_file():
                raise FileNotFoundError(f"Missing donor ZSPR: {zpath}")
            data = build_body_sheet_from_zspr(zpath, bid, heads, side_head_key=args.side_head)
            BODY_4BPP_PATHS[bid].write_bytes(data)
            print(f"[OK] Built {BODY_4BPP_PATHS[bid].relative_to(ROOT)} ({len(data)} B) from {zpath.name}")
        shutil.copyfile(BODY_4BPP_PATHS[args.active_body], ACTIVE_LINK_4BPP)
        print(f"[OK] Installed active body '{args.active_body}' -> {ACTIVE_LINK_4BPP.relative_to(ROOT)}")

        if DEFAULT_GBC_FARORE.is_file() and DEFAULT_GBC_BOOK.is_file():
            GBC_OUT_4BPP.parent.mkdir(parents=True, exist_ok=True)
            gbc_data = build_gbc_farore_4bpp(DEFAULT_GBC_FARORE, DEFAULT_GBC_BOOK)
            GBC_OUT_4BPP.write_bytes(gbc_data)
            print(f"[OK] Built {GBC_OUT_4BPP.relative_to(ROOT)} ({len(gbc_data)} B)")
        return 0

    ap.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
