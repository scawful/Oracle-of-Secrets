#!/usr/bin/env python3
"""J3 Pre-Flight Cross-Branch Conflict Radar for Oracle of Secrets.

Fast (< 2s), deterministic, fail-closed CLI that detects multi-agent resource
collisions across active branches (and optional dirty worktrees) before merge
or playtest staging.

Scans all 8 multi-agent collision surfaces:
  1. sram                   — SRAM $7EFxxx definitions + bitmasks (Core/sram.asm & *.asm)
  2. wram                   — WRAM $7E/$7F definitions vs Config/allocation_ownership.json
  3. rom_bank               — Expanded ROM Bank org $XXYYYY spans ($20..$7F) & tight-bank pressure
  4. oosg_sheet             — OOSG $DF-$FE per-world sheet claims (source_sprite_sheets.json & catalogs)
  5. menu_hud_tile          — 2bpp Menu/HUD tile IDs (menu_icons.json, PROTECTED_TILES, dynamic NMI slots)
  6. bank45_palette_tile16  — Bank $45 extended palettes (MainPal/AuxPal/AnimPal/PaletteSet) & Tile16 IDs
  7. message_id             — Expanded Message IDs (Data/dialogue/message_registry.json & *.asm)
  8. stager_target          — OW Map & UW Room stager targets (Scripts/Proposals/*.py)

Usage:
  python3 Scripts/Build/check_cross_branch_claims.py --auto-active --check
  python3 Scripts/Build/check_cross_branch_claims.py --base master --branches b1,b2 --json out.json --markdown out.md
  python3 Scripts/Build/check_cross_branch_claims.py --auto-active --include-dirty-worktrees --markdown radar.md
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
AUTO_ACTIVE_PREFIXES = ("post-b1/", "sky-swarm/", "ss/", "claude/", "codex/", "agy/", "proto/")
TIGHT_PRESSURE_BANKS = frozenset({0x2B, 0x34, 0x5D, 0x63, 0x68, 0x6B})

ASM_SCAN_DIRS = (
    "Core",
    "Data/graphics",
    "Dungeons",
    "Items",
    "Masks",
    "Menu",
    "Music",
    "Overworld",
    "Sprites",
    "Util",
)

# Intentional base-container overlay windows (collisions only if two branches patch the same byte)
ALLOWLISTED_BASE_CONTAINERS = (
    (0x11FD00, 0x120000),  # Bank $23 relocated sheet table ($23FD00..$23FFFF)
    (0x2EFC00, 0x2EFD80),  # Bank $5D OOSG v1 per-world window table ($5DFC00..$5DFD7F)
    (0x2EFD80, 0x2EFEA0),  # Bank $5D OOSG Lyra plane rows ($5DFD80..$5DFE9F)
    (0x103000, 0x10643F),  # Bank $20 OW song upload chain ($20B000..$20E43F)
)

# Protected ROM spans that unrelated ASM must never write into
PROTECTED_ROM_SPANS = (
    (
        0x318000,
        0x320000,
        "Bank $63 WallSel kit streams & wall_profiles.asm",
        frozenset({"Dungeons/Data/kits/kits.asm", "Dungeons/Data/wall_profiles/wall_profiles.asm"}),
    ),
    (
        0x2EC000,
        0x2EE000,
        "Bank $5D $5DC000..$5DDFFF Graveyard/OW 3bpp sheets",
        frozenset(),
    ),
)

# Bank $45 extended Overworld palette PC layout (Overworld/aux_palette_extension.asm)
PC_EXT_MAIN_BASE = 0x22F400
PC_EXT_MAIN_END = 0x22F860   # 16 slots ($06..$15) x 70 B
PC_EXT_AUX_BASE = 0x22F900
PC_EXT_AUX_END = 0x22FE40    # 32 slots ($14..$33) x 42 B
PC_EXT_ANIM_BASE = 0x22FE40
PC_EXT_ANIM_END = 0x22FF20   # 16 slots ($0E..$1D) x 14 B
PC_EXT_PALSET_BASE = 0x22FF20
PC_EXT_PALSET_END = 0x230000  # 56 slots ($1F..$56) x 4 B

# Precompiled regexes
SRAM_DEF_RE = re.compile(
    r"^\s*(!?[A-Za-z_][A-Za-z0-9_.]*)\s*=\s*\$(7EF[0-5][0-9A-Fa-f]{2})\b",
    re.IGNORECASE,
)
SRAM_HEADER_RE = re.compile(r"\$(7EF[0-5][0-9A-Fa-f]{2})\b", re.IGNORECASE)
BIT_CONST_RE = re.compile(
    r"^\s*(![A-Za-z_][A-Za-z0-9_]*)\s*=\s*\$([0-9A-Fa-f]{2})\b",
    re.IGNORECASE,
)
BIT_COMMENT_RE = re.compile(r"\bbit\s*[0-7]\b|\bmask\b|\bflag\b", re.IGNORECASE)
WRAM_DEF_RE = re.compile(
    r"^\s*(!?[A-Za-z_][A-Za-z0-9_.]*)\s*=\s*\$(7[EF][0-9A-Fa-f]{4})\b",
    re.IGNORECASE,
)
STRUCT_START_RE = re.compile(
    r"^\s*struct\s+([A-Za-z_][A-Za-z0-9_]*)\s+\$(7[EF][0-9A-Fa-f]{4})\b",
    re.IGNORECASE,
)
BASE_START_RE = re.compile(
    r"^\s*base\s+\$(7[EF][0-9A-Fa-f]{4})\b",
    re.IGNORECASE,
)
BASE_OFF_RE = re.compile(r"^base\s+off\b", re.IGNORECASE)
ENDSTRUCT_RE = re.compile(r"^endstruct\b", re.IGNORECASE)
SKIP_RE = re.compile(
    r"^\s*(?:([A-Za-z_.][A-Za-z0-9_.]*)\s*:\s*)?skip\s+(\$?[0-9A-Fa-f]+)\b",
    re.IGNORECASE,
)
ORG_HEX_RE = re.compile(r"^\s*org\s+\$([0-9A-Fa-f]{6})\b", re.IGNORECASE)
ASSERT_PC_END_RE = re.compile(
    r"^\s*assert\s+pc\(\)\s*(?:<=?|==)\s*\$([0-9A-Fa-f]{6})\b",
    re.IGNORECASE,
)
HOOK_PROTECTED_SIZE_RE = re.compile(r"\bprotected_size=(\d+)\b")
FILL_RE = re.compile(r"^\s*(fill|fillword|filllong|filldword)\s+(\$?[0-9A-Fa-f]+)\b", re.IGNORECASE)
VRAM_HUD_WRITE_RE = re.compile(
    r"\bLD[XYA](?:\.w)?\s+#\$(7[0-9A-Ba-b][0-9A-Fa-f]{2})\b.*\bST[XYA](?:\.w)?\s+\$2116\b",
    re.IGNORECASE,
)
DMA_SIZE_RE = re.compile(
    r"\bLD[XYA](?:\.w)?\s+#\$([0-9A-Fa-f]{2,4})\b.*\bST[XYA](?:\.w)?\s+\$4305\b",
    re.IGNORECASE,
)
MSG_CONST_RE = re.compile(
    r"^\s*(![A-Za-z0-9_]*(?:Msg|Message|Dlg|Dialogue)[A-Za-z0-9_]*)\s*=\s*\$(0?[1-3][0-9A-Fa-f]{2})\b",
    re.IGNORECASE,
)
PROTECTED_TILES_RE = re.compile(r"PROTECTED_TILES\s*(?::[^=]+)?=\s*(?:frozenset\()?\{([^}]*)\}", re.DOTALL)
HEX_TOKEN_RE = re.compile(r"0x[0-9A-Fa-f]+")
RANGE_EXPR_RE = re.compile(r"range\(\s*(0x[0-9A-Fa-f]+|\d+)\s*,\s*(0x[0-9A-Fa-f]+|\d+)\s*\)")
AUX_ASM_DEF_RE = re.compile(r"^!(?:[A-Z0-9_]+)_AUX[12]_[A-Z0-9_]+\s*=\s*\$([0-9A-Fa-f]+)\b")
PRESERVED_COMMENT_RE = re.compile(r"\bpreserved\b|\buntouched\b|\bdo not\b|\bclone_from\b", re.IGNORECASE)
PY_MAIN_PAL_RE = re.compile(r"^([A-Z][A-Z0-9_]*MAIN_PAL(?:_ID)?)\s*(?::[^=]+)?=\s*(0x[0-9A-Fa-f]+|\d+)\b")
PY_AUX_PAL_RE = re.compile(r"^([A-Z][A-Z0-9_]*AUX[12]?_PAL(?:_ID)?)\s*(?::[^=]+)?=\s*(0x[0-9A-Fa-f]+|\d+)\b")
PY_ANIM_PAL_RE = re.compile(r"^([A-Z][A-Z0-9_]*ANIM_PAL(?:_ID)?)\s*(?::[^=]+)?=\s*(0x[0-9A-Fa-f]+|\d+)\b")
PY_PSET_RE = re.compile(r"^([A-Z][A-Z0-9_]*(?:PALETTE_SET|AREA_PAL|PAL_GROUP)(?:_ID)?)\s*(?::[^=]+)?=\s*(0x[0-9A-Fa-f]+|\d+)\b")
PY_BANK45_PC_RE = re.compile(r"\b(0x22[Ff][0-9A-Fa-f]{3})\b")
PY_T16_CONST_RE = re.compile(r"^(T16_[A-Z0-9_]+)\s*=\s*(0x[0-9A-Fa-f]+)\b")
PY_TILE16_WRITER_RE = re.compile(
    r"NEW_TILE16_IDS|NEW_FREE_TILE16_IDS|REDEFINED_.*TILE16|build_tile16_definitions|write_tile16|TILE16_DEFS"
)
PY_TILE16_LIST_START_RE = re.compile(
    r"^((?:[A-Z][A-Z0-9_]*)?(?:NEW|FREE|REDEFINED|ALLOCATED|CLAIMED)[A-Z0-9_]*TILE16[A-Z0-9_]*)\s*(?::[^=]+)?=\s*(?:frozenset\()?([\(\[\{])"
)
PY_BASE_SHA_RE = re.compile(r'EXPECTED_BASE_SHA256\s*=\s*["\']([0-9a-fA-F]{8,64})["\']')
PY_MAP_LIST_START_RE = re.compile(
    r"^([A-Z][A-Z0-9_]*(?:TARGET|OWNED|STAGE|MODIFIED)?_?(?:MAPS|AREAS|MAP_IDS))\s*(?::[^=]+)?=\s*(?:frozenset\()?([\(\[\{])"
)
PY_ROOM_LIST_START_RE = re.compile(
    r"^([A-Z][A-Z0-9_]*(?:TARGET|OWNED|STAGE|MODIFIED)?_?ROOMS?(?:_IDS?)?)\s*(?::[^=]+)?=\s*(?:frozenset\()?([\(\[\{])"
)
PY_ROOM_ID_RE = re.compile(r"^([A-Z][A-Z0-9_]*ROOM_ID)\s*(?::[^=]+)?=\s*(0x[0-9A-Fa-f]+)\b")
PY_MOSAIC_START_RE = re.compile(r"^MOSAIC_STAGE_RULES\s*(?::[^=]+)?=\s*\{")
PY_MOSAIC_KEY_RE = re.compile(r"^\s*(0x[0-9A-Fa-f]+)\s*:", re.MULTILINE)
PY_OW_CALL_RE = re.compile(
    r"\b(?:queue_if_expected|write_area_map|stage_map|set_tile16|patch_map)\(\s*(?:[a-zA-Z_][a-zA-Z0-9_]*\s*,\s*)?(0x[0-9A-Fa-f]{2})\b"
)
PY_Z3ED_OW_RE = re.compile(r"overworld-set-[a-z0-9-]+[^\n]*--map\s+(0x[0-9A-Fa-f]+)")
PY_PLAN_ROOM_RE = re.compile(r"room_([0-9A-Fa-f]{2,3})\.plan\.json")
PY_Z3ED_UW_RE = re.compile(r"dungeon-[a-z0-9-]+[^\n]*--room\s+(0x[0-9A-Fa-f]+)")
PY_DICT_ROOM_RE = re.compile(r"['\"]room(?:_id)?['\"]\s*:\s*(0x[0-9A-Fa-f]+)\b")


@dataclass(frozen=True)
class Claim:
    surface: str
    resource: str       # Canonical collision key (e.g. "sram:$7EF3C3", "MainPal:0x08", "Tile16:0x0F89")
    owner: str          # Logical owner / symbol / kit / icon name
    source_file: str    # Repo-relative file path
    line: int = 0
    detail: str = ""
    start: int | None = None
    end: int | None = None
    fingerprint: str = ""
    extra: tuple[tuple[str, str], ...] = ()

    def canonical_signature(self) -> tuple[str, str, str, str]:
        return (self.surface, self.resource, self.owner, self.fingerprint or self.detail)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "surface": self.surface,
            "resource": self.resource,
            "owner": self.owner,
            "source_file": self.source_file,
        }
        if self.line:
            d["line"] = self.line
        if self.detail:
            d["detail"] = self.detail
        if self.start is not None and self.end is not None:
            d["start"] = f"0x{self.start:X}"
            d["end"] = f"0x{self.end:X}"
        if self.extra:
            d["meta"] = dict(self.extra)
        return d


@dataclass(frozen=True)
class Finding:
    severity: str        # "HARD" | "WARN" | "INFO"
    surface: str
    resource: str
    reason: str
    branch_a: str
    claim_a: Claim
    branch_b: str | None = None
    claim_b: Claim | None = None

    def sort_key(self) -> tuple[int, str, str, str, str]:
        sev_rank = {"HARD": 0, "WARN": 1, "INFO": 2}.get(self.severity, 9)
        return (sev_rank, self.surface, self.resource, self.branch_a, self.branch_b or "")

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "severity": self.severity,
            "surface": self.surface,
            "resource": self.resource,
            "reason": self.reason,
            "branch_a": self.branch_a,
            "claim_a": self.claim_a.to_dict(),
        }
        if self.branch_b is not None:
            out["branch_b"] = self.branch_b
        if self.claim_b is not None:
            out["claim_b"] = self.claim_b.to_dict()
        return out


@dataclass
class BranchTarget:
    name: str
    ref: str
    merge_base: str
    changed_files: list[str] = field(default_factory=list)
    files_after: dict[str, str] = field(default_factory=dict)
    files_before: dict[str, str] = field(default_factory=dict)
    is_dirty_worktree: bool = False
    worktree_path: str = ""
    commit_sha: str = ""


def _parse_int(tok: str) -> int | None:
    s = tok.strip()
    if not s:
        return None
    if s.startswith("$"):
        try:
            return int(s[1:], 16)
        except ValueError:
            return None
    try:
        return int(s, 0)
    except ValueError:
        return None


def snes_to_pc(address: int) -> int | None:
    bank, offset = (address >> 16) & 0xFF, address & 0xFFFF
    if bank in (0x7E, 0x7F):
        return None
    if offset < 0x8000 and not (0x40 <= (bank & 0x7F) <= 0x6F):
        return None
    return ((bank & 0x7F) << 15) | (offset & 0x7FFF)


def pc_to_snes(pc: int) -> int:
    return ((pc >> 15) << 16) | (0x8000 | (pc & 0x7FFF))


def _is_asm_path(rel: str) -> bool:
    if not rel.endswith(".asm"):
        return False
    if rel.startswith("Core/Generated/"):
        return False
    if rel == "Oracle_main.asm":
        return True
    return any(rel.startswith(d + "/") for d in ASM_SCAN_DIRS)


def _is_relevant_path(rel: str) -> bool:
    if _is_asm_path(rel):
        return True
    if rel in (
        "Config/allocation_ownership.json",
        "Data/resource_claims.json",
        "Data/graphics/source_sprite_sheets.json",
        "Data/graphics/menu_icons.json",
        "Data/dialogue/message_registry.json",
        "Scripts/Generate/menu_icon_overrides.py",
    ):
        return True
    if rel.startswith("Data/graphics/") and rel.endswith(".json"):
        return True
    if rel.startswith("Scripts/Generate/") and rel.endswith(".py"):
        return True
    if rel.startswith("Scripts/Proposals/") and rel.endswith(".py"):
        return True
    return False


def _logical_kit_id(rel_path: str) -> str:
    """Group paired generator + catalog files into one logical kit so a kit does not self-collide."""
    p = rel_path.replace("\\", "/")
    if "sky_overworld/" in p or "sky_cloud_cliffs" in p or "wind_tribe" in p or "sky_islands" in p:
        return "kit:sky_overworld"
    if "korok_cove" in p:
        return "kit:korok_cove"
    if "mt_crenel" in p or "goron_crenel" in p or "lane_a_goron" in p:
        return "kit:mt_crenel_goron"
    if "lane_b_deku" in p or "deku_swamp" in p:
        return "kit:deku_swamp"
    if "graveyard" in p:
        return "kit:graveyard"
    if "docks" in p:
        return "kit:docks"
    return f"file:{p}"


def _collect_bracket_block(lines: list[str], start_idx: int, open_ch: str) -> str:
    """Collect a balanced (...), [...], or {...} literal starting on lines[start_idx] in O(lines)."""
    close_ch = {"(": ")", "[": "]", "{": "}"}[open_ch]
    depth = 0
    buf: list[str] = []
    started = False
    for idx in range(start_idx, min(len(lines), start_idx + 250)):
        code = lines[idx].split("#", 1)[0]
        buf.append(code)
        for ch in code:
            if ch == open_ch:
                depth += 1
                started = True
            elif ch == close_ch and started:
                depth -= 1
                if depth <= 0:
                    return "\n".join(buf)
    return "\n".join(buf)


# ---------------------------------------------------------------------------
# Surface 1: SRAM $7EFxxx definitions + bitmasks
# ---------------------------------------------------------------------------
def extract_sram_claims(rel_path: str, text: str) -> list[Claim]:
    if not _is_asm_path(rel_path):
        return []
    if "$7EF" not in text and "$7ef" not in text:
        return []
    claims: list[Claim] = []
    current_sram_ctx: int | None = None
    in_base_sram: int | None = None
    base_cursor = 0

    for lineno, raw in enumerate(text.splitlines(), 1):
        code, _, comment = raw.partition(";")
        code_s = code.strip()

        if comment and ("$7EF" in comment or "$7ef" in comment) and not code_s:
            hm = SRAM_HEADER_RE.search(comment)
            if hm:
                current_sram_ctx = int(hm.group(1), 16)

        if not code_s:
            continue

        if in_base_sram is not None and BASE_OFF_RE.match(code_s):
            in_base_sram = None
            continue

        if "base" in code_s[:6].lower():
            bm = BASE_START_RE.match(code_s)
            if bm:
                addr = int(bm.group(1), 16)
                if 0x7EF000 <= addr <= 0x7EF5FF:
                    in_base_sram = addr
                    base_cursor = addr
                else:
                    in_base_sram = None
                continue

        if in_base_sram is not None:
            sm = SKIP_RE.match(code_s)
            if sm:
                lbl = (sm.group(1) or "").strip()
                sz = _parse_int(sm.group(2)) or 1
                if lbl and not lbl.endswith("End") and not lbl.startswith("FreeBlock"):
                    for off in range(max(1, sz)):
                        a = base_cursor + off
                        if 0x7EF000 <= a <= 0x7EF5FF:
                            claims.append(Claim(
                                surface="sram",
                                resource=f"sram:${a:06X}",
                                owner=lbl,
                                source_file=rel_path,
                                line=lineno,
                                detail=f"{lbl} @ ${a:06X} (base skip {sz}B)",
                                start=a,
                                end=a + 1,
                                fingerprint=f"{lbl}=${a:06X}",
                            ))
                base_cursor += max(1, sz)
                continue

        if "=" in code_s:
            if "$7EF" in code_s or "$7ef" in code_s:
                dm = SRAM_DEF_RE.match(code_s)
                if dm:
                    sym = dm.group(1)
                    addr = int(dm.group(2), 16)
                    current_sram_ctx = addr
                    if not (sym.startswith("FreeBlock") or sym.endswith("_End") or sym.endswith("End")):
                        claims.append(Claim(
                            surface="sram",
                            resource=f"sram:${addr:06X}",
                            owner=sym,
                            source_file=rel_path,
                            line=lineno,
                            detail=f"{sym} = ${addr:06X}",
                            start=addr,
                            end=addr + 1,
                            fingerprint=f"{sym}=${addr:06X}",
                        ))
                    continue

            if code_s.startswith("!") and current_sram_ctx is not None:
                cm = BIT_CONST_RE.match(code_s)
                if cm:
                    flag_name = cm.group(1)
                    val = int(cm.group(2), 16)
                    inline_addr = SRAM_HEADER_RE.search(comment) if comment else None
                    ctx_addr = int(inline_addr.group(1), 16) if inline_addr else current_sram_ctx
                    is_bit_comment = bool(comment and BIT_COMMENT_RE.search(comment))
                    is_power_of_two = val != 0 and (val & (val - 1)) == 0
                    if ctx_addr is not None and val != 0 and (is_bit_comment or (is_power_of_two and "GameState" not in flag_name)):
                        for bit in range(8):
                            if val & (1 << bit):
                                claims.append(Claim(
                                    surface="sram",
                                    resource=f"sram_bit:${ctx_addr:06X}:bit{bit}",
                                    owner=flag_name,
                                    source_file=rel_path,
                                    line=lineno,
                                    detail=f"{flag_name} = ${val:02X} on ${ctx_addr:06X} (bit {bit})",
                                    fingerprint=f"{flag_name}=${val:02X}@${ctx_addr:06X}",
                                ))
    return claims


# ---------------------------------------------------------------------------
# Surface 2: WRAM $7E/$7F definitions vs Config/allocation_ownership.json
# ---------------------------------------------------------------------------
def extract_wram_claims(rel_path: str, text: str) -> list[Claim]:
    claims: list[Claim] = []
    if rel_path == "Config/allocation_ownership.json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return []
        for c in data.get("claims", ()):
            space = c.get("space")
            if space not in ("wram", "save_buffer") or c.get("container"):
                continue
            base = c.get("base")
            size = c.get("size")
            if not isinstance(base, int) or not isinstance(size, int) or size <= 0:
                continue
            if 0x7EF000 <= base < 0x7EF500:
                continue
            binding = c.get("binding") or {}
            sym = binding.get("symbol") or c.get("id") or c.get("owner") or ""
            aliases = list(c.get("aliases") or [])
            if c.get("id") and c["id"] not in aliases:
                aliases.append(c["id"])
            claims.append(Claim(
                surface="wram",
                resource=f"wram:${base:06X}..${base + size - 1:06X}",
                owner=str(sym),
                source_file=rel_path,
                detail=f"ledger:{c.get('id')} ({c.get('owner')}) ${base:06X}..${base + size - 1:06X} ({size} B)",
                start=base,
                end=base + size,
                fingerprint=f"ledger:{c.get('id')}:${base:06X}+{size}",
                extra=(("aliases", ",".join(aliases)), ("kind", "ledger")),
            ))
        return claims

    if not _is_asm_path(rel_path):
        return []
    if "$7E" not in text and "$7F" not in text and "$7e" not in text and "$7f" not in text:
        return []

    struct_name: str | None = None
    struct_base = 0
    struct_size = 0
    struct_line = 0
    base_addr: int | None = None
    base_cursor = 0

    for lineno, raw in enumerate(text.splitlines(), 1):
        code = raw.split(";", 1)[0].strip()
        if not code:
            continue

        if struct_name is not None:
            if ENDSTRUCT_RE.match(code):
                if struct_size > 0 and not (0x7EF000 <= struct_base < 0x7EF500):
                    claims.append(Claim(
                        surface="wram",
                        resource=f"wram:${struct_base:06X}..${struct_base + struct_size - 1:06X}",
                        owner=struct_name,
                        source_file=rel_path,
                        line=struct_line,
                        detail=f"struct {struct_name} ${struct_base:06X} ({struct_size} B)",
                        start=struct_base,
                        end=struct_base + struct_size,
                        fingerprint=f"struct:{struct_name}=${struct_base:06X}+{struct_size}",
                    ))
                struct_name = None
                continue
            sm = SKIP_RE.match(code)
            if sm:
                struct_size += max(0, _parse_int(sm.group(2)) or 0)
            continue

        if "struct " in code[:8].lower():
            st = STRUCT_START_RE.match(code)
            if st:
                struct_name = st.group(1)
                struct_base = int(st.group(2), 16)
                struct_size = 0
                struct_line = lineno
                continue

        if base_addr is not None and BASE_OFF_RE.match(code):
            base_addr = None
            continue

        if "base " in code[:6].lower():
            bm = BASE_START_RE.match(code)
            if bm:
                a = int(bm.group(1), 16)
                if not (0x7EF000 <= a < 0x7EF500):
                    base_addr = a
                    base_cursor = a
                else:
                    base_addr = None
                continue

        if base_addr is not None:
            sm = SKIP_RE.match(code)
            if sm:
                lbl = (sm.group(1) or "").strip()
                sz = max(1, _parse_int(sm.group(2)) or 1)
                if lbl and not lbl.endswith("End"):
                    claims.append(Claim(
                        surface="wram",
                        resource=f"wram:${base_cursor:06X}..${base_cursor + sz - 1:06X}",
                        owner=lbl,
                        source_file=rel_path,
                        line=lineno,
                        detail=f"{lbl} @ ${base_cursor:06X} ({sz} B base block)",
                        start=base_cursor,
                        end=base_cursor + sz,
                        fingerprint=f"{lbl}=${base_cursor:06X}+{sz}",
                    ))
                base_cursor += sz
                continue

        if "=" in code and ("$7E" in code or "$7F" in code or "$7e" in code or "$7f" in code):
            wm = WRAM_DEF_RE.match(code)
            if wm:
                sym = wm.group(1)
                addr = int(wm.group(2), 16)
                if 0x7EF000 <= addr < 0x7EF500 or 0x7E2100 <= addr < 0x7E4400:
                    continue
                if sym.endswith("End") or sym.endswith("_End") or sym.endswith("_Limit"):
                    continue
                claims.append(Claim(
                    surface="wram",
                    resource=f"wram:${addr:06X}",
                    owner=sym,
                    source_file=rel_path,
                    line=lineno,
                    detail=f"{sym} = ${addr:06X}",
                    start=addr,
                    end=addr + 1,
                    fingerprint=f"{sym}=${addr:06X}",
                ))
    return claims


# ---------------------------------------------------------------------------
# Surface 3: Expanded ROM Bank org $XXYYYY spans ($20..$7F)
# ---------------------------------------------------------------------------
def extract_rom_bank_claims(rel_path: str, text: str) -> list[Claim]:
    if not _is_asm_path(rel_path):
        return []
    if "org " not in text and "ORG " not in text and "org\t" not in text:
        return []
    claims: list[Claim] = []
    lines = text.splitlines()
    cur_pc: int | None = None
    cur_line = 0
    cur_bank = 0
    cur_prot_size: int | None = None
    cur_fill_bytes = 0

    def close_span(end_pc: int, last_line: int, note: str) -> None:
        if cur_pc is None or end_pc <= cur_pc:
            return
        claims.append(Claim(
            surface="rom_bank",
            resource=f"rom:bank${cur_bank:02X}:0x{cur_pc:06X}..0x{end_pc:06X}",
            owner=rel_path,
            source_file=rel_path,
            line=cur_line,
            detail=f"Bank ${cur_bank:02X} (${pc_to_snes(cur_pc):06X}..${pc_to_snes(end_pc - 1):06X}, {end_pc - cur_pc} B) {note}",
            start=cur_pc,
            end=end_pc,
            fingerprint=f"{rel_path}:0x{cur_pc:06X}..0x{end_pc:06X}",
            extra=(("bank", f"0x{cur_bank:02X}"), ("last_line", str(last_line))),
        ))

    for lineno, raw in enumerate(lines, 1):
        code = raw.split(";", 1)[0].strip()
        if not code:
            continue
        c_low = code[:7].lower()
        if c_low.startswith("org ") or c_low.startswith("org\t"):
            m_org = ORG_HEX_RE.match(code)
            if m_org:
                if cur_pc is not None:
                    est_sz = cur_prot_size if (cur_prot_size and cur_prot_size > 0) else max(cur_fill_bytes, 0x40)
                    est_end = min((cur_bank + 1) * 0x8000, cur_pc + est_sz)
                    close_span(est_end, lineno - 1, "unbounded-est")
                    cur_pc = None
                    cur_prot_size = None
                    cur_fill_bytes = 0
                addr = int(m_org.group(1), 16)
                pc = snes_to_pc(addr)
                if pc is not None and (pc >> 15) >= 0x20:
                    cur_pc = pc
                    cur_line = lineno
                    cur_bank = pc >> 15
                    m_ps = HOOK_PROTECTED_SIZE_RE.search(raw)
                    cur_prot_size = int(m_ps.group(1)) if m_ps else None
                    cur_fill_bytes = 0
                continue

        if cur_pc is not None:
            if c_low.startswith("fill"):
                m_fill = FILL_RE.match(code)
                if m_fill:
                    w = {"fill": 1, "fillword": 2, "filllong": 3, "filldword": 4}[m_fill.group(1).lower()]
                    cnt = _parse_int(m_fill.group(2)) or 0
                    cur_fill_bytes += cnt * w
            elif c_low.startswith("assert"):
                m_end = ASSERT_PC_END_RE.match(code)
                if m_end:
                    end_addr = int(m_end.group(1), 16)
                    end_bank = (end_addr >> 16) & 0x7F
                    end_off = end_addr & 0xFFFF
                    if end_off == 0x0000 and end_bank == cur_bank + 1:
                        end_pc = end_bank * 0x8000
                    else:
                        end_pc = snes_to_pc(end_addr)
                    if end_pc is not None and end_pc > cur_pc and (end_pc - cur_pc) <= 0x10000:
                        close_span(end_pc, lineno, f"assert<=${end_addr:06X}")
                        cur_pc = None
                        cur_prot_size = None
                        cur_fill_bytes = 0

    if cur_pc is not None:
        est_sz = cur_prot_size if (cur_prot_size and cur_prot_size > 0) else max(cur_fill_bytes, 0x40)
        est_end = min((cur_bank + 1) * 0x8000, cur_pc + est_sz)
        close_span(est_end, len(lines), "eof-est")

    return claims


# ---------------------------------------------------------------------------
# Surface 4: OOSG $DF-$FE per-world sheet claims
# ---------------------------------------------------------------------------
def extract_oosg_sheet_claims(rel_path: str, text: str) -> list[Claim]:
    claims: list[Claim] = []
    if rel_path == "Data/graphics/source_sprite_sheets.json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return []
        for idx, entry in enumerate(data.get("sheets", ())):
            src = str(entry.get("source", ""))
            sha = str(entry.get("decoded_sha256") or entry.get("base_sha256") or "")
            flag = str(entry.get("flag") or "")
            if "global_sheet" in entry:
                gid = _parse_int(str(entry["global_sheet"]))
                if gid is None:
                    continue
                worlds = entry.get("worlds")
                world_list = [int(w) for w in worlds] if isinstance(worlds, list) else [-1]
                for w in world_list:
                    w_tag = f"w{w}" if w >= 0 else "global"
                    res = f"oosg:{w_tag}:0x{gid:02X}" + (f":flag={flag}" if flag else "")
                    claims.append(Claim(
                        surface="oosg_sheet",
                        resource=res,
                        owner=src,
                        source_file=rel_path,
                        line=idx + 1,
                        detail=f"sheet 0x{gid:02X} ({w_tag}) -> {src} sha={sha[:12]}",
                        fingerprint=f"{src}:{sha}",
                    ))
            elif "sprite_sheet" in entry:
                sid = _parse_int(str(entry["sprite_sheet"]))
                if sid is None:
                    continue
                claims.append(Claim(
                    surface="oosg_sheet",
                    resource=f"sprite_sheet:0x{sid:02X}",
                    owner=src,
                    source_file=rel_path,
                    line=idx + 1,
                    detail=f"sprite_sheet 0x{sid:02X} -> {src} sha={sha[:12]}",
                    fingerprint=f"{src}:{sha}",
                ))
        return claims

    if rel_path.startswith("Data/graphics/") and rel_path.endswith(".json") and "catalog" in rel_path:
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return []
        sheets = data.get("sheets")
        if isinstance(sheets, dict):
            kit = _logical_kit_id(rel_path)
            for sid_s, spec in sheets.items():
                if not isinstance(spec, dict):
                    continue
                gid = _parse_int(sid_s)
                if gid is None or not (0xDF <= gid <= 0xFE):
                    continue
                src = str(spec.get("source") or spec.get("file") or "")
                sha = str(spec.get("decoded_sha256", ""))
                worlds = spec.get("worlds")
                world_list = [int(w) for w in worlds] if isinstance(worlds, list) else [-1]
                for w in world_list:
                    w_tag = f"w{w}" if w >= 0 else "global"
                    claims.append(Claim(
                        surface="oosg_sheet",
                        resource=f"oosg:{w_tag}:0x{gid:02X}",
                        owner=src or kit,
                        source_file=rel_path,
                        detail=f"catalog sheet 0x{gid:02X} ({w_tag}) -> {src} sha={sha[:12]}",
                        fingerprint=f"{src}:{sha}",
                    ))
    return claims


# ---------------------------------------------------------------------------
# Surface 5: 2bpp Menu/HUD tile IDs
# ---------------------------------------------------------------------------
def extract_menu_hud_tile_claims(rel_path: str, text: str) -> list[Claim]:
    claims: list[Claim] = []
    if rel_path == "Data/graphics/menu_icons.json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return []
        for icon in data.get("icons", ()):
            name = str(icon.get("name", "icon"))
            src = str(icon.get("source", ""))
            for t_s in icon.get("tiles", ()):
                tid = _parse_int(str(t_s))
                if tid is not None and 0 <= tid < 0x180:
                    claims.append(Claim(
                        surface="menu_hud_tile",
                        resource=f"tile2bpp:0x{tid:03X}",
                        owner=f"icon:{name}",
                        source_file=rel_path,
                        detail=f"menu_icons.json icon '{name}' ({src}) tile 0x{tid:03X}",
                        fingerprint=f"icon:{name}:0x{tid:03X}:{src}",
                    ))
        ui = data.get("ui_tiles") or {}
        ui_src = str(ui.get("source", ""))
        for item in ui.get("tiles", ()):
            name = str(item.get("name", "ui"))
            tid = _parse_int(str(item.get("tile", "")))
            if tid is not None and 0 <= tid < 0x180:
                claims.append(Claim(
                    surface="menu_hud_tile",
                    resource=f"tile2bpp:0x{tid:03X}",
                    owner=f"ui:{name}",
                    source_file=rel_path,
                    detail=f"menu_icons.json ui_tile '{name}' ({ui_src}) tile 0x{tid:03X}",
                    fingerprint=f"ui:{name}:0x{tid:03X}",
                ))
        return claims

    if rel_path == "Scripts/Generate/menu_icon_overrides.py":
        m = PROTECTED_TILES_RE.search(text)
        if m:
            for tok in HEX_TOKEN_RE.findall(m.group(1)):
                tid = int(tok, 16)
                if 0 <= tid < 0x180:
                    claims.append(Claim(
                        surface="menu_hud_tile",
                        resource=f"tile2bpp:0x{tid:03X}",
                        owner="PROTECTED_TILES",
                        source_file=rel_path,
                        detail=f"PROTECTED_TILES reserves 2bpp tile 0x{tid:03X}",
                        fingerprint=f"protected:0x{tid:03X}",
                        extra=(("kind", "protected"),),
                    ))
        return claims

    if _is_asm_path(rel_path):
        if "$2116" not in text:
            return []
        lines = text.splitlines()
        for idx, raw in enumerate(lines):
            if "$2116" not in raw:
                continue
            code = raw.split(";", 1)[0]
            vm = VRAM_HUD_WRITE_RE.search(code)
            if not vm:
                continue
            vram_addr = int(vm.group(1), 16)
            if not (0x7000 <= vram_addr < 0x7C00) or ((vram_addr - 0x7000) & 7) != 0:
                continue
            n_tiles = 1
            window = "\n".join(lines[max(0, idx - 3): min(len(lines), idx + 5)])
            dm = DMA_SIZE_RE.search(window)
            if dm:
                dma_bytes = int(dm.group(1), 16)
                if 16 <= dma_bytes <= 256 and dma_bytes % 16 == 0:
                    n_tiles = dma_bytes // 16
            base_tid = (vram_addr - 0x7000) // 8
            for off in range(n_tiles):
                tid = base_tid + off
                if 0 <= tid < 0x180:
                    claims.append(Claim(
                        surface="menu_hud_tile",
                        resource=f"tile2bpp:0x{tid:03X}",
                        owner=f"nmi_dma:{rel_path}",
                        source_file=rel_path,
                        line=idx + 1,
                        detail=f"Dynamic NMI VRAM ${vram_addr:04X} ({n_tiles * 16} B) -> tile 0x{tid:03X}",
                        fingerprint=f"nmi_dma:{rel_path}:${vram_addr:04X}:0x{tid:03X}",
                        extra=(("kind", "dynamic_nmi"),),
                    ))
    return claims


# ---------------------------------------------------------------------------
# Surface 6: Bank $45 extended palettes & Tile16 IDs (0x0000..0x0FFF)
# ---------------------------------------------------------------------------
def _pc_to_bank45_palette(pc: int) -> tuple[str, int] | None:
    if PC_EXT_MAIN_BASE <= pc < PC_EXT_MAIN_END and (pc - PC_EXT_MAIN_BASE) % 70 == 0:
        return ("MainPal", 6 + (pc - PC_EXT_MAIN_BASE) // 70)
    if PC_EXT_AUX_BASE <= pc < PC_EXT_AUX_END and (pc - PC_EXT_AUX_BASE) % 42 == 0:
        return ("AuxPal", 0x14 + (pc - PC_EXT_AUX_BASE) // 42)
    if PC_EXT_ANIM_BASE <= pc < PC_EXT_ANIM_END and (pc - PC_EXT_ANIM_BASE) % 14 == 0:
        return ("AnimPal", 0x0E + (pc - PC_EXT_ANIM_BASE) // 14)
    if PC_EXT_PALSET_BASE <= pc < PC_EXT_PALSET_END and (pc - PC_EXT_PALSET_BASE) % 4 == 0:
        return ("PaletteSet", 0x1F + (pc - PC_EXT_PALSET_BASE) // 4)
    return None


def _extract_hex_ints_in_block(block: str) -> list[int]:
    vals: list[int] = []
    for rm in RANGE_EXPR_RE.finditer(block):
        a = int(rm.group(1), 0)
        b = int(rm.group(2), 0)
        if 0 <= a < b <= 0x1000 and (b - a) <= 256:
            vals.extend(range(a, b))
    cleaned = RANGE_EXPR_RE.sub("", block)
    for tok in HEX_TOKEN_RE.findall(cleaned):
        v = int(tok, 16)
        if 0 <= v <= 0x0FFF:
            vals.append(v)
    return vals


def extract_bank45_palette_tile16_claims(rel_path: str, text: str) -> list[Claim]:
    claims: list[Claim] = []
    kit = _logical_kit_id(rel_path)

    # 1. ASM Bank $45 Aux overrides (Overworld/aux_palette_extension.asm)
    if rel_path == "Overworld/aux_palette_extension.asm":
        for lineno, raw in enumerate(text.splitlines(), 1):
            code = raw.split(";", 1)[0].strip()
            m = AUX_ASM_DEF_RE.match(code)
            if m:
                aid = int(m.group(1), 16)
                if 0x14 <= aid < 0x34:
                    claims.append(Claim(
                        surface="bank45_palette_tile16",
                        resource=f"AuxPal:0x{aid:02X}",
                        owner="kit:sky_overworld",
                        source_file=rel_path,
                        line=lineno,
                        detail=f"ASM override AuxPal {aid} (0x{aid:02X}) via {code}",
                        fingerprint=f"kit:sky_overworld:AuxPal:0x{aid:02X}",
                    ))
        return claims

    # 2. Data/graphics/**/*.json catalogs
    if rel_path.startswith("Data/graphics/") and rel_path.endswith(".json"):
        if rel_path in (
            "Data/graphics/source_sprite_sheets.json",
            "Data/graphics/menu_icons.json",
            "Data/graphics/palette_catalog.json",
            # Legacy pre-unification Wind Tribe catalog (superseded by sky_cloud_cliffs_catalog.json)
            "Data/graphics/sky_overworld/wind_tribe_tile16_catalog.json",
        ):
            return []
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return []
        if not isinstance(data, dict):
            return []

        seen_res: set[str] = set()

        def add_pal(kind: str, pid: int, detail: str) -> None:
            res = f"{kind}:0x{pid:02X}"
            if res in seen_res:
                return
            seen_res.add(res)
            claims.append(Claim(
                surface="bank45_palette_tile16",
                resource=res,
                owner=kit,
                source_file=rel_path,
                detail=detail,
                fingerprint=f"{kit}:{res}",
            ))

        psets = data.get("palette_sets")
        if isinstance(psets, dict):
            for ps_key, spec in psets.items():
                if not isinstance(spec, dict):
                    continue
                ps_id = _parse_int(ps_key)
                if ps_id is not None:
                    add_pal("PaletteSet", ps_id, f"catalog palette_set 0x{ps_id:02X}")
                for field_name in ("aux1", "aux2"):
                    if field_name in spec:
                        aid = _parse_int(str(spec[field_name]))
                        if aid is not None and aid >= 0x14:
                            add_pal("AuxPal", aid, f"catalog palette_sets[{ps_key}].{field_name} = AuxPal {aid} (0x{aid:02X})")
                if "anim" in spec:
                    anid = _parse_int(str(spec["anim"]))
                    if anid is not None and anid >= 0x0E:
                        add_pal("AnimPal", anid, f"catalog palette_sets[{ps_key}].anim = AnimPal {anid} (0x{anid:02X})")

        dsp = data.get("dual_state_palettes")
        if isinstance(dsp, dict):
            for area_k, states in dsp.items():
                if not isinstance(states, dict):
                    continue
                for st_name, st_spec in states.items():
                    if not isinstance(st_spec, dict):
                        continue
                    if "palette_set" in st_spec:
                        ps_id = _parse_int(str(st_spec["palette_set"]))
                        if ps_id is not None:
                            add_pal("PaletteSet", ps_id, f"dual_state[{area_k}].{st_name} palette_set 0x{ps_id:02X}")
                    for fk in ("aux1", "aux2", "asm_override_aux1", "asm_override_aux2"):
                        if fk in st_spec:
                            aid = _parse_int(str(st_spec[fk]))
                            if aid is not None and aid >= 0x14:
                                add_pal("AuxPal", aid, f"dual_state[{area_k}].{st_name}.{fk} = AuxPal {aid} (0x{aid:02X})")

        for section_key in ("map_bindings", "areas", "maps"):
            mb = data.get(section_key)
            if isinstance(mb, dict):
                for map_k, spec in mb.items():
                    if not isinstance(spec, dict):
                        continue
                    if "main_palette" in spec:
                        mp = _parse_int(str(spec["main_palette"]))
                        if mp is not None and mp >= 6:
                            add_pal("MainPal", mp, f"{section_key}[{map_k}].main_palette = MainPal {mp} (0x{mp:02X})")
                    if "palette_set" in spec:
                        ps_id = _parse_int(str(spec["palette_set"]))
                        if ps_id is not None:
                            add_pal("PaletteSet", ps_id, f"{section_key}[{map_k}].palette_set = 0x{ps_id:02X}")

        for pk in ("main_palettes", "aux_palettes", "anim_palettes", "palettes"):
            pblk = data.get(pk)
            if isinstance(pblk, dict):
                for pname, spec in pblk.items():
                    if not isinstance(spec, dict):
                        continue
                    for pck in ("pc", "target_pc", "rom_pc"):
                        if pck in spec:
                            pc_val = _parse_int(str(spec[pck]))
                            if pc_val is not None:
                                parsed = _pc_to_bank45_palette(pc_val)
                                if parsed is not None:
                                    add_pal(parsed[0], parsed[1], f"{pk}.{pname} @ PC 0x{pc_val:06X}")
                    if "slot" in spec or "id" in spec:
                        sid = _parse_int(str(spec.get("slot", spec.get("id", ""))))
                        if sid is not None:
                            if "main" in pk or pname.startswith("main"):
                                if sid >= 6:
                                    add_pal("MainPal", sid, f"{pk}.{pname} MainPal {sid} (0x{sid:02X})")
                            elif "aux" in pk or pname.startswith("aux"):
                                if sid >= 0x14:
                                    add_pal("AuxPal", sid, f"{pk}.{pname} AuxPal {sid} (0x{sid:02X})")
                            elif "anim" in pk or pname.startswith("anim"):
                                if sid >= 0x0E:
                                    add_pal("AnimPal", sid, f"{pk}.{pname} AnimPal {sid} (0x{sid:02X})")

        def walk_tile16(obj: Any, path_key: str) -> None:
            if isinstance(obj, dict):
                if "id" in obj and any(k in obj for k in ("quads", "tiles", "chars", "tile8s", "global_words", "name")):
                    tid = _parse_int(str(obj["id"]))
                    if tid is not None and 0 <= tid <= 0x0FFF and any(k in path_key.lower() for k in ("tile16", "tiles", "custom")):
                        res = f"Tile16:0x{tid:04X}"
                        if res not in seen_res:
                            seen_res.add(res)
                            claims.append(Claim(
                                surface="bank45_palette_tile16",
                                resource=res,
                                owner=kit,
                                source_file=rel_path,
                                detail=f"catalog {path_key} Tile16 0x{tid:04X} ({obj.get('name', '')})",
                                fingerprint=f"{kit}:{res}",
                            ))
                for k, v in obj.items():
                    kl = str(k).lower()
                    if any(skip in kl for skip in ("locked_boundaries", "sanctuary_native", "preserved", "existing", "reference")):
                        continue
                    walk_tile16(v, f"{path_key}.{k}" if path_key else str(k))
            elif isinstance(obj, list):
                for elem in obj:
                    walk_tile16(elem, path_key)

        walk_tile16(data, "")
        return claims

    # 3. Python generators & stagers (Scripts/Generate/*.py, Scripts/Proposals/*.py)
    if (rel_path.startswith("Scripts/Generate/") or rel_path.startswith("Scripts/Proposals/")) and rel_path.endswith(".py"):
        if "PAL" not in text and "TILE16" not in text and "T16_" not in text and "0x22F" not in text and "0x22f" not in text:
            return []
        lines = text.splitlines()
        seen_py: set[str] = set()

        def add_py(res: str, lineno: int, detail: str) -> None:
            if res in seen_py:
                return
            seen_py.add(res)
            claims.append(Claim(
                surface="bank45_palette_tile16",
                resource=res,
                owner=kit,
                source_file=rel_path,
                line=lineno,
                detail=detail,
                fingerprint=f"{kit}:{res}",
            ))

        writes_tile16 = bool(PY_TILE16_WRITER_RE.search(text))

        for idx, raw in enumerate(lines):
            lineno = idx + 1
            code, _, comment = raw.partition("#")
            code_s = code.strip()
            if not code_s:
                continue
            if comment and PRESERVED_COMMENT_RE.search(comment):
                continue

            if "PAL" in code_s:
                m_mp = PY_MAIN_PAL_RE.match(code_s)
                if m_mp:
                    val = int(m_mp.group(2), 0)
                    if 6 <= val < 0x16 or (val < 6 and comment and re.search(r"MainPal\s+\d+|unused|private|write", comment, re.IGNORECASE)):
                        add_py(f"MainPal:0x{val:02X}", lineno, f"{m_mp.group(1)} = MainPal {val} (0x{val:02X})")
                m_aux = PY_AUX_PAL_RE.match(code_s)
                if m_aux:
                    val = int(m_aux.group(2), 0)
                    if 0x14 <= val < 0x34:
                        add_py(f"AuxPal:0x{val:02X}", lineno, f"{m_aux.group(1)} = AuxPal {val} (0x{val:02X})")
                m_anim = PY_ANIM_PAL_RE.match(code_s)
                if m_anim:
                    val = int(m_anim.group(2), 0)
                    if 0x0E <= val < 0x1E:
                        add_py(f"AnimPal:0x{val:02X}", lineno, f"{m_anim.group(1)} = AnimPal {val} (0x{val:02X})")
                m_ps = PY_PSET_RE.match(code_s)
                if m_ps:
                    val = int(m_ps.group(2), 0)
                    if 0 <= val < 0x57:
                        add_py(f"PaletteSet:0x{val:02X}", lineno, f"{m_ps.group(1)} = PaletteSet 0x{val:02X}")

            if "0x22F" in code_s or "0x22f" in code_s:
                for pm in PY_BANK45_PC_RE.finditer(code_s):
                    pc_val = int(pm.group(1), 16)
                    if pc_val in (PC_EXT_MAIN_BASE, PC_EXT_AUX_BASE, PC_EXT_ANIM_BASE, PC_EXT_PALSET_BASE):
                        continue
                    parsed = _pc_to_bank45_palette(pc_val)
                    if parsed is not None:
                        add_py(f"{parsed[0]}:0x{parsed[1]:02X}", lineno, f"Bank $45 PC 0x{pc_val:06X} ({parsed[0]} {parsed[1]})")

            if writes_tile16 and code_s.startswith("T16_"):
                m_t16 = PY_T16_CONST_RE.match(code_s)
                if m_t16:
                    tid = int(m_t16.group(2), 16)
                    if 0 <= tid <= 0x0FFF:
                        add_py(f"Tile16:0x{tid:04X}", lineno, f"{m_t16.group(1)} = Tile16 0x{tid:04X}")

            if "TILE16" in code_s and "=" in code_s:
                m_list = PY_TILE16_LIST_START_RE.match(code_s)
                if m_list:
                    name = m_list.group(1)
                    # Skip candidate free pools (e.g. SAFE_FREE_TILE16_POOL) whose actual allocations live in a JSON catalog
                    if name.endswith("_POOL") or "POOL" in name:
                        continue
                    block = _collect_bracket_block(lines, idx, m_list.group(2))
                    for tid in _extract_hex_ints_in_block(block):
                        add_py(f"Tile16:0x{tid:04X}", lineno, f"{name} claims Tile16 0x{tid:04X}")

    return claims


# ---------------------------------------------------------------------------
# Surface 7: Expanded Message IDs (Data/dialogue/message_registry.json & *.asm)
# ---------------------------------------------------------------------------
def extract_message_id_claims(rel_path: str, text: str) -> list[Claim]:
    claims: list[Claim] = []
    if rel_path == "Data/dialogue/message_registry.json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return []
        next_id = _parse_int(str(data.get("next_append_id", "")))
        if next_id is not None:
            claims.append(Claim(
                surface="message_id",
                resource="message_registry:next_append_id",
                owner=f"0x{next_id:03X}",
                source_file=rel_path,
                detail=f"next_append_id = 0x{next_id:03X}",
                fingerprint=f"next_append_id:0x{next_id:03X}",
            ))
        for idx, rng in enumerate(data.get("ranges", ())):
            s = _parse_int(str(rng.get("start", "")))
            e = _parse_int(str(rng.get("end", "")))
            if s is None or e is None or e < s:
                continue
            owner = str(rng.get("owner", f"range_{idx}"))
            status = str(rng.get("status", "occupied"))
            purpose = str(rng.get("purpose", ""))
            for mid in range(s, e + 1):
                claims.append(Claim(
                    surface="message_id",
                    resource=f"msg:0x{mid:03X}",
                    owner=owner,
                    source_file=rel_path,
                    line=idx + 1,
                    detail=f"msg 0x{mid:03X} owner={owner} status={status} ({purpose[:60]})",
                    fingerprint=f"msg:0x{mid:03X}:{owner}:{status}",
                    extra=(("status", status),),
                ))
        return claims

    if _is_asm_path(rel_path):
        if "Msg" not in text and "Message" not in text and "Dlg" not in text and "msg" not in text:
            return []
        for lineno, raw in enumerate(text.splitlines(), 1):
            if "!" not in raw or "=" not in raw:
                continue
            code = raw.split(";", 1)[0].strip()
            m = MSG_CONST_RE.match(code)
            if m:
                sym = m.group(1)
                mid = int(m.group(2), 16)
                if 0x18D <= mid <= 0x3FF:
                    claims.append(Claim(
                        surface="message_id",
                        resource=f"msg:0x{mid:03X}",
                        owner=sym,
                        source_file=rel_path,
                        line=lineno,
                        detail=f"ASM message constant {sym} = $0{mid:03X}",
                        fingerprint=f"asm_msg:{sym}:0x{mid:03X}",
                    ))
    return claims


# ---------------------------------------------------------------------------
# Surface 8: OW Map & UW Room stager targets (Scripts/Proposals/*.py)
# ---------------------------------------------------------------------------
def extract_stager_target_claims(rel_path: str, text: str) -> list[Claim]:
    if not (rel_path.startswith("Scripts/Proposals/") and rel_path.endswith(".py")):
        return []
    if Path(rel_path).name == "recipe_status.py":
        return []

    claims: list[Claim] = []
    seen: set[str] = set()
    sha_m = PY_BASE_SHA_RE.search(text)
    base_sha = sha_m.group(1)[:12] if sha_m else ""

    def add_target(res: str, detail: str, lineno: int = 0) -> None:
        if res in seen:
            return
        seen.add(res)
        extra: list[tuple[str, str]] = []
        if base_sha:
            extra.append(("expected_base_sha", base_sha))
        claims.append(Claim(
            surface="stager_target",
            resource=res,
            owner=rel_path,
            source_file=rel_path,
            line=lineno,
            detail=detail + (f" [base={base_sha}]" if base_sha else ""),
            fingerprint=f"{rel_path}:{res}:{base_sha}",
            extra=tuple(extra),
        ))

    lines = text.splitlines()
    for idx, raw in enumerate(lines):
        lineno = idx + 1
        code = raw.split("#", 1)[0].strip()
        if not code:
            continue

        if "=" in code:
            mm = PY_MAP_LIST_START_RE.match(code)
            if mm:
                block = _collect_bracket_block(lines, idx, mm.group(2))
                for tok in HEX_TOKEN_RE.findall(block):
                    mid = int(tok, 16)
                    if 0x00 <= mid <= 0xBF:
                        add_target(f"ow_map:0x{mid:02X}", f"{mm.group(1)} targets OW Map 0x{mid:02X}", lineno)
                continue

            if PY_MOSAIC_START_RE.match(code):
                block = _collect_bracket_block(lines, idx, "{")
                for km in PY_MOSAIC_KEY_RE.finditer(block):
                    mid = int(km.group(1), 16)
                    if 0x00 <= mid <= 0xBF:
                        add_target(f"ow_map:0x{mid:02X}", f"MOSAIC_STAGE_RULES targets OW Map 0x{mid:02X}", lineno)
                continue

            rm = PY_ROOM_LIST_START_RE.match(code)
            if rm:
                block = _collect_bracket_block(lines, idx, rm.group(2))
                for tok in HEX_TOKEN_RE.findall(block):
                    rid = int(tok, 16)
                    if 0x000 <= rid <= 0x13F:
                        add_target(f"uw_room:0x{rid:03X}", f"{rm.group(1)} targets UW Room 0x{rid:03X}", lineno)
                continue

            rid_m = PY_ROOM_ID_RE.match(code)
            if rid_m:
                rid = int(rid_m.group(2), 16)
                if 0x000 <= rid <= 0x13F:
                    add_target(f"uw_room:0x{rid:03X}", f"{rid_m.group(1)} targets UW Room 0x{rid:03X}", lineno)
                continue

        if "(" in code:
            for cm in PY_OW_CALL_RE.finditer(code):
                mid = int(cm.group(1), 16)
                if 0x00 <= mid <= 0xBF:
                    add_target(f"ow_map:0x{mid:02X}", f"mutates OW Map 0x{mid:02X}", lineno)
        if "overworld-set-" in code:
            for cm in PY_Z3ED_OW_RE.finditer(code):
                mid = int(cm.group(1), 16)
                if 0x00 <= mid <= 0xBF:
                    add_target(f"ow_map:0x{mid:02X}", f"z3ed overworld-set mutates OW Map 0x{mid:02X}", lineno)
        if ".plan.json" in code:
            for pm in PY_PLAN_ROOM_RE.finditer(code):
                rid = int(pm.group(1), 16)
                if 0x000 <= rid <= 0x13F:
                    add_target(f"uw_room:0x{rid:03X}", f"stages plan room_{pm.group(1)}.plan.json (UW Room 0x{rid:03X})", lineno)
        if "dungeon-" in code:
            for dm in PY_Z3ED_UW_RE.finditer(code):
                rid = int(dm.group(1), 16)
                if 0x000 <= rid <= 0x13F:
                    add_target(f"uw_room:0x{rid:03X}", f"z3ed dungeon cmd mutates UW Room 0x{rid:03X}", lineno)
        if "room" in code and ":" in code:
            for cm in PY_DICT_ROOM_RE.finditer(code):
                rid = int(cm.group(1), 16)
                if 0x000 <= rid <= 0x13F:
                    add_target(f"uw_room:0x{rid:03X}", f"stages UW Room 0x{rid:03X} entry", lineno)

    return claims


def extract_resource_claims_json(rel_path: str, text: str) -> list[Claim]:
    """Parse explicit cross-swarm resource reservations from Data/resource_claims.json."""
    if rel_path != "Data/resource_claims.json":
        return []
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return []
    raw_claims = data.get("claims") if isinstance(data, dict) else None
    if not isinstance(raw_claims, list):
        return []

    out: list[Claim] = []
    for idx, entry in enumerate(raw_claims, 1):
        if not isinstance(entry, dict):
            continue
        surface = str(entry.get("surface") or "").strip()
        resource = str(entry.get("resource") or "").strip()
        owner = str(entry.get("owner") or entry.get("id") or "").strip()
        if not surface or not resource or not owner:
            continue
        start = _parse_int(str(entry["start"])) if entry.get("start") is not None else None
        end = _parse_int(str(entry["end"])) if entry.get("end") is not None else None
        allowed = entry.get("allowed_branches") or []
        allowed_csv = ",".join(str(x).strip() for x in allowed if str(x).strip())
        aliases = entry.get("aliases") or []
        alias_csv = ",".join(str(x).strip() for x in aliases if str(x).strip())
        mode = str(entry.get("mode") or "exclusive").strip() or "exclusive"
        detail = str(entry.get("label") or f"reserved {resource} -> {owner}").strip()
        extra_items: list[tuple[str, str]] = [
            ("kind", "reservation"),
            ("mode", mode),
        ]
        if allowed_csv:
            extra_items.append(("allowed_branches", allowed_csv))
        if alias_csv:
            extra_items.append(("aliases", alias_csv))
        out.append(Claim(
            surface=surface,
            resource=resource,
            owner=owner,
            source_file=rel_path,
            line=idx,
            detail=detail,
            start=start,
            end=end,
            fingerprint=f"reservation:{mode}:{allowed_csv}",
            extra=tuple(extra_items),
        ))
    return out


def extract_all_claims_for_file(rel_path: str, text: str) -> list[Claim]:
    out: list[Claim] = []
    if rel_path.endswith(".asm"):
        out.extend(extract_sram_claims(rel_path, text))
        out.extend(extract_wram_claims(rel_path, text))
        out.extend(extract_rom_bank_claims(rel_path, text))
        out.extend(extract_menu_hud_tile_claims(rel_path, text))
        if rel_path == "Overworld/aux_palette_extension.asm":
            out.extend(extract_bank45_palette_tile16_claims(rel_path, text))
        out.extend(extract_message_id_claims(rel_path, text))
    elif rel_path.endswith(".json"):
        if rel_path == "Config/allocation_ownership.json":
            out.extend(extract_wram_claims(rel_path, text))
        elif rel_path == "Data/resource_claims.json":
            out.extend(extract_resource_claims_json(rel_path, text))
        elif rel_path == "Data/graphics/source_sprite_sheets.json":
            out.extend(extract_oosg_sheet_claims(rel_path, text))
        elif rel_path == "Data/graphics/menu_icons.json":
            out.extend(extract_menu_hud_tile_claims(rel_path, text))
        elif rel_path == "Data/dialogue/message_registry.json":
            out.extend(extract_message_id_claims(rel_path, text))
        elif rel_path.startswith("Data/graphics/"):
            out.extend(extract_oosg_sheet_claims(rel_path, text))
            out.extend(extract_bank45_palette_tile16_claims(rel_path, text))
    elif rel_path.endswith(".py"):
        if rel_path == "Scripts/Generate/menu_icon_overrides.py":
            out.extend(extract_menu_hud_tile_claims(rel_path, text))
        out.extend(extract_bank45_palette_tile16_claims(rel_path, text))
        out.extend(extract_stager_target_claims(rel_path, text))
    return out


def compute_branch_delta_claims(
    target: BranchTarget,
    *,
    cache: dict[tuple[str, int, int], list[Claim]] | None = None,
) -> list[Claim]:
    """Return ONLY claims introduced or modified by this branch relative to its merge-base."""
    def cached_extract(rel: str, txt: str) -> list[Claim]:
        if cache is None:
            return extract_all_claims_for_file(rel, txt)
        key = (rel, len(txt), hash(txt))
        hit = cache.get(key)
        if hit is None:
            hit = extract_all_claims_for_file(rel, txt)
            cache[key] = hit
        return hit

    delta: list[Claim] = []
    for rel in sorted(target.files_after):
        after_claims = cached_extract(rel, target.files_after[rel])
        if rel not in target.files_before:
            delta.extend(after_claims)
            continue
        before_sigs = {c.canonical_signature() for c in cached_extract(rel, target.files_before[rel])}
        for c in after_claims:
            if c.canonical_signature() not in before_sigs:
                delta.append(c)
    return delta


def _ranges_overlap(s1: int, e1: int, s2: int, e2: int) -> bool:
    return s1 < e2 and s2 < e1


def _in_allowlisted_container(start_pc: int, end_pc: int) -> bool:
    return any(cs <= start_pc and end_pc <= ce for cs, ce in ALLOWLISTED_BASE_CONTAINERS)


def _aliases_match(claim_a: Claim, claim_b: Claim) -> bool:
    if claim_a.owner == claim_b.owner:
        return True
    meta_a = dict(claim_a.extra)
    meta_b = dict(claim_b.extra)
    set_a = {claim_a.owner} | {x for x in meta_a.get("aliases", "").split(",") if x}
    set_b = {claim_b.owner} | {x for x in meta_b.get("aliases", "").split(",") if x}
    return bool(set_a & set_b)


def analyze_claims(
    base_name: str,
    base_claims: list[Claim],
    branch_claims_map: dict[str, list[Claim]],
    *,
    audit_base_kits: bool = False,
) -> list[Finding]:
    """Compare all branch delta claims against each other and against base across all 8 surfaces."""
    findings: list[Finding] = []
    seen_finding_keys: set[tuple[str, str, str, str, str]] = set()

    def add_finding(
        severity: str,
        surface: str,
        resource: str,
        reason: str,
        branch_a: str,
        claim_a: Claim,
        branch_b: str | None = None,
        claim_b: Claim | None = None,
    ) -> None:
        pair_a, pair_b = branch_a, branch_b or ""
        if pair_b and pair_a > pair_b:
            pair_a, pair_b = pair_b, pair_a
            claim_a, claim_b = claim_b, claim_a  # type: ignore[assignment]
            branch_a, branch_b = pair_a, pair_b
        key = (severity, surface, resource, pair_a, pair_b)
        if key in seen_finding_keys:
            return
        seen_finding_keys.add(key)
        findings.append(Finding(
            severity=severity,
            surface=surface,
            resource=resource,
            reason=reason,
            branch_a=branch_a,
            claim_a=claim_a,
            branch_b=branch_b,
            claim_b=claim_b,
        ))

    base_by_surface: dict[str, list[Claim]] = defaultdict(list)
    base_by_key: dict[tuple[str, str], list[Claim]] = defaultdict(list)
    base_reservations: list[Claim] = []
    for bc in base_claims:
        base_by_surface[bc.surface].append(bc)
        base_by_key[(bc.surface, bc.resource)].append(bc)
        if dict(bc.extra).get("kind") == "reservation":
            base_reservations.append(bc)

    def _branch_allowed_by_reservation(branch_name: str, claim: Claim, resv: Claim) -> bool:
        b_clean = branch_name[:-8] if branch_name.endswith(" [dirty]") else branch_name
        meta = dict(resv.extra)
        allowed = {x.strip() for x in meta.get("allowed_branches", "").split(",") if x.strip()}
        if b_clean in allowed or b_clean == resv.owner:
            return True
        if meta.get("mode") == "shared_contract" and _aliases_match(claim, resv):
            return True
        return False

    branches = sorted(branch_claims_map.keys())

    # 1. Per-branch checks against BASE and static invariants
    for b in branches:
        b_claims = branch_claims_map[b]
        b_ledger_wram = [
            c for c in b_claims
            if c.surface == "wram" and dict(c.extra).get("kind") == "ledger"
        ]
        for c in b_claims:
            # Explicit Data/resource_claims.json reservation guard across all surfaces
            for resv in base_reservations:
                if resv.surface != c.surface:
                    continue
                if dict(c.extra).get("kind") == "reservation":
                    continue
                matches_res = (c.resource == resv.resource)
                if not matches_res and c.start is not None and c.end is not None and resv.start is not None and resv.end is not None:
                    matches_res = _ranges_overlap(c.start, c.end, resv.start, resv.end)
                if matches_res and not _branch_allowed_by_reservation(b, c, resv):
                    add_finding(
                        "HARD", c.surface, resv.resource,
                        f"Branch claims reserved resource '{resv.resource}' owned by '{resv.owner}' ({resv.detail})",
                        b, c, base_name, resv,
                    )

            if c.surface == "sram":
                for bc in base_by_key.get(("sram", c.resource), ()):
                    if bc.owner != c.owner and bc.source_file != c.source_file:
                        add_finding(
                            "HARD", "sram", c.resource,
                            f"Branch SRAM claim '{c.owner}' collides with {base_name} owner '{bc.owner}'",
                            b, c, base_name, bc,
                        )
                    elif bc.owner != c.owner and c.resource.startswith("sram_bit:"):
                        add_finding(
                            "HARD", "sram", c.resource,
                            f"Branch SRAM bitmask '{c.owner}' collides with {base_name} bit '{bc.owner}'",
                            b, c, base_name, bc,
                        )

            elif c.surface == "wram":
                if dict(c.extra).get("kind") == "ledger" or c.start is None or c.end is None:
                    continue
                for bc in base_by_surface.get("wram", ()):
                    if dict(bc.extra).get("kind") != "ledger" or bc.start is None or bc.end is None:
                        continue
                    if _ranges_overlap(c.start, c.end, bc.start, bc.end) and not _aliases_match(c, bc):
                        if any(
                            lc.start is not None and lc.end is not None
                            and _ranges_overlap(c.start, c.end, lc.start, lc.end)
                            and _aliases_match(c, lc)
                            for lc in b_ledger_wram
                        ):
                            continue
                        add_finding(
                            "HARD", "wram", f"wram:${max(c.start, bc.start):06X}",
                            f"Branch WRAM '{c.owner}' overlaps {base_name} allocation_ownership.json claim '{bc.owner}'",
                            b, c, base_name, bc,
                        )

            elif c.surface == "rom_bank":
                if c.start is None or c.end is None:
                    continue
                bank = c.start >> 15
                if bank in TIGHT_PRESSURE_BANKS:
                    add_finding(
                        "WARN", "rom_bank", f"bank:${bank:02X}",
                        f"Branch adds/modifies org emission in tight-pressure Bank ${bank:02X} ({c.source_file}:{c.line})",
                        b, c,
                    )
                for ps, pe, pdesc, allowed_srcs in PROTECTED_ROM_SPANS:
                    if _ranges_overlap(c.start, c.end, ps, pe) and c.source_file not in allowed_srcs:
                        add_finding(
                            "HARD", "rom_bank", f"rom:0x{max(c.start, ps):06X}",
                            f"Branch writes into protected {pdesc} ({c.source_file}:{c.line})",
                            b, c,
                        )

            elif c.surface == "menu_hud_tile":
                if dict(c.extra).get("kind", "") == "protected":
                    continue
                for bc in base_by_key.get(("menu_hud_tile", c.resource), ()):
                    b_kind = dict(bc.extra).get("kind", "")
                    if b_kind == "protected":
                        add_finding(
                            "HARD", "menu_hud_tile", c.resource,
                            f"Branch claims {c.resource} ({c.owner}), which is in {base_name} PROTECTED_TILES",
                            b, c, base_name, bc,
                        )
                    elif b_kind == "dynamic_nmi" and bc.owner != c.owner:
                        add_finding(
                            "HARD", "menu_hud_tile", c.resource,
                            f"Branch claims {c.resource} ({c.owner}), colliding with {base_name} dynamic NMI slot ({bc.owner})",
                            b, c, base_name, bc,
                        )
                    elif bc.owner != c.owner and bc.source_file != c.source_file:
                        add_finding(
                            "HARD", "menu_hud_tile", c.resource,
                            f"Branch claims {c.resource} ({c.owner}), colliding with {base_name} '{bc.owner}'",
                            b, c, base_name, bc,
                        )

            elif c.surface == "bank45_palette_tile16":
                for bc in base_by_key.get(("bank45_palette_tile16", c.resource), ()):
                    if bc.owner != c.owner:
                        add_finding(
                            "HARD", "bank45_palette_tile16", c.resource,
                            f"Branch {c.owner} claims {c.resource}, colliding with {base_name} {bc.owner}",
                            b, c, base_name, bc,
                        )

            elif c.surface == "message_id":
                if c.resource == "message_registry:next_append_id":
                    continue
                is_asm_ref = c.source_file.endswith(".asm")
                for bc in base_by_key.get(("message_id", c.resource), ()):
                    st = dict(bc.extra).get("status", "")
                    if is_asm_ref and bc.owner == "legacy-expanded":
                        # ASM naming an existing legacy-expanded ($18D-$1BB) NPC message slot is a reference, not a new allocation.
                        continue
                    if bc.owner != c.owner and st in ("occupied", "reservation-disputed"):
                        add_finding(
                            "HARD", "message_id", c.resource,
                            f"Branch claims {c.resource} ({c.owner}), which is '{st}' by '{bc.owner}' on {base_name}",
                            b, c, base_name, bc,
                        )

    # 2. Cross-branch pairwise checks across keyed surfaces
    keyed_surfaces = (
        "sram",
        "oosg_sheet",
        "menu_hud_tile",
        "bank45_palette_tile16",
        "message_id",
        "stager_target",
    )
    by_surface_key: dict[tuple[str, str], list[tuple[str, Claim]]] = defaultdict(list)
    for b in branches:
        for c in branch_claims_map[b]:
            if c.surface in keyed_surfaces:
                by_surface_key[(c.surface, c.resource)].append((b, c))

    for (surface, resource), items in sorted(by_surface_key.items()):
        if len(items) < 2:
            continue
        for i in range(len(items)):
            ba, ca = items[i]
            for j in range(i + 1, len(items)):
                bb, cb = items[j]
                if ba == bb:
                    continue
                if ca.canonical_signature() == cb.canonical_signature():
                    continue
                if surface == "menu_hud_tile":
                    if dict(ca.extra).get("kind") == "protected" and dict(cb.extra).get("kind") == "protected":
                        continue
                if surface == "message_id" and resource == "message_registry:next_append_id":
                    add_finding(
                        "HARD", surface, resource,
                        f"Concurrent message_registry next_append_id updates ({ca.owner} vs {cb.owner})",
                        ba, ca, bb, cb,
                    )
                    continue
                if surface == "stager_target":
                    sha_a = dict(ca.extra).get("expected_base_sha", "")
                    sha_b = dict(cb.extra).get("expected_base_sha", "")
                    order_note = (
                        f" (base SHA mismatch: {sha_a} vs {sha_b})"
                        if (sha_a and sha_b and sha_a != sha_b)
                        else ""
                    )
                    add_finding(
                        "HARD", surface, resource,
                        f"Shared stager mutation target {resource} across {ca.source_file} and {cb.source_file}{order_note}",
                        ba, ca, bb, cb,
                    )
                    continue
                if surface == "bank45_palette_tile16" and ca.owner == cb.owner:
                    continue
                if surface == "oosg_sheet" and ca.fingerprint == cb.fingerprint:
                    continue
                add_finding(
                    "HARD", surface, resource,
                    f"Cross-branch {surface} collision on {resource}: '{ca.owner}' vs '{cb.owner}'",
                    ba, ca, bb, cb,
                )

    # 3. Cross-branch range-overlap surfaces: wram, rom_bank
    for surface in ("wram", "rom_bank"):
        entries: list[tuple[str, Claim]] = []
        for b in branches:
            for c in branch_claims_map[b]:
                if c.surface == surface and c.start is not None and c.end is not None:
                    entries.append((b, c))
        entries.sort(key=lambda item: (item[1].start or 0, item[1].end or 0, item[0]))
        for i in range(len(entries)):
            ba, ca = entries[i]
            assert ca.start is not None and ca.end is not None
            for j in range(i + 1, len(entries)):
                bb, cb = entries[j]
                assert cb.start is not None and cb.end is not None
                if cb.start >= ca.end:
                    break
                if ba == bb or ca.canonical_signature() == cb.canonical_signature():
                    continue
                if surface == "wram":
                    if _aliases_match(ca, cb):
                        continue
                    ov = max(ca.start, cb.start)
                    add_finding(
                        "HARD", "wram", f"wram:${ov:06X}",
                        f"Cross-branch WRAM overlap at ${ov:06X}: '{ca.owner}' vs '{cb.owner}'",
                        ba, ca, bb, cb,
                    )
                else:
                    if ca.source_file == cb.source_file and ca.start == cb.start and ca.end == cb.end:
                        continue
                    if _in_allowlisted_container(ca.start, ca.end) and _in_allowlisted_container(cb.start, cb.end):
                        if ca.start != cb.start:
                            continue
                    ov_s = max(ca.start, cb.start)
                    ov_e = min(ca.end, cb.end)
                    bank = ov_s >> 15
                    add_finding(
                        "HARD", "rom_bank", f"rom:bank${bank:02X}:${pc_to_snes(ov_s):06X}",
                        f"Cross-branch Bank ${bank:02X} org overlap (PC 0x{ov_s:06X}..0x{ov_e:06X}, {ov_e - ov_s} B): "
                        f"{ca.source_file}:{ca.line} vs {cb.source_file}:{cb.line}",
                        ba, ca, bb, cb,
                    )

    # 4. Optional intra-base cross-kit audit (catches already-merged cross-kit Bank $45 / Tile16 collisions like 0x09D9..0x09DE)
    if audit_base_kits:
        base_kits_by_res: dict[str, list[Claim]] = defaultdict(list)
        for bc in base_by_surface.get("bank45_palette_tile16", ()):
            base_kits_by_res[bc.resource].append(bc)
        for res, items in sorted(base_kits_by_res.items()):
            by_owner: dict[str, Claim] = {}
            for it in items:
                by_owner.setdefault(it.owner, it)
            owners = sorted(by_owner.keys())
            if len(owners) >= 2:
                ca = by_owner[owners[0]]
                cb = by_owner[owners[1]]
                add_finding(
                    "HARD", "bank45_palette_tile16", res,
                    f"Intra-base cross-kit collision on {res}: '{ca.owner}' vs '{cb.owner}'",
                    f"{base_name}:{ca.owner}", ca, f"{base_name}:{cb.owner}", cb,
                )

    findings.sort(key=lambda f: f.sort_key())
    return findings


# ---------------------------------------------------------------------------
# Fast Git Batch Reader (< 2s via ThreadPoolExecutor + ONE git cat-file --batch)
# ---------------------------------------------------------------------------
def _git(root: Path, *args: str, check: bool = True) -> str:
    res = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if check and res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed (rc={res.returncode}): {res.stderr.strip()}")
    return res.stdout


def git_batch_read_blobs(root: Path, specs: list[str]) -> dict[str, str]:
    """Read many `<ref>:<path>` blobs in ONE `git cat-file --batch` subprocess without pipe deadlock."""
    unique_specs = [s for s in dict.fromkeys(specs) if s and "\n" not in s and "\r" not in s]
    if not unique_specs:
        return {}
    results: dict[str, str] = {}
    with subprocess.Popen(
        ["git", "-C", str(root), "cat-file", "--batch"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as proc:
        assert proc.stdin is not None and proc.stdout is not None
        payload = ("\n".join(unique_specs) + "\n").encode("utf-8")
        writer_errors: list[BaseException] = []

        def _feed_stdin() -> None:
            try:
                assert proc.stdin is not None
                proc.stdin.write(payload)
                proc.stdin.flush()
            except BrokenPipeError:
                pass
            except BaseException as exc:  # pragma: no cover - defensive
                writer_errors.append(exc)
            finally:
                try:
                    if proc.stdin is not None:
                        proc.stdin.close()
                except OSError:
                    pass

        writer = threading.Thread(target=_feed_stdin, daemon=True)
        writer.start()

        for spec in unique_specs:
            header_b = proc.stdout.readline()
            if not header_b:
                break
            header = header_b.decode("utf-8", errors="replace").strip()
            if header.endswith(" missing") or header.endswith(" ambiguous"):
                continue
            parts = header.split()
            if len(parts) < 3:
                continue
            obj_type, size_s = parts[1], parts[2]
            size = int(size_s)
            content = proc.stdout.read(size)
            proc.stdout.read(1)  # trailing LF
            if obj_type == "blob":
                results[spec] = content.decode("utf-8", errors="replace")

        writer.join(timeout=10.0)
        proc.wait()
        if writer_errors:
            raise RuntimeError(f"git cat-file stdin writer failed: {writer_errors[0]}")
    return results


def discover_auto_active_branches(
    root: Path,
    base_ref: str,
    *,
    max_age_days: int = 3,
) -> list[tuple[str, str]]:
    """Discover recent active branches ahead of base_ref as [(branch_name, sha), ...]."""
    unmerged_raw = _git(root, "branch", "--no-merged", base_ref, "--format=%(refname:short)")
    unmerged = {ln.strip() for ln in unmerged_raw.splitlines() if ln.strip()}
    if not unmerged:
        return []

    ref_patterns = [f"refs/heads/{p.rstrip('/')}" for p in AUTO_ACTIVE_PREFIXES]
    refs_raw = _git(
        root,
        "for-each-ref",
        "--sort=-committerdate",
        "--format=%(refname:short)\t%(committerdate:unix)\t%(objectname)",
        *ref_patterns,
    )
    base_ts_s = _git(root, "show", "-s", "--format=%ct", base_ref).strip()
    ref_now = max(int(time.time()), int(base_ts_s) if base_ts_s.isdigit() else 0)
    cutoff = (ref_now - max_age_days * 86400) if max_age_days > 0 else 0

    selected: list[tuple[str, str]] = []
    for line in refs_raw.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        bname, ts_s, sha = parts
        if bname not in unmerged:
            continue
        ts = int(ts_s) if ts_s.isdigit() else 0
        if max_age_days > 0 and ts < cutoff:
            continue
        selected.append((bname, sha))
    return selected


def collect_base_claims(root: Path, base_ref: str) -> tuple[str, list[Claim]]:
    """Collect baseline ownership claims on base_ref using one ls-tree + one cat-file --batch."""
    base_sha = _git(root, "rev-parse", "--verify", base_ref).strip()
    tree_raw = _git(root, "ls-tree", "-r", "--name-only", base_sha)
    rel_paths = [
        p for p in tree_raw.splitlines()
        if p and (
            p in (
                "Core/sram.asm",
                "Config/allocation_ownership.json",
                "Data/resource_claims.json",
                "Data/graphics/source_sprite_sheets.json",
                "Data/graphics/menu_icons.json",
                "Data/dialogue/message_registry.json",
                "Scripts/Generate/menu_icon_overrides.py",
                "Overworld/aux_palette_extension.asm",
                "Overworld/time_system.asm",
                "Items/trading_quest.asm",
            )
            or (p.startswith("Data/graphics/") and p.endswith(".json") and "catalog" in p)
            or (p.startswith("Scripts/Proposals/") and p.endswith(".py"))
            or (p.startswith("Scripts/Generate/") and p.endswith(".py"))
        )
    ]
    specs = [f"{base_sha}:{p}" for p in rel_paths]
    blobs = git_batch_read_blobs(root, specs)
    claims: list[Claim] = []
    for p in rel_paths:
        txt = blobs.get(f"{base_sha}:{p}")
        if txt is not None:
            claims.extend(extract_all_claims_for_file(p, txt))
    return base_sha, claims


def collect_branch_targets(
    root: Path,
    base_sha: str,
    branch_specs: list[tuple[str, str | None]],
    *,
    include_dirty_worktrees: bool = False,
) -> list[BranchTarget]:
    def inspect_branch(item: tuple[str, str | None]) -> BranchTarget | None:
        b, known_sha = item
        try:
            b_sha = known_sha or _git(root, "rev-parse", "--verify", b).strip()
            mb = _git(root, "merge-base", base_sha, b_sha).strip()
        except RuntimeError:
            return None
        if b_sha == mb:
            return None
        diff_raw = _git(root, "diff", "--name-only", "--diff-filter=AM", mb, b_sha)
        changed = [p for p in diff_raw.splitlines() if p and _is_relevant_path(p)]
        if not changed:
            return None
        return BranchTarget(name=b, ref=b, merge_base=mb, changed_files=changed, commit_sha=b_sha)

    targets: list[BranchTarget] = []
    if branch_specs:
        with ThreadPoolExecutor(max_workers=min(8, max(1, len(branch_specs)))) as pool:
            for res in pool.map(inspect_branch, branch_specs):
                if res is not None:
                    targets.append(res)

    blob_specs: list[str] = []
    for t in targets:
        for p in t.changed_files:
            blob_specs.append(f"{t.commit_sha}:{p}")
            blob_specs.append(f"{t.merge_base}:{p}")

    blobs = git_batch_read_blobs(root, blob_specs)
    for t in targets:
        for p in t.changed_files:
            after = blobs.get(f"{t.commit_sha}:{p}")
            if after is not None:
                t.files_after[p] = after
            before = blobs.get(f"{t.merge_base}:{p}")
            if before is not None:
                t.files_before[p] = before

    if include_dirty_worktrees:
        targets.extend(_collect_dirty_worktrees(root, base_sha))

    return targets


def _collect_dirty_worktrees(root: Path, base_sha: str) -> list[BranchTarget]:
    raw = _git(root, "worktree", "list", "--porcelain", check=False)
    worktrees: list[dict[str, str]] = []
    cur: dict[str, str] = {}
    for line in raw.splitlines():
        if not line.strip():
            if cur:
                worktrees.append(cur)
                cur = {}
            continue
        k, _, v = line.partition(" ")
        cur[k] = v.strip()
    if cur:
        worktrees.append(cur)

    def inspect_wt(wt: dict[str, str]) -> tuple[BranchTarget, list[tuple[str, str]]] | None:
        wt_path = Path(wt.get("worktree", ""))
        if not wt_path.is_dir():
            return None
        branch_ref = wt.get("branch", "")
        bname = branch_ref.removeprefix("refs/heads/") if branch_ref else f"detached:{wt_path.name}"
        if bname == "master":
            return None
        st_raw = _git(wt_path, "status", "--porcelain", check=False)
        dirty_files: list[str] = []
        for ln in st_raw.splitlines():
            if len(ln) < 4 or "D" in ln[:2]:
                continue
            rel = ln[3:].split(" -> ")[-1].strip().strip('"')
            if _is_relevant_path(rel):
                dirty_files.append(rel)
        if not dirty_files:
            return None
        head_sha = wt.get("HEAD", base_sha)
        mb = _git(root, "merge-base", base_sha, head_sha, check=False).strip() or base_sha
        t = BranchTarget(
            name=f"{bname} [dirty]",
            ref=head_sha,
            merge_base=mb,
            changed_files=dirty_files,
            is_dirty_worktree=True,
            worktree_path=str(wt_path),
            commit_sha=head_sha,
        )
        specs: list[tuple[str, str]] = []
        for rel in dirty_files:
            fpath = wt_path / rel
            if fpath.is_file():
                try:
                    t.files_after[rel] = fpath.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                specs.append((rel, f"{mb}:{rel}"))
        return (t, specs) if t.files_after else None

    dirty_targets: list[BranchTarget] = []
    base_specs: list[tuple[BranchTarget, str, str]] = []
    if worktrees:
        with ThreadPoolExecutor(max_workers=min(8, max(1, len(worktrees)))) as pool:
            for item in pool.map(inspect_wt, worktrees):
                if item is None:
                    continue
                t, specs = item
                dirty_targets.append(t)
                for rel, spec in specs:
                    base_specs.append((t, rel, spec))

    if base_specs:
        blobs = git_batch_read_blobs(root, [spec for _, _, spec in base_specs])
        for t, rel, spec in base_specs:
            if spec in blobs:
                t.files_before[rel] = blobs[spec]

    return dirty_targets


# ---------------------------------------------------------------------------
# Report Formatters (JSON + Markdown)
# ---------------------------------------------------------------------------
def build_report(
    *,
    base_ref: str,
    base_sha: str,
    targets: list[BranchTarget],
    branch_claims_map: dict[str, list[Claim]],
    findings: list[Finding],
    elapsed_s: float,
) -> dict[str, Any]:
    hard = [f for f in findings if f.severity == "HARD"]
    warn = [f for f in findings if f.severity == "WARN"]
    by_surface: dict[str, dict[str, int]] = {}
    for surf in (
        "sram", "wram", "rom_bank", "oosg_sheet",
        "menu_hud_tile", "bank45_palette_tile16", "message_id", "stager_target",
    ):
        s_hard = sum(1 for f in hard if f.surface == surf)
        s_warn = sum(1 for f in warn if f.surface == surf)
        by_surface[surf] = {"hard": s_hard, "warn": s_warn}

    return {
        "tool": "oos-cross-branch-conflict-radar",
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_seconds": round(elapsed_s, 3),
        "base_ref": base_ref,
        "base_sha": base_sha[:12],
        "branches_scanned": [
            {
                "name": t.name,
                "sha": t.commit_sha[:12],
                "changed_relevant_files": len(t.changed_files),
                "delta_claims": len(branch_claims_map.get(t.name, ())),
                "dirty_worktree": t.is_dirty_worktree,
            }
            for t in targets
        ],
        "summary": {
            "branches_count": len(targets),
            "hard_collisions": len(hard),
            "warnings": len(warn),
            "by_surface": by_surface,
        },
        "findings": [f.to_dict() for f in findings],
    }


def render_markdown(report: dict[str, Any]) -> str:
    s = report["summary"]
    lines: list[str] = [
        "# J3 Pre-Flight Cross-Branch Conflict Radar Report",
        "",
        f"- **Base:** `{report['base_ref']}` (`{report['base_sha']}`)",
        f"- **Branches scanned:** `{s['branches_count']}` (elapsed `{report['elapsed_seconds']:.3f}s`)",
        f"- **Hard collisions:** `{s['hard_collisions']}` | **Warnings:** `{s['warnings']}`",
        "",
        "## Surface Summary",
        "",
        "| Surface | Hard Collisions | Warnings |",
        "|---|---:|---:|",
    ]
    for surf, counts in s["by_surface"].items():
        lines.append(f"| `{surf}` | {counts['hard']} | {counts['warn']} |")

    lines.extend(["", "## Scanned Branches", ""])
    if report["branches_scanned"]:
        lines.extend(["| Branch | Commit | Relevant Files | Delta Claims |", "|---|---|---:|---:|"])
        for b in report["branches_scanned"]:
            lines.append(f"| `{b['name']}` | `{b['sha']}` | {b['changed_relevant_files']} | {b['delta_claims']} |")
    else:
        lines.append("_No branches ahead of base with relevant surface changes._")

    hard = [f for f in report["findings"] if f["severity"] == "HARD"]
    warn = [f for f in report["findings"] if f["severity"] == "WARN"]

    lines.extend(["", f"## Hard Collisions ({len(hard)})", ""])
    if not hard:
        lines.append("_None._")
    else:
        for idx, f in enumerate(hard, 1):
            ca = f["claim_a"]
            cb = f.get("claim_b")
            lines.append(
                f"{idx}. **[{f['surface']}] `{f['resource']}`** — {f['reason']}\n"
                f"   - `{f['branch_a']}`: `{ca['source_file']}`"
                + (f":{ca['line']}" if ca.get("line") else "")
                + f" (`{ca.get('detail', ca['owner'])}`)"
                + (
                    f"\n   - `{f['branch_b']}`: `{cb['source_file']}`"
                    + (f":{cb['line']}" if cb.get("line") else "")
                    + f" (`{cb.get('detail', cb['owner'])}`)"
                    if cb else ""
                )
            )

    lines.extend(["", f"## Warnings ({len(warn)})", ""])
    if not warn:
        lines.append("_None._")
    else:
        for idx, f in enumerate(warn, 1):
            ca = f["claim_a"]
            lines.append(
                f"{idx}. **[{f['surface']}] `{f['resource']}`** — {f['reason']} "
                f"(`{f['branch_a']}` -> `{ca['source_file']}`)"
            )

    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="Git repository root")
    parser.add_argument("--base", default="master", help="Base ref to diff against (default: master)")
    parser.add_argument(
        "--branches",
        action="append",
        default=[],
        help="Comma-separated branch names/refs to scan (repeatable)",
    )
    parser.add_argument(
        "--auto-active",
        action="store_true",
        help="Auto-discover recent post-b1/*, sky-swarm/*, ss/*, claude/*, codex/*, agy/*, proto/* branches ahead of --base",
    )
    parser.add_argument(
        "--max-age-days",
        type=int,
        default=3,
        help="Max commit age in days for --auto-active (0 = unlimited, default: 3)",
    )
    parser.add_argument(
        "--include-dirty-worktrees",
        action="store_true",
        help="Also scan dirty tracked/untracked files across active git worktrees (read-only)",
    )
    parser.add_argument(
        "--audit-base-kits",
        action="store_true",
        help="Also audit intra-base cross-kit Bank $45 palette / Tile16 collisions on --base",
    )
    parser.add_argument("--json", type=Path, dest="json_out", help="Write JSON report to path")
    parser.add_argument("--markdown", type=Path, dest="md_out", help="Write Markdown report to path")
    parser.add_argument("--check", action="store_true", help="Exit 1 if any HARD collision is detected")
    args = parser.parse_args(argv)

    t0 = time.monotonic()
    root = args.root.resolve()

    branch_specs: list[tuple[str, str | None]] = []
    seen_b: set[str] = set()
    for item in args.branches:
        for tok in item.split(","):
            tok = tok.strip()
            if tok and tok not in seen_b:
                seen_b.add(tok)
                branch_specs.append((tok, None))

    if args.auto_active or (not branch_specs and not args.include_dirty_worktrees):
        for b, sha in discover_auto_active_branches(root, args.base, max_age_days=args.max_age_days):
            if b not in seen_b:
                seen_b.add(b)
                branch_specs.append((b, sha))

    base_sha, base_claims = collect_base_claims(root, args.base)
    targets = collect_branch_targets(
        root, base_sha, branch_specs, include_dirty_worktrees=args.include_dirty_worktrees
    )

    claim_cache: dict[tuple[str, int, int], list[Claim]] = {}
    branch_claims_map: dict[str, list[Claim]] = {}
    for t in targets:
        branch_claims_map[t.name] = compute_branch_delta_claims(t, cache=claim_cache)

    findings = analyze_claims(args.base, base_claims, branch_claims_map, audit_base_kits=args.audit_base_kits)
    elapsed = time.monotonic() - t0
    report = build_report(
        base_ref=args.base,
        base_sha=base_sha,
        targets=targets,
        branch_claims_map=branch_claims_map,
        findings=findings,
        elapsed_s=elapsed,
    )

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    md_text = render_markdown(report)
    if args.md_out:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(md_text, encoding="utf-8")

    s = report["summary"]
    print(
        f"[J3 Conflict Radar] base={args.base} ({base_sha[:8]}) | "
        f"branches={s['branches_count']} | hard={s['hard_collisions']} | "
        f"warn={s['warnings']} | elapsed={elapsed:.3f}s"
    )
    for f in findings[:25]:
        if f.severity == "HARD":
            peer = f" <-> {f.branch_b}" if f.branch_b else ""
            print(f"  [HARD][{f.surface}] {f.resource}: {f.reason} ({f.branch_a}{peer})")

    if args.check and s["hard_collisions"] > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
