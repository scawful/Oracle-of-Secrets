#!/usr/bin/env python3
"""Gauntlet shim: the vanilla kill-frame OAM write is counted, every other overrun still fails.

The hit that kills a sprite runs inside Sprite_TimersAndOAM after the window was sized from
$0E40 ($0683F5-$068413). It then adds 4 (state 6, NormalMob_TimeToDie $06F10B) or 2 (state 7
burn, $06EEEC) to $0E40, and the sprite draws once more with the bigger count: its shadow
($06DCA5) lands up to that many slots past its window. Vanilla Bari/Crab/Stalfos/Pokey do it
too (reviews/f6_shadow_oam_review.md option A). The shim reports it as a kill-frame write
and tripwires.py counts it as `oam_kill_frame_overrun` instead of failing the run.

Classifier cases need only the compiled shim. ROM cases run the real compiled ROM in the shim
(`gauntlet_debug_call_long` on Sprite_ExecuteSingle_long $0684DA with synthetic WRAM, as in
the F6 test) and need OOS_F6_ROM: a pre-F6-fix build such as the F6 review's before.sfc
(e4763e80..., source aef60a40d). No savestate, battery or ROM write is used.
"""
from __future__ import annotations

import ctypes as C
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "QA"))

import lakesnes_gauntlet as lg  # noqa: E402
import tripwires as tw  # noqa: E402

ROM_PATH: Path | None = Path(os.environ["OOS_F6_ROM"]) if os.environ.get("OOS_F6_ROM") else None

SPRITE_EXECUTE_SINGLE_LONG = 0x0684DA
NBR_TILES_TABLE = 0x0DB080
SHADOW_STA_PC = 0x06DCA5
TIMERS_AND_OAM_REGION_A = 0x068416  # JSL return of SpriteDraw_AllocateOAMFromRegionA
HELMET_CHUCHU = 0x05
PUFFSTOOL = 0xB1
BUSINESS_SCRUB = 0x14
SLOT = 3

STAT_FIELDS = (
    "oam_alloc_overrun_pc", "oam_alloc_overrun_addr", "oam_alloc_overrun_base",
    "oam_alloc_overrun_size", "oam_alloc_overrun_sprite", "oam_alloc_overrun_e40",
    "oam_alloc_overrun_caller", "oam_alloc_overrun_state", "oam_kill_frame_pc",
    "oam_kill_frame_addr", "oam_kill_frame_base", "oam_kill_frame_size", "oam_kill_frame_sprite",
    "oam_kill_frame_e40", "oam_kill_frame_state", "oam_kill_frame_slots",
)


def lorom(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def snapshot(stats: lg.GauntletFrameStats, frame: int = 2) -> tw.FrameSnapshot:
    return tw.FrameSnapshot(frame=frame, module=0x07, room=0x1A,
                            **{name: int(getattr(stats, name)) for name in STAT_FIELDS})


def judge(stats: lg.GauntletFrameStats) -> tuple[tw.TripwireHit | None, tw.TripwireMonitor]:
    mon = tw.TripwireMonitor(tw.TripwireConfig(enable_oam_alloc_overrun=True))
    mon.check_frame(tw.FrameSnapshot(frame=1, module=0x07))
    return mon.check_frame(snapshot(stats)), mon


class KillFrameClassifierTests(unittest.TestCase):
    """gauntlet_oam_kill_frame_match(state, e40, window_bytes, store_slot, caller, same_slot)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = lg.compile_shim()

    def match(self, state, e40, size, store_slot, caller=TIMERS_AND_OAM_REGION_A, same_slot=1) -> bool:
        return bool(self.lib.gauntlet_oam_kill_frame_match(state, e40, size, store_slot, caller, same_slot))

    def test_sword_kill_shadow_four_slots_past_is_counted(self) -> None:
        # F6: window $0800+32 (8 slots, $0E40 was 7), kill -> $0B, shadow at slot 11.
        self.assertTrue(self.match(6, 0x0B, 32, 11))
        self.assertTrue(self.match(6, 0x0B, 32, 8))
        self.assertTrue(self.match(6, 0x8B, 32, 11), "high $0E40 bits are not part of the count")
        self.assertTrue(self.match(6, 0x0B, 32, 11, caller=0x868416), "FastROM mirror caller")
        self.assertTrue(self.match(6, 0x0B, 32, 11, caller=0x068410), "region D window")
        self.assertTrue(self.match(6, 0x0B, 32, 11, caller=0x06840A), "region F window")

    def test_burn_kill_two_slots_past_is_counted(self) -> None:
        self.assertTrue(self.match(7, 0x09, 32, 9))

    def test_live_state_with_kill_geometry_still_fails(self) -> None:
        for state in (0x09, 0x08, 0x05, 0x0A, 0x00):
            self.assertFalse(self.match(state, 0x0B, 32, 11), f"state {state:#x}")

    def test_more_than_the_kill_increment_still_fails(self) -> None:
        self.assertFalse(self.match(6, 0x0B, 32, 12), "5 slots past (state 6)")
        self.assertFalse(self.match(7, 0x09, 32, 10), "3 slots past (state 7)")
        self.assertFalse(self.match(6, 0x0C, 32, 12), "$0E40 grew by 5, not the kill's 4")

    def test_window_not_sized_from_the_pre_kill_count_still_fails(self) -> None:
        self.assertFalse(self.match(6, 0x03, 4, 1), "OctorokStone-like: 1-slot window, $0E40=3")
        self.assertFalse(self.match(6, 0x0A, 32, 10), "$0E40 grew by 3")
        self.assertFalse(self.match(7, 0x0B, 32, 9), "burn with a sword-kill count")

    def test_foreign_window_or_other_sprite_still_fails(self) -> None:
        self.assertFalse(self.match(6, 0x0B, 32, 11, caller=0x30CE00), "custom allocation")
        self.assertFalse(self.match(6, 0x0B, 32, 11, same_slot=0), "window of another slot")
        self.assertFalse(self.match(6, 0x0B, 30, 11), "window not a multiple of 4 bytes")
        self.assertFalse(self.match(6, 0x0B, 32, 7), "inside the window is not an overrun")


@unittest.skipUnless(ROM_PATH and ROM_PATH.exists(), "set OOS_F6_ROM to a pre-F6-fix build (before.sfc)")
class KillFrameRomTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = lg.compile_shim()
        cls.rom = ROM_PATH.read_bytes()
        cls.ctx = cls.lib.gauntlet_create()
        buf = (C.c_uint8 * len(cls.rom)).from_buffer_copy(cls.rom)
        assert cls.lib.gauntlet_load_rom(cls.ctx, buf, len(cls.rom))
        cls.lib.gauntlet_reset(cls.ctx, 1)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.lib.gauntlet_destroy(cls.ctx)

    def w(self, addr: int, val: int) -> None:
        self.lib.gauntlet_write_wram8(self.ctx, addr, val & 0xFF)

    def r(self, addr: int) -> int:
        return self.lib.gauntlet_read_wram8(self.ctx, addr)

    def call(self, typ: int, *, state: int = 9, e40: int | None = None, setup=()) -> lg.GauntletFrameStats:
        C.memset(self.lib.gauntlet_wram_ptr(self.ctx), 0, 0x20000)
        self.w(0x0E20 + SLOT, typ)
        self.w(0x0DD0 + SLOT, state)
        self.w(0x0E40 + SLOT, (self.rom[lorom(NBR_TILES_TABLE) + typ] & 0x1F) if e40 is None else e40)
        self.w(0x0D00 + SLOT, 0x80)
        self.w(0x0D10 + SLOT, 0x80)
        self.w(0x0FA0, SLOT)
        for addr, val in setup:
            self.w(addr, val)
        st = lg.GauntletFrameStats()
        ops = self.lib.gauntlet_debug_call_long(self.ctx, SPRITE_EXECUTE_SINGLE_LONG, SLOT, 0x00, 400000, C.byref(st))
        self.assertGreater(ops, 0, f"type ${typ:02X}: Sprite_ExecuteSingle_long did not return")
        return st

    def kill(self, typ: int, damage: int) -> lg.GauntletFrameStats:
        # Hit timer $18: Sprite_TimersAndOAM calls Sprite_HandleSpecialHits this frame.
        return self.call(typ, setup=((0x0EF0 + SLOT, 0x18), (0x0CE2 + SLOT, damage)))

    def assert_counted(self, typ: int, st: lg.GauntletFrameStats, state: int, inc: int) -> None:
        base_e40 = self.rom[lorom(NBR_TILES_TABLE) + typ] & 0x1F
        self.assertEqual(self.r(0x0DD0 + SLOT), state, "precondition: the hit killed the sprite")
        self.assertEqual(self.r(0x0E40 + SLOT), base_e40 + inc, "precondition: kill increment")
        self.assertEqual(st.oam_alloc_overrun_pc, 0, "kill-frame write must not be a hard overrun")
        self.assertEqual(st.oam_kill_frame_slots, 1 << SLOT)
        self.assertEqual(st.oam_kill_frame_pc & 0x7FFFFF, SHADOW_STA_PC)
        self.assertEqual(st.oam_kill_frame_state, state)
        self.assertEqual(st.oam_kill_frame_sprite, (typ << 8) | SLOT)
        self.assertEqual(st.oam_kill_frame_base, 0x0800)
        self.assertEqual(st.oam_kill_frame_size, (base_e40 + 1) * 4)
        self.assertEqual(st.oam_kill_frame_addr, 0x0800 + (base_e40 + inc) * 4)
        hit, mon = judge(st)
        self.assertIsNone(hit)
        summary = tw.receipt_summary(mon)[tw.OAM_KILL_FRAME_OVERRUN]
        self.assertEqual(summary["count"], 1)
        self.assertEqual(summary["first"]["sprite_type"], typ)
        self.assertEqual(summary["first"]["slots_past"], inc)
        self.assertTrue(summary["first"]["shadow_routine"])
        with mock.patch.dict(os.environ, {"OOS_TRIPWIRE_OAM_KILL_FRAME_STRICT": "1"}):
            strict = tw.TripwireMonitor(tw.TripwireConfig(enable_oam_alloc_overrun=True))
        strict.check_frame(tw.FrameSnapshot(frame=1, module=0x07))
        strict_hit = strict.check_frame(snapshot(st))
        self.assertIsNotNone(strict_hit, "strict mode keeps the old hard failure")
        self.assertEqual(strict_hit.name, tw.TRIPWIRE_OAM_ALLOC_OVERRUN)

    def test_f6_helmet_chuchu_sword_kill_is_counted(self) -> None:
        self.assert_counted(HELMET_CHUCHU, self.kill(HELMET_CHUCHU, 1), state=6, inc=4)

    def test_f6b_puffstool_sword_kill_is_counted(self) -> None:
        self.assert_counted(PUFFSTOOL, self.kill(PUFFSTOOL, 1), state=6, inc=4)

    def test_fire_rod_burn_kill_is_counted(self) -> None:
        # $0CE2 = $FD: state 7 and $0E40 += 2 ($06EEE2-$06EEF1).
        for typ in (HELMET_CHUCHU, PUFFSTOOL):
            self.assert_counted(typ, self.kill(typ, 0xFD), state=7, inc=2)

    def test_row532_peashot_spawn_frame_overrun_still_fails(self) -> None:
        # Business Scrub PeaShot (subtype 1, SprNbrOAM 1 -> 8-byte window) drawn at
        # SprFrame 0 (3 body tiles) before Main sets frame 10: a real Oracle overrun.
        peashot = ((0x0E30 + SLOT, 1), (0x0D80 + SLOT, 6), (0x0D90 + SLOT, 0))
        st = self.call(BUSINESS_SCRUB, e40=1, setup=peashot)
        self.assertNotEqual(st.oam_alloc_overrun_pc, 0)
        self.assertEqual(st.oam_alloc_overrun_state, 9)
        self.assertEqual(st.oam_alloc_overrun_size, 8)
        self.assertEqual(st.oam_alloc_overrun_caller & 0x7FFFFF, TIMERS_AND_OAM_REGION_A)
        self.assertEqual(st.oam_kill_frame_slots, 0)
        hit, mon = judge(st)
        self.assertIsNotNone(hit)
        self.assertEqual(hit.name, tw.TRIPWIRE_OAM_ALLOC_OVERRUN)
        self.assertEqual(hit.details["state"], 9)
        self.assertEqual(tw.receipt_summary(mon)[tw.OAM_KILL_FRAME_OVERRUN]["count"], 0)

    def test_control_peashot_frame_10_and_live_chuchu_are_clean(self) -> None:
        peashot = ((0x0E30 + SLOT, 1), (0x0D80 + SLOT, 6), (0x0D90 + SLOT, 10))
        for st in (self.call(BUSINESS_SCRUB, e40=1, setup=peashot), self.call(HELMET_CHUCHU)):
            self.assertEqual(st.oam_alloc_overrun_pc, 0)
            self.assertEqual(st.oam_kill_frame_slots, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
