#!/usr/bin/env python3
"""Compiled CPU checks for Discord #036 / D-30: spiked log Rollers ($5D-$60)
must draw beneath a Roc's Feather-airborne Link.

SpriteDraw_Roller ($058EE6) JSLs PutRollerBeneathLink after
Sprite_PrepOAMCoord. The vanilla defer it used to call only re-sorts when Link
is within 16 px of the log's left origin and sorts by ground Y, so a jumping
Link over the middle of the log, or still north of it mid-arc, got the log
drawn over him. Airborne Link on the log's floor now always takes OAM region B
(below Link); grounded Link keeps the vanilla defer.

Usage (matching build):
  OOS_TEST_ROM=cart.sfc OOS_TEST_SYM=cart.sym python3 Tests/test_roller_feather_oam.py
Optional unchanged control (proves the failing example on the old code):
  OOS_CONTROL_ROM=control.sfc OOS_CONTROL_SYM=control.sym
These are CPU fixtures, not earned play.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_d3_prison_cpu import CpuMachine, parse_symbols, resolve_sym  # noqa: E402
from _lakesnes_cache import load_lakesnes_lib  # noqa: E402

SLOT = 3
SPRITE_X = 0x0100
SPRITE_Y = 0x0100
REGION_BASES = (0x0030, 0x01D0, 0x0000, 0x0030, 0x0120, 0x0140)  # OAM_ResetRegionBases A-F
REGION_B = 0x01D0
REGION_C = 0x0000
SENTINEL_OAM = 0x0800 + 0x0040  # pointer PrepOAMCoord left from region D
ROLLER_DRAW_HOOK = 0x058EE6
SPRITE_DRAW_ROLLER = 0x058EE3
RTS_SENTINEL = 0x057000


def _load(rom_env: str, sym_env: str):
    rom = os.environ.get(rom_env)
    if not rom:
        return None
    path = Path(rom)
    sym = Path(os.environ.get(sym_env, str(path.with_suffix(".sym"))))
    return path.read_bytes(), parse_symbols(sym)


class RollerFeatherOamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cand = _load("OOS_TEST_ROM", "OOS_TEST_SYM")
        if cand is None:
            raise unittest.SkipTest("Set OOS_TEST_ROM and OOS_TEST_SYM to a matching build")
        cls.rom, cls.labels = cand
        cls.control = _load("OOS_CONTROL_ROM", "OOS_CONTROL_SYM")
        cls.lib = load_lakesnes_lib()

    # -- fixture -----------------------------------------------------------
    @staticmethod
    def seed_roller(m: CpuMachine, slot: int, x: int, y: int, *, floor: int = 0,
                    segments8: bool = True, horizontal: bool = True) -> None:
        m.put(0x0D10 + slot, x & 0xFF)
        m.put(0x0D30 + slot, x >> 8)
        m.put(0x0D00 + slot, y & 0xFF)
        m.put(0x0D20 + slot, y >> 8)
        m.put(0x0F70 + slot, 0)
        m.put(0x0F20 + slot, floor)
        m.put(0x0E40 + slot, 0x07)          # 8 OAM entries
        # $0DC0 bit 1: horizontal log ($5D/$5E move vertically), frame 0
        m.put(0x0DC0 + slot, 0x02 if horizontal else 0x00)
        m.put(0x0D80 + slot, 1 if segments8 else 0)
        m.put(0x0F50 + slot, 0x0B)
        m.put(0x0B89 + slot, 0x30)
        m.put(0x0F60 + slot, 0)

    def seed(self, m: CpuMachine, *, link_x: int, link_y: int, z: int, jumping: int,
             link_floor: int = 0, sprite_floor: int = 0, segments8: bool = True,
             horizontal: bool = True) -> None:
        for i, base in enumerate(REGION_BASES):
            m.word(0x0FE0 + 2 * i, base)
            m.put(0x0FEC + i, 0)
        m.word(0x90, SENTINEL_OAM)
        m.word(0x92, 0x0A20 + (0x0040 >> 2))
        self.seed_roller(m, SLOT, SPRITE_X, SPRITE_Y, floor=sprite_floor,
                         segments8=segments8, horizontal=horizontal)
        m.word(0x0FD8, SPRITE_X)
        m.word(0x0FDA, SPRITE_Y)
        m.word(0xE2, 0x0080)
        m.word(0xE8, 0x0080)
        m.put(0xEE, link_floor)
        m.word(0x22, link_x)
        m.word(0x20, link_y)
        m.word(0x24, z)
        m.put(0x4D, jumping)

    def hook(self, rom, labels, **state):
        m = CpuMachine(self.lib, rom, labels)
        try:
            self.seed(m, **state)
            entry = resolve_sym(labels, "PutRollerBeneathLink")
            m.run(entry, p=0x30, db=0x05, x=SLOT, y=0x55, a=0x00)
            out = {
                "oam": m.get16(0x90),
                "a": m.cpu.a & 0xFF,
                "x": m.cpu.x,
                "db": m.cpu.db,
                "sp": m.cpu.sp,
                "b_used": m.get16(0x0FE2) - REGION_B,
                "bad": list(m.bad_writes),
                "mmio": list(m.mmio_writes),
            }
            return out
        finally:
            m.close()

    def run_both(self, **state):
        cand = self.hook(self.rom, self.labels, **state)
        ctrl = self.hook(*self.control, **state) if self.control else None
        return cand, ctrl

    def assert_contract(self, out, a=0x04):
        self.assertEqual(out["a"], a, "must replay LDA $0DC0,X : ASL A")
        self.assertEqual((out["x"], out["db"], out["sp"]), (SLOT, 0x05, 0x1FFF))
        self.assertFalse(out["bad"])
        self.assertFalse(out["mmio"])

    # -- hook entry -----------------------------------------------------------
    def test_hook_site_jsls_put_roller_beneath_link(self):
        target = resolve_sym(self.labels, "PutRollerBeneathLink")
        pc = ((ROLLER_DRAW_HOOK >> 16) & 0x7F) << 15 | (ROLLER_DRAW_HOOK & 0x7FFF)
        self.assertEqual(self.rom[pc], 0x22)
        self.assertEqual(int.from_bytes(self.rom[pc + 1:pc + 4], "little"), target)

    # -- failing examples on the old code -------------------------------------
    def test_airborne_over_middle_of_log_draws_below_link(self):
        # Link jumping across the log 64 px right of its origin (outside the
        # vanilla 16 px window), ground Y level with the log.
        cand, ctrl = self.run_both(link_x=SPRITE_X + 0x40, link_y=SPRITE_Y - 8, z=0x0010, jumping=2)
        self.assert_contract(cand)
        self.assertEqual(cand["oam"], 0x0800 + REGION_B)
        self.assertEqual(cand["b_used"], 32)
        if ctrl:
            self.assertEqual(ctrl["oam"], SENTINEL_OAM, "control should keep the above-Link region")

    def test_airborne_north_of_log_mid_arc_draws_below_link(self):
        # Link at the log's origin, still north of it while airborne: the
        # vanilla Y-sort puts the log in region C (above Link).
        cand, ctrl = self.run_both(link_x=SPRITE_X, link_y=SPRITE_Y - 0x10, z=0x0012, jumping=2)
        self.assert_contract(cand)
        self.assertEqual(cand["oam"], 0x0800 + REGION_B)
        if ctrl:
            self.assertEqual(ctrl["oam"], 0x0800 + REGION_C, "control should pick region C (above Link)")

    def test_four_segment_log_also_below_airborne_link(self):
        cand, _ = self.run_both(link_x=SPRITE_X + 0x30, link_y=SPRITE_Y, z=0x0008, jumping=2,
                                segments8=False)
        self.assert_contract(cand)
        self.assertEqual(cand["oam"], 0x0800 + REGION_B)

    # -- unchanged controls -----------------------------------------------
    def test_grounded_link_keeps_vanilla_defer(self):
        cases = (
            (SPRITE_X + 0x40, SPRITE_Y - 8, SENTINEL_OAM),     # far right: no re-sort
            (SPRITE_X, SPRITE_Y - 0x10, 0x0800 + REGION_C),    # log south of Link: above
            (SPRITE_X, SPRITE_Y + 0x10, 0x0800 + REGION_B),    # log north of Link: below
        )
        for link_x, link_y, expected in cases:
            for jumping, z in ((0, 0xFFFF), (2, 0xFFFF), (1, 0x0000)):
                with self.subTest(x=link_x, y=link_y, jumping=jumping, z=z):
                    cand, ctrl = self.run_both(link_x=link_x, link_y=link_y, z=z, jumping=jumping)
                    self.assert_contract(cand)
                    self.assertEqual(cand["oam"], expected)
                    if ctrl:
                        self.assertEqual(ctrl["oam"], cand["oam"])

    def test_airborne_on_other_floor_keeps_vanilla(self):
        cand, ctrl = self.run_both(link_x=SPRITE_X + 0x40, link_y=SPRITE_Y, z=0x0010, jumping=2,
                                   link_floor=1, sprite_floor=0)
        self.assert_contract(cand)
        self.assertEqual(cand["oam"], SENTINEL_OAM)
        if ctrl:
            self.assertEqual(ctrl["oam"], cand["oam"])

    def test_airborne_far_from_log_keeps_vanilla(self):
        # Airborne but 0xA0 px right of the log: not over it, so no re-sort.
        # (0x100 would alias: the vanilla defer compares only the low byte.)
        cand, ctrl = self.run_both(link_x=SPRITE_X + 0xA0, link_y=SPRITE_Y, z=0x0010, jumping=2)
        self.assert_contract(cand)
        self.assertEqual(cand["oam"], SENTINEL_OAM)
        if ctrl:
            self.assertEqual(ctrl["oam"], cand["oam"])

    def test_span_edges_follow_segment_count(self):
        # Along the log: [-16, len + 16) px from the origin; len = 64 or 128.
        for segments8, length in ((False, 64), (True, 128)):
            for dx, over in ((-17, False), (-16, True), (length + 15, True), (length + 16, False)):
                with self.subTest(segments8=segments8, dx=dx):
                    cand, _ = self.run_both(link_x=SPRITE_X + dx, link_y=SPRITE_Y - 8, z=0x0010,
                                            jumping=2, segments8=segments8)
                    self.assert_contract(cand)
                    self.assertEqual(cand["oam"], 0x0800 + REGION_B if over else SENTINEL_OAM)

    def test_vertical_log_uses_y_span(self):
        # $5F/$60 logs lie vertically: Link must be within 16 px of the log's X
        # and anywhere along its 128 px height.
        cand, _ = self.run_both(link_x=SPRITE_X + 4, link_y=SPRITE_Y + 0x60, z=0x0010,
                                jumping=2, horizontal=False)
        self.assert_contract(cand, a=0x00)
        self.assertEqual(cand["oam"], 0x0800 + REGION_B)
        cand, _ = self.run_both(link_x=SPRITE_X + 0x40, link_y=SPRITE_Y + 0x60, z=0x0010,
                                jumping=2, horizontal=False)
        self.assertEqual(cand["oam"], SENTINEL_OAM)

    # -- several logs in one frame (opus-verifier #186) -------------------------
    def frame(self, rollers, *, link_x, link_y, region_a_used=None):
        """Run the hook for each (slot, x, y, own_oam) in one frame; return $90 per slot."""
        m = CpuMachine(self.lib, self.rom, self.labels)
        try:
            self.seed(m, link_x=link_x, link_y=link_y, z=0x0010, jumping=2)
            if region_a_used is not None:
                m.word(0x0FE0, region_a_used)
            entry = resolve_sym(self.labels, "PutRollerBeneathLink")
            out = {}
            for slot, x, y, own in rollers:
                self.seed_roller(m, slot, x, y)
                m.word(0x90, own)  # this slot's window from Sprite_TimersAndOAM
                m.run(entry, p=0x30, db=0x05, x=slot, y=0x55, a=0x00)
                self.assertEqual((m.cpu.x, m.cpu.db, m.cpu.sp), (slot, 0x05, 0x1FFF))
                self.assertFalse(m.bad_writes)
                out[slot] = m.get16(0x90)
            out["b_end"] = m.get16(0x0FE2)
            out["a_end"] = m.get16(0x0FE0)
            return out
        finally:
            m.close()

    def test_two_logs_under_airborne_link_never_share_or_spill(self):
        # Both logs under Link, region A nearly full: log 1 takes region B,
        # log 2 does not fit in the 16 B left and keeps its own slots.
        for a_used in (None, 0x0160):
            with self.subTest(region_a_used=a_used):
                out = self.frame(((3, SPRITE_X, SPRITE_Y, 0x0800 + 0x0040),
                                  (4, SPRITE_X, SPRITE_Y + 0x10, 0x0800 + 0x0060)),
                                 link_x=SPRITE_X + 0x20, link_y=SPRITE_Y, region_a_used=a_used)
                self.assertEqual(out[3], 0x0800 + REGION_B)
                self.assertEqual(out[4], 0x0800 + 0x0060)
                self.assertEqual(out["b_end"], REGION_B + 32)
                self.assertEqual(out["a_end"], a_used if a_used is not None else REGION_BASES[0])

    def test_only_the_log_under_link_takes_region_b(self):
        # Link over log 2 only: log 1 (far left) keeps the vanilla path even
        # though it is drawn first.
        out = self.frame(((3, SPRITE_X, SPRITE_Y, 0x0800 + 0x0040),
                          (4, SPRITE_X + 0x100, SPRITE_Y, 0x0800 + 0x0060)),
                         link_x=SPRITE_X + 0x120, link_y=SPRITE_Y - 8)
        self.assertEqual(out[3], 0x0800 + 0x0040)
        self.assertEqual(out[4], 0x0800 + REGION_B)
        self.assertEqual(out["b_end"], REGION_B + 32)

    # -- end to end through vanilla SpriteDraw_Roller ------------------------
    def draw(self, rom, labels, **state):
        m = CpuMachine(self.lib, rom, labels)
        try:
            self.seed(m, **state)
            m.run(SPRITE_DRAW_ROLLER, p=0x30, db=0x05, x=SLOT, long_return=False,
                  stop_addrs={RTS_SENTINEL}, max_steps=6000)
            oam = bytes(m.ram[0x0800:0x0A00])
            return m, oam
        except Exception:
            m.close()
            raise

    def test_draw_writes_eight_segments_into_region_b_when_airborne(self):
        m, oam = self.draw(self.rom, self.labels, link_x=SPRITE_X + 0x40, link_y=SPRITE_Y - 8,
                           z=0x0010, jumping=2)
        try:
            self.assertEqual(m.cpu.x, SLOT)
            self.assertFalse(m.bad_writes)
            written = sorted({a - 0x7E0800 for a, _ in m.writes if 0x7E0800 <= a < 0x7E0A00})
            self.assertTrue(written)
            self.assertEqual(min(written), REGION_B)
            self.assertEqual(max(written), REGION_B + 8 * 4 - 1)
            # The vanilla loop walks segments from the far end back to the origin.
            xs = [oam[REGION_B + 4 * i] for i in range(8)]
            self.assertEqual(xs, [(0x80 + 16 * i) & 0xFF for i in reversed(range(8))])
        finally:
            m.close()
        if self.control:
            m, _ = self.draw(*self.control, link_x=SPRITE_X + 0x40, link_y=SPRITE_Y - 8,
                             z=0x0010, jumping=2)
            try:
                written = sorted({a - 0x7E0800 for a, _ in m.writes if 0x7E0800 <= a < 0x7E0A00})
                self.assertEqual(min(written), SENTINEL_OAM - 0x0800,
                                 "control keeps the log in the above-Link region")
            finally:
                m.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
