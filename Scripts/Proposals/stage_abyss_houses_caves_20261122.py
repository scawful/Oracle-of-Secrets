#!/usr/bin/env python3
"""Stage the 19 edited non-FOS Eon Abyss house/windmill/cave/volcanic rooms.

Reads declarative object & door plans from `Data/dungeons/abyss_houses_caves_20261122.json`,
applies guarded `z3ed dungeon-apply-object-plan` and `z3ed dungeon-set-door-type`
operations (plus CAS-guarded stacked-door byte update on Room `0x107` where two
door entries share `(46, 58)`), and cold-reads back every modified room via `z3ed`.

Never modifies `--rom` in-place, live `.yazeproj/`, `Roms/`, `DevBuilds/`, or the
main checkout.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RECIPE_PATH = ROOT / "Data" / "dungeons" / "abyss_houses_caves_20261122.json"
MANIFEST_GEN = ROOT / "Scripts" / "Generate" / "generate_hack_manifest.py"
MAIN_CHECKOUT = Path("/Users/scawful/src/hobby/oracle-of-secrets")
LIVE_YAZEPROJ = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj")

# Room 0x005 Shrine of Origins must remain byte-for-byte untouched by this stager
# (preserving compatibility in either order with stage_shrine_origins.py).
ROOM_05_PTR_PC = 0x0F8000 + 0x005 * 3


def snes_to_pc(addr: int) -> int:
    """Convert LoROM SNES address to PC offset."""
    return ((addr & 0x7F0000) >> 1) | (addr & 0x7FFF)


def sha256_bytes(data: bytes) -> str:
    """Return lowercase SHA-256 hex digest for raw bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    """Return lowercase SHA-256 hex digest for a file."""
    return sha256_bytes(path.read_bytes())


def object_signature(records: list[dict[str, Any]]) -> str:
    """Deterministic SHA-256 over normalized room object dicts."""
    return hashlib.sha256(json.dumps(records, separators=(",", ":")).encode("utf-8")).hexdigest()


def resolve_z3ed(explicit: str | None) -> str:
    """Locate a working z3ed binary."""
    if explicit:
        return explicit
    env_bin = os.environ.get("YAZE_Z3ED")
    if env_bin and Path(env_bin).is_file():
        return env_bin
    which_bin = shutil.which("z3ed")
    if which_bin:
        return which_bin
    local_bin = Path.home() / ".local" / "bin" / "z3ed"
    if local_bin.is_file():
        return str(local_bin)
    raise FileNotFoundError("z3ed binary not found via --z3ed, YAZE_Z3ED, PATH, or ~/.local/bin/z3ed")


def assert_safe_output_path(path: Path, source_rom: Path) -> None:
    """Reject protected live paths and in-place overwrites of the read-only input ROM."""
    resolved = path.resolve()
    src_resolved = source_rom.resolve()
    if resolved == src_resolved:
        raise ValueError(f"Refusing to modify input --rom in place: {resolved}")
    for part in resolved.parts:
        low = part.casefold()
        if low == "roms" or low == "devbuilds" or low.endswith(".yazeproj"):
            raise ValueError(f"Refusing protected output path component '{part}': {resolved}")
    main_resolved = MAIN_CHECKOUT.resolve()
    if resolved == main_resolved or main_resolved in resolved.parents:
        raise ValueError(f"Refusing output path inside main checkout: {resolved}")
    yaze_resolved = LIVE_YAZEPROJ.resolve()
    if resolved == yaze_resolved or yaze_resolved in resolved.parents:
        raise ValueError(f"Refusing output path inside live .yazeproj bundle: {resolved}")


def sanitize_manifest_for_z3ed(manifest_doc: dict[str, Any]) -> dict[str, Any]:
    """Strip newer generator keys rejected by older z3ed schemas while preserving region/bank guards."""
    cleaned = dict(manifest_doc)
    cleaned.pop("source_sprite_sheets", None)
    gsr = cleaned.get("graphics_sheet_regions")
    if isinstance(gsr, dict) and "reserved_sheets" in gsr:
        cleaned["graphics_sheet_regions"] = {k: v for k, v in gsr.items() if k != "reserved_sheets"}
    return cleaned


def prepare_manifest(explicit_manifest: Path | None, rom_path: Path, work_dir: Path) -> Path:
    """Return a private z3ed-compatible manifest JSON inside work_dir without mutating sources."""
    if explicit_manifest is not None:
        raw = json.loads(explicit_manifest.resolve(strict=True).read_text(encoding="utf-8"))
    else:
        gen_path = work_dir / "generated_hack_manifest.json"
        proc = subprocess.run(
            [
                sys.executable,
                str(MANIFEST_GEN),
                "--root",
                str(ROOT),
                "--dev-rom",
                str(rom_path),
                "--rom",
                str(rom_path),
                "--hook-source",
                "python-scan",
                "--experimental-page-tile16",
                "-o",
                str(gen_path),
            ],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Manifest generation failed: {proc.stderr.strip()} {proc.stdout.strip()}")
        raw = json.loads(gen_path.read_text(encoding="utf-8"))
    out_manifest = work_dir / "z3ed_manifest.json"
    out_manifest.write_text(json.dumps(sanitize_manifest_for_z3ed(raw), indent=2), encoding="utf-8")
    return out_manifest


def run_z3ed(z3ed_bin: str, *args: str) -> dict[str, Any]:
    """Execute a z3ed command with --format=json and return parsed JSON output."""
    proc = subprocess.run([z3ed_bin, *args, "--format=json"], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"z3ed {' '.join(args)} failed (rc={proc.returncode}): {proc.stderr.strip()} {proc.stdout.strip()}")
    return json.loads(proc.stdout)


def read_room_objects(z3ed_bin: str, rom: Path, room_hex: str) -> list[dict[str, int]]:
    """Read normalized object list dicts (`id`, `x`, `y`, `size`, `list`) via z3ed."""
    data = run_z3ed(z3ed_bin, "dungeon-list-objects", f"--room={room_hex}", f"--rom={rom}")
    rows = data["Dungeon Room Objects"]["objects"]
    return [{k: int(row[k]) for k in ("id", "x", "y", "size")} | {"list": int(row["layer"])} for row in rows]


def read_room_doors(z3ed_bin: str, rom: Path, room_hex: str) -> list[dict[str, Any]]:
    """Read door entries via `z3ed dungeon-describe-room`."""
    data = run_z3ed(z3ed_bin, "dungeon-describe-room", f"--room={room_hex}", f"--rom={rom}")
    return list(data.get("doors", []))


def apply_object_room(
    z3ed_bin: str,
    private_rom: Path,
    manifest: Path,
    room_hex: str,
    spec: dict[str, Any],
    work_dir: Path,
) -> dict[str, Any]:
    """Apply or verify idempotency of one room's object plan via dry-run -> write -> readback."""
    current = read_room_objects(z3ed_bin, private_rom, room_hex)
    current_sig = object_signature(current)
    if current_sig == spec["after_sha256"]:
        return {"room": room_hex, "status": "already_staged", "objects": len(current)}
    if current_sig != spec["before_sha256"]:
        raise ValueError(
            f"Room {room_hex} object stream preimage mismatch: got {current_sig}, "
            f"expected before={spec['before_sha256']} or after={spec['after_sha256']}"
        )

    operations: list[dict[str, Any]] = [
        {"op": "remove", "index": int(item["index"]), "before": item["before"]}
        for item in spec["remove"]
    ]
    operations.extend(
        {
            "op": "replace",
            "index": int(item["index"]),
            "before": item["before"],
            "object": item["object"],
        }
        for item in spec["replace"]
    )
    operations.extend({"op": "append", "object": obj} for obj in spec["append"])

    plan_path = work_dir / f"plan_{room_hex}.json"
    plan_path.write_text(
        json.dumps(
            {
                "version": 1,
                "room": int(room_hex, 16),
                "rom_sha256": sha256_file(private_rom),
                "edits": operations,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    pre_dry_hash = sha256_file(private_rom)
    dry_res = run_z3ed(
        z3ed_bin,
        "dungeon-apply-object-plan",
        f"--room={room_hex}",
        f"--object-plan={plan_path}",
        f"--manifest={manifest}",
        f"--rom={private_rom}",
    )
    if dry_res.get("preflight_status") != "passed":
        raise RuntimeError(f"Room {room_hex} object dry-run preflight failed: {dry_res}")
    if sha256_file(private_rom) != pre_dry_hash:
        raise RuntimeError(f"Room {room_hex} object dry-run unexpectedly modified ROM")

    write_res = run_z3ed(
        z3ed_bin,
        "dungeon-apply-object-plan",
        f"--room={room_hex}",
        f"--object-plan={plan_path}",
        f"--manifest={manifest}",
        "--write",
        f"--rom={private_rom}",
    )
    if write_res.get("write_status") != "success" or not write_res.get("verified_reload"):
        raise RuntimeError(f"Room {room_hex} object write failed: {write_res}")

    cold = read_room_objects(z3ed_bin, private_rom, room_hex)
    cold_sig = object_signature(cold)
    if cold_sig != spec["after_sha256"]:
        raise ValueError(
            f"Room {room_hex} cold readback signature mismatch: got {cold_sig}, expected {spec['after_sha256']}"
        )
    return {
        "room": room_hex,
        "status": "staged",
        "objects_before": spec["before_count"],
        "objects_after": len(cold),
    }


def apply_door_edit(
    z3ed_bin: str,
    private_rom: Path,
    manifest: Path,
    edit: dict[str, Any],
) -> dict[str, Any]:
    """Apply or verify idempotency of one structural door fix with CAS and cold readback."""
    room_hex = edit["room"]
    x, y = int(edit["x"]), int(edit["y"])
    expect_hex = edit["expect_type"]
    target_hex = edit["target_type"]
    mode = edit["mode"]
    doors = read_room_doors(z3ed_bin, private_rom, room_hex)

    if mode == "z3ed_set_door_type":
        matches = [d for d in doors if int(d["tile_x"]) == x and int(d["tile_y"]) == y]
        if len(matches) != 1:
            raise ValueError(f"{room_hex} expected unique door at ({x},{y}), got {matches}")
        cur_type = int(matches[0]["type_id"], 16)
        target_type = int(target_hex, 16)
        expect_type = int(expect_hex, 16)
        if cur_type == target_type:
            return {"room": room_hex, "x": x, "y": y, "status": "already_staged", "type": target_hex}
        if cur_type != expect_type:
            raise ValueError(f"{room_hex} door ({x},{y}) expected {expect_hex}, got 0x{cur_type:02X}")

        pre_dry_hash = sha256_file(private_rom)
        run_z3ed(
            z3ed_bin,
            "dungeon-set-door-type",
            f"--room={room_hex}",
            f"--x={x}",
            f"--y={y}",
            f"--expect-type={expect_hex}",
            f"--type={target_hex}",
            f"--manifest={manifest}",
            f"--rom={private_rom}",
        )
        if sha256_file(private_rom) != pre_dry_hash:
            raise RuntimeError(f"{room_hex} door dry-run modified ROM")

        write_res = run_z3ed(
            z3ed_bin,
            "dungeon-set-door-type",
            f"--room={room_hex}",
            f"--x={x}",
            f"--y={y}",
            f"--expect-type={expect_hex}",
            f"--type={target_hex}",
            f"--manifest={manifest}",
            "--write",
            f"--rom={private_rom}",
        )
        if not write_res.get("Set Door Type", {}).get("verified_reload"):
            raise RuntimeError(f"{room_hex} door write failed: {write_res}")
    elif mode == "cas_stream_tail_stacked_door":
        # Two door entries share (46,58) in 0x107 ([0] door + [1] Exit Marker 0x12);
        # z3ed dungeon-set-door-type rejects multiple doors at identical coordinates.
        idx = int(edit["door_index"])
        cur_type = int(doors[idx]["type_id"], 16)
        target_type = int(target_hex, 16)
        expect_type = int(expect_hex, 16)
        if cur_type == target_type:
            return {"room": room_hex, "x": x, "y": y, "status": "already_staged", "type": target_hex}
        if cur_type != expect_type:
            raise ValueError(f"{room_hex} door[{idx}] expected {expect_hex}, got 0x{cur_type:02X}")

        buf = bytearray(private_rom.read_bytes())
        rid = int(room_hex, 16)
        ptr_off = snes_to_pc(0x1F8000) + rid * 3
        stream_pc = snes_to_pc(int.from_bytes(buf[ptr_off : ptr_off + 3], "little"))
        before_tail = bytes.fromhex(edit["before_tail_hex"])
        after_tail = bytes.fromhex(edit["after_tail_hex"])
        found = buf.find(before_tail, stream_pc, stream_pc + 0x400)
        if found == -1:
            raise ValueError(f"{room_hex} expected stacked door tail not found at PC 0x{stream_pc:06X}")
        buf[found : found + len(before_tail)] = after_tail
        private_rom.write_bytes(bytes(buf))
    else:
        raise ValueError(f"Unsupported door edit mode: {mode}")

    doors_after = read_room_doors(z3ed_bin, private_rom, room_hex)
    check_idx = int(edit.get("door_index", 0)) if mode == "cas_stream_tail_stacked_door" else None
    if check_idx is not None:
        observed = int(doors_after[check_idx]["type_id"], 16)
    else:
        observed = int([d for d in doors_after if int(d["tile_x"]) == x and int(d["tile_y"]) == y][0]["type_id"], 16)
    if observed != int(target_hex, 16):
        raise ValueError(f"{room_hex} door cold readback mismatch: got 0x{observed:02X}, expected {target_hex}")
    return {"room": room_hex, "x": x, "y": y, "status": "staged", "type": target_hex}


def stage_rom(
    source_rom: Path,
    dest_rom: Path,
    z3ed_bin: str,
    manifest_path: Path | None = None,
    recipe_path: Path = RECIPE_PATH,
) -> dict[str, Any]:
    """Copy source_rom to dest_rom, apply all room object & door edits, and return a structured receipt."""
    assert_safe_output_path(dest_rom, source_rom)
    recipe = json.loads(recipe_path.read_text(encoding="utf-8"))
    dest_rom.parent.mkdir(parents=True, exist_ok=True)

    source_bytes = source_rom.read_bytes()
    before_sha = sha256_bytes(source_bytes)
    ptr05_before = (
        int.from_bytes(source_bytes[ROOM_05_PTR_PC : ROOM_05_PTR_PC + 3], "little")
        if len(source_bytes) >= ROOM_05_PTR_PC + 3
        else None
    )
    stream05_pc = snes_to_pc(ptr05_before) if ptr05_before is not None else 0
    stream05_slice_before = (
        source_bytes[stream05_pc : stream05_pc + 185]
        if ptr05_before is not None and stream05_pc + 185 <= len(source_bytes)
        else b""
    )

    with tempfile.TemporaryDirectory(prefix="abyss-hc-work-") as tmp_str:
        work_dir = Path(tmp_str)
        # Stage in temp work_dir so z3ed's automatic *_backup_* files never pollute output directories.
        working_rom = work_dir / "working.sfc"
        shutil.copyfile(source_rom, working_rom)
        working_rom.chmod(0o644)
        z3ed_manifest = prepare_manifest(manifest_path, source_rom, work_dir)
        room_results = [
            apply_object_room(z3ed_bin, working_rom, z3ed_manifest, room_hex, spec, work_dir)
            for room_hex, spec in recipe["rooms"].items()
        ]
        door_results = [
            apply_door_edit(z3ed_bin, working_rom, z3ed_manifest, edit)
            for edit in recipe["door_edits"]
        ]
        dest_bytes = working_rom.read_bytes()
        shutil.copyfile(working_rom, dest_rom)
        dest_rom.chmod(0o644)
    if ptr05_before is not None:
        ptr05_after = int.from_bytes(dest_bytes[ROOM_05_PTR_PC : ROOM_05_PTR_PC + 3], "little")
        if ptr05_after != ptr05_before or (
            stream05_slice_before and dest_bytes[stream05_pc : stream05_pc + 185] != stream05_slice_before
        ):
            raise RuntimeError("Staging unexpectedly modified Room 0x005 Shrine of Origins stream/pointer")

    after_sha = sha256_bytes(dest_bytes)
    return {
        "recipe_version": recipe["version"],
        "source_rom_sha256": before_sha,
        "staged_rom_sha256": after_sha,
        "staged_rom": str(dest_rom),
        "idempotent_noop": before_sha == after_sha,
        "edited_rooms": room_results,
        "door_edits": door_results,
        "untouched_clean_rooms": recipe["untouched_clean_rooms"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True, help="Read-only base ROM path")
    parser.add_argument("--manifest", type=Path, default=None, help="Optional matching hack_manifest.json")
    parser.add_argument("--z3ed", default=None, help="Path to z3ed binary")
    parser.add_argument("--recipe", type=Path, default=RECIPE_PATH, help="Recipe JSON path")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Stage in temporary directory and verify without keeping output")
    mode.add_argument("--stage-dir", type=Path, help="Output directory for abyss_houses_caves_20261122.sfc")
    mode.add_argument("--output", type=Path, help="Explicit output .sfc path")
    args = parser.parse_args(argv)

    source_rom = args.rom.resolve(strict=True)
    z3ed_bin = resolve_z3ed(args.z3ed)

    if args.dry_run:
        pre_source_sha = sha256_file(source_rom)
        with tempfile.TemporaryDirectory(prefix="abyss-hc-dry-") as td:
            receipt = stage_rom(source_rom, Path(td) / "dry_run_staged.sfc", z3ed_bin, args.manifest, args.recipe)
            receipt["mode"] = "dry-run"
            receipt["staged_rom"] = "(discarded)"
        if sha256_file(source_rom) != pre_source_sha:
            raise RuntimeError("Input --rom was mutated during dry-run")
    else:
        dest = (args.output if args.output else args.stage_dir / "abyss_houses_caves_20261122.sfc")
        receipt = stage_rom(source_rom, dest, z3ed_bin, args.manifest, args.recipe)
        receipt["mode"] = "stage"

    if args.format == "json":
        print(json.dumps(receipt, indent=2))
    else:
        print(
            f"[{receipt['mode']}] source={receipt['source_rom_sha256'][:12]} "
            f"staged={receipt['staged_rom_sha256'][:12]} noop={receipt['idempotent_noop']} "
            f"rooms={len(receipt['edited_rooms'])} doors={len(receipt['door_edits'])}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
