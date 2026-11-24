"""Append campaign decision evidence and atomically publish the final receipt.

The episode supervisor owns the fresh directory. Exactly one process writes at
a time. The supervisor can replay the journal after the worker exits or dies.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

RECEIPT = "run.json"
JOURNAL = "run.events.jsonl"
EVENTS = ("initial", "before", "after")


def _snapshot(out: Path, run: dict) -> None:
    pending = out / "run.json.tmp"
    with pending.open("w", encoding="utf-8") as file:
        json.dump(run, file, indent=2)
        file.write("\n")
        file.flush()
        os.fsync(file.fileno())
    pending.replace(out / RECEIPT)


def _encode_event(run: dict, event: str) -> dict:
    if event == "initial":
        return {"event": event, "initial": run["initial"], "frames_run": run["frames_run"]}
    step = run["steps"][-1]
    if event == "before":
        before = step["before"]
        predecessor = run["steps"][-2]["after"] if len(run["steps"]) > 1 else run["initial"]
        # Core before evidence is normally the same object as the prior tail.
        # OCR can add a transcript, which is retained as part of the event.
        compact = {k: v for k, v in step.items() if k not in ("before", "after")}
        if before != predecessor:
            compact["before"] = before
        return {"event": event, "step": compact}
    history = run.get("player_history", [])
    record = {"event": event, "step": step["step"], "after": step["after"],
              "frames_run": run["frames_run"], "history_size": len(history)}
    if history:
        record["last_history"] = history[-1]
    if "visible_outcome" in step:
        record["visible_outcome"] = step["visible_outcome"]
    comparison = step.get("consultation", {})
    if "delta_matched" in comparison:
        record["movement_comparison"] = {k: comparison[k] for k in ("observed_delta", "delta_matched")}
    return record


def write(out: Path, run: dict, event: str) -> None:
    """Publish a start/final snapshot or append one initial/before/after event."""
    if event == "start":
        if (out / RECEIPT).exists() or (out / JOURNAL).exists() or run["status"] != "running":
            raise ValueError("A journal start requires a fresh running episode")
        _snapshot(out, run)
        return
    if event == "final":
        if run["status"] == "running":
            raise ValueError("A final journal snapshot requires a stopped episode")
        _snapshot(out, run)
        (out / JOURNAL).unlink(missing_ok=True)
        return
    if event not in EVENTS:
        raise ValueError(f"Unknown campaign journal event {event!r}")
    entry = _encode_event(run, event)
    with (out / JOURNAL).open("a", encoding="utf-8") as file:
        file.write(json.dumps(entry, separators=(",", ":"), allow_nan=False) + "\n")
        file.flush()
        os.fsync(file.fileno())


def _replay(run: dict, entry: dict) -> None:
    steps = run["steps"]
    event = entry["event"]
    if event == "initial" and run["initial"] is None and not steps:
        run["initial"] = entry["initial"]
        run["frames_run"] = entry["frames_run"]
    elif event == "before" and run["initial"] is not None and (not steps or steps[-1]["after"] is not None):
        step = entry["step"]
        if step["step"] != len(steps) + 1:
            raise ValueError("Nonconsecutive journal decision")
        prior_capture = steps[-1]["after"] if steps else run["initial"]
        step.setdefault("before", prior_capture)
        step["after"] = None
        steps.append(step)
        run["decision_count"] = len(steps)
    elif event == "after" and steps and steps[-1]["step"] == entry["step"] and steps[-1]["after"] is None:
        if not isinstance(entry["after"], dict):
            raise ValueError("Missing after capture")
        steps[-1]["after"] = entry["after"]
        if "visible_outcome" in entry:
            steps[-1]["visible_outcome"] = entry["visible_outcome"]
        if "movement_comparison" in entry:
            steps[-1]["consultation"].update(entry["movement_comparison"])
        run["frames_run"] = entry["frames_run"]
        size = entry["history_size"]
        if type(size) is not int or size < 0:
            raise ValueError("Invalid history size")
        history = run.setdefault("player_history", [])
        if size:
            history.append(entry["last_history"])
            if size > len(history):
                raise ValueError("Missing journal history")
            del history[:-size]
        else:
            history.clear()
    else:
        raise ValueError("Unexpected journal event order")


def recover(out: Path) -> dict:
    """Recover the last complete event. An unterminated tail is uncommitted."""
    run = json.loads((out / RECEIPT).read_text(encoding="utf-8"))
    if not isinstance(run, dict) or run.get("status") != "running":
        return run
    try:
        stream = (out / JOURNAL).open("rb")
    except FileNotFoundError:
        # A final snapshot may have just replaced the start while it was read.
        return json.loads((out / RECEIPT).read_text(encoding="utf-8"))
    with stream:
        for index, line in enumerate(stream, 1):
            if not line.endswith(b"\n"):
                break
            try:
                _replay(run, json.loads(line))
            except (TypeError, KeyError, ValueError, AttributeError) as exc:
                raise ValueError(f"Invalid campaign journal entry {index}: {exc}") from exc
    return run
