#!/usr/bin/env python3
"""Run one controller smoke check per named dungeon fixture on an exact ROM."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import sys
import time

from campaign_atlas import OverworldContext
from campaign_motor import DIRECTIONS
from campaign_play import (
    CHECKPOINT_FORMAT, CHECKPOINT_LIMIT, CHECKPOINT_NAME, SCHEMA as RUN_SCHEMA,
    SRAM_CRYSTALS, STATE_KEYS,
    fingerprint_runtime, load_prior_run, read_source, source_record, state_version, write_journal,
)
from campaign_sessions import publish, session_records, start as start_session
from campaign_progression import GRAPH_PATH, capture_observer
from lakesnes_gauntlet import LakeSnesRuntime, find_lakesnes, make_minimal_sram

try:
    import savestate_guard
except ImportError:
    _sg_qa_dir = str(Path(__file__).resolve().parent)
    if _sg_qa_dir not in sys.path:
        sys.path.insert(0, _sg_qa_dir)
    import savestate_guard

CHECKPOINTS = Path(__file__).resolve().parents[2] / "Data/debug/checkpoints.json"
SCHEMA = "oracle.campaign-survey.v1"
ACTION = {"button": "up", "hold_frames": 12, "release_frames": 8}
SETUP_LIMIT = 300
MAX_WALL_SECONDS = 180
EXTRAS = {
    "S0": ("Shrine of Origins", "origins"),
    "S1": ("Shrine of Wisdom", "jump-shrine-wisdom"),
    "S2": ("Shrine of Power", "jump-shrine-power"),
    "S3": ("Shrine of Courage", "jump-shrine-courage"),
    "FORTRESS": ("Fortress of Secrets", "fortress-open"),
}
STOPS = tuple(f"D{i}" for i in range(1, 9)) + tuple(EXTRAS)


def select_stops(text: str | None) -> tuple[str, ...]:
    if text is None:
        return STOPS
    stops = tuple(part.strip().upper() for part in text.split(","))
    if len(set(stops)) != len(stops) or any(stop not in STOPS for stop in stops):
        raise ValueError("--stops takes distinct comma-separated D1–D8, S0–S3 or FORTRESS")
    return stops


def resolve_stop(stop: str, graph: dict, checkpoints: dict, entrances: list[dict]) -> dict:
    """Select a mapping from the compiled ROM, with an explicit named record."""
    if stop in EXTRAS:
        name, seed = EXTRAS[stop]
        anchor, overworld = None, None
    else:
        entry = next(data for key, data in graph["dungeon_item_timeline"].items()
                     if key.startswith(stop + "_"))
        name = entry["name"]
        anchor, overworld = (int(entry[key], 16) for key in ("entrance_room", "overworld_map"))
        seed = "jump-d8-sky" if stop == "D8" else stop.lower() + "-entrance"
    fixture = next((entry for entry in checkpoints["checkpoints"] if entry["id"] == seed), None)
    result = {"stop": stop, "name": name, "named_checkpoint": seed,
              "graph_room": anchor, "graph_map": overworld, "status": "unsupported"}
    if not fixture or "entrance" not in fixture["location"] or "room" not in fixture["expect"]:
        return {**result, "reason": "no concrete named entrance checkpoint"}
    named_id = int(fixture["location"]["entrance"], 16)
    named_room = int(fixture["expect"]["room"], 16)
    result.update(named_entrance=named_id, named_room=named_room,
                  named_progression_writes_applied=False)
    named = [row for row in entrances if row["entrance_id"] == named_id and row["room_id"] == named_room]
    if anchor is None or anchor == named_room:
        candidates, reason = named, "named entrance and compiled room agree"
    else:
        candidates = [row for row in entrances if row["room_id"] == anchor
                      and overworld in (row["map_id"], row["parent_id"])]
        reason = "compiled graph anchor differs from named checkpoint room"
        if stop == "D8" and not candidates:
            candidates = [row for row in named if overworld in (row["map_id"], row["parent_id"])]
            reason = "named Sky entrance room is an alternate to the unbound graph anchor"
    # Repeated triggers for the same loader/room/map do not change this indoor fixture.
    routes = {(row["entrance_id"], row["room_id"], row["map_id"]) for row in candidates}
    if len(routes) != 1:
        return {**result, "reason": "no matching live ROM entrance trigger" if not routes
                else "multiple distinct compiled entrance mappings"}
    entrance, room, map_ = routes.pop()
    return {**result, "status": "pending", "reason": reason, "entrance": entrance,
            "fixture_room": room, "compiled_map": map_, "matching_triggers": len(candidates)}


def bind_seed_room(row: dict, room: int, entrances: list[dict]) -> None:
    """Use the producer's verified room when the compiled trigger is unambiguous."""
    row["verified_seed_room"] = room
    if row.get("fixture_room") == room:
        return
    matches = [entry for entry in entrances if entry["room_id"] == room]
    routes = {(entry["entrance_id"], entry["map_id"]) for entry in matches}
    if len(routes) != 1:
        raise ValueError(f"Verified seed room {room:#x} lacks a unique compiled entrance")
    entrance, map_ = routes.pop()
    row.update(status="pending", reason="producer-verified seed room and compiled entrance agree",
               entrance=entrance, fixture_room=room, compiled_map=map_, matching_triggers=len(matches))


def gameplay(runtime) -> dict:
    state = runtime.probe()
    return {**{key: state[key] for key in STATE_KEYS}, "crystals": runtime.u8(SRAM_CRYSTALS)}


def picture(runtime, directory: Path, name: str) -> dict:
    path = directory / name
    runtime.save_screenshot(path)
    image = path.read_bytes()
    return {"path": name, "bytes": len(image), "sha256": hashlib.sha256(image).hexdigest()}


def settled(state: dict) -> bool:
    return state["module"] in (7, 9, 11) and state["sub"] == 0 and state["bright_q"] == 15


def scene(state: dict) -> tuple[int, int]:
    return state["indoors"], state["room"] if state["indoors"] else state["area"]


def delta(before: dict, after: dict) -> list[int]:
    return [after[axis] - before[axis] for axis in ("x", "y")]


def directional_delta(before: dict, after: dict, button: str) -> int:
    dx, dy = DIRECTIONS[button]
    x, y = delta(before, after)
    return dx * x + dy * y


def classify(before: dict, after: dict, neutral: dict, button: str) -> tuple[str, str]:
    if not settled(after):
        return "blocked", (f"one input did not settle, module 0x{after['module']:02X}, "
                           f"submodule 0x{after['sub']:02X}")
    if not settled(neutral) or scene(neutral) != scene(before):
        return "blocked", "neutral control left the original settled scene"
    if scene(after) != scene(before):
        return "transitioned", "input reached a different settled scene while neutral stayed"
    motion = directional_delta(before, after, button)
    if motion <= 0:
        if motion < 0:
            return "blocked", "Link moved opposite the explicit input"
        return "blocked", "input produced no forward displacement"
    if motion <= directional_delta(before, neutral, button):
        return "blocked", "neutral motion equaled or exceeded the measured forward displacement"
    return "moved", "input advanced Link beyond matched neutral drift"


def write_fixture(directory: Path, row: dict, state: bytes, placed_frame: int,
                  report: dict, observer: dict) -> tuple[Path, dict]:
    """Export the placed state and initial picture as a zero-input campaign origin."""
    if len(state) > CHECKPOINT_LIMIT:
        raise ValueError("Placed fixture exceeded checkpoint size limit")
    version = state_version(state)
    out = directory / "fixtures" / row["stop"]
    out.mkdir(parents=True, exist_ok=False)
    image = row["before_picture"]
    still = "initial.png"
    # Keep the survey's established frame path and one copy of its PNG data.
    os.link(directory / image["path"], out / still)
    ckpt_file = out / CHECKPOINT_NAME
    descriptor = os.open(ckpt_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as file:
        file.write(state)
    savestate_guard.stamp_savestate_sidecar(ckpt_file, rom_sha256=report["rom"]["sha256"])
    run = {
        "schema": RUN_SCHEMA, "run_id": f"fixture-{row['stop'].lower()}", "mode": "scripted_control",
        "status": "complete", "rom": report["rom"], "runtime_sha256": report["runtime_sha256"],
        "start": {"kind": "placed_lakesnes_fixture", "warmup_frames": 0, "timeline_frame": 0,
                  "placement": {"stop": row["stop"], "name": row["name"], "entrance": row["entrance"],
                                "room": row["fixture_room"], "compiled_map": row["compiled_map"],
                                "emulator_frame": placed_frame, "base": report["base"], "earned": False}},
        "initial": {"frame": 0, "timeline_frame": 0, "image": still, "state": row["before"],
                    "observer": observer},
        "frames_run": 0, "decision_count": 0, "limits": {}, "steps": [], "player_history": [],
        "stop_reason": "fixture_placed",
        "checkpoint": {"path": CHECKPOINT_NAME, "format": CHECKPOINT_FORMAT, "version": version,
                       "bytes": len(state), "sha256": hashlib.sha256(state).hexdigest(),
                       "runtime_sha256": report["runtime_sha256"], "timeline_frame": 0,
                       "observation": {"image": still, "bytes": image["bytes"], "sha256": image["sha256"]}},
    }
    write_journal(out, run)
    return out / "run.json", run


def exercise(
    runtime,
    base: bytes,
    directory: Path,
    row: dict,
    on_placement,
    *,
    base_path: Path | None = None,
    base_meta: dict | None = None,
) -> None:
    savestate_guard.require_matching_savestate_bytes(
        base,
        rom_sha256=runtime.rom_sha256,
        state_path=base_path,
        metadata=base_meta,
    )
    runtime.load_state(base, state_path=base_path, metadata=base_meta)
    runtime.enter_entrance(row["entrance"], row["fixture_room"], max_frames=SETUP_LIMIT)
    before = row["before"] = gameplay(runtime)
    if not settled(before) or before["indoors"] != 1 or before["room"] != row["fixture_room"]:
        row.update(status="blocked", reason="named placement did not reach the expected settled room")
        return
    row["placement"] = "memory-only entrance loader; no progression writes; not earned entry"
    observer = capture_observer(runtime)
    row["inherited"] = {**observer, "crystals": before["crystals"]}
    row["before_picture"] = picture(runtime, directory, row["stop"] + "-before.png")
    row["input"] = dict(ACTION)
    placed = runtime.save_state()
    start = runtime.frames_run
    on_placement(row, placed, start, observer)
    runtime.step(ACTION["hold_frames"], ACTION["button"].upper())
    runtime.step(ACTION["release_frames"])
    after = row["after"] = gameplay(runtime)
    row["after_picture"] = picture(runtime, directory, row["stop"] + "-after.png")
    stop = runtime.frames_run
    savestate_guard.require_matching_savestate_bytes(placed, rom_sha256=runtime.rom_sha256)
    runtime.load_state(placed)
    length = ACTION["hold_frames"] + ACTION["release_frames"]
    runtime.step(length)
    neutral = gameplay(runtime)
    row["counterfactual"] = {
        "button": "neutral", "frames": length, "endpoint": neutral,
        "delta": delta(before, neutral), "placed_state_sha256": hashlib.sha256(placed).hexdigest(),
    }
    # frames_run counts actual emulator work and does not rewind on load_state.
    # Both logical intervals branch from the same saved fixture frame.
    row["frame_numbers"] = {"placed": start, "input_endpoint": stop,
                            "neutral_endpoint": runtime.frames_run,
                            "logical_endpoint_for_both": start + length}
    row["input_delta"] = delta(before, after)
    if scene(before) == scene(after) == scene(neutral):
        button = ACTION["button"]
        row["forward_pixels"] = {"input": directional_delta(before, after, button),
                                 "neutral": directional_delta(before, neutral, button),
                                 "matched_difference": directional_delta(neutral, after, button)}
    row["status"], row["result"] = classify(before, after, neutral, ACTION["button"])


def render(report: dict) -> str:
    lines = ["# Oracle fixture coverage", "", f"ROM SHA-256 {report['rom']['sha256']}.", "",
             report["scope"], "",
             "| Stop | Compiled placement | Inherited state | Result | Frame pair |",
             "| --- | --- | --- | --- | --- |"]
    for row in report["stops"]:
        mapping = (f"0x{row['entrance']:02X} → 0x{row['fixture_room']:03X} (map 0x{row['compiled_map']:02X})"
                   if "entrance" in row else "—")
        reason = row.get("result", row["reason"])
        if "result" in row and row["reason"] != "named entrance and compiled room agree":
            reason += f". {row['reason']}"
        pictures = " · ".join(f"[{key.removesuffix('_picture')}]({row[key]['path']})"
                              for key in ("before_picture", "after_picture") if key in row)
        if row.get("fixture"):
            pictures += f" · [resume fixture]({row['fixture']['receipt']})"
        inherited = "—"
        if "inherited" in row:
            inherited = (f"Game state {row['before']['game_state']}, "
                         f"crystals 0x{row['inherited']['crystals']:02X}")
        if row["status"] == "moved":
            dx = row["after"]["x"] - row["before"]["x"]
            dy = row["after"]["y"] - row["before"]["y"]
            neutral = row["counterfactual"]["delta"]
            reason += (f". Input delta ({dx:+d}, {dy:+d}), "
                       f"neutral ({neutral[0]:+d}, {neutral[1]:+d})")
        lines.append(f"| {row['stop']} {row['name']} | {mapping} | {inherited} | "
                     f"{row['status']}. {reason} | {pictures} |")
    if report.get("error"):
        lines.extend(("", f"Survey ended early. {report['error']}"))
    lines.extend(("", "Inherited flags, inventory, matched neutral endpoints, frame numbers and image hashes "
                  "are in the [JSON receipt](coverage.json)."))
    return "\n".join(lines) + "\n"


def survey(args) -> int:
    start = time.monotonic()
    source = args.rom.resolve(strict=True)
    if not source.is_file():
        raise ValueError("Survey ROM must be a regular file")
    rom = read_source(source, 16 * 1024 * 1024)
    if args.rom_sha256 and hashlib.sha256(rom).hexdigest() != args.rom_sha256.lower():
        raise ValueError("Survey ROM differs from --rom-sha256")
    graph_bytes = read_source(GRAPH_PATH, 1 << 20)
    checkpoint_bytes = read_source(CHECKPOINTS, 1 << 20)
    graph = json.loads(graph_bytes)
    named = json.loads(checkpoint_bytes)
    if graph["schema_version"] != 1 or named["schema"] != "oracle-debug-checkpoints/1":
        raise ValueError("Unsupported progression or checkpoint schema")
    entrances = OverworldContext(rom).read_entrances()
    rows = [resolve_stop(stop, graph, named, entrances) for stop in args.stop_ids]
    lakesnes = find_lakesnes(args.lakesnes).resolve()
    runtime = fingerprint_runtime(lakesnes)
    base, base_setup = None, {"kind": "minimal synthetic boot SRAM", "earned": False,
                             "sram_sha256": hashlib.sha256(make_minimal_sram()).hexdigest()}
    seed = None
    if args.seed_sram:
        if len(args.stop_ids) != 1 or not args.seed_sha256:
            raise ValueError("--seed-sram requires one stop and its --seed-sha256")
        seed = read_source(args.seed_sram, 8192)
        if len(seed) != 8192 or hashlib.sha256(seed).hexdigest() != args.seed_sha256:
            raise ValueError("Fixture SRAM size or SHA-256 does not match")
        base_setup = {"kind": "synthetic stop SRAM", "earned": False,
                      "sram": source_record(args.seed_sram, seed)}
    if args.verified_seed_room is not None:
        if seed is None or not args.rom_sha256:
            raise ValueError("--verified-seed-room requires a checked SRAM and ROM hash")
        bind_seed_room(rows[0], args.verified_seed_room, entrances)
    base_path = None
    base_meta = None
    if args.resume_from:
        setup, base, _, _, _ = load_prior_run(args.resume_from, rom, runtime)
        prior_doc = json.loads(read_source(args.resume_from, 32 * 1024 * 1024))
        base_path = args.resume_from.parent / setup["checkpoint"]["path"]
        base_meta = {
            "rom_sha256": prior_doc["rom"]["sha256"],
            "state_sha256": setup["checkpoint"]["sha256"],
        }
        savestate_guard.require_matching_savestate(
            base_path,
            rom_sha256=hashlib.sha256(rom).hexdigest(),
            metadata=base_meta,
        )
        base_setup = {"kind": "verified same-ROM campaign checkpoint",
                      "prior_run": setup["prior_run"], "checkpoint_sha256": hashlib.sha256(base).hexdigest()}
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    report = {"schema": SCHEMA, "eligible_for_campaign_proof": False,
              "rom": source_record(source, rom), "runtime_sha256": runtime,
              "graph": source_record(GRAPH_PATH, graph_bytes),
              "named_checkpoints": source_record(CHECKPOINTS, checkpoint_bytes),
              "base": base_setup, "stops": rows, "status": "running",
              "budgets": {"wall_seconds": args.timeout, "setup_frames": SETUP_LIMIT,
                          "inputs_per_stop": 1,
                          "neutral_frames_per_stop": ACTION["hold_frames"] + ACTION["release_frames"],
                          **ACTION},
              "scope": "Each mapped stop starts with a separate in-memory fixture placement. "
                       "One ordinary input is compared with neutral input from the same placed state. "
                       "No result establishes a dungeon clear or earned progression."}
    recording = out / "coverage.json"
    session = start_session(args.owner, "Campaign fixture survey", out, args.timeout, recording)
    report["session"] = session
    session_records.set_state(session, "running", rom=report["rom"], runtime_sha256=runtime)
    session_records.set_recording(session, recording, kind="fixture coverage and checkpoints")
    cache = {}

    def save_placement(row, state, placed_frame, observer):
        path, run = write_fixture(out, row, state, placed_frame, report, observer)
        bookmark = path.with_name("bookmark.json")
        publish(session, path, run, bookmark, cache, f"{row['stop']} {row['name']} entrance")
        row["fixture"] = {"receipt": str(path.relative_to(out)), "bookmark": str(bookmark.relative_to(out)),
                          "checkpoint_sha256": run["checkpoint"]["sha256"], "provenance": "fixture"}

    try:
        if any(row["status"] == "pending" for row in rows):
            with LakeSnesRuntime(rom, lakesnes_dir=lakesnes) as console:
                if base is None:
                    if seed is not None and not console.load_sram(seed):
                        raise RuntimeError("Native runtime refused fixture SRAM")
                    console.boot_to_playable(use_cache=False, seed_sram=seed is None)
                    base = console.save_state()
                for row in rows:
                    if row["status"] == "pending":
                        session_records.set_progress(session, f"Checking {row['stop']} {row['name']}",
                                                     stop=row["stop"], receipt=str(recording))
                        exercise(console, base, out, row, save_placement, base_path=base_path, base_meta=base_meta)
        report["status"] = "complete"
    except (OSError, RuntimeError, ValueError) as error:
        report.update(status="incomplete", error=str(error)[:500])
    except KeyboardInterrupt:
        report.update(status="incomplete", error="interrupted")
    finally:
        for row in rows:
            if row["status"] == "pending":
                row.update(status="not_run", reason="survey ended before this fixture")
        report["wall_seconds"] = round(time.monotonic() - start, 3)
        try:
            recording.write_text(json.dumps(report, indent=2) + "\n")
            (out / "coverage.md").write_text(render(report))
        except OSError as error:
            session_records.set_state(session, "failed", error=str(error))
            raise
        if report["status"] == "complete":
            session_records.set_progress(session, "Survey complete", receipt=str(recording))
            session_records.set_state(session, "done")
        else:
            session_records.set_state(session, "failed", error=report.get("error"))
    print(out / "coverage.md")
    return 0 if report["status"] == "complete" else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture-diagnostic", action="store_true",
                        help="Run the isolated historical fixture diagnostic. For agent playtests use campaign_play.py.")
    parser.add_argument("--rom", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="Fresh output directory")
    parser.add_argument("--stops", help="Comma-separated stop IDs (default all mapped stops)")
    parser.add_argument("--rom-sha256", help="Require an exact ROM hash")
    seeds = parser.add_mutually_exclusive_group()
    seeds.add_argument("--resume-from", type=Path, help="Use a verified campaign receipt as the fixture seed")
    seeds.add_argument("--seed-sram", type=Path, help="Use a synthetic fixture SRAM for one stop")
    parser.add_argument("--seed-sha256", help="Require this exact fixture SRAM SHA-256")
    parser.add_argument("--verified-seed-room", type=lambda value: int(value, 0),
                        help="Bind a verified SRAM to this compiled room")
    parser.add_argument("--lakesnes", type=Path)
    parser.add_argument("--timeout", type=int, default=45)
    parser.add_argument("--owner", default=os.environ.get("AGENT_NAME") or "campaign-survey")
    args = parser.parse_args(argv)
    if not args.fixture_diagnostic:
        parser.error("This survey injects a fixture. Start an agent playtest with campaign_play.py on blank SRAM.")
    if not 1 <= args.timeout <= MAX_WALL_SECONDS:
        parser.error(f"--timeout must be 1–{MAX_WALL_SECONDS} seconds")
    try:
        args.stop_ids = select_stops(args.stops)
    except ValueError as error:
        parser.error(str(error))

    def deadline(_signal, _frame):
        raise TimeoutError("Survey wall deadline expired")

    previous = signal.signal(signal.SIGALRM, deadline)
    signal.setitimer(signal.ITIMER_REAL, args.timeout)
    try:
        return survey(args)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"campaign_survey: {error}", file=sys.stderr)
        return 1
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


if __name__ == "__main__":
    raise SystemExit(main())
