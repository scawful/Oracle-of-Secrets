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

    def test_canonical_bins_freeze_shared_rows_and_fallback_when_full(self):
        c_shared = frozenset({1, 2, 3})
        c_extra_a = frozenset({4, 5})
        c_extra_b = frozenset({6, 7})
        canon = [frozenset({1, 2, 3, 10, 11})]
        bins_a, assign_a = R._pack_color_sets([c_shared, c_extra_a], canon, freeze_prefix=1)
        bins_b, assign_b = R._pack_color_sets([c_shared, c_extra_b], canon, freeze_prefix=1)
        # Canonical row 0 remains identical & unmutated across both areas
        self.assertEqual(bins_a[0], canon[0])
        self.assertEqual(bins_b[0], canon[0])
        self.assertEqual(assign_a[c_shared], 0)
        self.assertEqual(assign_b[c_shared], 0)
        self.assertEqual(assign_a[c_extra_a], 1)
        self.assertEqual(assign_b[c_extra_b], 1)
        # Overflowing 6 rows returns (None, None) so caller falls back cleanly
        seven_disjoint = [frozenset(range(100 + i * 15, 100 + (i + 1) * 15)) for i in range(6)]
        self.assertEqual(R._pack_color_sets(seven_disjoint, canon, freeze_prefix=1), (None, None))

    def test_order_shared_static_chr_groups_shared_tiles_contiguously(self):
        t_shared = [bytes([i + 1]) * 32 for i in range(4)]
        t_a_only = [bytes([0x10 + i]) * 32 for i in range(3)]
        t_b_only = [bytes([0x20 + i]) * 32 for i in range(3)]
        # Interleave shared and unique tiles so alphabetical order breaks runs
        a_tiles = [t_a_only[0], t_shared[0], t_a_only[1], t_shared[1], t_a_only[2], t_shared[2], t_shared[3]]
        b_tiles = [t_b_only[0], t_shared[0], t_b_only[1], t_shared[1], t_b_only[2], t_shared[2], t_shared[3]]
        def mk_area(pid, tiles):
            slots = list(R.STATIC_SLOTS[:len(tiles)])
            return dict(
                parent_map_id=pid, terrain_plan_ready=True, static_slots=slots,
                static_chr=R._payload(b''.join(tiles), tile_count=len(tiles), format='snes4bpp'),
                remaps=[dict(target_word=0x2800 | s) for s in slots],
            )
        areas = [mk_area(0xA2, a_tiles), mk_area(0xA3, b_tiles)]
        before = [{r['target_word'] & 1023: t for r, t in zip(a['remaps'], ts)}
                  for a, ts in zip(areas, (a_tiles, b_tiles))]
        R._order_shared_static_chr(areas)
        # Shared 4 tiles must land contiguously at indices 0..3 in BOTH areas in identical order
        for a, orig_ts in zip(areas, (a_tiles, b_tiles)):
            raw = bytes.fromhex(a['static_chr']['payload_hex'])
            new_ts = [raw[i:i + 32] for i in range(0, len(raw), 32)]
            self.assertEqual(new_ts[:4], t_shared)
            slot_to_tile = dict(zip(a['static_slots'], new_ts))
            for r, orig_t in zip(a['remaps'], orig_ts):
                self.assertEqual(slot_to_tile[r['target_word'] & 1023], orig_t)

if __name__=='__main__':unittest.main()
