#!/usr/bin/env python3
"""Fast build-time ASM hygiene guardrail for Oracle of Secrets.

Scans all `.asm` files in the canonical source directories and HARD-FAILS on any
non-comment, non-string 8-bit relative branch instruction whose operand is a
4-6 hex digit literal address:

    BNE/BEQ/BCC/BCS/BMI/BPL/BVC/BVS/BRA $<4-6 hex digits>

Why this is fatal:
    Asar silently truncates literal addresses on 8-bit relative branches into a
    signed 8-bit displacement (for example, `BNE $06ED9F` assembles to `D0 9F`,
    jumping -97 bytes backward into garbage/crash code instead of `$06ED9F`).
    Use a local/named label, `BRL` (16-bit relative), or `JMP`/`JML` instead.

Usage:
    python3 Scripts/Build/check_asm_hygiene.py
    python3 Scripts/Build/check_asm_hygiene.py --root /path/to/repo [--json]
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

SCAN_DIRS: tuple[str, ...] = (
    "Core",
    "Dungeons",
    "Items",
    "Masks",
    "Menu",
    "Music",
    "Overworld",
    "Sprites",
    "Util",
)

# Non-source reference/scratch subtrees (also gitignored in this repo).
EXCLUDED_REL_PREFIXES: tuple[str, ...] = (
    "Masks/etc/",
    "Util/ZScreamNew/",
    "Dungeons/experimental/",
    "Music/wip/",
)

LITERAL_BRANCH_RE = re.compile(
    r"\b(BNE|BEQ|BCC|BCS|BMI|BPL|BVC|BVS|BRA)\s+\$[0-9A-Fa-f]{4,6}\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class HygieneViolation:
    path: str
    line_number: int
    match: str
    line: str

    def to_dict(self) -> dict[str, object]:
        return {
            "path": self.path,
            "line_number": self.line_number,
            "match": self.match,
            "line": self.line,
        }


def strip_comments_and_strings(line: str) -> str:
    """Return the executable ASM portion of `line` with comments and strings blanked.

    - Anything from an unquoted `;` to end of line is stripped (ASM comment).
    - Quoted string literals (`"..."` and `'...'`) have their interiors replaced
      with spaces so assertion/print messages like
      `assert ..., "Expected CMP #4 / BNE $A361"` are never falsely flagged.
    """
    out: list[str] = []
    in_quote: str | None = None
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if in_quote is not None:
            if ch == "\\" and i + 1 < n:
                out.append("  ")
                i += 2
                continue
            if ch == in_quote:
                in_quote = None
            out.append(" ")
        else:
            if ch == ";":
                break
            if ch in ('"', "'"):
                in_quote = ch
                out.append(" ")
            else:
                out.append(ch)
        i += 1
    return "".join(out)


def scan_asm_text(text: str, rel_path: str) -> list[HygieneViolation]:
    """Scan a single ASM file's text for literal-address relative branches."""
    violations: list[HygieneViolation] = []
    for lineno, raw_line in enumerate(text.splitlines(), start=1):
        code = strip_comments_and_strings(raw_line)
        if "$" not in code:
            continue
        for m in LITERAL_BRANCH_RE.finditer(code):
            violations.append(
                HygieneViolation(
                    path=rel_path,
                    line_number=lineno,
                    match=m.group(0),
                    line=raw_line.strip(),
                )
            )
    return violations


def _git_ignored_relpaths(root: Path, rel_paths: list[str]) -> set[str]:
    """Return the subset of `rel_paths` matched by `.gitignore` when `root` is a git repo."""
    if not rel_paths or not (root / ".git").exists():
        return set()
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "check-ignore", "-z", "--stdin"],
            input="\0".join(rel_paths).encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        return set()
    if proc.returncode not in (0, 1) or not proc.stdout:
        return set()
    return {
        item.decode("utf-8", errors="replace")
        for item in proc.stdout.split(b"\0")
        if item
    }


def scan_repo(root: Path, scan_dirs: tuple[str, ...] = SCAN_DIRS) -> tuple[int, list[HygieneViolation]]:
    """Scan all non-ignored `.asm` files under `root / d` for `d in scan_dirs`.

    Returns `(files_scanned, violations)`.
    """
    candidates: list[tuple[str, Path]] = []
    for dirname in scan_dirs:
        base = root / dirname
        if not base.is_dir():
            continue
        asm_files = sorted(
            p for p in base.rglob("*") if p.is_file() and p.suffix.lower() == ".asm"
        )
        for asm_path in asm_files:
            rel = asm_path.relative_to(root).as_posix()
            if any(rel.startswith(prefix) for prefix in EXCLUDED_REL_PREFIXES):
                continue
            candidates.append((rel, asm_path))

    ignored = _git_ignored_relpaths(root, [rel for rel, _ in candidates])

    files_scanned = 0
    violations: list[HygieneViolation] = []
    for rel, asm_path in candidates:
        if rel in ignored:
            continue
        files_scanned += 1
        text = asm_path.read_text(encoding="utf-8", errors="replace")
        violations.extend(scan_asm_text(text, rel))
    return files_scanned, violations


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT,
        help="Repository root directory to scan (default: repo root)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON report to stdout",
    )
    args = parser.parse_args(argv)

    root = args.root.resolve()
    if not root.is_dir():
        print(f"ERROR: --root directory not found: {root}", file=sys.stderr)
        return 2

    files_scanned, violations = scan_repo(root)
    report = {
        "root": str(root),
        "files_scanned": files_scanned,
        "violation_count": len(violations),
        "violations": [v.to_dict() for v in violations],
    }

    if args.json:
        print(json.dumps(report, indent=2))
    elif violations:
        print(
            f"[-] ASM hygiene FAILED: {len(violations)} literal-address branch "
            f"instruction(s) across {files_scanned} ASM files:",
            file=sys.stderr,
        )
        for v in violations:
            print(f"    {v.path}:{v.line_number}: `{v.match}` -> {v.line}", file=sys.stderr)
        print(
            "    Asar truncates literal 4-6 hex digit branch targets into signed "
            "8-bit displacements (e.g., `BNE $06ED9F` -> `D0 9F`). Replace with a "
            "label, `BRL`, or `JMP`/`JML`.",
            file=sys.stderr,
        )
    else:
        print(f"[+] ASM hygiene passed: 0 literal-address branches across {files_scanned} ASM files.")

    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
