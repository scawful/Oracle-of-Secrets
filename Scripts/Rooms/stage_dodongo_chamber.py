#!/usr/bin/env python3
"""Stage the four-quadrant Dodongo room into a new private authoring copy."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile

PLAN = Path(__file__).resolve().parents[2] / "Data/dungeons/d6_goron_mines/king_dodongo_chamber.json"
BASE_SHA1 = "f18b8df805674654f4f56602dfc131e3d6ed1c94"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "manifest", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    if hashlib.sha1(args.source.read_bytes()).hexdigest() != BASE_SHA1:
        parser.error("The plan requires the November 28 f18b8df8 authoring base")
    if args.output.exists():
        parser.error("Choose a new output path")
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        candidate = Path(tmp) / "chamber.sfc"
        shutil.copyfile(args.source, candidate)
        common = ["--room=0xc8", f"--rom={candidate}", f"--manifest={args.manifest}"]
        for key, value in (("layout", 7), ("floor2", 11)):
            subprocess.run(["z3ed", "dungeon-set-room-property", *common,
                            f"--property={key}", f"--value={value:#x}"], check=True)
        subprocess.run(["z3ed", "dungeon-apply-object-plan", *common,
                        f"--object-plan={PLAN}", "--write"], check=True)
        room = bytearray(candidate.read_bytes())
        # Native header byte 0 controls BG2. z3ed exposes floor2 and layout separately.
        table = 0x110000
        pointers = [int.from_bytes(room[i:i + 2], "little")
                    for i in range(table, table + 336 * 2, 2)]
        header = table + (pointers[0xC8] & 0x7FFF)
        if pointers.count(pointers[0xC8]) != 1 or room[header] != 0:
            raise ValueError("Expected a unique C8 header with BG2 disabled")
        room[header] = 0xC0  # type 6 locks the lower plane to the chamber camera
        with args.output.open("xb") as output:
            output.write(room)


if __name__ == "__main__":
    main()
