#!/usr/bin/env python3
"""Safe, dry-run-by-default daily storage guard for pre-authorized disposable items.

Policy: ~/src/docs/guides/ai-coder/AGENT_STORAGE_HYGIENE.md
Scope (ONLY these 3 pre-authorized disposable categories):
  1. Dead >=168h (7d, by max(mtime, ctime)) `/private/tmp/claude-501/s/<dir>`
     directories with 0 open files, 0 active process references (including
     `/tmp` alias), 0 registered git worktrees, and 0 protected artifacts
     (`.git`, `*.git`, ROMs/saves/savestates/patches/archives/recordings,
     `.yazeproj`/`.yaze` and `.bak`/`.gz` variants, or symlinks).
     On `--apply`, eligible dirs are atomically quarantined into
     `<root>/.guard-quarantine/` (re-verified and restored on TOCTOU fail)
     and only purged after >=168h in quarantine.
  2. Expired `~/.local/yaze/<channel>/releases/<dir>` beyond the newest 3
     (always protecting `current`, `previous`, and any release used by a live
     process or with open files).
  3. Invokes `~/src/scripts/agent-storage-reaper apply --merged` when internal disk
     free space is below 150 GiB (pass `--reaper-threshold-gib 0` to disable).

Dry-run by default: pass `--apply` to perform quarantine/removals/reaper invocation.
Never deletes ROMs, saves, recordings, archives, worktrees, session history, or symlink targets.

Usage:
  python3 Scripts/Agents/daily_storage_guard.py --dry-run
  python3 Scripts/Agents/daily_storage_guard.py --dry-run --json
  python3 Scripts/Agents/daily_storage_guard.py --apply --receipt-dir ~/.local/state/storage-cleanup/daily-guard
  python3 Scripts/Agents/daily_storage_guard.py --print-plist
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import plistlib
import shutil
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
DEFAULT_CLAUDE_TMP_ROOT = Path("/private/tmp/claude-501/s")
DEFAULT_YAZE_ROOT = HOME / ".local/yaze"
DEFAULT_REAPER = HOME / "src/scripts/agent-storage-reaper"
DEFAULT_DISK_PATH = Path("/System/Volumes/Data")
DEFAULT_TMP_MIN_AGE_HOURS = 168.0
DEFAULT_QUARANTINE_RETENTION_HOURS = 168.0
QUARANTINE_DIR_NAME = ".guard-quarantine"
DEFAULT_KEEP_YAZE_RELEASES = 3
DEFAULT_REAPER_THRESHOLD_GIB = 150.0
LAUNCHD_LABEL = "org.scawful.oracle.daily-storage-guard"
DEFAULT_PINNED_SCRIPT = HOME / ".local/share/oracle-storage-guard/current/daily_storage_guard.py"
PROTECTED_EXACT_NAMES = frozenset({".git"})
PROTECTED_SUFFIXES = (
    ".git",
    ".sfc",
    ".smc",
    ".srm",
    ".mss",
    ".yazeproj",
    ".yaze",
    ".bps",
    ".ips",
    ".sav",
    ".mst",
    ".state",
    ".zip",
    ".7z",
    ".gz",
    ".mp4",
    ".avi",
    ".wav",
    ".mkv",
)
PROTECTED_TOKENS = (
    ".git.",
    ".sfc.",
    ".smc.",
    ".srm.",
    ".mss.",
    ".yazeproj.",
    ".yaze.",
    ".bps.",
    ".ips.",
    ".sav.",
    ".mst.",
    ".state.",
)
DEFAULT_SCAN_MAX_ENTRIES = 50_000
DEFAULT_WORKTREE_REPOS = (
    HOME / "src/hobby/oracle-of-secrets",
    HOME / "src/hobby/yaze",
    HOME / "src/hobby/mesen2-oos",
    HOME / "src/lab/relay",
    HOME / "src/runtime/afs",
    HOME / "src/lab/afs-scawful",
)


def disk_free_gib(path: Path | None = None) -> float:
    target = path if path is not None else (DEFAULT_DISK_PATH if DEFAULT_DISK_PATH.exists() else Path("/"))
    return shutil.disk_usage(target).free / (1024 ** 3)


def dir_size_kib(path: Path) -> int:
    try:
        out = subprocess.check_output(["/usr/bin/du", "-sk", str(path)], text=True, timeout=30)
        return int(out.split()[0])
    except Exception:
        return 0


def _protected_marker(name: str) -> str | None:
    low = name.lower()
    if low in PROTECTED_EXACT_NAMES:
        return low
    for suffix in PROTECTED_SUFFIXES:
        if low.endswith(suffix):
            return suffix
    for token in PROTECTED_TOKENS:
        if token in low:
            return token
    return None


def _stat_timestamp(st: os.stat_result, *, include_ctime: bool = True) -> float:
    return max(st.st_mtime, st.st_ctime) if include_ctime else st.st_mtime


def inspect_claude_tmp_dir(
    path: Path,
    max_entries: int = DEFAULT_SCAN_MAX_ENTRIES,
    *,
    include_root_ctime: bool = True,
) -> tuple[float | None, str | None]:
    """Full recursive inspection of a candidate tmp dir (no symlink traversal, fail closed).

    Returns `(newest_ts, None)` (using `max(st_mtime, st_ctime)` so backdated
    `cp -p`/`tar -x`/`touch` files cannot look stale) only if the entire subtree
    was scanned without errors, entry-cap truncation, symlinks, or protected content.
    """
    try:
        newest = _stat_timestamp(path.lstat(), include_ctime=include_root_ctime)
    except OSError as exc:
        return None, f"stat_error:{exc}"

    seen = 0
    walk_errors: list[str] = []

    def _on_error(exc: OSError) -> None:
        walk_errors.append(str(exc))

    for cur_str, subdirs, filenames in os.walk(path, topdown=True, onerror=_on_error, followlinks=False):
        if walk_errors:
            return None, f"scan_error:{walk_errors[0]}"
        cur = Path(cur_str)
        # Check directory itself (except root already lstat'd above)
        if cur != path:
            try:
                st = cur.lstat()
            except OSError as exc:
                return None, f"scan_error:{exc}"
            ts = _stat_timestamp(st)
            if ts > newest:
                newest = ts
        for name in list(subdirs) + list(filenames):
            seen += 1
            if seen > max_entries:
                return None, f"scan_cap_exceeded:{max_entries}"
            child = cur / name
            try:
                rel = str(child.relative_to(path))
            except ValueError:
                rel = name
            marker = _protected_marker(name)
            if marker is not None:
                return None, f"protected_content:{marker}:{rel}"
            try:
                st = child.lstat()
            except OSError as exc:
                return None, f"scan_error:{exc}"
            if child.is_symlink():
                return None, f"contains_symlink:{rel}"
            ts = _stat_timestamp(st)
            if ts > newest:
                newest = ts

    if walk_errors:
        return None, f"scan_error:{walk_errors[0]}"
    return newest, None


def registered_worktree_paths(repos: tuple[Path, ...] = DEFAULT_WORKTREE_REPOS) -> set[Path] | None:
    """Return resolved paths of all registered git worktrees across known repos, or None on error."""
    paths: set[Path] = set()
    for repo in repos:
        if not repo.exists():
            continue
        if not (repo / ".git").exists():
            continue
        try:
            p = subprocess.run(
                ["git", "-C", str(repo), "worktree", "list", "--porcelain"],
                capture_output=True,
                text=True,
                timeout=30,
            )
        except Exception:
            return None
        if p.returncode != 0:
            return None
        for line in p.stdout.splitlines():
            if line.startswith("worktree "):
                raw_wt = line[len("worktree "):].strip()
                if raw_wt:
                    wt_path = Path(raw_wt)
                    try:
                        paths.add(wt_path.resolve())
                    except OSError:
                        paths.add(wt_path)
    return paths


def _overlaps_worktree(candidate_resolved: Path, worktrees: set[Path]) -> Path | None:
    """Return a registered worktree path if it equals, is inside, or contains `candidate_resolved`."""
    for wt in worktrees:
        if wt == candidate_resolved:
            return wt
        try:
            wt.relative_to(candidate_resolved)
            return wt
        except ValueError:
            pass
        try:
            candidate_resolved.relative_to(wt)
            return wt
        except ValueError:
            pass
    return None


def _path_aliases(candidate: Path) -> set[str]:
    """Return raw, resolved, and macOS `/tmp` <-> `/private/tmp` aliases for `candidate`."""
    raw = str(candidate)
    try:
        resolved = str(candidate.resolve())
    except OSError:
        resolved = raw
    aliases = {raw, resolved}
    for item in list(aliases):
        if item == "/private/tmp" or item.startswith("/private/tmp/"):
            aliases.add(item[len("/private"):])
        elif item == "/tmp" or item.startswith("/tmp/"):
            aliases.add("/private" + item)
    return aliases


def _path_in_running_commands(candidate: Path, procs: list[str]) -> bool:
    needles = _path_aliases(candidate)
    for cmd in procs:
        if any(needle in cmd for needle in needles):
            return True
    return False


def open_paths_for_user(uid: int | None = None) -> set[str] | None:
    """Return set of open file/cwd paths for current user via lsof, or None on error (fail closed)."""
    uid = os.getuid() if uid is None else uid
    try:
        p = subprocess.run(
            ["/usr/sbin/lsof", "-u", str(uid), "-Fn", "-n", "-P", "-w"],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except Exception:
        return None
    # A live process always has open files, so rc != 0 or empty stdout means lsof could not inspect safely.
    if p.returncode != 0 or not p.stdout.strip():
        return None
    paths: set[str] = set()
    for line in p.stdout.splitlines():
        if line.startswith("n/"):
            paths.add(line[1:])
    return paths


def dir_has_open_files(path: Path) -> bool | None:
    """Per-directory lsof recheck before deletion. Returns True=busy, False=0 open files, None=unknown."""
    try:
        p = subprocess.run(
            ["/usr/sbin/lsof", "-Fn", "-n", "-P", "-w", "+D", str(path)],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except Exception:
        return None
    if p.returncode == 0:
        return True
    if p.returncode == 1 and not p.stdout.strip():
        return False
    return None


def running_commands() -> list[str] | None:
    """Return running process command lines, or None if ps fails (fail closed)."""
    try:
        p = subprocess.run(["/bin/ps", "-ax", "-o", "command="], capture_output=True, text=True, timeout=30)
    except Exception:
        return None
    if p.returncode != 0:
        return None
    return [line for line in p.stdout.splitlines() if line.strip()]


def _path_is_busy(candidate: Path, open_paths: set[str]) -> bool:
    aliases = _path_aliases(candidate)
    prefixes = tuple(a + "/" for a in aliases)
    for op in open_paths:
        if op in aliases or op.startswith(prefixes):
            return True
    return False


def scan_claude_tmp(
    root: Path = DEFAULT_CLAUDE_TMP_ROOT,
    min_age_hours: float = DEFAULT_TMP_MIN_AGE_HOURS,
    apply: bool = False,
    now_ts: float | None = None,
    open_paths_fn=open_paths_for_user,
    recheck_dir_fn=dir_has_open_files,
    ps_fn=running_commands,
    worktree_paths_fn=registered_worktree_paths,
    max_entries: int = DEFAULT_SCAN_MAX_ENTRIES,
    quarantine_retention_hours: float = DEFAULT_QUARANTINE_RETENTION_HOURS,
) -> dict:
    """Scan (and optionally quarantine/purge) dead >=168h `/private/tmp/claude-501/s/*` dirs safely.

    Fails closed if lsof, ps, or git worktree inspection is unavailable.
    Never removes dirs overlapping any registered git worktree or containing
    `.git`, `*.git`, ROMs, saves, savestates, patches, archives, recordings,
    `.yazeproj`/`.yaze` variants, or symlinks.
    On `--apply`, live candidates are atomically renamed into `<root>/.guard-quarantine/`,
    re-verified (restored immediately if anything protected/busy appeared), and only
    purged once they have aged >=`quarantine_retention_hours` in quarantine.
    """
    now = time.time() if now_ts is None else float(now_ts)
    result: dict = {
        "root": str(root),
        "min_age_hours": min_age_hours,
        "quarantine_retention_hours": quarantine_retention_hours,
        "candidates": [],
        "quarantined": [],
        "quarantine_purge_candidates": [],
        "removed": [],
        "skipped": [],
        "reclaimed_kib": 0,
        "status": "ok",
    }
    if not root.exists():
        result["status"] = "absent"
        return result
    if root.is_symlink() or not root.is_dir():
        result["status"] = "rejected_not_real_dir"
        return result
    resolved_root = root.resolve()

    open_paths = open_paths_fn()
    if open_paths is None:
        result["status"] = "fail_closed_lsof_unavailable"
        return result
    procs = ps_fn()
    if procs is None:
        result["status"] = "fail_closed_ps_unavailable"
        return result
    worktrees = worktree_paths_fn()
    if worktrees is None:
        result["status"] = "fail_closed_worktree_list_unavailable"
        return result

    quarantine_root = root / QUARANTINE_DIR_NAME
    stamp = dt.datetime.fromtimestamp(now, tz=dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    just_quarantined: set[Path] = set()

    # Phase 1: Scan top-level session directories (quarantine instead of immediate rmtree).
    for entry in sorted(root.iterdir()):
        if entry.name == QUARANTINE_DIR_NAME:
            continue
        if entry.is_symlink() or not entry.is_dir():
            result["skipped"].append({"path": str(entry), "reason": "not_real_dir"})
            continue
        try:
            entry_resolved = entry.resolve()
        except OSError as exc:
            result["skipped"].append({"path": str(entry), "reason": f"resolve_error:{exc}"})
            continue
        if entry_resolved.parent != resolved_root:
            result["skipped"].append({"path": str(entry), "reason": "escapes_root"})
            continue
        overlap_wt = _overlaps_worktree(entry_resolved, worktrees)
        if overlap_wt is not None:
            result["skipped"].append({"path": str(entry), "reason": f"registered_worktree:{overlap_wt}"})
            continue
        if _path_is_busy(entry, open_paths):
            result["skipped"].append({"path": str(entry), "reason": "open_files"})
            continue
        if _path_in_running_commands(entry, procs):
            result["skipped"].append({"path": str(entry), "reason": "active_process"})
            continue
        newest_ts, reject_reason = inspect_claude_tmp_dir(entry, max_entries=max_entries)
        if reject_reason is not None or newest_ts is None:
            result["skipped"].append({"path": str(entry), "reason": reject_reason or "inspect_failed"})
            continue
        age_h = (now - newest_ts) / 3600.0
        if age_h < min_age_hours:
            continue
        kib = dir_size_kib(entry)
        item = {"path": str(entry), "age_hours": round(age_h, 2), "kib": kib}
        if not apply:
            item["action"] = "would_quarantine"
            result["candidates"].append(item)
            continue
        # Recheck right before quarantine rename: fail closed on busy, active proc, protected content, or unknown.
        busy = recheck_dir_fn(entry)
        if busy is not False:
            item["reason"] = "busy_on_recheck" if busy is True else "lsof_recheck_failed"
            result["skipped"].append(item)
            continue
        recheck_procs = ps_fn()
        if recheck_procs is None or _path_in_running_commands(entry, recheck_procs):
            item["reason"] = "ps_recheck_failed" if recheck_procs is None else "active_process_on_recheck"
            result["skipped"].append(item)
            continue
        if entry.is_symlink() or not entry.is_dir() or entry.resolve().parent != resolved_root:
            item["reason"] = "changed_before_quarantine"
            result["skipped"].append(item)
            continue
        recheck_ts, recheck_reject = inspect_claude_tmp_dir(entry, max_entries=max_entries)
        if recheck_reject is not None or recheck_ts is None or ((now - recheck_ts) / 3600.0) < min_age_hours:
            item["reason"] = recheck_reject or "changed_age_before_quarantine"
            result["skipped"].append(item)
            continue
        if quarantine_root.exists() and (quarantine_root.is_symlink() or not quarantine_root.is_dir()):
            item["reason"] = "quarantine_root_invalid"
            result["skipped"].append(item)
            continue
        try:
            quarantine_root.mkdir(exist_ok=True)
            q_dest = quarantine_root / f"{stamp}_{entry.name}"
            if q_dest.exists():
                q_dest = quarantine_root / f"{stamp}_{entry.name}_{os.getpid()}"
            os.rename(entry, q_dest)
        except OSError as exc:
            item["reason"] = f"quarantine_rename_error:{exc}"
            result["skipped"].append(item)
            continue
        # Post-rename TOCTOU recheck inside quarantine; restore immediately if anything slipped in.
        q_busy = recheck_dir_fn(q_dest)
        q_ts, q_reject = inspect_claude_tmp_dir(
            q_dest, max_entries=max_entries, include_root_ctime=False
        )
        q_procs = ps_fn()
        restore_reason = None
        if q_busy is not False:
            restore_reason = "busy_after_quarantine" if q_busy is True else "lsof_after_quarantine_failed"
        elif q_procs is None or _path_in_running_commands(entry, q_procs) or _path_in_running_commands(q_dest, q_procs):
            restore_reason = "ps_after_quarantine_failed" if q_procs is None else "active_process_after_quarantine"
        elif q_reject is not None or q_ts is None or ((now - q_ts) / 3600.0) < min_age_hours:
            restore_reason = q_reject or "changed_age_after_quarantine"
        if restore_reason is not None:
            try:
                os.rename(q_dest, entry)
                item["reason"] = f"quarantine_recheck_restored:{restore_reason}"
            except OSError as exc:
                item["reason"] = f"quarantine_restore_failed:{restore_reason}:{exc}"
            result["skipped"].append(item)
            continue
        item["action"] = "quarantined"
        item["quarantine_path"] = str(q_dest)
        just_quarantined.add(q_dest.resolve())
        result["quarantined"].append(item)

    # Phase 2: Purge previously quarantined entries only after >= quarantine_retention_hours.
    if quarantine_root.exists() and not quarantine_root.is_symlink() and quarantine_root.is_dir():
        resolved_q_root = quarantine_root.resolve()
        if resolved_q_root.parent == resolved_root:
            for q_entry in sorted(quarantine_root.iterdir()):
                if q_entry.is_symlink() or not q_entry.is_dir():
                    continue
                try:
                    q_resolved = q_entry.resolve()
                except OSError:
                    continue
                if q_resolved.parent != resolved_q_root:
                    continue
                if q_resolved in just_quarantined:
                    continue
                if _overlaps_worktree(q_resolved, worktrees) is not None:
                    result["skipped"].append({"path": str(q_entry), "reason": "quarantine_registered_worktree"})
                    continue
                if _path_is_busy(q_entry, open_paths) or _path_in_running_commands(q_entry, procs):
                    result["skipped"].append({"path": str(q_entry), "reason": "quarantine_busy"})
                    continue
                q_ts, q_reject = inspect_claude_tmp_dir(q_entry, max_entries=max_entries)
                if q_reject is not None or q_ts is None:
                    result["skipped"].append({"path": str(q_entry), "reason": f"quarantine_{q_reject or 'inspect_failed'}"})
                    continue
                # Enforce retention against BOTH filesystem max(mtime, ctime) and quarantine stamp prefix.
                prefix = q_entry.name.split("_", 1)[0]
                try:
                    stamp_ts = dt.datetime.strptime(prefix, "%Y%m%dT%H%M%SZ").replace(
                        tzinfo=dt.timezone.utc
                    ).timestamp()
                except ValueError:
                    result["skipped"].append({"path": str(q_entry), "reason": "quarantine_unrecognized_stamp"})
                    continue
                effective_ts = max(q_ts, stamp_ts)
                q_age_h = (now - effective_ts) / 3600.0
                if q_age_h < quarantine_retention_hours:
                    continue
                kib = dir_size_kib(q_entry)
                q_item = {"path": str(q_entry), "age_hours": round(q_age_h, 2), "kib": kib}
                if not apply:
                    q_item["action"] = "would_purge_quarantine"
                    result["quarantine_purge_candidates"].append(q_item)
                    continue
                if recheck_dir_fn(q_entry) is not False:
                    q_item["reason"] = "quarantine_busy_on_purge"
                    result["skipped"].append(q_item)
                    continue
                purge_procs = ps_fn()
                if purge_procs is None or _path_in_running_commands(q_entry, purge_procs):
                    q_item["reason"] = "quarantine_ps_on_purge"
                    result["skipped"].append(q_item)
                    continue
                try:
                    shutil.rmtree(q_entry)
                    q_item["action"] = "removed"
                    result["removed"].append(q_item)
                    result["reclaimed_kib"] += kib
                except OSError as exc:
                    q_item["reason"] = f"quarantine_remove_error:{exc}"
                    result["skipped"].append(q_item)
    return result


def scan_yaze_releases(
    yaze_root: Path = DEFAULT_YAZE_ROOT,
    keep: int = DEFAULT_KEEP_YAZE_RELEASES,
    apply: bool = False,
    ps_fn=running_commands,
    recheck_dir_fn=dir_has_open_files,
) -> dict:
    """Scan (and optionally prune) `~/.local/yaze/<channel>/releases/*` beyond the newest `keep`."""
    keep = max(1, int(keep))
    result: dict = {
        "root": str(yaze_root),
        "keep": keep,
        "channels": {},
        "candidates": [],
        "removed": [],
        "skipped": [],
        "reclaimed_kib": 0,
        "status": "ok",
    }
    if not yaze_root.exists():
        result["status"] = "absent"
        return result
    if yaze_root.is_symlink() or not yaze_root.is_dir():
        result["status"] = "rejected_not_real_dir"
        return result
    procs = ps_fn()
    if procs is None:
        result["status"] = "fail_closed_ps_unavailable"
        return result

    for channel in sorted(yaze_root.iterdir()):
        if channel.is_symlink() or not channel.is_dir():
            continue
        rel_dir = channel / "releases"
        if not rel_dir.exists() or rel_dir.is_symlink() or not rel_dir.is_dir():
            continue
        resolved_rel_dir = rel_dir.resolve()
        protected: dict[Path, list[str]] = {}
        for link_name in ("current", "previous"):
            link = channel / link_name
            if link.exists() or link.is_symlink():
                try:
                    target = link.resolve(strict=True)
                    protected.setdefault(target, []).append(link_name)
                except OSError:
                    pass

        entries: list[tuple[float, str, Path]] = []
        for entry in sorted(rel_dir.iterdir()):
            if entry.is_symlink() or not entry.is_dir():
                result["skipped"].append({"path": str(entry), "channel": channel.name, "reason": "not_real_dir"})
                continue
            resolved_entry = entry.resolve()
            if resolved_entry.parent != resolved_rel_dir:
                result["skipped"].append({"path": str(entry), "channel": channel.name, "reason": "escapes_releases"})
                continue
            entries.append((entry.stat().st_mtime, entry.name, entry))

        # Newest first by mtime, tie-breaking on release dir name descending.
        entries.sort(key=lambda t: (t[0], t[1]), reverse=True)
        kept_rows = []
        for idx, (_mtime, _name, entry) in enumerate(entries):
            resolved_entry = entry.resolve()
            reasons = list(protected.get(resolved_entry, []))
            if idx < keep:
                reasons.append(f"newest-{keep}")
            if any(str(entry) in cmd or str(resolved_entry) in cmd for cmd in procs):
                reasons.append("active-process")
            if reasons:
                kept_rows.append({"path": str(entry), "reasons": reasons})
                continue
            kib = dir_size_kib(entry)
            item = {"path": str(entry), "channel": channel.name, "kib": kib}
            if not apply:
                item["action"] = "would_remove"
                result["candidates"].append(item)
                continue
            if entry.is_symlink() or not entry.is_dir() or entry.resolve().parent != resolved_rel_dir:
                item["reason"] = "changed_before_remove"
                result["skipped"].append(item)
                continue
            recheck_procs = ps_fn()
            if recheck_procs is None or _path_in_running_commands(entry, recheck_procs):
                item["reason"] = "ps_recheck_failed" if recheck_procs is None else "active_process_on_recheck"
                result["skipped"].append(item)
                continue
            busy = recheck_dir_fn(entry)
            if busy is not False:
                item["reason"] = "busy_on_recheck" if busy is True else "lsof_recheck_failed"
                result["skipped"].append(item)
                continue
            try:
                shutil.rmtree(entry)
                item["action"] = "removed"
                result["removed"].append(item)
                result["reclaimed_kib"] += kib
            except OSError as exc:
                item["reason"] = f"remove_error:{exc}"
                result["skipped"].append(item)
        result["channels"][channel.name] = {"total": len(entries), "kept": kept_rows}
    return result


def maybe_run_reaper(
    free_gib: float,
    threshold_gib: float = DEFAULT_REAPER_THRESHOLD_GIB,
    reaper_path: Path = DEFAULT_REAPER,
    apply: bool = False,
    runner=subprocess.run,
) -> dict:
    """Invoke `agent-storage-reaper apply --merged` when `free_gib < threshold_gib`."""
    cmd = [str(reaper_path), "apply", "--merged"]
    out: dict = {
        "free_gib": round(free_gib, 2),
        "threshold_gib": threshold_gib,
        "command": cmd,
    }
    if free_gib >= threshold_gib:
        out["status"] = "skipped_above_threshold"
        return out
    if not reaper_path.is_file():
        out["status"] = "reaper_missing"
        return out
    if not apply:
        out["status"] = "would_invoke"
        return out
    p = runner(cmd, capture_output=True, text=True, timeout=300)
    out["returncode"] = p.returncode
    out["stdout_tail"] = (p.stdout or "").strip()[-400:]
    out["stderr_tail"] = (p.stderr or "").strip()[-400:]
    out["status"] = "applied" if p.returncode == 0 else "failed"
    return out


def build_launchd_plist(
    script_path: Path | None = None,
    receipt_dir: Path | None = None,
    hour: int = 4,
    minute: int = 15,
) -> bytes:
    """Return a ready-to-enable dry-run LaunchAgent plist pointing to a pinned copy.

    Runs `--dry-run --json --reaper-threshold-gib 0` from a pinned install path
    (NEVER from a mutable git checkout, NEVER `--apply` unattended without explicit approval).
    """
    script = script_path or DEFAULT_PINNED_SCRIPT
    receipts = receipt_dir or (HOME / ".local/state/storage-cleanup/daily-guard")
    payload = {
        "Label": LAUNCHD_LABEL,
        "ProgramArguments": [
            "/usr/bin/python3",
            "-I",
            "-B",
            str(script),
            "--dry-run",
            "--json",
            "--reaper-threshold-gib",
            "0",
            "--receipt-dir",
            str(receipts),
        ],
        "StartCalendarInterval": {"Hour": hour, "Minute": minute},
        "RunAtLoad": False,
        "ProcessType": "Background",
        "EnvironmentVariables": {
            "PATH": f"{HOME / '.local/bin'}:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
            "LANG": "en_US.UTF-8",
        },
        "StandardOutPath": str(receipts / "launchd.out.log"),
        "StandardErrorPath": str(receipts / "launchd.err.log"),
    }
    return plistlib.dumps(payload, fmt=plistlib.FMT_XML, sort_keys=True)


def run_guard(
    *,
    apply: bool = False,
    claude_tmp_root: Path = DEFAULT_CLAUDE_TMP_ROOT,
    tmp_min_age_hours: float = DEFAULT_TMP_MIN_AGE_HOURS,
    yaze_root: Path = DEFAULT_YAZE_ROOT,
    keep_yaze_releases: int = DEFAULT_KEEP_YAZE_RELEASES,
    reaper_path: Path = DEFAULT_REAPER,
    reaper_threshold_gib: float = DEFAULT_REAPER_THRESHOLD_GIB,
    disk_path: Path | None = None,
    free_gib_fn=disk_free_gib,
    open_paths_fn=open_paths_for_user,
    recheck_dir_fn=dir_has_open_files,
    ps_fn=running_commands,
    worktree_paths_fn=registered_worktree_paths,
    reaper_runner=subprocess.run,
    now_ts: float | None = None,
) -> dict:
    before_gib = free_gib_fn(disk_path)
    tmp_report = scan_claude_tmp(
        root=claude_tmp_root,
        min_age_hours=tmp_min_age_hours,
        apply=apply,
        now_ts=now_ts,
        open_paths_fn=open_paths_fn,
        recheck_dir_fn=recheck_dir_fn,
        ps_fn=ps_fn,
        worktree_paths_fn=worktree_paths_fn,
    )
    yaze_report = scan_yaze_releases(
        yaze_root=yaze_root,
        keep=keep_yaze_releases,
        apply=apply,
        ps_fn=ps_fn,
        recheck_dir_fn=recheck_dir_fn,
    )
    mid_gib = free_gib_fn(disk_path) if apply else before_gib
    reaper_report = maybe_run_reaper(
        free_gib=mid_gib,
        threshold_gib=reaper_threshold_gib,
        reaper_path=reaper_path,
        apply=apply,
        runner=reaper_runner,
    )
    after_gib = free_gib_fn(disk_path) if apply else before_gib
    return {
        "timestamp": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "mode": "apply" if apply else "dry-run",
        "free_gib_before": round(before_gib, 2),
        "free_gib_after": round(after_gib, 2),
        "claude_tmp": tmp_report,
        "yaze_releases": yaze_report,
        "reaper": reaper_report,
    }


def format_report(report: dict) -> str:
    tmp = report["claude_tmp"]
    yaze = report["yaze_releases"]
    reaper = report["reaper"]
    tmp_items = tmp["quarantined"] if report["mode"] == "apply" else tmp["candidates"]
    tmp_purged = tmp["removed"] if report["mode"] == "apply" else tmp.get("quarantine_purge_candidates", [])
    yaze_items = yaze["removed"] if report["mode"] == "apply" else yaze["candidates"]
    tmp_kib = sum(i.get("kib", 0) for i in tmp_items)
    tmp_purge_kib = tmp["reclaimed_kib"] if report["mode"] == "apply" else sum(i.get("kib", 0) for i in tmp_purged)
    yaze_kib = yaze["reclaimed_kib"] if report["mode"] == "apply" else sum(i.get("kib", 0) for i in yaze_items)
    q_verb = "quarantined" if report["mode"] == "apply" else "would quarantine"
    p_verb = "purged" if report["mode"] == "apply" else "would purge"
    verb = "removed" if report["mode"] == "apply" else "would remove"
    lines = [
        f"daily_storage_guard ({report['mode']}) @ {report['timestamp']}",
        f"  disk free: {report['free_gib_before']:.2f} GiB"
        + (f" -> {report['free_gib_after']:.2f} GiB" if report["mode"] == "apply" else ""),
        f"  claude_tmp ({tmp['root']}, >={tmp['min_age_hours']:g}h, 0 open files): "
        f"{tmp['status']} — {q_verb} {len(tmp_items)} dir(s) (~{tmp_kib / 1024:.1f} MiB), "
        f"{p_verb} {len(tmp_purged)} aged quarantine dir(s) (~{tmp_purge_kib / 1024:.1f} MiB), "
        f"skipped {len(tmp['skipped'])}",
        f"  yaze_releases ({yaze['root']}, keep {yaze['keep']}): "
        f"{yaze['status']} — {verb} {len(yaze_items)} release(s) (~{yaze_kib / 1024:.1f} MiB), skipped {len(yaze['skipped'])}",
        f"  reaper (<{reaper['threshold_gib']:g} GiB -> apply --merged): {reaper['status']}"
        + (f" ({' '.join(reaper['command'])})" if reaper["status"] in ("would_invoke", "applied", "failed") else ""),
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode_grp = ap.add_mutually_exclusive_group()
    mode_grp.add_argument("--dry-run", action="store_true", help="preview only (default)")
    mode_grp.add_argument("--apply", action="store_true", help="perform pre-authorized cleanup")
    ap.add_argument("--json", action="store_true", help="emit JSON report")
    ap.add_argument("--print-plist", action="store_true", help="print ready-to-enable LaunchAgent plist and exit")
    ap.add_argument("--receipt-dir", type=Path, default=None, help="optional directory to save JSON receipt")
    ap.add_argument("--claude-tmp-root", type=Path, default=DEFAULT_CLAUDE_TMP_ROOT)
    ap.add_argument("--tmp-min-age-hours", type=float, default=DEFAULT_TMP_MIN_AGE_HOURS)
    ap.add_argument("--yaze-root", type=Path, default=DEFAULT_YAZE_ROOT)
    ap.add_argument("--keep-yaze-releases", type=int, default=DEFAULT_KEEP_YAZE_RELEASES)
    ap.add_argument("--reaper-path", type=Path, default=DEFAULT_REAPER)
    ap.add_argument("--reaper-threshold-gib", type=float, default=DEFAULT_REAPER_THRESHOLD_GIB)
    ap.add_argument("--disk-path", type=Path, default=None)
    a = ap.parse_args(argv)

    if a.print_plist:
        sys.stdout.buffer.write(build_launchd_plist())
        return 0

    report = run_guard(
        apply=a.apply,
        claude_tmp_root=a.claude_tmp_root,
        tmp_min_age_hours=a.tmp_min_age_hours,
        yaze_root=a.yaze_root,
        keep_yaze_releases=a.keep_yaze_releases,
        reaper_path=a.reaper_path,
        reaper_threshold_gib=a.reaper_threshold_gib,
        disk_path=a.disk_path,
    )
    if a.receipt_dir is not None:
        a.receipt_dir.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H%M%SZ")
        receipt = a.receipt_dir / f"guard-{report['mode']}-{stamp}.json"
        receipt.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if a.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_report(report))

    failed = (
        report["reaper"].get("status") == "failed"
        or str(report["claude_tmp"].get("status", "")).startswith("fail_closed")
        or str(report["yaze_releases"].get("status", "")).startswith("fail_closed")
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
