"""Read-only verification of the assembled Castle OBJ sheet and DMA map.

Set OOS_CASTLE_TEST_ROM to the private build, with its adjacent .sym file.
"""
import json
import os
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
ASSET = ROOT / "Data/graphics/enemies/castle"
ROM = os.environ.get("OOS_CASTLE_TEST_ROM")


@unittest.skipUnless(ROM, "Requires a private compiled Castle cartridge")
class CastleDarknutPack(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(ROM)
        cls.rom = path.read_bytes()
        cls.labels = {}
        for line in path.with_suffix(".sym").read_text().splitlines():
            match = re.match(r"([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4}) Oracle_CastleFull_(\w+)$", line)
            if match:
                bank, addr, label = match.groups()
                cls.labels[label] = ((int(bank, 16) & 127) << 15) | (int(addr, 16) & 32767)
        cls.layout = json.loads((ASSET / "layout.json").read_text())
        cls.art = (ASSET / "sheet.bin").read_bytes()

    def data(self, symbol, length):
        start = self.labels[symbol]
        return self.rom[start:start + length]

    def words(self, symbol, n):
        raw = self.data(symbol, n * 2)
        return [int.from_bytes(raw[i:i+2], "little") for i in range(0, n * 2, 2)]

    def test_palette_bytes(self):
        self.assertEqual(self.data("Colors", 32), (ASSET / "colors.pal").read_bytes())

    def test_dma_spans_match_all_three_windows(self):
        protect = set(self.layout["protected_chr"])
        sp = [self.words(name, 12) for name in ("Offset", "Dst", "Len", "Dst2", "Len2")]
        maps = []
        for window, bases in enumerate(self.layout["windows"]):
            allowed = {base + offset for base in bases for offset in (0, 1, 16, 17)}
            self.assertTrue(allowed.isdisjoint(protect))
            self.assertTrue(all(s.isdisjoint(allowed) for s in maps))
            maps.append(allowed)
            for pose, placements in enumerate(self.layout["window_layouts"][window]):
                with self.subTest(window=window, pose=placements["name"]):
                    art = self.data("Art" + str(pose), 896)
                    readback = {}
                    for stage in range(window * 4, window * 4 + 4):
                        offset, dst, n, dst2, n2 = (values[stage] for values in sp)
                        self.assertLessEqual(n + n2, 256)
                        for ptr, addr, size in ((offset, dst, n), (offset + n, dst2, n2)):
                            if size == 0:
                                continue
                            self.assertEqual((addr % 16, ptr % 32, size % 32), (0, 0, 0))
                            self.assertLessEqual(ptr + size, len(art))
                            for i in range(0, size, 32):
                                tile = ((addr - 0x5000) >> 4) + i // 32
                                self.assertNotIn(tile, readback)
                                readback[tile] = art[ptr+i:ptr+i+32]
                    self.assertEqual(set(readback), allowed)
                    expected = {dst: self.art[src*32:src*32+32]
                                for chunk in placements["chunks"] for src, dst in chunk}
                    for dst in allowed:
                        self.assertEqual(readback[dst], expected.get(dst, bytes(32)), dst)

    def test_oam_capacity_layout_and_flip(self):
        counts = self.data("Count", 14)
        sizes = self.data("Size", 112)
        left = self.words("DX", 112)
        right = self.words("FlipDX", 112)
        for pose, layout in enumerate(self.layout["poses"]):
            self.assertLessEqual(counts[pose] // 4 + 1, 8)  # includes the native shadow
            self.assertEqual(counts[pose], len(layout["objects"]) * 4)
            for i, (_, _, size) in enumerate(layout["objects"], pose * 8):
                self.assertEqual(sizes[i], 2 if size == 16 else 0)
                self.assertEqual((left[i] + right[i] + size) & 0xFFFF, 16)
            for w, window in enumerate(self.layout["window_layouts"]):
                self.assertEqual(list(self.data("Chr" + str(w), 112)[pose*8:pose*8+counts[pose]//4]),
                                 window[pose]["chr"])
