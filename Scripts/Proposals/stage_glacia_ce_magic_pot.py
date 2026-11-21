#!/usr/bin/env python3
"""Stage room $CE's full-magic pot on a private copy of the authoring ROM."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True, help="read-only source ROM")
    parser.add_argument("--manifest", type=Path, required=True, help="matching hack manifest")
    parser.add_argument("--z3ed", default="z3ed")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--stage-dir", type=Path, help="private destination for glacia-ce-magic.sfc")
    args = parser.parse_args()

    def command(name, rom, *options):
        cmd = [args.z3ed, name, f"--rom={rom}", "--room=0xCE", f"--manifest={args.manifest}",
               "--format=json", *options]
        run = subprocess.run(cmd, capture_output=True, text=True)
        if run.returncode:
            raise ValueError(run.stderr.strip() or run.stdout.strip())
        return json.loads(run.stdout)

    try:
        source = args.rom.read_bytes()
        rows = command("dungeon-list-pot-items", args.rom)["Dungeon Pot Items"]["items"]
        if not rows or rows[0]["position"] != "0x106C" or rows[0]["item_id"] not in ("0x0C", "0x0D"):
            raise ValueError("room $CE pot 0 must be small or full magic at Tile8 (54,32)")
        offset = int(rows[0]["item_pc"], 16)
        current = int(rows[0]["item_id"], 16)
        if source[offset - 2:offset + 1] != bytes((0x6C, 0x10, current)):
            raise ValueError("source bytes changed during pot inspection")
        expected = source[:offset] + b"\x0d" + source[offset + 1:]
        options = ("--index=0", "--expect-position=0x106C", "--expect-item=0x0C", "--item=0x0D")
        if current == 0x0C:
            command("dungeon-set-pot-item", args.rom, *options)

        if args.stage_dir:
            directory = args.stage_dir.resolve()
            for part in (*args.stage_dir.parts, *directory.parts):
                if part.casefold() in ("roms", "devbuilds") or part.casefold().endswith(".yazeproj"):
                    raise ValueError("stage outside Roms, DevBuilds and project bundles")
            directory.mkdir(parents=True, exist_ok=True)
            output = directory / "glacia-ce-magic.sfc"
            with tempfile.TemporaryDirectory(dir=directory) as tmp:
                copy = Path(tmp) / output.name
                copy.write_bytes(source)
                if current == 0x0C:
                    command("dungeon-set-pot-item", copy, *options, "--write", "--allow-lyra-layout-writes")
                if copy.read_bytes() != expected:
                    raise ValueError("staged bytes differ from the verified pot-only edit")
                try:
                    os.link(copy, output)  # Publish complete bytes; never overwrite an existing file.
                except FileExistsError:
                    if output.is_symlink() or not output.is_file() or output.read_bytes() != expected:
                        raise ValueError(f"unrelated output already exists: {output}")
            print(output)
        print(f"item_pc={offset:#08x} changed_bytes={int(current == 0x0C)} "
              f"sha256={hashlib.sha256(expected).hexdigest()}")
    except (IndexError, KeyError, OSError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    main()
