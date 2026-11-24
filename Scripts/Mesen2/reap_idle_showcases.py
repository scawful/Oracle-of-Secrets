#!/usr/bin/env python3
"""Safely detect and optionally terminate idle showcase / review Mesen2-OOS windows.

Dry-run by default. Strictly preserves `oos-rc-play`, scawful's default non-isolated
session, and any active `native_session` / headless owner PIDs.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys

ALLOWED_TAGS = ("--source planning-board", "oos-review-play", "Mesen2-instances/", "showcase")


def parse_etime_seconds(raw: str) -> int:
    """Parse ps elapsed time [[dd-]hh:]mm:ss into seconds."""
    s = raw.strip()
    if not s:
        return 0
    days = 0
    if "-" in s:
        d_part, s = s.split("-", 1)
        days = int(d_part)
    parts = [int(p) for p in s.split(":")]
    if len(parts) == 2:
        hours, mins, secs = 0, parts[0], parts[1]
    elif len(parts) == 3:
        hours, mins, secs = parts
    else:
        return 0
    return ((days * 24 + hours) * 60 + mins) * 60 + secs


def active_lock_pids() -> set[int]:
    pids: set[int] = set()
    for base in (Path("/tmp/oos-mesen-headless.lock"), Path("/tmp/oos-heavy.lock")):
        for suffix in ("", ".1", ".2"):
            owner = Path(f"{base}{suffix}") / "owner"
            if owner.is_file():
                try:
                    data = json.loads(owner.read_text(encoding="utf-8"))
                    if isinstance(data.get("pid"), int):
                        pids.add(data["pid"])
                except (OSError, json.JSONDecodeError):
                    pass
    return pids


def is_reapable_showcase_proc(
    pid: int,
    etime_s: int,
    ucomm: str,
    command: str,
    *,
    min_age_seconds: int = 1800,
    protected_pids: set[int] | None = None,
) -> bool:
    if pid in (protected_pids or set()):
        return False
    if "mesen" not in ucomm.lower():
        return False
    cmd_l = command.lower()
    if "oos-rc-play" in cmd_l or "--headless" in cmd_l:
        return False
    if etime_s < min_age_seconds:
        return False
    return any(tag.lower() in cmd_l for tag in ALLOWED_TAGS)


def find_idle_showcases(min_age_minutes: int = 30) -> list[dict]:
    protected = active_lock_pids()
    min_s = max(1, min_age_minutes) * 60
    proc = subprocess.run(
        ["/bin/ps", "-eo", "pid=,etime=,pcpu=,ucomm=,command="],
        capture_output=True,
        text=True,
        check=True,
    )
    hits: list[dict] = []
    pat = re.compile(r"^\s*(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(.*)$")
    for line in proc.stdout.splitlines():
        m = pat.match(line)
        if not m:
            continue
        pid = int(m.group(1))
        etime_raw, pcpu, ucomm, cmd = m.group(2), m.group(3), m.group(4), m.group(5)
        etime_s = parse_etime_seconds(etime_raw)
        if is_reapable_showcase_proc(
            pid, etime_s, ucomm, cmd, min_age_seconds=min_s, protected_pids=protected
        ):
            hits.append({
                "pid": pid,
                "etime": etime_raw,
                "etime_seconds": etime_s,
                "pcpu": pcpu,
                "ucomm": ucomm,
                "command": cmd,
            })
    return hits


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--max-age-minutes", type=int, default=30)
    ap.add_argument("--apply", action="store_true", help="Send SIGTERM to matched idle showcases")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    hits = find_idle_showcases(min_age_minutes=args.max_age_minutes)
    stopped: list[int] = []
    if args.apply:
        for h in hits:
            try:
                os.kill(h["pid"], signal.SIGTERM)
                stopped.append(h["pid"])
            except ProcessLookupError:
                pass
    if args.json:
        print(json.dumps({"dry_run": not args.apply, "matches": hits, "stopped": stopped}, indent=2))
    else:
        mode = "APPLY" if args.apply else "DRY-RUN"
        print(f"[reap_idle_showcases:{mode}] matches={len(hits)} stopped={len(stopped)}")
        for h in hits:
            print(f"  pid={h['pid']} etime={h['etime']} cpu={h['pcpu']}% cmd={h['command'][:100]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
