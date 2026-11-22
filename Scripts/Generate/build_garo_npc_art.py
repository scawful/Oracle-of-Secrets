#!/usr/bin/env python3
"""Generate, verify, and Yaze round-trip the 4BPP Bank $6B Desert Garo NPC art.

Extracts 8 literal 16x16 blocks (32 Tile8s, 1,024 B) directly from the canonical
in-repo Garo Master sheet (`Masks/gfx/garo_master.4bpp`, Herowho's Garo Master
`garomaster.1.zspr`) using Herowho's Desert Cloak Palette 4 remapped cleanly
onto Light World Universal OAM Palette 4 (LW SP-4, `$1BD272`, OAM attr `$29` /
`$69` H-flip — zero CGRAM writes, automatic Day/Night tinting, zero palette
clash with GoronCast SP-6, PunchingGoron/MirrorShield SP-5, Epona/KoRL SP-3,
or Link SP-7).

VRAM layout (OW $36 Slot 0 bottom `$5200-$53FF`, CHR `$20-$3F`, 4 x 256 B NMI):
  - Cols  0..1 ($20): head_down    — literal r0c1 (x=16, y=0)  pointed gold hood
  - Cols  2..3 ($22): head_side    — literal r0c0 (x=0,  y=0)  side hood (H-flip=L)
  - Cols  4..5 ($24): head_up      — literal r0c2 (x=32, y=0)  back hood
  - Cols  6..7 ($26): body_down    — literal r1c3 (x=48, y=16) front desert cloak / kneel
  - Cols  8..9 ($28): body_side    — literal r1c1 (x=16, y=16) side stalking stride
  - Cols 10..11($2A): body_up      — literal r2c1 (x=16, y=32) back desert cloak
  - Cols 12..13($2C): body_lunge   — literal r1c5 (x=80, y=16) flared battle/lunge cloak
  - Cols 14..15($2E): flame_vanish — literal centered flame from (x=88..103, y=144..159)

Usage:
  python3 Scripts/Generate/build_garo_npc_art.py [--check] [--export-editable]
  python3 Scripts/Generate/build_garo_npc_art.py --from-ref [PATH]
  python3 Scripts/Generate/build_garo_npc_art.py --from-png PATH
  python3 Scripts/Generate/build_garo_npc_art.py --from-yaze-4bpp PATH
  python3 Scripts/Generate/build_garo_npc_art.py --preview OUT.png
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))
import yaze_4bpp_kit as kit  # noqa: E402

OUT_DIR = ROOT / "Data/graphics/npcs"
OUT_4BPP = OUT_DIR / "garo_npc.4bpp"
OUT_EDITABLE_PNG = OUT_DIR / "garo_npc_editable.png"
OUT_YAZE_4BPP = OUT_DIR / "garo_npc_yaze_4bpp.bin"
OUT_YAZE_PAL = OUT_DIR / "garo_npc_yaze_palette.pal"
DEFAULT_REF_4BPP = ROOT / "Masks/gfx/garo_master.4bpp"

SHEET_W = 128
SHEET_H = 32       # Full 128x32 Yaze GraphicsScratchView page (bottom 16px transparent gutter)
COMPILED_BYTES = 1024  # Exact 32 Tile8s (rows 0..15 -> VRAM $5200-$53FF)

LW_SP4_WORDS: tuple[int, ...] = kit.BUILTIN_PALETTES_BGR555["lw_sp4_universal"]
# Match sync_yaze_editable_art._primary_strip_palette preferred indices so both
# build_garo_npc_art.py --check and sync_yaze_editable_art.py --check agree bit-exact.
ALLOWED_INDICES: tuple[int, ...] = tuple(range(16))

# Semantic color map from Herowho Garo Master Palette 4 (Desert Cloak) -> LW Global SP-4.
# Uses only unique-color SP-4 indices (1,2,3,4,5,6,10,11,12,14,15) so PNG RGB round-trip
# is 100% lossless without touching duplicate indices (8,9,13).
P4_TO_LW_SP4: dict[int, int] = {
    0: 0,    # transparent
    1: 1,    # $7FFF white -> C1 ($7FFF EXACT)
    2: 14,   # $237E bright gold hood/trim -> C14 ($1F5F bright gold-yellow)
    3: 15,   # $11B7 warm gold-ochre shade -> C15 ($1237 desert gold-ochre)
    4: 4,    # $369E sandstone -> C4 ($369E EXACT)
    5: 5,    # $14A5 dark outline/eye void -> C5 ($14A5 EXACT)
    6: 4,    # $01FF warm orange-gold highlight -> C4 ($369E warm sandstone)
    7: 10,   # $1078 crimson cloak trim -> C10 ($0CD9 deep scarlet)
    8: 4,    # $3D97 tan -> C4 ($369E)
    9: 3,    # $0D30 deep desert cloak brown -> C3 ($1596 desert brown)
    10: 15,  # $11B7 mid ochre-brown cloak -> C15 ($1237 ochre, preserves 2-tone cloak)
    11: 11,  # $0A4A dark green -> C11 ($1A49)
    12: 12,  # $3B68 olive -> C12 ($3B53)
    13: 2,   # $567E rose accent -> C2 ($319B)
    14: 10,  # $1872 dark burgundy -> C10 ($0CD9)
    15: 6,   # $7A18 spectral violet -> C6 ($7E56 lavender-violet)
}

# Literal 16x16 source crops (src_x, src_y) inside Masks/gfx/garo_master.4bpp (128x448).
GARO_MASTER_BLOCKS: tuple[tuple[str, int, int, int], ...] = (
    ("head_down",  0,   16,  0),   # CHR $20: r0c1 front hooded head
    ("head_side",  16,   0,  0),   # CHR $22: r0c0 side hooded head (right; H-flip=left)
    ("head_up",    32,  32,  0),   # CHR $24: r0c2 back hooded head
    ("body_down",  48,  48, 16),   # CHR $26: r1c3 front desert cloak (idle / walk / kneel)
    ("body_side",  64,  16, 16),   # CHR $28: r1c1 side stalking stride cloak
    ("body_up",    80,  16, 32),   # CHR $2A: r2c1 back desert cloak
    ("body_lunge", 96,  80, 16),   # CHR $2C: r1c5 flared battle/lunge cloak stance
)

# Centered roaring flame burst extracted from (x=88..103, y=144..159) of garo_master.4bpp:
# strips Herowho's hood remnant (indices 5/9/10) in rows 0..7 and keeps pure 3-tone fire
# (white C1 -> bright gold C14 -> fiery scarlet C10) with two clean rising flame peaks.
FLAME_SRC_X = 88
FLAME_SRC_Y = 144
FLAME_MAP: dict[int, int] = {0: 0, 1: 1, 2: 14, 6: 10, 7: 10}
FLAME_PEAK_PATCH: tuple[tuple[int, int, int], ...] = (
    (2, 8, 10),
    (3, 7, 10), (3, 8, 14),
    (4, 6, 10), (4, 7, 14), (4, 8, 14), (4, 9, 10),
    (5, 5, 10), (5, 6, 14), (5, 7, 14), (5, 8, 1), (5, 9, 14), (5, 10, 10),
    (6, 7, 14), (6, 8, 1), (6, 9, 14),
    (7, 8, 1), (7, 9, 14),
)


def _decode_4bpp_sheet(raw: bytes, tiles_w: int = 16) -> kit.Grid:
    ntiles = len(raw) // 32
    tiles_h = (ntiles + tiles_w - 1) // tiles_w
    return kit.decode_yaze_4bpp_sheet(raw, expected_height=tiles_h * 8)


def _strip_palette_rgb(grid: kit.Grid) -> list[kit.Rgb]:
    used = {v for row in grid for v in row if v != 0}
    preferred = used | (set(ALLOWED_INDICES) - {0, 9, 13})
    return kit.make_unique_strip_palette(LW_SP4_WORDS, preferred_indices=preferred)


def slice_from_reference(ref_path: Path = DEFAULT_REF_4BPP) -> kit.Grid:
    """Extract the 8 x 16x16 Garo NPC blocks directly from Masks/gfx/garo_master.4bpp."""
    raw = ref_path.read_bytes()
    if len(raw) != 28672:
        raise ValueError(f"Expected 28,672 B Link/Garo Master 4BPP sheet, got {len(raw)} B: {ref_path}")
    src = _decode_4bpp_sheet(raw, tiles_w=16)
    grid = kit.new_grid(SHEET_W, SHEET_H)

    for _name, dst_x, src_x, src_y in GARO_MASTER_BLOCKS:
        for py in range(16):
            for px in range(16):
                grid[py][dst_x + px] = P4_TO_LW_SP4[src[src_y + py][src_x + px]]

    # Block 7 (CHR $2E, x=112..127): centered vanish-in-flame burst
    for py in range(6, 16):
        for px in range(16):
            v = src[FLAME_SRC_Y + py][FLAME_SRC_X + px]
            if v in FLAME_MAP:
                grid[py][112 + px] = FLAME_MAP[v]
    for py, px, val in FLAME_PEAK_PATCH:
        grid[py][112 + px] = val

    return grid


def validate_grid(grid: kit.Grid) -> bytes:
    """Validate 128x32 bounds, transparent bottom gutter, and compile to exact 1,024 B 4BPP."""
    return kit.sheet_to_linear_4bpp(
        grid,
        compiled_bytes=COMPILED_BYTES,
        allowed_indices=ALLOWED_INDICES,
        strict_padding=True,
    )


def write_outputs(grid: kit.Grid) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    compiled = validate_grid(grid)
    assert len(compiled) == COMPILED_BYTES
    yaze_bin = kit.encode_yaze_4bpp_sheet(grid)
    assert len(yaze_bin) == 2048
    OUT_4BPP.write_bytes(compiled)
    OUT_YAZE_4BPP.write_bytes(yaze_bin)
    OUT_YAZE_PAL.write_bytes(kit.encode_bgr555_pal(LW_SP4_WORDS))
    kit.save_editable_png(grid, OUT_EDITABLE_PNG, _strip_palette_rgb(grid), include_strip=True)


def check_outputs(expected_grid: kit.Grid) -> int:
    expected_compiled = validate_grid(expected_grid)
    expected_yaze_bin = kit.encode_yaze_4bpp_sheet(expected_grid)
    expected_pal = kit.encode_bgr555_pal(LW_SP4_WORDS)
    failures: list[str] = []

    if not OUT_4BPP.is_file() or OUT_4BPP.read_bytes() != expected_compiled:
        failures.append(OUT_4BPP.name)
    if not OUT_YAZE_4BPP.is_file() or OUT_YAZE_4BPP.read_bytes() != expected_yaze_bin:
        failures.append(OUT_YAZE_4BPP.name)
    if not OUT_YAZE_PAL.is_file() or OUT_YAZE_PAL.read_bytes() != expected_pal:
        failures.append(OUT_YAZE_PAL.name)
    if not OUT_EDITABLE_PNG.is_file():
        failures.append(OUT_EDITABLE_PNG.name)
    else:
        dec = kit.decode_editable_png(
            OUT_EDITABLE_PNG, SHEET_H, fallback_palette_rgb=_strip_palette_rgb(expected_grid)
        )
        if dec != expected_grid:
            failures.append(f"{OUT_EDITABLE_PNG.name} (round-trip mismatch)")

    if failures:
        print("[!] Garo NPC art check failed:", ", ".join(failures), file=sys.stderr)
        return 1
    print(
        "[ok] Garo NPC 4BPP (1,024 B, 8x 16x16) + editable PNG + Yaze .bin/.pal parity verified (LW SP-4)"
    )
    return 0


def render_preview(grid: kit.Grid, out_path: Path, scale: int = 4) -> None:
    """Render assembled 4x preview matching runtime GaroDuel_Draw OAM poses."""
    from PIL import Image, ImageDraw

    pal_rgb = kit.palette_words_to_rgb(LW_SP4_WORDS)

    def blit_16x16(canvas: Image.Image, col_block: int, ox: int, oy: int, hflip: bool = False) -> None:
        sx0 = col_block * 16
        for py in range(16):
            for px in range(16):
                sx = sx0 + ((15 - px) if hflip else px)
                v = grid[py][sx]
                if v:
                    canvas.putpixel((ox + px, oy + py), (*pal_rgb[v], 255))

    poses = [
        ("Idle Down",   0, 3, 0, 8, False, False),
        ("Stride R",    1, 4, 0, 8, False, False),
        ("Stride L",    1, 4, 0, 8, True,  True),
        ("Back Up",     2, 5, 0, 8, False, False),
        ("Battle/Lunge",0, 6, 0, 8, False, False),
        ("Kneel",       0, 3, 4, 8, False, False),
        ("Flame Vanish",-1,7, 0, 6, False, False),
    ]
    cw, ch = 24, 30
    nat = Image.new("RGBA", (len(poses) * cw, ch), (206, 174, 100, 255))
    for i, (_lbl, hblk, bblk, hy, by, hhf, bhf) in enumerate(poses):
        ox = i * cw + 4
        blit_16x16(nat, bblk, ox, by + 2, bhf)
        if hblk >= 0:
            blit_16x16(nat, hblk, ox, hy + 2, hhf)

    big = nat.resize((nat.width * scale, nat.height * scale), Image.NEAREST)
    board = Image.new("RGBA", (big.width + 16, big.height + 36), (26, 22, 18, 255))
    board.paste(big, (8, 20))
    draw = ImageDraw.Draw(board)
    draw.text((8, 4), "Desert Garo NPC (Bank $6B, VRAM $5200-$53FF, LW Global SP-4)", fill=(250, 232, 168, 255))
    for i, (lbl, *_rest) in enumerate(poses):
        draw.text((8 + i * cw * scale + 4, big.height + 22), lbl, fill=(235, 235, 235, 255))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="Verify all outputs match bit-exact")
    ap.add_argument("--export-editable", action="store_true", help="Re-export editable PNG/.bin/.pal from compiled .4bpp")
    ap.add_argument("--from-ref", nargs="?", const=str(DEFAULT_REF_4BPP), help="Rebuild from garo_master.4bpp")
    ap.add_argument("--from-png", type=Path, help="Import edited 16-color indexed PNG")
    ap.add_argument("--from-yaze-4bpp", type=Path, help="Import edited 2048 B Yaze 4BPP .bin")
    ap.add_argument("--preview", type=Path, help="Render assembled 4x preview PNG")
    args = ap.parse_args(argv)

    if args.from_png is not None:
        grid = kit.decode_editable_png(
            args.from_png, SHEET_H, fallback_palette_rgb=kit.palette_words_to_rgb(LW_SP4_WORDS)
        )
        write_outputs(grid)
    elif args.from_yaze_4bpp is not None:
        raw_bin = args.from_yaze_4bpp.read_bytes()
        grid = kit.decode_yaze_4bpp_sheet(raw_bin, expected_height=SHEET_H)
        write_outputs(grid)
    elif args.export_editable:
        grid = kit.linear_4bpp_to_sheet(OUT_4BPP.read_bytes(), sheet_height=SHEET_H)
        write_outputs(grid)
    else:
        ref = Path(args.from_ref) if args.from_ref else DEFAULT_REF_4BPP
        grid = slice_from_reference(ref)
        if args.check:
            rc = check_outputs(grid)
            if args.preview:
                render_preview(grid, args.preview)
            return rc
        write_outputs(grid)

    if args.preview:
        render_preview(grid, args.preview)
    return check_outputs(grid)


if __name__ == "__main__":
    raise SystemExit(main())
