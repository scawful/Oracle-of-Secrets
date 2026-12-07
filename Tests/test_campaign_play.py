"""Focused controller-loop and provenance checks for campaign_play."""
from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path
import struct
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
import campaign_play as play


def png_bytes(image):
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


PNG_FIXTURE = png_bytes(Image.new("RGB", (256, 224)))
UNCHANGED = "No visible pixels changed between the sampled screenshots."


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
        destination.write_bytes(PNG_FIXTURE)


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

    def test_runtime_records_only_successful_loads_and_writes_touching_hp(self):
        import lakesnes_gauntlet as gauntlet
        lib = Mock()
        with patch.object(gauntlet, "compile_shim", return_value=lib), \
             patch.object(gauntlet, "check_gameplay_sha"):
            with gauntlet.LakeSnesRuntime(b"cartridge") as runtime:
                lib.gauntlet_load_sram.return_value = 0
                self.assertFalse(runtime.load_sram(b"wrong size"))
                self.assertNotIn("seed", runtime.input_evidence)
                lib.gauntlet_load_sram.return_value = 1
                self.assertTrue(runtime.load_sram(b"prepared"))
                runtime.frames_run = 8
                runtime.w8(0x7EF36C, 24)
                self.assertNotIn("first_hp_write", runtime.input_evidence)
                runtime.w16(0xF36C, 0x2028)  # Upper byte aliases current HP.
                runtime.w8(0x7EF36D, 48)
                self.assertEqual(runtime.input_evidence["first_hp_write"],
                                 {"frame": 8, "address": 0xF36C, "value": 0x2028, "width": 2})
                import savestate_guard
                with self.assertRaises(savestate_guard.SavestateMismatchError):
                    runtime.load_state(b"unregistered")
                savestate_guard.register_live_snapshot(b"replacement", rom_sha256=runtime.rom_sha256)
                runtime.load_state(b"replacement")
                self.assertEqual(runtime.input_evidence["seed"]["kind"], "sram")
                self.assertEqual(runtime.input_evidence["first_reload"]["frame"], 8)
            with runtime:
                savestate_guard.register_live_snapshot(b"fresh console", rom_sha256=runtime.rom_sha256)
                runtime.load_state(b"fresh console")
                self.assertEqual(runtime.input_evidence["seed"]["frame"], 0)
                self.assertNotIn("first_wram_write", runtime.input_evidence)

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

    def test_informed_consult_executes_one_bounded_action_and_keeps_policy_memory_honest(self):
        from campaign_consult import AUDIT_NAME, campaign_model

        run = self.run_fixture(decisions=2)
        director = Mock()
        director.milestone.return_value = None
        director.memory = {"baseline_probes": 0}
        director.config = {"mode": "informed", "objective": "Find village cave", "profile": "average",
                           "route": [], "consult": {"model": "advisor", "endpoint": "http://127.0.0.1",
                                                     "budget": 1, "timeout": 3, "stall_decisions": 0,
                                                     "beat_start": True}}

        def plan(*args):
            director.memory["baseline_probes"] += 1
            return {"action": "down", "expectation": "move", "cue": "informed route",
                    "hold_frames": 4, "release_frames": 2, "skill": "walk"}

        director.informed.side_effect = plan
        state = dict.fromkeys(play.STATE_KEYS, 0) | {"module": 9, "area": 0x23, "bright_q": 15}
        director.consult_choices.return_value = [
            {"action": "up", "hold_frames": 12, "release_frames": 2, "dx": 0, "dy": -18},
            {"action": "left", "hold_frames": 12, "release_frames": 2, "dx": -18, "dy": 0},
        ]
        answer = {"choice": "route1"}
        with patch.object(self.runtime, "probe", return_value=state), \
             patch.object(campaign_model, "chat_json", return_value=answer) as chat:
            play.execute_loop(self.runtime, self.out, run, director=director,
                              deadline=time.monotonic() + 3)
        self.assertEqual([step["action"] for step in run["steps"]], ["up", "down"])
        self.assertEqual(run["steps"][0]["consultation"]["trigger"], "beat_start")
        self.assertTrue(run["steps"][0]["consultation"]["source_selected"])
        self.assertEqual(director.memory["baseline_probes"], 1)
        self.assertEqual(chat.call_count, 1)
        self.assertTrue((self.out / AUDIT_NAME).is_file())
        self.assertIn((12, "UP"), self.runtime.inputs)
        director.consult_choices.assert_called_once()

    def test_switching_advisors_retains_earned_route_and_resets_only_the_advisor(self):
        from campaign_director import policy_key
        config = {"mode": "informed", "until": "item:moon_pearl", "profile": "average"}
        memory = {"origins_pearl": {"stage": 5}, "local_consult": {"attempts": 2}}
        prior = {"config": config, "key": policy_key(config), "memory": memory, "verdict": {}}
        new = {**config, "until": "credits", "consult": {"model": "auto"}}
        self.assertEqual(play.resume_navigation(new, prior), {"origins_pearl": {"stage": 5}})
        self.assertEqual(play.resume_navigation(config, prior), memory)
        self.assertEqual(play.resume_navigation({**new, "mode": "first-time"}, prior), {})
        self.assertEqual(play.resume_navigation({**new, "route": [{"x": 5}]}, prior), {})

    def test_model_reads_only_keyframes_and_decision_history(self):
        observations = []
        run = self.run_fixture(decisions=2)

        def choose(frame, history, *, endpoint, model, timeout):
            self.assertEqual((frame, endpoint, model), (PNG_FIXTURE, "local", "player"))
            self.assertGreater(timeout, 0)
            self.assertLessEqual(timeout, 2)
            observations.append(history)
            return {"action": "a", "expectation": "advance", "cue": "visible prompt"}

        play.execute_loop(self.runtime, self.out, run, choose=choose, model="player",
                          endpoint="local", deadline=time.monotonic() + 2)
        self.assertEqual(observations, [[], [
            {"action": "a", "expectation": "advance", "cue": "visible prompt",
             "visible_outcome": UNCHANGED}]])
        self.assertEqual(run["decision_count"], 2)
        self.assertEqual(run["stop_reason"], "decision_limit")
        self.assertEqual(run["steps"][0]["visible_outcome"], UNCHANGED)

    def test_budget_limited_plan_preserves_the_last_observed_input(self):
        from campaign_model import CampaignModelError

        run = self.run_fixture()
        clock = [100]
        trial = Mock()
        trial.memory = {"committed": []}
        trial.config = {"mode": "first-time", "objective": "", "profile": "average"}
        trial.milestone.return_value = None

        def choose(_frame, _history, timeout, _objective):
            if not trial.memory["committed"]:
                trial.memory["committed"].append("first")
                return {"action": "a", "expectation": "advance", "cue": "visible prompt",
                        "hold_frames": 4, "release_frames": 8, "skill": "fixture"}
            self.assertLessEqual(timeout, 1)
            trial.memory["committed"].append("unissued")
            clock[0] = 101
            raise CampaignModelError("model request timed out")

        trial.vision.side_effect = choose
        with patch.object(play.time, "monotonic", side_effect=lambda: clock[0]):
            play.execute_loop(self.runtime, self.out, run, director=trial,
                              deadline=101, checkpoint_on_budget=True)
        self.assertEqual(run["stop_reason"], "wall_budget_checkpoint")
        self.assertEqual(len(run["steps"]), 1)
        self.assertEqual(run["frames_run"], run["steps"][0]["after"]["frame"])
        self.assertEqual(run["player_history"][0]["action"], "a")
        self.assertEqual(trial.memory["committed"], ["first"])

    def test_bad_model_reply_at_budget_is_not_a_cooperative_stop(self):
        from campaign_model import CampaignModelError

        run = self.run_fixture()
        clock = [100]

        def choose(_frame, history, **_settings):
            if not history:
                return {"action": "a", "expectation": "advance", "cue": "visible prompt"}
            clock[0] = 101
            raise CampaignModelError("invalid controller decision")

        with patch.object(play.time, "monotonic", side_effect=lambda: clock[0]):
            with self.assertRaisesRegex(CampaignModelError, "invalid controller"):
                play.execute_loop(self.runtime, self.out, run, choose=choose,
                                  deadline=101, checkpoint_on_budget=True)
        self.assertEqual(len(run["steps"]), 1)
        self.assertIsNotNone(run["steps"][0]["after"])
        self.assertNotIn("stop_reason", run)

    def test_input_timeout_is_not_a_resumable_boundary(self):
        run = self.run_fixture()
        run["start"]["warmup_frames"] = 0
        with patch.object(self.runtime, "step", side_effect=TimeoutError("input interrupted")):
            with self.assertRaisesRegex(TimeoutError, "input interrupted"):
                play.execute_loop(self.runtime, self.out, run, script=("a",),
                                  deadline=time.monotonic() + 2, checkpoint_on_budget=True)
        self.assertIsNone(run["steps"][0]["after"])
        self.assertNotIn("stop_reason", run)

    def test_pixel_count_and_inclusive_bounds_come_from_rgb_changes(self):
        after = Image.new("RGBA", (256, 224), (0, 0, 0, 255))
        after.putpixel((13, 4), (0, 0, 1, 255))
        after.putpixel((2, 9), (1, 2, 3, 255))
        after.putpixel((254, 1), (0, 0, 0, 1))
        path = self.out / "after.png"
        after.save(path)
        self.assertEqual(play.compare_visible_pixels(PNG_FIXTURE, path),
                         "2 visible pixels changed between the sampled screenshots, "
                         "within x=2–13, y=4–9.")

    def test_ocr_evidence_and_empty_screen(self):
        run = self.run_fixture(decisions=1)
        earlier = {"action": "right", "expectation": "advance", "cue": "visible prompt"}
        run["player_history"] = [{**earlier, "visible_outcome": UNCHANGED}]

        def read_screen(png, *, timeout):
            self.assertEqual(png, PNG_FIXTURE)
            self.assertGreater(timeout, 0)
            return ""

        def choose(text, history, **settings):
            self.assertEqual(text, "")
            self.assertEqual(history, [earlier])
            return {"action": "neutral", "expectation": "wait", "cue": ""}

        play.execute_loop(self.runtime, self.out, run, choose=choose, read_screen=read_screen,
                          deadline=time.monotonic() + 2)
        self.assertEqual(run["steps"][0]["before"]["screen_text"], "")
        self.assertNotIn("screen_text", run["initial"])
        self.assertNotIn("visible_outcome", run["steps"][0])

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
            kill = Mock()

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
        for label, env, pid, shared in (
            ("standalone", {}, 456, False),
            ("series", {"OOS_CAMPAIGN_SERIES_PGID": "456"}, 456, True),
            ("stale-env", {"OOS_CAMPAIGN_SERIES_PGID": "789"}, 456, False),
            ("follower", {"OOS_CAMPAIGN_SERIES_PGID": "456"}, 789, False),
        ):
            with self.subTest(label=label):
                child = TimedOutChild()
                child.kill.reset_mock()
                target = self.out / label
                argv = ["--rom", str(rom), "--out", str(target), "--timeout", "1"]
                with (patch.dict(play.os.environ, env, clear=True),
                      patch.object(play.os, "getpgrp", return_value=456),
                      patch.object(play.os, "getpid", return_value=pid),
                      patch.object(play.subprocess, "Popen", return_value=child) as launch,
                      patch.object(play.os, "killpg") as kill_group):
                    self.assertEqual(play.supervisor(play.parse_args(argv), argv), 1)
                self.assertEqual(launch.call_args.kwargs["start_new_session"], not shared)
                if shared:
                    child.kill.assert_called_once_with()
                    kill_group.assert_not_called()
                else:
                    kill_group.assert_called_once_with(123, play.signal.SIGKILL)
                    child.kill.assert_not_called()
                receipt = json.loads((target / "run.json").read_text())
                self.assertEqual(receipt["status"], "timed_out")
                self.assertEqual(receipt["mode"], "scripted_control")
                self.assertEqual(receipt["start"]["kind"], "cold_boot_blank_sram")

    def checkpoint_fixture(self):
        rom = b"Oracle cartridge fixture"
        rom_record = play.source_record(self.out / "fixture.sfc", rom)
        state = struct.pack("<4sIIIII", b"LSSF", 2, 24, 1, 1, 1)
        state_file = self.out / play.CHECKPOINT_NAME
        state_file.write_bytes(state)
        png = PNG_FIXTURE
        png_file = self.out / "frames/last.png"
        png_file.write_bytes(png)
        tail = {"image": "frames/last.png", "frame": 12, "timeline_frame": 42,
                "state": self.runtime.probe() | {"crystals": 0x10}}
        decision = {"action": "a", "expectation": "advance", "cue": "visible dialog"}
        run = {
            "schema": play.SCHEMA, "run_id": "segment-1", "status": "complete",
            "rom": rom_record, "steps": [{"after": tail}], "frames_run": 12,
            "player_history": [decision],
            "checkpoint": {
                **play.source_record(state_file, state), "path": play.CHECKPOINT_NAME,
                "format": play.CHECKPOINT_FORMAT, "version": 2, "runtime_sha256": "current",
                "timeline_frame": 42,
                "observation": {
                    **play.source_record(png_file, png), "image": "frames/last.png",
                },
            },
        }
        play.write_journal(self.out, run)
        return rom, state, png, decision

    def test_resume_preserves_observation_and_player_history_without_frames(self):
        rom, state, png, decision = self.checkpoint_fixture()
        receipt = self.out / "run.json"
        previous_bytes = receipt.read_bytes()
        start, save, after_png, probe, history = play.load_prior_run(receipt, rom, "current")
        self.assertEqual(save, state)
        self.assertEqual(start["prior_run"], {
            **play.source_record(receipt, previous_bytes), "run_id": "segment-1"})
        run = self.run_fixture(decisions=1)
        run["start"] = start
        run["player_history"] = history

        def choose(frame, seen, **settings):
            self.assertEqual(self.runtime.inputs, [])
            self.assertEqual(frame, png)
            self.assertEqual(seen, [decision])
            return {"action": "right", "expectation": "move", "cue": "open path"}

        play.execute_loop(self.runtime, self.out, run, choose=choose, initial_png=after_png,
                          expected_state=probe, deadline=time.monotonic() + 2)
        self.assertEqual((run["initial"]["frame"], run["initial"]["timeline_frame"]), (0, 42))
        self.assertEqual(run["steps"][0]["after"]["timeline_frame"], 62)
        self.assertEqual([entry["action"] for entry in run["player_history"]], ["a", "right"])

    def test_resume_rejects_wrong_rom_runtime_and_tampered_state(self):
        rom, state, _, _ = self.checkpoint_fixture()
        receipt = self.out / "run.json"
        with self.assertRaisesRegex(ValueError, "ROM differs"):
            play.load_prior_run(receipt, b"different ROM", "current")
        with self.assertRaisesRegex(ValueError, "incompatible"):
            play.load_prior_run(receipt, rom, "outdated")
        state_file = self.out / play.CHECKPOINT_NAME
        state_file.write_bytes(state[:-1] + b"\xff")
        with self.assertRaisesRegex(ValueError, "hash or size mismatch"):
            play.load_prior_run(receipt, rom, "current")

    def test_resume_rejects_invalid_native_header_even_with_matching_digest(self):
        rom, state, _, _ = self.checkpoint_fixture()
        path = self.out / play.CHECKPOINT_NAME
        corrupt = b"fake" + state[4:]
        path.write_bytes(corrupt)
        receipt = self.out / "run.json"
        run = json.loads(receipt.read_text())
        run["checkpoint"].update(play.source_record(path, corrupt))
        play.write_journal(self.out, run)
        with self.assertRaisesRegex(ValueError, "LSSF checkpoint header"):
            play.load_prior_run(receipt, rom, "current")

    def test_resume_rejects_tampered_last_observation(self):
        rom, _, png, _ = self.checkpoint_fixture()
        (self.out / "frames/last.png").write_bytes(png + b"extra")
        with self.assertRaisesRegex(ValueError, "hash or size mismatch"):
            play.load_prior_run(self.out / "run.json", rom, "current")

    def test_resume_retains_optional_vision_outcome_in_history(self):
        rom, _, _, decision = self.checkpoint_fixture()
        receipt = self.out / "run.json"
        run = json.loads(receipt.read_text())
        run["player_history"][0]["visible_outcome"] = UNCHANGED
        play.write_journal(self.out, run)
        *_, history = play.load_prior_run(receipt, rom, "current")
        self.assertEqual(history, [{**decision, "visible_outcome": UNCHANGED}])


if __name__ == "__main__":
    unittest.main()
