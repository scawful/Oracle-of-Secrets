"""Publish LakeSnes recordings or find named checkpoints in Oracle Emulator Sessions."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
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


def _observed_origin(run):
    start = run["start"]
    if "runtime_inputs" not in run:
        # Older receipts predate runtime auditing. Controller-replayed journeys
        # always produce that evidence and cannot inherit the old exemption.
        return None if start.get("kind") == "cold_boot_replayed_controller_inputs" else start
    inputs = run["runtime_inputs"]
    if (not isinstance(inputs, dict) or not isinstance(inputs.get("rom"), dict)
            or inputs["rom"].get("sha256") != run["rom"]["sha256"] or "first_reload" in inputs):
        return None
    if not isinstance(start, dict):
        return None
    kind = start.get("kind")
    if kind in ("resumed_lakesnes_checkpoint", "cold_boot_supplied_sram"):
        checkpoint = kind == "resumed_lakesnes_checkpoint"
        expected = start.get("checkpoint" if checkpoint else "sram") or {}
        seed = inputs.get("seed") or {}
        if (not isinstance(seed, dict) or not isinstance(expected, dict)
                or seed.get("kind") != ("state" if checkpoint else "sram")
                or not seed.get("sha256") or seed["sha256"] != expected.get("sha256")):
            return None
    elif kind in ("cold_boot_blank_sram", "cold_boot_replayed_controller_inputs") and "seed" in inputs:
        return None
    return start


def provenance(run, cache):
    """Follow pinned parents to the actual boot. A loose SRAM has unknown history."""
    if __package__:
        from .campaign_play import matches_sram_export
    else:
        from campaign_play import matches_sram_export
    origin = _observed_origin(run)
    # Each key describes the parent, so apply the child's writes after caching it.
    verified = {}
    result = "unknown"
    while isinstance(origin, dict) and origin.get("kind") in ("resumed_lakesnes_checkpoint", "cold_boot_supplied_sram"):
        is_sram = origin["kind"] == "cold_boot_supplied_sram"
        try:
            parent = origin["prior_run"]
            sha = parent["sha256"]
            artifact = origin["sram" if is_sram else "checkpoint"]
            key = (run["rom"]["sha256"], sha, origin["kind"], artifact["sha256"], artifact.get("bytes"))
            if key in verified or len(verified) >= 256:
                break
            with Path(parent["source"]).open("rb") as stream:
                raw = stream.read(32 * 1024**2 + 1)
            if len(raw) != parent["bytes"] or hashlib.sha256(raw).hexdigest() != sha:
                break
            previous = json.loads(raw)
            if previous["rom"]["sha256"] != run["rom"]["sha256"]:
                break
            if is_sram:
                if not matches_sram_export(previous, artifact, run["rom"]["sha256"]):
                    break
            elif previous["checkpoint"]["sha256"] != artifact["sha256"]:
                break
            verified[key] = "first_wram_write" in run.get("runtime_inputs", {})
            if key in cache:
                result = cache[key]
                break
            run = previous
            origin = _observed_origin(run)
        except (KeyError, OSError, TypeError, ValueError):
            break
    else:
        if not isinstance(origin, dict):
            return "unknown"
        if origin.get("kind") in ("cold_boot_blank_sram", "cold_boot_replayed_controller_inputs"):
            result = "fixture" if "first_wram_write" in run.get("runtime_inputs", {}) else "natural"
        elif origin.get("kind") == "placed_lakesnes_fixture":
            placement = origin.get("placement", {})
            result = "warp" if placement.get("provenance") == "warp" else "fixture"
    if result != "unknown":
        for key, assisted in reversed(verified.items()):
            cache[key] = result
            if assisted and result == "natural":
                result = "fixture"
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


def last_transition(run):
    """Compare settled locations across sampled frames, including doorway fades."""
    previous = run["initial"]
    transition = None
    for step in run["steps"]:
        after = step.get("after")
        destination = campaign_progression.location(after) if after else None
        if not destination:
            continue
        origin = campaign_progression.location(previous)
        if origin and origin != destination:
            transition = {"from": location_label(previous), "to": location_label(after), "step": step["step"]}
        previous = after
    return transition


def publish(session, path, run, output, cache, label=None, first_unproven=None):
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
    artifact = {"path": str(path.parent / checkpoint["path"]), "format": checkpoint["format"],
                "sha256": checkpoint["sha256"], "bytes": len(state_data)}
    transition = last_transition(run)
    policy = run.get("policy") or {}
    if not first_unproven and (run.get("policy_result") or {}).get("status") != "reached":
        route = policy.get("route") or []
        index = (run.get("policy_memory") or {}).get("route_index", 0)
        if 0 <= index < len(route):
            goal = route[index]
            first_unproven = goal.get("name") or goal.get("until") or f"Route step {index + 1}"
        else:
            first_unproven = policy.get("until")
    manifest = {"control": policy.get("mode") or run.get("mode"), "last_transition": transition,
                "first_unproven": first_unproven, "schema": "oracle.playtest-bookmark.v1", "name": name, "provenance": source,
                "session": session, "engine": "LakeSnes", "rom": run["rom"],
                "runtime_sha256": run["runtime_sha256"], "frame": checkpoint["timeline_frame"],
                "state": artifact, "screenshot": {"path": str(path.parent / picture["image"]),
                                                   "sha256": picture["sha256"], "bytes": picture["bytes"]},
                "scene": tail["state"], "location": location_label(tail), "observer": tail.get("observer"),
                "stop_reason": run.get("stop_reason"),
                "recording": str(path), "receipt_sha256": digest, "start": run["start"],
                "decisions": run["decision_count"], **telemetry(run)}
    if "runtime_inputs" in run:
        manifest["runtime_inputs"] = run["runtime_inputs"]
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



BOOKMARK_PROVENANCES = ("natural", "fixture", "warp", "unknown")


def _lookup_json(path: Path) -> dict:
    try:
        if not path.is_file():
            return {}
        with path.open("rb") as stream:
            raw = stream.read(2 * 1024**2 + 1)
        if len(raw) > 2 * 1024**2:
            return {}
        result = json.loads(raw)
        return result if isinstance(result, dict) else {}
    except (OSError, ValueError):
        return {}


def _bookmark_location(manifest: dict) -> str:
    label = manifest.get("location")
    if isinstance(label, str) and label:
        return label
    scene = manifest.get("scene")
    if not isinstance(scene, dict):
        return ""
    capture = {"state": scene, "observer": manifest.get("observer")}
    if (all(type(scene.get(key)) is int for key in ("room", "area", "x", "saved_world"))
            and campaign_progression.location(capture)):
        return location_label(capture)
    room, area = scene.get("room"), scene.get("area")
    if scene.get("indoors") == 1 and type(room) is int and 0 <= room <= 0xFFFF:
        world = scene.get("saved_world")
        return oos_locations.room_label(room, world if type(world) is int else 0)
    if scene.get("indoors") == 0 and type(area) is int and 0 <= area < 0xC0:
        return oos_locations.area_label(area) if area < 0x80 else f"Area ${area:02X}"
    return ""


def find_bookmarks(query: str, *, provenance: str | None = None,
                   rom_hash: str | None = None, limit: int = 10) -> list[dict]:
    """Read existing registry manifests in newest-bookmark order."""
    words = query.casefold().split()
    refs = []
    for index in session_records.records_dir().glob("*.json"):
        record = _lookup_json(index)
        entries = record.get("bookmarks")
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            manifest = entry.get("manifest")
            if not isinstance(manifest, str) or not Path(manifest).is_absolute():
                continue
            time_text = entry.get("at") or record.get("updated_at") or ""
            try:
                stamp = datetime.fromisoformat(time_text).timestamp()
            except (ValueError, TypeError, OSError):
                stamp = 0
            refs.append((stamp, manifest, entry, time_text, record.get("owner")))

    matches = []
    seen = set()
    for _, path_text, entry, at, owner in sorted(refs, key=lambda ref: (ref[0], ref[1]), reverse=True):
        try:
            path = Path(path_text).resolve(strict=True)
        except (OSError, ValueError, RuntimeError):
            continue
        if path in seen:
            continue
        seen.add(path)
        manifest = _lookup_json(path)
        engine = manifest.get("engine")
        if (manifest.get("schema") != "oracle.playtest-bookmark.v1"
                or not isinstance(engine, str)
                or engine.casefold() not in ("lakesnes", "mesen2-oos", "mesen2")):
            continue
        source = manifest.get("provenance", entry.get("provenance"))
        if source not in BOOKMARK_PROVENANCES:
            source = "unknown"
        if provenance and provenance != source:
            continue
        rom = manifest.get("rom")
        if not isinstance(rom, dict):
            continue
        hashes = {key: rom[key].lower() for key, count in (("sha256", 64), ("sha1", 40))
                  if isinstance(rom.get(key), str) and re.fullmatch(rf"[0-9a-fA-F]{{{count}}}", rom[key])}
        if not hashes or rom_hash and not any(value.startswith(rom_hash.lower()) for value in hashes.values()):
            continue
        name = manifest.get("name") or entry.get("name")
        if not isinstance(name, str) or not name:
            continue
        location = _bookmark_location(manifest)
        if not all(word in f"{name} {location}".casefold() for word in words):
            continue
        recording = manifest.get("recording")
        if engine.casefold() == "lakesnes" and isinstance(recording, str) and recording:
            if not (path.parent / recording).is_file():
                continue
        for key in ("state", "screenshot"):
            item = manifest.get(key)
            artifact = item.get("path") if isinstance(item, dict) else None
            if not isinstance(artifact, str) or not artifact or not (path.parent / artifact).is_file():
                break
        else:
            identity = {"path": next((rom[key] for key in ("source", "path", "filename", "name")
                                      if isinstance(rom.get(key), str) and rom[key]), None), **hashes}
            matches.append({"name": name, "location": location, "engine": engine, "provenance": source,
                            "rom": identity, "manifest": str(path), "at": at, "session_owner": owner,
                            "start": manifest.get("start"), "control": manifest.get("control"),
                            "last_transition": manifest.get("last_transition"),
                            "first_unproven": manifest.get("first_unproven"),
                            "runtime_inputs": manifest.get("runtime_inputs"),
                            "audit": manifest.get("audit") if isinstance(manifest.get("audit"), dict) else None})
            if len(matches) == limit:
                break
    return matches


def print_bookmarks(matches: list[dict], *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(matches, indent=2, ensure_ascii=False))
        return
    if not matches:
        print("No available bookmarks matched.")
    for row in matches:
        identity = row["rom"]
        key = "sha256" if "sha256" in identity else "sha1"
        print(f"{row['name']} · {row['engine']} · {row['provenance']}")
        if row["location"] and row["location"] != row["name"]:
            print(f"  {row['location']}")
        print(f"  ROM {key.upper()} {identity[key]}")
        if identity["path"]:
            print(f"  {identity['path']}")
        print(f"  Session owner: {row.get('session_owner') or 'unrecorded'} · control: {row.get('control') or 'unrecorded'}")
        if row["engine"].casefold() == "lakesnes":
            inputs = row.get("runtime_inputs") or {}
            if inputs:
                write = inputs.get("first_hp_write") or inputs.get("first_wram_write")
                if write:
                    print(f"  Driver WRAM write at ${write['address']:06X}, frame {write['frame']}")
                else:
                    print("  No driver WRAM write observed in this episode")
                if "first_reload" in inputs:
                    print(f"  Driver reloaded {inputs['first_reload']['kind']} "
                          f"at frame {inputs['first_reload']['frame']}")
            else:
                print("  Driver WRAM writes unrecorded")
        start = row["start"] if isinstance(row.get("start"), dict) else {}
        parent = start.get("prior_run") or start.get("sram")
        parent = parent if isinstance(parent, dict) else {}
        print(f"  Start: {start.get('kind', 'unrecorded')} {parent.get('source', '')}")
        move = row.get("last_transition")
        if isinstance(move, dict) and {"from", "to", "step"} <= move.keys():
            print(f"  Last observed transition: {move['from']} -> {move['to']} (step {move['step']})")
        print(f"  First unproven: {row.get('first_unproven') or 'unrecorded'}")
        audit = row.get("audit")
        if audit:
            print(f"  save check: {audit.get('stop')} {'PASS' if audit.get('ok') else 'FAIL'}"
                  f" (item map {str(audit.get('atlas_sha256') or '?')[:8]})")
        print(f"  {row['manifest']}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--find", metavar="PLACE", help="Find available bookmarks by name or location")
    action.add_argument("--bookmark", nargs=2, metavar=("LABEL", "RUN_JSON"), action="append")
    parser.add_argument("--first-unproven", help="First unresolved action for one named checkpoint")
    parser.add_argument("--owner")
    parser.add_argument("--out", type=Path, help="Fresh AFS directory for the index")
    parser.add_argument("--provenance", choices=BOOKMARK_PROVENANCES, help="Filter --find by checkpoint provenance")
    parser.add_argument("--rom-hash", metavar="HEX", help="Filter --find by SHA-1 or SHA-256 prefix (8–64 digits)")
    parser.add_argument("--limit", type=int, help="Max --find results (default 10, max 50)")
    parser.add_argument("--json", action="store_true", help="Print --find results as JSON")
    args = parser.parse_args(argv)
    if args.first_unproven and len(args.bookmark or []) != 1:
        parser.error("--first-unproven requires one --bookmark")
    if args.find is not None:
        if args.owner or args.out:
            parser.error("--find cannot be combined with --owner or --out")
        if not args.find.strip():
            parser.error("--find requires a place or name")
        if args.rom_hash is not None and not re.fullmatch(r"[0-9a-fA-F]{8,64}", args.rom_hash):
            parser.error("--rom-hash must be an 8–64 digit hexadecimal prefix")
        limit = 10 if args.limit is None else args.limit
        if not 1 <= limit <= 50:
            parser.error("--limit must be between 1 and 50")
        matches = find_bookmarks(args.find, provenance=args.provenance, rom_hash=args.rom_hash, limit=limit)
        print_bookmarks(matches, as_json=args.json)
        return 0
    if not args.owner or not args.out:
        parser.error("--bookmark requires --owner and --out")
    if args.provenance or args.rom_hash or args.limit is not None or args.json:
        parser.error("Search filters require --find")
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
            publish(session, path, run, output, cache, label, args.first_unproven)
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
