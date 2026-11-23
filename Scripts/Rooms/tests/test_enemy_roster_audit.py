"""Unit tests for cross-dungeon enemy roster and de-bloat auditing."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import enemy_roster_audit as roster_mod


class EnemyRosterAuditTests(unittest.TestCase):
    def test_jaccard_matrix_symmetry_and_values(self):
        sets = {
            "D1": {"0xA7", "0x24"},
            "D2": {"0xA7", "0x24", "0x8F"},
            "D3": {"0x6E", "0x6F"},
        }
        mat, pairs, mean_jac = roster_mod.compute_jaccard_matrix(sets)
        self.assertEqual(mat["D1"]["D1"], 1.0)
        self.assertAlmostEqual(mat["D1"]["D2"], 2 / 3, places=3)
        self.assertEqual(mat["D1"]["D2"], mat["D2"]["D1"])
        self.assertEqual(mat["D1"]["D3"], 0.0)
        self.assertEqual(len(pairs), 3)
        self.assertAlmostEqual(mean_jac, round((2 / 3) / 3, 3), places=3)

    def test_analyze_roster_flags_over_budget_and_over_repeated(self):
        # Construct 5 synthetic Oracle dungeons sharing 0xA7 & 0x24 + 1 bloated early room (13 sprites)
        def make_room(rhex: str, total_sp: int, en_counts: dict[str, int]):
            en = sum(en_counts.values())
            return {
                "room_hex": rhex,
                "room_name": f"Room {rhex}",
                "role": "combat_arena",
                "dungeon_id": "D2",
                "tier": "early",
                "enemy_count": en,
                "hazard_sprite_count": total_sp - en,
                "sprites": {"total": total_sp, "enemy_type_counts": en_counts},
            }

        oracle_dungeons = []
        for idx, did in enumerate(("D1", "D2", "D3", "D4", "D5")):
            tier = "early" if did in ("D1", "D2") else "mid"
            total_sp = 13 if did == "D2" else 5
            rooms = [
                make_room(f"0x0{idx}1", total_sp, {"0xA7": 5 if did == "D2" else 3, "0x24": 3}),
                make_room(f"0x0{idx}2", 4, {"0xA7": 2, "0x24": 1}),
            ]
            oracle_dungeons.append({"dungeon_id": did, "name": did, "tier": tier, "rooms": rooms})

        corpus = {
            "rooms": [
                {
                    "dungeon_id": "eastern_palace",
                    "tier": "early",
                    "enemy_count": 3,
                    "hazard_sprite_count": 1,
                    "sprites": {"total": 4, "enemy_type_counts": {"0xA7": 3}},
                }
            ]
        }
        custom_enemies = {
            "0x1D": {"id_hex": "0x1D", "primary_name": "Sprite_Darknut", "group": "darknut", "paths": ["Sprites/Enemies/darknut.asm"]}
        }
        audit = roster_mod.analyze_enemy_roster({"dungeons": oracle_dungeons}, corpus, custom_enemies)
        rep_ids = {e["id"] for e in audit["over_repeated_enemies"]}
        self.assertIn("0xA7", rep_ids)
        self.assertIn("0x24", rep_ids)
        self.assertTrue(any(h["dungeon_id"] == "D2" and h["suggested_trim"] >= 3 for h in audit["debloat_hitlist"]))
        self.assertEqual(audit["custom_enemy_utilization"][0]["status"], "unused_or_overworld_only")
        md = roster_mod.render_roster_markdown(audit)
        self.assertIn("Dungeon Enemy Roster & De-Bloat Audit", md)

    def test_excludes_non_combat_props_npcs_and_exempts_boss_swarms(self):
        from tempfile import TemporaryDirectory

        d5_prop_room = {
            "room_hex": "0x0CC",
            "room_name": "Poltergeist Vault",
            "role": "entrance",
            "dungeon_id": "D5",
            "tier": "mid",
            "enemy_count": 10,
            "hazard_sprite_count": 0,
            "sprites": {"total": 11, "enemy_type_counts": {"0xEF": 10}},
        }
        d4_boss_room = {
            "room_hex": "0x006",
            "room_name": "Arrghus Boss",
            "role": "boss",
            "dungeon_id": "D4",
            "tier": "mid",
            "enemy_count": 14,
            "hazard_sprite_count": 0,
            "sprites": {"total": 14, "enemy_type_counts": {"0x8D": 13, "0x8C": 1}},
        }
        d1_scrub_room = {
            "room_hex": "0x019",
            "room_name": "Scrub Room",
            "role": "puzzle_room",
            "dungeon_id": "D1",
            "tier": "early",
            "enemy_count": 3,
            "hazard_sprite_count": 0,
            "sprites": {"total": 3, "enemy_type_counts": {"0x14": 1, "0xB8": 1, "0xA1": 1}},
        }
        oracle_dungeons = [
            {"dungeon_id": "D5", "name": "Glacia", "tier": "mid", "rooms": [d5_prop_room]},
            {"dungeon_id": "D4", "name": "Zora", "tier": "mid", "rooms": [d4_boss_room]},
            {"dungeon_id": "D1", "name": "Grotto", "tier": "early", "rooms": [d1_scrub_room]},
        ]
        corpus = {"rooms": [{"dungeon_id": "ep", "tier": "early", "enemy_count": 1, "hazard_sprite_count": 0, "sprites": {"total": 1, "enemy_type_counts": {"0xA7": 1}}}]}

        with TemporaryDirectory() as tmp:
            cat_path = Path(tmp) / "sprite_catalog.json"
            cat_path.write_text(json.dumps({
                "sprites": {
                    "$14": {"id_dec": 0x14, "primary_name": "Sprite_BusinessScrub", "paths": ["Sprites/Enemies/business_scrub.asm"]},
                    "$EF": {"id_dec": 0xEF, "primary_name": "Sprite_Poltergeist", "paths": ["Sprites/Enemies/poltergeist.asm"]},
                    "$A9": {"id_dec": 0xA9, "primary_name": "Sprite_Wolfos", "paths": ["Sprites/Bosses/wolfos.asm"]},
                    "$1D": {"id_dec": 0x1D, "primary_name": "Sprite_Darknut", "paths": ["Sprites/Enemies/darknut.asm"]},
                }
            }), encoding="utf-8")
            custom_enemies = roster_mod.load_custom_enemy_catalog(cat_path)

        self.assertIn("0xA9", custom_enemies)
        self.assertIn("0x1D", custom_enemies)
        self.assertNotIn("0x14", custom_enemies)
        self.assertNotIn("0xEF", custom_enemies)

        audit = roster_mod.analyze_enemy_roster({"dungeons": oracle_dungeons}, corpus, custom_enemies)
        by_id = {d["dungeon_id"]: d for d in audit["per_dungeon"]}
        self.assertEqual(by_id["D5"]["avg_enemies"], 0.0)
        self.assertFalse(by_id["D5"]["over_avg_enemy_budget"])
        self.assertEqual(by_id["D1"]["avg_enemies"], 1.0)
        self.assertEqual(audit["debloat_hitlist"], [])
        self.assertEqual(roster_mod.resolve_enemy_label("0xA1", custom_enemies), "Freezor")
        self.assertEqual(roster_mod.resolve_enemy_label("0xB8", custom_enemies), "SeaZoraNPC")
        self.assertEqual(roster_mod.resolve_enemy_label("0x02", custom_enemies), "UnusedSlot02")


if __name__ == "__main__":
    unittest.main()
