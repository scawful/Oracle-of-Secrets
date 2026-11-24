"""Focused controller-loop and provenance checks for campaign_play."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
import campaign_play as play


class RecordingRuntime:
    def __init__(self):
        self.frames_run = 0
        self.inputs = []

    def step(self, frames, buttons=""):
        self.inputs.append((frames, buttons))
        self.frames_run += frames

    def probe(self):
        return dict.fromkeys(play.STATE_KEYS, 3)

    def u8(self, address):
        if address != play.SRAM_CRYSTALS:
            raise AssertionError(address)
        return 0x10

    def save_screenshot(self, destination):
        destination.write_bytes(b"png fixture")


class CampaignPlayTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.out = Path(temporary.name)
        (self.out / "frames").mkdir()
        self.runtime = RecordingRuntime()

    def run_fixture(self, **overrides):
        return {"status": "running", "start": {"warmup_frames": 2},
                "limits": {"decisions": 4, "max_frames": 100, "model_timeout": 3} | overrides,
                "steps": [], "frames_run": 0, "decision_count": 0}

    def test_scripted_inputs_order_and_frame_cap(self):
        run = self.run_fixture(max_frames=17)
        play.execute_loop(self.runtime, self.out, run, script=("right", "a"),
                          deadline=time.monotonic() + 2)
        self.assertEqual(self.runtime.inputs, [(2, ""), (12, "RIGHT"), (3, "")])
        self.assertEqual(run["stop_reason"], "frame_limit")
        self.assertEqual(run["frames_run"], 17)
        self.assertEqual(run["decision_count"], 1)
        event, = run["steps"]
        self.assertEqual(event["before"], run["initial"])
        self.assertEqual(event["after"]["frame"], 17)
        self.assertEqual(event["after"]["state"]["crystals"], 0x10)
        self.assertTrue((self.out / event["after"]["image"]).is_file())
        self.assertEqual(json.loads((self.out / "run.json").read_text())["steps"][0], event)

    def test_model_reads_only_keyframes_and_decision_history(self):
        observations = []
        run = self.run_fixture(decisions=2)

        def choose(frame, history, *, endpoint, model, timeout):
            self.assertEqual((frame, endpoint, model), (b"png fixture", "local", "player"))
            self.assertGreater(timeout, 0)
            self.assertLessEqual(timeout, 2)
            observations.append(history)
            return {"action": "a", "expectation": "advance", "cue": "visible prompt"}

        play.execute_loop(self.runtime, self.out, run, choose=choose, model="player",
                          endpoint="local", deadline=time.monotonic() + 2)
        self.assertEqual(observations, [[], [
            {"action": "a", "expectation": "advance", "cue": "visible prompt"}]])
        self.assertEqual(run["decision_count"], 2)
        self.assertEqual(run["stop_reason"], "decision_limit")

    def test_ocr_evidence_and_empty_screen(self):
        run = self.run_fixture(decisions=1)

        def read_screen(png, *, timeout):
            self.assertEqual(png, b"png fixture")
            self.assertGreater(timeout, 0)
            return ""

        def choose(text, history, **settings):
            self.assertEqual(text, "")
            self.assertEqual(history, [])
            return {"action": "neutral", "expectation": "wait", "cue": ""}

        play.execute_loop(self.runtime, self.out, run, choose=choose, read_screen=read_screen,
                          deadline=time.monotonic() + 2)
        self.assertEqual(run["steps"][0]["before"]["screen_text"], "")
        self.assertNotIn("screen_text", run["initial"])

    def test_invalid_decision_never_reaches_controller(self):
        run = self.run_fixture()

        def invalid(*args, **kwargs):
            return {"action": "up+a", "expectation": "", "cue": ""}

        with self.assertRaisesRegex(ValueError, "unsupported action"):
            play.execute_loop(self.runtime, self.out, run, choose=invalid,
                              deadline=time.monotonic() + 2)
        self.assertEqual(self.runtime.inputs, [(2, "")])
        self.assertEqual(run["steps"], [])

    def test_existing_run_directory_is_not_overwritten(self):
        rom = self.out / "test.sfc"
        rom.write_bytes(b"no need for an emulator")
        receipt = self.out / "run.json"
        receipt.write_text("existing\n")
        argv = ["--rom", str(rom), "--out", str(self.out)]
        with self.assertRaises(FileExistsError):
            play.supervisor(play.parse_args(argv), argv)
        self.assertEqual(receipt.read_text(), "existing\n")

    def test_worker_deadline_is_journaled(self):
        class TimedOutChild:
            pid = 123

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def wait(self, timeout=None):
                if timeout is not None:
                    raise play.subprocess.TimeoutExpired("worker", timeout)
                return -9

        rom = self.out / "test.sfc"
        rom.write_bytes(b"isolated command fixture")
        target = self.out / "fresh"
        argv = ["--rom", str(rom), "--out", str(target), "--timeout", "1"]
        with patch.object(play.subprocess, "Popen", return_value=TimedOutChild()) as launch:
            with patch.object(play.os, "killpg") as kill:
                self.assertEqual(play.supervisor(play.parse_args(argv), argv), 1)
        self.assertTrue(launch.call_args.kwargs["start_new_session"])
        kill.assert_called_once_with(123, play.signal.SIGKILL)
        receipt = json.loads((target / "run.json").read_text())
        self.assertEqual(receipt["status"], "timed_out")
        self.assertEqual(receipt["mode"], "scripted_control")
        self.assertEqual(receipt["start"]["kind"], "cold_boot_blank_sram")


if __name__ == "__main__":
    unittest.main()
