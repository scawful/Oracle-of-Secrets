#!/usr/bin/env python3
"""Gauntlet shim: the vanilla absorbable shadow OAM write (F6c) is counted, not failed.

While a fresh drop's $0E10 timer runs (Sprite_SpawnSecret $0682CE sets $30 for every
pot/bush/rock secret), SpriteDraw_Absorbable ($06D247-$06D24E) re-allocates a fixed
12 bytes (3 slots) from region C, so the drop draws above Link. The numeral draw
(.draw_special_char) fills those 3 slots and then JMPs to SpriteDraw_Shadow, which
stores at slot ($0E40 & $1F) ($06DC9B-$06DCA5). For bomb and arrow refills ($DC-$DE,
$E1, $E2) $0E40 = $83, so the shadow lands at slot 3, one slot past the window, every
frame for 48 frames. Vanilla ALTTP (US) has the same bytes on this whole path; the only
Oracle change is Items/bombchu_pickup.asm at $06D257, which replays the vanilla code
for everything but an owned $DD.

Classifier and monitor cases need only the compiled shim. ROM cases call
Sprite_ExecuteSingle_long ($0684DA) on a real ROM through `gauntlet_debug_call_long`
with synthetic WRAM (as test_oam_kill_frame_tripwire.py does). They run on:
  OOS_F6C_ROM      an Oracle cart (default: the integrated v4 r1 cart, if present)
  OOS_VANILLA_ROM  a US ALTTP ROM (default: ~/src/hobby/yaze/roms/alttp_vanilla.sfc)
No savestate, battery or ROM write is used.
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


def _rom(env: str, default: Path) -> Path | None:
    path = Path(os.environ[env]) if os.environ.get(env) else default
    return path if path.is_file() else None


ORACLE_ROM = _rom("OOS_F6C_ROM", Path.home() / "src/hobby/oracle-of-secrets-scratch/integrated-v4-1214/integrated-v4.r1.sfc")
VANILLA_ROM = _rom("OOS_VANILLA_ROM", Path.home() / "src/hobby/yaze/roms/alttp_vanilla.sfc")

SPRITE_EXECUTE_SINGLE_LONG = 0x0684DA
REGION_BASES = 0x0683C7  # OAM_ResetRegionBases .addresses (A, B, C, D, E, F)
ABSORBABLE_REGION_C = 0x06D251  # JSL return of SpriteDraw_AllocateOAMFromRegionC in SpriteDraw_Absorbable
SHADOW_START, SHADOW_END = 0x06DC64, 0x06DCEE
BOMB_REFILL_1, BOMB_REFILL_4, ARROW_REFILL_5, HEART, GREEN_RUPEE = 0xDC, 0xDD, 0xE1, 0xD8, 0xD9
SLOT = 14  # the F6c slot (slot 15 held the lifted pot)

STAT_FIELDS = (
    "oam_alloc_overrun_pc", "oam_alloc_overrun_addr", "oam_alloc_overrun_base",
    "oam_alloc_overrun_size", "oam_alloc_overrun_sprite", "oam_alloc_overrun_e40",
    "oam_alloc_overrun_caller", "oam_alloc_overrun_state", "oam_kill_frame_slots",
    "oam_absorb_shadow_pc", "oam_absorb_shadow_addr", "oam_absorb_shadow_base",
    "oam_absorb_shadow_size", "oam_absorb_shadow_sprite", "oam_absorb_shadow_e40",
    "oam_absorb_shadow_state", "oam_absorb_shadow_slots",
)


def lorom(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def snapshot(stats: lg.GauntletFrameStats, frame: int = 2) -> tw.FrameSnapshot:
    return tw.FrameSnapshot(frame=frame, module=0x07, room=0x1A,
                            **{name: int(getattr(stats, name)) for name in STAT_FIELDS})


def monitor(strict: bool = False) -> tw.TripwireMonitor:
    env = {"OOS_TRIPWIRE_OAM_ABSORB_SHADOW_STRICT": "1"} if strict else {}
    with mock.patch.dict(os.environ, env):
        if not strict:
            os.environ.pop("OOS_TRIPWIRE_OAM_ABSORB_SHADOW_STRICT", None)
        mon = tw.TripwireMonitor(tw.TripwireConfig(enable_oam_alloc_overrun=True))
    mon.check_frame(tw.FrameSnapshot(frame=1, module=0x07))
    return mon


# F6c as recorded (a22 f89862): window $0800+12 from $06D251, $DC slot 14, $0E40=$83,
# no-offset shadow path (first store $06DCA5 at Y=12 -> $080C).
F6C = dict(oam_absorb_shadow_pc=0x06DCA5, oam_absorb_shadow_addr=0x080C, oam_absorb_shadow_base=0x0800,
           oam_absorb_shadow_size=12, oam_absorb_shadow_sprite=(BOMB_REFILL_1 << 8) | SLOT,
           oam_absorb_shadow_e40=0x83, oam_absorb_shadow_state=9, oam_absorb_shadow_slots=1 << SLOT)


class AbsorbShadowClassifierTests(unittest.TestCase):
    """gauntlet_oam_absorb_shadow_match(type, e40, base, size, store_slot, caller, same_slot, pc)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = lg.compile_shim()

    def match(self, typ=BOMB_REFILL_1, e40=0x83, base=0, size=12, store_slot=3, caller=ABSORBABLE_REGION_C,
              same_slot=1, pc=0x06DCA5) -> bool:
        return bool(self.lib.gauntlet_oam_absorb_shadow_match(typ, e40, base, size, store_slot, caller, same_slot, pc))

    def test_f6c_bomb_drop_shadow_one_slot_past_is_counted(self) -> None:
        self.assertTrue(self.match())
        for pc in (SHADOW_START, 0x06DCB4, 0x06DCCC, 0x06DCD2, 0x06DCEC, SHADOW_END):
            self.assertTrue(self.match(pc=pc), f"shadow store at ${pc:06X}")
        for typ in (0xDD, 0xDE, 0xE1, 0xE2):
            self.assertTrue(self.match(typ=typ), f"type ${typ:02X}")
        self.assertTrue(self.match(caller=0x86D251), "FastROM mirror caller")
        self.assertTrue(self.match(base=0x20), "last window that keeps slot 3 inside region C")

    def test_shadow_reaching_region_a_still_fails(self) -> None:
        # Region C window at $0824: slot 3 is $0830, region A's first slot (another sprite's).
        self.assertFalse(self.match(base=0x24))

    def test_other_windows_stores_and_sprites_still_fail(self) -> None:
        self.assertFalse(self.match(caller=0x068416), "Sprite_TimersAndOAM region A window")
        self.assertFalse(self.match(size=16), "not the fixed 12-byte absorbable window")
        self.assertFalse(self.match(store_slot=4), "two slots past")
        self.assertFalse(self.match(e40=0x84), "$0E40 count 4 is not a vanilla absorbable")
        self.assertFalse(self.match(typ=0xE7), "not an absorbable type")
        self.assertFalse(self.match(typ=0x05), "Helmet ChuChu")
        self.assertFalse(self.match(same_slot=0), "window of another sprite slot")
        self.assertFalse(self.match(pc=0x06D322), "numeral draw store, not the shadow")
        self.assertFalse(self.match(pc=0x2BBA40), "Oracle code store")


class AbsorbShadowMonitorTests(unittest.TestCase):
    def test_f6c_is_counted_not_failed(self) -> None:
        mon = monitor()
        self.assertFalse(mon.config.oam_absorb_shadow_strict)
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=2, module=0x07, room=0x1A, **F6C)))
        self.assertIsNone(mon.check_frame(tw.FrameSnapshot(frame=3, module=0x07, room=0x1A, **F6C)))
        self.assertFalse(mon.tripped)
        summary = tw.receipt_summary(mon)[tw.OAM_ABSORB_SHADOW_OVERRUN]
        self.assertEqual((summary["count"], summary["frames"]), (2, 2))
        self.assertEqual(summary["first"]["sprite_type"], BOMB_REFILL_1)
        self.assertEqual(summary["first"]["addr"], "$080C")
        self.assertEqual(tw.receipt_summary(mon)[tw.OAM_KILL_FRAME_OVERRUN]["count"], 0)

    def test_strict_mode_restores_the_failure(self) -> None:
        mon = monitor(strict=True)
        hit = mon.check_frame(tw.FrameSnapshot(frame=2, module=0x07, room=0x1A, **F6C))
        self.assertIsNotNone(hit)
        self.assertEqual(hit.name, tw.TRIPWIRE_OAM_ALLOC_OVERRUN)
        self.assertTrue(hit.details["absorb_shadow"])

    def test_hard_overrun_in_the_same_frame_still_fails(self) -> None:
        hard = dict(oam_alloc_overrun_pc=0x06DCA5, oam_alloc_overrun_addr=0x0830, oam_alloc_overrun_base=0x0824,
                    oam_alloc_overrun_size=12, oam_alloc_overrun_sprite=(BOMB_REFILL_1 << 8) | 13,
                    oam_alloc_overrun_e40=0x83, oam_alloc_overrun_caller=ABSORBABLE_REGION_C)
        hit = monitor().check_frame(tw.FrameSnapshot(frame=2, module=0x07, **F6C, **hard))
        self.assertIsNotNone(hit)
        self.assertEqual(hit.name, tw.TRIPWIRE_OAM_ALLOC_OVERRUN)


class _RomCase:
    rom_path: Path | None = None

    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = lg.compile_shim()
        cls.rom = cls.rom_path.read_bytes()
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

    def call(self, typ: int, *, timer: int = 0x30, region_c: int | None = None) -> lg.GauntletFrameStats:
        """One Sprite_ExecuteSingle_long for a live drop in SLOT, on screen, region bases as at frame start."""
        C.memset(self.lib.gauntlet_wram_ptr(self.ctx), 0, 0x20000)
        bases = self.rom[lorom(REGION_BASES):lorom(REGION_BASES) + 12]
        for i, b in enumerate(bases):
            self.w(0x0FE0 + i, b)
        if region_c is not None:
            self.w(0x0FE4, region_c)
        self.w(0x0E20 + SLOT, typ)
        self.w(0x0DD0 + SLOT, 9)
        self.w(0x0E40 + SLOT, self.rom[lorom(0x0DB080) + typ])
        self.w(0x0E10 + SLOT, timer)
        self.w(0x0D00 + SLOT, 0x80)
        self.w(0x0D10 + SLOT, 0x80)
        self.w(0x0F70 + SLOT, 1)
        self.w(0x0FA0, SLOT)
        st = lg.GauntletFrameStats()
        ops = self.lib.gauntlet_debug_call_long(self.ctx, SPRITE_EXECUTE_SINGLE_LONG, SLOT, 0x00, 400000, C.byref(st))
        self.assertGreater(ops, 0, f"type ${typ:02X}: Sprite_ExecuteSingle_long did not return")
        self.assertEqual(self.r(0x0DD0 + SLOT), 9, "precondition: the drop is still live")
        return st

    def test_f6c_bomb_drop_shadow_is_counted_not_failed(self) -> None:
        for typ in (BOMB_REFILL_1, ARROW_REFILL_5):
            st = self.call(typ)
            self.assertEqual(self.rom[lorom(0x0DB080) + typ], 0x83)
            self.assertEqual(st.oam_alloc_overrun_pc, 0, f"${typ:02X}: must not be a hard overrun")
            self.assertEqual(st.oam_absorb_shadow_slots, 1 << SLOT)
            self.assertTrue(SHADOW_START <= (st.oam_absorb_shadow_pc & 0x7FFFFF) <= SHADOW_END)
            self.assertEqual((st.oam_absorb_shadow_base, st.oam_absorb_shadow_size), (0x0800, 12))
            self.assertEqual(st.oam_absorb_shadow_addr, 0x080C, "the F6c address")
            self.assertEqual(st.oam_absorb_shadow_sprite, (typ << 8) | SLOT)
            self.assertEqual(self.r(0x0800 + 12 + 2), 0x6C, "the store is the shadow tile")
            hit = monitor().check_frame(snapshot(st))
            self.assertIsNone(hit)
            strict = monitor(strict=True).check_frame(snapshot(st))
            self.assertIsNotNone(strict, "strict mode keeps the old hard failure")
            self.assertEqual(strict.name, tw.TRIPWIRE_OAM_ALLOC_OVERRUN)

    def test_shadow_into_region_a_still_fails(self) -> None:
        # Region C already holds 9 slots: the drop's window is $0824+12 and its shadow hits $0830.
        st = self.call(BOMB_REFILL_1, region_c=0x24)
        self.assertNotEqual(st.oam_alloc_overrun_pc, 0)
        self.assertEqual((st.oam_alloc_overrun_addr, st.oam_alloc_overrun_base), (0x0830, 0x0824))
        self.assertEqual(st.oam_alloc_overrun_caller & 0x7FFFFF, ABSORBABLE_REGION_C)
        self.assertEqual(st.oam_absorb_shadow_slots, 0)
        hit = monitor().check_frame(snapshot(st))
        self.assertIsNotNone(hit)
        self.assertEqual(hit.name, tw.TRIPWIRE_OAM_ALLOC_OVERRUN)

    def test_controls_are_clean(self) -> None:
        # Timer expired (Sprite_TimersAndOAM's 4-slot window), and a heart/rupee in region C.
        for typ, timer in ((BOMB_REFILL_1, 0), (BOMB_REFILL_4, 0), (HEART, 0x30), (GREEN_RUPEE, 0x30)):
            st = self.call(typ, timer=timer)
            self.assertEqual(st.oam_alloc_overrun_pc, 0, f"${typ:02X} timer {timer}")
            self.assertEqual(st.oam_absorb_shadow_slots, 0, f"${typ:02X} timer {timer}")


@unittest.skipUnless(ORACLE_ROM, "set OOS_F6C_ROM to an Oracle cart (integrated v4 r1)")
class OracleRomTests(_RomCase, unittest.TestCase):
    rom_path = ORACLE_ROM


@unittest.skipUnless(VANILLA_ROM, "set OOS_VANILLA_ROM to a US ALTTP ROM")
class VanillaRomTests(_RomCase, unittest.TestCase):
    rom_path = VANILLA_ROM


if __name__ == "__main__":
    unittest.main(verbosity=2)
