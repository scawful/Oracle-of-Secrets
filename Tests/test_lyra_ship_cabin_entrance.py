#!/usr/bin/env python3
"""Compiled 65816 LakeSNES tests for Lyra Ship ($AD) Cabin Entrance $8A & OOSX Exit row $50."""
from __future__ import annotations

import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_expanded_rooms_and_entrances as er_test  # noqa: E402
import test_oosx_stage_a_expansion as oosx_t  # noqa: E402
import test_post_b1_progression_and_fixes as pb1  # noqa: E402


def snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


class LyraShipCabinEntranceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = pb1.get_lakesnes_lib()
        env_rom = os.environ.get("OOS_CABIN_COMPILED_ROM")
        env_sym = os.environ.get("OOS_CABIN_COMPILED_SYM")
        cls._tmp = None
        if env_rom and env_sym and Path(env_rom).is_file() and Path(env_sym).is_file():
            cls.rom_bytes = Path(env_rom).read_bytes()
            cls.labels = pb1.parse_wla_symbols(Path(env_sym))
            return

        asar = er_test.find_asar()
        src_rom = er_test.find_base_rom()
        yaze_proj = er_test.DEFAULT_YAZE_PROJECT if er_test.DEFAULT_YAZE_PROJECT.is_file() else None
        if src_rom is None and yaze_proj is not None and (yaze_proj.parent / "rom").is_file():
            src_rom = yaze_proj.parent / "rom"
        if not asar or not src_rom:
            raise unittest.SkipTest("asar or base ROM missing")
        cls._tmp = tempfile.TemporaryDirectory(prefix="oos-lyra-cabin-")
        tdir = Path(cls._tmp.name)
        rom_path, _sym_path, labels, _log = er_test.build_assembled_rom(
            tdir / "asm_build", src_rom, asar, project_yaze=yaze_proj
        )
        cls.rom_bytes = rom_path.read_bytes()
        cls.labels = labels

    @classmethod
    def tearDownClass(cls):
        if cls._tmp is not None:
            cls._tmp.cleanup()

    def _label(self, name: str) -> int:
        return self.labels.get(f"Oracle_{name}") or self.labels[name]

    def _cpu(self) -> oosx_t.SramFullRomCpu:
        if not self.lib:
            self.skipTest("LakeSNES C library unavailable")
        return oosx_t.SramFullRomCpu(self.lib, self.rom_bytes, self.labels)

    @staticmethod
    def _put16(cpu: oosx_t.SramFullRomCpu, addr: int, val: int) -> None:
        cpu.put(addr, val & 0xFF)
        cpu.put(addr + 1, (val >> 8) & 0xFF)

    def _setup_ad_overworld(self, cpu: oosx_t.SramFullRomCpu, *, x: int, y: int, facing: int, joy: int) -> None:
        cpu.put(0x0010, 0x09)          # Overworld module
        cpu.put(0x0011, 0x00)
        cpu.put(0x001B, 0x00)          # Outdoors
        self._put16(cpu, 0x008A, 0x00AD)      # Current area = $AD (Lyra Ship top half)
        self._put16(cpu, 0x040A, 0x00AD)      # Parent area = $AD
        self._put16(cpu, 0x0708, 0x0A00)      # Tall area $AD Y origin
        self._put16(cpu, 0x070A, 0x03F0)      # Tall area Y mask (64 Tile16 rows)
        self._put16(cpu, 0x070C, 0x0A00 >> 3) # X origin >> 3 ($0140)
        self._put16(cpu, 0x070E, 0x003E)      # 32 Tile16 cols * 2 - 2
        self._put16(cpu, 0x0022, x)
        self._put16(cpu, 0x0020, y)
        cpu.put(0x002F, facing)
        cpu.put(0x00F0, joy)
        cpu.put(0x010E, 0xFF)
        self._put16(cpu, 0x7E2000 + 0x0A9C, 0x07DD)
        self._put16(cpu, 0x7E2000 + 0x0A9E, 0x07DE)
        self._put16(cpu, 0x7E2000 + 0x0AA0, 0x07E1)
        self._put16(cpu, 0x7E2000 + 0x0AA2, 0x07E2)
        self._put16(cpu, 0x7E2000 + 0x0B1E, 0x07E4)
        self._put16(cpu, 0x7E2000 + 0x0B20, 0x07E8)

    def test_01_expanded_entrance_8a_and_slot7_rom_tables(self):
        d = self.rom_bytes
        # Slot #7 in Overworld_ExpandedEntrances ($5E:8000..$5E:82FF), skipping slot #6 (Act III margin)
        self.assertEqual(struct.unpack_from("<H", d, snes_to_pc(0x5E800E))[0], 0x00AD)
        self.assertEqual(struct.unpack_from("<H", d, snes_to_pc(0x5E810E))[0], 0x0A9E)
        self.assertEqual(d[snes_to_pc(0x5E8207)], 0x8A)

        # Expanded Entrance $8A ($0F:8000..$0F:A0FF) -> Room $0126 SW quadrant
        eid = 0x8A
        self.assertEqual(struct.unpack_from("<H", d, snes_to_pc(0x0F8000 + eid * 2))[0], 0x0126)
        self.assertEqual(
            d[snes_to_pc(0x0F8200 + eid * 8) : snes_to_pc(0x0F8200 + eid * 8) + 8],
            bytes([0x25, 0x24, 0x25, 0x25, 0x0C, 0x0C, 0x0C, 0x0D]),
        )
        self.assertEqual(struct.unpack_from("<H", d, snes_to_pc(0x0F8A00 + eid * 2))[0], 0x0C00)
        self.assertEqual(struct.unpack_from("<H", d, snes_to_pc(0x0F8C00 + eid * 2))[0], 0x2510)
        self.assertEqual(struct.unpack_from("<H", d, snes_to_pc(0x0F8E00 + eid * 2))[0], 0x25D8)
        self.assertEqual(struct.unpack_from("<H", d, snes_to_pc(0x0F9000 + eid * 2))[0], 0x0C78)
        self.assertEqual(struct.unpack_from("<H", d, snes_to_pc(0x0F9200 + eid * 2))[0], 0x0187)
        self.assertEqual(struct.unpack_from("<H", d, snes_to_pc(0x0F9400 + eid * 2))[0], 0x007F)
        self.assertEqual(d[snes_to_pc(0x0F9600 + eid)], 0x03)
        self.assertEqual(d[snes_to_pc(0x0F9700 + eid)], 0x00)
        self.assertEqual(d[snes_to_pc(0x0F9800 + eid)], 0xFF)
        self.assertEqual(d[snes_to_pc(0x0F9900 + eid)], 0x01)
        self.assertEqual(d[snes_to_pc(0x0F9A00 + eid)], 0x00)
        self.assertEqual(d[snes_to_pc(0x0F9B00 + eid)], 0x00)
        self.assertEqual(d[snes_to_pc(0x0F9C00 + eid)], 0x02)
        self.assertEqual(struct.unpack_from("<H", d, snes_to_pc(0x0F9D00 + eid * 2))[0], 0x0000)
        self.assertEqual(d[snes_to_pc(0x0F9F00 + eid)], 0x12)
        self.assertEqual(d[snes_to_pc(0x0FA000 + eid)], 0x00)

    def test_02_walk_up_into_ad_cabin_door_selects_ent_8a(self):
        entry = self._label("Overworld_UseEntranceEntry")
        # Full 32px wide opening ($22 in [$0AE8..$0B07], cells $0A9C/$0A9E/$0AA0) at Y=$0B58 pushing UP
        for label, x_pos in (
            ("left_edge_0A9C", 0x0AE8),
            ("left_half_0A9E", 0x0AF8),
            ("right_half_0AA0", 0x0B00),
            ("right_edge_0AA0", 0x0B07),
        ):
            with self.subTest(side=label):
                cpu = self._cpu()
                self._setup_ad_overworld(cpu, x=x_pos, y=0x0B58, facing=0x00, joy=0x08)
                cpu.call(entry)
                self.assertEqual(cpu.get(0x010E), 0x8A)
                self.assertEqual(cpu.get(0x0010), 0x0F)
                self.assertEqual(cpu.get(0x010C), 0x06)

    def test_03_return_dais_and_non_up_do_not_retrigger_cabin_door(self):
        entry = self._label("Overworld_UseEntranceEntry")
        cases = (
            ("return_dais_facing_south", 0x0AF8, 0x0B5C, 0x02, 0x00),
            ("return_dais_pushing_up", 0x0AF8, 0x0B5C, 0x00, 0x08),
            ("at_door_standing_still", 0x0AF8, 0x0B58, 0x00, 0x00),
            ("at_door_facing_south", 0x0AF8, 0x0B58, 0x02, 0x04),
            ("at_door_holding_left", 0x0AF8, 0x0B58, 0x00, 0x02),
            ("outside_left_jamb", 0x0AE7, 0x0B58, 0x00, 0x08),
            ("outside_right_jamb", 0x0B08, 0x0B58, 0x00, 0x08),
        )
        for name, x_pos, y_pos, facing, joy in cases:
            with self.subTest(case=name):
                cpu = self._cpu()
                self._setup_ad_overworld(cpu, x=x_pos, y=y_pos, facing=facing, joy=joy)
                cpu.call(entry)
                self.assertEqual(cpu.get(0x010E), 0xFF)
                self.assertEqual(cpu.get(0x0010), 0x09)

    def test_04_oosx_exit_row_50_returns_from_0126_to_ad_dais(self):
        cpu = self._cpu()
        cpu.put(0x0010, 0x07)  # Underworld module (not credits $1A)
        stop = cpu.run_until(
            self._label("OOSX_CheckExpandedExit"),
            {0x02E58A},
            a=0x0126,
            db=0x02,
            m8=False,
            x8=True,
        )
        self.assertEqual(stop, 0x02E58A)
        self.assertEqual(cpu.get16(0x008A), 0x00AD)
        self.assertEqual(cpu.get16(0x040A), 0x00AD)
        self.assertEqual(cpu.get16(0x0022), 0x0AF8)
        self.assertEqual(cpu.get16(0x0020), 0x0B5C)
        # Link_Main's position cache must hold the landing, not the room coords.
        self.assertEqual(cpu.get16(0x0FC2), 0x0AF8)
        self.assertEqual(cpu.get16(0x0FC4), 0x0B5C)
        self.assertEqual(cpu.get16(0x00E0), 0x0A80)
        self.assertEqual(cpu.get16(0x00E2), 0x0A80)
        self.assertEqual(cpu.get16(0x00E6), 0x0B0C)
        self.assertEqual(cpu.get16(0x00E8), 0x0B0C)
        self.assertEqual(cpu.get16(0x0084), 0x0810)
        self.assertEqual(cpu.get16(0x0618), 0x0B7B)
        self.assertEqual(cpu.get16(0x061A), 0x0B79)
        self.assertEqual(cpu.get16(0x061C), 0x0AFF)
        self.assertEqual(cpu.get16(0x061E), 0x0AFD)
        self.assertEqual(cpu.get(0x002F), 0x02)    # Facing south
        self.assertEqual(cpu.get16(0x0696), 0x0000) # No house door tile stamp
        self.assertEqual(cpu.get16(0x0698), 0x0000)

    def test_05_room_0126_skips_pushable_block_graveyard(self):
        cpu = self._cpu()
        self._put16(cpu, 0x00A0, 0x0126)
        self._put16(cpu, 0x00BA, 0x0000)
        self._put16(cpu, 0x042C, 0x0000)
        # Seed 62 ZScream graveyard entries pointing to room $0126 in $7EF940
        for i in range(62):
            self._put16(cpu, 0x7EF940 + i * 4, 0x0126)
            self._put16(cpu, 0x7EF942 + i * 4, 0x0932)
        # Seed SW quadrant camera clamps $0600..$060E
        clamps = (0x2500, 0x2400, 0x2500, 0x2500, 0x0C00, 0x0C00, 0x0C00, 0x0D00)
        for idx, val in enumerate(clamps):
            self._put16(cpu, 0x0600 + idx * 2, val)

        stop = cpu.run_until(0x018879, {0x018881, 0x01889A}, db=0x01, m8=False, x8=False)
        self.assertEqual(stop, 0x01889A)
        self.assertEqual(cpu.get16(0x042C), 0x0000)
        for idx, val in enumerate(clamps):
            self.assertEqual(cpu.get16(0x0600 + idx * 2), val)

    def test_06_pushable_block_cap_stops_overflow_and_keeps_normal_rooms(self):
        # 1. Normal room $0042 with $042C == $0020 (16-slot capacity) exits cleanly to $01:889A
        cpu = self._cpu()
        self._put16(cpu, 0x00A0, 0x0042)
        self._put16(cpu, 0x00BA, 0x0004)
        self._put16(cpu, 0x042C, 0x0020)
        self._put16(cpu, 0x7EF944, 0x0042)
        self._put16(cpu, 0x0600, 0x2500)
        stop = cpu.run_until(0x018879, {0x018881, 0x01889A}, db=0x01, m8=False, x8=False)
        self.assertEqual(stop, 0x01889A)
        self.assertEqual(cpu.get16(0x0600), 0x2500)

        # 2. Normal room $0042 with $042C < $0020 and matching entry reaches $01:8881 with Z=1, X=$BA
        cpu2 = self._cpu()
        self._put16(cpu2, 0x00A0, 0x0042)
        self._put16(cpu2, 0x00BA, 0x0008)
        self._put16(cpu2, 0x042C, 0x0004)
        self._put16(cpu2, 0x7EF948, 0x0042)
        stop2 = cpu2.run_until(0x018879, {0x018881, 0x01889A}, db=0x01, m8=False, x8=False)
        self.assertEqual(stop2, 0x018881)
        self.assertEqual(cpu2.cpu.x, 0x0008)
        self.assertTrue(cpu2.cpu.z)

    def test_07_oosx_exit_bypasses_fixed_row55_for_shared_rm0102(self):
        # Shared 2-half Room $0102 (SW: Ent $40 Bug Net Kid; SE: Ent $7C Vasu Ring Shop)
        # must bypass legacy fixed Exit #55 -> OW $23 and jump directly to $02:E4CE
        # (LoadCachedEntranceProperties) with M=16, X=8, DB=$02 intact.
        cpu = self._cpu()
        cpu.put(0x0010, 0x07)  # Underworld module (not credits $1A)
        stop = cpu.run_until(
            self._label("OOSX_CheckExpandedExit"),
            {0x02E4CE, 0x02E58A},
            a=0x0102,
            db=0x02,
            m8=False,
            x8=True,
        )
        self.assertEqual(stop, 0x02E4CE)
        self.assertFalse(cpu.cpu.mf)
        self.assertTrue(cpu.cpu.xf)
        self.assertEqual(cpu.cpu.db, 0x02)


if __name__ == "__main__":
    unittest.main()
