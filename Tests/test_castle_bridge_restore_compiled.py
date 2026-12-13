#!/usr/bin/env python3
"""Execute the actual compiled bridge restore and completion on LakeSnes CPU."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from test_d2_tail_exit_softlock import _ExitPrecheckFixture, _find_lakesnes, Cpu, load_lakesnes_lib


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--rom', type=Path, required=True)
    parser.add_argument('--symbols', type=Path, required=True)
    parser.add_argument('--expect-legacy-failures', action='store_true')
    args = parser.parse_args()
    rom = args.rom.read_bytes()
    labels = {m[3]: int(m[1] + m[2], 16) for m in re.finditer(
        r'(?m)^([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4}) (\S+)$', args.symbols.read_text())}
    lib = load_lakesnes_lib(lakesnes=_find_lakesnes(), cpu_cls=Cpu)
    cases = [('normal_wait', 0x710, 0x71C), ('exact_step', 0x71A, 0x71C),
             ('odd_gap', 0x71B, 0x71C), ('already_equal', 0x71C, 0x71C),
             ('one_past', 0x71D, 0x71C), ('observed_overshoot', 0x928, 0x71C)]
    rows = []
    for name, current, target in cases:
        fixture = _ExitPrecheckFixture(lib, rom, labels)
        try:
            c = fixture.cpu
            for flag in ('c', 'z', 'v', 'n', 'i', 'd', 'e', 'waiting', 'stopped',
                         'irqWanted', 'nmiWanted', 'intWanted', 'resetWanted'):
                setattr(c, flag, False)
            c.mf = c.xf = True
            c.dp = 0
            c.db = 0x1B
            c.sp = 0x1FD
            c.y = 0x39
            address = labels['Oracle_Castle_RestoreCamera']
            c.k = address >> 16
            c.pc = address & 0xFFFF
            fixture.put(0x1FF, 0x6F)
            fixture.put(0x1FE, 0xFF)
            fixture.word(0x618, current)
            fixture.word(0x61A, current - 2)
            fixture.word(0x632, target)
            fixture.word(0xE8, 0x600)
            fixture.put(0x8A, 0x1B)
            fixture.put(0xB0, 4)
            fixture.put(0x4C6, 2)
            fixture.put(0x7EF29B, 0x45)
            for _ in range(2000):
                if c.pc == 0x7000 and c.k == address >> 16:
                    break
                lib.cpu_runOpcode(fixture.p)
            else:
                raise AssertionError(f'{name}: restore did not return')
            word = lambda a: fixture.get(a) | fixture.get(a + 1) << 8
            reached = current + 2 >= target
            expected = target if reached else current + 2
            state = {'case': name, 'camera': word(0x618), 'camera_pair': word(0x61A),
                     'scroll': word(0xE8), 'overlay': fixture.get(0x7EF29B),
                     'animation': fixture.get(0x4C6)}
            passed = (word(0x618) == expected and word(0x61A) == expected - 2
                      and word(0xE8) == 0x600 + (current < target)
                      and fixture.get(0x4C6) == (0 if reached else 2)
                      and fixture.get(0x7EF29B) == (0x65 if reached else 0x45))
            assert c.mf and c.xf and c.db == 0x1B and c.dp == 0 and c.y == 0x39
            assert c.sp == 0x1FF and not fixture.bad_writes
            state['passed'] = passed
            rows.append(state)
        finally:
            fixture.close()
    failures = [row['case'] for row in rows if not row['passed']]
    print(json.dumps({'rom_sha256': hashlib.sha256(rom).hexdigest(), 'cases': rows,
                      'failures': failures}, indent=2))
    if args.expect_legacy_failures:
        assert failures == ['odd_gap', 'already_equal', 'one_past', 'observed_overshoot'], failures
    else:
        assert not failures, failures


if __name__ == '__main__':
    main()
