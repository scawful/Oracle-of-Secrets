#!/usr/bin/env python3
"""Schema, art-guard, and compiled 65816 CPU tests for D6 Goron Mines split walls/doors + Ash & Ochre sand."""
from __future__ import annotations

import ctypes as C
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))

from _lakesnes_cache import find_lakesnes as _cache_find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402
import audit_wall_kit_combos as aw  # noqa: E402
import gen_wall_profiles as gw  # noqa: E402

PROFILES_DIR = ROOT / "Dungeons" / "Data" / "wall_profiles"
KITS_DIR = ROOT / "Dungeons" / "Data" / "kits"
WALLSEL_BUFFER = 0x7E1EA9
D6_F1_ROOMS = (0x077, 0x078, 0x079, 0x087, 0x088, 0x089, 0x097, 0x098, 0x099)
D6_LOWER_ROOMS = (0x069, 0x0A8, 0x0A9, 0x0B8, 0x0B9, 0x0C8, 0x0D7, 0x0D8, 0x0D9, 0x0DA)
D6_EXCLUDED_ROOM = 0x080
D6_SAND_WORDS = ["$25B0", "$2DF2", "$3634", "$3A77"]

LAKESNES_CANDIDATES = [
    Path(os.environ["LAKESNES_DIR"]) if "LAKESNES_DIR" in os.environ else None,
    ROOT.parent / "lakesnes",
    Path("/Users/scawful/src/hobby/lakesnes"),
]


def _find_lakesnes() -> Path:
    path = _cache_find_lakesnes(root=ROOT, required=True)
    assert path is not None
    return path


def _build_cpu_lib(temp_dir: Path) -> C.CDLL:
    del temp_dir
    lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu)
    assert lib is not None
    return lib


def _snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def _assemble_d6_full_module(folder: Path) -> tuple[bytes, dict[str, int]]:
    """Compile Core/gfx_sheet_table + wall_profile_selector + wall_profile_gfx + abyss_gbc_interiors."""
    folder.mkdir(parents=True, exist_ok=True)
    image = bytearray(b"\xFF" * 0x400000)

    # wall_profile_selector.asm vanilla hook assertions
    image[_snes_to_pc(0x018979):_snes_to_pc(0x01897E)] = bytes([0xBF, 0x00, 0x80, 0x01, 0xAA])
    image[_snes_to_pc(0x0189AE):_snes_to_pc(0x0189B3)] = bytes([0xBF, 0xF0, 0x83, 0x01, 0xAA])
    image[_snes_to_pc(0x00E636):_snes_to_pc(0x00E63C)] = bytes([0xA6, 0x0F, 0xE0, 0x04, 0xB0, 0xF7])
    struct.pack_into("<I", image, _snes_to_pc(0x00DF1A), 0x02857EA9)
    image[_snes_to_pc(0x0E97F5):_snes_to_pc(0x0E97FD)] = bytes([0xBF, 0x19, 0x97, 0x0E, 0x9F, 0xC0, 0xFE, 0x7E])
    image[_snes_to_pc(0x01B641):_snes_to_pc(0x01B647)] = bytes([0xC8, 0xB7, 0x0D, 0x8D, 0xA2, 0x0A])

    # Vanilla sub1 / sub2 word-table offsets
    for obj in range(0xF8):
        struct.pack_into("<H", image, _snes_to_pc(0x018000) + obj * 2, 0x1000 + obj * 2)
    for obj in range(0x40):
        struct.pack_into("<H", image, _snes_to_pc(0x0183F0) + obj * 2, 0x2000 + obj * 2)

    # Vanilla UnderworldTileTypes table ($0E9719 read3($0E97F6))
    for i in range(0x200):
        image[_snes_to_pc(0x0E9719) + i] = (0xA0 + (i & 0x1F)) & 0xFF
    struct.pack_into("<I", image, _snes_to_pc(0x0E97F5), 0x0E9719BF & 0xFFFFFFFF)
    image[_snes_to_pc(0x0E97F5)] = 0xBF
    image[_snes_to_pc(0x0E97F6)] = 0x19
    image[_snes_to_pc(0x0E97F7)] = 0x97
    image[_snes_to_pc(0x0E97F8)] = 0x0E
    image[_snes_to_pc(0x0E97F9)] = 0x9F
    image[_snes_to_pc(0x0E97FA)] = 0xC0
    image[_snes_to_pc(0x0E97FB)] = 0xFE
    image[_snes_to_pc(0x0E97FC)] = 0x7E

    # Private blockset rows ($00DDF3..$00DE0A) & active base rows ($01, $03, $04, $0B)
    image[_snes_to_pc(0x00DDF3):_snes_to_pc(0x00DDF7)] = bytes([0x09, 0x00, 0x24, 0x1B])  # row $17
    image[_snes_to_pc(0x00DDF7):_snes_to_pc(0x00DDFB)] = bytes([0x08, 0x00, 0x22, 0x1B])  # row $18
    image[_snes_to_pc(0x00DDFB):_snes_to_pc(0x00DDFF)] = bytes([0x09, 0x00, 0x25, 0x1B])  # row $19
    image[_snes_to_pc(0x00DDFF):_snes_to_pc(0x00DE03)] = bytes([0x09, 0x00, 0x26, 0x1B])  # row $1A
    image[_snes_to_pc(0x00DE03):_snes_to_pc(0x00DE07)] = bytes([0x0A, 0x00, 0x27, 0x1D])  # row $1B
    image[_snes_to_pc(0x00DE07):_snes_to_pc(0x00DE0B)] = bytes([0x09, 0x00, 0x28, 0x1E])  # row $1C

    # Main group table ($00E073 + blk*8): blk $00/$02 -> [00, 01, 10], blk $03 -> [61, 01, 13], blk $04 -> [02, 03, 12], blk $05 -> [61, 01, 10], blk $06 -> [_, 03], blk $07/$0A -> [00, 01, 11], blk $08 -> [_, 01], blk $09 -> [00, 01, 13], blk $0B -> [00, 01, 10, 01], blk $0D -> [_, 03, 12]
    image[_snes_to_pc(0x00E073):_snes_to_pc(0x00E076)] = bytes([0x00, 0x01, 0x10])
    image[_snes_to_pc(0x00E07B):_snes_to_pc(0x00E07E)] = bytes([0x0A, 0x01, 0x15])
    image[_snes_to_pc(0x00E083):_snes_to_pc(0x00E086)] = bytes([0x00, 0x01, 0x10])
    image[_snes_to_pc(0x00E08B):_snes_to_pc(0x00E08E)] = bytes([0x61, 0x01, 0x13])
    image[_snes_to_pc(0x00E093):_snes_to_pc(0x00E096)] = bytes([0x02, 0x03, 0x12])
    image[_snes_to_pc(0x00E09B):_snes_to_pc(0x00E09E)] = bytes([0x61, 0x01, 0x10])
    image[_snes_to_pc(0x00E0A4)] = 0x03
    image[_snes_to_pc(0x00E0AB):_snes_to_pc(0x00E0AE)] = bytes([0x00, 0x01, 0x11])
    image[_snes_to_pc(0x00E0B4)] = 0x01
    image[_snes_to_pc(0x00E0BB):_snes_to_pc(0x00E0BE)] = bytes([0x00, 0x01, 0x13])
    image[_snes_to_pc(0x00E0C3):_snes_to_pc(0x00E0C6)] = bytes([0x00, 0x01, 0x11])
    image[_snes_to_pc(0x00E0CC)] = 0x01
    image[_snes_to_pc(0x00E0DC):_snes_to_pc(0x00E0DE)] = bytes([0x03, 0x12])
    # Aux group table ($00DD97 + blk*4): blk $01 -> [08, ...], blk $02 -> [06, _, 1F, 18], blk $03 -> [07, ...], blk $04 -> [09, 27, 29, C1], blk $05 -> [09, _, 20, _], blk $06 -> [0B, ...], blk $07 -> [0C, ...], blk $08 -> [62, 00, 26, 1B], blk $09 -> [07, ...], blk $0B -> [0B, 27, 29, 1D], blk $0D -> [0B, 00, 29, 16]
    image[_snes_to_pc(0x00DD9B):_snes_to_pc(0x00DD9F)] = bytes([0x08, 0x0E, 0x22, 0x1B])
    image[_snes_to_pc(0x00DD9F)] = 0x06
    image[_snes_to_pc(0x00DDA1)] = 0x1F
    image[_snes_to_pc(0x00DDA2)] = 0x18
    image[_snes_to_pc(0x00DDA3)] = 0x07
    image[_snes_to_pc(0x00DDA7):_snes_to_pc(0x00DDAB)] = bytes([0x09, 0x27, 0x29, 0xC1])
    image[_snes_to_pc(0x00DDAB)] = 0x09
    image[_snes_to_pc(0x00DDAD)] = 0x20
    image[_snes_to_pc(0x00DDAF)] = 0x0B
    image[_snes_to_pc(0x00DDB3)] = 0x0C
    image[_snes_to_pc(0x00DDB7):_snes_to_pc(0x00DDBB)] = bytes([0x62, 0x00, 0x26, 0x1B])
    image[_snes_to_pc(0x00DDBB)] = 0x07
    image[_snes_to_pc(0x00DDC3):_snes_to_pc(0x00DDC7)] = bytes([0x0B, 0x27, 0x29, 0x1D])
    image[_snes_to_pc(0x00DDCB):_snes_to_pc(0x00DDCF)] = bytes([0x0B, 0x00, 0x29, 0x16])

    # Vanilla GfxSheet pointer tables ($00CF80, $00D05F, $00D13E)
    for sid in range(0xDF):
        addr = 0x108000 + sid * 0x100
        image[_snes_to_pc(0x00CF80) + sid] = (addr >> 16) & 0xFF
        image[_snes_to_pc(0x00D05F) + sid] = (addr >> 8) & 0xFF
        image[_snes_to_pc(0x00D13E) + sid] = addr & 0xFF

    # Vanilla palette index ($1BEC4B..$1BEC72) + base palette words
    struct.pack_into("<H", image, _snes_to_pc(0x1BEC4B), 0x0000)  # pal $00
    struct.pack_into("<H", image, _snes_to_pc(0x1BEC4D), 0x00B4)  # pal $02
    struct.pack_into("<H", image, _snes_to_pc(0x1BEC4F), 0x0168)  # pal $04
    struct.pack_into("<H", image, _snes_to_pc(0x1BEC53), 0x02D0)  # pal $08
    struct.pack_into("<H", image, _snes_to_pc(0x1BEC55), 0x0384)  # pal $0A
    struct.pack_into("<H", image, _snes_to_pc(0x1BEC57), 0x0438)  # pal $0C
    struct.pack_into("<H", image, _snes_to_pc(0x1BEC59), 0x04EC)  # pal $0E
    struct.pack_into("<H", image, _snes_to_pc(0x1BEC5B), 0x05A0)  # pal $10
    struct.pack_into("<H", image, _snes_to_pc(0x1BEC5D), 0x0654)  # pal $12
    struct.pack_into("<H", image, _snes_to_pc(0x1BEC61), 0x07BC)  # pal $16
    struct.pack_into("<H", image, _snes_to_pc(0x1BEC63), 0x0870)  # pal $18
    struct.pack_into("<H", image, _snes_to_pc(0x1BEC65), 0x0924)  # pal $1A
    struct.pack_into("<H", image, _snes_to_pc(0x1BEC69), 0x0A8C)  # pal $1E
    struct.pack_into("<H", image, _snes_to_pc(0x1BEC6D), 0x0BF4)  # pal $22
    struct.pack_into("<H", image, _snes_to_pc(0x1BEC6F), 0x0CA8)  # pal $24
    struct.pack_into("<H", image, _snes_to_pc(0x1BEC71), 0x0D5C)  # pal $26
    for i in range(90):
        struct.pack_into("<H", image, _snes_to_pc(0x1BDC20) + i * 2, 0x3100 + i)

    # Seed clean dummy room headers at $228000 / $220000 + palette set table at $0ED460
    # pal_set 0->02, 1->08, 2->0E, 3->10, 4->0A, 5->16, 6->18, 7->00, 8->0C, 9->04, 10->12, 11->1E
    for ps, pid in ((0, 0x02), (1, 0x08), (2, 0x0E), (3, 0x10), (4, 0x0A), (5, 0x16), (6, 0x18), (7, 0x00), (8, 0x0C), (9, 0x04), (10, 0x12), (11, 0x1E)):
        image[_snes_to_pc(0x0ED460) + ps * 4] = pid
    d1_rooms = {0x007, 0x009, 0x00A, 0x00B, 0x017, 0x019, 0x01A, 0x01B,
                0x02A, 0x02B, 0x031, 0x032, 0x033, 0x03A, 0x03B, 0x043,
                0x04A, 0x04B, 0x053, 0x05A, 0x05B, 0x063, 0x06A}
    d2_rooms = {0x00E, 0x01E, 0x02E, 0x03E, 0x03F, 0x04E, 0x04F, 0x05E,
                0x05F, 0x06E, 0x06F, 0x07E, 0x07F, 0x08E, 0x08F, 0x0DE}
    d3_castle_rooms = {0x001, 0x050, 0x052, 0x060, 0x061, 0x062}
    d3_main_rooms = {0x029, 0x030, 0x039, 0x047, 0x048, 0x049, 0x051, 0x056, 0x057, 0x058, 0x066, 0x067, 0x068}
    d3_prison_rooms = {0x054, 0x055, 0x064, 0x065, 0x070, 0x080}
    d3_sewer_12_rooms = {0x071, 0x081, 0x082}
    s1_rooms = {0x07A, 0x08A, 0x09A, 0x0AA, 0x0BA, 0x0CA}
    s2_rooms = {0x073, 0x074, 0x075, 0x076, 0x083, 0x084, 0x085, 0x086}
    glacia_all = {0x09E, 0x09F, 0x0AE, 0x0AF, 0x0BE, 0x0BF, 0x0CD, 0x0CE, 0x0CF, 0x0DC, 0x0DD, 0x12F,
                  0x0AC, 0x0AD, 0x0BB, 0x0BC, 0x0BD, 0x0CB, 0x0CC, 0x0DB}
    d4_zora_all = {0x006, 0x016, 0x018, 0x025, 0x026, 0x027, 0x028, 0x034,
                   0x035, 0x036, 0x037, 0x038, 0x044, 0x045, 0x046, 0x10B}
    hos_rooms = {0x012, 0x022}
    d8_all = {0x090, 0x091, 0x092, 0x093, 0x094, 0x095, 0x096, 0x0A0, 0x0A6, 0x0A7, 0x0B0, 0x0F7}
    d7_bs03 = {0x0A1, 0x0A2, 0x0A3, 0x0A4, 0x0A5, 0x0B1, 0x0B2, 0x0B3, 0x0B4, 0x0B5, 0x0B6,
               0x0C1, 0x0C2, 0x0C3, 0x0C4, 0x0C5, 0x0D5, 0x0D6}
    d7_bs09 = {0x0B7, 0x0C6, 0x0C7}
    d7_0c0 = {0x0C0}
    krc_p18 = {0x03C, 0x0E0, 0x0E1, 0x0E2, 0x0E8, 0x0EA, 0x0ED, 0x0F0, 0x0F1,
               0x0F8, 0x0F9, 0x0FA, 0x0FD, 0x0FE, 0x0FF, 0x10A, 0x10C}
    krc_p02 = {0x0E6, 0x0E7, 0x11B}
    krc_p0e = {0x0E3}
    d6_all = set(D6_F1_ROOMS) | set(D6_LOWER_ROOMS)
    for r in range(0x130):
        hdr_off = 0x8400 + r * 4
        struct.pack_into("<H", image, _snes_to_pc(0x228000) + r * 2, hdr_off)
        if r == 0x059 or r in d3_main_rooms:
            ps, blk = 7, 0x02
        elif r in d3_castle_rooms:
            ps, blk = 7, 0x00
        elif r in d3_prison_rooms:
            ps, blk = 0, 0x01
        elif r in d3_sewer_12_rooms:
            ps, blk = 10, 0x03
        elif r == 0x072:
            ps, blk = 9, 0x03
        elif r in s1_rooms:
            ps, blk = 10, 0x08
        elif r in s2_rooms:
            ps, blk = 6, 0x0D
        elif r in krc_p18:
            ps, blk = 6, 0x06
        elif r in krc_p02:
            ps, blk = 0, 0x06
        elif r in krc_p0e:
            ps, blk = 2, 0x06
        elif r in d6_all:
            ps, blk = 2, 0x04
        elif r in glacia_all:
            ps, blk = 1, 0x0B
        elif r in d2_rooms:
            ps, blk = 8, 0x05
        elif r in d1_rooms:
            ps, blk = 3, 0x07
        elif r in d4_zora_all:
            ps, blk = 4, 0x01
        elif r in hos_rooms:
            ps, blk = 5, 0x03
        elif r in d8_all:
            ps, blk = 0, 0x0A
        elif r in d7_bs03:
            ps, blk = 9, 0x03
        elif r in d7_bs09:
            ps, blk = 9, 0x09
        elif r in d7_0c0:
            ps, blk = 11, 0x09
        else:
            ps, blk = 0, 0x01
        image[_snes_to_pc(0x220000 | hdr_off) + 1] = ps
        image[_snes_to_pc(0x220000 | hdr_off) + 2] = blk

    # abyss_gbc_interiors.asm vanilla hook assertions
    struct.pack_into("<I", image, _snes_to_pc(0x00E219), 0x00A930C2)
    struct.pack_into("<I", image, _snes_to_pc(0x00E21D), 0x21168D20)
    struct.pack_into("<I", image, _snes_to_pc(0x028A63), 0x00D6F922)
    struct.pack_into("<I", image, _snes_to_pc(0x028CED), 0x00D66E22)
    struct.pack_into("<I", image, _snes_to_pc(0x02940F), 0x00D66E22)
    struct.pack_into("<H", image, _snes_to_pc(0x1BEE74), 0x21C2)
    image[_snes_to_pc(0x1BEE76)] = 0xAE
    struct.pack_into("<H", image, _snes_to_pc(0x1BEE77), 0x0AB6)

    # estate_door_frames.asm vanilla hook assertions (included by abyss_gbc_interiors.asm)
    for site, target in (
        (0x01A97F, 0x01A968),
        (0x01AAD2, 0x01AABB),
        (0x01AB94, 0x01AB78),
        (0x01AC36, 0x01AC1A),
        (0x01FB06, 0x01FAE9),
        (0x01FBBD, 0x01FBA0),
        (0x01FC7B, 0x01FC57),
        (0x01FD39, 0x01FD15),
    ):
        disp = (target - (site + 4)) & 0xFF
        image[_snes_to_pc(site):_snes_to_pc(site) + 4] = bytes([0xC6, 0x0E, 0xD0, disp])

    image[_snes_to_pc(0x0187EE):_snes_to_pc(0x0187F4)] = bytes([0xA2, 0x1E, 0x00, 0x9C, 0x60, 0x04])
    image[_snes_to_pc(0x01B967):_snes_to_pc(0x01B96C)] = bytes([0xC2, 0x30, 0xAE, 0x32, 0x04])
    image[_snes_to_pc(0x01A9DB):_snes_to_pc(0x01A9E4)] = bytes([0xA0, 0x56, 0x26, 0xA9, 0x0A, 0x00, 0x4C, 0xA2, 0x9D])
    image[_snes_to_pc(0x01A563):_snes_to_pc(0x01A569)] = bytes([0xA9, 0x04, 0x00, 0x20, 0x80, 0x8D])
    image[_snes_to_pc(0x01A583)] = 0x60

    rom_path = folder / "d6_fixture.sfc"
    rom_path.write_bytes(image)

    asm_path = folder / "harness.asm"
    asm_path.write_text(
        "lorom\n"
        "!DISABLE_SPRITES = 0\n"
        "!DISABLE_DUNGEON = 0\n"
        "!ENABLE_D3_PRISON_SEQUENCE = 0\n"
        "!SHRINE_POWER_LAVA_ANIM = 0\n"
        f"WallSel_Buffer = ${WALLSEL_BUFFER:06X}\n"
        "Dungeon_LoadCustomTileAttr = $0E9430\n"
        "org $0E9430 : RTL\n"
        "org $0E9500\n"
        "Oracle_EonOwl_ArrivalSheet: RTL\n"
        "Oracle_AbyssGbc_SprTail: LDA.b $02 : PLD : REP #$10 : PLX : PLP : RTL\n"
        "Oracle_RoomState_TestRoom_Long: CLC : RTL\n"
        "org $1BEE79\n"
        "VanillaPalLoad:\n"
        "  REP #$30\n"
        "  LDA.l $7E0AA8 : CLC : ADC.w #$0042 : TAX\n"
        "  LDA.w #$0005 : STA.b $08\n"
        ".vrow:\n"
        "  PHX : LDA.w #$000E : STA.b $06\n"
        ".vcol:\n"
        "  LDA.w #$2468 : STA.l $7EC300,X : INX #2 : DEC.b $06 : BPL .vcol\n"
        "  PLA : CLC : ADC.w #$0020 : TAX : DEC.b $08 : BPL .vrow\n"
        "  SEP #$30 : RTL\n"
        "org $00E221 : SEP #$30 : PLB : RTL\n"
        "org $00D337 : RTL\n"
        "org $02811E : db $5D, $5D, $5D, $5D, $5D, $5D, $5D, $5F\n"
        "namespace Oracle\n"
        f'incsrc "{(ROOT / "Dungeons" / "wall_profile_selector.asm").as_posix()}"\n'
        f'incsrc "{(ROOT / "Dungeons" / "abyss_gbc_interiors.asm").as_posix()}"\n'
        "namespace off\n"
        f'incsrc "{(ROOT / "Core" / "gfx_sheet_table.asm").as_posix()}"\n'
        f'incsrc "{(ROOT / "Dungeons" / "wall_profile_gfx.asm").as_posix()}"\n',
        encoding="utf-8",
    )

    proc = subprocess.run(
        [
            "asar", "--no-title-check", "--fix-checksum=off", "--symbols=wla",
            f"-I{ROOT.as_posix()}", str(asm_path), str(rom_path),
        ],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    labels = {
        m[3]: int(m[1] + m[2], 16)
        for m in re.finditer(
            r"(?m)^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$",
            rom_path.with_suffix(".sym").read_text(encoding="utf-8"),
        )
    }
    return rom_path.read_bytes(), labels


def _run_call(
    f: Fixture, entry: str, *, long_return: bool = True,
    m8: bool = True, x8: bool = True, a: int = 0, x: int = 0, y: int = 0,
) -> None:
    c = f.cpu
    addr = f.addr(entry)
    sp = c.sp
    c.k = addr >> 16
    c.pc = addr & 0xFFFF
    c.mf = m8
    c.xf = x8
    c.a = a & (0xFF if m8 else 0xFFFF)
    c.x = x & (0xFF if x8 else 0xFFFF)
    c.y = y & (0xFF if x8 else 0xFFFF)
    ret_addr = (addr & 0xFF0000) | 0x7000
    if long_return:
        f.put(sp, addr >> 16)
        f.put(sp - 1, 0x6F)
        f.put(sp - 2, 0xFF)
        c.sp -= 3
    else:
        f.put(sp, 0x6F)
        f.put(sp - 1, 0xFF)
        c.sp -= 2
    for _ in range(50000):
        pc = (c.k << 16) | c.pc
        if pc == ret_addr:
            assert c.sp == sp, f"Unbalanced stack in {entry}: {c.sp:#x} != {sp:#x}"
            return
        if pc in f.stubs:
            f.stub(f.stubs[pc])
        f.lib.cpu_runOpcode(f.p)
    raise AssertionError(f"Instruction ceiling reached in {entry}")


class D6GoronSchemaAndDataTests(unittest.TestCase):
    def test_partition_guardrails_and_zero_global_sheets(self) -> None:
        cfg = json.loads((PROFILES_DIR / "wall_profiles.json").read_text())
        groups = {g["name"]: g for g in cfg["groups"]}
        self.assertEqual(groups["d6_goron_f1"]["profile"], "d6_goron_timber")
        self.assertEqual([int(r, 16) for r in groups["d6_goron_f1"]["rooms"]], list(D6_F1_ROOMS))
        self.assertEqual(groups["d6_goron_lower"]["profile"], "d6_goron_faceted")
        self.assertEqual([int(r, 16) for r in groups["d6_goron_lower"]["rooms"]], list(D6_LOWER_ROOMS))

        d6_grouped = {int(r, 16) for r in groups["d6_goron_f1"]["rooms"] + groups["d6_goron_lower"]["rooms"]}
        all_grouped = {int(r, 16) for g in cfg["groups"] for r in g["rooms"]}
        self.assertNotIn(D6_EXCLUDED_ROOM, d6_grouped)
        self.assertNotIn(0x105, all_grouped)
        self.assertNotIn(0x115, all_grouped)
        self.assertNotIn("mc_earth_boulders", (PROFILES_DIR / "wall_profiles.json").read_text())

        f1_kit = json.loads((KITS_DIR / "d6_goron_timber.kit.json").read_text())
        lo_kit = json.loads((KITS_DIR / "d6_goron_faceted.kit.json").read_text())
        for kit, ledges in (
            (f1_kit, (("0E9", "0x28"), ("0EA", "0x28"), ("0EB", "0x2A"), ("0F5", "0x2A"))),
            (lo_kit, (("0D3", "0x28"), ("0D4", "0x28"), ("0D5", "0x2A"), ("0D6", "0x2A"))),
        ):
            self.assertEqual(kit["stream_bank"], "0x63")
            slots = [s["slot"] for s in kit["sheets"]]
            self.assertEqual(slots, [0, 1, 2, 3, 5], f"Slot 6/4 must stay untouched in {kit['kit']}")
            self.assertTrue(all(s["sheet"] is None and s["remap_from"] for s in kit["sheets"]))
            for ch, tt in ledges:
                self.assertEqual(kit["tile_types"][ch], tt)

        self.assertEqual(f1_kit["private_row"], "0x19")
        self.assertEqual(f1_kit["sync_style"], "0x83")
        self.assertEqual(f1_kit["palette"]["id"], "0x1A")
        self.assertEqual(f1_kit["palette"]["splices"][-2], {"first": 68, "words": D6_SAND_WORDS})

        self.assertEqual(lo_kit["private_row"], "0x1A")
        self.assertEqual(lo_kit["sync_style"], "0x84")
        self.assertIsNone(lo_kit["palette"])
        self.assertEqual(lo_kit["expanded_palette"]["copy_of"], "0x0E")
        self.assertEqual(lo_kit["expanded_palette"]["splices"][-2], {"first": 68, "words": D6_SAND_WORDS})

        # Walkable 0x00 inner wall-lips (e625641d), crumble char exclusion, carpet trim, and cart_stop.bin
        f1_words = json.loads((PROFILES_DIR / "d6_goron_timber.words.json").read_text())["classes"]
        lo_words = json.loads((PROFILES_DIR / "d6_goron_faceted.words.json").read_text())["classes"]
        lip_slots = (
            ("001", (3, 7)), ("002", (0, 4)), ("061", (3, 7)),
            ("100", (15,)), ("101", (12,)), ("102", (3,)), ("103", (0,)),
            ("104", (3, 7, 11, 12, 13, 14, 15)),
            ("105", (0, 4, 8, 12, 13, 14, 15)),
            ("106", (0, 1, 2, 3, 7, 11, 15)),
            ("107", (0, 1, 2, 3, 4, 8, 12)),
        )
        for kit, wmap in ((f1_kit, f1_words), (lo_kit, lo_words)):
            for crumble_ch in ("062", "063", "0CC", "0CD", "0DC", "0DD"):
                self.assertNotIn(crumble_ch, kit["in_place"], kit["kit"])
            for trim_id in ("034", "071"):
                self.assertEqual(wmap[trim_id], ["$1573"])
            lip_chars = {
                f"{int(wmap[cid][idx][1:], 16) & 0x3FF:03X}"
                for cid, idxs in lip_slots for idx in idxs
            }
            for ch in sorted(lip_chars):
                self.assertEqual(kit["tile_types"][ch], "0x00", f"{kit['kit']} ${ch}")

        self.assertEqual(lo_kit["free_chars_left"], 2)
        for ch in ("0DF", "0EB", "0F5", "0FB"):
            self.assertIn(ch, lo_kit["in_place"])
            self.assertEqual(lo_kit["tile_types"][ch], "0x00")
        self.assertEqual(
            (ROOT / "Dungeons" / "Objects" / "Data" / "cart_stop.bin").read_bytes(),
            struct.pack("<7H", 0x8002, 0x14DF, 0x14EB, 0x8002, 0x14F5, 0x14FB, 0x0000),
        )

    def test_slot5_minecart_tracks_identical_between_f1_and_lower(self) -> None:
        # Both Slot 5 sheets derive from base $29 (0x31 tracks); only door frame tiles (cols 0..1, rows 0..3) differ.
        import sheet_codec
        g_f1 = sheet_codec.text_to_grid((KITS_DIR / "d6_goron_timber.slot5.txt").read_text())
        g_lo = sheet_codec.text_to_grid((KITS_DIR / "d6_goron_faceted.slot5.txt").read_text())
        for ty in range(4):
            for tx in range(2, 16):
                for py in range(8):
                    r = ty * 8 + py
                    self.assertEqual(
                        g_f1[r][tx * 8:(tx + 1) * 8],
                        g_lo[r][tx * 8:(tx + 1) * 8],
                        f"Non-door tile ({tx},{ty}) in Slot 5 diverged between F1 and Lower",
                    )

    def test_generators_and_combo_audit_zero_d6_errors(self) -> None:
        for script in ("Scripts/Generate/build_d6_goron_kits.py", "Scripts/Generate/gen_wall_profiles.py"):
            args = [sys.executable, str(ROOT / script)]
            if "gen_wall_profiles" in script:
                args += ["build", "--check"]
            else:
                args += ["--check"]
            res = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

        sync = subprocess.run(
            [sys.executable, str(ROOT / "Scripts/Generate/sync_yaze_editable_art.py"), "--check"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(sync.returncode, 0, sync.stdout + sync.stderr)

        report = aw.audit_kits()
        d6_errs = [
            f for f in report["findings"]
            if f["severity"] == "error" and "d6_goron" in json.dumps(f)
        ]
        self.assertEqual(d6_errs, [], f"D6 audit errors: {d6_errs}")


class D6GoronCompiled65816Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._td = tempfile.TemporaryDirectory(prefix="oos-d6-cpu-")
        td = Path(cls._td.name)
        cls.lib = _build_cpu_lib(td)
        cls.rom, cls.labels = _assemble_d6_full_module(td)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._td.cleanup()

    def _fixture(self) -> Fixture:
        return Fixture(self.lib, self.rom, self.labels)

    def _read_words(self, f: Fixture, n_words: int) -> list[int]:
        out = []
        for i in range(n_words):
            lo = f.ram[(WALLSEL_BUFFER & 0x1FFFF) + i * 2]
            hi = f.ram[(WALLSEL_BUFFER & 0x1FFFF) + i * 2 + 1]
            out.append(lo | (hi << 8))
        return out

    def _expected_kit_palette(self, kit_path: Path, pal_section_key: str) -> list[int]:
        kit = json.loads(kit_path.read_text())
        pal_section = kit[pal_section_key]
        words = [0x3100 + i for i in range(90)]
        for sp in pal_section["splices"]:
            for i, w in enumerate(sp["words"]):
                words[sp["first"] + i] = int(w.lstrip("$"), 16)
        return words

    def test_header_sub_collision_for_f1_lower_and_controls(self) -> None:
        f1_words = {
            int(k, 16): [int(v.lstrip("$"), 16) for v in ws]
            for k, ws in json.loads((PROFILES_DIR / "d6_goron_timber.words.json").read_text())["classes"].items()
        }
        lo_words = {
            int(k, 16): [int(v.lstrip("$"), 16) for v in ws]
            for k, ws in json.loads((PROFILES_DIR / "d6_goron_faceted.words.json").read_text())["classes"].items()
        }
        f = self._fixture()
        try:
            for room in D6_F1_ROOMS + D6_LOWER_ROOMS:
                is_f1 = room in D6_F1_ROOMS
                want_row = 0x19 if is_f1 else 0x1A
                want_pal = 0x1A if is_f1 else 0x0E
                want_words = f1_words if is_f1 else lo_words
                with self.subTest(room=f"0x{room:03X}", tier="F1" if is_f1 else "Lower"):
                    # WallSel_HeaderGfx: sets $0AA2 and $0AB6
                    f.put(0x00A0, room & 0xFF)
                    f.put(0x00A1, (room >> 8) & 0xFF)
                    f.put(0x000D, 0x00)
                    f.put(0x000E, 0x80)
                    f.put(0x000F, 0x7E)
                    f.put(0x7E8002, 0x04)
                    f.put(0x0AB6, 0x0E)
                    f.put(0x0AA2, 0x04)
                    _run_call(f, "WallSel_HeaderGfx", m8=True, x8=False, y=1)
                    self.assertEqual(f.get(0x0AA2), want_row)
                    self.assertEqual(f.get(0x0AB6), want_pal)

                    # WallSel_Sub1 / Sub2 sample wall, door, and carpet trim classes
                    for oid, expected in ((0x001, want_words[0x001]), (0x061, want_words[0x061]),
                                          (0x003, want_words[0x003]), (0x009, want_words[0x009]),
                                          (0x034, [0x1573]), (0x071, [0x1573])):
                        _run_call(f, "WallSel_Sub1", m8=False, x8=False, x=oid * 2)
                        self.assertEqual(f.cpu.a, 0x8357)
                        self.assertEqual(self._read_words(f, len(expected)), expected)
                    for oid in (0x100, 0x108):
                        _run_call(f, "WallSel_Sub2", m8=False, x8=False, x=(oid & 0x3F) * 2)
                        self.assertEqual(f.cpu.a, 0x8357)
                        self.assertEqual(self._read_words(f, len(want_words[oid])), want_words[oid])

                    # WallSel_LoadTileAttr: dynamic jumpable rims $28/$2A + walkable inner wall lips $00
                    f.ram[0x1FE00:0x20000] = b"\x99" * 0x200
                    _run_call(f, "WallSel_LoadTileAttr", m8=True, x8=True)
                    self.assertEqual(f.get(0x0AA2), want_row)
                    rim_chars = (0xE9, 0xEA, 0xEB, 0xF5) if is_f1 else (0xD3, 0xD4, 0xD5, 0xD6)
                    slope_chars = (0x64, 0x66) if is_f1 else (0x5E, 0x5F)
                    self.assertEqual(f.get(0x7EFE00 + rim_chars[0]), 0x28)
                    self.assertEqual(f.get(0x7EFE00 + rim_chars[1]), 0x28)
                    self.assertEqual(f.get(0x7EFE00 + rim_chars[2]), 0x2A)
                    self.assertEqual(f.get(0x7EFE00 + rim_chars[3]), 0x2A)
                    self.assertEqual(f.get(0x7EFE00 + slope_chars[0]), 0x18)
                    self.assertEqual(f.get(0x7EFE00 + slope_chars[1]), 0x10)
                    lip_slots = (
                        (0x001, (3, 7)), (0x002, (0, 4)), (0x061, (3, 7)),
                        (0x100, (15,)), (0x101, (12,)), (0x102, (3,)), (0x103, (0,)),
                        (0x104, (15,)), (0x105, (12,)), (0x106, (3,)), (0x107, (0,)),
                    )
                    for cid, idxs in lip_slots:
                        for idx in idxs:
                            ch = want_words[cid][idx] & 0x3FF
                            self.assertEqual(f.get(0x7EFE00 + ch), 0x00, f"0x{room:03X} ${ch:03X}")

            # Entering unported control rooms $0105 / $0115 restores vanilla tile types & keeps header untouched
            for ctrl in (0x105, 0x115):
                f.put(0x00A0, ctrl & 0xFF)
                f.put(0x00A1, (ctrl >> 8) & 0xFF)
                f.put(0x0AA2, 0x04 if ctrl == 0x105 else 0x01)
                f.put(0x0AB6, 0x0E if ctrl == 0x105 else 0x02)
                _run_call(f, "WallSel_LoadTileAttr", m8=True, x8=True)
                self.assertEqual(f.get(0x7EFED3), self.rom[_snes_to_pc(0x0E9719) + 0xD3 - 0x80])
                _run_call(f, "WallSel_Sub1", m8=False, x8=False, x=0x001 * 2)
                self.assertEqual(f.cpu.a, 0x1002)
        finally:
            f.close()

    def test_remap_bg_slots_0_1_2_3_5_and_keep_slot6_and_outdoors(self) -> None:
        f = self._fixture()
        try:
            for row, kit_name in ((0x19, "d6_goron_timber"), (0x1A, "d6_goron_faceted")):
                f.put(0x001B, 0x01)
                f.put(0x0AA2, row)
                for slot, sheet in ((0, 0x02), (1, 0x03), (2, 0x12), (3, 0x09), (5, 0x29)):
                    f.put(0x00C8, 0x00)
                    f.put(0x00C9, 0x00)
                    f.put(0x00CA, 0x00)
                    _run_call(f, "GfxSheet_GetPtr_BgCA", m8=True, x8=False, y=sheet)
                    got = f.get(0x00C8) | (f.get(0x00C9) << 8) | (f.get(0x00CA) << 16)
                    self.assertEqual(got, self.labels[f"WallSel_KitRemap_{kit_name}_slot{slot}"])
                    self.assertEqual(got >> 16, 0x63)

                # Slot 6 ($C1) & Slot 4 ($27) stay native GfxSheet pointers
                for sheet in (0xC1, 0x27):
                    _run_call(f, "GfxSheet_GetPtr_BgCA", m8=True, x8=False, y=sheet)
                    got = f.get(0x00C8) | (f.get(0x00C9) << 8) | (f.get(0x00CA) << 16)
                    self.assertEqual(got, 0x108000 + sheet * 0x100)

                # Outdoors ($1B=0) does NOT remap
                f.put(0x001B, 0x00)
                _run_call(f, "GfxSheet_GetPtr_BgCA", m8=True, x8=False, y=0x09)
                got = f.get(0x00C8) | (f.get(0x00C9) << 8) | (f.get(0x00CA) << 16)
                self.assertEqual(got, 0x108000 + 0x09 * 0x100)
        finally:
            f.close()

    def test_sync_style_expanded_pal_and_floor_boundary_copy(self) -> None:
        exp_f1 = self._expected_kit_palette(KITS_DIR / "d6_goron_timber.kit.json", "palette")
        rom_f1 = [
            struct.unpack_from("<H", self.rom, _snes_to_pc(0x1BE058) + i * 2)[0]
            for i in range(90)
        ]
        self.assertEqual(rom_f1, exp_f1, "ROM Palette $1A bytes must match d6_goron_timber Ash & ochre palette")
        exp_lower = self._expected_kit_palette(KITS_DIR / "d6_goron_faceted.kit.json", "expanded_palette")

        f = self._fixture()
        try:
            # Enter F1 Rm $0098 ($1B=1, LW $7EF3CA=0)
            f.put(0x001B, 0x01)
            f.put(0x7EF3CA, 0x00)
            f.put(0x00A0, 0x98)
            f.put(0x00A1, 0x00)
            _run_call(f, "AbyssGbc_GetStyle", long_return=False, m8=True, x8=True)
            self.assertEqual(f.cpu.a & 0xFF, 0x83)

            f.put(0x0AA8, 0x00)
            f.put(0x0AA9, 0x00)
            f.put(0x0010, 0x07)
            f.put(0x0011, 0x00)
            f.put(0x7EC005, 0x00)
            f.put(0x7F5409, 0x00)
            _run_call(f, "AbyssGbc_PalWrap", m8=True, x8=True)
            self.assertEqual(f.get(0x7F5409), 0x83)
            # F1 uses WallSel Palette $1A directly (VanillaPalLoad writes $2468 untouched)
            self.assertEqual(f.get(0x7EC342) | (f.get(0x7EC343) << 8), 0x2468)

            # Same-floor door transition ($0098 -> $0088) keeps $15=0
            f.put(0x00A0, 0x88)
            f.put(0x0011, 0x02)
            f.put(0x0015, 0x00)
            _run_call(f, "AbyssGbc_PalWrap", m8=True, x8=True)
            self.assertEqual(f.get(0x7F5409), 0x83)
            self.assertEqual(f.get(0x0015), 0x00)

            # Floor transition F1 ($83) -> B1 Rm $00A8 ($84): loads expanded pal & copies aux->main CGRAM + INC $15
            f.put(0x00A0, 0xA8)
            f.put(0x0011, 0x02)
            f.put(0x0015, 0x00)
            _run_call(f, "AbyssGbc_GetStyle", long_return=False, m8=True, x8=True)
            self.assertEqual(f.cpu.a & 0xFF, 0x84)
            _run_call(f, "AbyssGbc_PalWrap", m8=True, x8=True)
            self.assertEqual(f.get(0x7F5409), 0x84)
            self.assertEqual(f.get(0x0015), 0x01)

            got_aux = []
            got_main = []
            for row in range(6):
                for col in range(15):
                    off = row * 0x20 + col * 2
                    got_aux.append(f.get(0x7EC342 + off) | (f.get(0x7EC343 + off) << 8))
                    got_main.append(f.get(0x7EC542 + off) | (f.get(0x7EC543 + off) << 8))
            self.assertEqual(got_aux, exp_lower)
            self.assertEqual(got_main, exp_lower)

            # Control rooms $0105 / $0115 return style 0 and keep vanilla sentinel $2468
            for ctrl in (0x105, 0x115):
                f.put(0x00A0, ctrl)
                f.put(0x0011, 0x00)
                _run_call(f, "AbyssGbc_GetStyle", long_return=False, m8=True, x8=True)
                self.assertEqual(f.cpu.a & 0xFF, 0x00)
                _run_call(f, "AbyssGbc_PalWrap", m8=True, x8=True)
                self.assertEqual(f.get(0x7F5409), 0x00)
                self.assertEqual(f.get(0x7EC342) | (f.get(0x7EC343) << 8), 0x2468)
        finally:
            f.close()


if __name__ == "__main__":
    unittest.main()
