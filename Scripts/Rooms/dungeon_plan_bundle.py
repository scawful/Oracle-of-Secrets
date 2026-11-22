#!/usr/bin/env python3
"""Hash-bound multi-room dungeon staging and promotion runner.

Applies an ordered manifest of room edits (object_plan, custom_collision_json,
sprite_edits, room_header_edits) against a SHA-256-verified base ROM using
guarded dry-run -> write -> cold-readback execution via z3ed. Optionally runs
dungeon_route_audit.py, dungeon_drop_audit.py, and validate_minecart_starts.py,
and emits a deterministic JSON receipt with exact byte-diff spans.

Dry-run by default: pass --write to materialize --out (or --in-place on an
explicitly unprotected scratch ROM). Protected directories (*.yazeproj, Roms/,
DevBuilds/) are refused unless --allow-protected is explicitly passed.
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

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from dungeon_pit_compiler import parse_int, resolve_z3ed  # noqa: E402

PROTECTED_DIR_NAMES = {"Roms", "DevBuilds"}
STEP_TYPES = (
    "object_plan",
    "custom_collision_json",
    "sprite_edits",
    "room_header_edits",
)


class BundleError(RuntimeError):
    """Raised when bundle validation, safety guards, or z3ed execution fails."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_protected_path(path: Path) -> str | None:
    """Return the matched protected path pattern if path sits in a protected root."""
    for part in path.resolve().parts:
        if part in PROTECTED_DIR_NAMES:
            return f"{part}/"
        if part.endswith(".yazeproj"):
            return "*.yazeproj"
    return None


def resolve_write_target(
    rom_path: Path,
    out_path: Path | None,
    *,
    in_place: bool,
    write: bool,
    allow_protected: bool,
) -> Path | None:
    """Validate and resolve the target ROM write path without mutating anything."""
    rom_resolved = rom_path.resolve()
    if in_place:
        if out_path is not None and out_path.resolve() != rom_resolved:
            raise BundleError("--in-place cannot be combined with a different --out path")
        target: Path | None = rom_resolved
    elif out_path is not None:
        out_resolved = out_path.resolve()
        if out_resolved == rom_resolved or (
            out_resolved.exists() and rom_resolved.exists() and out_resolved.samefile(rom_resolved)
        ):
            raise BundleError(
                f"Refusing in-place overwrite of --rom ({rom_resolved}) without --in-place"
            )
        target = out_resolved
    else:
        if write:
            raise BundleError("--write requires --out <path> or --in-place")
        target = None

    if target is not None:
        protected = is_protected_path(target)
        if protected and not allow_protected:
            raise BundleError(
                f"Refusing write target inside protected path ({protected}): {target}; "
                "pass --allow-protected only when explicitly intended"
            )
    return target


def compute_byte_diff_spans(before: bytes, after: bytes) -> dict:
    """Compute sorted contiguous [begin, end) byte-diff intervals."""
    min_len = min(len(before), len(after))
    spans: list[dict] = []
    start: int | None = None
    changed_total = 0

    for offset in range(min_len):
        if before[offset] != after[offset]:
            changed_total += 1
            if start is None:
                start = offset
        elif start is not None:
            spans.append(
                {
                    "begin": f"0x{start:06X}",
                    "end": f"0x{offset:06X}",
                    "length": offset - start,
                }
            )
            start = None

    if len(before) != len(after):
        tail_start = start if start is not None else min_len
        tail_end = max(len(before), len(after))
        changed_total += abs(len(after) - len(before))
        spans.append(
            {
                "begin": f"0x{tail_start:06X}",
                "end": f"0x{tail_end:06X}",
                "length": tail_end - tail_start,
            }
        )
    elif start is not None:
        spans.append(
            {
                "begin": f"0x{start:06X}",
                "end": f"0x{min_len:06X}",
                "length": min_len - start,
            }
        )

    return {
        "before_size": len(before),
        "after_size": len(after),
        "changed_bytes_total": changed_total,
        "span_count": len(spans),
        "spans": spans,
    }


def _run_z3ed_json(z3ed: Path, args: list[str]) -> dict:
    proc = subprocess.run([str(z3ed), *args, "--format=json"], capture_output=True, text=True)
    text = proc.stdout
    if proc.returncode != 0 or "{" not in text:
        raise BundleError(
            f"z3ed {' '.join(args)} failed (rc={proc.returncode}): "
            f"{(proc.stderr or text).strip()}"
        )
    return json.loads(text[text.index("{") :])


def _resolve_manifest_ref(raw_path: str | Path, base_dir: Path) -> Path:
    p = Path(raw_path)
    return p if p.is_absolute() else (base_dir / p).resolve()


def _step_object_plan(
    step: dict,
    idx: int,
    stage_rom: Path,
    base_sha: str,
    manifest_dir: Path,
    z3ed: Path,
    tmp_dir: Path,
) -> dict:
    if "plan" in step:
        plan = dict(step["plan"])
        plan_source = "inline"
    elif "path" in step:
        plan_path = _resolve_manifest_ref(step["path"], manifest_dir)
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        plan_source = str(step["path"])
    else:
        raise BundleError(f"Step {idx} (object_plan) requires 'path' or inline 'plan'")

    if plan.get("version") != 1:
        raise BundleError(f"Step {idx} object_plan version must be 1")
    room = parse_int(step.get("room", plan["room"]), f"steps[{idx}].room")
    declared_sha = str(plan.get("rom_sha256", "")).lower()
    if len(declared_sha) != 64:
        raise BundleError(f"Step {idx} object_plan requires 64-char rom_sha256")

    current_sha = sha256_bytes(stage_rom.read_bytes())
    strict = bool(step.get("strict_rom_sha256", False))
    if strict and declared_sha != current_sha:
        raise BundleError(
            f"Step {idx} object_plan strict rom_sha256 mismatch: {declared_sha} != {current_sha}"
        )
    if declared_sha not in (base_sha, current_sha):
        raise BundleError(
            f"Step {idx} object_plan rom_sha256 {declared_sha} matches neither base ({base_sha}) nor staged ({current_sha})"
        )

    plan_for_apply = dict(plan)
    plan_for_apply["rom_sha256"] = current_sha
    tmp_plan = tmp_dir / f"step_{idx:02d}_plan.json"
    tmp_plan.write_text(json.dumps(plan_for_apply, indent=2) + "\n", encoding="utf-8")

    common_args = [
        "dungeon-apply-object-plan",
        f"--room=0x{room:X}",
        f"--rom={stage_rom}",
        f"--object-plan={tmp_plan}",
    ]
    if step.get("manifest"):
        common_args.append(f"--manifest={_resolve_manifest_ref(step['manifest'], manifest_dir)}")
    if step.get("experimental_page_tile16", True):
        common_args.append("--experimental-page-tile16")

    dry_res = _run_z3ed_json(z3ed, common_args)
    if dry_res.get("preflight_status") != "passed" or dry_res.get("rom_file_written"):
        raise BundleError(f"Step {idx} object_plan dry-run failed: {dry_res}")

    write_res = _run_z3ed_json(z3ed, [*common_args, "--write"])
    if write_res.get("write_status") != "success" or not write_res.get("rom_file_written"):
        raise BundleError(f"Step {idx} object_plan write failed: {write_res}")

    readback = _run_z3ed_json(
        z3ed, ["dungeon-object-extents", f"--room=0x{room:X}", f"--rom={stage_rom}"]
    )
    ext = readback.get("Dungeon Object Extents", {})
    if ext.get("status") != "success" or ext.get("total_objects") != dry_res.get("objects_after"):
        raise BundleError(
            f"Step {idx} object_plan cold readback mismatch: expected {dry_res.get('objects_after')}, got {ext.get('total_objects')}"
        )

    return {
        "index": idx,
        "type": "object_plan",
        "room": f"0x{room:03X}",
        "source": plan_source,
        "declared_rom_sha256": declared_sha,
        "applied_rom_sha256": current_sha,
        "status": "passed",
        "dry_run": {
            "preflight_status": dry_res.get("preflight_status"),
            "objects_before": dry_res.get("objects_before"),
            "objects_after": dry_res.get("objects_after"),
            "changed_bytes": dry_res.get("changed_bytes"),
            "write_ranges": dry_res.get("write_ranges", []),
        },
        "write": {
            "write_status": write_res.get("write_status"),
            "verified_reload": write_res.get("verified_reload"),
            "changed_bytes": write_res.get("changed_bytes"),
        },
        "readback": {
            "status": ext.get("status"),
            "total_objects": ext.get("total_objects"),
        },
    }


def _step_custom_collision(
    step: dict,
    idx: int,
    stage_rom: Path,
    manifest_dir: Path,
    z3ed: Path,
    tmp_dir: Path,
) -> dict:
    if "data" in step:
        cc_data = step["data"]
        cc_source = "inline"
    elif "path" in step:
        cc_path = _resolve_manifest_ref(step["path"], manifest_dir)
        cc_data = json.loads(cc_path.read_text(encoding="utf-8"))
        cc_source = str(step["path"])
    else:
        raise BundleError(f"Step {idx} (custom_collision_json) requires 'path' or inline 'data'")

    rooms = cc_data.get("rooms")
    if not isinstance(rooms, list) or not rooms:
        raise BundleError(f"Step {idx} custom_collision_json requires nonempty 'rooms' list")

    tmp_cc = tmp_dir / f"step_{idx:02d}_cc.json"
    tmp_cc.write_text(json.dumps(cc_data, indent=2) + "\n", encoding="utf-8")

    base_args = [
        "dungeon-import-custom-collision-json",
        f"--in={tmp_cc}",
        f"--rom={stage_rom}",
    ]
    if step.get("replace_all"):
        base_args.append("--replace-all")
    if step.get("force"):
        base_args.append("--force")

    dry_raw = _run_z3ed_json(z3ed, [*base_args, "--dry-run"]).get("Custom Collision Import", {})
    if dry_raw.get("status") != "success":
        raise BundleError(f"Step {idx} custom_collision_json dry-run failed: {dry_raw}")

    write_raw = _run_z3ed_json(z3ed, base_args).get("Custom Collision Import", {})
    if write_raw.get("status") != "success":
        raise BundleError(f"Step {idx} custom_collision_json write failed: {write_raw}")

    room_ids = [parse_int(entry["room_id"], "room_id") for entry in rooms]
    export_out = tmp_dir / f"step_{idx:02d}_cc_readback.json"
    _run_z3ed_json(
        z3ed,
        [
            "dungeon-export-custom-collision-json",
            f"--rooms={','.join(f'0x{r:X}' for r in room_ids)}",
            f"--out={export_out}",
            f"--rom={stage_rom}",
        ],
    )
    exported = json.loads(export_out.read_text(encoding="utf-8")).get("rooms", [])
    exported_by_room = {parse_int(r["room_id"], "room_id"): r.get("tiles", []) for r in exported}
    for entry in rooms:
        rid = parse_int(entry["room_id"], "room_id")
        expected_tiles = {tuple(t) for t in entry.get("tiles", [])}
        actual_tiles = {tuple(t) for t in exported_by_room.get(rid, [])}
        if not expected_tiles <= actual_tiles:
            raise BundleError(
                f"Step {idx} custom_collision_json readback missing tiles in room 0x{rid:02X}"
            )

    return {
        "index": idx,
        "type": "custom_collision_json",
        "rooms": [f"0x{r:03X}" for r in room_ids],
        "source": cc_source,
        "status": "passed",
        "dry_run": {
            "status": dry_raw.get("status"),
            "imported_room_entries": dry_raw.get("imported_room_entries"),
            "changed_rooms": dry_raw.get("changed_rooms"),
        },
        "write": {
            "status": write_raw.get("status"),
            "populated_rooms": write_raw.get("populated_rooms"),
            "changed_rooms": write_raw.get("changed_rooms"),
        },
        "readback": {
            "exported_rooms": len(exported),
            "tile_counts": {f"0x{r:03X}": len(exported_by_room.get(r, [])) for r in room_ids},
        },
    }


def _step_sprite_edits(
    step: dict,
    idx: int,
    stage_rom: Path,
    z3ed: Path,
) -> dict:
    room = parse_int(step["room"], f"steps[{idx}].room")
    ops = step["edits"] if "edits" in step else [step]
    if not isinstance(ops, list) or not ops:
        raise BundleError(f"Step {idx} (sprite_edits) requires nonempty 'edits'")

    op_receipts = []
    for op_i, op in enumerate(ops):
        kind = op.get("op")
        args_tail: list[str] = []
        if kind == "place":
            spr_id = parse_int(op["id"], f"steps[{idx}].edits[{op_i}].id")
            args_tail = [
                "dungeon-place-sprite",
                f"--room=0x{room:X}",
                f"--id=0x{spr_id:02X}",
                f"--x={parse_int(op['x'], 'x')}",
                f"--y={parse_int(op['y'], 'y')}",
            ]
            if "subtype" in op and op["subtype"] is not None:
                args_tail.append(f"--subtype={parse_int(op['subtype'], 'subtype')}")
            if "layer" in op and op["layer"] is not None:
                args_tail.append(f"--layer={parse_int(op['layer'], 'layer')}")
            key = "Place Sprite"
        elif kind == "move":
            args_tail = [
                "dungeon-move-sprite",
                f"--room=0x{room:X}",
                f"--index={parse_int(op['index'], 'index')}",
                f"--x={parse_int(op['x'], 'x')}",
                f"--y={parse_int(op['y'], 'y')}",
            ]
            key = "Move Sprite"
        elif kind == "remove":
            args_tail = ["dungeon-remove-sprite", f"--room=0x{room:X}"]
            if "index" in op and op["index"] is not None:
                args_tail.append(f"--index={parse_int(op['index'], 'index')}")
            else:
                args_tail.extend(
                    [f"--x={parse_int(op['x'], 'x')}", f"--y={parse_int(op['y'], 'y')}"]
                )
            key = "Remove Sprite"
        else:
            raise BundleError(f"Step {idx} sprite_edits[{op_i}] unsupported op {kind!r}")

        args_tail.append(f"--rom={stage_rom}")
        if step.get("experimental_page_tile16", True):
            args_tail.append("--experimental-page-tile16")

        dry_res = _run_z3ed_json(z3ed, args_tail).get(key, {})
        if dry_res.get("preflight_status") not in (None, "passed"):
            raise BundleError(f"Step {idx} sprite_edits[{op_i}] dry-run failed: {dry_res}")

        write_res = _run_z3ed_json(z3ed, [*args_tail, "--write"]).get(key, {})
        if write_res.get("preflight_status") not in (None, "passed"):
            raise BundleError(f"Step {idx} sprite_edits[{op_i}] write failed: {write_res}")

        op_receipts.append(
            {
                "op": kind,
                "dry_run_preflight": dry_res.get("preflight_status", "passed"),
                "sprites_before": write_res.get("sprites_before"),
                "sprites_after": write_res.get("sprites_after"),
            }
        )

    readback = _run_z3ed_json(
        z3ed, ["dungeon-list-sprites", f"--room=0x{room:X}", f"--rom={stage_rom}"]
    ).get("Dungeon Room Sprites", {})
    if readback.get("status") != "success":
        raise BundleError(f"Step {idx} sprite_edits cold readback failed: {readback}")

    return {
        "index": idx,
        "type": "sprite_edits",
        "room": f"0x{room:03X}",
        "status": "passed",
        "operations": op_receipts,
        "readback": {
            "status": readback.get("status"),
            "total_sprites": readback.get("total_sprites"),
        },
    }


def _step_room_header_edits(
    step: dict,
    idx: int,
    stage_rom: Path,
    z3ed: Path,
) -> dict:
    room = parse_int(step["room"], f"steps[{idx}].room")
    ops = step["edits"] if "edits" in step else [step]
    if not isinstance(ops, list) or not ops:
        raise BundleError(f"Step {idx} (room_header_edits) requires nonempty 'edits'")

    op_receipts = []
    for op_i, op in enumerate(ops):
        prop = op.get("property")
        if not prop or "value" not in op:
            raise BundleError(f"Step {idx} room_header_edits[{op_i}] needs 'property' and 'value'")
        value = str(op["value"])
        base_args = [
            "dungeon-set-room-property",
            f"--room=0x{room:X}",
            f"--property={prop}",
            f"--value={value}",
            f"--rom={stage_rom}",
        ]
        if step.get("experimental_page_tile16", True):
            base_args.append("--experimental-page-tile16")

        dry_res = _run_z3ed_json(z3ed, [*base_args, "--dry-run"]).get(
            "Dungeon Room Property Set", {}
        )
        if dry_res.get("status") != "success" or dry_res.get("preflight_status") != "passed":
            raise BundleError(f"Step {idx} room_header_edits[{op_i}] dry-run failed: {dry_res}")

        write_res = _run_z3ed_json(z3ed, base_args).get("Dungeon Room Property Set", {})
        if write_res.get("status") != "success":
            raise BundleError(f"Step {idx} room_header_edits[{op_i}] write failed: {write_res}")

        op_receipts.append(
            {
                "property": prop,
                "value": value,
                "dry_run_preflight": dry_res.get("preflight_status"),
                "changed_bytes": write_res.get("changed_bytes"),
            }
        )

    header_res = _run_z3ed_json(
        z3ed, ["dungeon-room-header", f"--room=0x{room:X}", f"--rom={stage_rom}"]
    ).get("Room Header Debug", {})
    if header_res.get("room_id") != room:
        raise BundleError(f"Step {idx} room_header_edits cold readback room mismatch: {header_res}")

    return {
        "index": idx,
        "type": "room_header_edits",
        "room": f"0x{room:03X}",
        "status": "passed",
        "operations": op_receipts,
        "readback": {
            "room_id_hex": header_res.get("room_id_hex"),
            "raw_bytes": header_res.get("raw_bytes"),
        },
    }


def _run_post_checks(
    checks: dict,
    stage_rom: Path,
    manifest_dir: Path,
    z3ed: Path,
    tmp_dir: Path,
    project_context: Path | None,
    cli_symbols: Path | None,
) -> dict:
    results: dict = {}
    route_cache: dict[int, Path] = {}

    route_audits = checks.get("route_audits", [])
    if route_audits:
        route_results = []
        for i, entry in enumerate(route_audits):
            room = parse_int(entry["room"], f"checks.route_audits[{i}].room")
            out_json = tmp_dir / f"route_{room:03X}_{i}.json"
            cmd = [
                sys.executable,
                str(HERE / "dungeon_route_audit.py"),
                "--rom",
                str(stage_rom),
                "--room",
                f"0x{room:X}",
                "--z3ed",
                str(z3ed),
                "--json",
                str(out_json),
                "--fail-on-findings",
            ]
            if entry.get("intent"):
                cmd.extend(["--intent", str(_resolve_manifest_ref(entry["intent"], manifest_dir))])
            pc = entry.get("project_context")
            if pc:
                cmd.extend(["--project-context", str(_resolve_manifest_ref(pc, manifest_dir))])
            elif project_context:
                cmd.extend(["--project-context", str(project_context)])
            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode != 0:
                raise BundleError(
                    f"route_audit room 0x{room:03X} failed (rc={proc.returncode}): "
                    f"{(proc.stderr or proc.stdout).strip()}"
                )
            route_cache[room] = out_json
            report = json.loads(out_json.read_text(encoding="utf-8"))
            route_results.append(
                {
                    "room": report.get("room"),
                    "status": "passed",
                    "route_count": len(report.get("routes", [])),
                    "pit_mask_count": len(report.get("pit_masks", [])),
                    "wall_contact_count": len(report.get("wall_contacts", [])),
                }
            )
        results["route_audits"] = route_results

    drop_audits = checks.get("drop_audits", [])
    if drop_audits:
        drop_results = []
        for i, entry in enumerate(drop_audits):
            contract_path = _resolve_manifest_ref(entry["contract"], manifest_dir)
            contract = json.loads(contract_path.read_text(encoding="utf-8"))
            src_room = parse_int(
                entry.get("source_room", contract["source_room"]), "drop.source_room"
            )
            dst_room = parse_int(
                entry.get("destination_room", contract["destination_room"]),
                "drop.destination_room",
            )
            for rid in (src_room, dst_room):
                if rid not in route_cache:
                    rj = tmp_dir / f"drop_route_{rid:03X}.json"
                    cmd = [
                        sys.executable,
                        str(HERE / "dungeon_route_audit.py"),
                        "--rom",
                        str(stage_rom),
                        "--room",
                        f"0x{rid:X}",
                        "--z3ed",
                        str(z3ed),
                        "--json",
                        str(rj),
                    ]
                    if project_context:
                        cmd.extend(["--project-context", str(project_context)])
                    proc = subprocess.run(cmd, capture_output=True, text=True)
                    if proc.returncode != 0:
                        raise BundleError(
                            f"drop_audit route snapshot for 0x{rid:03X} failed: {proc.stderr.strip()}"
                        )
                    route_cache[rid] = rj

            drop_proc = subprocess.run(
                [
                    sys.executable,
                    str(HERE / "dungeon_drop_audit.py"),
                    "--source",
                    str(route_cache[src_room]),
                    "--destination",
                    str(route_cache[dst_room]),
                    "--contract",
                    str(contract_path),
                ],
                capture_output=True,
                text=True,
            )
            if drop_proc.returncode != 0:
                raise BundleError(
                    f"drop_audit[{i}] failed (rc={drop_proc.returncode}): "
                    f"{(drop_proc.stderr or drop_proc.stdout).strip()}"
                )
            drop_report = json.loads(drop_proc.stdout)
            drop_results.append(
                {
                    "source_room": f"0x{src_room:03X}",
                    "destination_room": f"0x{dst_room:03X}",
                    "passed": drop_report.get("passed"),
                    "sample_count": drop_report.get("sample_count"),
                    "status": "passed",
                }
            )
        results["drop_audits"] = drop_results

    minecart_cfg = checks.get("validate_minecart_starts")
    if minecart_cfg:
        cfg = minecart_cfg if isinstance(minecart_cfg, dict) else {}
        sym_ref = cfg.get("symbols") or cli_symbols
        if not sym_ref:
            raise BundleError(
                "checks.validate_minecart_starts requires --symbols or checks.validate_minecart_starts.symbols"
            )
        sym_path = _resolve_manifest_ref(sym_ref, manifest_dir) if isinstance(sym_ref, str) else sym_ref
        tracks = str(cfg.get("tracks", "all"))
        mc_proc = subprocess.run(
            [
                sys.executable,
                str(HERE.parent / "Validate" / "validate_minecart_starts.py"),
                "--rom",
                str(stage_rom),
                "--symbols",
                str(sym_path),
                "--tracks",
                tracks,
                "--format",
                "json",
            ],
            capture_output=True,
            text=True,
        )
        if mc_proc.returncode != 0:
            raise BundleError(
                f"validate_minecart_starts failed (rc={mc_proc.returncode}): "
                f"{(mc_proc.stderr or mc_proc.stdout).strip()}"
            )
        mc_report = json.loads(mc_proc.stdout)
        results["validate_minecart_starts"] = {
            "status": mc_report.get("status", "pass"),
            "issue_count": mc_report.get("issue_count", 0),
            "tracks": tracks,
        }

    return results


def run_bundle(
    manifest: dict,
    *,
    manifest_dir: Path,
    rom_path: Path,
    out_path: Path | None = None,
    in_place: bool = False,
    write: bool = False,
    allow_protected: bool = False,
    z3ed: Path | None = None,
    project_context: Path | None = None,
    cli_symbols: Path | None = None,
) -> dict:
    """Execute a hash-bound multi-room dungeon bundle in dry-run or --write mode."""
    if not isinstance(manifest, dict):
        raise BundleError("Bundle manifest must be a JSON object")
    schema_version = manifest.get("schema_version", 1)
    if schema_version != 1:
        raise BundleError(f"Unsupported bundle manifest schema_version: {schema_version!r}")

    expected_base_sha = manifest.get("base_rom_sha256")
    if not isinstance(expected_base_sha, str) or len(expected_base_sha) != 64:
        raise BundleError("Bundle manifest requires 64-character hex base_rom_sha256")
    expected_base_sha = expected_base_sha.lower()

    steps = manifest.get("steps")
    if not isinstance(steps, list) or not steps:
        raise BundleError("Bundle manifest requires a nonempty ordered 'steps' list")

    target = resolve_write_target(
        rom_path,
        out_path,
        in_place=in_place,
        write=write,
        allow_protected=allow_protected,
    )

    if not rom_path.is_file():
        raise BundleError(f"Source ROM does not exist: {rom_path}")
    base_bytes = rom_path.read_bytes()
    actual_base_sha = sha256_bytes(base_bytes)
    if actual_base_sha != expected_base_sha:
        raise BundleError(
            f"Base ROM SHA-256 mismatch: manifest expects {expected_base_sha}, actual is {actual_base_sha}"
        )

    z3ed_bin = resolve_z3ed(z3ed) if z3ed is not None else resolve_z3ed(None)
    pc_path = project_context
    if pc_path is None and manifest.get("project_context"):
        pc_path = _resolve_manifest_ref(manifest["project_context"], manifest_dir)

    step_receipts: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="oos-plan-bundle-") as td:
        tmp_dir = Path(td)
        stage_rom = tmp_dir / "staged.sfc"
        stage_rom.write_bytes(base_bytes)

        for idx, step in enumerate(steps):
            if not isinstance(step, dict):
                raise BundleError(f"steps[{idx}] must be an object")
            kind = step.get("type") or step.get("kind")
            if kind not in STEP_TYPES:
                raise BundleError(
                    f"steps[{idx}] unsupported type {kind!r}; expected one of {STEP_TYPES}"
                )
            if kind == "object_plan":
                rec = _step_object_plan(
                    step, idx, stage_rom, expected_base_sha, manifest_dir, z3ed_bin, tmp_dir
                )
            elif kind == "custom_collision_json":
                rec = _step_custom_collision(
                    step, idx, stage_rom, manifest_dir, z3ed_bin, tmp_dir
                )
            elif kind == "sprite_edits":
                rec = _step_sprite_edits(step, idx, stage_rom, z3ed_bin)
            else:
                rec = _step_room_header_edits(step, idx, stage_rom, z3ed_bin)
            step_receipts.append(rec)

        checks_cfg = manifest.get("checks", {})
        if not isinstance(checks_cfg, dict):
            raise BundleError("manifest.checks must be an object")
        check_results = _run_post_checks(
            checks_cfg, stage_rom, manifest_dir, z3ed_bin, tmp_dir, pc_path, cli_symbols
        )

        final_bytes = stage_rom.read_bytes()
        final_sha = sha256_bytes(final_bytes)
        byte_diff = compute_byte_diff_spans(base_bytes, final_bytes)

        if write:
            assert target is not None
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, atomic_name = tempfile.mkstemp(prefix=".bundle-", dir=str(target.parent))
            atomic_path = Path(atomic_name)
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(final_bytes)
                os.replace(atomic_path, target)
            except BaseException:
                atomic_path.unlink(missing_ok=True)
                raise
            written_sha = sha256_bytes(target.read_bytes())
            if written_sha != final_sha:
                raise BundleError("Written ROM hash verification failed after atomic replace")

    return {
        "schema_version": 1,
        "mode": "write" if write else "dry-run",
        "rom_written": bool(write),
        "base_rom_sha256": expected_base_sha,
        "final_rom_sha256": final_sha,
        "out_path": str(target) if (write and target is not None) else None,
        "step_count": len(step_receipts),
        "steps": step_receipts,
        "checks": check_results,
        "byte_diff": byte_diff,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path, help="Declarative bundle JSON manifest")
    parser.add_argument("--rom", required=True, type=Path, help="Base ROM matching base_rom_sha256")
    parser.add_argument("--out", type=Path, help="Output ROM path (required for --write unless --in-place)")
    parser.add_argument(
        "--in-place",
        action="store_true",
        help="Allow modifying --rom in place (refused on protected paths without --allow-protected)",
    )
    parser.add_argument(
        "--write",
        action="store_true",
        help="Promote staged edits to --out (default is dry-run with zero non-temp mutations)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Explicitly request dry-run mode (default when --write is omitted)",
    )
    parser.add_argument(
        "--allow-protected",
        action="store_true",
        help="Allow writing inside *.yazeproj, Roms/, or DevBuilds/ (never enabled by default)",
    )
    parser.add_argument("--receipt", type=Path, help="Write deterministic JSON receipt to this path")
    parser.add_argument("--z3ed", type=Path, default=None, help="Path to z3ed binary")
    parser.add_argument("--project-context", type=Path, default=None, help="Optional .yaze context for route audits")
    parser.add_argument("--symbols", type=Path, default=None, help="Optional WLA .sym for validate_minecart_starts")
    args = parser.parse_args(argv)

    try:
        if args.dry_run and args.write:
            raise BundleError("--dry-run and --write are mutually exclusive")
        manifest_path = args.manifest.resolve()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        receipt = run_bundle(
            manifest,
            manifest_dir=manifest_path.parent,
            rom_path=args.rom,
            out_path=args.out,
            in_place=args.in_place,
            write=args.write,
            allow_protected=args.allow_protected,
            z3ed=args.z3ed,
            project_context=args.project_context,
            cli_symbols=args.symbols,
        )
        text = json.dumps(receipt, indent=2) + "\n"
        if args.receipt:
            args.receipt.parent.mkdir(parents=True, exist_ok=True)
            args.receipt.write_text(text, encoding="utf-8")
        print(text, end="")
        return 0
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError, BundleError) as error:
        print(f"dungeon_plan_bundle: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
