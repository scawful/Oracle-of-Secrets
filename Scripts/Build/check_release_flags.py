#!/usr/bin/env python3
"""Prove a compiled ROM is a shipping (release-profile) build.

Reads the built ROM and its Asar .sym, not Config/feature_flags.asm, so the
answer describes the bytes players get:

1. No source file or label of a release-forbidden module is in the .sym:
   Core/beta1_temp_unlocks.asm (ENABLE_BETA1_TEMP_UNLOCKS) and
   Util/item_cheat.asm (ENABLE_DEBUG_TOOLS).
2. GetRandomInt still reads the PPU H-counter at $0DBA74 (LDA.w $213C), so
   ENABLE_RNG_PIN is off (Core/rng_pin.asm emits no label, only that patch).

Exit 0 = release clean, 1 = a forbidden feature is compiled in, 2 = bad input.

Usage:
  python3 Scripts/Build/check_release_flags.py --rom Roms/oos168x.sfc --sym Roms/oos168x.sym [--json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# (flag, source file in the .sym [source files] section, label prefixes)
FORBIDDEN_MODULES = (
    ("ENABLE_BETA1_TEMP_UNLOCKS", "Core/beta1_temp_unlocks.asm", ("Beta1_", "Oracle_Beta1_")),
    ("ENABLE_DEBUG_TOOLS", "Util/item_cheat.asm", ("DebugTools_", "Oracle_DebugTools_")),
)

# LoROM $0D:BA74 -> PC 0x06BA74. Vanilla/flag-off: AD 3C 21 (LDA.w $213C).
RNG_PIN_PC = 0x06BA74
RNG_PIN_OFF_BYTES = bytes((0xAD, 0x3C, 0x21))
RNG_PIN_ON_BYTES = bytes((0xAD, 0xA1, 0x0F))


def _sym_sections(text: str) -> tuple[list[str], list[str]]:
    labels: list[str] = []
    sources: list[str] = []
    section = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line
            continue
        parts = line.split()
        if section == "[labels]" and len(parts) >= 2:
            labels.append(parts[1])
        elif section == "[source files]" and len(parts) >= 3:
            sources.append(parts[2].replace("\\", "/"))
    return labels, sources


def check(rom: Path, sym: Path) -> dict:
    sym_text = sym.read_text(encoding="utf-8", errors="replace")
    labels, sources = _sym_sections(sym_text)
    if not labels or not sources:
        raise ValueError(f"{sym} has no [labels] or [source files] section; not an Asar WLA .sym")

    violations: list[dict] = []
    for flag, source, prefixes in FORBIDDEN_MODULES:
        hit_sources = [s for s in sources if s == source or s.endswith("/" + source)]
        hit_labels = [l for l in labels if l.startswith(prefixes)]
        if hit_sources or hit_labels:
            violations.append({
                "flag": flag,
                "evidence": "sym",
                "sources": hit_sources,
                "labels": hit_labels[:5],
                "label_count": len(hit_labels),
            })

    data = rom.read_bytes()
    if len(data) < RNG_PIN_PC + 3:
        raise ValueError(f"{rom} is too small for an Oracle ROM ({len(data)} bytes)")
    rng_bytes = data[RNG_PIN_PC:RNG_PIN_PC + 3]
    if rng_bytes != RNG_PIN_OFF_BYTES:
        state = "pinned" if rng_bytes == RNG_PIN_ON_BYTES else "unexpected"
        violations.append({
            "flag": "ENABLE_RNG_PIN",
            "evidence": "rom",
            "pc": f"0x{RNG_PIN_PC:06X}",
            "bytes": rng_bytes.hex(),
            "expected": RNG_PIN_OFF_BYTES.hex(),
            "state": state,
        })

    return {
        "rom": str(rom),
        "sym": str(sym),
        "label_count": len(labels),
        "source_count": len(sources),
        "release_clean": not violations,
        "violations": violations,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rom", type=Path, required=True)
    ap.add_argument("--sym", type=Path, help="Asar .sym (default: ROM path with .sym suffix)")
    ap.add_argument("--json", action="store_true", help="Print the result as JSON")
    args = ap.parse_args(argv)

    sym = args.sym or args.rom.with_suffix(".sym")
    try:
        result = check(args.rom, sym)
    except (OSError, ValueError) as exc:
        print(f"check_release_flags: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(result, indent=2))
    elif result["release_clean"]:
        print(f"release flags: PASS ({args.rom.name}: no beta unlocks, debug tools or RNG pin compiled in)")
    else:
        for v in result["violations"]:
            print(f"release flags: FAIL {v['flag']} compiled in ({v['evidence']}): "
                  + json.dumps({k: v[k] for k in v if k not in ('flag', 'evidence')}))
    return 0 if result["release_clean"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
