#!/usr/bin/env python3
"""Generate, verify, and Yaze round-trip the 4BPP Bank $64 Goron Villager Cast art:
  - $F2 Subtype 3 (Elder):      18x24 Front / 15x25 Side (Beard + Bushy Brows)
  - $F2 Subtype 4 (Merchant):   18x23 Front / 14x25 Side (Curly Crest)
  - $F2 Subtype 5 (Guard):      18x24 Front / 14x25 Side (Tall Horn Crest)
  - $F2 Subtype 6 (Child/Spiky):18x20 Front / 14x21 Side (Spiky Youth)

All 4 villagers (Front + Side) pack pixel-losslessly into ONE 2,048-byte
128x32 linear Slot 1 sheet (OBJ Page 1 $5400-$57FF, CHR $40-$7F, 53/64 tiles):
  - Rows 0-1 (y=0..15,  CHR $40-$5F): 8 top 16x16 body blocks (F/S per subtype)
  - Row  2   (y=16..23, CHR $60-$6F): 8 bottom 16x8 leg/base halves
  - Row  3   (y=24..31, CHR $70-$74): Shared 8x8 arm wing ($70), hair tip ($71),
             Elder/Merchant/Guard Side top crest tips ($72-$74), $75-$7F free.

Palette: Exact 15 lossless colors from GoronDekuZoraPreview.png synced to
OAM SP-6 (PALB_SPR6A+2 / PAL_SPR6A+2, OAM attr $2D / $6D H-flip) with
Day/Night tint via LoadDayNightPaletteEffect.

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
    Path("/Users/scawful/Zelda/ReferenceLibrary/Graphics/GoronDekuZoraPreview.png"),
    Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/Graphics/GoronDekuZoraPreview.png"),
)

SHEET_W = 128
SHEET_H = 32

# Exact 16-word BGR555 palette (0 = transparent + 15 distinct colors)
GORON_SP6_WORDS: tuple[int, ...] = (
    0x0000,  # 0: transparent
    0x16BC,  # 1: Y #E6AD28 gold skin highlight
    0x0A38,  # 2: O #C28E16 gold skin mid
    0x11B7,  # 3: o #BC6820 gold shade / belly
    0x1571,  # 4: B #8C5828 gold outline / feet
    0x14A5,  # 5: K #282828 near-black detail outline
    0x2DF4,  # 6: s #A07A5A shell highlight
    0x2591,  # 7: S #88664D shell mid
    0x1D2C,  # 8: d #664D39 shell shade
    0x14E9,  # 9: D #4D392B shell dark
    0x6318,  # 10: W #C0C0C0 rock hair/beard highlight
    0x56B5,  # 11: G #A8A8A8 rock hair/beard mid
    0x3DEF,  # 12: g #7F7F7F rock hair/beard outline
    0x7CC6,  # 13: b #3333FF eye blue deep
    0x7680,  # 14: c #00A2E8 eye cyan glint
    0x6527,  # 15: i #3F48CC eye iris blue
)
GORON_SP6_RGB = kit.palette_words_to_rgb(GORON_SP6_WORDS)

LEGEND: dict[str, int] = {
    ".": 0, "Y": 1, "O": 2, "o": 3, "B": 4, "K": 5, "s": 6, "S": 7,
    "d": 8, "D": 9, "W": 10, "G": 11, "g": 12, "b": 13, "c": 14, "i": 15,
}
IDX_TO_CH: dict[int, str] = {v: k for k, v in LEGEND.items()}

# Exact source RGB -> index mapping when slicing straight from GoronDekuZoraPreview.png
REF_RGB_TO_IDX: dict[tuple[int, int, int], int] = {
    (230, 173, 40): 1,
    (194, 142, 22): 2,
    (188, 104, 32): 3,
    (140, 88, 40): 4,
    (40, 40, 40): 5,
    (160, 122, 90): 6,
    (136, 102, 77): 7,
    (102, 77, 57): 8,
    (77, 57, 43): 9,
    (192, 192, 192): 10,
    (168, 168, 168): 11,
    (127, 127, 127): 12,
    (51, 51, 255): 13,
    (0, 162, 232): 14,
    (63, 72, 204): 15,
}

BUILTIN_SHEET_ASCII: tuple[str, ...] = (
    ".......gg............g.Wg................................g...g.........gg............g.Wg.......................................",
    "......g..g...........gW..g............ggg................g.g.g........g..g...........gW..g......................................",
    "....ggWWW.gg........gGWWW.g..........g...g...........BBBBBg..g.......gWWW.g.........gGWWW.g.....................................",
    "ggggWGWWWW..gggg....gGGWWWWg.........gBgBgB.........BOOOOOOBg.......gGWWWW.g........gGGGWWWg..........................g.Wg......",
    "..WWGgGWWWgGW....ggg.WWGgggOB......BBOgOOgOBB......BOYYYYYYgB......BOgGWWWgOB......BOggggggOB..........gg.............gW..g.....",
    "gWWGgYgGGgYgGWWgg...WWWgYYYYB.....BOOYYYgYYOOB....BOYYYYYYYYB.....BOOYgGGgYOOB....BOYYYYYYYYB.........g..g...........gGWWW.g....",
    "gWGgYYYggYYYgGWg.gWGGGWgYbcYYB...BOOYYYgYYYYOOB...BOYYYYYbcYYB...BOOYYYggYYYOOB...BOYYYYYbcYYB......ggWWW.gg.........gGGWWWWg...",
    ".gGgYYYYYYYYgGg...gGGWgYYibYYB...BOYYYYYYYYYYOB...BOYYYYYibYYB...BOYYYYYYYYYYOB...BOYYYYYibYYB..ggggWWWWWW..gggg..ggg.WWGGggOB..",
    ".gWgYYYYYYYYgWg....gWGgYYOYYOB...BOYYYYYYYYYYOB...BOOYYYYOYYOB...BOYYYYYYYYYYOB...BOOYYYYOYYOB....WWWGGWWWWWW....g..WWWWWgYYYB..",
    "g.gYbcYYYYcbYg.g...gWGgYOOooo....BOYbcYYYYcbYOB....BOOYYOOooo....BOYbcYYYYcbYOB....BOOYYOOooo...gWWGGggGGggGGWWg..gWGGGWgYbcYYB.",
    ".gBOibYYYYbiOBg...g.GgOOOOOOo.....BOibYYYYbiOB......BOOOOOOOo.....BOibYYYYbiOB......BOOOOOOOo...gGGGgYYggYYgGGGg...gGGWgYYibYYB.",
    ".BBBOYYYYYYOBBB...gGgBBBBBBgWg...BBBOYYYYYYOBBB.....DBBBBBBB.....BBBOYYYYYYOBBB.....DBBBBBBB.....gGgYYYYYYYYgGg....gWWgYYYOYYOB.",
    "BYYOBOooooOBOYYB...gdSOOOOOOgg..BYYOBOooooOBOYYB...DdSOOOOOOB...BYYOBOooooOBOYYB...DdSOOOOOOB....gGgbcYYYYcbgWg...g.WGgYYOOooo..",
    "DYOOOBgGWgBOOOYD..DdSdBODYBYYB..DYOOOBBOOBBOOOYD..DdSdBODYBYYB..DYOOOBBOOBBOOOYD..DdSdBODYBYYB..g.gOibYYYYbiOg.g..g.GgOOOOOOOo..",
    "YOBYYOOggOOYYBOY..DsSDBOYYBOYB..YOBYYOOBBOOYYBOY..DsSDBOYYBOYB..YOBYYOOBBOOYYBOY..DsSDBOYYBOYB...ggBOYYYYYYOBgg...gWgDBBBBBBB...",
    "YOBOYYBOOBYYOBOY.DsSsSBOYYBOBB..YOBOYYBOOBYYOBOY.DsSsSBOYYBOBB..YOBOYYBOOBYYOBOY.DsSsSBOYYBOBB....BYBOooooOBYB.....gDdOYYYOOOB..",
    "OOBOOBOYYOBOOBOO.DdSsSBOYYBOYYB.OOBOOBOYYOBOOBOO.DdSsSBOYYBOYYB.OOBOOBOYYOBOOBOO.DdSsSBOYYBOYYB..BDOYBBOOBBYODB....DdsSBYDYYOB..",
    "OOBBOYYYYYYOBBOO.DddSdBOYOBYYYB.OOBBOYYYYYYOBBOO.DddSdBOYOBYYYB.OOBBOYYYYYYOBBOO.DddSdBOYOBYYYB..BYOYYYBBYYYOYB....DSsDBYYBYYYB.",
    "OOBBOYYYYYYOBBOO..DddSBOOBOOYOB.OOBBOYYYYYYOBBOO..DddSBOOBOOYOB.OOBBOYYYYYYOBBOO..DddSBOOBOOYOB.BYOBOYYYYYYOBOYB...DdSdBOYBYYYB.",
    "BBBOBOYOOYOBOBBB...DddYBBOOOOB..BBBOBOYOOYOBOBBB...DddYBBOOOOB..BBBOBOYOOYOBOBBB...DddYBBOOOOB..BYYBOOYYYYOOBYYB...DddSBOYBYYOB.",
    "..BYOBOOOOBOYB.....KDDBOOOOBB.....BYOBOOOOBOYB.....KDDBOOOOBB.....BYOBOOOOBOYB.....KDDBOOOOBB...BYOBBOOYYOOBBOYB....DddOBBOOOB..",
    ".KBYYOBBBBOYYBK...KKKBOOOBBKKK...KBYYOBBBBOYYBK...KKKBOOOBBKKK...KBYYOBBBBOYYBK...KKKBOOOBBKKK...BBBOBBOOBBOBBB......DDBBBBBB...",
    ".KKBOOOBBOOOBKK...KKKBOOYYBKKK...KKBOOOBBOOOBKK...KKKBOOYYBKKK...KKBOOOBBOOOBKK...KKKBOOYYBKKK.....BYYOBBOYYB..........BOYYB....",
    "..KKBBBKKBBBKK.....KKKBBBBKKK.....KKBBBKKBBBKK.....KKKBBBBKKK.....KKBBBKKBBBKK.....KKKBBBBKKK.......BBB..BBB............BBB.....",
    ".......B.......g................................................................................................................",
    ".......B........................................................................................................................",
    ".......B........................................................................................................................",
    ".......B........................................................................................................................",
    ".......B........................................................................................................................",
    ".......B........................................................................................................................",
    "................................................................................................................................",
    "......................gg..ggg.........gg........................................................................................",
)


def builtin_sheet_grid() -> list[list[int]]:
    assert len(BUILTIN_SHEET_ASCII) == SHEET_H
    grid: list[list[int]] = []
    for row in BUILTIN_SHEET_ASCII:
        assert len(row) == SHEET_W
        grid.append([LEGEND[ch] for ch in row])
    return grid


def slice_from_reference(ref_path: Path) -> list[list[int]]:
    """Slice exact 128x32 Goron Villager Cast sheet from GoronDekuZoraPreview.png."""
    from PIL import Image

    im = Image.open(ref_path).convert("RGBA")
    px = im.load()
    bg = (218, 218, 218, 255)

    def crop_idx(box: tuple[int, int, int, int]) -> list[list[int]]:
        x0, y0, x1, y1 = box
        rows: list[list[int]] = []
        for y in range(y0, y1):
            row: list[int] = []
            for x in range(x0, x1):
                c = px[x, y]
                row.append(0 if c == bg else REF_RGB_TO_IDX[c[:3]])
            rows.append(row)
        return rows

    grid = kit.new_grid(SHEET_W, SHEET_H)

    def stamp(slot_idx: int, data: list[list[int]], ox: int, oy: int) -> None:
        bx = slot_idx * 16
        for y, row in enumerate(data):
            for x, v in enumerate(row):
                if v:
                    grid[oy + y][bx + ox + x] = v

    ef = crop_idx((238, 17, 256, 41))
    es = crop_idx((257, 16, 272, 41))
    mf = crop_idx((62, 11, 80, 34))
    ms = crop_idx((82, 9, 96, 34))
    gf = crop_idx((121, 10, 139, 34))
    gs = crop_idx((141, 9, 155, 34))
    cf = crop_idx((180, 37, 198, 57))
    cs = crop_idx((200, 36, 214, 57))

    stamp(0, [r[1:17] for r in ef], 0, 0)
    stamp(1, es[1:], 0, 0)
    stamp(2, [r[1:17] for r in mf], 0, 1)
    stamp(3, ms[1:], 1, 0)
    stamp(4, [r[1:17] for r in gf], 0, 0)
    stamp(5, gs[1:], 1, 0)
    stamp(6, [r[1:17] for r in cf], 0, 4)
    stamp(7, cs, 1, 3)

    # Row 3 (CHR $70-$74) wings & top crest tips
    for dy in range(6):
        grid[24 + dy][0 + 7] = 4
    grid[24 + 0][8 + 7] = 12
    grid[24 + 7][16 + 6] = 12
    grid[24 + 7][16 + 7] = 12
    for dx in (2, 3, 4):
        grid[24 + 7][24 + dx] = 12
    for dx in (6, 7):
        grid[24 + 7][32 + dx] = 12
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
    print(f"[ok] Goron Villager Cast 4BPP + editable PNG + Yaze .bin/.pal parity verified (2048 B, 15 colors)")
    return 0


def render_preview(grid: list[list[int]], out_path: Path) -> None:
    """Render an assembled 4x preview of Subtypes 3-6 Front + Side (matching runtime OAM)."""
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

    def render_pose(slot: int, wings: list[tuple[int, int, int, bool]]) -> Image.Image:
        im = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
        ox, oy = 8, 4
        blit_16x16(im, slot * 2, ox, oy, False)
        blit_tile(im, 32 + slot * 2 + 0, ox + 0, oy + 16, False)
        blit_tile(im, 32 + slot * 2 + 1, ox + 8, oy + 16, False)
        for tidx, dx, dy, hf in wings:
            blit_tile(im, tidx, ox + dx, oy + dy, hf)
        return im

    poses = [
        ("Sub 3 Elder F", 0, [(48, -8, 13, False), (48, 16, 13, True), (49, -8, 4, False), (49, 16, 4, True)]),
        ("Sub 3 Elder S", 1, [(50, 0, -8, False)]),
        ("Sub 4 Merch F", 2, [(48, -8, 13, False), (48, 16, 13, True)]),
        ("Sub 4 Merch S", 3, [(51, 8, -8, False)]),
        ("Sub 5 Guard F", 4, [(48, -8, 13, False), (48, 16, 13, True)]),
        ("Sub 5 Guard S", 5, [(52, 0, -8, False)]),
        ("Sub 6 Child F", 6, [(49, -8, 8, False), (49, 16, 8, True)]),
        ("Sub 6 Child S", 7, []),
    ]

    board = Image.new("RGB", (len(poses) * 144 + 24, 240), (24, 28, 38))
    dr = ImageDraw.Draw(board)
    dr.text((12, 10), "GORON VILLAGER CAST (SP-6 SLOT 1, LINEAR 128x32 2048B) — ASSEMBLED OAM PREVIEW (4x)", fill=(240, 178, 56))
    for i, (lbl, slot, wings) in enumerate(poses):
        p_im = render_pose(slot, wings)
        z = p_im.resize((128, 128), Image.NEAREST)
        cx = 12 + i * 144
        dr.rectangle((cx, 40, cx + 136, 224), fill=(36, 44, 58), outline=(72, 86, 110))
        board.paste(z, (cx + 4, 48), z)
        dr.text((cx + 12, 194), lbl, fill=(235, 240, 246))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)
    print(f"[ok] Saved preview: {out_path}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Build/verify 4BPP Goron Villager Cast art (Bank $64 Slot 1).")
    ap.add_argument("--check", action="store_true", help="Verify bit-exact parity of generated files.")
    ap.add_argument("--export-editable", action="store_true", help="Write all outputs from built-in sheet.")
    ap.add_argument("--from-png", type=Path, help="Import modified Yaze editable PNG.")
    ap.add_argument("--from-yaze-4bpp", type=Path, help="Import modified Yaze 4BPP .bin.")
    ap.add_argument("--from-ref", nargs="?", const="", help="Slice directly from GoronDekuZoraPreview.png.")
    ap.add_argument("--preview", type=Path, help="Render assembled 4x OAM preview PNG.")
    args = ap.parse_args()

    if args.from_ref is not None:
        ref = Path(args.from_ref) if args.from_ref else next((p for p in DEFAULT_REF_PATHS if p.is_file()), None)
        if ref is None or not ref.is_file():
            print("[!] GoronDekuZoraPreview.png reference file not found.", file=sys.stderr)
            return 1
        grid = slice_from_reference(ref)
        if grid != builtin_sheet_grid():
            print("[!] Warning: reference slice differs from BUILTIN_SHEET_ASCII; updating outputs.")
        write_outputs(grid)
    elif args.from_png is not None:
        grid = kit.decode_editable_png(args.from_png, SHEET_H, fallback_palette_rgb=GORON_SP6_RGB)
        write_outputs(grid)
    elif args.from_yaze_4bpp is not None:
        grid = kit.decode_yaze_4bpp_sheet(args.from_yaze_4bpp.read_bytes(), expected_height=SHEET_H)
        write_outputs(grid)
    else:
        grid = builtin_sheet_grid()
        if args.export_editable or not args.check:
            write_outputs(grid)

    rc = check_outputs(grid) if args.check else 0
    if args.preview is not None:
        render_preview(grid, args.preview)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
