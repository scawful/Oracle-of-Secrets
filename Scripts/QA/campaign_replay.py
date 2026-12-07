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

from campaign_play import (ACTIONS, SRAM_CRYSTALS, fingerprint_runtime, find_lakesnes, load_prior_run,
                           read_source, source_record)
import campaign_sessions
from campaign_progression import capture_observer
from campaign_report import capture_path, load_run
from lakesnes_gauntlet import LakeSnesRuntime

try:
    import savestate_guard
except ImportError:
    _sg_qa_dir = str(Path(__file__).resolve().parent)
    if _sg_qa_dir not in sys.path:
        sys.path.insert(0, _sg_qa_dir)
    import savestate_guard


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
            resumed = start["kind"] == "resumed_lakesnes_checkpoint"
            if resumed:
                prior_path = Path(start["prior_run"]["source"])
                encoded = read_source(prior_path, 32 * 1024**2)
                if source_record(prior_path, encoded)["sha256"] != start["prior_run"]["sha256"]:
                    raise ValueError("The parent receipt has changed")
                prior_start, saved, image, _, _ = load_prior_run(prior_path, rom_bytes, stamp)
                if image != capture_path(path, run["initial"]).read_bytes():
                    raise ValueError("The inherited first picture differs from the parent checkpoint")
                prior_doc = json.loads(encoded)
                prior_ckpt = prior_path.parent / prior_start["checkpoint"]["path"]
                prior_meta = {
                    "rom_sha256": prior_doc["rom"]["sha256"],
                    "state_sha256": prior_start["checkpoint"]["sha256"],
                }
                savestate_guard.require_matching_savestate(
                    prior_ckpt,
                    rom_sha256=runtime.rom_sha256,
                    metadata=prior_meta,
                )
                runtime.load_state(saved, state_path=prior_ckpt, metadata=prior_meta)
            elif start["kind"] == "placed_lakesnes_fixture":
                # The zero-input fixture defines a starting point. The setup is
                # recorded separately in its survey. Only its saved state is checked here.
                if run["steps"] or not run.get("checkpoint"):
                    raise ValueError("A fixture origin requires a zero-input placement checkpoint")
                fix_start, saved, _, _, _ = load_prior_run(path, rom_bytes, stamp)
                fix_ckpt = path.parent / fix_start["checkpoint"]["path"]
                fix_meta = {
                    "rom_sha256": run["rom"]["sha256"],
                    "state_sha256": fix_start["checkpoint"]["sha256"],
                }
                savestate_guard.require_matching_savestate(
                    fix_ckpt,
                    rom_sha256=runtime.rom_sha256,
                    metadata=fix_meta,
                )
                runtime.load_state(saved, state_path=fix_ckpt, metadata=fix_meta)
                resumed = True
                report["scope"] = "restored fixture observation"
            else:
                if start["kind"] == "cold_boot_supplied_sram":
                    seed = read_source(sram or Path(start["sram"]["source"]), 1024**2)
                    if hashlib.sha256(seed).hexdigest() != start["sram"]["sha256"] or not runtime.load_sram(seed):
                        raise ValueError("The supplied starting SRAM differs from the recording")
                elif start["kind"] != "cold_boot_blank_sram":
                    raise ValueError("Unsupported campaign replay starting point")
                runtime.reset(hard=True)
                runtime.step(start["warmup_frames"])
            if not match(runtime, run["initial"], rendered=not resumed):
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
