#!/usr/bin/env python3
"""Review one or more local campaign episode receipts as Markdown."""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import re
from urllib.parse import quote

SCHEMA = "oracle.campaign-play.v1"
STATUSES = ("running", "complete", "failed", "timed_out")
MODES = ("scripted_control", "model_control")
STARTS = ("cold_boot_blank_sram", "cold_boot_supplied_sram")
PHASES = (
    "Title / attract screen",
    "File select",
    "Name entry",
    "Intro ship",
    "Overworld play",
    "Indoor play",
    "Regional peacetime",
    "Ending credits",
)
# IDs from Docs/Dev/Planning/oracle_resource_labels.json and Overworld/overworld.asm.
AREA_NAMES = {
    0x1E: "Zora Sanctuary",
    0x23: "Wayward Village",
    0x2D: "Tail Pond",
    0x2E: "Tail Palace Cave",
    0x2F: "Tail Palace",
    0x30: "Dragon Ship Dock (Kalyxo Harbor)",
    0x33: "Loom Beach",
}
STATE_FIELDS = ("module", "sub", "indoors", "area", "room", "x", "y", "z",
                "game_state", "saved_world", "msg_sub", "message")


def require(condition: bool, field: str) -> None:
    if not condition:
        raise ValueError(f"Invalid {field}")


def number(value: object) -> bool:
    return type(value) is int and value >= 0


def source_record(record: object, field: str) -> None:
    require(isinstance(record, dict), field)
    require(isinstance(record.get("source"), str) and bool(record["source"]), f"{field}.source")
    require(number(record.get("bytes")) and record["bytes"] > 0, f"{field}.bytes")
    sha = record.get("sha256")
    require(isinstance(sha, str) and re.fullmatch(r"[0-9a-fA-F]{64}", sha) is not None,
            f"{field}.sha256")


def capture_path(path: Path, capture: dict) -> Path:
    return (path.parent / capture["image"]).resolve()


def validate_capture(path: Path, value: object, field: str) -> None:
    require(isinstance(value, dict), field)
    require(number(value.get("frame")), f"{field}.frame")
    state = value.get("state")
    require(isinstance(state, dict), f"{field}.state")
    for key in STATE_FIELDS + tuple(k for k in ("crystals", "bright_q") if k in state):
        require(number(state.get(key)), f"{field}.state.{key}")
    image = value.get("image")
    require(isinstance(image, str) and bool(image) and not Path(image).is_absolute(),
            f"{field}.image")
    local = capture_path(path, value)
    require(local.is_relative_to(path.parent), f"{field}.image (outside episode directory)")
    with local.open("rb") as screenshot:
        require(screenshot.read(8) == b"\x89PNG\r\n\x1a\n", f"{field}.image (expected PNG)")


def load_run(path: Path) -> dict:
    path = path.resolve()
    try:
        run = json.loads(path.read_text(encoding="utf-8"))
        require(isinstance(run, dict) and run.get("schema") == SCHEMA, "schema")
        require(run.get("status") in STATUSES, "status")
        require(run.get("mode") in MODES, "mode")
        source_record(run.get("rom"), "rom")
        start = run.get("start")
        require(isinstance(start, dict) and start.get("kind") in STARTS, "start.kind")
        require(number(start.get("warmup_frames")), "start.warmup_frames")
        if start["kind"] == "cold_boot_supplied_sram":
            source_record(start.get("sram"), "start.sram")
        require(isinstance(run.get("limits"), dict), "limits")
        require(number(run.get("frames_run")), "frames_run")
        require(run.get("stop_reason") is None or isinstance(run["stop_reason"], str), "stop_reason")
        steps = run.get("steps")
        require(isinstance(steps, list), "steps")
        require(number(run.get("decision_count")) and run["decision_count"] == len(steps),
                "decision_count")
        initial = run.get("initial")
        if initial is not None:
            validate_capture(path, initial, "initial")
            require(initial["frame"] == start["warmup_frames"], "initial.frame")
        else:
            require(not steps and run["status"] != "complete", "initial")
        before = initial
        for index, step in enumerate(steps, 1):
            field = f"steps[{index - 1}]"
            require(isinstance(step, dict) and step.get("step") == index, f"{field}.step")
            for key in ("action", "cue", "expectation"):
                require(isinstance(step.get(key), str), f"{field}.{key}")
            schedule = step.get("input")
            require(isinstance(schedule, dict) and schedule.get("button") == step["action"]
                    and bool(step["action"]), f"{field}.input.button")
            hold = schedule.get("hold_frames")
            release = schedule.get("release_frames")
            require(number(hold) and hold > 0 and number(release), f"{field}.input frames")
            predecessor = step.get("before")
            require(isinstance(predecessor, dict) and all(
                predecessor.get(key) == before[key] for key in ("frame", "image", "state")
            ), f"{field}.before (episode continuity)")
            after = step.get("after")
            if after is None:
                require(index == len(steps) and run["status"] != "complete", f"{field}.after")
            else:
                validate_capture(path, after, f"{field}.after")
                require(after["frame"] == before["frame"] + hold + release, f"{field}.after.frame")
                before = after
        if before is not None:
            require(before["frame"] <= run["frames_run"], "frames_run")
        return run
    except (OSError, ValueError) as exc:
        raise ValueError(f"{path}: {exc}") from exc


def phases_and_location(state: dict) -> tuple[list[str], str]:
    module = state["module"]
    if module in (0x00, 0x01, 0x04, 0x1A):
        phase = {0x00: PHASES[0], 0x01: PHASES[1], 0x04: PHASES[2], 0x1A: PHASES[7]}[module]
        return [phase], phase
    if state["sub"] != 0 or state.get("bright_q", 0x0F) != 0x0F:
        return [], f"Module `0x{module:02X}`, submodule `0x{state['sub']:02X}`"
    if module == 0x07 and state["indoors"]:
        room = state["room"]
        if room in (0xAB, 0xE9):
            return [PHASES[3], PHASES[5]], f"Intro ship interior (room `0x{room:03X}`)"
        return [PHASES[5]], f"Indoor room `0x{room:03X}`"
    if module in (0x09, 0x0B) and not state["indoors"]:
        area = state["area"]
        name = AREA_NAMES.get(area, "Overworld")
        phases = [PHASES[4]]
        if area == 0x30:
            phases.append(PHASES[3])
        # Regional sprite-selection criteria in Overworld/time_system.asm.
        mask = {0x2E: 0x10, 0x2F: 0x10, 0x1E: 0x20}.get(area, 0)
        if state.get("crystals", 0) & mask:
            phases.append(PHASES[6])
            name += " (peacetime condition met)"
        return phases, f"{name} (area `0x{area:02X}`)"
    return [], f"Module `0x{module:02X}`, submodule `0x{state['sub']:02X}`"


def literal(value: object) -> str:
    """Put receipt prose on one line and keep it from becoming Markdown."""
    text = " ".join(str(value).split())
    return re.sub(r"([\\`*_{}\[\]<>|~!&])", r"\\\1", text) or "—"


def link(label: str, target: Path, base: Path) -> str:
    relative = os.path.relpath(target, base)
    return f"[{label}]({quote(relative, safe='/')})"


def frame_link(path: Path, capture: dict, base: Path) -> str:
    return link(f"Frame {capture['frame']}", capture_path(path, capture), base)


def measured_delta(before: dict, after: dict) -> str:
    old, new = before["state"], after["state"]
    old_location = phases_and_location(old)[1]
    new_location = phases_and_location(new)[1]
    changes = [f"{old_location} → {new_location}"] if old_location != new_location else []
    old_pos = (old["x"], old["y"], old["z"])
    new_pos = (new["x"], new["y"], new["z"])
    if old_pos != new_pos:
        changes.append(f"XYZ {old_pos} → {new_pos}")
    if old["msg_sub"] != new["msg_sub"] or (new["msg_sub"] and old["message"] != new["message"]):
        msg = f"textbox `0x{new['message']:03X}` active" if new["msg_sub"] else "textbox closed"
        changes.append(msg)
    for key, label in (("game_state", "game state"), ("saved_world", "saved world"),
                       ("crystals", "crystal bits")):
        if key in old and key in new and old[key] != new[key]:
            changes.append(f"{label} `0x{old[key]:02X}` → `0x{new[key]:02X}`")
    return ". ".join(changes) or "No tracked change between captures"


def render_report(episodes: list[tuple[Path, dict]], base: Path) -> str:
    roms = defaultdict(list)
    for index, (path, run) in enumerate(episodes, 1):
        roms[run["rom"]["sha256"].lower()].append((index, path, run))
    lines = ["# Oracle of Secrets campaign review", "",
             "Coverage reflects captured frames from separate cold boots. An episode’s status describes "
             "the runner, and supplied SRAM gives only the starting save context."]
    for sha, group in roms.items():
        coverage = defaultdict(list)
        details = []
        for index, path, run in group:
            initial = run.get("initial")
            steps = run["steps"]
            captures = [initial] if initial is not None else []
            captures.extend(step["after"] for step in steps if step.get("after") is not None)
            seen = {}
            locations = {}
            for capture in captures:
                phases, location = phases_and_location(capture["state"])
                for phase in phases:
                    seen.setdefault(phase, capture)
                if phases:
                    locations.setdefault(location, capture)
            for phase, capture in seen.items():
                coverage[phase].append(
                    link(f"Episode {index}, frame {capture['frame']}", capture_path(path, capture), base)
                )

            model = run["mode"] == "model_control"
            control = "Model control" if model else "Scripted control"
            if model:
                control += f" ({literal(run.get('model', 'unspecified model'))}"
                if run.get("perception"):
                    control += f", {literal(run['perception'])}"
                control += ")"
            start = run["start"]
            boot = "Cold boot with blank SRAM"
            if start["kind"] == "cold_boot_supplied_sram":
                boot = f"Cold boot with supplied SRAM `{start['sram']['sha256']}`"
            stop = f" ({literal(run['stop_reason'])})" if run.get("stop_reason") else ""
            details.extend(("", f"### Episode {index}", "",
                            f"{control}. {boot}. {link('Episode receipt', path, base)}.",
                            "",
                            f"Runner status **{run['status']}**{stop}. "
                            f"{run['frames_run']} frames, {len(steps)} decisions, "
                            f"{sum(step.get('after') is not None for step in steps)} recorded outcomes."))
            if run.get("error"):
                details.extend(("", f"Runner error · {literal(run['error'])}"))
            if locations:
                details.append("")
                details.extend(f"- {location} · {frame_link(path, capture, base)}"
                               for location, capture in locations.items())
            elif initial is not None:
                details.extend(("", f"Initial capture · {frame_link(path, initial, base)}"))
            if steps:
                evidence_column = "Player cue and expectation" if model else "Script cue and expectation"
                details.extend(("", f"| Decision | {evidence_column} | Measured result | Keyframes |",
                                "| --- | --- | --- | --- |"))
            for step in steps:
                before, after = step["before"], step.get("after")
                schedule = step["input"]
                decision = (f"{step['step']}. {literal(step['action'])} "
                            f"({schedule['hold_frames']} held, {schedule['release_frames']} released)")
                cue = literal(step["cue"])
                expectation = literal(step["expectation"])
                result = measured_delta(before, after) if after else "No outcome capture"
                frames = frame_link(path, before, base)
                if after:
                    frames += f" → {frame_link(path, after, base)}"
                details.append(f"| {decision} | {cue} · {expectation} | {result} | {frames} |")

        sources = list(dict.fromkeys(run["rom"]["source"] for _, _, run in group))
        lines.extend(("", f"## ROM `{sha}`", "",
                      f"Recorded ROM sources · {', '.join(map(literal, sources))}.", "",
                      "### Campaign coverage", "",
                      "| Phase | First capture per observing episode |", "| --- | --- |"))
        for phase in PHASES:
            evidence = ", ".join(coverage[phase]) or "Unvisited in captured evidence"
            lines.append(f"| {phase} | {evidence} |")
        lines.extend(details)
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path, help="Paths to episode run.json files")
    parser.add_argument("--out", type=Path, help="Write a new Markdown file (default: stdout)")
    args = parser.parse_args(argv)
    try:
        output = args.out.expanduser().resolve() if args.out else None
        paths = list(dict.fromkeys(path.expanduser().resolve() for path in args.runs))
        episodes = [(path, load_run(path)) for path in paths]
        report = render_report(episodes, output.parent if output else Path.cwd())
        if output:
            with output.open("x", encoding="utf-8") as stream:
                stream.write(report)
        else:
            print(report, end="")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
