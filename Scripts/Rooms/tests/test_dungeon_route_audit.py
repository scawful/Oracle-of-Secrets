"""Regression checks for the Oracle room route audit."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dungeon_route_audit
from dungeon_route_audit import (
    UW_VECTORS, audit, check_door_access, check_pit_mask, check_rim, check_route,
    check_terrain_region, check_walk_surface, check_wall_contact, check_wall_join, door_faces, explore,
    inspect_construction, inspect_tile_dispatch, interaction_approaches,
    main as route_main, oriented_rim_corners, pathfind, resolve_dungeon_rooms,
    rim_cells, room_interactions, tile_behaviors,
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

    def test_terrain_region_uses_the_specified_collision_plane_and_background(self):
        upper = bytearray(pathfind.LAYER_SIZE)
        lower = bytearray(pathfind.LAYER_SIZE)
        lower[64 + 2] = 0x20
        attrs = {"upper": upper, "lower": lower}
        kinds = {0: "floor", 0x20: "pit"}
        objects = {
            0: painted(0, 0xE1, 1, 1, [(1, 1, 1), (0, 2, 1)]),
            1: painted(1, 0x007, 2, 1, [(1, 2, 1)]),
        }
        owners = final_writes(objects)
        floor = {"name": "Work floor", "layer": "lower", "kind": "floor",
                 "bounds_tile8": [1, 1, 3, 2],
                 "paint": {"background": "BG2", "object_ids": ["0xE1"]}}
        broken = check_terrain_region(floor, attrs, kinds, owners)
        self.assertEqual(broken["collision_mismatches"],
                         [{"tile8": [2, 1], "attribute": 0x20, "kind": "pit"}])
        self.assertEqual(broken["paint_mismatches"], [{"tile8": [2, 1], "object_id": 0x007}])
        self.assertTrue(dungeon_route_audit.report_has_findings(
            {"routes": [], "terrain_regions": [broken]}))
        self.assertEqual(check_terrain_region(
            floor | {"bounds_tile8": [1, 1, 2, 2]}, attrs, kinds, owners)["status"], "passed")
        self.assertEqual(check_terrain_region(
            {"layer": "lower", "kind": "pit", "bounds_tile8": [2, 1, 3, 2]},
            attrs, kinds, {})["status"], "passed")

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

    def test_small_key_door_requires_a_persistent_record_slot(self):
        door = {"index": 6, "tile_x": 14, "tile_y": 4, "direction": "North",
                "position": 0, "type_id": "0x1C",
                "bounds_px": {"x": 112, "y": 32, "width": 32, "height": 24}}
        dossier = {"doors": [door], "properties": {"layout": 4}}
        report = dict(routes=[], pit_masks=[], door_access=[], wall_contacts=[])
        for slot, expected in ((6, True), (4, True), (3, False), (2, False)):
            door["index"] = slot
            report["construction"] = inspect_construction(dossier, {}, b"", {})
            self.assertEqual(report["construction"]["door_faces"][0]["status"], "passed")
            self.assertEqual(dungeon_route_audit.report_has_findings(report), expected)
        door.update(index=6, type_id="0x00")
        report["construction"] = inspect_construction(dossier, {}, b"", {})
        self.assertFalse(dungeon_route_audit.report_has_findings(report))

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


def _make_rom(floor=0xDC54, solid=0xDC71, pit=0xDC8B, overrides=None):
    rom = bytearray(UW_VECTORS + 512)
    for tile in range(256):
        vec = solid
        if tile == 0 or tile == 0xBE or 0xD0 <= tile <= 0xD3:
            vec = floor
        elif tile == 0x20 or 0xB0 <= tile <= 0xBD:
            vec = pit
        rom[UW_VECTORS + tile * 2:UW_VECTORS + tile * 2 + 2] = vec.to_bytes(2, "little")
    for tile, vec in (overrides or {}).items():
        rom[UW_VECTORS + tile * 2:UW_VECTORS + tile * 2 + 2] = vec.to_bytes(2, "little")
    return bytes(rom)


def _grid_rows(fill=0, edits=None):
    grid = bytearray([fill] * 4096)
    for (x, y), val in (edits or {}).items():
        grid[y * 64 + x] = val
    return [grid[r * 64:(r + 1) * 64].hex() for r in range(64)]


class CompiledDispatchAndBatchTests(unittest.TestCase):
    def test_custom_base_and_tile_hooks_in_dispatch_table(self):
        rom = _make_rom(floor=0xF900, solid=0xDC71, pit=0xF940,
                        overrides={0xB0: 0xF900, 0xB1: 0xFFBF, 0xDE: 0xFFA0})
        kinds, meta = inspect_tile_dispatch(rom)
        self.assertEqual(kinds[0], "floor")
        self.assertEqual(kinds[0x20], "pit")
        self.assertEqual(kinds[0xB0], "rail")
        self.assertEqual(kinds[0xB1], "conditional")
        self.assertEqual(kinds[0xDE], "conditional")
        self.assertEqual(kinds[1], "solid")
        self.assertTrue(meta["has_compiled_hooks"])
        self.assertEqual(meta["custom_base_vectors"], {"0x00": "0xF900", "0x20": "0xF940"})
        bad = _make_rom(floor=0x0010)
        with self.assertRaisesRegex(ValueError, "Unrecognized"):
            tile_behaviors(bad)

    def test_compiled_rom_resolves_unrecognized_preview_warning(self):
        with TemporaryDirectory(prefix="oos-audit-compiled-") as tmpdir:
            tmp = Path(tmpdir)
            base_bytes = _make_rom()
            comp_bytes = _make_rom(overrides={0xB0: 0xDC54, 0xDE: 0xFFA0})
            base_rom = tmp / "base.sfc"
            comp_rom = tmp / "compiled.sfc"
            base_rom.write_bytes(base_bytes)
            comp_rom.write_bytes(comp_bytes)
            base_sha = hashlib.sha256(base_bytes).hexdigest()

            upper_edits = {(x, y): 0x01 for y in range(64) for x in (20, 21)}
            upper_edits[(6, 6)] = 0xB0
            lower_rows = _grid_rows(0x01)
            upper_rows = _grid_rows(0x00, upper_edits)

            def fake_z3ed(z3ed, rom, room, command, *options):
                if command == "dungeon-describe-room":
                    return {
                        "room_name": "Goron Mines Test",
                        "inspection": {"rom_body_sha256": base_sha},
                        "doors": [], "objects": [], "chests": [],
                        "pot_items": {}, "staircase_resolution": {}, "sprites": [],
                    }
                if command == "dungeon-tile-types":
                    return {
                        "model": "Underworld_LoadAttributeTable replay",
                        "load_state": "new file",
                        "custom_tile_types": "unrecognized hook (vanilla table)",
                        "has_custom_collision": False,
                        "custom_collision_cells": 0,
                        "layers": [
                            {"layer": "upper", "rows": upper_rows},
                            {"layer": "lower", "rows": lower_rows},
                        ],
                    }
                raise AssertionError(command)

            intent = {
                "schema_version": 1,
                "room_id": "0x77",
                "routes": [{"name": "wall_holds", "layer": "upper",
                            "from_px": [32, 32], "to_px": [240, 32], "expect_walk": False}],
            }
            with mock.patch.object(dungeon_route_audit, "read_z3ed", side_effect=fake_z3ed):
                unverified = audit(base_rom, 0x77, "z3ed", intent, None)
                self.assertEqual(unverified["routes"][0]["status"], "unverified_no_path")
                self.assertFalse(unverified["collision"]["dispatch_resolved"])

                resolved = audit(base_rom, 0x77, "z3ed", intent, None, compiled_rom=comp_rom)
                self.assertEqual(resolved["routes"][0]["status"], "walk_gate_holds")
                self.assertTrue(resolved["collision"]["dispatch_resolved"])
                self.assertTrue(resolved["collision"]["vanilla_hook_warning_suppressed"])
                self.assertEqual(resolved["tile_kinds"][0xB0], "rail")
                self.assertEqual(resolved["compiled_rom_sha256"],
                                 hashlib.sha256(comp_bytes).hexdigest())
                self.assertTrue(any("--attributes" in line for line in resolved["limits"]))

    def test_auto_baseline_doors_distinguishes_open_apron_gated_and_blocked(self):
        with TemporaryDirectory(prefix="oos-audit-doors-") as tmpdir:
            tmp = Path(tmpdir)
            rom_bytes = _make_rom(overrides={0xB0: 0xDC54})
            rom_path = tmp / "comp.sfc"
            rom_path.write_bytes(rom_bytes)
            sha = hashlib.sha256(rom_bytes).hexdigest()

            upper_edits = {}
            lower_edits = {}
            # Door 0 (North, x=16, y=16, 32x16 -> mouth bottom=32): normal open floor at rows 4..7.
            # Door 1 (West Lit Cave Exit Lower, x=16, y=120, 24x32 -> mouth right=40): 0x89 door apron cols 5..7!
            for col in range(2, 8):
                lower_edits[(col, 16)] = 0x89
                lower_edits[(col, 17)] = 0x89
            # Door 2 (South Exploding Wall 0x30, x=160, y=472, 32x24): blocked by solid wall 0x01 at row 57.
            for col in range(20, 24):
                upper_edits[(col, 57)] = 0x01
                lower_edits[(col, 57)] = 0x01
            # Door 3 (East Normal Door 0x00, x=472, y=240, 24x32): blocked by solid 0x01 at col 57.
            for row in range(30, 34):
                upper_edits[(57, row)] = 0x01
                lower_edits[(57, row)] = 0x01

            upper_rows = _grid_rows(0x00, upper_edits)
            lower_rows = _grid_rows(0x00, lower_edits)

            def fake_z3ed(z3ed, rom, room, command, *options):
                if command == "dungeon-describe-room":
                    return {
                        "room_name": "Door Test",
                        "inspection": {"rom_body_sha256": sha},
                        "doors": [
                            {"index": 0, "direction": "North", "type": "Normal Door",
                             "type_id": "0x00", "tile_x": 2, "tile_y": 2,
                             "bounds_px": {"x": 16, "y": 16, "width": 32, "height": 16}},
                            {"index": 1, "direction": "West", "type": "Lit Cave Exit (Lower)",
                             "type_id": "0x10", "tile_x": 2, "tile_y": 15,
                             "bounds_px": {"x": 16, "y": 120, "width": 24, "height": 32}},
                            {"index": 2, "direction": "South", "type": "Exploding Wall",
                             "type_id": "0x30", "tile_x": 20, "tile_y": 59,
                             "bounds_px": {"x": 160, "y": 472, "width": 32, "height": 24}},
                            {"index": 3, "direction": "East", "type": "Normal Door",
                             "type_id": "0x00", "tile_x": 59, "tile_y": 30,
                             "bounds_px": {"x": 472, "y": 240, "width": 24, "height": 32}},
                        ],
                        "objects": [], "chests": [], "pot_items": {},
                        "staircase_resolution": {}, "sprites": [],
                    }
                if command == "dungeon-tile-types":
                    return {
                        "model": "test", "load_state": "new",
                        "custom_tile_types": "vanilla", "has_custom_collision": False,
                        "custom_collision_cells": 0,
                        "layers": [{"layer": "upper", "rows": upper_rows},
                                   {"layer": "lower", "rows": lower_rows}],
                    }
                raise AssertionError(command)

            with mock.patch.object(dungeon_route_audit, "read_z3ed", side_effect=fake_z3ed):
                rep = audit(rom_path, 0x57, "z3ed", {}, None, auto_baseline=True)
            statuses = [d["status"] for d in rep["baseline"]["doors"]]
            self.assertEqual(statuses, ["passed", "passed", "door_gated", "door_blocked"])
            self.assertEqual(rep["baseline"]["doors"][1]["layer"], "lower")
            self.assertTrue(dungeon_route_audit.report_has_findings(rep))

    def test_auto_baseline_interactions_distinguishes_liftable_gated_and_isolated(self):
        with TemporaryDirectory(prefix="oos-audit-inter-") as tmpdir:
            tmp = Path(tmpdir)
            base_bytes = _make_rom()
            comp_bytes = _make_rom(overrides={0xB0: 0xDC54})
            base_rom = tmp / "base.sfc"
            comp_rom = tmp / "comp.sfc"
            base_rom.write_bytes(base_bytes)
            comp_rom.write_bytes(comp_bytes)
            base_sha = hashlib.sha256(base_bytes).hexdigest()

            edits = {}
            # 1) Reachable chest at (10, 10) surrounded by floor.
            for r in range(10, 12):
                for c in range(10, 12):
                    edits[(c, r)] = 0x58
            # 2) Liftable-chained pot at (20, 10) inside alcove walled on N/W/S (2 Tile8 thick) and E by pot 0x71.
            for c in range(18, 25):
                for r in (8, 9, 12, 13):
                    edits[(c, r)] = 0x01
            for r in range(8, 14):
                for c in (18, 19):
                    edits[(c, r)] = 0x01
            for r in (10, 11):
                for c in (20, 21):
                    edits[(c, r)] = 0x70
                for c in (22, 23):
                    edits[(c, r)] = 0x71
            # 3) Crumble-bridge gated chest at (32, 10) across 0x0C strip with 2-Tile8 pits N/S/W.
            for c in range(29, 38):
                for r in (8, 9, 12, 13):
                    edits[(c, r)] = 0x20
            for r in range(8, 14):
                for c in (29, 30):
                    edits[(c, r)] = 0x20
            for r in (10, 11):
                for c in (31, 32):
                    edits[(c, r)] = 0x58
                for c in (33, 34):
                    edits[(c, r)] = 0x0C
            # 4) Isolated chest at (50, 10) sealed in 0x01 ring 2 tiles thick.
            for r in range(8, 14):
                for c in range(48, 54):
                    edits[(c, r)] = 0x01
            for r in (10, 11):
                for c in (50, 51):
                    edits[(c, r)] = 0x58
            # 5) Cart at (10, 40) and rail_points at (12, 40) across 2x6 rail bridge 0xB0 over pits to floor at col 16.
            for r in range(38, 44):
                for c in range(8, 16):
                    edits[(c, r)] = 0x20
            for r in (40, 41):
                for c in range(10, 16):
                    edits[(c, r)] = 0xB0

            upper_rows = _grid_rows(0x00, edits)
            lower_rows = _grid_rows(0x01)

            def fake_z3ed(z3ed, rom, room, command, *options):
                if command == "dungeon-describe-room":
                    return {
                        "room_name": "Interaction Test",
                        "inspection": {"rom_body_sha256": base_sha},
                        "doors": [],
                        "objects": [
                            {"object_id": "0xF99", "name": "Chest", "object_list": 0, "x": 10, "y": 10, "stream_index": 0},
                            {"object_id": "0xF99", "name": "Chest", "object_list": 0, "x": 31, "y": 10, "stream_index": 1},
                            {"object_id": "0xF99", "name": "Chest", "object_list": 0, "x": 50, "y": 10, "stream_index": 2},
                        ],
                        "chests": [
                            {"item_name": "Key", "item_id": "0x24", "is_big_chest": False},
                            {"item_name": "Map", "item_id": "0x32", "is_big_chest": False},
                            {"item_name": "Trapped", "item_id": "0x33", "is_big_chest": False},
                        ],
                        "pot_items": {"items": [], "liftables": {"slots": [
                            {"kind": "pot", "slot": 0, "plane": "upper", "tile_x": 20, "tile_y": 10},
                        ]}},
                        "staircase_resolution": {},
                        "sprites": [
                            {"sprite_id": "0xA3", "coordinate_space": "room_tile16",
                             "layer": 0, "x": 5, "y": 20, "subtype": 0},
                            {"sprite_id": "0xB0", "coordinate_space": "room_tile16",
                             "layer": 0, "x": 6, "y": 20, "subtype": 0},
                        ],
                    }
                if command == "dungeon-tile-types":
                    return {
                        "model": "test", "load_state": "new",
                        "custom_tile_types": "vanilla", "has_custom_collision": False,
                        "custom_collision_cells": 0,
                        "layers": [{"layer": "upper", "rows": upper_rows},
                                   {"layer": "lower", "rows": lower_rows}],
                    }
                raise AssertionError(command)

            with mock.patch.object(dungeon_route_audit, "read_z3ed", side_effect=fake_z3ed):
                base_rep = audit(base_rom, 0x77, "z3ed", {}, None, auto_baseline=True)
                comp_rep = audit(base_rom, 0x77, "z3ed", {}, None, compiled_rom=comp_rom, auto_baseline=True)

            by_label = {(row["kind"], row["bounds_px"][0]): row
                        for row in base_rep["baseline"]["interactions"]}
            self.assertEqual(by_label[("pot", 160)]["status"], "liftable_chained")
            self.assertEqual(by_label[("chest", 80)]["status"], "reachable")
            self.assertEqual(by_label[("chest", 248)]["status"], "gated_interaction")
            self.assertIn("crumble_bridge", by_label[("chest", 248)]["gate_reasons"])
            self.assertEqual(by_label[("chest", 400)]["status"], "isolated_interaction")
            self.assertEqual(by_label[("cart", 80)]["status"], "rail_uncompiled_pit")
            self.assertEqual(by_label[("rail_points", 96)]["status"], "rail_uncompiled_pit")

            comp_by_label = {(row["kind"], row["bounds_px"][0]): row
                             for row in comp_rep["baseline"]["interactions"]}
            self.assertEqual(comp_by_label[("cart", 80)]["status"], "reachable")
            self.assertEqual(comp_by_label[("rail_points", 96)]["status"], "reachable")

    def test_batch_rooms_out_dir_and_dungeon_resolution(self):
        # Verify Oracle registry discovery for D6, D8/FOS, HoS, plus fallback to z3ed dungeon-group.
        _, d6 = resolve_dungeon_rooms("D6", Path("dummy.sfc"), "z3ed")
        self.assertIn(0x77, d6)
        self.assertIn(0xDA, d6)
        _, fos = resolve_dungeon_rooms("D8", Path("dummy.sfc"), "z3ed")
        self.assertIn(0x0C, fos)
        _, hos = resolve_dungeon_rooms("HoS", Path("dummy.sfc"), "z3ed")
        self.assertEqual(hos, [0x01, 0x12, 0x40, 0x41, 0x42])

        with mock.patch("dungeon_route_audit.subprocess.run") as run_mock:
            run_mock.return_value = subprocess.CompletedProcess(
                args=[], returncode=0, stdout='{"rooms": ["0x76", "0x83"]}', stderr="",
            )
            _, fallback = resolve_dungeon_rooms("99", Path("dummy.sfc"), "z3ed")
            self.assertEqual(fallback, [0x76, 0x83])

        with TemporaryDirectory(prefix="oos-audit-batch-") as tmpdir:
            tmp = Path(tmpdir)
            rom_bytes = _make_rom(overrides={0xB0: 0xDC54})
            rom_path = tmp / "comp.sfc"
            rom_path.write_bytes(rom_bytes)
            sha = hashlib.sha256(rom_bytes).hexdigest()
            out_dir = tmp / "batch_out"

            upper_rows = _grid_rows(0x00)
            lower_rows = _grid_rows(0x01)

            def fake_z3ed(z3ed, rom, room, command, *options):
                if room == 0x25 and command == "dungeon-describe-room":
                    raise subprocess.CalledProcessError(
                        1, [z3ed, command],
                        stderr="Error: D4 water room objects require an explicit runtime water state",
                    )
                if command == "dungeon-describe-room":
                    return {
                        "room_name": f"Room {room:03X}",
                        "inspection": {"rom_body_sha256": sha},
                        "doors": [], "objects": [], "chests": [],
                        "pot_items": {}, "staircase_resolution": {}, "sprites": [],
                    }
                if command == "dungeon-tile-types":
                    return {
                        "model": "test", "load_state": "new",
                        "custom_tile_types": "unrecognized hook (vanilla table)",
                        "has_custom_collision": False, "custom_collision_cells": 0,
                        "layers": [{"layer": "upper", "rows": upper_rows},
                                   {"layer": "lower", "rows": lower_rows}],
                    }
                raise AssertionError(command)

            with mock.patch.object(dungeon_route_audit, "export_all_custom_collision", return_value={}), \
                 mock.patch.object(dungeon_route_audit, "read_z3ed", side_effect=fake_z3ed):
                rc = route_main([
                    "--rom", str(rom_path), "--rooms", "0x77,0x25",
                    "--auto-baseline", "--out-dir", str(out_dir), "--emit-html", "--fail-on-findings",
                ])
            self.assertEqual(rc, 0)
            summary = json.loads((out_dir / "summary.json").read_text())
            self.assertEqual(summary["audited_count"], 1)
            self.assertEqual(summary["inspection_error_count"], 1)
            self.assertEqual(summary["finding_count"], 0)
            self.assertTrue((out_dir / "rooms" / "room_0x077.json").exists())
            self.assertTrue((out_dir / "rooms" / "room_0x077.html").exists())
            index_html = (out_dir / "index.html").read_text()
            self.assertIn("rooms/room_0x077.html", index_html)
            self.assertIn("runtime water state", index_html)


if __name__ == "__main__":
    unittest.main()
