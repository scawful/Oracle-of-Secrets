#!/usr/bin/env python3
"""Apply the Mushroom Grotto arena proposal to an isolated ROM copy."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from stage_dungeon_overhaul_20261123 import _assert_safe_output_path, snes_to_pc

ROOT = Path(__file__).resolve().parents[2]
PLAN = ROOT / "Data/dungeons/manhandla_arena.plan.json"
ROOM = 0x05A
# Same authored room and free space as the plan base. 76a02701 adds five
# unrelated doors; d475ecbb adds the Dodongo room $0C8 (204 bytes, disjoint
# from this room's streams, pots and sprite list). 465f322e adds the D8
# $A6 pit header and collision and the $96 arena stream at PC 0x14BD58.
PROJECT_SHA256 = {
    "465f322e7b552109cdabf1c2b049c4720c21d16bf044c54281d77c2794516418",
    "1bf9d0bfec35fac2ecf7811912894071e023c9252b8e0128d3c343c354358a15",
    "76a027010aae5b185ecc5e1c5a738dfc5a7f381c734f4a15c434e7e6a2854c64",
    "d475ecbba38592ee7e2f9385d35a2a613c5e7b3e7aafa9707ed966f3ca978946",
}
POT_POINTER_TABLE_PC = 0xDB69
BEFORE_POTS = bytes.fromhex("4c1c0b501c0c6c1c0c701c0bffff")
AFTER_POTS = bytes.fromhex("4c1c0b501c0c641b0c681b0bffff")


def stage(source: bytes, manifest: Path) -> bytes:
    plan = json.loads(PLAN.read_text())
    source_sha = hashlib.sha256(source).hexdigest()
    if source_sha not in {plan["rom_sha256"], *PROJECT_SHA256}:
        raise ValueError(f"Room $05A plan needs review against unknown base {source_sha}")
    plan["rom_sha256"] = source_sha

    with tempfile.TemporaryDirectory(prefix="oos-manhandla-") as scratch:
        rom = Path(scratch) / "arena.sfc"
        object_plan = Path(scratch) / PLAN.name
        rom.write_bytes(source)
        object_plan.write_text(json.dumps(plan))
        for command, flags in (
            ("dungeon-apply-object-plan", [f"--object-plan={object_plan}", "--write"]),
            ("dungeon-set-room-property", ["--property=layout", "--value=7"]),
            ("dungeon-move-sprite", ["--index=0", "--x=16", "--y=17", "--write"]),
        ):
            result = subprocess.run(
                [
                    "z3ed", command, f"--room=0x{ROOM:03X}", f"--rom={rom}",
                    f"--manifest={manifest}", "--experimental-page-tile16", "--format=json",
                    *flags,
                ],
                text=True, capture_output=True, check=False,
            )
            if result.returncode:
                raise RuntimeError(f"{command} failed:\n{result.stderr}\n{result.stdout}")
        candidate = bytearray(rom.read_bytes())

    # Keep the original pot contents with their new objects. Resolve the stream
    # through the room pointer and check every record before changing it.
    pointer = POT_POINTER_TABLE_PC + ROOM * 2
    address = 0x5C0000 | int.from_bytes(candidate[pointer:pointer + 2], "little")
    start = snes_to_pc(address)
    end = start + len(BEFORE_POTS)
    if candidate[start:end] != BEFORE_POTS:
        raise ValueError("Room $05A pot stream differs from the authored plan")
    candidate[start:end] = AFTER_POTS
    return bytes(candidate)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, help="Omit for a dry run")
    args = parser.parse_args()
    if args.output:
        _assert_safe_output_path(args.output)
    source = args.source.read_bytes()
    candidate = stage(source, args.manifest.resolve(strict=True))
    if args.output:
        with args.output.open("xb") as output:
            output.write(candidate)
    print(json.dumps({
        "room": f"0x{ROOM:03X}",
        "source_sha256": hashlib.sha256(source).hexdigest(),
        "candidate_sha256": hashlib.sha256(candidate).hexdigest(),
        "output": str(args.output) if args.output else None,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
