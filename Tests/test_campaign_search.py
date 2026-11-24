import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts" / "QA"))

from campaign_search import plan, probe_directions


class Maze:
    rom_bytes = b"ROM"
    rom_sha256 = "fixture"

    def __init__(self, *_args, lakesnes_dir=None):
        self.x = self.y = 64
        self.module = 9
        self.frames_run = 0
        self.directory = lakesnes_dir

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        pass

    def probe(self):
        return {"indoors": 0, "area": 1, "room": 0, "x": self.x, "y": self.y,
                "module": self.module, "sub": 0, "bright_q": 15, "msg_sub": 0}

    def save_state(self):
        return bytes((self.x, self.y, self.module))

    def load_state(self, state):
        self.x, self.y, self.module = state

    def step(self, frames, button=""):
        self.frames_run += frames
        for _ in range(frames):
            if button == "UP":
                self.y = max(40, self.y - 1)
            elif button == "DOWN":
                self.module = 0x0E
            elif button == "RIGHT" and (self.y <= 40 or self.x > 80):
                self.x += 1


class Crossing(Maze):
    def probe(self):
        observed = super().probe()
        if self.x >= 80:
            observed["area"] = 2
        if self.y <= 40:
            observed["area"] = 3
        return observed

    def step(self, frames, button=""):
        if button == "RIGHT":
            self.x += frames
            self.frames_run += frames
        else:
            super().step(frames, button)


class FadingCrossing(Crossing):
    def step(self, frames, button=""):
        self.frames_run += frames
        for _ in range(frames):
            if self.module == 0x0F:
                self.x += 1
                if self.x >= 124:
                    self.module = 9
            elif button == "RIGHT" and self.x < 124:
                self.x += 1
                if self.x == 80:
                    self.module = 0x0F


class CampaignSearchTest(unittest.TestCase):
    def test_direction_probes_require_stationary_idle_and_safe_observed_motion(self):
        import time

        class Fork(Crossing):
            def u8(self, address):
                return 2 if self.x > 64 else 4  # Moving right costs health.

            def u16(self, address):
                return 0

        live = Fork()
        with patch("campaign_search.LakeSnesRuntime", side_effect=Fork):
            choices = probe_directions(live, {"x": 64, "y": 32}, capacity=14, deadline=time.monotonic() + 2)
        self.assertEqual(choices, [{"action": "up", "hold_frames": 12, "release_frames": 2,
                                    "dx": 0, "dy": -12, "distance_gain": 12}])
        self.assertEqual(live.frames_run, 0)
        self.assertEqual((live.x, live.y), (64, 64))
        class Sliding(Fork):
            def step(self, frames, button=""):
                self.x -= frames

        with patch("campaign_search.LakeSnesRuntime", side_effect=Sliding):
            self.assertEqual(probe_directions(live, None, capacity=14, deadline=time.monotonic() + 2), [])

    @patch("campaign_search.LakeSnesRuntime", side_effect=Maze)
    def test_detour_replays_with_no_live_frames_or_restore(self, factory):
        live = Maze()
        lakesnes_dir = Path("/example/private-lakesnes")
        with patch.object(live, "load_state", side_effect=AssertionError("live rewind")):
            result = plan(live, {"kind": "waypoint", "x": 104, "y": 40, "tolerance": 1},
                          lakesnes_dir=lakesnes_dir)
        factory.assert_called_once_with(live.rom_bytes, lakesnes_dir=lakesnes_dir)
        self.assertEqual(live.frames_run, 0)
        self.assertEqual(live.probe()["x"], 64)
        self.assertEqual(result["status"], "reached")
        self.assertEqual([step["action"] for step in result["inputs"]], ["up", "right"])
        for step in result["inputs"]:
            live.step(step["hold_frames"], step["action"].upper())
            live.step(step["release_frames"])
            self.assertEqual(live.probe(), step["expected"])

    def test_reuses_only_valid_hold_prefixes_without_changing_logical_budget(self):
        private = Maze()
        with patch("campaign_search.LakeSnesRuntime", return_value=private):
            info = plan(Maze(), {"kind": "waypoint", "x": 110, "y": 40},
                        max_branches=8, max_checkpoint_bytes=24)["evidence"]
        self.assertEqual(info["branches"], 8)
        self.assertEqual(info["reused_prefix_frames"], 3 * 24)
        self.assertEqual(private.frames_run + info["reused_prefix_frames"], info["frames"])
        self.assertLessEqual(info["peak_checkpoint_bytes"], 24)

    @patch("campaign_search.LakeSnesRuntime", side_effect=Maze)
    def test_exhausted_budget_does_not_return_partial_unmeasured_input(self, _factory):
        result = plan(Maze(), {"kind": "waypoint", "x": 112, "y": 64},
                      max_branches=4, max_frames=23, max_checkpoint_bytes=3)
        self.assertEqual(result["status"], "exhausted")
        self.assertFalse(result["inputs"])
        self.assertEqual(result["evidence"]["reason"], "frame_budget")
        self.assertLessEqual(result["evidence"]["frames"], 23)
        self.assertLessEqual(result["evidence"]["peak_checkpoint_bytes"], 3)

    @patch("campaign_search.LakeSnesRuntime", side_effect=Crossing)
    def test_transition_accepts_only_the_requested_settled_area(self, _factory):
        goal = {"kind": "transition", "x": 80, "y": 64, "direction": "right",
                "scope": {"indoors": 0, "area": 1}, "destination": {"indoors": 0, "area": 2}}
        result = plan(Crossing(), goal)
        self.assertEqual(result["status"], "reached")
        self.assertEqual(result["inputs"][0]["action"], "right")
        self.assertEqual(result["inputs"][0]["expected"]["area"], 2)
        self.assertGreater(result["evidence"]["branches"], 1)

    @patch("campaign_search.LakeSnesRuntime", side_effect=FadingCrossing)
    def test_transition_settles_through_fade_with_bounded_neutral_release(self, _factory):
        live = FadingCrossing()
        goal = {"kind": "transition", "x": 80, "y": 64, "direction": "right",
                "scope": {"indoors": 0, "area": 1}, "destination": {"indoors": 0, "area": 2}}
        result = plan(live, goal)
        self.assertEqual(result["status"], "reached")
        step, = result["inputs"]
        self.assertEqual(step["release_frames"], 36)
        live.step(step["hold_frames"], step["action"].upper())
        live.step(step["release_frames"])
        self.assertEqual(live.probe(), step["expected"])

    @patch("campaign_search.LakeSnesRuntime", side_effect=FadingCrossing)
    def test_wrong_area_after_fade_and_waypoint_crossing_are_discarded(self, _factory):
        live = FadingCrossing()
        for goal in (
            {"kind": "transition", "x": 80, "y": 64, "direction": "right",
             "scope": {"indoors": 0, "area": 1}, "destination": {"indoors": 0, "area": 3}},
            {"kind": "waypoint", "x": 124, "y": 64},
        ):
            with self.subTest(goal=goal):
                result = plan(live, goal)
                self.assertEqual(result["status"], "exhausted")
                self.assertFalse(result["inputs"])

    @patch("campaign_search.LakeSnesRuntime", side_effect=Maze)
    def test_dialogue_branch_is_discarded_even_if_held_toward_goal(self, _factory):
        result = plan(Maze(), {"kind": "waypoint", "x": 64, "y": 106},
                      max_branches=8)
        self.assertEqual(result["status"], "exhausted")
        self.assertFalse(result["inputs"])


if __name__ == "__main__":
    unittest.main()
