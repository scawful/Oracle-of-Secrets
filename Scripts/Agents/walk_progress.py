#!/usr/bin/env python3
"""Lightweight progress emitter for Oracle of Secrets walk drivers.

Every walker calls this helper once per room change, death, tripwire hit, or
~10s heartbeat. It appends one `oos.walk_progress.v1` JSON line to
`<run_dir>/progress.jsonl` and optionally notifies the owning native session via
`Scripts/Agents/native_session.py progress --step ...`.

Library usage:
    from walk_progress import WalkProgressReporter

    progress = WalkProgressReporter(
        run_dir,
        owner="t3-run-monitor",
        lane="lakesnes",
        rom_sha="c9007e50...",
        provenance="natural",
    )
    progress.maybe_report(
        room=0xBE, x=128, y=144, ee=0, module=0x07, hp=24, max_hp=40,
        step_label="enter $BE", last_frame_path=frame_png,
    )

CLI usage:
    python3 Scripts/Agents/walk_progress.py --run-dir DIR --step "enter $BE" \
        --room 0xBE --x 128 --y 144 --ee 0 --module 0x07 --hp 24 --max-hp 40 \
        --frame DIR/frame.png --provenance natural
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any

SCHEMA = "oos.walk_progress.v1"
PROVENANCE_VALUES = ("natural", "fixture", "warp", "unknown")
DEFAULT_INTERVAL_S = 10.0

AGENTS_DIR = Path(__file__).resolve().parent
NATIVE_SESSION_SCRIPT = AGENTS_DIR / "native_session.py"


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def parse_int_arg(raw: str | int | None) -> int | None:
    """Parse decimal, 0x-hex, or $-hex integer strings."""
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise ValueError(f"invalid integer: {raw!r}")
    if isinstance(raw, int):
        return raw
    text = str(raw).strip()
    if not text:
        return None
    if text.startswith("$"):
        return int(text[1:], 16)
    return int(text, 0)


def sha256_file(path: Path | str | None) -> str:
    """Return lowercase SHA-256 hex digest for a file, or empty string if unreadable."""
    if not path:
        return ""
    p = Path(path)
    if not p.is_file():
        return ""
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _fmt_hex(value: int | None, width: int = 2) -> str | None:
    if value is None:
        return None
    return f"0x{value:0{width}X}"


def format_step_summary(record: dict[str, Any]) -> str:
    """Build a concise <=200-char `--step` string for `native_session.py progress`."""
    parts: list[str] = []
    if record.get("room") is not None:
        parts.append(f"room=${int(record['room']):02X}")
    elif record.get("map") is not None:
        parts.append(f"map=${int(record['map']):02X}")
    if record.get("hp") is not None:
        if record.get("max_hp") is not None:
            parts.append(f"hp={record['hp']}/{record['max_hp']}")
        else:
            parts.append(f"hp={record['hp']}")
    if record.get("module") is not None:
        parts.append(f"mod=${int(record['module']):02X}")
    if record.get("ee") is not None:
        parts.append(f"ee={record['ee']}")
    if record.get("tripwire"):
        parts.append(f"TRIPWIRE:{record['tripwire']}")
    elif record.get("event") == "death":
        parts.append("DEATH")
    label = str(record.get("step_label") or "").strip()
    head = " ".join(parts)
    if head and label:
        text = f"{head} | {label}"
    else:
        text = label or head or "progress"
    if len(text) > 200:
        text = text[:197] + "..."
    return text


def notify_native_session_progress(
    step: str,
    *,
    recording: Path | str | None = None,
    native_session_script: Path = NATIVE_SESSION_SCRIPT,
    timeout: float = 5.0,
) -> bool:
    """Call `native_session.py progress --step` when running inside an owned native session.

    Returns True when the notification succeeded, False when skipped or failed.
    Never raises so progress reporting cannot disrupt a walk.
    """
    if not os.environ.get("OOS_NATIVE_SESSION_REGISTRY"):
        return False
    if not (os.environ.get("OOS_NATIVE_SESSION_RECORD_ID") or os.environ.get("OOS_NATIVE_SESSION_INSTANCE")):
        return False
    step_clean = str(step or "").strip()[:200]
    if not step_clean:
        return False
    cmd = [sys.executable, str(native_session_script), "progress", "--step", step_clean]
    if recording:
        cmd.extend(["--recording", str(recording)])
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def append_progress_line(run_dir: Path | str, record: dict[str, Any]) -> Path:
    """Atomically append one JSON line to `<run_dir>/progress.jsonl`."""
    target_dir = Path(run_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / "progress.jsonl"
    line = json.dumps(record, separators=(",", ":")) + "\n"
    with path.open("a", encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            fh.write(line)
            fh.flush()
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)
    return path


def build_progress_record(
    *,
    lane: str | None = None,
    owner: str | None = None,
    session_id: str | None = None,
    rom_sha: str | None = None,
    room: int | None = None,
    map_id: int | None = None,
    indoors: bool | None = None,
    x: int | None = None,
    y: int | None = None,
    ee: int | None = None,
    module: int | None = None,
    hp: int | None = None,
    max_hp: int | None = None,
    step_label: str = "",
    last_frame_path: Path | str | None = None,
    provenance: str = "unknown",
    event: str = "step",
    tripwire: str | None = None,
    ts: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Construct a validated `oos.walk_progress.v1` record dictionary."""
    prov = provenance if provenance in PROVENANCE_VALUES else "unknown"
    frame_str = str(Path(last_frame_path).resolve()) if last_frame_path else None
    rec: dict[str, Any] = {
        "schema": SCHEMA,
        "ts": ts or _now_iso(),
        "session_id": session_id or os.environ.get("OOS_NATIVE_SESSION_RECORD_ID") or os.environ.get("OOS_NATIVE_SESSION_INSTANCE") or None,
        "lane": lane or os.environ.get("OOS_NATIVE_SESSION_LANE") or "unknown",
        "owner": owner or os.environ.get("AGENT_NAME") or "unknown",
        "rom_sha": str(rom_sha or ""),
        "event": str(event or "step"),
        "room": room,
        "room_hex": _fmt_hex(room, 2),
        "map": map_id,
        "map_hex": _fmt_hex(map_id, 2),
        "indoors": indoors if indoors is not None else (True if room is not None and map_id is None else None),
        "x": x,
        "y": y,
        "ee": ee,
        "module": module,
        "hp": hp,
        "max_hp": max_hp,
        "step_label": str(step_label or ""),
        "tripwire": str(tripwire) if tripwire else None,
        "last_frame_path": frame_str,
        "provenance": prov,
    }
    if extra:
        rec["extra"] = dict(extra)
    return rec


def emit_progress(
    run_dir: Path | str | None = None,
    *,
    lane: str | None = None,
    owner: str | None = None,
    session_id: str | None = None,
    rom_sha: str | None = None,
    room: int | None = None,
    map_id: int | None = None,
    indoors: bool | None = None,
    x: int | None = None,
    y: int | None = None,
    ee: int | None = None,
    module: int | None = None,
    hp: int | None = None,
    max_hp: int | None = None,
    step_label: str = "",
    last_frame_path: Path | str | None = None,
    provenance: str = "unknown",
    event: str = "step",
    tripwire: str | None = None,
    ts: str | None = None,
    extra: dict[str, Any] | None = None,
    notify_native_session: bool = True,
    native_session_script: Path = NATIVE_SESSION_SCRIPT,
) -> dict[str, Any]:
    """Write one progress record to `<run_dir>/progress.jsonl` and notify native_session."""
    resolved_dir = run_dir or os.environ.get("OOS_NATIVE_SESSION_RUN_DIR")
    if not resolved_dir:
        raise ValueError("run_dir is required when OOS_NATIVE_SESSION_RUN_DIR is not set")
    rec = build_progress_record(
        lane=lane,
        owner=owner,
        session_id=session_id,
        rom_sha=rom_sha,
        room=room,
        map_id=map_id,
        indoors=indoors,
        x=x,
        y=y,
        ee=ee,
        module=module,
        hp=hp,
        max_hp=max_hp,
        step_label=step_label,
        last_frame_path=last_frame_path,
        provenance=provenance,
        event=event,
        tripwire=tripwire,
        ts=ts,
        extra=extra,
    )
    append_progress_line(resolved_dir, rec)
    if notify_native_session:
        notify_native_session_progress(
            format_step_summary(rec),
            native_session_script=native_session_script,
        )
    return rec


class WalkProgressReporter:
    """Stateful progress reporter that emits on room change, death, tripwire, or ~10s."""

    def __init__(
        self,
        run_dir: Path | str | None = None,
        *,
        owner: str | None = None,
        lane: str | None = None,
        rom_sha: str | None = None,
        rom_path: Path | str | None = None,
        session_id: str | None = None,
        provenance: str = "unknown",
        min_interval_s: float = DEFAULT_INTERVAL_S,
        notify_native_session: bool = True,
        native_session_script: Path = NATIVE_SESSION_SCRIPT,
        clock: Any = None,
    ) -> None:
        resolved_dir = run_dir or os.environ.get("OOS_NATIVE_SESSION_RUN_DIR")
        if not resolved_dir:
            raise ValueError("run_dir is required when OOS_NATIVE_SESSION_RUN_DIR is not set")
        self.run_dir = Path(resolved_dir)
        self.owner = owner or os.environ.get("AGENT_NAME") or "unknown"
        self.lane = lane or os.environ.get("OOS_NATIVE_SESSION_LANE") or "unknown"
        self.rom_sha = rom_sha if rom_sha is not None else sha256_file(rom_path)
        self.session_id = (
            session_id
            or os.environ.get("OOS_NATIVE_SESSION_RECORD_ID")
            or os.environ.get("OOS_NATIVE_SESSION_INSTANCE")
        )
        self.provenance = provenance if provenance in PROVENANCE_VALUES else "unknown"
        self.min_interval_s = max(0.0, float(min_interval_s))
        self.notify_native_session = notify_native_session
        self.native_session_script = native_session_script
        self._clock = clock or time.monotonic

        self._last_emit_mono: float | None = None
        self._last_location: tuple[int | None, int | None] | None = None
        self._last_hp: int | None = None
        self.emit_count: int = 0

    @property
    def progress_path(self) -> Path:
        return self.run_dir / "progress.jsonl"

    def report(
        self,
        *,
        room: int | None = None,
        map_id: int | None = None,
        indoors: bool | None = None,
        x: int | None = None,
        y: int | None = None,
        ee: int | None = None,
        module: int | None = None,
        hp: int | None = None,
        max_hp: int | None = None,
        step_label: str = "",
        last_frame_path: Path | str | None = None,
        provenance: str | None = None,
        event: str = "step",
        tripwire: str | None = None,
        ts: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Unconditionally append a progress record and notify native_session."""
        rec = emit_progress(
            self.run_dir,
            lane=self.lane,
            owner=self.owner,
            session_id=self.session_id,
            rom_sha=self.rom_sha,
            room=room,
            map_id=map_id,
            indoors=indoors,
            x=x,
            y=y,
            ee=ee,
            module=module,
            hp=hp,
            max_hp=max_hp,
            step_label=step_label,
            last_frame_path=last_frame_path,
            provenance=provenance or self.provenance,
            event=event,
            tripwire=tripwire,
            ts=ts,
            extra=extra,
            notify_native_session=self.notify_native_session,
            native_session_script=self.native_session_script,
        )
        self._last_emit_mono = float(self._clock())
        self._last_location = (room, map_id)
        self._last_hp = hp
        self.emit_count += 1
        return rec

    def maybe_report(
        self,
        *,
        room: int | None = None,
        map_id: int | None = None,
        indoors: bool | None = None,
        x: int | None = None,
        y: int | None = None,
        ee: int | None = None,
        module: int | None = None,
        hp: int | None = None,
        max_hp: int | None = None,
        step_label: str = "",
        last_frame_path: Path | str | None = None,
        provenance: str | None = None,
        event: str | None = None,
        tripwire: str | None = None,
        force: bool = False,
        ts: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Emit immediately on room/map change, death (hp==0), tripwire, or >= min_interval_s."""
        now_mono = float(self._clock())
        loc = (room, map_id)
        inferred_event = event

        should_emit = force or self._last_emit_mono is None
        if tripwire:
            should_emit = True
            inferred_event = inferred_event or "tripwire"
        elif hp == 0 and self._last_hp != 0:
            should_emit = True
            inferred_event = inferred_event or "death"
        elif self._last_location is not None and loc != self._last_location:
            should_emit = True
            inferred_event = inferred_event or "room_change"
        elif self._last_emit_mono is not None and (now_mono - self._last_emit_mono) >= self.min_interval_s:
            should_emit = True
            inferred_event = inferred_event or "heartbeat"

        if not should_emit:
            return None

        return self.report(
            room=room,
            map_id=map_id,
            indoors=indoors,
            x=x,
            y=y,
            ee=ee,
            module=module,
            hp=hp,
            max_hp=max_hp,
            step_label=step_label,
            last_frame_path=last_frame_path,
            provenance=provenance,
            event=inferred_event or "step",
            tripwire=tripwire,
            ts=ts,
            extra=extra,
        )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Append one oos.walk_progress.v1 line and update native_session progress.")
    ap.add_argument("--run-dir", type=Path, default=None, help="Run directory (defaults to OOS_NATIVE_SESSION_RUN_DIR)")
    ap.add_argument("--owner", default=None)
    ap.add_argument("--lane", default=None)
    ap.add_argument("--session-id", default=None)
    ap.add_argument("--rom-sha", default=None)
    ap.add_argument("--rom", type=Path, default=None, help="Compute SHA-256 from this ROM file if --rom-sha omitted")
    ap.add_argument("--room", default=None, help="Dungeon room id (decimal, 0xHH, or $HH)")
    ap.add_argument("--map", dest="map_id", default=None, help="Overworld area id (decimal, 0xHH, or $HH)")
    ap.add_argument("--x", default=None, help="Link X coordinate")
    ap.add_argument("--y", default=None, help="Link Y coordinate")
    ap.add_argument("--ee", default=None, help="$7E00EE layer byte")
    ap.add_argument("--module", default=None, help="$7E0010 game module")
    ap.add_argument("--hp", default=None, help="$7EF36D current HP (8 = 1 heart)")
    ap.add_argument("--max-hp", default=None, help="$7EF36C max HP")
    ap.add_argument("--step", dest="step_label", default="", help="Short step label")
    ap.add_argument("--frame", dest="last_frame_path", type=Path, default=None, help="Path to latest rendered frame PNG")
    ap.add_argument("--provenance", choices=PROVENANCE_VALUES, default="unknown")
    ap.add_argument("--event", default="step")
    ap.add_argument("--tripwire", default=None)
    ap.add_argument("--no-session-notify", action="store_true", help="Skip calling native_session.py progress")
    args = ap.parse_args(argv)

    rom_sha = args.rom_sha if args.rom_sha is not None else sha256_file(args.rom)
    rec = emit_progress(
        args.run_dir,
        lane=args.lane,
        owner=args.owner,
        session_id=args.session_id,
        rom_sha=rom_sha,
        room=parse_int_arg(args.room),
        map_id=parse_int_arg(args.map_id),
        x=parse_int_arg(args.x),
        y=parse_int_arg(args.y),
        ee=parse_int_arg(args.ee),
        module=parse_int_arg(args.module),
        hp=parse_int_arg(args.hp),
        max_hp=parse_int_arg(args.max_hp),
        step_label=args.step_label,
        last_frame_path=args.last_frame_path,
        provenance=args.provenance,
        event=args.event,
        tripwire=args.tripwire,
        notify_native_session=not args.no_session_notify,
    )
    print(json.dumps(rec))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
