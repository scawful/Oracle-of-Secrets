import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts" / "QA"))

from campaign_intro import HARBOR_R7_SHA256
from campaign_origins import ENTRANCE, OWL_FLAGS, origins_approach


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


if __name__ == "__main__":
    unittest.main()
