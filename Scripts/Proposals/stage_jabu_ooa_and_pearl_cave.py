#!/usr/bin/env python3
"""Stage OOSR v2 (336 rooms $000..$14F), OOA-inspired 2x5 Jabu-Jabu, and 0x117 Pearl Grotto.

Dry-run by default. Pass `--apply --output <out.sfc>` to write an isolated ROM.
Strictly refuses writes inside `.yazeproj`, `Roms/`, `DevBuilds/`, or the main checkout.

Changes staged cleanly on top of live `.yazeproj/rom` (`OOSR` v1):
  1. Upgrades `OOSR` metadata header at `$0F:FE80` to v2 (`version=2`,
     `room_count=0x0150`, `ext_base=0x0140`, `ext_hdr=$22FE00`, `ext_spr=$09EC00`,
     `ext_msg=$0FFEF0`), initializing `$09:EC00..$09:EC1F` and `$0F:FEF0..$0F:FF0F`
     without disturbing `OOSG` (`$0F:FED0..$0F:FEEF`) or existing v1 rooms (`0x128..0x12F`,
     `0x135..0x13F`).
  2. Retires Spike Cave `0x117` (`Ent $41`) -> Submerged Sacred Pearl Grotto:
     - Updates header `spr=0x32`, keeps `blk=0x14`/`pal=1` cave atmosphere matching `Ent $41`.
     - Replaces spike floor stream with a clean SE-quadrant grotto keeping `S8 0x0E` Cave Exit.
     - Places `Sprite $B8 sub 6` (Sacred Pearl) at `(24, 22)` (`spr=0x32` sheet-clean).
     - Removes `Sprite $B8 sub 6` from shared cave `0x11E` while preserving all other sprites.
  3. Builds 10-room `2x5` Inside Lord Jabu-Jabu (`0x130..0x134` 1F + `0x140..0x144` B1):
     - Vertical grid alignment: `0x130..0x133 S8 0x00 <-> 0x140..0x143 N2 0x00`.
     - `0x131`: 3-pad Water Valve Hub (Drain / B1 Flooded / 1F+B1 Flooded; `X=[14..19]/[29..34]/[44..49]`, `Y=[12..17]`).
     - `0x132`: Switch Hook Vault with dry center island (`x=26..37, y=28..37`), **Chest `0x50` (Switch Hook)**, `$8E` Swap Diamond.
     - `0x133`: Pre-Boss Flooded Arena (`tag1=0x0A`, `$8E` Swap Diamonds + `$AB` Cheep-Cheeps).
     - `0x134`: Mini-Boss Climax (`$BE sub $02` GBC Kholdstare, **Chest `0x18` Cane of Byrna** in-place).
     - `0x140`: B1 West Sump (**Chest `0x24` SK #1**, basin `$8E` Swap Diamond).
     - `0x141`: B1 Current Channel (westward current basin + `$AE` Sea Urchins).
     - `0x142`: B1 Switch-Hook Basin (walled east alcove enclosing `$8E` + **Chest `0x24` SK #2**, `E6 0x1C` SK Door #2).
     - `0x143`: B1 Sunken Conduit (`W0 0x1C` SK Door #2 <-> `0x142 E6`, `$8E` Swap Diamonds).
     - `0x144`: B1 Pearl Sanctuary (**Chest `0x34` Red Rupee**).
  4. Initializes minimal valid empty shells & headers for unused v2 rooms `0x145..0x14F`.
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
import stage_expanded_rooms_and_ent85 as s1  # noqa: E402
import stage_upcoming_dungeons_20261123 as p3  # noqa: E402

MAIN_CHECKOUT_ROOT = Path("/Users/scawful/src/hobby/oracle-of-secrets").resolve()

OOSR_META_PC = 0x07FE80
OOSR_VERSION_V2 = 0x0002
OOSR_ROOM_COUNT_V2 = 0x0150  # 336 rooms ($000..$14F)
OOSR_ENT_COUNT = 0x00FF
OOSR2_EXT_BASE = 0x0140
OOSR2_EXT_COUNT = 16

EXT_HEADER_PTRS_SNES = 0x0022FE00
EXT_OBJ_PTRS_SNES = 0x0022FE20
EXT_DOOR_PTRS_SNES = 0x0022FE50
EXT_SPR_PTRS_SNES = 0x0009EC00
EXT_MSG_TBL_SNES = 0x000FFEF0

EXT_HEADER_PTRS_PC = p2.snes_to_pc(EXT_HEADER_PTRS_SNES)  # 0x117E00
EXT_OBJ_PTRS_PC = p2.snes_to_pc(EXT_OBJ_PTRS_SNES)        # 0x117E20
EXT_DOOR_PTRS_PC = p2.snes_to_pc(EXT_DOOR_PTRS_SNES)      # 0x117E50
EXT_SPR_PTRS_PC = p2.snes_to_pc(EXT_SPR_PTRS_SNES)        # 0x04EC00
EXT_SPR_GUARD_END_PC = EXT_SPR_PTRS_PC + OOSR2_EXT_COUNT * 2  # 0x04EC20
EXT_MSG_TBL_PC = p2.snes_to_pc(EXT_MSG_TBL_SNES)          # 0x07FEF0

OOSG_META_PC = 0x07FED0
BANK22_HEADER_LIMIT_PC = EXT_HEADER_PTRS_PC               # 0x117E00
BANKA7_STREAM_LIMIT_PC = 0x13FFEF

EMPTY_SHELL_STREAM = b"\x00\x1C\xFF\xFF\xFF\xFF\xFF\xFF"


class Oosr2Bank09Allocator(p2.Bank09SpriteAllocator):
    """Bank $09 allocator that tracks $0140..$014F pointers and guards $09:EC00..$09:EC1F."""

    def __init__(self, buf: bytearray) -> None:
        self._v2_ready = (
            buf[OOSR_META_PC : OOSR_META_PC + 4] == b"OOSR"
            and struct.unpack_from("<H", buf, OOSR_META_PC + 4)[0] >= OOSR_VERSION_V2
        )
        super().__init__(buf)
        if self._v2_ready:
            for i in range(OOSR2_EXT_COUNT):
                p = struct.unpack_from("<H", buf, EXT_SPR_PTRS_PC + i * 2)[0]
                if p >= 0x8000:
                    self.ptr_to_rooms[p].append(OOSR2_EXT_BASE + i)
            self._rebuild_occupied()

    def _rebuild_occupied(self) -> None:
        super()._rebuild_occupied()
        occ = list(self.occupied_spans)
        occ.append((EXT_SPR_PTRS_PC, EXT_SPR_GUARD_END_PC))
        self.occupied_spans = sorted(occ)

    def _get_room_ptr(self, rid: int) -> int:
        if rid < 296:
            return struct.unpack_from("<H", self.buf, p2.SPRITE_PTR_TABLE_PC + rid * 2)[0]
        if rid < OOSR2_EXT_BASE:
            return struct.unpack_from("<H", self.buf, p2.OOSR_SPRITE_PTRS_PC + (rid - 0x128) * 2)[0]
        return struct.unpack_from("<H", self.buf, EXT_SPR_PTRS_PC + (rid - OOSR2_EXT_BASE) * 2)[0]

    def _set_room_ptr(self, rid: int, new_ptr16: int) -> None:
        if rid < OOSR2_EXT_BASE:
            super()._set_room_ptr(rid, new_ptr16)
        else:
            idx = rid - OOSR2_EXT_BASE
            struct.pack_into("<H", self.buf, EXT_SPR_PTRS_PC + idx * 2, new_ptr16)

    def write_room_sprites(self, rid: int, sort_byte: int, entries: list[p2.SpriteEntry]) -> dict[str, Any]:
        payload = p2.encode_sprite_list(sort_byte, entries)
        old_ptr = self._get_room_ptr(rid)
        old_pc = 0x048000 + (old_ptr - 0x8000)
        _, _, old_end = p2.parse_sprite_list(self.buf, old_ptr)
        old_size = old_end - old_pc
        sharers = [r for r in self.ptr_to_rooms[old_ptr] if r != rid]

        guarded = (
            (old_pc < p2.OOSR_SPRITE_GUARD_END_PC and old_end > p2.OOSR_SPRITE_GUARD_START_PC)
            or (old_pc < EXT_SPR_GUARD_END_PC and old_end > EXT_SPR_PTRS_PC)
        )
        if not sharers and len(payload) <= old_size and not guarded:
            self.buf[old_pc : old_pc + len(payload)] = payload
            if len(payload) < old_size:
                self.buf[old_pc + len(payload) : old_end] = b"\x00" * (old_size - len(payload))
            self._rebuild_occupied()
            return {"room": f"0x{rid:03X}", "mode": "in_place", "ptr": f"${old_ptr:04X}", "bytes": len(payload)}

        if rid in self.ptr_to_rooms[old_ptr]:
            self.ptr_to_rooms[old_ptr].remove(rid)
        if not sharers and not guarded:
            self.buf[old_pc:old_end] = b"\x00" * old_size
        self._rebuild_occupied()

        for gs, ge in self._free_gaps():
            if ge - gs >= len(payload):
                new_pc = gs
                new_ptr = 0x8000 + (new_pc - 0x048000)
                self.buf[new_pc : new_pc + len(payload)] = payload
                self._set_room_ptr(rid, new_ptr)
                self.ptr_to_rooms[new_ptr].append(rid)
                self._rebuild_occupied()
                return {"room": f"0x{rid:03X}", "mode": "alloc", "ptr": f"${new_ptr:04X}", "bytes": len(payload)}

        raise RuntimeError(
            f"Bank $09 out of space allocating {len(payload)} B for room 0x{rid:03X}; "
            f"largest gap={max((e - s for s, e in self._free_gaps()), default=0)}"
        )


def _read_room_header_pc(buf: bytearray, rid: int) -> int:
    if rid < OOSR2_EXT_BASE:
        ptr16 = struct.unpack_from("<H", buf, p2.HEADER_PTR_TABLE_PC + rid * 2)[0]
    else:
        ptr16 = struct.unpack_from("<H", buf, EXT_HEADER_PTRS_PC + (rid - OOSR2_EXT_BASE) * 2)[0]
    assert ptr16 >= 0x8000, f"Room 0x{rid:03X} has invalid header ptr 0x{ptr16:04X}"
    return p2.HEADER_PTR_TABLE_PC + (ptr16 - 0x8000)


class Oosr2Allocators:
    """Bounds-checked OOSR v2 ROM allocators resuming past existing staged data."""

    def __init__(self, buf: bytearray) -> None:
        self.buf = buf
        self.alloc09 = Oosr2Bank09Allocator(buf)

        # Resume Bank $22 header cursor after existing staged headers in [0x113680 .. 0x117E00)
        max_hdr_end = p3.HEADER_ALLOC_START_PC
        for r in range(OOSR_ROOM_COUNT_V2):
            if r < OOSR2_EXT_BASE:
                ptr16 = struct.unpack_from("<H", buf, p2.HEADER_PTR_TABLE_PC + r * 2)[0]
            else:
                ptr16 = struct.unpack_from("<H", buf, EXT_HEADER_PTRS_PC + (r - OOSR2_EXT_BASE) * 2)[0]
            if ptr16 >= 0x8000:
                pc = p2.HEADER_PTR_TABLE_PC + (ptr16 - 0x8000)
                if p3.HEADER_ALLOC_START_PC <= pc < BANK22_HEADER_LIMIT_PC:
                    max_hdr_end = max(max_hdr_end, pc + 14)
        self.hdr_cursor = max_hdr_end

        # Resume Bank $A7 cursor past all existing streams in [0x138000 .. 0x13FFEF)
        max_a7_end = p3.A7_OBJ_ALLOC_START_PC
        for r in range(OOSR_ROOM_COUNT_V2):
            if r < OOSR2_EXT_BASE:
                off = p2.OBJ_PTR_TABLE_PC + r * 3
            else:
                off = EXT_OBJ_PTRS_PC + (r - OOSR2_EXT_BASE) * 3
            snes = buf[off] | (buf[off + 1] << 8) | (buf[off + 2] << 16)
            if snes in (0, 0xFFFFFF):
                continue
            try:
                pc = p2.snes_to_pc(snes)
            except ValueError:
                continue
            if 0x138000 <= pc < BANKA7_STREAM_LIMIT_PC:
                max_a7_end = max(max_a7_end, self._stream_end_pc(pc))
        self.a7_cursor = max_a7_end

        # Resume Bank $29 COW cursor past existing staged streams
        max_b29_end = p2.BANK29_ALLOC_START_PC
        for r in range(296):
            off = p2.OBJ_PTR_TABLE_PC + r * 3
            snes = buf[off] | (buf[off + 1] << 8) | (buf[off + 2] << 16)
            try:
                pc = p2.snes_to_pc(snes)
            except ValueError:
                continue
            if p2.BANK29_ALLOC_START_PC <= pc < p2.BANK29_ALLOC_END_PC:
                parsed = p2.parse_room_object_stream(buf, r)
                max_b29_end = max(max_b29_end, parsed["end_pc"])
        self.alloc29 = p2.Bank29ObjectAllocator(buf)
        self.alloc29.cursor = max_b29_end

        # Chest table tracking (honors $01:EBF6 length + OOSX mirror)
        cur_len = struct.unpack_from("<H", buf, p3.CHEST_LEN_PC)[0]
        assert 0 < cur_len <= p3.CHEST_TABLE_RECORDS * 3 and cur_len % 3 == 0, (
            f"Unexpected $01:EBF6 chest length: {cur_len}"
        )
        self.active_chests = cur_len // 3
        self.oosx = buf[p3.OOSX_META_PC : p3.OOSX_META_PC + 4] == b"OOSX"

    def _stream_end_pc(self, pc: int) -> int:
        pos = pc + 2
        layer = 0
        while layer < 3 and pos + 1 < BANKA7_STREAM_LIMIT_PC:
            if self.buf[pos] == 0xFF and self.buf[pos + 1] == 0xFF:
                pos += 2
                layer += 1
                continue
            if layer == 2 and self.buf[pos] == 0xF0 and self.buf[pos + 1] == 0xFF:
                pos += 2
                while pos + 1 < BANKA7_STREAM_LIMIT_PC:
                    if self.buf[pos] == 0xFF and self.buf[pos + 1] == 0xFF:
                        pos += 2
                        layer += 1
                        break
                    pos += 2
                continue
            pos += 3
        return pos

    def write_header(self, rid: int, hdr: bytes) -> dict[str, Any]:
        assert len(hdr) == 14
        if rid < 296:
            pc = _read_room_header_pc(self.buf, rid)
            self.buf[pc : pc + 14] = hdr
            ptr16 = 0x8000 + (pc - p2.HEADER_PTR_TABLE_PC)
            return {"room": f"0x{rid:03X}", "mode": "in_place", "ptr": f"${ptr16:04X}", "pc": f"0x{pc:06X}"}

        if self.hdr_cursor + 14 > BANK22_HEADER_LIMIT_PC:
            raise RuntimeError(f"Bank $22 header overflow before $22:FE00 at room 0x{rid:03X}")
        pc = self.hdr_cursor
        self.buf[pc : pc + 14] = hdr
        self.hdr_cursor += 14
        ptr16 = 0x8000 + (pc - p2.HEADER_PTR_TABLE_PC)
        if rid < OOSR2_EXT_BASE:
            struct.pack_into("<H", self.buf, p2.HEADER_PTR_TABLE_PC + rid * 2, ptr16)
        else:
            struct.pack_into("<H", self.buf, EXT_HEADER_PTRS_PC + (rid - OOSR2_EXT_BASE) * 2, ptr16)
        return {"room": f"0x{rid:03X}", "mode": "alloc", "ptr": f"${ptr16:04X}", "pc": f"0x{pc:06X}"}

    def alloc_a7_blob(self, label: str, blob: bytes) -> int:
        if self.a7_cursor + len(blob) > BANKA7_STREAM_LIMIT_PC:
            raise RuntimeError(f"Bank $A7 overflow writing {label} ({len(blob)} B)")
        pc = self.a7_cursor
        self.buf[pc : pc + len(blob)] = blob
        self.a7_cursor += len(blob)
        return p2.pc_to_snes(pc, fastrom=True)

    def bind_a7_stream(self, rid: int, snes: int) -> None:
        b = (snes & 0xFF, (snes >> 8) & 0xFF, (snes >> 16) & 0xFF)
        if rid < OOSR2_EXT_BASE:
            off = p2.OBJ_PTR_TABLE_PC + rid * 3
            self.buf[off : off + 3] = bytes(b)
        else:
            idx = rid - OOSR2_EXT_BASE
            for base in (EXT_OBJ_PTRS_PC, EXT_DOOR_PTRS_PC):
                off = base + idx * 3
                self.buf[off : off + 3] = bytes(b)

    def write_oosr_object_stream(self, rid: int, parsed: dict[str, Any]) -> dict[str, Any]:
        assert 0x128 <= rid < OOSR_ROOM_COUNT_V2
        blob = p2.serialize_room_object_stream(parsed)
        snes = self.alloc_a7_blob(f"room_0x{rid:03X}", blob)
        self.bind_a7_stream(rid, snes)
        return {"room": f"0x{rid:03X}", "snes": f"${snes:06X}", "bytes": len(blob)}

    def write_or_update_chest(self, rid: int, item_id: int, *, is_big: bool = False) -> dict[str, Any]:
        word = (rid & 0x7FFF) | (0x8000 if is_big else 0)
        target_slot: int | None = None
        mode = "append"
        for slot in range(self.active_chests):
            cur_w = struct.unpack_from("<H", self.buf, p3.CHEST_TABLE_PC + slot * 3)[0]
            if (cur_w & 0x7FFF) == rid:
                target_slot = slot
                mode = "in_place"
                break
        if target_slot is None:
            if self.active_chests >= p3.CHEST_TABLE_RECORDS:
                raise RuntimeError(f"RoomData_ChestItems full at {self.active_chests} records")
            target_slot = self.active_chests
            self.active_chests += 1

        struct.pack_into("<HB", self.buf, p3.CHEST_TABLE_PC + target_slot * 3, word, item_id & 0xFF)
        if self.oosx:
            struct.pack_into("<HB", self.buf, p3.OOSX_CHEST_TABLE_PC + target_slot * 3, word, item_id & 0xFF)
        return {"room": f"0x{rid:03X}", "slot": target_slot, "item": f"0x{item_id:02X}", "mode": mode}

    def finalize_chests(self) -> dict[str, Any]:
        new_len = self.active_chests * 3
        struct.pack_into("<H", self.buf, p3.CHEST_LEN_PC, new_len)
        for slot in range(self.active_chests, p3.CHEST_TABLE_RECORDS):
            off = p3.CHEST_TABLE_PC + slot * 3
            self.buf[off : off + 3] = b"\xFF\xFF\xFF"
            if self.oosx:
                ooff = p3.OOSX_CHEST_TABLE_PC + slot * 3
                self.buf[ooff : ooff + 3] = b"\xFF\xFF\xFF"
        return {"chest_count": self.active_chests, "chest_len_bytes": new_len}


def _upgrade_oosr_v2(buf: bytearray) -> dict[str, Any]:
    if buf[OOSR_META_PC : OOSR_META_PC + 4] != b"OOSR":
        raise ValueError("Expected existing OOSR metadata header at $0F:FE80")
    old_ver = struct.unpack_from("<H", buf, OOSR_META_PC + 4)[0]
    oosg_snap = bytes(buf[OOSG_META_PC : OOSG_META_PC + 32])

    # Write OOSR v2 32-byte metadata header ($0F:FE80..$0F:FE9F) preserving v1 pointers
    hdr = (
        b"OOSR"
        + struct.pack(
            "<HHIIHHIII",
            OOSR_VERSION_V2,
            OOSR_ROOM_COUNT_V2,
            s1.EXT_SPR_PTRS_SNES,
            s1.EXT_MSG_TBL_SNES,
            OOSR_ENT_COUNT,
            OOSR2_EXT_BASE,
            EXT_HEADER_PTRS_SNES,
            EXT_SPR_PTRS_SNES,
            EXT_MSG_TBL_SNES,
        )
    )
    assert len(hdr) == 32
    buf[OOSR_META_PC : OOSR_META_PC + 32] = hdr

    if old_ver < OOSR_VERSION_V2:
        if any(b != 0 for b in buf[EXT_SPR_PTRS_PC:EXT_SPR_GUARD_END_PC]):
            raise RuntimeError(f"Expected empty $09:EC00..$09:EC1F before OOSR v2 upgrade")
        if any(b != 0xFF for b in buf[EXT_MSG_TBL_PC : EXT_MSG_TBL_PC + OOSR2_EXT_COUNT * 2]):
            raise RuntimeError(f"Expected all-$FF $0F:FEF0..$0F:FF0F before OOSR v2 upgrade")
        buf[EXT_SPR_PTRS_PC:EXT_SPR_GUARD_END_PC] = (
            struct.pack("<H", s1.EXT_SPR_EMPTY_ADDR16) * OOSR2_EXT_COUNT
        )
        buf[EXT_MSG_TBL_PC : EXT_MSG_TBL_PC + OOSR2_EXT_COUNT * 2] = b"\x00" * (OOSR2_EXT_COUNT * 2)

    assert buf[OOSG_META_PC : OOSG_META_PC + 32] == oosg_snap, "OOSG header damaged"
    return {"old_version": old_ver, "new_version": OOSR_VERSION_V2, "room_count": OOSR_ROOM_COUNT_V2}


def _sp(sid: int, x: int, y: int, *, sub: int = 0, kd: int = 0) -> p2.SpriteEntry:
    return p2._sp(sid, x, y, sub=sub, kd=kd)


def _stage_pearl_cave(al: Oosr2Allocators) -> dict[str, Any]:
    """Retire Spike Cave 0x117 -> Submerged Sacred Pearl Grotto and strip B8 sub 6 from 0x11E."""
    # Preserve 0x117 cave palette/blk/effect matching Ent $41 (bg2=0, pal=1, blk=0x14, spr=0x32)
    old_hdr_pc = _read_room_header_pc(al.buf, 0x117)
    old_hdr = bytearray(al.buf[old_hdr_pc : old_hdr_pc + 14])
    old_hdr[3] = 0x32  # dungeon spriteset $32 = [0x92, 0x91, 0x95, 0xC9] -> valid for $B8
    old_hdr[5] = 0x00
    old_hdr[6] = 0x00
    hdr117 = al.write_header(0x117, bytes(old_hdr))

    # Clean SE-quadrant grotto keeping South 8 (0x81 0x0E) Cave Exit and removing all spikes
    l0_117 = [
        p2.encode_type1_object(0x0C8, 34, 34, 1),  # decorative water/moss accent
        p2.encode_type1_object(0x0C8, 50, 34, 1),
    ]
    stream_117 = {
        "header_bytes": b"\xE1\x1C",
        "layers": [l0_117, [], []],
        "doors": [p3.door_pair("South", 8, 0x0E)],
    }
    obj117 = al.alloc29.write_stream(0x117, stream_117)
    spr117 = al.alloc09.write_room_sprites(0x117, 0x00, [_sp(0xB8, 24, 22, sub=6)])

    # Strip $B8 sub 6 from shared LW/EW cave 0x11E while keeping all other sprites
    p11e = struct.unpack_from("<H", al.buf, p2.SPRITE_PTR_TABLE_PC + 0x11E * 2)[0]
    sb11e, ents11e, _ = p2.parse_sprite_list(al.buf, p11e)
    kept_11e = [e for e in ents11e if not (e.sprite_id == 0xB8 and e.subtype == 6)]
    spr11e = al.alloc09.write_room_sprites(0x11E, sb11e, kept_11e)

    return {
        "0x117": {"header": hdr117, "objects": obj117, "sprites": spr117},
        "0x11E": {"removed_b8_sub6": len(ents11e) - len(kept_11e), "sprites": spr11e},
    }


def _stage_jabu_2x5(al: Oosr2Allocators) -> dict[str, Any]:
    """Build 10-room 2x5 OOA-inspired Inside Lord Jabu-Jabu across 0x130..0x134 & 0x140..0x144."""
    headers: list[dict[str, Any]] = []
    objects: list[dict[str, Any]] = []
    sprites: list[dict[str, Any]] = []
    chests: list[dict[str, Any]] = []

    def add_room(
        rid: int,
        *,
        spr_set: int,
        tag1: int = 0x00,
        l0: list[bytes],
        doors: list[tuple[str, int, int]],
        sp_entries: list[p2.SpriteEntry],
    ) -> None:
        hdr = p3._make_header(bg2=0x00, pal=9, blk=1, spr=spr_set, tag1=tag1)
        headers.append(al.write_header(rid, hdr))
        objects.append(al.write_oosr_object_stream(rid, p3._make_stream(l0, doors)))
        sprites.append(al.alloc09.write_room_sprites(rid, 0x01, sp_entries))

    # --- Floor 1F: 0x130..0x134 ----------------------------------------------
    # 0x130 (1F Mouth): S6 0x0E Cave Exit, E6 0x00 <-> 0x131 W0, S8 0x00 <-> 0x140 N2
    add_room(
        0x130,
        spr_set=0x11,
        l0=[
            p2.encode_type1_object(0x0C8, 10, 12, 3),
            p2.encode_type1_object(0x0C8, 10, 40, 3),
            p2.encode_type1_object(0x0C8, 38, 40, 3),
        ],
        doors=[("South", 6, 0x0E), ("East", 6, 0x00), ("South", 8, 0x00)],
        sp_entries=[_sp(0xAB, 8, 12), _sp(0xAB, 20, 10), _sp(0x8A, 14, 20)],
    )

    # 0x131 (1F 3-Pad Water Valve Hub): W0 0x00, E6 0x1C (SK Door #1), S8 0x00 <-> 0x141 N2
    # Visual 3 valve pads at x=[14..19], [29..34], [44..49], y=[12..17] (drain=0, B1=1, 1F+B1=2)
    add_room(
        0x131,
        spr_set=0x32,
        tag1=0x00,
        l0=[
            p2.encode_type1_object(0x0CA, 15, 13, 0),  # Drain pad marker (X=$0070..$009F)
            p2.encode_type1_object(0x0CA, 30, 13, 0),  # B1 Flood pad marker (X=$00E8..$0117)
            p2.encode_type1_object(0x0CA, 45, 13, 0),  # 1F+B1 Flood pad marker (X=$0160..$018F)
            p2.encode_type1_object(0x0C8, 12, 40, 3),
        ],
        doors=[("West", 0, 0x00), ("East", 6, 0x1C), ("South", 8, 0x00)],
        sp_entries=[_sp(0xAE, 10, 22), _sp(0xAE, 20, 22)],
    )

    # 0x132 (1F Switch Hook Vault, flooded at Level==2): dry island (x=26..37, y=28..37)
    add_room(
        0x132,
        spr_set=0x11,
        tag1=0x00,
        l0=[
            p2.encode_type3_object(0xF99, 30, 32),     # Chest: Switch Hook ($50)
            p2.encode_type3_object(0xFAF, 46, 22),
            p2.encode_type1_object(0x0C8, 12, 22, 3),
            p2.encode_type1_object(0x0C8, 38, 22, 3),
            p2.encode_type1_object(0x0C8, 24, 40, 3),
        ],
        doors=[("West", 0, 0x1C), ("South", 8, 0x00)],
        sp_entries=[_sp(0x8E, 15, 13), _sp(0xAB, 10, 20), _sp(0x5C, 22, 20)],
    )
    chests.append(al.write_or_update_chest(0x132, 0x50))

    # 0x133 (1F Pre-Boss Flooded Arena, tag1=0x0A Kill Enemies -> E6 0x18 Shutter)
    add_room(
        0x133,
        spr_set=0x11,
        tag1=0x0A,
        l0=[
            p2.encode_type1_object(0x0C8, 22, 38, 3),
            p2.encode_type1_object(0x0C8, 10, 14, 1),
            p2.encode_type1_object(0x0CA, 16, 32, 2),
        ],
        doors=[("South", 8, 0x00), ("East", 6, 0x18)],
        sp_entries=[_sp(0x8E, 12, 16), _sp(0x8E, 20, 16), _sp(0xAB, 10, 14), _sp(0xAB, 22, 20)],
    )

    # 0x134 (1F Mini-Boss Chamber): GBC Kholdstare ($BE sub 2) + Cane of Byrna chest (0x18)
    add_room(
        0x134,
        spr_set=0x16,
        tag1=0x17,
        l0=[
            p2.encode_type3_object(0xFD0, 8, 16),      # Reopen W0 shutter from boss room
            p2.encode_type3_object(0xFCA, 30, 12),     # Return Warp Tile
            p2.encode_type3_object(0xF99, 44, 14),     # Chest: Cane of Byrna ($18)
            p2.encode_type1_object(0x0C8, 24, 42, 3),
        ],
        doors=[("West", 0, 0x18)],
        sp_entries=[_sp(0xBE, 16, 16, sub=2)],
    )
    chests.append(al.write_or_update_chest(0x134, 0x18))

    # --- Floor B1: 0x140..0x144 ----------------------------------------------
    # 0x140 (B1 West Sump, flooded at Level>=1): basin y=22..45, south dry ledge y=46..55
    add_room(
        0x140,
        spr_set=0x11,
        l0=[
            p2.encode_type3_object(0xF99, 14, 48),     # Chest: Small Key #1 ($24) on south ledge
            p2.encode_type1_object(0x0C8, 14, 24, 3),
            p2.encode_type1_object(0x0C8, 36, 24, 3),
        ],
        doors=[("North", 2, 0x00), ("East", 6, 0x00)],
        sp_entries=[_sp(0x8E, 16, 18), _sp(0xAB, 10, 16), _sp(0xAB, 20, 14)],
    )
    chests.append(al.write_or_update_chest(0x140, 0x24))

    # 0x141 (B1 Current Channel, flooded at Level>=1, westward current $83)
    add_room(
        0x141,
        spr_set=0x32,
        l0=[
            p2.encode_type1_object(0x0C8, 16, 28, 3),
            p2.encode_type1_object(0x0CA, 20, 32, 3),
            p2.encode_type1_object(0x0C8, 36, 28, 3),
        ],
        doors=[("West", 0, 0x00), ("North", 2, 0x00), ("East", 6, 0x00)],
        sp_entries=[_sp(0xAE, 14, 18), _sp(0xAE, 20, 16)],
    )

    # 0x142 (B1 Switch-Hook Basin, flooded at Level>=1 in x=10..37):
    # Walled east chest alcove x=40..55, y=26..47 holds SK #2 (0x24) & $8E SwapDiamond (23, 18)
    add_room(
        0x142,
        spr_set=0x11,
        l0=[
            p2.encode_type1_object(0x001, 40, 26, 7),  # Top alcove wall (x=40..55, y=26..27)
            p2.encode_type1_object(0x001, 40, 46, 7),  # Bottom alcove wall
            p2.encode_type1_object(0x061, 40, 26, 9),  # West alcove wall (vertical)
            p2.encode_type1_object(0x061, 54, 26, 9),  # East alcove wall (vertical)
            p2.encode_type3_object(0xF99, 48, 34),     # Chest: Small Key #2 ($24) inside alcove
            p2.encode_type1_object(0x0C8, 16, 30, 3),
        ],
        doors=[("West", 0, 0x00), ("North", 2, 0x00), ("East", 6, 0x1C)],
        sp_entries=[_sp(0x8E, 15, 18), _sp(0x8E, 23, 18), _sp(0xAB, 10, 16)],
    )
    chests.append(al.write_or_update_chest(0x142, 0x24))

    # 0x143 (B1 Sunken Conduit, flooded at Level>=1): W0 0x1C SK Door #2 <-> 0x142 E6
    add_room(
        0x143,
        spr_set=0x11,
        l0=[
            p2.encode_type1_object(0x0C8, 16, 26, 3),
            p2.encode_type1_object(0x0C8, 34, 34, 3),
        ],
        doors=[("West", 0, 0x1C), ("North", 2, 0x00), ("East", 6, 0x00)],
        sp_entries=[_sp(0x8E, 16, 16), _sp(0xAB, 10, 18), _sp(0xAB, 22, 16)],
    )

    # 0x144 (B1 Pearl Sanctuary): W0 0x00 <-> 0x143 E6
    add_room(
        0x144,
        spr_set=0x32,
        l0=[
            p2.encode_type3_object(0xF99, 30, 28),     # Chest: Red Rupee ($34)
            p2.encode_type1_object(0x0C8, 18, 24, 3),
        ],
        doors=[("West", 0, 0x00)],
        sp_entries=[_sp(0xAE, 12, 20), _sp(0xAE, 20, 20)],
    )
    chests.append(al.write_or_update_chest(0x144, 0x34))

    # Minimal valid headers/streams/sprites for unused v2 rooms 0x145..0x14F
    shared_empty_snes = al.alloc_a7_blob("oosr2_empty_shell", EMPTY_SHELL_STREAM)
    empty_hdr = p3._make_header(bg2=0x00, pal=9, blk=1, spr=17)
    empty_rooms: list[str] = []
    for rid in range(0x145, OOSR_ROOM_COUNT_V2):
        al.write_header(rid, empty_hdr)
        al.bind_a7_stream(rid, shared_empty_snes)
        empty_rooms.append(f"0x{rid:03X}")

    return {
        "headers": headers,
        "objects": objects,
        "sprites": sprites,
        "chests": chests,
        "unused_v2_rooms": empty_rooms,
    }


def apply_jabu_oosr2_bytes(raw: bytes) -> tuple[bytes, dict[str, Any]]:
    """Upgrade ROM to OOSR v2, retire 0x117 Spike Cave, and stage 2x5 Jabu cleanly."""
    buf = bytearray(raw)
    before_ext_spr = bytes(buf[EXT_SPR_PTRS_PC:EXT_SPR_GUARD_END_PC])
    v1_spr_guard = bytes(buf[p2.OOSR_SPRITE_GUARD_START_PC : p2.OOSR_SPRITE_GUARD_END_PC])

    # Snapshot key_drop != 0 count across base rooms 0..295
    init_kd = [
        (rid, sp.sprite_id, sp.key_drop)
        for rid in range(296)
        for sp in p2.parse_sprite_list(buf, struct.unpack_from("<H", buf, p2.SPRITE_PTR_TABLE_PC + rid * 2)[0])[1]
        if sp.key_drop != 0
    ]

    v2_info = _upgrade_oosr_v2(buf)
    al = Oosr2Allocators(buf)
    pearl_info = _stage_pearl_cave(al)
    jabu_info = _stage_jabu_2x5(al)
    chest_summary = al.finalize_chests()

    assert bytes(buf[p2.OOSR_SPRITE_GUARD_START_PC : p2.OOSR_SPRITE_GUARD_END_PC]) == v1_spr_guard, (
        "OOSR v1 Bank $09 guard tampered"
    )
    assert buf[EXT_SPR_PTRS_PC:EXT_SPR_GUARD_END_PC] != before_ext_spr or v2_info["old_version"] >= 2
    assert struct.unpack_from("<H", buf, OOSR_META_PC + 6)[0] == OOSR_ROOM_COUNT_V2

    final_kd = [
        (rid, sp.sprite_id, sp.key_drop)
        for rid in range(296)
        for sp in p2.parse_sprite_list(buf, struct.unpack_from("<H", buf, p2.SPRITE_PTR_TABLE_PC + rid * 2)[0])[1]
        if sp.key_drop != 0
    ]
    assert final_kd == init_kd, f"key_drop invariants changed: {init_kd} -> {final_kd}"

    report = {
        "oosr2": v2_info,
        "pearl_cave": pearl_info,
        "jabu_2x5": jabu_info,
        "chests": chest_summary,
        "bank22_hdr_cursor": f"0x{al.hdr_cursor:06X}",
        "banka7_obj_cursor": f"0x{al.a7_cursor:06X}",
        "bank29_obj_cursor": f"0x{al.alloc29.cursor:06X}",
    }
    return bytes(buf), report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True, help="Input read-only OOSR-staged ROM path")
    parser.add_argument("--apply", action="store_true", help="Write staged ROM to --output (refuses protected paths)")
    parser.add_argument("--output", type=Path, default=None, help="Output ROM path (required with --apply)")
    args = parser.parse_args()

    src = args.rom.expanduser().resolve()
    raw = src.read_bytes()
    out_bytes, report = apply_jabu_oosr2_bytes(raw)
    report["source_rom"] = str(src)
    report["source_sha256"] = hashlib.sha256(raw).hexdigest()
    report["output_sha256"] = hashlib.sha256(out_bytes).hexdigest()
    report["applied"] = bool(args.apply)

    if args.apply:
        if args.output is None:
            raise SystemExit("--output is required when --apply is set")
        s1.check_protected_write_path(args.output)
        p2._assert_safe_output_path(args.output)
        out_path = args.output.expanduser().resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(out_bytes)
        report["output_rom"] = str(out_path)

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
