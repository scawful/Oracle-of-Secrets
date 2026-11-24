#!/usr/bin/env python3
"""Play a bounded local Oracle session with LakeSnes and retain decision keyframes."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import signal
import struct
import subprocess
import sys
import tempfile
import time

from PIL import Image, ImageChops

from lakesnes_gauntlet import BUTTON_BITS, LakeSnesRuntime, find_lakesnes

SCHEMA = "oracle.campaign-play.v1"
ACTIONS = frozenset(("neutral", *(name.lower() for name in BUTTON_BITS)))
DIRECTIONS = frozenset(("up", "down", "left", "right"))
SMOKE = ("start", "start", "a", "start", "a", "right", "down", "a")
STATE_KEYS = ("module", "sub", "bright_q", "indoors", "area", "room", "x", "y", "z",
              "game_state", "saved_world", "msg_sub", "message")
SRAM_CRYSTALS = 0x7EF37A
CHECKPOINT_NAME = "checkpoint.lssf"
CHECKPOINT_FORMAT = "LakeSnes LSSF"
CHECKPOINT_LIMIT = 16 * 1024 * 1024
HISTORY_LIMIT = 512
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


def fingerprint_runtime(lakesnes: Path) -> str:
    digest = hashlib.sha256()
    digest.update(repr((platform.system(), platform.machine(), sys.byteorder,
                        struct.calcsize("P"))).encode())
    sources = [Path(__file__).with_name("gauntlet_shim.c")]
    sources.extend(sorted(path for path in (lakesnes / "snes").iterdir()
                          if path.suffix in (".c", ".h") and path.is_file()))
    for path in sources:
        digest.update(path.name.encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def state_version(state: bytes) -> int:
    if len(state) < 24 or state[:4] != b"LSSF":
        raise ValueError("Invalid LakeSnes LSSF checkpoint header")
    version, size = struct.unpack_from("<II", state, 4)
    if not version or size != len(state):
        raise ValueError("Invalid LakeSnes LSSF checkpoint version or embedded size")
    return version


def verified_artifact(out: Path, name: str, record: dict, limit: int) -> bytes:
    path = (out / name).resolve()
    if not path.is_relative_to(out) or path == out:
        raise ValueError("Checkpoint artifact is outside its originating run directory")
    contents = read_source(path, limit)
    if record.get("bytes") != len(contents) or record.get("sha256") != hashlib.sha256(contents).hexdigest():
        raise ValueError(f"Checkpoint artifact hash or size mismatch: {name}")
    return contents


def load_prior_run(receipt: Path, rom_bytes: bytes, runtime_sha: str) -> tuple:
    receipt = receipt.resolve()
    contents = read_source(receipt, 32 * 1024 * 1024)
    prior = json.loads(contents)
    try:
        if prior["schema"] != SCHEMA or prior["status"] != "complete":
            raise ValueError("Checkpoint requires a complete campaign receipt")
        if (prior["rom"]["sha256"] != hashlib.sha256(rom_bytes).hexdigest()
                or prior["rom"]["bytes"] != len(rom_bytes)):
            raise ValueError("Checkpoint ROM differs from the supplied ROM")
        checkpoint = prior["checkpoint"]
        if checkpoint["path"] != CHECKPOINT_NAME or checkpoint["format"] != CHECKPOINT_FORMAT:
            raise ValueError("Unsupported campaign checkpoint format")
        if checkpoint["runtime_sha256"] != runtime_sha:
            raise ValueError("Checkpoint came from an incompatible LakeSnes runtime")
        state = verified_artifact(receipt.parent, checkpoint["path"], checkpoint, CHECKPOINT_LIMIT)
        if state_version(state) != checkpoint["version"]:
            raise ValueError("Checkpoint version disagrees with the receipt")
        tail = prior["steps"][-1]["after"] if prior["steps"] else prior["initial"]
        observation = checkpoint["observation"]
        frame = checkpoint["timeline_frame"]
        if (type(frame) is not int or frame < 0 or frame != tail["timeline_frame"]
                or tail["frame"] != prior["frames_run"] or observation["image"] != tail["image"]):
            raise ValueError("Checkpoint receipt does not describe the last observation")
        png = verified_artifact(receipt.parent, observation["image"], observation, 2 * 1024 * 1024)
        if not png.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Invalid checkpoint observation PNG")
        history = prior["player_history"]
        if not isinstance(history, list) or len(history) > HISTORY_LIMIT:
            raise ValueError("Invalid checkpoint player history")
        history = [history_entry(item) for item in history]
        run_id = prior["run_id"]
        if not isinstance(run_id, str) or not run_id:
            raise ValueError("Invalid checkpoint run ID")
        start = {"kind": "resumed_lakesnes_checkpoint", "warmup_frames": 0,
                 "timeline_frame": frame, "checkpoint": checkpoint,
                 "prior_run": {**source_record(receipt, contents), "run_id": run_id}}
        return start, state, png, tail["state"], history
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Invalid campaign checkpoint receipt") from exc


def capture(runtime: LakeSnesRuntime, out: Path, filename: str, timeline_start: int,
            *, image: bytes | None = None) -> dict:
    relative = f"frames/{filename}.png"
    if image is None:
        runtime.save_screenshot(out / relative)
    else:
        (out / relative).write_bytes(image)
    probe = runtime.probe()
    state = {key: probe[key] for key in STATE_KEYS}
    state["crystals"] = runtime.u8(SRAM_CRYSTALS)
    return {"image": relative, "frame": runtime.frames_run,
            "timeline_frame": timeline_start + runtime.frames_run,
            "state": state}


def valid_decision(value: dict) -> dict:
    if not isinstance(value, dict) or not isinstance(value.get("action"), str):
        raise ValueError("Controller decision must provide an action string")
    if value["action"] not in ACTIONS:
        raise ValueError("Controller decision used an unsupported action")
    for key in ("expectation", "cue"):
        if not isinstance(value.get(key), str) or len(value[key]) > 1000:
            raise ValueError(f"Controller decision has an invalid {key}")
    fields = {key: value[key] for key in ("action", "expectation", "cue")}
    if "controller_intent" in value:
        from campaign_model import INPUT_BUTTONS
        intent = value["controller_intent"]
        buttons = {**INPUT_BUTTONS, "wait_for_picture": "neutral"}
        if not isinstance(intent, str) or buttons.get(intent) != value["action"]:
            raise ValueError("Controller intent does not match its button")
        fields["controller_intent"] = intent
    if "input_source" in value:
        if value["input_source"] not in ("menu_helper", "blank_frame_wait"):
            raise ValueError("Unknown controller input source")
        fields["input_source"] = value["input_source"]
    return fields


def history_entry(value: dict) -> dict:
    decision = valid_decision(value)
    if "visible_outcome" in value:
        outcome = value["visible_outcome"]
        if not isinstance(outcome, str) or len(outcome) > 1000:
            raise ValueError("Invalid checkpoint visible outcome")
        decision["visible_outcome"] = outcome
    return decision


def compare_visible_pixels(before: bytes, after: Path) -> str:
    """Summarize the two RGB samples without interpreting what moved."""
    with Image.open(BytesIO(before)) as first, Image.open(after) as last:
        if first.size != last.size:
            return "Before and after screenshots have different sizes."
        red, green, blue = ImageChops.difference(first.convert("RGB"), last.convert("RGB")).split()
    changed = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    bounds = changed.getbbox()
    if bounds is None:
        return "No visible pixels changed between the sampled screenshots."
    left, top, right, bottom = bounds
    count = changed.width * changed.height - changed.histogram()[0]
    return (f"{count} visible pixels changed between the sampled screenshots, within "
            f"x={left}–{right - 1}, y={top}–{bottom - 1}.")


def input_schedule(action: str, capacity: int) -> dict:
    hold = 12 if action in DIRECTIONS or action == "neutral" else 4
    hold = min(hold, capacity)
    return {"button": action, "hold_frames": hold,
            "release_frames": min(8, capacity - hold)}


def execute_loop(runtime: LakeSnesRuntime, out: Path, run: dict, *, choose=None,
                 read_screen=None, script=SMOKE, endpoint="", model="", deadline: float,
                 initial_png: bytes | None = None, expected_state: dict | None = None) -> None:
    """Drive only the controller API. Diagnostics are excluded from model history."""
    limits = run["limits"]
    if run["start"]["warmup_frames"]:
        runtime.step(run["start"]["warmup_frames"])
    timeline_start = run["start"].get("timeline_frame", 0)
    before = run["initial"] = capture(runtime, out, "0000-initial", timeline_start, image=initial_png)
    if expected_state is not None and before["state"] != expected_state:
        raise ValueError("Restored runtime state disagrees with the checkpoint observation")
    run["frames_run"] = runtime.frames_run
    write_journal(out, run)
    history = run.setdefault("player_history", [])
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
            seen = [valid_decision(item) if read_screen else dict(item) for item in history]
            decision = choose(observation, seen,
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
        before = event["after"] = capture(runtime, out, f"{index + 1:04d}-after", timeline_start)
        run["frames_run"] = runtime.frames_run
        if choose is not None and read_screen is None:
            outcome = compare_visible_pixels(observation, out / before["image"])
            event["visible_outcome"] = outcome
            decision = {**decision, "visible_outcome": outcome}
        history.append(decision)
        if len(history) > HISTORY_LIMIT:
            del history[:-HISTORY_LIMIT]
        write_journal(out, run)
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
        initial_png = None
        expected_state = None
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
            if run.get("runtime_sha256") and fingerprint_runtime(find_lakesnes(args.lakesnes)) != run["runtime_sha256"]:
                raise ValueError("LakeSnes sources changed while preparing the checkpoint")
            if args.resume_from:
                state = args.rom.with_name(CHECKPOINT_NAME).read_bytes()
                reference = runtime.save_state()
                if len(reference) != len(state) or state_version(reference) != state_version(state):
                    raise ValueError("Checkpoint size or version does not match the active emulator")
                runtime.load_state(state)
                initial_png = args.rom.with_name("resume.png").read_bytes()
                expected_state = json.loads(args.rom.with_name("resume-probe.json").read_text())
            else:
                if args.sram and not runtime.load_sram(args.sram.read_bytes()):
                    raise ValueError("LakeSnes rejected the supplied SRAM size or cartridge type")
                runtime.reset(hard=True)
            initial_sram = runtime.read_sram() if args.export_sram else None
            execute_loop(runtime, out, run, choose=choose, read_screen=read_screen,
                         script=args.script_actions, endpoint=args.endpoint, model=args.model,
                         deadline=started + args.timeout, initial_png=initial_png,
                         expected_state=expected_state)
            if args.export_checkpoint:
                tail = run["steps"][-1]["after"] if run["steps"] else run["initial"]
                state = runtime.save_state()
                version = state_version(state)
                file = out / CHECKPOINT_NAME
                descriptor = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(descriptor, "wb") as handle:
                    handle.write(state)
                png = (out / tail["image"]).read_bytes()
                run["checkpoint"] = {
                    "path": CHECKPOINT_NAME, "format": CHECKPOINT_FORMAT, "version": version,
                    "bytes": len(state), "sha256": hashlib.sha256(state).hexdigest(),
                    "runtime_sha256": run["runtime_sha256"],
                    "timeline_frame": tail["timeline_frame"],
                    "observation": {"image": tail["image"], "bytes": len(png),
                                    "sha256": hashlib.sha256(png).hexdigest()},
                }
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
    history = []
    resume_data = None
    lakesnes = None
    runtime_sha = None
    start = {"kind": "cold_boot_supplied_sram" if args.sram else "cold_boot_blank_sram",
             "warmup_frames": args.warmup_frames, "timeline_frame": 0}
    if args.sram:
        start["sram"] = source_record(args.sram, sram_bytes)
    if args.export_checkpoint or args.resume_from:
        lakesnes = find_lakesnes(args.lakesnes).resolve()
        runtime_sha = fingerprint_runtime(lakesnes)
    if args.resume_from:
        start, state, png, probe, prior_history = load_prior_run(args.resume_from, rom_bytes, runtime_sha)
        resume_data = state, png, probe
        history = [] if args.fresh_memory else prior_history
        start["memory"] = "fresh_experiment" if args.fresh_memory else "continued"
        start["inherited_history_count"] = len(history)
    out = args.out or DEFAULT_OUTPUT / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out = out.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=False)
    (out / "frames").mkdir()
    run = {"schema": SCHEMA, "run_id": out.name, "status": "running",
           "mode": "model_control" if args.mode == "model" else "scripted_control",
           "runtime": "LakeSnes headless controller",
           "rom": source_record(args.rom, rom_bytes), "start": start,
           "limits": {"decisions": args.decisions, "max_frames": args.max_frames,
                      "wall_timeout": args.timeout, "model_timeout": args.model_timeout},
           "initial": None, "steps": [], "frames_run": 0, "decision_count": 0,
           "player_history": history,
           "stop_reason": None}
    if runtime_sha is not None:
        run["runtime_sha256"] = runtime_sha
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
        if lakesnes is not None:
            command.extend(("--lakesnes", str(lakesnes)))
        if args.sram:
            sram = Path(staging) / "campaign.srm"
            sram.write_bytes(sram_bytes)
            command.extend(("--sram", str(sram)))
        if resume_data is not None:
            state, png, probe = resume_data
            rom.with_name(CHECKPOINT_NAME).write_bytes(state)
            rom.with_name("resume.png").write_bytes(png)
            rom.with_name("resume-probe.json").write_text(json.dumps(probe))
        # A series starts this supervisor as its own group leader and owns
        # cleanup of every child in that group, including shim compilers.
        series_group = os.environ.get("OOS_CAMPAIGN_SERIES_PGID")
        in_series_group = series_group == str(os.getpgrp()) == str(os.getpid())
        with subprocess.Popen(command, start_new_session=not in_series_group) as child:
            try:
                returncode = child.wait(timeout=max(0.01, args.timeout - (time.monotonic() - started)))
            except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
                try:
                    if in_series_group:
                        child.kill()
                    else:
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
    parser.add_argument("--export-checkpoint", action="store_true",
                        help="Retain a local LakeSnes checkpoint and its compatible receipt")
    parser.add_argument("--resume-from", type=Path, metavar="RUN_JSON",
                        help="Restore the verified checkpoint exported by a previous run")
    parser.add_argument("--fresh-memory", action="store_true",
                        help="Resume state with empty player history as a separate experiment")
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
    parser.add_argument("--warmup-frames", type=int, help="Cold boot neutral frames (default: 600)")
    parser.add_argument("--_worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.resume_from and (args.sram or args.warmup_frames is not None):
        parser.error("--resume-from excludes --sram and --warmup-frames")
    if args.fresh_memory and (not args.resume_from or args.mode != "model"):
        parser.error("--fresh-memory requires a resumed model run")
    if args.warmup_frames is None:
        args.warmup_frames = 0 if args.resume_from else 600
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
