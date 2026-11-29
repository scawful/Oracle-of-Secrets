#!/usr/bin/env python3
"""Unit and compiled 65816 CPU verification for WSR3 + DFR1 unification."""
from __future__ import annotations

import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))
sys.path.insert(0, str(ROOT / "Scripts" / "Generate"))

from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402

WALLSEL_BUFFER = 0x7E1EA9


def _snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def _seed_vanilla_hooks(image: bytearray) -> None:
    for i in range(0x200):
        image[_snes_to_pc(0x0E9719) + i] = (0xA0 + (i & 0x1F)) & 0xFF

    # wall_profile_selector.asm hook assertions
    image[_snes_to_pc(0x018979):_snes_to_pc(0x01897E)] = bytes([0xBF, 0x00, 0x80, 0x01, 0xAA])
    image[_snes_to_pc(0x0189AE):_snes_to_pc(0x0189B3)] = bytes([0xBF, 0xF0, 0x83, 0x01, 0xAA])
    image[_snes_to_pc(0x00E636):_snes_to_pc(0x00E63C)] = bytes([0xA6, 0x0F, 0xE0, 0x04, 0xB0, 0xF7])
    struct.pack_into("<I", image, _snes_to_pc(0x00DF1A), 0x02857EA9)
    image[_snes_to_pc(0x0E97F5):_snes_to_pc(0x0E97FD)] = bytes([0xBF, 0x19, 0x97, 0x0E, 0x9F, 0xC0, 0xFE, 0x7E])
    image[_snes_to_pc(0x01B641):_snes_to_pc(0x01B647)] = bytes([0xC8, 0xB7, 0x0D, 0x8D, 0xA2, 0x0A])

    for obj in range(0xF8):
        struct.pack_into("<H", image, _snes_to_pc(0x018000) + obj * 2, 0x1000 + obj * 2)
    for obj in range(0x40):
        struct.pack_into("<H", image, _snes_to_pc(0x0183F0) + obj * 2, 0x2000 + obj * 2)

    # Private blockset rows $17..$1C + active base rows
    image[_snes_to_pc(0x00DDF3):_snes_to_pc(0x00DDF7)] = bytes([0x09, 0x00, 0x24, 0x1B])
    image[_snes_to_pc(0x00DDF7):_snes_to_pc(0x00DDFB)] = bytes([0x08, 0x00, 0x22, 0x1B])
    image[_snes_to_pc(0x00DDFB):_snes_to_pc(0x00DDFF)] = bytes([0x09, 0x00, 0x25, 0x1B])
    image[_snes_to_pc(0x00DDFF):_snes_to_pc(0x00DE03)] = bytes([0x09, 0x00, 0x26, 0x1B])
    image[_snes_to_pc(0x00DE03):_snes_to_pc(0x00DE07)] = bytes([0x0A, 0x00, 0x27, 0x1D])
    image[_snes_to_pc(0x00DE07):_snes_to_pc(0x00DE0B)] = bytes([0x09, 0x00, 0x28, 0x1E])

    image[_snes_to_pc(0x00E08B):_snes_to_pc(0x00E08E)] = bytes([0x61, 0x01, 0x13])
    image[_snes_to_pc(0x00E093):_snes_to_pc(0x00E096)] = bytes([0x02, 0x03, 0x12])
    image[_snes_to_pc(0x00E0A4)] = 0x03
    image[_snes_to_pc(0x00E0AB):_snes_to_pc(0x00E0AE)] = bytes([0x00, 0x01, 0x11])
    image[_snes_to_pc(0x00E0BB):_snes_to_pc(0x00E0BE)] = bytes([0x00, 0x01, 0x13])
    image[_snes_to_pc(0x00E0C3):_snes_to_pc(0x00E0C6)] = bytes([0x00, 0x01, 0x11])
    image[_snes_to_pc(0x00E0CC)] = 0x01
    image[_snes_to_pc(0x00DD9B):_snes_to_pc(0x00DD9F)] = bytes([0x08, 0x0E, 0x22, 0x1B])
    image[_snes_to_pc(0x00DD9F)] = 0x06
    image[_snes_to_pc(0x00DDA1)] = 0x1F
    image[_snes_to_pc(0x00DDA2)] = 0x18
    image[_snes_to_pc(0x00DDA3)] = 0x07
    image[_snes_to_pc(0x00DDA7):_snes_to_pc(0x00DDAB)] = bytes([0x09, 0x27, 0x29, 0xC1])
    image[_snes_to_pc(0x00DDAF)] = 0x0B
    image[_snes_to_pc(0x00DDB3)] = 0x0C
    image[_snes_to_pc(0x00DDBB)] = 0x07
    image[_snes_to_pc(0x00DDC3):_snes_to_pc(0x00DDC7)] = bytes([0x0B, 0x27, 0x29, 0x1D])

    for sid in range(0xDF):
        addr = 0x108000 + sid * 0x100
        image[_snes_to_pc(0x00CF80) + sid] = (addr >> 16) & 0xFF
        image[_snes_to_pc(0x00D05F) + sid] = (addr >> 8) & 0xFF
        image[_snes_to_pc(0x00D13E) + sid] = addr & 0xFF

    for idx, off in ((0, 0x0000), (2, 0x00B4), (4, 0x0168), (8, 0x02D0), (10, 0x0384),
                     (14, 0x04EC), (16, 0x05A0), (22, 0x07BC), (24, 0x0870), (26, 0x0924),
                     (28, 0x09D8), (30, 0x0A8C), (34, 0x0BF4), (36, 0x0CA8), (38, 0x0D5C)):
        struct.pack_into("<H", image, _snes_to_pc(0x1BEC4B + idx), off)
    for i in range(90):
        struct.pack_into("<H", image, _snes_to_pc(0x1BE1E0) + i * 2, 0x2100 + i)
        struct.pack_into("<H", image, _snes_to_pc(0x1BDC20) + i * 2, 0x3100 + i)

    for ps, pid in ((0, 0x00), (1, 0x08), (2, 0x0E), (3, 0x10), (4, 0x0A), (5, 0x16), (6, 0x02), (7, 0x02), (8, 0x18), (9, 0x04), (10, 0x1E)):
        image[_snes_to_pc(0x0ED460) + ps * 4] = pid

    d1_rooms = {0x007, 0x009, 0x00A, 0x00B, 0x017, 0x019, 0x01A, 0x01B,
                0x02A, 0x02B, 0x031, 0x032, 0x033, 0x03A, 0x03B, 0x043,
                0x04A, 0x04B, 0x053, 0x05A, 0x05B, 0x063, 0x06A}
    glacia_all = {0x09E, 0x09F, 0x0AE, 0x0AF, 0x0BE, 0x0BF, 0x0CD, 0x0CE, 0x0CF,
                  0x0DC, 0x0DD, 0x12F, 0x0AC, 0x0AD, 0x0BB, 0x0BC, 0x0BD, 0x0CB, 0x0CC, 0x0DB}
    d4_zora_all = {0x006, 0x016, 0x018, 0x025, 0x026, 0x027, 0x028, 0x034,
                   0x035, 0x036, 0x037, 0x038, 0x044, 0x045, 0x046, 0x10B}
    d6_all = {0x069, 0x077, 0x078, 0x079, 0x087, 0x088, 0x089, 0x097, 0x098, 0x099,
              0x0A8, 0x0A9, 0x0B8, 0x0B9, 0x0C8, 0x0D7, 0x0D8, 0x0D9, 0x0DA}
    d8_all = {0x090, 0x091, 0x092, 0x093, 0x094, 0x095, 0x096, 0x0A0, 0x0A6, 0x0A7, 0x0B0, 0x0F7}
    d7_bs03 = {0x0A1, 0x0A2, 0x0A3, 0x0A4, 0x0A5, 0x0B1, 0x0B2, 0x0B3, 0x0B4, 0x0B5, 0x0B6,
               0x0C1, 0x0C2, 0x0C3, 0x0C4, 0x0C5, 0x0D5, 0x0D6}
    d7_bs09 = {0x0B7, 0x0C6, 0x0C7}
    d7_0c0 = {0x0C0}
    krc_p18 = {0x03C, 0x0E0, 0x0E1, 0x0E2, 0x0E8, 0x0EA, 0x0ED, 0x0F0, 0x0F1,
               0x0F8, 0x0F9, 0x0FA, 0x0FD, 0x0FE, 0x0FF, 0x10A, 0x10C}
    krc_p02 = {0x0E6, 0x0E7, 0x11B}
    krc_p0e = {0x0E3}
    for r in range(0x130):
        hdr_off = 0x8400 + r * 4
        struct.pack_into("<H", image, _snes_to_pc(0x228000) + r * 2, hdr_off)
        if r == 0x059:
            ps, blk = 0, 0x02
        elif r in krc_p18:
            ps, blk = 8, 0x06
        elif r in krc_p02:
            ps, blk = 7, 0x06
        elif r in krc_p0e:
            ps, blk = 2, 0x06
        elif r in d6_all:
            ps, blk = 2, 0x04
        elif r in glacia_all:
            ps, blk = 1, 0x0B
        elif r in d1_rooms:
            ps, blk = 3, 0x07
        elif r in d4_zora_all:
            ps, blk = 4, 0x01
        elif r in (0x012, 0x022):
            ps, blk = 5, 0x03
        elif r in d8_all:
            ps, blk = 6, 0x0A
        elif r in d7_bs03:
            ps, blk = 9, 0x03
        elif r in d7_bs09:
            ps, blk = 9, 0x09
        elif r in d7_0c0:
            ps, blk = 10, 0x09
        else:
            ps, blk = 7, 0x01
        image[_snes_to_pc(0x220000 | hdr_off) + 1] = ps
        image[_snes_to_pc(0x220000 | hdr_off) + 2] = blk

    # abyss_gbc_interiors hook assertions
    struct.pack_into("<I", image, _snes_to_pc(0x00E219), 0x00A930C2)
    struct.pack_into("<I", image, _snes_to_pc(0x00E21D), 0x21168D20)
    struct.pack_into("<I", image, _snes_to_pc(0x028A63), 0x00D6F922)
    struct.pack_into("<I", image, _snes_to_pc(0x028CED), 0x00D66E22)
    struct.pack_into("<I", image, _snes_to_pc(0x02940F), 0x00D66E22)
    struct.pack_into("<H", image, _snes_to_pc(0x1BEE74), 0x21C2)
    image[_snes_to_pc(0x1BEE76)] = 0xAE
    struct.pack_into("<H", image, _snes_to_pc(0x1BEE77), 0x0AB6)

    # estate_door_frames hook assertions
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


def _assemble_wsr3_dfr1_module(folder: Path) -> tuple[bytes, dict[str, int]]:
    folder.mkdir(parents=True, exist_ok=True)
    image = bytearray(b"\xFF" * 0x400000)
    _seed_vanilla_hooks(image)

    rom_path = folder / "wsr3_dfr1_fixture.sfc"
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
        "org $02811E : db $5D, $5D, $5D, $5D, $5D, $5D, $5D, $5F\n"
        "namespace Oracle\n"
        f'incsrc "{(ROOT / "Dungeons" / "wall_profile_selector.asm").as_posix()}"\n'
        f'incsrc "{(ROOT / "Dungeons" / "abyss_gbc_interiors.asm").as_posix()}"\n'
        "namespace off\n"
        f'incsrc "{(ROOT / "Core" / "gfx_sheet_table.asm").as_posix()}"\n'
        f'incsrc "{(ROOT / "Dungeons" / "wall_profile_gfx.asm").as_posix()}"\n'
        "org $45E900\n"
        "Test_CallEstateFinish:\n"
        "  REP #$30\n"
        "  JSR Oracle_EstateDoor_Finish\n"
        "  RTL\n"
        "org $01AAD6 : RTS\n"
        "org $019DA2\n"
        "  STA.l $7F5500 : TYA : STA.l $7F5502 : RTS\n"
        "org $01B000\n"
        "Test_CallGrandExit:\n"
        "  JSR $A9DB\n"
        "  RTL\n",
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
    for _ in range(80000):
        pc = (c.k << 16) | c.pc
        if pc == ret_addr:
            assert c.sp == sp, f"Unbalanced stack in {entry}: {c.sp:#x} != {sp:#x}"
            return
        if pc in f.stubs:
            f.stub(f.stubs[pc])
        f.lib.cpu_runOpcode(f.p)
    raise AssertionError(f"Instruction ceiling reached in {entry}")


class Wsr3Dfr1CompiledTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._td = tempfile.TemporaryDirectory(prefix="oos-wsr3-dfr1-")
        td = Path(cls._td.name)
        cls.lib = load_lakesnes_lib(root=ROOT, cpu_cls=Cpu)
        assert cls.lib is not None
        cls.rom, cls.labels = _assemble_wsr3_dfr1_module(td / "rom")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._td.cleanup()

    def _fixture(self) -> Fixture:
        return Fixture(self.lib, self.rom, self.labels)

    def test_wsr3_descriptor_layout_in_compiled_rom(self) -> None:
        import gen_wall_profiles as gwp

        profiles, _, _, _ = gwp.load_config()
        kits = gwp.load_kits()
        expected_routed = sum(1 for k in kits if k["_row"] is not None)
        expected_streams = sum(len(k.get("sync_streams") or []) for k in kits if k.get("sync_style") is not None) + sum(
            1
            for k in kits
            if k["_row"] is None and k.get("sync_style") is not None
            for s in (k.get("sheets") or [])
            if gwp.hx(s.get("sheet")) is None
        )
        expected_df = sum(1 for k in kits if k.get("door_frames") and k.get("sync_style") is not None)

        meta = self.labels["Oracle_WallSel_RenderMetadata"]
        pc = _snes_to_pc(meta)
        self.assertEqual(self.rom[pc:pc + 4], b"WSR3")
        room_count, cls_count, prof_count, kit_row0, routed = struct.unpack_from("<HBBBB", self.rom, pc + 4)
        self.assertEqual(room_count, gwp.ROOM_COUNT)
        self.assertEqual(prof_count, len(profiles))
        self.assertEqual(kit_row0, gwp.KIT_ROW0)
        self.assertEqual(routed, expected_routed)
        stream_count, df_count = struct.unpack_from("<BB", self.rom, pc + 55)
        self.assertEqual(stream_count, expected_streams)
        self.assertEqual(df_count, expected_df)

        df_tbl = int.from_bytes(self.rom[pc + 60:pc + 63], "little")
        self.assertEqual(df_tbl, self.labels["WallSel_DoorFrameStyleTable"])
        # df_count entries * 13 bytes + $00 terminator
        self.assertEqual(self.rom[_snes_to_pc(df_tbl) + expected_df * 13], 0x00)

        slot_src = self.labels["Oracle_WallSel_SlotSrc"]
        slot_len = self.labels["Oracle_WallSel_SlotLen"]
        slot_end = self.labels["Oracle_WallSel_SlotTables_End"]
        wall_data = self.labels["Oracle_WallSel_Data"]
        wall_data_end = self.labels["Oracle_WallSel_Data_End"]
        self.assertEqual(int.from_bytes(self.rom[pc + 22:pc + 25], "little"), slot_src)
        self.assertEqual(int.from_bytes(self.rom[pc + 25:pc + 28], "little"), slot_len)
        self.assertEqual(int.from_bytes(self.rom[pc + 28:pc + 31], "little"), wall_data)
        self.assertGreaterEqual(slot_src, 0x68C000)
        self.assertLess(slot_src, slot_len)
        self.assertLessEqual(slot_end, 0x68F000)
        self.assertGreaterEqual(wall_data, 0x63C000)
        self.assertLessEqual(wall_data_end, 0x640000)

    def test_remap_bg_sync_streams_across_glacia_d3_and_shrine(self) -> None:
        f = self._fixture()
        try:
            cases = [
                # Glacia B1 Cave ($81)
                (0x00BE, 0x08, 0x00, 0x5D, "Oracle_GlaciaCave_Anim_5D"),
                (0x00BE, 0x08, 0x00, 0x61, "Oracle_GlaciaCave_Slot0_61"),
                (0x00BE, 0x08, 0x00, 0x14, "Oracle_GlaciaCave_Slot2_14"),
                (0x00BE, 0x08, 0x00, 0x27, "Oracle_GlaciaCave_Slot5_27"),
                # Glacia Estate ($82) - row remap $01 AND sync streams $61/$14/$27
                (0x00CB, 0x17, 0x00, 0x01, "WallSel_KitRemap_glacia_estate_timber_slot1"),
                (0x00CB, 0x17, 0x00, 0x61, "Oracle_GlaciaEstate_Slot0_61"),
                (0x00CB, 0x17, 0x00, 0x14, "Oracle_GlaciaEstate_Slot2_14"),
                (0x00CB, 0x17, 0x00, 0x27, "Oracle_GlaciaEstate_Slot5_27"),
                # D3 Royal Throne ($8A, Bank $64 sync streams)
                (0x0059, 0x02, 0x00, 0x06, "WallSel_KitRemap_d3_kalyxo_throne_059_slot3"),
                (0x0059, 0x02, 0x00, 0x1F, "WallSel_KitRemap_d3_kalyxo_throne_059_slot5"),
                (0x0059, 0x02, 0x00, 0x18, "WallSel_KitRemap_d3_kalyxo_throne_059_slot6"),
                # Shrine of Power ($8B, Bank $64 molten lava anim $5D)
                (0x0073, 0x0D, 0x00, 0x5D, "WallSel_SyncStream_shrine_power_lava_5d"),
                (0x0086, 0x0D, 0x00, 0x5D, "WallSel_SyncStream_shrine_power_lava_5d"),
                # Kalyxo Regional Caves ($8C/$8D/$8E, Bank $64 shared Slot 1/3 streams)
                (0x00E8, 0x06, 0x00, 0x03, "WallSel_KitRemap_kalyxo_regional_caves_slot1"),
                (0x00E8, 0x06, 0x00, 0x0B, "WallSel_KitRemap_kalyxo_regional_caves_slot3"),
                (0x00E6, 0x06, 0x00, 0x03, "WallSel_KitRemap_kalyxo_regional_caves_slot1"),
                (0x00E6, 0x06, 0x00, 0x0B, "WallSel_KitRemap_kalyxo_regional_caves_slot3"),
                (0x00E3, 0x06, 0x00, 0x03, "WallSel_KitRemap_kalyxo_regional_caves_slot1"),
                (0x00E3, 0x06, 0x00, 0x0B, "WallSel_KitRemap_kalyxo_regional_caves_slot3"),
                # HoS Timber A ($87, Bank $45 sync_style-only Slot 0/2/3 streams)
                (0x0012, 0x03, 0x00, 0x61, "WallSel_KitRemap_hos_timber_a_slot0"),
                (0x0012, 0x03, 0x00, 0x13, "WallSel_KitRemap_hos_timber_a_slot2"),
                (0x0012, 0x03, 0x00, 0x07, "WallSel_KitRemap_hos_timber_a_slot3"),
                # D1 Mushroom Grotto ($8F, Bank $74 Slot 0/1/2/3 streams)
                (0x004A, 0x07, 0x00, 0x00, "WallSel_KitRemap_d1_grotto_v6_slot0"),
                (0x004A, 0x07, 0x00, 0x01, "WallSel_KitRemap_d1_grotto_v6_slot1"),
                (0x004A, 0x07, 0x00, 0x11, "WallSel_KitRemap_d1_grotto_v6_slot2"),
                (0x004A, 0x07, 0x00, 0x0C, "WallSel_KitRemap_d1_grotto_v6_slot3"),
                # Wave 2A: S3 Shrine of Courage ($9B, Bank $70 Slot 0/1/2/3 streams)
                (0x0007, 0x07, 0x00, 0x00, "WallSel_KitRemap_s3_courage_slot0"),
                (0x0007, 0x07, 0x00, 0x01, "WallSel_KitRemap_s3_courage_slot1"),
                (0x0007, 0x07, 0x00, 0x11, "WallSel_KitRemap_s3_courage_slot2"),
                (0x0007, 0x07, 0x00, 0x0C, "WallSel_KitRemap_s3_courage_slot3"),
                # Wave 2A: D8 Aether Spire ($88, Bank $70 Slot 0/2 streams; Slot 1/3/5 stay World-3 OOSG)
                (0x0090, 0x0A, 0x00, 0x0A, "WallSel_KitRemap_d8_spire_marble_slot0"),
                (0x0090, 0x0A, 0x00, 0x00, "WallSel_KitRemap_d8_spire_marble_slot0"),
                (0x0090, 0x0A, 0x00, 0x11, "WallSel_KitRemap_d8_spire_marble_slot2"),
                # Wave 2A: Wind Tribe Temple ($86, Bank $70 Slot 0/2 streams; Slot 1 stays World-3 $EC)
                (0x00F7, 0x0A, 0x00, 0x0A, "WallSel_KitRemap_d8_aether_sandstone_slot0"),
                (0x00F7, 0x0A, 0x00, 0x00, "WallSel_KitRemap_d8_aether_sandstone_slot0"),
                (0x00F7, 0x0A, 0x00, 0x15, "WallSel_KitRemap_d8_aether_sandstone_slot2"),
                (0x00F7, 0x0A, 0x00, 0x11, "WallSel_KitRemap_d8_aether_sandstone_slot2"),
                (0x00F7, 0x0A, 0x00, 0xE8, "WallSel_KitRemap_d8_aether_sandstone_slot2"),
                # Wave 2A: D7 Dread Galleon ($97 bs=$03 + $98 bs=$09 + $99 room 0C0, Bank $71 slice 1)
                (0x00A1, 0x03, 0x00, 0x61, "WallSel_KitRemap_dragon_ship_timber_slot0"),
                (0x00A1, 0x03, 0x00, 0x01, "WallSel_KitRemap_dragon_ship_timber_slot1"),
                (0x00A1, 0x03, 0x00, 0x13, "WallSel_KitRemap_dragon_ship_timber_slot2"),
                (0x00A1, 0x03, 0x00, 0x07, "WallSel_KitRemap_dragon_ship_timber_slot3"),
                (0x00B7, 0x09, 0x00, 0x01, "WallSel_KitRemap_dragon_ship_timber_slot1"),
                (0x00B7, 0x09, 0x00, 0x13, "WallSel_KitRemap_dragon_ship_timber_slot2"),
                (0x00B7, 0x09, 0x00, 0x07, "WallSel_KitRemap_dragon_ship_timber_slot3"),
                (0x00C0, 0x09, 0x00, 0x01, "WallSel_KitRemap_dragon_ship_timber_slot1"),
                (0x00C0, 0x09, 0x00, 0x13, "WallSel_KitRemap_dragon_ship_timber_slot2"),
                (0x00C0, 0x09, 0x00, 0x07, "WallSel_KitRemap_dragon_ship_timber_slot3"),
            ]
            for room, row, world, sheet, want_label in cases:
                f.put(0x001B, 0x01)
                f.put(0x7EF3CA, world)
                f.put(0x00A0, room & 0xFF)
                f.put(0x00A1, (room >> 8) & 0xFF)
                f.put(0x0AA2, row)
                f.put(0x00C8, 0x00); f.put(0x00C9, 0x00); f.put(0x00CA, 0x00)
                _run_call(f, "GfxSheet_GetPtr_BgCA", m8=True, x8=False, x=0x1234, y=sheet)
                got = f.get(0x00C8) | (f.get(0x00C9) << 8) | (f.get(0x00CA) << 16)
                self.assertEqual(got, self.labels[want_label], f"room ${room:03X} sheet ${sheet:02X}")
                self.assertEqual(f.cpu.x, 0x1234)

            # Abyss ($7EF3CA == $40) bypasses Light-World sync remaps ($8B/$8A/$8C)
            for room, row, sheet in ((0x0073, 0x0D, 0x5D), (0x0059, 0x02, 0x06), (0x00E8, 0x06, 0x0B), (0x0001, 0x01, 0x5D)):
                world = 0x00 if room == 0x0001 else 0x40
                f.put(0x001B, 0x01)
                f.put(0x7EF3CA, world)
                f.put(0x00A0, room & 0xFF)
                f.put(0x00A1, (room >> 8) & 0xFF)
                f.put(0x0AA2, row)
                _run_call(f, "GfxSheet_GetPtr_BgCA", m8=True, x8=False, y=sheet)
                got = f.get(0x00C8) | (f.get(0x00C9) << 8) | (f.get(0x00CA) << 16)
                self.assertEqual(got, 0x108000 + sheet * 0x100, f"expected vanilla for room ${room:03X} world ${world:02X}")
        finally:
            f.close()

    def test_load_expanded_pal_table_and_dfr1_door_frame_dispatch(self) -> None:
        f = self._fixture()
        try:
            # 1. Table-driven WallSel_LoadExpandedPal ($8A/$8C/$8D/$8E populate CGRAM buffer, $8B is a no-op)
            f.put(0x0AA8, 0x00)
            f.put(0x0AA9, 0x00)
            f.ram[0x0C342:0x0C400] = b"\x55" * (0x0C400 - 0x0C342)
            _run_call(f, "WallSel_LoadExpandedPal", m8=True, x8=True, y=0x8B)
            self.assertEqual(f.get(0x7EC342), 0x55)

            for style, label in (
                (0x8A, "WallSel_ExpandedPal_d3_kalyxo_throne_059"),
                (0x8C, "WallSel_ExpandedPal_kalyxo_regional_caves"),
                (0x8D, "WallSel_ExpandedPal_kalyxo_regional_caves_p02"),
                (0x8E, "WallSel_ExpandedPal_kalyxo_regional_caves_p0e"),
                (0x9B, "WallSel_ExpandedPal_s3_courage"),
                (0x88, "WallSel_ExpandedPal_d8_spire_marble"),
                (0x86, "WallSel_ExpandedPal_d8_aether_sandstone"),
                (0x97, "WallSel_ExpandedPal_dragon_ship_timber"),
                (0x98, "WallSel_ExpandedPal_dragon_ship_timber_bs09"),
                (0x99, "WallSel_ExpandedPal_dragon_ship_timber_0c0"),
            ):
                f.ram[0x0C342:0x0C400] = b"\x55" * (0x0C400 - 0x0C342)
                _run_call(f, "WallSel_LoadExpandedPal", m8=True, x8=True, y=style)
                pal_pc = _snes_to_pc(self.labels[label])
                want0 = struct.unpack_from("<H", self.rom, pal_pc)[0]
                got0 = f.get(0x7EC342) | (f.get(0x7EC343) << 8)
                self.assertEqual(got0, want0, f"style ${style:02X}")

            # 2. EstateDoor_GetStyle + DFR1 door finish on Wave 1 & Wave 2A styles ($8F, $9B, $88, $86, $97/$98/$99)
            for room, want_style, should_stamp in (
                (0x00BE, 0x0081, True),
                (0x00CB, 0x0082, True),
                (0x0098, 0x0083, True),
                (0x00D8, 0x0084, True),
                (0x004A, 0x008F, True),
                (0x0007, 0x009B, True),
                (0x0090, 0x0088, True),
                (0x00F7, 0x0086, True),
                (0x00A1, 0x0097, True),
                (0x00B7, 0x0098, True),
                (0x00C0, 0x0099, True),
                (0x0073, 0x008B, False),
            ):
                f.put(0x001B, 0x01)
                f.put(0x7EF3CA, 0x00)
                f.put(0x00A0, room & 0xFF)
                f.put(0x00A1, (room >> 8) & 0xFF)
                _run_call(f, "Oracle_EstateDoor_GetStyle", long_return=False, m8=False, x8=False)
                self.assertEqual(f.cpu.a, want_style)

                # Clear tilemap + door frame records, then invoke North passage offset $2716 (+ $18 = $272E)
                f.ram[0x2000:0x3000] = b"\x00" * 0x1000
                # Seed floor sample inside room (North FloorOffset = +$0100 from $0180 + origin -> dummy floor $0042)
                for off in range(0x0180, 0x0600, 2):
                    f.put(0x7E2000 + off, 0x42)
                    f.put(0x7E2001 + off, 0x00)
                f.put(0x7FD900, 0x00); f.put(0x7FD901, 0x00)
                f.put(0x00BF, 0x00); f.put(0x00C0, 0x20); f.put(0x00C1, 0x7E)
                _run_call(f, "Test_CallEstateFinish", long_return=True, m8=False, x8=False, a=0x0000, x=0x272E, y=0x0180)
                cnt = f.get(0x7FD900) | (f.get(0x7FD901) << 8)
                if should_stamp:
                    self.assertEqual(cnt, 0x0100, f"room ${room:03X} should stamp DFR1 frame")
                    first_word = f.get(0x7E2176) | (f.get(0x7E2177) << 8)  # origin $0180 + $FFF6 = $0176
                    label_map = {
                        0x00BE: "Oracle_CaveArt_Passage_N",
                        0x00CB: "Oracle_EstateArt_Passage_N",
                        0x0098: "Oracle_D6TimberArt_Passage_N",
                        0x00D8: "Oracle_D6FacetedArt_Passage_N",
                        0x004A: "Oracle_D1GrottoArt_Passage_N",
                        0x0007: "Oracle_S3CourageArt_Passage_N",
                        0x0090: "Oracle_D8SpireArt_Passage_N",
                        0x00F7: "Oracle_WindTribeArt_Passage_N",
                        0x00A1: "Oracle_DragonShipArt_Passage_N",
                        0x00B7: "Oracle_DragonShipArt_Passage_N",
                        0x00C0: "Oracle_DragonShipArt_Passage_N",
                    }
                    art_tbl = _snes_to_pc(self.labels[label_map[room]])
                    w0 = struct.unpack_from("<H", self.rom, art_tbl)[0]
                    if w0 == 0xFFFF:
                        # $FFFF sentinel samples inside-room background (+FloorOffset -> 0x0042)
                        self.assertEqual(first_word, 0x0042)
                        w1_got = f.get(0x7E2178) | (f.get(0x7E2179) << 8)
                        self.assertEqual(w1_got, struct.unpack_from("<H", self.rom, art_tbl + 2)[0])
                    else:
                        self.assertEqual(first_word, w0)
                else:
                    self.assertEqual(cnt, 0x0000, f"non-DFR1 room ${room:03X} must not stamp door frame")

            # 3. EstateDoor_GrandExit: DFR1 $82/$9B/$88/$86/$97 skips EstateDoor_GrandExitVanilla (rows 0..1 preserved),
            #    while non-DFR1 / Abyss (0x005, 0x073, or 0x0DB @ $40) dispatches to .vanilla ($019DA2).
            for room, world, seed_val, expect_dfr1 in (
                (0x00DB, 0x00, 0x1111, "Oracle_EstateArt_Grandexit_S"),
                (0x0053, 0x00, 0x1111, "Oracle_S3CourageArt_Grandexit_S"),
                (0x0090, 0x00, 0x1111, "Oracle_D8SpireArt_Grandexit_S"),
                (0x00F7, 0x00, 0x1111, "Oracle_WindTribeArt_Grandexit_S"),
                (0x00D6, 0x00, 0x1111, "Oracle_DragonShipArt_Grandexit_S"),
                (0x00DB, 0x40, 0x1111, None),
                (0x0073, 0x00, 0x1111, None),
                (0x0005, 0x00, 0x1111, None),
            ):
                f.ram[0x2000:0x3000] = b"".join(struct.pack("<H", seed_val) for _ in range(0x800))
                f.put(0x7FD900, 0x00); f.put(0x7FD901, 0x00)
                f.put(0x7F5500, 0x00); f.put(0x7F5501, 0x00)
                f.put(0x7F5502, 0x00); f.put(0x7F5503, 0x00)
                f.put(0x00BF, 0x00); f.put(0x00C0, 0x20); f.put(0x00C1, 0x7E)
                f.put(0x0008, 0x00); f.put(0x0009, 0x06)  # $0600 cursor
                f.put(0x001B, 0x01)
                f.put(0x7EF3CA, world)
                f.put(0x00A0, room & 0xFF); f.put(0x00A1, (room >> 8) & 0xFF)
                _run_call(f, "Test_CallGrandExit", long_return=True, m8=False, x8=False)
                vanilla_a = f.get(0x7F5500) | (f.get(0x7F5501) << 8)
                vanilla_y = f.get(0x7F5502) | (f.get(0x7F5503) << 8)
                if expect_dfr1:
                    self.assertEqual((vanilla_a, vanilla_y), (0, 0), f"DFR1 room ${room:03X} ran vanilla GrandExit")
                    # Rows 0..1 ($0600..$0612, $0680..$0692) remain untouched
                    for row_off in (0x0600, 0x0680):
                        for col in range(10):
                            got_top = f.get(0x7E2000 + row_off + col * 2) | (f.get(0x7E2000 + row_off + col * 2 + 1) << 8)
                            self.assertEqual(got_top, seed_val, f"row above Grandexit_S overwritten at {row_off + col * 2:#x}")
                    # Check stamped row: EstateArt stamps at row 2 ($0700), while 4-tile kits with rows 0..1 = $FFFF skip to row 4 ($0800)
                    ge_pc = _snes_to_pc(self.labels[expect_dfr1])
                    first_word = struct.unpack_from("<H", self.rom, ge_pc)[0]
                    if first_word == 0xFFFF:
                        self.assertEqual(f.get(0x7E2700) | (f.get(0x7E2701) << 8), seed_val)
                        self.assertEqual(
                            f.get(0x7E2800) | (f.get(0x7E2801) << 8),
                            struct.unpack_from("<H", self.rom, ge_pc + 20 * 2)[0],
                        )
                    else:
                        self.assertEqual(
                            f.get(0x7E2700) | (f.get(0x7E2701) << 8),
                            first_word,
                        )
                    self.assertEqual(f.get(0x0008) | (f.get(0x0009) << 8), 0x0600)
                else:
                    self.assertEqual((vanilla_a, vanilla_y), (10, 0x2656), f"room ${room:03X} world ${world:02X} skipped .vanilla")
                    self.assertEqual(f.get(0x7FD900) | (f.get(0x7FD901) << 8), 0)
        finally:
            f.close()

    def test_stream_slice_pins_bank71_and_preserves_bank65_split(self) -> None:
        from unittest import mock
        import gen_wall_profiles as gwp

        profiles, _, _, _ = gwp.load_config()
        real_prof = profiles[0]["name"]
        kits = gwp.load_kits()

        # Verify Bank $71 explicit stream_slice=1 skips slice 0 ($719800..$71B600) cleanly
        d7_sheets = [
            {"slot": 3, "remap_from": "0x08", "copy_of": "0x08", "source": "s3.txt", "decoded_sha256": "0" * 64},
            {"slot": 5, "remap_from": "0x24", "copy_of": "0x24", "source": "s5.txt", "decoded_sha256": "0" * 64},
        ]
        d7_kit = {
            "kit": "test_d7_slice1", "profile": real_prof, "verdict": "routed",
            "stream_bank": "0x71", "stream_slice": 1, "sync_style": "0xF1",
            "base_blockset": "0x01", "sheets": d7_sheets,
            "_index": 98, "_row": None, "_cmap": {}, "_types": {},
        }
        # Verify Bank $65 two-slice first-fit packing still works without explicit stream_slice
        c65_sheets = [
            {"slot": 0, "remap_from": "0x61", "copy_of": "0x61", "source": "s0.txt", "decoded_sha256": "0" * 64},
            {"slot": 2, "remap_from": "0x13", "copy_of": "0x13", "source": "s2.txt", "decoded_sha256": "0" * 64},
            {"slot": 6, "remap_from": "0x1B", "copy_of": "0x1B", "source": "s6.txt", "decoded_sha256": "0" * 64},
        ]
        c65_kit = {
            "kit": "test_65_fit", "profile": profiles[1]["name"], "verdict": "routed",
            "stream_bank": "0x65", "sync_style": "0xF2",
            "base_blockset": "0x01", "sheets": c65_sheets,
            "_index": 99, "_row": None, "_cmap": {}, "_types": {},
        }
        bins = {
            gwp.KITS_DIR / f"test_d7_slice1.slot{s['slot']}.lz2": b"\x00" * 150
            for s in d7_sheets
        }
        bins.update({
            gwp.KITS_DIR / f"test_65_fit.slot{s['slot']}.lz2": b"\x00" * 2000
            for s in c65_sheets
        })

        orig_bind = gwp.bind_kits
        with mock.patch.object(gwp, "load_kits", return_value=kits + [d7_kit, c65_kit]), \
             mock.patch.object(gwp, "bind_kits", side_effect=lambda p, kl: orig_bind(p, kl[:-2])):
            asm = gwp.render_kits(bins=bins)

        self.assertNotIn("org $719800", asm)
        self.assertIn("org $71C000", asm)
        self.assertIn('assert pc() <= $71D600, "bank $71 slice 1 kit streams exceeded $71C000-$71D5FF"', asm)
        self.assertIn("org $65A000", asm)
        self.assertIn("org $65F000", asm)


if __name__ == "__main__":
    unittest.main()
