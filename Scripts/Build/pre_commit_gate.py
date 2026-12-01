#!/usr/bin/env python3
"""Fast, ROM-free git pre-commit mechanical gate for Oracle of Secrets.

Dispatches path-filtered checks on staged files (--staged, default) or all
tracked files (--all):
  - Data/graphics/**, Dungeons/Data/wall_profiles/**, Dungeons/Data/kits/**:
      1. Scripts/Build/check_vram_layout.py
      2. Scripts/Generate/sync_yaze_editable_art.py --check [--category dungeon_kits]
      3. Scripts/Generate/gen_wall_profiles.py build --check
  - *.py:
      python3 -m py_compile (with top-level-await AST check for Scripts/Workflows/*.py)
  - *.py (added, changed or deleted) and Data/qa/python_rom_writer_allowlist.json:
      Scripts/Build/check_python_rom_writers.py (shrink-only: no NEW Python
      ROM/map/room writers; stale allowlist entries must be removed)
  - Scripts/Build/{check_vram_layout,pre_commit_gate}.py & their tests:
      python3 -m unittest on gate test suites

Set OOS_SKIP_PRECOMMIT=1 only as an explicit break-glass bypass.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]

GRAPHICS_PREFIXES = (
    "Data/graphics/",
    "Dungeons/Data/wall_profiles/",
    "Dungeons/Data/kits/",
)
MC_KITS_PREFIX = "Data/graphics/editable/mc_kits/"
KIT_ONLY_PREFIXES = (
    MC_KITS_PREFIX,
    "Dungeons/Data/wall_profiles/",
    "Dungeons/Data/kits/",
)
WORKFLOW_DSL_PREFIX = "Scripts/Workflows/"
ROM_WRITER_ALLOWLIST = "Data/qa/python_rom_writer_allowlist.json"
GATE_SELF_PATHS = frozenset(
    {
        "Scripts/Build/check_vram_layout.py",
        "Scripts/Build/check_python_rom_writers.py",
        "Scripts/Build/pre_commit_gate.py",
        "Scripts/Build/tests/test_check_python_rom_writers.py",
        "Scripts/Build/tests/test_check_vram_layout.py",
        "Scripts/Build/tests/test_pre_commit_gate.py",
    }
)
GATE_TEST_FILES = (
    "Scripts/Build/tests/test_check_python_rom_writers.py",
    "Scripts/Build/tests/test_check_vram_layout.py",
    "Scripts/Build/tests/test_pre_commit_gate.py",
)

REMEDIATION = {
    "check_vram_layout": "python3 Scripts/Build/check_vram_layout.py",
    "sync_yaze_editable_art": (
        "python3 Scripts/Generate/sync_yaze_editable_art.py --import <id> --from-yaze-4bpp "
        "(or --from-png)"
    ),
    "gen_wall_profiles": (
        "python3 Scripts/Generate/gen_wall_profiles.py build "
        "(a yaze kit page edit: kit_hand_edits.py yaze-sync <asset>)"
    ),
    "py_compile": "python3 -m py_compile <file.py>",
    "python_rom_writers": (
        "Do not add Python ROM/map/room writers (AFS agent_rules.md §3); author in yaze / z3ed. "
        "For a deleted or ported legacy writer, remove its entry from "
        "Data/qa/python_rom_writer_allowlist.json. Check: python3 Scripts/Build/check_python_rom_writers.py"
    ),
    "gate_unittests": (
        "python3 -m unittest Scripts/Build/tests/test_check_python_rom_writers.py "
        "Scripts/Build/tests/test_check_vram_layout.py "
        "Scripts/Build/tests/test_pre_commit_gate.py"
    ),
}


def _git_paths(root: Path, *, mode: str) -> list[str]:
    if mode == "all":
        cmd = ["git", "-C", str(root), "ls-files", "-z"]
    else:
        cmd = ["git", "-C", str(root), "diff", "--cached", "--name-only", "-z"]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git path query failed ({' '.join(cmd)}): {err}")
    raw_items = proc.stdout.split(b"\x00")
    out: list[str] = []
    for item in raw_items:
        if not item:
            continue
        p = item.decode("utf-8", errors="replace").replace("\\", "/").removeprefix("./")
        out.append(p)
    return out


def plan_checks(
    paths: list[str],
    *,
    root: Path,
    mode: str = "staged",
    include_self_tests: bool = True,
) -> list[dict[str, Any]]:
    """Return ordered list of check specs for the given changed/target paths."""
    steps: list[dict[str, Any]] = []
    norm_paths = [p.replace("\\", "/").removeprefix("./") for p in paths]

    gfx_paths = [p for p in norm_paths if p.startswith(GRAPHICS_PREFIXES)]
    if gfx_paths:
        steps.append(
            {
                "name": "check_vram_layout",
                "cmd": [
                    sys.executable,
                    str(root / "Scripts/Build/check_vram_layout.py"),
                    "--root",
                    str(root),
                ],
                "cwd": str(root),
            }
        )

        needs_full_sync = mode == "all" or any(
            not p.startswith(KIT_ONLY_PREFIXES) for p in gfx_paths
        )
        sync_cmd = [
            sys.executable,
            str(root / "Scripts/Generate/sync_yaze_editable_art.py"),
            "--root",
            str(root),
            "--check",
        ]
        if not needs_full_sync:
            sync_cmd.extend(["--category", "dungeon_kits"])
        steps.append(
            {
                "name": "sync_yaze_editable_art",
                "cmd": sync_cmd,
                "cwd": str(root),
            }
        )

        steps.append(
            {
                "name": "gen_wall_profiles",
                "cmd": [
                    sys.executable,
                    str(root / "Scripts/Generate/gen_wall_profiles.py"),
                    "build",
                    "--check",
                ],
                "cwd": str(root),
            }
        )

    py_files = [
        p
        for p in norm_paths
        if p.endswith(".py") and (root / p).is_file()
    ]
    normal_py = [p for p in py_files if not p.startswith(WORKFLOW_DSL_PREFIX)]
    workflow_py = [p for p in py_files if p.startswith(WORKFLOW_DSL_PREFIX)]
    if normal_py:
        steps.append(
            {
                "name": "py_compile",
                "cmd": [sys.executable, "-m", "py_compile", *normal_py],
                "cwd": str(root),
            }
        )
    if workflow_py:
        steps.append(
            {
                "name": "py_compile_workflows",
                "workflow_files": workflow_py,
                "cwd": str(root),
            }
        )

    # Deleted .py files count too: a deleted legacy writer must leave the allowlist.
    writer_paths = [p for p in norm_paths if p.endswith(".py") or p == ROM_WRITER_ALLOWLIST]
    if writer_paths:
        writer_cmd = [
            sys.executable,
            # The gate's own copy: a staged snapshot or fixture root may not hold it.
            str(Path(__file__).resolve().parent / "check_python_rom_writers.py"),
            "--root",
            str(root),
        ]
        if mode != "all" and ROM_WRITER_ALLOWLIST not in writer_paths:
            writer_cmd.extend(["--paths", *writer_paths])
        steps.append({"name": "python_rom_writers", "cmd": writer_cmd, "cwd": str(root)})

    if include_self_tests and any(p in GATE_SELF_PATHS for p in norm_paths):
        existing_tests = [t for t in GATE_TEST_FILES if (root / t).is_file()]
        if existing_tests:
            steps.append(
                {
                    "name": "gate_unittests",
                    "cmd": [sys.executable, "-m", "unittest", *existing_tests],
                    "cwd": str(root),
                }
            )

    return steps


def _run_workflow_syntax_check(root: Path, rel_paths: list[str]) -> tuple[int, str]:
    flags = getattr(ast, "PyCF_ALLOW_TOP_LEVEL_AWAIT", 0)
    for rel in rel_paths:
        target = root / rel
        try:
            source = target.read_text(encoding="utf-8")
            compile(source, rel, "exec", flags=flags)
        except SyntaxError as exc:
            return 1, f"{rel}:{exc.lineno}: {exc.msg}"
    return 0, ""


def run_gate(
    root: Path,
    *,
    mode: str = "staged",
    paths_override: list[str] | None = None,
    emit_json: bool = False,
) -> int:
    if os.environ.get("OOS_SKIP_PRECOMMIT") == "1":
        print(
            "WARNING: OOS_SKIP_PRECOMMIT=1 set; bypassing Oracle mechanical pre-commit gate!",
            file=sys.stderr,
        )
        return 0

    root = root.resolve()
    paths = paths_override if paths_override is not None else _git_paths(root, mode=mode)
    if mode == "staged" and paths_override is None:
        full_snapshot = any(
            p.startswith(GRAPHICS_PREFIXES) or p in GATE_SELF_PATHS or p == ROM_WRITER_ALLOWLIST
            for p in paths
        )
        python_paths = {p for p in paths if p.endswith(".py")}
        if full_snapshot or python_paths:
            # The worktree can contain later edits or omit an indexed file entirely.
            # Only graphics and gate self-tests read dependencies outside the changed paths.
            with tempfile.TemporaryDirectory(prefix="oos-staged-") as tmp:
                snapshot = Path(tmp)
                cmd = ["git", "checkout-index", f"--prefix={snapshot.as_posix()}/"]
                input_paths = None
                if full_snapshot:
                    cmd.append("--all")
                else:
                    indexed = subprocess.check_output(["git", "ls-files", "-z", "--", "*.py"], cwd=root)
                    input_paths = b"".join(p + b"\0" for p in indexed.split(b"\0") if os.fsdecode(p) in python_paths)
                    # The ROM-writer check reads the indexed allowlist next to the staged files.
                    if subprocess.run(
                        ["git", "ls-files", "--error-unmatch", ROM_WRITER_ALLOWLIST],
                        cwd=root, capture_output=True, check=False,
                    ).returncode == 0:
                        input_paths += os.fsencode(ROM_WRITER_ALLOWLIST) + b"\0"
                    cmd.extend(["-z", "--stdin"])
                subprocess.run(cmd, cwd=root, input=input_paths, check=True)
                return _run_checks(snapshot, paths, mode, emit_json)
    return _run_checks(root, paths, mode, emit_json)


def _run_checks(root: Path, paths: list[str], mode: str, emit_json: bool) -> int:
    # In --all mode, skip recursive self-test execution if OOS_PRECOMMIT_RUNNING is set,
    # and run self-tests once cleanly otherwise.
    inside_inner = os.environ.get("OOS_PRECOMMIT_RUNNING") == "1"
    steps = plan_checks(
        paths,
        root=root,
        mode=mode,
        include_self_tests=not inside_inner,
    )

    if not steps:
        if emit_json:
            print(json.dumps({"ok": True, "mode": mode, "steps": []}, indent=2))
        else:
            print("[pre-commit] No Oracle gate checks triggered for staged paths.")
        return 0

    child_env = os.environ.copy()
    # A commit hook can receive a temporary GIT_INDEX_FILE. Fixture repos must
    # use their own index and object database when the gate runs its tests.
    if any(step["name"] == "gate_unittests" for step in steps):
        local_vars = subprocess.check_output(["git", "rev-parse", "--local-env-vars"], text=True)
        for key in local_vars.splitlines():
            child_env.pop(key, None)
    child_env["OOS_PRECOMMIT_RUNNING"] = "1"
    child_env.setdefault("PYTHONDONTWRITEBYTECODE", "1")

    results: list[dict[str, Any]] = []
    for step in steps:
        name = step["name"]
        if name == "py_compile_workflows":
            rc, err = _run_workflow_syntax_check(root, step["workflow_files"])
            results.append({"name": name, "returncode": rc})
            if rc != 0:
                print(f"[pre-commit FAIL] {name}: {err}", file=sys.stderr)
                print(f"  Remediate: {REMEDIATION['py_compile']}", file=sys.stderr)
                return rc
            if not emit_json:
                print(f"[pre-commit ok] {name} ({len(step['workflow_files'])} file(s))")
            continue

        proc = subprocess.run(
            step["cmd"],
            cwd=step["cwd"],
            env=child_env,
            capture_output=emit_json,
            text=True,
            check=False,
        )
        results.append({"name": name, "returncode": proc.returncode, "cmd": step["cmd"]})
        if proc.returncode != 0:
            if emit_json:
                print(
                    json.dumps(
                        {
                            "ok": False,
                            "mode": mode,
                            "failed_step": name,
                            "stdout": proc.stdout,
                            "stderr": proc.stderr,
                            "remediation": REMEDIATION.get(name, ""),
                        },
                        indent=2,
                    )
                )
            else:
                print(
                    f"\n[pre-commit FAIL] {name} exited with code {proc.returncode}.",
                    file=sys.stderr,
                )
                print(f"  Command:   {' '.join(step['cmd'])}", file=sys.stderr)
                if name in REMEDIATION:
                    print(f"  Remediate: {REMEDIATION[name]}", file=sys.stderr)
                print(
                    "  Break-glass bypass (emergencies only): OOS_SKIP_PRECOMMIT=1 git commit ...",
                    file=sys.stderr,
                )
            return proc.returncode
        if not emit_json:
            print(f"[pre-commit ok] {name}")

    if emit_json:
        print(json.dumps({"ok": True, "mode": mode, "steps": results}, indent=2))
    else:
        print(f"[pre-commit] All {len(steps)} mechanical gate check(s) passed.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--staged", action="store_true", help="Check staged git files (default)")
    scope.add_argument("--all", action="store_true", help="Check all tracked files in the repository")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="Repository root directory")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON summary")
    args = parser.parse_args(argv)

    mode = "all" if args.all else "staged"
    return run_gate(args.root, mode=mode, emit_json=args.json)


if __name__ == "__main__":
    raise SystemExit(main())
