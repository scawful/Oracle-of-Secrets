#!/usr/bin/env python3
"""Reversible D8 Aether Spire Complete Staging Script (`$93/$A0/$B0` + 1F Chest Reorder + `$92` Red Mail).

Stages the complete D8 Aether Spire room & progression updates onto a PRIVATE copy
of an Oracle of Secrets base ROM (never live `.yazeproj/` or `Roms/`):

  1. Applies Wave 5 D8 native-object plans sequentially via `z3ed dungeon-apply-object-plan`:
       - `Data/dungeons/d8_aether_spire/room_093.plan.json` (B1 Gust Jar Web first lesson)
       - `Data/dungeons/d8_aether_spire/room_0A0.plan.json` (B2 Pipe Skyway Underside)
       - `Data/dungeons/d8_aether_spire/room_0B0.plan.json` (B2 Pipe Skyway + Big Key)
  2. Applies compare-and-swap D8 chest table updates at `$01:E96E` (`PC 0x00E96E`)
     per `TOWER_DESIGN_PASS.md` so 1F Big Chest `$92` opens cleanly with zero softlock
     and awards **Red Mail (`$23`)**:
       - `chest[107]` (`$0090` 1F Entry Hall):     `$33` (Map)     -> `$24` (Small Key #1)
       - `chest[103]` (`$0091` 1F Loomi Archive):  `$24` (Key)     -> `$25` (D8 Treasure Key / Compass)
       - `chest[104]` (`$8092` 1F Big Chest):      `$4D` (GustJar) -> `$23` (Red Mail)
       - `chest[105]` (`$0094` B1 Fissure Bridge): `$25` (Compass) -> `$33` (Secret Scroll / Map)
     Preserves untouched:
       - `chest[106]` (`$0095` = `$24` Small Key #2)
       - `chest[167]` (`$00B0` = `$32` Big Key)
  3. Supports compare-and-swap `--mode revert --rollback <file>` restoring exact
     pre-apply ROM SHA-256.
"""
from __future__ import annotations

import argparse
import json
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import stage_wind_tribe_temple_room as swt  # noqa: E402

DEFAULT_PLAN_DIR = ROOT / "Data" / "dungeons" / "d8_aether_spire"
D8_PLAN_SPECS: tuple[tuple[int, str], ...] = (
    (0x0093, "room_093.plan.json"),
    (0x00A0, "room_0A0.plan.json"),
    (0x00B0, "room_0B0.plan.json"),
)

CHEST_TABLE_PC = 0x00E96E  # SNES $01:E96E (168 entries x 3 bytes: <HB = room|(big<<15), item)

# (index, expected_room_word, expected_old_item, new_item, label)
D8_CHEST_UPDATES: tuple[tuple[int, int, int, int, str], ...] = (
    (107, 0x0090, 0x33, 0x24, "1F $90 Entry Hall -> Small Key #1"),
    (103, 0x0091, 0x24, 0x25, "1F $91 Loomi Archive -> D8 Treasure Key (Compass)"),
    (104, 0x8092, 0x4D, 0x23, "1F $92 Big Chest -> Red Mail"),
    (105, 0x0094, 0x25, 0x33, "B1 $94 Fissure Bridge -> Secret Scroll (Map)"),
)

# Preserved D8 chests (verified untouched)
D8_CHEST_PRESERVED: tuple[tuple[int, int, int, str], ...] = (
    (106, 0x0095, 0x24, "B1 $95 -> Small Key #2"),
    (167, 0x00B0, 0x32, "B2 $B0 -> Big Key"),
)


def apply_d8_chest_updates(rom: bytearray) -> list[dict[str, Any]]:
    """Apply CAS-guarded D8 chest updates and assert preserved entries."""
    # Pre-check EVERY entry before mutating anything
    for idx, exp_room, exp_old, _new_item, label in D8_CHEST_UPDATES:
        off = CHEST_TABLE_PC + idx * 3
        room_w, item_b = struct.unpack_from("<HB", rom, off)
        if room_w != exp_room:
            raise ValueError(
                f"Chest[{idx}] ({label}) room mismatch @ 0x{off:06X}: "
                f"expected 0x{exp_room:04X}, got 0x{room_w:04X}"
            )
        if item_b != exp_old:
            raise ValueError(
                f"Chest[{idx}] ({label}) CAS item mismatch @ 0x{off+2:06X}: "
                f"expected 0x{exp_old:02X}, got 0x{item_b:02X}"
            )

    for idx, exp_room, exp_item, label in D8_CHEST_PRESERVED:
        off = CHEST_TABLE_PC + idx * 3
        room_w, item_b = struct.unpack_from("<HB", rom, off)
        if room_w != exp_room or item_b != exp_item:
            raise ValueError(
                f"Preserved chest[{idx}] ({label}) mismatch @ 0x{off:06X}: "
                f"expected (0x{exp_room:04X}, 0x{exp_item:02X}), got (0x{room_w:04X}, 0x{item_b:02X})"
            )

    applied: list[dict[str, Any]] = []
    for idx, exp_room, exp_old, new_item, label in D8_CHEST_UPDATES:
        off = CHEST_TABLE_PC + idx * 3
        rom[off + 2] = new_item
        applied.append({
            "chest_index": idx,
            "pc_offset": f"0x{off:06X}",
            "room_word": f"0x{exp_room:04X}",
            "before_item": f"0x{exp_old:02X}",
            "after_item": f"0x{new_item:02X}",
            "label": label,
        })
    return applied


def apply_d8_complete(
    rom_path: Path,
    plan_dir: Path,
    rollback_path: Path,
    z3ed_bin: Path,
) -> dict[str, Any]:
    swt.assert_not_protected_path(rom_path)
    if not rom_path.is_file():
        raise FileNotFoundError(f"ROM not found: {rom_path}")

    pre_bytes = rom_path.read_bytes()
    pre_sha = swt.sha256_bytes(pre_bytes)

    with tempfile.TemporaryDirectory(prefix="stage_d8_complete_") as tmpdir:
        tmp = Path(tmpdir)
        work_rom = tmp / "work.sfc"
        work_rom.write_bytes(pre_bytes)
        manifest_path = swt.build_clean_manifest(work_rom, tmp / "manifest.json")

        plan_reports: list[dict[str, Any]] = []
        for room_id, filename in D8_PLAN_SPECS:
            plan_src = plan_dir / filename
            if not plan_src.is_file():
                raise FileNotFoundError(f"Missing D8 room plan: {plan_src}")
            plan_data = json.loads(plan_src.read_text(encoding="utf-8"))
            if int(plan_data.get("room", -1)) != room_id:
                raise ValueError(f"{filename} room={plan_data.get('room')} != 0x{room_id:03X}")
            cur_sha = swt.sha256_bytes(work_rom.read_bytes())
            plan_data["rom_sha256"] = cur_sha
            tmp_plan = tmp / filename
            tmp_plan.write_text(json.dumps(plan_data, indent=2), encoding="utf-8")

            res = subprocess.run(
                [
                    str(z3ed_bin), "dungeon-apply-object-plan",
                    f"--rom={work_rom}",
                    f"--room=0x{room_id:03X}",
                    f"--object-plan={tmp_plan}",
                    f"--manifest={manifest_path}",
                    "--write",
                ],
                capture_output=True,
                text=True,
            )
            if res.returncode != 0:
                raise RuntimeError(
                    f"z3ed dungeon-apply-object-plan failed on room 0x{room_id:03X}:\n"
                    f"{res.stdout}\n{res.stderr}"
                )
            rep = json.loads(res.stdout)
            plan_reports.append({
                "room": f"0x{room_id:03X}",
                "objects_before": rep.get("objects_before"),
                "objects_after": rep.get("objects_after"),
                "edit_count": rep.get("edit_count"),
                "verified_reload": rep.get("verified_reload"),
            })

        final_buf = bytearray(work_rom.read_bytes())
        chest_reports = apply_d8_chest_updates(final_buf)

        # Guard: Bank $5D Graveyard sheets ($5DC000..$5DDFFF, PC 0x2EC000..0x2EDFFF) untouched
        if final_buf[0x2EC000:0x2EE000] != pre_bytes[0x2EC000:0x2EE000]:
            raise RuntimeError("INVARIANT VIOLATION: Bank $5DC000..$5DDFFF was modified!")

        post_bytes = bytes(final_buf)
        post_sha = swt.sha256_bytes(post_bytes)
        patches = swt.compute_diff_patches(pre_bytes, post_bytes)

        tmp_out = rom_path.with_suffix(rom_path.suffix + ".tmp")
        tmp_out.write_bytes(post_bytes)
        tmp_out.replace(rom_path)

    rollback_data = {
        "schema": "oos_cas_rollback_v1",
        "script": "stage_d8_aether_spire_complete.py",
        "rooms": [f"0x{rid:03X}" for rid, _ in D8_PLAN_SPECS],
        "chests": chest_reports,
        "pre_sha256": pre_sha,
        "post_sha256": post_sha,
        "patch_count": len(patches),
        "changed_bytes": sum(p["length"] for p in patches),
        "patches": patches,
    }
    rollback_path.parent.mkdir(parents=True, exist_ok=True)
    rollback_path.write_text(json.dumps(rollback_data, indent=2), encoding="utf-8")

    return {
        "status": "applied",
        "rom": str(rom_path),
        "pre_sha256": pre_sha,
        "post_sha256": post_sha,
        "rollback": str(rollback_path),
        "plans": plan_reports,
        "chests": chest_reports,
        "changed_bytes": rollback_data["changed_bytes"],
    }


def revert_d8_complete(rom_path: Path, rollback_path: Path) -> dict[str, Any]:
    return swt.revert_wind_tribe_temple(rom_path, rollback_path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", required=True, type=Path, help="Private target ROM copy to stage/revert")
    parser.add_argument("--mode", choices=("apply", "revert"), default="apply")
    parser.add_argument("--plan-dir", type=Path, default=DEFAULT_PLAN_DIR, help="Directory with room_{093,0A0,0B0}.plan.json")
    parser.add_argument("--rollback", type=Path, default=None, help="CAS rollback receipt JSON path")
    parser.add_argument("--z3ed", type=str, default=None, help="Explicit z3ed binary path")
    args = parser.parse_args(argv)

    rollback_path = args.rollback or args.rom.with_suffix(args.rom.suffix + ".d8_complete.rollback.json")
    if args.mode == "apply":
        z3ed_bin = swt.find_z3ed_bin(args.z3ed)
        result = apply_d8_complete(args.rom, args.plan_dir, rollback_path, z3ed_bin)
    else:
        result = revert_d8_complete(args.rom, rollback_path)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
