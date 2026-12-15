#!/usr/bin/env python3
"""Armos Knight HP pacing pin (D3 room $54, 1215): the override stays at vanilla 48."""
import re
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "Dungeons" / "enemy_damage.asm"


class ArmosKnightHp(unittest.TestCase):
    def test_armos_hp_is_vanilla_48(self):
        m = re.search(r"org \$0DB1C6[^\n]*\n(?:\s*;[^\n]*\n)*\s*db (\d+)", SRC.read_text())
        self.assertIsNotNone(m, "Armos HP org line missing")
        self.assertEqual(int(m.group(1)), 48)


if __name__ == "__main__":
    unittest.main()
