#!/usr/bin/env python3
"""Compiled 65816 CPU + static regression tests for the 2026-12-14 technical
progression & dialogue continuity audit fixes:

  1. Beat 25 Master Sword Pedestal (!Story_MasterSword = $20, bit 5 of $7EF3D6)
     no longer collides with !Story_VillageElderMet ($10, bit 4).
  2. D4Quest_GetZoraStage / D4Quest_HandleSeaZoraDialogue test
     !Crystal_D3_KalyxoCastle ($40), not D5 Glacia Estate ($04).
  3. Module05_LoadFile ($0281CD) & AbyssSpawnMenu_Select test bit 2
     (!Story_PendantQuest = $04) via AND/BEQ instead of whole-byte CMP #$04.
  4. FortuneTeller_PerformPseudoScience ($0DC851) tests bit 1
     (!Story_HallOfSecrets = $02) via AND/BNE instead of whole-byte CMP #$02.
  5. Tingle (Sprite_Tingle_TrackPlayer, Tingle_MapSales, Tingle_FortressSale)
     latches !SideQuest2_TingleMet ($20 in $7EF3D8) for the Journal row.

Usage:
  OOS_TEST_ROM=cand.sfc OOS_TEST_SYM=cand.sym python3 Tests/test_progression_dialogue_audit_fixes.py
These are LakeSNES CPU fixtures, not earned gameplay.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tests"))

from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from test_d3_prison_cpu import (  # noqa: E402
    SENTINEL_RTL,
    CpuMachine,
    parse_symbols,
    resolve_sym,
)

STORY_PROGRESS = 0x7EF3D6
STORY_MAKU_BIT = 0x02
STORY_IMPA_BIT = 0x04
STORY_ELDER_BIT = 0x10
STORY_MASTERSWORD_BIT = 0x20

CRYSTALS = 0x7EF37A
CRYSTAL_D5 = 0x04
CRYSTAL_D4 = 0x20
CRYSTAL_D3 = 0x40

PENDANTS = 0x7EF374
GAMESTATE = 0x7EF3C5
SAVED_WORLD = 0x7EF3CA
GOLDSTAR_OWNED = 0x7EF3A9
SIDEQUEST2 = 0x7EF3D8
TINGLE_MET_BIT = 0x20
TINGLE_MAPS = 0x7EF396
TINGLE_ID = 0x7EF397
RUPEES = 0x7EF360
DUNGEON_MAP_SET1 = 0x7EF368
ZORA_MASK_DONE = 0x7EF302


def _load_rom():
    rom_env = os.environ.get("OOS_TEST_ROM")
    if not rom_env:
        return None
    rom_path = Path(rom_env)
    sym_path = Path(os.environ.get("OOS_TEST_SYM", str(rom_path.with_suffix(".sym"))))
    return rom_path.read_bytes(), parse_symbols(sym_path)


class ProgressionDialogueAuditStaticTests(unittest.TestCase):
    def test_sram_master_sword_and_elder_bits_distinct(self) -> None:
        sram = (ROOT / "Core/sram.asm").read_text(encoding="utf-8")
        self.assertIn("!Story_VillageElderMet     = $10", sram)
        self.assertIn("!Story_MasterSword         = $20", sram)
        self.assertIn("!SideQuest2_TingleMet      = $20  ; bit 5 - Met Tingle / any map purchased", sram)


class ProgressionDialogueAuditCpuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        loaded = _load_rom()
        if loaded is None:
            raise unittest.SkipTest("Set OOS_TEST_ROM (and optionally OOS_TEST_SYM)")
        cls.rom, cls.labels = loaded
        cls.lib = load_lakesnes_lib()

    def _machine(self) -> CpuMachine:
        return CpuMachine(self.lib, self.rom, self.labels)

    def _sym(self, name: str) -> int:
        return resolve_sym(self.labels, name)

    # -- 1. Beat 25 Master Sword Pedestal vs VillageElderMet ---------------
    def test_01_beat25_pedestal_not_skipped_after_meeting_village_elder(self) -> None:
        prep = self._sym("Farore_Beat25Pedestal_Prep_Long")
        main = self._sym("Farore_Beat25Pedestal_Main_Long")
        slot = 4

        m = self._machine()
        try:
            m.put(GAMESTATE, 0x03)
            m.put(PENDANTS, 0x07)
            m.put(STORY_PROGRESS, STORY_ELDER_BIT)  # Act I Village Elder met ($10)
            m.put(0x0DD0 + slot, 0x09)
            pc, _ = m.run(prep, x=slot, db=0x30, p=0x30, long_return=True)
            self.assertEqual(pc, SENTINEL_RTL)
            self.assertEqual(m.get(0x0DD0 + slot), 0x09, "Farore should stay active")
            self.assertEqual(
                m.get(0x0D80 + slot),
                0x09,
                "VillageElderMet ($10) must NOT force PedestalDone ($0B)",
            )

            # Completing channel phase sets bit 5 ($20) while keeping bit 4 ($10)
            m.put(0x0D80 + slot, 0x0A)  # !FaroreAction_PedestalChan
            m.put(0x0DF0 + slot, 0x00)  # SprTimerA = 0
            m.put(0x7EF359, 0x04)       # Sword = Master Sword
            m.put(0x7EF3BC, 0x02)       # SwordStoryBlade
            pc, _ = m.run(main, x=slot, db=0x30, p=0x30, long_return=True)
            self.assertEqual(pc, SENTINEL_RTL)
            self.assertEqual(m.get(STORY_PROGRESS), STORY_ELDER_BIT | STORY_MASTERSWORD_BIT)
            self.assertEqual(m.get(0x0D80 + slot), 0x0B)
            self.assertEqual(m.get(0x7EF3BC), 0x04)

            # Once bit 5 ($20) IS set, Prep enters PedestalDone ($0B)
            m.put(0x0DD0 + slot, 0x09)
            m.put(0x0D80 + slot, 0x00)
            pc, _ = m.run(prep, x=slot, db=0x30, p=0x30, long_return=True)
            self.assertEqual(pc, SENTINEL_RTL)
            self.assertEqual(m.get(0x0D80 + slot), 0x0B)
        finally:
            m.close()

    # -- 2. D4 Sea/River Zora progression bitmask --------------------------
    def test_02_d4_zora_stage_uses_d3_bit40_not_d5_bit04(self) -> None:
        stage_fn = self._sym("D4Quest_GetZoraStage")
        dlg_fn = self._sym("D4Quest_HandleSeaZoraDialogue")
        show_msg = self._sym("Sprite_ShowSolicitedMessageIfPlayerFacing")

        cases = [
            (0x00, 0x00, 0, 0x01A4),
            (CRYSTAL_D5, 0x00, 0, 0x01A4),          # D5 alone must NOT count as D3
            (CRYSTAL_D3, 0x00, 1, 0x01A5),          # D3 Kalyxo Castle advances to stage 1
            (CRYSTAL_D3 | CRYSTAL_D4, 0x00, 2, 0x01A6),
            (CRYSTAL_D3 | CRYSTAL_D4, 0x01, 3, 0x01A6),
        ]
        for crystals, mask_done, exp_stage, exp_msg in cases:
            with self.subTest(crystals=hex(crystals), mask_done=mask_done):
                m = self._machine()
                try:
                    m.put(CRYSTALS, crystals)
                    m.put(ZORA_MASK_DONE, mask_done)
                    pc, _ = m.run(stage_fn, db=0x2C, p=0x30, long_return=True)
                    self.assertEqual(pc, SENTINEL_RTL)
                    self.assertEqual(m.cpu.a & 0xFF, exp_stage)

                    m.put(0x001B, 0x00)  # outdoors
                    m.put(0x008A, 0x1E)  # OW $1E River Zora Scout
                    pc, _ = m.run(
                        dlg_fn,
                        x=4,
                        db=0x2C,
                        p=0x30,
                        long_return=True,
                        stop_addrs={show_msg},
                    )
                    self.assertEqual(pc, show_msg)
                    got_msg = ((m.cpu.y & 0xFF) << 8) | (m.cpu.a & 0xFF)
                    self.assertEqual(got_msg, exp_msg)
                finally:
                    m.close()

    # -- 3. Module05_LoadFile ($0281CD) & AbyssSpawnMenu_Select bit 2 ------
    def test_03_hall_of_secrets_spawn_checks_bit04_only(self) -> None:
        abyss_sel = self._sym("AbyssSpawnMenu_Select")
        for story, expect_unlocked in (
            (0x00, False),
            (STORY_MAKU_BIT, False),
            (STORY_ELDER_BIT, False),
            (STORY_MAKU_BIT | STORY_ELDER_BIT, False),
            (STORY_MASTERSWORD_BIT, False),
            (STORY_IMPA_BIT, True),
            (STORY_MAKU_BIT | STORY_IMPA_BIT | STORY_ELDER_BIT, True),
        ):
            with self.subTest(story=hex(story)):
                m = self._machine()
                try:
                    m.put(STORY_PROGRESS, story)
                    pc, _ = m.run(
                        0x0281CD,
                        db=0x02,
                        p=0x30,
                        long_return=False,
                        stop_addrs={0x0281D5, 0x028208},
                        max_steps=16,
                    )
                    self.assertEqual(pc, 0x0281D5 if expect_unlocked else 0x028208)
                finally:
                    m.close()

                m2 = self._machine()
                try:
                    m2.put(SAVED_WORLD, 0x40)
                    m2.put(0x1CE8, 0x01)  # Start From Kalyxo
                    m2.put(STORY_PROGRESS, story)
                    m2.put(GOLDSTAR_OWNED, 0x00)
                    pc2, _ = m2.run(
                        abyss_sel,
                        db=0x02,
                        p=0x30,
                        long_return=True,
                        stop_addrs={0x0281ED, 0x028208},
                    )
                    self.assertEqual(pc2, 0x0281ED if expect_unlocked else 0x028208)
                    if expect_unlocked:
                        self.assertEqual(m2.cpu.x, 0x0184)
                finally:
                    m2.close()

    # -- 4. Fortune Teller Maku Tree gate ($0DC851) ------------------------
    def test_04_fortune_teller_checks_maku_bit02_only(self) -> None:
        for story, expect_past_maku in (
            (0x00, False),
            (STORY_ELDER_BIT, False),   # Village Elder met BEFORE Maku Tree -> still fortune $00EA!
            (STORY_IMPA_BIT, False),
            (STORY_MAKU_BIT, True),
            (STORY_MAKU_BIT | STORY_ELDER_BIT, True),
        ):
            with self.subTest(story=hex(story)):
                m = self._machine()
                try:
                    m.put(STORY_PROGRESS, story)
                    pc, _ = m.run(
                        0x0DC851,
                        db=0x0D,
                        p=0x30,
                        long_return=False,
                        stop_addrs={0x0DC859, 0x0DC860},
                        max_steps=16,
                    )
                    self.assertEqual(pc, 0x0DC860 if expect_past_maku else 0x0DC859)
                finally:
                    m.close()

    # -- 5. Tingle latches !SideQuest2_TingleMet ---------------------------
    def test_05_tingle_latches_journal_met_flag(self) -> None:
        sales_addr = self._sym("Tingle_MapSales")
        track_addr = self._sym("Sprite_Tingle_TrackPlayer")
        bank = sales_addr >> 16
        show_uncond = self._sym("Sprite_ShowMessageUnconditional")
        show_solicit = self._sym("Sprite_ShowSolicitedMessageIfPlayerFacing")
        slot = 2

        # 5a. Meeting Tingle ($018D talk returns C=1) sets !SideQuest2_TingleMet
        m0 = self._machine()
        try:
            def _talk_yes(mach: CpuMachine) -> None:
                mach.cpu.c = True

            m0.add_stub(show_solicit, "ShowSolicited", hook=_talk_yes)
            m0.put(SIDEQUEST2, 0x00)
            m0.put(0x0D80 + slot, 0x00)
            pc0, _ = m0.run(track_addr, x=slot, db=bank, p=0x30, long_return=False)
            self.assertEqual(pc0, (bank << 16) | 0x7000)
            self.assertEqual(m0.get(SIDEQUEST2) & TINGLE_MET_BIT, TINGLE_MET_BIT)
            self.assertEqual(m0.get(0x0D80 + slot), 0x03)
        finally:
            m0.close()

        # 5b. LW map purchase sets !SideQuest2_TingleMet
        m = self._machine()
        try:
            m.put(0x0FFF, 0x00)  # WORLDFLAG = Light World
            m.put(0x1CE8, 0x00)  # Yes
            m.put(TINGLE_ID, 0x00)
            m.put(TINGLE_MAPS, 0x00)
            m.put(SIDEQUEST2, 0x00)
            m.word(RUPEES, 100)
            m.word(DUNGEON_MAP_SET1, 0x0000)
            pc, _ = m.run(
                sales_addr,
                x=slot,
                db=bank,
                p=0x30,
                long_return=False,
                stop_addrs={show_uncond},
            )
            self.assertEqual(pc, show_uncond)
            self.assertEqual(((m.cpu.y & 0xFF) << 8) | (m.cpu.a & 0xFF), 0x018E)
            self.assertEqual(m.get(SIDEQUEST2) & TINGLE_MET_BIT, TINGLE_MET_BIT)
        finally:
            m.close()

        # 5c. Abyss Fortress map purchase sets !SideQuest2_TingleMet
        m2 = self._machine()
        try:
            m2.put(0x0FFF, 0x40)  # WORLDFLAG = Dark World / Abyss
            m2.put(0x1CE8, 0x00)
            m2.put(TINGLE_MAPS, 0x00)
            m2.put(SIDEQUEST2, 0x00)
            m2.word(RUPEES, 200)
            pc2, _ = m2.run(
                sales_addr,
                x=slot,
                db=bank,
                p=0x30,
                long_return=False,
                stop_addrs={show_uncond},
            )
            self.assertEqual(pc2, show_uncond)
            self.assertEqual(((m2.cpu.y & 0xFF) << 8) | (m2.cpu.a & 0xFF), 0x018E)
            self.assertEqual(m2.get(SIDEQUEST2) & TINGLE_MET_BIT, TINGLE_MET_BIT)
        finally:
            m2.close()

        # 5d. Insufficient rupees leaves SideQuest2 untouched
        m3 = self._machine()
        try:
            m3.put(0x0FFF, 0x40)  # WORLDFLAG = Dark World / Abyss (cost 150)
            m3.put(0x1CE8, 0x00)
            m3.put(TINGLE_MAPS, 0x00)
            m3.put(SIDEQUEST2, 0x00)
            m3.word(RUPEES, 50)
            pc3, _ = m3.run(
                sales_addr,
                x=slot,
                db=bank,
                p=0x30,
                long_return=False,
                stop_addrs={show_uncond},
            )
            self.assertEqual(pc3, show_uncond)
            self.assertEqual(((m3.cpu.y & 0xFF) << 8) | (m3.cpu.a & 0xFF), 0x018F)
            self.assertEqual(m3.get(SIDEQUEST2) & TINGLE_MET_BIT, 0x00)
        finally:
            m3.close()


if __name__ == "__main__":
    unittest.main()
