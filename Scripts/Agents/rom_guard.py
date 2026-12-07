#!/usr/bin/env python3
"""Pre-launch ROM guard for owned native runs and farm jobs.

On 2026-11-26, 149 of 270 owned Mesen sessions failed. Most were the same
owner re-running the same ROM bytes: one Goron ROM failed 10 times in a row,
and several lanes tested ROMs built before the shared engine fixes in
9a48bf1ba. This guard runs before a Mesen starts and makes two checks.

1. Base check. The ROM's build receipt (<rom>.build.json or <stem>.build.json)
   must describe these exact bytes and name the git commit it was built from.
   That commit must contain the test floor commit in AFS
   scratchpad/operations/native_test_floor.json. A known commit without the
   floor is STALE and refused. A ROM without a matching receipt, or a receipt
   without a commit (receipts before 2026-11-27), is UNKNOWN and only warned.
2. Repeat check. When the same owner's last REPEAT_LIMIT sessions on these
   exact ROM bytes all failed, the next launch is refused. Fix the ROM or the
   driver statically and read the failing session.log first.

Overrides (each needs a reason; the reason is logged into the session record):
  OOS_ALLOW_STALE_ROM="pinned campaign fixture"     skip the base refusal
  OOS_ALLOW_REPEAT_RUN="driver now waits for $10"   skip the repeat refusal

The shared gameplay selection binds the saved Yaze input and Run output to verified
SHA-256s. A stale-base override does not override this content check.

Commands:
  rom_guard.py current     Print the verified Run path (or selected private lane).
  rom_guard.py check --rom ROM [--owner NAME] [--record ID]
      Exit 0 = launch (warnings go to stderr), 4 = refused.
      Inside `native_session.py run` the owner and record come from the
      session environment. The ROM's hashes and verdict are written to the
      session record under "roms".
  rom_guard.py floor [--set COMMIT --reason TEXT] [--allow SHA256 --reason TEXT]
      Show or move the test floor (the integrator moves it after shared
      engine fixes land on master), or allow one ROM by sha256.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import gameplay_cartridge

REFUSED = 4
REPEAT_LIMIT = 3
REPEAT_WINDOW_HOURS = 24.0
STALE_ENV = "OOS_ALLOW_STALE_ROM"
REPEAT_ENV = "OOS_ALLOW_REPEAT_RUN"
PINNED_ENV = gameplay_cartridge.PINNED_PLAYABLE_ENV
RECORD_ENVS = ("OOS_NATIVE_SESSION_RECORD_ID", "OOS_NATIVE_SESSION_INSTANCE")

_spec = importlib.util.spec_from_file_location("session_records", Path(__file__).with_name("session_records.py"))
records = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(records)


def floor_path() -> Path:
    override = os.environ.get("OOS_NATIVE_TEST_FLOOR")
    if override:
        return Path(override)
    return records.records_dir().parent / "operations" / "native_test_floor.json"


def load_floor() -> dict:
    try:
        return json.loads(floor_path().read_text())
    except (OSError, ValueError):
        return {}


def rom_identity(rom: Path) -> dict:
    data = rom.read_bytes()
    return {"path": str(rom.resolve()), "sha256": hashlib.sha256(data).hexdigest(),
            "crc32": f"{zlib.crc32(data) & 0xFFFFFFFF:08X}", "size": len(data)}


def find_receipt(rom: Path) -> Path | None:
    for candidate in (rom.with_name(rom.name + ".build.json"), rom.with_suffix(".build.json")):
        if candidate.is_file():
            return candidate
    return None


def receipt_commit(receipt: dict) -> str | None:
    git = receipt.get("git") or {}
    return git.get("commit") if isinstance(git, dict) else None


def is_ancestor(floor: str, commit: str, repo: Path = REPO) -> bool | None:
    """True/False, or None when git cannot answer (unknown object)."""
    proc = subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", floor, commit],
                          capture_output=True, text=True)
    if proc.returncode in (0, 1):
        return proc.returncode == 0
    return None


def base_verdict(rom: Path, identity: dict, floor: dict, repo: Path = REPO) -> dict:
    """{"status": ok|stale|unknown|allowed|no-floor, "detail": text, "commit": ...}"""
    for allowed in floor.get("allow") or []:
        prefix = str(allowed.get("sha256", "")).lower()
        if prefix and identity["sha256"].startswith(prefix):
            return {"status": "allowed", "detail": f"allowed by floor file: {allowed.get('reason', '-')}"}
    receipt_file = find_receipt(rom)
    if receipt_file is None:
        return {"status": "unknown", "detail": "no build receipt beside the ROM"}
    try:
        receipt = json.loads(receipt_file.read_text())
    except (OSError, ValueError) as error:
        return {"status": "unknown", "detail": f"unreadable receipt {receipt_file.name}: {error}"}
    output = (receipt.get("artifacts") or {}).get("output_rom") or {}
    if output.get("sha256") != identity["sha256"]:
        return {"status": "unknown", "detail": f"{receipt_file.name} describes other bytes (ROM edited after build?)"}
    commit = receipt_commit(receipt)
    if not commit:
        return {"status": "unknown", "detail": f"{receipt_file.name} has no git commit (built before receipts recorded one)"}
    floor_commit = floor.get("commit")
    if not floor_commit:
        return {"status": "no-floor", "detail": f"built from {commit[:10]}; no test floor set", "commit": commit}
    contains = is_ancestor(floor_commit, commit, Path(receipt.get("root") or repo) if receipt.get("root") else repo)
    if contains is None:
        contains = is_ancestor(floor_commit, commit, repo)
    dirty = " + uncommitted edits" if (receipt.get("git") or {}).get("dirty") else ""
    if contains:
        return {"status": "ok", "detail": f"built from {commit[:10]}{dirty}, contains floor {floor_commit[:10]}",
                "commit": commit}
    if contains is None:
        return {"status": "unknown", "detail": f"git cannot compare {commit[:10]} with floor {floor_commit[:10]}",
                "commit": commit}
    return {"status": "stale", "commit": commit,
            "detail": f"built from {commit[:10]}{dirty}, which lacks floor {floor_commit[:10]} "
                      f"({floor.get('reason', 'shared fixes')}). Rebase and rebuild."}


def _record_roms(record: dict) -> list[dict]:
    """ROM identities a record knows: guard entries plus Mesen's sampled crc32."""
    found = [dict(r) for r in record.get("roms") or []]
    for sample in (record.get("native_samples") or {}).values():
        rom = (sample or {}).get("rom") or {}
        if rom.get("crc32"):
            found.append({"crc32": str(rom["crc32"]).upper()})
    return found


def _same_rom(entry: dict, identity: dict) -> bool:
    if entry.get("sha256"):
        return entry["sha256"] == identity["sha256"]
    return entry.get("crc32") == identity["crc32"]


def repeat_failures(owner: str, identity: dict, exclude: str | None,
                    session_records: list[dict] | None = None,
                    hours: float = REPEAT_WINDOW_HOURS) -> list[dict]:
    """The owner's trailing run of failed sessions on these ROM bytes, newest last."""
    if session_records is None:
        session_records = records.records(include_old_hours=hours)
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)
    mine = []
    for record in session_records:
        if record.get("owner") != owner or record.get("id") == exclude:
            continue
        if record.get("state") in records.ACTIVE_STATES:
            continue
        try:
            started = dt.datetime.fromisoformat(record.get("started_at", ""))
        except ValueError:
            continue
        if started < cutoff:
            continue
        if any(_same_rom(entry, identity) for entry in _record_roms(record)):
            mine.append((started, record))
    streak = []
    for _started, record in sorted(mine, key=lambda pair: pair[0]):
        if record.get("state") == "failed":
            streak.append(record)
        else:
            streak = []
    return streak


def evaluate(rom: Path, owner: str | None, exclude: str | None = None, floor: dict | None = None,
             session_records: list[dict] | None = None, env=os.environ, log=None,
             pinned_sha: str | None = None) -> tuple[int, dict]:
    """Return (0 or REFUSED, the entry to store under the session record's "roms")."""
    log = log or (lambda message: print(f"rom_guard: {message}", file=sys.stderr))
    identity = rom_identity(rom)
    floor = load_floor() if floor is None else floor
    base = base_verdict(rom, identity, floor)
    refusals, overrides = [], {}
    selected = None
    effective_pinned = pinned_sha if pinned_sha is not None else (env.get(PINNED_ENV) or None)
    try:
        selected = gameplay_cartridge.check_gameplay_sha(identity["sha256"], pinned_sha=effective_pinned)
        if effective_pinned:
            overrides["pinned_snapshot"] = effective_pinned
    except (OSError, ValueError, KeyError, TypeError) as error:
        refusals.append(f"Game content check failed: {error}")
    if base["status"] == "stale":
        if env.get(STALE_ENV):
            overrides["stale"] = env[STALE_ENV]
            log(f"STALE base allowed by {STALE_ENV}: {env[STALE_ENV]} ({base['detail']})")
        else:
            refusals.append(f"STALE ROM {rom.name}: {base['detail']} "
                            f"To test it anyway set {STALE_ENV}=\"<reason>\".")
    elif base["status"] in ("unknown", "no-floor"):
        log(f"warning: base of {rom.name} not verified: {base['detail']}")
    streak = repeat_failures(owner, identity, exclude, session_records) if owner else []
    if len(streak) >= REPEAT_LIMIT:
        last = streak[-1]
        if env.get(REPEAT_ENV):
            overrides["repeat"] = env[REPEAT_ENV]
            log(f"repeat run allowed by {REPEAT_ENV}: {env[REPEAT_ENV]} ({len(streak)} prior failures)")
        else:
            refusals.append(
                f"REPEAT: {owner}'s last {len(streak)} sessions on these exact bytes of {rom.name} "
                f"(sha256 {identity['sha256'][:12]}) all failed; newest {last.get('id')} log {last.get('log')}. "
                f"Read that log and fix the ROM or driver statically. If the driver changed, set "
                f"{REPEAT_ENV}=\"<what changed>\".")
    entry = dict(identity, base=base["status"], base_detail=base["detail"],
                 checked_at=records._now(), refused=bool(refusals), overrides=overrides)
    entry["gameplay_selection"] = str(selected) if selected else None
    entry["refusal_reasons"] = refusals
    for message in refusals:
        log(f"REFUSED {message}")
    if not refusals:
        log(f"ok {rom.name} sha256 {identity['sha256'][:12]} gameplay {selected} base {base['status']}")
    return (REFUSED if refusals else 0), entry


def remember(record_id: str, entry: dict) -> None:
    records.update(record_id, lambda record: record.setdefault("roms", []).append(entry))


def check(rom: Path, owner: str | None, record_id: str | None, **kwargs) -> int:
    code, entry = evaluate(rom, owner, exclude=record_id, **kwargs)
    if record_id:
        remember(record_id, entry)
    return code


def cmd_check(args) -> int:
    rom = Path(args.rom)
    if not rom.is_file():
        print(f"rom_guard: ROM not found: {rom}", file=sys.stderr)
        return 2
    record_id = args.record or next((os.environ[k] for k in RECORD_ENVS if os.environ.get(k)), None)
    owner = args.owner
    if owner is None and record_id:
        owner = (records.load(record_id) or {}).get("owner")
    return check(rom, owner, record_id, pinned_sha=args.pinned_sha)


def cmd_floor(args) -> int:
    path = floor_path()
    floor = load_floor()
    if args.set or args.allow:
        if not args.reason:
            print("floor: --reason is required", file=sys.stderr)
            return 2
        stamp = records._now()
        if args.set:
            commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--verify", args.set + "^{commit}"],
                                    capture_output=True, text=True)
            if commit.returncode != 0:
                print(f"floor: unknown commit {args.set}", file=sys.stderr)
                return 2
            floor.update(commit=commit.stdout.strip(), reason=args.reason, set_at=stamp)
        if args.allow:
            floor.setdefault("allow", []).append({"sha256": args.allow.lower(), "reason": args.reason,
                                                  "added_at": stamp})
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(floor, indent=2) + "\n")
        os.replace(tmp, path)
    print(json.dumps(floor or {"commit": None}, indent=2))
    print(f"(file: {path})", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--rom", required=True)
    c.add_argument("--owner")
    c.add_argument("--record")
    c.add_argument("--pinned-sha", metavar="SHA256",
                   help=f"Verify read-only snapshot against recorded playable SHA256 (or set {PINNED_ENV})")
    sub.add_parser("current", help="Print the verified playable path for this gameplay lane")
    f = sub.add_parser("floor")
    f.add_argument("--set", metavar="COMMIT")
    f.add_argument("--allow", metavar="SHA256")
    f.add_argument("--reason")
    args = parser.parse_args(argv)
    if args.cmd == "current":
        try:
            path, _ = gameplay_cartridge.selected_cartridge()
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"rom_guard: REFUSED {error}", file=sys.stderr)
            return REFUSED
        print(path)
        return 0
    return cmd_check(args) if args.cmd == "check" else cmd_floor(args)


if __name__ == "__main__":
    sys.exit(main())
