#!/usr/bin/env python3
"""Compiled 65816 LakeSNES proof suite for Kydrog D7 Boss + Farore Rescue ceremony."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_post_b1_progression_and_fixes as pb1  # noqa: E402
from test_bosses_sfx_polish import get_lakesnes_lib  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SCRATCH = Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/d7-kydrog-farore-20261124")

# WRAM / SRAM constants (from Core/symbols.asm & Core/sram.asm)
FRAME_CTR    = 0x001A
LINK_Y       = 0x0020
LINK_X       = 0x0022
INDOORS_SUB  = 0x0011
SPR_LAYER_P  = 0x00EE
SFX2         = 0x012E
SFX3         = 0x012F
BOSS_FLAG    = 0x0403
DUNGEON_ID   = 0x040C
SPR_Y        = 0x0D00
SPR_X        = 0x0D10
SPR_YH       = 0x0D20
SPR_XH       = 0x0D30
SPR_YSPEED   = 0x0D40
SPR_XSPEED   = 0x0D50
SPR_ACTION   = 0x0D80
SPR_FRAME    = 0x0D90
SPR_MISCB    = 0x0DB0  # !KydrogPhase
SPR_STATE    = 0x0DD0
SPR_MISCC    = 0x0DE0  # !ConsecutiveHits
SPR_TIMERA   = 0x0DF0
SPR_NBROAM   = 0x0E40
SPR_HEALTH   = 0x0E50
SPR_MISCD    = 0x0E90
SPR_MISCE    = 0x0EB0  # !D7Farore_BeatIdx
SPR_MISCF    = 0x0EC0  # !D7Farore_DepartTmr / !KydrogRescueStage
SPR_MISCG    = 0x0ED0  # !D7Farore_LiftY / Kydrog freeze flag
SPR_TIMERD   = 0x0EE0
SPR_HEIGHT   = 0x0F70
SPR_FLASH    = 0x0B89
SPR_DEFL     = 0x0CAA

ANCILLA_TYPE = 0x0C4A
ANCILLA_YL   = 0x0BFA
ANCILLA_XL   = 0x0C04
ANCILLA_YH   = 0x0C0E
ANCILLA_XH   = 0x0C18

CRYSTALS     = 0x7EF37A
GAME_STATE   = 0x7EF3C5


def find_compiled_artifacts() -> tuple[Path, Path]:
    env_rom = os.environ.get("OOS_D7_COMPILED_ROM")
    env_sym = os.environ.get("OOS_D7_COMPILED_SYM")
    if env_rom and env_sym:
        return Path(env_rom), Path(env_sym)
    for stem in ("d7_kydrog_farore_proto", "d7_base_compiled"):
        sfc = SCRATCH / f"{stem}.sfc"
        sym = SCRATCH / f"{stem}.sym"
        if sfc.is_file() and sym.is_file():
            return sfc, sym
    raise FileNotFoundError("Compiled D7 ROM/sym not found in scratch; set OOS_D7_COMPILED_ROM/SYM")


class D7KydrogFaroreCompiledTests(unittest.TestCase):
    """Execute real assembled 65816 code for Kydrog 3-phase boss & D7 Farore rescue."""

    @classmethod
    def setUpClass(cls):
        cls.lib = get_lakesnes_lib()
        try:
            rom_path, sym_path = find_compiled_artifacts()
        except FileNotFoundError as exc:
            raise unittest.SkipTest(str(exc))
        cls.rom_bytes = rom_path.read_bytes()
        cls.labels = pb1.parse_wla_symbols(sym_path)

    def _cpu(self) -> pb1.FullRomCpu:
        cpu = pb1.FullRomCpu(self.lib, self.rom_bytes, self.labels)
        # Stub external audio / kill-friends / OAM-draw / message routines we observe cleanly.
        cpu.add_rtl_stub(0x0DBB8A, "SpriteSFX_QueueSFX3WithPan")
        cpu.add_rtl_stub(0x09EF56, "Sprite_KillFriends")
        cpu.add_rtl_stub(0x05DF75, "SpriteDraw_Tabulated_player_deferred")
        cpu.add_rtl_stub(0x05E219, "Sprite_ShowMessageUnconditional")
        cpu.add_rtl_stub(0x0DCE5F, "SpriteDraw_Maiden")
        return cpu

    def test_symbol_bank_placement_and_hooks(self):
        # Expanded Farore rescue lives in Bank $2E ($2EB000..$2EB3FF)
        for name in ("D7Farore_Spawn", "D7Farore_Upload", "D7Farore_Draw", "D7Farore_Speech", "D7Farore_Stage7Gate", "D7Farore_BeatMsgTable"):
            addr = self.labels.get(f"Oracle_{name}") or self.labels.get(name)
            self.assertIsNotNone(addr, f"Missing symbol {name}")
            self.assertTrue(0x2EB000 <= addr < 0x2EB400, f"{name} at ${addr:06X} outside $2EB000..$2EB3FF")

        # Expanded Kydrog logic lives in Bank $30 ($30F800..$30FFFF)
        for name in ("KydrogBoss_CheckIfDeadLong", "KydrogBoss_FaroreInterventionLong", "KydrogBoss_DeathSpiritLong"):
            addr = self.labels.get(f"Oracle_{name}") or self.labels.get(name)
            self.assertIsNotNone(addr, f"Missing symbol {name}")
            self.assertTrue(0x30F800 <= addr < 0x310000, f"{name} at ${addr:06X} outside $30F800..$30FFFF")

        # Stage 7 hook at $1ECF24 -> JML D7Farore_Stage7Gate : NOP
        pc_stage7 = (0x1E * 0x8000) + (0xCF24 - 0x8000)
        self.assertEqual(self.rom_bytes[pc_stage7], 0x5C)  # JML
        self.assertEqual(self.rom_bytes[pc_stage7 + 4], 0xEA)  # NOP

        # ParseText_SetWindowType hook at $0EC65D -> JML D7Farore_WindowType : NOP
        pc_win = (0x0E * 0x8000) + (0xC65D - 0x8000)
        self.assertEqual(self.rom_bytes[pc_win], 0x5C)  # JML
        self.assertEqual(self.rom_bytes[pc_win + 4], 0xEA)  # NOP

        win_addr = self.labels.get("Oracle_D7Farore_WindowType") or self.labels.get("D7Farore_WindowType")
        self.assertIsNotNone(win_addr, "Missing symbol D7Farore_WindowType")
        self.assertTrue(0x2EB000 <= win_addr < 0x2EB400, f"D7Farore_WindowType at ${win_addr:06X} outside $2EB000..$2EB3FF")

        # Default message table contains ONLY temporary $0138 + $FFFF terminator (no unapproved canon prose)
        tbl_snes = self.labels.get("Oracle_D7Farore_BeatMsgTable") or self.labels["D7Farore_BeatMsgTable"]
        tbl_pc = ((tbl_snes >> 16) & 0x7F) * 0x8000 + (tbl_snes & 0x7FFF)
        msg0 = int.from_bytes(self.rom_bytes[tbl_pc:tbl_pc + 2], "little")
        msg1 = int.from_bytes(self.rom_bytes[tbl_pc + 2:tbl_pc + 4], "little")
        self.assertEqual(msg0, 0x0138)
        self.assertEqual(msg1, 0xFFFF)

    def test_kydrog_three_phases_anti_kill_through_and_zp_safety(self):
        cpu = self._cpu()
        try:
            slot = 3
            cpu.put(0x007A, 0xA5)  # Sentinel pretending Goldstar active timer
            cpu.put(0x00AC, 0x5A)  # Sentinel in former !ConsecutiveHits ZP slot
            cpu.put(SPR_STATE + slot, 0x09)
            cpu.put(SPR_MISCB + slot, 0x00)  # Phase 0
            cpu.put(SPR_MISCC + slot, 0x09)
            cpu.put(SPR_HEALTH + slot, 0xA0)

            # High HP stays Phase 0
            cpu.call("KydrogBoss_CheckIfDeadLong", x=slot)
            self.assertEqual(cpu.get(SPR_MISCB + slot), 0x00)
            self.assertEqual(cpu.get(SPR_HEALTH + slot), 0xA0)

            # Lethal burst down to negative wrapped $FD triggers Phase 0->1 WITHOUT skipping!
            cpu.put(SPR_HEALTH + slot, 0xFD)
            cpu.call("KydrogBoss_CheckIfDeadLong", x=slot)
            self.assertEqual(cpu.get(SPR_MISCB + slot), 0x01)
            self.assertEqual(cpu.get(SPR_HEALTH + slot), 0x80)
            self.assertEqual(cpu.get(SPR_ACTION + slot), 0x07)  # Taunt
            self.assertEqual(cpu.get(SPR_TIMERD + slot), 0x48)
            self.assertEqual(cpu.get(SPR_STATE + slot), 0x09)
            self.assertIn("SpriteSFX_QueueSFX3WithPan", cpu.stub_hits)

            # Phase 1 dropped cleanly to $00 also triggers Phase 1->2 Farore Intervention ($0D) WITHOUT dying!
            cpu.put(SPR_HEALTH + slot, 0x00)
            cpu.put(SPR_ACTION + slot, 0x01)
            cpu.call("KydrogBoss_CheckIfDeadLong", x=slot)
            self.assertEqual(cpu.get(SPR_MISCB + slot), 0x02)
            self.assertEqual(cpu.get(SPR_HEALTH + slot), 0x80)
            self.assertEqual(cpu.get(SPR_ACTION + slot), 0x0D)  # KydrogBoss_FaroreIntervention
            self.assertEqual(cpu.get(SPR_TIMERD + slot), 0x78)
            self.assertEqual(cpu.get(SPR_STATE + slot), 0x09)
            self.assertTrue(cpu.get(SPR_NBROAM + slot) & 0x80)  # Harmless bit set
            self.assertTrue(cpu.get(SPR_DEFL + slot) & 0x04)    # Impervious bit set
            self.assertEqual(cpu.get(SFX3), 0x2A)

            # ZP $7A and $AC untouched across all phase logic!
            self.assertEqual(cpu.get(0x007A), 0xA5)
            self.assertEqual(cpu.get(0x00AC), 0x5A)
        finally:
            cpu.close()

    def test_kydrog_farore_intervention_sparkles_and_restore(self):
        cpu = self._cpu()
        try:
            slot = 2
            cpu.put(SPR_STATE + slot, 0x09)
            cpu.put(SPR_ACTION + slot, 0x0D)
            cpu.put(SPR_TIMERD + slot, 0x40)  # mod 8 == 0 -> emit sparkle
            cpu.put(SPR_MISCD + slot, 0x00)
            cpu.put(SPR_NBROAM + slot, 0x80)
            cpu.put(SPR_DEFL + slot, 0x84)
            # Test Link Y crossing 256-pixel boundary ($0102 + signed -8 = $00FA)
            cpu.put(FRAME_CTR, 0x00)  # index 0: OffY=$F8 (-8), OffX=$FC (-4)
            cpu.word(LINK_Y, 0x0102)
            cpu.word(LINK_X, 0x0080)
            cpu.put(SPR_LAYER_P, 0x00)

            cpu.call("KydrogBoss_FaroreInterventionLong", x=slot)
            self.assertEqual(cpu.get(SPR_XSPEED + slot), 0x00)
            self.assertEqual(cpu.get(SPR_YSPEED + slot), 0x00)
            self.assertEqual(cpu.get(SPR_FRAME + slot), 0x0C)
            self.assertEqual(cpu.get(SPR_MISCD + slot), 0x01)
            # Ancilla $3C allocated at slot 9 with signed-wrapped coords ($00FA, $007C)
            self.assertEqual(cpu.get(ANCILLA_TYPE + 9), 0x3C)
            y_hi = cpu.get(ANCILLA_YH + 9)
            y_lo = cpu.get(ANCILLA_YL + 9)
            x_hi = cpu.get(ANCILLA_XH + 9)
            x_lo = cpu.get(ANCILLA_XL + 9)
            self.assertEqual((y_hi << 8) | y_lo, 0x00FA)
            self.assertEqual((x_hi << 8) | x_lo, 0x007C)

            # When SprTimerD hits 0 -> clears harmless/impervious & enters WalkState ($01)
            cpu.put(SPR_TIMERD + slot, 0x00)
            cpu.call("KydrogBoss_FaroreInterventionLong", x=slot)
            self.assertEqual(cpu.get(SPR_ACTION + slot), 0x01)
            self.assertEqual(cpu.get(SPR_NBROAM + slot) & 0x80, 0)
            self.assertEqual(cpu.get(SPR_DEFL + slot) & 0x04, 0)
            self.assertEqual(cpu.get(SFX3), 0x1B)
        finally:
            cpu.close()

    def test_kydrog_death_spirit_rise_and_crystal_commit(self):
        cpu = self._cpu()
        try:
            slot = 1
            # Phase 2 death -> enters Action $09 with SprTimerA=$60 and keeps SprState=$09
            cpu.put(SPR_STATE + slot, 0x09)
            cpu.put(SPR_MISCB + slot, 0x02)
            cpu.put(SPR_HEALTH + slot, 0x00)
            cpu.call("KydrogBoss_CheckIfDeadLong", x=slot)
            self.assertEqual(cpu.get(SPR_ACTION + slot), 0x09)
            self.assertEqual(cpu.get(SPR_STATE + slot), 0x09)
            self.assertEqual(cpu.get(SPR_TIMERA + slot), 0x60)

            # Tick while rising (< $48 & even timer -> +2 height & spirit sparkle every 8 frames)
            cpu.put(SPR_TIMERA + slot, 0x40)
            cpu.put(SPR_Y + slot, 0x50)
            cpu.put(SPR_YH + slot, 0x00)
            cpu.put(SPR_X + slot, 0x78)
            cpu.put(SPR_XH + slot, 0x00)
            cpu.put(SPR_HEIGHT + slot, 0x04)
            cpu.call("KydrogBoss_DeathSpiritLong", x=slot)
            self.assertEqual(cpu.get(SPR_STATE + slot), 0x09)
            self.assertEqual(cpu.get(SPR_HEIGHT + slot), 0x06)
            self.assertEqual(cpu.get(ANCILLA_TYPE + 9), 0x3C)

            # When SprTimerA reaches 0 -> hands off to vanilla explosion ($0DD0 = 4, SprTimerA = $E0)
            cpu.put(SPR_TIMERA + slot, 0x00)
            cpu.call("KydrogBoss_DeathSpiritLong", x=slot)
            self.assertEqual(cpu.get(SPR_STATE + slot), 0x04)
            self.assertEqual(cpu.get(SPR_TIMERA + slot), 0xE0)
            self.assertEqual(cpu.get(SPR_FRAME + slot), 0x00)

            # D7CrystalCommit updates GameState -> $03 only in D7 ($040C == $18)
            cpu.put(DUNGEON_ID, 0x18)
            cpu.put(CRYSTALS, 0x00)
            cpu.put(GAME_STATE, 0x02)
            cpu.call("KydrogBoss_D7CrystalCommit", a=0x08, x=0x0C)
            self.assertEqual(cpu.get(CRYSTALS), 0x08)
            self.assertEqual(cpu.get(GAME_STATE), 0x03)
        finally:
            cpu.close()

    def test_farore_rescue_draw_speech_and_stage7_departure(self):
        cpu = self._cpu()
        try:
            slot = 4
            # Non-D7 draw falls straight through to SpriteDraw_Maiden
            cpu.put(DUNGEON_ID, 0x10)
            cpu.call("D7Farore_Draw", x=slot)
            self.assertIn("SpriteDraw_Maiden", cpu.stub_hits)

            # D7 draw with Stage 5 speaking gesture ($11!=0, frame bit $10) selects D7Farore_Oam_Speak
            # and syncs SprHeight ($0F70) from LiftY without mutating SprY/SprYH
            cpu.stub_hits.clear()
            cpu.put(DUNGEON_ID, 0x18)
            cpu.put(SPR_ACTION + slot, 0x05)
            cpu.put(INDOORS_SUB, 0x01)
            cpu.put(SPR_MISCD + slot, 0x10)
            cpu.put(SPR_MISCG + slot, 0x06)  # +6 lift synced to SprHeight for Sprite_PrepOAMCoord
            cpu.put(SPR_HEIGHT + slot, 0x00)
            cpu.put(SPR_Y + slot, 0x80)
            cpu.put(SPR_YH + slot, 0x00)
            cpu.call("D7Farore_Draw", x=slot)
            self.assertIn("SpriteDraw_Tabulated_player_deferred", cpu.stub_hits)
            self.assertEqual(cpu.get16(0x0008), self.labels["Oracle_D7Farore_Oam_Speak"] & 0xFFFF)
            self.assertEqual(cpu.get(SPR_HEIGHT + slot), 0x06)
            self.assertEqual(cpu.get(SPR_Y + slot), 0x80)
            self.assertEqual(cpu.get(SPR_YH + slot), 0x00)

            # D7Farore_Speech beat 0 ($0138) then beat 1 ($FFFF -> arms Stage 7)
            # Call at the $1ECEEB Bank $1E hook site so Bank $1E RTS returns to $1E:7000.
            cpu.stub_hits.clear()
            cpu.put(DUNGEON_ID, 0x18)
            cpu.put(SPR_ACTION + slot, 0x05)
            cpu.put(SPR_MISCE + slot, 0x00)
            cpu.call(0x1ECEEB, x=slot, long_call=False)
            self.assertIn("Sprite_ShowMessageUnconditional", cpu.stub_hits)
            self.assertEqual(cpu.get(SPR_MISCE + slot), 0x01)
            self.assertEqual(cpu.get(SPR_ACTION + slot), 0x05)  # Holds stage 5 for terminator

            cpu.stub_hits.clear()
            cpu.call(0x1ECEEB, x=slot, long_call=False)
            self.assertNotIn("Sprite_ShowMessageUnconditional", cpu.stub_hits)
            self.assertEqual(cpu.get(SPR_ACTION + slot), 0x07)
            self.assertEqual(cpu.get(SPR_MISCF + slot), 0x30)
            self.assertEqual(cpu.get(SFX3), 0x2A)

            # D7Farore_Stage7Gate counts down & spawns Ancilla $3C alternating Link and lifted Farore coords
            cpu.stub_hits.clear()
            cpu.put(SPR_LAYER_P, 0x01)
            cpu.word(LINK_Y, 0x0140)
            cpu.word(LINK_X, 0x0090)
            cpu.put(SPR_Y + slot, 0x10)
            cpu.put(SPR_YH + slot, 0x01)
            cpu.put(SPR_X + slot, 0x78)
            cpu.put(SPR_XH + slot, 0x00)
            cpu.put(SPR_MISCF + slot, 0x29)  # -> decrements to $28 (bit 3 set -> at_link, divisible by 4)
            cpu.put(SPR_MISCG + slot, 0x00)
            cpu.call(0x1ECF24, x=slot, long_call=False)
            self.assertEqual(cpu.get(SPR_MISCF + slot), 0x28)
            self.assertEqual(cpu.get(SPR_MISCG + slot), 0x01)
            self.assertEqual(cpu.get(ANCILLA_TYPE + 9), 0x3C)
            self.assertEqual((cpu.get(ANCILLA_YH + 9) << 8) | cpu.get(ANCILLA_YL + 9), 0x0140)
            self.assertEqual((cpu.get(ANCILLA_XH + 9) << 8) | cpu.get(ANCILLA_XL + 9), 0x0090)

            # DepartTmr $21 -> $20 (bit 3 clear -> at lifted Farore coords SprY - LiftY, SprX)
            cpu.put(SPR_MISCG + slot, 0x04)
            cpu.put(SPR_MISCF + slot, 0x21)
            cpu.call(0x1ECF24, x=slot, long_call=False)
            self.assertEqual(cpu.get(SPR_MISCF + slot), 0x20)
            self.assertEqual(cpu.get(SPR_MISCG + slot), 0x05)  # incremented on $20 % 4 == 0
            self.assertEqual(cpu.get(ANCILLA_TYPE + 8), 0x3C)
            self.assertEqual((cpu.get(ANCILLA_YH + 8) << 8) | cpu.get(ANCILLA_YL + 8), 0x010B)  # $0110 - 5
            self.assertEqual((cpu.get(ANCILLA_XH + 8) << 8) | cpu.get(ANCILLA_XL + 8), 0x0078)

            # At timer 0 -> advances Stage 7 -> Stage 8 ($0D80 = 8 KickOutOfDungeon)
            cpu.put(SPR_MISCF + slot, 0x00)
            cpu.call(0x1ECF24, x=slot, long_call=False)
            self.assertEqual(cpu.get(SPR_ACTION + slot), 0x08)

            # Non-D7 Stage 7 preserves vanilla GoodLuckKid flow ($1CE8 == 0 -> msg $0139 + INC $0D80)
            cpu.stub_hits.clear()
            cpu.put(DUNGEON_ID, 0x10)
            cpu.put(SPR_ACTION + slot, 0x07)
            cpu.put(0x1CE8, 0x00)
            cpu.call(0x1ECF24, x=slot, long_call=False)
            self.assertIn("Sprite_ShowMessageUnconditional", cpu.stub_hits)
            self.assertEqual(cpu.get(SPR_ACTION + slot), 0x08)
        finally:
            cpu.close()

    def _sym(self, name: str) -> int:
        addr = self.labels.get(f"Oracle_{name}") or self.labels.get(name)
        if addr is None:
            self.skipTest(f"{name} not in this build")
        return addr

    def test_kydrog_bounce_sets_hop_and_speed_in_every_phase(self):
        # Phase 0 used to inherit $08/$09 from the draw (OAM priority bits) and
        # other sprites, so its hops were erratic. Every phase now sets both.
        cpu = self._cpu()
        try:
            cpu.add_rtl_stub(self._sym("Sprite_BounceTowardPlayer"), "Sprite_BounceTowardPlayer")
            slot = 3
            for phase, want in ((0, (0x0C, 0x18)), (1, (0x10, 0x20)), (2, (0x14, 0x28))):
                cpu.put(SPR_MISCB + slot, phase)
                cpu.put(0x0008, 0x30)  # leftover OAM priority bits
                cpu.put(0x0009, 0xFF)  # leftover scratch from another sprite
                cpu.call(self._sym("BounceBasedOnPhase"), x=slot, long_call=False)
                self.assertEqual((cpu.get(0x0008), cpu.get(0x0009)), want, f"phase {phase}")
            self.assertIn("Sprite_BounceTowardPlayer", cpu.stub_hits)
        finally:
            cpu.close()

    def test_kydrog_too_close_check_is_symmetric(self):
        # $0FB5 = |dy| and $0F = signed dx from Sprite_DirectionToFacePlayer.
        # The old check compared signed bytes and only fired below-right.
        cpu = self._cpu()
        try:
            target = self._sym("Kydrog_LinkWithin32")
            cases = [
                (0x10, 0x10, True), (0x10, 0xF0, True),   # right / left, close
                (0x1F, 0xE1, True),                        # left edge, close
                (0x10, 0xD0, False), (0x30, 0x00, False),  # far on x / far on y
                (0x20, 0x00, False),                       # exactly 32 px is not close
            ]
            for abs_dy, dx, close in cases:
                cpu.put(0x0FB5, abs_dy)
                cpu.put(0x000F, dx)
                cpu.call(target, x=1, long_call=False)
                self.assertEqual(not cpu.cpu.c, close, f"|dy|={abs_dy:#x} dx={dx:#x}")
        finally:
            cpu.close()

    def test_kydrog_movement_checks_walls_and_abscond_returns_to_walk(self):
        # DoMovement calls Sprite_BounceFromTileCollision right after the hop.
        start = self._sym("KydrogBoss_DoMovement")
        bounce = self._sym("Sprite_BounceFromTileCollision")
        pc = ((start >> 16) & 0x7F) * 0x8000 + (start & 0x7FFF)
        body = self.rom_bytes[pc:pc + 48]
        jsl = bytes([0x22, bounce & 0xFF, (bounce >> 8) & 0xFF, (bounce >> 16) & 0xFF])
        jsl_hi = bytes([0x22, bounce & 0xFF, (bounce >> 8) & 0xFF, ((bounce >> 16) | 0x80) & 0xFF])
        self.assertTrue(jsl in body or jsl_hi in body, "DoMovement must JSL Sprite_BounceFromTileCollision")

        cpu = self._cpu()
        try:
            slot = 5
            cpu.put(SPR_ACTION + slot, 0x0C)
            cpu.put(0x0050, 0x11)  # direct page bytes the old Abscond corrupted
            cpu.put(0x0040, 0x22)
            cpu.call(self._sym("KydrogBoss_Abscond"), x=slot, long_call=False)
            self.assertEqual(cpu.get(SPR_ACTION + slot), 0x01)
            self.assertEqual((cpu.get(0x0050), cpu.get(0x0040)), (0x11, 0x22))
        finally:
            cpu.close()

    def test_d7_farore_window_type_forces_framed_box_only_in_d7(self):
        cpu = self._cpu()
        try:
            # Set up 24-bit pointer at DP $04..$06 -> WRAM $7E:2000 containing [W:02] payload byte ($02)
            cpu.word(0x0004, 0x2000)
            cpu.put(0x0006, 0x7E)
            cpu.put(0x7E2010, 0x02)

            # Case 1: D7 ($040C == $18) + Farore rescue ($1CF0/$1CF1 == $0138) forces bordered window $00
            cpu.put(DUNGEON_ID, 0x18)
            cpu.word(0x1CF0, 0x0138)
            cpu.put(0x1CD4, 0xFF)
            cpu.word(0x1CDD, 0x0000)
            cpu.call(0x0EC65D, y=0x0010, db=0x0E, long_call=False, m8=True, x8=False)
            self.assertEqual(cpu.get(0x1CD4), 0x00)
            self.assertEqual(cpu.get16(0x1CDD), 0x0011)
            self.assertTrue(cpu.cpu.mf)
            self.assertFalse(cpu.cpu.xf)

            # Case 2: D7 ($040C == $18) + different message ($0139) preserves $02 from stream
            cpu.word(0x1CF0, 0x0139)
            cpu.put(0x1CD4, 0xFF)
            cpu.call(0x0EC65D, y=0x0010, db=0x0E, long_call=False, m8=True, x8=False)
            self.assertEqual(cpu.get(0x1CD4), 0x02)
            self.assertEqual(cpu.get16(0x1CDD), 0x0011)

            # Case 3: Non-D7 ($040C == $16) + msg $0138 preserves $02 from stream
            cpu.put(DUNGEON_ID, 0x16)
            cpu.word(0x1CF0, 0x0138)
            cpu.put(0x1CD4, 0xFF)
            cpu.call(0x0EC65D, y=0x0010, db=0x0E, long_call=False, m8=True, x8=False)
            self.assertEqual(cpu.get(0x1CD4), 0x02)
            self.assertEqual(cpu.get16(0x1CDD), 0x0011)
        finally:
            cpu.close()


if __name__ == "__main__":
    unittest.main()
