#!/usr/bin/env python3
"""Compiled 65816 (LakeSnes) unit tests for Round-5 Lane 2 (`d8_boss_draw.asm`):
  1. Mother weakspot puff clustering (tight over dorsal eye, outer wings clear) + 60Hz anchor
  2. No boss body palette flash (`Manta_Flash`) while stripping armor puffs (`Puffs > 0`);
     bare stagger & sword hits (`Puffs == 0`) still arm `Manta_Flash`
  3. Wider, plush 4x2 (64x32) Cloud Pad visual & Region-B OAM budget (prio 2, 0 leaks)
  4. Slippery-ice lateral slide (`!D8R5_BankSlide`) & airborne throw-off (`!D8R5_BankThrow`)
     entering ALTTP pit-safe airborne recoil/hop state (`$5D=$02/$4D=$02/$46=$12`),
     preserving Roc's Cape takeoff frames 1-2, and clearing stale flags on pit-fall (`$5B>=2`)
  5. CPU fast-exits & `$1A & 1` frame-splitting preserving 60Hz combat responsiveness
"""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "Tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "Tests"))

import test_twin_cloud_mantas as tcm  # noqa: E402
from test_midframe_nmi_uploads import MidframeDmaHarness  # noqa: E402

# Additional WRAM addresses (shared Round-5 contract + D8 boss state)
MANTA_FLASH = 0x7ED41A
MANTA_STUN_HITS = 0x7ED41E
MANTA_MOTHER_PREV_X = 0x7ED478
MANTA_MOTHER_PREV_Y = 0x7ED47A
MANTA_GALE_PREV_X = 0x7ED47C
MANTA_GALE_PREV_Y = 0x7ED47E
MANTA_MPOS_X = 0x7ED4C6
MANTA_MPOS_Y = 0x7ED4C8
MANTA_GPOS_X = 0x7ED4CA
MANTA_GPOS_Y = 0x7ED4CC

D8R5_BANK_SLIDE = 0x7ED4FD
D8R5_BANK_THROW = 0x7ED4FE
D8R5_RESERVED = 0x7ED4FF

D8FX_POP_SPARK_TMR = 0x7FA1B6
D8FX_HIT_SPARK_TMR = 0x7FA1BB
D8FX_TINK_KIND = 0x7FA1C0
D8FX_BREAK_TMR = 0x7FA1C1
D8FX_BREAK_X = 0x7FA1C2
D8FX_BREAK_Y = 0x7FA1C4
D8FX_BEHIND_CACHE = 0x7FA1C6

LINK_Z = 0x0024
LINK_Z_HI = 0x0025
LINK_RECOIL_Y = 0x0027
LINK_RECOIL_X = 0x0028
LINK_Z_VEL = 0x0029
LINK_JUMP_TMR = 0x0046
LINK_RECOIL_STATE = 0x004D
LINK_FALL_STATE = 0x005B
SFX2 = 0x012E
LINK_BOUNCE_CTR = 0x02C6
LINK_Z_VEL_INIT = 0x02C7
MANTA_FELL_FLAG = 0x7ED4A8


class TestD8BossDrawR5(unittest.TestCase):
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

    def _tick(self, h: MidframeDmaHarness, steps: int = 1, *, frame: int | None = None) -> None:
        for _ in range(steps):
            if frame is not None:
                h.put(tcm.FRAME_CTR, frame & 0xFF)
            else:
                h.put(tcm.FRAME_CTR, (h.get(tcm.FRAME_CTR) + 1) & 0xFF)
            h.call_jsl("Sprite_D8Boss_Long", x=0)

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
        h.put(tcm.MIRROR_SHIELD, 0x03)
        h.call_jsl("Sprite_D8Boss_Prep", x=0)
        h.put(tcm.MANTA_INTRO_STEP, 5)
        h.put(tcm.SPR_ACTION + 0, 2)  # !MACT_Combat
        h.put(tcm.MANTA_ECL_COOL, 250)
        h.put(tcm.MANTA_BOLT_COOL, 250)
        h.put(tcm.MANTA_VORTEX_COOL, 250)
        h.put(tcm.MANTA_TIMER + 0, 250)
        h.put(tcm.MANTA_TIMER + 1, 250)
        self._put16(h, tcm.LINK_X, 0x0C78)
        self._put16(h, tcm.LINK_Y, 0x1284)
        self._tick(h, 1)

    def _pin_manta(self, h: MidframeDmaHarness, idx: int, x: int, y: int) -> None:
        if idx == 0:
            self._put16(h, tcm.MANTA_X + 0, x)
            self._put16(h, tcm.MANTA_Y + 0, y)
            self._put16(h, MANTA_MPOS_X, x)
            self._put16(h, MANTA_MPOS_Y, y)
            self._put16(h, MANTA_MOTHER_PREV_X, x)
            self._put16(h, MANTA_MOTHER_PREV_Y, y)
        else:
            self._put16(h, tcm.MANTA_X + 2, x)
            self._put16(h, tcm.MANTA_Y + 2, y)
            self._put16(h, MANTA_GPOS_X, x)
            self._put16(h, MANTA_GPOS_Y, y)
            self._put16(h, MANTA_GALE_PREV_X, x)
            self._put16(h, MANTA_GALE_PREV_Y, y)

    def _read_oam(self, h: MidframeDmaHarness, base: int, ext_base: int, count: int) -> list[tuple[int, int, int, int, int, int]]:
        out = []
        for slot in range(count):
            y = h.get(base + slot * 4 + 1)
            if y != 0xF0:
                out.append((
                    slot,
                    h.get(base + slot * 4 + 0),
                    y,
                    h.get(base + slot * 4 + 2),
                    h.get(base + slot * 4 + 3),
                    h.get(ext_base + slot),
                ))
        return out

    # ------------------------------------------------------------------
    # 1. Init clears Round-5 shared WRAM ($7ED4FD..$7ED4FF)
    # ------------------------------------------------------------------
    def test_init_clears_round5_bank_wram(self) -> None:
        h = self.make()
        h.put(D8R5_BANK_SLIDE, 0x9E)
        h.put(D8R5_BANK_THROW, 0x92)
        h.put(D8R5_RESERVED, 0xFF)
        h.put(tcm.ROOM_LO, 0x96)
        h.put(tcm.ROOM_HI, 0x00)
        h.put(tcm.SPR_XH + 0, 0x0D)
        h.put(tcm.SPR_YH + 0, 0x13)
        h.call_jsl("Sprite_D8Boss_Prep", x=0)
        self.assertEqual(h.get(D8R5_BANK_SLIDE), 0, "Manta_InitArenaAndTwins must clear !D8R5_BankSlide ($7ED4FD)")
        self.assertEqual(h.get(D8R5_BANK_THROW), 0, "Manta_InitArenaAndTwins must clear !D8R5_BankThrow ($7ED4FE)")
        self.assertEqual(h.get(D8R5_RESERVED), 0, "Manta_InitArenaAndTwins must clear $7ED4FF")

    # ------------------------------------------------------------------
    # 2. Mother puffs cluster tightly over dorsal eye; Gale puffs compact; 0 lag
    # ------------------------------------------------------------------
    def test_mother_puffs_cluster_tightly_over_dorsal_eye_leaving_wings_clear(self) -> None:
        h = self.make()
        self._init_combat(h)
        h.put(tcm.MANTA_PUFF_MASK + 0, 0x07)
        h.put(tcm.MANTA_PUFF_MASK + 1, 0x07)
        for i in range(6):
            h.put(tcm.MANTA_PUFF_MODE + i, 0)

        mother_rel_positions = [set() for _ in range(3)]
        max_mother_dist = 0.0
        max_gale_dist = 0.0

        for step in range(48):
            h.put(tcm.MANTA_ECL_COOL, 250)
            h.put(tcm.MANTA_TIMER + 0, 250)
            h.put(tcm.MANTA_TIMER + 1, 250)
            self._tick(h, 1)

            mx0 = self._get16(h, tcm.MANTA_X + 0)
            my0 = self._get16(h, tcm.MANTA_Y + 0)
            mx1 = self._get16(h, tcm.MANTA_X + 2)
            my1 = self._get16(h, tcm.MANTA_Y + 2)

            for p in range(3):
                px = self._get16(h, tcm.MANTA_PUFF_X + p * 2)
                py = self._get16(h, tcm.MANTA_PUFF_Y + p * 2)
                dx = px - mx0
                dy = py - (my0 - 22)
                dist = math.hypot(dx, dy)
                max_mother_dist = max(max_mother_dist, dist)
                mother_rel_positions[p].add((dx, dy))
                self.assertLessEqual(
                    dist, 12.5,
                    f"step {step} Mother puff {p} drifted too far from front face (my0-22): dx={dx}, dy={dy} (dist={dist:.2f})",
                )
                self.assertLessEqual(
                    abs(dx), 12,
                    f"Mother puff {p} dx={dx} must stay over front face, leaving outer wings & mid-back clear",
                )
                self.assertLessEqual(
                    py, my0 - 15,
                    f"Mother puff {p} y={py:#x} must stay forward of open mid-back (my0={my0:#x})",
                )

            for p in range(3, 6):
                px = self._get16(h, tcm.MANTA_PUFF_X + p * 2)
                py = self._get16(h, tcm.MANTA_PUFF_Y + p * 2)
                dx = px - mx1
                dy = py - (my1 - 10)
                dist = math.hypot(dx, dy)
                max_gale_dist = max(max_gale_dist, dist)
                self.assertLessEqual(
                    dist, 10.5,
                    f"step {step} Gale puff {p} too wide from head (my1-10): dx={dx}, dy={dy} (dist={dist:.2f})",
                )

        self.assertGreaterEqual(max_mother_dist, 8.0, "Mother face puffs should form a visible ~9-12px canopy over front eyes")
        self.assertLessEqual(max_mother_dist, 12.5)
        for p in range(3):
            self.assertGreaterEqual(
                len(mother_rel_positions[p]), 4,
                f"Mother puff {p} must exhibit subtle breathing bob across phases, saw {mother_rel_positions[p]}",
            )

        # Verify 60 Hz zero-lag anchoring on both even & odd frames as Mother moves rapidly
        for f, mx, my in ((0x02, 0x0C60, 0x1270), (0x03, 0x0CA4, 0x1298)):
            self._pin_manta(h, 0, mx, my)
            h.put(tcm.MANTA_MPAT, 0)
            h.put(tcm.FRAME_CTR, f - 1)
            self._tick(h, 1, frame=f)
            actual_mx = self._get16(h, tcm.MANTA_X + 0)
            actual_my = self._get16(h, tcm.MANTA_Y + 0)
            for p in range(3):
                dx = self._get16(h, tcm.MANTA_PUFF_X + p * 2) - actual_mx
                dy = self._get16(h, tcm.MANTA_PUFF_Y + p * 2) - (actual_my - 22)
                self.assertLessEqual(math.hypot(dx, dy), 12.5, f"frame {f}: puff {p} lagged behind moving Mother")

    # ------------------------------------------------------------------
    # 3. No Manta_Flash while stripping armor puffs (Puffs > 0); bare hits DO flash
    # ------------------------------------------------------------------
    def test_no_body_flash_while_armored_puff_strip_only_flashes_when_bare(self) -> None:
        h = self.make()
        self._init_combat(h)

        # (a) Gust Jar stripping Mother puff 0 ($07 -> $06): pop spark + SFX, NO Manta_Flash!
        h.put(MANTA_FLASH + 0, 0)
        h.put(tcm.MANTA_PUFF_MASK + 0, 0x07)
        h.put(tcm.MANTA_PUFF_MODE + 0, 1)
        h.put(D8FX_POP_SPARK_TMR, 0)
        h.put(SFX2, 0)
        lx, ly = self._get16(h, tcm.LINK_X), self._get16(h, tcm.LINK_Y)
        self._put16(h, tcm.MANTA_PUFF_X + 0, lx + 8)
        self._put16(h, tcm.MANTA_PUFF_Y + 0, ly + 12)
        h.put(tcm.GUST_JAR_STATE, 1)
        h.put(tcm.GUST_JAR_DIR, 0)
        self._tick(h, 1)
        self.assertEqual(h.get(tcm.MANTA_PUFF_MASK + 0), 0x06, "Gust Jar must strip puff 0")
        self.assertEqual(h.get(MANTA_FLASH + 0), 0, "Gust Jar puff strip must NOT arm Manta_Flash+0")
        self.assertGreater(h.get(D8FX_POP_SPARK_TMR), 0, "Gust Jar puff strip must keep pop spark FX")
        self.assertEqual(h.get(SFX2), 0x1F, "Gust Jar puff strip must keep pop SFX")

        # Stripping final puff via Gust Jar ($01 -> $00) fires Shield-Break payoff (chime $22, BreakTmr=16, quake=$0A)
        # while STILL keeping Manta_Flash == 0 (no body flash!)
        h.put(tcm.MANTA_PUFF_MASK + 0, 0x01)
        h.put(tcm.MANTA_PUFF_MODE + 0, 1)
        h.put(D8FX_BREAK_TMR, 0)
        h.put(tcm.BOSSKIT_QUAKE, 0)
        h.put(SFX2, 0)
        self._put16(h, tcm.MANTA_PUFF_X + 0, lx + 8)
        self._put16(h, tcm.MANTA_PUFF_Y + 0, ly + 12)
        self._tick(h, 1)
        self.assertEqual(h.get(tcm.MANTA_PUFF_MASK + 0), 0x00)
        self.assertEqual(h.get(MANTA_FLASH + 0), 0, "Gust Jar final puff strip must NOT flash body palette")
        self.assertEqual(h.get(SFX2), 0x22, "Final puff strip must trigger Shield-Break chime ($22)")
        self.assertEqual(h.get(D8FX_BREAK_TMR), 15, "Final puff strip must arm D8Fx_BreakTmr = 16 (ticks -> 15 at end of combat frame)")
        self.assertEqual(h.get(tcm.BOSSKIT_QUAKE), 0x0A, "Final puff strip must trigger quake = $0A")
        h.put(tcm.GUST_JAR_STATE, 0)

        # (b) Reflected orb stripping armor puff while Puffs > 0 ($03 -> $02, and Gale $01 -> $00): NO Manta_Flash!
        # Non-final ($03 -> $02) keeps SFX2=$05; final ($01 -> $00) triggers Shield-Break payoff ($22, BreakTmr=16 -> 15).
        self._pin_manta(h, 0, 0x0C50, 0x1248)
        self._pin_manta(h, 1, 0x0CB8, 0x1288)
        for idx, start_mask, expect_mask, expect_sfx, expect_break in (
            (0, 0x03, 0x02, 0x05, 0),
            (1, 0x01, 0x00, 0x22, 15),
        ):
            with self.subTest(reflect_armored_manta=idx):
                self._pin_manta(h, 0, 0x0C50, 0x1248)
                self._pin_manta(h, 1, 0x0CB8, 0x1288)
                h.put(MANTA_FLASH + idx, 0)
                h.put(tcm.MANTA_PUFF_MASK + idx, start_mask)
                h.put(tcm.MANTA_WITHDRAW, 0)
                h.put(D8FX_HIT_SPARK_TMR, 0)
                h.put(D8FX_BREAK_TMR, 0)
                h.put(tcm.BOSSKIT_QUAKE, 0)
                h.put(SFX2, 0)
                mx = self._get16(h, tcm.MANTA_X + idx * 2)
                my = self._get16(h, tcm.MANTA_Y + idx * 2)
                h.put(tcm.MANTA_ORB_STATE + 0, 2)  # reflected
                h.put(tcm.MANTA_ORB_OWNER + 0, idx)
                self._put16(h, tcm.MANTA_ORB_X + 0, mx)
                self._put16(h, tcm.MANTA_ORB_Y + 0, my)
                h.put(tcm.MANTA_ORB_VX + 0, 0)
                h.put(tcm.MANTA_ORB_VY + 0, 0)
                self._tick(h, 1)
                self.assertEqual(h.get(tcm.MANTA_PUFF_MASK + idx), expect_mask)
                self.assertEqual(h.get(MANTA_FLASH + idx), 0, f"Armored reflected orb on manta {idx} must NOT arm Manta_Flash")
                self.assertGreater(h.get(D8FX_HIT_SPARK_TMR), 0, "Armored reflected orb must keep impact spark")
                self.assertEqual(h.get(SFX2), expect_sfx)
                self.assertEqual(h.get(D8FX_BREAK_TMR), expect_break)
                if expect_break:
                    self.assertEqual(h.get(tcm.BOSSKIT_QUAKE), 0x0A)

        # (c) Bare boss (Puffs == 0): reflected orb staggers AND DOES arm Manta_Flash == 20!
        h.put(MANTA_FLASH + 0, 0)
        h.put(tcm.MANTA_PUFF_MASK + 0, 0x00)
        h.put(tcm.MANTA_STATE + 0, 0)
        mx0 = self._get16(h, tcm.MANTA_X + 0)
        my0 = self._get16(h, tcm.MANTA_Y + 0)
        h.put(tcm.MANTA_ORB_STATE + 0, 2)
        h.put(tcm.MANTA_ORB_OWNER + 0, 0)
        self._put16(h, tcm.MANTA_ORB_X + 0, mx0)
        self._put16(h, tcm.MANTA_ORB_Y + 0, my0)
        h.put(tcm.MANTA_ORB_VX + 0, 0)
        h.put(tcm.MANTA_ORB_VY + 0, 0)
        self._tick(h, 1)
        self.assertEqual(h.get(tcm.MANTA_STATE + 0), 2, "Bare Mother hit by reflected orb must stagger")
        self.assertEqual(h.get(MANTA_FLASH + 0), 20, "Stagger hit with Puffs == 0 MUST arm Manta_Flash = 20")

        # (d) Sword slash on bare staggered Mother/Gale DOES arm Manta_Flash == 22!
        for idx in (0, 1):
            with self.subTest(sword_bare_manta=idx):
                h.put(tcm.MANTA_HP + idx, 4)
                h.put(tcm.MANTA_PUFF_MASK + idx, 0)
                h.put(tcm.MANTA_STATE + idx, 2)
                h.put(MANTA_FLASH + idx, 0)
                mx = self._get16(h, tcm.MANTA_X + idx * 2)
                my = self._get16(h, tcm.MANTA_Y + idx * 2)
                self._put16(h, tcm.LINK_X, mx - 8)
                self._put16(h, tcm.LINK_Y, my + 8)
                h.put(tcm.LINK_FACING, 0)
                h.put(tcm.LINK_SWORD_TMR, 2)
                self._tick(h, 1)
                h.put(tcm.LINK_SWORD_TMR, 0)
                self.assertEqual(h.get(tcm.MANTA_HP + idx), 3)
                self.assertEqual(h.get(MANTA_FLASH + idx), 22, f"Sword slash on bare manta {idx} MUST arm Manta_Flash = 22")

    # ------------------------------------------------------------------
    # 4. Plush 4x2 (64x32) Cloud Pad visual & Region-B OAM discipline
    # ------------------------------------------------------------------
    def test_plush_wider_cloud_pad_visual_and_region_b_oam_discipline(self) -> None:
        h = self.make()
        self._init_combat(h)

        # Put Link standing on Cloud Pad so Manta_DrawCarrierBehindLink renders Cloud Pad in Region B ($09D0..)
        # Keep puffs off Link so Region B shows the 8 Cloud Pad tiles cleanly without overlap overwrite.
        h.put(tcm.MANTA_PUFF_MASK + 0, 0x00)
        h.put(tcm.MANTA_PUFF_MASK + 1, 0x00)
        pad_x, pad_y = 0x0C80, 0x12A6
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, pad_x)
        self._put16(h, tcm.MANTA_CLOUD_PAD_Y, pad_y)
        self._put16(h, tcm.LINK_X, pad_x - 8)
        self._put16(h, tcm.LINK_Y, pad_y - 20)
        h.put(tcm.MANTA_RIDE_STATE, 3)

        # Clear Region-B buffer ($09D0..$09FF) and Region-A buffer ($0800..$087F) before draw
        h.ram[0x09D0:0x0A00] = b"\xF0" * 0x30
        h.ram[0x0800:0x0880] = b"\xF0" * 0x80

        # Call Sprite_D8Boss_Draw directly via a single combat frame (stall pad via EclTmr)
        h.put(tcm.MANTA_ECL_TMR, 30)
        self._tick(h, 1)
        self.assertEqual(h.get(tcm.MANTA_RIDE_STATE), 3)

        # Note: in test harness, $0DBA84 always points $90=$09D0 (it doesn't bump a cursor), so
        # Manta_DrawPuffsBehindLink's 4-slot hide ($09D0..$09DF) overlays slots 0..3 after the pad
        # unless we invoke Manta_DrawCloudPad directly OR inspect with a real cursor-bumping Region-B stub!
        # Verify BOTH: (1) direct Region-B bump allocator proving exact 8+4=12 slot discipline,
        # and (2) full Sprite_D8Boss_Draw Region-A fallback when riding Mother.
        rb_calls = []

        def region_b_alloc(harness: MidframeDmaHarness) -> None:
            nbytes = harness.cpu.a & 0xFF
            offset = sum(rb_calls)
            rb_calls.append(nbytes)
            ptr = 0x09D0 + offset
            ext = 0x0A74 + (offset >> 2)
            harness.put(0x0090, ptr & 0xFF)
            harness.put(0x0091, (ptr >> 8) & 0xFF)
            harness.put(0x0092, ext & 0xFF)
            harness.put(0x0093, (ext >> 8) & 0xFF)
            # Simulate RTL
            lo = harness.ram[harness.cpu.sp + 1]
            hi = harness.ram[harness.cpu.sp + 2]
            bk = harness.ram[harness.cpu.sp + 3]
            harness.cpu.sp = (harness.cpu.sp + 3) & 0xFFFF
            addr = ((hi << 8) | lo) + 1
            harness.cpu.pc = addr & 0xFFFF
            harness.cpu.k = bk

        h.stubs[0x0DBA84] = region_b_alloc
        h.stubs[0x8DBA84] = region_b_alloc
        h.ram[0x09D0:0x0A00] = b"\xF0" * 0x30
        h.ram[0x0A74:0x0A80] = b"\x00" * 12
        self._tick(h, 1)

        # Region B allocates $20 (8 pad slots) only when 0 puffs overlap Link (skips puff $0DBA84 call).
        self.assertEqual(rb_calls, [0x20], f"Expected Region B allocations [$20], got {[hex(b) for b in rb_calls]}")
        rb_entries = self._read_oam(h, 0x09D0, 0x0A74, 12)
        self.assertEqual(len(rb_entries), 8, f"Plush Cloud Pad must emit 8 tiles (4x2), got {len(rb_entries)}")

        xs = sorted(set(e[1] for e in rb_entries))
        ys = sorted(set(e[2] for e in rb_entries))
        # Pad screen center is (0x80, 0xA6): 4 columns at X-32, X-16, X+0, X+16 -> 64 px visual span!
        self.assertEqual(xs, [0x80 - 32, 0x80 - 16, 0x80, 0x80 + 16], f"Expected 4-col 64px span, got {xs}")
        self.assertEqual(ys, [0xA6 - 14, 0xA6 + 2], f"Expected 2 rows at Y-14 & Y+2, got {ys}")
        visual_span = (max(xs) + 16) - min(xs)
        self.assertEqual(visual_span, 64, "Cloud Pad visual span must be 64 px (matching !Pad_HalfW ~28-30)")

        top_row = sorted([e for e in rb_entries if e[2] == 0xA6 - 14], key=lambda e: e[1])
        bot_row = sorted([e for e in rb_entries if e[2] == 0xA6 + 2], key=lambda e: e[1])
        self.assertEqual([e[3] for e in top_row], [0xC0, 0xC2, 0xC2, 0xC0], "Top row must be SancTL/TC/TC/TL")
        self.assertEqual([e[4] for e in top_row], [0x27, 0x27, 0x67, 0x67], "Top row must use symmetric prio-2 $27/$67")
        self.assertEqual([e[3] for e in bot_row], [0xC4, 0xC6, 0xC6, 0xC4], "Bottom row must be SancBL/BC/BC/BL")
        self.assertEqual([e[4] for e in bot_row], [0x27, 0x27, 0x67, 0x67], "Bottom row must use symmetric prio-2 $27/$67")
        for slot, x, y, tile, attr, hi in rb_entries:
            self.assertEqual((attr >> 4) & 3, 2, f"Cloud Pad tile ${tile:02X} must have OBJ prio 2")
            self.assertEqual(hi, 0x02, f"Cloud Pad tile ${tile:02X} must be 16x16 with clean hi bits")

        # Remaining 4 Region-B slots (8..11) must stay hidden ($F0), 0 leaks!
        for slot in range(8, 12):
            self.assertEqual(h.get(0x09D0 + slot * 4 + 1), 0xF0, f"Unused Region-B slot {slot} must be hidden $F0")

        # When 1 pulled puff overlaps Link on Cloud Pad, Region B allocates exact [$20, $04] <= $30!
        h.put(tcm.MANTA_STATE + 0, 0)
        h.put(tcm.MANTA_PUFF_MASK + 0, 0x01)
        h.put(tcm.MANTA_PUFF_MODE + 0, 1)
        self._put16(h, tcm.MANTA_PUFF_X + 0, 0x0C80)
        self._put16(h, tcm.MANTA_PUFF_Y + 0, 0x129E)
        rb_calls.clear()
        h.ram[0x09D0:0x0A00] = b"\xF0" * 0x30
        h.ram[0x0A74:0x0A80] = b"\x00" * 12
        self._tick(h, 1, frame=0x04)
        self.assertEqual(rb_calls, [0x20, 0x04], f"Expected [$20, $04] with 1 overlapping puff, got {[hex(b) for b in rb_calls]}")
        self.assertLessEqual(sum(rb_calls), 0x30)
        rb_with_puff = self._read_oam(h, 0x09D0, 0x0A74, 12)
        self.assertEqual([e[3] for e in rb_with_puff[8:]], [0xA4], f"Slot 8 must hold overlapping $A4 puff: {rb_with_puff}")
        for slot in range(9, 12):
            self.assertEqual(h.get(0x09D0 + slot * 4 + 1), 0xF0, f"Unused Region-B slot {slot} must stay $F0")
        h.put(tcm.MANTA_PUFF_MASK + 0, 0)
        h.put(tcm.MANTA_PUFF_MODE + 0, 0)

        # Region-A fallback (riding Mother, BehindId == 1): pad emits 8 prio-2 tiles cleanly in Region A
        h.stubs.pop(0x0DBA84, None)
        h.stubs.pop(0x8DBA84, None)
        self._pin_manta(h, 0, 0x0C80, 0x1270)
        self._put16(h, tcm.LINK_X, 0x0C78)
        self._put16(h, tcm.LINK_Y, 0x1264)
        h.put(tcm.MANTA_RIDE_STATE, 1)
        self._tick(h, 1)
        ra_entries = self._read_oam(h, 0x0800, 0x0A00, 32)
        ra_pad = [e for e in ra_entries if e[3] in (0xC0, 0xC2, 0xC4, 0xC6)]
        self.assertEqual(len(ra_pad), 8, "Region-A Cloud Pad fallback must also emit all 8 plush tiles")
        for e in ra_pad:
            self.assertEqual((e[4] >> 4) & 3, 2, "Region-A Cloud Pad must keep OBJ prio 2")

    # ------------------------------------------------------------------
    # 5. Slippery-ice lateral slide on Gale & Mother (bit-6 carrier isolated)
    # ------------------------------------------------------------------
    def test_slippery_bank_slide_on_gale_and_mother_without_locking_controls(self) -> None:
        h = self.make()
        self._init_combat(h)
        h.put(tcm.MANTA_PUFF_MASK + 0, 0)
        h.put(tcm.MANTA_PUFF_MASK + 1, 0)
        # Keep Cloud Pad away from test spots so it never intercepts footing
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, 0x0C28)
        self._put16(h, tcm.MANTA_CLOUD_PAD_Y, 0x12BC)
        h.put(tcm.MANTA_ECL_TMR, 20)  # stalls Cloud Pad + holds carrier steady

        # (a) Riding Gale (RideState==2): bit6=0, bit7=0 -> slides Right (+1 px/f)
        #     bit6=0, bit7=1 -> slides Left (-1 px/f); bit6=1 (Mother flag) -> NO slide on Gale!
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, 0x0CE8)  # Cloud Pad to the Right of Gale (matches bit7=0)
        self._pin_manta(h, 0, 0x0C50, 0x1230)  # Mother away
        self._pin_manta(h, 1, 0x0CA0, 0x1278)  # Gale centered at ($0CA0, $1278)
        self._put16(h, tcm.LINK_X, 0x0C98)
        self._put16(h, tcm.LINK_Y, 0x126C)
        h.put(LINK_Z, 0)
        h.put(LINK_FALL_STATE, 0)
        h.put(tcm.MANTA_RIDE_STATE, 2)
        h.put(D8R5_BANK_THROW, 0)
        h.put(D8R5_BANK_SLIDE, 0x1E)  # 30f, bit6=0 (Gale), bit7=0 (Right/+X)
        start_x = self._get16(h, tcm.LINK_X)
        for _ in range(6):
            self._pin_manta(h, 1, 0x0CA0, 0x1278)
            h.put(tcm.MANTA_ECL_TMR, 20)
            self._tick(h, 1)
            self.assertEqual(h.get(tcm.MANTA_RIDE_STATE), 2)
            self.assertEqual(h.get(LINK_JUMP_TMR), 0, "Slippery slide must NOT lock $46 / Roc's Cape")
            self.assertEqual(h.get(LINK_RECOIL_STATE), 0, "Slippery slide must NOT lock $4D controls")
            self.assertEqual(h.get(tcm.LINK_STATE), 0, "Slippery slide must NOT lock $5D Link state")
        self.assertEqual(self._get16(h, tcm.LINK_X) - start_x, 6, "Gale BankSlide bit7=0 must slide Link +1 px/f Right")

        # Flip bit 7 -> Left (-1 px/f) with Cloud Pad on the Left (matches dynamic Manta_PadDirBit7)
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, 0x0C28)
        h.put(D8R5_BANK_SLIDE, 0x9E)  # 30f, bit6=0 (Gale), bit7=1 (Left/-X)
        mid_x = self._get16(h, tcm.LINK_X)
        for _ in range(6):
            self._pin_manta(h, 1, 0x0CA0, 0x1278)
            h.put(tcm.MANTA_ECL_TMR, 20)
            self._tick(h, 1)
        self.assertEqual(self._get16(h, tcm.LINK_X) - mid_x, -6, "Gale BankSlide bit7=1 must slide Link -1 px/f Left")

        # Mother bit6=1 flag MUST NOT slide a Gale rider, and countdown==0 ($80) MUST NOT slide!
        for flag in (0x5C, 0xDC, 0x80, 0x00):
            h.put(D8R5_BANK_SLIDE, flag)
            x0 = self._get16(h, tcm.LINK_X)
            self._pin_manta(h, 1, 0x0CA0, 0x1278)
            h.put(tcm.MANTA_ECL_TMR, 20)
            self._tick(h, 1)
            self.assertEqual(self._get16(h, tcm.LINK_X), x0, f"Gale rider must not slide for BankSlide=${flag:02X}")

        # (b) Riding Mother (RideState==1): bit6=1 slides Mother rider; bit6=0 does NOT!
        self._pin_manta(h, 0, 0x0C80, 0x1288)
        self._pin_manta(h, 1, 0x0CE0, 0x1230)
        self._put16(h, tcm.LINK_X, 0x0C78)
        self._put16(h, tcm.LINK_Y, 0x127C)
        h.put(tcm.MANTA_RIDE_STATE, 1)

        h.put(D8R5_BANK_SLIDE, 0x1E)  # Gale flag -> ignored on Mother
        x0 = self._get16(h, tcm.LINK_X)
        self._pin_manta(h, 0, 0x0C80, 0x1288)
        h.put(tcm.MANTA_ECL_TMR, 20)
        self._tick(h, 1)
        self.assertEqual(h.get(tcm.MANTA_RIDE_STATE), 1)
        self.assertEqual(self._get16(h, tcm.LINK_X), x0, "Mother rider must ignore Gale bit6=0 BankSlide")

        # Solo Aggro active (Phase2=1, Gale HP=0, StanceTmr paused by EclTmr) so Mother surge BankSlide stays active
        h.put(tcm.MANTA_PHASE2, 1)
        h.put(tcm.MANTA_HP + 1, 0)
        h.put(D8R5_BANK_SLIDE, 0x5C)  # Mother HIGH surge Right (+X)
        for _ in range(5):
            self._pin_manta(h, 0, 0x0C80, 0x1288)
            h.put(tcm.MANTA_ECL_TMR, 20)
            self._tick(h, 1)
        self.assertEqual(self._get16(h, tcm.LINK_X) - x0, 5, "Mother BankSlide bit6=1,bit7=0 must slide +1 px/f Right")

        h.put(D8R5_BANK_SLIDE, 0xDC)  # Mother HIGH surge Left (-X)
        x1 = self._get16(h, tcm.LINK_X)
        for _ in range(5):
            self._pin_manta(h, 0, 0x0C80, 0x1288)
            h.put(tcm.MANTA_ECL_TMR, 20)
            self._tick(h, 1)
        self.assertEqual(self._get16(h, tcm.LINK_X) - x1, -5, "Mother BankSlide bit6=1,bit7=1 must slide -1 px/f Left")

    # ------------------------------------------------------------------
    # 6. Throw-off detaches Link, clears AirFrom, launches airborne toward Cloud Pad
    # ------------------------------------------------------------------
    def test_bank_throw_detaches_and_launches_airborne_toward_cloud_pad(self) -> None:
        h = self.make()
        self._init_combat(h)
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, 0x0C28)
        self._put16(h, tcm.MANTA_CLOUD_PAD_Y, 0x12BC)

        # (a) Throw Right (+X, bit7=0): $12 = 18f grace
        self._pin_manta(h, 1, 0x0C80, 0x1278)
        self._put16(h, tcm.LINK_X, 0x0C78)
        self._put16(h, tcm.LINK_Y, 0x126C)
        h.put(LINK_Z, 0x00)
        h.put(LINK_Z_VEL, 0x00)
        h.put(LINK_RECOIL_X, 0x00)
        h.put(LINK_JUMP_TMR, 0x00)
        h.put(LINK_RECOIL_STATE, 0x00)
        h.put(tcm.LINK_STATE, 0x00)
        h.put(LINK_BOUNCE_CTR, 0x00)
        h.put(LINK_Z_VEL_INIT, 0x00)
        h.put(LINK_FALL_STATE, 0x00)
        h.put(tcm.MANTA_RIDE_STATE, 2)
        h.put(tcm.MANTA_AIR_FROM, 2)
        h.put(D8R5_BANK_SLIDE, 0x01)
        h.put(D8R5_BANK_THROW, 0x12)  # Right (+X), 18f grace
        h.put(SFX2, 0x00)

        x0 = self._get16(h, tcm.LINK_X)
        self._tick(h, 1, frame=0x0F)
        self.assertEqual(h.get(tcm.MANTA_RIDE_STATE), 0, "BankThrow must detach Manta_RideState = 0")
        self.assertEqual(h.get(tcm.MANTA_AIR_FROM), 0, "BankThrow must clear Manta_AirFrom = 0 so Gale cannot drag Link back")
        self.assertEqual(h.get(D8R5_BANK_SLIDE), 0, "BankThrow must clear warning BankSlide")
        self.assertEqual(h.get(D8R5_BANK_THROW), 0x11, "BankThrow grace byte must stay active (18->17 after same-tick GaleFlipTick decrement)")
        self.assertEqual(h.get(tcm.LINK_STATE), 0x02, "BankThrow must enter LinkState_Recoil ($5D = $02) so bank_07 does not wipe $24/$29")
        self.assertEqual(h.get(LINK_RECOIL_STATE), 0x02, "BankThrow must enter airborne hop substate ($4D = $02)")
        self.assertEqual(h.get(LINK_JUMP_TMR), 0x12, "BankThrow must set $46 = $12 (<= $20 for full $28 vel)")
        self.assertEqual(h.get(LINK_Z_VEL), 0x12, "BankThrow must give upward Z velocity arc ($29 = $12)")
        self.assertEqual(h.get(LINK_Z_VEL_INIT), 0x12, "BankThrow must mirror Z vel to $02C7 = $12")
        self.assertEqual(h.get(LINK_BOUNCE_CTR), 0x03, "BankThrow must set $02C6 = $03 to suppress triple mini-bounces")
        self.assertEqual(h.get(LINK_Z), 0x08, "BankThrow must pop Link airborne ($24 = $08)")
        self.assertEqual(h.get(LINK_Z_HI), 0x00)
        self.assertEqual(h.get(LINK_RECOIL_Y), 0x00)
        self.assertEqual(h.get(LINK_RECOIL_X), 0x18, "BankThrow Right must set +X impulse ($28 = $18)")
        self.assertEqual(h.get(SFX2), 0x20, "BankThrow must trigger leap/toss SFX2.$20")
        self.assertEqual(self._get16(h, tcm.LINK_X), x0 + 4, "BankThrow Right must immediately kick Link +4 px")

        # Subsequent airborne grace frames drift 0.5 px/f ($1A & 1 == 0) Right with ZERO Gale drag even if Gale darts Left!
        x_after_launch = self._get16(h, tcm.LINK_X)
        for f in (0x10, 0x11, 0x12, 0x13):
            self._put16(h, tcm.MANTA_X + 2, self._get16(h, tcm.MANTA_X + 2) - 6)
            self._tick(h, 1, frame=f)
            self.assertEqual(h.get(tcm.MANTA_AIR_FROM), 0)
        self.assertEqual(self._get16(h, tcm.LINK_X), x_after_launch + 2, "Airborne BankThrow grace must drift 0.5 px/f Right (+2 over 4f)")

        # (b) Throw Left (-X, bit7=1) from vanilla grounded $24 == $FF: $92 = Left, 18f grace
        self._pin_manta(h, 1, 0x0C90, 0x1278)
        self._put16(h, tcm.LINK_X, 0x0C88)
        self._put16(h, tcm.LINK_Y, 0x126C)
        h.put(LINK_Z, 0xFF)  # vanilla grounded Z = -1
        h.put(LINK_JUMP_TMR, 0x00)
        h.put(LINK_RECOIL_STATE, 0x00)
        h.put(tcm.LINK_STATE, 0x00)
        h.put(LINK_BOUNCE_CTR, 0x00)
        h.put(LINK_Z_VEL_INIT, 0x00)
        h.put(tcm.MANTA_RIDE_STATE, 2)
        h.put(tcm.MANTA_AIR_FROM, 2)
        h.put(D8R5_BANK_THROW, 0x92)  # Left (-X), 18f grace
        h.put(SFX2, 0x00)
        x_left0 = self._get16(h, tcm.LINK_X)
        self._tick(h, 1, frame=0x1F)
        self.assertEqual(h.get(tcm.MANTA_RIDE_STATE), 0)
        self.assertEqual(h.get(tcm.MANTA_AIR_FROM), 0)
        self.assertEqual(h.get(tcm.LINK_STATE), 0x02)
        self.assertEqual(h.get(LINK_RECOIL_STATE), 0x02)
        self.assertEqual(h.get(LINK_JUMP_TMR), 0x12)
        self.assertEqual(h.get(LINK_Z_VEL_INIT), 0x12)
        self.assertEqual(h.get(LINK_BOUNCE_CTR), 0x03)
        self.assertEqual(h.get(LINK_Z), 0x08)
        self.assertEqual(h.get(LINK_RECOIL_X), 0xE8, "BankThrow Left must set -X impulse ($28 = $E8)")
        self.assertEqual(self._get16(h, tcm.LINK_X), x_left0 - 4, "BankThrow Left must immediately kick Link -4 px")
        for f in (0x20, 0x21, 0x22, 0x23):
            self._tick(h, 1, frame=f)
        self.assertEqual(self._get16(h, tcm.LINK_X), x_left0 - 6, "Airborne BankThrow Left grace must drift -0.5 px/f (-2 over 4f)")

        # (c) Safety guards: Cloud Pad rider (RideState==3), already-jumping Link ($24 >= 6),
        #     and Roc's Cape takeoff frames 1-2 ($24 < 6 with $4D!=0 or $5D==$02) are NOT thrown/stomped!
        pad_x, pad_y = 0x0C50, 0x12A6
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, pad_x)
        self._put16(h, tcm.MANTA_CLOUD_PAD_Y, pad_y)
        self._put16(h, tcm.LINK_X, pad_x - 8)
        self._put16(h, tcm.LINK_Y, pad_y - 20)
        h.put(LINK_Z, 0x00)
        h.put(tcm.LINK_STATE, 0x00)
        h.put(LINK_RECOIL_STATE, 0x00)
        h.put(LINK_JUMP_TMR, 0x00)
        h.put(tcm.MANTA_RIDE_STATE, 3)
        h.put(tcm.MANTA_ECL_TMR, 20)  # stall pad
        h.put(D8R5_BANK_THROW, 0x12)
        self._tick(h, 1)
        self.assertEqual(h.get(tcm.MANTA_RIDE_STATE), 3, "BankThrow must NEVER throw Link off the Cloud Pad")
        self.assertEqual(h.get(LINK_Z), 0x00)
        self.assertEqual(h.get(tcm.LINK_STATE), 0x00)

        # Already mid-Cape jump ($24 == $10) while RideState was 2 on previous frame: do NOT clobber $24/$29
        self._put16(h, tcm.LINK_X, 0x0C80)
        self._put16(h, tcm.LINK_Y, 0x1270)
        h.put(LINK_Z, 0x10)
        h.put(LINK_Z_VEL, 0x04)
        h.put(tcm.LINK_STATE, 0x00)
        h.put(LINK_RECOIL_STATE, 0x00)
        h.put(LINK_JUMP_TMR, 0x00)
        h.put(tcm.MANTA_RIDE_STATE, 2)
        h.put(D8R5_BANK_THROW, 0x12)
        self._tick(h, 1)
        self.assertEqual(h.get(LINK_Z), 0x10, "Already-airborne Cape jump must not be stomped by BankThrow")
        self.assertEqual(h.get(LINK_Z_VEL), 0x04)

        # Roc's Cape takeoff frame 1-2 ($24 == $02 < 6) with $4D == $02 and/or $5D == $02: MUST NOT stomp $46/$29/$24!
        for case_name, st5d, st4d in (("cape_both", 0x02, 0x02), ("recoil_4d_only", 0x00, 0x02), ("recoil_5d_only", 0x02, 0x00)):
            with self.subTest(takeoff_guard=case_name):
                self._pin_manta(h, 1, 0x0C80, 0x1278)
                self._put16(h, tcm.LINK_X, 0x0C78)
                self._put16(h, tcm.LINK_Y, 0x126C)
                h.put(LINK_Z, 0x02)
                h.put(LINK_Z_VEL, 0x24)
                h.put(LINK_JUMP_TMR, 0x20)
                h.put(tcm.LINK_STATE, st5d)
                h.put(LINK_RECOIL_STATE, st4d)
                h.put(tcm.MANTA_RIDE_STATE, 2)
                h.put(D8R5_BANK_THROW, 0x12)
                self._tick(h, 1)
                self.assertEqual(h.get(LINK_JUMP_TMR), 0x20, f"{case_name}: BankThrow must not overwrite $46=$20")
                self.assertEqual(h.get(LINK_Z_VEL), 0x24, f"{case_name}: BankThrow must not overwrite $29=$24")
                self.assertEqual(h.get(LINK_Z), 0x02, f"{case_name}: BankThrow must not overwrite takeoff $24=$02")

        # (d) Pit-fall ($5B >= 2) clears stale !D8R5_BankSlide & !D8R5_BankThrow so post-respawn frame is clean
        h.put(LINK_FALL_STATE, 0x02)
        h.put(MANTA_FELL_FLAG, 0x00)
        h.put(tcm.MANTA_AIR_FROM, 0x02)
        h.put(D8R5_BANK_SLIDE, 0x1E)
        h.put(D8R5_BANK_THROW, 0x12)
        self._tick(h, 1)
        self.assertEqual(h.get(MANTA_FELL_FLAG), 0x01, "Pit fall must latch Manta_FellFlag")
        self.assertEqual(h.get(tcm.MANTA_AIR_FROM), 0x00, "Pit fall must clear Manta_AirFrom")
        self.assertEqual(h.get(D8R5_BANK_SLIDE), 0x00, "Pit fall ($5B>=2) must clear stale !D8R5_BankSlide")
        self.assertEqual(h.get(D8R5_BANK_THROW), 0x00, "Pit fall ($5B>=2) must clear stale !D8R5_BankThrow")

    # ------------------------------------------------------------------
    # 7. CPU fast-exits & frame-splitting keep active gameplay 60 Hz
    # ------------------------------------------------------------------
    def test_cpu_fast_exits_and_frame_split_preserve_60hz_gameplay(self) -> None:
        h = self.make()
        self._init_combat(h)

        # Active wing-draft boosts Roc's Cape on BOTH even and odd frames (60 Hz)
        for f in (0x02, 0x03):
            h.put(tcm.MANTA_DRAFT_TMR + 0, 30)
            self._put16(h, tcm.MANTA_DRAFT_X + 0, self._get16(h, tcm.LINK_X) + 8)
            self._put16(h, tcm.MANTA_DRAFT_Y + 0, self._get16(h, tcm.LINK_Y) + 12)
            h.put(self.labels["Test_RocsCapeBoostCount"], 0)
            self._tick(h, 1, frame=f)
            self.assertEqual(
                h.get(self.labels["Test_RocsCapeBoostCount"]), 1,
                f"Active wing draft must boost Roc's Cape on frame {f:#x} (60 Hz)",
            )

        # Active Gust Jar inhale pulls puff on BOTH even and odd frames (60 Hz)
        h.put(tcm.MANTA_PUFF_MASK + 0, 0x01)
        h.put(tcm.MANTA_PUFF_MODE + 0, 1)
        lx, ly = self._get16(h, tcm.LINK_X), self._get16(h, tcm.LINK_Y)
        self._put16(h, tcm.MANTA_PUFF_X + 0, lx + 48)
        self._put16(h, tcm.MANTA_PUFF_Y + 0, ly + 12)
        h.put(tcm.GUST_JAR_STATE, 1)
        for f in (0x04, 0x05):
            before_px = self._get16(h, tcm.MANTA_PUFF_X + 0)
            self._tick(h, 1, frame=f)
            after_px = self._get16(h, tcm.MANTA_PUFF_X + 0)
            self.assertEqual(before_px - after_px, 4, f"Active Gust Jar must pull puff 4 px/f on frame {f:#x}")

        # Releasing Gust Jar (GustState=0) resets PuffMode 1 -> 0 cleanly on even frame
        h.put(tcm.GUST_JAR_STATE, 0)
        self._tick(h, 1, frame=0x06)
        self.assertEqual(h.get(tcm.MANTA_PUFF_MODE + 0), 0, "Idle Gust release sweep must restore PuffMode = 0 on even frame")

    # ------------------------------------------------------------------
    # 8. R6: Layered Cloud Puff dome density, Recover condensation & Region-B sort
    # ------------------------------------------------------------------
    def test_r6_layered_cloud_puff_dome_density_and_recover_condensation(self) -> None:
        h = self.make()
        self._init_combat(h)

        puff_tiles = {0xA0, 0xA2, 0xA4}
        sp4_shadow = bytes(h.ram[0x7EC480 - 0x7E0000 : 0x7EC4A0 - 0x7E0000])  # capture SP-4 region baseline

        def _render_mother_puffs(mask: int, *, state: int = 0, timer: int = 250, frame: int = 0x04, over_link: bool = False):
            # First settle Manta_PuffX/Y onto pinned Manta_X/Y (Sprite_D8Boss_Draw runs before Manta_RunCombat)
            self._pin_manta(h, 0, 0x0C80, 0x1270)
            self._pin_manta(h, 1, 0x0CC0, 0x12A0)
            h.put(tcm.MANTA_STATE + 0, 0)
            h.put(tcm.MANTA_STATE + 1, 5)
            h.put(tcm.MANTA_PUFF_MASK + 0, 0x07)
            h.put(tcm.MANTA_PUFF_MASK + 1, 0x00)
            for i in range(6):
                h.put(tcm.MANTA_PUFF_MODE + i, 0)
            self._tick(h, 1, frame=frame)

            self._pin_manta(h, 0, 0x0C80, 0x1270)
            self._pin_manta(h, 1, 0x0CC0, 0x12A0)
            h.put(tcm.MANTA_STATE + 0, state)
            h.put(tcm.MANTA_TIMER + 0, timer)
            h.put(tcm.MANTA_STATE + 1, 5)  # Dead Gale so puff OAMs come purely from Mother
            h.put(tcm.MANTA_PUFF_MASK + 0, mask)
            h.put(tcm.MANTA_PUFF_MASK + 1, 0x00)
            h.put(tcm.MANTA_PAD_STATE, 2)
            h.put(tcm.MANTA_ECL_COOL, 250)
            h.put(tcm.MANTA_BOLT_COOL, 250)
            h.put(tcm.MANTA_VORTEX_COOL, 250)
            for i in range(6):
                h.put(tcm.MANTA_PUFF_MODE + i, 0)
            if over_link:
                self._put16(h, tcm.LINK_X, 0x0C80 - 8)
                self._put16(h, tcm.LINK_Y, 0x1270 - 22 - 12)
            else:
                self._put16(h, tcm.LINK_X, 0x0C10)
                self._put16(h, tcm.LINK_Y, 0x1220)
            h.ram[0x0800:0x0880] = b"\xF0" * 0x80
            h.ram[0x09D0:0x0A00] = b"\xF0" * 0x30
            rb_calls = []

            def region_b_alloc(harness: MidframeDmaHarness) -> None:
                nbytes = harness.cpu.a & 0xFF
                offset = sum(rb_calls)
                rb_calls.append(nbytes)
                ptr = 0x09D0 + offset
                ext = 0x0A74 + (offset >> 2)
                harness.put(0x0090, ptr & 0xFF)
                harness.put(0x0091, (ptr >> 8) & 0xFF)
                harness.put(0x0092, ext & 0xFF)
                harness.put(0x0093, (ext >> 8) & 0xFF)
                lo = harness.ram[harness.cpu.sp + 1]
                hi = harness.ram[harness.cpu.sp + 2]
                bk = harness.ram[harness.cpu.sp + 3]
                harness.cpu.sp = (harness.cpu.sp + 3) & 0xFFFF
                addr = ((hi << 8) | lo) + 1
                harness.cpu.pc = addr & 0xFFFF
                harness.cpu.k = bk

            h.stubs[0x0DBA84] = region_b_alloc
            h.stubs[0x8DBA84] = region_b_alloc
            self._tick(h, 1, frame=frame)
            ra = [e for e in self._read_oam(h, 0x0800, 0x0A20, 32) if e[3] in puff_tiles]
            rb = [e for e in self._read_oam(h, 0x09D0, 0x0A74, 12) if e[3] in puff_tiles]
            return ra, rb

        # 3/3 intact: 3 tracked + 2 inner cumulus dome puffs = 5 tiles anchored over Mother's front face (Manta_Y - 22)
        ra, rb = _render_mother_puffs(0x07, frame=0x04)
        self.assertEqual(len(ra), 5, f"3/3 puffs must emit 5 dome OAM tiles, got {ra}")
        self.assertEqual(len(rb), 0)
        for slot, x, y, tile, attr, hi in ra:
            self.assertEqual((attr >> 4) & 3, 2, f"Puff tile ${tile:02X} must have prio 2")
            self.assertNotEqual((attr >> 1) & 7, 4, "Cloud dome must never touch SP-4")
            self.assertLessEqual(abs((x + 8) - 0x80), 12, f"3/3 puff X={x+8:#x} must stay over front face")
            self.assertLessEqual(abs((y + 8) - (0x70 - 22)), 6, f"3/3 puff Y={y+8:#x} must anchor around Manta_Y-22")

        # 2/3 intact: 2 active + 1 thinning center wisp ($A4 at face anchor) = 3 tiles
        ra, _ = _render_mother_puffs(0x03, frame=0x04)
        self.assertEqual(len(ra), 3, f"2/3 puffs must emit 3 tiles (2+wisp), got {ra}")
        wisps_2 = [e for e in ra if e[3] == 0xA4]
        self.assertEqual(len(wisps_2), 1, "2/3 puffs must include thinning center wisp ($A4)")
        self.assertLessEqual(abs((wisps_2[0][2] + 8) - (0x70 - 22)), 1)

        # 1/3 intact: 1 clinging puff only
        ra, _ = _render_mother_puffs(0x01, frame=0x04)
        self.assertEqual(len(ra), 1, f"1/3 puff must emit 1 clinging puff only, got {ra}")

        # !MState_Recover smooth condensation (Timer 30..23 flickering center wisp, 22..15 thickening, <=14 dome)
        ra_off, _ = _render_mother_puffs(0x07, state=4, timer=27, frame=0x04)  # timer->26 (>=23), frame&2 == 0 -> 0 tiles
        self.assertEqual(len(ra_off), 0, "Early Recover (Timer 30..23) even flicker phase must blink off cleanly")
        ra_on, _ = _render_mother_puffs(0x07, state=4, timer=27, frame=0x06)   # frame&2 == 2 -> 1 center wisp ($A4)
        self.assertEqual([e[3] for e in ra_on], [0xA4], "Early Recover (Timer 30..23) odd flicker phase emits 1 wisp")
        ra_thick, _ = _render_mother_puffs(0x07, state=4, timer=21, frame=0x04)  # timer->20 (19..22) -> 3 tracked $A4
        self.assertEqual([e[3] for e in ra_thick], [0xA4, 0xA4, 0xA4], "Mid Recover (19..22) thickens 3 $A4 wisps")
        ra_dome, _ = _render_mother_puffs(0x07, state=4, timer=14, frame=0x04)   # timer->13 (<=14) -> full 5 dome tiles
        self.assertEqual(len(ra_dome), 5, "Recover <= 14 restores full 5-tile cloud dome")

        # Behind-Link Region-B sort preserves 5 dome puffs cleanly inside 12-slot Region B & leaves SP-4 untouched
        ra_over, rb_over = _render_mother_puffs(0x07, frame=0x04, over_link=True)
        self.assertEqual(len(ra_over), 0, "Puffs overlapping Link must sort into Region B, not Region A")
        self.assertEqual(len(rb_over), 5, f"Region B must hold all 5 overlapping dome puffs, got {rb_over}")
        self.assertEqual(bytes(h.ram[0x7EC480 - 0x7E0000 : 0x7EC4A0 - 0x7E0000]), sp4_shadow)

    # ------------------------------------------------------------------
    # 9. R6: Gust Jar -10px point-blank cone forgiveness (all 4 facings)
    # ------------------------------------------------------------------
    def test_r6_gust_jar_point_blank_minus_10px_overlap(self) -> None:
        h = self.make()
        self._init_combat(h)
        lx, ly = self._get16(h, tcm.LINK_X), self._get16(h, tcm.LINK_Y)
        cx, cy = lx + 8, ly + 12

        # Link center = (cx, cy). Facing vectors for GustDir 0=Up, 2=Down, 4=Left, 6=Right:
        # Mother puff 0 sits at BaseX=-10, BaseY=-24; frame=0x00 gives dy_bob=0, frame=0x10 gives dx_bob=0.
        for gdir, dx_in, dy_in, dx_out, dy_out, f_test in (
            (0, 0, +10, 0, +11, 0x00),   # Up: forward=-dy, dy=+10 is -10px inside, +11 is outside
            (2, 0, -10, 0, -11, 0x00),   # Down: forward=+dy
            (4, +10, 0, +11, 0, 0x10),   # Left: forward=-dx
            (6, -10, 0, -11, 0, 0x10),   # Right: forward=+dx
        ):
            with self.subTest(gust_dir=gdir, case="inside_-10px"):
                self._pin_manta(h, 0, cx + dx_in + 10, cy + dy_in + 24)
                h.put(tcm.MANTA_STATE + 0, 0)
                h.put(tcm.MANTA_PUFF_MASK + 0, 0x07)
                h.put(tcm.MANTA_PUFF_MODE + 0, 0)
                h.put(tcm.GUST_JAR_STATE, 1)
                h.put(tcm.GUST_JAR_DIR, gdir)
                self._tick(h, 1, frame=f_test)
                self.assertEqual(h.get(tcm.MANTA_PUFF_MODE + 0), 1, f"Dir {gdir} point-blank -10px must pull puff")

            with self.subTest(gust_dir=gdir, case="outside_-11px"):
                # Offset by +-3 to guarantee outside [-10..+104] even across any lateral/wobble step
                off = 3 if (gdir in (0, 4)) else -3
                ox = (dx_out + off) if gdir in (4, 6) else 0
                oy = (dy_out + off) if gdir in (0, 2) else 0
                self._pin_manta(h, 0, cx + ox + 10, cy + oy + 24)
                h.put(tcm.MANTA_PUFF_MASK + 0, 0x07)
                h.put(tcm.MANTA_PUFF_MODE + 0, 0)
                h.put(tcm.GUST_JAR_STATE, 1)
                h.put(tcm.GUST_JAR_DIR, gdir)
                self._tick(h, 1, frame=f_test)
                self.assertEqual(h.get(tcm.MANTA_PUFF_MODE + 0), 0, f"Dir {gdir} behind nozzle must not pull puff")

    # ------------------------------------------------------------------
    # 10. R6 Option A: Master Sword STRICTLY during Staggered; face-anchored eye (dy=-22)
    # ------------------------------------------------------------------
    def test_r6_sword_stagger_only_deflect_and_face_anchored_eye(self) -> None:
        h = self.make()
        self._init_combat(h)

        # Sword offsets for facing 0=Up: (+0, -14). Putting Link at (tx - 8, ty + 2) places tip on (tx, ty).
        def _slash_at(tx: int, ty: int) -> None:
            self._put16(h, tcm.LINK_X, tx - 8)
            self._put16(h, tcm.LINK_Y, ty + 2)
            h.put(tcm.LINK_FACING, 0)
            h.put(tcm.LINK_SWORD_TMR, 2)

        mx, my = 0x0C70, 0x1270

        # (a) All non-staggered sword hits on Mother deflect via Manta_Tink_Long (whether armored OR bare!)
        for case_name, mstate, mask, stance, hp1, expect_tink_kind, expect_sfx in (
            ("orbit_armored", 0, 0x07, 0, 4, 1, 0x25),
            ("orbit_bare_low", 0, 0x00, 0, 4, 0, 0x05),
            ("charge_bare_low", 1, 0x00, 0, 4, 0, 0x05),
            ("orbit_bare_high", 0, 0x00, 1, 0, 0, 0x05),
            ("recover_bare", 4, 0x00, 0, 4, 0, 0x05),
        ):
            with self.subTest(deflect_case=case_name):
                self._pin_manta(h, 0, mx, my)
                h.put(tcm.MANTA_STATE + 0, mstate)
                h.put(tcm.MANTA_TIMER + 0, 200)
                h.put(tcm.MANTA_PUFF_MASK + 0, mask)
                h.put(tcm.MANTA_STANCE, stance)
                h.put(tcm.MANTA_PHASE2, 1 if hp1 == 0 else 0)
                h.put(tcm.MANTA_STANCE_TMR, 60 if stance else 0)
                h.put(tcm.MANTA_HP + 0, 4)
                h.put(tcm.MANTA_HP + 1, hp1)
                h.put(tcm.MANTA_STATE + 1, 5 if hp1 == 0 else 0)
                h.put(MANTA_FLASH + 0, 0)
                h.put(0x7ED4DF, 0)  # reset Manta_TinkTmr 20f cooldown
                h.put(D8FX_TINK_KIND, 99)
                h.put(SFX2, 0)
                _slash_at(mx, my)
                self._tick(h, 1)
                h.put(tcm.LINK_SWORD_TMR, 0)
                self.assertEqual(h.get(tcm.MANTA_HP + 0), 4, f"{case_name} must NOT deal HP damage (sword only during Staggered)")
                self.assertEqual(h.get(D8FX_TINK_KIND), expect_tink_kind)
                self.assertEqual(h.get(SFX2), expect_sfx)

        # (b) Riding bare Gale while Orbiting also deflects cleanly (metal ward tink)
        gx, gy = 0x0CA8, 0x1288
        self._pin_manta(h, 1, gx, gy)
        h.put(tcm.MANTA_PHASE2, 0)
        h.put(tcm.MANTA_STATE + 1, 0)
        h.put(tcm.MANTA_HP + 1, 4)
        h.put(tcm.MANTA_PUFF_MASK + 1, 0x00)
        h.put(MANTA_FLASH + 1, 0)
        h.put(tcm.MANTA_RIDE_STATE, 2)
        h.put(0x7ED4DF, 0)
        h.put(D8FX_TINK_KIND, 99)
        h.put(SFX2, 0)
        _slash_at(gx, gy)
        self._tick(h, 1)
        h.put(tcm.LINK_SWORD_TMR, 0)
        self.assertEqual(h.get(tcm.MANTA_HP + 1), 4, "Bare orbiting Gale must deflect sword until Mirror-Staggered")
        self.assertEqual(h.get(D8FX_TINK_KIND), 0)
        self.assertEqual(h.get(SFX2), 0x05)

        # (c) !MState_Staggered permits the 2-hit wide-open punish cleanly!
        h.put(tcm.MANTA_STATE + 1, 2)
        h.put(tcm.MANTA_TIMER + 1, 200)
        h.put(MANTA_STUN_HITS + 1, 0)
        h.put(MANTA_FLASH + 1, 0)
        _slash_at(gx, gy)
        self._tick(h, 1)
        h.put(tcm.LINK_SWORD_TMR, 0)
        self.assertEqual(h.get(tcm.MANTA_HP + 1), 3, "Staggered Gale must take sword damage")
        self.assertEqual(h.get(MANTA_FLASH + 1), 22)
        self.assertEqual(h.get(MANTA_STUN_HITS + 1), 1)
        self.assertEqual(h.get(tcm.MANTA_STATE + 1), 3)
        self.assertEqual(h.get(SFX2), 0x21)
        h.put(tcm.MANTA_RIDE_STATE, 0)
        h.put(tcm.MANTA_STANCE, 0)
        h.put(tcm.MANTA_STANCE_TMR, 0)

        # (d) Face-anchored Mother Weakpoint Eye at (Manta_X+0, Manta_Y+0 - 22) in BOTH LOW and HIGH stance
        def _eye_drawn(mask: int, stance: int, withdraw: int, mpat: int, frame: int) -> list:
            self._pin_manta(h, 0, mx, my)
            h.put(tcm.MANTA_STATE + 0, 0)
            h.put(tcm.MANTA_STATE + 1, 5)
            h.put(tcm.MANTA_HP + 0, 4)
            h.put(tcm.MANTA_HP + 1, 0 if stance else 4)
            h.put(tcm.MANTA_PHASE2, 1 if stance else 0)
            h.put(tcm.MANTA_PUFF_MASK + 0, mask)
            h.put(tcm.MANTA_STANCE, stance)
            h.put(tcm.MANTA_STANCE_TMR, 60 if stance else 0)
            h.put(tcm.MANTA_WITHDRAW, withdraw)
            h.put(tcm.MANTA_MPAT, mpat)
            h.put(MANTA_FLASH + 0, 0)
            h.put(tcm.MANTA_PAD_STATE, 2)
            self._put16(h, tcm.LINK_X, 0x0C10)
            self._put16(h, tcm.LINK_Y, 0x1220)
            h.ram[0x0800:0x0880] = b"\xF0" * 0x80
            self._tick(h, 1, frame=frame)
            return [e for e in self._read_oam(h, 0x0800, 0x0A20, 32) if e[3] == 0xA8]

        eye_low_f0 = _eye_drawn(0x00, 0, 0, 0, 0x00)
        eye_low_f8 = _eye_drawn(0x00, 0, 0, 0, 0x08)
        eye_high_f0 = _eye_drawn(0x00, 1, 0, 0, 0x00)
        self.assertEqual(len(eye_low_f0), 1, "Bare LOW non-retreating Mother must show face weakspot eye ($A8)")
        self.assertEqual(len(eye_high_f0), 1, "Bare HIGH non-retreating Mother must ALSO show face weakspot eye ($A8)")
        self.assertEqual({eye_low_f0[0][4], eye_low_f8[0][4]}, {0x2D, 0x27}, "Bare face eye must pulse gold ($2D) / cyan ($27)")
        # Screen Y of OAM emitted at (mx, my - 22) with Manta_EmitWorld16 (center-8): (0x70 - 22) - 8 = 0x52
        self.assertEqual(eye_low_f0[0][2], (0x70 - 22) - 8, "Mother weakspot eye must anchor at Manta_Y - 22")
        self.assertEqual(eye_high_f0[0][2], (0x70 - 22) - 8, "HIGH Mother weakspot eye must anchor at Manta_Y - 22")
        self.assertEqual(_eye_drawn(0x01, 0, 0, 0, 0x00), [], "Armored Mother must hide bare face eye")
        self.assertEqual(_eye_drawn(0x00, 0, 1, 0, 0x00), [], "Withdrawing Mother (Withdraw=1) must hide bare face eye")
        self.assertEqual(_eye_drawn(0x00, 0, 0, 2, 0x00), [], "Departing Mother (MPat>=2) must hide bare face eye")

    # ------------------------------------------------------------------
    # 11. R6 Followup A: Manta_BehindId calls Manta_BehindId_Long in Bank $2E
    # ------------------------------------------------------------------
    def test_r6_followup_a_behind_id_wrapper_routes_region_b(self) -> None:
        h = self.make()
        self._init_combat(h)
        h.put(tcm.MANTA_PUFF_MASK + 0, 0)
        h.put(tcm.MANTA_PUFF_MASK + 1, 0)
        h.put(tcm.MANTA_HP + 0, 5)
        h.put(tcm.MANTA_HP + 1, 4)

        for ride_state, expect_alloc in ((0, None), (1, 0x04), (2, 0x2C), (3, 0x20)):
            with self.subTest(ride_state=ride_state):
                rb_calls = []

                def region_b_alloc(harness: MidframeDmaHarness) -> None:
                    rb_calls.append(harness.cpu.a & 0xFF)
                    harness.put(0x0090, 0xD0)
                    harness.put(0x0091, 0x09)
                    harness.put(0x0092, 0x74)
                    harness.put(0x0093, 0x0A)
                    lo = harness.ram[harness.cpu.sp + 1]
                    hi = harness.ram[harness.cpu.sp + 2]
                    bk = harness.ram[harness.cpu.sp + 3]
                    harness.cpu.sp = (harness.cpu.sp + 3) & 0xFFFF
                    harness.cpu.pc = (((hi << 8) | lo) + 1) & 0xFFFF
                    harness.cpu.k = bk

                h.stubs[0x0DBA84] = region_b_alloc
                h.stubs[0x8DBA84] = region_b_alloc
                h.put(tcm.MANTA_RIDE_STATE, ride_state)
                h.put(D8R5_BANK_THROW, 0)
                self._tick(h, 1)
                if expect_alloc is None:
                    self.assertEqual(rb_calls, [], f"RideState 0 with 0 puffs must skip Region-B $0DBA84, got {rb_calls}")
                else:
                    self.assertEqual(rb_calls, [expect_alloc], f"RideState {ride_state} Region-B alloc mismatch")

    # ------------------------------------------------------------------
    # 12. R6 Followup C: SkyD8_EssenceDraw renders Sanctuary Cloud on EVERY $0412 upload frame
    # ------------------------------------------------------------------
    def test_r6_followup_c_sanctuary_cloud_zero_blink_during_vram_upload(self) -> None:
        h = self.make()
        h.put(tcm.GAMEMODE, 0x07)
        h.put(tcm.ROOM_LO, 0x96)
        h.put(tcm.ROOM_HI, 0x00)
        self._put16(h, tcm.LINK_X, 0x0C80)
        self._put16(h, tcm.LINK_Y, 0x1280)
        self._put16(h, 0x00E2, 0x0C00)
        self._put16(h, 0x00E8, 0x1200)
        h.put(0x0014, 0)
        h.put(0x0016, 0)
        h.put(0x7EC462, 0x34)
        h.put(0x7EC463, 0x12)

        def _rtl_at(harness: MidframeDmaHarness) -> None:
            lo = harness.ram[harness.cpu.sp + 1]
            hi = harness.ram[harness.cpu.sp + 2]
            bk = harness.ram[harness.cpu.sp + 3]
            harness.cpu.sp = (harness.cpu.sp + 3) & 0xFFFF
            harness.cpu.pc = (((hi << 8) | lo) + 1) & 0xFFFF
            harness.cpu.k = bk

        def _inc_vram(harness: MidframeDmaHarness) -> None:
            v = harness.get(0x0412)
            harness.put(0x0412, (v + 1) & 0xFF)
            _rtl_at(harness)

        rb_calls = []

        def _rb_alloc(harness: MidframeDmaHarness) -> None:
            rb_calls.append(harness.cpu.a & 0xFF)
            harness.put(0x0090, 0xD0)
            harness.put(0x0091, 0x09)
            harness.put(0x0092, 0x74)
            harness.put(0x0093, 0x0A)
            _rtl_at(harness)

        ra_calls = []

        def _ra_alloc(harness: MidframeDmaHarness) -> None:
            ra_calls.append(harness.cpu.a & 0xFF)
            harness.put(0x0090, 0x00)
            harness.put(0x0091, 0x08)
            harness.put(0x0092, 0x20)
            harness.put(0x0093, 0x0A)
            _rtl_at(harness)

        exits = []

        def _exit_1ece26(harness: MidframeDmaHarness) -> None:
            exits.append(0x1ECE26)
            harness.cpu.k = 0x00
            harness.cpu.pc = 0xE33A  # execute real ROM $6B (RTL) -> pops call_jsl sentinel $007000

        def _exit_1ece38(harness: MidframeDmaHarness) -> None:
            exits.append(0x1ECE38)
            harness.cpu.k = 0x00
            harness.cpu.pc = 0xE33A

        for a in (0x00DEFF, 0x80DEFF):
            h.stubs[a] = _inc_vram
        for a in (0x0DBA84, 0x8DBA84):
            h.stubs[a] = _rb_alloc
        for a in (0x0DBA80, 0x8DBA80):
            h.stubs[a] = _ra_alloc
        for a in (0x1ECE26, 0x9ECE26):
            h.stubs[a] = _exit_1ece26
        for a in (0x1ECE38, 0x9ECE38):
            h.stubs[a] = _exit_1ece38

        # Stages 0..2 across $0412 = $0C, $0D, $0E, $0F must EVERY frame draw all 12 Sanctuary Cloud tiles (0 blink)
        for stage in (0, 1, 2):
            h.put(0x0D80, stage)
            h.put(0x0412, 0x0C)
            for chunk in (0x0C, 0x0D, 0x0E, 0x0F):
                rb_calls.clear()
                exits.clear()
                h.ram[0x09D0:0x0A00] = b"\xF0" * 0x30
                h.call_jsl("SkyD8_EssenceDraw", x=0)
                self.assertEqual(h.get(0x0412), chunk + 1, "Incremental VRAM upload must advance cleanly")
                self.assertEqual(rb_calls, [0x30], f"stage={stage} chunk={chunk:#x} must render Sanctuary Cloud")
                cloud = self._read_oam(h, 0x09D0, 0x0A74, 12)
                self.assertEqual(len(cloud), 12, f"stage={stage} chunk={chunk:#x} dropped Sanctuary Cloud tiles!")
                self.assertEqual(exits, [0x1ECE26])

        # Stage 3+ also keeps Sanctuary Cloud visible while $0412 < $10, then switches cleanly to .ceremony_active at $10
        h.put(0x0D80, 3)
        h.put(0x0412, 0x0E)
        rb_calls.clear()
        ra_calls.clear()
        h.ram[0x09D0:0x0A00] = b"\xF0" * 0x30
        h.call_jsl("SkyD8_EssenceDraw", x=0)
        self.assertEqual(len(self._read_oam(h, 0x09D0, 0x0A74, 12)), 12)
        self.assertEqual(ra_calls, [], "Stage 3 with $0412 < $10 must keep cloud up without ceremony ring yet")

        h.put(0x0412, 0x10)
        ra_calls.clear()
        rb_calls.clear()
        h.call_jsl("SkyD8_EssenceDraw", x=0)
        self.assertEqual(ra_calls, [0x28], "Stage 3 with $0412 >= $10 must enter .ceremony_active cleanly")

    # ------------------------------------------------------------------
    # 13. R6 Regression: Mother HP floor == 2 preserved across stagger combo while Gale lives
    # ------------------------------------------------------------------
    def test_r6_mother_hp_floor_two_across_stagger_combo(self) -> None:
        h = self.make()
        self._init_combat(h)

        mx, my = 0x0C70, 0x1270

        def _slash_mother() -> None:
            self._pin_manta(h, 0, mx, my)
            self._put16(h, tcm.LINK_X, mx - 8)
            self._put16(h, tcm.LINK_Y, my + 2)
            h.put(tcm.LINK_FACING, 0)
            h.put(tcm.LINK_SWORD_TMR, 2)

        # Hit #1 drops Mother 3 -> 2 while Gale lives (HP+1=4): must cap StunHits=2 so 24f Hurt flows to Recover/Withdraw
        h.put(tcm.MANTA_HP + 0, 3)
        h.put(tcm.MANTA_HP + 1, 4)
        h.put(tcm.MANTA_STATE + 0, 2)  # !MState_Staggered
        h.put(tcm.MANTA_TIMER + 0, 70)
        h.put(MANTA_FLASH + 0, 0)
        h.put(MANTA_STUN_HITS + 0, 0)
        h.put(tcm.MANTA_PUFF_MASK + 0, 0)
        h.put(tcm.MANTA_WITHDRAW, 0)
        _slash_mother()
        self._tick(h, 1)
        h.put(tcm.LINK_SWORD_TMR, 0)
        self.assertEqual(h.get(tcm.MANTA_HP + 0), 2)
        self.assertEqual(h.get(tcm.MANTA_STATE + 0), 3, "Hit #1 must enter !MState_Hurt (3)")
        self.assertEqual(h.get(MANTA_STUN_HITS + 0), 2, "Floor hit (3->2) must cap StunHits=2")

        # Tick 30 frames past 24f Hurt: Mother MUST enter Recover/Orbit (NOT re-enter Staggered) and withdraw!
        for _ in range(30):
            self._pin_manta(h, 0, mx, my)
            self._tick(h, 1)
            self.assertNotEqual(h.get(tcm.MANTA_STATE + 0), 2, "Floor Mother must not re-enter Staggered after 24f Hurt")
        self.assertEqual(h.get(tcm.MANTA_WITHDRAW), 1, "Floor Mother must trigger Withdraw=1")

        # Follow-up sword slash (e.g. punish_staggered max_hits=2) keeps Mother HP == 2
        _slash_mother()
        self._tick(h, 1)
        h.put(tcm.LINK_SWORD_TMR, 0)
        self.assertEqual(h.get(tcm.MANTA_HP + 0), 2, "2nd staggered combo slash must NEVER breach HP floor below 2")

        # Defense-in-depth: even if directly in !MState_Staggered at HP+0 == 2 while Gale lives, slash tinks & keeps HP == 2
        h.put(tcm.MANTA_STATE + 0, 2)
        h.put(tcm.MANTA_TIMER + 0, 70)
        h.put(tcm.MANTA_PUFF_MASK + 0, 0)  # bare Mother (Recover regrew puffs above)
        h.put(MANTA_FLASH + 0, 0)
        h.put(0x7ED4DF, 0)
        h.put(D8FX_TINK_KIND, 99)
        h.put(SFX2, 0)
        _slash_mother()
        self._tick(h, 1)
        h.put(tcm.LINK_SWORD_TMR, 0)
        self.assertEqual(h.get(tcm.MANTA_HP + 0), 2, "Direct stagger guard at HP=2 must deflect and preserve HP=2")
        self.assertEqual(h.get(D8FX_TINK_KIND), 0)
        self.assertEqual(h.get(SFX2), 0x05)

    # ------------------------------------------------------------------
    # 14. R6 Stage 2 Fixes: Manta_UpdateRidePhysics preserves X & Region-B $0FE2 guard
    # ------------------------------------------------------------------
    def test_r6_update_ride_physics_preserves_x_and_region_b_headroom_guard(self) -> None:
        h = self.make()
        self._init_combat(h)

        # (a) Move boss sprite from slot 0 -> slot 1 (and also test slot 5):
        # Sprite_D8Boss_Long -> Manta_RunCombat -> Manta_UpdateRidePhysics (.carry_manta) MUST preserve X!
        for slot in (1, 5):
            with self.subTest(boss_sprite_slot=slot):
                for s in range(16):
                    h.put(tcm.SPR_STATE + s, 0x00)
                    h.put(tcm.SPR_TYPE + s, 0x00)
                    h.put(tcm.SPR_ACTION + s, 0x00)
                h.put(tcm.SPR_STATE + slot, 0x09)
                h.put(tcm.SPR_TYPE + slot, 0xC3)
                h.put(tcm.SPR_ACTION + slot, 0x02)  # !MACT_Combat
                h.put(tcm.SPR_XL + slot, 0x00)
                h.put(tcm.SPR_XH + slot, 0x0D)
                h.put(tcm.SPR_YL + slot, 0x00)
                h.put(tcm.SPR_YH + slot, 0x13)

                # Ride Mother (idx=0) and Gale (idx=1): both enter .carry_manta!
                for ride_case, mx, my, gx, gy, lx, ly, expect_ride in (
                    ("mother", 0x0C80, 0x1270, 0x0CC0, 0x12A0, 0x0C78, 0x1264, 1),
                    ("gale",   0x0C50, 0x1240, 0x0CA0, 0x1280, 0x0C98, 0x1274, 2),
                ):
                    self._pin_manta(h, 0, mx, my)
                    self._pin_manta(h, 1, gx, gy)
                    self._put16(h, tcm.LINK_X, lx)
                    self._put16(h, tcm.LINK_Y, ly)
                    h.put(tcm.LINK_STATE, 0x00)
                    h.put(LINK_FALL_STATE, 0x00)
                    h.put(LINK_Z, 0x00)
                    h.put(tcm.MANTA_RIDE_STATE, 0)
                    h.put(D8R5_BANK_THROW, 0)
                    h.put(tcm.FRAME_CTR, (h.get(tcm.FRAME_CTR) + 1) & 0xFF)
                    h.call_jsl("Sprite_D8Boss_Long", x=slot)
                    self.assertEqual(
                        h.cpu.x & 0xFF, slot,
                        f"slot={slot} riding {ride_case}: Sprite_D8Boss_Long / .carry_manta clobbered X!",
                    )
                    self.assertEqual(h.get(tcm.MANTA_RIDE_STATE), expect_ride)
                    self.assertEqual(h.get(tcm.SPR_ACTION + slot), 0x02)
                    self.assertEqual(h.get(tcm.SPR_ACTION + 0), 0x00, "Slot 0 must stay untouched")
                    self.assertEqual(h.get(tcm.SPR_ACTION + 4), 0x00, "Slot 4 must stay untouched")

        # (b) Region-B $0FE2 (OAMBH) headroom guard prevents $0AA0 MAINGFX / $0AA1 BGSET1 corruption
        for s in range(16):
            h.put(tcm.SPR_STATE + s, 0x00)
        h.put(tcm.SPR_STATE + 0, 0x09)
        h.put(tcm.SPR_TYPE + 0, 0xC3)
        h.put(tcm.SPR_ACTION + 0, 0x02)

        def _install_real_oambh_stub():
            rb_calls = []

            def _alloc_b(harness: MidframeDmaHarness) -> None:
                nbytes = harness.cpu.a & 0xFF
                rb_calls.append(nbytes)
                oambh = harness.get(0x0FE2) | (harness.get(0x0FE3) << 8)
                ptr = 0x0800 + oambh
                ext = 0x0A20 + (oambh >> 2)
                harness.put(0x0090, ptr & 0xFF)
                harness.put(0x0091, (ptr >> 8) & 0xFF)
                harness.put(0x0092, ext & 0xFF)
                harness.put(0x0093, (ext >> 8) & 0xFF)
                nxt = (oambh + nbytes) & 0xFFFF
                harness.put(0x0FE2, nxt & 0xFF)
                harness.put(0x0FE3, (nxt >> 8) & 0xFF)
                lo = harness.ram[harness.cpu.sp + 1]
                hi = harness.ram[harness.cpu.sp + 2]
                bk = harness.ram[harness.cpu.sp + 3]
                harness.cpu.sp = (harness.cpu.sp + 3) & 0xFFFF
                harness.cpu.pc = (((hi << 8) | lo) + 1) & 0xFFFF
                harness.cpu.k = bk

            h.stubs[0x0DBA84] = _alloc_b
            h.stubs[0x8DBA84] = _alloc_b
            return rb_calls

        rb_calls = _install_real_oambh_stub()
        h.put(0x0AA0, 0x00)
        h.put(0x0AA1, 0x08)

        # Case 1: $0FE2 = $01D0 (48B free), RideState=3 (Pad 32B) + 5 overlapping puffs (clamped to 16B = 4 slots)
        self._pin_manta(h, 0, 0x0C80, 0x1270)
        self._pin_manta(h, 1, 0x0CC0, 0x12A0)
        self._put16(h, tcm.MANTA_CLOUD_PAD_X, 0x0C80)
        self._put16(h, tcm.MANTA_CLOUD_PAD_Y, 0x1270)
        self._put16(h, tcm.LINK_X, 0x0C78)
        self._put16(h, tcm.LINK_Y, 0x1254)
        h.put(tcm.MANTA_PUFF_MASK + 0, 0x07)
        h.put(tcm.MANTA_PAD_STATE, 0)
        h.put(tcm.MANTA_RIDE_STATE, 3)
        # Settle puff orbit coordinates onto pinned owner before measuring clamped Region-B alloc
        self._tick(h, 1, frame=0x04)
        self._pin_manta(h, 0, 0x0C80, 0x1270)
        self._pin_manta(h, 1, 0x0CC0, 0x12A0)
        self._put16(h, tcm.LINK_X, 0x0C78)
        self._put16(h, tcm.LINK_Y, 0x1254)
        h.put(tcm.MANTA_RIDE_STATE, 3)
        self._put16(h, 0x0FE2, 0x01D0)
        rb_calls.clear()
        self._tick(h, 1, frame=0x04)
        self.assertEqual(rb_calls, [0x20, 0x10])
        self.assertEqual(self._get16(h, 0x0FE2), 0x0200)
        self.assertEqual((h.get(0x0AA0), h.get(0x0AA1)), (0x00, 0x08))

        # Case 2: Near-full $0FE2 = $01FC (only 4B / 1 slot left) with RideState=2 (Gale wants 44B): must clamp to 4B, 0 overflow!
        self._pin_manta(h, 1, 0x0CA0, 0x1280)
        self._put16(h, tcm.LINK_X, 0x0C98)
        self._put16(h, tcm.LINK_Y, 0x1264)
        h.put(tcm.MANTA_PUFF_MASK + 1, 0x07)
        h.put(tcm.MANTA_RIDE_STATE, 2)
        self._put16(h, 0x0FE2, 0x01FC)
        rb_calls.clear()
        self._tick(h, 1, frame=0x04)
        self.assertEqual(rb_calls, [0x04], f"Near-full Region B must clamp to remaining 4B, got {rb_calls}")
        self.assertEqual(self._get16(h, 0x0FE2), 0x0200)
        self.assertEqual((h.get(0x0AA0), h.get(0x0AA1)), (0x00, 0x08), "$0AA0/$0AA1 must stay uncorrupted")

        # Case 3: Full / past-end $0FE2 = $0200 or $0210 -> 0 allocations, $0AA0/$0AA1 untouched!
        for full_bh in (0x0200, 0x0210):
            self._put16(h, 0x0FE2, full_bh)
            rb_calls.clear()
            self._tick(h, 1, frame=0x04)
            self.assertEqual(rb_calls, [], f"$0FE2={full_bh:#06x} must make 0 Region-B allocations")
            self.assertEqual((h.get(0x0AA0), h.get(0x0AA1)), (0x00, 0x08))

    # ------------------------------------------------------------------
    # 15. R6 Step 2: near_owner / pull_any puff fast-path & D8Fx_BehindCache
    # ------------------------------------------------------------------
    def test_r6_step2_puffs_near_owner_fast_path_and_behind_cache(self) -> None:
        h = self.make()
        self._init_combat(h)

        puff_tiles = {0xA0, 0xA2, 0xA4}

        def _alloc_b_stub() -> list[int]:
            rb_calls = []

            def _alloc(harness: MidframeDmaHarness) -> None:
                nbytes = harness.cpu.a & 0xFF
                offset = sum(rb_calls)
                rb_calls.append(nbytes)
                ptr = 0x09D0 + offset
                ext = 0x0A74 + (offset >> 2)
                harness.put(0x0090, ptr & 0xFF)
                harness.put(0x0091, (ptr >> 8) & 0xFF)
                harness.put(0x0092, ext & 0xFF)
                harness.put(0x0093, (ext >> 8) & 0xFF)
                lo = harness.ram[harness.cpu.sp + 1]
                hi = harness.ram[harness.cpu.sp + 2]
                bk = harness.ram[harness.cpu.sp + 3]
                harness.cpu.sp = (harness.cpu.sp + 3) & 0xFFFF
                harness.cpu.pc = (((hi << 8) | lo) + 1) & 0xFFFF
                harness.cpu.k = bk

            h.stubs[0x0DBA84] = _alloc
            h.stubs[0x8DBA84] = _alloc
            return rb_calls

        rb_calls = _alloc_b_stub()

        # (a) Region A far fast-path vs Region B near-owner parity across 3/3, 2/3, 1/3 masks
        for owner, near_lx, near_ly, far_lx, far_ly in (
            (0, 0x0C80 - 8, 0x1270 - 22 - 12, 0x0C10, 0x1220),  # Mother face at (0x0C80, 0x125A)
            (1, 0x0CC0 - 8, 0x12A0 - 10 - 12, 0x0C10, 0x1220),  # Gale head at (0x0CC0, 0x1296)
        ):
            for mask, expect_total in ((0x07, 5), (0x03, 3), (0x01, 1)):
                for mode_name, lx, ly in (("far", far_lx, far_ly), ("near", near_lx, near_ly)):
                    with self.subTest(owner=owner, mask=hex(mask), pos=mode_name):
                        self._pin_manta(h, 0, 0x0C80, 0x1270)
                        self._pin_manta(h, 1, 0x0CC0, 0x12A0)
                        h.put(tcm.MANTA_STATE + 0, 5 if owner == 1 else 0)
                        h.put(tcm.MANTA_STATE + 1, 5 if owner == 0 else 0)
                        h.put(tcm.MANTA_PUFF_MASK + 0, mask if owner == 0 else 0)
                        h.put(tcm.MANTA_PUFF_MASK + 1, mask if owner == 1 else 0)
                        h.put(tcm.MANTA_PAD_STATE, 2)
                        h.put(tcm.MANTA_RIDE_STATE, 0)
                        h.put(LINK_Z, 0)
                        for i in range(6):
                            h.put(tcm.MANTA_PUFF_MODE + i, 0)
                        self._put16(h, tcm.LINK_X, lx)
                        self._put16(h, tcm.LINK_Y, ly)
                        # Settle puff orbit coordinates onto pinned owner
                        self._tick(h, 1, frame=0x04)
                        self._pin_manta(h, 0, 0x0C80, 0x1270)
                        self._pin_manta(h, 1, 0x0CC0, 0x12A0)
                        h.put(tcm.MANTA_STATE + 0, 5 if owner == 1 else 0)
                        h.put(tcm.MANTA_STATE + 1, 5 if owner == 0 else 0)
                        h.put(tcm.MANTA_RIDE_STATE, 0)
                        self._put16(h, tcm.LINK_X, lx)
                        self._put16(h, tcm.LINK_Y, ly)
                        h.ram[0x0800:0x0880] = b"\xF0" * 0x80
                        h.ram[0x09D0:0x0A00] = b"\xF0" * 0x30
                        rb_calls.clear()
                        self._tick(h, 1, frame=0x04)
                        ra = [e for e in self._read_oam(h, 0x0800, 0x0A20, 32) if e[3] in puff_tiles]
                        rb = [e for e in self._read_oam(h, 0x09D0, 0x0A74, 12) if e[3] in puff_tiles]
                        if mode_name == "far":
                            self.assertEqual(len(ra), expect_total, f"far Region A count mismatch: {ra}")
                            self.assertEqual(len(rb), 0, f"far Region B fast-exit must emit 0 puffs, got {rb}")
                            self.assertEqual(rb_calls, [], f"far puffs must skip Region-B $0DBA84: {rb_calls}")
                        else:
                            self.assertEqual(len(ra), 0, f"near owner must route puffs to Region B, got {ra}")
                            self.assertEqual(len(rb), expect_total, f"near Region B count mismatch: {rb}")
                            self.assertEqual(rb_calls, [expect_total * 4], f"near puffs must allocate exact {expect_total * 4}B: {rb_calls}")

        # (b) When far from both owners EXCEPT PuffMode+0 == 1 (pulled) sits on Link, Region B emits that $A4 puff!
        self._pin_manta(h, 0, 0x0C80, 0x1270)
        self._pin_manta(h, 1, 0x0CC0, 0x12A0)
        h.put(tcm.MANTA_STATE + 0, 0)
        h.put(tcm.MANTA_STATE + 1, 5)
        h.put(tcm.MANTA_PUFF_MASK + 0, 0x07)
        h.put(tcm.MANTA_PUFF_MASK + 1, 0x00)
        for i in range(6):
            h.put(tcm.MANTA_PUFF_MODE + i, 1 if i == 0 else 0)
        self._put16(h, tcm.LINK_X, 0x0C10)
        self._put16(h, tcm.LINK_Y, 0x1220)
        self._put16(h, tcm.MANTA_PUFF_X + 0, 0x0C18)
        self._put16(h, tcm.MANTA_PUFF_Y + 0, 0x122C)
        h.ram[0x0800:0x0880] = b"\xF0" * 0x80
        h.ram[0x09D0:0x0A00] = b"\xF0" * 0x30
        rb_calls.clear()
        self._tick(h, 1, frame=0x04)
        rb_pull = [e for e in self._read_oam(h, 0x09D0, 0x0A74, 12) if e[3] in puff_tiles]
        self.assertEqual([e[3] for e in rb_pull], [0xA4], "Pulled puff at Link must render in Region B even when owners far")

        # (c) D8Fx_BehindCache tracks Manta_BehindId once per combat draw frame
        h.put(tcm.MANTA_HP + 0, 5)
        h.put(tcm.MANTA_HP + 1, 4)
        for i in range(6):
            h.put(tcm.MANTA_PUFF_MODE + i, 0)
        for ride_state, expect_id in ((0, 0), (1, 1), (2, 2), (3, 3)):
            h.put(tcm.MANTA_RIDE_STATE, ride_state)
            h.put(LINK_Z, 0)
            h.put(tcm.MANTA_PAD_STATE, 2 if ride_state == 1 else 0)
            h.put(D8FX_BEHIND_CACHE, 0xEE)
            self._tick(h, 1, frame=0x04)
            self.assertEqual(h.get(D8FX_BEHIND_CACHE), expect_id, f"RideState={ride_state} must cache BehindId={expect_id}")

    def test_r6_step2_gale_draw_one_manta_fast_path_parity(self) -> None:
        """Gale Manta_DrawOneManta fast path matches .slow_piece OAM bytes & enforces edge/V-flip/slot fallbacks."""
        h = self.make()
        gale_flip = self.labels["Manta_GaleFlip"]
        manta_angle = self.labels["Manta_Angle"]

        def call_draw_gale(start_slot: int = 0) -> tuple[int, int, list[tuple[int, int, int, int, int]]]:
            entry = self.labels["Manta_DrawOneManta"]
            sp = h.cpu.sp
            h.ram[sp] = 0x6F
            h.ram[sp - 1] = 0xFF
            h.cpu.sp = sp - 2
            h.cpu.k = (entry >> 16) & 0xFF
            h.cpu.pc = entry & 0xFFFF
            h.cpu.db = 0x2E
            h.cpu.dp = 0
            h.cpu.mf = True
            h.cpu.xf = True
            h.cpu.a = 0x0001
            h.cpu.x = 0
            h.cpu.y = 0
            h.put(0x000D, start_slot & 0xFF)
            h.put(0x0090, 0x00)
            h.put(0x0091, 0x08)
            h.put(0x0092, 0x20)
            h.put(0x0093, 0x0A)
            h.ram[0x0800:0x0884] = b"\xF0" * 0x84
            h.ram[0x0A20:0x0A40] = b"\x00" * 0x20
            ret_pc = (entry & 0xFF0000) | 0x7000
            ops = 0
            for _ in range(5000):
                pc = (h.cpu.k << 16) | h.cpu.pc
                if pc == ret_pc:
                    if h.bad_hw_accesses:
                        raise AssertionError(f"Bad hardware access: {h.bad_hw_accesses}")
                    end_slot = h.get(0x000D)
                    entries = self._read_oam(h, 0x0800 + start_slot * 4, 0x0A20 + start_slot, end_slot - start_slot)
                    return ops, end_slot, entries
                if pc in h.stubs:
                    h.stubs[pc](h)
                ops += 1
                h.lib.cpu_runOpcode(h.p)
            raise AssertionError("Manta_DrawOneManta did not return")

        def setup_pose(pose: str, gx: int, gy: int) -> int:
            self._init_combat(h)
            h.ram[0x00E2] = 0x00
            h.ram[0x00E3] = 0x0C
            h.ram[0x00E8] = 0x00
            h.ram[0x00E9] = 0x12
            self._pin_manta(h, 0, 0x0C80, 0x1270)
            self._pin_manta(h, 1, gx, gy)
            h.put(tcm.MANTA_HP + 0, 10)
            h.put(tcm.MANTA_HP + 1, 10)
            h.put(tcm.MANTA_RIDE_STATE, 0)
            h.put(tcm.MANTA_BANK_SLIDE, 0)
            h.put(gale_flip, 0)
            h.put(tcm.MANTA_ECL_TMR, 0)
            h.put(tcm.FRAME_CTR, 0x10)
            if pose == "Hover":
                h.put(tcm.MANTA_STATE + 1, 0)
                h.put(tcm.MANTA_PUFF_MASK + 1, 7)
                h.put(manta_angle + 1, 0)
                return 10
            if pose == "Spread":
                h.put(tcm.MANTA_STATE + 1, 0)
                h.put(tcm.MANTA_PUFF_MASK + 1, 7)
                h.put(manta_angle + 1, 8)
                return 10
            if pose == "Bank":
                h.put(tcm.MANTA_STATE + 1, 6)  # !MState_Dive -> !MPose_Bank (6 pieces)
                h.put(tcm.MANTA_PUFF_MASK + 1, 7)
                return 6
            if pose == "Under":
                h.put(tcm.MANTA_STATE + 1, 2)  # !MState_Staggered -> 1 core + !MPose_Under (10 pieces)
                h.put(tcm.MANTA_PUFF_MASK + 1, 0)
                h.put(tcm.MANTA_TIMER + 1, 100)
                return 11
            raise ValueError(pose)

        under_fast: list[tuple[int, int, int, int, int]] = []
        for pose in ("Hover", "Spread", "Bank", "Under"):
            expect = setup_pose(pose, 0x0C80, 0x1270)  # (sx=128, sy=112) fast path
            ops_fast, slot_fast, oam_fast = call_draw_gale()
            self.assertEqual(slot_fast, expect, f"{pose} fast slot count mismatch")
            self.assertLessEqual(ops_fast, 280 if pose != "Under" else 360, f"{pose} fast op budget exceeded: {ops_fast}")

            setup_pose(pose, 0x0C80, 0x12C8)  # (sx=128, sy=200) slow Y fallback, pieces all on-screen
            ops_slow_y, slot_slow_y, oam_slow_y = call_draw_gale()
            self.assertEqual(slot_slow_y, expect)
            self.assertGreater(ops_slow_y, ops_fast, f"{pose} slow Y fallback should not hit fast path")
            shifted_y = [(i, x, (y - 88) & 0xFF, t, p, ext) for (i, x, y, t, p, ext) in oam_slow_y]
            self.assertEqual(oam_fast, shifted_y, f"{pose} fast path vs slow-Y OAM mismatch")

            setup_pose(pose, 0x0CE0, 0x1270)  # (sx=224, sy=112) slow X fallback, pieces all in [192..240]
            ops_slow_x, slot_slow_x, oam_slow_x = call_draw_gale()
            self.assertEqual(slot_slow_x, expect)
            self.assertGreater(ops_slow_x, ops_fast, f"{pose} slow X fallback should not hit fast path")
            shifted_x = [(i, (x - 96) & 0xFF, y, t, p, ext) for (i, x, y, t, p, ext) in oam_slow_x]
            self.assertEqual(oam_fast, shifted_x, f"{pose} fast path vs slow-X OAM mismatch")

            if pose == "Under":
                under_fast = oam_fast

        # Left-edge clip fallback (sx=8 < 32): drops off-screen left pieces and sets ext=$03 for -15<=x<0
        setup_pose("Hover", 0x0C08, 0x1270)
        _, slot_edge, oam_edge = call_draw_gale()
        self.assertLess(slot_edge, 10, f"Clipped left edge must drop off-screen pieces, got {slot_edge}")
        self.assertTrue(any(ext == 0x03 for _, _, _, _, _, ext in oam_edge), f"Expected ext=$03 left wrap: {oam_edge}")

        # Belly-up V-flip fallback ($0B & $80 != 0): forces .slow_piece8 with flipped Y = 2*112 - 16 - y
        setup_pose("Under", 0x0C80, 0x1270)
        h.put(gale_flip, 0x80)
        _, slot_vflip, oam_vflip = call_draw_gale()
        self.assertEqual(slot_vflip, 11)
        flipped_expect = [(i, x, (208 - y) & 0xFF, t, p | 0x80, ext) for (i, x, y, t, p, ext) in under_fast[1:]]
        self.assertEqual(oam_vflip[1:], flipped_expect, f"V-flip fallback mismatch: {oam_vflip[1:]} vs {flipped_expect}")

        # Slot-ceiling fallback ($0D=23, 23+10>32): fills slots 23..31 without touching slot 32
        setup_pose("Hover", 0x0C80, 0x1270)
        _, slot_cap, oam_cap = call_draw_gale(start_slot=23)
        self.assertEqual(slot_cap, 32)
        self.assertEqual(len(oam_cap), 9)
        self.assertEqual(h.get(0x0881), 0xF0, "Slot 32 Y must stay hidden at $F0")

    def test_p2_2_boarded_armored_gale_preserves_full_cloud_shield(self) -> None:
        h = self.make()
        self._init_combat(h)

        # Install real Region-B $0DBA84 OAMBH allocator
        def _alloc_b(harness: MidframeDmaHarness) -> None:
            nbytes = harness.cpu.a & 0xFF
            oambh = harness.get(0x0FE2) | (harness.get(0x0FE3) << 8)
            ptr = 0x0800 + oambh
            ext = 0x0A20 + (oambh >> 2)
            harness.put(0x0090, ptr & 0xFF)
            harness.put(0x0091, (ptr >> 8) & 0xFF)
            harness.put(0x0092, ext & 0xFF)
            harness.put(0x0093, (ext >> 8) & 0xFF)
            nxt = (oambh + nbytes) & 0xFFFF
            harness.put(0x0FE2, nxt & 0xFF)
            harness.put(0x0FE3, (nxt >> 8) & 0xFF)
            lo = harness.ram[harness.cpu.sp + 1]
            hi = harness.ram[harness.cpu.sp + 2]
            bk = harness.ram[harness.cpu.sp + 3]
            harness.cpu.sp = (harness.cpu.sp + 3) & 0xFFFF
            harness.cpu.pc = (((hi << 8) | lo) + 1) & 0xFFFF
            harness.cpu.k = bk

        h.stubs[0x0DBA84] = _alloc_b
        h.stubs[0x8DBA84] = _alloc_b

        puff_tiles = {0xA0, 0xA2, 0xA4}
        self._pin_manta(h, 0, 0x0C20, 0x1220)
        self._pin_manta(h, 1, 0x0CA0, 0x1280)
        h.put(tcm.MANTA_HP + 0, 5)
        h.put(tcm.MANTA_HP + 1, 4)
        h.put(tcm.MANTA_STATE + 0, 0)
        h.put(tcm.MANTA_STATE + 1, 0)
        h.put(tcm.MANTA_PUFF_MASK + 0, 0x00)
        h.put(tcm.MANTA_PUFF_MASK + 1, 0x07)
        h.put(tcm.MANTA_PAD_STATE, 2)
        h.put(tcm.MANTA_RIDE_STATE, 2)
        h.put(tcm.MANTA_BANK_SLIDE, 0)
        h.put(D8R5_BANK_THROW, 0)
        self._put16(h, tcm.LINK_X, 0x0C98)
        self._put16(h, tcm.LINK_Y, 0x1274)
        h.put(0x0024, 0)
        for i in range(6):
            h.put(tcm.MANTA_PUFF_MODE + i, 0)

        # First tick settles Gale's puff orbit positions around her front head
        self._put16(h, 0x0FE2, 0x01D0)
        self._tick(h, 1, frame=0x04)

        self._pin_manta(h, 0, 0x0C20, 0x1220)
        self._pin_manta(h, 1, 0x0CA0, 0x1280)
        h.put(tcm.MANTA_RIDE_STATE, 2)
        self._put16(h, tcm.LINK_X, 0x0C98)
        self._put16(h, tcm.LINK_Y, 0x1274)
        h.ram[0x0800:0x0880] = b"\xF0" * 0x80
        h.ram[0x09D0:0x0A00] = b"\xF0" * 0x30
        self._put16(h, 0x0FE2, 0x01D0)
        self._tick(h, 1, frame=0x04)

        ra = [e for e in self._read_oam(h, 0x0800, 0x0A20, 32) if e[3] in puff_tiles]
        rb = [e for e in self._read_oam(h, 0x09D0, 0x0A74, 12) if e[3] in puff_tiles]
        self.assertEqual(
            len(ra) + len(rb), 5,
            f"Boarded armored Gale must preserve all 5 cloud canopy OAMs (ra={len(ra)}, rb={len(rb)})",
        )
        self.assertLessEqual(len(rb), 1, f"BehindId=2 cap must hold at most 1 puff in Region B, got {len(rb)}")
        self.assertGreaterEqual(len(ra), 4, f"Overflow puffs must emit into Region A instead of dropping, got {len(ra)}")


if __name__ == "__main__":
    unittest.main()
