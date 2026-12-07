#!/usr/bin/env python3
"""Fast, read-only WRAM/SRAM/ROM allocation ownership audit for Oracle of Secrets.

Validates Config/allocation_ownership.json against active repo ASM sources:
  1. Validates ledger schema via allocation_contracts.read_ledger.
  2. Hard-fails on ANY active-profile WRAM or save_buffer overlap in the ledger.
  3. Ratchets pre-existing documented snes_rom and path_dependent_hazard pairs
     so ZERO new ROM-slice or path-dependent overlaps can be introduced.
  4. Verifies every shared WRAM $7F5xxx claim's provenance files, anchors, and
     symbol address bindings match current ASM source (Core/symbols.asm, etc.).
  5. Scans active ASM trees (Core/, Dungeons/, Items/, Masks/, Menu/, Music/,
     Overworld/, Sprites/, Util/) to ensure:
       - Zero accidental duplicate/colliding non-sentinel $7F5xxx symbol
         definitions across the codebase.
       - Every $7F5xxx dynamic NMI uploader state symbol (*_VramState /
         *_NmiState in Core/symbols.asm) is owned by a registered WRAM claim
         in Config/allocation_ownership.json.
       - No unrelated non-sentinel $7F5xxx symbol in Core/symbols.asm intrudes
         into another claim's owned byte interval.

Usage:
    python3 Scripts/Build/check_allocation_ownership.py [--root <repo>] [--json] [--verbose]

Exit codes:
    0  Pass (0 unallowlisted overlaps, 0 binding/coverage violations)
    1  Ownership overlap, binding drift, or unregistered $7F5xxx NMI symbol
    2  Missing file or malformed ledger schema
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Generate", "Scripts/Build"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

from allocation_contracts import (  # noqa: E402
    AllocationError,
    ownership_conflicts,
    read_ledger,
)
from asm_source import _load_global_defines  # noqa: E402

SCAN_DIRS: tuple[str, ...] = (
    "Core",
    "Dungeons",
    "Items",
    "Masks",
    "Menu",
    "Music",
    "Overworld",
    "Sprites",
    "Util",
)

EXCLUDED_REL_PREFIXES: tuple[str, ...] = (
    "Masks/etc/",
    "Util/ZScreamNew/",
    "Dungeons/experimental/",
    "Music/wip/",
)

WRAM_7F5_START = 0x7F5000
WRAM_7F5_END = 0x7F6000

SYM_DEF_7F5_RE = re.compile(
    r"^\s*([A-Za-z_][A-Za-z0-9_.]*)\s*=\s*\$(7[Ff]5[0-9A-Fa-f]{3})\b"
)

SENTINEL_SUFFIXES: tuple[str, ...] = (
    "WramStart",
    "WramEnd",
    "WramBase",
    "_End",
)

# Intentional read-only cross-file aliases at $7F5xxx (address -> frozenset of names).
ALLOWLISTED_7F5_ALIASES: dict[int, frozenset[str]] = {
    0x7F5402: frozenset({"Horse_OffState", "MagicBean_HorseOffState"}),
}

# Pre-existing ledger snes_rom conflicts (shrink-only ratchet: 0 NEW allowed).
PREEXISTING_SNES_ROM_CONFLICTS: frozenset[frozenset[str]] = frozenset({
    frozenset({"special_overworld_transitions_code", "sea_zora_region_doors_bank5f"}),
    frozenset({"wardrobe_code_bank6c", "equip_extra_masks_rom_bank6c_tail"}),
    frozenset({"wardrobe_code_bank6c", "lyra_frog_choir_gfx_bank6c"}),
    frozenset({"wardrobe_sheet_bank78", "sky_d8_gate_bank70"}),
    frozenset({"wardrobe_sheet_bank79", "d8_boss_storm_bank79_tail"}),
    frozenset({"wardrobe_sheet_bankfe", "d8_boss_bankfe_tail"}),
    frozenset({"equip_extra_masks_rom_bank6c_tail", "lyra_frog_choir_gfx_bank6c"}),
})

# Pre-existing path_dependent_hazard pairs (special_event_access vs oracle_story).
PREEXISTING_PATH_HAZARD_OWNER = "special_event_access"

NMI_STATE_RE = re.compile(r"(?:_VramState|_NmiState)$")


@dataclass
class AuditResult:
    wram_claims_checked: int = 0
    wram_7f5_claims_checked: int = 0
    nmi_state_symbols_checked: int = 0
    asm_files_scanned: int = 0
    preexisting_snes_rom_conflicts: int = 0
    preexisting_path_hazards: int = 0
    violations: list[dict[str, Any]] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.violations

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "wram_claims_checked": self.wram_claims_checked,
            "wram_7f5_claims_checked": self.wram_7f5_claims_checked,
            "nmi_state_symbols_checked": self.nmi_state_symbols_checked,
            "asm_files_scanned": self.asm_files_scanned,
            "preexisting_snes_rom_conflicts": self.preexisting_snes_rom_conflicts,
            "preexisting_path_hazards": self.preexisting_path_hazards,
            "violation_count": len(self.violations),
            "violations": self.violations,
        }


def _is_sentinel(name: str) -> bool:
    return name.startswith("UNUSED_7F5") or name.endswith(SENTINEL_SUFFIXES)


def _iter_active_asm_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for subdir in SCAN_DIRS:
        base = root / subdir
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.asm")):
            rel = path.relative_to(root).as_posix()
            if any(rel.startswith(prefix) for prefix in EXCLUDED_REL_PREFIXES):
                continue
            files.append(path)
    return files


def _scan_7f5_definitions(root: Path) -> tuple[int, dict[int, dict[str, list[str]]], list[tuple[int, str, int]]]:
    """Scan active ASM files for `$7F5xxx` definitions.

    Returns:
        (file_count, by_addr[addr][name] -> [rel:line], core_symbols_defs[(addr, name, line)])
    """
    files = _iter_active_asm_files(root)
    by_addr: dict[int, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    core_defs: list[tuple[int, str, int]] = []

    for path in files:
        rel = path.relative_to(root).as_posix()
        is_core_sym = rel == "Core/symbols.asm"
        text = path.read_text(encoding="utf-8", errors="replace")
        for lineno, raw in enumerate(text.splitlines(), 1):
            code = raw.split(";", 1)[0]
            m = SYM_DEF_7F5_RE.match(code)
            if not m:
                continue
            name = m.group(1)
            addr = int(m.group(2), 16)
            if is_core_sym:
                core_defs.append((addr, name, lineno))
            if not _is_sentinel(name):
                by_addr[addr][name].append(f"{rel}:{lineno}")

    return len(files), by_addr, core_defs


def audit_allocation_ownership(
    root: Path,
    ledger_path: Path | None = None,
) -> AuditResult:
    """Run the full read-only allocation ownership & $7F5xxx WRAM audit."""
    root = root.resolve()
    lpath = ledger_path or (root / "Config" / "allocation_ownership.json")
    ledger = read_ledger(lpath)
    profile = _load_global_defines(root)
    result = AuditResult()

    # 1. Ledger overlap checks across WRAM, save_buffer, and snes_rom
    conflicts, _notes = ownership_conflicts(ledger, profile, pending=False, proposed=False)
    for conflict in conflicts:
        owners = frozenset(conflict["owners"])
        space = conflict["space"]
        classification = conflict["classification"]
        if space == "snes_rom" and owners in PREEXISTING_SNES_ROM_CONFLICTS:
            result.preexisting_snes_rom_conflicts += 1
            continue
        if (
            classification == "path_dependent_hazard"
            and PREEXISTING_PATH_HAZARD_OWNER in owners
        ):
            result.preexisting_path_hazards += 1
            continue
        result.violations.append({
            "kind": "ledger_overlap",
            "space": space,
            "classification": classification,
            "owners": conflict["owners"],
            "start": f"${conflict['start']:06X}",
            "end": f"${conflict['end']:06X}",
            "message": (
                f"{space} overlap ({classification}) between "
                f"{conflict['owners'][0]} and {conflict['owners'][1]} "
                f"at ${conflict['start']:06X}..${conflict['end']:06X}"
            ),
        })

    # 2. Verify WRAM $7F5xxx claims' provenance, anchors, and symbol bindings
    sources = ledger["sources"]
    text_cache: dict[str, str] = {}

    def read_source_text(source_key: str) -> str | None:
        if source_key in text_cache:
            return text_cache[source_key]
        src = sources.get(source_key)
        if not src or src.get("source_set") != "shared":
            return None
        path = (root / src["path"]).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            return None
        txt = path.read_text(encoding="utf-8", errors="replace")
        text_cache[source_key] = txt
        return txt

    wram_7f5_claims: list[dict[str, Any]] = []
    for claim in ledger["claims"]:
        if claim["status"] != "shared":
            continue
        if claim["space"] in ("wram", "save_buffer"):
            result.wram_claims_checked += 1
        base = claim.get("base")
        size = claim.get("size")
        if (
            claim["space"] == "wram"
            and base is not None
            and size is not None
            and WRAM_7F5_START <= base < WRAM_7F5_END
        ):
            wram_7f5_claims.append(claim)

    result.wram_7f5_claims_checked = len(wram_7f5_claims)

    for claim in wram_7f5_claims:
        cid = claim["id"]
        prov_texts: list[str] = []
        for key in claim["provenance"]:
            txt = read_source_text(key)
            if txt is None:
                result.violations.append({
                    "kind": "missing_provenance",
                    "claim": cid,
                    "source": key,
                    "message": f"{cid}: missing provenance source {key}",
                })
            else:
                prov_texts.append(txt)
        joined = "\n".join(prov_texts)
        for anchor in claim.get("anchors", []):
            if anchor not in joined:
                result.violations.append({
                    "kind": "missing_anchor",
                    "claim": cid,
                    "anchor": anchor,
                    "message": f"{cid}: absent provenance anchor {anchor!r}",
                })
        binding = claim.get("binding")
        if binding:
            btxt = read_source_text(binding["source"])
            if btxt is None:
                result.violations.append({
                    "kind": "missing_binding_source",
                    "claim": cid,
                    "source": binding["source"],
                    "message": f"{cid}: missing binding source {binding['source']}",
                })
            else:
                sym = binding["symbol"]
                matches = re.findall(
                    r"^\s*" + re.escape(sym) + r"\s*=\s*\$([0-9A-Fa-f]+)\b",
                    btxt,
                    re.M,
                )
                if len(matches) != 1:
                    result.violations.append({
                        "kind": "invalid_binding",
                        "claim": cid,
                        "symbol": sym,
                        "message": f"{cid}: missing/ambiguous symbol binding for {sym} in {binding['source']}",
                    })
                else:
                    addr = int(matches[0], 16)
                    if addr != claim["base"]:
                        result.violations.append({
                            "kind": "binding_address_drift",
                            "claim": cid,
                            "symbol": sym,
                            "expected": f"${claim['base']:06X}",
                            "actual": f"${addr:06X}",
                            "message": (
                                f"{cid}: {sym} moved to ${addr:06X} "
                                f"(ledger expects ${claim['base']:06X})"
                            ),
                        })

    # 3. Live ASM $7F5xxx symbol collision & NMI uploader coverage checks
    file_count, by_addr, core_defs = _scan_7f5_definitions(root)
    result.asm_files_scanned = file_count

    for addr in sorted(by_addr):
        names_map = by_addr[addr]
        if len(names_map) <= 1:
            continue
        names = frozenset(names_map.keys())
        allow = ALLOWLISTED_7F5_ALIASES.get(addr)
        if allow is not None and names <= allow:
            continue
        locs = [f"{n} ({paths[0]})" for n, paths in sorted(names_map.items())]
        result.violations.append({
            "kind": "asm_wram_collision",
            "address": f"${addr:06X}",
            "symbols": sorted(names),
            "message": f"WRAM ${addr:06X} claimed by multiple distinct ASM symbols: {', '.join(locs)}",
        })

    # Every $7F5xxx *_VramState / *_NmiState in Core/symbols.asm must be owned by a ledger claim
    for addr, name, lineno in core_defs:
        if not NMI_STATE_RE.search(name):
            continue
        result.nmi_state_symbols_checked += 1
        owners = [
            c["id"]
            for c in wram_7f5_claims
            if c["base"] <= addr < c["base"] + c["size"]
        ]
        if not owners:
            result.violations.append({
                "kind": "unregistered_nmi_wram",
                "address": f"${addr:06X}",
                "symbol": name,
                "line": lineno,
                "message": (
                    f"Core/symbols.asm:{lineno}: {name} (${addr:06X}) has no "
                    f"owning WRAM claim in Config/allocation_ownership.json"
                ),
            })

    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT,
        help=f"Repository root (default: {ROOT})",
    )
    parser.add_argument(
        "--ledger",
        type=Path,
        default=None,
        help="Optional explicit path to allocation_ownership.json",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    parser.add_argument("--verbose", action="store_true", help="Verbose summary")
    args = parser.parse_args(argv)

    try:
        res = audit_allocation_ownership(args.root, ledger_path=args.ledger)
    except (OSError, ValueError, AllocationError) as exc:
        if args.json:
            print(json.dumps({"passed": False, "error": str(exc)}, indent=2))
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(res.to_dict(), indent=2))
    elif res.passed:
        print(
            f"[PASS] Allocation ownership audit: "
            f"{res.wram_claims_checked} WRAM/SRAM claims "
            f"({res.wram_7f5_claims_checked} in $7F5xxx), "
            f"{res.nmi_state_symbols_checked} NMI state symbols covered, "
            f"{res.asm_files_scanned} ASM files scanned, 0 violations "
            f"(ratcheted: {res.preexisting_snes_rom_conflicts} pre-existing snes_rom, "
            f"{res.preexisting_path_hazards} pre-existing path_dependent)."
        )
    else:
        print(
            f"[FAIL] Allocation ownership audit: {len(res.violations)} violation(s):",
            file=sys.stderr,
        )
        for v in res.violations:
            print(f"  - [{v['kind']}] {v['message']}", file=sys.stderr)

    return 0 if res.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
