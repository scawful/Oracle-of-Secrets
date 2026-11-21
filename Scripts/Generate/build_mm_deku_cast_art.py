#!/usr/bin/env python3
"""Generate, verify, and Yaze round-trip the 4BPP MM Deku Royal Cast NPC art:
  - MM Deku King ($A0 Sub $03): 24x32 royal monarch holding hibiscus flower scepter
      (2 full poses: F0 commanding stance + F1 blink/raised scepter, H-flip L/R)
  - Deku Palace Guard ($A0 Sub $04): 16x24 palace sentinel
      (Down, Up, Left, Right=H-flip + walk cycle)
  - Swamp Explorer ($A0 Sub $05): 16x24 swamp traveler
      (Down, Up, Left, Right=H-flip + walk cycle)

All 3 MM Deku Royal Cast NPCs pack cleanly into ONE 2,048-byte ($0800 = 16 x 16x16 blocks)
Slot 1 VRAM sheet (OBJ Page 1 $5400-$57FF, CHR $40-$7F, streamed in 8 NMI stages <= 256 B/f):
  Row 0 ($5400-$55FF):
    Stage 1 ($80 -> $81): $40 King TL F0      + $42/$43 King TR Scepter F0/F1 Top
    Stage 2 ($81 -> $82): $44 Guard Down Top  + $46 Guard Up Top
    Stage 3 ($82 -> $83): $48 Guard Left Top  + $4A Explorer Down Top
    Stage 4 ($83 -> $84): $4C Explorer Up Top + $4E Explorer Left Top
  Row 1 ($5600-$57FF):
    Stage 5 ($84 -> $85): $60 King BL F0      + $62/$63 King BR Scepter F0/F1 Bot
    Stage 6 ($85 -> $86): $64/$74 Guard D/U B + $66/$76 Guard Left F0/F1 Bot
    Stage 7 ($86 -> $87): $68/$78 Expl D/U B  + $6A/$7A Explorer Left F0/F1 Bot
    Stage 8 ($87 -> $01): $6C King TL F1 Blink + $6E King BL F1 Sway

Palette: Custom 15-color SP-6 (`mm_deku_cast` in yaze_4bpp_kit.py, synced via LoadDayNightPaletteEffect).
C1..C7 are immune to Liftables SP-6 HIGH writes; C8..C15 align dark/leaf ramps cleanly.

Usage:
  python3 Scripts/Generate/build_mm_deku_cast_art.py [--check] [--export-editable]
  python3 Scripts/Generate/build_mm_deku_cast_art.py --from-donors
  python3 Scripts/Generate/build_mm_deku_cast_art.py --from-png PATH
  python3 Scripts/Generate/build_mm_deku_cast_art.py --from-yaze-4bpp PATH
  python3 Scripts/Generate/build_mm_deku_cast_art.py --preview OUT.png
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))
import yaze_4bpp_kit as kit  # noqa: E402

OUT_DIR = ROOT / "Data/graphics/npcs"
OUT_4BPP = OUT_DIR / "mm_deku_cast.4bpp"
OUT_EDITABLE_PNG = OUT_DIR / "mm_deku_cast_editable.png"
OUT_YAZE_4BPP = OUT_DIR / "mm_deku_cast_yaze_4bpp.bin"
OUT_YAZE_PAL = OUT_DIR / "mm_deku_cast_yaze_palette.pal"

DEFAULT_DONOR_ROYAL = Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/Graphics/Deku royal family.png")
DEFAULT_DONOR_PREVIEW = Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/Graphics/GoronDekuZoraPreview.png")

SHEET_W = 128
SHEET_H = 32

PAL_WORDS = kit.BUILTIN_PALETTES_BGR555["mm_deku_cast"]
PAL_RGB = kit.palette_words_to_rgb(PAL_WORDS)

# 0=. Transparent, 1=w White, 2=g Gold, 3=a Amber, 4=r Crimson, 5=c Charcoal,
# 6=p BrightPurple, 7=P DeepPurple, 8=d DarkUmber, 9=k NearBlack, 10=b MidBark,
# 11=e DeepEmerald, 12=l BrightEmerald, 13=t WarmTan, 14=y PaleHoney, 15=o Orange
IDX_TO_CH = ".wgarcpPdkbeltyo"
CH_TO_IDX: dict[str, int] = {ch: i for i, ch in enumerate(IDX_TO_CH)}


def _quantize_from_donors(
    donor_royal: Path = DEFAULT_DONOR_ROYAL,
    donor_preview: Path = DEFAULT_DONOR_PREVIEW,
) -> list[list[int]]:
    """Build the 128x32 cast sheet directly from the reference donor sheets."""
    from PIL import Image

    if not donor_royal.exists() or not donor_preview.exists():
        raise FileNotFoundError(f"Donor PNGs not found: {donor_royal}, {donor_preview}")

    def nearest_idx(rgb: tuple[int, int, int]) -> int:
        r, g, b = rgb[:3]
        best_i = 9
        best_d = 1 << 60
        for i in range(1, 16):
            pr, pg, pb = PAL_RGB[i]
            d = (r - pr) ** 2 * 3 + (g - pg) ** 2 * 4 + (b - pb) ** 2 * 2
            if d < best_d:
                best_d = d
                best_i = i
        return best_i

    def quant_crop(im: Image.Image, box: tuple[int, int, int, int], bg_rgb: tuple[int, int, int]) -> list[list[int]]:
        sub = im.crop(box).convert("RGBA")
        w, h = sub.size
        px = sub.load()
        g = [[0] * w for _ in range(h)]
        for y in range(h):
            for x in range(w):
                r, gr, b, a = px[x, y]
                if a < 128:
                    continue
                if abs(r - bg_rgb[0]) <= 8 and abs(gr - bg_rgb[1]) <= 8 and abs(b - bg_rgb[2]) <= 8:
                    continue
                g[y][x] = nearest_idx((r, gr, b))
        return g

    def trim_rows_cols(g: list[list[int]]) -> list[list[int]]:
        while g and all(v == 0 for v in g[0]):
            g.pop(0)
        while g and all(v == 0 for v in g[-1]):
            g.pop()
        if not g:
            return g
        minx = min((x for row in g for x, v in enumerate(row) if v), default=0)
        maxx = max((x for row in g for x, v in enumerate(row) if v), default=len(g[0]) - 1)
        return [row[minx : maxx + 1] for row in g]

    def crisp_outline(g: list[list[int]]) -> list[list[int]]:
        h, w = len(g), len(g[0])
        out = [list(r) for r in g]
        d_idx = CH_TO_IDX["d"]
        k_idx = CH_TO_IDX["k"]
        for y in range(h):
            for x in range(w):
                if g[y][x] == d_idx:
                    for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                        ny, nx = y + dy, x + dx
                        if ny < 0 or ny >= h or nx < 0 or nx >= w or g[ny][nx] == 0:
                            out[y][x] = k_idx
                            break
        return out

    def place_16x24(src: list[list[int]]) -> list[list[int]]:
        h, w = len(src), len(src[0])
        out = [[0] * 16 for _ in range(24)]
        ox = (16 - w) // 2
        oy = 24 - h
        for y in range(h):
            for x in range(w):
                out[oy + y][ox + x] = src[y][x]
        return out

    def make_walk_l_bot(bot_f0: list[list[int]]) -> list[list[int]]:
        """Create crisp left-profile F1 stride from an 16x8 bottom tile pair."""
        out = [list(r) for r in bot_f0]
        # Advance leading left foot forward 1px & trailing heel slightly up 1px
        for y in range(4, 7):
            row = out[y]
            shifted = [0] * 16
            for x in range(1, 15):
                if x <= 7 and row[x + 1]:
                    shifted[x] = row[x + 1]
                elif x > 7 and row[x - 1]:
                    shifted[x] = row[x - 1]
                elif row[x]:
                    shifted[x] = row[x]
            out[y] = shifted
        # Bottom soles: step stride gap
        out[7] = [0] * 16
        for x in range(16):
            if 4 <= x <= 6 or 9 <= x <= 11:
                if bot_f0[6][x] or bot_f0[7][x]:
                    out[7][x] = CH_TO_IDX["k"]
        return out

    royal = Image.open(donor_royal).convert("RGBA")
    prev = Image.open(donor_preview).convert("RGBA")
    bg_royal = royal.getpixel((0, 0))[:3]
    bg_prev = prev.getpixel((0, 0))[:3]

    # --- 1. MM Deku King (24x32) ---
    king_raw = quant_crop(royal, (122, 8, 151, 51), bg_rgb=bg_royal)
    row_map_from_k04 = [
        4, 6, 7,                # plumes
        9, 11, 13, 15, 16,      # crown tines + rim
        17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 28, 30, 31, 33, 34, 35,
        36, 37, 38, 39, 41, 43, 44, 46,
    ]
    king_body = [[0] * 24 for _ in range(32)]
    for y, k_idx in enumerate(row_map_from_k04):
        src = king_raw[k_idx - 4]
        for dx in range(20):
            sx = 8 + dx
            if sx < len(src) and src[sx]:
                king_body[y][4 + dx] = src[sx]
        if len(src) > 28 and src[28] and king_body[y][23] == 0:
            king_body[y][23] = src[28]
    # Mirror body horizontally so face/crown sit cleanly in left 16x32 + scepter goes on clean right x=18..22!
    king_f0 = [list(reversed(r)) for r in king_body]
    # Erase clipped edge fringe on right cols 19..23 and paint a clean royal hibiscus scepter at x=19..22!
    for y in range(32):
        for x in range(19, 24):
            king_f0[y][x] = 0
    scepter_art = {
        11: (19, "krrk"),
        12: (18, "krork"),
        13: (18, "krwrk"),
        14: (19, "krrk"),
        15: (19, "kggk"),
        16: (20, "kdk"),
        17: (20, "kek"),
        18: (20, "klk"),
        19: (20, "kek"),
        20: (20, "kelk"),
        21: (20, "kdk"),
        22: (20, "kel"),
        23: (20, "kle"),
        24: (20, "kel"),
        25: (20, "kle"),
        26: (20, "kdk"),
        27: (20, "kel"),
        28: (20, "kle"),
        29: (20, "kel"),
        30: (20, "kdk"),
        31: (20, "kk"),
    }
    for y, (sx0, pat) in scepter_art.items():
        for i, ch in enumerate(pat):
            king_f0[y][sx0 + i] = CH_TO_IDX[ch]
    # Tidy small stray wing tip on left edge (y=19..22)
    king_f0[19][1] = CH_TO_IDX["k"]
    king_f0[20][2] = CH_TO_IDX["k"]
    king_f0[21][4] = 0
    king_f0[22][4] = 0

    # F1 King: squinting/commanding blink + raised glowing scepter + cape/foot bob
    king_f1 = [list(r) for r in king_f0]
    # Blink upper white sclera into golden-bark brow shadow
    for x in (11, 12, 13, 14):
        if king_f1[21][x] == CH_TO_IDX["w"]:
            king_f1[21][x] = CH_TO_IDX["k"]
    # Raise scepter by 2px & brighten flower orb on right 8x32 col (x=16..23)
    scepter_f1 = {
        9:  (19, "krrk"),
        10: (18, "krorok"),
        11: (18, "krwgwk"),
        12: (19, "krrk"),
        13: (19, "kggk"),
        14: (20, "kdk"),
        15: (20, "kek"),
        16: (20, "klk"),
        17: (20, "kek"),
        18: (20, "klk"),
        19: (20, "kek"),
        20: (20, "kelk"),
        21: (20, "kdk"),
        22: (20, "kel"),
        23: (20, "kle"),
        24: (20, "kel"),
        25: (20, "kle"),
        26: (20, "kdk"),
        27: (20, "kel"),
        28: (20, "kle"),
        29: (20, "kk"),
    }
    for y in range(9, 32):
        for x in range(18, 24):
            if y >= 11 or x >= 19:
                king_f1[y][x] = 0
    # Restore body overlap at x=18 for rows 16..28
    for y in range(16, 29):
        king_f1[y][18] = king_f0[y][18]
    for y, (sx0, pat) in scepter_f1.items():
        for i, ch in enumerate(pat):
            if sx0 + i < 24:
                king_f1[y][sx0 + i] = CH_TO_IDX[ch]
    # Subtle royal cloak shift on bottom-left rows 26..31
    for x in range(4, 17):
        if king_f1[29][x] == CH_TO_IDX["a"]:
            king_f1[29][x] = CH_TO_IDX["g"]

    # --- 2. Palace Guard & Swamp Explorer (16x24) ---
    gd = place_16x24(crisp_outline(trim_rows_cols(quant_crop(prev, (348, 118, 368, 144), bg_rgb=bg_prev))))
    gu = place_16x24(crisp_outline(trim_rows_cols(quant_crop(prev, (348, 142, 368, 168), bg_rgb=bg_prev))))
    gl = place_16x24(crisp_outline(trim_rows_cols(quant_crop(prev, (348, 166, 368, 192), bg_rgb=bg_prev))))
    ed = place_16x24(crisp_outline(trim_rows_cols(quant_crop(prev, (366, 118, 386, 144), bg_rgb=bg_prev))))
    eu = place_16x24(crisp_outline(trim_rows_cols(quant_crop(prev, (366, 142, 386, 168), bg_rgb=bg_prev))))
    el = place_16x24(crisp_outline(trim_rows_cols(quant_crop(prev, (366, 166, 386, 192), bg_rgb=bg_prev))))

    sheet = kit.new_grid(SHEET_W, SHEET_H)

    def blit_rect(src: list[list[int]], sx: int, sy: int, w: int, h: int, dx: int, dy: int) -> None:
        for y in range(h):
            for x in range(w):
                sheet[dy + y][dx + x] = src[sy + y][sx + x]

    # Top row ($40..$4E, y=0..15)
    blit_rect(king_f0, 0, 0, 16, 16, 0, 0)     # $40: King TL F0
    blit_rect(king_f0, 16, 0, 8, 16, 16, 0)    # $42/$52: King TR F0
    blit_rect(king_f1, 16, 0, 8, 16, 24, 0)    # $43/$53: King TR F1
    blit_rect(gd, 0, 0, 16, 16, 32, 0)         # $44: Guard Down Top
    blit_rect(gu, 0, 0, 16, 16, 48, 0)         # $46: Guard Up Top
    blit_rect(gl, 0, 0, 16, 16, 64, 0)         # $48: Guard Left Top
    blit_rect(ed, 0, 0, 16, 16, 80, 0)         # $4A: Explorer Down Top
    blit_rect(eu, 0, 0, 16, 16, 96, 0)         # $4C: Explorer Up Top
    blit_rect(el, 0, 0, 16, 16, 112, 0)        # $4E: Explorer Left Top

    # Bottom row ($60..$6E, y=16..31)
    blit_rect(king_f0, 0, 16, 16, 16, 0, 16)   # $60: King BL F0
    blit_rect(king_f0, 16, 16, 8, 16, 16, 16)  # $62/$72: King BR F0
    blit_rect(king_f1, 16, 16, 8, 16, 24, 16)  # $63/$73: King BR F1
    blit_rect(gd, 0, 16, 16, 8, 32, 16)        # $64/$65: Guard Down Bot
    blit_rect(gu, 0, 16, 16, 8, 32, 24)        # $74/$75: Guard Up Bot
    blit_rect(gl, 0, 16, 16, 8, 48, 16)        # $66/$67: Guard Left Bot F0
    blit_rect(make_walk_l_bot(gl[16:24]), 0, 0, 16, 8, 48, 24)  # $76/$77: Guard Left Bot F1
    blit_rect(ed, 0, 16, 16, 8, 64, 16)        # $68/$69: Explorer Down Bot
    blit_rect(eu, 0, 16, 16, 8, 64, 24)        # $78/$79: Explorer Up Bot
    blit_rect(el, 0, 16, 16, 8, 80, 16)        # $6A/$6B: Explorer Left Bot F0
    blit_rect(make_walk_l_bot(el[16:24]), 0, 0, 16, 8, 80, 24)  # $7A/$7B: Explorer Left Bot F1
    blit_rect(king_f1, 0, 0, 16, 16, 96, 16)   # $6C: King TL F1 Blink
    blit_rect(king_f1, 0, 16, 16, 16, 112, 16) # $6E: King BL F1 Sway
    return sheet


# Deterministic built-in 128x32 sheet (populated/locked after donor generation check).
BUILTIN_SHEET_ASCII: tuple[str, ...] = (
    "......P.....P...................................................................................................................",
    "...PPwpP.PPwpP.PwwP.....wwP.....................................................................................................",
    "..PwwppP..PwpP..Pwp.....Pwp.....................................................................................................",
    ".....PPa....Pa...aP......aP.....................................................................................................",
    "......ga...ga...ga......ga..............................................ee......................................................",
    ".......ga.gaa.gag.......g..............ee..............ee..............elee.....................................................",
    ".......aaaagaaaaa.......a.............elee............elee.............beeb............................................ee.......",
    "......aogooaaoogoa......oa............beeb............beeb............boootb...........ee..............ee.............eele......",
    ".....kagoaaPcaaogak.....gak..........boootb..........boootb...........bbbbbb..........elee............elee............keek......",
    ".....kaaacpPpPcaaak.....aakkrrk......bbbbbb..........bbbbbb..........bbggyybb.........keek............keek...........kobbok.....",
    "....kbcccbpPpbcPccb.....cckrorok...ebbggyybbe......ebbggyybbe........bobbbbtb........kobbok..........kobbok..........kaooabk....",
    "....koPcobpPpbocpcokrrk.pckrwgwk..elbobbbbtble....elbobbbbtble......kybbeettb.......kbaooabk........kbaooabk........kobbbbok....",
    "...kbcPPbbpPpbbcpPkrork.pP.krrk....krgdabdgrk......kbbotttbbk.......kgrelebbbk......kobbbbok........kobbbbok........kdooooddk...",
    "...koPppcoPPPocPppkrwrk.pp.kggk...kyrrddddrryk....kabbbbbbbbak.....kdrryeaabbk.....kddooooddk......kddooooddk......kddddddddk...",
    "...kcpkPcbbPbcPpkPpkrrk.kP..kdk..kybadbyybdabyk..kybaabbbbbabyk...kyabbaaabbbk.....kddddddddk......kddddddddk......kdddddddddk..",
    "..kcPpkpPcobocppkppkggk.kp..kek.kybdbdakkadbdbykkybdbayyyyabdbyk..kbedbbdadbbk....kyddddddddyk....kyddddddddyk.....kgrddddddyk..",
    "..kckPPkpacbccakppP.kdk.ppP.klk.kyddeldaadleddyk...eledddadbk.....kadrgddgrdak....kdddddddyybk........P.....P.....kckPPkpacbccak",
    "..kppkPkaoakkaoaPkk.kek.Pkk.kek.kaakbeaddaebkaak....eaadabdbk.....kayddddddyak...kybbyyyyybbbk.....PPwpP.PPwpP.P..kppkPkaoakkaoa",
    "..kpkpakagoaaogakap.klk.kap.klk.kak.kbbaabbk.kak....kabbbdbk......kbadbyybdabk...kbdbbbbbbbbbk....PwwppP..PwpP....kpkpakagoaaoga",
    ".kkkPagokkkkkkkkoga.kek.oga.kek..k...kdbbdk...k......kkdddk........kbdakkadbk.....kkbbbbbbbbk........PPa....Pa...kkkPagokkkkkkkk",
    "..kkkkakkgtkktgkkak.kelkkak.kelk......kddk.............kbk..........kbdaadbk........kbbbbbbk..........ga...ga.....kkkkakkgtkktgk",
    "......kagawwwwagak..kdk.ak..kdk......kaddak............kak.........kbddkkddbk........kddddk............ga.gaa.ga......kagawkkkag",
    ".....aagakwkkwkagaa.kel.gaa.kel.....kybkkbyk..........kybk.........kyak..kayk.........kybk.............aaaagaaaa.....aagakwkkwka",
    ".....kddaaywwyaaddd.kle.ddd.kle......kk..kk............kk...........kk....kk...........kk.............aogooaaoog.....kddaaywwyaa",
    "....kdkogogaogogokd.kel.okd.kel.kyddbaayyaabddyk...eledddadbk.....kayddddddyak....kdddddddyybk.......kagoaaPcaao....kdkogogaogog",
    "...kddkkdgdaodgdkkk.kle.kkk.kle.kaakbbaaaabbkaak....eaadabdbk.....kaayyyyyyaak...kybbyyyyybbbk.......kaaacpPpPca...kddkkdgdaodgd",
    "...kdkkkkddkkddkkk..kdk.kk..kdk.kak.kbbaabbk.kak....kabbbdbk......kbaaayyaaabk...kbdbbbbbbbbbk......kbcccbpPpbcP...kdkkkkddkkddk",
    "..kddkakkkkkkkkkk...kel.k...kel..k...kdbbdk...k......kkdddk........kbaaaaaabk.....kkbbbbbbbbk.......koPcobpPpboc..kddkakkkkkkkkk",
    "......g.kkkgokkk....kle.....kle.......kddk............kbkbk.........kbbbbbbk.......kbbbbbbbbk......kbcPPbbpPpbbc......g.kkkgokkk",
    "........kakaakak....kel.....kk.......kaddak...........kakak........kbddkkddbk.......kddddddk.......koPppcoPPPocP........kgkggkgk",
    ".......kbak..kabk...kdk.k...........kybkkbyk.........kybybk........kyak..kayk........kybybk........kcpkPcbbPbcPp.......kbak..kab",
    "........kk....kk....kk...............kk..kk...........k..k..........kk....kk..........k..k........kcPpkpPcobocpp........kk....kk",
)


def builtin_sheet_grid() -> list[list[int]]:
    if not BUILTIN_SHEET_ASCII:
        return _quantize_from_donors()
    assert len(BUILTIN_SHEET_ASCII) == SHEET_H
    grid: list[list[int]] = []
    for row in BUILTIN_SHEET_ASCII:
        assert len(row) == SHEET_W
        grid.append([CH_TO_IDX[ch] for ch in row])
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


def build_cast_bytes() -> bytes:
    return encode_rom_blocks(builtin_sheet_grid())


def _used_indices(grid: list[list[int]]) -> set[int]:
    return {v for row in grid for v in row if v > 0}


def write_all_outputs(grid: list[list[int]]) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_4BPP.write_bytes(encode_rom_blocks(grid))
    OUT_YAZE_4BPP.write_bytes(kit.encode_yaze_4bpp_sheet(grid))
    OUT_YAZE_PAL.write_bytes(kit.encode_bgr555_pal(PAL_WORDS))
    pal_rgb = kit.make_unique_strip_palette(PAL_WORDS, preferred_indices=_used_indices(grid))
    kit.save_editable_png(grid, OUT_EDITABLE_PNG, pal_rgb, include_strip=True)


def render_preview(grid: list[list[int]], out_path: Path) -> None:
    """Render 4x compiled verification preview assembling EVERY pose from Slot 1 tiles."""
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

    def compose_king(f1: bool = False, hflip: bool = False) -> list[list[int]]:
        g = kit.new_grid(24, 32)
        tl = 0x6C if f1 else 0x40
        bl = 0x6E if f1 else 0x60
        c = 1 if f1 else 0
        if not hflip:
            blit_tile16(g, tl, 0, 0, False)
            blit_tile16(g, bl, 0, 16, False)
            blit_tile8(g, 0x42 + c, 16, 0, False)
            blit_tile8(g, 0x52 + c, 16, 8, False)
            blit_tile8(g, 0x62 + c, 16, 16, False)
            blit_tile8(g, 0x72 + c, 16, 24, False)
        else:
            blit_tile16(g, tl, 8, 0, True)
            blit_tile16(g, bl, 8, 16, True)
            blit_tile8(g, 0x42 + c, 0, 0, True)
            blit_tile8(g, 0x52 + c, 0, 8, True)
            blit_tile8(g, 0x62 + c, 0, 16, True)
            blit_tile8(g, 0x72 + c, 0, 24, True)
        return g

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

    def to_rgba(g: list[list[int]]) -> Image.Image:
        h, w = len(g), len(g[0])
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        px = im.load()
        for y in range(h):
            for x in range(w):
                v = g[y][x]
                if v:
                    px[x, y] = PAL_RGB[v] + (255,)
        return im

    poses = [
        ("King F0",    compose_king(False, False)),
        ("King F1",    compose_king(True, False)),
        ("Guard D",    compose_16x24(0x44, 0x64, 0x65, False)),
        ("Guard U",    compose_16x24(0x46, 0x74, 0x75, False)),
        ("Guard L0",   compose_16x24(0x48, 0x66, 0x67, False)),
        ("Guard L1",   compose_16x24(0x48, 0x76, 0x77, False)),
        ("Guard R0",   compose_16x24(0x48, 0x66, 0x67, True)),
        ("Expl D",     compose_16x24(0x4A, 0x68, 0x69, False)),
        ("Expl U",     compose_16x24(0x4C, 0x78, 0x79, False)),
        ("Expl L0",    compose_16x24(0x4E, 0x6A, 0x6B, False)),
        ("Expl L1",    compose_16x24(0x4E, 0x7A, 0x7B, False)),
        ("Expl R0",    compose_16x24(0x4E, 0x6A, 0x6B, True)),
    ]

    W, H = 1220, 460
    canvas = Image.new("RGBA", (W, H), (22, 30, 26, 255))
    dr = ImageDraw.Draw(canvas)
    dr.text((20, 12), "MM DEKU ROYAL CAST ($A0 Sub 3-5) - COMPILED 4BPP PREVIEW (4x LIVE SP-6 PALETTE, SLOT 1 $5400-$57FF)", fill=(255, 213, 86, 255))
    dr.rounded_rectangle([18, 38, W - 18, 224], radius=10, fill=(64, 114, 58, 255), outline=(40, 78, 38, 255), width=2)

    cx = 34
    for label, g in poses:
        im = to_rgba(g).resize((len(g[0]) * 4, len(g) * 4), Image.NEAREST)
        dr.text((cx, 48), label, fill=(246, 250, 240, 255))
        bot_y = 206
        sw = max(36, int(im.width * 0.72))
        mx = cx + im.width // 2
        dr.ellipse([mx - sw // 2, bot_y - 6, mx + sw // 2, bot_y + 6], fill=(38, 72, 34, 255))
        canvas.alpha_composite(im, (cx, bot_y - im.height))
        cx += im.width + 20

    dr.text((20, 246), "COMPILED 128x32 SLOT 1 VRAM SHEET ($5400-$57FF, CHR $40-$7F, 2,048 B = 8 NMI STAGES @ 256 B/f):", fill=(168, 226, 185, 255))
    sheet_im = to_rgba(grid).resize((SHEET_W * 4, SHEET_H * 4), Image.NEAREST)
    sx0, sy0 = 20, 272
    dr.rectangle([sx0 - 2, sy0 - 2, sx0 + SHEET_W * 4 + 2, sy0 + SHEET_H * 4 + 2], fill=(32, 54, 42, 255), outline=(120, 190, 140, 255), width=2)
    canvas.alpha_composite(sheet_im, (sx0, sy0))
    for bx in range(1, 8):
        dr.line([(sx0 + bx * 64, sy0), (sx0 + bx * 64, sy0 + 128)], fill=(255, 255, 255, 110), width=1)
    dr.line([(sx0, sy0 + 64), (sx0 + 512, sy0 + 64)], fill=(255, 255, 255, 110), width=1)

    legend_lines = [
        "Stage 1 ($80->$81): $40 King TL F0       + $42/$43 King TR Scepter F0/F1",
        "Stage 2 ($81->$82): $44 Guard D Top      + $46 Guard U Top",
        "Stage 3 ($82->$83): $48 Guard L Top      + $4A Explorer D Top",
        "Stage 4 ($83->$84): $4C Explorer U Top   + $4E Explorer L Top",
        "Stage 5 ($84->$85): $60 King BL F0       + $62/$63 King BR Scepter F0/F1",
        "Stage 6 ($85->$86): $64/$74 Guard D/U B  + $66/$76 Guard L F0/F1 Bot",
        "Stage 7 ($86->$87): $68/$78 Expl D/U B   + $6A/$7A Explorer L F0/F1 Bot",
        "Stage 8 ($87->$01): $6C King TL F1 Blink + $6E King BL F1 Sway",
    ]
    ly = sy0 + 4
    for line in legend_lines:
        dr.text((sx0 + 532, ly), line, fill=(224, 240, 232, 255))
        ly += 16

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def format_ascii_rows(grid: list[list[int]]) -> str:
    lines = ["BUILTIN_SHEET_ASCII: tuple[str, ...] = ("]
    for row in grid:
        lines.append('    "' + "".join(IDX_TO_CH[v] for v in row) + '",')
    lines.append(")")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="Verify tracked .4bpp and Yaze editable files match.")
    ap.add_argument("--export-editable", action="store_true", help="Export Yaze editable PNG/4BPP/PAL from tracked .4bpp.")
    ap.add_argument("--from-donors", action="store_true", help="Regenerate cast art from donor PNGs in ReferenceLibrary.")
    ap.add_argument("--from-png", type=Path, help="Import edits from a 128x32 or 128x40 PNG and update outputs.")
    ap.add_argument("--from-yaze-4bpp", type=Path, help="Import edits from a 2048 B linear Yaze 4BPP sheet.")
    ap.add_argument("--dump-ascii", action="store_true", help="Print BUILTIN_SHEET_ASCII Python constant from generated grid.")
    ap.add_argument("--preview", type=Path, help="Render a 4x compiled verification preview PNG.")
    args = ap.parse_args()

    if args.from_png:
        grid = kit.decode_editable_png(args.from_png, expected_height=SHEET_H, fallback_palette_rgb=PAL_RGB)
        write_all_outputs(grid)
        print(f"Imported PNG {args.from_png} -> updated {OUT_4BPP.relative_to(ROOT)} + Yaze editable bundle.")
    elif args.from_yaze_4bpp:
        grid = kit.decode_yaze_4bpp_sheet(args.from_yaze_4bpp.read_bytes(), expected_height=SHEET_H)
        write_all_outputs(grid)
        print(f"Imported Yaze 4BPP {args.from_yaze_4bpp} -> updated {OUT_4BPP.relative_to(ROOT)} + Yaze editable bundle.")
    elif args.from_donors:
        grid = _quantize_from_donors()
        write_all_outputs(grid)
        print(f"Extracted donors -> updated {OUT_4BPP.relative_to(ROOT)} + Yaze editable bundle.")
    elif args.export_editable:
        grid = decode_rom_blocks(OUT_4BPP.read_bytes()) if OUT_4BPP.exists() else builtin_sheet_grid()
        write_all_outputs(grid)
        print(f"Exported Yaze editable bundle in {OUT_DIR.relative_to(ROOT)}.")
    elif args.check:
        expected_grid = builtin_sheet_grid()
        expected_rom = encode_rom_blocks(expected_grid)
        expected_yaze = kit.encode_yaze_4bpp_sheet(expected_grid)
        expected_pal = kit.encode_bgr555_pal(PAL_WORDS)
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
        png_grid = kit.decode_editable_png(OUT_EDITABLE_PNG, expected_height=SHEET_H, fallback_palette_rgb=PAL_RGB)
        if encode_rom_blocks(png_grid) != expected_rom:
            print(f"MISMATCH: {OUT_EDITABLE_PNG} does not round-trip to {OUT_4BPP}", file=sys.stderr)
            return 1
        print(f"OK: {OUT_4BPP.relative_to(ROOT)} (2048 B) + Yaze editable bundle match cleanly.")
        grid = expected_grid
    else:
        grid = builtin_sheet_grid()
        write_all_outputs(grid)
        print(f"Wrote {OUT_4BPP.relative_to(ROOT)} + Yaze editable bundle.")

    if args.dump_ascii:
        print(format_ascii_rows(grid))
    if args.preview:
        render_preview(grid, args.preview)
        print(f"Wrote preview: {args.preview}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
