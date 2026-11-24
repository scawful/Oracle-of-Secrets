"""Focused checks for the informed campaign controller motor."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
import campaign_motor as motor


class SimulatedRoom:
    def __init__(self, *, obstacle=lambda x, y: False, doorway=None):
        self.state = {"indoors": 1, "area": 0x22, "room": 0x104, "x": 24, "y": 40,
                      "module": 7, "sub": 0, "bright_q": 15, "msg_sub": 0}
        self.obstacle = obstacle
        self.doorway = doorway
        self.inputs = []
        self.fade_frames = 0

    def probe(self):
        return dict(self.state)

    def step(self, frames, action):
        self.inputs.append((frames, action))
        dx, dy = motor.DIRECTIONS.get(action, (0, 0))
        for _ in range(frames):
            if self.fade_frames:
                self.fade_frames -= 1
                if self.fade_frames == 0:
                    self.state["sub"] = 0
                continue
            x, y = self.state["x"] + dx, self.state["y"] + dy
            if self.obstacle(x, y):
                continue
            self.state.update(x=x, y=y)
            if self.doorway and self.doorway(x, y, action):
                self.state.update(room=0x105, x=12, y=52, sub=1)
                self.fade_frames = 8


def play(session, goal, budget=800):
    memory = {}
    results = []
    while True:
        before = session.probe()
        result = motor.choose_action(session, goal, memory, remaining_frames=budget)
        assert before == session.probe(), "Policy wrote the runtime"
        results.append(result)
        memory = json.loads(json.dumps(memory))
        if result["status"] != "running":
            return result, results
        hold, release = result["hold_frames"], result["release_frames"]
        assert 0 < hold and 0 <= release and hold + release <= budget
        session.step(hold, result["action"])
        session.step(release, "neutral")
        budget -= hold + release


class CampaignMotorTest(unittest.TestCase):
    def test_reaches_waypoint_and_confirms_movement(self):
        runtime = SimulatedRoom()
        final, history = play(runtime, {"kind": "waypoint", "x": 52, "y": 40})
        self.assertEqual(final["status"], "reached")
        self.assertTrue(any(event["evidence"]["previous"]
                            and event["evidence"]["previous"]["confirmed_advance"]
                            for event in history))

    def test_recovers_when_direct_path_hits_obstacle(self):
        runtime = SimulatedRoom(obstacle=lambda x, y: 36 <= x <= 44 and 30 <= y <= 50)
        final, history = play(runtime, {"kind": "waypoint", "x": 72, "y": 40})
        self.assertEqual(final["status"], "reached", history[-7:])
        self.assertTrue(any(event["evidence"]["previous"]
                            and event["evidence"]["previous"]["blocked"]
                            for event in history))
        self.assertTrue(any(button in ("up", "down") for _, button in runtime.inputs))

    def test_enters_door_and_waits_for_expected_room(self):
        runtime = SimulatedRoom(doorway=lambda x, y, action: x >= 56 and y == 40 and action == "right")
        goal = {"kind": "transition", "x": 50, "y": 40, "direction": "right",
                "scope": {"room": 0x104}, "destination": {"room": 0x105}}
        final, history = play(runtime, goal)
        self.assertEqual(final["status"], "reached")
        self.assertEqual(final["evidence"]["reason"], "settled_in_destination")
        self.assertEqual(final["evidence"]["observed"]["sub"], 0)
        self.assertIn("wait_for_gameplay", [event["evidence"]["reason"] for event in history])

    def test_refuses_destination_already_matched(self):
        runtime = SimulatedRoom()
        goal = {"kind": "transition", "x": 24, "y": 40, "direction": "right",
                "destination": {"room": 0x104}}
        final, _ = play(runtime, goal)
        self.assertEqual(final["status"], "blocked")
        self.assertEqual(final["evidence"]["reason"], "destination_matches_start")
        self.assertEqual(runtime.inputs, [])

    def test_different_door_destination_is_reported_as_unexpected_scene(self):
        runtime = SimulatedRoom(doorway=lambda x, y, action: x >= 56 and y == 40 and action == "right")
        goal = {"kind": "transition", "x": 50, "y": 40, "direction": "right",
                "scope": {"room": 0x104}, "destination": {"room": 0x106}}
        final, _ = play(runtime, goal)
        self.assertEqual(final["status"], "blocked")
        self.assertEqual(final["evidence"]["reason"], "unexpected_scene")
        self.assertEqual(final["evidence"]["observed"]["room"], 0x105)

    def test_unreachable_goal_stops_within_frame_limit(self):
        runtime = SimulatedRoom(obstacle=lambda x, y: True)
        final, _ = play(runtime, {"kind": "waypoint", "x": 72, "y": 40}, budget=31)
        self.assertEqual(final["status"], "blocked")
        self.assertEqual(final["evidence"]["reason"], "movement_budget")
        self.assertLessEqual(sum(frames for frames, _ in runtime.inputs), 31)


if __name__ == "__main__":
    unittest.main()
