#!/usr/bin/env python3
"""Unit tests for Scripts/Tools/oos_names.py."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = TOOLS_DIR.parents[1]
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import oos_names


class OosNamesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.reg = oos_names.NameRegistry(REPO_ROOT)

    def test_resolve_room_0xd6_disambiguates_d6_vs_d7(self) -> None:
        res = self.reg.resolve_room("0xD6")
        self.assertEqual(res["room_hex"], "0xD6")
        self.assertEqual(res["matches"][0]["dungeon_id"], "D7_dragon_ship")
        self.assertIn("D6_goron_mines", res["disambiguation"])

    def test_resolve_maps(self) -> None:
        m36 = self.reg.resolve_map("0x36")
        self.assertEqual(m36["registry_name"], "Red Rock Desert")
        self.assertEqual(m36["dungeon_links"][0]["id"], "D6_goron_mines")

        m4f = self.reg.resolve_map("0x4F")
        self.assertEqual(m4f["world_key"], "dark_world")
        self.assertEqual(m4f["registry_name"], "Lava Lands")

        m87 = self.reg.resolve_map("0x87")
        self.assertEqual(m87["world_key"], "special_overworld")

    def test_lint_catches_ambiguous_and_deprecated_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "note.md"
            bad.write_text(
                "Explore Garo Desert near D6 and board Dragon Ship before D6_glacia_estate.\n"
                "Canonical: D6_goron_mines (OW 0x36) and D7_dragon_ship (room 0xD6).\n",
                encoding="utf-8",
            )
            rep = self.reg.lint_file(bad)

        line1_rules = {f["rule"] for f in rep["findings"] if f["line"] == 1}
        line2_rules = {f["rule"] for f in rep["findings"] if f["line"] == 2}
        self.assertIn("DEPRECATED_GARO_DESERT", line1_rules)
        self.assertIn("AMBIGUOUS_D6_VS_ROOM_D6", line1_rules)
        self.assertIn("MISNUMBERED_GLACIA_D6", line1_rules)
        self.assertIn("AMBIGUOUS_DRAGON_SHIP", line1_rules)
        self.assertEqual(line2_rules, set())


if __name__ == "__main__":
    unittest.main()
