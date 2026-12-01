#!/usr/bin/env python3
"""Live and historical run monitor for Oracle of Secrets native/LakeSnes walks.

Reads session records from AFS `scratchpad/native_sessions/` using an mtime-
indexed `os.scandir` scan (fast even with 7,000+ records) and joins each run
with `<run_dir>/progress.jsonl` (`oos.walk_progress.v1`).

Outputs:
  - Concise CLI text summary (default)
  - Structured JSON (`--json`, schema `oos.run_monitor.v1`)
  - Self-contained static HTML dashboard (`--html PATH`)
  - Optional standalone HTTP server (`--serve --port 55261`) or embeddable
    route helper (`handle_http_request`) for the planning board (`:55260`).
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import html
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import re
import socket as socketlib
import sys
import time
from typing import Any

SCHEMA = "oos.run_monitor.v1"
ACTIVE_STATES = ("waiting", "running")
DEFAULT_HOURS = 24.0
DEFAULT_NO_PROGRESS_WARN_S = 120.0
DEFAULT_DEATH_COUNT_WARN = 2
DEFAULT_QUEUE_WAIT_WARN_S = 600.0
MAX_EMBED_THUMB_BYTES = 512 * 1024
MAX_LOG_SCAN_BYTES = 128 * 1024

LOG_LINE_RE = re.compile(r"^(\S+)\s+\[([^\]]+)\]\s+(.*)$")


def default_sessions_dir() -> Path:
    return Path(
        os.environ.get("OOS_NATIVE_SESSIONS_DIR")
        or Path.home() / ".context/projects/oracle-of-secrets/scratchpad/native_sessions"
    ).expanduser()


def parse_iso_ts(raw: str | None) -> float | None:
    if not raw or not isinstance(raw, str):
        return None
    val = raw.strip()
    if not val:
        return None
    if val.endswith("Z"):
        val = val[:-1] + "+00:00"
    try:
        parsed = dt.datetime.fromisoformat(val)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.timestamp()


def _pid_alive(pid: Any) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _extract_acquired_ts_from_log(log_path: Path, session_id: str) -> float | None:
    """Find the lock-acquired or command-started timestamp for `session_id` in session.log."""
    if not log_path.is_file():
        return None
    try:
        size = log_path.stat().st_size
        with log_path.open("r", encoding="utf-8", errors="replace") as fh:
            if size > MAX_LOG_SCAN_BYTES:
                # Session logs shared across runs append at the end.
                fh.seek(max(0, size - MAX_LOG_SCAN_BYTES))
                fh.readline()
            for line in fh:
                if session_id not in line:
                    continue
                if "lock acquired" not in line and "command started:" not in line:
                    continue
                m = LOG_LINE_RE.match(line.strip())
                if m and m.group(2) == session_id:
                    ts = parse_iso_ts(m.group(1))
                    if ts is not None:
                        return ts
    except OSError:
        return None
    return None


def scan_session_files(
    sessions_dir: Path,
    *,
    now_ts: float,
    hours: float = DEFAULT_HOURS,
) -> tuple[list[tuple[Path, float]], int]:
    """Return `(matching_paths_with_mtime, total_json_files)` using fast mtime indexing."""
    if not sessions_dir.is_dir():
        return [], 0
    cutoff_ts = now_ts - max(0.0, float(hours)) * 3600.0
    total_json = 0
    recent: list[tuple[Path, float]] = []
    with os.scandir(sessions_dir) as it:
        for entry in it:
            name = entry.name
            if not name.endswith(".json"):
                continue
            total_json += 1
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if st.st_mtime >= cutoff_ts:
                recent.append((Path(entry.path), st.st_mtime))
    recent.sort(key=lambda item: item[1], reverse=True)
    return recent, total_json


def _format_location(room: Any, map_id: Any) -> str | None:
    if isinstance(room, int):
        return f"${room:02X}"
    if isinstance(map_id, int):
        return f"OW ${map_id:02X}"
    return None


def load_walk_progress(
    run_dir: Path | None,
    *,
    session_id: str | None = None,
    started_ts: float | None = None,
) -> list[dict[str, Any]]:
    """Read `oos.walk_progress.v1` lines from `<run_dir>/progress.jsonl`."""
    if not run_dir:
        return []
    progress_file = run_dir / "progress.jsonl"
    if not progress_file.is_file():
        return []
    rows: list[dict[str, Any]] = []
    try:
        with progress_file.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(obj, dict):
                    continue
                row_sid = obj.get("session_id")
                if session_id and row_sid and row_sid != session_id:
                    continue
                if not row_sid and started_ts is not None:
                    row_ts = parse_iso_ts(obj.get("ts"))
                    if row_ts is not None and row_ts < started_ts - 5.0:
                        continue
                rows.append(obj)
    except OSError:
        return []
    return rows


def summarize_progress(
    rows: list[dict[str, Any]],
    *,
    end_ts: float,
) -> dict[str, Any]:
    """Collapse progress.jsonl rows into current state, death count, and room timeline."""
    timeline: list[dict[str, Any]] = []
    deaths: list[dict[str, Any]] = []
    tripwires: list[dict[str, Any]] = []
    death_count = 0
    prev_hp: int | None = None
    last_frame_path: str | None = None
    last_tripwire: str | None = None
    last_row: dict[str, Any] | None = None
    last_ts: float | None = None

    for row in rows:
        last_row = row
        row_ts = parse_iso_ts(row.get("ts"))
        if row_ts is not None:
            last_ts = row_ts

        loc = _format_location(row.get("room"), row.get("map"))
        hp = row.get("hp") if isinstance(row.get("hp"), int) else None
        max_hp = row.get("max_hp") if isinstance(row.get("max_hp"), int) else None
        event = str(row.get("event") or "step")
        tw = row.get("tripwire")
        frame = row.get("last_frame_path")
        if isinstance(frame, str) and frame.strip():
            last_frame_path = frame.strip()

        is_death = False
        if hp == 0 and (prev_hp is None or prev_hp > 0 or event == "death"):
            is_death = True
        elif event == "death" and hp is None:
            is_death = True
        if is_death:
            death_count += 1
            deaths.append({
                "ts": row.get("ts"),
                "location": loc or "?",
                "step_label": row.get("step_label") or "",
            })
        if hp is not None:
            prev_hp = hp

        if tw:
            last_tripwire = str(tw)
            tripwires.append({
                "ts": row.get("ts"),
                "location": loc or "?",
                "tripwire": last_tripwire,
                "step_label": row.get("step_label") or "",
            })

        if loc is not None:
            if not timeline or timeline[-1]["location"] != loc:
                if timeline and row_ts is not None and timeline[-1]["_enter_ts"] is not None:
                    timeline[-1]["leave_ts"] = row.get("ts")
                    timeline[-1]["duration_s"] = round(max(0.0, row_ts - timeline[-1]["_enter_ts"]), 1)
                timeline.append({
                    "location": loc,
                    "enter_ts": row.get("ts"),
                    "leave_ts": None,
                    "duration_s": 0.0,
                    "min_hp": hp,
                    "end_hp": hp,
                    "max_hp": max_hp,
                    "deaths": 1 if is_death else 0,
                    "tripwires": [last_tripwire] if tw else [],
                    "step_label": row.get("step_label") or "",
                    "_enter_ts": row_ts,
                })
            else:
                seg = timeline[-1]
                if hp is not None:
                    seg["end_hp"] = hp
                    if seg["min_hp"] is None or hp < seg["min_hp"]:
                        seg["min_hp"] = hp
                if max_hp is not None:
                    seg["max_hp"] = max_hp
                if is_death:
                    seg["deaths"] += 1
                if tw and last_tripwire not in seg["tripwires"]:
                    seg["tripwires"].append(last_tripwire)
                if row.get("step_label"):
                    seg["step_label"] = row.get("step_label")

    if timeline:
        last_seg = timeline[-1]
        if last_seg["_enter_ts"] is not None:
            ref_end = max(end_ts, last_ts or end_ts)
            last_seg["duration_s"] = round(max(0.0, ref_end - last_seg["_enter_ts"]), 1)
    for seg in timeline:
        seg.pop("_enter_ts", None)

    return {
        "entries": len(rows),
        "last_ts": last_ts,
        "last_ts_iso": last_row.get("ts") if last_row else None,
        "current_room": _format_location(last_row.get("room"), last_row.get("map")) if last_row else None,
        "room": last_row.get("room") if last_row else None,
        "map": last_row.get("map") if last_row else None,
        "x": last_row.get("x") if last_row else None,
        "y": last_row.get("y") if last_row else None,
        "ee": last_row.get("ee") if last_row else None,
        "module": last_row.get("module") if last_row else None,
        "hp": last_row.get("hp") if last_row else None,
        "max_hp": last_row.get("max_hp") if last_row else None,
        "step_label": last_row.get("step_label") if last_row else None,
        "provenance": last_row.get("provenance") if last_row else None,
        "rom_sha": last_row.get("rom_sha") if last_row else None,
        "last_frame_path": last_frame_path,
        "last_tripwire": last_tripwire,
        "death_count": death_count,
        "deaths": deaths,
        "tripwires": tripwires,
        "timeline": timeline,
    }


def _fallback_frame_from_record(record: dict[str, Any]) -> str | None:
    bookmarks = record.get("bookmarks")
    if isinstance(bookmarks, list) and bookmarks:
        last_bm = bookmarks[-1]
        if isinstance(last_bm, dict):
            manifest = last_bm.get("manifest")
            if isinstance(manifest, str):
                png = Path(manifest).with_suffix(".png")
                if png.is_file():
                    return str(png)
    rec = record.get("recording")
    if isinstance(rec, dict) and isinstance(rec.get("path"), str):
        p = Path(rec["path"])
        if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and p.is_file():
            return str(p)
    return None


def evaluate_run_record(
    record: dict[str, Any],
    *,
    now_ts: float,
    local_host: str,
    pid_alive_fn: Any = _pid_alive,
    no_progress_warn_s: float = DEFAULT_NO_PROGRESS_WARN_S,
    death_count_warn: int = DEFAULT_DEATH_COUNT_WARN,
    queue_wait_warn_s: float = DEFAULT_QUEUE_WAIT_WARN_S,
) -> dict[str, Any]:
    """Enrich one native_session record with timing, progress.jsonl, and stall flags."""
    sid = str(record.get("id") or "")
    raw_state = str(record.get("state") or "unknown")
    host = record.get("host")
    pid = record.get("pid")
    shown_state = raw_state
    if raw_state in ACTIVE_STATES and host in (None, local_host) and not pid_alive_fn(pid):
        shown_state = "orphaned"

    started_ts = parse_iso_ts(record.get("started_at"))
    ended_ts = parse_iso_ts(record.get("ended_at"))
    updated_ts = parse_iso_ts(record.get("updated_at"))
    acquired_ts = parse_iso_ts(record.get("acquired_at")) or parse_iso_ts(record.get("running_at"))

    if acquired_ts is None and raw_state != "waiting":
        log_raw = record.get("log")
        if isinstance(log_raw, str) and log_raw:
            acquired_ts = _extract_acquired_ts_from_log(Path(log_raw), sid)

    # Compute queue_wait_s and run_time_s
    if shown_state == "waiting":
        queue_wait_s = max(0.0, now_ts - started_ts) if started_ts is not None else 0.0
        run_time_s = 0.0
        end_ref_ts = now_ts
    elif shown_state == "running":
        if started_ts is not None and acquired_ts is not None:
            queue_wait_s = max(0.0, acquired_ts - started_ts)
            run_time_s = max(0.0, now_ts - acquired_ts)
        elif started_ts is not None:
            queue_wait_s = 0.0
            run_time_s = max(0.0, now_ts - started_ts)
        else:
            queue_wait_s = 0.0
            run_time_s = 0.0
        end_ref_ts = now_ts
    else:
        end_ref_ts = ended_ts or updated_ts or started_ts or now_ts
        if started_ts is not None and acquired_ts is not None:
            queue_wait_s = max(0.0, acquired_ts - started_ts)
            run_time_s = max(0.0, end_ref_ts - acquired_ts)
        elif started_ts is not None:
            if raw_state == "waiting" or (raw_state == "interrupted" and record.get("exit_code") == 3):
                queue_wait_s = max(0.0, end_ref_ts - started_ts)
                run_time_s = 0.0
            else:
                queue_wait_s = 0.0
                run_time_s = max(0.0, end_ref_ts - started_ts)
        else:
            queue_wait_s = 0.0
            run_time_s = 0.0

    run_dir_raw = record.get("run_dir")
    run_dir = Path(run_dir_raw) if isinstance(run_dir_raw, str) and run_dir_raw else None
    progress_rows = load_walk_progress(run_dir, session_id=sid, started_ts=started_ts)
    prog = summarize_progress(progress_rows, end_ts=end_ref_ts)

    rec_prog = record.get("progress") if isinstance(record.get("progress"), dict) else {}
    rec_prog_ts = parse_iso_ts(rec_prog.get("at"))
    rec_step = rec_prog.get("step")

    last_progress_candidates = [t for t in (prog["last_ts"], rec_prog_ts) if t is not None]
    last_progress_ts = max(last_progress_candidates) if last_progress_candidates else (acquired_ts or started_ts)
    no_progress_s = max(0.0, now_ts - last_progress_ts) if (shown_state == "running" and last_progress_ts is not None) else 0.0

    last_frame = prog["last_frame_path"] or _fallback_frame_from_record(record)
    step_label = prog["step_label"] or (str(rec_step) if rec_step else None)

    stall_reasons: list[str] = []
    if shown_state == "running" and no_progress_s > no_progress_warn_s:
        stall_reasons.append(f"no_progress:{int(no_progress_s)}s>{int(no_progress_warn_s)}s")
    if shown_state in ACTIVE_STATES and prog["death_count"] >= death_count_warn:
        stall_reasons.append(f"deaths:{prog['death_count']}>={death_count_warn}")
    if shown_state == "waiting" and queue_wait_s > queue_wait_warn_s:
        stall_reasons.append(f"queue_wait:{int(queue_wait_s)}s>{int(queue_wait_warn_s)}s")

    return {
        "id": sid,
        "owner": str(record.get("owner") or "unknown"),
        "purpose": str(record.get("purpose") or ""),
        "lane": str(record.get("lane") or "mesen"),
        "host": str(host or ""),
        "pid": pid,
        "state": raw_state,
        "shown_state": shown_state,
        "active": shown_state in ACTIVE_STATES,
        "started_at": record.get("started_at"),
        "ended_at": record.get("ended_at"),
        "updated_at": record.get("updated_at"),
        "run_dir": str(run_dir) if run_dir else "",
        "exit_code": record.get("exit_code"),
        "queue_wait_s": round(queue_wait_s, 1),
        "run_time_s": round(run_time_s, 1),
        "no_progress_s": round(no_progress_s, 1),
        "current_room": prog["current_room"],
        "room": prog["room"],
        "map": prog["map"],
        "x": prog["x"],
        "y": prog["y"],
        "ee": prog["ee"],
        "module": prog["module"],
        "hp": prog["hp"],
        "max_hp": prog["max_hp"],
        "step_label": step_label,
        "provenance": prog["provenance"],
        "rom_sha": prog["rom_sha"],
        "last_frame_path": last_frame,
        "last_tripwire": prog["last_tripwire"],
        "death_count": prog["death_count"],
        "deaths": prog["deaths"],
        "tripwires": prog["tripwires"],
        "timeline": prog["timeline"],
        "progress_entries": prog["entries"],
        "stall_reasons": stall_reasons,
    }


def collect_monitor_data(
    *,
    sessions_dir: Path | None = None,
    hours: float = DEFAULT_HOURS,
    now: dt.datetime | None = None,
    pid_alive_fn: Any = _pid_alive,
    no_progress_warn_s: float = DEFAULT_NO_PROGRESS_WARN_S,
    death_count_warn: int = DEFAULT_DEATH_COUNT_WARN,
    queue_wait_warn_s: float = DEFAULT_QUEUE_WAIT_WARN_S,
) -> dict[str, Any]:
    """Scan native_sessions by mtime and assemble active runs, timelines, and 24h lane totals."""
    t0 = time.monotonic()
    now_dt = now or dt.datetime.now(dt.timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=dt.timezone.utc)
    now_ts = now_dt.timestamp()
    sdir = (sessions_dir or default_sessions_dir()).expanduser()
    local_host = socketlib.gethostname()

    candidates, total_files = scan_session_files(sdir, now_ts=now_ts, hours=hours)
    runs: list[dict[str, Any]] = []
    for path, _mtime in candidates:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(raw, dict):
            continue
        runs.append(
            evaluate_run_record(
                raw,
                now_ts=now_ts,
                local_host=local_host,
                pid_alive_fn=pid_alive_fn,
                no_progress_warn_s=no_progress_warn_s,
                death_count_warn=death_count_warn,
                queue_wait_warn_s=queue_wait_warn_s,
            )
        )

    runs.sort(key=lambda r: (0 if r["active"] else 1, r.get("started_at") or ""), reverse=False)
    active_runs = [r for r in runs if r["active"]]
    active_runs.sort(key=lambda r: (0 if r["shown_state"] == "running" else 1, r.get("started_at") or ""))
    recent_runs = [r for r in runs if not r["active"]]
    recent_runs.sort(key=lambda r: r.get("started_at") or "", reverse=True)

    # Aggregate 24h lane totals
    lane_totals: dict[str, dict[str, Any]] = {}
    for r in runs:
        lane = r["lane"]
        bucket = lane_totals.setdefault(
            lane,
            {
                "lane": lane,
                "runs_total": 0,
                "runs_active": 0,
                "runs_done": 0,
                "runs_failed": 0,
                "runs_orphaned": 0,
                "total_queue_wait_s": 0.0,
                "total_run_time_s": 0.0,
                "max_queue_wait_s": 0.0,
            },
        )
        bucket["runs_total"] += 1
        st = r["shown_state"]
        if st in ACTIVE_STATES:
            bucket["runs_active"] += 1
        elif st == "done":
            bucket["runs_done"] += 1
        elif st == "orphaned":
            bucket["runs_orphaned"] += 1
        else:
            bucket["runs_failed"] += 1
        qw = float(r["queue_wait_s"])
        rt = float(r["run_time_s"])
        bucket["total_queue_wait_s"] += qw
        bucket["total_run_time_s"] += rt
        if qw > bucket["max_queue_wait_s"]:
            bucket["max_queue_wait_s"] = qw

    for bucket in lane_totals.values():
        n = max(1, bucket["runs_total"])
        qw = bucket["total_queue_wait_s"]
        rt = bucket["total_run_time_s"]
        bucket["total_queue_wait_s"] = round(qw, 1)
        bucket["total_run_time_s"] = round(rt, 1)
        bucket["max_queue_wait_s"] = round(bucket["max_queue_wait_s"], 1)
        bucket["avg_queue_wait_s"] = round(qw / n, 1)
        bucket["avg_run_time_s"] = round(rt / n, 1)
        denom = qw + rt
        bucket["queue_share_pct"] = round((qw / denom) * 100.0, 1) if denom > 0 else 0.0

    stalled_runs = [r for r in active_runs if r["stall_reasons"]]
    scan_ms = round((time.monotonic() - t0) * 1000.0, 1)

    return {
        "schema": SCHEMA,
        "generated_at": now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sessions_dir": str(sdir),
        "hours": hours,
        "total_session_files": total_files,
        "parsed_session_files": len(candidates),
        "scan_ms": scan_ms,
        "active_count": len(active_runs),
        "stalled_count": len(stalled_runs),
        "active_runs": active_runs,
        "recent_runs": recent_runs[:50],
        "lane_totals": dict(sorted(lane_totals.items())),
        "thresholds": {
            "no_progress_warn_s": no_progress_warn_s,
            "death_count_warn": death_count_warn,
            "queue_wait_warn_s": queue_wait_warn_s,
        },
    }


def _fmt_dur(seconds: float | None) -> str:
    if seconds is None:
        return "-"
    sec = max(0, int(round(float(seconds))))
    if sec < 60:
        return f"{sec}s"
    mins, rem = divmod(sec, 60)
    if mins < 60:
        return f"{mins}m{rem:02d}s"
    hrs, mins = divmod(mins, 60)
    return f"{hrs}h{mins:02d}m"


def _fmt_hp(hp: int | None, max_hp: int | None) -> str:
    if hp is None:
        return "-"
    hearts = hp / 8.0
    if max_hp is not None and max_hp > 0:
        max_hearts = max_hp / 8.0
        return f"{hp}/{max_hp} ({hearts:g}/{max_hearts:g}❤)"
    return f"{hp} ({hearts:g}❤)"


def render_text(data: dict[str, Any]) -> str:
    lines = [
        f"[RunMonitor] generated_at={data['generated_at']} window={data['hours']:g}h "
        f"active={data['active_count']} stalled={data['stalled_count']} "
        f"scanned={data['parsed_session_files']}/{data['total_session_files']} ({data['scan_ms']}ms)"
    ]
    lines.append("  24h Lane Totals:")
    if not data["lane_totals"]:
        lines.append("    (no sessions in window)")
    for lane, st in data["lane_totals"].items():
        lines.append(
            f"    {lane:10} runs={st['runs_total']:3d} (active={st['runs_active']} done={st['runs_done']} fail={st['runs_failed']}) "
            f"queue={_fmt_dur(st['total_queue_wait_s'])} (avg {_fmt_dur(st['avg_queue_wait_s'])}, max {_fmt_dur(st['max_queue_wait_s'])}) "
            f"run={_fmt_dur(st['total_run_time_s'])} queue_share={st['queue_share_pct']}%"
        )
    lines.append(f"  Active Runs ({data['active_count']}):")
    if not data["active_runs"]:
        lines.append("    (none)")
    for r in data["active_runs"]:
        stalls = f" WARN[{','.join(r['stall_reasons'])}]" if r["stall_reasons"] else ""
        tw = f" tripwire={r['last_tripwire']}" if r["last_tripwire"] else ""
        lines.append(
            f"    [{r['shown_state']:7}] {r['owner']} ({r['lane']}) "
            f"q={_fmt_dur(r['queue_wait_s'])} run={_fmt_dur(r['run_time_s'])} "
            f"room={r['current_room'] or '-'} hp={_fmt_hp(r['hp'], r['max_hp'])} "
            f"deaths={r['death_count']}{tw}{stalls}"
        )
        if r["timeline"]:
            path_str = " -> ".join(
                f"{seg['location']}({_fmt_dur(seg['duration_s'])}" + (f",☠{seg['deaths']}" if seg["deaths"] else "") + ")"
                for seg in r["timeline"][-10:]
            )
            lines.append(f"      path: {path_str}")
    prog_recent = [r for r in data["recent_runs"] if r["progress_entries"] > 0][:5]
    if prog_recent:
        lines.append(f"  Recent Walks with Progress ({len(prog_recent)}):")
        for r in prog_recent:
            path_str = " -> ".join(
                f"{seg['location']}({_fmt_dur(seg['duration_s'])}" + (f",☠{seg['deaths']}" if seg["deaths"] else "") + ")"
                for seg in r["timeline"][-10:]
            )
            lines.append(
                f"    [{r['shown_state']:7}] {r['owner']} ({r['lane']}) "
                f"room={r['current_room'] or '-'} hp={_fmt_hp(r['hp'], r['max_hp'])} "
                f"deaths={r['death_count']} frame={'yes' if r['last_frame_path'] else 'no'}"
            )
            if path_str:
                lines.append(f"      path: {path_str}")
    return "\n".join(lines)


def _thumb_src(frame_path: str | None, *, embed: bool) -> str | None:
    if not frame_path:
        return None
    p = Path(frame_path)
    if not p.is_file():
        return None
    if embed:
        try:
            raw = p.read_bytes()
            if len(raw) <= MAX_EMBED_THUMB_BYTES:
                b64 = base64.b64encode(raw).decode("ascii")
                mime = "image/jpeg" if p.suffix.lower() in (".jpg", ".jpeg") else "image/png"
                return f"data:{mime};base64,{b64}"
        except OSError:
            pass
    return p.resolve().as_uri()


def _render_timeline_html(run: dict[str, Any]) -> str:
    tl = run.get("timeline") or []
    if not tl:
        return '<span class="muted">No room timeline recorded</span>'
    chips: list[str] = []
    for seg in tl:
        loc = html.escape(str(seg.get("location") or "?"))
        dur = html.escape(_fmt_dur(seg.get("duration_s")))
        deaths = int(seg.get("deaths") or 0)
        tws = seg.get("tripwires") or []
        cls = "chip"
        extra = ""
        if tws:
            cls += " chip-tw"
            extra += f' <span class="badge-tw">⚡{html.escape(str(tws[-1]))}</span>'
        if deaths:
            cls += " chip-death"
            extra += f' <span class="badge-death">☠{deaths}</span>'
        title = html.escape(str(seg.get("step_label") or ""))
        chips.append(
            f'<span class="{cls}" title="{title}"><strong>{loc}</strong> '
            f'<span class="muted">{dur}</span>{extra}</span>'
        )
    return '<div class="timeline">' + '<span class="arrow">→</span>'.join(chips) + "</div>"


def _render_run_row(run: dict[str, Any], *, embed_thumbnails: bool) -> str:
    owner = html.escape(run["owner"])
    purpose = html.escape(run["purpose"][:90])
    lane = html.escape(run["lane"])
    state = html.escape(run["shown_state"])
    room = html.escape(run["current_room"] or "-")
    hp_text = html.escape(_fmt_hp(run["hp"], run["max_hp"]))
    hp_pct = 0
    if isinstance(run["hp"], int) and isinstance(run["max_hp"], int) and run["max_hp"] > 0:
        hp_pct = max(0, min(100, int(round((run["hp"] / run["max_hp"]) * 100))))
    hp_bar = ""
    if run["hp"] is not None:
        bar_cls = "hp-low" if run["hp"] == 0 or hp_pct <= 25 else ("hp-mid" if hp_pct <= 50 else "hp-ok")
        hp_bar = f'<div class="hp-wrap"><div class="hp-fill {bar_cls}" style="width:{hp_pct}%"></div></div>'

    thumb_src = _thumb_src(run.get("last_frame_path"), embed=embed_thumbnails)
    if thumb_src:
        frame_cell = f'<img class="thumb" src="{thumb_src}" alt="frame" title="{html.escape(str(run.get("last_frame_path") or ""))}">'
    else:
        frame_cell = '<span class="muted">—</span>'

    tw = html.escape(run["last_tripwire"]) if run["last_tripwire"] else '<span class="muted">—</span>'
    stalls_html = ""
    if run["stall_reasons"]:
        stalls_html = " ".join(
            f'<span class="badge-warn">{html.escape(reason)}</span>' for reason in run["stall_reasons"]
        )
    step = html.escape(run["step_label"] or "")
    lane_cls = "lane-lakesnes" if run["lane"] == "lakesnes" else ("lane-mesen" if run["lane"] == "mesen" else "lane-other")
    state_cls = f"state-{state}"

    return (
        f'<tr class="run-row">'
        f'<td><div class="owner">{owner}</div><div class="purpose muted">{purpose}</div>{stalls_html}</td>'
        f'<td><span class="badge {lane_cls}">{lane}</span><div class="state {state_cls}">{state}</div></td>'
        f'<td class="mono">{html.escape(_fmt_dur(run["queue_wait_s"]))}</td>'
        f'<td class="mono">{html.escape(_fmt_dur(run["run_time_s"]))}</td>'
        f'<td><div class="room">{room}</div><div class="step muted">{step}</div></td>'
        f'<td><div class="mono">{hp_text}</div>{hp_bar}<div class="muted">deaths: {run["death_count"]}</div></td>'
        f'<td>{frame_cell}</td>'
        f'<td>{tw}</td>'
        f'</tr>'
        f'<tr class="tl-row"><td colspan="8">{_render_timeline_html(run)}</td></tr>'
    )


def render_html(
    data: dict[str, Any],
    *,
    embed_thumbnails: bool = True,
    auto_refresh_s: int = 10,
) -> str:
    """Render a self-contained dark-theme HTML dashboard for the run monitor."""
    refresh_meta = f'<meta http-equiv="refresh" content="{int(auto_refresh_s)}">' if auto_refresh_s > 0 else ""

    lane_cards: list[str] = []
    for lane, st in data["lane_totals"].items():
        q_pct = float(st["queue_share_pct"])
        r_pct = max(0.0, 100.0 - q_pct)
        lane_cls = "lane-lakesnes" if lane == "lakesnes" else ("lane-mesen" if lane == "mesen" else "lane-other")
        lane_cards.append(
            f'<div class="card">'
            f'<div class="card-head"><span class="badge {lane_cls}">{html.escape(lane)}</span>'
            f'<span class="muted">{st["runs_total"]} runs ({st["runs_active"]} active, {st["runs_done"]} done, {st["runs_failed"]} fail)</span></div>'
            f'<div class="metric-row">'
            f'<div><div class="label">Queue Wait</div><div class="val">{html.escape(_fmt_dur(st["total_queue_wait_s"]))}</div>'
            f'<div class="muted">avg {html.escape(_fmt_dur(st["avg_queue_wait_s"]))} · max {html.escape(_fmt_dur(st["max_queue_wait_s"]))}</div></div>'
            f'<div><div class="label">Run Time</div><div class="val">{html.escape(_fmt_dur(st["total_run_time_s"]))}</div>'
            f'<div class="muted">avg {html.escape(_fmt_dur(st["avg_run_time_s"]))} · queue {q_pct:.1f}%</div></div>'
            f'</div>'
            f'<div class="split-bar" title="Queue {q_pct:.1f}% vs Run {r_pct:.1f}%">'
            f'<div class="split-q" style="width:{q_pct:.1f}%"></div>'
            f'<div class="split-r" style="width:{r_pct:.1f}%"></div>'
            f'</div></div>'
        )
    if not lane_cards:
        lane_cards.append('<div class="card muted">No sessions recorded in the last window.</div>')

    active_rows = "".join(_render_run_row(r, embed_thumbnails=embed_thumbnails) for r in data["active_runs"])
    if not active_rows:
        active_rows = '<tr><td colspan="8" class="muted empty">No active runs right now.</td></tr>'

    recent_with_prog = [r for r in data["recent_runs"] if r["progress_entries"] > 0 or r["last_frame_path"]]
    recent_list = recent_with_prog[:15] if recent_with_prog else data["recent_runs"][:10]
    recent_rows = "".join(_render_run_row(r, embed_thumbnails=embed_thumbnails) for r in recent_list)
    if not recent_rows:
        recent_rows = '<tr><td colspan="8" class="muted empty">No recent runs in window.</td></tr>'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{refresh_meta}
<title>Oracle of Secrets — Run Monitor</title>
<style>
  :root {{
    --bg: #0f1218; --panel: #171c26; --border: #262e3d; --text: #e6ecf5;
    --muted: #8b96ab; --green: #3fb950; --amber: #d29922; --red: #f85149; --blue: #58a6ff; --purple: #bc8cff;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 20px; background: var(--bg); color: var(--text); font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; font-size: 14px; }}
  header {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 12px; margin-bottom: 18px; border-bottom: 1px solid var(--border); padding-bottom: 12px; }}
  h1 {{ margin: 0; font-size: 20px; }}
  h2 {{ margin: 22px 0 10px; font-size: 15px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); }}
  .meta {{ color: var(--muted); font-size: 12px; font-family: ui-monospace, SFMono-Regular, monospace; }}
  .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; }}
  .card {{ background: var(--panel); border: 1px solid var(--border); border-radius: 8px; padding: 12px 14px; }}
  .card-head {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }}
  .metric-row {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-bottom: 10px; }}
  .label {{ font-size: 11px; text-transform: uppercase; color: var(--muted); }}
  .val {{ font-size: 18px; font-weight: 600; font-family: ui-monospace, SFMono-Regular, monospace; }}
  .split-bar {{ display: flex; height: 8px; border-radius: 4px; overflow: hidden; background: #222938; }}
  .split-q {{ background: var(--amber); }}
  .split-r {{ background: var(--green); }}
  table {{ width: 100%; border-collapse: collapse; background: var(--panel); border: 1px solid var(--border); border-radius: 8px; overflow: hidden; }}
  th {{ text-align: left; font-size: 11px; text-transform: uppercase; color: var(--muted); padding: 10px 10px; border-bottom: 1px solid var(--border); background: #131822; }}
  td {{ padding: 10px 10px; vertical-align: top; border-bottom: 1px solid var(--border); }}
  tr.tl-row td {{ padding-top: 4px; padding-bottom: 10px; background: #131720; }}
  .owner {{ font-weight: 600; }}
  .purpose {{ font-size: 12px; margin-top: 2px; }}
  .room {{ font-weight: 600; font-family: ui-monospace, SFMono-Regular, monospace; font-size: 15px; }}
  .step {{ font-size: 12px; margin-top: 2px; }}
  .mono {{ font-family: ui-monospace, SFMono-Regular, monospace; }}
  .muted {{ color: var(--muted); }}
  .empty {{ text-align: center; padding: 18px; }}
  .badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; }}
  .lane-lakesnes {{ background: rgba(63,185,80,0.18); color: var(--green); border: 1px solid rgba(63,185,80,0.4); }}
  .lane-mesen {{ background: rgba(88,166,255,0.18); color: var(--blue); border: 1px solid rgba(88,166,255,0.4); }}
  .lane-other {{ background: rgba(188,140,255,0.18); color: var(--purple); border: 1px solid rgba(188,140,255,0.4); }}
  .state {{ font-size: 11px; margin-top: 4px; font-family: ui-monospace, SFMono-Regular, monospace; }}
  .state-running {{ color: var(--green); }}
  .state-waiting {{ color: var(--amber); }}
  .state-failed, .state-orphaned, .state-interrupted {{ color: var(--red); }}
  .badge-warn {{ display: inline-block; margin-top: 4px; margin-right: 4px; padding: 2px 6px; border-radius: 4px; font-size: 11px; background: rgba(248,81,73,0.18); color: var(--red); border: 1px solid rgba(248,81,73,0.45); }}
  .hp-wrap {{ width: 110px; height: 6px; background: #262e3d; border-radius: 3px; overflow: hidden; margin: 4px 0; }}
  .hp-fill {{ height: 100%; }}
  .hp-ok {{ background: var(--green); }}
  .hp-mid {{ background: var(--amber); }}
  .hp-low {{ background: var(--red); }}
  .thumb {{ width: 128px; height: 112px; image-rendering: pixelated; border-radius: 4px; border: 1px solid var(--border); background: #000; display: block; }}
  .timeline {{ display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }}
  .chip {{ display: inline-flex; align-items: center; gap: 5px; padding: 3px 8px; border-radius: 6px; background: #1d2433; border: 1px solid var(--border); font-size: 12px; }}
  .chip-death {{ border-color: rgba(248,81,73,0.6); }}
  .chip-tw {{ border-color: rgba(210,153,34,0.7); }}
  .badge-death {{ color: var(--red); font-weight: 600; }}
  .badge-tw {{ color: var(--amber); font-weight: 600; }}
  .arrow {{ color: var(--muted); }}
</style>
</head>
<body>
<header>
  <h1>Oracle of Secrets — Run Monitor</h1>
  <div class="meta">
    generated {html.escape(data["generated_at"])} · window {data["hours"]:g}h ·
    active {data["active_count"]} · stalled {data["stalled_count"]} ·
    indexed {data["parsed_session_files"]}/{data["total_session_files"]} files in {data["scan_ms"]}ms
  </div>
</header>

<h2>Last {data["hours"]:g}h Totals (Queue Wait vs Run Time)</h2>
<div class="cards">{"".join(lane_cards)}</div>

<h2>Active Runs ({data["active_count"]})</h2>
<table>
  <thead>
    <tr>
      <th>Owner / Purpose</th><th>Lane / State</th><th>Queue Wait</th><th>Run Time</th>
      <th>Current Room</th><th>HP</th><th>Last Frame</th><th>Last Tripwire</th>
    </tr>
  </thead>
  <tbody>{active_rows}</tbody>
</table>

<h2>Recent Walks &amp; Timelines</h2>
<table>
  <thead>
    <tr>
      <th>Owner / Purpose</th><th>Lane / State</th><th>Queue Wait</th><th>Run Time</th>
      <th>Last Room</th><th>HP</th><th>Last Frame</th><th>Last Tripwire</th>
    </tr>
  </thead>
  <tbody>{recent_rows}</tbody>
</table>
</body>
</html>
"""


def handle_http_request(
    path: str,
    *,
    sessions_dir: Path | None = None,
    hours: float = DEFAULT_HOURS,
    auto_refresh_s: int = 10,
) -> tuple[int, str, bytes] | None:
    """Clean route helper for serving the run monitor next to the planning board (:55260).

    Returns `(status_code, content_type, body_bytes)` for `/run-monitor` and
    `/api/run-monitor`, or `None` for unrelated routes.
    """
    route = path.split("?", 1)[0].rstrip("/") or "/"
    if route in ("/api/run-monitor", "/api/run_monitor"):
        payload = collect_monitor_data(sessions_dir=sessions_dir, hours=hours)
        return (200, "application/json; charset=utf-8", json.dumps(payload, indent=2).encode("utf-8"))
    if route in ("/run-monitor", "/run_monitor", "/"):
        payload = collect_monitor_data(sessions_dir=sessions_dir, hours=hours)
        page = render_html(payload, embed_thumbnails=True, auto_refresh_s=auto_refresh_s)
        return (200, "text/html; charset=utf-8", page.encode("utf-8"))
    return None


def serve_http(
    host: str,
    port: int,
    *,
    sessions_dir: Path | None = None,
    hours: float = DEFAULT_HOURS,
    auto_refresh_s: int = 10,
) -> None:
    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            res = handle_http_request(
                self.path,
                sessions_dir=sessions_dir,
                hours=hours,
                auto_refresh_s=auto_refresh_s,
            )
            if res is None:
                self.send_response(404)
                self.end_headers()
                return
            status, ctype, body = res
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt: str, *args: Any) -> None:  # noqa: D401
            return

    server = HTTPServer((host, port), _Handler)
    print(f"RunMonitor serving on http://{host}:{port}/run-monitor", file=sys.stderr, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Monitor active and recent Oracle of Secrets native/LakeSnes runs.")
    ap.add_argument("--sessions-dir", type=Path, default=None, help="Override native_sessions directory")
    ap.add_argument("--hours", type=float, default=DEFAULT_HOURS, help="Lookback window in hours (default 24)")
    ap.add_argument("--json", action="store_true", help="Emit JSON snapshot")
    ap.add_argument("--html", type=Path, default=None, help="Write static HTML dashboard to PATH")
    ap.add_argument("--no-embed-thumbnails", action="store_true", help="Link frame paths via file:// instead of base64")
    ap.add_argument("--refresh", type=int, default=10, help="HTML meta refresh interval in seconds (0 disables)")
    ap.add_argument("--serve", action="store_true", help="Run standalone HTTP server")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=55261)
    args = ap.parse_args(argv)

    if args.serve:
        serve_http(
            args.host,
            args.port,
            sessions_dir=args.sessions_dir,
            hours=args.hours,
            auto_refresh_s=args.refresh,
        )
        return 0

    data = collect_monitor_data(sessions_dir=args.sessions_dir, hours=args.hours)
    if args.html:
        args.html.parent.mkdir(parents=True, exist_ok=True)
        args.html.write_text(
            render_html(
                data,
                embed_thumbnails=not args.no_embed_thumbnails,
                auto_refresh_s=args.refresh,
            ),
            encoding="utf-8",
        )
        print(f"wrote {args.html}", file=sys.stderr)
    if args.json:
        print(json.dumps(data, indent=2))
    elif not args.html:
        print(render_text(data))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
