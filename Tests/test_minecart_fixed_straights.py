#!/usr/bin/env python3
"""Run suspended-rail collision and junction preservation on a compiled cartridge."""
import argparse
import re
import sys
from pathlib import Path

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

from _lakesnes_cache import Cpu, load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Fixture  # noqa: E402
from test_d6_chu_gate_97_compiled import native_run  # noqa: E402


def assert_stamp(fixture, layer, x, y, size, before, after):
    base = 0x7F0000 + layer + 64 * y + x
    offsets = (0, 1, 64, 65)
    for offset, value in zip(offsets, before):
        fixture.put(base + offset, value)
    fixture.word(0x06, layer)
    fixture.word(0x08, ((y * 4 + (size & 3)) << 8) | x * 4 | (size >> 2))
    fixture.cpu.db = 0x7F
    fixture.cpu.mf = fixture.cpu.xf = False
    fixture.cpu.y = 0x0123
    fixture.writes.clear()
    native_run(fixture, fixture.addr('MinecartTrack_StampFixedStraight'))
    assert fixture.cpu.y == 0x0123, 'object-stream cursor changed'
    cells = tuple(fixture.get(base + offset) for offset in offsets)
    assert cells == after, (hex(layer), x, y, size, cells, after)
    colmap_writes = {a for a, _ in fixture.writes if 0x7F2000 <= a < 0x7F5000}
    assert colmap_writes == ({base + q for q in offsets} if before != after else set())


def assert_authored_goron_junction(fixture):
    # Room $087 explicitly authors a south T at (44,48). Run the actual
    # ZScream overlay after the straight and verify its value wins.
    x, y = 44, 48
    assert_stamp(fixture, 0x2000, x, y, 1, (0xBC,) * 4, (0xB1,) * 4)
    fixture.word(0xA0, 0x0087)
    fixture.word(0xB4, 0)
    fixture.cpu.db = 0x7E
    native_run(fixture, fixture.addr('CustomRoomCollision'), long_return=True)
    assert fixture.get(0x7F2000 + 64 * y + x) == 0xBC


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('rom', type=Path)
    parser.add_argument('--symbols', type=Path)
    parser.add_argument('--check-goron-junction', action='store_true',
                        help='check the Goron layout with the explicit T in room $087')
    args = parser.parse_args()
    symbols = (args.symbols or args.rom.with_suffix('.sym')).read_text()
    labels = {name: int(bank + offset, 16) for bank, offset, name in re.findall(
        r'^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$', symbols, re.M)}
    lib = load_lakesnes_lib(cpu_cls=Cpu)
    fixture = Fixture(lib, args.rom.read_bytes(), labels)
    try:
        cases = ((46, 24, 1, (0xBC,) * 4, (0xB1,) * 4),
                 (24, 46, 0, (0xBB,) * 4, (0xB0,) * 4),
                 (46, 24, 1, (0xBC, 0xBC, 0xBC, 0xBB), (0xBC, 0xBC, 0xBC, 0xBB)),
                 (46, 24, 7, (0xBC,) * 4, (0xBC,) * 4),
                 (46, 24, 0, (0xBC,) * 4, (0xBC,) * 4),
                 (63, 24, 1, (0xBC,) * 4, (0xBC,) * 4),
                 (46, 63, 1, (0xBC,) * 4, (0xBC,) * 4))
        for layer in (0x2000, 0x3000):
            for case in cases:
                assert_stamp(fixture, layer, *case)
        print(f'Passed {len(cases) * 2} compiled rail cases on two collision planes')
        if args.check_goron_junction:
            assert_authored_goron_junction(fixture)
            print('Native override restored the authored $BC south T in $087 at (44,48)')
    finally:
        fixture.close()


if __name__ == '__main__':
    main()
