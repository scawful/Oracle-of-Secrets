#!/usr/bin/env python3
"""Structured multi-agent coordination ledger for Oracle of Secrets.

Replaces brittle free-form inbox.md parsing and copy-paste handoffs with an
fcntl-locked JSONL event log + atomic materialized state (`state.json`),
delegating map/room/file leases directly to `Scripts/Agents/lane_lease.py`
(single source of truth, zero split-brain) while adding:
  - ROM bank & WRAM span conflict checks across active claims
  - Claimable structured handoff tickets (`handoff`, `next`, `pickup`, `close`)
  - Structured landing queue (`queue-land`)
  - Atomic live-ROM promotion history (`promote-event`)
  - Compact generated board view (`status`, `render-board`)

Default store:
  ~/.context/projects/oracle-of-secrets/scratchpad/coord/
Override with --dir PATH or OOS_COORD_DIR.

Exit codes:
  0  ok
  1  usage/not-found error
  2  conflict (overlapping lease/bank/WRAM, handoff id already exists, handoff already claimed, or handoff already closed)
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import datetime as dt
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any

DEFAULT_COORD_DIR = Path(
    "~/.context/projects/oracle-of-secrets/scratchpad/coord"
).expanduser()
ENV_COORD_DIR = "OOS_COORD_DIR"
SCHEMA_VERSION = 1
EXIT_CONFLICT = 2
NEXT_ACTIONS = ("review", "fix", "land", "verify", "decision", "implement")
LAND_STATUSES = ("ready", "blocked", "landed", "dropped")
OPEN_HANDOFF_STATUSES = ("open", "claimed")

_lease_spec = importlib.util.spec_from_file_location(
    "lane_lease", Path(__file__).with_name("lane_lease.py")
)
lane_lease = importlib.util.module_from_spec(_lease_spec)
_lease_spec.loader.exec_module(lane_lease)


def resolve_coord_dir(cli_dir: str | Path | None = None) -> Path:
    if cli_dir:
        return Path(cli_dir).expanduser()
    env = os.environ.get(ENV_COORD_DIR)
    if env:
        return Path(env).expanduser()
    return DEFAULT_COORD_DIR


def _now_iso(raw: str | None = None) -> str:
    return lane_lease.format_ts(lane_lease.parse_now(raw))


def _parse_ts(text: str | None) -> dt.datetime | None:
    if not text:
        return None
    try:
        return lane_lease.parse_now(text)
    except ValueError:
        return None


def normalize_bank(token: str) -> str:
    raw = token.strip().upper()
    if raw.startswith("$"):
        raw = "0X" + raw[1:]
    try:
        num = int(raw, 16 if raw.startswith("0X") else 0)
        return f"${num:02X}"
    except ValueError:
        return token.strip().upper()


def parse_wram_span(token: str) -> tuple[int, int] | None:
    """Parse '$7E2000..$7E2010', '7F80B4-7F80BF', or single '$7EF300' into [start, end] inclusive."""
    cleaned = token.strip().upper().replace("0X", "").replace("$", "")
    m = re.fullmatch(r"([0-9A-F]{4,6})(?:\.\.|-)([0-9A-F]{4,6})", cleaned)
    if m:
        lo, hi = int(m.group(1), 16), int(m.group(2), 16)
        return (lo, hi) if lo <= hi else (hi, lo)
    m1 = re.fullmatch(r"([0-9A-F]{4,6})", cleaned)
    if m1:
        val = int(m1.group(1), 16)
        return (val, val)
    return None


def wram_spans_overlap(a: str, b: str) -> bool:
    pa, pb = parse_wram_span(a), parse_wram_span(b)
    if pa is not None and pb is not None:
        return pa[0] <= pb[1] and pb[0] <= pa[1]
    return a.strip().upper() == b.strip().upper()


def _split_tokens(values: list[str] | None) -> list[str]:
    if not values:
        return []
    out: list[str] = []
    for raw in values:
        for part in str(raw).replace(",", " ").split():
            item = part.strip()
            if item:
                out.append(item)
    return out


def _empty_state() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "updated_at": _now_iso(),
        "claims": {},
        "handoffs": {},
        "landing_queue": {},
        "promotions": [],
    }


@contextmanager
def locked_store(coord_dir: Path):
    coord_dir.mkdir(parents=True, exist_ok=True)
    lock_path = coord_dir / ".coord.lock"
    state_path = coord_dir / "state.json"
    events_path = coord_dir / "events.jsonl"
    with lock_path.open("a+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            if state_path.is_file():
                try:
                    state = json.loads(state_path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    state = _empty_state()
            else:
                state = _empty_state()
            for key, default in (
                ("claims", {}),
                ("handoffs", {}),
                ("landing_queue", {}),
                ("promotions", []),
            ):
                state.setdefault(key, default)

            def commit(event: dict[str, Any] | None = None) -> None:
                state["schema_version"] = SCHEMA_VERSION
                state["updated_at"] = _now_iso()
                fd, tmp_name = tempfile.mkstemp(prefix=".state.", dir=str(coord_dir))
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as tmp_fh:
                        json.dump(state, tmp_fh, indent=2, sort_keys=True)
                        tmp_fh.write("\n")
                    os.replace(tmp_name, state_path)
                except Exception:
                    try:
                        os.unlink(tmp_name)
                    except OSError:
                        pass
                    raise
                if event is not None:
                    with events_path.open("a", encoding="utf-8") as ev_fh:
                        ev_fh.write(json.dumps(event, sort_keys=True) + "\n")

            yield state, commit
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)


def _prune_expired_claims(state: dict[str, Any], now: dt.datetime) -> None:
    stale = []
    for key, claim in state["claims"].items():
        exp = _parse_ts(claim.get("expires_at"))
        if exp is not None and exp <= now:
            stale.append(key)
    for key in stale:
        del state["claims"][key]


def _claim_key(owner: str, scope: str) -> str:
    return f"{owner.strip()}::{lane_lease.normalize_scope(scope)}"


def _check_bank_wram_conflicts(
    state: dict[str, Any],
    owner: str,
    banks: list[str],
    wram: list[str],
) -> list[dict[str, Any]]:
    conflicts: list[dict[str, Any]] = []
    for other in state["claims"].values():
        if other.get("owner") == owner:
            continue
        shared_banks = sorted(set(banks) & set(other.get("banks") or []))
        shared_wram = [
            f"{a}<->{b}"
            for a in wram
            for b in (other.get("wram") or [])
            if wram_spans_overlap(a, b)
        ]
        if shared_banks or shared_wram:
            conflicts.append({
                "owner": other.get("owner"),
                "scope": other.get("scope"),
                "banks": shared_banks,
                "wram": shared_wram,
            })
    return conflicts


def _leases_file_arg(args: argparse.Namespace) -> Path:
    if getattr(args, "leases_file", None):
        return Path(args.leases_file).expanduser()
    return lane_lease.resolve_leases_path(None)


def _call_lane_lease(argv: list[str]) -> tuple[int, str, str]:
    import io
    from contextlib import redirect_stderr, redirect_stdout

    out_buf, err_buf = io.StringIO(), io.StringIO()
    with redirect_stdout(out_buf), redirect_stderr(err_buf):
        rc = lane_lease.main(argv)
    return rc, out_buf.getvalue(), err_buf.getvalue()


def cmd_claim(args: argparse.Namespace) -> int:
    coord_dir = resolve_coord_dir(args.dir)
    now_dt = lane_lease.parse_now(args.now)
    now_iso = lane_lease.format_ts(now_dt)
    expires_iso = lane_lease.format_ts(now_dt + dt.timedelta(minutes=args.ttl_min))
    banks = sorted({normalize_bank(b) for b in _split_tokens(args.banks)})
    wram = sorted(set(_split_tokens(args.wram)))
    leases_path = _leases_file_arg(args)

    # First check bank/WRAM overlaps in coord state before touching lane_lease.
    with locked_store(coord_dir) as (state, commit):
        _prune_expired_claims(state, now_dt)
        conflicts = _check_bank_wram_conflicts(state, args.owner, banks, wram)
        if conflicts:
            payload = {"ok": False, "reason": "bank_or_wram_conflict", "conflicts": conflicts}
            print(json.dumps(payload, indent=2) if args.json else f"CONFLICT: {conflicts}", file=sys.stderr)
            return EXIT_CONFLICT

        lease_argv = [
            "--file", str(leases_path),
            "claim",
            "--owner", args.owner,
            "--scope", args.scope,
            "--ttl-min", str(args.ttl_min),
            "--json",
        ]
        if args.now:
            lease_argv += ["--now", args.now]
        if args.maps:
            lease_argv += ["--maps", *args.maps]
        if args.rooms:
            lease_argv += ["--rooms", *args.rooms]
        if args.files:
            lease_argv += ["--files", *args.files]
        rc, out_s, err_s = _call_lane_lease(lease_argv)
        if rc != 0:
            if out_s:
                print(out_s.strip(), file=sys.stderr)
            if err_s:
                print(err_s.strip(), file=sys.stderr)
            return rc

        lease_data = json.loads(out_s) if out_s.strip() else {}
        claim_rec = {
            "owner": args.owner,
            "scope": lane_lease.normalize_scope(args.scope),
            "worktree": args.worktree or "",
            "branch": args.branch or "",
            "banks": banks,
            "wram": wram,
            "maps": (lease_data.get("lease") or {}).get("maps", []),
            "rooms": (lease_data.get("lease") or {}).get("rooms", []),
            "files": (lease_data.get("lease") or {}).get("files", []),
            "claimed_at": now_iso,
            "expires_at": expires_iso,
        }
        state["claims"][_claim_key(args.owner, args.scope)] = claim_rec
        commit({"ts": now_iso, "event": "claim", "data": claim_rec})

    if args.json:
        print(json.dumps({"ok": True, "claim": claim_rec}, indent=2))
    else:
        print(
            f"claimed {claim_rec['scope']} owner={claim_rec['owner']} "
            f"banks={banks} wram={wram} files={claim_rec['files']} expires={expires_iso}"
        )
    return 0


def cmd_release(args: argparse.Namespace) -> int:
    coord_dir = resolve_coord_dir(args.dir)
    now_iso = _now_iso(args.now)
    leases_path = _leases_file_arg(args)
    lease_argv = ["--file", str(leases_path), "release", "--owner", args.owner, "--json"]
    if args.scope:
        lease_argv += ["--scope", args.scope]
    rc_lease, _, _ = _call_lane_lease(lease_argv)

    removed = 0
    with locked_store(coord_dir) as (state, commit):
        target_scope = lane_lease.normalize_scope(args.scope) if args.scope else None
        keys = [
            k for k, c in state["claims"].items()
            if c.get("owner") == args.owner and (target_scope is None or c.get("scope") == target_scope)
        ]
        for k in keys:
            del state["claims"][k]
            removed += 1
        if removed or rc_lease == 0:
            commit({"ts": now_iso, "event": "release", "owner": args.owner, "scope": target_scope, "removed": removed})

    if removed == 0 and rc_lease != 0:
        print(f"No active claim matched owner={args.owner!r} scope={args.scope!r}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps({"ok": True, "owner": args.owner, "scope": args.scope, "removed": removed}, indent=2))
    else:
        print(f"released owner={args.owner} scope={args.scope or '*'} (coord={removed})")
    return 0


def _parse_kv_pairs(pairs: list[str] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in pairs or []:
        if "=" in item:
            k, v = item.split("=", 1)
            out[k.strip()] = v.strip()
        elif item.strip():
            out["oracle-of-secrets"] = item.strip()
    return out


def cmd_handoff(args: argparse.Namespace) -> int:
    coord_dir = resolve_coord_dir(args.dir)
    now_iso = _now_iso(args.now)
    force = bool(getattr(args, "force", False))
    slug = re.sub(r"[^a-z0-9-]+", "-", f"{args.next_action}-{args.topic}".lower()).strip("-")[:36]
    digest = hashlib.sha256(f"{now_iso}:{args.from_owner}:{args.topic}:{args.summary}".encode()).hexdigest()[:6]
    ticket_id = args.id or f"{slug}-{digest}"
    ticket = {
        "id": ticket_id,
        "status": "open",
        "from": args.from_owner,
        "to": args.to_owner or "any",
        "next_action": args.next_action,
        "topic": args.topic,
        "summary": args.summary.strip(),
        "commits": _parse_kv_pairs(args.commit),
        "rom_sha256": (args.rom_sha256 or "").strip().lower(),
        "editable_sha256": (args.editable_sha256 or "").strip().lower(),
        "handoff_path": args.handoff_path or "",
        "checklist": [c.strip() for c in (args.check or []) if c.strip()],
        "created_at": now_iso,
        "claimed_by": None,
        "claimed_at": None,
        "closed_at": None,
        "result_path": None,
    }
    with locked_store(coord_dir) as (state, commit):
        existing = state["handoffs"].get(ticket_id)
        if existing is not None and not force:
            current_status = existing.get("status")
            details = [f"status={current_status}"]
            if existing.get("closed_by") is not None or current_status not in OPEN_HANDOFF_STATUSES:
                details.append(f"closed_by={existing.get('closed_by') or 'unknown'}")
                details.append(f"closed_at={existing.get('closed_at') or 'unknown'}")
            elif existing.get("claimed_by"):
                details.append(f"claimed_by={existing.get('claimed_by')}")
            else:
                details.append(f"from={existing.get('from') or 'unknown'}")
            msg = (
                f"Handoff {ticket_id} already exists "
                f"({', '.join(details)}); "
                f"pass --force to overwrite"
            )
            if getattr(args, "json", False):
                payload = {
                    "ok": False,
                    "reason": "already_exists",
                    "id": ticket_id,
                    "status": current_status,
                    "from": existing.get("from"),
                    "claimed_by": existing.get("claimed_by"),
                    "closed_by": existing.get("closed_by"),
                    "closed_at": existing.get("closed_at"),
                    "message": msg,
                }
                print(json.dumps(payload, indent=2), file=sys.stderr)
            else:
                print(msg, file=sys.stderr)
            return EXIT_CONFLICT
        state["handoffs"][ticket_id] = ticket
        event: dict[str, Any] = {"ts": now_iso, "event": "handoff", "data": ticket}
        if force and existing is not None:
            event["forced"] = True
            event["previous_status"] = existing.get("status")
            event["previous_closed_by"] = existing.get("closed_by")
        commit(event)
    if args.json:
        print(json.dumps({"ok": True, "handoff": ticket}, indent=2))
    else:
        print(f"handoff {ticket_id} [{ticket['next_action']}] {ticket['from']} -> {ticket['to']}: {ticket['summary']}")
    return 0


def cmd_next(args: argparse.Namespace) -> int:
    coord_dir = resolve_coord_dir(args.dir)
    with locked_store(coord_dir) as (state, _commit):
        matches = []
        for h in state["handoffs"].values():
            if not args.include_claimed and h.get("status") != "open":
                continue
            if args.include_claimed and h.get("status") not in ("open", "claimed"):
                continue
            if args.action and h.get("next_action") != args.action:
                continue
            if args.to and h.get("to") not in ("any", args.to):
                continue
            matches.append(h)
        matches.sort(key=lambda r: r.get("created_at", ""))
    if args.json:
        print(json.dumps({"count": len(matches), "handoffs": matches}, indent=2))
    else:
        if not matches:
            print("No matching open handoffs.")
        for h in matches:
            print(
                f"{h['id']} [{h['status']}/{h['next_action']}] {h['from']}->{h['to']} "
                f"commits={h['commits']} :: {h['summary']}"
            )
    return 0


def cmd_pickup(args: argparse.Namespace) -> int:
    coord_dir = resolve_coord_dir(args.dir)
    now_iso = _now_iso(args.now)
    with locked_store(coord_dir) as (state, commit):
        h = state["handoffs"].get(args.id)
        if not h:
            print(f"Unknown handoff id: {args.id}", file=sys.stderr)
            return 1
        if h.get("status") != "open":
            if h.get("status") == "claimed" and h.get("claimed_by") == args.owner:
                pass
            else:
                print(
                    f"Handoff {args.id} cannot be picked up (status={h.get('status')}, "
                    f"claimed_by={h.get('claimed_by')})",
                    file=sys.stderr,
                )
                return EXIT_CONFLICT
        h["status"] = "claimed"
        h["claimed_by"] = args.owner
        h["claimed_at"] = now_iso
        commit({"ts": now_iso, "event": "pickup", "id": args.id, "owner": args.owner})
    if args.json:
        print(json.dumps({"ok": True, "handoff": h}, indent=2))
    else:
        print(f"picked up {args.id} by {args.owner}")
    return 0


_CLIMB_DOOR_CLAIM_RE = re.compile(
    r"\b(climb[_ ]?proven|door[_ ]?(crossed|proven)|stair[_ ]?(crossed|proven)|"
    r"transition[_ ]?proven)\b",
    re.IGNORECASE,
)


def _handoff_text_claims_climb_door(*parts: str | None) -> bool:
    blob = " ".join(p for p in parts if p)
    return bool(_CLIMB_DOOR_CLAIM_RE.search(blob))


def _find_passing_dungeon_proof(
    handoff_dir: Path, *, expected_rom_sha: str | None = None, expected_lane: str | None = None,
    required_markers: tuple[str, ...] = (),
) -> tuple[Path | None, list[str]]:
    """Return (path, fail_reasons) for a passing oos.dungeon_proof.v1 under handoff_dir."""
    try:
        qa = Path(__file__).resolve().parents[1] / "QA"
        if str(qa) not in sys.path:
            sys.path.insert(0, str(qa))
        import dungeon_proof as _dungeon_proof
    except ImportError as exc:
        return None, [f"dungeon_proof import failed: {exc}"]

    handoff_dir = handoff_dir.expanduser()
    if not handoff_dir.is_dir():
        return None, [f"handoff dir missing: {handoff_dir}"]
    if not isinstance(expected_rom_sha, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected_rom_sha):
        return None, ["proof lookup requires the target ROM SHA-256 (handoff --rom-sha256 or registered lane)"]

    candidates: list[Path] = []
    for name in (
        "dungeon_proof.json",
        "oos_dungeon_proof.json",
        "proof_receipt.json",
        "dungeon_proof_receipt.json",
    ):
        for root in (handoff_dir, handoff_dir / "review"):
            p = root / name
            if p.is_file():
                candidates.append(p)
    candidates.extend(sorted(handoff_dir.glob("**/*dungeon_proof*.json")))
    seen: set[Path] = set()
    unique: list[Path] = []
    for p in candidates:
        rp = p.resolve()
        if rp not in seen:
            seen.add(rp)
            unique.append(p)

    last_reasons: list[str] = ["no oos.dungeon_proof.v1 JSON under handoff dir"]
    for path in unique:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            last_reasons = [f"{path}: {exc}"]
            continue
        if not isinstance(data, dict) or data.get("schema") != "oos.dungeon_proof.v1":
            continue
        if str(data.get("rom_sha", "")).lower() != expected_rom_sha.lower():
            last_reasons = [f"{path}: proof ROM SHA does not match target {expected_rom_sha}"]
            continue
        if expected_lane is not None and data.get("lane") != expected_lane:
            last_reasons = [f"{path}: proof lane does not match {expected_lane}"]
            continue
        missing = [marker for marker in required_markers if data.get(marker) is not True]
        if missing:
            last_reasons = [f"{path}: proof does not establish {', '.join(missing)}"]
            continue
        verdict = _dungeon_proof.validate_receipt(data)
        if verdict.get("passed"):
            return path, []
        last_reasons = [f"{path}: " + "; ".join(verdict.get("fail_reasons") or ["fail"])]
    return None, last_reasons


def cmd_close(args: argparse.Namespace) -> int:
    coord_dir = resolve_coord_dir(args.dir)
    now_iso = _now_iso(args.now)
    note = args.note or ""
    result_path = args.result_path or ""
    handoff_dir = args.handoff_dir.expanduser() if getattr(args, "handoff_dir", None) else None
    require_proof = bool(getattr(args, "require_dungeon_proof", False))
    force = bool(getattr(args, "force", False))
    topic_blob = ""
    with locked_store(coord_dir) as (state, commit):
        h = state["handoffs"].get(args.id)
        if not h:
            print(f"Unknown handoff id: {args.id}", file=sys.stderr)
            return 1
        current_status = h.get("status")
        if current_status not in OPEN_HANDOFF_STATUSES and not force:
            closed_by = h.get("closed_by") or "unknown"
            closed_at = h.get("closed_at") or "unknown"
            msg = (
                f"Handoff {args.id} is already closed "
                f"(status={current_status}, closed_by={closed_by}, closed_at={closed_at}); "
                f"pass --force to overwrite"
            )
            if getattr(args, "json", False):
                payload = {
                    "ok": False,
                    "reason": "already_closed",
                    "id": args.id,
                    "status": current_status,
                    "closed_by": h.get("closed_by"),
                    "closed_at": h.get("closed_at"),
                    "message": msg,
                }
                print(json.dumps(payload, indent=2), file=sys.stderr)
            else:
                print(msg, file=sys.stderr)
            return EXIT_CONFLICT
        topic_blob = " ".join(
            str(h.get(k) or "")
            for k in ("topic", "summary", "close_note", "result_path", "handoff_path")
        )
        needs_proof = require_proof or _handoff_text_claims_climb_door(
            note, result_path, topic_blob, h.get("handoff_path")
        )
        if needs_proof:
            scan_dir = handoff_dir
            if scan_dir is None and h.get("handoff_path"):
                hp = Path(str(h["handoff_path"])).expanduser()
                scan_dir = hp if hp.is_dir() else hp.parent
            if scan_dir is None:
                print(
                    "QA-016: climb/door close requires --handoff-dir (or handoff_path) "
                    "with a passing oos.dungeon_proof.v1 receipt",
                    file=sys.stderr,
                )
                return 1
            claim_text = " ".join((note, result_path, topic_blob))
            required_markers = []
            if re.search(r"\bdoor[_ ]?(crossed|proven)\b", claim_text, re.IGNORECASE):
                required_markers.append("door_crossed")
            if re.search(r"\b(climb[_ ]?proven|stair[_ ]?(crossed|proven))\b", claim_text, re.IGNORECASE):
                required_markers.append("climb_proven")
            proof_path, reasons = _find_passing_dungeon_proof(
                scan_dir, expected_rom_sha=h.get("rom_sha256"),
                required_markers=tuple(required_markers),
            )
            if proof_path is None:
                print(
                    "QA-016: refusing close — " + "; ".join(reasons),
                    file=sys.stderr,
                )
                return 1
            h["dungeon_proof_path"] = str(proof_path)
        prev_closed_by = h.get("closed_by")
        h["status"] = args.status
        h["closed_at"] = now_iso
        h["closed_by"] = args.owner
        if args.result_path:
            h["result_path"] = args.result_path
        if args.note:
            h["close_note"] = args.note
        event: dict[str, Any] = {
            "ts": now_iso,
            "event": "close",
            "id": args.id,
            "status": args.status,
            "owner": args.owner,
        }
        if force and current_status not in OPEN_HANDOFF_STATUSES:
            event["forced"] = True
            event["previous_status"] = current_status
            event["previous_closed_by"] = prev_closed_by
        commit(event)
    if args.json:
        print(json.dumps({"ok": True, "handoff": h}, indent=2))
    else:
        print(f"closed {args.id} status={args.status}")
    return 0


def cmd_queue_land(args: argparse.Namespace) -> int:
    coord_dir = resolve_coord_dir(args.dir)
    now_iso = _now_iso(args.now)
    row = {
        "branch": args.branch,
        "owner": args.owner,
        "status": args.status,
        "worktree": args.worktree or "",
        "commits": _parse_kv_pairs(args.commit),
        "proof": args.proof or "",
        "blocked_on": args.blocked_on or "",
        "updated_at": now_iso,
    }
    with locked_store(coord_dir) as (state, commit):
        state["landing_queue"][args.branch] = row
        commit({"ts": now_iso, "event": "queue_land", "data": row})
    if args.json:
        print(json.dumps({"ok": True, "landing": row}, indent=2))
    else:
        print(f"landing-queue {args.branch} [{args.status}] owner={args.owner}")
    return 0


def record_promotion_event(
    *,
    coord_dir: Path,
    owner: str,
    reason: str,
    old_editable_sha256: str,
    new_editable_sha256: str,
    new_playable_sha256: str,
    rollback: str = "",
    git_commit: str = "",
    now: str | None = None,
) -> dict[str, Any]:
    now_iso = _now_iso(now)
    entry = {
        "ts": now_iso,
        "owner": owner,
        "reason": reason,
        "old_editable_sha256": old_editable_sha256,
        "new_editable_sha256": new_editable_sha256,
        "new_playable_sha256": new_playable_sha256,
        "rollback": rollback,
        "git_commit": git_commit,
    }
    with locked_store(coord_dir) as (state, commit):
        promos = list(state.get("promotions") or [])
        promos.append(entry)
        if len(promos) > 32:
            promos = promos[-32:]
        state["promotions"] = promos
        commit({"ts": now_iso, "event": "promotion", "data": entry})
    return entry


def cmd_promote_event(args: argparse.Namespace) -> int:
    coord_dir = resolve_coord_dir(args.dir)
    entry = record_promotion_event(
        coord_dir=coord_dir,
        owner=args.owner,
        reason=args.reason,
        old_editable_sha256=args.old_editable_sha256 or "",
        new_editable_sha256=args.new_editable_sha256,
        new_playable_sha256=args.new_playable_sha256,
        rollback=args.rollback or "",
        git_commit=args.git_commit or "",
        now=args.now,
    )
    if args.json:
        print(json.dumps({"ok": True, "promotion": entry}, indent=2))
    else:
        print(
            f"recorded promotion ed={entry['new_editable_sha256'][:12]} "
            f"run={entry['new_playable_sha256'][:12]} by {entry['owner']}"
        )
    return 0


def render_board_markdown(state: dict[str, Any], active_leases: list[dict[str, Any]]) -> str:
    """Compact generated Markdown summary (<=160c per line, inbox_lint-friendly)."""
    lines = [
        f"# Oracle Agent Coordination Board (generated {state.get('updated_at', '-')})",
        "",
        "## Active Leases",
    ]
    if not active_leases and not state.get("claims"):
        lines.append("- (none)")
    else:
        claims = state.get("claims") or {}
        seen: set[tuple[str, str]] = set()
        for lease in active_leases:
            owner = lease.get("owner", "?")
            scope = lease.get("scope", "?")
            seen.add((owner, scope))
            extra = claims.get(_claim_key(owner, scope)) or {}
            banks = ",".join(extra.get("banks") or [])
            wram = ",".join(extra.get("wram") or [])
            suffix = f" banks=[{banks}]" if banks else ""
            if wram:
                suffix += f" wram=[{wram}]"
            row = f"- {owner} | {scope} | maps={lease.get('maps', [])} rooms={lease.get('rooms', [])}{suffix}"
            lines.append(row[:158])
        for c in claims.values():
            key = (c.get("owner", "?"), c.get("scope", "?"))
            if key in seen:
                continue
            row = f"- {key[0]} | {key[1]} | banks={c.get('banks', [])} wram={c.get('wram', [])}"
            lines.append(row[:158])

    lines += ["", "## Open & Claimed Handoffs"]
    open_h = [h for h in (state.get("handoffs") or {}).values() if h.get("status") in ("open", "claimed")]
    open_h.sort(key=lambda r: r.get("created_at", ""))
    if not open_h:
        lines.append("- (none)")
    else:
        for h in open_h:
            who = f"claimed:{h['claimed_by']}" if h.get("claimed_by") else f"to:{h.get('to', 'any')}"
            row = f"- {h['id']} [{h['next_action']}] {h['from']}->{who}: {h['summary']}"
            lines.append(row[:158])

    lines += ["", "## Landing Queue"]
    lq = [r for r in (state.get("landing_queue") or {}).values() if r.get("status") in ("ready", "blocked")]
    if not lq:
        lines.append("- (none)")
    else:
        for r in sorted(lq, key=lambda x: x.get("updated_at", "")):
            blk = f" blocked={r['blocked_on']}" if r.get("blocked_on") else ""
            row = f"- {r['branch']} [{r['status']}] owner={r['owner']}{blk}"
            lines.append(row[:158])

    lines += ["", "## Recent Live-ROM Promotions"]
    promos = (state.get("promotions") or [])[-5:]
    if not promos:
        lines.append("- (none)")
    else:
        for p in reversed(promos):
            row = (
                f"- {p['ts']} {p['owner']}: ed={p['new_editable_sha256'][:8]} "
                f"run={p['new_playable_sha256'][:8]} ({p['reason']})"
            )
            lines.append(row[:158])
    return "\n".join(lines) + "\n"


def cmd_status(args: argparse.Namespace) -> int:
    coord_dir = resolve_coord_dir(args.dir)
    now_dt = lane_lease.parse_now(args.now)
    leases_path = _leases_file_arg(args)
    rc_l, out_l, _ = _call_lane_lease(["--file", str(leases_path), "list", "--json"])
    active_leases: list[dict[str, Any]] = []
    if rc_l == 0 and out_l.strip():
        parsed = json.loads(out_l)
        active_leases = parsed.get("leases", []) if isinstance(parsed, dict) else []

    with locked_store(coord_dir) as (state, _commit):
        _prune_expired_claims(state, now_dt)
        snapshot = json.loads(json.dumps(state))

    if getattr(args, "write_board", False):
        board_text = render_board_markdown(snapshot, active_leases)
        board_path = coord_dir / "board.md"
        tmp = coord_dir / f".board.md.tmp.{os.getpid()}"
        tmp.write_text(board_text, encoding="utf-8")
        os.replace(tmp, board_path)

    if args.json:
        print(json.dumps({"leases": active_leases, "state": snapshot}, indent=2))
    else:
        print(render_board_markdown(snapshot, active_leases), end="")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", help=f"Coord store dir (default {DEFAULT_COORD_DIR}, env {ENV_COORD_DIR})")
    ap.add_argument("--leases-file", help="Override lane_lease.py leases.json path")
    ap.add_argument("--now", help="Override UTC ISO timestamp (testing)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_claim = sub.add_parser("claim", help="Claim disjoint maps/rooms/files/banks/WRAM")
    p_claim.add_argument("--owner", required=True)
    p_claim.add_argument("--scope", required=True)
    p_claim.add_argument("--worktree")
    p_claim.add_argument("--branch")
    p_claim.add_argument("--maps", nargs="*", default=[])
    p_claim.add_argument("--rooms", nargs="*", default=[])
    p_claim.add_argument("--files", nargs="*", default=[])
    p_claim.add_argument("--banks", nargs="*", default=[])
    p_claim.add_argument("--wram", nargs="*", default=[])
    p_claim.add_argument("--ttl-min", type=float, default=120.0)
    p_claim.add_argument("--json", action="store_true")

    p_rel = sub.add_parser("release", help="Release claim + lane lease")
    p_rel.add_argument("--owner", required=True)
    p_rel.add_argument("--scope")
    p_rel.add_argument("--json", action="store_true")

    p_ho = sub.add_parser("handoff", help="Create a structured handoff ticket")
    p_ho.add_argument("--id")
    p_ho.add_argument("--from", dest="from_owner", required=True)
    p_ho.add_argument("--to", dest="to_owner", default="any")
    p_ho.add_argument("--next", dest="next_action", choices=NEXT_ACTIONS, required=True)
    p_ho.add_argument("--topic", required=True)
    p_ho.add_argument("--summary", required=True)
    p_ho.add_argument("--commit", action="append", default=[], help="repo=sha (repeatable)")
    p_ho.add_argument("--rom-sha256")
    p_ho.add_argument("--editable-sha256")
    p_ho.add_argument("--handoff-path")
    p_ho.add_argument("--check", action="append", default=[], help="Checklist item (repeatable)")
    p_ho.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an existing handoff ticket with the same id",
    )
    p_ho.add_argument("--json", action="store_true")

    p_next = sub.add_parser("next", help="List open handoff tickets")
    p_next.add_argument("--action", choices=NEXT_ACTIONS)
    p_next.add_argument("--to")
    p_next.add_argument("--include-claimed", action="store_true")
    p_next.add_argument("--json", action="store_true")

    p_pu = sub.add_parser("pickup", help="Atomically claim an open handoff ticket")
    p_pu.add_argument("--id", required=True)
    p_pu.add_argument("--owner", required=True)
    p_pu.add_argument("--json", action="store_true")

    p_cl = sub.add_parser("close", help="Close or supersede a handoff ticket")
    p_cl.add_argument("--id", required=True)
    p_cl.add_argument("--owner", required=True)
    p_cl.add_argument("--status", choices=("done", "superseded"), default="done")
    p_cl.add_argument("--result-path")
    p_cl.add_argument("--note")
    p_cl.add_argument(
        "--handoff-dir",
        type=Path,
        help="Private lane handoff dir (scan for oos.dungeon_proof.v1 on climb/door closes)",
    )
    p_cl.add_argument(
        "--require-dungeon-proof",
        action="store_true",
        help="Always require a passing dungeon_proof receipt under --handoff-dir / handoff_path",
    )
    p_cl.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an already-closed handoff ticket",
    )
    p_cl.add_argument("--json", action="store_true")

    p_ql = sub.add_parser("queue-land", help="Add or update a landing-queue row")
    p_ql.add_argument("--branch", required=True)
    p_ql.add_argument("--owner", required=True)
    p_ql.add_argument("--status", choices=LAND_STATUSES, default="ready")
    p_ql.add_argument("--worktree")
    p_ql.add_argument("--commit", action="append", default=[])
    p_ql.add_argument("--proof")
    p_ql.add_argument("--blocked-on")
    p_ql.add_argument("--json", action="store_true")

    p_pe = sub.add_parser("promote-event", help="Record a live-ROM promotion event")
    p_pe.add_argument("--owner", required=True)
    p_pe.add_argument("--reason", required=True)
    p_pe.add_argument("--old-editable-sha256")
    p_pe.add_argument("--new-editable-sha256", required=True)
    p_pe.add_argument("--new-playable-sha256", required=True)
    p_pe.add_argument("--rollback")
    p_pe.add_argument("--git-commit")
    p_pe.add_argument("--json", action="store_true")

    p_st = sub.add_parser("status", help="Show active leases, handoffs, queue, and promotions")
    p_st.add_argument("--write-board", action="store_true")
    p_st.add_argument("--json", action="store_true")

    p_rb = sub.add_parser("render-board", help="Render board.md from current state")
    p_rb.add_argument("--write-board", action="store_true", default=True)
    p_rb.add_argument("--json", action="store_true")

    p_mo = sub.add_parser("missing-op", help="Record or list missing z3ed operations")
    p_mo.add_argument("missing_op_action", nargs="?", choices=("list",), default=None)
    p_mo.add_argument("--op", help="Missing z3ed operation name (e.g. overworld-add-item)")
    p_mo.add_argument("--needed-for", help="Lane or task that hit the missing op")
    p_mo.add_argument("--example", default="", help="Example CLI invocation")
    p_mo.add_argument("--source", default="", help="Handoff or session citation")
    p_mo.add_argument("--backlog-file", help="Override z3ed_missing_ops.jsonl path")
    p_mo.add_argument("--json", action="store_true")

    p_rl = sub.add_parser("register-lane", help="Pin a private gameplay lane + FREEZE.md sync")
    p_rl.add_argument("--name", required=True)
    p_rl.add_argument("--project", required=True, type=Path)
    p_rl.add_argument("--editable", required=True, type=Path)
    p_rl.add_argument("--playable", required=True, type=Path)
    p_rl.add_argument("--handoff-dir", type=Path, help="Write FREEZE.md + patch CONTROLLER/PRIVATE_LANE")
    p_rl.add_argument("--owner", default="coord")
    p_rl.add_argument("--evidence")
    p_rl.add_argument("--note")
    p_rl.add_argument("--merged-sha")
    p_rl.add_argument("--proof-sha")
    p_rl.add_argument("--selection", type=Path, help="Override gameplay_cartridge.json")
    p_rl.add_argument("--refresh", action="store_true")
    p_rl.add_argument("--json", action="store_true")

    p_ls = sub.add_parser("lane-status", help="VALID / INVALIDATED / MISSING for a gameplay lane")
    p_ls.add_argument("--name", required=True)
    p_ls.add_argument("--selection", type=Path)
    p_ls.add_argument(
        "--handoff-dir",
        type=Path,
        help="Also check FREEZE.md + latest oos.dungeon_proof.v1 under this handoff dir",
    )
    p_ls.add_argument("--json", action="store_true")

    p_bp = sub.add_parser("breakpoint", help="Coord-only FoS/scout BREAKPOINT.json transitions")
    p_bp.add_argument("breakpoint_action", choices=("get", "set", "sync-md"))
    p_bp.add_argument("--lane-dir", type=Path, required=True, help="Handoff dir with BREAKPOINT.json")
    p_bp.add_argument("--state", choices=("FROZEN_SCOUT", "IMPROVE", "RESEAL_PENDING"))
    p_bp.add_argument("--sealed-sha")
    p_bp.add_argument("--awaiting-ack", choices=("true", "false"))
    p_bp.add_argument("--owner", default="coord")
    p_bp.add_argument("--force-worker", action="store_true", help="Diagnostic only; workers still cannot re-open awaiting_ack")
    p_bp.add_argument("--json", action="store_true")
    return ap


DEFAULT_MISSING_OPS_FILE = Path.home() / ".context" / "projects" / "oracle-of-secrets" / "scratchpad" / "operations" / "z3ed_missing_ops.jsonl"


def _resolve_missing_ops_file(override: str | None) -> Path:
    return Path(override).expanduser() if override else DEFAULT_MISSING_OPS_FILE


def cmd_missing_op(args: argparse.Namespace) -> int:
    backlog = _resolve_missing_ops_file(getattr(args, "backlog_file", None))
    action = getattr(args, "missing_op_action", None)
    if action == "list":
        entries: list[dict[str, Any]] = []
        if backlog.is_file():
            for line in backlog.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                entries.append(json.loads(line))
        grouped: dict[str, dict[str, Any]] = {}
        for rec in entries:
            op = str(rec.get("op", "")).strip()
            if not op:
                continue
            bucket = grouped.setdefault(
                op,
                {"op": op, "count": 0, "lanes": [], "examples": [], "sources": []},
            )
            bucket["count"] += 1
            lane = str(rec.get("needed_for", "")).strip()
            if lane and lane not in bucket["lanes"]:
                bucket["lanes"].append(lane)
            ex = str(rec.get("example", "")).strip()
            if ex and ex not in bucket["examples"]:
                bucket["examples"].append(ex)
            src = str(rec.get("source", "")).strip()
            if src and src not in bucket["sources"]:
                bucket["sources"].append(src)
        ranked = sorted(grouped.values(), key=lambda r: (-r["count"], r["op"]))
        if args.json:
            print(json.dumps({"backlog": str(backlog), "total_requests": len(entries), "ops": ranked}, indent=2))
        else:
            print(f"[missing-op] {len(ranked)} unique op(s), {len(entries)} request(s) ({backlog})")
            for r in ranked:
                ex_str = f" | ex: {r['examples'][0]}" if r["examples"] else ""
                print(f"  {r['count']:2d}x {r['op']} (lanes: {', '.join(r['lanes']) or '-'}){ex_str}")
        return 0

    op_name = (getattr(args, "op", None) or "").strip()
    needed_for = (getattr(args, "needed_for", None) or "").strip()
    if not op_name or not needed_for:
        print("missing-op requires --op and --needed-for (or subcommand 'list')", file=sys.stderr)
        return 2
    ts = _now_iso(args.now)
    rec = {
        "ts": ts,
        "op": op_name,
        "needed_for": needed_for,
        "example": (getattr(args, "example", None) or "").strip(),
        "source": (getattr(args, "source", None) or "").strip(),
    }
    backlog.parent.mkdir(parents=True, exist_ok=True)
    with backlog.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, sort_keys=True) + "\n")
    if args.json:
        print(json.dumps({"ok": True, "backlog": str(backlog), "record": rec}, indent=2))
    else:
        print(f"recorded missing-op {op_name} needed_for={needed_for} -> {backlog}")
    return 0


def cmd_register_lane(args: argparse.Namespace) -> int:
    import gameplay_cartridge
    import lane_freeze

    sel = Path(args.selection).expanduser() if args.selection else None
    selection = gameplay_cartridge.record_lane(
        name=args.name,
        project=args.project,
        editable=args.editable,
        playable=args.playable,
        evidence=args.evidence,
        registered_by=args.owner,
        registered_at=_now_iso(args.now),
        note=args.note,
        merged_sha=args.merged_sha,
        proof_sha=args.proof_sha,
        path=sel,
        refresh=bool(args.refresh),
    )
    entry = selection["lanes"][args.name]
    docs: dict[str, Any] = {}
    if args.handoff_dir:
        docs = lane_freeze.sync_lane_docs(args.handoff_dir, entry, lane=args.name)
    payload = {"ok": True, "lane": args.name, "entry": entry, "docs": docs}
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"registered lane {args.name} playable={entry['playable_sha256'][:12]}… "
            f"editable={entry['editable_sha256'][:12]}…"
        )
        if docs.get("freeze_md"):
            print(f"  FREEZE.md -> {docs['freeze_md']}")
        for p in docs.get("patched") or []:
            print(f"  patched {p}")
    return 0


def cmd_lane_status(args: argparse.Namespace) -> int:
    import gameplay_cartridge

    sel = Path(args.selection).expanduser() if args.selection else None
    status = gameplay_cartridge.lane_status(args.name, path=sel)
    warnings: list[str] = []
    handoff_dir = args.handoff_dir.expanduser() if getattr(args, "handoff_dir", None) else None
    if handoff_dir is not None:
        freeze = handoff_dir / "FREEZE.md"
        if not freeze.is_file():
            warnings.append(f"missing FREEZE.md under {handoff_dir}")
            if status.get("status") == "VALID":
                status["status"] = "INVALIDATED"
            problems = list(status.get("problems") or [])
            problems.append(f"missing FREEZE.md: {freeze}")
            status["problems"] = problems
        proof_path, reasons = _find_passing_dungeon_proof(
            handoff_dir, expected_rom_sha=status.get("playable_sha256"), expected_lane=args.name,
        )
        if proof_path is None:
            warnings.append("no passing oos.dungeon_proof.v1 under handoff dir")
            status["dungeon_proof"] = {"ok": False, "reasons": reasons}
        else:
            status["dungeon_proof"] = {"ok": True, "path": str(proof_path)}
    status["warnings"] = warnings
    if args.json:
        print(json.dumps(status, indent=2))
    else:
        print(f"lane {status['lane']}: {status['status']}")
        for p in status.get("problems") or []:
            print(f"  - {p}")
        for w in warnings:
            print(f"  warn: {w}")
        dp = status.get("dungeon_proof") or {}
        if dp.get("ok"):
            print(f"  dungeon_proof: {dp.get('path')}")
        elif "dungeon_proof" in status:
            print("  dungeon_proof: missing/failing")
    # Missing proof is a warning for lane-status (VALID still possible); FREEZE miss fails.
    return 0 if status["status"] == "VALID" else 1


BREAKPOINT_STATES = ("FROZEN_SCOUT", "IMPROVE", "RESEAL_PENDING")


def _breakpoint_path(lane_dir: Path) -> Path:
    return lane_dir.expanduser() / "BREAKPOINT.json"


def _read_breakpoint(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {
            "state": "IMPROVE",
            "sealed_sha": None,
            "awaiting_ack": True,
            "updated_by": None,
            "updated_at": None,
        }
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("BREAKPOINT.json must be an object")
    return data


def _write_breakpoint_md(lane_dir: Path, data: dict[str, Any]) -> Path:
    md = lane_dir / "BREAKPOINT.md"
    ack = "awaiting coord ACK" if data.get("awaiting_ack") else "Coord ACK stands"
    sealed = data.get("sealed_sha") or "(none)"
    body = (
        f"# Breakpoint — machine state\n\n"
        f"## State\n"
        f"**{ack}**. state=`{data.get('state')}` sealed=`{sealed}`.\n"
        f"updated_by=`{data.get('updated_by')}` at `{data.get('updated_at')}`.\n\n"
        f"Do NOT flip awaiting_ack from worker sessions; use "
        f"`oos_coord.py breakpoint set` (coord only).\n"
    )
    md.write_text(body, encoding="utf-8")
    return md


def cmd_breakpoint(args: argparse.Namespace) -> int:
    lane_dir = args.lane_dir.expanduser()
    lane_dir.mkdir(parents=True, exist_ok=True)
    path = _breakpoint_path(lane_dir)
    data = _read_breakpoint(path)
    action = args.breakpoint_action
    if action == "get":
        if args.json:
            print(json.dumps(data, indent=2))
        else:
            print(
                f"state={data.get('state')} awaiting_ack={data.get('awaiting_ack')} "
                f"sealed={data.get('sealed_sha')}"
            )
        return 0
    if action == "sync-md":
        md = _write_breakpoint_md(lane_dir, data)
        print(json.dumps({"ok": True, "md": str(md), **data}, indent=2) if args.json else f"synced {md}")
        return 0
    # set
    if not args.force_worker and args.owner and not str(args.owner).startswith(("coord", "cursor-act23", "scawful")):
        # Soft role check: worker owners cannot reopen awaiting_ack once cleared.
        if data.get("awaiting_ack") is False and args.awaiting_ack == "true":
            print("workers cannot set awaiting_ack=true after ACK", file=sys.stderr)
            return EXIT_CONFLICT
    if args.state:
        if args.state not in BREAKPOINT_STATES:
            print(f"invalid state {args.state}", file=sys.stderr)
            return 1
        data["state"] = args.state
    if args.sealed_sha:
        data["sealed_sha"] = args.sealed_sha.strip().lower()
    if args.awaiting_ack is not None:
        want = args.awaiting_ack == "true"
        if data.get("awaiting_ack") is False and want and not (
            str(args.owner).startswith(("coord", "cursor-act23", "scawful"))
        ):
            print("cannot reopen awaiting_ack without coord owner", file=sys.stderr)
            return EXIT_CONFLICT
        data["awaiting_ack"] = want
    data["updated_by"] = args.owner
    data["updated_at"] = _now_iso(args.now)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    md = _write_breakpoint_md(lane_dir, data)
    if args.json:
        print(json.dumps({"ok": True, "path": str(path), "md": str(md), **data}, indent=2))
    else:
        print(f"breakpoint {data['state']} awaiting_ack={data['awaiting_ack']} -> {path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    return {
        "claim": cmd_claim,
        "release": cmd_release,
        "handoff": cmd_handoff,
        "next": cmd_next,
        "pickup": cmd_pickup,
        "close": cmd_close,
        "queue-land": cmd_queue_land,
        "promote-event": cmd_promote_event,
        "status": cmd_status,
        "render-board": cmd_status,
        "missing-op": cmd_missing_op,
        "register-lane": cmd_register_lane,
        "lane-status": cmd_lane_status,
        "breakpoint": cmd_breakpoint,
    }[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
