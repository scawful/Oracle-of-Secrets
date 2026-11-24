import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts" / "QA"))

from campaign_intro import HARBOR_R7_SHA256
from campaign_maku import BRIEFING_SETTLE_FRAMES, HEALTH, MAKU, MAP_ICON, MAX_HEALTH, STORY, maku_briefing
from campaign_origins import MOON_PEARL, SHIELD, SWORD


class Runtime:
    rom_sha256 = HARBOR_R7_SHA256

    def __init__(self):
        self.data = {MOON_PEARL: 1, SWORD: 1, SHIELD: 1, MAKU: 1,
                     MAX_HEALTH: 24, HEALTH: 4, MAP_ICON: 1, STORY: 2}

    def u8(self, address):
        return self.data.get(address, 0)


class MakuBriefingTest(unittest.TestCase):
    def test_requires_settled_briefing_and_preserves_partial_text_pulse(self):
        runtime = Runtime()
        state = {"indoors": 0, "area": 0x80, "room": 0x180, "x": 113, "y": 216,
                 "module": 9, "sub": 0, "bright_q": 15, "msg_sub": 0, "game_state": 2,
                 "saved_world": 0}
        live = {"stage": 2, "health_before": 24}
        waiting = maku_briefing(runtime, state, live, 12)
        self.assertEqual(waiting["action"], "neutral")
        self.assertFalse(live.get("complete"))

        text = {**state, "module": 0x0E, "sub": 2, "msg_sub": 1}
        first = maku_briefing(runtime, text, live, 1)
        live = json.loads(json.dumps(live))
        rest = maku_briefing(runtime, text, live, 20)
        self.assertEqual((first["action"], first["hold_frames"]), ("a", 1))
        self.assertEqual((rest["action"], rest["hold_frames"]), ("a", 3))
        self.assertEqual(maku_briefing(runtime, state, live, BRIEFING_SETTLE_FRAMES)["action"], "neutral")
        self.assertIsNone(maku_briefing(runtime, state, live, 12))
        self.assertEqual((live["health_after"], live["max_health_after"]), (4, 24))
        self.assertTrue(live["complete"])


if __name__ == "__main__":
    unittest.main()
