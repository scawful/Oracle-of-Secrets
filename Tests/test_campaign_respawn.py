"""Scoped admission and controller budgets for the recorded house continue."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
from campaign_intro import HARBOR_MAKU_SHA256
from campaign_motor import snapshot
from campaign_respawn import MESSAGE_BUFFER_OFFSET, house_respawn_exit, inactive_gameplay_text
from lakesnes_gauntlet import WRAM_TEXT_SUB


class Fixture:
    rom_sha256 = HARBOR_MAKU_SHA256

    def __init__(self):
        self.state = {
            "module": 7, "sub": 0, "bright_q": 15, "indoors": 1, "area": 0x2A, "room": 0x104,
            "x": 2424, "y": 8640, "game_state": 2, "saved_world": 0, "msg_sub": 1, "message": 3,
        }
        self.text_bytes = {WRAM_TEXT_SUB: 3, MESSAGE_BUFFER_OFFSET: 0x3A}

    def u8(self, address):
        return self.text_bytes[address]

    def probe(self):
        return self.state


class CampaignRespawnTest(unittest.TestCase):
    def test_stale_continue_byte_is_only_ignored_in_qualified_play(self):
        runtime = Fixture()
        self.assertTrue(inactive_gameplay_text(runtime, runtime.state))
        self.assertEqual(snapshot(runtime)["msg_sub"], 0)
        self.assertEqual(runtime.state["msg_sub"], 1)
        good = runtime.state.copy()
        runtime.state = {**good, "module": 9, "indoors": 0, "area": 0x23, "message": 0x19}
        self.assertEqual(snapshot(runtime)["msg_sub"], 0)
        self.assertEqual(runtime.state["msg_sub"], 1)
        for fields in ({"module": 0x0E, "sub": 2, "message": 0x19}, {"module": 0x12},
                       {"sub": 2}, {"game_state": 0}, {"saved_world": 0x40}):
            with self.subTest(fields=fields):
                runtime.state = {**good, **fields}
                self.assertFalse(inactive_gameplay_text(runtime, runtime.state))
                self.assertEqual(snapshot(runtime)["msg_sub"], 1)
        runtime.state = good
        runtime.text_bytes[MESSAGE_BUFFER_OFFSET] = 2
        self.assertEqual(snapshot(runtime)["msg_sub"], 1)
        runtime.text_bytes[MESSAGE_BUFFER_OFFSET] = 0x3A
        runtime.rom_sha256 = "other"
        self.assertEqual(snapshot(runtime)["msg_sub"], 1)

    def test_recipe_enters_at_the_south_door_and_carries_to_the_porch(self):
        runtime = Fixture()
        memory = {}
        state = runtime.state
        self.assertIsNone(house_respawn_exit(runtime, {**state, "x": 2300}, memory, 20))
        pick = house_respawn_exit(runtime, state, memory, 20)
        self.assertEqual((pick["action"], pick["hold_frames"], pick["release_frames"]), ("down", 12, 8))
        fade = {**state, "module": 0x0F, "sub": 1}
        self.assertEqual(house_respawn_exit(runtime, fade, memory, 20)["action"], "neutral")
        outside = {**state, "module": 9, "indoors": 0, "area": 0x33, "x": 1976, "y": 3467}
        porch = house_respawn_exit(runtime, outside, memory, 8)
        self.assertEqual((porch["action"], porch["hold_frames"], porch["release_frames"]), ("down", 8, 0))
        self.assertEqual(memory["porch_frames"], 8)
        self.assertIsNone(house_respawn_exit(runtime, {**outside, "y": 3609}, memory, 20))
        self.assertFalse(memory)

    def test_route_refuses_to_push_again_after_the_contact_budget(self):
        runtime = Fixture()
        memory = {"door_frames": 48}
        pick = house_respawn_exit(runtime, runtime.state, memory, 100)
        self.assertEqual(pick["reason"], "house_respawn_south_door_did_not_open")


if __name__ == "__main__":
    unittest.main()
