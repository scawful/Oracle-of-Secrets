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
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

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
    # Core/gfx_sheet_table.asm emits OOSG v1 4-world $DF-$FE window tables ($5DFC00..$5DFD7F);
    # sheet_overrides and kits patch disjoint (world, sheet) bytes inside that span.
    ("Core/gfx_sheet_table.asm", 0x5DFC00, 0x5DFD80, 0x5DFC00, 0x5DFD80),
    # Music/song_banks.asm copies vanilla OWSongChain ($1A9EF5..$1AD333);
    # Music/*.asm patches individual song/header pointers inside that span.
    ("Music/song_banks.asm", 0x20B000, 0x20E43F, 0x20B000, 0x20E43F),
)

# Pre-existing master ASM org overlaps discovered 2026-12-02 when wiring
# check_org_overlap.py into build_rom.sh. Capped at exact current byte counts
# so ANY new overlap or ANY 1-byte growth fails the build (rc=1) while printing
# loud warnings until the affected sprite/kit slices are re-homed.
# Tuple: (lorom_bank, slice_a_start_file, slice_b_start_file, max_overlap_bytes)
PENDING_LIVE_OVERLAP_DEBT: tuple[tuple[int, str, str, int], ...] = (
    (
        0x70,
        "Sprites/Bosses/king_dodongo_4bpp.asm",
        "Dungeons/Data/mc_kits/d8_aether_sandstone/wind_tribe_door_patterns.asm",
        1354,
    ),
    (
        0x73,
        "Sprites/NPCs/cats_cuccos_4bpp.asm",
        "Sprites/Bosses/king_dodongo_chamber.asm",
        1770,
    ),
    (
        0x74,
        "Sprites/NPCs/maple_event.asm",
        "Sprites/Objects/minecart_4bpp.asm",
        22,
    ),
)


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


def _normalize_sym_path(raw_path: str, root: Path) -> str:
    norm = raw_path.replace("\\", "/")
    cand = Path(norm)
    if cand.is_absolute():
        try:
            return cand.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            return norm
    return norm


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
) -> list[EmissionSlice]:
    _, mappings = parse_wla_symbols(sym_path, root=root)
    inspector = _SourceInspector(root)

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
) -> tuple[list[EmissionSlice], list[OverlapViolation]]:
    slices = extract_slices(sym_path, root=root, min_bank=min_bank)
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
    slices, all_violations = check_org_overlaps(
        sym_path, root=root, min_bank=args.min_bank, strict_debt=True
    )
    if args.strict_debt:
        violations, debt_warnings = all_violations, []
    else:
        violations, debt_warnings = partition_pending_debt(all_violations)
    print(
        f"[*] Checking org byte-span overlaps in Banks >= ${args.min_bank:02X} "
        f"({len(slices)} slices)..."
    )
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
