"""Supervise one headless Mesen child for the lifetime of its private endpoint."""

import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import threading
import time
from types import SimpleNamespace


def endpoint_stat(endpoint):
    try:
        return endpoint.lstat()
    except FileNotFoundError:
        return None


def reports_child(endpoint, pid):
    status_path = (endpoint.with_suffix(".status") if endpoint.suffix == ".sock"
                   else Path(str(endpoint) + ".status"))
    try:
        status = json.loads(status_path.read_text())
    except (OSError, ValueError):
        return False
    return (isinstance(status, dict) and status.get("pid") == pid
            and status.get("socketPath") == str(endpoint))



def start_legacy_observer(endpoint, pid, identity):
    """Publish an unwrapped launcher child without acquiring another lane."""
    if (os.getenv("MESEN2_AGENT_ACTIVE") != "1"
            or os.getenv("OOS_NATIVE_SESSION_REGISTRY")
            or "oos-rc-play" in endpoint.name):
        return None
    agent_scripts = str(Path(__file__).resolve().parents[1] / "Agents")
    if agent_scripts not in sys.path:
        sys.path.insert(0, agent_scripts)
    import native_session as native

    owner = os.getenv("MESEN2_AGENT_OWNER") or os.getenv("MESEN2_AGENT_SOURCE") or "agent"
    title = os.getenv("MESEN2_AGENT_TITLE") or endpoint.stem
    session_id = native.records.new_session_id(owner, title)
    directory = native.records.records_dir() / f"{session_id}.artifacts"
    directory.mkdir(parents=True, exist_ok=True)
    entry = {"pid": pid, "pid_start": native.heavy_lock.process_start(pid),
             "socket": str(endpoint), "socket_identity": [identity.st_dev, identity.st_ino]}
    if not entry["pid_start"]:
        return None
    native.records.start(session_id, owner=owner, purpose=title, lane="mesen",
                         run_dir=directory, deadline=0, pid=os.getpid())
    native.records.set_state(session_id, "running", ownership="headless_supervisor",
                             log=os.getenv("OOS_HEADLESS_SUPERVISOR_LOG"))
    native.records.add_mesen(session_id, pid, str(endpoint), f"{owner} · {title}")
    session = SimpleNamespace(instance=session_id, run_dir=directory,
                              registry=SimpleNamespace(entries=lambda: [entry]),
                              log=lambda message: print(message, file=sys.stderr))
    stop = threading.Event()
    thread = None
    if os.getenv("OOS_NATIVE_RECORD", "1") != "0":
        thread = threading.Thread(target=native.record_samples, args=(session, stop), daemon=True)
        thread.start()
    return native.records, session_id, stop, thread


def finish_legacy_observer(observer, child):
    if observer is None:
        return
    records, session_id, stop, thread = observer
    stop.set()
    if thread:
        thread.join(timeout=3.5)
    code = child.poll()
    state = "cleanup-failed" if code is None else "done" if code == 0 else "interrupted"
    records.finish(session_id, state, {"clean": code is not None, "child_pid": child.pid,
                                      "watch_only": True}, code)

def supervise(command, *, startup_timeout=30, interval=1, grace=3):
    home = Path(os.environ["MESEN2_HOME"])
    endpoint = Path(os.environ["MESEN2_SOCKET_PATH"])
    profile = home.stat()
    owner = int(os.environ.get("OOS_NATIVE_SESSION_OWNER_PID", "0"))
    if os.path.lexists(endpoint):
        raise RuntimeError(f"headless endpoint already exists: {endpoint}")
    cancelled = False

    def cancel(signum, frame):
        nonlocal cancelled
        cancelled = True

    signal.signal(signal.SIGTERM, cancel)
    signal.signal(signal.SIGINT, cancel)
    bound = None
    observer = None
    deadline = time.monotonic() + startup_timeout
    child = subprocess.Popen(command, stdout=sys.stderr)
    try:
        while child.poll() is None and not cancelled:
            try:
                if owner:
                    os.kill(owner, 0)
                if not os.path.samestat(profile, home.stat()):
                    break
            except (ProcessLookupError, FileNotFoundError):
                break
            current = endpoint_stat(endpoint)
            if bound is not None:
                if current is None or not os.path.samestat(bound, current):
                    break
            else:
                if current and stat.S_ISSOCK(current.st_mode) and reports_child(endpoint, child.pid):
                    bound = current
                    # This pipe goes only to the launcher, never to Mesen.
                    print(child.pid, flush=True)
                    sys.stdout.close()
                    try:
                        observer = start_legacy_observer(endpoint, child.pid, bound)
                    except Exception as error:
                        print(f"headless observation unavailable: {error}", file=sys.stderr)
                if bound is None and time.monotonic() >= deadline:
                    raise RuntimeError(f"headless startup timed out waiting for {endpoint}")
            time.sleep(interval if bound is not None else 0.05)
        if bound is None:
            raise RuntimeError(f"Mesen exited or lost its owner before binding {endpoint}")
    finally:
        if child.poll() is None:
            current = endpoint_stat(endpoint)
            if bound and current and not os.path.samestat(bound, current):
                # Mesen's graceful shutdown unlinks its socket path unconditionally.
                # The new listener now owns that name.
                child.kill()
            else:
                child.terminate()
            try:
                child.wait(timeout=grace)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        finish_legacy_observer(observer, child)


def main():
    if sys.argv[1] == "--supervise":
        supervise(sys.argv[2:])
        return 0
    log_path, *command = sys.argv[1:]
    with open(log_path, "w") as log:
        supervisor = subprocess.Popen(
            [sys.executable, __file__, "--supervise", *command],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log,
            text=True, start_new_session=True,
            env=dict(os.environ, OOS_HEADLESS_SUPERVISOR_LOG=str(Path(log_path).resolve())),
        )
    with supervisor.stdout as ready:
        pid = ready.readline().strip()
    if not pid.isdecimal():
        supervisor.wait()
        print(f"Headless launch failed. See {log_path}", file=sys.stderr)
        return 1
    print(pid)
    return 0


if __name__ == "__main__":
    sys.exit(main())
