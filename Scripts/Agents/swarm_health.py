#!/usr/bin/env python3
"""Read-only swarm health & pipeline diagnostic CLI for Oracle of Secrets.

Inspects five operational dimensions without mutating processes, locks, or files:
  1. Active/expired lane leases (scratchpad/leases.json).
  2. Heavy lock build mode and held/stale slots (heavy, mesen, yaze-build, lakesnes).
  3. Runaway CPU processes (z3ed, Mesen, python >= 80% CPU and >= 30m elapsed).
  4. OOS & Yaze git worktree inventory + clean 0-ahead prune candidates.
  5. Review queue strict-gate/staleness summary (:55260) and gateway vs live ROM drift (:8080).
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any
import urllib.error
import urllib.request

DEFAULT_OOS_REPO = Path("/Users/scawful/src/hobby/oracle-of-secrets")
DEFAULT_YAZE_REPO = Path("/Users/scawful/src/hobby/yaze")
DEFAULT_BUNDLE = Path(
    "~/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj"
).expanduser()
DEFAULT_LEASES_FILE = Path(
    "~/.context/projects/oracle-of-secrets/scratchpad/leases.json"
).expanduser()
DEFAULT_BUILD_MODE_FILE = Path("~/.config/oos/build_mode").expanduser()
DEFAULT_RUNWAY_STATE_FILE = Path(
    "~/.context/projects/oracle-of-secrets/scratchpad/operations/runway_state.json"
).expanduser()
DEFAULT_CODEX_SESSIONS_DIR = Path("~/.codex/sessions").expanduser()
DEFAULT_BRAIN_DIR = Path("~/.gemini/antigravity/brain").expanduser()
DEFAULT_NATIVE_SESSIONS_DIR = Path(
    "~/.context/projects/oracle-of-secrets/scratchpad/native_sessions"
).expanduser()
DEFAULT_BOARD_URL = "http://127.0.0.1:55260/api/review-items"
DEFAULT_GATEWAY_URL = "http://127.0.0.1:8080/api/v1/health"

CODEX_COMPACTION_WARN = 5
CODEX_RECENT_HOURS = 48
SWARM_ACTIVE_HOURS = 4
LIAISON_SILENT_MINUTES = 45
TRANSCRIPT_BLOAT_MB = 25.0
CLAUDE_PARALLEL_ADVISORY = 4
MESEN_OVERDUE_GRACE_S = 60  # a holder past the run cap plus this is overdue
RUN_NO_PROGRESS_WARN_S = 120
RUN_DEATH_COUNT_WARN = 2
RUN_QUEUE_WAIT_WARN_S = 600


def _count_codex_compactions(rollout_path: Path) -> tuple[int, str]:
    """Count `{"type": "compacted"}` lines in a Codex rollout JSONL file."""
    compactions = 0
    session_id = rollout_path.stem
    try:
        with rollout_path.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if "compacted" not in line and "session_meta" not in line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(obj, dict):
                    continue
                typ = obj.get("type")
                if typ == "compacted":
                    compactions += 1
                elif typ == "session_meta":
                    payload = obj.get("payload")
                    if isinstance(payload, dict) and payload.get("id"):
                        session_id = str(payload["id"])
    except OSError:
        return 0, session_id
    return compactions, session_id


def _parse_iso_ts(raw: str | None) -> float | None:
    if not raw or not isinstance(raw, str):
        return None
    val = raw.strip()
    if val.endswith("Z"):
        val = val[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(val)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def _last_transcript_activity_ts(transcript_path: Path) -> float | None:
    if not transcript_path.is_file():
        return None
    try:
        stat = transcript_path.stat()
    except OSError:
        return None
    return stat.st_mtime


def _is_claude_model(model_name: str) -> bool:
    low = model_name.lower()
    return any(tok in low for tok in ("claude", "sonnet", "opus", "haiku"))


def _is_flash_model(model_name: str) -> bool:
    return "flash" in model_name.lower()


def collect_session_hygiene(
    *,
    codex_sessions_dir: Path = DEFAULT_CODEX_SESSIONS_DIR,
    brain_dir: Path = DEFAULT_BRAIN_DIR,
    now: datetime | None = None,
    codex_recent_hours: int = CODEX_RECENT_HOURS,
    swarm_active_hours: int = SWARM_ACTIVE_HOURS,
    compaction_warn_threshold: int = CODEX_COMPACTION_WARN,
    liaison_silent_minutes: int = LIAISON_SILENT_MINUTES,
    transcript_bloat_mb: float = TRANSCRIPT_BLOAT_MB,
    claude_parallel_threshold: int = CLAUDE_PARALLEL_ADVISORY,
) -> dict[str, Any]:
    """Inspect Codex compactions and Antigravity swarm hygiene without mutating state."""
    now_dt = now or datetime.now(timezone.utc)
    now_ts = now_dt.timestamp()
    codex_cutoff_ts = now_ts - codex_recent_hours * 3600
    swarm_cutoff_ts = now_ts - swarm_active_hours * 3600

    codex_sessions: list[dict[str, Any]] = []
    codex_warnings: list[dict[str, Any]] = []
    if codex_sessions_dir.is_dir():
        for rollout in sorted(codex_sessions_dir.rglob("*.jsonl")):
            if not rollout.is_file():
                continue
            try:
                mtime = rollout.stat().st_mtime
            except OSError:
                continue
            if mtime < codex_cutoff_ts:
                continue
            compactions, session_id = _count_codex_compactions(rollout)
            short_id = session_id[:8] if len(session_id) > 8 else session_id
            entry = {
                "session_id": session_id,
                "short_id": short_id,
                "path": str(rollout),
                "compactions": compactions,
                "age_minutes": round(max(0.0, now_ts - mtime) / 60.0, 1),
            }
            codex_sessions.append(entry)
            if compactions >= compaction_warn_threshold:
                codex_warnings.append(entry)

    codex_warnings.sort(key=lambda r: (-int(r["compactions"]), r["short_id"]))

    silent_liaisons: list[dict[str, Any]] = []
    bloated_transcripts: list[dict[str, Any]] = []
    claude_heavy_swarms: list[dict[str, Any]] = []
    advisories: list[str] = []
    active_swarms_count = 0

    if brain_dir.is_dir():
        for conv_dir in sorted(brain_dir.iterdir()):
            if not conv_dir.is_dir():
                continue
            transcript = conv_dir / ".system_generated" / "logs" / "transcript.jsonl"
            if transcript.is_file():
                try:
                    size_bytes = transcript.stat().st_size
                except OSError:
                    size_bytes = 0
                size_mb = size_bytes / (1024 * 1024)
                if size_mb > transcript_bloat_mb:
                    bloated_transcripts.append(
                        {
                            "conversation_id": conv_dir.name,
                            "short_id": conv_dir.name[:8],
                            "path": str(transcript),
                            "size_bytes": size_bytes,
                            "size_mb": round(size_mb, 2),
                        }
                    )

            members_file = conv_dir / ".system_generated" / "swarm" / "members.json"
            if not members_file.is_file():
                continue
            try:
                members_data = json.loads(members_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(members_data, dict):
                continue
            members = members_data.get("members")
            if not isinstance(members, dict):
                continue

            board_file = conv_dir / ".system_generated" / "swarm" / "board.jsonl"
            swarm_title = str(members_data.get("title") or conv_dir.name[:8])

            activity_candidates: list[float] = []
            try:
                activity_candidates.append(members_file.stat().st_mtime)
            except OSError:
                pass
            if board_file.is_file():
                try:
                    activity_candidates.append(board_file.stat().st_mtime)
                except OSError:
                    pass
            coord_transcript = conv_dir / ".system_generated" / "logs" / "transcript.jsonl"
            coord_ts = _last_transcript_activity_ts(coord_transcript)
            if coord_ts is not None:
                activity_candidates.append(coord_ts)

            live_workers: list[tuple[str, dict[str, Any], float | None]] = []
            for m_name, m_info in members.items():
                if not isinstance(m_info, dict):
                    continue
                if m_info.get("killed"):
                    continue
                desired = str(m_info.get("desired_state") or "").upper()
                phase = str(m_info.get("phase") or "").upper()
                if desired == "KILLED" or phase == "KILLED":
                    continue
                if str(m_info.get("role") or "").lower() == "coordinator" or m_name == "coordinator":
                    continue
                w_cid = str(m_info.get("conversation_id") or "")
                w_ts = None
                if w_cid:
                    w_ts = _last_transcript_activity_ts(
                        brain_dir / w_cid / ".system_generated" / "logs" / "transcript.jsonl"
                    )
                if w_ts is not None:
                    activity_candidates.append(w_ts)
                live_workers.append((m_name, m_info, w_ts))

            if not live_workers or not activity_candidates:
                continue
            latest_swarm_ts = max(activity_candidates)
            if latest_swarm_ts < swarm_cutoff_ts:
                continue

            active_swarms_count += 1

            # Detect earliest board/coordinator signal for swarms where liaison never wrote a log
            swarm_origin_ts: float | None = None
            if board_file.is_file():
                try:
                    first_line = board_file.read_text(encoding="utf-8", errors="replace").splitlines()[:1]
                    if first_line:
                        first_obj = json.loads(first_line[0])
                        swarm_origin_ts = _parse_iso_ts(first_obj.get("time"))
                except (OSError, json.JSONDecodeError, TypeError):
                    swarm_origin_ts = None

            claude_count = 0
            flash_count = 0
            for m_name, m_info, w_ts in live_workers:
                model_str = str(m_info.get("applied_model") or m_info.get("model") or "")
                if _is_claude_model(model_str):
                    claude_count += 1
                if _is_flash_model(model_str):
                    flash_count += 1

                if "liaison" in m_name.lower():
                    ref_ts = w_ts if w_ts is not None else swarm_origin_ts
                    if ref_ts is None:
                        continue
                    silent_mins = max(0.0, now_ts - ref_ts) / 60.0
                    # Flag only if silent > threshold AND other swarm activity happened more recently
                    if silent_mins > liaison_silent_minutes and (latest_swarm_ts - ref_ts) > 60:
                        silent_liaisons.append(
                            {
                                "swarm_id": conv_dir.name,
                                "swarm_title": swarm_title,
                                "member": m_name,
                                "conversation_id": m_info.get("conversation_id"),
                                "silent_minutes": round(silent_mins, 1),
                            }
                        )

            if claude_count >= claude_parallel_threshold and flash_count == 0:
                rec = {
                    "swarm_id": conv_dir.name,
                    "swarm_title": swarm_title,
                    "claude_workers": claude_count,
                    "flash_workers": flash_count,
                }
                claude_heavy_swarms.append(rec)
                advisories.append(
                    f"active swarm {swarm_title} ({conv_dir.name[:8]}) has {claude_count} parallel Claude worker(s) and 0 Gemini Flash"
                )

    for b in bloated_transcripts:
        advisories.append(
            f"transcript {b['short_id']} is {b['size_mb']} MB (>{transcript_bloat_mb:g} MB)"
        )

    return {
        "codex_sessions_scanned": len(codex_sessions),
        "codex_high_compaction": codex_warnings,
        "active_swarms": active_swarms_count,
        "silent_liaisons": silent_liaisons,
        "bloated_transcripts": bloated_transcripts,
        "claude_heavy_swarms": claude_heavy_swarms,
        "advisories": advisories,
    }

LOCK_SLOT_MAP = {
    "heavy": [Path("/tmp/oos-heavy.lock"), Path("/tmp/oos-heavy.lock.1"), Path("/tmp/oos-heavy.lock.2")],
    "mesen": [Path("/tmp/oos-mesen-headless.lock"), Path("/tmp/oos-mesen-headless.lock.1")],
    "yaze-build": [Path("/tmp/oos-yaze-build.lock")],
    "lakesnes": [Path("/tmp/oos-lakesnes.lock")] + [Path(f"/tmp/oos-lakesnes.lock.{i}") for i in range(1, 6)],
}

ETIME_RE = re.compile(r"^(?:(\d+)-)?(?:(\d+):)?(\d+):(\d+)$")
TARGET_PROC_RE = re.compile(r"(?:z3ed|mesen|python)", re.IGNORECASE)


def parse_etime_seconds(raw: str) -> int | None:
    """Parse ps `etime` strings (MM:SS, HH:MM:SS, D-HH:MM:SS) to total seconds."""
    m = ETIME_RE.match(raw.strip())
    if not m:
        return None
    days = int(m.group(1) or 0)
    hours = int(m.group(2) or 0)
    minutes = int(m.group(3) or 0)
    seconds = int(m.group(4) or 0)
    return ((days * 24 + hours) * 60 + minutes) * 60 + seconds


def _parse_iso_utc(raw: str) -> datetime | None:
    text = str(raw or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def collect_lane_leases(leases_file: Path, *, now: datetime | None = None) -> dict[str, Any]:
    """Read AFS lane leases and classify active vs expired entries."""
    now_dt = now or datetime.now(timezone.utc)
    result: dict[str, Any] = {
        "path": str(leases_file),
        "exists": leases_file.is_file(),
        "active": [],
        "expired_count": 0,
    }
    if not leases_file.is_file():
        return result
    try:
        data = json.loads(leases_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        result["error"] = f"Failed to read leases: {exc}"
        return result

    raw_leases = data.get("leases") if isinstance(data, dict) else data
    if not isinstance(raw_leases, list):
        return result

    for entry in raw_leases:
        if not isinstance(entry, dict):
            continue
        exp_dt = _parse_iso_utc(str(entry.get("expires_at") or ""))
        if exp_dt is not None and exp_dt <= now_dt:
            result["expired_count"] += 1
            continue
        result["active"].append(
            {
                "owner": entry.get("owner", ""),
                "scope": entry.get("scope", ""),
                "maps": entry.get("maps") or [],
                "rooms": entry.get("rooms") or [],
                "expires_at": entry.get("expires_at", ""),
            }
        )
    return result


def _load_heavy_lock():
    mod = sys.modules.get("heavy_lock")
    if mod is not None and hasattr(mod, "slot_status"):
        return mod
    hl_path = Path(__file__).resolve().with_name("heavy_lock.py")
    spec = importlib.util.spec_from_file_location("heavy_lock", hl_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {hl_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["heavy_lock"] = mod
    spec.loader.exec_module(mod)
    return mod


def collect_heavy_locks(
    mode_file: Path,
    lock_map: dict[str, list[Path]] | None = None,
) -> dict[str, Any]:
    """Read build mode and inspect heavy/mesen/yaze-build lock slot directories."""
    mode = "laptop"
    if mode_file.is_file():
        raw_mode = mode_file.read_text(encoding="utf-8", errors="replace").strip().lower()
        if raw_mode in ("desk", "laptop"):
            mode = raw_mode

    hl = None
    try:
        hl = _load_heavy_lock()
    except Exception:  # noqa: BLE001
        hl = None

    lanes_out: dict[str, Any] = {}
    held_total = 0
    stale_total = 0
    for lane, paths in (lock_map or LOCK_SLOT_MAP).items():
        slots: list[dict[str, Any]] = []
        for path in paths:
            reason: str | None = None
            if hl is not None:
                st = hl.slot_status(path)
                state = st["state"]
                if state == "free":
                    slots.append({"path": str(path), "state": "free"})
                    continue
                raw_owner = st.get("owner")
                owner_meta = raw_owner if isinstance(raw_owner, dict) else {}
                reason = st.get("reason")
            else:
                if not path.exists():
                    slots.append({"path": str(path), "state": "free"})
                    continue
                owner_file = path / "owner"
                owner_meta = {}
                if owner_file.is_file():
                    try:
                        parsed = json.loads(owner_file.read_text(encoding="utf-8"))
                        owner_meta = parsed if isinstance(parsed, dict) else {}
                    except (OSError, json.JSONDecodeError):
                        owner_meta = {
                            "raw": owner_file.read_text(encoding="utf-8", errors="replace").strip()
                        }
                pid_val = owner_meta.get("pid")
                child_pid_val = owner_meta.get("child_pid")
                pid_alive = type(pid_val) is int and _pid_alive(pid_val)
                child_alive = type(child_pid_val) is int and _pid_alive(child_pid_val)
                state = "held" if (pid_alive or child_alive or type(pid_val) is not int) else "stale"
            pid = owner_meta.get("pid")
            if state == "held":
                held_total += 1
            else:
                stale_total += 1
            slot_entry: dict[str, Any] = {
                "path": str(path),
                "state": state,
                "owner": owner_meta.get("owner"),
                "purpose": owner_meta.get("purpose"),
                "pid": pid,
            }
            if owner_meta.get("child_pid") is not None:
                slot_entry["child_pid"] = owner_meta.get("child_pid")
            if reason:
                slot_entry["reason"] = reason
            slots.append(slot_entry)
        lanes_out[lane] = {
            "held": sum(1 for s in slots if s["state"] == "held"),
            "stale": sum(1 for s in slots if s["state"] == "stale"),
            "slots": slots,
        }
    return {
        "mode": mode,
        "mode_file": str(mode_file),
        "held_total": held_total,
        "stale_total": stale_total,
        "lanes": lanes_out,
    }


def detect_runaway_processes(
    ps_output: str | None = None,
    *,
    min_cpu: float = 80.0,
    min_elapsed_seconds: int = 1800,
) -> list[dict[str, Any]]:
    """Return read-only warnings for z3ed/Mesen/python processes >=80% CPU and >=30m runtime."""
    if ps_output is None:
        proc = subprocess.run(
            ["ps", "-eo", "pid=,pcpu=,etime=,comm=,args="],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            return []
        ps_output = proc.stdout

    flagged: list[dict[str, Any]] = []
    for raw_line in ps_output.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split(None, 4)
        if len(parts) < 4:
            continue
        pid_s, cpu_s, etime_s, comm = parts[0], parts[1], parts[2], parts[3]
        args = parts[4] if len(parts) > 4 else comm
        try:
            pid = int(pid_s)
            cpu = float(cpu_s)
        except ValueError:
            continue
        elapsed_s = parse_etime_seconds(etime_s)
        if elapsed_s is None:
            continue
        if cpu >= min_cpu and elapsed_s >= min_elapsed_seconds and (
            TARGET_PROC_RE.search(comm) or TARGET_PROC_RE.search(args)
        ):
            flagged.append(
                {
                    "pid": pid,
                    "pcpu": cpu,
                    "etime": etime_s,
                    "elapsed_seconds": elapsed_s,
                    "comm": Path(comm).name,
                    "args": args[:160],
                }
            )
    return flagged


def _parse_porcelain_worktrees(porcelain: str) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    cur: dict[str, str] = {}
    for line in porcelain.splitlines():
        if not line.strip():
            if cur:
                items.append(cur)
                cur = {}
            continue
        key, _, val = line.partition(" ")
        cur[key] = val.strip()
    if cur:
        items.append(cur)
    return items


def inspect_repo_worktrees(repo: Path, *, base_branch: str = "master") -> dict[str, Any]:
    """Summarize total worktrees and clean zero-ahead prune candidates for one git repo."""
    summary: dict[str, Any] = {
        "repo": str(repo),
        "exists": repo.is_dir(),
        "total": 0,
        "prune_candidates": [],
        "error": None,
    }
    if not repo.is_dir():
        summary["error"] = "repo directory missing"
        return summary

    proc = subprocess.run(
        ["git", "-C", str(repo), "worktree", "list", "--porcelain"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        summary["error"] = proc.stderr.strip() or "git worktree list failed"
        return summary

    entries = _parse_porcelain_worktrees(proc.stdout)
    summary["total"] = len(entries)
    repo_resolved = repo.resolve()

    def _check_entry(entry: dict[str, str]) -> dict[str, str] | None:
        wt_path = Path(entry.get("worktree", ""))
        if not wt_path.is_dir() or wt_path.resolve() == repo_resolved:
            return None
        branch_ref = entry.get("branch", "")
        branch = branch_ref.removeprefix("refs/heads/") if branch_ref else "detached"
        if branch == base_branch:
            return None
        st = subprocess.run(
            ["git", "-C", str(wt_path), "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=False,
        )
        if st.returncode != 0 or st.stdout.strip():
            return None
        ahead = subprocess.run(
            ["git", "-C", str(repo), "rev-list", "--count", f"{base_branch}..{entry.get('HEAD', 'HEAD')}"],
            capture_output=True,
            text=True,
            check=False,
        )
        if ahead.returncode == 0 and ahead.stdout.strip().isdigit() and int(ahead.stdout.strip()) == 0:
            return {"path": str(wt_path), "branch": branch}
        return None

    if entries:
        with ThreadPoolExecutor(max_workers=min(12, len(entries))) as pool:
            for cand in pool.map(_check_entry, entries):
                if cand is not None:
                    summary["prune_candidates"].append(cand)
    return summary


def _fetch_json(url: str, timeout: float = 2.0) -> tuple[dict[str, Any] | None, str | None]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8")), None
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        return None, str(exc)


def _rom_hashes(rom_path: Path) -> dict[str, str]:
    if not rom_path.is_file():
        return {"sha256": "", "sha1": ""}
    h256 = hashlib.sha256()
    h1 = hashlib.sha1()
    with rom_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h256.update(chunk)
            h1.update(chunk)
    return {"sha256": h256.hexdigest(), "sha1": h1.hexdigest()}


def collect_services_and_rom_drift(
    *,
    bundle_dir: Path,
    board_url: str,
    gateway_url: str,
) -> dict[str, Any]:
    """Check :55260 review queue health and :8080 gateway ROM SHA-1 vs live bundle ROM."""
    live_rom = bundle_dir / "rom"
    hashes = _rom_hashes(live_rom)
    review_boards_dir = bundle_dir / ".workspace" / "yaze" / "review_boards"

    board_data, board_err = _fetch_json(board_url)
    review_summary: dict[str, Any] = {"reachable": board_err is None, "error": board_err}
    if board_data is not None:
        items = board_data.get("items") or []
        waiting_items = [it for it in items if isinstance(it, dict) and it.get("waiting")]
        missing_summary: list[str] = []
        stale_waiting: list[str] = []
        gate_unverified: list[str] = []
        for it in waiting_items:
            iid = str(it.get("id") or "")
            if not str(it.get("tldr") or "").strip() or not (it.get("changes") or []):
                missing_summary.append(iid)
            rom_diff = it.get("rom_diff") if isinstance(it.get("rom_diff"), dict) else {}
            if rom_diff.get("stale_vs_live"):
                stale_waiting.append(iid)
            bid = str(it.get("board_id") or "")
            if bid and (review_boards_dir / bid / "board.json").is_file():
                try:
                    bjson = json.loads((review_boards_dir / bid / "board.json").read_text(encoding="utf-8"))
                    fg = bjson.get("factory_gate") if isinstance(bjson.get("factory_gate"), dict) else {}
                    passed = bool(fg.get("passed"))
                    has_critic = bool(fg.get("visual_critic")) or not (bjson.get("media") or [])
                    if not (passed and (fg.get("strict") or has_critic)):
                        gate_unverified.append(iid)
                except (OSError, json.JSONDecodeError):
                    pass
        review_summary.update(
            {
                "total": board_data.get("total", len(items)),
                "waiting": board_data.get("waiting", len(waiting_items)),
                "waiting_missing_tldr_or_changes": missing_summary,
                "waiting_stale_vs_live": stale_waiting,
                "waiting_without_strict_gate": gate_unverified,
            }
        )

    gw_data, gw_err = _fetch_json(gateway_url)
    gw_summary: dict[str, Any] = {"reachable": gw_err is None, "error": gw_err}
    if gw_data is not None:
        gw_sha1 = str(gw_data.get("rom_sha1") or "").lower()
        live_sha1 = hashes["sha1"].lower()
        gw_summary.update(
            {
                "status": gw_data.get("status"),
                "gateway_rom_sha1": gw_sha1,
                "live_rom_sha1": live_sha1,
                "drifted": bool(gw_sha1 and live_sha1 and gw_sha1 != live_sha1),
            }
        )

    return {
        "live_bundle_rom": str(live_rom),
        "live_rom_sha256": hashes["sha256"],
        "live_rom_sha1": hashes["sha1"],
        "planning_board": review_summary,
        "yaze_gateway": gw_summary,
    }


def _extract_usage_buckets(raw: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Normalize either raw `agy -p /usage --output-format json` payload or bucket dict."""
    if not isinstance(raw, dict):
        return {}
    cmd_groups = ((raw.get("command") or {}).get("data") or {}).get("groups")
    if isinstance(cmd_groups, list):
        buckets: dict[str, dict[str, Any]] = {}
        for group in cmd_groups:
            if not isinstance(group, dict):
                continue
            gname = str(group.get("name") or "")
            for b in group.get("buckets") or []:
                if not isinstance(b, dict) or not b.get("id"):
                    continue
                buckets[str(b["id"])] = {
                    "remaining_fraction": b.get("remaining_fraction"),
                    "reset_time": b.get("reset_time"),
                    "disabled": bool(b.get("disabled", False)),
                    "group": gname,
                }
        return buckets
    if isinstance(raw.get("buckets"), dict):
        return {str(k): dict(v) for k, v in raw["buckets"].items() if isinstance(v, dict)}
    return {str(k): dict(v) for k, v in raw.items() if isinstance(v, dict) and "remaining_fraction" in v}


def fetch_agy_usage(timeout: float = 15.0) -> tuple[dict[str, dict[str, Any]] | None, str | None]:
    """Read live quota buckets via zero-token `agy -p /usage --output-format json`."""
    try:
        proc = subprocess.run(
            ["agy", "-p", "/usage", "--output-format", "json"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (subprocess.SubprocessError, OSError) as exc:
        return None, str(exc)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
        return None, err[:160]
    try:
        parsed = json.loads(proc.stdout)
    except (ValueError, json.JSONDecodeError) as exc:
        return None, f"invalid JSON: {exc}"
    buckets = _extract_usage_buckets(parsed)
    if not buckets:
        return None, "missing quota buckets in /usage response"
    return buckets, None


def _as_float(val: Any) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def classify_runway_band(
    buckets: dict[str, dict[str, Any]],
    state: dict[str, Any],
) -> tuple[str, str]:
    """Classify informational GREEN / AMBER / RED runway band (never blocks runs)."""
    g_week = _as_float((buckets.get("gemini-weekly") or {}).get("remaining_fraction"))
    g_5h = _as_float((buckets.get("gemini-5h") or {}).get("remaining_fraction"))
    credits_est = _as_float(state.get("credits_remaining_est"))
    amber_c = _as_float(state.get("credits_amber_threshold"))
    if amber_c is None:
        amber_c = 5000.0
    red_c = _as_float(state.get("credits_red_threshold"))
    if red_c is None:
        red_c = 2000.0

    if g_week is None and g_5h is None and credits_est is None:
        return (
            "UNKNOWN",
            "Quota/credit telemetry unavailable; run agy_dispatch.py --quota.",
        )

    if (
        (g_5h is not None and g_5h <= 0.10)
        or (credits_est is not None and credits_est <= red_c)
        or (
            g_week is not None
            and g_week <= 0.05
            and credits_est is not None
            and credits_est <= amber_c
        )
    ):
        return (
            "RED",
            "Graceful wind-down: commit WIP on agy/* branch, write LANDING_PACKET.md, and update LANDING_MANIFEST.md so nothing is lost.",
        )

    if (
        (g_week is not None and g_week <= 0.20)
        or (g_5h is not None and g_5h <= 0.25)
        or (credits_est is not None and credits_est <= amber_c)
    ):
        return (
            "AMBER",
            "Low quota runway: prefer Orchestrator/Argon/Hydrogen, avoid net-new speculative branches, checkpoint WIP and update LANDING_MANIFEST.md.",
        )

    return ("GREEN", "Expand freely; keep branches clean.")


def collect_runway(
    *,
    runway_state_file: Path = DEFAULT_RUNWAY_STATE_FILE,
    usage_data: dict[str, Any] | None = None,
    include_quota: bool = True,
) -> dict[str, Any]:
    """Combine live agy /usage buckets with AFS credit/mode runway state."""
    state: dict[str, Any] = {}
    if runway_state_file.is_file():
        try:
            loaded = json.loads(runway_state_file.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                state = loaded
        except (OSError, json.JSONDecodeError):
            state = {}

    buckets: dict[str, dict[str, Any]] = {}
    usage_err: str | None = None
    if usage_data is not None:
        buckets = _extract_usage_buckets(usage_data)
        if not buckets:
            usage_err = "no buckets in usage_data"
    elif include_quota:
        fetched, usage_err = fetch_agy_usage()
        if fetched is not None:
            buckets = fetched
    else:
        usage_err = "quota probe skipped (--no-quota)"

    band, advisory = classify_runway_band(buckets, state)
    return {
        "mode": str(state.get("mode") or "expand"),
        "band": band,
        "advisory": advisory,
        "credits_pool": state.get("credits_pool"),
        "credits_remaining_est": state.get("credits_remaining_est"),
        "usage_available": bool(buckets),
        "usage_error": usage_err,
        "buckets": buckets,
        "state_path": str(runway_state_file),
    }


def collect_mesen_queue(queue_fn: Any = None) -> dict[str, Any]:
    """Mesen lane holders and waiting line from heavy_lock.queue_status("mesen").

    A holder is overdue when its lock record has expired, or when it has held the
    lane longer than the run cap plus MESEN_OVERDUE_GRACE_S (records written by
    `native_session run` carry no expiry).
    """
    if queue_fn is None:
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import heavy_lock  # noqa: PLC0415
            queue_fn = heavy_lock.queue_status
        except Exception as exc:  # noqa: BLE001
            return {"available": False, "error": f"heavy_lock import failed: {exc}",
                    "holders": [], "queue": [], "queue_length": 0, "overdue": []}
    try:
        q = queue_fn("mesen")
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "error": f"queue_status failed: {exc}",
                "holders": [], "queue": [], "queue_length": 0, "overdue": []}
    cap = q.get("run_cap_s")
    holders = []
    for h in q.get("holders") or []:
        held = h.get("held_s")
        over_cap = cap is not None and held is not None and held > cap + MESEN_OVERDUE_GRACE_S
        holders.append({**h, "overdue": bool(h.get("overdue")) or over_cap})
    line = list(q.get("queue") or [])
    return {
        "available": True,
        "mode": q.get("mode"),
        "capacity": q.get("capacity"),
        "run_cap_s": cap,
        "holders": holders,
        "queue": line,
        "queue_length": len(line),
        "overdue": [h for h in holders if h["overdue"]],
    }


def collect_lakesnes_queue(queue_fn: Any = None) -> dict[str, Any]:
    """LakeSnes lane holders and waiting line from heavy_lock.queue_status("lakesnes")."""
    if queue_fn is None:
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import heavy_lock  # noqa: PLC0415
            queue_fn = heavy_lock.queue_status
        except Exception as exc:  # noqa: BLE001
            return {"available": False, "error": f"heavy_lock import failed: {exc}",
                    "holders": [], "queue": [], "queue_length": 0}
    try:
        q = queue_fn("lakesnes")
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "error": f"queue_status failed: {exc}",
                "holders": [], "queue": [], "queue_length": 0}
    holders = list(q.get("holders") or [])
    line = list(q.get("queue") or [])
    return {
        "available": True,
        "mode": q.get("mode"),
        "capacity": q.get("capacity"),
        "holders": holders,
        "queue": line,
        "queue_length": len(line),
    }


def _load_run_monitor():
    mod = sys.modules.get("run_monitor")
    if mod is not None and hasattr(mod, "collect_monitor_data"):
        return mod
    rm_path = Path(__file__).resolve().with_name("run_monitor.py")
    spec = importlib.util.spec_from_file_location("run_monitor", rm_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {rm_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["run_monitor"] = mod
    spec.loader.exec_module(mod)
    return mod


def collect_run_stalls(
    *,
    sessions_dir: Path = DEFAULT_NATIVE_SESSIONS_DIR,
    now: datetime | None = None,
    no_progress_warn_s: float = RUN_NO_PROGRESS_WARN_S,
    death_count_warn: int = RUN_DEATH_COUNT_WARN,
    queue_wait_warn_s: float = RUN_QUEUE_WAIT_WARN_S,
    hours: float = 24.0,
    pid_alive_fn: Any = None,
) -> dict[str, Any]:
    """Evaluate active native/LakeSnes runs against stall, repeated-death, and queue-wait rules."""
    try:
        rm = _load_run_monitor()
    except Exception as exc:  # noqa: BLE001
        return {
            "available": False,
            "error": f"run_monitor import failed: {exc}",
            "active_runs": 0,
            "no_progress_stalls": [],
            "repeated_deaths": [],
            "long_queue_waits": [],
            "warnings": [],
        }

    kwargs: dict[str, Any] = {
        "sessions_dir": sessions_dir,
        "hours": hours,
        "now": now,
        "no_progress_warn_s": no_progress_warn_s,
        "death_count_warn": death_count_warn,
        "queue_wait_warn_s": queue_wait_warn_s,
    }
    if pid_alive_fn is not None:
        kwargs["pid_alive_fn"] = pid_alive_fn

    try:
        data = rm.collect_monitor_data(**kwargs)
    except Exception as exc:  # noqa: BLE001
        return {
            "available": False,
            "error": f"run_monitor failed: {exc}",
            "active_runs": 0,
            "no_progress_stalls": [],
            "repeated_deaths": [],
            "long_queue_waits": [],
            "warnings": [],
        }

    no_progress_stalls: list[dict[str, Any]] = []
    repeated_deaths: list[dict[str, Any]] = []
    long_queue_waits: list[dict[str, Any]] = []
    warnings: list[str] = []

    for r in data.get("active_runs") or []:
        rid = str(r.get("id") or "")
        owner = str(r.get("owner") or "unknown")
        lane = str(r.get("lane") or "mesen")
        state = str(r.get("shown_state") or "")
        no_prog = float(r.get("no_progress_s") or 0.0)
        deaths = int(r.get("death_count") or 0)
        qwait = float(r.get("queue_wait_s") or 0.0)

        if state == "running" and no_prog > no_progress_warn_s:
            entry = {
                "id": rid,
                "owner": owner,
                "lane": lane,
                "no_progress_s": round(no_prog, 1),
                "current_room": r.get("current_room"),
            }
            no_progress_stalls.append(entry)
            warnings.append(
                f"run {rid} ({owner}/{lane}) has no progress for {int(no_prog)}s (>{int(no_progress_warn_s)}s)"
            )

        if deaths >= death_count_warn:
            entry = {
                "id": rid,
                "owner": owner,
                "lane": lane,
                "death_count": deaths,
                "current_room": r.get("current_room"),
            }
            repeated_deaths.append(entry)
            warnings.append(
                f"run {rid} ({owner}/{lane}) hit 0 HP {deaths} times (>={death_count_warn})"
            )

        if state == "waiting" and qwait > queue_wait_warn_s:
            entry = {
                "id": rid,
                "owner": owner,
                "lane": lane,
                "queue_wait_s": round(qwait, 1),
            }
            long_queue_waits.append(entry)
            warnings.append(
                f"run {rid} ({owner}/{lane}) waited {int(qwait)}s in queue (>{int(queue_wait_warn_s)}s)"
            )

    return {
        "available": True,
        "sessions_dir": str(sessions_dir),
        "active_runs": len(data.get("active_runs") or []),
        "no_progress_stalls": no_progress_stalls,
        "repeated_deaths": repeated_deaths,
        "long_queue_waits": long_queue_waits,
        "warnings": warnings,
    }


def collect_swarm_health(
    *,
    oos_repo: Path = DEFAULT_OOS_REPO,
    yaze_repo: Path = DEFAULT_YAZE_REPO,
    bundle_dir: Path = DEFAULT_BUNDLE,
    leases_file: Path = DEFAULT_LEASES_FILE,
    build_mode_file: Path = DEFAULT_BUILD_MODE_FILE,
    runway_state_file: Path = DEFAULT_RUNWAY_STATE_FILE,
    codex_sessions_dir: Path = DEFAULT_CODEX_SESSIONS_DIR,
    brain_dir: Path = DEFAULT_BRAIN_DIR,
    native_sessions_dir: Path = DEFAULT_NATIVE_SESSIONS_DIR,
    now: datetime | None = None,
    board_url: str = DEFAULT_BOARD_URL,
    gateway_url: str = DEFAULT_GATEWAY_URL,
    ps_output: str | None = None,
    usage_data: dict[str, Any] | None = None,
    include_quota: bool = False,
    mesen_queue: dict[str, Any] | None = None,
    lakesnes_queue: dict[str, Any] | None = None,
    run_stalls: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble the complete read-only swarm health snapshot."""
    leases = collect_lane_leases(leases_file, now=now)
    locks = collect_heavy_locks(build_mode_file)
    mq = mesen_queue if mesen_queue is not None else collect_mesen_queue()
    lq = lakesnes_queue if lakesnes_queue is not None else collect_lakesnes_queue()
    rs = run_stalls if run_stalls is not None else collect_run_stalls(
        sessions_dir=native_sessions_dir, now=now
    )
    runaways = detect_runaway_processes(ps_output)
    worktrees = {
        "oos": inspect_repo_worktrees(oos_repo),
        "yaze": inspect_repo_worktrees(yaze_repo),
    }
    services = collect_services_and_rom_drift(
        bundle_dir=bundle_dir,
        board_url=board_url,
        gateway_url=gateway_url,
    )
    runway = collect_runway(
        runway_state_file=runway_state_file,
        usage_data=usage_data,
        include_quota=include_quota,
    )
    session_hygiene = collect_session_hygiene(
        codex_sessions_dir=codex_sessions_dir,
        brain_dir=brain_dir,
        now=now,
    )

    warnings: list[str] = []
    if locks["stale_total"] > 0:
        warnings.append(f"{locks['stale_total']} stale lock slot(s)")
    for h in mq["overdue"]:
        warnings.append(
            f"mesen holder {h.get('owner')} overdue (held {h.get('held_s')}s, cap {mq.get('run_cap_s')}s): "
            f"{h.get('purpose')}"
        )
    if runaways:
        pids = ", ".join(f"{r['comm']}:{r['pid']}({r['pcpu']}%/{r['etime']})" for r in runaways)
        warnings.append(f"runaway CPU process(es): {pids}")
    for key in ("oos", "yaze"):
        cands = worktrees[key]["prune_candidates"]
        if cands:
            warnings.append(f"{key} has {len(cands)} clean 0-ahead worktree prune candidate(s)")
    pb = services["planning_board"]
    if pb.get("waiting_stale_vs_live"):
        warnings.append(f"waiting review item(s) stale vs live: {', '.join(pb['waiting_stale_vs_live'])}")
    if pb.get("waiting_without_strict_gate"):
        warnings.append(
            f"waiting board(s) without strict factory_gate: {', '.join(pb['waiting_without_strict_gate'])}"
        )
    gw = services["yaze_gateway"]
    if gw.get("drifted"):
        warnings.append(
            f"gateway :8080 rom_sha1 {gw['gateway_rom_sha1'][:8]} != live bundle {gw['live_rom_sha1'][:8]}"
        )
    for item in session_hygiene["codex_high_compaction"]:
        warnings.append(
            f"codex session {item['short_id']} reached {item['compactions']} compactions (>={CODEX_COMPACTION_WARN})"
        )
    for item in session_hygiene["silent_liaisons"]:
        warnings.append(
            f"active swarm {item['swarm_title']} {item['member']} silent {item['silent_minutes']}m (>{LIAISON_SILENT_MINUTES}m)"
        )
    for w in rs.get("warnings") or []:
        warnings.append(w)

    return {
        "schema": "oos.swarm_health.v1",
        "generated_at": (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "healthy": len(warnings) == 0,
        "warnings": warnings,
        "leases": leases,
        "heavy_locks": locks,
        "mesen_queue": mq,
        "lakesnes_queue": lq,
        "run_stalls": rs,
        "runaway_processes": runaways,
        "worktrees": worktrees,
        "services": services,
        "runway": runway,
        "session_hygiene": session_hygiene,
    }


def _fmt_pct(bucket: dict[str, Any] | None) -> str:
    if not isinstance(bucket, dict) or bucket.get("remaining_fraction") is None:
        return "?"
    return f"{float(bucket['remaining_fraction']):.1%}"


def _render_mesen_queue(mq: dict[str, Any] | None) -> str:
    if not isinstance(mq, dict):
        return "  MesenQueue: n/a"
    if not mq.get("available"):
        return f"  MesenQueue: unavailable ({mq.get('error')})"
    holders = mq.get("holders") or []
    who = ", ".join(f"{h.get('owner')} {h.get('held_s')}s" + (" OVERDUE" if h.get("overdue") else "")
                    for h in holders) or "none"
    nxt = ""
    if mq.get("queue"):
        nxt = " next=" + ", ".join(str(t.get("owner")) for t in mq["queue"][:3])
    return (f"  MesenQueue: cap={mq.get('run_cap_s')}s holders={len(holders)} ({who}) "
            f"line={mq.get('queue_length', 0)} overdue={len(mq.get('overdue') or [])}{nxt}")


def _render_lakesnes_queue(locks: dict[str, Any], lq: dict[str, Any] | None) -> str:
    if isinstance(lq, dict) and lq.get("available"):
        holders = lq.get("holders") or []
        cap = lq.get("capacity") or len((locks.get("lanes") or {}).get("lakesnes", {}).get("slots") or []) or 6
        who = ", ".join(f"{h.get('owner')} {h.get('held_s')}s" for h in holders) or "none"
        nxt = ""
        if lq.get("queue"):
            nxt = " next=" + ", ".join(str(t.get("owner")) for t in lq["queue"][:3])
        return f"  LakeSnesQueue: capacity={cap} holders={len(holders)} ({who}) line={lq.get('queue_length', 0)}{nxt}"
    lane = (locks.get("lanes") or {}).get("lakesnes") or {}
    slots = lane.get("slots") or []
    return f"  LakeSnesQueue: capacity={len(slots) or 6} holders={lane.get('held', 0)} stale={lane.get('stale', 0)}"


def render_text(snapshot: dict[str, Any]) -> str:
    """Render a concise human-readable swarm health report."""
    leases = snapshot["leases"]
    locks = snapshot["heavy_locks"]
    runaways = snapshot["runaway_processes"]
    wt = snapshot["worktrees"]
    svc = snapshot["services"]
    pb = svc["planning_board"]
    gw = svc["yaze_gateway"]
    rw = snapshot.get("runway")

    lines = [
        f"[SwarmHealth] generated_at={snapshot['generated_at']} healthy={snapshot['healthy']} warnings={len(snapshot['warnings'])}",
        f"  Leases: active={len(leases['active'])} expired={leases['expired_count']} ({leases['path']})",
        f"  HeavyLocks: mode={locks['mode']} held={locks['held_total']} stale={locks['stale_total']}",
        _render_mesen_queue(snapshot.get("mesen_queue")),
        _render_lakesnes_queue(locks, snapshot.get("lakesnes_queue")),
        f"  RunawayCPU (>=80% & >=30m): {len(runaways)}",
        (
            f"  Worktrees: oos={wt['oos']['total']} (prune_cand={len(wt['oos']['prune_candidates'])}) | "
            f"yaze={wt['yaze']['total']} (prune_cand={len(wt['yaze']['prune_candidates'])})"
        ),
        (
            f"  PlanningBoard (:55260): reachable={pb['reachable']}"
            + (
                f" total={pb.get('total')} waiting={pb.get('waiting')} "
                f"stale_waiting={len(pb.get('waiting_stale_vs_live') or [])} "
                f"non_strict={len(pb.get('waiting_without_strict_gate') or [])}"
                if pb["reachable"]
                else f" err={pb.get('error')}"
            )
        ),
        (
            f"  YazeGateway (:8080): reachable={gw['reachable']} live_sha1={svc['live_rom_sha1'][:12]}"
            + (
                f" gw_sha1={str(gw.get('gateway_rom_sha1') or '')[:12]} drifted={gw.get('drifted')}"
                if gw["reachable"]
                else f" err={gw.get('error')}"
            )
        ),
    ]
    if isinstance(rw, dict):
        bk = rw.get("buckets") or {}
        c_est = rw.get("credits_remaining_est")
        c_pool = rw.get("credits_pool")
        credits_desc = f"{c_est}/{c_pool}" if c_est is not None and c_pool is not None else "?"
        lines.append(
            f"  Runway: band={rw.get('band')} mode={rw.get('mode')} "
            f"gemini_weekly={_fmt_pct(bk.get('gemini-weekly'))} "
            f"gemini_5h={_fmt_pct(bk.get('gemini-5h'))} "
            f"3p_weekly={_fmt_pct(bk.get('3p-weekly'))} "
            f"credits={credits_desc}"
        )
        if rw.get("band") in ("AMBER", "RED"):
            lines.append(f"  RunwayAdvisory: {rw.get('advisory')}")
    hyg = snapshot.get("session_hygiene")
    if isinstance(hyg, dict):
        lines.append(
            f"  SessionHygiene: codex={hyg.get('codex_sessions_scanned', 0)} "
            f"compactions>={CODEX_COMPACTION_WARN}={len(hyg.get('codex_high_compaction') or [])} "
            f"active_swarms={hyg.get('active_swarms', 0)} "
            f"silent_liaisons={len(hyg.get('silent_liaisons') or [])} "
            f"bloated>{TRANSCRIPT_BLOAT_MB:g}MB={len(hyg.get('bloated_transcripts') or [])} "
            f"claude>={CLAUDE_PARALLEL_ADVISORY}_no_flash={len(hyg.get('claude_heavy_swarms') or [])}"
        )
        for adv in hyg.get("advisories") or []:
            lines.append(f"  SessionAdvisory: {adv}")
    rs = snapshot.get("run_stalls")
    if isinstance(rs, dict) and rs.get("available"):
        lines.append(
            f"  RunStalls: active={rs.get('active_runs', 0)} "
            f"no_progress>{RUN_NO_PROGRESS_WARN_S}s={len(rs.get('no_progress_stalls') or [])} "
            f"deaths>={RUN_DEATH_COUNT_WARN}={len(rs.get('repeated_deaths') or [])} "
            f"queue_wait>{RUN_QUEUE_WAIT_WARN_S}s={len(rs.get('long_queue_waits') or [])}"
        )
    for w in snapshot["warnings"]:
        lines.append(f"  WARN: {w}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Emit structured JSON report.")
    parser.add_argument("--strict", action="store_true", help="Exit 1 when any warnings are present.")
    parser.add_argument("--oos-repo", type=Path, default=DEFAULT_OOS_REPO)
    parser.add_argument("--yaze-repo", type=Path, default=DEFAULT_YAZE_REPO)
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE)
    parser.add_argument("--leases-file", type=Path, default=Path(os.environ.get("OOS_LANE_LEASES", str(DEFAULT_LEASES_FILE))).expanduser())
    parser.add_argument("--build-mode-file", type=Path, default=Path(os.environ.get("OOS_BUILD_MODE_FILE", str(DEFAULT_BUILD_MODE_FILE))).expanduser())
    parser.add_argument("--runway-state", type=Path, default=Path(os.environ.get("OOS_RUNWAY_STATE_FILE", str(DEFAULT_RUNWAY_STATE_FILE))).expanduser())
    parser.add_argument("--codex-sessions-dir", type=Path, default=DEFAULT_CODEX_SESSIONS_DIR)
    parser.add_argument("--brain-dir", type=Path, default=DEFAULT_BRAIN_DIR)
    parser.add_argument(
        "--native-sessions-dir",
        type=Path,
        default=Path(os.environ.get("OOS_NATIVE_SESSIONS_DIR", str(DEFAULT_NATIVE_SESSIONS_DIR))).expanduser(),
    )
    parser.add_argument("--no-quota", action="store_true", help="Skip live `agy -p /usage` quota probe.")
    parser.add_argument("--board-url", default=DEFAULT_BOARD_URL)
    parser.add_argument("--gateway-url", default=DEFAULT_GATEWAY_URL)
    args = parser.parse_args(argv)

    snapshot = collect_swarm_health(
        oos_repo=args.oos_repo.expanduser(),
        yaze_repo=args.yaze_repo.expanduser(),
        bundle_dir=args.bundle.expanduser(),
        leases_file=args.leases_file.expanduser(),
        build_mode_file=args.build_mode_file.expanduser(),
        runway_state_file=args.runway_state.expanduser(),
        codex_sessions_dir=args.codex_sessions_dir.expanduser(),
        brain_dir=args.brain_dir.expanduser(),
        native_sessions_dir=args.native_sessions_dir.expanduser(),
        board_url=args.board_url,
        gateway_url=args.gateway_url,
        include_quota=not args.no_quota,
    )
    if args.json:
        print(json.dumps(snapshot, indent=2))
    else:
        print(render_text(snapshot))
    if args.strict and snapshot["warnings"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
