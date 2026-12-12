#!/usr/bin/env python3
"""Stair/door semantic audit for spiral partner claims (0x138↔0x139).

Runs z3ed dungeon-design-audit (when available) and emits a partner table with
host tile, layer, and foot AABB. Exit non-zero on spiral_stair_anchor_mismatch
or door_seam errors for the requested rooms.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

SCHEMA_ID = "oos.stair_door_semantic_audit.v1"
DEFAULT_Z3ED = Path("~/.local/yaze/dev/current/z3ed").expanduser()
SPIRAL_A = 0x138
SPIRAL_B = 0x139
HOST_TILE = 0x001
STAIR_RULES = frozenset(
    {
        "spiral_stair_anchor_mismatch",
        "door_seam_and_duplicate_slot",
    }
)


def parse_room_token(token: str) -> int:
    raw = token.strip()
    if raw.startswith("$"):
        return int(raw[1:], 16)
    if raw.lower().startswith("0x"):
        return int(raw[2:], 16)
    return int(raw, 10)


def _run_design_audit(
    z3ed: Path,
    rom: Path,
    rooms: list[int],
    timeout: int = 120,
) -> dict[str, Any]:
    cmd = [str(z3ed), "dungeon-design-audit", "--rom", str(rom), "--format", "json"]
    for rid in rooms:
        cmd.extend(["--room", f"0x{rid:02X}"])
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "error": str(exc), "findings": [], "rc": 1}
    payload: dict[str, Any] = {}
    out = (proc.stdout or "").strip()
    if out:
        try:
            payload = json.loads(out)
        except json.JSONDecodeError:
            # Some builds emit trailing logs; try last JSON object line.
            for line in reversed(out.splitlines()):
                line = line.strip()
                if line.startswith("{"):
                    try:
                        payload = json.loads(line)
                        break
                    except json.JSONDecodeError:
                        continue
    findings = payload.get("findings") or payload.get("issues") or []
    if not isinstance(findings, list):
        findings = []
    return {
        "ok": proc.returncode == 0,
        "rc": proc.returncode,
        "payload": payload,
        "findings": findings,
        "stderr": (proc.stderr or "")[:400],
    }


def partner_rows_from_findings(findings: list[Any], rooms: list[int]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for f in findings:
        if not isinstance(f, dict):
            continue
        rule = str(f.get("rule") or f.get("code") or "")
        if rule not in STAIR_RULES and "spiral" not in rule and "door_seam" not in rule:
            continue
        room = f.get("room", f.get("room_id"))
        try:
            room_i = int(room) if not isinstance(room, str) else parse_room_token(str(room))
        except ValueError:
            room_i = room
        rows.append(
            {
                "room": room_i,
                "partner": next((v for v in [f.get("partner"), f.get("partner_room"), f.get("stair_target")] if v is not None), None),
                "host_tile": f.get("host_tile", HOST_TILE),
                "layer": f.get("layer"),
                "foot_aabb": f.get("foot_aabb")
                or {
                    "x": f.get("bx") or f.get("x"),
                    "y": f.get("by") or f.get("y"),
                    "w": f.get("bw") or f.get("w"),
                    "h": f.get("bh") or f.get("h"),
                },
                "stair_targets": f.get("stair_targets"),
                "rule": rule,
                "severity": f.get("severity"),
                "message": f.get("message") or f.get("summary"),
                "object": f.get("object") or f.get("object_id"),
            }
        )
    # Ensure requested rooms appear even with zero findings (clean partners).
    seen = {r.get("room") for r in rows}
    for rid in rooms:
        if rid not in seen:
            rows.append(
                {
                    "room": rid,
                    "partner": None,
                    "host_tile": HOST_TILE,
                    "layer": None,
                    "foot_aabb": None,
                    "stair_targets": None,
                    "rule": "clean",
                    "severity": "info",
                    "message": "no spiral/door-seam findings",
                    "object": None,
                }
            )
    return rows


def audit(
    *,
    rom: Path,
    rooms: list[int],
    z3ed: Path = DEFAULT_Z3ED,
    timeout: int = 120,
    offline_findings: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return partner table + pass/fail. offline_findings skips z3ed (unit tests)."""
    if offline_findings is not None:
        findings = list(offline_findings)
        audit_meta = {"ok": True, "rc": 0, "mode": "offline"}
    else:
        if not z3ed.expanduser().is_file():
            return {
                "schema": SCHEMA_ID,
                "passed": False,
                "exit_code": 1,
                "errors": [f"z3ed not found: {z3ed}"],
                "partner_table": [],
            }
        audit_meta = _run_design_audit(z3ed.expanduser(), rom.expanduser(), rooms, timeout)
        findings = list(audit_meta.get("findings") or [])

    errors: list[str] = []
    for f in findings:
        if not isinstance(f, dict):
            continue
        rule = str(f.get("rule") or f.get("code") or "")
        sev = str(f.get("severity") or "").lower()
        if rule in STAIR_RULES and sev in ("error", "fatal", ""):
            # Treat matching stair rules as errors even if severity omitted.
            if sev != "warning":
                rid = f.get("room", f.get("room_id", "?"))
                msg = f.get("message") or f.get("summary") or rule
                errors.append(f"room {rid} [{rule}]: {msg}")
        elif rule in STAIR_RULES and sev == "error":
            rid = f.get("room", "?")
            errors.append(f"room {rid} [{rule}]: {f.get('message')}")

    if offline_findings is None and not audit_meta.get("ok") and not findings:
        err = audit_meta.get("error") or audit_meta.get("stderr") or f"rc={audit_meta.get('rc')}"
        errors.append(f"dungeon-design-audit failed: {err}")

    table = partner_rows_from_findings(findings, rooms)
    passed = len(errors) == 0
    return {
        "schema": SCHEMA_ID,
        "passed": passed,
        "exit_code": 0 if passed else 1,
        "rom": str(rom),
        "rooms": [f"0x{r:02X}" for r in rooms],
        "spiral_ids": {"a": SPIRAL_A, "b": SPIRAL_B, "host": HOST_TILE},
        "partner_table": table,
        "errors": errors,
        "audit": {k: audit_meta.get(k) for k in ("ok", "rc", "mode", "error")},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rom", type=Path, required=True)
    ap.add_argument("--rooms", action="append", default=[], help="Room ids (0x56,$56); repeatable")
    ap.add_argument("--z3ed", type=Path, default=DEFAULT_Z3ED)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    rooms: list[int] = []
    for entry in args.rooms:
        for part in str(entry).split(","):
            part = part.strip()
            if part:
                rooms.append(parse_room_token(part))
    if not rooms:
        print("at least one --rooms required", file=sys.stderr)
        return 1
    report = audit(rom=args.rom, rooms=rooms, z3ed=args.z3ed)
    text = json.dumps(report, indent=2)
    if args.out:
        args.out.expanduser().write_text(text + "\n", encoding="utf-8")
    if args.json or not args.out:
        print(text)
    return int(report["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
