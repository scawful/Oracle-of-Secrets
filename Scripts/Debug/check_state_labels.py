#!/usr/bin/env python3
"""Check savestate labels against the RAM inside each state.

For every entry in Data/debug/save_state_library.json whose .mss file exists locally:
  1. RAM must be self-consistent (oos_locations.check_ram: world flag vs area,
     saved world, Link's screen vs area, in-game module).
  2. The entry's location (metadata.location or meta.location) must equal the
     canonical label from Data/location_registry.json, for example
     "Eon Abyss $40 Temporal Gate".
  3. The entry's label must name the world the RAM is in.
  4. A room number in the label or tags ("Room 0x88", "room-88") must match $A0.

Deprecated and legacy entries are reported with --all but never fail the check.
Missing .mss files (Roms/ is not in git) are skipped.

    python3 Scripts/Debug/check_state_labels.py            # exit 1 on drift
    python3 Scripts/Debug/check_state_labels.py --all      # also list inactive entries
    python3 Scripts/Debug/check_state_labels.py --fix-locations   # write canonical location
    python3 Scripts/Debug/check_state_labels.py some.mss   # label arbitrary states
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oos_locations as loc  # noqa: E402

REPO = loc.REPO
MANIFEST = REPO / "Data" / "debug" / "save_state_library.json"
INACTIVE = {"deprecated", "legacy"}
ROOM_RE = re.compile(r"\broom[ _-]?(?:0x|\$)?([0-9A-Fa-f]{2,3})\b", re.IGNORECASE)


def state_file(entry: dict, manifest: dict) -> Path | None:
    if entry.get("state_path"):
        return REPO / entry["state_path"]
    if entry.get("path"):
        root = manifest.get("library_root") or "Roms/SaveStates/library"
        return REPO / root / entry["path"]
    return None


def entry_label(entry: dict) -> str:
    return entry.get("label") or (entry.get("meta") or {}).get("label") or ""


def entry_location_holder(entry: dict) -> dict:
    if "metadata" in entry and isinstance(entry["metadata"], dict):
        return entry["metadata"]
    return entry.setdefault("meta", {})


def check_entry(entry: dict, ram: dict) -> list[str]:
    problems = [f"RAM: {p}" for p in loc.check_ram(ram)]
    canonical = loc.ram_label(ram)
    if canonical is None:
        return problems
    location = entry_location_holder(entry).get("location")
    if location != canonical:
        problems.append(f"location {location!r} != {canonical!r}")
    label = entry_label(entry)
    if ram["indoors"]:
        world = loc.world_label(loc.world_key_for_flag(ram["worldflag"]))
    else:
        try:
            world = loc.world_label(loc.world_key_for_area(ram["area"]))
        except ValueError:
            world = None
    if world and world.lower() not in label.lower():
        problems.append(f"label {label!r} does not name the world {world!r}")
    texts = [label] + [t for t in entry.get("tags", []) if isinstance(t, str)]
    for text in texts:
        for match in ROOM_RE.finditer(text):
            claimed = int(match.group(1), 16)
            if not ram["indoors"]:
                problems.append(f"{text!r} names room ${claimed:03X} but the state is outdoors")
            elif claimed != ram["room"]:
                problems.append(f"{text!r} names room ${claimed:03X} but $A0 = ${ram['room']:03X}")
    return problems


def run_manifest(args) -> int:
    raw = MANIFEST.read_text()
    manifest = json.loads(raw)
    failures = 0
    changed = False
    for entry in manifest["entries"]:
        status = entry.get("status", "draft")
        inactive = status in INACTIVE
        path = state_file(entry, manifest)
        if path is None or not path.exists():
            if args.verbose:
                print(f"SKIP  {entry['id']}: state file not present")
            continue
        ram = loc.read_mss(path)
        if args.fix_locations and not inactive and not loc.check_ram(ram):
            canonical = loc.ram_label(ram)
            holder = entry_location_holder(entry)
            if canonical and holder.get("location") != canonical:
                holder["location"] = canonical
                changed = True
        problems = check_entry(entry, ram)
        if not problems:
            if args.verbose or args.all:
                print(f"OK    {entry['id']}: {loc.ram_label(ram)}")
            continue
        if inactive and not args.all:
            continue
        tag = f"({status})" if inactive else "DRIFT"
        print(f"{tag:<5} {entry['id']}: {loc.ram_label(ram) or 'not in game'}")
        for prob in problems:
            print(f"        {prob}")
        if not inactive:
            failures += 1
    if changed:
        MANIFEST.write_text(json.dumps(manifest, indent=2, ensure_ascii=False)
                            + ("\n" if raw.endswith("\n") else ""))
        print(f"wrote canonical locations to {MANIFEST.relative_to(REPO)}")
    print(f"{failures} active entr{'y' if failures == 1 else 'ies'} with drift")
    return 1 if failures else 0


def run_files(paths: list[str]) -> int:
    rc = 0
    for p in paths:
        ram = loc.read_mss(p)
        problems = loc.check_ram(ram)
        print(f"{p}: {loc.ram_label(ram) or 'not in game'}")
        for prob in problems:
            print(f"  RAM: {prob}")
        rc |= bool(problems)
    return rc


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("states", nargs="*", help=".mss files to label instead of the manifest")
    ap.add_argument("--all", action="store_true", help="also report deprecated and legacy entries")
    ap.add_argument("--fix-locations", action="store_true",
                    help="set location to the canonical label for active entries whose RAM is consistent")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    if args.states:
        return run_files(args.states)
    return run_manifest(args)


if __name__ == "__main__":
    sys.exit(main())
