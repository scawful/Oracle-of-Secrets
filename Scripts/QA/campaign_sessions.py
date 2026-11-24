"""Publish LakeSnes campaign recordings and named checkpoints to Oracle Emulator Sessions."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import time

if __package__:
    from . import campaign_progression, campaign_report
else:
    import campaign_progression
    import campaign_report

SCRIPTS = Path(__file__).resolve().parents[1]
for directory in (SCRIPTS / "Agents", SCRIPTS / "Debug"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
import session_records
import oos_locations


def start(owner, purpose, directory, deadline, recording):
    session = session_records.new_session_id(owner, purpose)
    session_records.start(session, owner=owner, purpose=purpose, lane="lakesnes", run_dir=directory,
                          deadline=deadline, pid=os.getpid())
    session_records.set_state(session, "running", engine="LakeSnes", log=str(recording))
    if session_records.set_recording(session, recording, kind="controller receipts and keyframes") is None:
        session_records.set_state(session, "failed", error="AFS recording index unavailable")
        raise OSError(f"Could not register the campaign recording for {session}")
    return session


def provenance(run, cache):
    """Follow pinned parents to the actual boot. A supplied SRAM has unknown history."""
    origin = run["start"]
    verified = set()
    result = "unknown"
    while isinstance(origin, dict) and origin.get("kind") == "resumed_lakesnes_checkpoint":
        try:
            parent = origin["prior_run"]
            sha = parent["sha256"]
            key = (run["rom"]["sha256"], sha, origin["checkpoint"]["sha256"])
            if key in cache:
                result = cache[key]
                break
            if key in verified or len(verified) >= 256:
                break
            with Path(parent["source"]).open("rb") as stream:
                raw = stream.read(32 * 1024**2 + 1)
            if len(raw) != parent["bytes"] or hashlib.sha256(raw).hexdigest() != sha:
                break
            previous = json.loads(raw)
            if previous["rom"]["sha256"] != run["rom"]["sha256"]:
                break
            if previous["checkpoint"]["sha256"] != origin["checkpoint"]["sha256"]:
                break
            origin = previous["start"]
            verified.add(key)
        except (KeyError, OSError, TypeError, ValueError):
            break
    else:
        if not isinstance(origin, dict):
            return "unknown"
        if origin.get("kind") == "cold_boot_blank_sram":
            result = "natural"
        elif origin.get("kind") == "placed_lakesnes_fixture":
            placement = origin.get("placement", {})
            result = "warp" if placement.get("provenance") == "warp" else "fixture"
    if result != "unknown":
        cache.update(dict.fromkeys(verified, result))
    return result


def location_label(capture):
    state = capture["state"]
    if campaign_progression.location(capture):
        if (not state["indoors"] and state["area"] == 0x80 and state["room"] == 0x180
                and state["x"] < 256 and state["saved_world"] == 0):
            return "Kalyxo Maku Tree Grove"
        if not state["indoors"] and 0 <= state["area"] < 0xC0:
            return oos_locations.area_label(state["area"])
        if state["indoors"]:
            names = oos_locations.room_names(state["room"])
            if names:
                return f"Room ${state['room']:03X} " + " / ".join(names)
            if state["room"] in campaign_report.ROOM_STOPS:
                return campaign_report.ROOM_STOPS[state["room"]]
    return campaign_report.phases_and_location(state, capture.get("observer"))[1].replace("`", "")


def update_frame(session, directory, run, capture, *, step=None):
    """Publish a pointer to an already saved controller image."""
    frame = {"image": str((directory / capture["image"]).resolve()), "frame": capture["timeline_frame"],
             "location": location_label(capture), "step": run["decision_count"] if step is None else step,
             "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    session_records.update(session, lambda row: row.update(live_frame=frame, rom=run["rom"],
                                                           runtime_sha256=run.get("runtime_sha256")))


def live_journal(session, directory, write):
    if not session:
        return write
    if Path(session).name != session:
        raise ValueError("Invalid campaign session ID")
    row = json.loads(session_records.record_path(session).read_text())
    if (row.get("lane") != "lakesnes" or row.get("state") != "running"
            or not directory.resolve().is_relative_to(Path(row["run_dir"]).resolve())):
        raise ValueError("Episode output does not belong to this active campaign session")
    next_sample = 0.0

    def write_and_sample(out, run, event):
        nonlocal next_sample
        write(out, run, event)
        if event not in ("initial", "after") or time.monotonic() < next_sample:
            return
        packet = run["initial"] if event == "initial" else run["steps"][-1]["after"]
        update_frame(session, out, run, packet)
        next_sample = time.monotonic() + 2

    return write_and_sample


def telemetry(run):
    def endpoint(capture):
        return {"frame": capture.get("timeline_frame", capture["frame"]), "image": capture["image"],
                "xy": [capture["state"]["x"], capture["state"]["y"]]}

    metrics = campaign_progression.episode_metrics(run)
    milestones = metrics.pop("events")
    by_frame = {}
    for event in milestones:
        by_frame.setdefault(event["frame"], []).append(
            {k: v for k, v in event.items() if k not in ("before", "capture", "frame")})
    moments = []
    for step in run["steps"]:
        a, b = step["before"], step.get("after")
        if b is None:
            continue
        changed = {}
        for group in ("flags", "supplies", "inventory", "resources"):
            left, right = a.get("observer", {}).get(group), b.get("observer", {}).get(group)
            if isinstance(left, dict) and isinstance(right, dict):
                for key in sorted(left.keys() | right.keys()):
                    if left.get(key) != right.get(key):
                        changed[f"{group}.{key}"] = [left.get(key), right.get(key)]
        for group, keys in (("state", ("module", "sub", "indoors", "room", "area", "saved_world",
                                       "game_state", "crystals", "msg_sub", "message")),
                            ("observer", ("health", "max_health", "finale_fight", "breach_event"))):
            left, right = a.get(group, {}), b.get(group, {})
            for key in keys:
                if key in left and key in right and left[key] != right[key]:
                    changed[key] = [left[key], right[key]]
        events = by_frame.get(b["frame"], [])
        if changed or events or step.get("consultation"):
            moment = {"step": step["step"], "input": step["input"], "before": endpoint(a),
                      "after": endpoint(b), "changes": changed, "events": events}
            if step.get("consultation"):
                moment["consultation"] = step["consultation"]
            moments.append(moment)
    return {"metrics": metrics, "moments": moments}


def publish(session, path, run, output, cache, label=None):
    """Reference original session artifacts. Reuse the exporter's digest and size checks."""
    if __package__:
        from .campaign_play import CHECKPOINT_LIMIT, verified_artifact
    else:
        from campaign_play import CHECKPOINT_LIMIT, verified_artifact
    checkpoint = run["checkpoint"]
    state_data = verified_artifact(path.parent, checkpoint["path"], checkpoint, CHECKPOINT_LIMIT)
    picture = checkpoint["observation"]
    verified_artifact(path.parent, picture["image"], picture, 2 * 1024**2)
    tail = run["steps"][-1]["after"] if run["steps"] else run["initial"]
    if (tail["image"] != picture["image"] or tail["timeline_frame"] != checkpoint["timeline_frame"]
            or run["runtime_sha256"] != checkpoint["runtime_sha256"]):
        raise ValueError("Campaign bookmark differs from the final checkpoint")
    name = label or location_label(tail)
    source = provenance(run, cache)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    cache[(run["rom"]["sha256"], digest, checkpoint["sha256"])] = source
    artifact = {"path": str(path.parent / checkpoint["path"]), "format": checkpoint["format"],
                "sha256": checkpoint["sha256"], "bytes": len(state_data)}
    manifest = {"schema": "oracle.playtest-bookmark.v1", "name": name, "provenance": source,
                "session": session, "engine": "LakeSnes", "rom": run["rom"],
                "runtime_sha256": run["runtime_sha256"], "frame": checkpoint["timeline_frame"],
                "state": artifact, "screenshot": {"path": str(path.parent / picture["image"]),
                                                   "sha256": picture["sha256"], "bytes": picture["bytes"]},
                "scene": tail["state"], "location": location_label(tail), "observer": tail.get("observer"),
                "stop_reason": run.get("stop_reason"),
                "recording": str(path), "receipt_sha256": digest, "start": run["start"],
                "decisions": run["decision_count"], **telemetry(run)}
    if run.get("sram_export"):
        manifest["cartridge_sram"] = {**run["sram_export"], "path": str(path.parent / run["sram_export"]["path"])}
    with output.open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, separators=(",", ":"), ensure_ascii=False)
        stream.write("\n")
    if session_records.add_bookmark(session, name, source, output) is None:
        raise OSError(f"Saved {output} but could not index its bookmark in session {session}")
    update_frame(session, path.parent, run, tail)


def resolve_bookmark(path: Path, rom: Path, lakesnes: Path | None = None) -> Path:
    """Resolve a saved LakeSnes bookmark to its exact campaign receipt."""
    if __package__:
        from .campaign_play import CHECKPOINT_FORMAT, fingerprint_runtime, load_prior_run, read_source
        from .lakesnes_gauntlet import find_lakesnes
    else:
        from campaign_play import CHECKPOINT_FORMAT, fingerprint_runtime, load_prior_run, read_source
        from lakesnes_gauntlet import find_lakesnes

    mesen_help = ("Mesen bookmarks require the matching Mesen2-OOS runtime and ROM; "
                  "load the state in Mesen2-OOS instead of Campaign Series")
    if path.suffix.lower() == ".mss":
        raise ValueError(mesen_help)
    path = path.expanduser().resolve(strict=True)
    bookmark = json.loads(read_source(path, 2 * 1024**2))
    if not isinstance(bookmark, dict) or bookmark.get("schema") != "oracle.playtest-bookmark.v1":
        raise ValueError("Unsupported playtest bookmark schema")
    engine = bookmark.get("engine")
    state, picture = bookmark.get("state"), bookmark.get("screenshot")
    if ((isinstance(engine, str) and engine.lower().startswith("mesen"))
            or (isinstance(state, dict) and str(state.get("path", "")).lower().endswith(".mss"))):
        raise ValueError(mesen_help)
    if engine != "LakeSnes" or not isinstance(state, dict) or state.get("format") != CHECKPOINT_FORMAT:
        raise ValueError("Campaign Series requires a LakeSnes LSSF bookmark")
    if not isinstance(picture, dict):
        raise ValueError("Bookmark lacks its screenshot record")
    recording = bookmark.get("recording")
    if not isinstance(recording, str) or not Path(recording).is_absolute():
        raise ValueError("Bookmark lacks an absolute campaign recording path")
    receipt = Path(recording).resolve(strict=True)
    if receipt.name != "run.json" or not receipt.is_file():
        raise ValueError("Bookmark recording must be a campaign run.json receipt")

    rom_bytes = read_source(rom.expanduser().resolve(strict=True), 16 * 1024**2)
    cartridge = bookmark.get("rom")
    if (not isinstance(cartridge, dict) or cartridge.get("bytes") != len(rom_bytes)
            or cartridge.get("sha256") != hashlib.sha256(rom_bytes).hexdigest()):
        raise ValueError("Bookmark ROM differs from the selected cartridge")
    runtime = fingerprint_runtime(find_lakesnes(lakesnes).resolve())
    if bookmark.get("runtime_sha256") != runtime:
        raise ValueError("Bookmark requires the matching LakeSnes runtime")
    setup, _, _, _, _ = load_prior_run(receipt, rom_bytes, runtime)
    if bookmark.get("receipt_sha256") != setup["prior_run"]["sha256"]:
        raise ValueError("Bookmark recording digest differs from its campaign receipt")
    checkpoint = setup["checkpoint"]
    if type(bookmark.get("frame")) is not int or bookmark["frame"] != checkpoint["timeline_frame"]:
        raise ValueError("Bookmark frame differs from its campaign checkpoint")
    for name, record, expected, key in (
        ("checkpoint", state, checkpoint, "path"),
        ("screenshot", picture, checkpoint["observation"], "image"),
    ):
        expected_path = (receipt.parent / expected[key]).resolve()
        raw_path = record.get("path")
        if (not isinstance(raw_path, str) or not Path(raw_path).is_absolute()
                or Path(raw_path).resolve() != expected_path
                or record.get("bytes") != expected["bytes"]
                or record.get("sha256") != expected["sha256"]):
            raise ValueError(f"Bookmark {name} differs from its campaign receipt")
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", required=True)
    parser.add_argument("--out", type=Path, required=True, help="Fresh AFS directory for the index")
    parser.add_argument("--bookmark", nargs=2, metavar=("LABEL", "RUN_JSON"), action="append", required=True)
    args = parser.parse_args(argv)
    out = args.out.expanduser().resolve()
    out.mkdir(parents=True, exist_ok=False)
    index = out / "bookmarks.json"
    session = start(args.owner, "Index saved campaign checkpoints", out, 0, index)
    entries, cache = [], {}
    try:
        for number, (label, receipt) in enumerate(args.bookmark, 1):
            path = Path(receipt).expanduser().resolve()
            run = campaign_report.load_run(path)
            if run["status"] != "complete" or not run.get("checkpoint"):
                raise ValueError(f"No resumable checkpoint in {path}")
            output = out / f"bookmark-{number:03}.json"
            publish(session, path, run, output, cache, label)
            entries.append({"name": label, "manifest": str(output)})
        index.write_text(json.dumps({"session": session, "bookmarks": entries}, indent=2) + "\n")
    except (OSError, ValueError, KeyError) as error:
        session_records.set_state(session, "failed", error=str(error))
        parser.exit(1, f"{parser.prog}: {error}\n")
    session_records.set_state(session, "done")
    print(index)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
