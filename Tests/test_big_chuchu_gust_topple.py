#!/usr/bin/env python3
"""Compiled 65816 LakeSNES tests for Big ChuChu Phase 2 Gust Jar inhale-topple."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT = TESTS_DIR.parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from _lakesnes_cache import find_lakesnes, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu  # noqa: E402
from test_mask_abilities_phase2 import (  # noqa: E402
    NmiDmaFixture,
    _parse_sym,
    _resolve_rom_and_sym,
    _run_until,
)

SPR_X = 0x0D10
SPR_XH = 0x0D30
SPR_Y = 0x0D00
SPR_YH = 0x0D20
SPR_XSPD = 0x0D50
SPR_YSPD = 0x0D40
SPR_MISC_E = 0x0EB0
SPR_MISC_F = 0x0EC0
SPR_MISC_G = 0x0ED0
SPR_TIMER_D = 0x0EE0
SPR_HEALTH = 0x0E50


class TestBigChuchuGustTopple(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom_path, cls.sym_path = _resolve_rom_and_sym()
        cls.rom = cls.rom_path.read_bytes()
        cls.syms = _parse_sym(cls.sym_path)
        cls.lib = load_lakesnes_lib(lakesnes=find_lakesnes(), root=ROOT, cpu_cls=Cpu)

    def _sym(self, name: str) -> int:
        addr = self.syms.get(f"Oracle_{name}", self.syms.get(name))
        self.assertIsNotNone(addr, f"Missing symbol {name}")
        return addr

    def make_fx(self) -> NmiDmaFixture:
        fx = NmiDmaFixture(self.lib, self.rom, self.syms)
        self.addCleanup(fx.close)
        return fx

    @staticmethod
    def _setup_chuchu(
        fx: NmiDmaFixture,
        lx: int,
        ly: int,
        cx: int,
        cy: int,
        *,
        state: int = 1,
        tier: int = 1,
        gdir: int = 6,
    ) -> None:
        fx.word(0x22, lx)
        fx.word(0x20, ly)
        fx.put(SPR_X, cx & 0xFF)
        fx.put(SPR_XH, cx >> 8)
        fx.put(SPR_Y, cy & 0xFF)
        fx.put(SPR_YH, cy >> 8)
        fx.put(0x0273, state)
        fx.put(0x0276, tier)
        fx.put(0x0277, gdir)
        fx.put(SPR_MISC_E, 0)
        fx.put(SPR_MISC_F, 0)
        fx.put(SPR_MISC_G, 0)
        fx.put(SPR_TIMER_D, 0x30)
        fx.put(SPR_HEALTH, 0x40)
        fx.put(0x012E, 0)

    def _call_chuchu(self, fx: NmiDmaFixture, sym_name: str, x: int = 0) -> bool:
        entry = self._sym(sym_name)
        long_ret = sym_name.endswith("_Long")
        res = _run_until(
            fx,
            entry,
            db=0x30,
            x=x,
            long_return=long_ret,
            jsl_stubs={
                self._sym("Sound_SetSfx2PanLong"): lambda f: f.put(0x012E, f.cpu.a & 0xFF),
            },
        )
        self.assertEqual(res, "RETURN")
        return bool(fx.cpu.c)

    def test_outside_cone_or_idle_gust_does_not_topple(self) -> None:
        fx = self.make_fx()
        # Facing Right ($06), ChuChu behind Link (Left) -> outside cone
        self._setup_chuchu(fx, 0x0120, 0x0100, 0x00F0, 0x0100, state=1, tier=1, gdir=6)
        fx.put(SPR_MISC_G, 4)
        for frame in range(8):
            fx.put(0x1A, frame)
            self.assertFalse(self._call_chuchu(fx, "BigChuchu_CheckGustInhale_Long"))
        self.assertLess(fx.get(SPR_MISC_G), 4)
        self.assertEqual(fx.get(SPR_MISC_E), 0)

        # Far outside >76px cone
        self._setup_chuchu(fx, 0x0100, 0x0100, 0x0160, 0x0100, state=1, tier=2, gdir=6)
        for frame in range(15):
            fx.put(0x1A, frame)
            self.assertFalse(self._call_chuchu(fx, "BigChuchu_CheckGustInhale_Long"))
        self.assertEqual(fx.get(SPR_MISC_E), 0)

    def test_sustained_inhale_tugs_and_topples_tier1_and_tier2_across_facings(self) -> None:
        cases = [
            # (facing, cx, cy, axis_addr, expect_delta_sign)
            (6, 0x0130, 0x0100, SPR_X, -1),  # Right: ChuChu at +$30 gets pulled left (-1)
            (4, 0x00D0, 0x0100, SPR_X, +1),  # Left:  ChuChu at -$30 gets pulled right (+1)
            (2, 0x0100, 0x0130, SPR_Y, -1),  # Down:  ChuChu at +$30 gets pulled up (-1)
            (0, 0x0100, 0x00D0, SPR_Y, +1),  # Up:    ChuChu at -$30 gets pulled down (+1)
        ]
        for gdir, cx, cy, coord_addr, sign in cases:
            for tier, expected_ticks in ((1, 18), (2, 10)):
                with self.subTest(gdir=gdir, tier=tier):
                    fx = self.make_fx()
                    self._setup_chuchu(fx, 0x0100, 0x0100, cx, cy, state=1, tier=tier, gdir=gdir)
                    start_coord = fx.get(coord_addr)
                    toppled_at = None
                    for tick in range(1, 25):
                        fx.put(0x1A, tick)
                        if self._call_chuchu(fx, "BigChuchu_CheckGustInhale_Long"):
                            toppled_at = tick
                            break
                    self.assertEqual(toppled_at, expected_ticks)
                    self.assertEqual(fx.get(SPR_MISC_E), 3)
                    self.assertEqual(fx.get(SPR_TIMER_D), 0x50)
                    self.assertEqual(fx.get(SPR_MISC_G), 0)
                    self.assertEqual(fx.get(0x012E), 0x21)
                    if sign > 0:
                        self.assertGreater(fx.get(coord_addr), start_coord)
                    else:
                        self.assertLess(fx.get(coord_addr), start_coord)

    def test_beat_swell_topple_aborts_imminent_lunge_or_blast(self) -> None:
        fx = self.make_fx()
        self._setup_chuchu(fx, 0x0100, 0x0100, 0x0128, 0x0100, state=1, tier=2, gdir=6)
        fx.put(SPR_MISC_E, 1)    # BeatSwell
        fx.put(SPR_MISC_F, 1)    # Next TimerD==0 would start lunge!
        fx.put(SPR_MISC_G, 9)    # 1 frame away from Tier-2 threshold (10)
        fx.put(SPR_TIMER_D, 0)   # Imminent attack trigger frame!
        fx.put(0x1A, 0)
        self._call_chuchu(fx, "BigChuchu_BeatSwell")
        self.assertEqual(fx.get(SPR_MISC_E), 3, "Must topple into BeatPunish instead of BeatLunge (2)")
        self.assertEqual(fx.get(SPR_TIMER_D), 0x50)


if __name__ == "__main__":
    unittest.main()
