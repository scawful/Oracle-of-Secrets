#!/usr/bin/env python3
"""Render an informed-play consult request from a local campaign receipt."""
from __future__ import annotations

import argparse
import os
from pathlib import Path

if __package__:
    from . import campaign_report as report
else:
    import campaign_report as report


def pose(capture: dict) -> tuple:
    state = capture["state"]
    scene = state["room"] if state["indoors"] else state["area"]
    return state["indoors"], scene, state["x"], state["y"], state["z"]


def render(receipt: Path, *, folder: Path, stake: str, question: str, trigger: str) -> str:
    """Render a compact packet using local telemetry and at most two frame links."""
    receipt = receipt.resolve()
    run = report.load_run(receipt)
    if run["mode"] != "informed_control":
        raise ValueError("Consult packets with telemetry require informed_control mode")
    if not stake.strip() or not question.strip():
        raise ValueError("Consult stake and question must both be provided")
    if trigger not in ("repeated_failure", "beat_start"):
        raise ValueError("Consult trigger must be repeated_failure or beat_start")
    complete = [step for step in run["steps"] if step.get("after") is not None]
    last = complete[-1]["after"] if complete else run["initial"]
    if last is None:
        raise ValueError("Receipt has no observed game state")

    lines = ["# Campaign consult request", "",
             f"- Mode `{run['mode']}`",
             f"- Trigger `{trigger}`",
             f"- Stake {report.literal(stake)}",
             f"- Question {report.literal(question)}",
             f"- Receipt status `{run['status']}` · {report.literal(run.get('stop_reason') or 'running')}",
             f"- ROM SHA-256 `{run['rom']['sha256']}`",
             f"- {report.link('Local episode receipt', receipt, folder)}", "",
             "## Latest measured state", ""]
    state = last["state"]
    phases, location = report.phases_and_location(state)
    follower = last.get("observer", {}).get("flags", {}).get("follower")
    lines.extend([
        f"- {location} · {', '.join(phases)} · timeline frame `{last.get('timeline_frame', last['frame'])}`",
        f"- Link XYZ `{(state['x'], state['y'], state['z'])}` · GameState `0x{state['game_state']:02X}`",
        f"- Module/submodule `0x{state['module']:02X}/0x{state['sub']:02X}`"
        + (f" · active textbox `0x{state['message']:03X}`" if state["msg_sub"] else " · textbox closed"),
    ])
    if follower is not None:
        lines.append(f"- Follower ID `0x{follower:02X}`")
    lines.extend(["", "## Recent controls that made no new positional progress", ""])

    failures = []
    seen = set()
    for step in complete[-24:]:
        before, after = pose(step["before"]), pose(step["after"])
        seen.add(before)
        if step["action"] != "neutral" and after in seen:
            failures.append(step)
    failures = failures[-6:]
    for step in failures:
        control = step["input"]
        lines.append(f"- Step {step['step']} · `{report.literal(control['button'])}` held "
                     f"{control['hold_frames']} frames, released {control['release_frames']} · "
                     f"{report.measured_delta(step['before'], step['after'])}")
    if not failures:
        lines.append("- The recent receipt contains no completed inputs that repeated a measured pose.")

    frames = [last]
    if failures and failures[0]["before"]["image"] != last["image"]:
        frames.insert(0, failures[0]["before"])
    lines.extend(["", "## Local frames", "",
                  *(f"- {report.frame_link(receipt, capture, folder)}" for capture in frames), ""])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path, help="Local informed run.json")
    parser.add_argument("--inbox", required=True, type=Path, help="Existing local output folder")
    parser.add_argument("--name", default="campaign-consult.md", help="New Markdown filename")
    parser.add_argument("--trigger", required=True, choices=("repeated_failure", "beat_start"))
    parser.add_argument("--stake", required=True, help="What advancing this decision would unblock")
    parser.add_argument("--question", required=True, help="One decision for the consulting player")
    args = parser.parse_args(argv)
    if Path(args.name).name != args.name or not args.name.endswith(".md"):
        parser.error("--name must be a plain Markdown filename")
    folder = args.inbox.expanduser().resolve()
    try:
        if not folder.is_dir():
            raise ValueError("--inbox must be an existing directory")
        body = render(args.receipt.expanduser(), folder=folder, stake=args.stake,
                      question=args.question, trigger=args.trigger)
        target = folder / args.name
        with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                       "w", encoding="utf-8") as output:
            output.write(body)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
