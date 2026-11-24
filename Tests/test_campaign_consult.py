import argparse
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts" / "QA"))
import campaign_consult as consult
from campaign_consult import main, render
from campaign_model import CampaignModelError
from campaign_report import load_run
from campaign_report import STATE_FIELDS


class CampaignConsultTest(unittest.TestCase):
    def make_receipt(self, folder, mode="informed_control"):
        state = dict.fromkeys(STATE_FIELDS, 0)
        state.update(module=9, area=0x23, x=1560, y=2849, crystals=0, bright_q=15)
        captures = []
        for index in range(8):
            image = f"frame-{index}.png"
            (folder / image).write_bytes(b"\x89PNG\r\n\x1a\n")
            captures.append({"image": image, "frame": index * 8, "state": state})
        steps = [{"step": index, "action": "left", "cue": "", "expectation": "",
                  "input": {"button": "left", "hold_frames": 6, "release_frames": 2},
                  "before": before, "after": after}
                 for index, (before, after) in enumerate(zip(captures, captures[1:]), 1)]
        receipt = folder / "fixture.json"
        receipt.write_text(json.dumps({"schema": "oracle.campaign-play.v1", "status": "complete",
                                      "mode": mode, "rom": {"source": "/fixture.sfc",
                                                           "bytes": 1, "sha256": "0" * 64},
                                      "start": {"kind": "cold_boot_blank_sram", "warmup_frames": 0},
                                      "limits": {}, "frames_run": 56, "stop_reason": "decision_limit",
                                      "steps": steps, "decision_count": len(steps), "initial": captures[0]}))
        return receipt

    def test_local_informed_packet_bounds_controls_and_links(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            receipt = self.make_receipt(folder)
            request = render(receipt, folder=folder, stake="Reach Farore",
                             question="Which route?", trigger="repeated_failure")
            self.assertEqual(request.count(" held 6 frames"), 6)
            self.assertEqual(request.count(".png)"), 2)
            self.assertIn("Wayward Village", request)
            self.assertIn("frame-7.png", request)
            self.assertIn("decision\\_limit", request)

    def test_blind_receipt_rejected(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            receipt = self.make_receipt(folder, "model_control")
            with self.assertRaisesRegex(ValueError, "require informed_control"):
                render(receipt, folder=folder, stake="Reach Farore",
                       question="Which route?", trigger="beat_start")
            self.assertFalse((folder / "campaign-consult.md").exists())

    def runtime_fixture(self, folder):
        run = load_run(self.make_receipt(folder))
        for step in run["steps"]:
            step["skill"] = "walk"
        last = run["steps"][-1]["after"]
        policy = {"mode": "informed", "until": "room:0x0FE", "route": [],
                  "consult": {"model": "local-advisor", "endpoint": "http://127.0.0.1:1234/v1",
                              "budget": 2, "stall_decisions": 3, "timeout": 8, "beat_start": False}}
        return run, last, policy

    def test_local_stall_request_is_deduped_and_sends_only_minimal_informed_fields(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            run, last, policy = self.runtime_fixture(folder)
            response = {"action": "right", "cue": "Left inputs left the sampled position unchanged.",
                        "expectation": "Check for a rightward change."}
            memory = {}
            with patch.object(consult.campaign_model, "chat_json", return_value=response) as chat:
                action, evidence = consult.next_decision(
                    policy, memory, run["steps"], last, baseline={"status": "blocked"},
                    out=folder, seconds_left=4)
                repeated = consult.next_decision(
                    policy, memory, run["steps"], last, baseline={"status": "blocked"},
                    out=folder, seconds_left=4)
            self.assertEqual(repeated, (None, None))
            self.assertEqual(action["action"], "right")
            self.assertEqual(action["hold_frames"], 6)
            self.assertEqual(evidence["status"], "proposed")
            self.assertEqual(chat.call_count, 1)
            self.assertEqual(chat.call_args.kwargs["timeout"], 3)
            payload = json.dumps(chat.call_args.args)
            self.assertNotIn("/fixture.sfc", payload)
            self.assertNotIn("frame-7.png", payload)
            self.assertNotIn("checkpoint", payload)
            self.assertIn("recent_stationary_controller_probes", payload)
            events = [json.loads(line) for line in (folder / consult.AUDIT_NAME).read_text().splitlines()]
            self.assertEqual([event["status"] for event in events], ["requested", "proposed"])

    def test_advisor_failure_and_unhelpful_reply_keep_normal_policy(self):
        for returned, expected in ((CampaignModelError("unavailable"), "fallback_error"),
                                    ({"action": "left", "cue": "Try again", "expectation": "Move"},
                                     "fallback_repeated_action"),
                                    ({"action": "abstain", "cue": "Insufficient", "expectation": "Unknown"},
                                     "fallback_abstained")):
            with self.subTest(expected=expected), TemporaryDirectory() as directory:
                folder = Path(directory)
                run, last, policy = self.runtime_fixture(folder)
                with patch.object(consult.campaign_model, "chat_json", side_effect=[returned]):
                    action, evidence = consult.next_decision(
                        policy, {}, run["steps"], last, baseline={"status": "blocked"},
                        out=folder, seconds_left=9)
                self.assertIsNone(action)
                self.assertEqual(evidence["status"], expected)

    def test_grounded_consult_can_only_dispatch_measured_timing(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            run, last, policy = self.runtime_fixture(folder)
            choices = [
                dict(action="up", hold_frames=9, release_frames=2, dx=0, dy=-12, distance_gain=12),
                dict(action="right", hold_frames=6, release_frames=2, dx=9, dy=0, distance_gain=-9),
            ]
            memory = {}
            with patch.object(consult.campaign_model, "chat_json", return_value={"choice": "route1"}) as chat:
                action, evidence = consult.next_decision(
                    policy, memory, run["steps"], last, baseline={"status": "blocked"},
                    out=folder, seconds_left=9, choices=lambda: choices)
            self.assertEqual((action["action"], action["hold_frames"], action["release_frames"]),
                             ("up", 9, 2))
            self.assertEqual(evidence["selection_source"], "local_model")
            self.assertEqual(chat.call_args.kwargs["schema"]["properties"]["choice"]["enum"],
                             ["route1", "route2", "abstain"])

    def test_no_model_call_for_empty_single_or_invalid_grounded_probes(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            run, last, policy = self.runtime_fixture(folder)
            option = dict(action="right", hold_frames=6, release_frames=2, dx=9, dy=0)
            with patch.object(consult.campaign_model, "chat_json") as chat:
                for choices, expected in (([], "fallback_no_choices"),
                                          ([option], "proposed"),
                                          ([option | {"hold_frames": 13}], "fallback_error")):
                    action, evidence = consult.next_decision(
                        policy, {}, run["steps"], last, baseline={"status": "blocked"},
                        out=folder, seconds_left=9, choices=lambda: choices)
                    self.assertEqual(evidence["status"], expected)
                    self.assertEqual(action is not None, expected == "proposed")
                chat.assert_not_called()

    def test_grounded_probe_spends_model_deadline_and_is_lazy_when_skipped(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            run, last, policy = self.runtime_fixture(folder)
            row = dict(action="right", hold_frames=6, release_frames=2, dx=9, dy=0)

            def probe():
                return [row]

            with patch.object(consult.campaign_model, "chat_json") as chat:
                self.assertEqual(consult.next_decision(
                    policy, {}, run["steps"], last, baseline={"status": "reached"},
                    out=folder, seconds_left=9, choices=lambda: self.fail("unexpected probe")),
                    (None, None))
                with patch.object(consult, "monotonic", side_effect=[2, 5, 5]):
                    action, evidence = consult.next_decision(
                        policy, {}, run["steps"], last, baseline={"status": "blocked"},
                        out=folder, seconds_left=4, choices=probe)
                self.assertIsNone(action)
                self.assertEqual(evidence["status"], "fallback_budget")
                chat.assert_not_called()

    def test_auto_loads_only_for_measured_ambiguity(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            run, last, policy = self.runtime_fixture(folder)
            policy["consult"]["model"] = "auto"
            row = dict(action="right", hold_frames=6, release_frames=2, dx=9, dy=0)
            other = row | {"action": "up", "dx": 0, "dy": -9}
            with (patch.object(consult.campaign_local, "managed_advisor") as advisor,
                  patch.object(consult.campaign_model, "chat_json",
                               return_value={"choice": "route2"}) as chat):
                advisor.return_value.__enter__.return_value = "owned-test-advisor"
                args = (policy, {}, run["steps"], last)
                opts = dict(baseline={"status": "blocked"}, out=folder, seconds_left=9)
                self.assertEqual(consult.next_decision(*args, **opts), (None, None))
                self.assertIsNotNone(consult.next_decision(*args, **opts, choices=lambda: [row])[0])
                advisor.assert_not_called()
                action, evidence = consult.next_decision(policy, {}, run["steps"], last, **opts,
                                                         choices=lambda: [row, other])
            self.assertEqual(action["action"], "up")
            self.assertEqual(evidence["resolved_model"], "oracle-tools-7b")
            self.assertEqual(chat.call_args.kwargs["model"], "owned-test-advisor")
            self.assertLess(chat.call_args.kwargs["timeout"], 7)
            advisor.return_value.__exit__.assert_called_once()

    def test_config_rejects_nonloopback_or_first_time_and_forwards_only_opt_in(self):
        parser = argparse.ArgumentParser()
        parser.add_argument("--mode", default="informed")
        parser.add_argument("--model", default="baseline")
        consult.add_options(parser)
        disabled = parser.parse_args([])
        self.assertEqual(consult.forward_args(disabled), [])
        for flags, message in (
            (["--mode", "first-time", "--consult-model", "expert"], "requires informed"),
            (["--consult-model", "expert", "--consult-endpoint", "https://example.com"], "loopback"),
            (["--consult-model", "baseline"], "distinct local advisor"),
        ):
            with self.subTest(flags=flags), self.assertRaisesRegex(ValueError, message):
                consult.config_from_args(parser.parse_args(flags))
        active = parser.parse_args(["--consult-model", "expert", "--consult-on-beat-start",
                                    "--consult-stall-decisions", "0", "--consult-budget", "1"])
        argv = consult.forward_args(active)
        self.assertEqual(consult.config_from_args(parser.parse_args(argv)),
                         consult.config_from_args(active))

    def test_missing_route_uses_one_measured_choice_once_per_scene(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            _, frame, policy = self.runtime_fixture(folder)
            memory = {}
            kwargs = dict(baseline={"status": "blocked", "reason_code": "missing_navigation_goal"},
                          out=folder, seconds_left=6, choices=lambda: [
                              dict(action="down", hold_frames=6, release_frames=2, dx=0, dy=9)])
            with patch.object(consult.campaign_model, "chat_json") as chat:
                action, evidence = consult.next_decision(policy, memory, [], frame, **kwargs)
                self.assertEqual((action["action"], evidence["trigger"]), ("down", "missing_route"))
                frame["state"]["y"] += 9
                self.assertEqual(consult.next_decision(policy, memory, [], frame, **kwargs), (None, None))
                chat.assert_not_called()

    def test_skips_boat_holds_explicit_routes_unsettled_and_first_time(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            run, last, policy = self.runtime_fixture(folder)
            with patch.object(consult.campaign_model, "chat_json") as chat:
                cases = [
                    (policy, last, {"skill": "jump from the ship rail"}, 10.0),
                    (policy, last, {"status": "reached"}, 10.0),
                    (policy | {"route": [{"kind": "transition"}]}, last, {"skill": "walk"}, 10.0),
                    (policy | {"mode": "first-time"}, last, {"skill": "walk"}, 10.0),
                    (policy, last | {"state": last["state"] | {"sub": 2}}, {"skill": "walk"}, 10.0),
                    (policy, last, {"skill": "walk"}, 1.4),
                ]
                for selected, frame, baseline, seconds in cases:
                    self.assertEqual(consult.next_decision(selected, {}, run["steps"], frame,
                                                           baseline=baseline, out=folder,
                                                           seconds_left=seconds), (None, None))
                chat.assert_not_called()

    def test_cli_preserves_an_existing_operator_packet(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            receipt = self.make_receipt(folder)
            args = [str(receipt), "--inbox", str(folder), "--trigger", "beat_start",
                    "--stake", "Reach Farore", "--question", "Which route?"]
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(main(args), 0)
                output = folder / "campaign-consult.md"
                first = output.read_bytes()
                with self.assertRaises(SystemExit) as raised:
                    main(args)
                self.assertEqual(raised.exception.code, 1)
                self.assertEqual(output.read_bytes(), first)


if __name__ == "__main__":
    unittest.main()
