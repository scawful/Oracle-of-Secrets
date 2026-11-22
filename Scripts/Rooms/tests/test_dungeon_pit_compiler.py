"""Unit tests for Scripts/Rooms/dungeon_pit_compiler.py."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dungeon_pit_compiler as dpc
from dungeon_route_audit import check_rim, oriented_rim_corners, rim_cells


def _expand_object_cells(obj: dict) -> set[tuple[int, int]]:
    """Expand native pit mask, rim, or lower-floor object footprint in Tile8."""
    oid, x, y, size = obj["id"], obj["x"], obj["y"], obj["size"]
    if oid in (0xC2, 0xE0, 0xE1):
        w = 4 * ((size >> 2) + 1)
        h = 4 * ((size & 0x3) + 1)
    elif oid == 0xC3:
        w = 3 * ((size >> 2) + 1)
        h = 3 * ((size & 0x3) + 1)
    elif oid in (0x07, 0x08):
        w, h = 2 * (size + 1), 2
    elif oid in (0x67, 0x68):
        w, h = 2, 2 * (size + 1)
    elif oid in dpc.CORNER_CANONICAL_SIZES:
        w, h = 2, 2
    else:
        return {(x, y)}
    return {(cx, cy) for cy in range(y, y + h) for cx in range(x, x + w)}


def _simulate_layer0_owners(edits: list[dict]) -> tuple[dict[tuple[int, int, int], int], dict[int, dict]]:
    owners: dict[tuple[int, int, int], int] = {}
    objects: dict[int, dict] = {}
    for idx, edit in enumerate(edits):
        if edit["op"] != "append":
            continue
        obj = edit["object"]
        if obj["list"] != 0:
            continue
        cells = _expand_object_cells(obj)
        for cx, cy in cells:
            owners[(0, cx, cy)] = obj["id"]
        objects[idx] = {
            "object_x": obj["x"],
            "object_y": obj["y"],
            "object_id_dec": obj["id"],
            "tiles": [{"layer": 0}],
        }
    return owners, objects


class DungeonPitCompilerTest(unittest.TestCase):
    def test_closed_rim_da_assemble_rim_geometry_and_ports(self):
        spec = {
            "room_id": "0xDA",
            "rom_sha256": "a" * 64,
            "mode": "closed_rim",
            "name": "Closed quarry rim",
            "cut_rects_tile8": [
                [20, 10, 46, 16],
                [28, 10, 46, 26],
                [46, 18, 58, 26],
            ],
            "rim_ports": [
                {"bounds_tile8": [24, 14, 28, 15], "object_ids": ["0xF9C"]},
                {"bounds_tile8": [28, 16, 29, 18], "object_ids": ["0x31"]},
                {"bounds_tile8": [44, 16, 45, 18], "object_ids": ["0x31"]},
                {"bounds_tile8": [46, 24, 50, 25], "object_ids": ["0xF9C"]},
            ],
            "lower_walk_rects_tile8": [[22, 10, 38, 14], [36, 14, 44, 22]],
        }
        plan, intent = dpc.compile_pit_spec(spec)
        self.assertEqual(plan["version"], 1)
        self.assertEqual(plan["room"], 0xDA)
        self.assertEqual(plan["rom_sha256"], "a" * 64)

        appends = [e["object"] for e in plan["edits"] if e["op"] == "append"]
        masks = [o for o in appends if o["id"] in (0xC2, 0xC3)]
        rim_runs = [o for o in appends if o["id"] in (0x07, 0x08, 0x67, 0x68)]
        corners = [o for o in appends if o["id"] in dpc.CORNER_CANONICAL_SIZES]
        lower = [o for o in appends if o["list"] == 1]

        # Every cut cell must be masked by 0xC2/0xC3 with zero overdraw outside the cut.
        cut_cells = set()
        for x0, y0, x1, y1 in spec["cut_rects_tile8"]:
            cut_cells |= {(x, y) for y in range(y0, y1) for x in range(x0, x1)}
        masked_cells = set().union(*(_expand_object_cells(o) for o in masks))
        self.assertEqual(masked_cells, cut_cells)

        # Lower floor uses 0xE0 on list=1 covering all declared lower_walk_rects_tile8.
        lower_expected = set()
        for x0, y0, x1, y1 in spec["lower_walk_rects_tile8"]:
            lower_expected |= {(x, y) for y in range(y0, y1) for x in range(x0, x1)}
        lower_painted = set().union(*(_expand_object_cells(o) for o in lower))
        self.assertTrue(all(o["id"] == 0xE0 for o in lower))
        self.assertEqual(lower_painted, lower_expected)

        # Canonical corner sizes must match z3ed's subtype-3 rules.
        for c in corners:
            self.assertEqual(c["size"], dpc.CORNER_CANONICAL_SIZES[c["id"]])

        # Simulate layer-0 draw + stair/rail port draws and validate with dungeon_route_audit.check_rim.
        owners, objects = _simulate_layer0_owners(plan["edits"])
        for x in range(24, 28):
            owners[(0, x, 14)] = 0xF9C
        for x in range(46, 50):
            owners[(0, x, 24)] = 0xF9C
        for y in (16, 17):
            owners[(0, 28, y)] = 0x31
            owners[(0, 44, y)] = 0x31

        pit_mask_intent = intent["pit_masks"][0]
        self.assertTrue(pit_mask_intent["verify_rim_orientation"])
        self.assertEqual(pit_mask_intent["bed_object_ids"], ["0xE0"])
        self.assertEqual(pit_mask_intent["walk_surface_ids"], ["0xE0"])
        self.assertNotIn("wall_contacts", intent)
        rim_report = check_rim(pit_mask_intent, owners, objects)
        self.assertEqual(rim_report["rim_gap_tile8"], [])
        self.assertEqual(rim_report["rim_orientation_issues"], [])

        # Confirm the 0xF9C stair mouths were carved out of the straight rim runs.
        self.assertNotIn((24, 14), set().union(*(_expand_object_cells(o) for o in rim_runs)))
        self.assertNotIn((46, 24), set().union(*(_expand_object_cells(o) for o in rim_runs)))
        # Confirm 0x008 south rim splits into x=30..45 (size=7) and x=50..55 (size=2).
        south_runs = {(o["x"], o["y"], o["size"]) for o in rim_runs if o["id"] == 0x08 and o["y"] == 24}
        self.assertEqual(south_runs, {(30, 24, 7), (50, 24, 2)})

    def test_closed_rim_from_ccw_rim_loop_only(self):
        loop_ccw = [[2, 2], [2, 8], [8, 8], [8, 4], [6, 4], [6, 2]]
        spec = {
            "room_id": 0x99,
            "rom_sha256": "c" * 64,
            "mode": "closed_rim",
            "rim_loop_tile8": loop_ccw,
        }
        plan, intent = dpc.compile_pit_spec(spec)
        owners, objects = _simulate_layer0_owners(plan["edits"])
        rim_report = check_rim(intent["pit_masks"][0], owners, objects)
        self.assertEqual(rim_report["rim_gap_tile8"], [])
        self.assertEqual(rim_report["rim_orientation_issues"], [])
        self.assertEqual(intent["pit_masks"][0]["bounds_tile8"], [2, 2, 10, 10])
        masks = [e["object"] for e in plan["edits"] if e["object"]["id"] in (0xC2, 0xC3)]
        masked_cells = set().union(*(_expand_object_cells(o) for o in masks))
        expected = {(x, y) for y in range(2, 10) for x in range(2, 8)} | {
            (x, y) for y in range(4, 10) for x in range(8, 10)
        }
        self.assertEqual(masked_cells, expected)

    def test_wall_abutted_cut_da_black_cut_geometry(self):
        spec = {
            "room_id": "0xDA",
            "rom_sha256": "b" * 64,
            "mode": "wall_abutted_cut",
            "name": "Black quarry cut",
            "cut_rects_tile8": [
                [18, 8, 46, 16],
                [30, 16, 46, 26],
                [46, 18, 58, 24],
            ],
            "wall_abutted_edges": [
                {"name": "North wall", "wall_tile8": [18, 7], "length": 28, "floor_side": "south"},
                {"name": "West partition", "edge": "west", "start": 12, "end": 16, "coord": 18},
                {"name": "South wall", "wall_tile8": [30, 26], "length": 16, "floor_side": "north"},
                {"name": "East wall", "edge": "east", "start": 18, "end": 24, "coord": 58},
            ],
            "lower_walk_rects_tile8": [[22, 10, 42, 14], [36, 14, 44, 22]],
            "lower_material_id": "0xE1",
        }
        plan, intent = dpc.compile_pit_spec(spec)
        appends = [e["object"] for e in plan["edits"] if e["op"] == "append"]

        # Mask cells cover the exact black-cut union with zero overdraw.
        cut_cells = set()
        for x0, y0, x1, y1 in spec["cut_rects_tile8"]:
            cut_cells |= {(x, y) for y in range(y0, y1) for x in range(x0, x1)}
        masks = [o for o in appends if o["id"] in (0xC2, 0xC3)]
        self.assertEqual(set().union(*(_expand_object_cells(o) for o in masks)), cut_cells)

        # No rim pieces along abutted North (y=8..9 x=18..43), East (x=56..57), South (y=24..25 x=32..43), West partition (x=18..19 y=12..13).
        corners = {(o["x"], o["y"]): o["id"] for o in appends if o["id"] in dpc.CORNER_CANONICAL_SIZES}
        self.assertEqual(corners, {(30, 14): 0xFA3, (44, 18): 0xFA4, (44, 22): 0xFA5})

        rim_runs = {(o["id"], o["x"], o["y"], o["size"]) for o in appends if o["id"] in (0x07, 0x08, 0x67, 0x68)}
        self.assertEqual(
            rim_runs,
            {
                (0x67, 18, 8, 1),   # exposed upper-west segment y=8..11 above partition
                (0x08, 18, 14, 5),  # west shelf south rim flush to west partition x=18..29
                (0x67, 30, 16, 4),  # west wall of lower cut flush to south wall y=16..25
                (0x68, 44, 8, 4),   # east rim of north neck flush to north wall y=8..17
                (0x07, 46, 18, 5),  # north rim of east arm flush to east wall x=46..57
                (0x08, 46, 22, 5),  # south rim of east arm flush to east wall x=46..57
                (0x68, 44, 24, 0),  # south neck east rim flush to south wall y=24..25
            },
        )

        lower = [o for o in appends if o["list"] == 1]
        self.assertTrue(all(o["id"] == 0xE1 for o in lower))
        self.assertNotIn("rim_loop_tile8", intent["pit_masks"][0])
        self.assertEqual(len(intent["wall_contacts"]), 4)
        self.assertTrue(all(wc["adjacent"] == "pit" for wc in intent["wall_contacts"]))
        self.assertEqual(
            [(wc["wall_tile8"], wc["length"], wc["floor_side"]) for wc in intent["wall_contacts"]],
            [([18, 7], 28, "south"), ([17, 12], 4, "east"), ([30, 26], 16, "north"), ([58, 18], 6, "west")],
        )

    def test_odd_and_wide_cut_splits_runs_without_overdraw(self):
        spec = {
            "room_id": 0x10,
            "rom_sha256": "d" * 64,
            "mode": "closed_rim",
            "cut_rects_tile8": [[10, 10, 47, 19]],  # 37x9 (odd width > 32, odd height)
        }
        plan, intent = dpc.compile_pit_spec(spec)
        appends = [e["object"] for e in plan["edits"] if e["op"] == "append"]
        masks = [o for o in appends if o["id"] in (0xC2, 0xC3)]
        expected = {(x, y) for y in range(10, 19) for x in range(10, 47)}
        self.assertEqual(set().union(*(_expand_object_cells(o) for o in masks)), expected)
        owners, objects = _simulate_layer0_owners(plan["edits"])
        report = check_rim(intent["pit_masks"][0], owners, objects)
        self.assertEqual(report["rim_gap_tile8"], [])
        self.assertEqual(report["rim_orientation_issues"], [])

    def test_remove_bounds_replaces_old_pit_and_preserves_rails(self):
        extents = [
            {"index": 0, "id": 0x01, "layer": 0, "anchor_x": 20, "anchor_y": 8, "size": 5, "w": 12, "h": 4},
            {"index": 1, "id": 0xC2, "layer": 0, "anchor_x": 20, "anchor_y": 10, "size": 5, "w": 8, "h": 8},
            {"index": 2, "id": 0x07, "layer": 0, "anchor_x": 22, "anchor_y": 10, "size": 2, "w": 6, "h": 2},
            {"index": 3, "id": 0xC2, "layer": 0, "anchor_x": 4, "anchor_y": 4, "size": 0, "w": 4, "h": 4},
            {"index": 4, "id": 0x31, "layer": 0, "anchor_x": 18, "anchor_y": 14, "size": 7, "w": 8, "h": 1},
            {"index": 5, "id": 0x32, "layer": 0, "anchor_x": 24, "anchor_y": 14, "size": 1, "w": 2, "h": 1},
            {"index": 6, "id": 0x31, "layer": 0, "anchor_x": 4, "anchor_y": 4, "size": 2, "w": 3, "h": 1},
            {"index": 7, "id": 0xE0, "layer": 1, "anchor_x": 22, "anchor_y": 12, "size": 0, "w": 4, "h": 4},
        ]
        spec = {
            "room_id": "0xDA",
            "rom_sha256": "e" * 64,
            "mode": "closed_rim",
            "cut_rects_tile8": [[20, 10, 32, 20]],
            "lower_walk_rects_tile8": [[22, 12, 30, 18]],
            "remove_bounds_tile8": [20, 10, 34, 22],
        }
        plan, _ = dpc.compile_pit_spec(spec, extents=extents)
        removals = [e for e in plan["edits"] if e["op"] == "remove"]
        removed_indices = [e["index"] for e in removals]
        # Index 0 (wall 0x01), index 3 (outside bounds 0xC2), index 6 (outside rail 0x31) must remain untouched.
        # Index 4 (rail at x=18 w=8 extends into x=20..25) and index 5 (0x32 inside bounds) are removed and re-appended.
        self.assertEqual(removed_indices, [1, 2, 4, 5, 7])

        appends = [e["object"] for e in plan["edits"] if e["op"] == "append"]
        rail_positions = [i for i, o in enumerate(appends) if o["id"] in (0x31, 0x32)]
        layer0_pit_positions = [i for i, o in enumerate(appends) if o["list"] == 0 and o["id"] not in (0x31, 0x32)]
        self.assertEqual(len(rail_positions), 2)
        self.assertGreater(min(rail_positions), max(layer0_pit_positions))

    def test_validation_rejects_bad_hash_narrow_rim_bad_wall_and_bad_port(self):
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            dpc.compile_pit_spec(
                {
                    "room_id": 0xDA,
                    "rom_sha256": "0" * 64,
                    "mode": "closed_rim",
                    "cut_rects_tile8": [[10, 10, 20, 20]],
                },
                rom_bytes=b"abc",
            )
        with self.assertRaisesRegex(ValueError, "too narrow"):
            dpc.compile_pit_spec(
                {
                    "room_id": 0xDA,
                    "rom_sha256": "a" * 64,
                    "mode": "closed_rim",
                    "cut_rects_tile8": [[10, 10, 12, 20]],
                }
            )
        with self.assertRaisesRegex(ValueError, "does not match the cut boundary"):
            dpc.compile_pit_spec(
                {
                    "room_id": 0xDA,
                    "rom_sha256": "a" * 64,
                    "mode": "wall_abutted_cut",
                    "cut_rects_tile8": [[10, 10, 20, 20]],
                    "wall_abutted_edges": [
                        {"wall_tile8": [10, 5], "length": 10, "floor_side": "south"}
                    ],
                }
            )
        with self.assertRaisesRegex(ValueError, "must lie on the declared rim_loop_tile8"):
            dpc.compile_pit_spec(
                {
                    "room_id": 0xDA,
                    "rom_sha256": "a" * 64,
                    "mode": "closed_rim",
                    "cut_rects_tile8": [[10, 10, 20, 20]],
                    "rim_ports": [{"bounds_tile8": [14, 14, 15, 15], "object_ids": ["0x31"]}],
                }
            )

    def test_cli_writes_plan_and_intent_with_extents_json(self):
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            rom = td_path / "rom.sfc"
            rom.write_bytes(b"fake-rom-bytes")
            spec_path = td_path / "spec.json"
            extents_path = td_path / "extents.json"
            plan_out = td_path / "plan.json"
            intent_out = td_path / "intent.json"
            spec_path.write_text(
                json.dumps(
                    {
                        "room_id": "0xDA",
                        "mode": "closed_rim",
                        "cut_rects_tile8": [[10, 10, 22, 20]],
                        "remove_bounds_tile8": [10, 10, 24, 22],
                    }
                ),
                encoding="utf-8",
            )
            extents_path.write_text(
                json.dumps(
                    {
                        "Dungeon Object Extents": {
                            "objects": [
                                {"index": 3, "id": 0x31, "layer": 0, "anchor_x": 14, "anchor_y": 10, "size": 2, "w": 3, "h": 1}
                            ]
                        }
                    }
                ),
                encoding="utf-8",
            )
            rc = dpc.main(
                [
                    "--spec",
                    str(spec_path),
                    "--rom",
                    str(rom),
                    "--extents-json",
                    str(extents_path),
                    "--plan-out",
                    str(plan_out),
                    "--intent-out",
                    str(intent_out),
                ]
            )
            self.assertEqual(rc, 0)
            plan = json.loads(plan_out.read_text(encoding="utf-8"))
            intent = json.loads(intent_out.read_text(encoding="utf-8"))
            self.assertEqual(plan["rom_sha256"], hashlib.sha256(b"fake-rom-bytes").hexdigest())
            self.assertEqual(intent["room_id"], "0xDA")
            self.assertEqual(plan["edits"][0]["op"], "remove")


if __name__ == "__main__":
    unittest.main()
