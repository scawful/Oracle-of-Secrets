"""Focused source-join and controller target tests for the campaign atlas."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
import campaign_atlas as atlas


class FakeOverworld:
    capacity = 192

    def parent_and_size(self, area):
        return (0x33, 1) if area in (0x33, 0x34, 0x3B, 0x3C) else (area, 0)

    def read_exits(self):
        return [{"room_id": 0x104, "parent_id": 0x33, "world_x": 1976,
                 "world_y": 3448, "exit_id": 0}]


class CampaignAtlasTest(unittest.TestCase):
    def setUp(self):
        self.context = FakeOverworld()
        records = {"Overworld Warps": {"warps": [
            {"type": "entrance", "deleted": False, "is_hole": False, "entrance_id": "0x01",
             "map_id": "0x34", "position": "(1968,3456)", "entrance_name": "Link's House"},
            {"type": "entrance", "deleted": True, "is_hole": False, "entrance_id": "0x01",
             "map_id": "0x33", "position": "(1,2)"},
            {"type": "entrance", "deleted": False, "is_hole": True, "entrance_id": "0x01",
             "map_id": "0x33", "position": "(3,4)"},
        ]}}
        dungeon = {"Dungeon Entrances": {"entrances": [
            {"entrance": "0x01", "room": "0x104", "dungeon_id": "0xFF"},
        ]}}
        self.instance = atlas.CampaignAtlas.__new__(atlas.CampaignAtlas)
        self.instance.context = self.context
        self.instance._entrances = atlas.entrance_records(records, dungeon, self.context)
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


if __name__ == "__main__":
    unittest.main()
