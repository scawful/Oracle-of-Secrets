#!/usr/bin/env python3
"""Synthetic dungeon graphs for Scripts/Build/check_softlocks.py."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

BUILD_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BUILD_DIR.parents[1]
if str(BUILD_DIR) not in sys.path:
    sys.path.insert(0, str(BUILD_DIR))

import check_softlocks as sl


def graph(edges, **kwargs):
    rooms = set(kwargs.pop("rooms", {1, 2, 3}))
    entrance = kwargs.pop("entrance", 1)
    base = sl.DungeonGraph(
        dungeon_id=kwargs.pop("dungeon_id", "T"),
        name="Test",
        rooms=rooms,
        entrance=entrance,
        exits=set(kwargs.pop("exits", {entrance})),
        goals=set(kwargs.pop("goals", {entrance})),
        edges=list(edges),
        keys=list(kwargs.pop("keys", [])),
        rewards=list(kwargs.pop("rewards", [])),
        internal_barriers=list(kwargs.pop("internal_barriers", [])),
    )
    return base


def rules(findings):
    return {(item.rule, item.room, item.status, item.allowlisted) for item in findings}


class SoftlockGraphTests(unittest.TestCase):
    def test_small_keys_cover_the_doors(self):
        found = sl.lint_graph(graph(
            [
                sl.Edge(1, 2, "door", lock="small_key", key_id="a"),
                sl.Edge(2, 3, "door", lock="small_key", key_id="b"),
            ],
            keys=[sl.KeySource(1, "small", "chest"), sl.KeySource(1, "small", "pot")],
        ))
        self.assertFalse(any(item.rule.startswith("key") for item in found), found)

    def test_key_deficit_when_sources_are_short(self):
        found = sl.lint_graph(graph(
            [
                sl.Edge(1, 2, "door", lock="small_key", key_id="a"),
                sl.Edge(2, 3, "door", lock="small_key", key_id="b"),
            ],
            keys=[sl.KeySource(1, "small", "chest")],
        ))
        self.assertIn(("key_deficit", None, "fact", False), rules(found))

    def test_internal_key_door_counts_toward_the_deficit(self):
        found = sl.lint_graph(graph(
            [sl.Edge(1, 2, "door")],
            rooms={1, 2},
            keys=[sl.KeySource(1, "small", "chest")],
            internal_barriers=[sl.Edge(1, 1, "door", lock="small_key", key_id="int"),
                               sl.Edge(1, 1, "door", lock="small_key", key_id="int2")],
        ))
        self.assertIn(("key_deficit", None, "fact", False), rules(found))

    def test_key_behind_its_own_door(self):
        found = sl.lint_graph(graph(
            [sl.Edge(1, 2, "door", lock="small_key", key_id="a")],
            rooms={1, 2},
            keys=[sl.KeySource(2, "small", "chest")],
        ))
        self.assertIn(("key_behind_lock", 1, "fact", False), rules(found))
        self.assertFalse(any(item.rule == "key_deficit" for item in found))

    def test_big_key_before_the_door_and_chest(self):
        found = sl.lint_graph(graph(
            [sl.Edge(1, 2, "door", lock="big_key")],
            rooms={1, 2},
            keys=[sl.KeySource(1, "big", "chest")],
            rewards=[sl.Reward(2, "Big Chest", needs_big_key=True)],
        ))
        self.assertFalse(any(item.rule.startswith("big_key") for item in found), found)

    def test_big_key_missing(self):
        found = sl.lint_graph(graph(
            [sl.Edge(1, 2, "door", lock="big_key")],
            rooms={1, 2},
        ))
        self.assertIn(("big_key_missing", 1, "fact", False), rules(found))

    def test_big_key_behind_the_big_door(self):
        found = sl.lint_graph(graph(
            [sl.Edge(1, 2, "door", lock="big_key")],
            rooms={1, 2},
            keys=[sl.KeySource(2, "big", "chest")],
        ))
        self.assertIn(("big_key_late", 2, "fact", False), rules(found))

    def test_big_key_inside_the_big_chest(self):
        found = sl.lint_graph(graph(
            [],
            rooms={1},
            keys=[sl.KeySource(1, "big", "big_chest", in_big_chest=True)],
            rewards=[sl.Reward(1, "Big Chest", needs_big_key=True)],
        ))
        self.assertIn(("big_key_late", 1, "fact", False), rules(found))

    def test_hole_to_the_boss_is_forward(self):
        found = sl.lint_graph(graph(
            [
                sl.Edge(1, 2, "hole", one_way=True),
                sl.Edge(2, 3, "door"),
            ],
            goals={3},
        ))
        self.assertFalse(any(item.rule == "one_way_trap" for item in found), found)

    def test_hole_into_a_sealed_room_is_a_trap(self):
        found = sl.lint_graph(graph(
            [sl.Edge(1, 2, "hole", one_way=True)],
            rooms={1, 2},
        ))
        self.assertIn(("one_way_trap", 2, "fact", False), rules(found))

    def test_uncertain_ledge_is_suspect(self):
        found = sl.lint_graph(graph(
            [sl.Edge(1, 2, "ledge", one_way=True, certain=False)],
            rooms={1, 2},
        ))
        self.assertIn(("one_way_trap", 2, "suspect", False), rules(found))

    def test_one_way_shutter_back_to_the_entrance_is_clear(self):
        found = sl.lint_graph(graph(
            [sl.Edge(2, 1, "one_way_shutter", one_way=True), sl.Edge(1, 2, "door")],
            rooms={1, 2},
        ))
        self.assertFalse(any(item.rule == "one_way_trap" for item in found), found)

    def test_unreachable_room_and_reward(self):
        found = sl.lint_graph(graph(
            [sl.Edge(1, 2, "door")],
            rewards=[sl.Reward(3, "Small Key")],
            keys=[sl.KeySource(3, "small", "sprite")],
        ))
        self.assertIn(("unreachable_room", 3, "fact", False), rules(found))
        self.assertIn(("unreachable_reward", 3, "fact", False), rules(found))

    def test_allowlist_does_not_fail_the_process(self):
        dungeon = graph([sl.Edge(1, 2, "hole", one_way=True)], rooms={1, 2}, dungeon_id="T")
        allow = ({"dungeon": "T", "rule": "one_way_trap", "room": 2, "reason": "designed drop exit"},)
        found = sl.lint_dungeon(dungeon, allow)
        self.assertTrue(found[0].allowlisted)
        self.assertEqual(found[0].allow_reason, "designed drop exit")
        report = sl.build_report([dungeon], allow)
        self.assertEqual(sl.exit_code(report), 0)
        self.assertIn("$002", sl.format_report(report))

    def test_allowlist_requires_a_reason(self):
        with self.assertRaises(ValueError):
            sl.validate_allowlist(({"dungeon": "T", "rule": "one_way_trap"},))

    def test_documented_allowlist_is_well_formed(self):
        sl.validate_allowlist(sl.ALLOWLIST)
        self.assertIsInstance(sl.ALLOWLIST, tuple)


class SoftlockLoaderTests(unittest.TestCase):
    def test_specs_include_metadata_registry_and_expanded(self):
        specs = {spec.dungeon_id: spec for spec in sl.load_specs(REPO_ROOT)}
        self.assertEqual(specs["D1_mushroom_grotto"].entrance, 0x4A)
        self.assertIn(0x5A, specs["D1_mushroom_grotto"].rooms)
        self.assertIn(0x98, specs["D6_goron_mines"].rooms)
        self.assertEqual(specs["D6_goron_mines"].boss_room, 0xC8)
        self.assertIn("D8_fractured_spire", specs)
        self.assertTrue(any(key.startswith("expanded_") for key in specs))

    def test_big_key_backside_is_not_a_second_small_key(self):
        spec = sl.DungeonSpec("T", "Test", {0x10, 0x11, 0x20}, 0x10)
        payloads = {
            0x10: {"doors": [
                {"direction": "South", "type_id": "0x1C", "position": 8},
                {"direction": "East", "type_id": "0x1C", "position": 7},
                {"direction": "West", "type_id": "0x1C", "position": 7},
            ], "pot_items": {"items": [{"item_id": "0x08"}]},
               "sprites": [{"sprite_id": "0xE4", "key_drop": 0}]},
            0x20: {"doors": [{"direction": "North", "type_id": "0x1E", "position": 2}],
                   "sprites": [{"sprite_id": "0x24", "key_drop": 1}]},
            0x11: {"doors": [{"direction": "West", "type_id": "0x1C", "position": 1}],
                   "chests": [{"item_name": "Small Key", "is_big_chest": False},
                              {"item_name": "Big Key", "is_big_chest": False}]},
        }
        built = sl.graph_from_room_payloads(spec, payloads)
        small = {edge.key_id for edge in built.edges + built.internal_barriers if edge.lock == "small_key"}
        big = [edge for edge in built.edges if edge.lock == "big_key"]
        self.assertEqual(len(small), 2)
        self.assertEqual(len(big), 1)
        self.assertEqual(sum(1 for key in built.keys if key.kind == "small"), 4)
        self.assertFalse(any(item.rule == "key_deficit" for item in sl.lint_graph(built)))
        self.assertFalse(any(item.rule == "big_key_late" for item in sl.lint_graph(built)))

    def test_hole_does_not_climb_back_to_the_upper_room(self):
        rom = bytearray(16)
        rom[9] = 0x30
        spec = sl.DungeonSpec("T", "Test", {0x20, 0x30}, 0x30)
        payloads = {
            0x20: {
                "objects": [{"object_id": "0x0A4"}],
                "inspection": {"room_header_pc": "0x0"},
            },
            0x30: {"doors": [{"direction": "South", "type_id": "0x0A", "position": 7}]},
        }
        built = sl.graph_from_room_payloads(spec, payloads, bytes(rom))
        holes = [edge for edge in built.edges if edge.kind == "hole"]
        self.assertEqual([(edge.src, edge.dst, edge.one_way, edge.certain) for edge in holes], [(0x20, 0x30, True, True)])
        found = sl.lint_graph(built)
        self.assertIn(("unreachable_room", 0x20, "fact", False), rules(found))
        self.assertFalse(any(item.rule == "one_way_trap" for item in found), found)

    def test_pit_damage_room_does_not_drop(self):
        rom = bytearray(sl.PIT_DAMAGE_EXT_PC + 8)
        rom[9] = 0x05  # hole byte outside the set
        rom[sl.PIT_DAMAGE_EXT_PC:sl.PIT_DAMAGE_EXT_PC + 6] = bytes([0x0B, 0x00, 0x20, 0x00, 0x00, 0x00])
        self.assertEqual(sl.pit_damage_rooms(bytes(rom)), frozenset({0x0B, 0x20}))
        spec = sl.DungeonSpec("T", "Test", {0x20, 0x30}, 0x30)
        payloads = {
            0x20: {"objects": [{"object_id": "0x0A4"}], "inspection": {"room_header_pc": "0x0"}},
            0x30: {"doors": [{"direction": "South", "type_id": "0x0A", "position": 7}]},
        }
        built = sl.graph_from_room_payloads(spec, payloads, bytes(rom))
        self.assertFalse(any(item.rule == "hole_leaves_set" for item in built.notes), built.notes)
        forced = sl.graph_from_room_payloads(spec, payloads, bytes(rom), {0x20: {"forced_drop_cells": 4}})
        self.assertTrue(any(item.rule == "hole_leaves_set" for item in forced.notes), forced.notes)


if __name__ == "__main__":
    unittest.main()
