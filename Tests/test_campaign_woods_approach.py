"""Check the measured first-visit route into Lost Woods."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Scripts/QA"))
from campaign_motor import validate_goal
from campaign_woods_approach import approach


def pose(area, x=0, y=0, *, indoors=0):
    return {"indoors": indoors, "area": area, "x": x, "y": y}


class WoodsApproachTest(unittest.TestCase):
    def test_crossings_use_verified_contacts_and_yield_to_lost_woods(self):
        memory = {}
        for source, target, x, y, direction in (
            (0x12, 0x1A, 1248, 1512, "down"),
            (0x1B, 0x23, 1720, 2024, "down"),
            (0x23, 0x2A, 1560, 2752, "left"),
            (0x2A, 0x29, 1048, 2712, "left"),
        ):
            with self.subTest(source=source):
                goal = approach(pose(source), memory)
                validate_goal(goal)
                self.assertEqual(goal["scope"], {"indoors": 0, "area": source})
                self.assertEqual(goal["destination"], {"indoors": 0, "area": target})
                self.assertEqual((goal["x"], goal["y"], goal["direction"]), (x, y, direction))
        self.assertIsNone(approach(pose(0x29), memory))
        self.assertIsNone(approach(pose(0x23, indoors=1), memory))

    def test_detour_progress_survives_resume_and_resets_after_leaving(self):
        memory = {}
        for px, py, tx, ty in (
            (1248, 1544, 1352, 1624),
            (1353, 1624, 1352, 1696),
            (1353, 1696, 1408, 1760),
            (1408, 1756, 1512, 1760),
        ):
            goal = approach(pose(0x1A, px, py), memory)
            validate_goal(goal)
            self.assertEqual((goal["x"], goal["y"]), (tx, ty))
            memory = json.loads(json.dumps(memory))
        self.assertEqual(goal["destination"], {"indoors": 0, "area": 0x1B})
        approach(pose(0x1B), memory)
        self.assertIsNone(approach(pose(0x1A, 1416, 2016), memory))
        self.assertEqual(approach(pose(0x1A, 1248, 1544), memory)["x"], 1352)
