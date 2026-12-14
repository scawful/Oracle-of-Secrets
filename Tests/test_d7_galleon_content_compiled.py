#!/usr/bin/env python3
"""Compiled 65816 (LakeSnes) checks for the D7 Dread Galleon content on
claude/d7-owner-1214 (D7.md: crow's-nest cue, first-landing pan, Kydrog Phase 2
and adds).

Reads OOS_TEST_ROM / OOS_TEST_SYM (sibling .sym if unset). Skips when unset
unless OOS_TEST_ROM_REQUIRED=1.

Cases:
  1. $D5 crow's-nest: north-half statue alcove (room-local Y < $60, $21
     bit0 clear, $23 bit0 set) shows message $00BF once and sets
     D7GalleonFlags bit 2. Controls: lower pad, south cabin ($21 bit0 set),
     west deck strip ($23 bit0 clear), room $D6, flag already set, Link
     moving ($11 != 0), outdoors.
  2. Kydrog Phase 2 tell: swords (D1-D5) deal 2, bombs 4, into $7F6CB0.
  3. Boarding pan on OW $38: OnBoatLoad arms $78 frames; input is locked
     (CUTSCENE $7E02E4 = 1) while the pan goes east and returns
     to the stock stop-5 ScrollX $017A (Link X $0200 stays on screen),
     then unlocks input and sets TourDone. A second load does not re-arm.
  4. Kydrog adds ($A4 at room Y $1400): the spawn clamps room-local Y to
     $0088..$01A8 and keeps the room base, so adds land on the arena floor.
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

D7_FLAGS = 0x7EF44D
CROWS_BIT = 0x04
TOUR_DONE = 0x10
CUTSCENE = 0x7E02E4
D5_NORTH_Y = 0x1A00  # room $D5 (row D) north half
D5_SOUTH_Y = 0x1B00  # same room, south cabin
D5_ALCOVE_X = 0x0B60  # room $D5 (col 5, X base $0A00) east-half statue alcove
D5_WEST_X = 0x0A40    # west deck strip by the bookshelf (also Y < $60)
A4_BASE_Y = 0x1400   # room $A4 (row A, odd col) Y base
SPR_X, SPR_XH, SPR_Y, SPR_YH = 0x0D10, 0x0D30, 0x0D00, 0x0D20
SPR_CACHED_X, SPR_CACHED_Y = 0x0FD8, 0x0FDA
SPAWN_DYN = 0x1DF65D
GET_RANDOM_INT = 0x0DBA71
SHOW_MSG_UNCOND = 0x05E219
CROWS_MSG = 0x00BF
STOCK_SCROLL_X = 0x017A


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


class D7GalleonContent(unittest.TestCase):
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

    def fresh(self):
        f = Fixture(self.lib, self.rom, self.labels)
        self.addCleanup(f.close)
        return f

    def word(self, f, at):
        return f.get(at) | (f.get(at + 1) << 8)

    # 1. Crow's-nest cue -------------------------------------------------
    def crows(self, *, room=0xD5, y_low=0x40, base=D5_NORTH_Y, x=D5_ALCOVE_X,
              moving=0, indoors=1, flags=0x00):
        f = self.fresh()
        f.put(0x1B, indoors)
        f.word(0xA0, room)
        f.put(0x11, moving)
        f.put(0x14, 0)
        f.word(0x20, base | y_low)
        f.word(0x22, x)
        f.put(D7_FLAGS, flags)
        shown = []

        def show(fx):
            shown.append((fx.cpu.a & 0xFF) | ((fx.cpu.y & 0xFF) << 8))

        rc = run_until(f, self.sym("D7CrowsNest_FrameTick"), db=0x01,
                       jsl_stubs={SHOW_MSG_UNCOND: show})
        self.assertEqual(rc, "RETURN")
        return f, shown

    def test_crows_nest_cue_shows_existing_line_once(self):
        f, shown = self.crows()
        self.assertEqual(shown, [CROWS_MSG])
        self.assertEqual(f.get(D7_FLAGS) & CROWS_BIT, CROWS_BIT)
        f2, shown2 = self.crows(flags=CROWS_BIT)
        self.assertEqual(shown2, [], "second visit must stay quiet")

    def test_crows_nest_controls(self):
        for kw in ({"y_low": 0x80}, {"base": D5_SOUTH_Y}, {"x": D5_WEST_X},
                   {"room": 0xD6}, {"moving": 1}, {"indoors": 0}):
            with self.subTest(**kw):
                f, shown = self.crows(**kw)
                self.assertEqual(shown, [])
                self.assertEqual(f.get(D7_FLAGS), 0)

    # 2. Kydrog Phase 2 damage table ------------------------------------
    def test_kydrog_phase2_swords_deal_two_bombs_four(self):
        f = self.fresh()
        rc = run_until(f, self.sym("KydrogBoss_Set_Damage_Phase2"), db=0x30,
                       long_return=False)
        self.assertEqual(rc, "RETURN")
        table = [f.get(0x7F6CB0 + i) for i in range(16)]
        self.assertEqual(table[1:6], [2, 2, 2, 2, 2], "sword levels 1-5")
        self.assertEqual(table[8], 4, "bombs stay strong")
        self.assertEqual(table[0], 0)

    # 3. Boarding pan -----------------------------------------------------
    def overworld(self, f):
        f.put(0x1B, 0)
        f.put(0x10, 0x09)
        f.put(0x11, 0)
        f.word(0x8A, 0x38)
        f.word(0x22, 0x0200)  # stock stop-5 landing X
        f.word(0x20, 0x0F00)
        f.word(0xE2, STOCK_SCROLL_X)
        f.word(0xE0, STOCK_SCROLL_X)

    def test_pan_returns_to_stock_scroll_and_runs_once(self):
        f = self.fresh()
        self.overworld(f)
        self.assertEqual(run_until(f, self.sym("D7Galleon_OnBoatLoad"), db=0x00), "RETURN")
        self.assertEqual(f.get(self.sym("GalleonTour_Timer")), 0x78)
        tick = self.sym("D7Galleon_OverworldTick")
        peak = 0
        for i in range(0x78):
            self.assertEqual(run_until(f, tick, db=0x00), "RETURN")
            peak = max(peak, self.word(f, 0xE2))
            if i < 0x77:
                self.assertEqual(f.get(CUTSCENE), 1, f"input locked on pan frame {i}")
        self.assertEqual(f.get(CUTSCENE), 0, "input returned on the last frame")
        self.assertEqual(f.get(self.sym("GalleonTour_Timer")), 0)
        self.assertEqual(self.word(f, 0xE2), STOCK_SCROLL_X)
        self.assertEqual(self.word(f, 0xE0), STOCK_SCROLL_X)
        self.assertGreater(peak, STOCK_SCROLL_X)
        # Link X $0200 stays on screen through the pan (screen x 0..255).
        self.assertLessEqual(0x0200 - STOCK_SCROLL_X, 0xF0)
        self.assertGreaterEqual(0x0200 - peak, 0)
        self.assertEqual(f.get(D7_FLAGS) & TOUR_DONE, TOUR_DONE)
        # Re-load: no second pan.
        self.assertEqual(run_until(f, self.sym("D7Galleon_OnBoatLoad"), db=0x00), "RETURN")
        self.assertEqual(f.get(self.sym("GalleonTour_Timer")), 0)

    def test_pan_ignores_other_areas(self):
        f = self.fresh()
        self.overworld(f)
        f.word(0x8A, 0x30)
        f.put(self.sym("GalleonTour_Timer"), 0x78)
        self.assertEqual(run_until(f, self.sym("D7Galleon_OverworldTick"), db=0x00), "RETURN")
        self.assertEqual(f.get(self.sym("GalleonTour_Timer")), 0x78)
        self.assertEqual(self.word(f, 0xE2), STOCK_SCROLL_X)
        self.assertEqual(f.get(CUTSCENE), 0, "other areas never lock input")

    def test_pan_wram_is_outside_boat_marker_block(self):
        timer = self.sym("GalleonTour_Timer")
        self.assertEqual(timer, 0x7EDD98)
        self.assertNotIn(timer, range(0x7E1E70, 0x7E1F00), "Boat_Marker block")

    # 4. Kydrog add-spawn clamp -----------------------------------------
    def spawn_add(self, room_local_y):
        f = self.fresh()
        boss = 0
        add = 5
        f.word(SPR_CACHED_X, 0x0880)
        f.word(SPR_CACHED_Y, A4_BASE_Y + room_local_y)

        def rnd(fx):
            fx.cpu.a = (fx.cpu.a & 0xFF00) | 0x11  # not the 1-in-64 variant
            fx.cpu.z = False

        def spawn(fx):
            fx.cpu.y = add
            fx.cpu.n = False

        entry = self.sym("Sprite_Offspring_Spawn")
        f.cpu.x = boss
        rc = run_until(f, entry, db=entry >> 16, long_return=False,
                       jsl_stubs={GET_RANDOM_INT: rnd, SPAWN_DYN: spawn})
        self.assertEqual(rc, "RETURN")
        return f.get(SPR_Y + add) | (f.get(SPR_YH + add) << 8)

    def test_kydrog_adds_land_in_the_a4_arena(self):
        for local, want in ((0x0190, 0x0198), (0x01B0, 0x01A8), (0x0060, 0x0088), (0x0100, 0x0108)):
            with self.subTest(local=hex(local)):
                self.assertEqual(self.spawn_add(local), A4_BASE_Y + want)


if __name__ == "__main__":
    unittest.main()
