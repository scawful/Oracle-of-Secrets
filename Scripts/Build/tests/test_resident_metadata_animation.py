"""Resident preview metadata: animation slots and frames bind to compiler indices."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import area_graphics_transfers as T


def _chr(indices):
    """Encode 64 palette indices (row-major) as one SNES 4bpp character."""
    raw = bytearray(32)
    for y in range(8):
        for x in range(8):
            value = indices[y * 8 + x]
            for plane in range(4):
                if value >> plane & 1:
                    raw[16 * (plane // 2) + 2 * y + plane % 2] |= 0x80 >> x
    return bytes(raw)


class ResidentMetadataAnimationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.code = root / 'code'
        self.code.mkdir()
        (root / 'project.yaze').write_text('[files]\noverworld_graphics_preview=preview.json\n')
        self.preview = root / 'preview.json'
        self.meta = root / 'meta.json'
        self.preview.write_text(json.dumps({'areas': [dict(
            compile_resident=True, metadata_path='meta.json', parent_map=0xA0,
            compile_palette_indices=[])]}))

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, animation):
        self.meta.write_text(json.dumps(dict(palette=[], display_words={}, animation=animation)))

    def test_frames_decode_to_row_major_indices(self):
        frames = [[(i + f) % 16 for i in range(64)] for f in range(3)]
        second = [[15 - (i % 16) for i in range(64)]] * 3
        payloads = [(_chr(frames[f]) + _chr(second[f])).hex() for f in range(3)]
        self.write(dict(slots=[448, 479], frame_payloads=payloads))
        chars = T.resident_metadata(self.code)[0xA0]['animation_chars']
        self.assertEqual(sorted(chars), [448, 479])
        self.assertEqual(chars[448], tuple(bytes(frame) for frame in frames))
        self.assertEqual(chars[479], tuple(bytes(frame) for frame in second))

    def test_dict_payloads_and_missing_animation(self):
        payload = dict(payload_hex=_chr([1] * 64).hex())
        self.write(dict(slots=[450], frame_payloads=[payload] * 3))
        self.assertEqual(T.resident_metadata(self.code)[0xA0]['animation_chars'][450], (bytes([1] * 64),) * 3)
        self.meta.write_text(json.dumps(dict(palette=[], display_words={})))
        self.assertEqual(T.resident_metadata(self.code)[0xA0]['animation_chars'], {})

    def test_refuses_invalid_animation(self):
        one = _chr([2] * 64).hex()
        for animation, message in (
                (dict(slots=[447], frame_payloads=[one] * 3), 'slots'),
                (dict(slots=[480], frame_payloads=[one] * 3), 'slots'),
                (dict(slots=[448, 448], frame_payloads=[one * 2] * 3), 'slots'),
                (dict(slots=[448], frame_payloads=[one] * 2), 'frame count'),
                (dict(slots=[448], frame_payloads=[one] * 4), 'frame count'),
                (dict(slots=[448, 449], frame_payloads=[one] * 3), 'payload size')):
            with self.subTest(animation=animation):
                self.write(animation)
                with self.assertRaisesRegex(ValueError, message):
                    T.resident_metadata(self.code)


if __name__ == '__main__':
    unittest.main()
