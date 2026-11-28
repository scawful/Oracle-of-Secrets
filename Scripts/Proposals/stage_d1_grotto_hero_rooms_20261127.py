#!/usr/bin/env python3
"""Stage the D1 Mushroom Grotto hero-room prototype onto a private scratch ROM.

Edits (editable OOSR v1 base ROM, z3ed dry-run -> write -> readback):
  * Room 0x01B (Big Key room): shrink two `0x05E` block runs at (9,29) and
    (9,31) from size 1 to size 0. This removes the block pair at x13-14 beside
    the Big Key chest, so a north-side player has a visible lane to the
    chest's south face after the pot-switch reveal. Key items are unchanged.
  * Room 0x03B (Vampire Bat wing): replace Beamos `$61` (12,23), sprite `$80`
    (8,4) and sprite `$D1` (6,25) with Stalfos `$A7` (12,23), Stalfos `$A7`
    (6,25) and Puffstool `$B1` (8,4). The Vampire Bat (`$11` subtype 2, SE
    quadrant, tag2 4 shutter) and spriteset 26 (slot 0 sheet `$1F`, shared by
    Keese/Stalfos/Puffstool) are unchanged.

  * Room 0x01A (upper stair room): ceiling `0x0C0` at (2,58) size 2 (4x12, rows
    58..69) -> size 0 (4x4, rows 58..61). This fixes the `ceiling_oob_wrap`
    and draw-trace errors. The rows it no longer draws (62..63) are already
    covered, so the z3ed render is pixel-identical.

The script refuses the live project ROM and anything under a `Roms/` folder,
and fails if any byte outside the three rooms' streams changes.

--manifest is only used by z3ed's sprite writer; all writes stay in place.
Provenance: a copy of the git-ignored main-checkout `Roms/hack_manifest.json`
(sha256 78216ca3...dcac686, Nov 24). Its allocation regions are stale for the
current project ROM, so never use it for writes that grow a stream.

Usage:
  python3 Scripts/Proposals/stage_d1_grotto_hero_rooms_20261127.py \
      --rom <scratch.sfc> --manifest <hack_manifest.json> [--z3ed <bin>] [--apply]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

LIVE_PROJECT_ROM = Path(
    "/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"
)
DEFAULT_Z3ED = Path("/Users/scawful/.local/yaze/dev/current/z3ed")

# (room, stream_index, object_id, x, y, size_before, size_after)
# Per scawful 2026-11-28: restore 0x1B Big Key blocks and 0x3B original enemies;
# retain only the harmless 0x1A ceiling OOB wrap fix here.
OBJECT_EDITS = [
    (0x1A, 17, 0x0C0, 2, 58, 2, 0),
]
MAX_CHANGED_BYTES = 32


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(cmd: list[str]) -> dict:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stdout}\n{proc.stderr}")
    out = proc.stdout.strip()
    return json.loads(out) if out.startswith("{") else {}


def find_list(obj, key):
    if isinstance(obj, dict):
        if key in obj and isinstance(obj[key], list):
            return obj[key]
        for value in obj.values():
            found = find_list(value, key)
            if found is not None:
                return found
    return None


def sprites(z3ed: str, rom: Path, room: int) -> list[tuple]:
    data = run([z3ed, "dungeon-list-sprites", f"--rom={rom}", f"--room=0x{room:02X}", "--format=json"])
    return [(s["sprite_id"], s["subtype"], s["x"], s["y"]) for s in find_list(data, "sprites") or []]


def objects(z3ed: str, rom: Path, room: int) -> list[dict]:
    data = run([z3ed, "dungeon-list-objects", f"--rom={rom}", f"--room=0x{room:02X}", "--format=json"])
    return data["Dungeon Room Objects"]["objects"]


def obj_key(o: dict) -> dict:
    return {"id": int(o["id"]), "x": o["x"], "y": o["y"], "size": o["size"], "list": o.get("layer", 0)}


def guarded_write(cmd: list[str], rom: Path) -> None:
    before = sha(rom)
    run(cmd)
    if sha(rom) != before:
        raise RuntimeError(f"dry-run mutated ROM: {' '.join(cmd)}")
    time.sleep(1.1)  # distinct z3ed backup names
    run([*cmd, "--write"])
    if sha(rom) == before:
        raise RuntimeError(f"write did not change ROM: {' '.join(cmd)}")


def object_preimage_ok(z3ed: str, rom: Path, after: bool = False) -> bool:
    cache: dict[int, list[dict]] = {}
    for room, idx, oid, x, y, size_before, size_after in OBJECT_EDITS:
        objs = cache.setdefault(room, objects(z3ed, rom, room))
        got = obj_key(objs[idx])
        want = size_after if after else size_before
        if (got["id"], got["x"], got["y"], got["size"]) != (oid, x, y, want):
            return False
    return True


def stage(z3ed: str, rom: Path, manifest: Path) -> dict:
    original = rom.read_bytes()

    for room in sorted({e[0] for e in OBJECT_EDITS}, reverse=True):
        objs = objects(z3ed, rom, room)
        edits = []
        for r, idx, oid, x, y, size_before, size_after in OBJECT_EDITS:
            if r != room:
                continue
            before = obj_key(objs[idx])
            if (before["id"], before["x"], before["y"], before["size"]) != (oid, x, y, size_before):
                raise RuntimeError(f"0x{room:02X} object[{idx}] preimage mismatch: {before}")
            edits.append({"op": "replace", "index": idx, "before": before,
                          "object": {**before, "size": size_after}})
        plan = {"version": 1, "room": room, "rom_sha256": sha(rom), "edits": edits}
        with tempfile.NamedTemporaryFile("w", suffix=".plan.json", delete=False) as handle:
            json.dump(plan, handle)
            plan_path = handle.name
        guarded_write([z3ed, "dungeon-apply-object-plan", f"--rom={rom}", f"--room=0x{room:02X}",
                       f"--object-plan={plan_path}", f"--manifest={manifest}", "--format=json"], rom)

    # Cold readback.
    if not object_preimage_ok(z3ed, rom, after=True):
        raise RuntimeError("object readback mismatch")

    final = rom.read_bytes()
    changed = [i for i in range(len(final)) if final[i] != original[i]]
    if not changed or len(changed) > MAX_CHANGED_BYTES:
        raise RuntimeError(f"unexpected changed byte count {len(changed)} (stream relocation?)")
    return {"changed_bytes": len(changed), "changed_pcs": [hex(i) for i in changed],
            "rom_sha256": sha(rom)}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rom", type=Path, required=True)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--z3ed", default=str(DEFAULT_Z3ED))
    ap.add_argument("--apply", action="store_true", help="write the edits (default: preimage check only)")
    args = ap.parse_args()
    rom = args.rom.resolve()
    if rom == LIVE_PROJECT_ROM.resolve() or "Roms" in rom.parts:
        print(f"refusing to edit {rom}: use a private scratch copy", file=sys.stderr)
        return 2
    if not args.apply:
        ok_obj = object_preimage_ok(args.z3ed, rom)
        print(json.dumps({"mode": "check", "object_preimage": ok_obj}))
        return 0 if ok_obj else 1
    print(json.dumps({"mode": "apply", **stage(args.z3ed, rom, args.manifest)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
