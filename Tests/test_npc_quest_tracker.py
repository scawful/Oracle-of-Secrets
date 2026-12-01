#!/usr/bin/env python3
"""Unit & integration tests for Master NPC Roster (oracle_npc_roster_v1) and Quest Tracker."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "Scripts/Generate") not in sys.path:
    sys.path.insert(0, str(ROOT / "Scripts/Generate"))

import audit_npc_quest_tracker as audit  # noqa: E402
import gen_npc_roster  # noqa: E402

BASE_ROM_SNAPSHOT = Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/sky-swarm-20261122/base_rom_b68_1.sfc")


class NpcQuestTrackerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.raw_roster = (ROOT / "Data/npcs/npc_roster.json").read_bytes()
        cls.roster = json.loads(cls.raw_roster.decode("utf-8"))
        cls.quests = json.loads((ROOT / "Data/npcs/quest_tracker.json").read_text(encoding="utf-8"))
        cls.manifest = json.loads((ROOT / "Data/graphics/yaze_editable_manifest.json").read_text(encoding="utf-8"))
        cls.catalog = json.loads((ROOT / "Data/sprite_catalog.json").read_text(encoding="utf-8"))
        cls.sram_symbols, cls.sram_consts = audit.parse_sram_asm(ROOT / "Core/sram.asm")
        cls.msg_alloc = audit.MessageAllocator.from_json(
            json.loads((ROOT / "Data/dialogue/message_registry.json").read_text(encoding="utf-8"))
        )

    def _validate(self, roster=None, quests=None) -> list[str]:
        errs, _ = audit.validate_all_static(
            roster if roster is not None else self.roster,
            quests if quests is not None else self.quests,
            manifest=self.manifest,
            catalog=self.catalog,
            sram_symbols=self.sram_symbols,
            sram_consts=self.sram_consts,
            msg_allocator=self.msg_alloc,
            root=ROOT,
            raw_roster_bytes_len=len(self.raw_roster) if roster is None else None,
        )
        return errs

    def test_01_live_repo_roster_and_quest_tracker_pass_all_static_checks(self) -> None:
        errs = self._validate()
        self.assertEqual(errs, [], f"Unexpected validation errors:\n" + "\n".join(errs))

        npcs = self.roster["npcs"]
        sids = {gen_npc_roster.parse_hex_or_int(n["sprite_id"]) for n in npcs}
        self.assertGreaterEqual(len(npcs), 100)
        self.assertGreaterEqual(len(sids), 40)
        self.assertGreaterEqual(len(self.quests["quests"]), 30)

        # Verify key Phase-2 swarm additions are present in the master roster
        by_id = {n["npc_id"]: n for n in npcs}
        for req_id in (
            "sky_loomi_blue", "sky_loomi_elder", "wind_tribe_gregal", "wind_tribe_scholar",
            "korok_makar", "sea_zora_kalyxo", "ranch_girl_malon", "toto_ranch_kid",
            "running_man", "talon", "richard_lady", "richard_dog", "garrison_wind_owl",
            "curio_peddler_yoshi", "happy_mask_salesman", "maku_tree_hall", "maple_witch",
        ):
            self.assertIn(req_id, by_id, f"Missing expected NPC {req_id}")

    def test_02_yaze_d2794cbfd_parser_constraints_enforced(self) -> None:
        self.assertEqual(audit.validate_yaze_npc_roster_compat(self.roster, len(self.raw_roster)), [])

        # Role > 32 chars rejected (sprite_directory.cc ParseProjectNpcRoster)
        bad_role = copy.deepcopy(self.roster)
        bad_role["npcs"][0]["npc_role"] = "a" * 33
        self.assertTrue(any("npc_role" in e for e in audit.validate_yaze_npc_roster_compat(bad_role)))

        # Control char in role rejected
        bad_ctrl = copy.deepcopy(self.roster)
        bad_ctrl["npcs"][0]["npc_role"] = "quest\n"
        self.assertTrue(any("npc_role" in e for e in audit.validate_yaze_npc_roster_compat(bad_ctrl)))

        # Schedule hour out of 0..23 rejected
        bad_hr = copy.deepcopy(self.roster)
        bad_hr["npcs"][0]["schedule"][0]["start_hour"] = 24
        self.assertTrue(any("start_hour" in e for e in audit.validate_yaze_npc_roster_compat(bad_hr)))

        # Out-of-range sprite_id rejected
        bad_sid = copy.deepcopy(self.roster)
        bad_sid["npcs"][0]["sprite_id"] = "$100"
        self.assertTrue(any("sprite_id" in e for e in audit.validate_yaze_npc_roster_compat(bad_sid)))

        # Unknown optional metadata fields tolerated cleanly by Yaze d2794cbfd
        extra_meta = copy.deepcopy(self.roster)
        extra_meta["npcs"][0]["custom_future_field"] = {"ok": True}
        self.assertEqual(audit.validate_yaze_npc_roster_compat(extra_meta), [])

    def test_03_fail_closed_duplicate_exclusive_sram_bitmask_collision(self) -> None:
        # Inject overlapping bit $04 on SideQuestProgress2 ($7EF3D8)
        bad_q = copy.deepcopy(self.quests)
        target = next(q for q in bad_q["quests"] if q["quest_id"] == "side_tingle_dungeon_maps")
        target["sram_claims"].append({
            "symbol": "SideQuestProgress2",
            "address": "$7EF3D8",
            "bitmask": "$04",
            "bit_const": "!SideQuest2_SongOfHealing",
            "exclusive": True,
            "ownership_mode": "bitflag",
        })
        errs = self._validate(quests=bad_q)
        self.assertTrue(any("Duplicate exclusive SRAM bitmask claim" in e and "$7EF3D8" in e for e in errs), errs)

        # Inject overlapping Crystal bit $10 on $7EF37A
        bad_c = copy.deepcopy(self.quests)
        d6 = next(q for q in bad_c["quests"] if q["quest_id"] == "main_d6_goron_mines_rock_meat")
        d6["sram_claims"][0]["bitmask"] = "$11"
        d6["bitmask"] = "$11"
        errs_c = self._validate(quests=bad_c)
        self.assertTrue(any("Duplicate exclusive SRAM bitmask claim" in e and "$7EF37A" in e for e in errs_c), errs_c)

    def test_04_fail_closed_dangling_npc_id_and_bidirectional_asymmetry(self) -> None:
        bad_q = copy.deepcopy(self.quests)
        bad_q["quests"][0]["stages"][0]["npc_id"] = "ghost_npc_not_in_roster"
        errs = self._validate(quests=bad_q)
        self.assertTrue(any("dangling npc_id" in e for e in errs), errs)

        bad_r = copy.deepcopy(self.roster)
        bad_r["npcs"][0]["quest_ids"].append("nonexistent_quest_id")
        errs_r = self._validate(roster=bad_r)
        self.assertTrue(any("dangling quest_id" in e for e in errs_r), errs_r)

        # Remove back-reference from NPC to verify bidirectional symmetry check catches drift
        asym_r = copy.deepcopy(self.roster)
        talon = next(n for n in asym_r["npcs"] if n["npc_id"] == "talon")
        talon["quest_ids"] = []
        errs_a = self._validate(roster=asym_r)
        self.assertTrue(any("omits" in e and "talon" in e for e in errs_a), errs_a)

    def test_05_fail_closed_invalid_sprite_id_and_sram_symbol(self) -> None:
        bad_r = copy.deepcopy(self.roster)
        tingle = next(n for n in bad_r["npcs"] if n["npc_id"] == "tingle_map_merchant")
        tingle["sprite_id"] = "$1FF"
        errs = self._validate(roster=bad_r)
        self.assertTrue(any("sprite_id" in e for e in errs), errs)

        bad_q = copy.deepcopy(self.quests)
        bad_q["quests"][0]["sram_claims"][0]["symbol"] = "NonExistentSramSymbol"
        errs_q = self._validate(quests=bad_q)
        self.assertTrue(any("missing from Core/sram.asm" in e for e in errs_q), errs_q)

        bad_addr = copy.deepcopy(self.quests)
        bad_addr["quests"][0]["sram_claims"][0]["address"] = "$7EF400"
        bad_addr["quests"][0]["sram_address"] = "$7EF400"
        errs_addr = self._validate(quests=bad_addr)
        self.assertTrue(any("!= Core/sram.asm" in e for e in errs_addr), errs_addr)

    def test_06_fail_closed_unallocated_and_disputed_message_ids(self) -> None:
        # Sanity: vanilla $018C and occupied expanded $022F pass
        self.assertTrue(self.msg_alloc.check_id(0x018C)[0])
        self.assertTrue(self.msg_alloc.check_id(0x022F)[0])

        for bad_mid, expect_word in (
            ("$01CD", "reserved-placeholder"),
            ("$01D2", "reservation-disputed"),
            (f"${self.msg_alloc.next_append_id:04X}", "unallocated"),
        ):
            bad_q = copy.deepcopy(self.quests)
            bad_q["quests"][0]["stages"][0]["message_ids"].append(bad_mid)
            errs = self._validate(quests=bad_q)
            self.assertTrue(
                any(bad_mid in e and expect_word in e for e in errs),
                f"Expected {expect_word} error for {bad_mid}, got: {errs}",
            )

    def test_07_wayward_asm_tables_untouched_by_multisprite_roster(self) -> None:
        asm_out = gen_npc_roster.generate_asm_tables(self.roster)
        self.assertEqual(
            (ROOT / "Core/Generated/npc_roster_tables.asm").read_text(encoding="utf-8"),
            asm_out,
            "Non-$30 master NPC entries must not alter Core/Generated/npc_roster_tables.asm!",
        )
        sched_out = gen_npc_roster.generate_schedule_block(self.roster)
        ww_txt = (ROOT / "Sprites/NPCs/wayward_villager.asm").read_text(encoding="utf-8")
        self.assertEqual(
            ww_txt,
            gen_npc_roster._sync_schedule_text(ww_txt, sched_out),
            "Non-$30 master NPC entries must not alter Sprites/NPCs/wayward_villager.asm!",
        )

    def test_08_mocked_and_live_z3ed_rom_verification(self) -> None:
        # Synthetic ROM audit verifies PARITY_GAP, MISSING_IN_ROM, SUBTYPE_MISMATCH, transform donor, STAGED_PENDING
        mini_roster = {
            "npcs": [
                {
                    "npc_id": "ok_ow", "sprite_id": "$22", "active": True, "status": "shipped",
                    "placements": [{"kind": "ow", "id": "$25", "mode": "rom", "expected_phases": [1, 2]}],
                },
                {
                    "npc_id": "gap_ow", "sprite_id": "$22", "active": True, "status": "shipped",
                    "placements": [{"kind": "ow", "id": "$05", "mode": "rom", "expected_phases": [1, 2]}],
                },
                {
                    "npc_id": "missing_uw", "sprite_id": "$F0", "active": True, "status": "shipped",
                    "placements": [{"kind": "room", "id": "$0107", "mode": "rom", "expected_subtype": 2}],
                },
                {
                    "npc_id": "cucco_transform", "sprite_id": "$3D", "active": True, "status": "shipped",
                    "placements": [{"kind": "ow", "id": "$00", "mode": "transform", "donor_sprite_id": "$0B", "expected_phases": [1, 2]}],
                },
                {
                    "npc_id": "staged_sky", "sprite_id": "$2F", "active": True, "status": "staged",
                    "placements": [{"kind": "ow", "id": "$86", "mode": "staged"}],
                },
            ]
        }
        fake_rom = {
            "ow_total": 5,
            "uw_total": 0,
            "ow_index": {
                (0x25, 0x22): {1: ["(14,16)"], 2: ["(14,16)"]},
                (0x05, 0x22): {1: ["(21,13)"]},
                (0x00, 0x0B): {1: ["(19,31)"], 2: ["(19,31)"]},
            },
            "uw_index": {},
            "ow_by_sid": {0x22: {0x25, 0x05}, 0x0B: {0x00}},
            "uw_by_sid": {},
        }
        res = audit.audit_live_rom_placements(mini_roster, fake_rom)
        self.assertEqual(res["npc_results"]["ok_ow"]["summary_status"], "VERIFIED")
        self.assertEqual(res["npc_results"]["gap_ow"]["summary_status"], "PARITY_GAP")
        self.assertEqual(res["npc_results"]["missing_uw"]["summary_status"], "MISSING_IN_ROM")
        self.assertEqual(res["npc_results"]["cucco_transform"]["summary_status"], "VERIFIED")
        self.assertEqual(res["npc_results"]["staged_sky"]["summary_status"], "STAGED_PENDING")

        # Live CLI smoke test against read-only b68.1 snapshot when present
        if BASE_ROM_SNAPSHOT.is_file():
            with tempfile.TemporaryDirectory(prefix="oos-npc-quest-audit-") as td:
                md_p = Path(td) / "report.md"
                html_p = Path(td) / "dashboard.html"
                proc = subprocess.run(
                    [
                        sys.executable,
                        str(ROOT / "Scripts/Generate/audit_npc_quest_tracker.py"),
                        "--rom", str(BASE_ROM_SNAPSHOT),
                        "--check",
                        "--report-md", str(md_p),
                        "--report-html", str(html_p),
                    ],
                    cwd=str(ROOT),
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                self.assertIn("0 dangling refs, 0 SRAM collisions", proc.stdout)
                self.assertIn("0 missing", proc.stdout)
                self.assertTrue(md_p.is_file() and md_p.stat().st_size > 4000)
                self.assertTrue(html_p.is_file() and "oracle_npc_roster_v1" in html_p.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
