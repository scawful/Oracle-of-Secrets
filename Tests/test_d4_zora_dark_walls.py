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
from unittest.mock import patch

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
    0x12A, 0x12B,
)
# D4 $037 Spillway draws its original-placement carpet with the vanilla throne-room
# runner (WallSel_D4SpillwayCarpet): trim $034/$071 -> donor glyph $173, fill
# $033/$070 -> solid $0C6, both on palette 6.
D4_SPILLWAY_CARPET_WORDS = {
    0x033: [0x18C6] * 16,
    0x034: [0x1973],
    0x070: [0x18C6] * 16,
    0x071: [0x1973],
}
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

EXPECTED_WALLS_RAMP = ["$28A7", "$3108", "$396A", "$460C", "$528E", "$5EF2", "$6B56"]
EXPECTED_DOORS_RAMP = ["$0CA5", "$28A7", "$396A", "$460C", "$528E", "$5AF3", "$6B56"]  # room palette $0A row 2 (master door ramp)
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

    # Seed vanilla bytes asserted by wall_profile_selector.asm, abyss_gbc_interiors.asm, and estate_door_frames.asm
    for i in range(0xC0):
        image[_snes_to_pc(0x0E9719) - 0xC0 + i] = 0xAA
    image[_snes_to_pc(0x018979):_snes_to_pc(0x01897E)] = bytes([0xBF, 0x00, 0x80, 0x01, 0xAA])
    image[_snes_to_pc(0x0189AE):_snes_to_pc(0x0189B3)] = bytes([0xBF, 0xF0, 0x83, 0x01, 0xAA])
    image[_snes_to_pc(0x00E636):_snes_to_pc(0x00E63C)] = bytes([0xA6, 0x0F, 0xE0, 0x04, 0xB0, 0xF7])
    struct.pack_into("<I", image, _snes_to_pc(0x00DF1A), 0x02857EA9)
    image[_snes_to_pc(0x0E9659):_snes_to_pc(0x0E9919)] = b"\xAA" * (0x0E9919 - 0x0E9659)
    image[_snes_to_pc(0x0E97F5):_snes_to_pc(0x0E97FD)] = bytes([0xBF, 0x19, 0x97, 0x0E, 0x9F, 0xC0, 0xFE, 0x7E])
    image[_snes_to_pc(0x01B641):_snes_to_pc(0x01B647)] = bytes([0xC8, 0xB7, 0x0D, 0x8D, 0xA2, 0x0A])
    image[_snes_to_pc(0x028E1D):_snes_to_pc(0x028E24)] = bytes([0xA9, 0x0A, 0x85, 0x17, 0x8D, 0x10, 0x07])

    struct.pack_into("<I", image, _snes_to_pc(0x00E219), 0x00A930C2)
    struct.pack_into("<I", image, _snes_to_pc(0x00E21D), 0x21168D20)
    struct.pack_into("<I", image, _snes_to_pc(0x028A63), 0x00D6F922)
    struct.pack_into("<I", image, _snes_to_pc(0x028CED), 0x00D66E22)
    struct.pack_into("<I", image, _snes_to_pc(0x02940F), 0x00D66E22)
    struct.pack_into("<H", image, _snes_to_pc(0x1BEE74), 0x21C2)
    image[_snes_to_pc(0x1BEE76)] = 0xAE
    struct.pack_into("<H", image, _snes_to_pc(0x1BEE77), 0x0AB6)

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

    # Private blockset rows + private palette offsets asserted by kits.asm
    for r, vb in gw.PRIVATE_ROWS.items():
        row_pc = _snes_to_pc(gw.AA2_ROWS + r * 4)
        image[row_pc:row_pc + 4] = bytes(vb)
    for pid, off in gw.PRIVATE_PALETTES.items():
        struct.pack_into("<H", image, _snes_to_pc(gw.PAL_INDEX + pid), off)

    image[_snes_to_pc(0x00E093):_snes_to_pc(0x00E096)] = bytes([0x02, 0x03, 0x12])  # Blk $04 main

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

    # Dynamically seed room headers ($228000 / $22FE00), palette sets, sheet slots, and palette sources
    profiles, _, room_profile, _ = gw.load_config()
    pid_of = {p["name"]: p["id"] for p in profiles}
    kits = gw.load_kits()
    pal_set_for_pid = {
        0x10: 0, 0x08: 1, 0x0A: 2, 0x00: 3, 0x0E: 4, 0x02: 5, 0x16: 6, 0x1C: 7, 0x18: 8,
    }
    for k in kits:
        pal_src = k.get("palette") or k.get("_inherited_palette") or k.get("expanded_palette")
        if pal_src is None:
            continue
        cp = gw.hx(pal_src["copy_of"])
        cp_off = gw.hx(pal_src["copy_offset"])
        if cp not in pal_set_for_pid:
            pal_set_for_pid[cp] = max(pal_set_for_pid.values()) + 1
        struct.pack_into("<H", image, _snes_to_pc(gw.PAL_INDEX + cp), cp_off)
        if cp != 0x0A:
            for i in range(90):
                struct.pack_into("<H", image, _snes_to_pc(gw.PAL_DATA + cp_off) + i * 2, ((cp << 8) & 0x7F00) + i)

    routed_kits = [
        k for k in kits
        if k["_row"] is not None or k.get("palette") or k.get("share_row_kit") or (k.get("sync_style") is not None and k.get("sheets"))
    ]
    room_hdr_reqs: dict[int, tuple[int | None, int | None]] = {}
    for k in routed_kits:
        sk = k.get("_shared_kit")
        base_bs = gw.hx(k.get("base_blockset") or (sk.get("base_blockset") if sk else None))
        pal_src = k.get("palette") or k.get("_inherited_palette") or k.get("expanded_palette")
        base_pal = gw.hx(pal_src["copy_of"]) if pal_src else None
        if k["_row"] is not None or k.get("sheets"):
            for s in k.get("sheets") or []:
                slot = int(s["slot"])
                cp = gw.hx(s["copy_of"])
                if slot < 3:
                    image[_snes_to_pc(gw.MAIN_GROUPS + base_bs * 8 + slot)] = cp
                else:
                    image[_snes_to_pc(gw.AA2_ROWS + base_bs * 4 + (slot - 3))] = cp
        pid = pid_of[k["profile"]]
        req_bs = base_bs if (k["_row"] is not None or sk is not None or k.get("sheets")) else None
        for r in range(gw.ROOM_COUNT):
            if room_profile[r] == pid:
                room_hdr_reqs[r] = (req_bs, base_pal)

    for k in kits:
        for rs in k.get("room_sheets") or []:
            r = gw.hx(rs["room"])
            bs = gw.hx(k["base_blockset"])
            rf = gw.hx(rs["remap_from"])
            slot = int(rs["slot"])
            image[_snes_to_pc(gw.AA2_ROWS + bs * 4 + (slot - 3))] = rf
            _, prev_pal = room_hdr_reqs.get(r, (None, None))
            room_hdr_reqs[r] = (bs, prev_pal)

    for pid, ps in pal_set_for_pid.items():
        image[_snes_to_pc(0x0ED460) + ps * 4] = pid

    for r in range(gw.ROOM_COUNT):
        hdr_off = 0x8400 + r * 4
        if r >= gw.OOSR2_ROOM_BASE:
            struct.pack_into("<H", image, _snes_to_pc(0x22FE00) + (r - gw.OOSR2_ROOM_BASE) * 2, hdr_off)
        else:
            struct.pack_into("<H", image, _snes_to_pc(0x228000) + r * 2, hdr_off)
        req_bs, req_pal = room_hdr_reqs.get(r, (None, None))
        blk = req_bs if req_bs is not None else 0x01
        ps = pal_set_for_pid[req_pal] if req_pal is not None else pal_set_for_pid[0x00]
        image[_snes_to_pc(0x220000 | hdr_off):_snes_to_pc(0x220000 | hdr_off) + 4] = bytes([0x00, ps, blk, 0x00])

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

    # Vanilla hook signatures and editable-base sheet IDs checked by the included wall kits.
    for address, signature in (
        (0x01AA42, "a2 f6 26 a9 0a 00 4c ed 97"),
        (0x01852C, "a8 11 c8 11 e8 11 08 12"),
        (0x018540, "68 12 88 12"),
        (0x018464, "78 11 90 11"),
        (0x01A65F, "c6 0e d0 d8 60"),
        (0x01A796, "c6 0e d0 d4 a5 08"),
        (0x01A5B1, "a9 04 00 20 80 8d"),
        (0x01A5D1, "60"),
        (0x0193FF, "a5 b2 85 0e"),
        (0x00E0B3, "61"),
        (0x00DDB5, "24"),
    ):
        expected = bytes.fromhex(signature)
        start = _snes_to_pc(address)
        image[start:start + len(expected)] = expected

    rom_path = folder / "d4_wallsel_fixture.sfc"
    rom_path.write_bytes(image)

    asm_path = folder / "harness.asm"
    asm_path.write_text(
        "lorom\n"
        f'incsrc "{(ROOT / "Config" / "feature_flags.asm").as_posix()}"\n'
        "!DISABLE_SPRITES = 0\n"
        "!DISABLE_DUNGEON = 0\n"
        "!SHRINE_POWER_LAVA_ANIM = 0\n"
        "!ENABLE_WALL_PROFILE_SELECTOR = 1\n"
        f"WallSel_Buffer = ${WALLSEL_BUFFER:06X}\n"
        "Dungeon_LoadCustomTileAttr = $0E9430\n"
        "org $0E9430 : RTL\n"
        "org $0E9500\n"
        "Oracle_EonOwl_ArrivalSheet: RTL\n"
        "Oracle_AbyssGbc_SprTail: LDA.b $02 : PLD : REP #$10 : PLX : PLP : RTL\n"
        "Oracle_RoomState_TestRoom_Long: CLC : RTL\n"
        "Dodongo_LoadLavaPalette: RTL\n"
        "SourceGlobalSheet_E6_w3 = $44A000\n"
        "MinishVillage_Sheet58 = $44A000\n"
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
    for k, v in list(labels.items()):
        if k.startswith("Oracle_WallSel_"):
            labels.setdefault(k[len("Oracle_"):], v)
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

    def test_solid_carpet_is_rejected_during_generation(self) -> None:
        kits = gw.load_kits()
        zora = next(kit for kit in kits if kit["kit"] == "zora_dark_v10")
        zora["_types"][0x06C] = 0x01
        with patch.object(gw, "load_kits", return_value=kits):
            with self.assertRaisesRegex(SystemExit, "carpet edges must be walkable"):
                gw.render()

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

        d4_rooms = {int(r, 16) for r in d4_group["rooms"]}
        self.assertNotIn(ZORA_CHAMBERS_CONTROL_ROOM, d4_rooms)
        self.assertIn("zora_jabu_chambers", groups_by_name)
        self.assertIn(ZORA_CHAMBERS_CONTROL_ROOM, {int(r, 16) for r in groups_by_name["zora_jabu_chambers"]["rooms"]})
        d3_prison_rooms = {int(r, 16) for r in groups_by_name["d3_kalyxo_prison"]["rooms"]}
        d3_prison_4f_rooms = {int(r, 16) for r in groups_by_name["d3_kalyxo_prison_4f"]["rooms"]}
        for ctrl in KALYXO_CASTLE_CONTROL_ROOMS:
            self.assertNotIn(ctrl, d4_rooms)
            if ctrl in (0x064, 0x065):
                self.assertIn(ctrl, d3_prison_4f_rooms)
            else:
                self.assertIn(ctrl, d3_prison_rooms)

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
                self.assertEqual(f.ram[0xFE6C], 0, f"room ${room:03X} carpet must be walkable")
                untouched = min(set(range(0xC0, 0x100)) - set(self.tile_types))
                self.assertEqual(f.ram[0xFE00 + untouched], 0xAA, f"room ${room:03X} untouched tile ${untouched:03X} changed")
                for ch, expected_tt in self.tile_types.items():
                    self.assertEqual(
                        f.ram[0xFE00 + ch], expected_tt,
                        f"room ${room:03X} tile ${ch:03X} type mismatch",
                    )

                for obj, expected_words in self.remapped_words.items():
                    if room == 0x037 and obj in D4_SPILLWAY_CARPET_WORDS:
                        expected_words = D4_SPILLWAY_CARPET_WORDS[obj]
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

            # 3. Control rooms: D3 Prison ($054/$055/$070/$080=$94, $064/$065=$91) and
            #    Wing 4 Zora Chambers ($105=$A3) stay isolated from D4 zora_dark_v10 streams & Slot 2/5/6 attrs.
            f.ram[0x001B] = 0x01
            zora_ptrs = set(slot_addrs.values())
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

            # Zora Chambers ($105) belongs to Wing 4 zora_jabu_chambers ($A3), with zero D4 bleed
            f.ram[0xA0] = ZORA_CHAMBERS_CONTROL_ROOM & 0xFF
            f.ram[0xA1] = (ZORA_CHAMBERS_CONTROL_ROOM >> 8) & 0xFF
            f.ram[0x0AA2] = 0x00
            f.ram[0x0AB6] = 0x0A
            _run_call(f, "WallSel_HeaderGfx", m8=True, x8=False, y=1)
            self.assertEqual(f.ram[0x0AA2], 0x01, "Zora Chambers $105 blockset changed")
            self.assertEqual(f.ram[0x0AB6], 0x0A, "Zora Chambers $105 palette changed")
            _run_call(f, "WallSel_GetSyncStyle", m8=True, x8=True)
            self.assertEqual(f.cpu.a & 0xFF, 0xA3)
            for sid in slot_addrs:
                _run_call(f, "GfxSheet_GetPtr_BgCA", m8=True, x8=True, y=sid)
                ptr = f.ram[0xC8] | (f.ram[0xC9] << 8) | (f.ram[0xCA] << 16)
                self.assertNotIn(ptr, zora_ptrs, f"Zora Chambers $105 leaked D4 stream on ${sid:02X}")
            _run_call(f, "GfxSheet_GetPtr_BgCA", m8=True, x8=True, y=0x08)
            ptr = f.ram[0xC8] | (f.ram[0xC9] << 8) | (f.ram[0xCA] << 16)
            self.assertEqual(ptr, self.labels["WallSel_KitRemap_zora_jabu_chambers_slot3"])
            self.assertNotEqual(ptr, slot_addrs[0x08])
        finally:
            f.close()


if __name__ == "__main__":
    unittest.main()
