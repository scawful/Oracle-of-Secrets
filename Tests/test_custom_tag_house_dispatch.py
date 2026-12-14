#!/usr/bin/env python3
"""Run the shared tag $39 dispatcher from a compiled Oracle cartridge on a 65816."""
import argparse
import re
import sys
from pathlib import Path

_TESTS_DIR = Path(__file__).resolve().parent
if str(_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_TESTS_DIR))

from _lakesnes_cache import load_lakesnes_lib  # noqa: E402
from d4_compiled_fight_check import Cpu, Fixture  # noqa: E402


def first_handler(rom, labels, lib, room, legacy_house_flag):
    fixture = Fixture(lib, rom, labels)
    try:
        fixture.put(0x1B, 1)
        fixture.word(0xA0, room)
        fixture.put(0xAE, 0x39)
        fixture.put(0x7EF3C6, legacy_house_flag)
        names = ('RoomTag_Return', 'HouseTag_Main', 'GlaciaProto_Main',
                 'D6CartCircuit_Main', 'D9KeyGate_Main', 'DiveGate_Main',
                 'D6ChuGate97_Main')
        handlers = {fixture.addr(name): name for name in names if fixture.addr(name)}
        cpu = fixture.cpu
        start = fixture.addr('CustomTag')
        cpu.k, cpu.pc = divmod(start, 65536)
        for _ in range(350):
            address = cpu.k << 16 | cpu.pc
            if address in handlers:
                return handlers[address]
            lib.cpu_runOpcode(fixture.p)
        raise RuntimeError(f'No tag handler reached for room ${room:03X}')
    finally:
        fixture.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('rom', type=Path)
    parser.add_argument('--symbols', type=Path)
    parser.add_argument('--lakesnes', type=Path)
    args = parser.parse_args()
    body = args.rom.read_bytes()
    symbols = (args.symbols or args.rom.with_suffix('.sym')).read_text()
    labels = {name: int(bank + offset, 16) for bank, offset, name in re.findall(
        r'^([\da-fA-F]{2}):([\da-fA-F]{4}) (\S+)$', symbols, re.M)}
    if not labels.get('Oracle_CustomTag'):
        parser.error('expected the compiled cartridge WLA symbols')
    lib = load_lakesnes_lib(lakesnes=args.lakesnes, cpu_cls=Cpu)
    gallery = ('D6ChuGate97_Main' if 'Oracle_D6ChuGate97_Main' in labels
               else 'RoomTag_Return')
    # Include the authored room owners and the lower-byte alias of Link's house.
    cases = [(0x044, 0, 'DiveGate_Main'), (0x097, 0, gallery),
             (0x0D7, 0, 'D6CartCircuit_Main'), (0x0D8, 0, 'D6CartCircuit_Main'),
             (0x104, 0, 'HouseTag_Main'), (0x104, 1, 'RoomTag_Return'),
             (0x004, 0, 'RoomTag_Return')]
    for room, flag, expected in cases:
        actual = first_handler(body, labels, lib, room, flag)
        assert actual == expected, (hex(room), flag, expected, actual)
        print(f'${room:03X} house flag {flag}: {actual}')


if __name__ == '__main__':
    main()
