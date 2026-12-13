#!/usr/bin/env python3
"""Atomic live-ROM preflight & post-save reconciliation transaction (read-only on ROMs).

Eliminates mid-flight drift between `Oracle-of-Secrets.yazeproj/rom`,
`source-native/Roms/oos168x.sfc`, and `gameplay_cartridge.json` without ever
mutating ROM bytes from Python (preserving the shrink-only `check_python_rom_writers`
gate — ROM edits stay strictly inside Yaze / `z3ed` / `dev_project_build.py`):

  1. `preflight`: checks `project_rom_lock.py` (refuses if Yaze GUI or another
     owner holds lock), checks `lane_lease.py` for conflicting active leases on
     the editable ROM / `--maps` / `--rooms`, and verifies Compare-And-Swap
     (`--expected-editable-sha256`) so concurrent edits never collide.
  2. `reconcile`: checks `project_rom_lock.py` + optional CAS, optionally runs
     `Scripts/Build/dev_project_build.py --project <project>` to publish Run,
     atomically updates `gameplay_cartridge.json` (archiving prior `current`
     into `history` so in-flight pinned `rom_guard.py` reviews keep passing),
     and records a structured `promotion` event in `Scripts/Agents/oos_coord.py`.

Defaults to DRY-RUN. Pass `--apply` only after explicit owner approval.

Commands:
  promote_live_rom.py preflight --owner NAME --reason TEXT
      [--project PATH] [--expected-editable-sha256 SHA] [--maps ...] [--rooms ...]
      [--allow-active-leases REASON] [--json]
  promote_live_rom.py reconcile --owner NAME --reason TEXT
      [--project PATH] [--expected-editable-sha256 SHA] [--rollback PATH]
      [--maps ...] [--rooms ...] [--allow-active-leases REASON]
      [--rebuild] [--apply] [--json]

Exit codes:
  0  ok (preflight/dry-run passed or reconcile applied cleanly)
  1  invalid input or build failure
  2  locked by project_rom_lock or conflicting active lane lease
  3  Compare-And-Swap mismatch (live editable ROM differs from expected SHA)
  5  compiled `@hook kind=data` bytes found in the editable ROM (see
     editable_leak_guard.py; restore with the printed `z3ed rom-write`, or pass
     --allow-editable-leak REASON while running that restore)
"""
from __future__ import annotations

import argparse
import configparser
import datetime as dt
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

REPO = Path(__file__).resolve().parents[2]
DEFAULT_PROJECT = Path(os.environ.get(
    "OOS_PROJECT_BUNDLE",
    "~/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj",
)).expanduser() / "project.yaze"

EXIT_LOCKED = 2
EXIT_CAS_MISMATCH = 3
EXIT_EDITABLE_LEAK = 5


def _load_sibling(name: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    prev = sys.modules.get(name)
    sys.modules[name] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception:
        if prev is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = prev
        raise
    return mod


project_rom_lock = _load_sibling("project_rom_lock")
lane_lease = _load_sibling("lane_lease")
gameplay_cartridge = _load_sibling("gameplay_cartridge")
oos_coord = _load_sibling("oos_coord")
editable_leak_guard = _load_sibling("editable_leak_guard")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _now_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:36] or "promo"


def _git_head(repo: Path) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--short=9", "HEAD"],
        capture_output=True, text=True, check=False,
    )
    return proc.stdout.strip() if proc.returncode == 0 else ""


def resolve_project_paths(project_file: Path) -> dict[str, Path]:
    project_file = project_file.expanduser().resolve(strict=True)
    root = project_file.parent
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    cfg.read_string(project_file.read_text(encoding="utf-8"))
    editable = (root / cfg["files"]["rom_filename"].strip()).resolve()
    playable = (root / cfg["build"]["build_target"].strip()).resolve()
    code_folder = (root / cfg["files"]["code_folder"].strip()).resolve()
    return {
        "project": project_file,
        "root": root,
        "editable": editable,
        "playable": playable,
        "code_folder": code_folder,
        "backups": root / "backups",
    }


def _check_locks_and_leases(
    *,
    owner: str,
    editable: Path,
    maps: list[str],
    rooms: list[str],
    allow_active_leases: str | None,
    leases_file: Path | None,
    skip_lock_check: bool = False,
) -> tuple[int, list[str]]:
    errors: list[str] = []
    if not skip_lock_check:
        held, desc = project_rom_lock.state()
        if held:
            errors.append(f"project ROM locked ({desc})")
            return EXIT_LOCKED, errors

    import io
    from contextlib import redirect_stderr, redirect_stdout

    lease_argv: list[str] = []
    if leases_file:
        lease_argv += ["--file", str(leases_file)]
    lease_argv += ["check", "--owner", owner, "--files", str(editable), "--json"]
    if maps:
        lease_argv += ["--maps", *maps]
    if rooms:
        lease_argv += ["--rooms", *rooms]
    out_buf, err_buf = io.StringIO(), io.StringIO()
    with redirect_stdout(out_buf), redirect_stderr(err_buf):
        rc = lane_lease.main(lease_argv)
    if rc != 0:
        if allow_active_leases:
            return 0, [f"active lease override ({allow_active_leases}): {out_buf.getvalue().strip()}"]
        errors.append(f"conflicting active lane lease: {out_buf.getvalue().strip() or err_buf.getvalue().strip()}")
        return EXIT_LOCKED, errors
    return 0, []


def _run_dev_build(project: Path, build_cmd: list[str] | None = None) -> subprocess.CompletedProcess:
    cmd = build_cmd or [sys.executable, str(REPO / "Scripts/Build/dev_project_build.py"), "--project", str(project)]
    return subprocess.run(cmd, capture_output=True, text=True)


def execute_preflight(
    *,
    project_file: Path,
    owner: str,
    reason: str,
    expected_editable_sha256: str | None = None,
    maps: list[str] | None = None,
    rooms: list[str] | None = None,
    allow_active_leases: str | None = None,
    leases_file: Path | None = None,
    skip_lock_check: bool = False,
    reference_editable: Path | None = None,
    allow_editable_leak: str | None = None,
) -> tuple[int, dict[str, Any]]:
    paths = resolve_project_paths(project_file)
    editable = paths["editable"]
    playable = paths["playable"]
    if not editable.is_file():
        return 1, {"ok": False, "error": f"Project editable ROM not found: {editable}"}

    ed_sha = _sha256(editable)
    if expected_editable_sha256:
        exp = expected_editable_sha256.strip().lower()
        if not ed_sha.startswith(exp):
            return EXIT_CAS_MISMATCH, {
                "ok": False,
                "error": "Compare-And-Swap mismatch: live editable ROM changed since expected baseline",
                "expected_editable_sha256": exp,
                "observed_editable_sha256": ed_sha,
            }

    lock_rc, lock_notes = _check_locks_and_leases(
        owner=owner,
        editable=editable,
        maps=maps or [],
        rooms=rooms or [],
        allow_active_leases=allow_active_leases,
        leases_file=leases_file,
        skip_lock_check=skip_lock_check,
    )
    if lock_rc != 0:
        return lock_rc, {"ok": False, "errors": lock_notes}

    # Compiled data-hook bytes copied into the editable fail the next rebuild's
    # base asserts (Sky, Dec 9-10: found four days later). Catch them here.
    leak = check_editable_leak(paths, reference_editable)
    if leak.get("checked") and not leak["ok"]:
        if not allow_editable_leak:
            return EXIT_EDITABLE_LEAK, {
                "ok": False,
                "action": "preflight",
                "error": leak["error"],
                "editable_leak": leak,
                "report": editable_leak_guard.format_report(leak),
            }
        lock_notes = [*lock_notes, f"editable leak override ({allow_editable_leak}): {leak['error']}"]

    now = _now_utc()
    ts_tag = now.strftime("%Y%m%d_%H%M%S")
    suggested_rollback = paths["backups"] / f"rom_pre_{_slug(reason)}_{ts_tag}.sfc"
    return 0, {
        "ok": True,
        "action": "preflight",
        "owner": owner,
        "reason": reason,
        "project": str(paths["project"]),
        "editable": str(editable),
        "observed_editable_sha256": ed_sha,
        "playable": str(playable),
        "observed_playable_sha256": _sha256(playable) if playable.is_file() else "",
        "suggested_rollback": str(suggested_rollback),
        "git_commit": _git_head(REPO),
        "warnings": lock_notes,
        "editable_leak": {k: leak.get(k) for k in ("checked", "ok", "data_hooks", "base_asserts", "skipped") if k in leak},
    }


def check_editable_leak(paths: dict[str, Path], reference_editable: Path | None = None) -> dict[str, Any]:
    """Run editable_leak_guard against the project's code folder (repo if it has no ASM)."""
    source = paths["code_folder"]
    if not source.is_dir() or next(source.rglob("*.asm"), None) is None:
        source = REPO
    return editable_leak_guard.check_roms(
        editable=paths["editable"],
        playable=paths["playable"],
        source=source,
        reference=reference_editable,
        project=paths["project"],
        manifest=paths["root"] / "manifest.json",
    )


def execute_reconcile(
    *,
    project_file: Path,
    owner: str,
    reason: str,
    expected_editable_sha256: str | None = None,
    rollback: Path | str | None = None,
    maps: list[str] | None = None,
    rooms: list[str] | None = None,
    allow_active_leases: str | None = None,
    rebuild: bool = False,
    apply: bool = False,
    selection_path: Path | None = None,
    coord_dir: Path | None = None,
    leases_file: Path | None = None,
    build_cmd: list[str] | None = None,
    skip_lock_check: bool = False,
    reference_editable: Path | None = None,
    allow_editable_leak: str | None = None,
) -> tuple[int, dict[str, Any]]:
    rc_pre, pre = execute_preflight(
        project_file=project_file,
        owner=owner,
        reason=reason,
        expected_editable_sha256=expected_editable_sha256,
        maps=maps,
        rooms=rooms,
        allow_active_leases=allow_active_leases,
        leases_file=leases_file,
        skip_lock_check=skip_lock_check,
        reference_editable=reference_editable,
        allow_editable_leak=allow_editable_leak,
    )
    if rc_pre != 0:
        return rc_pre, pre

    paths = resolve_project_paths(project_file)
    editable = paths["editable"]
    playable = paths["playable"]
    sel_path = selection_path or gameplay_cartridge.selection_path()
    c_dir = coord_dir or oos_coord.resolve_coord_dir(None)
    old_ed = ""
    if sel_path.is_file():
        try:
            old_ed = str(gameplay_cartridge.read_selection(sel_path).get("current", {}).get("editable_sha256", ""))
        except ValueError:
            old_ed = ""

    ed_sha = pre["observed_editable_sha256"]
    now = _now_utc()
    now_iso = now.isoformat(timespec="seconds").replace("+00:00", "Z")
    ts_tag = now.strftime("%Y%m%d_%H%M%S")
    git_commit = pre["git_commit"]
    result: dict[str, Any] = {
        "ok": True,
        "action": "reconcile",
        "dry_run": not apply,
        "owner": owner,
        "reason": reason,
        "project": str(paths["project"]),
        "old_recorded_editable_sha256": old_ed,
        "observed_editable_sha256": ed_sha,
        "rebuild": rebuild,
        "git_commit": git_commit,
        "warnings": pre.get("warnings", []),
    }
    if not apply:
        if playable.is_file():
            result["observed_playable_sha256"] = _sha256(playable)
        return 0, result

    if rebuild:
        proc = _run_dev_build(paths["project"], build_cmd=build_cmd)
        if proc.returncode != 0:
            return 1, {
                **result,
                "ok": False,
                "error": f"dev_project_build failed (rc={proc.returncode})",
                "build_stdout": proc.stdout[-2000:],
                "build_stderr": proc.stderr[-2000:],
            }
    if not playable.is_file():
        return 1, {**result, "ok": False, "error": f"Playable ROM missing: {playable}"}

    # Verify editable ROM did not mutate underneath us during build.
    ed_after = _sha256(editable)
    if ed_after != ed_sha:
        return EXIT_CAS_MISMATCH, {
            **result,
            "ok": False,
            "error": "Editable ROM changed during reconcile/build; selection not updated",
            "expected_editable_sha256": ed_sha,
            "observed_editable_sha256": ed_after,
        }

    if sel_path.is_file():
        paths["backups"].mkdir(parents=True, exist_ok=True)
        sel_backup = paths["backups"] / f"gameplay_cartridge_pre_{_slug(reason)}_{ts_tag}.json"
        sel_backup.write_text(sel_path.read_text(encoding="utf-8"), encoding="utf-8")
        result["selection_backup"] = str(sel_backup)

    play_sha = _sha256(playable)
    source_desc = f"Reconciled by {owner} ({now_iso}, {git_commit or 'nogit'}): {reason}"
    gameplay_cartridge.record_promotion(
        project=paths["project"],
        editable=editable,
        editable_sha256=ed_sha,
        playable=playable,
        playable_sha256=play_sha,
        source=source_desc,
        rollback=rollback,
        promoted_by=owner,
        promoted_at=now_iso,
        git_commit=git_commit,
        path=sel_path,
    )
    promo_event = oos_coord.record_promotion_event(
        coord_dir=c_dir,
        owner=owner,
        reason=reason,
        old_editable_sha256=old_ed,
        new_editable_sha256=ed_sha,
        new_playable_sha256=play_sha,
        rollback=str(rollback or ""),
        git_commit=git_commit,
        now=now_iso,
    )
    result.update({
        "new_playable_sha256": play_sha,
        "selection_path": str(sel_path),
        "coord_event": promo_event,
    })
    return 0, result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_pre = sub.add_parser("preflight", help="Check lock, active leases, and editable CAS before live edit")
    p_pre.add_argument("--project", type=Path, default=DEFAULT_PROJECT)
    p_pre.add_argument("--owner", required=True)
    p_pre.add_argument("--reason", required=True)
    p_pre.add_argument("--expected-editable-sha256", help="CAS guard against concurrent live edits")
    p_pre.add_argument("--maps", nargs="*", default=[])
    p_pre.add_argument("--rooms", nargs="*", default=[])
    p_pre.add_argument("--allow-active-leases", metavar="REASON")
    p_pre.add_argument("--leases-file", type=Path)
    p_pre.add_argument("--reference-editable", type=Path,
                       help="Known-good editable backup; also checks data hooks that have no base assert")
    p_pre.add_argument("--allow-editable-leak", metavar="REASON",
                       help="Downgrade a compiled-bytes-in-editable finding to a warning (e.g. while restoring it)")
    p_pre.add_argument("--json", action="store_true")

    p_rec = sub.add_parser("reconcile", help="Build Run ROM (optional) + atomically reconcile selection & coord ledger")
    p_rec.add_argument("--project", type=Path, default=DEFAULT_PROJECT)
    p_rec.add_argument("--owner", required=True)
    p_rec.add_argument("--reason", required=True)
    p_rec.add_argument("--expected-editable-sha256", help="CAS guard on observed editable ROM")
    p_rec.add_argument("--rollback", type=Path, help="Rollback backup path to record in selection & ledger")
    p_rec.add_argument("--maps", nargs="*", default=[])
    p_rec.add_argument("--rooms", nargs="*", default=[])
    p_rec.add_argument("--allow-active-leases", metavar="REASON")
    p_rec.add_argument("--rebuild", action="store_true")
    p_rec.add_argument("--apply", action="store_true")
    p_rec.add_argument("--selection", type=Path)
    p_rec.add_argument("--coord-dir", type=Path)
    p_rec.add_argument("--leases-file", type=Path)
    p_rec.add_argument("--reference-editable", type=Path,
                       help="Known-good editable backup; also checks data hooks that have no base assert")
    p_rec.add_argument("--allow-editable-leak", metavar="REASON",
                       help="Downgrade a compiled-bytes-in-editable finding to a warning (e.g. while restoring it)")
    p_rec.add_argument("--json", action="store_true")

    args = ap.parse_args(argv)
    if args.cmd == "preflight":
        rc, payload = execute_preflight(
            project_file=args.project,
            owner=args.owner,
            reason=args.reason,
            expected_editable_sha256=args.expected_editable_sha256,
            maps=args.maps,
            rooms=args.rooms,
            allow_active_leases=args.allow_active_leases,
            leases_file=args.leases_file,
            reference_editable=args.reference_editable,
            allow_editable_leak=args.allow_editable_leak,
        )
    else:
        rc, payload = execute_reconcile(
            project_file=args.project,
            owner=args.owner,
            reason=args.reason,
            expected_editable_sha256=args.expected_editable_sha256,
            rollback=args.rollback,
            maps=args.maps,
            rooms=args.rooms,
            allow_active_leases=args.allow_active_leases,
            rebuild=args.rebuild,
            apply=args.apply,
            selection_path=args.selection,
            coord_dir=args.coord_dir,
            leases_file=args.leases_file,
            reference_editable=args.reference_editable,
            allow_editable_leak=args.allow_editable_leak,
        )
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        tag = "APPLIED" if payload.get("ok") and not payload.get("dry_run", True) else (
            "OK" if payload.get("ok") else "REFUSED"
        )
        if payload.get("report"):
            print(payload["report"], file=sys.stderr)
            payload = {k: v for k, v in payload.items() if k not in ("report", "editable_leak")}
        print(f"[{tag}] {payload.get('action', args.cmd)}: {json.dumps(payload)}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
