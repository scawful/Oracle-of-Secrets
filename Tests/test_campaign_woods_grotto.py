"""Check the Minish route and exact Business Scrub interaction guards."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
import campaign_woods_grotto as grotto
from campaign_motor import validate_goal


class Runtime:
    rom_sha256 = grotto.HARBOR_MAKU_SHA256

    def __init__(self):
        self.values = {grotto.FORM: 5, grotto.SWORD: 1, grotto.SHIELD: 1}
        self.sprites = []

    def u8(self, address):
        return self.values.get(address, 0)

    def list_active_sprites(self):
        return self.sprites


def pose(area, x, y, **other):
    return {"area": area, "x": x, "y": y, "indoors": 0, "module": 9,
            "sub": 0, **other}


class WoodsGrottoTest(unittest.TestCase):
    def test_only_exact_road_context_and_form_begin_the_minish_trail(self):
        runtime = Runtime()
        state = pose(0x28, 480, 2712)
        memory = {}
        runtime.rom_sha256 = "0" * 64
        self.assertIsNone(grotto.approach(runtime, state, memory))
        runtime.rom_sha256 = grotto.HARBOR_MAKU_SHA256
        self.assertIsNone(grotto.approach(runtime, pose(0x29, 992, 2713), memory))
        runtime.values[grotto.FORM] = 0
        self.assertIsNone(grotto.approach(runtime, state, memory))
        runtime.values[grotto.FORM] = 5
        self.assertEqual(grotto.approach(runtime, state, memory)["control"]["action"], "left")
        memory = json.loads(json.dumps(memory))
        portal = grotto.approach(runtime, pose(0x28, 208, 2584), memory)["goal"]
        validate_goal(portal)
        self.assertEqual((portal["x"], portal["y"]), (296, 2624))
        contact = pose(0x28, 296, 2624)
        for _ in range(3):
            self.assertEqual(grotto.approach(runtime, contact, memory)["control"]["action"], "right")
        self.assertEqual(grotto.approach(runtime, contact, memory),
                         {"blocked": "north_woods_portal_did_not_restore_form"})
        runtime.values[grotto.FORM] = 0
        self.assertEqual(grotto.approach(runtime, contact, memory)["control"]["action"], "down")

    def test_bush_cut_follows_a_measured_stall_and_face(self):
        runtime = Runtime()
        runtime.values[grotto.FORM] = 0
        memory = {grotto.MEMORY: {"area": 0x10, "south": 1}}
        state = pose(0x10, 368, 1384)
        runtime.values[grotto.FACING] = 6
        for _ in range(3):
            self.assertEqual(grotto.approach(runtime, state, memory)["control"]["action"], "up")
        runtime.values[grotto.FACING] = 0
        for expected in ("up", "up", "b"):
            self.assertEqual(grotto.approach(runtime, state, memory)["control"]["action"], expected)

    def test_scrub_wait_and_interaction_require_live_slot_and_state(self):
        runtime = Runtime()
        runtime.values[grotto.FORM] = 0
        memory = {grotto.MEMORY: {"area": 0x10, "south": len(grotto._SOUTH_TRAIL)}}
        state = pose(0x10, 396, 1366)
        runtime.sprites = [dict(type=0x14, subtype=1, x=400, y=1280, slot=6, state=9)]
        self.assertEqual(grotto.approach(runtime, state, memory), {"blocked": "grotto_scrub_not_observed"})
        runtime.sprites[0]["subtype"] = 0
        self.assertEqual(grotto.approach(runtime, state, memory)["control"]["action"], "neutral")
        runtime.values[grotto.SPRITE_ACTION + 6] = 5
        talk = grotto.approach(runtime, pose(0x10, 396, 1288), memory)["control"]
        self.assertEqual(talk["action"], "a")
        runtime.sprites[0]["state"] = 6
        self.assertEqual(grotto.approach(runtime, pose(0x10, 396, 1288), memory)["control"]["action"], "neutral")
        runtime.sprites.clear()
        self.assertEqual(grotto.approach(runtime, pose(0x10, 396, 1288), memory)["control"]["action"], "up")
