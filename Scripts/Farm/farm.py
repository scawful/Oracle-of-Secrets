#!/usr/bin/env python3
"""Oracle test farm dispatcher (runs on the Mac).

Sends one emulator job to a farm host over ssh, waits for it, copies the
results back and keeps one session record per job in AFS
scratchpad/native_sessions/ (the same records `native_session.py list` shows).

Hosts come from ~/.config/oos/farm_hosts.json (OOS_FARM_HOSTS overrides);
built-in default: "mm" = Medical Mechanica WSL Ubuntu, 8 slots.

  farm.py deploy --host mm
      Copy farm_host.py and host.json to the host.
  farm.py status [--host mm]
      Slots busy per host; hosts are asked in parallel, 10 s each.
  farm.py submit --host mm|auto --owner NAME --purpose TEXT --rom ROM
                 [--battery SRM [--stop D3] | --bookmark BOOKMARK.json] [--file PATH ...] [--deadline 600] [--stall 120] [--retries 1]
                 [--run-dir DIR] [--realtime] [--priority high|normal|low|N] -- CMD ARG ...
      CMD runs on the host with {socket} {rom} {inputs} {out} substituted;
      --file and --battery land in {inputs} under their own names. Results
      land in DIR/out (default: a folder under AFS scratchpad/farm_runs/).
      A stalled job or exited Mesen (exit 125/126) is retried once on a fresh
      slot; a second failure is reported, not retried.
      Inputs of CACHE_MIN bytes or more (the ROM) go once per host into its
      cache by sha256; later jobs send only the hash.
      --priority orders jobs waiting for a slot on a host (high=10, normal=0,
      low=-10, or a number -99..99); a running job is never stopped.
      --host auto sends the job to the reachable host with the most free
      slots, counting jobs this Mac has already sent there.
      --bookmark sends the bookmark's cartridge .srm as the battery after
      checking it was made on --rom. With --stop (or a bookmark's own stop)
      the battery is checked against the item map (save_audit.py) first; a
      failing save is refused (exit 2) before anything is sent.
      Scripts/Agents/rom_guard.py checks --rom first: a ROM built before the
      test floor, or one this owner's last 3 jobs/sessions all failed on, is
      refused (exit 4) unless OOS_ALLOW_STALE_ROM / OOS_ALLOW_REPEAT_RUN give a reason.

Exit code: the job's final exit code (3 when no slot came free in --wait).
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
HOST_SCRIPT = HERE / "farm_host.py"
RETRY_CODES = (125, 126)
CACHE_MIN = 256 * 1024
DEFAULT_HOSTS = {
    "mm": {
        "ssh": "mm", "wsl": "Ubuntu", "remote_staging": "oos-farm-staging",
        "wsl_staging": "/mnt/c/Users/starw/oos-farm-staging", "farm_home": "/home/scawful/oos-farm",
        "python": "python3", "slots": 8, "lakesnes_slots": 20,
        "mesen": "~/oos-farm/runtime/Mesen",
        "lakesnes_dir": "~/oos-farm/lakesnes",
        "lakesnes_python": "~/.venvs/diffusers/bin/python",
        "env": {"DOTNET_ROOT": "~/.dotnet"},
    },
}
ENGINES = ("mesen", "lakesnes")
SSH_NOISE = ("post-quantum", "store now", "may need to be upgraded", "openssh.com/pq")
# `status` asks every host at once and gives each STATUS_TIMEOUT seconds. A host
# that accepts TCP and then stalls in key exchange never trips ConnectTimeout,
# so the keepalive options and the subprocess timeout bound the wait instead.
STATUS_TIMEOUT = 10
STATUS_SSH_OPTS = ("-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=1")

_spec = importlib.util.spec_from_file_location("session_records", HERE.parent / "Agents" / "session_records.py")
records = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(records)
_spec = importlib.util.spec_from_file_location("rom_guard", HERE.parent / "Agents" / "rom_guard.py")
rom_guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rom_guard)


def hosts() -> dict:
    path = Path(os.environ.get("OOS_FARM_HOSTS") or Path.home() / ".config/oos/farm_hosts.json")
    merged = {k: dict(v) for k, v in DEFAULT_HOSTS.items()}
    if path.exists():
        for name, cfg in json.loads(path.read_text()).items():
            merged.setdefault(name, {}).update(cfg)
    return merged


def quiet(text: str) -> str:
    return "\n".join(l for l in text.replace("\r", "").splitlines()
                     if not any(n in l.lower() for n in SSH_NOISE))


def ssh(h: dict, args: list, timeout: float = 120, check: bool = True, stream_to=None, opts=(), retries: int = 3):
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", *opts, h["ssh"]]
    if h.get("wsl"):
        cmd += ["wsl", "-d", h["wsl"], "--"]
    cmd += [str(a) for a in args]
    proc = None
    for attempt in range(max(1, retries)):
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if proc.returncode != 255 or attempt + 1 >= max(1, retries):
            break
        time.sleep(0.35 * (attempt + 1) + random.uniform(0.05, 0.35))
    if stream_to is not None:
        stream_to.write(quiet(proc.stderr) + "\n")
    if check and proc.returncode != 0:
        raise RuntimeError(f"{' '.join(args[:3])} on {h['ssh']}: rc {proc.returncode}: {quiet(proc.stderr)[-400:]}")
    return proc


def ssh_windows(h: dict, args: list, timeout: float = 60):
    return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", h["ssh"], *args],
                          capture_output=True, text=True, timeout=timeout)


def scp(src: str, dest: str, recursive: bool = False, timeout: float = 300, retries: int = 4) -> None:
    cmd = ["scp", "-q", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8"] + (["-r"] if recursive else []) + [src, dest]
    proc = None
    for attempt in range(max(1, retries)):
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if proc.returncode == 0:
            return
        err_low = proc.stderr.lower()
        transient = (
            proc.returncode == 255
            or "connection closed" in err_low
            or "connection reset" in err_low
            or "broken pipe" in err_low
            or "timed out" in err_low
        )
        if not transient or attempt + 1 >= max(1, retries):
            break
        time.sleep(0.35 * (attempt + 1) + random.uniform(0.1, 0.45))
    raise RuntimeError(f"scp {src} -> {dest}: {quiet(proc.stderr)[-300:]}")


def cmd_deploy(args) -> int:
    h = hosts()[args.host]
    ssh_windows(h, ["mkdir", h["remote_staging"]])
    host_json = Path(os.environ.get("TMPDIR", "/tmp")) / f"farm-host-{args.host}.json"
    host_cfg = {
        "mesen": h["mesen"],
        "slots": h["slots"],
        "lakesnes_slots": h.get("lakesnes_slots", h["slots"]),
        "env": h.get("env", {}),
    }
    for extra in ("lakesnes_dir", "lakesnes_python", "lakesnes_env"):
        if h.get(extra):
            host_cfg[extra] = h[extra]
    host_json.write_text(json.dumps(host_cfg, indent=1))
    scp(str(HOST_SCRIPT), f"{h['ssh']}:{h['remote_staging']}/farm_host.py")
    scp(str(host_json), f"{h['ssh']}:{h['remote_staging']}/host.json")
    ssh(h, ["mkdir", "-p", f"{h['farm_home']}/bin"])
    ssh(h, ["cp", f"{h['wsl_staging']}/farm_host.py", f"{h['farm_home']}/bin/farm_host.py"])
    ssh(h, ["cp", f"{h['wsl_staging']}/host.json", f"{h['farm_home']}/host.json"])
    print(quiet(ssh(h, [h["python"], f"{h['farm_home']}/bin/farm_host.py", "status"]).stdout))
    return 0


def status_line(name: str, h: dict) -> str:
    try:
        return quiet(ssh(h, [h["python"], f"{h['farm_home']}/bin/farm_host.py", "status"],
                         timeout=STATUS_TIMEOUT, opts=STATUS_SSH_OPTS).stdout)
    except (RuntimeError, subprocess.TimeoutExpired) as error:
        return f"{name}: unreachable ({error})"


def cmd_status(args) -> int:
    chosen = {name: h for name, h in hosts().items() if not args.host or name == args.host}
    # All hosts at once, printed in config order: one stalled host costs
    # STATUS_TIMEOUT, not the sum of every host's wait.
    with ThreadPoolExecutor(max_workers=max(1, len(chosen))) as pool:
        for line in pool.map(status_line, chosen, chosen.values()):
            print(line)
    return 0


def host_status(h: dict) -> dict | None:
    """The host's `farm_host.py status --json` report, or None when unreachable."""
    try:
        proc = ssh(h, [h["python"], f"{h['farm_home']}/bin/farm_host.py", "status", "--json"], timeout=30)
        return json.loads(proc.stdout.strip().splitlines()[-1])
    except (RuntimeError, subprocess.TimeoutExpired, ValueError, IndexError):
        return None


def local_active(engine: str = "mesen") -> dict:
    """Farm jobs this Mac is still running, per farm host (a job counts from the
    moment its record starts, before it takes a slot on the host)."""
    out = {}
    for r in records.records(include_old_hours=0):
        lane = r.get("lane") or ""
        if lane.startswith("farm:") and r.get("shown_state") in ("waiting", "running"):
            parts = lane.split(":")
            host_name = parts[1]
            lane_engine = parts[2] if len(parts) > 2 else "mesen"
            if lane_engine == engine:
                out[host_name] = out.get(host_name, 0) + 1
    return out


def choose_host(statuses: dict, slots: dict, active: dict, engine: str = "mesen") -> str | None:
    """Most free slots wins; ties go to the lower load per cpu, then the name.
    Unreachable hosts (status None) are skipped. When every host is full the job
    goes to the host with the most slots and waits there for one."""
    slot_key = "lakesnes_slots" if engine == "lakesnes" else "slots"
    rows = []
    for name, st in statuses.items():
        if st is None:
            continue
        pool = st.get(slot_key) if engine == "lakesnes" and st.get(slot_key) is not None else st.get("slots")
        total = len(pool or []) or int(slots.get(name, 0))
        busy = max(sum(1 for s in pool or [] if s.get("busy")), active.get(name, 0))
        load = (st.get("load") or [0])[0] / max(1, st.get("cpus") or 1)
        rows.append((-(total - busy), load, -total, name))
    return min(rows)[3] if rows else None


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def cache_memo(host: str) -> Path:
    return Path(os.environ.get("OOS_FARM_CACHE_MEMO") or Path.home() / ".cache/oos/farm") / f"{host}.json"


def memo_update(host: str, add: set = frozenset(), drop: set = frozenset()) -> set:
    """Hashes this Mac believes `host` has cached; read-modify-write under a lock."""
    path = cache_memo(host)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_suffix(".lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            known = set(json.loads(path.read_text()))
        except (OSError, ValueError):
            known = set()
        if add or drop:
            known = (known | set(add)) - set(drop)
            path.write_text(json.dumps(sorted(known)))
    return known


def pick_lock() -> Path:
    return records.records_dir() / ".farm-pick.lock"


class LivePuller(threading.Thread):
    """Copies the host's latest frame and place into the session record so the
    Probes headless-runs page shows the job while it runs. Observation only:
    a failed copy is skipped, never retried into the job."""

    def __init__(self, h: dict, remote_id: str, local: Path, job_id: str, host: str, every: float = 5.0):
        super().__init__(daemon=True)
        self.h, self.remote_id, self.job_id, self.host, self.every = h, remote_id, job_id, host, every
        self.dir = local / "live"
        self.stop = threading.Event()
        self.seen = None

    def run(self) -> None:
        self.dir.mkdir(exist_ok=True)
        while not self.stop.wait(self.every):
            try:
                self.pull()
            except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired):
                pass

    def pull(self) -> None:
        tmp = self.dir / "incoming"
        shutil.rmtree(tmp, ignore_errors=True)
        scp(f"{self.h['ssh']}:{self.h['remote_staging']}/{self.remote_id}/live", str(tmp), recursive=True, timeout=20)
        info = json.loads((tmp / "live.json").read_text())
        if info.get("at") == self.seen:
            return
        self.seen = info.get("at")
        # A new name per sample, so the page never shows a cached older picture.
        image = self.dir / f"frame-{int(info['frame']):08d}.png"
        os.replace(tmp / "latest.png", image)
        for old in sorted(self.dir.glob("frame-*.png"))[:-2]:
            old.unlink()
        shutil.rmtree(tmp, ignore_errors=True)
        place = (f"room 0x{info['room']:03X}" if info.get("indoors") else f"area 0x{info['area']:02X}")
        location = f"{self.host} slot {info.get('slot', '?')} · module 0x{info['module']:02X} · {place}"
        frame = {"image": str(image), "frame": info["frame"], "location": location,
                 "step": f"frame {info['frame']}", "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        records.update(self.job_id, lambda r: r.update(live_frame=frame))


def run_once(h: dict, job: dict, local: Path, attempt: int, wait: float, log, host: str = "") -> dict:
    result = run_staged(h, job, local, attempt, wait, log, host, send_all=False)
    if result.get("state") == "cache-miss":
        memo_update(host or h["ssh"], drop={job["cached"][n] for n in result.get("missing", [])})
        log(f"attempt {attempt}: host cache lacked {', '.join(result.get('missing', []))}; sending them")
        result = run_staged(h, job, local, attempt, wait, log, host, send_all=True)
    return result


def run_staged(h: dict, job: dict, local: Path, attempt: int, wait: float, log, host: str,
               send_all: bool) -> dict:
    job = dict(job, attempt=attempt)
    stage = local / f"stage-{attempt}"
    if stage.exists():
        shutil.rmtree(stage)
    cached = job.get("cached") or {}
    shutil.copytree(local / "inputs", stage / "inputs", ignore=lambda d, names: [n for n in names if n in cached])
    known = set() if send_all else memo_update(host or h["ssh"])
    for name, sha in cached.items():
        if sha not in known:
            (stage / "cache").mkdir(exist_ok=True)
            shutil.copy(local / "inputs" / name, stage / "cache" / sha)
    (stage / "job.json").write_text(json.dumps(job, indent=1))
    remote_id = f"{job['id']}-a{attempt}"
    scp(str(stage), f"{h['ssh']}:{h['remote_staging']}/{remote_id}", recursive=True)
    shutil.rmtree(stage)
    log(f"attempt {attempt}: staged on {h['ssh']}, running ({job.get('engine', 'mesen')})")
    puller = None
    if job.get("engine", "mesen") == "mesen":
        puller = LivePuller(h, remote_id, local, job["id"], host or h["ssh"])
        puller.start()
    try:
        proc = ssh(h, [h["python"], f"{h['farm_home']}/bin/farm_host.py", "run-job", "--staging",
                   f"{h['wsl_staging']}/{remote_id}", "--wait", int(wait)],
               timeout=wait + float(job.get("deadline_s", 600)) + 300, check=False)
    finally:
        if puller is not None:
            puller.stop.set()
            puller.join(timeout=30)
    with (local / "farm.log").open("a") as f:
        f.write(quiet(proc.stderr) + "\n")
    back = local / f"attempt-{attempt}"
    if back.exists():
        shutil.rmtree(back)
    try:
        scp(f"{h['ssh']}:{h['remote_staging']}/{remote_id}", str(back), recursive=True)
    finally:
        ssh_windows(h, ["rmdir", "/s", "/q", f"{h['remote_staging']}\\{remote_id}"])
    shutil.rmtree(back / "inputs", ignore_errors=True)
    try:
        result = json.loads((back / "result.json").read_text())
    except (OSError, ValueError):
        result = {"state": "transport-failed", "exit_code": proc.returncode or 1,
                  "reason": quiet(proc.stderr)[-300:]}
    if result.get("state") != "cache-miss" and cached:
        memo_update(host or h["ssh"], add=set(cached.values()))
    log(f"attempt {attempt}: {result.get('state')} exit {result.get('exit_code')}"
        + (f" ({result['reason']})" if result.get("reason") else "") + f" slot {result.get('slot')}")
    return result


def check_save(args) -> dict | None:
    """--bookmark becomes --battery (its cartridge .srm) after a ROM match; with a stop, the
    battery is audited against the item map (Scripts/QA/save_audit.py). Errors raise ValueError."""
    args.bookmark, args.stop = getattr(args, "bookmark", None), getattr(args, "stop", None)
    if not args.bookmark and not args.stop:
        return None
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "QA"))
    import save_audit
    check = {}
    if args.bookmark:
        battery, stop = save_audit.battery_from_bookmark(Path(args.bookmark), sha256(Path(args.rom)))
        args.battery, args.stop = str(battery), args.stop or stop
        check["bookmark"] = str(Path(args.bookmark).resolve())
    if not args.battery:
        raise ValueError("--stop needs --battery or --bookmark")
    report = save_audit.check_battery(Path(args.battery), args.stop)
    if not report["ok"]:
        raise ValueError(f"{args.battery} fails the {args.stop} save check: " + "; ".join(
            f"{e['field']} {e['addr']} expected {e['expected']}, got {e['actual']}" for e in report["errors"][:5]))
    return {**check, "stop": args.stop, "ok": True, "atlas_sha256": report["atlas_sha256"],
            "warnings": [w["why"] for w in report["warnings"]]}


def cmd_submit(args) -> int:
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        print("submit: give the command after --", file=sys.stderr)
        return 2
    all_hosts = hosts()
    statuses = {}
    if args.host == "auto":
        with ThreadPoolExecutor(max_workers=max(1, len(all_hosts))) as pool:
            statuses = dict(zip(all_hosts, pool.map(host_status, all_hosts.values())))
    elif args.host not in all_hosts:
        print(f"submit: unknown host {args.host}; known: {', '.join(all_hosts)}, auto", file=sys.stderr)
        return 2
    try:
        save_check = check_save(args)
    except (OSError, ValueError, KeyError) as error:
        print(f"submit: save refused: {error}", file=sys.stderr)
        return 2
    # Same pre-launch guard as a local owned session: test floor and repeat failures.
    guard_code, guard_entry = rom_guard.evaluate(Path(args.rom), args.owner)
    if guard_code:
        print("submit: refused by Scripts/Agents/rom_guard.py (see above)", file=sys.stderr)
        return guard_code
    job_id = records.new_session_id(args.owner, args.purpose)
    local = Path(args.run_dir or Path.home() / ".context/projects/oracle-of-secrets/scratchpad/farm_runs" / job_id)
    (local / "inputs").mkdir(parents=True, exist_ok=True)
    for f in [args.rom, args.battery, *args.file]:
        if f:
            shutil.copy(f, local / "inputs" / Path(f).name)
    staged_rom = local / "inputs" / Path(args.rom).name
    if sha256(staged_rom) != guard_entry["sha256"]:
        print("submit: staged ROM differs from the preflight. Job was not dispatched.", file=sys.stderr)
        return rom_guard.REFUSED
    engine = getattr(args, "engine", "mesen") or "mesen"
    if engine not in ENGINES:
        print(f"submit: unknown engine {engine}; known: {', '.join(ENGINES)}", file=sys.stderr)
        return 2
    job = {"id": job_id, "owner": args.owner, "purpose": args.purpose, "engine": engine,
           "rom": Path(args.rom).name,
           "battery": Path(args.battery).name if args.battery else None, "command": command,
           "deadline_s": args.deadline, "stall_s": args.stall, "max_speed": not args.realtime,
           "priority": args.priority, "save_check": save_check,
           "cached": {f.name: sha256(f) for f in sorted((local / "inputs").iterdir())
                      if f.is_file() and f.stat().st_size >= CACHE_MIN}}
    (local / "job.json").write_text(json.dumps(job, indent=1))

    def log(msg: str) -> None:
        line = f"{time.strftime('%Y-%m-%dT%H:%M:%S')} [{job_id}] {msg}"
        with (local / "farm.log").open("a") as f:
            f.write(line + "\n")
        print(line, file=sys.stderr, flush=True)

    lock_path = pick_lock()
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a") as lock:
        # Pick and start the record under one lock, so a burst of submits spreads out.
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.host == "auto":
            slot_cfg_key = "lakesnes_slots" if engine == "lakesnes" else "slots"
            picked = choose_host(
                statuses,
                {n: c.get(slot_cfg_key, c.get("slots", 0)) for n, c in all_hosts.items()},
                local_active(engine),
                engine=engine,
            )
            if picked is None:
                print("submit: no farm host reachable", file=sys.stderr)
                return 3
            args.host = picked
        lane_name = f"farm:{args.host}" if engine == "mesen" else f"farm:{args.host}:{engine}"
        records.start(job_id, owner=args.owner, purpose=args.purpose, lane=lane_name,
                      run_dir=local, deadline=args.deadline, pid=os.getpid())
        rom_guard.remember(job_id, guard_entry)
    h = all_hosts[args.host]
    slot_status_key = "lakesnes_slots" if engine == "lakesnes" else "slots"
    log(f"host {args.host} engine {engine}" + (" (auto: " + ", ".join(
        f"{n} {'down' if s is None else str(sum(1 for x in (s.get(slot_status_key) or s['slots']) if x['busy'])) + '/' + str(len(s.get(slot_status_key) or s['slots']))}"
        for n, s in statuses.items()) + ")" if statuses else ""))
    # `host` stays this Mac: `pid` is this dispatcher, so the dashboard and `native_session.py gc`
    # can see a crashed farm.py and stop showing the job as running. The farm host is `farm_host`.
    records.update(job_id, lambda r: r.update(farm_host=args.host, farm_engine=engine, log=str(local / "farm.log")))
    records.set_state(job_id, "running")
    attempts = []
    result = {}
    try:
        for attempt in range(1, args.retries + 2):
            result = run_once(h, job, local, attempt, args.wait, log, host=args.host)
            attempts.append({k: result.get(k) for k in ("state", "exit_code", "reason", "slot", "started_at",
                                                        "ended_at", "last_frame")})
            if result.get("exit_code") not in RETRY_CODES:
                break
        if (local / f"attempt-{len(attempts)}").exists():
            final = local / f"attempt-{len(attempts)}"
            if (local / "out").exists():
                shutil.rmtree(local / "out")
            if (final / "out").exists():
                shutil.copytree(final / "out", local / "out")
    except BaseException as error:
        records.finish(job_id, "failed", {"error": f"{type(error).__name__}: {error}", "attempts": attempts}, 1)
        raise
    code = int(result.get("exit_code") or 0)
    state = "done" if code == 0 else "stalled" if code == 125 else "failed"
    records.finish(job_id, state, {"attempts": attempts, "clean": True}, code)
    log(f"final: {state} exit {code}; results in {local / 'out'}")
    print(json.dumps({"id": job_id, "state": state, "exit_code": code, "out": str(local / "out"),
                      "attempts": attempts}))
    return code


def priority_value(text: str) -> int:
    named = {"high": 10, "normal": 0, "low": -10}
    if text in named:
        return named[text]
    value = int(text)
    if not -99 <= value <= 99:
        raise argparse.ArgumentTypeError("priority must be high, normal, low or -99..99")
    return value


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("deploy")
    d.add_argument("--host", required=True)
    st = sub.add_parser("status")
    st.add_argument("--host")
    s = sub.add_parser("submit")
    s.add_argument("--host", required=True, help="Host from farm_hosts.json, or auto")
    s.add_argument("--owner", required=True)
    s.add_argument("--purpose", required=True)
    s.add_argument("--rom", required=True)
    save = s.add_mutually_exclusive_group()
    save.add_argument("--battery")
    save.add_argument("--bookmark", help="Bookmark manifest; its cartridge .srm becomes the battery")
    s.add_argument("--stop", help="Audit the battery for this stop (D1..FORT) before sending")
    s.add_argument("--file", action="append", default=[])
    s.add_argument("--deadline", type=float, default=600)
    s.add_argument("--stall", type=float, default=120)
    s.add_argument("--wait", type=float, default=3600, help="Seconds to wait for a free slot")
    s.add_argument("--retries", type=int, default=1)
    s.add_argument("--run-dir")
    s.add_argument("--realtime", action="store_true", help="Keep normal emulation speed")
    s.add_argument("--engine", choices=ENGINES, default="mesen",
                   help="Emulator pool: mesen (socket + watchdog) or lakesnes (lightweight parallel CPU pool)")
    s.add_argument("--priority", type=priority_value, default=0,
                   help="Queue order while waiting for a slot: high, normal, low or -99..99")
    s.add_argument("command", nargs=argparse.REMAINDER)
    args = ap.parse_args(argv)
    return {"deploy": cmd_deploy, "status": cmd_status, "submit": cmd_submit}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
