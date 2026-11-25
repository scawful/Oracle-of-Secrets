#!/usr/bin/env python3
"""Atomic Oracle yaze/z3ed repin helper with checksum, lock, doctor, startup, and rollback gates.

Keeps Open Oracle.command, ~/.local/bin/z3ed, and ~/.yaze/oracle/yaze.app pinned
to the same qualified directory while preserving --editor_control=true.

Usage:
  repin_yaze.py --qualified-dir ~/.yaze/qualified/<sha> [--dry-run]
  repin_yaze.py --qualified-dir ~/.yaze/qualified/<sha> --stamp [--source-tip TEXT]
  repin_yaze.py --qualified-dir ~/.yaze/qualified/<sha> \
      --test-rom /path/to/rom --test-manifest /path/to/hack_manifest.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
from typing import Any

DEFAULT_LAUNCHER = Path(
    "~/Zelda/Projects/Oracle-of-Secrets/Open Oracle.command"
).expanduser()
DEFAULT_Z3ED_LINK = Path("~/.local/bin/z3ed").expanduser()
DEFAULT_YAZE_LINK = Path("~/.yaze/oracle/yaze.app").expanduser()
DEFAULT_ROLLBACK_DIR = Path("~/.yaze/rollbacks").expanduser()
DEFAULT_LOCK_SCRIPT = Path(__file__).resolve().with_name("project_rom_lock.py")

YAZE_REL_BIN = Path("yaze.app/Contents/MacOS/yaze")
# A qualified yaze must still be running this long after a headless start.
DEFAULT_STARTUP_SECONDS = 8.0
SHA256_RE = re.compile(r"^([0-9a-fA-F]{64})\b")
PINNED_APP_RE = re.compile(
    r"^(?P<prefix>\s*oracle_app=)(?!.*nightly/current).*yaze\.app/Contents/MacOS/yaze\s*$",
    re.MULTILINE,
)
PINNED_SHA_RE = re.compile(
    r'^(?P<prefix>\s*if \[\[ "\$oracle_actual" != )[0-9a-fA-F]{64}(?P<suffix> \]\]; then\s*)$',
    re.MULTILINE,
)
EXEC_LINE_RE = re.compile(
    r'^(?P<line>\s*exec "\$oracle_app"[^\n]*)$',
    re.MULTILINE,
)


class RepinError(RuntimeError):
    """Validation or staging error preventing an unsafe repin."""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_sha256_file(path: Path) -> str:
    if not path.is_file():
        raise RepinError(f"missing checksum file: {path}")
    first = path.read_text(encoding="utf-8").strip().splitlines()
    if not first:
        raise RepinError(f"empty checksum file: {path}")
    match = SHA256_RE.match(first[0].strip())
    if not match:
        raise RepinError(f"malformed sha256 in {path}: {first[0]!r}")
    return match.group(1).lower()


def atomic_write_bytes(path: Path, data: bytes, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if mode is not None:
            os.chmod(tmp_path, mode)
        os.replace(tmp_path, path)
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def atomic_replace_symlink(link_path: Path, target: Path) -> None:
    """Atomically replace a symlink (including symlinks to directories) via POSIX rename(2)."""
    link_path.parent.mkdir(parents=True, exist_ok=True)
    if link_path.exists() and not link_path.is_symlink():
        raise RepinError(f"refusing to overwrite non-symlink target: {link_path}")
    tmp_link = link_path.parent / f".{link_path.name}.tmp.{os.getpid()}"
    tmp_link.unlink(missing_ok=True)
    try:
        os.symlink(str(target), tmp_link)
        os.replace(tmp_link, link_path)
    finally:
        if tmp_link.is_symlink() or tmp_link.exists():
            tmp_link.unlink(missing_ok=True)


def verify_or_stamp_qualified(
    qualified_dir: Path,
    *,
    stamp: bool = False,
    source_tip: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    qdir = qualified_dir.expanduser().resolve()
    if not qdir.is_dir():
        raise RepinError(f"qualified directory does not exist: {qdir}")
    yaze_app = qdir / "yaze.app"
    yaze_bin = qdir / YAZE_REL_BIN
    z3ed_bin = qdir / "z3ed"
    for label, path in (("yaze binary", yaze_bin), ("z3ed binary", z3ed_bin)):
        if not path.is_file() or not os.access(path, os.X_OK):
            raise RepinError(f"missing or non-executable {label}: {path}")
    yaze_sha = sha256_file(yaze_bin)
    z3ed_sha = sha256_file(z3ed_bin)
    yaze_sha_file = qdir / "yaze.sha256"
    z3ed_sha_file = qdir / "z3ed.sha256"
    source_tip_file = qdir / "SOURCE_TIP.txt"

    stamped = False
    if stamp:
        stamped = True
        if not dry_run:
            atomic_write_bytes(yaze_sha_file, f"{yaze_sha}  {YAZE_REL_BIN.as_posix()}\n".encode("utf-8"))
            atomic_write_bytes(z3ed_sha_file, f"{z3ed_sha}  z3ed\n".encode("utf-8"))
            if source_tip is not None or not source_tip_file.is_file():
                tip_text = (source_tip.strip() if source_tip else qdir.name) + "\n"
                atomic_write_bytes(source_tip_file, tip_text.encode("utf-8"))
    if not (stamp and dry_run):
        recorded_yaze = parse_sha256_file(yaze_sha_file)
        if recorded_yaze != yaze_sha:
            raise RepinError(
                f"yaze.sha256 mismatch in {qdir}: recorded {recorded_yaze}, actual {yaze_sha}"
            )
        recorded_z3ed = parse_sha256_file(z3ed_sha_file)
        if recorded_z3ed != z3ed_sha:
            raise RepinError(
                f"z3ed.sha256 mismatch in {qdir}: recorded {recorded_z3ed}, actual {z3ed_sha}"
            )
        if not source_tip_file.is_file() or not source_tip_file.read_text(encoding="utf-8").strip():
            raise RepinError(f"missing or empty SOURCE_TIP.txt in {qdir} (pass --stamp to create)")

    return {
        "qualified_dir": qdir,
        "yaze_app": yaze_app,
        "yaze_bin": yaze_bin,
        "z3ed_bin": z3ed_bin,
        "yaze_sha256": yaze_sha,
        "z3ed_sha256": z3ed_sha,
        "stamped": stamped,
    }


def check_project_rom_lock(lock_script: Path) -> None:
    if not lock_script.is_file():
        raise RepinError(f"project_rom_lock.py not found: {lock_script}")
    proc = subprocess.run(
        [sys.executable, str(lock_script), "check"],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip() or f"exit {proc.returncode}"
        raise RepinError(f"project ROM lock check failed: {detail}")


def run_graphics_doctor(
    z3ed_bin: Path,
    test_rom: Path,
    test_manifest: Path,
) -> dict[str, Any]:
    rom = test_rom.expanduser().resolve()
    manifest = test_manifest.expanduser().resolve()
    if not rom.is_file():
        raise RepinError(f"test ROM not found: {rom}")
    if not manifest.is_file():
        raise RepinError(f"test manifest not found: {manifest}")
    cmd = [
        str(z3ed_bin),
        "graphics-doctor",
        f"--rom={rom}",
        f"--manifest={manifest}",
        "--headroom",
        "--format=json",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip() or f"exit {proc.returncode}"
        raise RepinError(f"z3ed graphics-doctor failed (exit {proc.returncode}): {detail}")
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise RepinError(f"z3ed graphics-doctor did not return valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise RepinError("z3ed graphics-doctor JSON root is not an object")
    if payload.get("error"):
        raise RepinError(f"z3ed graphics-doctor reported error: {payload['error']}")
    failed = payload.get("failed_decompressions", 0)
    if not isinstance(failed, int) or failed != 0:
        raise RepinError(f"z3ed graphics-doctor reported failed_decompressions={failed!r}")
    return {
        "status": "passed",
        "mode": payload.get("mode"),
        "total_sheets": payload.get("total_sheets"),
        "active_sheets": payload.get("active_sheets"),
        "failed_decompressions": failed,
        "total_region_free_bytes": payload.get("total_region_free_bytes"),
    }


def run_startup_check(yaze_bin: Path, seconds: float = DEFAULT_STARTUP_SECONDS) -> dict[str, Any]:
    """Start yaze headless with scratch settings and refuse a build that exits.

    Headless mode skips the macOS app delegate (no window, no Dock icon) but still
    runs Controller::OnEntry and EditorManager::Initialize, where a startup crash
    happens. HOME and YAZE_APP_DATA_DIR point at a temporary folder so the check
    never reads or writes the user's settings.
    """
    with tempfile.TemporaryDirectory(prefix="repin-yaze-startup-") as data:
        log_path = Path(data) / "startup.log"
        env = dict(os.environ, HOME=data, YAZE_APP_DATA_DIR=data)
        with log_path.open("wb") as log:
            proc = subprocess.Popen(
                [str(yaze_bin), "--headless", "--startup_welcome=hide"],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            try:
                rc = proc.wait(timeout=seconds)
            except subprocess.TimeoutExpired:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                return {"status": "passed", "mode": "headless", "seconds": seconds}
        tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-8:]
    if rc < 0:
        try:
            how = f"signal {signal.Signals(-rc).name}"
        except ValueError:
            how = f"signal {-rc}"
    else:
        how = f"exit {rc}"
    detail = "\n".join(tail).strip() or "(no output)"
    raise RepinError(f"yaze did not survive headless startup ({how} within {seconds:g}s):\n{detail}")


def _format_launcher_app_expr(yaze_bin: Path, home_dir: Path | None = None) -> str:
    home = (home_dir or Path.home()).resolve()
    resolved = yaze_bin.resolve()
    try:
        rel = resolved.relative_to(home)
    except ValueError:
        return str(resolved)
    return f"$HOME/{rel.as_posix()}"


def render_updated_launcher(
    original_text: str,
    yaze_bin: Path,
    yaze_sha256: str,
    *,
    home_dir: Path | None = None,
) -> str:
    app_matches = list(PINNED_APP_RE.finditer(original_text))
    if len(app_matches) != 1:
        raise RepinError(
            f"expected exactly 1 pinned oracle_app= line in launcher, found {len(app_matches)}"
        )
    sha_matches = list(PINNED_SHA_RE.finditer(original_text))
    if len(sha_matches) != 1:
        raise RepinError(
            f"expected exactly 1 oracle_actual SHA-256 guard in launcher, found {len(sha_matches)}"
        )
    exec_matches = list(EXEC_LINE_RE.finditer(original_text))
    if len(exec_matches) != 1:
        raise RepinError(
            f"expected exactly 1 exec \"$oracle_app\" line in launcher, found {len(exec_matches)}"
        )

    app_expr = _format_launcher_app_expr(yaze_bin, home_dir=home_dir)
    updated = PINNED_APP_RE.sub(lambda m: f"{m.group('prefix')}{app_expr}", original_text, count=1)
    updated = PINNED_SHA_RE.sub(
        lambda m: f"{m.group('prefix')}{yaze_sha256}{m.group('suffix')}",
        updated,
        count=1,
    )

    def ensure_editor_control(match: re.Match[str]) -> str:
        line = match.group("line")
        if "--editor_control=true" in line:
            return line
        if re.search(r"--editor_control=\S+", line):
            return re.sub(r"--editor_control=\S+", "--editor_control=true", line, count=1)
        if '"$@"' in line:
            return line.replace('"$@"', '--editor_control=true "$@"', 1)
        return f"{line} --editor_control=true"

    updated = EXEC_LINE_RE.sub(ensure_editor_control, updated, count=1)
    return updated


def validate_zsh_syntax(script_text: str) -> None:
    zsh_bin = shutil.which("zsh") or "/bin/zsh"
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".zsh", delete=False) as tmp:
        tmp_path = Path(tmp.name)
        tmp.write(script_text)
    try:
        proc = subprocess.run([zsh_bin, "-n", str(tmp_path)], capture_output=True, text=True)
        if proc.returncode != 0:
            raise RepinError(f"zsh -n failed on updated launcher: {proc.stderr.strip()}")
    finally:
        tmp_path.unlink(missing_ok=True)


def _snapshot_link(link_path: Path, binary_subpath: Path | None = None) -> dict[str, Any]:
    exists = link_path.is_symlink() or link_path.exists()
    target = os.readlink(link_path) if link_path.is_symlink() else None
    resolved_bin: Path | None = None
    if exists:
        resolved = link_path.resolve()
        resolved_bin = (resolved / binary_subpath) if binary_subpath else resolved
    binary_sha = sha256_file(resolved_bin) if (resolved_bin and resolved_bin.is_file()) else None
    return {
        "path": str(link_path),
        "target": target,
        "binary_sha256": binary_sha,
    }


def repin(
    *,
    qualified_dir: Path,
    launcher: Path = DEFAULT_LAUNCHER,
    z3ed_link: Path = DEFAULT_Z3ED_LINK,
    yaze_link: Path = DEFAULT_YAZE_LINK,
    rollback_dir: Path = DEFAULT_ROLLBACK_DIR,
    lock_script: Path = DEFAULT_LOCK_SCRIPT,
    stamp: bool = False,
    source_tip: str | None = None,
    test_rom: Path | None = None,
    test_manifest: Path | None = None,
    skip_manifest_check: bool = False,
    skip_startup_check: bool = False,
    startup_seconds: float = DEFAULT_STARTUP_SECONDS,
    dry_run: bool = False,
    home_dir: Path | None = None,
) -> dict[str, Any]:
    if (test_rom is None) != (test_manifest is None):
        raise RepinError("--test-rom and --test-manifest must be provided together")

    qinfo = verify_or_stamp_qualified(
        qualified_dir, stamp=stamp, source_tip=source_tip, dry_run=dry_run
    )
    check_project_rom_lock(lock_script)

    doctor_result: dict[str, Any]
    if skip_manifest_check:
        doctor_result = {"status": "skipped", "reason": "--skip-manifest-check"}
    elif test_rom is not None and test_manifest is not None:
        doctor_result = run_graphics_doctor(qinfo["z3ed_bin"], test_rom, test_manifest)
    else:
        doctor_result = {"status": "skipped", "reason": "no --test-rom/--test-manifest provided"}

    startup_result: dict[str, Any]
    if skip_startup_check:
        startup_result = {"status": "skipped", "reason": "--skip-startup-check"}
    else:
        startup_result = run_startup_check(qinfo["yaze_bin"], startup_seconds)

    launcher_path = launcher.expanduser()
    if not launcher_path.is_file():
        raise RepinError(f"launcher script not found: {launcher_path}")
    orig_bytes = launcher_path.read_bytes()
    orig_text = orig_bytes.decode("utf-8")
    orig_mode = stat.S_IMODE(launcher_path.stat().st_mode)
    new_text = render_updated_launcher(
        orig_text, qinfo["yaze_bin"], qinfo["yaze_sha256"], home_dir=home_dir
    )
    validate_zsh_syntax(new_text)
    new_bytes = new_text.encode("utf-8")

    before = {
        "launcher": {
            "path": str(launcher_path),
            "sha256": hashlib.sha256(orig_bytes).hexdigest(),
        },
        "z3ed_link": _snapshot_link(z3ed_link.expanduser()),
        "yaze_link": _snapshot_link(yaze_link.expanduser(), Path("Contents/MacOS/yaze")),
    }
    planned_after = {
        "launcher": {
            "path": str(launcher_path),
            "sha256": hashlib.sha256(new_bytes).hexdigest(),
        },
        "z3ed_link": {
            "path": str(z3ed_link.expanduser()),
            "target": str(qinfo["z3ed_bin"]),
            "binary_sha256": qinfo["z3ed_sha256"],
        },
        "yaze_link": {
            "path": str(yaze_link.expanduser()),
            "target": str(qinfo["yaze_app"]),
            "binary_sha256": qinfo["yaze_sha256"],
        },
    }

    if dry_run:
        return {
            "dry_run": True,
            "qualified_dir": str(qinfo["qualified_dir"]),
            "stamped": qinfo["stamped"],
            "graphics_doctor": doctor_result,
            "startup_check": startup_result,
            "before": before,
            "after": planned_after,
            "rollback_dir": None,
        }

    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    rb_dir = rollback_dir.expanduser() / f"repin-{ts}-{qinfo['yaze_sha256'][:8]}"
    rb_dir.mkdir(parents=True, exist_ok=True)
    rb_launcher = rb_dir / "Open Oracle.command.before"
    atomic_write_bytes(rb_launcher, orig_bytes, mode=orig_mode)
    rollback_meta = {
        "timestamp_utc": ts,
        "qualified_dir": str(qinfo["qualified_dir"]),
        "before": before,
        "planned_after": planned_after,
    }
    atomic_write_bytes(
        rb_dir / "rollback.json",
        (json.dumps(rollback_meta, indent=2) + "\n").encode("utf-8"),
    )

    z3ed_lp = z3ed_link.expanduser()
    yaze_lp = yaze_link.expanduser()
    updated_launcher = False
    updated_z3ed = False
    try:
        atomic_write_bytes(launcher_path, new_bytes, mode=orig_mode)
        updated_launcher = True
        atomic_replace_symlink(z3ed_lp, qinfo["z3ed_bin"])
        updated_z3ed = True
        atomic_replace_symlink(yaze_lp, qinfo["yaze_app"])
    except BaseException:
        if updated_z3ed and before["z3ed_link"]["target"]:
            try:
                atomic_replace_symlink(z3ed_lp, Path(before["z3ed_link"]["target"]))
            except OSError:
                pass
        if updated_launcher:
            try:
                atomic_write_bytes(launcher_path, orig_bytes, mode=orig_mode)
            except OSError:
                pass
        raise

    actual_after = {
        "launcher": {
            "path": str(launcher_path),
            "sha256": sha256_file(launcher_path),
        },
        "z3ed_link": _snapshot_link(z3ed_lp),
        "yaze_link": _snapshot_link(yaze_lp, Path("Contents/MacOS/yaze")),
    }
    return {
        "dry_run": False,
        "qualified_dir": str(qinfo["qualified_dir"]),
        "stamped": qinfo["stamped"],
        "graphics_doctor": doctor_result,
        "startup_check": startup_result,
        "before": before,
        "after": actual_after,
        "rollback_dir": str(rb_dir),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--qualified-dir", required=True, type=Path, help="Qualified directory ~/.yaze/qualified/<sha>")
    ap.add_argument("--stamp", action="store_true", help="Generate yaze.sha256, z3ed.sha256, and SOURCE_TIP.txt")
    ap.add_argument("--source-tip", default=None, help="Text for SOURCE_TIP.txt when --stamp is passed")
    ap.add_argument("--test-rom", type=Path, default=None, help="ROM path for z3ed graphics-doctor preflight")
    ap.add_argument("--test-manifest", type=Path, default=None, help="Manifest path for z3ed graphics-doctor preflight")
    ap.add_argument("--skip-manifest-check", action="store_true", help="Skip z3ed graphics-doctor preflight")
    ap.add_argument("--skip-startup-check", action="store_true", help="Skip the headless yaze startup check")
    ap.add_argument(
        "--startup-seconds",
        type=float,
        default=DEFAULT_STARTUP_SECONDS,
        help="Seconds yaze must stay running after a headless start (default %(default)s)",
    )
    ap.add_argument("--dry-run", action="store_true", help="Validate and show planned changes without writing")
    ap.add_argument("--launcher", type=Path, default=DEFAULT_LAUNCHER)
    ap.add_argument("--z3ed-link", type=Path, default=DEFAULT_Z3ED_LINK)
    ap.add_argument("--yaze-link", type=Path, default=DEFAULT_YAZE_LINK)
    ap.add_argument("--rollback-dir", type=Path, default=DEFAULT_ROLLBACK_DIR)
    ap.add_argument("--lock-script", type=Path, default=DEFAULT_LOCK_SCRIPT)
    ap.add_argument("--json", action="store_true", help="Emit structured JSON summary")
    args = ap.parse_args(argv)

    try:
        result = repin(
            qualified_dir=args.qualified_dir,
            launcher=args.launcher,
            z3ed_link=args.z3ed_link,
            yaze_link=args.yaze_link,
            rollback_dir=args.rollback_dir,
            lock_script=args.lock_script,
            stamp=args.stamp,
            source_tip=args.source_tip,
            test_rom=args.test_rom,
            test_manifest=args.test_manifest,
            skip_manifest_check=args.skip_manifest_check,
            skip_startup_check=args.skip_startup_check,
            startup_seconds=args.startup_seconds,
            dry_run=args.dry_run,
        )
    except RepinError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        mode_tag = "DRY-RUN" if result["dry_run"] else "REPINNED"
        print(f"[{mode_tag}] qualified={result['qualified_dir']}")
        print(f"  graphics-doctor: {result['graphics_doctor']}")
        print(f"  startup-check: {result['startup_check']}")
        print(f"  launcher: {result['before']['launcher']['sha256']} -> {result['after']['launcher']['sha256']}")
        print(
            f"  yaze.app: {result['before']['yaze_link']['binary_sha256']} -> "
            f"{result['after']['yaze_link']['binary_sha256']} ({result['after']['yaze_link']['target']})"
        )
        print(
            f"  z3ed:     {result['before']['z3ed_link']['binary_sha256']} -> "
            f"{result['after']['z3ed_link']['binary_sha256']} ({result['after']['z3ed_link']['target']})"
        )
        if result["rollback_dir"]:
            print(f"  rollback: {result['rollback_dir']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
