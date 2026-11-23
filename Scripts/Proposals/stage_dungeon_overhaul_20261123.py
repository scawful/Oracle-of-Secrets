#!/usr/bin/env python3
"""Deterministic, dry-run-by-default ROM stager for Phase 2 Dungeon Overhaul.

Stages three verified batches onto an Oracle of Secrets base/OOSR ROM:
  - Batch 2A: Clear all 6 Layer 1 hard invariants (D5 0x0CB, SOP 0x086,
              D3 0x070/0x071, D6 0x0A9, FOS 0x06D, SOC 0x033).
  - Batch 2B: In-place rework of D2 Tail Palace (6->3 Small Key barriers,
              8->5 Small Key sources via Bank $5C pot swaps, floor widening on
              0x01E, positive escalation slope, Toad/Swamp signature roster),
              while strictly preserving DECIDED anchors ($0DE, $05E, $08E/$08F,
              $07F, $02E).
  - Batch 2C: SOP/SOC/SOW Shrine trims + game-wide enemy de-bloat &
              deployment of all 14 custom combat enemies (keeping D4 0x006
              Arrghus swarm and D5 0xEF furniture intact, and preserving every
              sprite key_drop != 0 across the ROM).

Expects an OOSR-staged base ROM (e.g. `step0_oosr_base.sfc`). Dry-run by default.
Pass `--apply --output <out.sfc>` to materialize a staged ROM.
Refuses to write inside live `.yazeproj/rom`, `Roms/`, or `DevBuilds/` paths.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import struct
import sys
from typing import Any

PROPOSALS_DIR = Path(__file__).resolve().parent
if str(PROPOSALS_DIR) not in sys.path:
    sys.path.insert(0, str(PROPOSALS_DIR))

import stage_expanded_rooms_and_ent85 as oosr_stager  # noqa: E402

HEADER_PTR_TABLE_PC = 0x110000  # Bank $22 ($22:8000)
OBJ_PTR_TABLE_PC = 0x0F8000     # Bank $1F ($1F:8000)
SPRITE_PTR_TABLE_PC = 0x04D2B2  # Bank $09 ($09:D2B2)
OOSR_SPRITE_PTRS_PC = 0x04EABC  # 24 entries for 0x128..0x13F
OOSR_SPRITE_GUARD_START_PC = 0x04EABC
OOSR_SPRITE_GUARD_END_PC = 0x04EAEE  # includes 2B empty list @ $09:EAEC
BANK09_DATA_START_PC = 0x04D502
BANK09_DATA_END_PC = 0x04EC88        # keep tail 0x04EC88..0x04EC9F untouched
BANK29_ALLOC_START_PC = 0x14B840     # after 0x096 stream end (0x14B834)
BANK29_ALLOC_END_PC = 0x14FD2F       # before 0x09C @ 0x14FD2F
POT_PTR_TABLE_PC = 0x00DB69          # Bank $01 pot ptr table -> Bank $5C data
POT_DATA_BANK_PC = 0x2E0000          # Bank $5C base PC

OOSR_META_PC = 0x07FE80

DIR_CODE = {"North": 0, "South": 1, "West": 2, "East": 3}

FORBIDDEN_OUTPUT_TOKENS = (
    ".yazeproj/rom",
    "/Roms/",
    "/DevBuilds/",
    "base_3a44df47",
)


def snes_to_pc(snes: int) -> int:
    bank = (snes >> 16) & 0x7F
    addr = snes & 0xFFFF
    if addr < 0x8000:
        raise ValueError(f"Non-LoROM address 0x{snes:06X}")
    return bank * 0x8000 + (addr - 0x8000)


def pc_to_snes(pc: int, *, fastrom: bool = True) -> int:
    bank = pc // 0x8000
    addr = 0x8000 + (pc % 0x8000)
    if fastrom:
        bank |= 0x80
    return (bank << 16) | addr


def _assert_safe_output_path(path: Path) -> None:
    resolved = str(path.resolve())
    norm = resolved.replace("\\", "/")
    for tok in FORBIDDEN_OUTPUT_TOKENS:
        if tok in norm:
            raise ValueError(
                f"Refusing to write to protected path containing {tok!r}: {path}"
            )


def encode_type1_object(oid: int, x: int, y: int, size: int) -> bytes:
    """Encode ALTTP Type-1 room object (0x000..0x0FF)."""
    assert 0 <= oid <= 0xFF
    assert 0 <= x < 64 and 0 <= y < 64 and 0 <= size < 16
    b0 = ((x & 0x3F) << 2) | ((size >> 2) & 0x03)
    b1 = ((y & 0x3F) << 2) | (size & 0x03)
    return bytes((b0, b1, oid & 0xFF))


def encode_type3_object(oid: int, x: int, y: int) -> bytes:
    """Encode ALTTP Type-3 room object (0xF80..0xFFF)."""
    assert 0xF80 <= oid <= 0xFFF
    assert 0 <= x < 64 and 0 <= y < 64
    t = oid - 0xF80
    b0 = ((x & 0x3F) << 2) | (t & 0x03)
    b1 = ((y & 0x3F) << 2) | ((t >> 2) & 0x03)
    b2 = 0xF8 | ((t >> 4) & 0x07)
    return bytes((b0, b1, b2))


def decode_object_triple(rec: bytes) -> tuple[int, int, int]:
    """Return `(oid, x, y)` for a 3-byte Type 1/2/3 object."""
    b0, b1, b2 = rec[0], rec[1], rec[2]
    if b2 >= 0xF8:
        oid = 0xF80 | ((b2 & 0x07) << 4) | ((b1 & 0x03) << 2) | (b0 & 0x03)
        return oid, b0 >> 2, b1 >> 2
    if b0 >= 0xFC:
        oid = 0x100 + (b2 & 0x3F)
        x = ((b0 & 0x03) << 4) | ((b1 >> 4) & 0x0F)
        y = ((b1 & 0x0F) << 2) | ((b2 >> 6) & 0x03)
        return oid, x, y
    return b2, b0 >> 2, b1 >> 2


def parse_room_object_stream(buf: bytearray, rid: int) -> dict[str, Any]:
    """Parse room object stream into raw header, layers 0..2 triples, and doors."""
    ptr_off = OBJ_PTR_TABLE_PC + rid * 3
    snes = buf[ptr_off] | (buf[ptr_off + 1] << 8) | (buf[ptr_off + 2] << 16)
    pc = snes_to_pc(snes)
    header_bytes = bytes(buf[pc : pc + 2])
    pos = pc + 2
    layers: list[list[bytes]] = [[], [], []]
    doors: list[tuple[int, int]] = []
    door_pcs: list[int] = []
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
                door_pcs.append(pos)
                doors.append((buf[pos], buf[pos + 1]))
                pos += 2
            continue
        layers[layer].append(bytes(buf[pos : pos + 3]))
        pos += 3
    if layer != 3:
        raise ValueError(f"Room 0x{rid:03X} object stream failed to terminate 3 layers")
    return {
        "pc": pc,
        "end_pc": pos,
        "header_bytes": header_bytes,
        "layers": layers,
        "doors": doors,
        "door_pcs": door_pcs,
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


def set_room_tags_cas(
    buf: bytearray,
    rid: int,
    *,
    tag1: int | None = None,
    expect_tag1: int | None = None,
    tag2: int | None = None,
    expect_tag2: int | None = None,
) -> dict[str, int]:
    """Update Bank $22 room header tag1 (+5) / tag2 (+6) with CAS checks."""
    hdr_ptr = struct.unpack_from("<H", buf, HEADER_PTR_TABLE_PC + rid * 2)[0]
    hdr_pc = HEADER_PTR_TABLE_PC + (hdr_ptr - 0x8000)
    cur_t1 = buf[hdr_pc + 5]
    cur_t2 = buf[hdr_pc + 6]
    if expect_tag1 is not None and cur_t1 != expect_tag1:
        raise ValueError(
            f"Room 0x{rid:03X} tag1 CAS mismatch: expected 0x{expect_tag1:02X}, got 0x{cur_t1:02X}"
        )
    if expect_tag2 is not None and cur_t2 != expect_tag2:
        raise ValueError(
            f"Room 0x{rid:03X} tag2 CAS mismatch: expected 0x{expect_tag2:02X}, got 0x{cur_t2:02X}"
        )
    if tag1 is not None:
        buf[hdr_pc + 5] = tag1 & 0xFF
    if tag2 is not None:
        buf[hdr_pc + 6] = tag2 & 0xFF
    return {"old_tag1": cur_t1, "old_tag2": cur_t2, "new_tag1": buf[hdr_pc + 5], "new_tag2": buf[hdr_pc + 6]}


def set_door_type_cas(
    buf: bytearray,
    rid: int,
    *,
    direction: str,
    position: int,
    expect_type: int,
    new_type: int,
) -> dict[str, Any]:
    """Update one door's type byte in place with CAS verification."""
    parsed = parse_room_object_stream(buf, rid)
    want_pb = ((position & 0x0F) << 4) | DIR_CODE[direction]
    for (pb, tb), dpc in zip(parsed["doors"], parsed["door_pcs"]):
        if pb == want_pb:
            if tb != expect_type:
                raise ValueError(
                    f"Room 0x{rid:03X} door {direction}@{position} CAS mismatch: "
                    f"expected 0x{expect_type:02X}, got 0x{tb:02X}"
                )
            buf[dpc + 1] = new_type & 0xFF
            return {"room": f"0x{rid:03X}", "direction": direction, "position": position, "old": expect_type, "new": new_type}
    raise ValueError(f"Room 0x{rid:03X} missing door {direction}@{position}")


def set_pot_item_cas(
    buf: bytearray,
    rid: int,
    *,
    index: int,
    expect_pos: int,
    expect_item: int,
    new_item: int,
) -> dict[str, Any]:
    """Update one Bank $5C pot item byte in place with CAS verification."""
    ptr = struct.unpack_from("<H", buf, POT_PTR_TABLE_PC + rid * 2)[0]
    pc = POT_DATA_BANK_PC + (ptr - 0x8000) + index * 3
    cur_pos = struct.unpack_from("<H", buf, pc)[0]
    cur_item = buf[pc + 2]
    if cur_pos != expect_pos or cur_item != expect_item:
        raise ValueError(
            f"Room 0x{rid:03X} pot idx {index} CAS mismatch: "
            f"expected (0x{expect_pos:04X}, 0x{expect_item:02X}), got (0x{cur_pos:04X}, 0x{cur_item:02X})"
        )
    buf[pc + 2] = new_item & 0xFF
    return {"room": f"0x{rid:03X}", "index": index, "pos": f"0x{cur_pos:04X}", "old": f"0x{cur_item:02X}", "new": f"0x{new_item:02X}"}


@dataclass(frozen=True)
class SpriteEntry:
    x: int
    y: int
    sprite_id: int
    subtype: int = 0
    layer: int = 0
    key_drop: int = 0  # 0=none, 1=small ($FE), 2=big ($FD)


def parse_sprite_list(buf: bytearray, ptr16: int) -> tuple[int, list[SpriteEntry], int]:
    """Decode a Bank $09 sprite list returning `(sort_byte, entries, end_pc)`."""
    pc = 0x048000 + (ptr16 - 0x8000)
    sort_byte = buf[pc]
    pos = pc + 1
    entries: list[SpriteEntry] = []
    while pos < len(buf):
        b0 = buf[pos]
        if b0 == 0xFF:
            return sort_byte, entries, pos + 1
        if pos + 2 >= len(buf):
            raise ValueError(f"Unterminated sprite list at 0x{pc:06X}")
        b1, b2 = buf[pos + 1], buf[pos + 2]
        if b0 in (0xFE, 0xFD) and b2 == 0xE4:
            if not entries:
                raise ValueError(f"Orphan key_drop marker at 0x{pos:06X}")
            last = entries[-1]
            entries[-1] = SpriteEntry(
                x=last.x,
                y=last.y,
                sprite_id=last.sprite_id,
                subtype=last.subtype,
                layer=last.layer,
                key_drop=(1 if b0 == 0xFE else 2),
            )
            pos += 3
            continue
        layer = (b0 >> 7) & 0x01
        y = b0 & 0x1F
        sub_hi = (b0 >> 5) & 0x03
        x = b1 & 0x1F
        sub_lo = (b1 >> 5) & 0x07
        subtype = (sub_hi << 3) | sub_lo
        entries.append(SpriteEntry(x=x, y=y, sprite_id=b2, subtype=subtype, layer=layer, key_drop=0))
        pos += 3
    raise ValueError(f"Sprite list at 0x{pc:06X} reached EOF without 0xFF")


def encode_sprite_list(sort_byte: int, entries: list[SpriteEntry]) -> bytes:
    out = bytearray([sort_byte & 0xFF])
    for sp in entries:
        sub_hi = (sp.subtype >> 3) & 0x03
        sub_lo = sp.subtype & 0x07
        b0 = ((sp.layer & 0x01) << 7) | (sub_hi << 5) | (sp.y & 0x1F)
        b1 = (sub_lo << 5) | (sp.x & 0x1F)
        out.extend((b0, b1, sp.sprite_id & 0xFF))
        if sp.key_drop == 1:
            out.extend((0xFE, 0x00, 0xE4))
        elif sp.key_drop == 2:
            out.extend((0xFD, 0x00, 0xE4))
    out.append(0xFF)
    return bytes(out)


class Bank09SpriteAllocator:
    """Safe Bank $09 sprite allocator respecting shared pointers and OOSR guards."""

    def __init__(self, buf: bytearray) -> None:
        self.buf = buf
        self.ptr_to_rooms: dict[int, list[int]] = defaultdict(list)
        self.occupied: list[tuple[int, int, int]] = []
        for rid in range(296):
            p = struct.unpack_from("<H", buf, SPRITE_PTR_TABLE_PC + rid * 2)[0]
            self.ptr_to_rooms[p].append(rid)
        if buf[OOSR_META_PC : OOSR_META_PC + 4] == b"OOSR":
            for i in range(24):
                p = struct.unpack_from("<H", buf, OOSR_SPRITE_PTRS_PC + i * 2)[0]
                self.ptr_to_rooms[p].append(0x128 + i)
        self._rebuild_occupied()

    def _rebuild_occupied(self) -> None:
        occ: list[tuple[int, int]] = []
        for p, rids in sorted(self.ptr_to_rooms.items()):
            if not rids:
                continue
            pc = 0x048000 + (p - 0x8000)
            _, _, end_pc = parse_sprite_list(self.buf, p)
            occ.append((pc, end_pc))
        # Guard OOSR metadata / ptr table ($09:EABC..$09:EAEE)
        occ.append((OOSR_SPRITE_GUARD_START_PC, OOSR_SPRITE_GUARD_END_PC))
        self.occupied_spans = sorted(occ)

    def _free_gaps(self) -> list[tuple[int, int]]:
        gaps: list[tuple[int, int]] = []
        cur = BANK09_DATA_START_PC
        for s, e in self.occupied_spans:
            if s > cur and cur < BANK09_DATA_END_PC:
                end_g = min(s, BANK09_DATA_END_PC)
                if end_g > cur:
                    gaps.append((cur, end_g))
            cur = max(cur, e)
        if cur < BANK09_DATA_END_PC:
            gaps.append((cur, BANK09_DATA_END_PC))
        return gaps

    def _set_room_ptr(self, rid: int, new_ptr16: int) -> None:
        if rid < 296:
            struct.pack_into("<H", self.buf, SPRITE_PTR_TABLE_PC + rid * 2, new_ptr16)
        else:
            idx = rid - 0x128
            struct.pack_into("<H", self.buf, OOSR_SPRITE_PTRS_PC + idx * 2, new_ptr16)

    def write_room_sprites(self, rid: int, sort_byte: int, entries: list[SpriteEntry]) -> dict[str, Any]:
        payload = encode_sprite_list(sort_byte, entries)
        old_ptr = (
            struct.unpack_from("<H", self.buf, SPRITE_PTR_TABLE_PC + rid * 2)[0]
            if rid < 296
            else struct.unpack_from("<H", self.buf, OOSR_SPRITE_PTRS_PC + (rid - 0x128) * 2)[0]
        )
        old_pc = 0x048000 + (old_ptr - 0x8000)
        _, _, old_end = parse_sprite_list(self.buf, old_ptr)
        old_size = old_end - old_pc
        sharers = [r for r in self.ptr_to_rooms[old_ptr] if r != rid]

        # Unique (non-shared) list that fits in place -> update and zero freed tail
        if not sharers and len(payload) <= old_size and not (
            old_pc < OOSR_SPRITE_GUARD_END_PC and old_end > OOSR_SPRITE_GUARD_START_PC
        ):
            self.buf[old_pc : old_pc + len(payload)] = payload
            if len(payload) < old_size:
                self.buf[old_pc + len(payload) : old_end] = b"\x00" * (old_size - len(payload))
            self._rebuild_occupied()
            return {"room": f"0x{rid:03X}", "mode": "in_place", "ptr": f"${old_ptr:04X}", "bytes": len(payload), "freed": old_size - len(payload)}

        # Shared or growing -> detach room cleanly before allocating
        if rid in self.ptr_to_rooms[old_ptr]:
            self.ptr_to_rooms[old_ptr].remove(rid)
        if not sharers and not (old_pc < OOSR_SPRITE_GUARD_END_PC and old_end > OOSR_SPRITE_GUARD_START_PC):
            # Reclaim old unshared buffer right away!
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


class Bank29ObjectAllocator:
    """Copy-on-write allocator in Bank $29 (0x14B840..0x14FD2F)."""

    def __init__(self, buf: bytearray) -> None:
        self.buf = buf
        self.cursor = BANK29_ALLOC_START_PC

    def write_stream(self, rid: int, parsed: dict[str, Any]) -> dict[str, Any]:
        blob = serialize_room_object_stream(parsed)
        if self.cursor + len(blob) > BANK29_ALLOC_END_PC:
            raise RuntimeError(f"Bank $29 overflow writing room 0x{rid:03X} ({len(blob)} B)")
        pc = self.cursor
        self.buf[pc : pc + len(blob)] = blob
        self.cursor += len(blob)
        snes = pc_to_snes(pc, fastrom=True)
        off = OBJ_PTR_TABLE_PC + rid * 3
        self.buf[off] = snes & 0xFF
        self.buf[off + 1] = (snes >> 8) & 0xFF
        self.buf[off + 2] = (snes >> 16) & 0xFF
        return {"room": f"0x{rid:03X}", "snes": f"${snes:06X}", "pc": f"0x{pc:06X}", "bytes": len(blob)}


# ---------------------------------------------------------------------------
# Phase 2 Replacement Roster Definitions
# Grounded on verified walkable coordinates from compiled_master.sfc.
# Format per room: list of (sprite_id, x, y, subtype, layer, key_drop)
# ---------------------------------------------------------------------------

def _sp(sid: int, x: int, y: int, *, sub: int = 0, layer: int = 0, kd: int = 0) -> SpriteEntry:
    return SpriteEntry(x=x, y=y, sprite_id=sid, subtype=sub, layer=layer, key_drop=kd)


def _pts(coords: list[tuple[int, int]], specs: list[tuple[int, int] | tuple[int, int, int]]) -> list[SpriteEntry]:
    out: list[SpriteEntry] = []
    for idx, spec in enumerate(specs):
        x, y = coords[idx % len(coords)]
        if len(spec) == 2:
            sid, kd = spec
            out.append(_sp(sid, x, y, kd=kd))
        else:
            sid, kd, sub = spec
            out.append(_sp(sid, x, y, kd=kd, sub=sub))
    return out


def _select_spread_coords(
    orig_entries: list[SpriteEntry],
    kept_entries: list[SpriteEntry],
    fallback_pts: list[tuple[int, int]],
    count: int,
    *,
    forbid_fn=None,
    seed_pts: tuple[tuple[int, int], ...] = (),
) -> list[tuple[int, int]]:
    """Select `count` quadrant-spread `(x, y)` positions via greedy farthest-point sampling."""
    if count <= 0:
        return []
    kept_pts = {(e.x, e.y) for e in kept_entries}

    def _valid(pt: tuple[int, int]) -> bool:
        x, y = pt
        if not (4 <= x <= 27 and 4 <= y <= 27):
            return False
        if (x, y) in kept_pts:
            return False
        if forbid_fn is not None and forbid_fn(x, y):
            return False
        return True

    orig_coords: list[tuple[int, int]] = []
    for e in orig_entries:
        if e in kept_entries:
            continue
        pt = (e.x, e.y)
        if _valid(pt) and pt not in orig_coords:
            orig_coords.append(pt)

    fb_coords: list[tuple[int, int]] = []
    for pt in fallback_pts:
        if _valid(pt) and pt not in fb_coords:
            fb_coords.append(pt)

    use_orig_only = False
    if len(orig_coords) >= count:
        xs = [x for x, _ in orig_coords]
        ys = [y for _, y in orig_coords]
        if (max(xs) - min(xs)) >= 10 and (max(ys) - min(ys)) >= 8:
            use_orig_only = True

    pool: list[tuple[int, int]] = list(orig_coords)
    if not use_orig_only:
        for pt in fb_coords:
            if pt not in pool:
                pool.append(pt)
    if not pool:
        pool = list(fallback_pts) or [(16, 16)]

    selected: list[tuple[int, int]] = []
    anchors = list(kept_pts)
    for pt in seed_pts:
        if len(selected) >= count:
            break
        if _valid(pt) and pt not in selected:
            selected.append(pt)

    if not selected:
        if anchors:
            first = max(
                pool,
                key=lambda p: (min((p[0] - a[0]) ** 2 + (p[1] - a[1]) ** 2 for a in anchors), -p[0], -p[1]),
            )
        else:
            cx = sum(p[0] for p in pool) / len(pool)
            cy = sum(p[1] for p in pool) / len(pool)
            first = max(
                pool,
                key=lambda p: ((p[0] - cx) ** 2 + (p[1] - cy) ** 2, -p[0], -p[1]),
            )
        selected.append(first)
    ref = list(anchors) + selected
    while len(selected) < count:
        remaining = [p for p in pool if p not in selected]
        if not remaining:
            selected.append(pool[len(selected) % len(pool)])
            continue
        nxt = max(
            remaining,
            key=lambda p: (min((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 for q in ref), -p[0], -p[1]),
        )
        selected.append(nxt)
        ref.append(nxt)
    return selected


# Safe walkable quadrant anchor coords per room (tile16 units 4..27; verified walkable on compiled ROM)
SAFE_PTS: dict[int, list[tuple[int, int]]] = {
    0x00A: [(4, 5), (25, 16), (5, 24), (16, 7), (26, 5), (11, 16), (5, 12), (12, 23), (18, 16), (21, 9), (8, 20), (6, 16)],
    0x00B: [(6, 7), (27, 24), (27, 6), (4, 21), (15, 16), (24, 14), (19, 7), (19, 24), (8, 14), (12, 9), (24, 19), (23, 8)],
    0x00C: [(4, 7), (27, 24), (9, 24), (21, 8), (15, 16), (19, 24), (11, 9), (23, 18), (27, 12), (4, 19), (9, 18), (16, 7)],
    0x00E: [(6, 5), (27, 12), (12, 24), (6, 16), (18, 16), (12, 11), (24, 5), (12, 5), (11, 16), (23, 16), (4, 12), (4, 20)],
    0x017: [(12, 14), (27, 24), (23, 11), (6, 22), (17, 10), (23, 20), (9, 18), (16, 14), (25, 14), (20, 11), (18, 8), (11, 18)],
    0x01A: [(6, 5), (27, 24), (4, 24), (24, 7), (15, 18), (15, 7), (6, 16), (11, 24), (19, 12), (27, 12), (22, 23), (20, 18)],
    0x01B: [(6, 7), (27, 24), (9, 24), (18, 16), (12, 11), (25, 16), (4, 20), (22, 21), (7, 13), (12, 6), (12, 20), (4, 24)],
    0x01E: [(4, 7), (27, 24), (24, 5), (9, 24), (15, 9), (25, 15), (19, 23), (6, 17), (4, 22), (22, 10), (27, 9), (27, 19)],
    0x02A: [(6, 6), (24, 24), (27, 5), (13, 17), (16, 7), (24, 14), (6, 14), (20, 19), (11, 10), (21, 5), (26, 19), (19, 11)],
    0x02B: [(4, 7), (27, 24), (21, 5), (11, 21), (20, 16), (13, 9), (19, 23), (14, 15), (6, 18), (25, 13), (27, 19), (11, 5)],
    0x02E: [(4, 7), (27, 24), (5, 24), (16, 16), (25, 16), (6, 16), (12, 8), (19, 24), (12, 22), (11, 16), (23, 21), (4, 12)],
    0x032: [(6, 10), (22, 24), (25, 5), (7, 24), (16, 14), (25, 15), (14, 22), (7, 17), (14, 10), (20, 16), (18, 10), (22, 20)],
    0x033: [(7, 6), (27, 24), (8, 24), (24, 5), (16, 14), (25, 14), (14, 7), (8, 17), (4, 11), (10, 11), (19, 9), (17, 19)],
    0x034: [(16, 16), (27, 24), (25, 16), (19, 24), (20, 20), (20, 16), (23, 24), (27, 20), (18, 16), (19, 22), (21, 24), (22, 16)],
    0x035: [(4, 7), (24, 24), (23, 5), (7, 24), (10, 15), (11, 8), (20, 11), (4, 19), (12, 24), (27, 7), (9, 19), (6, 15)],
    0x03D: [(5, 7), (27, 24), (27, 5), (9, 24), (17, 13), (18, 22), (6, 16), (25, 15), (12, 5), (20, 6), (13, 18), (10, 11)],
    0x03E: [(5, 7), (27, 24), (27, 6), (9, 24), (18, 16), (17, 7), (9, 15), (19, 24), (25, 16), (4, 20), (11, 7), (22, 10)],
    0x03F: [(6, 7), (27, 20), (4, 24), (15, 16), (19, 24), (6, 16), (12, 10), (22, 16), (9, 21), (11, 5), (4, 11), (8, 12)],
    0x043: [(6, 5), (27, 23), (6, 24), (25, 5), (16, 20), (12, 11), (6, 16), (24, 16), (19, 9), (7, 10), (24, 10), (12, 7)],
    0x04A: [(6, 7), (27, 24), (27, 7), (12, 24), (16, 13), (4, 19), (19, 5), (19, 20), (23, 14), (9, 13), (12, 18), (14, 7)],
    0x04B: [(6, 7), (27, 23), (24, 5), (12, 20), (21, 16), (4, 20), (27, 12), (20, 23), (19, 9), (12, 9), (7, 12), (15, 16)],
    0x04E: [(6, 10), (27, 24), (25, 7), (8, 24), (17, 16), (16, 7), (19, 24), (25, 16), (7, 17), (14, 21), (20, 11), (12, 14)],
    0x04F: [(8, 7), (26, 24), (4, 24), (23, 5), (16, 17), (7, 16), (25, 16), (12, 24), (17, 10), (21, 21), (4, 11), (11, 12)],
    0x053: [(9, 9), (23, 16), (19, 7), (15, 20), (8, 16), (17, 15), (13, 7), (12, 15), (22, 9), (20, 15), (15, 17), (11, 8)],
    0x057: [(6, 8), (23, 24), (27, 5), (4, 24), (16, 14), (25, 15), (8, 16), (19, 6), (12, 6), (23, 10), (9, 24), (11, 12)],
    0x058: [(6, 8), (27, 24), (24, 5), (4, 24), (16, 16), (25, 16), (7, 16), (12, 23), (20, 22), (19, 10), (12, 11), (27, 10)],
    0x05B: [(7, 7), (25, 24), (25, 6), (22, 15), (12, 13), (19, 5), (23, 10), (23, 20), (8, 11), (25, 17), (22, 23), (22, 6)],
    0x05F: [(6, 6), (27, 24), (4, 24), (24, 8), (14, 16), (15, 7), (25, 16), (6, 16), (12, 24), (19, 24), (8, 11), (19, 16)],
    0x063: [(10, 6), (18, 21), (21, 5), (11, 15), (18, 12), (22, 17), (13, 20), (12, 11), (20, 15), (10, 17), (12, 5), (16, 20)],
    0x065: [(6, 7), (27, 24), (25, 5), (9, 24), (18, 16), (6, 16), (19, 24), (27, 12), (12, 11), (19, 9), (12, 5), (14, 21)],
    0x06A: [(6, 16), (27, 22), (23, 5), (17, 16), (11, 24), (19, 24), (25, 12), (4, 23), (11, 16), (20, 12), (8, 20), (15, 12)],
    0x06D: [(7, 12), (27, 24), (24, 5), (12, 24), (16, 15), (15, 7), (4, 24), (27, 12), (19, 24), (21, 11), (11, 17), (15, 20)],
    0x06E: [(6, 16), (27, 5), (23, 23), (19, 12), (14, 20), (25, 16), (20, 5), (8, 21), (11, 16), (19, 20), (16, 16), (27, 12)],
    0x06F: [(6, 7), (26, 22), (23, 5), (9, 23), (16, 14), (6, 16), (26, 12), (12, 5), (11, 11), (22, 16), (21, 10), (21, 21)],
    0x070: [(6, 8), (24, 20), (4, 24), (25, 5), (14, 16), (6, 16), (12, 24), (19, 10), (12, 5), (18, 20), (27, 10), (12, 10)],
    0x071: [(12, 5), (27, 24), (8, 20), (23, 8), (17, 16), (19, 24), (25, 16), (11, 16), (23, 21), (6, 16), (21, 16), (14, 16)],
    0x072: [(7, 8), (27, 22), (26, 5), (11, 24), (17, 12), (4, 19), (19, 21), (11, 16), (25, 12), (20, 6), (13, 8), (21, 16)],
    0x073: [(8, 10), (24, 24), (26, 5), (12, 21), (18, 14), (16, 7), (25, 16), (7, 17), (23, 10), (17, 19), (21, 5), (23, 20)],
    0x074: [(10, 7), (20, 24), (22, 5), (11, 18), (20, 14), (10, 24), (15, 10), (10, 13), (19, 19), (15, 15), (12, 21), (19, 6)],
    0x075: [(7, 8), (22, 23), (21, 6), (10, 23), (15, 10), (21, 19), (16, 7), (20, 9), (17, 10), (15, 8), (16, 9), (7, 9)],
    0x076: [(8, 14), (25, 24), (20, 16), (10, 22), (20, 24), (24, 21), (20, 19), (22, 24), (24, 23), (20, 17), (20, 18), (21, 24)],
    0x07A: [(6, 6), (26, 22), (8, 24), (25, 5), (15, 11), (17, 22), (23, 12), (5, 12), (10, 10), (12, 22), (21, 24), (19, 10)],
    0x07C: [(6, 7), (27, 24), (9, 24), (20, 11), (11, 15), (19, 20), (25, 16), (5, 20), (27, 11), (15, 10), (6, 12), (12, 20)],
    0x07E: [(8, 11), (27, 22), (26, 5), (6, 24), (18, 16), (16, 7), (19, 24), (25, 16), (12, 16), (6, 16), (14, 21), (13, 11)],
    0x07F: [(5, 6), (27, 6), (16, 19), (11, 19), (20, 19), (13, 19), (18, 19), (26, 5), (4, 6), (5, 5), (12, 19), (14, 19)],
    0x081: [(7, 7), (27, 24), (26, 5), (5, 24), (17, 15), (8, 16), (25, 16), (19, 24), (19, 8), (12, 23), (24, 10), (4, 19)],
    0x082: [(7, 7), (27, 24), (27, 7), (12, 22), (20, 16), (6, 16), (19, 8), (19, 24), (13, 16), (12, 10), (24, 12), (23, 20)],
    0x083: [(6, 12), (27, 11), (22, 24), (4, 24), (15, 7), (14, 18), (12, 24), (8, 20), (14, 12), (10, 16), (6, 16), (10, 12)],
    0x084: [(5, 7), (27, 24), (26, 6), (4, 24), (16, 16), (7, 16), (25, 16), (12, 23), (20, 22), (12, 6), (19, 6), (11, 12)],
    0x085: [(5, 7), (26, 21), (7, 24), (23, 5), (15, 16), (14, 7), (6, 16), (23, 13), (10, 12), (12, 23), (21, 21), (27, 10)],
    0x086: [(6, 18), (26, 6), (15, 21), (24, 15), (17, 7), (9, 24), (22, 9), (27, 11), (5, 23), (4, 19), (24, 5), (7, 24)],
    0x08A: [(12, 14), (27, 21), (4, 21), (24, 14), (13, 21), (21, 24), (8, 21), (23, 21), (25, 24), (15, 14), (6, 21), (10, 21)],
    0x08C: [(6, 8), (27, 24), (24, 5), (10, 24), (16, 14), (25, 14), (6, 16), (19, 24), (15, 7), (13, 19), (10, 12), (23, 19)],
    0x08E: [(6, 7), (23, 21), (4, 24), (25, 5), (13, 16), (12, 24), (21, 11), (6, 16), (12, 5), (10, 11), (25, 16), (26, 10)],
    0x08F: [(6, 7), (25, 16), (4, 24), (13, 16), (6, 16), (12, 5), (19, 16), (10, 11), (22, 12), (4, 11), (7, 10), (9, 6)],
    0x099: [(6, 7), (27, 22), (24, 5), (12, 21), (23, 14), (14, 10), (6, 16), (20, 22), (16, 16), (20, 9), (27, 10), (11, 16)],
    0x09A: [(6, 12), (27, 24), (12, 24), (24, 12), (16, 16), (4, 20), (19, 24), (10, 16), (7, 24), (21, 16), (24, 20), (6, 16)],
    0x0A2: [(6, 7), (27, 24), (24, 7), (4, 24), (15, 21), (23, 16), (8, 16), (21, 22), (4, 12), (10, 11), (19, 5), (11, 24)],
    0x0A8: [(5, 7), (27, 24), (22, 5), (4, 24), (15, 16), (6, 16), (25, 16), (12, 9), (20, 23), (19, 11), (27, 11), (20, 17)],
    0x0A9: [(6, 7), (27, 24), (12, 24), (20, 11), (7, 16), (25, 17), (16, 17), (27, 10), (19, 24), (12, 13), (11, 8), (11, 17)],
    0x0B1: [(6, 8), (10, 20), (15, 16), (12, 8), (6, 16), (9, 11), (5, 20), (10, 16), (4, 11), (6, 11), (7, 20), (8, 16)],
    0x0B3: [(6, 7), (27, 10), (12, 24), (7, 16), (19, 6), (4, 24), (15, 16), (21, 13), (11, 11), (4, 12), (8, 21), (11, 16)],
    0x0B5: [(6, 7), (25, 24), (27, 6), (10, 22), (15, 12), (24, 15), (7, 15), (20, 7), (12, 17), (20, 23), (10, 11), (20, 12)],
    0x0BB: [(6, 7), (25, 24), (27, 6), (4, 24), (15, 16), (6, 16), (19, 5), (25, 16), (11, 22), (12, 10), (19, 21), (22, 10)],
    0x0BE: [(7, 10), (27, 24), (26, 5), (11, 24), (19, 16), (16, 7), (5, 19), (20, 23), (25, 12), (10, 16), (15, 20), (4, 24)],
    0x0C1: [(6, 7), (27, 24), (25, 5), (9, 24), (18, 16), (6, 16), (19, 24), (12, 11), (25, 16), (12, 5), (12, 17), (4, 24)],
    0x0C3: [(6, 7), (27, 20), (10, 24), (23, 5), (16, 14), (19, 24), (24, 13), (16, 7), (11, 17), (11, 9), (23, 18), (7, 21)],
    0x0C5: [(6, 6), (22, 24), (24, 5), (7, 23), (15, 14), (25, 16), (6, 15), (12, 8), (17, 20), (21, 12), (8, 10), (11, 16)],
    0x0C6: [(6, 7), (25, 24), (7, 24), (24, 7), (15, 15), (6, 16), (25, 15), (14, 7), (19, 24), (11, 19), (19, 8), (10, 13)],
    0x0C7: [(5, 7), (23, 24), (23, 5), (8, 21), (15, 12), (25, 14), (6, 14), (12, 17), (17, 7), (9, 10), (12, 24), (20, 12)],
    0x0CA: [(6, 16), (27, 20), (16, 22), (8, 24), (20, 16), (13, 16), (22, 24), (4, 20), (25, 16), (12, 23), (8, 20), (23, 20)],
    0x0CD: [(6, 7), (27, 9), (16, 16), (6, 16), (24, 16), (12, 10), (11, 5), (11, 15), (20, 13), (16, 12), (25, 13), (26, 6)],
    0x0D6: [(6, 7), (24, 24), (27, 5), (5, 24), (17, 13), (14, 22), (8, 15), (25, 15), (13, 8), (21, 8), (4, 12), (8, 20)],
}


def build_room_sprite_replacements(buf: bytearray) -> dict[int, tuple[int, list[SpriteEntry]]]:
    """Construct complete per-room sprite replacement table preserving switches, NPCs, & key drops."""
    plan: dict[int, tuple[int, list[SpriteEntry]]] = {}

    def cur_entries(rid: int) -> tuple[int, list[SpriteEntry]]:
        p = struct.unpack_from("<H", buf, SPRITE_PTR_TABLE_PC + rid * 2)[0]
        sb, ents, _ = parse_sprite_list(buf, p)
        return sb, ents

    def _place(
        rid: int,
        specs: list[tuple[int, int] | tuple[int, int, int]],
        orig_entries: list[SpriteEntry],
        kept: list[SpriteEntry] = (),
        *,
        forbid_fn=None,
        seed_pts: tuple[tuple[int, int], ...] = (),
    ) -> list[SpriteEntry]:
        coords = _select_spread_coords(
            orig_entries,
            list(kept),
            SAFE_PTS[rid],
            len(specs),
            forbid_fn=forbid_fn,
            seed_pts=seed_pts,
        )
        return _pts(coords, specs)

    # ---- Batch 2A: Layer 1 hard error rooms ----
    # D3 0x070 (15 -> 7)
    sb, ents = cur_entries(0x070)
    plan[0x070] = (sb, _place(0x070, [(0x1D, 0), (0x1D, 0), (0x43, 0), (0x43, 0), (0x6F, 0), (0x6F, 0), (0x6D, 0)], ents))

    # D3 0x071 (15 -> 7; keep idx 0 0x1E PegSwitch)
    sb, ents = cur_entries(0x071)
    keep_71 = [e for e in ents if e.sprite_id == 0x1E][:1]
    plan[0x071] = (sb, keep_71 + _place(0x071, [(0x1D, 0), (0x1D, 0), (0x6A, 0), (0x43, 0), (0x43, 0), (0x6F, 0)], ents, keep_71))

    # D6 0x0A9 (15 -> 8; keep 0x1E PegSwitch)
    sb, ents = cur_entries(0x0A9)
    keep_a9 = [e for e in ents if e.sprite_id == 0x1E][:1]
    plan[0x0A9] = (sb, keep_a9 + _place(0x0A9, [(0xA8, 0), (0xA8, 0), (0xA8, 0), (0x64, 0), (0x64, 0), (0x71, 0), (0x71, 0)], ents, keep_a9))

    # FOS 0x06D (16 -> 9)
    sb, ents = cur_entries(0x06D)
    plan[0x06D] = (sb, _place(0x06D, [(0x1D, 0), (0x1D, 0), (0xCD, 0), (0xCD, 0), (0x2C, 0), (0x2C, 0), (0x61, 0), (0x61, 0), (0xA6, 0)], ents))

    # SOC 0x033 (15 -> 7; keep 2x 0x1E PegSwitch)
    sb, ents = cur_entries(0x033)
    keep_33 = [e for e in ents if e.sprite_id == 0x1E][:2]
    plan[0x033] = (sb, keep_33 + _place(0x033, [(0xA9, 0), (0xA9, 0), (0x2C, 0), (0x2C, 0), (0xCD, 0)], ents, keep_33))

    # ---- Batch 2B: D2 Tail Palace (DECIDED $05E and $0DE UNTOUCHED!) ----
    # Depth 0: 0x05F breather intro (10 -> 3; keep South entry door apron clear)
    sb, ents = cur_entries(0x05F)
    plan[0x05F] = (
        sb,
        _place(
            0x05F,
            [(0x05, 0), (0x05, 0), (0x86, 0)],
            ents,
            forbid_fn=lambda x, y: (y >= 23 and 10 <= x <= 21),
        ),
    )

    # Depth 1: 0x04F (9 -> 4)
    sb, ents = cur_entries(0x04F)
    keep_4f = [e for e in ents if e.sprite_id == 0x8A][:1]
    plan[0x04F] = (sb, _place(0x04F, [(0x05, 0), (0x05, 0), (0x18, 0)], ents, keep_4f) + keep_4f)

    # Depth 1: 0x06F (9 -> 4; preserve key_drop=1!)
    sb, ents = cur_entries(0x06F)
    plan[0x06F] = (sb, _place(0x06F, [(0x05, 0), (0x05, 0), (0x86, 1), (0x18, 0)], ents))

    # Depth 2: 0x03F (9 -> 4; breather balance)
    sb, ents = cur_entries(0x03F)
    plan[0x03F] = (sb, _place(0x03F, [(0x05, 0), (0x05, 0), (0x05, 0), (0x18, 0)], ents))

    # Depth 2: 0x04E (9 -> 4)
    sb, ents = cur_entries(0x04E)
    plan[0x04E] = (sb, _place(0x04E, [(0x05, 0), (0x05, 0), (0x18, 0), (0x18, 0)], ents))

    # Depth 2: 0x06E (13 -> 5; removes 2x 0x91 StalfosKnight; anchor >=1 killable in NW for tag1=0x01)
    sb, ents = cur_entries(0x06E)
    keep_6e = [e for e in ents if e.sprite_id == 0x5C][:1]
    plan[0x06E] = (sb, _place(0x06E, [(0x05, 0), (0x05, 0), (0x18, 0), (0x18, 0)], ents, keep_6e, seed_pts=((7, 8),)) + keep_6e)

    # Depth 2: 0x07F Big Chest anchor (6 -> 3)
    sb, ents = cur_entries(0x07F)
    plan[0x07F] = (sb, _place(0x07F, [(0x05, 0), (0x05, 0), (0x86, 0)], ents))

    # Depth 3: 0x00E (8 -> 5)
    sb, ents = cur_entries(0x00E)
    plan[0x00E] = (sb, _place(0x00E, [(0x86, 0), (0x86, 0), (0x18, 0), (0x18, 0), (0x05, 0)], ents))

    # Depth 3: 0x03E (7 -> 6; keep existing 2x hazards, drop Miris/Stalfos -> DekuBaba+HelmetChuchu)
    sb, ents = cur_entries(0x03E)
    keep_3e = [e for e in ents if e.sprite_id not in (0xA7, 0x23, 0x24, 0x8F)][:2]
    plan[0x03E] = (sb, _place(0x03E, [(0x86, 0), (0x86, 0), (0x05, 0), (0x05, 0)], ents, keep_3e) + keep_3e)

    # Depth 3: 0x07E (14 -> 7; keep 3 hazards)
    sb, ents = cur_entries(0x07E)
    keep_7e = [e for e in ents if e.sprite_id in (0x8A, 0x5C, 0x5B)][:3]
    plan[0x07E] = (sb, _place(0x07E, [(0x86, 0), (0x86, 0), (0x18, 0), (0x18, 0)], ents, keep_7e) + keep_7e)

    # Depth 3: 0x08F Feather Wing (5 -> 5)
    sb, ents = cur_entries(0x08F)
    plan[0x08F] = (sb, _place(0x08F, [(0x86, 0), (0x86, 0), (0x18, 0), (0x18, 0), (0x05, 0)], ents))

    # Depth 4: 0x01E (5 -> 5; deep wing escalation)
    sb, ents = cur_entries(0x01E)
    plan[0x01E] = (sb, _place(0x01E, [(0x86, 0), (0x86, 0), (0x86, 0), (0x18, 0), (0x05, 0)], ents))

    # Depth 4: 0x02E Star Chart anchor (8 -> 6; keep 2x hazards + swap Stalfos/Rocklops)
    sb, ents = cur_entries(0x02E)
    keep_2e = [e for e in ents if e.sprite_id not in (0x83, 0xA7, 0x18, 0x23, 0x24, 0x8F)][:2]
    plan[0x02E] = (sb, _place(0x02E, [(0x86, 0), (0x86, 0), (0x86, 0), (0x18, 0)], ents, keep_2e) + keep_2e)

    # Depth 4: 0x08E Feather Wing anchor (6 -> 6; keep 2x hazards)
    sb, ents = cur_entries(0x08E)
    keep_8e = [e for e in ents if e.sprite_id not in (0x23, 0x24, 0x8F)][:2]
    plan[0x08E] = (sb, _place(0x08E, [(0x86, 0), (0x86, 0), (0x18, 0), (0x05, 0)], ents, keep_8e) + keep_8e)

    # ---- Batch 2C: Shrines (SOP / SOC / SOW) ----
    # SOP
    sb, ents = cur_entries(0x083)
    keep_83 = [e for e in ents if e.sprite_id == 0x7E][:2]
    plan[0x083] = (sb, _place(0x083, [(0x9C, 0), (0x9C, 0), (0x1D, 0)], ents, keep_83) + keep_83)

    sb, ents = cur_entries(0x076)
    plan[0x076] = (sb, _place(0x076, [(0x9C, 0), (0x9C, 0), (0x1D, 0), (0x1D, 0), (0x91, 0)], ents))

    sb, ents = cur_entries(0x075)
    keep_75 = [e for e in ents if e.sprite_id == 0xEB][:1]
    plan[0x075] = (sb, keep_75 + _place(0x075, [(0x9C, 0), (0x9C, 0), (0x1D, 0)], ents, keep_75))

    sb, ents = cur_entries(0x086)
    keep_86 = [e for e in ents if e.sprite_id == 0x7E][:2]
    plan[0x086] = (sb, _place(0x086, [(0x9C, 0), (0x9C, 0), (0x1D, 0), (0x80, 0)], ents, keep_86) + keep_86)

    sb, ents = cur_entries(0x073)
    keep_73 = [e for e in ents if e.sprite_id in (0x0B, 0x5D)][:2]
    plan[0x073] = (sb, keep_73 + _place(0x073, [(0x9C, 0), (0x9C, 0), (0x1D, 0)], ents, keep_73))

    sb, ents = cur_entries(0x074)
    keep_74 = [e for e in ents if e.sprite_id in (0x7E, 0x7F)][:2]
    plan[0x074] = (sb, _place(0x074, [(0x9C, 0), (0x9C, 0), (0x91, 0), (0x91, 0)], ents, keep_74) + keep_74)

    sb, ents = cur_entries(0x084)
    plan[0x084] = (sb, _place(0x084, [(0x9C, 0), (0x9C, 0), (0x1D, 0), (0x1D, 0), (0x91, 0)], ents))

    sb, ents = cur_entries(0x085)
    keep_85 = [e for e in ents if e.sprite_id == 0x08][:1]
    plan[0x085] = (sb, keep_85 + _place(0x085, [(0x9C, 0), (0x9C, 0), (0x1D, 0), (0x1D, 0)], ents, keep_85))

    # SOC
    sb, ents = cur_entries(0x053)
    plan[0x053] = (sb, _place(0x053, [(0xA9, 0), (0xA9, 0), (0x2C, 0)], ents))

    sb, ents = cur_entries(0x032)
    plan[0x032] = (sb, _place(0x032, [(0xA9, 0), (0xA9, 0), (0x2C, 0), (0x2C, 0), (0xCD, 0), (0xCD, 0)], ents))

    sb, ents = cur_entries(0x017)
    keep_17 = [e for e in ents if e.sprite_id == 0x1E][:1]
    plan[0x017] = (sb, keep_17 + _place(0x017, [(0xA9, 0), (0xA9, 0), (0x2C, 0), (0x2C, 0), (0xCD, 0), (0xCD, 0)], ents, keep_17))

    sb, ents = cur_entries(0x043)
    keep_43 = [e for e in ents if e.sprite_id == 0x1E][:1]
    plan[0x043] = (sb, keep_43 + _place(0x043, [(0xA9, 0), (0xA9, 0), (0x2C, 0)], ents, keep_43))

    sb, ents = cur_entries(0x063)
    keep_63 = [_sp(0x1E, 14, 10)]
    plan[0x063] = (sb, keep_63 + _place(0x063, [(0xA9, 0), (0xA9, 0), (0x2C, 0)], ents, keep_63))

    # SOW (preserve 0xB8 SeaZoraNPC in 0x09A & 3x PegSwitch in 0x08A!)
    sb, ents = cur_entries(0x0CA)
    plan[0x0CA] = (sb, _place(0x0CA, [(0xCC, 0), (0xCC, 0), (0xAE, 0), (0x81, 0)], ents))

    sb, ents = cur_entries(0x07A)
    plan[0x07A] = (sb, _place(0x07A, [(0x81, 0), (0x81, 0), (0x81, 0), (0xAE, 0), (0xAE, 0)], ents))

    sb, ents = cur_entries(0x08A)
    keep_8a = [e for e in ents if e.sprite_id == 0x1E][:3]
    plan[0x08A] = (sb, keep_8a + _place(0x08A, [(0xCC, 0), (0xCC, 0), (0xA4, 0)], ents, keep_8a))

    sb, ents = cur_entries(0x09A)
    keep_9a = [e for e in ents if e.sprite_id == 0xB8][:1]
    plan[0x09A] = (sb, keep_9a + _place(0x09A, [(0xCC, 0), (0xCC, 0), (0xA4, 0), (0xA4, 0), (0xAE, 0), (0xAE, 0)], ents, keep_9a))

    # ---- Batch 2C: Game-wide De-Bloat & Signature Swaps ----
    # D1 Mushroom Grotto
    sb, ents = cur_entries(0x00A)
    keep_0a = [e for e in ents if e.sprite_id == 0x1E][:1]
    plan[0x00A] = (sb, keep_0a + _place(0x00A, [(0xB1, 0), (0xB1, 0), (0xB1, 0), (0x86, 0), (0x05, 0)], ents, keep_0a))

    sb, ents = cur_entries(0x05B)
    keep_5b = [e for e in ents if e.sprite_id == 0x1E][:1]
    plan[0x05B] = (sb, keep_5b + _place(0x05B, [(0xB1, 0), (0xB1, 0), (0xB1, 0), (0x86, 0), (0x05, 0)], ents, keep_5b))

    sb, ents = cur_entries(0x00B)
    keep_0b = [e for e in ents if e.sprite_id in (0x02, 0x03)][:2]
    plan[0x00B] = (sb, keep_0b + _place(0x00B, [(0xB1, 0), (0xB1, 0), (0x86, 0), (0x05, 0)], ents, keep_0b))

    sb, ents = cur_entries(0x02A)
    plan[0x02A] = (sb, _place(0x02A, [(0xB1, 0), (0xB1, 0), (0x05, 0), (0x86, 0)], ents))

    sb, ents = cur_entries(0x06A)
    plan[0x06A] = (sb, _place(0x06A, [(0xB1, 0), (0xB1, 0), (0xB1, 0), (0x86, 0), (0x05, 0)], ents))

    sb, ents = cur_entries(0x01A)
    plan[0x01A] = (sb, _place(0x01A, [(0xB1, 0), (0xB1, 0), (0x05, 0)], ents))

    sb, ents = cur_entries(0x01B)
    plan[0x01B] = (sb, _place(0x01B, [(0xB1, 0), (0xB1, 0), (0x18, 0), (0x05, 0)], ents))

    sb, ents = cur_entries(0x02B)
    plan[0x02B] = (sb, _place(0x02B, [(0xB1, 0), (0xB1, 0), (0x05, 0)], ents))

    sb, ents = cur_entries(0x04A)
    plan[0x04A] = (sb, _place(0x04A, [(0xB1, 0), (0xB1, 0), (0x05, 0)], ents))

    sb, ents = cur_entries(0x04B)
    plan[0x04B] = (sb, _place(0x04B, [(0xB1, 0), (0xB1, 0), (0x86, 0)], ents))

    # D3 Kalyxo Castle
    sb, ents = cur_entries(0x081)
    plan[0x081] = (sb, _place(0x081, [(0x1D, 0), (0x1D, 0), (0x43, 0), (0x43, 0), (0x43, 0), (0x6A, 0), (0x6A, 0)], ents))

    sb, ents = cur_entries(0x057)
    plan[0x057] = (sb, _place(0x057, [(0x1D, 0), (0x1D, 0), (0x43, 0), (0x43, 0), (0x43, 0), (0x6F, 0), (0x6F, 0)], ents))

    sb, ents = cur_entries(0x082)
    plan[0x082] = (sb, _place(0x082, [(0x1D, 0), (0x1D, 0), (0x43, 0), (0x43, 0), (0x43, 0), (0x6F, 0), (0x6F, 0)], ents))

    sb, ents = cur_entries(0x058)
    plan[0x058] = (sb, _place(0x058, [(0x1D, 0), (0x1D, 0), (0x44, 0), (0x44, 0), (0x43, 0), (0x6F, 0), (0x6F, 0)], ents))

    # D3 0x072 (keep key_drop=1!)
    sb, ents = cur_entries(0x072)
    plan[0x072] = (sb, _place(0x072, [(0x48, 0), (0x43, 1), (0x1D, 0), (0x1D, 0), (0x6F, 0), (0x6E, 0)], ents))

    # D3 0x065 (was shared empty list $D502!)
    sb, ents = cur_entries(0x065)
    plan[0x065] = (sb, _place(0x065, [(0x43, 0), (0x43, 0), (0x1D, 0)], ents))

    # D4 Zora Temple (0x006 Arrghus UNTOUCHED! Keep mid-tier diff >= 3.90 on_target)
    sb, ents = cur_entries(0x034)
    keep_34 = [_sp(0x7E, 26, 5)]
    plan[0x034] = (sb, keep_34 + _place(0x034, [(0xAB, 0), (0xAB, 0), (0xAE, 0), (0xAE, 0), (0x49, 0), (0x49, 0)], ents, keep_34))

    sb, ents = cur_entries(0x035)
    keep_35 = [e for e in ents if e.sprite_id in (0x1E, 0x8A)][:2]
    plan[0x035] = (sb, keep_35 + _place(0x035, [(0xAB, 0), (0xAE, 0), (0x49, 0), (0x49, 0), (0x81, 0)], ents, keep_35))

    # D5 Glacia Estate (all 0xEF Poltergeist furniture UNTOUCHED!)
    sb, ents = cur_entries(0x0BE)
    keep_be = [e for e in ents if e.sprite_id == 0x1E][:1]
    plan[0x0BE] = (sb, keep_be + _place(0x0BE, [(0xB4, 0), (0xB4, 0), (0x99, 0), (0x99, 0), (0xA1, 0)], ents, keep_be))

    sb, ents = cur_entries(0x0BB)
    keep_bb = [e for e in ents if e.sprite_id == 0xB7][:1]
    plan[0x0BB] = (sb, keep_bb + _place(0x0BB, [(0xB4, 0), (0x91, 0), (0xA1, 0), (0xA1, 0)], ents, keep_bb))

    sb, ents = cur_entries(0x0CD)
    plan[0x0CD] = (sb, _place(0x0CD, [(0x99, 0), (0x99, 0), (0xA1, 0), (0xA1, 0), (0xB4, 0), (0x4F, 0), (0x4F, 0)], ents))

    # D6 Goron Mines
    sb, ents = cur_entries(0x099)
    plan[0x099] = (sb, _place(0x099, [(0xA8, 0), (0xA8, 0), (0x84, 0), (0x84, 0), (0x64, 0)], ents))

    sb, ents = cur_entries(0x0A8)
    keep_a8 = [e for e in ents if e.sprite_id in (0xA3, 0x10)][:2]
    plan[0x0A8] = (sb, keep_a8 + _place(0x0A8, [(0x64, 0), (0x64, 0), (0x71, 0), (0x71, 0), (0xA8, 0), (0xA4, 0)], ents, keep_a8))

    # D7 Dragon Ship (preserve 0x0A2 Big Key drop=2, 0x0B1 drop=1, 0x0C5 drop=1!)
    sb, ents = cur_entries(0x0C1)
    plan[0x0C1] = (sb, _place(0x0C1, [(0xA4, 0), (0xA4, 0), (0xA4, 0), (0xB4, 0), (0xB4, 0), (0xB4, 0), (0x9B, 0), (0x9B, 0)], ents))

    sb, ents = cur_entries(0x0B1)
    plan[0x0B1] = (sb, _place(0x0B1, [(0xA4, 0), (0xA4, 0), (0xA4, 0), (0xB4, 0), (0xB4, 0), (0xB4, 0), (0x43, 0), (0x43, 1)], ents))

    sb, ents = cur_entries(0x0D6)
    plan[0x0D6] = (sb, _place(0x0D6, [(0xA4, 0), (0xA4, 0), (0xA4, 0), (0xB4, 0), (0xB4, 0), (0xB4, 0), (0x9B, 0), (0x9B, 0)], ents))

    sb, ents = cur_entries(0x0C3)
    plan[0x0C3] = (sb, _place(0x0C3, [(0xA4, 0), (0xA4, 0), (0xB4, 0), (0xB4, 0), (0x4E, 0), (0x4F, 0), (0x9B, 0), (0x9B, 0)], ents))

    sb, ents = cur_entries(0x0A2)
    keep_a2 = [e for e in ents if e.sprite_id == 0x04 or e.key_drop == 2][:2]
    plan[0x0A2] = (sb, keep_a2 + _place(0x0A2, [(0xA4, 0), (0xA4, 0), (0xB4, 0)], ents, keep_a2, seed_pts=((10, 11),)))

    sb, ents = cur_entries(0x0B3)
    plan[0x0B3] = (sb, _place(0x0B3, [(0x9B, 0), (0x9B, 0), (0xB4, 0), (0xB4, 0), (0xA4, 0), (0x4F, 0), (0x4F, 0)], ents))

    sb, ents = cur_entries(0x0C5)
    plan[0x0C5] = (sb, _place(0x0C5, [(0x9B, 0), (0x9B, 0), (0xB4, 0), (0xA4, 0), (0x43, 0), (0x43, 1)], ents))

    # D7 OVER_CROWDED_FLOOR rooms: trim enemy/hazard threats to <= 4 as well
    sb, ents = cur_entries(0x0B5)
    plan[0x0B5] = (sb, _place(0x0B5, [(0xA4, 0), (0xB4, 0), (0x9B, 0)], ents))

    sb, ents = cur_entries(0x0C6)
    plan[0x0C6] = (sb, _place(0x0C6, [(0xA4, 0), (0xB4, 0), (0x9B, 0)], ents))

    sb, ents = cur_entries(0x0C7)
    plan[0x0C7] = (sb, _place(0x0C7, [(0xA4, 0), (0xB4, 0), (0x9B, 0)], ents))

    # FOS Fortress of Secrets (tier lift toward endgame 7.5-8.5)
    sb, ents = cur_entries(0x08C)
    keep_8c = [e for e in ents if e.sprite_id == 0x1E][:1]
    plan[0x08C] = (sb, keep_8c + _place(0x08C, [(0x1D, 0), (0x1D, 0), (0xCD, 0), (0xCD, 0), (0xCD, 0), (0x2C, 0), (0x2C, 0), (0x2C, 0)], ents, keep_8c))

    sb, ents = cur_entries(0x07C)
    keep_7c = [e for e in ents if e.sprite_id == 0x1E][:1]
    plan[0x07C] = (sb, keep_7c + _place(0x07C, [(0x1D, 0), (0x1D, 0), (0xCD, 0), (0xCD, 0), (0x2C, 0), (0x2C, 0)], ents, keep_7c))

    sb, ents = cur_entries(0x00C)
    plan[0x00C] = (sb, _place(0x00C, [(0x1D, 0), (0x1D, 0), (0xCD, 0), (0xCD, 0), (0xCD, 0), (0x2C, 0), (0x2C, 0), (0x5C, 0)], ents))

    sb, ents = cur_entries(0x03D)
    plan[0x03D] = (sb, _place(0x03D, [(0x1D, 0), (0x1D, 0), (0xCD, 0), (0xCD, 0), (0x2C, 0), (0x2C, 0), (0x4D, 0)], ents))

    return plan


def _drop_pit_masks(parsed: dict[str, Any], keep_if_fn) -> int:
    """Remove redundant 0x0C2/0x0C3 pit mask records in Layer 0 matching keep_if_fn=False."""
    orig = parsed["layers"][0]
    new_l0: list[bytes] = []
    removed = 0
    for rec in orig:
        oid, x, y = decode_object_triple(rec)
        if oid in (0x0C2, 0x0C3) and not keep_if_fn(oid, x, y):
            removed += 1
            continue
        new_l0.append(rec)
    parsed["layers"][0] = new_l0
    return removed


def apply_object_stream_edits(buf: bytearray) -> dict[str, Any]:
    """Widen overcrowded floors and insert switches / puzzle pegs into Bank $29 COW streams."""
    alloc29 = Bank29ObjectAllocator(buf)
    results: list[dict[str, Any]] = []

    # 1. D2 0x06E & 0x06F: Add reopen floor switches (0xFD0 Pressure plate) near East/West seam
    p6e = parse_room_object_stream(buf, 0x06E)
    p6e["layers"][0].append(encode_type3_object(0xFD0, 52, 46))
    results.append({"room": "0x06E", "action": "add_pressure_plate_east", **alloc29.write_stream(0x06E, p6e)})

    p6f = parse_room_object_stream(buf, 0x06F)
    p6f["layers"][0].append(encode_type3_object(0xFD0, 8, 46))
    results.append({"room": "0x06F", "action": "add_pressure_plate_west", **alloc29.write_stream(0x06F, p6f)})

    # 2. D2 0x01E: Widen upper-left & upper-right / lower deck around Roc's Feather gaps
    #    Drop outer pit masks at x==0 or x>=48 while keeping center pit channel & chest/blocks intact
    p1e = parse_room_object_stream(buf, 0x01E)
    rem_1e = _drop_pit_masks(p1e, lambda _oid, x, y: (16 <= x < 48 and y < 40))
    # Remove interior push-block obstacle pair (0x05E/0x134) that choked 0x01E at x=30,32
    p1e["layers"][0] = [
        rec for rec in p1e["layers"][0]
        if decode_object_triple(rec)[0] != 0x05E
    ]
    results.append({"room": "0x01E", "action": f"widen_floor_drop_{rem_1e}_pits", **alloc29.write_stream(0x01E, p1e)})

    # 3. SOP 0x075: Widen upper-left / right pit margins around Big Key chamber
    p75 = parse_room_object_stream(buf, 0x075)
    rem_75 = _drop_pit_masks(p75, lambda _oid, x, y: (16 <= x <= 38 and 18 <= y <= 46))
    results.append({"room": "0x075", "action": f"widen_floor_drop_{rem_75}_pits", **alloc29.write_stream(0x075, p75)})

    # 4. D7 0x0B5, 0x0C6, 0x0C7: Trim redundant outer 0x0C2 pit masks while preserving rails!
    for rid in (0x0B5, 0x0C6, 0x0C7):
        pr = parse_room_object_stream(buf, rid)
        rem = _drop_pit_masks(pr, lambda _oid, x, y: (x == 26 and 20 <= y <= 36))
        results.append({"room": f"0x{rid:03X}", "action": f"widen_walkway_drop_{rem}_pits", **alloc29.write_stream(rid, pr)})

    return {"bank29_end_pc": f"0x{alloc29.cursor:06X}", "edits": results}


def apply_overhaul_bytes(raw: bytes) -> tuple[bytes, dict[str, Any]]:
    """Apply full Phase 2 overhaul deterministically to `raw` ROM bytes."""
    base = raw
    oosr_applied = False
    if raw[OOSR_META_PC : OOSR_META_PC + 4] != b"OOSR":
        base, _ = oosr_stager.apply_staging_bytes(raw)
        oosr_applied = True

    buf = bytearray(base)

    # Guard: snapshot OOSR Bank $09 fixed table + empty list
    guard_before = bytes(buf[OOSR_SPRITE_GUARD_START_PC:OOSR_SPRITE_GUARD_END_PC])

    # Count initial key drops across all rooms for invariant verification
    alloc09 = Bank09SpriteAllocator(buf)
    initial_kd = sum(
        1
        for rid in range(296)
        for sp in parse_sprite_list(buf, struct.unpack_from("<H", buf, SPRITE_PTR_TABLE_PC + rid * 2)[0])[1]
        if sp.key_drop != 0
    )

    # 1. Room header tag fixes (Batch 2A + D2 0x06E/0x06F switch tags for East@8 <-> West@2 shutter seam)
    tag_edits = [
        set_room_tags_cas(buf, 0x0CB, expect_tag1=0x00, expect_tag2=0x33, tag2=0x00),
        set_room_tags_cas(buf, 0x086, expect_tag1=0x17, expect_tag2=0x00, tag1=0x00),
        set_room_tags_cas(buf, 0x06E, expect_tag1=0x01, expect_tag2=0x00, tag2=0x17),
        set_room_tags_cas(buf, 0x06F, expect_tag1=0x00, expect_tag2=0x00, tag1=0x17),
    ]

    # 2. D2 Small Key door trims (6 -> 3 SK locks)
    door_edits = [
        set_door_type_cas(buf, 0x05F, direction="North", position=2, expect_type=0x1C, new_type=0x00),
        set_door_type_cas(buf, 0x04F, direction="South", position=8, expect_type=0x1C, new_type=0x00),
        set_door_type_cas(buf, 0x06E, direction="East", position=8, expect_type=0x1C, new_type=0x18),
        set_door_type_cas(buf, 0x06F, direction="West", position=2, expect_type=0x1C, new_type=0x18),
        set_door_type_cas(buf, 0x07E, direction="North", position=6, expect_type=0x1C, new_type=0x18),
    ]

    # 3. D2 Pot Small Key trims (8 -> 5 SK sources in Bank $5C)
    pot_edits = [
        set_pot_item_cas(buf, 0x00E, index=1, expect_pos=0x145C, expect_item=0x88, new_item=0x0B),  # Blue Rupee
        set_pot_item_cas(buf, 0x06E, index=5, expect_pos=0x1C10, expect_item=0x08, new_item=0x09),  # Small Heart
        set_pot_item_cas(buf, 0x07E, index=0, expect_pos=0x0C5C, expect_item=0x08, new_item=0x0B),  # Blue Rupee
    ]

    # 4. Bank $29 COW object stream edits (switches + floor widening)
    object_edits = apply_object_stream_edits(buf)

    # 5. Bank $09 sprite trims & signature swaps (shrinkers processed first so gaps accumulate)
    sprite_plan = build_room_sprite_replacements(buf)
    ordered_rooms = sorted(
        sprite_plan.keys(),
        key=lambda rid: len(encode_sprite_list(*sprite_plan[rid])) - (
            parse_sprite_list(buf, struct.unpack_from("<H", buf, SPRITE_PTR_TABLE_PC + rid * 2)[0])[2]
            - (0x048000 + (struct.unpack_from("<H", buf, SPRITE_PTR_TABLE_PC + rid * 2)[0] - 0x8000))
        ),
    )
    sprite_results = [alloc09.write_room_sprites(rid, *sprite_plan[rid]) for rid in ordered_rooms]

    # Post-check invariants
    assert bytes(buf[OOSR_SPRITE_GUARD_START_PC:OOSR_SPRITE_GUARD_END_PC]) == guard_before, (
        "OOSR Bank $09 sprite table/sentinel modified unexpectedly"
    )
    final_kd = sum(
        1
        for rid in range(296)
        for sp in parse_sprite_list(buf, struct.unpack_from("<H", buf, SPRITE_PTR_TABLE_PC + rid * 2)[0])[1]
        if sp.key_drop != 0
    )
    if final_kd != initial_kd:
        raise RuntimeError(f"Global key_drop count drifted: before={initial_kd}, after={final_kd}")

    # Verify NW-scoped kill tags retain >=1 killable enemy in NW (x < 16, y < 16)
    non_killable_ids = {0x04, 0x1E, 0x5B, 0x5C, 0x7E, 0x7F, 0x8A, 0xB8, 0xEB}
    for rid in sprite_plan:
        hp = struct.unpack_from("<H", buf, HEADER_PTR_TABLE_PC + rid * 2)[0]
        hpc = HEADER_PTR_TABLE_PC + (hp - 0x8000)
        t1, t2 = buf[hpc + 5], buf[hpc + 6]
        if t1 in (0x01, 0x05, 0x09, 0x26, 0x29, 0x2D) or t2 in (0x01, 0x05, 0x09, 0x26, 0x29, 0x2D):
            p = struct.unpack_from("<H", buf, SPRITE_PTR_TABLE_PC + rid * 2)[0]
            _, cur_ents, _ = parse_sprite_list(buf, p)
            nw_kill = [e for e in cur_ents if e.x < 16 and e.y < 16 and e.sprite_id not in non_killable_ids]
            if not nw_kill:
                raise RuntimeError(f"Room 0x{rid:03X} has NW kill tag (0x{t1:02X}/0x{t2:02X}) but 0 killable enemies in NW")

    result_bytes = bytes(buf)
    report = {
        "oosr_applied": oosr_applied,
        "input_sha256": hashlib.sha256(raw).hexdigest(),
        "output_sha256": hashlib.sha256(result_bytes).hexdigest(),
        "tag_edits": len(tag_edits),
        "door_edits": door_edits,
        "pot_edits": pot_edits,
        "object_edits": object_edits,
        "sprite_rooms_updated": len(sprite_results),
        "bank09_free_gaps": [(hex(s), hex(e), e - s) for s, e in alloc09._free_gaps()],
        "key_drop_count_preserved": final_kd,
    }
    return result_bytes, report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage Phase 2 Dungeon Overhaul onto a copy of base/OOSR ROM.")
    parser.add_argument("--rom", type=Path, required=True, help="Input base or OOSR-staged .sfc ROM")
    parser.add_argument("--output", type=Path, default=None, help="Output path (required with --apply)")
    parser.add_argument("--apply", action="store_true", help="Write staged ROM to --output (default: dry-run)")
    parser.add_argument("--out-json", type=Path, default=None, help="Optional JSON receipt output")
    args = parser.parse_args(argv)

    if not args.rom.exists():
        print(f"ERROR: Input ROM not found: {args.rom}", file=sys.stderr)
        return 2
    _assert_safe_output_path(args.rom) if args.apply and args.output == args.rom else None

    raw = args.rom.read_bytes()
    out_bytes, report = apply_overhaul_bytes(raw)
    report["mode"] = "apply" if args.apply else "dry-run"

    if args.apply:
        if args.output is None:
            print("ERROR: --output is required when --apply is set", file=sys.stderr)
            return 2
        _assert_safe_output_path(args.output)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(out_bytes)
        report["output_path"] = str(args.output)

    if args.out_json:
        _assert_safe_output_path(args.out_json)
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({
        "mode": report["mode"],
        "input_sha256": report["input_sha256"][:16],
        "output_sha256": report["output_sha256"][:16],
        "sprite_rooms_updated": report["sprite_rooms_updated"],
        "key_drop_count_preserved": report["key_drop_count_preserved"],
        "bank29_end_pc": report["object_edits"]["bank29_end_pc"],
        "bank09_free_bytes": sum(g[2] for g in report["bank09_free_gaps"]),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
