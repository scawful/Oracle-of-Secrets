"""Private kit palettes must remain unreferenced by compiled room headers."""
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gen_wall_profiles as profiles


class WallKitPaletteOwnershipTest(unittest.TestCase):
    def rom(self):
        data = bytearray(0x200000)
        for pid, offset in profiles.PRIVATE_PALETTES.items():
            struct.pack_into('<H', data, profiles.snes_pc(profiles.PAL_INDEX) + pid, offset)
        for room in range(profiles.ROOM_COUNT):
            struct.pack_into('<H', data, profiles.snes_pc(profiles.ROOM_HEADERS) + room * 2,
                             0x9000 + room * 4)
        return data

    def test_ordinary_and_sky_palettes_remain_legal(self):
        data = self.rom()
        # Sky's source override consumes $1C; it is not a spare private palette.
        data[profiles.snes_pc(profiles.PAL_SETS)] = 0x1C
        self.assertEqual(profiles.verify_palette_ownership(data)['rooms_checked'], profiles.ROOM_COUNT)

    def test_compiled_palette_set_override_is_rejected(self):
        data = self.rom()
        data[profiles.room_header(data, 0x0C) + 1] = 3
        profiles.verify_palette_ownership(data)  # Editable input was unreferenced.
        data[profiles.snes_pc(profiles.PAL_SETS) + 3 * 4] = 0x1A
        with self.assertRaisesRegex(ValueError, r'room \$00C uses private kit palette \$1A'):
            profiles.verify_palette_ownership(data)

    def test_offset_alias_or_truncated_rom_is_rejected(self):
        data = self.rom()
        struct.pack_into('<H', data, profiles.snes_pc(profiles.PAL_INDEX) + 0x1A, 0)
        with self.assertRaisesRegex(ValueError, 'offset moved'):
            profiles.verify_palette_ownership(data)
        with self.assertRaisesRegex(ValueError, 'too short'):
            profiles.verify_palette_ownership(b'')

    def test_unmapped_header_is_rejected(self):
        data = self.rom()
        struct.pack_into('<H', data, profiles.snes_pc(profiles.ROOM_HEADERS), 0)
        with self.assertRaisesRegex(ValueError, 'header is not mapped ROM'):
            profiles.verify_palette_ownership(data)

    def test_new_palette_is_admitted_but_sky_and_table_alias_are_not(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'fortress.kit.json'
            kit = {'kit': 'fortress', 'verdict': 'partial', 'profile': 'fortress',
                   'palette': {'id': '0x1A', 'copy_of': '0x0E',
                               'copy_offset': '0x04EC', 'splices': []}}
            with mock.patch.object(profiles, 'KITS_DIR', Path(directory)):
                path.write_text(json.dumps(kit))
                self.assertEqual(len(profiles.load_kits()), 1)
                for forbidden in ('0x1C', '0x28'):
                    kit['palette']['id'] = forbidden
                    path.write_text(json.dumps(kit))
                    with self.assertRaisesRegex(SystemExit, 'not a free private palette'):
                        profiles.load_kits()

    def test_oosr2_compiled_d4_dispatch_and_malformed_target_rejection(self):
        data = bytearray(0x370000)
        data[0x8745:0x8751] = bytes.fromhex('22 00 80 50 EA EA EA EA EA EA EA EA')
        prefix = bytes.fromhex('AF A0 00 7E C9 25 00 F0 0E C9 26 00 F0 31 C9 37 00 F0 50')
        oosr2_addr = 0x6CA880
        jml = bytes([0x5C]) + oosr2_addr.to_bytes(3, 'little')

        def ptr_load(snes_addr: int) -> bytes:
            lo = snes_addr & 0xFF
            mid = (snes_addr >> 8) & 0xFF
            bank = (snes_addr >> 16) & 0xFF
            return bytes([0xC2, 0x20, 0xA9, mid, bank, 0x85, 0xB8, 0xA9, lo, mid, 0x85, 0xB7, 0x6B])

        disp = (
            prefix
            + jml
            + bytes.fromhex('E2 20 64 AD AF 11 F4 7E 29 04 F0 0D')
            + ptr_load(0x2A8000)
            + bytes.fromhex('64 AD')
            + ptr_load(0x2A8010)
            + bytes.fromhex('E2 20 AF 11 F4 7E 29 04 F0 0D')
            + ptr_load(0x2A8020)
            + ptr_load(0x2A8030)
            + bytes.fromhex('E2 20 AF 11 F4 7E 29 10 D0 0D')
            + ptr_load(0x2A8040)
            + bytes.fromhex('C2 20 4C 13 80')
        )
        data[0x280000:0x280000 + len(disp)] = disp
        # Populate OOSR2_SelectObjects at $6CA880 with .base_v1 fallback to $1F8000.
        tp = profiles.snes_pc(oosr2_addr)
        oosr2_body = (
            bytes.fromhex('E0 C0 03 90 12 E0 F0 03 B0 0D')
            + bytes.fromhex('BF 61 FA 22 85 B8 BF 60 FA 22 85 B7 6B')
            + bytes.fromhex('BF 01 80 1F 85 B8 BF 00 80 1F 85 B7 6B')
        )
        data[tp:tp + len(oosr2_body)] = oosr2_body
        t_pc = profiles.snes_pc(0x1F8000)
        data[t_pc + 3 * 0x37:t_pc + 3 * 0x37 + 3] = (0x2A8050).to_bytes(3, 'little')

        self.assertEqual(profiles.room_object_table(data, [0x06]), 0x1F8000)
        with self.assertRaisesRegex(ValueError, 'state-specific'):
            profiles.room_object_table(data, [0x25])
        table, states = profiles._d4_state_room_pointers(data)
        self.assertEqual(table, 0x1F8000)
        self.assertEqual(states[0x25], [0x2A8000, 0x2A8010])
        self.assertEqual(states[0x26], [0x2A8020, 0x2A8030])
        self.assertEqual(states[0x37], [0x2A8040, 0x2A8050])

        # Malformed OOSR2_SelectObjects body or unmapped target must fail explicitly.
        bad = bytearray(data)
        bad[tp] = 0x00
        with self.assertRaisesRegex(ValueError, 'OOSR2_SelectObjects'):
            profiles.room_object_table(bad, [0x06])
        bad_addr = bytearray(data)
        bad_addr[0x280000 + len(prefix) + 1:0x280000 + len(prefix) + 4] = (0x7E0000).to_bytes(3, 'little')
        with self.assertRaisesRegex(ValueError, 'fallback target'):
            profiles.room_object_table(bad_addr, [0x06])


if __name__ == '__main__':
    unittest.main()
