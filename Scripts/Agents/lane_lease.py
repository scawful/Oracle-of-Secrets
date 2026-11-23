#!/usr/bin/env python3
"""Lightweight AFS lane/region lease registry for multi-agent coordination.

Prevents overlapping multi-agent edits across overworld maps, dungeon rooms,
files/directories, and named scopes before workers launch or write.

Default registry:
  ~/.context/projects/oracle-of-secrets/scratchpad/leases.json
Override with --file PATH or OOS_LANE_LEASES.

Commands:
  lane_lease.py claim --owner ID --scope NAME [--maps ...] [--rooms ...] [--files ...] [--ttl-min 120] [--pid PID]
  lane_lease.py check [--owner ID] [--scope NAME] [--maps ...] [--rooms ...] [--files ...]
  lane_lease.py list [--include-expired] [--prune]
  lane_lease.py release --owner ID [--scope NAME]

Exit codes:
  0  ok / no conflict
  1  invalid usage or nothing matched on release
  2  overlap with another live owner (claim / check)
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import posixpath
import subprocess
import sys
import tempfile
from typing import Any

DEFAULT_LEASES_FILE = Path(
    "~/.context/projects/oracle-of-secrets/scratchpad/leases.json"
).expanduser()
ENV_LEASES_FILE = "OOS_LANE_LEASES"
SCHEMA_VERSION = 1
DEFAULT_TTL_MIN = 120.0
EXIT_CONFLICT = 2


class ProcessInspectionError(RuntimeError):
    """PID identity could not be determined safely."""


def resolve_leases_path(cli_file: str | Path | None = None) -> Path:
    if cli_file:
        return Path(cli_file).expanduser()
    env_val = os.environ.get(ENV_LEASES_FILE)
    if env_val:
        return Path(env_val).expanduser()
    return DEFAULT_LEASES_FILE


def parse_now(raw: str | None) -> dt.datetime:
    if not raw:
        return dt.datetime.now(dt.timezone.utc)
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = dt.datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def format_ts(ts: dt.datetime) -> str:
    return ts.astimezone(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def process_start(pid: int) -> str | None:
    """Return normalized `ps -o lstart=` for PID, or None if the PID has exited."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return None
    except PermissionError:
        pass
    try:
        out = subprocess.run(
            ["/bin/ps", "-p", str(pid), "-o", "lstart="],
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        raise ProcessInspectionError(str(exc)) from exc
    start = " ".join(out.stdout.split())
    if out.returncode != 0 or not start:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return None
        except OSError:
            pass
        raise ProcessInspectionError(f"cannot inspect pid {pid}")
    return start


def _split_tokens(values: list[str] | None) -> list[str]:
    if not values:
        return []
    tokens: list[str] = []
    for raw in values:
        for part in str(raw).replace(",", " ").split():
            item = part.strip()
            if item:
                tokens.append(item)
    return tokens


def normalize_id(token: str) -> str:
    """Normalize hex/decimal map or room IDs ($81, 0x81, 129 -> 0x81); keep symbolic tags."""
    raw = token.strip()
    if not raw:
        return ""
    candidate = "0x" + raw[1:] if raw.startswith("$") else raw
    try:
        num = int(candidate, 0)
    except ValueError:
        return raw.lower()
    if num < 0:
        return raw.lower()
    width = 3 if num >= 0x100 else 2
    return f"0x{num:0{width}X}"


def normalize_file(token: str) -> str:
    raw = token.strip().replace("\\", "/")
    if not raw:
        return ""
    norm = posixpath.normpath(raw)
    if norm == ".":
        return ""
    while norm.startswith("./"):
        norm = norm[2:]
    return norm


def normalize_scope(scope: str | None) -> str:
    return (scope or "").strip().lower()


def normalize_resources(
    maps: list[str] | None = None,
    rooms: list[str] | None = None,
    files: list[str] | None = None,
) -> tuple[list[str], list[str], list[str]]:
    norm_maps = sorted({m for tok in _split_tokens(maps) if (m := normalize_id(tok))})
    norm_rooms = sorted({r for tok in _split_tokens(rooms) if (r := normalize_id(tok))})
    norm_files = sorted({f for tok in _split_tokens(files) if (f := normalize_file(tok))})
    return norm_maps, norm_rooms, norm_files


def files_overlap(a: str, b: str) -> bool:
    if a == b:
        return True
    return a.startswith(b + "/") or b.startswith(a + "/")


def expiry_reason(lease: dict[str, Any], now: dt.datetime) -> str | None:
    """Return a non-empty reason if the lease is expired or its bound PID exited/reused."""
    expires_raw = lease.get("expires_at")
    if isinstance(expires_raw, str) and expires_raw:
        try:
            expires_at = parse_now(expires_raw)
        except ValueError:
            return "invalid expires_at timestamp"
        if expires_at <= now:
            return f"ttl expired at {expires_raw}"
    pid = lease.get("pid")
    if isinstance(pid, int) and pid > 0:
        try:
            live_start = process_start(pid)
        except ProcessInspectionError:
            # Conservative: keep protected if ps cannot conclusively confirm exit.
            return None
        if live_start is None:
            return f"pid {pid} exited"
        recorded = lease.get("pid_start")
        if isinstance(recorded, str) and recorded and recorded != live_start:
            return f"pid {pid} reused"
    return None


@contextmanager
def _locked_registry(path: Path):
    lock_path = path.with_name(path.name + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _read_raw_leases(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    payload = json.loads(text)
    if isinstance(payload, dict) and isinstance(payload.get("leases"), list):
        return [entry for entry in payload["leases"] if isinstance(entry, dict)]
    if isinstance(payload, list):
        return [entry for entry in payload if isinstance(entry, dict)]
    raise ValueError(f"unexpected leases registry format in {path}")


def _write_leases_atomic(path: Path, leases: list[dict[str, Any]], now: dt.datetime) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "updated_at": format_ts(now),
        "leases": leases,
    }
    encoded = json.dumps(payload, indent=2, sort_keys=False) + "\n"
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def partition_leases(
    leases: list[dict[str, Any]],
    now: dt.datetime,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    active: list[dict[str, Any]] = []
    expired: list[dict[str, Any]] = []
    for lease in leases:
        reason = expiry_reason(lease, now)
        if reason is None:
            active.append(lease)
        else:
            expired.append(dict(lease, expired_reason=reason))
    return active, expired


def find_overlaps(
    active_leases: list[dict[str, Any]],
    *,
    owner: str | None = None,
    scope: str | None = None,
    maps: list[str] | None = None,
    rooms: list[str] | None = None,
    files: list[str] | None = None,
) -> list[dict[str, Any]]:
    want_scope = normalize_scope(scope)
    want_maps, want_rooms, want_files = normalize_resources(maps, rooms, files)
    want_map_set = set(want_maps)
    want_room_set = set(want_rooms)
    conflicts: list[dict[str, Any]] = []
    for lease in active_leases:
        if owner is not None and lease.get("owner") == owner:
            continue
        reasons: dict[str, Any] = {}
        lease_scope = normalize_scope(lease.get("scope"))
        if want_scope and lease_scope and want_scope == lease_scope:
            reasons["scope"] = lease.get("scope")
        lease_maps = set(lease.get("maps") or [])
        shared_maps = sorted(want_map_set & lease_maps)
        if shared_maps:
            reasons["maps"] = shared_maps
        lease_rooms = set(lease.get("rooms") or [])
        shared_rooms = sorted(want_room_set & lease_rooms)
        if shared_rooms:
            reasons["rooms"] = shared_rooms
        lease_files = list(lease.get("files") or [])
        shared_files: list[str] = []
        for wf in want_files:
            for lf in lease_files:
                if files_overlap(wf, lf):
                    shared_files.append(f"{wf} <-> {lf}" if wf != lf else wf)
        if shared_files:
            reasons["files"] = sorted(set(shared_files))
        if reasons:
            conflicts.append(
                {
                    "owner": lease.get("owner"),
                    "scope": lease.get("scope"),
                    "expires_at": lease.get("expires_at"),
                    "pid": lease.get("pid"),
                    "overlaps": reasons,
                }
            )
    return conflicts


def claim_lease(
    path: Path,
    *,
    owner: str,
    scope: str,
    maps: list[str] | None = None,
    rooms: list[str] | None = None,
    files: list[str] | None = None,
    ttl_min: float = DEFAULT_TTL_MIN,
    pid: int | None = None,
    notes: str | None = None,
    now: dt.datetime | None = None,
) -> tuple[bool, dict[str, Any]]:
    if not owner.strip():
        raise ValueError("owner must be non-empty")
    if not scope.strip():
        raise ValueError("scope must be non-empty")
    if ttl_min <= 0:
        raise ValueError("ttl_min must be > 0")
    current = now or dt.datetime.now(dt.timezone.utc)
    pid_start: str | None = None
    if pid is not None:
        if type(pid) is not int or pid <= 0:
            raise ValueError(f"invalid pid: {pid!r}")
        pid_start = process_start(pid)
        if pid_start is None:
            raise ValueError(f"pid {pid} is not running")
    norm_maps, norm_rooms, norm_files = normalize_resources(maps, rooms, files)
    with _locked_registry(path):
        raw = _read_raw_leases(path)
        active, expired = partition_leases(raw, current)
        conflicts = find_overlaps(
            active,
            owner=owner,
            scope=scope,
            maps=norm_maps,
            rooms=norm_rooms,
            files=norm_files,
        )
        if conflicts:
            if expired:
                _write_leases_atomic(path, active, current)
            return False, {
                "ok": False,
                "pruned": len(expired),
                "conflicts": conflicts,
            }
        # Update existing lease for same (owner, normalized scope), else append.
        norm_scope_key = normalize_scope(scope)
        kept = [
            entry
            for entry in active
            if not (
                entry.get("owner") == owner
                and normalize_scope(entry.get("scope")) == norm_scope_key
            )
        ]
        expires_at = current + dt.timedelta(minutes=ttl_min)
        record: dict[str, Any] = {
            "owner": owner,
            "scope": scope.strip(),
            "maps": norm_maps,
            "rooms": norm_rooms,
            "files": norm_files,
            "claimed_at": format_ts(current),
            "expires_at": format_ts(expires_at),
            "ttl_min": ttl_min,
            "pid": pid,
            "pid_start": pid_start,
        }
        if notes:
            record["notes"] = notes
        kept.append(record)
        _write_leases_atomic(path, kept, current)
        return True, {
            "ok": True,
            "pruned": len(expired),
            "lease": record,
        }


def check_leases(
    path: Path,
    *,
    owner: str | None = None,
    scope: str | None = None,
    maps: list[str] | None = None,
    rooms: list[str] | None = None,
    files: list[str] | None = None,
    now: dt.datetime | None = None,
    prune: bool = False,
) -> tuple[bool, dict[str, Any]]:
    current = now or dt.datetime.now(dt.timezone.utc)
    if prune:
        with _locked_registry(path):
            raw = _read_raw_leases(path)
            active, expired = partition_leases(raw, current)
            if expired:
                _write_leases_atomic(path, active, current)
    else:
        raw = _read_raw_leases(path)
        active, expired = partition_leases(raw, current)
    conflicts = find_overlaps(
        active,
        owner=owner,
        scope=scope,
        maps=maps,
        rooms=rooms,
        files=files,
    )
    return len(conflicts) == 0, {
        "ok": len(conflicts) == 0,
        "active_count": len(active),
        "expired_count": len(expired),
        "conflicts": conflicts,
    }


def list_leases(
    path: Path,
    *,
    now: dt.datetime | None = None,
    prune: bool = False,
    include_expired: bool = False,
) -> dict[str, Any]:
    current = now or dt.datetime.now(dt.timezone.utc)
    if prune:
        with _locked_registry(path):
            raw = _read_raw_leases(path)
            active, expired = partition_leases(raw, current)
            if expired:
                _write_leases_atomic(path, active, current)
    else:
        raw = _read_raw_leases(path)
        active, expired = partition_leases(raw, current)
    result: dict[str, Any] = {
        "file": str(path),
        "active": active,
        "expired_count": len(expired),
    }
    if include_expired:
        result["expired"] = expired
    return result


def release_leases(
    path: Path,
    *,
    owner: str,
    scope: str | None = None,
    now: dt.datetime | None = None,
) -> tuple[bool, dict[str, Any]]:
    current = now or dt.datetime.now(dt.timezone.utc)
    want_scope = normalize_scope(scope)
    with _locked_registry(path):
        raw = _read_raw_leases(path)
        active, expired = partition_leases(raw, current)
        kept: list[dict[str, Any]] = []
        released: list[dict[str, Any]] = []
        for entry in active:
            matches_owner = entry.get("owner") == owner
            matches_scope = (not want_scope) or (normalize_scope(entry.get("scope")) == want_scope)
            if matches_owner and matches_scope:
                released.append(entry)
            else:
                kept.append(entry)
        if released or expired:
            _write_leases_atomic(path, kept, current)
        return len(released) > 0, {
            "ok": len(released) > 0,
            "released": released,
            "pruned": len(expired),
        }


def _add_common_flags(parser: argparse.ArgumentParser, *, root: bool = False) -> None:
    default_none = None if root else argparse.SUPPRESS
    default_false = False if root else argparse.SUPPRESS
    parser.add_argument("--file", default=default_none, help="Override leases.json path")
    parser.add_argument("--json", action="store_true", default=default_false, help="Emit JSON output")
    parser.add_argument("--now", default=default_none, help="Override UTC ISO timestamp (tests)")


def _add_resource_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--maps", nargs="+", action="extend", default=[], help="Overworld map IDs (e.g. 0x81,0x82)")
    parser.add_argument("--rooms", nargs="+", action="extend", default=[], help="Dungeon room IDs (e.g. 0x25,0x27)")
    parser.add_argument("--files", nargs="+", action="extend", default=[], help="Repo-relative files or directories")


def _format_conflict_lines(conflicts: list[dict[str, Any]]) -> str:
    lines = ["lease conflict detected:"]
    for c in conflicts:
        parts = [f"{k}={v}" for k, v in c["overlaps"].items()]
        lines.append(
            f"  - owner={c['owner']} scope={c['scope']} expires={c['expires_at']} ({', '.join(parts)})"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    _add_common_flags(ap, root=True)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_claim = sub.add_parser("claim", help="Claim or renew a lease")
    _add_common_flags(p_claim)
    p_claim.add_argument("--owner", required=True)
    p_claim.add_argument("--scope", required=True)
    _add_resource_flags(p_claim)
    p_claim.add_argument("--ttl-min", type=float, default=DEFAULT_TTL_MIN)
    p_claim.add_argument("--pid", type=int, default=None, help="Optional long-lived worker PID to bind")
    p_claim.add_argument("--notes", default=None)

    p_check = sub.add_parser("check", help="Check whether target scope/resources overlap another live owner")
    _add_common_flags(p_check)
    p_check.add_argument("--owner", default=None, help="Exclude this owner's own leases from conflicts")
    p_check.add_argument("--scope", default=None)
    _add_resource_flags(p_check)
    p_check.add_argument("--prune", action="store_true", help="Write back pruned registry if expired entries exist")

    p_list = sub.add_parser("list", help="List active leases")
    _add_common_flags(p_list)
    p_list.add_argument("--include-expired", action="store_true")
    p_list.add_argument("--prune", action="store_true")

    p_rel = sub.add_parser("release", help="Release an owner's lease(s)")
    _add_common_flags(p_rel)
    p_rel.add_argument("--owner", required=True)
    p_rel.add_argument("--scope", default=None)

    args = ap.parse_args(argv)
    path = resolve_leases_path(args.file)
    try:
        now = parse_now(args.now)
    except ValueError as exc:
        print(f"invalid --now timestamp: {exc}", file=sys.stderr)
        return 1

    if args.cmd == "claim":
        try:
            ok, payload = claim_lease(
                path,
                owner=args.owner,
                scope=args.scope,
                maps=args.maps,
                rooms=args.rooms,
                files=args.files,
                ttl_min=args.ttl_min,
                pid=args.pid,
                notes=args.notes,
                now=now,
            )
        except ValueError as exc:
            print(f"refused: {exc}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(payload, indent=2))
        elif ok:
            lease = payload["lease"]
            print(
                f"claimed scope={lease['scope']} owner={lease['owner']} "
                f"expires={lease['expires_at']} maps={lease['maps']} rooms={lease['rooms']} files={lease['files']}"
            )
        else:
            print(_format_conflict_lines(payload["conflicts"]), file=sys.stderr)
        return 0 if ok else EXIT_CONFLICT

    if args.cmd == "check":
        ok, payload = check_leases(
            path,
            owner=args.owner,
            scope=args.scope,
            maps=args.maps,
            rooms=args.rooms,
            files=args.files,
            now=now,
            prune=args.prune,
        )
        if args.json:
            print(json.dumps(payload, indent=2))
        elif ok:
            print(f"ok: no overlaps ({payload['active_count']} active lease(s))")
        else:
            print(_format_conflict_lines(payload["conflicts"]), file=sys.stderr)
        return 0 if ok else EXIT_CONFLICT

    if args.cmd == "list":
        payload = list_leases(
            path,
            now=now,
            prune=args.prune,
            include_expired=args.include_expired,
        )
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            active = payload["active"]
            if not active:
                print(f"no active leases ({payload['expired_count']} expired)")
            else:
                for entry in active:
                    print(
                        f"{entry['owner']} | {entry['scope']} | expires={entry['expires_at']} | "
                        f"maps={entry.get('maps', [])} rooms={entry.get('rooms', [])} "
                        f"files={entry.get('files', [])}"
                        + (f" pid={entry['pid']}" if entry.get("pid") else "")
                    )
            if args.include_expired and payload.get("expired"):
                for entry in payload["expired"]:
                    print(
                        f"[EXPIRED: {entry['expired_reason']}] {entry['owner']} | {entry['scope']}"
                    )
        return 0

    if args.cmd == "release":
        ok, payload = release_leases(path, owner=args.owner, scope=args.scope, now=now)
        if args.json:
            print(json.dumps(payload, indent=2))
        elif ok:
            scopes = [e["scope"] for e in payload["released"]]
            print(f"released {len(scopes)} lease(s) for {args.owner}: {', '.join(scopes)}")
        else:
            print(f"no matching active lease for owner={args.owner}", file=sys.stderr)
        return 0 if ok else 1

    return 1


if __name__ == "__main__":
    sys.exit(main())
