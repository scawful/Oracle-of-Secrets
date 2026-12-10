#!/usr/bin/env python3
"""Review one or more local campaign episode receipts as Markdown."""

from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
from urllib.parse import quote

if __package__:
    from . import campaign_journal as journal
    from . import campaign_progression as progression
else:
    import campaign_journal as journal
    import campaign_progression as progression

SCHEMA = "oracle.campaign-play.v1"
STATUSES = ("running", "complete", "failed", "timed_out")
MODES = ("scripted_control", "model_control", "informed_control")
STARTS = ("cold_boot_blank_sram", "cold_boot_supplied_sram", "resumed_lakesnes_checkpoint", "placed_lakesnes_fixture", "cold_boot_replayed_controller_inputs")
PHASES = (
    "Title / attract screen",
    "File select",
    "Name entry",
    "Intro ship",
    "Overworld play",
    "Indoor play",
    "Regional peacetime",
    "Finale encounter",
    "Ending credits",
    "Clear-file peacetime",
    "The End screen",
)
# Canonical anchor-room ownership from the Oracle difficulty survey (ORACLE_STOPS).
# The room ID alone says nothing about clearing the stop or earning access.
ROOM_STOPS = {
    0x04A: "D1 Mushroom Grotto",
    0x05F: "D2 Tail Palace",
    0x056: "D3 Kalyxo Castle",
    0x0CA: "S1 Shrine of Wisdom",
    0x028: "D4 Zora Temple",
    0x0DB: "D5 Glacia Estate",
    0x084: "S2 Shrine of Power",
    0x098: "D6 Goron Mines",
    0x0D6: "D7 Dread Galleon",
    0x053: "S3 Shrine of Courage",
    0x096: "D8 Aether Spire",
    0x00C: "Fortress of Secrets",
}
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


def validate_capture(path: Path, value: object, field: str, timeline_start: int) -> None:
    require(isinstance(value, dict), field)
    require(number(value.get("frame")), f"{field}.frame")
    if "timeline_frame" in value or timeline_start:
        require(number(value.get("timeline_frame"))
                and value["timeline_frame"] == timeline_start + value["frame"], f"{field}.timeline_frame")
    state = value.get("state")
    require(isinstance(state, dict), f"{field}.state")
    for key in STATE_FIELDS + tuple(k for k in ("crystals", "bright_q") if k in state):
        require(number(state.get(key)), f"{field}.state.{key}")
    if "observer" in value:
        data = progression.observer(value)
        require(bool(data), f"{field}.observer.schema")
        for key in ("health", "max_health", "finale_fight", "breach_event"):
            require(number(data.get(key)) and data[key] <= 0xFF, f"{field}.observer.{key}")
        for key in ("flags", "inventory"):
            fields = data.get(key)
            require(isinstance(fields, dict) and all(number(v) and v <= 0xFF for v in fields.values()),
                    f"{field}.observer.{key}")
        for key in ("supplies", "resources"):
            if key in data:
                fields = data[key]
                require(isinstance(fields, dict) and all(number(v) and v <= 0xFFFF for v in fields.values()),
                        f"{field}.observer.{key}")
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
        run = (journal.recover(path.parent) if path.name == journal.RECEIPT
               else json.loads(path.read_text(encoding="utf-8")))
        require(isinstance(run, dict) and run.get("schema") == SCHEMA, "schema")
        require(run.get("status") in STATUSES, "status")
        require(run.get("mode") in MODES, "mode")
        source_record(run.get("rom"), "rom")
        start = run.get("start")
        require(isinstance(start, dict) and start.get("kind") in STARTS, "start.kind")
        require(number(start.get("warmup_frames")), "start.warmup_frames")
        if start["kind"] == "cold_boot_supplied_sram":
            source_record(start.get("sram"), "start.sram")
        if start["kind"] == "placed_lakesnes_fixture":
            placement = start.get("placement", {})
            require(isinstance(placement, dict) and placement.get("earned") is False
                    and number(placement.get("entrance")) and number(placement.get("room"))
                    and number(placement.get("emulator_frame")), "start.placement")
            require(placement.get("provenance", "fixture") in ("fixture", "warp"), "start.placement.provenance")
            require(start.get("timeline_frame") == 0 and start["warmup_frames"] == 0, "start.fixture_frame")
        if start["kind"] in ("resumed_lakesnes_checkpoint", "cold_boot_replayed_controller_inputs"):
            source_record(start.get("prior_run"), "start.prior_run")
            require(number(start.get("timeline_frame")), "start.timeline_frame")
            if start["kind"] == "resumed_lakesnes_checkpoint":
                require(isinstance(start.get("checkpoint"), dict), "start.checkpoint")
            require(start.get("memory") in ("continued", "fresh_experiment"), "start.memory")
            require(number(start.get("inherited_history_count")), "start.inherited_history_count")
        require(isinstance(run.get("limits"), dict), "limits")
        require(number(run.get("frames_run")), "frames_run")
        require(run.get("stop_reason") is None or isinstance(run["stop_reason"], str), "stop_reason")
        steps = run.get("steps")
        require(isinstance(steps, list), "steps")
        require(number(run.get("decision_count")) and run["decision_count"] == len(steps),
                "decision_count")
        initial = run.get("initial")
        timeline_start = start.get("timeline_frame", 0) if start["kind"] in (STARTS[2], "cold_boot_replayed_controller_inputs") else 0
        if initial is not None:
            validate_capture(path, initial, "initial", timeline_start)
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
                predecessor.get(key) == before.get(key)
                for key in ("frame", "timeline_frame", "image", "state", "observer")
            ), f"{field}.before (episode continuity)")
            after = step.get("after")
            if after is None:
                require(index == len(steps) and run["status"] != "complete", f"{field}.after")
            else:
                validate_capture(path, after, f"{field}.after", timeline_start)
                require(after["frame"] == before["frame"] + hold + release, f"{field}.after.frame")
                before = after
        if before is not None:
            require(before["frame"] <= run["frames_run"], "frames_run")
        return run
    except (OSError, ValueError) as exc:
        raise ValueError(f"{path}: {exc}") from exc


def phases_and_location(state: dict, observer: dict | None = None) -> tuple[list[str], str]:
    module = state["module"]
    if module == 0x1A and state["sub"] == progression.CREDITS_END:
        return [PHASES[8], PHASES[10]], PHASES[10]
    interface = {
        0x00: (PHASES[0], "Title screen"),
        0x14: (PHASES[0], "Pre-game story"),
        0x01: (PHASES[1], PHASES[1]),
        0x04: (PHASES[2], PHASES[2]),
        0x1A: (PHASES[8], PHASES[8]),
    }
    if module in interface:
        phase, location = interface[module]
        return [phase], location
    if state["sub"] != 0 or state.get("bright_q", 0x0F) != 0x0F:
        return [], f"Module `0x{module:02X}`, submodule `0x{state['sub']:02X}`"
    if module == 0x07 and state["indoors"]:
        room = state["room"]
        if room == 0xAB:
            return [PHASES[3], PHASES[5]], f"Intro ship interior (room `0x{room:03X}`)"
        if room in ROOM_STOPS:
            stop = ROOM_STOPS[room]
            return [PHASES[5], stop], f"{stop} (room `0x{room:03X}`)"
        if room == 0:
            if observer and observer.get("finale_fight") in (1, 2, 3):
                return [PHASES[5], PHASES[7]], "Active finale state (room `0x000`)"
            return [PHASES[5]], "Shared Finale / Power Dream (room `0x000`)"
        return [PHASES[5]], f"Indoor room `0x{room:03X}`"
    if module in (0x09, 0x0B) and not state["indoors"]:
        area = state["area"]
        name = AREA_NAMES.get(area, "Overworld")
        phases = [PHASES[4]]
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
    label = f"Frame {capture['frame']}"
    if capture.get("timeline_frame", capture["frame"]) != capture["frame"]:
        label += f" (timeline {capture['timeline_frame']})"
    return link(label, capture_path(path, capture), base)


def measured_delta(before: dict, after: dict) -> str:
    old, new = before["state"], after["state"]
    old_location = phases_and_location(old, progression.observer(before))[1]
    new_location = phases_and_location(new, progression.observer(after))[1]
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
    old_health = progression.observer(before).get("health")
    new_health = progression.observer(after).get("health")
    if old_health is not None and new_health is not None and old_health != new_health:
        changes.append(f"HP {old_health} → {new_health}")
    return ". ".join(changes) or "No tracked change between captures"


EVENT_LABELS = {
    "game_over": "Entered Game Over",
    "crystal_bits_set": "Crystal bits set",
    "pendants_bits_set": "Pendant bits set",
    "maku_tree_bits_set": "Maku Seed bit set",
    "maku_first_meeting": "Maku Tree first-meeting flag set",
    "max_health_changed": "Maximum health changed",
    "story_bits_set": "Fortress completion bit set",
    "credits_entered": "Entered credits",
    "credits_terminal": "Reached The End screen",
    "inventory_slots_set": "Inventory slots became active",
    "supply_balances_increased": "Supply balances increased",
    "follower_changed": "Follower ID changed",
    "part00_bits_set": "Part 0 flags set",
    "form_changed": "Link's form changed",
    "woods_combo_changed": "Lost Woods combo changed",
}


def observed_event_text(event: dict) -> str:
    text = EVENT_LABELS.get(event["event"], event["event"].replace("_", " ").capitalize())
    if event["event"] == "max_health_changed":
        return f"{text} from {event['previous']} to {event['current']} HP units"
    if "mask" in event:
        text += f" (`0x{event['mask']:02X}`)"
    if "items" in event:
        text += f" ({', '.join(map(literal, event['items']))})"
    if "gains" in event:
        text += f" ({', '.join(f'{literal(k)} +{v}' for k, v in event['gains'].items())})"
    if "previous" in event:
        text += f" (`0x{event['previous']:02X}` → `0x{event['current']:02X}`)"
    return text


def append_episode_telemetry(lines: list[str], run: dict, path: Path, base: Path, tail: dict) -> None:
    metrics = progression.episode_metrics(run)
    lines.extend(("", f"Observed travel · {metrics['location_changes']} settled location changes. "
                  f"{metrics['position_delta']} units of within-location XY change across samples.",
                  f"Observed Game Over entries · {metrics['game_over_entries']}.",
                  f"Observed follower changes · {metrics['follower_changes']}. "
                  f"Part 0 flag increases · {metrics['part00_changes']}. "
                  f"Inventory or supply increases · {metrics['loot_observations']} sampled intervals."))
    if metrics["observer_pairs"]:
        lines.append(f"Observed HP · {metrics['hp_lost']} lost and {metrics['hp_recovered']} recovered "
                     f"across {metrics['observer_pairs']} settled observer pairs. "
                     "HP samples alone leave damage source and combat outcomes unknown.")
    else:
        lines.append("HP deltas unavailable across settled observer pairs.")
    for event in metrics["events"]:
        lines.append(f"- {observed_event_text(event)} between "
                     f"{frame_link(path, event['before'], base)} and "
                     f"{frame_link(path, event['capture'], base)}.")
    suggestion = progression.suggest(tail)
    lines.extend(("", f"Observer chapter estimate · {literal(suggestion['stage'])}."))
    if suggestion["inventory"]:
        slots = ", ".join(f"{literal(key)} ({value})" for key, value in suggestion["inventory"].items())
        lines.append(f"Observed inventory slots · {slots}.")
    if suggestion["objectives"]:
        lines.extend(f"- {literal(obj['title'])}. {literal(obj['evidence'])}"
                     for obj in suggestion["objectives"])
    for warning in suggestion["warnings"]:
        if warning != progression.POST_CREDITS:
            lines.append(f"- {literal(warning)}")


def render_report(episodes: list[tuple[Path, dict]], base: Path) -> str:
    roms = defaultdict(list)
    for index, (path, run) in enumerate(episodes, 1):
        roms[run["rom"]["sha256"].lower()].append((index, path, run))
    lines = ["# Oracle of Secrets campaign review", "",
             "Coverage reflects captured frames from the listed episodes. Runner status describes "
             "the episode, and supplied SRAM or restored checkpoints give starting context."]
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
                phases, location = phases_and_location(capture["state"], progression.observer(capture))
                for phase in phases:
                    seen.setdefault(phase, capture)
                if phases:
                    locations.setdefault(location, capture)
            for phase, capture in seen.items():
                coverage[phase].append(
                    link(f"Episode {index}, frame {capture['frame']}", capture_path(path, capture), base)
                )

            model = run["mode"] == "model_control"
            informed = run["mode"] == "informed_control"
            control = {"model_control": "Model control", "scripted_control": "Scripted control",
                       "informed_control": "Informed policy"}[run["mode"]]
            if model:
                control += f" ({literal(run.get('model', 'unspecified model'))}"
                if run.get("perception"):
                    control += f", {literal(run['perception'])}"
                control += ")"
            start = run["start"]
            boot = "Cold boot with blank SRAM"
            if start["kind"] == "cold_boot_supplied_sram":
                boot = f"Cold boot with supplied SRAM `{start['sram']['sha256']}`"
            elif start["kind"] == "placed_lakesnes_fixture":
                placement = start["placement"]
                method = "Debug warp" if placement.get("provenance") == "warp" else "Fixture placement"
                boot = (f"{method} through entrance `0x{placement['entrance']:02X}` into "
                        f"room `0x{placement['room']:03X}` at setup frame {placement['emulator_frame']}")
            elif start["kind"] == "cold_boot_replayed_controller_inputs":
                boot = f"Fresh file; replayed controller inputs to frame {start['timeline_frame']}"
            elif start["kind"] == "resumed_lakesnes_checkpoint":
                prior = start["prior_run"]
                boot = (f"Restored checkpoint at timeline frame {start['timeline_frame']}. "
                        f"Recorded prior receipt SHA-256 `{prior['sha256']}`. "
                        f"Player memory {literal(start['memory'])} "
                        f"({start['inherited_history_count']} inherited decisions)")
            stop = f" ({literal(run['stop_reason'])})" if run.get("stop_reason") else ""
            details.extend(("", f"### Episode {index}", "",
                            f"{control}. {boot}. {link('Episode receipt', path, base)}.",
                            "",
                            f"Runner status **{run['status']}**{stop}. "
                            f"{run['frames_run']} frames, {len(steps)} decisions, "
                            f"{sum(step.get('after') is not None for step in steps)} recorded outcomes."))
            if run.get("error"):
                details.extend(("", f"Runner error · {literal(run['error'])}"))
            if run.get("objectives"):
                details.extend(("", f"Declared objectives · {literal(run['objectives'])}."))
            if run.get("policy_result"):
                details.extend(("", f"Policy result · {literal(run['policy_result'])}."))
            if captures:
                append_episode_telemetry(details, run, path, base, captures[-1])
            if locations:
                details.append("")
                details.extend(f"- {location} · {frame_link(path, capture, base)}"
                               for location, capture in locations.items())
            elif initial is not None:
                details.extend(("", f"Initial capture · {frame_link(path, initial, base)}"))
            if steps:
                evidence_column = ("Player cue and expectation" if model else "Policy cue and expectation"
                                   if informed else "Script cue and expectation")
                details.extend(("", f"| Decision | {evidence_column} | Measured result | Keyframes |",
                                "| --- | --- | --- | --- |"))
            for step in steps:
                before, after = step["before"], step.get("after")
                schedule = step["input"]
                decision = (f"{step['step']}. {literal(step['action'])} "
                            f"({schedule['hold_frames']} held, {schedule['release_frames']} released)")
                if step.get("input_source") in ("menu_helper", "blank_frame_wait"):
                    source = "Menu helper" if step["input_source"] == "menu_helper" else "Wait for picture"
                    decision += f" · {source}"
                if isinstance(step.get("skill"), str) and step["skill"]:
                    decision += f" · Skill {literal(step['skill'])}"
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
                      "Regional peacetime tracks local crystal and area conditions. "
                      "Clear-file peacetime requires evidence of a cleared file loaded into gameplay.", "",
                      progression.POST_CREDITS, "",
                      "| Phase | First capture per observing episode |", "| --- | --- |"))
        for phase in PHASES:
            evidence = ", ".join(coverage[phase]) or "Unvisited in captured evidence"
            lines.append(f"| {phase} | {evidence} |")
        lines.extend(("", "### Dungeon, shrine, and fortress room visits", "",
                      "Each row tracks one identified room. Other rooms at the same stop may "
                      "have been visited between captures or appear under their room IDs.", "",
                      "| Stop | Anchor room | First capture per observing episode |",
                      "| --- | --- | --- |"))
        for room, stop in ROOM_STOPS.items():
            evidence = ", ".join(coverage[stop]) or "Unvisited in captured evidence"
            lines.append(f"| {stop} | `0x{room:03X}` | {evidence} |")
        lines.extend(details)
    return "\n".join(lines) + "\n"


def comparison_key(path: Path, run: dict) -> tuple | None:
    """Group matching controller origins or historical checkpoint inputs by objective."""
    start = run["start"]
    if start["kind"] == "cold_boot_replayed_controller_inputs":
        from campaign_controller_replay import bound_parent, chain, require_fresh_inputs
        policy = run.get("policy") or {}
        if not run.get("initial") or run["status"] == "running" or not policy.get("until") or policy.get("finish_on_route"):
            return None
        rom = run["rom"]["sha256"]
        runtime = run.get("runtime_sha256")
        try:
            require_fresh_inputs(run.get("runtime_inputs"), rom)
            parent_path, parent = chain(bound_parent(start), rom, runtime)[-1]
            tail = parent["steps"][-1]["after"] if parent["steps"] else parent["initial"]
            if start["timeline_frame"] != tail["timeline_frame"] or run["initial"]["state"] != tail["state"]:
                return None
            with capture_path(path, run["initial"]).open("rb") as image:
                initial_sha = hashlib.file_digest(image, "sha256").hexdigest()
            with capture_path(parent_path, tail).open("rb") as image:
                if hashlib.file_digest(image, "sha256").hexdigest() != initial_sha:
                    return None
        except (ValueError, OSError, KeyError):
            return None
        return (rom, start["prior_run"]["sha256"], runtime, initial_sha, start["kind"], start["timeline_frame"],
                start["memory"], start["inherited_history_count"], policy["until"], json.dumps(tail["state"], sort_keys=True))
    if (start["kind"] != "resumed_lakesnes_checkpoint" or not run.get("initial")
            or run["status"] == "running"):
        return None
    checkpoint = start["checkpoint"]
    prior = start["prior_run"]
    policy = run.get("policy") or {}
    observed_checkpoint = checkpoint.get("observation") or {}
    hashes = (run["rom"]["sha256"], checkpoint.get("sha256"), checkpoint.get("runtime_sha256"),
              observed_checkpoint.get("sha256"), prior.get("sha256"))
    until = policy.get("until")
    if (not all(isinstance(digest, str) and re.fullmatch(r"[0-9a-fA-F]{64}", digest)
                for digest in hashes)
            or not isinstance(until, str) or not until
            or policy.get("finish_on_route")
            or run.get("runtime_sha256") != checkpoint.get("runtime_sha256")
            or checkpoint.get("timeline_frame") != start["timeline_frame"]
            or checkpoint.get("format") != "LakeSnes LSSF"
            or type(checkpoint.get("version")) is not int):
        return None
    with capture_path(path, run["initial"]).open("rb") as image:
        if hashlib.file_digest(image, "sha256").hexdigest() != observed_checkpoint["sha256"].lower():
            return None
    return (*[digest.lower() for digest in hashes], checkpoint["format"], checkpoint["version"],
            start["timeline_frame"], start["memory"], start["inherited_history_count"], until,
            json.dumps(run["initial"]["state"], sort_keys=True))


def comparison_segments(run: dict) -> list[dict]:
    """Attribute intervals to their last settled stage and report endpoint samples."""
    initial = run.get("initial")
    if initial is None:
        return []
    seen = set()
    last_cell = None
    segments = []
    scene = ("—", "Awaiting a settled gameplay capture")

    def update_scene(sample):
        nonlocal scene, last_cell
        location = progression.location(sample)
        if location is None:
            return 0
        previous = last_cell
        state = sample["state"]
        last_cell = (*location, state["x"] // 8, state["y"] // 8)
        revisit = int(last_cell != previous and last_cell in seen)
        seen.add(last_cell)
        label = phases_and_location(state, progression.observer(sample))[1]
        scene = (progression.suggest(sample)["stage"], label)
        return revisit

    def active(before, after):
        if not segments or segments[-1]["scene"] != scene:
            segments.append({"scene": scene, "before": before, "after": after,
                             "decisions": 0, "stationary": 0, "revisits": 0, "deaths": 0,
                             "observer_pairs": 0, "hp_lost": 0, "hp_recovered": 0})
        segment = segments[-1]
        segment["after"] = after
        return segment

    update_scene(initial)
    active(initial, initial)
    for step in run["steps"]:
        before, after = step["before"], step.get("after")
        if after is None:
            break
        revisit = update_scene(after)
        segment = active(before, after)
        segment["decisions"] += 1
        segment["revisits"] += revisit
        old, new = before["state"], after["state"]
        old_loc = progression.location(before)
        new_loc = progression.location(after)
        segment["stationary"] += int(
            old_loc is not None and old_loc == new_loc
            and step["input"]["button"] in ("up", "down", "left", "right")
            and old["msg_sub"] == new["msg_sub"] == 0
            and (old["x"], old["y"]) == (new["x"], new["y"])
        )
        segment["deaths"] += int(old["module"] != 0x12 and new["module"] == 0x12)
        a, b = progression.observer(before), progression.observer(after)
        if old_loc is not None and new_loc is not None and "health" in a and "health" in b:
            delta = b["health"] - a["health"]
            segment["observer_pairs"] += 1
            segment["hp_lost"] += max(0, -delta)
            segment["hp_recovered"] += max(0, delta)
    return segments


def render_comparison(episodes: list[tuple[Path, dict]], base: Path) -> str:
    lines = ["# Oracle of Secrets campaign profile comparison", "",
             "Rows share the recorded ROM, restored checkpoint and observation, runtime fingerprint, "
             "initial probe, memory policy, and stop target. Inputs and frame budgets are shown per attempt. "
             "The comparison reports each attempt separately.", "",
             "Stationary directional inputs had unchanged XY at both settled endpoints. A revisit "
             "returned to a previously sampled 8-pixel cell in the same location. HP totals use settled "
             "observer pairs. Game Over counts entries into module `0x12`."]
    groups = defaultdict(list)
    separate = []
    for number_, (path, run) in enumerate(episodes, 1):
        key = comparison_key(path, run)
        if key is None:
            separate.append((number_, path, run, "Matching restored start and objective unavailable"))
        else:
            groups[key].append((number_, path, run))
    for key, group in groups.items():
        if len(group) == 1:
            number_, path, run = group[0]
            separate.append((number_, path, run, "No companion receipt with the same start and target"))
            continue
        sha, checkpoint = key[:2]
        target = key[-2]
        origin_label = "Starting controller receipt" if group[0][2]["start"]["kind"] == "cold_boot_replayed_controller_inputs" else "Starting checkpoint"
        lines.extend(("", f"## Matched start · target {literal(target)}", "",
                      f"ROM `{sha}`. {origin_label} `{checkpoint}`.", "",
                      "| Episode | Control | Result | Frames | Decisions | Stationary | Revisits | Game Over | HP lost / recovered |",
                      "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- |"))
        details = []
        for number_, path, run in group:
            segments = comparison_segments(run)
            sums = {name: sum(row[name] for row in segments) for name in (
                "stationary", "revisits", "deaths", "observer_pairs", "hp_lost", "hp_recovered")}
            policy = run.get("policy") or {}
            mode = {"first-time": "First-time visible", "informed": "Informed"}.get(
                policy.get("mode"), run["mode"])
            if "profile" in policy:
                mode += f" ({policy['profile']})"
            route = policy.get("route", [])
            if route:
                mode += f", {len(route)} supplied route points"
            result = (run.get("policy_result") or {}).get("status") or run.get("stop_reason") or run["status"]
            budget = run.get("limits", {})
            frames = str(run["frames_run"])
            if budget.get("max_frames"):
                frames += f" / {budget['max_frames']}"
            count = str(run["decision_count"])
            if budget.get("decisions"):
                count += f" / {budget['decisions']}"
            hp = (f"{sums['hp_lost']} / {sums['hp_recovered']}"
                  if sums["observer_pairs"] else "Unavailable")
            lines.append(f"| {link(f'Episode {number_}', path, base)} | {literal(mode)} | "
                         f"{literal(result)} | {frames} | {count} | {sums['stationary']} | "
                         f"{sums['revisits']} | {sums['deaths']} | {hp} |")
            details.extend(("", f"### Episode {number_} segments", "",
                            "| Chapter | Last settled scene | Frames | Decisions | Stationary | Revisits | Game Over | HP lost / recovered |",
                            "| --- | --- | --- | ---: | ---: | ---: | ---: | --- |"))
            for row in segments:
                stage, location = row["scene"]
                start_link = frame_link(path, row["before"], base)
                end_link = frame_link(path, row["after"], base)
                hp = (f"{row['hp_lost']} / {row['hp_recovered']}"
                      if row["observer_pairs"] else "Unavailable")
                details.append(f"| {literal(stage)} | {location} | {start_link} → {end_link} | "
                               f"{row['decisions']} | {row['stationary']} | {row['revisits']} | "
                               f"{row['deaths']} | {hp} |")
        lines.extend(details)
    if separate:
        lines.extend(("", "## Separate starts", ""))
        for number_, path, run, reason in sorted(separate):
            start = run["start"]
            sram = start.get("sram")
            provenance = f" · SRAM `{sram['sha256']}`" if sram else ""
            lines.append(f"- {link(f'Episode {number_}', path, base)} · {literal(start['kind'])}"
                         f"{provenance}. {reason}.")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path, help="Paths to episode run.json files")
    parser.add_argument("--out", type=Path, help="Write a new Markdown file (default: stdout)")
    parser.add_argument("--compare", action="store_true", help="Compare matched checkpoint attempts")
    args = parser.parse_args(argv)
    try:
        output = args.out.expanduser().resolve() if args.out else None
        paths = list(dict.fromkeys(path.expanduser().resolve() for path in args.runs))
        episodes = [(path, load_run(path)) for path in paths]
        render = render_comparison if args.compare else render_report
        report = render(episodes, output.parent if output else Path.cwd())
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
