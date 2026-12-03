#!/usr/bin/env python3
"""Compiled 65816 (LakeSnes) unit tests for D8 Twin Cloud Mantas visual FX,
target signifiers, Gale SP-3 hit-flash, multi-beat death bursts, BG2 lag/away
guards, 3-tier Storm lightning flash, and 4x28 HDMA wave parity.

Covers:
  - Sprites/Bosses/d8_boss.asm
  - Sprites/Bosses/d8_boss_draw.asm
  - Sprites/Bosses/d8_boss_tables.asm
  - Sprites/Bosses/boss_fx.asm
"""
from __future__ import annotations

import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "Tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "Tests"))

from test_twin_cloud_mantas import (  # noqa: E402
    CURRENT_HP,
    FRAME_CTR,
    GAMEMODE,
    GUST_JAR_DIR,
    GUST_JAR_STATE,
    LINK_FACING,
    LINK_SWORD_TMR,
    LINK_X,
    LINK_Y,
    MANTA_BLOW_TIMER,
    MANTA_ECL_TMR,
    MANTA_HP,
    MANTA_INTRO_STEP,
    MANTA_LIGHT_CASTER,
    MANTA_MPAT,
    MANTA_ORB_OWNER,
    MANTA_ORB_STATE,
    MANTA_ORB_VX,
    MANTA_ORB_VY,
    MANTA_ORB_X,
    MANTA_ORB_Y,
    MANTA_ORIGIN_X,
    MANTA_ORIGIN_Y,
    MANTA_PHASE2,
    MANTA_PUFF_MASK,
    MANTA_PUFF_MODE,
    MANTA_PUFF_X,
    MANTA_PUFF_Y,
    MANTA_RIDE_STATE,
    MANTA_SANCTUARY,
    MANTA_SHIELD_CHG,
    MANTA_STATE,
    MANTA_TIMER,
    MANTA_WITHDRAW,
    MANTA_X,
    MANTA_Y,
    MIRROR_SHIELD,
    ROOM_HI,
    ROOM_LO,
    SPR_ACTION,
    SPR_STATE,
    SPR_XH,
    SPR_XL,
    SPR_YH,
    SPR_YL,
    SUBMODULE,
    MidframeDmaHarness,
    _build_mantas_test_rom,
)

# Additional WRAM addresses from Core/symbols.asm & Sprites/Bosses/boss_fx.asm
MANTA_FLASH = 0x7ED41A
MANTA_BG2_HOFS = 0x7ED484
MANTA_BG2_VOFS = 0x7ED486
MANTA_BG2_SCROLL_ACTIVE = 0x7ED488
MANTA_CLOUD_PAD_X = 0x7ED48C
MANTA_CLOUD_PAD_Y = 0x7ED48E
MANTA_MINI_STATE = 0x7ED490
MANTA_MINI_TMR = 0x7ED492
MANTA_MINI_ANGLE = 0x7ED494
MANTA_MINI_X = 0x7ED49E
MANTA_MINI_Y = 0x7ED4A2
MANTA_PAD_STATE = 0x7ED4D1
MANTA_TINK_TMR = 0x7ED4DF
MANTA_TINK_X = 0x7ED4E0
MANTA_TINK_Y = 0x7ED4E2
MANTA_SHIELD_TGT = 0x7ED4EE
D8R5_BANK_SLIDE = 0x7ED4FD
D8R5_BANK_THROW = 0x7ED4FE

D8FX_GALE_PAL_STATE = 0x7FA1B0
D8FX_GALE_DEATH_TMR = 0x7FA1B1
D8FX_GALE_DEATH_X = 0x7FA1B2
D8FX_GALE_DEATH_Y = 0x7FA1B4
D8FX_POP_SPARK_TMR = 0x7FA1B6
D8FX_HIT_SPARK_TMR = 0x7FA1BB
D8FX_TINK_KIND = 0x7FA1C0
D8FX_BREAK_TMR = 0x7FA1C1
D8FX_BREAK_X = 0x7FA1C2
D8FX_BREAK_Y = 0x7FA1C4

BOSSFX_ROW3 = 0x7FA000
BOSSFX_WAVE_LAST_STAGE = 0x7FA2AF
BOSSFX_WAVE_TICK = 0x7FA2B0
BOSSFX_WAVE_DIRTY = 0x7FA2B1
BOSSFX_SHEAR_TARGET = 0x7FA2B2
BOSSFX_SHEAR_PEAK = 0x7FA2B3
BOSSFX_BUF = 0x7FA3E2
BOSSFX_AMP = 0x7FA3E3
BOSSFX_AMP_TARGET = 0x7FA3E4
BOSSFX_PHASE = 0x7FA3E6
BOSSFX_PAL_COUNT = 0x7FA3EC
BOSSFX_HOST_STAGE = 0x7FA3EF
BOSSFX_TBL_A = 0x7FA420
BOSSFX_TBL_B = 0x7FA580

GALE_FLASH_WORDS = (
    0x3A5F, 0x7FFF, 0x7FFF, 0x67FF, 0x4BFF,
    0x2F3F, 0x7FFF, 0x7BFF, 0x5F9F, 0x7FFF,
)


class TestD8BossFx(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.rom, cls.labels = _build_mantas_test_rom()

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

    def _init_combat(self, h: MidframeDmaHarness) -> None:
        h.put(GAMEMODE, 0x07)
        h.put(SUBMODULE, 0x00)
        h.put(ROOM_LO, 0x96)
        h.put(ROOM_HI, 0x00)
        h.put(SPR_STATE + 0, 0x09)
        h.put(SPR_XL + 0, 0x00)
        h.put(SPR_XH + 0, 0x0D)  # Origin X = $0C00
        h.put(SPR_YL + 0, 0x00)
        h.put(SPR_YH + 0, 0x13)  # Origin Y = $1200
        h.put(CURRENT_HP, 0x20)
        h.put(MIRROR_SHIELD, 0x03)
        h.put(0x001C, 0x17)      # TM: BG1+BG2+BG3+OBJ
        h.put(0x001D, 0x17)
        h.call_jsl("Sprite_D8Boss_Prep", x=0)
        h.put(MANTA_INTRO_STEP, 5)
        h.put(SPR_ACTION + 0, 2)  # !MACT_Combat
        h.put(0x7ED4B9, 250)      # Manta_EclCool
        h.put(0x7ED4AF, 250)      # Manta_BoltCool
        h.put(0x7ED4B6, 250)      # Manta_VortexCool
        h.put(MANTA_TIMER + 0, 250)
        h.put(MANTA_TIMER + 1, 250)
        self._put16(h, LINK_X, 0x0C78)
        self._put16(h, LINK_Y, 0x1284)
        self._tick(h, 1)

    def _tick(self, h: MidframeDmaHarness, steps: int = 1, *, frame: int | None = None) -> None:
        for _ in range(steps):
            if frame is not None:
                h.put(FRAME_CTR, frame & 0xFF)
            else:
                h.put(FRAME_CTR, (h.get(FRAME_CTR) + 1) & 0xFF)
            h.call_jsl("Sprite_D8Boss_Long", x=0)

    def _region_a_entries(self, h: MidframeDmaHarness) -> list[tuple[int, int, int, int, int, int]]:
        """Return (slot, x, y, tile, attr, hi) for every visible Region-A OAM entry ($0800..$087F)."""
        out = []
        for slot in range(32):
            base = 0x0800 + slot * 4
            y = h.get(base + 1)
            if y != 0xF0:
                out.append((
                    slot,
                    h.get(base + 0),
                    y,
                    h.get(base + 2),
                    h.get(base + 3),
                    h.get(0x0A00 + slot),
                ))
        return out

    def _assert_region_a_discipline(self, h: MidframeDmaHarness, ctx: str) -> list[tuple[int, int, int, int, int, int]]:
        entries = self._region_a_entries(h)
        for slot, x, y, tile, attr, hi in entries:
            prio = (attr >> 4) & 0x03
            self.assertGreaterEqual(
                prio, 2,
                f"{ctx}: Region-A slot {slot} tile=${tile:02X} attr=${attr:02X} emitted prio={prio} < 2 (OAM hole!)",
            )
            self.assertEqual(
                hi & 0xFC, 0,
                f"{ctx}: Region-A slot {slot} hi-table=${hi:02X} has dirty upper bits",
            )
        return entries

    def _call_jsl_raw(self, h: MidframeDmaHarness, sym: str, *, a: int = 0, x: int = 0, y: int = 0, db: int = 0x2E) -> None:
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
        h.cpu.mf = True
        h.cpu.xf = True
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

    # ------------------------------------------------------------------
    # 1. Gale SP-3 hit-flash & restore; SP-4 & Mini colors 100% untouched
    # ------------------------------------------------------------------
    def test_gale_sp3_hit_flash_restore_and_sp4_untouched(self) -> None:
        h = self.make()
        sp4_sentinel = bytes((0x21 + i * 5) & 0xFF for i in range(32))
        h.ram[0xC480:0xC4A0] = sp4_sentinel
        h.ram[0xC680:0xC6A0] = sp4_sentinel
        self._init_combat(h)

        # Ensure live SP-3 matches target D8Boss_GalePal before flashing
        gale_pal = (ROOT / "Sprites/Bosses/d8_gyorg_obj_gale_sp3.pal").read_bytes()
        h.ram[0xC660:0xC680] = gale_pal
        h.ram[0xC460:0xC480] = gale_pal
        sp3_idx1_before = bytes(h.ram[0xC662:0xC664])
        sp3_minis_before = bytes(h.ram[0xC678:0xC680])

        # Armored Gale (Manta_PuffMask+1 > 0) MUST refuse SP-3 flash even if Manta_Flash+1 is poked!
        h.put(MANTA_PUFF_MASK + 1, 0x07)
        h.put(MANTA_FLASH + 1, 16)
        h.put(0x0015, 0)
        self._tick(h, 1, frame=0x02)
        self.assertEqual(h.get(D8FX_GALE_PAL_STATE), 0, "Armored Gale (PuffMask+1 > 0) must NOT flash SP-3")
        self.assertEqual(bytes(h.ram[0xC664:0xC678]), gale_pal[4:24], "Armored Gale SP-3 must remain normal")

        # Vulnerable Gale (Manta_PuffMask+1 == 0): Flash ON frame latches SP-3 to white-gold
        h.put(MANTA_PUFF_MASK + 1, 0x00)
        h.put(MANTA_FLASH + 1, 16)
        self._tick(h, 1, frame=0x02)
        self.assertEqual(h.get(D8FX_GALE_PAL_STATE), 1, "Gale SP-3 flash state must latch to 1 on flash-on frame")
        expected_flash = b"".join(struct.pack("<H", w) for w in GALE_FLASH_WORDS)
        self.assertEqual(bytes(h.ram[0xC464:0xC478]), expected_flash, "Aux SP-3 [2..11] must load white-gold flash ramp")
        self.assertEqual(bytes(h.ram[0xC664:0xC678]), expected_flash, "Live SP-3 [2..11] must load white-gold flash ramp")
        self.assertEqual(bytes(h.ram[0xC662:0xC664]), sp3_idx1_before, "SP-3 [1] pure white must remain untouched")
        self.assertEqual(bytes(h.ram[0xC678:0xC680]), sp3_minis_before, "SP-3 [12..15] Green Mini colors must remain untouched")
        self.assertEqual(bytes(h.ram[0xC480:0xC4A0]), sp4_sentinel, "Aux SP-4 (Link shadow / Gust Jar) must NEVER be touched")
        self.assertEqual(bytes(h.ram[0xC680:0xC6A0]), sp4_sentinel, "Live SP-4 (Link shadow / Gust Jar) must NEVER be touched")

        # Flash OFF frame: (FrameCtr & 2) == 0 restores exact D8Boss_GalePal[2..11]
        self._tick(h, 1, frame=0x04)
        self.assertEqual(h.get(D8FX_GALE_PAL_STATE), 0)
        self.assertEqual(bytes(h.ram[0xC464:0xC478]), gale_pal[4:24], "Aux SP-3 [2..11] must restore exact D8Boss_GalePal")
        self.assertEqual(bytes(h.ram[0xC664:0xC678]), gale_pal[4:24], "Live SP-3 [2..11] must restore exact D8Boss_GalePal")
        self.assertEqual(bytes(h.ram[0xC480:0xC4A0]), sp4_sentinel)
        self.assertEqual(bytes(h.ram[0xC680:0xC6A0]), sp4_sentinel)

        # Transition to Sanctuary while flashed must also immediately restore normal SP-3
        h.put(MANTA_FLASH + 1, 10)
        self._tick(h, 1, frame=0x02)
        self.assertEqual(h.get(D8FX_GALE_PAL_STATE), 1)
        h.put(SPR_ACTION + 0, 3)  # !MACT_Sanctuary
        h.put(MANTA_BLOW_TIMER, 40)
        self._tick(h, 1, frame=0x02)
        self.assertEqual(h.get(D8FX_GALE_PAL_STATE), 0)
        self.assertEqual(bytes(h.ram[0xC664:0xC678]), gale_pal[4:24], "Sanctuary action must restore normal SP-3")
        self.assertEqual(bytes(h.ram[0xC680:0xC6A0]), sp4_sentinel)

    # ------------------------------------------------------------------
    # 2. Damage & puff-strip events trigger impact FX (armor strips pop sparks)
    # ------------------------------------------------------------------
    def test_every_damage_and_puff_strip_triggers_flash_and_sparks(self) -> None:
        h = self.make()
        self._init_combat(h)

        # (a) Gust Jar puff strip on Mother strips puff 0 & arms PopSparkTmr = 12 -> emits $9F sparks
        h.put(MANTA_FLASH + 0, 0)
        h.put(MANTA_PUFF_MASK + 0, 0x07)
        h.put(MANTA_PUFF_MODE + 0, 1)  # actively pulled
        lx, ly = self._get16(h, LINK_X), self._get16(h, LINK_Y)
        self._put16(h, MANTA_PUFF_X + 0, lx + 8)
        self._put16(h, MANTA_PUFF_Y + 0, ly + 12)
        h.put(GUST_JAR_STATE, 1)
        h.put(GUST_JAR_DIR, 0)
        self._tick(h, 1)
        self.assertEqual(h.get(MANTA_PUFF_MASK + 0), 0x06, "Gust Jar must strip puff 0")
        self.assertGreater(h.get(D8FX_POP_SPARK_TMR), 0, "Gust Jar puff strip must arm radial pop sparks")
        h.put(GUST_JAR_STATE, 0)
        self._tick(h, 1)
        entries = self._assert_region_a_discipline(h, "puff_strip_pop")
        spark_tiles = [e for e in entries if e[3] == 0x9F]
        self.assertGreaterEqual(len(spark_tiles), 2, "Puff pop burst must emit 2 expanding $9F sparks in Region A")

        # (b) Reflected orb puff strip strips one puff & arms HitSparkTmr > 0
        h.put(MANTA_FLASH + 0, 0)
        h.put(MANTA_PUFF_MASK + 0, 0x03)
        h.put(MANTA_WITHDRAW, 0)
        mx0, my0 = self._get16(h, MANTA_X + 0), self._get16(h, MANTA_Y + 0)
        h.put(MANTA_ORB_STATE + 0, 2)  # reflected
        h.put(MANTA_ORB_OWNER + 0, 0)
        self._put16(h, MANTA_ORB_X + 0, mx0)
        self._put16(h, MANTA_ORB_Y + 0, my0)
        h.put(MANTA_ORB_VX + 0, 0)
        h.put(MANTA_ORB_VY + 0, 0)
        self._tick(h, 1)
        self.assertEqual(h.get(MANTA_PUFF_MASK + 0), 0x02, "Reflected orb must strip one puff")
        self.assertGreater(h.get(D8FX_HIT_SPARK_TMR), 0, "Reflected orb puff strip must arm impact spark")

        # (c) Sword slash on staggered Mother sets Manta_Flash+0 = 22, Hurt timer = 24, HitSparkTmr > 0
        h.put(MANTA_HP + 0, 5)
        h.put(MANTA_STATE + 0, 2)  # !MState_Staggered
        h.put(MANTA_FLASH + 0, 0)
        h.put(D8FX_HIT_SPARK_TMR, 0)
        mx0, my0 = self._get16(h, MANTA_X + 0), self._get16(h, MANTA_Y + 0)
        self._put16(h, LINK_X, mx0 - 8)
        self._put16(h, LINK_Y, my0 + 8)
        h.put(LINK_FACING, 0)
        h.put(LINK_SWORD_TMR, 2)
        self._tick(h, 1)
        self.assertEqual(h.get(MANTA_HP + 0), 4)
        self.assertEqual(h.get(MANTA_FLASH + 0), 22, "Sword slash must set Manta_Flash+0 = 22")
        self.assertEqual(h.get(MANTA_STATE + 0), 3, "Non-fatal sword hit must enter !MState_Hurt")
        self.assertEqual(h.get(MANTA_TIMER + 0), 24, "Hurt recoil hold must be 24f")
        self.assertGreater(h.get(D8FX_HIT_SPARK_TMR), 0, "Sword slash must arm impact starburst")
        h.put(LINK_SWORD_TMR, 0)
        self._tick(h, 1)
        entries = self._assert_region_a_discipline(h, "sword_hit_spark")
        self.assertTrue(any(e[3] == 0x8B for e in entries), "Impact burst must emit center $8B StrikeFlash")
        self.assertGreaterEqual(len([e for e in entries if e[3] == 0x9F]), 2, "Impact burst must emit 2 $9F sparks")

        # (d) Mother HP-floor guard (Manta_Withdraw == 1): reflected orb clinks WITHOUT damage flash,
        #     and emits 2-piece deflect ring ($8D + $9F) at tink point!
        h.put(MANTA_WITHDRAW, 1)
        h.put(MANTA_STATE + 0, 0)
        h.put(MANTA_PUFF_MASK + 0, 0)
        h.put(MANTA_FLASH + 0, 0)
        h.put(MANTA_TINK_TMR, 0)
        h.put(D8FX_HIT_SPARK_TMR, 0)
        h.put(D8FX_POP_SPARK_TMR, 0)
        mx0, my0 = self._get16(h, MANTA_X + 0), self._get16(h, MANTA_Y + 0)
        h.put(MANTA_ORB_STATE + 0, 2)
        h.put(MANTA_ORB_OWNER + 0, 0)
        self._put16(h, MANTA_ORB_X + 0, mx0)
        self._put16(h, MANTA_ORB_Y + 0, my0)
        self._tick(h, 1)
        self.assertEqual(h.get(MANTA_FLASH + 0), 0, "Guarded Mother HP-floor clink must NOT trigger damage flash")
        self.assertGreaterEqual(h.get(MANTA_TINK_TMR), 18, "Guarded clink must set Manta_TinkTmr")
        self._tick(h, 1)
        entries = self._assert_region_a_discipline(h, "guarded_tink_ring")
        self.assertTrue(any(e[3] == 0x8D for e in entries), "Guarded clink must emit $8D deflect ring")
        self.assertTrue(any(e[3] == 0x9F for e in entries), "Guarded clink must emit $9F clink spark")

    # ------------------------------------------------------------------
    # 3. Target signifiers: Staggered 4-corner reticle, Withdraw lock,
    #    Charged Shield lock, and Armored Puff shimmer (all Region A prio 2)
    # ------------------------------------------------------------------
    def test_target_signifiers_reticle_withdraw_caster_and_puffs_prio2(self) -> None:
        h = self.make()
        self._init_combat(h)

        # (a) Staggered Mother: 4-corner pulsing reticle ($8F x4) with oscillating radius 12 -> 14 -> 16
        h.put(MANTA_STATE + 0, 2)  # !MState_Staggered
        h.put(MANTA_TIMER + 0, 150)
        h.put(MANTA_PUFF_MASK + 0, 0)
        h.put(MANTA_PUFF_MASK + 1, 0)
        h.put(MANTA_RIDE_STATE, 1)  # even when riding Mother (BehindId == 1), reticle renders in Region A!
        radii = []
        for f in (0x00, 0x08, 0x10):  # (f >> 3) & 3 = 0, 1, 2 -> radius 12, 14, 16
            h.put(MANTA_STATE + 0, 2)
            h.put(MANTA_TIMER + 0, 150)
            # Capture Manta_Y+0 right before draw (Manta_RunCombat eases Manta_Y+0 afterwards)
            drawn_my0 = self._get16(h, MANTA_Y + 0)
            drawn_cam_y = self._get16(h, 0x00E8)
            self._tick(h, 1, frame=f)
            entries = self._assert_region_a_discipline(h, f"stagger_reticle_f{f:02X}")
            corners = [e for e in entries if e[3] == 0x8F]
            self.assertEqual(len(corners), 4, f"Staggered Mother must emit 4 $8F corners at frame {f:#04x}")
            flips = sorted((c[4] & 0xC0) for c in corners)
            self.assertEqual(flips, [0x00, 0x40, 0x80, 0xC0], "4 corners must have TL/TR/BL/BR flips")
            xs = sorted(c[1] for c in corners)
            ys = sorted(c[2] for c in corners)
            radii.append((xs[-1] - xs[0]) // 2)
            # 4 corners sit centered at face Y (Manta_Y+0 - 22); top-left corner Y of 8x8 tile => mean Y + 4 == face_screen_y
            face_scr_y = (drawn_my0 - 22 - drawn_cam_y) & 0xFF
            self.assertEqual((ys[0] + ys[-1]) // 2 + 4, face_scr_y,
                             "Staggered Mother 4-corner reticle must center on face Y (Manta_Y - 22)")
        self.assertEqual(radii, [12, 14, 16], f"Stagger reticle must pulse 12 -> 14 -> 16 px, got {radii}")

        # Recovery warning blink: Manta_Timer+0 < 40 & (frame & 4) == 0 hides reticle
        h.put(MANTA_STATE + 0, 2)
        h.put(MANTA_TIMER + 0, 20)
        self._tick(h, 1, frame=0x00)
        entries = self._assert_region_a_discipline(h, "stagger_blink_off")
        self.assertEqual([e for e in entries if e[3] == 0x8F], [], "Stagger reticle must blink off on last 40f when ($1A & 4)==0")

        # (b) Mother HP-floor (Manta_Withdraw == 1 -> Gale is target): Gale gets $8D ring + 2 spinning $8F corners!
        h.put(MANTA_STATE + 0, 0)
        h.put(MANTA_STATE + 1, 0)
        h.put(MANTA_WITHDRAW, 1)
        h.put(MANTA_HP + 1, 4)
        self._tick(h, 1, frame=0x08)  # ($1A & 8) != 0 -> ring + TL/BR corners
        entries = self._assert_region_a_discipline(h, "withdraw_gale_lock")
        rings = [e for e in entries if e[3] == 0x8D]
        corners = [e for e in entries if e[3] == 0x8F]
        self.assertGreaterEqual(len(rings), 1, "Withdraw==1 must emit $8D target ring on Gale")
        self.assertEqual(len(corners), 2, "Withdraw==1 must emit 2 spinning $8F lock brackets on Gale")
        self.assertEqual([c[4] & 0x0F for c in corners], [0x0D, 0x0D], "Gale lock brackets must use high-contrast SP-6 gold ($2D)")

        # (c) Mirror Shield Charged (Manta_ShieldChg > 0, ShieldTgt == 0): Mother gets steady $8D ring + 2 spinning $8F corners!
        #     Verify BOTH frame=0x00 (($1A & 4)==0 -> $2D gold) and frame=0x04 (($1A & 4)!=0 -> $27 strike) keep prio==2 (no $00 hole!).
        h.put(MANTA_WITHDRAW, 0)
        h.put(MANTA_MPAT, 0)
        h.put(MANTA_RIDE_STATE, 3)
        h.put(MANTA_SHIELD_CHG, 120)
        h.put(MANTA_SHIELD_TGT, 0)
        for f, expected_pal in ((0x00, 0x2D), (0x04, 0x27)):
            self._tick(h, 1, frame=f)  # ($1A & 8) == 0 yet ring stays STEADY when charged!
            entries = self._assert_region_a_discipline(h, f"shield_charged_target_f{f:02X}")
            rings_c = [e for e in entries if e[3] == 0x8D]
            corners_c = [e for e in entries if e[3] == 0x8F]
            self.assertGreaterEqual(len(rings_c), 1, f"Charged Mirror Shield (f={f:#04x}) must show steady $8D ring on target")
            self.assertEqual(len(corners_c), 2, f"Charged Mirror Shield (f={f:#04x}) must show 2 spinning $8F brackets on target")
            for c in corners_c:
                self.assertEqual((c[4] >> 4) & 0x03, 2, f"Target $8F corner must keep prio==2 at f={f:#04x}")
                self.assertEqual(c[4] & 0x3F, expected_pal, f"Mother target corner at f={f:#04x} must use props=${expected_pal:02X}")
        h.put(MANTA_SHIELD_CHG, 0)

        # (d) Armored puffs shimmer sweep (8/32f gold $2D -> cyan H-flip $67 -> cumulus $27) & Gust-pulled flicker
        h.put(MANTA_PUFF_MASK + 0, 0x01)  # puff 0 only
        h.put(MANTA_PUFF_MODE + 0, 0)
        self._put16(h, LINK_X, 0x0C20)  # clear of puff 0 so it renders in Region A
        self._put16(h, LINK_Y, 0x1220)
        seen_props = set()
        for f in (0x01, 0x05, 0x0C):
            self._tick(h, 1, frame=f)
            entries = self._assert_region_a_discipline(h, f"puff_shimmer_f{f:02X}")
            puffs = [e for e in entries if e[3] in (0xA0, 0xA2)]
            self.assertGreaterEqual(len(puffs), 1)
            seen_props.add(puffs[0][4])
        self.assertEqual(seen_props, {0x2D, 0x67, 0x27}, f"Armored puff must sweep gold/cyan/cumulus, saw {seen_props}")

        # Pulled puff (Manta_PuffMode == 1) draws $A4 flickering $2D / $27
        h.put(GUST_JAR_STATE, 1)
        h.put(MANTA_PUFF_MODE + 0, 1)
        self._put16(h, MANTA_PUFF_X + 0, 0x0CA0)
        self._put16(h, MANTA_PUFF_Y + 0, 0x1280)
        pull_props = set()
        for f in (0x00, 0x02):
            h.put(MANTA_PUFF_MODE + 0, 1)
            self._put16(h, MANTA_PUFF_X + 0, 0x0CA0)
            self._put16(h, MANTA_PUFF_Y + 0, 0x1280)
            self._tick(h, 1, frame=f)
            entries = self._assert_region_a_discipline(h, f"puff_pull_f{f:02X}")
            pulled = [e for e in entries if e[3] == 0xA4]
            self.assertGreaterEqual(len(pulled), 1, "Pulled puff must emit !MTile_PuffPull ($A4)")
            pull_props.add(pulled[0][4])
        self.assertEqual(pull_props, {0x27, 0x2D}, f"Pulled puff must flicker $27/$2D, saw {pull_props}")

    # ------------------------------------------------------------------
    # 4. Gale multi-beat death strobe & cascading radial OAM bursts
    # ------------------------------------------------------------------
    def test_gale_multi_beat_death_strobe_and_radial_bursts(self) -> None:
        h = self.make()
        sp4_sentinel = bytes((0x44 + i * 3) & 0xFF for i in range(32))
        h.ram[0xC480:0xC4A0] = sp4_sentinel
        h.ram[0xC680:0xC6A0] = sp4_sentinel
        self._init_combat(h)

        gale_pal = (ROOT / "Sprites/Bosses/d8_gyorg_obj_gale_sp3.pal").read_bytes()
        h.ram[0xC460:0xC480] = gale_pal
        h.ram[0xC660:0xC680] = gale_pal

        # Deliver killing sword blow to Gale (HP 1 -> 0)
        h.put(MANTA_HP + 1, 1)
        h.put(MANTA_STATE + 1, 2)  # !MState_Staggered
        h.put(MANTA_FLASH + 1, 0)
        mx1, my1 = self._get16(h, MANTA_X + 2), self._get16(h, MANTA_Y + 2)
        self._put16(h, LINK_X, mx1 - 8)
        self._put16(h, LINK_Y, my1 + 8)
        h.put(LINK_FACING, 0)
        h.put(LINK_SWORD_TMR, 2)
        self._tick(h, 1, frame=0x01)
        h.put(LINK_SWORD_TMR, 0)

        self.assertEqual(h.get(MANTA_HP + 1), 0)
        self.assertEqual(h.get(MANTA_STATE + 1), 5, "Killed Gale must enter !MState_Dead")
        self.assertEqual(h.get(MANTA_PHASE2), 1, "Killed Gale must trigger Phase 2")
        self.assertGreater(h.get(MANTA_FLASH + 1), 0, "Gale kill must keep Manta_Flash+1 > 0 for Cloud Pad rescue")
        self.assertEqual(h.get(D8FX_GALE_DEATH_TMR), 47, "Gale death must arm 48f burst timer (47 after first tick)")

        # Beat 1 (t=47..25): SP-3 strobes white-gold, Gale body stays visible under 4 cascading explosions!
        self._tick(h, 1, frame=0x02)
        self.assertEqual(h.get(D8FX_GALE_PAL_STATE), 1, "Beat 1 must strobe Gale SP-3 white-gold")
        entries_b1 = self._assert_region_a_discipline(h, "gale_death_beat1")
        burst_b1 = [e for e in entries_b1 if e[3] in (0xC8, 0x8B, 0xA2, 0xAE)]
        self.assertGreaterEqual(len(burst_b1), 4, f"Gale Beat 1 must emit 4 cascading explosions, got {len(burst_b1)}")

        # Advance to Beat 2 detonation (t ~ 20): 6 expanding radial bursts ($C8 x4 + $8B x2), Flash+1 decayed to 0
        self._tick(h, 26)
        self.assertTrue(15 <= h.get(D8FX_GALE_DEATH_TMR) <= 22)
        self.assertEqual(h.get(MANTA_FLASH + 1), 0, "Dead Gale Manta_Flash+1 must decay cleanly to 0 after Beat 1")
        entries_b2 = self._assert_region_a_discipline(h, "gale_death_beat2_radial")
        self.assertGreaterEqual(len([e for e in entries_b2 if e[3] == 0xC8]), 4, "Gale Beat 2 must emit 4 diagonal $C8 blasts")
        self.assertGreaterEqual(len([e for e in entries_b2 if e[3] == 0x8B]), 2, "Gale Beat 2 must emit 2 vertical $8B flashes")

        # Advance to Beat 2 cloud dissipation (t ~ 10): 4 $A2 puffs + 2 $9F sparkles
        self._tick(h, 10)
        self.assertTrue(5 <= h.get(D8FX_GALE_DEATH_TMR) <= 12)
        entries_d = self._assert_region_a_discipline(h, "gale_death_dissip")
        self.assertGreaterEqual(len([e for e in entries_d if e[3] == 0xA2]), 4, "Gale dissipation must emit 4 $A2 puffs")
        self.assertGreaterEqual(len([e for e in entries_d if e[3] == 0x9F]), 2, "Gale dissipation must emit 2 $9F sparkles")

        # Finish countdown -> timer == 0, SP-3 restored cleanly, SP-4 untouched!
        self._tick(h, 15)
        self.assertEqual(h.get(D8FX_GALE_DEATH_TMR), 0)
        self.assertEqual(h.get(D8FX_GALE_PAL_STATE), 0)
        self.assertEqual(bytes(h.ram[0xC664:0xC678]), gale_pal[4:24], "SP-3 must restore cleanly after Gale death")
        self.assertEqual(bytes(h.ram[0xC480:0xC4A0]), sp4_sentinel, "SP-4 must stay untouched throughout Gale death")
        self.assertEqual(bytes(h.ram[0xC680:0xC6A0]), sp4_sentinel, "SP-4 must stay untouched throughout Gale death")

    # ------------------------------------------------------------------
    # 5. Mother death continuity (no 52f vanish!) + 3-beat Finale bursts
    # ------------------------------------------------------------------
    def test_mother_death_continuity_and_3beat_finale_bursts(self) -> None:
        h = self.make()
        self._init_combat(h)

        # Gale already down; kill Mother -> enters Action 3 (!MACT_Sanctuary)
        h.put(MANTA_HP + 1, 0)
        h.put(MANTA_STATE + 1, 5)
        h.put(MANTA_HP + 0, 1)
        h.put(MANTA_STATE + 0, 2)
        h.put(MANTA_FLASH + 0, 0)
        mx0, my0 = self._get16(h, MANTA_X + 0), self._get16(h, MANTA_Y + 0)
        self._put16(h, LINK_X, mx0 - 8)
        self._put16(h, LINK_Y, my0 + 8)
        h.put(LINK_FACING, 0)
        h.put(LINK_SWORD_TMR, 2)
        self._tick(h, 1)
        h.put(LINK_SWORD_TMR, 0)
        self.assertEqual(h.get(SPR_ACTION + 0), 3)
        self.assertEqual(h.get(MANTA_SANCTUARY), 1, "Killing frame preserves legacy Manta_Sanctuary==1 contract")

        # Action 3 (!MACT_Sanctuary): Mother stays VISIBLE (Manta_Sanctuary==2, BG2 on) + 4 Region-A shockwave bursts!
        self._tick(h, 2)
        self.assertEqual(h.get(MANTA_SANCTUARY), 2, "Manta_RunSanctuary must keep Mother visible (no 52f vanish!)")
        self.assertEqual(h.get(0x001C) & 0x02, 0x02, "BG2 must remain enabled while Mother is visible in Sanctuary")
        entries_a3 = self._assert_region_a_discipline(h, "mother_action3_shockwave")
        self.assertEqual(len(entries_a3), 4, "Action 3 Sanctuary beat must emit 4 Region-A shockwave bursts")

        # Action 4 (!MACT_Explode) Beat 1 (BlowTimer = 140): 4 cascading wingspan explosions
        h.put(SPR_ACTION + 0, 4)
        h.put(MANTA_BLOW_TIMER, 140)
        self._put16(h, MANTA_X + 0, 0x0C80)
        self._put16(h, MANTA_Y + 0, 0x1290)
        self._tick(h, 1, frame=0x04)
        entries_m1 = self._assert_region_a_discipline(h, "mother_finale_beat1")
        self.assertEqual(len(entries_m1), 4, "Mother Finale Beat 1 (160..100) must emit 4 wingspan explosions")

        # Action 4 Beat 2 (BlowTimer = 72): 8 rapid cascading wingspan explosions
        h.put(MANTA_BLOW_TIMER, 72)
        self._tick(h, 1, frame=0x06)
        entries_m2 = self._assert_region_a_discipline(h, "mother_finale_beat2")
        self.assertEqual(len(entries_m2), 8, "Mother Finale Beat 2 (99..40) must emit 8 rapid wingspan explosions")

        # Action 4 Beat 3 Nova (BlowTimer = 30), even with Manta_Y sunk off bottom ($12F0 -> clamped $12B8!)
        h.put(MANTA_BLOW_TIMER, 30)
        self._put16(h, MANTA_Y + 0, 0x12F0)
        self._tick(h, 1, frame=0x08)
        entries_m3 = self._assert_region_a_discipline(h, "mother_finale_beat3_nova")
        self.assertEqual(len(entries_m3), 7, "Mother Finale Beat 3 nova (39..20) must emit 7 radiant bursts on-screen")
        self.assertTrue(any(e[3] == 0x8B for e in entries_m3), "Beat 3 nova must emit center $8B starburst")
        self.assertEqual(len([e for e in entries_m3 if e[3] == 0xC8]), 4, "Beat 3 nova must emit 4 $C8 blasts")
        self.assertEqual(len([e for e in entries_m3 if e[3] == 0xA2]), 2, "Beat 3 nova must emit 2 $A2 clouds")

        # Action 4 Beat 3 Dissipation (BlowTimer = 14): 6 dissipating puffs + sparks
        h.put(MANTA_BLOW_TIMER, 14)
        self._tick(h, 1, frame=0x0A)
        entries_md = self._assert_region_a_discipline(h, "mother_finale_beat3_dissip")
        self.assertEqual(len(entries_md), 6, "Mother Finale Beat 3 dissipation (19..1) must emit 6 puffs/sparks")
        self.assertEqual(len([e for e in entries_md if e[3] == 0xA2]), 4)
        self.assertEqual(len([e for e in entries_md if e[3] == 0x9F]), 2)

        # Action 5 (!MACT_Hold): 0 Region-A bursts (clean ceremony!)
        h.put(SPR_ACTION + 0, 5)
        h.put(MANTA_BLOW_TIMER, 50)
        self._tick(h, 1, frame=0x0C)
        self.assertEqual(self._region_a_entries(h), [], "Action 5 Hold must emit 0 Region-A finale bursts")

    # ------------------------------------------------------------------
    # 6. BG2 corner-horn / lag-frame fix, 3-tier lightning, 4x28 HDMA wave
    # ------------------------------------------------------------------
    def test_bg2_horn_guard_3tier_lightning_and_wave_parity(self) -> None:
        h = self.make()
        self._init_combat(h)

        # (a) D8Fx_SetArenaCamAndBg2_Long immediately repairs $011E/$0122 clobbered by $02:87FC
        h.put(MANTA_BG2_SCROLL_ACTIVE, 1)
        self._put16(h, MANTA_BG2_HOFS, 0x0080)
        self._put16(h, MANTA_BG2_VOFS, 0x006C)
        self._put16(h, 0x011A, 0x0002)
        self._put16(h, 0x011C, 0x0001)
        self._put16(h, 0x011E, 0x0C00)  # stale vanilla $02:87FC value
        self._put16(h, 0x0122, 0x1200)
        self._call_jsl_raw(h, "D8Fx_SetArenaCamAndBg2_Long")
        self.assertEqual(self._get16(h, 0x011E), 0x0082, "Pre-draw camera lock must restore $011E = Bg2Hofs + shake")
        self.assertEqual(self._get16(h, 0x0122), 0x006D, "Pre-draw camera lock must restore $0122 = Bg2Vofs + shake")

        # Must NOT hijack Module07_02 ($10=$07, $11=$02) door fade
        h.put(SUBMODULE, 0x02)
        self._put16(h, 0x011E, 0x0C00)
        self._put16(h, 0x0122, 0x1500)
        self._call_jsl_raw(h, "D8Fx_SetArenaCamAndBg2_Long")
        self.assertEqual(self._get16(h, 0x011E), 0x0C00)
        self.assertEqual(self._get16(h, 0x0122), 0x1500)
        h.put(SUBMODULE, 0x00)

        # (b) Mother parked away (Manta_Withdraw == 2 OR Manta_MPat == 4) clears $1C bit 1 and sets Bg2Vofs=$0180
        self._put16(h, 0x011A, 0x0000)
        self._put16(h, 0x011C, 0x0000)
        h.put(MANTA_HP + 0, 2)
        h.put(MANTA_WITHDRAW, 2)
        h.put(MANTA_MPAT, 4)
        h.put(0x001C, 0x17)
        self._call_jsl_raw(h, "Manta_SyncOpenSkyFrame_Long")
        self.assertEqual(h.get(0x001C) & 0x02, 0, "Parked Mother (Withdraw==2) must disable BG2 ($1C bit 1) to prevent horn leak")
        self.assertEqual(self._get16(h, MANTA_BG2_VOFS), 0x0180)

        # Returning Mother re-enables BG2 ($1C bit 1)
        h.put(MANTA_WITHDRAW, 3)
        h.put(MANTA_MPAT, 5)
        self._call_jsl_raw(h, "Manta_SyncOpenSkyFrame_Long")
        self.assertEqual(h.get(0x001C) & 0x02, 0x02, "Returning Mother must re-enable BG2 ($1C bit 1)")

        # (c) 3-tier BossFx_PalFlash: writes 3 distinct lightning colors ($6E52, $7B7B, $7FFF), never flat $7FFF!
        storm_addr = self.labels["Manta_StormSky"]
        h.put(0x00, storm_addr & 0xFF)
        h.put(0x01, (storm_addr >> 8) & 0xFF)
        h.put(0x02, (storm_addr >> 16) & 0xFF)
        h.put(0x03, 1)
        self._call_jsl_raw(h, "BossFx_PalSeek", a=113, y=3)
        self._call_jsl_raw(h, "BossFx_PalFlash", a=1)
        c113 = self._get16(h, 0x7EC500 + 113 * 2)
        c114 = self._get16(h, 0x7EC500 + 114 * 2)
        c115 = self._get16(h, 0x7EC500 + 115 * 2)
        self.assertEqual((c113, c114, c115), (0x6E52, 0x7B7B, 0x7FFF), "Storm lightning must use 3-tier contrast ramp")
        self.assertEqual(len({c113, c114, c115}), 3, "3 sky slots must remain distinct (0 flat-white palette_corrupt!)")
        # Decays cleanly back to Manta_StormSky ($38E6, $4D8B, $5E51)
        for _ in range(32):
            self._call_jsl_raw(h, "BossFx_Tick")
        self.assertEqual(h.get(BOSSFX_PAL_COUNT), 0, "Lightning seek must finish cleanly")
        self.assertEqual(self._get16(h, 0x7EC500 + 113 * 2), 0x38E6)
        self.assertEqual(self._get16(h, 0x7EC500 + 114 * 2), 0x4D8B)
        self.assertEqual(self._get16(h, 0x7EC500 + 115 * 2), 0x5E51)

        # (d) 4x28 unrolled BossFx_WaveFrame builds exact 112-entry HDMA table matching Row3 + $0120
        self._put16(h, 0x7E0120, 0x0040)
        self._call_jsl_raw(h, "BossFx_WaveStart", a=4, y=2)
        for _ in range(20):
            self._call_jsl_raw(h, "BossFx_Tick")
        buf = h.get(BOSSFX_BUF)
        tbl = BOSSFX_TBL_B if buf else BOSSFX_TBL_A
        phase = h.get(0x7FA3E6) & 0x1F
        base_x = (self._get16(h, 0x7E0120) + self._get16(h, 0x7FA2B8)) & 0xFFFF
        for k in range(112):
            self.assertEqual(h.get(tbl + k * 3), 0x02, f"HDMA entry {k} header must be $02")
            row_val = self._get16(h, BOSSFX_ROW3 + (phase + k) * 3)
            expected = (row_val + base_x) & 0xFFFF
            actual = self._get16(h, tbl + k * 3 + 1)
            self.assertEqual(actual, expected, f"4x28 HDMA wave entry {k} mismatch: {actual:#06x} != {expected:#06x}")
        self.assertEqual(h.get(tbl + 112 * 3), 0x00, "HDMA table must terminate with $00 after entry 111")


    # ------------------------------------------------------------------
    # 7. Round 5: Gale SP-3 CGRAM dirty-flag cache & strict armor gate
    # ------------------------------------------------------------------
    def test_r5_gale_sp3_cgram_cache_and_armor_gate(self) -> None:
        h = self.make()
        sp4_sentinel = bytes((0x33 + i * 7) & 0xFF for i in range(32))
        h.ram[0xC480:0xC4A0] = sp4_sentinel
        h.ram[0xC680:0xC6A0] = sp4_sentinel
        self._init_combat(h)

        gale_pal = (ROOT / "Sprites/Bosses/d8_gyorg_obj_gale_sp3.pal").read_bytes()
        expected_flash = b"".join(struct.pack("<H", w) for w in GALE_FLASH_WORDS)
        h.ram[0xC460:0xC480] = gale_pal
        h.ram[0xC660:0xC680] = gale_pal

        # (a) Idle normal frame: cached == 0 -> fast-exit skips CGRAM writes & $15 bump!
        h.put(MANTA_FLASH + 1, 0)
        h.put(D8FX_GALE_DEATH_TMR, 0)
        h.put(0x0015, 0)
        self._call_jsl_raw(h, "D8Fx_SyncGalePal_Long", x=0)
        self.assertEqual(h.get(0x0015), 0, "Idle cached normal Gale SP-3 must NOT bump $15")
        self.assertEqual(h.get(D8FX_GALE_PAL_STATE), 0)

        # (b) Armored Gale (Manta_PuffMask+1 > 0) with Manta_Flash+1 poked: refuses flash, $15 stays 0!
        h.put(MANTA_PUFF_MASK + 1, 0x05)
        h.put(MANTA_FLASH + 1, 16)
        h.put(FRAME_CTR, 0x02)
        h.put(0x0015, 0)
        self._call_jsl_raw(h, "D8Fx_SyncGalePal_Long", x=0)
        self.assertEqual(h.get(D8FX_GALE_PAL_STATE), 0, "Armored Gale must NEVER latch SP-3 flash")
        self.assertEqual(h.get(0x0015), 0, "Armored Gale refused flash must skip redundant $15 bump")
        self.assertEqual(bytes(h.ram[0xC664:0xC678]), gale_pal[4:24])

        # (c) Strip armor -> frame $02 transitions 0 -> 1 (bumps $15 once), frame $03 stays 1 (skips $15!)
        h.put(MANTA_PUFF_MASK + 1, 0x00)
        h.put(FRAME_CTR, 0x02)
        h.put(0x0015, 0)
        self._call_jsl_raw(h, "D8Fx_SyncGalePal_Long", x=0)
        self.assertEqual(h.get(D8FX_GALE_PAL_STATE), 1)
        self.assertEqual(h.get(0x0015), 1, "State transition 0 -> 1 must bump $15 once")
        self.assertEqual(bytes(h.ram[0xC664:0xC678]), expected_flash)

        # Consecutive flash-on frame ($03 also has ($1A & 2) != 0): cached == 1 -> ZERO CGRAM write / $15!
        h.put(FRAME_CTR, 0x03)
        h.put(0x0015, 0)
        self._call_jsl_raw(h, "D8Fx_SyncGalePal_Long", x=0)
        self.assertEqual(h.get(D8FX_GALE_PAL_STATE), 1)
        self.assertEqual(h.get(0x0015), 0, "Consecutive same-state flash frame must skip redundant $15 write")

        # (d) If armor returns while cached == 1, D8Fx_SyncGalePal_Long MUST immediately force normal restore!
        h.put(MANTA_PUFF_MASK + 1, 0x03)
        h.put(FRAME_CTR, 0x02)
        h.put(0x0015, 0)
        self._call_jsl_raw(h, "D8Fx_SyncGalePal_Long", x=0)
        self.assertEqual(h.get(D8FX_GALE_PAL_STATE), 0, "Regained armor must force Gale SP-3 back to normal")
        self.assertEqual(h.get(0x0015), 1, "Restoring normal SP-3 after armor return must bump $15 once")
        self.assertEqual(bytes(h.ram[0xC664:0xC678]), gale_pal[4:24])

        # Subsequent armored frame skips $15 again
        h.put(0x0015, 0)
        self._call_jsl_raw(h, "D8Fx_SyncGalePal_Long", x=0)
        self.assertEqual(h.get(0x0015), 0)

        # (e) Gale defeat burst (D8Fx_GaleDeathTmr >= 24) STILL flashes SP-3 even if dead/puffs nonzero
        h.put(MANTA_STATE + 1, 5)
        h.put(D8FX_GALE_DEATH_TMR, 36)
        h.put(FRAME_CTR, 0x02)
        h.put(0x0015, 0)
        self._call_jsl_raw(h, "D8Fx_SyncGalePal_Long", x=0)
        self.assertEqual(h.get(D8FX_GALE_PAL_STATE), 1, "Gale defeat burst Beat 1 must strobe SP-3 white-gold")
        self.assertEqual(h.get(0x0015), 1)

        # (f) D8Fx_Reset_Long resets cached Gale palette state back to 0; SP-4 untouched throughout
        self._call_jsl_raw(h, "D8Fx_Reset_Long")
        self.assertEqual(h.get(D8FX_GALE_PAL_STATE), 0, "D8Fx_Reset_Long must clear cached Gale palette state")
        self.assertEqual(bytes(h.ram[0xC480:0xC4A0]), sp4_sentinel, "Aux SP-4 must stay 100% untouched")
        self.assertEqual(bytes(h.ram[0xC680:0xC6A0]), sp4_sentinel, "Live SP-4 must stay 100% untouched")

    # ------------------------------------------------------------------
    # 8. Round 5: BossFx_WaveFrame 30 Hz split & BossFx_PalStepAll skips
    # ------------------------------------------------------------------
    def test_r5_wave_30hz_split_and_pal_step_fast_exit(self) -> None:
        h = self.make()
        self._init_combat(h)

        # (a) BossFx_WaveFrame 30 Hz alternate-frame split in steady state
        self._put16(h, 0x7E0120, 0x0040)
        self._call_jsl_raw(h, "BossFx_WaveStart", a=4, y=2)
        # Ramp Amp from 0 -> 4 (16 ticks) + settle into steady state
        for _ in range(18):
            self._call_jsl_raw(h, "BossFx_Tick")
        self.assertEqual(h.get(BOSSFX_AMP), 4)
        self.assertEqual(h.get(BOSSFX_WAVE_DIRTY), 0)

        # Advance until next tick will be an EVEN WaveTick (skipped frame)
        if (h.get(BOSSFX_WAVE_TICK) & 1) == 0:
            self._call_jsl_raw(h, "BossFx_Tick")
        # Now WaveTick is odd -> next Tick makes it even (SKIP), tick after makes it odd (REBUILD)
        buf_before_skip = h.get(BOSSFX_BUF)
        phase_before_skip = h.get(BOSSFX_PHASE)
        tbl_live = BOSSFX_TBL_B if buf_before_skip else BOSSFX_TBL_A
        tbl_live_snapshot = bytes(h.ram[tbl_live - 0x7E0000 : tbl_live - 0x7E0000 + 337])
        # Change $0120 so any unexpected rebuild would visibly mutate the back buffer
        self._put16(h, 0x7E0120, 0x0055)
        self._call_jsl_raw(h, "BossFx_Tick")
        self.assertEqual(h.get(BOSSFX_BUF), buf_before_skip, "30 Hz skipped frame must NOT flip BossFx_Buf")
        self.assertEqual(h.get(BOSSFX_PHASE), phase_before_skip, "30 Hz skipped frame must keep phase in sync with active table")
        self.assertEqual(
            bytes(h.ram[tbl_live - 0x7E0000 : tbl_live - 0x7E0000 + 337]),
            tbl_live_snapshot,
            "Active HDMA table must remain 100% intact across skipped frame",
        )
        self.assertEqual(h.get(0x009B) & 0x40, 0x40, "HDMA ch6 must remain enabled on skipped frame")

        # Next tick (odd WaveTick) MUST rebuild back buffer with new $0120 and flip BossFx_Buf!
        self._call_jsl_raw(h, "BossFx_Tick")
        self.assertNotEqual(h.get(BOSSFX_BUF), buf_before_skip, "Rebuild frame must flip BossFx_Buf")
        self.assertEqual(h.get(BOSSFX_PHASE), (phase_before_skip + 2) & 0x1F)

        # Idempotent BossFx_ShearSet (same target/speed) must NOT force dirty rebuild on a skip frame!
        self._call_jsl_raw(h, "BossFx_ShearSet", a=0, y=0)
        self.assertEqual(h.get(BOSSFX_WAVE_DIRTY), 0, "Idempotent BossFx_ShearSet must not dirty wave")
        buf_before_idemp = h.get(BOSSFX_BUF)
        self._call_jsl_raw(h, "BossFx_Tick")
        self.assertEqual(h.get(BOSSFX_BUF), buf_before_idemp, "Unchanged ShearSet must preserve 30 Hz skip")

        # Advance one rebuild so next tick would be skipped, then change ShearSet -> MUST rebuild immediately!
        self._call_jsl_raw(h, "BossFx_Tick")
        buf_before_dirty = h.get(BOSSFX_BUF)
        self._call_jsl_raw(h, "BossFx_ShearSet", a=4, y=2)
        self.assertEqual(h.get(BOSSFX_WAVE_DIRTY), 1, "Changed ShearSet must set BossFx_WaveDirty=1")
        self._call_jsl_raw(h, "BossFx_Tick")
        self.assertNotEqual(h.get(BOSSFX_BUF), buf_before_dirty, "Dirty wave must rebuild immediately even on skip parity")
        self.assertEqual(h.get(BOSSFX_WAVE_DIRTY), 0)

        # (b) BossFx_PalStepAll: fast-exit on PalCount==0, and NO $15 bump when 0 RGB channels move!
        h.put(BOSSFX_PAL_COUNT, 0)
        h.put(0x0015, 0)
        self._call_jsl_raw(h, "BossFx_Tick")
        self.assertEqual(h.get(0x0015), 0, "BossFx_PalCount==0 must not bump $15")

        # Set target colors identical to current CGRAM -> 0 channels move -> PalCount clears to 0 with $15 == 0!
        storm_addr = self.labels["Manta_StormSky"]
        self._put16(h, 0x7EC500 + 113 * 2, 0x38E6)
        self._put16(h, 0x7EC500 + 114 * 2, 0x4D8B)
        self._put16(h, 0x7EC500 + 115 * 2, 0x5E51)
        h.put(0x00, storm_addr & 0xFF)
        h.put(0x01, (storm_addr >> 8) & 0xFF)
        h.put(0x02, (storm_addr >> 16) & 0xFF)
        h.put(0x03, 1)
        self._call_jsl_raw(h, "BossFx_PalSeek", a=113, y=3)
        h.put(0x0015, 0)
        self._call_jsl_raw(h, "BossFx_Tick")
        self.assertEqual(h.get(BOSSFX_PAL_COUNT), 0, "Already-converged PalSeek must stop immediately")
        self.assertEqual(h.get(0x0015), 0, "BossFx_PalStepAll must NOT bump $15 when 0 RGB channels moved")

        # Differ by 1 channel -> step 1 moves & bumps $15, step 2 sees 0 moved & clears PalCount WITHOUT $15!
        self._put16(h, 0x7EC500 + 113 * 2, 0x38E7)
        h.put(0x00, storm_addr & 0xFF)
        h.put(0x01, (storm_addr >> 8) & 0xFF)
        h.put(0x02, (storm_addr >> 16) & 0xFF)
        h.put(0x03, 1)
        self._call_jsl_raw(h, "BossFx_PalSeek", a=113, y=3)
        h.put(0x0015, 0)
        self._call_jsl_raw(h, "BossFx_Tick")
        self.assertEqual(self._get16(h, 0x7EC500 + 113 * 2), 0x38E6)
        self.assertEqual(h.get(0x0015), 1, "Moving an RGB channel must bump $15")
        h.put(0x0015, 0)
        self._call_jsl_raw(h, "BossFx_Tick")
        self.assertEqual(h.get(BOSSFX_PAL_COUNT), 0)
        self.assertEqual(h.get(0x0015), 0, "Settling step with 0 channel delta must NOT bump $15")

    # ------------------------------------------------------------------
    # 9. Round 5: Banking/Surge Warning Cue (!D8R5_BankSlide) & Minis Split
    # ------------------------------------------------------------------
    def test_r5_banking_warning_cue_and_minis_frame_split(self) -> None:
        h = self.make()
        self._init_combat(h)

        # Park Link centrally and Cloud Pad clearly on-screen; clear other signifiers/FX
        self._put16(h, LINK_X, 0x0C80)
        self._put16(h, LINK_Y, 0x1278)
        self._put16(h, MANTA_CLOUD_PAD_X, 0x0C40)
        self._put16(h, MANTA_CLOUD_PAD_Y, 0x12A0)
        h.put(MANTA_PAD_STATE, 0)
        h.put(MANTA_STATE + 0, 0)
        h.put(MANTA_STATE + 1, 0)
        h.put(MANTA_WITHDRAW, 0)
        h.put(MANTA_SHIELD_CHG, 0)
        h.put(MANTA_ECL_TMR, 0)
        h.put(D8R5_BANK_SLIDE, 0)

        # (a) BankSlide == 0 -> no banking warning chevron/spark/pad-ring emitted
        self._tick(h, 1, frame=0x02)
        entries_off = self._assert_region_a_discipline(h, "bank_slide_off")
        self.assertEqual([e for e in entries_off if e[3] in (0x8D, 0x8F, 0x9F)], [])

        # (b) BankSlide = $1C (Gale bank, bit 7=0 -> slide Right/+X toward Pad)
        h.put(D8R5_BANK_SLIDE, 0x1C)
        self._tick(h, 1, frame=0x02)
        link_sx = (self._get16(h, LINK_X) + 8) - self._get16(h, MANTA_ORIGIN_X)
        entries_r = self._assert_region_a_discipline(h, "bank_slide_right")
        chev_r = [e for e in entries_r if e[3] == 0x8F]
        sparks_r = [e for e in entries_r if e[3] == 0x9F]
        rings_r = [e for e in entries_r if e[3] == 0x8D]
        self.assertEqual(len(chev_r), 1, "BankSlide right must emit 1 directional $8F chevron")
        self.assertEqual(len(sparks_r), 1, "BankSlide right must emit 1 trailing $9F spark")
        self.assertEqual(len(rings_r), 1, "BankSlide active with Pad up must emit 1 $8D Cloud Pad beacon ring")
        self.assertEqual(chev_r[0][4] & 0x40, 0x40, "Right-slide chevron must be H-flipped ($40)")
        self.assertGreater(chev_r[0][1], link_sx, "Right-slide chevron must appear to the right of Link")
        self.assertGreater(chev_r[0][1], sparks_r[0][1], "Trailing spark must sit behind right-pointing chevron")

        # (c) BankSlide = $DC (Mother HIGH surge bit 6=1, bit 7=1 -> slide Left/-X toward Pad)
        h.put(D8R5_BANK_SLIDE, 0xDC)
        self._tick(h, 1, frame=0x04)
        link_sx = (self._get16(h, LINK_X) + 8) - self._get16(h, MANTA_ORIGIN_X)
        entries_l = self._assert_region_a_discipline(h, "bank_slide_left")
        chev_l = [e for e in entries_l if e[3] == 0x8F]
        sparks_l = [e for e in entries_l if e[3] == 0x9F]
        rings_l = [e for e in entries_l if e[3] == 0x8D]
        self.assertEqual(len(chev_l), 1, "BankSlide left must emit 1 directional $8F chevron")
        self.assertEqual(len(sparks_l), 1, "BankSlide left must emit 1 trailing $9F spark")
        self.assertEqual(len(rings_l), 1, "BankSlide left with Pad up must emit 1 $8D Cloud Pad beacon ring")
        self.assertEqual(chev_l[0][4] & 0x40, 0x00, "Left-slide chevron must NOT be H-flipped")
        self.assertLess(chev_l[0][1], link_sx, "Left-slide chevron must appear to the left of Link")
        self.assertLess(chev_l[0][1], sparks_l[0][1], "Trailing spark must sit behind left-pointing chevron")
        # Color pulse: frame $02 uses cyan ($27/$67), frame $04 uses gold ($2D)
        self.assertEqual(chev_r[0][4] & 0x0F, 0x07, "Frame $02 must pulse cyan SP-3 ($27/$67)")
        self.assertEqual(chev_l[0][4] & 0x0F, 0x0D, "Frame $04 must pulse gold SP-6 ($2D)")

        # (d) Cloud Pad gone (Manta_PadState == 2): still emits Link chevron+spark, omits pad ring
        h.put(D8R5_BANK_SLIDE, 0xDC)
        h.put(MANTA_PAD_STATE, 2)
        self._tick(h, 1, frame=0x04)
        entries_nopad = self._assert_region_a_discipline(h, "bank_slide_pad_gone")
        self.assertEqual(len([e for e in entries_nopad if e[3] == 0x8F]), 1)
        self.assertEqual(len([e for e in entries_nopad if e[3] == 0x8D]), 0)
        h.put(D8R5_BANK_SLIDE, 0)
        h.put(MANTA_PAD_STATE, 0)

        # (e) Manta_UpdateMinis slot-interleaved frame-split: 30 Hz orbit math, 60 Hz OAM & hit checks
        h.put(MANTA_PHASE2, 1)
        h.put(MANTA_MINI_STATE + 0, 1)  # !MiniSt_Circle
        h.put(MANTA_MINI_STATE + 1, 1)  # !MiniSt_Circle
        h.put(MANTA_MINI_TMR + 0, 60)
        h.put(MANTA_MINI_TMR + 1, 60)
        h.put(MANTA_MINI_ANGLE + 0, 0)
        h.put(MANTA_MINI_ANGLE + 1, 32)
        self._put16(h, MANTA_MINI_X + 0, 0x0C50)
        self._put16(h, MANTA_MINI_Y + 0, 0x1260)
        self._put16(h, MANTA_MINI_X + 2, 0x0CB0)
        self._put16(h, MANTA_MINI_Y + 2, 0x1260)
        # Keep Link riding Mother so Manta_MiniHoldOff is clear
        mx0, my0 = self._get16(h, MANTA_X + 0), self._get16(h, MANTA_Y + 0)
        self._put16(h, LINK_X, mx0 - 8)
        self._put16(h, LINK_Y, my0 - 16)
        h.put(MANTA_RIDE_STATE, 1)

        # Even frame ($02): Mini 0 runs orbit math (+2 angle, -2 timer), Mini 1 skips orbit math; BOTH draw!
        self._tick(h, 1, frame=0x02)
        self.assertEqual(h.get(MANTA_MINI_ANGLE + 0), 2, "Even frame must step Mini 0 orbit angle (+2)")
        self.assertEqual(h.get(MANTA_MINI_TMR + 0), 58, "Even frame must step Mini 0 timer (-2)")
        self.assertEqual(h.get(MANTA_MINI_ANGLE + 1), 32, "Even frame must skip Mini 1 orbit math")
        self.assertEqual(h.get(MANTA_MINI_TMR + 1), 60, "Even frame must skip Mini 1 timer decrement")
        entries_me = self._assert_region_a_discipline(h, "minis_even_draw")
        self.assertGreaterEqual(len([e for e in entries_me if 0x60 <= e[3] <= 0x77]), 6, "Both minis must draw on even frame")

        # Odd frame ($03): Mini 1 runs orbit math, Mini 0 skips orbit math; BOTH draw AND Mini 0 STILL pops on sword hit!
        lx, ly = self._get16(h, LINK_X), self._get16(h, LINK_Y)
        self._put16(h, MANTA_MINI_X + 0, lx + 8)
        self._put16(h, MANTA_MINI_Y + 0, ly + 12 - 18)  # right on Up sword tip
        h.put(LINK_FACING, 0)
        h.put(LINK_SWORD_TMR, 2)
        self._tick(h, 1, frame=0x03)
        h.put(LINK_SWORD_TMR, 0)
        self.assertEqual(h.get(MANTA_MINI_ANGLE + 1), 34, "Odd frame must step Mini 1 orbit angle (+2)")
        self.assertEqual(h.get(MANTA_MINI_TMR + 1), 58, "Odd frame must step Mini 1 timer (-2)")
        self.assertEqual(h.get(MANTA_MINI_STATE + 0), 3, "60 Hz sword hit check must pop Mini 0 even on its skipped odd frame!")

    # ------------------------------------------------------------------
    # 10. Round 6: Shield-Break Shatter, Cloud-Bounce Tink, Bare-Core Signifiers,
    #     HIGH Solo Aggro Pad Beacon & Mother Departure Rumble Chevron
    # ------------------------------------------------------------------
    def test_r6_shield_break_cloud_tink_bare_signifiers_and_high_depart_cues(self) -> None:
        h = self.make()
        self._init_combat(h)

        # Keep Link clear of mantas and idle timers quiet
        self._put16(h, LINK_X, 0x0C20)
        self._put16(h, LINK_Y, 0x1220)
        h.put(MANTA_RIDE_STATE, 0)
        h.put(MANTA_MPAT, 0)
        h.put(0x7ED4F6, 0)  # Manta_Stance
        h.put(D8R5_BANK_SLIDE, 0)
        h.put(MANTA_ECL_TMR, 0)
        h.put(MANTA_SHIELD_CHG, 0)
        h.put(MANTA_WITHDRAW, 0)

        # (a) Armored Cloud Bounce (PuffMask != 0) vs Metal/Ward Clink (PuffMask == 0) in Manta_Tink_Long
        h.put(MANTA_TINK_TMR, 0)
        h.put(MANTA_PUFF_MASK + 0, 0x07)
        self._put16(h, 0x0000, 0x0C80)
        self._put16(h, 0x0002, 0x1280)
        h.put(0x7E012E, 0)
        self._call_jsl_raw(h, "Manta_Tink_Long", x=0)
        self.assertEqual(h.get(D8FX_TINK_KIND), 1, "Armored Manta tink must set D8Fx_TinkKind = 1")
        self.assertEqual(h.get(MANTA_TINK_TMR), 20)
        self.assertEqual(h.get(0x7E012E), 0x25, "Armored cloud bounce must play gusty puff-bounce SFX2.$25")
        self._tick(h, 1, frame=0x02)
        entries_cloud = self._assert_region_a_discipline(h, "cloud_tink_bounce")
        self.assertTrue(any(e[3] == 0xAA for e in entries_cloud), "Cloud bounce must emit expanding !MTile_WingDraft ($AA)")
        self.assertTrue(any(e[3] == 0xA4 for e in entries_cloud), "Cloud bounce must emit recoil !MTile_PuffPull ($A4)")
        self.assertEqual([e for e in entries_cloud if e[3] == 0x8D], [], "Cloud bounce must NOT emit metal clink ring $8D")

        h.put(MANTA_TINK_TMR, 0)
        h.put(MANTA_PUFF_MASK + 0, 0x00)
        h.put(0x7E012E, 0)
        self._call_jsl_raw(h, "Manta_Tink_Long", x=0)
        self.assertEqual(h.get(D8FX_TINK_KIND), 0, "Bare/ward tink must set D8Fx_TinkKind = 0")
        self.assertEqual(h.get(0x7E012E), 0x05, "Metal/ward clink must play SFX2.$05")
        self._tick(h, 1, frame=0x02)
        entries_metal = self._assert_region_a_discipline(h, "metal_tink_clink")
        self.assertTrue(any(e[3] == 0x8D for e in entries_metal), "Metal clink must emit $8D ring")
        self.assertTrue(any(e[3] == 0x9F for e in entries_metal), "Metal clink must emit $9F spark")
        h.put(MANTA_TINK_TMR, 0)

        # (b) D8Fx_ArmShieldBreak_Long: arms 16f face-anchored break burst (dy=-22 Mother / -10 Gale),
        #     quake=$0A, SFX2=$22, NEVER touches Manta_Flash
        h.put(MANTA_FLASH + 0, 0)
        self._put16(h, MANTA_X + 0, 0x0C84)
        self._put16(h, MANTA_Y + 0, 0x1278)
        self._call_jsl_raw(h, "D8Fx_ArmShieldBreak_Long", x=0, y=0x19)
        self.assertEqual((h.cpu.x & 0xFF, h.cpu.y & 0xFF), (0, 0x19))
        self.assertEqual(self._get16(h, D8FX_BREAK_X), 0x0C84)
        self.assertEqual(self._get16(h, D8FX_BREAK_Y), 0x1278 - 22, "Mother shield-break burst must anchor at face Y (Manta_Y - 22)")
        self.assertEqual(h.get(MANTA_FLASH + 0), 0)

        h.put(MANTA_FLASH + 1, 0)
        self._put16(h, MANTA_X + 2, 0x0CA8)
        self._put16(h, MANTA_Y + 2, 0x1264)
        h.put(0x7FF384, 0)  # BossKit_Quake
        h.put(0x7E012E, 0)
        self._call_jsl_raw(h, "D8Fx_ArmShieldBreak_Long", x=1, y=0x42)
        self.assertEqual(h.cpu.x & 0xFF, 1)
        self.assertEqual(h.cpu.y & 0xFF, 0x42)
        self.assertEqual(h.get(D8FX_BREAK_TMR), 16)
        self.assertEqual(self._get16(h, D8FX_BREAK_X), 0x0CA8)
        self.assertEqual(self._get16(h, D8FX_BREAK_Y), 0x1264 - 10, "Gale shield-break burst must anchor at face Y (Manta_Y - 10)")
        self.assertEqual(h.get(0x7FF384), 0x0A)
        self.assertEqual(h.get(0x7E012E), 0x22)
        self.assertEqual(h.get(MANTA_FLASH + 1), 0, "D8Fx_ArmShieldBreak_Long must NEVER touch Manta_Flash")

        # Keep PuffMask == 0 (shield just broke!) so 3/3 Cloud Dome never emits extra $A2 alongside shatter wisps
        h.put(MANTA_PUFF_MASK + 0, 0x00)
        h.put(MANTA_PUFF_MASK + 1, 0x00)
        self._tick(h, 1, frame=0x02)  # Phase 1 (BreakTmr=16 -> 15): StrikeFlash + 2x PuffB (3 OAM, <= 6 slivers)
        self.assertEqual(h.get(D8FX_BREAK_TMR), 15)
        entries_brk = self._assert_region_a_discipline(h, "shield_break_burst_p1")
        self.assertEqual(len([e for e in entries_brk if e[3] == 0x8B]), 1, "Shield break phase 1 must emit 1 !MTile_StrikeFlash ($8B)")
        self.assertEqual(len([e for e in entries_brk if e[3] == 0xA2]), 2, "Shield break phase 1 must emit 2 !MTile_PuffB shards ($A2)")
        self.assertEqual(h.get(MANTA_FLASH + 1), 0)

        h.put(D8FX_BREAK_TMR, 6)
        self._tick(h, 1, frame=0x02)  # Phase 2 (BreakTmr=6 -> 5): 2x PuffB + 2x ShieldSpark (4 OAM, <= 6 slivers)
        self.assertEqual(h.get(D8FX_BREAK_TMR), 5)
        entries_brk2 = self._assert_region_a_discipline(h, "shield_break_burst_p2")
        self.assertEqual(len([e for e in entries_brk2 if e[3] == 0x8B]), 0, "Shield break phase 2 must omit center $8B StrikeFlash")
        self.assertEqual(len([e for e in entries_brk2 if e[3] == 0xA2]), 2, "Shield break phase 2 must emit 2 !MTile_PuffB shards ($A2)")
        bx = (self._get16(h, D8FX_BREAK_X) - self._get16(h, 0x00E2) - 4) & 0xFF
        by = (self._get16(h, D8FX_BREAK_Y) - self._get16(h, 0x00E8) - 4) & 0xFF
        spark_coords = {(e[1], e[2]) for e in entries_brk2 if e[3] == 0x9F}
        self.assertIn(((bx + 11) & 0xFF, (by + 11) & 0xFF), spark_coords, "Phase 2 must emit +r/2,+r/2 $9F trail")
        self.assertIn(((bx - 11) & 0xFF, (by - 11) & 0xFF), spark_coords, "Phase 2 must emit -r/2,-r/2 $9F trail")
        self.assertEqual(h.get(MANTA_FLASH + 1), 0)

        # D8Fx_Reset_Long clears Round-6 BossFx WRAM + D8Fx_BehindCache..D8Fx_RegBPuffE ($7FA1C6..$7FA1F9)
        behind_cache = self.labels["D8Fx_BehindCache"]
        regb_cnt = self.labels["D8Fx_RegBPuffCnt"]
        regb_end = self.labels["D8Fx_RegBPuffE"] + 9
        h.put(behind_cache, 0x03)
        h.put(regb_cnt, 0x0A)
        h.put(regb_end, 0x03)
        self._call_jsl_raw(h, "D8Fx_Reset_Long")
        self.assertEqual(
            (h.get(D8FX_TINK_KIND), h.get(D8FX_BREAK_TMR), h.get(behind_cache), h.get(regb_cnt), h.get(regb_end)),
            (0, 0, 0, 0, 0),
        )

        # (c) Bare-Core Open Signifiers (face-anchored dy=-22 Mother / -10 Gale):
        #     Gale (PuffMask+1==0, Orbit/Charge) shows $A8 glowing core pulsing $2D/$27 + 2 diagonal $9F glints at face Y!
        h.put(MANTA_PUFF_MASK + 0, 0x07)
        h.put(MANTA_PUFF_MASK + 1, 0x00)
        h.put(MANTA_STATE + 1, 0)  # !MState_Orbit
        self._put16(h, MANTA_X + 2, 0x0CA0)
        self._put16(h, MANTA_Y + 2, 0x1260)
        gale_core_props = set()
        glint_props = set()
        for f in (0x00, 0x08):
            h.put(MANTA_STATE + 1, 0)
            self._put16(h, MANTA_X + 2, 0x0CA0)
            self._put16(h, MANTA_Y + 2, 0x1260)
            gale_face_scr_y = (0x1260 - 10 - self._get16(h, 0x00E8)) & 0xFF
            self._tick(h, 1, frame=f)
            entries_bare_g = self._assert_region_a_discipline(h, f"bare_gale_f{f:02X}")
            cores = [e for e in entries_bare_g if e[3] == 0xA8]
            glints = [e for e in entries_bare_g if e[3] == 0x9F]
            self.assertEqual(len(cores), 1, f"Bare orbiting Gale must emit $A8 core on frame {f:#04x}")
            self.assertEqual(len(glints), 2, f"Bare orbiting Gale must emit 2 diagonal $9F glints on frame {f:#04x}")
            self.assertEqual(cores[0][2], (gale_face_scr_y - 8) & 0xFF, "Gale $A8 core must anchor at face Y (Manta_Y+2 - 10)")
            self.assertEqual((glints[0][2] + glints[1][2]) // 2 + 4, gale_face_scr_y, "Gale $9F glints must center on face Y")
            self.assertEqual([e for e in entries_bare_g if e[3] == 0x8F], [], "Bare non-staggered Gale must NOT emit Staggered $8F reticle")
            gale_core_props.add(cores[0][4] & 0x0F)
            glint_props.add(glints[0][4] & 0x0F)
        self.assertEqual(gale_core_props, {0x0D, 0x07}, f"Bare Gale core must pulse gold ($2D) / cyan ($27), saw {gale_core_props}")
        self.assertEqual(glint_props, {0x0D, 0x07}, f"Bare diagonal glints must pulse gold/cyan, saw {glint_props}")

        # Gale in Charge (1) also shows $A8 + 2x $9F; Hurt (3), Recover (4), Dive (6) suppress both
        h.put(MANTA_STATE + 1, 1)  # !MState_Charge
        self._tick(h, 1, frame=0x00)
        entries_chg = self._assert_region_a_discipline(h, "bare_gale_charge")
        self.assertEqual(len([e for e in entries_chg if e[3] == 0x9F]), 2)
        for st in (3, 4, 6):
            h.put(MANTA_STATE + 1, st)
            self._tick(h, 1, frame=0x00)
            entries_off = self._assert_region_a_discipline(h, f"bare_gale_st{st}")
            self.assertEqual([e for e in entries_off if e[3] in (0xA8, 0x9F)], [], f"Gale state {st} must suppress bare-core cues")

        # Mother (PuffMask+0==0): Manta_EyeProps_Long pulses gold/cyan, and bare face signifier works in BOTH LOW and HIGH stance!
        h.put(MANTA_PUFF_MASK + 1, 0x07)
        h.put(MANTA_STATE + 1, 0)
        h.put(MANTA_PUFF_MASK + 0, 0x00)
        h.put(MANTA_STATE + 0, 0)
        h.put(MANTA_FLASH + 0, 0)
        eye_props = set()
        for f in (0x00, 0x08):
            h.put(FRAME_CTR, f)
            self._call_jsl_raw(h, "Manta_EyeProps_Long")
            self.assertTrue(h.cpu.c)
            eye_props.add(h.cpu.a & 0xFF)
        self.assertEqual(eye_props, {0x2D, 0x27}, "Manta_EyeProps_Long on bare non-Hurt Mother must pulse gold/cyan")

        h.put(MANTA_WITHDRAW, 0)
        h.put(MANTA_MPAT, 0)
        self._put16(h, MANTA_X + 0, 0x0C80)
        self._put16(h, MANTA_Y + 0, 0x1298)
        for stance in (0, 1):
            self._put16(h, MANTA_X + 0, 0x0C80)
            self._put16(h, MANTA_Y + 0, 0x1298)
            m_face_scr_y = (0x1298 - 22 - self._get16(h, 0x00E8)) & 0xFF
            h.put(0x7ED4F6, stance)
            h.put(MANTA_PAD_STATE, 2)
            self._tick(h, 1, frame=0x00)
            glints_m = [e for e in self._assert_region_a_discipline(h, f"bare_mother_st{stance}") if e[3] == 0x9F]
            self.assertEqual(len(glints_m), 2, f"Bare Mother stance {stance} must emit 2 diagonal $9F glints")
            self.assertEqual((glints_m[0][2] + glints_m[1][2]) // 2 + 4, m_face_scr_y,
                             f"Mother bare $9F glints (stance {stance}) must center on face Y (Manta_Y - 22)")

        # Suppressed when Withdraw==1/2 or MPat>=Tell
        for w, mp, st in ((1, 0, 0), (2, 0, 0), (0, 2, 0), (0, 2, 1)):
            h.put(MANTA_WITHDRAW, w)
            h.put(MANTA_MPAT, mp)
            h.put(0x7ED4F6, st)
            h.put(MANTA_PAD_STATE, 2)  # suppress pad ring during signifier isolation
            self._tick(h, 1, frame=0x00)
            entries_m = self._assert_region_a_discipline(h, f"bare_mother_w{w}_m{mp}_s{st}")
            self.assertEqual([e for e in entries_m if e[3] == 0x9F], [], f"Mother bare glints must hide for w={w}, mpat={mp}, stance={st}")

        # (d) Solo Aggro Cloud Pad vantage ring ($8D): pulses when HIGH (Stance==1) OR bare Mother in Solo Aggro, if RideState != 3
        h.put(MANTA_PUFF_MASK + 0, 0x07)
        h.put(MANTA_WITHDRAW, 3)
        h.put(MANTA_MPAT, 0)
        h.put(MANTA_PHASE2, 1)
        h.put(MANTA_HP + 1, 0)
        h.put(MANTA_STATE + 1, 5)
        h.put(0x7ED4F6, 1)  # HIGH stance
        h.put(MANTA_RIDE_STATE, 1)
        h.put(MANTA_PAD_STATE, 0)
        self._put16(h, MANTA_CLOUD_PAD_X, 0x0C48)
        self._put16(h, MANTA_CLOUD_PAD_Y, 0x12A6)
        self._tick(h, 1, frame=0x08)  # ($1A & $08) != 0 -> ring ON
        self.assertEqual(len([e for e in self._assert_region_a_discipline(h, "high_pad_on") if e[3] == 0x8D]), 1)
        h.put(MANTA_RIDE_STATE, 1)
        self._tick(h, 1, frame=0x00)  # ($1A & $08) == 0 -> pulse OFF
        self.assertEqual(len([e for e in self._assert_region_a_discipline(h, "high_pad_off") if e[3] == 0x8D]), 0)

        # LOW Solo Aggro with bare Mother (PuffMask+0==0) ALSO pulses Cloud Pad vantage ring while RideState != 3, and hides on Pad (RideState==3)
        h.put(0x7ED4F6, 0)  # LOW stance
        h.put(MANTA_PUFF_MASK + 0, 0x00)
        h.put(MANTA_RIDE_STATE, 1)
        self._tick(h, 1, frame=0x08)
        self.assertEqual(len([e for e in self._assert_region_a_discipline(h, "bare_low_pad_on") if e[3] == 0x8D]), 1)
        h.put(MANTA_RIDE_STATE, 3)
        self._tick(h, 1, frame=0x08)
        self.assertEqual(len([e for e in self._assert_region_a_discipline(h, "bare_low_on_pad_off") if e[3] == 0x8D]), 0)

        # (e) Mother departure rumble (!MPat_Tell & RideState==1): directional chevron pointing toward Gale
        h.put(MANTA_PHASE2, 0)
        h.put(0x7ED4F6, 0)
        h.put(MANTA_HP + 1, 4)
        h.put(MANTA_STATE + 1, 0)
        h.put(MANTA_WITHDRAW, 0)
        h.put(MANTA_MPAT, 2)  # !MPat_Tell
        h.put(0x7ED4C4, 60)  # MPatTmr
        h.put(0x7ED4C5, 0)
        h.put(MANTA_RIDE_STATE, 1)
        self._put16(h, MANTA_X + 0, 0x0C80)
        self._put16(h, MANTA_Y + 0, 0x1290)
        self._put16(h, 0x7ED4C6, 0x0C80)
        self._put16(h, 0x7ED4C8, 0x1290)
        self._put16(h, LINK_X, 0x0C78)  # center = 0x0C80
        self._put16(h, LINK_Y, 0x1284)
        self._put16(h, MANTA_X + 2, 0x0CC0)  # Gale right of Link -> H-flipped ($40) chevron right of Link
        self._put16(h, MANTA_Y + 2, 0x1290)
        self._tick(h, 1, frame=0x02)
        chev = [e for e in self._assert_region_a_discipline(h, "depart_chevron_r") if e[3] == 0x8F]
        self.assertEqual(len(chev), 1, "Departure Tell while riding Mother must emit 1 $8F directional chevron")
        self.assertEqual(chev[0][4] & 0x40, 0x40, "Gale right of Link must emit H-flipped ($40) chevron")

    def test_r6b_sky_beam_hdma_repeat_modes_glint_and_cohesive_ray(self) -> None:
        h = self.make()
        self._init_combat(h)

        # (a) Mode 1 vertical repeat-mode HDMA table ($7FA700/$7FA900): fringes + solid pulse + atomic $4352 swap
        h.put(0x009B, 0)
        h.put(0x0097, 0)
        h.put(0x0096, 0)
        self._call_jsl_raw(h, "BossFx_ColumnStart", a=0x03, y=0x00)
        self._call_jsl_raw(h, "BossFx_ColumnSpan", a=0x00, y=128)
        self._call_jsl_raw(h, "BossFx_ColumnMode_Long", a=1, y=64)
        self._call_jsl_raw(h, "BossFx_ColumnSet", a=124, y=24)  # ColL=100, ColR=147

        ptr16 = h.hw_regs.get(0x4352, 0) | (h.hw_regs.get(0x4353, 0) << 8)
        rep_a = h.addr("BossFx_ColRepA")
        rep_b = h.addr("BossFx_ColRepB")
        buf_idx = h.get(h.addr("BossFx_ColBuf")) & 0x01
        expected_ptr = (rep_b if buf_idx else rep_a) & 0xFFFF
        self.assertEqual(ptr16, expected_ptr, "$004352 must point to newly completed double buffer")

        # Decode Mode 1 repeat chunks and check alternating outer edges + solid pulse bar at Y=58..69
        tbl_addr = rep_b if buf_idx else rep_a
        off = 0
        lines: list[tuple[int, int]] = []
        while off < 512:
            hdr = h.get(tbl_addr + off)
            off += 1
            if hdr == 0:
                break
            if hdr & 0x80:
                cnt = hdr & 0x7F
                for _ in range(cnt):
                    lines.append((h.get(tbl_addr + off), h.get(tbl_addr + off + 1)))
                    off += 2
            else:
                lval = h.get(tbl_addr + off)
                rval = h.get(tbl_addr + off + 1)
                off += 2
                lines.extend([(lval, rval)] * hdr)
        self.assertEqual(len(lines), 224, f"Mode 1 HDMA table must cover 224 scanlines, got {len(lines)}")
        # Scanline 10 (outside pulse): alternates (100, 147) and inner (111, 136)
        self.assertEqual(lines[10][0], 100)
        self.assertGreater(lines[11][0], 100, "Mode 1 even/odd fringe must alternate inner scanline edge")
        # Scanlines 58..69 (pulse around Y=64): both even & odd hold outer width 100..147
        self.assertTrue(all(lines[y][0] == 100 and lines[y][1] == 147 for y in range(58, 70)),
                        f"Pulse band 58..69 must solidify to (100, 147), got {lines[58:70]}")
        # Scanline 160 (below ColBot=128): hidden ($FF, $00)
        self.assertEqual(lines[160], (0xFF, 0x00))

        # (b) Mode 2 horizontal band: 4 alternating top fringes, solid center, 4 bottom fringes
        self._call_jsl_raw(h, "BossFx_ColumnSpan", a=80, y=120)
        self._call_jsl_raw(h, "BossFx_ColumnMode_Long", a=2, y=0)
        self._call_jsl_raw(h, "BossFx_ColumnSet", a=128, y=127)  # ColL=1, ColR=254
        buf_idx2 = h.get(h.addr("BossFx_ColBuf")) & 0x01
        tbl2 = rep_b if buf_idx2 else rep_a
        ptr16_2 = h.hw_regs.get(0x4352, 0) | (h.hw_regs.get(0x4353, 0) << 8)
        self.assertEqual(ptr16_2, tbl2 & 0xFFFF)
        off2 = 0
        lines2: list[tuple[int, int]] = []
        while off2 < 512:
            hdr = h.get(tbl2 + off2)
            off2 += 1
            if hdr == 0:
                break
            lines2.extend([(h.get(tbl2 + off2), h.get(tbl2 + off2 + 1))] * hdr)
            off2 += 2
        self.assertEqual(lines2[80:84], [(1, 254), (0xFF, 0), (1, 254), (0xFF, 0)], "Mode 2 top fringe must alternate")
        self.assertEqual(lines2[90], (1, 254), "Mode 2 center band must be solid")
        self.assertEqual(lines2[116:120], [(0xFF, 0), (1, 254), (0xFF, 0), (1, 254)], "Mode 2 bottom fringe must alternate")

        # (c) Descending $8B pulse flare & steady white-gold shield glint (ShieldChg >= 32 never blinks off)
        self._call_jsl_raw(h, "BossFx_ColumnStop")
        self._put16(h, 0x0090, 0x0800)
        self._put16(h, 0x0092, 0x0A00)
        h.put(MANTA_ECL_TMR, 60)
        h.put(0x7ED4E4, 0)             # vertical col
        self._put16(h, 0x7ED4BA, 0x0C88)  # Manta_EclX
        h.put(h.addr("BossFx_ColBot"), 128)
        h.put(h.addr("BossFx_ColPulse"), 64)
        h.put(MANTA_SHIELD_CHG, 0)
        h.put(FRAME_CTR, 0x04)
        h.ram[0x0800:0x0880] = b"\xF0" * 0x80
        self._call_jsl_raw(h, "Manta_DrawBolt_Long", x=0)
        entries_p = self._assert_region_a_discipline(h, "sky_beam_pulse_flare")
        self.assertTrue(any(e[3] == 0x8B and 44 <= e[2] <= 68 for e in entries_p),
                        f"Active vertical beam must emit $8B descending pulse flare near Y=64, got {entries_p}")

        h.put(MANTA_ECL_TMR, 0)
        h.put(h.addr("BossFx_ColPulse"), 0)
        h.put(MANTA_SHIELD_CHG, 64)  # >= 32 -> steady every frame (no 2/2 blink)
        for f in (0x00, 0x02):
            h.put(FRAME_CTR, f)
            self._put16(h, 0x0090, 0x0800)
            self._put16(h, 0x0092, 0x0A00)
            h.ram[0x0800:0x0880] = b"\xF0" * 0x80
            self._call_jsl_raw(h, "Manta_DrawBolt_Long", x=0)
            glints = [e for e in self._assert_region_a_discipline(h, f"steady_glint_f{f:02X}") if e[3] == 0x9F]
            self.assertGreaterEqual(len(glints), 1, f"ShieldChg>=32 must emit steady $9F glint on frame={f:#04x}")

        # (d) Cohesive 3-segment reflected ray tail (OrbState==3) in Manta_DrawCosmetic_Long
        h.put(MANTA_SHIELD_CHG, 0)
        h.put(MANTA_ORB_STATE + 0, 3)
        h.put(MANTA_ORB_OWNER + 0, 0)
        self._put16(h, MANTA_ORB_X + 0, 0x0C80)
        self._put16(h, MANTA_ORB_Y + 0, 0x1278)
        h.put(MANTA_ORB_VX + 0, 0x00)
        h.put(MANTA_ORB_VY + 0, 0xF9)  # -7 px/f
        h.put(0x000D, 0)
        self._put16(h, 0x0090, 0x0800)
        self._put16(h, 0x0092, 0x0A00)
        h.ram[0x0800:0x0880] = b"\xF0" * 0x80
        self._call_jsl_raw(h, "Manta_DrawCosmetic_Long", db=0x2E)
        ray_entries = self._assert_region_a_discipline(h, "cohesive_ray_tail")
        self.assertEqual(len(ray_entries), 3, f"OrbState==3 must emit 3 trailing ray segments, got {ray_entries}")
        ray_tiles = {e[3] for e in ray_entries}
        self.assertEqual(ray_tiles, {0x8B, 0x9F},
                         f"OrbState==3 must draw 16x16 $8B flare + two 8x8 $9F sparkle glints, got {ray_entries}")
        large_tiles = [e[3] for e in ray_entries if (e[5] & 0x02) != 0]
        small_tiles = [e[3] for e in ray_entries if (e[5] & 0x02) == 0]
        self.assertEqual(large_tiles, [0x8B], f"Trailing -1V segment must be 16x16 $8B, got {ray_entries}")
        self.assertEqual(small_tiles, [0x9F, 0x9F], f"Trailing -2V/-3V glints must be two 8x8 $9F, got {ray_entries}")


if __name__ == "__main__":
    unittest.main()
