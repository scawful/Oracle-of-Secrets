#!/usr/bin/env python3
"""Stage D2 Tail Palace "Rescue the Princess" onto a private ROM copy.

scawful picked this direction on 2026-11-30. The stager:
  - gives dungeon spriteset 47 (unused, all zero) the sheets $33/$1E/$45/$52
    so the Deku Scrub NPCs ($A0, sheet $33 in slot 0) can draw in D2 rooms;
  - points rooms $5F and $2E at spriteset 47;
  - $5F: both Helmet Chuchus (slot-0 sheet $1F, no longer loaded) go; the
    Deku Butler ($A0 subtype 1) stands ahead of the entrance and one mini
    Moldorm takes the chest alcove;
  - $2E: the Deku Princess ($A0 subtype 2) stands beside the Boss Key door;
  - Deku Flower pads ($77) in $1E, $4E and $8F. Bank $09 sprite data has no
    room to grow a list, so each pad replaces one sprite in its room.

Sprite edits go through z3ed (dry-run unless --apply). Byte patches are
compare-and-swap. Refuses the live project ROM, Roms/ and DevBuilds/.

Usage:
  stage_d2_rescue_princess_20261130.py --input <rom> --output <private.sfc> [--apply]
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

FORBIDDEN_OUTPUT_TOKENS = (".yazeproj/rom", "/Roms/", "/DevBuilds/")

SPRITESET_TABLE_PC = 0x5B57
HEADER_PTR_TABLE_PC = 0x110000
NEW_SPRITESET = 47
NEW_SPRITESET_SHEETS = bytes([0x33, 0x1E, 0x45, 0x52])

# room -> spriteset the header must hold before the change
HEADER_SPRITESET_CAS = {0x5F: 31, 0x2E: 19}

# (room, x, y, sprite id) removed before anything is placed
REMOVE = [
    (0x5F, 24, 23, 0x05),
    (0x5F, 5, 4, 0x05),
    # Bank $09 sprite data is full, so each pad takes the slot of one sprite.
    (0x1E, 10, 20, 0x86),  # third Deku Baba, on the small island
    (0x4E, 7, 21, 0x05),   # corridor Helmet Chuchu
    (0x8F, 13, 16, 0x18),  # stray mini Moldorm inside the wall
]

# (room, sprite id, x, y, subtype, note)
PLACE = [
    (0x5F, 0xA0, 24, 22, 1, "Deku Butler ahead of the entrance"),
    (0x5F, 0x18, 8, 9, 0, "mini Moldorm in the chest alcove"),
    (0x2E, 0xA0, 22, 20, 2, "Deku Princess beside the Boss Key door"),
    (0x1E, 0x77, 7, 22, 0, "Deku Flower on the south-west landing"),
    (0x4E, 0x77, 4, 9, 0, "Deku Flower below the chest island"),
    (0x8F, 0x77, 24, 12, 0, "Deku Flower south of the Boss Key moat"),
]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def header_pc(buf: bytes, room: int) -> int:
    ptr = buf[HEADER_PTR_TABLE_PC + room * 2] | (
        buf[HEADER_PTR_TABLE_PC + room * 2 + 1] << 8
    )
    return HEADER_PTR_TABLE_PC + (ptr - 0x8000)


def patch_bytes(path: Path, apply: bool) -> None:
    buf = bytearray(path.read_bytes())
    row = SPRITESET_TABLE_PC + (NEW_SPRITESET + 0x40) * 4
    if bytes(buf[row : row + 4]) != bytes(4):
        raise SystemExit(f"spriteset {NEW_SPRITESET} is not empty: {buf[row:row+4].hex()}")
    for room in range(0x128):
        if buf[header_pc(buf, room) + 3] == NEW_SPRITESET:
            raise SystemExit(f"room ${room:02X} already uses spriteset {NEW_SPRITESET}")
    buf[row : row + 4] = NEW_SPRITESET_SHEETS
    print(f"spriteset {NEW_SPRITESET} <- {NEW_SPRITESET_SHEETS.hex()}")
    for room, expected in HEADER_SPRITESET_CAS.items():
        pc = header_pc(buf, room) + 3
        if buf[pc] != expected:
            raise SystemExit(f"room ${room:02X} spriteset is {buf[pc]}, expected {expected}")
        buf[pc] = NEW_SPRITESET
        print(f"room ${room:02X} spriteset {expected} -> {NEW_SPRITESET}")
    if apply:
        path.write_bytes(buf)


def z3ed(args: list[str], rom: Path, apply: bool) -> None:
    cmd = ["z3ed", *args, f"--rom={rom}", "--format=text"]
    if apply:
        cmd.append("--write")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        sys.stderr.write(result.stdout + result.stderr)
        raise SystemExit(f"z3ed failed: {' '.join(cmd)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--apply", action="store_true")
    opts = parser.parse_args()

    out = str(opts.output.resolve()).replace("\\", "/")
    for token in FORBIDDEN_OUTPUT_TOKENS:
        if token in out:
            raise SystemExit(f"refusing protected output path ({token}): {opts.output}")

    print(f"input  {opts.input} sha256 {sha256(opts.input)}")
    target = opts.input
    if opts.apply:
        shutil.copyfile(opts.input, opts.output)
        target = opts.output

    patch_bytes(target, opts.apply)
    for room, x, y, sprite in REMOVE:
        z3ed(["dungeon-remove-sprite", f"--room=0x{room:02X}", f"--x={x}", f"--y={y}"], target, opts.apply)
        print(f"room ${room:02X} remove ${sprite:02X} at ({x},{y})")
    for room, sprite, x, y, subtype, note in PLACE:
        z3ed(
            [
                "dungeon-place-sprite",
                f"--room=0x{room:02X}",
                f"--id=0x{sprite:02X}",
                f"--x={x}",
                f"--y={y}",
                f"--subtype={subtype}",
            ],
            target,
            opts.apply,
        )
        print(f"room ${room:02X} place ${sprite:02X} sub {subtype} at ({x},{y}): {note}")

    if opts.apply:
        print(f"output {opts.output} sha256 {sha256(opts.output)}")
    else:
        print("dry run: nothing written (pass --apply)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
