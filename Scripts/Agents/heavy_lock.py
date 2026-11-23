#!/usr/bin/env python3
"""Shared heavy lock for native emulator runs, C++ builds and large test batches.

One heavy job at a time on this machine (scawful, 2026-09-26). The lock is the
directory /tmp/oos-heavy.lock (OOS_HEAVY_LOCK overrides it) with a JSON file
`owner` inside. A stable advisory mutex serializes all lease mutations.

New since 2026-10-23 (scawful: "any agent may reclaim when the recorded owner
process has exited"): the owner file records the PID of the process that does
the work and that process's start time. A lock is stale, and any agent may
reclaim it, when:
  - the recorded PID no longer exists, or
  - the PID exists but its start time differs from the recorded one (PID reuse), or
  - the lock directory has no owner file and is older than 120 s (a crashed acquire).
A lock with a live owner, or an owner file without a PID (legacy text), is
never reclaimed. Reclaim copies the old owner file to the archive directory
(/tmp/oos-heavy-lock-reclaimed by default) before removing the lock.

Build mode (scawful, 2026-10-26: "restrict the builds when i ask"): the file
~/.config/oos/build_mode (OOS_BUILD_MODE_FILE overrides it) holds `desk` or
`laptop`; a missing or unknown value means `laptop`.
  - laptop: one holder, today's rule.
  - desk: up to 3 holders at once, in /tmp/oos-heavy.lock, .lock.1 and .lock.2.
Switching to laptop drains: acquire refuses while any slot is held.

Commands:
  heavy_lock.py status [--lane heavy|mesen|yaze-build|all]
  heavy_lock.py mode [desk|laptop]
  heavy_lock.py acquire --owner NAME --purpose TEXT [--pid PID] [--wait SEC] [--poll SEC] [--lane heavy|mesen|yaze-build]
  heavy_lock.py release --token TOKEN [--lane heavy|mesen|yaze-build]
`acquire` prints the token. --pid defaults to the caller's parent process,
which is the shell or script that ran the command; pass the PID of the process
that does the heavy work (for example a Mesen window) when it lives longer.
Exit codes: 0 ok, 1 refused (wrong token, lock not held), 3 wait timed out.
"""
from __future__ import annotations

import argparse
import fcntl
from contextlib import contextmanager
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

DEFAULT_HEAVY_LOCK = Path("/tmp/oos-heavy.lock")
DEFAULT_HEAVY_ARCHIVE = Path("/tmp/oos-heavy-lock-reclaimed")
DEFAULT_MESEN_LOCK = Path("/tmp/oos-mesen-headless.lock")
DEFAULT_MESEN_ARCHIVE = Path("/tmp/oos-mesen-lock-reclaimed")
DEFAULT_YAZE_BUILD_LOCK = Path("/tmp/oos-yaze-build.lock")
DEFAULT_YAZE_BUILD_ARCHIVE = Path("/tmp/oos-yaze-build-lock-reclaimed")
DEFAULT_MODE_FILE = Path("~/.config/oos/build_mode").expanduser()

LOCK = Path(os.environ.get("OOS_HEAVY_LOCK", str(DEFAULT_HEAVY_LOCK)))
ARCHIVE = Path(os.environ.get("OOS_HEAVY_LOCK_ARCHIVE", str(DEFAULT_HEAVY_ARCHIVE)))
MESEN_LOCK = Path(os.environ.get("OOS_MESEN_LOCK", str(DEFAULT_MESEN_LOCK)))
MESEN_ARCHIVE = Path(os.environ.get("OOS_MESEN_LOCK_ARCHIVE", str(DEFAULT_MESEN_ARCHIVE)))
YAZE_BUILD_LOCK = Path(os.environ.get("OOS_YAZE_BUILD_LOCK", str(DEFAULT_YAZE_BUILD_LOCK)))
YAZE_BUILD_ARCHIVE = Path(os.environ.get("OOS_YAZE_BUILD_LOCK_ARCHIVE", str(DEFAULT_YAZE_BUILD_ARCHIVE)))
MODE_FILE = Path(os.environ.get("OOS_BUILD_MODE_FILE", str(DEFAULT_MODE_FILE))).expanduser()
SLOTS = {"laptop": 1, "desk": 3}  # holders allowed at once (heavy lane)
MESEN_SLOTS = {"laptop": 1, "desk": 2}  # holders allowed at once (mesen lane)
YAZE_BUILD_SLOTS = {"laptop": 1, "desk": 1}  # strictly 1 local Mac C++ Yaze build at a time
LANES = ("heavy", "mesen", "yaze-build")
ORPHAN_AGE = 120  # seconds a lock directory may exist without an owner file


class ProcessInspectionError(RuntimeError):
    """Process identity could not be determined safely."""


def _effective_mode_file() -> Path:
    if MODE_FILE == DEFAULT_MODE_FILE and "OOS_BUILD_MODE_FILE" in os.environ:
        return Path(os.environ["OOS_BUILD_MODE_FILE"]).expanduser()
    return MODE_FILE


def _lane_config(lane: str = "heavy") -> tuple[Path, Path, dict[str, int]]:
    if lane == "heavy":
        lock = (
            Path(os.environ["OOS_HEAVY_LOCK"])
            if LOCK == DEFAULT_HEAVY_LOCK and "OOS_HEAVY_LOCK" in os.environ
            else LOCK
        )
        archive = (
            Path(os.environ["OOS_HEAVY_LOCK_ARCHIVE"])
            if ARCHIVE == DEFAULT_HEAVY_ARCHIVE and "OOS_HEAVY_LOCK_ARCHIVE" in os.environ
            else ARCHIVE
        )
        return lock, archive, SLOTS
    if lane == "mesen":
        lock = (
            Path(os.environ["OOS_MESEN_LOCK"])
            if MESEN_LOCK == DEFAULT_MESEN_LOCK and "OOS_MESEN_LOCK" in os.environ
            else MESEN_LOCK
        )
        archive = (
            Path(os.environ["OOS_MESEN_LOCK_ARCHIVE"])
            if MESEN_ARCHIVE == DEFAULT_MESEN_ARCHIVE and "OOS_MESEN_LOCK_ARCHIVE" in os.environ
            else MESEN_ARCHIVE
        )
        return lock, archive, MESEN_SLOTS
    if lane == "yaze-build":
        lock = (
            Path(os.environ["OOS_YAZE_BUILD_LOCK"])
            if YAZE_BUILD_LOCK == DEFAULT_YAZE_BUILD_LOCK and "OOS_YAZE_BUILD_LOCK" in os.environ
            else YAZE_BUILD_LOCK
        )
        archive = (
            Path(os.environ["OOS_YAZE_BUILD_LOCK_ARCHIVE"])
            if YAZE_BUILD_ARCHIVE == DEFAULT_YAZE_BUILD_ARCHIVE and "OOS_YAZE_BUILD_LOCK_ARCHIVE" in os.environ
            else YAZE_BUILD_ARCHIVE
        )
        return lock, archive, YAZE_BUILD_SLOTS
    raise ValueError(f"lane must be one of {LANES}, got {lane!r}")


@contextmanager
def _critical_section(lane: str = "heavy"):
    # Never unlink this inode: all cooperating writers lock the same file.
    lock_path, _archive, _slots = _lane_config(lane)
    path = lock_path.with_name(lock_path.name + ".mutex")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def process_start(pid: int) -> str | None:
    """Start time as `ps -o lstart=` prints it (24 chars), or None if the PID is gone."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return None
    except PermissionError:
        pass  # exists, owned by another user
    try:
        out = subprocess.run(["/bin/ps", "-p", str(pid), "-o", "lstart="],
                             capture_output=True, text=True)
    except OSError as error:
        raise ProcessInspectionError(str(error)) from error
    start = " ".join(out.stdout.split())
    if out.returncode != 0 or not start:
        # The process can exit between the first probe and ps. Only a fresh
        # absence is conclusive; a live or uninspectable PID stays protected.
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return None
        except OSError:
            pass
        raise ProcessInspectionError(f"cannot inspect pid {pid}")
    return start


def mode() -> str:
    mode_file = _effective_mode_file()
    try:
        value = mode_file.read_text(encoding="utf-8").strip().lower()
    except OSError:
        return "laptop"
    return value if value in SLOTS else "laptop"


def set_mode(value: str) -> None:
    if value not in SLOTS:
        raise ValueError(f"mode must be one of {sorted(SLOTS)}")
    mode_file = _effective_mode_file()
    mode_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = mode_file.with_name(mode_file.name + ".tmp")
    tmp.write_text(value + "\n", encoding="utf-8")
    tmp.replace(mode_file)


def slot_paths(lane: str = "heavy") -> list[Path]:
    """Every slot for `lane`, whatever the mode, so a laptop switch still sees desk holders."""
    lock_path, _archive, lane_slots = _lane_config(lane)
    count = max(lane_slots.values())
    return [lock_path] + [lock_path.with_name(f"{lock_path.name}.{i}") for i in range(1, count)]


def _regular_file_flock_held(path: Path) -> bool:
    """Return True if an external process actively holds flock on a non-dir lock path."""
    handle = None
    for open_mode in ("r+b", "rb"):
        try:
            handle = path.open(open_mode)
            break
        except PermissionError:
            if open_mode == "rb":
                return True
        except (FileNotFoundError, IsADirectoryError):
            return False
    if handle is None:
        return False
    try:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        try:
            fcntl.flock(handle, fcntl.LOCK_UN)
        except OSError:
            pass
        return False
    finally:
        handle.close()


def read_owner(path: Path | None = None, lane: str = "heavy") -> dict | None:
    if path is None:
        path = _lane_config(lane)[0]
    try:
        text = (path / "owner").read_text(encoding="utf-8")
    except (FileNotFoundError, NotADirectoryError):
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {"legacy": text.strip()}
    return data if isinstance(data, dict) else {"legacy": text.strip()}


def recorded_start(owner: dict) -> str | None:
    if owner.get("pid_start"):
        return " ".join(str(owner["pid_start"]).split())
    ident = owner.get("process_identity")  # Codex lease format: lstart then command
    if isinstance(ident, str) and len(ident) >= 24:
        return " ".join(ident[:24].split())
    return None


def slot_status(path: Path) -> dict:
    """{'state': 'free'|'held'|'stale', 'reason': str, 'owner': dict|None} for one slot."""
    if not path.exists():
        return {"state": "free", "reason": "no lock", "owner": None}
    if not path.is_dir():
        if _regular_file_flock_held(path):
            return {"state": "held", "reason": "regular file lock held by external flock process",
                    "owner": None}
        return {"state": "stale", "reason": "stale regular file at lock path (expected directory)",
                "owner": None}
    owner = read_owner(path)
    if owner is None:
        try:
            age = time.time() - path.stat().st_mtime
        except FileNotFoundError:
            return {"state": "free", "reason": "no lock", "owner": None}
        if age > ORPHAN_AGE:
            return {"state": "stale", "reason": f"no owner file for {int(age)} s", "owner": None}
        return {"state": "held", "reason": "owner file not written yet", "owner": None}
    pid = owner.get("pid")
    if not isinstance(pid, int) or pid <= 0:
        return {"state": "held", "reason": "owner has no pid (legacy); not reclaimable", "owner": owner}
    try:
        start = process_start(pid)
    except ProcessInspectionError:
        return {"state": "held", "reason": f"pid {pid} identity unknown; not reclaimable", "owner": owner}
    if start is None:
        return {"state": "stale", "reason": f"pid {pid} has exited", "owner": owner}
    want = recorded_start(owner)
    if want and want != start:
        return {"state": "stale", "reason": f"pid {pid} was reused (started {start}, recorded {want})",
                "owner": owner}
    return {"state": "held", "reason": f"pid {pid} is running", "owner": owner}


def status(lane: str = "heavy") -> dict:
    """For a single lane: the first non-free slot (or free first slot), plus 'lane',
    'mode', 'capacity', and 'slots'. For `all`: {'mode': ..., 'lanes': {...}}."""
    if lane == "all":
        return {"mode": mode(), "lanes": {name: status(name) for name in LANES}}
    _lock_path, _archive, lane_slots = _lane_config(lane)
    current_mode = mode()
    slots = [dict(slot_status(path), path=str(path)) for path in slot_paths(lane)]
    first = next((s for s in slots if s["state"] != "free"), slots[0])
    return {"lane": lane, "state": first["state"], "reason": first["reason"], "owner": first["owner"],
            "mode": current_mode, "capacity": lane_slots[current_mode],
            "held": sum(s["state"] != "free" for s in slots), "slots": slots}


def _reclaim_if_stale(path: Path | None = None, lane: str = "heavy") -> dict | None:
    """Caller must hold the shared namespace mutex."""
    lock_path, archive_path, _lane_slots = _lane_config(lane)
    path = lock_path if path is None else path
    st = slot_status(path)
    if st["state"] != "stale":
        return None
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    receipt = f"{stamp}-{uuid.uuid4().hex}"
    archive_path.mkdir(parents=True, exist_ok=True)
    if not path.is_dir():
        if _regular_file_flock_held(path):
            return None
        with (archive_path / f"{receipt}-reason.txt").open("x") as out:
            out.write(st["reason"] + "\n")
        path.unlink(missing_ok=True)
        return st
    # Preserve receipts before removing the lease. Exclusive creation avoids loss.
    owner_text = (path / "owner").read_text() if (path / "owner").exists() else None
    if owner_text is not None:
        with (archive_path / f"{receipt}-owner.json").open("x") as out:
            out.write(owner_text)
    with (archive_path / f"{receipt}-reason.txt").open("x") as out:
        out.write(st["reason"] + "\n")
    shutil.rmtree(path)
    return st


def reclaim_if_stale(lane: str = "heavy") -> dict | None:
    """Remove confirmed stale leases under the shared namespace mutex; returns the first."""
    with _critical_section(lane) as locked:
        if not locked:
            return None
        found = [st for st in (_reclaim_if_stale(path, lane=lane) for path in slot_paths(lane)) if st]
        return found[0] if found else None


def acquire(owner: str, purpose: str, pid: int | None = None, wait: float = 0, poll: float = 60,
            log=None, lane: str = "heavy") -> str | None:
    """Take the lock on `lane` for `pid` (default: this process). Returns the token, or None
    if `wait` seconds pass first."""
    _lock_path, _archive, lane_slots = _lane_config(lane)
    pid = os.getpid() if pid is None else pid
    if type(pid) is not int or pid <= 0:
        return None
    deadline = time.monotonic() + wait
    while True:
        with _critical_section(lane) as locked:
            if locked:
                try:
                    start = process_start(pid)
                except ProcessInspectionError:
                    return None
                if start is None:
                    return None
                paths = slot_paths(lane)
                for path in paths:
                    st = _reclaim_if_stale(path, lane=lane) if path.exists() else None
                    if st is not None and log:
                        log(f"reclaimed stale lock: {st['reason']}")
                free = [path for path in paths if not path.exists()]
                if len(paths) - len(free) < lane_slots[mode()]:
                    slot = free[0]
                    slot.parent.mkdir(parents=True, exist_ok=True)
                    slot.mkdir()
                    token = str(uuid.uuid4())
                    data = {"owner": owner, "token": token,
                            "acquired_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                            "purpose": purpose, "pid": pid, "pid_start": start, "lane": lane}
                    try:
                        tmp = slot / "owner.tmp"
                        tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
                        tmp.replace(slot / "owner")
                    except Exception:
                        shutil.rmtree(slot)
                        raise
                    return token
        if time.monotonic() >= deadline:
            return None
        if log:
            log("lock busy")
        time.sleep(max(0.0, min(poll, deadline - time.monotonic())))


def release(token: str, lane: str = "heavy") -> bool:
    with _critical_section(lane) as locked:
        if not locked:
            return False
        for path in slot_paths(lane):
            owner = read_owner(path)
            if owner and owner.get("token") == token:
                shutil.rmtree(path)
                return True
        return False


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("status")
    s.add_argument("--lane", choices=(*LANES, "all"), default="heavy")
    m = sub.add_parser("mode")
    m.add_argument("value", nargs="?", choices=sorted(SLOTS))
    a = sub.add_parser("acquire")
    a.add_argument("--owner", required=True)
    a.add_argument("--purpose", required=True)
    a.add_argument("--pid", type=int)
    a.add_argument("--wait", type=float, default=0)
    a.add_argument("--poll", type=float, default=60)
    a.add_argument("--lane", choices=LANES, default="heavy")
    r = sub.add_parser("release")
    r.add_argument("--token", required=True)
    r.add_argument("--lane", choices=LANES, default="heavy")
    args = ap.parse_args(argv)
    if args.cmd == "status":
        print(json.dumps(status(lane=args.lane), indent=2))
        return 0
    if args.cmd == "mode":
        if args.value:
            set_mode(args.value)
        cur = mode()
        print(f"{cur} ({SLOTS[cur]} holder{'s' if SLOTS[cur] > 1 else ''})")
        return 0
    if args.cmd == "acquire":
        token = acquire(args.owner, args.purpose, os.getppid() if args.pid is None else args.pid,
                        args.wait, args.poll,
                        log=lambda m: print(m, file=sys.stderr, flush=True), lane=args.lane)
        if token is None:
            print(f"{args.lane} lock not free before --wait ran out", file=sys.stderr)
            return 3
        print(token)
        return 0
    if release(args.token, lane=args.lane):
        return 0
    print("refused: token does not match the current owner", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
