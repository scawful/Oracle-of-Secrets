#!/usr/bin/env python3
"""Compiled 65816 LakeSNES tests for Loomi Temple $0129: OW $84 door slot #6 -> Ent $89,
and OOSX exit row 82 back to $84.

The rows exist only on a build whose base ROM already has the $0129 room header
(OOSR v1 ptr $22:8252 != 0). Point OOS_LOOMI_COMPILED_ROM / OOS_LOOMI_COMPILED_SYM
at such a build; otherwise the tests skip.
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_oosx_stage_a_expansion as oosx_t  # noqa: E402
import test_post_b1_progression_and_fixes as pb1  # noqa: E402


def snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


class LoomiTempleExitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rom = os.environ.get("OOS_LOOMI_COMPILED_ROM")
        sym = os.environ.get("OOS_LOOMI_COMPILED_SYM")
        if not (rom and sym and Path(rom).is_file() and Path(sym).is_file()):
            raise unittest.SkipTest("OOS_LOOMI_COMPILED_ROM/SYM not set (needs a base ROM with room $0129)")
        cls.rom_bytes = Path(rom).read_bytes()
        cls.labels = pb1.parse_wla_symbols(Path(sym))
        cls.lib = pb1.get_lakesnes_lib()

    def _r16(self, snes: int) -> int:
        pc = snes_to_pc(snes)
        return self.rom_bytes[pc] | self.rom_bytes[pc + 1] << 8

    def _label(self, name: str) -> int:
        return self.labels.get(f"Oracle_{name}") or self.labels[name]

    def test_01_room_header_slot6_and_ent89_rows(self):
        self.assertNotEqual(self._r16(0x228252), 0x0000)       # $0129 header exists
        self.assertEqual(self._r16(0x5E800C), 0x0084)          # slot #6 screen
        self.assertEqual(self._r16(0x5E810C), 0x039E)          # slot #6 door cell
        self.assertEqual(self.rom_bytes[snes_to_pc(0x5E8206)], 0x89)
        self.assertEqual(self._r16(0x0F8112), 0x0129)          # Ent $89 room (native z3ed row)

    def test_02_oosx_exit_row_82_lands_on_84_and_seeds_position_cache(self):
        if not self.lib:
            self.skipTest("LakeSNES C library unavailable")
        cpu = oosx_t.SramFullRomCpu(self.lib, self.rom_bytes, self.labels)
        cpu.put(0x0010, 0x07)  # Underworld module (not credits $1A)
        # Stale Link_Main cache from inside $0129 (the bug: restored after walk-out).
        for addr, val in ((0x0FC2, 0x1278), (0x0FC4, 0x25E3)):
            cpu.put(addr, val & 0xFF)
            cpu.put(addr + 1, val >> 8)
        stop = cpu.run_until(self._label("OOSX_CheckExpandedExit"), {0x02E58A},
                             a=0x0129, db=0x02, m8=False, x8=True)
        self.assertEqual(stop, 0x02E58A)
        self.assertEqual(cpu.get16(0x008A), 0x0084)
        self.assertEqual(cpu.get16(0x040A), 0x0084)
        self.assertEqual(cpu.get16(0x0022), 0x08F8)
        self.assertEqual(cpu.get16(0x0020), 0x0080)
        self.assertEqual(cpu.get16(0x0FC2), 0x08F8)
        self.assertEqual(cpu.get16(0x0FC4), 0x0080)
        self.assertEqual(cpu.get(0x002F), 0x02)                # facing south


if __name__ == "__main__":
    unittest.main()
