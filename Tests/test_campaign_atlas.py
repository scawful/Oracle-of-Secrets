"""Focused source-join and controller target tests for the campaign atlas."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
import campaign_atlas as atlas


class FakeOverworld:
    capacity = 192
    rom = bytes(0x1548C) + bytes((255,))

    def read_entrances(self):
        records = [
            {"ow_ent_index": 0, "entrance_id": 1, "room_id": 0x104,
             "map_id": 0x34, "parent_id": 0x33, "size": 1, "tile_cell": 0x0C36,
             "local_tile_x": 27, "local_tile_y": 24},
        ]
        records.extend([
            {**records[0], "ow_ent_index": 1, "tile_cell": 0x8C36},
            {**records[0], "ow_ent_index": 2, "size": 0, "local_tile_x": 34},
        ])
        return records

    def parent_and_size(self, area):
        return (0x33, 1) if area in (0x33, 0x34, 0x3B, 0x3C) else (area, 0)

    def read_exits(self):
        return [{"room_id": 0x104, "parent_id": 0x33, "world_x": 1976,
                 "world_y": 3448, "exit_id": 0}]


class CampaignAtlasTest(unittest.TestCase):
    def setUp(self):
        self.context = FakeOverworld()
        self.instance = atlas.CampaignAtlas.__new__(atlas.CampaignAtlas)
        self.instance.context = self.context
        self.instance._entrances = None
        self.instance.geometry_issues = {}
        self.instance.rom_sha256 = "private-rom-fixture"
        door = {"direction": "South", "type_id": "0x12",
                "bounds_px": {"x": 368, "y": 472, "width": 32, "height": 24}}
        self.instance._rooms = {0x104: {"doors": [door], "direct_entrances": {
            "entrances": [{"x": 2424, "y": 8664}],
        }}}
        self.outside = {"indoors": 0, "area": 0x33, "room": 0x104, "x": 1976, "y": 3467}

    def test_joined_registered_marker_builds_transition_to_exact_room(self):
        rows = self.instance.available_entrances(self.outside)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["area"], rows[0]["screen"]), (0x33, 0x34))
        goal = self.instance.entrance_goal(1, self.outside)
        self.assertEqual(goal["atlas"]["anchor"], [1968, 3456])
        self.assertEqual((goal["x"], goal["y"], goal["direction"]), (1976, 3468, "up"))
        self.assertEqual(goal["destination"], {"indoors": 1, "room": 0x104})
        self.assertIsNone(self.instance.entrance_goal(1, self.outside | {"area": 0x21}))

    def test_native_expanded_entrance_id_and_overflow_use_versioned_planes(self):
        rom = bytearray(0x342040)
        def write(pc, value, width=2):
            rom[pc:pc + width] = value.to_bytes(width, "little")
        rom[0x01599F:0x0159A6] = bytes.fromhex("22 08 F0 0F BD 00 80")
        rom[0x342000:0x342006] = bytes.fromhex("4F 4F 53 58 01 00")
        rom[0x342011:0x342014] = bytes.fromhex("81 00 01")
        write(0x34200A, 256)
        write(0x34201C, 0x5E8000, 4)
        for (screens, tiles, ids, count) in ((0x0DB96F, 0x0DBA71, 0x0DBB73, 129),
                                              (0x2F0000, 0x2F0100, 0x2F0200, 127)):
            rom[screens:screens + count * 2] = b"\xff" * (count * 2)
            rom[tiles:tiles + count * 2] = b"\xff" * (count * 2)
            write(screens, 0x63)
            write(tiles, 0x035C)
            write(ids, 0x86 if count == 129 else 0x33, 1)
        for eid, room, dungeon in ((0x86, 0x140, 0x0C), (0x33, 0x101, 0xFF)):
            write(0x78000 + 2 * eid, room)
            write(0x79800 + eid, dungeon, 1)
        context = FakeOverworld()
        context.rom = rom
        context.parent_and_size = lambda area: (area, 1)
        records = atlas.entrance_records(context)
        ext = {row["entrance_id"]: row for row in records if row["entrance_id"] != 1}
        self.assertEqual((ext[0x86]["room"], ext[0x86]["dungeon_id"]), (0x140, 0x0C))
        self.assertEqual((ext[0x33]["x"], ext[0x33]["y"]), (2272, 2144))
        self.assertEqual(ext[0x33]["source"], "native_oosx_entrance_table")
        rom[0x342004] = 2
        self.assertNotIn(0x33, {row["entrance_id"] for row in atlas.entrance_records(context)})

    def test_unsupported_descriptor_is_cached_and_only_disables_dungeon_geometry(self):
        self.instance.z3ed = Path("/qualified/bin/z3ed")
        self.instance.rom_path = Path("/private/controlled.sfc")
        self.instance.timeout = 1
        self.instance._graphs = {}
        self.instance._rooms = {}
        with patch.object(atlas, "read_json", side_effect=ValueError(
                "Unsupported or malformed expanded dungeon room metadata: unsupported descriptor version")) as read:
            self.assertEqual(self.instance.dungeon_rooms(0x26), [])
            self.assertEqual(self.instance.dungeon_rooms(0x26), [])
            self.assertEqual(self.instance.room_description(0x4A), {})
            self.assertEqual(read.call_count, 1)
            self.assertEqual(self.instance.entrance_goal(1, self.outside)["destination"],
                             {"indoors": 1, "room": 0x104})
        self.assertIn("descriptor version", self.instance.geometry_issues["dungeon_descriptor"])

    def test_configured_geometry_reader_is_used_without_changing_the_pin(self):
        self.instance.z3ed = Path("/qualified/specific/z3ed")
        self.instance.rom_path = Path("/private/controlled.sfc")
        self.instance.timeout = 1
        self.instance._graphs = {}
        self.instance._rooms = {}
        with patch.object(atlas, "read_json", side_effect=[
                {"room_graph": {"rooms": [{"room_id": "0x04A"}], "door_edges": []}},
                {"room_id": 0x04A, "doors": []},
        ]) as read:
            self.assertEqual(self.instance.dungeon_rooms(0x26), [0x4A])
            self.assertEqual(self.instance.room_description(0x4A)["room_id"], 0x4A)
            self.assertTrue(all(call.args[0] == self.instance.z3ed for call in read.call_args_list))

    def test_underworld_exit_uses_interior_door_geometry(self):
        inside = self.outside | {"indoors": 1}
        goal = self.instance.underworld_exit_goal(inside)
        self.assertEqual((goal["x"], goal["y"], goal["direction"]), (2424, 8648, "down"))
        self.assertEqual(goal["destination"], {"indoors": 0, "area": 0x33})
        self.instance._rooms[0x104]["doors"].append({
            "direction": "North", "type_id": "0x12",
            "bounds_px": {"x": 368, "y": 0, "width": 32, "height": 24},
        })
        self.assertIsNone(self.instance.underworld_exit_goal(inside))

    def test_seam_requires_normal_walk_probes_on_both_sides(self):
        # North wall of screen 33 with one conservative walkable corridor.
        self.instance.walkable = lambda world, x, y: world == 0 and 1968 <= x <= 1991
        goal = self.instance.seam_goal(self.outside, 0x2B)
        self.assertEqual(goal["direction"], "up")
        self.assertEqual(goal["atlas"]["screens"], [0x33, 0x2B])
        self.assertEqual(goal["destination"], {"indoors": 0, "area": 0x2B})
        self.assertTrue(goal["atlas"]["terrain_only"])
        self.assertIsNone(self.instance.seam_goal(self.outside, 0x73))
        self.instance.walkable = lambda world, x, y: y >= 3072
        self.assertIsNone(self.instance.seam_goal(self.outside, 0x2B))

    def test_minish_terrain_requires_eligible_quadrants_and_observed_form(self):
        self.instance._body_tiles = {(0, 2, 2): (0x65, 0x48, 0x01, 0x02)}
        self.assertFalse(self.instance.walkable(0, 32, 32))
        self.assertTrue(self.instance.walkable(0, 32, 32, mode="minish_nocut"))
        self.assertFalse(self.instance.walkable(0, 32, 40, mode="minish_nocut"))
        self.instance._body_tiles[(0, 2, 2)] = (0x65, 0x50, 0, 0)
        self.assertFalse(self.instance.walkable(0, 32, 32, mode="minish_nocut"))
        start = self.outside | {"x": 1600, "y": 3200}
        goal = {"kind": "waypoint", "x": 1608, "y": 3200, "tolerance": 1}
        self.instance.walkable = lambda world, x, y, *, mode="normal": mode == "minish_nocut"
        self.assertIsNone(self.instance.waypoints(start, goal))
        self.assertTrue(self.instance.waypoints(start | {"current_form": 5}, goal))

    def test_walk_astar_uses_body_lattice_to_find_detour(self):
        start = self.outside | {"x": 1600, "y": 3200}
        goal = {"kind": "waypoint", "x": 1680, "y": 3200, "tolerance": 2}
        self.instance.walkable = lambda world, x, y: not (1632 <= x <= 1648 and 3200 <= y <= 3248)
        route = self.instance.waypoints(start, goal)
        self.assertTrue(route)
        self.assertEqual((route[-1]["x"], route[-1]["y"]), (1680, 3200))
        self.assertTrue(any(point["y"] <= 3176 for point in route))
        self.assertTrue(all(point["scope"] == {"indoors": 0, "area": 0x33} for point in route))
        self.assertIsNone(self.instance.waypoints(start, goal, max_nodes=1))

    def test_walk_astar_routes_around_an_observed_failed_edge(self):
        start = self.outside | {"x": 1600, "y": 3200}
        goal = {"kind": "waypoint", "x": 1608, "y": 3200, "tolerance": 1}
        self.instance.walkable = lambda world, x, y: True
        direct = self.instance.waypoints(start, goal)
        self.assertEqual(len(direct), 1)
        reroute = self.instance.waypoints(start, goal, blocked=[(1601, 3201, "right")])
        self.assertGreater(len(reroute), 1)
        self.assertNotEqual((reroute[0]["x"], reroute[0]["y"]), (1608, 3200))

    def test_paired_door_goal_joins_graph_to_exact_current_room_geometry(self):
        room, target = 0x104, 0x105
        self.instance._graphs = {1: {"door_edges": [
            {"strong": True, "kind": "door", "role": "neighbor", "is_exit": False,
             "from": "0x104", "to": "0x105", "type": "door_east",
             "tile_x": 58, "tile_y": 47, "door_type": "Normal Door"},
        ]}}
        self.instance._rooms[room]["doors"].append({
            "direction": "East", "type": "Normal Door", "type_id": "0x00",
            "tile_x": 58, "tile_y": 47,
            "bounds_px": {"x": 472, "y": 368, "width": 24, "height": 32},
        })
        inside = {"indoors": 1, "room": room, "x": 2424, "y": 8664, "link_layer": 0}
        goal = self.instance.dungeon_goal(inside, target, entrance_id=1)
        self.assertEqual((goal["x"], goal["y"], goal["direction"]), (2504, 8560, "right"))
        self.assertEqual(goal["destination"], {"indoors": 1, "room": 0x105})
        self.assertIsNone(self.instance.dungeon_goal(inside, target, entrance_id=1,
                                                     blocked=[(room, 58, 47)]))
        self.assertIsNone(self.instance.dungeon_goal(inside | {"link_layer": 1}, target,
                                                     entrance_id=1))
        fallback = self.instance.dungeon_goal(inside, 0x106, entrance_id=1, escape=True)
        self.assertEqual(fallback["atlas"]["fallback"], "no_qualified_dungeon_route")

    def test_paired_door_bfs_respects_key_consumption_and_excludes_ambiguous_ports(self):
        def edge(source, destination, door_type="Small Key Door", x=30):
            return {"strong": True, "kind": "door", "role": "neighbor", "is_exit": False,
                    "from": hex(source), "to": hex(destination), "type": "door_north",
                    "tile_x": x, "tile_y": 4, "door_type": door_type}

        graph = {"door_edges": [edge(0x4A, 0x3A), edge(0x3A, 0x2A)]}
        for keys in (0, 1):
            self.assertEqual(atlas.paired_door_paths(graph, 0x4A, 0x2A, layer=0, keys=keys,
                                                    blocked=set()), [])
        self.assertEqual(atlas.paired_door_paths(graph, 0x4A, 0x2A, layer=0, keys=2,
                                                blocked=set()), graph["door_edges"][:1])
        graph["door_edges"].append(edge(0x4A, 0x3A, "Big Key Door"))
        self.assertEqual(atlas.paired_door_paths(graph, 0x4A, 0x2A, layer=0, keys=2,
                                                blocked=set()), [])


if __name__ == "__main__":
    unittest.main()
