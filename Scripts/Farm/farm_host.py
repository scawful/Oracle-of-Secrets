#!/usr/bin/env python3
"""Oracle test farm: run one emulator job in a slot on this host (stdlib, Python 3.8+).

Deployed by Scripts/Farm/farm.py to <farm>/bin/farm_host.py on each farm host
(default farm folder ~/oos-farm; host settings in <farm>/host.json:
{"mesen": path to the headless Mesen binary, "slots": N, "env": {...}}).

  farm_host.py run-job --staging DIR [--wait SEC]
      DIR holds job.json, inputs/ and receives out/ and result.json.
  farm_host.py status [--json]
      Slot use and the job in each busy slot.

A job takes one slot: an flock on <farm>/slots/slot-N.lock, released by the
kernel when this process dies, so a crashed job can never leave a slot held.
Waiting jobs queue by job.json `priority` (higher first, default 0, -99..99),
then by arrival: each waiter holds an flock on a ticket in <farm>/queue/, and
takes a free slot only when fewer live tickets are ahead of it than slots are
free. Running jobs are never stopped for a higher priority.
The job gets a private profile and socket, a headless Mesen with the job's
battery file, then runs the job's command with {socket} {rom} {inputs} {out}
substituted and MESEN2_SOCKET_PATH / FARM_* in its environment.

Watchdog (every 5 s), first match stops the job:
  exit 126  Mesen exited
  exit 125  stall: no ROMINFO answer for `socket_stall_s`, or the frame counter
            did not move for `stall_s` (job.json, defaults 30 / 120)
  exit 124  deadline (job.json `deadline_s`, default 600)
Otherwise the command's own exit code.

Input cache: job.json `cached` maps an input name to its sha256. The file comes
from <farm>/cache/<sha>, or from staging cache/<sha> (checked, then kept). When
neither has it the job ends with state "cache-miss" before taking a slot, and
farm.py sends it again with the file. The newest CACHE_KEEP files are kept. Teardown always stops the command's
process group and Mesen (TERM, then KILL after 5 s) and removes the socket.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time

FARM = Path(os.environ.get("OOS_FARM_HOME", Path.home() / "oos-farm"))
EXIT_DEADLINE, EXIT_STALL, EXIT_MESEN = 124, 125, 126
CACHE_KEEP = 24
ENGINES = ("mesen", "lakesnes")


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def host_config() -> dict:
    cfg = json.loads((FARM / "host.json").read_text())
    if cfg.get("mesen"):
        cfg["mesen"] = os.path.expanduser(cfg["mesen"])
    if cfg.get("lakesnes_dir"):
        cfg["lakesnes_dir"] = os.path.expanduser(cfg["lakesnes_dir"])
    if cfg.get("lakesnes_python"):
        cfg["lakesnes_python"] = os.path.expanduser(cfg["lakesnes_python"])
    cfg["env"] = {k: os.path.expanduser(v) for k, v in cfg.get("env", {}).items()}
    cfg["lakesnes_env"] = {k: os.path.expanduser(v) for k, v in cfg.get("lakesnes_env", {}).items()}
    return cfg


def pool_dirs(engine: str = "mesen") -> tuple[Path, Path]:
    if engine not in ENGINES:
        raise ValueError(f"unknown engine {engine!r}; expected one of {', '.join(ENGINES)}")
    if engine == "lakesnes":
        return FARM / "slots-lakesnes", FARM / "queue-lakesnes"
    return FARM / "slots", FARM / "queue"


def send(sock_path: str, cmd: dict, timeout: float = 5.0) -> dict:
    payload = {"type": cmd["type"], **{k: str(v) for k, v in cmd.items() if k != "type"}}
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(sock_path)
        s.sendall((json.dumps(payload) + "\n").encode())
        buf = b""
        while b"\n" not in buf:
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
    return json.loads(buf.decode().strip())


def ticket_name(priority: int) -> str:
    # Sorts highest priority first, then oldest first.
    priority = max(-99, min(99, int(priority)))
    return f"{999 - priority:04d}-{time.time_ns():020d}-{os.getpid()}.ticket"


def tickets_ahead(queue: Path, mine: Path) -> int:
    """Live tickets that sort before `mine`; dead ones (lock free) are removed."""
    ahead = 0
    for other in sorted(queue.glob("*.ticket")):
        if other.name >= mine.name:
            break
        try:
            with open(other, "a+") as handle:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                other.unlink()  # its waiter is gone
        except BlockingIOError:
            ahead += 1
        except OSError:
            pass
    return ahead


def queue_rows(engine: str = "mesen") -> list:
    _, queue = pool_dirs(engine)
    rows = []
    for ticket in sorted(queue.glob("*.ticket")):
        try:
            info = json.loads(ticket.read_text() or "{}")
        except (OSError, ValueError):
            info = {}
        rows.append({"priority": 999 - int(ticket.name[:4]), "job": info.get("job"), "since": info.get("since")})
    return rows


def take_slot(slots: int, wait: float, priority: int = 0, job_id: str = "", engine: str = "mesen"):
    folder, queue = pool_dirs(engine)
    folder.mkdir(parents=True, exist_ok=True)
    queue.mkdir(parents=True, exist_ok=True)
    mine = queue / ticket_name(priority)
    ticket = open(mine, "a+")
    fcntl.flock(ticket, fcntl.LOCK_EX)
    ticket.write(json.dumps({"job": job_id, "since": now(), "pid": os.getpid()}))
    ticket.flush()
    end = time.monotonic() + wait
    try:
        while True:
            ahead = tickets_ahead(queue, mine)
            free = []
            for n in range(slots):
                handle = open(folder / f"slot-{n}.lock", "a+")
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    handle.close()
                    continue
                free.append((n, handle))
            # Waiters ahead get the first free slots; take one only when one is left over.
            chosen = free[0] if len(free) > ahead else None
            for n, handle in free:
                if chosen is None or n != chosen[0]:
                    handle.close()
            if chosen is not None:
                return chosen
            if time.monotonic() > end:
                return None, None
            time.sleep(1)
    finally:
        mine.unlink(missing_ok=True)
        ticket.close()


def stop_process(proc: subprocess.Popen, group: bool) -> None:
    if proc.poll() is not None:
        return
    try:
        (os.killpg if group else os.kill)(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        try:
            (os.killpg if group else os.kill)(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait(5)


class Watchdog(threading.Thread):
    def __init__(self, sock: str, mesen: subprocess.Popen, job: dict, log, live: Path = None):
        super().__init__(daemon=True)
        self.sock, self.mesen, self.log, self.live = sock, mesen, log, live
        self.sample_s = float(job.get("sample_s", 5))
        self.last_sample = 0.0
        self.stall_s = float(job.get("stall_s", 120))
        self.socket_stall_s = float(job.get("socket_stall_s", 30))
        self.deadline = time.monotonic() + float(job.get("deadline_s", 600))
        self.reason = None
        self.code = None
        self.done = threading.Event()
        self.frame = None
        self.frames_seen = 0

    def trip(self, code: int, reason: str) -> None:
        self.code, self.reason = code, reason
        self.log(f"watchdog: {reason}")
        self.done.set()

    def run(self) -> None:
        last_answer = last_move = time.monotonic()
        while not self.done.wait(5):
            t = time.monotonic()
            if self.mesen.poll() is not None:
                return self.trip(EXIT_MESEN, f"mesen exited with {self.mesen.returncode}")
            if t > self.deadline:
                return self.trip(EXIT_DEADLINE, "deadline")
            try:
                frame = send(self.sock, {"type": "ROMINFO"}, timeout=4).get("data", {}).get("frameCount")
                last_answer = t
            except (OSError, ValueError, AttributeError):
                frame = None
            if frame is not None and self.live is not None and t - self.last_sample >= self.sample_s:
                self.last_sample = t
                self.sample(frame)
            if frame is not None:
                if frame != self.frame:
                    self.frame, last_move = frame, t
                    self.frames_seen += 1
            if t - last_answer > self.socket_stall_s:
                return self.trip(EXIT_STALL, f"stall: socket unanswered for {self.socket_stall_s:g}s")
            if t - last_move > self.stall_s:
                return self.trip(EXIT_STALL, f"stall: frame counter stuck at {self.frame} for {self.stall_s:g}s")


    def sample(self, frame: int) -> None:
        """Latest picture and place for the Probes page; observation only."""
        try:
            ram = bytes.fromhex(send(self.sock, {"type": "READBLOCK", "addr": "0x0", "len": 256,
                                                 "memtype": "wram"})["data"])
            png = base64.b64decode(send(self.sock, {"type": "SCREENSHOT"}, timeout=5)["data"].strip('"'))
            self.live.mkdir(exist_ok=True)
            tmp = self.live / "latest.png.tmp"
            tmp.write_bytes(png)
            os.replace(tmp, self.live / "latest.png")
            info = {"frame": frame, "module": ram[0x10], "indoors": ram[0x1B], "room": ram[0xA0] | ram[0xA1] << 8,
                    "area": ram[0x8A], "at": now(), "slot": getattr(self, "slot", None)}
            tmp = self.live / "live.json.tmp"
            tmp.write_text(json.dumps(info))
            os.replace(tmp, self.live / "live.json")
        except (OSError, ValueError, KeyError, TypeError):
            pass


def file_sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def fill_cached(job: dict, staging: Path, inputs: Path) -> list:
    """Copy each cached input into `inputs`; return the names that were missing."""
    cache = FARM / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    missing = []
    with open(cache / ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for name, sha in (job.get("cached") or {}).items():
            kept = cache / sha
            sent = staging / "cache" / sha
            if not kept.exists() and sent.exists():
                tmp = cache / (sha + ".tmp")
                shutil.copy(sent, tmp)
                if file_sha(tmp) != sha:
                    tmp.unlink()
                    raise RuntimeError(f"cached input {name}: sha mismatch")
                os.replace(tmp, kept)
            if not kept.exists():
                missing.append(name)
                continue
            shutil.copy(kept, inputs / name)
            os.utime(kept)
        files = sorted((f for f in cache.iterdir() if len(f.name) == 64),
                       key=lambda f: f.stat().st_mtime, reverse=True)
        for old in files[CACHE_KEEP:]:
            old.unlink()
    return missing


def substitute_command(command: list[str], subs: dict[str, str]) -> list[str]:
    out = []
    for part in command:
        for key, value in subs.items():
            part = part.replace("{" + key + "}", value)
        out.append(part)
    return out


def run_job(staging: Path, wait: float) -> int:
    cfg = host_config()
    job = json.loads((staging / "job.json").read_text())
    job_id = job["id"]
    engine = job.get("engine") or "mesen"
    if engine not in ENGINES:
        raise ValueError(f"unknown engine {engine!r}")
    work = FARM / "jobs" / job_id
    if work.exists():
        shutil.rmtree(work)
    (work / "home" / "Saves").mkdir(parents=True)
    shutil.copytree(staging / "inputs", work / "inputs")
    out = work / "out"
    out.mkdir()
    log_path = work / "job.log"

    def log(msg: str) -> None:
        line = f"{now()} [{job_id}] {msg}"
        with log_path.open("a") as f:
            f.write(line + "\n")
        print(line, file=sys.stderr, flush=True)

    result = {"id": job_id, "host": socket.gethostname(), "engine": engine,
              "queued_at": now(), "attempt": job.get("attempt", 1)}
    missing = fill_cached(job, staging, work / "inputs")
    if missing:
        result.update(state="cache-miss", exit_code=1, missing=missing, ended_at=now())
        return finish(staging, work, result, log)
    if job.get("cached"):
        log(f"cached inputs: {', '.join(job['cached'])}")
    slot_count = int(cfg.get("lakesnes_slots", cfg.get("slots", 4))) if engine == "lakesnes" else int(cfg.get("slots", 4))
    slots_dir, _ = pool_dirs(engine)
    slot, handle = take_slot(slot_count, wait, int(job.get("priority", 0)), job_id, engine=engine)
    if slot is None:
        result.update(state="no-slot", exit_code=3, ended_at=now())
        return finish(staging, work, result, log)
    result.update(slot=slot, started_at=now())
    (slots_dir / f"slot-{slot}.job").write_text(json.dumps({"id": job_id, "pid": os.getpid(), "since": now(), "engine": engine}))
    log(f"{engine} slot {slot} of {slot_count}")

    rom = work / "inputs" / job["rom"]
    battery_path = (work / "inputs" / job["battery"]) if job.get("battery") else None
    if engine == "lakesnes":
        child = None
        try:
            env = dict(os.environ, **cfg.get("env", {}), **cfg.get("lakesnes_env", {}))
            if cfg.get("lakesnes_dir") and "OOS_LAKESNES" not in env:
                env["OOS_LAKESNES"] = cfg["lakesnes_dir"]
            if cfg.get("lakesnes_python") and "OOS_LAKESNES_PYTHON" not in env:
                env["OOS_LAKESNES_PYTHON"] = cfg["lakesnes_python"]
            subs = {
                "socket": "",
                "rom": str(rom),
                "inputs": str(work / "inputs"),
                "out": str(out),
                "battery": str(battery_path) if battery_path else "",
                "slot": str(slot),
                "lakesnes_python": cfg.get("lakesnes_python") or sys.executable,
            }
            command = substitute_command(job["command"], subs)
            child_env = dict(env, FARM_JOB_ID=job_id, FARM_ENGINE="lakesnes", FARM_SLOT=str(slot),
                             FARM_INPUTS=subs["inputs"], FARM_OUT=subs["out"], FARM_ROM=subs["rom"])
            if battery_path:
                child_env["FARM_BATTERY"] = str(battery_path)
            log(f"lakesnes command: {' '.join(command)}")
            with open(out / "stdout.log", "w") as stdout_f, open(out / "stderr.log", "w") as stderr_f:
                child = subprocess.Popen(command, cwd=str(work), env=child_env, start_new_session=True,
                                         stdout=stdout_f, stderr=stderr_f)
                deadline = time.monotonic() + float(job.get("deadline_s", 600))
                timed_out = False
                while child.poll() is None:
                    if time.monotonic() > deadline:
                        timed_out = True
                        log("deadline reached")
                        stop_process(child, group=True)
                        break
                    time.sleep(0.2)
            if timed_out:
                result.update(exit_code=EXIT_DEADLINE, state="deadline", reason="deadline")
            else:
                code = child.returncode
                result.update(exit_code=code, state="done" if code == 0 else "failed")
        except Exception as error:
            log(f"error: {type(error).__name__}: {error}")
            result.update(exit_code=1, state="error", reason=f"{type(error).__name__}: {error}")
        finally:
            if child is not None:
                stop_process(child, group=True)
            (slots_dir / f"slot-{slot}.job").unlink(missing_ok=True)
            handle.close()
            result["ended_at"] = now()
            log(f"teardown: {result['state']} exit {result['exit_code']}")
        return finish(staging, work, result, log)

    if battery_path:
        shutil.copy(battery_path, work / "home" / "Saves" / (rom.stem + ".srm"))
    sock = f"/tmp/oos-farm-{job_id}.sock"
    if os.path.lexists(sock):
        os.unlink(sock)
    env = dict(os.environ, **cfg["env"], MESEN2_HOME=str(work / "home"), MESEN2_SOCKET_PATH=sock,
               MESEN2_INSTANCE=job_id)
    mesen = subprocess.Popen([cfg["mesen"], str(rom), "--headless"], env=env, start_new_session=True,
                             stdout=open(work / "mesen.log", "w"), stderr=subprocess.STDOUT)
    child = None
    watchdog = None
    try:
        end = time.monotonic() + 60
        while True:
            try:
                info = send(sock, {"type": "ROMINFO"}).get("data") or {}
                if info.get("filename") == rom.name:
                    break
            except (OSError, ValueError, AttributeError):
                pass
            if mesen.poll() is not None or time.monotonic() > end:
                raise RuntimeError(f"mesen did not load the ROM (exit {mesen.poll()})")
            time.sleep(0.5)
        if job.get("max_speed", True):
            send(sock, {"type": "SPEED", "multiplier": 0})
        subs = {"socket": sock, "rom": str(rom), "inputs": str(work / "inputs"), "out": str(out),
                "battery": str(battery_path) if battery_path else "", "slot": str(slot)}
        command = substitute_command(job["command"], subs)
        child_env = dict(env, FARM_JOB_ID=job_id, FARM_ENGINE="mesen", FARM_SLOT=str(slot),
                         FARM_INPUTS=subs["inputs"], FARM_OUT=subs["out"], FARM_ROM=subs["rom"])
        log(f"mesen pid {mesen.pid}; command: {' '.join(command)}")
        child = subprocess.Popen(command, cwd=str(work), env=child_env, start_new_session=True,
                                 stdout=open(out / "stdout.log", "w"), stderr=open(out / "stderr.log", "w"))
        watchdog = Watchdog(sock, mesen, job, log, live=staging / "live")
        watchdog.slot = slot
        watchdog.start()
        while child.poll() is None and not watchdog.done.is_set():
            time.sleep(0.5)
        watchdog.done.set()
        if watchdog.code is not None:
            result.update(exit_code=watchdog.code, state="stalled" if watchdog.code == EXIT_STALL else
                          "deadline" if watchdog.code == EXIT_DEADLINE else "mesen-exited", reason=watchdog.reason)
        else:
            code = child.returncode
            result.update(exit_code=code, state="done" if code == 0 else "failed")
    except Exception as error:  # setup failures are reported, never raised past teardown
        log(f"error: {type(error).__name__}: {error}")
        result.update(exit_code=1, state="error", reason=f"{type(error).__name__}: {error}")
    finally:
        if child is not None:
            stop_process(child, group=True)
        stop_process(mesen, group=True)
        if os.path.lexists(sock):
            os.unlink(sock)
        status = Path(sock[:-5] + ".status")
        status.unlink(missing_ok=True)
        (slots_dir / f"slot-{slot}.job").unlink(missing_ok=True)
        handle.close()
        if watchdog is not None:
            result["last_frame"] = watchdog.frame
        result["ended_at"] = now()
        log(f"teardown: {result['state']} exit {result['exit_code']}")
    return finish(staging, work, result, log)


def finish(staging: Path, work: Path, result: dict, log) -> int:
    (work / "result.json").write_text(json.dumps(result, indent=1) + "\n")
    dest = staging / "out"
    if dest.exists():
        shutil.rmtree(dest)
    if (work / "out").exists():
        shutil.copytree(work / "out", dest)
    for name in ("job.log", "mesen.log", "result.json"):
        if (work / name).exists():
            shutil.copy(work / name, staging / name)
    # Keep saves/states/logs; drop the copied runtime libraries and the ROM copy.
    for f in list((work / "home").glob("*")) + list((work / "inputs").glob("*.sfc")):
        if f.is_file() and (f.suffix in (".so", ".dll", ".dylib", ".sfc") or f.name == "MesenNesDB.txt"):
            f.unlink()
    print(json.dumps(result))
    return int(result.get("exit_code") or 0)


def slot_rows(slots_dir: Path, count: int) -> list:
    rows = []
    for n in range(count):
        lock = slots_dir / f"slot-{n}.lock"
        busy = False
        if lock.exists():
            with open(lock, "a+") as handle:
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    fcntl.flock(handle, fcntl.LOCK_UN)
                except BlockingIOError:
                    busy = True
        job = None
        if busy:
            try:
                job = json.loads((slots_dir / f"slot-{n}.job").read_text())
            except (OSError, ValueError):
                job = None
        rows.append({"slot": n, "busy": busy, "job": job})
    return rows


def status(as_json: bool) -> int:
    cfg = host_config()
    mesen_dir, _ = pool_dirs("mesen")
    ls_dir, _ = pool_dirs("lakesnes")
    rows = slot_rows(mesen_dir, int(cfg.get("slots", 4)))
    ls_count = int(cfg.get("lakesnes_slots", cfg.get("slots", 4)))
    ls_rows = slot_rows(ls_dir, ls_count)
    load = os.getloadavg()
    report = {
        "host": socket.gethostname(),
        "slots": rows,
        "lakesnes_slots": ls_rows,
        "load": [round(x, 2) for x in load],
        "cpus": os.cpu_count(),
        "queue": queue_rows("mesen"),
        "lakesnes_queue": queue_rows("lakesnes"),
    }
    if as_json:
        print(json.dumps(report))
    else:
        busy = sum(r["busy"] for r in rows)
        ls_busy = sum(r["busy"] for r in ls_rows)
        print(f"{report['host']}: {busy}/{len(rows)} slots busy, {len(report['queue'])} waiting, "
              f"lakesnes {ls_busy}/{len(ls_rows)} busy ({len(report['lakesnes_queue'])} waiting), "
              f"load {report['load'][0]} on {report['cpus']} cpus")
        for r in rows:
            if r["busy"]:
                print(f"  mesen slot {r['slot']}: {(r['job'] or {}).get('id', '?')}")
        for r in ls_rows:
            if r["busy"]:
                print(f"  lakesnes slot {r['slot']}: {(r['job'] or {}).get('id', '?')}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd")
    r = sub.add_parser("run-job")
    r.add_argument("--staging", required=True, type=Path)
    r.add_argument("--wait", type=float, default=3600)
    s = sub.add_parser("status")
    s.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "run-job":
        return run_job(args.staging, args.wait)
    if args.cmd == "status":
        return status(args.json)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
