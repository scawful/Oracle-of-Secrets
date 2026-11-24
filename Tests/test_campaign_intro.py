"""Check the bounded continuous controls for Oracle's village-hole passage."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
import campaign_intro as intro


class RuntimeProbe:
    def __init__(self, rom=intro.B68_SHA256):
        self.rom_sha256 = rom
        self.state = {"game_state": 0, "indoors": 0, "area": 0x23, "room": 0x104,
                      "module": 9, "sub": 0, "bright_q": 15, "msg_sub": 0,
                      "x": 2416, "y": 2783}
        self.follower = 1

    def probe(self):
        return dict(self.state)

    def u8(self, address):
        if address != intro.SRAM_FOLLOWER_ID:
            raise AssertionError(address)
        return self.follower


class VillagePassageTest(unittest.TestCase):
    def test_native_drop_uses_a_continuous_burst_and_caps_continuation(self):
        runtime = RuntimeProbe()
        memory = {}
        for limit, amount in ((125, 125), (1000, 203), (1000, 32)):
            chosen = intro.village_passage(runtime, remaining_frames=limit, memory=memory)
            self.assertEqual((chosen["action"], chosen["hold_frames"], chosen["release_frames"]),
                             ("down", amount, 0))
            memory = json.loads(json.dumps(memory))
            runtime.state["y"] += 8
        self.assertEqual(intro.village_passage(runtime, remaining_frames=500, memory=memory),
                         {"status": "blocked", "reason": "village_drop_did_not_settle"})

    def test_unsupported_rom_or_unrelated_position_cannot_trigger_the_drop(self):
        unknown = RuntimeProbe("other-rom")
        self.assertIsNone(intro.village_passage(unknown, remaining_frames=500))
        known = RuntimeProbe(intro.B72_SHA256)
        known.state["x"] += 16
        self.assertIsNone(intro.village_passage(known, remaining_frames=500))
        known.state["x"] -= 16
        known.follower = 0
        self.assertIsNone(intro.village_passage(known, remaining_frames=500))

    def test_drop_accepts_confirmed_room_and_switches_to_cave_route(self):
        runtime = RuntimeProbe()
        memory = {"drop_frames": 328}
        runtime.state.update(indoors=1, area=0, room=0xFE, module=7, x=7552, y=8060)
        chosen = intro.village_passage(runtime, remaining_frames=500, memory=memory)
        self.assertEqual(chosen["action"], "right")
        self.assertEqual(chosen["evidence"]["waypoint"], [7584, 8060])
        self.assertNotIn("drop_frames", memory)

    def test_cave_exit_keeps_down_then_waits_for_normal_exterior_control(self):
        runtime = RuntimeProbe()
        runtime.state.update(indoors=1, area=0, room=0xFE, module=7, x=7420, y=7908)
        memory = {"cave_waypoint": 4}
        for cap, amount in ((50, 50), (500, 190)):
            chosen = intro.village_passage(runtime, remaining_frames=cap, memory=memory)
            self.assertEqual((chosen["action"], chosen["hold_frames"], chosen["release_frames"]),
                             ("down", amount, 0))
        runtime.state.update(indoors=0, area=0x23, module=8, sub=2)
        chosen = intro.village_passage(runtime, remaining_frames=500, memory=memory)
        self.assertEqual(chosen["action"], "neutral")
        runtime.state.update(module=9, sub=0, bright_q=15)
        self.assertIsNone(intro.village_passage(runtime, remaining_frames=500, memory=memory))
        self.assertTrue(memory["complete"])


if __name__ == "__main__":
    unittest.main()
