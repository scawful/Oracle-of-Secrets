#!/usr/bin/env python3
"""Apply Glacia Estate House visual polish: replace 3 unnecessary 0x011C Minish Shrink Pots.

Targets ONLY the 3 redundant Minish shrink pots (0x011C) inside D5 Glacia Estate:
  1. Room $00DB PC 0x0FC997 (14,46) 0x011C -> (15,47) 0x00BC Classic Manor Ceramic Pot
  2. Room $00DB PC 0x0FC99A (46,46) 0x011C -> (47,47) 0x00BC Classic Manor Ceramic Pot
  3. Room $00BB PC 0x0FD37F (14,47) 0x011C -> (14,47) 0x00DC Walkable Woven Carpet Inlay

Strict guarantees:
- Exact 3-byte in-place object swaps only; doors, sprites, chests, pot_item tables,
  Room $00CB 0x011D objects, and stream pointers stay completely untouched.
- Idempotent: safely verifies already-patched ROMs without failing or double-mutating.
- Refuses any write to live Oracle-of-Secrets.yazeproj, shared Roms/, or DevBuilds/.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import shutil
import sys


LIVE_YAZEPROJ = Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj"
REPO_ROOT = Path(__file__).resolve().parents[2]
FORBIDDEN_DIRS = (
    LIVE_YAZEPROJ.resolve(),
    (REPO_ROOT / "Roms").resolve(),
    Path.home().joinpath("src/hobby/oracle-of-secrets/Roms").resolve(),
    Path.home().joinpath("src/hobby/oracle-of-secrets/DevBuilds").resolve(),
)


@dataclass(frozen=True)
class PatchOp:
    name: str
    room: int
    pc: int
    expected_old: bytes
    new_bytes: bytes
    old_desc: str
    new_desc: str


PATCH_OPS: tuple[PatchOp, ...] = (
    PatchOp(
        name="rm_00db_sw_minish_pot_to_manor_vase",
        room=0x00DB,
        pc=0x0FC997,
        expected_old=bytes((0xFC, 0xEB, 0x9C)),  # T2 0x011C at (14, 46)
        new_bytes=bytes((0x3C, 0xBC, 0xBC)),     # T1 0x00BC (sz=0) at (15, 47)
        old_desc="0x011C Minish Shrink Pot at (14,46)",
        new_desc="0x00BC Classic Manor Ceramic Pot at (15,47)",
    ),
    PatchOp(
        name="rm_00db_se_minish_pot_to_manor_vase",
        room=0x00DB,
        pc=0x0FC99A,
        expected_old=bytes((0xFE, 0xEB, 0x9C)),  # T2 0x011C at (46, 46)
        new_bytes=bytes((0xBC, 0xBC, 0xBC)),     # T1 0x00BC (sz=0) at (47, 47)
        old_desc="0x011C Minish Shrink Pot at (46,46)",
        new_desc="0x00BC Classic Manor Ceramic Pot at (47,47)",
    ),
    PatchOp(
        name="rm_00bb_carpet_minish_pot_to_woven_inlay",
        room=0x00BB,
        pc=0x0FD37F,
        expected_old=bytes((0xFC, 0xEB, 0xDC)),  # T2 0x011C at (14, 47)
        new_bytes=bytes((0x38, 0xBC, 0xDC)),     # T1 0x00DC (sz=0) at (14, 47)
        old_desc="0x011C Minish Shrink Pot at (14,47)",
        new_desc="0x00DC Walkable Woven Carpet Inlay at (14,47)",
    ),
)

# Guard bytes: Rm 0x00CB 0x011D (50,5) & (44,5) must stay untouched.
UNTOUCHED_GUARDS: tuple[tuple[str, int, bytes], ...] = (
    ("rm_00cb_011d_50_5", 0x0FE796, bytes((0xFF, 0x21, 0x5D))),
    ("rm_00cb_011d_44_5", 0x0FE799, bytes((0xFE, 0xC1, 0x5D))),
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def refuse_unsafe_write(target: Path) -> None:
    resolved = target.resolve()
    for forbidden in FORBIDDEN_DIRS:
        if resolved == forbidden or forbidden in resolved.parents:
            raise SystemExit(f"REFUSING to write protected path: {resolved} (inside {forbidden})")


def apply_to_rom(
    rom_path: Path,
    *,
    dry_run: bool = False,
    stage_dir: Path | None = None,
) -> dict:
    if not rom_path.is_file():
        raise FileNotFoundError(f"Missing ROM: {rom_path}")

    target_path = rom_path
    if stage_dir is not None:
        refuse_unsafe_write(stage_dir / rom_path.name)
        stage_dir.mkdir(parents=True, exist_ok=True)
        staged = stage_dir / rom_path.name
        if not dry_run:
            shutil.copy2(rom_path, staged)
        target_path = staged
    elif not dry_run:
        refuse_unsafe_write(target_path)

    buf = bytearray(rom_path.read_bytes())
    pre_sha = sha256_bytes(bytes(buf))

    # Verify Room 0x00CB 0x011D preservation guards if present at standard base offsets.
    guard_status = []
    for gname, gpc, gbytes in UNTOUCHED_GUARDS:
        actual = bytes(buf[gpc : gpc + len(gbytes)])
        if actual != gbytes:
            raise ValueError(
                f"Guard mismatch {gname} at 0x{gpc:06X}: expected {gbytes.hex(' ')}, got {actual.hex(' ')}"
            )
        guard_status.append({"name": gname, "pc": f"0x{gpc:06X}", "ok": True})

    results = []
    mutated = False
    for op in PATCH_OPS:
        cur = bytes(buf[op.pc : op.pc + 3])
        if cur == op.new_bytes:
            state = "already_applied"
        elif cur == op.expected_old:
            state = "would_apply" if dry_run else "applied"
            if not dry_run:
                buf[op.pc : op.pc + 3] = op.new_bytes
                mutated = True
        else:
            raise ValueError(
                f"Unexpected bytes for {op.name} at PC 0x{op.pc:06X}: "
                f"expected {op.expected_old.hex(' ')} or {op.new_bytes.hex(' ')}, got {cur.hex(' ')}"
            )
        results.append(
            {
                "name": op.name,
                "room": f"0x{op.room:03X}",
                "pc": f"0x{op.pc:06X}",
                "before": op.expected_old.hex(" "),
                "after": op.new_bytes.hex(" "),
                "old_desc": op.old_desc,
                "new_desc": op.new_desc,
                "state": state,
            }
        )

    post_sha = sha256_bytes(bytes(buf))
    if not dry_run and (mutated or stage_dir is not None):
        refuse_unsafe_write(target_path)
        target_path.write_bytes(bytes(buf))

    return {
        "source_rom": str(rom_path),
        "target_rom": str(target_path),
        "dry_run": dry_run,
        "mutated": mutated,
        "pre_sha256": pre_sha,
        "post_sha256": post_sha,
        "ops": results,
        "untouched_guards": guard_status,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True, help="Source base ROM (.sfc or staged copy)")
    ap.add_argument("--stage-dir", type=Path, help="Optional staging dir: copies --rom here and writes copy only")
    ap.add_argument("--dry-run", action="store_true", help="Verify preimages and report changes without writing")
    ap.add_argument("--out-json", type=Path, help="Optional path to write JSON receipt")
    args = ap.parse_args(argv)

    # First check exact Room 0xCB 0x011D guard offsets dynamically before running
    receipt = apply_to_rom(args.rom, dry_run=args.dry_run, stage_dir=args.stage_dir)
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
