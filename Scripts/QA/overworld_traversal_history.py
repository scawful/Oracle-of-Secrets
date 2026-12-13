"""Import passive overworld-edge measurements into a local SQLite history.

  overworld_traversal_history.py --db history.sqlite import edges.json --route house-to-d1
  overworld_traversal_history.py --db history.sqlite records --route house-to-d1

For a controller journal, supply its --input-audit and --blank-sram to validate
a new-file start. The producer binds the exact journal using run_sha256. Dense,
settled crossings after observed registration, the house and its exit qualify
for frame records. Sparse and historical observations remain in the history.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
from pathlib import Path
from statistics import median


def read(path):
    return json.loads(Path(path).read_bytes())


def sha(path):
    hasher = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while chunk := stream.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def digest(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("Expected SHA-256 identity")
    return value


def count(value):
    if type(value) is not int or value < 0:
        raise ValueError("Expected nonnegative integer")
    return value


def direction(buttons):
    axes = {
        part.lower()
        for chord in buttons
        for part in re.split(r"[+| ,]+", str(chord))
        if part.lower() in {"up", "down", "left", "right"}
    }
    return next(iter(axes)) if len(axes) == 1 else "unknown"


def valid_pad(buttons):
    return isinstance(buttons, str) and all(
        key
        in {
            "UP",
            "DOWN",
            "LEFT",
            "RIGHT",
            "A",
            "B",
            "X",
            "Y",
            "L",
            "R",
            "START",
            "SELECT",
        }
        for key in re.split(r"[+| ,]+", buttons.upper())
        if key
    )


def open_history(path):
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute(
        """CREATE TABLE IF NOT EXISTS crossings (
        rom TEXT, route TEXT, recording TEXT, origin INTEGER, destination INTEGER,
        direction TEXT, start INTEGER, end INTEGER, clock TEXT, eligible INTEGER,
        metrics TEXT, evidence TEXT, PRIMARY KEY (rom, route, recording, start, end))"""
    )
    return db


def journal_inputs(run, audit, blank, rom):
    """Validate the private cold-title journals produced by the edge recorder's users."""
    if bool(audit) != bool(blank):
        raise ValueError("Supply both the runtime audit and initial blank SRAM")
    if not audit:
        return None
    boot = Path(blank).read_bytes()
    if (
        len(boot) != 8192
        or boot[0] not in (0, 255)
        or boot != boot[:1] * len(boot)
        or hashlib.sha256(boot).hexdigest() != run.get("blank_sha256")
        or run.get("blank_byte") != boot[0]
    ):
        raise ValueError("Blank SRAM evidence disagrees with the journal")
    events = [json.loads(line) for line in Path(audit).read_text().splitlines() if line]
    if events and events[-1] == {"event": "command_exit", "code": 0}:
        events.pop()
    if (
        len(events) != 1
        or events[0].get("event") != "rom"
        or events[0].get("frame") != 0
        or events[0].get("sha256") != rom
        or not events[0].get("runtime")
    ):
        raise ValueError("Expected one power-on cartridge load and no later runtime injections")
    return str(events[0]["runtime"])


def controller_steps(report, run_path, audit, blank):
    """Return episode frame intervals, strict origin evidence, and recording identity."""
    rom = report["rom_sha256"]
    if not run_path:
        if audit or blank:
            raise ValueError("Input origin checks require a bound run")
        return [], None, None
    if sha(run_path) != digest(report.get("run_sha256")):
        raise ValueError("Controller journal changed since the edge recording")
    run = read(run_path)
    bare_tape = run.get("schema") == "oos.controller-tape.v1"
    if bare_tape or report.get("coverage") == "hardware frame observer":
        from overworld_edges import OverworldEdgeRecorder

        OverworldEdgeRecorder.verify_controller_inputs(report, Path(run_path))
    if bare_tape:
        if audit or blank:
            raise ValueError("A bare tape has no registration or house observations to certify")
        # The recorder binds the ROM and all pad frames. The tape has no
        # per-step poses from which to establish origin or approach metrics.
        return [], None, None
    if run.get("rom_sha256", run.get("rom", {}).get("sha256")) != rom:
        raise ValueError("Cartridge differs between controller and edge receipts")
    intervals = []
    recording = None
    if run.get("schema") == "oracle.campaign-play.v1":
        if audit or blank:
            raise ValueError("Campaign receipts carry their own runtime input evidence")
        from campaign_controller_replay import chain

        from campaign_progression import observer

        prefix = count(run["start"].get("timeline_frame", 0))
        episodes = chain(Path(run_path), rom, digest(run.get("runtime_sha256")))
        for _, episode in episodes:
            for step in episode["steps"]:
                before, after = step["before"], step["after"]
                intervals.append(
                    (
                        before.get("timeline_frame", before["frame"]) - prefix,
                        after.get("timeline_frame", after["frame"]) - prefix,
                        step["input"]["button"],
                        {**before["state"], "hp": observer(before).get("health")},
                        {**after["state"], "hp": observer(after).get("health")},
                        step.get("evidence", {}),
                    )
                )
        recording = report["run_sha256"]
    else:
        recording = journal_inputs(run, audit, blank, rom)
        t = 0
        for step in run["steps"]:
            end = t + count(step["frames"])
            if end <= t or not valid_pad(step["buttons"]):
                raise ValueError("Invalid timed controller input")
            intervals.append((t, end, step["buttons"], step["before"], step["after"], {}))
            t = end
    # Require actual observed new-file registration, followed by settled house
    # and outdoor observations. A checkpoint or a seed label cannot supply these.
    stage, exit_frame = 0, None
    for _, end, _, _, state, _ in intervals:
        if stage == 0 and state.get("module") == 4:
            stage = 1
        elif (
            stage == 1
            and state.get("module") == 7
            and state.get("indoors") == 1
            and state.get("room") == 0x104
        ):
            stage = 2
        elif (
            stage == 2
            and state.get("module") == 9
            and not state.get("indoors")
            and state.get("sub") == 0
        ):
            exit_frame = end
            break
    return intervals, exit_frame if recording else None, recording


def frame_offset(report, edge, steps):
    if report.get("frame_clock") == "runtime.frames_run":
        return 0
    offsets = set()
    for capture in edge.get("captures", []):
        scene = Path(capture.get("scene") or "").name.split(".")[0]
        if scene.isdecimal() and 0 < int(scene) <= len(steps):
            step = steps[int(scene) - 1]
            if step[4].get("area") != capture["area"]:
                raise ValueError("Recorded screen disagrees with its controller step")
            offsets.add(capture["frame"] - step[1])
    if len(offsets) > 1:
        raise ValueError("Controller and scene frame clocks diverge")
    return next(iter(offsets), None)


def outdoor(state, area):
    return state.get("module") == 9 and state.get("indoors") == 0 and state.get("area") == area


def summarize_approach(steps, start, end, origin):
    """Count complete observed input intervals on this visit leading to the edge."""
    eligible = [s for s in steps if s[1] <= start]
    approach = []
    for s in reversed(eligible):
        if not (outdoor(s[3], origin) and outdoor(s[4], origin)):
            break
        approach.append(s)
    if not approach:
        return {}
    stationary = 0
    hp_loss = []
    target_hits = []
    for _, _, buttons, before, after, evidence in approach:
        if (
            before.get("sub") == after.get("sub") == 0
            and not before.get("msg_sub")
            and not after.get("msg_sub")
            and direction([buttons]) != "unknown"
            and all(k in before and k in after and before[k] == after[k] for k in ("x", "y"))
        ):
            stationary += 1
        if type(before.get("hp")) is int and type(after.get("hp")) is int:
            hp_loss.append(max(0, before["hp"] - after["hp"]))
        if type(evidence.get("target_hp_drop")) is int:
            target_hits.append(evidence["target_hp_drop"])
    return {
        "sampled_visit_start": approach[-1][0],
        "sampled_visit_frames": end - approach[-1][0],
        "sampled_approach_intervals": len(approach),
        "stationary_directional_intervals": stationary,
        "hp_loss_observed": sum(hp_loss) if hp_loss else None,
        "hp_intervals": len(hp_loss),
        "target_hp_drop_observed": sum(target_hits) if target_hits else None,
    }


def ingest(db, path, route, *, journal=None, audit=None, blank=None):
    report = read(path)
    if (
        report.get("schema") != "oracle.overworld-edges.v1"
        or not isinstance(report.get("edges"), list)
        or not route.strip()
    ):
        raise ValueError("Expected a passive overworld edge report and a route identity")
    rom = digest(report["rom_sha256"])
    report_sha = sha(path)
    files = report.get("source_files")
    if files:
        source = hashlib.sha256(b"".join(bytes.fromhex(sha(p)) for p in files)).hexdigest()
        if source != digest(report.get("source_sha256")):
            raise ValueError("Source scene files changed")
    journal = journal or report.get("run_path")
    if audit and blank:
        source_dirs = {Path(p).resolve().parent for p in files or []}
        if journal:
            source_dirs.add(Path(journal).resolve().parent)
        if (
            Path(audit).resolve().parent != Path(blank).resolve().parent
            or Path(blank).resolve().parent not in source_dirs
        ):
            raise ValueError("Blank SRAM and input audit must belong to the recording directory")
    steps, exited, run_id = controller_steps(report, journal, audit, blank)
    hardware = report.get("coverage") == "hardware frame observer"
    if "runtime_inputs" in report:
        from campaign_controller_replay import require_fresh_inputs

        require_fresh_inputs(report["runtime_inputs"], rom)
    if (
        report.get("source_binding")
        == "sha256 of ordered binary sha256 digests of per-edge frame traces"
    ):
        joined = b"".join(bytes.fromhex(digest(e["source_sha256"])) for e in report["edges"])
        if hashlib.sha256(joined).hexdigest() != digest(report.get("source_sha256")):
            raise ValueError("Frame trace collection changed")
    recording = report.get("run_sha256") or report.get("source_sha256") or report_sha
    rows = []
    previous = None
    for edge in report["edges"]:
        a, b = count(edge["from_area"]), count(edge["to_area"])
        start, end = count(edge["start_frame"]), count(edge["end_frame"])
        if (previous and start < previous["end_frame"]) or end <= start or a == b or max(a, b) > 255:
            raise ValueError("Invalid or overlapping crossing")
        dense, settled = edge["consecutive_frames"], edge["settled"]
        if type(dense) is not bool or type(settled) is not bool:
            raise ValueError("Missing sampling or settlement status")
        n = count(edge["samples"])
        if n < 2 or n > end - start + 1 or dense != (n == end - start + 1):
            raise ValueError("Sample count disagrees with the frame interval")
        if edge.get("trace"):
            if sha(edge["trace"]) != digest(edge.get("source_sha256")):
                raise ValueError("Hardware frame trace changed")
            from overworld_edges import settled as frame_is_settled, summarize

            trace = read(edge["trace"])
            if not isinstance(trace, list) or len(trace) < 2 or not frame_is_settled(trace[0]):
                raise ValueError("Missing settled approach frame")
            computed = summarize(trace, b)
            for field in (
                "controller_inputs",
                "settled",
                "consecutive_frames",
                "lag_frames",
                "mosaic_frames",
                "mosaic_episodes",
            ):
                if computed[field] != edge.get(field):
                    raise ValueError(f"Reported {field} differs from hardware frame trace")
            if (
                len(trace) != n
                or trace[0]["frame"] != start
                or trace[-1]["frame"] != end
                or trace[0]["area"] != a
                or trace[-1]["area"] != b
                or any(x["frame"] >= y["frame"] for x, y in zip(trace, trace[1:]))
            ):
                raise ValueError("Hardware frame trace disagrees with crossing")
        metrics = {
            "settled": settled,
            "consecutive_frames": dense,
            "samples": n,
            "elapsed_observed_frames": end - start,
        }
        for key in ("lag_frames", "mosaic_episodes", "mosaic_frames"):
            value = edge.get(key)
            if value is not None and (not dense or count(value) > end - start):
                raise ValueError(f"Invalid {key} coverage")
            metrics[key] = value
        offset = frame_offset(report, edge, steps)
        inputs = edge.get("controller_inputs", [])
        strict = False
        if steps and offset is not None:
            low, high = start - offset, end - offset
            if low < steps[0][0] or high > steps[-1][1]:
                raise ValueError("Edge lies outside the bound controller timeline")
            metrics.update(summarize_approach(steps, low, high, a))
            if "sampled_visit_start" in metrics:
                metrics["sampled_visit_start"] += offset
            strict = exited is not None and low >= exited
            # Compare through-screen times only for the same inbound edge. A
            # menu, indoor detour or another sampled outdoor area splits visits.
            if (
                previous
                and previous["to_area"] == a
                and previous["settled"]
                and previous["consecutive_frames"]
                and previous.get("trace")
                and settled
                and dense
            ):
                arrival = previous["end_frame"] - offset
                between = [s for s in steps if s[0] < low and s[1] > arrival]
                if between and all(outdoor(s[3], a) and outdoor(s[4], a) for s in between):
                    metrics.update(
                        inbound_area=previous["from_area"],
                        sampled_inbound_settled_frame=previous["end_frame"],
                        sampled_through_screen_frames=high - arrival,
                    )
        face = direction(inputs)
        rank = bool(
            strict and hardware and dense and settled and face != "unknown" and edge.get("trace")
        )
        evidence = {
            "report": str(Path(path).resolve()),
            "report_sha256": report_sha,
            "source_sha256": edge.get("source_sha256", report.get("source_sha256")),
            "journal_sha256": report.get("run_sha256"),
            "runtime_identity": run_id,
            "fresh_house_exit_observed": strict,
            "captures": edge.get("captures", []),
        }
        rows.append(
            (
                rom,
                route,
                recording,
                a,
                b,
                face,
                start,
                end,
                report.get("frame_clock", "unknown"),
                int(rank),
                json.dumps(metrics, sort_keys=True),
                json.dumps(evidence, sort_keys=True),
            )
        )
        previous = edge
    with db:
        db.execute("BEGIN IMMEDIATE")
        for row in rows:
            existing = db.execute(
                "SELECT * FROM crossings WHERE rom=? AND route=? AND recording=? AND start=? AND end=?",
                (*row[:3], row[6], row[7]),
            ).fetchone()
            if existing:
                if tuple(existing)[:9] != row[:9] or existing["metrics"] != row[10]:
                    raise ValueError("Conflicting measurements for an existing crossing")
                if row[9] > existing["eligible"] or (
                    strict_origin(row[11]) and not strict_origin(existing["evidence"])
                ):
                    db.execute(
                        "UPDATE crossings SET eligible=?, evidence=? WHERE rom=? AND route=? AND recording=? AND start=? AND end=?",
                        (row[9], row[11], *row[:3], row[6], row[7]),
                    )
                continue
            db.execute("INSERT INTO crossings VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", row)
    return len(rows)


def records(db, route=None):
    groups = {}
    qualified_arrivals = set()
    for row in db.execute(
        "SELECT * FROM crossings WHERE (? IS NULL OR route=?) ORDER BY rom,route,origin,destination,direction,recording,start",
        (route, route),
    ):
        key = tuple(row[x] for x in ("rom", "route", "origin", "destination", "direction", "clock"))
        # Rolling journals get a new file digest after every appended step.
        # A bound native audit identifies the same physical controller run.
        row = dict(row)
        row["recording"] = json.loads(row["evidence"]).get("runtime_identity") or row["recording"]
        attempt = (row["recording"], row["start"], row["end"])
        bucket = groups.setdefault(key, {})
        prior = bucket.get(attempt)
        if prior and (prior["metrics"] != row["metrics"] or prior["eligible"] != row["eligible"]):
            raise ValueError("Contradictory snapshots of the same controller crossing")
        bucket[attempt] = row
        if row["eligible"]:
            qualified_arrivals.add((row["rom"], row["route"], row["recording"], row["end"]))
    results = []
    for key, attempts in groups.items():
        rows = list(attempts.values())
        times = [r["end"] - r["start"] for r in rows if r["eligible"]]
        visits = {}
        for row in rows:
            sample = json.loads(row["metrics"])
            inbound = (
                row["rom"],
                row["route"],
                row["recording"],
                sample.get("sampled_inbound_settled_frame"),
            )
            if row["eligible"] and inbound in qualified_arrivals:
                visits.setdefault(sample["inbound_area"], []).append(
                    sample["sampled_through_screen_frames"]
                )
        results.append(
            dict(
                zip(
                    (
                        "rom_sha256",
                        "route",
                        "from_area",
                        "to_area",
                        "input_direction",
                        "frame_clock",
                    ),
                    key,
                ),
                recordings=len({r["recording"] for r in rows}),
                observations=len(rows),
                ranked_crossings=len(times),
                best_crossing_frames=min(times, default=None),
                median_crossing_frames=median(times) if times else None,
                through_screen_records=[
                    {
                        "inbound_area": area,
                        "samples": len(frames),
                        "best_frames": min(frames),
                    }
                    for area, frames in sorted(visits.items())
                ],
                attempts=[
                    {
                        "recording": r["recording"],
                        "start_frame": r["start"],
                        "end_frame": r["end"],
                        "ranked": bool(r["eligible"]),
                        **json.loads(r["metrics"]),
                        "evidence": json.loads(r["evidence"]),
                    }
                    for r in rows
                ],
            )
        )
    return results


def strict_origin(evidence):
    return json.loads(evidence).get("fresh_house_exit_observed") is True


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--db", required=True, type=Path)
    commands = parser.add_subparsers(dest="action", required=True)
    add = commands.add_parser("import", help="Record a passive edge report")
    add.add_argument("report", type=Path)
    add.add_argument("--route", required=True, help="Stable itinerary or route variant name")
    add.add_argument("--run", type=Path, help="Bound controller journal, overrides recorded path")
    add.add_argument(
        "--input-audit",
        type=Path,
        help="Native runtime input events for cold-title journal",
    )
    add.add_argument(
        "--blank-sram",
        type=Path,
        help="Captured initial battery for cold-title journal",
    )
    commands.add_parser("records", help="Report attempts and comparable frame records").add_argument(
        "--route"
    )
    args = parser.parse_args()
    try:
        with open_history(args.db) as db:
            if args.action == "import":
                print(
                    json.dumps(
                        {
                            "observations": ingest(
                                db,
                                args.report,
                                args.route,
                                journal=args.run,
                                audit=args.input_audit,
                                blank=args.blank_sram,
                            )
                        }
                    )
                )
            else:
                print(json.dumps(records(db, args.route), indent=2))
    except (ValueError, OSError, KeyError, TypeError, sqlite3.Error) as exc:
        parser.exit(1, f"Traversal history: {exc}\n")


if __name__ == "__main__":
    main()
