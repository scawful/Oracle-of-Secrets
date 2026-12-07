#!/usr/bin/env python3
"""Rule-to-check ledger validator and dream-evidence ranker for Oracle of Secrets.

Reads ``Scripts/Agents/RULE_LEDGER.json`` (schema ``oracle.rule_ledger.v1``),
validates that every ``enforced_by`` path exists on disk, and ranks unenforced
rules by how often AFS ``scratchpad/dreams/*/evidence.jsonl`` shows each rule
being broken.

Strictly read-only against the repository and AFS.

Usage:
  python3 Scripts/Agents/rule_ledger.py check [--ledger PATH] [--repo-only] [--strict] [--json]
  python3 Scripts/Agents/rule_ledger.py report [--dreams-dir PATH] [--all] [--json]
  python3 Scripts/Agents/rule_ledger.py list [--status unenforced|enforced|all] [--where WHERE] [--json]
  python3 Scripts/Agents/rule_ledger.py lookup <RULE_ID> [--json]
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import sys
from typing import Any

SCHEMA_ID = "oracle.rule_ledger.v1"
VALID_WHERE = frozenset({"claude", "codex", "agy", "build"})
NEGATIVE_TAGS = frozenset({"stop", "reject", "correction", "repeat", "confusion", "rule"})
RULE_ID_RE = re.compile(r"^[A-Z][A-Z0-9]*-\d{3}$")

DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LEDGER = Path(__file__).resolve().parent / "RULE_LEDGER.json"
DEFAULT_AFS_ROOT = Path.home() / ".context" / "projects" / "oracle-of-secrets"

MAX_EVIDENCE_TEXT_CHARS = 1000

_MARKDOWN_STRIP_RE = re.compile(r"[`*_]")
_WHITESPACE_RE = re.compile(r"\s+")
_ELISION_SPLIT_RE = re.compile(r"\.\.\.|…")


def normalize_quote_text(raw: str) -> str:
    """Strip inline markdown markup (backticks, asterisks, underscores) and collapse whitespace."""
    return _WHITESPACE_RE.sub(" ", _MARKDOWN_STRIP_RE.sub("", raw)).strip()


def quote_matches_source(quote: str, source_text: str) -> tuple[bool, str | None]:
    """Check that ``quote`` (split on '...'/'…' elisions) appears in order in ``source_text``.

    Both ``quote`` segments and ``source_text`` are markdown-stripped and whitespace-collapsed.
    Returns ``(True, None)`` on match or ``(False, missing_segment)`` on mismatch.
    """
    norm_source = normalize_quote_text(source_text)
    segments = [seg for seg in (normalize_quote_text(part) for part in _ELISION_SPLIT_RE.split(quote)) if seg]
    if not segments:
        return False, ""
    cursor = 0
    for seg in segments:
        idx = norm_source.find(seg, cursor)
        if idx == -1:
            return False, seg
        cursor = idx + len(seg)
    return True, None


@dataclass
class CheckResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    skipped_external: list[str] = field(default_factory=list)
    total_rules: int = 0
    enforced_rules: int = 0
    unenforced_rules: int = 0
    checked_enforced_paths: int = 0
    checked_partial_paths: int = 0
    checked_quotes: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "total_rules": self.total_rules,
            "enforced_rules": self.enforced_rules,
            "unenforced_rules": self.unenforced_rules,
            "checked_enforced_paths": self.checked_enforced_paths,
            "checked_partial_paths": self.checked_partial_paths,
            "checked_quotes": self.checked_quotes,
            "errors": self.errors,
            "warnings": self.warnings,
            "skipped_external": self.skipped_external,
        }


def is_external_path(raw: str) -> bool:
    return raw.startswith("AFS:") or raw.startswith("~/") or Path(raw).is_absolute()


def resolve_ledger_path(
    raw: str,
    *,
    repo_root: Path,
    afs_root: Path,
    home_dir: Path,
) -> Path:
    if raw.startswith("AFS:"):
        return (afs_root / raw[4:].lstrip("/")).resolve()
    if raw.startswith("~/"):
        return (home_dir / raw[2:]).resolve()
    p = Path(raw)
    if p.is_absolute():
        return p.resolve()
    return (repo_root / p).resolve()


def normalize_enforced_by(value: Any) -> tuple[bool, list[str], str | None]:
    """Return (is_unenforced, path_list, error_message)."""
    if value == "unenforced":
        return True, [], None
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return False, [], "enforced_by string must be non-empty"
        return False, [stripped], None
    if isinstance(value, list):
        if not value:
            return False, [], "enforced_by list must be non-empty (use 'unenforced' when empty)"
        paths: list[str] = []
        seen: set[str] = set()
        for item in value:
            if not isinstance(item, str) or not item.strip():
                return False, [], f"enforced_by entry must be a non-empty string, got {item!r}"
            if item.strip() == "unenforced":
                return False, [], "enforced_by list must not contain 'unenforced'"
            if item.strip() in seen:
                return False, [], f"duplicate enforced_by path: {item.strip()!r}"
            seen.add(item.strip())
            paths.append(item.strip())
        return False, paths, None
    return False, [], f"enforced_by must be 'unenforced', path string, or list of paths; got {type(value).__name__}"


def load_ledger(path: Path) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"Ledger root must be a JSON object: {path}")
    return data


def _check_source_ref(
    rule_id: str,
    ref: Any,
    *,
    label: str,
    repo_root: Path,
    afs_root: Path,
    home_dir: Path,
    repo_only: bool,
    line_cache: dict[Path, int],
    errors: list[str],
    warnings: list[str],
    skipped_external: list[str],
) -> None:
    if not isinstance(ref, dict):
        errors.append(f"{rule_id}: {label} must be an object")
        return
    src_file = ref.get("file")
    heading = ref.get("heading")
    line_no = ref.get("line")
    if not isinstance(src_file, str) or not src_file.strip():
        errors.append(f"{rule_id}: {label}.file must be a non-empty string")
        return
    if not isinstance(heading, str) or not heading.strip():
        errors.append(f"{rule_id}: {label}.heading must be a non-empty string")
    if not isinstance(line_no, int) or line_no < 1:
        errors.append(f"{rule_id}: {label}.line must be a positive integer")
        return

    if repo_only and is_external_path(src_file):
        skipped_external.append(f"{rule_id} ({label}): {src_file}")
        return

    resolved = resolve_ledger_path(
        src_file, repo_root=repo_root, afs_root=afs_root, home_dir=home_dir
    )
    if not resolved.is_file():
        errors.append(f"{rule_id}: {label}.file missing: {src_file} (resolved: {resolved})")
        return

    if resolved not in line_cache:
        line_cache[resolved] = len(resolved.read_text(encoding="utf-8", errors="replace").splitlines())
    max_lines = line_cache[resolved]
    if line_no > max_lines:
        warnings.append(
            f"{rule_id}: {label}.line {line_no} exceeds {src_file} line count ({max_lines})"
        )


def _validate_regex_list(rule_id: str, field_name: str, items: Any, errors: list[str]) -> None:
    if items is None:
        return
    if not isinstance(items, list) or not all(isinstance(x, str) and x for x in items):
        errors.append(f"{rule_id}: evidence_match.{field_name} must be a list of non-empty regex strings")
        return
    for pat in items:
        try:
            re.compile(pat, re.IGNORECASE)
        except re.error as exc:
            errors.append(f"{rule_id}: invalid regex in evidence_match.{field_name} ({pat!r}): {exc}")


def check_ledger(
    data: dict[str, Any],
    *,
    repo_root: Path = DEFAULT_REPO_ROOT,
    afs_root: Path = DEFAULT_AFS_ROOT,
    home_dir: Path | None = None,
    repo_only: bool = False,
    strict: bool = False,
) -> CheckResult:
    resolved_home = (home_dir or Path.home()).resolve()
    resolved_repo = repo_root.resolve()
    resolved_afs = afs_root.resolve()

    errors: list[str] = []
    warnings: list[str] = []
    skipped_external: list[str] = []
    line_cache: dict[Path, int] = {}
    text_cache: dict[Path, str] = {}

    if data.get("schema") != SCHEMA_ID:
        errors.append(f"schema must be {SCHEMA_ID!r}, got {data.get('schema')!r}")

    rules = data.get("rules")
    if not isinstance(rules, list) or not rules:
        errors.append("rules must be a non-empty list")
        return CheckResult(ok=False, errors=errors, warnings=warnings)

    known_findings = data.get("known_findings", [])
    if not isinstance(known_findings, list):
        errors.append("known_findings must be a list when present")

    seen_ids: set[str] = set()
    enforced_count = 0
    unenforced_count = 0
    checked_enforced_paths = 0
    checked_partial_paths = 0
    checked_quotes = 0

    for idx, entry in enumerate(rules):
        if not isinstance(entry, dict):
            errors.append(f"rules[{idx}] must be an object")
            continue

        rule_id = entry.get("id")
        if not isinstance(rule_id, str) or not RULE_ID_RE.match(rule_id):
            errors.append(f"rules[{idx}].id invalid ({rule_id!r}); expected e.g. ROM-001")
            rule_id = f"rules[{idx}]"
        elif rule_id in seen_ids:
            errors.append(f"duplicate rule id: {rule_id}")
        else:
            seen_ids.add(rule_id)

        text = entry.get("text")
        if not isinstance(text, str) or not text.strip():
            errors.append(f"{rule_id}: text must be a non-empty one-line string")
        elif "\n" in text:
            errors.append(f"{rule_id}: text must be a single line")

        quote = entry.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            errors.append(f"{rule_id}: quote must be a non-empty string")

        source = entry.get("source")
        _check_source_ref(
            rule_id,
            source,
            label="source",
            repo_root=resolved_repo,
            afs_root=resolved_afs,
            home_dir=resolved_home,
            repo_only=repo_only,
            line_cache=line_cache,
            errors=errors,
            warnings=warnings,
            skipped_external=skipped_external,
        )
        if isinstance(source, dict) and isinstance(quote, str) and quote.strip():
            src_file = source.get("file")
            if isinstance(src_file, str) and src_file.strip():
                if repo_only and is_external_path(src_file):
                    skipped_external.append(f"{rule_id} (quote): {src_file}")
                else:
                    resolved_src = resolve_ledger_path(
                        src_file, repo_root=resolved_repo, afs_root=resolved_afs, home_dir=resolved_home
                    )
                    if resolved_src.is_file():
                        if resolved_src not in text_cache:
                            text_cache[resolved_src] = resolved_src.read_text(encoding="utf-8", errors="replace")
                        checked_quotes += 1
                        matched, missing_seg = quote_matches_source(quote, text_cache[resolved_src])
                        if not matched:
                            errors.append(
                                f"{rule_id}: quote not found in {src_file}: {missing_seg!r}"
                            )
        if isinstance(source, dict) and "also_in" in source:
            also_in = source["also_in"]
            if not isinstance(also_in, list):
                errors.append(f"{rule_id}: source.also_in must be a list")
            else:
                for aidx, alt in enumerate(also_in):
                    _check_source_ref(
                        rule_id,
                        alt,
                        label=f"source.also_in[{aidx}]",
                        repo_root=resolved_repo,
                        afs_root=resolved_afs,
                        home_dir=resolved_home,
                        repo_only=repo_only,
                        line_cache=line_cache,
                        errors=errors,
                        warnings=warnings,
                        skipped_external=skipped_external,
                    )

        is_unenforced, enforced_paths, eb_err = normalize_enforced_by(entry.get("enforced_by"))
        if eb_err:
            errors.append(f"{rule_id}: {eb_err}")

        enforced_where = entry.get("enforced_where")
        if not isinstance(enforced_where, list):
            errors.append(f"{rule_id}: enforced_where must be a list")
            enforced_where_set: set[str] = set()
        else:
            bad_where = [w for w in enforced_where if w not in VALID_WHERE]
            if bad_where:
                errors.append(
                    f"{rule_id}: invalid enforced_where values {bad_where!r}; allowed: {sorted(VALID_WHERE)}"
                )
            if len(enforced_where) != len(set(enforced_where)):
                errors.append(f"{rule_id}: duplicate values in enforced_where: {enforced_where!r}")
            enforced_where_set = set(enforced_where)

        if not eb_err:
            if is_unenforced:
                unenforced_count += 1
                if enforced_where_set:
                    errors.append(
                        f"{rule_id}: unenforced rule must have empty enforced_where, got {enforced_where!r}"
                    )
            else:
                enforced_count += 1
                if not enforced_where_set:
                    errors.append(f"{rule_id}: enforced rule must list at least one enforced_where target")

        missing_where = entry.get("missing_where")
        if missing_where is not None:
            if not isinstance(missing_where, list):
                errors.append(f"{rule_id}: missing_where must be a list")
            else:
                bad_mw = [w for w in missing_where if w not in VALID_WHERE]
                if bad_mw:
                    errors.append(f"{rule_id}: invalid missing_where values {bad_mw!r}")
                overlap = enforced_where_set.intersection(missing_where)
                if overlap:
                    errors.append(
                        f"{rule_id}: enforced_where and missing_where overlap on {sorted(overlap)}"
                    )

        for raw_path in enforced_paths:
            if repo_only and is_external_path(raw_path):
                skipped_external.append(f"{rule_id} (enforced_by): {raw_path}")
                continue
            resolved = resolve_ledger_path(
                raw_path, repo_root=resolved_repo, afs_root=resolved_afs, home_dir=resolved_home
            )
            checked_enforced_paths += 1
            if not resolved.exists():
                errors.append(
                    f"{rule_id}: missing enforced_by path: {raw_path} (resolved: {resolved})"
                )

        partial_tools = entry.get("partial_tools")
        if partial_tools is not None:
            if not isinstance(partial_tools, list) or not all(
                isinstance(x, str) and x.strip() for x in partial_tools
            ):
                errors.append(f"{rule_id}: partial_tools must be a list of non-empty path strings")
            else:
                for raw_tool in partial_tools:
                    if repo_only and is_external_path(raw_tool):
                        skipped_external.append(f"{rule_id} (partial_tools): {raw_tool}")
                        continue
                    resolved = resolve_ledger_path(
                        raw_tool,
                        repo_root=resolved_repo,
                        afs_root=resolved_afs,
                        home_dir=resolved_home,
                    )
                    checked_partial_paths += 1
                    if not resolved.exists():
                        warnings.append(
                            f"{rule_id}: missing partial_tools path: {raw_tool} (resolved: {resolved})"
                        )

        ev_match = entry.get("evidence_match")
        if ev_match is not None:
            if not isinstance(ev_match, dict):
                errors.append(f"{rule_id}: evidence_match must be an object")
            else:
                _validate_regex_list(rule_id, "any_regex", ev_match.get("any_regex"), errors)
                _validate_regex_list(rule_id, "exclude_regex", ev_match.get("exclude_regex"), errors)
                pairs = ev_match.get("pair_regex")
                if pairs is not None:
                    if not isinstance(pairs, list):
                        errors.append(f"{rule_id}: evidence_match.pair_regex must be a list")
                    else:
                        for pidx, pair in enumerate(pairs):
                            if not isinstance(pair, dict) or not isinstance(pair.get("text"), str) or not isinstance(pair.get("prev"), str):
                                errors.append(
                                    f"{rule_id}: evidence_match.pair_regex[{pidx}] must have 'text' and 'prev' strings"
                                )
                                continue
                            for key in ("text", "prev"):
                                try:
                                    re.compile(pair[key], re.IGNORECASE)
                                except re.error as exc:
                                    errors.append(
                                        f"{rule_id}: invalid regex in pair_regex[{pidx}].{key}: {exc}"
                                    )

    ok = not errors and (not strict or not warnings)
    return CheckResult(
        ok=ok,
        errors=errors,
        warnings=warnings,
        skipped_external=skipped_external,
        total_rules=len(rules),
        enforced_rules=enforced_count,
        unenforced_rules=unenforced_count,
        checked_enforced_paths=checked_enforced_paths,
        checked_partial_paths=checked_partial_paths,
        checked_quotes=checked_quotes,
    )


def _compile_rule_matcher(entry: dict[str, Any]) -> dict[str, Any] | None:
    spec = entry.get("evidence_match")
    if not isinstance(spec, dict):
        return None
    any_re = [re.compile(p, re.IGNORECASE) for p in (spec.get("any_regex") or [])]
    excl_re = [re.compile(p, re.IGNORECASE) for p in (spec.get("exclude_regex") or [])]
    pair_re = [
        (re.compile(p["text"], re.IGNORECASE), re.compile(p["prev"], re.IGNORECASE))
        for p in (spec.get("pair_regex") or [])
    ]
    if not any_re and not pair_re:
        return None
    return {
        "any_re": any_re,
        "excl_re": excl_re,
        "pair_re": pair_re,
        "require_negative_tag": bool(spec.get("require_negative_tag", False)),
    }


def _row_matches(matcher: dict[str, Any], text: str, prev_tail: str, tags: list[str]) -> bool:
    if matcher["require_negative_tag"] and not NEGATIVE_TAGS.intersection(tags):
        return False
    for pat in matcher["excl_re"]:
        if pat.search(text):
            return False
    for pat in matcher["any_re"]:
        if pat.search(text):
            return True
    for text_pat, prev_pat in matcher["pair_re"]:
        if text_pat.search(text) and prev_pat.search(prev_tail):
            return True
    return False


def scan_dream_evidence(
    data: dict[str, Any],
    *,
    dreams_dir: Path,
    max_samples: int = 3,
) -> dict[str, Any]:
    """Scan ``<dreams_dir>/*/evidence.jsonl`` read-only and rank rule hits."""
    rules = data.get("rules") or []
    matchers: dict[str, dict[str, Any]] = {}
    for entry in rules:
        m = _compile_rule_matcher(entry)
        if m is not None:
            matchers[entry["id"]] = m

    evidence_files = sorted(dreams_dir.glob("*/evidence.jsonl")) if dreams_dir.is_dir() else []
    hits_by_rule: dict[str, list[dict[str, Any]]] = {entry["id"]: [] for entry in rules}
    total_rows = 0
    scanned_rows = 0

    for ev_file in evidence_files:
        run_date = ev_file.parent.name
        raw_lines = ev_file.read_text(encoding="utf-8", errors="replace").splitlines()
        for line_no, raw_line in enumerate(raw_lines, 1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                row = json.loads(stripped)
            except json.JSONDecodeError:
                continue
            if not isinstance(row, dict):
                continue
            total_rows += 1
            text = row.get("text")
            if not isinstance(text, str):
                continue
            text_clean = text.strip()
            if not text_clean or text_clean.startswith("[Image:") or len(text_clean) > MAX_EVIDENCE_TEXT_CHARS:
                continue
            scanned_rows += 1
            prev_tail = row.get("prev_assistant_tail") or ""
            if not isinstance(prev_tail, str):
                prev_tail = ""
            tags = row.get("tags") or []
            if not isinstance(tags, list):
                tags = []
            session = str(row.get("session") or "")
            ts = str(row.get("ts") or "")

            for rule_id, matcher in matchers.items():
                if _row_matches(matcher, text_clean, prev_tail, tags):
                    hits_by_rule[rule_id].append(
                        {
                            "ref": f"{run_date}:{line_no}",
                            "date": run_date,
                            "ts": ts,
                            "session": session,
                            "tags": tags,
                            "text": text_clean.replace("\n", " ")[:220],
                        }
                    )

    where_counts: dict[str, int] = {w: 0 for w in sorted(VALID_WHERE)}
    unenforced_ranked: list[dict[str, Any]] = []
    enforced_with_hits: list[dict[str, Any]] = []
    enforced_total = 0
    unenforced_total = 0

    for entry in rules:
        rule_id = entry["id"]
        is_unenforced, enforced_paths, _ = normalize_enforced_by(entry.get("enforced_by"))
        for w in entry.get("enforced_where") or []:
            if w in where_counts:
                where_counts[w] += 1
        rule_hits = hits_by_rule.get(rule_id, [])
        distinct_sessions = len({h["session"] for h in rule_hits if h["session"]})
        dates = sorted({h["date"] for h in rule_hits})
        summary_row = {
            "id": rule_id,
            "text": entry["text"],
            "source": f"{entry['source']['file']}:{entry['source']['line']}",
            "heading": entry["source"]["heading"],
            "enforced_by": entry["enforced_by"],
            "enforced_where": entry.get("enforced_where") or [],
            "missing_where": entry.get("missing_where") or [],
            "partial_tools": entry.get("partial_tools") or [],
            "hit_count": len(rule_hits),
            "distinct_sessions": distinct_sessions,
            "first_date": dates[0] if dates else None,
            "last_date": dates[-1] if dates else None,
            "samples": rule_hits[:max_samples],
        }
        if is_unenforced:
            unenforced_total += 1
            unenforced_ranked.append(summary_row)
        else:
            enforced_total += 1
            if rule_hits:
                enforced_with_hits.append(summary_row)

    unenforced_ranked.sort(key=lambda r: (-r["hit_count"], -r["distinct_sessions"], r["id"]))
    enforced_with_hits.sort(key=lambda r: (-r["hit_count"], -r["distinct_sessions"], r["id"]))

    return {
        "schema": SCHEMA_ID,
        "dreams_dir": str(dreams_dir),
        "evidence_files_scanned": len(evidence_files),
        "total_evidence_rows": total_rows,
        "evaluated_evidence_rows": scanned_rows,
        "summary": {
            "total_rules": len(rules),
            "enforced_rules": enforced_total,
            "unenforced_rules": unenforced_total,
            "unenforced_with_dream_hits": sum(1 for r in unenforced_ranked if r["hit_count"] > 0),
            "enforced_with_dream_hits": len(enforced_with_hits),
            "enforced_where_counts": where_counts,
        },
        "known_findings": data.get("known_findings") or [],
        "unenforced_ranked": unenforced_ranked,
        "enforced_with_hits": enforced_with_hits,
    }


def format_report_markdown(report: dict[str, Any], *, include_zero: bool = False) -> str:
    s = report["summary"]
    lines: list[str] = [
        "# Oracle Rule-to-Check Ledger Report",
        "",
        f"- **Rules:** {s['total_rules']} total ({s['enforced_rules']} enforced, {s['unenforced_rules']} unenforced)",
        f"- **Coverage by surface:** "
        + ", ".join(f"{k}={v}" for k, v in sorted(s["enforced_where_counts"].items())),
        f"- **Dream evidence scanned:** {report['evidence_files_scanned']} runs, "
        f"{report['evaluated_evidence_rows']}/{report['total_evidence_rows']} user rows evaluated "
        f"(`{report['dreams_dir']}`)",
        f"- **Unenforced rules broken in dream evidence:** {s['unenforced_with_dream_hits']}/{s['unenforced_rules']}",
        "",
        "## Unenforced Rules Ranked by Dream Evidence Violations",
        "",
        "| Rank | Rule | Hits | Sessions | Date Span | Rule Summary | Partial Tools |",
        "|---:|---|---:|---:|---|---|---|",
    ]
    shown = [
        r for r in report["unenforced_ranked"]
        if include_zero or r["hit_count"] > 0
    ]
    for idx, row in enumerate(shown, 1):
        span = (
            f"{row['first_date']}..{row['last_date']}"
            if row["first_date"] and row["first_date"] != row["last_date"]
            else (row["first_date"] or "—")
        )
        tools = ", ".join(f"`{t}`" for t in row["partial_tools"]) if row["partial_tools"] else "—"
        lines.append(
            f"| {idx} | `{row['id']}` | {row['hit_count']} | {row['distinct_sessions']} | "
            f"{span} | {row['text']} | {tools} |"
        )

    zero_count = sum(1 for r in report["unenforced_ranked"] if r["hit_count"] == 0)
    if not include_zero and zero_count:
        lines.append("")
        lines.append(
            f"*(Plus {zero_count} unenforced rules with 0 matched hits in `evidence.jsonl`; pass `--all` to list them.)*"
        )

    hit_rows = [r for r in report["unenforced_ranked"] if r["hit_count"] > 0]
    if hit_rows:
        lines.extend(["", "### Sample Evidence Quotes (Unenforced Rules)", ""])
        for row in hit_rows:
            lines.append(f"- **`{row['id']}`** ({row['hit_count']} hits, {row['source']}):")
            for sample in row["samples"]:
                lines.append(f"  - `{sample['ref']}`: \"{sample['text']}\"")

    if report["enforced_with_hits"]:
        lines.extend([
            "",
            "## Enforced Rules Still Broken in Dream Evidence (Coverage Gaps / Drift)",
            "",
            "| Rule | Hits | Enforced Where | Missing Where | Rule Summary |",
            "|---|---:|---|---|---|",
        ])
        for row in report["enforced_with_hits"]:
            ew = ", ".join(row["enforced_where"]) or "—"
            mw = ", ".join(row["missing_where"]) or "—"
            lines.append(
                f"| `{row['id']}` | {row['hit_count']} | {ew} | {mw} | {row['text']} |"
            )

    if report["known_findings"]:
        lines.extend(["", "## Known Findings", ""])
        for kf in report["known_findings"]:
            if isinstance(kf, dict):
                lines.append(
                    f"- **{kf.get('id', 'FINDING')}** ({kf.get('source', '')}, {kf.get('recorded_at', '')}): "
                    f"{kf.get('summary', '')}"
                )
            else:
                lines.append(f"- {kf}")

    return "\n".join(lines) + "\n"


def _cmd_check(args: argparse.Namespace) -> int:
    data = load_ledger(Path(args.ledger))
    result = check_ledger(
        data,
        repo_root=Path(args.repo_root),
        afs_root=Path(args.afs_root),
        home_dir=Path(args.home_dir) if args.home_dir else None,
        repo_only=args.repo_only,
        strict=args.strict,
    )
    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
    else:
        status = "PASS" if result.ok else "FAIL"
        print(
            f"[{status}] rule_ledger check: {result.total_rules} rules "
            f"({result.enforced_rules} enforced, {result.unenforced_rules} unenforced), "
            f"{result.checked_enforced_paths} enforced_by paths checked, "
            f"{result.checked_partial_paths} partial_tools paths checked, "
            f"{result.checked_quotes} quotes checked, "
            f"{len(result.errors)} errors, {len(result.warnings)} warnings"
        )
        for err in result.errors:
            print(f"  ERROR: {err}")
        for warn in result.warnings:
            print(f"  WARN:  {warn}")
        if args.verbose and result.skipped_external:
            for item in result.skipped_external:
                print(f"  SKIP:  {item}")
    return 0 if result.ok else 1


def _cmd_report(args: argparse.Namespace) -> int:
    data = load_ledger(Path(args.ledger))
    dreams_dir = (
        Path(args.dreams_dir)
        if args.dreams_dir
        else Path(args.afs_root) / "scratchpad" / "dreams"
    )
    report = scan_dream_evidence(data, dreams_dir=dreams_dir, max_samples=args.max_samples)
    if args.json:
        output = json.dumps(report, indent=2) + "\n"
    else:
        output = format_report_markdown(report, include_zero=args.all)
    if args.out:
        Path(args.out).write_text(output, encoding="utf-8")
    else:
        sys.stdout.write(output)
    return 0


def _cmd_list(args: argparse.Namespace) -> int:
    data = load_ledger(Path(args.ledger))
    rows = []
    for entry in data.get("rules") or []:
        is_unenforced, _, _ = normalize_enforced_by(entry.get("enforced_by"))
        if args.status == "unenforced" and not is_unenforced:
            continue
        if args.status == "enforced" and is_unenforced:
            continue
        if args.where and args.where not in (entry.get("enforced_where") or []):
            continue
        if args.domain and not str(entry.get("id", "")).startswith(f"{args.domain.upper()}-"):
            continue
        rows.append(entry)

    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        for entry in rows:
            where = ",".join(entry.get("enforced_where") or []) or "unenforced"
            print(f"{entry['id']:<10} [{where:<22}] {entry['source']['file']}:{entry['source']['line']} — {entry['text']}")
        print(f"Total: {len(rows)} rules")
    return 0


def _cmd_lookup(args: argparse.Namespace) -> int:
    data = load_ledger(Path(args.ledger))
    target = args.rule_id.strip().upper()
    for entry in data.get("rules") or []:
        if str(entry.get("id", "")).upper() == target:
            if args.json:
                print(json.dumps(entry, indent=2))
            else:
                print(f"{entry['id']} — {entry['text']}")
                print(f"  Source:   {entry['source']['file']} ({entry['source']['heading']}, L{entry['source']['line']})")
                print(f"  Quote:    \"{entry['quote']}\"")
                print(f"  Enforced: {entry['enforced_by']}")
                print(f"  Where:    {entry.get('enforced_where') or []}")
                if entry.get("missing_where"):
                    print(f"  Missing:  {entry['missing_where']}")
                if entry.get("partial_tools"):
                    print(f"  Partial:  {entry['partial_tools']}")
                if entry.get("notes"):
                    print(f"  Notes:    {entry['notes']}")
            return 0
    print(f"ERROR: rule id not found: {target}", file=sys.stderr)
    return 1


def _add_common_args(parser: argparse.ArgumentParser, *, suppress_defaults: bool = False) -> None:
    d_ledger = argparse.SUPPRESS if suppress_defaults else str(DEFAULT_LEDGER)
    d_repo = argparse.SUPPRESS if suppress_defaults else str(DEFAULT_REPO_ROOT)
    d_afs = argparse.SUPPRESS if suppress_defaults else str(DEFAULT_AFS_ROOT)
    d_home = argparse.SUPPRESS if suppress_defaults else ""
    parser.add_argument(
        "--ledger",
        default=d_ledger,
        help="Path to RULE_LEDGER.json (default: Scripts/Agents/RULE_LEDGER.json)",
    )
    parser.add_argument(
        "--repo-root",
        default=d_repo,
        help="Repository root for resolving repo-relative paths",
    )
    parser.add_argument(
        "--afs-root",
        default=d_afs,
        help="AFS project root for resolving AFS: paths and scratchpad/dreams",
    )
    parser.add_argument(
        "--home-dir",
        default=d_home,
        help="Override home directory for resolving ~/ paths (testing)",
    )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Oracle of Secrets rule-to-check ledger validator and dream-evidence ranker."
    )
    _add_common_args(p, suppress_defaults=False)

    sub = p.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="Validate ledger schema and verify every enforced_by path exists")
    _add_common_args(p_check, suppress_defaults=True)
    p_check.add_argument("--repo-only", action="store_true", help="Skip existence checks for ~/ and AFS: paths")
    p_check.add_argument("--strict", action="store_true", help="Treat warnings (e.g. missing partial_tools) as errors")
    p_check.add_argument("--verbose", action="store_true", help="Print skipped external paths")
    p_check.add_argument("--json", action="store_true", help="Emit machine-readable JSON")
    p_check.set_defaults(func=_cmd_check)

    p_rep = sub.add_parser("report", help="Rank unenforced rules by dream evidence.jsonl violation counts")
    _add_common_args(p_rep, suppress_defaults=True)
    p_rep.add_argument("--dreams-dir", default="", help="Override dreams directory (default: <afs-root>/scratchpad/dreams)")
    p_rep.add_argument("--all", action="store_true", help="Include unenforced rules with 0 matched hits")
    p_rep.add_argument("--max-samples", type=int, default=3, help="Max sample quotes per rule (default: 3)")
    p_rep.add_argument("--json", action="store_true", help="Emit machine-readable JSON")
    p_rep.add_argument("--out", default="", help="Optional output file path")
    p_rep.set_defaults(func=_cmd_report)

    p_list = sub.add_parser("list", help="List rules filtered by enforcement status, surface, or domain")
    _add_common_args(p_list, suppress_defaults=True)
    p_list.add_argument("--status", choices=("all", "enforced", "unenforced"), default="all")
    p_list.add_argument("--where", choices=sorted(VALID_WHERE), default="")
    p_list.add_argument("--domain", default="", help="Filter by rule prefix (e.g. ROM, ART, QA, BUILD, COORD, DBG)")
    p_list.add_argument("--json", action="store_true")
    p_list.set_defaults(func=_cmd_list)

    p_lkp = sub.add_parser("lookup", help="Show full entry for one rule ID")
    _add_common_args(p_lkp, suppress_defaults=True)
    p_lkp.add_argument("rule_id")
    p_lkp.add_argument("--json", action="store_true")
    p_lkp.set_defaults(func=_cmd_lookup)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
