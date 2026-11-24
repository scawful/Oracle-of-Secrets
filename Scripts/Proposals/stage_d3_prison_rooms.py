#!/usr/bin/env python3
"""Stage D3 Kalyxo Prison V20 rooms ($65, $64, $54), OOSG Aux $4F, and custom collision.

Operates ONLY on private scratch ROM copies (refuses live `.yazeproj`, `Roms/`,
`DevBuilds/`, or main checkout unless `--allow-live-rom` is explicitly passed).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
MAIN_CHECKOUT = Path("/Users/scawful/src/hobby/oracle-of-secrets")
ART_DIR = Path("/Users/scawful/.context/projects/oracle-of-secrets/scratchpad/handoffs/d3_prison_art_2026-10-19")
DEFAULT_SCRATCH = Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/d3-kalyxo-prison-20261124")

DEFAULT_PRISON_R4 = ART_DIR / "prison-r4.sfc"
DEFAULT_COLLISION_SRC = ART_DIR / "candidate-v20" / "d3-minish-prison.collision-source.json"
DEFAULT_BASE_COLLISION_JSON = ROOT / "Data" / "dungeons" / "custom_collision.json"

SHEET_6F_W3_ID = 0xF5  # Slot 6: Minish wall holes + wood table tiles (World-3 OOSG)
SHEET_70_W3_ID = 0xF6  # Slot 5: Remapped stone wall surrounds/trim (World-3 OOSG)
AUX_GROUP_4F_PC = 0x005ED3
AUX_GROUP_4F_BYTES = bytes([0x08, 0x00, SHEET_70_W3_ID, SHEET_6F_W3_ID])

PC_SHEET_BANK = 0x004F80
PC_SHEET_MID = 0x00505F
PC_SHEET_LO = 0x00513E
PC_ROOM_HDR_PTR_TABLE = 0x110000
PC_ROOM_OBJ_PTRS = 0x0F8000
PC_ROOM_DOOR_PTRS = 0x0F83C0
PC_ROOM_SPR_PTRS = 0x04D2B2
EMPTY_SPR_PTR16 = 0xD502
EMPTY_SPR_PC = 0x04D502

PC_CC_PTRS = 0x128090
PC_CC_PROTECTED_START = 0x12C800
PC_CC_PROTECTED_END = 0x12CD31
PC_CC_WINDOW_START = 0x12CE00
PC_CC_WINDOW_END = 0x12E000
PC_WATER_FILL_END = 0x130000

PC_CHEST_TABLE = 0x00E96E
NATIVE_CHEST_MAX_RECORDS = 168
PC_CHEST_LEN = 0x00EBF6
PC_CHEST_PTR = 0x00EBFB
OOSX_CHEST_SNES = 0x68B880
OOSX_CHEST_PC = 0x343880
OOSX_CHEST_MAX_RECORDS = 512
RM54_BIG_CHEST_HEADER = 0x8054
RM54_BIG_CHEST_ITEM = 0x0B  # Full Bow & Arrow
RM66_COMPASS_HEADER = 0x0066
RM66_COMPASS_ITEM = 0x25  # Compass preserved in $66 when $54 Armory holds Full Bow

FALLBACK_DUNGEON_STREAM_REGIONS: dict[str, Any] = {
    "objects": {
        "pointer_table": "0x1F8000",
        "pointer_count": 296,
        "pointer_encoding": "long24",
        "strategy": "copy_on_write",
        "data_regions": [
            {"start": "0x0A8000", "end": "0x0AB730"},
            {"start": "0x1F878A", "end": "0x208000"},
            {"start": "0x03EB90", "end": "0x048000"},
            {"start": "0x278000", "end": "0x288000"},
            {"start": "0x298000", "end": "0x2A8000"},
        ],
        "allocation_regions": [
            {"start": "0x298000", "end": "0x29841E"},
            {"start": "0x2986B3", "end": "0x2A8000"},
        ],
    }
}

ROOM_64_ADDITIONS = [
    {"id": 0x0005, "x": 12, "y": 4, "size": 0, "list": 2},
    {"id": 0x0005, "x": 18, "y": 4, "size": 0, "list": 2},
    {"id": 0x0005, "x": 44, "y": 4, "size": 0, "list": 2},
    {"id": 0x0005, "x": 50, "y": 4, "size": 0, "list": 2},
    {"id": 0x0005, "x": 28, "y": 36, "size": 0, "list": 2},
    {"id": 0x0005, "x": 34, "y": 36, "size": 0, "list": 2},
    {"id": 0x006E, "x": 34, "y": 54, "size": 0, "list": 1},
    {"id": 0x006E, "x": 36, "y": 8, "size": 0, "list": 1},
]

ROOM_54_ADDITIONS = [
    {"id": 0x0F93, "x": 15, "y": 48, "size": 12, "list": 0},
    {"id": 0x0FB1, "x": 14, "y": 9, "size": 4, "list": 0},
]


def sha256_bytes(data: bytes | bytearray) -> str:
    return hashlib.sha256(data).hexdigest()


def snes_to_pc(addr: int) -> int:
    bank = (addr >> 16) & 0xFF
    off = addr & 0xFFFF
    if off < 0x8000 and not 0x40 <= (bank & 0x7F) <= 0x6F:
        raise ValueError(f"Unmapped LoROM address ${addr:06X}")
    return ((bank & 0x7F) << 15) | (off & 0x7FFF)


def pc_to_snes(pc: int, *, fastrom: bool = True) -> int:
    bank = ((pc >> 15) & 0x7F) | (0x80 if fastrom else 0x00)
    offset = (pc & 0x7FFF) | 0x8000
    return (bank << 16) | offset


def read_ptr24(rom: bytes | bytearray, pc_off: int) -> int:
    return int.from_bytes(rom[pc_off : pc_off + 3], "little")


def write_ptr24(rom: bytearray, pc_off: int, snes_addr: int) -> None:
    rom[pc_off : pc_off + 3] = int(snes_addr).to_bytes(3, "little")


def assert_safe_out_path(path: Path, *, allow_live_rom: bool) -> None:
    """Refuse live project, Roms/, DevBuilds/, or dirty main checkout targets unless explicitly opted in."""
    if allow_live_rom:
        return
    resolved = path.expanduser().resolve()
    for candidate in (path.expanduser(), resolved):
        parts = candidate.parts
        if any(p.endswith(".yazeproj") or p == ".yazeproj" for p in parts):
            raise ValueError(f"Refusing write to live .yazeproj path without --allow-live-rom: {path}")
        if "Roms" in parts:
            raise ValueError(f"Refusing write to Roms/ path without --allow-live-rom: {path}")
        if "DevBuilds" in parts:
            raise ValueError(f"Refusing write to DevBuilds/ path without --allow-live-rom: {path}")
        if candidate == MAIN_CHECKOUT or MAIN_CHECKOUT in candidate.parents:
            raise ValueError(f"Refusing write inside shared main checkout without --allow-live-rom: {path}")


def find_z3ed(explicit: str | None) -> str:
    if explicit:
        return explicit
    env = os.environ.get("Z3ED_BIN")
    if env:
        return env
    local_bin = Path("/Users/scawful/.local/bin/z3ed")
    if local_bin.is_file():
        return str(local_bin)
    found = shutil.which("z3ed")
    if not found:
        raise FileNotFoundError("Could not locate z3ed binary")
    return found


def run_z3ed_json(z3ed: str, args: list[str]) -> dict[str, Any]:
    proc = subprocess.run([z3ed, *args, "--format=json"], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"z3ed {' '.join(args)} failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
        )
    return json.loads(proc.stdout)


def write_clean_manifest(path: Path) -> Path:
    manifest = {
        "manifest_version": 3,
        "hack_name": "Oracle of Secrets",
        "dungeon_stream_regions": FALLBACK_DUNGEON_STREAM_REGIONS,
        "protected_regions": {"regions": []},
    }
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return path


def room_header_pc(rom: bytes | bytearray, room_id: int) -> int:
    ptr16 = int.from_bytes(rom[PC_ROOM_HDR_PTR_TABLE + room_id * 2 : PC_ROOM_HDR_PTR_TABLE + room_id * 2 + 2], "little")
    return PC_ROOM_HDR_PTR_TABLE | (ptr16 & 0x7FFF)


def extract_and_remap_room65_stream(r4_rom: bytes) -> tuple[bytes, int]:
    """Extract V20 room $65 object+door stream from prison-r4 and remap 0x32 -> (0x6E, size=1)."""
    obj_snes = read_ptr24(r4_rom, PC_ROOM_OBJ_PTRS + 0x65 * 3)
    door_snes = read_ptr24(r4_rom, PC_ROOM_DOOR_PTRS + 0x65 * 3)
    obj_pc = snes_to_pc(obj_snes)
    door_pc = snes_to_pc(door_snes)
    if door_pc <= obj_pc or r4_rom[obj_pc : obj_pc + 2] != b"\xF1\x1C":
        raise ValueError(f"Unexpected prison-r4 $65 header at 0x{obj_pc:X}: {r4_rom[obj_pc:obj_pc+2].hex()}")
    if r4_rom[door_pc - 2 : door_pc] != b"\xF0\xFF":
        raise ValueError("Missing F0 FF door list marker before room $65 doors")

    cur = door_pc
    while not (r4_rom[cur] == 0xFF and r4_rom[cur + 1] == 0xFF):
        cur += 2
    end_pc = cur + 2
    stream = bytearray(r4_rom[obj_pc:end_pc])
    door_rel = door_pc - obj_pc

    # Walk the 3 object lists strictly: drop redundant y=26..29 list=1 objects
    # (which otherwise occlude BG2 holes) and remap both 0x32->0x6E holes onto
    # list=1 (BG1) so prio=0 holes sit in front of BG2 walls yet behind OBJ prio=2 Link.
    pos = 2
    li = 0
    lists: list[list[bytes]] = [[], [], []]
    dropped = 0
    remapped: list[tuple[int, int]] = []
    drop_l1_ceil = {(8, 26), (28, 26), (8, 28), (28, 28)}
    drop_l1_walls = {(6, 26, 4), (24, 26, 7)}
    while pos < door_rel - 2 and li < 3:
        b0, b1 = stream[pos], stream[pos + 1]
        if b0 == 0xFF and b1 == 0xFF:
            pos += 2
            li += 1
            continue
        b2 = stream[pos + 2]
        entry = bytes(stream[pos : pos + 3])
        pos += 3
        if b0 < 0xFC and b2 < 0xF8:
            x = b0 >> 2
            y = b1 >> 2
            sz = ((b0 & 0x03) << 2) | (b1 & 0x03)
            if li == 1 and (
                (b2 == 0x00 and sz == 1 and (x, y) in drop_l1_ceil)
                or (b2 == 0x01 and (x, y, sz) in drop_l1_walls)
            ):
                dropped += 1
                continue
            if b2 == 0x32:
                if li != 2 or sz != 4 or (x, y) not in ((27, 26), (7, 26)):
                    raise ValueError(f"Unexpected 0x32 object in prison-r4 $65: list={li} ({x},{y}) sz={sz}")
                new_sz = 1
                nb0 = (x << 2) | ((new_sz >> 2) & 0x03)
                nb1 = (y << 2) | (new_sz & 0x03)
                lists[1].append(bytes([nb0, nb1, 0x6E]))
                remapped.append((x, y))
                continue
        lists[li].append(entry)
    if li != 2 or pos != door_rel - 2:
        raise ValueError(f"Unexpected Room $65 object stream end: li={li}, pos={pos}, door_rel-2={door_rel - 2}")
    if dropped != 6:
        raise ValueError(f"Expected 6 redundant list=1 y=26..29 objects dropped in $65, got {dropped}")
    if sorted(remapped) != [(7, 26), (27, 26)]:
        raise ValueError(f"Expected 2 remapped 0x32->0x6E holes at (7,26),(27,26), got {remapped}")
    out = (
        bytes(stream[:2])
        + b"".join(lists[0])
        + b"\xFF\xFF"
        + b"".join(lists[1])
        + b"\xFF\xFF"
        + b"".join(lists[2])
        + bytes(stream[door_rel - 2 :])
    )
    new_door_rel = len(out) - (len(stream) - door_rel)
    return out, new_door_rel


def find_free_bank29_gap(z3ed: str, rom_path: Path, manifest_path: Path, needed: int) -> int:
    data = run_z3ed_json(
        z3ed,
        ["dungeon-stream-plan", f"--rom={rom_path}", "--kind=objects", f"--manifest={manifest_path}"],
    )
    gaps = (
        data.get("allocatable_intervals")
        or data.get("free_intervals")
        or data.get("free_gaps")
        or data.get("free_regions")
        or []
    )
    candidates: list[tuple[int, int]] = []
    for g in gaps:
        size = int(g.get("bytes", 0))
        begin_pc = int(str(g["begin_pc"]), 0)
        end_pc = int(str(g["end_pc"]), 0)
        if size >= needed and 0x148000 <= begin_pc and end_pc <= 0x150000:
            candidates.append((size, end_pc - needed))
    if not candidates:
        raise RuntimeError(f"No Bank $29 allocatable gap >= {needed} bytes")
    candidates.sort(key=lambda t: t[0], reverse=True)
    return candidates[0][1]


def encode_collision_tiles(tiles: list[list[int]]) -> bytes:
    """Pack [offset, value] pairs into ALTTP rectangle+single custom collision stream."""
    grid: list[list[int | None]] = [[None] * 64 for _ in range(64)]
    for idx, val in tiles:
        grid[idx // 64][idx % 64] = val

    covered = [[False] * 64 for _ in range(64)]
    rects: list[tuple[int, int, int, list[int]]] = []
    singles: list[tuple[int, int]] = []
    for y in range(64):
        for x in range(64):
            val = grid[y][x]
            if val is None or covered[y][x]:
                continue
            max_w = 0
            while x + max_w < 64 and not covered[y][x + max_w] and grid[y][x + max_w] == val:
                max_w += 1
            best_area, best_w, best_h = 1, 1, 1
            cur_w = max_w
            for h in range(1, 65 - y):
                w = 0
                while w < cur_w and not covered[y + h - 1][x + w] and grid[y + h - 1][x + w] == val:
                    w += 1
                cur_w = w
                if cur_w == 0:
                    break
                if cur_w * h > best_area:
                    best_area, best_w, best_h = cur_w * h, cur_w, h
            if best_area <= 2:
                singles.append((y * 64 + x, val))
                covered[y][x] = True
            else:
                payload: list[int] = []
                for dy in range(best_h):
                    for dx in range(best_w):
                        covered[y + dy][x + dx] = True
                        payload.append(val)
                rects.append((y * 64 + x, best_w, best_h, payload))

    out = bytearray()
    for base_off, w, h, payload in rects:
        out.extend(base_off.to_bytes(2, "little"))
        out.append(w)
        out.append(h)
        out.extend(payload)
    if singles:
        out.extend(b"\xF0\xF0")
        for off, val in singles:
            out.extend(off.to_bytes(2, "little"))
            out.append(val)
    out.extend(b"\xFF\xFF")
    return bytes(out)


def decode_collision_stream(rom: bytes | bytearray, snes_ptr: int) -> tuple[dict[int, int], int]:
    cur = snes_to_pc(snes_ptr)
    if not (PC_CC_WINDOW_START <= cur < PC_CC_WINDOW_END):
        raise AssertionError(f"Collision pointer ${snes_ptr:06X} (PC 0x{cur:X}) outside [0x12CE00, 0x12E000)")
    tiles: dict[int, int] = {}
    single_mode = False
    while cur + 1 < PC_CC_WINDOW_END:
        word = rom[cur] | (rom[cur + 1] << 8)
        cur += 2
        if word == 0xFFFF:
            return tiles, cur
        if word == 0xF0F0:
            single_mode = True
            continue
        if single_mode:
            tiles[word] = rom[cur]
            cur += 1
            continue
        w, h = rom[cur], rom[cur + 1]
        cur += 2
        if w == 0 or h == 0 or cur + w * h > PC_CC_WINDOW_END:
            raise AssertionError(f"Malformed collision rect w={w} h={h} at 0x{cur:X}")
        for r in range(h):
            row_off = word + r * 64
            for c in range(w):
                tiles[row_off + c] = rom[cur]
                cur += 1
    raise AssertionError("Unterminated custom collision stream before 0x12E000")


def encode_type1_plan_edits(existing_objs: list[dict[str, Any]], desired: list[dict[str, int]]) -> list[dict[str, Any]]:
    have = {
        (int(str(o["object_id"]), 0), int(o["x"]), int(o["y"]), int(o.get("size", 0)))
        for o in existing_objs
    }
    edits = []
    for item in desired:
        key = (item["id"], item["x"], item["y"], item["size"])
        if key not in have:
            edits.append({"op": "append", "object": item})
    return edits


def apply_object_plan(z3ed: str, rom_path: Path, room_id: int, edits: list[dict[str, Any]], manifest: Path, write: bool) -> None:
    if not edits:
        return
    sha = sha256_bytes(rom_path.read_bytes())
    plan = {"version": 1, "room": room_id, "rom_sha256": sha, "edits": edits}
    with tempfile.NamedTemporaryFile("w", suffix=f"_r{room_id:02X}.json", delete=False) as tf:
        json.dump(plan, tf, indent=2)
        plan_path = Path(tf.name)
    try:
        args = [
            "dungeon-apply-object-plan",
            f"--rom={rom_path}",
            f"--room={room_id}",
            f"--object-plan={plan_path}",
            f"--manifest={manifest}",
        ]
        if write:
            args.append("--write")
        run_z3ed_json(z3ed, args)
    finally:
        plan_path.unlink(missing_ok=True)


def resolve_chest_table(rom: bytes | bytearray) -> tuple[int, int, int]:
    """Return (table_pc, active_count, max_records) honoring vanilla or OOSX chest tables."""
    ptr = read_ptr24(rom, PC_CHEST_PTR)
    rec_len = int.from_bytes(rom[PC_CHEST_LEN : PC_CHEST_LEN + 2], "little")
    if rec_len < 3 or rec_len % 3 != 0:
        raise ValueError(f"Invalid chest table byte length at $01:EBF6: {rec_len}")
    if ptr == OOSX_CHEST_SNES:
        table_pc, max_records = OOSX_CHEST_PC, OOSX_CHEST_MAX_RECORDS
    elif ptr == 0x01E96E:
        table_pc, max_records = PC_CHEST_TABLE, NATIVE_CHEST_MAX_RECORDS
    else:
        raise ValueError(f"Unexpected chest pointer at $01:EBFB: ${ptr:06X}")
    count = rec_len // 3
    if count > max_records:
        raise ValueError(f"Chest count {count} exceeds table capacity {max_records}")
    return table_pc, count, max_records


def ensure_room54_bow_big_chest(rom: bytearray, *, write: bool = True) -> dict[str, Any]:
    """Idempotently ensure Room $54 Big Chest ($8054 -> $0B Full Bow) while keeping $66 Compass ($25)."""
    table_pc, count, max_records = resolve_chest_table(rom)
    matches_66: list[int] = []
    matches_54: list[int] = []
    for i in range(count):
        off = table_pc + i * 3
        hdr = int.from_bytes(rom[off : off + 2], "little")
        if hdr == RM66_COMPASS_HEADER:
            matches_66.append(i)
        elif hdr == RM54_BIG_CHEST_HEADER:
            matches_54.append(i)
    if len(matches_66) != 1:
        raise ValueError(f"Expected 1 Room $66 chest record, found {matches_66}")
    item_66 = rom[table_pc + matches_66[0] * 3 + 2]
    if item_66 != RM66_COMPASS_ITEM:
        raise ValueError(f"Expected Room $66 item 0x{RM66_COMPASS_ITEM:02X} (Compass), found 0x{item_66:02X}")

    if len(matches_54) > 1:
        raise ValueError(f"Duplicate Room $54 Big Chest records at slots {matches_54}")
    if matches_54:
        slot = matches_54[0]
        item_pc = table_pc + slot * 3 + 2
        cur_item = rom[item_pc]
        action = "already_present" if cur_item == RM54_BIG_CHEST_ITEM else "updated_item"
        if write and cur_item != RM54_BIG_CHEST_ITEM:
            rom[item_pc] = RM54_BIG_CHEST_ITEM
        new_count = count
    else:
        if count >= max_records:
            raise ValueError(f"Chest table full ({count}/{max_records}), cannot append $8054")
        slot = count
        slot_pc = table_pc + slot * 3
        if bytes(rom[slot_pc : slot_pc + 3]) != b"\xFF\xFF\xFF":
            raise ValueError(f"Expected unused FF FF FF chest slot[{slot}], found {rom[slot_pc:slot_pc+3].hex()}")
        action = "appended"
        new_count = count + 1
        if write:
            rom[slot_pc : slot_pc + 3] = struct.pack("<HB", RM54_BIG_CHEST_HEADER, RM54_BIG_CHEST_ITEM)
            struct.pack_into("<H", rom, PC_CHEST_LEN, new_count * 3)
    return {
        "chest_slot": slot,
        "chest_action": action,
        "chest_count": new_count,
        "chest_table_pc": f"0x{table_pc:06X}",
        "room66_compass_item": f"0x{item_66:02X}",
    }


def verify_staged_rom(z3ed: str, base_bytes: bytes, staged_path: Path, collision_rooms: dict[str, list[list[int]]]) -> None:
    staged = staged_path.read_bytes()
    if len(staged) != len(base_bytes):
        raise AssertionError("ROM size changed")

    # Protected regions & global sheets $10, $6F, $70 byte-identical
    if staged[PC_CC_PROTECTED_START:PC_CC_PROTECTED_END] != base_bytes[PC_CC_PROTECTED_START:PC_CC_PROTECTED_END]:
        raise AssertionError("0x12C800..0x12CD31 collision/GFX slice changed!")
    if staged[PC_CC_WINDOW_END:PC_WATER_FILL_END] != base_bytes[PC_CC_WINDOW_END:PC_WATER_FILL_END]:
        raise AssertionError("0x12E000..0x130000 water-fill tail changed!")
    if staged[0x11C000:0x11D000] != base_bytes[0x11C000:0x11D000]:
        raise AssertionError("0x11C000..0x11D000 unexpectedly modified!")
    for sid in (0x10, 0x6F, 0x70):
        for tbl in (PC_SHEET_BANK, PC_SHEET_MID, PC_SHEET_LO):
            if staged[tbl + sid] != base_bytes[tbl + sid]:
                raise AssertionError(f"Global sheet ${sid:02X} pointer byte modified!")
    s10_snes = (base_bytes[PC_SHEET_BANK + 0x10] << 16) | (base_bytes[PC_SHEET_MID + 0x10] << 8) | base_bytes[PC_SHEET_LO + 0x10]
    s10_pc = snes_to_pc(s10_snes)
    if staged[s10_pc : s10_pc + 0x800] != base_bytes[s10_pc : s10_pc + 0x800]:
        raise AssertionError("Sheet $10 stream changed!")

    # Aux $4F & Room $64/$65 headers
    if staged[AUX_GROUP_4F_PC : AUX_GROUP_4F_PC + 4] != AUX_GROUP_4F_BYTES:
        raise AssertionError("Aux group $4F mismatch")
    h64 = room_header_pc(staged, 0x64)
    h65 = room_header_pc(staged, 0x65)
    if staged[h64 + 2] != 0x4F or staged[h65 + 2] != 0x4F or staged[h65 + 3] != 0x28:
        raise AssertionError(f"Room $64/$65 headers wrong: $64={staged[h64:h64+4].hex()} $65={staged[h65:h65+4].hex()}")

    # Custom collision pointer isolation + exact decode check
    for rid in range(296):
        off = PC_CC_PTRS + rid * 3
        if rid in (0x54, 0x65):
            ptr = read_ptr24(staged, off)
            decoded, end_pc = decode_collision_stream(staged, ptr)
            if end_pc > PC_CC_WINDOW_END:
                raise AssertionError(f"Collision ${rid:02X} overran 0x12E000")
            want = {idx: val for idx, val in collision_rooms[f"0x{rid:02X}"]}
            if decoded != want:
                raise AssertionError(f"Collision ${rid:02X} decode mismatch vs V20 source")
        elif staged[off : off + 3] != base_bytes[off : off + 3]:
            raise AssertionError(f"Unexpected collision pointer change on room ${rid:02X}")

    # Chest table Option 1 invariant: Room $54 Big Chest = $0B (Full Bow), Room $66 = $25 (Compass)
    ensure_room54_bow_big_chest(bytearray(staged), write=False)
    table_pc, count, _ = resolve_chest_table(staged)
    found_54 = any(
        int.from_bytes(staged[table_pc + i * 3 : table_pc + i * 3 + 2], "little") == RM54_BIG_CHEST_HEADER
        and staged[table_pc + i * 3 + 2] == RM54_BIG_CHEST_ITEM
        for i in range(count)
    )
    if not found_54:
        raise AssertionError("Room $54 Big Chest (0x8054 -> 0x0B) missing from staged chest table")

    # Room $80, $E3, and untouched castle flow rooms ($39/$48/$55/$56/$59/$71) preservation
    with tempfile.NamedTemporaryFile(suffix="_base.sfc", delete=False) as tf:
        tf.write(base_bytes)
        base_tmp = Path(tf.name)
    try:
        for rid in (0x39, 0x48, 0x55, 0x56, 0x59, 0x71):
            if read_ptr24(staged, PC_ROOM_OBJ_PTRS + rid * 3) != read_ptr24(base_bytes, PC_ROOM_OBJ_PTRS + rid * 3):
                raise AssertionError(f"Room ${rid:02X} object pointer changed")
            if read_ptr24(staged, PC_ROOM_DOOR_PTRS + rid * 3) != read_ptr24(base_bytes, PC_ROOM_DOOR_PTRS + rid * 3):
                raise AssertionError(f"Room ${rid:02X} door pointer changed")
            if staged[PC_ROOM_SPR_PTRS + rid * 2 : PC_ROOM_SPR_PTRS + rid * 2 + 2] != base_bytes[PC_ROOM_SPR_PTRS + rid * 2 : PC_ROOM_SPR_PTRS + rid * 2 + 2]:
                raise AssertionError(f"Room ${rid:02X} sprite pointer changed")
        for rid in (0x80, 0xE3):
            if read_ptr24(staged, PC_ROOM_OBJ_PTRS + rid * 3) != read_ptr24(base_bytes, PC_ROOM_OBJ_PTRS + rid * 3):
                raise AssertionError(f"Room ${rid:02X} object pointer changed")
            if read_ptr24(staged, PC_ROOM_DOOR_PTRS + rid * 3) != read_ptr24(base_bytes, PC_ROOM_DOOR_PTRS + rid * 3):
                raise AssertionError(f"Room ${rid:02X} door pointer changed")
            if staged[PC_ROOM_SPR_PTRS + rid * 2 : PC_ROOM_SPR_PTRS + rid * 2 + 2] != base_bytes[PC_ROOM_SPR_PTRS + rid * 2 : PC_ROOM_SPR_PTRS + rid * 2 + 2]:
                raise AssertionError(f"Room ${rid:02X} sprite pointer changed")
            b_desc = run_z3ed_json(z3ed, ["dungeon-describe-room", f"--rom={base_tmp}", f"--room=0x{rid:02X}", "--include-objects"])
            s_desc = run_z3ed_json(z3ed, ["dungeon-describe-room", f"--rom={staged_path}", f"--room=0x{rid:02X}", "--include-objects"])
            for k in ("properties", "objects", "sprites", "doors"):
                if s_desc.get(k) != b_desc.get(k):
                    raise AssertionError(f"Room ${rid:02X} {k} changed")
    finally:
        base_tmp.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--baseline-rom", type=Path, default=DEFAULT_SCRATCH / "base_10c131f3.sfc")
    ap.add_argument("--out-rom", type=Path, default=DEFAULT_SCRATCH / "d3_rooms_staged.sfc")
    ap.add_argument("--out-collision-json", type=Path, default=DEFAULT_SCRATCH / "d3_custom_collision.json")
    ap.add_argument("--base-collision-json", type=Path, default=DEFAULT_BASE_COLLISION_JSON)
    ap.add_argument("--prison-r4", type=Path, default=DEFAULT_PRISON_R4)
    ap.add_argument("--collision-source", type=Path, default=DEFAULT_COLLISION_SRC)
    ap.add_argument("--dry-run-only", action="store_true")
    ap.add_argument("--allow-live-rom", action="store_true")
    ap.add_argument("--z3ed", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    assert_safe_out_path(args.out_rom, allow_live_rom=args.allow_live_rom)
    assert_safe_out_path(args.out_collision_json, allow_live_rom=args.allow_live_rom)

    for required in (args.baseline_rom, args.prison_r4, args.collision_source, args.base_collision_json):
        if not required.is_file():
            raise FileNotFoundError(f"Missing required input: {required}")

    z3ed = find_z3ed(args.z3ed)
    base_bytes = args.baseline_rom.read_bytes()
    r4_bytes = args.prison_r4.read_bytes()
    cc_src = json.loads(args.collision_source.read_text(encoding="utf-8"))
    cc_rooms = {r["room_id"]: r["tiles"] for r in cc_src["rooms"] if r["room_id"] in ("0x54", "0x65")}
    if set(cc_rooms) != {"0x54", "0x65"}:
        raise ValueError("Missing 0x54 or 0x65 in V20 collision source")

    r65_stream, r65_door_rel = extract_and_remap_room65_stream(r4_bytes)
    cc_65_bytes = encode_collision_tiles(cc_rooms["0x65"])
    cc_54_bytes = encode_collision_tiles(cc_rooms["0x54"])
    cc_total = len(cc_65_bytes) + len(cc_54_bytes)
    if PC_CC_WINDOW_START + cc_total > PC_CC_WINDOW_END:
        raise ValueError(f"Encoded collision {cc_total}B exceeds 0x12CE00..0x12E000 window")

    with tempfile.TemporaryDirectory(prefix="d3_prison_stage_") as tmpdir:
        tmp = Path(tmpdir)
        manifest = write_clean_manifest(tmp / "manifest.json")
        work_rom = tmp / "work.sfc"
        work_rom.write_bytes(base_bytes)

        d64_before = run_z3ed_json(z3ed, ["dungeon-describe-room", f"--rom={work_rom}", "--room=0x64", "--include-objects"])
        d54_before = run_z3ed_json(z3ed, ["dungeon-describe-room", f"--rom={work_rom}", "--room=0x54", "--include-objects"])
        edits_64 = encode_type1_plan_edits(d64_before.get("objects", []), ROOM_64_ADDITIONS)
        edits_54 = encode_type1_plan_edits(d54_before.get("objects", []), ROOM_54_ADDITIONS)

        if args.dry_run_only:
            chest_plan = ensure_room54_bow_big_chest(bytearray(base_bytes), write=False)
            apply_object_plan(z3ed, work_rom, 0x64, edits_64, manifest, write=False)
            apply_object_plan(z3ed, work_rom, 0x54, edits_54, manifest, write=False)
            summary = {
                "dry_run": True,
                "baseline_rom": str(args.baseline_rom),
                "baseline_sha256": sha256_bytes(base_bytes),
                "room65_stream_bytes": len(r65_stream),
                "edits_64": len(edits_64),
                "edits_54": len(edits_54),
                "collision_bytes": cc_total,
                **chest_plan,
            }
            print(json.dumps(summary, indent=2) if args.json else f"Dry-run OK: $65={len(r65_stream)}B, $64 edits={len(edits_64)}, $54 edits={len(edits_54)}, collision={cc_total}B, chest={chest_plan['chest_action']}")
            return 0

        # Allocate and write binary patches onto work_rom
        r65_pc = find_free_bank29_gap(z3ed, work_rom, manifest, len(r65_stream))
        rom = bytearray(work_rom.read_bytes())

        # Aux $4F & Room $64/$65 headers
        if rom[AUX_GROUP_4F_PC : AUX_GROUP_4F_PC + 4] not in (b"\x00\x00\x00\x00", AUX_GROUP_4F_BYTES):
            raise ValueError(f"Unexpected Aux group $4F preimage: {rom[AUX_GROUP_4F_PC:AUX_GROUP_4F_PC+4].hex()}")
        rom[AUX_GROUP_4F_PC : AUX_GROUP_4F_PC + 4] = AUX_GROUP_4F_BYTES
        rom[room_header_pc(rom, 0x64) + 2] = 0x4F
        h65 = room_header_pc(rom, 0x65)
        rom[h65 + 2] = 0x4F
        rom[h65 + 3] = 0x28

        # Clear Room $65 sprites -> shared empty $09:D502
        if rom[EMPTY_SPR_PC : EMPTY_SPR_PC + 2] != b"\x00\xFF":
            raise ValueError(f"Expected empty sprite sentinel at 0x{EMPTY_SPR_PC:X}")
        struct.pack_into("<H", rom, PC_ROOM_SPR_PTRS + 0x65 * 2, EMPTY_SPR_PTR16)

        # Write Room $65 remapped stream to Bank $29 free gap
        rom[r65_pc : r65_pc + len(r65_stream)] = r65_stream
        write_ptr24(rom, PC_ROOM_OBJ_PTRS + 0x65 * 3, pc_to_snes(r65_pc))
        write_ptr24(rom, PC_ROOM_DOOR_PTRS + 0x65 * 3, pc_to_snes(r65_pc + r65_door_rel))

        # Write custom collision strictly in PC 0x12CE00..0x12DFFF
        if any(rom[PC_CC_WINDOW_START:PC_CC_WINDOW_END]):
            # Permit overwrite only if pointers already point inside 0x12CE00..0x12E000 from our own staging
            for rid in range(296):
                if rid not in (0x54, 0x65) and PC_CC_WINDOW_START <= snes_to_pc(read_ptr24(rom, PC_CC_PTRS + rid * 3)) < PC_CC_WINDOW_END:
                    raise ValueError(f"Room ${rid:02X} already occupies 0x12CE00..0x12DFFF!")
        rom[PC_CC_WINDOW_START:PC_CC_WINDOW_END] = bytes(PC_CC_WINDOW_END - PC_CC_WINDOW_START)
        cc_65_pc = PC_CC_WINDOW_START
        cc_54_pc = cc_65_pc + len(cc_65_bytes)
        rom[cc_65_pc : cc_65_pc + len(cc_65_bytes)] = cc_65_bytes
        rom[cc_54_pc : cc_54_pc + len(cc_54_bytes)] = cc_54_bytes
        write_ptr24(rom, PC_CC_PTRS + 0x65 * 3, pc_to_snes(cc_65_pc, fastrom=False))
        write_ptr24(rom, PC_CC_PTRS + 0x54 * 3, pc_to_snes(cc_54_pc, fastrom=False))

        # Option 1 chest assignment: Room $54 Big Chest ($8054 -> $0B Full Bow), keeping $66 Compass ($25)
        chest_info = ensure_room54_bow_big_chest(rom, write=True)

        work_rom.write_bytes(bytes(rom))

        # Apply Room $64 & $54 objects via z3ed COW allocator
        apply_object_plan(z3ed, work_rom, 0x64, edits_64, manifest, write=True)
        apply_object_plan(z3ed, work_rom, 0x54, edits_54, manifest, write=True)

        verify_staged_rom(z3ed, base_bytes, work_rom, cc_rooms)

        expected_sha = sha256_bytes(work_rom.read_bytes())
        args.out_rom.parent.mkdir(parents=True, exist_ok=True)
        stage_tmp = args.out_rom.with_suffix(".sfc.tmp")
        stage_tmp.write_bytes(work_rom.read_bytes())
        os.replace(stage_tmp, args.out_rom)
        if sha256_bytes(args.out_rom.read_bytes()) != expected_sha:
            raise AssertionError("Cold readback SHA-256 mismatch on staged ROM")

        merged_cc_tmp = tmp / "d3_custom_collision.json"
        run_z3ed_json(
            z3ed,
            [
                "dungeon-export-custom-collision-json",
                f"--rom={args.out_rom}",
                "--all",
                f"--out={merged_cc_tmp}",
            ],
        )
        args.out_collision_json.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(merged_cc_tmp, args.out_collision_json)

    summary = {
        "dry_run": False,
        "baseline_rom": str(args.baseline_rom),
        "out_rom": str(args.out_rom),
        "out_sha256": expected_sha,
        "out_collision_json": str(args.out_collision_json),
        "aux_4F": [f"0x{b:02X}" for b in AUX_GROUP_4F_BYTES],
        "room65_stream_pc": f"0x{r65_pc:06X}",
        "room65_stream_bytes": len(r65_stream),
        "collision_65_pc": f"0x{cc_65_pc:06X}",
        "collision_54_pc": f"0x{cc_54_pc:06X}",
        "collision_total_bytes": cc_total,
        **chest_info,
    }
    print(json.dumps(summary, indent=2) if args.json else f"Staged {args.out_rom} (sha256={expected_sha})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
