#!/usr/bin/env python3
"""Parallel test runner for Oracle of Secrets ``Tests/`` and ``Scripts/*/tests``.

Supports concurrent subprocess execution (``--jobs N``), glob filtering
(``--pattern``), git-diff scoping/prioritization (``--changed-from <ref>``),
machine-readable JSON output (``--json``), top-10 slowest timing breakdown, and
strict nonzero exit on any failure, error, or timeout.
"""
from __future__ import annotations

import argparse
import ast
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
import fnmatch
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Iterable, Sequence


TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
_DEFAULT_JOBS = min(max(os.cpu_count() or 4, 1), 8)

_UNITTEST_RAN_RE = re.compile(r"^Ran\s+(\d+)\s+tests?\s+in\s+", re.MULTILINE)
_UNITTEST_SKIP_RE = re.compile(r"\bskipped=(\d+)\b")
_UNITTEST_FAIL_RE = re.compile(r"\bfailures=(\d+)\b")
_UNITTEST_ERR_RE = re.compile(r"\berrors=(\d+)\b")

_SKIP_SELF_NAMES = {"_lakesnes_cache.py", "run_fast_tests.py"}

# Unit suites that live next to the tools they cover: Scripts/<Area>/tests/.
SCRIPTS_DIR = REPO_ROOT / "Scripts"
SCRIPT_TESTS_GLOB = "*/tests"


@dataclass
class TestPlanItem:
    path: Path
    rel_path: str
    mode: str  # "unittest", "script", "cli_skipped", "non_test"
    reason: str = ""
    impacted: bool = False


@dataclass
class TestResult:
    file: str
    mode: str
    status: str  # "passed", "failed", "error", "skipped"
    duration_s: float
    returncode: int
    tests_run: int = 0
    skipped_cases: int = 0
    failures: int = 0
    errors: int = 0
    impacted: bool = False
    reason: str = ""
    output_tail: str = ""


def _ast_has_required_cli_arg(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            is_add_arg = (
                isinstance(func, ast.Attribute) and func.attr == "add_argument"
            ) or (isinstance(func, ast.Name) and func.id == "add_argument")
            if not is_add_arg:
                continue
            for kw in node.keywords:
                if (
                    kw.arg == "required"
                    and isinstance(kw.value, ast.Constant)
                    and kw.value.value is True
                ):
                    return True
    return False


def _ast_has_unittest(tree: ast.AST, raw_text: str) -> bool:
    if "unittest" not in raw_text:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for base in node.bases:
                if isinstance(base, ast.Attribute) and base.attr == "TestCase":
                    return True
                if isinstance(base, ast.Name) and base.id == "TestCase":
                    return True
        if isinstance(node, ast.Attribute) and node.attr == "main":
            if isinstance(node.value, ast.Name) and node.value.id == "unittest":
                return True
    return False


def _rel_repo_path(path: Path) -> str:
    try:
        return path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return str(path)


def classify_test_file(path: Path, *, include_cli: bool = False) -> TestPlanItem:
    path = path.resolve()
    rel_path = _rel_repo_path(path)
    raw_text = path.read_text(encoding="utf-8", errors="ignore")
    try:
        tree = ast.parse(raw_text, filename=str(path))
    except SyntaxError as exc:
        return TestPlanItem(
            path=path,
            rel_path=rel_path,
            mode="script",
            reason=f"SyntaxError during AST inspection: {exc}",
        )

    if _ast_has_unittest(tree, raw_text):
        return TestPlanItem(path=path, rel_path=rel_path, mode="unittest")

    has_test_funcs = any(
        isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
        for node in getattr(tree, "body", [])
    )
    has_main = 'if __name__ == "__main__"' in raw_text or "if __name__ == '__main__'" in raw_text
    has_required_cli = _ast_has_required_cli_arg(tree)

    if has_required_cli and not include_cli:
        return TestPlanItem(
            path=path,
            rel_path=rel_path,
            mode="cli_skipped",
            reason="CLI harness requires explicit arguments (required=True)",
        )

    if has_test_funcs or has_main:
        return TestPlanItem(path=path, rel_path=rel_path, mode="script")

    return TestPlanItem(
        path=path,
        rel_path=rel_path,
        mode="non_test",
        reason="No unittest.TestCase or executable entrypoint",
    )


def _matches_pattern(path: Path, pattern: str) -> bool:
    names = [path.name, path.relative_to(REPO_ROOT).as_posix()]
    try:
        names.append(path.relative_to(TESTS_DIR).as_posix())
    except ValueError:
        pass
    return any(fnmatch.fnmatch(name, pattern) for name in names)


def discover_script_test_files(pattern: str) -> list[Path]:
    """Return matching test files directly under ``Scripts/*/tests``."""
    found: list[Path] = []
    for tests_dir in sorted(SCRIPTS_DIR.glob(SCRIPT_TESTS_GLOB)):
        if not tests_dir.is_dir():
            continue
        for p in sorted(tests_dir.iterdir()):
            if not p.is_file() or p.suffix != ".py" or p.name in _SKIP_SELF_NAMES:
                continue
            if _matches_pattern(p, pattern):
                found.append(p)
    return found


def discover_test_files(
    pattern: str, *, recursive: bool = False, include_scripts: bool = True
) -> list[Path]:
    candidates: list[Path] = []
    if recursive or "**" in pattern:
        tests_iter = sorted(TESTS_DIR.rglob("*.py"))
    else:
        tests_iter = sorted(TESTS_DIR.iterdir())
    for p in tests_iter:
        if not p.is_file() or p.suffix != ".py" or p.name in _SKIP_SELF_NAMES:
            continue
        if _matches_pattern(p, pattern):
            candidates.append(p)
    if include_scripts:
        candidates.extend(discover_script_test_files(pattern))
    return candidates


def _git_changed_paths(git_ref: str) -> set[str]:
    diff_proc = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "diff", "--name-only", git_ref],
        capture_output=True,
        text=True,
        check=False,
    )
    if diff_proc.returncode != 0:
        raise RuntimeError(
            f"git diff --name-only {git_ref} failed ({diff_proc.returncode}): "
            f"{diff_proc.stderr.strip()}"
        )
    changed = {
        line.strip()
        for line in diff_proc.stdout.splitlines()
        if line.strip()
    }
    status_proc = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "status", "--porcelain"],
        capture_output=True,
        text=True,
        check=False,
    )
    if status_proc.returncode == 0:
        for line in status_proc.stdout.splitlines():
            if len(line) >= 4:
                entry = line[3:].strip()
                if " -> " in entry:
                    entry = entry.split(" -> ", 1)[1].strip()
                if entry:
                    changed.add(entry)
    return changed


def _is_impacted(path: Path, text: str, changed_paths: set[str]) -> bool:
    rel_repo = _rel_repo_path(path.resolve())
    if rel_repo in changed_paths:
        return True

    for changed in changed_paths:
        cp = Path(changed)
        if cp.name == "__init__.py":
            continue
        if changed in text:
            return True
        if cp.suffix in {".asm", ".inc", ".json", ".4bpp", ".3bpp", ".bin"}:
            if cp.name in text:
                return True
        elif cp.suffix == ".py" and changed.startswith("Tests/"):
            stem = cp.stem
            if stem == "_lakesnes_cache" and (
                "_lakesnes_cache" in text or "lakesnes" in text.lower()
            ):
                return True
            if re.search(rf"\b{re.escape(stem)}\b", text):
                return True
        elif cp.suffix == ".py" and changed.startswith("Scripts/"):
            if cp.name in text or cp.stem in text:
                return True
    return False


def _tail_text(stdout: str, stderr: str, max_lines: int = 25) -> str:
    combined = "\n".join(part for part in (stdout.strip(), stderr.strip()) if part)
    if not combined:
        return ""
    lines = combined.splitlines()
    return "\n".join(lines[-max_lines:])


def _run_one(item: TestPlanItem, *, timeout_s: float) -> TestResult:
    if item.mode in ("cli_skipped", "non_test"):
        return TestResult(
            file=item.rel_path,
            mode=item.mode,
            status="skipped",
            duration_s=0.0,
            returncode=0,
            impacted=item.impacted,
            reason=item.reason,
        )

    if item.mode == "unittest":
        if Path(item.rel_path).is_absolute():
            run_cwd = str(item.path.parent)
            target = item.path.name
        else:
            run_cwd = str(REPO_ROOT)
            target = item.rel_path
        cmd = [sys.executable, "-m", "unittest", target, "-v"]
    else:
        run_cwd = str(REPO_ROOT)
        cmd = [sys.executable, str(item.path)]

    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    existing_pp = env.get("PYTHONPATH", "")
    pp_parts = [str(TESTS_DIR), str(REPO_ROOT)]
    if item.path.parent != TESTS_DIR:
        # Scripts/*/tests files import sibling fixtures by bare module name.
        pp_parts.append(str(item.path.parent))
    if existing_pp:
        pp_parts.append(existing_pp)
    env["PYTHONPATH"] = os.pathsep.join(pp_parts)

    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            cwd=run_cwd,
            env=env,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout_s,
            check=False,
        )
        elapsed = time.monotonic() - t0
    except subprocess.TimeoutExpired as exc:
        elapsed = time.monotonic() - t0
        out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        err = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return TestResult(
            file=item.rel_path,
            mode=item.mode,
            status="error",
            duration_s=round(elapsed, 4),
            returncode=124,
            impacted=item.impacted,
            reason=f"Timed out after {timeout_s:.1f}s",
            output_tail=_tail_text(out, err),
        )

    combined = f"{proc.stdout}\n{proc.stderr}"
    tests_run = 0
    skipped_cases = 0
    failures = 0
    errors = 0

    if item.mode == "unittest":
        m_ran = _UNITTEST_RAN_RE.search(combined)
        if m_ran:
            tests_run = int(m_ran.group(1))
        m_skip = _UNITTEST_SKIP_RE.search(combined)
        if m_skip:
            skipped_cases = int(m_skip.group(1))
        m_fail = _UNITTEST_FAIL_RE.search(combined)
        if m_fail:
            failures = int(m_fail.group(1))
        m_err = _UNITTEST_ERR_RE.search(combined)
        if m_err:
            errors = int(m_err.group(1))

    if proc.returncode == 0:
        if item.mode == "unittest" and (
            tests_run == 0 or (tests_run > 0 and skipped_cases >= tests_run)
        ):
            status = "skipped"
            reason = (
                "Ran 0 unittest cases"
                if tests_run == 0
                else f"All {tests_run} unittest cases skipped"
            )
        else:
            status = "passed"
            reason = ""
        tail = ""
    else:
        if errors > 0 or (failures == 0 and "FAIL:" not in combined):
            status = "error"
        else:
            status = "failed"
        reason = f"Exited with code {proc.returncode}"
        tail = _tail_text(proc.stdout, proc.stderr)

    return TestResult(
        file=item.rel_path,
        mode=item.mode,
        status=status,
        duration_s=round(elapsed, 4),
        returncode=proc.returncode,
        tests_run=tests_run,
        skipped_cases=skipped_cases,
        failures=failures,
        errors=errors,
        impacted=item.impacted,
        reason=reason,
        output_tail=tail,
    )


def resolve_explicit_files(paths: Iterable[str | Path]) -> list[Path]:
    resolved: list[Path] = []
    seen: set[Path] = set()
    for raw in paths:
        cand = Path(raw)
        if not cand.is_absolute():
            repo_cand = REPO_ROOT / cand
            tests_cand = TESTS_DIR / cand
            cand = repo_cand if repo_cand.exists() else tests_cand
        cand = cand.resolve()
        if not cand.is_file():
            raise FileNotFoundError(f"Test file not found: {raw}")
        if cand not in seen:
            seen.add(cand)
            resolved.append(cand)
    return resolved


def run_suite(
    *,
    jobs: int = _DEFAULT_JOBS,
    pattern: str = "test_*.py",
    files: Sequence[str | Path] | None = None,
    changed_from: str | None = None,
    changed_mode: str = "filter",
    recursive: bool = False,
    include_scripts: bool = True,
    include_cli: bool = False,
    fail_fast: bool = False,
    timeout_s: float = 180.0,
    verbose: bool = False,
    stream_progress: bool = True,
) -> dict:
    discovered = (
        resolve_explicit_files(files)
        if files is not None
        else discover_test_files(
            pattern, recursive=recursive, include_scripts=include_scripts
        )
    )
    changed_paths: set[str] | None = None
    if changed_from:
        changed_paths = _git_changed_paths(changed_from)

    plan: list[TestPlanItem] = []
    for path in discovered:
        item = classify_test_file(path, include_cli=include_cli)
        if changed_paths is not None:
            txt = path.read_text(encoding="utf-8", errors="ignore")
            item.impacted = _is_impacted(path, txt, changed_paths)
            if changed_mode == "filter" and not item.impacted:
                continue
        plan.append(item)

    if changed_paths is not None and changed_mode == "prioritize":
        plan.sort(key=lambda it: (0 if it.impacted else 1, it.rel_path))

    jobs = max(1, jobs)
    results: list[TestResult] = []
    wall_t0 = time.monotonic()

    if plan:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            future_map = {
                pool.submit(_run_one, item, timeout_s=timeout_s): item
                for item in plan
            }
            for fut in as_completed(future_map):
                res = fut.result()
                results.append(res)
                if stream_progress:
                    tag = res.status.upper()
                    extra = f" ({res.tests_run} tests)" if res.tests_run else ""
                    if res.reason and (verbose or res.status in ("failed", "error")):
                        extra += f" - {res.reason}"
                    print(
                        f"[{tag:7s}] {res.duration_s:6.3f}s {res.file}{extra}",
                        flush=True,
                    )
                if fail_fast and res.status in ("failed", "error"):
                    for pending in future_map:
                        pending.cancel()
                    break

    wall_s = round(time.monotonic() - wall_t0, 4)
    results.sort(key=lambda r: r.file)

    passed_files = sum(1 for r in results if r.status == "passed")
    failed_files = sum(1 for r in results if r.status == "failed")
    errored_files = sum(1 for r in results if r.status == "error")
    skipped_files = sum(1 for r in results if r.status == "skipped")
    cli_skipped_files = sum(1 for r in results if r.mode == "cli_skipped")
    total_tests_run = sum(r.tests_run for r in results)
    total_skipped_cases = sum(r.skipped_cases for r in results)
    cumulative_s = round(sum(r.duration_s for r in results), 4)

    executed = [r for r in results if r.mode in ("unittest", "script")]
    top_slowest = sorted(executed, key=lambda r: r.duration_s, reverse=True)[:10]

    exit_code = 1 if (failed_files > 0 or errored_files > 0) else 0
    return {
        "status": "PASS" if exit_code == 0 else "FAIL",
        "exit_code": exit_code,
        "jobs": jobs,
        "pattern": pattern,
        "changed_from": changed_from,
        "changed_mode": changed_mode if changed_from else None,
        "total_files": len(results),
        "passed_files": passed_files,
        "failed_files": failed_files,
        "errored_files": errored_files,
        "skipped_files": skipped_files,
        "cli_skipped_files": cli_skipped_files,
        "total_tests_run": total_tests_run,
        "total_skipped_cases": total_skipped_cases,
        "wall_duration_s": wall_s,
        "cumulative_duration_s": cumulative_s,
        "speedup": round(cumulative_s / wall_s, 2) if wall_s > 0 else 0.0,
        "top_slowest": [
            {
                "file": r.file,
                "duration_s": r.duration_s,
                "status": r.status,
                "tests_run": r.tests_run,
                "mode": r.mode,
            }
            for r in top_slowest
        ],
        "results": [asdict(r) for r in results],
    }


def _print_human_summary(report: dict) -> None:
    print()
    print("=== Fast Test Runner Summary ===")
    print(
        f"Status: {report['status']} | jobs={report['jobs']} | "
        f"files={report['total_files']} | passed={report['passed_files']} | "
        f"failed={report['failed_files']} | errors={report['errored_files']} | "
        f"skipped={report['skipped_files']} (cli_skipped={report['cli_skipped_files']})"
    )
    print(
        f"Unittest cases run={report['total_tests_run']} "
        f"(skipped_cases={report['total_skipped_cases']}) | "
        f"wall={report['wall_duration_s']:.3f}s | "
        f"cumulative={report['cumulative_duration_s']:.3f}s | "
        f"speedup={report['speedup']:.2f}x"
    )
    if report["top_slowest"]:
        print("\nTop-10 slowest tests:")
        for idx, entry in enumerate(report["top_slowest"], 1):
            print(
                f"  {idx:2d}. {entry['duration_s']:6.3f}s  [{entry['status']:7s}] "
                f"{entry['file']} (cases={entry['tests_run']})"
            )

    bad = [r for r in report["results"] if r["status"] in ("failed", "error")]
    if bad:
        print("\nFailures / Errors:")
        for r in bad:
            print(f"\n--- {r['file']} ({r['status']}, rc={r['returncode']}) ---")
            if r["reason"]:
                print(r["reason"])
            if r["output_tail"]:
                print(r["output_tail"])


def main(argv: Iterable[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--jobs",
        "-j",
        type=int,
        default=_DEFAULT_JOBS,
        help=f"Parallel worker count (default: {_DEFAULT_JOBS})",
    )
    ap.add_argument(
        "--pattern",
        "-p",
        default="test_*.py",
        help=(
            "Glob matched against the file name or repo-relative path under "
            "Tests/ and Scripts/*/tests (default: test_*.py)"
        ),
    )
    ap.add_argument(
        "--files",
        nargs="+",
        default=None,
        help="Explicit test file path(s) to execute instead of glob discovery",
    )
    ap.add_argument(
        "--changed-from",
        default=None,
        help="Git ref to filter or prioritize impacted tests against",
    )
    ap.add_argument(
        "--changed-mode",
        choices=("filter", "prioritize"),
        default="filter",
        help="How --changed-from selects tests (default: filter)",
    )
    ap.add_argument(
        "--recursive",
        action="store_true",
        help="Search Tests/ recursively for matching files",
    )
    ap.add_argument(
        "--no-scripts",
        action="store_true",
        help="Discover under Tests/ only; leave out Scripts/*/tests",
    )
    ap.add_argument(
        "--include-cli",
        action="store_true",
        help="Attempt to execute CLI-required compiled scripts instead of skipping",
    )
    ap.add_argument(
        "--fail-fast",
        "-x",
        action="store_true",
        help="Stop submitting/waiting after first failure or error",
    )
    ap.add_argument(
        "--timeout",
        type=float,
        default=180.0,
        help="Per-file subprocess timeout in seconds (default: 180)",
    )
    ap.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON report to stdout",
    )
    ap.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Include skip reasons in per-test progress lines",
    )
    args = ap.parse_args(list(argv) if argv is not None else None)

    try:
        report = run_suite(
            jobs=args.jobs,
            pattern=args.pattern,
            files=args.files,
            changed_from=args.changed_from,
            changed_mode=args.changed_mode,
            recursive=args.recursive,
            include_scripts=not args.no_scripts,
            include_cli=args.include_cli,
            fail_fast=args.fail_fast,
            timeout_s=args.timeout,
            verbose=args.verbose,
            stream_progress=not args.json,
        )
    except Exception as exc:
        if args.json:
            print(json.dumps({"status": "ERROR", "exit_code": 2, "error": str(exc)}, indent=2))
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        _print_human_summary(report)
    return int(report["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
