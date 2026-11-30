#!/usr/bin/env python3
"""Stage the four-quadrant Dodongo room into a new private authoring copy."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

PLAN = Path(__file__).resolve().parents[2] / "Data/dungeons/d6_goron_mines/king_dodongo_chamber.json"
BASE_SHA1 = {
    "f18b8df805674654f4f56602dfc131e3d6ed1c94",  # original chamber authoring base
    "d80c06262febc47ff57ebbd0630e5b54ccfe55a4",  # project after partner-door edits
}
C8_STREAM_SHA256 = "e8006af773a10a4ebc522a0c7e229d4e6411f0bba34ae61ffcdb2cde518db8e4"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "manifest", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    if hashlib.sha1(args.source.read_bytes()).hexdigest() not in BASE_SHA1:
        parser.error("Unverified authoring base for the C8 room plan")
    if args.output.exists():
        parser.error("Choose a new output path")
    with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
        candidate = Path(tmp) / "chamber.sfc"
        shutil.copyfile(args.source, candidate)
        common = ["--room=0xc8", f"--rom={candidate}", f"--manifest={args.manifest}"]
        for key, value in (("layout", 7), ("floor2", 11)):
            subprocess.run(["z3ed", "dungeon-set-room-property", *common,
                            f"--property={key}", f"--value={value:#x}"], check=True)
        # Room-property writes precede object staging. Bind the plan to these
        # exact bytes, then check the original C8 stream before the write.
        plan = json.loads(PLAN.read_text())
        plan["rom_sha256"] = hashlib.sha256(candidate.read_bytes()).hexdigest()
        bound_plan = Path(tmp) / "c8.json"
        bound_plan.write_text(json.dumps(plan))
        apply = ["z3ed", "dungeon-apply-object-plan", *common, f"--object-plan={bound_plan}"]
        preview = json.loads(subprocess.check_output(apply, text=True))
        if preview["source_stream_sha256"] != C8_STREAM_SHA256:
            raise ValueError("C8 object stream diverged from the reviewed chamber")
        subprocess.run([*apply, "--write"], check=True)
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
