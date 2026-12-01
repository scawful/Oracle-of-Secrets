import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Generate"))
import gen_wall_profiles as profiles


class D6RubblePropsTest(unittest.TestCase):
    def test_goron_props_share_four_private_tiles_only_in_kit_rooms(self):
        data = bytearray(0x8000)
        # Normal object, compound object, and a two-byte door whose type
        # happens to match the conflicting normal object. Door data is legal.
        for room, stream in [(0x98, bytes.fromhex("0000 2420 31 FFFF FFFF F0FF 003A FFFF")),
                             (0x99, bytes.fromhex("0000 2420 3A FFFF FC02 3C FFFF FFFF"))]:
            start = 0x800 + (room - 0x98) * 32
            data[3*room:3*room+3] = (0x8000 + start).to_bytes(3, "little")
            data[start:start+len(stream)] = stream
        with patch.object(profiles, "room_object_table", return_value=0x008000):
            self.assertEqual(profiles.verify_d6_rubble_props(data, [0x98]), 1)
            with self.assertRaisesRegex(ValueError, r"\$099 object \$03A.*\$099 object \$13C"):
                profiles.verify_d6_rubble_props(data, [0x98, 0x99])
