"""Offline regression controls for the optional overworld frame observer."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
from overworld_edges import EdgeReview, OverworldEdgeRecorder, review_dumps
from scene_check import SceneDump
from lakesnes_gauntlet import LakeSnesRuntime


def row(frame, area, sub=0, *, mosaic=False, lag=False, module=9):
    return dict(frame=frame, area=area, sub=sub, mosaic=mosaic, lag=lag, module=module,
                indoors=False, buttons="UP", camera=[0, 0], link=[100, 100],
                forced_blank=False, mosaic_shadow=7)


class Edges(unittest.TestCase):
    def test_normal_step_holds_and_releases_with_observer_and_tripwire(self):
        for tripwire in (None, Mock(tripped=False)):
            if tripwire is not None:
                tripwire.check_runtime.side_effect = [None, "stop"]
            rt = object.__new__(LakeSnesRuntime)
            rt._ctx = 1
            rt.lib = Mock()
            rt.frames_run, rt.wall_seconds, rt.tripwires = 0, 0, tripwire
            samples = []
            rt.frame_observer = lambda rt, stats, pad: samples.append((rt.frames_run, pad))
            rt.set_buttons = Mock()
            result = rt.step(3, "UP")
            expected = 3 if tripwire is None else 2
            self.assertEqual(len(result), expected)
            self.assertEqual(samples, [(f+1, "UP") for f in range(expected)])
            self.assertEqual([c.args for c in rt.set_buttons.call_args_list], [("UP",), ("",)])
            rt.lib.gauntlet_run_frames.assert_not_called()

    def review(self, rows):
        r = EdgeReview("a" * 64, "fixture")
        for sample in rows:
            r.add(sample)
        r.finish()
        return r.report["edges"]

    def test_complete_repeated_mosaic_and_lag(self):
        e, = self.review([row(10, 51), row(11, 35, 1, mosaic=True), row(12, 35, 1),
                          row(13, 35, 6, mosaic=True, lag=True), row(14, 35)])
        self.assertEqual((e["from_area"], e["to_area"], e["lag_frames"],
                          e["mosaic_frames"], e["mosaic_episodes"]), (51, 35, 1, 2, 2))
        self.assertTrue(e["settled"] and e["repeated_mosaic_candidate"])

    def test_one_change_and_same_area_activity(self):
        e, = self.review([row(1, 51), row(2, 51, 2), row(3, 51), row(4, 35)])
        self.assertEqual((e["start_frame"], e["end_frame"], e["lag_frames"], e["mosaic_episodes"]),
                         (3, 4, 0, 0))

    def test_mosaic_already_active_on_approach_is_visible_in_count(self):
        e, = self.review([row(1, 51, mosaic=True), row(2, 35, mosaic=True)])
        self.assertTrue(e["mosaic_active_at_start"])
        self.assertEqual(e["mosaic_episodes"], 1)

    def test_gaps_and_missing_measurements_are_unknown(self):
        for second in (row(3, 35), row(2, 35, mosaic=None, lag=None)):
            e, = self.review([row(1, 51), second])
            self.assertIsNone(e["lag_frames"])
            self.assertIsNone(e["repeated_mosaic_candidate"])

    def test_dialogue_cannot_supply_a_settled_arrival(self):
        e, = self.review([row(1, 51), row(2, 35, 1), row(3, 35, module=14), row(4, 35)])
        self.assertFalse(e["settled"])
        self.assertEqual(e["end_frame"], 2)
        self.assertFalse(self.review([row(1, 51), row(2, 51, module=7), row(3, 35)]))

    def test_reordered_or_duplicate_frames_refused(self):
        with self.assertRaisesRegex(ValueError, "increase"):
            self.review([row(5, 51), row(5, 35)])

    def test_attached_observer_uses_one_runtime_and_captures_real_samples(self):
        with tempfile.TemporaryDirectory() as tmp:
            rt = SimpleNamespace(rom_sha256="b"*64, frame_observer=None, input_evidence={},
                                 u16=lambda a: 0, screenshot_rgba=lambda: bytes(256*224*4))
            rec = OverworldEdgeRecorder(rt, Path(tmp)/"capture")
            for f, (area, sub, size, nmi) in enumerate([(51,0,1,1), (35,1,4,1), (35,0,1,0)], 1):
                rt.frames_run = f
                rt.u8 = {0x7E0010:9, 0x7E001B:0, 0x7E0011:sub, 0x7E008A:area, 0x7E0095:7}.__getitem__
                stats = SimpleNamespace(mosaic_size=size, mosaic_layers=1, tm=1, ts=0,
                                        brightness=15, forced_blank=0, lag_frame=0, nmi_sampled=nmi)
                rt.frame_observer(rt, stats, "UP")
            run = Path(tmp)/"run.json"
            run.write_text(json.dumps(dict(rom_sha256="b"*64, steps=[dict(frames=3, buttons="UP")])))
            rec.close(run_path=run)
            self.assertIsNone(rt.frame_observer)
            report = json.loads((rec.out/"edges.json").read_text())
            self.assertEqual(report["run_sha256"], hashlib.sha256(run.read_bytes()).hexdigest())
            binding = OverworldEdgeRecorder.verify_controller_inputs(report, str(run))
            self.assertEqual(binding, {k: report[k] for k in ("run_path", "run_sha256")})
            e, = report["edges"]
            self.assertIsNone(e["lag_frames"])
            self.assertEqual(e["mosaic_episodes"], 1)
            self.assertEqual(e["source_sha256"], hashlib.sha256(Path(e["trace"]).read_bytes()).hexdigest())
            self.assertTrue(Path(e["approach_picture"]["image"]).is_file())
            self.assertTrue(all(Path(r["image"]).is_file() for r in e["captures"]))
            run.write_text(json.dumps(dict(schema="oracle.campaign-play.v1", rom=dict(sha256="b"*64),
                initial=dict(frame=0), steps=[dict(before=dict(frame=0), after=dict(frame=3),
                input=dict(hold_frames=3, release_frames=0, button="up"))])))
            rec.bind_controls(run)
            wrong = json.loads(run.read_text())
            wrong["steps"][0]["input"]["button"] = "down"
            run.write_text(json.dumps(wrong))
            with self.assertRaisesRegex(ValueError, "does not match"):
                rec.bind_controls(run)

    def test_bare_tape_binds_all_inputs_including_frames_outside_edges(self):
        with tempfile.TemporaryDirectory() as tmp:
            sha = "a" * 64
            rt = SimpleNamespace(rom_sha256=sha, frame_observer=None, u8=lambda addr: 0,
                                 input_evidence={"rom": {"sha256": sha}})
            rec = OverworldEdgeRecorder(rt, Path(tmp) / "capture")
            for frame, buttons in enumerate(("", "START", "START", "RIGHT+A"), 1):
                rt.frames_run = frame
                rec.observe(rt, None, buttons)
            path = Path(tmp) / "stop.tape.json"
            tape = dict(schema="oos.controller-tape.v1", total_frames=4,
                        entries=[["", 1], ["START", 2], ["A+RIGHT", 1]])
            path.write_text(json.dumps(tape))
            rec.close(run_path=path)
            report = json.loads((rec.out / "edges.json").read_text())
            self.assertEqual(report["run_sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
            tape["entries"][0][0] = "B"
            path.write_text(json.dumps(tape))
            with self.assertRaisesRegex(ValueError, "full observed controller"):
                rec.verify_controller_inputs(report, path)
            tape["total_frames"] = 3
            path.write_text(json.dumps(tape))
            with self.assertRaisesRegex(ValueError, "complete observer"):
                rec.verify_controller_inputs(report, path)
            tape["total_frames"] = 4
            path.write_text(json.dumps(tape))
            report["runtime_inputs"] = {}
            with self.assertRaisesRegex(ValueError, "cartridge mismatch"):
                rec.verify_controller_inputs(report, path)

    def test_cross_rom_scene_and_mismatched_controller_state_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for f, sha in [(1, "a"*64), (2, "b"*64)]:
                d = SceneDump(bytes(256*224*4), b"", b"", b"", bytes(0x2000),
                              meta=dict(label=f"{f:03}", frame=f, cart_sha256=sha))
                paths.append(d.write(Path(tmp)/f"{f:03}.scene.gz"))
            with self.assertRaisesRegex(ValueError, "one cartridge"):
                review_dumps(paths)
            run = Path(tmp)/"run.json"
            run.write_text(json.dumps(dict(rom_sha256="a"*64, steps=[dict(frames=1, buttons="",
                after=dict(module=9, sub=0, indoors=0, area=0, x=0, y=0))])))
            with self.assertRaisesRegex(ValueError, "disagrees"):
                review_dumps(paths[:1], run)


if __name__ == "__main__":
    unittest.main()
