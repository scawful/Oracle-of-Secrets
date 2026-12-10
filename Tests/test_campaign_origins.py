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
import campaign_origins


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


class NoRoute:
    def seam_goal(self, state, destination):
        return None

    def waypoints(self, state, goal, max_nodes=0):
        return None


class GirlMakuPearlTest(unittest.TestCase):
    def setUp(self):
        self.saved = campaign_origins.GIRL_MAKU_PEARL_ROMS
        campaign_origins.GIRL_MAKU_PEARL_ROMS = frozenset((HARBOR_R7_SHA256,))

    def tearDown(self):
        campaign_origins.GIRL_MAKU_PEARL_ROMS = self.saved

    def test_only_opted_in_builds_after_the_owl_start(self):
        runtime = Runtime()
        pyramid = {"indoors": 0, "area": 0x40, "room": 0x20, "x": 744, "y": 536,
                   "module": 9, "sub": 0, "bright_q": 15, "msg_sub": 0, "game_state": 2}
        campaign_origins.GIRL_MAKU_PEARL_ROMS = frozenset()
        self.assertIsNone(campaign_origins.girl_maku_pearl(runtime, pyramid, {}, None, 60))
        campaign_origins.GIRL_MAKU_PEARL_ROMS = frozenset((HARBOR_R7_SHA256,))
        runtime.flags[OWL_FLAGS] = 0
        self.assertIsNone(campaign_origins.girl_maku_pearl(runtime, pyramid, {}, None, 60))
        runtime.flags[OWL_FLAGS] = 1
        live = {}
        self.assertIsNone(campaign_origins.girl_maku_pearl(runtime, pyramid, live, None, 0))
        self.assertEqual((live["stage"], live["cursor"]), (0, 1))

    def test_bush_probe_reports_a_stop_when_link_stays_north(self):
        runtime = Runtime()
        west_62 = {"indoors": 0, "area": 0x62, "room": 0, "x": 1052, "y": 2136,
                   "module": 9, "sub": 0, "bright_q": 15, "msg_sub": 0, "game_state": 2}
        probe = len(campaign_origins.BUSH_PROBE)
        live = {"stage": campaign_origins.BUSH_STAGE, "cursor": 1}
        first = campaign_origins.girl_maku_pearl(runtime, west_62, live, None, 60)
        self.assertEqual((first["action"], first["hold_frames"]), ("down", 40))
        self.assertEqual(live["cursor"], 2)
        live = {"stage": campaign_origins.BUSH_STAGE, "cursor": 1 + probe}
        self.assertEqual(campaign_origins.girl_maku_pearl(runtime, west_62, live, None, 60)["reason"],
                         "maku_pearl_bushes_block_62_west")
        live = {"stage": campaign_origins.BUSH_STAGE, "cursor": 1 + probe}
        self.assertEqual(campaign_origins.girl_maku_pearl(runtime, {**west_62, "y": 2176}, live, NoRoute(), 60)["reason"],
                         "maku_pearl_no_walk_to_5a_after_bushes")
        self.assertEqual(live["stage"], 5)

    def test_fresh_g_62_east_margin_uses_measured_pivots_and_settled_5a(self):
        from campaign_origins import fresh_g_bush_route
        state = {"indoors": 0, "area": 0x62, "room": 5, "module": 9, "sub": 0, "bright_q": 15,
                 "msg_sub": 0, "game_state": 2, "x": 1040, "y": 2106}
        live = {}
        # Native Fresh File G observations: frames 39335, 39485, 39726,
        # 39904, 40318, 40396, 40732 (scrolling), 40862 (settled).
        def walk(goal, _label):
            return {"status": "running", "waypoint": (goal["x"], goal["y"])}
        def emit(count):
            return [(p["action"], p["hold_frames"]) for p in
                    (fresh_g_bush_route(state, live, 600, walk) for _ in range(count))]
        self.assertEqual(sum(n for _, n in emit(10)), 150)
        state.update(x=1056, y=2233)
        self.assertEqual(emit(5), [("down",48),("right",71),("down",56),("right",56),("up",10)])
        state.update(x=1168, y=2314)
        self.assertEqual(emit(4), [("left",11),("down",47),("right",64),("up",56)])
        state.update(x=1248, y=2312)
        self.assertEqual(fresh_g_bush_route(state, live, 30, walk)["waypoint"], (1242, 2312))
        state.update(x=1242, y=2312)
        self.assertEqual(emit(2), [("right",16), ("up",62)])
        state.update(x=1264, y=2264)
        self.assertEqual(emit(2), [("left",16), ("up",240)])
        state.update(area=0x5A, sub=22, x=1240, y=2032)
        self.assertEqual(emit(1), [("neutral",210)])
        state.update(sub=0, y=2016)
        self.assertEqual(fresh_g_bush_route(state, live, 60, walk)["status"], "reached")
        state.update(area=0x58)
        self.assertEqual(fresh_g_bush_route(state, live, 60, walk)["status"], "blocked")
        self.assertIsNone(fresh_g_bush_route({**state, "area": 0x62, "x": 1400}, {}, 60, walk))

    def test_fresh_g_director_takes_measured_control_before_atlas_false_stop(self):
        runtime = Runtime()
        runtime.rom_sha256 = campaign_origins.FRESH_G_PEARL_SHA
        campaign_origins.GIRL_MAKU_PEARL_ROMS = {runtime.rom_sha256}
        state = {"indoors": 0, "area": 0x62, "room": 5, "module": 9, "sub": 0, "bright_q": 15,
                 "msg_sub": 0, "game_state": 2, "x": 1056, "y": 2233}
        live = {"stage": 5, "bush_passed": True}
        move = campaign_origins.girl_maku_pearl(runtime, state, live, NoRoute(), 12)
        self.assertEqual((move["action"], move["hold_frames"]), ("down", 12))
        self.assertEqual(live["east_margin"]["elapsed"], 12)
        # Unknown coordinates keep the conservative blocked result.
        state.update(x=1490, y=2200)
        live = {"stage": 5, "bush_passed": True}
        result = campaign_origins.girl_maku_pearl(runtime, state, live, NoRoute(), 12)
        self.assertEqual(result["reason"], "maku_pearl_no_walk_to_5a_after_bushes")

    def test_chest_needs_the_pearl_and_a_settled_message(self):
        runtime = Runtime()
        room = {"indoors": 1, "area": 0, "room": 0x14C, "x": 0x18E8, "y": 0x2968,
                "module": 7, "sub": 0, "bright_q": 15, "msg_sub": 0, "game_state": 2}
        live = {"stage": 7, "cursor": len(campaign_origins.CHEST_OPEN)}
        self.assertEqual(campaign_origins.girl_maku_pearl(runtime, room, live, None, 60)["reason"],
                         "maku_pearl_chest_did_not_award_pearl")
        runtime.flags[MOON_PEARL] = 1
        decision = campaign_origins.girl_maku_pearl(runtime, {**room, "bright_q": 0}, live, None, 60)
        self.assertEqual((decision["action"], live["stage"]), ("a", 7))


if __name__ == "__main__":
    unittest.main()
