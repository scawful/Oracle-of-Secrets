"""Tests for the native lower-wall compiler and BG2 ownership check."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dungeon_wall_compiler import compile_loop, rect_union, verify_loop


def layout(upper=(), lower=()):
    return {"room_id": "0x088", "layout_id": 7, "layers": [
        {"layer": layer, "rows": [
            " ".join("01" if (x, y) in solid else "00" for x in range(64))
            for y in range(64)]}
        for layer, solid in (("upper", set(upper)), ("lower", set(lower)))
    ]}


def spec(*rectangles, **updates):
    return {"room_id": "0x88", "layout_id": 7, "floor_rects_tile8": rectangles} | updates


def trace(loop):
    records = {}
    for index, piece in enumerate(loop["walls"] + loop["stairs"]):
        obj = piece["object"]
        records[index] = {
            "object_id_dec": obj["id"], "object_index": index, "object_x": obj["x"],
            "object_y": obj["y"], "size": obj["size"], "object_layer": obj["list"],
            "tiles": [{"x_tile": x, "y_tile": y, "layer": 1, "tile_id_dec": 1, "flags": 0}
                      for x, y in rect_union([piece["bounds_tile8"]])],
        }
    return records


class WallLoopTest(unittest.TestCase):
    def test_continuous_lower_loop_across_camera_quadrants(self):
        result = compile_loop(spec([28, 24, 40, 40], [40, 34, 52, 44],
                                   south_stairs_tile8=[[28, 40], [46, 44]]), layout())
        self.assertIn({"id": 0x10D, "x": 36, "y": 40, "size": 0, "list": 1},
                      result["objects"])
        self.assertIn({"id": 0x10E, "x": 40, "y": 30, "size": 0, "list": 1},
                      result["objects"])
        self.assertEqual(verify_loop(result, trace(result))["status"], "passed")

    def test_long_run_splits_without_a_gap(self):
        result = compile_loop(spec([8, 8, 56, 24]), layout())
        north = [piece["bounds_tile8"] for piece in result["walls"]
                 if piece["object"]["id"] == 0x003]
        self.assertEqual(north, [[8, 4, 40, 8], [40, 4, 56, 8]])

    def test_refuses_invalid_shape_and_off_room_object(self):
        for rectangles, message in [
            (([2, 8, 24, 24],), "leaves the 64×64 room"),
            (([8, 8, 23, 24],), "two-tile runs"),
            (([8, 8, 24, 24], [24, 24, 40, 40]), "diagonal corner pinch"),
        ]:
            with self.subTest(rectangles=rectangles), self.assertRaisesRegex(ValueError, message):
                compile_loop(spec(*rectangles), layout())
        with self.assertRaisesRegex(ValueError, "cut a full four-tile south wall"):
            compile_loop(spec([8, 8, 24, 24], south_stairs_tile8=[[6, 24]]), layout())

    def test_layout_conflict_and_declared_join(self):
        base = [12, 12, 24, 24]
        with self.assertRaisesRegex(ValueError, "Floor crosses underlying layout"):
            compile_loop(spec(base), layout(upper=[(12, 12)]))
        wall = layout(upper=[(13, 9)])
        with self.assertRaisesRegex(ValueError, "Wall overlaps the layout"):
            compile_loop(spec(base), wall)
        result = compile_loop(spec(base, layout_join_rects_tile8=[[13, 9, 14, 10]]), wall)
        self.assertEqual(result["layout_join_cells"], [(13, 9)])

    def test_inheritance_requires_a_complete_lower_plane_piece(self):
        base = [12, 12, 24, 24]
        wall = [12, 8, 24, 12]
        observed = rect_union([wall])
        with self.assertRaisesRegex(ValueError, "layout-only lower plane"):
            compile_loop(spec(base, inherit_wall_rects_tile8=[wall]), layout(upper=observed))
        both = layout(upper=observed, lower=observed)
        partial = rect_union([[12, 8, 14, 12]])
        with self.assertRaisesRegex(ValueError, "complete native wall piece"):
            compile_loop(spec(base, inherit_wall_rects_tile8=[[12, 8, 14, 12]]),
                         layout(upper=partial, lower=partial))
        result = compile_loop(spec(base, inherit_wall_rects_tile8=[wall]), both)
        self.assertNotIn(0x003, [obj["id"] for obj in result["objects"]])

    def test_checks_final_owner_and_rejects_mixed_pit_edge(self):
        result = compile_loop(spec([8, 8, 24, 24]), layout())
        room = trace(result)
        north = next(obj for obj in room.values() if obj["object_id_dec"] == 0x003)
        index = len(room)
        room[index] = north | {"object_index": index, "object_id_dec": 0x007, "object_layer": 2}
        report = verify_loop(result, room)
        self.assertEqual(report["status"], "finding")
        self.assertEqual(len(report["owner_errors"]), 16 * 4)
        self.assertTrue(all(hit["actual"][0] == 0x007 for hit in report["owner_errors"]))

    def test_rejects_a_wall_in_a_rail_clearance_strip(self):
        with self.assertRaisesRegex(ValueError, "crosses a declared clear strip"):
            compile_loop(spec([8, 8, 24, 24], clear_wall_rects_tile8=[[0, 16, 16, 18]]), layout())

    def test_room_review_flags_a_wall_fragment_outside_the_loop(self):
        result = compile_loop(spec([8, 8, 24, 24], review_room=True), layout())
        room = trace(result)
        index = len(room)
        room[index] = {"object_id_dec": 0x004, "object_index": index, "object_x": 20,
                       "object_y": 48, "size": 1, "object_layer": 0, "tiles": []}
        report = verify_loop(result, room)
        self.assertEqual(report["status"], "finding")
        self.assertEqual(report["unbound_walls"], [(0x004, 20, 48, 1, 0)])
        result["other_wall_objects"] = [{"id": 0x004, "x": 20, "y": 48, "size": 1, "list": 0}]
        self.assertEqual(verify_loop(result, room)["status"], "passed")


if __name__ == "__main__":
    unittest.main()
