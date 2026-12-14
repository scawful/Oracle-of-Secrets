#!/usr/bin/env python3
"""Play a bounded local Oracle session with LakeSnes and retain decision keyframes."""
from __future__ import annotations

import argparse
from copy import deepcopy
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

try:
    import savestate_guard
except ImportError:
    _sg_qa_dir = str(Path(__file__).resolve().parent)
    if _sg_qa_dir not in sys.path:
        sys.path.insert(0, _sg_qa_dir)
    import savestate_guard

if __package__:
    from . import campaign_journal
    from .lakesnes_gauntlet import BUTTON_BITS, LakeSnesRuntime, find_lakesnes
else:
    import campaign_journal
    from lakesnes_gauntlet import BUTTON_BITS, LakeSnesRuntime, find_lakesnes

SCHEMA = "oracle.campaign-play.v1"
DIRECTIONS = frozenset(("up", "down", "left", "right"))
# Grabbing a switch requires A and the direction on the same controller frames.
# Keep this spelling identical for submitted batches and both replay paths.
SINGLE_BUTTONS = frozenset(("neutral", *(name.lower() for name in BUTTON_BITS)))
ACTIONS = SINGLE_BUTTONS | frozenset("a+" + direction for direction in DIRECTIONS)
SMOKE = ("start", "start", "a", "start", "a", "right", "down", "a")
STATE_KEYS = ("module", "sub", "bright_q", "indoors", "area", "room", "x", "y", "z",
              "game_state", "saved_world", "msg_sub", "message")
SRAM_CRYSTALS = 0x7EF37A
CHECKPOINT_NAME = "checkpoint.lssf"
CHECKPOINT_FORMAT = "LakeSnes LSSF"
CHECKPOINT_LIMIT = 16 * 1024 * 1024
CHECKPOINT_WRITE_RESERVE = 0.75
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


def matches_sram_export(run: dict, record: dict, rom_hash: str) -> bool:
    export = run["sram_export"]
    return (run["schema"] == SCHEMA and run["status"] == "complete"
            and run["rom"]["sha256"] == rom_hash
            and export["path"] == Path(record["source"]).name
            and export["bytes"] == record["bytes"] and export["sha256"] == record["sha256"])


def sram_parent(sram: Path, record: dict, rom_hash: str) -> dict | None:
    """Bind a campaign export to its producing receipt. Loose SRAM stays usable."""
    receipt = sram.resolve().with_name("run.json")
    try:
        raw = read_source(receipt, 32 * 1024 * 1024)
        parent = json.loads(raw)
        if matches_sram_export(parent, record, rom_hash):
            return source_record(receipt, raw)
    except (OSError, KeyError, TypeError, ValueError):
        pass
    return None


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


def load_prior_run(receipt: Path, rom_bytes: bytes, runtime_sha: str, *, policy_context=None) -> tuple:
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
        ckpt_path = receipt.parent / checkpoint["path"]
        savestate_guard.require_matching_savestate(
            ckpt_path,
            rom_sha256=hashlib.sha256(rom_bytes).hexdigest(),
            metadata={
                "rom_sha256": prior["rom"]["sha256"],
                "state_sha256": checkpoint["sha256"],
            },
        )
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
        if policy_context is not None:
            memory = prior.get("policy_memory", {})
            if not isinstance(memory, dict):
                raise ValueError("Invalid campaign policy memory")
            recorded = checkpoint.get("policy_memory_sha256")
            if recorded and recorded != memory_digest(memory):
                raise ValueError("Policy memory changed since checkpoint export")
            policy_context.update(mode=prior["mode"], key=prior.get("policy_key"), config=prior.get("policy"),
                                  verdict=prior.get("policy_result", {}),
                                  memory=memory if recorded else {})
        return start, state, png, tail["state"], history
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Invalid campaign checkpoint receipt") from exc


def memory_digest(memory):
    return hashlib.sha256(json.dumps(memory, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def resume_navigation(config, prior):
    """Carry a learned route across advisor changes, resetting only that advisor's budget."""
    from campaign_director import policy_key
    old = prior.get("config")
    if prior["key"] == policy_key(config):
        memory = dict(prior["memory"])
    elif (isinstance(old, dict) and prior["key"] == policy_key(old)
          and {k: v for k, v in old.items() if k not in ("until", "consult")}
          == {k: v for k, v in config.items() if k not in ("until", "consult")}):
        memory = {key: value for key, value in prior["memory"].items() if key != "local_consult"}
    else:
        return {}
    if prior["verdict"].get("status") == "blocked":
        for field in ("visual_errors", "still_picture", "active_line", "dialogue_cycle",
                      "settled_visits", "visual_detour", "motor", "walk_plan"):
            memory.pop(field, None)
    return memory


def capture(runtime: LakeSnesRuntime, out: Path, filename: str, timeline_start: int,
            *, image: bytes | None = None, observe=None, pictures=None) -> dict:
    relative = f"frames/{filename}.png"
    if pictures is not None:
        if image is None:
            pixels = runtime.screenshot_rgba()
        else:
            with Image.open(BytesIO(image)) as frame:
                pixels = frame.convert("RGBA").tobytes()
        digest = hashlib.sha256(pixels).digest()
        existing = pictures.get(digest)
        if existing is not None:
            relative = existing
        else:
            if image is not None:
                (out / relative).write_bytes(image)
            else:
                Image.frombytes("RGBA", (256, 224), pixels).save(out / relative)
            pictures[digest] = relative
    elif image is None:
        runtime.save_screenshot(out / relative)
    else:
        (out / relative).write_bytes(image)
    probe = runtime.probe()
    state = {key: probe[key] for key in STATE_KEYS}
    state["crystals"] = runtime.u8(SRAM_CRYSTALS)
    result = {"image": relative, "frame": runtime.frames_run,
              "timeline_frame": timeline_start + runtime.frames_run, "state": state}
    if observe is not None:
        result["observer"] = observe(runtime)
    return result


def valid_decision(value: dict, *, scripted=False) -> dict:
    if not isinstance(value, dict) or not isinstance(value.get("action"), str):
        raise ValueError("Controller decision must provide an action string")
    if value["action"] not in (ACTIONS if scripted else SINGLE_BUTTONS):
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
    decision = valid_decision(value, scripted=True)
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


class PlanningBudgetExpired(TimeoutError):
    """No action was dispatched before the cooperative planning boundary."""


def planning_timeout(error: Exception) -> bool:
    """Identify timeout errors without treating a bad model decision as a limit."""
    from campaign_model import CampaignModelError
    return (isinstance(error, (TimeoutError, subprocess.TimeoutExpired)) or
            isinstance(error, CampaignModelError) and str(error) == "model request timed out")


def execute_loop(runtime: LakeSnesRuntime, out: Path, run: dict, *, choose=None,
                 read_screen=None, script=SMOKE, endpoint="", model="", deadline: float,
                 initial_png: bytes | None = None, expected_state: dict | None = None,
                 director=None, observe=None, journal=None, pictures=None,
                 checkpoint_on_budget: bool = False, controls=None) -> None:
    """Drive only the controller API. Diagnostics are excluded from model history."""
    record = journal or (lambda output, receipt, _event: write_journal(output, receipt))
    limits = run["limits"]
    if run["start"]["warmup_frames"]:
        runtime.step(run["start"]["warmup_frames"])
    timeline_start = run["start"].get("timeline_frame", 0)
    before = run["initial"] = capture(runtime, out, "0000-initial", timeline_start, image=initial_png, observe=observe, pictures=pictures)
    if expected_state is not None and before["state"] != expected_state:
        raise ValueError("Restored runtime state disagrees with the checkpoint observation")
    run["frames_run"] = runtime.frames_run
    record(out, run, "initial")
    history = run.setdefault("player_history", [])
    def finish_if_reached():
        terminal = director.milestone(before) if director else None
        if not terminal:
            return False
        run.update(policy_result=terminal, stop_reason="objective_reached")
        return True

    def stop_at_budget():
        if (checkpoint_on_budget and run["steps"] and run["steps"][-1]["after"] is not None
                and run["steps"][-1]["after"]["frame"] == runtime.frames_run):
            run["stop_reason"] = "wall_budget_checkpoint"
            return
        raise PlanningBudgetExpired("Campaign wall budget ended without a resumable input boundary")

    for index in range(limits["decisions"]):
        if finish_if_reached():
            break
        capacity = limits["max_frames"] - runtime.frames_run
        if capacity <= 0:
            run["stop_reason"] = "frame_limit"
            break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            stop_at_budget()
            break
        schedule = None
        detail = {}
        # A timed-out planner may already have changed its scratch policy.
        # A cooperative checkpoint must carry memory from before that input.
        prior_memory = deepcopy(director.memory) if director and checkpoint_on_budget else None
        budget_limited = remaining <= limits["model_timeout"]

        def stop_after_planning():
            if prior_memory is not None:
                consultation = director.memory.get("local_consult")
                if consultation is not None:
                    prior_memory["local_consult"] = consultation
                director.memory.clear()
                director.memory.update(prior_memory)
            stop_at_budget()

        try:
            if director is not None:
                from campaign_director import timing
                observation = (out / before["image"]).read_bytes()
                timeout = min(limits["model_timeout"], remaining)
                if director.config["mode"] == "first-time":
                    pick = director.vision(observation, history, timeout, director.config["objective"])
                else:
                    consult_enabled = bool(director.config.get("consult"))
                    pre_plan = prior_memory
                    if consult_enabled and pre_plan is None:
                        pre_plan = deepcopy(director.memory)
                    pick = director.informed(runtime, before, observation, history, capacity, timeout)
                    if consult_enabled:
                        from campaign_consult import next_decision
                        planned = (timing(pick, director.config["profile"], dict(director.memory), capacity)
                                   if pick.get("skill") == "walk" else None)
                        alternate, receipt = next_decision(
                            director.config, director.memory, run["steps"], before, baseline=pick,
                            out=out, seconds_left=deadline - time.monotonic(),
                        )
                        if receipt is not None:
                            detail["consultation"] = {**receipt, "source_selected": alternate is not None}
                        if alternate and planned == {"button": alternate["action"],
                                                     "hold_frames": alternate["hold_frames"],
                                                     "release_frames": alternate["release_frames"]}:
                            # The advisor confirmed the original control. Keep its
                            # pending motor observation and apply the normal profile.
                            detail["consultation"]["kept_baseline"] = True
                        elif alternate is not None:
                            consultation = director.memory["local_consult"]
                            director.memory.clear()
                            director.memory.update(pre_plan)
                            director.memory["local_consult"] = consultation
                            motor = director.memory.get("motor")
                            if isinstance(motor, dict) and "pending" in motor:
                                director.memory["motor"] = {k: v for k, v in motor.items() if k != "pending"}
                            pick = alternate
                if time.monotonic() >= deadline:
                    raise PlanningBudgetExpired("Campaign planning reached the wall budget")
                if pick.get("status") in ("reached", "blocked"):
                    reason = pick.get("reason") or pick.get("evidence", {}).get("reason", "route blocked")
                    run.update(policy_result={"status": pick["status"], "reason": reason},
                               stop_reason="objective_reached" if pick["status"] == "reached" else "navigation_blocked")
                    break
                decision = valid_decision(pick)
                hold = pick["hold_frames"]
                release = pick["release_frames"]
                if any(type(t) is not int for t in (hold, release)) or not 1 <= hold <= 600 or not 0 <= release <= 600:
                    raise ValueError("Campaign policy returned invalid frame timing")
                schedule = timing(pick, director.config["profile"], director.memory, capacity)
                detail["skill"] = pick["skill"]
                if pick.get("evidence"):
                    detail["evidence"] = pick["evidence"]
            elif controls is not None and index >= len(script):
                schedule = controls.take(run, before, deadline)
                if schedule is None:
                    break
                decision = {"action": schedule["button"], "expectation": "", "cue": ""}
                run["script"].append(schedule["button"])
            elif choose is None:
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
                    raise PlanningBudgetExpired("Campaign planning reached the wall budget")
                budget_limited = remaining <= limits["model_timeout"]
                seen = [valid_decision(item, scripted=True) if read_screen else dict(item) for item in history]
                decision = choose(observation, seen,
                                  endpoint=endpoint, model=model,
                                  timeout=min(limits["model_timeout"], remaining))
        except Exception as error:
            expired = isinstance(error, PlanningBudgetExpired) or (
                budget_limited and time.monotonic() >= deadline and planning_timeout(error))
            if not checkpoint_on_budget or not expired:
                raise
            stop_after_planning()
            break
        if time.monotonic() >= deadline:
            stop_after_planning()
            break
        decision = valid_decision(decision, scripted=choose is None and director is None)
        schedule = schedule or input_schedule(decision["action"], capacity)
        event = {"step": index + 1, **decision, **detail, "input": schedule,
                 "before": before, "after": None}
        run["steps"].append(event)
        run["decision_count"] += 1
        record(out, run, "before")
        runtime.step(schedule["hold_frames"],
                     "" if schedule["button"] == "neutral" else schedule["button"].upper())
        runtime.step(schedule["release_frames"])
        before = event["after"] = capture(runtime, out, f"{index + 1:04d}-after", timeline_start, observe=observe, pictures=pictures)
        run["frames_run"] = runtime.frames_run
        consultation = event.get("consultation", {})
        if consultation.get("source_selected") and "expected_delta" in consultation:
            start, end = event["before"]["state"], before["state"]
            observed = [end[key] - start[key] for key in ("x", "y")]
            consultation["observed_delta"] = observed
            consultation["delta_matched"] = (observed == consultation["expected_delta"]
                                              and end["indoors"] == start["indoors"]
                                              and end["room" if end["indoors"] else "area"]
                                              == start["room" if start["indoors"] else "area"])
        if (choose is not None and read_screen is None) or (director and director.config["mode"] == "first-time"):
            outcome = compare_visible_pixels(observation, out / before["image"])
            event["visible_outcome"] = outcome
            decision = {**decision, "visible_outcome": outcome}
        history.append(decision)
        if len(history) > HISTORY_LIMIT:
            del history[:-HISTORY_LIMIT]
        record(out, run, "after")
    else:
        if not finish_if_reached():
            run["stop_reason"] = ("frame_limit" if runtime.frames_run >= limits["max_frames"]
                                  else "decision_limit")


def worker(args: argparse.Namespace, out: Path) -> int:
    import tripwires as tripwires_mod

    run = campaign_journal.recover(out)
    started = time.monotonic()
    runtime = None
    monitor = None
    edge_recorder = None
    try:
        from campaign_sessions import live_journal
        journal = live_journal(run.get("session_id"), out, campaign_journal.write)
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

        from campaign_progression import capture_observer
        director = None
        if "policy" in run:
            from campaign_director import CampaignDirector
            director = CampaignDirector(run["policy"], run["policy_memory"], endpoint=args.endpoint, model=args.model,
                                        rom=args.rom, lakesnes_dir=args.lakesnes)
        monitor = tripwires_mod.make_monitor(getattr(args, "tripwires", False), dump_dir=out / "tripwire")
        runtime = LakeSnesRuntime(args.rom.read_bytes(), lakesnes_dir=args.lakesnes, tripwires=monitor)
        with runtime:
            run["runtime_inputs"] = runtime.input_evidence
            if runtime.rom_sha256 != run["rom"]["sha256"]:
                raise ValueError("Loaded LakeSnes ROM differs from the campaign cartridge")
            if run.get("runtime_sha256") and fingerprint_runtime(find_lakesnes(args.lakesnes)) != run["runtime_sha256"]:
                raise ValueError("LakeSnes sources changed while preparing the checkpoint")
            if args.sram:
                raise ValueError("Campaign play requires a fresh file at file select")
            if args.resume_from:
                from campaign_controller_replay import EpisodeClock, bound_parent, chain, replay
                parent = bound_parent(run["start"])
                episodes = chain(parent, runtime.rom_sha256, run["runtime_sha256"])
                replay_started = time.monotonic()
                replay(runtime, episodes, ACTIONS, deadline=args._wall_deadline)
                run["replay_seconds"] = round(time.monotonic() - replay_started, 3)
                runtime = EpisodeClock(runtime)
            else:
                runtime.reset(hard=True)
            if getattr(args, "capture_overworld_edges", False):
                from overworld_edges import OverworldEdgeRecorder
                edge_recorder = OverworldEdgeRecorder(runtime, out / "overworld-edges")
                # Keep receipt-local cost and coverage observable, including
                # quiet episodes. Stop sampling at the resource limit, while
                # preserving the live controller route and partial evidence.
                capture_stats = {"report": "overworld-edges/edges.json", "clock": "episode_frame",
                                 "replayed_prefix_frames_excluded": run["start"]["timeline_frame"],
                                 "status": "recording", "frames_observed": 0, "observer_seconds": 0.0}
                run["overworld_edges"] = capture_stats
                def observe_edge(rt, stats, buttons):
                    start = time.perf_counter()
                    edge_recorder.observe(rt, stats, buttons)
                    capture_stats["frames_observed"] += 1
                    capture_stats["observer_seconds"] += time.perf_counter() - start
                    if capture_stats["frames_observed"] % 128 == 0:
                        size = sum(f.stat().st_size for f in edge_recorder.out.iterdir() if f.is_file())
                        if size >= 16 * 1024**2 or capture_stats["frames_observed"] >= 32768:
                            capture_stats["status"] = "coverage_limit"
                            runtime.frame_observer = None
                runtime.frame_observer = observe_edge
            else:
                run["overworld_edges"] = {"status": "disabled"}
            initial_sram = runtime.read_sram() if args.export_sram else None
            pictures = {}
            hard_deadline = args._wall_deadline if args._wall_deadline is not None else started + args.timeout
            reserve = min(CHECKPOINT_WRITE_RESERVE, args.timeout / 4) if args.export_checkpoint else 0
            run["limits"]["checkpoint_write_reserve"] = reserve
            controls = None
            if getattr(args, "live_controls", False):
                from campaign_controls import Controls
                controls = Controls(out, ACTIONS)
            execute_loop(runtime, out, run, choose=choose, read_screen=read_screen, controls=controls,
                         script=args.script_actions, endpoint=args.endpoint, model=args.model,
                         deadline=hard_deadline - reserve, initial_png=initial_png,
                         expected_state=expected_state, director=director, observe=capture_observer,
                         journal=journal, pictures=pictures,
                         checkpoint_on_budget=args.export_checkpoint)
            run["distinct_pictures"] = len(pictures)
            if director:
                from campaign_progression import suggest
                final_capture = run["steps"][-1]["after"] if run["steps"] else run["initial"]
                run["objectives"] = [obj["title"] for obj in suggest(final_capture)["objectives"]]
            if args.export_checkpoint:
                tail = run["steps"][-1]["after"] if run["steps"] else run["initial"]
                state = runtime.save_state()
                version = state_version(state)
                file = out / CHECKPOINT_NAME
                descriptor = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(descriptor, "wb") as handle:
                    handle.write(state)
                savestate_guard.stamp_savestate_sidecar(
                    file,
                    rom_path=args.rom,
                    rom_sha256=runtime.rom_sha256,
                )
                png = (out / tail["image"]).read_bytes()
                run["checkpoint"] = {
                    "path": CHECKPOINT_NAME, "format": CHECKPOINT_FORMAT, "version": version,
                    "bytes": len(state), "sha256": hashlib.sha256(state).hexdigest(),
                    "runtime_sha256": run["runtime_sha256"],
                    "timeline_frame": tail["timeline_frame"],
                    "observation": {"image": tail["image"], "bytes": len(png),
                                    "sha256": hashlib.sha256(png).hexdigest()},
                }
                if director:
                    run["checkpoint"]["policy_memory_sha256"] = memory_digest(run["policy_memory"])
            if args.export_sram:
                saved = runtime.read_sram()
                if saved:
                    (out / "cartridge.srm").write_bytes(saved)
                    run["sram_export"] = {
                        "path": "cartridge.srm", "kind": "cartridge_sram",
                        "sha256": hashlib.sha256(saved).hexdigest(), "bytes": len(saved),
                        "changed_since_start": saved != initial_sram,
                    }
        from campaign_controller_replay import require_fresh_inputs
        require_fresh_inputs(run["runtime_inputs"], run["rom"]["sha256"])
        run["status"] = "complete"
    except PlanningBudgetExpired as exc:
        run.update(status="timed_out", stop_reason="wall_budget_without_checkpoint", error=str(exc))
    except TimeoutError as exc:
        in_flight = run["steps"] and run["steps"][-1]["after"] is None
        run.update(status="timed_out",
                   stop_reason="inflight_input_timeout" if in_flight else "execution_timeout",
                   error=str(exc))
    except Exception as exc:
        from campaign_model import CampaignModelError
        run.update(status="failed",
                   stop_reason="model_error" if isinstance(exc, CampaignModelError) else "error",
                   error=f"{type(exc).__name__}: {exc}"[:1500])
    finally:
        # A monitor can stop the native clock mid-replay. The resulting pose
        # mismatch is secondary to the first hit and its diagnostic artifacts.
        run.update(tripwires_mod.receipt_summary(monitor))
        if tripwires_mod.tripped(monitor):
            if run.get("error"):
                run["secondary_error"] = run["error"]
            hit = monitor.first_hit
            run.update(status="failed", stop_reason=f"tripwire:{hit.name}",
                       error=f"Tripwire {hit.name}: {hit.reason}")
        if args.export_checkpoint and run["status"] != "complete":
            run.pop("checkpoint", None)
            (out / CHECKPOINT_NAME).unlink(missing_ok=True)
        if runtime is not None:
            run["frames_run"] = runtime.frames_run
        run["wall_seconds"] = round(time.monotonic() - started, 3)
        from campaign_consult import AUDIT_NAME
        if (out / AUDIT_NAME).is_file():
            run["consultation_audit"] = AUDIT_NAME
        if edge_recorder is not None:
            if capture_stats["status"] == "recording":
                capture_stats["status"] = "complete" if run["status"] == "complete" else "partial"
            capture_stats["observer_seconds"] = round(capture_stats["observer_seconds"], 6)
        campaign_journal.write(out, run, "final")
        if getattr(args, "live_controls", False):
            (out / "controls.json").unlink(missing_ok=True)
        if edge_recorder is not None:
            try:
                edge_recorder.close(run_path=out / "run.json" if run["status"] == "complete" else None)
            except (OSError, ValueError) as exc:
                run.update(status="failed", stop_reason="edge_capture_binding", error=str(exc))
                campaign_journal.write(out, run, "final")
    return 0 if run["status"] == "complete" else 1


def supervisor(args: argparse.Namespace, original: list[str]) -> int:
    started = time.monotonic()
    rom_bytes = read_source(args.rom, 16 * 1024 * 1024)
    rom_record = source_record(args.rom, rom_bytes)
    if args.expected_rom_sha256 and rom_record["sha256"] != args.expected_rom_sha256:
        raise ValueError("The input ROM changed after pin verification")
    if args.sram:
        raise ValueError("Campaign play requires a fresh file at file select")
    from campaign_director import options, policy_key
    config = options(args) if args.mode in ("first-time", "informed") else None
    from campaign_consult import config_from_args
    consult = config_from_args(args)
    if consult is not None:
        config["consult"] = consult
    key = policy_key(config) if config else None
    memory = {}
    history = []
    lakesnes = find_lakesnes(args.lakesnes).resolve()
    runtime_sha = fingerprint_runtime(lakesnes)
    start = {"kind": "cold_boot_blank_sram", "warmup_frames": args.warmup_frames, "timeline_frame": 0}
    if args.resume_from:
        from campaign_controller_replay import START_KIND, chain
        parent_path, prior = chain(args.resume_from, rom_record["sha256"], runtime_sha)[-1]
        tail = prior["steps"][-1]["after"] if prior["steps"] else prior["initial"]
        start = {"kind": START_KIND, "warmup_frames": 0, "timeline_frame": tail["timeline_frame"],
                 "prior_run": {**source_record(parent_path, read_source(parent_path, 32 * 1024**2)),
                               "run_id": prior["run_id"]}}
        prior_history = [history_entry(item) for item in prior["player_history"][-HISTORY_LIMIT:]]
        prior_policy = {"mode": prior["mode"], "key": prior.get("policy_key"), "config": prior.get("policy"),
                        "verdict": prior.get("policy_result", {}), "memory": prior.get("policy_memory", {})}
        fresh = args.fresh_memory or (prior_policy["mode"] == "informed_control" and args.mode != "informed")
        history = [] if fresh else prior_history
        if config and not fresh:
            memory = resume_navigation(config, prior_policy)
        start["memory"] = "fresh_experiment" if fresh else "continued"
        start["inherited_history_count"] = len(history)
    out = args.out or DEFAULT_OUTPUT / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out = out.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=False)
    (out / "frames").mkdir()
    run = {"schema": SCHEMA, "run_id": out.name, "status": "running",
           "mode": {"model": "model_control", "first-time": "model_control", "informed": "informed_control",
                    "scripted": "scripted_control"}[args.mode],
           "runtime": "LakeSnes headless controller",
           "rom": rom_record, "start": start,
           "limits": {"decisions": args.decisions, "max_frames": args.max_frames,
                      "wall_timeout": args.timeout, "model_timeout": args.model_timeout},
           "initial": None, "steps": [], "frames_run": 0, "decision_count": 0,
           "player_history": history,
           "stop_reason": None}
    if runtime_sha is not None:
        run["runtime_sha256"] = runtime_sha
    if args._session_id:
        run["session_id"] = args._session_id
    if config:
        run.update(policy=config, policy_key=key, policy_memory=memory)
    if args.mode != "scripted":
        run["model"] = args.model
        run["perception"] = args.perception
    else:
        run["script"] = args.script_actions
        if getattr(args, "live_controls", False):
            run["control_batches"] = 0
    campaign_journal.write(out, run, "start")
    print(out / "run.json", flush=True)

    with tempfile.TemporaryDirectory(prefix="oos-campaign-input-",
                                     dir=os.environ.get("OOS_CAMPAIGN_STAGE_ROOT")) as staging:
        rom = Path(staging) / "campaign.sfc"
        rom.write_bytes(rom_bytes)
        hard_deadline = started + args.timeout
        command = [sys.executable, str(Path(__file__).resolve()), *original,
                   "--_worker", "--_wall-deadline", str(hard_deadline),
                   "--out", str(out), "--rom", str(rom)]
        if lakesnes is not None:
            command.extend(("--lakesnes", str(lakesnes)))
        # A series starts this supervisor as its own group leader and owns
        # cleanup of every child in that group, including shim compilers.
        series_group = os.environ.get("OOS_CAMPAIGN_SERIES_PGID")
        in_series_group = series_group == str(os.getpgrp()) == str(os.getpid())
        with subprocess.Popen(command, start_new_session=not in_series_group) as child:
            try:
                returncode = child.wait(timeout=max(0.01, hard_deadline - time.monotonic()))
            except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
                try:
                    if in_series_group:
                        child.kill()
                    else:
                        os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait()
                run = campaign_journal.recover(out)
                if args.export_checkpoint:
                    run.pop("checkpoint", None)
                    (out / CHECKPOINT_NAME).unlink(missing_ok=True)
                interrupted = isinstance(exc, KeyboardInterrupt)
                run.update(status="failed" if interrupted else "timed_out",
                           stop_reason="interrupted" if interrupted else "wall_timeout",
                           wall_seconds=round(time.monotonic() - started, 3))
                campaign_journal.write(out, run, "final")
                return 1
        if returncode:
            run = campaign_journal.recover(out)
            if run["status"] == "running":
                run.update(status="failed", stop_reason="worker_exit",
                           error=f"Worker exited with status {returncode}")
                campaign_journal.write(out, run, "final")
    return returncode


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True)
    parser.add_argument("--out", type=Path, help="Fresh run directory (default: AFS campaign_play_runs)")
    parser.add_argument("--owner", default=os.environ.get("AFS_AGENT_NAME") or os.environ.get("AGENT_NAME") or "Campaign Playtester")
    parser.add_argument("--label", help="Name this standalone session and its saved state")
    parser.add_argument("--lakesnes", type=Path, help="LakeSnes source checkout")
    parser.add_argument("--expected-rom-sha256", help="Require the staged cartridge to match this digest")
    parser.add_argument("--sram", type=Path, help="Legacy seed argument; agent campaigns require blank SRAM")
    parser.add_argument("--capture-overworld-edges", action=argparse.BooleanOptionalAction, default=None,
                        help="Passively record outdoor crossings during this episode and bind them to its controls")
    parser.add_argument("--export-checkpoint", action="store_true",
                        help="Retain a local LakeSnes checkpoint and its compatible receipt")
    parser.add_argument("--resume-from", type=Path, metavar="RUN_JSON",
                        help="Replay a previous fresh-file campaign from power-on using its recorded controls")
    parser.add_argument("--fresh-memory", action="store_true",
                        help="Start a new player history after replaying the controller route")
    parser.add_argument("--export-sram", action="store_true",
                        help="Retain actual cartridge SRAM from the end of the run")
    from campaign_director import add_options
    add_options(parser)
    from campaign_consult import add_options as add_consult_options, config_from_args
    add_consult_options(parser)
    parser.add_argument("--perception", choices=("vision", "ocr"), default="vision")
    parser.add_argument("--live-controls", action="store_true",
                        help="Wait for timed buttons in this episode after the optional script")
    parser.add_argument("--script", help="Comma-separated scripted controls (default: built-in smoke)")
    parser.add_argument("--endpoint", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--model-timeout", type=float, default=20)
    parser.add_argument("--decisions", type=int, default=8)
    parser.add_argument("--max-frames", type=int, default=1600)
    parser.add_argument("--warmup-frames", type=int, help="Cold boot neutral frames (default: 600)")
    import tripwires as tripwires_mod
    tripwires_mod.add_cli_flag(parser)
    parser.add_argument("--_worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--_session-id", help=argparse.SUPPRESS)
    parser.add_argument("--_wall-deadline", type=float, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.capture_overworld_edges is None:
        args.capture_overworld_edges = args.mode == "informed"
    if args.sram:
        parser.error("Agent campaign play requires blank SRAM and a new file at file select")
    if args.resume_from and (args.sram or args.warmup_frames is not None):
        parser.error("--resume-from excludes --sram and --warmup-frames")
    if args.fresh_memory and (not args.resume_from or args.mode == "scripted"):
        parser.error("--fresh-memory requires a resumed model run")
    if args.warmup_frames is None:
        args.warmup_frames = 0 if args.resume_from else 600
    args.script_actions = tuple(args.script.split(",")) if args.script is not None else SMOKE
    if args.live_controls:
        if args.mode != "scripted" or not args.tripwires or args.export_checkpoint or not args.expected_rom_sha256:
            parser.error("--live-controls needs scripted mode, a pinned ROM, --tripwires and no checkpoint")
        if args.script is None:
            args.script_actions = ()
    if any(action not in ACTIONS for action in args.script_actions):
        parser.error("--script includes an unsupported action")
    # A return trip with the Jar takes more than 512 navigation decisions.
    # Avoid an extra cold replay mid-route without extending any model budget.
    local_trip = (args.live_controls or
                  (args.mode == "informed" and (args.route or args.until)))
    guarded = (args.expected_rom_sha256 and args.tripwires and not args.export_checkpoint
               and not args.model and not args.endpoint and args.consult_model is None)
    decision_limit = 1536 if local_trip and guarded else 512
    if not 1 <= args.decisions <= decision_limit or len(args.script_actions) > 512:
        parser.error(f"Use 1–{decision_limit} decisions and at most 512 scripted inputs")
    if not 1 <= args.max_frames <= 120000 or not 0 <= args.warmup_frames <= min(1800, args.max_frames):
        parser.error("Use 1–120000 max frames and 0–1800 warmup frames within that budget")
    if not 0 < args.model_timeout <= 3600 or not 0 < args.timeout <= 3600:
        parser.error("Use positive timeouts up to 3600 seconds")
    if args.mode == "informed" and (bool(args.endpoint) != bool(args.model) or args.script is not None):
        parser.error("Informed mode accepts a paired endpoint and model and excludes --script")
    if args.mode in ("first-time", "informed") and args.perception != "vision":
        parser.error("Navigation mode requires vision")
    if args.mode in ("scripted", "model") and (args.route or args.until or args.objective or args.profile != "average"):
        parser.error("Campaign objectives and profiles require first-time or informed mode")
    if args.mode in ("model", "first-time") and (args.script is not None or not args.endpoint or not args.model):
        parser.error("Model mode requires --endpoint and --model and excludes --script")
    if args._wall_deadline is not None and not args._worker:
        parser.error("Internal worker deadline requires worker mode")
    if args._worker and args.out is None:
        parser.error("Internal worker requires a run directory")
    try:
        config_from_args(args)
    except ValueError as error:
        parser.error(str(error))
    return args


def main() -> int:
    argv = sys.argv[1:]
    args = parse_args(argv)
    if args._worker:
        return worker(args, args.out)
    in_series = os.environ.get("OOS_CAMPAIGN_SERIES_PGID") == str(os.getpgrp()) == str(os.getpid())
    session = None
    code = 1
    try:
        if not in_series:
            import campaign_sessions
            args.out = (args.out or DEFAULT_OUTPUT / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")).resolve()
            if args.out.exists():
                raise FileExistsError(f"Campaign output already exists: {args.out}")
            args.export_sram = True
            argv = [*argv, "--export-sram"]
            session = campaign_sessions.start(args.owner, args.label or "Campaign episode", args.out,
                                              args.timeout, args.out / "run.json")
            args._session_id = session
            campaign_sessions.session_records.set_progress(
                session, "Playing episode", receipt=str(args.out / "run.json"),
                journal=str(args.out / "run.events.jsonl"))
        code = supervisor(args, argv)
        if session and code == 0:
            path = args.out / "run.json"
            run = campaign_sessions.campaign_report.load_run(path)
            if run.get("checkpoint"):
                campaign_sessions.publish(session, path, run, args.out / "bookmark.json", {}, args.label)
        return code
    except (OSError, ValueError) as exc:
        code = 1
        print(exc, file=sys.stderr)
        return 1
    finally:
        if session:
            campaign_sessions.session_records.set_state(session, "done" if code == 0 else "failed", exit_code=code)


if __name__ == "__main__":
    raise SystemExit(main())
