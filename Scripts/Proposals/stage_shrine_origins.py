#!/usr/bin/env python3
"""Deterministically stage Shrine of Origins ($05 <-> $F7) data edits cleanly.

Harvests verified room, door, sprite, chest compaction, $6C custom-collision,
and optional west-vestibule + 5-tile Palace side-door art edits from the
Shrine of Origins prototypes without writing to the base ROM or tracked Data/.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
GENERATE_DIR = REPO_ROOT / "Scripts" / "Generate"
DEFAULT_COLLISION_SOURCE = REPO_ROOT / "Data" / "dungeons" / "custom_collision.json"

CHEST_TABLE_PC = 0x00E96E
CHEST_SIZE_PC = 0x00EBF6
EXPECTED_CHEST_SIZE = 0x01F8  # 168 records * 3 bytes
PEARL_CHEST_RECORD = b"\x05\x00\x1f"  # room 0x0005, small chest, item $1F (Moon Pearl)

ROOM_OBJ_PTR_TABLE_PC = 0x0F8000
ROOM_DOOR_PTR_TABLE_PC = 0x0F83C0
ROOM_HEADER_PTR_TABLE_PC = 0x110000
ROOM_SPRITE_PTR_TABLE_PC = 0x04D2B2
COLLISION_PTR_TABLE_PC = 0x128090

ROOM_05_OBJ_PREIMAGE = bytes.fromhex(
    "e000aa35e13135c53d42f9b48c05c48c05b46c06c46c06feeca9bfd0f9843865"
    "8448656c38666c4866fee3dcfe8900fe8b8498b901fe2b80ffab82ff4b86d19c"
    "62ff4902a0a361818ac0e0b901e18ac0fc6220fd8220acb822c4b822a02439d8"
    "2439a04c39d84c392d3471513471313434315034acb422c4b422fc851cfd451c"
    "fc6620fd8620fc82a9fd42a9fee1e3b01c38c81c38ffffa3a9f9fcb0f74c1301"
    "290a001c1301fffff0ff810a000a800081126218ffff"
)
# Two stock statues (0x038) remain in Room $05 at Tile8 coords (44, 7) and (50, 7).
ROOM_05_STOCK_STATUES: tuple[dict[str, Any], ...] = (
    {"object_id": "0x038", "x": 44, "y": 7, "raw": "b01c38", "status": "preserved_stock"},
    {"object_id": "0x038", "x": 50, "y": 7, "raw": "c81c38", "status": "preserved_stock"},
)
ROOM_05_OBJ_STAGED = bytes.fromhex(
    "e000aa35e13135c5b48c05c48c05b46c06c46c06feeca98438658448656c3866"
    "6c4866fee3dcfe8900fe8b8498b901fe2b80ffab82ff4b86d19c62ff4902a0a3"
    "61818ac0e0b901e18ac0fc6220fd8220acb822c4b822a02439d82439a04c39d8"
    "4c392d3471513471313434315034acb422c4b422fc851cfd451cfc6620fd8620"
    "fc82a9fd42a9fee1e3b01c38c81c38ec4035ffffa3a9f9fcb0f74c1301290a00"
    "1c1301fffff0ff810a000a800081126218ffff000000"
)

ROOM_F7_HEADER_PREFIX_OLD = bytes.fromhex("00070613")
ROOM_F7_HEADER_PREFIX_NEW = bytes.fromhex("00050110")
ROOM_F7_SPRITES_OLD = bytes.fromhex("000517d6ff")
ROOM_F7_SPRITES_NEW = bytes.fromhex("00151c16ff")  # Elder ($16) caretaker at (0x1C, 0x15)

ROOM_F7_STREAMS: dict[str, dict[str, Any]] = {
    "two-room": {
        "door_offset": 129,
        "stream": bytes.fromhex(
            "00000300a0033ca34300a0433ca30340a0037ca34340a0437ca38300a0833ca3"
            "c300a0c33ca38340a0837ca3c340a0c37ca30380a003bca34380a043bca303c0"
            "a003fca343c0a043fca3939bc8b39bc893abc8b3abc88db5e1d593e1d5d0e1b4"
            "b8c5bcb8c5b4c4c5bcc4c5b4bb34b4d3349cb734d4cf348cc435ff78a9ffffff"
            "ffffff"
        ),
    },
    "west-vestibule": {
        "door_offset": 113,
        "stream": bytes.fromhex(
            "00000300a0033ca34300a0433ca30340a0037ca34340a0437ca38300a0833ca3"
            "c300a0c33ca38340a0837ca3c340a0c37ca39fa8a494d0c494d8c49cd0c49cd8"
            "c4b4d0c4b4d8c4bcd0c4bcd8c4d4d0c4d4d8c4dcd0c4dcd8c4add46ab1d46bcd"
            "d46ad1d46b8cdc35dcb0e1fffffffff0ff82002300ffff"
        ),
    },
}

DEFAULT_F7_ROOM_PC = 0x149A00  # Zero-free slice in Bank $A9 ($A9:9A00)
DEFAULT_F7_COLLISION_PC = 0x12D400  # Zero-free slice in Bank $25 ($25:D400)
DEFAULT_SIDE_DOOR_GFX_PC = 0x311800  # $62:9800, immediately after the Shrine code allocation
SIDE_DOOR_GFX_END_PC = 0x312800  # $62:A800, start of MinishWarps (exclusive)

# Finalized 28x25 collision rectangle for Room $F7 SE quadrant (rows 34..58, cols 34..61).
# Uses $6C across the two 2x5 water gaps (rows 47..51, cols 43..44 & 51..52) for Minish hops
# (updating the earlier $66 draft from evidence/origins-custom-collision.json).
F7_COLLISION_START_ROW = 34
F7_COLLISION_START_COL = 34
F7_COLLISION_ROWS: tuple[str, ...] = (
    "01010101010101010101010101010101010101010100000001010101",  # row 34 (north exit corridor)
    "01010101010101010101010101010101010101010100000001010101",  # row 35
    "01010101010101010101010101010101010101000000000000000101",  # row 36
    "01010101010101010101010101010101010101000000000000000101",  # row 37
    "01010101010101010101010101010101010101000000000000000101",  # row 38
    "01010101010101010101010101010101010101000000000000000101",  # row 39
    "01010101010101010101010101010101010101000000000000000101",  # row 40
    "01010101010101010101010101010101010101000000000000000101",  # row 41
    "01010101010101010101010101010101010101000000000000000101",  # row 42
    "01010101010101010101010101010101010101000000000000000101",  # row 43
    "01010101010101010101010101010101010101000000000000000101",  # row 44
    "01000000000000000001010101010101010101000000000000000101",  # row 45
    "01000000000000000001010000000000000101000000000000000101",  # row 46
    "0100000000000000006c6c0000000000006c6c000000000000000101",  # row 47 (hop gaps)
    "0100000000000000006c6c0000000000006c6c000000000000000101",  # row 48
    "0100000000000000006c6c0000000000006c6c000000000000000101",  # row 49
    "0100000000000000006c6c0000000000006c6c000000000000000101",  # row 50
    "0100000000000000006c6c0000000000006c6c000000000000000101",  # row 51
    "01000000000000000001010000000000000101000000000000000101",  # row 52
    "01000000000000000001010101010101010101000000000000000101",  # row 53
    "01090909090909090901010101010101010101010101010101010101",  # row 54
    "01090909090909090909090909090909090101010101010101010101",  # row 55
    "01090909090909090909090909090909090101010101010101010101",  # row 56
    "01010101010101010101010101010101010101010101010101010101",  # row 57
    "01010101010101010101010101010101010101010101010101010101",  # row 58
)

SIDE_DOOR_CHARACTERS = ("0A:09", "0A:0A", "01:39", "15:0A", "15:0B")


def _snes_to_pc(address: int) -> int:
    bank = (address >> 16) & 0x7F
    offset = address & 0x7FFF
    return (bank << 15) | offset


def _pc_to_lorom(pc_address: int, fastrom: bool = True) -> int:
    if pc_address < 0 or pc_address >= 0x3F0000:
        raise ValueError(f"PC address 0x{pc_address:06X} is outside mapped <$7E LoROM")
    bank = (pc_address // 0x8000) | (0x80 if fastrom else 0x00)
    return (bank << 16) | 0x8000 | (pc_address & 0x7FFF)


def _read_u16(buf: bytes | bytearray, pc: int) -> int:
    return int.from_bytes(buf[pc : pc + 2], "little")


def _read_u24(buf: bytes | bytearray, pc: int) -> int:
    return int.from_bytes(buf[pc : pc + 3], "little")


def _write_u16(buf: bytearray, pc: int, val: int) -> None:
    buf[pc : pc + 2] = int(val).to_bytes(2, "little")


def _write_u24(buf: bytearray, pc: int, val: int) -> None:
    buf[pc : pc + 3] = int(val).to_bytes(3, "little")


def build_f7_collision_tiles() -> list[list[int]]:
    """Return sorted [tile_index, collision_value] entries for Room $F7."""
    tiles: list[list[int]] = []
    for dr, row_hex in enumerate(F7_COLLISION_ROWS):
        row = F7_COLLISION_START_ROW + dr
        row_bytes = bytes.fromhex(row_hex)
        if len(row_bytes) != 28:
            raise ValueError(f"Row {row} width mismatch: {len(row_bytes)}")
        for dc, val in enumerate(row_bytes):
            tiles.append([row * 64 + (F7_COLLISION_START_COL + dc), val])
    return tiles


def build_f7_collision_blob() -> bytes:
    """Encode the single 28x25 rectangle binary custom-collision stream (706 bytes)."""
    start_offset = F7_COLLISION_START_ROW * 64 + F7_COLLISION_START_COL
    out = bytearray()
    out += start_offset.to_bytes(2, "little")
    out += bytes((28, len(F7_COLLISION_ROWS)))
    for row_hex in F7_COLLISION_ROWS:
        out += bytes.fromhex(row_hex)
    out += b"\xff\xff"
    return bytes(out)


def build_staged_collision_json_bytes(base_json_path: Path = DEFAULT_COLLISION_SOURCE) -> bytes:
    """Merge Room 0xF7 collision tiles into a standalone staged custom-collision JSON."""
    data = json.loads(base_json_path.read_text(encoding="utf-8"))
    rooms = [entry for entry in data["rooms"] if entry["room_id"] != "0xF7"]
    rooms.append({"room_id": "0xF7", "tiles": build_f7_collision_tiles()})
    rooms.sort(key=lambda entry: int(entry["room_id"], 16))
    payload = {"version": data["version"], "rooms": rooms}
    return json.dumps(payload, ensure_ascii=True, indent=2, sort_keys=True).encode("ascii")


def _apply_side_door_art(rom: bytearray, gfx_pc: int) -> dict[str, Any]:
    if str(GENERATE_DIR) not in sys.path:
        sys.path.insert(0, str(GENERATE_DIR))
    import lz2
    import sheet_codec as codec
    import sheet_table as sheets

    target_sheets = (0x0A, 0x01, 0x15)
    grids: dict[int, list[list[int]]] = {}
    for sheet in target_sheets:
        data, _ = sheets.decomp(rom, sheets.ptr(rom, sheet))
        if len(data) != 0x600:
            raise ValueError(f"Sheet 0x{sheet:02X} decompressed to {len(data)} B, expected 0x600")
        grids[sheet] = codec.sheet_to_grid(data)

    def tile(grid: list[list[int]], index: int) -> list[list[int]]:
        x, y = (index % 16) * 8, (index // 16) * 8
        return [row[x : x + 8] for row in grid[y : y + 8]]

    outer_wall = tile(grids[0x01], 0x03)
    inner_wall = tile(grids[0x01], 0x31)
    lintel = tile(grids[0x15], 0x10)
    lintel_inner = tile(grids[0x15], 0x16)

    outer_cap = [lintel[y][:] if y < 4 else outer_wall[y][:] for y in range(8)]
    for y, row in enumerate(outer_cap):
        inset = (2, 2, 2, 3, 3, 4, 4, 4)[y]
        row[:inset] = [1] * inset
    outer_reveal = [[1] * 4 + row[4:] for row in outer_wall]
    inner_reveal = [[1] * 2 + row[2:] for row in inner_wall]

    art = {
        (0x0A, 0x09): lintel,
        (0x0A, 0x0A): lintel_inner,
        (0x01, 0x39): inner_reveal,
        (0x15, 0x0A): outer_cap,
        (0x15, 0x0B): outer_reveal,
    }
    for (sheet, index), pixels in art.items():
        x, y = (index % 16) * 8, (index // 16) * 8
        for dy, row in enumerate(pixels):
            grids[sheet][y + dy][x : x + 8] = row

    packed_blobs: list[tuple[int, bytes]] = []
    total_len = 0
    for sheet in target_sheets:
        raw = codec.grid_to_sheet(grids[sheet])
        packed = lz2.compress(raw)
        if lz2.decompress(packed) != (raw, len(packed)):
            raise ValueError(f"LZ2 roundtrip check failed for sheet 0x{sheet:02X}")
        packed_blobs.append((sheet, packed))
        total_len += len(packed)

    end_pc = gfx_pc + total_len
    bank_end = ((gfx_pc // 0x8000) + 1) * 0x8000
    if gfx_pc < 0 or end_pc > bank_end or end_pc > min(len(rom), 0x3F0000):
        raise ValueError(f"Side-door GFX span 0x{gfx_pc:06X}+{total_len} crosses bank/ROM limit")
    if gfx_pc < 0x314000 and end_pc > 0x310000:
        if gfx_pc < DEFAULT_SIDE_DOOR_GFX_PC or end_pc > SIDE_DOOR_GFX_END_PC:
            raise ValueError("Side-door GFX in the Bank $62 low half must fit in $62:9800..$62:A7FF")
    if rom[gfx_pc : gfx_pc + total_len] != bytes(total_len):
        raise ValueError(f"Side-door GFX target 0x{gfx_pc:06X}..0x{gfx_pc+total_len:06X} is not zero-free")

    reloc = sheets.relocated(rom)
    tbl_bank = sheets.pc(sheets.NEW_BANK if reloc else sheets.TBL_BANK)
    tbl_high = sheets.pc(sheets.NEW_HIGH if reloc else sheets.TBL_HIGH)
    tbl_low = sheets.pc(sheets.NEW_LOW if reloc else sheets.TBL_LOW)

    cursor = gfx_pc
    pointers: dict[str, str] = {}
    for sheet, packed in packed_blobs:
        rom[cursor : cursor + len(packed)] = packed
        ptr = _pc_to_lorom(cursor, fastrom=True)
        rom[tbl_bank + sheet] = (ptr >> 16) & 0xFF
        rom[tbl_high + sheet] = (ptr >> 8) & 0xFF
        rom[tbl_low + sheet] = ptr & 0xFF
        pointers[f"0x{sheet:02X}"] = f"0x{ptr:06X}"
        cursor += len(packed)

    return {
        "name": "palace_side_door_art",
        "gfx_pc": f"0x{gfx_pc:06X}",
        "total_bytes": total_len,
        "table_mode": "relocated_bank23" if reloc else "base_bank00",
        "characters": list(SIDE_DOOR_CHARACTERS),
        "sheet_pointers": pointers,
    }


def apply_shrine_origins_edits(
    source_rom: bytes,
    *,
    variant: str = "two-room",
    include_side_door_art: bool = False,
    f7_room_pc: int = DEFAULT_F7_ROOM_PC,
    f7_collision_pc: int = DEFAULT_F7_COLLISION_PC,
    gfx_pc: int = DEFAULT_SIDE_DOOR_GFX_PC,
) -> tuple[bytes, dict[str, Any]]:
    """Apply all Shrine of Origins data edits to a copy of source_rom and return report."""
    if variant not in ROOM_F7_STREAMS:
        raise ValueError(f"Unsupported variant: {variant}")
    if len(source_rom) < 0x200000:
        raise ValueError(f"Unexpected ROM length: {len(source_rom)}")

    rom = bytearray(source_rom)
    patches: list[dict[str, Any]] = []

    # 1. Remove Room $05's Moon Pearl chest entry and compact the chest list.
    hook_pc = CHEST_SIZE_PC - 1
    size_pc = CHEST_SIZE_PC
    if rom[hook_pc] == 0x5C:
        target_snes = _read_u24(rom, hook_pc + 1)
        target_pc = _snes_to_pc(target_snes)
        if target_pc + 2 >= len(rom) or rom[target_pc] != 0xE0:
            raise ValueError(
                f"Unexpected chest lookup hook @ 0x{hook_pc:06X} -> 0x{target_snes:06X}"
            )
        size_pc = target_pc + 1
    elif rom[hook_pc] != 0xE0:
        raise ValueError(f"Unexpected opcode @ 0x{hook_pc:06X}: 0x{rom[hook_pc]:02X}")

    chest_size = _read_u16(rom, size_pc)
    if chest_size != EXPECTED_CHEST_SIZE:
        raise ValueError(f"Unexpected chest table size @ 0x{size_pc:06X}: 0x{chest_size:04X}")
    chest_slice = bytes(rom[CHEST_TABLE_PC : CHEST_TABLE_PC + chest_size])
    records = [chest_slice[i : i + 3] for i in range(0, chest_size, 3)]
    if records.count(PEARL_CHEST_RECORD) != 1:
        raise ValueError("Expected exactly one Room $05 Moon Pearl chest record (05 00 1f)")
    compacted = b"".join(r for r in records if r != PEARL_CHEST_RECORD) + b"\x00\x00\x00"
    rom[CHEST_TABLE_PC : CHEST_TABLE_PC + chest_size] = compacted
    _write_u16(rom, size_pc, chest_size - 3)
    patches.append(
        {
            "name": "chest_table_remove_room05_pearl",
            "pc": f"0x{CHEST_TABLE_PC:06X}",
            "size_pc": f"0x{size_pc:06X}",
            "old_size": chest_size,
            "new_size": chest_size - 3,
        }
    )

    # 2. Room $05 object/door stream cleanup + Minish portal hole marker ($ec,$40,$35).
    r05_obj_ptr = _read_u24(rom, ROOM_OBJ_PTR_TABLE_PC + 0x05 * 3)
    r05_door_ptr = _read_u24(rom, ROOM_DOOR_PTR_TABLE_PC + 0x05 * 3)
    r05_obj_pc = _snes_to_pc(r05_obj_ptr)
    r05_door_pc = _snes_to_pc(r05_door_ptr)
    if r05_obj_pc != 0x0522E6 or r05_door_pc != 0x052390:
        raise ValueError(
            f"Unexpected Room $05 pointers: obj=0x{r05_obj_ptr:06X}, door=0x{r05_door_ptr:06X}"
        )
    if bytes(rom[r05_obj_pc : r05_obj_pc + len(ROOM_05_OBJ_PREIMAGE)]) != ROOM_05_OBJ_PREIMAGE:
        raise ValueError("Room $05 object/door preimage mismatch")
    rom[r05_obj_pc : r05_obj_pc + len(ROOM_05_OBJ_STAGED)] = ROOM_05_OBJ_STAGED
    _write_u24(rom, ROOM_DOOR_PTR_TABLE_PC + 0x05 * 3, r05_door_ptr - 3)
    patches.append(
        {
            "name": "room_05_objects_and_door_ptr",
            "obj_pc": f"0x{r05_obj_pc:06X}",
            "old_door_ptr": f"0x{r05_door_ptr:06X}",
            "new_door_ptr": f"0x{r05_door_ptr - 3:06X}",
        }
    )

    # 3. Room $F7 header and Caretaker Elder ($16) sprite list.
    rF7_hdr_off = _read_u16(rom, ROOM_HEADER_PTR_TABLE_PC + 0xF7 * 2)
    rF7_hdr_pc = ROOM_HEADER_PTR_TABLE_PC + (rF7_hdr_off & 0x7FFF)
    if bytes(rom[rF7_hdr_pc : rF7_hdr_pc + 4]) != ROOM_F7_HEADER_PREFIX_OLD:
        raise ValueError(f"Room $F7 header preimage mismatch @ 0x{rF7_hdr_pc:06X}")
    rom[rF7_hdr_pc : rF7_hdr_pc + 4] = ROOM_F7_HEADER_PREFIX_NEW

    rF7_spr_off = _read_u16(rom, ROOM_SPRITE_PTR_TABLE_PC + 0xF7 * 2)
    rF7_spr_pc = 0x048000 + (rF7_spr_off & 0x7FFF)
    if bytes(rom[rF7_spr_pc : rF7_spr_pc + len(ROOM_F7_SPRITES_OLD)]) != ROOM_F7_SPRITES_OLD:
        raise ValueError(f"Room $F7 sprite preimage mismatch @ 0x{rF7_spr_pc:06X}")
    rom[rF7_spr_pc : rF7_spr_pc + len(ROOM_F7_SPRITES_NEW)] = ROOM_F7_SPRITES_NEW
    patches.append(
        {
            "name": "room_f7_header_and_elder_sprite",
            "header_pc": f"0x{rF7_hdr_pc:06X}",
            "sprite_pc": f"0x{rF7_spr_pc:06X}",
        }
    )

    # 4. Room $F7 object & door stream relocated to verified zero-free Bank $A9 slice.
    f7_spec = ROOM_F7_STREAMS[variant]
    f7_stream: bytes = f7_spec["stream"]
    f7_door_off: int = f7_spec["door_offset"]
    if not (0 <= f7_door_off <= len(f7_stream) - 2):
        raise ValueError(f"Invalid door offset {f7_door_off} for {variant} stream")
    if not (0x148000 <= f7_room_pc < 0x150000 and f7_room_pc + len(f7_stream) <= 0x150000):
        raise ValueError(f"f7_room_pc 0x{f7_room_pc:06X} must fit inside Bank $29/$A9")
    if rom[f7_room_pc : f7_room_pc + len(f7_stream)] != bytes(len(f7_stream)):
        raise ValueError(f"f7_room_pc 0x{f7_room_pc:06X} is not zero-free")
    old_f7_obj_ptr = _read_u24(rom, ROOM_OBJ_PTR_TABLE_PC + 0xF7 * 3)
    old_f7_door_ptr = _read_u24(rom, ROOM_DOOR_PTR_TABLE_PC + 0xF7 * 3)
    if old_f7_obj_ptr != 0x8A8000 or old_f7_door_ptr != 0x8A8006:
        raise ValueError(
            f"Unexpected Room $F7 stock pointers: obj=0x{old_f7_obj_ptr:06X}, door=0x{old_f7_door_ptr:06X}"
        )
    rom[f7_room_pc : f7_room_pc + len(f7_stream)] = f7_stream
    new_f7_obj_ptr = _pc_to_lorom(f7_room_pc, fastrom=True)
    new_f7_door_ptr = _pc_to_lorom(f7_room_pc + f7_door_off, fastrom=True)
    _write_u24(rom, ROOM_OBJ_PTR_TABLE_PC + 0xF7 * 3, new_f7_obj_ptr)
    _write_u24(rom, ROOM_DOOR_PTR_TABLE_PC + 0xF7 * 3, new_f7_door_ptr)
    patches.append(
        {
            "name": f"room_f7_objects_{variant}",
            "pc": f"0x{f7_room_pc:06X}",
            "bytes": len(f7_stream),
            "new_obj_ptr": f"0x{new_f7_obj_ptr:06X}",
            "new_door_ptr": f"0x{new_f7_door_ptr:06X}",
        }
    )

    # 5. Room $F7 custom collision blob + pointer ($25:D400).
    col_blob = build_f7_collision_blob()
    if not (0x128450 <= f7_collision_pc and f7_collision_pc + len(col_blob) <= 0x12E000):
        raise ValueError(f"f7_collision_pc 0x{f7_collision_pc:06X} outside collision bounds")
    old_col_ptr = _read_u24(rom, COLLISION_PTR_TABLE_PC + 0xF7 * 3)
    if old_col_ptr != 0:
        raise ValueError(f"Room $F7 collision pointer already non-zero: 0x{old_col_ptr:06X}")
    if rom[f7_collision_pc : f7_collision_pc + len(col_blob)] != bytes(len(col_blob)):
        raise ValueError(f"f7_collision_pc 0x{f7_collision_pc:06X} is not zero-free")
    rom[f7_collision_pc : f7_collision_pc + len(col_blob)] = col_blob
    new_col_ptr = _pc_to_lorom(f7_collision_pc, fastrom=False)
    _write_u24(rom, COLLISION_PTR_TABLE_PC + 0xF7 * 3, new_col_ptr)
    patches.append(
        {
            "name": "room_f7_custom_collision",
            "pc": f"0x{f7_collision_pc:06X}",
            "bytes": len(col_blob),
            "new_ptr": f"0x{new_col_ptr:06X}",
            "tile_count": 700,
        }
    )

    # 6. Optional 5-tile Palace side-door art compression update.
    if include_side_door_art:
        patches.append(_apply_side_door_art(rom, gfx_pc))

    staged = bytes(rom)
    report: dict[str, Any] = {
        "variant": variant,
        "include_side_door_art": include_side_door_art,
        "source_sha256": hashlib.sha256(source_rom).hexdigest(),
        "staged_sha256": hashlib.sha256(staged).hexdigest(),
        "patch_count": len(patches),
        "patches": patches,
        "custom_collision_tiles": 700,
        "room05_statues_followup": list(ROOM_05_STOCK_STATUES),
    }
    return staged, report


def _validate_stage_dir(stage_dir: Path) -> Path:
    resolved = stage_dir.resolve()
    forbidden_roots = {
        (REPO_ROOT / "Data").resolve(),
        (REPO_ROOT / "Roms").resolve(),
        (REPO_ROOT / "DevBuilds").resolve(),
    }
    for root in forbidden_roots:
        if resolved == root or root in resolved.parents:
            raise ValueError(f"Refusing protected repository directory: {resolved}")
    for part in (*stage_dir.parts, *resolved.parts):
        cf = part.casefold()
        if cf in ("roms", "devbuilds") or cf.endswith(".yazeproj"):
            raise ValueError("Stage destination must be outside Roms, DevBuilds, and .yazeproj bundles")
    return resolved


def _publish_atomic(directory: Path, filename: str, content: bytes) -> Path:
    output = directory / filename
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        scratch = Path(tmp) / filename
        scratch.write_bytes(content)
        try:
            os.link(scratch, output)
        except FileExistsError:
            if output.is_symlink() or not output.is_file() or output.read_bytes() != content:
                raise ValueError(f"Unrelated destination file already exists: {output}")
    return output


def _parse_int(value: str) -> int:
    return int(value, 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, required=True, help="read-only source ROM")
    parser.add_argument(
        "--variant",
        choices=tuple(ROOM_F7_STREAMS),
        default="two-room",
        help="Room $F7 layout variant (default: two-room)",
    )
    parser.add_argument(
        "--include-side-door-art",
        action="store_true",
        help="also stage the 5-tile Palace side-door art sheets ($0A,$01,$15) into $62:9800 ($E2:9800)",
    )
    parser.add_argument("--f7-room-pc", type=_parse_int, default=DEFAULT_F7_ROOM_PC)
    parser.add_argument("--f7-collision-pc", type=_parse_int, default=DEFAULT_F7_COLLISION_PC)
    parser.add_argument("--gfx-pc", type=_parse_int, default=DEFAULT_SIDE_DOOR_GFX_PC)
    parser.add_argument("--json", action="store_true", help="emit JSON summary")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="verify and report without writing files")
    mode.add_argument("--stage-dir", type=Path, help="isolated directory for staged ROM + collision JSON")
    args = parser.parse_args()

    try:
        source_rom = args.rom.read_bytes()
        staged_rom, report = apply_shrine_origins_edits(
            source_rom,
            variant=args.variant,
            include_side_door_art=args.include_side_door_art,
            f7_room_pc=args.f7_room_pc,
            f7_collision_pc=args.f7_collision_pc,
            gfx_pc=args.gfx_pc,
        )
        if args.dry_run:
            report["mode"] = "dry-run"
        else:
            directory = _validate_stage_dir(args.stage_dir)
            directory.mkdir(parents=True, exist_ok=True)
            rom_out = _publish_atomic(directory, f"shrine-origins-{args.variant}.sfc", staged_rom)
            col_out = _publish_atomic(
                directory,
                "shrine-origins-custom-collision.json",
                build_staged_collision_json_bytes(),
            )
            report["mode"] = "staged"
            report["staged_files"] = [str(rom_out), str(col_out)]
            report_out = _publish_atomic(
                directory,
                "shrine-origins-report.json",
                (json.dumps(report, indent=2) + "\n").encode("utf-8"),
            )
            report["staged_files"].append(str(report_out))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{parser.prog}: {exc}\n")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"mode={report['mode']} variant={report['variant']} "
            f"side_door_art={report['include_side_door_art']} "
            f"patches={report['patch_count']} staged_sha256={report['staged_sha256']}"
        )
        if "staged_files" in report:
            for path in report["staged_files"]:
                print(f"  wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
