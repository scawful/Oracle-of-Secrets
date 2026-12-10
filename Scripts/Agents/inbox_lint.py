#!/usr/bin/env python3
"""Lint AFS scratchpad/inbox.md and scratchpad/agent_board.md lines.

Enforces concise coordination hygiene:
- inbox.md entry lines <= 240 chars
- inbox.md lines with >= 6 hex tokens ($XX / 0xXX) must include readable
  dungeon or feature names (not bare hex dumps)
- agent_board.md section lines <= 160 chars

Supports `--recent N`, `--check-line`, and `--json`. Exits 0 on zero violations,
1 when any rule violation is detected.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA_ID = "oos.inbox_lint.v1"
DEFAULT_INBOX = Path(
    "~/.context/projects/oracle-of-secrets/scratchpad/inbox.md"
).expanduser()
DEFAULT_AGENT_BOARD = Path(
    "~/.context/projects/oracle-of-secrets/scratchpad/agent_board.md"
).expanduser()

INBOX_MAX_CHARS = 240
AGENT_BOARD_MAX_CHARS = 160
DENSE_HEX_THRESHOLD = 6

HEX_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:0x[0-9A-Fa-f]{1,8}|\$[0-9A-Fa-f]{2,8})(?![A-Za-z0-9_])"
)
URL_RE = re.compile(r"https?://\S+")
PATH_RE = re.compile(r"(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.-]*")
TIMESTAMP_PREFIX_RE = re.compile(
    r"^\s*(?:-\s*)?(?:DONE\s+)?\d{4}-\d{2}-\d{2}(?:\s+\d{2}:\d{2}Z?)?\s+"
)
ALPHA_WORD_RE = re.compile(r"[A-Za-z][A-Za-z'-]{2,}")

# Readable Oracle dungeon, region, character, and feature keywords used to
# distinguish understandable summaries from cryptic hex-address walls.
READABLE_FEATURE_WORDS = frozenset(
    {
        "abyss",
        "anvil",
        "arena",
        "atlas",
        "aurora",
        "barista",
        "barrier",
        "basement",
        "beach",
        "beam",
        "bigkey",
        "blind",
        "boat",
        "bomb",
        "book",
        "boomerang",
        "boss",
        "bridge",
        "bunny",
        "canopy",
        "cape",
        "castle",
        "cave",
        "chest",
        "chuchu",
        "church",
        "cliff",
        "cloud",
        "clouds",
        "col",
        "collision",
        "comet",
        "courage",
        "crescent",
        "crossroads",
        "crystal",
        "cucco",
        "currents",
        "cutscene",
        "deku",
        "door",
        "doors",
        "dungeon",
        "east",
        "elevator",
        "entrance",
        "entrances",
        "eon",
        "estate",
        "fairy",
        "farore",
        "fierce",
        "finale",
        "fire",
        "floor",
        "forest",
        "fortress",
        "fountain",
        "frog",
        "gate",
        "gateway",
        "glacia",
        "goron",
        "grotto",
        "guard",
        "gust",
        "harbor",
        "health",
        "hookshot",
        "house",
        "hyrule",
        "ice",
        "impa",
        "island",
        "islands",
        "item",
        "jabu",
        "jar",
        "kalyxo",
        "keep",
        "key",
        "korl",
        "kydrog",
        "lake",
        "lantern",
        "lava",
        "lens",
        "lever",
        "light",
        "link",
        "lyra",
        "maku",
        "mask",
        "masks",
        "menu",
        "minecart",
        "minish",
        "mirror",
        "moon",
        "mountain",
        "mushroom",
        "nmi",
        "north",
        "ocarina",
        "overlay",
        "overworld",
        "palace",
        "palette",
        "palettes",
        "pavilion",
        "pearl",
        "pendant",
        "pit",
        "pitfall",
        "portal",
        "portals",
        "pot",
        "powder",
        "puzzle",
        "ranch",
        "redrock",
        "ring",
        "rocs",
        "ruins",
        "sanctuary",
        "sea",
        "seal",
        "seam",
        "seams",
        "secrets",
        "shield",
        "ship",
        "shop",
        "shrine",
        "sky",
        "smithy",
        "snowpeak",
        "somaria",
        "song",
        "south",
        "spawn",
        "sprite",
        "sprites",
        "stairs",
        "statue",
        "strata",
        "sun",
        "switch",
        "sword",
        "tail",
        "temple",
        "tile16",
        "tile8",
        "torch",
        "tott",
        "tower",
        "town",
        "track",
        "triforce",
        "tunnel",
        "updraft",
        "village",
        "vram",
        "wall",
        "wallkit",
        "walls",
        "warp",
        "water",
        "waterfall",
        "west",
        "wind",
        "wing",
        "witch",
        "wolf",
        "woods",
        "worldmap",
        "yaze",
        "zelda",
        "zora",
    }
)
DUNGEON_TAG_RE = re.compile(r"\bD[1-9]\b")
PROSE_FILLER_WORDS = frozenset(
    {
        "all",
        "and",
        "are",
        "but",
        "check",
        "checked",
        "claim",
        "claimed",
        "done",
        "edit",
        "edited",
        "fix",
        "fixed",
        "for",
        "from",
        "fyi",
        "had",
        "has",
        "have",
        "hold",
        "into",
        "new",
        "not",
        "now",
        "old",
        "only",
        "open",
        "out",
        "pass",
        "patch",
        "patched",
        "per",
        "ran",
        "run",
        "see",
        "set",
        "still",
        "test",
        "tested",
        "that",
        "the",
        "then",
        "this",
        "touch",
        "touched",
        "update",
        "updated",
        "via",
        "with",
        "work",
        "yield",
    }
)


def _extract_inbox_body(line: str) -> str:
    """Return the message body after timestamp/routing header when present."""
    stripped = line.strip()
    if TIMESTAMP_PREFIX_RE.match(stripped):
        colon_idx = stripped.find(": ")
        if colon_idx != -1:
            return stripped[colon_idx + 2 :]
    return stripped


def check_dense_hex(line: str, *, threshold: int = DENSE_HEX_THRESHOLD) -> tuple[bool, int, list[str]]:
    """Detect lines packed with >= threshold hex tokens lacking readable feature names."""
    body = _extract_inbox_body(line)
    hex_tokens = HEX_TOKEN_RE.findall(body)
    if len(hex_tokens) < threshold:
        return False, len(hex_tokens), []

    cleaned = URL_RE.sub(" ", body)
    cleaned = PATH_RE.sub(" ", cleaned)
    cleaned = HEX_TOKEN_RE.sub(" ", cleaned)

    words = [w.lower().strip("'-") for w in ALPHA_WORD_RE.findall(cleaned)]
    feature_hits = [w for w in words if w in READABLE_FEATURE_WORDS]
    dungeon_tags = DUNGEON_TAG_RE.findall(cleaned)
    substantive_words = [
        w for w in words if w not in PROSE_FILLER_WORDS and len(w) >= 4
    ]

    if feature_hits or dungeon_tags:
        return False, len(hex_tokens), []
    if len(substantive_words) >= max(4, len(hex_tokens)):
        return False, len(hex_tokens), []

    return True, len(hex_tokens), hex_tokens[:8]


def lint_line(
    line: str,
    *,
    target: str,
    line_no: int = 1,
    file_path: str = "<line>",
) -> list[dict[str, Any]]:
    """Lint a single line against `inbox` or `agent_board` rules."""
    text = line.rstrip("\r\n")
    violations: list[dict[str, Any]] = []
    limit = INBOX_MAX_CHARS if target == "inbox" else AGENT_BOARD_MAX_CHARS

    if len(text) > limit:
        violations.append(
            {
                "target": target,
                "file": file_path,
                "line": line_no,
                "rule": "max_length",
                "length": len(text),
                "limit": limit,
                "message": f"line length {len(text)} > {limit} chars",
                "preview": text[:120] + ("..." if len(text) > 120 else ""),
            }
        )

    if target == "inbox":
        is_dense, hex_count, sample = check_dense_hex(text)
        if is_dense:
            violations.append(
                {
                    "target": target,
                    "file": file_path,
                    "line": line_no,
                    "rule": "dense_hex",
                    "hex_count": hex_count,
                    "threshold": DENSE_HEX_THRESHOLD,
                    "sample_tokens": sample,
                    "message": (
                        f"{hex_count} hex tokens (>={DENSE_HEX_THRESHOLD}) without readable dungeon/feature names"
                    ),
                    "preview": text[:120] + ("..." if len(text) > 120 else ""),
                }
            )
    return violations


def _iter_inbox_lines(text: str) -> list[tuple[int, str]]:
    """Collect candidate inbox entry lines, skipping headers and blanks."""
    entries: list[tuple[int, str]] = []
    for idx, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped:
            continue
        if stripped.startswith(("#", "FORMAT:", "LEGEND:", "RULE:", "<!--", "---")):
            continue
        entries.append((idx, raw))
    return entries


def _iter_board_lines(text: str) -> list[tuple[int, str]]:
    """Collect agent_board section lines, skipping preamble metadata and section headers."""
    entries: list[tuple[int, str]] = []
    for idx, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped:
            continue
        if stripped.startswith(("#", "Heavy lock:", "Current goal:", "FORMAT:", "<!--", "---")):
            continue
        entries.append((idx, raw))
    return entries


def lint_file(
    path: Path,
    *,
    target: str,
    recent: int | None = None,
) -> dict[str, Any]:
    """Lint an inbox.md or agent_board.md file, optionally limited to recent lines."""
    resolved = path.expanduser()
    if not resolved.is_file():
        return {
            "target": target,
            "path": str(resolved),
            "exists": False,
            "checked_lines": 0,
            "violations": [],
            "error": f"file not found: {resolved}",
        }

    text = resolved.read_text(encoding="utf-8", errors="replace")
    entries = _iter_inbox_lines(text) if target == "inbox" else _iter_board_lines(text)
    if recent is not None and recent > 0:
        entries = entries[-recent:]

    violations: list[dict[str, Any]] = []
    for line_no, raw in entries:
        violations.extend(
            lint_line(raw, target=target, line_no=line_no, file_path=str(resolved))
        )

    return {
        "target": target,
        "path": str(resolved),
        "exists": True,
        "checked_lines": len(entries),
        "violations": violations,
        "error": None,
    }


def run_lint(
    *,
    inbox_path: Path | None = DEFAULT_INBOX,
    agent_board_path: Path | None = DEFAULT_AGENT_BOARD,
    recent: int | None = None,
    check_line_text: str | None = None,
    target: str = "inbox",
    coord_answers_path: Path | None = None,
    check_coord_answers: bool = False,
) -> dict[str, Any]:
    """Run lint checks across files or a single inline line and return summary."""
    results: list[dict[str, Any]] = []
    if check_line_text is not None:
        violations = lint_line(check_line_text, target=target, line_no=1, file_path="<inline>")
        if check_coord_answers:
            try:
                import coord_answers
            except ImportError:
                from pathlib import Path as _P
                import sys as _sys
                _sys.path.insert(0, str(_P(__file__).resolve().parent))
                import coord_answers
            for msg in coord_answers.lint_text_for_held_out_folds(
                check_line_text, coord_answers_path
            ):
                violations.append(
                    {
                        "target": target,
                        "line": 1,
                        "rule": "coord_answers_fold",
                        "message": msg,
                        "preview": check_line_text[:120],
                        "file": "<inline>",
                    }
                )
        results.append(
            {
                "target": target,
                "path": "<inline>",
                "exists": True,
                "checked_lines": 1,
                "violations": violations,
                "error": None,
            }
        )
    else:
        if inbox_path is not None:
            results.append(lint_file(inbox_path, target="inbox", recent=recent))
        if agent_board_path is not None:
            results.append(lint_file(agent_board_path, target="agent_board", recent=recent))
        if check_coord_answers:
            try:
                import coord_answers
            except ImportError:
                import sys as _sys
                _sys.path.insert(0, str(Path(__file__).resolve().parent))
                import coord_answers
            ca_violations: list[dict[str, Any]] = []
            for res in results:
                path = Path(res["path"])
                if not path.is_file():
                    continue
                text = path.read_text(encoding="utf-8", errors="replace")
                for msg in coord_answers.lint_text_for_held_out_folds(
                    text, coord_answers_path
                ):
                    ca_violations.append(
                        {
                            "target": res["target"],
                            "line": 0,
                            "rule": "coord_answers_fold",
                            "message": msg,
                            "preview": msg[:120],
                            "file": str(path),
                        }
                    )
            if ca_violations:
                results.append(
                    {
                        "target": "coord_answers",
                        "path": str(coord_answers_path or coord_answers.answers_path()),
                        "exists": True,
                        "checked_lines": 0,
                        "violations": ca_violations,
                        "error": None,
                    }
                )

    all_violations = [v for res in results for v in res["violations"]]
    errors = [res["error"] for res in results if res.get("error")]
    passed = len(all_violations) == 0 and len(errors) == 0
    return {
        "schema": SCHEMA_ID,
        "passed": passed,
        "exit_code": 0 if passed else 1,
        "recent": recent,
        "violations_count": len(all_violations),
        "errors": errors,
        "results": results,
        "violations": all_violations,
    }


def render_text(report: dict[str, Any]) -> str:
    """Render concise human-readable inbox/board lint summary."""
    status = "PASS" if report["passed"] else "FAIL"
    scope = f"recent={report['recent']}" if report.get("recent") else "all"
    lines = [
        f"[InboxLint] status={status} scope={scope} violations={report['violations_count']}"
    ]
    for res in report["results"]:
        lines.append(
            f"  - {res['target']} ({res['path']}): "
            f"checked={res['checked_lines']} violations={len(res['violations'])}"
            + (f" error={res['error']}" if res.get("error") else "")
        )
    for err in report["errors"]:
        lines.append(f"  ERROR: {err}")
    for v in report["violations"]:
        lines.append(
            f"  VIOLATION [{v['target']}:{v['line']}] ({v['rule']}): {v['message']} | {v['preview']}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--inbox", type=Path, default=DEFAULT_INBOX, help="Path to scratchpad/inbox.md")
    ap.add_argument(
        "--agent-board",
        type=Path,
        default=DEFAULT_AGENT_BOARD,
        help="Path to scratchpad/agent_board.md",
    )
    ap.add_argument("--no-inbox", action="store_true", help="Skip inbox.md checks")
    ap.add_argument("--no-agent-board", action="store_true", help="Skip agent_board.md checks")
    ap.add_argument(
        "--recent",
        type=int,
        default=None,
        help="Only check the most recent N entry lines per file.",
    )
    ap.add_argument(
        "--check-line",
        type=str,
        default=None,
        help="Validate a single literal line string instead of reading files.",
    )
    ap.add_argument(
        "--target",
        choices=("inbox", "agent_board"),
        default="inbox",
        help="Rule set to apply with --check-line (default: inbox).",
    )
    ap.add_argument("--json", action="store_true", help="Emit JSON report to stdout.")
    ap.add_argument(
        "--coord-answers",
        action="store_true",
        help="Also reject fold/promote of COORD_ANSWERS fold_allowed:false SHAs.",
    )
    ap.add_argument(
        "--coord-answers-path",
        type=Path,
        default=None,
        help="Override COORD_ANSWERS.json path.",
    )
    args = ap.parse_args(argv)

    # Auto-enable COORD_ANSWERS fold guards on DONE/LIVE fold/promote lines (QA-016).
    fold_re = re.compile(
        r"\b(DONE|LIVE)\b.*\b(fold|promote|soft)\b|\bfold_allowed\b|\bheld-out\b",
        re.IGNORECASE,
    )
    auto_coord = bool(args.coord_answers)
    if not auto_coord:
        sample_lines: list[str] = []
        if args.check_line:
            sample_lines.append(args.check_line)
        else:
            for path in (
                None if args.no_inbox else args.inbox,
                None if args.no_agent_board else args.agent_board,
            ):
                if path is None:
                    continue
                p = path.expanduser()
                if p.is_file():
                    try:
                        sample_lines.extend(p.read_text(encoding="utf-8").splitlines()[-40:])
                    except OSError:
                        pass
        auto_coord = any(fold_re.search(line) for line in sample_lines)

    report = run_lint(
        inbox_path=None if args.no_inbox else args.inbox,
        agent_board_path=None if args.no_agent_board else args.agent_board,
        recent=args.recent,
        check_line_text=args.check_line,
        target=args.target,
        coord_answers_path=args.coord_answers_path,
        check_coord_answers=auto_coord,
    )
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(render_text(report))
    return int(report["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
