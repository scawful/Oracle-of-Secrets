#!/usr/bin/env python3
"""Submit bounded controller input at a displayed frame of one live campaign episode."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import tempfile
import time


def schedules(words, actions, frames, decisions):
    from campaign_play import input_schedule

    if not isinstance(words, list) or len(words) > min(32, decisions):
        raise ValueError("Use at most 32 inputs within the remaining decisions")
    result = []
    for word in words:
        if not isinstance(word, str) or len(word) > 64:
            raise ValueError("Expected button[:hold[:release]]")
        parts = word.split(":")
        button = parts[0]
        if len(parts) > 3 or button not in actions or any(not n.isdecimal() for n in parts[1:]):
            raise ValueError("Use a supported button and integer frame counts")
        timing = input_schedule(button, 1200)
        if len(parts) > 1:
            timing.update(
                hold_frames=int(parts[1]), release_frames=int(parts[2]) if len(parts) == 3 else 0
            )
        hold, release = timing["hold_frames"], timing["release_frames"]
        if not 1 <= hold <= 600 or not 0 <= release <= 600 or hold + release > frames:
            raise ValueError("Input exceeds remaining frames or the 600-frame control limit")
        frames -= hold + release
        result.append(timing)
    return result


def publish(out, data):
    tmp = out / "controls.tmp"
    tmp.write_text(json.dumps(data))
    tmp.replace(out / "controls.json")


def submit(out, frame, words):
    from campaign_play import ACTIONS

    state = json.loads((out / "controls.json").read_text())
    if state["status"] != "ready" or state["timeline_frame"] != frame or time.time() >= state["until"]:
        raise ValueError("No longer at this frame. Read status again.")
    schedules(words, ACTIONS, state["frames_left"], state["decisions_left"])
    with tempfile.NamedTemporaryFile(mode="w", dir=out, delete=False) as f:
        json.dump(words, f)
    try:
        # Exactly one request wins for this picture, even with simultaneous clients.
        os.link(f.name, out / f"buttons-{frame}.json")
    finally:
        Path(f.name).unlink()


class Controls:
    def __init__(self, out, actions):
        self.out = out
        self.actions = actions
        self.pending = []

    def take(self, run, before, deadline):
        if self.pending:
            return self.pending.pop(0)
        frame = before["timeline_frame"]
        request = self.out / f"buttons-{frame}.json"
        seconds = min(300, deadline - time.monotonic() - 12)
        limit = time.monotonic() + seconds
        observer = before.get("observer", {})
        resources = observer.get("resources", {})
        state = dict(
            status="ready",
            timeline_frame=frame,
            image=before["image"],
            state=before["state"],
            health=observer.get("health"),
            current_form=observer.get("flags", {}).get("current_form"),
            small_keys=resources.get("small_keys"),
            big_key_bits=resources.get("big_key_bits"),
            rom=run["rom"]["sha256"],
            until=time.time() + seconds,
            frames_left=run["limits"]["max_frames"] - run["frames_run"],
            decisions_left=run["limits"]["decisions"] - len(run["steps"]),
        )
        publish(self.out, state)
        while time.monotonic() < limit:
            if request.exists():
                if request.is_symlink() or not request.is_file() or request.stat().st_size > 4096:
                    raise ValueError("Invalid controller input file")
                self.pending = schedules(
                    json.loads(request.read_text()),
                    self.actions,
                    state["frames_left"],
                    state["decisions_left"],
                )
                if not self.pending:
                    run["stop_reason"] = "operator_finished"
                    return None
                publish(self.out, dict(state, status="playing"))
                run["control_batches"] = run.get("control_batches", 0) + 1
                return self.pending.pop(0)
            time.sleep(0.1)
        run["stop_reason"] = "operator_idle_limit"
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("action", choices=("status", "send", "finish"))
    parser.add_argument("frame", type=int, nargs="?")
    parser.add_argument("buttons", nargs="*", help="e.g. right:20 a:4:8 neutral:60")
    args = parser.parse_args()
    try:
        if args.action == "status":
            run = json.loads((args.out / "run.json").read_text())
            path = args.out / "controls.json"
            if run["status"] != "running" or not path.exists():
                print(run["status"], run.get("stop_reason") or "starting or replaying")
            else:
                print(path.read_text())
            return
        if args.frame is None or bool(args.buttons) != (args.action == "send"):
            parser.error("Use send FRAME BUTTON ... or finish FRAME")
        submit(args.out, args.frame, args.buttons)
        print("Queued at", args.frame, "— check status for the next picture or final receipt")
    except (ValueError, OSError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
