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
    for i in range(0xC0):
        image[_snes_to_pc(0x0E9719) - 0xC0 + i] = 0xAA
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

    import gen_wall_profiles as gwp

    # Private blockset rows ($17..$1C) + private palette offsets asserted by kits.asm
    for r, vb in gwp.PRIVATE_ROWS.items():
        row_pc = _snes_to_pc(gwp.AA2_ROWS + r * 4)
        image[row_pc:row_pc + 4] = bytes(vb)
    for pid, off in gwp.PRIVATE_PALETTES.items():
        struct.pack_into("<H", image, _snes_to_pc(gwp.PAL_INDEX + pid), off)

    image[_snes_to_pc(0x00E093):_snes_to_pc(0x00E096)] = bytes([0x02, 0x03, 0x12])

    for sid in range(0xDF):
        addr = 0x108000 + sid * 0x100
        image[_snes_to_pc(0x00CF80) + sid] = (addr >> 16) & 0xFF
        image[_snes_to_pc(0x00D05F) + sid] = (addr >> 8) & 0xFF
        image[_snes_to_pc(0x00D13E) + sid] = addr & 0xFF

    for idx, off in ((0, 0x0000), (2, 0x00B4), (4, 0x0168), (8, 0x02D0), (10, 0x0384),
                     (12, 0x0438), (14, 0x04EC), (16, 0x05A0), (18, 0x0654), (22, 0x07BC), (24, 0x0870),
                     (26, 0x0924), (28, 0x09D8), (30, 0x0A8C), (34, 0x0BF4), (36, 0x0CA8), (38, 0x0D5C)):
        struct.pack_into("<H", image, _snes_to_pc(0x1BEC4B + idx), off)
    for i in range(90):
        struct.pack_into("<H", image, _snes_to_pc(0x1BE1E0) + i * 2, 0x2100 + i)
        struct.pack_into("<H", image, _snes_to_pc(0x1BDC20) + i * 2, 0x3100 + i)

    profiles, _, room_profile, _ = gwp.load_config()
    pid_of = {p["name"]: p["id"] for p in profiles}
    kits = gwp.load_kits()

    pal_set_for_pid = {
        0x00: 0, 0x08: 1, 0x0E: 2, 0x10: 3, 0x0A: 4, 0x16: 5, 0x1C: 6, 0x02: 7, 0x18: 8,
    }
    for k in kits:
        pal_src = k.get("palette") or k.get("expanded_palette")
        if pal_src is None:
            continue
        cp = gwp.hx(pal_src["copy_of"])
        cp_off = gwp.hx(pal_src["copy_offset"])
        if cp not in pal_set_for_pid:
            pal_set_for_pid[cp] = max(pal_set_for_pid.values()) + 1
        struct.pack_into("<H", image, _snes_to_pc(gwp.PAL_INDEX + cp), cp_off)
        if cp not in (0x08, 0x0E):
            for i in range(90):
                struct.pack_into("<H", image, _snes_to_pc(gwp.PAL_DATA + cp_off) + i * 2, ((cp << 8) & 0x7F00) + i)

    routed_kits = [
        k for k in kits
        if k["_row"] is not None or k.get("palette") or k.get("share_row_kit") or (k.get("sync_style") is not None and k.get("sheets"))
    ]
    room_hdr_reqs: dict[int, tuple[int | None, int | None]] = {}
    for k in routed_kits:
        sk = k.get("_shared_kit")
        base_bs = gwp.hx(k.get("base_blockset") or (sk.get("base_blockset") if sk else None))
        pal_src = k.get("palette") or k.get("expanded_palette")
        base_pal = gwp.hx(pal_src["copy_of"]) if pal_src else None
        if k["_row"] is not None or k.get("sheets"):
            for s in k.get("sheets") or []:
                slot = int(s["slot"])
                cp = gwp.hx(s["copy_of"])
                if slot < 3:
                    image[_snes_to_pc(gwp.MAIN_GROUPS + base_bs * 8 + slot)] = cp
                else:
                    image[_snes_to_pc(gwp.AA2_ROWS + base_bs * 4 + (slot - 3))] = cp
        pid = pid_of[k["profile"]]
        req_bs = base_bs if (k["_row"] is not None or sk is not None or k.get("sheets")) else None
        for r in range(gwp.ROOM_COUNT):
            if room_profile[r] == pid:
                room_hdr_reqs[r] = (req_bs, base_pal)

    for pid, ps in pal_set_for_pid.items():
        image[_snes_to_pc(0x0ED460) + ps * 4] = pid

    for r in range(gwp.ROOM_COUNT):
        hdr_off = 0x8400 + r * 4
        if r >= gwp.OOSR2_ROOM_BASE:
            struct.pack_into("<H", image, _snes_to_pc(0x22FE00) + (r - gwp.OOSR2_ROOM_BASE) * 2, hdr_off)
        else:
            struct.pack_into("<H", image, _snes_to_pc(0x228000) + r * 2, hdr_off)
        req_bs, req_pal = room_hdr_reqs.get(r, (None, None))
        blk = req_bs if req_bs is not None else 0x01
        ps = pal_set_for_pid[req_pal] if req_pal is not None else pal_set_for_pid[0x02]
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
        "SourceGlobalSheet_E6_w3 = $44A000\n"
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
                # D3 Kalyxo Castle Main ($92), Entrance/Halls ($93), Royal Throne ($8A: Slot 0/1/2 + Bank $64 Slot 3/5/6)
                (0x0029, 0x02, 0x00, 0x00, "WallSel_KitRemap_d3_kalyxo_main_slot0"),
                (0x0029, 0x02, 0x00, 0x01, "WallSel_KitRemap_d3_kalyxo_main_slot1"),
                (0x0029, 0x02, 0x00, 0x10, "WallSel_KitRemap_d3_kalyxo_main_slot2"),
                (0x0001, 0x00, 0x00, 0x00, "WallSel_KitRemap_d3_kalyxo_main_slot0"),
                (0x0001, 0x00, 0x00, 0x10, "WallSel_KitRemap_d3_kalyxo_main_slot2"),
                (0x0059, 0x02, 0x00, 0x00, "WallSel_KitRemap_d3_kalyxo_main_slot0"),
                (0x0059, 0x02, 0x00, 0x01, "WallSel_KitRemap_d3_kalyxo_main_slot1"),
                (0x0059, 0x02, 0x00, 0x10, "WallSel_KitRemap_d3_kalyxo_main_slot2"),
                (0x0059, 0x02, 0x00, 0x06, "WallSel_KitRemap_d3_kalyxo_throne_059_slot3"),
                (0x0059, 0x02, 0x00, 0x1F, "WallSel_KitRemap_d3_kalyxo_throne_059_slot5"),
                (0x0059, 0x02, 0x00, 0x18, "WallSel_KitRemap_d3_kalyxo_throne_059_slot6"),
                # D3 Prison ($94), Prison 4F ($91), Sewer ($95), Barracks 072 ($96)
                (0x0054, 0x01, 0x00, 0x0A, "WallSel_KitRemap_d3_kalyxo_prison_slot0"),
                (0x0054, 0x01, 0x00, 0x01, "WallSel_KitRemap_d3_kalyxo_prison_slot1"),
                (0x0054, 0x01, 0x00, 0x08, "WallSel_KitRemap_d3_kalyxo_prison_slot3"),
                (0x0064, 0x01, 0x00, 0x0A, "WallSel_KitRemap_d3_kalyxo_prison_slot0"),
                (0x0064, 0x01, 0x00, 0x08, "WallSel_KitRemap_d3_kalyxo_prison_slot3"),
                (0x0071, 0x03, 0x00, 0x01, "WallSel_KitRemap_d3_kalyxo_prison_slot1"),
                (0x0071, 0x03, 0x00, 0x07, "WallSel_KitRemap_d3_kalyxo_sewer_slot3"),
                (0x0072, 0x03, 0x00, 0x07, "WallSel_KitRemap_d3_kalyxo_sewer_slot3"),
                # S1 Shrine of Wisdom ($9A) & S2 Shrine of Power ($8B: Bank $72 wall/door slots + $5D lava)
                (0x007A, 0x08, 0x00, 0x01, "WallSel_KitRemap_s1_shrine_wisdom_slot1"),
                (0x007A, 0x08, 0x00, 0x62, "WallSel_KitRemap_s1_shrine_wisdom_slot3"),
                (0x007A, 0x08, 0x00, 0x26, "WallSel_KitRemap_s1_shrine_wisdom_slot5"),
                (0x007A, 0x08, 0x00, 0x1B, "WallSel_KitRemap_s1_shrine_wisdom_slot6"),
                (0x0073, 0x0D, 0x00, 0x03, "WallSel_KitRemap_shrine_power_lava_slot1"),
                (0x0073, 0x0D, 0x00, 0x0B, "WallSel_KitRemap_shrine_power_lava_slot3"),
                (0x0073, 0x0D, 0x00, 0x29, "WallSel_KitRemap_shrine_power_lava_slot5"),
                (0x0073, 0x0D, 0x00, 0x5D, "WallSel_SyncStream_shrine_power_lava_5d"),
                (0x0086, 0x0D, 0x00, 0x5D, "WallSel_SyncStream_shrine_power_lava_5d"),
                # Kalyxo Regional Caves ($8C/$8D/$8E, Bank $64 shared Slot 1/3 streams)
                (0x00E8, 0x06, 0x00, 0x03, "WallSel_KitRemap_kalyxo_regional_caves_slot1"),
                (0x00E8, 0x06, 0x00, 0x0B, "WallSel_KitRemap_kalyxo_regional_caves_slot3"),
                (0x00E6, 0x06, 0x00, 0x03, "WallSel_KitRemap_kalyxo_regional_caves_slot1"),
                (0x00E6, 0x06, 0x00, 0x0B, "WallSel_KitRemap_kalyxo_regional_caves_slot3"),
                (0x00E3, 0x06, 0x00, 0x03, "WallSel_KitRemap_kalyxo_regional_caves_slot1"),
                (0x00E3, 0x06, 0x00, 0x0B, "WallSel_KitRemap_kalyxo_regional_caves_slot3"),
                # HoS Timber A ($87, Bank $45 sync_style-only Slot 0/1/2 streams)
                (0x0012, 0x03, 0x00, 0x61, "WallSel_KitRemap_hos_timber_a_slot0"),
                (0x0012, 0x03, 0x00, 0x01, "WallSel_KitRemap_hos_timber_a_slot1"),
                (0x0012, 0x03, 0x00, 0x13, "WallSel_KitRemap_hos_timber_a_slot2"),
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
                # D2 Tail Palace ($90, Bank $60 Slot 0/1/2/3/5 streams)
                (0x005F, 0x05, 0x00, 0x61, "WallSel_KitRemap_d2_tail_palace_slot0"),
                (0x005F, 0x05, 0x00, 0x01, "WallSel_KitRemap_d2_tail_palace_slot1"),
                (0x005F, 0x05, 0x00, 0x10, "WallSel_KitRemap_d2_tail_palace_slot2"),
                (0x005F, 0x05, 0x00, 0x09, "WallSel_KitRemap_d2_tail_palace_slot3"),
                (0x005F, 0x05, 0x00, 0x20, "WallSel_KitRemap_d2_tail_palace_slot5"),
                # D4 Zora Temple ($85, Bank $6F Slot 0/1/2/3/5 streams)
                (0x0028, 0x01, 0x00, 0x0A, "WallSel_KitRemap_zora_dark_v10_slot0"),
                (0x0028, 0x01, 0x00, 0x01, "WallSel_KitRemap_zora_dark_v10_slot1"),
                (0x0028, 0x01, 0x00, 0x15, "WallSel_KitRemap_zora_dark_v10_slot2"),
                (0x0028, 0x01, 0x00, 0x08, "WallSel_KitRemap_zora_dark_v10_slot3"),
                (0x0028, 0x01, 0x00, 0x22, "WallSel_KitRemap_zora_dark_v10_slot5"),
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

            # Abyss ($7EF3CA == $40) bypasses Light-World sync remaps ($8B/$8A/$8C); S2 ships no
            # Slot 2 copy (its $12 sheet is unchanged so the native fancy exit $088/$089 stays vanilla).
            for room, row, sheet, world in (
                (0x0073, 0x0D, 0x5D, 0x40), (0x0059, 0x02, 0x06, 0x40), (0x00E8, 0x06, 0x0B, 0x40),
                (0x0001, 0x01, 0x5D, 0x00), (0x0073, 0x0D, 0x12, 0x00),
            ):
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
            # 1. Table-driven WallSel_LoadExpandedPal ($8A/$8B/$8C/$8D/$8E/$91..$96/$9A populate CGRAM buffer; unmapped style is a no-op)
            f.put(0x0AA8, 0x00)
            f.put(0x0AA9, 0x00)
            f.ram[0x0C342:0x0C400] = b"\x55" * (0x0C400 - 0x0C342)
            _run_call(f, "WallSel_LoadExpandedPal", m8=True, x8=True, y=0xFF)
            self.assertEqual(f.get(0x7EC342), 0x55)

            for style, label in (
                (0x8A, "WallSel_ExpandedPal_d3_kalyxo_throne_059"),
                (0x8B, "WallSel_ExpandedPal_shrine_power_lava"),
                (0x8C, "WallSel_ExpandedPal_kalyxo_regional_caves"),
                (0x8D, "WallSel_ExpandedPal_kalyxo_regional_caves_p02"),
                (0x8E, "WallSel_ExpandedPal_kalyxo_regional_caves_p0e"),
                (0x9B, "WallSel_ExpandedPal_s3_courage"),
                (0x88, "WallSel_ExpandedPal_d8_spire_marble"),
                (0x86, "WallSel_ExpandedPal_d8_aether_sandstone"),
                (0x97, "WallSel_ExpandedPal_dragon_ship_timber"),
                (0x98, "WallSel_ExpandedPal_dragon_ship_timber_bs09"),
                (0x99, "WallSel_ExpandedPal_dragon_ship_timber_0c0"),
                (0x91, "WallSel_ExpandedPal_d3_kalyxo_prison_4f"),
                (0x92, "WallSel_ExpandedPal_d3_kalyxo_main"),
                (0x93, "WallSel_ExpandedPal_d3_kalyxo_castle"),
                (0x94, "WallSel_ExpandedPal_d3_kalyxo_prison"),
                (0x95, "WallSel_ExpandedPal_d3_kalyxo_sewer"),
                (0x96, "WallSel_ExpandedPal_d3_kalyxo_sewer_072"),
                (0x9A, "WallSel_ExpandedPal_s1_shrine_wisdom"),
            ):
                f.ram[0x0C342:0x0C400] = b"\x55" * (0x0C400 - 0x0C342)
                _run_call(f, "WallSel_LoadExpandedPal", m8=True, x8=True, y=style)
                pal_pc = _snes_to_pc(self.labels[label])
                want0 = struct.unpack_from("<H", self.rom, pal_pc)[0]
                got0 = f.get(0x7EC342) | (f.get(0x7EC343) << 8)
                self.assertEqual(got0, want0, f"style ${style:02X}")

            # 2. EstateDoor_GetStyle + DFR1 door finish on Wave 1 + Wave 2A + Wave 2B + $0005 non-DFR1 control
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
                (0x0028, 0x0085, True),
                (0x005F, 0x0090, True),
                (0x0029, 0x0092, True),
                (0x0001, 0x0093, True),
                (0x0059, 0x008A, True),
                (0x0054, 0x0094, True),
                (0x0064, 0x0091, True),
                (0x0071, 0x0095, True),
                (0x0072, 0x0096, True),
                (0x007A, 0x009A, True),
                (0x0073, 0x008B, True),
                (0x0005, 0x0000, False),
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
                    crown_word = f.get(0x7E217A) | (f.get(0x7E217B) << 8)  # col 2 arch crown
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
                        0x0028: "Oracle_D4ZoraArt_Passage_N",
                        0x005F: "Oracle_D2TailArt_Passage_N",
                        0x0029: "Oracle_D3CastleArt_Passage_N",
                        0x0001: "Oracle_D3CastleArt_Passage_N",
                        0x0059: "Oracle_D3ThroneArt_Passage_N",
                        0x0054: "Oracle_D3DungeonArt_Passage_N",
                        0x0064: "Oracle_D3Prison4FArt_Passage_N",
                        0x0071: "Oracle_D3DungeonArt_Passage_N",
                        0x0072: "Oracle_D3DungeonArt_Passage_N",
                        0x007A: "Oracle_S1WisdomArt_Passage_N",
                        0x0073: "Oracle_S2PowerArt_Passage_N",
                    }
                    art_tbl = _snes_to_pc(self.labels[label_map[room]])
                    art_w0, art_w1, art_w2 = struct.unpack_from("<HHH", self.rom, art_tbl)
                    if art_w0 == 0xFFFF:
                        self.assertEqual(first_word, 0x0042, f"room ${room:03X} $FFFF corner should preserve coping")
                        w1_got = f.get(0x7E2178) | (f.get(0x7E2179) << 8)
                        self.assertEqual(w1_got, art_w1)
                    else:
                        self.assertEqual(first_word, art_w0)
                    self.assertEqual(crown_word, art_w2)
                else:
                    self.assertEqual(cnt, 0x0000, f"non-DFR1 room ${room:03X} must not stamp door frame")

            # 3. EstateDoor_GrandExit: DFR1 skips EstateDoor_GrandExitVanilla (rows 0..1 preserved),
            #    while non-DFR1 / Abyss (0x005, or 0x073/0x0DB @ $40) dispatches to .vanilla ($019DA2).
            ge_label_map = {
                0x00DB: "Oracle_EstateArt_Grandexit_S",
                0x0053: "Oracle_S3CourageArt_Grandexit_S",
                0x0090: "Oracle_D8SpireArt_Grandexit_S",
                0x00F7: "Oracle_WindTribeArt_Grandexit_S",
                0x00D6: "Oracle_DragonShipArt_Grandexit_S",
                0x005F: "Oracle_D2TailArt_Grandexit_S",
                0x0028: "Oracle_D4ZoraArt_Grandexit_S",
                0x0056: "Oracle_D3CastleArt_Grandexit_S",
            }
            for room, world, seed_val, expect_dfr1 in (
                (0x00DB, 0x00, 0x1111, True),
                (0x0053, 0x00, 0x1111, True),
                (0x0090, 0x00, 0x1111, True),
                (0x00F7, 0x00, 0x1111, True),
                (0x00D6, 0x00, 0x1111, True),
                (0x005F, 0x00, 0x1111, True),
                (0x0028, 0x00, 0x1111, True),
                (0x0056, 0x00, 0x1111, True),
                # S1/S2/Throne keep master's native fancy exit (no DFR1 Grandexit_S).
                (0x00CA, 0x00, 0x1111, False),
                (0x0083, 0x00, 0x1111, False),
                (0x0059, 0x00, 0x1111, False),
                (0x00DB, 0x40, 0x1111, False),
                (0x0083, 0x40, 0x1111, False),
                (0x0005, 0x00, 0x1111, False),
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
                    # Row 2 ($0700) begins Grandexit_S ($FFFF cells preserve room floor seed_val)
                    ge_pc = _snes_to_pc(self.labels[ge_label_map[room]])
                    for col in range(10):
                        raw_w = struct.unpack_from("<H", self.rom, ge_pc + col * 2)[0]
                        self.assertEqual(
                            f.get(0x7E2700 + col * 2) | (f.get(0x7E2701 + col * 2) << 8),
                            seed_val if raw_w == 0xFFFF else raw_w,
                        )
                    if struct.unpack_from("<H", self.rom, ge_pc)[0] == 0xFFFF:
                        self.assertEqual(
                            f.get(0x7E2800) | (f.get(0x7E2801) << 8),
                            struct.unpack_from("<H", self.rom, ge_pc + 20 * 2)[0],
                        )
                    self.assertEqual(f.get(0x0008) | (f.get(0x0009) << 8), 0x0600)
                else:
                    self.assertEqual((vanilla_a, vanilla_y), (10, 0x2656), f"room ${room:03X} world ${world:02X} skipped .vanilla")
                    self.assertEqual(f.get(0x7FD900) | (f.get(0x7FD901) << 8), 0)
        finally:
            f.close()

    def test_triforce_sanctuary_dual_world_bypass(self) -> None:
        import json

        words_doc = json.loads(
            (ROOT / "Dungeons" / "Data" / "wall_profiles" / "triforce_sanctuary.words.json").read_text(encoding="utf-8")
        )
        want_wall_n = [int(w.lstrip("$"), 16) for w in words_doc["classes"]["001"]]
        f = self._fixture()
        try:
            f.put(0x001B, 0x01)
            f.put(0x000D, 0x00); f.put(0x000E, 0x08); f.put(0x000F, 0x7E)
            f.put(0x7E0802, 0x13)  # room header blockset $13

            for room in (0x0000, 0x0010):
                f.put(0x00A0, room & 0xFF)
                f.put(0x00A1, (room >> 8) & 0xFF)

                # Light World ($7EF3CA == $00): resolves triforce_sanctuary ($A5)
                f.put(0x7EF3CA, 0x00)
                f.put(0x0AA2, 0x00)
                f.put(0x0AB6, 0x20)
                _run_call(f, "Oracle_WallSel_HeaderGfx", long_return=True, m8=True, x8=False, y=1)
                self.assertEqual(f.get(0x7E0AA2), 0x13)
                self.assertEqual(f.get(0x7E0AB6), 0x20)

                base = WALLSEL_BUFFER - 0x7E0000
                f.ram[base:base + 32] = b"\x00" * 32
                _run_call(f, "Oracle_WallSel_Sub1", long_return=True, m8=False, x8=False, x=0x001 * 2)
                self.assertEqual(f.cpu.a, 0x8357, f"LW room ${room:03X} did not redirect to WallSel_Buffer")
                got_words = [f.ram[base + 2 * i] | (f.ram[base + 2 * i + 1] << 8) for i in range(len(want_wall_n))]
                self.assertEqual(got_words, want_wall_n)

                f.put(0x00C8, 0x00); f.put(0x00C9, 0x00); f.put(0x00CA, 0x00)
                _run_call(f, "GfxSheet_GetPtr_BgCA", long_return=True, m8=True, x8=False, y=0x10)
                got_ptr = f.get(0x00C8) | (f.get(0x00C9) << 8) | (f.get(0x00CA) << 16)
                self.assertEqual(got_ptr, self.labels["WallSel_KitRemap_triforce_sanctuary_slot2"])

                f.put(0x7EFE80, 0x55); f.put(0x7EFEB8, 0x55)
                _run_call(f, "Oracle_WallSel_LoadTileAttr", long_return=True, m8=True, x8=True)
                self.assertEqual(f.get(0x7EFE80), 0x01)
                self.assertEqual(f.get(0x7EFEB8), 0x01)

                _run_call(f, "Oracle_EstateDoor_GetStyle", long_return=False, m8=False, x8=False)
                self.assertEqual(f.cpu.a, 0x00A5)

                # Eon Abyss ($7EF3CA == $40): bypasses triforce_sanctuary to vanilla/Abyss finale
                f.put(0x7EF3CA, 0x40)
                f.put(0x0AA2, 0x00)
                f.put(0x0AB6, 0x20)
                _run_call(f, "Oracle_WallSel_HeaderGfx", long_return=True, m8=True, x8=False, y=1)
                self.assertEqual(f.get(0x7E0AA2), 0x13)
                self.assertEqual(f.get(0x7E0AB6), 0x20)

                _run_call(f, "Oracle_WallSel_Sub1", long_return=True, m8=False, x8=False, x=0x001 * 2)
                self.assertEqual(f.cpu.a, 0x1002, f"Abyss room ${room:03X} did not bypass WallSel")

                # In Eon Abyss ($7EF3CA == $40), AbyssGbc_RemapBg owns $000/$010 -> Bank $5A,
                # and WallSel_RemapBg ($A5) skips without overwriting Abyss or vanilla pointers.
                _run_call(f, "GfxSheet_GetPtr_BgCA", long_return=True, m8=True, x8=False, y=0x10)
                got_ptr = f.get(0x00C8) | (f.get(0x00C9) << 8) | (f.get(0x00CA) << 16)
                self.assertEqual(got_ptr >> 16, 0x5A, f"Abyss $010/$000 should use AbyssGbc Bank $5A, got {got_ptr:#x}")
                self.assertNotEqual(got_ptr, self.labels["WallSel_KitRemap_triforce_sanctuary_slot2"])

                f.put(0x00C8, 0x00); f.put(0x00C9, 0x90); f.put(0x00CA, 0x10)
                _run_call(f, "WallSel_RemapBg", long_return=True, m8=True, x8=False, x=0x10)
                preserved = f.get(0x00C8) | (f.get(0x00C9) << 8) | (f.get(0x00CA) << 16)
                self.assertEqual(preserved, 0x109000)

                f.put(0x7EFE80, 0x55); f.put(0x7EFEB8, 0x55)
                _run_call(f, "Oracle_WallSel_LoadTileAttr", long_return=True, m8=True, x8=True)
                self.assertEqual(f.get(0x7EFE80), 0xAA)
                self.assertEqual(f.get(0x7EFEB8), 0xAA)

                _run_call(f, "Oracle_EstateDoor_GetStyle", long_return=False, m8=False, x8=False)
                self.assertEqual(f.cpu.a, 0x0000)

            # Expanded palette sync_style=$A5 writes Row 2 & Row 4 royal stone words
            pal_base = 0x0C342
            f.ram[pal_base:0x0C400] = b"\x55" * (0x0C400 - pal_base)
            _run_call(f, "WallSel_LoadExpandedPal", long_return=True, m8=True, x8=True, y=0xA5)
            ep_pc = _snes_to_pc(self.labels["WallSel_ExpandedPal_triforce_sanctuary"])
            want_word8 = struct.unpack_from("<H", self.rom, ep_pc + 8 * 2)[0]
            got_word8 = f.get(0x7EC342 + 8 * 2) | (f.get(0x7EC342 + 8 * 2 + 1) << 8)
            self.assertEqual(got_word8, want_word8)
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
        # Shrink real Bank $65 stream payloads in this synthetic slice-packing unit test
        bins.update({
            gwp.KITS_DIR / f"{k['kit']}.slot{s['slot']}.lz2": b""
            for k in kits
            if k.get("stream_bank") == "0x65"
            for s in (k.get("sheets") or [])
        })

        orig_bind = gwp.bind_kits
        with mock.patch.object(gwp, "load_kits", return_value=kits + [d7_kit, c65_kit]), \
             mock.patch.object(gwp, "bind_kits", side_effect=lambda p, kl: orig_bind(p, kl[:-2])):
            asm = gwp.render_kits(bins=bins)

        self.assertIn("org $71C000", asm)
        before_slice1, after_slice1 = asm.split("org $71C000", 1)
        self.assertNotIn("WallSel_KitRemap_test_d7_slice1_slot3:", before_slice1)
        self.assertNotIn("WallSel_KitRemap_test_d7_slice1_slot5:", before_slice1)
        self.assertIn("WallSel_KitRemap_test_d7_slice1_slot3:", after_slice1)
        self.assertIn("WallSel_KitRemap_test_d7_slice1_slot5:", after_slice1)
        self.assertIn('assert pc() <= $71D600, "bank $71 slice 1 kit streams exceeded $71C000-$71D5FF"', asm)
        self.assertIn("org $65A000", asm)
        self.assertIn("org $65F000", asm)


if __name__ == "__main__":
    unittest.main()
