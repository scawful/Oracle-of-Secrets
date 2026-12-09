#!/usr/bin/env python3
"""Build a private project context for a scratch/variant ROM.

Native Oracle ROMs (OOSOW192 marker) only render through z3ed when the ROM's
SHA-1 equals `[rom] expected_hash` in a `.yaze` project descriptor. A proposal
variant is a scratch ROM, so its hash never matches the live project. This
helper makes `<out>.yazeproj`: symlinks to every entry of the live project
bundle, `rom` -> the scratch ROM, and a private `project.yaze` whose
`expected_hash` is the scratch ROM's SHA-1. Nothing in the live bundle is
written; the ROM is only read.

    python3 proposal_context.py --rom variant.sfc --out ctx_variant.yazeproj
    -> prints the path of ctx_variant.yazeproj/project.yaze

Pass that path as `--project-context` to render_review_sheet.py,
`oracle-render overworld-render`, or `z3ed ... --project-context`.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import sys
from pathlib import Path

LIVE_BUNDLE = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj")
SKIP = {"rom", "project.yaze", ".workspace", "backups"}
HASH_LINE = re.compile(r"^(expected_hash\s*=).*$", re.MULTILINE)


class ContextError(Exception):
    pass


def sha1_file(path: Path) -> str:
    h = hashlib.sha1()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_context(rom: Path, out: Path, live: Path = LIVE_BUNDLE) -> Path:
    rom = Path(rom).expanduser().resolve()
    live = Path(live).expanduser().resolve()
    out = Path(out).expanduser().resolve()
    if not rom.is_file():
        raise ContextError(f"ROM not found: {rom}")
    descriptor = live / "project.yaze"
    if not descriptor.is_file():
        raise ContextError(f"no project.yaze in live bundle {live}")
    if out == live or live in out.parents or out in live.parents:
        raise ContextError(f"refusing to write inside or over the live bundle: {out}")
    text = descriptor.read_text(encoding="utf-8")
    if not HASH_LINE.search(text):
        raise ContextError(f"{descriptor} has no [rom] expected_hash line to rewrite")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for entry in sorted(live.iterdir()):
        if entry.name in SKIP or entry.name.startswith("project.yaze"):
            continue
        (out / entry.name).symlink_to(entry)
    (out / "rom").symlink_to(rom)
    sha1 = sha1_file(rom)
    (out / "project.yaze").write_text(HASH_LINE.sub(lambda m: f"{m.group(1)}{sha1}", text, count=1), encoding="utf-8")
    return out / "project.yaze"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--rom", required=True, help="scratch or variant ROM to bind")
    p.add_argument("--out", required=True, help="new <name>.yazeproj directory (replaced if it exists)")
    p.add_argument("--live", default=str(LIVE_BUNDLE), help="live project bundle to borrow assets from (read-only)")
    args = p.parse_args(argv)
    try:
        print(build_context(Path(args.rom), Path(args.out), Path(args.live)))
    except ContextError as exc:
        print(f"proposal_context: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
