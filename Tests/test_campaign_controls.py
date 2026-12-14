"""Continuous controller input preserves normal campaign evidence and deadlines."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

if __package__:
    from .test_campaign_play import RecordingRuntime, play, PNG_FIXTURE
else:
    from test_campaign_play import RecordingRuntime, play, PNG_FIXTURE
import campaign_controls as controls
from campaign_controller_replay import replay
import campaign_report
from PIL import Image
from io import BytesIO


class ControlsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        (self.out / "frames").mkdir()
        self.run = dict(
            schema=play.SCHEMA,
            run_id="example",
            rom=dict(source="rom", sha256="a" * 64, bytes=1),
            mode="scripted_control",
            status="running",
            start=dict(kind="cold_boot_blank_sram", warmup_frames=2),
            limits=dict(decisions=12, max_frames=200, model_timeout=3),
            steps=[],
            frames_run=0,
            decision_count=0,
            script=[],
            stop_reason=None,
        )

    def test_live_then_replay(self):
        self.check_live_then_replay("a")

    def test_grab_direction_replays_as_one_held_input(self):
        from lakesnes_gauntlet import parse_buttons_mask
        for direction in ("up", "down", "left", "right"):
            name = "a+" + direction
            self.assertEqual(parse_buttons_mask(name), parse_buttons_mask("A") | parse_buttons_mask(direction))
            with self.subTest(name=name):
                self.assertEqual(controls.schedules([name + ":12:3"], play.ACTIONS, 15, 1)[0]["button"], name)
        for name in ("up+down", "down+a", "a+down+b", "a+start", "a+down:601"):
            with self.assertRaises(ValueError):
                controls.schedules([name], play.ACTIONS, 999, 1)
        self.check_live_then_replay("a+down")

    def check_live_then_replay(self, grab):
        runtime = RecordingRuntime()
        published = controls.publish

        def operator(out, state):
            published(out, state)
            if state["status"] != "ready":
                return
            frame = state["timeline_frame"]
            commands = {2: ["right:7", grab + ":3:2"], 14: ["neutral:20"], 34: []}
            self.assertEqual(runtime.frames_run, frame)
            self.assertTrue((out / state["image"]).is_file())
            with self.assertRaises(ValueError):
                controls.submit(out, frame - 1, ["left"])
            controls.submit(out, frame, commands[frame])
            with self.assertRaises(FileExistsError):
                controls.submit(out, frame, ["left"])

        play.campaign_journal.write(self.out, self.run, "start")
        with patch.object(controls, "publish", side_effect=operator):
            play.execute_loop(
                runtime,
                self.out,
                self.run,
                script=(),
                deadline=time.monotonic() + 30,
                controls=controls.Controls(self.out, play.ACTIONS),
                journal=play.campaign_journal.write,
            )
        self.assertEqual(self.run["control_batches"], 2)
        self.assertEqual(self.run["stop_reason"], "operator_finished")
        self.assertEqual(self.run["script"], ["right", grab, "neutral"])
        self.assertEqual(
            runtime.inputs, [(2, ""), (7, "RIGHT"), (0, ""), (3, grab.upper()), (2, ""), (20, ""), (0, "")]
        )
        self.run["status"] = "complete"
        play.campaign_journal.write(self.out, self.run, "final")
        path = self.out / "run.json"
        receipt = campaign_report.load_run(path)
        self.assertEqual([play.history_entry(step)["action"] for step in receipt["player_history"]],
                         self.run["script"])
        with self.assertRaisesRegex(ValueError, "unsupported action"):
            play.valid_decision(dict(action="a+down", cue="", expectation=""))
        fresh = RecordingRuntime()
        fresh.reset = lambda hard: None
        fresh.screenshot_rgba = lambda: Image.open(BytesIO(PNG_FIXTURE)).convert("RGBA").tobytes()
        replay(fresh, [(path, receipt)], play.ACTIONS)
        self.assertEqual(runtime.inputs, fresh.inputs)

    def test_live_status_reports_form_and_keys_at_the_displayed_frame(self):
        controller = controls.Controls(self.out, play.ACTIONS)
        published = controls.publish

        def finish(out, state):
            published(out, state)
            controls.submit(out, state["timeline_frame"], [])

        for frame, form, keys, big in ((80, 5, 0, 0), (90, 0, 1, 0x0200), (100, None, None, None)):
            before = dict(timeline_frame=frame, image=f"frames/{frame:04d}.png", state={})
            if form is not None:
                before["observer"] = dict(flags=dict(current_form=form),
                                          resources=dict(small_keys=keys, big_key_bits=big))
            with patch.object(controls, "publish", side_effect=finish):
                controller.take(self.run, before, time.monotonic() + 30)
            state = json.loads((self.out / "controls.json").read_text())
            self.assertEqual((state["timeline_frame"], state["current_form"], state["small_keys"],
                              state["big_key_bits"]), (frame, form, keys, big))

    def test_idle_closes_without_input(self):
        runtime = RecordingRuntime()
        play.execute_loop(
            runtime,
            self.out,
            self.run,
            script=(),
            deadline=time.monotonic() + 5,
            controls=controls.Controls(self.out, play.ACTIONS),
        )
        self.assertEqual(runtime.inputs, [(2, "")])
        self.assertEqual(self.run["stop_reason"], "operator_idle_limit")

    def test_limits(self):
        for words in [
            ["x:0"],
            ["right:601"],
            ["up:1:601"],
            ["down:10:11"],
            ["left"] * 4,
            ["warp"],
            ["a:4:0:x"],
            ["up:-1"],
            ["a", "b", "x:1"],
            [123],
        ]:
            with self.assertRaises(ValueError):
                controls.schedules(words, play.ACTIONS, 20, 3)
        self.assertEqual(
            controls.schedules(["right"], play.ACTIONS, 20, 1), [play.input_schedule("right", 20)]
        )

    def test_live_cli_has_no_default_inputs(self):
        args = [
            "--rom",
            "x",
            "--expected-rom-sha256",
            "a" * 64,
            "--live-controls",
            "--mode",
            "scripted",
            "--tripwires",
        ]
        self.assertEqual(play.parse_args(args).script_actions, ())
        with patch("sys.stderr"):
            for bad in [
                args[:-1],
                args + ["--export-checkpoint"],
                args + ["--mode", "informed"],
                args[:2] + args[4:],
            ]:
                with self.assertRaises(SystemExit):
                    play.parse_args(bad)

    def test_long_local_trip_requires_pinned_tripwires_and_no_model(self):
        base = ["--rom", "x", "--decisions", "1536"]
        guards = ["--tripwires", "--expected-rom-sha256", "a" * 64]
        walk = ["--mode", "informed", "--until", "stop:D1"]
        live = ["--mode", "scripted", "--live-controls"]
        for mode in (walk, live):
            self.assertEqual(play.parse_args(base + guards + mode).decisions, 1536)
        with patch("sys.stderr"):
            for bad in (guards[1:] + walk, guards[:1] + walk, guards + ["--mode", "scripted"],
                        guards + walk + ["--consult-model", "auto"],
                        guards + walk + ["--model", "x", "--endpoint", "http://localhost"],
                        guards + walk + ["--decisions", "1537"],
                        guards + live + ["--script", ",".join(["a"] * 513)]):
                with self.subTest(case=bad[:5]), self.assertRaises(SystemExit):
                    play.parse_args(base + bad)

    def test_long_live_trip_replays_beyond_history_window(self):
        runtime = RecordingRuntime()
        self.run["limits"].update(decisions=513, max_frames=600)
        play.campaign_journal.write(self.out, self.run, "start")

        published = controls.publish

        def publish(out, state):
            published(out, state)
            if state["status"] == "ready":
                count = min(32, state["decisions_left"])
                controls.submit(out, state["timeline_frame"], ["right:1:0"] * count)

        with patch.object(controls, "publish", side_effect=publish):
            play.execute_loop(runtime, self.out, self.run, script=(), deadline=time.monotonic() + 30,
                              controls=controls.Controls(self.out, play.ACTIONS),
                              journal=play.campaign_journal.write)
        self.run["status"] = "complete"
        play.campaign_journal.write(self.out, self.run, "final")
        path = self.out / "run.json"
        receipt = campaign_report.load_run(path)
        self.assertEqual(len(receipt["player_history"]), 512)
        self.assertEqual(len(receipt["steps"]), 513)
        fresh = RecordingRuntime()
        fresh.reset = lambda hard: None
        fresh.screenshot_rgba = lambda: Image.open(BytesIO(PNG_FIXTURE)).convert("RGBA").tobytes()
        replay(fresh, [(path, receipt)], play.ACTIONS)
        self.assertEqual(runtime.inputs, fresh.inputs)

    def test_cli_submit(self):
        controls.publish(
            self.out,
            dict(
                status="ready",
                timeline_frame=321,
                decisions_left=40,
                frames_left=800,
                until=time.time() + 15,
            ),
        )
        subprocess.run(
            [sys.executable, controls.__file__, str(self.out), "send", "321", "b:6", "right:40"],
            check=True,
            capture_output=True,
        )
        self.assertEqual(json.loads((self.out / "buttons-321.json").read_text()), ["b:6", "right:40"])


if __name__ == "__main__":
    unittest.main()
