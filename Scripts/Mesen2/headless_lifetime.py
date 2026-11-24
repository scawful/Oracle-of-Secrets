"""Supervise one headless Mesen child for the lifetime of its private endpoint."""

import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
import time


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
