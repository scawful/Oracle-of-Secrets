#!/usr/bin/env python3
"""Unit tests for Scripts/QA/difficulty_census.py."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

QA_DIR = Path(__file__).resolve().parents[1]
if str(QA_DIR) not in sys.path:
    sys.path.insert(0, str(QA_DIR))

import difficulty_census as dc  # noqa: E402
import stop_saves  # noqa: E402


class DifficultyCensusTest(unittest.TestCase):
    def test_damage_class_to_hp_mail_tiers(self) -> None:
        # Class 5 = 2.0H green / 1.0H blue / 0.5H red
        self.assertEqual(dc.damage_class_to_hp(5, "green"), 16)
        self.assertEqual(dc.damage_class_to_hp(5, "blue"), 8)
        self.assertEqual(dc.damage_class_to_hp(5, "red"), 4)
        # Class 6 = 4.0H green / 2.0H blue / 1.0H red
        self.assertEqual(dc.damage_class_to_hp(6, "green"), 32)
        self.assertEqual(dc.damage_class_to_hp(6, "blue"), 16)
        # Out of range returns 0
        self.assertEqual(dc.damage_class_to_hp(99, "green"), 0)

    def test_one_hit_danger_threshold_d5_pengator_and_freezor(self) -> None:
        # D5 has 7 hearts = 56 eighth-hearts; 1/4 = 14.
        # Pengator (class 5 = 16) and Freezor (class 6 = 32) must flag;
        # RedMiri (class 3 = 8) must NOT flag.
        room_entry = {
            "room": "0x0BF",
            "enemies": [
                {
                    "sprite_id": "0x99",
                    "name": "Pengator",
                    "count": 2,
                    "damage": 5,
                    "placements": [{"x": 15, "y": 15}],
                },
                {
                    "sprite_id": "0xA1",
                    "name": "IceMan",
                    "count": 1,
                    "damage": 6,
                    "placements": [{"x": 27, "y": 2}],
                },
                {
                    "sprite_id": "0x23",
                    "name": "RedMiri",
                    "count": 2,
                    "damage": 3,
                    "placements": [{"x": 15, "y": 15}],
                },
            ],
        }
        res = dc.evaluate_room(room_entry, "D5", "Glacia Estate", mail="green", threshold=0.25, vanilla=True)
        self.assertTrue(res.one_hit_danger)
        self.assertEqual(res.stop_hearts, stop_saves.HEARTS["D5"])
        self.assertEqual(res.max_hit_hp, 32)
        flagged_ids = {e.sprite_id for e in res.dangerous_enemies}
        self.assertEqual(flagged_ids, {"0x99", "0xA1"})
        # Freezor at (27, 2) is within radius 4 of N door anchor (24, 3) -> distance 4
        self.assertTrue(res.hazard_near_path)
        self.assertTrue(any(h.sprite_id == "0xA1" for h in res.path_hazards))

    def test_blue_mail_clears_pengator_in_d5(self) -> None:
        # With Blue Mail, class 5 = 8 <= 14 (not > 1/4 of 56)
        room_entry = {
            "room": "0x0DC",
            "enemies": [
                {
                    "sprite_id": "0x99",
                    "name": "Pengator",
                    "count": 1,
                    "damage": 5,
                    "placements": [{"x": 15, "y": 15}],
                },
            ],
        }
        res = dc.evaluate_room(room_entry, "D5", "Glacia Estate", mail="blue", threshold=0.25, vanilla=True)
        self.assertFalse(res.one_hit_danger)
        self.assertFalse(res.hazard_near_path)
        self.assertFalse(res.flagged)

    def test_zero_hp_static_hazard_near_portal_flagged(self) -> None:
        # SpikeBlock (0x8A) is a static hazard in all_sprites right next to a path-audit
        # portal at 8x8 tile (30, 8) -> 16x16 (15, 4).
        # Meanwhile Poltergeist (0xEF) haunted furniture is exempted in Oracle mode
        # (vanilla=False) and remains flagged in vanilla mode (vanilla=True).
        room_entry = {
            "room": "0x0CB",
            "enemies": [],
            "all_sprites": [
                {"sprite_id": "0x8A", "name": "SpikeBlock", "x": 16, "y": 5, "hp": 0, "damage": 0},
                {"sprite_id": "0xEF", "name": "Poltergeist", "x": 16, "y": 5, "hp": 0, "damage": 0},
            ],
        }
        path_audit = {
            "rooms": [
                {"room": "0x0CB", "portals": [{"x": 30, "y": 8}]},
            ]
        }
        portals = dc.parse_path_audit_portals(path_audit)
        res_oracle = dc.evaluate_room(
            room_entry,
            "D5",
            "Glacia Estate",
            portal_anchors=portals[0x0CB],
            vanilla=False,
        )
        self.assertFalse(res_oracle.one_hit_danger)
        self.assertTrue(res_oracle.hazard_near_path)
        self.assertEqual([h.sprite_id for h in res_oracle.path_hazards], ["0x8A"])
        self.assertEqual(res_oracle.path_hazards[0].distance, 2)

        res_vanilla = dc.evaluate_room(
            room_entry,
            "D5",
            "Glacia Estate",
            portal_anchors=portals[0x0CB],
            vanilla=True,
        )
        self.assertEqual({h.sprite_id for h in res_vanilla.path_hazards}, {"0x8A", "0xEF"})

    def test_run_difficulty_census_with_provided_json(self) -> None:
        census_json = {
            "dungeons": [
                {"owner_id": "ID12", "rooms": ["0x0DB", "0x0BF"]},
            ],
            "rooms": [
                {
                    "room": "0x0BF",
                    "enemies": [
                        {
                            "sprite_id": "0xA1",
                            "name": "IceMan",
                            "count": 1,
                            "damage": 6,
                            "placements": [{"x": 24, "y": 4}],
                        }
                    ],
                },
                {
                    "room": "0x0DB",
                    "enemies": [
                        {
                            "sprite_id": "0x71",
                            "name": "Leever",
                            "count": 2,
                            "damage": 1,
                            "placements": [{"x": 15, "y": 15}],
                        }
                    ],
                },
            ],
        }
        report = dc.run_difficulty_census(
            census_json=census_json,
            selected_stops={"D5"},
            mail="green",
        )
        self.assertEqual(report["data_source"], "provided_json")
        self.assertEqual(report["total_rooms_checked"], 2)
        self.assertEqual(report["total_flagged_rooms"], 1)
        self.assertEqual(report["flagged"][0]["room"], "0x0BF")
        text = dc.format_text_report(report)
        self.assertIn("0x0BF", text)
        self.assertIn("Freezor", text)

    def test_fallback_when_z3ed_census_crashes(self) -> None:
        # Build minimal fake ROM containing bump table and sprite properties
        rom_buf = bytearray(dc.SPRITE_PRIZE_PACK_PC + 256)
        for i, (g, b, r) in enumerate(dc.VANILLA_BUMP_DAMAGE_GROUPS):
            rom_buf[dc.BUMP_DAMAGE_GROUPS_PC + i * 3 : dc.BUMP_DAMAGE_GROUPS_PC + i * 3 + 3] = bytes([g, b, r])
        # Freezor 0xA1: hp=16, bump=5
        rom_buf[dc.SPRITE_HEALTH_PC + 0xA1] = 16
        rom_buf[dc.SPRITE_BUMP_PC + 0xA1] = 0x05

        with tempfile.TemporaryDirectory() as td:
            rom_file = Path(td) / "fake.sfc"
            rom_file.write_bytes(bytes(rom_buf))

            fake_keys = {
                "Dungeon Key Balance": {
                    "dungeons": [
                        {"owner": "ID12", "interior": False, "rooms": ["0x0DB", "0x0DC"]},
                    ]
                }
            }
            fake_sprites = {
                0x0DB: [],
                0x0DC: [{"sprite_id": "0xA1", "name": "Freezor", "x": 15, "y": 15, "subtype": 0}],
            }

            with mock.patch.object(dc, "run_z3ed_encounter_census", return_value=(None, "exit 138")), \
                 mock.patch.object(dc, "run_z3ed_key_balance", return_value=fake_keys), \
                 mock.patch.object(dc, "run_z3ed_list_sprites", side_effect=lambda z, r, rid: fake_sprites[rid]):
                report = dc.run_difficulty_census(
                    rom_path=rom_file,
                    selected_stops={"D5"},
                )

        self.assertEqual(report["data_source"], "rom_fallback")
        self.assertEqual(report["z3ed_census_error"], "exit 138")
        self.assertEqual(report["total_flagged_rooms"], 1)
        self.assertEqual(report["flagged"][0]["room"], "0x0DC")

    def test_zero_rooms_checked_fails_even_without_fail_on_flags(self) -> None:
        """Review 2026-12-02 HIGH 6: an empty census must not exit 0."""
        import contextlib
        import io

        report = dc.run_difficulty_census(census_json={"dungeons": [], "rooms": []}, mail="green")
        self.assertEqual(report["total_rooms_checked"], 0)
        self.assertTrue(report["coverage_errors"])
        with tempfile.TemporaryDirectory() as td:
            census = Path(td) / "census.json"
            census.write_text(json.dumps({"dungeons": [], "rooms": []}))
            with contextlib.redirect_stdout(io.StringIO()):
                rc = dc.main(["--census-json", str(census), "--fail-on-flags"])
        self.assertEqual(rc, 2)

    def test_selected_stop_with_no_rooms_is_a_coverage_error(self) -> None:
        census_json = {
            "dungeons": [{"owner_id": "ID12", "rooms": ["0x0DB", "0x0BF"]}],
            "rooms": [{"room": "0x0DB", "enemies": [{
                "sprite_id": "0x71", "name": "Leever", "count": 1, "damage": 1,
                "placements": [{"x": 15, "y": 15}],
            }]}],
        }
        report = dc.run_difficulty_census(census_json=census_json, selected_stops={"D5", "D6"}, mail="green")
        self.assertEqual(report["total_rooms_checked"], 1)
        self.assertEqual(report["coverage_errors"], ["selected stop D6 checked 0 rooms"])

    def test_z3ed_census_loads_key_balance_for_enemy_free_anchor_rooms(self) -> None:
        """Primary z3ed_census path must still load dungeon-key-balance so enemy-free anchor rooms map."""
        rom_buf = bytearray(dc.SPRITE_PRIZE_PACK_PC + 256)
        for i, (g, b, r) in enumerate(dc.VANILLA_BUMP_DAMAGE_GROUPS):
            rom_buf[dc.BUMP_DAMAGE_GROUPS_PC + i * 3 : dc.BUMP_DAMAGE_GROUPS_PC + i * 3 + 3] = bytes([g, b, r])
        with tempfile.TemporaryDirectory() as td:
            rom_file = Path(td) / "fake.sfc"
            rom_file.write_bytes(bytes(rom_buf))

            fake_census = {
                "dungeons": [
                    {"owner_id": "ID12", "rooms": ["0x0BF"]},
                ],
                "rooms": [
                    {
                        "room": "0x0BF",
                        "enemies": [
                            {
                                "sprite_id": "0xA1",
                                "name": "IceMan",
                                "count": 1,
                                "damage": 6,
                                "placements": [{"x": 24, "y": 4}],
                            }
                        ],
                    },
                    {
                        "room": "0x0DC",
                        "enemies": [
                            {
                                "sprite_id": "0x5D",
                                "name": "Roller",
                                "count": 1,
                                "damage": 5,
                                "placements": [{"x": 15, "y": 15}],
                            }
                        ],
                    },
                ],
            }
            fake_keys = {
                "Dungeon Key Balance": {
                    "dungeons": [
                        {"owner": "ID12", "interior": False, "rooms": ["0x0DB", "0x0BF", "0x0DC"]},
                    ]
                }
            }

            with mock.patch.object(dc, "run_z3ed_encounter_census", return_value=(fake_census, None)), \
                 mock.patch.object(dc, "run_z3ed_key_balance", return_value=fake_keys) as mock_keys:
                report = dc.run_difficulty_census(
                    rom_path=rom_file,
                    selected_stops={"D5"},
                    mail="green",
                )

        mock_keys.assert_called_once()
        self.assertEqual(report["data_source"], "z3ed_census")
        self.assertIsNone(report["z3ed_census_error"])
        self.assertEqual(report["total_rooms_checked"], 2)
        self.assertEqual({f["room"] for f in report["flagged"]}, {"0x0BF", "0x0DC"})

    def test_hazard_exempt_still_checks_damage_and_z3ed_path_reads_0hp_traps(self) -> None:
        """Review 2026-12-02 MEDIUM 14: hazard_exempt must not skip high-damage check,
        and primary z3ed_census path must still flag 0-HP static traps from ROM bytes."""
        # 1. Poltergeist 0xEF has hazard_exempt=True in Oracle registry; high damage must STILL flag!
        res = dc.evaluate_room(
            {
                "room": "0x019",
                "enemies": [
                    {
                        "sprite_id": "0xEF",
                        "name": "Poltergeist",
                        "count": 1,
                        "damage": 6,
                        "placements": [{"x": 15, "y": 15}],
                    }
                ],
            },
            "D1",
            "D1 Mushroom Grotto",
            mail="green",
            stop_hearts_override=3,
            sprite_registry={
                "sprites": {
                    "0xEF": {
                        "oracle_name": "HostileTestEnemy",
                        "category": "enemy",
                        "harmless": False,
                        "hazard_exempt": True,
                        "damage_class": 6,
                    }
                }
            },
        )
        self.assertTrue(res.one_hit_danger)
        self.assertEqual(len(res.dangerous_enemies), 1)

        # 2. Primary z3ed_census path enriches 0-HP SpikeBlock (0x8A) from ROM sprite table
        rom_buf = bytearray(dc.SPRITE_PRIZE_PACK_PC + 256)
        for i, (g, b, r) in enumerate(dc.VANILLA_BUMP_DAMAGE_GROUPS):
            rom_buf[dc.BUMP_DAMAGE_GROUPS_PC + i * 3:dc.BUMP_DAMAGE_GROUPS_PC + i * 3 + 3] = bytes([g, b, r])
        # Sprite pointer table at $09:8000 (PC 0x048000), room 0x0BF -> $09:8400 (PC 0x048400)
        rom_buf[0x04C298:0x04C29A] = (0x8000).to_bytes(2, "little")
        rom_buf[0x048000 + 0xBF * 2:0x048000 + 0xBF * 2 + 2] = (0x8400).to_bytes(2, "little")
        # Sort byte 0x00, then SpikeBlock 0x8A at (x=15, y=3) beside north door anchor (15,2), then 0xFF
        rom_buf[0x048400:0x048405] = bytes([0x00, 3, 15, 0x8A, 0xFF])

        with tempfile.TemporaryDirectory() as td:
            rom_file = Path(td) / "trap.sfc"
            rom_file.write_bytes(bytes(rom_buf))
            fake_census = {
                "dungeons": [{"owner_id": "ID12", "rooms": ["0x0BF"]}],
                "rooms": [{"room": "0x0BF", "enemies": []}],
            }
            fake_keys = {
                "Dungeon Key Balance": {
                    "dungeons": [{"owner": "ID12", "interior": False, "rooms": ["0x0DB", "0x0BF"]}]
                }
            }
            with mock.patch.object(dc, "run_z3ed_encounter_census", return_value=(fake_census, None)), \
                 mock.patch.object(dc, "run_z3ed_key_balance", return_value=fake_keys):
                report = dc.run_difficulty_census(rom_path=rom_file, selected_stops={"D5"}, mail="green")

        self.assertEqual(report["total_flagged_rooms"], 1)
        self.assertEqual(report["flagged"][0]["path_hazards"][0]["sprite_id"], "0x8A")


if __name__ == "__main__":
    unittest.main()
