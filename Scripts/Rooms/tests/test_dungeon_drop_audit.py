"""Check drop sample projection, footing and report identity."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dungeon_drop_audit import audit_drop


def room(number, fill, rom="a" * 64):
    return {"room": number, "rom_sha256": rom, "collision": {},
            "tile_kinds": {"0": "floor", "1": "solid", "32": "pit"},
            "layers": {"upper": {"attributes": [fill] * 4096},
                       "lower": {"attributes": [1] * 4096}}}


class DropAuditTest(unittest.TestCase):
    def setUp(self):
        self.contract = {"schema_version": 1, "source_room": "0x88", "destination_room": "0xB8",
                         "source_layer": "upper", "destination_layer": "upper",
                         "fall_origins_px": [16, 16, 16, 8], "arrival_offset_px": [0, 0],
                         "return_stance_px": [40, 40]}

    def test_all_landings_must_pass(self):
        source, destination = room("0x088", 32), room("0x0B8", 0)
        result = audit_drop(source, destination, self.contract)
        self.assertEqual((result["passed"], result["sample_count"]), (2, 2))

        # Only the second arrival's full footprint touches this pit tile.
        destination["layers"]["upper"]["attributes"][3 * 64 + 4] = 32
        result = audit_drop(source, destination, self.contract)
        self.assertEqual(result["passed"], 1)
        self.assertEqual(result["samples"][1]["status"], "unsafe_landing")

    def test_dry_landing_can_be_cut_off_from_return(self):
        source, destination = room("0x088", 32), room("0x0B8", 0)
        for row in range(64):
            destination["layers"]["upper"]["attributes"][row * 64 + 4] = 1
        self.contract["fall_origins_px"] = [16, 16, 8, 8]
        result = audit_drop(source, destination, self.contract)
        self.assertEqual(result["samples"][0]["status"], "no_walk_route")

    def test_rejects_mixed_roms(self):
        with self.assertRaisesRegex(ValueError, "same ROM body"):
            audit_drop(room("0x088", 32), room("0x0B8", 0, "b" * 64), self.contract)


if __name__ == "__main__":
    unittest.main()
