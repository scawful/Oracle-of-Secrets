#!/usr/bin/env python3
"""Read-only ROM census & validator for Oracle of Secrets Minish usage.

Audits:
  1. All 192 Overworld + Special Overworld maps ($00..$BF):
     - TileType $64 (Minish portal) placements, Tile16 IDs, and quadrant signatures
     - Single-quad / asymmetric $64 stumps (e.g., LW 0x78D, Abyss 0x142)
     - Non-stump architectural false-positive $64 tiles (e.g., $90 0x6DA/0x6F2,
       $AD 0xE79/0xE7B reusing Tile8 0x01D)
     - TileType $65 (Minish passable / path) map coverage
  2. All Underworld rooms ($000..OOSR capacity, 320-336 rooms):
     - 0x011C Minish Pots (with coordinates, layer, subtype)
     - 0x006E ExpandedObject3 custom Minish objects (by subtype)
     - Tag $36 (54) RoomTag_MinishShutterDoor (plus Tag $34 crumble-floor context)
     - Mushroom Grotto (D1) reused 0x0104..0x0107 cannonball-hole wall emitters

Supports `--json` output and strict exit-code policy gates.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Overworld", "Scripts/Build", "Scripts/Tools", "Scripts/Generate"):
    _p = str(REPO_ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_ow_grammar as owg  # noqa: E402
from dungeon_room_layout import RoomLayout, lorom_span  # noqa: E402
import gen_wall_profiles as gwp  # noqa: E402

SCHEMA_ID = "oos.audit_minish_usage.v1"

KNOWN_STUMP_TILE16_IDS: frozenset[int] = frozenset({0x78D, 0x142})
KNOWN_GUARDED_FALSE_POSITIVE_AREAS: frozenset[int] = frozenset({0x90, 0xAD})
KNOWN_FALSE_POSITIVE_TILE16_IDS: frozenset[int] = frozenset({0x6DA, 0x6F2, 0xE79, 0xE7B})
KNOWN_SKY_ARCH_64_TILE16_IDS: frozenset[int] = frozenset({0x163, 0x1A5})  # Map 0x87 roof gable (SkyTileTypes char $0F9)

POT_OBJECT_ID = 0x011C
CUSTOM_MINISH_OBJECT_ID = 0x006E
CANNONBALL_HOLE_IDS: frozenset[int] = frozenset({0x0104, 0x0105, 0x0106, 0x0107})
TAG_MINISH_SHUTTER = 0x36  # 54: RoomTag_MinishShutterDoor
TAG_CRUMBLE_FLOOR = 0x34   # 52: CrumbleFloorTag_Main ($05 weight-immune)

DEFAULT_MUSHROOM_GROTTO_ROOMS: frozenset[int] = frozenset(
    {0x009, 0x00A, 0x00B, 0x019, 0x01A, 0x02A, 0x02B}
)

# OOSR v2 extended object pointer table ($22:FE20..$22:FE4F for rooms $0140..$014F)
OOSR2_EXT_OBJ_PTRS_SNES = 0x22FE20
OOSR2_EXT_BASE = 0x0140


@dataclass(frozen=True)
class DecodedRoomObject:
    obj_id: int
    x: int
    y: int
    size: int
    subtype: int
    layer: int


def snes_to_pc(addr: int) -> int:
    return ((addr & 0x7F0000) >> 1) | (addr & 0x7FFF)


def read24(data: bytes, off: int) -> int:
    return data[off] | (data[off + 1] << 8) | (data[off + 2] << 16)


def decode_room_object(b1: int, b2: int, b3: int, layer: int) -> DecodedRoomObject:
    """Decode 3-byte ALTTP room object record (matching Yaze room_object.cc)."""
    if b1 >= 0xFC:
        obj_id = (b3 & 0x3F) | 0x100
        x = ((b2 & 0xF0) >> 4) | ((b1 & 0x03) << 4)
        y = ((b2 & 0x0F) << 2) | ((b3 & 0xC0) >> 6)
        size = 0
        subtype = 2
    elif b3 >= 0xF8:
        obj_id = (b3 << 4) | 0x80 | (((b2 & 0x03) << 2) | (b1 & 0x03))
        x = (b1 & 0xFC) >> 2
        y = (b2 & 0xFC) >> 2
        size = ((b1 & 0x03) << 2) | (b2 & 0x03)
        subtype = 3
    else:
        obj_id = b3
        x = (b1 & 0xFC) >> 2
        y = (b2 & 0xFC) >> 2
        size = ((b1 & 0x03) << 2) | (b2 & 0x03)
        subtype = 1
    return DecodedRoomObject(
        obj_id=obj_id,
        x=x,
        y=y,
        size=size,
        subtype=subtype,
        layer=layer,
    )


def resolve_room_object_stream_pc(rom: bytes, room_id: int, layout: RoomLayout) -> int | None:
    """Resolve PC offset of a room's object stream across vanilla/OOSR v1/OOSR v2 ROMs."""
    if not (0 <= room_id < layout.count):
        return None
    if room_id >= OOSR2_EXT_BASE:
        ext_table_pc = snes_to_pc(OOSR2_EXT_OBJ_PTRS_SNES)
        slot_pc = ext_table_pc + (room_id - OOSR2_EXT_BASE) * 3
        if slot_pc + 3 > len(rom):
            return None
        snes_ptr = read24(rom, slot_pc)
    else:
        try:
            obj_table_snes = gwp.room_object_table(rom, [])
            obj_table_pc = snes_to_pc(obj_table_snes)
        except ValueError:
            # Fallback to standard vanilla/Yaze pointer operand at $01:874C ($874C PC)
            if 0x874F > len(rom):
                return None
            obj_table_pc = snes_to_pc(read24(rom, 0x874C))
        slot_pc = obj_table_pc + room_id * 3
        if slot_pc + 3 > len(rom):
            return None
        snes_ptr = read24(rom, slot_pc)

    if snes_ptr == 0 or (snes_ptr & 0xFFFF) < 0x8000 or ((snes_ptr >> 16) & 0x7F) >= 0x7E:
        return None
    try:
        stream_pc = lorom_span(rom, snes_ptr, 4)
    except ValueError:
        return None
    return stream_pc


def parse_room_objects(rom: bytes, stream_pc: int) -> list[DecodedRoomObject]:
    """Parse 3-layer object stream (skipping 2 floor/layout bytes and 0xF0FF door list)."""
    pos = stream_pc + 2
    layer = 0
    in_door_list = False
    out: list[DecodedRoomObject] = []
    guard = 0
    while pos + 1 < len(rom) and guard < 0x4000:
        guard += 1
        b1 = rom[pos]
        b2 = rom[pos + 1]
        if b1 == 0xFF and b2 == 0xFF:
            pos += 2
            layer += 1
            in_door_list = False
            if layer >= 3:
                break
            continue
        if b1 == 0xF0 and b2 == 0xFF:
            pos += 2
            in_door_list = True
            continue
        if in_door_list:
            pos += 2
            continue
        if pos + 2 >= len(rom):
            break
        b3 = rom[pos + 2]
        pos += 3
        out.append(decode_room_object(b1, b2, b3, layer))
    return out


def scan_overworld(
    rom: bytes,
    *,
    root: Path = REPO_ROOT,
    max_maps: int | None = None,
) -> dict[str, Any]:
    """Scan all Overworld + Special Overworld maps ($00..$BF) for $64 and $65 TileTypes."""
    ctx = owg.GrammarContext(rom, root=root)
    capacity = min(ctx.capacity, max_maps) if max_maps is not None else ctx.capacity

    tile64_placements: list[dict[str, Any]] = []
    single_quad_stumps: list[dict[str, Any]] = []
    full_quad_portals: list[dict[str, Any]] = []
    false_positive_64: list[dict[str, Any]] = []
    unrecognized_64: list[dict[str, Any]] = []
    tile65_maps: list[dict[str, Any]] = []
    tile16_64_catalog: dict[int, dict[str, Any]] = {}

    for map_id in range(capacity):
        grid = ctx.screen_grid(map_id)
        cnt_65 = 0
        mixed_65_tiles: set[str] = set()
        for ty, row in enumerate(grid):
            for tx, tid in enumerate(row):
                qs = ctx.tile16_quadrant_types(map_id, tid)
                if 0x64 in qs:
                    q_hex = [f"0x{q:02X}" for q in qs]
                    q64_count = sum(1 for q in qs if q == 0x64)
                    entry = {
                        "map": f"0x{map_id:02X}",
                        "map_id": map_id,
                        "map_name": ctx.map_label(map_id),
                        "tx": tx,
                        "ty": ty,
                        "tile16": f"0x{tid:03X}",
                        "tile16_id": tid,
                        "quadrants": q_hex,
                        "q64_count": q64_count,
                    }
                    tile64_placements.append(entry)
                    tile16_64_catalog[tid] = {
                        "tile16": f"0x{tid:03X}",
                        "quadrants": q_hex,
                        "q64_count": q64_count,
                    }
                    if tid in KNOWN_STUMP_TILE16_IDS:
                        if q64_count < 4:
                            single_quad_stumps.append(entry)
                        else:
                            full_quad_portals.append(entry)
                    elif q64_count == 4:
                        full_quad_portals.append(entry)
                    elif map_id in KNOWN_GUARDED_FALSE_POSITIVE_AREAS or tid in KNOWN_FALSE_POSITIVE_TILE16_IDS:
                        entry_fp = dict(entry)
                        entry_fp["guarded_in_engine"] = map_id in KNOWN_GUARDED_FALSE_POSITIVE_AREAS
                        entry_fp["reason"] = "Architectural Tile8 0x01D reuse (non-portal wall/arch)"
                        false_positive_64.append(entry_fp)
                    elif map_id == 0x87 and tid in KNOWN_SKY_ARCH_64_TILE16_IDS:
                        entry_fp = dict(entry)
                        entry_fp["guarded_in_engine"] = False
                        entry_fp["reachable"] = False
                        entry_fp["reason"] = "SkyTileTypes char 0x0F9 on Wind Palace roof gable (unreachable)"
                        false_positive_64.append(entry_fp)
                    else:
                        unrecognized_64.append(entry)
                if 0x65 in qs:
                    cnt_65 += 1
                    if not all(q == 0x65 for q in qs):
                        mixed_65_tiles.add(f"0x{tid:03X}")

        if cnt_65 > 0:
            tile65_maps.append(
                {
                    "map": f"0x{map_id:02X}",
                    "map_id": map_id,
                    "map_name": ctx.map_label(map_id),
                    "tile16_count": cnt_65,
                    "mixed_tile16s": sorted(mixed_65_tiles),
                }
            )

    return {
        "map_capacity": capacity,
        "tile64_total": len(tile64_placements),
        "tile64_tile16_catalog": [tile16_64_catalog[k] for k in sorted(tile16_64_catalog)],
        "tile64_placements": tile64_placements,
        "single_quad_stump_count": len(single_quad_stumps),
        "single_quad_stumps": single_quad_stumps,
        "full_quad_portal_count": len(full_quad_portals),
        "full_quad_portals": full_quad_portals,
        "false_positive_64_count": len(false_positive_64),
        "false_positive_64": false_positive_64,
        "unrecognized_64_count": len(unrecognized_64),
        "unrecognized_64": unrecognized_64,
        "tile65_map_count": len(tile65_maps),
        "tile65_maps": tile65_maps,
    }


def scan_underworld(
    rom: bytes,
    *,
    d1_rooms: frozenset[int] = DEFAULT_MUSHROOM_GROTTO_ROOMS,
) -> dict[str, Any]:
    """Scan all Underworld rooms ($000..OOSR capacity) for Minish pots, 0x6E, Tag $36, and D1 holes."""
    layout = RoomLayout.read(rom)
    room_count = layout.count

    pot_rooms: dict[int, list[dict[str, Any]]] = defaultdict(list)
    obj6e_rooms: dict[int, list[dict[str, Any]]] = defaultdict(list)
    tag36_rooms: list[dict[str, Any]] = []
    tag34_rooms: list[dict[str, Any]] = []
    d1_cannonball_holes: dict[int, list[dict[str, Any]]] = defaultdict(list)
    all_cannonball_hole_rooms: set[int] = set()
    unreadable_streams: list[str] = []

    for room_id in range(room_count):
        try:
            hdr_pc = layout.header_pc(rom, room_id)
        except ValueError:
            hdr_pc = None

        if hdr_pc is not None:
            tag1 = rom[hdr_pc + 5]
            tag2 = rom[hdr_pc + 6]
            if TAG_MINISH_SHUTTER in (tag1, tag2):
                tag36_rooms.append(
                    {
                        "room": f"0x{room_id:03X}",
                        "room_id": room_id,
                        "tag1": tag1,
                        "tag2": tag2,
                    }
                )
            if TAG_CRUMBLE_FLOOR in (tag1, tag2):
                tag34_rooms.append(
                    {
                        "room": f"0x{room_id:03X}",
                        "room_id": room_id,
                        "tag1": tag1,
                        "tag2": tag2,
                    }
                )

        stream_pc = resolve_room_object_stream_pc(rom, room_id, layout)
        if stream_pc is None:
            if room_id < OOSR2_EXT_BASE:
                unreadable_streams.append(f"0x{room_id:03X}")
            continue

        objs = parse_room_objects(rom, stream_pc)
        for obj in objs:
            if obj.obj_id == POT_OBJECT_ID:
                pot_rooms[room_id].append(
                    {"x": obj.x, "y": obj.y, "layer": obj.layer, "size": obj.size}
                )
            elif obj.obj_id == CUSTOM_MINISH_OBJECT_ID:
                # For Type-1 custom object 0x6E, subtype is stored in size field ((b1&3)<<2)|(b2&3)
                obj6e_rooms[room_id].append(
                    {"x": obj.x, "y": obj.y, "layer": obj.layer, "custom_subtype": obj.size}
                )
            elif obj.obj_id in CANNONBALL_HOLE_IDS:
                all_cannonball_hole_rooms.add(room_id)
                if room_id in d1_rooms:
                    d1_cannonball_holes[room_id].append(
                        {"object_id": f"0x{obj.obj_id:03X}", "x": obj.x, "y": obj.y, "layer": obj.layer}
                    )

    pot_total = sum(len(v) for v in pot_rooms.values())
    obj6e_total = sum(len(v) for v in obj6e_rooms.values())
    d1_hole_total = sum(len(v) for v in d1_cannonball_holes.values())

    return {
        "oosr_version": layout.version,
        "room_capacity": room_count,
        "unreadable_base_streams": unreadable_streams,
        "pot_011c_room_count": len(pot_rooms),
        "pot_011c_total": pot_total,
        "pot_011c_rooms": [
            {
                "room": f"0x{rid:03X}",
                "room_id": rid,
                "count": len(items),
                "instances": items,
            }
            for rid, items in sorted(pot_rooms.items())
        ],
        "obj_006e_room_count": len(obj6e_rooms),
        "obj_006e_total": obj6e_total,
        "obj_006e_rooms": [
            {
                "room": f"0x{rid:03X}",
                "room_id": rid,
                "count": len(items),
                "instances": items,
            }
            for rid, items in sorted(obj6e_rooms.items())
        ],
        "tag_36_room_count": len(tag36_rooms),
        "tag_36_rooms": tag36_rooms,
        "tag_34_room_count": len(tag34_rooms),
        "tag_34_rooms": tag34_rooms,
        "d1_cannonball_hole_room_count": len(d1_cannonball_holes),
        "d1_cannonball_hole_total": d1_hole_total,
        "d1_cannonball_holes": [
            {
                "room": f"0x{rid:03X}",
                "room_id": rid,
                "count": len(items),
                "instances": items,
            }
            for rid, items in sorted(d1_cannonball_holes.items())
        ],
        "all_cannonball_hole_room_count": len(all_cannonball_hole_rooms),
    }


def audit_rom(
    rom: bytes,
    *,
    rom_label: str = "",
    root: Path = REPO_ROOT,
    max_ow_maps: int | None = None,
    d1_rooms: frozenset[int] = DEFAULT_MUSHROOM_GROTTO_ROOMS,
) -> dict[str, Any]:
    """Run complete Overworld + Underworld Minish audit on a ROM buffer."""
    ow = scan_overworld(rom, root=root, max_maps=max_ow_maps)
    uw = scan_underworld(rom, d1_rooms=d1_rooms)

    findings: list[dict[str, Any]] = []
    if ow["unrecognized_64_count"] > 0:
        findings.append(
            {
                "severity": "ERROR",
                "code": "UNRECOGNIZED_64",
                "message": (
                    f"{ow['unrecognized_64_count']} Overworld TileType $64 placement(s) outside "
                    "known stump/guarded false-positive catalogs"
                ),
            }
        )
    if ow["single_quad_stump_count"] > 0:
        findings.append(
            {
                "severity": "WARN",
                "code": "SINGLE_QUAD_STUMP",
                "message": (
                    f"{ow['single_quad_stump_count']} Overworld stump placements use a single-$64 quadrant "
                    "(requires MinishHop_ProbeOW rim probing until 4-way Tile16 upgrade)"
                ),
            }
        )
    if ow["false_positive_64_count"] > 0:
        unguarded_reachable = [
            e for e in ow["false_positive_64"]
            if not e.get("guarded_in_engine") and e.get("reachable", True)
        ]
        sev = "ERROR" if unguarded_reachable else "INFO"
        findings.append(
            {
                "severity": sev,
                "code": "ARCHITECTURAL_64_FALSE_POSITIVE",
                "message": (
                    f"{ow['false_positive_64_count']} architectural $64 overlap(s) on "
                    f"{sorted({e['map'] for e in ow['false_positive_64']})} "
                    "(0x90/0xAD guarded in MinishHop; 0x87 roof gable unreachable)"
                ),
            }
        )
    if uw["d1_cannonball_hole_total"] > 0:
        findings.append(
            {
                "severity": "WARN",
                "code": "D1_CANNONBALL_HOLE_REUSE",
                "message": (
                    f"Mushroom Grotto (D1) reuses {uw['d1_cannonball_hole_total']} vanilla 0x0104-0x0107 "
                    f"cannonball holes across {uw['d1_cannonball_hole_room_count']} room(s)"
                ),
            }
        )

    return {
        "schema": SCHEMA_ID,
        "rom": rom_label,
        "rom_sha256": hashlib.sha256(rom).hexdigest(),
        "rom_size": len(rom),
        "overworld": ow,
        "underworld": uw,
        "findings": findings,
    }


def _parse_room_set(spec: str) -> frozenset[int]:
    out: set[int] = set()
    for tok in spec.split(","):
        t = tok.strip()
        if not t:
            continue
        if t.startswith("$"):
            out.add(int(t[1:], 16))
        else:
            out.add(int(t, 0))
    return frozenset(out)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rom", type=Path, required=True, help="Path to ROM (.sfc) to audit (read-only)")
    ap.add_argument("--max-ow-maps", type=int, default=None, help="Optional cap on OW maps scanned (default: full 192)")
    ap.add_argument(
        "--d1-rooms",
        default="0x09,0x0A,0x0B,0x19,0x1A,0x2A,0x2B",
        help="Comma-separated Mushroom Grotto room IDs to inspect for 0x0104-0x0107 reuse",
    )
    ap.add_argument("--json", action="store_true", help="Emit structured JSON report to stdout")
    ap.add_argument(
        "--strict-unrecognized-64",
        action="store_true",
        help="Exit non-zero if any unrecognized Overworld TileType $64 tile is found",
    )
    ap.add_argument(
        "--fail-on-single-quad-stumps",
        action="store_true",
        help="Exit non-zero if single-quadrant $64 stumps exist",
    )
    ap.add_argument(
        "--fail-on-d1-cannonball-reuse",
        action="store_true",
        help="Exit non-zero if Mushroom Grotto still reuses 0x0104-0x0107 cannonball holes",
    )
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    rom_path = args.rom.expanduser().resolve()
    if not rom_path.is_file():
        print(f"[audit_minish_usage] ROM not found: {rom_path}", file=sys.stderr)
        return 2

    rom = rom_path.read_bytes()
    d1_rooms = _parse_room_set(args.d1_rooms)
    report = audit_rom(
        rom,
        rom_label=rom_path.name,
        max_ow_maps=args.max_ow_maps,
        d1_rooms=d1_rooms,
    )

    failed = False
    if args.strict_unrecognized_64 and report["overworld"]["unrecognized_64_count"] > 0:
        failed = True
    if args.fail_on_single_quad_stumps and report["overworld"]["single_quad_stump_count"] > 0:
        failed = True
    if args.fail_on_d1_cannonball_reuse and report["underworld"]["d1_cannonball_hole_total"] > 0:
        failed = True
    if any(f["severity"] == "ERROR" for f in report["findings"]):
        failed = True
    report["ok"] = not failed

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        ow = report["overworld"]
        uw = report["underworld"]
        print(
            f"[audit_minish_usage] rom={rom_path.name} sha256={report['rom_sha256'][:12]} "
            f"ow_maps={ow['map_capacity']} uw_rooms={uw['room_capacity']} (OOSR v{uw['oosr_version']})"
        )
        print(
            f"  OW $64: total={ow['tile64_total']} single_quad_stumps={ow['single_quad_stump_count']} "
            f"false_pos={ow['false_positive_64_count']} unrecognized={ow['unrecognized_64_count']} | "
            f"OW $65 maps={ow['tile65_map_count']}"
        )
        print(
            f"  UW pots(0x011C): {uw['pot_011c_total']} across {uw['pot_011c_room_count']} rooms | "
            f"0x006E: {uw['obj_006e_total']} across {uw['obj_006e_room_count']} rooms | "
            f"Tag $36: {uw['tag_36_room_count']} rooms | "
            f"D1 0x0104-0x0107: {uw['d1_cannonball_hole_total']} across {uw['d1_cannonball_hole_room_count']} rooms"
        )
        for f in report["findings"]:
            print(f"  [{f['severity']}] {f['code']}: {f['message']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
