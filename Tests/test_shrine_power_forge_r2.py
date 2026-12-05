"""Guards for the Shrine of Power / Power Glove forge (Group 3 r2).

Source half (always runs): room $083 keeps Jared Brian's hidden lava crossing
in Data/dungeons/custom_collision.json. scawful approved restoring it on
2026-10-12 and the 2026-12-03 Jared landing (4d588a70a) kept it. The stale
branch agy/beta3-shrine-power-20261202 (08bb1eec1) deletes it; do not land it.

ROM half (needs OOS_SHRINE_POWER_ROM=<editable .sfc> and z3ed on PATH): the
approved r2 forge objects, applied to the shared editable on 2026-12-03, are
still present -- three Glove pots at the $088 forge door and braced Goron-punch
rubble in West Hall $087 and both East Hall $089 entrances.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
COLLISION = REPO / "Data/dungeons/custom_collision.json"

HEAVY_POT = 0x0FAB
LOOSE_RUBBLE = 0x006E
BRACE_BLOCK = 0x005E

# (room, object id, x, y) in 8px room tiles, from the approved r2 offer.
R2_OBJECTS = [
    (0x88, HEAVY_POT, 15, 54),
    (0x88, HEAVY_POT, 13, 56),
    (0x88, HEAVY_POT, 17, 56),
    (0x87, LOOSE_RUBBLE, 54, 48),
    (0x87, BRACE_BLOCK, 54, 46),
    (0x87, BRACE_BLOCK, 54, 50),
    (0x89, LOOSE_RUBBLE, 12, 48),
    (0x89, BRACE_BLOCK, 6, 46),
    (0x89, BRACE_BLOCK, 6, 50),
    (0x89, LOOSE_RUBBLE, 8, 16),
    (0x89, BRACE_BLOCK, 4, 14),
    (0x89, BRACE_BLOCK, 4, 18),
]


class ShrinePowerCrossingSourceTest(unittest.TestCase):
    def test_room_083_keeps_jared_hidden_crossing(self) -> None:
        rooms = json.loads(COLLISION.read_text())["rooms"]
        entry = [r for r in rooms if r["room_id"].upper() == "0X83"]
        self.assertEqual(len(entry), 1, "room $083 custom collision must stay")
        values = [value for _, value in entry[0]["tiles"]]
        self.assertEqual(values.count(0x00), 74, "hidden floor cells")
        self.assertEqual(values.count(0xFF), 12, "solid cells")


@unittest.skipUnless(
    os.environ.get("OOS_SHRINE_POWER_ROM") and shutil.which("z3ed"),
    "set OOS_SHRINE_POWER_ROM and put z3ed on PATH",
)
class ShrinePowerForgeR2RomTest(unittest.TestCase):
    def _objects(self, room: int) -> set[tuple[int, int, int]]:
        out = subprocess.run(
            [
                "z3ed",
                "dungeon-list-objects",
                f"--rom={os.environ['OOS_SHRINE_POWER_ROM']}",
                f"--room=0x{room:02X}",
                "--format=json",
            ],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        objects = json.loads(out)["Dungeon Room Objects"]["objects"]
        return {(o["id"], o["x"], o["y"]) for o in objects}

    def test_r2_forge_objects_present(self) -> None:
        cache: dict[int, set[tuple[int, int, int]]] = {}
        for room, oid, x, y in R2_OBJECTS:
            found = cache.setdefault(room, self._objects(room))
            self.assertIn((oid, x, y), found, f"room ${room:03X} 0x{oid:04X} ({x},{y})")


if __name__ == "__main__":
    unittest.main()
