#!/usr/bin/env python3
"""Stage Cave Route ($00FE/$00FD) tightening + Harbor Boat ($00AB) Blue Boomerang (0x0C).

Provenance & D1 Non-Duplication Note:
  - On the current live Oracle-of-Secrets.yazeproj/rom, D1 Mushroom Grotto room 0x02A
    still holds Blue Boomerang (0x0C, is_big_chest=True) in RoomData_ChestItems[12].
  - On the parallel Act I / D1 lane (agent 15c35c6c, commit e0f653ff8 / agy/toadstool-grotto-act1-20261128),
    D1 room 0x02A transitions to Conn's Slingshot (0x4E), freeing Blue Boomerang (0x0C)
    to live exclusively in Kalyxo Harbor Boat Hold 0x00AB for Part 0 / pre-Sword gameplay
    with zero item duplication once merged.

What this script stages onto a PRIVATE scratch ROM copy (never live ROM / Roms/):
  1. Room 0x00FE (Village Cave East):
       - Remove [76] Rock (13,24), [78] Fairy statue (36,24), [83] Pew (30,44).
       - Relocate [77] Fairy statue (16,20) -> (21,10) (upper north recess, clearing NW bank)
         and [84] Tall torch (26,47) -> (26,39) (clearing south doorway sightline).
       - Reposition sprites: Rat 0x6D (23,12) -> (18,12); Keese 0x6F (5,11) -> (7,10).
       - Stream shrinks 88 -> 85 objects (strictly in-place).
  2. Room 0x00FD (Village Cave West):
       - Remove [77] Rock (15,43) (widens pool north bank), [78] Rock (36,43) (clears stair landing),
         and [79] Pew (38,51).
       - Reposition sprites: Rope 0x6E (6,15) -> (10,16) (off blind corner);
         Rat 0x6D (8,24) -> (19,25) (clears south harbor door throat, guards SE basin).
       - Stream shrinks 84 -> 81 objects (strictly in-place).
  3. Room 0x00AB (Harbor Boat Lower Hold):
       - Remove scattered West props (6,32), (8,32), (6,34), (6,37), out-of-place Pew (21,34),
         and redundant upper crate (24,12); relocate entrance pot (7,44) -> (6,36).
       - Build a West Smuggler's Cargo Nook (x=6..11, y=30..39) framed by crates (8,30)/(10,30)/
         (8,36)/(10,36) and timber Bar (6,38 sz=0), entered through a 32px east gap (10,32..35),
         containing bonus Heart pot (6,36) and hidden Chest #1 (6,30).
       - Preserve Chest #0 (6,10) = 0x41 (50 Rupees); insert Chest #1 (6,30) = 0x0C (Blue Boomerang)
         into RoomData_ChestItems right after room 0x00AB's existing row and update CHEST_LEN_PC.
       - Update pot item row #2 in-place (CAS): (7,44) 0x160E -> (6,36) 0x120C (0x0B Heart).
       - Nudge Rat 0x6D (5,20) -> (7,19) outside the Cargo Nook flank (keeps campaign_harbor lane open).
       - Stream stays 73 objects (strictly in-place) with 6/6 pot parity.

Usage:
  python3 Scripts/Proposals/stage_intro_boat_boomerang.py --check --rom /tmp/oos-intro-boat/scratch.sfc
  python3 Scripts/Proposals/stage_intro_boat_boomerang.py --apply --from-rom ... --rom /tmp/oos-intro-boat/scratch.sfc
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
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
MAIN_MANIFEST = Path("/Users/scawful/src/hobby/oracle-of-secrets/Roms/hack_manifest.json")
LIVE_YAZE_DIR = Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj")
DEFAULT_SCRATCH_ROM = Path("/tmp/oos-intro-boat/scratch.sfc")
DEFAULT_Z3ED = Path("/Users/scawful/.local/yaze/dev/current/z3ed")

CHEST_TABLE_PC = 0x00E96E
CHEST_LEN_PC = 0x00EBF6
MAX_CHEST_ROWS = 168

ROOM_0FE = 0x00FE
ROOM_0FD = 0x00FD
ROOM_0AB = 0x00AB

POT_OLD_POS = 0x160E  # (7, 44) upper plane
POT_NEW_POS = 0x120C  # (6, 36) upper plane = ((36 * 64) + 6) * 2
POT_ITEM_HEART = 0x0B

BOOMERANG_ITEM_ID = 0x0C
RUPEES_50_ITEM_ID = 0x41

TARGET_SPRITES: dict[int, tuple[tuple[int, int, int, int, int], ...]] = {
    ROOM_0FE: (
        (0x6D, 18, 12, 0, 0),
        (0x6F, 7, 10, 0, 0),
    ),
    ROOM_0FD: (
        (0x6E, 10, 16, 0, 0),
        (0x6D, 19, 25, 0, 0),
    ),
    ROOM_0AB: (
        (0x6D, 7, 19, 0, 0),
        (0x8F, 10, 20, 0, 0),
        (0x6F, 8, 7, 0, 0),
    ),
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_safe_target(rom_path: Path) -> None:
    resolved = rom_path.resolve()
    if resolved == (LIVE_YAZE_DIR / "rom").resolve() or LIVE_YAZE_DIR.resolve() in resolved.parents:
        raise ValueError(f"Refusing live .yazeproj path: {rom_path}")
    for parent in resolved.parents:
        if parent.name in ("Roms", "DevBuilds", "Oracle-of-Secrets.yazeproj"):
            raise ValueError(f"Refusing protected directory '{parent.name}' in target path: {rom_path}")
    if REPO_ROOT.resolve() in resolved.parents or resolved == REPO_ROOT.resolve():
        raise ValueError(f"Refusing path inside git worktree: {rom_path}")
    main_repo = Path("/Users/scawful/src/hobby/oracle-of-secrets").resolve()
    if main_repo in resolved.parents or resolved == main_repo:
        raise ValueError(f"Refusing path inside main repository: {rom_path}")


def run_z3ed(z3ed: Path, args: list[str]) -> dict[str, Any]:
    proc = subprocess.run([str(z3ed), *args], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"z3ed failed ({proc.returncode}): {' '.join(args)}\n{proc.stdout}\n{proc.stderr}"
        )
    out = proc.stdout.strip()
    if not out:
        return {}
    return json.loads(out)


def parse_obj_tuple(obj: dict[str, Any]) -> tuple[int, int, int, int, int]:
    oid = int(obj["id"], 16) if isinstance(obj["id"], str) else int(obj["id"])
    return (
        oid,
        int(obj["x"]),
        int(obj["y"]),
        int(obj["size"]),
        int(obj.get("layer", obj.get("list", 0))),
    )


def list_objects(z3ed: Path, rom: Path, room_id: int) -> list[tuple[int, int, int, int, int]]:
    data = run_z3ed(
        z3ed,
        ["dungeon-list-objects", f"--rom={rom}", f"--room=0x{room_id:04X}", "--format=json"],
    )
    objs = data.get("Dungeon Room Objects", data).get("objects", [])
    return [parse_obj_tuple(o) for o in objs]


def list_sprites(z3ed: Path, rom: Path, room_id: int) -> list[tuple[int, int, int, int, int]]:
    desc = run_z3ed(
        z3ed,
        ["dungeon-describe-room", f"--rom={rom}", f"--room=0x{room_id:04X}", "--format=json"],
    )
    return [
        (
            int(s["sprite_id"], 16) if isinstance(s["sprite_id"], str) else int(s["sprite_id"]),
            int(s["x"]),
            int(s["y"]),
            int(s.get("subtype", 0)),
            int(s.get("layer", 0)),
        )
        for s in desc.get("sprites", [])
    ]


def obj_dict(t: tuple[int, int, int, int, int]) -> dict[str, int]:
    oid, x, y, sz, lst = t
    return {"id": oid, "x": x, "y": y, "size": sz, "list": lst}


def build_0fe_edits(
    cur: list[tuple[int, int, int, int, int]],
) -> list[dict[str, Any]]:
    fairy_dst = (0x124, 21, 10, 0, 0)
    torch_dst = (0x03D, 26, 39, 0, 0)
    if (
        len(cur) == 85
        and fairy_dst in cur
        and torch_dst in cur
        and (0x124, 36, 24, 0, 0) not in cur
        and (0x0DD, 13, 24, 0, 0) not in cur
        and (0x13E, 30, 44, 0, 0) not in cur
    ):
        return []
    assert len(cur) == 88, f"0x00FE baseline expected 88 objects, got {len(cur)}"
    assert cur[76] == (0x0DD, 13, 24, 0, 0), f"0x00FE[76] mismatch: {cur[76]}"
    assert cur[77] == (0x124, 16, 20, 0, 0), f"0x00FE[77] mismatch: {cur[77]}"
    assert cur[78] == (0x124, 36, 24, 0, 0), f"0x00FE[78] mismatch: {cur[78]}"
    assert cur[83] == (0x13E, 30, 44, 0, 0), f"0x00FE[83] mismatch: {cur[83]}"
    assert cur[84] == (0x03D, 26, 47, 0, 0), f"0x00FE[84] mismatch: {cur[84]}"
    # Replace first (no index shift), then remove in descending index order.
    return [
        {"op": "replace", "index": 77, "before": obj_dict(cur[77]), "object": obj_dict(fairy_dst)},
        {"op": "replace", "index": 84, "before": obj_dict(cur[84]), "object": obj_dict(torch_dst)},
        {"op": "remove", "index": 83, "before": obj_dict(cur[83])},
        {"op": "remove", "index": 78, "before": obj_dict(cur[78])},
        {"op": "remove", "index": 76, "before": obj_dict(cur[76])},
    ]


def build_0fd_edits(
    cur: list[tuple[int, int, int, int, int]],
) -> list[dict[str, Any]]:
    if (
        len(cur) == 81
        and (0x0DD, 15, 43, 0, 0) not in cur
        and (0x0DD, 36, 43, 0, 0) not in cur
        and (0x13E, 38, 51, 0, 0) not in cur
    ):
        return []
    assert len(cur) == 84, f"0x00FD baseline expected 84 objects, got {len(cur)}"
    assert cur[77] == (0x0DD, 15, 43, 0, 0), f"0x00FD[77] mismatch: {cur[77]}"
    assert cur[78] == (0x0DD, 36, 43, 0, 0), f"0x00FD[78] mismatch: {cur[78]}"
    assert cur[79] == (0x13E, 38, 51, 0, 0), f"0x00FD[79] mismatch: {cur[79]}"
    return [
        {"op": "remove", "index": 79, "before": obj_dict(cur[79])},
        {"op": "remove", "index": 78, "before": obj_dict(cur[78])},
        {"op": "remove", "index": 77, "before": obj_dict(cur[77])},
    ]


SMUGGLER_NOOK_OBJECTS: tuple[tuple[int, int, int, int, int], ...] = (
    (0xFDE, 8, 30, 11, 0),   # North barricade crate 1
    (0xFDE, 10, 30, 11, 0),  # North-east corner crate above 32px entry gap (10,32..35)
    (0xFDE, 8, 36, 11, 0),   # South-center barricade crate
    (0xFDE, 10, 36, 11, 0),  # South-east barricade crate below 32px entry gap (10,32..35)
    (0x04C, 6, 38, 0, 0),    # Timber counter x=6..9 sealing south-west edge
    (0xFAF, 6, 36, 15, 0),   # Bonus Heart pot tucked behind counter inside nook
    (0xF99, 6, 30, 6, 0),    # Chest #1: Blue Boomerang (0x0C)
)


def build_0ab_edits(
    cur: list[tuple[int, int, int, int, int]],
) -> list[dict[str, Any]]:
    if (
        len(cur) == 73
        and (0xF99, 6, 10, 6, 0) in cur
        and (0xF99, 6, 30, 6, 0) in cur
        and (0xFAF, 6, 36, 15, 0) in cur
        and (0xFDE, 10, 36, 11, 0) in cur
        and (0x13E, 21, 34, 0, 0) not in cur
    ):
        assert cur.index((0xF99, 6, 10, 6, 0)) < cur.index((0xF99, 6, 30, 6, 0))
        return []
    assert len(cur) == 73, f"0x00AB baseline expected 73 objects, got {len(cur)}"
    expected = {
        53: (0xFDE, 6, 32, 11, 0),
        54: (0xFDE, 8, 32, 11, 0),
        55: (0xFDE, 6, 34, 11, 0),
        56: (0x04C, 6, 37, 0, 0),
        57: (0x13E, 21, 34, 0, 0),
        66: (0xFAF, 7, 44, 15, 0),
        70: (0xF99, 6, 10, 6, 0),
        72: (0xFDE, 24, 12, 11, 0),
    }
    for idx, want in expected.items():
        assert cur[idx] == want, f"0x00AB[{idx}] mismatch: {cur[idx]} != {want}"

    # Remove scattered west hold props + redundant crate + relocated entrance pot (descending order),
    # then append Smuggler's Nook AFTER Chest (6,10) so Chest #0=(6,10) and Chest #1=(6,30).
    edits: list[dict[str, Any]] = [
        {"op": "remove", "index": idx, "before": obj_dict(cur[idx])}
        for idx in (72, 66, 57, 56, 55, 54, 53)
    ]
    for obj in SMUGGLER_NOOK_OBJECTS:
        edits.append({"op": "append", "object": obj_dict(obj)})
    return edits


def sync_objects(
    z3ed: Path,
    rom: Path,
    manifest: Path,
    room_id: int,
    cur: list[tuple[int, int, int, int, int]],
    edits: list[dict[str, Any]],
    apply: bool,
) -> dict[str, Any]:
    if not edits:
        return {"room": f"0x{room_id:04X}", "status": "already_applied", "count": len(cur)}
    delta = sum(1 if e["op"] == "append" else (-1 if e["op"] == "remove" else 0) for e in edits)
    if not apply:
        return {
            "room": f"0x{room_id:04X}",
            "status": "pending_apply",
            "before_count": len(cur),
            "after_count": len(cur) + delta,
            "edit_count": len(edits),
        }

    with tempfile.NamedTemporaryFile("w", suffix=f"_plan_{room_id:04X}.json", delete=False) as tf:
        json.dump(
            {"version": 1, "room": room_id, "rom_sha256": sha256_file(rom), "edits": edits},
            tf,
            indent=2,
        )
        plan_path = Path(tf.name)
    try:
        run_z3ed(
            z3ed,
            [
                "dungeon-apply-object-plan",
                f"--rom={rom}",
                f"--room=0x{room_id:04X}",
                f"--object-plan={plan_path}",
                f"--manifest={manifest}",
                "--write",
                "--experimental-page-tile16",
                "--format=json",
            ],
        )
    finally:
        plan_path.unlink(missing_ok=True)
    return {
        "room": f"0x{room_id:04X}",
        "status": "applied",
        "before_count": len(cur),
        "after_count": len(cur) + delta,
    }


def sync_sprites(
    z3ed: Path,
    rom: Path,
    manifest: Path,
    room_id: int,
    cur: list[tuple[int, int, int, int, int]],
    target: tuple[tuple[int, int, int, int, int], ...],
    apply: bool,
) -> dict[str, Any]:
    if tuple(cur) == target:
        return {"room": f"0x{room_id:04X}", "status": "already_applied", "count": len(target)}
    if not apply:
        return {
            "room": f"0x{room_id:04X}",
            "status": "pending_apply",
            "before": cur,
            "after": list(target),
        }
    assert len(cur) == len(target), f"Sprite count mismatch in 0x{room_id:04X}: {len(cur)} vs {len(target)}"
    for idx, ((cur_id, _, _, cur_sub, cur_lay), (tgt_id, tx, ty, tgt_sub, tgt_lay)) in enumerate(zip(cur, target)):
        assert cur_id == tgt_id and cur_sub == tgt_sub and cur_lay == tgt_lay, (
            f"Sprite[{idx}] identity mismatch in 0x{room_id:04X}"
        )
        if cur[idx] != (tgt_id, tx, ty, tgt_sub, tgt_lay):
            run_z3ed(
                z3ed,
                [
                    "dungeon-move-sprite",
                    f"--rom={rom}",
                    f"--room=0x{room_id:04X}",
                    f"--index={idx}",
                    f"--x={tx}",
                    f"--y={ty}",
                    f"--manifest={manifest}",
                    "--write",
                    "--experimental-page-tile16",
                    "--format=json",
                ],
            )
    return {"room": f"0x{room_id:04X}", "status": "applied", "count": len(target)}


def sync_0ab_pot(z3ed: Path, rom: Path, apply: bool) -> dict[str, Any]:
    desc = run_z3ed(
        z3ed,
        [
            "dungeon-describe-room",
            f"--rom={rom}",
            "--room=0x00AB",
            "--include-objects",
            "--include-relationships",
            "--format=json",
        ],
    )
    pot_info = desc.get("pot_items", {})
    items = pot_info.get("items", [])
    assert len(items) == 6, f"Expected 6 pots in 0x00AB, got {len(items)}"
    pot2 = items[2]
    pos2 = int(pot2["position"], 16)
    item2 = int(pot2["item_id"], 16)
    item_pc = int(pot2["item_pc"], 16)
    pos_pc = item_pc - 2
    if pos2 == POT_NEW_POS and item2 == POT_ITEM_HEART:
        liftables = pot_info.get("liftables", {})
        assert liftables.get("paired_drops") == 6 and liftables.get("unpaired_drops") == 0, (
            f"0x00AB pot parity drift: {liftables}"
        )
        return {"room": "0x00AB", "status": "already_applied", "index": 2, "position": f"0x{pos2:04X}"}
    assert pos2 == POT_OLD_POS and item2 == POT_ITEM_HEART, (
        f"0x00AB pot[2] baseline mismatch: pos=0x{pos2:04X} item=0x{item2:02X}"
    )
    if not apply:
        return {
            "room": "0x00AB",
            "status": "pending_apply",
            "index": 2,
            "before_pos": f"0x{pos2:04X}",
            "after_pos": f"0x{POT_NEW_POS:04X}",
        }
    raw = bytearray(rom.read_bytes())
    cur_pos, cur_item = struct.unpack_from("<HB", raw, pos_pc)
    assert cur_pos == POT_OLD_POS and cur_item == POT_ITEM_HEART, (
        f"CAS mismatch at 0x{pos_pc:06X}: got (0x{cur_pos:04X}, 0x{cur_item:02X})"
    )
    struct.pack_into("<H", raw, pos_pc, POT_NEW_POS)
    rom.write_bytes(bytes(raw))
    # Cold readback parity verification via z3ed
    post = run_z3ed(
        z3ed,
        [
            "dungeon-describe-room",
            f"--rom={rom}",
            "--room=0x00AB",
            "--include-objects",
            "--include-relationships",
            "--format=json",
        ],
    ).get("pot_items", {})
    post_items = post.get("items", [])
    assert len(post_items) == 6 and int(post_items[2]["position"], 16) == POT_NEW_POS
    liftables = post.get("liftables", {})
    assert liftables.get("paired_drops") == 6 and liftables.get("unpaired_drops") == 0, (
        f"Post-write 0x00AB pot parity drift: {liftables}"
    )
    assert liftables.get("liftables_without_drop") == 0, f"Unpaired liftable: {liftables}"
    return {"room": "0x00AB", "status": "applied", "index": 2, "position": f"0x{POT_NEW_POS:04X}"}


def read_chest_rows(raw: bytes) -> tuple[list[tuple[int, bool, int]], int]:
    cur_len = struct.unpack_from("<H", raw, CHEST_LEN_PC)[0]
    assert cur_len % 3 == 0, f"Unexpected CHEST_LEN_PC value: 0x{cur_len:04X}"
    n = cur_len // 3
    rows: list[tuple[int, bool, int]] = []
    for i in range(n):
        w, item = struct.unpack_from("<HB", raw, CHEST_TABLE_PC + i * 3)
        assert w != 0xFFFF, f"Premature 0xFFFF sentinel at row {i}"
        rows.append((w & 0x7FFF, bool(w & 0x8000), item))
    end_word = struct.unpack_from("<H", raw, CHEST_TABLE_PC + cur_len)[0]
    assert end_word == 0xFFFF, f"Expected 0xFFFF sentinel at +0x{cur_len:04X}, got 0x{end_word:04X}"
    return rows, cur_len


def sync_0ab_chest_table(rom: Path, apply: bool) -> dict[str, Any]:
    raw = bytearray(rom.read_bytes())
    rows, cur_len = read_chest_rows(raw)
    ab_rows = [(idx, big, it) for idx, (r, big, it) in enumerate(rows) if r == ROOM_0AB]
    if len(ab_rows) == 2 and ab_rows[0][2] == RUPEES_50_ITEM_ID and ab_rows[1][2] == BOOMERANG_ITEM_ID:
        return {
            "status": "already_applied",
            "rows": len(rows),
            "slots": [ab_rows[0][0], ab_rows[1][0]],
        }
    assert len(ab_rows) == 1 and ab_rows[0][1] is False and ab_rows[0][2] == RUPEES_50_ITEM_ID, (
        f"Unexpected 0x00AB chest rows: {ab_rows}"
    )
    assert len(rows) + 1 <= MAX_CHEST_ROWS, f"Chest table full ({len(rows)}/{MAX_CHEST_ROWS})"
    insert_idx = ab_rows[0][0] + 1
    if not apply:
        return {
            "status": "pending_apply",
            "insert_idx": insert_idx,
            "before_rows": len(rows),
            "after_rows": len(rows) + 1,
        }

    new_rows = list(rows)
    new_rows.insert(insert_idx, (ROOM_0AB, False, BOOMERANG_ITEM_ID))
    new_len = len(new_rows) * 3
    for i, (r, big, it) in enumerate(new_rows):
        w = r | (0x8000 if big else 0)
        struct.pack_into("<HB", raw, CHEST_TABLE_PC + i * 3, w, it)
    struct.pack_into("<H", raw, CHEST_TABLE_PC + new_len, 0xFFFF)
    # Pad vacated tail byte with 0xFF cleanly
    raw[CHEST_TABLE_PC + new_len + 2] = 0xFF
    struct.pack_into("<H", raw, CHEST_LEN_PC, new_len)
    rom.write_bytes(bytes(raw))
    return {
        "status": "applied",
        "insert_idx": insert_idx,
        "before_rows": len(rows),
        "after_rows": len(new_rows),
        "chest_len": f"0x{new_len:04X}",
    }


def stage_intro_boat_boomerang(
    rom_path: Path,
    *,
    apply: bool,
    from_rom: Path | None = None,
    manifest: Path = MAIN_MANIFEST,
    z3ed: Path = DEFAULT_Z3ED,
) -> dict[str, Any]:
    validate_safe_target(rom_path)
    if not z3ed.is_file():
        raise FileNotFoundError(f"z3ed not found: {z3ed}")
    if not manifest.is_file():
        raise FileNotFoundError(f"manifest not found: {manifest}")
    manifest_sha_before = sha256_file(manifest)

    if apply and from_rom is not None:
        if not from_rom.is_file():
            raise FileNotFoundError(f"Source ROM not found: {from_rom}")
        rom_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(from_rom, rom_path)
        target_rom = rom_path
    elif not apply:
        if from_rom is not None:
            if not from_rom.is_file():
                raise FileNotFoundError(f"Source ROM not found: {from_rom}")
            target_rom = from_rom
        elif rom_path.is_file():
            target_rom = rom_path
        else:
            raise FileNotFoundError(f"Scratch ROM not found: {rom_path} (pass --from-rom with --apply)")
    else:
        if not rom_path.is_file():
            raise FileNotFoundError(f"Scratch ROM not found: {rom_path} (pass --from-rom with --apply)")
        target_rom = rom_path
    sha_before = sha256_file(target_rom)

    cur_0fe = list_objects(z3ed, target_rom, ROOM_0FE)
    edits_0fe = build_0fe_edits(cur_0fe)
    cur_0fd = list_objects(z3ed, target_rom, ROOM_0FD)
    edits_0fd = build_0fd_edits(cur_0fd)
    cur_0ab = list_objects(z3ed, target_rom, ROOM_0AB)
    edits_0ab = build_0ab_edits(cur_0ab)

    rep_obj_0fe = sync_objects(z3ed, target_rom, manifest, ROOM_0FE, cur_0fe, edits_0fe, apply=apply)
    rep_obj_0fd = sync_objects(z3ed, target_rom, manifest, ROOM_0FD, cur_0fd, edits_0fd, apply=apply)
    rep_obj_0ab = sync_objects(z3ed, target_rom, manifest, ROOM_0AB, cur_0ab, edits_0ab, apply=apply)

    rep_pot_0ab = sync_0ab_pot(z3ed, target_rom, apply=apply)
    rep_chest = sync_0ab_chest_table(target_rom, apply=apply)

    rep_spr: dict[str, Any] = {}
    for rid in (ROOM_0FE, ROOM_0FD, ROOM_0AB):
        cur_s = list_sprites(z3ed, target_rom, rid)
        rep_spr[f"0x{rid:04X}"] = sync_sprites(
            z3ed, target_rom, manifest, rid, cur_s, TARGET_SPRITES[rid], apply=apply
        )

    sha_after = sha256_file(target_rom)
    if not apply and sha_after != sha_before:
        raise AssertionError("Dry-run --check unexpectedly mutated target ROM!")
    if sha256_file(manifest) != manifest_sha_before:
        raise AssertionError("z3ed unexpectedly modified manifest!")

    return {
        "mode": "apply" if apply else "check",
        "rom": str(target_rom),
        "sha256_before": sha_before,
        "sha256_after": sha_after,
        "objects": {"0x00FE": rep_obj_0fe, "0x00FD": rep_obj_0fd, "0x00AB": rep_obj_0ab},
        "pot_0x00AB": rep_pot_0ab,
        "chest_table": rep_chest,
        "sprites": rep_spr,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Dry-run verification only (default)")
    mode.add_argument("--apply", action="store_true", help="Apply staged changes to --rom scratch copy")
    parser.add_argument("--rom", type=Path, default=DEFAULT_SCRATCH_ROM, help="Scratch ROM path (refuses live/Roms)")
    parser.add_argument("--from-rom", type=Path, default=None, help="Optional read-only base ROM to copy to --rom")
    parser.add_argument("--manifest", type=Path, default=MAIN_MANIFEST, help="Read-only hack_manifest.json")
    parser.add_argument("--z3ed", type=Path, default=DEFAULT_Z3ED, help="Path to z3ed binary")
    parser.add_argument("--json", action="store_true", help="Print JSON summary")
    args = parser.parse_args(argv)

    result = stage_intro_boat_boomerang(
        args.rom,
        apply=bool(args.apply),
        from_rom=args.from_rom,
        manifest=args.manifest,
        z3ed=args.z3ed,
    )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"[{result['mode']}] {result['rom']} ({result['sha256_after'][:12]})")
        print("  objects:", result["objects"])
        print("  pot_0x00AB:", result["pot_0x00AB"])
        print("  chest_table:", result["chest_table"])
        print("  sprites:", result["sprites"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
