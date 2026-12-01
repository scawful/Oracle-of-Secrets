#!/usr/bin/env python3
"""ASM expanded-object placement lists (Dungeons/Objects/expanded_object_placements.asm) on a built ROM.

Runs the real $018874 hook target through LakeSNES: the room's third list draws as before,
then the room's placement list draws through the real RoomDraw_DrawAllObjects and OOSO
dispatch into the upper tilemap ($7E2000). Set OOS_TEST_ROM / OOS_TEST_SYM to a built ROM.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_shrine_origins as tso  # noqa: E402

ROOM = 0x7E00A0
LIST_IN_RAM = 0x7E1F00
TILEMAP_POINTERS_UPPER = 0x0186F8  # RoomData_TilemapPointers.upper_layer (11 x dl)
MAGIC = 0x7F5F82
MAGIC_ROOM = 0x7F5F84


def _pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


class ExpandedObjectPlacementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        rom = os.environ.get("OOS_TEST_ROM")
        sym = os.environ.get("OOS_TEST_SYM")
        if not (rom and sym and Path(rom).is_file() and Path(sym).is_file()):
            raise unittest.SkipTest("set OOS_TEST_ROM / OOS_TEST_SYM to a built ROM")
        cls.lib = tso._get_lakesnes_lib()
        if not cls.lib:
            raise unittest.SkipTest("LakeSNES native library missing")
        cls.rom_bytes = Path(rom).read_bytes()
        cls.labels = tso._parse_wla_symbols(Path(sym))

    def _draw_room(self, room: int) -> tso.OriginsCpu:
        cpu = tso.OriginsCpu(self.lib, bytearray(self.rom_bytes), self.labels)
        cpu.clear_state()
        # The room's own third list: empty ($FFFF) in WRAM.
        cpu.word(LIST_IN_RAM, 0xFFFF)
        cpu.word(0xB7, LIST_IN_RAM & 0xFFFF)
        cpu.put(0xB9, LIST_IN_RAM >> 16)
        cpu.word(0xBA, 0x0000)
        # Upper-layer tilemap pointers, as Underworld_LoadRoom sets them before the third list.
        src = _pc(TILEMAP_POINTERS_UPPER)
        for i, byte in enumerate(self.rom_bytes[src:src + 33]):
            cpu.put(0xBF + i, byte)
        cpu.word(ROOM, room)
        cpu.call("ExpandedObjPlacement_DrawThirdList", db=0x00, m8=False, x8=False, limit=400000)
        self.assertEqual(cpu.get16(0xBA), 0x0000)  # displaced STZ.b $BA
        self.assertEqual(cpu.get16(0xB7), LIST_IN_RAM & 0xFFFF)  # $B7-$B9 restored
        self.assertEqual(cpu.get(0xB9), LIST_IN_RAM >> 16)
        self.assertEqual(cpu.cpu.sp, 0x01FF)
        return cpu

    def _tile(self, cpu: tso.OriginsCpu, x: int, y: int) -> int:
        return cpu.get16(0x7E2000 + (y * 64 + x) * 2)

    def test_hook_bytes_and_bridge(self) -> None:
        target = self.labels.get("Oracle_ExpandedObjPlacement_DrawThirdList",
                                 self.labels.get("ExpandedObjPlacement_DrawThirdList"))
        hook = self.rom_bytes[_pc(0x018874):_pc(0x018874) + 5]
        self.assertEqual(hook[0], 0x22)
        self.assertEqual(int.from_bytes(hook[1:4], "little"), target)
        self.assertEqual(hook[4], 0xEA)
        self.assertEqual(self.rom_bytes[_pc(0x01B1E1):_pc(0x01B1E1) + 4], bytes.fromhex("20E4886B"))

    def test_4a_roots_draw_without_dup_pot_and_arm_collision(self) -> None:
        cpu = self._draw_room(0x004A)
        try:
            # Duplicate OOSO pot at (40,48) removed (native pot at (30,48) already handles shrinking).
            dup_pot = [self._tile(cpu, x, y) for y in range(48, 52) for x in range(40, 44)]
            roots = [self._tile(cpu, x, y) for y in range(15, 18) for x in range(51, 59)]
            self.assertFalse(any(dup_pot), "removed dup pot still drew")
            self.assertTrue(all(roots), "roots left gaps")
            self.assertEqual(cpu.get16(MAGIC), 0x5452)
            self.assertEqual(cpu.get16(MAGIC_ROOM), 0x004A)
            self.assertEqual(cpu.bad_writes, [])
        finally:
            cpu.close()

    def test_room_without_list_draws_nothing(self) -> None:
        cpu = self._draw_room(0x00DA)
        try:
            self.assertEqual(bytes(cpu.ram[0x2000:0x4000]), bytes(0x2000))
            self.assertEqual(cpu.get16(MAGIC), 0)
        finally:
            cpu.close()

    def test_5b_giant_props_and_exit_arch_draw(self) -> None:
        cpu = self._draw_room(0x005B)
        try:
            self.assertTrue(any(self._tile(cpu, x, y) for y in range(57, 60) for x in range(46, 50)))
            for x0, y0, w, h in ((38, 23, 6, 5), (52, 23, 6, 5), (37, 37, 8, 6), (51, 48, 8, 6)):
                self.assertTrue(any(self._tile(cpu, x, y) for y in range(y0, y0 + h)
                                    for x in range(x0, x0 + w)), (x0, y0))
            # The solid acorns arm the collision pass; the NO_COL arch alone would not.
            self.assertEqual(cpu.get16(MAGIC), 0x5452)
            self.assertEqual(cpu.get16(MAGIC_ROOM), 0x005B)
            self.assertEqual(cpu.bad_writes, [])
        finally:
            cpu.close()


if __name__ == "__main__":
    unittest.main()
