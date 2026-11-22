#!/usr/bin/env python3
"""Stage the tested Rev5 Goron Mines loading yard ($87) and turnout ($77).

Accepts Rev5 authoring before or after the four Lane A mosaic edits. Each
input has a verified final hash. Build the staged ROM with
the matching minecart and switch-track ASM. Its collision registry is the
source Data/dungeons/custom_collision.json, distinct from the bundle asset.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

BASE = "0812365ea681c818e464fb7f526c9c94f267f2f77dbdd1cc7d615068b4d0a4c6"
FINAL = "2ea20626e5e6bf67190829a02afe32c064be218f6a56dc1746cf82b2d1c4b039"
# Lane A @ dedb7cbd changes only PC $140235/$140236/$14023D/$14023E.
# Its exact Rev5 input and combined result preserve both private stage orders.
LANE_A = "7c4748c7b5afb3eabeed4528ce77beffa3bb6c736e3ab7dad87fdf357e3e7389"
COMBINED = "34eb8f0d34414dd7de51812de7caa6f70a8f7cc1da8a7572073a11497e29f9b7"
ROOM_OUTPUT_BY_INPUT = {BASE: FINAL, LANE_A: COMBINED}
REGISTRY_BASE = "625ab8996747b8c01379b2d22b3117cfc544c3ef848a9283b4ae92fb69bb4ee0"
REGISTRY_FINAL = "76cdd58ca36ac0fa9268a96cf405250e93016ac2f3474e2eb819c41dc768a1ae"
REGISTRY_PATH = Path("Data/dungeons/custom_collision.json")

# PC offsets in the unheadered authoring file. Replaying the tested editor's
# final spans preserves its door pointers and stream tails exactly. Intermediate
# experimental edits and unrelated allocations are absent from this recipe.
PATCHES = (
    # Room $77 sprite placements
    (0x04DD6B, "09 04 64 08 10 64 0b 48 a3 0b 68 a3 13 16 b0 10 1b af"),
    # Room $87 sprite placements
    (0x04DF26,
     "18 57 a3 10 04 23 0a 03 a7 0d 67 a3 10 77 a3 03 76 a3 0d 47 a3 10 57 a3 "
     "18 77 a3 ff 77 a3 ff "),
    # Room $77 door-list pointer
    (0x0F8525, "0d"),
    # Room $87 door-list pointer
    (0x0F8555, "9b ad"),
    # Room $87 header tag1 releases the statue shutter
    (0x1109E7, "00"),
    # Room $77 rail stop Tile8 (44,46), $B1 to $B8
    (0x12B423, "b8"),
    # Room $87 object stream, including door list and old tail
    (0x13ABBE,
     "5b 53 c4 ff 24 86 2a ed c5 18 eb 61 9b 63 c4 5b a3 c4 1a 22 e0 97 27 c4 "
     "9b a3 c4 89 01 61 c8 03 62 1b 8b c4 5b 8b c4 ab 83 c4 c9 1a 62 6a 5a c2 "
     "61 31 01 b1 db 02 fc 2d 81 b3 e8 c0 69 11 c0 1a 7a e0 5f 99 e0 fd 43 06 "
     "fe 23 04 fd 41 02 50 22 62 61 10 60 71 c3 31 91 c3 31 a1 c3 31 99 c3 31 "
     "a5 c3 31 89 c3 31 79 c3 31 81 c3 31 b9 c3 31 b0 c3 32 d9 49 01 d9 0b c0 "
     "ff ad 83 08 e8 c0 fe 8d 87 fe 8e 83 fc 6d 85 9a 29 c2 88 22 61 c8 c0 5e "
     "c8 b9 89 42 c0 31 41 ca 31 41 d2 31 41 da 31 49 c3 31 51 c3 31 59 c3 31 "
     "61 c3 31 69 c3 31 bb e8 c0 c1 c3 31 b1 62 31 b1 5a 31 b1 52 31 b1 4a 31 "
     "b0 41 31 b0 39 31 b0 31 31 b0 29 31 ad c3 31 39 6b 31 41 6b 31 49 6b 31 "
     "51 6b 31 59 6b 31 61 6b 31 68 68 31 70 68 31 78 68 31 80 68 31 88 68 31 "
     "90 68 31 99 6b 31 a1 6b 31 a9 6b 31 f8 79 02 ff a7 87 e5 6b 31 e1 6b 31 "
     "d9 6b 31 d1 6b 31 c9 6b 31 c1 6b 31 b9 6b 31 b3 68 31 fd 4e 87 50 f9 62 "
     "41 e2 31 41 e6 31 41 ee 31 41 f6 31 41 fa 31 ec b8 66 ec c8 66 f1 6b 31 "
     "f9 6b 31 ed 6b 31 34 0c 05 44 0c 05 9a 01 c4 b1 22 31 b1 1a 31 b1 12 31 "
     "b1 0a 31 b1 02 31 b2 aa 34 b1 79 e0 b1 72 31 b1 7a 31 b1 81 32 b9 83 31 "
     "b1 8a 31 b1 92 31 b1 9a 31 b1 a2 31 b1 aa 31 b1 b2 31 b1 ba 31 18 25 5e "
     "18 2d 5e 18 3d 5e 18 45 5e 44 3d 5e 44 45 5e 20 5a 5d 20 7a 5d 18 8d 5e "
     "18 95 5e 3c 8d 5e 3c 95 5e 69 59 08 69 81 07 60 4c 88 98 4c 88 60 74 88 "
     "98 74 88 c8 78 5e c8 88 5e 90 2a 88 c8 2a 88 60 a2 5e 60 aa 5e 8c a1 5e "
     "8c a9 5e b8 8c bc 20 4c bc 30 4c bc c0 8c bc ff ff ff ff f0 ff 83 00 ff "
     "ff ff ff "),
    # Room $77 object stream, including door list and old tail
    (0x148196,
     "17 64 c2 57 64 c2 8f af c4 97 64 c2 d4 64 c2 3a 31 e0 6a 9a c4 a7 9f c4 "
     "c9 e0 62 89 cb 61 a2 85 c4 d4 78 e0 30 14 55 58 49 e0 9a c2 e0 d8 49 e0 "
     "d8 21 e0 9b 21 e0 58 23 e0 1b 20 e0 a8 58 e0 98 49 e0 d8 40 c4 d8 38 c4 "
     "9b 38 c4 98 40 c4 31 d0 c4 c3 cf fa 78 2e 5d 20 30 5d d0 40 89 c0 40 5e "
     "c8 40 5e a8 41 89 18 60 89 30 20 89 d8 3a 89 e0 21 fe 30 32 88 40 1d 88 "
     "60 1d 88 90 1d 88 41 5a 31 41 62 31 b1 ba 31 b1 da 31 b1 d2 31 b1 ca 31 "
     "b1 a2 31 49 7b 31 51 7b 31 59 7b 31 61 7b 31 69 7b 31 71 7b 31 79 7b 31 "
     "a1 9b 31 a9 9b 31 b9 9b 31 92 79 31 c9 7a 31 ca 9b 31 c1 9b 31 c9 82 31 "
     "c9 8a 31 c9 92 31 69 5e 5d a3 cf fa b1 aa 31 b1 c2 31 d9 e3 c0 ff ad 03 "
     "d8 d2 02 ff 2d 07 fe 2b 85 fd ab 87 fd ae 83 69 c8 62 78 ca c0 78 ba 02 "
     "b1 b2 31 31 44 5d 50 47 88 42 7a 31 40 71 31 91 82 31 99 9b 31 92 9a 31 "
     "91 92 31 91 8a 31 c8 71 31 c9 62 31 c8 69 31 40 69 31 c9 4a 31 fc 71 39 "
     "81 7b 31 90 4a 88 98 48 89 89 7b 31 41 52 31 c9 52 31 c9 5a 31 b1 e2 31 "
     "b1 ea 31 b1 f2 31 b1 fa 31 38 28 89 99 32 f9 94 e0 5d bc e0 5d 1c 75 5d "
     "94 a4 5d 98 76 5d 94 a7 88 bd a6 5d 18 98 dd 18 a4 dd b8 a8 88 71 64 c0 "
     "70 66 5d a0 b0 e0 ac b0 71 ff ff ff ff f0 ff ff ff ff ff ff ff ff "),
    # Room $77 two pot associations
    (0x2E043A, "e0 19 05 d0 19"),
    # Room $87 four pot associations
    (0x2E04D2, "dc 11 0a 90 09 0b 98 09 0b e0 11"),
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def room_image(data):
    source = digest(data)
    if source in ROOM_OUTPUT_BY_INPUT.values():
        return data
    expected = ROOM_OUTPUT_BY_INPUT.get(source)
    if expected is None:
        raise ValueError(f"unknown authoring ROM SHA-256 {source}")
    result = bytearray(data)
    for offset, hexadecimal in PATCHES:
        payload = bytes.fromhex(hexadecimal)
        result[offset:offset + len(payload)] = payload
    if digest(result) != expected:
        raise ValueError("room spans failed final authoring SHA-256 check")
    return bytes(result)


def collision_registry(data):
    source = digest(data)
    if source == REGISTRY_FINAL:
        return data
    if source != REGISTRY_BASE:
        raise ValueError(f"unknown source collision registry SHA-256 {source}")
    registry = json.loads(data)
    room = next(r for r in registry["rooms"] if r["room_id"] == "0x77")
    cell = next(c for c in room["tiles"] if c[0] == 46 * 64 + 44)
    if cell[1] != 0xB1:
        raise ValueError("room $77 station has an unexpected collision value")
    cell[1] = 0xB8
    result = json.dumps(registry, indent=2, sort_keys=True).encode()
    if digest(result) != REGISTRY_FINAL:
        raise ValueError("collision registry failed final SHA-256 check")
    return result


def stage_files(folder, files, inputs):
    # Fixed filenames and fresh links protect both input files and pre-existing
    # outputs. Identical files allow retries after an interrupted two-file stage.
    targets = []
    for relative, data in files:
        path = folder / relative
        if path.is_symlink() or path.resolve() != path:
            raise ValueError(f"stage path contains a symlink: {path}")
        components = [part.casefold() for part in path.parts]
        if any(part.endswith(".yazeproj") or part == "roms" for part in components):
            raise ValueError(f"use a separate staging directory outside ROM/project storage: {path}")
        if path in inputs:
            raise ValueError(f"stage target aliases an input: {path}")
        if path.exists():
            if not path.is_file() or path.read_bytes() != data:
                raise ValueError(f"stage target contains different data: {path}")
        else:
            targets.append((path, data))
    for path, data in targets:
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent) as temporary:
            temporary.write(data)
            temporary.flush()
            os.fsync(temporary.fileno())
            try:
                os.link(temporary.name, path)
            except FileExistsError:
                if path.is_symlink() or path.read_bytes() != data:
                    raise ValueError(f"stage target changed concurrently: {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True, help="read-only Rev5 authoring image")
    parser.add_argument("--collision-registry", type=Path, required=True,
                        help="read-only Oracle source Data/dungeons/custom_collision.json")
    parser.add_argument("--dry-run", action="store_true", help="validate and print final hashes")
    parser.add_argument("--stage-dir", type=Path, help="isolated parent of authoring.sfc and Data/")
    args = parser.parse_args()
    if not args.dry_run and args.stage_dir is None:
        parser.error("choose --dry-run or --stage-dir")
    try:
        files = [(Path("authoring.sfc"), room_image(args.rom.read_bytes())),
                 (REGISTRY_PATH, collision_registry(args.collision_registry.read_bytes()))]
        if not args.dry_run:
            out = args.stage_dir.expanduser().resolve()
            stage_files(out, files, {args.rom.resolve(), args.collision_registry.resolve()})
        print(json.dumps({"mode": "dry-run" if args.dry_run else "stage",
                          "sha256": {str(name): digest(data) for name, data in files}}, indent=2))
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
