#!/usr/bin/env python3
"""Detect overlapping byte spans emitted across expanded Banks $20+.

Asar's --symbols=wla output emits an `[addr-to-line mapping]` table recording
each assembled statement's SNES address and `file_id:line` in emission order.
Unlike `check_zscream_overlap.py` (which checks only emission start addresses
against ZScream-reserved banks), this guard reconstructs full contiguous
`org`/stream byte spans across Banks $20-$7F (and FastROM mirrors $A0-$FF),
correctly tracking `pushpc`/`pullpc` context hops into Banks < $20, `incbin`
slices, `fill` directives, and multi-byte tail statements, and fails with exact
file, line, and SNES address diagnostics if two distinct emissions overlap.

Deliberate base-image slot patching is explicitly scoped so real overruns
(such as `$34B800`-class Bank $34 or Bank $5F stream collisions) cannot hide:
  1. Single-location symbolic hook overrides (`org <Label>`, <= 8 B, not numeric
     `org $XXXXXX`).
  2. Individual slot overrides inside `Core/gfx_sheet_table.asm` ($23FD00..$23FFFF)
     or `Music/song_banks.asm` OWSongChain ($20B000..$20E43F), provided the
     overlay stays strictly within that base container and does not collide with
     any other override.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

try:
    from . import generated_contract
except ImportError:
    _scripts_build_dir = str(Path(__file__).resolve().parent)
    if _scripts_build_dir not in sys.path:
        sys.path.insert(0, _scripts_build_dir)
    import generated_contract

INCBIN_RE = re.compile(
    r'^\s*incbin\s+(?:"([^"]+)"|\'([^\']+)\'|([^\s:;]+))(?::([^\s;]+))?',
    re.IGNORECASE,
)
DIRECT_ORG_RE = re.compile(r"(?:^|:)\s*org\s+([^:;]+)", re.IGNORECASE)
PUSHPC_RE = re.compile(r"(?:^|:)\s*pushpc\b", re.IGNORECASE)
PULLPC_RE = re.compile(r"(?:^|:)\s*pullpc\b", re.IGNORECASE)
NUMERIC_ORG_ARG_RE = re.compile(r"^\s*(?:\$|\d|owrom\()", re.IGNORECASE)
LABEL_ORG_ARG_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_.\-]*)\b", re.IGNORECASE)
FILL_RE = re.compile(
    r"^\s*(fill|fillword|filllong|filldword)\s+([^\s;]+)",
    re.IGNORECASE,
)
DATA_RE = re.compile(r"^\s*(db|dw|dl|dd)\s+(.+)$", re.IGNORECASE)
NOP_REPEAT_RE = re.compile(r"^\s*nop\s*#\s*(\$?[0-9A-Fa-f]+)\b", re.IGNORECASE)
INSTR_RE = re.compile(r"^\s*([A-Za-z]{2,4})(?:\.([bwl]))?\b\s*(.*)$", re.IGNORECASE)

SINGLE_BYTE_MNEMONICS = {
    "brk", "clc", "cld", "cli", "clv", "dex", "dey", "inx", "iny", "nop",
    "pha", "phb", "phd", "phk", "php", "phx", "phy", "pla", "plb", "pld",
    "plp", "plx", "ply", "rti", "rtl", "rts", "sec", "sed", "sei", "stp",
    "tax", "tay", "tcd", "tcs", "tdc", "tsc", "tsx", "txa", "txs", "txy",
    "tya", "tyx", "wai", "xba", "xce",
}
LONG_JUMP_MNEMONICS = {"jsl", "jml", "mvn", "mvp"}

ALLOWED_BASE_CONTAINERS = (
    # Core/gfx_sheet_table.asm emits helpers ($23FC00+) then 3x$100-row gfx pointer tables
    # ($23FD00..$23FFFF); sheet_overrides/menu_icon_overrides/bg_sheet_overrides patch global rows.
    ("Core/gfx_sheet_table.asm", 0x23FC00, 0x240000, 0x23FD00, 0x240000),
    # Core/gfx_sheet_table.asm emits OOSG v2 5-world $DF-$FE window tables ($5DFC00..$5DFDDF)
    # and the world-select block ($5DFDE0..$5DFF01); sheet_overrides and kits patch disjoint
    # (world, sheet) rows and sheet_overrides the spec's window_worlds inside that span.
    ("Core/gfx_sheet_table.asm", 0x5DFC00, 0x5DFF02, 0x5DFC00, 0x5DFF02),
    # Music/song_banks.asm copies vanilla OWSongChain ($1A9EF5..$1AD333);
    # Music/*.asm patches individual song/header pointers inside that span.
    ("Music/song_banks.asm", 0x20B000, 0x20E43F, 0x20B000, 0x20E43F),
)

# Pre-existing master ASM org overlaps discovered 2026-12-02 when wiring
# check_org_overlap.py into build_rom.sh. Capped at exact current byte counts
# so ANY new overlap or ANY 1-byte growth fails the build (rc=1) while printing
# loud warnings until the affected sprite/kit slices are re-homed.
# Tuple: (lorom_bank, slice_a_start_file, slice_b_start_file, max_overlap_bytes)
PENDING_LIVE_OVERLAP_DEBT: tuple[tuple[int, str, str, int], ...] = ()

HEX8_RE = re.compile(r"^[0-9A-Fa-f]{8}$")
SNES_NUMERIC_ORG_RE = re.compile(r"^(?:\$|0x)([0-9A-Fa-f]{4,6})$", re.IGNORECASE)
# ROM-bound night snapshot: the list bank and its pointer-table asserts.
ROM_BOUND_LIST_BANK = 0x09
_ROM_BOUND_PTR_ASSERT_RE = re.compile(
    r"^assert\s+read2\(\$([0-9A-Fa-f]{6})\)\s*==\s*\$[0-9A-Fa-f]{4}\b", re.IGNORECASE
)
RESTORABLE_FLAGS = {"Config/module_flags.asm", "Config/feature_flags.asm"}
NON_ASSEMBLY_RECEIPT_PREFIXES = ("Scripts/", "Tests/")
NON_ASSEMBLY_RECEIPT_SUFFIXES = (".yaze", ".toml")
EXIT_SOURCE_MISMATCH = 2


@dataclass(frozen=True)
class EmissionSlice:
    start_pc: int
    end_pc: int  # exclusive
    start_bank: int
    start_file: str
    start_line: int
    last_file: str
    last_line: int
    entry_count: int
    symbolic_org_label: Optional[str] = None

    @property
    def start_snes(self) -> int:
        return pc_to_snes(self.start_pc, fastrom=bool(self.start_bank & 0x80))

    @property
    def last_snes(self) -> int:
        return pc_to_snes(self.end_pc - 1, fastrom=bool(self.start_bank & 0x80))

    @property
    def size(self) -> int:
        return self.end_pc - self.start_pc


@dataclass(frozen=True)
class OverlapViolation:
    overlap_start_pc: int
    overlap_end_pc: int
    slice_a: EmissionSlice
    slice_b: EmissionSlice

    @property
    def overlap_bytes(self) -> int:
        return self.overlap_end_pc - self.overlap_start_pc

    def format_diagnostic(self) -> str:
        s_addr = pc_to_snes(self.overlap_start_pc)
        e_addr = pc_to_snes(self.overlap_end_pc - 1)
        bank = (s_addr >> 16) & 0x7F
        a = self.slice_a
        b = self.slice_b
        return (
            f"Overlap in Bank ${bank:02X} (${s_addr:06X}..${e_addr:06X}, "
            f"{self.overlap_bytes} B):\n"
            f"  A: ${a.start_snes:06X}..${a.last_snes:06X} ({a.size} B) "
            f"{a.start_file}:{a.start_line} -> {a.last_file}:{a.last_line}\n"
            f"  B: ${b.start_snes:06X}..${b.last_snes:06X} ({b.size} B) "
            f"{b.start_file}:{b.start_line} -> {b.last_file}:{b.last_line}"
        )


@dataclass(frozen=True)
class SymSourceEntry:
    file_id: str
    crc32: Optional[int]
    crc32_hex: str
    raw_path: str
    rel_path: str
    outside_root: bool


@dataclass(frozen=True)
class SymMetadata:
    source_entries: list[SymSourceEntry]
    rom_crc32: Optional[int]
    rom_crc32_hex: Optional[str]


@dataclass(frozen=True)
class SourceMismatch:
    kind: str
    path: str
    detail: str


@dataclass(frozen=True)
class SourceMatchResult:
    mismatched_derived_files: frozenset[str] = frozenset()
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class _SymStream:
    start_bank: int
    start_addr: int
    start_pc: int
    last_bank: int
    last_addr: int
    last_pc: int
    prev_other_bank: Optional[int]
    prev_other_pc: Optional[int]
    next_other_bank: Optional[int]
    next_other_pc: Optional[int]


@dataclass(frozen=True)
class _SymContractData:
    labels: list[tuple[int, int, str]]
    rom_labels_by_pc: dict[int, list[str]]
    mappings: list[tuple[int, int, str, int]]


class SourceMismatchError(RuntimeError):
    """Raised when a .sym, ROM, or build receipt does not match the source tree."""

    def __init__(
        self,
        mismatches: list[SourceMismatch],
        *,
        sym_path: Path,
        root: Path,
        receipt_path: Optional[Path] = None,
        rom_path: Optional[Path] = None,
        receipt_root: Optional[str] = None,
        receipt_git_commit: Optional[str] = None,
    ) -> None:
        self.mismatches = mismatches
        self.sym_path = sym_path
        self.root = root
        self.receipt_path = receipt_path
        self.rom_path = rom_path
        self.receipt_root = receipt_root
        self.receipt_git_commit = receipt_git_commit
        super().__init__(self.format_diagnostic())

    def format_diagnostic(self, max_items: int = 15) -> str:
        lines = [
            f"Refusing org_overlap check: symbol/receipt inputs do not match source tree "
            f"{self.root} ({len(self.mismatches)} mismatch(es)).",
            f"  symbols: {self.sym_path}",
        ]
        if self.rom_path is not None:
            lines.append(f"  rom:     {self.rom_path}")
        if self.receipt_path is not None:
            lines.append(f"  receipt: {self.receipt_path}")
        if self.receipt_root:
            lines.append(f"  receipt build root: {self.receipt_root}")
        if self.receipt_git_commit:
            lines.append(f"  receipt git commit: {self.receipt_git_commit}")
        for m in self.mismatches[:max_items]:
            lines.append(f"  - [{m.kind}] {m.path}: {m.detail}")
        remaining = len(self.mismatches) - max_items
        if remaining > 0:
            lines.append(f"  ... and {remaining} more mismatch(es)")
        lines.append(
            "Pass --root <matching-build-tree> or rebuild the ROM from this tree."
        )
        return "\n".join(lines)


def snes_to_lorom_pc(bank: int, addr: int) -> int:
    return ((bank & 0x7F) << 15) | (addr & 0x7FFF)


def pc_to_snes(pc: int, fastrom: bool = False) -> int:
    bank = (pc >> 15) | (0x80 if fastrom else 0x00)
    off = 0x8000 | (pc & 0x7FFF)
    return (bank << 16) | off


def _parse_incbin_offset(token: str) -> Optional[int]:
    """Parse an Asar incbin slice offset (Asar treats bare incbin offsets like `2-0E` as hex)."""
    t = token.strip()
    if not t:
        return None
    if t.startswith("$"):
        t = t[1:]
    elif t.lower().startswith("0x"):
        t = t[2:]
    try:
        return int(t, 16)
    except ValueError:
        return None


def _parse_int_literal(token: str) -> Optional[int]:
    t = token.strip()
    if not t:
        return None
    if t.startswith("$"):
        try:
            return int(t[1:], 16)
        except ValueError:
            return None
    try:
        return int(t, 0)
    except ValueError:
        return None


class _SourceInspector:
    def __init__(self, root: Path) -> None:
        self.root = root
        self._lines: dict[str, list[str]] = {}

    def lines(self, rel_path: str) -> list[str]:
        if rel_path not in self._lines:
            p = self.root / rel_path
            if not p.is_file():
                p_abs = Path(rel_path)
                p = p_abs if p_abs.is_file() else p
            if p.is_file():
                self._lines[rel_path] = p.read_text(
                    encoding="utf-8", errors="ignore"
                ).splitlines()
            else:
                self._lines[rel_path] = []
        return self._lines[rel_path]

    def line(self, rel_path: str, line_no: int) -> str:
        arr = self.lines(rel_path)
        return arr[line_no - 1] if 1 <= line_no <= len(arr) else ""

    def incbin_length(self, rel_path: str, code: str) -> Optional[int]:
        m = INCBIN_RE.match(code)
        if not m:
            return None
        target = m.group(1) or m.group(2) or m.group(3)
        slice_spec = m.group(4)
        src_dir = (self.root / rel_path).parent
        cand = src_dir / target
        if not cand.is_file():
            cand = self.root / target
        if not cand.is_file():
            return None
        fsize = cand.stat().st_size
        if not slice_spec:
            return fsize
        for sep in ("..", "-"):
            if sep in slice_spec:
                a, b = slice_spec.split(sep, 1)
                start = _parse_incbin_offset(a) if a else 0
                end = _parse_incbin_offset(b) if b else fsize
                if start is not None and end is not None:
                    return max(0, end - start)
        return fsize

    def last_substatement_span(self, rel_path: str, line_no: int) -> tuple[int, bool]:
        """Return (byte_size, is_bulk_exact) for the final sub-statement on line_no."""
        raw = self.line(rel_path, line_no)
        code = raw.split(";", 1)[0].strip()
        if not code:
            return 1, False
        if ":" in code and not INCBIN_RE.match(code):
            parts = [
                p.strip()
                for p in code.split(":")
                if p.strip() and not p.strip().endswith(":")
            ]
            if parts:
                return self._single_stmt_span(rel_path, parts[-1])
        return self._single_stmt_span(rel_path, code)

    def _single_stmt_span(self, rel_path: str, code: str) -> tuple[int, bool]:
        inc_len = self.incbin_length(rel_path, code)
        if inc_len is not None:
            return max(1, inc_len), True

        fm = FILL_RE.match(code)
        if fm:
            width = {"fill": 1, "fillword": 2, "filllong": 3, "filldword": 4}[
                fm.group(1).lower()
            ]
            cnt = _parse_int_literal(fm.group(2))
            if cnt is not None:
                return max(1, cnt * width), True
            return 256, False

        nm = NOP_REPEAT_RE.match(code)
        if nm:
            cnt = _parse_int_literal(nm.group(1))
            if cnt is not None:
                return max(1, cnt), True

        dm = DATA_RE.match(code)
        if dm:
            directive = dm.group(1).lower()
            width = {"db": 1, "dw": 2, "dl": 3, "dd": 4}[directive]
            args = dm.group(2)
            total = 0
            in_quote: Optional[str] = None
            quote_len = 0
            cur_tok: list[str] = []
            for ch in args:
                if in_quote:
                    if ch == in_quote:
                        total += max(1, quote_len)
                        in_quote = None
                        cur_tok = []
                    else:
                        quote_len += 1
                elif ch in ('"', "'"):
                    in_quote = ch
                    quote_len = 0
                elif ch == ",":
                    if "".join(cur_tok).strip():
                        total += width
                    cur_tok = []
                else:
                    cur_tok.append(ch)
            if "".join(cur_tok).strip():
                total += width
            return max(1, total), False

        im = INSTR_RE.match(code)
        if im:
            op = im.group(1).lower()
            suffix = (im.group(2) or "").lower()
            operand = im.group(3).strip()
            if op in SINGLE_BYTE_MNEMONICS and not operand:
                return 1, False
            if op in LONG_JUMP_MNEMONICS:
                return 4, False
            if suffix == "l":
                return 4, False
            if suffix == "w":
                return 3, False
            if suffix == "b":
                return 2, False
            if operand.startswith("#") or operand.upper() == "A" or not operand:
                return (2 if operand else 1), False
            if op in ("bcc", "bcs", "beq", "bne", "bmi", "bpl", "bvc", "bvs", "bra"):
                return 2, False
            if op in ("brl", "per"):
                return 3, False
        return 1, False

    def active_org_before(
        self, prev_fn: str, prev_ln: int, cur_fn: str, cur_ln: int
    ) -> Optional[str]:
        """Return an org expression immediately introducing (cur_fn, cur_ln).

        Walks backward across balanced pushpc..pullpc pairs and stops at any
        prior emitting statement, macro invocation, or loop boundary so macros
        and `for` loops never falsely inherit an earlier file-header `org`.
        """
        arr = self.lines(cur_fn)
        if not arr:
            return None
        hi = min(cur_ln - 1, len(arr) - 1)
        # Note: strict `cur_ln > prev_ln` so repeated invocations of the same
        # macro line (`cur_ln == prev_ln`, e.g. consecutive `%Hook_Vanilla_Main`)
        # still scan upward and detect the macro's `org <Label>` jump.
        lo = prev_ln if (prev_fn == cur_fn and cur_ln > prev_ln) else 0
        lo = max(0, lo)
        depth = 0
        non_emitting_re = re.compile(
            r"^(?:[A-Za-z0-9_.\-+]+:|[\+\-]+$|[.][A-Za-z_]\w*$|assert\b|print\b|warnpc\b|namespace\b|"
            r"if\b|elseif\b|else\b|endif\b|!?[A-Za-z_]\w*\s*#?=|\{|\}|"
            r"fillbyte\b|padbyte\b|base\b|dpbase\b|optimize\b|math\b|warnings\b|"
            r"lorom\b|hirom\b|exlorom\b|exhirom\b|table\b|cleartable\b|check\b|"
            r"function\b|struct\b|endstruct\b|macro\b|endmacro\b|for\b|endfor\b)",
            re.IGNORECASE,
        )
        for idx in range(hi, lo - 1, -1):
            code = arr[idx].split(";", 1)[0].strip()
            # Split only on multi-statement ':' separators (`:` followed by non-empty code),
            # keeping standalone labels like `WaywardEntry:` intact with their trailing `:`.
            segs = [
                s.strip()
                for s in re.split(r":(?=\s*\S)", code)
                if s.strip()
            ]
            for seg in reversed(segs):
                if not seg:
                    continue
                if PULLPC_RE.match(seg):
                    depth += 1
                elif PUSHPC_RE.match(seg):
                    if depth > 0:
                        depth -= 1
                    else:
                        return None
                elif depth == 0:
                    om = DIRECT_ORG_RE.match(seg)
                    if om:
                        return om.group(1).strip()
                    # Stop if we hit a prior emitting line/macro/loop (skip cur_ln itself on first pass)
                    if idx < hi and not non_emitting_re.match(seg):
                        return None
        return None

    def preceding_symbolic_org(self, rel_path: str, start_line: int) -> Optional[str]:
        """Return label name if slice is preceded immediately by `org <Label>` (non-numeric)."""
        org_expr = self.active_org_before("", 0, rel_path, start_line)
        if org_expr is None:
            return None
        if NUMERIC_ORG_ARG_RE.match(org_expr):
            return None
        lm = LABEL_ORG_ARG_RE.match(org_expr)
        return lm.group(1) if lm else None


def _resolve_sym_path(raw_path: str, root: Path) -> tuple[str, bool]:
    """Normalize a WLA [source files] path against root; return (path, outside_root)."""
    norm = raw_path.replace("\\", "/")
    cand = Path(norm)
    if cand.is_absolute():
        root_resolved = root.resolve()
        abs_cand = Path(os.path.abspath(norm))
        for base in (Path(os.path.abspath(str(root))), root_resolved):
            try:
                return abs_cand.relative_to(base).as_posix(), False
            except ValueError:
                pass
        # Handle symlinked parent prefixes (e.g. /var -> /private/var) without
        # dereferencing symlinks inside root (e.g. shadow-dir symlinks).
        for parent in abs_cand.parents:
            try:
                if parent.resolve() == root_resolved:
                    return abs_cand.relative_to(parent).as_posix(), False
            except OSError:
                pass
        try:
            return cand.resolve().relative_to(root_resolved).as_posix(), False
        except ValueError:
            return norm, True
    rel = os.path.normpath(norm).replace("\\", "/")
    if rel == "." or rel == ".." or rel.startswith("../") or rel.startswith("/"):
        return norm, True
    return rel, False


def _normalize_sym_path(raw_path: str, root: Path) -> str:
    rel, _ = _resolve_sym_path(raw_path, root)
    return rel


def _crc32_file(path: Path) -> int:
    crc = 0
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1 << 20)
            if not chunk:
                break
            crc = zlib.crc32(chunk, crc)
    return crc & 0xFFFFFFFF


def _sha256_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1 << 20)
            if not chunk:
                break
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _load_receipt_json(path: Path) -> Optional[dict]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def _discover_sibling_receipt(
    sym_path: Path,
    rom_path: Optional[Path],
    *,
    sym_sha: Optional[str] = None,
    rom_sha: Optional[str] = None,
) -> tuple[Optional[Path], Optional[dict]]:
    """Find a sibling .build.json whose recorded artifact SHA-256 matches sym or rom."""
    candidates: list[Path] = [
        sym_path.with_suffix(".build.json"),
        Path(f"{sym_path}.build.json"),
    ]
    if rom_path is not None:
        candidates.extend(
            [
                rom_path.with_suffix(".build.json"),
                Path(f"{rom_path}.build.json"),
            ]
        )
    seen: set[Path] = set()
    computed_sym_sha = sym_sha
    for cand in candidates:
        try:
            resolved = cand.resolve()
        except OSError:
            continue
        if resolved in seen or not resolved.is_file():
            continue
        seen.add(resolved)
        doc = _load_receipt_json(resolved)
        if doc is None:
            continue
        artifacts = doc.get("artifacts")
        if not isinstance(artifacts, dict):
            continue
        sym_art = artifacts.get("symbols")
        rom_art = artifacts.get("output_rom")
        rec_sym_sha = sym_art.get("sha256") if isinstance(sym_art, dict) else None
        rec_rom_sha = rom_art.get("sha256") if isinstance(rom_art, dict) else None
        if rec_sym_sha is not None:
            if computed_sym_sha is None:
                computed_sym_sha, _ = _sha256_file(sym_path)
            if rec_sym_sha == computed_sym_sha:
                return resolved, doc
        if rom_sha is not None and rec_rom_sha is not None and rec_rom_sha == rom_sha:
            return resolved, doc
    return None, None


def _is_assembly_receipt_file(rel_path: str, sym_rel_paths: set[str]) -> bool:
    if rel_path in sym_rel_paths:
        return True
    if rel_path.startswith(NON_ASSEMBLY_RECEIPT_PREFIXES):
        return False
    if rel_path.endswith(NON_ASSEMBLY_RECEIPT_SUFFIXES):
        return False
    return True


def parse_wla_sym_metadata(
    sym_path: Path,
    root: Optional[Path] = None,
) -> SymMetadata:
    """Parse [source files] (with CRC32s) and optional [rom checksum] from WLA .sym."""
    lines = sym_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    try:
        sf_idx = lines.index("[source files]") + 1
    except ValueError as exc:
        raise ValueError(f"Missing [source files] section in {sym_path}") from exc

    source_entries: list[SymSourceEntry] = []
    for line in lines[sf_idx:]:
        s = line.strip()
        if s.startswith("["):
            break
        if not s or s.startswith(";"):
            continue
        parts = s.split(None, 2)
        if len(parts) != 3:
            continue
        fid, crc_raw, raw_path = parts[0], parts[1].lower(), parts[2]
        crc_val = int(crc_raw, 16) if HEX8_RE.match(crc_raw) else None
        if root is not None:
            rel_path, outside_root = _resolve_sym_path(raw_path, root)
        else:
            rel_path, outside_root = raw_path.replace("\\", "/"), False
        source_entries.append(
            SymSourceEntry(
                file_id=fid,
                crc32=crc_val,
                crc32_hex=crc_raw,
                raw_path=raw_path,
                rel_path=rel_path,
                outside_root=outside_root,
            )
        )

    rom_crc32: Optional[int] = None
    rom_crc32_hex: Optional[str] = None
    try:
        rc_idx = lines.index("[rom checksum]") + 1
    except ValueError:
        rc_idx = -1
    if rc_idx >= 0:
        for line in lines[rc_idx:]:
            s = line.strip()
            if s.startswith("["):
                break
            if not s or s.startswith(";"):
                continue
            token = s.split()[0].lower()
            if HEX8_RE.match(token):
                rom_crc32 = int(token, 16)
                rom_crc32_hex = token
            break

    return SymMetadata(
        source_entries=source_entries,
        rom_crc32=rom_crc32,
        rom_crc32_hex=rom_crc32_hex,
    )


def _parse_sym_contract_data(sym_path: Path) -> _SymContractData:
    """Parse [labels] and [addr-to-line mapping] for derived-include contract checks."""
    lines = sym_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    labels: list[tuple[int, int, str]] = []
    rom_labels_by_pc: dict[int, list[str]] = {}
    mappings: list[tuple[int, int, str, int]] = []

    section = ""
    for line in lines:
        s = line.strip()
        if not s or s.startswith(";"):
            continue
        if s.startswith("[") and s.endswith("]"):
            section = s
            continue
        if section == "[labels]":
            parts = s.split(None, 1)
            if len(parts) != 2 or ":" not in parts[0]:
                continue
            b_s, o_s = parts[0].split(":", 1)
            try:
                bank = int(b_s, 16)
                addr = int(o_s, 16)
            except ValueError:
                continue
            name = parts[1].strip()
            labels.append((bank, addr, name))
            if addr >= 0x8000:
                pc = snes_to_lorom_pc(bank, addr)
                rom_labels_by_pc.setdefault(pc, []).append(name)
        elif section == "[addr-to-line mapping]":
            parts = s.split()
            if len(parts) != 2 or ":" not in parts[0] or ":" not in parts[1]:
                continue
            b_s, o_s = parts[0].split(":", 1)
            fid, lno_hex = parts[1].split(":", 1)
            try:
                bank = int(b_s, 16)
                addr = int(o_s, 16)
                ln = int(lno_hex, 16)
            except ValueError:
                continue
            if addr < 0x8000:
                continue
            mappings.append((bank, addr, fid, ln))

    return _SymContractData(
        labels=labels,
        rom_labels_by_pc=rom_labels_by_pc,
        mappings=mappings,
    )


def _extract_file_streams(
    mappings: list[tuple[int, int, str, int]],
    file_id: str,
) -> tuple[list[_SymStream], set[int]]:
    """Collect contiguous ROM emission streams and exact emitted PCs for one file_id."""
    streams: list[_SymStream] = []
    exact_pcs: set[int] = set()
    cur: Optional[dict] = None
    last_other_bank: Optional[int] = None
    last_other_pc: Optional[int] = None

    for bank, addr, fid, _ in mappings:
        pc = snes_to_lorom_pc(bank, addr)
        if fid != file_id:
            if cur is not None:
                streams.append(
                    _SymStream(
                        start_bank=cur["start_bank"],
                        start_addr=cur["start_addr"],
                        start_pc=cur["start_pc"],
                        last_bank=cur["last_bank"],
                        last_addr=cur["last_addr"],
                        last_pc=cur["last_pc"],
                        prev_other_bank=cur["prev_other_bank"],
                        prev_other_pc=cur["prev_other_pc"],
                        next_other_bank=bank,
                        next_other_pc=pc,
                    )
                )
                cur = None
            last_other_bank = bank
            last_other_pc = pc
            continue

        exact_pcs.add(pc)
        if cur is None:
            cur = {
                "start_bank": bank,
                "start_addr": addr,
                "start_pc": pc,
                "last_bank": bank,
                "last_addr": addr,
                "last_pc": pc,
                "prev_other_bank": last_other_bank,
                "prev_other_pc": last_other_pc,
            }
            continue

        if pc < cur["last_pc"] or (pc - cur["last_pc"]) > 256:
            streams.append(
                _SymStream(
                    start_bank=cur["start_bank"],
                    start_addr=cur["start_addr"],
                    start_pc=cur["start_pc"],
                    last_bank=cur["last_bank"],
                    last_addr=cur["last_addr"],
                    last_pc=cur["last_pc"],
                    prev_other_bank=cur["prev_other_bank"],
                    prev_other_pc=cur["prev_other_pc"],
                    next_other_bank=None,
                    next_other_pc=None,
                )
            )
            cur = {
                "start_bank": bank,
                "start_addr": addr,
                "start_pc": pc,
                "last_bank": bank,
                "last_addr": addr,
                "last_pc": pc,
                "prev_other_bank": None,
                "prev_other_pc": None,
            }
        else:
            cur["last_bank"] = bank
            cur["last_addr"] = addr
            cur["last_pc"] = pc

    if cur is not None:
        streams.append(
            _SymStream(
                start_bank=cur["start_bank"],
                start_addr=cur["start_addr"],
                start_pc=cur["start_pc"],
                last_bank=cur["last_bank"],
                last_addr=cur["last_addr"],
                last_pc=cur["last_pc"],
                prev_other_bank=cur["prev_other_bank"],
                prev_other_pc=cur["prev_other_pc"],
                next_other_bank=None,
                next_other_pc=None,
            )
        )
    return streams, exact_pcs


def _label_matches(sym_name: str, expected: str) -> bool:
    return sym_name == expected or sym_name.endswith("_" + expected)


def _label_prefix(sym_name: str, expected: str) -> str:
    if sym_name == expected:
        return ""
    return sym_name[: len(sym_name) - len(expected)]


def _is_non_room_top_label(sym_name: str) -> bool:
    if not sym_name or sym_name.startswith(":"):
        return False
    if not (sym_name[0].isalpha() or sym_name[0] == "_"):
        return False
    return generated_contract.ROOM_LABEL.match(f"{sym_name}:") is None


def _receipt_generated_contract_status(receipt_doc: Optional[dict]) -> Optional[str]:
    if not isinstance(receipt_doc, dict):
        return None
    checks = receipt_doc.get("checks")
    if isinstance(checks, list):
        for item in checks:
            if isinstance(item, dict) and item.get("name") == "generated_contract":
                status = item.get("status")
                if isinstance(status, str):
                    return status
    elif isinstance(checks, dict):
        item = checks.get("generated_contract")
        if isinstance(item, dict) and isinstance(item.get("status"), str):
            return item["status"]
    return None


def _find_preserved_regenerated_text(
    rel_path: str,
    receipt_doc: Optional[dict],
    *,
    expected_crc: Optional[int] = None,
) -> Optional[str]:
    """Return unrestored regenerated include text when the receipt artifact is still intact."""
    if not isinstance(receipt_doc, dict):
        return None
    artifacts = receipt_doc.get("artifacts")
    if not isinstance(artifacts, dict):
        return None
    stem = Path(rel_path).stem
    art = artifacts.get(f"assembled_{stem}")
    if not isinstance(art, dict):
        return None
    art_path_raw = art.get("path")
    art_sha = art.get("sha256")
    if not isinstance(art_path_raw, str) or not isinstance(art_sha, str):
        return None
    art_path = Path(art_path_raw)
    if not art_path.is_file():
        return None
    actual_sha, _ = _sha256_file(art_path)
    if actual_sha != art_sha:
        return None
    if expected_crc is not None and _crc32_file(art_path) != expected_crc:
        return None
    try:
        return art_path.read_text(encoding="utf-8")
    except OSError:
        return None


def _verify_derived_include_contract(
    rel_path: str,
    tracked_path: Path,
    *,
    sym_entry: Optional[SymSourceEntry],
    sym_contract: Optional[_SymContractData],
    sym_rel_paths: set[str],
    receipt_doc: Optional[dict],
    receipt_bound: bool,
) -> Optional[str]:
    """Verify a mismatched ROM-derived include kept its generated_contract.py contract.

    Returns None when the contract is unchanged, or a diagnostic reason string
    for `derived_contract_mismatch`.
    """
    if receipt_bound:
        gc_status = _receipt_generated_contract_status(receipt_doc)
        if gc_status is not None and gc_status != "passed":
            return f"receipt generated_contract check status={gc_status!r} != 'passed'"

    try:
        tracked_text = tracked_path.read_text(encoding="utf-8")
    except OSError as exc:
        return f"unable to read tracked derived include: {exc}"

    # 1. Direct contract_diff when the unrestored regenerated file is still on disk.
    regen_text = (
        _find_preserved_regenerated_text(
            rel_path,
            receipt_doc,
            expected_crc=sym_entry.crc32 if sym_entry is not None else None,
        )
        if receipt_bound
        else None
    )
    if regen_text is not None:
        diff = generated_contract.contract_diff(tracked_text, regen_text)
        if diff:
            preview = "; ".join(line for line in diff[2:8] if line)
            return f"generated_contract.py diff: {preview or 'contract changed'}"
        return None

    # 2. Verify contract against WLA .sym [labels] and [addr-to-line mapping].
    if sym_entry is None or sym_contract is None:
        if receipt_bound and _receipt_generated_contract_status(receipt_doc) == "passed":
            return None
        return "no .sym entry or regenerated copy available to verify derived contract"

    elems = generated_contract.extract_contract_elements(tracked_text)
    streams, exact_pcs = _extract_file_streams(sym_contract.mappings, sym_entry.file_id)

    if not streams and (elems.non_room_labels or elems.org_directives):
        return (
            f"tracked contract declares {len(elems.non_room_labels)} non-room label(s) "
            f"and {len(elems.org_directives)} org directive(s), but .sym emitted no bytes"
        )

    # 2a. Check org directives and stream addresses.
    expected_orgs: list[tuple[int, int]] = []
    for org_arg in elems.org_directives:
        m_org = SNES_NUMERIC_ORG_RE.match(org_arg)
        if not m_org:
            return (
                f"non-numeric org directive {org_arg!r} cannot be verified "
                "without regenerated file"
            )
        snes = int(m_org.group(1), 16)
        expected_orgs.append(((snes >> 16) & 0xFF, snes & 0xFFFF))

    if not expected_orgs:
        if len(streams) > 1:
            starts = ", ".join(
                f"${s.start_bank:02X}:{s.start_addr:04X}" for s in streams
            )
            return (
                f"tracked contract has 0 org directives, but .sym has "
                f"{len(streams)} streams ({starts})"
            )
        if len(streams) == 1:
            st = streams[0]
            if st.prev_other_pc is not None and not (
                st.prev_other_pc <= st.start_pc <= st.prev_other_pc + 256
            ):
                return (
                    f"tracked contract has 0 org directives, but .sym jumped to "
                    f"${st.start_bank:02X}:{st.start_addr:04X} from caller PC "
                    f"0x{st.prev_other_pc:06X}"
                )
    else:
        actual_starts = [(s.start_bank, s.start_addr) for s in streams]
        if actual_starts != expected_orgs:
            exp_s = ", ".join(f"${b:02X}:{a:04X}" for b, a in expected_orgs)
            act_s = (
                ", ".join(f"${b:02X}:{a:04X}" for b, a in actual_starts) or "<none>"
            )
            return f"org directive mismatch: tracked=[{exp_s}] != .sym=[{act_s}]"

    # 2b. Check pushpc/pullpc continuity when org switches banks.
    if expected_orgs and streams:
        first_st = streams[0]
        last_st = streams[-1]
        if (
            first_st.prev_other_bank is not None
            and first_st.prev_other_pc is not None
            and last_st.next_other_pc is not None
            and first_st.prev_other_bank != last_st.last_bank
        ):
            if elems.pushpc_count > 0 and elems.pushpc_count == elems.pullpc_count:
                if last_st.last_pc <= last_st.next_other_pc <= last_st.last_pc + 256:
                    return (
                        f"tracked contract balances pushpc/pullpc, but caller stayed "
                        f"in bank ${last_st.last_bank:02X} after "
                        f"${last_st.last_bank:02X}:{last_st.last_addr:04X}"
                    )
            elif elems.pushpc_count == 0 and elems.pullpc_count == 0:
                if (
                    first_st.prev_other_pc
                    <= last_st.next_other_pc
                    <= first_st.prev_other_pc + 256
                ):
                    return (
                        f"tracked contract has no pushpc/pullpc, but caller resumed "
                        f"at bank ${first_st.prev_other_bank:02X} after org"
                    )

    # 2c. Check non-room labels (forward: every tracked label exists in fid's span).
    stream_bounds: list[tuple[int, int]] = []
    for st in streams:
        if (
            st.next_other_pc is not None
            and st.next_other_bank == st.last_bank
            and st.last_pc <= st.next_other_pc <= st.last_pc + 256
        ):
            hi = st.next_other_pc
        else:
            hi = st.last_pc + 256
        stream_bounds.append((st.start_pc, hi))

    observed_prefixes: set[str] = set()
    for lbl in elems.non_room_labels:
        matched_names: list[str] = []
        for lb_bank, lb_addr, lb_name in sym_contract.labels:
            if lb_addr < 0x8000 or not _label_matches(lb_name, lbl):
                continue
            lb_pc = snes_to_lorom_pc(lb_bank, lb_addr)
            if any(lo <= lb_pc <= hi for lo, hi in stream_bounds):
                matched_names.append(lb_name)
        if not matched_names:
            return f"tracked non-room label {lbl!r} missing from .sym emitted span"
        if not elems.namespaces:
            observed_prefixes.add(
                min((_label_prefix(n, lbl) for n in matched_names), key=len)
            )

    # 2d. Check non-room labels (reverse: no unexpected non-room label inside fid's PCs).
    for pc in sorted(exact_pcs):
        non_room_at_pc = [
            name
            for name in sym_contract.rom_labels_by_pc.get(pc, ())
            if _is_non_room_top_label(name)
        ]
        if not non_room_at_pc:
            continue
        if not any(
            _label_matches(name, expected)
            for name in non_room_at_pc
            for expected in elems.non_room_labels
        ):
            snes = pc_to_snes(pc)
            return (
                f"unexpected non-room label(s) {', '.join(non_room_at_pc)} at "
                f"${snes:06X} not declared in tracked contract"
            )

    # 2e. Check non-'!' label defines (e.g. D4HubContactsBound = 1).
    for def_name, def_val in elems.label_defines:
        matches = [
            (lb_bank, lb_addr, lb_name)
            for lb_bank, lb_addr, lb_name in sym_contract.labels
            if _label_matches(lb_name, def_name)
        ]
        if not matches:
            return f"tracked define {def_name!r} missing from .sym [labels]"
        if def_val is not None:
            want = def_val & 0xFFFFFF
            val_matches = [
                lb_name
                for lb_bank, lb_addr, lb_name in matches
                if ((lb_bank << 16) | lb_addr) == want
            ]
            if not val_matches:
                got = ", ".join(
                    f"0x{(b << 16) | a:X}" for b, a, _ in matches[:4]
                )
                return f"tracked define {def_name}={def_val} != .sym value ({got})"
            if not elems.namespaces:
                observed_prefixes.add(
                    min((_label_prefix(n, def_name) for n in val_matches), key=len)
                )
        elif not elems.namespaces:
            observed_prefixes.add(
                min((_label_prefix(n, def_name) for _, _, n in matches), key=len)
            )

    if not elems.namespaces and len(observed_prefixes) > 1:
        return (
            f"inconsistent label namespace prefixes in .sym for tracked contract: "
            f"{sorted(observed_prefixes)}"
        )

    # 2f. Check incsrc directives declared in tracked file appear in .sym [source files].
    for inc_rel in elems.incsrc_targets:
        if inc_rel and inc_rel not in sym_rel_paths:
            return f"tracked incsrc {inc_rel!r} missing from .sym [source files]"

    return None


def _verify_rom_bound_snapshot(
    tracked_path: Path,
    *,
    sym_entry: Optional[SymSourceEntry],
    sym_contract: Optional[_SymContractData],
    bound_text: Optional[str],
    rom_bytes: Optional[bytes],
) -> tuple[Optional[str], str]:
    """Verify a ROM-bound snapshot differs from the build only in Bank $09 addresses.

    Returns (error, evidence). error is None when the rosters are unchanged.
    With the build's bound copy, compare text with the addresses masked.
    Otherwise every tracked db row must be emitted at its .sym line with the
    same byte count and list layout (only each list's start may move), and a
    verified ROM must hold the tracked roster bytes at those addresses.
    """
    try:
        tracked_text = tracked_path.read_text(encoding="utf-8")
    except OSError as exc:
        return f"unable to read tracked snapshot: {exc}", ""
    if bound_text is not None:
        diff = generated_contract.rom_bound_diff(tracked_text, bound_text)
        if diff:
            preview = "; ".join(line for line in diff[2:8] if line)
            return f"roster or layout changed vs bound snapshot: {preview}", ""
        return None, "bound snapshot text matches with addresses masked"
    if sym_entry is None or sym_contract is None:
        return "no .sym entry or bound snapshot available to verify rosters", ""

    # (org line, bank, org addr, pointer-table SNES addr or None, rows)
    blocks: list[tuple[int, int, int, Optional[int], list[tuple[int, bytes]]]] = []
    pending_ptr: Optional[int] = None
    for line_no, raw in enumerate(tracked_text.splitlines(), start=1):
        code = raw.split(";", 1)[0].strip()
        if not code:
            continue
        m_ptr = _ROM_BOUND_PTR_ASSERT_RE.match(code)
        if m_ptr:
            pending_ptr = int(m_ptr.group(1), 16)
            continue
        parts = code.split(None, 1)
        m_org = (
            SNES_NUMERIC_ORG_RE.match(parts[1].strip())
            if len(parts) == 2 and parts[0].lower() == "org"
            else None
        )
        if parts and parts[0].lower() == "org" and m_org is None:
            return f"line {line_no}: non-numeric org {code!r}", ""
        if m_org:
            org_snes = int(m_org.group(1), 16)
            blocks.append(
                (line_no, (org_snes >> 16) & 0xFF, org_snes & 0xFFFF, pending_ptr, [])
            )
            pending_ptr = None
            continue
        if code.lower().startswith("db "):
            if not blocks:
                return f"line {line_no}: db row before any org", ""
            values = [_parse_int_literal(tok) for tok in code[3:].split(",")]
            if any(v is None or not 0 <= v <= 0xFF for v in values):
                return f"line {line_no}: non-literal db row {code!r}", ""
            blocks[-1][4].append((line_no, bytes(values)))
    rows = {line_no for *_, block_rows in blocks for line_no, _ in block_rows}
    emitted = {
        ln: (bank, addr)
        for bank, addr, fid, ln in sym_contract.mappings
        if fid == sym_entry.file_id
    }
    if not rows or set(emitted) != rows:
        missing = sorted(rows - set(emitted))[:4]
        extra = sorted(set(emitted) - rows)[:4]
        return (
            f"layout changed: tracked db lines not emitted {missing}, "
            f".sym lines that are not tracked db rows {extra}",
            "",
        )
    for org_line, org_bank, org_addr, ptr_snes, block_rows in blocks:
        if not block_rows:
            continue
        bank, start = emitted[block_rows[0][0]]
        if bank != org_bank:
            return (
                f"line {org_line}: list moved from bank ${org_bank:02X} to ${bank:02X}",
                "",
            )
        # Only Bank $09 list starts follow the ROM; any other org is source.
        if bank != ROM_BOUND_LIST_BANK and start != org_addr:
            return (
                f"line {org_line}: org ${org_bank:02X}:{org_addr:04X} != .sym "
                f"${bank:02X}:{start:04X} (only Bank $09 lists may move)",
                "",
            )
        if rom_bytes is not None and ptr_snes is not None:
            ptr_pc = snes_to_lorom_pc(ptr_snes >> 16, ptr_snes & 0xFFFF)
            ptr_val = int.from_bytes(rom_bytes[ptr_pc:ptr_pc + 2], "little")
            if ptr_val != start:
                return (
                    f"line {org_line}: ROM pointer ${ptr_snes:06X} -> ${ptr_val:04X} != "
                    f"list start ${bank:02X}:{start:04X} (map binding changed)",
                    "",
                )
        offset = 0
        for line_no, data in block_rows:
            if emitted[line_no] != (bank, start + offset):
                b, a = emitted[line_no]
                return (
                    f"line {line_no}: .sym ${b:02X}:{a:04X} != "
                    f"${bank:02X}:{start + offset:04X} (list length changed)",
                    "",
                )
            if rom_bytes is not None:
                pc = snes_to_lorom_pc(bank, start + offset)
                actual = rom_bytes[pc:pc + len(data)]
                if actual != data:
                    return (
                        f"line {line_no}: ROM ${bank:02X}:{start + offset:04X} holds "
                        f"{actual.hex()} != tracked {data.hex()} (roster changed)",
                        "",
                    )
            offset += len(data)
    if rom_bytes is not None:
        return None, "rows, list lengths and ROM roster bytes match"
    return None, "rows and list lengths match .sym (roster bytes unverified without --rom)"


def _matches_restorable_initial(
    rel_path: str,
    target: Path,
    initial_files: dict,
) -> bool:
    if rel_path not in RESTORABLE_FLAGS:
        return False
    init_entry = initial_files.get(rel_path)
    if not isinstance(init_entry, dict):
        return False
    if not target.is_file():
        return init_entry.get("status") == "unavailable"
    actual_sha, actual_size = _sha256_file(target)
    exp_size = init_entry.get("size")
    return actual_sha == init_entry.get("sha256") and (
        exp_size is None or actual_size == exp_size
    )


def verify_sym_source_match(
    sym_path: Path,
    root: Path,
    *,
    rom_path: Optional[Path] = None,
    receipt_path: Optional[Path] = None,
) -> SourceMatchResult:
    """Verify .sym [source files] CRCs, optional --rom, and build receipt match root."""
    resolved_root = root.resolve()
    resolved_sym = sym_path.resolve()
    meta = parse_wla_sym_metadata(resolved_sym, root=resolved_root)

    mismatches: list[SourceMismatch] = []
    mismatched_derived: set[str] = set()
    derived_notes: list[str] = []
    noted_derived: set[str] = set()
    verified_derived: set[str] = set()
    refused_derived: set[str] = set()
    sym_contract_cache: Optional[_SymContractData] = None

    def _add_derived_note(rel: str, msg: str) -> None:
        if rel not in noted_derived:
            noted_derived.add(rel)
            derived_notes.append(msg)

    def _get_sym_contract() -> _SymContractData:
        nonlocal sym_contract_cache
        if sym_contract_cache is None:
            sym_contract_cache = _parse_sym_contract_data(resolved_sym)
        return sym_contract_cache

    resolved_rom: Optional[Path] = None
    rom_sha: Optional[str] = None
    rom_crc_verified = False
    if rom_path is not None:
        resolved_rom = rom_path.resolve()
        if not resolved_rom.is_file():
            mismatches.append(
                SourceMismatch("missing_rom", str(rom_path), "ROM file not found")
            )
        else:
            rom_sha, _ = _sha256_file(resolved_rom)
            if meta.rom_crc32 is not None:
                actual_rom_crc = _crc32_file(resolved_rom)
                rom_crc_verified = actual_rom_crc == meta.rom_crc32
                if actual_rom_crc != meta.rom_crc32:
                    mismatches.append(
                        SourceMismatch(
                            "rom_crc_mismatch",
                            str(resolved_rom),
                            f".sym [rom checksum]={meta.rom_crc32:08x} != ROM crc32={actual_rom_crc:08x}",
                        )
                    )

    active_receipt: Optional[Path] = None
    receipt_doc: Optional[dict] = None
    explicit_receipt = receipt_path is not None
    if explicit_receipt:
        active_receipt = receipt_path.resolve()
        if not active_receipt.is_file():
            mismatches.append(
                SourceMismatch(
                    "missing_receipt",
                    str(receipt_path),
                    "build receipt file not found",
                )
            )
        else:
            receipt_doc = _load_receipt_json(active_receipt)
            if receipt_doc is None:
                mismatches.append(
                    SourceMismatch(
                        "invalid_receipt",
                        str(active_receipt),
                        "build receipt is not a valid JSON object",
                    )
                )
    else:
        active_receipt, receipt_doc = _discover_sibling_receipt(
            resolved_sym, resolved_rom, rom_sha=rom_sha
        )

    receipt_root: Optional[str] = None
    receipt_git_commit: Optional[str] = None
    receipt_sym_bound = False
    receipt_rom_verified = False
    initial_files: dict = {}
    snap_files: Optional[dict] = None

    if receipt_doc is not None and active_receipt is not None:
        if isinstance(receipt_doc.get("root"), str):
            receipt_root = receipt_doc["root"]
        git_info = receipt_doc.get("git")
        if isinstance(git_info, dict) and isinstance(git_info.get("commit"), str):
            receipt_git_commit = git_info["commit"]

        artifacts = receipt_doc.get("artifacts")
        if not isinstance(artifacts, dict):
            artifacts = {}
        sym_art = artifacts.get("symbols") if isinstance(artifacts.get("symbols"), dict) else None
        rom_art = artifacts.get("output_rom") if isinstance(artifacts.get("output_rom"), dict) else None
        rec_sym_sha = sym_art.get("sha256") if sym_art is not None else None
        rec_rom_sha = rom_art.get("sha256") if rom_art is not None else None

        if rec_sym_sha is not None:
            sym_sha, _ = _sha256_file(resolved_sym)
            if sym_sha != rec_sym_sha:
                mismatches.append(
                    SourceMismatch(
                        "receipt_sym_mismatch",
                        str(active_receipt),
                        f"receipt artifacts.symbols.sha256={str(rec_sym_sha)[:12]} != .sym sha256={sym_sha[:12]}",
                    )
                )
            else:
                receipt_sym_bound = True
        elif explicit_receipt and not (rom_sha is not None and rec_rom_sha is not None):
            mismatches.append(
                SourceMismatch(
                    "receipt_missing_artifact",
                    str(active_receipt),
                    "build receipt has no artifacts.symbols.sha256 to bind to .sym",
                )
            )

        if rom_sha is not None:
            if rec_rom_sha is None:
                mismatches.append(
                    SourceMismatch(
                        "receipt_missing_rom_artifact",
                        str(active_receipt),
                        "build receipt has no artifacts.output_rom.sha256 to verify --rom",
                    )
                )
            elif rom_sha != rec_rom_sha:
                mismatches.append(
                    SourceMismatch(
                        "receipt_rom_mismatch",
                        str(active_receipt),
                        f"receipt artifacts.output_rom.sha256={str(rec_rom_sha)[:12]} != ROM sha256={rom_sha[:12]}",
                    )
                )
            else:
                receipt_rom_verified = True

        snapshots = receipt_doc.get("snapshots")
        pre_asm = snapshots.get("pre_assembly") if isinstance(snapshots, dict) else None
        raw_snap = pre_asm.get("files") if isinstance(pre_asm, dict) else None
        if isinstance(raw_snap, dict):
            snap_files = raw_snap
        elif explicit_receipt:
            mismatches.append(
                SourceMismatch(
                    "receipt_missing_snapshot",
                    str(active_receipt),
                    "build receipt missing snapshots.pre_assembly.files",
                )
            )

        initial_profile = receipt_doc.get("initial_profile")
        if isinstance(initial_profile, dict) and isinstance(
            initial_profile.get("files"), dict
        ):
            initial_files = initial_profile["files"]

    if rom_sha is not None and meta.rom_crc32 is None and not receipt_rom_verified:
        mismatches.append(
            SourceMismatch(
                "missing_sym_rom_checksum",
                str(resolved_sym),
                ".sym has no [rom checksum] and no matching receipt to verify --rom",
            )
        )

    sym_rel_paths: set[str] = {
        e.rel_path for e in meta.source_entries if not e.outside_root
    }
    sym_entries_by_rel: dict[str, SymSourceEntry] = {
        e.rel_path: e for e in meta.source_entries if not e.outside_root
    }

    rom_bytes_cache: list[Optional[bytes]] = []

    def _verified_rom_bytes() -> Optional[bytes]:
        if not rom_bytes_cache:
            ok = resolved_rom is not None and (rom_crc_verified or receipt_rom_verified)
            rom_bytes_cache.append(resolved_rom.read_bytes() if ok else None)
        return rom_bytes_cache[0]

    def _bound_snapshot_text(
        rel_path: str, sym_entry: Optional[SymSourceEntry]
    ) -> Optional[str]:
        """The build's own bound copy, when the receipt still binds it."""
        if receipt_root is None or not (receipt_sym_bound or receipt_rom_verified):
            return None
        build_root = Path(receipt_root).resolve()
        candidate = (build_root / rel_path).resolve()
        if build_root == resolved_root or not candidate.is_relative_to(build_root):
            return None
        if not candidate.is_file():
            return None
        expected = snap_files.get(rel_path) if snap_files is not None else None
        if isinstance(expected, dict) and isinstance(expected.get("sha256"), str):
            if _sha256_file(candidate)[0] != expected["sha256"]:
                return None
        elif sym_entry is None or sym_entry.crc32 != _crc32_file(candidate):
            return None
        try:
            return candidate.read_text(encoding="utf-8")
        except OSError:
            return None

    def _handle_derived_missing(rel_path: str) -> bool:
        # A ROM-bound snapshot is tracked source; a missing copy is a real mismatch.
        if generated_contract.is_rom_bound_snapshot(rel_path):
            return False
        if not generated_contract.is_build_derived_path(rel_path):
            return False
        mismatched_derived.add(rel_path)
        _add_derived_note(
            rel_path,
            f"build-derived file missing under {resolved_root}: {rel_path} "
            "(accepted; slices skipped)",
        )
        return True

    def _handle_derived_mismatch(
        rel_path: str,
        target: Path,
        *,
        sym_entry: Optional[SymSourceEntry],
        receipt_bound: bool,
    ) -> bool:
        if generated_contract.is_build_output_path(rel_path):
            mismatched_derived.add(rel_path)
            _add_derived_note(
                rel_path,
                f"build-output file differs from .sym/receipt under {resolved_root}: "
                f"{rel_path} (accepted; slices skipped)",
            )
            return True
        if rel_path in verified_derived or rel_path in refused_derived:
            return generated_contract.is_build_derived_path(rel_path)
        if generated_contract.is_rom_bound_snapshot(rel_path):
            err, evidence = _verify_rom_bound_snapshot(
                target,
                sym_entry=sym_entry,
                sym_contract=_get_sym_contract() if sym_entry is not None else None,
                bound_text=_bound_snapshot_text(rel_path, sym_entry),
                rom_bytes=_verified_rom_bytes(),
            )
            if err is not None:
                refused_derived.add(rel_path)
                mismatches.append(
                    SourceMismatch("derived_contract_mismatch", rel_path, err)
                )
            else:
                verified_derived.add(rel_path)
                mismatched_derived.add(rel_path)
                _add_derived_note(
                    rel_path,
                    f"ROM-bound snapshot differs from .sym/receipt (Bank $09 list "
                    f"addresses follow the ROM): {rel_path} ({evidence}; accepted)",
                )
            return True
        if not generated_contract.is_rom_derived_include(rel_path):
            return False
        err = _verify_derived_include_contract(
            rel_path,
            target,
            sym_entry=sym_entry,
            sym_contract=_get_sym_contract() if sym_entry is not None else None,
            sym_rel_paths=sym_rel_paths,
            receipt_doc=receipt_doc,
            receipt_bound=receipt_bound,
        )
        if err is not None:
            refused_derived.add(rel_path)
            mismatches.append(
                SourceMismatch("derived_contract_mismatch", rel_path, err)
            )
        else:
            verified_derived.add(rel_path)
            mismatched_derived.add(rel_path)
            _add_derived_note(
                rel_path,
                f"ROM-derived include data differs from .sym/receipt with unchanged "
                f"contract: {rel_path} (accepted; slices skipped)",
            )
        return True

    for entry in meta.source_entries:
        if entry.outside_root:
            mismatches.append(
                SourceMismatch(
                    "outside_root",
                    entry.raw_path,
                    f"source path escapes --root {resolved_root}",
                )
            )
            continue
        target = resolved_root / entry.rel_path
        if not target.is_file():
            if receipt_sym_bound and _matches_restorable_initial(
                entry.rel_path, target, initial_files
            ):
                continue
            if _handle_derived_missing(entry.rel_path):
                continue
            mismatches.append(
                SourceMismatch(
                    "missing_source",
                    entry.rel_path,
                    f"recorded in .sym (crc32={entry.crc32_hex}) but missing under {resolved_root}",
                )
            )
            continue
        if entry.crc32 is None:
            mismatches.append(
                SourceMismatch(
                    "invalid_sym_crc",
                    entry.rel_path,
                    f"non-hex CRC32 {entry.crc32_hex!r} in .sym [source files]",
                )
            )
            continue
        actual_crc = _crc32_file(target)
        if actual_crc != entry.crc32:
            if receipt_sym_bound and _matches_restorable_initial(
                entry.rel_path, target, initial_files
            ):
                continue
            if _handle_derived_mismatch(
                entry.rel_path,
                target,
                sym_entry=entry,
                receipt_bound=receipt_sym_bound,
            ):
                continue
            mismatches.append(
                SourceMismatch(
                    "sym_crc_mismatch",
                    entry.rel_path,
                    f".sym crc32={entry.crc32:08x} != tree crc32={actual_crc:08x}",
                )
            )

    if snap_files is not None:
        allow_restorable = receipt_sym_bound or receipt_rom_verified
        for rel_path, expected in sorted(snap_files.items()):
            if not isinstance(rel_path, str) or not isinstance(expected, dict):
                continue
            if not _is_assembly_receipt_file(rel_path, sym_rel_paths):
                continue
            exp_sha = expected.get("sha256")
            exp_size = expected.get("size")
            if not isinstance(exp_sha, str):
                continue
            norm_rel, outside = _resolve_sym_path(rel_path, resolved_root)
            if outside:
                mismatches.append(
                    SourceMismatch(
                        "receipt_outside_root",
                        rel_path,
                        f"receipt snapshot path escapes --root {resolved_root}",
                    )
                )
                continue
            target = resolved_root / norm_rel
            if not target.is_file():
                if allow_restorable and _matches_restorable_initial(
                    norm_rel, target, initial_files
                ):
                    continue
                if _handle_derived_missing(norm_rel):
                    continue
                mismatches.append(
                    SourceMismatch(
                        "receipt_missing_source",
                        norm_rel,
                        f"present in receipt pre_assembly snapshot but missing under {resolved_root}",
                    )
                )
                continue
            try:
                st_size = target.stat().st_size
            except OSError:
                st_size = -1
            if exp_size is not None and st_size != exp_size:
                if allow_restorable and _matches_restorable_initial(
                    norm_rel, target, initial_files
                ):
                    continue
                if _handle_derived_mismatch(
                    norm_rel,
                    target,
                    sym_entry=sym_entries_by_rel.get(norm_rel),
                    receipt_bound=allow_restorable,
                ):
                    continue
                mismatches.append(
                    SourceMismatch(
                        "receipt_source_mismatch",
                        norm_rel,
                        f"receipt pre_assembly size={exp_size} != tree size={st_size}",
                    )
                )
                continue
            actual_sha, actual_size = _sha256_file(target)
            if actual_sha == exp_sha and (exp_size is None or actual_size == exp_size):
                continue
            if allow_restorable and _matches_restorable_initial(
                norm_rel, target, initial_files
            ):
                continue
            if _handle_derived_mismatch(
                norm_rel,
                target,
                sym_entry=sym_entries_by_rel.get(norm_rel),
                receipt_bound=allow_restorable,
            ):
                continue
            mismatches.append(
                SourceMismatch(
                    "receipt_source_mismatch",
                    norm_rel,
                    f"receipt pre_assembly sha256={exp_sha[:12]} != tree sha256={actual_sha[:12]}",
                )
            )

    if mismatches:
        raise SourceMismatchError(
            mismatches,
            sym_path=resolved_sym,
            root=resolved_root,
            receipt_path=active_receipt,
            rom_path=resolved_rom,
            receipt_root=receipt_root,
            receipt_git_commit=receipt_git_commit,
        )
    return SourceMatchResult(
        mismatched_derived_files=frozenset(mismatched_derived),
        notes=tuple(derived_notes),
    )


def parse_wla_symbols(
    sym_path: Path,
    root: Optional[Path] = None,
) -> tuple[dict[str, str], list[tuple[int, int, str, int]]]:
    """Parse [source files] and [addr-to-line mapping] from WLA .sym."""
    text = sym_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    try:
        sf_idx = text.index("[source files]") + 1
    except ValueError as exc:
        raise ValueError(f"Missing [source files] section in {sym_path}") from exc
    source_files: dict[str, str] = {}
    for line in text[sf_idx:]:
        s = line.strip()
        if s.startswith("["):
            break
        if not s:
            continue
        parts = s.split(None, 2)
        if len(parts) == 3:
            fn = _normalize_sym_path(parts[2], root) if root else parts[2].replace("\\", "/")
            source_files[parts[0]] = fn

    try:
        am_idx = text.index("[addr-to-line mapping]") + 1
    except ValueError as exc:
        raise ValueError(f"Missing [addr-to-line mapping] section in {sym_path}") from exc

    mappings: list[tuple[int, int, str, int]] = []
    for line in text[am_idx:]:
        s = line.strip()
        if not s:
            continue
        if s.startswith("["):
            break
        parts = s.split()
        if len(parts) != 2 or ":" not in parts[0] or ":" not in parts[1]:
            continue
        b_s, o_s = parts[0].split(":", 1)
        fid, lno_hex = parts[1].split(":", 1)
        bank = int(b_s, 16)
        addr = int(o_s, 16)
        if addr < 0x8000:
            continue
        fn = source_files.get(fid, fid)
        ln = int(lno_hex, 16)
        mappings.append((bank, addr, fn, ln))
    return source_files, mappings


def extract_slices(
    sym_path: Path,
    root: Path,
    min_bank: int = 0x20,
    *,
    skip_derived_files: Optional[set[str]] = None,
) -> list[EmissionSlice]:
    _, mappings = parse_wla_symbols(sym_path, root=root)
    inspector = _SourceInspector(root)
    skip_files = frozenset(skip_derived_files) if skip_derived_files else frozenset()

    slices: list[EmissionSlice] = []
    stack: list[dict] = []
    cur: Optional[dict] = None

    def finish(sl: dict) -> None:
        end_sz, _ = inspector.last_substatement_span(sl["last_file"], sl["last_line"])
        end_pc = sl["last_pc"] + max(1, end_sz)
        sym_lbl = inspector.preceding_symbolic_org(sl["start_file"], sl["start_line"])
        slices.append(
            EmissionSlice(
                start_pc=sl["start_pc"],
                end_pc=end_pc,
                start_bank=sl["start_bank"],
                start_file=sl["start_file"],
                start_line=sl["start_line"],
                last_file=sl["last_file"],
                last_line=sl["last_line"],
                entry_count=sl["count"],
                symbolic_org_label=sym_lbl,
            )
        )

    def matches_suspended(st: dict, pc: int, fn: str, ln: int) -> bool:
        st_sz, _ = inspector.last_substatement_span(st["last_file"], st["last_line"])
        return st["last_pc"] <= pc <= st["last_pc"] + max(st_sz, 32) and (
            inspector.active_org_before(st["last_file"], st["last_line"], fn, ln) is None
        )

    for bank, addr, fn, ln in mappings:
        if fn in skip_files:
            if cur is not None:
                stack.append(cur)
                cur = None
            continue

        lorom_bank = bank & 0x7F
        if lorom_bank < min_bank:
            if cur is not None:
                stack.append(cur)
                cur = None
            continue

        pc = snes_to_lorom_pc(bank, addr)
        if cur is None and stack and matches_suspended(stack[-1], pc, fn, ln):
            cur = stack.pop()
            cur["last_pc"] = pc
            cur["last_file"] = fn
            cur["last_line"] = ln
            cur["count"] += 1
            continue

        if cur is None:
            cur = {
                "start_pc": pc,
                "last_pc": pc,
                "start_bank": bank,
                "start_file": fn,
                "start_line": ln,
                "last_file": fn,
                "last_line": ln,
                "count": 1,
            }
            continue

        prev_sz, prev_bulk = inspector.last_substatement_span(
            cur["last_file"], cur["last_line"]
        )
        jump = pc - cur["last_pc"]
        org_expr = inspector.active_org_before(cur["last_file"], cur["last_line"], fn, ln)
        split = (
            pc < cur["last_pc"]
            or (prev_bulk and (jump < prev_sz or jump > prev_sz + 16))
            or (not prev_bulk and jump > 256)
            or (
                org_expr is not None
                and (cur["last_file"] != fn or cur["last_line"] != ln)
            )
        )
        if split:
            matched_idx: Optional[int] = None
            if org_expr is None:
                for si in range(len(stack) - 1, -1, -1):
                    if matches_suspended(stack[si], pc, fn, ln):
                        matched_idx = si
                        break
            finish(cur)
            if matched_idx is not None:
                while len(stack) - 1 > matched_idx:
                    finish(stack.pop())
                cur = stack.pop()
                cur["last_pc"] = pc
                cur["last_file"] = fn
                cur["last_line"] = ln
                cur["count"] += 1
            else:
                cur = {
                    "start_pc": pc,
                    "last_pc": pc,
                    "start_bank": bank,
                    "start_file": fn,
                    "start_line": ln,
                    "last_file": fn,
                    "last_line": ln,
                    "count": 1,
                }
        else:
            cur["last_pc"] = pc
            cur["last_file"] = fn
            cur["last_line"] = ln
            cur["count"] += 1

    if cur is not None:
        finish(cur)
    while stack:
        finish(stack.pop())
    return slices


def _in_allowed_base_container(
    base_slice: EmissionSlice, patch_slice: EmissionSlice
) -> bool:
    for rel_path, base_start, base_end, patch_start, patch_end in ALLOWED_BASE_CONTAINERS:
        if base_slice.start_file != rel_path:
            continue
        b_start = snes_to_lorom_pc(base_start >> 16, base_start & 0xFFFF)
        b_end = snes_to_lorom_pc(base_end >> 16, base_end & 0xFFFF)
        p_start = snes_to_lorom_pc(patch_start >> 16, patch_start & 0xFFFF)
        p_end = snes_to_lorom_pc(patch_end >> 16, patch_end & 0xFFFF)
        if (
            base_slice.start_pc >= b_start
            and base_slice.end_pc <= b_end + 1
            and patch_slice.start_pc >= p_start
            and patch_slice.end_pc <= p_end + 1
        ):
            return True
    return False


def _is_expected_overlay(a: EmissionSlice, b: EmissionSlice) -> bool:
    # 1. Explicit symbolic label hook (`org <Label>`, <= 8 B patch)
    if b.symbolic_org_label is not None and b.size <= 8:
        return True
    if a.symbolic_org_label is not None and a.size <= 8:
        return True

    # 2. Intentional vanilla-table container slot patch (never patch-on-patch!)
    if _in_allowed_base_container(a, b) or _in_allowed_base_container(b, a):
        return True

    return False


def _is_pending_debt_violation(v: OverlapViolation) -> bool:
    bank = (pc_to_snes(v.overlap_start_pc) >> 16) & 0x7F
    for debt_bank, file_a, file_b, max_bytes in PENDING_LIVE_OVERLAP_DEBT:
        if (
            bank == debt_bank
            and v.slice_a.start_file == file_a
            and v.slice_b.start_file == file_b
            and v.overlap_bytes <= max_bytes
        ):
            return True
    return False


def partition_pending_debt(
    violations: list[OverlapViolation],
) -> tuple[list[OverlapViolation], list[OverlapViolation]]:
    """Split raw violations into (blocking_violations, pending_debt_warnings)."""
    blocking: list[OverlapViolation] = []
    warnings: list[OverlapViolation] = []
    for v in violations:
        if _is_pending_debt_violation(v):
            warnings.append(v)
        else:
            blocking.append(v)
    return blocking, warnings


def check_org_overlaps(
    sym_path: Path,
    root: Path,
    min_bank: int = 0x20,
    *,
    strict_debt: bool = False,
    rom_path: Optional[Path] = None,
    receipt_path: Optional[Path] = None,
    verify_sources: bool = True,
    notes_out: Optional[list[str]] = None,
) -> tuple[list[EmissionSlice], list[OverlapViolation]]:
    skip_derived: Optional[set[str]] = None
    if verify_sources:
        match_res = verify_sym_source_match(
            sym_path,
            root=root,
            rom_path=rom_path,
            receipt_path=receipt_path,
        )
        if match_res.mismatched_derived_files:
            skip_derived = set(match_res.mismatched_derived_files)
        if notes_out is not None and match_res.notes:
            notes_out.extend(match_res.notes)
    slices = extract_slices(
        sym_path, root=root, min_bank=min_bank, skip_derived_files=skip_derived
    )
    ordered = sorted(slices, key=lambda s: (s.start_pc, s.end_pc))
    violations: list[OverlapViolation] = []
    for i, a in enumerate(ordered):
        for j in range(i + 1, len(ordered)):
            b = ordered[j]
            if b.start_pc >= a.end_pc:
                break
            if _is_expected_overlay(a, b):
                continue
            ov_start = b.start_pc
            ov_end = min(a.end_pc, b.end_pc)
            violations.append(OverlapViolation(ov_start, ov_end, a, b))
    if strict_debt:
        return slices, violations
    blocking, _ = partition_pending_debt(violations)
    return slices, blocking


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Verify no overlapping org byte spans in expanded Banks $20+."
    )
    ap.add_argument(
        "--symbols",
        type=Path,
        required=True,
        help="Path to WLA .sym file produced by `asar --symbols=wla`",
    )
    ap.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[2],
        help="Repository root for resolving source lines and incbin lengths",
    )
    ap.add_argument(
        "--rom",
        type=Path,
        default=None,
        help="Optional compiled ROM .sfc to verify against .sym [rom checksum] and build receipt",
    )
    ap.add_argument(
        "--receipt",
        type=Path,
        default=None,
        help="Optional .build.json receipt to verify against .sym, --rom, and --root",
    )
    ap.add_argument(
        "--min-bank",
        type=lambda x: int(x, 0),
        default=0x20,
        help="Minimum LoROM bank index to guard (default: 0x20)",
    )
    ap.add_argument(
        "--strict-debt",
        action="store_true",
        help="Fail (rc=1) even on capped pre-existing PENDING_LIVE_OVERLAP_DEBT pairs",
    )
    args = ap.parse_args()

    root = args.root.resolve()
    sym_path = args.symbols.resolve()
    derived_notes: list[str] = []
    try:
        slices, all_violations = check_org_overlaps(
            sym_path,
            root=root,
            min_bank=args.min_bank,
            strict_debt=True,
            rom_path=args.rom,
            receipt_path=args.receipt,
            notes_out=derived_notes,
        )
    except SourceMismatchError as exc:
        print(f"[!] {exc}", file=sys.stderr)
        return EXIT_SOURCE_MISMATCH
    if args.strict_debt:
        violations, debt_warnings = all_violations, []
    else:
        violations, debt_warnings = partition_pending_debt(all_violations)
    print(
        f"[*] Checking org byte-span overlaps in Banks >= ${args.min_bank:02X} "
        f"({len(slices)} slices)..."
    )
    for note in derived_notes:
        print(f"[*] Note: {note}")
    if debt_warnings:
        print(
            f"[!] {len(debt_warnings)} pre-existing org overlap(s) capped under PENDING_LIVE_OVERLAP_DEBT (pending ASM re-home):"
        )
        for w in debt_warnings:
            print(w.format_diagnostic())
    if violations:
        print(
            f"[!] Detected {len(violations)} org byte-span overlap(s) in "
            f"Banks >= ${args.min_bank:02X}:",
            file=sys.stderr,
        )
        for v in violations[:20]:
            print(v.format_diagnostic(), file=sys.stderr)
        return 1

    print(
        f"[+] No unexpected org byte-span overlaps across {len(slices)} "
        f"Bank >= ${args.min_bank:02X} slices."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
