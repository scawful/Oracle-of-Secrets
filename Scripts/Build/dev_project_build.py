#!/usr/bin/env python3
"""Build the Mac editing project in isolation, then publish its Run output."""
from __future__ import annotations

import argparse
import configparser
import fcntl
import hashlib
import os
from pathlib import Path
import re
import shutil
import signal
import sys
import tempfile

from authoring_bundle_build import _bound, _path
from package_beta_bps import run_isolated_rev5_build

BUILD_ENV_KEYS = (
    "PATH", "HOME", "USER", "LOGNAME", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE",
    "ASAR_BIN", "OOS_Z3ED_BIN", "OOS_YAZE_CHANNEL", "OOS_YAZE_HOME",
)


def _digest(path: Path) -> bytes:
    return hashlib.sha256(path.read_bytes()).digest()


def _cancel_publication(signum: int, _frame: object) -> None:
    raise InterruptedError(f"Build publication interrupted by {signal.Signals(signum).name}")


def _publish(built: Path, output: Path, *, publish_manifest: bool = False) -> None:
    # Publish the cartridge last. Until that replace succeeds the previous
    # Run cartridge remains usable, including when any companion copy fails.
    files = [(built.with_suffix(s), output.with_suffix(s)) for s in (".sym", ".mlb", ".build.json")]
    if publish_manifest:
        files.append((built.with_suffix(".manifest.json"), output.parent / "hack_manifest.json"))
    files.append((built, output))
    if output.parent.resolve(strict=True) != output.parent:
        raise ValueError("Build output directory changed during compilation")
    transaction = Path(tempfile.mkdtemp(prefix=".dev-build-output-", dir=output.parent))
    retain_recovery = False
    try:
        for incoming, target in files:
            if target.is_symlink() or (target.exists() and (
                    not target.is_file() or target.stat().st_nlink != 1)):
                raise ValueError(f"Build output must be an unaliased regular file: {target}")
            shutil.copy2(incoming, transaction / target.name)
            if target.exists():
                shutil.copy2(target, transaction / f"{target.name}.previous")
        published = []
        previous_handler = signal.signal(signal.SIGTERM, _cancel_publication)
        try:
            for _, target in files:
                # Record the target before rename so cancellation immediately
                # after a successful replacement still restores that target.
                published.append(target)
                os.replace(transaction / target.name, target)
        except (OSError, KeyboardInterrupt):
            try:
                for target in reversed(published):
                    if (transaction / target.name).exists():
                        continue
                    previous = transaction / f"{target.name}.previous"
                    if previous.exists():
                        os.replace(previous, target)
                    else:
                        target.unlink(missing_ok=True)
            except (OSError, KeyboardInterrupt) as error:
                retain_recovery = True
                raise RuntimeError(f"Output rollback incomplete. Recovery at {transaction}") from error
            raise
        finally:
            signal.signal(signal.SIGTERM, previous_handler)
    finally:
        if not retain_recovery:
            shutil.rmtree(transaction, ignore_errors=True)


def build(project: Path, *, enable: str = "", disable: str = "") -> None:
    project = project.resolve(strict=True)
    root = project.parent
    environment = dict(os.environ)
    config = configparser.ConfigParser(interpolation=None)
    config.read(project, encoding="utf-8")
    _bound(root, str(project), "YAZE_PROJECT_FILE", environment)
    code = _bound(root, config.get("files", "code_folder"), "YAZE_PROJECT_CODE_FOLDER",
                  environment)
    rom = _bound(root, config.get("files", "rom_filename"), "YAZE_PROJECT_ROM", environment)
    output = _bound(root, config.get("build", "build_target"), "YAZE_PROJECT_OUTPUT",
                    environment)
    match = re.fullmatch(r"oos([0-9]+)x\.sfc", output.name)
    if (not match or output.parent != root / "source-native/Roms"
            or root.suffix != ".yazeproj" or output == rom
            or output != root / config.get("build", "build_target").strip()):
        raise ValueError("Dev Build requires an unredirected bundle source-native/Roms output")
    for section in ("files", "build"):
        if _path(root, config.get(section, "output_folder")) != output.parent:
            raise ValueError(f"[{section}] output_folder differs from build_target")
    receipt_home = root / ".workspace/dev-builds"
    if receipt_home.resolve() != receipt_home:
        raise ValueError("Dev Build workspace must stay in the project bundle")
    receipt_home.mkdir(parents=True, exist_ok=True)
    with (receipt_home / "build.lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        before = (_digest(project), _digest(rom))
        stage = Path(tempfile.mkdtemp(prefix="compiler-", dir=receipt_home))
        try:
            built, _ = run_isolated_rev5_build(
                project, sandbox_dir=stage, version=int(match[1]),
                enable_flags=enable, disable_flags=disable, repo_root=code,
                environment={key: environment[key] for key in BUILD_ENV_KEYS
                             if key in environment},
                omit_source_symlinks=True,
            )
            if (_digest(project), _digest(rom)) != before:
                raise ValueError("Project inputs changed during Dev Build")
            (stage / ".published").touch()
            bound_manifest = config.get("files", "hack_manifest_file", fallback="").strip()
            _publish(built, output, publish_manifest=(
                bool(bound_manifest) and root / bound_manifest == output.parent / "hack_manifest.json"))
        except (OSError, ValueError, RuntimeError):
            # Keep the terminal compiler receipt, when present, for diagnosis.
            failed = stage / "source-native/Roms" / output.with_suffix(".build.json").name
            if failed.is_file():
                os.replace(failed, receipt_home / "last-failed.build.json")
            shutil.rmtree(stage)
            raise
        try:
            previous = sorted(
                (path for path in receipt_home.glob("compiler-*")
                 if path != stage and not path.is_symlink() and path.is_dir()
                 and (path / ".published").is_file()),
                key=lambda path: path.stat().st_mtime,
                reverse=True,
            )
            for obsolete in previous[1:]:
                shutil.rmtree(obsolete)
        except OSError as error:
            print(f"Dev Build succeeded. Snapshot cleanup was incomplete: {error}",
                  file=sys.stderr)
        print(f"Published Run output: {output}")
        print(f"Compiler receipt and snapshot: {built.parent}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--enable", default="")
    parser.add_argument("--disable", default="")
    args = parser.parse_args()
    try:
        build(args.project, enable=args.enable, disable=args.disable)
    except (OSError, ValueError, RuntimeError, configparser.Error) as error:
        print(f"Dev Build: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
