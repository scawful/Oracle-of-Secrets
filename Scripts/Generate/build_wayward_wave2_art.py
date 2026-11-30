#!/usr/bin/env python3
"""Generate, verify, and Yaze round-trip the 4BPP Wayward Village Wave 2 NPC art:
  - Pack Peddler ($30 Sub $02): 32x32 1:1 MC Curio-Pack Peddler (mc_npc2.png Band 24, H-flip + 1px bob)
  - Postman ($30 Sub $03): 16x24 1:1 MC Courier (mc_npc2.png Band 11 c3/c5, 2 stride frames, H-flip L/R)
  - Master Carpenter ($30 Sub $04): 16x24 1:1 MC Red-Headband Overalls Carpenter (minish_npcs_01.png r5c9/r5c10, 2 stride frames, H-flip)
  - Anju ($30 Sub $06): 16x24 1:1 MC Cucco Keeper (mc_npc2.png Band 18 c0/c1, Stand + Wave, H-flip L/R)
  - Sweet Granny ($30 Sub $0B): 16x24 1:1 MC Granny (mc_npc2.png Band 8 c0, untouched 16x21 in 16x24)
  - Wise Staff Elder ($30 Sub $0F & $07 Sub $01 Room $119): 16x24 1:1 MC Staff Elder (mc_npc2.png Band 44 c0/c1)

All 6 Wave 2 NPCs pack cleanly into ONE 2,048-byte ($0800 = 16 x 16x16 blocks)
Slot 1 VRAM sheet (OBJ Page 1 $5400-$57FF, CHR $40-$7F, streamed in 8 NMI stages <= 256 B/f):
  Row 0 ($5400-$55FF):
    Stage 1 ($80 -> $81): $40 Peddler TL      + $42 Peddler TR
    Stage 2 ($81 -> $82): $44 Postman F0 Top  + $46 Postman F1 Top
    Stage 3 ($82 -> $83): $48 Carpenter F0 T  + $4A Carpenter F1 T
    Stage 4 ($83 -> $84): $4C Anju Stand Top  + $4E Anju Cheer Top
  Row 1 ($5600-$57FF):
    Stage 5 ($84 -> $85): $60 Peddler BL      + $62 Peddler BR
    Stage 6 ($85 -> $86): $64/$74 Postman F0/F1 Bot + $66/$76 Carpenter F0/F1 Bot
    Stage 7 ($86 -> $87): $68/$78 Anju/Granny Bot   + $6A Granny Top
    Stage 8 ($87 -> $01): $6C Elder Top             + $6E/$7E Elder F0/F1 Bot

Palette: Universal LW SP4 (ROM $1BD272 / PC 0x0DD272, OAM attr $29 / $69) — ZERO CGRAM writes!

Usage:
  python3 Scripts/Generate/build_wayward_wave2_art.py [--check] [--export-editable]
  python3 Scripts/Generate/build_wayward_wave2_art.py --from-png PATH
  python3 Scripts/Generate/build_wayward_wave2_art.py --from-yaze-4bpp PATH
  python3 Scripts/Generate/build_wayward_wave2_art.py --preview OUT.png
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))
import mc_lw_sp4_style as mc_style  # noqa: E402
import yaze_4bpp_kit as kit  # noqa: E402

OUT_DIR = ROOT / "Data/graphics/npcs"
OUT_4BPP = OUT_DIR / "wayward_wave2.4bpp"
OUT_EDITABLE_PNG = OUT_DIR / "wayward_wave2_editable.png"
OUT_YAZE_4BPP = OUT_DIR / "wayward_wave2_yaze_4bpp.bin"
OUT_YAZE_PAL = OUT_DIR / "wayward_wave2_yaze_palette.pal"

SHEET_W = 128
SHEET_H = 32

LW_SP4_WORDS = kit.BUILTIN_PALETTES_BGR555["lw_sp4_universal"]
LW_SP4_RGB = kit.palette_words_to_rgb(LW_SP4_WORDS)

LEGEND: dict[str, int] = {
    ".": 0, "w": 1, "c": 2, "b": 3, "p": 4, "k": 5, "l": 6, "u": 7,
    "B": 8, "W": 9, "r": 10, "g": 11, "m": 12, "K": 13, "y": 14, "o": 15,
}

# 1:1 Capcom Minish Cap (mc_npc2.png Bands 24, 11, 18, 8, 44 & minish_npcs_01.png r5c9/r5c10) quantized to Universal LW SP4
# Packed into 128x32 (16 x 16x16 blocks, Slot 1 CHR $40-$7F).
BUILTIN_SHEET_ASCII: tuple[str, ...] = (
    "..kkkkkk................kkkkkk.......bbb.............bbb............bbbbbbbbb.......bbbbbbbbb..........rrrr............rrrr.....",
    ".uwwwwwukkkkbbbbbbbbkkkkuwwwwwu....bwwwlb..........bwwwlb.........bbbbbbbbbbbbb...bbbbbbbbbbbbb......llccccr.........llccccr....",
    ".uwwwwwwwwwbboooooobbwwwwwwwwwu....blllloob........blllloob.....bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb...rlwwlccccr......rlwwlccccr...",
    ".kwwwwwwwwwboooooooobwwwwwwwwwk....lboooyyoob......lboooyyoob...bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb.rccclwwcccccr...rccclwwcccccr..",
    ".kwwwwwwwuubboooooobbuuwwwwwwwk...ooyyyyyyyylo....ooyyyyyyyylo..bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbcccccclwlccccr..cccccclwlccccr..",
    "..kkkkkkkkooobbbbbboookkkkkkkk...ooyyyyyyyyylo...ooyyyyyyyyylo..bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbrccrcccllccccr..rccrcccllccccr..",
    ".....booyyyoyyyyyyyyoyyyoob......lbyyyyyylllyo...lbyyyyyylllyo..kbbbbbbbbbbbbppkkbbbbbbbbbbbbppk.rcprccllccccr...rcprccllccccr..",
    "...bbboyyyoyyyyyyyyyyoyyyobbb....oobblllloyyoob..oobblllloyyoob..rrppppppppprrr..rrppppppppprrr..rcpprcrlccccr...rcpprcrlccccr..",
    "..boooyyyyyyyuuuuuuyyyyyyyooob...boyyyyyyyoobbb..boyyyyyyyoobbb..rrrrrrrrrrrrpk..rrrrrrrrrrrrpk...rcpprcrkkccr....rcpprcrkkccr..",
    ".kboooyyyyyuulllllluuyyyyyooobk..kbooooooobbpbb..kbooooooobbpbb.krbbbbbbbbbbbpk.krbbbbbbbbbbbpk..bpupppccppkccr..kpkpppccppkccr.",
    ".booooyyyyulllllllllluyyyyoooob..kbbbbbbbppppk...kbbbbbbbppppk..rbrbbbkkkkpkbbk.rbrbbbkkkkpkbbk..bplwpprppkcccr.kpwlwpprppkcccr.",
    "kbooobyyyyulllllllllluyyyybooobk..kbkpppbpppbpk...kbkpppbpppbpk.rbrbbkpppkppkkpkrbrbbkpppkppkkpk.kpppprrckrccrk.kwkppprrckrccrk.",
    "kbobboyyyuulllllllllluuyyyobbobk..kbbkpppbppppk...kbbkpppbppppk..kbbbbkppppppbpk.kbbbbkppppppbpk..kpprcccccrrk....kpprcccccrrk..",
    "kbbbbyyyyuuuulllllluuuuyyyybbbbk.kbbbkkkpppbpbk..kbbbkkkpppbpbk...kkbppkkpppppbk..kkbppkkpppppbk...bcbkrrrrkk......bcbkrrrrkk...",
    "kbbboyyuuuuuuuuuuuuuuuuuuyyobbbk.....kbbkkpppk.......kbbkkpppk.....kkkkokbpppbk....kkkkokbpppbk......kpkkkk..........kpkkkk.....",
    ".kbooooulkuuuuuuuuuuuukluoooobk......bkookkkk........bkookkkk.....kbblllbkkbbkb...koblllbkkbbkb.....krrrllr.........krrrllr.....",
    "booooooulukuuuuuuuuuukuluoooooob.....okyykook.....kbblllbooooob.....lrrklwk.....................kkkk............kbglwwbbwwlkgg..",
    "boooooooullkkuuuuuukklluooooooob.....kkoybkyk.....kbbllllooooob.....lrrkcpck....................kboo............koggbkllkbkggk..",
    "koooooooklllukkkkkkulllkoooooook....bbobookokk....kokbpppkboobk....uulllkppk....................kboo............kbgkkllwlkgkk...",
    "kboooooobkullllllllllukboooooobk.....kokppkkbok...kbbkbpppbbbk.....uuulluuku..........llll......kbo.............kbkkgkklwkkgg...",
    ".kboooobbybokuuuuuukobybboooobk.....kbkkppkbook...kbbobkppbkbbk...ulwllllllluk......llwwwwll....bok..bbbb.......kbgggkllbkkkgg..",
    "..kbooobbykoobbbbbbookybbooobk......kobbkkkkkk....kbbbbkkkkkkk....ulllwllwluu......lwwwwwwwwl...kokboppppob.....kogkkkkllkkk....",
    "...bbbbobooooooppoooooobobbbb........kook..........kbbbbk.........uuwwwwwwuu......lwwwwwwwwwwl..kbbppppppppb....kbkbbbkklkk.....",
    "..bpppbobbopoooooooopobbobpppb........kk............kkkk...........uullluuu.......lwwwwllwwwwl..kbppppppppppo...kkkobk..........",
    ".bpppooobkppppooooppppkbooopppb......koyokook.....koblllbooooob..bbbkkbbbbkkbbb..blwwwlpplwwwlb.kbpppppppppppk..kbgbblwwlbblk...",
    "..bopookkooppppppppppookkoopob.......kyykkkyk.....koblllbooooob...kkkkooookkkk..pbllllppppllllbpkopppppppppppbbbkoglwwbbwwlkgg..",
    ".....koobboooooooooooobbook.........bbookoook.....kokpppkbooook...koolkkkklook..kppllppppppllppkkbppppppppppbpookbgkbkllkbkggk..",
    "....bbppobooooobboooooboppbb.........bppkokk......kbkbppbkoobk...ukoowllllwoobu..kpkppppppppkpk.kbppppppppppobk.kbkkkllwlkkkk...",
    "...bbbopopookboooobkoopopobbb........kppkkpkk.......kkbppkkk.....uubowwwwwlokuu..lkklllpplllkkl.kbopllppllpobk..kbkkgkllwlk.....",
    ".....boopook..kbbk..koopoob...........kkkbbook.......kkkkbbk.....uuublwwwlbbuuu.lwlbpbppppbpblwlkookwwkkwwkok...kogkklllbbkgg...",
    "......book............koob..............kboook.......kbbbbbk......uuukbbbkuuuu..lwwkppppppppkwwlkbkbwwbbwwbklk..kbkkkkllbkkkgg..",
    ".......kk..............kk................kkkk.........kkkkk.........uuuuuuuu....blllkbppppbklllbkblbblwwlbblk...kkkkkkkkbbbk....",
)


def builtin_sheet_grid() -> list[list[int]]:
    assert len(BUILTIN_SHEET_ASCII) == SHEET_H
    raw: list[list[int]] = []
    for row in BUILTIN_SHEET_ASCII:
        assert len(row) == SHEET_W
        raw.append([LEGEND[ch] for ch in row])

    grid = [r[:] for r in raw]

    def _copy_rect(dst_x: int, dst_y: int, patch: list[list[int]], src_y: int = 0, h: int | None = None) -> None:
        hh = len(patch) if h is None else h
        w = len(patch[0])
        for yy in range(hh):
            grid[dst_y + yy][dst_x : dst_x + w] = patch[src_y + yy][:]

    def _get_rect(x0: int, y0: int, w: int, h: int) -> list[list[int]]:
        return [raw[y0 + yy][x0 : x0 + w] for yy in range(h)]

    def _harm_16x24(tx: int, ty: int, bx: int, by: int, **kw) -> None:
        joined = _get_rect(tx, ty, 16, 16) + _get_rect(bx, by, 16, 8)
        out = mc_style.harmonize_wayward_pose(joined, **kw)
        _copy_rect(tx, ty, out, 0, 16)
        _copy_rect(bx, by, out, 16, 8)

    # Pack Peddler (32x32 at x=0..31)
    _copy_rect(0, 0, mc_style.harmonize_wayward_pose(_get_rect(0, 0, 32, 32)))
    # Postman F0 ($44+$64) & F1 ($46+$74)
    _harm_16x24(32, 0, 32, 16)
    _harm_16x24(48, 0, 32, 24)
    # Master Carpenter F0 ($48+$66) & F1 ($4A+$76)
    _harm_16x24(64, 0, 48, 16)
    _harm_16x24(80, 0, 48, 24)
    # Anju Stand ($4C+$68) & Wave ($4E+$68) — 2-tone coral/crimson hair + #292929 ink
    _harm_16x24(96, 0, 64, 16, enrich_red_hair=True)
    _harm_16x24(112, 0, 64, 16, enrich_red_hair=True)
    # Sweet Granny ($6A+$78)
    _harm_16x24(80, 16, 64, 24)
    # Wise Staff Elder F0 ($6C+$6E) & F1 ($6C+$7E) — remove stray olive green puddle + #292929 ink
    _harm_16x24(96, 16, 112, 16, replace_stray_green=True)
    _harm_16x24(96, 16, 112, 24, replace_stray_green=True)

    return grid


def encode_rom_blocks(grid: list[list[int]]) -> bytes:
    """Pack 128x32 sheet into 16 x 128-byte 16x16 blocks matching 8-stage NMI DMA order."""
    out = bytearray()
    for by in range(2):
        for bx in range(8):
            x0, y0 = bx * 16, by * 16
            out.extend(kit.encode_tile_4bpp(grid, x0 + 0, y0 + 0))
            out.extend(kit.encode_tile_4bpp(grid, x0 + 8, y0 + 0))
            out.extend(kit.encode_tile_4bpp(grid, x0 + 0, y0 + 8))
            out.extend(kit.encode_tile_4bpp(grid, x0 + 8, y0 + 8))
    assert len(out) == 2048
    return bytes(out)


def decode_rom_blocks(raw: bytes) -> list[list[int]]:
    assert len(raw) == 2048
    grid = kit.new_grid(SHEET_W, SHEET_H)
    off = 0
    for by in range(2):
        for bx in range(8):
            x0, y0 = bx * 16, by * 16
            for dy in (0, 8):
                for dx in (0, 8):
                    tile = kit.decode_tile_4bpp(raw, off)
                    off += 32
                    for ty in range(8):
                        for tx in range(8):
                            grid[y0 + dy + ty][x0 + dx + tx] = tile[ty][tx]
    return grid


def build_wave2_bytes() -> bytes:
    return encode_rom_blocks(builtin_sheet_grid())


def _used_indices(grid: list[list[int]]) -> set[int]:
    return {v for row in grid for v in row if v > 0}


def write_all_outputs(grid: list[list[int]]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_4BPP.write_bytes(encode_rom_blocks(grid))
    OUT_YAZE_4BPP.write_bytes(kit.encode_yaze_4bpp_sheet(grid))
    OUT_YAZE_PAL.write_bytes(kit.encode_bgr555_pal(LW_SP4_WORDS))
    pal_rgb = kit.make_unique_strip_palette(LW_SP4_WORDS, preferred_indices=_used_indices(grid))
    kit.save_editable_png(grid, OUT_EDITABLE_PNG, pal_rgb, include_strip=True)


def render_preview(grid: list[list[int]], out_path: Path) -> None:
    """Render 4x compiled verification preview assembling EVERY pose purely from Slot 1 tiles."""
    from PIL import Image, ImageDraw

    def blit_tile8(canvas_g: list[list[int]], chr_id: int, dx: int, dy: int, hflip: bool = False) -> None:
        rel = chr_id - 0x40
        tx = (rel & 0x0F) * 8
        ty = (rel >> 4) * 8
        for y in range(8):
            for x in range(8):
                sx = (7 - x) if hflip else x
                v = grid[ty + y][tx + sx]
                if v:
                    canvas_g[dy + y][dx + x] = v

    def blit_tile16(canvas_g: list[list[int]], chr_id: int, dx: int, dy: int, hflip: bool = False) -> None:
        if not hflip:
            blit_tile8(canvas_g, chr_id + 0x00, dx + 0, dy + 0, False)
            blit_tile8(canvas_g, chr_id + 0x01, dx + 8, dy + 0, False)
            blit_tile8(canvas_g, chr_id + 0x10, dx + 0, dy + 8, False)
            blit_tile8(canvas_g, chr_id + 0x11, dx + 8, dy + 8, False)
        else:
            blit_tile8(canvas_g, chr_id + 0x01, dx + 0, dy + 0, True)
            blit_tile8(canvas_g, chr_id + 0x00, dx + 8, dy + 0, True)
            blit_tile8(canvas_g, chr_id + 0x11, dx + 0, dy + 8, True)
            blit_tile8(canvas_g, chr_id + 0x10, dx + 8, dy + 8, True)

    def compose_16x24(top: int, bl: int, br: int, hflip: bool = False) -> list[list[int]]:
        g = kit.new_grid(16, 24)
        blit_tile16(g, top, 0, 0, hflip)
        if not hflip:
            blit_tile8(g, bl, 0, 16, False)
            blit_tile8(g, br, 8, 16, False)
        else:
            blit_tile8(g, br, 0, 16, True)
            blit_tile8(g, bl, 8, 16, True)
        return g

    def compose_peddler(hflip: bool = False) -> list[list[int]]:
        g = kit.new_grid(32, 32)
        if not hflip:
            blit_tile16(g, 0x40, 0, 0, False)
            blit_tile16(g, 0x42, 16, 0, False)
            blit_tile16(g, 0x60, 0, 16, False)
            blit_tile16(g, 0x62, 16, 16, False)
        else:
            blit_tile16(g, 0x42, 0, 0, True)
            blit_tile16(g, 0x40, 16, 0, True)
            blit_tile16(g, 0x62, 0, 16, True)
            blit_tile16(g, 0x60, 16, 16, True)
        return g

    def to_rgba(g: list[list[int]]) -> Image.Image:
        h, w = len(g), len(g[0])
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        px = im.load()
        for y in range(h):
            for x in range(w):
                v = g[y][x]
                if v:
                    px[x, y] = LW_SP4_RGB[v] + (255,)
        return im

    poses = [
        ("Peddler L",  compose_peddler(False)),
        ("Peddler R",  compose_peddler(True)),
        ("Post F0",    compose_16x24(0x44, 0x64, 0x65, False)),
        ("Post F1",    compose_16x24(0x46, 0x74, 0x75, False)),
        ("Carp F0",    compose_16x24(0x48, 0x66, 0x67, False)),
        ("Carp F1",    compose_16x24(0x4A, 0x76, 0x77, False)),
        ("Anju F0",    compose_16x24(0x4C, 0x68, 0x69, False)),
        ("Anju Wave",  compose_16x24(0x4E, 0x68, 0x69, False)),
        ("Granny",     compose_16x24(0x6A, 0x78, 0x79, False)),
        ("Elder F0",   compose_16x24(0x6C, 0x6E, 0x6F, False)),
        ("Elder F1",   compose_16x24(0x6C, 0x7E, 0x7F, False)),
    ]

    W, H = 1220, 460
    canvas = Image.new("RGBA", (W, H), (22, 28, 38, 255))
    dr = ImageDraw.Draw(canvas)
    dr.text((20, 12), "WAYWARD VILLAGE WAVE 2 - COMPILED 4BPP PREVIEW (4x LIVE UNIVERSAL LW SP4, 0 CGRAM EDITS)", fill=(255, 213, 86, 255))
    dr.rounded_rectangle([18, 38, W - 18, 224], radius=10, fill=(78, 146, 70, 255), outline=(48, 98, 44, 255), width=2)

    cx = 34
    for label, g in poses:
        im = to_rgba(g).resize((len(g[0]) * 4, len(g) * 4), Image.NEAREST)
        dr.text((cx, 48), label, fill=(246, 250, 240, 255))
        bot_y = 206
        sw = max(36, int(im.width * 0.72))
        mx = cx + im.width // 2
        dr.ellipse([mx - sw // 2, bot_y - 6, mx + sw // 2, bot_y + 6], fill=(42, 88, 38, 255))
        canvas.alpha_composite(im, (cx, bot_y - im.height))
        cx += im.width + 24

    dr.text((20, 246), "COMPILED 128x32 SLOT 1 VRAM SHEET (PACK 1, $5400-$57FF, CHR $40-$7F, 2,048 B = 8 NMI STAGES @ 256 B/f):", fill=(168, 206, 255, 255))
    sheet_im = to_rgba(grid).resize((SHEET_W * 4, SHEET_H * 4), Image.NEAREST)
    sx0, sy0 = 20, 272
    dr.rectangle([sx0 - 2, sy0 - 2, sx0 + SHEET_W * 4 + 2, sy0 + SHEET_H * 4 + 2], fill=(32, 54, 82, 255), outline=(120, 160, 210, 255), width=2)
    canvas.alpha_composite(sheet_im, (sx0, sy0))
    for bx in range(1, 8):
        dr.line([(sx0 + bx * 64, sy0), (sx0 + bx * 64, sy0 + 128)], fill=(255, 255, 255, 110), width=1)
    dr.line([(sx0, sy0 + 64), (sx0 + 512, sy0 + 64)], fill=(255, 255, 255, 110), width=1)

    legend_lines = [
        "Stage 1 ($80->$81): $40 Peddler TL      + $42 Peddler TR",
        "Stage 2 ($81->$82): $44 Postman F0 Top  + $46 Postman F1 Top",
        "Stage 3 ($82->$83): $48 Carpenter F0 T  + $4A Carpenter F1 T",
        "Stage 4 ($83->$84): $4C Anju Stand Top  + $4E Anju Cheer Top",
        "Stage 5 ($84->$85): $60 Peddler BL      + $62 Peddler BR",
        "Stage 6 ($85->$86): $64/$74 Postman Bot + $66/$76 Carpenter Bot",
        "Stage 7 ($86->$87): $68/$78 Anju/Granny + $6A Granny Top",
        "Stage 8 ($87->$01): $6C Elder Top       + $6E/$7E Elder F0/F1 Bot",
    ]
    ly = sy0 + 4
    for line in legend_lines:
        dr.text((sx0 + 532, ly), line, fill=(224, 232, 246, 255))
        ly += 16

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="Verify tracked .4bpp and Yaze editable files match.")
    ap.add_argument("--export-editable", action="store_true", help="Export Yaze editable PNG/4BPP/PAL from tracked .4bpp.")
    ap.add_argument("--from-png", type=Path, help="Import edits from a 128x32 or 128x40 PNG and update outputs.")
    ap.add_argument("--from-yaze-4bpp", type=Path, help="Import edits from a 2048 B linear Yaze 4BPP sheet.")
    ap.add_argument("--preview", type=Path, help="Render a 4x compiled verification preview PNG.")
    args = ap.parse_args()

    if args.from_png:
        grid = kit.decode_editable_png(args.from_png, expected_height=SHEET_H, fallback_palette_rgb=LW_SP4_RGB)
        write_all_outputs(grid)
        print(f"Imported PNG {args.from_png} -> updated {OUT_4BPP.relative_to(ROOT)} + Yaze editable bundle.")
    elif args.from_yaze_4bpp:
        grid = kit.decode_yaze_4bpp_sheet(args.from_yaze_4bpp.read_bytes(), expected_height=SHEET_H)
        write_all_outputs(grid)
        print(f"Imported Yaze 4BPP {args.from_yaze_4bpp} -> updated {OUT_4BPP.relative_to(ROOT)} + Yaze editable bundle.")
    elif args.export_editable:
        grid = decode_rom_blocks(OUT_4BPP.read_bytes()) if OUT_4BPP.exists() else builtin_sheet_grid()
        write_all_outputs(grid)
        print(f"Exported Yaze editable bundle in {OUT_DIR.relative_to(ROOT)}.")
    elif args.check:
        expected_grid = builtin_sheet_grid()
        expected_rom = encode_rom_blocks(expected_grid)
        expected_yaze = kit.encode_yaze_4bpp_sheet(expected_grid)
        expected_pal = kit.encode_bgr555_pal(LW_SP4_WORDS)
        for path, exp in (
            (OUT_4BPP, expected_rom),
            (OUT_YAZE_4BPP, expected_yaze),
            (OUT_YAZE_PAL, expected_pal),
        ):
            if not path.exists() or path.read_bytes() != exp:
                print(f"MISMATCH: {path} differs from generator output", file=sys.stderr)
                return 1
        if not OUT_EDITABLE_PNG.exists():
            print(f"MISSING: {OUT_EDITABLE_PNG}", file=sys.stderr)
            return 1
        png_grid = kit.decode_editable_png(OUT_EDITABLE_PNG, expected_height=SHEET_H, fallback_palette_rgb=LW_SP4_RGB)
        if encode_rom_blocks(png_grid) != expected_rom:
            print(f"MISMATCH: {OUT_EDITABLE_PNG} does not round-trip to {OUT_4BPP}", file=sys.stderr)
            return 1
        print(f"OK: {OUT_4BPP.relative_to(ROOT)} (2048 B) + Yaze editable bundle match cleanly.")
        grid = expected_grid
    else:
        grid = builtin_sheet_grid()
        write_all_outputs(grid)
        print(f"Wrote {OUT_4BPP.relative_to(ROOT)} + Yaze editable bundle.")

    if args.preview:
        render_preview(grid, args.preview)
        print(f"Wrote preview: {args.preview}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
