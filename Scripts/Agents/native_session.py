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
                        [--deadline SEC] [--wait SEC] -- CMD [ARG...]
      Runs CMD in its own process group inside one session. Each Mesen that
      Scripts/Mesen2/mesen2_launch_instance.sh starts under CMD registers
      itself (the launcher sees OOS_NATIVE_SESSION_REGISTRY). On cancel or
      deadline the wrapper stops CMD's process group first, then the Mesens.
  native_session.py register --registry FILE --socket PATH [--since EPOCH] [--timeout SEC]
  native_session.py teardown --registry FILE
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
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
LAUNCHER = REPO / "Scripts" / "Mesen2" / "mesen2_launch_instance.sh"
REGISTRY_ENV = "OOS_NATIVE_SESSION_REGISTRY"
INSTANCE_ENV = "OOS_NATIVE_SESSION_INSTANCE"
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

    def add(self, entry: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            handle.write(json.dumps(entry) + "\n")
            handle.flush()
            fcntl.flock(handle, fcntl.LOCK_UN)

    def _read(self) -> list[dict]:
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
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


class NativeSession:
    def __init__(self, owner: str, purpose: str, run_dir, deadline: float = 600.0,
                 wait: float = 3600.0, poll: float = 10.0, term_wait: float = TERM_WAIT,
                 lane: str = "mesen"):
        slug = re.sub(r"[^A-Za-z0-9]+", "-", owner).strip("-").lower()[:20] or "agent"
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.instance = f"{slug}-{stamp}-{uuid.uuid4().hex[:8]}"
        self.owner, self.purpose = owner, purpose
        self.run_dir = Path(run_dir)
        self.deadline, self.wait, self.poll, self.term_wait = deadline, wait, poll, term_wait
        self.lane = _effective_lane(lane)
        inherited = os.environ.get(REGISTRY_ENV)
        self.nested = inherited is not None
        self.registry = Registry(Path(inherited) if inherited else self.run_dir / "owned_pids.jsonl")
        self.log_path = self.run_dir / "session.log"
        self.token: str | None = None
        self.teardown_result: dict | None = None
        self.group_clean = True
        self._launches = 0
        self._saved_handlers: dict = {}
        self._deferred: list[int] = []
        self._closed = False

    def log(self, message: str) -> None:
        line = f"{_now()} [{self.instance}] {message}"
        self.run_dir.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
        print(line, file=sys.stderr, flush=True)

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
        for sig in CANCEL_SIGNALS:
            self._saved_handlers[sig] = signal.signal(sig, self._raise_for)
        self._saved_handlers[signal.SIGALRM] = signal.signal(signal.SIGALRM, self._raise_deadline)
        try:
            if not self.nested:
                self.token = heavy_lock.acquire(self.owner, f"{self.purpose} [{self.instance}]",
                                                pid=os.getpid(), wait=self.wait, poll=self.poll,
                                                log=self.log, lane=self.lane)
                if self.token is None:
                    raise SessionInterrupted(f"{self.lane} lock not free before the wait ran out", 3)
                self.log(f"{self.lane} lock acquired")
            if self.deadline > 0:
                signal.setitimer(signal.ITIMER_REAL, self.deadline)
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, exc_type, exc, tb):
        if isinstance(exc, SessionInterrupted):
            self.log(f"interrupted: {exc.reason}")
        elif exc is not None:
            self.log(f"error: {exc_type.__name__}: {exc}")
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
        self._launches += 1
        name = f"{self.instance}-{self._launches}"
        socket = Path(f"/tmp/mesen2-{name}.sock")
        cmd = ["bash", str(LAUNCHER), "--headless", "--no-register", "--instance", name,
               "--socket", str(socket), "--rom", str(rom), *launcher_args]
        if home is not None:
            cmd += ["--home", str(home)]
        launch_env = dict(os.environ if env is None else env)
        launch_env.pop(REGISTRY_ENV, None)
        launch_env["OOS_NATIVE_SESSION_OWNER_PID"] = str(os.getpid())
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
        return pid

    def close(self) -> None:
        """Teardown. Safe to call twice; cancel signals are deferred meanwhile."""
        if self._closed:
            return
        self._closed = True
        signal.setitimer(signal.ITIMER_REAL, 0)
        self.defer_cancels()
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


def cmd_run(args) -> int:
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        print("run: give the command after --", file=sys.stderr)
        return 2
    session = NativeSession(args.owner, args.purpose, args.run_dir, deadline=args.deadline,
                            wait=args.wait, poll=args.poll, lane=args.lane)
    code = None
    try:
        with session:
            env = dict(os.environ, **{REGISTRY_ENV: str(session.registry.path),
                                      INSTANCE_ENV: session.instance,
                                      "OOS_NATIVE_SESSION_OWNER_PID": str(os.getpid())})
            child = subprocess.Popen(command, env=env, start_new_session=True)
            try:
                session.log(f"command started: pid {child.pid}")
                _wait_for_command_exit(child.pid)
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
                session.defer_cancels()
                session.group_clean = _stop_group(child, session.log)
                code = child.poll()
            session.log(f"command exited: {code}")
        return code
    except CleanupError:
        return code or 1
    except SessionInterrupted as interrupted:
        return interrupted.exit_code


def cmd_register(args) -> int:
    instance = os.environ.get(INSTANCE_ENV, "unknown")
    since = args.since if args.since is not None else time.time() - args.timeout
    try:
        pid = register(Registry(args.registry), Path(args.socket), since, args.timeout, instance)
    except LaunchError as error:
        print(f"register failed: {error}", file=sys.stderr)
        return 1
    print(pid)
    return 0


def cmd_teardown(args) -> int:
    registry = Registry(args.registry)
    unresolved = resolve_pending(registry, log=lambda m: print(m, file=sys.stderr))
    result = stop_owned(registry.entries(), log=lambda m: print(m, file=sys.stderr))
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
    r.add_argument("command", nargs=argparse.REMAINDER)
    g = sub.add_parser("register")
    g.add_argument("--registry", required=True)
    g.add_argument("--socket", required=True)
    g.add_argument("--since", type=float)
    g.add_argument("--timeout", type=float, default=30)
    t = sub.add_parser("teardown")
    t.add_argument("--registry", required=True)
    args = ap.parse_args(argv)
    return {"run": cmd_run, "register": cmd_register, "teardown": cmd_teardown}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
