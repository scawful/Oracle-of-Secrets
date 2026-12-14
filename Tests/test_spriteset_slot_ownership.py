#!/usr/bin/env python3
"""Tests for Scripts/Validate/check_spriteset_slot_ownership.py."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
sys.path.insert(0, str(ROOT / "Scripts" / "Tools"))
sys.path.insert(0, str(ROOT / "Scripts" / "Validate"))

import check_spriteset_slot_ownership as so  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402

RO_OOS168 = Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/oos168.sfc")
RO_YAZE_ROM = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom")


class TestSpritesetSlotOwnership(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not RO_OOS168.is_file():
            raise unittest.SkipTest(f"RO base ROM absent: {RO_OOS168}")
        cls.oos_rom = RO_OOS168.read_bytes()
        cls.yaze_rom = RO_YAZE_ROM.read_bytes() if RO_YAZE_ROM.is_file() else None

    def test_01_all_11_uploaders_registered_and_wayward_parsed(self) -> None:
        expected = {
            "WaywardNpc", "HylianGuard", "GoronCast", "MmDeku", "SeaZoraCast", "MmHms",
            "NightPoe", "LyraSea", "PigMoblin", "DekuBaba", "DekuLeaf",
        }
        self.assertEqual(set(so.UPLOADERS), expected)
        txt = (ROOT / "Sprites" / "NPCs" / "wayward_villager.asm").read_text(encoding="utf-8")
        c = so.parse_wayward_contract(txt)
        self.assertIn(0x23, c.scheduled_areas)
        self.assertIn(0x00, c.scheduled_areas)
        self.assertIn(0x11, c.scheduled_areas)

    def test_02_catches_wayward_travel_tick_vs_intro_patrol_ow23_slot1(self) -> None:
        wayward_txt = (ROOT / "Sprites" / "NPCs" / "wayward_villager.asm").read_text(encoding="utf-8")
        # Force an unguarded WaywardTravel_Tick body to verify detection independent of branch state
        unguarded_txt = (
            wayward_txt.replace("GameState", "DisabledGuardRef")
            .replace("$7EF3C5", "$7EF999")
            .replace("$7EF3C6", "$7EF99A")
            .replace("Story2_Part0Storm", "DisabledStormRef")
            .replace("OOSPROG2", "DisabledProg2Ref")
        )
        rep_bad = so.scan_spriteset_slot_ownership(self.oos_rom, wayward_src_override=unguarded_txt)
        ow23_hits = [
            c for c in rep_bad["conflicts"]
            if c["key"] == "ow:0x23:p0" and c["slot"] == 1 and "WaywardNpc" in c["writers"] and "IntroPatrol" in c["writers"]
        ]
        self.assertEqual(len(ow23_hits), 1, f"Expected WaywardNpc vs IntroPatrol Slot 1 conflict on ow:0x23:p0, got {rep_bad['conflicts']}")

        # Guarded WaywardTravel_Tick (GameState >= 2 / storm check present) must clear ow:0x23:p0
        rep_good = so.scan_spriteset_slot_ownership(self.oos_rom, wayward_src_override=wayward_txt)
        ow23_after = [c for c in rep_good["conflicts"] if c["key"] == "ow:0x23:p0"]
        self.assertEqual(ow23_after, [], f"Guarded WaywardTravel_Tick still conflicted on ow:0x23:p0: {ow23_after}")

    def test_03_catches_5_night_hylianguard_vs_wolfos_conflicts(self) -> None:
        if self.yaze_rom is None:
            self.skipTest(f"RO yazeproj ROM absent: {RO_YAZE_ROM}")
        rep = so.scan_spriteset_slot_ownership(self.yaze_rom)
        night_hits = sorted(
            c["key"] for c in rep["conflicts"]
            if c["kind"] == "night_hylianguard_vs_wolfos_slot1"
        )
        self.assertEqual(
            night_hits,
            ["ow:0x1A:p2", "ow:0x1B:p2", "ow:0x1C:p2", "ow:0x32:p2", "ow:0x35:p2"],
            f"Expected exact 5 Night HylianGuard vs Wolfos conflicts, got {night_hits}",
        )

        # Synthetic fix clearing Wolfos+Guard co-occurrence on those 5 Night maps must resolve all 5
        resolved_overrides = {
            (m, 2): ([0xB0, 0x80, 0x7F, 0xB7], {0xA9})
            for m in (0x1A, 0x1B, 0x1C, 0x32, 0x35)
        }
        rep_fixed = so.scan_spriteset_slot_ownership(self.yaze_rom, synthetic_ow_overrides=resolved_overrides)
        self.assertEqual(
            rep_fixed["conflicts_by_kind"].get("night_hylianguard_vs_wolfos_slot1", 0),
            0,
            f"Resolved Night overrides still had conflicts: {rep_fixed['conflicts']}",
        )

    def test_04_detects_competing_slot1_and_slot2_slot3_overlaps_and_allows_disjoint_sets(self) -> None:
        wayward_txt = (ROOT / "Sprites" / "NPCs" / "wayward_villager.asm").read_text(encoding="utf-8")
        guarded_txt = wayward_txt.replace(
            "LDA.l $7E0FFF : BNE .mark_indoors",
            "LDA.l GameState : CMP.b #$02 : BCC .mark_indoors\n  LDA.l $7E0FFF : BNE .mark_indoors",
        )
        overrides = {
            # Conflict A: OW $A8 p1 with MmDeku ($34) AND WaywardNpc ($30) competing on Slot 1
            (0x00A8, 1): ([0x89, 0x80, 0x8A, 0x8E], {0x34, 0x30}),
            # Conflict B: OW $05 p1 with DekuLeaf ($77) AND Wolfos ($A9) colliding in Slot 2
            (0x0005, 1): ([0xB0, 0xBC, 0x7F, 0xC9], {0x77, 0xA9}),
            # Clean Disjoint Set: OW $06 p1 with DekuLeaf ($77) + DekuBaba ($86) + LyraSea ($AB) + NightPoe ($B4)
            # (Since 5f7fab160, PigMoblin $9C writes $C8/$CA/$EA/$EC/$FC and clashes with LyraSea and NightPoe.)
            (0x0006, 1): ([0xBB, 0xBC, 0x86, 0x87], {0x77, 0x86, 0xAB, 0xB4}),
        }
        rep = so.scan_spriteset_slot_ownership(
            self.oos_rom,
            wayward_src_override=guarded_txt,
            synthetic_ow_overrides=overrides,
        )
        c_a8 = [c for c in rep["conflicts"] if c["key"] == "ow:0xA8:p1"]
        c_05 = [c for c in rep["conflicts"] if c["key"] == "ow:0x05:p1"]
        c_06 = [c for c in rep["conflicts"] if c["key"] == "ow:0x06:p1"]

        self.assertTrue(any(c["kind"] == "slot1_multiple_dynamic_writers" for c in c_a8), f"Missing Slot-1 conflict on $A8: {c_a8}")
        self.assertTrue(any(c["kind"] == "slot2_chr_overlap" for c in c_05), f"Missing Slot-2 CHR conflict on $05: {c_05}")
        self.assertEqual(c_06, [], f"Disjoint Slot 2/3 uploaders should coexist without conflict, got {c_06}")

    def test_05_wayward_event_guards_and_multipack_schedule_disjointness(self) -> None:
        wayward_txt = (ROOT / "Sprites" / "NPCs" / "wayward_villager.asm").read_text(encoding="utf-8")
        # Baseline 9846d8ac lacks GameState, StoryProgress2, and FollowerId guards
        c_base = so.parse_wayward_contract(wayward_txt)
        self.assertFalse(c_base.event_guards_complete)
        self.assertEqual(so.find_multipack_schedule_overlaps(c_base), [])

        # Inject full expanded event guards (#50)
        full_guarded = wayward_txt.replace(
            "LDA.l $7E0FFF : BNE .mark_indoors",
            "LDA.l GameState : CMP.b #$02 : BCC .mark_indoors\n"
            "  LDA.l StoryProgress2 : AND.b #$80 : BNE .mark_indoors\n"
            "  LDA.l FollowerId : BNE .mark_indoors\n"
            "  LDA.l $7E0FFF : BNE .mark_indoors",
        )
        c_guarded = so.parse_wayward_contract(full_guarded)
        self.assertTrue(c_guarded.event_guards_complete)

        # Inject a Pack-1 NPC into OW $23 Midday (hours 10..16) alongside MilkCart (Pack 0)
        bad_sched = full_guarded.replace(
            "db !Sub_Wayward_Anju,        $23, 17,  9, $00, $00 : dw $08B0, $09C0",
            "db !Sub_Wayward_Anju,        $23, 10, 16, $00, $00 : dw $08B0, $09C0",
        )
        rep_overlap = so.scan_spriteset_slot_ownership(self.oos_rom, wayward_src_override=bad_sched)
        self.assertGreater(rep_overlap["wayward_multipack_overlap_hours"], 0)
        self.assertEqual(rep_overlap["conflicts_by_kind"].get("wayward_multipack_schedule_overlap", 0), 1)

    def test_06_pig_moblin_post_5f7fab160_conflicts_with_night_poe_and_lyra_sea(self) -> None:
        overrides = {
            # Failing example: PigMoblin ($9C) + NightPoe ($B4) overlap on $EC/$FC (5f7fab160)
            (0x0006, 1): ([0xBB, 0xBC, 0x86, 0x87], {0x9C, 0xB4}),
            # Failing example: PigMoblin ($9C) + LyraSea ($AB) overlap on $C8/$CA/$EA (5f7fab160)
            (0x0007, 1): ([0xBB, 0xBC, 0x86, 0x87], {0x9C, 0xAB}),
            # Unchanged controls: solo PigMoblin ($9C) and solo NightPoe ($B4) both pass
            (0x0008, 1): ([0xBB, 0xBC, 0x86, 0x87], {0x9C}),
            (0x0009, 1): ([0xBB, 0xBC, 0x86, 0x87], {0xB4}),
        }
        rep = so.scan_spriteset_slot_ownership(
            self.oos_rom,
            synthetic_ow_overrides=overrides,
        )
        c_both_poe = [c for c in rep["conflicts"] if c["key"] == "ow:0x06:p1"]
        c_both_sea = [c for c in rep["conflicts"] if c["key"] == "ow:0x07:p1"]
        c_only_pig = [c for c in rep["conflicts"] if c["key"] == "ow:0x08:p1"]
        c_only_poe = [c for c in rep["conflicts"] if c["key"] == "ow:0x09:p1"]

        self.assertEqual(len(c_both_poe), 1, f"Expected 1 PigMoblin+NightPoe conflict, got {c_both_poe}")
        self.assertEqual(c_both_poe[0]["kind"], "slot3_chr_overlap")
        self.assertEqual(c_both_poe[0]["slot"], 3)
        self.assertEqual(c_both_poe[0]["writers"], ["PigMoblin", "NightPoe"])
        self.assertEqual(c_both_poe[0]["overlap_chr"], ["0xEC", "0xFC"])

        self.assertEqual(len(c_both_sea), 1, f"Expected 1 PigMoblin+LyraSea conflict, got {c_both_sea}")
        self.assertEqual(c_both_sea[0]["kind"], "slot3_chr_overlap")
        self.assertEqual(c_both_sea[0]["slot"], 3)
        self.assertEqual(c_both_sea[0]["writers"], ["PigMoblin", "LyraSea"])
        self.assertEqual(c_both_sea[0]["overlap_chr"], ["0xC8", "0xCA", "0xEA"])

        self.assertEqual(c_only_pig, [], f"Solo PigMoblin control should pass, got {c_only_pig}")
        self.assertEqual(c_only_poe, [], f"Solo NightPoe control should pass, got {c_only_poe}")


class TestPigMoblinSlotOwnershipUnit(unittest.TestCase):
    """ROM-free unit checks for PigMoblin post-5f7fab160 Slot 3 ownership."""

    def _slot3_overlaps(self, sids: set[int], *, scope: str = "dungeon") -> list[tuple[str, str, list[int]]]:
        dyn, _ = so._detect_active_uploaders(
            scope=scope,
            loc_id=0x0073 if scope == "dungeon" else 0x0006,
            phase=None if scope == "dungeon" else 1,
            sids=sids,
            sheets=[0xBB, 0xBC, 0x86, 0x87],
            wayward_contract=so.WaywardContract(has_gamestate_ge2_guard=True),
            goron_ow_areas=set(),
            seazora_ow_areas=set(),
            mmdeku_ow_areas=set(),
        )
        return so._find_slot_chr_overlaps(3, dyn, sids)

    def test_pig_moblin_uploader_spec_matches_5f7fab160_asm(self) -> None:
        spec = so.UPLOADERS["PigMoblin"]
        self.assertEqual(spec.slot, 3)
        self.assertEqual(spec.vram_range, "$5C00-$5FDF")
        expected_chr = frozenset(range(0xC0, 0xE0)) | frozenset(
            {0xEA, 0xEB, 0xEC, 0xED, 0xFA, 0xFB, 0xFC, 0xFD}
        )
        self.assertEqual(spec.chr_blocks, expected_chr)
        # Pre-5f7fab160 Darknut-conflicting slots ($E0-$E6) must no longer be claimed.
        self.assertTrue(spec.chr_blocks.isdisjoint({0xE0, 0xE2, 0xE4, 0xE6}))

    def test_pig_moblin_and_night_poe_flagged_while_solo_controls_pass(self) -> None:
        for scope in ("dungeon", "ow"):
            with self.subTest(scope=scope):
                self.assertEqual(
                    self._slot3_overlaps({0x9C, 0xB4}, scope=scope),
                    [("PigMoblin", "NightPoe", [0xEC, 0xFC])],
                )
                self.assertEqual(
                    self._slot3_overlaps({0x9C, 0xAB}, scope=scope),
                    [("PigMoblin", "LyraSea", [0xC8, 0xCA, 0xEA])],
                )
                self.assertEqual(self._slot3_overlaps({0x9C}, scope=scope), [])
                self.assertEqual(self._slot3_overlaps({0xB4}, scope=scope), [])
                self.assertEqual(self._slot3_overlaps({0xAB, 0xB4}, scope=scope), [])


if __name__ == "__main__":
    unittest.main()
