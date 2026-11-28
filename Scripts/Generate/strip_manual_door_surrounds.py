#!/usr/bin/env python3
"""Audit and strip legacy manual door-surround objects adjacent to stored doors.

When Minish Cap full door frames (DFR1) are active, legacy manual surround
objects (Subtype 1: 005/006/065/066 and single-span 03A/03B/076/077/081/082)
drawn beside stored doors clash with the 6x4 / 4x6 DFR1 frame art.

Usage:
  python3 Scripts/Generate/strip_manual_door_surrounds.py --rom Roms/oos168x.sfc --audit-json /tmp/audit.json
  python3 Scripts/Generate/strip_manual_door_surrounds.py --in-rom in.sfc --out-rom out.sfc --rooms 04A,00B,01A
  python3 Scripts/Generate/strip_manual_door_surrounds.py --in-rom in.sfc --out-rom out.sfc --groups d1,d6_goron_f1,d6_goron_lower
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Scripts/Generate"))

import gen_wall_profiles as gwp  # noqa: E402

WALL_PROFILES_JSON = REPO / "Dungeons/Data/wall_profiles/wall_profiles.json"

# PC offset of vanilla DoorTilemapPositions ($00:997E, N/S/W/E x 12 positions).
DOOR_POS_TABLE_PC = 0x197E

# Surround object IDs: 005/006/065/066 are dedicated door-surround frames;
# 03A/03B/076/077/081/082 can also be architectural walls/pillars, so we only
# match them when size <= 1 and directly flanking a stored door.
DEDICATED_SURROUND_IDS = frozenset({0x05, 0x06, 0x65, 0x66})
TRIM_SURROUND_IDS = frozenset({0x3A, 0x3B, 0x76, 0x77, 0x81, 0x82})
ALL_SURROUND_IDS = DEDICATED_SURROUND_IDS | TRIM_SURROUND_IDS

# Doors at these types never emit a wall frame (void / trap / stair-only / bombable?).
# Note: in D1 & D6 we strip surrounds next to ALL stored door records except
# lower-layer-only markers if absent on BG1, or standard wall-mounted doors.
SKIP_DOOR_TYPES = frozenset({0x12, 0x14, 0x16})  # exit/warp markers without frames


def snes_to_pc(addr: int) -> int:
    return (((addr >> 16) & 0x7F) << 15) | (addr & 0x7FFF)


def load_door_tilemap_coords(rom: bytes) -> dict[tuple[int, int], tuple[int, int]]:
    """Return {(dir, pos): (tile_x, tile_y)} for dir in 0..3, pos in 0..11."""
    coords: dict[tuple[int, int], tuple[int, int]] = {}
    for d in range(4):
        base = DOOR_POS_TABLE_PC + d * 24
        for pos in range(12):
            off = struct.unpack_from("<H", rom, base + pos * 2)[0]
            tx = (off & 0x7E) >> 1
            ty = (off >> 7) & 0x3F
            coords[(d, pos)] = (tx, ty)
    return coords


def expanded_door_faces(door_word: int, coords: dict[tuple[int, int], tuple[int, int]]) -> list[tuple[int, int, int, int]]:
    """Return [(dir, pos, tx, ty), ...] including opposite split-wall face."""
    dtype = (door_word >> 8) & 0xFF
    if dtype in SKIP_DOOR_TYPES:
        return []
    direction = door_word & 0x03
    pos = (door_word >> 4) & 0x0F
    if pos >= 12:
        return []
    faces: list[tuple[int, int, int, int]] = []
    if (direction, pos) in coords:
        tx, ty = coords[(direction, pos)]
        faces.append((direction, pos, tx, ty))
    # North (0) and West (2) dividing-wall positions 6..11 also draw the opposite
    # South (1) / East (3) face at pos - 6 on the same dividing wall.
    if direction in (0, 2) and pos >= 6:
        opp_dir = direction + 1
        opp_pos = pos - 6
        if (opp_dir, opp_pos) in coords:
            otx, oty = coords[(opp_dir, opp_pos)]
            faces.append((opp_dir, opp_pos, otx, oty))
    return faces


def is_door_adjacent_surround(
    oid: int,
    x: int,
    y: int,
    size: int,
    faces: list[tuple[int, int, int, int]],
) -> tuple[bool, tuple[int, int, int, int] | None]:
    """Check if object (oid, x, y, size) is a manual surround flanking any stored door face."""
    if oid not in ALL_SURROUND_IDS or size > 1:
        return False, None
    for f in faces:
        direction, _pos, tx, ty = f
        if direction == 0:  # North: jambs sit at y in {ty-1, ty, ty+1} flanking x in {tx-1..tx-2, tx+3..tx+4}
            if oid in (0x05, 0x06, 0x3A, 0x3B) and abs(y - (ty - 1)) <= 1 and (abs(x - (tx - 1)) <= 1 or abs(x - (tx + 3)) <= 1):
                return True, f
        elif direction == 1:  # South: jambs sit on inner side (y == ty+1) or outer (ty-1..ty+1)
            if oid in (0x05, 0x06, 0x3A, 0x3B) and abs(y - (ty + 1)) <= 1 and (abs(x - (tx - 1)) <= 1 or abs(x - (tx + 3)) <= 1):
                return True, f
        elif direction == 2:  # West: jambs sit at x == tx-1 flanking y in {ty-1, ty+3}
            if oid in (0x65, 0x66, 0x76, 0x77, 0x81, 0x82) and abs(x - (tx - 1)) <= 1 and (abs(y - (ty - 1)) <= 1 or abs(y - (ty + 3)) <= 1):
                return True, f
        elif direction == 3:  # East: jambs sit at x == tx+1 flanking y in {ty-1, ty+3}
            if oid in (0x65, 0x66, 0x76, 0x77, 0x81, 0x82) and abs(x - (tx + 1)) <= 1 and (abs(y - (ty - 1)) <= 1 or abs(y - (ty + 3)) <= 1):
                return True, f
    return False, None


def parse_room_stream(rom: bytes, start_pc: int) -> dict[str, Any]:
    """Parse raw object/door stream starting at header floor/layout bytes (start_pc)."""
    pos = start_pc
    floor_byte = rom[pos]
    layout_byte = rom[pos + 1]
    pos += 2
    layers: list[list[bytes]] = [[], [], []]
    doors: list[int] = []
    door_layer: int | None = None
    layer = 0
    while layer < 3 and pos + 2 <= len(rom):
        b0, b1 = rom[pos], rom[pos + 1]
        if b0 == 0xFF and b1 == 0xFF:
            pos += 2
            layer += 1
            continue
        if b0 == 0xF0 and b1 == 0xFF:
            pos += 2
            door_layer = layer
            while pos + 2 <= len(rom):
                d0, d1 = rom[pos], rom[pos + 1]
                if d0 == 0xFF and d1 == 0xFF:
                    pos += 2
                    layer += 1
                    break
                doors.append(d0 | (d1 << 8))
                pos += 2
            continue
        if pos + 3 > len(rom):
            raise ValueError(f"truncated object record at PC 0x{pos:X}")
        b2 = rom[pos + 2]
        if b2 == 0xF7:
            rec = rom[pos : pos + 5]
            pos += 5
        else:
            rec = rom[pos : pos + 3]
            pos += 3
        layers[layer].append(rec)
    if layer < 3:
        raise ValueError(f"missing room stream terminators starting at PC 0x{start_pc:X}")
    return {
        "start_pc": start_pc,
        "end_pc": pos,
        "floor_byte": floor_byte,
        "layout_byte": layout_byte,
        "layers": layers,
        "door_layer": door_layer,
        "doors": doors,
    }


def serialize_room_stream(parsed: dict[str, Any]) -> bytes:
    """Re-encode parsed room object + door stream cleanly in ALTTP native format."""
    out = bytearray([parsed["floor_byte"], parsed["layout_byte"]])
    for layer in range(3):
        for rec in parsed["layers"][layer]:
            out.extend(rec)
        if parsed["door_layer"] == layer:
            out.extend(b"\xF0\xFF")
            for dw in parsed["doors"]:
                out.extend(struct.pack("<H", dw))
        out.extend(b"\xFF\xFF")
    return bytes(out)


def decode_subtype1_coords(rec: bytes) -> tuple[int, int, int, int] | None:
    if len(rec) != 3:
        return None
    b0, b1, b2 = rec[0], rec[1], rec[2]
    if b2 >= 0xF7 or (b2 & 0xFC) == 0xFC:
        return None
    x = (b0 >> 2) & 0x3F
    y = (b1 >> 2) & 0x3F
    size = ((b0 & 0x03) << 2) | (b1 & 0x03)
    return b2, x, y, size


def audit_rom(rom: bytes, room_ids: list[int] | None = None) -> dict[str, Any]:
    coords = load_door_tilemap_coords(rom)
    wp = json.loads(WALL_PROFILES_JSON.read_text())
    room_to_group = {}
    for grp in wp["groups"]:
        for r in grp["rooms"]:
            room_to_group[int(r, 16)] = {"group": grp["name"], "profile": grp["profile"]}

    target_rooms = room_ids if room_ids is not None else list(range(296))
    state_ptrs: dict[int, list[int]] = {}
    try:
        tbl = gwp.room_object_table(rom, target_rooms)
    except ValueError as exc:
        if "D4 state-specific" not in str(exc):
            raise
        tbl, state_ptrs = gwp._d4_state_room_pointers(rom)
    report: dict[str, Any] = {"rooms": {}, "by_group": {}}

    for r in target_rooms:
        if r in state_ptrs:
            ptr = state_ptrs[r][0]
        else:
            p = snes_to_pc(tbl + 3 * r)
            ptr = int.from_bytes(rom[p : p + 3], "little")
        parsed = parse_room_stream(rom, snes_to_pc(ptr))
        faces = [f for dw in parsed["doors"] for f in expanded_door_faces(dw, coords)]
        matched: list[dict[str, Any]] = []
        for layer_idx, recs in enumerate(parsed["layers"]):
            for idx, rec in enumerate(recs):
                dec = decode_subtype1_coords(rec)
                if dec is None:
                    continue
                oid, x, y, sz = dec
                ok, face = is_door_adjacent_surround(oid, x, y, sz, faces)
                if ok and face is not None:
                    matched.append({
                        "layer": layer_idx,
                        "index": idx,
                        "oid": f"0x{oid:02X}",
                        "x": x,
                        "y": y,
                        "size": sz,
                        "door_dir": face[0],
                        "door_pos": face[1],
                    })
        if matched:
            ginfo = room_to_group.get(r, {"group": "unassigned", "profile": None})
            report["rooms"][f"0x{r:03X}"] = {
                "group": ginfo["group"],
                "profile": ginfo["profile"],
                "ptr": f"${ptr:06X}",
                "door_count": len(parsed["doors"]),
                "matched_surrounds": matched,
            }
            bg = report["by_group"].setdefault(ginfo["group"], {"rooms": [], "count": 0})
            bg["rooms"].append(f"0x{r:03X}")
            bg["count"] += len(matched)
    report["total_rooms_with_surrounds"] = len(report["rooms"])
    report["total_matched_objects"] = sum(len(v["matched_surrounds"]) for v in report["rooms"].values())
    return report


def strip_rom(in_rom: Path, out_rom: Path, rooms: set[int]) -> dict[str, Any]:
    data = bytearray(in_rom.read_bytes())
    coords = load_door_tilemap_coords(data)
    tbl = gwp.room_object_table(data, sorted(rooms))

    # Guard against stripping one room whose stream pointer is aliased by an unselected room.
    all_ptrs: dict[int, list[int]] = {}
    for r in range(296):
        p = snes_to_pc(tbl + 3 * r)
        ptr = int.from_bytes(data[p : p + 3], "little")
        all_ptrs.setdefault(ptr, []).append(r)

    removed_total = 0
    modified_rooms: list[str] = []
    for r in sorted(rooms):
        p = snes_to_pc(tbl + 3 * r)
        ptr = int.from_bytes(data[p : p + 3], "little")
        aliases = set(all_ptrs.get(ptr, [r]))
        if not aliases.issubset(rooms):
            raise RuntimeError(
                f"Room 0x{r:03X} shares object pointer ${ptr:06X} with unselected room(s) "
                f"{[f'0x{a:03X}' for a in sorted(aliases - rooms)]}"
            )
        parsed = parse_room_stream(data, snes_to_pc(ptr))
        faces = [f for dw in parsed["doors"] for f in expanded_door_faces(dw, coords)]
        room_removed = 0
        new_layers: list[list[bytes]] = []
        for recs in parsed["layers"]:
            kept: list[bytes] = []
            for rec in recs:
                dec = decode_subtype1_coords(rec)
                if dec is not None:
                    ok, _ = is_door_adjacent_surround(*dec, faces)
                    if ok:
                        room_removed += 1
                        continue
                kept.append(rec)
            new_layers.append(kept)
        if room_removed == 0:
            continue
        parsed["layers"] = new_layers
        rebuilt = serialize_room_stream(parsed)
        orig_len = parsed["end_pc"] - parsed["start_pc"]
        if len(rebuilt) > orig_len:
            raise AssertionError(f"Rebuilt stream grew unexpectedly in room 0x{r:03X}")
        # Write in place (zero pointer relocation needed since len(rebuilt) <= orig_len).
        data[parsed["start_pc"] : parsed["start_pc"] + len(rebuilt)] = rebuilt
        if len(rebuilt) < orig_len:
            data[parsed["start_pc"] + len(rebuilt) : parsed["end_pc"]] = b"\xFF" * (orig_len - len(rebuilt))
        removed_total += room_removed
        modified_rooms.append(f"0x{r:03X}")

    out_rom.parent.mkdir(parents=True, exist_ok=True)
    out_rom.write_bytes(data)
    return {
        "modified_rooms": modified_rooms,
        "removed_objects": removed_total,
        "out_rom": str(out_rom),
    }


def _parse_rooms(spec: str | None, groups: str | None) -> set[int]:
    out: set[int] = set()
    if spec:
        for tok in spec.split(","):
            tok = tok.strip()
            if tok:
                out.add(int(tok.lstrip("$"), 16))
    if groups:
        wp = json.loads(WALL_PROFILES_JSON.read_text())
        wanted = {g.strip() for g in groups.split(",") if g.strip()}
        by_name = {g["name"]: g for g in wp["groups"]}
        for gname in wanted:
            if gname not in by_name:
                raise SystemExit(f"Unknown wall_profiles group: {gname}")
            for r in by_name[gname]["rooms"]:
                out.add(int(r, 16))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Audit/strip legacy door-surround objects.")
    ap.add_argument("--rom", type=Path, help="Input ROM for audit")
    ap.add_argument("--audit-json", type=Path, help="Write full audit report JSON")
    ap.add_argument("--in-rom", type=Path, help="Input ROM for stripping")
    ap.add_argument("--out-rom", type=Path, help="Output ROM for stripping (required with --in-rom)")
    ap.add_argument("--rooms", help="Comma-separated hex room IDs (e.g. 04A,00B,01A)")
    ap.add_argument("--groups", help="Comma-separated wall_profiles groups (e.g. d1,d6_goron_f1)")
    args = ap.parse_args()

    if args.audit_json:
        rom_path = args.rom or args.in_rom
        if not rom_path:
            ap.error("--audit-json requires --rom")
        rooms = sorted(_parse_rooms(args.rooms, args.groups)) if (args.rooms or args.groups) else None
        rep = audit_rom(rom_path.read_bytes(), rooms)
        args.audit_json.parent.mkdir(parents=True, exist_ok=True)
        args.audit_json.write_text(json.dumps(rep, indent=1) + "\n")
        print(f"[ok] Audited -> {rep['total_rooms_with_surrounds']} rooms, {rep['total_matched_objects']} door surrounds")
        for grp, info in sorted(rep["by_group"].items()):
            print(f"  {grp:24s}: {info['count']:3d} objs across {len(info['rooms'])} rooms")
        return 0

    if args.in_rom:
        if not args.out_rom:
            ap.error("--in-rom requires --out-rom")
        rooms = _parse_rooms(args.rooms, args.groups)
        if not rooms:
            ap.error("Specify --rooms or --groups with --in-rom")
        res = strip_rom(args.in_rom, args.out_rom, rooms)
        print(f"[ok] Stripped {res['removed_objects']} door surrounds from {len(res['modified_rooms'])} rooms -> {res['out_rom']}")
        return 0

    ap.error("Specify --audit-json or --in-rom")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
