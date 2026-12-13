#!/usr/bin/env python3
"""Zero-token read-only Tier A/B/C landing manifest for unmerged `agy/*` branches.

Classifies every unmerged `agy/*` branch in `oracle-of-secrets` and `yaze` into:
  - SAFE_TO_MERGE_NOW (Tier A): recent, committed clean branch with no trial/canon blocker;
    ready for Yaze editability round-trip and hand-polish in the editor.
  - NEEDS_1_SAFETY_FIX (Tier B): active trial `RETURN_FOR_FIX`, dirty worktree WIP at
    cutoff risk, or explicit `Core/messages.org` / `"do not merge"` canon hold.
  - PARK_SAFELY (Tier C): older or 0-ahead committed refs safely parked on git branches.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

DEFAULT_OOS_REPO = Path("/Users/scawful/src/hobby/oracle-of-secrets")
DEFAULT_YAZE_REPO = Path("/Users/scawful/src/hobby/yaze")
DEFAULT_TRIALS_DIR = Path(
    "~/.context/projects/oracle-of-secrets/scratchpad/handoffs/adversarial_trials_2026-11-24"
).expanduser()
DEFAULT_BUNDLE = Path(
    "~/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj"
).expanduser()
DEFAULT_HOLDS_FILE = Path(
    "~/.context/projects/oracle-of-secrets/scratchpad/handoffs/multi_swarm_qa_2026-11-26/BRANCH_HOLDS.json"
).expanduser()
DEFAULT_OUT_MD = Path(
    "~/.context/projects/oracle-of-secrets/scratchpad/operations/LANDING_MANIFEST.md"
).expanduser()
DEFAULT_OUT_JSON = Path(
    "~/.context/projects/oracle-of-secrets/scratchpad/operations/LANDING_MANIFEST.json"
).expanduser()

SCHEMA_ID = "oos.landing_manifest.v1"
CLEANUP_AUDIT_SCHEMA_ID = "oos.cleanup_audit.v1"
TIER_ORDER = ("SAFE_TO_MERGE_NOW", "NEEDS_1_SAFETY_FIX", "PARK_SAFELY")
INACTIVE_HOLD_STATUSES = frozenset(
    {"RELEASED", "CLEARED", "LANDED", "INACTIVE", "NONE", "MERGED", "DONE", "RESOLVED"}
)


def _normalize_repo_name(repo: str | None) -> str:
    low = (repo or "").strip().lower()
    if low in ("", "*"):
        return "*"
    if low in ("oos", "oracle", "oracle-of-secrets"):
        return "oracle"
    return low


def load_branch_holds(holds_file: Path | None = None) -> tuple[list[dict[str, Any]], str | None]:
    """Load active branch holds from --holds-file, OOS_BRANCH_HOLDS, or default AFS path."""
    import os

    explicit = holds_file is not None
    if holds_file is not None:
        resolved = holds_file.expanduser()
    elif os.environ.get("OOS_BRANCH_HOLDS", "").strip():
        resolved = Path(os.environ["OOS_BRANCH_HOLDS"].strip()).expanduser()
        explicit = True
    else:
        resolved = DEFAULT_HOLDS_FILE

    if not resolved.is_file():
        if explicit:
            raise FileNotFoundError(f"branch holds file not found: {resolved}")
        return [], None

    raw = json.loads(resolved.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"branch holds JSON must be an object: {resolved}")

    entries: list[dict[str, Any]] = []
    container = raw.get("holds")
    if isinstance(container, dict):
        for branch_name, meta in container.items():
            rec = dict(meta) if isinstance(meta, dict) else {"reason": str(meta)}
            rec["branch"] = str(rec.get("branch") or branch_name)
            entries.append(rec)
    elif isinstance(container, list):
        for meta in container:
            if isinstance(meta, dict) and meta.get("branch"):
                entries.append(dict(meta))
    elif isinstance(raw.get("branches"), dict):
        for branch_name, meta in raw["branches"].items():
            rec = dict(meta) if isinstance(meta, dict) else {"reason": str(meta)}
            rec["branch"] = str(rec.get("branch") or branch_name)
            entries.append(rec)
    else:
        ignored = {"schema", "generated_at", "owner", "updated_at", "notes"}
        for branch_name, meta in raw.items():
            if branch_name in ignored:
                continue
            rec = dict(meta) if isinstance(meta, dict) else {"reason": str(meta)}
            rec["branch"] = str(rec.get("branch") or branch_name)
            entries.append(rec)

    active: list[dict[str, Any]] = []
    for rec in entries:
        status = str(rec.get("status", "HOLD")).strip().upper()
        if status in INACTIVE_HOLD_STATUSES:
            continue
        active.append(
            {
                "branch": str(rec.get("branch", "")).strip(),
                "repo": _normalize_repo_name(rec.get("repo")),
                "sha": rec.get("sha"),
                "status": status or "HOLD",
                "target_tier": rec.get("target_tier") or "NEEDS_1_SAFETY_FIX",
                "reason": str(rec.get("reason") or "explicit branch hold").strip(),
                "lane": rec.get("lane"),
                "blockers": list(rec.get("blockers") or []),
            }
        )
    return active, str(resolved)


def _match_branch_hold(
    branch_holds: list[dict[str, Any]] | dict[str, Any] | None,
    *,
    repo_key: str,
    branch: str,
) -> dict[str, Any] | None:
    if not branch_holds:
        return None
    repo_norm = _normalize_repo_name(repo_key)
    candidates: list[dict[str, Any]] = []
    if isinstance(branch_holds, list):
        candidates = branch_holds
    elif isinstance(branch_holds, dict):
        if branch in branch_holds:
            val = branch_holds[branch]
            rec = dict(val) if isinstance(val, dict) else {"reason": str(val)}
            rec.setdefault("branch", branch)
            candidates = [rec]
    for rec in candidates:
        if rec.get("branch") != branch:
            continue
        rec_repo = _normalize_repo_name(rec.get("repo"))
        if rec_repo in ("*", repo_norm):
            status = str(rec.get("status", "HOLD")).strip().upper()
            if status not in INACTIVE_HOLD_STATUSES:
                return rec
    return None
NOISE_TOKENS = frozenset({"agy", "trial", "report", "2026", "11", "24", "23", "v1", "v2", "v5", "v6", "and", "of", "the"})

# Map known adversarial trial folders to canonical slug token sets in branch names
KNOWN_TRIAL_SLUGS: dict[str, set[str]] = {
    "sky_islands": {"sky"},
    "red_rock_v6": {"red", "rock"},
    "d4_living_water": {"d4", "zora"},
    "d6_glacia": {"d6", "goron", "glacia", "d5"},
}


def _git(repo: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _slug_tokens(text: str) -> set[str]:
    raw = re.split(r"[^a-z0-9]+", text.lower())
    return {t for t in raw if t and t not in NOISE_TOKENS and not re.fullmatch(r"20\d{6}", t)}


def collect_worktree_map(repo: Path) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Return (branch -> worktree info, all dirty non-master worktrees)."""
    by_branch: dict[str, dict[str, Any]] = {}
    dirty_worktrees: list[dict[str, Any]] = []
    if not repo.is_dir():
        return by_branch, dirty_worktrees

    proc = _git(repo, ["worktree", "list", "--porcelain"])
    if proc.returncode != 0:
        return by_branch, dirty_worktrees

    entries: list[dict[str, str]] = []
    cur: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        if not line.strip():
            if cur:
                entries.append(cur)
                cur = {}
            continue
        k, _, v = line.partition(" ")
        cur[k] = v.strip()
    if cur:
        entries.append(cur)

    repo_resolved = repo.resolve()

    def _inspect_wt(entry: dict[str, str]) -> dict[str, Any] | None:
        wt_path = Path(entry.get("worktree", ""))
        if not wt_path.is_dir() or wt_path.resolve() == repo_resolved:
            return None
        bref = entry.get("branch", "")
        branch = bref.removeprefix("refs/heads/") if bref else ""
        st = _git(wt_path, ["status", "--porcelain"])
        dirty_lines = [ln for ln in st.stdout.splitlines() if ln.strip()] if st.returncode == 0 else []
        return {
            "path": str(wt_path),
            "branch": branch,
            "dirty": bool(dirty_lines),
            "dirty_count": len(dirty_lines),
        }

    if entries:
        with ThreadPoolExecutor(max_workers=min(12, len(entries))) as pool:
            for item in pool.map(_inspect_wt, entries):
                if item is None:
                    continue
                if item["branch"]:
                    by_branch[item["branch"]] = item
                if item["dirty"] and item["branch"] != "master":
                    dirty_worktrees.append(item)

    return by_branch, dirty_worktrees


def collect_trial_defects(trials_dir: Path) -> list[dict[str, Any]]:
    """Scan `*/TRIAL_REPORT.md` for RETURN_FOR_FIX / FAIL verdicts."""
    defects: list[dict[str, Any]] = []
    if not trials_dir.is_dir():
        return defects

    for report_path in sorted(trials_dir.glob("*/TRIAL_REPORT.md")):
        if not report_path.is_file():
            continue
        folder = report_path.parent.name
        text = report_path.read_text(encoding="utf-8", errors="replace")
        head = "\n".join(text.splitlines()[:25])
        if not re.search(r"\b(RETURN_FOR_FIX|FAIL)\b", head):
            continue
        summary_line = ""
        for ln in head.splitlines():
            stripped = ln.strip()
            if stripped and not stripped.startswith("#") and not stripped.startswith("-"):
                summary_line = stripped[:160]
                break
        tokens = KNOWN_TRIAL_SLUGS.get(folder) or {
            tok for tok in _slug_tokens(folder) if len(tok) >= 2
        }
        defects.append(
            {
                "folder": folder,
                "report_path": str(report_path),
                "match_tokens": sorted(tokens),
                "summary": summary_line,
            }
        )
    return defects


def _match_trial_defects(branch: str, defects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    btokens = _slug_tokens(branch.removeprefix("agy/"))
    if not btokens or not defects:
        return []
    matched: list[dict[str, Any]] = []
    for d in defects:
        folder = d["folder"]
        dtoks = set(d.get("match_tokens") or [])
        if folder == "red_rock_v6":
            if {"red", "rock"}.issubset(btokens):
                matched.append(d)
        elif dtoks and (btokens & dtoks):
            matched.append(d)
    return matched


def categorize_files(files: list[str]) -> list[str]:
    """Classify changed repo paths into coarse subsystem tags."""
    cats: set[str] = set()
    for rel in files:
        norm = rel.replace("\\", "/")
        low = norm.lower()
        if norm == "Core/messages.org":
            cats.add("dialogue_canon")
        if low.startswith("data/graphics/") or low.endswith((".4bpp", ".3bpp", ".chr")):
            cats.add("graphics_sheets")
        if low.startswith("dungeons/") or "/dungeons/" in low:
            cats.add("dungeon")
        if low.startswith("overworld/") or "/overworld/" in low:
            cats.add("overworld")
        if low.endswith(".asm") or low.startswith(("items/", "sprites/", "masks/", "core/")):
            cats.add("asm")
        if low.startswith(("scripts/review/", "scripts/qa/")):
            cats.add("review_qa")
        if low.startswith(("src/", "app/")) or low.endswith((".cc", ".cpp", ".h", ".hpp")):
            cats.add("yaze_cpp")
        if low.startswith(("tests/", "test/")):
            cats.add("tests")
    return sorted(cats)


def _yaze_editability_notes(repo_key: str, cats: list[str]) -> list[str]:
    if repo_key == "yaze":
        return ["Build/test Yaze editor + z3ed via scripts/remote/mm-test.sh before pinning Open Oracle.command."]
    notes: list[str] = []
    if "graphics_sheets" in cats:
        notes.append("Verify sheet_overrides.py (World-2 precedence) + z3ed graphics-doctor 223/223.")
    if "overworld" in cats:
        notes.append("Run z3ed overworld-validate --include-tail (192/192) & overworld-doctor.")
    if "dungeon" in cats:
        notes.append("Run z3ed dungeon-doctor --all (320 rms) + Yaze save/reopen round-trip.")
    if not notes:
        notes.append("Run build_rom.sh + check_zscream_overlap.py + Yaze bundle-verify.")
    return notes


def inspect_repo_branches(
    repo: Path,
    *,
    repo_key: str,
    recent_days: int = 4,
    trial_defects: list[dict[str, Any]] | None = None,
    branch_holds: list[dict[str, Any]] | dict[str, Any] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Inspect all unmerged `agy/*` branches in one git repo and classify Tier A/B/C."""
    now_dt = now or datetime.now(timezone.utc)
    cutoff = now_dt - timedelta(days=recent_days)
    defects = trial_defects or []

    if not repo.is_dir():
        return {"repo": str(repo), "repo_key": repo_key, "exists": False, "branches": [], "dirty_worktrees": []}

    wt_map, dirty_worktrees = collect_worktree_map(repo)
    refs_proc = _git(
        repo,
        [
            "for-each-ref",
            "--no-merged=master",
            "--sort=-committerdate",
            "--format=%(committerdate:iso-strict)\t%(objectname:short)\t%(refname:short)\t%(subject)",
            "refs/heads/agy/",
        ],
    )
    if refs_proc.returncode != 0:
        return {
            "repo": str(repo),
            "repo_key": repo_key,
            "exists": True,
            "error": refs_proc.stderr.strip(),
            "branches": [],
            "dirty_worktrees": dirty_worktrees,
        }

    raw_rows: list[dict[str, Any]] = []
    for line in refs_proc.stdout.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t", 3)
        if len(parts) < 4:
            continue
        iso_date, sha_short, branch, subject = parts
        parsed_cdt = _parse_iso_dt(iso_date)
        if parsed_cdt is not None:
            cdt = parsed_cdt.astimezone(timezone.utc)
        else:
            cdt = cutoff - timedelta(days=1)
        is_recent = cdt >= cutoff
        raw_rows.append(
            {
                "repo_key": repo_key,
                "branch": branch,
                "sha": sha_short,
                "committed_at": cdt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "date": cdt.strftime("%Y-%m-%d"),
                "subject": subject,
                "is_recent": is_recent,
                "worktree": wt_map.get(branch),
            }
        )

    def _enrich(row: dict[str, Any]) -> dict[str, Any]:
        branch = row["branch"]
        cnt = _git(repo, ["rev-list", "--left-right", "--count", f"master...{branch}"])
        behind, ahead = 0, 0
        if cnt.returncode == 0:
            nums = cnt.stdout.strip().split()
            if len(nums) == 2 and nums[0].isdigit() and nums[1].isdigit():
                behind, ahead = int(nums[0]), int(nums[1])

        wt = row.get("worktree")
        has_dirty_wt = bool(wt and wt.get("dirty"))
        matched_trials = _match_trial_defects(branch, defects) if repo_key == "oracle" else []

        changed_files: list[str] = []
        if ahead > 0 and (row["is_recent"] or has_dirty_wt or matched_trials):
            df = _git(repo, ["diff", "--name-only", f"master...{branch}"])
            if df.returncode == 0:
                changed_files = [f for f in df.stdout.splitlines() if f.strip()]

        cats = categorize_files(changed_files)
        subj_low = row["subject"].lower()
        has_hold = (
            "dialogue_canon" in cats
            or "do not merge" in subj_low
            or "provisional" in subj_low
        )

        reasons: list[str] = []
        if has_dirty_wt and wt:
            reasons.append(f"dirty worktree WIP ({wt['dirty_count']} file(s) at {wt['path']}) — commit before cutoff")
        for td in matched_trials:
            reasons.append(f"trial RETURN_FOR_FIX ({td['folder']})")
        if "dialogue_canon" in cats:
            reasons.append("touches Core/messages.org (canon dialogue approval required)")
        if "do not merge" in subj_low or "provisional" in subj_low:
            reasons.append("explicit provisional/do-not-merge subject hold")
        hold_entry = _match_branch_hold(branch_holds, repo_key=repo_key, branch=branch)
        if hold_entry is not None:
            hold_reason = hold_entry.get("reason") or "explicit branch hold"
            hold_sha = str(hold_entry.get("sha") or "")
            if hold_sha and not hold_sha.startswith(row["sha"]) and not row["sha"].startswith(hold_sha[:7]):
                hold_reason = f"{hold_reason} (HEAD moved since hold)"
            reasons.append(f"BRANCH_HOLD: {hold_reason}")

        if reasons:
            tier = "NEEDS_1_SAFETY_FIX"
        elif ahead > 0 and row["is_recent"]:
            tier = "SAFE_TO_MERGE_NOW"
        else:
            tier = "PARK_SAFELY"

        return {
            "repo_key": repo_key,
            "branch": branch,
            "sha": row["sha"],
            "date": row["date"],
            "committed_at": row["committed_at"],
            "ahead": ahead,
            "behind": behind,
            "subject": row["subject"],
            "tier": tier,
            "reasons": reasons,
            "held": hold_entry is not None,
            "hold": hold_entry,
            "categories": cats,
            "files_count": len(changed_files),
            "worktree": wt,
            "matched_trials": [d["report_path"] for d in matched_trials],
            "yaze_check_notes": _yaze_editability_notes(repo_key, cats) if tier == "SAFE_TO_MERGE_NOW" else [],
        }

    enriched: list[dict[str, Any]] = []
    if raw_rows:
        with ThreadPoolExecutor(max_workers=min(12, len(raw_rows))) as pool:
            enriched = list(pool.map(_enrich, raw_rows))

    return {
        "repo": str(repo),
        "repo_key": repo_key,
        "exists": True,
        "total_unmerged": len(enriched),
        "branches": enriched,
        "dirty_worktrees": dirty_worktrees,
    }


def build_manifest(
    *,
    oos_repo: Path = DEFAULT_OOS_REPO,
    yaze_repo: Path = DEFAULT_YAZE_REPO,
    trials_dir: Path = DEFAULT_TRIALS_DIR,
    bundle_dir: Path = DEFAULT_BUNDLE,
    holds_file: Path | None = None,
    recent_days: int = 4,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build complete Tier A/B/C landing manifest across Oracle and Yaze."""
    now_dt = now or datetime.now(timezone.utc)
    defects = collect_trial_defects(trials_dir)
    branch_holds, resolved_holds_file = load_branch_holds(holds_file)
    oos_data = inspect_repo_branches(
        oos_repo,
        repo_key="oracle",
        recent_days=recent_days,
        trial_defects=defects,
        branch_holds=branch_holds,
        now=now_dt,
    )
    yaze_data = inspect_repo_branches(
        yaze_repo,
        repo_key="yaze",
        recent_days=recent_days,
        trial_defects=[],
        branch_holds=branch_holds,
        now=now_dt,
    )

    all_branches = oos_data["branches"] + yaze_data["branches"]
    counts = {tier: sum(1 for b in all_branches if b["tier"] == tier) for tier in TIER_ORDER}
    counts_by_repo = {
        "oracle": {tier: sum(1 for b in oos_data["branches"] if b["tier"] == tier) for tier in TIER_ORDER},
        "yaze": {tier: sum(1 for b in yaze_data["branches"] if b["tier"] == tier) for tier in TIER_ORDER},
    }
    return {
        "schema": SCHEMA_ID,
        "generated_at": now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "recent_days": recent_days,
        "bundle_dir": str(bundle_dir),
        "trials_dir": str(trials_dir),
        "holds_file": resolved_holds_file,
        "active_holds_count": len(branch_holds),
        "trial_defects": defects,
        "counts": counts,
        "counts_by_repo": counts_by_repo,
        "repos": {
            "oracle": oos_data,
            "yaze": yaze_data,
        },
        "branches": all_branches,
    }


def _parse_iso_dt(raw: str) -> datetime | None:
    text = raw.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _detect_base_branch(repo: Path) -> str:
    for cand in ("master", "main"):
        proc = _git(repo, ["rev-parse", "--verify", f"refs/heads/{cand}"])
        if proc.returncode == 0:
            return cand
    return "HEAD"


def _inspect_repo_cleanup(repo: Path, *, repo_key: str, now_dt: datetime) -> dict[str, Any]:
    if not repo.is_dir():
        return {
            "repo_key": repo_key,
            "exists": False,
            "base_ref": None,
            "counts": {},
            "branches": [],
            "clean_zero_ahead_worktrees": [],
        }
    chk = _git(repo, ["rev-parse", "--is-inside-work-tree"])
    if chk.returncode != 0:
        return {
            "repo_key": repo_key,
            "exists": False,
            "base_ref": None,
            "counts": {},
            "branches": [],
            "clean_zero_ahead_worktrees": [],
        }

    base_ref = _detect_base_branch(repo)
    wt_by_branch, _ = collect_worktree_map(repo)
    refs_proc = _git(
        repo,
        [
            "for-each-ref",
            "--sort=-committerdate",
            "--format=%(refname:short)|%(objectname:short)|%(committerdate:iso-strict)|%(subject)",
            "refs/heads/",
        ],
    )
    raw_rows: list[tuple[str, str, str, str]] = []
    for line in refs_proc.stdout.splitlines():
        if not line.strip():
            continue
        parts = line.split("|", 3)
        if len(parts) < 4:
            continue
        branch, sha, committer_iso, subject = parts
        if branch == base_ref:
            continue
        raw_rows.append((branch, sha, committer_iso, subject))

    def _inspect_one_branch(item: tuple[str, str, str, str]) -> dict[str, Any]:
        branch, sha, committer_iso, subject = item
        ab_proc = _git(repo, ["rev-list", "--left-right", "--count", f"{base_ref}...{branch}"])
        behind = ahead = 0
        if ab_proc.returncode == 0:
            ab = ab_proc.stdout.strip().split()
            if len(ab) == 2:
                behind, ahead = int(ab[0]), int(ab[1])

        cherry_landed_cnt = 0
        cherry_unlanded_cnt = 0
        if ahead > 0:
            cherry_proc = _git(repo, ["cherry", base_ref, branch])
            if cherry_proc.returncode == 0:
                for cline in cherry_proc.stdout.splitlines():
                    if cline.startswith("- "):
                        cherry_landed_cnt += 1
                    elif cline.startswith("+ "):
                        cherry_unlanded_cnt += 1
        cherry_landed = ahead == 0 or (cherry_landed_cnt > 0 and cherry_unlanded_cnt == 0)

        commit_dt = _parse_iso_dt(committer_iso)
        age_days = (
            max(0.0, (now_dt - commit_dt).total_seconds() / 86400.0)
            if commit_dt is not None
            else 0.0
        )
        stale_14d = age_days > 14.0
        stale_7d = age_days > 7.0
        wt = wt_by_branch.get(branch)
        clean_zero_wt = bool(wt and not wt["dirty"] and ahead == 0)

        tags: list[str] = []
        if ahead > 0 and cherry_landed:
            tags.append("squash_or_cherry_landed")
        if clean_zero_wt:
            tags.append("clean_zero_ahead_worktree")
        elif ahead == 0:
            tags.append("zero_ahead_branch")
        if stale_14d:
            tags.append("stale_14d")
        elif stale_7d:
            tags.append("stale_7d")
        if wt and wt["dirty"]:
            tags.append("dirty_worktree")

        if ahead > 0 and cherry_landed:
            category = "squash_or_cherry_landed"
        elif clean_zero_wt:
            category = "clean_zero_ahead_worktree"
        elif ahead == 0:
            category = "zero_ahead_branch"
        elif stale_14d:
            category = "stale_14d"
        elif stale_7d:
            category = "stale_7d"
        else:
            category = "active_unmerged"

        return {
            "repo_key": repo_key,
            "branch": branch,
            "sha": sha,
            "committed_at": committer_iso,
            "age_days": round(age_days, 2),
            "ahead": ahead,
            "behind": behind,
            "cherry_landed": cherry_landed,
            "cherry_landed_count": cherry_landed_cnt,
            "cherry_unlanded_count": cherry_unlanded_cnt,
            "stale_7d": stale_7d,
            "stale_14d": stale_14d,
            "clean_zero_ahead_worktree": clean_zero_wt,
            "worktree": wt,
            "category": category,
            "tags": tags,
            "subject": subject,
        }

    branches: list[dict[str, Any]] = []
    if raw_rows:
        with ThreadPoolExecutor(max_workers=min(12, len(raw_rows))) as pool:
            branches = list(pool.map(_inspect_one_branch, raw_rows))

    clean_zero_wts: list[dict[str, Any]] = []
    counts: dict[str, int] = {
        "squash_or_cherry_landed": 0,
        "clean_zero_ahead_worktree": 0,
        "zero_ahead_branch": 0,
        "stale_14d": 0,
        "stale_7d": 0,
        "active_unmerged": 0,
    }
    for row in branches:
        cat = row["category"]
        counts[cat] = counts.get(cat, 0) + 1
        wt = row.get("worktree")
        if row["clean_zero_ahead_worktree"] and wt:
            clean_zero_wts.append({"branch": row["branch"], "path": wt["path"]})

    return {
        "repo_key": repo_key,
        "exists": True,
        "base_ref": base_ref,
        "total_branches": len(branches),
        "counts": counts,
        "branches": branches,
        "clean_zero_ahead_worktrees": clean_zero_wts,
    }


def build_cleanup_audit(
    *,
    oos_repo: Path = DEFAULT_OOS_REPO,
    yaze_repo: Path = DEFAULT_YAZE_REPO,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Perform read-only cleanup classification across unmerged branches and worktrees."""
    now_dt = now or datetime.now(timezone.utc)
    oracle_audit = _inspect_repo_cleanup(oos_repo, repo_key="oracle", now_dt=now_dt)
    yaze_audit = _inspect_repo_cleanup(yaze_repo, repo_key="yaze", now_dt=now_dt)

    totals: dict[str, int] = {}
    for key in (
        "squash_or_cherry_landed",
        "clean_zero_ahead_worktree",
        "zero_ahead_branch",
        "stale_14d",
        "stale_7d",
        "active_unmerged",
    ):
        totals[key] = oracle_audit["counts"].get(key, 0) + yaze_audit["counts"].get(key, 0)

    return {
        "schema": CLEANUP_AUDIT_SCHEMA_ID,
        "generated_at": now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "read_only": True,
        "counts": totals,
        "repos": {
            "oracle": oracle_audit,
            "yaze": yaze_audit,
        },
    }


def render_cleanup_audit_text(audit: dict[str, Any]) -> str:
    """Render concise human-readable read-only branch/worktree cleanup audit."""
    c = audit["counts"]
    lines = [
        f"[CleanupAudit] generated_at={audit['generated_at']} read_only={audit['read_only']}",
        (
            f"  Totals: cherry_landed={c.get('squash_or_cherry_landed', 0)} "
            f"clean_0ahead_wt={c.get('clean_zero_ahead_worktree', 0)} "
            f"0ahead_branch={c.get('zero_ahead_branch', 0)} "
            f"stale>14d={c.get('stale_14d', 0)} "
            f"stale>7d={c.get('stale_7d', 0)} "
            f"active={c.get('active_unmerged', 0)}"
        ),
    ]
    for rk in ("oracle", "yaze"):
        repo_data = audit["repos"][rk]
        if not repo_data.get("exists"):
            lines.append(f"  - {rk}: repo unavailable")
            continue
        lines.append(
            f"  - {rk} (base={repo_data['base_ref']}): {repo_data['total_branches']} unmerged branch(es)"
        )
        interesting = [b for b in repo_data["branches"] if b["category"] != "active_unmerged"]
        for b in interesting[:25]:
            wt_note = f" wt={b['worktree']['path']}" if b.get("worktree") else ""
            lines.append(
                f"      [{b['category']}] {b['branch']} ({b['sha']}, +{b['ahead']}/-{b['behind']}, {b['age_days']}d{wt_note})"
            )
        if len(interesting) > 25:
            lines.append(f"      ... and {len(interesting) - 25} more (use --json for full list)")
    return "\n".join(lines)


def render_markdown(manifest: dict[str, Any]) -> str:
    """Render concise Tier A/B/C Markdown manifest with Yaze editability checklist."""
    c = manifest["counts"]
    cr = manifest["counts_by_repo"]
    lines = [
        "# Oracle & Yaze Landing Manifest (Zero-Token Branch Census)",
        "",
        f"Generated: `{manifest['generated_at']}` | Recency window: last `{manifest['recent_days']}` day(s) | Active branch holds: `{manifest.get('active_holds_count', 0)}`",
        "",
        "## Summary",
        f"- **Tier A (`SAFE_TO_MERGE_NOW`):** `{c['SAFE_TO_MERGE_NOW']}` (Oracle: `{cr['oracle']['SAFE_TO_MERGE_NOW']}`, Yaze: `{cr['yaze']['SAFE_TO_MERGE_NOW']}`) — compiles/clean on branch, ready for Integrator Yaze round-trip check & hand-polish.",
        f"- **Tier B (`NEEDS_1_SAFETY_FIX`):** `{c['NEEDS_1_SAFETY_FIX']}` (Oracle: `{cr['oracle']['NEEDS_1_SAFETY_FIX']}`, Yaze: `{cr['yaze']['NEEDS_1_SAFETY_FIX']}`) — spend Orchestrator/Argon/Hydrogen runway resolving listed blocker or committing dirty WIP first.",
        f"- **Tier C (`PARK_SAFELY`):** `{c['PARK_SAFELY']}` (Oracle: `{cr['oracle']['PARK_SAFELY']}`, Yaze: `{cr['yaze']['PARK_SAFELY']}`) — committed cleanly on git refs; safe across quota cutoffs.",
        "",
    ]

    dirty_all = []
    for rk in ("oracle", "yaze"):
        for wt in manifest["repos"][rk].get("dirty_worktrees") or []:
            dirty_all.append((rk, wt))
    if dirty_all:
        lines.append("## Dirty Non-Master Worktrees (Commit WIP Before Cutoff)")
        for rk, wt in dirty_all:
            bname = wt.get("branch") or "(detached)"
            lines.append(f"- `{rk}` `{bname}` ({wt['dirty_count']} dirty file(s)): `{wt['path']}`")
        lines.append("")

    for tier, heading, blurb in (
        (
            "SAFE_TO_MERGE_NOW",
            "Tier A: SAFE_TO_MERGE_NOW (Merge Candidate -> Yaze Round-Trip & Tile16 Polish)",
            "Minor visual/Tile16 tweaks can be edited directly in Yaze once merged onto a candidate branch.",
        ),
        (
            "NEEDS_1_SAFETY_FIX",
            "Tier B: NEEDS_1_SAFETY_FIX (Fix Blocker / Commit WIP / Hold)",
            "Resolve the listed safety defect, commit dirty WIP, or get dialogue approval before merging.",
        ),
    ):
        rows = [b for b in manifest["branches"] if b["tier"] == tier]
        lines.extend([f"## {heading}", blurb, ""])
        if not rows:
            lines.append("_None right now._\n")
            continue
        lines.append("| Repo | Branch | Date | +Ahead/-Behind | Subsystems | Notes / Blocker |")
        lines.append("|---|---|---|---|---|---|")
        for b in rows:
            cats = ", ".join(b["categories"]) or "other"
            note = "; ".join(b["reasons"]) if b["reasons"] else (b["yaze_check_notes"][0] if b["yaze_check_notes"] else b["subject"][:60])
            lines.append(
                f"| `{b['repo_key']}` | `{b['branch']}` (`{b['sha']}`) | {b['date']} | +{b['ahead']}/-{b['behind']} | `{cats}` | {note} |"
            )
        lines.append("")

    parked = [b for b in manifest["branches"] if b["tier"] == "PARK_SAFELY"]
    lines.extend([
        "## Tier C: PARK_SAFELY (Recent 15 Parked Refs; Full List in LANDING_MANIFEST.json)",
        "",
    ])
    for b in parked[:15]:
        lines.append(f"- `{b['repo_key']}` `{b['branch']}` (`{b['sha']}`, {b['date']}, +{b['ahead']}/-{b['behind']}): {b['subject']}")
    if len(parked) > 15:
        lines.append(f"- _...and {len(parked) - 15} older parked refs in JSON._")
    lines.append("")

    lines.extend([
        "## Yaze Editability & Graphics Manageability Round-Trip Checklist",
        "Run on a private copy/worktree before promoting any Tier A batch to `Oracle-of-Secrets.yazeproj`:",
        "```bash",
        "python3 Scripts/Build/check_zscream_overlap.py",
        "python3 Scripts/Generate/sheet_overrides.py --check",
        "z3ed overworld-validate --rom <candidate.sfc> --include-tail",
        "z3ed overworld-doctor --rom <candidate.sfc>",
        "z3ed dungeon-doctor --rom <candidate.sfc> --all",
        "z3ed graphics-doctor --rom <candidate.sfc>",
        f"z3ed project-bundle-verify --bundle {manifest['bundle_dir']}",
        "```",
        "",
    ])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--oos-repo", type=Path, default=DEFAULT_OOS_REPO)
    ap.add_argument("--yaze-repo", type=Path, default=DEFAULT_YAZE_REPO)
    ap.add_argument("--trials-dir", type=Path, default=DEFAULT_TRIALS_DIR)
    ap.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE)
    ap.add_argument(
        "--holds-file",
        type=Path,
        default=None,
        help="Optional JSON branch holds file (defaults to OOS_BRANCH_HOLDS or AFS BRANCH_HOLDS.json)",
    )
    ap.add_argument(
        "--cleanup-audit",
        action="store_true",
        help="Run read-only branch/worktree cleanup audit (cherry-landed, clean 0-ahead, >7d/>14d stale)",
    )
    ap.add_argument("--recent-days", type=int, default=4)
    ap.add_argument("--out-md", type=Path, default=DEFAULT_OUT_MD)
    ap.add_argument("--out-json", type=Path, default=DEFAULT_OUT_JSON)
    ap.add_argument("--write", action="store_true", help="Write LANDING_MANIFEST.md and .json")
    ap.add_argument("--json", action="store_true", help="Emit manifest JSON to stdout")
    args = ap.parse_args(argv)

    if args.cleanup_audit:
        audit = build_cleanup_audit(
            oos_repo=args.oos_repo.expanduser(),
            yaze_repo=args.yaze_repo.expanduser(),
        )
        if args.json:
            print(json.dumps(audit, indent=2))
        else:
            print(render_cleanup_audit_text(audit))
        return 0

    manifest = build_manifest(
        oos_repo=args.oos_repo.expanduser(),
        yaze_repo=args.yaze_repo.expanduser(),
        trials_dir=args.trials_dir.expanduser(),
        bundle_dir=args.bundle.expanduser(),
        holds_file=args.holds_file,
        recent_days=args.recent_days,
    )
    md_text = render_markdown(manifest)

    if args.write:
        args.out_md.expanduser().parent.mkdir(parents=True, exist_ok=True)
        args.out_json.expanduser().parent.mkdir(parents=True, exist_ok=True)
        args.out_md.expanduser().write_text(md_text, encoding="utf-8")
        args.out_json.expanduser().write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(manifest, indent=2))
    else:
        c = manifest["counts"]
        cr = manifest["counts_by_repo"]
        print(
            f"[LandingManifest] TierA(SAFE)={c['SAFE_TO_MERGE_NOW']} "
            f"[oos={cr['oracle']['SAFE_TO_MERGE_NOW']}, yaze={cr['yaze']['SAFE_TO_MERGE_NOW']}] | "
            f"TierB(FIX/WIP)={c['NEEDS_1_SAFETY_FIX']} | TierC(PARK)={c['PARK_SAFELY']} | Holds={manifest['active_holds_count']}"
        )
        if args.write:
            print(f"Wrote: {args.out_md.expanduser()}")
            print(f"Wrote: {args.out_json.expanduser()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
