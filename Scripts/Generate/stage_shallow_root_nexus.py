#!/usr/bin/env python3
"""Deterministic, dry-run-by-default ROM stager for the Act I Shallow Root Nexus:
  0x012 (Hall of Secrets / Impa)
    -> 0x022 (Shallow Root Antechamber: OOSO Minish knothole + Gust Jar $4D chest)
    -> 0x135 (Shallow Root Hub: Webs $B7 + Rideable Lily Pad $AD + Stretch-Mushroom $66
              + South Cave Exit -> Exit $49 -> OW $22 Toadstool Woods East;
              East Door 0x18 shutter keeps Act II deep wing 0x136..0x13A gated)
    <-> OW $22 Toadstool Woods East hollow root burrow (Ent $87 -> 0x135,
              Exit $49 -> X=$0478, Y=$0868, scroll $0400/$0800, camera $047F/$0887)

Safe to run on top of either the base .yazeproj ROM or a stacked combined ROM
(e.g. with @ow-toadstool's OW $22 map_pos $038E -> Ent $87 already staged).

Dry-run by default. Pass `--apply --output <out.sfc>` to write an isolated ROM.
Refuses writes to .yazeproj, Roms/, DevBuilds/, or the main checkout.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
PROPOSALS_DIR = ROOT / "Scripts/Proposals"
if str(PROPOSALS_DIR) not in sys.path:
    sys.path.insert(0, str(PROPOSALS_DIR))

import stage_dungeon_overhaul_20261123 as p2  # noqa: E402

MAIN_CHECKOUT_ROOT = Path("/Users/scawful/src/hobby/oracle-of-secrets").resolve()

# ZScream expanded entrance tables ($0F:8000..$0F:A0FF, 256-slot strides)
ENT_ARRAYS: dict[str, tuple[int, int]] = {
    "Room": (0x78000, 2),
    "ScrollEdge": (0x78200, 8),
    "XScroll": (0x78A00, 2),
    "YScroll": (0x78C00, 2),
    "YPos": (0x78E00, 2),
    "XPos": (0x79000, 2),
    "CamY": (0x79200, 2),
    "CamX": (0x79400, 2),
    "Blockset": (0x79600, 1),
    "Floor": (0x79700, 1),
    "Dungeon": (0x79800, 1),
    "Door": (0x79900, 1),
    "LadderBG": (0x79A00, 1),
    "Scrolling": (0x79B00, 1),
    "ScrollQuad": (0x79C00, 1),
    "Exit": (0x79D00, 2),
    "Music": (0x79F00, 1),
    "Extra": (0x7A000, 1),
}

# Vanilla ALTTP Overworld Exit tables ($02:DD8A..$02:E4A3, 79 slots)
EXIT_ARRAYS: dict[str, tuple[int, int]] = {
    "Room": (0x15D8A, 2),
    "Map": (0x15E28, 1),
    "VRAM": (0x15E77, 2),
    "YScroll": (0x15F15, 2),
    "XScroll": (0x15FB3, 2),
    "YLink": (0x16051, 2),
    "XLink": (0x160EF, 2),
    "YCam": (0x1618D, 2),
    "XCam": (0x1622B, 2),
    "Unk1": (0x162C9, 1),
    "Unk2": (0x16318, 1),
    "DoorType1": (0x16367, 2),
    "DoorType2": (0x16405, 2),
}

# Locked contract with @ow-toadstool (#85/#86):
ENT_SHALLOW_ROOT = 0x87
EXIT_SHALLOW_ROOT = 0x49  # index 73 (verified unused $0000/$00 on live ROM)
OW_MAP_TOADSTOOL_EAST = 0x22
ROOM_ANTECHAMBER = 0x0022
ROOM_ROOT_HUB = 0x0135
GUST_JAR_RECEIPT = 0x4D

# Room $0135 world origin: row=0x13 ($2600), col=0x05 ($0A00). South Exit pos 10 (tx=30, ty=55, matching Sanctuary 0x0012).
ENT87_SPEC: dict[str, bytes] = {
    "Room": struct.pack("<H", ROOM_ROOT_HUB),
    "ScrollEdge": bytes([0x27, 0x26, 0x27, 0x27, 0x0A, 0x0A, 0x0A, 0x0B]),
    "XScroll": struct.pack("<H", 0x0A80),
    "YScroll": struct.pack("<H", 0x2710),
    "YPos": struct.pack("<H", 0x27C0),
    "XPos": struct.pack("<H", 0x0AF8),
    "CamY": struct.pack("<H", 0x0187),
    "CamX": struct.pack("<H", 0x00FF),
    "Blockset": bytes([0x03]),
    "Floor": bytes([0x00]),
    "Dungeon": bytes([0x22]),  # OOSD $22 Hall of Secrets Root Nexus
    "Door": bytes([0x01]),
    "LadderBG": bytes([0x00]),
    "Scrolling": bytes([0x22]),
    "ScrollQuad": bytes([0x02]),
    "Exit": struct.pack("<H", 0x0000),
    "Music": bytes([0x14]),
    "Extra": bytes([0x00]),
}

EXIT49_SPEC: dict[str, bytes] = {
    "Room": struct.pack("<H", ROOM_ROOT_HUB),
    "Map": bytes([OW_MAP_TOADSTOOL_EAST]),
    "VRAM": struct.pack("<H", 0x0000),
    "YScroll": struct.pack("<H", 0x0800),
    "XScroll": struct.pack("<H", 0x0400),
    "YLink": struct.pack("<H", 0x0868),
    "XLink": struct.pack("<H", 0x0478),
    "YCam": struct.pack("<H", 0x0887),
    "XCam": struct.pack("<H", 0x047F),
    "Unk1": bytes([0x00]),
    "Unk2": bytes([0x00]),
    "DoorType1": struct.pack("<H", 0x0000),
    "DoorType2": struct.pack("<H", 0x0000),
}

CHEST_TABLE_PC = 0x0E96E
OOSX_META_PC = 0x342000
OOSX_CHEST_TABLE_PC = 0x343880
CHEST_TABLE_RECORDS = 168

A7_OBJ_START_PC = 0x13F100
A7_OBJ_END_PC = 0x13FFEF
# Expanded rooms $140-$14F (Dungeons/expanded_rooms.asm): $22:FE20 obj, $22:FE50 door ptrs.
EXT_OBJ_PTR_TABLE_PC = 0x117E20
EXT_DOOR_PTR_TABLE_PC = 0x117E50
EXT_ROOM_COUNT = 16
HEADER_ALLOC_START_PC = 0x113680
HEADER_ALLOC_END_PC = 0x114000


def check_protected_write_path(target: Path) -> None:
    resolved = target.expanduser().resolve()
    parts_lower = [part.lower() for part in resolved.parts]
    if any(part.endswith(".yazeproj") for part in parts_lower):
        raise PermissionError(f"Refusing write inside protected .yazeproj path: {resolved}")
    if "roms" in parts_lower or "devbuilds" in parts_lower:
        raise PermissionError(f"Refusing write inside protected Roms/ or DevBuilds/ path: {resolved}")
    try:
        resolved.relative_to(MAIN_CHECKOUT_ROOT)
    except ValueError:
        return
    raise PermissionError(f"Refusing write inside main checkout: {resolved}")


def encode_type2_object(oid: int, x: int, y: int) -> bytes:
    assert 0x100 <= oid <= 0x13F and 0 <= x < 64 and 0 <= y < 64
    b0 = 0xFC | ((x >> 4) & 0x03)
    b1 = ((x & 0x0F) << 4) | ((y >> 2) & 0x0F)
    b2 = ((y & 0x03) << 6) | ((oid - 0x100) & 0x3F)
    return bytes((b0, b1, b2))


def encode_ooso_f7(expanded_id: int, x: int, y: int, param: int = 0, flags: int = 0) -> bytes:
    """Encode 5-byte OOSO v1 Type-1 escape object ($F7, Dungeons/Objects/expanded_objects.asm)."""
    assert 1 <= expanded_id <= 0xFFF and 0 <= x < 63 and 0 <= y < 64
    assert 0 <= param <= 0x0F and 0 <= flags <= 0x0F
    b0 = ((x & 0x3F) << 2) | ((param >> 2) & 0x03)
    b1 = ((y & 0x3F) << 2) | (param & 0x03)
    b2 = 0xF7
    b3 = expanded_id & 0xFF
    b4 = ((flags & 0x0F) << 4) | ((expanded_id >> 8) & 0x0F)
    return bytes((b0, b1, b2, b3, b4))


def door_pair(direction: str, position: int, door_type: int) -> tuple[int, int]:
    return ((position & 0x0F) << 4) | p2.DIR_CODE[direction], door_type & 0xFF


def _resume_bank29_cursor(buf: bytearray) -> int:
    max_end = p2.BANK29_ALLOC_START_PC
    for r in range(320):
        off = p2.OBJ_PTR_TABLE_PC + r * 3
        snes = buf[off] | (buf[off + 1] << 8) | (buf[off + 2] << 16)
        try:
            pc = p2.snes_to_pc(snes)
        except ValueError:
            continue
        if p2.BANK29_ALLOC_START_PC <= pc < p2.BANK29_ALLOC_END_PC:
            parsed = p2.parse_room_object_stream(buf, r)
            if parsed["end_pc"] > max_end:
                max_end = parsed["end_pc"]
    return max_end


def _object_stream_end(buf: bytearray, pc: int) -> int:
    """End PC of an object stream at `pc` (2-byte floor/layout, 3 layers, optional doors)."""
    pos = pc + 2
    layer = 0
    while layer < 3 and pos + 2 <= len(buf):
        word = struct.unpack_from("<H", buf, pos)[0]
        pos += 2
        if word == 0xFFFF:
            layer += 1
        elif word == 0xFFF0:
            while pos + 2 <= len(buf):
                dw = struct.unpack_from("<H", buf, pos)[0]
                pos += 2
                if dw == 0xFFFF:
                    layer += 1
                    break
        else:
            pos += 1
    return pos


def _door_stream_end(buf: bytearray, pc: int) -> int:
    pos = pc
    while pos + 2 <= len(buf):
        word = struct.unpack_from("<H", buf, pos)[0]
        pos += 2
        if word == 0xFFFF:
            break
    return pos


def _resume_a7_cursor(buf: bytearray) -> int:
    """First free PC in the Bank $A7 object pool.

    Rooms $140-$14F keep their object and door pointers in the expanded tables
    at $22:FE20 / $22:FE50 (Dungeons/expanded_rooms.asm), not in the vanilla
    table. Missing them let the 2026-11-30 write overwrite rooms $14B/$14C.
    """
    max_end = A7_OBJ_START_PC

    def note(pc: int, end: int) -> None:
        nonlocal max_end
        if A7_OBJ_START_PC <= pc < A7_OBJ_END_PC and end > max_end:
            max_end = end

    def read_ptr(off: int) -> int | None:
        snes = buf[off] | (buf[off + 1] << 8) | (buf[off + 2] << 16)
        try:
            return p2.snes_to_pc(snes)
        except ValueError:
            return None

    for r in range(0x140):
        pc = read_ptr(p2.OBJ_PTR_TABLE_PC + r * 3)
        if pc is not None:
            note(pc, _object_stream_end(buf, pc))
    for i in range(EXT_ROOM_COUNT):
        pc = read_ptr(EXT_OBJ_PTR_TABLE_PC + i * 3)
        if pc is not None:
            note(pc, _object_stream_end(buf, pc))
        pc = read_ptr(EXT_DOOR_PTR_TABLE_PC + i * 3)
        if pc is not None:
            note(pc, _door_stream_end(buf, pc))
    return max_end


def _write_a7_stream(buf: bytearray, cursor: int, rid: int, parsed: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    blob = p2.serialize_room_object_stream(parsed)
    if cursor + len(blob) > A7_OBJ_END_PC:
        raise RuntimeError(f"Bank $A7 overflow staging 0x{rid:03X} ({len(blob)} B)")
    buf[cursor : cursor + len(blob)] = blob
    snes = p2.pc_to_snes(cursor, fastrom=True)
    obj_off = p2.OBJ_PTR_TABLE_PC + rid * 3
    buf[obj_off] = snes & 0xFF
    buf[obj_off + 1] = (snes >> 8) & 0xFF
    buf[obj_off + 2] = (snes >> 16) & 0xFF
    return cursor + len(blob), {"snes": f"${snes:06X}", "pc": f"0x{cursor:06X}", "bytes": len(blob)}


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
        bg2 & 0xFF, pal & 0xFF, blk & 0xFF, spr & 0xFF,
        fx & 0xFF, tag1 & 0xFF, tag2 & 0xFF,
        planes[0] & 0xFF, planes[1] & 0xFF,
        holewarp & 0xFF,
        stairs[0] & 0xFF, stairs[1] & 0xFF, stairs[2] & 0xFF, stairs[3] & 0xFF,
    ))


def _patch_room22_chest_in_place(buf: bytearray) -> dict[str, Any]:
    """Update Room 0x0022's existing chest entry in-place to Gust Jar ($4D)."""
    hits: list[int] = []
    for idx in range(CHEST_TABLE_RECORDS):
        off = CHEST_TABLE_PC + idx * 3
        rm = struct.unpack_from("<H", buf, off)[0] & 0x7FFF
        if rm == ROOM_ANTECHAMBER:
            buf[off + 2] = GUST_JAR_RECEIPT
            hits.append(idx)
    if not hits:
        raise RuntimeError("Room 0x0022 chest row not found in $01:E96E")
    oosx_hits: list[int] = []
    if buf[OOSX_META_PC : OOSX_META_PC + 4] == b"OOSX":
        for idx in range(CHEST_TABLE_RECORDS):
            off = OOSX_CHEST_TABLE_PC + idx * 3
            rm = struct.unpack_from("<H", buf, off)[0] & 0x7FFF
            if rm == ROOM_ANTECHAMBER:
                buf[off + 2] = GUST_JAR_RECEIPT
                oosx_hits.append(idx)
    return {
        "room": f"0x{ROOM_ANTECHAMBER:04X}",
        "item": f"0x{GUST_JAR_RECEIPT:02X}",
        "base_slots": hits,
        "oosx_slots": oosx_hits,
    }


def _write_ent87(buf: bytearray) -> dict[str, Any]:
    prev_room = struct.unpack_from("<H", buf, ENT_ARRAYS["Room"][0] + ENT_SHALLOW_ROOT * 2)[0]
    if prev_room not in (0x0000, 0xFFFF, ROOM_ROOT_HUB):
        raise RuntimeError(f"Ent $87 already occupied by unexpected room 0x{prev_room:04X}")
    for field, (base, stride) in ENT_ARRAYS.items():
        val = ENT87_SPEC[field]
        assert len(val) == stride
        off = base + ENT_SHALLOW_ROOT * stride
        buf[off : off + stride] = val
    return {"entrance": f"0x{ENT_SHALLOW_ROOT:02X}", "room": f"0x{ROOM_ROOT_HUB:04X}", "prev_room": f"0x{prev_room:04X}"}


def _write_exit49(buf: bytearray) -> dict[str, Any]:
    prev_room = struct.unpack_from("<H", buf, EXIT_ARRAYS["Room"][0] + EXIT_SHALLOW_ROOT * 2)[0]
    prev_map = buf[EXIT_ARRAYS["Map"][0] + EXIT_SHALLOW_ROOT]
    if prev_room not in (0x0000, 0xFFFF, ROOM_ROOT_HUB):
        raise RuntimeError(f"Exit $49 already occupied by room 0x{prev_room:04X} (map 0x{prev_map:02X})")
    for field, (base, stride) in EXIT_ARRAYS.items():
        val = EXIT49_SPEC[field]
        assert len(val) == stride
        off = base + EXIT_SHALLOW_ROOT * stride
        buf[off : off + stride] = val
    return {
        "exit": f"0x{EXIT_SHALLOW_ROOT:02X}",
        "room": f"0x{ROOM_ROOT_HUB:04X}",
        "map": f"0x{OW_MAP_TOADSTOOL_EAST:02X}",
        "link_xy": ["0x0478", "0x0868"],
        "scroll_xy": ["0x0400", "0x0800"],
        "cam_xy": ["0x047F", "0x0887"],
    }


def stage_shallow_root_nexus(buf: bytearray) -> dict[str, Any]:
    """Apply all Shallow Root Nexus Act I edits in-memory onto `buf`."""
    # 1. Entrance $87 -> Room $0135 & Exit $49 -> OW $22
    ent_info = _write_ent87(buf)
    exit_info = _write_exit49(buf)

    # 2. Room 0x0022: Gust Jar ($4D) chest guarded by Vampire Bat ($11 sub 02)
    #    Switch 0x0022 spriteset in-place to 26 (Slot 2 = 0xA7 Vampire Bat, Slot 3 = 0xC5 Fire Keese).
    hdr22_ptr = struct.unpack_from("<H", buf, p2.HEADER_PTR_TABLE_PC + ROOM_ANTECHAMBER * 2)[0]
    if hdr22_ptr < 0x8000:
        raise RuntimeError(f"Unexpected Room 0x0022 header pointer ${hdr22_ptr:04X}")
    hdr22_pc = p2.HEADER_PTR_TABLE_PC + (hdr22_ptr - 0x8000)
    buf[hdr22_pc + 3] = 26  # spriteset 26: [0x92, 0x82, 0xA7, 0xC5]
    rm22_hdr_info = {"mode": "in_place", "ptr": f"${hdr22_ptr:04X}", "pc": f"0x{hdr22_pc:06X}", "spr": 26}

    chest_info = _patch_room22_chest_in_place(buf)
    p22 = p2.parse_room_object_stream(buf, ROOM_ANTECHAMBER)

    # Replace any legacy intra-room stair 0x132 at (14,42) with inter-room going-down
    # spiral stair 0x139 at (14,42) so stairs[1] ($7EC002) hits OOSR_StairOverrides -> 0x0135.
    legacy_132 = encode_type2_object(0x132, 14, 42)
    p22["layers"][0] = [rec for rec in p22["layers"][0] if rec != legacy_132]

    # Clean Sanctuary stone alcove framing the (14,28) Gust Jar ($4D) chest and
    # (14,42) going-down spiral stair to 0x0135 (uses native blockset 3 tiles cleanly;
    # OOSO $012/$013 Minish pot/arch can swap in once OOSG W3 $E3 is bound to 0x0022).
    required_22 = [
        encode_type2_object(0x138, 14, 4),        # North spiral stair (slot 0 -> 0x0012 Impa)
        encode_type2_object(0x120, 8, 18),
        encode_type2_object(0x120, 20, 18),
        p2.encode_type3_object(0xF99, 14, 28),    # Gust Jar ($4D) treasure chest
        encode_type2_object(0x120, 8, 36),        # South torches framing descent to Root Hub
        encode_type2_object(0x120, 20, 36),
        encode_type2_object(0x139, 14, 42),       # South spiral stair (slot 1 -> 0x0135 OOSR!)
    ]
    for rec in required_22:
        if rec not in p22["layers"][0]:
            p22["layers"][0].append(rec)
    p22["doors"] = []

    a7_cursor = _resume_a7_cursor(buf)
    a7_cursor, rm22_obj_info = _write_a7_stream(buf, a7_cursor, ROOM_ANTECHAMBER, p22)

    # Relocated from D1 0x003B: Vampire Bat ($11 sub 02) guards the Gust Jar ($4D) alcove
    # between the (8,18)/(20,18) torches and the (14,28) chest.
    alloc09 = p2.Bank09SpriteAllocator(buf)
    spr_22 = [p2._sp(0x11, 7, 10, sub=2)]
    rm22_spr_info = alloc09.write_room_sprites(ROOM_ANTECHAMBER, 0x01, spr_22)

    # 3. Room 0x0135: Shallow Root Hub (Webs $B7 + Rideable Lily Pad $AD + Stretch-Mushroom $66
    #    + South Cave Exit -> Exit $49 -> OW $22; East 0x18 shutter gates Act II deep 0x136..0x13A)
    hdr135_bytes = _make_header(
        bg2=0x00, pal=17, blk=3, spr=5,
        stairs=(ROOM_ANTECHAMBER, 0, 0, 0),
    )
    hdr135_ptr = struct.unpack_from("<H", buf, p2.HEADER_PTR_TABLE_PC + ROOM_ROOT_HUB * 2)[0]
    if hdr135_ptr >= 0x8000:
        hdr135_pc = p2.HEADER_PTR_TABLE_PC + (hdr135_ptr - 0x8000)
        buf[hdr135_pc : hdr135_pc + 14] = hdr135_bytes
        rm135_hdr_info = {"mode": "in_place", "ptr": f"${hdr135_ptr:04X}", "pc": f"0x{hdr135_pc:06X}"}
    else:
        # Allocate fresh header past existing Bank $22 headers
        cur = HEADER_ALLOC_START_PC
        for r in range(0x128, 0x140):
            p = struct.unpack_from("<H", buf, p2.HEADER_PTR_TABLE_PC + r * 2)[0]
            if p >= 0x8000:
                end_p = p2.HEADER_PTR_TABLE_PC + (p - 0x8000) + 14
                if HEADER_ALLOC_START_PC <= end_p <= HEADER_ALLOC_END_PC and end_p > cur:
                    cur = end_p
        if cur + 14 > HEADER_ALLOC_END_PC:
            raise RuntimeError("Bank $22 header space exhausted for 0x0135")
        buf[cur : cur + 14] = hdr135_bytes
        ptr16 = 0x8000 + (cur - p2.HEADER_PTR_TABLE_PC)
        struct.pack_into("<H", buf, p2.HEADER_PTR_TABLE_PC + ROOM_ROOT_HUB * 2, ptr16)
        rm135_hdr_info = {"mode": "allocated", "ptr": f"${ptr16:04X}", "pc": f"0x{cur:06X}"}

    l0_135 = [
        encode_type2_object(0x138, 14, 42),        # Spiral stair up -> 0x0022 (aligned with 0x0022's 0x0139 at 14,42!)
        encode_type2_object(0x120, 10, 12),        # Root sanctuary torch W
        encode_type2_object(0x120, 22, 12),        # Root sanctuary torch E
        encode_type2_object(0x13F, 42, 8),         # Sanctuary root altar (teases East deep wing)
        # Subterranean root-spring water channel (0x00C8 Water Floor -> $08/$09 in blockset 3,
        # floatable by Sprite_LilyPad $AD) spanning y=20..35 across the center bank:
        p2.encode_type1_object(0x0C8, 12, 20, 9),
        p2.encode_type1_object(0x0C8, 12, 24, 9),
        p2.encode_type1_object(0x0C8, 12, 28, 9),
        # Decorative pews/root benches framing the south exit terrace
        encode_type2_object(0x13E, 10, 50),
        encode_type2_object(0x13E, 42, 50),
    ]
    parsed_135 = {
        "header_bytes": b"\x00\x1C",  # floor1=0, floor2=0, layout=7 (open 64x64 room)
        "layers": [l0_135, [], []],
        "doors": [
            door_pair("South", 10, 0x02),  # Lower South Exit door at (30,55), identical to Sanctuary 0x0012
            door_pair("South", 10, 0x12),  # Exit Marker at (30,55) -> triggers Exit $49 -> OW $22 ($0478,$0868)
            door_pair("East", 6, 0x18),    # Gated Shutter -> Act II deep heartwood (0x136..0x13A)
        ],
    }
    a7_cursor, rm135_obj_info = _write_a7_stream(buf, a7_cursor, ROOM_ROOT_HUB, parsed_135)

    # Act I Shallow Root Hub sprites — ZERO $9B Wizzrobe (per @verifier #88 Slot 2 VRAM guard):
    #   - $B7 Dungeon Web (sub=0, horiz 32x16) across north approach to spring
    #   - $AD Rideable Lily Pad (sub=0) on north edge of root-spring water channel
    #   - $66 Stretch-Mushroom (sub=0, Red Gust-Jar stretch) on south bank facing exit terrace
    spr_135 = [
        p2._sp(0xB7, 9, 8, sub=0),    # Dungeon Web (horizontal 32x16, centered north of spring)
        p2._sp(0xAD, 9, 13, sub=0),   # Rideable Lily Pad floating in center of 0x00C8 water channel
        p2._sp(0x66, 15, 22, sub=0),  # Stretch-Mushroom (Red, ready for @mushroom-4bpp)
    ]
    rm135_spr_info = alloc09.write_room_sprites(ROOM_ROOT_HUB, 0x01, spr_135)

    return {
        "entrance_87": ent_info,
        "exit_49": exit_info,
        "room_0022_header": rm22_hdr_info,
        "room_0022_chest": chest_info,
        "room_0022_objects": rm22_obj_info,
        "room_0022_sprites": rm22_spr_info,
        "room_0135_header": rm135_hdr_info,
        "room_0135_objects": rm135_obj_info,
        "room_0135_sprites": rm135_spr_info,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--source",
        type=Path,
        default=Path("/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"),
        help="Input base/combined ROM path (read-only)",
    )
    ap.add_argument("--apply", action="store_true", help="Write staged ROM to --output")
    ap.add_argument("--output", type=Path, help="Isolated output ROM path (required with --apply)")
    args = ap.parse_args()

    src = args.source.expanduser().resolve()
    raw = src.read_bytes()
    buf = bytearray(raw)
    report = {
        "source": str(src),
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "applied": bool(args.apply),
        "edits": stage_shallow_root_nexus(buf),
    }
    if args.apply:
        if not args.output:
            raise SystemExit("--output is required with --apply")
        out = args.output.expanduser().resolve()
        check_protected_write_path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(buf)
        report["output"] = str(out)
        report["output_sha256"] = hashlib.sha256(buf).hexdigest()
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
