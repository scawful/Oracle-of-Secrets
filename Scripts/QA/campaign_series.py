#!/usr/bin/env python3
"""Continue local model play across bounded, verified LakeSnes episodes."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
from contextlib import nullcontext
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

if __package__:
    from . import campaign_report, campaign_sessions
else:
    import campaign_report
    import campaign_sessions

PLAY = Path(__file__).with_name("campaign_play.py")
AFS_RUNS = Path.home() / ".context/projects/oracle-of-secrets/scratchpad/campaign_play_runs"


def bound_rom(binding: Path):
    data = json.loads(binding.read_text())
    pin = data["main_test_pin"]
    rom = Path(pin["rom_path"]).expanduser().resolve(strict=True)
    sha = pin["rom_hash"]
    if (rom != Path(data["main_test_rom"]).expanduser().resolve()
            or sha != data["main_test_rom_sha256"] or rom.stat().st_size > 16 * 1024**2
            or hashlib.sha256(rom.read_bytes()).hexdigest() != sha):
        raise ValueError("The configured Oracle ROM and its pinned digest disagree")
    return rom, sha


def resume_receipt(series_path: Path):
    series_path = series_path.resolve(strict=True)
    series = json.loads(series_path.read_text())
    if series.get("schema") != "oracle.campaign-series.v1" or not series.get("resume_receipt"):
        raise ValueError("The series has no completed controller receipt to continue")
    relative = Path(series["resume_receipt"])
    receipt = (series_path.parent / relative).resolve(strict=True)
    if relative.is_absolute() or not receipt.is_relative_to(series_path.parent):
        raise ValueError("The resume receipt must be inside the series directory")
    return receipt


def recent_resume(parent: Path, args):
    if not parent.is_dir():
        return None
    sha = hashlib.sha256(args.rom.read_bytes()).hexdigest()
    for path in sorted(parent.glob("*/series.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        doc = json.loads(path.read_text())
        if (doc.get("mode"), doc.get("profile"), doc.get("objective", ""), doc.get("until")) != (
                args.mode, args.profile, args.objective, args.until):
            continue
        if doc.get("status") in ("complete", "running") or not doc.get("resume_receipt"):
            continue
        receipt = resume_receipt(path)
        run = json.loads(receipt.read_text())
        if run["rom"]["sha256"] == sha and run.get("start", {}).get("kind") in (
                "cold_boot_blank_sram", "cold_boot_replayed_controller_inputs"):
            return receipt
    return None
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
    with tempfile.TemporaryDirectory(prefix="oos-campaign-episode-") as stage, log.open("xb") as stream:
        child = subprocess.Popen(
            [sys.executable, "-c", _PLAY_IN_GROUP, str(PLAY), *arguments],
            start_new_session=True, env={**os.environ, "OOS_CAMPAIGN_STAGE_ROOT": stage},
            stdin=subprocess.DEVNULL, stdout=stream,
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
        "--rom", str(args.rom), "--out", str(out), "--export-sram",
        "--mode", args.mode, "--perception", args.perception,
        "--endpoint", args.endpoint, "--model", args.model,
        "--decisions", str(args.decisions), "--max-frames", str(args.max_frames),
        "--timeout", str(budget), "--model-timeout", str(min(args.model_timeout, budget)),
    ]
    command.append("--capture-overworld-edges" if args.capture_overworld_edges else "--no-capture-overworld-edges")
    from campaign_consult import forward_args
    command.extend(forward_args(args))
    if args.expected_rom_sha256:
        command.extend(("--expected-rom-sha256", args.expected_rom_sha256))
    if args.mode in ("informed", "first-time"):
        command.extend(("--profile", args.profile))
        for name in ("objective", "until", "route"):
            value = getattr(args, name)
            if value:
                command.extend(("--" + name, str(value)))
    if previous is not None:
        command.extend(("--resume-from", str(previous)))
        if first and args.fresh_memory:
            command.append("--fresh-memory")
    else:
        if args.warmup_frames is not None:
            command.extend(("--warmup-frames", str(args.warmup_frames)))
    if args.lakesnes is not None:
        command.extend(("--lakesnes", str(args.lakesnes)))
    return command


def run_series(args: argparse.Namespace) -> Path:
    out = args.out.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=False)
    session = campaign_sessions.start(args.owner, args.label or f"Campaign to {args.until or args.mode}",
                                      out, args.timeout, out / "series.json")
    try:
        return _record_series(args, out, session)
    except BaseException as error:
        state = "interrupted" if isinstance(error, KeyboardInterrupt) else "failed"
        campaign_sessions.session_records.set_state(session, state, error=str(error)[:500])
        raise


def _record_series(args, out, session):
    from campaign_consult import config_from_args
    consultation = config_from_args(args)
    started = time.monotonic()
    deadline = started + args.timeout
    series = {
        "schema": "oracle.campaign-series.v1",
        "status": "running",
        "model": args.model,
        "perception": args.perception,
        "mode": args.mode, "objective": args.objective, "until": args.until,
        "profile": args.profile, "storage_mib": args.storage_mib,
        "rom": str(args.rom.expanduser().resolve()),
        "episode_limit": args.episodes,
        "wall_timeout": args.timeout,
        "episodes": [],
    }
    if consultation is not None:
        series["consultation"] = consultation
    series["session_id"] = session
    origins = {}
    write_series(out, series)
    print(f"Campaign evidence · {out}", flush=True)
    previous = args.resume_from
    verified = []
    try:
        for index in range(1, args.episodes + 1):
            if index > 1 and sum(p.stat().st_size for p in out.rglob("*") if p.is_file()) >= args.storage_mib * 1024**2:
                series.update(status="budget_exhausted", stop_reason="storage_budget")
                break
            budget = min(args.episode_timeout, deadline - time.monotonic() - _CLEANUP_RESERVE)
            if budget <= 0:
                raise subprocess.TimeoutExpired("campaign series", args.timeout)
            name = f"episode-{index:03d}"
            episode_dir = out / name
            log = out / f"{name}.log"
            receipt = episode_dir / "run.json"
            summary = {"index": index, "log": log.name, "budget_seconds": budget}
            series["episodes"].append(summary)
            campaign_sessions.session_records.set_progress(
                session, f"Playing episode {index}", episode=index, receipt=str(receipt),
                journal=str(episode_dir / "run.events.jsonl"), log=str(log))
            write_series(out, series)
            run = None
            try:
                command = _episode_args(args, episode_dir, previous, budget, first=index == 1)
                command.extend(("--_session-id", session))
                code = _run_play(command, log, deadline)
                summary["returncode"] = code
            finally:
                if receipt.is_file():
                    from campaign_journal import recover, write
                    partial = recover(episode_dir)
                    if partial.get("status") == "running" and (episode_dir / "run.events.jsonl").is_file():
                        partial.update(status="failed", stop_reason="worker_interrupted")
                        write(episode_dir, partial, "final")
                    summary["receipt"] = f"{name}/run.json"
                    try:
                        run = campaign_report.load_run(receipt)
                    except ValueError as error:
                        summary["receipt_error"] = str(error)[:1500]
                    else:
                        verified.append((receipt, run))
                        summary["status"] = run["status"]
                        summary["decisions"] = run["decision_count"]
                        summary["stop_reason"] = run.get("stop_reason")
            if code:
                series.update(status="failed", stop_reason="episode_exit",
                              error=f"Episode {index} exited with status {code}")
                break
            if run is None or run["status"] != "complete":
                raise ValueError(f"Episode {index} did not produce a complete controller receipt")
            previous = receipt
            series["resume_receipt"] = f"{name}/run.json"
            write_series(out, series)
            if run.get("checkpoint"):
                bookmark = episode_dir / "bookmark.json"
                try:
                    reached = run.get("policy_result", {}).get("status") == "reached"
                    campaign_sessions.publish(session, receipt, run, bookmark, origins, args.label if reached else None)
                    summary["bookmark"] = f"{name}/bookmark.json"
                except (OSError, ValueError, KeyError) as error:
                    summary["bookmark_error"] = str(error)[:500]
            print(f"{name} · {run['decision_count']} inputs · {run.get('stop_reason', 'checkpoint saved')}", flush=True)
            terminal = run.get("policy_result")
            if terminal:
                series["policy_result"] = terminal
                if terminal["status"] == "reached":
                    series.update(status="complete", stop_reason="objective_reached")
                else:
                    series.update(status="blocked", stop_reason="navigation_blocked")
                break
            write_series(out, series)
        else:
            series.update(status="complete" if args.mode == "model" else "budget_exhausted",
                          stop_reason="episode_limit")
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
    if args.review and verified:
        from campaign_judge import review_campaign
        remaining = deadline - time.monotonic()
        if remaining <= 1:
            series.update(review_status="budget_exhausted")
        else:
            try:
                analysis = review_campaign([path for path, _ in verified], perception=args.perception,
                                           endpoint=args.endpoint, model=args.model, base=out,
                                           timeout=min(args.model_timeout, remaining / args.review_windows),
                                           allow_reasoning_json=True, max_windows=args.review_windows)
                with (out / "review.md").open("x", encoding="utf-8") as output:
                    output.write(analysis)
                series.update(review="review.md", review_status="written")
            except (OSError, RuntimeError, ValueError) as error:
                series.update(review_status="failed", review_error=str(error)[:500])
    payload = sum(f.stat().st_size for f in out.rglob("*") if f.is_file() and f != out / "series.json")
    series["wall_seconds"] = round(time.monotonic() - started, 3)
    series["retained_bytes"] = 0
    # Include the final manifest itself. Its own size changes only with the
    # number of digits in retained_bytes.
    while True:
        total = payload + len((json.dumps(series, indent=2) + "\n").encode())
        if series["retained_bytes"] == total:
            break
        series["retained_bytes"] = total
    write_series(out, series)
    campaign_sessions.session_records.set_state(
        session, {"failed": "failed", "timed_out": "failed", "interrupted": "interrupted"}.get(series["status"], "done"),
        campaign_status=series["status"], stop_reason=series.get("stop_reason"), resume_receipt=series.get("resume_receipt"))
    return out / "series.json"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    cartridge = parser.add_mutually_exclusive_group(required=True)
    cartridge.add_argument("--rom", type=Path)
    cartridge.add_argument("--pinned-rom", action="store_true", help="Verify and read the Barista Oracle beta pin")
    parser.add_argument("--out", type=Path, help="Fresh series directory (default: dated directory in AFS)")
    parser.add_argument("--check", action="store_true", help="Resolve the source and settings without playing or loading a model")
    # Keep direct script invocation and package imports using the same option contract.
    if str(PLAY.parent) not in sys.path:
        sys.path.insert(0, str(PLAY.parent))
    from campaign_director import add_options, options
    add_options(parser, series=True)
    from campaign_consult import add_options as add_consult_options, config_from_args
    add_consult_options(parser)
    parser.add_argument("--endpoint", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--local-model", choices=("auto", "2b", "4b"), help="Load and release a cached local vision model")
    parser.add_argument("--review", action="store_true", help="Generate a local evidence review in the same session")
    parser.add_argument("--review-windows", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument("--capture-overworld-edges", action=argparse.BooleanOptionalAction, default=None,
                        help="Capture passive, controller-bound outdoor edge traces within each episode")
    parser.add_argument("--storage-mib", type=int, default=128, help="Stop before another episode after this many MiB")
    parser.add_argument("--owner", default=os.environ.get("AFS_AGENT_NAME") or os.environ.get("AGENT_NAME") or "Campaign Playtester",
                        help="Agent or player shown in Oracle Emulator Sessions")
    parser.add_argument("--label", help="Name the series and its reached objective in Oracle Emulator Sessions")
    parser.add_argument("--episodes", type=int)
    parser.add_argument("--decisions", type=int, help="Decision limit per episode")
    parser.add_argument("--max-frames", type=int, help="Frame limit per episode")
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
    source.add_argument("--resume-bookmark", type=Path,
                        help="Legacy snapshot input; use --resume-from with a fresh-file controller receipt")
    source.add_argument("--sram", type=Path)
    source.add_argument("--resume-series", type=Path, help="Continue the most recent completed episode in this series")
    source.add_argument("--continue-latest", action="store_true", help="Continue a compatible unfinished AFS campaign or start fresh")
    args = parser.parse_args(argv)
    if args.capture_overworld_edges is None:
        args.capture_overworld_edges = args.mode == "informed"
    if args.sram or args.resume_bookmark:
        parser.error("Agent campaign series requires a fresh file; use --resume-from with a fresh-file controller receipt")
    args.expected_rom_sha256 = None
    try:
        if args.pinned_rom:
            args.rom, args.expected_rom_sha256 = bound_rom(Path(os.environ.get("BARISTA_ORACLE_BINDING", "~/.config/barista/oracle-campaign.json")).expanduser())
        if args.resume_series:
            args.resume_from = resume_receipt(args.resume_series)
    except (KeyError, OSError, ValueError, RuntimeError) as error:
        parser.error(str(error))
    if args.out is None:
        args.out = AFS_RUNS / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    navigation = args.mode in ("informed", "first-time")
    if args.episodes is None:
        args.episodes = 8 if navigation else 3
    if args.decisions is None:
        args.decisions = 128 if navigation else 8
    if args.max_frames is None:
        args.max_frames = 6000 if navigation else 1600
    if navigation and not args.until and not args.route:
        args.until = "credits"
    if args.review and not (args.endpoint or args.local_model):
        parser.error("--review requires --local-model or a paired local endpoint and model")
    if args.continue_latest and args.route:
        parser.error("Use --resume-series to continue a named route")
    if args.continue_latest and args.warmup_frames is not None:
        parser.error("--continue-latest selects cold warmup or replaying fresh-file controls automatically")
    if navigation and not (args.resume_from or args.continue_latest) and args.warmup_frames is None:
        args.warmup_frames = 1500
    if (bool(args.endpoint) != bool(args.model) or (args.local_model and args.endpoint)
            or (not args.local_model and not args.endpoint and args.mode != "informed")):
        parser.error("Choose --local-model or paired --endpoint/--model; informed mode can run without either")
    try:
        config_from_args(args)
    except ValueError as error:
        parser.error(str(error))
    if not 1 <= args.storage_mib <= 4096:
        parser.error("Use a storage budget of 1–4096 MiB")
    if args.mode == "model" and (args.until or args.objective or args.route or args.profile != "average"):
        parser.error("Campaign objectives and profiles require informed or first-time mode")
    if args.mode != "model":
        if args.perception != "vision":
            parser.error("Navigation mode requires vision")
        try:
            options(args)
        except (OSError, ValueError, TypeError) as error:
            parser.error(str(error))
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
    lock = None
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Agents"))
        from gameplay_cartridge import check_gameplay_sha
        check_gameplay_sha(hashlib.sha256(args.rom.read_bytes()).hexdigest())
        if args.check:
            from campaign_consult import config_from_args
            resolved = {"rom": str(args.rom), "mode": args.mode, "local_model": args.local_model,
                        "objective": args.until, "profile": args.profile,
                        "expected_rom_sha256": args.expected_rom_sha256, "out": str(args.out)}
            consultation = config_from_args(args)
            if consultation is not None:
                resolved["consultation"] = consultation
            print(json.dumps(resolved))
            return 0
        if args.continue_latest:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            lock = (args.out.parent / ".campaign-continuation.lock").open("a")
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("A continuing campaign is already running in this directory") from None
            args.resume_from = recent_resume(args.out.parent, args)
            if not args.resume_from and args.warmup_frames is None:
                args.warmup_frames = min(1500, args.max_frames)
        if args.local_model or args.endpoint:
            from campaign_local import managed_model
            model_session = managed_model(args.local_model or "auto", endpoint=args.endpoint, model=args.model)
        else:
            model_session = nullcontext(("", ""))
        with model_session as (args.endpoint, args.model):
            receipt = run_series(args)
        print(receipt)
        result = json.loads(receipt.read_text(encoding="utf-8"))
        status = result["status"]
        if result.get("coverage"):
            print(receipt.parent / result["coverage"])
        if result.get("review"):
            print(receipt.parent / result["review"])
        if result.get("review_status") in ("failed", "budget_exhausted"):
            return 1
        if status in ("budget_exhausted", "blocked"):
            return 2
        return 0 if status == "complete" else 1
    except (OSError, ValueError, RuntimeError) as error:
        print(f"{Path(sys.argv[0]).name}: {error}", file=sys.stderr)
        return 1
    finally:
        if lock is not None:
            lock.close()
        signal.signal(signal.SIGTERM, sigterm)


if __name__ == "__main__":
    raise SystemExit(main())
