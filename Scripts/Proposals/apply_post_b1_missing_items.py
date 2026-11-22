#!/usr/bin/env python3
"""Staged proposal script for post-Beta-1 missing progression items & metadata fixes.

NEVER edits the live yaze project ROM (Oracle-of-Secrets.yazeproj/rom) or repo Roms/oos*.sfc.
Reads --rom strictly read-only, runs in --dry-run by default (zero writes), and when
--stage-dir is provided writes only to a staged copy inside --stage-dir.

Proposed placements / metadata fixes:
  1. Bow Lv1 ($0B): chest[37] Rm $0066 (D3 Kalyxo Castle) $25 -> $0B
     (keeps D1 Rm $002A Blue Boomerang $0C and Rm $0053 Lamp $12 untouched).
  2. Titan's Mitt ($1C): chest[57] Rm $0099 (D6 Goron Mines SE Hall) $44 -> $1C.
  3. Mirror Shield ($06): chest[47] Rm $007C (Fortress of Secrets 1/5) $44 -> $06.
  4. Red Boomerang ($2A): chest[75] Rm $00D8 (D6 Goron Mines Pre-Boss) $41 -> $2A.
  5. Bottle #2 ($16): chest[79] Rm $00E8 (Mountain Cave) $41 -> $16.
  6. Bottle #3 ($16): chest[95] Rm $011E (Overworld Cave Ent $55) $36 -> $16.
  7. Bottle #4 ($16): chest[93] Rm $011C (Overworld Cave/Shop Ent $53/$54) $46 -> $16.
  8. Potion Shop Rm $0109 header dark bit ($22:90FE / PC 0x1110FE): 0x01 -> 0x00 (is_dark = false).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Sequence

LIVE_YAZE_DIR = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj")
LIVE_ROMS_DIR = Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms")
REPO_ROMS_DIR = Path(__file__).resolve().parents[2] / "Roms"

CHEST_TABLE_PC = 0x00E96E          # $01:E96E (up to 168 * 3-byte records)
CHEST_RECORD_COUNT = 168
CHEST_SIZE_OPERAND_PC = 0x00EBF6   # $01:EBF6 (`CPX.w #$01F8` / `$01F5` or `JML` at $01:EBF5)
ROOM_HDR_PTR_OPERAND_BANK_PC = 0x0B5E7  # $01:B5E7 -> Bank $22
ROOM_HDR_PTR_TABLE_PC = 0x110000        # $22:8000 (2 bytes/room -> bank offset)


@dataclass(frozen=True)
class ChestPatch:
    name: str
    slot_index: int
    room_id: int
    big_chest: int
    expected_before: int
    new_item: int
    rationale: str
    occurrence: int = 0

    @property
    def room_word(self) -> int:
        return (self.room_id & 0x7FFF) | ((self.big_chest & 1) << 15)


def resolve_chest_record_count(rom_data: bytearray | bytes) -> int:
    """Resolve live chest table record count (handles compacted tables via $01:EBF5/$01:EBF6)."""
    hook_pc = CHEST_SIZE_OPERAND_PC - 1
    op = rom_data[hook_pc]
    byte_count = 0
    if op == 0xE0:
        byte_count = rom_data[CHEST_SIZE_OPERAND_PC] | (rom_data[CHEST_SIZE_OPERAND_PC + 1] << 8)
    elif op == 0x5C:
        target_snes = rom_data[hook_pc + 1] | (rom_data[hook_pc + 2] << 8) | (rom_data[hook_pc + 3] << 16)
        target_pc = ((target_snes >> 16) & 0x7F) * 0x8000 + ((target_snes & 0xFFFF) - 0x8000)
        if 0 <= target_pc + 2 < len(rom_data) and rom_data[target_pc] == 0xE0:
            byte_count = rom_data[target_pc + 1] | (rom_data[target_pc + 2] << 8)
    if byte_count > 0 and byte_count % 3 == 0 and byte_count <= CHEST_RECORD_COUNT * 3:
        return byte_count // 3
    return CHEST_RECORD_COUNT


def resolve_chest_slot_index(rom_data: bytearray | bytes, patch: ChestPatch, record_count: int) -> int:
    """Find the target chest index by `(room_word, occurrence)` across uncompacted or compacted tables."""
    matches: list[int] = []
    for idx in range(record_count):
        rec_pc = CHEST_TABLE_PC + idx * 3
        actual_word = rom_data[rec_pc] | (rom_data[rec_pc + 1] << 8)
        if actual_word == patch.room_word:
            matches.append(idx)
    if patch.occurrence < len(matches):
        return matches[patch.occurrence]
    raise ValueError(
        f"{patch.name}: could not locate occurrence #{patch.occurrence} of room_word "
        f"0x{patch.room_word:04X} across {record_count} chest records (found={matches})"
    )


@dataclass(frozen=True)
class BytePatch:
    name: str
    pc_offset: int
    expected_before: bytes
    new_bytes: bytes
    guard_offset: int | None
    guard_expected: bytes | None
    rationale: str


CHEST_PATCHES: tuple[ChestPatch, ...] = (
    ChestPatch(
        name="bow-lv1-d3-rm0066",
        slot_index=37,
        room_id=0x0066,
        big_chest=0,
        expected_before=0x25,
        new_item=0x0B,
        rationale="Bow Lv1 ($0B) placed in D3 Rm $0066 chest[37] ($25 -> $0B)",
    ),
    ChestPatch(
        name="titans-mitt-d6-rm0099",
        slot_index=57,
        room_id=0x0099,
        big_chest=0,
        expected_before=0x44,
        new_item=0x1C,
        rationale="Titan's Mitt ($1C) placed in D6 SE Hall Rm $0099 chest[57] ($44 -> $1C)",
    ),
    ChestPatch(
        name="mirror-shield-fos-rm007c",
        slot_index=47,
        room_id=0x007C,
        big_chest=0,
        expected_before=0x44,
        new_item=0x06,
        rationale="Mirror Shield ($06) placed in Fortress Rm $007C chest[47] ($44 -> $06)",
    ),
    ChestPatch(
        name="red-boomerang-d6-rm00d8",
        slot_index=75,
        room_id=0x00D8,
        big_chest=0,
        expected_before=0x41,
        new_item=0x2A,
        rationale="Red Boomerang ($2A) placed in D6 Pre-Boss Rm $00D8 chest[75] ($41 -> $2A)",
    ),
    ChestPatch(
        name="bottle-2-mountain-cave-rm00e8",
        slot_index=79,
        room_id=0x00E8,
        big_chest=0,
        expected_before=0x41,
        new_item=0x16,
        rationale="Bottle #2 ($16) placed in Mountain Cave Rm $00E8 chest[79] ($41 -> $16)",
    ),
    ChestPatch(
        name="bottle-3-ow-cave-rm011e",
        slot_index=95,
        room_id=0x011E,
        big_chest=0,
        expected_before=0x36,
        new_item=0x16,
        rationale="Bottle #3 ($16) placed in Overworld Cave Rm $011E chest[95] ($36 -> $16)",
    ),
    ChestPatch(
        name="bottle-4-bomb-shop-rm011c",
        slot_index=93,
        room_id=0x011C,
        big_chest=0,
        expected_before=0x46,
        new_item=0x16,
        rationale="Bottle #4 ($16) placed in Rm $011C chest[93] ($46 -> $16)",
    ),
)

def resolve_room_header_pc(rom_data: bytearray | bytes, room_id: int) -> int:
    """Resolve room header PC offset via expanded Bank $22 pointer table at $22:8000."""
    hdr_bank = rom_data[ROOM_HDR_PTR_OPERAND_BANK_PC]
    if hdr_bank != 0x22:
        raise ValueError(f"Unexpected room header bank 0x{hdr_bank:02X} at PC 0x{ROOM_HDR_PTR_OPERAND_BANK_PC:06X}")
    ptr_pc = ROOM_HDR_PTR_TABLE_PC + room_id * 2
    ptr = rom_data[ptr_pc] | (rom_data[ptr_pc + 1] << 8)
    if ptr < 0x8000:
        raise ValueError(f"Unexpected LoROM header ptr 0x{ptr:04X} for Rm 0x{room_id:04X}")
    return (hdr_bank & 0x7F) * 0x8000 + (ptr - 0x8000)


def build_byte_patches(rom_data: bytearray | bytes) -> tuple[BytePatch, ...]:
    rm0109_hdr_pc = resolve_room_header_pc(rom_data, 0x0109)
    return (
        BytePatch(
            name="potion-shop-rm0109-clear-dark",
            pc_offset=rm0109_hdr_pc,
            expected_before=bytes([0x01]),
            new_bytes=bytes([0x00]),
            guard_offset=rm0109_hdr_pc + 1,
            guard_expected=bytes([0x05, 0x03, 0x05]),
            rationale=f"Potion Shop Rm $0109 header byte 0 (PC 0x{rm0109_hdr_pc:06X}): 0x01 -> 0x00 (is_dark = false)",
        ),
    )


def is_protected_write_target(path: Path) -> str | None:
    """Return a reason string if writing to path could touch live or shared ROMs."""
    resolved = path.resolve()
    protected_dirs = (LIVE_YAZE_DIR.resolve(), LIVE_ROMS_DIR.resolve(), REPO_ROMS_DIR.resolve())
    for pdir in protected_dirs:
        if resolved == pdir or pdir in resolved.parents:
            return f"Refusing write inside protected path {pdir}: {resolved}"
    if re.match(r"^oos\d+.*\.sfc$", resolved.name, re.IGNORECASE):
        if any(parent.name == "Roms" for parent in resolved.parents):
            return f"Refusing write to shared Roms/oos*.sfc target: {resolved}"
    if resolved.name == "rom" and "Oracle-of-Secrets.yazeproj" in resolved.parts:
        return f"Refusing write to live .yazeproj ROM: {resolved}"
    return None


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def plan_and_apply(rom_data: bytearray) -> list[dict[str, object]]:
    """Validate guards and compute/apply all proposed edits in-memory."""
    results: list[dict[str, object]] = []
    min_len = max(
        CHEST_TABLE_PC + CHEST_RECORD_COUNT * 3,
        ROOM_HDR_PTR_TABLE_PC + 0x0140 * 2,
    )
    if len(rom_data) < min_len:
        raise ValueError(f"ROM size 0x{len(rom_data):X} smaller than required 0x{min_len:X}")
    record_count = resolve_chest_record_count(rom_data)
    byte_patches = build_byte_patches(rom_data)

    for patch in CHEST_PATCHES:
        slot_index = resolve_chest_slot_index(rom_data, patch, record_count)
        rec_pc = CHEST_TABLE_PC + slot_index * 3
        item_pc = rec_pc + 2
        cur_item = rom_data[item_pc]
        if cur_item == patch.expected_before:
            status = "pending_apply"
            rom_data[item_pc] = patch.new_item
        elif cur_item == patch.new_item:
            status = "already_applied"
        else:
            raise ValueError(
                f"{patch.name}: unexpected item 0x{cur_item:02X} at chest[{slot_index}] PC 0x{item_pc:06X} "
                f"(expected 0x{patch.expected_before:02X} or 0x{patch.new_item:02X})"
            )
        results.append(
            {
                "name": patch.name,
                "kind": "chest",
                "slot_index": slot_index,
                "pc_offset": f"0x{item_pc:06X}",
                "before": f"0x{cur_item:02X}",
                "after": f"0x{patch.new_item:02X}",
                "status": status,
                "rationale": patch.rationale,
            }
        )

    for bpatch in byte_patches:
        if bpatch.guard_offset is not None and bpatch.guard_expected is not None:
            actual_guard = bytes(rom_data[bpatch.guard_offset : bpatch.guard_offset + len(bpatch.guard_expected)])
            if actual_guard != bpatch.guard_expected:
                raise ValueError(
                    f"{bpatch.name}: guard bytes mismatch at PC 0x{bpatch.guard_offset:06X}: "
                    f"expected {bpatch.guard_expected.hex()}, got {actual_guard.hex()}"
                )
        cur_bytes = bytes(rom_data[bpatch.pc_offset : bpatch.pc_offset + len(bpatch.new_bytes)])
        if cur_bytes == bpatch.expected_before:
            status = "pending_apply"
            rom_data[bpatch.pc_offset : bpatch.pc_offset + len(bpatch.new_bytes)] = bpatch.new_bytes
        elif cur_bytes == bpatch.new_bytes:
            status = "already_applied"
        else:
            raise ValueError(
                f"{bpatch.name}: unexpected bytes {cur_bytes.hex()} at PC 0x{bpatch.pc_offset:06X} "
                f"(expected {bpatch.expected_before.hex()} or {bpatch.new_bytes.hex()})"
            )
        results.append(
            {
                "name": bpatch.name,
                "kind": "byte_patch",
                "pc_offset": f"0x{bpatch.pc_offset:06X}",
                "before": f"0x{cur_bytes.hex()}",
                "after": f"0x{bpatch.new_bytes.hex()}",
                "status": status,
                "rationale": bpatch.rationale,
            }
        )

    return results


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rom", required=True, type=Path, help="Input ROM path (opened read-only, never modified)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and report proposed edits with zero filesystem writes (default mode)",
    )
    mode.add_argument(
        "--stage-dir",
        type=Path,
        default=None,
        help="Copy --rom into this staging directory and apply edits only to the staged copy",
    )
    parser.add_argument(
        "--output-name",
        default="patched_post_b1_proposal.sfc",
        help="Filename to write inside --stage-dir (default: %(default)s)",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON summary to stdout")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    src_path: Path = args.rom
    if not src_path.is_file():
        print(f"error: input ROM not found: {src_path}", file=sys.stderr)
        return 2

    src_reason = is_protected_write_target(src_path)
    # Reading a read-only copy is allowed; staging into a protected path is forbidden.
    if args.stage_dir is not None:
        stage_dir: Path = args.stage_dir
        out_path = stage_dir / args.output_name
        for candidate in (stage_dir, out_path):
            reason = is_protected_write_target(candidate)
            if reason is not None:
                print(f"error: {reason}", file=sys.stderr)
                return 3
        if out_path.resolve() == src_path.resolve():
            print(f"error: staged output resolves to input --rom: {out_path}", file=sys.stderr)
            return 3
    else:
        out_path = None
        if src_reason is not None and not args.dry_run:
            # Even in implicit default dry-run we never write; just note read-only mode.
            pass

    raw = src_path.read_bytes()
    before_sha = sha256_bytes(raw)
    buf = bytearray(raw)
    try:
        actions = plan_and_apply(buf)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4

    after_sha = sha256_bytes(bytes(buf))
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
        "patch_count": len(actions),
        "actions": actions,
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"[{mode_label}] input={src_path} sha256={before_sha[:12]} -> {after_sha[:12]}")
        if out_path is not None:
            print(f"[{mode_label}] wrote staged copy: {out_path}")
        for act in actions:
            print(f"  {act['status']:15s} {act['name']:30s} {act['pc_offset']} {act['before']}->{act['after']} | {act['rationale']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
