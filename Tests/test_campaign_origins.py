import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts" / "QA"))

from campaign_intro import HARBOR_R7_SHA256
from campaign_origins import (
    ENTRANCE, FORM, MINISH, MOON_PEARL, OWL_FLAGS, SAVED_WORLD, SHIELD, SWORD,
    origins_approach, origins_exit, origins_forest, origins_forest_owl, origins_pearl,
    origins_sword_return,
)


class Runtime:
    rom_sha256 = HARBOR_R7_SHA256

    def __init__(self):
        self.flags = {OWL_FLAGS: 1}

    def u8(self, address):
        return self.flags.get(address, 0)

    def u16(self, address):
        return self.flags.get(address, 0)


class OriginsApproachTest(unittest.TestCase):
    def test_resume_door_input_and_require_verified_entry(self):
        runtime = Runtime()
        pier = {"indoors": 0, "area": 0x40, "room": 0x20, "x": 197, "y": 248,
                "module": 9, "sub": 0, "bright_q": 15, "msg_sub": 0}
        live = {"stage": 3}
        first = origins_approach(runtime, pier, live, None, 19)
        self.assertEqual((first["action"], first["hold_frames"], first["release_frames"]),
                         ("up", 19, 0))

        live = json.loads(json.dumps(live))
        rest = origins_approach(runtime, pier, live, None, 100)
        self.assertEqual((rest["action"], rest["hold_frames"]), ("up", 36))
        arrival = {**pier, "indoors": 1, "module": 7, "room": 5, "x": 2936, "y": 472}
        neutral = origins_approach(runtime, arrival, live, None, 300)
        self.assertEqual((neutral["action"], neutral["hold_frames"]), ("neutral", 256))
        self.assertEqual(origins_approach(runtime, arrival, live, None, 300)["reason"],
                         "origins_expected_shrine_entrance_missing")
        runtime.flags[ENTRANCE] = 0x76
        self.assertIsNone(origins_approach(runtime, arrival, live, None, 300))
        self.assertTrue(live["complete"])


    def test_pearl_path_checks_minish_passage_and_settled_reward(self):
        runtime = Runtime()
        runtime.flags[ENTRANCE] = 0x76
        runtime.flags[FORM] = MINISH
        west = {"indoors": 1, "area": 0, "room": 0x005, "x": 2769, "y": 120,
                "module": 7, "sub": 0, "bright_q": 15, "msg_sub": 0, "game_state": 2}
        memory = {"stage": 1, "cursor": 5}
        decision = origins_pearl(runtime, west, memory, 20)
        self.assertEqual(decision["reason"], "origins_minish_passage_incomplete")

        memory = {"stage": 6}
        chest = {**west, "x": 2680, "y": 136}
        self.assertEqual(origins_pearl(runtime, chest, memory, 20)["reason"],
                         "origins_chest_did_not_award_pearl")
        runtime.flags[MOON_PEARL] = 1
        text = {**chest, "module": 0x0E, "msg_sub": 1}
        decision = origins_pearl(runtime, text, memory, 20)
        self.assertEqual((decision["action"], decision["hold_frames"]), ("a", 4))
        self.assertFalse(memory.get("complete"))
        self.assertIsNone(origins_pearl(runtime, chest, memory, 20))
        self.assertTrue(memory["complete"])


    def test_exit_requires_pearl_and_observed_exterior_landing(self):
        runtime = Runtime()
        runtime.flags[ENTRANCE] = 0x76
        chest = {"indoors": 1, "area": 0, "room": 5, "x": 2680, "y": 136,
                 "module": 7, "sub": 0, "bright_q": 15, "msg_sub": 0, "game_state": 2}
        self.assertIsNone(origins_exit(runtime, chest, {}, 240))
        runtime.flags[MOON_PEARL] = 1
        live = {"stage": 3, "cursor": 2}
        self.assertEqual(origins_exit(runtime, chest, live, 240)["reason"],
                         "origins_expected_shrine_exit_missing")
        exterior = {**chest, "indoors": 0, "area": 0x40, "x": 200, "y": 235, "module": 9}
        self.assertIsNone(origins_exit(runtime, exterior, live, 240))
        self.assertTrue(live["complete"])


    def test_forest_requires_pearl_and_settled_forest_surface(self):
        runtime = Runtime()
        surface = {"indoors": 0, "area": 0x58, "room": 5, "x": 846, "y": 1544,
                   "module": 9, "sub": 0, "bright_q": 15, "msg_sub": 0, "game_state": 2}
        self.assertIsNone(origins_forest(runtime, surface, {}, None, 27))
        runtime.flags[MOON_PEARL] = 1
        live = {"stage": 7, "cursor": 4}
        loading = {**surface, "sub": 6}
        self.assertEqual(origins_forest(runtime, loading, live, None, 27)["reason"],
                         "origins_expected_forest_arrival_missing")
        self.assertIsNone(origins_forest(runtime, surface, live, None, 27))
        self.assertTrue(live["complete"])


    def test_second_owl_requires_bit_one_and_settled_area(self):
        runtime = Runtime()
        runtime.flags[MOON_PEARL] = 1
        state = {"indoors": 0, "area": 0x50, "room": 5, "x": 244, "y": 1351,
                 "module": 9, "sub": 0, "bright_q": 15, "msg_sub": 0, "game_state": 2}
        live = {"stage": 5, "path": []}
        waiting = origins_forest_owl(runtime, state, live, None, 12)
        self.assertEqual(waiting["action"], "neutral")
        self.assertFalse(live.get("complete"))
        runtime.flags[OWL_FLAGS] = 3
        self.assertIsNone(origins_forest_owl(runtime, state, live, None, 12))
        self.assertTrue(live["complete"])


    def test_sword_return_requires_both_items_and_light_world(self):
        runtime = Runtime()
        runtime.flags.update({MOON_PEARL: 1, OWL_FLAGS: 3, SWORD: 1, SAVED_WORLD: 0x40})
        state = {"indoors": 0, "area": 0x2A, "room": 0x150, "x": 1328, "y": 2755,
                 "module": 9, "sub": 0, "bright_q": 15, "msg_sub": 0, "game_state": 2}
        live = {"stage": 2, "cursor": 1}
        self.assertEqual(origins_sword_return(runtime, state, live, None, 16)["reason"],
                         "origins_sword_pickup_or_shield_missing")
        runtime.flags[SHIELD] = 1
        self.assertEqual(origins_sword_return(runtime, state, live, None, 16)["action"], "neutral")
        runtime.flags[SAVED_WORLD] = 0
        self.assertIsNone(origins_sword_return(runtime, state, live, None, 16))
        self.assertTrue(live["complete"])


if __name__ == "__main__":
    unittest.main()
