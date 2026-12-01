#!/usr/bin/env python3
"""Compare the content contract of a ROM-derived generated ASM include.

build_rom.sh regenerates tracked includes such as
Dungeons/generated/water_gate_runtime_tables.asm from the base ROM, which
scawful edits live in yaze. Per-room rows follow the ROM and are not a source
change; the build restores the tracked copy afterwards. Only a change to the
include's contract (format comments, non-room labels, directives, defines,
ABI notes) needs a commit, so only that fails the build.

  generated_contract.py check TRACKED REGENERATED
      exit 0: same contract; exit 1: contract changed (diff on stderr).
"""
from __future__ import annotations

import argparse
import difflib
import re
import sys
from pathlib import Path

# Labels for one room's data rows: WaterOverlayData_Room06, WaterFillData_Room25.
ROOM_LABEL = re.compile(r"^\w*_Room[0-9A-Fa-f]{2,3}:")
LABEL = re.compile(r"^[A-Za-z_]\w*:")
ROM_PROVENANCE = re.compile(r"^;\s*Source ROM:", re.I)
DIRECTIVE = re.compile(r"^(pushpc|pullpc|org|incsrc|incbin|namespace|if|endif|else)\b", re.I)
DEFINE = re.compile(r"^!?[A-Za-z_]\w*\s*=")


def signature(text: str) -> list[str]:
    """Lines that define the include's shape, independent of room rows."""
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line in "{}":
            continue
        if line.startswith(";"):
            if not ROM_PROVENANCE.match(line):
                out.append(" ".join(line.split()))
        elif ROOM_LABEL.match(line):
            continue
        elif LABEL.match(line) or DIRECTIVE.match(line) or DEFINE.match(line):
            out.append(" ".join(line.split(";", 1)[0].split()))
    return out


def contract_diff(tracked: str, regenerated: str) -> list[str]:
    return list(difflib.unified_diff(signature(tracked), signature(regenerated),
                                     "tracked contract", "regenerated contract", lineterm=""))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    check = sub.add_parser("check")
    check.add_argument("tracked", type=Path)
    check.add_argument("regenerated", type=Path)
    args = ap.parse_args(argv)
    diff = contract_diff(args.tracked.read_text(encoding="utf-8"),
                         args.regenerated.read_text(encoding="utf-8"))
    if diff:
        print(f"content contract changed: {args.regenerated}", file=sys.stderr)
        print("\n".join(diff), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
