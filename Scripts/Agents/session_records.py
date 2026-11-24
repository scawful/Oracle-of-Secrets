#!/usr/bin/env python3
"""One record per native session, Probes registration and leftover cleanup.

Used by Scripts/Agents/native_session.py. Each session writes one JSON file

    ~/.context/projects/oracle-of-secrets/scratchpad/native_sessions/<session id>.json
    (OOS_NATIVE_SESSIONS_DIR overrides)

with owner, purpose, lane, host, state, run folder, each owned Mesen (pid,
socket, binary, pinned runtime id) and the teardown result. The session ID
<owner>_<purpose>_<yyyymmdd-hhmmss>-<4 hex> is the same string in the socket
name, the profile folder, the Probes page and the receipt.

Each Mesen a session registers is also registered with the Probes page
(tools/oos_client/agent_spectator.py in mesen2-oos) and unregistered at
teardown. OOS_NATIVE_SPECTATE=0 turns that off. Failures there never fail a run.

States: waiting (for the lane lock), running, done, failed, interrupted,
cleanup-failed. `orphaned` is shown, never written, for a waiting/running
record whose session process has exited.
"""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import re
import socket as socketlib
import subprocess
import sys
import uuid

ACTIVE_STATES = ("waiting", "running")
SPECTATOR_CANDIDATES = (
    Path.home() / "src/hobby/mesen2-oos/tools/oos_client/agent_spectator.py",
    Path.home() / "src/hobby/mesen2-oos-worktrees/claude-probe-viewer-20261123/tools/oos_client/agent_spectator.py",
)
TRIM_NAMES = ("MesenNesDB.txt",)
TRIM_SUFFIXES = (".dylib", ".so", ".dll")
PROTECTED_INSTANCE = "oos-rc-play"


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def records_dir() -> Path:
    return Path(os.environ.get("OOS_NATIVE_SESSIONS_DIR")
                or Path.home() / ".context/projects/oracle-of-secrets/scratchpad/native_sessions").expanduser()


def slug(text: str, limit: int) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()[:limit].strip("-")


def new_session_id(owner: str, purpose: str, now: dt.datetime | None = None) -> str:
    stamp = (now or dt.datetime.now()).strftime("%Y%m%d-%H%M%S")
    # [A-Za-z0-9_-] only and at most 58 characters, so "<id>-<n>" fits the Probes page's
    # 64-character id rule and the socket path stays far below the 104-byte limit.
    return f"{slug(owner, 18) or 'agent'}_{slug(purpose, 18) or 'run'}_{stamp}-{uuid.uuid4().hex[:4]}"


def record_path(session_id: str) -> Path:
    return records_dir() / f"{session_id}.json"


def update(session_id: str, mutate) -> dict | None:
    """Read-modify-write one record under an exclusive lock. `mutate(record)`
    edits the dict in place. Never raises: a record is a view, not a gate."""
    try:
        path = record_path(session_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path.with_suffix(".lock"), "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                record = json.loads(path.read_text()) if path.exists() else {"id": session_id}
            except ValueError:
                record = {"id": session_id}
            mutate(record)
            record["updated_at"] = _now()
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(record, indent=2) + "\n")
            os.replace(tmp, path)
        return record
    except OSError as error:
        print(f"session record {session_id}: {error}", file=sys.stderr)
        return None


def start(session_id: str, *, owner: str, purpose: str, lane: str, run_dir: Path,
          deadline: float, pid: int) -> None:
    def fill(r):
        r.update({"owner": owner, "purpose": purpose, "lane": lane, "host": socketlib.gethostname(),
                  "pid": pid, "run_dir": str(Path(run_dir).resolve()),
                  "log": str(Path(run_dir).resolve() / "session.log"), "deadline_s": deadline,
                  "started_at": _now(), "state": "waiting", "mesens": []})
    update(session_id, fill)


def set_state(session_id: str, state: str, **extra) -> None:
    def fill(r):
        r["state"] = state
        r.update(extra)
        if state not in ACTIVE_STATES:
            r.setdefault("ended_at", _now())
    update(session_id, fill)


def binary_of(pid: int) -> str:
    try:
        return subprocess.run(["/bin/ps", "-p", str(pid), "-o", "comm="], capture_output=True,
                              text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def runtime_of(binary: str) -> str:
    """Pinned runtime id when the binary lives under the runtimes folder."""
    root = os.environ.get("OOS_MESEN_RUNTIMES") or str(Path.home() / ".local/share/mesen2-oos/runtimes")
    if binary.startswith(root.rstrip("/") + "/"):
        return "pinned " + binary[len(root.rstrip("/")) + 1:].split("/", 1)[0]
    return "installed app" if binary.startswith("/Applications/") else "other"


def add_mesen(session_id: str, pid: int, socket: str, label: str) -> dict:
    binary = binary_of(pid)
    entry = {"pid": pid, "socket": socket, "name": spectator_id(socket), "binary": binary,
             "runtime": runtime_of(binary), "registered_at": _now()}
    entry["spectator"] = spectator_register(entry["name"], socket, label)
    update(session_id, lambda r: r.setdefault("mesens", []).append(entry))
    return entry


def spectator_id(socket: str) -> str:
    name = Path(socket).name
    name = name[len("mesen2-"):] if name.startswith("mesen2-") else name
    return name[:-5] if name.endswith(".sock") else name


def spectator_script() -> Path | None:
    if os.environ.get("OOS_NATIVE_SPECTATE", "1") == "0":
        return None
    override = os.environ.get("OOS_SPECTATOR")
    for path in ([Path(override)] if override else []) + list(SPECTATOR_CANDIDATES):
        try:
            if path.is_file() and "def register(home, spec)" in path.read_text():
                return path
        except OSError:
            continue
    return None


def _spectator(args: list[str]) -> bool:
    script = spectator_script()
    if script is None:
        return False
    try:
        env = dict(os.environ, OOS_SPECTATOR_TRANSIENT="1") if args[0] == "register" else None
        return subprocess.run([sys.executable, str(script), *args], capture_output=True,
                              env=env, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def spectator_register(name: str, socket: str, label: str) -> bool:
    return _spectator(["register", "--id", name, "--socket", socket, "--label", label])


def spectator_unregister(name: str) -> bool:
    return _spectator(["unregister", "--id", name])


def finish(session_id: str, state: str, teardown: dict | None, exit_code: int | None = None) -> None:
    record = load(session_id) or {}
    for m in record.get("mesens", []):
        if m.get("spectator"):
            spectator_unregister(m["name"])
    extra = {"teardown": teardown}
    if exit_code is not None:
        extra["exit_code"] = exit_code
    set_state(session_id, state, **extra)


def trim_homes(run_dir: Path) -> int:
    """Delete the runtime libraries Mesen copies into each profile (about 25 MB
    each) from profiles in this run folder. Saves, states, settings and logs stay."""
    removed = 0
    for home in list(Path(run_dir).glob("mesen-homes/*")) + list(Path(run_dir).glob("mesen-home*")):
        if not home.is_dir() or home.name == "mesen-homes":
            continue
        for f in home.iterdir():
            if f.is_file() and (f.suffix in TRIM_SUFFIXES or f.name in TRIM_NAMES):
                removed += f.stat().st_size
                f.unlink()
    return removed


def load(session_id: str) -> dict | None:
    try:
        return json.loads(record_path(session_id).read_text())
    except (OSError, ValueError):
        return None


def alive(pid) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def records(include_old_hours: float = 24.0) -> list[dict]:
    out = []
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=include_old_hours)
    local_host = socketlib.gethostname()
    folder = records_dir()
    if not folder.is_dir():
        return out
    for path in folder.glob("*.json"):
        try:
            r = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(r, dict):
            continue
        shown = r.get("state")
        if shown in ACTIVE_STATES and r.get("host") in (None, local_host) and not alive(r.get("pid")):
            shown = "orphaned"
        r["shown_state"] = shown
        try:
            started = dt.datetime.fromisoformat(r.get("started_at", ""))
            if started.tzinfo is None:
                started = None
        except (TypeError, ValueError):
            started = None
        if shown in ACTIVE_STATES + ("orphaned",) or (started and started >= cutoff):
            out.append(r)
    out.sort(key=lambda r: r.get("started_at", ""))
    return out


def stale_endpoints(tmp: Path = Path("/tmp")) -> list[dict]:
    """Mesen status files whose pid has exited, with their socket."""
    out = []
    for status in tmp.glob("mesen2-*.status"):
        if PROTECTED_INSTANCE in status.name:
            continue
        try:
            data = json.loads(status.read_text())
        except (OSError, ValueError):
            data = {}
        pid = data.get("pid") if isinstance(data, dict) else None
        if alive(pid):
            continue
        sock = status.with_suffix(".sock")
        out.append({"status": str(status), "socket": str(sock) if sock.exists() else None, "pid": pid})
    return out


def gc(apply: bool, tmp: Path = Path("/tmp")) -> dict:
    endpoints = stale_endpoints(tmp)
    orphans = [r for r in records(include_old_hours=24 * 365) if r["shown_state"] == "orphaned"]
    if apply:
        for e in endpoints:
            Path(e["status"]).unlink(missing_ok=True)
            if e["socket"]:
                Path(e["socket"]).unlink(missing_ok=True)
        for r in orphans:
            set_state(r["id"], "orphaned", note="session process exited without teardown; found by gc")
    legacy = Path.home() / "Library/Application Support/Mesen2-instances"
    return {"applied": apply, "stale_endpoints": endpoints, "orphaned_sessions": [r["id"] for r in orphans],
            "live_mesens_in_orphans": [m["pid"] for r in orphans for m in r.get("mesens", []) if alive(m.get("pid"))],
            "legacy_profiles_kept": sum(1 for _ in legacy.iterdir()) if legacy.is_dir() else 0}


def set_progress(session_id: str, step: str, **details) -> dict | None:
    return update(session_id, lambda row: row.update(progress={**details, "step": step, "at": _now()}))


def set_recording(session_id: str, path: Path, *, kind: str) -> dict | None:
    return update(session_id, lambda row: row.update(recording={
        "path": str(Path(path).resolve()), "kind": kind, "at": _now(),
    }))


def add_bookmark(session_id: str, name: str, provenance: str, manifest: Path) -> dict | None:
    return update(session_id, lambda row: row.setdefault("bookmarks", []).append({
        "name": name, "provenance": provenance, "manifest": str(Path(manifest).resolve()), "at": _now(),
    }))
