"""Exact fixture selection and runtime evidence contracts for campaign survey."""

from pathlib import Path
import hashlib
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
import campaign_survey as survey
from campaign_play import load_prior_run, source_record


def entrance(entrance_id, room_id, map_id):
    return {"entrance_id": entrance_id, "room_id": room_id,
            "map_id": map_id, "parent_id": map_id}


class CampaignSurveyTest(unittest.TestCase):
    def test_default_agent_run_rejects_fixture_before_rom_access(self):
        with self.assertRaises(SystemExit) as stopped, patch.object(survey, "survey") as worker:
            survey.main(["--rom", "unopened.sfc", "--out", "unused"])
        self.assertEqual(stopped.exception.code, 2)
        worker.assert_not_called()

    def setUp(self):
        self.graph = {"dungeon_item_timeline": {
            "D3_kalyxo": {"name": "Kalyxo Castle", "entrance_room": "0x56", "overworld_map": "0x0B"},
            "D8_sky": {"name": "Aether Spire", "entrance_room": "0xB8", "overworld_map": "0x87"},
        }}
        self.checkpoints = {"checkpoints": [
            {"id": "d3-entrance", "location": {"entrance": "0x2B"}, "expect": {"room": "0x59"}},
            {"id": "jump-d8-sky", "location": {"entrance": "0x29"}, "expect": {"room": "0x90"}},
        ]}

    def test_stop_selection_is_bounded_unique_and_deterministic(self):
        self.assertEqual(survey.select_stops(None), survey.STOPS)
        self.assertEqual(survey.select_stops("d8, S3,fortress"), ("D8", "S3", "FORTRESS"))
        for invalid in ("", "D2,d2", "../D2", "D9", "D1,"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                survey.select_stops(invalid)

    def test_different_named_room_only_falls_back_to_exact_graph_entrance(self):
        rows = [entrance(0x2B, 0x59, 0x0B), entrance(0x28, 0x56, 0x0B)]
        bound = survey.resolve_stop("D3", self.graph, self.checkpoints, rows)
        self.assertEqual((bound["entrance"], bound["fixture_room"]), (0x28, 0x56))
        self.assertEqual(bound["named_room"], 0x59)
        self.assertFalse(bound["named_progression_writes_applied"])
        wrong_region = [entrance(0x2B, 0x59, 0x0B), entrance(0x28, 0x56, 0x2F)]
        bound = survey.resolve_stop("D3", self.graph, self.checkpoints, wrong_region)
        self.assertEqual(bound["status"], "unsupported")

    def test_sky_fixture_stays_alternate_and_real_conflicts_are_unsupported(self):
        row = entrance(0x29, 0x90, 0x87)
        bound = survey.resolve_stop("D8", self.graph, self.checkpoints, [row, row])
        self.assertEqual((bound["fixture_room"], bound["graph_room"]), (0x90, 0xB8))
        self.assertEqual(bound["matching_triggers"], 2)
        self.assertIn("alternate", bound["reason"])
        conflict = [entrance(0x40, 0xB8, 0x87), entrance(0x41, 0xB8, 0x87)]
        self.assertEqual(survey.resolve_stop("D8", self.graph, self.checkpoints, conflict)["status"],
                         "unsupported")

    def test_refuses_source_hash_mismatch_before_any_fixture_runtime(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)
            rom = path / "rom.sfc"
            rom.write_bytes(b"wrong source bytes")
            with patch.object(survey, "LakeSnesRuntime") as runtime:
                code = survey.main(["--fixture-diagnostic", "--rom", str(rom), "--rom-sha256", "0" * 64,
                                    "--out", str(path / "new")])
            self.assertEqual(code, 1)
            runtime.assert_not_called()
            self.assertFalse((path / "new").exists())
            self.assertEqual(rom.read_bytes(), b"wrong source bytes")

    def test_fixture_origin_resumes_exact_placement_with_one_picture(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            rom = b"exact ROM"
            state = struct.pack("<4sII", b"LSSF", 2, 24) + bytes(12)
            image = b"\x89PNG\r\n\x1a\nfixture frame"
            before = root / "D1-before.png"
            before.write_bytes(image)
            stamp = "d" * 64
            report = {"rom": source_record(root / "rom.sfc", rom), "runtime_sha256": stamp,
                      "base": {"kind": "synthetic stop SRAM", "earned": False}}
            pose = {"indoors": 1, "room": 0x4A, "x": 48, "y": 56}
            row = {"stop": "D1", "name": "Mushroom Grotto", "entrance": 0x26,
                   "fixture_room": 0x4A, "compiled_map": 0x33, "before": pose,
                   "before_picture": {"path": before.name, "bytes": len(image),
                                      "sha256": hashlib.sha256(image).hexdigest()}}
            receipt, run = survey.write_fixture(root, row, state, 717, report, {})
            self.assertEqual(run["start"]["kind"], "placed_lakesnes_fixture")
            self.assertEqual(run["start"]["placement"]["emulator_frame"], 717)
            self.assertFalse(run["start"]["placement"]["earned"])
            self.assertEqual((run["frames_run"], run["decision_count"], run["steps"]), (0, 0, []))
            self.assertEqual(run["initial"]["frame"], 0)
            initial = receipt.parent / run["initial"]["image"]
            self.assertTrue(initial.samefile(before))
            setup, actual, png, recorded, history = load_prior_run(receipt, rom, stamp)
            self.assertEqual((actual, png, recorded, history), (state, image, pose, []))
            self.assertEqual(setup["timeline_frame"], 0)
            with self.assertRaisesRegex(ValueError, "runtime"):
                load_prior_run(receipt, rom, "0" * 64)
            (receipt.parent / run["checkpoint"]["path"]).write_bytes(bytes(24))
            with self.assertRaisesRegex(ValueError, "hash or size mismatch"):
                load_prior_run(receipt, rom, stamp)

    def test_result_requires_a_settled_after_capture(self):
        before = {"indoors": 1, "room": 4, "area": 0, "x": 20, "y": 20,
                  "module": 7, "sub": 0, "bright_q": 15}
        for after, neutral, expected in (
            ({**before, "room": 8}, before, "transitioned"),
            ({**before, "room": 8}, {**before, "room": 8}, "blocked"),
            ({**before, "room": 8, "sub": 2}, before, "blocked"),
        ):
            self.assertEqual(survey.classify(before, after, neutral, "up")[0], expected)

    def test_input_must_advance_in_its_direction_beyond_idle(self):
        before = {"indoors": 1, "room": 4, "area": 0, "x": 20, "y": 20,
                  "module": 7, "sub": 0, "bright_q": 15}
        for name, after, neutral, expected in (
            ("collision", before, before, "blocked"),
            ("idle_only", {**before, "y": 16}, {**before, "y": 16}, "blocked"),
            ("backward", {**before, "y": 24}, before, "blocked"),
            ("sideways", {**before, "x": 24}, before, "blocked"),
            ("against_backward_idle", before, {**before, "y": 24}, "blocked"),
            ("forward_beyond_idle", {**before, "y": 12}, {**before, "y": 16}, "moved"),
        ):
            with self.subTest(name=name):
                self.assertEqual(survey.classify(before, after, neutral, "up")[0], expected)


if __name__ == "__main__":
    unittest.main()
