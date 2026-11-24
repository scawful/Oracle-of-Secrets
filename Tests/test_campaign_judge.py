"""Evidence boundaries for the local two-frame review."""
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts" / "QA"))
import campaign_judge as judge
import campaign_report
from campaign_screen import read_screen_text


class CampaignJudgeTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "run.json"
        self.answer = {"judgment": "visible_feedback", "observation": "A second color appears.",
                       "next_check": "Press A again.", "evidence": ["before", "after", "inputs"],
                       "movement_claim": "not_claimed", "scene_claim": "not_claimed"}
        snapshots = []
        for frame in (0, 12):
            png = f"{frame}.png"
            Image.new("RGB", (256, 224), (frame, 0, 0)).save(self.root / png)
            state = dict.fromkeys(campaign_report.STATE_FIELDS, 0)
            state.update(module=1, x=frame)
            snapshots.append({"image": png, "frame": frame, "state": state})
        self.run = {
            "schema": campaign_report.SCHEMA, "status": "complete", "mode": "model_control",
            "rom": {"source": "private.sfc", "sha256": "9" * 64, "bytes": 64},
            "start": {"kind": "cold_boot_blank_sram", "warmup_frames": 0}, "limits": {},
            "frames_run": 12, "decision_count": 1, "initial": snapshots[0],
            "steps": [{"step": 1, "action": "a", "cue": "private player guess",
                       "expectation": "secret prediction", "before": snapshots[0], "after": snapshots[1],
                       "input": {"button": "a", "hold_frames": 4, "release_frames": 8}}],
        }
        self.path.write_text(json.dumps(self.run))
        self.options = dict(first=1, last=None, question=judge.QUESTION, perception="vision",
                            endpoint="http://127.0.0.1", model="local", timeout=1, base=self.root)

    def test_model_receives_only_images_and_inputs(self):
        with patch.object(judge.campaign_model, "chat_json", return_value=self.answer) as chat:
            markdown = judge.review(self.path, **self.options)
        prompt = json.dumps(chat.call_args.args[0])
        self.assertEqual(prompt.count("data:image/png;base64,"), 2)
        self.assertNotIn("private player guess", prompt)
        self.assertNotIn("game_state", prompt)
        self.assertNotIn("private.sfc", prompt)
        self.assertIn("[Frame 12](12.png)", markdown)
        self.assertIn("12 emulated frames", markdown)
        self.assertIn("XYZ (0, 0, 0) → (12, 0, 0)", markdown)

    def test_refuses_invented_citations_and_friction_without_keyframes(self):
        for refs in (["a new source"], [], ["after", "after"], ["inputs"]):
            with self.subTest(refs=refs), patch.object(judge.campaign_model, "chat_json",
                    return_value={**self.answer, "evidence": refs, "judgment": "possible_friction"}):
                with self.assertRaisesRegex(ValueError, "references"):
                    judge.review(self.path, **self.options)

    def test_ocr_review_only_discloses_visible_words(self):
        with patch.object(judge, "read_screen_text", side_effect=["", "PLAYER SELECT"]), \
             patch.object(judge.campaign_model, "chat_json", return_value=self.answer) as chat:
            judge.review(self.path, **{**self.options, "perception": "ocr"})
        prompt = json.dumps(chat.call_args.args[0])
        self.assertIn("no legible text", prompt)
        self.assertIn("PLAYER SELECT", prompt)
        self.assertNotIn("image_url", prompt)

    def test_incomplete_actions_and_broken_images_skip_inference(self):
        with self.assertRaises(ValueError):
            judge.select_steps({"steps": [{"after": None}]}, 1, None)
        with self.assertRaises(ValueError):
            judge.select_steps({"steps": self.run["steps"] * 9}, 1, 9)
        (self.root / "12.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        with patch.object(judge.campaign_model, "chat_json") as chat:
            with self.assertRaises(OSError):
                judge.review(self.path, **self.options)
            chat.assert_not_called()

    def test_report_discloses_calibration_and_rejects_other_models(self):
        receipt = self.root / "calibration.json"
        reply = {"arrived": ["A", "C", "D"]}
        result = {"schema": "oracle.campaign-calibration.v1", "model": "local", "reply": reply,
                  "checks": judge.score_ride_review(reply), "passed": 1, "total": 9, "status": "review_needed"}
        receipt.write_text(json.dumps(result))
        self.assertIn("1/9 blind ride checks passed", judge.calibration_note(receipt, "local", self.root))
        with self.assertRaisesRegex(ValueError, "selected local model"):
            judge.calibration_note(receipt, "another model", self.root)
        receipt.write_text(json.dumps({**result, "passed": 2}))
        with self.assertRaisesRegex(ValueError, "totals"):
            judge.calibration_note(receipt, "local", self.root)

    def test_opt_in_reasoning_json_retains_schema_and_citation_validation(self):
        valid = {**self.options, "allow_reasoning_json": True}
        with patch.object(judge.campaign_model, "chat_json", return_value=self.answer) as chat:
            markdown = judge.review(self.path, **valid)
        self.assertTrue(chat.call_args.kwargs["allow_reasoning_json"])
        self.assertEqual(chat.call_args.kwargs["schema"]["additionalProperties"], False)
        self.assertIn("Exact JSON reasoning-field fallback enabled", markdown)
        with patch.object(judge.campaign_model, "chat_json",
                          return_value={**self.answer, "evidence": ["unavailable frame"]}):
            with self.assertRaisesRegex(ValueError, "references"):
                judge.review(self.path, **valid)

    def test_campaign_uses_measured_progress_stall_and_health_without_leaking_probe(self):
        samples = []
        for index in range(8):
            img = f"campaign-{index}.png"
            Image.new("RGB", (256, 224), (index, 0, 0)).save(self.root / img)
            state = dict.fromkeys(campaign_report.STATE_FIELDS, 0)
            state.update(module=1 if index == 0 else 9, x=1 if index >= 6 else 0)
            record = {"schema": judge.campaign_progression.OBSERVER_SCHEMA,
                      "health": 16 if index == 7 else 24, "max_health": 24,
                      "breach_event": 0, "finale_fight": 0, "flags": {}, "inventory": {}}
            samples.append({"state": state, "image": img, "frame": 12 * index, "observer": record})
        run = {**self.run, "initial": samples[0], "frames_run": 84, "decision_count": 7, "steps": []}
        for index, (before, after) in enumerate(zip(samples, samples[1:]), 1):
            run["steps"].append({
                "step": index, "action": "right", "before": before, "after": after,
                "expectation": "secret prediction", "cue": "hidden cue",
                "input": {"button": "right", "hold_frames": 4, "release_frames": 8},
            })
        self.path.write_text(json.dumps(run))
        extra = {name: self.options[name] for name in ("perception", "endpoint", "model", "timeout", "base")}
        with patch.object(judge.campaign_model, "chat_json", return_value=self.answer) as chat:
            result = judge.review_campaign([self.path], **extra)
        self.assertEqual(chat.call_count, 3)
        self.assertIn("Progress · steps 1–1", result)
        self.assertIn("Stall · steps 2–5", result)
        self.assertIn("Health · steps 6–7", result)
        self.assertIn("Observer HP fell by 8", result)
        for call in chat.call_args_list:
            request = json.dumps(call.args[0])
            self.assertNotIn("Observer HP", request)
            self.assertNotIn("crystals", request)
            self.assertNotIn("hidden cue", request)
            self.assertFalse(call.kwargs["allow_reasoning_json"])

        with patch.object(judge.campaign_model, "chat_json",
                          side_effect=judge.campaign_model.CampaignModelError("endpoint closed")):
            partial = judge.review_campaign([self.path], max_windows=1, **extra)
        self.assertIn("Selection evidence", partial)
        self.assertIn("endpoint closed", partial)
        self.assertNotIn("Model hypothesis", partial)

    def test_typed_position_and_scene_require_both_citations_and_agreement(self):
        before = {"state": {"module": 9, "sub": 0, "indoors": 0, "area": 0x33, "x": 10, "y": 10}}
        moved = {"state": {**before["state"], "x": 11}}
        traveled = {"state": {**before["state"], "area": 0x23, "x": 102}}
        both = {**self.answer, "movement_claim": "changed", "scene_claim": "unchanged"}
        self.assertEqual(judge.endpoint_checks(both, before, moved),
                         {"movement_claim": "verified", "scene_claim": "verified"})
        self.assertEqual(judge.endpoint_checks(both, before, before),
                         {"movement_claim": "contradicted", "scene_claim": "verified"})
        self.assertEqual(judge.endpoint_checks(both, before, traveled)["scene_claim"], "contradicted")
        self.assertIn("unverified", judge.endpoint_checks(both, before, traveled)["movement_claim"])
        self.assertEqual(judge.endpoint_checks({**both, "scene_claim": "changed"}, before, traveled)
                         ["scene_claim"], "verified")
        self.assertIn("requires both", judge.endpoint_checks({**both, "evidence": ["after"]}, before, moved)
                      ["movement_claim"])

    def test_contradictory_claim_appears_only_in_audit(self):
        run = self.run
        before, after = run["initial"], run["steps"][0]["after"]
        before["state"]["module"] = 9
        after["state"].update(module=9, x=0)
        self.path.write_text(json.dumps(run))
        answer = {**self.answer, "observation": "Link crossed the gap.",
                  "movement_claim": "changed", "scene_claim": "unchanged"}
        with patch.object(judge.campaign_model, "chat_json", return_value=answer):
            review = judge.review(self.path, **self.options)
        self.assertIn("Verified endpoint claims** · Settled scene unchanged.", review)
        self.assertIn("Sampled XY changed (contradicted)", review)
        self.assertIn("Model hypothesis for audit", review)
        self.assertIn("Link crossed the gap", review)

    def test_episode_summary_counts_locations_across_transition_frames(self):
        def capture(module, area):
            return {"state": {"module": module, "area": area, "sub": 0, "indoors": 0}}
        run = {"initial": capture(9, 0x33),
               "steps": [{"after": capture(6, 0)}, {"after": capture(9, 0x23)}]}
        for index, sample in enumerate([run["initial"], *(item["after"] for item in run["steps"])]):
            sample["frame"] = index * 10
        self.assertEqual(judge.campaign_progression.episode_metrics(run)["location_changes"], 1)

    def test_wrong_frame_dimensions_rejected_before_ocr(self):
        data = io.BytesIO()
        Image.new("RGB", (10, 10)).save(data, format="PNG")
        with self.assertRaisesRegex(ValueError, "native"):
            read_screen_text(data.getvalue(), timeout=1)


if __name__ == "__main__":
    unittest.main()
