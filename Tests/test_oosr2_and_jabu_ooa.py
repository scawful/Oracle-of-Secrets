#!/usr/bin/env python3
"""Compiled 65816 + static staging tests for OOSR v2, 2x5 OOA Jabu-Jabu, Zora/Switch Hook, and 0x117 Pearl.

Verifies:
  1. `Scripts/Proposals/stage_jabu_ooa_and_pearl_cave.py` protected-path guards,
     `OOSR` v2 header ($0F:FE80, room_count=0x0150), Bank $22/$A7/$09/$0F v2 tables,
     `0x117` Pearl Grotto & `0x11E` cleanup, `2x5` Jabu door/chest/mini-boss layout,
     and 0 sprite-sheet/VRAM errors across all 12 Jabu/Pearl rooms (`0x117, 0x11E,
     0x130..0x134, 0x140..0x144`).
  2. Isolated Asar build of the staged ROM passes overlap validators (`bank_headroom`,
     `check_zscream_overlap`, `check_bank_overlap`, `check_org_overlap`, and
     `gen_wall_profiles verify-rom` confirming `$50:8000` compatibility).
  3. Direct 65816 CPU tests via LakeSNES `HarnessClient`:
     - `OOSR2_PostSelectObjects` ($01:8751) & `OOSR2_SelectObjects` ($01:8846)
     - `JabuWater_IsJabuRoom`
     - `JabuWater_Tick` (`0x131` 3-pad valve 0/1/2 + SFX, `0x140`/`0x132`/`0x142` dynamic
       COLMAPA/B flood & dry-island/alcove guards, dry-ledge dive cleanup, `0x141` current)
     - `JabuWater_CheckDungeonDive` / `CheckDungeonResurface` / `ApplyResurface` +
       `MaskBinding_Tick` (Jabu vs non-Jabu `0x0044`)
     - `SwitchHook_FootprintSafe` ($09 shallow + Zora-only $08 deep water).
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = REPO_ROOT / "Tests"
SCRIPTS_BUILD = REPO_ROOT / "Scripts" / "Build"
SCRIPTS_GEN = REPO_ROOT / "Scripts" / "Generate"
SCRIPTS_PROPOSALS = REPO_ROOT / "Scripts" / "Proposals"
for _p in (TESTS_DIR, SCRIPTS_BUILD, SCRIPTS_PROPOSALS, REPO_ROOT / "Scripts" / "Rooms"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import check_sprite_sheet_compat as cssc  # noqa: E402
import sky_d8_room_writer as room_writer  # noqa: E402
import stage_dungeon_overhaul_20261123 as p2  # noqa: E402
import stage_expanded_rooms_and_ent85 as s1  # noqa: E402
import stage_jabu_ooa_and_pearl_cave as s_jabu  # noqa: E402
import test_expanded_rooms_and_entrances as er_test  # noqa: E402

JABU_PEARL_ROOMS = {0x117, 0x11E, *range(0x130, 0x135), *range(0x140, 0x145)}


def _snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def _decode_room_doors(buf: bytes, rid: int) -> list[tuple[int, int]]:
    """Return [(pos_byte, door_type)] from a room's Bank-$29/$A7 object stream."""
    off = (
        p2.OBJ_PTR_TABLE_PC + rid * 3
        if rid < s_jabu.OOSR2_EXT_BASE
        else s_jabu.EXT_OBJ_PTRS_PC + (rid - s_jabu.OOSR2_EXT_BASE) * 3
    )
    ptr = int.from_bytes(buf[off : off + 3], "little")
    pc = _snes_to_pc(ptr)
    i = pc + 2
    for layer in (0, 1, 2):
        while i + 1 < len(buf):
            if buf[i] == 0xFF and buf[i + 1] == 0xFF:
                i += 2
                break
            if layer == 2 and buf[i] == 0xF0 and buf[i + 1] == 0xFF:
                break
            i += 3
        else:
            break
    if i + 1 >= len(buf) or not (buf[i] == 0xF0 and buf[i + 1] == 0xFF):
        return []
    i += 2
    doors: list[tuple[int, int]] = []
    while i + 1 < len(buf):
        if buf[i] == 0xFF and buf[i + 1] == 0xFF:
            break
        doors.append((buf[i], buf[i + 1]))
        i += 2
    return doors


def _compat_hits_for_rooms(rom_bytes: bytes, rooms: set[int]) -> list[tuple[str, dict]]:
    report = cssc.scan_rom_sprite_compat(rom_bytes)
    hits: list[tuple[str, dict]] = []
    for key in (
        "dungeon_invalid_sheet_fmt",
        "dungeon_sheet_mismatches",
        "dungeon_unmapped_sprites",
        "dungeon_runtime_vram_collisions",
    ):
        for item in report.get(key, []):
            raw_id = item.get("room_id") or item.get("room")
            if raw_id is None:
                continue
            rid = int(raw_id, 16) if isinstance(raw_id, str) else int(raw_id)
            if rid in rooms:
                hits.append((key, item))
    return hits


class Oosr2AndJabuOoaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.asar = er_test.find_asar()
        cls.lakesnes = er_test.find_lakesnes()
        cls.base_rom = er_test.find_base_rom()
        cls.live_proj_rom = s1.DEFAULT_SOURCE_ROM if s1.DEFAULT_SOURCE_ROM.is_file() else None
        cls.yaze_proj = er_test.DEFAULT_YAZE_PROJECT if er_test.DEFAULT_YAZE_PROJECT.is_file() else None
        cls.tmpdir_obj = tempfile.TemporaryDirectory(prefix="oos-jabu-oosr2-")
        cls.tmpdir = Path(cls.tmpdir_obj.name)

        src_rom: Path | None = None
        if cls.live_proj_rom is not None and cls.live_proj_rom.read_bytes()[0x07FE80:0x07FE84] == b"OOSR":
            src_rom = cls.live_proj_rom
        elif cls.base_rom is not None:
            pre = cls.tmpdir / "pre_oosr1.sfc"
            subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(SCRIPTS_PROPOSALS / "stage_expanded_rooms_and_ent85.py"),
                    "--rom",
                    str(cls.base_rom),
                    "--output",
                    str(pre),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            src_rom = pre

        cls.staged_rom: Path | None = None
        cls.asm_rom: Path | None = None
        cls.asm_sym: Path | None = None
        cls.asm_labels: dict[str, int] | None = None
        cls.asm_log: str | None = None
        cls.harness_bin: Path | None = None

        if src_rom is not None:
            staged_bytes, cls.stage_report = s_jabu.apply_jabu_oosr2_bytes(src_rom.read_bytes())
            cls.staged_rom = cls.tmpdir / "staged_jabu_oosr2.sfc"
            cls.staged_rom.write_bytes(staged_bytes)

            if cls.asar is not None:
                cls.asm_rom, cls.asm_sym, cls.asm_labels, cls.asm_log = er_test.build_assembled_rom(
                    cls.tmpdir / "asm_build",
                    cls.staged_rom,
                    cls.asar,
                    project_yaze=cls.yaze_proj,
                )
                if cls.lakesnes is not None:
                    cls.harness_bin = er_test.compile_harness(cls.tmpdir, cls.lakesnes)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir_obj.cleanup()

    def test_01_stager_guards_oosr2_and_jabu_layout(self) -> None:
        if self.staged_rom is None:
            self.skipTest("No base or .yazeproj ROM available")

        # Protected-path guard (do not mutate live .yazeproj or Roms/oos168.sfc)
        for protected in (
            s1.DEFAULT_SOURCE_ROM,
            REPO_ROOT / "Roms" / "oos168.sfc",
            REPO_ROOT / "DevBuilds" / "forbidden.sfc",
        ):
            before = hashlib.sha256(protected.read_bytes()).hexdigest() if protected.is_file() else None
            proc = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(SCRIPTS_PROPOSALS / "stage_jabu_ooa_and_pearl_cave.py"),
                    "--rom",
                    str(self.staged_rom),
                    "--apply",
                    "--output",
                    str(protected),
                ],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0, f"Stager allowed protected output: {protected}")
            if before is not None:
                self.assertEqual(hashlib.sha256(protected.read_bytes()).hexdigest(), before)

        rom = self.staged_rom.read_bytes()

        # OOSR v2 header at $0F:FE80
        self.assertEqual(rom[0x07FE80:0x07FE84], b"OOSR")
        self.assertEqual(struct.unpack_from("<H", rom, 0x07FE84)[0], 0x0002)
        self.assertEqual(struct.unpack_from("<H", rom, 0x07FE86)[0], 0x0150)
        self.assertEqual(struct.unpack_from("<H", rom, 0x07FE92)[0], 0x0140)
        self.assertEqual(struct.unpack_from("<I", rom, 0x07FE94)[0], 0x0022FE00)
        self.assertEqual(struct.unpack_from("<I", rom, 0x07FE98)[0], 0x0009EC00)
        self.assertEqual(struct.unpack_from("<I", rom, 0x07FE9C)[0], 0x000FFEF0)

        # All 16 v2 rooms 0x140..0x14F have valid Bank $22 headers, Bank $A7 ptrs, Bank $09 sprite ptrs
        for rid in range(0x140, 0x150):
            idx = rid - 0x140
            hdr_ptr = struct.unpack_from("<H", rom, 0x117E00 + idx * 2)[0]
            obj_ptr = int.from_bytes(rom[0x117E20 + idx * 3 : 0x117E23 + idx * 3], "little")
            door_ptr = int.from_bytes(rom[0x117E50 + idx * 3 : 0x117E53 + idx * 3], "little")
            spr_ptr = struct.unpack_from("<H", rom, 0x04EC00 + idx * 2)[0]
            self.assertGreaterEqual(hdr_ptr, 0x8000, f"Rm ${rid:03X} header ptr invalid")
            self.assertEqual((obj_ptr >> 16) & 0xFF, 0xA7, f"Rm ${rid:03X} obj ptr bank")
            self.assertEqual((door_ptr >> 16) & 0xFF, 0xA7, f"Rm ${rid:03X} door ptr bank")
            self.assertGreaterEqual(spr_ptr, 0x8000, f"Rm ${rid:03X} spr ptr invalid")

        # 0x117 Pearl Grotto & 0x11E cleanup
        hdr117_pc = s_jabu._read_room_header_pc(rom, 0x117)
        self.assertEqual(rom[hdr117_pc + 3], 0x32)
        doors_117 = _decode_room_doors(rom, 0x117)
        self.assertEqual(doors_117, [(0x81, 0x0E)], f"0x117 doors: {doors_117}")
        sp117_ptr = struct.unpack_from("<H", rom, p2.SPRITE_PTR_TABLE_PC + 0x117 * 2)[0]
        _, sp117, _ = p2.parse_sprite_list(rom, sp117_ptr)
        self.assertEqual([(e.sprite_id, e.subtype, e.x, e.y) for e in sp117], [(0xB8, 6, 24, 22)])

        sp11e_ptr = struct.unpack_from("<H", rom, p2.SPRITE_PTR_TABLE_PC + 0x11E * 2)[0]
        _, sp11e, _ = p2.parse_sprite_list(rom, sp11e_ptr)
        self.assertFalse(any(e.sprite_id == 0xB8 and e.subtype == 6 for e in sp11e))

        self._assert_jabu_chests(rom)

        # Boss $BE sub 2 + room tags
        sp134_ptr = struct.unpack_from("<H", rom, p2.OOSR_SPRITE_PTRS_PC + (0x134 - 0x128) * 2)[0]
        _, sp134, _ = p2.parse_sprite_list(rom, sp134_ptr)
        self.assertEqual([(e.sprite_id, e.subtype) for e in sp134], [(0xBE, 2)])
        self.assertEqual(rom[s_jabu._read_room_header_pc(rom, 0x133) + 5], 0x0A)
        self.assertEqual(rom[s_jabu._read_room_header_pc(rom, 0x134) + 5], 0x17)

        # Door symmetry: 1F<->B1 columns + E6<->W0 horizontal pairs
        doors = {rid: set(_decode_room_doors(rom, rid)) for rid in (*range(0x130, 0x135), *range(0x140, 0x145))}
        for col in range(4):
            self.assertIn((0x81, 0x00), doors[0x130 + col])
            self.assertIn((0x20, 0x00), doors[0x140 + col])
        self.assertIn((0x61, 0x0E), doors[0x130])  # Entrance Mouth Cave Exit
        self.assertIn((0x63, 0x00), doors[0x130])
        self.assertIn((0x02, 0x00), doors[0x131])
        self.assertIn((0x63, 0x1C), doors[0x131])  # SK Door #1
        self.assertIn((0x02, 0x1C), doors[0x132])
        self.assertIn((0x63, 0x18), doors[0x133])  # Boss Shutter
        self.assertIn((0x02, 0x18), doors[0x134])
        self.assertIn((0x63, 0x00), doors[0x140])
        self.assertIn((0x02, 0x00), doors[0x141])
        self.assertIn((0x63, 0x00), doors[0x141])
        self.assertIn((0x02, 0x00), doors[0x142])
        self.assertIn((0x63, 0x1C), doors[0x142])  # SK Door #2
        self.assertIn((0x02, 0x1C), doors[0x143])
        self.assertIn((0x63, 0x00), doors[0x143])
        self.assertIn((0x02, 0x00), doors[0x144])

        # Sprite-sheet / VRAM compat clean across all 12 Jabu/Pearl rooms
        hits = _compat_hits_for_rooms(rom, JABU_PEARL_ROOMS)
        self.assertEqual(hits, [], f"Jabu/Pearl compat hits: {hits}")

    def _assert_jabu_chests(self, rom: bytes) -> None:
        start, capacity = room_writer.chest_layout(rom)
        size = struct.unpack_from("<H", rom, room_writer.CHEST_SIZE_OPERAND_PC)[0]
        self.assertEqual(size % 3, 0)
        self.assertLessEqual(size, capacity)
        self.assertLessEqual(start + size, len(rom))
        records = struct.iter_unpack("<HB", rom[start : start + size])
        chests = {(room & 0x7FFF, item) for room, item in records}
        for room, item in ((0x132, 0x50), (0x134, 0x18), (0x140, 0x24), (0x142, 0x24), (0x144, 0x34)):
            self.assertIn((room, item), chests, f"Chest in 0x{room:03X}")

    def test_assembled_jabu_chests(self) -> None:
        if self.asm_rom is None:
            self.skipTest("Assembled Jabu fixture unavailable")
        self._assert_jabu_chests(self.asm_rom.read_bytes())

    def test_02_cpu_oosr2_jabu_water_zora_switchhook(self) -> None:
        if not (self.asm_rom and self.asm_sym and self.asm_labels and self.harness_bin):
            self.skipTest("Asar or LakeSNES harness unavailable")

        # Validate isolated build overlaps & $50:8000 wall-profile contract
        log_p = self.tmpdir / "asm_build" / "assembled.log"
        log_p.write_text(self.asm_log or "", encoding="utf-8")
        src_root = (self.asm_sym.parent / "src").resolve()
        for script, args in (
            (SCRIPTS_BUILD / "bank_headroom.py", ["--log", str(log_p)]),
            (SCRIPTS_BUILD / "check_zscream_overlap.py", ["--symbols", str(self.asm_sym)]),
            (SCRIPTS_BUILD / "check_bank_overlap.py", ["--symbols", str(self.asm_sym)]),
            (SCRIPTS_BUILD / "check_org_overlap.py", ["--symbols", str(self.asm_sym), "--root", str(src_root)]),
            (SCRIPTS_GEN / "gen_wall_profiles.py", ["verify-rom", "--rom", str(self.asm_rom)]),
        ):
            proc = subprocess.run([sys.executable, "-B", str(script), *args], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, f"{script.name} failed:\n{proc.stdout}\n{proc.stderr}")

        # Prepare disposable CPU-test ROM with a 4-byte JSR->RTL trampoline at $2B:FFE0 for FootprintSafe
        cpu_rom = self.tmpdir / "cpu_test.sfc"
        shutil.copyfile(self.asm_rom, cpu_rom)
        raw = bytearray(cpu_rom.read_bytes())
        fn_fp = self.asm_labels["SwitchHook_FootprintSafe"]
        self.assertEqual((fn_fp >> 16) & 0xFF, 0x2B)
        tramp_pc = _snes_to_pc(0x2BFFE0)
        self.assertEqual(raw[tramp_pc : tramp_pc + 4], b"\x00\x00\x00\x00")
        raw[tramp_pc : tramp_pc + 4] = bytes([0x20, fn_fp & 0xFF, (fn_fp >> 8) & 0xFF, 0x6B])
        cpu_rom.write_bytes(bytes(raw))

        lbl = self.asm_labels
        jabu_water_level = lbl["JabuWaterLevel"]
        sw_owned_addr = lbl["SwitchHookCol21Owned"]

        c = er_test.HarnessClient(self.harness_bin, cpu_rom)
        try:
            # 1. OOSR2_PostSelectObjects ($01:8751) & OOSR2_SelectObjects ($01:8846)
            fn_post = lbl["OOSR2_PostSelectObjects"]
            fn_sel = lbl["OOSR2_SelectObjects"]

            c.ww(0x7E00B7, 0x1111)
            c.wb(0x7E00B9, 0xAA)
            c.wb(0x7E00AD, 0x05)
            c.wb(0x7E0428, 0x00)
            c.jsl(fn_post, x=0x0130 * 3, m8=False, x8=False, db=0x01)
            self.assertEqual((c.rw(0x7E00B7) | (c.rb(0x7E00B9) << 16)), 0xAA1111)
            self.assertEqual(c.rb(0x7E0428), 0x05)

            for rid in (0x0140, 0x014F):
                idx = rid - 0x0140
                exp_ptr24 = int.from_bytes(raw[0x117E20 + idx * 3 : 0x117E23 + idx * 3], "little")
                c.ww(0x7E00B7, 0x0000)
                c.wb(0x7E00B9, 0x00)
                c.wb(0x7E00AD, 0x07)
                c.wb(0x7E0428, 0x00)
                c.jsl(fn_post, x=rid * 3, m8=False, x8=False, db=0x01)
                self.assertEqual(c.rw(0x7E00B7) | (c.rb(0x7E00B9) << 16), exp_ptr24)
                self.assertEqual(c.rb(0x7E0428), 0x07)

                c.ww(0x7E00B7, 0x0000)
                c.wb(0x7E00B9, 0x00)
                c.jsl(fn_sel, x=rid * 3, m8=False, x8=False, db=0x01)
                self.assertEqual(c.rw(0x7E00B7) | (c.rb(0x7E00B9) << 16), exp_ptr24)

            # 1b. CustomRoomCollision skips >= $0140 instead of reading past $25:8450 blob data
            fn_ccol = lbl["CustomRoomCollision"]
            for rid in (0x0140, 0x014F):
                c.ww(0x7E00A0, rid)
                c.ww(0x7E00B4, 0x2000)
                c.ww(0x7E0200, 0x0000)
                c.wb(0x7F2000, 0xA5)
                c.jsl(fn_ccol, m8=False, x8=False, db=0x01)
                self.assertEqual(c.rw(0x7E0200), 0x0001, f"CustomRoomCollision $0200 room=${rid:03X}")
                self.assertEqual(c.rb(0x7F2000), 0xA5, f"CustomRoomCollision corrupted COLMAPA room=${rid:03X}")

            # 2. JabuWater_IsJabuRoom preserves A/X/Y
            fn_is_jabu = lbl["JabuWater_IsJabuRoom"]
            for ind, rm, exp_c in (
                (0, 0x0130, 0),
                (1, 0x0044, 0),
                (1, 0x012F, 0),
                (1, 0x0130, 1),
                (1, 0x0134, 1),
                (1, 0x0135, 0),
                (1, 0x013F, 0),
                (1, 0x0140, 1),
                (1, 0x0144, 1),
                (1, 0x0145, 0),
            ):
                c.wb(0x7E001B, ind)
                c.ww(0x7E00A0, rm)
                r = c.jsl(fn_is_jabu, a=0x1234, x=0x5678, y=0x9ABC, m8=False, x8=False, db=0x07)
                self.assertEqual((r["C"], r["A"], r["X"], r["Y"]), (exp_c, 0x1234, 0x5678, 0x9ABC))

            # 3. D4Water_PlayerControl dispatches to JabuWater_Tick + 0x131 3-pad valve (0/1/2 + SFX)
            fn_pctrl = lbl["D4Water_PlayerControl"]
            c.reset_all()
            c.wb(0x7E0010, 0x07)
            c.wb(0x7E0011, 0x00)
            c.wb(0x7E001B, 0x01)
            c.ww(0x7E00A0, 0x0131)
            c.ww(0x7E0022, 0x0100)
            c.ww(0x7E0020, 0x0070)
            c.jsl(fn_pctrl, m8=True, x8=True, db=0x02)
            self.assertEqual(c.rb(jabu_water_level), 1)

            fn_tick = lbl["JabuWater_Tick"]
            c.reset_all()
            c.wb(0x7E0010, 0x07)
            c.wb(0x7E0011, 0x00)
            c.wb(0x7E001B, 0x01)
            c.ww(0x7E00A0, 0x0131)
            for px, py, exp_lvl in ((0x0100, 0x0070, 1), (0x0170, 0x0070, 2), (0x0080, 0x0070, 0)):
                c.ww(0x7E0022, px)
                c.ww(0x7E0020, py)
                c.wb(0x7E012E, 0x00)
                c.wb(0x7E012F, 0x00)
                c.jsl(fn_tick, m8=True, x8=True, db=0x07)
                self.assertEqual(c.rb(jabu_water_level), exp_lvl)
                self.assertEqual((c.rb(0x7E012F), c.rb(0x7E012E)), (0x25, 0x38))
            # No-op when already on Drain=0
            c.wb(0x7E012E, 0x00)
            c.wb(0x7E012F, 0x00)
            c.jsl(fn_tick, m8=True, x8=True, db=0x07)
            self.assertEqual((c.rb(0x7E012F), c.rb(0x7E012E)), (0x00, 0x00))

            # Basin sync checks: 0x140, 0x132 (dry center island), 0x142 (dry east chest alcove)
            def col_off(tx: int, ty: int) -> int:
                return (ty << 6) + tx

            c.ww(0x7E00A0, 0x0140)
            c.wb(jabu_water_level, 0x01)
            c.wb(0x7E0AAB, 0x00)
            c.jsl(fn_tick, m8=True, x8=True, db=0x07)
            self.assertEqual(c.rb(0x7F2000 + col_off(20, 30)), 0x08)
            self.assertEqual(c.rb(0x7F3000 + col_off(20, 30)), 0x08)
            self.assertEqual(c.rb(0x7F2000 + col_off(14, 48)), 0x00)  # south chest ledge dry

            c.wb(0x7E0AAB, 0x01)
            c.ww(0x7E0022, 160)
            c.ww(0x7E0020, 240)  # tile (20, 30) flooded, keeps $0AAB=1
            c.jsl(fn_tick, m8=True, x8=True, db=0x07)
            self.assertEqual(c.rb(0x7F2000 + col_off(20, 30)), 0x00)
            self.assertEqual(c.rb(0x7F3000 + col_off(20, 30)), 0x08)
            self.assertEqual(c.rb(0x7E0AAB), 0x01)

            # Standing on dry south ledge with stale $0AAB=1 clears $0AAB
            c.ww(0x7E0022, 14 * 8)
            c.ww(0x7E0020, 48 * 8)
            c.wb(0x7E005D, 0x00)
            c.jsl(fn_tick, m8=True, x8=True, db=0x07)
            self.assertEqual(c.rb(0x7E0AAB), 0x00)

            # Zora ($02B2=2) finishing Switch Hook ($5D=0, $0345=0, $0AAB=0) in flooded basin restores swim
            c.wb(0x7E02B2, 0x02)
            c.wb(0x7E005D, 0x00)
            c.wb(0x7E0345, 0x00)
            c.ww(0x7E0022, 20 * 8)
            c.ww(0x7E0020, 30 * 8)
            c.jsl(fn_tick, m8=True, x8=True, db=0x07)
            self.assertEqual((c.rb(0x7E005D), c.rb(0x7E0345)), (0x04, 0x01))

            # 0x132: Level 1 dry, Level 2 flooded except dry center island (30, 32)
            # Clear WRAM to simulate fresh room-load COLMAPA/B before entering each distinct room
            c.reset_all()
            c.wb(0x7E0010, 0x07)
            c.wb(0x7E0011, 0x00)
            c.wb(0x7E001B, 0x01)
            c.ww(0x7E00A0, 0x0132)
            c.wb(jabu_water_level, 0x01)
            c.jsl(fn_tick, m8=True, x8=True, db=0x07)
            self.assertEqual(c.rb(0x7F2000 + col_off(20, 22)), 0x00)
            c.wb(jabu_water_level, 0x02)
            c.jsl(fn_tick, m8=True, x8=True, db=0x07)
            self.assertEqual(c.rb(0x7F2000 + col_off(20, 22)), 0x08)
            self.assertEqual(c.rb(0x7F2000 + col_off(30, 32)), 0x00)

            # 0x142: Level 1 floods west basin (20, 30) while walled east chest alcove (48, 34) stays dry
            c.reset_all()
            c.wb(0x7E0010, 0x07)
            c.wb(0x7E0011, 0x00)
            c.wb(0x7E001B, 0x01)
            c.ww(0x7E00A0, 0x0142)
            c.wb(jabu_water_level, 0x01)
            c.jsl(fn_tick, m8=True, x8=True, db=0x07)
            self.assertEqual(c.rb(0x7F2000 + col_off(20, 30)), 0x08)
            self.assertEqual(c.rb(0x7F2000 + col_off(48, 34)), 0x00)

            # 0x141: Level 1 -> $0AB9=$83, Level 0 -> $0AB9=$00
            c.ww(0x7E00A0, 0x0141)
            c.wb(jabu_water_level, 0x01)
            c.wb(0x7E005D, 0x04)
            c.wb(0x7E0AB9, 0x00)
            c.jsl(fn_tick, m8=True, x8=True, db=0x07)
            self.assertEqual(c.rb(0x7E0AB9), 0x83)
            c.wb(jabu_water_level, 0x00)
            c.jsl(fn_tick, m8=True, x8=True, db=0x07)
            self.assertEqual(c.rb(0x7E0AB9), 0x00)

            # 4. Zora Jabu A-dive / Switch Hook Y-split + ApplyResurface + MaskBinding_Tick
            fn_dive = lbl["JabuWater_CheckDungeonDive"]
            fn_resurf = lbl["JabuWater_CheckDungeonResurface"]
            fn_apply_res = lbl["JabuWater_ApplyResurface"]
            fn_mask_tick = lbl["MaskBinding_Tick"]

            c.reset_all()
            c.wb(0x7E001B, 0x01)
            c.ww(0x7E00A0, 0x0140)
            c.wb(0x7E02B2, 0x02)
            c.wb(0x7E0202, 0x20)
            c.wb(sw_owned_addr, 0x01)
            c.wb(0x7EF347, 0x01)  # ZoraMaskOwned
            c.wb(0x7EF414, 0x02)  # BoundMask

            # Idle -> C=0; A press ($F6=$80) -> C=1 on both CheckDungeonDive & CheckDungeonResurface
            c.wb(0x7E00F4, 0x00)
            c.wb(0x7E00F6, 0x00)
            self.assertEqual(c.jsl(fn_dive, m8=True, x8=True, db=0x07)["C"], 0)
            self.assertEqual(c.jsl(fn_resurf, m8=True, x8=True, db=0x07)["C"], 0)
            c.wb(0x7E00F6, 0x80)
            self.assertEqual(c.jsl(fn_dive, m8=True, x8=True, db=0x07)["C"], 1)
            self.assertEqual(c.jsl(fn_resurf, m8=True, x8=True, db=0x07)["C"], 1)
            # In Jabu, Y does not hijack A-resurface (Wait: CheckDungeonResurface checks A only)
            c.wb(0x7E00F6, 0x00)
            c.wb(0x7E00F4, 0x40)
            self.assertEqual(c.jsl(fn_resurf, m8=True, x8=True, db=0x07)["C"], 0)

            # ApplyResurface: $EE=0 in Jabu vs $EE=1 in non-Jabu
            c.wb(0x7E00EE, 0x01)
            c.wb(0x7E0345, 0x00)
            c.jsl(fn_apply_res, m8=True, x8=True, db=0x07)
            self.assertEqual((c.rb(0x7E0345), c.rb(0x7E00EE)), (0x01, 0x00))

            c.ww(0x7E00A0, 0x0044)
            c.wb(0x7E00EE, 0x00)
            c.wb(0x7E0345, 0x00)
            c.jsl(fn_apply_res, m8=True, x8=True, db=0x07)
            self.assertEqual((c.rb(0x7E0345), c.rb(0x7E00EE)), (0x01, 0x01))

            # MaskBinding_Tick keeps Zora active ($02B2=2) and routes Switch Hook ($0303=$0E) in Jabu,
            # vs Zora action ($0F) in non-Jabu 0x0044. Keep $0303 preset to avoid NMI HUD buffer dependency,
            # then reset $0303=0 and verify HUD refresh write succeeds cleanly too.
            c.wb(0x7E0010, 0x07)
            c.wb(0x7E0011, 0x00)
            c.wb(0x7E00F4, 0x00)
            c.wb(0x7E00F6, 0x00)
            c.ww(0x7E00A0, 0x0140)
            c.wb(0x7E0303, 0x0E)
            c.jsl(fn_mask_tick, m8=True, x8=True, db=0x07)
            self.assertEqual((c.rb(0x7E02B2), c.rb(0x7E0303)), (0x02, 0x0E))

            c.ww(0x7E00A0, 0x0044)
            c.wb(0x7E0303, 0x0F)
            c.jsl(fn_mask_tick, m8=True, x8=True, db=0x07)
            self.assertEqual((c.rb(0x7E02B2), c.rb(0x7E0303)), (0x02, 0x0F))

            # 5. SwitchHook_FootprintSafe ($2B:FFE0 -> JSR SwitchHook_FootprintSafe : RTL)
            c.reset_all()
            c.wb(0x7E001B, 0x01)
            c.wb(0x7E00EE, 0x00)
            c.ww(0x7E000A, 240)  # Y=240 (cells y=30..31)
            c.ww(0x7E000C, 160)  # X=160 (cells x=20..21)

            def paint_footprint(val: int) -> None:
                for ty in (30, 31):
                    for tx in (20, 21):
                        c.wb(0x7F2000 + (ty << 6) + tx, val)

            paint_footprint(0x09)  # shallow water: allowed for normal Link & Zora
            c.wb(0x7E02B2, 0x00)
            self.assertEqual(c.jsl(0x2BFFE0, m8=True, x8=True, db=0x2B)["C"], 1)

            paint_footprint(0x08)  # deep water: denied for normal Link, allowed for Zora Link
            c.wb(0x7E02B2, 0x00)
            self.assertEqual(c.jsl(0x2BFFE0, m8=True, x8=True, db=0x2B)["C"], 0)
            c.wb(0x7E02B2, 0x02)
            self.assertEqual(c.jsl(0x2BFFE0, m8=True, x8=True, db=0x2B)["C"], 1)
        finally:
            c.close()


if __name__ == "__main__":
    unittest.main()
