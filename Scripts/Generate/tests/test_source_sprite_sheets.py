#!/usr/bin/env python3
"""ROM-free vectors and real build-wrapper refusal tests for source sheets."""
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zlib

ROOT = Path(__file__).resolve().parents[3]
GEN = ROOT/'Scripts/Generate'
TESTS_DIR = Path(__file__).resolve().parent
for p in (GEN, TESTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import lz2
import sheet_codec as codec
import sheet_overrides as sheets
from sheet_table import pc, ptr, TBL_BANK, TBL_HIGH, TBL_LOW


def png(indices, filter_kind=0, mode=3):
    def chunk(kind, data):
        return struct.pack('>I', len(data))+kind+data+struct.pack('>I', zlib.crc32(kind+data))
    def paeth(a,b,c):
        v=a+b-c; d=(abs(v-a),abs(v-b),abs(v-c)); return (a,b,c)[d.index(min(d))]
    rows=[]; prior=bytes(128)
    for row in indices:
        encoded=bytearray()
        for x, value in enumerate(row):
            left=row[x-1] if x else 0; up=prior[x]; corner=prior[x-1] if x else 0
            prediction=(0,left,up,(left+up)//2,paeth(left,up,corner))[filter_kind]
            encoded.append((value-prediction)&255)
        rows.append(bytes([filter_kind])+encoded); prior=row
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',128,32,8,mode,0,0,0))+
            chunk(b'PLTE',bytes(24))+chunk(b'IDAT',zlib.compress(b''.join(rows)))+chunk(b'IEND',b''))


def _spec_globals(spec):
    globals_ = []
    for entry in spec['sheets']:
        value = sheets.number(entry['global_sheet']) if 'global_sheet' in entry else sheets.number(entry['sprite_sheet']) + 0x73
        if value not in globals_:
            globals_.append(value)
    return globals_


class SourceSheets(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.raw=bytes(range(256))*6
        self.rom=bytearray(0x200000)
        stream=lz2.stored(self.raw);self.rom[0x10000:0x10000+len(stream)]=stream
        for g in range(223):
            for table,value in ((TBL_BANK,0x82),(TBL_HIGH,0x80),(TBL_LOW,0)):
                self.rom[pc(table)+g]=value
        self.base=self.root/'base.sfc';self.base.write_bytes(self.rom)
        self.spec_path=self.root/'spec.json'
        self.spec=dict(schema_version=1,start='0x40D000',capacity=12288,encoding='lz2',sheets=[dict(
            sprite_sheet='0x64',source='sheet.txt',base_sha256=hashlib.sha256(self.raw).hexdigest(),identity=True,why='identity')])
        (self.root/'sheet.txt').write_text(codec.grid_to_text(codec.sheet_to_grid(self.raw)))
        self.write_spec()

    def write_spec(self):
        self.spec_path.write_text(json.dumps(self.spec))

    def test_window_worlds_validation_and_world_select_asm(self):
        self.spec['schema_version'] = 2
        self.spec['window_worlds'] = [
            {'map': '0xBE', 'world': 4, 'why': 'glacier igloo'},
            {'map': '0x93', 'world': 4, 'flag': 'ENABLE_MINISH_WORLD_CONTENT'},
            {'room': '0x104', 'world': 4},
            {'room': '0x0C9', 'world': 0},
        ]
        self.write_spec()
        spec = sheets.read_spec(self.spec_path)
        maps, rooms = sheets.window_worlds(spec)
        self.assertEqual(maps, [(0x93, 4, 'ENABLE_MINISH_WORLD_CONTENT'), (0xBE, 4, None)])
        self.assertEqual(rooms, [(0x0C9, 0, None), (0x104, 4, None)])
        asm = '\n'.join(sheets.world_select_lines(maps, rooms))
        self.assertIn('if !GfxSheet_WorldSelectOwned == 1', asm)
        self.assertIn('org $5DFEA0 : db $04', asm)  # $5DFDE2 + map $BE
        self.assertIn('if !ENABLE_MINISH_WORLD_CONTENT\norg $5DFE75 : db $04', asm)
        self.assertLess(asm.index('db $C9, $00, $00'), asm.index('db $04, $01, $04'))
        self.assertIn('org $5DFDE1 : db !GfxSheet_WorldSelectRoomCount', asm)
        self.assertEqual(sheets.world_select_lines([], []), [])
        self.assertEqual((sheets.WORLD_SELECT, sheets.WORLD_SELECT_END), (0x5DFDE0, 0x5DFF02))
        for bad, message in (
                ({'map': '0xC0', 'world': 4}, 'out of range'),
                ({'map': '0x10', 'world': 3}, 'rooms already default'),
                ({'room': '0x10', 'world': 3}, 'rooms already default'),
                ({'map': '0x10', 'world': 5}, 'world must be'),
                ({'map': '0x10', 'room': '0x10', 'world': 0}, 'exactly one'),
                ({'map': '0x10'}, 'needs world'),
                ({'map': '0x10', 'world': 0, 'flag': 'MINISH'}, 'ENABLE_'),
                ({'map': '0x10', 'world': 0, 'note': 'x'}, 'unknown key')):
            with self.subTest(bad=bad):
                self.spec['window_worlds'] = [bad]; self.write_spec()
                with self.assertRaisesRegex(ValueError, message):
                    sheets.read_spec(self.spec_path)
        self.spec['window_worlds'] = [{'map': '0x10', 'world': 0}, {'map': '0x10', 'world': 1}]; self.write_spec()
        with self.assertRaisesRegex(ValueError, 'twice'):
            sheets.read_spec(self.spec_path)
        self.spec['window_worlds'] = [{'room': hex(r), 'world': 4} for r in range(33)]; self.write_spec()
        with self.assertRaisesRegex(ValueError, 'more than 32 rooms'):
            sheets.read_spec(self.spec_path)
        self.spec['schema_version'] = 1; self.spec['window_worlds'] = []; self.write_spec()
        with self.assertRaisesRegex(ValueError, 'schema 2'):
            sheets.read_spec(self.spec_path)

    def test_native_command_vectors_and_overlapping_copy(self):
        vectors=[(b'\x02abc\xff',b'abc'),(b'\x23X\xff',b'XXXX'),
                 (b'\x44ab\xff',b'ababa'),(b'\x63\xfe\xff',bytes([254,255,0,1])),
                 (b'\x01ab\x85\x00\x00\xff',b'abababab'),
                 (b'\xe4\x20Z\xff',b'Z'*33)]
        for encoded,raw in vectors:
            with self.subTest(encoded=encoded.hex()):self.assertEqual(lz2.decompress(encoded),(raw,len(encoded)))

    def test_deterministic_encoder_roundtrips(self):
        for raw in (b'',bytes(1536),self.raw,b'ab'*768,bytes((i*73+19)%256 for i in range(1536))):
            for encoder in (lz2.stored,lz2.compress):
                encoded=encoder(raw);self.assertEqual(encoded,encoder(raw));self.assertEqual(lz2.decompress(encoded),(raw,len(encoded)))

    def test_malformed_lz2_and_output_limit_refused(self):
        for stream in (b'',b'\x05abc',b'\xe0',b'\x40a',b'\x80\x00\x00\xff',b'\xa0\x00\x00\xff'):
            with self.subTest(stream=stream.hex()),self.assertRaises(ValueError):lz2.decompress(stream)
        with self.assertRaisesRegex(ValueError,'limit'):lz2.decompress(b'\x3fX\xff',max_output=31)

    def test_planar_tile_golden_and_all_tile_positions(self):
        grid=[[0]*128 for _ in range(32)]
        grid[0][0]=1;grid[0][1]=2;grid[0][2]=4;grid[31][127]=7
        raw=codec.grid_to_sheet(grid)
        self.assertEqual((raw[0],raw[1],raw[16]),(0x80,0x40,0x20))
        self.assertEqual((raw[-10],raw[-9],raw[-1]),(1,1,1))
        self.assertEqual(codec.sheet_to_grid(raw),grid)

    def test_invalid_dimensions_and_indices_refused(self):
        with self.assertRaises(ValueError):codec.grid_to_sheet([[0]])
        with self.assertRaises(ValueError):codec.sheet_to_grid(bytes(1535))
        with self.assertRaises(ValueError):codec.text_to_grid(('8'*128+'\n')*32)

    def test_indexed_png_all_five_native_filters(self):
        expected=[[(x+3*y)%8 for x in range(128)] for y in range(32)]
        for kind in range(5):
            image=self.root/f'{kind}.png';image.write_bytes(png(expected,kind))
            self.assertEqual(codec.png_to_grid(image),expected)

    def test_png_crc_mode_and_palette_indices_refused(self):
        grid=[[0]*128 for _ in range(32)];path=self.root/'bad.png'
        bad=bytearray(png(grid));bad[30]^=1;path.write_bytes(bad)
        with self.assertRaisesRegex(ValueError,'CRC'):codec.png_to_grid(path)
        path.write_bytes(png(grid,mode=2))
        with self.assertRaisesRegex(ValueError,'indexed'):codec.png_to_grid(path)
        grid[0][0]=8;path.write_bytes(png(grid))
        with self.assertRaisesRegex(ValueError,'indices'):codec.png_to_grid(path)

    def test_identity_pointer_decode_and_exact_simulated_byte_boundary(self):
        _,items=sheets.build(self.spec_path,self.base)
        self.assertEqual(len(items),1);item=items[0];self.assertEqual(item['raw'],self.raw)
        patched=bytearray(self.rom)+bytearray(0xD13A)
        before=bytes(patched);start=pc(item['snes']);patched[start:start+len(item['stream'])]=item['stream']
        address=item['snes']|0x800000
        for table,value in ((TBL_BANK,address>>16),(TBL_HIGH,(address>>8)&255),(TBL_LOW,address&255)):
            patched[pc(table)+0xD7]=value
        self.assertEqual(ptr(patched,0xD7),0xC0D000)
        self.assertEqual(lz2.decompress(patched,pc(ptr(patched,0xD7)),max_output=1536)[0],self.raw)
        allowed=set(range(start,start+len(item['stream'])))|{pc(t)+0xD7 for t in (TBL_BANK,TBL_HIGH,TBL_LOW)}
        self.assertTrue(all(i in allowed for i,(a,b) in enumerate(zip(before,patched)) if a!=b))
        self.assertEqual(len(patched),len(before))

    def test_base_sheet_change_and_short_hash_refused(self):
        self.rom[0x10002]^=1;self.base.write_bytes(self.rom)
        with self.assertRaisesRegex(ValueError,'base sheet changed'):sheets.build(self.spec_path,self.base)
        self.spec['sheets'][0]['base_sha256']=self.spec['sheets'][0]['base_sha256'][:12];self.write_spec()
        with self.assertRaisesRegex(ValueError,'full lowercase'):sheets.build(self.spec_path,self.base)

    def test_identity_pixel_change_refused(self):
        (self.root/'sheet.txt').write_text(('.'*128+'\n')*32)
        with self.assertRaisesRegex(ValueError,'identity override'):sheets.build(self.spec_path,self.base)

    def test_duplicate_unsupported_sheet_and_source_escape_refused(self):
        original=dict(self.spec['sheets'][0])
        self.spec['sheets'].append(dict(original));self.write_spec()
        with self.assertRaisesRegex(ValueError,'duplicate'):sheets.build(self.spec_path,self.base)
        for value in ('0x0B','0x67'):
            self.spec['sheets']=[dict(original,sprite_sheet=value)];self.write_spec()
            with self.assertRaisesRegex(ValueError,'compressed 3bpp'):sheets.build(self.spec_path,self.base)
        self.spec['sheets']=[dict(original,source='../outside.png')];self.write_spec()
        with self.assertRaisesRegex(ValueError,'inside'):sheets.build(self.spec_path,self.base)

    def test_allocation_and_bank_overflow_refused(self):
        self.spec['start']='0x428000';self.write_spec()
        with self.assertRaisesRegex(ValueError,'audited'):sheets.build(self.spec_path,self.base)
        self.spec['start']='0x40D000';self.spec['encoding']='stored'
        self.spec['sheets']=[dict(self.spec['sheets'][0],sprite_sheet=hex(s)) for s in range(0x60,0x68) if s<=0x66]
        # Seven streams fit, an eighth unique compressed-3bpp sheet must refuse.
        self.spec['sheets'].append(dict(self.spec['sheets'][0],sprite_sheet='0x5F'));self.write_spec()
        with self.assertRaisesRegex(ValueError,'allocation is full'):sheets.build(self.spec_path,self.base)

    def reservation_root(self):
        (self.root/'Oracle_main.asm').write_text('incsrc "Overworld/world_map.asm"\n')
        (self.root/'Overworld/world_map').mkdir(parents=True)
        (self.root/'Overworld/world_map.asm').write_text('org $408000\n')
        for name,size in (('LwMapTileset.bin',4096),('LwMapGfx.bin',16384)):
            (self.root/'Overworld/world_map'/name).write_bytes(bytes(size))

    def test_occupied_expanded_tail_and_map_growth_refused(self):
        self.reservation_root();sheets.validate_reservation(self.root,self.rom)
        extended=self.rom+bytearray(0x8000);extended[0x205001]=1
        with self.assertRaisesRegex(ValueError,'occupied'):sheets.validate_reservation(self.root,extended)
        (self.root/'Overworld/world_map/LwMapGfx.bin').write_bytes(bytes(16385))
        with self.assertRaisesRegex(ValueError,'Light World map'):sheets.validate_reservation(self.root,self.rom)

    def test_other_reachable_bank40_owner_refused(self):
        self.reservation_root();(self.root/'Overworld/world_map.asm').write_text('org $408000\norg $C0E000\n')
        with self.assertRaisesRegex(ValueError,'another reachable'):sheets.validate_reservation(self.root,self.rom)

    def test_stream_start_before_allocation_crossing_into_it_refused(self):
        self.reservation_root();extended=self.rom+bytearray(0x10000)
        # One literal command begins before D000 and consumes bytes inside it.
        extended[0x204FFD:0x205001]=b'\x02\x00\x00\x00'
        extended[0x208001]=0xFF
        for table,value in ((TBL_BANK,0xC0),(TBL_HIGH,0xCF),(TBL_LOW,0xFD)):
            extended[pc(table)]=value
        # All bytes in the allocation are zero, but a live stream consumes it.
        self.assertEqual(set(extended[0x205000:0x208000]),{0})
        with self.assertRaisesRegex(ValueError,'overlaps'):sheets.validate_reservation(self.root,extended)

    def test_generation_failure_restores_complete_previous_files(self):
        out=self.root/'generated';files={Path('sheets/spr64.bin'):b'NEW_STREAM',Path('sheet_overrides.asm'):b'NEW_INCLUDE'}
        for name in files:
            (out/name).parent.mkdir(parents=True,exist_ok=True);(out/name).write_bytes(b'OLD_'+name.name.encode())
        before={name:(out/name).read_bytes() for name in files};replace=os.replace;calls=[]
        def fail_second(source,dest):
            calls.append(dest)
            if len(calls)==2:raise OSError('injected publication failure')
            return replace(source,dest)
        with mock.patch.object(sheets.os,'replace',side_effect=fail_second),self.assertRaisesRegex(OSError,'injected'):
            sheets.write_outputs(out,files,[self.base,self.spec_path])
        self.assertEqual({name:(out/name).read_bytes() for name in files},before)
        self.assertEqual(sorted(p.relative_to(out) for p in out.rglob('*') if p.is_file()),sorted(files))

    def test_generation_refuses_input_hardlink_alias(self):
        out=self.root/'generated';(out/'sheets').mkdir(parents=True)
        os.link(self.base,out/'sheets/spr64.bin')
        with self.assertRaisesRegex(ValueError,'aliases an input'):
            sheets.write_outputs(out,{Path('sheets/spr64.bin'):b'BAD'},[self.base])
        self.assertEqual(self.base.read_bytes(),self.rom)

    def test_check_mode_does_not_create_or_modify_outputs(self):
        output=self.root/'absent'
        result=subprocess.run([sys.executable,str(GEN/'sheet_overrides.py'),str(self.spec_path),'--base-rom',str(self.base),'--root',str(ROOT),'--out-dir',str(output),'--check'],capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0);self.assertIn('stale generated sprite sheets',result.stderr);self.assertFalse(output.exists())

    def test_manifest_reserves_global_not_sprite_id(self):
        metadata=sheets.source_metadata(ROOT)
        globals_=_spec_globals(sheets.read_spec(ROOT/metadata['spec']))
        self.assertEqual(metadata['sprite_sheet_ids'],[f'0x{g-0x73:02X}' for g in globals_])
        self.assertEqual(metadata['global_sheet_ids'],[f'0x{g:02X}' for g in globals_])
        self.assertEqual([sheets.number(s)+0x73 for s in metadata['sprite_sheet_ids']],
                         [sheets.number(g) for g in metadata['global_sheet_ids']])
        self.assertEqual(metadata['owned_region']['pc_end'],'0x208000')
        self.assertEqual(metadata['global_region']['pc_end'],'0x240000')

    def test_source_metadata_tracks_world_claims_and_window_region(self):
        metadata = sheets.source_metadata(ROOT)
        spec = sheets.read_spec(ROOT / sheets.SPEC)
        spec_globals = _spec_globals(spec)
        self.assertEqual(metadata['global_sheet_ids'], [f'0x{g:02X}' for g in spec_globals])
        self.assertEqual(metadata['generated_include'], 'Core/Generated/source_sprite_sheets/sheet_overrides.asm')
        self.assertEqual(metadata['window_region']['bank'], '0x5D')
        self.assertEqual(metadata['window_region']['start'], '0x5DFC00')
        self.assertEqual(metadata['window_region']['pc_start'], '0x2EFC00')
        self.assertIn('0xE3', metadata['world_sheet_ids']['0'])
        self.assertIn('0xF7', metadata['world_sheet_ids']['1'])
        self.assertIn('0xEB', metadata['world_sheet_ids']['2'])
        self.assertIn('0xDF', metadata['world_sheet_ids']['3'])
        self.assertFalse(hasattr(sheets, 'D4_SPEC'))

    def test_window_overlap_policy_rejects_neighbor_and_foreign_emissions(self):
        module_path=ROOT/'Scripts/Build/check_zscream_overlap.py'
        spec=importlib.util.spec_from_file_location('d4_overlap',module_path)
        overlap=importlib.util.module_from_spec(spec);spec.loader.exec_module(overlap)
        owner='Core/Generated/source_sprite_sheets/sheet_overrides.asm'
        def allowed(source,pc):
            return any(source==s and begin<=pc<=end for s,begin,end in overlap.OWNED_REGIONS)
        for row in (0x82,0xA6,0xAB,0xAC,0xB3,0xB6,0xBA,0xD7):
            for table in (0x11FD00,0x11FE00,0x11FF00):
                self.assertTrue(allowed(owner,table+row))
        for table in (0x2EFC00, 0x2EFCA0, 0x2EFD40):
            self.assertTrue(allowed(owner, table + 3 * 32 + (0xDF - 0xDF)))
            self.assertTrue(allowed(owner, table + 2 * 32 + (0xEB - 0xDF)))
            self.assertTrue(allowed(owner, table + 0 * 32 + (0xFA - 0xDF)))
        self.assertFalse(allowed('Sprites/Bosses/d4_pressure_warden.asm', 0x2EFC00))
        kit_owner='Dungeons/Data/kits/kits.asm'
        for row in (0xEA,0xEB,0xF0,0xF1,0xF2,0xF5,0xF6,0xF7,0xF8,0xF9,0xFA,0xFB,0xFC):
            for table in (0x2EFC00,0x2EFCA0,0x2EFD40):
                self.assertFalse(allowed(kit_owner, table + 3 * 32 + (row - 0xDF)))
        for row in (0xF3,0xF4,0xFD,0xFE):
            for table in (0x2EFC00,0x2EFCA0,0x2EFD40):
                self.assertTrue(allowed(kit_owner, table + 3 * 32 + (row - 0xDF)))
        import gen_wall_profiles
        self.assertEqual(gen_wall_profiles.KIT_SHEETS,set(range(0xF3,0xFF))-{0xF5,0xF6,0xF7,0xF8,0xF9,0xFA,0xFB,0xFC})
        kits_dir=self.root/'kits';kits_dir.mkdir(exist_ok=True)
        for bad_sheet in ('0xEA','0xEB','0xF0','0xF1','0xF2','0xF5'):
            (kits_dir/'bad.kit.json').write_text(json.dumps({
                'kit':'bad','verdict':'partial','profile':'p',
                'private_row':'0x19','base_blockset':'0x0B',
                'sheets':[{'slot':3,'sheet':bad_sheet,'copy_of':'0x0B','source':'s.txt','decoded_sha256':'0'*64}],
            }))
            with mock.patch.object(gen_wall_profiles,'KITS_DIR',kits_dir), \
                 self.assertRaisesRegex(SystemExit,r'is not an available wall-kit row \(\$F3-\$FE excluding Sky \$F5\)'):
                gen_wall_profiles.load_kits()

    def test_manifest_integration_keeps_strict_yaze_keys_and_portable_paths(self):
        from test_generate_hack_manifest import ManifestFixture
        from generate_hack_manifest import generate_manifest
        fixture=ManifestFixture();self.addCleanup(fixture.close)
        fixture.write_text('Oracle_main.asm','')
        fixture.write_text('Data/graphics/source_sprite_sheets.json',self.spec_path.read_text())
        rom=fixture.write_dev_rom()
        manifest=generate_manifest(fixture.root,dev_rom_path=rom,manifest_root=fixture.root.parent)
        graphics=manifest['graphics_sheet_regions']
        self.assertEqual(set(graphics),{'description','allocation_regions','reserved_sheets'})
        self.assertIn('0xD7',graphics['reserved_sheets']);self.assertNotIn('0x64',graphics['reserved_sheets'])
        self.assertEqual(manifest['source_sprite_sheets']['spec'],fixture.root.name+'/Data/graphics/source_sprite_sheets.json')

    def test_generated_pointer_manifest_leaves_neighbor_sheets_editable(self):
        from test_generate_hack_manifest import ManifestFixture
        from generate_hack_manifest import generate_manifest
        fixture=ManifestFixture();self.addCleanup(fixture.close)
        include='Core/Generated/source_sprite_sheets/sheet_overrides.asm'
        fixture.write_text('Oracle_main.asm',f'incsrc "{include}"\n')
        _,items=sheets.build(self.spec_path,self.base)
        fixture.write_text(include,sheets.asm_text(items))
        manifest=generate_manifest(fixture.root,dev_rom_path=fixture.write_dev_rom())
        self.assertFalse(manifest['protected_regions']['exact'])
        # Pointer rows live in relocated arrays in bank $23, which asm ownership covers.
        bank=next(b for b in manifest['owned_banks']['banks'] if b['bank']=='0x23')
        starts={int(r['start'],16) for r in bank['regions']}
        for table in (sheets.NEW_BANK,sheets.NEW_HIGH,sheets.NEW_LOW):
            self.assertIn(table+0xD7,starts)
            for neighbor in (0xD8,0xD9):
                self.assertNotIn(table+neighbor,starts,f'Follower sheet ${neighbor:02X} pointer is protected')

    def test_new_globals_survive_generated_include_without_legacy_pointer(self):
        # Synthetic artwork only; no production ID or payload interval is allocated.
        legacy = dict(self.spec['sheets'][0])
        self.spec['sheets'] = [dict(legacy, sprite_sheet=hex(g-0x73)) for g in (0xD7,0xB3,0xB6,0xBA,0x96)]
        self.write_spec()
        _, old_items = sheets.build(self.spec_path, self.base)
        self.spec['schema_version'] = 2
        for g, ws in ((0xDF, [3]), (0xFE, [0, 2])):
            self.spec['sheets'].append(dict(global_sheet=hex(g), worlds=ws, source='sheet.txt',
                decoded_sha256=hashlib.sha256(self.raw).hexdigest(), why='synthetic source preservation vector'))
        self.write_spec()
        self.reservation_root()
        original_ptr = sheets.ptr
        def legacy_only(rom, g):
            self.assertLess(g, 0xDF, 'new sheet queried a nonexistent legacy pointer')
            return original_ptr(rom, g)
        with mock.patch.object(sheets, 'ptr', side_effect=legacy_only):
            _, items = sheets.build(self.spec_path, self.base, self.root, rom_role='editable_base')
        self.assertEqual(old_items, items[:len(old_items)])
        outputs = sheets.generated_files(items)
        out = self.root/'generated'
        sheets.write_outputs(out, outputs, [self.spec_path, self.base, self.root/'sheet.txt'])
        _, rebuilt = sheets.build(self.spec_path, self.base, self.root, rom_role='editable_base')
        self.assertEqual(outputs, sheets.generated_files(rebuilt))
        for name, payload in outputs.items():
            self.assertEqual((out/name).read_bytes(), payload)
        include = outputs[Path('sheet_overrides.asm')].decode()
        for item in items:
            if not item['new']:
                self.assertIn(f'org ${sheets.NEW_BANK+item["g"]:06X}', include)
            else:
                for w in item['worlds']:
                    idx = w * sheets.WINDOW_COUNT + (item['g'] - sheets.WINDOW_BASE)
                    self.assertIn(f'org ${sheets.WINDOW_BANK+idx:06X}', include)
            self.assertEqual(lz2.decompress(item['stream'], max_output=0x600)[0], self.raw)
        # The normal build checks tracked output and includes it after initialization.
        main = (ROOT/'Oracle_main.asm').read_text()
        self.assertLess(main.index('incsrc "Core/gfx_sheet_table.asm"'),
                        main.index('incsrc "Core/Generated/source_sprite_sheets/sheet_overrides.asm"'))
        wrapper = (ROOT/'Scripts/Build/build_rom.sh').read_text()
        self.assertIn('--check --respect-flags', wrapper)
        self.assertEqual(self.base.read_bytes(), self.rom)

    def test_new_globals_pack_in_bank_47_and_legacy_stays_in_bank_40(self):
        def new(g, worlds):
            return dict(global_sheet=hex(g), worlds=worlds, source='sheet.txt',
                        decoded_sha256=hashlib.sha256(self.raw).hexdigest(), why='synthetic bank $47 vector')
        # Legacy-only output never writes bank $47, so ordinary builds keep their size.
        _, legacy = sheets.build(self.spec_path, self.base)
        include = sheets.generated_files(legacy)[Path('sheet_overrides.asm')].decode()
        self.assertNotIn('$478000', include)
        self.assertEqual(sorted(map(str, sheets.generated_files(legacy))), ['sheet_overrides.asm', 'sheets/spr64.bin'])
        self.spec['schema_version'] = 2
        self.spec['sheets'] += [new(0xDF, [0]), new(0xFE, [3])]; self.write_spec()
        _, items = sheets.build(self.spec_path, self.base)
        self.assertEqual(items[:1], legacy)
        self.assertEqual([i['snes'] for i in items[1:]], [0x478000, 0x478000+len(items[1]['stream'])])
        files = sheets.generated_files(items)
        self.assertIn(Path('sheets/gDF.bin'), files); self.assertIn(Path('sheets/gFE.bin'), files)
        include = files[Path('sheet_overrides.asm')].decode()
        self.assertIn('org $478000\nSourceGlobalSheet_DF: incbin "sheets/gDF.bin"\nSourceGlobalSheet_FE: incbin "sheets/gFE.bin"', include)
        for item in items[1:]:
            for w in item['worlds']:
                idx = w * sheets.WINDOW_COUNT + (item['g'] - sheets.WINDOW_BASE)
                self.assertIn(f'org ${sheets.WINDOW_BANK+idx:06X} ; @hook module=Core kind=data protected_size=1\n  db $C7', include)
            self.assertEqual(lz2.decompress(item['stream'], max_output=0x600), (self.raw, len(item['stream'])))
        self.assertNotIn(f'${sheets.NEW_BANK+0xFF:06X}', include)

    def test_bank_47_capacity_occupancy_and_owner_refused(self):
        self.spec.update(schema_version=2, encoding='stored')
        stream_size = len(lz2.stored(self.raw))
        fit = ((sheets.D4_FRAME_START - sheets.GLOBAL_START) // stream_size
               + (sheets.GLOBAL_START + sheets.GLOBAL_CAPACITY - sheets.D4_FRAME_END) // stream_size)
        self.assertLess(fit, 0xFE-0xDF+1, 'stored 3bpp sheets must not all fit one bank')
        def globals_(n):
            return [dict(global_sheet=hex(0xDF+i), worlds=[3], source='sheet.txt', decoded_sha256=hashlib.sha256(self.raw).hexdigest(),
                         why='synthetic') for i in range(n)]
        self.spec['sheets'] = globals_(fit); self.write_spec()
        _, items = sheets.build(self.spec_path, self.base)
        self.assertLessEqual(items[-1]['snes']+len(items[-1]['stream']), 0x480000)
        # Next sheet cleanly overflows into Bank $44 ($448000) without shifting Bank $47!
        self.spec['sheets'] = globals_(fit+1); self.write_spec()
        _, ovf_items = sheets.build(self.spec_path, self.base)
        self.assertEqual(ovf_items[:fit], items)
        self.assertEqual(ovf_items[-1]['snes'], sheets.GLOBAL_OVERFLOW_START)
        include = sheets.asm_text(ovf_items)
        self.assertIn('org $448000', include)
        self.assertIn('assert pc() <= $44E000', include)
        self.assertIn('db $C4', include)
        self.reservation_root(); sheets.validate_reservation(self.root, self.rom)
        # Wall profile selector owning $44E000..$44FFFF is permitted cleanly.
        (self.root/'Dungeons').mkdir(parents=True)
        (self.root/'Dungeons/wall_profile_selector.asm').write_text('org $44E000\n')
        (self.root/'Oracle_main.asm').write_text('incsrc "Overworld/world_map.asm"\nincsrc "Dungeons/wall_profile_selector.asm"\n')
        sheets.validate_reservation(self.root, self.rom)
        # Wall profile selector crossing into $448000..$44DFFF is refused cleanly.
        (self.root/'Dungeons/wall_profile_selector.asm').write_text('org $449000\n')
        with self.assertRaisesRegex(ValueError, 'owns bank \\$44 overflow slot'):
            sheets.validate_reservation(self.root, self.rom)
        (self.root/'Dungeons/wall_profile_selector.asm').write_text('org $44E000\n')
        extended = self.rom+bytearray(0x80000); extended[0x238010] = 1
        with self.assertRaisesRegex(ValueError, 'bank \\$47 is occupied'):
            sheets.validate_reservation(self.root, extended)
        extended_44 = self.rom+bytearray(0x28000); extended_44[0x220010] = 1
        with self.assertRaisesRegex(ValueError, 'overflow bank \\$44 slot is occupied'):
            sheets.validate_reservation(self.root, extended_44)
        extended_43 = self.rom+bytearray(0x28000); extended_43[0x21A000] = 1
        with self.assertRaisesRegex(ValueError, 'overflow bank \\$43 slot is occupied'):
            sheets.validate_reservation(self.root, extended_43)
        (self.root/'Overworld/world_map.asm').write_text('org $408000\norg $C7C000\n')
        with self.assertRaisesRegex(ValueError, 'owns bank \\$47'):
            sheets.validate_reservation(self.root, self.rom)
        (self.root/'Overworld/world_map.asm').write_text('org $408000\norg $C49000\n')
        with self.assertRaisesRegex(ValueError, 'owns bank \\$44 overflow slot'):
            sheets.validate_reservation(self.root, self.rom)

    def test_new_global_schema_guards_and_unsupported_roles(self):
        new = dict(global_sheet='0xDF', worlds=[3], source='sheet.txt',
                   decoded_sha256=hashlib.sha256(self.raw).hexdigest(), why='synthetic')
        self.spec['schema_version'] = 2
        self.spec['sheets'] = [new]
        self.write_spec()
        for role in ('compiled_rom', 'development_editor', 'unknown'):
            with self.subTest(role=role), self.assertRaisesRegex(ValueError, 'editable_base role'):
                sheets.build(self.spec_path, self.base, rom_role=role)
            with self.assertRaisesRegex(ValueError, 'provenance only'):
                sheets.source_metadata(self.root, rom_role=role)
        for g in ('0xDE', '0xFF'):
            self.spec['sheets'] = [dict(new, global_sheet=g)]; self.write_spec()
            with self.assertRaisesRegex(ValueError, 'DF-.*FE'):
                sheets.build(self.spec_path, self.base)
        for bad_worlds in ([], [5], [-1], [0, 0]):
            self.spec['sheets'] = [dict(new, worlds=bad_worlds)]; self.write_spec()
            with self.assertRaisesRegex(ValueError, 'world IDs'):
                sheets.build(self.spec_path, self.base)
        no_worlds = dict(new)
        no_worlds.pop('worlds')
        self.spec['sheets'] = [no_worlds]; self.write_spec()
        with self.assertRaisesRegex(ValueError, 'invalid new global sheet keys'):
            sheets.build(self.spec_path, self.base)
        # Same global sheet ID across disjoint worlds is permitted; overlap in a world fails.
        grid_a = [[1] * 128 for _ in range(32)]
        grid_b = [[2] * 128 for _ in range(32)]
        raw_a = codec.grid_to_sheet(grid_a)
        raw_b = codec.grid_to_sheet(grid_b)
        (self.root / 'sheet_a.txt').write_text(codec.grid_to_text(grid_a))
        (self.root / 'sheet_b.txt').write_text(codec.grid_to_text(grid_b))
        self.spec['sheets'] = [
            dict(global_sheet='0xF7', worlds=[2, 3], source='sheet_b.txt',
                 decoded_sha256=hashlib.sha256(raw_b).hexdigest(), why='Sky Loomi NPC'),
            dict(global_sheet='0xF7', worlds=[1], source='sheet_a.txt',
                 decoded_sha256=hashlib.sha256(raw_a).hexdigest(), why='DW windmill'),
        ]
        self.write_spec()
        _, disjoint_items = sheets.build(self.spec_path, self.base)
        disjoint_files = sheets.generated_files(disjoint_items)
        self.assertIn(Path('sheets/gF7_w1.bin'), disjoint_files)
        self.assertIn(Path('sheets/gF7_w23.bin'), disjoint_files)
        self.assertEqual(lz2.decompress(disjoint_files[Path('sheets/gF7_w1.bin')], max_output=0x600)[0], raw_a)
        self.assertEqual(lz2.decompress(disjoint_files[Path('sheets/gF7_w23.bin')], max_output=0x600)[0], raw_b)
        disjoint_asm = disjoint_files[Path('sheet_overrides.asm')].decode()
        self.assertIn('SourceGlobalSheet_F7_w1: incbin "sheets/gF7_w1.bin"', disjoint_asm)
        self.assertIn('SourceGlobalSheet_F7_w23: incbin "sheets/gF7_w23.bin"', disjoint_asm)
        for w in (1, 2, 3):
            idx = w * sheets.WINDOW_COUNT + (0xF7 - sheets.WINDOW_BASE)
            self.assertIn(f'org ${sheets.WINDOW_BANK+idx:06X}', disjoint_asm)
        self.spec['sheets'] = [dict(new, worlds=[0, 2]), dict(new, worlds=[2])]; self.write_spec()
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            sheets.build(self.spec_path, self.base)
        self.spec['sheets'] = [dict(new, decoded_sha256='0'*64)]; self.write_spec()
        with self.assertRaisesRegex(ValueError, 'decoded source changed'):
            sheets.build(self.spec_path, self.base)
        self.spec['sheets'] = [dict(new), dict(new)]; self.write_spec()
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            sheets.build(self.spec_path, self.base)
        self.spec['sheets'] = [dict(new, source='../outside.txt')]; self.write_spec()
        with self.assertRaisesRegex(ValueError, 'inside'):
            sheets.build(self.spec_path, self.base)
        self.spec['schema_version'] = 1; self.spec['sheets'] = [new]; self.write_spec()
        with self.assertRaisesRegex(ValueError, 'schema 2'):
            sheets.build(self.spec_path, self.base)

    def test_d4_streams_skip_frame_records_without_moving_prior_streams(self):
        self.spec.update(schema_version=2, encoding='stored')
        count=(sheets.D4_FRAME_START-sheets.GLOBAL_START)//len(lz2.stored(self.raw))
        self.spec['sheets']=[dict(global_sheet=hex(0xDF+i),worlds=[3],source='sheet.txt',
            decoded_sha256=hashlib.sha256(self.raw).hexdigest(),why='D4 boundary vector') for i in range(count)]
        self.spec_path=self.root/sheets.SPEC.name;self.write_spec()
        _,items=sheets.build(self.spec_path,self.base)
        self.assertLessEqual(items[-1]['snes']+len(items[-1]['stream']),sheets.D4_FRAME_START)
        prior=items
        self.spec['sheets'].append(dict(self.spec['sheets'][-1],global_sheet=hex(0xDF+count)));self.write_spec()
        _,items=sheets.build(self.spec_path,self.base)
        self.assertEqual(items[:-1],prior)
        self.assertEqual(items[-1]['snes'],sheets.D4_FRAME_END)
        include=sheets.asm_text(items)
        self.assertIn(f'org ${sheets.D4_FRAME_END:06X}\nSourceGlobalSheet_{items[-1]["g"]:02X}:',include)
        self.assertIn(f'  db ${(items[-1]["snes"] >> 8) & 255:02X}',include)

    def test_d4_reserved_gap_and_final_bank_capacity_are_both_preserved(self):
        self.spec.update(schema_version=2,encoding='stored')
        legacy = self.spec['sheets'][0]
        stream_size=len(lz2.stored(self.raw))
        before=(sheets.D4_FRAME_START-sheets.GLOBAL_START)//stream_size
        after=(sheets.GLOBAL_START+sheets.GLOBAL_CAPACITY-sheets.D4_FRAME_END)//stream_size
        self.spec['sheets']=[dict(global_sheet=hex(0xDF+i),worlds=[3],source='sheet.txt',
            decoded_sha256=hashlib.sha256(self.raw).hexdigest(),why='D4 full-bank vector')
            for i in range(before+after)]
        self.spec_path=self.root/sheets.SPEC.name;self.write_spec()
        _,items=sheets.build(self.spec_path,self.base)
        for item in items:
            self.assertFalse(item['snes'] < sheets.D4_FRAME_END and
                             item['snes']+len(item['stream']) > sheets.D4_FRAME_START)
        self.assertLessEqual(items[-1]['snes']+len(items[-1]['stream']),
                             sheets.GLOBAL_START+sheets.GLOBAL_CAPACITY)
        self.spec['sheets'].append(dict(self.spec['sheets'][-1],
                                        global_sheet=hex(0xDF+before+after)))
        self.write_spec()
        _, ovf_items = sheets.build(self.spec_path, self.base)
        self.assertEqual(ovf_items[-1]['snes'], sheets.GLOBAL_OVERFLOW_START)
        # Spill beyond $47/$44 shares the $40 reservation with legacy streams.
        with mock.patch.object(sheets, 'GLOBAL_OVERFLOW_CAPACITY', stream_size):
            rows = self.spec['sheets']
            spill_count = (sheets.CAPACITY - stream_size) // stream_size
            for _ in range(spill_count):
                rows.append(dict(rows[-1], global_sheet=hex(0xDF + len(rows))))
            self.spec['sheets'] = [legacy, *rows]
            self.write_spec()
            _, packed = sheets.build(self.spec_path, self.base)
            self.assertEqual(packed[0]['snes'], sheets.START)
            self.assertEqual(packed[1:len(ovf_items) + 1], ovf_items)
            for i, item in enumerate(packed[-spill_count:], 1):
                self.assertEqual(item['snes'], sheets.START + sheets.CAPACITY - i * stream_size)
                self.assertGreaterEqual(item['snes'], sheets.START + stream_size)
                self.assertIn(f'org ${item["snes"]:06X}', sheets.asm_text(packed))
            rows.append(dict(rows[-1], global_sheet=hex(0xDF + len(rows))))
            self.spec['sheets'] = [legacy, *rows]
            self.write_spec()
            _, expanded = sheets.build(self.spec_path, self.base)
            self.assertEqual(expanded[:-1], packed)
            self.assertEqual(expanded[-1]['snes'], sheets.MENU_BANK_SPILL_START)
            self.assertIn('org $43A000', sheets.asm_text(expanded))
            self.assertIn('assert pc() <= $43E000', sheets.asm_text(expanded))
            with mock.patch.object(sheets, 'MENU_BANK_SPILL_CAPACITY', stream_size - 1):
                _, extra = sheets.build(self.spec_path, self.base)
                self.assertEqual(extra[-1]['snes'], sheets.EXTRA_SPILL_SLOTS[0][0])
                self.assertIn('org $69B000', sheets.asm_text(extra))
                self.assertIn('assert pc() <= $69C000', sheets.asm_text(extra))
                with mock.patch.object(sheets, 'EXTRA_SPILL_SLOTS', ()):
                    with self.assertRaisesRegex(ValueError, 'spill are full'):
                        sheets.build(self.spec_path, self.base)
            self.spec['sheets'] = [*rows, legacy]
            self.write_spec()
            with self.assertRaisesRegex(ValueError, 'source sprite sheet allocation is full'):
                sheets.build(self.spec_path, self.base)

    def test_flagged_d4_stream_can_jump_gap_without_changing_unflagged_output(self):
        self.spec.update(schema_version=2,encoding='stored')
        count=(sheets.D4_FRAME_START-sheets.GLOBAL_START)//len(lz2.stored(self.raw))
        entry=dict(source='sheet.txt',worlds=[3],decoded_sha256=hashlib.sha256(self.raw).hexdigest(),why='D4 flagged vector')
        self.spec['sheets']=[dict(entry,global_sheet=hex(0xDF+i)) for i in range(count)]
        self.spec_path=self.root/sheets.SPEC.name;self.write_spec()
        _,prior=sheets.build(self.spec_path,self.base)
        self.spec['sheets'].append(dict(entry,global_sheet='0xFE',flag='ENABLE_SKY_ROOM_SKY'))
        self.write_spec()
        _,items=sheets.build(self.spec_path,self.base)
        self.assertEqual(items[:-1],prior)
        self.assertEqual(items[-1]['snes'],sheets.D4_FRAME_END)
        self.assertIn('if !ENABLE_SKY_ROOM_SKY\n  org $47D000',sheets.asm_text(items))

    def test_frame_source_copies_exactly_and_check_detects_change(self):
        _,items=sheets.build(self.spec_path,self.base)
        frame_source=(ROOT/'Data/graphics/d4_zora/frames.asm').read_bytes()
        files=sheets.generated_files(items,frame_source)
        self.assertEqual(files[Path('frame_tables.asm')],frame_source)
        out=self.root/'generated';sheets.write_outputs(out,files,[self.base,self.spec_path])
        self.assertEqual((out/'frame_tables.asm').read_bytes(),frame_source)
        self.assertEqual(sheets.generated_files(items),{k:v for k,v in files.items() if k!=Path('frame_tables.asm')})
        argv=['sheet_overrides.py',str(ROOT/sheets.SPEC),'--root',str(ROOT),
              '--base-rom',str(self.base),'--out-dir',str(out),'--check']
        with mock.patch.object(sys,'argv',argv),mock.patch.object(sheets,'build',return_value=(self.spec,items)):
            self.assertEqual(sheets.main(),0)
            (out/'frame_tables.asm').write_bytes(frame_source+b'; stale\n')
            self.assertEqual(sheets.main(),1)

    def test_actual_build_guard_refuses_wrong_or_truncated_base_before_output(self):
        # Real build wrapper/receipt/guard in a portable disposable repository.
        for directory in ('Scripts/Build','Scripts/Generate','Config','Util','Data/graphics','Roms'):
            (self.root/directory).mkdir(parents=True,exist_ok=True)
        for name in ('build_rom.sh','build_checks.sh','z3ed_locator.sh','build_receipt.py'):
            shutil.copy2(ROOT/'Scripts/Build'/name,self.root/'Scripts/Build'/name)
        for path in GEN.glob('*.py'):shutil.copy2(path,self.root/'Scripts/Generate'/path.name)
        (self.root/'Oracle_main.asm').write_text('')
        self.reservation_root()
        (self.root/'Util/macros.asm').write_text('!ENABLE_SOURCE_SPRITE_SHEETS = 1\n')
        (self.root/'Config/feature_flags.asm').write_text('!ENABLE_SOURCE_SPRITE_SHEETS = 1\n')
        (self.root/'Data/graphics/source_sprite_sheets.json').write_text(self.spec_path.read_text())
        shutil.copy2(self.root/'sheet.txt',self.root/'Data/graphics/sheet.txt')
        output=self.root/'Roms/oos168x.sfc';output.write_bytes(b'PREVIOUS_OUTPUT')
        for data in (bytes(1), bytes(self.rom[:0x10002])+b'X'+bytes(self.rom[0x10003:])):
            base=self.root/'Roms/oos168.sfc';base.write_bytes(data)
            env=os.environ.copy();env.pop('OOS_BUILD_RECEIPT',None);env.pop('OOS_REQUIRE_CHECKS',None);env.pop('OOS_BASE_ROM',None)
            result=subprocess.run(['bash',str(self.root/'Scripts/Build/build_rom.sh'),'168'],env=env,capture_output=True,text=True)
            self.assertNotEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertEqual(output.read_bytes(),b'PREVIOUS_OUTPUT')
            receipt=json.loads((self.root/'Roms/oos168x.build.json').read_text())
            checks={item['name']:item for item in receipt['checks']}
            self.assertEqual(checks['source_sprite_sheets']['status'],'failed')
            self.assertIn('need an unheadered' if len(data)==1 else 'base sheet changed',result.stderr)
            self.assertEqual(base.read_bytes(),data)

    def test_world2_unflagged_precedence_rule_and_live_spec(self):
        # Current repository spec must satisfy World-2 ordering
        live_spec = sheets.read_spec(ROOT / sheets.SPEC)
        self.assertTrue(live_spec['sheets'])

        sha = hashlib.sha256(self.raw).hexdigest()
        # World-2 entry before World-0/1 entry passes
        self.spec.update(schema_version=2, sheets=[
            dict(global_sheet='0xF3', worlds=[2], source='sheet.txt', decoded_sha256=sha, why='world 2 first'),
            dict(global_sheet='0xF3', worlds=[0, 1], source='sheet.txt', decoded_sha256=sha, why='lw/dw second'),
        ])
        self.write_spec()
        self.assertEqual(len(sheets.read_spec(self.spec_path)['sheets']), 2)

        # Unflagged non-World-2 entry before unflagged World-2 entry fails cleanly
        self.spec['sheets'] = [
            dict(global_sheet='0xF3', worlds=[0, 1], source='sheet.txt', decoded_sha256=sha, why='lw/dw first'),
            dict(global_sheet='0xF3', worlds=[2], source='sheet.txt', decoded_sha256=sha, why='world 2 second'),
        ]
        self.write_spec()
        with self.assertRaisesRegex(ValueError, r'unflagged world-2 entry must precede non-world-2 entries'):
            sheets.read_spec(self.spec_path)

        # Flagged variants are unaffected by the unflagged World-2 precedence rule
        self.spec['sheets'] = [
            dict(global_sheet='0xF3', worlds=[0], source='sheet.txt', decoded_sha256=sha, why='lw unflagged'),
            dict(global_sheet='0xF3', worlds=[2], flag='ENABLE_LYRA_ALT', source='sheet.txt', decoded_sha256=sha, why='flagged w2'),
        ]
        self.write_spec()
        self.assertEqual(len(sheets.read_spec(self.spec_path)['sheets']), 2)

    def test_emits_pushpc_org_override_marker(self):
        _, items = sheets.build(self.spec_path, self.base)
        source = sheets.asm_text(items)
        lines = source.splitlines()
        self.assertIn('pushpc ; @org-override', lines)
        self.assertEqual(lines.count('pushpc'), 0)
        self.assertEqual(lines[-1], 'pullpc')


if __name__=='__main__':unittest.main()
