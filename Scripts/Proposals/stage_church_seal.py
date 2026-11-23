#!/usr/bin/env python3
"""Furnish the Graveyard Church and place its priest on a private candidate."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from stage_rm011a_church_palette_20261122 import (
    RM11A_OBJ_PC, apply_rm011a_church_fix, check_protected_write_path,
    encode_room_stream, enc_sub1, parse_room_stream,
)


def furniture_at(index, x, y):
    # Type 2 uses the low six bits of the final byte for its object ID.
    return bytes((0xFC | (x >> 4), ((x & 15) << 4) | (y >> 2),
                  ((y & 3) << 6) | index))


def furniture(rom):
    chapel, _ = apply_rm011a_church_fix(rom)
    pc, length, floor, layout, layers, doors = parse_room_stream(chapel, 0x11A)
    pillars = [enc_sub1(0x39, x, y) for y in (40, 46) for x in (40, 54)]
    if pc != RM11A_OBJ_PC or layers[0][12:16] != pillars:
        raise ValueError("The chapel shell or its four pillars have changed")
    del layers[0][12:16]
    layers[0].extend(furniture_at(0x3E, x, y) for y in (45, 50) for x in (39, 51))
    # Two narrow altar tables leave the priest reachable through the center.
    layers[0].extend(furniture_at(0x23, x, 42) for x in (42, 51))
    stream = encode_room_stream(floor, layout, *layers, doors=doors)
    extension = chapel[pc + length:pc + len(stream)]
    if len(stream) > 200 or any(b not in (0, 255) for b in extension):
        raise ValueError("Insufficient reserved chapel object space")
    result = bytearray(chapel)
    result[pc:pc + len(stream)] = stream
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--rom', required=True, type=Path)
    cli.add_argument('--output', required=True, type=Path)
    cli.add_argument('--manifest', required=True, type=Path)
    cli.add_argument('--z3ed', default='z3ed')
    args = cli.parse_args()
    check_protected_write_path(args.output)
    if args.rom.resolve() == args.output.resolve() or args.output.exists():
        cli.error('Select a new output file for the private candidate')
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        staged = Path(tmp, 'church.sfc')
        inspection = subprocess.run(
            [args.z3ed, 'dungeon-list-sprites', f'--rom={args.rom}',
             '--room=0x11A', '--format=json'], text=True, stdout=subprocess.PIPE, check=True)
        if json.loads(inspection.stdout)['Dungeon Room Sprites']['sprites']:
            cli.error('The church already has actors. Review its current roster first.')
        staged.write_bytes(furniture(args.rom.read_bytes()))
        subprocess.run([args.z3ed, 'dungeon-place-sprite', f'--rom={staged}',
                        f'--manifest={args.manifest}', '--room=0x11A', '--id=0x16',
                        '--x=23', '--y=20', '--write'], check=True)
        os.link(staged, args.output)  # Publish atomically without replacing an existing file.


if __name__ == '__main__':
    main()
