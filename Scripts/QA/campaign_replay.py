#!/usr/bin/env python3
"""Replay recorded controller inputs and compare native pictures and observations."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

from PIL import Image

from campaign_play import (ACTIONS, SRAM_CRYSTALS, fingerprint_runtime, find_lakesnes,
                           read_source, source_record)
import campaign_sessions
from campaign_progression import capture_observer
from campaign_report import capture_path, load_run
from lakesnes_gauntlet import LakeSnesRuntime

def verify(path, rom, *, lakesnes=None, sram=None, progress=None, tripwires=False):
    path = path.resolve()
    run = load_run(path)
    if run["status"] != "complete":
        raise ValueError("Replay requires a stopped, complete input receipt")
    start = run["start"]
    rom_bytes = read_source(rom, 16 * 1024**2)
    if hashlib.sha256(rom_bytes).hexdigest() != run["rom"]["sha256"]:
        raise ValueError("Replay ROM differs from the recorded cartridge")
    library = find_lakesnes(lakesnes)
    stamp = fingerprint_runtime(library)
    if run.get("runtime_sha256", stamp) != stamp:
        raise ValueError("LakeSnes runtime differs from the recording")
    if sram is not None:
        raise ValueError("Campaign replay starts at file select with blank SRAM")
    from campaign_controller_replay import EpisodeClock, chain, replay, require_fresh_inputs
    episodes = chain(path, run["rom"]["sha256"], stamp)
    report = {"receipt": str(path), "rom_sha256": run["rom"]["sha256"], "runtime_sha256": stamp,
              "status": "verified", "inputs_matched": 0, "pictures_matched": 0}
    def mismatch(capture, field):
        report.update(status="diverged", first_difference=field, frame=capture["timeline_frame"])

    def match(runtime, captured, *, rendered=True):
        probe = runtime.probe()
        probe["crystals"] = runtime.u8(SRAM_CRYSTALS)
        for key, value in captured["state"].items():
            if probe.get(key) != value:
                mismatch(captured, f"state.{key}")
                return False
        if "observer" in captured:
            active = capture_observer(runtime)
            for key, value in captured["observer"].items():
                if isinstance(value, dict):
                    # The observer can gain new flags in a later runner version.
                    observed = active.get(key)
                    if key == "flags":
                        observed = {k: observed.get(k) for k in value}
                else:
                    observed = active.get(key)
                if observed != value:
                    mismatch(captured, f"observer.{key}")
                    return False
        if rendered:
            with Image.open(capture_path(path, captured)) as image:
                expected = image.convert("RGBA").tobytes()
            if expected != runtime.screenshot_rgba():
                mismatch(captured, "picture")
                return False
            report["pictures_matched"] += 1
        if runtime.frames_run != captured["frame"]:
            mismatch(captured, "frame")
            return False
        return True

    import tripwires as tripwires_mod
    monitor = tripwires_mod.make_monitor(tripwires)
    try:
        with LakeSnesRuntime(rom_bytes, lakesnes_dir=library, tripwires=monitor) as runtime:
            if len(episodes) > 1:
                replay(runtime, episodes[:-1], ACTIONS)
                runtime = EpisodeClock(runtime)
            else:
                runtime.reset(hard=True)
            runtime.step(start["warmup_frames"])
            if not match(runtime, run["initial"]):
                return report
            if progress:
                progress(0, run, run["initial"])
            for event in run["steps"]:
                control = event["input"]
                hold, release = control["hold_frames"], control["release_frames"]
                button = control["button"]
                if (button != event["action"] or button not in ACTIONS or type(hold) is not int
                        or type(release) is not int or not 1 <= hold <= 600 or not 0 <= release <= 600):
                    raise ValueError("Invalid recorded controller timing")
                runtime.step(hold, "" if button == "neutral" else button.upper())
                runtime.step(release)
                if not match(runtime, event["after"]):
                    return report
                report["inputs_matched"] += 1
                count = report["inputs_matched"]
                if progress and (count % 64 == 0 or count == len(run["steps"])):
                    progress(count, run, event["after"])
            require_fresh_inputs(runtime.input_evidence, runtime.rom_sha256)
    finally:
        report.update(tripwires_mod.receipt_summary(monitor))
        if tripwires_mod.tripped(monitor):
            report["status"] = "tripwire"
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--rom", required=True, type=Path)
    parser.add_argument("--lakesnes", type=Path)
    parser.add_argument("--sram", type=Path)
    parser.add_argument("--out", type=Path, help="Fresh optional replay report")
    parser.add_argument("--owner", default=os.environ.get("AFS_AGENT_NAME") or os.environ.get("AGENT_NAME") or "Campaign Replay")
    import tripwires as tripwires_mod
    tripwires_mod.add_cli_flag(parser)
    args = parser.parse_args(argv)
    session = None
    code = 1
    try:
        if args.out is None:
            parent = campaign_sessions.session_records.records_dir().parent / "campaign_replays"
            parent.mkdir(parents=True, exist_ok=True)
            args.out = Path(tempfile.mkdtemp(prefix="replay-", dir=parent)) / "replay.json"
        output = args.out.resolve()
        if output.exists():
            raise FileExistsError(f"Replay output already exists: {output}")
        session = campaign_sessions.start(args.owner, "Replay recorded controller inputs", output.parent, 0,
                                          args.receipt.resolve())
        def progress(step, run, capture):
            campaign_sessions.update_frame(session, args.receipt.resolve().parent, run, capture, step=step)
            campaign_sessions.session_records.set_progress(session, f"Replayed {step} of {len(run['steps'])} inputs",
                                                          receipt=str(args.receipt.resolve()))
        report = verify(args.receipt, args.rom, lakesnes=args.lakesnes, sram=args.sram, progress=progress,
                        tripwires=args.tripwires)
        result = json.dumps(report, indent=2) + "\n"
        with output.open("x", encoding="utf-8") as file:
            file.write(result)
        print(result, end="")
        code = 0 if report["status"] == "verified" else 2
        return code
    except (OSError, KeyError, ValueError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        return 1
    finally:
        if session:
            campaign_sessions.session_records.set_state(session, "done" if code == 0 else "failed",
                                                       exit_code=code, replay_report=str(output))


if __name__ == "__main__":
    raise SystemExit(main())
