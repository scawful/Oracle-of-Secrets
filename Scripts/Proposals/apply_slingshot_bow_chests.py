#!/usr/bin/env python3
"""Stage D1 Slingshot ($4E) and D3 Full Bow & Arrow ($0B) chest updates safely.

Target progression (aligned with #125 / #131 / #142):
  1. D1 Mushroom Grotto Rm $002A Big Chest (slot[13]): 0x0B/0x0C -> 0x4E (Slingshot)
  2. D3 Kalyxo Castle Rm $0066 Small Chest (slot[37]): 0x25 -> 0x0B (Full Bow & Arrow)

Default mode is --dry-run (no writes). Pass --stage-dir to write only to an
isolated staged copy. Live .yazeproj/rom and shared Roms/ paths are always blocked.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
LIVE_YAZE_DIR = Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj"
LIVE_ROMS_DIR = Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms")
REPO_ROMS_DIR = REPO_ROOT / "Roms"

CHEST_TABLE_PC = 0x00E96E
CHEST_RECORD_COUNT = 168
CHEST_PTR_PC = 0x00EBFB
CHEST_LEN_PC = 0x00EBF6
OOSX_CHEST_SNES = 0x68B880
OOSX_CHEST_PC = ((0x68 & 0x7F) * 0x8000) + (0xB880 & 0x7FFF)  # 0x343880
OOSX_CHEST_MAX_RECORDS = 512


@dataclass(frozen=True)
class ChestPatch:
    """Single chest item replacement inside the $01:E96E table."""

    name: str
    slot_index: int
    room_id: int
    big_chest: int
    expected_before: tuple[int, ...]
    revert_default: int
    new_item: int
    rationale: str


CHEST_PATCHES: tuple[ChestPatch, ...] = (
    ChestPatch(
        name="slingshot-d1-rm002a",
        slot_index=13,
        room_id=0x002A,
        big_chest=1,
        expected_before=(0x0B, 0x0C),
        revert_default=0x0C,
        new_item=0x4E,
        rationale="D1 Mushroom Grotto Rm $002A Big Chest slot[13]: $0C/$0B -> $4E (Conn's Slingshot)",
    ),
    ChestPatch(
        name="full-bow-d3-rm0066",
        slot_index=37,
        room_id=0x0066,
        big_chest=0,
        expected_before=(0x25,),
        revert_default=0x25,
        new_item=0x0B,
        rationale="D3 Kalyxo Castle Rm $0066 Small Chest slot[37]: $25 -> $0B (Full Bow & Arrow)",
    ),
)


def is_protected_write_target(path: Path) -> str | None:
    """Return an error reason if path targets live Yaze or shared Roms/ assets."""
    resolved = path.resolve()
    for pdir in (LIVE_YAZE_DIR.resolve(), LIVE_ROMS_DIR.resolve(), REPO_ROMS_DIR.resolve()):
        if resolved == pdir or pdir in resolved.parents:
            return f"Refusing write inside protected path {pdir}: {resolved}"
    if re.match(r"^oos\d+.*\.sfc$", resolved.name, re.IGNORECASE):
        if any(parent.name == "Roms" for parent in resolved.parents):
            return f"Refusing write to shared Roms/oos*.sfc target: {resolved}"
    if "Oracle-of-Secrets.yazeproj" in resolved.parts:
        return f"Refusing write inside Oracle-of-Secrets.yazeproj: {resolved}"
    return None


def resolve_active_chest_table(rom_data: bytes | bytearray) -> tuple[int, int, str]:
    """Return (table_pc, record_count, table_label), honoring OOSX v1 $68:B880 relocation."""
    if len(rom_data) >= CHEST_PTR_PC + 3:
        ptr = (
            rom_data[CHEST_PTR_PC]
            | (rom_data[CHEST_PTR_PC + 1] << 8)
            | (rom_data[CHEST_PTR_PC + 2] << 16)
        )
        if ptr == OOSX_CHEST_SNES:
            rec_len = rom_data[CHEST_LEN_PC] | (rom_data[CHEST_LEN_PC + 1] << 8)
            rec_count = rec_len // 3 if (rec_len >= 3 and rec_len % 3 == 0) else OOSX_CHEST_MAX_RECORDS
            return OOSX_CHEST_PC, min(max(rec_count, CHEST_RECORD_COUNT), OOSX_CHEST_MAX_RECORDS), "oosx-$68:B880"
    return CHEST_TABLE_PC, CHEST_RECORD_COUNT, "vanilla-$01:E96E"


def resolve_chest_slot_index(
    rom_data: bytes | bytearray,
    patch: ChestPatch,
    *,
    table_pc: int = CHEST_TABLE_PC,
    record_count: int = CHEST_RECORD_COUNT,
) -> int:
    """Verify (room_id, big_chest) at expected slot or unique table fallback."""
    expected_header = patch.room_id | (0x8000 if patch.big_chest else 0x0000)

    def read_header(idx: int) -> int:
        pc = table_pc + idx * 3
        return rom_data[pc] | (rom_data[pc + 1] << 8)

    if read_header(patch.slot_index) == expected_header:
        return patch.slot_index

    matches = [i for i in range(record_count) if read_header(i) == expected_header]
    if len(matches) == 1:
        return matches[0]
    raise ValueError(
        f"{patch.name}: expected chest header 0x{expected_header:04X} at slot[{patch.slot_index}], "
        f"found 0x{read_header(patch.slot_index):04X} (matches={matches})"
    )


def plan_and_apply(
    rom_data: bytearray,
    *,
    revert: bool = False,
    d1_restore_item: int | None = None,
) -> list[dict[str, object]]:
    """Validate chest headers/items and apply (or revert) compare-and-swap updates in-memory."""
    table_pc, record_count, table_label = resolve_active_chest_table(rom_data)
    min_len = table_pc + record_count * 3
    if len(rom_data) < min_len:
        raise ValueError(
            f"ROM size 0x{len(rom_data):X} smaller than {table_label} chest table end 0x{min_len:X}"
        )

    actions: list[dict[str, object]] = []
    for patch in CHEST_PATCHES:
        slot = resolve_chest_slot_index(rom_data, patch, table_pc=table_pc, record_count=record_count)
        item_pc = table_pc + slot * 3 + 2
        cur_item = rom_data[item_pc]
        if revert:
            restore_target = patch.revert_default
            if patch.name == "slingshot-d1-rm002a" and d1_restore_item is not None:
                if d1_restore_item not in patch.expected_before:
                    allowed = "/".join(f"0x{b:02X}" for b in patch.expected_before)
                    raise ValueError(f"{patch.name}: --d1-restore 0x{d1_restore_item:02X} not in {allowed}")
                restore_target = d1_restore_item
            if cur_item == patch.new_item:
                status = "pending_revert"
                rom_data[item_pc] = restore_target
            elif cur_item in patch.expected_before:
                status = "already_reverted"
                restore_target = cur_item
            else:
                expected_str = "/".join(f"0x{b:02X}" for b in patch.expected_before)
                raise ValueError(
                    f"{patch.name}: unexpected item 0x{cur_item:02X} at slot[{slot}] PC 0x{item_pc:06X} "
                    f"for revert (expected 0x{patch.new_item:02X} or {expected_str})"
                )
            after_item = restore_target
        else:
            if cur_item in patch.expected_before:
                status = "pending_apply"
                rom_data[item_pc] = patch.new_item
            elif cur_item == patch.new_item:
                status = "already_applied"
            else:
                expected_str = "/".join(f"0x{b:02X}" for b in patch.expected_before)
                raise ValueError(
                    f"{patch.name}: unexpected item 0x{cur_item:02X} at slot[{slot}] PC 0x{item_pc:06X} "
                    f"(expected {expected_str} or 0x{patch.new_item:02X})"
                )
            after_item = patch.new_item
        actions.append(
            {
                "name": patch.name,
                "table": table_label,
                "slot_index": slot,
                "room_id": f"0x{patch.room_id:04X}",
                "big_chest": bool(patch.big_chest),
                "pc_offset": f"0x{item_pc:06X}",
                "before": f"0x{cur_item:02X}",
                "after": f"0x{after_item:02X}",
                "status": status,
                "rationale": patch.rationale,
            }
        )
    return actions


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rom", required=True, type=Path, help="Input ROM (read-only)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Validate and report without writing (default)")
    mode.add_argument("--stage-dir", type=Path, default=None, help="Directory for isolated staged output ROM")
    parser.add_argument(
        "--revert",
        action="store_true",
        help="Compare-and-swap revert staged chests ($4E->$0C, $0B->$25) cleanly",
    )
    parser.add_argument(
        "--d1-restore",
        type=lambda s: int(s, 0),
        default=None,
        help="Override D1 Rm $002A restore item on --revert (default: 0x0C for b68.1; 0x0B for legacy)",
    )
    parser.add_argument(
        "--output-name",
        default="oos168x_slingshot_staged.sfc",
        help="Output filename inside --stage-dir (default: %(default)s)",
    )
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON summary")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    src_path: Path = args.rom
    if not src_path.is_file():
        print(f"error: input ROM not found: {src_path}", file=sys.stderr)
        return 2

    out_path: Path | None = None
    if args.stage_dir is not None:
        out_path = args.stage_dir / args.output_name
        for candidate in (args.stage_dir, out_path):
            reason = is_protected_write_target(candidate)
            if reason is not None:
                print(f"error: {reason}", file=sys.stderr)
                return 3
        if out_path.resolve() == src_path.resolve():
            print(f"error: staged output resolves to input --rom: {out_path}", file=sys.stderr)
            return 3

    raw = src_path.read_bytes()
    before_sha = hashlib.sha256(raw).hexdigest()
    buf = bytearray(raw)
    try:
        actions = plan_and_apply(buf, revert=args.revert, d1_restore_item=args.d1_restore)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4

    after_sha = hashlib.sha256(bytes(buf)).hexdigest()
    if args.revert:
        mode_label = "revert-stage" if out_path is not None else "revert-dry-run"
    else:
        mode_label = "stage" if out_path is not None else "dry-run"
    if out_path is not None:
        args.stage_dir.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(buf)

    payload = {
        "mode": mode_label,
        "input_rom": str(src_path),
        "staged_rom": str(out_path) if out_path is not None else None,
        "input_sha256": before_sha,
        "output_sha256": after_sha,
        "actions": actions,
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"[{mode_label}] input={src_path} sha256={before_sha[:12]} -> {after_sha[:12]}")
        if out_path is not None:
            print(f"[{mode_label}] wrote staged copy: {out_path}")
        for act in actions:
            print(
                f"  {act['status']:15s} {act['name']:22s} {act['pc_offset']} "
                f"{act['before']}->{act['after']} | {act['rationale']}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
