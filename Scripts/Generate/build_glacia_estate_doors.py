#!/usr/bin/env python3
"""Build crisp Minish Cap Estate door frames, upright Bigkey/Key/Shutter locks,
seamless MC-A Sealed/Blasted borders, and trimmed Grandexit_S wings.

Places clean Pal 2 HI iron-and-frost lock/shutter plates in verified-free Slot-2 cells:
  - $090..$093: Key_N / Movingkey_N center 2x2 (md04 [336, 128])
  - $094..$097: Key_S / Movingkey_S center 2x2 (md04 [432, 128])
  - $098..$09B: Key_W / Key_E / Movingkey_W/E 2x2 (md04 [448, 80], H-flipped for East)
  - $09E..$0A1: Bigkey_N center 2x2 (md04 [400, 208], upright!)
  - $0A2..$0A5: Bigkey_S center 2x2 (md04 [400, 160], upright! adds pattern $2A80)
  - $0A6..$0A7: Shutter_N/S upright top-lit gate bars (md04 [400, 0])

Updates:
  - Dungeons/Data/mc_kits/glacia_estate_timber/glacia_estate_timber.slot2.{txt,lz2}
  - Dungeons/Data/kits/glacia_estate_timber.slot1.{txt,kit.json} (in_place Grandexit_S $074..$07D trim)
  - Dungeons/Data/mc_kits/glacia_estate_timber/estate_door_frames.json
  - Dungeons/Data/mc_kits/glacia_estate_timber/estate_door_patterns.asm
  - Data/graphics/editable/mc_kits/glacia_estate_timber/slot{1,2}_*.png
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Scripts" / "Generate"))

import lz2 as lz2_mod  # noqa: E402
import mc_dungeon_kit as mck  # noqa: E402
import sheet_codec  # noqa: E402
import sheet_table  # noqa: E402
import stage_wall_kit as swk  # noqa: E402

DEFAULT_ROM = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/backups/rom.pre-windmill-owl-20261128-f18b8df8.sfc")

MC_DIR = Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/SePH Folder/Christmas_Present_2/_MC Style")
KIT_JSON = REPO / "Dungeons" / "Data" / "kits" / "glacia_estate_timber.kit.json"
SLOT1_TXT = REPO / "Dungeons" / "Data" / "kits" / "glacia_estate_timber.slot1.txt"
SLOT2_TXT = REPO / "Dungeons" / "Data" / "mc_kits" / "glacia_estate_timber" / "glacia_estate_timber.slot2.txt"
SLOT2_LZ2 = REPO / "Dungeons" / "Data" / "mc_kits" / "glacia_estate_timber" / "glacia_estate_timber.slot2.lz2"
WORDS_JSON = REPO / "Dungeons" / "Data" / "wall_profiles" / "glacia_frozen_timber.words.json"
EDF_JSON = REPO / "Dungeons" / "Data" / "mc_kits" / "glacia_estate_timber" / "estate_door_frames.json"
EDP_ASM = REPO / "Dungeons" / "Data" / "mc_kits" / "glacia_estate_timber" / "estate_door_patterns.asm"
EDIT_DIR = REPO / "Data" / "graphics" / "editable" / "mc_kits" / "glacia_estate_timber"

# Verified unused across all 9 Estate rooms and existing Passage/Shutter/Sealed/Blasted stamps.
ALLOCATED_SLOT2 = (
    0x090, 0x091, 0x092, 0x093,
    0x094, 0x095, 0x096, 0x097,
    0x098, 0x099, 0x09A, 0x09B,
    0x09E, 0x09F, 0x0A0, 0x0A1,
    0x0A2, 0x0A3, 0x0A4, 0x0A5,
    0x0A6, 0x0A7,
)


def _set_tile(grid: list[list[int]], tid: int, tile: list[list[int]]) -> None:
    idx = tid & 0x3F
    tx, ty = (idx & 15) * 8, (idx >> 4) * 8
    for y in range(8):
        grid[ty + y][tx : tx + 8] = list(tile[y])


def _get_tile(grid: list[list[int]], tid: int) -> list[list[int]]:
    idx = tid & 0x3F
    tx, ty = (idx & 15) * 8, (idx >> 4) * 8
    return [list(grid[ty + y][tx : tx + 8]) for y in range(8)]


def _hflip_tile(tile: list[list[int]]) -> list[list[int]]:
    return [list(reversed(r)) for r in tile]


def _wall_pal2_hi(word_str: str) -> str:
    """Convert Pal 5 HI wall word ($1400) -> Pal 2 HI ($0800) with high priority ($2000)."""
    w = int(word_str.lstrip("$"), 16)
    return f"{(w & 0xC3FF) | 0x2800:04X}"


def _quant_steel_lock(im: Image.Image, box: tuple[int, int, int, int], *, preserve_keyhole: bool = True) -> list[list[list[list[int]]]]:
    x0, y0, x1, y1 = box
    w, h = (x1 - x0) // 8, (y1 - y0) // 8
    return mck.crop_iron_tiles(im, x0, y0, w, h, preserve_bright_keyhole=preserve_keyhole)


def _polish_grandexit_slot1(s1_grid: list[list[int]]) -> None:
    """Replace solid blinding white blocks in $074..$07D with clean 0x002-aligned ashlar + bottom frost lip + shaded exit steps."""
    # Preserve $060..$06F and $072..$073 top scroll arch; refine $074..$07D bottom wings & portal threshold.
    def parse(rows: list[str]) -> list[list[int]]:
        return [[0 if ch == "." else int(ch) for ch in r] for r in rows]

    # Row 4 ($074..$078): curly wing stone bases + shaded threshold edge (zero bright white blocks!).
    t074 = [
        "33334554",
        "44444554",
        "44555554",
        "56665544",
        "11124443",
        "22233332",
        "33333222",
        "23333333",
    ]
    t075 = [
        "33324555",
        "44444245",
        "44444444",
        "54444444",
        "22212222",
        "33323333",
        "44434444",
        "33333333",
    ]
    t076 = [
        "56666554",
        "56666554",
        "56655444",
        "44444444",
        "22222221",
        "33333322",
        "44444333",
        "33333332",
    ]
    t077 = [
        "34444445",
        "44555555",
        "56666655",
        "55444444",
        "45555555",
        "56666666",
        "33344444",
        "22233333",
    ]
    t078 = [
        "11314455",
        "43114444",
        "44444411",
        "55444444",
        "45566544",
        "45566666",
        "34555555",
        "23444444",
    ]
    # Row 5 ($079..$07D): cols 0..2 match 0x002 bottom ashlar + frost coping (1,5,6,7 on y=4..7),
    # cols 3..6 form shaded descending stone/frost steps with 1px dark rim + clean transparent exterior around outer bevel.
    t079 = [
        "45554443",
        "34443332",
        "23332222",
        "33333333",
        "11111111",
        "55555555",
        "66666666",
        "77777777",
    ]
    t07A = [
        "44444444",
        "33333333",
        "22222222",
        "33333333",
        "11111111",
        "55555555",
        "66666666",
        "77777777",
    ]
    t07B = [
        "44445555",
        "44455556",
        "33344455",
        "22233344",
        "11111111",
        "55555556",
        "66666667",
        "77777777",
    ]
    t07C = [
        "45566666",
        "56666666",
        "56655555",
        "44444444",
        "11111111",
        "45555555",
        "56666666",
        "77777777",
    ]
    t07D = [
        "45566666",
        "45566666",
        "45555555",
        "44444444",
        "11111111",
        "45555555",
        "56666666",
        "77777777",
    ]
    for tid, rows in (
        (0x074, t074), (0x075, t075), (0x076, t076), (0x077, t077), (0x078, t078),
        (0x079, t079), (0x07A, t07A), (0x07B, t07B), (0x07C, t07C), (0x07D, t07D),
    ):
        _set_tile(s1_grid, tid, parse(rows))


def build(*, rom_path: Path = DEFAULT_ROM, check: bool = False) -> int:
    md04 = Image.open(MC_DIR / "minish_dungeon_04.png").convert("RGB")
    s2_grid = sheet_codec.text_to_grid(SLOT2_TXT.read_text(encoding="utf-8"))
    s1_grid = sheet_codec.text_to_grid(SLOT1_TXT.read_text(encoding="utf-8"))
    wdoc = json.loads(WORDS_JSON.read_text(encoding="utf-8"))
    kit = json.loads(KIT_JSON.read_text(encoding="utf-8"))

    # Restore any unowned Slot-1 cells ($044,$046..$049,$058,$070,$071,$07E,$07F) from base-ROM sheet 0x01
    # so verify_kit_glyph_ownership sees zero unowned Slot-1 drift.
    if rom_path.is_file():
        base_rom = rom_path.read_bytes()
        s01_raw, _ = sheet_table.decomp(base_rom, sheet_table.ptr(base_rom, 0x01))
        rom_s1 = sheet_codec.sheet_to_grid(s01_raw)
        owned_s1 = {int(c, 16) for c in kit.get("in_place", []) if 0x40 <= int(c, 16) < 0x80}
        for tid in range(0x40, 0x80):
            if tid not in owned_s1:
                _set_tile(s1_grid, tid, _get_tile(rom_s1, tid))

    # 1. Extract upright iron-and-frost lock/shutter plates from verified md04 rects into free Slot-2 ($090..$0A7).
    kn_crop = _quant_steel_lock(md04, (336 + 16, 128 + 15, 336 + 32, 128 + 31), preserve_keyhole=True)  # 2x2 centered lock
    ks_crop = _quant_steel_lock(md04, (432 + 16, 128 + 1, 432 + 32, 128 + 17), preserve_keyhole=True)   # 2x2 centered lock
    kw_crop = _quant_steel_lock(md04, (448 + 15, 80 + 16, 448 + 31, 80 + 32), preserve_keyhole=True)    # 2x2 right-half lock
    bkn_crop = _quant_steel_lock(md04, (400 + 32, 208 + 27, 400 + 48, 208 + 43), preserve_keyhole=True) # 2x2 centered crest
    bks_crop = _quant_steel_lock(md04, (400 + 32, 160 + 5, 400 + 48, 160 + 21), preserve_keyhole=True)  # 2x2 centered crest
    sh_ns = _quant_steel_lock(md04, (400, 0, 432, 16), preserve_keyhole=False) # 4x2

    slot2_updates = {
        # Key_N center 2x2 (centered over lock plate & full keyhole of md04 [336,128])
        0x090: kn_crop[0][0], 0x091: kn_crop[0][1],
        0x092: kn_crop[1][0], 0x093: kn_crop[1][1],
        # Key_S center 2x2 (centered over lock plate & full keyhole of md04 [432,128])
        0x094: ks_crop[0][0], 0x095: ks_crop[0][1],
        0x096: ks_crop[1][0], 0x097: ks_crop[1][1],
        # Key_W center 2x2 (centered over right-side lock plate of md04 [448,80] -> H-flipped for East)
        0x098: kw_crop[0][0], 0x099: kw_crop[0][1],
        0x09A: kw_crop[1][0], 0x09B: kw_crop[1][1],
        # Bigkey_N upright center 2x2 (centered crest of md04 [400,208])
        0x09E: bkn_crop[0][0], 0x09F: bkn_crop[0][1],
        0x0A0: bkn_crop[1][0], 0x0A1: bkn_crop[1][1],
        # Bigkey_S upright center 2x2 (centered crest of md04 [400,160])
        0x0A2: bks_crop[0][0], 0x0A3: bks_crop[0][1],
        0x0A4: bks_crop[1][0], 0x0A5: bks_crop[1][1],
        # Shutter_N/S top-lit seamless bars (left border col0[:2] + horizontal bar col1[2:])
        0x0A6: [sh_ns[0][0][y][:2] + sh_ns[0][1][y][2:] for y in range(8)],
        0x0A7: [sh_ns[1][0][y][:2] + sh_ns[1][1][y][2:] for y in range(8)],
    }
    assert set(slot2_updates) == set(ALLOCATED_SLOT2)
    for tid, tile in slot2_updates.items():
        _set_tile(s2_grid, tid, tile)

    # 2. Polish Grandexit_S bottom wing tiles in Slot 1 ($074..$07D, strictly in_place!).
    _polish_grandexit_slot1(s1_grid)

    # 3. Rebuild EstateArt stamps with crisp Pal 2 HI locks/shutters & new MC-A Sealed/Blasted wall borders.
    edf = json.loads(EDF_JSON.read_text(encoding="utf-8"))
    stamps = edf["stamps"]

    n_w = [_wall_pal2_hi(w) for w in wdoc["classes"]["001"]]  # col-major 2x4
    s_w = [_wall_pal2_hi(w) for w in wdoc["classes"]["002"]]  # col-major 2x4
    w_w = [_wall_pal2_hi(w) for w in wdoc["classes"]["061"]]  # row-major 4x2
    e_w = [_wall_pal2_hi(w) for w in wdoc["classes"]["062"]]  # row-major 4x2

    def patch_center_2x2(base_name: str, r0: int, c0: int, c2x2: list[str]) -> list[str]:
        ws = list(stamps[base_name]["words"])
        w = stamps[base_name]["width"]
        ws[r0 * w + c0] = c2x2[0]
        ws[r0 * w + c0 + 1] = c2x2[1]
        ws[(r0 + 1) * w + c0] = c2x2[2]
        ws[(r0 + 1) * w + c0 + 1] = c2x2[3]
        return ws

    stamps["EstateArt_Key_N"]["words"] = patch_center_2x2("EstateArt_Passage_N", 2, 2, ["0890", "0891", "0892", "0893"])
    stamps["EstateArt_Key_S"]["words"] = patch_center_2x2("EstateArt_Passage_S", 0, 2, ["0894", "0895", "0896", "0897"])
    stamps["EstateArt_Key_W"]["words"] = patch_center_2x2("EstateArt_Passage_W", 2, 2, ["0898", "0899", "089A", "089B"])
    stamps["EstateArt_Key_E"]["words"] = patch_center_2x2("EstateArt_Passage_E", 2, 0, ["4899", "4898", "489B", "489A"])

    stamps["EstateArt_Bigkey_N"]["words"] = patch_center_2x2("EstateArt_Passage_N", 2, 2, ["089E", "089F", "08A0", "08A1"])
    stamps["EstateArt_Bigkey_S"] = {
        "width": 6,
        "height": 4,
        "words": patch_center_2x2("EstateArt_Passage_S", 0, 2, ["08A2", "08A3", "08A4", "08A5"]),
    }

    stamps["EstateArt_Shutter_N"]["words"] = patch_center_2x2("EstateArt_Passage_N", 2, 2, ["08A6", "48A6", "08A7", "48A7"])
    stamps["EstateArt_Shutter_S"]["words"] = patch_center_2x2("EstateArt_Passage_S", 0, 2, ["08A6", "48A6", "08A7", "48A7"])
    stamps["EstateArt_Movingshutter_N"]["words"] = patch_center_2x2("EstateArt_Passage_N", 2, 2, ["08A7", "48A7", "4839", "483A"])
    stamps["EstateArt_Movingshutter_S"]["words"] = patch_center_2x2("EstateArt_Passage_S", 0, 2, ["883B", "483A", "08A6", "48A6"])

    stamps["EstateArt_Movingkey_N"]["words"] = patch_center_2x2("EstateArt_Passage_N", 2, 2, ["0892", "0893", "4839", "483A"])
    stamps["EstateArt_Movingkey_S"]["words"] = patch_center_2x2("EstateArt_Passage_S", 0, 2, ["883B", "483A", "0894", "0895"])
    stamps["EstateArt_Movingkey_W"]["words"] = patch_center_2x2("EstateArt_Passage_W", 2, 2, ["0898", "4830", "089A", "483A"])
    stamps["EstateArt_Movingkey_E"]["words"] = patch_center_2x2("EstateArt_Passage_E", 2, 0, ["4883", "4899", "4885", "489B"])

    # Rebuild Sealed_* & Blasted_* borders using new MC-A 001/002/061/062 words around cracked/blasted interiors
    # (001 col-major 2x4 -> n[r] = col0, n[4+r] = col1; 061 row-major 4x2 -> w[r*4+c]).
    def tile_wall_n(row: int, col: int) -> str:
        return n_w[(col & 1) * 4 + row]

    def tile_wall_s(row: int, col: int) -> str:
        return s_w[(col & 1) * 4 + row]

    def tile_wall_w(row: int, col: int) -> str:
        return w_w[(row & 1) * 4 + col]

    def tile_wall_e(row: int, col: int) -> str:
        return e_w[(row & 1) * 4 + col]

    stamps["EstateArt_Sealed_N"]["words"] = [
        tile_wall_n(0, 0), tile_wall_n(0, 1), tile_wall_n(0, 2), tile_wall_n(0, 3), tile_wall_n(0, 4), tile_wall_n(0, 5),
        tile_wall_n(1, 0), tile_wall_n(1, 1), tile_wall_n(1, 2), tile_wall_n(1, 3), tile_wall_n(1, 4), tile_wall_n(1, 5),
        tile_wall_n(2, 0), tile_wall_n(2, 1), "082D", "C82B", tile_wall_n(2, 4), tile_wall_n(2, 5),
        tile_wall_n(3, 0), tile_wall_n(3, 1), "4832", "C834", tile_wall_n(3, 4), tile_wall_n(3, 5),
    ]
    stamps["EstateArt_Sealed_S"]["words"] = [
        tile_wall_s(0, 0), tile_wall_s(0, 1), "0837", "8838", tile_wall_s(0, 4), tile_wall_s(0, 5),
        tile_wall_s(1, 0), tile_wall_s(1, 1), "083C", "C83D", tile_wall_s(1, 4), tile_wall_s(1, 5),
        tile_wall_s(2, 0), tile_wall_s(2, 1), tile_wall_s(2, 2), tile_wall_s(2, 3), tile_wall_s(2, 4), tile_wall_s(2, 5),
        tile_wall_s(3, 0), tile_wall_s(3, 1), tile_wall_s(3, 2), tile_wall_s(3, 3), tile_wall_s(3, 4), tile_wall_s(3, 5),
    ]
    stamps["EstateArt_Sealed_W"]["words"] = [
        tile_wall_w(0, 0), tile_wall_w(0, 1), tile_wall_w(0, 2), tile_wall_w(0, 3),
        tile_wall_w(1, 0), tile_wall_w(1, 1), tile_wall_w(1, 2), tile_wall_w(1, 3),
        tile_wall_w(2, 0), tile_wall_w(2, 1), "C82C", "C840",
        tile_wall_w(3, 0), tile_wall_w(3, 1), "C841", "C842",
        tile_wall_w(4, 0), tile_wall_w(4, 1), tile_wall_w(4, 2), tile_wall_w(4, 3),
        tile_wall_w(5, 0), tile_wall_w(5, 1), tile_wall_w(5, 2), tile_wall_w(5, 3),
    ]
    stamps["EstateArt_Sealed_E"]["words"] = [
        tile_wall_e(0, 0), tile_wall_e(0, 1), tile_wall_e(0, 2), tile_wall_e(0, 3),
        tile_wall_e(1, 0), tile_wall_e(1, 1), tile_wall_e(1, 2), tile_wall_e(1, 3),
        "4843", "0845", tile_wall_e(2, 2), tile_wall_e(2, 3),
        "084A", "084B", tile_wall_e(3, 2), tile_wall_e(3, 3),
        tile_wall_e(4, 0), tile_wall_e(4, 1), tile_wall_e(4, 2), tile_wall_e(4, 3),
        tile_wall_e(5, 0), tile_wall_e(5, 1), tile_wall_e(5, 2), tile_wall_e(5, 3),
    ]
    stamps["EstateArt_Blasted_N"]["words"] = [
        tile_wall_n(0, 0), tile_wall_n(0, 1), tile_wall_n(0, 2), tile_wall_n(0, 3), tile_wall_n(0, 4), tile_wall_n(0, 5),
        tile_wall_n(1, 0), tile_wall_n(1, 1), tile_wall_n(1, 2), tile_wall_n(1, 3), tile_wall_n(1, 4), tile_wall_n(1, 5),
        tile_wall_n(2, 0), "C84C", "484D", "084E", "C84F", tile_wall_n(2, 5),
        tile_wall_n(3, 0), "8850", "FFFF", "FFFF", "C851", tile_wall_n(3, 5),
    ]
    stamps["EstateArt_Blasted_S"]["words"] = [
        tile_wall_s(0, 0), "4852", "FFFF", "FFFF", "4853", tile_wall_s(0, 5),
        tile_wall_s(1, 0), "0854", "4855", "0856", "4857", tile_wall_s(1, 5),
        tile_wall_s(2, 0), tile_wall_s(2, 1), tile_wall_s(2, 2), tile_wall_s(2, 3), tile_wall_s(2, 4), tile_wall_s(2, 5),
        tile_wall_s(3, 0), tile_wall_s(3, 1), tile_wall_s(3, 2), tile_wall_s(3, 3), tile_wall_s(3, 4), tile_wall_s(3, 5),
    ]
    stamps["EstateArt_Blasted_W"]["words"] = [
        tile_wall_w(0, 0), tile_wall_w(0, 1), tile_wall_w(0, 2), tile_wall_w(0, 3),
        tile_wall_w(1, 0), tile_wall_w(1, 1), "C859", "085A",
        tile_wall_w(2, 0), tile_wall_w(2, 1), "885B", "FFFF",
        tile_wall_w(3, 0), tile_wall_w(3, 1), "485C", "FFFF",
        tile_wall_w(4, 0), tile_wall_w(4, 1), "885D", "885E",
        tile_wall_w(5, 0), tile_wall_w(5, 1), tile_wall_w(5, 2), tile_wall_w(5, 3),
    ]
    stamps["EstateArt_Blasted_E"]["words"] = [
        tile_wall_e(0, 0), tile_wall_e(0, 1), tile_wall_e(0, 2), tile_wall_e(0, 3),
        "485F", "C882", tile_wall_e(1, 2), tile_wall_e(1, 3),
        "FFFF", "C884", tile_wall_e(2, 2), tile_wall_e(2, 3),
        "FFFF", "4886", tile_wall_e(3, 2), tile_wall_e(3, 3),
        "C8BA", "08BB", tile_wall_e(4, 2), tile_wall_e(4, 3),
        tile_wall_e(5, 0), tile_wall_e(5, 1), tile_wall_e(5, 2), tile_wall_e(5, 3),
    ]

    # Maintain canonical sorted order in native_patterns including Bigkey_S ($2A80)
    np = edf["native_patterns"]
    np["2A80"] = "EstateArt_Bigkey_S"
    ordered_keys = sorted(np.keys(), key=lambda h: int(h, 16))
    edf["native_patterns"] = {k: np[k] for k in ordered_keys}

    # Re-order stamps cleanly putting EstateArt_Bigkey_S right after EstateArt_Bigkey_N
    ordered_stamps: dict[str, dict] = {}
    for k, v in stamps.items():
        if k == "EstateArt_Bigkey_S":
            continue
        ordered_stamps[k] = v
        if k == "EstateArt_Bigkey_N":
            ordered_stamps["EstateArt_Bigkey_S"] = stamps["EstateArt_Bigkey_S"]
    edf["stamps"] = ordered_stamps

    # 4. Generate estate_door_patterns.asm from edf cleanly.
    asm_lines = ["; Glacia Estate Timber Minish Cap door frames & lookup (Bank $45).", ""]
    for s_name, st in edf["stamps"].items():
        w = st["width"]
        h = st["height"]
        ws = st["words"]
        asm_lines.append(f"{s_name}:")
        for r in range(h):
            row_str = ", ".join(f"${tok}" for tok in ws[r * w : (r + 1) * w])
            asm_lines.append(f"  dw {row_str}")
    asm_lines.append("EstateDoor_PatternLookup:")
    for pat_hex, target in edf["native_patterns"].items():
        asm_lines.append(f"  dw ${pat_hex}, {target}")
    asm_lines.append("  dw $FFFF")
    asm_lines.append("")
    asm_text = "\n".join(asm_lines)
    edf_text = json.dumps(edf, indent=2) + "\n"

    new_s1_txt = sheet_codec.grid_to_text(s1_grid)
    new_s2_txt = sheet_codec.grid_to_text(s2_grid)
    new_s1_raw = sheet_codec.grid_to_sheet(s1_grid)
    new_s2_raw = sheet_codec.grid_to_sheet(s2_grid)
    new_s2_lz2 = lz2_mod.compress(new_s2_raw)
    s1_sha = hashlib.sha256(new_s1_raw).hexdigest()

    if check:
        ok = (
            SLOT1_TXT.read_text(encoding="utf-8") == new_s1_txt
            and SLOT2_TXT.read_text(encoding="utf-8") == new_s2_txt
            and SLOT2_LZ2.read_bytes() == new_s2_lz2
            and EDF_JSON.read_text(encoding="utf-8") == edf_text
            and EDP_ASM.read_text(encoding="utf-8") == asm_text
        )
        return 0 if ok else 1

    SLOT1_TXT.write_text(new_s1_txt, encoding="utf-8")
    SLOT2_TXT.write_text(new_s2_txt, encoding="utf-8")
    SLOT2_LZ2.write_bytes(new_s2_lz2)
    EDF_JSON.write_text(edf_text, encoding="utf-8")
    EDP_ASM.write_text(asm_text, encoding="utf-8")

    kit["sheets"][2]["decoded_sha256"] = s1_sha
    KIT_JSON.write_text(json.dumps(kit, indent=1) + "\n", encoding="utf-8")

    pal_d2 = struct.unpack_from("<7H", (EDIT_DIR / "doors_row2.pal").read_bytes(), 2)
    ramp_d2 = [((w & 0x1F) * 255 // 31, ((w >> 5) & 0x1F) * 255 // 31, ((w >> 10) & 0x1F) * 255 // 31) for w in pal_d2]
    mck.export_editable_png(mck.txt_to_tiles(new_s1_txt), ramp_d2, EDIT_DIR / "slot1_walls_editable.png")
    mck.export_editable_png(mck.txt_to_tiles(new_s2_txt), ramp_d2, EDIT_DIR / "slot2_doors_editable.png")

    # Sync all 5 Yaze editable pages + yaze_editable_manifest.json for glacia_estate_timber
    manifest_p = REPO / "Data" / "graphics" / "yaze_editable_manifest.json"
    manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
    swk.export_glacia_estate_to_manifest(manifest)
    manifest_p.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    print("[OK] Updated Estate door locks, Bigkey_S, Sealed/Blasted borders, Grandexit_S wings, and 5-page Yaze manifest.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, default=DEFAULT_ROM, help="Base ROM to restore unowned Slot-1 cells from")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    return build(rom_path=args.rom, check=args.check)


if __name__ == "__main__":
    raise SystemExit(main())
