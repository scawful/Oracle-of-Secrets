#!/usr/bin/env python3
"""Machine-readable coordinator answers with fold_allowed / sha_holdouts guards.

Default store:
  ~/.context/projects/oracle-of-secrets/scratchpad/operations/COORD_ANSWERS.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
DEFAULT_PATH = Path(
    "~/.context/projects/oracle-of-secrets/scratchpad/operations/COORD_ANSWERS.json"
).expanduser()
ENV_PATH = "OOS_COORD_ANSWERS"
SHA_RE = re.compile(r"\b([0-9a-fA-F]{64})\b")
SHA_PREFIX_RE = re.compile(r"\b([0-9a-fA-F]{12,64})\b")


def answers_path(override: str | Path | None = None) -> Path:
    if override:
        return Path(override).expanduser()
    env = os.environ.get(ENV_PATH)
    if env:
        return Path(env).expanduser()
    return DEFAULT_PATH


def load_answers(path: Path | None = None) -> dict[str, Any]:
    p = path or answers_path()
    if not p.is_file():
        return {"version": SCHEMA_VERSION, "asks": {}}
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"COORD_ANSWERS must be an object: {p}")
    data.setdefault("version", SCHEMA_VERSION)
    data.setdefault("asks", {})
    return data


def save_answers(data: dict[str, Any], path: Path | None = None) -> Path:
    p = path or answers_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": int(data.get("version", SCHEMA_VERSION)), "asks": data.get("asks") or {}}
    tmp = p.with_name(f".{p.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)
    return p


def set_ask(
    ask_id: str,
    *,
    decision: str,
    fold_allowed: bool,
    sha_holdouts: list[str] | None = None,
    note: str = "",
    path: Path | None = None,
) -> dict[str, Any]:
    data = load_answers(path)
    holdouts = []
    for sha in sha_holdouts or []:
        text = sha.strip().lower()
        if len(text) == 64:
            holdouts.append(text)
        elif len(text) >= 12:
            holdouts.append(text)
    data["asks"][ask_id] = {
        "decision": decision,
        "fold_allowed": bool(fold_allowed),
        "sha_holdouts": holdouts,
        "note": note,
    }
    save_answers(data, path)
    return data["asks"][ask_id]


def get_ask(ask_id: str, path: Path | None = None) -> dict[str, Any] | None:
    return load_answers(path).get("asks", {}).get(ask_id)


def held_out_prefixes(path: Path | None = None) -> list[str]:
    """All sha_holdouts for asks with fold_allowed=false."""
    out: list[str] = []
    for ask in (load_answers(path).get("asks") or {}).values():
        if not isinstance(ask, dict):
            continue
        if ask.get("fold_allowed") is False:
            for sha in ask.get("sha_holdouts") or []:
                out.append(str(sha).lower())
    return out


def check_fold_sha(sha: str, path: Path | None = None) -> dict[str, Any]:
    """Return ok=False when sha matches a held-out fold_allowed:false entry."""
    needle = sha.strip().lower()
    blocked_by: list[str] = []
    for ask_id, ask in (load_answers(path).get("asks") or {}).items():
        if not isinstance(ask, dict) or ask.get("fold_allowed") is not False:
            continue
        for held in ask.get("sha_holdouts") or []:
            h = str(held).lower()
            if needle == h or needle.startswith(h) or h.startswith(needle[: len(h)]):
                blocked_by.append(ask_id)
                break
    return {
        "ok": not blocked_by,
        "sha": needle,
        "blocked_by": blocked_by,
        "reason": (
            None
            if not blocked_by
            else f"SHA held out by COORD_ANSWERS asks: {', '.join(blocked_by)}"
        ),
    }


def lint_text_for_held_out_folds(text: str, path: Path | None = None) -> list[str]:
    """Flag prose that claims fold/promote of a held-out soft SHA."""
    lowered = text.lower()
    if not any(k in lowered for k in ("fold", "promote", "review_all", "merge soft")):
        return []
    holdouts = held_out_prefixes(path)
    if not holdouts:
        return []
    violations: list[str] = []
    for match in SHA_PREFIX_RE.finditer(text):
        token = match.group(1).lower()
        for held in holdouts:
            if token == held or token.startswith(held[:12]) or held.startswith(token[:12]):
                violations.append(
                    f"fold/promote language mentions held-out SHA {token[:12]}…"
                )
                break
    return violations


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--path", type=Path, help="Override COORD_ANSWERS.json path")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_get = sub.add_parser("get")
    p_get.add_argument("ask_id")
    p_get.add_argument("--json", action="store_true")

    p_set = sub.add_parser("set")
    p_set.add_argument("ask_id")
    p_set.add_argument("--decision", required=True)
    p_set.add_argument("--fold-allowed", choices=("true", "false"), required=True)
    p_set.add_argument("--sha-holdout", action="append", default=[])
    p_set.add_argument("--note", default="")
    p_set.add_argument("--json", action="store_true")

    p_chk = sub.add_parser("check-fold")
    p_chk.add_argument("--sha", required=True)
    p_chk.add_argument("--json", action="store_true")

    p_lint = sub.add_parser("lint-text")
    p_lint.add_argument("--text", required=True)
    p_lint.add_argument("--json", action="store_true")

    args = ap.parse_args(argv)
    path = args.path
    if args.cmd == "get":
        ask = get_ask(args.ask_id, path)
        if args.json:
            print(json.dumps(ask, indent=2))
        else:
            print(json.dumps(ask, indent=2) if ask else "missing")
        return 0 if ask else 1
    if args.cmd == "set":
        entry = set_ask(
            args.ask_id,
            decision=args.decision,
            fold_allowed=args.fold_allowed == "true",
            sha_holdouts=list(args.sha_holdout),
            note=args.note,
            path=path,
        )
        print(json.dumps(entry, indent=2) if args.json else f"set {args.ask_id}")
        return 0
    if args.cmd == "check-fold":
        result = check_fold_sha(args.sha, path)
        print(json.dumps(result, indent=2) if args.json else (
            "OK" if result["ok"] else f"BLOCKED: {result['reason']}"
        ))
        return 0 if result["ok"] else 1
    if args.cmd == "lint-text":
        viol = lint_text_for_held_out_folds(args.text, path)
        if args.json:
            print(json.dumps({"violations": viol}, indent=2))
        else:
            for v in viol:
                print(v)
            if not viol:
                print("OK")
        return 0 if not viol else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
