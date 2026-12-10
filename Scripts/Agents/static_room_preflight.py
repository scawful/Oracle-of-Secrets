#!/usr/bin/env python3
"""Static dungeon room preflight gate via z3ed before launching Mesen2.

Runs read-only static checks (`dungeon-doctor`, `dungeon-object-validate`, and
`dungeon-design-audit` when supported by the installed `z3ed` binary) across an
explicit room scope or all rooms in a ROM. Exit 0 iff the ROM and `z3ed` binary
are valid, at least one static check ran, and all supported checks report zero
errors.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

SCHEMA_ID = "oos.static_room_preflight.v1"
DEFAULT_Z3ED = Path("~/.local/yaze/dev/current/z3ed").expanduser()
DEFAULT_ROM = Path(
    "~/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"
).expanduser()
REQUIRED_CHECKS = (
    "dungeon-doctor",
    "dungeon-object-validate",
    "dungeon-design-audit",
)
# Optional pack members (enabled with --full-pack). Unsupported z3ed cmds skip.
OPTIONAL_CHECKS = (
    "dungeon-path-audit",
    "dungeon-sprite-load-audit",
    "stair-door-semantic",
)
DEFAULT_TIMEOUT_S = 120
REPO_ROOT = Path(__file__).resolve().parents[2]


def format_room_id(room_id: int) -> str:
    """Format a numeric room ID as a standard 0x-prefixed hex literal."""
    return f"0x{room_id:02X}"


def parse_room_token(token: str) -> int:
    """Parse one room ID token (`0x56`, `$56`, or decimal) into an integer."""
    raw = token.strip()
    if not raw:
        raise ValueError("empty room token")
    if raw.startswith("$"):
        value = int(raw[1:], 16)
    elif raw.lower().startswith("0x"):
        value = int(raw[2:], 16)
    else:
        value = int(raw, 10)
    if value < 0 or value > 0xFFFF:
        raise ValueError(f"room ID out of range [0, 0xFFFF]: {raw!r}")
    return value


def parse_room_ids(raw_values: list[str] | None) -> list[int]:
    """Parse repeated/comma-separated room tokens, preserving order without duplicates."""
    seen: set[int] = set()
    rooms: list[int] = []
    for entry in raw_values or []:
        for part in str(entry).split(","):
            part_s = part.strip()
            if not part_s:
                continue
            rid = parse_room_token(part_s)
            if rid not in seen:
                seen.add(rid)
                rooms.append(rid)
    return rooms


def _extract_rooms_from_obj(obj: Any, seen: set[int], out: list[int]) -> None:
    if isinstance(obj, int) and not isinstance(obj, bool):
        if obj not in seen:
            seen.add(obj)
            out.append(obj)
        return
    if isinstance(obj, str):
        for rid in parse_room_ids([obj]):
            if rid not in seen:
                seen.add(rid)
                out.append(rid)
        return
    if isinstance(obj, list):
        for item in obj:
            if isinstance(item, dict):
                for key in ("room", "room_id", "rooms"):
                    if key in item:
                        _extract_rooms_from_obj(item[key], seen, out)
            else:
                _extract_rooms_from_obj(item, seen, out)


def load_manifest_scope(manifest_path: Path) -> tuple[Path | None, list[int]]:
    """Extract optional ROM path and room IDs from a JSON manifest/packet."""
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"manifest must be a JSON object: {manifest_path}")

    rom_path: Path | None = None
    for key in ("rom", "rom_path", "playable_rom", "candidate_rom"):
        val = data.get(key)
        if isinstance(val, str) and val.strip():
            rom_path = Path(val.strip()).expanduser()
            break
    if rom_path is None and isinstance(data.get("playtest"), dict):
        val = data["playtest"].get("rom")
        if isinstance(val, str) and val.strip():
            rom_path = Path(val.strip()).expanduser()

    seen: set[int] = set()
    rooms: list[int] = []
    for key in ("rooms", "room_ids", "room", "targets", "items", "checks"):
        if key in data:
            _extract_rooms_from_obj(data[key], seen, rooms)
    return rom_path, rooms


def _run_cmd(cmd: list[str], *, timeout: int) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            cmd,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except subprocess.TimeoutExpired as exc:
        return (
            124,
            exc.stdout if isinstance(exc.stdout, str) else "",
            f"command timed out after {timeout}s: {' '.join(cmd)}",
        )
    except OSError as exc:
        return 127, "", f"failed to execute {cmd[0]}: {exc}"


def _parse_json_output(stdout: str, stderr: str) -> tuple[dict[str, Any] | None, str | None]:
    text = (stdout or "").strip()
    if not text:
        err = (stderr or "").strip() or "empty JSON output"
        return None, err
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed, None
        return None, f"expected JSON object, got {type(parsed).__name__}"
    except json.JSONDecodeError:
        decoder = json.JSONDecoder()
        for idx, ch in enumerate(text):
            if ch != "{":
                continue
            try:
                parsed, _ = decoder.raw_decode(text[idx:])
                if isinstance(parsed, dict):
                    return parsed, None
            except json.JSONDecodeError:
                continue
        snippet = text[:240].replace("\n", " ")
        return None, f"invalid JSON output: {snippet}"


def probe_z3ed_commands(
    z3ed: Path,
    commands: tuple[str, ...] = REQUIRED_CHECKS,
    *,
    timeout: int = DEFAULT_TIMEOUT_S,
) -> dict[str, Any]:
    """Probe which required z3ed subcommands exist via --list-commands / help."""
    rc, out, err = _run_cmd([str(z3ed), "--list-commands"], timeout=timeout)
    listed: set[str] = set()
    if rc == 0 and out.strip():
        for line in out.splitlines():
            match = re.match(r"^\s*([a-z0-9][a-z0-9-]*)\b", line)
            if match:
                listed.add(match.group(1))

    supported: dict[str, bool] = {}
    probe_method = "list-commands" if listed else "help-fallback"
    for cmd in commands:
        if listed:
            supported[cmd] = cmd in listed
            continue
        h_rc, h_out, _ = _run_cmd([str(z3ed), "help", cmd], timeout=timeout)
        supported[cmd] = h_rc == 0 and "unknown command" not in h_out.lower()

    return {
        "probe_method": probe_method,
        "list_rc": rc,
        "list_error": (err or "").strip() if rc != 0 else "",
        "supported": supported,
    }


def _check_dungeon_doctor(
    z3ed: Path,
    rom: Path,
    rooms: list[int],
    *,
    timeout: int,
) -> dict[str, Any]:
    targets = [format_room_id(r) for r in rooms] if rooms else [None]
    runs: list[dict[str, Any]] = []
    errors: list[str] = []
    warnings: list[str] = []
    error_count = 0
    warning_count = 0
    total_rooms = 0

    for room_arg in targets:
        cmd = [str(z3ed), "dungeon-doctor", f"--rom={rom}"]
        if room_arg is not None:
            cmd.append(f"--room={room_arg}")
        else:
            cmd.append("--all")
        cmd.append("--format=json")

        rc, out, err = _run_cmd(cmd, timeout=timeout)
        payload, parse_err = _parse_json_output(out, err)
        if parse_err is not None or payload is None:
            msg = f"dungeon-doctor ({room_arg or 'all'}): {parse_err}"
            errors.append(msg)
            error_count += 1
            runs.append({"room": room_arg or "ALL", "rc": rc, "error": parse_err})
            continue

        total_rooms += int(payload.get("total_rooms", 0) or 0)
        err_rooms = int(payload.get("error_rooms", 0) or 0)
        warn_rooms = int(payload.get("warning_rooms", 0) or 0)
        findings = payload.get("findings") or []

        finding_errs = 0
        finding_warns = 0
        for f in findings:
            if not isinstance(f, dict):
                continue
            sev = str(f.get("severity", "")).lower()
            rid = f.get("room", room_arg or "?")
            msg_txt = f.get("message") or f.get("summary") or json.dumps(f)
            if sev == "error":
                finding_errs += 1
                errors.append(f"dungeon-doctor room {rid}: {msg_txt}")
            elif sev == "warning":
                finding_warns += 1
                warnings.append(f"dungeon-doctor room {rid}: {msg_txt}")

        run_errs = max(err_rooms, finding_errs)
        run_warns = max(warn_rooms, finding_warns)
        if rc != 0 and run_errs == 0:
            run_errs = 1
            errors.append(
                f"dungeon-doctor ({room_arg or 'all'}) exited {rc}: {(err or out).strip()[:200]}"
            )
        if err_rooms > finding_errs:
            errors.append(
                f"dungeon-doctor ({room_arg or 'all'}): {err_rooms} error room(s)"
            )
        if warn_rooms > finding_warns:
            warnings.append(
                f"dungeon-doctor ({room_arg or 'all'}): {warn_rooms} warning room(s)"
            )

        error_count += run_errs
        warning_count += run_warns
        runs.append({"room": room_arg or "ALL", "rc": rc, "payload": payload})

    if rooms and len(runs) != len(rooms):
        errors.append(
            f"dungeon-doctor room scope mismatch: ran {len(runs)} != requested {len(rooms)}"
        )
        error_count += 1

    return {
        "command": "dungeon-doctor",
        "status": "passed" if error_count == 0 else "failed",
        "total_rooms": total_rooms,
        "error_count": error_count,
        "warning_count": warning_count,
        "errors": errors,
        "warnings": warnings,
        "runs": runs,
    }


def _check_dungeon_object_validate(
    z3ed: Path,
    rom: Path,
    rooms: list[int],
    *,
    timeout: int,
) -> dict[str, Any]:
    targets = [format_room_id(r) for r in rooms] if rooms else [None]
    runs: list[dict[str, Any]] = []
    errors: list[str] = []
    warnings: list[str] = []
    error_count = 0
    warning_count = 0
    total_objects = 0

    for room_arg in targets:
        cmd = [str(z3ed), "dungeon-object-validate", f"--rom={rom}"]
        if room_arg is not None:
            cmd.append(f"--room={room_arg}")
        cmd.append("--format=json")

        rc, out, err = _run_cmd(cmd, timeout=timeout)
        payload, parse_err = _parse_json_output(out, err)
        if parse_err is not None or payload is None:
            msg = f"dungeon-object-validate ({room_arg or 'all'}): {parse_err}"
            errors.append(msg)
            error_count += 1
            runs.append({"room": room_arg or "ALL", "rc": rc, "error": parse_err})
            continue

        total_objects += int(payload.get("object_count", 0) or 0)
        mismatches = int(payload.get("mismatch_count", 0) or 0)
        empty_traces = int(payload.get("empty_traces", 0) or 0)
        expected_empty = int(payload.get("expected_empty_traces", 0) or 0)
        label = room_arg or payload.get("room_id") or "ALL"

        run_errs = 0
        if mismatches > 0:
            run_errs += mismatches
            errors.append(
                f"dungeon-object-validate room {label}: {mismatches} draw mismatch(es)"
            )
        if empty_traces > expected_empty:
            unexpected = empty_traces - expected_empty
            run_errs += unexpected
            errors.append(
                f"dungeon-object-validate room {label}: {empty_traces} empty trace(s) > expected {expected_empty}"
            )
        if rc != 0 and run_errs == 0:
            run_errs = 1
            errors.append(
                f"dungeon-object-validate ({label}) exited {rc}: {(err or out).strip()[:200]}"
            )

        error_count += run_errs
        runs.append({"room": str(label), "rc": rc, "payload": payload})

    if rooms and len(runs) != len(rooms):
        errors.append(
            f"dungeon-object-validate room scope mismatch: ran {len(runs)} != requested {len(rooms)}"
        )
        error_count += 1

    return {
        "command": "dungeon-object-validate",
        "status": "passed" if error_count == 0 else "failed",
        "total_objects": total_objects,
        "error_count": error_count,
        "warning_count": warning_count,
        "errors": errors,
        "warnings": warnings,
        "runs": runs,
    }


def _check_dungeon_design_audit(
    z3ed: Path,
    rom: Path,
    rooms: list[int],
    *,
    timeout: int,
) -> dict[str, Any]:
    cmd = [str(z3ed), "dungeon-design-audit", f"--rom={rom}"]
    if rooms:
        cmd.append(f"--rooms={','.join(format_room_id(r) for r in rooms)}")
    else:
        cmd.append("--all")
    cmd.append("--format=json")

    rc, out, err = _run_cmd(cmd, timeout=timeout)
    raw, parse_err = _parse_json_output(out, err)
    if parse_err is not None or raw is None:
        return {
            "command": "dungeon-design-audit",
            "status": "failed",
            "error_count": 1,
            "warning_count": 0,
            "errors": [f"dungeon-design-audit: {parse_err}"],
            "warnings": [],
            "runs": [{"rc": rc, "error": parse_err}],
        }

    payload = raw.get("Dungeon Design Audit")
    if not isinstance(payload, dict):
        payload = raw

    errors: list[str] = []
    warnings: list[str] = []
    err_count = int(payload.get("error_count", 0) or 0)
    warn_count = int(payload.get("warning_count", 0) or 0)
    load_errors = payload.get("load_errors") or []
    findings = payload.get("findings") or []

    for item in load_errors:
        errors.append(f"dungeon-design-audit load error: {item}")
    for f in findings:
        if not isinstance(f, dict):
            continue
        sev = str(f.get("severity", "")).lower()
        rid = f.get("room", f.get("room_id", "?"))
        rule = f.get("rule", f.get("code", "audit"))
        msg_txt = f.get("message") or f.get("summary") or json.dumps(f)
        if sev == "error":
            errors.append(f"dungeon-design-audit room {rid} [{rule}]: {msg_txt}")
        elif sev == "warning":
            warnings.append(f"dungeon-design-audit room {rid} [{rule}]: {msg_txt}")

    total_errors = max(err_count, len(load_errors), len(errors))
    if rc != 0 and total_errors == 0:
        total_errors = 1
        errors.append(
            f"dungeon-design-audit exited {rc}: {(err or out).strip()[:200]}"
        )

    if rooms:
        requested = payload.get("rooms_requested")
        audited = payload.get("rooms_audited")
        if requested is not None and int(requested) < len(rooms):
            total_errors += 1
            errors.append(
                f"dungeon-design-audit rooms_requested={requested} < {len(rooms)}"
            )
        if audited is not None and int(audited) < len(rooms) and not load_errors:
            total_errors += 1
            errors.append(
                f"dungeon-design-audit rooms_audited={audited} < {len(rooms)}"
            )

    return {
        "command": "dungeon-design-audit",
        "status": "passed" if total_errors == 0 else "failed",
        "rooms_audited": payload.get("rooms_audited"),
        "error_count": total_errors,
        "warning_count": max(warn_count, len(warnings)),
        "errors": errors,
        "warnings": warnings,
        "runs": [{"rc": rc, "payload": payload}],
    }


def _check_path_audit(
    z3ed: Path, rom: Path, rooms: list[int], *, timeout: int
) -> dict[str, Any]:
    """Best-effort dungeon-path-audit for scoped rooms."""
    errors: list[str] = []
    warnings: list[str] = []
    runs: list[dict[str, Any]] = []
    targets = rooms or []
    if not targets:
        cmd = [str(z3ed), "dungeon-path-audit", f"--rom={rom}", "--format=json"]
        rc, out, err = _run_cmd(cmd, timeout=timeout)
        payload, parse_err = _parse_json_output(out, err)
        if parse_err or payload is None:
            errors.append(f"dungeon-path-audit: {parse_err or 'no payload'}")
        elif int(payload.get("error_count", 0) or 0) > 0 or rc != 0:
            errors.append(
                f"dungeon-path-audit errors={payload.get('error_count', rc)}"
            )
        runs.append({"rc": rc, "payload": payload})
    else:
        for rid in targets:
            cmd = [
                str(z3ed),
                "dungeon-path-audit",
                f"--rom={rom}",
                f"--room={format_room_id(rid)}",
                "--format=json",
            ]
            rc, out, err = _run_cmd(cmd, timeout=timeout)
            payload, parse_err = _parse_json_output(out, err)
            if parse_err or payload is None:
                # Some builds want --rooms plural; treat unsupported as skip soft.
                if "unknown" in (err or "").lower() or rc == 2:
                    warnings.append(f"path-audit unsupported for room {format_room_id(rid)}")
                else:
                    errors.append(f"path-audit {format_room_id(rid)}: {parse_err or err[:120]}")
            elif int(payload.get("error_count", 0) or 0) > 0:
                errors.append(
                    f"path-audit {format_room_id(rid)}: {payload.get('error_count')} errors"
                )
            runs.append({"room": format_room_id(rid), "rc": rc, "payload": payload})
    return {
        "command": "dungeon-path-audit",
        "status": "passed" if not errors else "failed",
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "runs": runs,
    }


def _check_sprite_load_audit(
    z3ed: Path, rom: Path, rooms: list[int], *, timeout: int
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    runs: list[dict[str, Any]] = []
    targets = [format_room_id(r) for r in rooms] if rooms else [None]
    for room_arg in targets:
        cmd = [str(z3ed), "dungeon-sprite-load-audit", f"--rom={rom}", "--format=json"]
        if room_arg:
            cmd.append(f"--room={room_arg}")
        rc, out, err = _run_cmd(cmd, timeout=timeout)
        payload, parse_err = _parse_json_output(out, err)
        if parse_err or payload is None:
            if "unknown" in (err or out or "").lower() or rc in (1, 2) and not out:
                warnings.append(f"sprite-load-audit unsupported ({room_arg or 'all'})")
            else:
                errors.append(
                    f"sprite-load-audit ({room_arg or 'all'}): {parse_err or (err or out)[:160]}"
                )
        else:
            err_count = int(payload.get("error_count", payload.get("errors", 0)) or 0)
            if isinstance(payload.get("errors"), list):
                err_count = len(payload["errors"])
            if err_count > 0 or (rc != 0 and err_count == 0):
                errors.append(
                    f"sprite-load-audit ({room_arg or 'all'}): {err_count or rc} error(s)"
                )
        runs.append({"room": room_arg or "ALL", "rc": rc, "payload": payload})
    return {
        "command": "dungeon-sprite-load-audit",
        "status": "passed" if not errors else "failed",
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "runs": runs,
    }


def _check_stair_door_semantic(
    z3ed: Path, rom: Path, rooms: list[int], *, timeout: int
) -> dict[str, Any]:
    rooms_dir = REPO_ROOT / "Scripts" / "Rooms"
    if str(rooms_dir) not in sys.path:
        sys.path.insert(0, str(rooms_dir))
    import stair_door_semantic_audit as stair_audit  # type: ignore

    if not rooms:
        return {
            "command": "stair-door-semantic",
            "status": "skipped_no_rooms",
            "error_count": 0,
            "warning_count": 1,
            "errors": [],
            "warnings": ["stair-door-semantic requires explicit --rooms"],
        }
    report = stair_audit.audit(rom=rom, rooms=rooms, z3ed=z3ed, timeout=timeout)
    return {
        "command": "stair-door-semantic",
        "status": "passed" if report.get("passed") else "failed",
        "error_count": len(report.get("errors") or []),
        "warning_count": 0,
        "errors": list(report.get("errors") or []),
        "warnings": [],
        "partner_table": report.get("partner_table"),
        "runs": [report],
    }


def run_preflight(
    *,
    rom: Path,
    rooms: list[int] | None = None,
    z3ed: Path = DEFAULT_Z3ED,
    allow_warnings: bool = True,
    timeout: int = DEFAULT_TIMEOUT_S,
    full_pack: bool = False,
) -> dict[str, Any]:
    """Run supported z3ed static room checks and return a structured gate report."""
    rom_path = rom.expanduser()
    z3ed_path = z3ed.expanduser()
    room_list = list(rooms or [])
    scope_labels = [format_room_id(r) for r in room_list] if room_list else ["ALL"]
    check_list = list(REQUIRED_CHECKS) + (list(OPTIONAL_CHECKS) if full_pack else [])

    pre_errors: list[str] = []
    if not rom_path.is_file():
        pre_errors.append(f"ROM not found: {rom_path}")
    if not z3ed_path.is_file():
        pre_errors.append(f"z3ed binary not found: {z3ed_path}")
    elif not os.access(z3ed_path, os.X_OK):
        pre_errors.append(f"z3ed binary is not executable: {z3ed_path}")

    if pre_errors:
        return {
            "schema": SCHEMA_ID,
            "passed": False,
            "exit_code": 1,
            "rom": str(rom_path),
            "z3ed": str(z3ed_path),
            "rooms": scope_labels,
            "allow_warnings": allow_warnings,
            "full_pack": full_pack,
            "probe": None,
            "supported_commands": [],
            "skipped_commands": [],
            "errors_count": len(pre_errors),
            "warnings_count": 0,
            "errors": pre_errors,
            "warnings": [],
            "checks": {},
        }

    z3ed_probe_cmds = [c for c in check_list if c != "stair-door-semantic"]
    probe = probe_z3ed_commands(z3ed_path, tuple(z3ed_probe_cmds), timeout=timeout)
    supported_map = dict(probe["supported"])
    supported_map["stair-door-semantic"] = True  # Python wrapper always available
    supported_cmds = [cmd for cmd in check_list if supported_map.get(cmd)]
    skipped_cmds = [cmd for cmd in check_list if not supported_map.get(cmd)]

    checks: dict[str, dict[str, Any]] = {}
    all_errors: list[str] = []
    all_warnings: list[str] = []
    total_errors = 0
    total_warnings = 0

    handlers = {
        "dungeon-doctor": _check_dungeon_doctor,
        "dungeon-object-validate": _check_dungeon_object_validate,
        "dungeon-design-audit": _check_dungeon_design_audit,
        "dungeon-path-audit": _check_path_audit,
        "dungeon-sprite-load-audit": _check_sprite_load_audit,
        "stair-door-semantic": _check_stair_door_semantic,
    }

    for cmd in check_list:
        if not supported_map.get(cmd):
            checks[cmd] = {
                "command": cmd,
                "status": "skipped_unsupported",
                "error_count": 0,
                "warning_count": 0,
                "errors": [],
                "warnings": [],
            }
            continue
        res = handlers[cmd](z3ed_path, rom_path, room_list, timeout=timeout)
        checks[cmd] = res
        total_errors += int(res.get("error_count", 0))
        total_warnings += int(res.get("warning_count", 0))
        all_errors.extend(res.get("errors", []))
        all_warnings.extend(res.get("warnings", []))

    required_supported = [cmd for cmd in REQUIRED_CHECKS if supported_map.get(cmd)]
    if not required_supported:
        total_errors += 1
        all_errors.append(
            f"none of {list(REQUIRED_CHECKS)} are supported by {z3ed_path}"
        )

    warn_fail = (not allow_warnings) and total_warnings > 0
    passed = total_errors == 0 and not warn_fail
    return {
        "schema": SCHEMA_ID,
        "passed": passed,
        "exit_code": 0 if passed else 1,
        "rom": str(rom_path),
        "z3ed": str(z3ed_path),
        "rooms": scope_labels,
        "allow_warnings": allow_warnings,
        "full_pack": full_pack,
        "probe": probe,
        "supported_commands": supported_cmds,
        "skipped_commands": skipped_cmds,
        "errors_count": total_errors,
        "warnings_count": total_warnings,
        "errors": all_errors,
        "warnings": all_warnings,
        "checks": checks,
    }


def render_text(report: dict[str, Any]) -> str:
    """Render concise human-readable static preflight report."""
    lines = [
        f"Static Room Preflight ({'PASS' if report['passed'] else 'FAIL'})",
        f"  ROM: {report['rom']}",
        f"  z3ed: {report['z3ed']}",
        f"  Rooms: {', '.join(report['rooms'])}",
        f"  Supported: {', '.join(report['supported_commands']) or 'none'}",
    ]
    if report["skipped_commands"]:
        lines.append(
            f"  Skipped (unsupported): {', '.join(report['skipped_commands'])}"
        )
    for cmd, chk in (report.get("checks") or {}).items():
        lines.append(
            f"  - {cmd}: {chk['status']} "
            f"(errors={chk['error_count']}, warnings={chk['warning_count']})"
        )
    for err in report["errors"]:
        lines.append(f"  ERROR: {err}")
    for warn in report["warnings"]:
        lines.append(f"  WARN: {warn}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rom", type=Path, default=None, help="Target ROM path.")
    ap.add_argument(
        "--rooms",
        action="append",
        default=[],
        help="Comma-separated room IDs (e.g. 0x56,0x57 or $56); repeatable.",
    )
    ap.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Optional JSON manifest supplying room IDs and/or ROM path.",
    )
    ap.add_argument(
        "--z3ed",
        type=Path,
        default=DEFAULT_Z3ED,
        help=f"Path to z3ed binary (default: {DEFAULT_Z3ED}).",
    )
    ap.add_argument(
        "--allow-warnings",
        action="store_true",
        default=True,
        help="Allow warnings without failing the gate (default: true; errors always fail).",
    )
    ap.add_argument(
        "--fail-on-warnings",
        action="store_true",
        help="Treat warnings as gate failures unless --allow-warnings overrides.",
    )
    ap.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT_S,
        help=f"Per-subcommand timeout in seconds (default: {DEFAULT_TIMEOUT_S}).",
    )
    ap.add_argument(
        "--full-pack",
        action="store_true",
        help="Also run path-audit, sprite-load-audit, and stair-door-semantic.",
    )
    ap.add_argument("--json", action="store_true", help="Emit JSON report to stdout.")
    args = ap.parse_args(argv)

    manifest_rom: Path | None = None
    manifest_rooms: list[int] = []
    if args.manifest is not None:
        manifest_path = args.manifest.expanduser()
        if not manifest_path.is_file():
            err_report = {
                "schema": SCHEMA_ID,
                "passed": False,
                "exit_code": 1,
                "rom": str(args.rom or DEFAULT_ROM),
                "z3ed": str(args.z3ed),
                "rooms": [],
                "supported_commands": [],
                "skipped_commands": [],
                "errors_count": 1,
                "warnings_count": 0,
                "errors": [f"manifest not found: {manifest_path}"],
                "warnings": [],
                "checks": {},
            }
            if args.json:
                print(json.dumps(err_report, indent=2))
            else:
                print(render_text(err_report), file=sys.stderr)
            return 1
        try:
            manifest_rom, manifest_rooms = load_manifest_scope(manifest_path)
        except (ValueError, json.JSONDecodeError) as exc:
            err_report = {
                "schema": SCHEMA_ID,
                "passed": False,
                "exit_code": 1,
                "rom": str(args.rom or DEFAULT_ROM),
                "z3ed": str(args.z3ed),
                "rooms": [],
                "supported_commands": [],
                "skipped_commands": [],
                "errors_count": 1,
                "warnings_count": 0,
                "errors": [f"invalid manifest {manifest_path}: {exc}"],
                "warnings": [],
                "checks": {},
            }
            if args.json:
                print(json.dumps(err_report, indent=2))
            else:
                print(render_text(err_report), file=sys.stderr)
            return 1

    try:
        cli_rooms = parse_room_ids(args.rooms)
    except ValueError as exc:
        err_report = {
            "schema": SCHEMA_ID,
            "passed": False,
            "exit_code": 1,
            "rom": str(args.rom or manifest_rom or DEFAULT_ROM),
            "z3ed": str(args.z3ed),
            "rooms": [],
            "supported_commands": [],
            "skipped_commands": [],
            "errors_count": 1,
            "warnings_count": 0,
            "errors": [f"invalid --rooms value: {exc}"],
            "warnings": [],
            "checks": {},
        }
        if args.json:
            print(json.dumps(err_report, indent=2))
        else:
            print(render_text(err_report), file=sys.stderr)
        return 1

    seen: set[int] = set()
    merged_rooms: list[int] = []
    for rid in manifest_rooms + cli_rooms:
        if rid not in seen:
            seen.add(rid)
            merged_rooms.append(rid)

    rom_path = args.rom if args.rom is not None else (manifest_rom or DEFAULT_ROM)
    allow_warn = not args.fail_on_warnings
    if "--allow-warnings" in (argv if argv is not None else sys.argv[1:]):
        allow_warn = True

    report = run_preflight(
        rom=rom_path,
        rooms=merged_rooms,
        z3ed=args.z3ed,
        allow_warnings=allow_warn,
        timeout=args.timeout,
        full_pack=bool(args.full_pack),
    )
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(render_text(report))
    return int(report["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
