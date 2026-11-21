#!/usr/bin/env python3
"""Yaze-editable 4BPP Sea Zora + Shipyard Docker Cast (Bank $67, Slot 1 CHR $40-$7F).

Generates and verifies:
  - Data/graphics/npcs/sea_zora_cast.4bpp            (2,048 B linear 128x32)
  - Data/graphics/npcs/sea_zora_cast_yaze_4bpp.bin    (2,048 B linear 128x32)
  - Data/graphics/npcs/sea_zora_cast_yaze_palette.pal (32 B LW SP2 BGR555)
  - Data/graphics/npcs/sea_zora_cast_editable.png     (128x40 PNG + swatch strip)

All 5 waterfront / shrine roles share Oracle's existing universal LW SP2
palette (`kit.BUILTIN_PALETTES_BGR555["lw_sp2_universal"]`, OAM Pal 2 attr
$25 / $65 H-flip):
  - Indices 1..7   : Sea Zora seafoam/mint/aqua/periwinkle/cobalt/charcoal/white
  - Indices 11,12,14,15 (+ shared 1,5): Indigo-Go fishbone guitar & MC Shipyard Docker
  - Unused indices 8,9,13: skipped so strip-mode PNG round-trips bit-exact.

Tile Map (16x4 = 64 tiles, CHR $40-$7F, Slot 1 VRAM $5400-$57FF):
  - Cols  0..1 , Rows 0..2 : Sub $07 Tall Zora Elder Front core (16x21) + $70 fin wing
  - Cols  2..3 , Rows 0..2 : Sub $07 Tall Zora Elder Side (16x21)
  - Cols  4..5 , Rows 0..2 : Sub $08 Indigo-Go Guitarist body (16x22) + $71/$72 neck + $73/$74 F1 strum
  - Cols  6..7 , Rows 0..2 : Sub $09 Sea Zora Citizen Front (16x20)
  - Cols  8..9 , Rows 0..2 : Sub $09 Sea Zora Citizen Side (16x20)
  - Cols 10..11, Rows 0..2 : Sub $0A Deep-Sea Sentinel Patrol Front (14x24)
  - Cols 12..13, Rows 0..1 : Sub $0A Swimmer pose (16x14) + $75 tail fin (22x14)
  - Cols 12..13, Rows 2..3 : Sub $0B MC Shipyard Docker Front torso ($6C/$7C) + $76-$7B cap/arms/boots (28x32)
  - Cols 14..15, Rows 0..3 : Sub $0B MC Shipyard Docker Side ($4E/$6E, 16x32)
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
import yaze_4bpp_kit as kit  # noqa: E402

OUT_DIR = ROOT / "Data/graphics/npcs"
OUT_4BPP = OUT_DIR / "sea_zora_cast.4bpp"
OUT_YAZE_4BPP = OUT_DIR / "sea_zora_cast_yaze_4bpp.bin"
OUT_YAZE_PAL = OUT_DIR / "sea_zora_cast_yaze_palette.pal"
OUT_EDITABLE_PNG = OUT_DIR / "sea_zora_cast_editable.png"

SHEET_W = 128
SHEET_H = 32
SP2_WORDS = kit.BUILTIN_PALETTES_BGR555["lw_sp2_universal"]
SP2_RAW_RGB = kit.palette_words_to_rgb(SP2_WORDS)
ALLOWED_INDICES = (0, 1, 2, 3, 4, 5, 6, 7, 10, 11, 12, 14, 15)
STRIP_RGB = kit.make_unique_strip_palette(
    SP2_WORDS,
    preferred_indices=(1, 2, 3, 4, 5, 6, 7, 10, 11, 12, 14, 15),
)

LEGEND = {ch: idx for idx, ch in enumerate(".123456789ABCDEF")}

BUILTIN_SHEET_ASCII: tuple[str, ...] = (
    "......5555............55555.........5555.............5366355.......555366335........5......5.........55555................555...",
    ".....536635.........55366335.......536635...........536666325.....53366666635......5655..5565.......53366355..............515...",
    "....53666635.......5366666635.....53666635.........5366666635....5366663366635.....5363553635......5366666665555.......555515...",
    "...5366666635.....536663366635...5366666635.......533666666635..56633333366665......53222235......53666333666366.....5511155155.",
    "..533666666635...5363333366665..536666666335......533666666635..566333633336665......536635.......56666333363333....51111111515.",
    "..533666666635...56333633336665.536666666335.....56336666666335.563332662332235.....53666635.....566633336333332...5F5111115155.",
    ".54334444444335.544332442332235.3344444443345....54333444443335.533332342335145....5344444435....532233244233222..5FFFFFFFFF555.",
    ".54333444443335.543332342335145.3334444433345....53232233223235.5335523323455445..533444444435...541533243232333..5FFFFFFFFFFFF5",
    ".53232233223235.54335233234554453232233223235....53235144153235..55..5323343435...533444444435..5445543233223344.5F5FFFF555FFFF5",
    ".53235144153235.5335.5323343435.3235144153235....53235544553235......532333325...54334444444335..534343323224322.5F555FFFF5FFFF5",
    ".53235544553235.535..532333325..3235544553235....523234444322225......5422225....54333444443335...55333353224432FFFF15FF55FFFFF5",
    ".52323444432325..5....5322225...2323444432325...5232322332232325......52444435...53232233223235.....5555.5243444FF5FFFFFFFFFFFF5",
    ".54332233223445.......54333345..B33223325BB45...5432233223422245....5524432445...53235144153235...........5435555FFFFFFFFFFFFF55",
    ".54234322343245.......52342345..15B43251.52B5...532442444442325.....5424323445...53235544553235............55...FFF1FFFFFFF55BC5",
    "5432244444422345.....522342345..5.1BBC..544235...5233244443245.......523323335...52323444432225.................5F5FFFFFF5BB5515",
    "2332534444352332.....54233225...21.1C.C52332325...522234432225......52233233245..54332233222345.................5FFFFFFF5BCC51F5",
    "5335.534435.5335......5233245...2B55.CBCB5234245..5332533223445....542325555345..54322322332235.55FFFFFFFFFFFF55555555BCCCCB5FF5",
    ".55.54233245.55.......5322345...222B5.5.5.522555..5445.55233345....54325....555..5324423344555..FFFFF5FFFF5FFFFF55BCCCCCCCCCB555",
    "...5433223345..........53345....52445..55.525......55....53445.....53335..........553323445.....5FF555FFFF555FF55BBCCCCC5CCCB555",
    "...5433553345..........53445....552335.1.5B5..............555.......555.............522332255...5FF51FFFFFF15FF5.555BBCCB5CCCB55",
    "....555..555............555......552255B1.15.......................................53325534435..5FFFFF5FF5FFFFF5.51155BB5BCCCB55",
    "...................................55555555........................................5445..53445..5FFFFFFFFFFFFFF5..5FF11555BBCBB5",
    "....................................................................................55...53355..5FFF1FF55FF1FFF5.5FFFFF5BBBBBBB5",
    "..........................................................................................55....55FFF5FFFF5FFF55..55FFFF5BBBBBB5",
    "...........5...5.....534B332233255B45...55555.............555..........5...5BBCC55BCCC5EE5CCCB55C55555FFFF55555C..555555BBBCCBB5",
    "..........5.5..5......5325B43251.5CB5...666635............515..........5...555BB55BBBBB55BBBBB55CCC5515555155CCC555BB555BCCCCBB5",
    "......55..5.5..5.....5325.1BBC..1555355533225.............515.............5F115555BBBBBEEBBBBB55CBBBC511115CBBBC55555B555BCCCCB5",
    "......54.551.5.5.....55521.1C.C52254424522335........5111155155...........5FFF15..5CCB5555BCC5..B5B55C5115C55B5B5CC5B55555BCCCB5",
    ".......55....5.5........2B55.CBC5544355532225.......51111111515...........5FFFF5..5BBB5..5BBB5..555B5CC55CC5B55555555.....5555B5",
    ".........5115152........223B5.5.5233525523225......551111115155.......55...5F555...555....555...55B55CC55CC55B55.55..........5F5",
    "..........55512B........52225..552225...232445....55F511115F555......5CC....55C5...5F5....5F5...5BB555C55C555BB5............5FF5",
    ".............542........524325.1.5B5....223335....5FFFFFFFFFF5.....5CCCC.....55C....5......5....55CCCC5555CCCC55.............555",
)


def builtin_sheet_grid() -> list[list[int]]:
    """Decode built-in 128x32 ASCII art into a 32x128 4BPP pixel index matrix."""
    assert len(BUILTIN_SHEET_ASCII) == SHEET_H
    grid: list[list[int]] = []
    for row in BUILTIN_SHEET_ASCII:
        assert len(row) == SHEET_W
        vals = [LEGEND[ch] for ch in row]
        assert all(v in ALLOWED_INDICES for v in vals)
        grid.append(vals)
    return grid


def write_outputs(grid: list[list[int]]) -> None:
    """Write compiled .4bpp, Yaze 4bpp .bin, LW SP2 .pal, and Yaze-editable PNG."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    raw = kit.sheet_to_linear_4bpp(
        grid,
        compiled_bytes=2048,
        allowed_indices=ALLOWED_INDICES,
        strict_padding=True,
    )
    assert len(raw) == 2048
    OUT_4BPP.write_bytes(raw)
    OUT_YAZE_4BPP.write_bytes(raw)
    OUT_YAZE_PAL.write_bytes(kit.encode_bgr555_pal(SP2_WORDS))
    kit.save_editable_png(grid, OUT_EDITABLE_PNG, STRIP_RGB, include_strip=True)


def check_outputs(expected_grid: list[list[int]]) -> int:
    """Verify bit-exact parity across compiled .4bpp, .bin, .pal, and editable PNG."""
    expected_raw = kit.sheet_to_linear_4bpp(
        expected_grid,
        compiled_bytes=2048,
        allowed_indices=ALLOWED_INDICES,
        strict_padding=True,
    )
    expected_pal = kit.encode_bgr555_pal(SP2_WORDS)
    failures: list[str] = []
    if not OUT_4BPP.is_file() or OUT_4BPP.read_bytes() != expected_raw:
        failures.append(OUT_4BPP.name)
    if not OUT_YAZE_4BPP.is_file() or OUT_YAZE_4BPP.read_bytes() != expected_raw:
        failures.append(OUT_YAZE_4BPP.name)
    if not OUT_YAZE_PAL.is_file() or OUT_YAZE_PAL.read_bytes() != expected_pal:
        failures.append(OUT_YAZE_PAL.name)
    if not OUT_EDITABLE_PNG.is_file():
        failures.append(OUT_EDITABLE_PNG.name)
    else:
        dec = kit.decode_editable_png(OUT_EDITABLE_PNG, SHEET_H, fallback_palette_rgb=STRIP_RGB)
        if dec != expected_grid:
            failures.append(f"{OUT_EDITABLE_PNG.name} (round-trip mismatch)")
    if failures:
        print("[!] Sea Zora Cast check failed:", ", ".join(failures), file=sys.stderr)
        return 1
    print("[ok] Sea Zora Cast 4BPP + editable PNG + LW SP2 .bin/.pal parity verified (2048 B)")
    return 0


def render_preview(grid: list[list[int]], out_path: Path) -> None:
    """Render an assembled 4x OAM preview matching runtime SeaZoraCast_Draw."""
    from PIL import Image, ImageDraw

    def blit_tile(canvas: Image.Image, tile_idx: int, x: int, y: int, hflip: bool) -> None:
        tx, ty = (tile_idx % 16) * 8, (tile_idx // 16) * 8
        px = canvas.load()
        for py in range(8):
            for px_ in range(8):
                sx = (7 - px_) if hflip else px_
                v = grid[ty + py][tx + sx]
                if v and 0 <= x + px_ < canvas.width and 0 <= y + py < canvas.height:
                    if px[x + px_, y + py][3] == 0:
                        px[x + px_, y + py] = (*SP2_RAW_RGB[v], 255)

    def blit_16(canvas: Image.Image, base: int, x: int, y: int, hflip: bool) -> None:
        if hflip:
            blit_tile(canvas, base + 1, x, y, True)
            blit_tile(canvas, base + 0, x + 8, y, True)
            blit_tile(canvas, base + 17, x, y + 8, True)
            blit_tile(canvas, base + 16, x + 8, y + 8, True)
        else:
            blit_tile(canvas, base + 0, x, y, False)
            blit_tile(canvas, base + 1, x + 8, y, False)
            blit_tile(canvas, base + 16, x, y + 8, False)
            blit_tile(canvas, base + 17, x + 8, y + 8, False)

    poses = [
        ("Sub $07 Elder F", [(0,0,0,0x40,2,0),(0,8,16,0x60,0,0),(8,0,16,0x61,0,0),(-8,16,12,0x70,0,0),(16,-8,12,0x70,0,1)]),
        ("Sub $07 Elder S", [(0,0,0,0x42,2,0),(0,8,16,0x62,0,0),(8,0,16,0x63,0,0)]),
        ("Sub $08 Guitar F0", [(-8,16,6,0x71,0,0),(-8,16,14,0x72,0,0),(0,0,0,0x44,2,0),(0,8,16,0x64,0,0),(8,0,16,0x65,0,0)]),
        ("Sub $08 Guitar F1", [(-8,16,6,0x71,0,0),(-8,16,14,0x72,0,0),(0,8,12,0x73,0,0),(8,0,12,0x74,0,0),(0,0,0,0x44,2,0),(0,8,16,0x64,0,0),(8,0,16,0x65,0,0)]),
        ("Sub $09 Citizen F", [(0,0,0,0x46,2,0),(0,8,16,0x66,0,0),(8,0,16,0x67,0,0)]),
        ("Sub $09 Citizen S", [(0,0,0,0x48,2,0),(0,8,16,0x68,0,0),(8,0,16,0x69,0,0)]),
        ("Sub $0A Sentinel", [(0,0,0,0x4A,2,0),(0,8,16,0x6A,0,0),(8,0,16,0x6B,0,0)]),
        ("Sub $0A Swimmer", [(0,0,0,0x4C,2,0),(16,-8,2,0x75,0,0)]),
        ("Sub $0B Docker F", [(0,8,0,0x76,0,0),(8,0,0,0x77,0,0),(0,0,8,0x6C,2,0),(-8,16,9,0x78,0,0),(-8,16,17,0x79,0,0),(16,-8,9,0x78,0,1),(16,-8,17,0x79,0,1),(0,8,24,0x7A,0,0),(8,0,24,0x7B,0,0)]),
        ("Sub $0B Docker S", [(0,0,0,0x4E,2,0),(0,0,16,0x6E,2,0)]),
    ]
    board = Image.new("RGB", (5 * 144 + 16, 260), (20, 38, 60))
    dr = ImageDraw.Draw(board)
    dr.text((10, 8), "SEA ZORA + SHIPYARD DOCKER CAST (BANK $67, SLOT 1 CHR $40-$7F, LW SP2)", fill=(165, 255, 222))
    for idx, (lbl, plist) in enumerate(poses):
        cx = 10 + (idx % 5) * 144
        cy = 28 + (idx // 5) * 114
        dr.rectangle((cx, cy, cx + 136, cy + 106), fill=(32, 58, 88), outline=(80, 124, 164))
        for flip in (0, 1):
            im = Image.new("RGBA", (32, 36), (0, 0, 0, 0))
            for dx_n, dx_f, dy, ch, sz, ex in plist:
                px_x = 8 + (dx_f if flip else dx_n)
                px_y = 4 + dy
                (blit_16 if sz == 2 else blit_tile)(im, ch - 0x40, px_x, px_y, bool(flip ^ ex))
            z = im.resize((64, 72), Image.NEAREST)
            board.paste(z, (cx + 2 + flip * 64, cy + 12), z)
        dr.text((cx + 6, cy + 88), lbl, fill=(236, 244, 252))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)
    print(f"[ok] Saved preview: {out_path}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Build/verify 4BPP Sea Zora + Docker Cast art (Bank $67 Slot 1).")
    ap.add_argument("--check", action="store_true", help="Verify bit-exact parity of generated files.")
    ap.add_argument("--export-editable", action="store_true", help="Write all outputs from built-in sheet.")
    ap.add_argument("--from-png", type=Path, help="Import modified Yaze editable PNG.")
    ap.add_argument("--from-yaze-4bpp", type=Path, help="Import modified Yaze 4BPP .bin.")
    ap.add_argument("--preview", type=Path, help="Render 2x OAM preview PNG to PATH.")
    args = ap.parse_args()

    if args.from_png:
        grid = kit.decode_editable_png(args.from_png, SHEET_H, fallback_palette_rgb=STRIP_RGB)
        write_outputs(grid)
    elif args.from_yaze_4bpp:
        grid = kit.decode_yaze_4bpp_sheet(args.from_yaze_4bpp.read_bytes(), SHEET_H)
        write_outputs(grid)
    else:
        grid = builtin_sheet_grid()
        if args.export_editable:
            write_outputs(grid)

    if args.preview:
        render_preview(grid, args.preview)
    if args.check or not (args.from_png or args.from_yaze_4bpp or args.export_editable or args.preview):
        return check_outputs(grid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
