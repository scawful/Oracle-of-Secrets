#!/usr/bin/env python3
"""Compiled 65816 (LakeSnes) proof of the D7 Dread Galleon first arrival.

Route (decisions.org 2026-11-24 item 1, beat sheet 22-23): with all six D1-D6
crystals (Crystals & $77 == $77), Kalyxo Song of Soaring stop 5 (OW $38) is
pickable before any visit. Picking it loads OW $38 at the stock stop-5 landing
on the deck, 128 px east of entrance $35.

Reads a compiled ROM and its WLA .sym from OOS_TEST_ROM / OOS_TEST_SYM (or the
sibling .sym). Skips when unset unless OOS_TEST_ROM_REQUIRED=1.

Cases:
  1. Pin 5 numeral: unlocked with $77 and $7F; locked when any D1-D6 bit is
     missing (control: the old visit-only rule, bit $20, still unlocks it).
  2. Cursor move from stop 0 reaches stop 5 with $77 only; stays put with $76.
  3. Whole pick: LoadMap -> Move -> A confirm -> LoadSelectedScreen runs the
     stock FluteMenu_LoadTransport and lands on $8A = $38, Link Y $0F00 X $0200.
  4. Ferry control: Boat_StartCrossingFromNpc still crosses $30 -> $99 and
     $99 -> $30 after D3, and refuses before D3.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import sys
import unittest

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402
from test_special_soaring_compiled import run_until  # noqa: E402

CRYSTALS = 0x7EF37A
LW_VISITED = 0x7EF412
SW_VISITED = 0x7EF438
ORIGIN_WORLD = 0x7EC13C
VIEW_WORLD = 0x7EC13D
MAP_SWITCH = 0x7EC13B
GAME_STATE = 0x7EF3C5

D1_D6 = 0x77
STOP5 = 5
STOP5_BIT = 0x20
NUMERAL_STOPS = (0x0AB818, 0x0AB844, 0x0AB864, 0x0AB890, 0x0AB8AA)
LOCKED = 0x0AB8AA
UNLOCKED_NOT_SELECTED = 0x0AB864


def _resolve():
    rom = (os.environ.get("OOS_TEST_ROM") or "").strip()
    sym = (os.environ.get("OOS_TEST_SYM") or "").strip()
    required = (os.environ.get("OOS_TEST_ROM_REQUIRED") or "").strip() == "1"
    if not rom:
        if required:
            raise FileNotFoundError("OOS_TEST_ROM_REQUIRED=1 but OOS_TEST_ROM is not set")
        raise unittest.SkipTest("OOS_TEST_ROM not set (compiled ROM + .sym needed)")
    rom_p = Path(rom)
    sym_p = Path(sym) if sym else rom_p.with_suffix(".sym")
    for p in (rom_p, sym_p):
        if not p.exists():
            raise FileNotFoundError(f"missing compiled input: {p}")
    return rom_p, sym_p


class D7FirstArrival(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rom_p, sym_p = _resolve()
        cls.rom = rom_p.read_bytes()
        cls.labels = {
            m[3]: int(m[1] + m[2], 16)
            for m in re.finditer(r"(?m)^([\dA-Fa-f]{2}):([\dA-Fa-f]{4}) (\S+)$",
                                 sym_p.read_text(errors="replace"))
        }
        cls.lib = load_lakesnes_lib(cpu_cls=Cpu)

    def sym(self, name):
        addr = self.labels.get("Oracle_" + name) or self.labels.get(name)
        self.assertIsNotNone(addr, name)
        return addr

    def fresh(self, area=0x2C, crystals=D1_D6, visited=0x01):
        f = Fixture(self.lib, self.rom, self.labels)
        f.word(0x8A, area)
        f.put(0x10, 0x0E)
        f.put(0x11, 0x0A)
        f.put(0x0200, 0x05)
        f.word(0x010C, 0x09)
        f.put(CRYSTALS, crystals)
        f.put(LW_VISITED, visited)
        f.put(SW_VISITED, 0x00)
        for at in (ORIGIN_WORLD, VIEW_WORLD, MAP_SWITCH):
            f.put(at, 0x00)
        self.addCleanup(f.close)
        return f

    def word(self, f, at):
        return f.get(at) | (f.get(at + 1) << 8)

    def numeral(self, crystals, visited, pin=STOP5, cursor=0):
        f = self.fresh(crystals=crystals, visited=visited)
        f.put(0x1AF0, cursor)
        f.cpu.x = pin
        return run_until(f, 0x0AB813, stop_addrs=NUMERAL_STOPS)

    def test_pin5_unlocks_with_d1_to_d6(self):
        self.assertEqual(self.numeral(D1_D6, 0x01), UNLOCKED_NOT_SELECTED)
        self.assertEqual(self.numeral(0x7F, 0x01), UNLOCKED_NOT_SELECTED)
        self.assertEqual(self.numeral(0xFF, 0x00), UNLOCKED_NOT_SELECTED)

    def test_pin5_locked_when_any_essence_missing(self):
        for bit in (0x01, 0x02, 0x04, 0x10, 0x20, 0x40):
            with self.subTest(missing=hex(bit)):
                self.assertEqual(self.numeral(D1_D6 & ~bit | 0x08, 0x01), LOCKED)
        self.assertEqual(self.numeral(0x00, 0x01), LOCKED)

    def test_visit_rule_unchanged(self):
        # Control: before $77 the stop still opens by the old visit bit only.
        self.assertEqual(self.numeral(0x40, STOP5_BIT | 0x01), UNLOCKED_NOT_SELECTED)
        # Other stops ignore the crystal rule.
        self.assertEqual(self.numeral(D1_D6, 0x01, pin=4), LOCKED)
        self.assertEqual(self.numeral(D1_D6, 0x01, pin=6), LOCKED)

    def move(self, crystals):
        f = self.fresh(crystals=crystals)
        f.cpu.x = 0
        f.put(0xF4, 0x04)  # down = forward
        self.assertEqual(run_until(f, self.sym("TravelPicker_Move")), "RETURN")
        return f.get(0x1AF0)

    def test_cursor_reaches_stop5(self):
        self.assertEqual(self.move(D1_D6), STOP5)
        self.assertEqual(self.move(0x76), 0)  # D6 missing: nothing else to pick

    def test_pick_stop5_loads_galleon_deck(self):
        f = self.fresh(area=0x2C)
        f.put(0x0200, 0x01)
        self.assertEqual(run_until(f, 0x0AB74B, stop_addrs=(0x0ABA30,)), 0x0ABA30)
        self.assertEqual(f.get(0x1AF0), 0)  # first unlocked stop (visited stop 0)
        f.cpu.x = f.get(0x1AF0)
        f.put(0xF4, 0x04)
        self.assertEqual(run_until(f, self.sym("TravelPicker_Move")), "RETURN")
        self.assertEqual(f.get(0x1AF0), STOP5)
        f.put(0xF4, 0x00)
        f.put(0xF6, 0x80)  # A
        f.put(0x0200, 0x05)
        self.assertEqual(run_until(f, 0x0AB78F, stop_addrs=(0x0AB79D,)), "RETURN")
        self.assertEqual(f.get(0x0200), 0x06)
        f.put(0x0200, 0x07)
        res = run_until(f, 0x0AB8C5, stop_addrs=(0x0AB8F1,), limit=200000)
        self.assertEqual(res, 0x0AB8F1)
        self.assertEqual(self.word(f, 0x8A) & 0xFF, 0x38)
        self.assertEqual(self.word(f, 0x040A) & 0xFF, 0x38)
        self.assertEqual(self.word(f, 0x20), 0x0F00)
        self.assertEqual(self.word(f, 0x22), 0x0200)

    def ferry(self, area, stop, crystals):
        f = self.fresh(area=area, crystals=crystals)
        f.put(0x10, 0x09)
        f.put(0x11, 0x00)
        f.put(0x1B, 0x00)
        f.put(GAME_STATE, 0x02)
        # Map16 mask words $0708-$070E are 0, so the pier anchor index is 0:
        # seed $7E2000 with the source stop's open plank tile (Boat_OpenTiles).
        source = 1 - stop
        open_tiles = self.sym("Boat_OpenTiles")
        tile_pc = ((open_tiles >> 16) & 0x7F) * 0x8000 + (open_tiles & 0x7FFF) + 2 * source
        f.put(0x7E2000, self.rom[tile_pc])
        f.put(0x7E2001, self.rom[tile_pc + 1])
        f.cpu.a = stop
        run_until(f, self.sym("Boat_StartCrossingFromNpc"), db=0x00, limit=200000)
        return bool(f.cpu.c), f.get(0x10)

    def test_ferry_control_unchanged(self):
        for area, stop in ((0x30, 1), (0x99, 0)):
            with self.subTest(area=hex(area)):
                crossed, module = self.ferry(area, stop, D1_D6)
                self.assertTrue(crossed)
                self.assertEqual(module, 0x0C)
                crossed, module = self.ferry(area, stop, 0x12)  # before D3
                self.assertFalse(crossed)
                self.assertEqual(module, 0x09)


if __name__ == "__main__":
    unittest.main()
