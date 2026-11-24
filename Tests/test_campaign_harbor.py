import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts" / "QA"))

from campaign_harbor import harbor_passage
from campaign_intro import B72_SHA256, HARBOR_R7_SHA256


class HarborRuntime:
    def __init__(self, state, *, sha=B72_SHA256, follower=1, entrance=0, flags=None):
        self.state = state
        self.rom_sha256 = sha
        self.follower = follower
        self.entrance = entrance
        self.flags = flags or {}

    def probe(self):
        return self.state

    def u8(self, address):
        return self.flags.get(address, self.follower if address == 0x7EF3CC else 0)

    def u16(self, _address):
        return self.entrance


def pose(*, x=552, y=3227, indoors=0, room=0xFD, area=0x30, sub=0):
    return {"game_state": 0, "x": x, "y": y, "indoors": indoors, "area": area,
            "room": room, "module": 7 if indoors else 9, "sub": sub, "bright_q": 15,
            "msg_sub": 0}


class HarborPassageTest(unittest.TestCase):
    def test_activates_only_on_supported_rom_and_earned_landing_location(self):
        state = pose()
        for runtime, observed in ((HarborRuntime(state, sha="other"), state),
                                  (HarborRuntime(state, follower=0), state),
                                  (HarborRuntime(state), pose(x=696, y=3371))):
            memory = {}
            self.assertIsNone(harbor_passage(runtime, observed, memory, 12))
            self.assertFalse(memory)
        memory = {}
        decision = harbor_passage(HarborRuntime(state), state, memory, 12)
        self.assertEqual(decision["action"], "down")
        self.assertEqual(memory["stage"], 0)

    def test_split_pulse_resumes_same_input_after_json_checkpoint(self):
        state = pose(x=684, y=3456)
        runtime = HarborRuntime(state)
        memory = {"stage": 1}
        first = harbor_passage(runtime, state, memory, 5)
        restored = json.loads(json.dumps(memory))
        remaining = harbor_passage(runtime, state, restored, 10)
        self.assertEqual((first["action"], first["hold_frames"], first["release_frames"]),
                         ("down", 5, 0))
        self.assertEqual((remaining["action"], remaining["hold_frames"], remaining["release_frames"]),
                         ("down", 7, 0))
        self.assertEqual(restored["pulse"], 1)
        self.assertNotIn("elapsed", restored)
        self.assertEqual(harbor_passage(runtime, state, restored, 10)["action"], "right")

    def test_improved_hatch_requires_observed_correct_entrance(self):
        state = pose(x=5752, y=5512, indoors=1, room=0xAB)
        memory = {"stage": 1, "pulse": 4}
        runtime = HarborRuntime(state, sha=HARBOR_R7_SHA256)
        self.assertEqual(harbor_passage(runtime, state, memory, 20)["reason"],
                         "harbor_expected_entrance_missing")
        runtime.entrance = 8
        decision = harbor_passage(runtime, state, memory, 20)
        self.assertEqual((memory["stage"], decision["action"]), (2, "up"))

    def test_improved_exit_waits_for_measured_switch(self):
        state = pose(x=4731, y=7456, indoors=1, room=0xE9)
        memory = {"stage": 6, "pulse": 4}
        runtime = HarborRuntime(state, sha=HARBOR_R7_SHA256)
        self.assertEqual(harbor_passage(runtime, state, memory, 20)["reason"],
                         "harbor_expected_interaction_missing")
        runtime.flags[0x7EC172] = 1
        decision = harbor_passage(runtime, state, memory, 20)
        self.assertEqual((memory["stage"], decision["action"]), (7, "down"))

    def test_interruptions_stop_before_issuing_a_pulse(self):
        for module, reason in ((0x0E, "harbor_dialogue_interrupted"),
                               (0x12, "harbor_left_gameplay_or_scene_load")):
            state = dict(pose(x=684, y=3456), module=module)
            memory = {"stage": 1}
            self.assertEqual(harbor_passage(HarborRuntime(state), state, memory, 20),
                             {"status": "blocked", "reason": reason})
            self.assertEqual(memory, {"stage": 1})

    def test_requires_correct_settled_deck_and_stops_at_it(self):
        for state in (pose(), pose(x=696, y=3371, sub=2), pose(x=696, y=3371, area=0x32)):
            memory = {"stage": 4, "pulse": 8}
            decision = harbor_passage(HarborRuntime(state), state, memory, 100)
            self.assertEqual(decision["status"], "blocked")
            self.assertFalse(memory.get("complete"))
        state = pose(x=696, y=3371, room=0xE9)
        memory = {"stage": 4, "pulse": 8}
        self.assertIsNone(harbor_passage(HarborRuntime(state), state, memory, 100))
        self.assertTrue(memory["complete"])
        self.assertIsNone(harbor_passage(HarborRuntime(state), state, memory, 100))


if __name__ == "__main__":
    unittest.main()
