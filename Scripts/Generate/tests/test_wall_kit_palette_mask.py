"""Kit masks are an opt-in for mapped static slot-6 cells, not animation."""
from pathlib import Path
import copy
import hashlib
import json
import sys
import tempfile
import unittest
from unittest import mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import gen_wall_profiles as profiles

class WallKitMaskSchemaTest(unittest.TestCase):
    def test_rejects_animation_wrong_slot_alias_and_unowned_mask(self):
        source=json.loads((profiles.KITS_DIR/'glacia_estate_timber.kit.json').read_text())
        changes=[lambda k:k['sheets'][1].update(high_palette_chars=['1B0']),
                 lambda k:k['sheets'][0].update(high_palette_chars=['0C1']),
                 lambda k:k['sheets'][1].update(high_palette_chars=['180','180']),
                 lambda k:k['sheets'][1].update(high_palette_chars=['182'])]
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(profiles,'KITS_DIR',Path(directory)):
            path=Path(directory)/'glacia_estate_timber.kit.json'
            for change in changes:
                kit=copy.deepcopy(source);change(kit);path.write_text(json.dumps(kit))
                with self.assertRaisesRegex(SystemExit,'high_palette_chars'):profiles.load_kits()
            path.write_text(json.dumps(source))
            self.assertEqual(len(profiles.load_kits()),1)

    def test_compiled_d4_fallback_and_state_room_refusal(self):
        data=bytearray(0x300000)
        data[0x8745:0x8751]=bytes.fromhex('22 00 80 50 EA EA EA EA EA EA EA EA')
        prefix=bytes.fromhex('AF A0 00 7E C9 25 00 F0 17 C9 26 00 F0 3A C9 37 00 F0 59')
        fallback=bytes.fromhex('BF 01 80 1F 85 B8 BF 00 80 1F 85 B7 6B')
        data[0x280000:0x280000+len(prefix+fallback)]=prefix+fallback
        self.assertEqual(profiles.room_object_table(data,[0xDB,0xCD]),0x1F8000)
        with self.assertRaisesRegex(ValueError,'state-specific'):
            profiles.room_object_table(data,[0x26])
        data[0x280000+len(prefix)+1]=2
        with self.assertRaisesRegex(ValueError,'disagree'):
            profiles.room_object_table(data,[0xDB])

    def test_compiled_d4_state_room_floor_chars(self):
        data = bytearray(0x300000)
        data[0x8745:0x8751] = bytes.fromhex('22 00 80 50 EA EA EA EA EA EA EA EA')
        prefix = bytes.fromhex('AF A0 00 7E C9 25 00 F0 17 C9 26 00 F0 3A C9 37 00 F0 59')
        fallback = bytes.fromhex('BF 01 80 1F 85 B8 BF 00 80 1F 85 B7 6B')

        def ptr_load(snes_addr: int) -> bytes:
            lo = snes_addr & 0xFF
            mid = (snes_addr >> 8) & 0xFF
            bank = (snes_addr >> 16) & 0xFF
            return bytes([0xC2, 0x20, 0xA9, mid, bank, 0x85, 0xB8, 0xA9, lo, mid, 0x85, 0xB7, 0x6B])

        ptrs = {
            "25_high": 0x2A8000,
            "25_low": 0x2A8010,
            "26_high": 0x2A8020,
            "26_low": 0x2A8030,
            "37_open": 0x2A8040,
            "37_closed": 0x2A8050,
            "other": 0x2A8060,
        }
        disp = (
            prefix
            + fallback
            + bytes.fromhex('E2 20 64 AD AF 11 F4 7E 29 04 F0 0D')
            + ptr_load(ptrs["25_high"])
            + bytes.fromhex('64 AD')
            + ptr_load(ptrs["25_low"])
            + bytes.fromhex('E2 20 AF 11 F4 7E 29 04 F0 0D')
            + ptr_load(ptrs["26_high"])
            + ptr_load(ptrs["26_low"])
            + bytes.fromhex('E2 20 AF 11 F4 7E 29 10 D0 0D')
            + ptr_load(ptrs["37_open"])
            + bytes.fromhex('C2 20 4C 13 80')
        )
        data[0x280000:0x280000 + len(disp)] = disp
        t_pc = profiles.snes_pc(0x1F8000)
        data[t_pc + 3 * 0x37:t_pc + 3 * 0x37 + 3] = ptrs["37_closed"].to_bytes(3, "little")
        data[t_pc + 3 * 0x06:t_pc + 3 * 0x06 + 3] = ptrs["other"].to_bytes(3, "little")

        for key, floor_byte in (
            ("25_high", 0x01),
            ("25_low", 0x23),
            ("26_high", 0x01),
            ("26_low", 0x01),
            ("37_open", 0x01),
            ("37_closed", 0x01),
            ("other", 0x01),
        ):
            data[profiles.snes_pc(ptrs[key])] = floor_byte
        for f, ch in ((0, 0x100), (1, 0x101), (2, 0x0C8), (3, 0x0D5)):
            for k in range(8):
                word = ch.to_bytes(2, "little")
                off = profiles.OBJ_TABLE_PC + f * 16 + 2 * k
                data[off:off + 2] = word

        table, states = profiles._d4_state_room_pointers(data)
        self.assertEqual(table, 0x1F8000)
        self.assertEqual(states[0x25], [ptrs["25_high"], ptrs["25_low"]])
        self.assertEqual(states[0x26], [ptrs["26_high"], ptrs["26_low"]])
        self.assertEqual(states[0x37], [ptrs["37_open"], ptrs["37_closed"]])
        self.assertEqual(profiles.floor_chars(data, [0x06, 0x26, 0x37]), {0x100, 0x101})
        self.assertEqual(profiles.floor_chars(data, [0x25]), {0x0C8, 0x0D5, 0x100, 0x101})

    def test_final_glyph_guard_rejects_floor_door_animation_and_unowned_changes(self):
        import sheet_table
        for char,protected_floor,owned,ok in ((0x180,set(),True,True),
                                              (0x1AC,set(),True,False),
                                              (0x1B0,set(),True,False),
                                              (0x0EE,{0x0EE},True,False),
                                              (0x180,set(),False,False)):
            raw=bytearray(1536);raw[(char&63)*24]=1
            kit={'kit':'probe','rooms':[],'_cmap':{1:char} if owned else {},
                 'sheets':[{'slot':char>>6,'sheet':'F3','copy_of':'1D',
                            'decoded_sha256':hashlib.sha256(raw).hexdigest()}]}
            with mock.patch.object(profiles,'load_kits',return_value=[kit]), \
                 mock.patch.object(profiles,'floor_chars',return_value=protected_floor), \
                 mock.patch.object(profiles,'door_chars',return_value={0x1AC}), \
                 mock.patch.object(sheet_table,'ptr',side_effect=lambda data,sid:sid), \
                 mock.patch.object(profiles,'kit_sheet_ptr',side_effect=lambda data,sid:sid), \
                 mock.patch.object(sheet_table,'decomp',side_effect=lambda data,sid:(raw if sid==0xF3 else bytes(1536),0)):
                if ok:self.assertEqual(profiles.verify_kit_glyph_ownership(b'')['kit_sheets_checked'],1)
                else:
                    with self.assertRaisesRegex(ValueError,'protected/unowned'):
                        profiles.verify_kit_glyph_ownership(b'')

    def test_floor_in_place_permits_explicit_floor_override_but_keeps_doors_and_anim_guarded(self):
        import sheet_table
        raw = bytearray(1536)
        raw[0x2E * 24] = 1  # $0EE in slot 3
        kit = {
            'kit': 'probe', 'rooms': [], 'private_row': '0x17',
            'floor_in_place': ['0EE'],
            'sheets': [{'slot': 3, 'sheet': 'F3', 'copy_of': '0B',
                        'decoded_sha256': hashlib.sha256(raw).hexdigest()}],
        }
        with mock.patch.object(profiles, 'load_kits', return_value=[{**kit, '_cmap': {}, '_row': 0x17}]), \
             mock.patch.object(profiles, 'floor_chars', return_value={0x0EE}), \
             mock.patch.object(profiles, 'door_chars', return_value=set()), \
             mock.patch.object(sheet_table, 'ptr', side_effect=lambda data, sid: sid), \
             mock.patch.object(profiles, 'kit_sheet_ptr', side_effect=lambda data, sid: sid), \
             mock.patch.object(sheet_table, 'decomp', side_effect=lambda data, sid: (raw if sid == 0xF3 else bytes(1536), 0)):
            self.assertEqual(profiles.verify_kit_glyph_ownership(b'')['kit_sheets_checked'], 1)
        # Anim $1B0 remains unconditionally rejected even if listed in floor_in_place by schema bypass.
        bad_raw = bytearray(1536)
        bad_raw[0x30 * 24] = 1  # $1B0 in slot 6
        bad_kit = {
            'kit': 'probe_bad', 'rooms': [], 'private_row': '0x17',
            'floor_in_place': ['1B0'],
            'sheets': [{'slot': 6, 'sheet': 'F4', 'copy_of': '1D',
                        'decoded_sha256': hashlib.sha256(bad_raw).hexdigest()}],
        }
        with mock.patch.object(profiles, 'load_kits', return_value=[{**bad_kit, '_cmap': {}, '_row': 0x17}]), \
             mock.patch.object(profiles, 'floor_chars', return_value=set()), \
             mock.patch.object(profiles, 'door_chars', return_value=set()), \
             mock.patch.object(sheet_table, 'ptr', side_effect=lambda data, sid: sid), \
             mock.patch.object(profiles, 'kit_sheet_ptr', side_effect=lambda data, sid: sid), \
             mock.patch.object(sheet_table, 'decomp', side_effect=lambda data, sid: (bad_raw if sid == 0xF4 else bytes(1536), 0)):
            with self.assertRaisesRegex(ValueError, 'protected/unowned'):
                profiles.verify_kit_glyph_ownership(b'')

    def test_palette_only_mask_cannot_recolor_a_door_with_identical_3bpp(self):
        import sheet_table
        raw=bytes(1536)
        kit={'kit':'probe','rooms':[],'_cmap':{1:0x1AC},
             'sheets':[{'slot':6,'sheet':'F3','copy_of':'1D',
                        'high_palette_chars':['1AC'],
                        'decoded_sha256':hashlib.sha256(raw).hexdigest()}]}
        with mock.patch.object(profiles,'load_kits',return_value=[kit]), \
             mock.patch.object(profiles,'floor_chars',return_value=set()), \
             mock.patch.object(profiles,'door_chars',return_value={0x1AC}), \
             mock.patch.object(sheet_table,'ptr',return_value=0), \
             mock.patch.object(profiles,'kit_sheet_ptr',return_value=0), \
             mock.patch.object(sheet_table,'decomp',return_value=(raw,0)):
            with self.assertRaisesRegex(ValueError,'protected/unowned'):
                profiles.verify_kit_glyph_ownership(b'')

    def test_kit_sheet_ptr_reads_the_dungeon_window_row_render_kits_writes(self):
        import sheet_table
        data=bytearray(0x300000)
        for base,value in zip(profiles.OOSG_WINDOW_ARRAYS,(0x63,0xA1,0x23)):
            data[profiles.snes_pc(base+3*32+(0xFD-0xDF))]=value
        self.assertEqual(profiles.kit_sheet_ptr(bytes(data),0xFD),0x63A123)
        with mock.patch.object(sheet_table,'ptr',return_value=0x123456) as ptr:
            self.assertEqual(profiles.kit_sheet_ptr(bytes(data),0x0B),0x123456)
        ptr.assert_called_once()
        asm=profiles.render_kits()
        for kit in profiles.load_kits():
            for sheet in kit.get('sheets',[]):
                sid=profiles.hx(sheet.get('sheet'))
                if sid is not None and sid>=0xDF:
                    self.assertIn(f"org ${0x5DFC00+3*32+sid-0xDF:06X}",asm)

    def test_generated_descriptor_reuses_selector_tables_and_preserves_class_count(self):
        asm=profiles.render()
        self.assertIn('db "WSR3"',asm)
        self.assertIn('dl WallSel_SlotSrc',asm)
        self.assertIn('dl WallSel_KitHighPalette',asm)
        for kit in profiles.load_kits():
            if kit['_row'] is not None:
                if kit['kit'] in ('d6_goron_timber', 'd6_goron_faceted'):
                    want = 38
                elif kit['kit'] in ('glacia_estate_timber', 'glacia_cave_art17', 'hos_timber_a'):
                    want = 36
                else:
                    want = 24
                self.assertEqual(len(kit['classes']),want)
                self.assertTrue({int(c,16) for c in kit['classes']}<=set(profiles.CLASSES))

    def test_glacia_cave_art17_diagonals_and_palette_halves(self):
        kits={k['kit']:k for k in profiles.load_kits()}
        cave=kits['glacia_cave_art17']
        for obj in range(0x009,0x015):
            self.assertIn(f'{obj:03X}',cave['classes'])
        self.assertEqual(cave['char_map']['087'],'1A6')
        self.assertEqual(cave['char_map']['08C'],'1A7')
        self.assertEqual(cave['char_map']['08F'],'1A8')
        self.assertEqual(cave['char_map']['119'],'1A9')
        slot6_high=set(cave['sheets'][1]['high_palette_chars'])
        self.assertTrue({'1A6','1A7','1A8'}<=slot6_high)
        self.assertNotIn('1A9',slot6_high)
        self.assertEqual(cave['tile_types']['1A7'],'0x18')
        self.assertEqual(cave['tile_types']['1A8'],'0x10')

if __name__=='__main__':unittest.main()
