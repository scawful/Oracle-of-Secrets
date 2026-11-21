#!/usr/bin/env python3
"""Generate, verify, and Yaze round-trip the 4BPP MM Deku King & River Zora Cast art:
  - MM Deku King ($A0 Sub $03): 24x32 royal monarch holding hibiscus flower scepter
      (2 full poses: F0 commanding stance + F1 blink/raised scepter, H-flip L/R)
  - Animated River Zora NPC ($34 Sub $00-$05):
      * Front Walk (16x24 F0/F1 stride)
      * Mouth-Open Talk (16x24 chattering jaw + fangs)
      * Back Walk (16x24 F0/F1 dorsal fin stride)
      * Side Walk Left/Right (16x24 F0/F1, H-flipped for Right)
      * Swim (16x16 emerging head closed/open-talk + 16x8 2-frame water ripple ring)
      * 3 selectable SP-6 palettes: Coral-Teal (Unified w/ King), Swamp Jade, Cobalt River

Both characters pack cleanly into ONE 2,048-byte ($0800 = 16 x 16x16 blocks)
Slot 1 VRAM sheet (OBJ Page 1 $5400-$57FF, CHR $40-$7F, streamed in 8 NMI stages <= 256 B/f):
  Row 0 ($5400-$55FF):
    Stage 1 ($80 -> $81): $40 King TL F0       + $42/$43 King TR Scepter F0/F1 Top
    Stage 2 ($81 -> $82): $44 Zora Front Top   + $46 Zora Mouth-Open Talk Top
    Stage 3 ($82 -> $83): $48 Zora Back Top    + $4A Zora Side-Left Top
    Stage 4 ($83 -> $84): $4C Zora Swim Closed + $4E Zora Swim Mouth-Talk
  Row 1 ($5600-$57FF):
    Stage 5 ($84 -> $85): $60 King BL F0       + $62/$63 King BR Scepter F0/F1 Bot
    Stage 6 ($85 -> $86): $64/$74 Zora Front Bot F0/F1 + $66/$76 Zora Back Bot F0/F1
    Stage 7 ($86 -> $87): $68/$78 Zora Side Bot F0/F1  + $6A/$7A Swim Ripple F0/F1
    Stage 8 ($87 -> $01): $6C King TL F1 Blink + $6E King BL F1 Sway

Palette: Custom 15-color SP-6 (`mm_deku_cast` default + `mm_deku_cast_zora_jade` +
`mm_deku_cast_zora_cobalt` in yaze_4bpp_kit.py, synced via LoadDayNightPaletteEffect).
C5/C13 isolate the River Zora body scale ramp cleanly from Deku King's indices.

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

SHEET_W = 128
SHEET_H = 32

PAL_WORDS = kit.BUILTIN_PALETTES_BGR555["mm_deku_cast"]
PAL_RGB = kit.palette_words_to_rgb(PAL_WORDS)

# 0=. Transparent, 1=w White, 2=g Gold, 3=a Amber, 4=r Crimson/Coral, 5=q AquaScaleHi,
# 6=p BrightPurple, 7=P DeepPurple, 8=d DarkUmber, 9=k NearBlack, 10=b MidBark,
# 11=e DeepEmerald, 12=l BrightEmerald, 13=T AquaScaleLo, 14=y PaleHoney, 15=o Orange/BrightCoral
IDX_TO_CH = ".wgarqpPdkbelTyo"
CH_TO_IDX: dict[str, int] = {ch: i for i, ch in enumerate(IDX_TO_CH)}

# Hand-authored 16x16 & 16x8 Animated River Zora NPC sprite blocks (ALTTP River Zora proportions)
RIVER_ZORA_BLOCKS: dict[str, tuple[str, ...]] = {
    "front_top": (
        "......krrk......",
        ".....krorrk.....",
        ".krk.krorrk.krk.",
        "koorkqrrrrqkrook",
        ".koorkqqqqkrook.",
        ".rkkqqqqqqqqkkr.",
        "..rkqqgqqgqkrk..",
        "..krkqgkkgqkrk..",
        "..kroqqqqqqork..",
        "..krkrrqqrrkrk..",
        "...kroooooork...",
        "...krwwqqwwrk...",
        "....kkrrrrkk....",
        "...kkqqTTqqkk...",
        "..kqqqqTTqqqqk..",
        "..kqqTTTTTTqqk..",
    ),
    "talk_top": (
        "................",
        "......krrk......",
        ".krk.krorrk.krk.",
        "koorqqrrrrqqrook",
        ".kroqqgqqgqqork.",
        ".krkrrqqqqrrkrk.",
        "..kroooooooorok.",
        "..krrkkwwkkrrk..",
        "..krkkkkkkkkrrk.",
        ".krrkkkkkkkkkrrk",
        ".krrkkkkkkkkkrrk",
        "..krrkkkkkkrrk..",
        "...krwkkkkwrk...",
        "...koorrrrook...",
        "..kkqroooorkqkk.",
        "..kqqTTTTTTqqk..",
    ),
    "back_top": (
        "......krrk......",
        ".....krorrk.....",
        ".krk.krorrk.krk.",
        "koorqqrorrqqrook",
        ".kroqqrorrqqork.",
        ".rkkoqrorrqokkr.",
        "..rokrrrrrrkor..",
        "..roorrkkrroor..",
        "..rkkqqrrqqkkr..",
        "..krqqqrrqqqrk..",
        ".krrqqqrrqqqrrk.",
        ".krkqqqrrqqqkrk.",
        "..kkqqqooqqqkk..",
        "...kkqqrrqqkk...",
        "..kqqqqrrqqqqk..",
        "..kqqqTTTTqqqk..",
    ),
    "side_top": (
        "......krrk......",
        ".....krorrk.....",
        "....krorrrrk....",
        "...kqqqqrorrk...",
        "..kqqggqqorrok..",
        ".kqqwgkqqorrrrk.",
        ".kqqqqqqqkrorrk.",
        ".kqqqqqqqkrrkk..",
        ".kroooqqqqork...",
        "..kkrooooqqqk...",
        "...kwwrrTTqqk...",
        "...krrrrTTqqk...",
        "....kkroTTqqk...",
        ".....kqqqqqqk...",
        "....kqqqTTqqk...",
        "....kqqqTTqqqk..",
    ),
    "swim_closed": (
        "................",
        "................",
        ".....kkkkkk.....",
        "....krorrrk.....",
        "...koorrrrork...",
        "..krrqqqqqqork..",
        ".kroqqqqqqqqrok.",
        "krrqqqqqqggqrokk",
        "roqqqqqqqgqkoork",
        "kroqqqqqqqqkrork",
        ".kroqroooorkork.",
        "..krrkwoowrkrrk.",
        "...krrkkkkkrrk..",
        "....krrrrrrrk...",
        ".....kkkkkkk....",
        "................",
    ),
    "swim_talk": (
        "................",
        ".....kkkkkk.....",
        "...kkrorrrrkk...",
        "..koorrrrrrrok..",
        "..kroqqgqqgqrk..",
        ".krrqqqqqqqqrrk.",
        ".kroorooooorork.",
        ".krkkwwkkwwkkrk.",
        ".krkkkkkkkkkkrk.",
        ".krrkkkkkkkkrrk.",
        "..krkkkkkkkkrrk.",
        "..krrwkkkkwrrk..",
        "...krrooooorrk..",
        "...kkrrrrrrrkk..",
        "....kkkkkkkkk...",
        "................",
    ),
    "front_bot_f0": (
        ".kqqqTTTTTTqqqk.",
        "kqqrkqqqqqqkrok.",
        "krrrkqqTTqqkrrk.",
        ".kk.kTTTTTTk.kk.",
        "....kqqkkqqk....",
        "....kqqkkrrk....",
        "....koork.kk....",
        ".....kkk........",
    ),
    "back_bot_f0": (
        ".kqqqTqrrqTqqqk.",
        "kqqrkqqrrqqkrok.",
        "krrrkqqrrqqkrrk.",
        ".kk.kqqooqqk.kk.",
        "....kqqkkqqk....",
        "....kqqkkrrk....",
        "....koork.kk....",
        ".....kkk........",
    ),
    "side_bot_f0": (
        "....kqqqTTqqqk..",
        "...kqqqTTTTqqk..",
        "...kqqkrrorqqk..",
        "....kkkrrrrkkk..",
        "....kqqk..kqqk..",
        "...kqqk....kqqk.",
        "..koork.....krrk",
        "...kkk.......kk.",
    ),
    "side_bot_f1": (
        "....kqqqTTqqqk..",
        "...kqqqTTTTqqk..",
        "....kqqrorqqqk..",
        "....kqqrrrrkk...",
        "....kqqkqqqk....",
        "...kqrkkqrrk....",
        "...kkrkoork.....",
        "......kkkk......",
    ),
    "ripple_f0": (
        "..ww........ww..",
        ".wqTq......qTqw.",
        ".wTTTTTTTTTTTTw.",
        "..wwqqqqqqqqww..",
        "...wwwwwwwwww...",
        "................",
        "................",
        "................",
    ),
    "ripple_f1": (
        ".w............w.",
        "wqT..........Tqw",
        "wqqq........qqqw",
        "wqTTTTTTTTTTTTqw",
        ".wwqqqqqqqqqqww.",
        "..wwwqqqqqqwww..",
        "....wwwwwwww....",
        "................",
    ),
}
RIVER_ZORA_BLOCKS["front_bot_f1"] = tuple(r[::-1] for r in RIVER_ZORA_BLOCKS["front_bot_f0"])
RIVER_ZORA_BLOCKS["back_bot_f1"] = tuple(r[::-1] for r in RIVER_ZORA_BLOCKS["back_bot_f0"])


def _quantize_king_from_donor(donor_royal: Path = DEFAULT_DONOR_ROYAL) -> tuple[list[list[int]], list[list[int]]]:
    """Extract MM Deku King (24x32 F0 + F1 blink/raised-scepter) from Deku royal family.png."""
    from PIL import Image

    if not donor_royal.exists():
        raise FileNotFoundError(f"Donor PNG not found: {donor_royal}")

    # Match donor King against the original Deku palette, folding unused c(5)->d(8) & t(13)->a(3).
    king_ref_pal = kit.palette_words_to_rgb((
        0x0000, 0x7FFF, 0x173F, 0x0619, 0x0C7B, 0x14A5, 0x6C7A, 0x348D,
        0x08C9, 0x0C43, 0x094E, 0x05C3, 0x0F26, 0x0DDA, 0x2298, 0x0E5F,
    ))

    def nearest_idx(rgb: tuple[int, int, int]) -> int:
        r, g, b = rgb[:3]
        best_i = 9
        best_d = 1 << 60
        for i in range(1, 16):
            pr, pg, pb = king_ref_pal[i]
            d = (r - pr) ** 2 * 3 + (g - pg) ** 2 * 4 + (b - pb) ** 2 * 2
            if d < best_d:
                best_d = d
                best_i = i
        if best_i == 5:
            return 8
        if best_i == 13:
            return 3
        return best_i

    royal = Image.open(donor_royal).convert("RGBA")
    bg_royal = royal.getpixel((0, 0))[:3]
    sub = royal.crop((122, 8, 151, 51)).convert("RGBA")
    w, h = sub.size
    px = sub.load()
    king_raw = [[0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            r, gr, b, a = px[x, y]
            if a < 128:
                continue
            if abs(r - bg_royal[0]) <= 8 and abs(gr - bg_royal[1]) <= 8 and abs(b - bg_royal[2]) <= 8:
                continue
            king_raw[y][x] = nearest_idx((r, gr, b))

    row_map_from_k04 = [
        4, 6, 7,
        9, 11, 13, 15, 16,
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
    king_f0 = [list(reversed(r)) for r in king_body]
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
    king_f0[19][1] = CH_TO_IDX["k"]
    king_f0[20][2] = CH_TO_IDX["k"]
    king_f0[21][4] = 0
    king_f0[22][4] = 0

    king_f1 = [list(r) for r in king_f0]
    for x in (11, 12, 13, 14):
        if king_f1[21][x] == CH_TO_IDX["w"]:
            king_f1[21][x] = CH_TO_IDX["k"]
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
    for y in range(16, 29):
        king_f1[y][18] = king_f0[y][18]
    for y, (sx0, pat) in scepter_f1.items():
        for i, ch in enumerate(pat):
            if sx0 + i < 24:
                king_f1[y][sx0 + i] = CH_TO_IDX[ch]
    for x in range(4, 17):
        if king_f1[29][x] == CH_TO_IDX["a"]:
            king_f1[29][x] = CH_TO_IDX["g"]
    return king_f0, king_f1


def _quantize_from_donors(donor_royal: Path = DEFAULT_DONOR_ROYAL) -> list[list[int]]:
    """Assemble the full 128x32 King + River Zora cast sheet from donor King + River Zora blocks."""
    king_f0, king_f1 = _quantize_king_from_donor(donor_royal)
    sheet = kit.new_grid(SHEET_W, SHEET_H)

    def blit_rect(src: list[list[int]], sx: int, sy: int, w: int, h: int, dx: int, dy: int) -> None:
        for y in range(h):
            for x in range(w):
                sheet[dy + y][dx + x] = src[sy + y][sx + x]

    def blit_ascii(key: str, dx: int, dy: int) -> None:
        rows = RIVER_ZORA_BLOCKS[key]
        for r, row in enumerate(rows):
            assert len(row) == len(rows[0]), f"{key} row {r} width mismatch"
            for c, ch in enumerate(row):
                sheet[dy + r][dx + c] = CH_TO_IDX[ch]

    # Top row ($40..$4E, y=0..15)
    blit_rect(king_f0, 0, 0, 16, 16, 0, 0)     # $40: King TL F0
    blit_rect(king_f0, 16, 0, 8, 16, 16, 0)    # $42/$52: King TR F0
    blit_rect(king_f1, 16, 0, 8, 16, 24, 0)    # $43/$53: King TR F1
    blit_ascii("front_top", 32, 0)             # $44: River Zora Front Walk Top
    blit_ascii("talk_top", 48, 0)              # $46: River Zora Mouth-Open Talk Top
    blit_ascii("back_top", 64, 0)              # $48: River Zora Back Walk Top
    blit_ascii("side_top", 80, 0)              # $4A: River Zora Side Left Top
    blit_ascii("swim_closed", 96, 0)           # $4C: River Zora Swim Closed
    blit_ascii("swim_talk", 112, 0)            # $4E: River Zora Swim Mouth-Talk

    # Bottom row ($60..$6E, y=16..31)
    blit_rect(king_f0, 0, 16, 16, 16, 0, 16)   # $60: King BL F0
    blit_rect(king_f0, 16, 16, 8, 16, 16, 16)  # $62/$72: King BR F0
    blit_rect(king_f1, 16, 16, 8, 16, 24, 16)  # $63/$73: King BR F1
    blit_ascii("front_bot_f0", 32, 16)         # $64/$65: Front Walk Legs F0
    blit_ascii("front_bot_f1", 32, 24)         # $74/$75: Front Walk Legs F1
    blit_ascii("back_bot_f0", 48, 16)          # $66/$67: Back Walk Legs F0
    blit_ascii("back_bot_f1", 48, 24)          # $76/$77: Back Walk Legs F1
    blit_ascii("side_bot_f0", 64, 16)          # $68/$69: Side Left Walk Legs F0
    blit_ascii("side_bot_f1", 64, 24)          # $78/$79: Side Left Walk Legs F1
    blit_ascii("ripple_f0", 80, 16)            # $6A/$6B: Water Ripple F0
    blit_ascii("ripple_f1", 80, 24)            # $7A/$7B: Water Ripple F1
    blit_rect(king_f1, 0, 0, 16, 16, 96, 16)   # $6C: King TL F1 Blink
    blit_rect(king_f1, 0, 16, 16, 16, 112, 16) # $6E: King BL F1 Sway
    return sheet


# Deterministic built-in 128x32 sheet (MM Deku King remapped sans c/t + River Zora Cast).
BUILTIN_SHEET_ASCII: tuple[str, ...] = (
    "......P.....P.........................krrk............................krrk............krrk......................................",
    "...PPwpP.PPwpP.PwwP.....wwP..........krorrk...........krrk...........krorrk..........krorrk..........................kkkkkk.....",
    "..PwwppP..PwpP..Pwp.....Pwp......krk.krorrk.krk..krk.krorrk.krk..krk.krorrk.krk.....krorrrrk.........kkkkkk........kkrorrrrkk...",
    ".....PPa....Pa...aP......aP.....koorkqrrrrqkrookkoorqqrrrrqqrookkoorqqrorrqqrook...kqqqqrorrk.......krorrrk.......koorrrrrrrok..",
    "......ga...ga...ga......ga.......koorkqqqqkrook..kroqqgqqgqqork..kroqqrorrqqork...kqqggqqorrok.....koorrrrork.....kroqqgqqgqrk..",
    ".......ga.gaa.gag.......g........rkkqqqqqqqqkkr..krkrrqqqqrrkrk..rkkoqrorrqokkr..kqqwgkqqorrrrk...krrqqqqqqork...krrqqqqqqqqrrk.",
    ".......aaaagaaaaa.......a.........rkqqgqqgqkrk....kroooooooorok...rokrrrrrrkor...kqqqqqqqkrorrk..kroqqqqqqqqrok..kroorooooorork.",
    "......aogooaaoogoa......oa........krkqgkkgqkrk....krrkkwwkkrrk....roorrkkrroor...kqqqqqqqkrrkk..krrqqqqqqggqrokk.krkkwwkkwwkkrk.",
    ".....kagoaaPdaaogak.....gak.......kroqqqqqqork....krkkkkkkkkrrk...rkkqqrrqqkkr...kroooqqqqork...roqqqqqqqgqkoork.krkkkkkkkkkkrk.",
    ".....kaaadpPpPdaaak.....aakkrrk...krkrrqqrrkrk...krrkkkkkkkkkrrk..krqqqrrqqqrk....kkrooooqqqk...kroqqqqqqqqkrork.krrkkkkkkkkrrk.",
    "....kbdddbpPpbdPddb.....ddkrorok...kroooooork....krrkkkkkkkkkrrk.krrqqqrrqqqrrk....kwwrrTTqqk....kroqroooorkork...krkkkkkkkkrrk.",
    "....koPdobpPpbodpdokrrk.pdkrwgwk...krwwqqwwrk.....krrkkkkkkrrk...krkqqqrrqqqkrk....krrrrTTqqk.....krrkwoowrkrrk...krrwkkkkwrrk..",
    "...kbdPPbbpPpbbdpPkrork.pP.krrk.....kkrrrrkk.......krwkkkkwrk.....kkqqqooqqqkk......kkroTTqqk......krrkkkkkrrk.....krrooooorrk..",
    "...koPppdoPPPodPppkrwrk.pp.kggk....kkqqTTqqkk......koorrrrook......kkqqrrqqkk........kqqqqqqk.......krrrrrrrk......kkrrrrrrrkk..",
    "...kdpkPdbbPbdPpkPpkrrk.kP..kdk...kqqqqTTqqqqk....kkqroooorkqkk...kqqqqrrqqqqk......kqqqTTqqk........kkkkkkk........kkkkkkkkk...",
    "..kdPpkpPdobodppkppkggk.kp..kek...kqqTTTTTTqqk....kqqTTTTTTqqk....kqqqTTTTqqqk......kqqqTTqqqk..................................",
    "..kdkPPkpadbddakppP.kdk.ppP.klk..kqqqTTTTTTqqqk..kqqqTqrrqTqqqk.....kqqqTTqqqk....ww........ww........P.....P.....kdkPPkpadbddak",
    "..kppkPkaoakkaoaPkk.kek.Pkk.kek.kqqrkqqqqqqkrok.kqqrkqqrrqqkrok....kqqqTTTTqqk...wqTq......qTqw....PPwpP.PPwpP.P..kppkPkaoakkaoa",
    "..kpkpakagoaaogakap.klk.kap.klk.krrrkqqTTqqkrrk.krrrkqqrrqqkrrk....kqqkrrorqqk...wTTTTTTTTTTTTw...PwwppP..PwpP....kpkpakagoaaoga",
    ".kkkPagokkkkkkkkoga.kek.oga.kek..kk.kTTTTTTk.kk..kk.kqqooqqk.kk.....kkkrrrrkkk....wwqqqqqqqqww.......PPa....Pa...kkkPagokkkkkkkk",
    "..kkkkakkgakkagkkak.kelkkak.kelk....kqqkkqqk........kqqkkqqk........kqqk..kqqk.....wwwwwwwwww.........ga...ga.....kkkkakkgakkagk",
    "......kagawwwwagak..kdk.ak..kdk.....kqqkkrrk........kqqkkrrk.......kqqk....kqqk........................ga.gaa.ga......kagawkkkag",
    ".....aagakwkkwkagaa.kel.gaa.kel.....koork.kk........koork.kk......koork.....krrk.......................aaaagaaaa.....aagakwkkwka",
    ".....kddaaywwyaaddd.kle.ddd.kle......kkk.............kkk...........kkk.......kk.......................aogooaaoog.....kddaaywwyaa",
    "....kdkogogaogogokd.kel.okd.kel..kqqqTTTTTTqqqk..kqqqTqrrqTqqqk.....kqqqTTqqqk...w............w......kagoaaPdaao....kdkogogaogog",
    "...kddkkdgdaodgdkkk.kle.kkk.kle..korkqqqqqqkrqqk.korkqqrrqqkrqqk...kqqqTTTTqqk..wqT..........Tqw.....kaaadpPpPda...kddkkdgdaodgd",
    "...kdkkkkddkkddkkk..kdk.kk..kdk..krrkqqTTqqkrrrk.krrkqqrrqqkrrrk....kqqrorqqqk..wqqq........qqqw....kbdddbpPpbdP...kdkkkkddkkddk",
    "..kddkakkkkkkkkkk...kel.k...kel..kk.kTTTTTTk.kk..kk.kqqooqqk.kk.....kqqrrrrkk...wqTTTTTTTTTTTTqw....koPdobpPpbod..kddkakkkkkkkkk",
    "......g.kkkgokkk....kle.....kle.....kqqkkqqk........kqqkkqqk........kqqkqqqk.....wwqqqqqqqqqqww....kbdPPbbpPpbbd......g.kkkgokkk",
    "........kakaakak....kel.....kk......krrkkqqk........krrkkqqk.......kqrkkqrrk......wwwqqqqqqwww.....koPppdoPPPodP........kgkggkgk",
    ".......kbak..kabk...kdk.k...........kk.krook........kk.krook.......kkrkoork.........wwwwwwww.......kdpkPdbbPbdPp.......kbak..kab",
    "........kk....kk....kk..................kkk.............kkk...........kkkk........................kdPpkpPdobodpp........kk....kk",
)


def builtin_sheet_grid() -> list[list[int]]:
    if not BUILTIN_SHEET_ASCII:
        return _quantize_from_donors()
    assert len(BUILTIN_SHEET_ASCII) == SHEET_H
    grid: list[list[int]] = []
    for row in BUILTIN_SHEET_ASCII:
        assert len(row) == SHEET_W, f"Row length {len(row)} != {SHEET_W}"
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


def compose_cast_poses(grid: list[list[int]]) -> dict[str, list[list[int]]]:
    """Assemble every OAM pose of MM Deku King & River Zora directly from Slot 1 tiles."""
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

    def compose_swim(head_chr: int, ripple_bl: int, ripple_br: int) -> list[list[int]]:
        g = kit.new_grid(16, 20)
        blit_tile8(g, ripple_bl, 0, 11, False)
        blit_tile8(g, ripple_br, 8, 11, False)
        blit_tile16(g, head_chr, 0, 0, False)
        return g

    return {
        "King F0":      compose_king(False, False),
        "King F1":      compose_king(True, False),
        "Zora Front 0": compose_16x24(0x44, 0x64, 0x65, False),
        "Zora Front 1": compose_16x24(0x44, 0x74, 0x75, False),
        "Zora Talk":    compose_16x24(0x46, 0x64, 0x65, False),
        "Zora Back 0":  compose_16x24(0x48, 0x66, 0x67, False),
        "Zora Back 1":  compose_16x24(0x48, 0x76, 0x77, False),
        "Zora Side L0": compose_16x24(0x4A, 0x68, 0x69, False),
        "Zora Side L1": compose_16x24(0x4A, 0x78, 0x79, False),
        "Zora Side R0": compose_16x24(0x4A, 0x68, 0x69, True),
        "Zora Swim F0": compose_swim(0x4C, 0x6A, 0x6B),
        "Zora Swim F1": compose_swim(0x4E, 0x7A, 0x7B),
    }


def render_preview(grid: list[list[int]], out_path: Path) -> None:
    """Render 4x compiled verification preview PNG across all 3 River Zora palette experiments."""
    from PIL import Image, ImageDraw

    def to_rgba(g: list[list[int]], pal_rgb: list[tuple[int, int, int]]) -> Image.Image:
        h, w = len(g), len(g[0])
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        px = im.load()
        for y in range(h):
            for x in range(w):
                v = g[y][x]
                if v:
                    px[x, y] = pal_rgb[v] + (255,)
        return im

    poses = compose_cast_poses(grid)
    W, H = 1360, 620
    canvas = Image.new("RGBA", (W, H), (22, 30, 26, 255))
    dr = ImageDraw.Draw(canvas)
    dr.text((20, 12), "MM DEKU KING ($A0 Sub 3) + ANIMATED RIVER ZORA NPC ($34 Sub 0-5) - 4BPP SLOT 1 ($5400-$57FF)", fill=(255, 213, 86, 255))

    pal_rows = [
        ("Unified SP-6 (Classic Coral-Teal Zora + MM Deku King)", PAL_RGB, (60, 108, 56, 255)),
        ("Custom SP-6 Alt 1 (Swamp Jade & Ruby Zora)", kit.palette_words_to_rgb(kit.BUILTIN_PALETTES_BGR555["mm_deku_cast_zora_jade"]), (46, 94, 72, 255)),
        ("Custom SP-6 Alt 2 (Deep Cobalt & Copper-Amber Zora)", kit.palette_words_to_rgb(kit.BUILTIN_PALETTES_BGR555["mm_deku_cast_zora_cobalt"]), (42, 74, 108, 255)),
    ]

    ry = 38
    for title, prgb, bgc in pal_rows:
        dr.rounded_rectangle([18, ry, W - 18, ry + 132], radius=8, fill=bgc, outline=(40, 62, 54, 255), width=2)
        dr.text((28, ry + 6), title, fill=(248, 244, 210, 255))
        cx = 28
        for label, g in poses.items():
            if label.startswith("King") and prgb != PAL_RGB:
                continue
            sc = 3 if len(g) >= 32 else 4
            im = to_rgba(g, prgb).resize((len(g[0]) * sc, len(g) * sc), Image.Resampling.NEAREST)
            bot_y = ry + 118
            canvas.alpha_composite(im, (cx, bot_y - im.height))
            dr.text((cx, ry + 120), label, fill=(235, 245, 240, 255))
            cx += im.width + 18
        ry += 140

    dr.text((20, ry + 6), "COMPILED 128x32 SLOT 1 VRAM SHEET ($5400-$57FF, CHR $40-$7F, 2,048 B = 8 NMI STAGES @ 256 B/f):", fill=(168, 226, 185, 255))
    sh_im = to_rgba(grid, PAL_RGB).resize((SHEET_W * 3, SHEET_H * 3), Image.Resampling.NEAREST)
    sx0, sy0 = 20, ry + 26
    dr.rectangle([sx0 - 2, sy0 - 2, sx0 + SHEET_W * 3 + 2, sy0 + SHEET_H * 3 + 2], fill=(32, 54, 42, 255), outline=(120, 190, 140, 255), width=2)
    canvas.alpha_composite(sh_im, (sx0, sy0))
    for bx in range(1, 8):
        dr.line([(sx0 + bx * 48, sy0), (sx0 + bx * 48, sy0 + 96)], fill=(255, 255, 255, 110), width=1)
    dr.line([(sx0, sy0 + 48), (sx0 + 384, sy0 + 48)], fill=(255, 255, 255, 110), width=1)

    legend_lines = [
        "Stage 1 ($80->$81): $40 King TL F0        + $42/$43 King TR Scepter F0/F1",
        "Stage 2 ($81->$82): $44 Zora Front Top    + $46 Zora Mouth-Open Talk Top",
        "Stage 3 ($82->$83): $48 Zora Back Top     + $4A Zora Side-Left Top",
        "Stage 4 ($83->$84): $4C Zora Swim Closed  + $4E Zora Swim Mouth-Talk",
        "Stage 5 ($84->$85): $60 King BL F0        + $62/$63 King BR Scepter F0/F1",
        "Stage 6 ($85->$86): $64/$74 Zora Front F0/F1 Bot + $66/$76 Back F0/F1 Bot",
        "Stage 7 ($86->$87): $68/$78 Zora Side F0/F1 Bot  + $6A/$7A Ripple F0/F1",
        "Stage 8 ($87->$01): $6C King TL F1 Blink  + $6E King BL F1 Sway",
    ]
    ly = sy0 + 2
    for line in legend_lines:
        dr.text((sx0 + 402, ly), line, fill=(224, 240, 232, 255))
        ly += 15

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
    ap.add_argument("--preview", type=Path, help="Render a compiled verification preview PNG.")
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
