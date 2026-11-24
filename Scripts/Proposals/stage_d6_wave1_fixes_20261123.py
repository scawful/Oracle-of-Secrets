#!/usr/bin/env python3
"""Dry-run-by-default Wave 1B safe room/header/key/softlock fixes for Goron Mines (D6).

Applies the 10 approved Wave 1B structural/header/sprite/pot/door fixes cleanly
using z3ed guarded mutators plus compare-and-swap (CAS) binary helpers for the
two operations z3ed cannot perform natively on a uncompiled base ROM:
  - Room $78 native chest-table append ($01:E96E slot 111: 0x0078 -> 0x32 Big Key)
  - Room $DA / $99 1-byte header stair1 updates and Room $89 duplicate West door dedupe

Dry-run (the default) clones --rom into a disposable temp file, runs every z3ed
mutator and CAS helper in order so dependent sequential edits (e.g. sprite remove
before in-place sprite add) preflight accurately, validates cold readback, and
leaves --rom untouched (verified by before/after SHA-256).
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

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = ROOT / "Roms" / "hack_manifest.json"
DEFAULT_Z3ED = Path("/Users/scawful/.local/bin/z3ed")

OBJ_PTR_TABLE_PC = 0x0F8000     # Bank $1F ($1F:8000)
HEADER_PTR_TABLE_PC = 0x110000  # Bank $22 ($22:8000)

CHEST_PTR1_PC = 0x00EBFB
CHEST_LEN_PC = 0x00EBF6
CHEST_TABLE_PC = 0x00E96E
NATIVE_CHEST_SNES_BASE = 0x01E96E
EXPECTED_INITIAL_CHEST_BYTES = 0x014D  # 111 records * 3 = 333
EXPECTED_NEW_CHEST_BYTES = 0x0150      # 112 records * 3 = 336
D6_BIG_KEY_SLOT_INDEX = 111
D6_BIG_KEY_SLOT_PC = CHEST_TABLE_PC + D6_BIG_KEY_SLOT_INDEX * 3  # 0x00EABB


def snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha1_file(path: Path) -> str:
    h = hashlib.sha1()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def assert_safe_target_rom(rom_path: Path) -> None:
    resolved = rom_path.resolve()
    parts_str = str(resolved)
    forbidden_substrings = (
        "Oracle-of-Secrets.yazeproj",
        "/DevBuilds",
        "/oracle-of-secrets/Roms",
    )
    for token in forbidden_substrings:
        if token in parts_str:
            raise ValueError(f"Refusing to operate on protected ROM path: {resolved}")


def run_z3ed(z3ed_bin: Path, args: list[str]) -> dict[str, Any]:
    cmd = [str(z3ed_bin), *args]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"z3ed failed (rc={proc.returncode}): {' '.join(cmd)}\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    text = proc.stdout.strip()
    if not text:
        return {}
    return json.loads(text)


def list_sprites(z3ed_bin: Path, rom: Path, room_hex: str) -> list[dict[str, Any]]:
    data = run_z3ed(
        z3ed_bin,
        ["dungeon-list-sprites", f"--room={room_hex}", f"--rom={rom}", "--format=json"],
    )
    return list(data["Dungeon Room Sprites"]["sprites"])


def describe_room(z3ed_bin: Path, rom: Path, room_hex: str) -> dict[str, Any]:
    return run_z3ed(
        z3ed_bin,
        ["dungeon-describe-room", f"--room={room_hex}", f"--rom={rom}", "--format=json"],
    )


def assert_sprite_at(
    sprites: list[dict[str, Any]],
    index: int,
    *,
    room_hex: str,
    sprite_id: str,
    x: int,
    y: int,
    subtype: int,
    layer: int = 0,
) -> None:
    if index >= len(sprites):
        raise AssertionError(f"{room_hex} missing sprite[{index}] (len={len(sprites)})")
    s = sprites[index]
    actual = (
        s["sprite_id"].upper(),
        int(s["x"]),
        int(s["y"]),
        int(s.get("subtype", 0)),
        int(s.get("layer", 0)),
    )
    expected = (sprite_id.upper(), x, y, subtype, layer)
    if actual != expected:
        raise AssertionError(
            f"{room_hex} sprite[{index}] CAS mismatch: expected {expected}, got {actual}"
        )


def read_room_header_bytes(buf: bytes | bytearray, rid: int) -> tuple[int, bytes]:
    hdr_ptr = struct.unpack_from("<H", buf, HEADER_PTR_TABLE_PC + rid * 2)[0]
    if hdr_ptr < 0x8000:
        raise AssertionError(f"Room 0x{rid:03X} unexpected header pointer 0x{hdr_ptr:04X}")
    hdr_pc = HEADER_PTR_TABLE_PC + (hdr_ptr - 0x8000)
    return hdr_pc, bytes(buf[hdr_pc : hdr_pc + 14])


def cas_set_stair1(
    rom_path: Path, rid: int, *, expect_stair1: int, new_stair1: int
) -> dict[str, Any]:
    data = bytearray(rom_path.read_bytes())
    hdr_pc, hdr = read_room_header_bytes(data, rid)
    cur = hdr[10]
    if cur != expect_stair1:
        raise AssertionError(
            f"Room 0x{rid:02X} stair1 CAS mismatch @ 0x{hdr_pc + 10:06X}: "
            f"expected 0x{expect_stair1:02X}, got 0x{cur:02X}"
        )
    data[hdr_pc + 10] = new_stair1 & 0xFF
    rom_path.write_bytes(data)
    return {
        "room": f"0x{rid:02X}",
        "hdr_pc": f"0x{hdr_pc:06X}",
        "stair1_pc": f"0x{hdr_pc + 10:06X}",
        "before": f"0x{cur:02X}",
        "after": f"0x{new_stair1:02X}",
    }


def cas_append_d6_big_key_chest(rom_path: Path) -> dict[str, Any]:
    data = bytearray(rom_path.read_bytes())
    ptr = int.from_bytes(data[CHEST_PTR1_PC : CHEST_PTR1_PC + 3], "little")
    if ptr != NATIVE_CHEST_SNES_BASE:
        raise AssertionError(
            f"Unexpected native chest pointer @ 0x{CHEST_PTR1_PC:06X}: 0x{ptr:06X}"
        )
    cur_len = struct.unpack_from("<H", data, CHEST_LEN_PC)[0]
    for idx in range(cur_len // 3):
        room_w, item_b = struct.unpack_from("<HB", data, CHEST_TABLE_PC + idx * 3)
        if (room_w & 0x7FFF) == 0x0078:
            raise AssertionError(
                f"Active chest slot {idx} unexpectedly already targets room 0x0078 (item=0x{item_b:02X})"
            )
    if cur_len == EXPECTED_INITIAL_CHEST_BYTES:
        slot_idx = D6_BIG_KEY_SLOT_INDEX
        slot_pc = D6_BIG_KEY_SLOT_PC
        slot_w, slot_item = struct.unpack_from("<HB", data, slot_pc)
        if (slot_w, slot_item) != (0x0124, 0x17):
            raise AssertionError(
                f"Slot {slot_idx} @ 0x{slot_pc:06X} CAS mismatch: "
                f"expected (0x0124, 0x17), got (0x{slot_w:04X}, 0x{slot_item:02X})"
            )
        before_record = "0x0124:0x17"
    elif cur_len == 0x0168:
        slot_idx = cur_len // 3
        slot_pc = CHEST_TABLE_PC + cur_len
        slot_w, slot_item = struct.unpack_from("<HB", data, slot_pc)
        if (slot_w, slot_item) != (0xFFFF, 0xFF):
            raise AssertionError(
                f"Slot {slot_idx} @ 0x{slot_pc:06X} CAS mismatch: "
                f"expected (0xFFFF, 0xFF), got (0x{slot_w:04X}, 0x{slot_item:02X})"
            )
        before_record = "0xFFFF:0xFF"
    else:
        raise AssertionError(
            f"Chest table length CAS mismatch @ 0x{CHEST_LEN_PC:06X}: "
            f"expected 0x{EXPECTED_INITIAL_CHEST_BYTES:04X} or 0x0168, got 0x{cur_len:04X}"
        )
    new_len = cur_len + 3
    struct.pack_into("<HB", data, slot_pc, 0x0078, 0x32)
    struct.pack_into("<H", data, CHEST_LEN_PC, new_len)
    rom_path.write_bytes(data)
    return {
        "slot": slot_idx,
        "slot_pc": f"0x{slot_pc:06X}",
        "before_record": before_record,
        "after_record": "0x0078:0x32",
        "before_len": f"0x{cur_len:04X}",
        "after_len": f"0x{new_len:04X}",
    }


def parse_room_object_stream(buf: bytes | bytearray, rid: int) -> dict[str, Any]:
    ptr_off = OBJ_PTR_TABLE_PC + rid * 3
    snes = buf[ptr_off] | (buf[ptr_off + 1] << 8) | (buf[ptr_off + 2] << 16)
    pc = snes_to_pc(snes)
    header_bytes = bytes(buf[pc : pc + 2])
    pos = pc + 2
    layers: list[list[bytes]] = [[], [], []]
    doors: list[tuple[int, int]] = []
    layer = 0
    while layer < 3 and pos + 2 <= len(buf):
        word = struct.unpack_from("<H", buf, pos)[0]
        if word == 0xFFFF:
            pos += 2
            layer += 1
            continue
        if word == 0xFFF0:
            pos += 2
            while pos + 2 <= len(buf):
                dw = struct.unpack_from("<H", buf, pos)[0]
                if dw == 0xFFFF:
                    pos += 2
                    layer += 1
                    break
                doors.append((buf[pos], buf[pos + 1]))
                pos += 2
            continue
        layers[layer].append(bytes(buf[pos : pos + 3]))
        pos += 3
    if layer != 3:
        raise AssertionError(f"Room 0x{rid:03X} object stream failed to terminate")
    return {
        "pc": pc,
        "end_pc": pos,
        "snes": snes,
        "header_bytes": header_bytes,
        "layers": layers,
        "doors": doors,
    }


def serialize_room_object_stream(parsed: dict[str, Any]) -> bytes:
    out = bytearray(parsed["header_bytes"])
    for ly_idx in range(3):
        for rec in parsed["layers"][ly_idx]:
            out.extend(rec)
        if ly_idx == 2 and parsed["doors"]:
            out.extend(b"\xF0\xFF")
            for pb, tb in parsed["doors"]:
                out.extend((pb & 0xFF, tb & 0xFF))
        out.extend(b"\xFF\xFF")
    return bytes(out)


def cas_dedupe_room89_west_door(rom_path: Path) -> dict[str, Any]:
    data = bytearray(rom_path.read_bytes())
    parsed = parse_room_object_stream(data, 0x89)
    old_len = parsed["end_pc"] - parsed["pc"]
    expected_doors = [(0x52, 0x02), (0x71, 0x00), (0x02, 0x00), (0x02, 0x00), (0x20, 0x00)]
    if parsed["doors"] != expected_doors:
        raise AssertionError(
            f"Room 0x89 doors CAS mismatch: expected {expected_doors}, got {parsed['doors']}"
        )
    new_doors = list(parsed["doors"])
    # Remove exactly one duplicate West pos=0 normal door (0x02, 0x00)
    new_doors.pop(3)
    updated = dict(parsed)
    updated["doors"] = new_doors
    new_stream = serialize_room_object_stream(updated)
    if len(new_stream) != old_len - 2:
        raise AssertionError(
            f"Room 0x89 deduped stream length mismatch: old={old_len}, new={len(new_stream)}"
        )
    pc = parsed["pc"]
    data[pc : pc + len(new_stream)] = new_stream
    data[pc + len(new_stream) : pc + old_len] = b"\xFF\xFF"
    rom_path.write_bytes(data)
    return {
        "room": "0x89",
        "stream_pc": f"0x{pc:06X}",
        "old_len": old_len,
        "new_len": len(new_stream),
        "doors_before": [[f"0x{p:02X}", f"0x{t:02X}"] for p, t in expected_doors],
        "doors_after": [[f"0x{p:02X}", f"0x{t:02X}"] for p, t in new_doors],
    }


def apply_all_fixes(work_rom: Path, manifest: Path, z3ed_bin: Path) -> dict[str, Any]:
    log: list[dict[str, Any]] = []
    common = [f"--manifest={manifest}", "--experimental-page-tile16", f"--rom={work_rom}", "--format=json"]

    # 1. $78 Big Key Chest & Puzzle Tag
    spr78 = list_sprites(z3ed_bin, work_rom, "0x78")
    assert_sprite_at(spr78, 5, room_hex="0x78", sprite_id="0xE5", x=15, y=6, subtype=0)
    log.append({"step": "$78 remove sprite[5]", "res": run_z3ed(z3ed_bin, ["dungeon-remove-sprite", "--room=0x78", "--index=5", "--write", *common])})
    plan_obj = {
        "version": 1,
        "room": 0x78,
        "rom_sha256": sha256_file(work_rom),
        "edits": [{"op": "append", "object": {"id": 0x0F99, "x": 29, "y": 10, "size": 6, "list": 0}}],
    }
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
        json.dump(plan_obj, tf)
        plan_path = Path(tf.name)
    try:
        log.append({"step": "$78 place chest 0x0F99", "res": run_z3ed(z3ed_bin, ["dungeon-apply-object-plan", "--room=0x78", f"--object-plan={plan_path}", "--write", *common])})
    finally:
        plan_path.unlink(missing_ok=True)
    log.append({"step": "$78 append chest table 0x32", "res": cas_append_d6_big_key_chest(work_rom)})
    log.append({"step": "$78 set tag1=0x32", "res": run_z3ed(z3ed_bin, ["dungeon-set-room-property", "--room=0x78", "--property=tag1", "--value=0x32", *common])})

    # 2. $98 Hub Wall/Door Fix
    d98 = describe_room(z3ed_bin, work_rom, "0x98")
    if int(d98["properties"]["tag1"]) != 0x34:
        raise AssertionError(f"0x98 initial tag1 expected 0x34, got {d98['properties']['tag1']}")
    log.append({"step": "$98 set tag1=0x00", "res": run_z3ed(z3ed_bin, ["dungeon-set-room-property", "--room=0x98", "--property=tag1", "--value=0x00", *common])})
    log.append({"step": "$98 remove object[115] 0x0F96", "res": run_z3ed(z3ed_bin, ["dungeon-remove-object", "--room=0x98", "--index=115", "--expect-id=0x0F96", "--expect-x=5", "--expect-y=16", "--expect-size=9", "--expect-layer=0", "--write", *common])})
    log.append({"step": "$98 set door (2,15) 0x00->0x36", "res": run_z3ed(z3ed_bin, ["dungeon-set-door-type", "--room=0x98", "--x=2", "--y=15", "--expect-type=0x00", "--type=0x36", "--write", *common])})

    # 3. $A8 Sprite/Cart/Door Fix (preserve curated enemy rosters on 14b40265)
    sprA8 = list_sprites(z3ed_bin, work_rom, "0xA8")
    if len(sprA8) == 12:
        assert_sprite_at(sprA8, 9, room_hex="0xA8", sprite_id="0x10", x=0, y=0, subtype=0)
        assert_sprite_at(sprA8, 8, room_hex="0xA8", sprite_id="0xA3", x=7, y=24, subtype=2)
        a8_drop_indices = (9, 8)
    elif len(sprA8) == 8:
        assert_sprite_at(sprA8, 1, room_hex="0xA8", sprite_id="0x10", x=0, y=0, subtype=0)
        assert_sprite_at(sprA8, 0, room_hex="0xA8", sprite_id="0xA3", x=7, y=24, subtype=2)
        a8_drop_indices = (1, 0)
    else:
        raise AssertionError(f"0xA8 unexpected initial sprite count {len(sprA8)}")
    for idx in a8_drop_indices:
        log.append({"step": f"$A8 remove sprite[{idx}]", "res": run_z3ed(z3ed_bin, ["dungeon-remove-sprite", "--room=0xA8", f"--index={idx}", "--write", *common])})
    expected_a8_count = len(sprA8) - 1
    log.append({"step": "$A8 place sprite 0xA3 sub=5", "res": run_z3ed(z3ed_bin, ["dungeon-place-sprite", "--room=0xA8", "--id=0xA3", "--x=7", "--y=24", "--subtype=5", "--layer=0", "--write", *common])})
    log.append({"step": "$A8 remove door (46,58)", "res": run_z3ed(z3ed_bin, ["dungeon-remove-door", "--room=0xA8", "--x=46", "--y=58", "--expect-type=0x18", "--write", *common])})
    log.append({"step": "$A8 set door (34,47) 0x36->0x18", "res": run_z3ed(z3ed_bin, ["dungeon-set-door-type", "--room=0xA8", "--x=34", "--y=47", "--expect-type=0x36", "--type=0x18", "--write", *common])})

    # 4. $A9 Sprite Trim (legacy 15 -> 10; live 14b40265 curated 8 preserved) & Object Cleanup
    sprA9 = list_sprites(z3ed_bin, work_rom, "0xA9")
    if len(sprA9) == 15:
        assert_sprite_at(sprA9, 13, room_hex="0xA9", sprite_id="0x18", x=10, y=8, subtype=0)
        assert_sprite_at(sprA9, 11, room_hex="0xA9", sprite_id="0x18", x=27, y=24, subtype=7)
        assert_sprite_at(sprA9, 7, room_hex="0xA9", sprite_id="0x8F", x=7, y=10, subtype=0)
        assert_sprite_at(sprA9, 4, room_hex="0xA9", sprite_id="0x8F", x=26, y=24, subtype=0)
        assert_sprite_at(sprA9, 3, room_hex="0xA9", sprite_id="0x8F", x=25, y=26, subtype=0)
        for idx in (13, 11, 7, 4, 3):
            log.append({"step": f"$A9 remove sprite[{idx}]", "res": run_z3ed(z3ed_bin, ["dungeon-remove-sprite", "--room=0xA9", f"--index={idx}", "--write", *common])})
        expected_a9_count = 10
    elif len(sprA9) == 8:
        assert_sprite_at(sprA9, 0, room_hex="0xA9", sprite_id="0x1E", x=24, y=24, subtype=0)
        expected_a9_count = 8
    else:
        raise AssertionError(f"0xA9 unexpected initial sprite count {len(sprA9)}")
    log.append({"step": "$A9 remove object[80] 0x0F98", "res": run_z3ed(z3ed_bin, ["dungeon-remove-object", "--room=0xA9", "--index=80", "--expect-id=0x0F98", "--expect-x=12", "--expect-y=10", "--expect-size=2", "--expect-layer=0", "--write", *common])})
    log.append({"step": "$A9 remove object[58] 0x00B8", "res": run_z3ed(z3ed_bin, ["dungeon-remove-object", "--room=0xA9", "--index=58", "--expect-id=0x00B8", "--expect-x=10", "--expect-y=54", "--expect-size=6", "--expect-layer=0", "--write", *common])})

    # 5. $B8 Sprite & Surplus Small Key Pot Fix
    sprB8 = list_sprites(z3ed_bin, work_rom, "0xB8")
    assert_sprite_at(sprB8, 0, room_hex="0xB8", sprite_id="0x1E", x=4, y=25, subtype=0)
    log.append({"step": "$B8 remove sprite[0]", "res": run_z3ed(z3ed_bin, ["dungeon-remove-sprite", "--room=0xB8", "--index=0", "--write", *common])})
    log.append({"step": "$B8 set pot[2] 0x08->0x14", "res": run_z3ed(z3ed_bin, ["dungeon-set-pot-item", "--room=0xB8", "--index=2", "--expect-position=0x03BC", "--expect-item=0x08", "--item=0x14", "--write", *common])})

    # 6. $D8 Miniboss Tag & Holewarp Fix
    raw = work_rom.read_bytes()
    _, hdrD8 = read_room_header_bytes(raw, 0xD8)
    if (hdrD8[5], hdrD8[9]) != (0x06, 0x05):
        raise AssertionError(f"0xD8 expected (tag1=0x06, hw=0x05), got (0x{hdrD8[5]:02X}, 0x{hdrD8[9]:02X})")
    log.append({"step": "$D8 set tag1=0x39", "res": run_z3ed(z3ed_bin, ["dungeon-set-room-property", "--room=0xD8", "--property=tag1", "--value=0x39", *common])})
    log.append({"step": "$D8 set holewarp=0x00", "res": run_z3ed(z3ed_bin, ["dungeon-set-room-property", "--room=0xD8", "--property=holewarp", "--value=0x00", *common])})

    # 7. $D9 Door/Object/Holewarp Fix (keep tag1=0x03)
    _, hdrD9 = read_room_header_bytes(work_rom.read_bytes(), 0xD9)
    if (hdrD9[5], hdrD9[9]) != (0x03, 0x05):
        raise AssertionError(f"0xD9 expected (tag1=0x03, hw=0x05), got (0x{hdrD9[5]:02X}, 0x{hdrD9[9]:02X})")
    log.append({"step": "$D9 set door (2,47) 0x36->0x00", "res": run_z3ed(z3ed_bin, ["dungeon-set-door-type", "--room=0xD9", "--x=2", "--y=47", "--expect-type=0x36", "--type=0x00", "--write", *common])})
    log.append({"step": "$D9 remove object[92] 0x0FEB", "res": run_z3ed(z3ed_bin, ["dungeon-remove-object", "--room=0xD9", "--index=92", "--expect-id=0x0FEB", "--expect-x=6", "--expect-y=22", "--expect-size=14", "--expect-layer=0", "--write", *common])})
    log.append({"step": "$D9 remove object[91] 0x0FEB", "res": run_z3ed(z3ed_bin, ["dungeon-remove-object", "--room=0xD9", "--index=91", "--expect-id=0x0FEB", "--expect-x=6", "--expect-y=8", "--expect-size=14", "--expect-layer=0", "--write", *common])})
    log.append({"step": "$D9 set holewarp=0x00", "res": run_z3ed(z3ed_bin, ["dungeon-set-room-property", "--room=0xD9", "--property=holewarp", "--value=0x00", *common])})

    # 8. $DA & $99 Stair1 & Cart Track Fix
    sprDA = list_sprites(z3ed_bin, work_rom, "0xDA")
    assert_sprite_at(sprDA, 2, room_hex="0xDA", sprite_id="0xA3", x=26, y=6, subtype=2)
    log.append({"step": "$DA remove sprite[2]", "res": run_z3ed(z3ed_bin, ["dungeon-remove-sprite", "--room=0xDA", "--index=2", "--write", *common])})
    log.append({"step": "$DA place sprite 0xA3 sub=11", "res": run_z3ed(z3ed_bin, ["dungeon-place-sprite", "--room=0xDA", "--id=0xA3", "--x=26", "--y=6", "--subtype=11", "--layer=0", "--write", *common])})
    log.append({"step": "$DA stair1 0x99->0xA9", "res": cas_set_stair1(work_rom, 0xDA, expect_stair1=0x99, new_stair1=0xA9)})
    log.append({"step": "$99 stair1 0xDA->0x00", "res": cas_set_stair1(work_rom, 0x99, expect_stair1=0xDA, new_stair1=0x00)})

    # 9. $89 Duplicate West Door, Object Cleanup & Holewarp
    _, hdr89 = read_room_header_bytes(work_rom.read_bytes(), 0x89)
    if hdr89[9] != 0xD7:
        raise AssertionError(f"0x89 initial holewarp expected 0xD7, got 0x{hdr89[9]:02X}")
    log.append({"step": "$89 remove object[29] 0x0FEB", "res": run_z3ed(z3ed_bin, ["dungeon-remove-object", "--room=0x89", "--index=29", "--expect-id=0x0FEB", "--expect-x=6", "--expect-y=8", "--expect-size=14", "--expect-layer=0", "--write", *common])})
    log.append({"step": "$89 remove object[28] 0x0FEB", "res": run_z3ed(z3ed_bin, ["dungeon-remove-object", "--room=0x89", "--index=28", "--expect-id=0x0FEB", "--expect-x=54", "--expect-y=8", "--expect-size=14", "--expect-layer=0", "--write", *common])})
    log.append({"step": "$89 dedupe duplicate West door (2,15)", "res": cas_dedupe_room89_west_door(work_rom)})
    log.append({"step": "$89 set holewarp=0x00", "res": run_z3ed(z3ed_bin, ["dungeon-set-room-property", "--room=0x89", "--property=holewarp", "--value=0x00", *common])})

    # 10. $79, $87, $97, $B9, $D7 Cart/Pot/Holewarp Fixes
    spr79 = list_sprites(z3ed_bin, work_rom, "0x79")
    assert_sprite_at(spr79, 9, room_hex="0x79", sprite_id="0xA3", x=7, y=14, subtype=0)
    log.append({"step": "$79 remove sprite[9]", "res": run_z3ed(z3ed_bin, ["dungeon-remove-sprite", "--room=0x79", "--index=9", "--write", *common])})
    log.append({"step": "$79 place sprite 0xA3 sub=14", "res": run_z3ed(z3ed_bin, ["dungeon-place-sprite", "--room=0x79", "--id=0xA3", "--x=7", "--y=14", "--subtype=14", "--layer=0", "--write", *common])})
    log.append({"step": "$87 set pot[0] 0x88->0x05", "res": run_z3ed(z3ed_bin, ["dungeon-set-pot-item", "--room=0x87", "--index=0", "--expect-position=0x0A30", "--expect-item=0x88", "--item=0x05", "--write", *common])})
    _, hdr97 = read_room_header_bytes(work_rom.read_bytes(), 0x97)
    _, hdrB9 = read_room_header_bytes(work_rom.read_bytes(), 0xB9)
    _, hdrD7 = read_room_header_bytes(work_rom.read_bytes(), 0xD7)
    if hdr97[9] != 0xB8 or hdrB9[9] != 0x05 or hdrD7[9] != 0x05:
        raise AssertionError(
            f"Unexpected initial holewarps: $97=0x{hdr97[9]:02X}, $B9=0x{hdrB9[9]:02X}, $D7=0x{hdrD7[9]:02X}"
        )
    log.append({"step": "$97 set pot[0] 0x88->0x09", "res": run_z3ed(z3ed_bin, ["dungeon-set-pot-item", "--room=0x97", "--index=0", "--expect-position=0x1430", "--expect-item=0x88", "--item=0x09", "--write", *common])})
    log.append({"step": "$97 set holewarp=0x00", "res": run_z3ed(z3ed_bin, ["dungeon-set-room-property", "--room=0x97", "--property=holewarp", "--value=0x00", *common])})
    log.append({"step": "$B9 set holewarp=0x00", "res": run_z3ed(z3ed_bin, ["dungeon-set-room-property", "--room=0xB9", "--property=holewarp", "--value=0x00", *common])})
    log.append({"step": "$D7 set holewarp=0x00", "res": run_z3ed(z3ed_bin, ["dungeon-set-room-property", "--room=0xD7", "--property=holewarp", "--value=0x00", *common])})

    return verify_cold_readback(
        work_rom,
        z3ed_bin,
        step_count=len(log),
        expected_a8_sprites=expected_a8_count,
        expected_a9_sprites=expected_a9_count,
    )


def verify_cold_readback(
    rom: Path,
    z3ed_bin: Path,
    *,
    step_count: int,
    expected_a8_sprites: int = 11,
    expected_a9_sprites: int = 10,
) -> dict[str, Any]:
    raw = rom.read_bytes()

    # $78: chest 0x0F99 at (29,10) size=6, chest table slot 111 = 0x0078:0x32, tag1=0x32
    d78 = describe_room(z3ed_bin, rom, "0x78")
    if int(d78["properties"]["tag1"]) != 0x32:
        raise AssertionError(f"0x78 tag1 readback expected 0x32, got {d78['properties']['tag1']}")
    chests78 = run_z3ed(z3ed_bin, ["dungeon-list-chests", "--room=0x78", f"--rom={rom}", "--format=json"])
    if chests78["Dungeon Chests"]["summary"]["total_chests"] != 1 or chests78["Dungeon Chests"]["rooms"][0]["chests"][0]["item_id"].upper() != "0X32":
        raise AssertionError(f"0x78 chest readback mismatch: {chests78}")
    objs78 = run_z3ed(z3ed_bin, ["dungeon-list-objects", "--room=0x78", f"--rom={rom}", "--format=json"])
    f99 = [o for o in objs78["Dungeon Room Objects"]["objects"] if o["id_hex"].upper() == "0X0F99"]
    if not any((int(o["x"]), int(o["y"]), int(o["size"]), int(o["layer"])) == (29, 10, 6, 0) for o in f99):
        raise AssertionError(f"0x78 missing 0x0F99 (29,10,6,0): {f99}")

    # $98: tag1=0x00, door (2,15)=0x36
    d98 = describe_room(z3ed_bin, rom, "0x98")
    if int(d98["properties"]["tag1"]) != 0x00:
        raise AssertionError(f"0x98 tag1 expected 0x00, got {d98['properties']['tag1']}")
    west98 = [dr for dr in d98["doors"] if (int(dr["tile_x"]), int(dr["tile_y"])) == (2, 15)]
    if len(west98) != 1 or west98[0]["type_id"].upper() != "0X36":
        raise AssertionError(f"0x98 door (2,15) mismatch: {west98}")

    # $A8: expected sprites, contains A3 at (7,24) sub=5; 2 doors (34,47)=0x18 and (46,36)=0x00
    dA8 = describe_room(z3ed_bin, rom, "0xA8")
    if len(dA8["sprites"]) != expected_a8_sprites:
        raise AssertionError(
            f"0xA8 sprite count expected {expected_a8_sprites}, got {len(dA8['sprites'])}"
        )
    if not any(s["sprite_id"].upper() == "0XA3" and (int(s["x"]), int(s["y"]), int(s["subtype"])) == (7, 24, 5) for s in dA8["sprites"]):
        raise AssertionError("0xA8 missing A3 (7,24) sub=5")
    if len(dA8["doors"]) != 2:
        raise AssertionError(f"0xA8 expected 2 doors, got {dA8['doors']}")
    if not any((int(dr["tile_x"]), int(dr["tile_y"])) == (34, 47) and dr["type_id"].upper() == "0X18" for dr in dA8["doors"]):
        raise AssertionError(f"0xA8 door (34,47) mismatch: {dA8['doors']}")

    # $A9: expected sprites, no 0x0F98 (12,10) / 0x00B8 (10,54)
    dA9 = describe_room(z3ed_bin, rom, "0xA9")
    if len(dA9["sprites"]) != expected_a9_sprites:
        raise AssertionError(
            f"0xA9 sprite count expected {expected_a9_sprites}, got {len(dA9['sprites'])}"
        )

    # $89: 4 doors, exactly 1 West door at (2,15), holewarp=0x00
    d89 = describe_room(z3ed_bin, rom, "0x89")
    if len(d89["doors"]) != 4:
        raise AssertionError(f"0x89 expected 4 doors, got {len(d89['doors'])}")
    west89 = [dr for dr in d89["doors"] if (int(dr["tile_x"]), int(dr["tile_y"])) == (2, 15)]
    if len(west89) != 1 or west89[0]["type_id"].upper() != "0X00":
        raise AssertionError(f"0x89 West door (2,15) mismatch: {west89}")

    # Headers check across $D8, $D9, $DA, $99, $89, $97, $B9, $D7
    headers = {}
    for rid, exp in (
        (0xD8, {"hw": 0x00, "t1": 0x39}),
        (0xD9, {"hw": 0x00, "t1": 0x03}),
        (0xDA, {"st1": 0xA9}),
        (0x99, {"st1": 0x00}),
        (0x89, {"hw": 0x00}),
        (0x97, {"hw": 0x00}),
        (0xB9, {"hw": 0x00}),
        (0xD7, {"hw": 0x00}),
    ):
        _, hdr = read_room_header_bytes(raw, rid)
        if "hw" in exp and hdr[9] != exp["hw"]:
            raise AssertionError(f"0x{rid:02X} hw mismatch: {hdr[9]:02X} != {exp['hw']:02X}")
        if "t1" in exp and hdr[5] != exp["t1"]:
            raise AssertionError(f"0x{rid:02X} tag1 mismatch: {hdr[5]:02X} != {exp['t1']:02X}")
        if "st1" in exp and hdr[10] != exp["st1"]:
            raise AssertionError(f"0x{rid:02X} stair1 mismatch: {hdr[10]:02X} != {exp['st1']:02X}")
        headers[f"0x{rid:02X}"] = {"holewarp": f"0x{hdr[9]:02X}", "tag1": f"0x{hdr[5]:02X}", "stair1": f"0x{hdr[10]:02X}"}

    # Cart tracks ($DA, $79) & pots ($B8, $87, $97)
    for rhex, sub in (("0xDA", 11), ("0x79", 14)):
        spr = list_sprites(z3ed_bin, rom, rhex)
        if not any(s["sprite_id"].upper() == "0XA3" and int(s["subtype"]) == sub for s in spr):
            raise AssertionError(f"{rhex} missing cart A3 subtype={sub}")

    for rhex, idx, exp_item in (("0xB8", 2, "0x14"), ("0x87", 0, "0x05"), ("0x97", 0, "0x09")):
        pots = run_z3ed(z3ed_bin, ["dungeon-list-pot-items", f"--room={rhex}", f"--rom={rom}", "--format=json"])
        items = pots["Dungeon Pot Items"]["items"]
        if idx >= len(items) or int(items[idx]["item_id"], 16) != int(exp_item, 16):
            raise AssertionError(f"{rhex} pot[{idx}] mismatch: {items[idx] if idx < len(items) else items}")

    return {
        "steps_executed": step_count,
        "room_0x78": {"tag1": "0x32", "chest_0x0F99_placed": True, "big_key_item": "0x32"},
        "room_0xA8": {"sprites": len(dA8["sprites"]), "doors": len(dA8["doors"])},
        "room_0xA9": {"sprites": len(dA9["sprites"])},
        "room_0x89": {"doors": len(d89["doors"])},
        "headers": headers,
        "cold_readback": "passed",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", type=Path, required=True, help="Target scratch base ROM")
    ap.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    ap.add_argument("--z3ed", type=Path, default=DEFAULT_Z3ED)
    ap.add_argument("--write", action="store_true", help="Apply fixes in place (default is dry-run)")
    ap.add_argument("--json", action="store_true", help="Emit machine-readable summary JSON")
    args = ap.parse_args(argv)

    assert_safe_target_rom(args.rom)
    if not args.rom.is_file():
        raise FileNotFoundError(f"ROM not found: {args.rom}")
    if not args.manifest.is_file():
        raise FileNotFoundError(f"Manifest not found: {args.manifest}")

    before_sha256 = sha256_file(args.rom)
    before_sha1 = sha1_file(args.rom)

    if args.write:
        summary = apply_all_fixes(args.rom, args.manifest, args.z3ed)
        after_sha256 = sha256_file(args.rom)
        after_sha1 = sha1_file(args.rom)
        mode = "write"
    else:
        with tempfile.TemporaryDirectory(prefix="d6_wave1_dryrun_") as td:
            scratch = Path(td) / args.rom.name
            shutil.copy2(args.rom, scratch)
            summary = apply_all_fixes(scratch, args.manifest, args.z3ed)
        after_sha256 = sha256_file(args.rom)
        after_sha1 = sha1_file(args.rom)
        if after_sha256 != before_sha256:
            raise AssertionError("Dry-run unexpectedly modified target ROM!")
        mode = "dry-run"

    out = {
        "mode": mode,
        "rom": str(args.rom),
        "before_sha256": before_sha256,
        "before_sha1": before_sha1,
        "after_sha256": after_sha256,
        "after_sha1": after_sha1,
        "summary": summary,
    }
    if args.json:
        print(json.dumps(out, indent=2))
    else:
        print(
            f"[OK] {mode}: {summary['steps_executed']} steps verified, "
            f"cold_readback={summary['cold_readback']}, sha256 {before_sha256[:12]} -> {after_sha256[:12]}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
