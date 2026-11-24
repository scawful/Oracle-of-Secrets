#!/usr/bin/env python3
"""Pinned Mesen2 OOS copy for agent headless runs.

Agents used to run headless Mesen straight from /Applications/Mesen2 OOS.app,
so a running test blocked every app install, and a receipt could not say which
build ran. A pin is an APFS clone (`cp -c`, near-zero disk) of an app bundle in

    ~/.local/share/mesen2-oos/runtimes/<id>/Mesen2 OOS.app      (OOS_MESEN_RUNTIMES overrides)

where <id> is the first 12 hex digits of SHA-256 over Mesen.dll + MesenCore.dylib.
`current` and `previous` are symlinks. Scripts/Mesen2/mesen2_launch_instance.sh
uses `current` for --headless launches when no --app is given.

Commands:
  mesen2_agent_runtime.py pin [--from APP]   Pin APP (default /Applications/Mesen2 OOS.app) as current
  mesen2_agent_runtime.py rollback           Swap current and previous
  mesen2_agent_runtime.py status [--json]    Show current/previous and every pinned copy
  mesen2_agent_runtime.py path               Print the current app path (exit 1 when none)
  mesen2_agent_runtime.py prune              Delete pins that are not current/previous and not running
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

DEFAULT_SOURCE = Path("/Applications/Mesen2 OOS.app")
APP_NAME = "Mesen2 OOS.app"
HASHED = ("Mesen.dll", "MesenCore.dylib")


def runtimes_dir() -> Path:
    return Path(os.environ.get("OOS_MESEN_RUNTIMES")
                or Path.home() / ".local/share/mesen2-oos/runtimes").expanduser()


def bundle_hashes(app: Path) -> dict[str, str]:
    out = {}
    for name in HASHED:
        path = app / "Contents" / "MacOS" / name
        if not path.is_file():
            raise FileNotFoundError(f"{path} is missing; not a Mesen2 OOS bundle")
        out[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def runtime_id(hashes: dict[str, str]) -> str:
    return hashlib.sha256("".join(hashes[n] for n in HASHED).encode()).hexdigest()[:12]


def _link(name: str) -> Path:
    return runtimes_dir() / name


def _target(name: str) -> str | None:
    link = _link(name)
    return os.readlink(link) if link.is_symlink() else None


def _set_link(name: str, target: str | None) -> None:
    link = _link(name)
    if target is None:
        if link.is_symlink():
            link.unlink()
        return
    tmp = link.with_name(f".{name}.tmp")
    if tmp.is_symlink() or tmp.exists():
        tmp.unlink()
    tmp.symlink_to(target)
    os.replace(tmp, link)


def current_app() -> Path | None:
    target = _target("current")
    if target is None:
        return None
    app = runtimes_dir() / target / APP_NAME
    return app if app.is_dir() else None


def clone_tree(src: Path, dest: Path) -> None:
    """APFS clone when possible (macOS cp -c); plain copy otherwise."""
    if sys.platform == "darwin":
        try:
            subprocess.run(["/bin/cp", "-cR", str(src), str(dest)], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            return
        except subprocess.CalledProcessError:
            if dest.exists():
                shutil.rmtree(dest)
    shutil.copytree(src, dest, symlinks=True)


def pin(source: Path) -> dict:
    source = source.expanduser().resolve()
    hashes = bundle_hashes(source)
    rid = runtime_id(hashes)
    root = runtimes_dir()
    root.mkdir(parents=True, exist_ok=True)
    dest_dir = root / rid
    if not (dest_dir / APP_NAME).is_dir():
        staging = root / f".{rid}.staging"
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir()
        clone_tree(source, staging / APP_NAME)
        if bundle_hashes(staging / APP_NAME) != hashes:
            shutil.rmtree(staging)
            raise RuntimeError("copied bundle hashes differ from the source; source changed mid-copy?")
        (staging / "runtime.json").write_text(json.dumps({
            "id": rid, "source": str(source), "hashes": hashes,
            "pinned_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        }, indent=2) + "\n")
        os.replace(staging, dest_dir)
    old = _target("current")
    if old != rid:
        _set_link("previous", old)
        _set_link("current", rid)
    return {"id": rid, "app": str(dest_dir / APP_NAME), "previous": _target("previous"),
            "hashes": hashes, "changed": old != rid}


def rollback() -> dict:
    cur, prev = _target("current"), _target("previous")
    if prev is None:
        raise RuntimeError("no previous runtime to roll back to")
    _set_link("current", prev)
    _set_link("previous", cur)
    return {"current": prev, "previous": cur}


def running_paths() -> str:
    try:
        return subprocess.run(["/bin/ps", "-axo", "command="], capture_output=True, text=True,
                              timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def pins() -> list[dict]:
    root = runtimes_dir()
    out = []
    if not root.is_dir():
        return out
    cur, prev = _target("current"), _target("previous")
    procs = running_paths()
    for d in sorted(root.iterdir()):
        if d.name.startswith(".") or d.is_symlink() or not d.is_dir():
            continue
        meta = {}
        try:
            meta = json.loads((d / "runtime.json").read_text())
        except (OSError, ValueError):
            pass
        out.append({"id": d.name, "role": "current" if d.name == cur else "previous" if d.name == prev else "",
                    "running": str(d / APP_NAME) in procs, "source": meta.get("source"),
                    "pinned_at": meta.get("pinned_at"), "hashes": meta.get("hashes", {})})
    return out


def prune() -> list[str]:
    removed = []
    for p in pins():
        if p["role"] or p["running"]:
            continue
        shutil.rmtree(runtimes_dir() / p["id"])
        removed.append(p["id"])
    return removed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    pp = sub.add_parser("pin")
    pp.add_argument("--from", dest="source", type=Path, default=DEFAULT_SOURCE)
    sub.add_parser("rollback")
    st = sub.add_parser("status")
    st.add_argument("--json", action="store_true")
    sub.add_parser("path")
    sub.add_parser("prune")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "pin":
            result = pin(args.source)
            print(json.dumps(result, indent=2))
        elif args.cmd == "rollback":
            print(json.dumps(rollback(), indent=2))
        elif args.cmd == "path":
            app = current_app()
            if app is None:
                print("no pinned runtime; run: mesen2_agent_runtime.py pin", file=sys.stderr)
                return 1
            print(app)
        elif args.cmd == "prune":
            print(json.dumps({"removed": prune()}))
        else:
            rows = pins()
            if args.json:
                print(json.dumps({"dir": str(runtimes_dir()), "pins": rows}, indent=2))
            else:
                print(f"runtimes: {runtimes_dir()}")
                for r in rows:
                    flags = " ".join(x for x in (r["role"], "running" if r["running"] else "") if x)
                    print(f"  {r['id']}  {r['pinned_at'] or '?':25}  {flags}")
                if not rows:
                    print("  (none)")
    except (OSError, RuntimeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
