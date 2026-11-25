#!/usr/bin/env python3
"""Stage DNG-01 P0 dungeon softlock ROM-data fixes onto a private candidate.

Applies (idempotent, refuses live .yazeproj/rom and shared Roms/):
  1. Fortress $4B Exit $0B door_type_1 at PC 0x01637D: 0x0000 -> 0x02D4
  2. Potion Shop Rm $0109 header byte 0 dark bit: clear bit 0 (is_dark=false)
  3. Defensive holewarp self-reset for Rm $0015/$00AF/$00BF/$00FA
     (avoids $0000/$0002 fallbacks even if pit-damage scan misses)

ASM pit-damage for $AF/$BF and Shrine lava tiles $055/$07C live in
Core/patches.asm + Dungeons/sky_pit_damage.asm and assemble with the build.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Scripts" / "Proposals"))
import stage_post_b1_night_vram_and_pits as pits  # noqa: E402

FORTRESS_EXIT_0B_PC = 0x01637D
FORTRESS_EXIT_0B_BEFORE = bytes([0x00, 0x00])
FORTRESS_EXIT_0B_AFTER = bytes([0xD4, 0x02])


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def apply_fortress_exit_0b(buf: bytearray) -> dict:
    before = bytes(buf[FORTRESS_EXIT_0B_PC : FORTRESS_EXIT_0B_PC + 2])
    if before == FORTRESS_EXIT_0B_AFTER:
        status = "already_clean"
    elif before == FORTRESS_EXIT_0B_BEFORE:
        buf[FORTRESS_EXIT_0B_PC : FORTRESS_EXIT_0B_PC + 2] = FORTRESS_EXIT_0B_AFTER
        status = "applied"
    else:
        raise ValueError(
            f"Fortress Exit $0B unexpected bytes at 0x{FORTRESS_EXIT_0B_PC:06X}: {before.hex()}"
        )
    return {
        "name": "fortress_4b_exit_0b",
        "pc_offset": f"0x{FORTRESS_EXIT_0B_PC:06X}",
        "status": status,
        "before": before.hex(),
        "after": bytes(buf[FORTRESS_EXIT_0B_PC : FORTRESS_EXIT_0B_PC + 2]).hex(),
        "rationale": "Q-OOS-09 W2-01: Exit $0B door_type_1 0x0000 -> 0x02D4",
    }


def apply_potion_shop_lit(buf: bytearray) -> dict:
    hdr_pc = pits.resolve_room_header_pc(buf, 0x0109)
    before = buf[hdr_pc]
    after = before & ~0x01
    status = "already_clean" if after == before else "applied"
    buf[hdr_pc] = after
    return {
        "name": "room_0109_clear_dark",
        "pc_offset": f"0x{hdr_pc:06X}",
        "status": status,
        "before": f"0x{before:02X}",
        "after": f"0x{after:02X}",
        "rationale": "P0-4 Potion Shop is_dark=false (hdr0 bit0 clear)",
    }


def plan_and_apply(buf: bytearray) -> list[dict]:
    actions = [
        apply_fortress_exit_0b(buf),
        apply_potion_shop_lit(buf),
    ]
    actions.extend(pits.apply_holewarp_hygiene(buf))
    return actions


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True, help="Input private ROM")
    ap.add_argument("--out", type=Path, required=True, help="Output private ROM path")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    for candidate in (args.out, args.out.parent):
        reason = pits.is_protected_write_target(candidate)
        if reason is not None and not args.dry_run:
            print(f"error: {reason}", file=sys.stderr)
            return 3

    raw = args.rom.read_bytes()
    buf = bytearray(raw)
    actions = plan_and_apply(buf)
    payload = {
        "mode": "dry-run" if args.dry_run else "stage",
        "input_rom": str(args.rom),
        "output_rom": None if args.dry_run else str(args.out),
        "input_sha256": sha256_bytes(raw),
        "output_sha256": sha256_bytes(bytes(buf)),
        "patch_count": sum(1 for a in actions if a["status"] == "applied"),
        "actions": actions,
    }
    if not args.dry_run:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(buf)
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"[{payload['mode']}] {args.rom} {payload['input_sha256'][:12]} -> "
            f"{payload['output_sha256'][:12]} patches={payload['patch_count']}"
        )
        for act in actions:
            print(
                f"  {act['status']:18s} {act['name']:26s} {act['pc_offset']} "
                f"{act['before']}->{act['after']}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
