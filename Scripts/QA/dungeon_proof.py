#!/usr/bin/env python3
"""Unified dungeon proof harness: settle + receipt schema rejection.

Usage:
  python3 Scripts/QA/dungeon_proof.py validate --receipt PATH
  python3 Scripts/QA/dungeon_proof.py build-receipt --lane X --rom-sha … --srm-sha … \\
      --steps door --timeline PATH.json --room-before N --room-after M \\
      --bright 15 --png PATH [--climb-proven|--door-crossed] [--force-sub0]

Native Mesen climbs/doors should emit a receipt via this CLI (or validate an
existing one) before claiming private progress. force-sub0 cannot set proven bits.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Scripts" / "QA"))
sys.path.insert(0, str(REPO / "Scripts" / "Agents"))

from settle_oracle import (  # noqa: E402
    FADE_SUBMODULES,
    MODULE_SPAWN_UI,
    SettleClass,
    reject_force_sub0_for_proof,
    wait_until_settled,
    Sample,
    is_playable_settled,
)

SCHEMA_ID = "oos.dungeon_proof.v1"
ALLOWED_STEPS = frozenset({"climb", "door", "tape"})
SHA_RE_LEN = 64


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _norm_sha(value: str) -> str:
    text = value.strip().lower()
    if len(text) != SHA_RE_LEN or any(ch not in "0123456789abcdef" for ch in text):
        raise ValueError(f"invalid SHA-256: {value!r}")
    return text


def png_is_black(path: Path) -> bool:
    """True when the PNG is an all-black / blank settled frame (proof failure)."""
    if not path.is_file():
        return True
    blob = path.read_bytes()
    agents = REPO / "Scripts" / "Agents"
    if str(agents) not in sys.path:
        sys.path.insert(0, str(agents))
    from scene_director.detectors import black_bar_detector  # type: ignore

    result = black_bar_detector(blob)
    details = result.get("details") or {}
    if details.get("all_black"):
        return True
    reason = str(result.get("reason", ""))
    return reason.startswith("invalid PNG:") or ("entire" in reason and "dark/blank" in reason)


def timeline_has_reject_class(timeline: list[dict[str, Any]]) -> list[str]:
    reasons: list[str] = []
    for row in timeline:
        mod = int(row.get("module", -1))
        sub = int(row.get("submodule", row.get("sub", -1)))
        klass = str(row.get("class", ""))
        if mod == MODULE_SPAWN_UI or klass in ("mod_1b", "module_27"):
            reasons.append(f"timeline includes module 0x1B/27 at frame={row.get('frame')}")
        if sub in FADE_SUBMODULES and klass == "fade_stall":
            reasons.append(f"fade_stall sub=0x{sub:02X}")
        if klass in ("file_select", "timeout", "force_sub0_diagnostic"):
            reasons.append(f"timeline class={klass}")
    return reasons


def validate_receipt(receipt: dict[str, Any]) -> dict[str, Any]:
    """Validate oos.dungeon_proof.v1; return report with passed + fail_reasons."""
    reasons: list[str] = []
    if not isinstance(receipt, dict):
        return {"schema": SCHEMA_ID, "passed": False, "fail_reasons": ["receipt must be an object"]}
    if receipt.get("schema") != SCHEMA_ID:
        reasons.append(f"schema must be {SCHEMA_ID}")
    for key in ("climb_proven", "door_crossed", "force_sub0_mode", "black_frame", "passed"):
        if type(receipt.get(key)) is not bool:
            reasons.append(f"{key} must be a boolean")
    if not isinstance(receipt.get("lane"), str) or not receipt["lane"].strip():
        reasons.append("lane must be a nonempty string")
    for key in ("room_before", "room_after"):
        if key not in receipt or (receipt[key] is not None and type(receipt[key]) is not int):
            reasons.append(f"{key} must be an integer or null")
    if type(receipt.get("bright")) is not int or receipt["bright"] != 0x0F:
        reasons.append("bright must be 0x0F for a valid proof")

    for key in ("rom_sha", "srm_sha"):
        try:
            _norm_sha(str(receipt.get(key, "")))
        except ValueError as exc:
            reasons.append(f"{key}: {exc}")

    steps = receipt.get("steps")
    if not isinstance(steps, list) or not steps:
        reasons.append("steps must be a nonempty list")
    else:
        bad = [s for s in steps if not isinstance(s, str) or s not in ALLOWED_STEPS]
        if bad:
            reasons.append(f"unknown steps: {bad}")

    timeline = receipt.get("module_sub_timeline")
    if not isinstance(timeline, list) or not timeline:
        reasons.append("module_sub_timeline required")
        timeline = []
    elif any(
        not isinstance(row, dict)
        or any(type(row.get(key)) is not int for key in ("module", "submodule", "bright"))
        or (row.get("room") is not None and type(row["room"]) is not int)
        for row in timeline
    ):
        reasons.append("timeline rows require integer module, submodule, bright and integer/null room")
    else:
        reasons.extend(timeline_has_reject_class(timeline))
        # Labels are annotations, not evidence: check the final raw state itself.
        last = timeline[-1]
        final = Sample(last["module"], last["submodule"], last["bright"], room=last.get("room"))
        expected_room = receipt.get("room_after")
        if not is_playable_settled(final, expected_room=expected_room):
            reasons.append("final timeline sample is not playable and settled in room_after")
        if isinstance(steps, list) and any(s in ("climb", "door") for s in steps):
            if type(expected_room) is not int or final.room != expected_room:
                reasons.append("climb/door proof requires final room matching integer room_after")

    force_sub0 = receipt.get("force_sub0_mode") is True
    climb = receipt.get("climb_proven") is True
    door = receipt.get("door_crossed") is True
    rej = reject_force_sub0_for_proof(
        force_sub0_mode=force_sub0, climb_proven=climb, door_crossed=door
    )
    if rej:
        reasons.append(rej)

    if receipt.get("black_frame") is not False:
        reasons.append("black_frame must be false for a valid proof")

    settle = str(receipt.get("settle_class", ""))
    if settle != SettleClass.SETTLED.value:
        reasons.append(f"settle_class={settle!r} is not settled")

    if force_sub0:
        reasons.append("force_sub0_mode receipts cannot pass proof validation")

    png_paths = receipt.get("png_paths")
    if not isinstance(png_paths, list) or not png_paths:
        reasons.append("png_paths must be a nonempty list")
        png_paths = []
    for p in png_paths:
        if not isinstance(p, str) or not p:
            reasons.append("PNG proof paths must be nonempty strings")
            continue
        path = Path(p).expanduser()
        try:
            if not path.is_file():
                reasons.append(f"missing PNG proof frame: {path}")
            elif png_is_black(path):
                reasons.append(f"black or invalid PNG proof frame: {path}")
        except (OSError, ValueError) as exc:
            reasons.append(f"unreadable PNG proof frame: {path}: {exc}")

    # Step-specific proven bits
    if isinstance(steps, list):
        if "climb" in steps and not climb and not force_sub0:
            # climb step requested but not proven → fail unless already failing settle
            if settle == SettleClass.SETTLED.value:
                reasons.append("climb step requires climb_proven=true")
        if "door" in steps and not door and not force_sub0:
            if settle == SettleClass.SETTLED.value:
                reasons.append("door step requires door_crossed=true")

    claimed_pass = bool(receipt.get("passed"))
    ok = len(reasons) == 0
    if claimed_pass and not ok:
        reasons.append("receipt.passed=true but validation failed")
    return {
        "schema": SCHEMA_ID,
        "passed": ok,
        "fail_reasons": reasons,
        "receipt_schema": receipt.get("schema"),
        "settle_class": settle,
        "climb_proven": climb,
        "door_crossed": door,
        "force_sub0_mode": force_sub0,
    }


def build_receipt(
    *,
    lane: str,
    rom_sha: str,
    srm_sha: str,
    steps: list[str],
    timeline: list[dict[str, Any]],
    room_before: int | None,
    room_after: int | None,
    bright: int,
    png_paths: list[str],
    climb_proven: bool = False,
    door_crossed: bool = False,
    force_sub0_mode: bool = False,
    settle_class: str | None = None,
    static_preflight: dict[str, Any] | None = None,
) -> dict[str, Any]:
    rom_sha = _norm_sha(rom_sha)
    srm_sha = _norm_sha(srm_sha)
    samples = [Sample.from_dict(row) for row in timeline]
    settle = wait_until_settled(
        samples,
        expected_room=room_after,
        stable_frames=1,
        max_frames=max(len(samples), 1),
        force_sub0_mode=force_sub0_mode,
    )
    sc = settle_class or settle.settle_class.value
    black = False
    for p in png_paths:
        if png_is_black(Path(p).expanduser()):
            black = True
            break
    if force_sub0_mode:
        climb_proven = False
        door_crossed = False
    receipt: dict[str, Any] = {
        "schema": SCHEMA_ID,
        "rom_sha": rom_sha,
        "srm_sha": srm_sha,
        "lane": lane,
        "steps": list(steps),
        # Keep the full observation, including failures after an early settled sample.
        "module_sub_timeline": [
            {"module": s.module, "submodule": s.submodule, "bright": s.bright,
             "room": s.room, "frame": s.frame, "class": row.get("class", "")}
            for s, row in zip(samples, timeline)
        ],
        "room_before": room_before,
        "room_after": room_after,
        "bright": int(bright),
        "climb_proven": bool(climb_proven),
        "door_crossed": bool(door_crossed),
        "png_paths": list(png_paths),
        "black_frame": black,
        "settle_class": sc,
        "force_sub0_mode": bool(force_sub0_mode),
        "static_preflight": static_preflight,
        "passed": False,
        "fail_reasons": [],
    }
    verdict = validate_receipt(receipt)
    receipt["passed"] = verdict["passed"]
    receipt["fail_reasons"] = verdict["fail_reasons"]
    return receipt


def evaluate_dungeon_proof(check_id: str, rom_sha256: str, receipt: dict) -> dict:
    """factory_gate-compatible evaluator for oos.dungeon_proof.v1 receipts."""
    if receipt.get("schema") != SCHEMA_ID:
        return {
            "check_id": check_id,
            "status": "fail",
            "reason": f"expected {SCHEMA_ID}",
        }
    try:
        expected = _norm_sha(rom_sha256)
        actual = _norm_sha(str(receipt.get("rom_sha", "")))
    except ValueError as exc:
        return {"check_id": check_id, "status": "fail", "reason": str(exc)}
    if actual != expected:
        return {
            "check_id": check_id,
            "status": "fail",
            "reason": f"rom_sha mismatch receipt={actual} board={expected}",
        }
    verdict = validate_receipt(receipt)
    if not verdict["passed"]:
        return {
            "check_id": check_id,
            "status": "failed",
            "reason": "; ".join(verdict["fail_reasons"]) or "validation failed",
        }
    return {"check_id": check_id, "status": "passed", "reason": "dungeon_proof ok"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_val = sub.add_parser("validate", help="Validate an existing receipt JSON")
    p_val.add_argument("--receipt", type=Path, required=True)
    p_val.add_argument("--json", action="store_true")

    p_build = sub.add_parser("build-receipt", help="Build + validate a receipt from timeline")
    p_build.add_argument("--lane", required=True)
    p_build.add_argument("--rom-sha", required=True)
    p_build.add_argument("--srm-sha", required=True)
    p_build.add_argument("--steps", required=True, help="comma-separated climb|door|tape")
    p_build.add_argument("--timeline", type=Path, required=True, help="JSON list of samples")
    p_build.add_argument("--room-before", type=lambda s: int(s, 0), default=None)
    p_build.add_argument("--room-after", type=lambda s: int(s, 0), default=None)
    p_build.add_argument("--bright", type=lambda s: int(s, 0), default=0x0F)
    p_build.add_argument("--png", action="append", default=[], dest="pngs")
    p_build.add_argument("--climb-proven", action="store_true")
    p_build.add_argument("--door-crossed", action="store_true")
    p_build.add_argument("--force-sub0", action="store_true")
    p_build.add_argument(
        "--require-static-preflight",
        type=Path,
        default=None,
        help="Path to oos.static_room_preflight.v1 JSON; must have passed=true",
    )
    p_build.add_argument(
        "--skip-static",
        action="store_true",
        help="Labeled diagnostic: allow receipt without static preflight",
    )
    p_build.add_argument("--out", type=Path, default=None)
    p_build.add_argument("--json", action="store_true")

    p_sha = sub.add_parser("sha-file", help="Print SHA-256 of a file")
    p_sha.add_argument("path", type=Path)

    args = ap.parse_args(argv)
    if args.cmd == "sha-file":
        print(_sha256_file(args.path.expanduser()))
        return 0
    if args.cmd == "validate":
        data = json.loads(args.receipt.expanduser().read_text(encoding="utf-8"))
        verdict = validate_receipt(data)
        if args.json:
            print(json.dumps(verdict, indent=2))
        else:
            print("PASS" if verdict["passed"] else "FAIL")
            for r in verdict["fail_reasons"]:
                print(f"  - {r}")
        return 0 if verdict["passed"] else 1
    if args.cmd == "build-receipt":
        timeline = json.loads(args.timeline.expanduser().read_text(encoding="utf-8"))
        if isinstance(timeline, dict):
            timeline = timeline.get("module_sub_timeline") or timeline.get("timeline") or []
        steps = [s.strip() for s in str(args.steps).split(",") if s.strip()]
        static_pf = None
        if args.require_static_preflight is not None:
            static_pf = json.loads(
                args.require_static_preflight.expanduser().read_text(encoding="utf-8")
            )
            if not static_pf.get("passed") and not args.skip_static:
                print(
                    json.dumps(
                        {
                            "passed": False,
                            "fail_reasons": [
                                "static_room_preflight did not pass; refusing dungeon_proof"
                            ],
                            "static_preflight": static_pf,
                        },
                        indent=2,
                    )
                )
                return 1
        elif not args.skip_static:
            # Soft note only when building without an attached preflight file.
            static_pf = {"passed": None, "note": "no --require-static-preflight attached"}
        receipt = build_receipt(
            lane=args.lane,
            rom_sha=args.rom_sha,
            srm_sha=args.srm_sha,
            steps=steps,
            timeline=timeline,
            room_before=args.room_before,
            room_after=args.room_after,
            bright=args.bright,
            png_paths=list(args.pngs),
            climb_proven=args.climb_proven,
            door_crossed=args.door_crossed,
            force_sub0_mode=args.force_sub0,
            static_preflight=static_pf,
        )
        if args.out:
            args.out.expanduser().write_text(
                json.dumps(receipt, indent=2) + "\n", encoding="utf-8"
            )
        if args.json or args.out is None:
            print(json.dumps(receipt, indent=2))
        return 0 if receipt["passed"] else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
