#!/usr/bin/env python3
"""Compiled 65816 (LakeSnes) unit tests for Abyss First Visit Wave 2 gates.

Exercises real assembled code from:
  - Sprites/NPCs/eon_owl.asm: $50 Forest of Dreams Owl gate
      * requires MoonPearl != 0
      * despawns when Sword >= 1
      * despawns when EonOwlFlags & !EonOwl_SwordTalked != 0
      * hides while !CurrentMask == #$05 (Minish)
      * drops !GirlMakuArea ($5A) from the intro cue gate/flag
      * talking on $50 sets !EonOwl_SwordTalked and shows msg $00E6
  - Sprites/NPCs/maku_tree.asm: Girl Maku right-hand stair talk-band guard
      * skips GirlMaku_TryTalk when dx >= +16 (stair contact cell dx=+16..+31)
      * preserves front/left talk band (dx in [-68, +15], dy in [-72, +19])
      * leaves GirlMaku_BlockLink push-out box ([-56, +55] x [-60, +7]) untouched

Zero writes to shared Roms/ or .yazeproj/rom.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_str01_abyss_intro_return as str01  # noqa: E402


class TestAbyssFirstVisitGates(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lib = str01.get_lakesnes_lib()
        if cls.lib is None:
            raise unittest.SkipTest("LakeSnes C CPU source not found")
        if str01.find_asar() is None:
            raise unittest.SkipTest("asar binary not found")
        cls.rom, cls.labels = str01._build_str01_rom()

    def make(self) -> str01.Str01Harness:
        return str01.Str01Harness(self.lib, self.rom, self.labels)

    def _setup_girl_maku(self, h: str01.Str01Harness, slot: int = 3) -> None:
        h.put(str01.AREA_INDEX, str01.GIRL_MAKU_AREA)
        h.put(str01.SPR_STATE + slot, 0x09)
        h.put(str01.SPR_FLOOR + slot, 0x00)
        h.put(str01.LINK_FLOOR, 0x00)
        h.set_spr_pos(slot, 0x0200, 0x0200)
        h.put(str01.MODE, 0x09)
        h.put(str01.SAVED_WORLD, 0x00)
        h.put(str01.SWORD, 0x00)

    def test_eon_owl_50_gate_requires_pearl_and_hides_when_minish_sword_or_talked(self) -> None:
        slot = 5
        cases = [
            # (pearl, sword, flags, mask, expected_spr_state, label)
            (0x00, 0x00, 0x00, 0x06, 0x00, "no pearl -> hidden"),
            (0x01, 0x00, 0x00, 0x06, 0x09, "pearl + GBC link -> spawns"),
            (0x01, 0x00, 0x00, 0x00, 0x09, "pearl + normal link -> spawns"),
            (0x01, 0x00, 0x00, 0x05, 0x00, "pearl + Minish -> hidden"),
            (0x01, 0x01, 0x00, 0x06, 0x00, "sword >= 1 -> despawns"),
            (0x01, 0x02, 0x00, 0x06, 0x00, "sword lv2 -> despawns"),
            (0x01, 0x00, str01.EON_OWL_SWORD_TALKED, 0x06, 0x00, "already talked -> despawns"),
        ]
        for pearl, sword, flags, mask, want, label in cases:
            with self.subTest(label=label):
                h = self.make()
                self.addCleanup(h.close)
                h.put(str01.AREA_INDEX, 0x50)
                h.put(str01.MOON_PEARL, pearl)
                h.put(str01.SWORD, sword)
                h.put(str01.EON_OWL_FLAGS, flags)
                h.put(str01.CURRENT_MASK, mask)
                h.put(str01.SPR_STATE + slot, 0x09)
                h.call_jsl("Sprite_EonOwl_Prep", x=slot, db=0x14)
                self.assertEqual(h.get(str01.SPR_STATE + slot), want)

    def test_eon_owl_50_talk_sets_flag_and_5a_is_dropped(self) -> None:
        slot = 5

        # $5A is no longer gated by the $50 intro owl cue.
        h = self.make()
        self.addCleanup(h.close)
        h.put(str01.AREA_INDEX, str01.GIRL_MAKU_AREA)
        h.put(str01.MOON_PEARL, 0x00)
        h.put(str01.SWORD, 0x01)
        h.put(str01.EON_OWL_FLAGS, str01.EON_OWL_SWORD_TALKED)
        h.put(str01.CURRENT_MASK, 0x05)
        h.put(str01.SPR_STATE + slot, 0x09)
        h.call_jsl("Sprite_EonOwl_Prep", x=slot, db=0x14)
        self.assertEqual(h.get(str01.SPR_STATE + slot), 0x09)

        # Talking on $5A does NOT set EonOwl_SwordTalked.
        h = self.make()
        self.addCleanup(h.close)
        h.put(str01.AREA_INDEX, str01.GIRL_MAKU_AREA)
        h.put(str01.SPR_STATE + slot, 0x09)
        h.put(str01.SPR_ACTION + slot, 0x01)
        h.call_jsl("Sprite_EonOwl_Long", x=slot, db=0x14)
        self.assertEqual(h.messages, [0x00E6])
        self.assertEqual(h.get(str01.EON_OWL_FLAGS), 0x00)

        # EonOwl_Idle requires normal overworld play (MODE=$09, SUBMODE=$00;
        # EonOwl_CarrySetIfLinkFree from 128abe0e6 / scawful OK 2026-12-09).
        for mode, submode, label in (
            (0x00, 0x00, "non-overworld mode $00 stays idle"),
            (0x0F, 0x00, "door spotlight mode $0F stays idle"),
            (0x09, 0x01, "overworld transition submode $01 stays idle"),
        ):
            with self.subTest(label=label):
                h = self.make()
                self.addCleanup(h.close)
                h.put(str01.AREA_INDEX, 0x50)
                h.put(str01.MODE, mode)
                h.put(str01.SUBMODE, submode)
                h.put(str01.MOON_PEARL, 0x01)
                h.put(str01.SPR_STATE + slot, 0x09)
                h.put(str01.SPR_ACTION + slot, 0x00)
                h.set_spr_pos(slot, 0x0200, 0x0200)
                h.set_link_pos(0x0210, 0x0210)
                h.call_jsl("Sprite_EonOwl_Long", x=slot, db=0x14)
                self.assertEqual(h.get(str01.SPR_ACTION + slot), 0x00)
                self.assertEqual(h.messages, [])

        # Talking on $50 sets EonOwl_SwordTalked ($02), shows $00E6, and enters fly-away ($02).
        h = self.make()
        self.addCleanup(h.close)
        h.put(str01.AREA_INDEX, 0x50)
        h.put(str01.MODE, 0x09)
        h.put(str01.SUBMODE, 0x00)
        h.put(str01.MOON_PEARL, 0x01)
        h.put(str01.SPR_STATE + slot, 0x09)
        h.put(str01.SPR_ACTION + slot, 0x00)
        h.set_spr_pos(slot, 0x0200, 0x0200)
        h.set_link_pos(0x0210, 0x0210)
        h.call_jsl("Sprite_EonOwl_Long", x=slot, db=0x14)
        self.assertEqual(h.get(str01.SPR_ACTION + slot), 0x01)
        h.call_jsl("Sprite_EonOwl_Long", x=slot, db=0x14)
        self.assertEqual(h.messages, [0x00E6])
        self.assertEqual(h.get(str01.EON_OWL_FLAGS) & str01.EON_OWL_SWORD_TALKED, str01.EON_OWL_SWORD_TALKED)
        self.assertEqual(h.get(str01.SPR_TIMERA + slot), 0xC0)
        self.assertEqual(h.get(str01.SPR_ACTION + slot), 0x02)

    def test_girl_maku_stair_talk_guard_and_untouched_push_box(self) -> None:
        slot = 3
        # Talk band X: [-68, +15] talks; dx >= +16 (stair contact cell +16..+31) skips TryTalk.
        for dx, feet_dy, want in (
            (-69, 16, []),
            (-68, 16, [0x0233]),
            (0, 16, [0x0233]),
            (15, 16, [0x0233]),
            (15, 19, [0x0233]),
            (16, 16, []),   # stair west edge
            (16, 19, []),   # stair top-overlap edge
            (24, 16, []),   # stair center
            (31, 16, []),   # stair east edge
            (55, 16, []),
            (67, 16, []),
            (16, 10, []),   # right-hand side above stair
        ):
            with self.subTest(dx=dx, feet_dy=feet_dy):
                h = self.make()
                self.addCleanup(h.close)
                self._setup_girl_maku(h, slot=slot)
                h.set_link_pos(0x0200 + dx - 8, 0x0200 + feet_dy - 16)
                h.put(str01.JOY_NEW_A, 0x80)
                h.call_jsr("GirlMaku_Interact", bank=0x30, x=slot)
                self.assertEqual(h.messages, want)
                self.assertEqual(h.get16(0x0B7C), 0x0000)
                self.assertEqual(h.get16(0x0B7E), 0x0000)

        # Push-out box (dx in [-56, +55], dy in [-60, +7]) remains 100% untouched even when dx >= +16!
        for dx, feet_dy, expect_push in (
            (20, 6, True),    # inside push box on right side (dx >= +16 still pushes!)
            (55, 0, True),    # right edge of push box
            (56, 0, False),   # just outside right edge of push box
            (24, 16, False),  # stair contact cell is 9px south of BoxB (+8) -> zero push
        ):
            with self.subTest(push_dx=dx, push_dy=feet_dy):
                h = self.make()
                self.addCleanup(h.close)
                self._setup_girl_maku(h, slot=slot)
                h.set_link_pos(0x0200 + dx - 8, 0x0200 + feet_dy - 16)
                h.put(str01.JOY_NEW_A, 0x80)
                h.call_jsr("GirlMaku_Interact", bank=0x30, x=slot)
                pushed = (h.get16(0x0B7C) != 0) or (h.get16(0x0B7E) != 0)
                self.assertEqual(pushed, expect_push)
                self.assertEqual(h.messages, [])  # dx >= +16 never talks

    def test_girl_maku_abyss_stranded_telegraphing(self) -> None:
        slot = 3
        cases = (
            # (saved_world, pearl, sword, expected_msg, label)
            (0x40, 0x00, 0x00, 0x028A, "Abyss stranded, no pearl -> right-root stair hint"),
            (0x40, 0x01, 0x00, 0x028B, "Abyss stranded, pearl no sword -> Forest of Dreams hint"),
            (0x40, 0x01, 0x01, 0x023D, "Abyss stranded, has sword -> return home Essence line"),
            (0x00, 0x01, 0x01, 0x0233, "Post-Abyss revisit -> standard greeting"),
        )
        for world, pearl, sword, want_msg, label in cases:
            with self.subTest(label=label):
                h = self.make()
                self.addCleanup(h.close)
                self._setup_girl_maku(h, slot=slot)
                h.put(str01.SAVED_WORLD, world)
                h.put(str01.MOON_PEARL, pearl)
                h.put(str01.SWORD, sword)
                h.set_link_pos(0x0200 - 8, 0x0200 + 16 - 16)
                h.put(str01.JOY_NEW_A, 0x80)
                h.call_jsr("GirlMaku_Interact", bank=0x30, x=slot)
                self.assertEqual(h.messages, [want_msg])


if __name__ == "__main__":
    unittest.main()
