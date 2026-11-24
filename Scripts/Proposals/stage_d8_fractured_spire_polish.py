#!/usr/bin/env python3
"""Reversible D8 Fractured Spire layout & encounter polish stager (private ROM only).

Stages non-destructive layout polish atop a D8 Fractured Spire ROM (live base
8dd7665031e8 / 2b14c1a25c87 or compatible):

  1. Cleans stale vanilla/D9 foreign header links so `z3ed dungeon-graph` for
     Dungeon ID $04 has zero dangling edges:
       - $0A7: holewarp $17 -> $90; stairs [$95,$0B,$05,$08] -> [$95,$00,$00,$00]
       - $0A6: stairs [$A0,$00,$06,$05] -> [$A0,$00,$00,$00]
       - $096: holewarp $0E -> $90; stairs [$24,$00,$33,$00] -> [$00,$00,$00,$00]
  2. Populates the 3 empty D8 puzzle/vault rooms ($91, $A0, $B0) with <= 3
     spriteset-native enemies per room via `z3ed dungeon-place-sprite` COW:
       - $91 (spr=$0A): 2x 0x61 Beamos at (10,8) NW and (22,10) NE
       - $A0 (spr=$24): 0x9B Wizzrobe at (6,22) SW, 0xA7 Stalfos at (20,6) NE & (21,24) SE
       - $B0 (spr=$24): 0xA7 Stalfos at (7,6) NW & (24,24) SE, 0x9B Wizzrobe at (11,20) SW
  3. Supports exact CAS-guarded `--mode revert --rollback <json>`.

Safety:
  - Exits with code 3 if `--rom` targets `.yazeproj` or shared `Roms/`.
  - Preserves Bank $09:EABC..EB09 and Bank $5DC000..5DDFFF untouched.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts/Rooms"))
sys.path.insert(0, str(ROOT / "Scripts/Proposals"))

import sky_d8_room_writer as W  # noqa: E402
import stage_wind_tribe_temple_room as swt  # noqa: E402

D8_ROOMS = (0x90, 0x91, 0x92, 0x93, 0x94, 0x95, 0xA0, 0xB0, 0xA7, 0xA6, 0x96)

# Expected stale foreign header links -> clean D8-internal values
# (room_id, expected_hole, new_hole, expected_stairs, new_stairs)
HEADER_LINK_CLEANUPS: tuple[tuple[int, int, int, tuple[int, int, int, int], tuple[int, int, int, int]], ...] = (
    (0xA7, 0x17, 0x90, (0x95, 0x0B, 0x05, 0x08), (0x95, 0x00, 0x00, 0x00)),
    (0xA6, 0x90, 0x90, (0xA0, 0x00, 0x06, 0x05), (0xA0, 0x00, 0x00, 0x00)),
    (0x96, 0x0E, 0x90, (0x24, 0x00, 0x33, 0x00), (0x00, 0x00, 0x00, 0x00)),
)

# Spriteset-validated placements for empty D8 combat/puzzle rooms:
#   $91 uses spr=$0A (sheets $2F,$0F,$2E,$52 -> 0x61 Beamos on $2F)
#   $A0/$B0 use spr=$24 (sheets $1F,$0D,$29,$52 -> 0x9B Wizzrobe, 0xA7 Stalfos on $0D)
SPRITE_PLACEMENTS: tuple[tuple[int, int, int, int, int, str], ...] = (
    (0x091, 0x61, 10, 8, 0, "Beamos NW"),
    (0x091, 0x61, 22, 10, 0, "Beamos NE"),
    (0x0A0, 0x9B, 6, 22, 0, "Wizzrobe SW"),
    (0x0A0, 0xA7, 20, 6, 0, "Stalfos NE"),
    (0x0A0, 0xA7, 21, 24, 0, "Stalfos SE"),
    (0x0B0, 0xA7, 7, 6, 0, "Stalfos NW"),
    (0x0B0, 0x9B, 11, 20, 0, "Wizzrobe SW Big Key"),
    (0x0B0, 0xA7, 24, 24, 0, "Stalfos SE"),
)

# Protected Bank $09 Jabu/Option-1 range ($09:EABC..$09:EB09 -> PC 0x04EABC..0x04EB0A)
PROTECTED_BANK09_SPAN = (0x04EABC, 0x04EB0A)


class SafetyError(RuntimeError):
    """Raised when a forbidden live/shared ROM path is targeted."""


def assert_safe_rom_path(path: Path) -> None:
    resolved = path.resolve()
    text = str(resolved)
    if (
        "/Roms/" in text
        or resolved.parent.name == "Roms"
        or (ROOT / "Roms").resolve() in resolved.parents
        or ".yazeproj" in text
    ):
        raise SafetyError(
            f"Refusing to mutate protected/live ROM target: {resolved}\n"
            "Target a private scratch copy instead."
        )


def read_room_header_pc(rom: bytes | bytearray, room_id: int) -> int:
    bank = rom[W.HEADER_BANK_PC]
    slot = W.snes_to_pc((bank << 16) | 0x8000) + room_id * 2
    ptr = rom[slot] | (rom[slot + 1] << 8)
    return W.snes_to_pc((bank << 16) | ptr)


def read_room_sprite_list(rom: bytes | bytearray, room_id: int) -> tuple[int, list[tuple[int, int, int]]]:
    ptr = struct.unpack_from("<H", rom, W.SPRITE_TABLE_PC + room_id * 2)[0]
    spc = W.snes_to_pc((W.SPRITE_BANK << 16) | ptr)
    cur = spc + 1
    out = []
    while rom[cur] != 0xFF and cur - spc < 0x100:
        b0, b1, sid = rom[cur : cur + 3]
        y = b0 & 0x1F
        x = b1 & 0x1F
        out.append((sid, x, y))
        cur += 3
    return spc, out


def apply_polish(rom_path: Path, rollback_path: Path, z3ed_bin: Path, *, dry_run: bool = False) -> dict[str, Any]:
    assert_safe_rom_path(rom_path)
    if not rom_path.is_file():
        raise FileNotFoundError(f"ROM not found: {rom_path}")

    pre_bytes = rom_path.read_bytes()
    pre_sha = hashlib.sha256(pre_bytes).hexdigest()

    with tempfile.TemporaryDirectory(prefix="d8_polish_") as td:
        tmp = Path(td)
        work_rom = tmp / "work.sfc"
        work_rom.write_bytes(pre_bytes)
        manifest_path = swt.build_clean_manifest(work_rom, tmp / "manifest.json")

        # 1. Verify target rooms start empty (prevent stacked duplicate sprites)
        for rid in (0x091, 0x0A0, 0x0B0):
            _, existing = read_room_sprite_list(pre_bytes, rid)
            if existing:
                raise RuntimeError(
                    f"Room 0x{rid:03X} already has {len(existing)} sprite(s): {existing}"
                )

        # 2. Clean stale foreign header links (CAS-guarded)
        buf = bytearray(pre_bytes)
        header_changes = []
        for rid, exp_hole, new_hole, exp_stairs, new_stairs in HEADER_LINK_CLEANUPS:
            hpc = read_room_header_pc(buf, rid)
            hole = buf[hpc + 9]
            stairs = tuple(buf[hpc + 10 : hpc + 14])
            if hole != exp_hole:
                raise ValueError(
                    f"Room 0x{rid:03X} holewarp CAS mismatch: expected 0x{exp_hole:02X}, got 0x{hole:02X}"
                )
            if stairs != exp_stairs:
                raise ValueError(
                    f"Room 0x{rid:03X} stairs CAS mismatch: expected {exp_stairs}, got {stairs}"
                )
            buf[hpc + 9] = new_hole
            buf[hpc + 10 : hpc + 14] = bytes(new_stairs)
            header_changes.append({
                "room": f"0x{rid:03X}",
                "header_pc": f"0x{hpc:06X}",
                "hole": [f"0x{exp_hole:02X}", f"0x{new_hole:02X}"],
                "stairs": [[f"0x{s:02X}" for s in exp_stairs], [f"0x{s:02X}" for s in new_stairs]],
            })
        work_rom.write_bytes(buf)

        # 3. Place spriteset-validated enemies in $91, $A0, $B0 via z3ed COW
        sprite_reports = []
        for rid, sid, x, y, subtype, label in SPRITE_PLACEMENTS:
            res = subprocess.run(
                [
                    str(z3ed_bin),
                    "dungeon-place-sprite",
                    f"--rom={work_rom}",
                    f"--room=0x{rid:03X}",
                    f"--id=0x{sid:02X}",
                    f"--x={x}",
                    f"--y={y}",
                    f"--subtype={subtype}",
                    "--layer=0",
                    f"--manifest={manifest_path}",
                    "--write",
                    "--format=json",
                ],
                capture_output=True,
                text=True,
            )
            if res.returncode != 0:
                raise RuntimeError(
                    f"z3ed dungeon-place-sprite failed on 0x{rid:03X} ({label}):\n{res.stdout}\n{res.stderr}"
                )
            rep = json.loads(res.stdout).get("Place Sprite", {})
            if not rep.get("verified_reload"):
                raise RuntimeError(f"Sprite placement failed reload verify on 0x{rid:03X}: {rep}")
            sprite_reports.append({
                "room": f"0x{rid:03X}",
                "label": label,
                "sprite_id": f"0x{sid:02X}",
                "x": x,
                "y": y,
                "planned_snes": rep.get("planned_snes_address"),
                "sprites_after": rep.get("sprites_after"),
            })

        post_bytes = work_rom.read_bytes()

        # 4. Protected-region invariance guards
        a0, a1 = PROTECTED_BANK09_SPAN
        if post_bytes[a0:a1] != pre_bytes[a0:a1]:
            raise RuntimeError("INVARIANT VIOLATION: Bank $09:EABC..EB09 was modified!")
        if post_bytes[0x2EC000:0x2EE000] != pre_bytes[0x2EC000:0x2EE000]:
            raise RuntimeError("INVARIANT VIOLATION: Bank $5DC000..5DDFFF was modified!")

        # Verify distinct Bank $09 streams for $91/$A0/$B0 (no alias left on $D502)
        ptrs = {rid: read_room_sprite_list(post_bytes, rid)[0] for rid in (0x91, 0xA0, 0xB0)}
        if len(set(ptrs.values())) != 3 or any(p == 0x04D502 for p in ptrs.values()):
            raise RuntimeError(f"Sprite stream pointer aliasing detected: {ptrs}")

        post_sha = hashlib.sha256(post_bytes).hexdigest()
        patches = swt.compute_diff_patches(pre_bytes, post_bytes)

        if not dry_run:
            tmp_out = rom_path.with_suffix(rom_path.suffix + ".tmp")
            tmp_out.write_bytes(post_bytes)
            tmp_out.replace(rom_path)

            rollback_data = {
                "schema": "oos_cas_rollback_v1",
                "script": "stage_d8_fractured_spire_polish.py",
                "rooms": [f"0x{r:03X}" for r in D8_ROOMS],
                "pre_sha256": pre_sha,
                "post_sha256": post_sha,
                "patch_count": len(patches),
                "changed_bytes": sum(p["length"] for p in patches),
                "patches": patches,
            }
            rollback_path.parent.mkdir(parents=True, exist_ok=True)
            rollback_path.write_text(json.dumps(rollback_data, indent=2), encoding="utf-8")

    return {
        "status": "dry_run" if dry_run else "applied",
        "rom": str(rom_path),
        "pre_sha256": pre_sha,
        "post_sha256": post_sha,
        "rollback": None if dry_run else str(rollback_path),
        "header_cleanups": header_changes,
        "sprite_placements": sprite_reports,
        "changed_bytes": sum(p["length"] for p in patches),
    }


def revert_polish(rom_path: Path, rollback_path: Path) -> dict[str, Any]:
    assert_safe_rom_path(rom_path)
    return swt.revert_wind_tribe_temple(rom_path, rollback_path)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", required=True, type=Path, help="Private target ROM copy")
    parser.add_argument("--mode", choices=("apply", "revert"), default="apply")
    parser.add_argument("--rollback", type=Path, default=None, help="CAS rollback JSON path")
    parser.add_argument("--z3ed", type=str, default=None, help="Explicit z3ed path")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    rollback_path = args.rollback or args.rom.with_suffix(args.rom.suffix + ".d8_polish.rollback.json")
    try:
        if args.mode == "apply":
            z3ed_bin = swt.find_z3ed_bin(args.z3ed)
            res = apply_polish(args.rom, rollback_path, z3ed_bin, dry_run=args.dry_run)
        else:
            res = revert_polish(args.rom, rollback_path)
        print(json.dumps(res, indent=2))
        return 0
    except SafetyError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
