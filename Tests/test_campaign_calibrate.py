"""Verify blind calibration scoring and receipt behavior."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts" / "QA"))
import campaign_calibrate as calibration


class CampaignCalibrationTests(unittest.TestCase):
    def test_reversed_order_and_equivalent_wording(self):
        reply = {
            "arrived": ["D", "A", "C"],
            "attention_episode": "B",
            "attention_event": "Link was ejected in the starting room",
            "attention_frame": 21,
            "completed_total_gap": 386,
            "completed_active_gap": 386,
            "faster_completed_rows": ["D", "A"],
            "equivalent_rows": ["A", "D"],
            "walking_comparison": (
                "Try a walk on foot between the same endpoints, using the same timing rules, "
                "and collect player feedback on the feel."
            ),
        }
        self.assertTrue(all(calibration.score(reply).values()))

    def test_walking_comparison_requires_matched_endpoints(self):
        actual = calibration.score({
            "walking_comparison": "Time a walk from room `$98` to the west stop in `$97`."
        })
        generic = calibration.score({
            "walking_comparison": "Compare walking with different endpoints.",
        })
        self.assertTrue(actual["matched_walking_endpoints"])
        self.assertFalse(actual["matched_timing_boundaries"])
        self.assertFalse(generic["matched_walking_endpoints"])

    def test_partial_reply_is_retained_and_scored(self):
        observation = b"Only the blind table belongs here."
        reply = {"arrived": ["A", "C", "D"], "completed_total_gap": "386",
                 "equivalent_rows": ["A", "A"], "walking_comparison": "Time a different walk."}
        with patch.object(calibration, "chat_json", return_value=reply) as chat:
            receipt = calibration.calibrate(observation, endpoint="local", model="m", timeout=3)
        self.assertIs(receipt["reply"], reply)
        self.assertEqual(receipt["status"], "review_needed")
        self.assertEqual(receipt["passed"], 1)
        self.assertEqual(chat.call_count, 1)
        self.assertEqual(chat.call_args.args[0][1]["content"], observation.decode())

    def test_endpoint_uncertainty_is_distinct_from_a_failed_review(self):
        with patch.object(calibration, "chat_json",
                          side_effect=calibration.CampaignModelError("model request timed out")):
            receipt = calibration.calibrate(b"data", endpoint="local", model="m", timeout=3)
        self.assertEqual(receipt["status"], "endpoint_error")
        self.assertEqual(receipt["error"], "model request timed out")
        self.assertIsNone(receipt["checks"])
        self.assertIsNone(receipt["reply"])


if __name__ == "__main__":
    unittest.main()
