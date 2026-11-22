"""Regression checks for the Oracle room route audit."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dungeon_route_audit import (
    UW_VECTORS, check_door_access, check_pit_mask, check_rim, check_route,
    check_walk_surface, check_wall_contact, check_wall_join, door_faces, explore,
    inspect_construction, interaction_approaches, oriented_rim_corners, pathfind, rim_cells,
    room_interactions, tile_behaviors,
)
from dungeon_layout_preflight import final_writes


def painted(index, object_id, x, y, tiles):
    return {"object_index": index, "object_id_dec": object_id, "object_layer": 0,
            "object_x": x, "object_y": y, "tiles": [
                {"layer": bg, "x_tile": col, "y_tile": row,
                 "tile_id_dec": 1, "flags": 0} for bg, col, row in tiles
            ]}


class RouteAuditTest(unittest.TestCase):
    def test_rail_uses_the_compiled_handler(self):
        rom = bytearray(UW_VECTORS + 512)

        def bind(tile, address):
            offset = UW_VECTORS + tile * 2
            rom[offset:offset + 2] = address.to_bytes(2, "little")

        bind(0, 0xDC54)
        bind(0x20, 0xDC8B)
        bind(0xB0, 0xDC8B)
        self.assertEqual(tile_behaviors(rom)[0xB0], "pit")
        bind(0xB0, 0xDC54)
        self.assertEqual(tile_behaviors(rom)[0xB0], "rail")
        self.assertEqual(tile_behaviors(rom)[0x20], "pit")

    def test_separate_landings_and_unexpected_access(self):
        check = {"layer": "upper", "from_px": [8, 0], "to_px": [40, 0],
                 "expect_walk": False}
        # One row is narrower than Link, even though a tile-center search could cross it.
        narrow = pathfind.Grid.from_rows(["#########", "#...#...#", "#.......#",
                                         "#...#...#", "#########"])
        wide = pathfind.Grid.from_rows(["#########", "#.......#", "#.......#",
                                       "#.......#", "#########"])
        for grid, status in ((narrow, "walk_gate_holds"), (wide, "unexpected_walk_access")):
            with self.subTest(status=status):
                result = check_route(check, {"upper": grid}, {"upper": explore(grid)})
                self.assertEqual(result["status"], status)
                self.assertEqual(bool(result["path_px"]), status == "unexpected_walk_access")
        fallback = check_route(check, {"upper": narrow}, {"upper": explore(narrow)},
                               preview_incomplete=True)
        self.assertEqual(fallback["status"], "unverified_no_path")

    def test_blocked_exact_endpoint_is_unresolved(self):
        grid = pathfind.Grid.from_rows(["##..", "##..", "...."])
        check = {"layer": "upper", "from_px": [8, 0], "to_px": [24, 8], "expect_walk": False}
        self.assertEqual(check_route(check, {"upper": grid}, {"upper": explore(grid)})["status"],
                         "unresolved_endpoint")

    def test_peg_and_paired_pot_are_distinct(self):
        dossier = {"pot_items": {"items": [{"index": 0, "item_id": "0x05"}], "liftables": {"slots": [
            {"kind": "pot", "slot": 0, "plane": "lower", "tile_x": 3, "tile_y": 5,
             "drop": "paired", "drop_index": 0},
            {"kind": "hammer_peg", "slot": 1, "plane": "upper", "tile_x": 4, "tile_y": 5},
        ]}}}
        pot, peg = room_interactions(dossier)
        self.assertEqual((pot["layer"], pot["item"], pot["bounds_px"]), ("lower", "0x05", [24, 40, 16, 16]))
        self.assertEqual((peg["action"], peg["item"]), ("Hammer", None))
        full = [1] * pathfind.LAYER_SIZE
        self.assertEqual(interaction_approaches(pot, {"upper": full, "lower": full}), {"lower": [1]})

    def test_separate_layer_stair_appears_on_both_planes(self):
        dossier = {"objects": [{"object_id": "0xF9C", "x": 22, "y": 14,
                                "stream_index": 78}]}
        stair, = room_interactions(dossier)
        self.assertEqual(stair["bounds_px"], [176, 112, 32, 32])
        self.assertEqual(stair["action"], "Change floor")
        areas = {"upper": [1] * pathfind.LAYER_SIZE, "lower": [2] * pathfind.LAYER_SIZE}
        self.assertEqual(interaction_approaches(stair, areas), {"upper": [1], "lower": [2]})

    def test_pit_mask_reports_holes_and_unapproved_overdraw(self):
        upper = bytearray(pathfind.LAYER_SIZE)
        upper[64 + 1:64 + 4] = bytes([0x20] * 3)
        kinds = {0: "floor", 0x20: "pit"}
        check = {"bounds_tile8": [1, 1, 5, 3], "allow_overdraw_tile8": [[4, 1, 5, 2]]}
        painted = {(1, 1), (3, 1), (4, 1), (3, 2)}
        result = check_pit_mask(check, upper, kinds, painted)
        self.assertEqual(result["missing_tile8"], [(2, 1)])
        self.assertEqual(result["overdraw_tile8"], [(3, 2)])
        self.assertEqual(result["status"], "finding")
        complete = painted | {(2, 1)}
        complete.remove((3, 2))
        self.assertEqual(check_pit_mask(check, upper, kinds, complete)["status"], "passed")
        check["bed_object_ids"] = ["0xE0"]
        self.assertEqual(check_pit_mask(check, upper, kinds, complete, {(1, 1), (2, 1)})["bed_gap_tile8"],
                         [(3, 1)])
        self.assertEqual(check_pit_mask(check, upper, kinds, complete, complete)["status"], "passed")

    def test_wall_contact_distinguishes_aligned_edge_from_gap(self):
        attrs = {"upper": bytearray(pathfind.LAYER_SIZE)}
        attrs["upper"][130:133] = bytes([1,1,1])
        kinds = {0: "floor", 1: "solid", 0x20: "pit"}
        check = {"wall_tile8": [2,2], "length": 3, "floor_side": "north", "layer": "upper"}
        self.assertEqual(check_wall_contact(check, attrs, kinds)["status"], "passed")
        attrs["upper"][131] = 0
        attrs["upper"][68] = 0x20
        result = check_wall_contact(check, attrs, kinds)
        self.assertEqual(result["status"], "finding")
        self.assertEqual(result["mismatch_tile8"], [(3,2),(4,1)])

    def test_pit_wall_contact_rejects_one_tile_of_floor_between_wall_and_pit(self):
        upper = bytearray(pathfind.LAYER_SIZE)
        upper[130:133] = bytes([1, 1, 1])
        upper[194:197] = bytes([0x20, 0, 0x20])
        upper[259] = 0x20
        check = {"wall_tile8": [2, 2], "length": 3, "floor_side": "south",
                 "layer": "upper", "adjacent": "pit"}
        kinds = {0: "floor", 1: "solid", 0x20: "pit"}
        result = check_wall_contact(check, {"upper": upper}, kinds)
        self.assertEqual(result["status"], "finding")
        self.assertEqual(result["mismatch_tile8"], [(3, 3)])
        upper[195] = 0x20
        self.assertEqual(check_wall_contact(check, {"upper": upper}, kinds)["status"], "passed")

    def test_walk_surface_checks_final_lower_owner_only_on_exposed_floor(self):
        upper = bytearray(pathfind.LAYER_SIZE)
        lower = bytearray(pathfind.LAYER_SIZE)
        upper[65:68] = bytes([0x20] * 3)
        lower[67] = 0x01
        kinds = {0: "floor", 0x01: "wall", 0x20: "pit"}
        check = {"bounds_tile8": [1, 1, 5, 2], "walk_surface_ids": ["0xE1"]}
        owners = {(1, 1, 1): 0xE1, (1, 2, 1): 0xE0, (1, 3, 1): 0xE0,
                  (0, 2, 1): 0xE1}
        result = check_walk_surface(check, upper, lower, kinds, owners)
        self.assertEqual(result["walk_surface_cells"], 2)
        self.assertEqual(result["walk_surface_gap_tile8"], [(2, 1)])
        self.assertEqual(result["walk_surface_gap_owners"], [0xE0])

    def test_rim_detects_missing_turn_and_honors_stair_port(self):
        vertices = [[3, 3], [5, 3], [5, 5], [3, 5]]
        check = {"rim_loop_tile8": vertices, "rim_ports": [
            {"bounds_tile8": [4, 5, 5, 6], "object_ids": ["0xF9C"]},
        ]}
        corners = {tuple(tile) for tile in vertices}
        owners = {(0, *tile): 0x118 if tile in corners else 0x07 for tile in rim_cells(vertices)}
        owners[(0, 4, 5)] = 0xF9C
        self.assertEqual(check_rim(check, owners)["rim_gap_tile8"], [])
        owners[(0, 5, 3)] = 0x07
        self.assertEqual(check_rim(check, owners)["rim_gap_tile8"], [(5, 3)])
        with self.assertRaisesRegex(ValueError, "cardinal"):
            rim_cells([[3, 3], [5, 3], [5, 5], [4, 5]])

    def test_door_approach_detects_block_inside_the_room(self):
        door = {"index": 0, "tile_x": 2, "tile_y": 2, "direction": "North",
                "bounds_px": {"x": 16, "y": 16, "width": 32, "height": 16}}
        check = {"door_index": 0, "door_tile8": [2, 2], "layer": "upper",
                 "to_px": [24, 24], "from_px": [24, 48]}
        attrs = bytearray(pathfind.LAYER_SIZE)
        attrs[5 * 64 + 4] = 0x02
        result = check_door_access(check, [door], {"upper": pathfind.Grid(attrs)})
        self.assertEqual(result["status"], "finding")
        self.assertEqual(result["blocked_tile8"], [(4, 5)])
        attrs[5 * 64 + 4] = 0
        self.assertEqual(check_door_access(check, [door], {"upper": pathfind.Grid(attrs)})["status"],
                         "passed")
        with self.assertRaisesRegex(ValueError, "Door 0.*missing"):
            check_door_access(check, [], {"upper": pathfind.Grid(attrs)})

    def test_door_paint_finds_foreground_prop_and_ignores_floor(self):
        # The lower north entrance in Goron Mines $98 has its anchor at (30,7).
        door = {"index": 7, "tile_x": 30, "tile_y": 7, "direction": "North",
                "position": 4, "type_id": "0x02",
                "bounds_px": {"x": 240, "y": 56, "width": 32, "height": 24}}
        dossier = {"doors": [door], "properties": {"layout": 4}}
        objects = {
            2: painted(2, 0xC5, 30, 10, [(0, 31, 10), (0, 32, 10)]),
            3: painted(3, 0xDD, 30, 10, [(1, 32, 10), (1, 33, 10)]),
        }
        report = inspect_construction(dossier, objects, b"", {"expect_layout": 4})
        face, = report["door_faces"]
        self.assertEqual(face["status"], "finding")
        self.assertEqual(face["contacts"], [{"tile8": [32, 10], "bg": 1,
                                              "object_id": "0x0DD", "object_index": 3,
                                              "anchor_tile8": [30, 10]}])
        self.assertEqual(report["layout_status"], "passed")
        del objects[3]
        self.assertEqual(inspect_construction(dossier, objects, b"", {})["door_faces"][0]["status"],
                         "passed")

    def test_door_uses_fancy_stamp_and_native_middle_partner(self):
        fancy = {"direction": "South", "position": 7, "type_id": "0x0A",
                 "tile_x": 30, "tile_y": 58}
        self.assertEqual(list(door_faces(fancy, b"")), [("South", (27, 54, 10, 8), False)])
        middle = {"index": 1, "direction": "North", "position": 8, "type_id": "0x00",
                  "bounds_px": {"x": 368, "y": 288, "width": 32, "height": 24}}
        rom = bytearray(0x199E)
        rom[0x199A:0x199C] = bytes.fromhex("5c0d")
        dossier = {"doors": [middle], "properties": {"layout": 6}}
        report = inspect_construction(dossier, {}, rom, {"expect_layout": 7, "outer_doors_only": True})
        self.assertEqual(report["layout_status"], "finding")
        self.assertEqual(report["inner_doors"], [1])
        _, partner = report["door_faces"]
        self.assertTrue(partner["partner"])
        self.assertEqual((partner["direction"], partner["frame_tile8"]), ("South", [46, 27, 4, 3]))

    def test_wall_join_needs_visible_edge_not_diagonal_contact(self):
        check = {"bg": 0, "first_side": "south", "min_tile8": 2,
                 "first": {"object_id": "0x107", "anchor_tile8": [12, 54], "list": 0},
                 "second": {"object_id": "0x103", "anchor_tile8": [8, 58], "list": 0}}
        objects = {0: painted(0, 0x107, 12, 54, [(0, 12, 57), (0, 13, 57)])}
        for second_tiles, expected in (([(0, 10, 58), (0, 11, 58)], 0),
                                       ([(0, 12, 58), (0, 13, 58)], 2)):
            objects[1] = painted(1, 0x103, 8, 58, second_tiles)
            result = check_wall_join(check, objects, final_writes(objects))
            self.assertEqual(result["longest_join"], expected)
        objects[2] = painted(2, 0xC5, 13, 58, [(0, 13, 58)])
        self.assertEqual(check_wall_join(check, objects, final_writes(objects))["status"], "finding")

    def test_oriented_rim_reports_wrong_piece_at_a_turn(self):
        vertices = [[2, 2], [6, 2], [6, 4], [8, 4], [8, 8], [2, 8]]
        expected = {(2, 2): 0x118, (6, 2): 0x11A, (6, 4): 0xFA4,
                    (8, 4): 0x11A, (8, 8): 0x11B, (2, 8): 0x119}
        self.assertEqual(oriented_rim_corners(vertices), expected)
        self.assertEqual(oriented_rim_corners(vertices[::-1]), expected)
        owners = {(0, *point): expected.get(point, 0x07) for point in rim_cells(vertices)}
        objects = {
            i: {"object_x": x, "object_y": y, "object_id_dec": object_id,
                "tiles": [{"layer": 0}]}
            for i, ((x, y), object_id) in enumerate(expected.items())
        }
        check = {"rim_loop_tile8": vertices, "verify_rim_orientation": True}
        self.assertEqual(check_rim(check, owners, objects)["rim_orientation_tile8"], [])
        objects[2]["object_id_dec"] = 0x11A
        owners[(0, 6, 4)] = 0x11A
        result = check_rim(check, owners, objects)
        self.assertEqual(result["rim_gap_tile8"], [])
        self.assertEqual(result["rim_orientation_issues"], [{
            "tile8": (6, 4), "expected_object_id": 0xFA4,
            "placed_object_ids": [0x11A], "visible_object_id": 0x11A,
        }])


if __name__ == "__main__":
    unittest.main()
