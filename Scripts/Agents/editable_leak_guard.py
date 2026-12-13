#!/usr/bin/env python3
"""Catch compiled-cartridge bytes copied into the live editable ROM (read-only).

Between 2026-12-09 16:08 and 2026-12-10 00:26 local, 162 bytes that the ASM
`@hook kind=data` blocks in Dungeons/sky_tower_graphics.asm write into the
compiled playable were copied into `.yazeproj/rom`. Nothing noticed until
`promote_live_rom.py reconcile --rebuild` failed on the source base-value
asserts four days later.

This guard reads the project's compiler source and compares three byte sets
at every data hook:

  editable  the live editable ROM (`.yazeproj/rom`)
  playable  the compiled cartridge (`build_target`)
  base      what the source says the editable must hold before the hook is
            applied: `assert readN($ADDR) == $VALUE` clauses inside the hook's
            span, or a known-good reference editable when one is given

A span is a leak when the editable equals the playable there but differs from
the base. Each finding names the hook, its source file and line, and gives
the `z3ed rom-write` that puts the base bytes back, plus the sha1 that
project.yaze `expected_hash` and manifest.json `romChecksum` must adopt after
the write (computed in memory; this module never writes a ROM).

Usage:
  editable_leak_guard.py --project PROJECT.yaze [--reference-editable ROM] [--json]
  editable_leak_guard.py --editable ROM --playable ROM --source DIR [...]
Exit 0 = clean, 5 = leak found, 1 = invalid input.
"""
from __future__ import annotations

import argparse
import configparser
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any, Iterable

REPO = Path(__file__).resolve().parents[2]
EXIT_LEAK = 5

_HOOK_RE = re.compile(r"^\s*org\s+\$([0-9A-Fa-f]{1,6})\b(?P<rest>.*)$")
_NAME_RE = re.compile(r"\bname=([A-Za-z0-9_.]+)")
_SIZE_RE = re.compile(r"\bprotected_size=(\$[0-9A-Fa-f]+|0x[0-9A-Fa-f]+|\d+)")
_INLINE_DATA_RE = re.compile(r":\s*(db|dw|dl|dd)\s+([^;]*)")
_ASSERT_RE = re.compile(r"^\s*assert\s+(?P<cond>.*)$")
_IF_RE = re.compile(r"^\s*if\s+(?P<cond>.*)$")
_ENDIF_RE = re.compile(r"^\s*endif\b")
_READ_RE = re.compile(
    r"read([1-4])\(\s*(?P<addr>\$[0-9A-Fa-f]+(?:\s*\+\s*\$[0-9A-Fa-f]+)*)\s*\)"
    r"\s*==\s*(?P<val>\$[0-9A-Fa-f]+|\d+)\b"
)
_DATA_WIDTH = {"db": 1, "dw": 2, "dl": 3, "dd": 4}


def snes_to_pc(address: int) -> int | None:
    """LoROM/FastROM ROM address to file offset; None for RAM or unmapped."""
    bank, offset = address >> 16, address & 0xFFFF
    if bank in (0x7E, 0x7F):
        return None
    if offset < 0x8000 and not 0x40 <= (bank & 0x7F) <= 0x6F:
        return None
    return ((bank & 0x7F) << 15) | (offset & 0x7FFF)


def _int(text: str) -> int:
    text = text.strip()
    if text.startswith("$"):
        return int(text[1:], 16)
    if text.lower().startswith("0x"):
        return int(text[2:], 16)
    return int(text)


@dataclass(frozen=True)
class DataHook:
    name: str
    file: str
    line: int
    snes: int
    pc: int
    size: int
    size_known: bool

    @property
    def end(self) -> int:
        return self.pc + self.size


@dataclass(frozen=True)
class BaseAssert:
    file: str
    line: int
    snes: int
    pc: int
    width: int
    value: int

    @property
    def end(self) -> int:
        return self.pc + self.width

    @property
    def base_bytes(self) -> bytes:
        return self.value.to_bytes(self.width, "little")


@dataclass
class Finding:
    hook: DataHook
    pc: int
    base: bytes
    editable: bytes
    playable: bytes
    evidence: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "hook": self.hook.name,
            "file": self.hook.file,
            "line": self.hook.line,
            "snes": f"${self.hook.snes:06X}",
            "pc": f"0x{self.pc:06X}",
            "length": len(self.base),
            "bytes_differ": sum(a != b for a, b in zip(self.editable, self.base)),
            "base": self.base.hex(" "),
            "editable": self.editable.hex(" "),
            "playable": self.playable.hex(" "),
            "evidence": self.evidence,
            "restore": restore_command(self.pc, self.base),
        }


def _iter_asm(source: Path) -> Iterable[Path]:
    for path in sorted(source.rglob("*.asm")):
        rel = path.relative_to(source).parts
        if any(part.startswith(".") or part in {"build", "Roms", "node_modules"} for part in rel):
            continue
        yield path


def _hook_size(rest: str) -> tuple[int, bool]:
    m = _SIZE_RE.search(rest)
    if m:
        return max(1, _int(m.group(1))), True
    m = _INLINE_DATA_RE.search(rest.split("@hook", 1)[0] + " ")
    if m:
        items = [x for x in m.group(2).split(",") if x.strip()]
        return max(1, len(items)) * _DATA_WIDTH[m.group(1)], True
    return 1, False


def collect(source: Path) -> tuple[list[DataHook], list[BaseAssert]]:
    """Every literal-address `org ... @hook kind=data` and `assert readN()==` clause."""
    hooks: list[DataHook] = []
    asserts: list[BaseAssert] = []
    for path in _iter_asm(source):
        rel = path.relative_to(source).as_posix()
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        # Stack of enclosing `if` blocks; True when the condition reads ROM
        # bytes (a one-time seed such as `if read2($09EC00) == $0000`). Asserts
        # under those describe a state the editor may legitimately leave behind.
        if_stack: list[bool] = []
        for lineno, raw in enumerate(text.splitlines(), 1):
            line = raw.split(";", 1)[0] if "@hook" not in raw else raw
            im = _IF_RE.match(line)
            if im:
                if_stack.append("read" in im.group("cond"))
                continue
            if _ENDIF_RE.match(line):
                if if_stack:
                    if_stack.pop()
                continue
            if "@hook" in line and "kind=data" in line:
                m = _HOOK_RE.match(line)
                if m:
                    snes = int(m.group(1), 16)
                    pc = snes_to_pc(snes)
                    if pc is not None:
                        rest = m.group("rest")
                        nm = _NAME_RE.search(rest)
                        size, known = _hook_size(rest)
                        hooks.append(DataHook(
                            name=nm.group(1) if nm else f"{rel}:{lineno}",
                            file=rel, line=lineno, snes=snes, pc=pc,
                            size=size, size_known=known,
                        ))
                continue
            am = _ASSERT_RE.match(line)
            if not am or any(if_stack):
                continue
            cond = am.group("cond")
            # Only conjunctions can be split into independent base facts.
            head = cond.split('"', 1)[0]
            if "||" in head or "!=" in head:
                continue
            for rm in _READ_RE.finditer(head):
                snes = sum(_int(t) for t in rm.group("addr").split("+"))
                pc = snes_to_pc(snes)
                if pc is None:
                    continue
                width = int(rm.group(1))
                value = _int(rm.group("val"))
                if value >= 1 << (8 * width):
                    continue
                asserts.append(BaseAssert(rel, lineno, snes, pc, width, value))
    return hooks, asserts


def restore_command(pc: int, data: bytes) -> str:
    return (
        f'z3ed rom-write --address=0x{pc:06X} --data="{data.hex(" ")}" '
        f"--allow-project-rom --write"
    )


def _owner(hooks: list[DataHook], pc: int, end: int) -> DataHook | None:
    """The smallest hook containing [pc, end), else the one overlapping it most."""
    containing = [h for h in hooks if h.pc <= pc and end <= h.end]
    if containing:
        return min(containing, key=lambda h: h.size)
    overlapping = [h for h in hooks if h.pc < end and pc < h.end]
    if not overlapping:
        return None
    return max(overlapping, key=lambda h: (min(end, h.end) - max(pc, h.pc), -h.size))


MERGE_GAP = 16


def find_leaks(
    editable: bytes,
    playable: bytes,
    hooks: list[DataHook],
    asserts: list[BaseAssert],
    reference: bytes | None = None,
) -> list[Finding]:
    """Spans where editable == playable but editable != base.

    Base bytes come from source asserts inside a data hook's span and, when a
    known-good reference editable is given, from that reference over every
    sized data hook. Nearby leaked bytes (gap <= MERGE_GAP) form one restore.
    """
    if len(editable) != len(playable):
        return []
    size = len(editable)
    base_at: dict[int, int] = {}
    evidence_at: dict[int, list[str]] = {}

    def mark(pc: int, data: bytes, note: str, override: bool) -> None:
        for i, b in enumerate(data):
            at = pc + i
            if override or at not in base_at:
                base_at[at] = b
            evidence_at.setdefault(at, [])
            if note not in evidence_at[at]:
                evidence_at[at].append(note)

    # 1. Source base asserts that fall inside a data hook's span.
    for a in asserts:
        if a.end > size or _owner(hooks, a.pc, a.end) is None:
            continue
        ed = editable[a.pc:a.end]
        if ed == playable[a.pc:a.end] and ed != a.base_bytes:
            mark(a.pc, a.base_bytes,
                 f"{a.file}:{a.line} asserts read{a.width}(${a.snes:06X}) == "
                 f"${a.value:0{a.width * 2}X}", override=True)

    # 2. A known-good reference editable covers spans without asserts.
    if reference is not None and len(reference) == size:
        note = "reference editable differs here; the editable now matches the playable"
        for h in hooks:
            if not h.size_known or h.end > size:
                continue
            ed = editable[h.pc:h.end]
            if ed != playable[h.pc:h.end] or ed == reference[h.pc:h.end]:
                continue
            for i in range(h.size):
                at = h.pc + i
                if editable[at] != reference[at]:
                    mark(at, reference[at:at + 1], note, override=False)

    # Leaked bytes are those whose base differs from the editable.
    leaked = sorted(at for at, b in base_at.items() if editable[at] != b)
    runs: list[list[int]] = []
    for at in leaked:
        if runs and at - runs[-1][1] <= MERGE_GAP:
            runs[-1][1] = at
        else:
            runs.append([at, at])
    findings: list[Finding] = []
    for lo, last in runs:
        hi = last + 1
        base = bytes(base_at.get(i, editable[i]) for i in range(lo, hi))
        notes: list[str] = []
        for i in range(lo, hi):
            for n in evidence_at.get(i, []):
                if n not in notes:
                    notes.append(n)
        notes.sort(key=lambda n: n.startswith("reference"))
        hook = _owner(hooks, lo, hi)
        assert hook is not None
        findings.append(Finding(hook, lo, base, editable[lo:hi], playable[lo:hi], notes))
    return findings


def repaired_sha1(editable: bytes, findings: list[Finding]) -> str:
    buf = bytearray(editable)
    for f in findings:
        buf[f.pc:f.pc + len(f.base)] = f.base
    return hashlib.sha1(bytes(buf)).hexdigest()


def resolve_project(project_file: Path) -> dict[str, Path]:
    project_file = project_file.expanduser().resolve(strict=True)
    root = project_file.parent
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    cfg.read_string(project_file.read_text(encoding="utf-8"))
    return {
        "project": project_file,
        "editable": (root / cfg["files"]["rom_filename"].strip()).resolve(),
        "playable": (root / cfg["build"]["build_target"].strip()).resolve(),
        "source": (root / cfg["files"]["code_folder"].strip()).resolve(),
        "manifest": root / "manifest.json",
    }


def check_roms(
    *,
    editable: Path,
    playable: Path,
    source: Path,
    reference: Path | None = None,
    project: Path | None = None,
    manifest: Path | None = None,
) -> dict[str, Any]:
    """Report dict; report['ok'] is False when a leak is found."""
    report: dict[str, Any] = {"ok": True, "checked": False, "findings": []}
    if not editable.is_file() or not playable.is_file():
        report["skipped"] = "editable or playable ROM missing"
        return report
    if not source.is_dir():
        report["skipped"] = f"compiler source not found: {source}"
        return report
    ed = editable.read_bytes()
    pl = playable.read_bytes()
    if len(ed) != len(pl):
        report["skipped"] = f"editable ({len(ed)}) and playable ({len(pl)}) sizes differ"
        return report
    ref = reference.read_bytes() if reference else None
    hooks, asserts = collect(source)
    findings = find_leaks(ed, pl, hooks, asserts, ref)
    report.update({
        "checked": True,
        "source": str(source),
        "data_hooks": len(hooks),
        "base_asserts": len(asserts),
        "reference": str(reference) if reference else "",
        "findings": [f.as_dict() for f in findings],
    })
    if findings:
        new_sha1 = repaired_sha1(ed, findings)
        report["ok"] = False
        report["restored_sha1"] = new_sha1
        report["restore"] = [f.as_dict()["restore"] for f in findings]
        report["adopt"] = (
            f"after the writes, set {project or 'project.yaze'} [project] expected_hash "
            f"and {manifest or 'manifest.json'} romChecksum to {new_sha1}, then run "
            "`z3ed project-bundle-verify --check-rom-hash`"
        )
        report["error"] = (
            f"{len(findings)} compiled data-hook span(s) leaked into the editable ROM: "
            + ", ".join(sorted({f'{f.hook.name} ({f.hook.file}:{f.hook.line})' for f in findings}))
        )
    return report


def format_report(report: dict[str, Any]) -> str:
    if not report.get("checked"):
        return f"[SKIP] editable leak guard: {report.get('skipped', 'not checked')}"
    if report["ok"]:
        return (f"[OK] editable leak guard: {report['data_hooks']} data hooks, "
                f"{report['base_asserts']} base asserts, no compiled bytes in the editable")
    lines = [f"[LEAK] {report['error']}"]
    for f in report["findings"]:
        lines.append(
            f"  {f['hook']} {f['file']}:{f['line']} pc {f['pc']} len {f['length']} "
            f"({f['bytes_differ']} differ): editable = playable {f['editable']}; base {f['base']}"
        )
        for ev in f["evidence"]:
            lines.append(f"    {ev}")
    lines.append("Restore (after a backup and an oos_coord claim):")
    lines += [f"  {cmd}" for cmd in report["restore"]]
    lines.append(f"Then {report['adopt']}.")
    lines.append("Unasserted bytes in the same hook may also have leaked: compare a pre-leak "
                 "backup with --reference-editable.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--project", type=Path)
    ap.add_argument("--editable", type=Path)
    ap.add_argument("--playable", type=Path)
    ap.add_argument("--source", type=Path)
    ap.add_argument("--reference-editable", type=Path)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    paths: dict[str, Path] = {}
    if args.project:
        paths = resolve_project(args.project)
    editable = args.editable or paths.get("editable")
    playable = args.playable or paths.get("playable")
    source = args.source or paths.get("source") or REPO
    if not editable or not playable:
        ap.error("give --project, or --editable and --playable")
    report = check_roms(
        editable=editable, playable=playable, source=source,
        reference=args.reference_editable,
        project=paths.get("project"), manifest=paths.get("manifest"),
    )
    print(json.dumps(report, indent=2) if args.json else format_report(report))
    if not report.get("checked") and report.get("skipped"):
        return 1
    return 0 if report["ok"] else EXIT_LEAK


if __name__ == "__main__":
    sys.exit(main())
