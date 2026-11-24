#!/usr/bin/env python3
"""Continue local model play across bounded, verified LakeSnes episodes."""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

try:
    from . import campaign_report
except ImportError:
    import campaign_report

PLAY = Path(__file__).with_name("campaign_play.py")
# The episode worker joins this new process group. Campaign Play retains its
# own inner deadline, and the series can stop the entire group as a fallback.
_PLAY_IN_GROUP = (
    "import os, runpy, sys; "
    "os.environ['OOS_CAMPAIGN_SERIES_PGID'] = str(os.getpgrp()); "
    "sys.argv.pop(0); path = sys.argv[0]; sys.path.insert(0, os.path.dirname(path)); "
    "runpy.run_path(path, run_name='__main__')"
)
_CLEANUP_RESERVE = 1.0


def write_series(out: Path, series: dict) -> None:
    pending = out / "series.json.tmp"
    pending.write_text(json.dumps(series, indent=2) + "\n", encoding="utf-8")
    pending.replace(out / "series.json")


def _command_exited(pid: int) -> bool:
    if all(hasattr(os, name) for name in ("waitid", "P_PID", "WEXITED", "WNOWAIT", "WNOHANG")):
        return os.waitid(
            os.P_PID, pid, os.WEXITED | os.WNOWAIT | os.WNOHANG,
        ) is not None
    out = subprocess.run(["/bin/ps", "-p", str(pid), "-o", "stat="],
                         check=True, capture_output=True, text=True, timeout=0.25)
    return out.stdout.strip().startswith("Z")


def _group_has_live_members(pgid: int, remaining: float) -> bool:
    result = subprocess.run(["/bin/ps", "-axo", "pgid=,stat="],
                            check=True, capture_output=True, text=True,
                            timeout=remaining)
    return any(group == str(pgid) and not state.startswith("Z")
               for group, state in (line.split() for line in result.stdout.splitlines()))


def _drain_group(child: subprocess.Popen, deadline: float) -> int:
    # The unreaped child still reserves its process group ID here.
    try:
        remaining = max(0.05, deadline - time.monotonic())
        if _group_has_live_members(child.pid, remaining):
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                # Darwin can report EPERM for a group whose remaining members
                # have already exited. The next snapshot verifies disappearance.
                if _group_has_live_members(child.pid, remaining):
                    raise
            while _group_has_live_members(child.pid, max(0.05, deadline - time.monotonic())):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired("episode process group cleanup", 0)
                time.sleep(min(0.05, remaining))
    finally:
        # Reap the leader only after the final group inspection.
        code = child.wait(timeout=max(0.05, deadline - time.monotonic()))
    return code


def _run_play(arguments: list[str], log: Path, deadline: float) -> int:
    with log.open("xb") as stream:
        child = subprocess.Popen(
            [sys.executable, "-c", _PLAY_IN_GROUP, str(PLAY), *arguments],
            start_new_session=True, stdin=subprocess.DEVNULL, stdout=stream,
            stderr=subprocess.STDOUT,
        )
        wait_until = deadline - _CLEANUP_RESERVE
        try:
            while not _command_exited(child.pid):
                remaining = wait_until - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired("campaign episode", 0)
                time.sleep(min(0.05, remaining))
        finally:
            code = _drain_group(child, deadline)
        return code


def _episode_args(args: argparse.Namespace, out: Path, previous: Path | None,
                  budget: float, *, first: bool) -> list[str]:
    command = [
        "--rom", str(args.rom), "--out", str(out), "--export-checkpoint",
        "--mode", "model", "--perception", args.perception,
        "--endpoint", args.endpoint, "--model", args.model,
        "--decisions", str(args.decisions), "--max-frames", str(args.max_frames),
        "--timeout", str(budget), "--model-timeout", str(min(args.model_timeout, budget)),
    ]
    if previous is not None:
        command.extend(("--resume-from", str(previous)))
        if first and args.fresh_memory:
            command.append("--fresh-memory")
    else:
        if args.sram is not None:
            command.extend(("--sram", str(args.sram)))
        if args.warmup_frames is not None:
            command.extend(("--warmup-frames", str(args.warmup_frames)))
    if args.lakesnes is not None:
        command.extend(("--lakesnes", str(args.lakesnes)))
    return command


def run_series(args: argparse.Namespace) -> Path:
    started = time.monotonic()
    deadline = started + args.timeout
    out = args.out.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=False)
    series = {
        "schema": "oracle.campaign-series.v1",
        "status": "running",
        "model": args.model,
        "perception": args.perception,
        "rom": str(args.rom.expanduser().resolve()),
        "episode_limit": args.episodes,
        "wall_timeout": args.timeout,
        "episodes": [],
    }
    write_series(out, series)
    previous = args.resume_from
    verified = []
    try:
        for index in range(1, args.episodes + 1):
            budget = min(args.episode_timeout, deadline - time.monotonic() - _CLEANUP_RESERVE)
            if budget <= 0:
                raise subprocess.TimeoutExpired("campaign series", args.timeout)
            name = f"episode-{index:03d}"
            episode_dir = out / name
            log = out / f"{name}.log"
            receipt = episode_dir / "run.json"
            summary = {"index": index, "log": log.name, "budget_seconds": budget}
            series["episodes"].append(summary)
            write_series(out, series)
            run = None
            try:
                command = _episode_args(args, episode_dir, previous, budget, first=index == 1)
                code = _run_play(command, log, deadline)
                summary["returncode"] = code
            finally:
                if receipt.is_file():
                    summary["receipt"] = f"{name}/run.json"
                    try:
                        run = campaign_report.load_run(receipt)
                    except ValueError as error:
                        summary["receipt_error"] = str(error)[:1500]
                    else:
                        verified.append((receipt, run))
                        summary["status"] = run["status"]
                        summary["decisions"] = run["decision_count"]
            if code:
                series.update(status="failed", stop_reason="episode_exit",
                              error=f"Episode {index} exited with status {code}")
                break
            if run is None or run["status"] != "complete" or not run.get("checkpoint"):
                raise ValueError(f"Episode {index} did not produce a complete checkpoint receipt")
            previous = receipt
            write_series(out, series)
        else:
            series.update(status="complete", stop_reason="episode_limit")
    except subprocess.TimeoutExpired:
        series.update(status="timed_out", stop_reason="wall_timeout")
    except KeyboardInterrupt:
        series.update(status="interrupted", stop_reason="interrupt")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        series.update(status="failed", stop_reason="error", error=str(error)[:1500])
    finally:
        try:
            if verified:
                report = out / "coverage.md"
                with report.open("x", encoding="utf-8") as stream:
                    stream.write(campaign_report.render_report(verified, out))
                series["coverage"] = report.name
        except (OSError, ValueError) as error:
            if series["status"] == "complete":
                series.update(status="failed", stop_reason="coverage_error")
            series["report_error"] = str(error)[:1500]
        series["wall_seconds"] = round(time.monotonic() - started, 3)
        write_series(out, series)
    return out / "series.json"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path, help="Fresh series output directory")
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--episodes", default=3, type=int)
    parser.add_argument("--decisions", default=8, type=int, help="Decision limit per episode")
    parser.add_argument("--max-frames", default=1600, type=int, help="Frame limit per episode")
    parser.add_argument("--timeout", default=180, type=float, help="Total wall deadline in seconds")
    parser.add_argument("--episode-timeout", default=60, type=float)
    parser.add_argument("--model-timeout", default=20, type=float)
    parser.add_argument("--perception", choices=("vision", "ocr"), default="vision")
    parser.add_argument("--lakesnes", type=Path)
    parser.add_argument("--warmup-frames", type=int, help="Neutral frames before the initial cold observation")
    parser.add_argument("--fresh-memory", action="store_true",
                        help="Drop prior player history only for the initial resumed episode")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--resume-from", type=Path)
    source.add_argument("--sram", type=Path)
    args = parser.parse_args(argv)
    if not 1 <= args.episodes <= 64 or not 1 <= args.decisions <= 512:
        parser.error("Use 1–64 episodes and 1–512 decisions per episode")
    if args.resume_from and args.warmup_frames is not None:
        parser.error("--resume-from excludes --warmup-frames")
    if args.fresh_memory and not args.resume_from:
        parser.error("--fresh-memory requires --resume-from")
    if args.warmup_frames is not None and not 0 <= args.warmup_frames <= 1800:
        parser.error("Use 0–1800 warmup frames")
    min_frames = (1 if args.resume_from else max(1, args.warmup_frames)
                  if args.warmup_frames is not None else 600)
    if not min_frames <= args.max_frames <= 120000:
        parser.error(f"Use {min_frames}–120000 frames per episode")
    if (not all(math.isfinite(value) and 0 < value <= 3600 for value in (
            args.timeout, args.episode_timeout, args.model_timeout))
            or args.timeout <= _CLEANUP_RESERVE):
        parser.error("Use timeouts up to 3600 seconds and a total timeout greater than one second")
    for field in ("rom", "resume_from", "sram", "lakesnes"):
        path = getattr(args, field)
        if path is not None:
            setattr(args, field, path.expanduser().resolve())
    return args


def main(argv: list[str] | None = None) -> int:
    def interrupt(_signal, _frame):
        raise KeyboardInterrupt

    args = parse_args(argv)
    sigterm = signal.signal(signal.SIGTERM, interrupt)
    try:
        receipt = run_series(args)
        print(receipt)
        return 0 if json.loads(receipt.read_text(encoding="utf-8"))["status"] == "complete" else 1
    except (OSError, ValueError) as error:
        print(f"{Path(sys.argv[0]).name}: {error}", file=sys.stderr)
        return 1
    finally:
        signal.signal(signal.SIGTERM, sigterm)


if __name__ == "__main__":
    raise SystemExit(main())
