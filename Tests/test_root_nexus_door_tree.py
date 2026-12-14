#!/usr/bin/env python3
"""Root Nexus door tree (scawful 2026-11-30): two tree-door variants.

- Glade style (special overworld): OW $2A door -> $80, OW $17 door -> $81 (Korok Cove).
- Dungeon style: OW $18 door ($0246/$0247 at cells 30..31, row 33; screen $20)
  is a normal entrance -> Ent $87 (Root Nexus room $0135).

Compiled checks need OOS_TEST_ROM / OOS_TEST_SYM (a built ROM + WLA symbols).
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_shrine_origins as tso  # noqa: E402
from test_d3_prison_cpu import CpuMachine, load_lakesnes_lib  # noqa: E402

LARGE = (0x03F0, 0x007E)
SMALL = (0x01F0, 0x003E)


class RootNexusDoorTreeCompiledTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        rom = os.environ.get("OOS_TEST_ROM")
        sym = os.environ.get("OOS_TEST_SYM")
        if not (rom and sym and Path(rom).is_file() and Path(sym).is_file()):
            raise unittest.SkipTest("set OOS_TEST_ROM / OOS_TEST_SYM to a built ROM")
        cls.lib = tso._get_lakesnes_lib()
        if not cls.lib:
            raise unittest.SkipTest("LakeSNES native library missing")
        cls.cpu_lib = load_lakesnes_lib()
        cls.rom = Path(rom).read_bytes()
        cls.labels = tso._parse_wla_symbols(Path(sym))

    def _cpu(self, masks: tuple[int, int]) -> "tso.OriginsCpu":
        cpu = tso.OriginsCpu(self.lib, bytearray(self.rom), self.labels)
        cpu.clear_state()
        cpu.word(0x7E0708, 0)
        cpu.word(0x7E070A, masks[0])
        cpu.word(0x7E070C, 0)
        cpu.word(0x7E070E, masks[1])
        return cpu

    def _special(self, screen: int, x: int, y: int, masks: tuple[int, int]) -> tuple[int, int]:
        """Vanilla Overworld_CheckForSpecialOverworldTrigger with Link's feet on door cell (x, y)."""
        cpu = self._cpu(masks)
        try:
            cpu.word(0x7E0020, y * 16 - 12)
            cpu.word(0x7E0022, x * 16 - 8)
            cpu.word(0x7E008A, screen)
            cpu.word(0x7E2000 + (y * 64 + x) * 2, 0x0247)
            cpu.put(0x7E0011, 0)
            cpu.word(0x7E00A0, 0)
            cpu.call(0x0EDE49, db=0x00, m8=True, x8=True)
            return cpu.get(0x7E0011), cpu.get(0x7E00A0) | cpu.get(0x7E00A1) << 8
        finally:
            cpu.close()

    def _resolve_exit_map(self, room_id: int) -> tuple[int, int]:
        """Run LoadOverworldFromUnderworld ($02E4A3) through OOSX_CheckExpandedExit."""
        m = CpuMachine(self.cpu_lib, self.rom, self.labels)
        try:
            m.word(0xA0, room_id)
            stop, _ = m.run(
                0x02E4A3,
                p=0x30,
                db=0x02,
                long_return=False,
                stop_addrs={0x02E58A, 0x02E4CE},
            )
            self.assertEqual(stop, 0x02E58A)
            self.assertFalse(m.bad_writes)
            self.assertFalse(m.mmio_writes)
            return m.get16(0x8A), m.get16(0x040A)
        finally:
            m.close()

    def test_glade_style_doors_stay_special(self) -> None:
        maku = self._special(0x2A, 18, 6, SMALL)
        self.assertEqual(maku, (0x17, 0x0180))
        self.assertEqual(self._resolve_exit_map(maku[1]), (0x80, 0x80))

        cove = self._special(0x17, 26, 7, SMALL)
        self.assertEqual(cove, (0x17, 0x0182))
        self.assertEqual(self._resolve_exit_map(cove[1]), (0x81, 0x81))

    def test_ow18_door_is_not_special(self) -> None:
        for screen in (0x18, 0x20):
            with self.subTest(screen=hex(screen)):
                self.assertEqual(self._special(screen, 31, 33, LARGE), (0x00, 0x0000))

    def _use_entrance(self, link_x: int, parent: int = 0x18) -> int:
        """Overworld_UseEntrance facing up at row 33; returns $010E."""
        cpu = self._cpu(LARGE)
        try:
            cpu.word(0x7E040A, parent)
            cpu.word(0x7E008A, 0x20)
            cpu.word(0x7E0020, 33 * 16 - 7)
            cpu.word(0x7E0022, link_x)
            cpu.put(0x7E002F, 0)
            cpu.word(0x7E2000 + 0x10BC, 0x0246)
            cpu.word(0x7E2000 + 0x10BE, 0x0247)
            cpu.word(0x7E010E, 0)
            cpu.call("Overworld_UseEntrance", db=0x1B, m8=True, x8=True)
            return cpu.get(0x7E010E)
        finally:
            cpu.close()

    def test_ow18_door_enters_root_nexus(self) -> None:
        for link_x in (30 * 16 + 8, 31 * 16 + 4):  # left cell, right cell
            with self.subTest(link_x=link_x):
                self.assertEqual(self._use_entrance(link_x), 0x87)

    def test_ow18_door_needs_the_door_cell_and_screen(self) -> None:
        self.assertEqual(self._use_entrance(29 * 16), 0x00)
        self.assertEqual(self._use_entrance(30 * 16 + 8, parent=0x22), 0x00)


if __name__ == "__main__":
    unittest.main()
