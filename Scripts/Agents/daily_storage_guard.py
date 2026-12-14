#!/usr/bin/env python3
"""Safe, dry-run-by-default daily storage guard for pre-authorized disposable items.

Policy: ~/src/docs/guides/ai-coder/AGENT_STORAGE_HYGIENE.md
Scope (ONLY these 3 pre-authorized disposable categories):
  1. Dead >24h `/private/tmp/claude-501/s/<dir>` directories with 0 open files.
  2. Expired `~/.local/yaze/<channel>/releases/<dir>` beyond the newest 3
     (always protecting `current`, `previous`, and any release used by a live process).
  3. Invokes `~/src/scripts/agent-storage-reaper apply --merged` when internal disk
     free space is below 150 GiB.

Dry-run by default: pass `--apply` to perform removals/reaper invocation.
Never deletes ROMs, saves, worktrees directly, session history, or symlink targets.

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
DEFAULT_TMP_MIN_AGE_HOURS = 24.0
DEFAULT_KEEP_YAZE_RELEASES = 3
DEFAULT_REAPER_THRESHOLD_GIB = 150.0
LAUNCHD_LABEL = "org.scawful.oracle.daily-storage-guard"


def disk_free_gib(path: Path | None = None) -> float:
    target = path if path is not None else (DEFAULT_DISK_PATH if DEFAULT_DISK_PATH.exists() else Path("/"))
    return shutil.disk_usage(target).free / (1024 ** 3)


def dir_size_kib(path: Path) -> int:
    try:
        out = subprocess.check_output(["/usr/bin/du", "-sk", str(path)], text=True, timeout=30)
        return int(out.split()[0])
    except Exception:
        return 0


def newest_mtime(path: Path, max_depth: int = 2, max_entries: int = 200) -> float:
    """Return the newest mtime for `path` and bounded descendants (no symlink traversal)."""
    newest = path.lstat().st_mtime
    seen = 0

    def walk(cur: Path, depth: int) -> None:
        nonlocal newest, seen
        if depth <= 0 or seen >= max_entries:
            return
        try:
            entries = list(cur.iterdir())
        except OSError:
            return
        for child in entries:
            if seen >= max_entries:
                return
            seen += 1
            try:
                st = child.lstat()
            except OSError:
                continue
            if st.st_mtime > newest:
                newest = st.st_mtime
            if child.is_dir() and not child.is_symlink():
                walk(child, depth - 1)

    walk(path, max_depth)
    return newest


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
    raw = str(candidate)
    resolved = str(candidate.resolve())
    prefixes = {raw, raw + "/", resolved, resolved + "/"}
    for op in open_paths:
        if op in (raw, resolved) or any(op.startswith(pref) for pref in prefixes if pref.endswith("/")):
            return True
    return False


def scan_claude_tmp(
    root: Path = DEFAULT_CLAUDE_TMP_ROOT,
    min_age_hours: float = DEFAULT_TMP_MIN_AGE_HOURS,
    apply: bool = False,
    now_ts: float | None = None,
    open_paths_fn=open_paths_for_user,
    recheck_dir_fn=dir_has_open_files,
) -> dict:
    """Scan (and optionally remove) dead >24h `/private/tmp/claude-501/s/*` dirs with 0 open files."""
    now = time.time() if now_ts is None else float(now_ts)
    result: dict = {
        "root": str(root),
        "min_age_hours": min_age_hours,
        "candidates": [],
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

    for entry in sorted(root.iterdir()):
        if entry.is_symlink() or not entry.is_dir():
            result["skipped"].append({"path": str(entry), "reason": "not_real_dir"})
            continue
        try:
            entry_resolved = entry.resolve()
            if entry_resolved.parent != resolved_root:
                result["skipped"].append({"path": str(entry), "reason": "escapes_root"})
                continue
            age_h = (now - newest_mtime(entry)) / 3600.0
        except OSError as exc:
            result["skipped"].append({"path": str(entry), "reason": f"stat_error:{exc}"})
            continue
        if age_h < min_age_hours:
            continue
        if _path_is_busy(entry, open_paths):
            result["skipped"].append({"path": str(entry), "age_hours": round(age_h, 2), "reason": "open_files"})
            continue
        kib = dir_size_kib(entry)
        item = {"path": str(entry), "age_hours": round(age_h, 2), "kib": kib}
        if not apply:
            item["action"] = "would_remove"
            result["candidates"].append(item)
            continue
        # Recheck right before removal: fail closed on busy or unknown.
        busy = recheck_dir_fn(entry)
        if busy is not False:
            item["reason"] = "busy_on_recheck" if busy is True else "lsof_recheck_failed"
            result["skipped"].append(item)
            continue
        if entry.is_symlink() or not entry.is_dir() or entry.resolve().parent != resolved_root:
            item["reason"] = "changed_before_remove"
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
    return result


def scan_yaze_releases(
    yaze_root: Path = DEFAULT_YAZE_ROOT,
    keep: int = DEFAULT_KEEP_YAZE_RELEASES,
    apply: bool = False,
    ps_fn=running_commands,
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
    """Return a ready-to-enable LaunchAgent plist (do NOT install without user OK)."""
    script = (script_path or Path(__file__).resolve())
    receipts = receipt_dir or (HOME / ".local/state/storage-cleanup/daily-guard")
    payload = {
        "Label": LAUNCHD_LABEL,
        "ProgramArguments": [
            "/usr/bin/python3",
            "-I",
            "-B",
            str(script),
            "--apply",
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
    )
    yaze_report = scan_yaze_releases(
        yaze_root=yaze_root,
        keep=keep_yaze_releases,
        apply=apply,
        ps_fn=ps_fn,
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
    tmp_items = tmp["removed"] if report["mode"] == "apply" else tmp["candidates"]
    yaze_items = yaze["removed"] if report["mode"] == "apply" else yaze["candidates"]
    tmp_kib = tmp["reclaimed_kib"] if report["mode"] == "apply" else sum(i.get("kib", 0) for i in tmp_items)
    yaze_kib = yaze["reclaimed_kib"] if report["mode"] == "apply" else sum(i.get("kib", 0) for i in yaze_items)
    verb = "removed" if report["mode"] == "apply" else "would remove"
    lines = [
        f"daily_storage_guard ({report['mode']}) @ {report['timestamp']}",
        f"  disk free: {report['free_gib_before']:.2f} GiB"
        + (f" -> {report['free_gib_after']:.2f} GiB" if report["mode"] == "apply" else ""),
        f"  claude_tmp ({tmp['root']}, >{tmp['min_age_hours']:g}h, 0 open files): "
        f"{tmp['status']} — {verb} {len(tmp_items)} dir(s) (~{tmp_kib / 1024:.1f} MiB), skipped {len(tmp['skipped'])}",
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
