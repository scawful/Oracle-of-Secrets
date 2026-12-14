#!/usr/bin/env python3
"""Owned native runs: heavy lock, owned Mesen PIDs, deadline and teardown.

On 2026-11-10, 49 headless Mesen processes were left running after native
test batches. Every native run should go through one NativeSession:
  - a unique instance ID per run;
  - the heavy lock (Scripts/Agents/heavy_lock.py), held by this process;
  - an owned-PID registry file. A Mesen is registered only when the status
    file beside a socket this run chose names it, the process started after
    the launch began, and its executable file is Mesen. The PID's start time
    is recorded with it. A launch not identified in time stays pending and
    is checked again at teardown;
  - a deadline (SIGALRM), and SIGTERM/SIGINT/SIGHUP handlers that raise
    SessionInterrupted, so teardown runs and the caller starts no next case;
  - teardown: stop and wait for every registered PID whose start time still
    matches, release the lock once cleanup is verified, then log `teardown: stopped N pids, lock released`.

Library:
    with NativeSession(owner, purpose, run_dir, deadline=600) as session:
        pid, socket = session.launch_mesen(rom, home=home)
        ...

Commands:
  native_session.py run --owner NAME --purpose TEXT --run-dir DIR
                        [--deadline SEC] [--wait SEC] [--max-run SEC] -- CMD [ARG...]
      Waits in line for the lane (heavy_lock.py tickets, arrival order). On the
      mesen lane the run is capped at 900 s: --deadline 0 or above the cap
      becomes the cap, and --max-run SEC raises it (logged). At the cap the
      wrapper stops its own command and Mesens, then releases the lock.
  native_session.py queue [--lane mesen] [--json]
      Who holds the lane, for how long, and who is waiting, in order.
      Runs CMD in its own process group inside one session. Each Mesen that
      Scripts/Mesen2/mesen2_launch_instance.sh starts under CMD registers
      itself (the launcher sees OOS_NATIVE_SESSION_REGISTRY). On cancel or
      deadline the wrapper stops CMD's process group first, then the Mesens.
  native_session.py register --registry FILE --socket PATH [--since EPOCH] [--timeout SEC]
  native_session.py teardown --registry FILE [--owner NAME] [--force-owner REASON]
      Refuses to signal a PID whose session record names another owner
      (caller = --owner, else $AGENT_NAME). --force-owner REASON overrides
      and logs the reason.
  native_session.py progress --step TEXT [--recording PATH]
  native_session.py bookmark NAME [--provenance natural|fixture|warp|unknown] [--rom PATH]
      A driver can update progress or bookmark its paused Mesen. A bookmark
      captures the same scene and console frame as a PNG and native .mss.
      Running Mesen sessions sample state and rendered frames by default.
      Set OOS_NATIVE_RECORD=0 to skip passive sampling.
  native_session.py list [--hours 24] [--json]
  native_session.py gc [--apply]
      One record per session in scratchpad/native_sessions/ (Scripts/Agents/session_records.py):
      ID <owner>_<purpose>_<yyyymmdd-hhmmss>-<4 hex>, state, host, run folder, each Mesen
      (pid, socket, pinned runtime), teardown. Each Mesen is put on the Probes page while
      it runs (OOS_NATIVE_SPECTATE=0 turns that off). Profiles launched without --home live in
      <run-dir>/mesen-homes/ and lose their copied runtime libraries at teardown.
      Manual cleanup when a wrapper was killed with SIGKILL and could not
      run its own teardown.
Exit codes for `run`: CMD's code; 124 deadline; 128+N on signal N; 3 lock wait
ran out; 1 if CMD succeeded but teardown could not be verified.

Process inspection uses PID identity and the command group created by this
wrapper. Nothing here reads or prints process arguments.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
LAUNCHER = REPO / "Scripts" / "Mesen2" / "mesen2_launch_instance.sh"
REGISTRY_ENV = "OOS_NATIVE_SESSION_REGISTRY"
INSTANCE_ENV = "OOS_NATIVE_SESSION_INSTANCE"
RECORD_ENV = "OOS_NATIVE_SESSION_RECORD_ID"
LANE_ENV = "OOS_NATIVE_SESSION_LANE"
CANCEL_SIGNALS = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)
PROCESS_NAME = "mesen"  # a registered PID's executable name must contain this
TERM_WAIT = 5.0  # seconds between SIGTERM and SIGKILL for an owned PID
GROUP_WAIT = 15.0  # seconds a cancelled CMD gets to run its own teardown
# `ps` start times are whole seconds, and Linux adds them to a boot time that
# is also whole seconds, so a fresh process can read up to ~2 s early.
START_SLACK = 2.0

_spec = importlib.util.spec_from_file_location("heavy_lock", Path(__file__).with_name("heavy_lock.py"))
heavy_lock = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(heavy_lock)
_spec = importlib.util.spec_from_file_location("session_records", Path(__file__).with_name("session_records.py"))
records = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(records)
RUN_DIR_ENV = "OOS_NATIVE_SESSION_RUN_DIR"
TRIPWIRES_ENV = "OOS_NATIVE_TRIPWIRES"
TRIPWIRE_DIR_ENV = "OOS_NATIVE_TRIPWIRE_DIR"
TRIPWIRE_OVERRIDES_ENV = "OOS_TRIPWIRE_OVERRIDES"
TRIPWIRE_OVERRIDE_KEYS = frozenset({
    "warmup_frames", "lag_streak_frames", "black_screen_frames", "transition_black_screen_frames",
    "module_settle_frames", "stuck_frames", "transition_stuck_frames", "stuck_input", "rule_cooldown_frames",
    "max_hits_per_rule", "max_hits_total", "oam_x_min", "oam_x_max", "oam_y_min", "oam_y_max",
})
TRIPWIRE_SUMMARY_SNAPSHOT = "tripwires_summary.json"
TRIPWIRE_SCRIPT = REPO / "Scripts" / "Lua" / "tripwires.lua"
TRIPWIRE_SCRIPT_NAME = "mesen_socket_bridge_tripwires"
PPU_TRANSFER_TRIPWIRE_RULES = frozenset({
    "midframe_forced_blank",
    "active_display_ppu_dma",
    "active_display_ppu_write",
})
PPU_TRANSFER_EXIT_CODE = 4
FAIL_ON_PPU_TRANSFER_ENV = "OOS_FAIL_ON_PPU_TRANSFER"
_spec = importlib.util.spec_from_file_location("native_evidence", Path(__file__).with_name("native_evidence.py"))
evidence = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(evidence)
_savestate_guard_path = REPO / "Scripts" / "QA" / "savestate_guard.py"
if _savestate_guard_path.is_file():
    _sg_spec = importlib.util.spec_from_file_location("savestate_guard", _savestate_guard_path)
    savestate_guard = importlib.util.module_from_spec(_sg_spec)
    _sg_spec.loader.exec_module(savestate_guard)
else:
    savestate_guard = None


class SessionInterrupted(BaseException):
    """Deadline or cancel signal. BaseException, so a case body's
    `except Exception` cannot swallow it and go on to the next case."""

    def __init__(self, reason: str, exit_code: int):
        super().__init__(reason)
        self.reason = reason
        self.exit_code = exit_code


class LaunchError(RuntimeError):
    """The launched Mesen could not be identified as this run's."""


class CleanupError(RuntimeError):
    """A test completed but its native cleanup could not be verified."""


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _start_epoch(start: str) -> float | None:
    try:
        return time.mktime(time.strptime(start, "%a %b %d %H:%M:%S %Y"))
    except ValueError:
        return None


def process_name(pid: int) -> str:
    """The executable file's name (`ps -o ucomm=`), never the arguments.
    `comm` on macOS follows argv[0], which a caller can set to anything."""
    out = subprocess.run(["/bin/ps", "-p", str(pid), "-o", "ucomm="], capture_output=True, text=True)
    return Path(out.stdout.strip()).name


def status_path(socket: Path) -> Path:
    """Mesen writes <socket minus .sock>.status with its pid and socketPath."""
    text = str(socket)
    return Path(text[:-5] + ".status" if text.endswith(".sock") else text + ".status")


class Registry:
    """Append-only JSON lines: one entry per owned PID, plus a pending entry
    (socket and launch time, no pid) for each launch that could not be
    identified in time."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._stamp = None
        self._rows = []

    def add(self, entry: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            handle.write(json.dumps(entry) + "\n")
            handle.flush()
            fcntl.flock(handle, fcntl.LOCK_UN)

    def _read(self) -> list[dict]:
        try:
            info = self.path.stat()
            stamp = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
            if stamp == self._stamp:
                return self._rows
            with self.path.open(encoding="utf-8") as handle:
                fcntl.flock(handle, fcntl.LOCK_SH)
                lines = handle.readlines()
        except FileNotFoundError:
            return []
        out = []
        for line in lines:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict):
                out.append(entry)
        self._stamp, self._rows = stamp, out
        return out

    def entries(self) -> list[dict]:
        return [e for e in self._read() if isinstance(e.get("pid"), int)]

    def pending(self) -> list[dict]:
        return [e for e in self._read() if e.get("pending") and e.get("socket")]


def find_owned_pid(socket: Path, since: float, timeout: float) -> tuple[int, str]:
    """PID and start time of the Mesen serving `socket`, from its status file.
    The process must have started at or after `since` (epoch seconds)."""
    status = status_path(socket)
    deadline = time.monotonic() + timeout
    reason = "no status file"
    while True:
        try:
            data = json.loads(status.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
        if isinstance(data, dict):
            pid = data.get("pid")
            if data.get("socketPath") != str(socket):
                reason = "status file names another socket"
            elif not isinstance(pid, int) or pid <= 0:
                reason = "status file has no pid"
            else:
                start = heavy_lock.process_start(pid)
                started = _start_epoch(start) if start else None
                if start is None:
                    reason = f"pid {pid} from the status file has exited"
                elif started is None or started < since - START_SLACK:
                    reason = f"pid {pid} started before this launch"
                elif PROCESS_NAME not in process_name(pid).lower():
                    reason = f"pid {pid} is not a {PROCESS_NAME} process"
                else:
                    return pid, start
        if time.monotonic() >= deadline:
            raise LaunchError(f"{socket}: {reason}")
        time.sleep(0.2)


def _socket_identity(socket: Path):
    try:
        info = socket.lstat()
    except FileNotFoundError:
        return None
    return [info.st_dev, info.st_ino]


def _remove_owned_files(entry: dict) -> None:
    if not entry.get("socket"):
        return
    socket = Path(entry["socket"])
    status = status_path(socket)
    try:
        data = json.loads(status.read_text())
    except (FileNotFoundError, ValueError):
        return
    if (not isinstance(data, dict) or data.get("pid") != entry["pid"]
            or data.get("socketPath") != str(socket)):
        return
    current = _socket_identity(socket)
    if current is not None:
        if current != entry.get("socket_identity"):
            return
        socket.unlink(missing_ok=True)
    status.unlink(missing_ok=True)


def register(registry: Registry, socket: Path, since: float, timeout: float, instance: str) -> int:
    """Register the Mesen serving `socket`. On failure the socket is kept as a
    pending entry, so teardown can still stop a Mesen that came up late."""
    try:
        pid, start = find_owned_pid(Path(socket), since, timeout)
    except LaunchError as error:
        registry.add({"pending": True, "socket": str(socket), "since": since,
                      "instance": instance, "reason": str(error), "at": _now()})
        raise
    registry.add({"pid": pid, "pid_start": start, "socket": str(socket),
                  "socket_identity": _socket_identity(socket),
                  "instance": instance, "registered_at": _now()})
    return pid


def resolve_pending(registry: Registry, log=print, instance: str | None = None) -> list[str]:
    """Look at each pending socket's status file once more and register the
    Mesen it names when that process started after the launch. Return sockets
    that still lack a verified PID."""
    known = {e.get("socket") for e in registry.entries()}
    unresolved = []
    for entry in registry.pending():
        if (instance is not None and entry.get("instance") != instance) or entry["socket"] in known:
            continue
        try:
            pid, start = find_owned_pid(Path(entry["socket"]), float(entry.get("since", 0)), 0)
        except (LaunchError, heavy_lock.ProcessInspectionError) as error:
            log(f"pending launch still unidentified: {error}")
            unresolved.append(entry["socket"])
            continue
        registry.add({"pid": pid, "pid_start": start, "socket": entry["socket"],
                      "socket_identity": _socket_identity(Path(entry["socket"])),
                      "instance": entry.get("instance"), "registered_at": _now(), "late": True})
        known.add(entry["socket"])
        log(f"late registration: pid {pid} ({entry['socket']})")
    return unresolved


def stop_owned(entries: list[dict], log=print, term_wait: float = TERM_WAIT) -> dict:
    """Stop each entry whose PID still has its recorded start time.
    Returns counts: stopped, gone (already exited), reused, running (pids)."""
    result = {"stopped": 0, "gone": 0, "reused": 0, "running": []}
    seen = set()
    for entry in entries:
        pid, want = entry["pid"], " ".join(str(entry.get("pid_start", "")).split())
        if pid in seen:
            continue
        seen.add(pid)
        try:
            start = heavy_lock.process_start(pid)
        except heavy_lock.ProcessInspectionError:
            log(f"pid {pid}: identity unknown; not stopped")
            result["running"].append(pid)
            continue
        if start is None:
            result["gone"] += 1
            _remove_owned_files(entry)
            continue
        if not want or start != want:
            log(f"pid {pid}: start time changed (reused); not stopped")
            result["reused"] += 1
            continue
        try:
            signals = [(signal.SIGTERM, term_wait), (signal.SIGKILL, 3.0)]
            if entry.get("socket_identity") and entry.get("socket"):
                current = _socket_identity(Path(entry["socket"]))
                if current and current != entry["socket_identity"]:
                    # Mesen unlinks its socket name on graceful shutdown.
                    signals = [(signal.SIGKILL, 3.0)]
            for sig, wait in signals:
                if heavy_lock.process_start(pid) != want:
                    break
                try:
                    os.kill(pid, sig)
                except ProcessLookupError:
                    break
                end = time.monotonic() + wait
                while time.monotonic() < end and heavy_lock.process_start(pid) == want:
                    time.sleep(0.1)
            still_running = heavy_lock.process_start(pid) == want
        except (OSError, heavy_lock.ProcessInspectionError) as error:
            log(f"pid {pid}: teardown could not be verified: {error}")
            still_running = True
        if still_running:
            result["running"].append(pid)
        else:
            result["stopped"] += 1
            _remove_owned_files(entry)
    return result


def _effective_lane(requested_lane: str) -> str:
    if requested_lane not in heavy_lock.LANES:
        raise ValueError(f"lane must be one of {heavy_lock.LANES}, got {requested_lane!r}")
    # Preserve pre-lane isolated test behavior that redirects only OOS_HEAVY_LOCK /
    # heavy_lock.LOCK without redirecting OOS_MESEN_LOCK / heavy_lock.MESEN_LOCK.
    heavy_overridden = (
        heavy_lock.LOCK != heavy_lock.DEFAULT_HEAVY_LOCK
        or "OOS_HEAVY_LOCK" in os.environ
    )
    mesen_overridden = (
        heavy_lock.MESEN_LOCK != heavy_lock.DEFAULT_MESEN_LOCK
        or "OOS_MESEN_LOCK" in os.environ
    )
    if requested_lane == "mesen" and heavy_overridden and not mesen_overridden:
        return "heavy"
    return requested_lane



def owns_endpoint(entry: dict) -> bool:
    socket = Path(entry["socket"])
    if (not socket.is_absolute() or records.PROTECTED_INSTANCE in socket.name
            or not entry.get("socket_identity")):
        return False
    try:
        status = json.loads(status_path(socket).read_text())
        return (status.get("pid") == entry["pid"]
                and Path(status.get("socketPath", "")) == socket
                and entry["socket_identity"] == _socket_identity(socket)
                and heavy_lock.process_start(entry["pid"]) == entry["pid_start"])
    except (OSError, ValueError, KeyError, heavy_lock.ProcessInspectionError):
        return False


def _tripwires_enabled() -> bool:
    return os.environ.get(TRIPWIRES_ENV, "1") != "0"


def _sha256_file(path: Path) -> str:
    try:
        if path.is_file():
            h = hashlib.sha256()
            with path.open("rb") as handle:
                while chunk := handle.read(65536):
                    h.update(chunk)
            return h.hexdigest()
    except OSError:
        return ""
    return ""


def _sha1_file(path: Path) -> str:
    try:
        h = hashlib.sha1()
        with path.open("rb") as handle:
            while chunk := handle.read(65536):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def _rom_candidates_of_pid(pid) -> list[Path]:
    """Cartridge paths named on the command line of the Mesen process this session owns."""
    if not pid:
        return []
    try:
        argv = subprocess.run(["/bin/ps", "-o", "command=", "-p", str(int(pid))],
                              capture_output=True, text=True, timeout=5, check=False).stdout
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    # Paths may hold spaces; cut the command line at every " /" and keep cartridge suffixes.
    found = []
    for piece in re.split(r"\s(?=/)", argv.strip()):
        match = re.match(r"(/.*?\.(?:sfc|smc))(?:\s|$)", piece, re.IGNORECASE)
        if match:
            found.append(Path(match.group(1)))
    return found


def resolve_tripwire_rom_sha256(rom_info, candidates=None, pid=None) -> str:
    """SHA-256 of the cartridge Mesen has loaded.

    Mesen's ROMINFO reports a file name and a SHA-1 only. A candidate file (ROMINFO's path
    when present, else the cartridge on the owned Mesen's command line) is accepted only when
    its SHA-1 equals the one Mesen reported, so a wrong guess yields "" and never a wrong hash.
    """
    if not isinstance(rom_info, dict):
        return ""
    if rom_info.get("sha256"):
        return str(rom_info["sha256"]).lower()
    sha1 = str(rom_info.get("sha1") or "").lower()
    paths = [Path(str(rom_info["path"]))] if rom_info.get("path") else []
    if candidates is None:
        candidates = _rom_candidates_of_pid(pid)
    for path in [*paths, *candidates]:
        if path.is_file() and (not sha1 or _sha1_file(path) == sha1):
            return _sha256_file(path)
    return ""


def tripwire_overrides(raw: str | None = None) -> dict:
    """Threshold overrides from OOS_TRIPWIRE_OVERRIDES (a JSON object of known threshold keys).

    Unknown keys and non-numeric values are rejected, so nothing but a number or a boolean
    ever reaches the Lua header.
    """
    raw = os.environ.get(TRIPWIRE_OVERRIDES_ENV, "") if raw is None else raw
    if not raw.strip():
        return {}
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"{TRIPWIRE_OVERRIDES_ENV} must be a JSON object")
    out = {}
    for key, value in data.items():
        if key not in TRIPWIRE_OVERRIDE_KEYS:
            raise ValueError(f"{TRIPWIRE_OVERRIDES_ENV}: unknown threshold {key!r}")
        if isinstance(value, bool):
            if key != "stuck_input":
                raise ValueError(f"{TRIPWIRE_OVERRIDES_ENV}: {key} must be a number")
        elif not isinstance(value, int) or key == "stuck_input":
            raise ValueError(f"{TRIPWIRE_OVERRIDES_ENV}: {key} has an invalid value {value!r}")
        out[key] = value
    return out


def build_tripwire_script_content(
    tripwire_dir: Path,
    instance_id: str,
    *,
    rom_sha256: str = "",
    script_path: Path = TRIPWIRE_SCRIPT,
    overrides: dict | None = None,
) -> str:
    """Wrap Scripts/Lua/tripwires.lua with per-session _G.OOS_TRIPWIRE_CONFIG."""
    body = Path(script_path).read_text(encoding="utf-8")
    overrides = tripwire_overrides() if overrides is None else overrides
    extra = "".join(
        f"  {key} = {'true' if value is True else 'false' if value is False else int(value)},\n"
        for key, value in sorted(overrides.items())
    )
    header = (
        "_G.OOS_TRIPWIRE_CONFIG = {\n"
        f"  out_dir = {json.dumps(str(Path(tripwire_dir).resolve()))},\n"
        f"  instance_id = {json.dumps(str(instance_id))},\n"
        f"  rom_sha256 = {json.dumps(str(rom_sha256 or ''))},\n"
        f"{extra}"
        "}\n"
    )
    return header + body


def _resolve_attach_pid(socket_path: Path, pid: int | None) -> int | str:
    if pid is not None:
        return int(pid)
    try:
        data = json.loads(status_path(socket_path).read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("pid") is not None:
            return int(data["pid"])
    except (OSError, ValueError, TypeError):
        pass
    return "unknown"


def _tripwire_attach_marker(
    socket, tripwire_dir: Path, pid: int | None = None
) -> tuple[Path, Path, str, int | str]:
    sock_path = Path(socket)
    try:
        sock_key = str(sock_path.resolve())
    except OSError:
        sock_key = str(sock_path)
    resolved_pid = _resolve_attach_pid(sock_path, pid)
    digest = hashlib.sha256(f"{sock_key}|{resolved_pid}".encode("utf-8")).hexdigest()[:16]
    out_dir = Path(tripwire_dir).resolve()
    marker = out_dir / f".attached-{digest}.json"
    lock_file = out_dir / f".attached-{digest}.lock"
    return marker, lock_file, sock_key, resolved_pid


def _write_attach_marker(marker: Path, payload: dict) -> None:
    tmp = marker.parent / f".{marker.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    tmp.write_text(json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, marker)


def attach_tripwires(
    socket,
    tripwire_dir: Path,
    instance_id: str,
    *,
    pid: int | None = None,
    script_path: Path = TRIPWIRE_SCRIPT,
    timeout: float = 0.75,
) -> str | None:
    """Load Scripts/Lua/tripwires.lua into an owned Mesen instance via LOADSCRIPT (once per pid/socket)."""
    if not Path(script_path).is_file():
        return None
    out_dir = Path(tripwire_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    marker, lock_file, sock_key, resolved_pid = _tripwire_attach_marker(socket, out_dir, pid=pid)
    if marker.is_file():
        return None
    with open(lock_file, "a+", encoding="utf-8") as lock_handle:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
        try:
            if marker.is_file():
                return None
            client = evidence.connect(socket)
            try:
                rom_sha256 = ""
                try:
                    rom_info = evidence.command(client, "ROMINFO", timeout=timeout)
                    rom_sha256 = resolve_tripwire_rom_sha256(rom_info, pid=resolved_pid)
                except (OSError, ValueError, RuntimeError):
                    pass
                content = build_tripwire_script_content(
                    out_dir, instance_id, rom_sha256=rom_sha256, script_path=script_path
                )
                reply = client.send_command(
                    "LOADSCRIPT",
                    {
                        "name": TRIPWIRE_SCRIPT_NAME,
                        "path": str(Path(script_path).resolve()),
                        "content": content,
                    },
                    timeout=timeout,
                )
                if not isinstance(reply, dict) or not reply.get("success"):
                    raise ValueError("Mesen LOADSCRIPT failed")
                result = reply.get("data")
                script_id = str(result) if result is not None else "loaded"
                _write_attach_marker(
                    marker,
                    {
                        "socket": sock_key,
                        "pid": resolved_pid,
                        "instance": instance_id,
                        "script_id": script_id,
                        "attached_at": _now(),
                    },
                )
                return script_id
            finally:
                for attr in ("disconnect", "close"):
                    fn = getattr(client, attr, None)
                    if callable(fn):
                        try:
                            fn()
                        except OSError:
                            pass
                raw_sock = getattr(client, "_socket", None)
                if raw_sock is not None:
                    try:
                        raw_sock.close()
                    except OSError:
                        pass
                    client._socket = None
        finally:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)


def _best_effort_attach_tripwires(
    socket,
    tripwire_dir: Path,
    instance_id: str,
    log=None,
    *,
    pid: int | None = None,
) -> str | None:
    try:
        marker, _, _, _ = _tripwire_attach_marker(socket, tripwire_dir, pid=pid)
        if marker.is_file():
            return "already-attached"
        script_id = attach_tripwires(socket, tripwire_dir, instance_id, pid=pid)
        if script_id is None:
            if marker.is_file():
                return "already-attached"
            return None
        if log:
            log(f"tripwires attached ({TRIPWIRE_SCRIPT_NAME}, id={script_id}, dir={tripwire_dir})")
        return script_id
    except (FileNotFoundError, ConnectionRefusedError):
        return None
    except (OSError, ValueError, RuntimeError, ImportError) as error:
        if log:
            log(f"tripwires attach deferred: {error}")
        return None


def _ensure_hit_savestate_sidecar(row: dict) -> None:
    state_raw = row.get("savestate")
    if not state_raw:
        return
    state_path = Path(str(state_raw))
    if not state_path.is_file():
        return
    sidecar_path = Path(f"{state_path}.sha256.json")
    existing: dict = {}
    if sidecar_path.is_file():
        try:
            loaded = json.loads(sidecar_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except (OSError, ValueError):
            existing = {}
    if existing.get("state_sha256") and (existing.get("rom_sha256") or existing.get("rom_sha1")):
        return
    rom_path = Path(str(row["rom_path"])) if row.get("rom_path") else None
    rom_sha256 = (row.get("rom_sha256") or existing.get("rom_sha256") or "").strip() or None
    rom_sha1 = (row.get("rom_sha1") or existing.get("rom_sha1") or "").strip() or None
    if rom_path and rom_path.is_file() and not rom_sha256:
        rom_sha256 = _sha256_file(rom_path) or None
    if not rom_sha256 and not rom_sha1:
        return
    extra = {
        k: v
        for k, v in (
            ("schema", "oos-tripwire-savestate-v1"),
            ("rule", row.get("rule")),
            ("frame", row.get("frame")),
            ("room", row.get("room")),
            ("area", row.get("area")),
            ("module", row.get("module")),
            ("sub", row.get("sub")),
            ("screenshot", row.get("screenshot")),
            ("rom_path", row.get("rom_path")),
        )
        if v is not None
    }
    if savestate_guard is not None:
        savestate_guard.stamp_savestate_sidecar(
            state_path,
            rom_path=rom_path if (rom_path and rom_path.is_file()) else None,
            rom_sha256=rom_sha256,
            rom_sha1=rom_sha1,
            extra=extra,
        )
        return
    payload = {
        "schema_version": 1,
        "state_file": state_path.name,
        "state_sha256": _sha256_file(state_path),
        "rom_sha256": rom_sha256.lower() if rom_sha256 else None,
        "rom_sha1": rom_sha1.lower() if rom_sha1 else None,
        **extra,
    }
    sidecar_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _iter_tripwire_rows(tripwire_dir: Path) -> list[dict]:
    d = Path(tripwire_dir)
    if not d.is_dir():
        return []
    files = []
    primary = d / "tripwires.jsonl"
    if primary.is_file():
        files.append(primary)
    for extra in sorted(d.glob("*.jsonl")):
        if extra != primary:
            files.append(extra)
    rows: list[dict] = []
    for path in files:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            text = line.strip()
            if not text:
                continue
            try:
                row = json.loads(text)
            except ValueError:
                continue
            if isinstance(row, dict) and "rule" in row:
                rows.append(row)
    return rows


def collect_tripwire_hits(tripwire_dir: Path) -> list[dict]:
    """Read and deduplicate captured tripwire hit rows emitted under `tripwire_dir`."""
    hits: list[dict] = []
    seen: set[tuple] = set()
    for row in _iter_tripwire_rows(tripwire_dir):
        if row.get("kind") == "summary":
            continue
        key = (row.get("instance"), row.get("hit_index"), row.get("frame"), row.get("rule"))
        if key in seen:
            continue
        seen.add(key)
        _ensure_hit_savestate_sidecar(row)
        hits.append(row)
    return hits


def _snapshot_summaries(tripwire_dir: Path) -> list[dict]:
    try:
        data = json.loads((Path(tripwire_dir) / TRIPWIRE_SUMMARY_SNAPSHOT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = data.get("summaries") if isinstance(data, dict) else None
    return [r for r in rows if isinstance(r, dict) and r.get("rule")] if isinstance(rows, list) else []


def finalize_tripwire_summaries(tripwire_dir: Path) -> int:
    """Append the snapshot's suppressed-hit rows to tripwires.jsonl once the script can no longer run.

    The Lua only writes summary rows on scriptEnded, which a killed Mesen never reaches.
    Rules that already have a summary row for the same instance are left alone.
    """
    d = Path(tripwire_dir)
    pending = _snapshot_summaries(d)
    if not pending:
        return 0
    have = {
        (row.get("instance"), row.get("rule"))
        for row in _iter_tripwire_rows(d)
        if row.get("kind") == "summary"
    }
    new_rows = [r for r in pending if (r.get("instance"), r.get("rule")) not in have]
    if new_rows:
        with (d / "tripwires.jsonl").open("a", encoding="utf-8") as handle:
            for row in new_rows:
                handle.write(json.dumps(row, sort_keys=True) + "\n")
    return len(new_rows)


def collect_tripwire_summaries(tripwire_dir: Path) -> list[dict]:
    """Read and deduplicate final suppressed-hit summary rows under `tripwire_dir`.

    A row in tripwires.jsonl wins; while the script is still running the live snapshot stands in.
    """
    summaries: list[dict] = []
    seen: set[tuple] = set()
    jsonl_rows = [r for r in _iter_tripwire_rows(tripwire_dir) if r.get("kind") == "summary"]
    final = {(r.get("instance"), r.get("rule")) for r in jsonl_rows}
    live = [r for r in _snapshot_summaries(tripwire_dir) if (r.get("instance"), r.get("rule")) not in final]
    for row in jsonl_rows + live:
        if row.get("kind") != "summary":
            continue
        key = (
            row.get("instance"),
            row.get("rule"),
            row.get("frame"),
            row.get("suppressed_count"),
        )
        if key in seen:
            continue
        seen.add(key)
        summaries.append(row)
    return summaries


def sync_tripwire_hits(
    record_id: str,
    tripwire_dir: Path,
    *,
    enabled: bool = True,
    script_path: Path = TRIPWIRE_SCRIPT,
) -> list[dict]:
    """Sync observed tripwire hits and summary rows into the session record."""
    d = Path(tripwire_dir).resolve()
    hits = collect_tripwire_hits(d)
    summaries = collect_tripwire_summaries(d)
    jsonl_path = d / "tripwires.jsonl"
    suppressed_by_rule: dict[str, int] = {}
    for s in summaries:
        rule = s.get("rule")
        if rule:
            suppressed_by_rule[str(rule)] = suppressed_by_rule.get(str(rule), 0) + int(
                s.get("suppressed_count") or 0
            )
    payload = {
        "enabled": bool(enabled),
        "script": str(Path(script_path).resolve()),
        "dir": str(d),
        "jsonl": str(jsonl_path) if jsonl_path.is_file() else None,
        "hit_count": len(hits),
        "rules_triggered": sorted(
            {str(h.get("rule")) for h in hits if h.get("rule")}
            | {str(s.get("rule")) for s in summaries if s.get("rule")}
        ),
        "suppressed_count": sum(suppressed_by_rule.values()),
        "suppressed_by_rule": suppressed_by_rule,
        "summaries": summaries,
        "hits": hits,
    }

    def _mutate(record: dict) -> None:
        record["tripwires"] = payload

    if record_id and record_id != "unknown":
        records.update(record_id, _mutate)
    return hits


class EndpointRecording:
    def __init__(self, directory):
        self.directory = directory
        self.number = 0
        self.next_poll = 0.0
        self.last_picture = self.last_identity = -float("inf")
        self.identity = {}
        self.previous_state = {}
        self.digest = None
        self.failures = 0
        self.last_error = None

    def observe(self, client, now):
        state = evidence.command(client, "STATE", timeout=0.75)
        if not isinstance(state, dict):
            raise ValueError("Mesen STATE did not report an emulator state")
        frame, old_frame = state.get("frame"), self.previous_state.get("frame")
        same_pause = (state.get("paused") is True and self.previous_state.get("paused") is True
                      and type(frame) is int and frame >= 0 and frame == old_frame
                      and state.get("lastLoad") == self.previous_state.get("lastLoad"))
        rewound = type(frame) is int and type(old_frame) is int and frame < old_frame
        refreshed = (not self.identity or rewound or state.get("lastLoad") != self.previous_state.get("lastLoad")
                     or now - self.last_identity >= evidence.PAUSED_REFRESH)
        identity = self.identity
        if refreshed:
            identity = evidence.command(client, "ROMINFO", timeout=0.75)
            if not isinstance(identity, dict):
                raise ValueError("Mesen ROMINFO did not report a cartridge")
        same_cartridge = bool(identity.get("sha1")) and identity.get("sha1") == self.identity.get("sha1")
        same_picture_candidate = same_pause and same_cartridge
        if same_picture_candidate and not refreshed and now - self.last_picture < evidence.PAUSED_REFRESH:
            return None
        row = evidence.sample(client, self.directory, self.number + 1, _now(), state=state,
                              identity=identity if not same_cartridge else None,
                              previous_image=self.digest if same_picture_candidate else None)
        if refreshed:
            self.identity, self.last_identity = identity, now
        self.previous_state, self.last_picture = state, now
        if row is None:
            return None
        self.number += 1
        self.digest = row["image_sha256"]
        index = {"path": str((self.directory / "samples.jsonl").resolve()),
                 "kind": "sampled_frames", "frame": frame, "at": row["at"],
                 "paused": state.get("paused"), "rom": self.identity,
                 "latest_image": str((self.directory / row["image"]).resolve()),
                 "retention": row["retention"], "sample_number": self.number,
                 "image_sha256": self.digest}
        if row["retention"] == "live_only":
            index["latest_sample"] = str((self.directory / "live.json").resolve())
        return index


def record_samples(session, stop: threading.Event) -> None:
    """Observe only registered endpoints. A held frame keeps one archive slot."""
    recordings = {}
    tripwire_attached = set()
    last_tripwire_sync = -float("inf")
    while not stop.is_set():
        for entry in session.registry.entries():
            socket = entry["socket"]
            key = (entry["pid"], entry.get("pid_start"), socket, tuple(entry.get("socket_identity") or ()))
            if key not in recordings:
                directory = session.run_dir / "native-recording" / f'{records.slug(Path(socket).stem, 48)}-{entry["pid"]}'
                recordings[key] = EndpointRecording(directory)
            recording = recordings[key]
            now = time.monotonic()
            if getattr(session, "tripwires", False) and key not in tripwire_attached and owns_endpoint(entry):
                if (
                    _best_effort_attach_tripwires(
                        socket,
                        session.tripwire_dir,
                        session.instance,
                        log=session.log,
                        pid=entry.get("pid"),
                    )
                    is not None
                ):
                    tripwire_attached.add(key)
            if stop.is_set() or now < recording.next_poll:
                continue
            if not owns_endpoint(entry):
                recording.next_poll = now + evidence.SAMPLE_INTERVAL
                continue
            try:
                index = recording.observe(evidence.connect(socket), now)
                recording.next_poll = now + evidence.SAMPLE_INTERVAL
                recording.failures, recording.last_error = 0, None
                if index is None:
                    continue

                def index_sample(record):
                    record.setdefault("native_samples", {})[socket] = index
                    primary = record.get("recording", {})
                    if not primary or primary.get("path") == index["path"]:
                        record["recording"] = index

                if not stop.is_set():
                    records.update(session.instance, index_sample)
            except (OSError, ValueError, RuntimeError, ImportError) as error:
                recording.failures += 1
                recording.next_poll = now + min(evidence.SAMPLE_INTERVAL, 2 ** min(recording.failures - 1, 5))
                # Drivers often close their socket immediately before outer teardown.
                if (not stop.is_set() and (recording.failures > 1 or not isinstance(error, ConnectionError))
                        and recording.last_error != str(error) and owns_endpoint(entry)):
                    session.log(f"native recording sample unavailable: {error}")
                    recording.last_error = str(error)
        now = time.monotonic()
        if getattr(session, "tripwires", False) and not stop.is_set() and (now - last_tripwire_sync >= 2.0):
            last_tripwire_sync = now
            sync_tripwire_hits(session.record_id, session.tripwire_dir, enabled=session.tripwires)
        stop.wait(1)


def owner_ancestor(pid: int) -> bool:
    ancestor = os.getppid()
    for _ in range(24):
        if ancestor == pid:
            return True
        if ancestor <= 1:
            break
        try:
            result = subprocess.run(["/bin/ps", "-p", str(ancestor), "-o", "ppid="],
                                    capture_output=True, text=True, timeout=1, check=True)
            ancestor = int(result.stdout.strip())
        except (OSError, ValueError, subprocess.SubprocessError):
            break
    return False


def owner_context() -> tuple[dict, Registry]:
    session_id = os.environ.get(RECORD_ENV) or os.environ.get(INSTANCE_ENV, "")
    path = os.environ.get(REGISTRY_ENV)
    if not re.fullmatch(r"[a-z0-9_.-]{1,80}", session_id) or ".." in session_id or not path:
        raise ValueError("run this command inside the owning native_session.py run driver")
    record = records.load(session_id)
    if (not record or record.get("state") != "running" or not owner_ancestor(record.get("pid"))
            or Path(path).resolve() != Path(record["run_dir"], "owned_pids.jsonl").resolve()):
        raise ValueError("inherited registry does not identify an active owning native session")
    return record, Registry(Path(path))


def cmd_progress(args) -> int:
    try:
        record, _ = owner_context()
        step = args.step.strip()
        if not step or len(step) > 200:
            raise ValueError("progress step must contain 1–200 characters")
        if args.recording and not args.recording.resolve().is_relative_to(Path(record["run_dir"])):
            raise ValueError("recording path must be inside the owning run directory")
        records.set_progress(record["id"], step)
        if args.recording:
            records.set_recording(record["id"], args.recording, kind="owner_recording")
    except (OSError, ValueError) as error:
        print(f"progress: {error}", file=sys.stderr)
        return 1
    return 0


def cmd_bookmark(args) -> int:
    try:
        record, registry = owner_context()
        selected = os.environ.get("MESEN2_SOCKET_PATH")
        endpoints = {entry["socket"]: entry for entry in registry.entries()
                     if (not selected or entry["socket"] == selected) and owns_endpoint(entry)}
        if len(endpoints) != 1:
            raise ValueError("select exactly one live owned Mesen with MESEN2_SOCKET_PATH")
        socket, entry = next(iter(endpoints.items()))
        binary = records.binary_of(entry["pid"])
        if not binary or not Path(binary).is_file():
            raise ValueError("could not verify the owned Mesen executable")
        endpoint = {"binary": binary, "runtime": records.runtime_of(binary)}
        manifest = evidence.bookmark(
            evidence.connect(socket), Path(record["run_dir"]) / "bookmarks",
            name=args.name, provenance=args.provenance, session=record, endpoint=endpoint,
            at=_now(), still_owned=lambda: owns_endpoint(entry), rom_path=args.rom,
        )
        records.add_bookmark(record["id"], args.name, args.provenance, manifest)
    except (OSError, ValueError, RuntimeError, ImportError) as error:
        print(f"bookmark: {error}", file=sys.stderr)
        return 1
    print(manifest)
    return 0


DEFAULT_FARM_HOST = os.environ.get("OOS_FARM_DEFAULT_HOST", "mm")


def _load_farm_module(farm=None):
    if farm is not None:
        return farm
    spec = importlib.util.spec_from_file_location("oos_farm", REPO / "Scripts" / "Farm" / "farm.py")
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def pick_farm_host(preferred_host: str = DEFAULT_FARM_HOST, farm=None) -> tuple[str, int, int] | None:
    """Return (host_name, free_slots, total_slots) for a reachable farm host with free slots."""
    farm_mod = _load_farm_module(farm)
    all_hosts = farm_mod.hosts()
    candidates: list[tuple[str, dict]] = []
    if preferred_host and preferred_host != "auto":
        if preferred_host in all_hosts:
            candidates.append((preferred_host, all_hosts[preferred_host]))
    else:
        candidates.extend(all_hosts.items())
    best: tuple[str, int, int] | None = None
    for name, host in candidates:
        status = farm_mod.host_status(host)
        if not status:
            continue
        slots = status.get("slots") or []
        idle = sum(1 for slot in slots if not slot.get("busy"))
        if idle > 0 and (best is None or idle > best[1]):
            best = (name, idle, len(slots))
    return best


def build_farm_submit_argv(
    *,
    host: str,
    owner: str,
    purpose: str,
    run_dir: str | Path,
    rom: str | Path,
    command: list[str],
    deadline: float = 600,
    files: list[str] | None = None,
    battery: str | None = None,
    bookmark: str | None = None,
) -> list[str]:
    argv = [
        sys.executable,
        str(REPO / "Scripts" / "Farm" / "farm.py"),
        "submit",
        "--host", host,
        "--owner", owner,
        "--purpose", purpose,
        "--rom", str(rom),
        "--deadline", str(int(deadline)),
        "--run-dir", str(run_dir),
    ]
    if battery:
        argv += ["--battery", str(battery)]
    if bookmark:
        argv += ["--bookmark", str(bookmark)]
    for path in files or []:
        argv += ["--file", str(path)]
    argv += ["--", *command]
    return argv


def farm_hint_line(owner: str, purpose: str, farm=None) -> str | None:
    """One log line naming farm hosts with free slots, or None when none are free."""
    farm_mod = _load_farm_module(farm)
    free = []
    for name, host in farm_mod.hosts().items():
        status = farm_mod.host_status(host)
        if not status:
            continue
        slots = status.get("slots") or []
        idle = sum(1 for slot in slots if not slot.get("busy"))
        if idle:
            free.append(f"{name} {idle}/{len(slots)} free")
    if not free:
        return None
    return (f"local Mesen lane busy; farm has {', '.join(free)}. A driver that takes {{socket}} and {{rom}} "
            f"can run there now: Scripts/Farm/farm.py submit --host {DEFAULT_FARM_HOST} --owner {owner} "
            f"--purpose {purpose!r} --rom ROM [--file DRIVER] -- python3 {{inputs}}/DRIVER {{socket}} {{out}}")


class NativeSession:
    def __init__(self, owner: str, purpose: str, run_dir, deadline: float = 600.0,
                 wait: float = 3600.0, poll: float = 10.0, term_wait: float = TERM_WAIT,
                 lane: str = "mesen", max_run: float | None = None, tripwires: bool | None = None,
                 fail_on_ppu_transfer: bool | None = None):
        self.instance = records.new_session_id(owner, purpose)
        self.owner, self.purpose = owner, purpose
        self.run_dir = Path(run_dir)
        self.deadline, self.wait, self.poll, self.term_wait = deadline, wait, poll, term_wait
        self.lane = _effective_lane(lane)
        inherited = os.environ.get(REGISTRY_ENV)
        self.nested = inherited is not None
        if self.nested and os.environ.get(LANE_ENV) == "lakesnes":
            self.lane = "lakesnes"
        # Tripwires attach automatically to Mesen runs unless explicitly opted out.
        if tripwires is None:
            self.tripwires = _tripwires_enabled()
        else:
            self.tripwires = bool(tripwires)
        if self.lane == "lakesnes":
            self.tripwires = False
        if fail_on_ppu_transfer is None:
            self.fail_on_ppu_transfer = os.environ.get(FAIL_ON_PPU_TRANSFER_ENV, "1") != "0"
        else:
            self.fail_on_ppu_transfer = bool(fail_on_ppu_transfer)
        self.ppu_transfer_hits: list[dict] = []
        inherited_tw_dir = os.environ.get(TRIPWIRE_DIR_ENV) if self.nested else None
        self.tripwire_dir = Path(inherited_tw_dir) if inherited_tw_dir else self.run_dir.resolve() / "tripwires"
        # The wrapper that takes the mesen lock enforces the lane's run cap on its own run.
        self.cap_note = None
        if not self.nested:
            self.deadline, self.cap_note = heavy_lock.run_cap(lane, self.deadline, max_run)
        # Nested sessions report their Mesens into the parent's record.
        self.record_id = (os.environ.get(RECORD_ENV) or os.environ.get(INSTANCE_ENV, self.instance)
                          if self.nested else self.instance)
        self.exit_code: int | None = None
        self.registry = Registry(Path(inherited) if inherited else self.run_dir / "owned_pids.jsonl")
        self.log_path = self.run_dir / "session.log"
        self.token: str | None = None
        self.teardown_result: dict | None = None
        self.group_clean = True
        self._sample_stop = threading.Event()
        self._sampler = None
        self._launches = 0
        self._saved_handlers: dict = {}
        self._deferred: list[int] = []
        self._closed = False
        self._farm_hinted = False

    def log(self, message: str) -> None:
        line = f"{_now()} [{self.instance}] {message}"
        self.run_dir.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
        print(line, file=sys.stderr, flush=True)

    def _lock_log(self, message: str) -> None:
        """Lock-wait log. On the first "lock busy" of a Mesen lane, report idle farm
        slots once (on 2026-11-26, 60 of 148 failed runs first queued here while
        all 14 farm slots were idle). OOS_FARM_HINT=0 turns the check off."""
        self.log(message)
        if (message == "lock busy" and self.lane == "mesen" and not self._farm_hinted
                and os.getenv("OOS_FARM_HINT", "1") != "0"):
            self._farm_hinted = True
            threading.Thread(target=self._farm_hint, name="farm-hint", daemon=True).start()

    def _farm_hint(self) -> None:
        try:
            line = farm_hint_line(self.owner, self.purpose)
        except Exception as error:  # noqa: BLE001 - a hint must never break the wait
            line = f"farm hint unavailable: {type(error).__name__}"
        if line:
            self.log(line)

    def _raise_for(self, signum, _frame):
        raise SessionInterrupted(f"signal {signal.Signals(signum).name}", 128 + signum)

    def _raise_deadline(self, _signum, _frame):
        raise SessionInterrupted(f"deadline {self.deadline:g}s", 124)

    def _defer(self, signum, _frame):
        self._deferred.append(signum)

    def defer_cancels(self) -> None:
        """From here on a cancel signal is recorded, not raised, so cleanup
        cannot be cut short by a second Ctrl-C or SIGTERM."""
        for sig in CANCEL_SIGNALS:
            signal.signal(sig, self._defer)

    def __enter__(self):
        if threading.current_thread() is not threading.main_thread():
            raise RuntimeError("NativeSession needs the main thread for its signal handlers")
        self.log(f"start: owner {self.owner}, purpose {self.purpose}, pid {os.getpid()}, "
                 f"lane {self.lane}, deadline {self.deadline:g}s, registry {self.registry.path}"
                 + (" (nested; the parent session holds the lock)" if self.nested else ""))
        if self.cap_note:
            self.log(self.cap_note)
        if not self.nested:
            records.start(self.instance, owner=self.owner, purpose=self.purpose, lane=self.lane,
                          run_dir=self.run_dir, deadline=self.deadline, pid=os.getpid())
        for sig in CANCEL_SIGNALS:
            self._saved_handlers[sig] = signal.signal(sig, self._raise_for)
        self._saved_handlers[signal.SIGALRM] = signal.signal(signal.SIGALRM, self._raise_deadline)
        try:
            if not self.nested:
                try:
                    self.token = heavy_lock.acquire(self.owner, f"{self.purpose} [{self.instance}]",
                                                    pid=os.getpid(), wait=self.wait, poll=self.poll,
                                                    log=self._lock_log, lane=self.lane,
                                                    session=self.instance,
                                                    max_run=self.deadline if self.deadline > 0 else None)
                except heavy_lock.InsufficientDiskSpaceError as exc:
                    self.log(str(exc))
                    raise SessionInterrupted(str(exc), heavy_lock.DISK_EXIT_CODE) from exc
                if self.token is None:
                    raise SessionInterrupted(f"{self.lane} lock not free before the wait ran out", 3)
                self.log(f"{self.lane} lock acquired")
                records.set_state(self.instance, "running")
                if self.lane != "lakesnes":
                    sync_tripwire_hits(self.instance, self.tripwire_dir, enabled=self.tripwires)
                if self.lane == "mesen" and os.getenv("OOS_NATIVE_RECORD", "1") != "0":
                    self._sampler = threading.Thread(target=record_samples, args=(self, self._sample_stop),
                                                     name="native-recording", daemon=True)
                    self._sampler.start()
            if self.deadline > 0:
                signal.setitimer(signal.ITIMER_REAL, self.deadline)
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, exc_type, exc, tb):
        if isinstance(exc, SessionInterrupted):
            self.log(f"interrupted: {exc.reason}")
            self._final_state = "interrupted"
        elif exc is not None:
            self.log(f"error: {exc_type.__name__}: {exc}")
            self._final_state = "failed"
        self.close()
        if exc is None and self._deferred:
            signum = self._deferred[0]
            raise SessionInterrupted(f"signal {signal.Signals(signum).name} during teardown", 128 + signum)
        if exc is None and not self.teardown_result["clean"]:
            raise CleanupError(f"native teardown incomplete; see {self.log_path}")
        return False

    def launch_mesen(self, rom, home=None, launcher_args=(), env=None, timeout: float = 40.0):
        """Start a headless Mesen through the shared launcher and register it.
        Returns (pid, socket)."""
        if self.lane == "lakesnes" or os.environ.get(LANE_ENV) == "lakesnes":
            raise LaunchError("Mesen launch is refused under the lakesnes lane (use --lane mesen)")
        self._launches += 1
        name = f"{self.instance}-{self._launches}"
        socket = Path(f"/tmp/mesen2-{name}.sock")
        cmd = ["bash", str(LAUNCHER), "--headless", "--no-register", "--instance", name,
               "--socket", str(socket), "--rom", str(rom), *launcher_args]
        if home is not None:
            cmd += ["--home", str(home)]
        launch_env = dict(os.environ if env is None else env)
        launch_env.pop(REGISTRY_ENV, None)
        if home is None:
            launch_env[RUN_DIR_ENV] = str(self.run_dir.resolve())
        launch_env["OOS_NATIVE_SESSION_OWNER_PID"] = str(os.getpid())
        launch_env[RECORD_ENV] = self.record_id  # rom_guard.py reads the owner from this record
        launch_env[TRIPWIRES_ENV] = "1" if self.tripwires else "0"
        launch_env[TRIPWIRE_DIR_ENV] = str(self.tripwire_dir)
        since = time.time()
        with (self.run_dir / f"launch-{self._launches}.log").open("w") as out:
            subprocess.run(cmd, cwd=REPO, stdout=out, stderr=out, check=True, timeout=timeout,
                           env=launch_env)
        return self.register(socket, since=since, timeout=timeout), socket

    def register(self, socket, since: float, timeout: float = 40.0) -> int:
        try:
            pid = register(self.registry, Path(socket), since, timeout, self.instance)
        except LaunchError as error:
            self.log(f"register failed: {error}. Kept as pending; teardown checks it again.")
            raise
        self.log(f"registered pid {pid} ({socket})")
        self._record_mesen(pid, socket)
        if self.tripwires and self.lane != "lakesnes":
            _best_effort_attach_tripwires(
                socket, self.tripwire_dir, self.instance, log=self.log, pid=pid
            )
        return pid

    def _record_mesen(self, pid: int, socket) -> None:
        entry = records.add_mesen(self.record_id, pid, str(socket), f"{self.owner} · {self.purpose}")
        self.log(f"session {self.record_id}: emulator runtime {entry['runtime']}"
                 + (", on the Probes page" if entry["spectator"] else ""))

    def close(self) -> None:
        """Teardown. Safe to call twice; cancel signals are deferred meanwhile."""
        if self._closed:
            return
        self._closed = True
        signal.setitimer(signal.ITIMER_REAL, 0)
        self.defer_cancels()
        self._sample_stop.set()
        if self._sampler:
            self._sampler.join(timeout=3.5)
        try:
            instance = self.instance if self.nested else None
            unresolved = resolve_pending(self.registry, log=self.log, instance=instance)
            entries = [entry for entry in self.registry.entries()
                       if instance is None or entry.get("instance") == instance]
            result = stop_owned(entries, log=self.log, term_wait=self.term_wait)
            clean = not (result["running"] or unresolved) and self.group_clean
            if self.nested:
                lock = "lock held by the parent session"
            elif self.token is None:
                lock = "lock not held"
            elif not clean:
                lock = "lock kept"
            else:
                try:
                    released = heavy_lock.release(self.token, lane=self.lane)
                except OSError as error:
                    self.log(f"lock release failed: {error}")
                    released = False
                lock = "lock released" if released else "lock release refused"
            self.teardown_result = dict(result, lock=lock, unresolved=unresolved,
                                        clean=clean and lock != "lock release refused")
            if not result["running"]:
                trimmed = records.trim_homes(self.run_dir)
                if trimmed:
                    self.log(f"trimmed {trimmed // (1 << 20)} MiB of runtime libraries from profiles")
            if self.lane != "lakesnes" and self.tripwires:
                if not self.nested:
                    finalize_tripwire_summaries(self.tripwire_dir)
                hits = sync_tripwire_hits(self.record_id, self.tripwire_dir, enabled=self.tripwires)
                if hits:
                    rule_counts: dict[str, int] = {}
                    for h in hits:
                        rname = str(h.get("rule") or "unknown")
                        rule_counts[rname] = rule_counts.get(rname, 0) + 1
                    breakdown = ", ".join(f"{k}={v}" for k, v in sorted(rule_counts.items()))
                    self.log(f"tripwires: recorded {len(hits)} hit(s) [{breakdown}] in {self.tripwire_dir}")
                    self.ppu_transfer_hits = [
                        h for h in hits if h.get("rule") in PPU_TRANSFER_TRIPWIRE_RULES
                    ]
                    if self.ppu_transfer_hits:
                        ppu_bad = [
                            f"{r}={rule_counts[r]}"
                            for r in sorted(PPU_TRANSFER_TRIPWIRE_RULES)
                            if rule_counts.get(r)
                        ]
                        self.log(
                            f"[PPU-TRANSFER ALERT] Live black-line/VRAM transfer violation(s) detected: "
                            f"{', '.join(ppu_bad)} (see {self.tripwire_dir / 'tripwires.jsonl'})"
                        )
                        if self.fail_on_ppu_transfer and self.exit_code in (None, 0):
                            self.exit_code = PPU_TRANSFER_EXIT_CODE
                            self._final_state = "failed"
                            self.log(
                                f"[PPU-TRANSFER FAIL] Failing session with exit {PPU_TRANSFER_EXIT_CODE} "
                                f"(pass --allow-ppu-transfer-violations or OOS_FAIL_ON_PPU_TRANSFER=0 to override)"
                            )
            if not self.nested:
                state = getattr(self, "_final_state", None)
                if state is None:
                    state = "done" if self.exit_code in (None, 0) else "failed"
                if not self.teardown_result["clean"]:
                    state = "cleanup-failed"
                records.finish(self.instance, state,
                               {k: self.teardown_result[k] for k in ("stopped", "gone", "running", "lock", "clean")
                                if k in self.teardown_result}, self.exit_code)
            extra = []
            if result["gone"]:
                extra.append(f"{result['gone']} already exited")
            if result["reused"]:
                extra.append(f"{result['reused']} reused, not stopped")
            if result["running"]:
                extra.append(f"{len(result['running'])} STILL RUNNING {result['running']}")
            if unresolved:
                extra.append(f"{len(unresolved)} unresolved launches")
            if not self.group_clean:
                extra.append("command group cleanup unverified")
            self.log(f"teardown: stopped {result['stopped']} pids, {lock}"
                     + (f" ({'; '.join(extra)})" if extra else ""))
        finally:
            for sig, handler in self._saved_handlers.items():
                signal.signal(sig, handler)


def _wait_for_command_exit(pid: int) -> None:
    """Observe exit while retaining the child PID until group cleanup."""
    if all(hasattr(os, name) for name in ("waitid", "P_PID", "WEXITED", "WNOWAIT")):
        os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT)
        return

    # Older Python builds omit waitid. A child we have not reaped remains
    # visible as a zombie, which a per-PID status check can observe.
    while True:
        out = subprocess.run(["/bin/ps", "-p", str(pid), "-o", "stat="],
                             capture_output=True, text=True, check=True, timeout=2)
        if out.stdout.strip().startswith("Z"):
            return
        time.sleep(0.25)


def _live_group_members(pgid: int) -> list[int]:
    """Snapshot live members of the group without reading process arguments."""
    out = subprocess.run(["/bin/ps", "-axo", "pid=,pgid=,stat="],
                         capture_output=True, text=True, check=True, timeout=2)
    live = []
    for line in out.stdout.splitlines():
        pid, group, state = line.split()
        if int(group) == pgid and not state.startswith("Z"):
            live.append(int(pid))
    return live


def _stop_group(child: subprocess.Popen, log) -> bool:
    """Drain the command group while the unreaped child reserves its ID."""
    pgid = child.pid
    try:
        for sig, wait in ((signal.SIGTERM, GROUP_WAIT), (signal.SIGKILL, 5.0)):
            if not _live_group_members(pgid):
                return True
            try:
                os.killpg(pgid, sig)
            except ProcessLookupError:
                pass
            end = time.monotonic() + wait
            while live := _live_group_members(pgid):
                if time.monotonic() >= end:
                    log(f"command group {pgid} still running after "
                        f"{signal.Signals(sig).name}: {live}")
                    break
                time.sleep(0.1)
            else:
                return True
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        log(f"command group {pgid}: cleanup could not be verified: {error}")
    return False


def cmd_farm_route(args, farm=None) -> int:
    """Report whether a headless mesen job should route to farm or run locally."""
    preferred = args.host or DEFAULT_FARM_HOST
    picked = pick_farm_host(preferred, farm=farm)
    q = heavy_lock.queue_status("mesen")
    local_busy = bool(q.get("holders"))
    payload = {
        "route": "farm" if picked else "local",
        "preferred_host": preferred,
        "selected_host": picked[0] if picked else None,
        "free_slots": picked[1] if picked else 0,
        "total_slots": picked[2] if picked else 0,
        "local_mesen_busy": local_busy,
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        if picked:
            print(f"route=farm host={picked[0]} ({picked[1]}/{picked[2]} free, local_busy={local_busy})")
        else:
            print(f"route=local (farm {preferred} unavailable/full, local_busy={local_busy})")
    return 0


def cmd_run(args, farm=None, runner=None) -> int:
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        print("run: give the command after --", file=sys.stderr)
        return 2
    # Farm-first routing when --farm-rom is supplied (and --local is not forced).
    if getattr(args, "farm_rom", None) and not getattr(args, "local", False) and args.lane == "mesen":
        preferred = getattr(args, "farm_host", None) or DEFAULT_FARM_HOST
        picked = pick_farm_host(preferred, farm=farm)
        if picked is not None:
            host_name, free_slots, total_slots = picked
            print(
                f"native_session: farm-first routing to {host_name} ({free_slots}/{total_slots} free); "
                f"pass --local to force local Mesen lane",
                file=sys.stderr,
            )
            submit_argv = build_farm_submit_argv(
                host=host_name,
                owner=args.owner,
                purpose=args.purpose,
                run_dir=args.run_dir,
                rom=args.farm_rom,
                command=command,
                deadline=args.deadline,
                files=getattr(args, "farm_file", None),
                battery=getattr(args, "farm_battery", None),
                bookmark=getattr(args, "farm_bookmark", None),
            )
            run_fn = runner or (lambda cmd: subprocess.run(cmd).returncode)
            return int(run_fn(submit_argv))
        if getattr(args, "farm_only", False):
            print(
                f"native_session: farm host {preferred!r} has no free slots and --farm-only was set",
                file=sys.stderr,
            )
            return 3
        print(
            f"native_session: farm host {preferred!r} unavailable/full; falling back to local mesen lane",
            file=sys.stderr,
        )
    session = NativeSession(args.owner, args.purpose, args.run_dir, deadline=args.deadline,
                            wait=args.wait, poll=args.poll, lane=args.lane, max_run=args.max_run,
                            tripwires=not getattr(args, "no_tripwires", False),
                            fail_on_ppu_transfer=not getattr(args, "allow_ppu_transfer_violations", False))
    code = None
    try:
        with session:
            env = dict(os.environ, **{REGISTRY_ENV: str(session.registry.path),
                                      INSTANCE_ENV: session.instance,
                                      RECORD_ENV: session.record_id,
                                      LANE_ENV: session.lane,
                                      RUN_DIR_ENV: str(session.run_dir.resolve()),
                                      TRIPWIRES_ENV: "1" if session.tripwires else "0",
                                      TRIPWIRE_DIR_ENV: str(session.tripwire_dir),
                                      "OOS_NATIVE_SESSION_OWNER_PID": str(os.getpid())})
            if session.lane == "lakesnes":
                inherited_log = env.get("OOS_LAKESNES_INPUT_LOG") if session.nested else None
                input_log = (Path(inherited_log) if inherited_log
                             else session.run_dir.resolve() / f"{session.instance}.inputs.jsonl")
                env["OOS_LAKESNES_INPUT_LOG"] = str(input_log)
            child = subprocess.Popen(command, env=env, start_new_session=True)
            try:
                session.log(f"command started: pid {child.pid}")
                _wait_for_command_exit(child.pid)
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
                session.defer_cancels()
                session.group_clean = _stop_group(child, session.log)
                code = child.poll()
                session.exit_code = code
            if session.lane == "lakesnes":
                if input_log.is_file():
                    session.log(f"LakeSnes runtime inputs: {input_log}")
                else:
                    session.log("LakeSnes runtime inputs unrecorded by this driver")
            session.log(f"command exited: {code}")
        if session.lane == "lakesnes" and not inherited_log and input_log.is_file():
            with input_log.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({"event": "command_exit", "code": code}) + "\n")
        if code == 0 and session.fail_on_ppu_transfer and session.ppu_transfer_hits:
            return PPU_TRANSFER_EXIT_CODE
        return code
    except CleanupError:
        return code or 1
    except SessionInterrupted as interrupted:
        return interrupted.exit_code


def cmd_check_inputs(args) -> int:
    """Check the runtime observations from a completed LakeSnes command."""
    try:
        with args.rom.open("rb") as rom:
            digest = hashlib.sha256()
            while chunk := rom.read(65536):
                digest.update(chunk)
            expected = digest.hexdigest()
        consoles = set()
        complete = False
        matched = True
        with args.log.open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                event = row["event"]
                if complete:
                    raise ValueError("Unexpected data after command exit")
                if event == "command_exit":
                    if row["code"] != 0:
                        raise ValueError(f"Producer exited with {row['code']}")
                    complete = True
                    continue
                console = row["runtime"]
                if event == "rom":
                    consoles.add(console)
                    print(f"{console} loaded ROM {row['sha256']}")
                    if row["sha256"] != expected:
                        print(f"ROM mismatch: {args.rom} is {expected}", file=sys.stderr)
                        matched = False
                elif console not in consoles:
                    raise ValueError("Missing ROM load for runtime")
                elif event in ("seed", "first_reload"):
                    print(f"{console} {event} {row['kind']} {row['sha256']} at frame {row['frame']}")
                elif event in ("first_wram_write", "first_hp_write"):
                    print(f"{console} {event} ${row['address']:06X} = {row['value']} "
                          f"({row['width']} byte(s), frame {row['frame']})")
                    if args.no_wram_writes:
                        matched = False
                else:
                    raise ValueError(f"Unknown LakeSnes input event {event!r}")
        if not consoles or not complete:
            raise ValueError("No completed LakeSnes runtime input log")
        return 0 if matched else 1
    except (OSError, KeyError, ValueError, TypeError) as error:
        print(f"check-inputs: {error}", file=sys.stderr)
        return 1


def cmd_register(args) -> int:
    if os.environ.get(LANE_ENV) == "lakesnes":
        print("register refused: Mesen registration is not allowed under the lakesnes lane",
              file=sys.stderr)
        return 1
    instance = os.environ.get(INSTANCE_ENV, "unknown")
    since = args.since if args.since is not None else time.time() - args.timeout
    try:
        pid = register(Registry(args.registry), Path(args.socket), since, args.timeout, instance)
    except LaunchError as error:
        print(f"register failed: {error}", file=sys.stderr)
        return 1
    if instance != "unknown":
        record_id = os.environ.get(RECORD_ENV) or instance
        record = records.load(record_id)
        if record and record.get("state") in records.ACTIVE_STATES:
            label = f"{record['owner']} · {record.get('purpose', '')}".strip(" ·")
            records.add_mesen(record_id, pid, str(args.socket), label)
    if _tripwires_enabled():
        tw_dir = Path(os.environ.get(TRIPWIRE_DIR_ENV) or (Path(args.registry).resolve().parent / "tripwires"))
        _best_effort_attach_tripwires(args.socket, tw_dir, instance, pid=pid)
    print(pid)
    return 0


def cmd_list(args) -> int:
    rows = records.records(include_old_hours=args.hours)
    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    if not rows:
        print(f"no sessions in {records.records_dir()} (last {args.hours:g} h)")
        return 0
    for r in rows:
        mesens = r.get("mesens", [])
        runtime = mesens[-1].get("runtime", "") if mesens else ""
        print(f"{r.get('shown_state', '?'):14} {r['id']:62} {r.get('host', ''):12} "
              f"{len(mesens)} mesen  {runtime}")
    return 0


def cmd_queue(args) -> int:
    result = heavy_lock.queue_status(args.lane)
    print(json.dumps(result, indent=2) if args.json else heavy_lock.format_queue(result))
    return 0


def cmd_gc(args) -> int:
    result = records.gc(apply=args.apply)
    print(json.dumps(result, indent=2))
    if not args.apply and (result["stale_endpoints"] or result["orphaned_sessions"]):
        print("dry run; add --apply to remove stale status/socket files and mark orphaned records",
              file=sys.stderr)
    return 0


def _owner_key(name) -> str:
    return " ".join(str(name or "").split()).casefold()


def foreign_entries(entries: list[dict], caller: str | None) -> list[tuple[dict, str]]:
    """Entries whose session record names an owner other than `caller`.
    An entry with no record (or a record without an owner) is not foreign.
    An unknown caller matches no recorded owner."""
    out = []
    for entry in entries:
        instance = entry.get("instance")
        record = records.load(instance) if instance and instance != "unknown" else None
        owner = (record or {}).get("owner")
        if owner and _owner_key(owner) != _owner_key(caller):
            out.append((entry, owner))
    return out


def cmd_teardown(args) -> int:
    def log(message):
        print(message, file=sys.stderr)
    registry = Registry(args.registry)
    caller = args.owner or os.environ.get("AGENT_NAME")
    entries = registry.entries()
    foreign = foreign_entries(entries + registry.pending(), caller)
    if foreign:
        owners = sorted({owner for _, owner in foreign})
        if not args.force_owner or not args.force_owner.strip():
            log(f"teardown refused: {args.registry} belongs to {', '.join(owners)}, "
                f"caller is {caller or 'unknown (set --owner or AGENT_NAME)'}; "
                "pass --force-owner REASON to stop another owner's run")
            return 2
        log(f"teardown --force-owner by {caller or 'unknown'} over {', '.join(owners)}: "
            f"{args.force_owner.strip()}")
    unresolved = resolve_pending(registry, log=log)
    result = stop_owned(registry.entries(), log=log)
    print(f"teardown: stopped {result['stopped']} pids ({result['gone']} already exited, "
          f"{result['reused']} reused, {len(result['running'])} still running, "
          f"{len(unresolved)} unresolved launches)")
    return 1 if result["running"] or unresolved else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--owner", required=True)
    r.add_argument("--purpose", required=True)
    r.add_argument("--run-dir", required=True)
    r.add_argument("--deadline", type=float, default=600)
    r.add_argument("--wait", type=float, default=3600)
    r.add_argument("--poll", type=float, default=10)
    r.add_argument("--lane", choices=heavy_lock.LANES, default="mesen")
    r.add_argument("--max-run", type=float, metavar="SEC",
                   help=f"raise the mesen run cap ({heavy_lock.MESEN_RUN_CAP}s); logged")
    r.add_argument("--farm-rom", metavar="ROM",
                   help="Route headless mesen runs to the farm first (default host: mm) unless --local is set")
    r.add_argument("--farm-host", default=DEFAULT_FARM_HOST,
                   help=f"Preferred farm host when --farm-rom is set (default {DEFAULT_FARM_HOST})")
    r.add_argument("--farm-file", action="append", default=[], metavar="PATH",
                   help="Extra driver/input file for farm submit (repeatable)")
    r.add_argument("--farm-battery", metavar="SRM", help="Battery .srm for farm submit")
    r.add_argument("--farm-bookmark", metavar="JSON", help="Bookmark manifest for farm submit")
    r.add_argument("--local", action="store_true",
                   help="Force local mesen lane even when --farm-rom is supplied")
    r.add_argument("--farm-only", action="store_true",
                   help="Refuse (exit 3) instead of falling back locally if farm is unavailable")
    r.add_argument("--no-tripwires", action="store_true",
                   help="Disable automatic Scripts/Lua/tripwires.lua attachment for Mesen runs")
    r.add_argument("--allow-ppu-transfer-violations", action="store_true",
                   help="Do not fail `run` with exit 4 when midframe_forced_blank or active_display_ppu_* tripwires fire")
    r.add_argument("command", nargs=argparse.REMAINDER)
    g = sub.add_parser("register")
    g.add_argument("--registry", required=True)
    g.add_argument("--socket", required=True)
    g.add_argument("--since", type=float)
    g.add_argument("--timeout", type=float, default=30)
    t = sub.add_parser("teardown")
    t.add_argument("--registry", required=True)
    t.add_argument("--owner", help="Caller's owner name (default $AGENT_NAME)")
    t.add_argument("--force-owner", metavar="REASON",
                   help="Stop a run recorded under another owner; REASON is logged")
    ls = sub.add_parser("list", help="Active sessions plus those started in the last --hours")
    ls.add_argument("--hours", type=float, default=24)
    ls.add_argument("--json", action="store_true")
    progress = sub.add_parser("progress", help="Update the inherited owned session record")
    progress.add_argument("--step", required=True)
    progress.add_argument("--recording", type=Path)
    bookmark = sub.add_parser("bookmark", help="Save a scene from the paused owned Mesen")
    bookmark.add_argument("name")
    bookmark.add_argument("--provenance", choices=evidence.PROVENANCE, default="unknown")
    bookmark.add_argument("--rom", type=Path, help="Verify the live ROM hash against this local ROM file")
    check = sub.add_parser("check-inputs", help="Compare a LakeSnes session's observed inputs with a ROM")
    check.add_argument("log", type=Path, help="The *.inputs.jsonl named in session.log")
    check.add_argument("--rom", type=Path, required=True, help="Cartridge named in the claim or report")
    check.add_argument("--no-wram-writes", action="store_true", help="Fail on any observed driver WRAM write")
    q = sub.add_parser("queue", help="Lane holders and the waiting line, in order")
    q.add_argument("--lane", choices=heavy_lock.LANES, default="mesen")
    q.add_argument("--json", action="store_true")
    fr = sub.add_parser("farm-route", help="Check whether a headless mesen job should route to farm or local")
    fr.add_argument("--host", default=DEFAULT_FARM_HOST)
    fr.add_argument("--json", action="store_true")
    gc = sub.add_parser("gc", help="Find stale Mesen status/socket files and orphaned session records")
    gc.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    return {"run": cmd_run, "check-inputs": cmd_check_inputs, "register": cmd_register, "teardown": cmd_teardown,
            "list": cmd_list, "gc": cmd_gc, "queue": cmd_queue, "farm-route": cmd_farm_route,
            "progress": cmd_progress, "bookmark": cmd_bookmark}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
