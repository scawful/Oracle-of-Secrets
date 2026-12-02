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
MANTA_TINK_TMR = 0x7ED4DF
MANTA_TINK_X = 0x7ED4E0
MANTA_TINK_Y = 0x7ED4E2
MANTA_SHIELD_TGT = 0x7ED4EE

D8FX_GALE_PAL_STATE = 0x7FA1B0
D8FX_GALE_DEATH_TMR = 0x7FA1B1
D8FX_GALE_DEATH_X = 0x7FA1B2
D8FX_GALE_DEATH_Y = 0x7FA1B4
D8FX_POP_SPARK_TMR = 0x7FA1B6
D8FX_HIT_SPARK_TMR = 0x7FA1BB

BOSSFX_ROW3 = 0x7FA000
BOSSFX_BUF = 0x7FA3E2
BOSSFX_PAL_COUNT = 0x7FA3EC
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

        # Flash ON frame: Manta_Flash+1 > 0 and (FrameCtr & 2) != 0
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
    # 2. Every damage & puff-strip event triggers Manta_Flash + impact FX
    # ------------------------------------------------------------------
    def test_every_damage_and_puff_strip_triggers_flash_and_sparks(self) -> None:
        h = self.make()
        self._init_combat(h)

        # (a) Gust Jar puff strip on Mother sets Manta_Flash+0 = 12 & PopSparkTmr = 12 -> emits $9F sparks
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
        self.assertEqual(h.get(MANTA_FLASH + 0), 12, "Gust Jar puff strip must trigger Manta_Flash+0 = 12")
        self.assertGreater(h.get(D8FX_POP_SPARK_TMR), 0, "Gust Jar puff strip must arm radial pop sparks")
        h.put(GUST_JAR_STATE, 0)
        self._tick(h, 1)
        entries = self._assert_region_a_discipline(h, "puff_strip_pop")
        spark_tiles = [e for e in entries if e[3] == 0x9F]
        self.assertGreaterEqual(len(spark_tiles), 2, "Puff pop burst must emit 2 expanding $9F sparks in Region A")

        # (b) Reflected orb puff strip sets Manta_Flash+0 = 14 & HitSparkTmr > 0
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
        self.assertEqual(h.get(MANTA_FLASH + 0), 14, "Reflected orb puff strip must set Manta_Flash+0 = 14")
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
            self._tick(h, 1, frame=f)
            entries = self._assert_region_a_discipline(h, f"stagger_reticle_f{f:02X}")
            corners = [e for e in entries if e[3] == 0x8F]
            self.assertEqual(len(corners), 4, f"Staggered Mother must emit 4 $8F corners at frame {f:#04x}")
            flips = sorted((c[4] & 0xC0) for c in corners)
            self.assertEqual(flips, [0x00, 0x40, 0x80, 0xC0], "4 corners must have TL/TR/BL/BR flips")
            xs = sorted(c[1] for c in corners)
            radii.append((xs[-1] - xs[0]) // 2)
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
        h.put(MANTA_WITHDRAW, 0)
        h.put(MANTA_SHIELD_CHG, 120)
        h.put(MANTA_SHIELD_TGT, 0)
        self._tick(h, 1, frame=0x04)  # ($1A & 8) == 0 yet ring stays STEADY when charged!
        entries = self._assert_region_a_discipline(h, "shield_charged_target")
        self.assertGreaterEqual(len([e for e in entries if e[3] == 0x8D]), 1, "Charged Mirror Shield must show steady $8D ring on target")
        self.assertEqual(len([e for e in entries if e[3] == 0x8F]), 2, "Charged Mirror Shield must show 2 spinning $8F brackets on target")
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


if __name__ == "__main__":
    unittest.main()
