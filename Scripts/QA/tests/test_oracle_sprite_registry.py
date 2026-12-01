#!/usr/bin/env python3
"""Unit tests for Oracle custom sprite registry, decor exemptions, and --vanilla isolation."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

QA_DIR = Path(__file__).resolve().parents[1]
if str(QA_DIR) not in sys.path:
    sys.path.insert(0, str(QA_DIR))

import difficulty_census as dc  # noqa: E402
import oracle_sprite_registry as osr  # noqa: E402


class TestOracleSpriteRegistry(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = osr.load_oracle_sprite_registry()

    def test_committed_json_matches_generator(self) -> None:
        regenerated = osr.generate_registry()
        self.assertEqual(self.registry, regenerated)
        self.assertGreaterEqual(self.registry["sprite_count"], 80)

    def test_hijacked_boss_and_enemy_slots_present(self) -> None:
        expected = {
            0x88: ("Manhandla (D1 Boss)", 1, False),
            0x92: ("King Dodongo (D6 Boss)", 3, False),
            0xCE: ("Twinrova (D5 Boss)", 4, False),
            0xCB: ("Kydrog (D7 Boss)", 7, False),
            0x7A: ("Kydreeok (D7 Boss Body)", 9, False),
            0xCF: ("Kydreeok Head (D7 Boss)", 7, False),
            0xC3: ("Twin Cloud Mantas (D8 Boss)", 5, False),
            0xA4: ("Pols Voice", 1, False),
            0xBE: ("Big Tektite / VitreousEye", 7, False),
            0xEF: ("Poltergeist (Haunted Furniture)", 4, True),
            0x66: ("Stretch-Mushroom (Utility Pad)", 0, True),
        }
        for sid, (name_prefix, dclass, exempt) in expected.items():
            meta = osr.resolve_oracle_sprite(self.registry, sid)
            self.assertIsNotNone(meta, f"Missing 0x{sid:02X}")
            assert meta is not None
            self.assertEqual(meta["oracle_name"], name_prefix, f"0x{sid:02X} name")
            self.assertEqual(meta["damage_class"], dclass, f"0x{sid:02X} damage_class")
            self.assertEqual(meta["hazard_exempt"], exempt, f"0x{sid:02X} hazard_exempt")

    def test_subtype_and_room_resolution_for_d4_pressure_warden(self) -> None:
        # Default $11 is Ice/Fire Keese (class 0 = 0.25H), not vanilla Hinox (class 8 = 3.00H)
        keese = osr.resolve_oracle_sprite(self.registry, 0x11, subtype=0x00)
        assert keese is not None
        self.assertEqual(keese["oracle_name"], "Keese (Ice)")
        self.assertEqual(keese["damage_class"], 0)

        # Subtype $03 or Room $046 resolves to D4 Pressure Warden (class 3 = 1.00H)
        warden_by_sub = osr.resolve_oracle_sprite(self.registry, 0x11, subtype=0x03)
        assert warden_by_sub is not None
        self.assertIn("D4 Pressure Warden", warden_by_sub["oracle_name"])
        self.assertEqual(warden_by_sub["damage_class"], 3)

        warden_by_room = osr.resolve_oracle_sprite(self.registry, 0x11, room_id=0x046)
        assert warden_by_room is not None
        self.assertIn("D4 Pressure Warden", warden_by_room["oracle_name"])
        self.assertEqual(warden_by_room["damage_class"], 3)

    def test_oracle_mode_applies_true_names_and_asm_damage(self) -> None:
        # Base ROM reports D1 0x05A as Mothula (0x88, class 5 = 2.00H) and D6 0x0C8 as
        # Helmasaur (0x92, class 6 = 4.00H), and D7 0x0A4 as TriNexx1 (0xCB, class 7 = 4.00H).
        d1_boss = {
            "room": "0x05A",
            "enemies": [
                {"sprite_id": "0x88", "name": "Mothula", "count": 1, "damage": 5, "placements": [{"x": 15, "y": 15}]}
            ],
        }
        res_d1 = dc.evaluate_room(d1_boss, "D1", "Mushroom Grotto", mail="green", vanilla=False)
        self.assertEqual(res_d1.max_hit_hp, 4)  # class 1 = 0.50H
        self.assertFalse(res_d1.one_hit_danger)

        d6_boss = {
            "room": "0x0C8",
            "enemies": [
                {"sprite_id": "0x92", "name": "Helmasaur", "count": 1, "damage": 6, "placements": [{"x": 15, "y": 15}]}
            ],
        }
        res_d6 = dc.evaluate_room(d6_boss, "D6", "Goron Mines", mail="green", vanilla=False)
        self.assertEqual(res_d6.max_hit_hp, 8)  # class 3 = 1.00H
        self.assertFalse(res_d6.one_hit_danger)

        d7_boss = {
            "room": "0x0A4",
            "enemies": [
                {"sprite_id": "0xCB", "name": "TriNexx1", "count": 1, "damage": 7, "placements": [{"x": 15, "y": 15}]}
            ],
        }
        res_d7 = dc.evaluate_room(d7_boss, "D7", "Dread Galleon", mail="green", vanilla=False)
        self.assertTrue(res_d7.one_hit_danger)
        self.assertEqual(res_d7.dangerous_enemies[0].name, "Kydrog (D7 Boss)")
        self.assertEqual(res_d7.max_hit_hp, 32)  # class 7 = 4.00H

    def test_decor_and_utility_exemptions_ef_and_66_in_oracle_mode(self) -> None:
        # Both $EF Poltergeist furniture and $66 Stretch-Mushroom sit right beside doorway (7, 3)
        room_entry = {
            "room": "0x01A",
            "enemies": [
                {"sprite_id": "0x66", "name": "WallCannon", "subtype": 0, "count": 1, "damage": 5, "placements": [{"x": 7, "y": 4}]},
                {"sprite_id": "0xEF", "name": "Poltergeist", "subtype": 0, "count": 2, "damage": 4, "placements": [{"x": 8, "y": 3}]},
            ],
            "all_sprites": [
                {"sprite_id": "0x66", "name": "WallCannon", "subtype": 0, "x": 7, "y": 4, "hp": 255, "damage": 2},
                {"sprite_id": "0xEF", "name": "Poltergeist", "subtype": 1, "x": 8, "y": 3, "hp": 0, "damage": 0},
            ],
        }
        res_oracle = dc.evaluate_room(room_entry, "D1", "Mushroom Grotto", mail="green", vanilla=False)
        self.assertFalse(res_oracle.one_hit_danger)
        self.assertFalse(res_oracle.hazard_near_path)
        self.assertFalse(res_oracle.flagged)
        self.assertEqual(res_oracle.enemy_count, 0)

    def test_vanilla_mode_isolation_preserves_alttp_names_damage_and_hazards(self) -> None:
        # In --vanilla mode:
        # - 0x88 must remain Mothula at class 5 (2.00H), NOT Manhandla (0.50H)
        # - 0x66 Wall Cannon and 0xEF Poltergeist must remain flagged hazards!
        census_json = {
            "rooms": [
                {
                    "room": "0x0C8",  # EP room in vanilla
                    "enemies": [
                        {"sprite_id": "0x88", "name": "Mothula", "count": 1, "damage": 5, "placements": [{"x": 15, "y": 15}]},
                    ],
                    "all_sprites": [
                        {"sprite_id": "0x66", "name": "WallCannon", "x": 7, "y": 4, "hp": 255, "damage": 2},
                        {"sprite_id": "0xEF", "name": "Poltergeist", "x": 24, "y": 4, "hp": 0, "damage": 0},
                    ],
                }
            ]
        }
        report = dc.run_difficulty_census(
            census_json=census_json,
            selected_stops={"EP"},
            mail="green",
            vanilla=True,
        )
        self.assertEqual(report["profile"], "vanilla")
        self.assertEqual(report["sprite_registry"], "vanilla")
        self.assertEqual(report["total_flagged_rooms"], 1)
        flagged = report["flagged"][0]
        self.assertTrue(flagged["one_hit_danger"])
        self.assertEqual(flagged["dangerous_enemies"][0]["name"], "Mothula")
        self.assertEqual(flagged["dangerous_enemies"][0]["hit_hearts"], 2.0)
        hazard_ids = {h["sprite_id"] for h in flagged["path_hazards"]}
        self.assertEqual(hazard_ids, {"0x66", "0xEF"})


if __name__ == "__main__":
    unittest.main()
