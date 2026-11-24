#!/usr/bin/env python3
"""Stage D5 Glacia Estate audit & progression fixes on a private ROM copy.

Composed cleanly on top of stage_glacia_ice_chutes.py & stage_glacia_wave5_proposals.py:
  1. 0x0CB Great Hall (tag2=0x33): place 4x 0x0120 unlit torches at (44,8), (50,8),
     (44,11), (50,11) (vanilla $01:C629 requires >= 4 lit torches) and gate N(46,4)
     (-> 0x0BB SE) behind shutter 0x18 so Visit 1 proceeds E(58,15) 0x2E -> 0x0CC.
  2. Pre-Fire-Rod 0xA1 Freezor relocation: swap 0xA1 -> 0xB4 NightPoe (sub 0) in
     pre-Fire-Rod shutter rooms 0x0CD (14,2) & 0x0BE (23,18), and add 1x 0xA1 Freezor
     into deep post-Fire-Rod B2 vault 0x09E NE (23,10). Preserves all 44 upper-floor $EF.
  3. Compass ($25) / Secret Scroll ($33) swap & excess SK pot trim: move Compass ($25)
     to 0x0BE NW chest[67] (end of Act-1 loop, 4 rooms from 0x0CC Fire Rod), place
     Secret Scroll ($33) in 0x09E NW chest[57], and convert 3 of 5 excess 0x88 Small Key
     pots (0x0DD -> 0x0C Magic, 0x0BF -> 0x0E Fairy, 0x0CF -> 0x0C Magic).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile

PROPOSALS_DIR = Path(__file__).resolve().parent
if str(PROPOSALS_DIR) not in sys.path:
    sys.path.insert(0, str(PROPOSALS_DIR))

import stage_glacia_wave5_proposals as w5  # noqa: E402
import stage_dungeon_overhaul_20261123 as sdo  # noqa: E402

CHEST_TABLE_PC = 0x00E96E
CHEST_COUNT = 168


def _set_chest_item_cas(buf: bytearray, idx: int, expect_room: int, expect_item: int, new_item: int) -> str:
    pc = CHEST_TABLE_PC + idx * 3
    rw, item = struct.unpack_from("<HB", buf, pc)
    rid = rw & 0x7FFF
    if rid != expect_room:
        raise ValueError(f"chest[{idx}] room 0x{rid:03X} != expected 0x{expect_room:03X}")
    if item == new_item:
        return "already_applied"
    if item != expect_item:
        raise ValueError(f"chest[{idx}] (0x{rid:03X}) item 0x{item:02X} != expected 0x{expect_item:02X}")
    buf[pc + 2] = new_item & 0xFF
    return "applied"


def _swap_allowed_sprites_cas(
    buf: bytearray,
    rid: int,
    *,
    allowed_coords: set[tuple[int, int]],
    expect_id: int,
    new_id: int,
) -> str:
    """Swap all expect_id sprites at allowed_coords in rid -> new_id with fail-closed checks."""
    ptr = struct.unpack_from("<H", buf, sdo.SPRITE_PTR_TABLE_PC + rid * 2)[0]
    pc = 0x048000 + (ptr - 0x8000) + 1
    matched = 0
    changed = 0
    while buf[pc] != 0xFF:
        b0, b1, b2 = buf[pc], buf[pc + 1], buf[pc + 2]
        if b0 in (0xFE, 0xFD) and b2 == 0xE4:
            pc += 3
            continue
        coord = (b1 & 0x1F, b0 & 0x1F)
        if b2 == expect_id and coord not in allowed_coords:
            raise ValueError(
                f"Room 0x{rid:03X} has unexpected 0x{expect_id:02X} outside allowed coords at {coord}"
            )
        if coord in allowed_coords and b2 in (expect_id, new_id):
            matched += 1
            if b2 == expect_id:
                buf[pc + 2] = new_id & 0xFF
                changed += 1
        pc += 3
    if matched == 0:
        raise ValueError(
            f"Room 0x{rid:03X} missing sprite 0x{expect_id:02X}/0x{new_id:02X} at {sorted(allowed_coords)}"
        )
    return "applied" if changed else "already_applied"


def _swap_sprite_id_cas(
    buf: bytearray,
    rid: int,
    *,
    expect_x: int,
    expect_y: int,
    expect_id: int,
    new_id: int,
) -> str:
    ptr = struct.unpack_from("<H", buf, sdo.SPRITE_PTR_TABLE_PC + rid * 2)[0]
    pc = 0x048000 + (ptr - 0x8000) + 1
    while buf[pc] != 0xFF:
        b0, b1, b2 = buf[pc], buf[pc + 1], buf[pc + 2]
        if b0 in (0xFE, 0xFD) and b2 == 0xE4:
            pc += 3
            continue
        y = b0 & 0x1F
        x = b1 & 0x1F
        if x == expect_x and y == expect_y:
            if b2 == new_id:
                return "already_applied"
            if b2 != expect_id:
                raise ValueError(
                    f"Room 0x{rid:03X} sprite at ({x},{y}) is 0x{b2:02X}, expected 0x{expect_id:02X}"
                )
            buf[pc + 2] = new_id & 0xFF
            return "applied"
        pc += 3
    raise ValueError(f"Room 0x{rid:03X} missing sprite at ({expect_x},{expect_y})")


def _set_pot_cas_idempotent(
    buf: bytearray,
    rid: int,
    *,
    index: int,
    expect_pos: int,
    expect_item: int,
    new_item: int,
) -> str:
    ptr = struct.unpack_from("<H", buf, sdo.POT_PTR_TABLE_PC + rid * 2)[0]
    pc = sdo.POT_DATA_BANK_PC + (ptr - 0x8000) + index * 3
    cur_pos = struct.unpack_from("<H", buf, pc)[0]
    cur_item = buf[pc + 2]
    if cur_pos != expect_pos:
        raise ValueError(f"Room 0x{rid:03X} pot[{index}] pos 0x{cur_pos:04X} != 0x{expect_pos:04X}")
    if cur_item == new_item:
        return "already_applied"
    if cur_item != expect_item:
        raise ValueError(f"Room 0x{rid:03X} pot[{index}] item 0x{cur_item:02X} != 0x{expect_item:02X}")
    buf[pc + 2] = new_item & 0xFF
    return "applied"


def stage_audit_fixes(source_rom: Path, manifest_path: Path, work_dir: Path, z3ed: str = "z3ed") -> dict:
    work_dir.mkdir(parents=True, exist_ok=True)
    staged = work_dir / "glacia-audit-fixes.sfc"
    shutil.copyfile(source_rom, staged)
    staged.chmod(0o644)
    mf = manifest_path.resolve(strict=True)

    actions: list[dict[str, str]] = []

    # 1. 0x0CB tag2=0x33 restore/verification + 4x 0x0120 unlit torches + N(46,4) shutter 0x18
    cb_info = w5._run_z3ed(z3ed, staged, "dungeon-describe-room", "0xCB")
    cb_tag1 = cb_info["properties"]["tag1"]
    cb_tag2 = cb_info["properties"]["tag2"]
    if cb_tag2 == 0x00:
        buf = bytearray(staged.read_bytes())
        sdo.set_room_tags_cas(buf, 0x0CB, expect_tag1=cb_tag1, expect_tag2=0x00, tag2=0x33)
        staged.write_bytes(buf)
        if w5._run_z3ed(z3ed, staged, "dungeon-describe-room", "0xCB")["properties"]["tag2"] != 0x33:
            raise ValueError("0xCB tag2 failed cold readback after restore to 0x33")
        actions.append({"room": "0xCB", "op": "restore_tag2_0x33", "status": "applied"})
    elif cb_tag2 == 0x33:
        actions.append({"room": "0xCB", "op": "restore_tag2_0x33", "status": "already_applied"})
    else:
        raise ValueError(f"0xCB expected tag2 in (0x00, 0x33), got {cb_tag2:#04x}")
    for tx, ty in ((44, 8), (50, 8), (44, 11), (50, 11)):
        actions.append({
            "room": "0xCB",
            "op": f"place_torch_0x0120_{tx}_{ty}",
            "status": w5._place_if_missing(z3ed, staged, mf, "0xCB", "0x0120", tx, ty),
        })

    cb_door = w5._door_type(z3ed, staged, "0xCB", 46, 4)
    if cb_door == 0x00:
        w5._run_z3ed(
            z3ed, staged, "dungeon-set-door-type", "0xCB",
            "--x=46", "--y=4", "--expect-type=0x00", "--type=0x18", f"--manifest={mf}", "--write",
        )
        actions.append({"room": "0xCB", "op": "torch_shutter_46_4_0x18", "status": "applied"})
    elif cb_door == 0x18:
        actions.append({"room": "0xCB", "op": "torch_shutter_46_4_0x18", "status": "already_applied"})
    else:
        raise ValueError(f"0xCB door (46,4) unexpected type {cb_door:#04x}")
    if w5._door_type(z3ed, staged, "0xCB", 46, 4) != 0x18:
        raise ValueError("0xCB door (46,4) failed cold readback")

    # 2. Place 0xA1 Freezor in post-Fire-Rod 0x9E NE (23,10) if missing
    r9e_info = w5._run_z3ed(z3ed, staged, "dungeon-describe-room", "0x9E")
    has_9e_freezor = any(
        int(sp["sprite_id"], 16) == 0xA1 and sp["x"] == 23 and sp["y"] == 10
        for sp in r9e_info.get("sprites", [])
    )
    if has_9e_freezor:
        actions.append({"room": "0x9E", "op": "add_post_fire_rod_freezor_23_10", "status": "already_applied"})
    else:
        res = w5._run_z3ed(
            z3ed, staged, "dungeon-place-sprite", "0x9E",
            "--id=0xA1", "--x=23", "--y=10", "--subtype=0", "--layer=0",
            f"--manifest={mf}", "--write",
        )
        ps = res.get("Place Sprite", {})
        if ps.get("write_status") != "success" or ps.get("preflight_status") != "passed":
            raise ValueError(f"0x9E dungeon-place-sprite unexpected response: {res}")
        actions.append({"room": "0x9E", "op": "add_post_fire_rod_freezor_23_10", "status": "applied"})

    # 3. Direct CAS edits on Bank $09 sprites, Bank $01 chests, and Bank $5C pots
    buf = bytearray(staged.read_bytes())
    actions.append({
        "room": "0xCD",
        "op": "swap_freezors_to_night_poe",
        "status": _swap_allowed_sprites_cas(
            buf,
            0x0CD,
            allowed_coords={(14, 2), (5, 23), (14, 22)},
            expect_id=0xA1,
            new_id=0xB4,
        ),
    })
    actions.append({
        "room": "0xBE",
        "op": "swap_freezor_to_night_poe_23_18",
        "status": _swap_sprite_id_cas(buf, 0x0BE, expect_x=23, expect_y=18, expect_id=0xA1, new_id=0xB4),
    })
    actions.append({
        "room": "0xBE",
        "op": "chest_67_compass_0x25",
        "status": _set_chest_item_cas(buf, 67, expect_room=0x0BE, expect_item=0x24, new_item=0x25),
    })
    actions.append({
        "room": "0x9E",
        "op": "chest_57_secret_scroll_0x33",
        "status": _set_chest_item_cas(buf, 57, expect_room=0x09E, expect_item=0x25, new_item=0x33),
    })
    for rid, idx, pos, new_item, label in (
        (0x0DD, 0, 0x1970, 0x0C, "pot_dd_small_magic"),
        (0x0BF, 0, 0x0450, 0x0E, "pot_bf_fairy"),
        (0x0CF, 0, 0x070C, 0x0C, "pot_cf_small_magic"),
    ):
        actions.append({
            "room": f"0x{rid:02X}",
            "op": label,
            "status": _set_pot_cas_idempotent(buf, rid, index=idx, expect_pos=pos, expect_item=0x88, new_item=new_item),
        })
    staged.write_bytes(buf)

    return {
        "source_sha256": hashlib.sha256(source_rom.read_bytes()).hexdigest(),
        "actions": actions,
        "staged_rom": staged,
        "staged_sha256": hashlib.sha256(staged.read_bytes()).hexdigest(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True, help="read-only source ROM")
    parser.add_argument("--manifest", type=Path, required=True, help="matching hack_manifest.json")
    parser.add_argument("--z3ed", default="z3ed")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--stage-dir", type=Path, help="private destination directory outside Roms/ and .yazeproj")
    args = parser.parse_args(argv)

    try:
        out_dir: Path | None = None
        if args.stage_dir:
            w5.refuse_unsafe_path(args.stage_dir)
            out_dir = args.stage_dir.resolve()
            out_dir.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(dir=out_dir) as tmp:
            result = stage_audit_fixes(args.rom, args.manifest, Path(tmp), z3ed=args.z3ed)
            staged: Path = result.pop("staged_rom")
            digest = str(result["staged_sha256"])
            if out_dir is not None:
                target = out_dir / staged.name
                if target.is_symlink():
                    raise ValueError(f"invalid symlink target: {target}")
                try:
                    os.link(staged, target)
                except FileExistsError:
                    if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != digest:
                        raise ValueError(f"stage target already exists with different bytes: {target}")
                result["target_rom"] = str(target)
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, ValueError, KeyError, IndexError) as exc:
        print(f"stage_glacia_audit_fixes_20261123: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
