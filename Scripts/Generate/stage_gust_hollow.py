#!/usr/bin/env python3
"""Stage the early Gust Jar chest in OOSR v2 room $0147 (Forest Minish Hollow).

Private scratch stager for the Toadstool corridor lane. Dry-run by default;
pass --out to write an isolated ROM. Never writes the live yazeproj ROM,
Roms/, DevBuilds/ or the main checkout.

What it writes on top of an OOSR v1/v2 base (e.g. .scratch/ow/before.sfc):
  1. Room $0147 14-byte header in Bank $22 free tail ($22:B680..$22:BFFF), pointer
     at ExpandedRooms_ExtHeaderPtrs+$0E ($22:FE0E).
  2. Room $0147 object stream (single lower-right cave chamber, south S8 cave
     exit $0E, one small chest) in Bank $A7 free tail, pointers at
     ExtObjPtrs+$15 ($22:FE35) and ExtDoorPtrs+$15 ($22:FE65, first door entry).
  3. One chest-table row (room $0147, receipt $4D = Gust Jar / legacy
     SwitchHookReceipt_Id) appended to $01:E96E, length word $01:EBF6 bumped.
  4. Entrance $A1 (blank ZScream slot) -> room $0147, cloned from entrance $1E
     (room $00FF, same S8 lower-right cave exit) and translated to the $0147 grid.
  5. Exit row 73 (vanilla row with room $0000 / map $00, unused) -> room $0147
     exits to OW $22 in front of the hollow-log door cell (--door-col/--door-row).

It does NOT write the overworld entrance row (OW $22 cell -> entrance $A1);
that row belongs in Overworld/entrances.asm's $5E8000 expanded table
(ow-toadstool owns that file). Room sprites stay on the shared empty list.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts" / "Proposals"))
import stage_dungeon_overhaul_20261123 as p2  # noqa: E402

LIVE_ROM_SHA = "68f81c68aeae11fe10e58888e31d6df7d481d72433d59337d1da2a0672423a3b"
FORBIDDEN = ("Oracle-of-Secrets.yazeproj", "/Roms/", "DevBuilds")
MAIN_CHECKOUT = Path("/Users/scawful/src/hobby/oracle-of-secrets").resolve()

ROOM = 0x0147
EXT_BASE = 0x0140
IDX = ROOM - EXT_BASE

HDR_TABLE_PC = 0x110000            # $22:8000
EXT_HDR_PTRS_PC = 0x117E00         # $22:FE00 (u16 x16)
EXT_OBJ_PTRS_PC = 0x117E20         # $22:FE20 (u24 x16)
EXT_DOOR_PTRS_PC = 0x117E50        # $22:FE50 (u24 x16)
EXT_SPR_PTRS_PC = 0x04EC00         # $09:EC00 (left to the build's init)
HDR_ALLOC = (0x113680, 0x114000)   # $22:B680..$22:BFFF
A7_ALLOC = (0x13F100, 0x13FFEF)    # $A7:F100..$A7:FFEE
DEKU_FOYER_PC = (0x117E80, 0x117EA0)  # reserved by Dungeons/deku_village_foyer.asm

CHEST_TABLE_PC = 0x0E96E
CHEST_LEN_PC = 0x00EBF6
CHEST_RECORDS = 168
GUST_JAR_RECEIPT = 0x4D            # SwitchHookReceipt_Id alias -> GustJarOwned ($7EF3AE)

ENT_ID = 0xA1
ENT_TEMPLATE = 0x1E                # room $00FF, S8 cave exit, lower-right quadrant
ENT_ARRAYS = {                     # field: (base_pc, stride)  ZScream $0F:8000 layout
    "Room": (0x78000, 2), "ScrollEdge": (0x78200, 8), "XScroll": (0x78A00, 2),
    "YScroll": (0x78C00, 2), "YPos": (0x78E00, 2), "XPos": (0x79000, 2),
    "CamY": (0x79200, 2), "CamX": (0x79400, 2), "Blockset": (0x79600, 1),
    "Floor": (0x79700, 1), "Dungeon": (0x79800, 1), "Door": (0x79900, 1),
    "LadderBG": (0x79A00, 1), "Scrolling": (0x79B00, 1), "ScrollQuad": (0x79C00, 1),
    "Exit": (0x79D00, 2), "Music": (0x79F00, 1), "Extra": (0x7A000, 1),
}

EXIT_ROW = 73
EXIT_TABLES = {                    # vanilla Bank $02 exit tables (79 rows), copied to OOSX at build
    "RoomId": (0x015D8A, 2), "MapId": (0x015E28, 1), "Vram": (0x015E77, 2),
    "YScroll": (0x015F15, 2), "XScroll": (0x015FB3, 2), "YPlayer": (0x016051, 2),
    "XPlayer": (0x0160EF, 2), "YCam": (0x01618D, 2), "XCam": (0x01622B, 2),
    "ScrollModY": (0x0162C9, 1), "ScrollModX": (0x016318, 1),
    "DoorType1": (0x016367, 2), "DoorType2": (0x016405, 2),
}

# $00FF header with stairs/holewarp cleared: bg2 0, palette $18, blockset $06 (cave),
# spriteset $05, no effect/tags.
ROOM_HEADER = bytes([0x00, 0x18, 0x06, 0x05, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00])
STREAM_HEADER = bytes([0xE1, 0x00])  # floor $E1, layout 0 (four walled quadrants)

T1 = p2.encode_type1_object
T3 = p2.encode_type3_object


def T2(oid: int, x: int, y: int) -> bytes:
    b0 = 0xFC | ((x >> 4) & 0x03)
    b1 = ((x & 0x0F) << 4) | ((y >> 2) & 0x0F)
    b2 = ((y & 0x03) << 6) | ((oid - 0x100) & 0x3F)
    return bytes((b0, b1, b2))


def room_objects() -> list[bytes]:
    # Layout 0 lower-right quadrant chamber (interior ~x34..61, y34..59); S8 exit at x46..49.
    return [
        T3(0xF99, 47, 41),                      # Gust Jar chest (chest-table row for $0147)
        T1(0x03D, 43, 40, 0), T1(0x03D, 51, 40, 0),  # lit statues flanking the chest
        T3(0xFAF, 39, 41), T3(0xFAF, 56, 41), T3(0xFAF, 39, 55), T3(0xFAF, 56, 55),
    ]


DOORS = [((8 << 4) | 1, 0x0E)]     # South pos 8, cave exit


def build_room_stream() -> tuple[bytes, int]:
    out = bytearray(STREAM_HEADER)
    for rec in room_objects():
        out += rec
    out += b"\xFF\xFF"             # end layer 0
    out += b"\xFF\xFF"             # end layer 1
    out += b"\xF0\xFF"             # layer 2 empty, door list follows
    door_off = len(out)
    for pb, tb in DOORS:
        out += bytes((pb, tb))
    out += b"\xFF\xFF"
    return bytes(out), door_off


# ----------------------------------------------------------------------------
# ROM helpers
# ----------------------------------------------------------------------------
def snes_to_pc(snes: int) -> int:
    return ((snes & 0x7F0000) >> 1) | (snes & 0x7FFF)


def pc_to_snes(pc: int) -> int:
    return 0x800000 | ((pc << 1) & 0x7F0000) | 0x8000 | (pc & 0x7FFF)


def u16(buf, pc):
    return struct.unpack_from("<H", buf, pc)[0]


def u24(buf, pc):
    return buf[pc] | (buf[pc + 1] << 8) | (buf[pc + 2] << 16)


class Writer:
    """Records every byte range written so the report can list exact PC spans."""

    def __init__(self, buf: bytearray):
        self.buf = buf
        self.ranges: list[tuple[int, int, str]] = []

    def put(self, pc: int, data: bytes, label: str) -> None:
        self.buf[pc:pc + len(data)] = data
        self.ranges.append((pc, pc + len(data), label))


def _last_used(buf, lo: int, hi: int) -> int:
    end = lo
    for i in range(hi - 1, lo - 1, -1):
        if buf[i] not in (0x00,):
            end = i + 1
            break
    return end


def _pointed_pcs(buf) -> list[int]:
    """PCs referenced by every room header/object/door pointer (v1 + v2 ext)."""
    out = []
    for r in range(0x140):
        p = u16(buf, HDR_TABLE_PC + r * 2)
        if p >= 0x8000:
            out.append(HDR_TABLE_PC + p - 0x8000)
        for base in (0x0F8000, 0x0F83C0):
            s = u24(buf, base + r * 3)
            if s not in (0, 0xFFFFFF) and (s & 0xFFFF) >= 0x8000:
                out.append(snes_to_pc(s))
    for i in range(16):
        p = u16(buf, EXT_HDR_PTRS_PC + i * 2)
        if p >= 0x8000:
            out.append(HDR_TABLE_PC + p - 0x8000)
        for base in (EXT_OBJ_PTRS_PC, EXT_DOOR_PTRS_PC):
            s = u24(buf, base + i * 3)
            if s:
                out.append(snes_to_pc(s))
    return out


def _alloc(buf, lo: int, hi: int, size: int, label: str) -> int:
    start = _last_used(buf, lo, hi)
    start = (start + 0xF) & ~0xF          # 16-byte aligned, leaves a zero gap after the last user
    if start == _last_used(buf, lo, hi):
        start += 0x10
    assert start + size <= hi, f"{label}: no room in 0x{lo:06X}..0x{hi:06X}"
    assert not any(buf[start:start + size]), f"{label}: target bytes not zero"
    for p in _pointed_pcs(buf):
        assert not (start <= p < start + size), f"{label}: a room pointer already targets 0x{p:06X}"
    return start


def _ow_entrance_ids(buf) -> set[int]:
    ids = {buf[snes_to_pc(0x1BBB73) + i] for i in range(129)}
    ext_pos = snes_to_pc(0x5E8100)
    ext_id = snes_to_pc(0x5E8200)
    for i in range(128):
        if u16(buf, ext_pos + i * 2) not in (0x0000, 0xFFFF):
            ids.add(buf[ext_id + i])
    ids |= {buf[snes_to_pc(0x1BB84C) + i] for i in range(19)}  # holes
    return ids


# ----------------------------------------------------------------------------
# Staging
# ----------------------------------------------------------------------------
OW_MAP = 0x22


def exit_fields(col: int, row: int, dx: int) -> dict[str, int]:
    """ZScream ExitOW auto math for a small (512x512) area; Link appears on the door."""
    mapx = (OW_MAP & 7) << 9
    mapy = (OW_MAP & 56) << 6
    area = 256
    xp = mapx + col * 16 + dx
    yp = mapy + row * 16 - 8
    xs = min(max(xp - 120, mapx), mapx + area)
    ys = min(max(yp - 80, mapy), mapy + area + 32)
    xc = min(max(xp + 7, mapx + 127), mapx + 127 + area)
    yc = min(max(yp + 31, mapy + 111), mapy + 143 + area)
    vram = (((ys - mapy) & 0xFFF0) << 3) | (((xs - mapx) & 0xFFF0) >> 3)
    return {"RoomId": ROOM, "MapId": OW_MAP, "Vram": vram, "YScroll": ys, "XScroll": xs,
            "YPlayer": yp, "XPlayer": xp, "YCam": yc, "XCam": xc, "ScrollModY": 0,
            "ScrollModX": 0, "DoorType1": 0, "DoorType2": 0}


def entrance_fields(buf) -> dict[str, bytes]:
    tpl = {k: bytes(buf[b + ENT_TEMPLATE * s:b + ENT_TEMPLATE * s + s]) for k, (b, s) in ENT_ARRAYS.items()}
    src_room = struct.unpack("<H", tpl["Room"])[0]
    assert src_room == 0x00FF, f"template entrance $1E now targets room 0x{src_room:03X}"
    dx = ((ROOM & 0xF) - (src_room & 0xF)) * 0x200
    dy = ((ROOM >> 4) - (src_room >> 4)) * 0x200
    f = dict(tpl)
    f["Room"] = struct.pack("<H", ROOM)
    for k, d in (("XScroll", dx), ("XPos", dx), ("YScroll", dy), ("YPos", dy)):
        f[k] = struct.pack("<H", struct.unpack("<H", tpl[k])[0] + d)
    se = bytearray(tpl["ScrollEdge"])       # qn fn qs fs (Y, 2/room) | qw fw qe fe (X)
    for i in range(4):
        se[i] = (se[i] + dy // 0x100) & 0xFF
        se[4 + i] = (se[4 + i] + dx // 0x100) & 0xFF
    f["ScrollEdge"] = bytes(se)
    f["Exit"] = b"\x00\x00"                 # no overworld door art to open on exit
    return f


def stage(raw: bytes, col: int, row: int, dx: int) -> tuple[bytes, dict]:
    buf = bytearray(raw)
    w = Writer(buf)

    # --- before-asserts -----------------------------------------------------
    assert buf[0x07FE80:0x07FE84] == b"OOSR", "OOSR metadata missing at $0F:FE80"
    ver = u16(buf, 0x07FE84)
    assert ver in (1, 2), f"unexpected OOSR version {ver}"
    assert u16(buf, EXT_HDR_PTRS_PC + IDX * 2) == 0, "room $0147 header pointer already set"
    assert u24(buf, EXT_OBJ_PTRS_PC + IDX * 3) == 0, "room $0147 object pointer already set"
    assert u24(buf, EXT_DOOR_PTRS_PC + IDX * 3) == 0, "room $0147 door pointer already set"
    assert not any(buf[DEKU_FOYER_PC[0]:DEKU_FOYER_PC[1]]) or u16(buf, EXT_HDR_PTRS_PC + 0x1E), \
        "Deku foyer reservation $22:FE80 dirty"
    chest_len = u16(buf, CHEST_LEN_PC)
    assert chest_len % 3 == 0 and 0 < chest_len < CHEST_RECORDS * 3, f"chest length {chest_len}"
    for i in range(chest_len // 3):
        assert u16(buf, CHEST_TABLE_PC + i * 3) & 0x7FFF != ROOM, "room $0147 already has a chest row"
    slot = chest_len // 3
    assert buf[CHEST_TABLE_PC + slot * 3:CHEST_TABLE_PC + slot * 3 + 3] == b"\xFF\xFF\xFF", "chest slot not padded"
    ent_now = {k: bytes(buf[b + ENT_ID * s:b + ENT_ID * s + s]) for k, (b, s) in ENT_ARRAYS.items()}
    assert ent_now["Room"] == b"\x00\x00" and ent_now["XPos"] == b"\x00\x00" and ent_now["YPos"] == b"\x00\x00" \
        and ent_now["Exit"] == b"\xFF\xFF", f"entrance ${ENT_ID:02X} is not blank"
    assert ENT_ID not in _ow_entrance_ids(buf), f"entrance ${ENT_ID:02X} already referenced by an OW/hole row"
    er = {k: int.from_bytes(buf[b + EXIT_ROW * s:b + EXIT_ROW * s + s], "little") for k, (b, s) in EXIT_TABLES.items()}
    assert er["RoomId"] == 0 and er["YPlayer"] == 0xFFFF and er["XPlayer"] == 0xFFFF, f"exit row {EXIT_ROW} in use: {er}"
    for i in range(79):
        assert u16(buf, EXIT_TABLES["RoomId"][0] + i * 2) != ROOM, "room $0147 already has an exit row"
    assert 0 <= col < 32 and 0 <= row < 32

    # --- room header + stream ----------------------------------------------
    blob, door_off = build_room_stream()
    hdr_pc = _alloc(buf, *HDR_ALLOC, 14, "header")
    w.put(hdr_pc, ROOM_HEADER, "room $0147 header")
    obj_pc = _alloc(buf, *A7_ALLOC, len(blob), "object stream")
    w.put(obj_pc, blob, "room $0147 object stream")
    w.put(EXT_HDR_PTRS_PC + IDX * 2, struct.pack("<H", 0x8000 + hdr_pc - HDR_TABLE_PC), "ExtHeaderPtrs[$0147]")
    w.put(EXT_OBJ_PTRS_PC + IDX * 3, pc_to_snes(obj_pc).to_bytes(3, "little"), "ExtObjPtrs[$0147]")
    w.put(EXT_DOOR_PTRS_PC + IDX * 3, pc_to_snes(obj_pc + door_off).to_bytes(3, "little"), "ExtDoorPtrs[$0147]")

    # --- chest row -----------------------------------------------------------
    w.put(CHEST_TABLE_PC + slot * 3, struct.pack("<HB", ROOM, GUST_JAR_RECEIPT), f"chest row {slot}")
    w.put(CHEST_LEN_PC, struct.pack("<H", chest_len + 3), "chest length $01:EBF6")

    # --- entrance $A1 ---------------------------------------------------------
    ent = entrance_fields(buf)
    for k, (b, s) in ENT_ARRAYS.items():
        if ent[k] != ent_now[k]:
            w.put(b + ENT_ID * s, ent[k], f"entrance ${ENT_ID:02X}.{k}")

    # --- exit row 73 ------------------------------------------------------------
    ex = exit_fields(col, row, dx)
    for k, (b, s) in EXIT_TABLES.items():
        data = ex[k].to_bytes(s, "little")
        if bytes(buf[b + EXIT_ROW * s:b + EXIT_ROW * s + s]) != data:
            w.put(b + EXIT_ROW * s, data, f"exit row {EXIT_ROW}.{k}")

    # --- readback ----------------------------------------------------------------
    assert buf[hdr_pc:hdr_pc + 14] == ROOM_HEADER
    assert snes_to_pc(u24(buf, EXT_OBJ_PTRS_PC + IDX * 3)) == obj_pc
    assert buf[snes_to_pc(u24(buf, EXT_DOOR_PTRS_PC + IDX * 3)):][:2] == bytes(DOORS[0])
    changed = sum(1 for a, b in zip(raw, buf) if a != b)
    tile_index = (row * 64 + col) * 2
    report = {
        "room": "0x0147", "chest": {"slot": slot, "receipt": "0x4D"},
        "header_snes": f"${pc_to_snes(hdr_pc) & 0xFFFFFF:06X}", "stream_snes": f"${pc_to_snes(obj_pc):06X}",
        "stream_bytes": len(blob), "entrance": f"0x{ENT_ID:02X}", "exit_row": EXIT_ROW,
        "exit": {k: f"0x{v:04X}" for k, v in ex.items()},
        "entrance_fields": {k: v.hex() for k, v in ent.items()},
        "ow_entrance_row_for_ow_toadstool": {"screen": "$0022", "tile_index": f"${tile_index:04X}",
                                             "entrance_id": f"${ENT_ID:02X}", "door_col": col, "door_row": row},
        "bytes_changed": changed,
        "ranges": [{"pc": f"0x{a:06X}", "end": f"0x{b:06X}", "label": l} for a, b, l in w.ranges],
    }
    for i, (x, y) in enumerate(zip(raw, buf)):
        if x != y:
            assert any(a <= i < b for a, b, _ in w.ranges), f"unrecorded write at 0x{i:06X}"
    return bytes(buf), report


def _guard_out(out: Path, base: Path) -> None:
    rp = out.resolve()
    s = str(rp)
    if any(t in s for t in FORBIDDEN) or str(rp).startswith(str(MAIN_CHECKOUT) + "/"):
        raise SystemExit(f"refusing to write {rp}")
    if rp == base.resolve():
        raise SystemExit("refusing to overwrite --base")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True, type=Path)
    ap.add_argument("--out", type=Path, help="write staged ROM here (omit for dry-run)")
    ap.add_argument("--door-col", type=int, default=None, help="OW $22 Tile16 column of the hollow-log door")
    ap.add_argument("--door-row", type=int, default=None, help="OW $22 Tile16 row of the hollow-log door")
    ap.add_argument("--player-dx", type=int, default=8, help="Link X offset from the door cell's left edge on exit")
    ap.add_argument("--report", type=Path)
    a = ap.parse_args(argv)
    if a.door_col is None or a.door_row is None:
        raise SystemExit("--door-col/--door-row required (toadstool-east's $22 hollow-log cell)")
    raw = a.base.read_bytes()
    base_sha = hashlib.sha256(raw).hexdigest()
    out_bytes, rep = stage(raw, a.door_col, a.door_row, a.player_dx)
    rep["base_sha256"] = base_sha
    rep["out_sha256"] = hashlib.sha256(out_bytes).hexdigest()
    rep["base_is_live_lineage"] = base_sha == LIVE_ROM_SHA
    if a.out:
        _guard_out(a.out, a.base)
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_bytes(out_bytes)
        assert hashlib.sha256(a.out.read_bytes()).hexdigest() == rep["out_sha256"]
        rep["out"] = str(a.out)
    text = json.dumps(rep, indent=2)
    if a.report:
        a.report.write_text(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
