#!/usr/bin/env python3
"""Phase 0 report-only guard for Oracle hooks patching vanilla banks $00-$1F.

Checks every Oracle emission span in LoROM banks $00-$1F (and FastROM mirrors
$80-$9F) against vanilla ALTTP disassembly (`usdasm/bank_XX.asm`) and assembled
WLA symbols (`asar --symbols=wla`) for three high-signal hazard classes:

  H1 (orphaned branch target):
      A vanilla branch/jump (BRA/Bxx/BRL/JMP/JSR/JML/JSL, or jump-table `dw`
      targeting code) *outside* a hook span targets an address strictly *inside*
      the span (not the span start). Not a hit if every incoming source is
      itself patched by Oracle. Phase 1 refinements: with --rom and --base-rom,
      a target whose vanilla instruction bytes the hook left unchanged is not a
      hit; sources inside UNREACHABLE_* routines, or in the vanilla tail a hook
      leaves dead after its RTS/RTL/JML/JMP/BRA (up to the first live entry),
      do not count.

  H2 (self-tail jump):
      A JML/JMP/JSL emitted by the hook or its handler/fallback path lands
      strictly inside the same hook's span, past its start. Local jumps inside
      the span's own new code (`JMP ++` to its RTS) are not hits.

  H3 (runs into data):
      A hook span extends past its start into a usdasm data label (`db`/`dw`/
      `dl`/`dd` table) that vanilla code outside the span still reads (or, for a
      code hook, a table with no resolvable reader).

Phase 0 policy: report only, ALWAYS exit 0. Does not modify any ROM or ASM.
"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

# Ensure sibling import works whether run as a script or imported as a module.
_BUILD_DIR = Path(__file__).resolve().parent
if str(_BUILD_DIR) not in sys.path:
    sys.path.insert(0, str(_BUILD_DIR))

from check_org_overlap import (  # noqa: E402
    _SourceInspector,
    parse_wla_symbols,
    pc_to_snes,
    snes_to_lorom_pc,
)

# ---------------------------------------------------------------------------
# Regexes
# ---------------------------------------------------------------------------

USDASM_ADDR_RE = re.compile(r"^#_([0-9A-Fa-f]{6}):\s*(.*)$")
USDASM_GLOBAL_LABEL_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*):$")
USDASM_HASH_LABEL_RE = re.compile(r"^#([A-Za-z_][A-Za-z0-9_]*):?$")
USDASM_LOCAL_LABEL_RE = re.compile(r"^(\.[A-Za-z_][A-Za-z0-9_]*):?$")

BRANCH_OP_RE = re.compile(
    r"^(bra|brl|bcc|bcs|beq|bne|bmi|bpl|bvc|bvs|jmp|jsr|jml|jsl)(?:\.([bwl]))?\s+(.+)$",
    re.IGNORECASE,
)
DATA_DIR_RE = re.compile(r"^(db|dw|dl|dd)\b\s*(.*)$", re.IGNORECASE)
LABEL_OFFSET_RE = re.compile(
    r"^([A-Za-z_.][A-Za-z0-9_.]*)(?:\s*([+-])\s*(\$?[0-9A-Fa-f]+))?$"
)
HEX_ADDR_RE = re.compile(r"^\$([0-9A-Fa-f]{4,6})$")
# Any non-branch instruction operand that names a label (`LDA.l Table,X`,
# `CMP.w .local,X`, `LDA.w #Table_offset`). Used to find vanilla readers of
# data tables for H3.
OPERAND_INSN_RE = re.compile(r"^[A-Za-z]{3}(?:\.[bwl])?\s+(.+)$")

# Opcodes after which execution never falls through to the next byte.
UNCONDITIONAL_EXIT_OPS = frozenset({0x40, 0x4C, 0x5C, 0x60, 0x6B, 0x6C, 0x7C, 0x80, 0x82, 0xDC})
RELATIVE_BRANCH_OPS = frozenset({0x10, 0x30, 0x50, 0x70, 0x80, 0x90, 0xB0, 0xD0, 0xF0})

HOOK_TAG_RE = re.compile(r"@hook\b(.*)$", re.IGNORECASE)
HOOK_KV_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=([^\s;]+)")

JUMP_STMT_RE = re.compile(
    r"\b(jml|jmp|jsl)(?:\.([bwl]))?\s+([^:;]+)",
    re.IGNORECASE,
)
DIRECT_ORG_RE = re.compile(r"^\s*org\s+([^:;]+)", re.IGNORECASE)
PUSHPC_RE = re.compile(r"^\s*pushpc\b", re.IGNORECASE)
PULLPC_RE = re.compile(r"^\s*pullpc\b", re.IGNORECASE)
NON_EMITTING_RE = re.compile(
    r"^(?:[A-Za-z0-9_.\-+]+:|[\+\-]+$|[.][A-Za-z_]\w*$|assert\b|print\b|warnpc\b|namespace\b|"
    r"if\b|elseif\b|else\b|endif\b|!?[A-Za-z_]\w*\s*#?=|\{|\}|"
    r"fillbyte\b|padbyte\b|base\b|dpbase\b|optimize\b|math\b|warnings\b|"
    r"lorom\b|hirom\b|exlorom\b|exhirom\b|table\b|cleartable\b|check\b|"
    r"function\b|struct\b|endstruct\b|macro\b|endmacro\b|for\b|endfor\b)",
    re.IGNORECASE,
)
PADDING_DATA_LABEL_RE = re.compile(r"^(?:NULL|GARBAGE|UNREACHABLE)_[0-9A-Fa-f]+$")


def _split_asm_statements(code: str) -> list[str]:
    """Split a single ASM line on `:` separators outside quoted strings."""
    parts: list[str] = []
    cur: list[str] = []
    in_quote: Optional[str] = None
    n = len(code)
    for i, ch in enumerate(code):
        if in_quote:
            cur.append(ch)
            if ch == in_quote:
                in_quote = None
        elif ch in ('"', "'"):
            in_quote = ch
            cur.append(ch)
        elif ch == ":":
            rest = code[i + 1 :].strip()
            if rest:
                seg = "".join(cur).strip()
                if seg:
                    parts.append(seg)
                cur = []
            else:
                cur.append(ch)
        else:
            cur.append(ch)
    tail = "".join(cur).strip()
    if tail:
        parts.append(tail)
    return parts


def _active_org_before(
    inspector: _SourceInspector,
    prev_fn: str,
    prev_ln: int,
    cur_fn: str,
    cur_ln: int,
) -> Optional[str]:
    """Quote-safe variant of check_org_overlap._SourceInspector.active_org_before."""
    arr = inspector.lines(cur_fn)
    if not arr:
        return None
    hi = min(cur_ln - 1, len(arr) - 1)
    lo = prev_ln if (prev_fn == cur_fn and cur_ln > prev_ln) else 0
    lo = max(0, lo)
    depth = 0
    for idx in range(hi, lo - 1, -1):
        code = arr[idx].split(";", 1)[0].strip()
        segs = _split_asm_statements(code)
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
                if idx < hi and not NON_EMITTING_RE.match(seg):
                    return None
    return None


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BranchSource:
    src_pc: int
    src_bank: int
    op: str
    operand: str
    routine: str
    is_jump_table: bool = False

    @property
    def src_snes(self) -> int:
        return pc_to_snes(self.src_pc)

    def format_short(self) -> str:
        kind = "dw" if self.is_jump_table else self.op.upper()
        return f"${self.src_snes:06X} ({kind} {self.operand}, in {self.routine})"


@dataclass
class UsdasmIndex:
    global_labels: dict[str, int] = field(default_factory=dict)
    local_labels: dict[tuple[int, str, str], int] = field(default_factory=dict)
    pc_to_labels: dict[int, list[str]] = field(default_factory=lambda: defaultdict(list))
    pc_to_routine: dict[int, str] = field(default_factory=dict)
    routine_starts: list[tuple[int, str]] = field(default_factory=list)
    code_pcs: set[int] = field(default_factory=set)
    data_pcs: set[int] = field(default_factory=set)
    # data_labels: pc -> (label_name, is_global)
    data_labels: dict[int, tuple[str, bool]] = field(default_factory=dict)
    # incoming_branches: target_pc -> list[BranchSource]
    incoming_branches: dict[int, list[BranchSource]] = field(
        default_factory=lambda: defaultdict(list)
    )
    # data_refs: referenced pc -> list of vanilla src pcs that name it (readers,
    # pointer-table entries, immediate `#Label` loads).
    data_refs: dict[int, list[int]] = field(default_factory=lambda: defaultdict(list))
    _routine_pcs: list[int] = field(default_factory=list)
    _data_label_pcs: list[int] = field(default_factory=list)
    _branch_target_pcs: list[int] = field(default_factory=list)
    _insn_pcs: list[int] = field(default_factory=list)
    _label_pcs: list[int] = field(default_factory=list)
    _data_ref_pcs: list[int] = field(default_factory=list)

    def finalize(self) -> None:
        self.routine_starts.sort()
        self._routine_pcs = [pc for pc, _ in self.routine_starts]
        self._data_label_pcs = sorted(self.data_labels.keys())
        self._branch_target_pcs = sorted(self.incoming_branches.keys())
        self._insn_pcs = sorted(self.code_pcs | self.data_pcs)
        self._label_pcs = sorted(self.pc_to_labels.keys())
        self._data_ref_pcs = sorted(self.data_refs.keys())

    def insn_len(self, pc: int) -> int:
        """Byte length of the usdasm statement at pc (distance to the next one)."""
        i = bisect.bisect_right(self._insn_pcs, pc)
        if i < len(self._insn_pcs) and (self._insn_pcs[i] >> 15) == (pc >> 15):
            return max(1, min(4, self._insn_pcs[i] - pc))
        return 1

    def next_routine_start(self, pc: int) -> int:
        """First global label at or after pc in the same bank (else bank end)."""
        i = bisect.bisect_left(self._routine_pcs, pc)
        bank_end = ((pc >> 15) + 1) << 15
        if i < len(self._routine_pcs) and self._routine_pcs[i] < bank_end:
            return self._routine_pcs[i]
        return bank_end

    def data_label_extent(self, d_pc: int) -> int:
        """End (exclusive) of the table starting at a data label: next label or code."""
        bank_end = ((d_pc >> 15) + 1) << 15
        end = bank_end
        i = bisect.bisect_right(self._label_pcs, d_pc)
        if i < len(self._label_pcs):
            end = min(end, self._label_pcs[i])
        i = bisect.bisect_right(self._insn_pcs, d_pc)
        while i < len(self._insn_pcs) and self._insn_pcs[i] < end:
            if self._insn_pcs[i] in self.code_pcs:
                end = self._insn_pcs[i]
                break
            i += 1
        return end

    def readers_in(self, lo: int, hi: int) -> list[int]:
        a = bisect.bisect_left(self._data_ref_pcs, lo)
        b = bisect.bisect_left(self._data_ref_pcs, hi)
        out: list[int] = []
        for ref_pc in self._data_ref_pcs[a:b]:
            out.extend(self.data_refs[ref_pc])
        return sorted(set(out))

    def routine_for_pc(self, pc: int) -> str:
        if pc in self.pc_to_routine:
            return self.pc_to_routine[pc]
        idx = bisect.bisect_right(self._routine_pcs, pc) - 1
        if idx >= 0:
            r_pc, r_name = self.routine_starts[idx]
            if (r_pc >> 15) == (pc >> 15):
                return r_name
        return f"bank_${(pc >> 15):02X}"

    def label_for_pc(self, pc: int) -> str:
        lbls = self.pc_to_labels.get(pc)
        if lbls:
            return ", ".join(lbls)
        return f"${pc_to_snes(pc):06X}"

    def branch_targets_strictly_inside(self, start_pc: int, end_pc: int) -> list[int]:
        lo = bisect.bisect_right(self._branch_target_pcs, start_pc)
        hi = bisect.bisect_left(self._branch_target_pcs, end_pc)
        return self._branch_target_pcs[lo:hi]

    def data_labels_strictly_inside(self, start_pc: int, end_pc: int) -> list[int]:
        lo = bisect.bisect_right(self._data_label_pcs, start_pc)
        hi = bisect.bisect_left(self._data_label_pcs, end_pc)
        return self._data_label_pcs[lo:hi]


@dataclass
class HookSpan:
    start_pc: int
    end_pc: int  # exclusive
    start_bank: int
    start_file: str
    start_line: int
    last_file: str
    last_line: int
    entry_count: int
    mappings: list[tuple[int, int, str, int]] = field(default_factory=list)
    hook_name: Optional[str] = None
    hook_source: Optional[str] = None
    hook_kind: Optional[str] = None
    hook_target: Optional[str] = None
    protected_size: Optional[int] = None
    emitted_sha256: Optional[str] = None

    @property
    def start_snes(self) -> int:
        return pc_to_snes(self.start_pc, fastrom=bool(self.start_bank & 0x80))

    @property
    def last_snes(self) -> int:
        return pc_to_snes(self.end_pc - 1, fastrom=bool(self.start_bank & 0x80))

    @property
    def size(self) -> int:
        return self.end_pc - self.start_pc

    @property
    def source_loc(self) -> str:
        return self.hook_source or f"{self.start_file}:{self.start_line}"


@dataclass
class HookHit:
    rule: str  # "H1", "H2", "H3"
    span: HookSpan
    target_pc: int
    target_label: str
    routine: str
    detail: str
    incoming_sources: list[str] = field(default_factory=list)
    allowlisted: bool = False
    stale_allowlist: bool = False
    allowlist_reason: Optional[str] = None

    @property
    def target_snes(self) -> int:
        return pc_to_snes(self.target_pc)

    @property
    def address_hex(self) -> str:
        return f"${self.span.start_snes:06X}"

    @property
    def target_hex(self) -> str:
        return f"${self.target_snes:06X}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule,
            "hook_address": self.address_hex,
            "span_end": f"${pc_to_snes(self.span.end_pc):06X}",
            "span_len": self.span.size,
            "protected_size": self.span.protected_size,
            "hook_name": self.span.hook_name,
            "source": self.span.source_loc,
            "target_address": self.target_hex,
            "target_label": self.target_label,
            "routine": self.routine,
            "detail": self.detail,
            "incoming_sources": self.incoming_sources,
            "emitted_sha256": self.span.emitted_sha256,
            "allowlisted": self.allowlisted,
            "stale_allowlist": self.stale_allowlist,
        }


# ---------------------------------------------------------------------------
# WLA [labels] parser
# ---------------------------------------------------------------------------


def parse_wla_labels(sym_path: Path) -> dict[str, tuple[int, int]]:
    """Parse WLA [labels] section into name -> (bank, addr)."""
    text = sym_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    try:
        idx = text.index("[labels]") + 1
    except ValueError:
        return {}
    labels: dict[str, tuple[int, int]] = {}
    for line in text[idx:]:
        s = line.strip()
        if s.startswith("["):
            break
        if not s or s.startswith(";"):
            continue
        parts = s.split(None, 1)
        if len(parts) != 2 or ":" not in parts[0]:
            continue
        b_s, a_s = parts[0].split(":", 1)
        try:
            bank = int(b_s, 16)
            addr = int(a_s, 16)
        except ValueError:
            continue
        name = parts[1].strip()
        if addr >= 0x8000:
            labels[name] = (bank, addr)
    return labels


# ---------------------------------------------------------------------------
# usdasm parser
# ---------------------------------------------------------------------------


def _parse_hex_or_dec(token: str) -> Optional[int]:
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


def load_usdasm_index(usdasm_dir: Path) -> UsdasmIndex:
    """Parse ~/src/hobby/usdasm/bank_*.asm into a branch/label/data index."""
    idx = UsdasmIndex()
    bank_files = sorted(usdasm_dir.glob("bank_*.asm"))
    if not bank_files:
        raise FileNotFoundError(f"No bank_*.asm files found in {usdasm_dir}")

    # (src_pc, bank, scope, op, operand, routine, is_dw)
    raw_refs: list[tuple[int, int, str, str, str, str, bool]] = []

    for bf in bank_files:
        stem_parts = bf.stem.split("_")
        if len(stem_parts) != 2:
            continue
        try:
            bank_num = int(stem_parts[1], 16)
        except ValueError:
            continue
        if bank_num >= 0x20:
            continue

        scope = f"__bank_{bank_num:02X}"
        current_routine = scope
        # pending labels: list of (name, is_global)
        pending: list[tuple[str, bool]] = []

        for raw_line in bf.read_text(encoding="utf-8", errors="ignore").splitlines():
            code_part = raw_line.split(";", 1)[0].strip()
            if not code_part:
                continue

            am = USDASM_ADDR_RE.match(code_part)
            if am:
                snes_addr = int(am.group(1), 16)
                bank = (snes_addr >> 16) & 0x7F
                off = snes_addr & 0xFFFF
                if bank >= 0x20 or off < 0x8000:
                    pending.clear()
                    continue
                pc = snes_to_lorom_pc(bank, off)
                stmt = am.group(2).strip()
                dm = DATA_DIR_RE.match(stmt)
                is_data = dm is not None
                if is_data:
                    idx.data_pcs.add(pc)
                else:
                    idx.code_pcs.add(pc)

                for lbl_name, is_global in pending:
                    idx.pc_to_labels[pc].append(lbl_name)
                    if is_global:
                        idx.global_labels[lbl_name] = pc
                        idx.routine_starts.append((pc, lbl_name))
                        current_routine = lbl_name
                    else:
                        idx.local_labels[(bank, scope, lbl_name)] = pc
                        # Asar also exposes Scope_local globally.
                        idx.global_labels.setdefault(
                            f"{scope}_{lbl_name[1:]}", pc
                        )
                    if is_data:
                        # Prefer keeping a global data label if multiple labels sit at pc.
                        prev = idx.data_labels.get(pc)
                        if prev is None or (is_global and not prev[1]):
                            idx.data_labels[pc] = (lbl_name, is_global)
                pending.clear()
                idx.pc_to_routine[pc] = current_routine

                if not is_data:
                    bm = BRANCH_OP_RE.match(stmt)
                    if bm:
                        op = bm.group(1).lower()
                        operand = bm.group(3).strip()
                        # Skip indirect jumps like JMP.w (.vectors,X) or JML.w [$0000]
                        if not operand.startswith("(") and not operand.startswith("["):
                            raw_refs.append(
                                (pc, bank, scope, op, operand, current_routine, False)
                            )
                        elif operand.startswith("("):
                            # JMP (.vectors,X) reads the vector table.
                            tok = operand.strip("([").split(",")[0].split(")")[0].strip()
                            raw_refs.append((pc, bank, scope, "ref", tok, current_routine, False))
                    else:
                        om = OPERAND_INSN_RE.match(stmt)
                        if om:
                            tok = om.group(1).strip().lstrip("#([").strip()
                            tok = re.split(r"[,)\]]", tok, maxsplit=1)[0].strip()
                            if tok and not tok.startswith("$") and not tok[0].isdigit():
                                raw_refs.append(
                                    (pc, bank, scope, "ref", tok, current_routine, False)
                                )
                elif dm and dm.group(1).lower() == "dw":
                    # Jump-table dw entries: comma-separated items
                    args_str = dm.group(2).strip()
                    for item in args_str.split(","):
                        tok = item.strip()
                        if not tok:
                            continue
                        # Ignore pure numeric literals in data tables (e.g. dw $0008)
                        if HEX_ADDR_RE.match(tok) or tok.isdigit():
                            continue
                        raw_refs.append(
                            (pc, bank, scope, "dw", tok, current_routine, True)
                        )
                continue

            gm = USDASM_GLOBAL_LABEL_RE.match(code_part)
            if gm:
                name = gm.group(1)
                scope = name
                pending.append((name, True))
                continue

            hm = USDASM_HASH_LABEL_RE.match(code_part)
            if hm:
                # Asar `#Label:` is a global entry point that preserves local scope!
                name = hm.group(1)
                pending.append((name, True))
                continue

            lm = USDASM_LOCAL_LABEL_RE.match(code_part)
            if lm:
                name = lm.group(1)
                pending.append((name, False))
                continue

    # Second pass: resolve branch and jump-table targets.
    for src_pc, bank, scope, op, operand, routine, is_dw in raw_refs:
        target_pc: Optional[int] = None
        hm = HEX_ADDR_RE.match(operand)
        if hm:
            val = int(hm.group(1), 16)
            if len(hm.group(1)) == 4:
                if val >= 0x8000:
                    target_pc = snes_to_lorom_pc(bank, val)
            else:
                t_bank = (val >> 16) & 0x7F
                t_off = val & 0xFFFF
                if t_bank < 0x20 and t_off >= 0x8000:
                    target_pc = snes_to_lorom_pc(t_bank, t_off)
        else:
            lm = LABEL_OFFSET_RE.match(operand)
            if lm:
                lbl = lm.group(1)
                sign = lm.group(2)
                off_tok = lm.group(3)
                base_pc: Optional[int] = None
                if lbl.startswith("."):
                    base_pc = idx.local_labels.get((bank, scope, lbl))
                else:
                    base_pc = idx.global_labels.get(lbl)
                if base_pc is not None:
                    delta = 0
                    if sign and off_tok:
                        d = _parse_hex_or_dec(off_tok)
                        if d is not None:
                            delta = d if sign == "+" else -d
                    # For RTS-trick jump tables (`dw Target-1`), the execution target is Target.
                    if is_dw and delta == -1 and base_pc in idx.code_pcs:
                        target_pc = base_pc
                    else:
                        target_pc = base_pc + delta

        if target_pc is None:
            continue
        if op == "ref":
            idx.data_refs[target_pc].append(src_pc)
            continue
        # Only count dw entries as jump-table branch sources when they target code;
        # pointer-table entries naming data are readers of that data.
        if is_dw and target_pc not in idx.code_pcs:
            idx.data_refs[target_pc].append(src_pc)
            continue
        idx.incoming_branches[target_pc].append(
            BranchSource(
                src_pc=src_pc,
                src_bank=bank,
                op=op,
                operand=operand,
                routine=routine,
                is_jump_table=is_dw,
            )
        )

    idx.finalize()
    return idx


# ---------------------------------------------------------------------------
# Hooks metadata (hooks.json + inline @hook comments)
# ---------------------------------------------------------------------------


def load_hooks_json(hooks_json_path: Optional[Path]) -> dict[int, dict[str, Any]]:
    """Map LoROM PC -> hooks.json entry for banks $00-$1F."""
    if not hooks_json_path or not hooks_json_path.is_file():
        return {}
    data = json.loads(hooks_json_path.read_text(encoding="utf-8"))
    by_pc: dict[int, dict[str, Any]] = {}
    for entry in data.get("hooks", []):
        addr_raw = entry.get("address")
        if not isinstance(addr_raw, str):
            continue
        try:
            snes = int(addr_raw, 0)
        except ValueError:
            continue
        bank = (snes >> 16) & 0x7F
        off = snes & 0xFFFF
        if bank < 0x20 and off >= 0x8000:
            by_pc[snes_to_lorom_pc(bank, off)] = entry
    return by_pc


def _extract_inline_hook_meta(
    inspector: _SourceInspector, rel_path: str, start_line: int
) -> dict[str, str]:
    """Scan start_line and up to 6 preceding lines for an `@hook ...` tag."""
    arr = inspector.lines(rel_path)
    if not arr:
        return {}
    hi = min(start_line - 1, len(arr) - 1)
    lo = max(0, hi - 6)
    for i in range(hi, lo - 1, -1):
        m = HOOK_TAG_RE.search(arr[i])
        if m:
            kv = dict(HOOK_KV_RE.findall(m.group(1)))
            return kv
    return {}


# ---------------------------------------------------------------------------
# Vanilla-bank span extraction (reuses check_org_overlap.py parser)
# ---------------------------------------------------------------------------


def extract_vanilla_spans(
    sym_path: Path,
    root: Path,
    hooks_json_path: Optional[Path] = None,
    rom_bytes: Optional[bytes] = None,
    max_bank: int = 0x20,
) -> tuple[
    list[HookSpan],
    list[tuple[int, int, str, int]],
    dict[str, list[tuple[int, int, str, int]]],
]:
    """Extract contiguous Oracle emission spans in LoROM banks < max_bank ($00-$1F).

    Also returns all WLA mappings and a file -> mappings index (across all banks)
    so H2 can inspect fallback paths in expanded banks $20+.
    """
    _, all_mappings = parse_wla_symbols(sym_path, root=root)
    inspector = _SourceInspector(root)
    hooks_by_pc = load_hooks_json(hooks_json_path)

    file_mappings: dict[str, list[tuple[int, int, str, int]]] = defaultdict(list)
    for entry in all_mappings:
        file_mappings[entry[2]].append(entry)

    spans: list[HookSpan] = []
    cur: Optional[dict[str, Any]] = None

    def finish(sl: dict[str, Any]) -> None:
        end_sz, _ = inspector.last_substatement_span(sl["last_file"], sl["last_line"])
        end_pc = sl["last_pc"] + max(1, end_sz)
        start_pc = sl["start_pc"]

        hj = hooks_by_pc.get(start_pc, {})
        inline = _extract_inline_hook_meta(inspector, sl["start_file"], sl["start_line"])

        hook_name = hj.get("name") or inline.get("name")
        hook_source = hj.get("source")
        hook_kind = hj.get("kind") or inline.get("kind")
        hook_target = hj.get("target") or inline.get("target")

        prot_raw = hj.get("protected_size")
        if prot_raw is None and "protected_size" in inline:
            prot_raw = _parse_hex_or_dec(inline["protected_size"])
        protected_size = int(prot_raw) if isinstance(prot_raw, int) and prot_raw > 0 else None
        if protected_size is not None:
            end_pc = max(end_pc, start_pc + protected_size)

        emitted_sha: Optional[str] = None
        if rom_bytes is not None and 0 <= start_pc < end_pc <= len(rom_bytes):
            emitted_sha = hashlib.sha256(rom_bytes[start_pc:end_pc]).hexdigest()

        spans.append(
            HookSpan(
                start_pc=start_pc,
                end_pc=end_pc,
                start_bank=sl["start_bank"],
                start_file=sl["start_file"],
                start_line=sl["start_line"],
                last_file=sl["last_file"],
                last_line=sl["last_line"],
                entry_count=sl["count"],
                mappings=sl["mappings"],
                hook_name=hook_name,
                hook_source=hook_source,
                hook_kind=hook_kind,
                hook_target=hook_target,
                protected_size=protected_size,
                emitted_sha256=emitted_sha,
            )
        )

    for bank, addr, fn, ln in all_mappings:
        lorom_bank = bank & 0x7F
        if lorom_bank >= max_bank:
            if cur is not None:
                finish(cur)
                cur = None
            continue

        pc = snes_to_lorom_pc(bank, addr)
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
                "mappings": [(bank, addr, fn, ln)],
            }
            continue

        prev_sz, prev_bulk = inspector.last_substatement_span(
            cur["last_file"], cur["last_line"]
        )
        jump = pc - cur["last_pc"]
        org_expr = _active_org_before(
            inspector, cur["last_file"], cur["last_line"], fn, ln
        )

        # Split whenever a new org starts, PC moves backward, or a non-contiguous gap appears.
        same_line = cur["last_file"] == fn and cur["last_line"] == ln
        split = (
            pc < cur["last_pc"]
            or (not same_line and prev_bulk and (jump < prev_sz or jump > prev_sz + 4))
            or (not prev_bulk and jump > max(prev_sz + 4, 16))
            or (same_line and jump > max(prev_sz + 4, 16))
            or (org_expr is not None and not same_line)
            or (
                org_expr is not None
                and same_line
                and jump > max(prev_sz, 4)
            )
        )
        if split:
            finish(cur)
            cur = {
                "start_pc": pc,
                "last_pc": pc,
                "start_bank": bank,
                "start_file": fn,
                "start_line": ln,
                "last_file": fn,
                "last_line": ln,
                "count": 1,
                "mappings": [(bank, addr, fn, ln)],
            }
        else:
            cur["last_pc"] = pc
            cur["last_file"] = fn
            cur["last_line"] = ln
            cur["count"] += 1
            cur["mappings"].append((bank, addr, fn, ln))

    if cur is not None:
        finish(cur)

    return spans, all_mappings, file_mappings


# ---------------------------------------------------------------------------
# Merged interval lookup for patched PCs
# ---------------------------------------------------------------------------


class IntervalSet:
    def __init__(self, intervals: list[tuple[int, int]]) -> None:
        merged: list[tuple[int, int]] = []
        for s, e in sorted(intervals):
            if e <= s:
                continue
            if merged and s <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], e))
            else:
                merged.append((s, e))
        self._starts = [s for s, _ in merged]
        self._ends = [e for _, e in merged]

    def contains(self, pc: int) -> bool:
        i = bisect.bisect_right(self._starts, pc) - 1
        return i >= 0 and pc < self._ends[i]


# ---------------------------------------------------------------------------
# Rule checkers: H1, H2, H3
# ---------------------------------------------------------------------------


def _span_ends_unconditionally(span: HookSpan, rom_bytes: bytes) -> bool:
    """True when the last non-NOP instruction the hook emits never falls through."""
    pcs = sorted({snes_to_lorom_pc(b, a) for b, a, _, _ in span.mappings}, reverse=True)
    for pc in pcs:
        if not (0 <= pc < len(rom_bytes)):
            return False
        op = rom_bytes[pc]
        if op == 0xEA:  # NOP padding after the real exit
            continue
        return op in UNCONDITIONAL_EXIT_OPS
    return False


def collect_oracle_jump_targets(
    all_mappings: list[tuple[int, int, str, int]], rom_bytes: Optional[bytes]
) -> set[int]:
    """LoROM PCs in banks $00-$1F that Oracle code jumps or branches to."""
    targets: set[int] = set()
    if rom_bytes is None:
        return targets
    for b, a, _, _ in all_mappings:
        insn_pc = snes_to_lorom_pc(b, a)
        decoded = _decode_rom_jump_target(rom_bytes, b, insn_pc)
        if decoded is not None:
            targets.add(decoded[1])
            continue
        if (b & 0x7F) >= 0x20 or not (0 <= insn_pc + 2 < len(rom_bytes)):
            continue
        op = rom_bytes[insn_pc]
        if op in RELATIVE_BRANCH_OPS:
            rel = rom_bytes[insn_pc + 1]
            rel = rel - 0x100 if rel >= 0x80 else rel
            targets.add(insn_pc + 2 + rel)
        elif op == 0x82:
            rel = rom_bytes[insn_pc + 1] | (rom_bytes[insn_pc + 2] << 8)
            rel = rel - 0x10000 if rel >= 0x8000 else rel
            targets.add(insn_pc + 3 + rel)
    return targets


def dead_tail_end(
    span: HookSpan,
    usdasm: UsdasmIndex,
    rom_bytes: Optional[bytes],
    oracle_targets: set[int],
) -> int:
    """End (exclusive) of the vanilla bytes left unreachable after a hook.

    When a hook ends in RTS/RTL/JML/JMP/BRA, the vanilla code after it falls
    out of the control flow until the first address something still enters:
    a vanilla branch from outside the dead region, an Oracle jump, or the next
    global routine label. Branches *from* that dead region are not live.
    Returns span.end_pc when no dead tail can be proven.
    """
    if rom_bytes is None or not _span_ends_unconditionally(span, rom_bytes):
        return span.end_pc
    end = usdasm.next_routine_start(span.end_pc)
    changed = True
    while changed and end > span.end_pc:
        changed = False
        for t in usdasm.branch_targets_strictly_inside(span.end_pc - 1, end):
            if any(not (span.start_pc <= s.src_pc < end) for s in usdasm.incoming_branches[t]):
                end, changed = t, True
                break
        for t in oracle_targets:
            if span.end_pc <= t < end:
                end, changed = t, True
    return end


def _check_h1(
    spans: list[HookSpan],
    usdasm: UsdasmIndex,
    patched: IntervalSet,
    rom_bytes: Optional[bytes] = None,
    base_bytes: Optional[bytes] = None,
    oracle_targets: Optional[set[int]] = None,
) -> list[HookHit]:
    hits: list[HookHit] = []
    oracle_targets = oracle_targets or set()
    for span in spans:
        targets = usdasm.branch_targets_strictly_inside(span.start_pc, span.end_pc)
        if not targets:
            continue
        tail_end = dead_tail_end(span, usdasm, rom_bytes, oracle_targets)
        for target_pc in targets:
            # The branch still lands on the same vanilla instruction when the
            # hook left those bytes untouched relative to the build's base ROM.
            if rom_bytes is not None and base_bytes is not None:
                n = usdasm.insn_len(target_pc)
                if (
                    target_pc + n <= min(len(rom_bytes), len(base_bytes))
                    and rom_bytes[target_pc : target_pc + n]
                    == base_bytes[target_pc : target_pc + n]
                ):
                    continue
            sources = usdasm.incoming_branches[target_pc]
            unpatched = [
                src
                for src in sources
                if not (span.start_pc <= src.src_pc < span.end_pc)
                and not patched.contains(src.src_pc)
                # Sources in vanilla code nothing can reach any more.
                and not src.routine.startswith("UNREACHABLE_")
                and not (span.end_pc <= src.src_pc < tail_end)
            ]
            if not unpatched:
                continue
            routine = usdasm.routine_for_pc(target_pc)
            label = usdasm.label_for_pc(target_pc)
            hits.append(
                HookHit(
                    rule="H1",
                    span=span,
                    target_pc=target_pc,
                    target_label=label,
                    routine=routine,
                    detail=(
                        f"Hook ${span.start_snes:06X}..${span.last_snes:06X} ({span.size} B) "
                        f"covers vanilla branch target {label} (${pc_to_snes(target_pc):06X}) "
                        f"with {len(unpatched)} unpatched incoming source(s)"
                    ),
                    incoming_sources=[s.format_short() for s in unpatched],
                )
            )
    return hits


def _decode_rom_jump_target(
    rom_bytes: bytes, insn_bank: int, insn_pc: int
) -> Optional[tuple[str, int]]:
    """Decode exact JML/JSL/JMP target from assembled ROM bytes at insn_pc."""
    if insn_pc < 0 or insn_pc + 3 > len(rom_bytes):
        return None
    op = rom_bytes[insn_pc]
    if op in (0x5C, 0x22) and insn_pc + 4 <= len(rom_bytes):
        # JML ($5C) or JSL ($22): 24-bit little-endian target
        addr = rom_bytes[insn_pc + 1] | (rom_bytes[insn_pc + 2] << 8)
        bank = rom_bytes[insn_pc + 3]
        if (bank & 0x7F) < 0x20 and addr >= 0x8000:
            mnem = "JML" if op == 0x5C else "JSL"
            return mnem, snes_to_lorom_pc(bank, addr)
    elif op == 0x4C:
        # JMP abs ($4C): 16-bit target in same bank
        addr = rom_bytes[insn_pc + 1] | (rom_bytes[insn_pc + 2] << 8)
        if (insn_bank & 0x7F) < 0x20 and addr >= 0x8000:
            return "JMP", snes_to_lorom_pc(insn_bank, addr)
    return None


def _parse_source_jump_targets(
    raw_line: str,
    insn_bank: int,
    wla_labels: dict[str, tuple[int, int]],
) -> list[tuple[str, int]]:
    """Parse JML/JMP/JSL targets from an ASM source line (fallback when no ROM)."""
    code = raw_line.split(";", 1)[0]
    results: list[tuple[str, int]] = []
    for m in JUMP_STMT_RE.finditer(code):
        op = m.group(1).upper()
        operand = m.group(3).strip()
        if not operand or operand.startswith("(") or operand.startswith("["):
            continue
        # Strip trailing comments/whitespace or extra tokens
        tok = operand.split()[0].rstrip(",")
        hm = HEX_ADDR_RE.match(tok)
        if hm:
            val = int(hm.group(1), 16)
            if op == "JMP" and len(hm.group(1)) == 4:
                if (insn_bank & 0x7F) < 0x20 and val >= 0x8000:
                    results.append((op, snes_to_lorom_pc(insn_bank, val)))
            elif op in ("JML", "JSL") and len(hm.group(1)) == 6:
                t_bank = (val >> 16) & 0x7F
                t_off = val & 0xFFFF
                if t_bank < 0x20 and t_off >= 0x8000:
                    results.append((op, snes_to_lorom_pc(t_bank, t_off)))
            continue
        if tok in wla_labels:
            t_bank, t_off = wla_labels[tok]
            if (t_bank & 0x7F) < 0x20 and t_off >= 0x8000:
                results.append((op, snes_to_lorom_pc(t_bank, t_off)))
    return results


def _check_h2(
    spans: list[HookSpan],
    file_mappings: dict[str, list[tuple[int, int, str, int]]],
    all_mappings: list[tuple[int, int, str, int]],
    wla_labels: dict[str, tuple[int, int]],
    inspector: _SourceInspector,
    usdasm: UsdasmIndex,
    rom_bytes: Optional[bytes] = None,
) -> list[HookHit]:
    """Detect JML/JMP/JSL from a hook or its handler/fallback landing inside the hook's own span.

    Intentional named Oracle trampolines / subroutines placed inside a hook span
    (e.g. `EstateDoor_SpiralStairVanilla:` called symbolically via `JSL`) are
    distinguished from true self-tail bugs (landing mid-instruction, on a NOP
    pad, or via a raw numeric address into overwritten bytes).
    """
    # Pre-index mapping positions by LoROM PC for optional cross-file target routine lookup.
    pc_to_map_idx: dict[int, int] = {}
    for idx_i, (b, a, _, _) in enumerate(all_mappings):
        pc_to_map_idx.setdefault(snes_to_lorom_pc(b, a), idx_i)

    # Index all named Oracle labels in banks $00-$1F by LoROM PC.
    oracle_label_pcs: set[int] = set()
    for lbl_name, (lb, la) in wla_labels.items():
        if (lb & 0x7F) < 0x20 and la >= 0x8000 and not lbl_name.startswith(":"):
            oracle_label_pcs.add(snes_to_lorom_pc(lb, la))

    hits: list[HookHit] = []
    for span in spans:
        span_insn_pcs = {snes_to_lorom_pc(mb, ma) for mb, ma, _, _ in span.mappings}
        candidates: list[tuple[int, int, str, int]] = []
        seen_insn: set[tuple[int, int, str, int]] = set()

        def add_cand(m: tuple[int, int, str, int]) -> None:
            if m not in seen_insn:
                seen_insn.add(m)
                candidates.append(m)

        for m in span.mappings:
            add_cand(m)
        for m in file_mappings.get(span.start_file, ()):
            add_cand(m)

        if span.hook_target and span.hook_target in wla_labels:
            tb, ta = wla_labels[span.hook_target]
            t_pc = snes_to_lorom_pc(tb, ta)
            start_i = pc_to_map_idx.get(t_pc)
            if start_i is not None:
                target_file = all_mappings[start_i][2]
                for m in all_mappings[start_i : start_i + 128]:
                    if m[2] != target_file:
                        break
                    add_cand(m)

        reported_pairs: set[tuple[str, int, int]] = set()
        for b, a, fn, ln in candidates:
            insn_pc = snes_to_lorom_pc(b, a)
            found: list[tuple[str, int]] = []
            if rom_bytes is not None:
                decoded = _decode_rom_jump_target(rom_bytes, b, insn_pc)
                if decoded is not None:
                    found.append(decoded)
            else:
                raw_line = inspector.line(fn, ln)
                found.extend(_parse_source_jump_targets(raw_line, b, wla_labels))

            for op, target_pc in found:
                if not (span.start_pc < target_pc < span.end_pc):
                    continue
                # Skip intentional named Oracle trampolines / internal subroutines
                # that land cleanly on an emitted non-NOP instruction boundary.
                is_named_oracle_entry = (
                    target_pc in oracle_label_pcs and target_pc in span_insn_pcs
                )
                is_nop_target = (
                    rom_bytes is not None
                    and 0 <= target_pc < len(rom_bytes)
                    and rom_bytes[target_pc] == 0xEA
                )
                if is_named_oracle_entry and not is_nop_target:
                    continue
                # Local flow inside newly written code (`JMP ++` to its own RTS):
                # source and target are both emitted instruction boundaries of
                # this span, and the target is real code, not NOP padding.
                is_intra_span_local = (
                    span.start_pc <= insn_pc < span.end_pc
                    and target_pc in span_insn_pcs
                    and rom_bytes is not None
                    and not is_nop_target
                )
                if is_intra_span_local:
                    continue

                pair = (fn, ln, target_pc)
                if pair in reported_pairs:
                    continue
                reported_pairs.add(pair)
                routine = usdasm.routine_for_pc(target_pc)
                label = usdasm.label_for_pc(target_pc)
                src_snes = pc_to_snes(insn_pc, fastrom=bool(b & 0x80))
                reason_tag = (
                    "mid-instruction"
                    if target_pc not in span_insn_pcs
                    else ("NOP pad" if is_nop_target else "unlabeled tail")
                )
                hits.append(
                    HookHit(
                        rule="H2",
                        span=span,
                        target_pc=target_pc,
                        target_label=label,
                        routine=routine,
                        detail=(
                            f"{op} ${pc_to_snes(target_pc):06X} ({reason_tag}) at {fn}:{ln} "
                            f"(${src_snes:06X}) lands inside own hook span "
                            f"${span.start_snes:06X}..${span.last_snes:06X}"
                        ),
                        incoming_sources=[f"${src_snes:06X} ({op} at {fn}:{ln})"],
                    )
                )
    return hits


def _check_h3(
    spans: list[HookSpan],
    usdasm: UsdasmIndex,
    patched: Optional[IntervalSet] = None,
) -> list[HookHit]:
    """Hook spans that overwrite a usdasm data table vanilla code still reads.

    A table whose every vanilla reader lies inside the same span (or in other
    Oracle-patched bytes) went away with the code that read it. A data patch
    over a table with no resolvable vanilla reader is a table rewrite, not a
    hazard. A code hook over a table with no resolvable reader is still
    reported (the reader may be computed).
    """
    hits: list[HookHit] = []
    patched = patched or IntervalSet([])
    for span in spans:
        is_code_hook = (
            span.hook_kind != "data" and span.start_pc in usdasm.code_pcs
        )
        data_pcs = usdasm.data_labels_strictly_inside(span.start_pc, span.end_pc)
        for d_pc in data_pcs:
            d_label, is_global = usdasm.data_labels[d_pc]
            if PADDING_DATA_LABEL_RE.match(d_label):
                continue
            if not is_code_hook and not is_global:
                # Local sublabel inside a data table patched by a data hook.
                continue
            readers = usdasm.readers_in(d_pc, usdasm.data_label_extent(d_pc))
            live_readers = [
                r
                for r in readers
                if not (span.start_pc <= r < span.end_pc) and not patched.contains(r)
            ]
            if readers and not live_readers:
                continue
            if not readers and not is_code_hook:
                continue
            routine = usdasm.routine_for_pc(span.start_pc)
            kind_note = "code hook" if is_code_hook else "data patch"
            hits.append(
                HookHit(
                    rule="H3",
                    span=span,
                    target_pc=d_pc,
                    target_label=d_label,
                    routine=routine,
                    detail=(
                        f"{kind_note} ${span.start_snes:06X}..${span.last_snes:06X} "
                        f"({span.size} B) extends into usdasm data label "
                        f"{d_label} (${pc_to_snes(d_pc):06X})"
                    ),
                    incoming_sources=[
                        f"${pc_to_snes(r):06X} (reads {d_label}, in {usdasm.routine_for_pc(r)})"
                        for r in live_readers
                    ],
                )
            )
    return hits


# ---------------------------------------------------------------------------
# Allowlist application
# ---------------------------------------------------------------------------


def apply_allowlist(
    hits: list[HookHit], allowlist_path: Optional[Path]
) -> None:
    if not allowlist_path:
        return
    if not allowlist_path.is_file():
        raise FileNotFoundError(f"Allowlist file not found: {allowlist_path}")
    data = json.loads(allowlist_path.read_text(encoding="utf-8"))
    entries = data.get("entries", [])
    by_key: dict[tuple[str, str, int, str], dict[str, Any]] = {}
    for e in entries:
        key = (
            str(e.get("rule", "")).upper(),
            str(e.get("address", "")).upper(),
            int(e.get("span_len", -1)),
            str(e.get("target", "")).strip().upper(),
        )
        if key in by_key:
            raise ValueError(f"Duplicate allowlist entry for key {key}")
        by_key[key] = e

    for hit in hits:
        exact_key = (hit.rule.upper(), hit.address_hex.upper(), hit.span.size, hit.target_hex.upper())
        wildcard_key = (hit.rule.upper(), hit.address_hex.upper(), hit.span.size, "")
        entry = by_key.get(exact_key) or by_key.get(wildcard_key)
        if not entry:
            continue
        reviewed_by = str(entry.get("reviewed_by", "")).strip()
        if not reviewed_by:
            continue
        expected_sha = str(entry.get("sha256", "")).strip().lower()
        if hit.span.emitted_sha256 and expected_sha and expected_sha != hit.span.emitted_sha256.lower():
            hit.stale_allowlist = True
            hit.allowlist_reason = f"STALE allowlist (reviewed_by={reviewed_by}, sha256 mismatch)"
        else:
            hit.allowlisted = True
            hit.allowlist_reason = str(entry.get("reason", ""))


# ---------------------------------------------------------------------------
# Top-level analysis
# ---------------------------------------------------------------------------


def analyze_vanilla_hooks(
    sym_path: Path,
    root: Path,
    usdasm_dir: Path,
    hooks_json_path: Optional[Path] = None,
    rom_path: Optional[Path] = None,
    allowlist_path: Optional[Path] = None,
    base_rom_path: Optional[Path] = None,
) -> tuple[list[HookSpan], list[HookHit]]:
    if not sym_path.is_file():
        raise FileNotFoundError(f"Symbols file not found: {sym_path}")
    if hooks_json_path is not None and not hooks_json_path.is_file():
        raise FileNotFoundError(f"hooks.json file not found: {hooks_json_path}")
    if rom_path is not None and not rom_path.is_file():
        raise FileNotFoundError(f"ROM file not found: {rom_path}")
    if base_rom_path is not None and not base_rom_path.is_file():
        raise FileNotFoundError(f"Base ROM file not found: {base_rom_path}")
    if allowlist_path is not None and not allowlist_path.is_file():
        raise FileNotFoundError(f"Allowlist file not found: {allowlist_path}")

    rom_bytes = rom_path.read_bytes() if rom_path else None
    base_bytes = base_rom_path.read_bytes() if base_rom_path else None
    usdasm = load_usdasm_index(usdasm_dir)
    if not usdasm._insn_pcs:
        raise ValueError(f"No vanilla instructions loaded from usdasm directory: {usdasm_dir}")
    spans, all_mappings, file_mappings = extract_vanilla_spans(
        sym_path=sym_path,
        root=root,
        hooks_json_path=hooks_json_path,
        rom_bytes=rom_bytes,
    )
    if not spans:
        raise ValueError(f"0 vanilla hook spans extracted from {sym_path}")
    wla_labels = parse_wla_labels(sym_path)
    inspector = _SourceInspector(root)
    patched = IntervalSet([(s.start_pc, s.end_pc) for s in spans])

    hits: list[HookHit] = []
    oracle_targets = collect_oracle_jump_targets(all_mappings, rom_bytes)
    hits.extend(
        _check_h1(spans, usdasm, patched, rom_bytes, base_bytes, oracle_targets)
    )
    hits.extend(
        _check_h2(spans, file_mappings, all_mappings, wla_labels, inspector, usdasm, rom_bytes)
    )
    hits.extend(_check_h3(spans, usdasm, patched))

    hits.sort(key=lambda h: (h.rule, h.span.start_pc, h.target_pc))
    apply_allowlist(hits, allowlist_path)
    return spans, hits


# ---------------------------------------------------------------------------
# Formatting & CLI
# ---------------------------------------------------------------------------


def format_markdown_report(
    spans: list[HookSpan],
    hits: list[HookHit],
    title: str = "Vanilla Hook Guard Report (Phase 0)",
) -> str:
    active = [h for h in hits if not h.allowlisted]
    counts = {r: sum(1 for h in active if h.rule == r) for r in ("H1", "H2", "H3")}
    lines: list[str] = [
        f"# {title}",
        "",
        f"- Vanilla-bank spans scanned (`$00-$1F` + `$80-$9F`): **{len(spans)}**",
        f"- Active hits: **{len(active)}** (H1: **{counts['H1']}**, H2: **{counts['H2']}**, H3: **{counts['H3']}**)",
        f"- Allowlisted hits: **{len(hits) - len(active)}**",
        "",
    ]
    for rule, heading in (
        ("H1", "H1 — Orphaned vanilla branch targets"),
        ("H2", "H2 — Self-tail jumps"),
        ("H3", "H3 — Hook spans running into usdasm data labels"),
    ):
        r_hits = [h for h in active if h.rule == rule]
        lines.append(f"## {heading} ({len(r_hits)})")
        lines.append("")
        if not r_hits:
            lines.append("_None._")
            lines.append("")
            continue
        lines.append(
            "| Rule | Hook Span | Target | Routine | Source (`file:line`) | Incoming Branch / Jump Sources |"
        )
        lines.append("|---|---|---|---|---|---|")
        for h in r_hits:
            name_part = f" `{h.span.hook_name}`" if h.span.hook_name else ""
            span_col = f"`{h.address_hex}..${h.span.last_snes:06X}` ({h.span.size}B){name_part}"
            tgt_col = f"`{h.target_hex}` (`{h.target_label}`)"
            src_col = f"`{h.span.source_loc}`"
            inc_col = "; ".join(f"`{s}`" for s in h.incoming_sources[:5])
            if len(h.incoming_sources) > 5:
                inc_col += f" (+{len(h.incoming_sources) - 5} more)"
            if not inc_col:
                inc_col = h.detail
            lines.append(
                f"| {h.rule} | {span_col} | {tgt_col} | `{h.routine}` | {src_col} | {inc_col} |"
            )
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Phase 0 report-only vanilla hook guard (H1/H2/H3, always exits 0)."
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
        help="Oracle repository root for resolving source lines",
    )
    ap.add_argument(
        "--usdasm",
        type=Path,
        default=Path("~/src/hobby/usdasm").expanduser(),
        help="Path to vanilla ALTTP usdasm directory containing bank_XX.asm",
    )
    ap.add_argument(
        "--hooks-json",
        type=Path,
        default=None,
        help="Optional path to Roms/hooks.json for hook metadata",
    )
    ap.add_argument(
        "--rom",
        type=Path,
        default=None,
        help="Optional path to assembled ROM for exact H2 jump decoding and SHA-256",
    )
    ap.add_argument(
        "--base-rom",
        type=Path,
        default=None,
        help="Optional base ROM the build patched (OOS_BASE_ROM); with --rom, an H1 "
        "target whose vanilla instruction bytes are unchanged is not reported",
    )
    ap.add_argument(
        "--allowlist",
        type=Path,
        default=None,
        help="Optional path to Data/hook_guard_allowlist.json",
    )
    ap.add_argument(
        "--json",
        dest="json_out",
        type=Path,
        default=None,
        help="Write machine-readable JSON report to this path",
    )
    ap.add_argument(
        "--markdown",
        dest="md_out",
        type=Path,
        default=None,
        help="Write Markdown hit list to this path",
    )
    args = ap.parse_args()

    root = args.root.resolve()
    allowlist = args.allowlist
    if allowlist is None:
        default_al = root / "Data" / "hook_guard_allowlist.json"
        if default_al.is_file():
            allowlist = default_al

    spans, hits = analyze_vanilla_hooks(
        sym_path=args.symbols.resolve(),
        root=root,
        usdasm_dir=args.usdasm.expanduser().resolve(),
        hooks_json_path=args.hooks_json.resolve() if args.hooks_json else None,
        rom_path=args.rom.resolve() if args.rom else None,
        allowlist_path=allowlist.resolve() if allowlist else None,
        base_rom_path=args.base_rom.resolve() if args.base_rom else None,
    )

    active = [h for h in hits if not h.allowlisted]
    counts = {r: sum(1 for h in active if h.rule == r) for r in ("H1", "H2", "H3")}

    print(
        f"[*] Vanilla hook guard (Phase 0, report-only): scanned {len(spans)} spans "
        f"in Banks $00-$1F -> {len(active)} active hit(s) "
        f"(H1={counts['H1']}, H2={counts['H2']}, H3={counts['H3']}), "
        f"{len(hits) - len(active)} allowlisted."
    )
    for h in active:
        stale = " [STALE ALLOWLIST]" if h.stale_allowlist else ""
        print(
            f"  [{h.rule}]{stale} {h.address_hex} ({h.span.size}B) -> "
            f"{h.target_hex} ({h.target_label}) in {h.routine} "
            f"[{h.span.source_loc}]"
        )
        if h.incoming_sources:
            print(f"       sources: {', '.join(h.incoming_sources[:4])}")

    if args.json_out:
        payload = {
            "phase": 0,
            "spans_scanned": len(spans),
            "counts": counts,
            "allowlisted": len(hits) - len(active),
            "hits": [h.to_dict() for h in hits],
        }
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    if args.md_out:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(format_markdown_report(spans, hits), encoding="utf-8")

    # Phase 0 policy: ALWAYS exit 0 (report-only).
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
