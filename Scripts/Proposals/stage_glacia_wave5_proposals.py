#!/usr/bin/env python3
"""Stage Wave 5 D5 Glacia Estate room-scale proposals on a private ROM copy via z3ed.

Proposals composed (all 100% compatible with stage_glacia_ice_chutes.py):
  1. 0xBF (B1 Blue): West retreat door (2,47) Double Shutter 0x18 -> Normal 0x00.
  2. 0xBE (B1 Blue): Corner sill magic pot 0x00BC at (43,56) + COW pot_item 0x0C.
  3. 0x9E (B2 Red):  Unlock redundant internal Small Key door N(46,36) 0x1C -> 0x00
                     and place symmetric NE alcove supply pots at (40,7) 0x0B & (54,7) 0x0C.
  4. 0xDB (1F Manor): Relocate open-floor floating pots (47,47) & (15,47) into the
                      NW/NE foyer alcove corners (8,40) & (54,40).
  5. 0xAD (1F Drop): Boss-drop vigil before $AC — NW/NE corner supply pots
                     (37,40) 0x0B Heart & (57,40) 0x0C Small Magic framing the 4-pillar drop.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

REPO_ROOT = Path(__file__).resolve().parents[2]
LIVE_YAZEPROJ = Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj"
FORBIDDEN_DIRS = (
    LIVE_YAZEPROJ.resolve(),
    (REPO_ROOT / "Roms").resolve(),
    (REPO_ROOT / "DevBuilds").resolve(),
    Path.home().joinpath("src/hobby/oracle-of-secrets/Roms").resolve(),
    Path.home().joinpath("src/hobby/oracle-of-secrets/DevBuilds").resolve(),
)


def refuse_unsafe_path(path: Path) -> None:
    resolved = path.resolve()
    for part in (*path.parts, *resolved.parts):
        if part.casefold() in ("roms", "devbuilds") or part.casefold().endswith(".yazeproj"):
            raise ValueError(f"refusing protected output directory inside path: {path}")
    for forbidden in FORBIDDEN_DIRS:
        if resolved == forbidden or forbidden in resolved.parents:
            raise ValueError(f"refusing protected path: {resolved}")


def _run_z3ed(z3ed: str, rom: Path, cmd: str, room: str, *options: str) -> dict:
    argv = [z3ed, cmd, f"--rom={rom}", f"--room={room}", "--format=json", *options]
    proc = subprocess.run(argv, capture_output=True, text=True)
    if proc.returncode != 0:
        raise ValueError(f"{cmd} {room} failed (rc={proc.returncode}): {proc.stderr.strip()} {proc.stdout.strip()}")
    idx = proc.stdout.find("{")
    if idx < 0:
        raise ValueError(f"{cmd} {room} emitted no JSON: {proc.stdout.strip()}")
    return json.loads(proc.stdout[idx:])


def _door_type(z3ed: str, rom: Path, room: str, tx: int, ty: int) -> int:
    info = _run_z3ed(z3ed, rom, "dungeon-describe-room", room)
    matches = [d for d in info.get("doors", []) if d["tile_x"] == tx and d["tile_y"] == ty]
    if len(matches) != 1:
        raise ValueError(f"{room} expected 1 door at ({tx},{ty}), found {len(matches)}: {info.get('doors', [])}")
    return int(matches[0]["type_id"], 16)


def _list_objects(z3ed: str, rom: Path, room: str) -> list[dict]:
    return _run_z3ed(z3ed, rom, "dungeon-list-objects", room)["Dungeon Room Objects"]["objects"]


def _has_object(objs: list[dict], oid: int, x: int, y: int, layer: int = 0) -> bool:
    return any(o["id"] == oid and o["x"] == x and o["y"] == y and o["layer"] == layer for o in objs)


def _append_pot_item_if_missing(z3ed: str, rom: Path, manifest: Path, room: str, x: int, y: int, item_hex: str) -> str:
    info = _run_z3ed(z3ed, rom, "dungeon-list-pot-items", room)["Dungeon Pot Items"]
    target_item = int(item_hex, 16)
    for row in info.get("items", []):
        if row["tile_x"] == x and row["tile_y"] == y:
            if int(row["item_id"], 16) != target_item:
                raise ValueError(f"{room} pot_item at ({x},{y}) already holds {row['item_id']}, expected {item_hex}")
            return "already_applied"
    sp = int(info["stream_pc"], 16)
    ep = int(info["stream_end_pc"], 16)
    sha = hashlib.sha256(rom.read_bytes()[sp:ep]).hexdigest()
    res = _run_z3ed(
        z3ed, rom, "dungeon-append-pot-item", room,
        f"--x={x}", f"--y={y}", f"--item={item_hex}",
        f"--expect-count={info['item_count']}",
        f"--expect-stream-sha256={sha}",
        f"--manifest={manifest}",
        "--write",
    )
    if res.get("Append Pot Item", {}).get("status") != "success":
        raise ValueError(f"{room} append-pot-item ({x},{y}) unexpected response: {res}")
    return "applied"


def _place_if_missing(z3ed: str, rom: Path, manifest: Path, room: str, oid_hex: str, x: int, y: int, size: int = 0, layer: int = 0) -> str:
    oid = int(oid_hex, 16)
    objs = _list_objects(z3ed, rom, room)
    if _has_object(objs, oid, x, y, layer):
        return "already_applied"
    res = _run_z3ed(
        z3ed, rom, "dungeon-place-object", room,
        f"--id={oid_hex}", f"--x={x}", f"--y={y}", f"--size={size}", f"--layer={layer}",
        f"--manifest={manifest}", "--write",
    )
    if res.get("Place Object", {}).get("preflight_status") != "passed":
        raise ValueError(f"{room} place-object {oid_hex} ({x},{y}) failed preflight: {res}")
    return "applied"


def stage_proposals(source_rom: Path, manifest_path: Path, work_dir: Path, z3ed: str = "z3ed") -> dict:
    work_dir.mkdir(parents=True, exist_ok=True)
    staged = work_dir / "glacia-wave5-candidate.sfc"
    shutil.copyfile(source_rom, staged)
    staged.chmod(0o644)
    mf = manifest_path.resolve(strict=True)
    log: dict[str, object] = {
        "source_sha256": hashlib.sha256(source_rom.read_bytes()).hexdigest(),
        "actions": [],
    }
    actions: list[dict[str, str]] = log["actions"]  # type: ignore[assignment]

    # 1. 0xBF West Retreat Door (2,47) 0x18 -> 0x00
    bf_type = _door_type(z3ed, staged, "0xBF", 2, 47)
    if bf_type == 0x18:
        _run_z3ed(z3ed, staged, "dungeon-set-door-type", "0xBF", "--x=2", "--y=47",
                  "--expect-type=0x18", "--type=0x00", f"--manifest={mf}", "--write")
        actions.append({"room": "0xBF", "op": "west_retreat_door_0x00", "status": "applied"})
    elif bf_type == 0x00:
        actions.append({"room": "0xBF", "op": "west_retreat_door_0x00", "status": "already_applied"})
    else:
        raise ValueError(f"0xBF door (2,47) unexpected type {bf_type:#04x}")
    if _door_type(z3ed, staged, "0xBF", 2, 47) != 0x00:
        raise ValueError("0xBF west retreat door failed cold readback")

    # 2. 0xBE Corner Sill Magic Pot (43,56) + 0x0C
    actions.append({"room": "0xBE", "op": "place_pot_43_56",
                    "status": _place_if_missing(z3ed, staged, mf, "0xBE", "0x00BC", 43, 56)})
    actions.append({"room": "0xBE", "op": "pot_item_43_56_0x0C",
                    "status": _append_pot_item_if_missing(z3ed, staged, mf, "0xBE", 43, 56, "0x0C")})

    # 3. 0x9E Unlock redundant internal Small Key door N(46,36) + NE alcove corner pots
    n9e_type = _door_type(z3ed, staged, "0x9E", 46, 36)
    if n9e_type == 0x1C:
        _run_z3ed(z3ed, staged, "dungeon-set-door-type", "0x9E", "--x=46", "--y=36",
                  "--expect-type=0x1C", "--type=0x00", f"--manifest={mf}", "--write")
        actions.append({"room": "0x9E", "op": "unlock_internal_key_door_46_36", "status": "applied"})
    elif n9e_type == 0x00:
        actions.append({"room": "0x9E", "op": "unlock_internal_key_door_46_36", "status": "already_applied"})
    else:
        raise ValueError(f"0x9E door (46,36) unexpected type {n9e_type:#04x}")
    if _door_type(z3ed, staged, "0x9E", 46, 36) != 0x00:
        raise ValueError("0x9E door (46,36) failed cold readback")

    for x, y, item in ((40, 7, "0x0B"), (54, 7, "0x0C")):
        actions.append({"room": "0x9E", "op": f"place_pot_{x}_{y}",
                        "status": _place_if_missing(z3ed, staged, mf, "0x9E", "0x00BC", x, y)})
        actions.append({"room": "0x9E", "op": f"pot_item_{x}_{y}_{item}",
                        "status": _append_pot_item_if_missing(z3ed, staged, mf, "0x9E", x, y, item)})

    # 4. 0xDB Relocate floating open-floor pots (47,47) & (15,47) -> alcove corners (8,40) & (54,40)
    db_objs = _list_objects(z3ed, staged, "0xDB")
    relocated_done = _has_object(db_objs, 0x00BC, 8, 40) and _has_object(db_objs, 0x00BC, 54, 40) and \
                     not _has_object(db_objs, 0x00BC, 15, 47) and not _has_object(db_objs, 0x00BC, 47, 47)
    if relocated_done:
        actions.append({"room": "0xDB", "op": "relocate_foyer_floating_pots", "status": "already_applied"})
    else:
        # Remove highest matching index first so lower index stays invariant.
        matches = sorted(
            [(idx, o["x"], o["y"]) for idx, o in enumerate(db_objs)
             if o["id"] == 0x00BC and o["layer"] == 0 and o["size"] == 0 and (o["x"], o["y"]) in ((15, 47), (47, 47))],
            reverse=True,
        )
        if len(matches) != 2:
            raise ValueError(f"0xDB expected floating pots at (15,47) and (47,47), found {matches}")
        for idx, rx, ry in matches:
            _run_z3ed(
                z3ed, staged, "dungeon-remove-object", "0xDB",
                f"--index={idx}", "--expect-id=0x00BC", f"--expect-x={rx}", f"--expect-y={ry}",
                "--expect-size=0", "--expect-layer=0", f"--manifest={mf}", "--write",
            )
        _place_if_missing(z3ed, staged, mf, "0xDB", "0x00BC", 8, 40)
        _place_if_missing(z3ed, staged, mf, "0xDB", "0x00BC", 54, 40)
        actions.append({"room": "0xDB", "op": "relocate_foyer_floating_pots", "status": "applied"})

    # 5. 0xAD Boss Antechamber Drop Vigil: NW/NE corner supply pots (37,40) 0x0B & (57,40) 0x0C
    for oid, x, y, label in (
        ("0x00BC", 37, 40, "pot_37_40"),
        ("0x00BC", 57, 40, "pot_57_40"),
    ):
        actions.append({"room": "0xAD", "op": f"place_{label}",
                        "status": _place_if_missing(z3ed, staged, mf, "0xAD", oid, x, y)})
    for x, y, item in ((37, 40, "0x0B"), (57, 40, "0x0C")):
        actions.append({"room": "0xAD", "op": f"pot_item_{x}_{y}_{item}",
                        "status": _append_pot_item_if_missing(z3ed, staged, mf, "0xAD", x, y, item)})

    log["staged_rom"] = staged
    log["staged_sha256"] = hashlib.sha256(staged.read_bytes()).hexdigest()
    return log


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True, help="read-only authoring ROM")
    parser.add_argument("--manifest", type=Path, required=True, help="matching hack_manifest.json")
    parser.add_argument("--z3ed", default="z3ed")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--stage-dir", type=Path, help="private destination directory outside Roms/ and .yazeproj")
    args = parser.parse_args(argv)

    try:
        out_dir: Path | None = None
        if args.stage_dir:
            refuse_unsafe_path(args.stage_dir)
            out_dir = args.stage_dir.resolve()
            out_dir.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(dir=out_dir) as tmp:
            result = stage_proposals(args.rom, args.manifest, Path(tmp), z3ed=args.z3ed)
            staged: Path = result.pop("staged_rom")  # type: ignore[assignment]
            digest = str(result["staged_sha256"])
            if out_dir is not None:
                target = out_dir / staged.name
                if target.is_symlink():
                    raise ValueError(f"invalid symlink target: {target}")
                try:
                    os.link(staged, target)
                except FileExistsError:
                    if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != digest:
                        raise ValueError(f"stage target already exists with different bytes: {target}")
                result["target_rom"] = str(target)
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, ValueError, KeyError, IndexError) as exc:
        print(f"stage_glacia_wave5_proposals: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
