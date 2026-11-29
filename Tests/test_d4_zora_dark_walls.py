#!/usr/bin/env python3
"""Schema, collision, and compiled 65816 CPU tests for D4 Zora Temple dark v10 walls (N2).

Verifies:
1. gen_wall_profiles.py build --check passes cleanly.
2. wall_profiles.json binds all 16 D4 rooms ($006-$046, $10B) to d4_zora_dark (id=8),
   claiming private Row $19 + Palette $1A while excluding Zora Chambers ($105) and all
   Kalyxo Castle blk=$01 rooms ($054, $055, $064, $065, $070, $080).
3. zora_dark_v10.kit.json uses Slot-3 remap_from=$08 (zero global $DF-$FE sheets used),
   verified decoded SHA-256 for zora_dark_v10.slot3.txt (1536 B), and exact collision
   tile_types ($0C1=$01, $0C8=$01, $0D2=$28, $0D4=$18, $0D5=$10, $0D6=$2A).
4. Compiled 65816 execution (Asar + LakeSnes CPU) of the real Core/gfx_sheet_table.asm,
   Dungeons/wall_profile_selector.asm, and Dungeons/wall_profile_gfx.asm proves:
   - All 16 D4 rooms get Row $19 ($0AA2), Palette $1A ($0AB6), exact remapped Slot-3 words
     in WallSel_Buffer ($7E1EA9), exact dynamic tile types in $7EFE00+, and
     WallSel_KitRemap_zora_dark_v10_slot3 from GfxSheet_GetPtr_BgCA when $001B!=0,
     $0AA2==$19, Y==$08.
   - Control rooms (Zora Chambers $105, Kalyxo Castle $054/$055/$064/$065/$070/$080),
     outdoors ($001B==0), and other sheet slots keep vanilla behavior with zero bleed.
"""
from __future__ import annotations

import hashlib
import json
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

from d4_compiled_fight_check import Fixture  # noqa: E402
from test_abyss_gbc_wall_profiles import (  # noqa: E402
    WALLSEL_BUFFER,
    WALLSEL_BUFFER_OFFSET,
    _build_cpu_lib,
    _run_call,
    _snes_to_pc,
)
import gen_wall_profiles as gw  # noqa: E402
import sheet_codec  # noqa: E402

PROFILES_DIR = ROOT / "Dungeons" / "Data" / "wall_profiles"
KITS_DIR = ROOT / "Dungeons" / "Data" / "kits"

D4_ZORA_ROOMS = (
    0x006, 0x016, 0x018, 0x025, 0x026, 0x027, 0x028, 0x034,
    0x035, 0x036, 0x037, 0x038, 0x044, 0x045, 0x046, 0x10B,
)
KALYXO_CASTLE_CONTROL_ROOMS = (0x054, 0x055, 0x064, 0x065, 0x070, 0x080)
ZORA_CHAMBERS_CONTROL_ROOM = 0x105

D1_GROTTO_ROOMS = (
    0x007, 0x009, 0x00A, 0x00B, 0x017, 0x019, 0x01A, 0x01B,
    0x02A, 0x02B, 0x031, 0x032, 0x033, 0x03A, 0x03B, 0x043,
    0x04A, 0x04B, 0x053, 0x05A, 0x05B, 0x063, 0x06A,
)
GLACIA_ROOMS = (
    0x09E, 0x09F, 0x0AE, 0x0AF, 0x0BE, 0x0BF, 0x0CD, 0x0CE, 0x0CF, 0x0DC, 0x0DD,
    0x0AC, 0x0AD, 0x0BB, 0x0BC, 0x0BD, 0x0CB, 0x0CC, 0x0DB,
)
D6_GORON_ROOMS = (
    0x077, 0x078, 0x079, 0x087, 0x088, 0x089, 0x097, 0x098, 0x099,
    0x069, 0x0A8, 0x0A9, 0x0B8, 0x0B9, 0x0C8, 0x0D7, 0x0D8, 0x0D9, 0x0DA,
)

EXPECTED_WALLS_RAMP = ["$1040", "$1CA0", "$2920", "$31A4", "$3E2A", "$4EAF", "$5B34"]
EXPECTED_DOORS_RAMP = ["$0824", "$1068", "$1CCE", "$2953", "$35F7", "$429A", "$533E"]
EXPECTED_LOWER_RAMP = ["$0821", "$1461", "$20A2", "$2D03", "$3566", "$41C8", "$460C"]
EXPECTED_CEIL_RAMP = ["$1040", "$1CA0", "$2920", "$31A4", "$3E2A", "$0842", "$0842"]
EXPECTED_EXPANDED_SPLICES = [
    {"first": 0, "words": EXPECTED_DOORS_RAMP},
    {"first": 8, "words": EXPECTED_DOORS_RAMP},
    {"first": 38, "words": EXPECTED_LOWER_RAMP},
    {"first": 53, "words": EXPECTED_WALLS_RAMP},
    {"first": 83, "words": EXPECTED_CEIL_RAMP},
]


def _assemble_d4_wallsel_and_gfx(folder: Path) -> tuple[bytes, dict[str, int], int]:
    """Compile Core/gfx_sheet_table.asm + wall_profile_selector.asm + abyss_gbc_interiors.asm + wall_profile_gfx.asm."""
    folder.mkdir(parents=True, exist_ok=True)
    image = bytearray(b"\xFF" * 0x400000)

    # Seed vanilla bytes asserted by wall_profile_selector.asm
    image[_snes_to_pc(0x018979):_snes_to_pc(0x01897E)] = bytes([0xBF, 0x00, 0x80, 0x01, 0xAA])
    image[_snes_to_pc(0x0189AE):_snes_to_pc(0x0189B3)] = bytes([0xBF, 0xF0, 0x83, 0x01, 0xAA])
    image[_snes_to_pc(0x00E636):_snes_to_pc(0x00E63C)] = bytes([0xA6, 0x0F, 0xE0, 0x04, 0xB0, 0xF7])
    struct.pack_into("<I", image, _snes_to_pc(0x00DF1A), 0x02857EA9)
    image[_snes_to_pc(0x0E9659):_snes_to_pc(0x0E9919)] = b"\xAA" * (0x0E9919 - 0x0E9659)
    image[_snes_to_pc(0x0E97F5):_snes_to_pc(0x0E97FD)] = bytes([0xBF, 0x19, 0x97, 0x0E, 0x9F, 0xC0, 0xFE, 0x7E])
    image[_snes_to_pc(0x01B641):_snes_to_pc(0x01B647)] = bytes([0xC8, 0xB7, 0x0D, 0x8D, 0xA2, 0x0A])

    # Vanilla wall subtable offsets for non-profiled fallback checks
    for obj in range(0xF8):
        struct.pack_into("<H", image, _snes_to_pc(0x018000) + obj * 2, 0x1000 + obj * 2)
    for obj in range(0x40):
        struct.pack_into("<H", image, _snes_to_pc(0x0183F0) + obj * 2, 0x2000 + obj * 2)

    # Vanilla GfxSheet pointer rows $00..$DE for non-remapped sheet checks
    for idx in range(0xDF):
        image[_snes_to_pc(0x00CF80) + idx] = 0x05
        image[_snes_to_pc(0x00D05F) + idx] = 0x90
        image[_snes_to_pc(0x00D13E) + idx] = idx

    # Blockset rows asserted by kits.asm (D1/D2/D3/D4/D5/D6/HoS/KRC/S1/S2)
    image[_snes_to_pc(0x00E073):_snes_to_pc(0x00E076)] = bytes([0x00, 0x01, 0x10])  # Blk $00 (D3 Castle)
    image[_snes_to_pc(0x00E07B):_snes_to_pc(0x00E07E)] = bytes([0x0A, 0x01, 0x15])  # Blk $01 (D4 / D3 Prison)
    image[_snes_to_pc(0x00E083):_snes_to_pc(0x00E086)] = bytes([0x00, 0x01, 0x10])  # Blk $02 (D3 Main)
    image[_snes_to_pc(0x00E08B)] = 0x61
    image[_snes_to_pc(0x00E08D)] = 0x13
    image[_snes_to_pc(0x00E093):_snes_to_pc(0x00E096)] = bytes([0x02, 0x03, 0x12])  # Blk $04 (D6)
    image[_snes_to_pc(0x00E09B):_snes_to_pc(0x00E09E)] = bytes([0x61, 0x01, 0x10])  # Blk $05 (D2)
    image[_snes_to_pc(0x00E0A4)] = 0x03
    image[_snes_to_pc(0x00E0B4)] = 0x01                                              # Blk $08 slot 1 (S1)
    image[_snes_to_pc(0x00E0CC)] = 0x01
    image[_snes_to_pc(0x00E0DC):_snes_to_pc(0x00E0DE)] = bytes([0x03, 0x12])        # Blk $0D slots 1-2 (S2)
    image[_snes_to_pc(0x00DD9B):_snes_to_pc(0x00DD9F)] = bytes([0x08, 0x0E, 0x22, 0x1B])  # Row $01
    image[_snes_to_pc(0x00DD9F)] = 0x06
    image[_snes_to_pc(0x00DDA1)] = 0x1F
    image[_snes_to_pc(0x00DDA2)] = 0x18
    image[_snes_to_pc(0x00DDA3)] = 0x07
    image[_snes_to_pc(0x00DDA7):_snes_to_pc(0x00DDAB)] = bytes([0x09, 0x27, 0x29, 0xC1])  # Row $04
    image[_snes_to_pc(0x00DDAB)] = 0x09
    image[_snes_to_pc(0x00DDAD)] = 0x20
    image[_snes_to_pc(0x00DDAF)] = 0x0B
    image[_snes_to_pc(0x00DDB7):_snes_to_pc(0x00DDBB)] = bytes([0x62, 0x00, 0x26, 0x1B])  # Row $08 (S1)
    image[_snes_to_pc(0x00DDC3):_snes_to_pc(0x00DDC7)] = bytes([0x0B, 0x01, 0x02, 0x1D])  # Row $0B
    image[_snes_to_pc(0x00DDCB):_snes_to_pc(0x00DDCF)] = bytes([0x0B, 0x00, 0x29, 0x16])  # Row $0D (S2)
    image[_snes_to_pc(0x00DDF3):_snes_to_pc(0x00DDF7)] = bytes([0x09, 0x00, 0x24, 0x1B])  # Row $17
    image[_snes_to_pc(0x00DDF7):_snes_to_pc(0x00DDFB)] = bytes([0x08, 0x00, 0x22, 0x1B])  # Row $18
    image[_snes_to_pc(0x00DDFB):_snes_to_pc(0x00DDFF)] = bytes([0x09, 0x00, 0x25, 0x1B])  # Row $19
    image[_snes_to_pc(0x00DDFF):_snes_to_pc(0x00DE03)] = bytes([0x09, 0x00, 0x26, 0x1B])  # Row $1A
    image[_snes_to_pc(0x00DE03):_snes_to_pc(0x00DE07)] = bytes([0x0A, 0x00, 0x27, 0x1D])  # Row $1B
    image[_snes_to_pc(0x00DE07):_snes_to_pc(0x00DE0B)] = bytes([0x09, 0x00, 0x28, 0x1E])  # Row $1C

    # Palette pointer table offsets asserted by kits.asm + recognizable base pal $0A words
    for snes_addr, val in (
        (0x1BEC4B, 0x0000),
        (0x1BEC4D, 0x00B4),
        (0x1BEC4F, 0x0168),
        (0x1BEC53, 0x02D0),
        (0x1BEC55, 0x0384),
        (0x1BEC57, 0x0438),
        (0x1BEC59, 0x04EC),
        (0x1BEC5B, 0x05A0),
        (0x1BEC5D, 0x0654),
        (0x1BEC61, 0x07BC),
        (0x1BEC63, 0x0870),
        (0x1BEC65, 0x0924),
        (0x1BEC6D, 0x0BF4),
        (0x1BEC6F, 0x0CA8),
        (0x1BEC71, 0x0D5C),
    ):
        struct.pack_into("<H", image, _snes_to_pc(snes_addr), val)
    for i in range(90):
        struct.pack_into("<H", image, _snes_to_pc(0x1BD734 + 0x0384) + i * 2, 0x2100 + i)

    # Palette sets at $0ED460: 0->$10, 1->$08, 2->$0A, 3->$00, 4->$0E, 5->$16, 6->$18, 7->$02, 8->$0C, 9->$04, 10->$12
    for set_id, pal_id in ((0, 0x10), (1, 0x08), (2, 0x0A), (3, 0x00), (4, 0x0E), (5, 0x16), (6, 0x18), (7, 0x02), (8, 0x0C), (9, 0x04), (10, 0x12)):
        image[_snes_to_pc(0x0ED460) + set_id * 4] = pal_id

    d2_rooms = {0x00E, 0x01E, 0x02E, 0x03E, 0x03F, 0x04E, 0x04F, 0x05E,
                0x05F, 0x06E, 0x06F, 0x07E, 0x07F, 0x08E, 0x08F, 0x0DE}
    d3_castle_rooms = {0x001, 0x050, 0x052, 0x060, 0x061, 0x062}
    d3_main_rooms = {0x029, 0x030, 0x039, 0x047, 0x048, 0x049, 0x051, 0x056, 0x057, 0x058, 0x066, 0x067, 0x068}
    d3_prison_rooms = {0x054, 0x055, 0x064, 0x065, 0x070, 0x080}
    d3_sewer_12_rooms = {0x071, 0x081, 0x082}
    s1_rooms = {0x07A, 0x08A, 0x09A, 0x0AA, 0x0BA, 0x0CA}
    s2_rooms = {0x073, 0x074, 0x075, 0x076, 0x083, 0x084, 0x085, 0x086}
    d8_all = {0x090, 0x091, 0x092, 0x093, 0x094, 0x095, 0x096, 0x0A0, 0x0A6, 0x0A7, 0x0B0, 0x0F7}
    krc_p18 = {0x03C, 0x0E0, 0x0E1, 0x0E2, 0x0E8, 0x0EA, 0x0ED, 0x0F0, 0x0F1,
               0x0F8, 0x0F9, 0x0FA, 0x0FD, 0x0FE, 0x0FF, 0x10A, 0x10C}
    krc_p02 = {0x0E6, 0x0E7, 0x11B}
    krc_p0e = {0x0E3}

    # Seed room headers at $228000 / $229000 for all 304 rooms
    for r in range(0x130):
        hdr_snes = 0x229000 + r * 4
        struct.pack_into("<H", image, _snes_to_pc(0x228000) + r * 2, hdr_snes & 0xFFFF)
        if r == 0x059 or r in d3_main_rooms:
            pal_set, blk = 3, 0x02
        elif r in d3_castle_rooms:
            pal_set, blk = 3, 0x00
        elif r in d3_prison_rooms:
            pal_set, blk = 7, 0x01
        elif r in d3_sewer_12_rooms:
            pal_set, blk = 10, 0x03
        elif r == 0x072:
            pal_set, blk = 9, 0x03
        elif r in s1_rooms:
            pal_set, blk = 10, 0x08
        elif r in s2_rooms:
            pal_set, blk = 6, 0x0D
        elif r in krc_p18:
            pal_set, blk = 6, 0x06
        elif r in krc_p02:
            pal_set, blk = 7, 0x06
        elif r in krc_p0e:
            pal_set, blk = 4, 0x06
        elif r in (0x012, 0x022):
            pal_set, blk = 5, 0x03
        elif r in D1_GROTTO_ROOMS:
            pal_set, blk = 0, 0x05
        elif r in d2_rooms:
            pal_set, blk = 8, 0x05
        elif r in GLACIA_ROOMS or r == 0x12F:
            pal_set, blk = 1, 0x0B
        elif r in D4_ZORA_ROOMS:
            pal_set, blk = 2, 0x01
        elif r in D6_GORON_ROOMS:
            pal_set, blk = 4, 0x04
        elif r in d8_all:
            pal_set, blk = 7, 0x0A
        else:
            pal_set, blk = 3, 0x01
        image[_snes_to_pc(hdr_snes):_snes_to_pc(hdr_snes + 4)] = bytes([0x00, pal_set, blk, 0x00])

    # abyss_gbc_interiors + estate_door_frames hook assertions
    struct.pack_into("<I", image, _snes_to_pc(0x00E219), 0x00A930C2)
    struct.pack_into("<I", image, _snes_to_pc(0x00E21D), 0x21168D20)
    struct.pack_into("<I", image, _snes_to_pc(0x028A63), 0x00D6F922)
    struct.pack_into("<I", image, _snes_to_pc(0x028CED), 0x00D66E22)
    struct.pack_into("<I", image, _snes_to_pc(0x02940F), 0x00D66E22)
    struct.pack_into("<H", image, _snes_to_pc(0x1BEE74), 0x21C2)
    image[_snes_to_pc(0x1BEE76)] = 0xAE
    struct.pack_into("<H", image, _snes_to_pc(0x1BEE77), 0x0AB6)
    for site, target in (
        (0x01A97F, 0x01A968), (0x01AAD2, 0x01AABB), (0x01AB94, 0x01AB78), (0x01AC36, 0x01AC1A),
        (0x01FB06, 0x01FAE9), (0x01FBBD, 0x01FBA0), (0x01FC7B, 0x01FC57), (0x01FD39, 0x01FD15),
    ):
        disp = (target - (site + 4)) & 0xFF
        image[_snes_to_pc(site):_snes_to_pc(site) + 4] = bytes([0xC6, 0x0E, 0xD0, disp])
    image[_snes_to_pc(0x0187EE):_snes_to_pc(0x0187F4)] = bytes([0xA2, 0x1E, 0x00, 0x9C, 0x60, 0x04])
    image[_snes_to_pc(0x01B967):_snes_to_pc(0x01B96C)] = bytes([0xC2, 0x30, 0xAE, 0x32, 0x04])
    image[_snes_to_pc(0x01A9DB):_snes_to_pc(0x01A9E4)] = bytes([0xA0, 0x56, 0x26, 0xA9, 0x0A, 0x00, 0x4C, 0xA2, 0x9D])
    image[_snes_to_pc(0x01A563):_snes_to_pc(0x01A569)] = bytes([0xA9, 0x04, 0x00, 0x20, 0x80, 0x8D])
    image[_snes_to_pc(0x01A583)] = 0x60

    rom_path = folder / "d4_wallsel_fixture.sfc"
    rom_path.write_bytes(image)

    asm_path = folder / "harness.asm"
    asm_path.write_text(
        "lorom\n"
        "!DISABLE_SPRITES = 0\n"
        "!DISABLE_DUNGEON = 0\n"
        "!ENABLE_D3_PRISON_SEQUENCE = 0\n"
        "!SHRINE_POWER_LAVA_ANIM = 0\n"
        "!ENABLE_WALL_PROFILE_SELECTOR = 1\n"
        f"WallSel_Buffer = ${WALLSEL_BUFFER:06X}\n"
        "Dungeon_LoadCustomTileAttr = $0E9430\n"
        "org $0E9430 : RTL\n"
        "org $0E9500\n"
        "Oracle_EonOwl_ArrivalSheet: RTL\n"
        "Oracle_AbyssGbc_SprTail: LDA.b $02 : PLD : REP #$10 : PLX : PLP : RTL\n"
        "Oracle_RoomState_TestRoom_Long: CLC : RTL\n"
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
            "asar",
            "--no-title-check",
            "--fix-checksum=off",
            "--symbols=wla",
            f"-I{ROOT.as_posix()}",
            str(asm_path),
            str(rom_path),
        ],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    m = re.search(r"End of wall_profile_selector\.asm\s+([0-9A-Fa-f]+)", proc.stdout)
    assert m is not None, f"Missing end address print:\n{proc.stdout}"
    end_addr = int(m.group(1), 16)
    labels = {
        mm[3]: int(mm[1] + mm[2], 16)
        for mm in re.finditer(
            r"(?m)^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$",
            rom_path.with_suffix(".sym").read_text(encoding="utf-8"),
        )
    }
    return rom_path.read_bytes(), labels, end_addr


class D4ZoraDarkWallsTests(unittest.TestCase):
    def test_gen_wall_profiles_build_check_passes(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(ROOT / "Scripts/Generate/gen_wall_profiles.py"), "build", "--check"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)

    def test_profile_kit_partition_and_disjoint_resources(self) -> None:
        cfg = json.loads((PROFILES_DIR / "wall_profiles.json").read_text(encoding="utf-8"))
        by_name = {p["name"]: p for p in cfg["profiles"]}
        self.assertIn("d4_zora_dark", by_name)
        p = by_name["d4_zora_dark"]
        self.assertEqual(p["id"], 10)
        self.assertEqual(p["words"], "zora_dark_v10.words.json")
        self.assertEqual(p["kit"], "zora_dark_v10")

        groups_by_name = {g["name"]: g for g in cfg["groups"]}
        self.assertIn("d4_zora", groups_by_name)
        d4_group = groups_by_name["d4_zora"]
        self.assertEqual(d4_group["profile"], "d4_zora_dark")
        self.assertIsNone(d4_group.get("world"))
        self.assertEqual([int(r, 16) for r in d4_group["rooms"]], list(D4_ZORA_ROOMS))

        d4_bound = {int(r, 16) for r in d4_group["rooms"]}
        self.assertNotIn(ZORA_CHAMBERS_CONTROL_ROOM, d4_bound)
        for ctrl in KALYXO_CASTLE_CONTROL_ROOMS:
            self.assertNotIn(ctrl, d4_bound)

        kit = json.loads((KITS_DIR / "zora_dark_v10.kit.json").read_text(encoding="utf-8"))
        self.assertEqual(kit["verdict"], "routed")
        self.assertIsNone(kit["private_row"])
        self.assertEqual(kit["sync_style"], "0x85")
        self.assertEqual(kit["stream_bank"], "0x6F")
        self.assertIsNone(kit["palette"])
        self.assertEqual(kit["expanded_palette"]["copy_of"], "0x0A")
        self.assertEqual(kit["expanded_palette"]["copy_offset"], "0x0384")
        self.assertEqual(kit["expanded_palette"]["splices"], EXPECTED_EXPANDED_SPLICES)
        self.assertEqual(
            [(s["slot"], s["remap_from"]) for s in kit["sheets"]],
            [(0, "0x0A"), (1, "0x01"), (2, "0x15"), (3, "0x08"), (5, "0x22")],
        )
        for slot_meta in kit["sheets"]:
            self.assertIsNone(slot_meta["sheet"])
            raw_sheet = sheet_codec.grid_to_sheet(
                sheet_codec.text_to_grid((KITS_DIR / slot_meta["source"]).read_text(encoding="utf-8"))
            )
            self.assertEqual(len(raw_sheet), 1536)
            self.assertEqual(hashlib.sha256(raw_sheet).hexdigest(), slot_meta["decoded_sha256"])
        self.assertEqual(kit["char_map"], {})
        tile_types = {int(k, 16): int(v, 16) for k, v in kit["tile_types"].items()}
        self.assertGreaterEqual(len(tile_types), 30)
        self.assertIn(0x01, tile_types.values())
        self.assertIn(0x28, tile_types.values())
        self.assertIn(0x2A, tile_types.values())
        self.assertEqual(kit["blocked"], [])
        self.assertEqual(
            kit["door_frames"],
            {
                "pattern_lookup": "Oracle_D4ZoraDoor_PatternLookup",
                "grand_exit_s": "Oracle_D4ZoraArt_Grandexit_S",
                "stair_up_n": "Oracle_D4ZoraArt_StairUp_N",
                "stair_down_n": "Oracle_D4ZoraArt_StairDown_N",
                "json": "Dungeons/Data/mc_kits/d4_zora_temple/d4_zora_door_frames.json",
            },
        )

        # Confirm zero new global $DF-$FE sheet IDs were added to kits.asm and all 5 slots route via Bank $6F
        kits_asm = (KITS_DIR / "kits.asm").read_text(encoding="utf-8")
        self.assertEqual(
            set(re.findall(r"WallSel_KitSheet_([0-9A-F]{2})", kits_asm)),
            {"FD", "F4", "FE", "F3"},
        )
        for slot in (0, 1, 2, 3, 5):
            self.assertIn(f"WallSel_KitRemap_zora_dark_v10_slot{slot}:", kits_asm)


class D4ZoraDarkCompiledCpuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        tmp_path = Path(cls._tmp.name)
        cls.lib = _build_cpu_lib(tmp_path)
        cls.rom, cls.labels, cls.end_addr = _assemble_d4_wallsel_and_gfx(tmp_path / "rom")
        words_doc = json.loads((PROFILES_DIR / "zora_dark_v10.words.json").read_text(encoding="utf-8"))
        cls.remapped_words = {
            int(obj_hex, 16): [int(w.lstrip("$"), 16) for w in ws]
            for obj_hex, ws in words_doc["classes"].items()
        }
        kit_doc = json.loads((KITS_DIR / "zora_dark_v10.kit.json").read_text(encoding="utf-8"))
        cls.tile_types = {int(k, 16): int(v, 16) for k, v in kit_doc["tile_types"].items()}

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def _fixture(self) -> Fixture:
        return Fixture(self.lib, self.rom, self.labels)

    def _read_buffer(self, f: Fixture, n_words: int) -> list[int]:
        base = WALLSEL_BUFFER - 0x7E0000
        return [
            f.ram[base + 2 * i] | (f.ram[base + 2 * i + 1] << 8)
            for i in range(n_words)
        ]

    def test_bank_limits_and_compiled_execution(self) -> None:
        self.assertLessEqual(self.end_addr, 0x450000, f"WallSel overran Bank $44: {self.end_addr:#x}")
        slot_addrs = {
            0x0A: self.labels["WallSel_KitRemap_zora_dark_v10_slot0"],
            0x01: self.labels["WallSel_KitRemap_zora_dark_v10_slot1"],
            0x15: self.labels["WallSel_KitRemap_zora_dark_v10_slot2"],
            0x08: self.labels["WallSel_KitRemap_zora_dark_v10_slot3"],
            0x22: self.labels["WallSel_KitRemap_zora_dark_v10_slot5"],
        }
        for sid, addr in slot_addrs.items():
            self.assertEqual((addr >> 16) & 0xFF, 0x6F, f"slot ${sid:02X} moved out of Bank $6F: {addr:#x}")

        f = self._fixture()
        try:
            f.ram[0x0D] = 0x00
            f.ram[0x0E] = 0x08
            f.ram[0x0F] = 0x7E
            f.ram[0x0802] = 0x01  # header blk=$01

            # 1. All 16 D4 Zora Temple rooms
            f.ram[0x0F3CA] = 0x00  # Light World
            for room in D4_ZORA_ROOMS:
                f.ram[0xA0] = room & 0xFF
                f.ram[0xA1] = (room >> 8) & 0xFF
                f.ram[0x0AA2] = 0x00
                f.ram[0x0AB6] = 0x0A
                _run_call(f, "WallSel_HeaderGfx", m8=True, x8=False, y=1)
                self.assertEqual(f.ram[0x0AA2], 0x01, f"room ${room:03X} blockset mismatch")
                self.assertEqual(f.ram[0x0AB6], 0x0A, f"room ${room:03X} base palette mismatch")
                _run_call(f, "WallSel_GetSyncStyle", m8=True, x8=True)
                self.assertEqual(f.cpu.a & 0xFF, 0x85, f"room ${room:03X} sync_style mismatch")

                for ch in range(0x00, 0x180):
                    f.ram[0xFE00 + ch] = 0x77
                _run_call(f, "WallSel_LoadTileAttr", m8=True, x8=True)
                untouched = min(set(range(0xC0, 0x100)) - set(self.tile_types))
                self.assertEqual(f.ram[0xFE00 + untouched], 0xAA, f"room ${room:03X} untouched tile ${untouched:03X} changed")
                for ch, expected_tt in self.tile_types.items():
                    self.assertEqual(
                        f.ram[0xFE00 + ch], expected_tt,
                        f"room ${room:03X} tile ${ch:03X} type mismatch",
                    )

                for obj, expected_words in self.remapped_words.items():
                    if obj < 0x100:
                        _run_call(f, "WallSel_Sub1", m8=False, x8=False, x=obj * 2)
                    else:
                        _run_call(f, "WallSel_Sub2", m8=False, x8=False, x=(obj - 0x100) * 2)
                    self.assertEqual(
                        f.cpu.a, WALLSEL_BUFFER_OFFSET,
                        f"room ${room:03X} obj ${obj:03X} did not redirect to WallSel_Buffer",
                    )
                    self.assertEqual(
                        self._read_buffer(f, len(expected_words)), expected_words,
                        f"room ${room:03X} obj ${obj:03X} words mismatch",
                    )

            # Expanded palette sync_style=$85 writes Pal 2 LO==HI, Pal 4 HI, Pal 5 HI, Pal 7 HI
            f.ram[0x0AA8] = 0x00
            f.ram[0x0AA9] = 0x00
            _run_call(f, "WallSel_LoadExpandedPal", m8=True, x8=True, y=0x85)
            cgram_aux = 0xC342
            for sp in EXPECTED_EXPANDED_SPLICES:
                for idx, word_hex in enumerate(sp["words"]):
                    word_idx = sp["first"] + idx
                    row, col = divmod(word_idx, 15)
                    off = cgram_aux + row * 32 + col * 2
                    got = f.ram[off] | (f.ram[off + 1] << 8)
                    self.assertEqual(got, int(word_hex.lstrip("$"), 16), f"expanded pal word {word_idx} mismatch")

            # 2. GfxSheet_GetPtr_BgCA redirects D4 Light World Slots 0/1/2/3/5 to Bank $6F
            f.ram[0x001B] = 0x01
            f.ram[0x0AA2] = 0x01
            f.ram[0xA0] = 0x28
            f.ram[0xA1] = 0x00
            f.ram[0x0F3CA] = 0x00
            for sid, want_addr in slot_addrs.items():
                _run_call(f, "GfxSheet_GetPtr_BgCA", m8=True, x8=True, y=sid)
                ptr = f.ram[0xC8] | (f.ram[0xC9] << 8) | (f.ram[0xCA] << 16)
                self.assertEqual(ptr, want_addr, f"D4 slot ${sid:02X} ptr mismatch")

            # Other slots ($1B, $20) keep base GfxSheet pointers
            for sheet in (0x1B, 0x20):
                _run_call(f, "GfxSheet_GetPtr_BgCA", m8=True, x8=True, y=sheet)
                ptr = f.ram[0xC8] | (f.ram[0xC9] << 8) | (f.ram[0xCA] << 16)
                self.assertEqual(ptr, (0x05 << 16) | (0x90 << 8) | sheet)

            # Outdoors ($1B == 0) stays base sheet $08
            f.ram[0x001B] = 0x00
            _run_call(f, "GfxSheet_GetPtr_BgCA", m8=True, x8=True, y=0x08)
            ptr = f.ram[0xC8] | (f.ram[0xC9] << 8) | (f.ram[0xCA] << 16)
            self.assertEqual(ptr, 0x059008)

            # 3. Control rooms: Zora Chambers $105 stays 100% vanilla, and D3 Prison rooms
            #    (054/055/070/080 = $94, 064/065 = $91) stay isolated from D4 zora_dark_v10 streams & Slot 2/5/6 attrs.
            f.ram[0x001B] = 0x01
            zora_ptrs = set(slot_addrs.values())
            for ctrl_room in (ZORA_CHAMBERS_CONTROL_ROOM,):
                f.ram[0xA0] = ctrl_room & 0xFF
                f.ram[0xA1] = (ctrl_room >> 8) & 0xFF
                f.ram[0x0AA2] = 0x00
                f.ram[0x0AB6] = 0x0A
                _run_call(f, "WallSel_HeaderGfx", m8=True, x8=False, y=1)
                self.assertEqual(f.ram[0x0AA2], 0x01, f"control room ${ctrl_room:03X} blockset changed")
                self.assertEqual(f.ram[0x0AB6], 0x0A, f"control room ${ctrl_room:03X} palette changed")

                for sid in slot_addrs:
                    _run_call(f, "GfxSheet_GetPtr_BgCA", m8=True, x8=True, y=sid)
                    ptr = f.ram[0xC8] | (f.ram[0xC9] << 8) | (f.ram[0xCA] << 16)
                    self.assertEqual(ptr, (0x05 << 16) | (0x90 << 8) | sid, f"control room ${ctrl_room:03X} remapped ${sid:02X}")

                for ch in range(0x00, 0x180):
                    f.ram[0xFE00 + ch] = 0x77
                _run_call(f, "WallSel_LoadTileAttr", m8=True, x8=True)
                for ch in self.tile_types:
                    want = 0x77 if 0x140 <= ch < 0x1C0 else 0xAA
                    self.assertEqual(
                        f.ram[0xFE00 + ch], want,
                        f"control room ${ctrl_room:03X} touched tile ${ch:03X} attribute",
                    )

                for obj in (0x001, 0x003, 0x00D, 0x061, 0x063):
                    _run_call(f, "WallSel_Sub1", m8=False, x8=False, x=obj * 2)
                    self.assertEqual(f.cpu.a, 0x1000 + obj * 2)
                for obj in (0x100, 0x108, 0x10F):
                    _run_call(f, "WallSel_Sub2", m8=False, x8=False, x=(obj - 0x100) * 2)
                    self.assertEqual(f.cpu.a, 0x2000 + (obj - 0x100) * 2)

            for d3_room in KALYXO_CASTLE_CONTROL_ROOMS:
                f.ram[0xA0] = d3_room & 0xFF
                f.ram[0xA1] = (d3_room >> 8) & 0xFF
                f.ram[0x0AA2] = 0x00
                f.ram[0x0AB6] = 0x0A
                _run_call(f, "WallSel_HeaderGfx", m8=True, x8=False, y=1)
                self.assertEqual(f.ram[0x0AA2], 0x01, f"D3 room ${d3_room:03X} blockset changed")
                self.assertEqual(f.ram[0x0AB6], 0x0A, f"D3 room ${d3_room:03X} palette changed")
                for sid in slot_addrs:
                    _run_call(f, "GfxSheet_GetPtr_BgCA", m8=True, x8=True, y=sid)
                    ptr = f.ram[0xC8] | (f.ram[0xC9] << 8) | (f.ram[0xCA] << 16)
                    self.assertNotIn(ptr, zora_ptrs, f"D3 room ${d3_room:03X} leaked zora_dark_v10 stream")
                for ch in range(0x00, 0x1C0):
                    f.ram[0xFE00 + ch] = 0x77
                _run_call(f, "WallSel_LoadTileAttr", m8=True, x8=True)
                for ch in range(0x80, 0xC0):
                    self.assertIn(f.ram[0xFE00 + ch], (0x77, 0xAA), f"D3 room ${d3_room:03X} leaked D4 Slot 2 attr ${ch:03X}")
                for ch in range(0x140, 0x1C0):
                    self.assertEqual(f.ram[0xFE00 + ch], 0x77, f"D3 room ${d3_room:03X} touched Slot 5/6 char ${ch:03X}")
        finally:
            f.close()


if __name__ == "__main__":
    unittest.main()
