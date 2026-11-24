"""Independent synthetic placements expose false passes in room-wide audits."""
from __future__ import annotations

import argparse
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "validate_minecart_starts.py"
spec = importlib.util.spec_from_file_location("validate_minecart_starts", SCRIPT)
validator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validator)


def start(room=0x88, x=0x1160, y=0x10D0):
    return {"room": room, "x": x, "y": y}


def placement(track=3, layer=0, **kwargs):
    return {**start(**kwargs), "subtype": track, "layer": layer, "record_index": 0}


class InitialPlacementTests(unittest.TestCase):
    def setUp(self):
        self.starts = [start(0, 0, 0) for _ in range(32)]
        self.starts[3] = start()
        self.stops = {0x88: {26 * 64 + 44: 0xBA}}

    def audit(self, placements, tracks=(3,)):
        return validator.check_starts(self.starts, placements, self.stops, list(tracks))

    def codes(self, result):
        return [issue["code"] for issue in result["issues"]]

    def test_matching_start_and_stop_pass(self):
        self.assertEqual(self.audit([placement()])["status"], "pass")

    def test_track3_return_stops_do_not_replace_initial_match(self):
        returns = [placement(room=0x87, x=0x0E70, y=y) for y in (0x10D0, 0x1110)]
        self.assertIn("missing_initial_placement", self.codes(self.audit(returns)))
        result = self.audit(returns + [placement()])
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["tracks"][0]["initial_match_count"], 1)
        self.assertEqual(len(result["tracks"][0]["placements"]), 3)

    def test_duplicate_distinct_subtypes_at_same_stop_fail(self):
        dup = placement(track=2, room=0x88, x=0x1160, y=0x10D0)
        res = self.audit([placement(), dup], tracks=(3,))
        self.assertIn("duplicate_stop_placement", self.codes(res))
        self.assertEqual(res["status"], "fail")

    def test_other_subtype_on_same_stop_is_not_a_match(self):
        self.assertIn("missing_initial_placement", self.codes(self.audit([placement(track=1)])))

    def test_same_subtype_wrong_coordinate_is_not_a_match(self):
        self.assertIn("missing_initial_placement", self.codes(self.audit([placement(y=0x10D8)])))

    def test_initial_match_without_stop_fails(self):
        self.stops[0x88] = {26 * 64 + 44: 0xB0}
        self.assertEqual(self.codes(self.audit([placement()])), ["initial_point_not_on_stop"])

    def test_duplicate_nonzero_start_tuple_fails(self):
        self.starts[1] = start()
        result = self.audit([placement(), placement(track=1)], tracks=(1, 3))
        self.assertIn("duplicate_start_tuple", self.codes(result))
        dup_issue = next(i for i in result["issues"] if i["code"] == "duplicate_start_tuple")
        self.assertEqual(dup_issue["tracks"], [1, 3])

    def test_unselected_duplicate_does_not_fail_selected_track(self):
        self.starts[1] = start()
        self.assertEqual(self.audit([placement()])["status"], "pass")

    def test_disabled_zero_rooms_are_not_duplicate_starts(self):
        result = self.audit([], tracks=(0, 1))
        self.assertEqual(result["status"], "pass")
        self.assertEqual([r["status"] for r in result["tracks"]], ["disabled", "disabled"])

    def test_multiple_same_id_initial_records_fail(self):
        self.assertIn("multiple_initial_placements", self.codes(self.audit([placement(), placement()])))

    def test_stop_is_checked_on_placement_layer(self):
        self.assertIn("initial_point_not_on_stop", self.codes(self.audit([placement(layer=1)])))
        self.stops[0x88][0x1000 + 26 * 64 + 44] = 0xBA
        self.assertEqual(self.audit([placement(layer=1)])["status"], "pass")

    def test_invalid_room_or_coordinates_do_not_wrap_into_stop(self):
        self.starts[3] = start(x=0x1360)
        self.assertIn("invalid_start_coordinates", self.codes(self.audit([])))
        self.starts[3] = start(room=0x128)
        self.assertIn("invalid_start_room", self.codes(self.audit([])))


class CompiledInputTests(unittest.TestCase):
    def fixture(self):
        data = bytearray(0x8000)
        lines = ["[labels]"]
        for i, (field, symbol) in enumerate(validator.TABLE_SYMBOLS.items()):
            offset = i * 64
            lines.append(f"00:{0x8000 + offset:04X} {symbol}")
            for track in range(32):
                value = {"room": 0x88, "x": 0x1160, "y": 0x10D0}[field]
                data[offset + track * 2:offset + track * 2 + 2] = value.to_bytes(2, "little")
        return bytes(data), "\n".join(lines)

    def test_reads_all_32_compiled_entries(self):
        starts, addresses = validator.read_start_tables(*self.fixture())
        self.assertEqual(len(starts), 32)
        self.assertEqual(starts[31], start())
        self.assertEqual(addresses["x"]["snes_address"], "0x008040")

    def test_missing_or_malformed_wla_labels_fail(self):
        data, symbols = self.fixture()
        for invalid in (symbols.replace("[labels]", "[other]"), symbols + "\nnot-a-label"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validator.read_start_tables(data, invalid)

    def test_duplicate_label_fails(self):
        data, symbols = self.fixture()
        with self.assertRaisesRegex(ValueError, "Duplicate WLA"):
            validator.read_start_tables(data, symbols + "\n" + symbols.splitlines()[1])

    def test_truncated_rom_and_non_rom_address_fail(self):
        data, symbols = self.fixture()
        for rom, sym in ((data[:100], symbols), (data, symbols.replace("00:8000", "7E:8000")),
                         (data, symbols.replace("00:8000", "00:FFF0"))):
            with self.subTest(sym=sym), self.assertRaises(ValueError):
                validator.read_start_tables(rom, sym)

    def test_track_selection(self):
        self.assertEqual(validator.parse_tracks("0-2,0x3,3"), [0, 1, 2, 3])
        self.assertEqual(len(validator.parse_tracks("all")), 32)
        for raw in ("", "32", "4-1", "-1", "1-2-3"):
            with self.subTest(raw=raw), self.assertRaises(argparse.ArgumentTypeError):
                validator.parse_tracks(raw)


class TrackRoomBindingTests(unittest.TestCase):
    def setUp(self):
        self.starts = [start(0, 0, 0) for _ in range(32)]
        self.starts[2] = start(room=0x87, x=0x0F70, y=0x10E0)
        self.starts[3] = start(room=0x88, x=0x1160, y=0x10D0)
        self.stops = {
            0x87: {28 * 64 + 46: 0xB9},
            0x88: {26 * 64 + 44: 0xBA},
        }
        # Connect 0x87 <-> 0x88 horizontally across row 26..27 (x=63 <-> x=0).
        self.rail_rooms = {
            0x87: {**{(c, r): 0xB0 for c in range(14, 64) for r in (26, 27)}, (46, 28): 0xB9},
            0x88: {**{(c, r): 0xB0 for c in range(0, 45) for r in (26, 27)}, (44, 26): 0xBA},
            # 0xA8 has isolated rails not connected to 0x87.
            0xA8: {(c, r): 0xB0 for c in (14, 15) for r in (44, 45)},
            # 0x89 abuts 0x88 east, separated by a BA dead-end stop at (44, 26) in 0x88!
            0x89: {(c, r): 0xB0 for c in range(0, 10) for r in (26, 27)},
        }

    def test_valid_connected_multi_room_track_passes(self):
        placements = [
            placement(track=2, room=0x87, x=0x0F70, y=0x10E0),
            placement(track=3, room=0x88, x=0x1160, y=0x10D0),
            placement(track=2, room=0x88, x=0x1100, y=0x10D0),
            placement(track=3, room=0x87, x=0x0E70, y=0x10D0),
        ]
        result = validator.check_starts(
            self.starts, placements, self.stops, [2, 3], rail_rooms=self.rail_rooms
        )
        self.assertEqual(result["status"], "pass")

    def test_mismatched_disconnected_room_placement_fails(self):
        placements = [
            placement(track=2, room=0x87, x=0x0F70, y=0x10E0),
            placement(track=2, room=0xA8, x=0x1070, y=0x1580),
        ]
        result = validator.check_starts(
            self.starts, placements, self.stops, [2], rail_rooms=self.rail_rooms
        )
        self.assertEqual(result["status"], "fail")
        codes = [issue["code"] for issue in result["issues"]]
        self.assertIn("track_room_mismatch", codes)

    def test_stop_bumper_blocks_false_cross_room_connection(self):
        # 0x88 stops at x=44 with 0xBA East stop; 0x88->0x89 is NOT reachable for track 2.
        # Add rails right across x=45..63 in 0x88 after 0xBA to verify stop blocks traversal!
        for c in range(45, 64):
            for r in (26, 27):
                self.rail_rooms[0x88][(c, r)] = 0xB0
        self.rail_rooms[0x88][(44, 27)] = 0xBA
        placements = [
            placement(track=2, room=0x87, x=0x0F70, y=0x10E0),
            placement(track=2, room=0x89, x=0x1200, y=0x10D0),
        ]
        result = validator.check_starts(
            self.starts, placements, self.stops, [2], rail_rooms=self.rail_rooms
        )
        self.assertIn("track_room_mismatch", [i["code"] for i in result["issues"]])

    def test_disabled_or_out_of_range_subtype_placement_fails(self):
        placements = [
            placement(track=5, room=0xA8, x=0x1070, y=0x1580),
            placement(track=33, room=0x87, x=0x0F70, y=0x1180),
        ]
        result = validator.check_starts(
            self.starts, placements, self.stops, [5], rail_rooms=self.rail_rooms
        )
        codes = {i["code"] for i in result["issues"]}
        self.assertEqual(codes, {"disabled_track_placement", "invalid_minecart_subtype"})


class RailClearanceTests(unittest.TestCase):
    def test_intentional_stop_bumper_does_not_flag_while_overhead_clip_and_narrow_rail_flag(self):
        grid = bytearray(4096)
        # Clean 2x2 North dead-end stop 0xB7 at (10..11, 20..21) with 0x27 bumper at (10..11, 19).
        custom = {(c, r): 0xB7 for c in (10, 11) for r in (20, 21)}
        for (c, r), val in custom.items():
            grid[r * 64 + c] = val
        grid[19 * 64 + 10] = 0x27
        grid[19 * 64 + 11] = 0x27
        clean = validator.check_rail_clearance({0x77: grid}, {0x77: custom})
        self.assertEqual(clean["snag_count"], 0)
        self.assertEqual(clean["finding_count"], 0)

        # Overhead wall clip: 0xB4 corner at (22..23, 8) directly below wall 0x01 at (22..23, 7).
        grid2 = bytearray(4096)
        custom2 = {(22, 8): 0xB4, (23, 8): 0xB4}
        for (c, r), val in custom2.items():
            grid2[r * 64 + c] = val
        grid2[7 * 64 + 22] = 0x01
        grid2[7 * 64 + 23] = 0x04
        clip = validator.check_rail_clearance({0xDA: grid2}, {0xDA: custom2})
        self.assertGreater(clip["snag_count"], 0)
        self.assertTrue(any(f["code"] == "overhead_seat_clip" for f in clip["findings"]))

    def test_narrow_corridor_and_narrow_rim_port_detection(self):
        # 1) 1-Tile8 narrow vertical rail touching solid wall on West.
        grid = bytearray(4096)
        custom = {(14, 10): 0xB1, (14, 11): 0xB1}
        for (c, r), val in custom.items():
            grid[r * 64 + c] = val
        grid[10 * 64 + 13] = 0x01
        res = validator.check_rail_clearance({0xB8: grid}, {0xB8: custom})
        self.assertIn("rail_corridor_too_narrow", [f["code"] for f in res["findings"]])

        # 2) 2-Tile8 vertical rim port (16..17, 58) flanked by 0x01 at cols 15 and 18.
        grid_port = bytearray(4096)
        custom_port = {(16, 58): 0xB1, (17, 58): 0xB1}
        grid_port[58 * 64 + 16] = 0xB1
        grid_port[58 * 64 + 17] = 0xB1
        grid_port[58 * 64 + 15] = 0x01
        grid_port[58 * 64 + 18] = 0x01
        port_res = validator.check_rail_clearance({0x87: grid_port}, {0x87: custom_port})
        self.assertIn("narrow_rim_port", [f["code"] for f in port_res["findings"]])
        self.assertEqual(port_res["warning_count"], 1)

    def test_audit_rom_with_check_clearance_integration(self):
        # Minimal ROM reusing CompiledInputTests fixture + empty sprite/custom-collision tables.
        rom = bytearray(0x300000)
        lines = ["[labels]"]
        for i, (field, symbol) in enumerate(validator.TABLE_SYMBOLS.items()):
            offset = i * 64
            lines.append(f"00:{0x8000 + offset:04X} {symbol}")
            # All tracks disabled ($0000) -> no start issues; test clearance wiring cleanly.
            for track in range(32):
                rom[offset + track * 2:offset + track * 2 + 2] = (0).to_bytes(2, "little")
        # Point sprite table root (0x4C298) at 0x09:8000 -> 0x048000, filled with 0xFF terminators.
        rom[0x4C298:0x4C29A] = (0x8000).to_bytes(2, "little")
        rom[0x48000:0x48000 + 296 * 2] = b"\x00\x90" * 296
        rom[0x49000:0x49002] = b"\x00\xFF"
        # Write custom collision record for room 0x88 at $25:8090 -> PC 0x128090 -> $25:9000 (PC 0x129000).
        cc_base = validator.snes_to_pc(0x258090)
        cc_data = validator.snes_to_pc(0x259000)
        rom[cc_base + 0x88 * 3:cc_base + 0x88 * 3 + 3] = (0x259000).to_bytes(3, "little")
        # Single tile (42, 32) = 0xB3, end 0xFFFF.
        pos = 32 * 64 + 42
        rom[cc_data:cc_data + 7] = b"\xF0\xF0" + pos.to_bytes(2, "little") + b"\xB3\xFF\xFF"
        # Supply base grid with solid wall 0x02 right next to (42, 32) at (41, 32).
        base_grid = bytearray(4096)
        base_grid[32 * 64 + 41] = 0x02

        with TemporaryDirectory(prefix="oos-mc-cl-") as tmpdir:
            tmp = Path(tmpdir)
            rom_path = tmp / "test.sfc"
            sym_path = tmp / "test.sym"
            rom_path.write_bytes(rom)
            sym_path.write_text("\n".join(lines))
            rep = validator.audit_rom(rom_path, sym_path, [0], check_clearance=True, base_grids={0x88: base_grid})
        self.assertEqual(rep["status"], "fail")
        self.assertGreater(rep["clearance"]["snag_count"], 0)
        self.assertEqual(rep["clearance"]["findings"][0]["code"], "rail_corridor_too_narrow")


if __name__ == "__main__":
    unittest.main()
