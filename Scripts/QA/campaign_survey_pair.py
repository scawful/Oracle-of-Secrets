#!/usr/bin/env python3
"""Capture two exact-ROM fixtures in independently owned native processes."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

from campaign_play import read_source
from campaign_series import _command_exited, _drain_group
from campaign_survey import MAX_WALL_SECONDS, select_stops

SURVEY = Path(__file__).with_name("campaign_survey.py")
MIN_FREE_PERCENT = 25
CLEANUP_SECONDS = 2


def available_memory() -> int | None:
    try:
        result = subprocess.run(["/usr/bin/memory_pressure", "-Q"], capture_output=True,
                                text=True, check=True, timeout=1)
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"System-wide memory free percentage: (\d+)%", result.stdout)
    return int(match[1]) if match else None


def selected_seeds(manifest: Path, stops: tuple[str, ...], rom_hash: str) -> tuple[dict, str]:
    data = read_source(manifest, 1 << 20)
    manifest_sha256 = hashlib.sha256(data).hexdigest()
    index = json.loads(data)
    verification = index.get("verify", {})
    declared_hashes = [h for h in (index.get("rom_sha256"), verification.get("rom_sha256")) if h]
    if not declared_hashes:
        raise ValueError("Seed manifest does not name the ROM it was built for")
    if any(digest != rom_hash for digest in declared_hashes):
        raise ValueError("Seed manifest is bound to a different ROM")
    verified = {row["stop"]: row for row in verification.get("stops", [])}
    records = index["stops"]
    selected = {}
    for stop in stops:
        seed_id = "FORT" if stop == "FORTRESS" else stop
        checked = verified.get(seed_id, {})
        if verification and checked.get("ok") is not True:
            raise ValueError(f"Seed manifest did not verify {stop}")
        candidates = [row for row in records if row["stop"].upper() == seed_id]
        if len(candidates) != 1:
            raise ValueError(f"Seed manifest requires exactly one record for {stop}")
        row = candidates[0]
        name, digest = row["file"], row["sha256"]
        if name != f"stop_{seed_id.lower()}.srm" or not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError(f"Invalid seed manifest record for {stop}")
        source = manifest.parent / name
        if source.is_symlink() or not source.is_file():
            raise ValueError(f"Seed must be a local regular file for {stop}")
        data = read_source(source, 8192)
        if len(data) != 8192 or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Seed manifest hash differs for {stop}")
        selected[stop] = (source, digest, int(checked["room"], 16) if checked else None)
    return selected, manifest_sha256


def batch(args, stops, seeds, out, rom_hash, started, deadline, report) -> None:
    active = {}
    try:
        for stop in stops:
            budget = int(deadline - time.monotonic() - CLEANUP_SECONDS)
            if budget < 1:
                raise TimeoutError("No wall time remains for a stop")
            command = [sys.executable, str(SURVEY), "--fixture-diagnostic", "--rom", str(args.rom),
                       "--rom-sha256", rom_hash, "--stops", stop, "--out", str(out / stop),
                       "--timeout", str(budget)]
            if args.lakesnes:
                command.extend(("--lakesnes", str(args.lakesnes)))
            if args.resume_from:
                command.extend(("--resume-from", str(args.resume_from)))
            if stop in seeds:
                seed, digest, room = seeds[stop]
                command.extend(("--seed-sram", str(seed), "--seed-sha256", digest))
                if room is not None:
                    command.extend(("--verified-seed-room", hex(room)))
            with (out / (stop + ".log")).open("xb") as log:
                child = subprocess.Popen(command, start_new_session=True, stdin=subprocess.DEVNULL,
                                         stdout=log, stderr=subprocess.STDOUT)
            active[stop] = child
            report["workers"][stop] = {"pid": child.pid, "started_seconds": time.monotonic() - started}
        while active:
            if time.monotonic() >= deadline - CLEANUP_SECONDS:
                raise TimeoutError("Worker deadline expired")
            for stop, child in list(active.items()):
                if not _command_exited(child.pid):
                    continue
                del active[stop]
                code = _drain_group(child, deadline)
                worker = report["workers"][stop]
                worker.update(exit_code=code, finished_seconds=time.monotonic() - started)
                if code:
                    raise RuntimeError(f"{stop} worker exited {code}")
                receipt = out / stop / "coverage.json"
                coverage = json.loads(read_source(receipt, 1 << 20))
                if (coverage["status"] != "complete" or coverage["rom"]["sha256"] != rom_hash
                        or [row["stop"] for row in coverage["stops"]] != [stop]):
                    raise ValueError(f"Child receipt differs from requested fixture {stop}")
                worker.update(receipt=str(receipt.relative_to(out)), result=coverage["stops"][0]["status"],
                              runtime_sha256=coverage["runtime_sha256"])
            if active:
                time.sleep(0.05)
    finally:
        for stop, child in active.items():
            try:
                code = _drain_group(child, deadline)
                report["workers"][stop].update(exit_code=code, finished_seconds=time.monotonic() - started)
            except (OSError, subprocess.SubprocessError) as error:
                report["workers"][stop]["cleanup_error"] = str(error)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--stops", required=True, help="Exactly two distinct survey stops")
    parser.add_argument("--rom-sha256", help="Require an exact ROM hash")
    parser.add_argument("--lakesnes", type=Path)
    parser.add_argument("--timeout", type=int, default=45)
    parser.add_argument("--serial", action="store_true", help="Run the same private workers sequentially")
    seeds = parser.add_mutually_exclusive_group()
    seeds.add_argument("--seed-manifest", type=Path)
    seeds.add_argument("--resume-from", type=Path)
    parser.add_argument("--fixture-diagnostic", action="store_true",
                        help="Run paired fixture diagnostics. Use campaign_play.py for ordinary agent playtests.")
    args = parser.parse_args(argv)
    if not args.fixture_diagnostic:
        parser.error("Paired surveys use placed fixtures. Use campaign_play.py for fresh agent playtests.")
    if not 5 <= args.timeout <= MAX_WALL_SECONDS:
        parser.error(f"--timeout must be 5–{MAX_WALL_SECONDS} seconds")
    try:
        stops = select_stops(args.stops)
        if len(stops) != 2:
            raise ValueError("Choose exactly two distinct stops")
        args.rom = args.rom.resolve(strict=True)
        rom_hash = hashlib.sha256(read_source(args.rom, 16 << 20)).hexdigest()
        if args.rom_sha256 and rom_hash != args.rom_sha256.lower():
            raise ValueError("Survey ROM differs from --rom-sha256")
        if args.seed_manifest and not args.rom_sha256:
            raise ValueError("--seed-manifest requires an explicit --rom-sha256")
        seed_map, seed_manifest_sha256 = (
            selected_seeds(args.seed_manifest, stops, rom_hash) if args.seed_manifest else ({}, None)
        )
        out = args.out.resolve()
        out.mkdir(parents=True, exist_ok=False)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    free = available_memory()
    if args.serial:
        mode = "requested serial"
    elif free is None or free < MIN_FREE_PERCENT:
        mode = "memory unavailable or below threshold"
    else:
        mode = "parallel"
    started = time.monotonic()
    deadline = started + args.timeout
    report = {"schema": "oracle.campaign-survey-pair.v1", "eligible_for_campaign_proof": False, "rom_sha256": rom_hash,
              "mode": mode, "memory_free_percent": free, "minimum_free_percent": MIN_FREE_PERCENT,
              "timeout_seconds": args.timeout, "workers": {}, "status": "incomplete"}

    if args.seed_manifest:
        report["seed_manifest"] = {"path": str(args.seed_manifest.resolve()),
                                   "sha256": seed_manifest_sha256, "earned": False}

    def interrupted(_signum, _frame):
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGTERM, interrupted)
    try:
        for group in (stops,) if mode == "parallel" else ((stops[0],), (stops[1],)):
            batch(args, group, seed_map, out, rom_hash, started, deadline, report)
        if len({row["runtime_sha256"] for row in report["workers"].values()}) != 1:
            raise ValueError("Workers used different LakeSnes builds")
        report["status"] = "complete"
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError, KeyboardInterrupt) as error:
        report["error"] = str(error) or "interrupted"
    finally:
        signal.signal(signal.SIGTERM, previous)
        report["wall_seconds"] = time.monotonic() - started
        path = out / "pair.json"
        path.write_text(json.dumps(report, indent=2) + "\n")
    print(path)
    return 0 if report["status"] == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
