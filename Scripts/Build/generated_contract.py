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
  generated_contract.py list
      print tracked ROM-derived include paths (repo-relative), one per line.
"""
from __future__ import annotations

import argparse
import difflib
import re
import sys
from dataclasses import dataclass
from pathlib import Path

# Tracked includes regenerated from the base ROM during build_rom.sh and
# restored afterwards when only room rows change. Shared by build_checks.sh
# (via `generated_contract.py list`) and check_org_overlap.py.
ROM_DERIVED_INCLUDES: tuple[str, ...] = (
    "Dungeons/generated/water_gate_runtime_tables.asm",
    "Dungeons/generated/water_fill_table.asm",
)
ROM_DERIVED_INCLUDE_SET: frozenset[str] = frozenset(ROM_DERIVED_INCLUDES)

# Tracked snapshots that the project Build rebinds to the editable ROM inside
# its isolated compiler copy (package_beta_bps.py runs
# sync_sprite_sets_night_p2_vram.py --bind-project-rosters). Their Bank $09
# list addresses follow the ROM; their rosters are source. They are never
# restored by build_checks.sh, so they are not in ROM_DERIVED_INCLUDES.
ROM_BOUND_SNAPSHOTS: tuple[str, ...] = (
    "Data/overworld/sprite_sets_night_p2_vram.asm",
)
ROM_BOUND_SNAPSHOT_SET: frozenset[str] = frozenset(ROM_BOUND_SNAPSHOTS)

# Untracked outputs written by build_rom.sh: native loader cache (.cache/) and
# gitignored D4 water state binaries from d4_water_rooms.py --derive-saved.
BUILD_CACHE_PREFIX = ".cache/"
D4_WATER_OUTPUT_PREFIX = "Dungeons/generated/d4_water/"
BUILD_OUTPUT_PREFIXES: tuple[str, ...] = (BUILD_CACHE_PREFIX, D4_WATER_OUTPUT_PREFIX)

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


def normalize_rel_path(rel_path: str) -> str:
    norm = rel_path.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    return norm


def is_rom_derived_include(rel_path: str) -> bool:
    return normalize_rel_path(rel_path) in ROM_DERIVED_INCLUDE_SET


def is_rom_bound_snapshot(rel_path: str) -> bool:
    return normalize_rel_path(rel_path) in ROM_BOUND_SNAPSHOT_SET


def is_build_output_path(rel_path: str) -> bool:
    norm = normalize_rel_path(rel_path)
    return any(norm == prefix.rstrip("/") or norm.startswith(prefix)
               for prefix in BUILD_OUTPUT_PREFIXES)


def is_build_derived_path(rel_path: str) -> bool:
    return (is_build_output_path(rel_path) or is_rom_derived_include(rel_path)
            or is_rom_bound_snapshot(rel_path))


# Bank $09 list addresses in a ROM-bound night snapshot: `org $09CF3F`,
# `read1($09CF4B)`, `($09:CF3F / PC $04CF3F)` and the read2 pointer value.
# Pointer-table addresses (`read2($2896EC)`), map ids and db rows stay.
_BANK09_SNES = re.compile(r"\$09:?[0-9A-Fa-f]{4}\b")
_BANK09_PC = re.compile(r"\bPC \$04[89A-Fa-f][0-9A-Fa-f]{3}\b")
_READ2_PTR = re.compile(r"(read2\(\$[0-9A-Fa-f]{6}\)\s*==\s*)\$[0-9A-Fa-f]{4}\b")
_DB_ROW = re.compile(r"^db\b", re.I)


def rom_bound_signature(text: str) -> list[str]:
    """Snapshot lines with the ROM-bound Bank $09 addresses masked.

    Two bindings of the same rosters to different Bank $09 layouts give the
    same signature; any change to a db row, map, pointer table or line gives a
    different one.
    """
    out = []
    for raw in text.splitlines():
        line = " ".join(raw.split())
        if not line:
            continue
        if not _DB_ROW.match(line):
            line = _BANK09_PC.sub("PC $04????", line)
            line = _BANK09_SNES.sub("$09????", line)
            line = _READ2_PTR.sub(r"\1$????", line)
        out.append(line)
    return out


def rom_bound_diff(tracked: str, bound: str) -> list[str]:
    return list(difflib.unified_diff(rom_bound_signature(tracked), rom_bound_signature(bound),
                                     "tracked snapshot", "bound snapshot", lineterm=""))


@dataclass(frozen=True)
class ContractElements:
    """Structural contract items extracted from a tracked ROM-derived include."""

    non_room_labels: tuple[str, ...]
    label_defines: tuple[tuple[str, int | None], ...]
    org_directives: tuple[str, ...]
    pushpc_count: int
    pullpc_count: int
    incsrc_targets: tuple[str, ...]
    incbin_targets: tuple[str, ...]
    namespaces: tuple[str, ...]


def _parse_int_literal(expr: str) -> int | None:
    token = expr.strip()
    if not token:
        return None
    try:
        if token.startswith("$"):
            return int(token[1:], 16)
        if token.lower().startswith("0x"):
            return int(token, 16)
        if token.startswith("%"):
            return int(token[1:], 2)
        return int(token, 10)
    except ValueError:
        return None


def _strip_include_target(arg: str, *, allow_slice: bool = False) -> str:
    s = arg.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        return s[1:-1]
    if s and s[0] in ('"', "'"):
        q = s[0]
        end = s.find(q, 1)
        if end > 0:
            return s[1:end]
    if allow_slice and ":" in s:
        return s.split(":", 1)[0].strip()
    return s


def extract_contract_elements(text: str) -> ContractElements:
    """Extract non-room labels, defines, and directives using signature() rules."""
    non_room_labels: list[str] = []
    label_defines: list[tuple[str, int | None]] = []
    org_directives: list[str] = []
    pushpc_count = 0
    pullpc_count = 0
    incsrc_targets: list[str] = []
    incbin_targets: list[str] = []
    namespaces: list[str] = []

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line in "{}" or line.startswith(";"):
            continue
        code = line.split(";", 1)[0].strip()
        if not code:
            continue
        if ROOM_LABEL.match(code):
            continue
        if LABEL.match(code):
            lbl_name = code.split(":", 1)[0].strip()
            non_room_labels.append(lbl_name)
            rest = code.split(":", 1)[1].strip()
            if not rest or not DIRECTIVE.match(rest):
                continue
            code = rest
        if DIRECTIVE.match(code):
            norm = " ".join(code.split())
            parts = norm.split(None, 1)
            kw = parts[0].lower()
            arg = parts[1] if len(parts) > 1 else ""
            if kw == "org":
                org_directives.append(arg)
            elif kw == "pushpc":
                pushpc_count += 1
            elif kw == "pullpc":
                pullpc_count += 1
            elif kw == "incsrc":
                incsrc_targets.append(normalize_rel_path(_strip_include_target(arg)))
            elif kw == "incbin":
                incbin_targets.append(
                    normalize_rel_path(_strip_include_target(arg, allow_slice=True))
                )
            elif kw == "namespace":
                namespaces.append(arg)
        elif DEFINE.match(code):
            if not code.startswith("!"):
                lhs, rhs = code.split("=", 1)
                label_defines.append((lhs.strip(), _parse_int_literal(rhs)))

    return ContractElements(
        non_room_labels=tuple(non_room_labels),
        label_defines=tuple(label_defines),
        org_directives=tuple(org_directives),
        pushpc_count=pushpc_count,
        pullpc_count=pullpc_count,
        incsrc_targets=tuple(incsrc_targets),
        incbin_targets=tuple(incbin_targets),
        namespaces=tuple(namespaces),
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    check = sub.add_parser("check")
    check.add_argument("tracked", type=Path)
    check.add_argument("regenerated", type=Path)
    sub.add_parser("list", help="Print tracked ROM-derived include paths, one per line.")
    args = ap.parse_args(argv)
    if args.cmd == "list":
        for rel in ROM_DERIVED_INCLUDES:
            print(rel)
        return 0
    diff = contract_diff(args.tracked.read_text(encoding="utf-8"),
                         args.regenerated.read_text(encoding="utf-8"))
    if diff:
        print(f"content contract changed: {args.regenerated}", file=sys.stderr)
        print("\n".join(diff), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
