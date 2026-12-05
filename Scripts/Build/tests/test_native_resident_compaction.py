"""Exact source reconstruction through the existing static transfer format."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import special_overworld_resources as R
import special_overworld_resident_abi as A

class CompactionTest(unittest.TestCase):
    def test_shared_runs_reconstruct_both_native_destinations(self):
        first = b''.join(bytes([n]) * 32 for n in range(80))
        second = first[64:2304] + bytes([200]) * 64
        blobs = [A._native_blob(first, 'LyraResidentArea_A0_Static', 'static_chr'),
                 A._native_blob(second, 'LyraResidentArea_A2_Static', 'static_chr')]
        plan = dict(blobs=blobs, areas=[dict(parent_map_id=parent,
            static_label=blob['label'], static_runs=A._native_static_runs(blob['byte_count']//32))
            for parent, blob in zip((160,162),blobs)])
        raw = {b['label']:bytes.fromhex(b['payload_hex']) for b in blobs}
        shared, payloads = A._share_static_resources(plan, raw)
        self.assertLess(sum(b['byte_count'] for b in shared['blobs']), len(first)+len(second))
        for before, after in zip(plan['areas'], shared['areas']):
            for field, scale in [('vram_word_address',2),('wram_address',1)]:
                expected, observed = {}, {}
                for run in before['static_runs']:
                    data=raw[before['static_label']][run['source_offset']:run['source_offset']+run['byte_count']]
                    expected.update({run[field]*scale+i:v for i,v in enumerate(data)})
                for run in after['static_runs']:
                    data=payloads[run['resource_id']][run['source_offset']:run['source_offset']+run['byte_count']]
                    for i,value in enumerate(data):
                        address=run[field]*scale+i
                        self.assertNotIn(address,observed)
                        observed[address]=value
                self.assertEqual(expected, observed)
                self.assertEqual({r['native_sheet'] for r in before['static_runs']},
                                 {r['native_sheet'] for r in after['static_runs']})

    def test_all_invariant_frames_use_static_and_zero_animation_extent(self):
        frame=R._payload(bytes([42])*32,tile_count=1,format='snes4bpp')
        area=dict(terrain_plan_ready=True,static_slots=[R.STATIC_SLOTS[0]],
            static_chr=R._payload(bytes(32),tile_count=1,format='snes4bpp'),
            animation=dict(slots=[R.ANIMATED_SLOTS[0]],frame_count=3,frame_payloads=[frame]*3),
            remaps=[dict(target_word=0xA000|R.ANIMATED_SLOTS[0])])
        R._compact_invariant_animation(area)
        self.assertEqual(area['animation']['slots'],[])
        self.assertTrue(all(f['byte_count']==0 for f in area['animation']['frame_payloads']))
        self.assertEqual(area['remaps'][0]['target_word'],0xA000|R.STATIC_SLOTS[1])
        self.assertEqual(bytes.fromhex(area['static_chr']['payload_hex'])[32:],bytes([42])*32)

if __name__=='__main__':unittest.main()
