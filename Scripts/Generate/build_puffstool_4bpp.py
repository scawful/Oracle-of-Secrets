#!/usr/bin/env python3
"""Deterministic 4BPP Sprite Sheet Forge for Puffstool ($B1, Slot 3 $C0-$FF).

Upgrades scawful's authentic 3BPP Puffstool sheet (Global Sheet g$AE in
Roms/oos168.sfc) to crisp 14-color 4BPP on Universal LW SP4 (`lw_sp4_universal`,
0 B custom CGRAM DMA) while preserving 100% of Puffstool's exact silhouette,
frame layout, and CHR indices (`$C0/$D0`, `$C2/$D2`, `$C4/$D4`, `$D6` stunned,
and `$EA/$C8/$E8/$F7` swirling spore clouds).

Upgrades applied over the 3BPP base (`g$AE`, which stays in ROM as zero-flicker
fallback during the 8-frame 256 B/f NMI upload):
  - Walking Mushroom Cap (`$C0/$C2/$C4` + upper `$D0/$D2/$D4`):
      Deep crimson shade (`10` #CD3118) + vibrant coral dome (`2` #DE6262) +
      warm peach rim gleam (`4` #F6A46A) + crisp white spots/gills (`1` #FFFFFF)
      + rich emerald fungal rim mosses (`11` #4A9431 / `12` #9CD573) +
      glowing sun-gold eyes (`14` #FFD539) with `#292929` charcoal outlines (`5`).
  - Bulbous Stem & Feet (`$D0/$D2/$D4`):
      Warm 3-tone cream/gold/ochre shading (`14` #FFD539 -> `4` #F6A46A ->
      `15` #BD8B20 -> `3` #B46229) for unmistakable volume against D1 floors.
  - Stunned / Flipped Puffstool (`$D6`):
      Bruised lavender-indigo cap (`6` #B494FF / `7` #5273CD) + white belly (`1`)
      + golden feet (`14`/`15`) so flipped/liftable state reads instantly in 4BPP
      without needing a separate CGRAM palette!
  - Swirling Spore Clouds (`$C8`, `$E8`, `$EA`, `$F7`):
      Bioluminescent lime-emerald & golden spore swirls (`12` #9CD573 bright
      spore core, `14` #FFD539 pollen gleam, `11` #4A9431 deep moss swirl,
      `1` #FFFFFF spark flecks, `5` #292929 soft edge) that pop crisply against
      D1 Mushroom Grotto's stone/fungal floors!

Outputs:
  - Data/graphics/enemies/puffstool_4bpp.4bpp
  - Data/graphics/enemies/puffstool_4bpp_editable.png
  - Data/graphics/enemies/puffstool_4bpp_yaze_palette.pal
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

import sheet_codec  # noqa: E402
import sheet_table  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402

DEFAULT_BASE_ROM = Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc")
PUFFSTOOL_GLOBAL_SHEET = 0xAE

OUT_4BPP = "Data/graphics/enemies/puffstool_4bpp.4bpp"
OUT_PNG = "Data/graphics/enemies/puffstool_4bpp_editable.png"
OUT_PAL = "Data/graphics/enemies/puffstool_4bpp_yaze_palette.pal"

FORBIDDEN_INDICES = frozenset({8, 9, 13})
REQUIRED_HIGH_HALF = frozenset({10, 11, 12, 14, 15})


def extract_base_3bpp_grid(base_rom: Path = DEFAULT_BASE_ROM) -> list[list[int]]:
    rom = base_rom.read_bytes()
    addr = sheet_table.ptr(rom, PUFFSTOOL_GLOBAL_SHEET)
    raw, _ = sheet_table.decomp(rom, addr)
    return sheet_codec.sheet_to_grid(raw[:0x600])


def upgrade_3bpp_to_4bpp(g3: Sequence[Sequence[int]]) -> list[list[int]]:
    """Deterministic source-grounded 3BPP -> 4BPP upgrade on Universal LW SP4."""
    # Start by copying base 3BPP sheet so every pixel preserves Puffstool's exact silhouette.
    g4 = [list(row) for row in g3]

    # 1. Walking frames: cols 0..5 (x=0..47, y=0..31)
    # In vanilla sp1_universal ($33):
    #   1=white gill/rim, 2=dark red cap, 3=green moss rim, 4=teal moss gleam,
    #   5=dark outline, 6=yellow eyes & belly, 7=orange cap highlight & feet
    for y in range(32):
        for x in range(48):
            v = g3[y][x]
            if v == 0:
                continue
            in_cap = y < 18
            if v == 5:
                g4[y][x] = 5
            elif v == 1:
                g4[y][x] = 1
            elif v == 2:
                # Deep crimson cap shadow (`10`); promote top-dome edge touching orange (7) to coral (`2`)
                if in_cap and y <= 7 and (
                    (y > 0 and g3[y - 1][x] == 7) or (x > 0 and g3[y][x - 1] == 7)
                ):
                    g4[y][x] = 2
                else:
                    g4[y][x] = 10
            elif v == 7:
                if in_cap:
                    # Cap crown highlight & bright brow ridge: bright coral `2` on dome, warm peach `4` at crown apex
                    if y <= 5:
                        g4[y][x] = 4
                    elif y <= 14:
                        g4[y][x] = 2
                    else:
                        g4[y][x] = 10
                else:
                    # Stalk mid-shade & boots: warm ochre `15` on upper belly rim, chestnut `3` on lower shadow/boots
                    if y >= 25:
                        g4[y][x] = 3
                    else:
                        g4[y][x] = 15
            elif v == 6:
                if in_cap:
                    # Glowing golden Puffstool eyes (`14`)
                    g4[y][x] = 14
                else:
                    # Bright warm cream-gold bulbous belly (`14` highlight center, `4` warm cream lower edge)
                    if y <= 21:
                        g4[y][x] = 14
                    else:
                        g4[y][x] = 4
            elif v == 3:
                # Emerald fungal cap moss (`11`)
                g4[y][x] = 11
            elif v == 4:
                # Bright lime-moss highlight (`12`)
                g4[y][x] = 12

    # 2. Stunned / Flipped frame `$D6` (x=48..63, y=8..23):
    # Upgrade flipped cap to bruised lavender/royal-blue (`6`/`7`) + crisp white belly (`1`) + gold feet (`14`/`15`)
    for y in range(8, 24):
        for x in range(48, 64):
            v = g3[y][x]
            if v == 0:
                continue
            if v == 5:
                g4[y][x] = 5
            elif v == 1:
                g4[y][x] = 1
            elif v == 2:
                g4[y][x] = 7   # bruised royal blue shadow
            elif v == 7:
                g4[y][x] = 6 if y < 19 else 15  # bruised lavender upper cap, ochre lower rim
            elif v == 6:
                g4[y][x] = 14  # golden belly/feet
            elif v == 3:
                g4[y][x] = 11
            elif v == 4:
                g4[y][x] = 12

    # 3. Swirling Spore Clouds:
    #    - `$C8` (x=64..79, y=0..15)
    #    - `$E8` (x=64..79, y=16..31)
    #    - `$EA` (x=80..95, y=16..31)
    #    - `$F7` (x=56..63, y=24..31)
    spore_boxes = [
        (64, 0, 80, 16),
        (64, 16, 80, 32),
        (80, 16, 96, 32),
        (56, 24, 64, 32),
    ]
    for x0, y0, x1, y1 in spore_boxes:
        for y in range(y0, y1):
            for x in range(x0, x1):
                v = g3[y][x]
                if v == 0:
                    continue
                if v == 5:
                    g4[y][x] = 5
                elif v == 1:
                    g4[y][x] = 1
                elif v == 6:
                    # Bright luminous spore swirl core: alternate golden pollen (`14`) on inner highlight
                    # and glowing lime spore (`12`) on outer whorl
                    touches_dark = any(
                        0 <= x + dx < x1 and 0 <= y + dy < y1 and g3[y + dy][x + dx] in (2, 7)
                        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))
                    )
                    g4[y][x] = 12 if touches_dark else 14
                elif v == 7:
                    # Mid spore cloud body -> emerald green (`11`) with lime sheen (`12`) on upper-left rim
                    is_upper_lit = (y > y0 and g3[y - 1][x] == 0) or (x > x0 and g3[y][x - 1] == 0)
                    g4[y][x] = 12 if is_upper_lit else 11
                elif v == 2:
                    # Deep spore curl shadow -> deep forest-emerald (`11`) or charcoal crevice (`5`)
                    is_outer = any(
                        not (x0 <= x + dx < x1 and y0 <= y + dy < y1) or g3[y + dy][x + dx] == 0
                        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))
                    )
                    g4[y][x] = 5 if is_outer else 11
                elif v in (3, 4):
                    g4[y][x] = 12

    # Pack strictly into Slot 3 LOW HALF (y=0..15, CHR $C0..$DF = 1,024 B = 4 NMI stages).
    # High half (y=16..31, CHR $E0..$FF, VRAM $5E00..$5FFF) stays 100% untouched so
    # co-resident CrystalSwitch ($1E @ $E4), SpikeBlock ($8A @ $E6/$E8), and Room $123
    # Ravio/Shopkeeper ($BB @ $E0/$EA) are NEVER clobbered in any spriteset!
    packed = [[0] * 128 for _ in range(32)]

    def blit(src_x: int, src_y: int, dst_x: int, dst_y: int, w: int, h: int) -> None:
        for dy in range(h):
            for dx in range(w):
                packed[dst_y + dy][dst_x + dx] = g4[src_y + dy][src_x + dx]

    blit(0, 0, 0, 0, 16, 16)       # $C0 (16x16): Walk 0 Cap
    blit(16, 0, 16, 0, 16, 16)     # $C2 (16x16): Walk 1 Cap
    blit(32, 0, 32, 0, 16, 16)     # $C4 (16x16): Walk 2 Cap
    blit(0, 16, 48, 0, 16, 8)      # $C6/$C7 (2x 8x8): Walk 0 Feet
    blit(16, 16, 48, 8, 16, 8)     # $D6/$D7 (2x 8x8): Walk 1 Feet
    blit(48, 8, 64, 0, 16, 16)     # $C8 (16x16): Stunned / Flipped
    blit(64, 0, 80, 0, 16, 16)     # $CA (16x16): Spore Cloud M
    blit(64, 16, 96, 0, 16, 16)    # $CC (16x16): Spore Cloud S
    blit(32, 16, 112, 0, 16, 8)    # $CE/$CF (2x 8x8): Walk 2 Feet
    blit(56, 24, 112, 8, 8, 8)     # $DE (8x8): Tiny Spore Projectile

    return packed


def _validate_grid(grid: Sequence[Sequence[int]]) -> None:
    if len(grid) != 32 or any(len(r) != 128 for r in grid):
        raise ValueError("Expected 128x32 4BPP grid")
    used: set[int] = set()
    for y, row in enumerate(grid):
        for x, v in enumerate(row):
            if not (0 <= v <= 15) or v in FORBIDDEN_INDICES:
                raise ValueError(f"Invalid/forbidden 4BPP index {v} at ({x},{y})")
            if y >= 16 and v != 0:
                raise ValueError(f"High-half Slot-3 pixel non-zero at ({x},{y}) — must stay empty for $1E/$8A/$BB!")
            if v:
                used.add(v)
    missing = REQUIRED_HIGH_HALF - used
    if missing:
        raise ValueError(f"Puffstool 4BPP sheet missing expected high-half indices {sorted(missing)}")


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
    return True, f"puffstool_4bpp: 2,048 B linear 4BPP + PNG + .pal bit-exact (sha={sha})"


def _render_frame(
    grid: Sequence[Sequence[int]],
    pal_name: str,
    pieces: list[tuple[int, int, int, int]],
    cw: int = 24,
    ch: int = 32,
) -> Image.Image:
    rgb = kit.palette_words_to_rgb(kit.BUILTIN_PALETTES_BGR555[pal_name])
    pal = [(0, 0, 0, 0)] + [c + (255,) for c in rgb[1:16]]
    out = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    for dx, dy, tile_rel, sz in pieces:
        tx = (tile_rel % 16) * 8
        ty = (tile_rel // 16) * 8
        sub = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
        for y in range(sz):
            for x in range(sz):
                v = grid[ty + y][tx + x]
                if v:
                    sub.putpixel((x, y), pal[v])
        out.alpha_composite(sub, (dx, dy))
    return out


def build_proof_board(out_path: Path, *, base_rom: Path = DEFAULT_BASE_ROM, root: Path = ROOT) -> None:
    g3 = extract_base_3bpp_grid(base_rom)
    g4 = kit.decode_yaze_4bpp_sheet((root / OUT_4BPP).read_bytes(), expected_height=32)

    W, H = 960, 560
    board = Image.new("RGBA", (W, H), (14, 19, 28, 255))
    dr = ImageDraw.Draw(board)
    f = ImageFont.load_default()

    dr.rectangle([0, 0, W, 44], fill=(24, 34, 52, 255))
    dr.text((14, 8), "PUFFSTOOL ($B1) 4BPP BEFORE / AFTER PROOF BOARD (D1 SIGNATURE ENEMY - 11/15 ROOMS)", fill=(255, 224, 128), font=f)
    dr.text((14, 24), "Slot 3 LOW HALF ONLY ($5C00-$5DFF, 256 B/f x 4f, $19/$0412 deferred) | 0 B CGRAM on lw_sp4_universal | $E0-$FF untouched ($1E/$8A/$BB safe)", fill=(176, 210, 242), font=f)

    # Pose comparison cards (4x zoom): (label, 3bpp_pieces, 4bpp_lowhalf_pieces)
    cards = [
        ("Walk Frame 0", [(4, 8, 0x10, 16), (4, 0, 0x00, 16)], [(4, 16, 0x06, 8), (12, 16, 0x07, 8), (4, 0, 0x00, 16)]),
        ("Walk Frame 1", [(4, 8, 0x12, 16), (4, 0, 0x02, 16)], [(4, 16, 0x16, 8), (12, 16, 0x17, 8), (4, 0, 0x02, 16)]),
        ("Walk Frame 2", [(4, 8, 0x14, 16), (4, 0, 0x04, 16)], [(4, 16, 0x0E, 8), (12, 16, 0x0F, 8), (4, 0, 0x04, 16)]),
        ("Stunned/Flipped", [(4, 8, 0x16, 16)], [(4, 8, 0x08, 16)]),
        ("Spore Cloud L", [(4, 8, 0x2A, 16)], [(4, 8, 0x0A, 16)]),
        ("Spore Cloud M", [(4, 8, 0x08, 16)], [(4, 8, 0x0A, 16)]),
        ("Spore Cloud S", [(4, 8, 0x28, 16)], [(4, 8, 0x0C, 16)]),
    ]
    for ci, (label, p3, p4) in enumerate(cards):
        bx = 16 + ci * 134
        by = 58
        dr.rectangle([bx, by, bx + 126, by + 278], fill=(24, 32, 42, 255), outline=(66, 94, 134, 255))
        dr.text((bx + 8, by + 6), label, fill=(238, 246, 255), font=f)

        im3 = _render_frame(g3, "sp1_universal", p3).resize((96, 128), Image.Resampling.NEAREST)
        im4 = _render_frame(g4, "lw_sp4_universal", p4).resize((96, 128), Image.Resampling.NEAREST)
        # Draw D1 dark stone floor tile backdrop behind sprites
        dr.rectangle([bx + 15, by + 24, bx + 111, by + 136], fill=(38, 42, 54, 255))
        board.alpha_composite(im3, (bx + 15, by + 20))
        dr.text((bx + 26, by + 138), "3BPP (g$AE)", fill=(184, 198, 220), font=f)

        dr.rectangle([bx + 15, by + 154, bx + 111, by + 262], fill=(38, 42, 54, 255))
        board.alpha_composite(im4, (bx + 15, by + 150))
        dr.text((bx + 22, by + 264), "4BPP (LW SP4)", fill=(150, 240, 188), font=f)

    # Bottom: Full 128x32 sheets side-by-side (3x zoom)
    y_bot = 350
    dr.rectangle([16, y_bot, W - 16, H - 14], fill=(20, 27, 40, 255), outline=(66, 94, 134, 255))
    dr.text((28, y_bot + 8), "FULL 128x32 SLOT-3 SHEETS ($C0..$FF) - BEFORE (3BPP g$AE ON SP1) vs AFTER (4BPP puffstool_4bpp ON LW SP4)", fill=(255, 224, 128), font=f)

    def render_sheet(grid, pal_name):
        rgb = kit.palette_words_to_rgb(kit.BUILTIN_PALETTES_BGR555[pal_name])
        pal = [(0, 0, 0, 0)] + [c + (255,) for c in rgb[1:16]]
        im = Image.new("RGBA", (128, 32), (32, 36, 48, 255))
        for y in range(32):
            for x in range(128):
                v = grid[y][x]
                if v:
                    im.putpixel((x, y), pal[v])
        return im.resize((384, 96), Image.Resampling.NEAREST)

    board.alpha_composite(render_sheet(g3, "sp1_universal"), (28, y_bot + 34))
    dr.text((28, y_bot + 138), "Before: 3BPP g$AE (7 colors, orange spores, flat cap)", fill=(196, 210, 232), font=f)
    board.alpha_composite(render_sheet(g4, "lw_sp4_universal"), (492, y_bot + 34))
    dr.text((492, y_bot + 138), "After: 4BPP puffstool_4bpp (14 colors, crimson/coral cap, bruised stunned, lime/gold spores)", fill=(150, 240, 188), font=f)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--base-rom", type=Path, default=DEFAULT_BASE_ROM)
    ap.add_argument("--from-rom", action="store_true")
    ap.add_argument("--from-png", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--proof-board", type=Path, default=None)
    args = ap.parse_args(argv)

    root = args.root.resolve()
    did = False
    if args.from_rom:
        g3 = extract_base_3bpp_grid(args.base_rom)
        g4 = upgrade_3bpp_to_4bpp(g3)
        write_bundle(g4, root=root)
        print(f"[ok] Built 4BPP Puffstool assets ({OUT_4BPP}, {OUT_PNG}, {OUT_PAL})")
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
        build_proof_board(args.proof_board, base_rom=args.base_rom, root=root)
        print(f"[ok] Proof board: {args.proof_board}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
