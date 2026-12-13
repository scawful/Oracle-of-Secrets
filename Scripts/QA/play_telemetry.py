#!/usr/bin/env python3
"""Human play telemetry summarizer and Mesen2-OOS socket attach helper.

Reads append-only JSONL logs produced by ``Scripts/Lua/play_telemetry.lua``
(schema ``oos-play-telemetry-v1``) and computes per-session and aggregate
summaries:
  - time spent per room / overworld area (total, active non-paused, paused)
  - deaths and fairy revives per room / area
  - backtrack counts (revisits after leaving for another location, plus
    immediate A -> B -> A ping-pong reversals)
  - damage taken (eighth-hearts, full hearts, hit count), pause count, save events
  - ROM SHA provenance across sessions

Also provides ``attach`` to load ``Scripts/Lua/play_telemetry.lua`` over a
Mesen2-OOS Unix socket via ``LOADSCRIPT`` with the ``mesen_socket_bridge``
prefix (keeping the GUI window visible and enabling Lua file I/O without
modifying Mesen2 ``settings.json``).

Read-only against ROMs and repository data.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
from typing import Any, Callable, Iterable

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCRIPT_PATH = REPO_ROOT / "Scripts" / "Lua" / "play_telemetry.lua"
DEFAULT_REGISTRY_PATH = REPO_ROOT / "Data" / "location_registry.json"

EVENT_SCHEMA = "oos-play-telemetry-v1"
SUMMARY_SCHEMA = "oos-play-telemetry-summary-v1"
TELEMETRY_SCRIPT_NAME = "mesen_socket_bridge_play_telemetry"
DEFAULT_FPS = 60.0
DEFAULT_HEARTBEAT_FRAMES = 1800
LOG_PREFIX = "PLAY_TELEMETRY:"

_HEX_KEY_RE = re.compile(r"^(room|area):(?:0x|\$)?([0-9A-Fa-f]+)$")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_compact() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def sanitize_token(raw: str, fallback: str = "session") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", str(raw or "")).strip("_")
    return cleaned or fallback


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_hex_id(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, int):
        return raw if raw >= 0 else None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        if text.startswith("$"):
            try:
                return int(text[1:], 16)
            except ValueError:
                return None
        if text.lower().startswith("0x"):
            try:
                return int(text, 16)
            except ValueError:
                return None
        if re.fullmatch(r"[0-9A-Fa-f]+", text) and any(c in "abcdefABCDEF" for c in text):
            try:
                return int(text, 16)
            except ValueError:
                return None
        try:
            val = int(text, 10)
            return val if val >= 0 else None
        except ValueError:
            return None
    return None


def normalize_location_key(event: dict[str, Any]) -> tuple[str, str, int | None, str]:
    """Return ``(location_key, kind, location_id, location_hex)`` for an event."""
    raw_key = event.get("location_key")
    if isinstance(raw_key, str) and raw_key.strip():
        text = raw_key.strip()
        match = _HEX_KEY_RE.match(text)
        if match:
            kind = match.group(1)
            loc_id = int(match.group(2), 16)
            loc_hex = f"0x{loc_id:04X}" if kind == "room" else f"0x{loc_id:02X}"
            return f"{kind}:{loc_hex}", kind, loc_id, loc_hex
        kind = str(event.get("kind") or "unknown")
        return text, kind, None, ""

    kind_hint = str(event.get("kind") or "").lower()
    indoors = event.get("indoors")
    if kind_hint == "room" or (kind_hint == "" and indoors is True):
        rid = parse_hex_id(event.get("room_id"))
        if rid is None:
            rid = parse_hex_id(event.get("room"))
        if rid is not None:
            loc_hex = f"0x{rid:04X}"
            return f"room:{loc_hex}", "room", rid, loc_hex

    if kind_hint == "area" or (kind_hint == "" and indoors is False):
        aid = parse_hex_id(event.get("area_id"))
        if aid is None:
            aid = parse_hex_id(event.get("area"))
        if aid is not None:
            loc_hex = f"0x{aid:02X}"
            return f"area:{loc_hex}", "area", aid, loc_hex

    rid = parse_hex_id(event.get("room_id"))
    if rid is not None and indoors:
        loc_hex = f"0x{rid:04X}"
        return f"room:{loc_hex}", "room", rid, loc_hex
    aid = parse_hex_id(event.get("area_id"))
    if aid is not None:
        loc_hex = f"0x{aid:02X}"
        return f"area:{loc_hex}", "area", aid, loc_hex

    return "unknown", "unknown", None, ""


def load_location_names(registry_path: Path | None = DEFAULT_REGISTRY_PATH) -> dict[str, str]:
    """Load canonical room/area labels from ``Data/location_registry.json`` (read-only)."""
    if registry_path is None:
        return {}
    path = Path(registry_path)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}

    names: dict[str, str] = {}

    # 1. Dungeons (highest specificity for room names)
    dungeons = data.get("dungeons")
    if isinstance(dungeons, dict):
        for dkey, dval in dungeons.items():
            if not isinstance(dval, dict):
                continue
            dname = str(dval.get("name") or dkey)
            rooms = dval.get("rooms")
            if isinstance(rooms, dict):
                for rkey, rinfo in rooms.items():
                    rid = parse_hex_id(rkey)
                    if rid is None:
                        continue
                    rname = rinfo.get("name") if isinstance(rinfo, dict) else None
                    label = f"{dname}: {rname}" if rname else dname
                    names[f"room:0x{rid:04X}"] = label

    # 2. Other interior groups (shrines, fortress, caves, houses, shops, fairy fountains, special)
    for group in ("shrines", "fortress", "caves", "houses", "shops", "fairy_fountains", "special"):
        section = data.get(group)
        if not isinstance(section, dict):
            continue
        for skey, sval in section.items():
            if not isinstance(sval, dict):
                continue
            label = str(sval.get("name") or skey)
            for field_name in ("room", "entrance_room"):
                rid = parse_hex_id(sval.get(field_name))
                if rid is not None:
                    names.setdefault(f"room:0x{rid:04X}", label)
            rooms = sval.get("rooms")
            if isinstance(rooms, list):
                for raw_r in rooms:
                    rid = parse_hex_id(raw_r)
                    if rid is not None:
                        names.setdefault(f"room:0x{rid:04X}", label)
            elif isinstance(rooms, dict):
                for raw_r, rinfo in rooms.items():
                    rid = parse_hex_id(raw_r)
                    if rid is None:
                        continue
                    rname = rinfo.get("name") if isinstance(rinfo, dict) else None
                    names.setdefault(f"room:0x{rid:04X}", f"{label}: {rname}" if rname else label)

    # 3. Overworld areas (Kalyxo 0x00..0x3F, Eon Abyss 0x40..0x7F, Lyra Sea 0x80..0xBF)
    ow = data.get("overworld_areas")
    if isinstance(ow, dict):
        lw = ow.get("light_world")
        if isinstance(lw, dict):
            for raw_a, aname in lw.items():
                aid = parse_hex_id(raw_a)
                if aid is not None and isinstance(aname, str) and aname.strip():
                    names[f"area:0x{aid:02X}"] = f"Kalyxo: {aname.strip()}"
        dw = ow.get("dark_world")
        if isinstance(dw, dict):
            for raw_a, aname in dw.items():
                aid = parse_hex_id(raw_a)
                if aid is not None and isinstance(aname, str) and aname.strip():
                    full_id = aid if aid >= 0x40 else (aid + 0x40)
                    names[f"area:0x{full_id:02X}"] = f"Eon Abyss: {aname.strip()}"

    worlds = data.get("worlds")
    if isinstance(worlds, dict):
        lyra = worlds.get("lyra_sea")
        if isinstance(lyra, dict):
            coastal_label = str(lyra.get("coastal_label") or "East Kalyxo")
            coastal_maps = lyra.get("coastal_maps")
            if isinstance(coastal_maps, list):
                for raw_a in coastal_maps:
                    aid = parse_hex_id(raw_a)
                    if aid is not None:
                        names.setdefault(f"area:0x{aid:02X}", coastal_label)
            lyra_areas = lyra.get("areas")
            if isinstance(lyra_areas, dict):
                for raw_a, aname in lyra_areas.items():
                    aid = parse_hex_id(raw_a)
                    if aid is not None and isinstance(aname, str) and aname.strip():
                        names[f"area:0x{aid:02X}"] = f"Lyra Sea: {aname.strip()}"

    return names


def discover_jsonl_files(paths: Iterable[Path | str]) -> list[Path]:
    """Expand file and directory paths into a deterministic deduplicated list of JSONL files."""
    found: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        p = Path(raw).expanduser()
        if not p.exists():
            raise FileNotFoundError(f"Telemetry path not found: {p}")
        candidates = sorted(p.rglob("*.jsonl")) if p.is_dir() else [p]
        for cand in candidates:
            resolved = cand.resolve()
            if resolved not in seen and resolved.is_file():
                seen.add(resolved)
                found.append(resolved)
    return found


def load_jsonl_events(path: Path) -> tuple[list[dict[str, Any]], int]:
    """Read telemetry events from a JSONL file (or Mesen log with ``PLAY_TELEMETRY:`` lines)."""
    events: list[dict[str, Any]] = []
    parse_errors = 0
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line:
                continue
            if LOG_PREFIX in line and not line.startswith("{"):
                idx = line.find(LOG_PREFIX)
                line = line[idx + len(LOG_PREFIX) :].strip()
            try:
                obj = json.loads(line)
            except ValueError:
                parse_errors += 1
                continue
            if not isinstance(obj, dict) or not isinstance(obj.get("event"), str):
                parse_errors += 1
                continue
            events.append(obj)
    return events, parse_errors


def _int_or_none(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return None


@dataclass
class _LocationStats:
    location_key: str
    kind: str = "unknown"
    location_id: int | None = None
    location_hex: str = ""
    visits: int = 0
    completed_visits: int = 0
    unclosed_visits: int = 0
    backtracks: int = 0
    ping_pongs: int = 0
    total_frames: int = 0
    active_frames: int = 0
    pause_frames: int = 0
    max_visit_frames: int = 0
    deaths: int = 0
    fairy_revives: int = 0
    damage_taken: int = 0
    damage_hits: int = 0
    pause_count: int = 0
    saves: int = 0
    sessions: set[str] = field(default_factory=set)

    def to_dict(self, *, fps: float, names: dict[str, str], include_session_count: bool = False) -> dict[str, Any]:
        avg_frames = round(self.total_frames / self.visits, 2) if self.visits > 0 else 0.0
        out: dict[str, Any] = {
            "location_key": self.location_key,
            "kind": self.kind,
            "id": self.location_id,
            "hex": self.location_hex,
            "name": names.get(self.location_key, ""),
            "visits": self.visits,
            "completed_visits": self.completed_visits,
            "unclosed_visits": self.unclosed_visits,
            "backtracks": self.backtracks,
            "ping_pongs": self.ping_pongs,
            "total_frames": self.total_frames,
            "total_seconds": round(self.total_frames / fps, 2),
            "active_frames": self.active_frames,
            "active_seconds": round(self.active_frames / fps, 2),
            "pause_frames": self.pause_frames,
            "pause_seconds": round(self.pause_frames / fps, 2),
            "avg_visit_frames": avg_frames,
            "avg_visit_seconds": round(avg_frames / fps, 2),
            "max_visit_frames": self.max_visit_frames,
            "max_visit_seconds": round(self.max_visit_frames / fps, 2),
            "deaths": self.deaths,
            "fairy_revives": self.fairy_revives,
            "damage_taken": self.damage_taken,
            "damage_hearts": round(self.damage_taken / 8.0, 3),
            "damage_hits": self.damage_hits,
            "pause_count": self.pause_count,
            "saves": self.saves,
        }
        if include_session_count:
            out["sessions"] = len(self.sessions)
        return out


def summarize_session(
    session_id: str,
    events: list[dict[str, Any]],
    *,
    fps: float = DEFAULT_FPS,
    names: dict[str, str] | None = None,
    min_frames: int = 0,
    source_files: list[str] | None = None,
) -> dict[str, Any]:
    """Summarize one session's ordered telemetry events."""
    if fps <= 0:
        raise ValueError(f"fps must be positive, got {fps}")
    name_map = names or {}

    locations: dict[str, _LocationStats] = {}
    rom_shas: list[str] = []
    rom_sha256s: list[str] = []
    rom_sha1s: list[str] = []
    seen_shas: set[str] = set()
    seen_sha256s: set[str] = set()
    seen_sha1s: set[str] = set()

    instance = ""
    rom_name = ""
    rom_path = ""
    source_tag = ""
    started_at = ""
    ended_at = ""
    closed = False
    first_frame: int | None = None
    last_frame: int | None = None
    reported_total_frames: int | None = None

    # Backtrack tracking (per-session)
    seen_locations: set[str] = set()
    collapsed_seq: list[str] = []

    open_visit: dict[str, Any] | None = None
    open_pause: dict[str, Any] | None = None

    def get_loc(ev: dict[str, Any], *, fallback_key: str | None = None) -> _LocationStats:
        loc_key, kind, loc_id, loc_hex = normalize_location_key(ev)
        if loc_key == "unknown" and fallback_key:
            loc_key = fallback_key
            existing = locations.get(loc_key)
            if existing is not None:
                return existing
        stats = locations.get(loc_key)
        if stats is None:
            stats = _LocationStats(
                location_key=loc_key,
                kind=kind,
                location_id=loc_id,
                location_hex=loc_hex,
            )
            stats.sessions.add(session_id)
            locations[loc_key] = stats
        else:
            if stats.kind == "unknown" and kind != "unknown":
                stats.kind = kind
            if stats.location_id is None and loc_id is not None:
                stats.location_id = loc_id
            if not stats.location_hex and loc_hex:
                stats.location_hex = loc_hex
        return stats

    def record_visit_entry(loc_stats: _LocationStats) -> None:
        loc_key = loc_stats.location_key
        loc_stats.visits += 1
        if collapsed_seq and collapsed_seq[-1] == loc_key:
            # Consecutive re-entry into the same location (e.g., death/retry respawn)
            return
        if loc_key in seen_locations:
            loc_stats.backtracks += 1
            if len(collapsed_seq) >= 2 and collapsed_seq[-2] == loc_key:
                loc_stats.ping_pongs += 1
        seen_locations.add(loc_key)
        collapsed_seq.append(loc_key)

    def close_open_pause(at_frame: int) -> None:
        nonlocal open_pause
        if open_pause is None:
            return
        dur = max(0, at_frame - open_pause["enter_frame"])
        if open_visit is not None and open_visit["location_key"] == open_pause["location_key"]:
            open_visit["closed_pause_frames"] += dur
        else:
            loc_stats = locations.get(open_pause["location_key"])
            if loc_stats is not None:
                loc_stats.pause_frames += dur
        open_pause = None

    def close_open_visit_unclosed(at_frame: int) -> None:
        nonlocal open_visit
        if open_visit is None:
            return
        end_frame = max(at_frame, open_visit["last_frame"], open_visit["enter_frame"])
        if open_pause is not None and open_pause["location_key"] == open_visit["location_key"]:
            close_open_pause(end_frame)
        dur = max(0, end_frame - open_visit["enter_frame"])
        pause_f = min(
            dur,
            max(open_visit["closed_pause_frames"], open_visit["heartbeat_pause_frames"]),
        )
        active_f = max(0, dur - pause_f)
        loc_stats = locations[open_visit["location_key"]]
        loc_stats.total_frames += dur
        loc_stats.pause_frames += pause_f
        loc_stats.active_frames += active_f
        loc_stats.unclosed_visits += 1
        if dur > loc_stats.max_visit_frames:
            loc_stats.max_visit_frames = dur
        open_visit = None

    for ev in events:
        etype = ev.get("event")
        frame = _int_or_none(ev.get("frame"))
        if frame is not None:
            if first_frame is None or frame < first_frame:
                first_frame = frame
            if last_frame is None or frame > last_frame:
                last_frame = frame
            if open_visit is not None and frame > open_visit["last_frame"]:
                open_visit["last_frame"] = frame

        wall_ts = ev.get("wall_ts")
        if isinstance(wall_ts, str) and wall_ts:
            if not started_at:
                started_at = wall_ts
            ended_at = wall_ts

        if not instance and isinstance(ev.get("instance"), str) and ev["instance"]:
            instance = ev["instance"]

        for field_name, bucket, seen in (
            ("rom_sha", rom_shas, seen_shas),
            ("rom_sha256", rom_sha256s, seen_sha256s),
            ("rom_sha1", rom_sha1s, seen_sha1s),
        ):
            val = ev.get(field_name)
            if isinstance(val, str) and val.strip():
                norm = val.strip().lower()
                if norm not in seen:
                    seen.add(norm)
                    bucket.append(norm)

        if etype == "session_start":
            if isinstance(ev.get("rom_name"), str) and ev["rom_name"]:
                rom_name = ev["rom_name"]
            if isinstance(ev.get("rom_path"), str) and ev["rom_path"]:
                rom_path = ev["rom_path"]
            if isinstance(ev.get("source"), str) and ev["source"]:
                source_tag = ev["source"]

        elif etype == "location_enter":
            enter_f = _int_or_none(ev.get("enter_frame"))
            if enter_f is None:
                enter_f = frame if frame is not None else 0
            if open_visit is not None:
                close_open_visit_unclosed(enter_f)
            loc_stats = get_loc(ev)
            record_visit_entry(loc_stats)
            open_visit = {
                "location_key": loc_stats.location_key,
                "enter_frame": enter_f,
                "last_frame": enter_f,
                "closed_pause_frames": 0,
                "heartbeat_pause_frames": 0,
            }

        elif etype == "location_leave":
            loc_stats = get_loc(ev, fallback_key=open_visit["location_key"] if open_visit else None)
            leave_f = _int_or_none(ev.get("leave_frame"))
            if leave_f is None:
                leave_f = frame if frame is not None else 0
            if open_visit is not None and open_visit["location_key"] != loc_stats.location_key:
                close_open_visit_unclosed(leave_f)
            if open_pause is not None and open_pause["location_key"] == loc_stats.location_key:
                close_open_pause(leave_f)

            dur = _int_or_none(ev.get("duration_frames"))
            if dur is None or dur < 0:
                enter_f = _int_or_none(ev.get("enter_frame"))
                if enter_f is None and open_visit is not None:
                    enter_f = open_visit["enter_frame"]
                dur = max(0, leave_f - enter_f) if enter_f is not None else 0

            tracked_pause = (
                max(open_visit["closed_pause_frames"], open_visit["heartbeat_pause_frames"])
                if open_visit is not None
                else 0
            )
            reported_pause = _int_or_none(ev.get("pause_frames")) or 0
            visit_pause = min(dur, max(tracked_pause, max(0, reported_pause)))
            active_f = max(0, dur - visit_pause)

            if open_visit is None:
                # Orphan location_leave without a preceding location_enter
                record_visit_entry(loc_stats)
            loc_stats.total_frames += dur
            loc_stats.pause_frames += visit_pause
            loc_stats.active_frames += active_f
            loc_stats.completed_visits += 1
            if dur > loc_stats.max_visit_frames:
                loc_stats.max_visit_frames = dur
            open_visit = None

        elif etype == "heartbeat":
            if open_visit is not None:
                hb_key, _, _, _ = normalize_location_key(ev)
                if hb_key in ("unknown", open_visit["location_key"]):
                    if frame is not None and frame > open_visit["last_frame"]:
                        open_visit["last_frame"] = frame
                    v_pause = _int_or_none(ev.get("visit_pause_frames"))
                    if v_pause is not None and v_pause > open_visit["heartbeat_pause_frames"]:
                        open_visit["heartbeat_pause_frames"] = v_pause

        elif etype == "pause_start":
            loc_stats = get_loc(ev, fallback_key=open_visit["location_key"] if open_visit else None)
            loc_stats.pause_count += 1
            p_enter = _int_or_none(ev.get("enter_frame"))
            if p_enter is None:
                p_enter = frame if frame is not None else 0
            if open_pause is not None:
                close_open_pause(p_enter)
            open_pause = {
                "location_key": loc_stats.location_key,
                "enter_frame": p_enter,
            }

        elif etype == "pause_end":
            loc_stats = get_loc(
                ev,
                fallback_key=(
                    open_pause["location_key"]
                    if open_pause
                    else (open_visit["location_key"] if open_visit else None)
                ),
            )
            dur = _int_or_none(ev.get("duration_frames"))
            if dur is None or dur < 0:
                leave_f = _int_or_none(ev.get("leave_frame"))
                if leave_f is None:
                    leave_f = frame if frame is not None else 0
                enter_f = _int_or_none(ev.get("enter_frame"))
                if enter_f is None and open_pause is not None:
                    enter_f = open_pause["enter_frame"]
                dur = max(0, leave_f - enter_f) if enter_f is not None else 0
            if open_visit is not None and open_visit["location_key"] == loc_stats.location_key:
                open_visit["closed_pause_frames"] += dur
            else:
                loc_stats.pause_frames += dur
            open_pause = None

        elif etype == "damage":
            loc_stats = get_loc(ev, fallback_key=open_visit["location_key"] if open_visit else None)
            amount = _int_or_none(ev.get("amount"))
            if amount is None:
                before = _int_or_none(ev.get("hp_before"))
                after = _int_or_none(ev.get("hp_after"))
                if before is not None and after is not None and before > after:
                    amount = before - after
                else:
                    amount = 0
            if amount > 0:
                loc_stats.damage_taken += amount
                loc_stats.damage_hits += 1

        elif etype == "death":
            loc_stats = get_loc(ev, fallback_key=open_visit["location_key"] if open_visit else None)
            loc_stats.deaths += 1

        elif etype == "fairy_revive":
            loc_stats = get_loc(ev, fallback_key=open_visit["location_key"] if open_visit else None)
            loc_stats.fairy_revives += 1

        elif etype == "save":
            loc_stats = get_loc(ev, fallback_key=open_visit["location_key"] if open_visit else None)
            loc_stats.saves += 1

        elif etype == "session_end":
            closed = True
            tf = _int_or_none(ev.get("total_frames"))
            if tf is not None and tf >= 0:
                reported_total_frames = tf
                if last_frame is None or tf > last_frame:
                    last_frame = tf

    # Flush any unclosed pause / visit if the emulator exited before scriptEnded
    tail_frame = last_frame if last_frame is not None else 0
    if open_visit is not None:
        close_open_visit_unclosed(tail_frame)
    elif open_pause is not None:
        close_open_pause(tail_frame)

    loc_rows = [
        st.to_dict(fps=fps, names=name_map)
        for st in locations.values()
        if st.total_frames >= min_frames or st.deaths > 0 or st.backtracks > 0 or st.saves > 0
    ]
    loc_rows.sort(key=lambda r: (-r["total_frames"], -r["deaths"], r["location_key"]))

    all_stats = list(locations.values())
    total_loc_frames = sum(s.total_frames for s in all_stats)
    total_active_frames = sum(s.active_frames for s in all_stats)
    total_pause_frames = sum(s.pause_frames for s in all_stats)
    total_visits = sum(s.visits for s in all_stats)
    total_backtracks = sum(s.backtracks for s in all_stats)
    total_ping_pongs = sum(s.ping_pongs for s in all_stats)
    total_deaths = sum(s.deaths for s in all_stats)
    total_fairy_revives = sum(s.fairy_revives for s in all_stats)
    total_damage = sum(s.damage_taken for s in all_stats)
    total_damage_hits = sum(s.damage_hits for s in all_stats)
    total_pauses = sum(s.pause_count for s in all_stats)
    total_saves = sum(s.saves for s in all_stats)
    unclosed_visits = sum(s.unclosed_visits for s in all_stats)

    span_frames = (
        reported_total_frames
        if reported_total_frames is not None
        else (max(0, last_frame - first_frame) if (first_frame is not None and last_frame is not None) else 0)
    )

    return {
        "session_id": session_id,
        "instance": instance,
        "source": source_tag,
        "rom_name": rom_name,
        "rom_path": rom_path,
        "rom_sha": rom_shas[0] if rom_shas else "",
        "rom_shas": rom_shas,
        "rom_sha256s": rom_sha256s,
        "rom_sha1s": rom_sha1s,
        "started_at": started_at,
        "ended_at": ended_at,
        "closed": closed,
        "unclosed_visits": unclosed_visits,
        "event_count": len(events),
        "source_files": list(source_files or []),
        "totals": {
            "session_span_frames": span_frames,
            "session_span_seconds": round(span_frames / fps, 2),
            "location_frames": total_loc_frames,
            "location_seconds": round(total_loc_frames / fps, 2),
            "active_frames": total_active_frames,
            "active_seconds": round(total_active_frames / fps, 2),
            "pause_frames": total_pause_frames,
            "pause_seconds": round(total_pause_frames / fps, 2),
            "unique_locations": len(all_stats),
            "visits": total_visits,
            "backtracks": total_backtracks,
            "ping_pongs": total_ping_pongs,
            "deaths": total_deaths,
            "fairy_revives": total_fairy_revives,
            "damage_taken": total_damage,
            "damage_hearts": round(total_damage / 8.0, 3),
            "damage_hits": total_damage_hits,
            "pause_count": total_pauses,
            "saves": total_saves,
        },
        "locations": loc_rows,
        "locations_by_key": {row["location_key"]: row for row in loc_rows},
    }


def _top_ranked(rows: list[dict[str, Any]], key: str, limit: int = 10) -> list[dict[str, Any]]:
    filtered = [r for r in rows if r.get(key, 0) > 0]
    filtered.sort(key=lambda r: (-r[key], -r["total_frames"], r["location_key"]))
    return filtered[:limit]


def summarize_events(
    grouped_sessions: dict[str, list[dict[str, Any]]],
    *,
    fps: float = DEFAULT_FPS,
    names: dict[str, str] | None = None,
    min_frames: int = 0,
    files_read: list[str] | None = None,
    parse_errors: int = 0,
    session_files: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    """Build per-session and aggregate summaries from session-grouped telemetry events."""
    if fps <= 0:
        raise ValueError(f"fps must be positive, got {fps}")
    name_map = names or {}

    session_summaries: list[dict[str, Any]] = []
    agg_locations: dict[str, _LocationStats] = {}
    agg_shas: list[str] = []
    seen_agg_shas: set[str] = set()

    for sid in sorted(grouped_sessions.keys()):
        sess_raw = summarize_session(
            sid,
            grouped_sessions[sid],
            fps=fps,
            names=name_map,
            min_frames=0,
            source_files=(session_files or {}).get(sid, []),
        )
        for sha in sess_raw["rom_shas"]:
            if sha not in seen_agg_shas:
                seen_agg_shas.add(sha)
                agg_shas.append(sha)

        for row in sess_raw["locations"]:
            lkey = row["location_key"]
            st = agg_locations.get(lkey)
            if st is None:
                st = _LocationStats(
                    location_key=lkey,
                    kind=row["kind"],
                    location_id=row["id"],
                    location_hex=row["hex"],
                )
                agg_locations[lkey] = st
            st.sessions.add(sid)
            st.visits += row["visits"]
            st.completed_visits += row["completed_visits"]
            st.unclosed_visits += row["unclosed_visits"]
            st.backtracks += row["backtracks"]
            st.ping_pongs += row["ping_pongs"]
            st.total_frames += row["total_frames"]
            st.active_frames += row["active_frames"]
            st.pause_frames += row["pause_frames"]
            if row["max_visit_frames"] > st.max_visit_frames:
                st.max_visit_frames = row["max_visit_frames"]
            st.deaths += row["deaths"]
            st.fairy_revives += row["fairy_revives"]
            st.damage_taken += row["damage_taken"]
            st.damage_hits += row["damage_hits"]
            st.pause_count += row["pause_count"]
            st.saves += row["saves"]

        if min_frames > 0:
            filtered_sess_locs = [
                row
                for row in sess_raw["locations"]
                if row["total_frames"] >= min_frames
                or row["deaths"] > 0
                or row["backtracks"] > 0
                or row["saves"] > 0
            ]
            sess_raw["locations"] = filtered_sess_locs
            sess_raw["locations_by_key"] = {r["location_key"]: r for r in filtered_sess_locs}
        session_summaries.append(sess_raw)

    agg_rows = [
        st.to_dict(fps=fps, names=name_map, include_session_count=True)
        for st in agg_locations.values()
        if st.total_frames >= min_frames or st.deaths > 0 or st.backtracks > 0 or st.saves > 0
    ]
    agg_rows.sort(key=lambda r: (-r["total_frames"], -r["deaths"], r["location_key"]))

    agg_span_frames = sum(s["totals"]["session_span_frames"] for s in session_summaries)
    agg_loc_frames = sum(s["totals"]["location_frames"] for s in session_summaries)
    agg_active_frames = sum(s["totals"]["active_frames"] for s in session_summaries)
    agg_pause_frames = sum(s["totals"]["pause_frames"] for s in session_summaries)
    agg_visits = sum(s["totals"]["visits"] for s in session_summaries)
    agg_backtracks = sum(s["totals"]["backtracks"] for s in session_summaries)
    agg_ping_pongs = sum(s["totals"]["ping_pongs"] for s in session_summaries)
    agg_deaths = sum(s["totals"]["deaths"] for s in session_summaries)
    agg_fairy_revives = sum(s["totals"]["fairy_revives"] for s in session_summaries)
    agg_damage = sum(s["totals"]["damage_taken"] for s in session_summaries)
    agg_damage_hits = sum(s["totals"]["damage_hits"] for s in session_summaries)
    agg_pauses = sum(s["totals"]["pause_count"] for s in session_summaries)
    agg_saves = sum(s["totals"]["saves"] for s in session_summaries)

    return {
        "schema": SUMMARY_SCHEMA,
        "fps": fps,
        "files_read": list(files_read or []),
        "parse_errors": parse_errors,
        "session_count": len(session_summaries),
        "rom_shas": agg_shas,
        "aggregate": {
            "totals": {
                "session_span_frames": agg_span_frames,
                "session_span_seconds": round(agg_span_frames / fps, 2),
                "location_frames": agg_loc_frames,
                "location_seconds": round(agg_loc_frames / fps, 2),
                "active_frames": agg_active_frames,
                "active_seconds": round(agg_active_frames / fps, 2),
                "pause_frames": agg_pause_frames,
                "pause_seconds": round(agg_pause_frames / fps, 2),
                "unique_locations": len(agg_rows),
                "visits": agg_visits,
                "backtracks": agg_backtracks,
                "ping_pongs": agg_ping_pongs,
                "deaths": agg_deaths,
                "fairy_revives": agg_fairy_revives,
                "damage_taken": agg_damage,
                "damage_hearts": round(agg_damage / 8.0, 3),
                "damage_hits": agg_damage_hits,
                "pause_count": agg_pauses,
                "saves": agg_saves,
            },
            "locations": agg_rows,
            "locations_by_key": {row["location_key"]: row for row in agg_rows},
            "hotspots": {
                "top_time": _top_ranked(agg_rows, "total_frames"),
                "top_deaths": _top_ranked(agg_rows, "deaths"),
                "top_backtracks": _top_ranked(agg_rows, "backtracks"),
                "top_damage": _top_ranked(agg_rows, "damage_taken"),
            },
        },
        "sessions": session_summaries,
    }


def summarize_paths(
    paths: Iterable[Path | str],
    *,
    fps: float = DEFAULT_FPS,
    registry_path: Path | None = DEFAULT_REGISTRY_PATH,
    resolve_names: bool = True,
    min_frames: int = 0,
) -> dict[str, Any]:
    """Discover JSONL files from ``paths`` and return a full summary dictionary."""
    files = discover_jsonl_files(paths)
    grouped: dict[str, list[dict[str, Any]]] = {}
    session_files: dict[str, list[str]] = {}
    total_parse_errors = 0

    for path in files:
        events, errs = load_jsonl_events(path)
        total_parse_errors += errs
        for ev in events:
            sid = str(ev.get("session_id") or path.stem)
            grouped.setdefault(sid, []).append(ev)
            sf = session_files.setdefault(sid, [])
            pstr = str(path)
            if pstr not in sf:
                sf.append(pstr)

    names = load_location_names(registry_path) if resolve_names else {}
    return summarize_events(
        grouped,
        fps=fps,
        names=names,
        min_frames=min_frames,
        files_read=[str(f) for f in files],
        parse_errors=total_parse_errors,
        session_files=session_files,
    )


def _fmt_duration(seconds: float) -> str:
    if seconds < 60.0:
        return f"{seconds:.1f}s"
    mins = int(seconds // 60)
    rem = seconds - (mins * 60)
    if mins < 60:
        return f"{mins}m{rem:04.1f}s"
    hours = mins // 60
    mins = mins % 60
    return f"{hours}h{mins:02d}m{rem:04.1f}s"


def _loc_label(row: dict[str, Any]) -> str:
    if row.get("name"):
        return f"{row['location_key']} ({row['name']})"
    return str(row["location_key"])


def format_text(summary: dict[str, Any]) -> str:
    """Format a summary dictionary as human-readable plain text."""
    agg = summary["aggregate"]
    tot = agg["totals"]
    lines: list[str] = [
        f"Oracle of Secrets Play Telemetry Summary ({summary['session_count']} session(s), {len(summary['files_read'])} file(s))",
        f"ROM SHAs: {', '.join(summary['rom_shas']) if summary['rom_shas'] else '(none)'}",
        (
            f"Aggregate: time={_fmt_duration(tot['location_seconds'])} "
            f"(active={_fmt_duration(tot['active_seconds'])}, paused={_fmt_duration(tot['pause_seconds'])}) | "
            f"locations={tot['unique_locations']} visits={tot['visits']} "
            f"backtracks={tot['backtracks']} (ping_pong={tot['ping_pongs']}) | "
            f"deaths={tot['deaths']} fairy={tot['fairy_revives']} "
            f"dmg={tot['damage_hearts']:.2f}h ({tot['damage_hits']} hits) | "
            f"pauses={tot['pause_count']} saves={tot['saves']}"
        ),
    ]
    if summary.get("parse_errors"):
        lines.append(f"Parse errors skipped: {summary['parse_errors']}")

    lines.append("")
    lines.append("Aggregate Locations (sorted by time):")
    if not agg["locations"]:
        lines.append("  (none)")
    else:
        lines.append(
            f"  {'Location':<46} {'Time':>9} {'Active':>9} {'Vis':>4} {'Btrk':>4} {'PP':>3} {'Dth':>3} {'Dmg(h)':>7} {'Pau':>3} {'Sav':>3}"
        )
        for row in agg["locations"]:
            label = _loc_label(row)
            if len(label) > 46:
                label = label[:43] + "..."
            lines.append(
                f"  {label:<46} "
                f"{_fmt_duration(row['total_seconds']):>9} "
                f"{_fmt_duration(row['active_seconds']):>9} "
                f"{row['visits']:>4} "
                f"{row['backtracks']:>4} "
                f"{row['ping_pongs']:>3} "
                f"{row['deaths']:>3} "
                f"{row['damage_hearts']:>7.2f} "
                f"{row['pause_count']:>3} "
                f"{row['saves']:>3}"
            )

    lines.append("")
    lines.append("Sessions:")
    if not summary["sessions"]:
        lines.append("  (none)")
    else:
        for sess in summary["sessions"]:
            st = sess["totals"]
            status = "closed" if sess["closed"] else "unclosed"
            sha_short = sess["rom_sha"][:12] if sess["rom_sha"] else "none"
            lines.append(
                f"  - {sess['session_id']} [{status}, rom={sha_short}] "
                f"time={_fmt_duration(st['location_seconds'])} "
                f"locs={st['unique_locations']} visits={st['visits']} "
                f"backtracks={st['backtracks']} deaths={st['deaths']} "
                f"dmg={st['damage_hearts']:.2f}h pauses={st['pause_count']} saves={st['saves']}"
            )
    return "\n".join(lines) + "\n"


def format_markdown(summary: dict[str, Any]) -> str:
    """Format a summary dictionary as Markdown tables."""
    agg = summary["aggregate"]
    tot = agg["totals"]
    lines: list[str] = [
        "# Play Telemetry Summary",
        "",
        f"- **Sessions:** {summary['session_count']} ({len(summary['files_read'])} file(s), {summary['parse_errors']} parse error(s))",
        f"- **ROM SHAs:** {', '.join(f'`{s}`' for s in summary['rom_shas']) if summary['rom_shas'] else '*(none)*'}",
        (
            f"- **Totals:** {_fmt_duration(tot['location_seconds'])} total "
            f"({_fmt_duration(tot['active_seconds'])} active, {_fmt_duration(tot['pause_seconds'])} paused), "
            f"{tot['unique_locations']} locations, {tot['visits']} visits, "
            f"{tot['backtracks']} backtracks ({tot['ping_pongs']} ping-pong), "
            f"{tot['deaths']} deaths, {tot['fairy_revives']} fairy revives, "
            f"{tot['damage_hearts']:.2f} hearts damage ({tot['damage_hits']} hits), "
            f"{tot['pause_count']} pauses, {tot['saves']} saves"
        ),
        "",
        "## Aggregate Locations",
        "",
        "| Location | Time | Active | Visits | Backtracks | Ping-Pong | Deaths | Damage (hearts) | Pauses | Saves |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    if not agg["locations"]:
        lines.append("| *(none)* | 0.0s | 0.0s | 0 | 0 | 0 | 0 | 0.00 | 0 | 0 |")
    else:
        for row in agg["locations"]:
            lines.append(
                f"| {_loc_label(row)} | {_fmt_duration(row['total_seconds'])} | "
                f"{_fmt_duration(row['active_seconds'])} | {row['visits']} | "
                f"{row['backtracks']} | {row['ping_pongs']} | {row['deaths']} | "
                f"{row['damage_hearts']:.2f} | {row['pause_count']} | {row['saves']} |"
            )

    lines.extend(
        [
            "",
            "## Sessions",
            "",
            "| Session | Status | ROM SHA | Time | Visits | Backtracks | Deaths | Damage (hearts) | Pauses | Saves |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    if not summary["sessions"]:
        lines.append("| *(none)* | - | - | 0.0s | 0 | 0 | 0 | 0.00 | 0 | 0 |")
    else:
        for sess in summary["sessions"]:
            st = sess["totals"]
            status = "closed" if sess["closed"] else "unclosed"
            sha_short = f"`{sess['rom_sha'][:12]}`" if sess["rom_sha"] else "-"
            lines.append(
                f"| `{sess['session_id']}` | {status} | {sha_short} | "
                f"{_fmt_duration(st['location_seconds'])} | {st['visits']} | "
                f"{st['backtracks']} | {st['deaths']} | {st['damage_hearts']:.2f} | "
                f"{st['pause_count']} | {st['saves']} |"
            )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Mesen2-OOS socket attach helper (LOADSCRIPT with mesen_socket_bridge prefix)
# ---------------------------------------------------------------------------


def build_telemetry_script_content(
    out_dir: Path | str,
    session_id: str,
    instance_id: str,
    *,
    rom_sha256: str = "",
    rom_path: str = "",
    output_path: Path | str | None = None,
    source: str = "mesen2_launch_instance",
    heartbeat_frames: int = DEFAULT_HEARTBEAT_FRAMES,
    script_path: Path = DEFAULT_SCRIPT_PATH,
) -> str:
    """Wrap ``Scripts/Lua/play_telemetry.lua`` with a per-session ``_G.OOS_PLAY_TELEMETRY_CONFIG``."""
    resolved_dir = Path(out_dir).expanduser().resolve()
    resolved_output = (
        Path(output_path).expanduser().resolve()
        if output_path is not None
        else resolved_dir / f"play_telemetry_{sanitize_token(session_id, 'session')}.jsonl"
    )
    body = Path(script_path).read_text(encoding="utf-8")
    hb = max(0, int(heartbeat_frames))
    header = (
        "_G.OOS_PLAY_TELEMETRY_CONFIG = {\n"
        f"  out_dir = {json.dumps(str(resolved_dir))},\n"
        f"  output_path = {json.dumps(str(resolved_output))},\n"
        f"  session_id = {json.dumps(str(session_id))},\n"
        f"  instance_id = {json.dumps(str(instance_id))},\n"
        f"  rom_sha256 = {json.dumps(str(rom_sha256 or '').lower())},\n"
        f"  rom_path = {json.dumps(str(rom_path or ''))},\n"
        f"  source = {json.dumps(str(source or 'mesen2'))},\n"
        f"  heartbeat_frames = {hb},\n"
        "}\n"
    )
    return header + body


def _default_connect(socket_path: Path | str) -> Any:
    agents_dir = str(REPO_ROOT / "Scripts" / "Agents")
    if agents_dir not in sys.path:
        sys.path.insert(0, agents_dir)
    try:
        import native_evidence  # type: ignore[import-not-found]

        return native_evidence.connect(socket_path)
    except ImportError:
        source = Path(os.environ.get("MESEN2_OOS_ROOT") or Path.home() / "src/hobby/mesen2-oos")
        client_dir = str(source / "tools/oos_client")
        if client_dir not in sys.path:
            sys.path.insert(0, client_dir)
        from mesen2_client_lib.bridge import MesenBridge  # type: ignore[import-not-found]

        return MesenBridge(str(socket_path), auto_reconnect=False, ping_timeout=0.75)


def _close_client(client: Any) -> None:
    for attr in ("disconnect", "close"):
        fn = getattr(client, attr, None)
        if callable(fn):
            try:
                fn()
            except OSError:
                pass
    raw_sock = getattr(client, "_socket", None)
    if raw_sock is not None:
        try:
            raw_sock.close()
        except OSError:
            pass


def _socket_identity(socket_path: Path) -> str:
    try:
        resolved = str(socket_path.resolve())
    except OSError:
        resolved = str(socket_path)
    try:
        st = socket_path.stat()
        return f"{resolved}|ino={st.st_ino}"
    except OSError:
        return f"{resolved}|ino=none"


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    tmp = path.parent / f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def attach_telemetry(
    socket_path: Path | str,
    out_dir: Path | str,
    *,
    session_id: str = "",
    instance_id: str = "default",
    rom_path: Path | str | None = None,
    rom_sha256: str = "",
    output_path: Path | str | None = None,
    source: str = "mesen2_launch_instance",
    heartbeat_frames: int = DEFAULT_HEARTBEAT_FRAMES,
    script_path: Path = DEFAULT_SCRIPT_PATH,
    timeout: float = 2.0,
    wait_seconds: float = 15.0,
    force: bool = False,
    connect_fn: Callable[[Path | str], Any] | None = None,
) -> dict[str, Any]:
    """Attach ``play_telemetry.lua`` to a running Mesen2-OOS instance via ``LOADSCRIPT``."""
    script_file = Path(script_path).expanduser().resolve()
    if not script_file.is_file():
        raise FileNotFoundError(f"Telemetry Lua script not found: {script_file}")

    sock = Path(socket_path)
    resolved_dir = Path(out_dir).expanduser().resolve()
    resolved_dir.mkdir(parents=True, exist_ok=True)

    inst = str(instance_id or "default")
    sid = str(session_id or f"{sanitize_token(inst, 'default')}-{utc_compact()}")
    resolved_output = (
        Path(output_path).expanduser().resolve()
        if output_path is not None
        else resolved_dir / f"play_telemetry_{sanitize_token(sid, 'session')}.jsonl"
    )

    resolved_rom_path = ""
    resolved_sha256 = str(rom_sha256 or "").strip().lower()
    if rom_path is not None and str(rom_path).strip():
        rp = Path(rom_path).expanduser().resolve()
        resolved_rom_path = str(rp)
        if not resolved_sha256 and rp.is_file():
            resolved_sha256 = sha256_file(rp)

    deadline = time.monotonic() + max(0.0, float(wait_seconds))
    if connect_fn is None:
        while not sock.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        if not sock.exists():
            raise TimeoutError(f"Mesen2 socket did not appear within {wait_seconds:.1f}s: {sock}")

    sock_ident = _socket_identity(sock)
    digest = hashlib.sha256(sock_ident.encode("utf-8")).hexdigest()[:16]
    marker = resolved_dir / f".telemetry-attached-{digest}.json"
    lock_file = resolved_dir / f".telemetry-attached-{digest}.lock"

    with lock_file.open("a+", encoding="utf-8") as lock_handle:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
        try:
            if not force and marker.is_file():
                try:
                    existing = json.loads(marker.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    existing = {}
                return {
                    "status": "already_attached",
                    "socket": str(sock),
                    "instance": inst,
                    "session_id": existing.get("session_id", sid),
                    "output_path": existing.get("output_path", str(resolved_output)),
                    "script_id": existing.get("script_id", ""),
                    "rom_sha256": existing.get("rom_sha256", resolved_sha256),
                }

            connector = connect_fn or _default_connect
            last_error: Exception | None = None
            script_id = ""
            while True:
                client = None
                try:
                    client = connector(sock)
                    if not resolved_sha256:
                        try:
                            info_reply = client.send_command("ROMINFO", {"observer": "spectator"}, timeout=timeout)
                            info_data = info_reply.get("data") if isinstance(info_reply, dict) else None
                            if isinstance(info_data, str) and info_data.startswith("{"):
                                info_data = json.loads(info_data)
                            if isinstance(info_data, dict):
                                info_path = info_data.get("path") or info_data.get("romPath") or ""
                                if isinstance(info_path, str) and info_path and Path(info_path).is_file():
                                    resolved_rom_path = resolved_rom_path or str(Path(info_path).resolve())
                                    resolved_sha256 = sha256_file(Path(info_path))
                        except (OSError, ValueError, RuntimeError):
                            pass

                    content = build_telemetry_script_content(
                        resolved_dir,
                        sid,
                        inst,
                        rom_sha256=resolved_sha256,
                        rom_path=resolved_rom_path,
                        output_path=resolved_output,
                        source=source,
                        heartbeat_frames=heartbeat_frames,
                        script_path=script_file,
                    )
                    reply = client.send_command(
                        "LOADSCRIPT",
                        {
                            "name": TELEMETRY_SCRIPT_NAME,
                            "path": str(script_file),
                            "content": content,
                        },
                        timeout=timeout,
                    )
                    if not isinstance(reply, dict) or not reply.get("success"):
                        err_msg = reply.get("error") if isinstance(reply, dict) else "invalid reply"
                        raise RuntimeError(f"Mesen LOADSCRIPT failed: {err_msg}")
                    data = reply.get("data")
                    script_id = str(data) if data is not None else "loaded"
                    break
                except (OSError, ValueError, RuntimeError) as exc:
                    last_error = exc
                    if connect_fn is not None or time.monotonic() >= deadline:
                        raise RuntimeError(
                            f"Failed to attach play telemetry to {sock}: {last_error}"
                        ) from exc
                    time.sleep(0.2)
                finally:
                    if client is not None:
                        _close_client(client)

            payload = {
                "status": "attached",
                "socket": str(sock),
                "socket_identity": sock_ident,
                "instance": inst,
                "session_id": sid,
                "output_path": str(resolved_output),
                "script_name": TELEMETRY_SCRIPT_NAME,
                "script_id": script_id,
                "rom_sha256": resolved_sha256,
                "rom_path": resolved_rom_path,
                "attached_at": utc_now_iso(),
            }
            _write_json_atomic(marker, payload)
            return payload
        finally:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_summarize(args: argparse.Namespace) -> int:
    registry = None if args.no_names else Path(args.registry)
    summary = summarize_paths(
        args.paths,
        fps=args.fps,
        registry_path=registry,
        resolve_names=not args.no_names,
        min_frames=args.min_frames,
    )
    if args.format == "json":
        rendered = json.dumps(summary, indent=2, sort_keys=False) + "\n"
    elif args.format == "markdown":
        rendered = format_markdown(summary)
    else:
        rendered = format_text(summary)

    if args.out:
        out_path = Path(args.out).expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
    return 0


def _cmd_attach(args: argparse.Namespace) -> int:
    result = attach_telemetry(
        args.socket,
        args.out_dir,
        session_id=args.session_id or "",
        instance_id=args.instance,
        rom_path=args.rom,
        rom_sha256=args.rom_sha256 or "",
        output_path=args.output_file,
        source=args.source,
        heartbeat_frames=args.heartbeat_frames,
        script_path=Path(args.script),
        timeout=args.timeout,
        wait_seconds=args.wait_seconds,
        force=args.force,
    )
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(
            f"play_telemetry {result['status']}: session={result['session_id']} "
            f"output={result['output_path']} script_id={result['script_id']}"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="play_telemetry.py",
        description="Summarize Oracle of Secrets play telemetry JSONL logs or attach telemetry to Mesen2-OOS.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_sum = sub.add_parser(
        "summarize",
        help="Summarize one or more play_telemetry JSONL files or directories.",
    )
    p_sum.add_argument(
        "paths",
        nargs="+",
        help="JSONL file(s) and/or directory/directories containing *.jsonl logs.",
    )
    p_sum.add_argument(
        "--format",
        choices=("text", "markdown", "json"),
        default="text",
        help="Output format (default: text).",
    )
    p_sum.add_argument(
        "--out",
        help="Write formatted summary to this file instead of stdout.",
    )
    p_sum.add_argument(
        "--fps",
        type=float,
        default=DEFAULT_FPS,
        help=f"Frames per second for duration conversion (default: {DEFAULT_FPS}).",
    )
    p_sum.add_argument(
        "--registry",
        default=str(DEFAULT_REGISTRY_PATH),
        help="Path to location_registry.json for human-readable room/area names.",
    )
    p_sum.add_argument(
        "--no-names",
        action="store_true",
        help="Do not resolve room/area IDs against location_registry.json.",
    )
    p_sum.add_argument(
        "--min-frames",
        type=int,
        default=0,
        help="Filter out locations with fewer frames (unless they have deaths/backtracks/saves).",
    )
    p_sum.set_defaults(func=_cmd_summarize)

    p_att = sub.add_parser(
        "attach",
        help="Attach Scripts/Lua/play_telemetry.lua to a running Mesen2-OOS socket via LOADSCRIPT.",
    )
    p_att.add_argument("--socket", required=True, help="Mesen2 Unix socket path.")
    p_att.add_argument("--out-dir", required=True, help="Directory for telemetry JSONL output.")
    p_att.add_argument("--session-id", default="", help="Explicit session ID (default: <instance>-<utc>).")
    p_att.add_argument("--instance", default="default", help="Mesen2 instance label.")
    p_att.add_argument("--rom", default=None, help="ROM path for exact SHA-256 tagging.")
    p_att.add_argument("--rom-sha256", default="", help="Explicit ROM SHA-256 override.")
    p_att.add_argument("--output-file", default=None, help="Explicit JSONL file path override.")
    p_att.add_argument("--source", default="mesen2_launch_instance", help="Session provenance source label.")
    p_att.add_argument(
        "--heartbeat-frames",
        type=int,
        default=DEFAULT_HEARTBEAT_FRAMES,
        help=f"Periodic dwell heartbeat interval in frames (0 disables; default: {DEFAULT_HEARTBEAT_FRAMES}).",
    )
    p_att.add_argument(
        "--script",
        default=str(DEFAULT_SCRIPT_PATH),
        help="Path to play_telemetry.lua.",
    )
    p_att.add_argument("--timeout", type=float, default=2.0, help="Socket command timeout in seconds.")
    p_att.add_argument(
        "--wait-seconds",
        type=float,
        default=15.0,
        help="Max seconds to wait for socket and LOADSCRIPT readiness.",
    )
    p_att.add_argument(
        "--force",
        action="store_true",
        help="Re-attach even if a marker already exists for this socket.",
    )
    p_att.add_argument("--json", action="store_true", help="Emit machine-readable JSON result.")
    p_att.set_defaults(func=_cmd_attach)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (FileNotFoundError, ValueError, TimeoutError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
