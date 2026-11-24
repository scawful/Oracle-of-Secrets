#!/usr/bin/env python3
"""Play a bounded local Oracle session with LakeSnes and retain decision keyframes."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

from lakesnes_gauntlet import BUTTON_BITS, LakeSnesRuntime

SCHEMA = "oracle.campaign-play.v1"
ACTIONS = frozenset(("neutral", *(name.lower() for name in BUTTON_BITS)))
DIRECTIONS = frozenset(("up", "down", "left", "right"))
SMOKE = ("start", "start", "a", "start", "a", "right", "down", "a")
STATE_KEYS = ("module", "sub", "bright_q", "indoors", "area", "room", "x", "y", "z",
              "game_state", "saved_world", "msg_sub", "message")
SRAM_CRYSTALS = 0x7EF37A
DEFAULT_OUTPUT = (Path.home() / ".context/projects/oracle-of-secrets/scratchpad"
                  / "campaign_play_runs")


def source_record(path: Path, contents: bytes) -> dict:
    return {"source": str(path.resolve()), "bytes": len(contents),
            "sha256": hashlib.sha256(contents).hexdigest()}


def read_source(path: Path, byte_limit: int) -> bytes:
    with path.open("rb") as source:
        contents = source.read(byte_limit + 1)
    if not contents or len(contents) > byte_limit:
        raise ValueError(f"Invalid source file length: {path}")
    return contents


def write_journal(out: Path, run: dict) -> None:
    pending = out / "run.json.tmp"
    pending.write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")
    pending.replace(out / "run.json")


def capture(runtime: LakeSnesRuntime, out: Path, filename: str) -> dict:
    relative = f"frames/{filename}.png"
    runtime.save_screenshot(out / relative)
    probe = runtime.probe()
    state = {key: probe[key] for key in STATE_KEYS}
    state["crystals"] = runtime.u8(SRAM_CRYSTALS)
    return {"image": relative, "frame": runtime.frames_run,
            "state": state}


def valid_decision(value: dict) -> dict:
    if not isinstance(value, dict) or not isinstance(value.get("action"), str):
        raise ValueError("Controller decision must provide an action string")
    if value["action"] not in ACTIONS:
        raise ValueError("Controller decision used an unsupported action")
    for key in ("expectation", "cue"):
        if not isinstance(value.get(key), str) or len(value[key]) > 1000:
            raise ValueError(f"Controller decision has an invalid {key}")
    return {key: value[key] for key in ("action", "expectation", "cue")}


def input_schedule(action: str, capacity: int) -> dict:
    hold = 12 if action in DIRECTIONS or action == "neutral" else 4
    hold = min(hold, capacity)
    return {"button": action, "hold_frames": hold,
            "release_frames": min(8, capacity - hold)}


def execute_loop(runtime: LakeSnesRuntime, out: Path, run: dict, *, choose=None,
                 read_screen=None, script=SMOKE, endpoint="", model="", deadline: float) -> None:
    """Drive only the controller API. Diagnostics are excluded from model history."""
    limits = run["limits"]
    if run["start"]["warmup_frames"]:
        runtime.step(run["start"]["warmup_frames"])
    before = run["initial"] = capture(runtime, out, "0000-initial")
    run["frames_run"] = runtime.frames_run
    write_journal(out, run)
    history = []
    for index in range(limits["decisions"]):
        capacity = limits["max_frames"] - runtime.frames_run
        if capacity <= 0:
            run["stop_reason"] = "frame_limit"
            break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Campaign deadline exceeded")
        if choose is None:
            if index == len(script):
                run["stop_reason"] = "script_exhausted"
                break
            decision = {"action": script[index], "expectation": "", "cue": ""}
        else:
            observation = (out / before["image"]).read_bytes()
            if read_screen:
                observation = read_screen(
                    observation, timeout=min(limits["model_timeout"], remaining))
                before = {**before, "screen_text": observation}
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Campaign deadline exceeded")
            decision = choose(observation, [dict(item) for item in history],
                              endpoint=endpoint, model=model,
                              timeout=min(limits["model_timeout"], remaining))
        decision = valid_decision(decision)
        schedule = input_schedule(decision["action"], capacity)
        event = {"step": index + 1, **decision, "input": schedule,
                 "before": before, "after": None}
        run["steps"].append(event)
        run["decision_count"] += 1
        write_journal(out, run)
        runtime.step(schedule["hold_frames"],
                     "" if schedule["button"] == "neutral" else schedule["button"].upper())
        runtime.step(schedule["release_frames"])
        before = event["after"] = capture(runtime, out, f"{index + 1:04d}-after")
        run["frames_run"] = runtime.frames_run
        write_journal(out, run)
        history.append(decision)
    else:
        run["stop_reason"] = ("frame_limit" if runtime.frames_run >= limits["max_frames"]
                              else "decision_limit")


def worker(args: argparse.Namespace, out: Path) -> int:
    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    started = time.monotonic()
    runtime = None
    try:
        choose = None
        read_screen = None
        if args.mode == "model":
            if args.perception == "ocr":
                from campaign_model import choose_action_from_text
                from campaign_screen import read_screen_text
                choose = choose_action_from_text
                read_screen = read_screen_text
            else:
                from campaign_model import choose_action
                choose = choose_action

        runtime = LakeSnesRuntime(args.rom.read_bytes(), lakesnes_dir=args.lakesnes)
        with runtime:
            if args.sram and not runtime.load_sram(args.sram.read_bytes()):
                raise ValueError("LakeSnes rejected the supplied SRAM size or cartridge type")
            runtime.reset(hard=True)
            initial_sram = runtime.read_sram() if args.export_sram else None
            execute_loop(runtime, out, run, choose=choose, read_screen=read_screen,
                         script=args.script_actions, endpoint=args.endpoint, model=args.model,
                         deadline=started + args.timeout)
            if args.export_sram:
                saved = runtime.read_sram()
                if saved:
                    (out / "cartridge.srm").write_bytes(saved)
                    run["sram_export"] = {
                        "path": "cartridge.srm", "kind": "cartridge_sram",
                        "sha256": hashlib.sha256(saved).hexdigest(), "bytes": len(saved),
                        "changed_since_start": saved != initial_sram,
                    }
        run["status"] = "complete"
    except TimeoutError as exc:
        run.update(status="timed_out", stop_reason="wall_timeout", error=str(exc))
    except Exception as exc:
        run.update(status="failed", stop_reason="error",
                   error=f"{type(exc).__name__}: {exc}"[:1500])
    finally:
        if runtime is not None:
            run["frames_run"] = runtime.frames_run
        run["wall_seconds"] = round(time.monotonic() - started, 3)
        write_journal(out, run)
    return 0 if run["status"] == "complete" else 1


def supervisor(args: argparse.Namespace, original: list[str]) -> int:
    started = time.monotonic()
    rom_bytes = read_source(args.rom, 16 * 1024 * 1024)
    sram_bytes = read_source(args.sram, 1024 * 1024) if args.sram else None
    out = args.out or DEFAULT_OUTPUT / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out = out.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=False)
    (out / "frames").mkdir()
    start = {"kind": "cold_boot_supplied_sram" if args.sram else "cold_boot_blank_sram",
             "warmup_frames": args.warmup_frames}
    if args.sram:
        start["sram"] = source_record(args.sram, sram_bytes)
    run = {"schema": SCHEMA, "run_id": out.name, "status": "running",
           "mode": "model_control" if args.mode == "model" else "scripted_control",
           "runtime": "LakeSnes headless controller",
           "rom": source_record(args.rom, rom_bytes), "start": start,
           "limits": {"decisions": args.decisions, "max_frames": args.max_frames,
                      "wall_timeout": args.timeout, "model_timeout": args.model_timeout},
           "initial": None, "steps": [], "frames_run": 0, "decision_count": 0,
           "stop_reason": None}
    if args.mode == "model":
        run["model"] = args.model
        run["perception"] = args.perception
    else:
        run["script"] = args.script_actions
    write_journal(out, run)
    print(out / "run.json", flush=True)

    with tempfile.TemporaryDirectory(prefix="oos-campaign-input-") as staging:
        rom = Path(staging) / "campaign.sfc"
        rom.write_bytes(rom_bytes)
        command = [sys.executable, str(Path(__file__).resolve()), *original,
                   "--_worker", "--out", str(out), "--rom", str(rom)]
        if args.sram:
            sram = Path(staging) / "campaign.srm"
            sram.write_bytes(sram_bytes)
            command.extend(("--sram", str(sram)))
        with subprocess.Popen(command, start_new_session=True) as child:
            try:
                returncode = child.wait(timeout=max(0.01, args.timeout - (time.monotonic() - started)))
            except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait()
                run = json.loads((out / "run.json").read_text(encoding="utf-8"))
                interrupted = isinstance(exc, KeyboardInterrupt)
                run.update(status="failed" if interrupted else "timed_out",
                           stop_reason="interrupted" if interrupted else "wall_timeout",
                           wall_seconds=round(time.monotonic() - started, 3))
                write_journal(out, run)
                return 1
        if returncode:
            run = json.loads((out / "run.json").read_text(encoding="utf-8"))
            if run["status"] == "running":
                run.update(status="failed", stop_reason="worker_exit",
                           error=f"Worker exited with status {returncode}")
                write_journal(out, run)
    return returncode


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True)
    parser.add_argument("--out", type=Path, help="Fresh run directory (default: AFS campaign_play_runs)")
    parser.add_argument("--lakesnes", type=Path, help="LakeSnes source checkout")
    parser.add_argument("--sram", type=Path, help="Optional caller-supplied cartridge SRAM")
    parser.add_argument("--export-sram", action="store_true",
                        help="Retain actual cartridge SRAM from the end of the run")
    parser.add_argument("--mode", choices=("scripted", "model"), default="scripted")
    parser.add_argument("--perception", choices=("vision", "ocr"), default="vision")
    parser.add_argument("--script", help="Comma-separated scripted controls (default: built-in smoke)")
    parser.add_argument("--endpoint", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--model-timeout", type=float, default=20)
    parser.add_argument("--decisions", type=int, default=8)
    parser.add_argument("--max-frames", type=int, default=1600)
    parser.add_argument("--warmup-frames", type=int, default=600)
    parser.add_argument("--_worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    args.script_actions = tuple(args.script.split(",")) if args.script is not None else SMOKE
    if any(action not in ACTIONS for action in args.script_actions):
        parser.error("--script includes an unsupported action")
    if not 1 <= args.decisions <= 512 or len(args.script_actions) > 512:
        parser.error("The decision and script limits are 1 through 512")
    if not 1 <= args.max_frames <= 120000 or not 0 <= args.warmup_frames <= min(1800, args.max_frames):
        parser.error("Use 1–120000 max frames and 0–1800 warmup frames within that budget")
    if not 0 < args.model_timeout <= 3600 or not 0 < args.timeout <= 3600:
        parser.error("Use positive timeouts up to 3600 seconds")
    if args.mode == "model" and (args.script is not None or not args.endpoint or not args.model):
        parser.error("Model mode requires --endpoint and --model and excludes --script")
    if args._worker and args.out is None:
        parser.error("Internal worker requires a run directory")
    return args


def main() -> int:
    argv = sys.argv[1:]
    args = parse_args(argv)
    if args._worker:
        return worker(args, args.out)
    try:
        return supervisor(args, argv)
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
