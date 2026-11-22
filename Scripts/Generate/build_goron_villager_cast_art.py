#!/usr/bin/env python3
"""Generate, verify, and Yaze round-trip the 4BPP Bank $64 Goron Villager Cast art:
  - $F2 Subtype 3 (Goron Elder):     Set B MM Snowhead Elder (24x31, padded to 24x32)
  - $F2 Subtype 4 (MM Kalyxo Goron): Additional MM villager (24x32, preserves $85)
  - $F2 Subtype 5 (Darmani III):     Set B Darmani III (22x34, staged sprite data)
  - $F2 Subtype 6 (Elder's Son):     Set B MM Snowhead Baby Goron (16x22)

All 4 sprites pack 100% pixel-losslessly into ONE 2,048-byte 128x32 linear Slot 1
sheet (OBJ Page 1 $5400-$57FF, CHR $40-$7F, 44/64 tiles used, 20 tiles free):
  - Cols 0..2  (Rows 0..3): Sub 3 Goron Elder (24x32)
  - Cols 3..5  (Rows 0..3): Sub 4 MM Kalyxo Goron (24x32)
  - Cols 6..8  (Rows 0..3) + $7E/$7F: Sub 5 Darmani III (22x34)
  - Cols 9..10 (Rows 0..2): Sub 6 Elder's Son (16x22)

Palette: Exact lossless 14-color union (+ 1 spare charcoal = 15 colors) from
MM2.png into dedicated custom OAM SP-6 (PALB_SPR6A+2 / PAL_SPR6A+2, attr
$2D / $6D H-flip) via LoadDayNightPaletteEffect (zero compromise vs LW SP3/SP4).

Usage:
  python3 Scripts/Generate/build_goron_villager_cast_art.py [--check] [--export-editable]
  python3 Scripts/Generate/build_goron_villager_cast_art.py --from-png PATH
  python3 Scripts/Generate/build_goron_villager_cast_art.py --from-yaze-4bpp PATH
  python3 Scripts/Generate/build_goron_villager_cast_art.py --from-ref [PATH]
  python3 Scripts/Generate/build_goron_villager_cast_art.py --preview OUT.png
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))
import yaze_4bpp_kit as kit  # noqa: E402

OUT_DIR = ROOT / "Data/graphics/npcs"
OUT_4BPP = OUT_DIR / "goron_villager_cast.4bpp"
OUT_EDITABLE_PNG = OUT_DIR / "goron_villager_cast_editable.png"
OUT_YAZE_4BPP = OUT_DIR / "goron_villager_cast_yaze_4bpp.bin"
OUT_YAZE_PAL = OUT_DIR / "goron_villager_cast_yaze_palette.pal"

DEFAULT_REF_PATHS = (
    Path("/Users/scawful/Zelda/ReferenceLibrary/Graphics/MM2.png"),
    Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/Graphics/MM2.png"),
)

SHEET_W = 128
SHEET_H = 32

# Exact lossless 16-word BGR555 SP-6 palette (0 = transparent, 1..14 exact MM2.png union, 15 spare gray)
GORON_SP6_WORDS: tuple[int, ...] = (
    0x0000,  # 0:  . transparent
    0x14A5,  # 1:  K near-black outline (40,40,40)
    0x150E,  # 2:  B chestnut brown shade (112,64,40) / (115,65,41)
    0x21F4,  # 3:  O warm tan/ochre mid (160,120,64)
    0x42DB,  # 4:  Y warm sandstone highlight (216,176,128)
    0x5F9F,  # 5:  H warm ivory highlight (248,224,184)
    0x7FFF,  # 6:  W crisp white beard/hair/eyes (248,248,248)
    0x31DB,  # 7:  r Elder coral mouth/cheek (216,112,96)
    0x529F,  # 8:  p Elder soft rose lip highlight (248,160,160)
    0x1D09,  # 9:  D Darmani deep basalt outline (72,64,56)
    0x254B,  # 10: d Darmani charcoal shade (88,80,72)
    0x35CF,  # 11: g Darmani stone mid (120,112,104)
    0x39CE,  # 12: n Darmani neutral gray (112,112,112)
    0x4E95,  # 13: G Darmani light silver (168,160,152)
    0x675B,  # 14: S Darmani ghost highlight (216,208,200)
    0x294A,  # 15: m spare deep stone gray (82,82,82)
)
GORON_SP6_RGB = kit.palette_words_to_rgb(GORON_SP6_WORDS)

LEGEND: dict[str, int] = {
    ".": 0, "K": 1, "B": 2, "O": 3, "Y": 4, "H": 5, "W": 6, "r": 7,
    "p": 8, "D": 9, "d": 10, "g": 11, "n": 12, "G": 13, "S": 14, "m": 15,
}
IDX_TO_CH: dict[int, str] = {v: k for k, v in LEGEND.items()}
WORD_TO_IDX: dict[int, int] = {w: i for i, w in enumerate(GORON_SP6_WORDS)}

# Exact source crop boxes on MM2.png (163x146, bg #8AB052):
# (cols 0..2 Elder, 3..5 MM Kalyxo, 6..8+$7E/$7F Darmani, 9..10 Elder's Son)
MM2_CROPS = {
    "elder": (129, 33, 153, 64),      # 24x31 -> stamped at (0, 1)
    "mm_kalyxo": (13, 32, 37, 64),    # 24x32 -> stamped at (24, 0)
    "darmani": (71, 30, 93, 64),      # 22x34 -> y=0..31 at (50, 0), y=32..33 at (112, 24)
    "elders_son": (17, 98, 33, 120),  # 16x22 -> stamped at (72, 0)
}

BUILTIN_SHEET_ASCII: tuple[str, ...] = (
    "...................................BB.......................DD................BBB...............................................",
    "..........BBB.....................BHHB.....................DGGD..............BWWYB..............................................",
    ".......BBBHWYB...................BWWWWB....................DWWD...............BYWB..............................................",
    "......BOOYWWOOBBBBB.............BWWWWWWB..................DgWWgD.............BWYWYB.............................................",
    "....BBWWYYOOOYWWYYOB...........BWWYWWYWWB.................DWWWWD............BOWWWWOB............................................",
    "...BOOWWWOOWWOWWYWWOB.........BOHOOHHOOHOB..............DDSWWWWSDD.........BYYOWWOYYB...........................................",
    "...BWOOWWOYWWWOYOWWOB........BOYOYOHHOYOYOB.........DDDDgSSWWWGSSgDDDD....BOYYYYYYYYOB..........................................",
    "..BWWWOOYOYWWWOOOOYYYB.......BYYYYYYYYYYYYB.........DSGGSSGWWWggSSGGSD....BYYYYYYYYYYB..........................................",
    ".BOWWWOBBBBOBBBBOWWYYOB.....BYYYYYYYYYYYYYYB........DWWWGgGSSgGGgGWWWD...BYOBYYYYYYBOYB.........................................",
    ".BOYWOBWWYOBYWYWBWWWOOB.....BYYYYYYYYYYYYYYB........DWWGgGGGGGGGGgGWWD...BYOYYYYYYYYOYB.........................................",
    ".BOOOOBWWYYOYYWWBYWWOOB....BOYYKBYYYYYYBKYYOB.......DWSgGGGGGGGGGGgSWD...BYYKWYYYYWKYYB.........................................",
    ".KBOOBYWWYYOYYWWOBOOOBK....BOYKYYYYYYYYYYKYOB.....DDWWgDKKGGGGGGKKDgWWDD.KYYBBYYYYBBYYK.........................................",
    ".KBBOBWYWWYYYWWYWBBOBBK....BOYYKWYYYYYYWKYYOB.....DWWWgGgKKGGGGKKgGgWWWD..KYYYYOOYYYYK..........................................",
    "..KBBBYYWOWOWBWYYYBBBK.....KOOYBBYYYYYYBBYOOK.....DgSSgGKWgGGGGgWKGgSSgD..BKYYKKKKYYKB..........................................",
    "..KBBBYYWKYKYKWYYYBBBK.....KOOOYYYOYYOYYYOOOK......DgGDGDDGGGGGGDDGDGgD..BYBKBOYYOBKBYB.........................................",
    "..KBBOYWWKKKKKBWYWBBBBK.....KOOBKKKKKKKKBOOK........KgDgGGGgGGgGGGgDgK...BYYBKKKKKKBYYB.........................................",
    ".KBOBWYWOKKBKKKWYWBBOOK.....KBOOKBOYYOBKOOBK........KSSDGGKKKKKKGGDSSK..BYYBOYWOOWYOBYYB........................................",
    ".KOOBWWWKKBBBKKYWWBBOOOK....BKBOOBBBBBBOOBKB.........KGGgKDgGGgDKgGGK...BYKKYOOWWOOYKKYB........................................",
    "KOOOKWYWKBBOOBKBWWBBOOOK...BOOKKBOYWWYOBKKOOB........DKGggDDDDDDggGKD...BKYYKYHWWHYKYYKB........................................",
    "KOOOKWYWKBBOOBBKWYKBBOOK..BOYOOBKKKKKKKKBOOYOB......DgDKGggGWWGggGKDgD...KOOYKOYYOKYOOK.........................................",
    "KBOOKYYWKBOOOOBKWBKBBBK...BYYYBOOOOOOOOOOBYYYB......DGGDKnKKWWKKnKDGGD....KOOKKKKKKOOK..........................................",
    ".KBBKOYWKOOBBOOBWK.KBK...BYYYBOYYOOOOOOYYOBYYYB....DGGGgDKKKnnKKKKgGGGD....KK......KK...........................................",
    "..KBKKYWKOKKKKOBWK.KBK...BYYOBYYYYYYYYYYYYBOYYB....DGGGDgddDKKddGDGGGGD.........................................................",
    "..KBKKOWKKKKKKKKWK.KOK..BYYYBBOYYYYYYYYYYOBBYYYB...DGGGDGdDDddddGDGGGGD.........................................................",
    "..KBKKBWKBrpprBKWK.KOK..BYYYBOOOOYYYYYYOOOOBYYYB...DgGGgDDgggdddDgGGggD.........................................KDDDKKDDDK......",
    "..KBK.KWKKBrrBKBWK.KOK..BYYYBOOYYYYYYYYYYOOBYYYB....DgggggggDDDDgggggD...........................................KDDKKDDK.......",
    "..KOK.KYKBKKKKKOWK.KOK...BYYBBOOYYYYYYYYOOBBYYB.....KDDDDDDDggggDDDDDK..........................................................",
    "..KOK.KKKBKKKKKWK.KOOK....BBKKOOOOOBBOOOOOKKBB.......KggggggggggggggK...........................................................",
    "..KOOK.KBBK..KKYKKOOOK......KOKOOOOOOOOOOKOK.........KDgggggDDgggggDK...........................................................",
    "..KOOOKOOOK..KOKOKOOK......KYYYKBOOOOOOBKYYYK.........KDggggggggggDK............................................................",
    "...KOOKBOOK..KOOBKKK.......KOYYBKKKKKKKKBYYOK..........KDDggggggDDK.............................................................",
    "....KK.KKK....KKK...........KKKK........KKKK............KDDKKKKDDK..............................................................",
)


def _rgb_to_bgr555(rgb: tuple[int, int, int]) -> int:
    r, g, b = rgb
    return ((b >> 3) << 10) | ((g >> 3) << 5) | (r >> 3)


# Curled Boulder Goron (24x24, Cols 11..13 Rows 0..2, CHR $4B-$6D) derived from
# Capcom Minish Cap mc_npc.gif Goron rocky-shell back [1.4] scute facets + white crest.
BOULDER_GORON_24X24: tuple[str, ...] = (
    "........................",
    "...........BB...........",
    "..........BHHB..........",
    "........BYHWWYHB........",
    ".......BYYHHHHYYB.......",
    "......BYYYYYYYYYYB......",
    ".....BOYYYYYYYYYYOB.....",
    ".....BYYYYYYYYYYYYB.....",
    "....BOYYYYYYYYYYYYOB....",
    "....BOYYYYYYYYYYYYOB....",
    "....BOYYYYYHHYYYYYOB....",
    "...BYYYYOYHHHHYOYYYYB...",
    "...BYYYOOOYHHYOOOYYYB...",
    "..BOYHYBBOOOOOOBBYHYOB..",
    "..BYYHBBOOOOOOOOBBHYYB..",
    "..BOOBBBOOOOOOOOBBBOOB..",
    "..KBOOOBOYYHHYYOBOOOBK..",
    "..KBOOBBBHHHHHHBBBOOBK..",
    "...KBOOBBBHHHHBBBOOBK...",
    "...KBOOBBBOOOOBBBOOBK...",
    "....KKBBBOOOOOOBBBKK....",
    "......KKKBBBBBBKKK......",
    "........KKKKKKKK........",
    "........................",
)

# Twin rock-dust puffs (16x16, Cols 14..15 Rows 0..1, CHR $4E) derived from
# Capcom Minish Cap mc_npc.gif [0.8] punch dust cluster.
BOULDER_DUST_16X16: tuple[str, ...] = (
    ".......KBBK.....",
    "......KYHHYB....",
    ".....KYHWWYYK...",
    ".....KYYOYYYK...",
    ".....KBOOOYBK...",
    "......KBBBBK....",
    ".......KKKK.....",
    "................",
    "..KKKK..........",
    ".KYHHYK...KKK...",
    ".KHWYYK..KYHYK..",
    ".KYYOBK..KYOBK..",
    "..KBBK....KKK...",
    "...KK...........",
    "................",
    "................",
)

def _stamp_boulder_and_dust(grid: list[list[int]]) -> None:
    """Stamp Sub 7 Curled Boulder (Cols 11..13 Rows 0..2) and Dust Puff (Cols 14..15 Rows 0..1)."""
    assert len(BOULDER_GORON_24X24) == 24
    assert len(BOULDER_DUST_16X16) == 16
    for y, row in enumerate(BOULDER_GORON_24X24):
        assert len(row) == 24
        for x, ch in enumerate(row):
            v = LEGEND[ch]
            if v:
                assert grid[y][88 + x] == 0, f"Boulder tile overlap at ({88 + x}, {y})"
                grid[y][88 + x] = v
    for y, row in enumerate(BOULDER_DUST_16X16):
        assert len(row) == 16
        for x, ch in enumerate(row):
            v = LEGEND[ch]
            if v:
                assert grid[y][112 + x] == 0, f"Dust tile overlap at ({112 + x}, {y})"
                grid[y][112 + x] = v


def builtin_sheet_grid() -> list[list[int]]:
    assert len(BUILTIN_SHEET_ASCII) == SHEET_H
    grid: list[list[int]] = []
    for row in BUILTIN_SHEET_ASCII:
        assert len(row) == SHEET_W
        grid.append([LEGEND[ch] for ch in row])
    _stamp_boulder_and_dust(grid)
    return grid


def slice_from_reference(ref_path: Path) -> list[list[int]]:
    """Slice exact 128x32 Goron Villager Cast sheet directly from MM2.png."""
    from PIL import Image

    im = Image.open(ref_path).convert("RGBA")
    px = im.load()
    bg_rgb = (138, 176, 82)
    grid = kit.new_grid(SHEET_W, SHEET_H)

    def map_pixel(rgba: tuple[int, int, int, int]) -> int:
        if rgba[3] < 128 or rgba[:3] == bg_rgb:
            return 0
        w = _rgb_to_bgr555(rgba[:3])
        if w not in WORD_TO_IDX:
            raise ValueError(f"Unexpected color RGB={rgba[:3]} (BGR555=${w:04X}) in {ref_path}")
        return WORD_TO_IDX[w]

    def stamp_box(box: tuple[int, int, int, int], dst_x: int, dst_y: int, y_end: int | None = None) -> None:
        x0, y0, x1, y1 = box
        if y_end is not None:
            y1 = y0 + y_end
        for sy in range(y0, y1):
            for sx in range(x0, x1):
                v = map_pixel(px[sx, sy])
                if v:
                    grid[dst_y + (sy - y0)][dst_x + (sx - x0)] = v

    stamp_box(MM2_CROPS["elder"], 0, 1)
    stamp_box(MM2_CROPS["mm_kalyxo"], 24, 0)
    stamp_box(MM2_CROPS["darmani"], 50, 0, y_end=32)

    dx0, dy0, dx1, dy1 = MM2_CROPS["darmani"]
    for sy in range(dy0 + 32, dy1):
        for sx in range(dx0, dx1):
            v = map_pixel(px[sx, sy])
            if v:
                rel_x = (sx - dx0) + 2  # lies cleanly in [8..17] -> CHR $7E / $7F
                assert 8 <= rel_x < 24
                grid[24 + (sy - (dy0 + 32))][112 + (rel_x - 8)] = v

    stamp_box(MM2_CROPS["elders_son"], 72, 0)
    _stamp_boulder_and_dust(grid)
    return grid


def write_outputs(grid: list[list[int]]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    raw = kit.encode_yaze_4bpp_sheet(grid)
    assert len(raw) == 2048
    OUT_4BPP.write_bytes(raw)
    OUT_YAZE_4BPP.write_bytes(raw)
    OUT_YAZE_PAL.write_bytes(kit.encode_bgr555_pal(GORON_SP6_WORDS))
    kit.save_editable_png(grid, OUT_EDITABLE_PNG, GORON_SP6_RGB, include_strip=True)


def check_outputs(expected_grid: list[list[int]]) -> int:
    expected_raw = kit.encode_yaze_4bpp_sheet(expected_grid)
    expected_pal = kit.encode_bgr555_pal(GORON_SP6_WORDS)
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
        dec = kit.decode_editable_png(OUT_EDITABLE_PNG, SHEET_H, fallback_palette_rgb=GORON_SP6_RGB)
        if dec != expected_grid:
            failures.append(f"{OUT_EDITABLE_PNG.name} (round-trip mismatch)")
    if failures:
        print("[!] Goron Villager Cast check failed:", ", ".join(failures), file=sys.stderr)
        return 1
    print("[ok] Goron Villager Cast 4BPP + editable PNG + Yaze .bin/.pal parity verified (2048 B, 15 MM2 colors)")
    return 0


def render_preview(grid: list[list[int]], out_path: Path) -> None:
    """Render an assembled 4x preview matching runtime GoronCast_Draw OAM placement."""
    from PIL import Image, ImageDraw

    def blit_tile(canvas: Image.Image, tile_idx: int, x: int, y: int, hflip: bool = False) -> None:
        tx, ty = (tile_idx % 16) * 8, (tile_idx // 16) * 8
        for py in range(8):
            for px in range(8):
                sx = (7 - px) if hflip else px
                v = grid[ty + py][tx + sx]
                if v:
                    canvas.putpixel((x + px, y + py), (*GORON_SP6_RGB[v], 255))

    def blit_16x16(canvas: Image.Image, base_tile: int, x: int, y: int, hflip: bool = False) -> None:
        if hflip:
            blit_tile(canvas, base_tile + 1, x + 0, y + 0, True)
            blit_tile(canvas, base_tile + 0, x + 8, y + 0, True)
            blit_tile(canvas, base_tile + 17, x + 0, y + 8, True)
            blit_tile(canvas, base_tile + 16, x + 8, y + 8, True)
        else:
            blit_tile(canvas, base_tile + 0, x + 0, y + 0, False)
            blit_tile(canvas, base_tile + 1, x + 8, y + 0, False)
            blit_tile(canvas, base_tile + 16, x + 0, y + 8, False)
            blit_tile(canvas, base_tile + 17, x + 8, y + 8, False)

    def pieces_24x32(col: int, y0: int) -> list[tuple[int, int, int, bool]]:
        return [
            (col + 0x00, 0, y0, True),
            (col + 0x20, 0, y0 + 16, True),
            (col + 0x02, 16, y0, False),
            (col + 0x12, 16, y0 + 8, False),
            (col + 0x22, 16, y0 + 16, False),
            (col + 0x32, 16, y0 + 24, False),
        ]

    chars = [
        ("Sub 3: Elder (24x31)", pieces_24x32(0, 2)),
        ("Sub 4: MM Kalyxo (24x32)", pieces_24x32(3, 2)),
        ("Sub 5: Veteran (22x34)", pieces_24x32(6, 0) + [(0x3E, 8, 32, False), (0x3F, 16, 32, False)]),
        ("Sub 6: Young Goron (16x22)", [(0x09, 4, 12, True), (0x29, 4, 28, False), (0x2A, 12, 28, False)]),
        (
            "Sub 7: Boulder+Dust (24x24)",
            [
                (0x0B, 0, 10, True),
                (0x0D, 16, 10, False),
                (0x1D, 16, 18, False),
                (0x2B, 0, 26, False),
                (0x2C, 8, 26, False),
                (0x2D, 16, 26, False),
                (0x0E, 8, 0, True),
            ],
        ),
    ]

    board = Image.new("RGB", (len(chars) * 184 + 24, 240), (24, 28, 38))
    dr = ImageDraw.Draw(board)
    dr.text((12, 10), "SET B + MM KALYXO GORON CAST (SP-6 SLOT 1, LINEAR 128x32 2048B) — OAM PREVIEW (4x)", fill=(240, 178, 56))
    for i, (lbl, plist) in enumerate(chars):
        im = Image.new("RGBA", (24, 36), (0, 0, 0, 0))
        for tidx, x, y, is16 in plist:
            (blit_16x16 if is16 else blit_tile)(im, tidx, x, y, False)
        z = im.resize((96, 144), Image.NEAREST)
        cx = 12 + i * 184
        dr.rectangle((cx, 40, cx + 172, 224), fill=(36, 44, 58), outline=(72, 86, 110))
        board.paste(z, (cx + 38, 46), z)
        dr.text((cx + 8, 200), lbl, fill=(235, 240, 246))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)
    print(f"[ok] Saved preview: {out_path}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Build/verify 4BPP Goron Villager Cast art (Bank $64 Slot 1).")
    ap.add_argument("--check", action="store_true", help="Verify bit-exact parity of generated files.")
    ap.add_argument("--export-editable", action="store_true", help="Write all outputs from built-in sheet.")
    ap.add_argument("--from-png", type=Path, help="Import modified Yaze editable PNG.")
    ap.add_argument("--from-yaze-4bpp", type=Path, help="Import modified Yaze 4BPP .bin.")
    ap.add_argument("--from-ref", nargs="?", const="", help="Slice directly from MM2.png.")
    ap.add_argument("--preview", type=Path, help="Render 4x preview PNG to PATH.")
    args = ap.parse_args()

    if args.from_png:
        grid = kit.decode_editable_png(args.from_png, SHEET_H, fallback_palette_rgb=GORON_SP6_RGB)
        write_outputs(grid)
    elif args.from_yaze_4bpp:
        grid = kit.decode_yaze_4bpp_sheet(args.from_yaze_4bpp.read_bytes(), SHEET_H)
        write_outputs(grid)
    elif args.from_ref is not None:
        ref_path = Path(args.from_ref) if args.from_ref else next((p for p in DEFAULT_REF_PATHS if p.is_file()), None)
        if ref_path is None or not ref_path.is_file():
            raise SystemExit("MM2.png reference path not found")
        grid = slice_from_reference(ref_path)
        assert grid == builtin_sheet_grid(), "Built-in sheet diverged from MM2.png reference slice"
        write_outputs(grid)
    else:
        grid = builtin_sheet_grid()
        if args.export_editable:
            write_outputs(grid)

    if args.preview:
        render_preview(grid, args.preview)
    if args.check or not (args.from_png or args.from_yaze_4bpp or args.from_ref is not None or args.export_editable or args.preview):
        return check_outputs(grid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
