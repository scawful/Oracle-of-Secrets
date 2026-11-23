#!/usr/bin/env python3
"""Proposal (dry-run by default): clean daytime p0 sprites on Wayward Village ($23).

During Part 0 intro (GameState < 2), Core/part00.asm already suppresses
living village NPCs ($0B Cucco, $75 BottleVendor) at Overworld_LoadSprites
staging time ($09C512). This non-mutating proposal script audits the legacy
phase-0 sprite list at $09C899 (OW $23 p0) and optionally emits a clean
authoring candidate with only the three $3F entrance blockers retained.

No live project ROM is modified unless --apply --output <private.sfc> is passed.
"""
from __future__ import annotations

import argparse
from pathlib import Path

PTR_TABLE_SNES = 0x289438  # expanded OW sprite pointer table (phase 0)
OW23_P0_PTR_SNES = PTR_TABLE_SNES + 0x23 * 2
KEEP_IDS = {0x3F}  # Wayward Village Part 0 cliff/entrance blockers


def snes_to_pc(addr: int) -> int:
    return (((addr >> 16) & 0x7F) << 15) | (addr & 0x7FFF)


def parse_sprite_list(rom: bytes, list_snes: int) -> list[tuple[int, int, int]]:
    pc = snes_to_pc(list_snes)
    records: list[tuple[int, int, int]] = []
    while rom[pc] != 0xFF:
        records.append((rom[pc], rom[pc + 1], rom[pc + 2]))
        pc += 3
    return records


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True, help="Input ROM (read-only)")
    parser.add_argument("--apply", action="store_true", help="Write cleaned list to --output")
    parser.add_argument("--output", type=Path, help="Private output ROM path (required with --apply)")
    args = parser.parse_args()

    rom = bytearray(args.rom.read_bytes())
    ptr_pc = snes_to_pc(OW23_P0_PTR_SNES)
    list_lo = rom[ptr_pc] | (rom[ptr_pc + 1] << 8)
    list_snes = 0x090000 | list_lo
    records = parse_sprite_list(rom, list_snes)
    kept = [r for r in records if r[2] in KEEP_IDS]
    removed = [r for r in records if r[2] not in KEEP_IDS]

    print(f"OW $23 p0 list at ${list_snes:06X}: {len(records)} records")
    print("  keep:  ", [f"(y=${y:02X},x=${x:02X},id=${sid:02X})" for y, x, sid in kept])
    print("  remove:", [f"(y=${y:02X},x=${x:02X},id=${sid:02X})" for y, x, sid in removed])

    if args.apply:
        if not args.output:
            raise SystemExit("--output is required with --apply")
        if args.output.resolve() == args.rom.resolve():
            raise SystemExit("Refusing in-place ROM write; pass a separate private --output path")
        pc = snes_to_pc(list_snes)
        encoded = bytes(b for rec in kept for b in rec) + b"\xFF"
        orig_len = len(records) * 3 + 1
        assert len(encoded) <= orig_len
        rom[pc:pc + orig_len] = encoded + b"\xFF" * (orig_len - len(encoded))
        args.output.write_bytes(rom)
        print(f"Wrote private cleaned candidate to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
