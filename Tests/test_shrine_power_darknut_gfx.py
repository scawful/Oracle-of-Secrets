"""Run the compiled room loader callbacks against both source paths.

OOS_SHRINE_DARKNUT_ROM points to the private build with adjacent symbols.
This fixture executes routines in isolation. It doesn't boot or play the game.
"""
from itertools import product
import os
from pathlib import Path
import unittest

from .test_custom_sprite_death_audit import CompiledPack, EnemyCpuRunner, parse_sym, lorom_pc

ROOT = Path(__file__).resolve().parents[1]
ART = (ROOT / 'Data/graphics/enemies/shrine_power_084_darknut.4bpp').read_bytes()
ROM = os.environ.get('OOS_SHRINE_DARKNUT_ROM')
RUNS = ((0x1c00, 0x000, 0x140), (0x1de0, 0x140, 0x160),
        (0x1e00, 0x160, 0x2a0), (0x1fe0, 0x2a0, 0x2c0))


class OverlayCPU(EnemyCpuRunner):
    def __init__(self, pack):
        super().__init__(pack)
        self.ppu_writes = []

    def _write(self, address, value):
        if 0x2100 <= address < 0x2200:
            self.ppu_writes.append((address, value))
        super()._write(address, value)


@unittest.skipUnless(ROM, 'OOS_SHRINE_DARKNUT_ROM and private symbols required')
class ShrinePowerDarknut(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        labels = parse_sym(Path(ROM).with_suffix('.sym'))
        labels = {name.removeprefix('Oracle_'): address for name, address in labels.items()}
        cls.pack = CompiledPack(Path(ROM).read_bytes(), labels, {})

    def configure(self, r, room, sheet=0x52, set_id=0x5e, world=0, indoors=1):
        for adr, val in ((0x1b, indoors), (0xaa3, set_id), (0x7ec2ff, sheet), (0x7ef3ca, world)):
            r.put(adr, val)
        r.put16(0xa0, room)

    def test_sparse_copy_and_room_gating(self):
        r = OverlayCPU(self.pack)
        self.addCleanup(r.close)
        # Power neighbors, both protected Castle rooms, room-high-byte alias,
        # and same-room controls for the wrong sheet/world/area/set.
        cases = ((0x84,), (0x74,), (0x75,), (0x76,), (0x65,), (0x83,), (0x85,), (0x86,), (0x94,),
                 (0x70,), (0x71,), (0x175,), (0x75, 0x53), (0x75, 0x52, 0x61),
                 (0x75, 0x52, 0x5e, 0x40), (0x75, 0x52, 0x5e, 0, 0),
                 (0x184,), (0x84, 0x53), (0x84, 0x52, 0x61), (0x84, 0x52, 0x5e, 0x40),
                 (0x84, 0x52, 0x5e, 0, 0),
                 (0x185,), (0x85, 0x53), (0x85, 0x52, 0x61), (0x85, 0x52, 0x5e, 0x40),
                 (0x85, 0x52, 0x5e, 0, 0),
                 (0x186,), (0x86, 0x53), (0x86, 0x52, 0x61), (0x86, 0x52, 0x5e, 0x40),
                 (0x86, 0x52, 0x5e, 0, 0))
        for args, brightness in product(cases, (0x80, 0x0f)):
            with self.subTest(args=args, display=brightness):
                r.ram[:] = bytes(len(r.ram))
                self.configure(r, *args)
                r.put(0x13, brightness)
                applies = args in ((0x75,), (0x84,), (0x85,), (0x86,))
                before = bytes((i * 9 + 71) & 0xff for i in range(0x2000))
                r.ram[0x10000:0x12000] = before
                r.ppu_writes.clear()
                r.call_jsl(self.pack.labels['D8Farore_OverlayBuffer'], x=7, a=5)
                expected = bytearray(before)
                if applies:
                    for dest, start, end in RUNS:
                        expected[dest:dest+end-start] = ART[start:end]
                self.assertEqual(r.ppu_writes, [])
                self.assertEqual(r.ram[0x10000:0x12000], expected)
                self.assertEqual((r.cpu.sp, r.cpu.x, r.cpu.a & 0xff), (0x1ff, 7, 5))
                r.ppu_writes.clear()
                r.call_jsl(self.pack.labels['D8Farore_OverlayVram'], x=7, a=5)
                expect_ppu = []
                if applies and brightness == 0x80:
                    expect_ppu = [(0x2115, 0x80)]
                    for dest, start, end in RUNS:
                        word = 0x5000 + dest // 2
                        expect_ppu.extend(((0x2116, word & 0xff), (0x2117, word >> 8)))
                        expect_ppu.extend((0x2118 + i % 2, val) for i, val in enumerate(ART[start:end]))
                self.assertEqual(r.ppu_writes, expect_ppu)
                self.assertEqual(r.ram[0x10000:0x12000], expected)
                self.assertEqual((r.cpu.sp, r.cpu.x, r.cpu.a & 0xff), (0x1ff, 7, 5))

    def test_compiled_art_cells_cover_the_complete_draw(self):
        addr = lorom_pc(self.pack.labels['ShrinePowerDarknut_Art'])
        self.assertEqual(self.pack.rom[addr:addr+704], ART)
        chars = lorom_pc(self.pack.labels['Sprite_Darknut_Draw_chr'])
        sizes = lorom_pc(self.pack.labels['Sprite_Darknut_Draw_sizes'])
        layout = set()
        for tile, size in zip(self.pack.rom[chars:chars+20], self.pack.rom[sizes:sizes+20]):
            layout.update((tile, tile+1, tile+16, tile+17) if size == 2 else (tile,))
        overlaid = {0xc0 + i // 32 for dest, start, end in RUNS
                    for i in range(dest-0x1800, dest-0x1800+end-start, 32)}
        self.assertEqual(layout, overlaid)
        self.assertTrue(layout.isdisjoint({*range(0xc0, 0xe0), *range(0xea, 0xee),
                                           *range(0xfa, 0xfe)}))
