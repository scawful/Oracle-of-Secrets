#!/usr/bin/env python3
"""Compiled 65816 (LakeSnes) unit tests for Round-4 Twin Cloud Mantas combat feel,
footing/boarding forgiveness, timing delays & animation queueing, Mother BG2 Row 5
hit-flash & 3-beat finale orchestration, and Gale viewport/BG2/banner visual fixes.

Covers our owned files:
  - Sprites/Bosses/d8_boss_ground.asm  (Bank $77)
  - Sprites/Bosses/d8_boss_bank73.asm  (Bank $76)
  - Sprites/Bosses/d8_boss_storm.asm   (Bank $79)
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "Tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "Tests"))

import test_twin_cloud_mantas as tcm  # noqa: E402
from test_midframe_nmi_uploads import MidframeDmaHarness  # noqa: E402

MANTA_FLASH = 0x7ED41A
MANTA_GALE_FLIP = 0x7ED4F2
MANTA_DIVE_T = 0x7ED4D8
MANTA_VOLLEY = 0x7ED4DE
MANTA_MPOS_X = 0x7ED4C6
MANTA_MPOS_Y = 0x7ED4C8
MANTA_GPOS_X = 0x7ED4CA
MANTA_GPOS_Y = 0x7ED4CC
MANTA_MOTHER_PREV_X = 0x7ED478
MANTA_MOTHER_PREV_Y = 0x7ED47A
MANTA_GALE_PREV_X = 0x7ED47C
MANTA_GALE_PREV_Y = 0x7ED47E
MANTA_MPAT_TMR = 0x7ED4C4
BOSSFX_MOS_PEAK = 0x7FA3EA
BOSSFX_MOS_LEVEL = 0x7FA3E9
BOSSFX_MARKER = 0x7FA3E0
BOSSFX_PAL_COUNT = 0x7FA3EC


class TestD8BossFeel(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom, cls.labels = tcm._build_mantas_test_rom()

    def make(self) -> MidframeDmaHarness:
        h = MidframeDmaHarness(self.rom, self.labels)
        for sym in (
            "Sprite_PrepOamCoord",
            "Sprite_CheckActive",
            "Sprite_SetSpawnedCoordinates",
        ):
            if sym in self.labels:
                h.stubs.pop(self.labels[sym], None)
        self.addCleanup(h.close)
        return h

    def _put16(self, h: MidframeDmaHarness, addr: int, val: int) -> None:
        h.put(addr, val & 0xFF)
        h.put(addr + 1, (val >> 8) & 0xFF)

    def _get16(self, h: MidframeDmaHarness, addr: int) -> int:
        return h.get(addr) | (h.get(addr + 1) << 8)

    def _call_jsl(
        self,
        h: MidframeDmaHarness,
        sym: str,
        *,
        a: int = 0,
        x: int = 0,
        y: int = 0,
        db: int = 0x2E,
        mf: bool = True,
        xf: bool = True,
    ) -> None:
        entry = h.addr(sym)
        sp = h.cpu.sp
        h.ram[sp] = 0x00
        h.ram[sp - 1] = 0x6F
        h.ram[sp - 2] = 0xFF
        h.cpu.sp = sp - 3
        h.cpu.k = (entry >> 16) & 0xFF
        h.cpu.pc = entry & 0xFFFF
        h.cpu.db = db
        h.cpu.dp = 0
        h.cpu.mf = mf
        h.cpu.xf = xf
        h.cpu.a = a & 0xFFFF
        h.cpu.x = x & 0xFFFF
        h.cpu.y = y & 0xFFFF
        for _ in range(120000):
            pc = (h.cpu.k << 16) | h.cpu.pc
            if pc == 0x007000:
                return
            if pc in h.stubs:
                h.stubs[pc](h)
            h.lib.cpu_runOpcode(h.p)
        raise AssertionError(f"Instruction ceiling in {sym}")

    def _tick_boss(self, h: MidframeDmaHarness, steps: int = 1) -> None:
        for _ in range(steps):
            h.put(tcm.FRAME_CTR, (h.get(tcm.FRAME_CTR) + 1) & 0xFF)
            h.call_jsl("Sprite_D8Boss_Long", x=0)

    def _call_rts(self, h: MidframeDmaHarness, target: str | int, a: int = 0, x: int = 0, db: int | None = None) -> None:
        entry = h.addr(target) if isinstance(target, str) else target
        bank = (entry >> 16) & 0xFF
        sp = h.cpu.sp
        h.ram[sp] = 0x6F
        h.ram[sp - 1] = 0xFF
        h.cpu.sp = sp - 2
        h.cpu.k = bank
        h.cpu.pc = entry & 0xFFFF
        h.cpu.db = bank if db is None else (db & 0xFF)
        h.cpu.dp = 0
        h.cpu.mf = True
        h.cpu.xf = True
        h.cpu.a = a & 0xFFFF
        h.cpu.x = x & 0xFFFF
        h.cpu.y = 0
        sentinel_pc = (bank << 16) | 0x7000
        for _ in range(120000):
            pc = (h.cpu.k << 16) | h.cpu.pc
            if pc == sentinel_pc:
                if h.bad_hw_accesses:
                    raise AssertionError(f"Bad hardware access: {h.bad_hw_accesses}")
                return
            if pc in h.stubs:
                h.stubs[pc](h)
            h.lib.cpu_runOpcode(h.p)
        raise AssertionError(f"Instruction ceiling in {target}")

    def _init_combat(self, h: MidframeDmaHarness) -> None:
        h.put(tcm.GAMEMODE, 0x07)
        h.put(tcm.SUBMODULE, 0x00)
        h.put(tcm.INDOORS, 0x01)
        h.put(tcm.ROOM_LO, 0x96)
        h.put(tcm.ROOM_HI, 0x00)
        h.put(tcm.SPR_STATE + 0, 0x09)
        h.put(tcm.SPR_TYPE + 0, 0xC3)
        h.put(tcm.SPR_XL + 0, 0x00)
        h.put(tcm.SPR_XH + 0, 0x0D)  # Origin X = $0C00
        h.put(tcm.SPR_YL + 0, 0x00)
        h.put(tcm.SPR_YH + 0, 0x13)  # Origin Y = $1200
        h.put(tcm.CURRENT_HP, 0x20)
        h.call_jsl("Sprite_D8Boss_Prep", x=0)
        h.put(tcm.MANTA_INTRO_STEP, 5)
        h.put(tcm.SPR_ACTION + 0, 2)  # !MACT_Combat
        self._tick_boss(h, 1)

    def test_mother_bg2_row5_hit_flash_in_calm_and_aggro_and_exact_restore(self) -> None:
        h = self.make()
        sp4_sentinel = bytes((0x41 + i * 5) & 0xFF for i in range(30))
        h.ram[0xC482:0xC4A0] = sp4_sentinel
        h.ram[0xC682:0xC6A0] = sp4_sentinel
        self._init_combat(h)

        # Keep attacks quiet while checking palette transitions
        h.put(tcm.MANTA_ECL_COOL, 250)
        h.put(tcm.MANTA_BOLT_COOL, 250)
        h.put(tcm.MANTA_VORTEX_COOL, 250)
        h.put(tcm.MANTA_TIMER + 0, 250)
        h.put(tcm.MANTA_TIMER + 1, 250)

        # 1. Calm Phase (Phase 1, LOW gold): strictly armor-gated flash!
        #    While Mother's armor clouds are up (PuffMask+0 == $07), Manta_Flash+0 MUST NOT flash BG2 Row 5!
        h.put(tcm.MANTA_PUFF_MASK + 0, 0x07)
        h.put(0x0015, 0)
        h.put(MANTA_FLASH + 0, 10)
        h.put(tcm.FRAME_CTR, 0x01)  # next tick -> $02 (& 2 != 0)
        self._tick_boss(h, 1)
        self.assertEqual(h.get(tcm.MANTA_STANCE_PAL), 0, "Armored Mother (PuffMask+0 > 0) must NEVER switch to flash palette")
        self.assertEqual(self._get16(h, 0x7EC5A8), 0x1097, "Armored Mother must stay warm gold $1097 even if Flash+0 > 0")
        self.assertEqual(h.get(0x0015), 0, "CGRAM cache must skip redundant writes & $15 bump when palette unchanged")

        # Cache-skip proof: sentinel in $7EC5A2 stays untouched when desired state == cached Manta_StancePal
        self._put16(h, 0x7EC5A2, 0xBEEF)
        h.put(0x0015, 0)
        self._tick_boss(h, 1)
        self.assertEqual(self._get16(h, 0x7EC5A2), 0xBEEF, "CGRAM cache hit must NOT rewrite $7EC5A0")
        self.assertEqual(h.get(0x0015), 0, "CGRAM cache hit must NOT increment $15")

        # Strip armor (PuffMask+0 == 0): now Manta_Flash+0 > 0 strobes BG2 Row 5 every 2f!
        h.put(tcm.MANTA_PUFF_MASK + 0, 0x00)
        h.put(MANTA_FLASH + 0, 10)
        h.put(tcm.FRAME_CTR, 0x01)  # next tick -> $02 (& 2 != 0 -> flash!)
        self._tick_boss(h, 1)
        self.assertEqual(h.get(tcm.MANTA_STANCE_PAL), 2, "Bare Mother hit flash must switch BG2 Row 5 to flash palette (id 2)")
        self.assertEqual(self._get16(h, 0x7EC5A8), 0x5BFF, "Live BG2 Row 5 idx 4 must flash blazing solar-gold $5BFF")
        self.assertEqual(self._get16(h, 0x7EC3A8), 0x5BFF, "Target BG2 Row 5 idx 4 must match $5BFF")
        self.assertEqual(self._get16(h, 0x7EC5B8), 0x7FFF, "Hit flash eye iris (idx 12) must flash pure white $7FFF")
        self.assertEqual(self._get16(h, 0x7EC5BA), 0x622B, "Underside cloud idx 13 must stay crisp ($622B)")
        self.assertEqual(self._get16(h, 0x7EC5BC), 0x7F97, "Underside cloud idx 14 must stay crisp ($7F97)")

        # Off-beat (($1A & 2) == 0) alternates back to LOW gold cleanly
        h.put(tcm.FRAME_CTR, 0x03)  # next tick -> $04 (& 2 == 0 -> gold)
        self._tick_boss(h, 1)
        self.assertEqual(h.get(tcm.MANTA_STANCE_PAL), 0)
        self.assertEqual(self._get16(h, 0x7EC5A8), 0x1097, "Off-beat frame must restore warm gold $1097")

        # Decay to 0 restores exact LOW gold even on ($1A & 2) != 0
        h.put(MANTA_FLASH + 0, 0)
        h.put(tcm.FRAME_CTR, 0x01)  # next tick -> $02
        self._tick_boss(h, 1)
        self.assertEqual(h.get(tcm.MANTA_STANCE_PAL), 0)
        self.assertEqual(self._get16(h, 0x7EC5A8), 0x1097)

        # 2. Aggro HIGH stance (Phase 2, Gale dead, Stance == 1): armored refuses flash; bare flashes & restores crimson
        h.put(tcm.MANTA_PHASE2, 1)
        h.put(tcm.MANTA_HP + 1, 0)
        h.put(tcm.MANTA_STATE + 1, 5)
        h.put(tcm.MANTA_HP + 0, 3)
        h.put(tcm.MANTA_STATE + 0, 0)
        h.put(tcm.MANTA_WITHDRAW, 3)
        h.put(tcm.MANTA_MPAT, 0)
        h.put(tcm.MANTA_STANCE, 1)
        self._put16(h, tcm.MANTA_STANCE_TMR, 200)
        h.put(tcm.MANTA_PUFF_MASK + 0, 0x03)
        h.put(MANTA_FLASH + 0, 10)
        h.put(tcm.FRAME_CTR, 0x01)  # next tick -> $02
        self._tick_boss(h, 1)
        self.assertEqual(h.get(tcm.MANTA_STANCE_PAL), 1, "Armored HIGH Mother must refuse flash and stay crimson")
        self.assertEqual(self._get16(h, 0x7EC5A8), 0x0C55)

        h.put(tcm.MANTA_PUFF_MASK + 0, 0x00)
        h.put(MANTA_FLASH + 0, 10)
        h.put(tcm.FRAME_CTR, 0x01)  # next tick -> $02
        self._tick_boss(h, 1)
        self.assertEqual(h.get(tcm.MANTA_STANCE_PAL), 2)
        self.assertEqual(self._get16(h, 0x7EC5A8), 0x5BFF, "Bare HIGH stance hit must flash solar-white $5BFF")

        h.put(MANTA_FLASH + 0, 0)
        h.put(tcm.FRAME_CTR, 0x01)  # next tick -> $02
        self._tick_boss(h, 1)
        self.assertEqual(h.get(tcm.MANTA_STANCE_PAL), 1, "When Flash+0 == 0 in HIGH stance, must restore HIGH crimson")
        self.assertEqual(self._get16(h, 0x7EC5A8), 0x0C55, "HIGH crimson wing color $0C55 must restore cleanly")
        self.assertEqual(self._get16(h, 0x7EC5B8), 0x1BBF, "HIGH molten-gold iris $1BBF must restore cleanly")

        # SP-4 must remain 100% untouched throughout
        self.assertEqual(bytes(h.ram[0xC482:0xC4A0]), sp4_sentinel)
        self.assertEqual(bytes(h.ram[0xC682:0xC6A0]), sp4_sentinel)

    def test_three_beat_mother_finale_strobe_mosaic_quake_sfx_and_clean_release(self) -> None:
        h = self.make()
        self._init_combat(h)
        # Enter finale directly at BlowTimer = 160 (SprAction == 4)
        h.put(tcm.SPR_ACTION + 0, 4)
        h.put(tcm.MANTA_BLOW_TIMER, 160)
        h.put(tcm.MANTA_HP + 0, 0)
        h.put(tcm.MANTA_HP + 1, 0)
        h.put(tcm.MANTA_SANCTUARY, 2)
        self._put16(h, tcm.MANTA_Y + 0, 0x1280)
        self._put16(h, 0x7ED4AA, 0x0C80)  # Manta_IslandX
        self._put16(h, 0x7ED4AC, 0x1290)  # Manta_IslandY
        h.put(0x001C, 0x17)
        h.put(0x001D, 0x17)
        h.put(self.labels["Test_HeartSpawnCount"], 0)
        h.put(tcm.FRAME_CTR, 0)

        beat1_pals = set()
        beat2_pals = set()
        beat3_pals = set()
        mosaic_peaks_seen = set()
        quake_by_beat = {1: 0, 2: 0, 3: 0}
        sfx2_booms = 0
        sfx3_thunder = 0
        y_start = self._get16(h, tcm.MANTA_Y + 0)
        y_at_100 = None

        for _ in range(165):
            if h.get(tcm.SPR_ACTION + 0) == 5:
                break
            bt = h.get(tcm.MANTA_BLOW_TIMER)
            h.put(0x012E, 0)
            h.put(0x012F, 0)
            self._tick_boss(h, 1)
            pal_w = self._get16(h, 0x7EC5A8)
            mp = h.get(BOSSFX_MOS_PEAK)
            if mp:
                mosaic_peaks_seen.add(mp)
            qk = h.get(tcm.BOSSKIT_QUAKE)
            if h.get(0x012E) == 0x0C:
                sfx2_booms += 1
            if h.get(0x012F) == 0x26:
                sfx3_thunder += 1
            if bt >= 100:
                beat1_pals.add(pal_w)
                quake_by_beat[1] = max(quake_by_beat[1], qk)
                if bt == 100:
                    y_at_100 = self._get16(h, tcm.MANTA_Y + 0)
            elif bt >= 41:
                beat2_pals.add(pal_w)
                quake_by_beat[2] = max(quake_by_beat[2], qk)
            elif bt >= 20:
                beat3_pals.add(pal_w)
                quake_by_beat[3] = max(quake_by_beat[3], qk)

        self.assertEqual(h.get(tcm.SPR_ACTION + 0), 5, "3-beat finale must complete within 165 ticks into !MACT_Hold")
        self.assertEqual(h.get(self.labels["Test_HeartSpawnCount"]), 1, "Finale must spawn Heart Container on Link")
        self.assertEqual(h.get(0x001C) & 0x02, 0, "BG2 must be hidden at finale completion")
        self.assertEqual(h.get(0x001D) & 0x02, 0, "BG2 sub must be hidden at finale completion")
        self.assertEqual(self._get16(h, 0x7EC5A8), 0x1097, "Finale end must cleanly restore gold BG2 Row 5")
        self.assertEqual(h.get(tcm.MANTA_STANCE_PAL), 0)
        self.assertEqual(h.get(tcm.BOSSKIT_QUAKE), 0)
        self.assertEqual(self._get16(h, BOSSFX_MARKER), 0, "BossFx must be cleanly released at finale end")

        # Verify 3-beat palette strobe, escalating quakes, mosaic pulses, slow Beat 1 sink, & audio cadence
        self.assertEqual(beat1_pals, {0x1097, 0x5BFF}, f"Beat 1 must strobe gold <-> solar-white, got {beat1_pals}")
        self.assertEqual(beat2_pals, {0x0C55, 0x5BFF}, f"Beat 2 must strobe crimson <-> solar-white, got {beat2_pals}")
        self.assertEqual(beat3_pals, {0x5BFF}, f"Beat 3 (40..20) must lock blazing solar-white, got {beat3_pals}")
        self.assertTrue({4, 6, 8}.issubset(mosaic_peaks_seen), f"Expected mosaic pulses 4/6/8, saw {mosaic_peaks_seen}")
        self.assertLess(quake_by_beat[1], quake_by_beat[2], "Quakes must escalate from Beat 1 to Beat 2")
        self.assertLess(quake_by_beat[2], quake_by_beat[3], "Quakes must peak at Beat 3 climax detonation")
        self.assertGreaterEqual(quake_by_beat[3], 0x28)
        self.assertGreaterEqual(sfx2_booms, 10, "Finale must fire multiple explosion booms")
        self.assertGreaterEqual(sfx3_thunder, 4, "Finale must layer thunder crackles in Beat 2/3")
        assert y_at_100 is not None
        self.assertTrue(25 <= (y_at_100 - y_start) <= 35, f"Beat 1 should sink ~1px/2f (~30px), got {y_at_100 - y_start}")

    def test_gale_props_stay_visible_during_flash_and_gale_death_rescues_link_to_cloud_pad(self) -> None:
        h = self.make()
        self._init_combat(h)

        # 1. Manta_GaleProps_Long stays visible (C=1) on BOTH ($1A & 2) phases while Manta_Flash+1 > 0
        h.put(tcm.MANTA_STATE + 1, 0)
        h.put(MANTA_FLASH + 1, 16)
        for f in (0x00, 0x02, 0x04, 0x06):
            h.put(tcm.FRAME_CTR, f)
            self._call_jsl(h, "Manta_GaleProps_Long")
            self.assertTrue(h.cpu.c, f"Gale must remain visible (no hide-blink) during Flash+1 at frame {f}")

        # 2. Killing Gale while riding Gale (AirFrom==2, HP+1==0, Flash+1==22) bounces Link safely onto Cloud Pad
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, 0x0C60)
        self._put16(h, tcm.MANTA_CLOUD_PAD_Y, 0x12A6)
        h.put(tcm.MANTA_AIR_FROM, 2)
        h.put(tcm.MANTA_HP + 1, 0)
        h.put(MANTA_FLASH + 1, 22)
        h.put(tcm.MANTA_RIDE_STATE, 0)
        h.put(0x0024, 0)
        self._put16(h, tcm.LINK_X, 0x0CC0)
        self._put16(h, tcm.LINK_Y, 0x1260)
        self._call_jsl(h, "Manta_OpenSky_Long", x=0)
        self.assertEqual(h.get(tcm.MANTA_RIDE_STATE), 3, "Killing Gale on her back must rescue Link onto Cloud Pad")
        self.assertEqual(h.get(tcm.MANTA_AIR_FROM), 0, "Rescue triggers once and clears AirFrom")
        self.assertEqual(h.get(0x0024), 0x10, "Rescue sets celebratory $10 hop onto Cloud Pad")
        self.assertEqual(self._get16(h, tcm.LINK_X), 0x0C60 - 8)
        self.assertEqual(self._get16(h, tcm.LINK_Y), 0x12A6 - 0x16)
        self.assertNotEqual(self._get16(h, tcm.MANTA_GROUND_BLK), 0xFFFF)

        # 3. Stale dead-Gale state (Flash+1 == 0) does NOT grant midair floor or move Link
        h.put(tcm.MANTA_AIR_FROM, 2)
        h.put(tcm.MANTA_HP + 1, 0)
        h.put(MANTA_FLASH + 1, 0)
        h.put(tcm.MANTA_RIDE_STATE, 0)
        self._put16(h, tcm.MANTA_GROUND_BLK, 0xFFFF)
        self._put16(h, tcm.LINK_X, 0x0CC0)
        self._put16(h, tcm.LINK_Y, 0x1260)
        self._call_jsl(h, "Manta_OpenSky_Long", x=0)
        self.assertEqual(h.get(tcm.MANTA_RIDE_STATE), 0)
        self.assertEqual(h.get(tcm.MANTA_AIR_FROM), 0)
        self.assertEqual(self._get16(h, tcm.MANTA_GROUND_BLK), 0xFFFF)
        self.assertEqual(self._get16(h, tcm.LINK_X), 0x0CC0)

    def test_footing_forgiveness_pad_width_stagger_spacing_and_knockback_clamp(self) -> None:
        h = self.make()
        self._init_combat(h)

        # 1. Mother footing: widened Manta_BodyHalfW + +3px slack holds wingtip shoulder, drops far off-wing
        self._put16(h, MANTA_MOTHER_PREV_X, 0x0C80)
        self._put16(h, MANTA_MOTHER_PREV_Y, 0x1298)
        # Row 6 (dy_feet = +4 -> row 6, halfW=70 + 3 = 73): dx=72 is ON, dx=76 is OFF
        self._put16(h, 0x0000, 0x0C80 + 72)
        self._put16(h, 0x0002, 0x1298 - 2)  # feet = Y+4 -> row 6
        self._call_jsl(h, "Manta_OnBody_Long", y=0, mf=False)
        self.assertTrue(h.cpu.c, "Mother widened wingtip (dx=72, halfW=70+3) must hold footing")

        self._put16(h, 0x0000, 0x0C80 + 76)
        self._call_jsl(h, "Manta_OnBody_Long", y=0, mf=False)
        self.assertFalse(h.cpu.c, "Past Mother wingtip (dx=76) must drop cleanly")

        # 2. Gale footing: widened Hover (+2 + 3 slack -> 27 at row 4) holds, narrow Bank stays narrow
        self._put16(h, MANTA_GALE_PREV_X, 0x0C80)
        self._put16(h, MANTA_GALE_PREV_Y, 0x1270)
        h.put(MANTA_GALE_FLIP, 0)
        h.put(tcm.MANTA_STATE + 1, 0)  # Hover
        self._put16(h, 0x0000, 0x0C80 + 25)
        self._put16(h, 0x0002, 0x1270 + 4)  # feet = Y+10 -> row 4 (halfW=24+3=27)
        self._call_jsl(h, "Manta_OnBody_Long", y=1, mf=False)
        self.assertTrue(h.cpu.c, "Gale Hover widened footing (dx=25) must hold")

        h.put(tcm.MANTA_STATE + 1, 1)  # !MState_Charge (Bank pose: right extent 8 + 3 = 11)
        self._put16(h, 0x0000, 0x0C80 + 18)
        self._call_jsl(h, "Manta_OnBody_Long", y=1, mf=False)
        self.assertFalse(h.cpu.c, "Gale Bank pose must remain narrow when tilted")

        # 3. Cloud Pad widened Round-5 footing (!Pad_HalfW=29, !Pad_TopY=24 + 4px bottom lip)
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, 0x0C80)
        self._put16(h, tcm.MANTA_CLOUD_PAD_Y, 0x12A6)
        self._put16(h, 0x0000, 0x0C80 + 29)
        self._put16(h, 0x0002, 0x12A6 - 24)
        self._call_jsl(h, "Manta_PadStand_Long")
        self.assertTrue(h.cpu.c, "Widened Round-5 Cloud Pad (dx=29, dy=-24) must hold footing")
        self._put16(h, 0x0000, 0x0C80 + 28)
        self._put16(h, 0x0002, 0x12A6 + 4)
        self._call_jsl(h, "Manta_PadStand_Long")
        self.assertTrue(h.cpu.c, "Cloud Pad front lip (dx=28, dy=+4) must hold footing")
        self._put16(h, 0x0000, 0x0C80 + 31)
        self._put16(h, 0x0002, 0x12A6 - 10)
        self._call_jsl(h, "Manta_PadStand_Long")
        self.assertFalse(h.cpu.c, "Outside widened Round-5 Cloud Pad (dx=31) must drop")

        # 4. Staggered Gale tight 30px spacing + [34..222] clamp
        h.put(tcm.MANTA_RIDE_STATE, 1)
        self._put16(h, tcm.LINK_X, 0x0C60)  # center = $0C68 (local 104 < 128 -> +30 = 134)
        self._put16(h, tcm.LINK_Y, 0x1280)
        self._call_jsl(h, "Manta_GaleStaggerSpot_Long")
        self.assertEqual(self._get16(h, tcm.MANTA_X + 2), 0x0C00 + 134, "Staggered Gale must park 30px beside Link")

        self._put16(h, tcm.LINK_X, 0x0C00 + 240)  # right edge -> left by 30 = 218 <= 222
        self._call_jsl(h, "Manta_GaleStaggerSpot_Long")
        gx_local = self._get16(h, tcm.MANTA_X + 2) - 0x0C00
        self.assertTrue(34 <= gx_local <= 222, f"Staggered Gale local X={gx_local} must stay in [34..222]")

        # 5. Knockback clamp zeroes $27/$28 both on carrier AND during air hop (AirFrom != 0)
        h.put(tcm.MANTA_RIDE_STATE, 0)
        h.put(tcm.MANTA_AIR_FROM, 1)
        h.put(0x0027, 0x18)
        h.put(0x0028, 0xE8)
        self._call_jsl(h, "Manta_KeepLinkOnCarrier_Long")
        self.assertEqual((h.get(0x0027), h.get(0x0028)), (0, 0), "Air-hop hit must zero recoil $27/$28")

        h.put(tcm.MANTA_AIR_FROM, 0)
        h.put(0x0027, 0x14)
        h.put(0x0028, 0x14)
        self._call_jsl(h, "Manta_KeepLinkOnCarrier_Long")
        self.assertEqual((h.get(0x0027), h.get(0x0028)), (0x14, 0x14), "Free open-sky recoil stays untouched")

        # 6. Steady carrier glide caps: Mother slow-cap 1 px/f while slashing / inhaling / airborne
        h.put(tcm.MANTA_MPAT, 1)  # !MPat_Sweep
        self._put16(h, MANTA_MPAT_TMR, 100)
        h.put(tcm.MANTA_STATE + 0, 0)
        h.put(tcm.MANTA_ECL_TMR, 0)
        h.put(tcm.MANTA_VORTEX_TMR, 0)
        h.put(tcm.MANTA_RIDE_STATE, 1)
        h.put(tcm.LINK_SWORD_TMR, 0)
        h.put(tcm.GUST_JAR_STATE, 0)
        h.put(0x0024, 0)
        self._put16(h, MANTA_MPOS_X, 0x0C80)
        self._put16(h, MANTA_MPOS_Y, 0x1288)
        self._put16(h, tcm.MANTA_X + 0, 0x0C80)
        self._put16(h, tcm.MANTA_Y + 0, 0x1288)
        # Call via Manta_Director_Long with far target to inspect actual step cap
        self._call_jsl(h, "Manta_Director_Long", x=0)
        dx_ride_sweep = abs(self._get16(h, MANTA_MPOS_X) - 0x0C80)
        self.assertLessEqual(dx_ride_sweep, 2, "Riding Mother during Sweep must cap speed <= 2 px/f")

        self._put16(h, MANTA_MPOS_X, 0x0C40)
        self._put16(h, tcm.MANTA_X + 0, 0x0CA0)
        h.put(tcm.MANTA_MPAT, 0)
        h.put(tcm.LINK_SWORD_TMR, 2)  # slashing -> 1 px/f cap
        self._call_jsl(h, "Manta_Director_Long", x=0)
        self.assertEqual(abs(self._get16(h, MANTA_MPOS_X) - 0x0C40), 1, "Slashing must steady Mother glide to 1 px/f")

        # 7. Storm Vortex push eases to 0.5 px/f on narrow Gale (RideState == 2) vs 0.75 px/f on Mother
        h.put(tcm.MANTA_PHASE2, 1)
        h.put(tcm.BOSSFX_HOST_STAGE, 2)
        h.put(tcm.MANTA_VORTEX_TMR, 60)
        h.put(tcm.MANTA_VORTEX_DIR, 1)
        h.put(tcm.MANTA_RIDE_STATE, 2)  # narrow Gale
        h.put(0x005B, 0)
        h.put(0x0024, 0)
        self._put16(h, tcm.LINK_X, 0x0C80)
        for f in range(8):
            h.put(tcm.FRAME_CTR, f)
            h.put(tcm.MANTA_VORTEX_TMR, 60)
            self._call_jsl(h, "Manta_FxCombat_Long", x=0)
        gale_push = self._get16(h, tcm.LINK_X) - 0x0C80
        self.assertEqual(gale_push, 4, f"Vortex on narrow Gale must push 4/8 frames (0.5 px/f), got {gale_push}")

    def test_timing_delays_animation_queueing_and_eclipse_stagger_fade(self) -> None:
        h = self.make()
        self._init_combat(h)

        # 1. Gale barrel-roll anticipation: !Gale_RollF == 10 frames of Bank before Under ($80)
        h.put(tcm.MANTA_HP + 1, 3)
        h.put(tcm.MANTA_STATE + 1, 0)
        h.put(tcm.MANTA_ECL_TMR, 50)
        h.put(tcm.MANTA_LIGHT_CASTER, 1)
        h.put(MANTA_GALE_FLIP, 0)
        # First tick initiates roll with !Gale_RollF = 10
        h.put(tcm.MANTA_BREATHER, 0)
        self._call_jsl(h, "Manta_EclipseStep_Long", x=0)
        self.assertEqual(h.get(MANTA_GALE_FLIP), 10, "Gale roll must start at !Gale_RollF == 10 frames")
        # Mid-roll pose must be !MPose_Bank (2), and CoolFrozen/CanArmSpotlight must freeze/block
        self._call_jsl(h, "Manta_GaleFlipPose_Long", x=1)
        self.assertTrue(h.cpu.c)
        self.assertEqual(h.cpu.a & 0xFF, 2, "Mid-roll Gale pose must be !MPose_Bank (2)")

        h.put(tcm.MANTA_ECL_TMR, 0)
        self._call_jsl(h, "Manta_CoolFrozen_Long")
        self.assertTrue(h.cpu.c, "Active Gale roll (GaleFlip & $7F != 0) must freeze cooldowns")
        self._call_jsl(h, "Manta_CanArmSpotlight_Long")
        self.assertFalse(h.cpu.c, "Active Gale roll must queue/block new spotlights")

        # Tick 10 more roll frames -> flips cleanly to belly-up $80 (!MPose_Under = 3)
        h.put(tcm.MANTA_ECL_TMR, 50)
        for _ in range(10):
            self._call_jsl(h, "Manta_EclipseStep_Long", x=0)
        self.assertEqual(h.get(MANTA_GALE_FLIP), 0x80, "After 10 roll frames Gale must finish belly-up ($80)")
        self._call_jsl(h, "Manta_GaleFlipPose_Long", x=1)
        self.assertEqual(h.cpu.a & 0xFF, 3, "Belly-up Gale pose must be !MPose_Under (3)")

        # 2. Flash and Charge/Recover states cleanly queue spotlights
        h.put(tcm.MANTA_ECL_TMR, 0)
        h.put(MANTA_GALE_FLIP, 0)
        h.put(tcm.MANTA_BREATHER, 0)
        h.put(tcm.MANTA_STATE + 0, 0)
        h.put(tcm.MANTA_STATE + 1, 0)
        h.put(MANTA_FLASH + 0, 8)
        self._call_jsl(h, "Manta_CoolFrozen_Long")
        self.assertTrue(h.cpu.c, "Active Mother hit-flash must freeze cooldowns")
        h.put(MANTA_FLASH + 0, 0)
        h.put(tcm.MANTA_STATE + 0, 1)  # !MState_Charge
        self._call_jsl(h, "Manta_CanArmSpotlight_Long")
        self.assertFalse(h.cpu.c, "Active orb charge must queue new spotlights")
        h.put(tcm.MANTA_STATE + 0, 4)  # !MState_Recover
        self._call_jsl(h, "Manta_CanArmSpotlight_Long")
        self.assertFalse(h.cpu.c, "Active stagger recovery must queue new spotlights")
        h.put(tcm.MANTA_STATE + 0, 0)
        self._call_jsl(h, "Manta_CanArmSpotlight_Long")
        self.assertTrue(h.cpu.c, "Idle arena with breather=0 must allow spotlight arming")

        # 3. Mirror Light fades IMMEDIATELY to !Ecl_Fade (32) when caster is staggered or hurt
        h.put(tcm.MANTA_HP + 0, 3)
        h.put(tcm.MANTA_LIGHT_CASTER, 0)
        h.put(tcm.MANTA_STATE + 0, 2)  # !MState_Staggered!
        h.put(tcm.MANTA_ECL_TMR, 70)   # active beam
        self._call_jsl(h, "Manta_EclipseStep_Long", x=0)
        self.assertEqual(h.get(tcm.MANTA_ECL_TMR), 32, "Staggering caster must fade Mirror Light immediately to !Ecl_Fade (32)")

        # Verify beam color alternates cleanly between warm gold RGB (31,29,20) and (31,27,14) (no dim-tell leak)
        h.put(tcm.MANTA_STATE + 0, 0)
        h.put(tcm.MANTA_ECL_TMR, 60)
        h.put(tcm.FRAME_CTR, 0x00)
        self._call_jsl(h, "Manta_EclipseStep_Long", x=0)
        self.assertEqual((h.get(0x009C) & 0x1F, h.get(0x009D) & 0x1F, h.get(0x009E) & 0x1F), (31, 29, 20))
        h.put(tcm.MANTA_ECL_TMR, 60)
        h.put(tcm.FRAME_CTR, 0x02)
        self._call_jsl(h, "Manta_EclipseStep_Long", x=0)
        self.assertEqual((h.get(0x009C) & 0x1F, h.get(0x009D) & 0x1F, h.get(0x009E) & 0x1F), (31, 27, 14))

        # 4. Aggro Mother 20f pre-switch anticipation windup (holds altitude, rumbles at 20, shimmers 4f)
        h.put(tcm.MANTA_PHASE2, 1)
        h.put(tcm.MANTA_HP + 1, 0)
        h.put(tcm.MANTA_STATE + 1, 5)
        h.put(tcm.MANTA_HP + 0, 3)
        h.put(tcm.MANTA_STATE + 0, 0)
        h.put(tcm.MANTA_WITHDRAW, 3)
        h.put(tcm.MANTA_MPAT, 0)
        h.put(tcm.MANTA_STANCE, 0)
        h.put(tcm.MANTA_ECL_TMR, 0)
        h.put(tcm.MANTA_BOLT_TMR, 0)
        h.put(tcm.MANTA_VORTEX_TMR, 0)
        h.put(tcm.MANTA_SHIELD_CHG, 0)
        h.put(MANTA_FLASH + 0, 0)
        self._put16(h, tcm.MANTA_STANCE_TMR, 21)
        self._put16(h, MANTA_MPOS_Y, 0x1298)
        h.put(0x012E, 0)
        h.put(tcm.FRAME_CTR, 0x04)  # (& 4 != 0 -> opposite crimson shimmer!)
        self._call_jsl(h, "Manta_Director_Long", x=0)
        self.assertEqual(self._get16(h, tcm.MANTA_STANCE_TMR), 20)
        self.assertEqual(h.get(tcm.MANTA_STANCE), 0, "Stance must NOT flip during 20f windup")
        self.assertEqual(h.get(0x012E), 0x2D, "Stance windup t=20 must trigger low rumble SFX2.$2D")
        self.assertEqual(self._get16(h, 0x7EC5A8), 0x0C55, "Windup shimmer must flash opposite crimson on ($1A & 4)")
        self.assertEqual(h.get(tcm.MANTA_STANCE_PAL), 3, "Windup crimson shimmer must cache state 3 in Manta_StancePal")
        self.assertEqual(self._get16(h, MANTA_MPOS_Y), 0x1298, "Mother must hold altitude during windup")
        # Clear any pre-HIGH surge Manta_BankSlide armed while Link rode Mother before testing Storm Bolt!
        h.put(tcm.MANTA_BANK_SLIDE, 0)
        h.put(tcm.MANTA_BANK_THROW, 0)

        # 5. Storm Bolt tell totals (52 single / 68 line) & Gale Dive tells (48 calm / 42 storm) & 30f volley + 24f breather
        h.put(tcm.MANTA_HP + 1, 2)
        h.put(tcm.MANTA_STATE + 1, 0)
        h.put(tcm.MANTA_RIDE_STATE, 1)
        h.put(tcm.MANTA_BREATHER, 0)
        h.put(tcm.MANTA_BOLT_TMR, 0)
        h.put(tcm.MANTA_BOLT_COOL, 0)
        self._call_jsl(h, "Manta_BoltStep_Long", x=0)
        self.assertEqual(h.get(tcm.MANTA_BOLT_TMR), 52, "Single Storm Bolt must arm with !Bolt_Total == 52")

        h.put(tcm.MANTA_HP + 1, 0)
        h.put(tcm.MANTA_BOLT_TMR, 0)
        h.put(tcm.MANTA_BOLT_COOL, 0)
        self._call_jsl(h, "Manta_BoltStep_Long", x=0)
        self.assertEqual(h.get(tcm.MANTA_BOLT_TMR), 68, "Line Storm Bolt must arm with !BoltL_Total == 68")

        # AfterOrb: storm Gale 2nd volley = 30f; finishing orb sets 24f post-orb breather
        h.put(tcm.MANTA_PHASE2, 1)
        h.put(MANTA_VOLLEY, 0)
        h.put(tcm.MANTA_BREATHER, 0)
        self._call_jsl(h, "Manta_AfterOrb_Long", x=1)
        self.assertTrue(h.cpu.c)
        self.assertEqual(h.get(tcm.MANTA_TIMER + 1), 30, "Storm Gale 2nd-orb volley must telegraph 30f")
        self._call_jsl(h, "Manta_AfterOrb_Long", x=1)
        self.assertFalse(h.cpu.c)
        self.assertEqual(h.get(tcm.MANTA_BREATHER), 24, "Completed orb must arm 24f post-orb breather")

    def test_gale_viewport_clamp_bg2_away_hide_and_intro_banner_suppress(self) -> None:
        h = self.make()
        self._init_combat(h)

        # 1. Gale viewport clamp [34..222] across extreme Link/target coordinates (0 viewport_clip!)
        for link_local_x, raw_local_x in ((10, 2), (245, 250), (120, 245), (130, 5), (40, 160)):
            with self.subTest(link=link_local_x, raw=raw_local_x):
                self._put16(h, 0x000A, 0x0C00 + link_local_x)
                self._put16(h, 0x0000, 0x0C00 + raw_local_x)
                self._call_jsl(h, "Manta_ClampGaleX_Long", a=(0x0C00 + raw_local_x), mf=False)
                clamped = self._get16(h, 0x0000) - 0x0C00
                self.assertTrue(34 <= clamped <= 222, f"Clamped Gale X={clamped} escaped [34..222]")

        # Verify Manta_CastBias_Long keeps Gale in [34..222] even near right/left screen edge
        h.put(tcm.MANTA_ECL_TMR, 40)
        h.put(tcm.MANTA_LIGHT_CASTER, 1)
        h.put(tcm.MANTA_RIDE_STATE, 0)
        for mode in (0, 2, 3):
            h.put(tcm.MANTA_ECL_MODE, mode)
            for lx in (12, 232):
                self._put16(h, tcm.LINK_X, 0x0C00 + lx)
                self._put16(h, tcm.LINK_Y, 0x12A0)
                self._put16(h, 0x0000, 0x0C00 + lx)
                self._put16(h, 0x0002, 0x1240)
                self._call_jsl(h, "Manta_CastBias_Long", x=4)
                gx = self._get16(h, 0x0000) - 0x0C00
                self.assertTrue(34 <= gx <= 222, f"CastBias mode={mode} lx={lx} produced Gale X={gx} outside [34..222]")

        # 1b. Gale Dive tell + dash + orbit exit stay strictly inside [34..222] (both Calm +-5 & Storm +-6)
        MANTA_DIVE_T = 0x7ED4D8
        MANTA_DIVE_Y = 0x7ED4D9
        MANTA_DIVE_DIR = 0x7ED4DB
        MANTA_DIVE_LEFT = 0x7ED4DC
        for phase2 in (0, 1):
            for dive_dir in (0x01, 0xFF):
                with self.subTest(phase2=phase2, dive_dir=dive_dir):
                    h.put(tcm.MANTA_PHASE2, phase2)
                    h.put(tcm.MANTA_STATE + 1, 6)  # !MState_Dive
                    h.put(MANTA_DIVE_T, 3)
                    self._put16(h, MANTA_DIVE_Y, 0x1278)
                    h.put(MANTA_DIVE_DIR, dive_dir)
                    h.put(MANTA_DIVE_LEFT, 0)
                    h.put(tcm.MANTA_RIDE_STATE, 0)
                    self._put16(h, tcm.LINK_X, 0x0C80)
                    self._put16(h, tcm.LINK_Y, 0x1220)  # off dive row so no hit
                    dash_frames = 0
                    for step in range(80):
                        was_dash = h.get(MANTA_DIVE_T) == 0
                        self._call_jsl(h, "Manta_DiveTick_Long", x=1)
                        gx = self._get16(h, tcm.MANTA_X + 2) - 0x0C00
                        self.assertTrue(
                            34 <= gx <= 222,
                            f"Dive phase2={phase2} dir={dive_dir:#x} step={step}: Gale X={gx} escaped [34..222]",
                        )
                        if was_dash:
                            dash_frames += 1
                        if h.get(tcm.MANTA_STATE + 1) == 0:  # !MState_Orbit
                            break
                    self.assertEqual(h.get(tcm.MANTA_STATE + 1), 0, "Dive must exit cleanly to !MState_Orbit")
                    self.assertGreaterEqual(
                        dash_frames, 25, f"Dive must cross arena (not frame-1 abort), got {dash_frames} dash frames"
                    )

        # 2. Mother parked Away (Withdraw == 2) hides BG2 ($1C bit 1 == 0); Gale death restores BG2 on return
        h.put(0x001C, 0x17)
        h.put(tcm.MANTA_WITHDRAW, 1)
        h.put(tcm.MANTA_MPAT, 4)  # !MPat_Away
        h.put(tcm.MANTA_HP + 1, 2)
        h.put(tcm.MANTA_HP + 0, 2)
        self._call_jsl(h, "Manta_Director_Long", x=0)
        self.assertEqual(h.get(tcm.MANTA_WITHDRAW), 2)
        self.assertEqual(h.get(0x001C) & 0x02, 0, "Parking Mother offscreen (Withdraw==2) must clear BG2 bit in $1C")

        h.put(tcm.MANTA_HP + 1, 0)  # Gale dies -> Mother returns & re-enables BG2
        self._call_jsl(h, "Manta_Director_Long", x=0)
        self.assertEqual(h.get(tcm.MANTA_WITHDRAW), 3)
        self.assertEqual(h.get(0x001C) & 0x02, 0x02, "Mother return must re-enable BG2 bit in $1C")

        # 3. Intro cinematic .wait & .fly clear $7E04A0 (0 B1 floor banner over sky intro)
        h.put(tcm.MANTA_INTRO_STEP, 1)  # !Intro_Wait
        h.put(tcm.GAMEMODE, 0x07)
        h.put(tcm.SUBMODULE, 0x07)
        h.put(tcm.SUBSUBMODULE, 0x04)
        h.put(0x04A0, 0x01)
        self._call_jsl(h, "Manta_IntroCine_Long", x=0)
        self.assertEqual(h.get(0x04A0), 0x00, "Intro .wait must clear $7E04A0 (suppress B1 banner)")

        h.put(tcm.MANTA_INTRO_STEP, 3)  # !Intro_Fly
        h.put(0x7ED4D7, 10)
        h.put(0x04A0, 0x01)
        self._call_jsl(h, "Manta_IntroCine_Long", x=0)
        self.assertEqual(h.get(0x04A0), 0x00, "Intro .fly must keep $7E04A0 cleared")

    def test_r5_mother_no_mouth_blasts_on_back_and_solo_aggro_distance_surge(self) -> None:
        h = self.make()
        self._init_combat(h)

        # 0. Manta_PatternsReset_Long clears Manta_BankSlide, Manta_BankThrow, Manta_AggroSep
        h.put(tcm.MANTA_BANK_SLIDE, 0xCC)
        h.put(tcm.MANTA_BANK_THROW, 0x99)
        h.put(tcm.MANTA_AGGRO_SEP, 0x77)
        self._call_jsl(h, "Manta_PatternsReset_Long")
        self.assertEqual(h.get(tcm.MANTA_BANK_SLIDE), 0, "PatternsReset must clear Manta_BankSlide")
        self.assertEqual(h.get(tcm.MANTA_BANK_THROW), 0, "PatternsReset must clear Manta_BankThrow")
        self.assertEqual(h.get(tcm.MANTA_AGGRO_SEP), 0, "PatternsReset must clear Manta_AggroSep")

        # 1. Mother NEVER charges mouth orbs or arms Mirror Light while Link stands on her back (RideState == 1)
        h.put(tcm.MANTA_PHASE2, 0)
        h.put(tcm.MANTA_HP + 0, 4)
        h.put(tcm.MANTA_HP + 1, 4)
        h.put(tcm.MANTA_STATE + 0, 0)
        h.put(tcm.MANTA_STATE + 1, 0)
        h.put(tcm.MANTA_MPAT, 0)
        h.put(tcm.MANTA_BREATHER, 0)
        h.put(tcm.MANTA_RIDE_STATE, 1)  # standing on Mother!
        h.put(tcm.MANTA_TIMER + 0, 0)
        self._call_jsl(h, "Manta_MayCharge_Long", a=0, x=0)
        self.assertFalse(h.cpu.c, "Mother must NEVER charge mouth orb while Link rides her back (Calm)")
        self.assertEqual(h.get(tcm.MANTA_TIMER + 0), 50)

        # Mirror Light gate also blocks Mother (LightCaster == 0) while RideState == 1
        h.put(tcm.MANTA_LIGHT_CASTER, 0)
        self._call_jsl(h, "Manta_EclMayArm_Long")
        self.assertFalse(h.cpu.c, "Manta_EclMayArm_Long must refuse Mother Mirror Light while Link rides Mother")

        # Storm Solo Aggro: Mother still refuses mouth orb while RideState == 1
        h.put(tcm.MANTA_PHASE2, 1)
        h.put(tcm.MANTA_HP + 1, 0)
        h.put(tcm.MANTA_STATE + 1, 5)
        h.put(tcm.MANTA_WITHDRAW, 3)
        h.put(tcm.MANTA_STANCE, 1)
        self._put16(h, tcm.MANTA_X + 0, 0x0C50)
        self._put16(h, tcm.MANTA_Y + 0, 0x1258)
        self._put16(h, tcm.LINK_X, 0x0CC0)
        self._put16(h, tcm.LINK_Y, 0x1298)
        h.put(tcm.MANTA_RIDE_STATE, 1)
        self._call_jsl(h, "Manta_MayCharge_Long", a=0, x=0)
        self.assertFalse(h.cpu.c, "Mother must NEVER charge mouth orb while RideState == 1 even in Solo Aggro HIGH")

        # 2. Solo Aggro Mother distance & HIGH altitude gating (reads Manta_MPosX/Y, >= 48 in LOW;
        #    HIGH altitude Y <= $64 allows firing from all 3 upper-sky perches Left/Center/Right when Link is on Pad).
        h.put(tcm.MANTA_RIDE_STATE, 3)  # Link safely on Cloud Pad
        h.put(tcm.MANTA_PAD_TIME, 80)
        # LOW stance crowding (|dx| = 44 < 48) blocked even if transient raw Manta_X+0 is far!
        self._put16(h, tcm.LINK_X, 0x0C80)        # centre 0x0C88
        self._put16(h, tcm.LINK_Y, 0x1298)        # centre 0x12A4 (on Cloud Pad)
        self._put16(h, MANTA_MPOS_X, 0x0C88 + 44) # actual eased |dx| = 44 (< 48)
        self._put16(h, MANTA_MPOS_Y, 0x1298)
        self._put16(h, tcm.MANTA_X + 0, 0x0C30)   # transient orbit X far away (|dx|=88) must NOT fool gate!
        self._put16(h, tcm.MANTA_Y + 0, 0x1298)
        h.put(tcm.MANTA_STANCE, 0)
        self._call_jsl(h, "Manta_MayCharge_Long", a=0, x=0)
        self.assertFalse(h.cpu.c, "Solo Aggro LOW Mother must not fire mouth orb while crowding Link (|dx|=44 < 48)")
        self._put16(h, MANTA_MPOS_X, 0x0C88 - 48) # exact |dx| = 48 in LOW -> orb allowed, Mirror Light blocked
        self._call_jsl(h, "Manta_MayCharge_Long", a=0, x=0)
        self.assertTrue(h.cpu.c, "Solo Aggro LOW Mother with |dx|==48 must be allowed to fire mouth orbs")
        h.put(tcm.MANTA_LIGHT_CASTER, 0)
        self._call_jsl(h, "Manta_EclMayArm_Long")
        self.assertFalse(h.cpu.c, "LOW stance must NOT arm Mirror Light")

        # HIGH stance still climbing (local Y = $88 > $67) even with horizontal separation -> blocked!
        h.put(tcm.MANTA_STANCE, 1)
        self._put16(h, MANTA_MPOS_X, 0x0C50)      # |dx| = 56
        self._put16(h, MANTA_MPOS_Y, 0x1288)
        self._put16(h, tcm.MANTA_X + 0, 0x0C50)
        self._put16(h, tcm.MANTA_Y + 0, 0x125F)   # transient orbit Y=$5F must NOT fool gate!
        self._call_jsl(h, "Manta_MayCharge_Long", a=0, x=0)
        self.assertFalse(h.cpu.c, "HIGH Aggro Mother must reach HIGH altitude before firing mouth orb")
        self._call_jsl(h, "Manta_EclMayArm_Long")
        self.assertFalse(h.cpu.c, "HIGH Aggro Mother must reach HIGH altitude before arming Mirror Light")

        # Once at HIGH upper-sky altitude (Y=$5F, clear below HUD) while Link is on Cloud Pad (Y=$98): ALL 3 perches allow BOTH!
        self._put16(h, MANTA_MPOS_Y, 0x125F)
        self._put16(h, tcm.MANTA_Y + 0, 0x125F)
        for perch in (0x50, 0x80, 0xB0):
            self._put16(h, MANTA_MPOS_X, 0x0C00 + perch)
            self._put16(h, tcm.MANTA_X + 0, 0x0C00 + perch)
            self._call_jsl(h, "Manta_MayCharge_Long", a=0, x=0)
            self.assertTrue(h.cpu.c, f"HIGH upper-sky perch ${perch:02X} at Y=$5F must fire orbs at Link on Cloud Pad")
            self._call_jsl(h, "Manta_EclMayArm_Long")
            self.assertTrue(h.cpu.c, f"HIGH upper-sky perch ${perch:02X} at Y=$5F must arm Mirror Light at Link on Cloud Pad")

        # Eye-level crowding in HIGH (Link floating near Y=$5F with |dx|=44 < 48) stays blocked!
        self._put16(h, tcm.LINK_Y, 0x125F)
        self._put16(h, MANTA_MPOS_X, 0x0C88 - 44)
        self._call_jsl(h, "Manta_MayCharge_Long", a=0, x=0)
        self.assertFalse(h.cpu.c, "Eye-level crowding |dx|=44 at HIGH Y must stay blocked")
        self._put16(h, tcm.LINK_Y, 0x1298)

        # 3. Upper-screen Y=$5F & 3-perch cycling (Left $50 / Center $80 / Right $B0 strictly in [80..176], horns clear below HUD)
        h.put(tcm.MANTA_ECL_TMR, 0)
        h.put(tcm.MANTA_VORTEX_TMR, 0)
        h.put(tcm.MANTA_BOLT_TMR, 0)
        h.put(tcm.MANTA_SHIELD_CHG, 0)
        h.put(MANTA_FLASH + 0, 0)
        h.put(tcm.MANTA_RIDE_STATE, 3)

        # Transition LOW -> HIGH with Pad left ($48): Right ($B0) -> Center ($80) -> Left ($50)
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, 0x0C48)
        h.put(tcm.MANTA_STANCE, 0)
        self._put16(h, tcm.MANTA_STANCE_TMR, 1)
        self._call_jsl(h, "Manta_AggroStanceStep_Long")
        self.assertEqual(h.get(tcm.MANTA_STANCE), 1)
        self.assertEqual(h.get(tcm.MANTA_AGGRO_SEP) & 0x80, 0, "Pad left must choose Right->Center->Left perch order")
        perch_coords = []
        for tmr in (320, 200, 80):
            self._put16(h, tcm.MANTA_STANCE_TMR, tmr)
            self._call_jsl(h, "Manta_AggroStanceStep_Long")
            tx = self._get16(h, 0x0000) - 0x0C00
            ty = self._get16(h, 0x0002) - 0x1200
            self.assertTrue(92 <= ty <= 98, f"HIGH Mother target Y={ty} must be in $5C..$62 (92..98) below HUD")
            self.assertTrue(80 <= tx <= 176, f"Perch X={tx} must stay strictly inside [80..176]")
            perch_coords.append(tx)
        self.assertTrue(169 <= perch_coords[0] <= 176, f"Pad left bucket 0 must take Right ($B0), got {perch_coords[0]}")
        self.assertTrue(121 <= perch_coords[1] <= 135, f"Pad left bucket 1 must take Center ($80), got {perch_coords[1]}")
        self.assertTrue(80 <= perch_coords[2] <= 87, f"Pad left bucket 2 must take Left ($50), got {perch_coords[2]}")

        # Transition LOW -> HIGH with Pad right ($B8): Left ($50) -> Center ($80) -> Right ($B0)
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, 0x0CB8)
        h.put(tcm.MANTA_STANCE, 0)
        self._put16(h, tcm.MANTA_STANCE_TMR, 1)
        self._call_jsl(h, "Manta_AggroStanceStep_Long")
        self.assertEqual(h.get(tcm.MANTA_AGGRO_SEP) & 0x80, 0x80, "Pad right must choose Left->Center->Right perch order")
        perch_coords_r = []
        for tmr in (320, 200, 80):
            self._put16(h, tcm.MANTA_STANCE_TMR, tmr)
            self._call_jsl(h, "Manta_AggroStanceStep_Long")
            perch_coords_r.append(self._get16(h, 0x0000) - 0x0C00)
        self.assertTrue(80 <= perch_coords_r[0] <= 87, f"Pad right bucket 0 must take Left ($50), got {perch_coords_r[0]}")
        self.assertTrue(121 <= perch_coords_r[1] <= 135, f"Pad right bucket 1 must take Center ($80), got {perch_coords_r[1]}")
        self.assertTrue(169 <= perch_coords_r[2] <= 176, f"Pad right bucket 2 must take Right ($B0), got {perch_coords_r[2]}")

        # 4. Recover after stagger latches bit 6 of Manta_AggroSep -> exiting Recover immediately arms 28f pre-HIGH surge warning!
        #    When Link rides Mother during pre-HIGH surge, Manta_BankSlide (bit6=1, bit7 toward Pad) counts down -> Manta_BankThrow!
        h.put(tcm.MANTA_PUFF_MASK + 0, 0x07)
        h.put(tcm.MANTA_STANCE, 0)
        self._put16(h, tcm.MANTA_STANCE_TMR, 350)
        h.put(tcm.MANTA_STATE + 0, 4)  # !MState_Recover
        h.put(tcm.MANTA_AGGRO_SEP, 0)
        h.put(tcm.MANTA_BANK_SLIDE, 0)
        h.put(tcm.MANTA_BANK_THROW, 0)
        self._call_jsl(h, "Manta_AggroStanceStep_Long")
        self.assertEqual(h.get(tcm.MANTA_AGGRO_SEP) & 0x40, 0x40, "Recover in Solo Aggro must latch bit 6 of Manta_AggroSep")

        # Exit Recover -> Orbit with Link riding Mother and Cloud Pad to Mother's Left (bit 7 = 1)
        h.put(tcm.MANTA_STATE + 0, 0)
        h.put(tcm.MANTA_RIDE_STATE, 1)
        self._put16(h, tcm.MANTA_X + 0, 0x0CA0)
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, 0x0C50)  # Pad Left -> bit 7 = $80
        self._call_jsl(h, "Manta_AggroStanceStep_Long")
        slide_val = h.get(tcm.MANTA_BANK_SLIDE)
        self.assertEqual(slide_val & 0x40, 0x40, "Mother pre-HIGH surge must set bit 6 = 1 in Manta_BankSlide")
        self.assertEqual(slide_val & 0x80, 0x80, "Pad Left of Mother must set bit 7 = 1 (-X) in Manta_BankSlide")
        self.assertEqual(slide_val & 0x3F, 28, "Recover->HIGH surge must start 28f warning countdown")

        # Move Cloud Pad to Mother's Right -> next tick flips bit 7 = 0 (+X)
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, 0x0CD0)
        self._call_jsl(h, "Manta_AggroStanceStep_Long")
        slide_val2 = h.get(tcm.MANTA_BANK_SLIDE)
        self.assertEqual(slide_val2 & 0xC0, 0x40, "Pad Right of Mother must set bit 6=1, bit 7=0 (+X)")
        self.assertEqual(slide_val2 & 0x3F, 27)

        # Tick remaining 27 frames with Link STILL ignoring warning on Mother -> flips to HIGH + arms Manta_BankThrow!
        for _ in range(27):
            self._call_jsl(h, "Manta_AggroStanceStep_Long")
        self.assertEqual(h.get(tcm.MANTA_STANCE), 1, "After 28f warning Mother must commit to HIGH Aggro")
        self.assertEqual(h.get(tcm.MANTA_BANK_SLIDE), 0, "Committing HIGH surge must clear Manta_BankSlide")
        self.assertEqual(h.get(tcm.MANTA_BANK_THROW), 18, "Ignoring surge warning on Mother must arm 18f Manta_BankThrow toward Right Pad")
        self.assertGreater(h.get(tcm.MANTA_AGGRO_SEP) & 0x3F, 0, "Entering HIGH must arm rapid separation climb timer")

        # Manta_OnBody_Long rejects Mother re-gluing while Manta_BankThrow != 0!
        self._put16(h, MANTA_MOTHER_PREV_X, 0x0CA0)
        self._put16(h, MANTA_MOTHER_PREV_Y, 0x1298)
        self._put16(h, 0x0000, 0x0CA0)
        self._put16(h, 0x0002, 0x1296)
        self._call_jsl(h, "Manta_OnBody_Long", y=0, mf=False)
        self.assertFalse(h.cpu.c, "Manta_OnBody_Long must reject re-attachment while Manta_BankThrow != 0")

        # 5. Strip-Then-Surge Prompt: in Solo Aggro LOW Orbit, stripping PuffMask+0 -> 0 clamps StanceTmr <= 32
        #    and within 4 frames arms the 28f surge warning (SFX2.$2D + Manta_BankSlide) then climbs HIGH!
        h.put(tcm.MANTA_STANCE, 0)
        h.put(tcm.MANTA_STATE + 0, 0)  # !MState_Orbit
        h.put(tcm.MANTA_RIDE_STATE, 1)
        h.put(tcm.MANTA_BANK_SLIDE, 0)
        h.put(tcm.MANTA_BANK_THROW, 0)
        h.put(tcm.MANTA_AGGRO_SEP, 0)
        h.put(tcm.MANTA_PUFF_MASK + 0, 0)
        self._put16(h, tcm.MANTA_STANCE_TMR, 220)
        h.put(0x012E, 0)
        self._call_jsl(h, "Manta_AggroStanceStep_Long")
        self.assertLessEqual(self._get16(h, tcm.MANTA_STANCE_TMR), 32, "Stripping Mother bare in LOW Solo Aggro must clamp StanceTmr <= 32")
        for _ in range(4):
            if h.get(tcm.MANTA_BANK_SLIDE) & 0x40:
                break
            self._call_jsl(h, "Manta_AggroStanceStep_Long")
        self.assertEqual(h.get(tcm.MANTA_BANK_SLIDE) & 0x40, 0x40, "Strip-then-surge must trigger 28f surge warning within 4 frames")
        self.assertEqual(h.get(0x012E), 0x2D, "Strip-then-surge warning must play rumble SFX2.$2D")

    def test_r5_air_carry_cancels_opposite_dpad_and_pad_glide_forgiveness(self) -> None:
        h = self.make()
        self._init_combat(h)

        # Park Cloud Pad far away while testing pure Manta_AirCarry_Long D-pad logic
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, 0x0C20)
        self._put16(h, tcm.MANTA_CLOUD_PAD_Y, 0x12C0)
        h.put(tcm.MANTA_HP + 1, 4)
        h.put(tcm.MANTA_BANK_THROW, 0)

        # 1. Gale moving Right (+3 px), Link airborne holding LEFT ($F0=$02, opposite!) -> cancel AirFrom & zero drag!
        self._put16(h, MANTA_GALE_PREV_X, 0x0C80)
        self._put16(h, MANTA_GALE_PREV_Y, 0x1270)
        self._put16(h, tcm.MANTA_X + 2, 0x0C83)
        self._put16(h, tcm.MANTA_Y + 2, 0x1270)
        self._put16(h, tcm.LINK_X, 0x0C70)
        self._put16(h, tcm.LINK_Y, 0x1260)
        h.put(tcm.MANTA_AIR_FROM, 2)
        h.put(0x00F0, 0x02)  # Holding Left (opposite +3 carrier delta!)
        self._call_jsl(h, "Manta_AirCarry_Long")
        self.assertEqual(self._get16(h, tcm.LINK_X), 0x0C70, "Holding Left opposite Right-moving Gale must NOT drag Link right")
        self.assertEqual(h.get(tcm.MANTA_AIR_FROM), 0, "Opposing D-pad must cancel Manta_AirFrom")

        # 2. Gale moving Left (-3 px), Link holding RIGHT ($F0=$01, opposite!) -> cancel AirFrom & zero drag!
        self._put16(h, MANTA_GALE_PREV_X, 0x0C80)
        self._put16(h, tcm.MANTA_X + 2, 0x0C7D)
        self._put16(h, tcm.LINK_X, 0x0C90)
        h.put(tcm.MANTA_AIR_FROM, 2)
        h.put(0x00F0, 0x01)  # Holding Right (opposite -3 carrier delta!)
        self._call_jsl(h, "Manta_AirCarry_Long")
        self.assertEqual(self._get16(h, tcm.LINK_X), 0x0C90, "Holding Right opposite Left-moving Gale must NOT drag Link left")
        self.assertEqual(h.get(tcm.MANTA_AIR_FROM), 0)

        # 3. Same-direction or vertical dodge hop ($F0=$00 / $01 with +3) preserves helpful carry!
        self._put16(h, MANTA_GALE_PREV_X, 0x0C80)
        self._put16(h, tcm.MANTA_X + 2, 0x0C83)
        self._put16(h, tcm.LINK_X, 0x0C78)
        h.put(tcm.MANTA_AIR_FROM, 2)
        h.put(0x00F0, 0x00)  # Vertical hop (no horizontal input)
        self._call_jsl(h, "Manta_AirCarry_Long")
        self.assertEqual(self._get16(h, tcm.LINK_X), 0x0C7B, "Vertical hop must preserve helpful +3 carrier delta")
        self.assertEqual(h.get(tcm.MANTA_AIR_FROM), 2)

        # 4. Descending glide landing forgiveness in Manta_PadAirBoost_Long:
        #    Grazing the outer right rim (dx=+31, $29=-2 descending) clears AirFrom AND cushions Link 1 px inward!
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, 0x0C80)
        self._put16(h, tcm.MANTA_CLOUD_PAD_Y, 0x12A6)
        self._put16(h, tcm.LINK_X, 0x0C80 + 31 - 8)  # center = PadX + 31 (outer rim [24..33])
        self._put16(h, tcm.LINK_Y, 0x12A6 - 12)      # center = PadY
        h.put(0x0024, 0x0A)  # airborne
        h.put(0x0029, 0xFE)  # descending Z-velocity (-2)
        h.put(tcm.MANTA_AIR_FROM, 2)
        self._call_jsl(h, "Manta_PadAirBoost_Long")
        self.assertEqual(h.get(tcm.MANTA_AIR_FROM), 0, "Entering Cloud Pad air envelope must drop Manta_AirFrom drag")
        self.assertEqual(self._get16(h, tcm.LINK_X), 0x0C80 + 30 - 8, "Descending rim glide must gently cushion Link 1px toward Cloud Pad")

        # 5. Landing on Cloud Pad clears any active Manta_BankThrow & Manta_BankSlide
        h.put(tcm.MANTA_BANK_THROW, 0x92)
        h.put(tcm.MANTA_BANK_SLIDE, 0x8F)
        self._put16(h, 0x0000, 0x0C80 + 28)
        self._put16(h, 0x0002, 0x12A6 - 10)
        self._call_jsl(h, "Manta_PadStand_Long")
        self.assertTrue(h.cpu.c)
        self.assertEqual(h.get(tcm.MANTA_RIDE_STATE), 3)
        self.assertEqual(h.get(tcm.MANTA_BANK_THROW), 0, "Landing on Cloud Pad must clear Manta_BankThrow")
        self.assertEqual(h.get(tcm.MANTA_BANK_SLIDE), 0, "Landing on Cloud Pad must clear Manta_BankSlide")

    def test_r5_gale_bank_toward_pad_slide_throw_and_no_reglue(self) -> None:
        h = self.make()
        self._init_combat(h)

        # Setup: Link riding Gale (RideState == 2), Gale on Right ($00C0), Cloud Pad on Left ($0050)
        h.put(tcm.MANTA_PHASE2, 1)
        h.put(tcm.MANTA_HP + 1, 3)
        h.put(tcm.MANTA_STATE + 1, 0)
        h.put(tcm.MANTA_GALE_FLIP, 0)
        h.put(tcm.MANTA_BREATHER, 0)
        h.put(tcm.MANTA_ECL_TMR, 0)
        h.put(tcm.MANTA_BOLT_TMR, 0)
        h.put(tcm.MANTA_VORTEX_TMR, 0)
        h.put(tcm.MANTA_SHIELD_CHG, 0)
        h.put(MANTA_FLASH + 0, 0)
        h.put(MANTA_FLASH + 1, 0)
        h.put(tcm.MANTA_BANK_SLIDE, 0)
        h.put(tcm.MANTA_BANK_THROW, 0)
        h.put(tcm.MANTA_RIDE_STATE, 2)  # riding Gale!
        self._put16(h, tcm.MANTA_X + 2, 0x0CC0)
        self._put16(h, tcm.MANTA_Y + 2, 0x1260)
        self._put16(h, MANTA_GPOS_X, 0x0CC0)
        self._put16(h, MANTA_GPOS_Y, 0x1260)
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, 0x0C50)
        self._put16(h, tcm.MANTA_CLOUD_PAD_Y, 0x12A6)

        # 1. Gale wants to attack while Link rides her -> Manta_MayCharge_Long arms 30f Bank-Toward-Pad warning
        #    instead of casually entering !MState_Charge (!MPose_Bank)!
        self._call_jsl(h, "Manta_MayCharge_Long", a=1, x=1)
        self.assertFalse(h.cpu.c, "Gale must route through bank-toward-pad warning instead of sudden Charge/Bank")
        slide = h.get(tcm.MANTA_BANK_SLIDE)
        self.assertEqual(slide & 0x40, 0x00, "Gale bank warning must have bit 6 == 0")
        self.assertEqual(slide & 0x80, 0x80, "Pad Left of Gale must set bit 7 == 1 (-X) in Manta_BankSlide")
        self.assertEqual(slide & 0x3F, 30, "Gale bank warning must start at 30 frames")

        # 2. During warning, Gale actively banks/steers toward Cloud Pad (+40 beside PadX, PadY-18) at 2 px/f!
        self._call_jsl(h, "Manta_GaleBankSteer_Long")
        self.assertTrue(h.cpu.c, "Manta_GaleBankSteer_Long must override target while Gale bank warning is active")
        self.assertEqual(self._get16(h, 0x0000), 0x0C50 + 40, "Gale right of Pad must steer to PadX+40")
        self.assertEqual(self._get16(h, 0x0002), 0x12A6 - 18, "Gale must steer to PadY-18 for easy glide drop")
        self.assertEqual(self._get16(h, 0x0004), 2, "Gale bank approach must use smooth 2 px/f speed cap")

        # 3. During warning, Gale pose uses Hover/Spread wing-tilt flutter (NEVER casual !MPose_Bank == 2!)
        for f in (0x00, 0x04):
            h.put(tcm.FRAME_CTR, f)
            self._call_jsl(h, "Manta_GaleFlipPose_Long", x=1)
            self.assertTrue(h.cpu.c)
            self.assertIn(h.cpu.a & 0xFF, (0, 1), "Gale bank warning must flutter Hover/Spread, never casual Bank")

        # Even if State+1 were !MState_Charge while RideState==2, casual !MPose_Bank is suppressed
        h.put(tcm.MANTA_BANK_SLIDE, 0)
        h.put(tcm.MANTA_STATE + 1, 1)  # !MState_Charge
        self._call_jsl(h, "Manta_GaleFlipPose_Long", x=1)
        self.assertTrue(h.cpu.c)
        self.assertEqual(h.cpu.a & 0xFF, 1, "Riding Gale must suppress casual !MPose_Bank during Charge")
        h.put(tcm.MANTA_STATE + 1, 0)

        # Restore 30f warning and tick 29 frames -> still counting down (1 remaining), no throw yet
        h.put(tcm.MANTA_BANK_SLIDE, 0x80 | 30)
        for _ in range(29):
            self._call_jsl(h, "Manta_GaleFlipTick_Long")
        self.assertEqual(h.get(tcm.MANTA_BANK_SLIDE) & 0x3F, 1)
        self.assertEqual(h.get(tcm.MANTA_BANK_THROW), 0)
        self.assertEqual(h.get(tcm.MANTA_GALE_FLIP), 0)

        # 4. 30th frame with Link STILL riding Gale -> commits to Manta_BankThrow (18 | $80) + full side-roll!
        self._call_jsl(h, "Manta_GaleFlipTick_Long")
        self.assertEqual(h.get(tcm.MANTA_BANK_SLIDE), 0, "Throw commit must clear Manta_BankSlide")
        self.assertEqual(h.get(tcm.MANTA_BANK_THROW), 0x80 | 18, "Throw commit must arm 18f grace toward Left Cloud Pad")
        self.assertEqual(h.get(tcm.MANTA_GALE_FLIP), 10, "Throw commit must start Gale side-roll (!Gale_RollF=10)")

        # 5. No gluing to sideways Gale: Manta_OnBody_Long rejects footing while Manta_BankThrow != 0 OR GaleFlip != 0
        self._put16(h, MANTA_GALE_PREV_X, 0x0CC0)
        self._put16(h, MANTA_GALE_PREV_Y, 0x1260)
        self._put16(h, 0x0000, 0x0CC0)
        self._put16(h, 0x0002, 0x1260)
        self._call_jsl(h, "Manta_OnBody_Long", y=1, mf=False)
        self.assertFalse(h.cpu.c, "Manta_OnBody_Long must reject Gale footing while BankThrow & GaleFlip active")

        # Even if GaleFlip were cleared early, Manta_BankThrow alone rejects re-gluing
        h.put(tcm.MANTA_GALE_FLIP, 0)
        self._call_jsl(h, "Manta_OnBody_Long", y=1, mf=False)
        self.assertFalse(h.cpu.c, "Manta_OnBody_Long must reject Gale footing while Manta_BankThrow != 0")

        # 6. Once detached (RideState == 0), Manta_BankThrow counts down 1/frame until 0 (clearing bit 7 too!)
        h.put(tcm.MANTA_RIDE_STATE, 0)
        for expected in range(17, 0, -1):
            self._call_jsl(h, "Manta_GaleFlipTick_Long")
            self.assertEqual(h.get(tcm.MANTA_BANK_THROW), 0x80 | expected)
        self._call_jsl(h, "Manta_GaleFlipTick_Long")
        self.assertEqual(h.get(tcm.MANTA_BANK_THROW), 0, "Final decrement must clear entire Manta_BankThrow byte incl. bit 7")

        # Once both BankThrow and GaleFlip are 0, Gale footing works cleanly again!
        self._put16(h, 0x0000, 0x0CC0)
        self._put16(h, 0x0002, 0x1260)
        self._call_jsl(h, "Manta_OnBody_Long", y=1, mf=False)
        self.assertTrue(h.cpu.c, "After BankThrow expires & Gale levels out, footing must restore")

        # 7. Early jump-off mid-warning clears Manta_BankSlide immediately (no throw armed!)
        h.put(tcm.MANTA_RIDE_STATE, 2)
        h.put(tcm.MANTA_BANK_SLIDE, 0x80 | 20)
        h.put(tcm.MANTA_RIDE_STATE, 0)  # Link jumped off!
        self._call_jsl(h, "Manta_GaleFlipTick_Long")
        self.assertEqual(h.get(tcm.MANTA_BANK_SLIDE), 0, "Jumping off Gale mid-warning must clear Manta_BankSlide")
        self.assertEqual(h.get(tcm.MANTA_BANK_THROW), 0, "Escaping mid-warning must not arm Manta_BankThrow")

        # 8. Mirror Light bolt hitting armored Gale/Mother (PuffMask != 0) does NOT poke Manta_Flash!
        h.put(tcm.MANTA_PUFF_MASK + 1, 0x07)
        h.put(MANTA_FLASH + 1, 0)
        h.put(tcm.MANTA_ORB_STATE + 0, 3)
        h.put(tcm.MANTA_ORB_OWNER + 0, 1)
        self._put16(h, tcm.MANTA_X + 2, 0x0C80)
        self._put16(h, tcm.MANTA_Y + 2, 0x1270)
        self._put16(h, tcm.MANTA_ORB_X + 0, 0x0C80)
        self._put16(h, tcm.MANTA_ORB_Y + 0, 0x1270)
        h.put(tcm.MANTA_ORB_VX + 0, 0)
        h.put(tcm.MANTA_ORB_VY + 0, 0)
        h.put(tcm.MANTA_RIDE_STATE, 3)
        # Note: d8_boss_draw.asm (owned by sibling Lane 2) still has Round-4 Manta_ReflectHitApply
        # on this standalone branch, so test that LightBoltStep itself doesn't set Flash=20!
        self._call_jsl(h, "Manta_LightBoltStep_Long", y=0)
        self.assertNotEqual(h.get(MANTA_FLASH + 1), 20, "LightBoltStep must NOT set Flash=20 on armored Manta (PuffMask != 0)")

    def test_r6_behind_id_pad_descent_and_orb_approach_shield_glint(self) -> None:
        h = self.make()
        self._init_combat(h)

        # 1. Manta_BehindId_Long smart Cloud Pad OAM descent priority (Followup A)
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, 0x0C80)
        self._put16(h, tcm.MANTA_CLOUD_PAD_Y, 0x12A6)
        h.put(tcm.MANTA_PAD_STATE, 0)
        h.put(tcm.MANTA_HP + 1, 4)
        h.put(tcm.MANTA_BANK_THROW, 0)

        # Grounded ($24 == 0): RideState != 0 returns RideState when clear of Cloud Pad, preserving X/Y;
        # RideState == 1 (Mother is BG2) overlapping Cloud Pad (PadState < 2) returns 3!
        h.put(0x0024, 0)
        self._put16(h, tcm.LINK_X, 0x0C20)
        self._put16(h, tcm.LINK_Y, 0x1220)
        for ride in (1, 2, 3):
            h.put(tcm.MANTA_RIDE_STATE, ride)
            self._call_jsl(h, "Manta_BehindId_Long", x=0x5A, y=0x3C)
            self.assertEqual(h.cpu.a & 0xFF, ride)
            self.assertFalse(h.cpu.z)
            self.assertEqual((h.cpu.x & 0xFF, h.cpu.y & 0xFF), (0x5A, 0x3C))

        h.put(tcm.MANTA_RIDE_STATE, 1)
        self._put16(h, tcm.LINK_X, 0x0C80 + 50 - 8)   # overlapping Cloud Pad edge (|dx|=50 <= 52)
        self._put16(h, tcm.LINK_Y, 0x12A6 + 14 - 12)  # ly = PadY + 14 (<= PadY + 18)
        self._call_jsl(h, "Manta_BehindId_Long")
        self.assertEqual(h.cpu.a & 0xFF, 3, "RideState==1 while overlapping Cloud Pad must draw Cloud Pad behind Link (3)")
        h.put(tcm.MANTA_PAD_STATE, 2)
        self._call_jsl(h, "Manta_BehindId_Long")
        self.assertEqual(h.cpu.a & 0xFF, 1, "RideState==1 with faded Cloud Pad (PadState>=2) returns 1")
        h.put(tcm.MANTA_PAD_STATE, 0)

        # Grounded ($24 == 0 or $FF) with RideState == 0: far returns 0 (Z=1), overlapping Pad returns 3!
        h.put(tcm.MANTA_RIDE_STATE, 0)
        self._put16(h, tcm.LINK_X, 0x0C20)
        self._put16(h, tcm.LINK_Y, 0x1220)
        for z in (0x00, 0xFF):
            h.put(0x0024, z)
            self._call_jsl(h, "Manta_BehindId_Long", x=0x11, y=0x22)
            self.assertEqual(h.cpu.a & 0xFF, 0)
            self.assertTrue(h.cpu.z)
            self.assertEqual((h.cpu.x & 0xFF, h.cpu.y & 0xFF), (0x11, 0x22))

        h.put(0x0024, 0)
        self._put16(h, tcm.LINK_X, 0x0C80 + 26 - 8)
        self._put16(h, tcm.LINK_Y, 0x12A6 - 26 - 12)
        self._call_jsl(h, "Manta_BehindId_Long")
        self.assertEqual(h.cpu.a & 0xFF, 3, "Grounded RideState==0 inside Cloud Pad bounds must return 3 (Pad behind Link)")

        # Takeoff/descent with stale RideState == 2 while airborne ($24 == 6, lx = PadX+39, ly = PadY-25) -> 3!
        h.put(tcm.MANTA_RIDE_STATE, 2)
        h.put(0x0024, 6)
        self._put16(h, tcm.LINK_X, 0x0C80 + 39 - 8)
        self._put16(h, tcm.LINK_Y, 0x12A6 - 25 - 12)
        self._call_jsl(h, "Manta_BehindId_Long")
        self.assertEqual(h.cpu.a & 0xFF, 3, "Takeoff over Cloud Pad with stale RideState==2 must return 3 (Pad behind Link)")
        h.put(tcm.MANTA_RIDE_STATE, 0)

        # Airborne ($24 == 10) inside widened Cloud Pad overlap bounds (|dx|<=52, PadY-40<=ly<=PadY+38, PadState<2) -> 3!
        h.put(0x0024, 10)
        self._put16(h, tcm.LINK_X, 0x0C80 + 52 - 8)   # lx = PadX + 52 (!Pad_HalfW + 23)
        self._put16(h, tcm.LINK_Y, 0x12A6 - 40 - 12)  # ly = PadY - 40 (-!Pad_TopY - 16)
        self._call_jsl(h, "Manta_BehindId_Long")
        self.assertEqual(h.cpu.a & 0xFF, 3, "Airborne inside Cloud Pad top-left descent rim must return 3 (Pad behind Link)")

        self._put16(h, tcm.LINK_X, 0x0C80 - 52 - 8)   # lx = PadX - 52
        self._put16(h, tcm.LINK_Y, 0x12A6 + 38 - 12)  # ly = PadY + 38
        self._call_jsl(h, "Manta_BehindId_Long")
        self.assertEqual(h.cpu.a & 0xFF, 3, "Airborne inside Cloud Pad bottom-right descent rim must return 3")

        # 1 px outside horizontal/vertical descent zone -> returns 2 (Gale) while Gale alive & BankThrow == 0
        self._put16(h, tcm.LINK_X, 0x0C80 + 53 - 8)   # |dx| = 53 > 52
        self._put16(h, tcm.LINK_Y, 0x12A6 - 12)
        self._call_jsl(h, "Manta_BehindId_Long")
        self.assertEqual(h.cpu.a & 0xFF, 2, "Airborne outside Cloud Pad X descent zone must return 2 (Gale)")

        self._put16(h, tcm.LINK_X, 0x0C80 - 8)
        self._put16(h, tcm.LINK_Y, 0x12A6 - 41 - 12)  # ly = PadY - 41
        self._call_jsl(h, "Manta_BehindId_Long")
        self.assertEqual(h.cpu.a & 0xFF, 2, "Airborne above Cloud Pad Y descent zone must return 2 (Gale)")

        self._put16(h, tcm.LINK_Y, 0x12A6 + 39 - 12)  # ly = PadY + 39
        self._call_jsl(h, "Manta_BehindId_Long")
        self.assertEqual(h.cpu.a & 0xFF, 2, "Airborne below Cloud Pad Y descent zone must return 2 (Gale)")

        # PadState >= 2 inside zone falls back to 2 (Gale); BankThrow != 0 or HP+1 == 0 forces 3!
        h.put(tcm.MANTA_PAD_STATE, 2)
        self._put16(h, tcm.LINK_Y, 0x12A6 - 12)
        self._call_jsl(h, "Manta_BehindId_Long")
        self.assertEqual(h.cpu.a & 0xFF, 2, "Faded Cloud Pad (PadState>=2) must not steal Region B from Gale")
        h.put(tcm.MANTA_PAD_STATE, 0)

        h.put(tcm.MANTA_BANK_THROW, 0x8C)
        self._put16(h, tcm.LINK_X, 0x0C20)  # far from pad
        self._call_jsl(h, "Manta_BehindId_Long")
        self.assertEqual(h.cpu.a & 0xFF, 3, "Active Manta_BankThrow must keep Cloud Pad behind Link in Region B")
        h.put(tcm.MANTA_BANK_THROW, 0)

        h.put(tcm.MANTA_HP + 1, 0)
        self._call_jsl(h, "Manta_BehindId_Long")
        self.assertEqual(h.cpu.a & 0xFF, 3, "Gale dead (HP+1==0) while airborne must return 3")

        # 2. Mirror Shield orb-approach glint (active enemy orb <= 60 px while facing it -> !Cue_Armed + $9F spark)
        h.put(0x0024, 0)
        h.put(0x005B, 0)
        h.put(tcm.MIRROR_SHIELD, 0x03)
        h.put(tcm.LINK_SWORD_TMR, 0)
        h.put(0x004B, 0)
        h.put(0x004D, 0)
        h.put(tcm.GUST_JAR_STATE, 0)
        shield_cue = h.addr("Manta_ShieldCue")
        h.put(h.addr("Manta_EclCool"), 200)
        h.put(tcm.MANTA_ECL_TMR, 0)
        h.put(tcm.MANTA_SHIELD_CHG, 0)
        h.put(shield_cue, 0)
        self._put16(h, tcm.LINK_X, 0x0C80)  # center (0x0C88, 0x128C)
        self._put16(h, tcm.LINK_Y, 0x1280)
        h.put(tcm.LINK_FACING, 0)  # Up
        h.put(tcm.MANTA_ORB_STATE + 0, 1)  # active enemy orb
        self._put16(h, tcm.MANTA_ORB_X + 0, 0x0C88)
        self._put16(h, tcm.MANTA_ORB_Y + 0, 0x128C - 60)  # exactly 60 px above Link center
        h.put(tcm.MANTA_ORB_VX + 0, 0)
        h.put(tcm.MANTA_ORB_VY + 0, 0)

        # Set FrameCtr=$04 so Manta_DrawShieldCue renders !MTile_ShieldSpark ($9F) when !Cue_Armed is armed!
        h.put(tcm.FRAME_CTR, 0x03)
        self._tick_boss(h, 1)  # sets FRAME_CTR = $04; draw runs then main sets !Cue_Armed
        self.assertEqual(h.get(shield_cue) & 0x04, 0x04, "Enemy orb within 60 px in front of Mirror Shield must set !Cue_Armed")
        h.put(tcm.FRAME_CTR, 0x03)
        self._tick_boss(h, 1)  # next frame draw sees !Cue_Armed at FRAME_CTR=$04 -> emits $9F at shield!
        glints = [
            (h.get(0x0800 + s * 4 + 2), h.get(0x0800 + s * 4 + 3))
            for s in range(32)
            if h.get(0x0800 + s * 4 + 1) != 0xF0 and h.get(0x0800 + s * 4 + 2) == 0x9F
        ]
        self.assertGreaterEqual(len(glints), 1, "Orb-approach !Cue_Armed must emit $9F Mirror Shield glint before impact")

        # Facing away (Down) or > 60 px away or swinging sword must clear !Cue_Armed
        h.put(tcm.LINK_FACING, 2)  # Down (orb is above!)
        self._tick_boss(h, 1)
        self.assertEqual(h.get(shield_cue) & 0x04, 0, "Facing away from incoming orb must NOT arm shield glint")

        h.put(tcm.LINK_FACING, 0)
        self._put16(h, tcm.LINK_X, 0x0C80)
        self._put16(h, tcm.LINK_Y, 0x1280)
        self._put16(h, tcm.MANTA_ORB_X + 0, 0x0C88)
        self._put16(h, tcm.MANTA_ORB_Y + 0, 0x128C - 61)  # exact 61 px > 60 px boundary
        self._call_jsl(h, "Manta_EclipseStep_Long", x=0)
        self.assertEqual(h.get(shield_cue) & 0x04, 0, "Orb at exact 61 px (> 60 px) must NOT arm shield glint")

        self._put16(h, tcm.MANTA_ORB_Y + 0, 0x128C - 64)  # beyond 60 px even after 1px draft nudge
        self._tick_boss(h, 1)
        self.assertEqual(h.get(shield_cue) & 0x04, 0, "Orb beyond 60 px must NOT arm shield glint on boss tick")

        self._put16(h, tcm.MANTA_ORB_Y + 0, 0x128C - 30)
        h.put(tcm.LINK_SWORD_TMR, 2)
        self._tick_boss(h, 1)
        self.assertEqual(h.get(shield_cue) & 0x04, 0, "Swinging sword must NOT arm shield glint")
        h.put(tcm.LINK_SWORD_TMR, 0)

        h.put(tcm.MIRROR_SHIELD, 2)  # not Mirror Shield
        self._tick_boss(h, 1)
        self.assertEqual(h.get(shield_cue) & 0x04, 0, "Non-Mirror shield must NOT arm shield glint")

    def test_r6_draw_cloud_pad_long_fast_path_and_clipped_fallback(self) -> None:
        h = self.make()
        self._init_combat(h)

        def call_pad_counted(*, x: int = 0x33, y: int = 0x44, db: int = 0x2E) -> int:
            entry = h.addr("Manta_DrawCloudPad_Long")
            sp = h.cpu.sp
            h.ram[sp] = 0x00
            h.ram[sp - 1] = 0x6F
            h.ram[sp - 2] = 0xFF
            h.cpu.sp = sp - 3
            h.cpu.k = (entry >> 16) & 0xFF
            h.cpu.pc = entry & 0xFFFF
            h.cpu.db = db
            h.cpu.dp = 0
            h.cpu.mf = True
            h.cpu.xf = True
            h.cpu.a = 0
            h.cpu.x = x
            h.cpu.y = y
            ops = 0
            for _ in range(10000):
                pc = (h.cpu.k << 16) | h.cpu.pc
                if pc == 0x007000:
                    return ops
                if pc in h.stubs:
                    h.stubs[pc](h)
                h.lib.cpu_runOpcode(h.p)
                ops += 1
            raise AssertionError("Instruction ceiling in Manta_DrawCloudPad_Long")

        def setup_oam(start_slot: int = 0) -> None:
            for s in range(32):
                h.put(0x0800 + s * 4 + 1, 0xF0)
                h.put(0x0A00 + s, 0)
            self._put16(h, 0x0090, 0x0800)
            self._put16(h, 0x0092, 0x0A00)
            h.put(0x000D, start_slot)
            self._put16(h, 0x00E2, 0x0C00)
            self._put16(h, 0x00E8, 0x1200)

        # 1. Hidden fast exit (IntroStep=1 or PadState!=0) emits 0 OAM & keeps $0D
        h.put(tcm.MANTA_INTRO_STEP, 1)
        h.put(tcm.MANTA_PAD_STATE, 0)
        setup_oam(2)
        ops_hidden = call_pad_counted()
        self.assertEqual(h.get(0x000D), 2)
        self.assertLessEqual(ops_hidden, 12)

        # 2. On-screen fast path: matches expected 4x2 tiles, preserves X/Y/DBR, advances $0D by 8, <= 180 ops
        h.put(tcm.MANTA_INTRO_STEP, 5)
        h.put(tcm.MANTA_PAD_STATE, 0)
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, 0x0C80)
        self._put16(h, tcm.MANTA_CLOUD_PAD_Y, 0x12A6)
        setup_oam(3)
        ops_fast = call_pad_counted(x=0x33, y=0x44, db=0x2E)
        self.assertEqual((h.cpu.x & 0xFF, h.cpu.y & 0xFF, h.cpu.db & 0xFF), (0x33, 0x44, 0x2E))
        self.assertEqual(h.get(0x000D), 11, "On-screen fast path must advance $0D by 8 slots")
        self.assertLessEqual(ops_fast, 180, f"On-screen Manta_DrawCloudPad_Long took {ops_fast} > 180 ops")

        sx, sy = 0x80 - 32, 0xA6 - 14
        expected = [
            (sx + 0,  sy + 0,  0xC0, 0x27),
            (sx + 16, sy + 0,  0xC2, 0x27),
            (sx + 32, sy + 0,  0xC2, 0x67),
            (sx + 48, sy + 0,  0xC0, 0x67),
            (sx + 0,  sy + 16, 0xC4, 0x27),
            (sx + 16, sy + 16, 0xC6, 0x27),
            (sx + 32, sy + 16, 0xC6, 0x67),
            (sx + 48, sy + 16, 0xC4, 0x67),
        ]
        for i, exp in enumerate(expected):
            slot = 3 + i
            actual = (
                h.get(0x0800 + slot * 4 + 0),
                h.get(0x0800 + slot * 4 + 1),
                h.get(0x0800 + slot * 4 + 2),
                h.get(0x0800 + slot * 4 + 3),
            )
            self.assertEqual(actual, exp, f"Fast path slot {i} mismatch")
            self.assertEqual(h.get(0x0A00 + slot), 0x02)

        # 3. Clipped edge fallback: Pad near left edge (PadX=$0C1C -> sx=-4) emits clipped left col ($03) + visible cols ($02)
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, 0x0C1C)
        setup_oam(0)
        call_pad_counted(x=0x19, y=0x2A, db=0x2E)
        self.assertEqual((h.cpu.x & 0xFF, h.cpu.y & 0xFF, h.cpu.db & 0xFF), (0x19, 0x2A, 0x2E))
        self.assertEqual(h.get(0x000D), 8)
        self.assertEqual(h.get(0x0A00 + 0), 0x03, "Left clipped column (sx=-4) must set high-X ext=$03")
        self.assertEqual(h.get(0x0A00 + 1), 0x02, "On-screen second column (sx=12) must set ext=$02")

        # Far off-screen left (sx=-64) clips all 8 pieces cleanly ($0D unchanged)
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, 0x0BE0)
        setup_oam(0)
        call_pad_counted()
        self.assertEqual(h.get(0x000D), 0)

        # Slot ceiling fallback ($0D=27 -> emits only 5 pieces up to cap 32)
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, 0x0C80)
        setup_oam(27)
        call_pad_counted()
        self.assertEqual(h.get(0x000D), 32)

    def test_p2_1_mother_and_gale_cancel_orb_release_if_link_boards_mid_charge(self) -> None:
        h = self.make()
        self._init_combat(h)
        h.put(tcm.MANTA_HP + 0, 4)
        h.put(tcm.MANTA_HP + 1, 4)
        h.put(tcm.MANTA_WITHDRAW, 0)
        h.put(tcm.MANTA_PHASE2, 0)
        h.put(tcm.MANTA_ECL_COOL, 250)
        h.put(tcm.MANTA_BOLT_COOL, 250)
        h.put(tcm.MANTA_VORTEX_COOL, 250)

        def _clear_orbs() -> None:
            for s in range(3):
                h.put(tcm.MANTA_ORB_STATE + s, 0)

        # 1. Mother mid-charge (Timer 1->0 then .fire_orb) cancels cleanly when Link boarded her (RideState == 1)
        _clear_orbs()
        h.put(tcm.MANTA_STATE + 0, 1)  # !MState_Charge
        h.put(tcm.MANTA_TIMER + 0, 1)
        h.put(tcm.MANTA_STATE + 1, 0)
        h.put(tcm.MANTA_TIMER + 1, 200)
        h.put(tcm.MANTA_RIDE_STATE, 1)
        self._put16(h, tcm.MANTA_X + 0, 0x0C80)
        self._put16(h, tcm.MANTA_Y + 0, 0x1278)
        self._put16(h, MANTA_MPOS_X, 0x0C80)
        self._put16(h, MANTA_MPOS_Y, 0x1278)
        self._put16(h, tcm.LINK_X, 0x0C78)
        self._put16(h, tcm.LINK_Y, 0x126C)
        self._tick_boss(h, 2)
        self.assertEqual(h.get(tcm.MANTA_STATE + 0), 0, "Mother must cancel charge back to Orbit if Link boarded her")
        self.assertEqual([h.get(tcm.MANTA_ORB_STATE + s) for s in range(3)], [0, 0, 0], "Boarded Mother must spawn 0 orbs")

        # 2. Gale mid-charge (.fire_orb) cancels cleanly when Link boarded her (RideState == 2)
        _clear_orbs()
        self._put16(h, tcm.MANTA_X + 0, 0x0C20)
        self._put16(h, tcm.MANTA_Y + 0, 0x1220)
        self._put16(h, MANTA_MPOS_X, 0x0C20)
        self._put16(h, MANTA_MPOS_Y, 0x1220)
        self._put16(h, 0x7ED478, 0x0C20)  # Manta_MotherPrevX
        self._put16(h, 0x7ED47A, 0x1220)  # Manta_MotherPrevY
        h.put(tcm.MANTA_STATE + 0, 0)
        h.put(tcm.MANTA_TIMER + 0, 200)
        h.put(tcm.MANTA_STATE + 1, 1)  # !MState_Charge
        h.put(tcm.MANTA_TIMER + 1, 1)
        h.put(tcm.MANTA_PAD_STATE, 2)
        h.put(tcm.MANTA_RIDE_STATE, 2)
        self._put16(h, tcm.MANTA_X + 2, 0x0CA0)
        self._put16(h, tcm.MANTA_Y + 2, 0x1288)
        self._put16(h, MANTA_GPOS_X, 0x0CA0)
        self._put16(h, MANTA_GPOS_Y, 0x1288)
        self._put16(h, 0x7ED47C, 0x0CA0)  # Manta_GalePrevX
        self._put16(h, 0x7ED47E, 0x1288)  # Manta_GalePrevY
        self._put16(h, tcm.LINK_X, 0x0C98)
        self._put16(h, tcm.LINK_Y, 0x127C)
        self._tick_boss(h, 2)
        h.put(tcm.MANTA_PAD_STATE, 0)
        self.assertEqual(h.get(tcm.MANTA_STATE + 1), 0, "Gale must cancel charge back to Orbit if Link boarded her")
        self.assertEqual([h.get(tcm.MANTA_ORB_STATE + s) for s in range(3)], [0, 0, 0], "Boarded Gale must spawn 0 orbs")

        # 3. Solo Aggro LOW distance check fails at release (|dx| = 20 < 48) -> cancel with 0 orbs
        _clear_orbs()
        h.put(tcm.MANTA_PHASE2, 1)
        h.put(tcm.MANTA_HP + 1, 0)
        h.put(tcm.MANTA_STATE + 1, 5)
        h.put(tcm.MANTA_WITHDRAW, 3)
        h.put(tcm.MANTA_STANCE, 0)
        h.put(tcm.MANTA_STATE + 0, 1)
        h.put(tcm.MANTA_TIMER + 0, 1)
        h.put(tcm.MANTA_RIDE_STATE, 3)
        self._put16(h, tcm.LINK_X, 0x0C80)
        self._put16(h, tcm.LINK_Y, 0x1298)
        self._put16(h, MANTA_MPOS_X, 0x0C88 + 20)
        self._put16(h, MANTA_MPOS_Y, 0x1298)
        self._tick_boss(h, 2)
        self.assertEqual(h.get(tcm.MANTA_STATE + 0), 0, "Solo Aggro LOW crowding on release must cancel charge")
        self.assertEqual([h.get(tcm.MANTA_ORB_STATE + s) for s in range(3)], [0, 0, 0])

        # 4. Active BankSlide cancels orb release even when on Cloud Pad; clean unboarded release spawns 1 orb!
        _clear_orbs()
        h.put(tcm.MANTA_PHASE2, 0)
        h.put(tcm.MANTA_HP + 1, 4)
        h.put(tcm.MANTA_WITHDRAW, 0)
        h.put(tcm.MANTA_BANK_SLIDE, 12)
        h.put(tcm.MANTA_STATE + 0, 1)
        h.put(tcm.MANTA_TIMER + 0, 1)
        h.put(tcm.MANTA_RIDE_STATE, 3)
        self._tick_boss(h, 2)
        self.assertEqual(h.get(tcm.MANTA_STATE + 0), 0, "BankSlide != 0 must cancel orb release")
        self.assertEqual([h.get(tcm.MANTA_ORB_STATE + s) for s in range(3)], [0, 0, 0])

        _clear_orbs()
        px, py = self._get16(h, tcm.MANTA_CLOUD_PAD_X), self._get16(h, tcm.MANTA_CLOUD_PAD_Y)
        h.put(tcm.MANTA_BANK_SLIDE, 0)
        h.put(tcm.MANTA_BANK_THROW, 0)
        h.put(tcm.MANTA_FELL_FLAG, 0)
        h.put(tcm.MANTA_STATE + 1, 0)
        h.put(tcm.MANTA_STATE + 0, 1)
        h.put(tcm.MANTA_TIMER + 0, 1)
        h.put(tcm.MANTA_RIDE_STATE, 3)
        self._put16(h, tcm.MANTA_X + 0, 0x0C50)
        self._put16(h, tcm.MANTA_Y + 0, 0x125F)
        self._put16(h, tcm.LINK_X, px - 8)
        self._put16(h, tcm.LINK_Y, py - 12)
        self._tick_boss(h, 2)
        self.assertEqual(h.get(tcm.MANTA_STATE + 0), 0)
        self.assertEqual(sum(1 for s in range(3) if h.get(tcm.MANTA_ORB_STATE + s) == 1), 1,
                         "Eligible unboarded Manta must release 1 orb on timer expiry")

    def test_r6c_gale_storm_volley_clears_on_board_cancel(self) -> None:
        h = self.make()
        self._init_combat(h)

        bolt_cool = self.labels["Manta_BoltCool"]
        self.assertEqual(bolt_cool, 0x7ED4AF)

        # Stage Mother truly parked away (!MPat_Away=4 at $0C20,$1220) and Gale cleanly visible at ($0CA0,$1288)
        px, py = self._get16(h, tcm.MANTA_CLOUD_PAD_X), self._get16(h, tcm.MANTA_CLOUD_PAD_Y)
        h.put(tcm.MANTA_PHASE2, 1)
        h.put(tcm.MANTA_HP + 0, 2)
        h.put(tcm.MANTA_STATE + 0, 0)
        h.put(tcm.MANTA_TIMER + 0, 200)
        h.put(tcm.MANTA_MPAT, 4)          # !MPat_Away: Mother cannot claim Manta_RideState = 1
        h.put(tcm.MANTA_WITHDRAW, 3)
        h.put(tcm.MANTA_BREATHER, 0)
        self._put16(h, tcm.MANTA_X + 0, 0x0C20)
        self._put16(h, tcm.MANTA_Y + 0, 0x1220)
        self._put16(h, MANTA_MPOS_X, 0x0C20)
        self._put16(h, MANTA_MPOS_Y, 0x1220)
        self._put16(h, 0x7ED478, 0x0C20)
        self._put16(h, 0x7ED47A, 0x1220)

        h.put(tcm.MANTA_HP + 1, 3)
        h.put(tcm.MANTA_STATE + 1, 1)   # !MState_Charge
        h.put(tcm.MANTA_TIMER + 1, 1)
        h.put(MANTA_VOLLEY, 0)
        h.put(tcm.MANTA_BANK_SLIDE, 0)
        h.put(tcm.MANTA_BANK_THROW, 0)
        h.put(MANTA_GALE_FLIP, 0)
        h.put(bolt_cool, 200)
        h.put(tcm.MANTA_VORTEX_COOL, 200)
        h.put(tcm.MANTA_ECL_COOL, 200)
        self._put16(h, tcm.MANTA_X + 2, 0x0CA0)
        self._put16(h, tcm.MANTA_Y + 2, 0x1288)
        self._put16(h, MANTA_GPOS_X, 0x0CA0)
        self._put16(h, MANTA_GPOS_Y, 0x1288)
        self._put16(h, 0x7ED47C, 0x0CA0)
        self._put16(h, 0x7ED47E, 0x1288)
        for s in range(3):
            h.put(tcm.MANTA_ORB_STATE + s, 0)

        # Path A: Manta_TickOne (.cancel_orb in d8_boss_draw.asm) when boarding cancels Shot 2 directly
        h.put(tcm.MANTA_PAD_STATE, 2)
        h.put(tcm.MANTA_RIDE_STATE, 2)
        gx, gy = self._get16(h, tcm.MANTA_X + 2), self._get16(h, tcm.MANTA_Y + 2)
        self._put16(h, 0x7ED47C, gx)
        self._put16(h, 0x7ED47E, gy)
        self._put16(h, tcm.LINK_X, gx - 8)
        self._put16(h, tcm.LINK_Y, gy - 12)
        h.put(tcm.MANTA_ORB_STATE + 0, 1)
        h.put(tcm.MANTA_ORB_OWNER + 0, 1)
        h.put(tcm.MANTA_ORB_STATE + 1, 0)
        h.put(tcm.MANTA_ORB_STATE + 2, 0)
        h.put(tcm.MANTA_STATE + 1, 1)
        h.put(tcm.MANTA_TIMER + 1, 0)
        h.put(MANTA_VOLLEY, 1)
        self._call_rts(h, "Manta_TickOne", a=1, x=1)
        self.assertEqual(h.get(tcm.MANTA_RIDE_STATE), 2, "Path A must hold Manta_RideState == 2 across release")
        self.assertEqual(
            sum(1 for s in range(3) if h.get(tcm.MANTA_ORB_STATE + s) == 1),
            1,
            "Path A: canceled 2nd Storm shot on Manta_TickOne must NOT spawn a 2nd orb",
        )
        self.assertEqual(
            (h.get(tcm.MANTA_STATE + 1), h.get(tcm.MANTA_TIMER + 1), h.get(MANTA_VOLLEY)),
            (0, 130, 0),
            "Path A: canceling Storm Gale shot 2 in Manta_TickOne must enter 130f orbit CD and clear Manta_Volley=0",
        )
        # Subsequent off-ride Manta_TickOne charge must arm a fresh 2-shot volley
        h.put(tcm.MANTA_PAD_STATE, 0)
        h.put(tcm.MANTA_RIDE_STATE, 3)
        px, py = self._get16(h, tcm.MANTA_CLOUD_PAD_X), self._get16(h, tcm.MANTA_CLOUD_PAD_Y)
        self._put16(h, tcm.LINK_X, px - 8)
        self._put16(h, tcm.LINK_Y, py - 12)
        for s in range(3):
            h.put(tcm.MANTA_ORB_STATE + s, 0)
        h.put(tcm.MANTA_STATE + 1, 1)
        h.put(tcm.MANTA_TIMER + 1, 0)
        self._call_rts(h, "Manta_TickOne", a=1, x=1)
        self.assertEqual(sum(1 for s in range(3) if h.get(tcm.MANTA_ORB_STATE + s) == 1), 1)
        self.assertEqual(
            (h.get(tcm.MANTA_STATE + 1), h.get(tcm.MANTA_TIMER + 1), h.get(MANTA_VOLLEY)),
            (1, 30, 1),
            "Path A: next off-ride Manta_TickOne shot must re-arm a full 2-orb volley (Volley=1)",
        )

        # Path B: Full combat _tick_boss (.divert_ride in d8_boss_bank7a.asm) when boarding cancels Shot 2
        for s in range(3):
            h.put(tcm.MANTA_ORB_STATE + s, 0)
        h.put(tcm.MANTA_BANK_SLIDE, 0)
        h.put(tcm.MANTA_BANK_THROW, 0)
        h.put(MANTA_GALE_FLIP, 0)
        h.put(tcm.MANTA_PAD_STATE, 0)
        h.put(tcm.MANTA_RIDE_STATE, 3)
        self._put16(h, tcm.LINK_X, px - 8)
        self._put16(h, tcm.LINK_Y, py - 12)
        h.put(MANTA_VOLLEY, 0)
        h.put(tcm.MANTA_STATE + 1, 1)
        h.put(tcm.MANTA_TIMER + 1, 1)
        self._tick_boss(h, 2)
        self.assertEqual(
            sum(1 for s in range(3) if h.get(tcm.MANTA_ORB_STATE + s) == 1),
            1,
            "Path B: first Storm shot must spawn exactly 1 active orb",
        )
        self.assertEqual(
            (h.get(tcm.MANTA_STATE + 1), h.get(tcm.MANTA_TIMER + 1), h.get(MANTA_VOLLEY)),
            (1, 30, 1),
            "Path B: first Storm shot must keep Manta_State=1, Timer=30, Volley=1",
        )

        # Board Gale between shots -> must stay ride=2, suppress 2nd orb, divert to BankSlide Orbit, and clear Manta_Volley=0
        h.put(tcm.MANTA_PAD_STATE, 2)
        h.put(tcm.MANTA_RIDE_STATE, 2)
        gx, gy = self._get16(h, tcm.MANTA_X + 2), self._get16(h, tcm.MANTA_Y + 2)
        self._put16(h, 0x7ED47C, gx)
        self._put16(h, 0x7ED47E, gy)
        self._put16(h, tcm.LINK_X, gx - 8)
        self._put16(h, tcm.LINK_Y, gy - 12)
        h.put(tcm.MANTA_TIMER + 1, 1)
        self._tick_boss(h, 2)
        self.assertEqual(
            h.get(tcm.MANTA_RIDE_STATE),
            2,
            "Path B: Link must genuinely remain riding Gale (Manta_RideState == 2) across the canceled shot-2 tick",
        )
        self.assertEqual(
            sum(1 for s in range(3) if h.get(tcm.MANTA_ORB_STATE + s) == 1),
            1,
            "Path B: canceled 2nd Storm shot while riding Gale must NOT spawn a 2nd active orb",
        )
        self.assertEqual(h.get(tcm.MANTA_STATE + 1), 0, "Path B: boarding must divert Gale back to Orbit (State=0)")
        self.assertNotEqual(h.get(tcm.MANTA_BANK_SLIDE), 0, "Path B: boarding diversion must arm BankSlide warning")
        self.assertEqual(h.get(MANTA_VOLLEY), 0, "Path B: boarding diversion in .divert_ride must clear Manta_Volley=0")

        # Next eligible Storm charge off-ride must still arm a full 2-orb volley (Volley 0 -> 1)
        h.put(tcm.MANTA_PAD_STATE, 0)
        h.put(tcm.MANTA_RIDE_STATE, 3)
        h.put(tcm.MANTA_BANK_SLIDE, 0)
        h.put(tcm.MANTA_BANK_THROW, 0)
        px, py = self._get16(h, tcm.MANTA_CLOUD_PAD_X), self._get16(h, tcm.MANTA_CLOUD_PAD_Y)
        self._put16(h, tcm.LINK_X, px - 8)
        self._put16(h, tcm.LINK_Y, py - 12)
        h.put(tcm.MANTA_STATE + 1, 1)
        h.put(tcm.MANTA_TIMER + 1, 1)
        for s in range(3):
            h.put(tcm.MANTA_ORB_STATE + s, 0)
        self._tick_boss(h, 2)
        self.assertEqual(
            sum(1 for s in range(3) if h.get(tcm.MANTA_ORB_STATE + s) == 1),
            1,
            "Path B: next Storm Gale attack after a boarded cancel must spawn 1 orb on shot 1",
        )
        self.assertEqual(
            (h.get(tcm.MANTA_STATE + 1), h.get(tcm.MANTA_TIMER + 1), h.get(MANTA_VOLLEY)),
            (1, 30, 1),
            "Path B: next Storm Gale attack after a boarded cancel must still arm shot 2 (Volley=1)",
        )


if __name__ == "__main__":
    unittest.main()
