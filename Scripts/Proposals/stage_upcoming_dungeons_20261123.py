#!/usr/bin/env python3
"""Deterministic, dry-run-by-default ROM stager for Phase 3 Upcoming Dungeons.

Stages all 4 upcoming dungeon wings (23 rooms) onto a Phase-2-overhauled
Oracle of Secrets ROM (`step1_l1_d2_shrines_roster.sfc` or OOSR-compatible base):
  1. Intro Docks Coastal Grotto (`intro`, 4 rooms): `0x0FD, 0x13C, 0x13D, 0x13E`
  2. Inside Lord Jabu-Jabu (`shrine`, 5 rooms): `0x130..0x134`
  3. Hall of Secrets Root Nexus (`mid`, 8 rooms): `0x012, 0x022, 0x135..0x13A`
  4. Abyss Volcanic Cave System (`late`, 6 rooms): `0x004, 0x013..0x015, 0x023..0x024`

Preserves `$0128` (Wayward NE House), `$0129..$012D` (Loomi Homes), `0x012`
(HoS Sanctuary Impa/Zelda NPC), OOSR Bank `$09` guard `$09:EABC..$09:EAEE`,
and all 11 global `key_drop != 0` markers on `0x000..0x127`.

Pending Runtime ASM Hooks (Python-only stager scope):
  SNES 8-bit room headers (`stairs[0..3]`, `holewarp`) cannot encode targets
  `>= 0x100`, so forward transitions `0x0FD -> 0x13C` and `0x022 -> 0x135`
  require a future 16-bit OOSR stair/entrance ASM hook (return paths
  `0x13C.stair1=0xFD`, `0x135.stair1=0x22`, `0x13E.holewarp=0xFD`, and
  `0x13A.holewarp=0x12` are staged on the ROM and recorded in `pending_asm_hooks`).

Dry-run by default. Pass `--apply --output <out.sfc>` to write the staged ROM.
Refuses to write inside `.yazeproj/rom`, `Roms/`, or `DevBuilds/` paths.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
from typing import Any

PROPOSALS_DIR = Path(__file__).resolve().parent
if str(PROPOSALS_DIR) not in sys.path:
    sys.path.insert(0, str(PROPOSALS_DIR))

import stage_dungeon_overhaul_20261123 as p2  # noqa: E402

HEADER_ALLOC_START_PC = 0x113680  # Bank $22 ($22:B680 after 0x128 @ $B650)
HEADER_ALLOC_END_PC = 0x114000

A7_OBJ_ALLOC_START_PC = 0x13F100  # Bank $A7 ($A7:F100 after 0x128 @ $A7:F000..$F043)
A7_OBJ_ALLOC_END_PC = 0x13FFEF

POT_ALLOC_START_PC = 0x2E0900     # Bank $5C ($5C:8900, clean zero range < 0x2E4000!)
POT_ALLOC_END_PC = 0x2E4000

CHEST_TABLE_PC = 0x0E96E          # Uncompiled base $01:E96E (Asar copies to $68:B880)
CHEST_LEN_PC = 0x00EBF6           # OpenItemChest CPX #len word ($01:EBF6)
CHEST_TABLE_RECORDS = 168
CHEST_ALLOC_START_IDX = 108       # Legacy dead-tail scan start when $01:EBF6 == 0
ENT_ROOM_PC = 0x78000             # Expanded entrance room table ($0F:8000, 2 B/slot)
ENT_DUNGEON_PC = 0x79800          # Expanded entrance dungeon byte ($0F:9800, 1 B/slot)
OOSX_META_PC = 0x342000           # $68:A000 ("OOSX" signature when compiled/editor-saved)
OOSX_CHEST_TABLE_PC = 0x343880    # $68:B880 relocated OOSX_Chests table

DIR_CODE = p2.DIR_CODE


def encode_type2_object(oid: int, x: int, y: int) -> bytes:
    """Encode ALTTP Type-2 room object (0x100..0x13F)."""
    assert 0x100 <= oid <= 0x13F
    assert 0 <= x < 64 and 0 <= y < 64
    b0 = 0xFC | ((x >> 4) & 0x03)
    b1 = ((x & 0x0F) << 4) | ((y >> 2) & 0x0F)
    b2 = ((y & 0x03) << 6) | ((oid - 0x100) & 0x3F)
    return bytes((b0, b1, b2))


def door_pair(direction: str, position: int, door_type: int) -> tuple[int, int]:
    """Encode `(pos_dir_byte, type_byte)` for a room object-stream door."""
    return ((position & 0x0F) << 4) | DIR_CODE[direction], door_type & 0xFF


def _read_room_header(buf: bytearray, rid: int) -> bytes:
    ptr = struct.unpack_from("<H", buf, p2.HEADER_PTR_TABLE_PC + rid * 2)[0]
    if ptr < 0x8000:
        return b""
    pc = p2.HEADER_PTR_TABLE_PC + (ptr - 0x8000)
    return bytes(buf[pc : pc + 14])


def _write_room_header_in_place(buf: bytearray, rid: int, hdr: bytes) -> None:
    assert len(hdr) == 14
    ptr = struct.unpack_from("<H", buf, p2.HEADER_PTR_TABLE_PC + rid * 2)[0]
    assert ptr >= 0x8000, f"Room 0x{rid:03X} has no in-place Bank $22 header"
    pc = p2.HEADER_PTR_TABLE_PC + (ptr - 0x8000)
    buf[pc : pc + 14] = hdr


class Phase3Allocators:
    """Bounds-checked ROM allocators across Banks $22, $29, $A7, $5C, $09, and chests."""

    def __init__(self, buf: bytearray) -> None:
        self.buf = buf
        self.hdr_cursor = HEADER_ALLOC_START_PC
        self.a7_cursor = A7_OBJ_ALLOC_START_PC
        self.pot_cursor = POT_ALLOC_START_PC
        self.alloc09 = p2.Bank09SpriteAllocator(buf)

        # Resume Bank $29 COW cursor AFTER any existing streams (e.g. Phase 2) in [$29:B840..FD2F)
        max_b29_end = p2.BANK29_ALLOC_START_PC
        for r in range(320):
            off = p2.OBJ_PTR_TABLE_PC + r * 3
            snes = buf[off] | (buf[off + 1] << 8) | (buf[off + 2] << 16)
            try:
                pc = p2.snes_to_pc(snes)
            except ValueError:
                continue
            if p2.BANK29_ALLOC_START_PC <= pc < p2.BANK29_ALLOC_END_PC:
                parsed = p2.parse_room_object_stream(buf, r)
                if parsed["end_pc"] > max_b29_end:
                    max_b29_end = parsed["end_pc"]
        self.alloc29 = p2.Bank29ObjectAllocator(buf)
        self.alloc29.cursor = max_b29_end

        # Honor $01:EBF6 contiguous chest length when populated; otherwise fall back to legacy tail scan.
        cur_len = struct.unpack_from("<H", buf, CHEST_LEN_PC)[0]
        if 0 < cur_len <= CHEST_TABLE_RECORDS * 3 and cur_len % 3 == 0:
            self.chest_len_managed = True
            self.start_chest_idx = cur_len // 3
            self.high_chest_idx = self.start_chest_idx
            self.free_chest_indices: list[int] = list(range(self.start_chest_idx, CHEST_TABLE_RECORDS))
        else:
            self.chest_len_managed = False
            self.start_chest_idx = CHEST_ALLOC_START_IDX
            self.high_chest_idx = 0
            self.free_chest_indices = []
            for idx in range(CHEST_ALLOC_START_IDX, CHEST_TABLE_RECORDS):
                w = struct.unpack_from("<H", buf, CHEST_TABLE_PC + idx * 3)[0]
                if (w & 0x7FFF) >= 0x120:
                    self.free_chest_indices.append(idx)

    def write_oosr_header(self, rid: int, hdr: bytes) -> dict[str, Any]:
        assert 0x130 <= rid <= 0x13E and len(hdr) == 14
        if self.hdr_cursor + 14 > HEADER_ALLOC_END_PC:
            raise RuntimeError(f"Bank $22 header overflow at room 0x{rid:03X}")
        pc = self.hdr_cursor
        self.buf[pc : pc + 14] = hdr
        self.hdr_cursor += 14
        ptr16 = 0x8000 + (pc - p2.HEADER_PTR_TABLE_PC)
        struct.pack_into("<H", self.buf, p2.HEADER_PTR_TABLE_PC + rid * 2, ptr16)
        return {"room": f"0x{rid:03X}", "ptr": f"${ptr16:04X}", "pc": f"0x{pc:06X}"}

    def write_oosr_object_stream(self, rid: int, parsed: dict[str, Any]) -> dict[str, Any]:
        assert 0x130 <= rid <= 0x13E
        blob = p2.serialize_room_object_stream(parsed)
        if self.a7_cursor + len(blob) > A7_OBJ_ALLOC_END_PC:
            raise RuntimeError(f"Bank $A7 overflow writing room 0x{rid:03X} ({len(blob)} B)")
        pc = self.a7_cursor
        self.buf[pc : pc + len(blob)] = blob
        self.a7_cursor += len(blob)
        snes = p2.pc_to_snes(pc, fastrom=True)
        off = p2.OBJ_PTR_TABLE_PC + rid * 3
        self.buf[off] = snes & 0xFF
        self.buf[off + 1] = (snes >> 8) & 0xFF
        self.buf[off + 2] = (snes >> 16) & 0xFF
        return {"room": f"0x{rid:03X}", "snes": f"${snes:06X}", "pc": f"0x{pc:06X}", "bytes": len(blob)}

    def write_pot_items(self, rid: int, items: list[tuple[int, int, int, bool]]) -> dict[str, Any]:
        """Write Bank $5C pot drops `[(tile_x, tile_y, item_id, lower_plane), ...]` for rooms < 296."""
        assert rid < 296, f"OOSR pot pad words 0x128..0x13F must remain $FFFE; cannot write pot table for 0x{rid:03X}"
        blob = bytearray()
        for tx, ty, item_id, lower in items:
            pos = ((ty & 0x3F) << 7) | ((tx & 0x3F) << 1) | (0x2000 if lower else 0)
            blob.extend(struct.pack("<HB", pos, item_id & 0xFF))
        blob.extend(b"\xFF\xFF")
        if self.pot_cursor + len(blob) > POT_ALLOC_END_PC:
            raise RuntimeError(f"Bank $5C pot overflow at room 0x{rid:03X}")
        pc = self.pot_cursor
        self.buf[pc : pc + len(blob)] = blob
        self.pot_cursor += len(blob)
        ptr16 = 0x8000 + (pc - p2.POT_DATA_BANK_PC)
        struct.pack_into("<H", self.buf, p2.POT_PTR_TABLE_PC + rid * 2, ptr16)
        return {"room": f"0x{rid:03X}", "ptr": f"${ptr16:04X}", "pc": f"0x{pc:06X}", "count": len(items)}

    def write_chest(self, rid: int, item_id: int, *, is_big: bool = False) -> dict[str, Any]:
        if not self.free_chest_indices:
            raise RuntimeError(f"No reusable tail slots left in RoomData_ChestItems for 0x{rid:03X}")
        idx = self.free_chest_indices.pop(0)
        word = (rid & 0x7FFF) | (0x8000 if is_big else 0)
        struct.pack_into("<HB", self.buf, CHEST_TABLE_PC + idx * 3, word, item_id & 0xFF)
        mirrored_oosx = False
        if self.buf[OOSX_META_PC : OOSX_META_PC + 4] == b"OOSX":
            struct.pack_into("<HB", self.buf, OOSX_CHEST_TABLE_PC + idx * 3, word, item_id & 0xFF)
            mirrored_oosx = True
        if self.chest_len_managed and idx + 1 > self.high_chest_idx:
            self.high_chest_idx = idx + 1
        return {
            "room": f"0x{rid:03X}",
            "slot": idx,
            "item": f"0x{item_id:02X}",
            "big": is_big,
            "oosx_mirrored": mirrored_oosx,
        }

    def finalize_chests(self) -> dict[str, Any]:
        """Update $01:EBF6 chest length and $FF-clear stale tail rows past the active count."""
        if not self.chest_len_managed:
            return {"managed": False}
        new_len = self.high_chest_idx * 3
        struct.pack_into("<H", self.buf, CHEST_LEN_PC, new_len)
        oosx = self.buf[OOSX_META_PC : OOSX_META_PC + 4] == b"OOSX"
        for slot in range(self.high_chest_idx, CHEST_TABLE_RECORDS):
            off = CHEST_TABLE_PC + slot * 3
            self.buf[off : off + 3] = b"\xFF\xFF\xFF"
            if oosx:
                ooff = OOSX_CHEST_TABLE_PC + slot * 3
                self.buf[ooff : ooff + 3] = b"\xFF\xFF\xFF"
        return {
            "managed": True,
            "chest_count": self.high_chest_idx,
            "chest_len_bytes": new_len,
            "cleared_tail_slots": CHEST_TABLE_RECORDS - self.high_chest_idx,
        }


def _make_header(
    *,
    bg2: int,
    pal: int,
    blk: int,
    spr: int,
    fx: int = 0,
    tag1: int = 0,
    tag2: int = 0,
    planes: tuple[int, int] = (0, 0),
    holewarp: int = 0,
    stairs: tuple[int, int, int, int] = (0, 0, 0, 0),
) -> bytes:
    return bytes((
        bg2 & 0xFF,
        pal & 0xFF,
        blk & 0xFF,
        spr & 0xFF,
        fx & 0xFF,
        tag1 & 0xFF,
        tag2 & 0xFF,
        planes[0] & 0xFF,
        planes[1] & 0xFF,
        holewarp & 0xFF,
        stairs[0] & 0xFF,
        stairs[1] & 0xFF,
        stairs[2] & 0xFF,
        stairs[3] & 0xFF,
    ))


def _make_stream(
    objs_l0: list[bytes],
    doors: list[tuple[str, int, int]],
    *,
    h2: bytes = b"\x00\x1C",  # floor1=0, floor2=0, layout=7 (open single 64x64 room)
) -> dict[str, Any]:
    return {
        "header_bytes": h2,
        "layers": [list(objs_l0), [], []],
        "doors": [door_pair(d, pos, tid) for d, pos, tid in doors],
    }


def _sp_list(specs: list[tuple[int, int, int, int]]) -> list[p2.SpriteEntry]:
    return [p2._sp(sid, x, y, kd=kd) for sid, x, y, kd in specs]


def _snapshot_preserved_state(buf: bytearray) -> dict[str, Any]:
    """Snapshot $0128, $0129..$012D, 0x012, OOSR guard, and 0x000..0x127 key drops."""
    def room_snap(rid: int) -> dict[str, bytes]:
        hp = struct.unpack_from("<H", buf, p2.HEADER_PTR_TABLE_PC + rid * 2)[0]
        op_off = p2.OBJ_PTR_TABLE_PC + rid * 3
        op = bytes(buf[op_off : op_off + 3])
        pp = struct.unpack_from("<H", buf, p2.POT_PTR_TABLE_PC + rid * 2)[0]
        if rid < 296:
            sp_ptr = struct.unpack_from("<H", buf, p2.SPRITE_PTR_TABLE_PC + rid * 2)[0]
        else:
            sp_ptr = struct.unpack_from("<H", buf, p2.OOSR_SPRITE_PTRS_PC + (rid - 0x128) * 2)[0]
        hdr_bytes = _read_room_header(buf, rid)
        obj_parsed = p2.parse_room_object_stream(buf, rid)
        obj_blob = bytes(buf[obj_parsed["pc"] : obj_parsed["end_pc"]])
        _, _, sp_end = p2.parse_sprite_list(buf, sp_ptr)
        sp_pc = 0x048000 + (sp_ptr - 0x8000)
        return {
            "hp": struct.pack("<H", hp),
            "hdr": hdr_bytes,
            "op": op,
            "obj": obj_blob,
            "pp": struct.pack("<H", pp),
            "sp_ptr": struct.pack("<H", sp_ptr),
            "sp_blob": bytes(buf[sp_pc:sp_end]),
        }

    loomi = {}
    for rid in range(0x129, 0x12E):
        op_off = p2.OBJ_PTR_TABLE_PC + rid * 3
        loomi[rid] = (
            bytes(buf[p2.HEADER_PTR_TABLE_PC + rid * 2 : p2.HEADER_PTR_TABLE_PC + rid * 2 + 2])
            + bytes(buf[op_off : op_off + 3])
            + bytes(buf[p2.POT_PTR_TABLE_PC + rid * 2 : p2.POT_PTR_TABLE_PC + rid * 2 + 2])
            + bytes(buf[p2.OOSR_SPRITE_PTRS_PC + (rid - 0x128) * 2 : p2.OOSR_SPRITE_PTRS_PC + (rid - 0x128) * 2 + 2])
        )

    kd_list = [
        (rid, idx, sp.sprite_id, sp.key_drop)
        for rid in range(296)
        for idx, sp in enumerate(
            p2.parse_sprite_list(buf, struct.unpack_from("<H", buf, p2.SPRITE_PTR_TABLE_PC + rid * 2)[0])[1]
        )
        if sp.key_drop != 0
    ]

    return {
        "r128": room_snap(0x128),
        "r012": room_snap(0x012),
        "loomi": loomi,
        "pot_pad_words": bytes(buf[0x00DDB9:0x00DDE9]),
        "b09_empty_sentinel": bytes(buf[0x04EAEC:0x04EAEE]),
        "b09_tail": bytes(buf[0x04EC88:0x04EC9F]),
        "key_drops": kd_list,
    }


def stage_jabu_rooms(al: Phase3Allocators) -> dict[str, list[dict[str, Any]]]:
    """Write just the five keyless Jabu rooms using the caller's allocations."""
    header_edits = []
    object_edits = []
    sprite_edits = []
    chest_edits = []

    # =========================================================================
    # WING 2 — Inside Lord Jabu-Jabu (tier=shrine, 0x130..0x134)
    # =========================================================================
    # 0x130: Aquatic Entrance (South 0x0E exit -> SW $7A)
    header_edits.append(al.write_oosr_header(0x130, _make_header(bg2=0x00, pal=9, blk=1, spr=17)))
    l0_130 = [
        p2.encode_type1_object(0x0C8, 10, 12, 3),
        p2.encode_type1_object(0x0C8, 10, 40, 3),
        p2.encode_type1_object(0x0C8, 38, 40, 3),
    ]
    object_edits.append(al.write_oosr_object_stream(0x130, _make_stream(l0_130, [("South", 6, 0x0E), ("East", 6, 0x00)])))
    sprite_edits.append(al.alloc09.write_room_sprites(0x130, 0x01, _sp_list([
        (0xAB, 8, 12, 0),    # CheepCheep
        (0xAB, 20, 10, 0),
        (0xAE, 18, 20, 0),   # SeaUrchin
    ])))

    # 0x131: Belly Switch Puzzle -> East 0x18 Shutter (tag1=0x17)
    header_edits.append(al.write_oosr_header(0x131, _make_header(bg2=0x00, pal=9, blk=1, spr=17, tag1=0x17)))
    l0_131 = [
        p2.encode_type3_object(0xFD0, 50, 16),     # Pressure plate near E6
        p2.encode_type1_object(0x0C8, 12, 40, 3),
        p2.encode_type1_object(0x0DE, 22, 26, 0),
    ]
    object_edits.append(al.write_oosr_object_stream(0x131, _make_stream(l0_131, [("West", 0, 0x00), ("East", 6, 0x18)])))
    sprite_edits.append(al.alloc09.write_room_sprites(0x131, 0x01, _sp_list([
        (0x08, 10, 22, 0),
        (0x08, 22, 22, 0),
        (0xAE, 20, 10, 0),
        (0x8A, 14, 20, 0),
    ])))

    # 0x132: Tide/Crystal Valve + open east door + W0 return plate
    header_edits.append(al.write_oosr_header(0x132, _make_header(bg2=0x00, pal=9, blk=1, spr=17, tag1=0x17)))
    l0_132 = [
        p2.encode_type3_object(0xFD0, 8, 16),      # Reopen W0 shutter from East
        p2.encode_type1_object(0x093, 32, 16, 1),  # Crystal barrier block (switch_crystal)
        p2.encode_type3_object(0xFAF, 46, 24),
        p2.encode_type1_object(0x0C8, 24, 40, 3),
        p2.encode_type1_object(0x0CA, 16, 32, 2),  # Digestive current
        p2.encode_type1_object(0x0DE, 34, 26, 0),
    ]
    object_edits.append(al.write_oosr_object_stream(0x132, _make_stream(l0_132, [("West", 0, 0x18), ("East", 6, 0x00)])))
    sprite_edits.append(al.alloc09.write_room_sprites(0x132, 0x01, _sp_list([
        (0x1E, 16, 18, 0),   # PegSwitch
        (0xAE, 10, 22, 0),
        (0xAE, 22, 10, 0),
        (0xAB, 20, 22, 0),
        (0x8A, 10, 12, 0),
        (0x5C, 24, 20, 0),
    ])))

    # 0x133: Pre-Boss Combat Arena (tag1=0x0A Clear Full Tile -> East 0x18)
    header_edits.append(al.write_oosr_header(0x133, _make_header(bg2=0x00, pal=9, blk=1, spr=17, tag1=0x0A)))
    l0_133 = [
        p2.encode_type1_object(0x0C8, 22, 38, 3),
        p2.encode_type1_object(0x0C8, 10, 14, 1),
        p2.encode_type1_object(0x0CA, 16, 32, 2),  # Digestive current
        p2.encode_type1_object(0x0DE, 26, 26, 0),
    ]
    object_edits.append(al.write_oosr_object_stream(0x133, _make_stream(l0_133, [("West", 0, 0x00), ("East", 6, 0x18)])))
    sprite_edits.append(al.alloc09.write_room_sprites(0x133, 0x01, _sp_list([
        (0xAB, 8, 10, 0),
        (0xAB, 22, 22, 0),
        (0xAE, 22, 10, 0),
        (0xAE, 8, 22, 0),
        (0x5C, 12, 16, 0),
        (0x5C, 20, 16, 0),
    ])))

    # 0x134: Sacred Heart chamber (tag1=0x17 + W0 plate, 0xFCA Return Warp, Reward Chest)
    header_edits.append(al.write_oosr_header(0x134, _make_header(bg2=0x00, pal=9, blk=1, spr=17, tag1=0x17)))
    l0_134 = [
        p2.encode_type3_object(0xFD0, 8, 16),      # Reopen W0 shutter from Boss room
        p2.encode_type3_object(0xFCA, 30, 12),     # Return Warp Tile
        p2.encode_type3_object(0xF99, 44, 14),     # Reward Chest
        p2.encode_type1_object(0x0C8, 24, 42, 3),
        p2.encode_type1_object(0x0DE, 16, 36, 0),
    ]
    object_edits.append(al.write_oosr_object_stream(0x134, _make_stream(l0_134, [("West", 0, 0x18)])))
    chest_edits.append(al.write_chest(0x134, 0x18))  # Cane of Byrna
    sprite_edits.append(al.alloc09.write_room_sprites(0x134, 0x01, _sp_list([
        (0xAE, 22, 22, 0),
        (0x5C, 10, 22, 0),
        (0x5C, 24, 12, 0),
    ])))

    return {"headers": header_edits, "objects": object_edits,
            "sprites": sprite_edits, "chests": chest_edits}


def apply_blueprints_bytes(raw: bytes, *, include_volcanic: bool = False) -> tuple[bytes, dict[str, Any]]:
    """Apply Phase 3 dungeon wings deterministically to `raw` ROM bytes (Abyss Volcanic opt-in)."""
    if raw[p2.OOSR_META_PC : p2.OOSR_META_PC + 4] != b"OOSR":
        raise ValueError("Input ROM must be OOSR-staged (expected 'OOSR' metadata at 0x07FE80)")

    buf = bytearray(raw)
    snap_before = _snapshot_preserved_state(buf)
    al = Phase3Allocators(buf)

    header_edits: list[dict[str, Any]] = []
    object_edits: list[dict[str, Any]] = []
    pot_edits: list[dict[str, Any]] = []
    chest_edits: list[dict[str, Any]] = []
    sprite_edits: list[dict[str, Any]] = []
    forward_stair_edits: list[dict[str, Any]] = []
    entrance_dungeon_edits: list[dict[str, Any]] = []

    def add_pot_sk(l0: list[bytes], rid: int, tx: int, ty: int) -> None:
        l0.append(p2.encode_type3_object(0xFAF, tx, ty))
        pot_edits.append(al.write_pot_items(rid, [(tx, ty, 0x08, False)]))

    # =========================================================================
    # WING 1 — Intro Docks Coastal Grotto (tier=intro, 0x0FD, 0x13C..0x13E)
    # =========================================================================
    # 0x0FD: safe coastal entrance (keep cave objs & South 0x10 exit; add 3rd spiral stair -> slot 3 -> 0x13C)
    pfd = p2.parse_room_object_stream(buf, 0x0FD)
    stair_fd = encode_type2_object(0x132, 24, 46)
    if stair_fd not in pfd["layers"][0]:
        pfd["layers"][0].append(stair_fd)
    fd_stream = {"action": "wing1_0x0FD_forward_stair", **al.alloc29.write_stream(0x0FD, pfd)}
    object_edits.append(fd_stream)
    forward_stair_edits.append({"from": "0x0FD", "to": "0x13C", "slot": 3, "oid": "0x132", "x": 24, "y": 46})
    sprite_edits.append(al.alloc09.write_room_sprites(0x0FD, 0x01, _sp_list([
        (0x6D, 13, 17, 0),   # Rat center corridor
        (0x6E, 19, 16, 0),   # Rope SE landing
        (0x6E, 17, 25, 0),   # Rope lower cavern
    ])))

    # 0x13C: Push-block puzzle + SK Source #1 Chest, stair1=0xFD -> 0x0FD <-> 0x13C
    header_edits.append(al.write_oosr_header(0x13C, _make_header(
        bg2=0x00, pal=24, blk=6, spr=1, stairs=(0xFD, 0, 0, 0),
    )))
    l0_13c = [
        encode_type2_object(0x138, 14, 4),
        encode_type2_object(0x134, 30, 18),
        p2.encode_type3_object(0xF99, 44, 14),
        p2.encode_type3_object(0xFAF, 12, 24),
        p2.encode_type3_object(0xFAF, 14, 24),
        p2.encode_type1_object(0x0A4, 10, 44, 2),
        p2.encode_type1_object(0x0DE, 22, 28, 0),
        p2.encode_type1_object(0x0DE, 38, 28, 0),
    ]
    object_edits.append(al.write_oosr_object_stream(0x13C, _make_stream(l0_13c, [("East", 6, 0x00)])))
    chest_edits.append(al.write_chest(0x13C, 0x24))  # Small Key
    sprite_edits.append(al.alloc09.write_room_sprites(0x13C, 0x01, _sp_list([
        (0x6D, 7, 16, 0),
        (0x6D, 22, 22, 0),
        (0x08, 18, 8, 0),
        (0x8A, 12, 20, 0),   # SpikeBlock hazard
        (0x8A, 22, 16, 0),
    ])))

    # 0x13D: Hub + SK Source #2 Chest + East SK#1 Door (0x1C) + coastal current
    header_edits.append(al.write_oosr_header(0x13D, _make_header(bg2=0x00, pal=24, blk=6, spr=1)))
    l0_13d = [
        encode_type2_object(0x120, 22, 12),
        encode_type2_object(0x120, 38, 12),
        p2.encode_type3_object(0xF99, 44, 14),     # SK Source #2 Chest
        p2.encode_type3_object(0xFAF, 12, 42),
        p2.encode_type3_object(0xFAF, 46, 24),
        p2.encode_type1_object(0x0CA, 16, 34, 2),  # Coastal tidal current
        p2.encode_type1_object(0x0A4, 10, 44, 2),
        p2.encode_type1_object(0x0DE, 26, 26, 0),
    ]
    object_edits.append(al.write_oosr_object_stream(0x13D, _make_stream(l0_13d, [("West", 0, 0x00), ("East", 6, 0x1C)])))
    chest_edits.append(al.write_chest(0x13D, 0x24))  # Small Key
    sprite_edits.append(al.alloc09.write_room_sprites(0x13D, 0x01, _sp_list([
        (0x08, 8, 24, 0),    # Octorok SW clear of conveyor & pit
        (0x08, 22, 8, 0),
        (0x05, 16, 14, 0),   # HelmetChuchu
        (0x05, 22, 22, 0),
        (0x8A, 10, 12, 0),   # SpikeBlock
        (0x8A, 20, 24, 0),
    ])))

    # 0x13E: Mini-Boss Climax + Reward Chest + One-Way Return Pit -> 0x0FD
    header_edits.append(al.write_oosr_header(0x13E, _make_header(bg2=0x00, pal=24, blk=6, spr=1, holewarp=0xFD)))
    l0_13e = [
        p2.encode_type3_object(0xF99, 44, 14),
        p2.encode_type1_object(0x0A4, 48, 46, 6),  # Return pit -> 0x0FD
        p2.encode_type1_object(0x0DE, 24, 24, 0),
        p2.encode_type1_object(0x0DE, 36, 36, 0),
    ]
    object_edits.append(al.write_oosr_object_stream(0x13E, _make_stream(l0_13e, [("West", 0, 0x1C)])))
    chest_edits.append(al.write_chest(0x13E, 0x36))  # Red Rupee reward
    sprite_edits.append(al.alloc09.write_room_sprites(0x13E, 0x01, _sp_list([
        (0x49, 16, 10, 0),   # Caromadillo warden duo
        (0x49, 20, 20, 0),
        (0x6E, 8, 22, 0),
        (0x6E, 24, 12, 0),
        (0x8A, 10, 14, 0),
        (0x8A, 14, 24, 0),
    ])))

    jabu = stage_jabu_rooms(al)
    header_edits.extend(jabu["headers"])
    object_edits.extend(jabu["objects"])
    sprite_edits.extend(jabu["sprites"])
    chest_edits.extend(jabu["chests"])

    # =========================================================================
    # WING 3 — Hall of Secrets Root Nexus (tier=mid, 0x012, 0x022, 0x135..0x13A)
    # 0x012 Sanctuary (Impa/Zelda 0x76) left 100% UNTOUCHED!
    # =========================================================================
    # 0x022: Antechamber (layout=3 left corridor NW+SW ONLY: tx=4..27, sx=2..13)
    p22 = p2.parse_room_object_stream(buf, 0x022)
    p22["layers"][0].extend([
        encode_type2_object(0x120, 8, 18),
        encode_type2_object(0x120, 20, 18),
        p2.encode_type3_object(0xF99, 14, 28),
    ])
    stair_22 = encode_type2_object(0x132, 14, 42)
    if stair_22 not in p22["layers"][0]:
        p22["layers"][0].append(stair_22)
    p22["doors"] = []  # Clear stray W8/N8 seams leaving wing bounds cleanly
    object_edits.append({"action": "wing3_0x022_cow", **al.alloc29.write_stream(0x022, p22)})
    forward_stair_edits.append({"from": "0x022", "to": "0x135", "slot": 2, "oid": "0x132", "x": 14, "y": 42})
    chest_edits.append(al.write_chest(0x022, 0x24))  # SK Source #1
    sprite_edits.append(al.alloc09.write_room_sprites(0x022, 0x01, _sp_list([
        (0xCC, 6, 12, 0),    # Booki NW corridor
        (0xCC, 10, 22, 0),   # Booki SW corridor
    ])))

    # 0x135: Root Hub (church tileset blk=3 pal=17 spr=5; stair1=0x22 + 0x138 (14,4))
    header_edits.append(al.write_oosr_header(0x135, _make_header(
        bg2=0x00, pal=17, blk=3, spr=5, stairs=(0x22, 0, 0, 0),
    )))
    l0_135 = [
        encode_type2_object(0x138, 14, 4),         # Stair up to 0x022
        encode_type2_object(0x13F, 28, 8),         # Church altar
        encode_type2_object(0x13E, 12, 42),        # Church pews
        encode_type2_object(0x13E, 38, 42),
        encode_type2_object(0x134, 32, 20),        # Push block
        p2.encode_type3_object(0xF83, 24, 24),     # Somaria root track
        p2.encode_type1_object(0x0DE, 20, 28, 0),
    ]
    object_edits.append(al.write_oosr_object_stream(0x135, _make_stream(l0_135, [("East", 6, 0x00)])))
    sprite_edits.append(al.alloc09.write_room_sprites(0x135, 0x01, _sp_list([
        (0xB1, 8, 20, 0),
        (0xB1, 22, 20, 0),
        (0xCC, 20, 10, 0),
        (0x8A, 12, 16, 0),
        (0x8A, 24, 16, 0),
    ])))

    # 0x136: Torch Puzzle + SK Source #2 Chest + East SK#1 Door (0x1C)
    header_edits.append(al.write_oosr_header(0x136, _make_header(bg2=0x00, pal=17, blk=3, spr=5)))
    l0_136 = [
        encode_type2_object(0x120, 22, 12),
        encode_type2_object(0x120, 40, 12),
        encode_type2_object(0x13E, 18, 44),
        p2.encode_type3_object(0xF99, 30, 14),     # SK Source #2 Chest
        p2.encode_type1_object(0x0A4, 10, 44, 2),
        p2.encode_type1_object(0x0DE, 26, 26, 0),
    ]
    object_edits.append(al.write_oosr_object_stream(0x136, _make_stream(l0_136, [("West", 0, 0x00), ("East", 6, 0x1C)])))
    chest_edits.append(al.write_chest(0x136, 0x24))
    sprite_edits.append(al.alloc09.write_room_sprites(0x136, 0x01, _sp_list([
        (0xCC, 8, 20, 0),
        (0xCC, 22, 10, 0),
        (0xB1, 22, 22, 0),
        (0x9B, 14, 14, 0),   # Wizzrobe
        (0x7E, 10, 10, 0),
        (0x7E, 20, 18, 0),
    ])))

    # 0x137: Root Arena (beyond SK#1; tag1=0x0A Clear Full Tile -> East 0x18 Shutter)
    header_edits.append(al.write_oosr_header(0x137, _make_header(bg2=0x00, pal=17, blk=3, spr=5, tag1=0x0A)))
    l0_137 = [
        p2.encode_type1_object(0x0E2, 20, 20, 3),
        encode_type2_object(0x13E, 18, 44),
        p2.encode_type3_object(0xF83, 28, 24),
        p2.encode_type1_object(0x0DE, 24, 26, 0),
        p2.encode_type1_object(0x0DE, 38, 26, 0),
    ]
    object_edits.append(al.write_oosr_object_stream(0x137, _make_stream(l0_137, [("West", 0, 0x1C), ("East", 6, 0x18)])))
    sprite_edits.append(al.alloc09.write_room_sprites(0x137, 0x01, _sp_list([
        (0xB1, 8, 10, 0),
        (0xB1, 22, 22, 0),
        (0xCD, 22, 10, 0),
        (0xCD, 8, 22, 0),
        (0x7E, 12, 16, 0),
        (0x7E, 20, 16, 0),
    ])))

    # 0x138: Relic Vault (SK Source #3 Chest + Lore Chest + tag1=0x17 W0 return plate)
    header_edits.append(al.write_oosr_header(0x138, _make_header(bg2=0x00, pal=17, blk=3, spr=5, tag1=0x17)))
    l0_138 = [
        p2.encode_type3_object(0xFD0, 8, 16),      # Reopen W0 shutter from East
        p2.encode_type3_object(0xF99, 30, 12),     # Lore Vault Chest (0x36)
        p2.encode_type3_object(0xF99, 44, 14),     # SK Source #3 Chest (0x24)
        p2.encode_type3_object(0xFAF, 46, 24),
        p2.encode_type1_object(0x0DE, 20, 30, 0),
    ]
    object_edits.append(al.write_oosr_object_stream(0x138, _make_stream(l0_138, [("West", 0, 0x18), ("East", 6, 0x00)])))
    chest_edits.append(al.write_chest(0x138, 0x36))
    chest_edits.append(al.write_chest(0x138, 0x24))
    sprite_edits.append(al.alloc09.write_room_sprites(0x138, 0x01, _sp_list([
        (0xCC, 22, 20, 0),
        (0xCC, 10, 22, 0),
        (0x8A, 18, 14, 0),
    ])))

    # 0x139: Minish/Torch Gauntlet + East SK#2 Door (0x1C)
    header_edits.append(al.write_oosr_header(0x139, _make_header(bg2=0x00, pal=17, blk=3, spr=5)))
    l0_139 = [
        encode_type2_object(0x120, 20, 12),
        encode_type2_object(0x120, 42, 12),
        encode_type2_object(0x13E, 18, 44),
        p2.encode_type3_object(0xF83, 28, 22),
        p2.encode_type1_object(0x0A4, 10, 44, 2),
        p2.encode_type1_object(0x0DE, 26, 28, 0),
    ]
    object_edits.append(al.write_oosr_object_stream(0x139, _make_stream(l0_139, [("West", 0, 0x00), ("East", 6, 0x1C)])))
    sprite_edits.append(al.alloc09.write_room_sprites(0x139, 0x01, _sp_list([
        (0xCD, 8, 10, 0),
        (0xCD, 22, 10, 0),
        (0xCD, 15, 22, 0),
        (0xB1, 8, 22, 0),
        (0xB1, 22, 22, 0),
        (0x7E, 12, 14, 0),
        (0x7E, 20, 14, 0),
        (0x7E, 18, 20, 0),
    ])))

    # 0x13A: Root Sentinel Climax + Reward Chest + One-Way Return Pit -> 0x012 Sanctuary
    header_edits.append(al.write_oosr_header(0x13A, _make_header(bg2=0x00, pal=17, blk=3, spr=5, holewarp=0x12)))
    l0_13a = [
        encode_type2_object(0x13F, 28, 10),
        p2.encode_type3_object(0xF99, 44, 14),
        p2.encode_type1_object(0x0A4, 48, 46, 6),  # Return pit -> 0x012
        p2.encode_type1_object(0x0DE, 24, 24, 0),
    ]
    object_edits.append(al.write_oosr_object_stream(0x13A, _make_stream(l0_13a, [("West", 0, 0x1C)])))
    chest_edits.append(al.write_chest(0x13A, 0x36))
    sprite_edits.append(al.alloc09.write_room_sprites(0x13A, 0x01, _sp_list([
        (0xCD, 16, 12, 0),
        (0xCD, 22, 20, 0),
        (0x9B, 10, 12, 0),
        (0xB1, 8, 20, 0),
        (0x7E, 12, 20, 0),
        (0x7E, 20, 12, 0),
    ])))

    # =========================================================================
    # WING 4 — Abyss Volcanic Cave System (tier=late, 0x004, 0x013..0x015, 0x023..0x024)
    # Held by default pending room ruling; pass include_volcanic=True / --include-volcanic to stage.
    # Enforce TRUE SNES hex grid & clear stale Turtle Rock stairs/holewarps/bypasses.
    # =========================================================================
    if include_volcanic:
        # 0x004: Rim Entrance (keep Chest #0 0x24 SK#1 & 0x1E PegSwitch; ONLY S6 0x00 <-> 0x014 N0)
        h04 = bytearray(_read_room_header(buf, 0x004))
        h04[5], h04[6] = 0x00, 0x00
        h04[9], h04[10], h04[11], h04[12], h04[13] = 0, 0, 0, 0, 0
        _write_room_header_in_place(buf, 0x004, bytes(h04))
        header_edits.append({"room": "0x004", "mode": "in_place", "hw": 0, "st": [0, 0, 0, 0]})

        p04 = p2.parse_room_object_stream(buf, 0x004)
        p04["doors"] = [
            door_pair("North", 6, 0x00),   # INNER NW <-> SW
            door_pair("West", 8, 0x00),    # INNER SW <-> SE
            door_pair("North", 8, 0x00),   # INNER NE <-> SE
            door_pair("South", 6, 0x00),   # OUTER S6 -> 0x014
        ]
        object_edits.append({"action": "wing4_0x004_cow", **al.alloc29.write_stream(0x004, p04)})
        sprite_edits.append(al.alloc09.write_room_sprites(0x004, 0x01, _sp_list([
            (0x1E, 9, 4, 0),     # PegSwitch preserved
            (0x05, 8, 8, 0),     # HelmetChuchu NW clear of NE spikes
            (0x05, 24, 23, 0),   # HelmetChuchu SE
            (0x47, 7, 21, 0),    # TorchFreezeSlug SW
            (0x7E, 10, 21, 0),   # FireBlade SW
            (0x7E, 21, 23, 0),   # FireBlade SE
        ])))

        # 0x014: Caldera Hub (N0 <-> 0x004 S6, W0 <-> 0x013 E6, E6 SK#1 <-> 0x015 W0; SEAL S8 bypass!)
        h14 = bytearray(_read_room_header(buf, 0x014))
        h14[5], h14[6] = 0x00, 0x00
        h14[9], h14[10], h14[11], h14[12], h14[13] = 0, 0, 0, 0, 0
        _write_room_header_in_place(buf, 0x014, bytes(h14))
        header_edits.append({"room": "0x014", "mode": "in_place", "hw": 0, "st": [0, 0, 0, 0]})

        p14 = p2.parse_room_object_stream(buf, 0x014)
        add_pot_sk(p14["layers"][0], 0x014, 48, 22)  # SK Source #2 Paired Pot
        p14["layers"][0].extend([
            p2.encode_type3_object(0xF83, 24, 20),     # Lava bridge track
            p2.encode_type1_object(0x0DE, 26, 26, 0),
        ])
        p14["doors"] = [
            door_pair("West", 6, 0x00),    # INNER NW <-> NE
            door_pair("North", 8, 0x00),   # INNER NE <-> SE
            door_pair("West", 8, 0x00),    # INNER SW <-> SE
            door_pair("North", 0, 0x00),
            door_pair("West", 0, 0x00),
            door_pair("East", 6, 0x1C),
        ]
        object_edits.append({"action": "wing4_0x014_cow", **al.alloc29.write_stream(0x014, p14)})
        sprite_edits.append(al.alloc09.write_room_sprites(0x014, 0x01, _sp_list([
            (0x47, 8, 6, 0),
            (0x47, 24, 24, 0),
            (0x9B, 25, 7, 0),
            (0x9B, 5, 22, 0),
            (0x05, 22, 23, 0),
            (0x7E, 11, 6, 0),
            (0x7E, 21, 7, 0),
            (0x5C, 5, 26, 0),
        ])))

        # 0x015: Magma Vault / Arena beyond SK#1 (ONLY W0 0x1C <-> 0x014 E6; add SK Source #3 Chest)
        h15 = bytearray(_read_room_header(buf, 0x015))
        h15[5], h15[6] = 0x00, 0x00
        h15[9], h15[10], h15[11], h15[12], h15[13] = 0, 0, 0, 0, 0
        _write_room_header_in_place(buf, 0x015, bytes(h15))
        header_edits.append({"room": "0x015", "mode": "in_place", "hw": 0, "st": [0, 0, 0, 0]})

        p15 = p2.parse_room_object_stream(buf, 0x015)
        p15["layers"][0].extend([
            p2.encode_type3_object(0xF99, 46, 18),
            p2.encode_type3_object(0xF83, 24, 20),
            p2.encode_type1_object(0x0DE, 26, 26, 0),
        ])
        p15["doors"] = [
            door_pair("West", 6, 0x00),    # INNER NW <-> NE
            door_pair("North", 6, 0x00),   # INNER NW <-> SW
            door_pair("North", 8, 0x00),   # INNER NE <-> SE
            door_pair("West", 0, 0x1C),
        ]
        object_edits.append({"action": "wing4_0x015_cow", **al.alloc29.write_stream(0x015, p15)})
        chest_edits.append(al.write_chest(0x015, 0x24))  # SK Source #3
        sprite_edits.append(al.alloc09.write_room_sprites(0x015, 0x01, _sp_list([
            (0x1D, 6, 6, 0),
            (0x1D, 24, 22, 0),
            (0x47, 24, 6, 0),
            (0x47, 6, 22, 0),
            (0x91, 10, 6, 0),
            (0x7E, 21, 6, 0),
            (0x7E, 10, 22, 0),
            (0x5C, 24, 24, 0),
        ])))

        # 0x013: Lava Rail Track (E6 0x00 <-> 0x014 W0, S8 0x1C SK#2 <-> 0x023 N2; strip stale 0x138!)
        h13 = bytearray(_read_room_header(buf, 0x013))
        h13[5], h13[6] = 0x00, 0x00
        h13[9], h13[10], h13[11], h13[12], h13[13] = 0, 0, 0, 0, 0
        _write_room_header_in_place(buf, 0x013, bytes(h13))
        header_edits.append({"room": "0x013", "mode": "in_place", "hw": 0, "st": [0, 0, 0, 0]})

        p13 = p2.parse_room_object_stream(buf, 0x013)
        p13["layers"][0] = [
            rec for rec in p13["layers"][0]
            if p2.decode_object_triple(rec)[0] != 0x138
        ]
        p13["layers"][0].extend([
            p2.encode_type3_object(0xF83, 24, 20),
            p2.encode_type1_object(0x0A4, 12, 44, 6),
            p2.encode_type1_object(0x0DE, 26, 26, 0),
        ])
        p13["doors"] = [
            door_pair("West", 6, 0x00),    # INNER NW <-> NE
            door_pair("North", 6, 0x00),   # INNER NW <-> SW
            door_pair("North", 8, 0x00),   # INNER NE <-> SE
            door_pair("West", 8, 0x00),    # INNER SW <-> SE
            door_pair("East", 6, 0x00),
            door_pair("South", 8, 0x1C),
        ]
        object_edits.append({"action": "wing4_0x013_cow", **al.alloc29.write_stream(0x013, p13)})
        sprite_edits.append(al.alloc09.write_room_sprites(0x013, 0x01, _sp_list([
            (0x64, 7, 6, 0),     # Leever/SandCrab2
            (0x64, 25, 22, 0),
            (0x47, 24, 6, 0),
            (0x47, 4, 24, 0),    # TorchFreezeSlug SW clear of 0x0A4 pit
            (0x1D, 10, 6, 0),
            (0x7E, 21, 6, 0),
            (0x7E, 21, 22, 0),
            (0x5C, 4, 21, 0),
        ])))

        # 0x023: Twin-Torch Crossing (N2 0x1C <-> 0x013 S8, E6 0x18 <-> 0x024 W0; tag1=0x33 + twin 0x120)
        h23 = bytearray(_read_room_header(buf, 0x023))
        h23[5], h23[6] = 0x33, 0x00
        h23[9], h23[10], h23[11], h23[12], h23[13] = 0, 0, 0, 0, 0
        _write_room_header_in_place(buf, 0x023, bytes(h23))
        header_edits.append({"room": "0x023", "mode": "in_place", "hw": 0, "st": [0, 0, 0, 0]})

        p23 = p2.parse_room_object_stream(buf, 0x023)
        p23["layers"][0].extend([
            encode_type2_object(0x120, 42, 10),
            encode_type2_object(0x120, 52, 10),
            p2.encode_type1_object(0x0DE, 46, 18, 0),
        ])
        p23["doors"] = [
            door_pair("North", 8, 0x00),   # INNER NE <-> SE
            door_pair("North", 2, 0x1C),
            door_pair("East", 6, 0x18),
        ]
        object_edits.append({"action": "wing4_0x023_cow", **al.alloc29.write_stream(0x023, p23)})
        sprite_edits.append(al.alloc09.write_room_sprites(0x023, 0x01, _sp_list([
            (0x9B, 20, 8, 0),
            (0x47, 24, 6, 0),
            (0x7E, 23, 7, 0),
            (0x5C, 23, 5, 0),
            (0x1D, 24, 21, 0),
            (0x47, 24, 26, 0),
            (0x7E, 26, 22, 0),
        ])))

        # 0x024: Volcanic Climax (W0 0x18 + S8 0x0E Cave Exit, tag1=0x17 + 0xFD0 return, pit hw=0x04 -> 0x004)
        h24 = bytearray(_read_room_header(buf, 0x024))
        h24[5], h24[6] = 0x17, 0x00
        h24[9], h24[10], h24[11], h24[12], h24[13] = 0x04, 0, 0, 0, 0
        _write_room_header_in_place(buf, 0x024, bytes(h24))
        header_edits.append({"room": "0x024", "mode": "in_place", "hw": 4, "st": [0, 0, 0, 0]})

        p24 = p2.parse_room_object_stream(buf, 0x024)
        p24["layers"][0] = [
            rec for rec in p24["layers"][0]
            if p2.decode_object_triple(rec)[0] != 0x139
        ]
        p24["layers"][0].extend([
            p2.encode_type3_object(0xFD0, 8, 16),      # Reopen W0 shutter from Climax
            p2.encode_type1_object(0x0A4, 10, 44, 2),  # Return pit SW -> 0x004 (clear of SE exit)
            p2.encode_type1_object(0x0DE, 18, 20, 0),
        ])
        p24["doors"] = [
            door_pair("North", 6, 0x00),   # INNER NW <-> SW
            door_pair("North", 8, 0x00),   # INNER NE <-> SE
            door_pair("West", 8, 0x00),    # INNER SW <-> SE
            door_pair("West", 0, 0x18),
            door_pair("South", 8, 0x0E),
        ]
        object_edits.append({"action": "wing4_0x024_cow", **al.alloc29.write_stream(0x024, p24)})
        sprite_edits.append(al.alloc09.write_room_sprites(0x024, 0x01, _sp_list([
            (0x91, 6, 6, 0),     # StalfosKnight volcanic wardens
            (0x91, 25, 22, 0),
            (0x1D, 10, 6, 0),
            (0x47, 22, 21, 0),
            (0x47, 9, 24, 0),
            (0x7E, 5, 9, 0),
            (0x7E, 24, 26, 0),
            (0x5C, 11, 24, 0),
        ])))

    # Wire OOSD dungeon IDs onto existing entrances (guarded on live target rooms so synthetic fixtures skip)
    if struct.unpack_from("<H", buf, ENT_ROOM_PC + 0x1A * 2)[0] == 0x00FD and buf[ENT_DUNGEON_PC + 0x1A] == 0xFF:
        buf[ENT_DUNGEON_PC + 0x1A] = 0x1E
        entrance_dungeon_edits.append({"entrance": "0x1A", "room": "0x00FD", "dungeon_old": "0xFF", "dungeon_new": "0x1E"})
    if struct.unpack_from("<H", buf, ENT_ROOM_PC + 0x02 * 2)[0] == 0x0012 and buf[ENT_DUNGEON_PC + 0x02] == 0x10:
        buf[ENT_DUNGEON_PC + 0x02] = 0x22
        entrance_dungeon_edits.append({"entrance": "0x02", "room": "0x0012", "dungeon_old": "0x10", "dungeon_new": "0x22"})

    chest_table_summary = al.finalize_chests()

    # =========================================================================
    # Post-Staging Preservation Assertions
    # =========================================================================
    snap_after = _snapshot_preserved_state(buf)
    assert snap_after["r128"] == snap_before["r128"], "CRITICAL: $0128 Wayward NE House mutated!"
    assert snap_after["r012"] == snap_before["r012"], "CRITICAL: 0x012 HoS Sanctuary mutated!"
    assert snap_after["loomi"] == snap_before["loomi"], "CRITICAL: $0129..$012D Loomi Homes mutated!"
    assert snap_after["pot_pad_words"] == snap_before["pot_pad_words"], "OOSR pot pad words mutated!"
    assert snap_after["b09_empty_sentinel"] == snap_before["b09_empty_sentinel"], "OOSR empty sprite sentinel mutated!"
    assert snap_after["b09_tail"] == snap_before["b09_tail"], "Bank $09 tail guard mutated!"
    assert snap_after["key_drops"] == snap_before["key_drops"], (
        f"Global key_drops drifted! before={len(snap_before['key_drops'])}, after={len(snap_after['key_drops'])}"
    )

    result_bytes = bytes(buf)
    report = {
        "input_sha256": hashlib.sha256(raw).hexdigest(),
        "output_sha256": hashlib.sha256(result_bytes).hexdigest(),
        "volcanic_staged": include_volcanic,
        "preserved": {
            "0x128_identical": True,
            "0x129_to_0x12D_identical": True,
            "0x012_identical": True,
            "key_drop_count_preserved": len(snap_after["key_drops"]),
        },
        "allocators": {
            "bank22_end_pc": f"0x{al.hdr_cursor:06X}",
            "bankA7_end_pc": f"0x{al.a7_cursor:06X}",
            "bank29_end_pc": f"0x{al.alloc29.cursor:06X}",
            "bank5C_end_pc": f"0x{al.pot_cursor:06X}",
            "bank09_free_bytes": sum(e - s for s, e in al.alloc09._free_gaps()),
            "chest_slots_used": [c["slot"] for c in chest_edits],
            "chest_table": chest_table_summary,
        },
        "pending_asm_hooks": [
            {
                "edge": "0x0FD -> 0x13C",
                "reason": "Staged forward spiral stair slot 3 (`0x132` at 24,46); handled by OOSS v1 (`OOSR_StairOverrides` in `Dungeons/expanded_rooms.asm`) once assembled.",
            },
            {
                "edge": "0x022 -> 0x135",
                "reason": "Staged forward spiral stair slot 2 (`0x132` at 14,42); handled by OOSS v1 (`OOSR_StairOverrides` in `Dungeons/expanded_rooms.asm`) once assembled.",
            },
        ],
        "forward_stair_edits": forward_stair_edits,
        "entrance_dungeon_edits": entrance_dungeon_edits,
        "counts": {
            "header_edits": len(header_edits),
            "object_edits": len(object_edits),
            "pot_edits": len(pot_edits),
            "chest_edits": len(chest_edits),
            "sprite_edits": len(sprite_edits),
        },
        "header_edits": header_edits,
        "object_edits": object_edits,
        "pot_edits": pot_edits,
        "chest_edits": chest_edits,
    }
    return result_bytes, report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage Phase 3 Upcoming Dungeons onto a copy of Phase-2 OOSR ROM.")
    parser.add_argument("--rom", type=Path, required=True, help="Input Phase-2 OOSR-staged .sfc ROM")
    parser.add_argument("--output", type=Path, default=None, help="Output path (required with --apply)")
    parser.add_argument("--apply", action="store_true", help="Write staged ROM to --output (default: dry-run)")
    parser.add_argument("--include-volcanic", action="store_true", help="Also stage Wing 4 Abyss Volcanic (held by default)")
    parser.add_argument("--out-json", type=Path, default=None, help="Optional JSON receipt output")
    args = parser.parse_args(argv)

    if not args.rom.exists():
        print(f"ERROR: Input ROM not found: {args.rom}", file=sys.stderr)
        return 2
    if args.apply and args.output == args.rom:
        p2._assert_safe_output_path(args.rom)

    raw = args.rom.read_bytes()
    out_bytes, report = apply_blueprints_bytes(raw, include_volcanic=args.include_volcanic)
    report["mode"] = "apply" if args.apply else "dry-run"

    if args.apply:
        if args.output is None:
            print("ERROR: --output is required when --apply is set", file=sys.stderr)
            return 2
        p2._assert_safe_output_path(args.output)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(out_bytes)
        report["output_path"] = str(args.output)

    if args.out_json:
        p2._assert_safe_output_path(args.out_json)
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({
        "mode": report["mode"],
        "input_sha256": report["input_sha256"][:16],
        "output_sha256": report["output_sha256"][:16],
        **report["counts"],
        **report["allocators"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
