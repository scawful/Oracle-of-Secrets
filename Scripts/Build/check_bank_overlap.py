#!/usr/bin/env python3
"""Check Asar WLA emission addresses for accidental multi-file overlaps in expanded banks ($20+).

Parses WLA .sym [source files] and [addr-to-line mapping] sections, converts SNES
addresses to unheadered PC offsets, and fails on any multi-file shared PC span in
banks >= $20 (ignoring single-PC boundary touches where len(shared_pcs) == 1).

Only explicit intentional table overlays in Bank $20 and Bank $23 are allowlisted.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from itertools import combinations
from pathlib import Path
import posixpath
import re

DEFAULT_MIN_BANK = 0x20
REPO_ROOT = Path(__file__).resolve().parents[2]

BANK_20_CHAIN_OWNER = "Music/song_banks.asm"
BANK_20_OVERLAY_SOURCES = frozenset({
    "Music/lost_woods_v2.asm",
    "Core/music_macros.asm",
    "Music/all_music.asm",
})

BANK_23_TABLE_OWNER = "Core/gfx_sheet_table.asm"
BANK_23_GENERATED_PREFIX = "Core/Generated/"
BANK_23_EXACT_OVERLAYS = frozenset({
    "Dungeons/Data/kits/kits.asm",
})


def normalize_source_path(source: str, repo_root: Path = REPO_ROOT) -> str:
    """Normalize WLA source paths to clean repository-relative POSIX paths."""
    cleaned = source.replace("\\", "/")
    path = Path(cleaned)
    if path.is_absolute():
        try:
            return path.resolve().relative_to(repo_root.resolve()).as_posix()
        except ValueError:
            return posixpath.normpath(cleaned)
    normalized = posixpath.normpath(cleaned)
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized


def snes_to_pc(address: int) -> int | None:
    """Map LoROM/FastROM ROM addresses; omit WRAM and unmapped low halves."""
    bank, offset = address >> 16, address & 0xFFFF
    if bank in (0x7E, 0x7F):
        return None
    if offset < 0x8000 and not 0x40 <= (bank & 0x7F) <= 0x6F:
        return None
    return ((bank & 0x7F) << 15) | (offset & 0x7FFF)


def is_allowed_overlay(bank: int, source_a: str, source_b: str) -> bool:
    """Return True only for explicitly allowlisted intentional table overlays."""
    if bank == 0x20:
        if source_a == BANK_20_CHAIN_OWNER:
            return source_b in BANK_20_OVERLAY_SOURCES
        if source_b == BANK_20_CHAIN_OWNER:
            return source_a in BANK_20_OVERLAY_SOURCES
        return False
    if bank in (0x23, 0x5D):
        if source_a == BANK_23_TABLE_OWNER:
            other = source_b
        elif source_b == BANK_23_TABLE_OWNER:
            other = source_a
        else:
            return False
        return other in BANK_23_EXACT_OVERLAYS or (
            other.startswith(BANK_23_GENERATED_PREFIX) and len(other) > len(BANK_23_GENERATED_PREFIX)
        )
    return False


def parse_symbols(
    symbols_path: Path, repo_root: Path = REPO_ROOT
) -> tuple[dict[int, list[str]], list[dict]]:
    """Parse WLA [source files], [addr-to-line mapping], and optional [labels]."""
    sources: dict[int, str] = {}
    labels: dict[int, list[str]] = {}
    mappings: list[dict] = []
    section: str | None = None
    sections: set[str] = set()

    for line_num, raw in enumerate(symbols_path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line
            sections.add(section)
            continue

        if section == "[source files]":
            match = re.fullmatch(r"([0-9A-Fa-f]+)\s+[0-9A-Fa-f]+\s+(.+)", line)
            if not match:
                raise ValueError(f"Malformed [source files] entry at {symbols_path}:{line_num}")
            sources[int(match[1], 16)] = normalize_source_path(match[2], repo_root=repo_root)
        elif section in ("[labels]", "[addr-to-line mapping]"):
            match = re.fullmatch(r"([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)", line)
            if not match:
                raise ValueError(f"Malformed {section} entry at {symbols_path}:{line_num}")
            address = (int(match[1], 16) << 16) | int(match[2], 16)
            pc = snes_to_pc(address)
            if section == "[labels]":
                if pc is not None:
                    labels.setdefault(pc, []).append(match[3])
            else:
                origin = re.fullmatch(r"([0-9A-Fa-f]+):([0-9A-Fa-f]+)", match[3])
                if not origin:
                    raise ValueError(f"Malformed {section} entry at {symbols_path}:{line_num}")
                mappings.append({
                    "snes": address,
                    "pc": pc,
                    "source_id": int(origin[1], 16),
                    "line": int(origin[2], 16),
                })

    required = {"[source files]", "[addr-to-line mapping]"}
    if not required <= sections or not sources or not mappings:
        raise ValueError(f"Incomplete Asar WLA symbols: {symbols_path}")

    for item in mappings:
        sid = item.pop("source_id")
        if sid not in sources:
            raise ValueError(f"Unknown source id 0x{sid:X} in {symbols_path}")
        item["source"] = sources[sid]

    return labels, mappings


def _format_line_span(lines: list[int]) -> str:
    lo, hi = min(lines), max(lines)
    return str(lo) if lo == hi else f"{lo}-{hi}"


def check_bank_overlaps(
    symbols_path: Path,
    *,
    min_bank: int = DEFAULT_MIN_BANK,
    repo_root: Path = REPO_ROOT,
) -> list[dict]:
    """Return unallowlisted multi-file shared PC spans in expanded banks."""
    labels, mappings = parse_symbols(symbols_path, repo_root=repo_root)
    pc_sources: dict[int, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))

    for item in mappings:
        pc = item["pc"]
        if pc is None:
            continue
        if (pc >> 15) < min_bank:
            continue
        pc_sources[pc][item["source"]].append(item["line"])

    pair_hits: dict[tuple[int, str, str], list[int]] = defaultdict(list)
    for pc, src_map in pc_sources.items():
        if len(src_map) < 2:
            continue
        bank = pc >> 15
        for src_a, src_b in combinations(sorted(src_map), 2):
            if (bank != 0x5D or 0x2EFC00 <= pc < 0x2EFF02) and is_allowed_overlay(bank, src_a, src_b):
                continue
            pair_hits[(bank, src_a, src_b)].append(pc)

    overlaps: list[dict] = []
    for (bank, src_a, src_b), shared in sorted(pair_hits.items()):
        shared_pcs = sorted(set(shared))
        if len(shared_pcs) <= 1:
            # Ignore zero-length single-PC boundary touches (len == 1).
            continue
        start_pc, end_pc = shared_pcs[0], shared_pcs[-1]
        start_off = (start_pc & 0x7FFF) | 0x8000
        end_off = (end_pc & 0x7FFF) | 0x8000
        lines_a = [ln for p in shared_pcs for ln in pc_sources[p][src_a]]
        lines_b = [ln for p in shared_pcs for ln in pc_sources[p][src_b]]
        hit_labels: list[str] = []
        for p in shared_pcs:
            for lbl in labels.get(p, ()):
                if lbl not in hit_labels:
                    hit_labels.append(lbl)
        overlaps.append({
            "bank": f"${bank:02X}",
            "start_pc": f"0x{start_pc:06X}",
            "end_pc": f"0x{end_pc:06X}",
            "start_snes": f"${bank:02X}:{start_off:04X}",
            "end_snes": f"${bank:02X}:{end_off:04X}",
            "snes_range": f"${bank:02X}:{start_off:04X}-${end_off:04X}",
            "source_a": src_a,
            "source_b": src_b,
            "lines_a": _format_line_span(lines_a),
            "lines_b": _format_line_span(lines_b),
            "shared_pcs": len(shared_pcs),
            "span_bytes": end_pc - start_pc + 1,
            "labels": hit_labels[:5],
        })
    return overlaps


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--symbols",
        type=Path,
        default=REPO_ROOT / "Roms/oos168x.sym",
        help="Fresh Asar WLA .sym from the build (default: Roms/oos168x.sym)",
    )
    parser.add_argument(
        "--min-bank",
        type=lambda v: int(v, 0),
        default=DEFAULT_MIN_BANK,
        help="Lowest LoROM bank to check (default: 0x20)",
    )
    args = parser.parse_args(argv)

    print(f"[*] Checking expanded-bank (${args.min_bank:02X}+) emission overlaps in {args.symbols}...")
    try:
        overlaps = check_bank_overlaps(args.symbols, min_bank=args.min_bank)
    except (OSError, ValueError) as exc:
        print(f"[-] Error: {exc}")
        return 1

    if overlaps:
        print(f"[!] {len(overlaps)} multi-file bank overlap(s) detected:")
        for item in overlaps:
            label_note = f" [{', '.join(item['labels'])}]" if item["labels"] else ""
            print(
                f"  {item['snes_range']} (PC {item['start_pc']}-{item['end_pc']}, "
                f"{item['shared_pcs']} shared PCs, {item['span_bytes']} B span): "
                f"{item['source_a']}:{item['lines_a']} <-> "
                f"{item['source_b']}:{item['lines_b']}{label_note}"
            )
        return 1

    print(f"[+] No unallowlisted multi-file bank overlaps in banks ${args.min_bank:02X}+.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
