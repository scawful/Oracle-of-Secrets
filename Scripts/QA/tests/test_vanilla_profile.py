#!/usr/bin/env python3
"""Unit tests for vanilla ALTTP (--vanilla) support across Oracle QA tools."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

QA_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = QA_DIR.parents[1]
for p in (str(QA_DIR), str(REPO_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import block_solver  # noqa: E402
import difficulty_census  # noqa: E402
import layer_lint  # noqa: E402
import prewalk  # noqa: E402
import vanilla_profile  # noqa: E402


def _make_colmaps(room_id: int, fill_a: int = 0x00, fill_b: int = 0x00) -> layer_lint.RoomCollisionMaps:
    row_a = tuple([fill_a] * layer_lint.COLMAP_SIZE)
    row_b = tuple([fill_b] * layer_lint.COLMAP_SIZE)
    return layer_lint.RoomCollisionMaps(
        room_id=room_id,
        colmapa=tuple([row_a] * layer_lint.COLMAP_SIZE),
        colmapb=tuple([row_b] * layer_lint.COLMAP_SIZE),
    )


class TestVanillaProfileMetadata(unittest.TestCase):
    def test_twelve_main_dungeons_plus_prologue(self) -> None:
        self.assertEqual(len(vanilla_profile.VANILLA_MAIN_12_IDS), 12)
        self.assertIn("HC", vanilla_profile.VANILLA_DUNGEON_BY_ID)
        self.assertEqual(len(vanilla_profile.VANILLA_DUNGEONS), 13)
        for did in ("EP", "DP", "TH", "AT", "PD", "SP", "SW", "TT", "IP", "MM", "TR", "GT"):
            self.assertIn(did, vanilla_profile.VANILLA_MAIN_12_IDS)
            d = vanilla_profile.VANILLA_DUNGEON_BY_ID[did]
            self.assertIn(d.entrance_room, d.rooms)
            self.assertIn(d.boss_room, d.rooms)
            self.assertGreaterEqual(d.expected_hearts, 3)

    def test_no_duplicate_rooms_across_vanilla_dungeons(self) -> None:
        seen: dict[int, str] = {}
        for d in vanilla_profile.VANILLA_DUNGEONS:
            for r in d.rooms:
                self.assertNotIn(r, seen, f"room 0x{r:02X} duplicated in {d.stop_id} and {seen.get(r)}")
                seen[r] = d.stop_id

    def test_is_vanilla_rom_detection(self) -> None:
        vanilla_bytes = bytes(vanilla_profile.VANILLA_ROM_SIZE)
        self.assertTrue(vanilla_profile.is_vanilla_rom(vanilla_bytes))

        oracle_bytes = bytearray(vanilla_profile.OOSX_META_PC + 0x20)
        oracle_bytes[vanilla_profile.OOSX_META_PC:vanilla_profile.OOSX_META_PC + 6] = b"OOSX\x01\x00"
        self.assertFalse(vanilla_profile.is_vanilla_rom(bytes(oracle_bytes)))

    def test_vanilla_capabilities_exclude_oracle_mechanics(self) -> None:
        self.assertEqual(vanilla_profile.VANILLA_CAPABILITIES, frozenset({"foot", "unreachable"}))
        self.assertFalse(vanilla_profile.VANILLA_FEATURES["has_rocs_feather"])
        self.assertFalse(vanilla_profile.VANILLA_FEATURES["has_minecart_tracks"])
        self.assertFalse(vanilla_profile.VANILLA_FEATURES["has_masks"])
        self.assertFalse(vanilla_profile.VANILLA_FEATURES["has_zscustom_overworld"])


class TestDifficultyCensusVanilla(unittest.TestCase):
    def test_vanilla_census_uses_vanilla_stops_and_auto_mail(self) -> None:
        census_json = {
            "rooms": [
                {
                    "room": "0x0C9",  # Eastern Palace (3H, green)
                    "enemies": [
                        {
                            "sprite_id": "0x24",
                            "name": "BlueMiri",
                            "count": 2,
                            "damage": 3,  # green=8 (1.0H > 0.75H threshold at 3H)
                            "placements": [{"x": 16, "y": 16}],
                        }
                    ],
                },
                {
                    "room": "0x098",  # Misery Mire (12H, blue mail in auto)
                    "enemies": [
                        {
                            "sprite_id": "0x81",
                            "name": "Wizzrobe",
                            "count": 1,
                            "damage": 6,  # green=32 (4H), blue=16 (2H <= 3.0H threshold at 12H)
                            "placements": [{"x": 16, "y": 16}],
                        }
                    ],
                },
            ]
        }
        report = difficulty_census.run_difficulty_census(
            census_json=census_json,
            selected_stops={"EP", "MM"},
            mail="auto",
            vanilla=True,
        )
        self.assertEqual(report["profile"], "vanilla")
        self.assertEqual(report["total_rooms_checked"], 2)
        stops = {s["stop"]: s for s in report["stops"]}
        self.assertEqual(stops["EP"]["hearts"], 3)
        self.assertEqual(stops["EP"]["one_hit_danger_rooms"], 1)
        self.assertEqual(stops["MM"]["hearts"], 12)
        self.assertEqual(stops["MM"]["one_hit_danger_rooms"], 0)
        self.assertEqual(stops["MM"]["max_hit_hearts"], 2.0)

    def test_z3ed_key_balance_tolerates_rc1_with_json(self) -> None:
        fake = mock.Mock(returncode=1, stdout='[INFO] hi\n{"Dungeon Key Balance": {"dungeons": []}}', stderr="short")
        with mock.patch.object(difficulty_census.subprocess, "run", return_value=fake):
            out = difficulty_census.run_z3ed_key_balance(Path("z3ed"), Path("zelda3.sfc"))
        self.assertIn("Dungeon Key Balance", out)


class TestPrewalkVanilla(unittest.TestCase):
    def test_vanilla_strips_feather_and_cart_capabilities(self) -> None:
        audit_doc = {
            "Dungeon Path Audit": {
                "rooms": [
                    {
                        "room_id_hex": "0xC9",
                        "portals": [],
                        "portal_pairs": [
                            {"from_portal_id": "0xC9:A", "to_portal_id": "0xC9:B", "min_capability": "foot"},
                            {"from_portal_id": "0xC9:B", "to_portal_id": "0xC9:C", "min_capability": "feather"},
                        ],
                    }
                ]
            }
        }
        spec = {
            "dungeon": "EP",
            "name": "Eastern Palace",
            "default_capabilities": ["foot", "feather", "cart"],
            "rooms": ["0xC9"],
            "legs": [
                {"id": "walk_leg", "room": "0xC9", "from": "0xC9:A", "to": "0xC9:B"},
                {"id": "feather_leg", "room": "0xC9", "from": "0xC9:B", "to": "0xC9:C"},
            ],
        }
        res_oracle = prewalk.evaluate_route(spec, audit_doc, vanilla=False)
        self.assertTrue(res_oracle["passed"])

        res_vanilla = prewalk.evaluate_route(spec, audit_doc, vanilla=True)
        self.assertEqual(res_vanilla["profile"], "vanilla")
        self.assertFalse(res_vanilla["passed"])
        self.assertEqual(len(res_vanilla["failures"]), 1)
        self.assertEqual(res_vanilla["failures"][0]["id"], "feather_leg")
        self.assertEqual(res_vanilla["failures"][0]["held_capabilities"], ["foot"])


class TestLayerLintVanilla(unittest.TestCase):
    def test_vanilla_does_not_exempt_oracle_sprites_a3_and_d5(self) -> None:
        sp_a3 = layer_lint.SpriteEntry(0, 0xA3, "KholdstareShell", 8, 8, 0, 0)
        sp_d5 = layer_lint.SpriteEntry(1, 0xD5, "VanillaD5", 10, 10, 0, 0)
        self.assertFalse(layer_lint.is_kill_target_sprite(sp_a3, vanilla=False))
        self.assertFalse(layer_lint.is_kill_target_sprite(sp_d5, vanilla=False))
        self.assertTrue(layer_lint.is_kill_target_sprite(sp_a3, vanilla=True))
        self.assertTrue(layer_lint.is_kill_target_sprite(sp_d5, vanilla=True))


class TestBlockSolverVanilla(unittest.TestCase):
    def test_vanilla_ignores_d5_and_oracle_pit_recovery(self) -> None:
        # Room 0xAF is in Oracle PIT_RECOVERY_ROOMS and has a $D5 sprite
        sp_d5 = layer_lint.SpriteEntry(0, 0xD5, "VanillaD5", 10, 10, 0, 0)
        room = layer_lint.RoomData(
            room_id=0xAF,
            name="Ice Palace 0xAF",
            tag1=0,
            tag2=0,
            bg2_mode=0,
            collision_mode=0,
            layout=0,
            sprites=(sp_d5,),
            doors=(),
        )
        colmaps = _make_colmaps(0xAF, fill_a=0x00, fill_b=0x00)
        rep_oracle = block_solver.solve_room(room, colmaps, vanilla=False)
        self.assertTrue(rep_oracle.pit_recovery)
        self.assertEqual(len(rep_oracle.blocks), 1)

        rep_vanilla = block_solver.solve_room(room, colmaps, vanilla=True)
        self.assertFalse(rep_vanilla.pit_recovery)
        self.assertFalse(rep_vanilla.cross_floor_drop)
        self.assertEqual(len(rep_vanilla.blocks), 0)
        self.assertEqual(rep_vanilla.status, "no_blocks")


class TestFullOracleBaseline(unittest.TestCase):
    def test_full_oracle_catalog_covers_all_12_main_and_4_wings(self) -> None:
        import vanilla_baseline

        ids = [d["id"] for d in vanilla_baseline.ORACLE_FULL_DUNGEONS]
        self.assertEqual(len(ids), len(set(ids)), "Duplicate Oracle dungeon IDs")
        main_ids = [d["id"] for d in vanilla_baseline.ORACLE_FULL_DUNGEONS if d["is_main_campaign"]]
        wing_ids = [d["id"] for d in vanilla_baseline.ORACLE_FULL_DUNGEONS if not d["is_main_campaign"]]
        self.assertEqual(
            main_ids,
            ["D1", "D2", "D3", "S1", "D4", "D5", "S2", "D6", "D7", "S3", "D8", "FORT"],
        )
        self.assertEqual(wing_ids, ["S0", "FPC", "ALC", "MSC"])
        for d in vanilla_baseline.ORACLE_FULL_DUNGEONS:
            self.assertIn(d["maturity"], {"playable", "beta", "wip"})
            self.assertIn(d["tier"], vanilla_baseline.TIER_BASELINE_HEARTS)

    def test_compute_oracle_row_supports_unrouted_dungeon_and_blue_red_mail(self) -> None:
        import vanilla_baseline

        spec = next(d for d in vanilla_baseline.ORACLE_FULL_DUNGEONS if d["id"] == "D4")
        scorer_entry = {
            "dungeon_id": "D4",
            "summary": {
                "room_count": 4,
                "topology": {"dead_end_ratio": 0.25, "loop_count": 1, "max_depth": 3},
                "distinct_puzzles": ["water_control", "push_block"],
                "pacing": {"escalation_slope": 0.5, "breather_ratio": 0.75},
                "role_mix": {"entrance": 0.25, "puzzle_room": 0.5, "boss": 0.25},
            },
            "layer1_invariants": {"error_count": 0, "warning_count": 0, "findings": []},
            "rooms": [
                {"room_id": 0x28, "enemy_count": 0, "hazard_sprite_count": 0},
                {"room_id": 0x16, "enemy_count": 4, "hazard_sprite_count": 2},
                {"room_id": 0x45, "enemy_count": 3, "hazard_sprite_count": 1},
                {"room_id": 0x06, "enemy_count": 1, "hazard_sprite_count": 0},
            ],
        }
        row = vanilla_baseline._compute_oracle_dungeon_row(
            "D4",
            spec["name"],
            spec["tier"],
            None,
            scorer_entry,
            {"max_hit_hearts": 4.0, "flagged_rooms": 4, "one_hit_danger_rooms": 4, "hazard_near_path_rooms": 2},
            None,
            0,
            0,
            dict(spec, key_surplus=4),
            census_blue={"max_hit_hearts": 3.0, "flagged_rooms": 3},
            census_red={"max_hit_hearts": 2.0, "flagged_rooms": 2},
        )
        self.assertEqual(row["maturity"], "beta")
        self.assertEqual(row["metrics"]["combat_rest_rhythm"], 0.25)
        self.assertEqual(row["metrics"]["breather_ratio"], 0.75)
        self.assertEqual(row["metrics"]["damage_to_heart_ratio"], 0.667)
        self.assertEqual(row["raw"]["damage_to_heart_blue_mail"], 0.5)
        self.assertEqual(row["raw"]["damage_to_heart_red_mail"], 0.333)
        self.assertEqual(row["metrics"]["key_surplus"], 4)


if __name__ == "__main__":
    unittest.main()
