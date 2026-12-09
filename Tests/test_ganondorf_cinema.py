#!/usr/bin/env python3
"""Ganondorf cinematics and combat feel (Sprites/Bosses/ganondorf_cinema.asm).

Runs the compiled bank $2B routines in the Lakesnes 65816 harness:
hit-stop, phase-change event, surge, hit grace, death sequence, stun sparks,
and the cosmetic spark drift in GanonBall_DissipateMain.

  OOS_TEST_ROM=... OOS_TEST_SYM=... python3 -m unittest Tests.test_ganondorf_cinema
"""

from __future__ import annotations

from pathlib import Path
import re
import unittest

from Tests.test_fortress_tingle_and_split_arena import (
    CompiledHarness,
    ROM_PATH,
    SYM_PATH,
    load_symbols,
)

ROOT = Path(__file__).resolve().parents[1]
CINEMA_ASM = ROOT / "Sprites" / "Bosses" / "ganondorf_cinema.asm"
GANONDORF_ASM = ROOT / "Sprites" / "Bosses" / "ganondorf.asm"

SPR_Y, SPR_X, SPR_YH, SPR_XH = 0x7E0D00, 0x7E0D10, 0x7E0D20, 0x7E0D30
SPR_YSPEED, SPR_XSPEED = 0x7E0D40, 0x7E0D50
SPR_ACTION, SPR_FRAME, SPR_MISC_A = 0x7E0D80, 0x7E0D90, 0x7E0DA0
SPR_STATE, SPR_TIMER_A, SPR_TYPE = 0x7E0DD0, 0x7E0DF0, 0x7E0E20
SPR_MISC_D, SPR_MISC_E, SPR_MISC_F = 0x7E0E90, 0x7E0EB0, 0x7E0EC0
SPR_HEIGHT, SPR_CUSTOM = 0x7E0F70, 0x7E1CC0
SPR_FREEZE = 0x7E0FC1
HITSTOP_TMR = 0x7FF79E  # CsDir_HitStopTmr
LINK_IFRAMES = 0x7E031F
SONG = 0x7E012C
LIVE_ROW = 0x7EC6C2

GANONDORF = 0xD3
GANON_BALL = 0x46
KEESE = 0x11
FRAME_RAISED = 14
SLOT = 0


class GanondorfCinemaSourceTests(unittest.TestCase):
    def test_cinema_lives_in_bank_2b_tail(self) -> None:
        src = GANONDORF_ASM.read_text(encoding="utf-8")
        self.assertRegex(src, r"org \$2BE800\s+incsrc \"ganondorf_cinema\.asm\"")
        self.assertIn('assert pc() <= $2BF000', src)

    def test_hit_stop_timer_is_zeroed_at_power_on(self) -> None:
        # WRAM above $7E1FFF is not cleared by vanilla Reset; a stale
        # CsDir_HitStopTmr would freeze every sprite on the first frames.
        boot = (ROOT / "Core" / "fastrom_boot.asm").read_text(encoding="utf-8")
        self.assertIn("STA.l $7FF79E", boot)
        director = (ROOT / "Core" / "Cutscene" / "director.asm").read_text(encoding="utf-8")
        self.assertIn("CsDir_HitStopTmr  = $7FF79E", director)
        hook = (ROOT / "Masks" / "mask_routines.asm").read_text(encoding="utf-8")
        self.assertRegex(hook, r"JSL CsDir_FrameTick\|\$800000\s+JSL CineFx_FrameTick\|\$800000")

    def test_battle_theme_waits_for_the_reveal(self) -> None:
        src = GANONDORF_ASM.read_text(encoding="utf-8")
        prep = src[src.index("Sprite_Ganondorf_Prep:"):src.index("Ganondorf_PrepBeastDirect:")]
        self.assertIn("LDA.b #$F1 : STA.w $012C", prep)
        self.assertIn("JSL Ganondorf_PlayTheme", prep)  # direct beast entry
        cine = CINEMA_ASM.read_text(encoding="utf-8")
        self.assertIn("JSL Ganondorf_PlayTheme", cine)


class GanondorfCinemaCompiledTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not (ROM_PATH.is_file() and SYM_PATH.is_file()):
            raise unittest.SkipTest(f"Compiled ROM/symbols missing ({ROM_PATH}, {SYM_PATH})")
        cls.lib = CompiledHarness.get_lib()
        if cls.lib is None:
            raise unittest.SkipTest("Lakesnes CPU library unavailable")
        cls.rom = ROM_PATH.read_bytes()
        cls.labels = load_symbols(SYM_PATH)
        if "Oracle_GanonCine_OnHit" not in cls.labels and "GanonCine_OnHit" not in cls.labels:
            raise unittest.SkipTest("ROM predates ganondorf_cinema.asm")

    def setUp(self) -> None:
        self.h = CompiledHarness(self.lib, self.rom, self.labels, default_db=0x2A)
        self.addCleanup(self.h.close)

    # --- helpers -------------------------------------------------------
    def ganondorf(self, action: int, misc_f: int = 9) -> None:
        h = self.h
        h.put(SPR_STATE + SLOT, 0x09)
        h.put(SPR_TYPE + SLOT, GANONDORF)
        h.put(SPR_ACTION + SLOT, action)
        h.put(SPR_MISC_F + SLOT, misc_f)
        h.put(SPR_X + SLOT, 0x78)
        h.put(SPR_XH + SLOT, 0x00)
        h.put(SPR_Y + SLOT, 0x60)
        h.put(SPR_YH + SLOT, 0x00)

    def call(self, name: str, x: int = SLOT, **kw) -> None:
        self.h.call(name, x=x, db=0x2A, long_call=True, **kw)

    def live_row(self) -> list[int]:
        return [self.h.get16(LIVE_ROW + i * 2) for i in range(15)]

    # --- hit-stop --------------------------------------------------------
    def test_ordinary_hit_is_a_short_hit_stop(self) -> None:
        self.ganondorf(action=4, misc_f=5)
        self.call("GanonCine_OnHit")
        self.assertFalse(self.h.cpu.c, "an ordinary hit leaves the stun state machine running")
        self.assertEqual(self.h.get(SPR_ACTION + SLOT), 4)
        self.assertEqual(self.h.get(HITSTOP_TMR), 6)
        self.assertEqual(self.h.get(SPR_FREEZE), 1)

    def test_longest_hit_stop_wins(self) -> None:
        self.ganondorf(action=4, misc_f=5)
        self.h.put(HITSTOP_TMR, 0x10)
        self.call("GanonCine_OnHit")  # asks for 6
        self.assertEqual(self.h.get(HITSTOP_TMR), 0x10)
        self.ganondorf(action=4, misc_f=0)
        self.call("GanonCine_StartDeath")  # asks for $1E
        self.assertEqual(self.h.get(HITSTOP_TMR), 0x1E)

    def test_tick_rearms_the_freeze_each_frame(self) -> None:
        # Link_Main clears $0FC1 at the top of every frame;
        # CineFx_FrameTick (LinkMain_FrameHook) sets it again while the hit-stop runs.
        h = self.h
        h.put(HITSTOP_TMR, 2)
        for left in (1, 0):
            h.put(SPR_FREEZE, 0)
            h.call("CineFx_FrameTick", long_call=True)
            self.assertEqual(h.get(SPR_FREEZE), 1)
            self.assertEqual(h.get(HITSTOP_TMR), left)
        h.put(SPR_FREEZE, 0)
        h.call("CineFx_FrameTick", long_call=True)
        self.assertEqual(h.get(SPR_FREEZE), 0, "the freeze ends with the timer")

    def test_tick_keeps_registers_and_width(self) -> None:
        h = self.h
        h.put(HITSTOP_TMR, 3)
        h.call("CineFx_FrameTick", x=0x1234, y=0x0056, mf=False, xf=False, long_call=True)
        self.assertFalse(h.cpu.mf)
        self.assertEqual(h.cpu.x, 0x1234)
        self.assertEqual(h.cpu.y, 0x0056)
        self.assertEqual(h.get(HITSTOP_TMR), 2)

    def test_flash_survives_a_per_frame_layer_effect(self) -> None:
        # LayerEffect_Ganon (Sanctum effect 7) writes CGADSUB $70 at the top
        # of every frame; the tick puts the director's flash math back.
        h = self.h
        h.put(0x7FF793, 5)  # CsDir_FlashTmr
        h.put(0x7E009A, 0x70)
        h.call("CineFx_FrameTick", long_call=True)
        self.assertEqual(h.get(0x7E009A), 0x23)
        h.put(0x7FF793, 0)
        h.put(0x7E009A, 0x70)
        h.call("CineFx_FrameTick", long_call=True)
        self.assertEqual(h.get(0x7E009A), 0x70, "no flash: the room keeps its math")

    # --- phase change ----------------------------------------------------
    def test_phase_change_is_an_event(self) -> None:
        h = self.h
        self.ganondorf(action=4, misc_f=6)
        h.put(SPR_MISC_D + SLOT, 0x05)
        # A live bat (GanonBall action 3), a shard (action 1) and a Keese.
        for slot, (typ, action) in {3: (GANON_BALL, 3), 4: (GANON_BALL, 1), 5: (KEESE, 0)}.items():
            h.put(SPR_STATE + slot, 0x09)
            h.put(SPR_TYPE + slot, typ)
            h.put(SPR_ACTION + slot, action)
            h.put(SPR_XSPEED + slot, 0x10)
        self.call("GanonCine_OnHit")
        self.assertTrue(h.cpu.c, "a phase change takes over the stun state machine")
        self.assertEqual(h.get(SPR_ACTION + SLOT), 1)
        self.assertEqual(h.get(SPR_TIMER_A + SLOT), 0xA0)
        self.assertEqual(h.get(SPR_MISC_D + SLOT), 0xFF)
        self.assertTrue(h.get(SPR_CUSTOM + SLOT) & 0x40, "surge flag")
        self.assertEqual(h.get(SPR_FRAME + SLOT), FRAME_RAISED)
        self.assertEqual(h.get(HITSTOP_TMR), 0x16)
        self.assertEqual(h.get(SPR_FREEZE), 1)
        # The bat and shard dissolve into their harmless puff, still in place.
        for slot, kind in ((3, 3), (4, 1)):
            self.assertEqual(h.get(SPR_STATE + slot), 0x09)
            self.assertEqual(h.get(SPR_ACTION + slot), 2)
            self.assertEqual(h.get(SPR_MISC_E + slot), kind)
            self.assertEqual(h.get(SPR_XSPEED + slot), 0)
        self.assertEqual(h.get(SPR_STATE + 5), 0x06, "Keese pop")
        # Radial burst: the bat, shard and Keese are still live (4 with Ganondorf),
        # so the 6-sprite cap leaves room for the first opposite pair, east + west.
        sparks = [s for s, t in h.spawns if t == GANON_BALL]
        self.assertEqual(len(sparks), 2)
        for s in sparks:
            self.assertEqual(h.get(SPR_ACTION + s), 2)
            self.assertEqual(h.get(SPR_MISC_E + s), 0x06)
        self.assertEqual(sorted((h.get(SPR_XSPEED + s), h.get(SPR_YSPEED + s)) for s in sparks),
                         [(0x20, 0x00), (0xE0, 0x00)])

    def test_fx_spawns_respect_the_sprite_cap(self) -> None:
        h = self.h
        self.ganondorf(action=4, misc_f=3)
        for slot in range(1, 6):  # 6 live sprites with Ganondorf: the cap (CPU budget)
            h.put(SPR_STATE + slot, 0x09)
            h.put(SPR_TYPE + slot, 0x01)
        self.call("GanonCine_OnHit")
        self.assertTrue(h.cpu.c)
        self.assertEqual(h.spawns, [])

    def test_surge_holds_then_hands_back_to_float(self) -> None:
        h = self.h
        self.ganondorf(action=1)
        h.put(SPR_CUSTOM + SLOT, 0x41)
        h.put(SPR_TIMER_A + SLOT, 0xA0)
        h.put(SPR_HEIGHT + SLOT, 0x00)
        self.call("GanonCine_FloatSurge")
        self.assertTrue(h.cpu.c)
        self.assertEqual(h.get(SPR_FRAME + SLOT), FRAME_RAISED)
        self.assertEqual(h.get(SPR_HEIGHT + SLOT), 1)
        self.assertEqual(self.live_row()[0], 0x0000 + (2 | (2 << 5) | (2 << 10)),
                         "the robe burns toward white")
        h.put(SPR_TIMER_A + SLOT, 0x5F)
        self.call("GanonCine_FloatSurge")
        self.assertFalse(h.cpu.c)
        self.assertEqual(h.get(SPR_CUSTOM + SLOT), 0x01, "surge flag cleared, low bits kept")

    def test_no_cast_while_link_is_flashing(self) -> None:
        h = self.h
        self.ganondorf(action=1)
        h.put(SPR_TIMER_A + SLOT, 0x04)
        h.put(LINK_IFRAMES, 0x20)
        self.call("GanonCine_FloatSurge")
        self.assertFalse(h.cpu.c)
        self.assertEqual(h.get(SPR_TIMER_A + SLOT), 0x10)
        h.put(LINK_IFRAMES, 0x00)
        h.put(SPR_TIMER_A + SLOT, 0x04)
        self.call("GanonCine_FloatSurge")
        self.assertEqual(h.get(SPR_TIMER_A + SLOT), 0x04)

    # --- death -----------------------------------------------------------
    def test_killing_blow(self) -> None:
        h = self.h
        self.ganondorf(action=4, misc_f=0)
        self.call("GanonCine_StartDeath")
        self.assertEqual(h.get(SPR_ACTION + SLOT), 6)
        self.assertEqual(h.get(SPR_TIMER_A + SLOT), 0xFF)
        self.assertEqual(h.get(SONG), 0xF1, "the theme fades out")
        self.assertEqual(h.get(HITSTOP_TMR), 0x1E)
        self.assertEqual(h.get(SPR_FREEZE), 1)

    def test_death_burns_out_then_bleaches(self) -> None:
        h = self.h
        self.ganondorf(action=6)
        for i in range(15):
            h.put16(LIVE_ROW + i * 2, 0x4210)
        h.put(0x7E001A, 0x00)
        h.put(SPR_TIMER_A + SLOT, 0xA0)  # burn-out
        self.call("GanonCine_DeathTick")
        self.assertTrue(all(c == 0x4210 - (2 | 2 << 5 | 2 << 10) for c in self.live_row()))
        h.put(SPR_TIMER_A + SLOT, 0x50)  # unravel
        self.call("GanonCine_DeathTick")
        self.assertTrue(all(c == 0x4210 for c in self.live_row()))

    def test_death_climax_rings_out(self) -> None:
        h = self.h
        self.ganondorf(action=6)
        h.put(SPR_TIMER_A + SLOT, 0x70)
        self.call("GanonCine_DeathTick")
        # Four cardinal sparks flying out (CPU budget: Ganondorf + 5 at most).
        self.assertEqual(len(h.spawns), 4)
        self.assertEqual(sorted((h.get(SPR_XSPEED + s), h.get(SPR_YSPEED + s)) for s, _ in h.spawns),
                         [(0x00, 0x20), (0x00, 0xE0), (0x20, 0x00), (0xE0, 0x00)])

    # --- stun sparks -------------------------------------------------------
    def test_stun_sparks_use_oam_slot_6(self) -> None:
        h = self.h
        h.put16(0x7E0090, 0x0800)
        h.put16(0x7E0092, 0x0A20)
        h.put16(0x7E0000, 0x0070)
        h.put16(0x7E0002, 0x0060)
        for action, drawn in ((1, False), (4, True)):
            for i in range(4):
                h.put(0x7E0818 + i, 0xF0)
            self.ganondorf(action=action)
            self.call("GanonCine_DrawStunFx")
            self.assertEqual(h.get(0x7E0819) != 0xF0, drawn, f"action {action}")
            self.assertEqual(h.cpu.x & 0xFF, SLOT)
        self.assertIn(h.get(0x7E081A), (0x84, 0x86))
        self.assertEqual(h.get(0x7E081B), 0x3D)
        self.assertEqual(h.get(0x7E0A26) & 0x02, 0x02)

    # --- cosmetic children ------------------------------------------------
    def test_only_smash_plumes_and_cinema_sparks_drift(self) -> None:
        h = self.h
        for kind, moves in ((0x00, False), (0x02, True), (0x03, False), (0x06, True)):
            h.put(SPR_STATE + 2, 0x09)
            h.put(SPR_ACTION + 2, 0x02)
            h.put(SPR_TIMER_A + 2, 0x08)
            h.put(SPR_MISC_E + 2, kind)
            h.put(SPR_X + 2, 0x40)
            h.put(SPR_XSPEED + 2, 0x40)
            h.call("GanonBall_DissipateMain", x=2, db=0x2A, long_call=False)
            self.assertEqual(h.get(SPR_X + 2) != 0x40, moves, f"SprMiscE ${kind:02X}")


if __name__ == "__main__":
    unittest.main()
