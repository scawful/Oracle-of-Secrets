#!/usr/bin/env python3
"""Stage 320-room ($000..$13F) + 255-entrance ($00..$FE) data & Wayward NE House.

Reads `--rom` strictly read-only in default `--dry-run` mode, and strictly refuses
to write inside live `.yazeproj` bundles, shared `Roms/`, `DevBuilds/`, or the
main checkout. Intended to stage onto an isolated copy via `--output` or `--apply`.

Layout written / verified:
  - OOSR metadata header at `$0F:FE80` (PC `0x07FE80..0x07FE9F`, 32 B)
  - Extended room message IDs at `$0F:FEA0` (PC `0x07FEA0..0x07FECF`, 24 words)
  - Extended Bank-$09 sprite pointers at `$09:EABC` (`0x04EABC..0x04EAEB`) + empty list `$09:EAEC` (`00 FF`)
    (safely relocating any vanilla `< $0128` lists overlapping `0x04EABC..0x04EAED` into `0x04EAEE..0x04EC87`)
  - Pot-item slot `$13F` terminator at `$01:DDE7` = `$FFFE`
  - Unused ZScream entrance slots `$86..$FE` cleared to safe defaults (`$00` / `$FF` / `$FFFF`), preserving `Ent $85`
  - Entrance `$86` -> Room `$0128` (SW quadrant single-chamber Wayward NE House, Exit `$06D2`)
  - Room `$0128` 14-byte header at `$22:B650` (pointer at `$22:8250`) and 77-byte shell at `$A7:F000` (`$1F:8378`)
  - Overworld Entrance `#63` (`OW $23 (41,12)`, `$1B:BB73 + 63`) repointed from `$40` -> `$86`
  - Preserves Overworld Entrance `#80` -> Entrance `$7C` -> Room `$0102` and Exit `#55` untouched
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROM_SIZE = 0x400000
BASE_ROOM_COUNT = 0x128
EXPANDED_ROOM_COUNT = 0x140
NEW_ROOMS = EXPANDED_ROOM_COUNT - BASE_ROOM_COUNT
ENT_COUNT = 0xFF
ENT_CLEAR_START = 0x86
ENT_CLEAR_END = 0xFE
WAYWARD_NE_ENT = 0x86

DEFAULT_SOURCE_ROM = Path(
    "/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"
)
MAIN_CHECKOUT_ROOT = Path("/Users/scawful/src/hobby/oracle-of-secrets").resolve()

# Metadata header & fixed expanded tables
ZSCREAM_MARKER_PC = 0x07F000
OOSR_META_PC = 0x07FE80
OOSR_MAGIC = b"OOSR"
OOSR_VERSION = 0x0001
SPRITE_PTR_TABLE_PC = 0x04D2B2  # Bank $09 ($09:D2B2), 296 base rooms
EXT_SPR_PTRS_SNES = 0x0009EABC
EXT_SPR_PTRS_PC = 0x04EABC
EXT_SPR_EMPTY_ADDR16 = 0xEAEC
EXT_SPR_EMPTY_PC = 0x04EAEC
EXT_SPR_RELOC_START_PC = 0x04EAEE
EXT_SPR_RELOC_END_PC = 0x04EC88  # Reserved tail before Room $00F7 / guard
EXT_MSG_TBL_SNES = 0x000FFEA0
EXT_MSG_TBL_PC = 0x07FEA0

# Bank $01 pot-item pointer table ($01:DB69, 320 slots before 0x00DDE9)
POT_PTR_TABLE_PC = 0x00DB69
POT_PTR_13F_PC = POT_PTR_TABLE_PC + 0x13F * 2  # 0x00DDE7

# Bank $22 headers & Bank $1F/$A7 object stream for Room $0128
RM128_HDR_PTR_PC = 0x110000 + 0x128 * 2  # 0x110250 ($22:8250)
RM128_HDR_ADDR16 = 0xB650
RM128_HDR_PC = 0x113650  # $22:B650
RM128_HEADER_BYTES = bytes.fromhex("00 05 03 0D 00 00 00 00 00 00 00 00 00 00")

RM128_OBJ_PTR_PC = 0x0F8000 + 0x128 * 3  # 0x0F8378 ($1F:8378)
RM128_OBJ_SNES = 0xA7F000
RM128_OBJ_PC = 0x13F000  # $A7:F000

# Clean single-chamber SW-quadrant Wayward house shell (cloned from Rm $0100 @ $8A:8613
# with the 3 Chest-Hut chests 29 c1 ff / 3d c1 ff / 51 c1 ff removed, 68 B):
# floor/walls, shelf, bar+bottles, teal rug, barrels, walkable south exit door ($61 00 61 12)
WAYWARD_SINGLE_ROOM_SHELL = bytes.fromhex(
    "e3 00 18 90 3e 60 90 3e 08 bc 76 6c bc 77 20 ec "
    "3b 50 ec 3b 20 bf b2 1f bb b3 1f cf b4 1c bf 8d "
    "60 bf 8e fc 5d 21 fd 9d 21 34 91 4f 21 aa 4c 3b "
    "ab fd 4b ab fd 53 ab fd ff ff ff ff f0 ff 61 00 "
    "61 12 ff ff"
)

# ZScream expanded entrance tables ($0F:8000..$0F:A0FF, 256-slot strides)
ENT_ARRAYS: dict[str, tuple[int, int, bytes]] = {
    # field: (base_pc, stride, safe_clear_bytes_per_slot)
    "Room": (0x78000, 2, b"\x00\x00"),
    "ScrollEdge": (0x78200, 8, b"\x00" * 8),
    "XScroll": (0x78A00, 2, b"\x00\x00"),
    "YScroll": (0x78C00, 2, b"\x00\x00"),
    "YPos": (0x78E00, 2, b"\x00\x00"),
    "XPos": (0x79000, 2, b"\x00\x00"),
    "CamY": (0x79200, 2, b"\x00\x00"),
    "CamX": (0x79400, 2, b"\x00\x00"),
    "Blockset": (0x79600, 1, b"\x00"),
    "Floor": (0x79700, 1, b"\x00"),
    "Dungeon": (0x79800, 1, b"\xFF"),
    "Door": (0x79900, 1, b"\x00"),
    "LadderBG": (0x79A00, 1, b"\x00"),
    "Scrolling": (0x79B00, 1, b"\x00"),
    "ScrollQuad": (0x79C00, 1, b"\x00"),
    "Exit": (0x79D00, 2, b"\xFF\xFF"),
    "Music": (0x79F00, 1, b"\x00"),
    "Extra": (0x7A000, 1, b"\x00"),
}

ENT85_SPEC: dict[str, bytes] = {
    "Room": struct.pack("<H", 0x0128),
    "ScrollEdge": bytes([0x25, 0x24, 0x25, 0x25, 0x10, 0x10, 0x10, 0x11]),
    "XScroll": struct.pack("<H", 0x1000),
    "YScroll": struct.pack("<H", 0x2510),
    "YPos": struct.pack("<H", 0x25D8),
    "XPos": struct.pack("<H", 0x1078),
    "CamY": struct.pack("<H", 0x0187),
    "CamX": struct.pack("<H", 0x007F),
    "Blockset": bytes([0x03]),
    "Floor": bytes([0x00]),
    "Dungeon": bytes([0xFF]),
    "Door": bytes([0x01]),
    "LadderBG": bytes([0x00]),
    "Scrolling": bytes([0x00]),
    "ScrollQuad": bytes([0x02]),
    "Exit": struct.pack("<H", 0x06D2),
    "Music": bytes([0xF2]),
    "Extra": bytes([0x00]),
}

# Overworld entrances ($1B:BB73, 129 entries) and Holes/Pits ($1B:B84C, 19 entries)
PIT_EID_PC = 0x0DB84C
PIT_COUNT = 19
OW_ENT_EID_PC = 0x0DBB73
OW_ENT_COUNT = 129
OW_ENT_63_PC = OW_ENT_EID_PC + 63
OW_ENT_80_PC = OW_ENT_EID_PC + 80
OW_ENT_94_PC = OW_ENT_EID_PC + 94
EXIT_ROOM_TABLE_PC = 0x015D8A
EXIT_AREA_TABLE_PC = 0x015E28
EXIT_55_IDX = 0x37


class StagingSafetyError(PermissionError):
    """Raised when a target path touches protected ROMs/projects."""


class StagingInvariantError(ValueError):
    """Raised when ROM invariants or pre-flight free-space checks fail."""


@dataclass
class StageReport:
    source_path: str
    source_sha256: str
    target_path: str | None
    target_sha256: str | None
    applied: bool
    oosr_already_present: bool
    cleared_entrance_slots: int
    ent85_room: str
    wayward_ne_ent: str
    wayward_ne_room: str
    ent63_before: str
    ent63_after: str
    ent7c_room: str
    exit55_room: str
    exit55_area: str
    relocated_bank09_rooms: list[dict[str, str]] = field(default_factory=list)


def check_protected_write_path(target: Path) -> None:
    """Refuse writes to live .yazeproj bundles, shared Roms/, DevBuilds/, or main checkout."""
    resolved = target.expanduser().resolve()
    parts_lower = [part.lower() for part in resolved.parts]
    if any(part.endswith(".yazeproj") for part in parts_lower):
        raise StagingSafetyError(f"Refusing write inside protected .yazeproj path: {resolved}")
    if "roms" in parts_lower or "devbuilds" in parts_lower:
        raise StagingSafetyError(f"Refusing write inside protected Roms/ or DevBuilds/ path: {resolved}")
    try:
        resolved.relative_to(MAIN_CHECKOUT_ROOT)
    except ValueError:
        pass
    else:
        raise StagingSafetyError(f"Refusing write inside main checkout: {resolved}")


def _u16(buf: bytes | bytearray, off: int) -> int:
    return int.from_bytes(buf[off : off + 2], "little")


def _u24(buf: bytes | bytearray, off: int) -> int:
    return int.from_bytes(buf[off : off + 3], "little")


def _read_ent_snapshot(buf: bytes | bytearray, eid: int) -> dict[str, bytes]:
    snap: dict[str, bytes] = {}
    for name, (base, stride, _) in ENT_ARRAYS.items():
        off = base + eid * stride
        snap[name] = bytes(buf[off : off + stride])
    return snap


def _find_preserved_live_entrances(buf: bytes | bytearray) -> dict[int, dict[str, bytes]]:
    """Collect already-staged expanded entrances >= $87 (e.g. $9E -> $0130, $A0 -> $014F)."""
    preserved: dict[int, dict[str, bytes]] = {}
    for eid in range(0x87, ENT_CLEAR_END + 1):
        rm = _u16(buf, 0x78000 + eid * 2)
        if 0x0128 <= rm < 0x0150:
            preserved[eid] = _read_ent_snapshot(buf, eid)
    return preserved


def _build_oosr_header() -> bytes:
    return (
        OOSR_MAGIC
        + struct.pack(
            "<HHIIH",
            OOSR_VERSION,
            EXPANDED_ROOM_COUNT,
            EXT_SPR_PTRS_SNES,
            EXT_MSG_TBL_SNES,
            ENT_COUNT,
        )
        + b"\x00" * 14
    )


def _parse_bank09_sprite_span(buf: bytes | bytearray, ptr16: int) -> tuple[int, int] | None:
    """Return `[pc, end_pc)` for a Bank-$09 room sprite pointer, or None if invalid."""
    if ptr16 < 0x8000:
        return None
    pc = 0x048000 + (ptr16 - 0x8000)
    pos = pc + 1
    while pos < EXT_SPR_RELOC_END_PC:
        if buf[pos] == 0xFF:
            return pc, pos + 1
        if pos + 2 >= EXT_SPR_RELOC_END_PC:
            return None
        pos += 3
    return None


def _find_overlapping_bank09_rooms(buf: bytes | bytearray) -> list[dict[str, object]]:
    """Collect base-room Bank-$09 sprite lists overlapping `$09:EABC..$09:EAED`."""
    by_ptr: dict[int, dict[str, object]] = {}
    for rid in range(BASE_ROOM_COUNT):
        ptr16 = _u16(buf, SPRITE_PTR_TABLE_PC + rid * 2)
        span = _parse_bank09_sprite_span(buf, ptr16)
        if span is None:
            continue
        pc, end_pc = span
        if pc < (EXT_SPR_EMPTY_PC + 2) and end_pc > EXT_SPR_PTRS_PC:
            rec = by_ptr.get(ptr16)
            if rec is None:
                rec = {
                    "old_ptr16": ptr16,
                    "old_pc": pc,
                    "old_end_pc": end_pc,
                    "payload": bytes(buf[pc:end_pc]),
                    "rooms": [],
                }
                by_ptr[ptr16] = rec
            rec["rooms"].append(rid)  # type: ignore[union-attr]
    return sorted(by_ptr.values(), key=lambda r: int(r["old_pc"]))


def validate_preconditions(buf: bytes) -> dict[str, object]:
    """Verify ZScream active marker, zero callers of $86..$FE, free targets, and Eon Abyss touchstone."""
    if len(buf) != ROM_SIZE:
        raise StagingInvariantError(f"Expected 4 MiB ROM (0x{ROM_SIZE:X}), got 0x{len(buf):X}")

    marker = buf[ZSCREAM_MARKER_PC : ZSCREAM_MARKER_PC + 2]
    if marker != b"\x00\x01":
        raise StagingInvariantError(
            f"ZScream expanded entrances inactive at 0x{ZSCREAM_MARKER_PC:06X}: {marker.hex(' ')}"
        )

    preserved_entrances = _find_preserved_live_entrances(buf)

    pit_bad = [
        (i, buf[PIT_EID_PC + i])
        for i in range(PIT_COUNT)
        if buf[PIT_EID_PC + i] >= ENT_CLEAR_START
        and buf[PIT_EID_PC + i] not in preserved_entrances
    ]
    if pit_bad:
        raise StagingInvariantError(f"Hole/pit table references entrances >= $86: {pit_bad}")

    ow_bad = [
        (i, buf[OW_ENT_EID_PC + i])
        for i in range(OW_ENT_COUNT)
        if buf[OW_ENT_EID_PC + i] >= ENT_CLEAR_START
        and i != 63
        and buf[OW_ENT_EID_PC + i] not in preserved_entrances
    ]
    if ow_bad:
        raise StagingInvariantError(f"Overworld entrances reference entrances >= $86: {ow_bad}")

    ent63 = buf[OW_ENT_63_PC]
    if ent63 not in (0x40, WAYWARD_NE_ENT):
        raise StagingInvariantError(
            f"Unexpected OW Ent #63 value: 0x{ent63:02X} (expected 0x40 or 0x{WAYWARD_NE_ENT:02X})"
        )

    ent80 = buf[OW_ENT_80_PC]
    ent68_snap = _read_ent_snapshot(buf, 0x68)
    ent7c_snap = _read_ent_snapshot(buf, 0x7C)
    ent85_snap = _read_ent_snapshot(buf, 0x85)
    ow_ent94 = buf[OW_ENT_94_PC]
    exit55_room = _u16(buf, EXIT_ROOM_TABLE_PC + EXIT_55_IDX * 2)
    exit55_area = buf[EXIT_AREA_TABLE_PC + EXIT_55_IDX]
    if ent80 not in (0x68, 0x7C) or _u16(ent7c_snap["Room"], 0) != 0x0102:
        raise StagingInvariantError(
            f"Eon Abyss touchstone mismatch: OW Ent #80=0x{ent80:02X}, Ent $7C room=0x{_u16(ent7c_snap['Room'], 0):04X}"
        )
    if exit55_room != 0x0102 or exit55_area not in (0x23, 0x5C):
        raise StagingInvariantError(
            f"Exit #55 mismatch: room=0x{exit55_room:04X}, area=0x{exit55_area:02X}"
        )

    oosr_present = buf[OOSR_META_PC : OOSR_META_PC + 4] == OOSR_MAGIC
    if not oosr_present:
        tail_slice = buf[OOSR_META_PC : EXT_MSG_TBL_PC + NEW_ROOMS * 2]
        if any(b != 0xFF for b in tail_slice):
            raise StagingInvariantError(
                f"Expected all-0xFF unused space in 0x{OOSR_META_PC:06X}..0x{EXT_MSG_TBL_PC + NEW_ROOMS * 2 - 1:06X}"
            )
    else:
        if buf[OOSR_META_PC : OOSR_META_PC + 32] != _build_oosr_header():
            raise StagingInvariantError("Existing OOSR metadata header does not match v1 contract")

    spr_slice = buf[EXT_SPR_PTRS_PC : EXT_SPR_EMPTY_PC + 2]
    spr_zero = all(b == 0 for b in spr_slice)
    spr_empty_ok = buf[EXT_SPR_EMPTY_PC : EXT_SPR_EMPTY_PC + 2] == b"\x00\xFF"
    overlapping_b09 = _find_overlapping_bank09_rooms(buf)

    spr_init_needed = False
    if spr_empty_ok and not overlapping_b09 and oosr_present:
        spr_init_needed = False
    elif spr_zero:
        spr_init_needed = True
    elif overlapping_b09:
        covered: set[int] = set()
        for rec in overlapping_b09:
            covered.update(range(int(rec["old_pc"]), int(rec["old_end_pc"])))
        uncovered = [
            pc
            for pc in range(EXT_SPR_PTRS_PC, EXT_SPR_EMPTY_PC + 2)
            if pc not in covered and buf[pc] != 0
        ]
        if uncovered:
            raise StagingInvariantError(
                f"Unowned non-zero bytes in Bank $09 extended sprite region: {[hex(x) for x in uncovered[:8]]}"
            )
        reloc_total = sum(len(bytes(rec["payload"])) for rec in overlapping_b09)
        if EXT_SPR_RELOC_START_PC + reloc_total > EXT_SPR_RELOC_END_PC:
            raise StagingInvariantError(
                f"Insufficient Bank $09 space at 0x{EXT_SPR_RELOC_START_PC:06X} for {reloc_total} B relocation"
            )
        if any(b != 0 for b in buf[EXT_SPR_RELOC_START_PC : EXT_SPR_RELOC_START_PC + reloc_total]):
            raise StagingInvariantError(
                f"Bank $09 relocation target 0x{EXT_SPR_RELOC_START_PC:06X}..0x{EXT_SPR_RELOC_START_PC + reloc_total:06X} is non-zero"
            )
        spr_init_needed = True
    elif spr_empty_ok:
        spr_init_needed = False
    else:
        raise StagingInvariantError(
            f"Unexpected data at Bank $09 extended sprite region 0x{EXT_SPR_PTRS_PC:06X}"
        )

    pot13f = _u16(buf, POT_PTR_13F_PC)
    if pot13f not in (0xFFFF, 0xFFFE):
        raise StagingInvariantError(f"Unexpected pot pointer for Rm $13F: 0x{pot13f:04X}")

    hdr_ptr = _u16(buf, RM128_HDR_PTR_PC)
    if hdr_ptr not in (0x0000, RM128_HDR_ADDR16):
        raise StagingInvariantError(f"Room $0128 header pointer occupied: 0x{hdr_ptr:04X}")
    hdr_bytes = buf[RM128_HDR_PC : RM128_HDR_PC + 14]
    if any(b != 0 for b in hdr_bytes) and hdr_bytes != RM128_HEADER_BYTES:
        raise StagingInvariantError(f"Bank $22 target 0x{RM128_HDR_PC:06X} is already non-zero")

    obj_ptr = _u24(buf, RM128_OBJ_PTR_PC)
    if obj_ptr not in (0x1F878A, 0x1F8780, 0x000000, RM128_OBJ_SNES):
        raise StagingInvariantError(f"Room $0128 object pointer unexpected: 0x{obj_ptr:06X}")
    obj_bytes = buf[RM128_OBJ_PC : RM128_OBJ_PC + len(WAYWARD_SINGLE_ROOM_SHELL)]
    if any(b != 0 for b in obj_bytes) and obj_bytes != WAYWARD_SINGLE_ROOM_SHELL:
        raise StagingInvariantError(f"Bank $A7 target 0x{RM128_OBJ_PC:06X} is already non-zero")

    return {
        "oosr_present": oosr_present,
        "spr_init_needed": spr_init_needed,
        "overlapping_b09": overlapping_b09,
        "preserved_entrances": preserved_entrances,
        "ent63_before": ent63,
        "ent80_before": ent80,
        "ent68_snap": ent68_snap,
        "ent7c_snap": ent7c_snap,
        "ent85_snap": ent85_snap,
        "ow_ent94": ow_ent94,
        "exit55_room": exit55_room,
        "exit55_area": exit55_area,
    }


def apply_staging_bytes(raw: bytes) -> tuple[bytes, dict[str, object]]:
    """Return staged ROM bytes + pre/post metadata without touching disk."""
    pre = validate_preconditions(raw)
    out = bytearray(raw)

    # 1. Fixed OOSR metadata header + extended message ID table (preserve existing custom msg IDs)
    if not pre["oosr_present"]:
        out[OOSR_META_PC : OOSR_META_PC + 32] = _build_oosr_header()
        out[EXT_MSG_TBL_PC : EXT_MSG_TBL_PC + NEW_ROOMS * 2] = b"\x00" * (NEW_ROOMS * 2)

    # 2. Relocate any vanilla Bank-$09 room sprite lists overlapping $09:EABC..$09:EAED, then init OOSR table
    relocated: list[dict[str, str]] = []
    if pre["spr_init_needed"]:
        dest_pc = EXT_SPR_RELOC_START_PC
        for rec in pre["overlapping_b09"]:  # type: ignore[attr-defined]
            payload = bytes(rec["payload"])
            new_ptr16 = 0x8000 + (dest_pc - 0x048000)
            out[dest_pc : dest_pc + len(payload)] = payload
            for rid in rec["rooms"]:
                off = SPRITE_PTR_TABLE_PC + int(rid) * 2
                struct.pack_into("<H", out, off, new_ptr16)
                relocated.append(
                    {
                        "room": f"0x{int(rid):03X}",
                        "old_ptr": f"${int(rec['old_ptr16']):04X}",
                        "new_ptr": f"${new_ptr16:04X}",
                        "bytes": str(len(payload)),
                    }
                )
            dest_pc += len(payload)
        out[EXT_SPR_PTRS_PC : EXT_SPR_EMPTY_PC + 2] = b"\x00" * (EXT_SPR_EMPTY_PC + 2 - EXT_SPR_PTRS_PC)
        ptrs = struct.pack("<H", EXT_SPR_EMPTY_ADDR16) * NEW_ROOMS
        out[EXT_SPR_PTRS_PC : EXT_SPR_EMPTY_PC] = ptrs
        out[EXT_SPR_EMPTY_PC : EXT_SPR_EMPTY_PC + 2] = b"\x00\xFF"
        for rec in pre["overlapping_b09"]:  # type: ignore[attr-defined]
            for rid in rec["rooms"]:
                new_ptr16 = _u16(out, SPRITE_PTR_TABLE_PC + int(rid) * 2)
                span = _parse_bank09_sprite_span(out, new_ptr16)
                assert span is not None
                assert bytes(out[span[0] : span[1]]) == bytes(rec["payload"])

    # 3. Pot-item slot $13F terminator at $01:DDE7 -> $FFFE
    if _u16(out, POT_PTR_13F_PC) == 0xFFFF:
        out[POT_PTR_13F_PC : POT_PTR_13F_PC + 2] = struct.pack("<H", 0xFFFE)

    # 4. Clear unused ZScream entrance slots $86..$FE across all 18 arrays (preserve Ent $85 & staged >=$87)
    preserved_entrances: dict[int, dict[str, bytes]] = pre["preserved_entrances"]  # type: ignore[assignment]
    cleared = 0
    for eid in range(ENT_CLEAR_START, ENT_CLEAR_END + 1):
        if eid in preserved_entrances:
            continue
        cleared += 1
        for base, stride, default in ENT_ARRAYS.values():
            off = base + eid * stride
            out[off : off + stride] = default

    # 5. Populate Entrance $86 -> Room $0128 (Wayward NE House)
    for field_name, val in ENT85_SPEC.items():
        base, stride, _ = ENT_ARRAYS[field_name]
        off = base + WAYWARD_NE_ENT * stride
        out[off : off + stride] = val

    # 6. Populate Room $0128 header ($22:B650) and object stream ($A7:F000)
    out[RM128_HDR_PTR_PC : RM128_HDR_PTR_PC + 2] = struct.pack("<H", RM128_HDR_ADDR16)
    out[RM128_HDR_PC : RM128_HDR_PC + 14] = RM128_HEADER_BYTES
    out[RM128_OBJ_PTR_PC : RM128_OBJ_PTR_PC + 3] = RM128_OBJ_SNES.to_bytes(3, "little")
    out[RM128_OBJ_PC : RM128_OBJ_PC + len(WAYWARD_SINGLE_ROOM_SHELL)] = WAYWARD_SINGLE_ROOM_SHELL

    # 7. Repoint Overworld Entrance #63 (OW $23 (41,12)) from Ent $40 -> Ent $86
    out[OW_ENT_63_PC] = WAYWARD_NE_ENT

    # Post-staging assertions (Eon Abyss, Sick Boy/Maple Dome, Ent $84, & Ent $85 invariants untouched)
    assert out[OW_ENT_80_PC] == pre["ent80_before"]
    assert out[OW_ENT_94_PC] == pre["ow_ent94"]
    assert _read_ent_snapshot(out, 0x68) == pre["ent68_snap"]
    assert _read_ent_snapshot(out, 0x7C) == pre["ent7c_snap"]
    assert _read_ent_snapshot(out, 0x85) == pre["ent85_snap"]
    for eid, snap in preserved_entrances.items():
        assert _read_ent_snapshot(out, eid) == snap
    assert _u16(out, EXIT_ROOM_TABLE_PC + EXIT_55_IDX * 2) == pre["exit55_room"]
    assert out[EXIT_AREA_TABLE_PC + EXIT_55_IDX] == pre["exit55_area"]

    return bytes(out), {
        **pre,
        "cleared_entrance_slots": cleared,
        "relocated_bank09_rooms": relocated,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rom",
        type=Path,
        default=DEFAULT_SOURCE_ROM,
        help="Input ROM (or target ROM if --apply without --output). Default: .yazeproj/rom (read-only).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Safe isolated output path for staged ROM copy (must be outside .yazeproj/Roms/main checkout).",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write staged changes (in-place onto safe --rom, or to --output).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and report staging plan without writing any file.",
    )
    args = parser.parse_args(argv)

    write_requested = (args.apply or args.output is not None) and not args.dry_run
    target_path = args.output if args.output is not None else (args.rom if args.apply else None)

    if write_requested:
        assert target_path is not None
        try:
            check_protected_write_path(target_path)
        except StagingSafetyError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 3

    src_bytes = args.rom.read_bytes()
    src_sha = hashlib.sha256(src_bytes).hexdigest()
    staged_bytes, meta = apply_staging_bytes(src_bytes)

    dst_sha = None
    if write_requested:
        assert target_path is not None
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(staged_bytes)
        dst_sha = hashlib.sha256(staged_bytes).hexdigest()

    report = StageReport(
        source_path=str(args.rom),
        source_sha256=src_sha,
        target_path=str(target_path) if write_requested else None,
        target_sha256=dst_sha,
        applied=write_requested,
        oosr_already_present=bool(meta["oosr_present"]),
        cleared_entrance_slots=int(meta["cleared_entrance_slots"]),
        ent85_room=f"0x{_u16(staged_bytes, 0x78000 + 0x85 * 2):04X}",
        wayward_ne_ent=f"0x{WAYWARD_NE_ENT:02X}",
        wayward_ne_room="0x0128",
        ent63_before=f"0x{int(meta['ent63_before']):02X}",
        ent63_after=f"0x{WAYWARD_NE_ENT:02X}",
        ent7c_room=f"0x{_u16(staged_bytes, 0x78000 + 0x7C * 2):04X}",
        exit55_room=f"0x{_u16(staged_bytes, EXIT_ROOM_TABLE_PC + EXIT_55_IDX * 2):04X}",
        exit55_area=f"0x{staged_bytes[EXIT_AREA_TABLE_PC + EXIT_55_IDX]:02X}",
        relocated_bank09_rooms=list(meta["relocated_bank09_rooms"]),  # type: ignore[arg-type]
    )
    print(json.dumps(report.__dict__, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
