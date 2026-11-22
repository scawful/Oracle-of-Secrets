#!/usr/bin/env python3
"""Stage the five Glacia ice puzzles on a private authoring ROM using z3ed."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
RECIPE = ROOT / "Data/dungeons/glacia_ice_chutes.json"


def signature(records):
    return hashlib.sha256(json.dumps(records, separators=(",", ":")).encode()).hexdigest()


def stage(args, folder):
    private = folder / "glacia-ice-chutes.sfc"
    shutil.copyfile(args.rom, private)
    recipe = json.loads(RECIPE.read_text())

    def command(name, room, *options):
        argv = [args.z3ed, name, f"--rom={private}", f"--room={room}", "--format=json", *options]
        run = subprocess.run(argv, capture_output=True, text=True)
        if run.returncode:
            raise ValueError(f"{name} {room}: {run.stderr.strip()} {run.stdout.strip()}")
        return json.loads(run.stdout)

    def read_objects(room):
        rows = command("dungeon-list-objects", room)["Dungeon Room Objects"]["objects"]
        return [{k: row[k] for k in ("id", "x", "y", "size")} | {"list": row["layer"]} for row in rows]

    manifest = f"--manifest={args.manifest.resolve(strict=True)}"
    def west_type():
        parts = command("dungeon-describe-room", "0xBF")
        doors = [(d["tile_x"], d["tile_y"], int(d["type_id"], 16)) for d in parts["doors"]]
        if len(doors) != 2 or doors[0][:2] != (2, 47) or doors[1] != (46, 58, 0x38):
            raise ValueError(f"$BF door pair differs from the designed room: {doors}")
        return doors[0][2]

    if west_type() == 0x18:
        command("dungeon-set-door-type", "0xBF", "--x=2", "--y=47", "--expect-type=0x18",
                "--type=0x00", manifest, "--write")
    if west_type() != 0:
        raise ValueError("$BF west retreat must be a normal door")

    for room, edit in recipe.items():
        objects = read_objects(room)
        current = signature(objects)
        if current != edit["after"]:
            if current != edit["before"]:
                raise ValueError(f"{room} object list has unreviewed changes")
            operations = [{"op": "remove", "index": i, "before": objects[i]} for i in edit["remove"]]
            operations += [{"op": "replace", "index": int(i), "before": objects[int(i)], "object": o}
                           for i, o in edit["replace"].items()]
            operations += [{"op": "append", "object": o} for o in edit["append"]]
            plan = folder / "objects.json"
            plan.write_text(json.dumps({"version": 1, "room": int(room, 16), "edits": operations,
                                        "rom_sha256": hashlib.sha256(private.read_bytes()).hexdigest()}))
            command("dungeon-apply-object-plan", room, f"--object-plan={plan}", manifest,
                    "--allow-lyra-layout-writes", "--write")
            if signature(read_objects(room)) != edit["after"]:
                raise ValueError(f"{room} objects failed cold readback")
        for move in edit["move_sprites"]:
            def actor():
                row = command("dungeon-describe-room", room)["sprites"][move["index"]]
                return [int(row["sprite_id"], 16), row["subtype"], row["layer"], row["x"], row["y"]]
            expect = move["identity"] + move["to"]
            existing = actor()
            if existing == expect:
                continue
            if existing != move["identity"] + move["from"]:
                raise ValueError(f"{room} sprite {move['index']} has unreviewed changes")
            command("dungeon-move-sprite", room, f"--index={move['index']}", f"--x={move['to'][0]}",
                    f"--y={move['to'][1]}", manifest, "--allow-lyra-layout-writes", "--write")
            if actor() != expect:
                raise ValueError(f"{room} sprite {move['index']} failed cold readback")
    if west_type() != 0:
        raise ValueError("$BF west retreat changed during staging")
    return private


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True, help="read-only Rev5 authoring ROM")
    parser.add_argument("--manifest", type=Path, required=True, help="matching source manifest")
    parser.add_argument("--z3ed", default="z3ed")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--stage-dir", type=Path, help="destination for glacia-ice-chutes.sfc")
    args = parser.parse_args()
    try:
        out = args.stage_dir.resolve() if args.stage_dir else None
        if out:
            if any(s.casefold() == "roms" or s.casefold().endswith(".yazeproj") for s in out.parts):
                raise ValueError("use a private directory outside project bundles and Roms/")
            out.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            staged = stage(args, Path(tmp))
            digest = hashlib.sha256(staged.read_bytes()).hexdigest()
            if out:
                target = out / staged.name
                if target.is_symlink() or target.resolve() == args.rom.resolve():
                    raise ValueError(f"invalid stage target: {target}")
                try:
                    os.link(staged, target)
                except FileExistsError:
                    if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != digest:
                        raise ValueError(f"stage target already contains different data: {target}")
            print(digest)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
