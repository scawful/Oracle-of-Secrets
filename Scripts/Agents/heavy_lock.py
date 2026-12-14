#!/usr/bin/env python3
"""Shared heavy lock for native emulator runs, C++ builds and large test batches.

One heavy job at a time on this machine (scawful, 2026-09-26). The lock is the
directory /tmp/oos-heavy.lock (OOS_HEAVY_LOCK overrides it) with a JSON file
`owner` inside. A stable advisory mutex serializes all lease mutations.

New since 2026-10-23 (scawful: "any agent may reclaim when the recorded owner
process has exited"): the owner file records the PID of the process that does
the work and that process's start time (and, for `run`, the child process's
`child_pid` and `child_pid_start`). A lock is stale, and any agent may
reclaim it, when:
  - the recorded PID (and any recorded `child_pid`) no longer exists, or
  - a recorded PID exists but its start time differs from the recorded one (PID reuse), or
  - the lock directory has no owner file and is older than 120 s (a crashed acquire).
A lock with a live owner (or live `run` child), or an owner file without a PID
(legacy text), is never reclaimed. Reclaim copies the old owner file to the
archive directory (/tmp/oos-heavy-lock-reclaimed by default) before removing
the lock.

Build mode (scawful, 2026-10-26: "restrict the builds when i ask"): the file
~/.config/oos/build_mode (OOS_BUILD_MODE_FILE overrides it) holds `desk` or
`laptop`; a missing or unknown value means `laptop`.
  - laptop: one holder, today's rule.
  - desk: up to 3 holders at once, in /tmp/oos-heavy.lock, .lock.1 and .lock.2.
Switching to laptop drains: acquire refuses while any slot is held.

Waiting line (2026-11-30, after agents negotiated the Mesen lane by message):
every acquire writes a ticket to <lock>.queue/ (owner, session, purpose,
enqueue time, the waiting PID and its start time) and takes a slot only when
its ticket is first among the live tickets, so waiters get the lock in arrival
order. A wait=0 caller behind a live ticket is refused. A ticket whose PID has
exited is archived and dropped. `queue --lane mesen` prints the holders and
the line.

Run cap: a mesen-lane run may hold the lock for at most MESEN_RUN_CAP (900 s)
unless its wrapper asks for longer with an explicit --max-run, which is
logged. The wrapper that took the lock enforces the cap on its own run
(native_session.py run, scene.py); the owner file records `expires_at`, and
`queue` marks a holder past it as overdue. Nothing here signals another
process.

Commands:
  heavy_lock.py status [--lane heavy|mesen|yaze-build|lakesnes|all]
  heavy_lock.py queue [--lane mesen|lakesnes|heavy|yaze-build] [--json]
  heavy_lock.py mode [desk|laptop]
  heavy_lock.py run --owner NAME --purpose TEXT [--wait SEC] [--poll SEC] [--lane heavy|mesen|yaze-build|lakesnes] [--max-run SEC] -- <cmd...>
  heavy_lock.py acquire --owner NAME --purpose TEXT [--pid PID] [--wait SEC] [--poll SEC] [--lane heavy|mesen|yaze-build|lakesnes]
  heavy_lock.py release --token TOKEN [--lane heavy|mesen|yaze-build|lakesnes]
Prefer `run` from shells or one-shot tool calls: it binds the lock to its own
PID for the lifetime of `<cmd...>`, records `child_pid`/`child_pid_start` in
the owner file (so if the wrapper is SIGKILLed on macOS, where there is no
PDEATHSIG, the slot stays held until the child exits), forwards termination
signals to the child process group, and releases the lock on exit or signal.
`acquire` prints the token. --pid defaults to the caller's parent process,
which is the shell or script that ran the command; pass an explicit --pid when
invoking `acquire` from a subshell (such as `$(...)`) or a short-lived shell
that exits before the work finishes.
Exit codes: 0 ok, 1 refused (wrong token, lock not held), 2 bad usage, 3 wait
timed out, 4 disk circuit breaker (<40 GiB free; bypass with OOS_HEAVY_SKIP_DISK_CHECK=1).
For `run`, returns the child's exit code (128+sig on signal, 126/127 on exec failure).
"""
from __future__ import annotations

import argparse
import fcntl
from contextlib import contextmanager
import datetime as dt
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

DEFAULT_HEAVY_LOCK = Path("/tmp/oos-heavy.lock")
DEFAULT_HEAVY_ARCHIVE = Path("/tmp/oos-heavy-lock-reclaimed")
DEFAULT_MESEN_LOCK = Path("/tmp/oos-mesen-headless.lock")
DEFAULT_MESEN_ARCHIVE = Path("/tmp/oos-mesen-lock-reclaimed")
DEFAULT_YAZE_BUILD_LOCK = Path("/tmp/oos-yaze-build.lock")
DEFAULT_YAZE_BUILD_ARCHIVE = Path("/tmp/oos-yaze-build-lock-reclaimed")
DEFAULT_LAKESNES_LOCK = Path("/tmp/oos-lakesnes.lock")
DEFAULT_LAKESNES_ARCHIVE = Path("/tmp/oos-lakesnes-lock-reclaimed")
DEFAULT_MODE_FILE = Path("~/.config/oos/build_mode").expanduser()

LOCK = Path(os.environ.get("OOS_HEAVY_LOCK", str(DEFAULT_HEAVY_LOCK)))
ARCHIVE = Path(os.environ.get("OOS_HEAVY_LOCK_ARCHIVE", str(DEFAULT_HEAVY_ARCHIVE)))
MESEN_LOCK = Path(os.environ.get("OOS_MESEN_LOCK", str(DEFAULT_MESEN_LOCK)))
MESEN_ARCHIVE = Path(os.environ.get("OOS_MESEN_LOCK_ARCHIVE", str(DEFAULT_MESEN_ARCHIVE)))
YAZE_BUILD_LOCK = Path(os.environ.get("OOS_YAZE_BUILD_LOCK", str(DEFAULT_YAZE_BUILD_LOCK)))
YAZE_BUILD_ARCHIVE = Path(os.environ.get("OOS_YAZE_BUILD_LOCK_ARCHIVE", str(DEFAULT_YAZE_BUILD_ARCHIVE)))
LAKESNES_LOCK = Path(os.environ.get("OOS_LAKESNES_LOCK", str(DEFAULT_LAKESNES_LOCK)))
LAKESNES_ARCHIVE = Path(os.environ.get("OOS_LAKESNES_LOCK_ARCHIVE", str(DEFAULT_LAKESNES_ARCHIVE)))
MODE_FILE = Path(os.environ.get("OOS_BUILD_MODE_FILE", str(DEFAULT_MODE_FILE))).expanduser()
SLOTS = {"laptop": 1, "desk": 3}  # holders allowed at once (heavy lane)
MESEN_SLOTS = {"laptop": 1, "desk": 2}  # holders allowed at once (mesen lane)
YAZE_BUILD_SLOTS = {"laptop": 1, "desk": 1}  # strictly 1 local Mac C++ Yaze build at a time
LAKESNES_SLOTS = {"laptop": 6, "desk": 6}  # holders allowed at once (lakesnes lane; 1 core/run, headless)
LANES = ("heavy", "mesen", "yaze-build", "lakesnes")
ORPHAN_AGE = 120  # seconds a lock directory may exist without an owner file
MESEN_RUN_CAP = 900  # seconds a mesen-lane run may hold the lock without --max-run
QUEUE_POLL = 2.0  # seconds between checks while waiting in line
CANCEL_SIGNALS = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)
TERM_WAIT = 5.0  # seconds to wait for a child process group after SIGTERM before SIGKILL
DEFAULT_MIN_FREE_GIB = 40.0  # fail fast before heavy builds/copies fill the SSD
DEFAULT_DISK_PATH = Path("/System/Volumes/Data")
SKIP_DISK_CHECK_ENV = "OOS_HEAVY_SKIP_DISK_CHECK"
MIN_FREE_GIB_ENV = "OOS_HEAVY_MIN_FREE_GIB"
DISK_PATH_ENV = "OOS_HEAVY_DISK_PATH"
DISK_EXIT_CODE = 4


class ProcessInspectionError(RuntimeError):
    """Process identity could not be determined safely."""


class InsufficientDiskSpaceError(RuntimeError):
    """Internal disk free space is below the heavy-lock safety floor."""


def _disk_check_skipped() -> bool:
    return os.environ.get(SKIP_DISK_CHECK_ENV, "").strip().lower() in ("1", "true", "yes")


def _min_free_gib() -> float:
    raw = os.environ.get(MIN_FREE_GIB_ENV, "").strip()
    if not raw:
        return DEFAULT_MIN_FREE_GIB
    try:
        return max(0.0, float(raw))
    except ValueError:
        return DEFAULT_MIN_FREE_GIB


def _disk_check_path() -> Path:
    raw = os.environ.get(DISK_PATH_ENV, "").strip()
    if raw:
        return Path(raw)
    return DEFAULT_DISK_PATH if DEFAULT_DISK_PATH.exists() else Path("/")


def free_space_gib(path: Path | None = None) -> float:
    """Return available GiB on `path` (default: macOS Data volume or `/`)."""
    target = _disk_check_path() if path is None else path
    return shutil.disk_usage(target).free / (1024 ** 3)


def check_disk_space(lane: str = "heavy", min_free_gib: float | None = None,
                     path: Path | None = None) -> float | None:
    """Fail fast when free space is below the safety floor (default 40 GiB).

    Returns measured free GiB, or None when bypassed via OOS_HEAVY_SKIP_DISK_CHECK=1.
    """
    if _disk_check_skipped():
        return None
    floor = _min_free_gib() if min_free_gib is None else float(min_free_gib)
    target = _disk_check_path() if path is None else path
    avail = free_space_gib(target)
    if avail < floor:
        raise InsufficientDiskSpaceError(
            f"disk circuit breaker ({lane} lane): only {avail:.1f} GiB free on {target} "
            f"(minimum {floor:g} GiB required). Reclaim disposable storage first: "
            f"`python3 Scripts/Agents/daily_storage_guard.py --dry-run` or "
            f"`~/src/scripts/agent-storage-reaper apply --merged` "
            f"(set {SKIP_DISK_CHECK_ENV}=1 to bypass in tests)."
        )
    return avail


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
    if lane == "lakesnes":
        lock = (
            Path(os.environ["OOS_LAKESNES_LOCK"])
            if LAKESNES_LOCK == DEFAULT_LAKESNES_LOCK and "OOS_LAKESNES_LOCK" in os.environ
            else LAKESNES_LOCK
        )
        archive = (
            Path(os.environ["OOS_LAKESNES_LOCK_ARCHIVE"])
            if LAKESNES_ARCHIVE == DEFAULT_LAKESNES_ARCHIVE and "OOS_LAKESNES_LOCK_ARCHIVE" in os.environ
            else LAKESNES_ARCHIVE
        )
        return lock, archive, LAKESNES_SLOTS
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


def recorded_child_start(owner: dict) -> str | None:
    if owner.get("child_pid_start"):
        return " ".join(str(owner["child_pid_start"]).split())
    return None


def _pid_liveness(pid: int, want: str | None, label: str = "pid") -> tuple[str, str]:
    """Return ('held'|'stale', reason) for one recorded PID and optional start time."""
    try:
        start = process_start(pid)
    except ProcessInspectionError:
        return "held", f"{label} {pid} identity unknown; not reclaimable"
    if start is None:
        return "stale", f"{label} {pid} has exited"
    if want and want != start:
        return "stale", f"{label} {pid} was reused (started {start}, recorded {want})"
    return "held", f"{label} {pid} is running"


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
    if type(pid) is not int or pid <= 0:
        return {"state": "held", "reason": "owner has no pid (legacy); not reclaimable", "owner": owner}
    state, reason = _pid_liveness(pid, recorded_start(owner))
    if state == "held":
        return {"state": "held", "reason": reason, "owner": owner}
    child_pid = owner.get("child_pid")
    if type(child_pid) is int and child_pid > 0 and child_pid != pid:
        child_state, child_reason = _pid_liveness(
            child_pid, recorded_child_start(owner), label="child pid"
        )
        if child_state == "held":
            return {"state": "held", "reason": f"{child_reason} ({reason})", "owner": owner}
        return {"state": "stale", "reason": f"{reason}; {child_reason}", "owner": owner}
    return {"state": "stale", "reason": reason, "owner": owner}


def active_slot_pids(path: Path) -> set[int]:
    """Return live (non-reused, or uninspectable) owner PIDs holding `path`."""
    if not path.is_dir():
        return set()
    owner = read_owner(path)
    if not isinstance(owner, dict):
        return set()
    live: set[int] = set()
    pid = owner.get("pid")
    if type(pid) is int and pid > 0:
        if _pid_liveness(pid, recorded_start(owner))[0] == "held":
            live.add(pid)
    child_pid = owner.get("child_pid")
    if type(child_pid) is int and child_pid > 0 and child_pid != pid:
        if _pid_liveness(child_pid, recorded_child_start(owner), label="child pid")[0] == "held":
            live.add(child_pid)
    return live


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


def run_cap(lane: str, deadline: float, max_run: float | None = None) -> tuple[float, str | None]:
    """The deadline a wrapper must enforce on its run, and a log note when it differs.
    Only the mesen lane is capped: MESEN_RUN_CAP, or `max_run` when the caller passed one."""
    if lane != "mesen":
        return deadline, None
    cap = float(max_run) if max_run and max_run > 0 else float(MESEN_RUN_CAP)
    note = (f"run cap raised to {cap:g}s by --max-run (default {MESEN_RUN_CAP}s)"
            if cap > MESEN_RUN_CAP else None)
    if deadline <= 0 or deadline > cap:
        asked = "none" if deadline <= 0 else f"{deadline:g}s"
        capped = f"deadline {asked} capped to {cap:g}s (mesen run cap; pass --max-run SEC for longer)"
        note = f"{note}; {capped}" if note else capped
        return cap, note
    return deadline, note


def queue_dir(lane: str = "heavy") -> Path:
    lock_path = _lane_config(lane)[0]
    return lock_path.with_name(lock_path.name + ".queue")


def _read_ticket(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _ticket_live(data: dict | None) -> bool:
    if not data:
        return False
    pid = data.get("pid")
    if type(pid) is not int or pid <= 0:
        return False
    try:
        start = process_start(pid)
    except ProcessInspectionError:
        return True  # cannot tell; keep its place
    return start is not None and start == data.get("pid_start")


def tickets(lane: str = "heavy", prune: bool = False) -> list[dict]:
    """Live tickets in arrival order, each with its `ticket` file name. With `prune`
    (caller holds the lane mutex), dead tickets are archived and removed."""
    qdir = queue_dir(lane)
    out = []
    for path in sorted(qdir.glob("*.json")) if qdir.is_dir() else []:
        data = _read_ticket(path)
        if _ticket_live(data):
            out.append(dict(data, ticket=path.name))
            continue
        if not prune:
            continue
        if data is None:
            # Another waiter may have taken or archived this ticket after the glob.
            try:
                orphan = time.time() - path.stat().st_mtime > ORPHAN_AGE
            except FileNotFoundError:
                continue
            if not orphan:
                continue
        archive = _lane_config(lane)[1]
        archive.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        try:
            shutil.move(str(path), str(archive / f"{stamp}-dead-ticket-{path.name}"))
        except OSError:
            pass
    return out


def _enqueue(owner: str, purpose: str, session: str | None, lane: str) -> Path:
    qdir = queue_dir(lane)
    qdir.mkdir(parents=True, exist_ok=True)
    data = {"owner": owner, "session": session, "purpose": purpose, "lane": lane,
            "enqueued_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "pid": os.getpid(), "pid_start": process_start(os.getpid())}
    path = qdir / f"{time.time_ns():020d}-{uuid.uuid4().hex[:8]}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def acquire(owner: str, purpose: str, pid: int | None = None, wait: float = 0, poll: float = 60,
            log=None, lane: str = "heavy", session: str | None = None,
            max_run: float | None = None) -> str | None:
    """Take the lock on `lane` for `pid` (default: this process), in ticket order.
    Returns the token, or None if `wait` seconds pass first. `max_run` (seconds) is
    recorded in the owner file as `expires_at`; the caller enforces it."""
    _lock_path, _archive, lane_slots = _lane_config(lane)
    pid = os.getpid() if pid is None else pid
    if type(pid) is not int or pid <= 0:
        return None
    check_disk_space(lane=lane)
    deadline = time.monotonic() + wait
    ticket: Path | None = None
    position = None
    try:
        try:
            ticket = _enqueue(owner, purpose, session, lane)
        except ProcessInspectionError:
            return None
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
                    line = tickets(lane, prune=True)
                    names = [t["ticket"] for t in line]
                    if ticket.name not in names:  # dropped as uninspectable: rejoin at the back
                        ticket.unlink(missing_ok=True)
                        try:
                            ticket = _enqueue(owner, purpose, session, lane)
                        except ProcessInspectionError:
                            return None
                        line = tickets(lane)
                        names = [t["ticket"] for t in line]
                    mine = names.index(ticket.name) if ticket.name in names else len(names)
                    free = [path for path in paths if not path.exists()]
                    open_slots = lane_slots[mode()] - (len(paths) - len(free))
                    if mine < open_slots and free:
                        slot = free[0]
                        slot.parent.mkdir(parents=True, exist_ok=True)
                        slot.mkdir()
                        token = str(uuid.uuid4())
                        now = dt.datetime.now(dt.timezone.utc)
                        data = {"owner": owner, "token": token,
                                "acquired_at": now.isoformat(timespec="seconds"),
                                "purpose": purpose, "pid": pid, "pid_start": start, "lane": lane}
                        if session:
                            data["session"] = session
                        if max_run and max_run > 0:
                            data["max_run"] = max_run
                            data["expires_at"] = (now + dt.timedelta(seconds=max_run)).isoformat(
                                timespec="seconds")
                        try:
                            tmp = slot / "owner.tmp"
                            tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
                            tmp.replace(slot / "owner")
                            if ticket is not None:
                                ticket.unlink(missing_ok=True)
                                ticket = None
                        except BaseException:
                            shutil.rmtree(slot, ignore_errors=True)
                            raise
                        return token
                    if log and mine != position:
                        if position is None:
                            log("lock busy")
                        log(f"queue: position {mine + 1} of {len(names)} ({mine} ahead; "
                            f"heavy_lock.py queue --lane {lane})")
                    position = mine
            if time.monotonic() >= deadline:
                return None
            time.sleep(max(0.0, min(poll, QUEUE_POLL, deadline - time.monotonic())))
    finally:
        if ticket is not None:
            ticket.unlink(missing_ok=True)


def queue_status(lane: str = "mesen") -> dict:
    """Holders (with time held and overdue flag) and the waiting line, in order."""
    now = dt.datetime.now(dt.timezone.utc)
    holders = []
    for slot in status(lane)["slots"]:
        if slot["state"] == "free":
            continue
        owner = slot.get("owner") or {}
        row = {"path": slot["path"], "state": slot["state"], "reason": slot["reason"],
               "owner": owner.get("owner") or owner.get("legacy"), "purpose": owner.get("purpose"),
               "session": owner.get("session"), "acquired_at": owner.get("acquired_at"),
               "expires_at": owner.get("expires_at")}
        try:
            row["held_s"] = int((now - dt.datetime.fromisoformat(owner["acquired_at"])).total_seconds())
        except (KeyError, TypeError, ValueError):
            row["held_s"] = None
        try:
            row["overdue"] = now > dt.datetime.fromisoformat(owner["expires_at"])
        except (KeyError, TypeError, ValueError):
            row["overdue"] = False
        holders.append(row)
    line = [{k: t.get(k) for k in ("owner", "session", "purpose", "enqueued_at", "pid", "ticket")}
            for t in tickets(lane)]
    return {"lane": lane, "mode": mode(), "capacity": _lane_config(lane)[2][mode()],
            "run_cap_s": MESEN_RUN_CAP if lane == "mesen" else None,
            "holders": holders, "queue": line}


def format_queue(q: dict) -> str:
    out = [f"{q['lane']} lane ({q['mode']}, {q['capacity']} slot{'s' if q['capacity'] > 1 else ''}"
           + (f", run cap {q['run_cap_s']}s" if q.get("run_cap_s") else "") + ")"]
    if not q["holders"]:
        out.append("  holder: none")
    for h in q["holders"]:
        held = f"{h['held_s']}s" if h.get("held_s") is not None else "?"
        flag = " OVERDUE" if h.get("overdue") else ""
        stale = f" [{h['state']}: {h['reason']}]" if h["state"] != "held" else ""
        out.append(f"  holder: {h.get('owner')} - {h.get('purpose')} (held {held}"
                   + (f", expires {h['expires_at']}" if h.get("expires_at") else "") + f"){flag}{stale}")
    if not q["queue"]:
        out.append("  line: empty")
    for i, t in enumerate(q["queue"], 1):
        out.append(f"  {i}. {t.get('owner')} - {t.get('purpose')} (since {t.get('enqueued_at')}, pid {t.get('pid')})")
    return "\n".join(out)


def release(token: str, lane: str = "heavy", retry: float = 10.0) -> bool:
    """Remove the lease holding `token`. Waiters take the lane mutex briefly to check
    their place in line, so a busy mutex is retried for up to `retry` seconds."""
    end = time.monotonic() + retry
    while True:
        with _critical_section(lane) as locked:
            if locked:
                for path in slot_paths(lane):
                    owner = read_owner(path)
                    if owner and owner.get("token") == token:
                        shutil.rmtree(path)
                        return True
                return False
        if time.monotonic() >= end:
            return False
        time.sleep(0.02)


class _RunSignal(BaseException):
    """Internal control-flow exception raised when `run` receives a cancel signal."""
    def __init__(self, signum: int):
        super().__init__(signum)
        self.signum = signum


def _stop_child_group(child: subprocess.Popen, signum: int = signal.SIGTERM,
                      term_wait: float = TERM_WAIT) -> None:
    """Terminate `child` (and its process group when started in a new session) and reap it."""
    if child.poll() is not None:
        return
    try:
        os.killpg(child.pid, signum)
    except OSError:
        try:
            child.send_signal(signum)
        except OSError:
            pass
    try:
        child.wait(timeout=term_wait)
        return
    except subprocess.TimeoutExpired:
        pass
    if signum != signal.SIGTERM:
        try:
            os.killpg(child.pid, signal.SIGTERM)
        except OSError:
            try:
                child.terminate()
            except OSError:
                pass
        try:
            child.wait(timeout=term_wait)
            return
        except subprocess.TimeoutExpired:
            pass
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except OSError:
        try:
            child.kill()
        except OSError:
            pass
    child.wait()


def _attach_child_owner(token: str, child_pid: int, child_start: str | None = None,
                        lane: str = "heavy", retry: float = 10.0) -> bool:
    """Record `child_pid` (and optional `child_start`) in the owner file matching `token`.

    Called by `run_locked` right after spawning the child so a SIGKILLed wrapper
    still leaves the slot held for as long as the child process lives.
    """
    end = time.monotonic() + retry
    while True:
        with _critical_section(lane) as locked:
            if locked:
                for path in slot_paths(lane):
                    owner = read_owner(path)
                    if owner and owner.get("token") == token:
                        updated = dict(owner, child_pid=child_pid)
                        if child_start:
                            updated["child_pid_start"] = child_start
                        tmp = path / "owner.tmp"
                        try:
                            tmp.write_text(json.dumps(updated, indent=2) + "\n", encoding="utf-8")
                            tmp.replace(path / "owner")
                        except OSError:
                            tmp.unlink(missing_ok=True)
                            return False
                        except BaseException:
                            tmp.unlink(missing_ok=True)
                            raise
                        return True
                return False
        if time.monotonic() >= end:
            return False
        time.sleep(0.02)


def _record_run_child(token: str, child: subprocess.Popen, lane: str = "heavy") -> bool:
    """Attach a live `run_locked` child's PID and start time to the slot's owner file.

    Writes `child_pid` first (without spawning `/bin/ps`) to narrow the window where
    an immediate wrapper SIGKILL after `Popen` could leave the slot unprotected, then
    records `child_pid_start` in a second write for PID-reuse checks.

    Returns True when `child_pid` (and `child_pid_start` when inspectable) is recorded
    or the child has already exited and no longer needs orphan protection. Returns
    False when recording fails while the child is still running.
    """
    if child.poll() is not None:
        return True
    if not _attach_child_owner(token, child.pid, None, lane=lane):
        return child.poll() is not None
    if child.poll() is not None:
        return True
    try:
        child_start = process_start(child.pid)
    except ProcessInspectionError:
        return True  # child_pid is already recorded; keep slot protected
    if child_start is None or child.poll() is not None:
        return True
    if not _attach_child_owner(token, child.pid, child_start, lane=lane):
        return child.poll() is not None
    return True


def run_locked(command: list[str], owner: str, purpose: str, wait: float = 0, poll: float = 60,
               log=None, lane: str = "heavy", session: str | None = None,
               max_run: float | None = None, term_wait: float = TERM_WAIT) -> int:
    """Acquire `lane` for this process, run `command` to completion, and release on exit or signal.

    The child runs in its own session (`start_new_session=True`) so SIGTERM/SIGINT/SIGHUP
    are forwarded to its entire process group (`_stop_child_group`). Immediately after
    launch, `child_pid` and `child_pid_start` are recorded in the slot's owner file: on
    macOS (no PDEATHSIG), if the wrapper itself is SIGKILLed while the child still runs,
    `slot_status` keeps the lock held until the child exits (or its PID is reused) rather
    than letting another caller reclaim the slot mid-build.

    Returns the child's exit code (128 + signum if killed or interrupted by a signal,
    126/127 if the command cannot be executed, 2 if `command` is empty, 3 if wait times out).
    """
    cmd = list(command)
    if not cmd:
        if log:
            log("run: give the command after --")
        return 2
    if lane == "mesen":
        max_run, cap_note = run_cap("mesen", 0, max_run)
        if cap_note and log:
            log(cap_note)

    on_main = threading.current_thread() is threading.main_thread()
    saved_handlers: dict[int, object] = {}
    deferring = False
    pending_signal: int | None = None

    def _handle_signal(signum, _frame):
        nonlocal pending_signal
        if deferring:
            if pending_signal is None:
                pending_signal = signum
            return
        raise _RunSignal(signum)

    if on_main:
        for sig in CANCEL_SIGNALS:
            saved_handlers[sig] = signal.signal(sig, _handle_signal)

    token: str | None = None
    child: subprocess.Popen | None = None
    exit_code: int | None = None
    lock_lost = False
    try:
        try:
            token = acquire(owner, purpose, pid=os.getpid(), wait=wait, poll=poll,
                            log=log, lane=lane, session=session, max_run=max_run)
        except InsufficientDiskSpaceError as exc:
            if log:
                log(str(exc))
            exit_code = DISK_EXIT_CODE
        except _RunSignal as exc:
            exit_code = 128 + exc.signum
        else:
            if token is None:
                if log:
                    log(f"{lane} lock not free before --wait ran out")
                exit_code = 3
            else:
                child_env = dict(os.environ,
                                 OOS_HEAVY_LOCK_LANE=lane,
                                 OOS_HEAVY_LOCK_OWNER_PID=str(os.getpid()))
                try:
                    deferring = True
                    try:
                        child = subprocess.Popen(cmd, env=child_env, start_new_session=True)
                    finally:
                        deferring = False
                    if pending_signal is not None:
                        raise _RunSignal(pending_signal)
                    if not _record_run_child(token, child, lane=lane) and log:
                        log(
                            f"warning: {lane} lock failed to record child pid {child.pid}; "
                            "slot may be reclaimed if wrapper is SIGKILLed"
                        )
                    rc = child.wait()
                    exit_code = 128 - rc if rc < 0 else rc
                except FileNotFoundError as exc:
                    if log:
                        log(f"run: command not found: {cmd[0]} ({exc})")
                    exit_code = 127
                except (PermissionError, IsADirectoryError) as exc:
                    if log:
                        log(f"run: permission denied: {cmd[0]} ({exc})")
                    exit_code = 126
                except _RunSignal as exc:
                    deferring = True
                    if child is not None:
                        _stop_child_group(child, exc.signum, term_wait=term_wait)
                    exit_code = 128 + exc.signum
    finally:
        deferring = True
        if child is not None and child.poll() is None:
            _stop_child_group(child, signal.SIGTERM, term_wait=term_wait)
        if token is not None:
            try:
                released = release(token, lane=lane)
            except OSError as exc:
                lock_lost = True
                if log:
                    log(f"warning: {lane} lock release failed: {exc}")
            else:
                if not released:
                    lock_lost = True
                    if log:
                        log(f"warning: {lane} lock lost before release (token no longer matches owner)")
        if on_main:
            for sig, handler in saved_handlers.items():
                signal.signal(sig, handler)
    if lock_lost and exit_code == 0:
        return 1
    return 1 if exit_code is None else exit_code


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
    a.add_argument("--max-run", type=float, help="seconds; recorded as expires_at (mesen cap applies)")
    r = sub.add_parser("release")
    r.add_argument("--token", required=True)
    r.add_argument("--lane", choices=LANES, default="heavy")
    q = sub.add_parser("queue", help="holders and the waiting line")
    q.add_argument("--lane", choices=LANES, default="mesen")
    q.add_argument("--json", action="store_true")
    run_p = sub.add_parser("run", help="hold the lock for the lifetime of a command")
    run_p.add_argument("--owner", required=True)
    run_p.add_argument("--purpose", required=True)
    run_p.add_argument("--wait", type=float, default=0)
    run_p.add_argument("--poll", type=float, default=60)
    run_p.add_argument("--lane", choices=LANES, default="heavy")
    run_p.add_argument("--max-run", type=float, help="seconds; recorded as expires_at (mesen cap applies)")
    run_p.add_argument("--session", help="optional session identifier recorded in owner metadata")
    run_p.add_argument("command", nargs=argparse.REMAINDER, help="command to run after --")
    args = ap.parse_args(argv)
    if args.cmd == "queue":
        result = queue_status(args.lane)
        print(json.dumps(result, indent=2) if args.json else format_queue(result))
        return 0
    if args.cmd == "status":
        print(json.dumps(status(lane=args.lane), indent=2))
        return 0
    if args.cmd == "mode":
        if args.value:
            set_mode(args.value)
        cur = mode()
        print(f"{cur} ({SLOTS[cur]} holder{'s' if SLOTS[cur] > 1 else ''})")
        return 0
    if args.cmd == "run":
        command = args.command[1:] if args.command[:1] == ["--"] else list(args.command)
        return run_locked(command, args.owner, args.purpose, wait=args.wait, poll=args.poll,
                          log=lambda m: print(m, file=sys.stderr, flush=True), lane=args.lane,
                          session=args.session, max_run=args.max_run)
    if args.cmd == "acquire":
        max_run = args.max_run
        if args.lane == "mesen":
            max_run, _note = run_cap("mesen", 0, args.max_run)
        try:
            token = acquire(args.owner, args.purpose, os.getppid() if args.pid is None else args.pid,
                            args.wait, args.poll,
                            log=lambda m: print(m, file=sys.stderr, flush=True), lane=args.lane,
                            max_run=max_run)
        except InsufficientDiskSpaceError as exc:
            print(str(exc), file=sys.stderr)
            return DISK_EXIT_CODE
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
