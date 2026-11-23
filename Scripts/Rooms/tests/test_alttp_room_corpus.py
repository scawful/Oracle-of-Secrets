"""Unit tests for the 296-room ALTTP corpus extractor & frozen baseline."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import alttp_room_corpus as corpus_mod

REPO_ROOT = Path(__file__).resolve().parents[3]
FROZEN_CORPUS = REPO_ROOT / "Data" / "benchmarks" / "alttp_vanilla_corpus.json"


def _make_blank_tile_rows(fill: int = 0x00, wall_border: bool = True) -> list[str]:
    grid = [[fill] * 64 for _ in range(64)]
    if wall_border:
        for i in range(64):
            for band in (0, 1, 2, 3, 60, 61, 62, 63):
                grid[band][i] = 0x01
                grid[i][band] = 0x01
    return [bytes(row).hex() for row in grid]


def _synth_room_bundle(
    room_id: int,
    *,
    name: str = "Test Room",
    tag1: int = 0,
    tag2: int = 0,
    objects: list[dict] | None = None,
    doors: list[dict] | None = None,
    sprites: list[dict] | None = None,
    chests: list[dict] | None = None,
    pot_items: list[dict] | None = None,
    stair_targets: list[int] | None = None,
    holewarp: int = 0,
    upper_rows: list[str] | None = None,
    lower_rows: list[str] | None = None,
    type_counts_upper: list[dict] | None = None,
    is_dark: bool = False,
    has_custom_collision: bool = False,
) -> tuple[dict, dict, bytes]:
    raw_rom = bytearray(0x20000)
    hdr_pc = 0x1000 + room_id * 16
    raw_rom[hdr_pc + 9] = holewarp & 0xFF
    for idx, st in enumerate((stair_targets or [])[:4]):
        raw_rom[hdr_pc + 10 + idx] = st & 0xFF

    if upper_rows is None:
        upper_rows = _make_blank_tile_rows(0x00, wall_border=True)
    if lower_rows is None:
        lower_rows = _make_blank_tile_rows(0x00, wall_border=False)

    if type_counts_upper is None:
        counts = {}
        for row_hex in upper_rows:
            for b in bytes.fromhex(row_hex):
                counts[b] = counts.get(b, 0) + 1
        type_counts_upper = [{"type": f"0x{k:02X}", "cells": v} for k, v in sorted(counts.items())]

    desc = {
        "room_id": f"0x{room_id:03X}",
        "room_name": name,
        "inspection": {"room_header_pc": f"0x{hdr_pc:X}"},
        "properties": {
            "blockset": 1,
            "spriteset": 1,
            "palette": 1,
            "layout": 0,
            "bg2_mode": 0,
            "collision_mode": 0,
            "effect": 0,
            "is_dark": is_dark,
            "tag1": tag1,
            "tag2": tag2,
            "object_count": len(objects or []),
        },
        "objects": objects or [],
        "doors": doors or [],
        "sprites": sprites or [],
        "chests": chests or [],
        "pot_items": {"items": pot_items or []},
        "staircases": [],
        "staircase_resolution": {"objects": []},
    }
    tt = {
        "has_custom_collision": has_custom_collision,
        "custom_collision_cells": 12 if has_custom_collision else 0,
        "layers": [
            {"layer": "upper", "type_counts": type_counts_upper, "rows": upper_rows},
            {"layer": "lower", "type_counts": [{"type": "0x00", "cells": 4096}], "rows": lower_rows},
        ],
    }
    return desc, tt, bytes(raw_rom)


class RoomCorpusUnitTests(unittest.TestCase):
    def test_usdasm_vs_oracle_tag_classification(self):
        # Vanilla USDASM ranges
        self.assertEqual(corpus_mod.classify_room_tag(0x09, is_oracle=False)[0], "kill_shutter")
        self.assertEqual(corpus_mod.classify_room_tag(0x0B, is_oracle=False)[0], "push_block")
        self.assertEqual(corpus_mod.classify_room_tag(0x13, is_oracle=False)[0], "push_block")
        self.assertEqual(corpus_mod.classify_room_tag(0x26, is_oracle=False)[0], "kill_push_block")
        self.assertEqual(corpus_mod.classify_room_tag(0x27, is_oracle=False)[0], "chest_spawn")
        self.assertEqual(corpus_mod.classify_room_tag(0x29, is_oracle=False)[0], "kill_chest")
        self.assertEqual(corpus_mod.classify_room_tag(0x33, is_oracle=False)[0], "torch_puzzle")
        self.assertEqual(corpus_mod.classify_room_tag(0x3F, is_oracle=False)[0], "boss_gate")
        self.assertEqual(corpus_mod.classify_room_tag(0x24, is_oracle=False)[0], "holes_trigger")

        # Oracle Holes0..Holes8 overrides only active when is_oracle=True
        self.assertEqual(corpus_mod.classify_room_tag(0x21, is_oracle=True)[0], "oracle_custom_floor_puzzle")
        self.assertEqual(corpus_mod.classify_room_tag(0x23, is_oracle=True)[0], "oracle_custom_minish_switch")
        self.assertEqual(corpus_mod.classify_room_tag(0x24, is_oracle=True)[0], "oracle_custom_somaria_socket")
        self.assertEqual(corpus_mod.classify_room_tag(0x34, is_oracle=True)[0], "oracle_custom_thin_ice_crumble")
        self.assertEqual(corpus_mod.classify_room_tag(0x39, is_oracle=True)[0], "oracle_custom_handler")
        self.assertEqual(corpus_mod.classify_room_tag(0x3A, is_oracle=True)[0], "oracle_custom_together_warp")

    def test_outer_door_bk_backside_dedup_and_pot_keys(self):
        # Verify outer vs internal position encoding (door_position.cc:59-66)
        self.assertTrue(corpus_mod.is_outer_door("North", 0))
        self.assertFalse(corpus_mod.is_outer_door("North", 6))
        self.assertTrue(corpus_mod.is_outer_door("West", 2))
        self.assertFalse(corpus_mod.is_outer_door("West", 9))
        self.assertFalse(corpus_mod.is_outer_door("South", 1))
        self.assertTrue(corpus_mod.is_outer_door("South", 8))
        self.assertFalse(corpus_mod.is_outer_door("East", 0))
        self.assertTrue(corpus_mod.is_outer_door("East", 7))

        # Build two adjacent rooms (0x010 South@pos8 0x1C <-> 0x020 North@pos2 0x1E BK door)
        # plus 0x010 East@pos7 0x1C <-> 0x011 West@pos1 0x1C parallel pair + pot key + key drop + 0xE4 key
        desc10, tt10, rom10 = _synth_room_bundle(
            0x010,
            doors=[
                {"direction": "South", "type_id": "0x1C", "type": "Small Key Door", "position": 8},
                {"direction": "East", "type_id": "0x1C", "type": "Small Key Door", "position": 7},
                {"direction": "West", "type_id": "0x1C", "type": "Small Key Door", "position": 7},  # internal West seam
            ],
            objects=[{"object_id": "0xFB1"}, {"object_id": "0xF99"}],
            pot_items=[{"item_id": "0x08"}, {"item_id": "0x1B"}],
            sprites=[{"sprite_id": "0xE4", "name": "Key", "key_drop": 0}],
        )
        desc20, tt20, _ = _synth_room_bundle(
            0x020,
            doors=[{"direction": "North", "type_id": "0x1E", "type": "Big Key Door", "position": 2}],
            sprites=[{"sprite_id": "0x24", "name": "Moblin", "key_drop": 1}],
        )
        desc11, tt11, _ = _synth_room_bundle(
            0x011,
            doors=[{"direction": "West", "type_id": "0x1C", "type": "Small Key Door", "position": 1}],
            chests=[{"item_name": "Big Key"}, {"item_name": "Small Key"}],
            objects=[{"object_id": "0xF99"}],
        )

        f10 = corpus_mod.extract_room_features(0x010, desc10, tt10, rom10, dungeon_id="T", tier="early")
        f20 = corpus_mod.extract_room_features(0x020, desc20, tt20, rom10, dungeon_id="T", tier="early")
        f11 = corpus_mod.extract_room_features(0x011, desc11, tt11, rom10, dungeon_id="T", tier="early")

        # small_chest_count must NOT subtract big_chest_count
        self.assertEqual(f10["chests"]["big_count"], 1)
        self.assertEqual(f10["chests"]["small_count"], 1)
        self.assertEqual(f10["pot_items"]["small_keys"], 1)
        self.assertEqual(f10["pot_items"]["switches"], 1)
        self.assertEqual(f10["sprites"]["freestanding_small_keys"], 1)

        summary = corpus_mod.compute_dungeon_summary("T", "Test", "early", [f10, f20, f11], [0x010])
        ke = summary["key_economy"]
        # 0x010 South <-> 0x020 North is excluded as Big Key backside!
        # Remaining: (0x010 East <-> 0x011 West) [1] + internal West seam on 0x010 [1] = 2 unique SK doors!
        self.assertEqual(ke["big_key_backsides_excluded"], 1)
        self.assertEqual(ke["unique_small_key_doors"], 2)
        self.assertEqual(ke["total_small_key_sources"], 4)  # 1 chest + 1 drop + 1 pot + 1 freestanding

    def test_directed_holewarp_does_not_climb_up(self):
        # Upper room 0x020 falls via holewarp to 0x030; 0x030 has entrance and NO stair back up
        desc20, tt20, rom20 = _synth_room_bundle(
            0x020,
            objects=[{"object_id": "0x0A4"}],  # pit/hole object
            holewarp=0x030,
        )
        desc30, tt30, rom30 = _synth_room_bundle(0x030)
        f20 = corpus_mod.extract_room_features(0x020, desc20, tt20, rom20, dungeon_id="T", tier="mid")
        f30 = corpus_mod.extract_room_features(0x030, desc30, tt30, rom30, dungeon_id="T", tier="mid")
        summary = corpus_mod.compute_dungeon_summary("T", "Test", "mid", [f20, f30], [0x030])
        self.assertEqual(summary["unreachable_rooms"], ["0x020"])

    def test_disjoint_interior_walkable_ratio_no_double_counting(self):
        # Fill interior quadrants cleanly: half shallow water (0x08), half solid statue (0x01) -> ~0.50, never double-counted
        grid = [[0x01] * 64 for _ in range(64)]
        for y in range(4, 28):
            for x in range(4, 28):
                grid[y][x] = 0x08 if x < 16 else 0x01
        rows = [bytes(r).hex() for r in grid]
        desc, tt, rom = _synth_room_bundle(0x010, upper_rows=rows)
        feat = corpus_mod.extract_room_features(0x010, desc, tt, rom, dungeon_id="T", tier="early")
        self.assertAlmostEqual(feat["interior_walkable_ratio"], 0.5, places=2)

    def test_frozen_vanilla_corpus_invariants(self):
        if not FROZEN_CORPUS.exists():
            self.skipTest(f"Frozen corpus not present at {FROZEN_CORPUS}")
        corpus = json.loads(FROZEN_CORPUS.read_text(encoding="utf-8"))
        self.assertEqual(corpus["room_count"], 296)
        self.assertEqual(corpus["dungeon_count"], 13)

        # Strict 5-tier monotonic difficulty progression
        tiers = corpus["tier_progression_summary"]
        means = [tiers[t]["mean_difficulty"] for t in ("intro", "early", "mid", "late", "endgame")]
        self.assertEqual(means, sorted(means))
        self.assertTrue(all(means[i] < means[i + 1] for i in range(len(means) - 1)), means)

        # Key roles must be populated
        by_role = corpus["baselines"]["by_role"]
        for req_role in (
            "boss", "miniboss", "entrance", "combat_arena",
            "puzzle_room", "gauntlet_corridor", "hub",
            "reward_vault", "safe_or_npc", "connector_or_stairwell",
        ):
            self.assertIn(req_role, by_role)
            self.assertGreaterEqual(by_role[req_role]["room_count"], 3)

        # 13/13 vanilla dungeons small-key solvent and >=12/13 zero-unreachable
        unreach_dungeons = 0
        for did, d in corpus["dungeons"].items():
            ke = d["key_economy"]
            self.assertGreaterEqual(
                ke["total_small_key_sources"],
                ke["unique_small_key_doors"],
                f"{did} SK deficit: {ke}",
            )
            if d["unreachable_rooms"]:
                unreach_dungeons += 1
        self.assertLessEqual(unreach_dungeons, 1)

    def test_oracle_custom_combat_sprites_and_oosr_east_west_doors(self):
        # Vanilla mode preserves original classes for IDs that collide with Oracle customs.
        self.assertEqual(corpus_mod.classify_sprite(0x05, "PullSwitch", is_oracle=False)[0], "interactive_prop")
        self.assertEqual(corpus_mod.classify_sprite(0xA4, "Bubble", is_oracle=False)[0], "hazard_sprite")
        self.assertEqual(corpus_mod.classify_sprite(0xCC, "Trinexx2", is_oracle=False)[0], "boss")
        self.assertEqual(corpus_mod.classify_sprite(0xCD, "Trinexx3", is_oracle=False)[0], "boss")

        # Oracle mode maps all 14 custom combat enemies to combat enemy tiers (never boss/hazard/prop).
        for sid in (0x05, 0x1D, 0x2C, 0x86, 0x9C, 0xA4, 0xA8, 0xA9, 0xAB, 0xAE, 0xB1, 0xB4, 0xCC, 0xCD):
            bucket, wt = corpus_mod.classify_sprite(sid, f"Custom0x{sid:02X}", is_oracle=True)
            self.assertTrue(bucket.startswith("enemy_"), f"0x{sid:02X} classified as {bucket}")
            self.assertGreater(wt, 0.0)

        # OOSR 0x130 East outer door resolves to 0x131, whereas West outer door does not wrap to 0x12F,
        # and North/South doors do not auto-link across OOSR rows.
        d130, t130, r130 = _synth_room_bundle(
            0x130,
            doors=[
                {"direction": "East", "type_id": "0x00", "type": "Normal Door", "position": 6},
                {"direction": "West", "type_id": "0x00", "type": "Normal Door", "position": 0},
                {"direction": "North", "type_id": "0x00", "type": "Normal Door", "position": 0},
            ],
            sprites=[{"sprite_id": "0xCC", "name": "Booki", "key_drop": 0}],
        )
        f130 = corpus_mod.extract_room_features(0x130, d130, t130, r130, dungeon_id="T", tier="shrine", is_oracle=True)
        self.assertNotEqual(f130["role"], "boss")
        self.assertEqual(f130["enemy_count"], 1)
        by_dir = {d["direction"]: d["target_room"] for d in f130["doors"]}
        self.assertEqual(by_dir["East"], 0x131)
        self.assertIsNone(by_dir["West"])
        self.assertIsNone(by_dir["North"])


if __name__ == "__main__":
    unittest.main()
