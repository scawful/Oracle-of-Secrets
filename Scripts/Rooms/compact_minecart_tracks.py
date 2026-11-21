#!/usr/bin/env python3
"""Scan and dry-run/stage compaction of D6 straight minecart track objects.

Replaces contiguous horizontal/vertical runs of single-segment Type-1 custom
object 0x31 (subtypes 0, 1, 6, 7) with resizable Type-1 straight track objects
0x57-0x5A (size 0..15 -> 1..16 consecutive 2x2 segments):
  0x31 sub 0 (track_LR, pit)       -> 0x57
  0x31 sub 1 (track_UD, pit)       -> 0x58
  0x31 sub 7 (track_floor_LR)      -> 0x59
  0x31 sub 6 (track_floor_UD)      -> 0x5A

Safety:
  - Read-only against --rom (never modifies live .yazeproj/rom or base ROMs).
  - Supports ONLY --dry-run (default) or --stage-dir <dir> (for staged reports
    and optional staged ROM output inside <dir>, strictly disjoint from --rom).
  - Validates exact draw-order safety against overlapping objects and verifies
    100% cell-by-cell round-trip tile equivalence across BG1 and BG2.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from typing import Any, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "Dungeons" / "Objects" / "Data"
OBJ_PTR_LOAD_SNES = 0x01874B
ROOM_COUNT = 296

D6_ROOMS = (
    0x77, 0x78, 0x79,
    0x87, 0x88, 0x89,
    0x97, 0x98, 0x99,
    0xA8, 0xB8, 0xB9,
    0xD7, 0xD8, 0xD9, 0xDA,
)

# 0x31 subtype -> (new_object_id, axis, collision_byte, data_filename)
STRAIGHT_SUBTYPES: dict[int, tuple[int, str, int, str]] = {
    0: (0x57, "H", 0xB0, "track_LR.bin"),
    1: (0x58, "V", 0xB1, "track_UD.bin"),
    7: (0x59, "H", 0xB0, "track_floor_LR.bin"),
    6: (0x5A, "V", 0xB1, "track_floor_UD.bin"),
}
NEW_ID_TO_SUBTYPE = {v[0]: k for k, v in STRAIGHT_SUBTYPES.items()}

SUB31_BIN_NAMES = (
    "track_LR.bin",
    "track_UD.bin",
    "track_corner_TL.bin",
    "track_corner_TR.bin",
    "track_corner_BL.bin",
    "track_corner_BR.bin",
    "track_floor_UD.bin",
    "track_floor_LR.bin",
    "track_floor_corner_TL.bin",
    "track_floor_corner_TR.bin",
    "track_floor_corner_BL.bin",
    "track_floor_corner_BR.bin",
    "track_floor_any.bin",
    "wall_sword_house.bin",
    "track_any.bin",
    "small_statue.bin",
)

SUB32_BIN_NAMES = (
    "furnace.bin",
    "firewood.bin",
    "ice_chair.bin",
    "track_floor_T_N.bin",
    "track_floor_T_S.bin",
    "track_floor_T_E.bin",
    "track_floor_T_W.bin",
    "track_T_N.bin",
    "track_T_S.bin",
    "track_T_E.bin",
    "track_T_W.bin",
    "timber_kettle.bin",
    "sky_crack_hairline.bin",
    "sky_crack_vent.bin",
    "sky_crack_fissure.bin",
    "sky_crack_diag.bin",
)


def snes_to_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def decode_bin_tiles(path: Path) -> list[tuple[int, int, int]]:
    """Decode a CustomObjectHandler .bin stream into (dx, dy, tile_word) writes."""
    raw = path.read_bytes()
    words = struct.unpack(f"<{len(raw) // 2}H", raw)
    out: list[tuple[int, int, int]] = []
    idx = 0
    y = 0
    x_cur = 0
    while idx < len(words):
        hdr = words[idx]
        idx += 1
        if hdr == 0:
            break
        cnt = hdr & 0x001F
        skip = (hdr >> 8) & 0x00FF
        x = x_cur
        for _ in range(cnt):
            w = words[idx]
            idx += 1
            if w != 0:
                out.append((x, y, w))
            x += 1
        # Next line advances Y by 1 row (in object_handler.asm, skip=$80 advances 1 row)
        y += max(1, skip // 0x80) if skip >= 0x80 else 1
        x_cur = 0
    return out


def load_custom_tile_tables(
    data_dir: Path = DATA_DIR,
) -> tuple[dict[int, list[tuple[int, int, int]]], dict[int, list[tuple[int, int, int]]]]:
    sub31 = {i: decode_bin_tiles(data_dir / name) for i, name in enumerate(SUB31_BIN_NAMES)}
    sub32 = {i: decode_bin_tiles(data_dir / name) for i, name in enumerate(SUB32_BIN_NAMES)}
    return sub31, sub32


def room_object_table(rom: bytes) -> int:
    """Resolve RoomData_ObjectDataPointers (handles vanilla or D4Water hook)."""
    op = snes_to_pc(OBJ_PTR_LOAD_SNES)
    if rom[op] == 0xBF:
        return int.from_bytes(rom[op + 1 : op + 4], "little")
    hook = snes_to_pc(0x018745)
    dispatcher = snes_to_pc(0x508000)
    if rom[hook : hook + 12] != bytes.fromhex("22 00 80 50 EA EA EA EA EA EA EA EA"):
        raise ValueError("Unsupported compiled room-object loader at $01:8745")
    for prefix in (
        "AF A0 00 7E C9 25 00 F0 12 C9 37 00 F0 35",
        "AF A0 00 7E C9 25 00 F0 17 C9 26 00 F0 3A C9 37 00 F0 59",
    ):
        sig = bytes.fromhex(prefix)
        if rom[dispatcher : dispatcher + len(sig)] == sig:
            fallback = rom[dispatcher + len(sig) : dispatcher + len(sig) + 13]
            if len(fallback) == 13 and fallback[0] == 0xBF:
                return int.from_bytes(fallback[7:10], "little")
    raise ValueError("Could not locate fallback room-object pointer table")


@dataclass(frozen=True)
class RoomObjectEntry:
    global_index: int
    layer: int
    raw: bytes
    is_door_suffix: bool = False

    @property
    def b0(self) -> int:
        return self.raw[0]

    @property
    def b1(self) -> int:
        return self.raw[1]

    @property
    def b2(self) -> int:
        return self.raw[2]

    @property
    def is_type1(self) -> bool:
        return not self.is_door_suffix and len(self.raw) == 3 and self.b0 < 0xFC and self.b2 < 0xF8

    @property
    def oid(self) -> int:
        if self.is_door_suffix:
            return -1
        if self.b0 >= 0xFC:
            return 0x100 + (self.b2 & 0x3F)
        if self.b2 >= 0xF8:
            return 0xF00 | (((self.b2 & 0x0F) << 4) | ((self.b0 & 3) << 2) | (self.b1 & 3))
        return self.b2

    @property
    def x(self) -> int:
        return self.b0 >> 2

    @property
    def y(self) -> int:
        return self.b1 >> 2

    @property
    def size(self) -> int:
        return ((self.b0 & 3) << 2) | (self.b1 & 3)

    @property
    def straight_subtype(self) -> int | None:
        if self.is_type1 and self.b2 == 0x31 and self.size in STRAIGHT_SUBTYPES:
            return self.size
        return None


def encode_type1(oid: int, x: int, y: int, size: int) -> bytes:
    if not (0 <= x <= 62 and 0 <= y <= 63 and 0 <= size <= 15 and 0 <= oid < 0xF8):
        raise ValueError(f"Invalid Type-1 fields: oid=0x{oid:02X} x={x} y={y} size={size}")
    b0 = (x << 2) | ((size >> 2) & 0x03)
    b1 = (y << 2) | (size & 0x03)
    return bytes((b0, b1, oid))


def parse_room_stream(stream: bytes) -> tuple[bytes, dict[int, list[RoomObjectEntry]], list[bytes]]:
    """Parse room object stream starting at room header bytes [floor, layout]."""
    header = stream[:2]
    p = 2
    layer = 0
    g_idx = 0
    layers: dict[int, list[RoomObjectEntry]] = {0: [], 1: [], 2: []}
    doors: list[bytes] = []
    while layer < 3:
        w = int.from_bytes(stream[p : p + 2], "little")
        if w == 0xFFFF:
            p += 2
            layer += 1
            continue
        if w == 0xFFF0:
            p += 2
            door_chunks = bytearray()
            while int.from_bytes(stream[p : p + 2], "little") != 0xFFFF:
                door_chunks.extend(stream[p : p + 2])
                p += 2
            p += 2
            doors.append(bytes(door_chunks))
            layer += 1
            continue
        layers[layer].append(RoomObjectEntry(g_idx, layer, bytes(stream[p : p + 3])))
        p += 3
        g_idx += 1
    return header, layers, doors


def read_room_stream_bytes(rom: bytes, table_snes: int, room_id: int) -> tuple[int, bytes]:
    ptr = int.from_bytes(rom[snes_to_pc(table_snes + room_id * 3) : snes_to_pc(table_snes + room_id * 3) + 3], "little")
    start_pc = snes_to_pc(ptr)
    p = start_pc + 2
    layer = 0
    while layer < 3:
        w = int.from_bytes(rom[p : p + 2], "little")
        if w == 0xFFFF:
            p += 2
            layer += 1
        elif w == 0xFFF0:
            p += 2
            while int.from_bytes(rom[p : p + 2], "little") != 0xFFFF:
                p += 2
            p += 2
            layer += 1
        else:
            p += 3
    return start_pc, bytes(rom[start_pc:p])


def serialize_room_stream(
    header: bytes,
    layers: dict[int, list[RoomObjectEntry]],
    doors: list[bytes],
) -> bytes:
    out = bytearray(header)
    for layer in (0, 1, 2):
        for obj in layers[layer]:
            out.extend(obj.raw)
        if layer == 0 and doors:
            out.extend(b"\xf0\xff")
            for chunk in doors:
                out.extend(chunk)
        out.extend(b"\xff\xff")
    return bytes(out)


def trace_room_with_z3ed(z3ed_bin: str, rom_path: Path, room_id: int, out_path: Path) -> dict[int, dict[tuple[int, int, int], tuple[str, int, int]]]:
    cmd = [
        z3ed_bin,
        "dungeon-object-validate",
        "--rom",
        str(rom_path),
        "--room",
        f"0x{room_id:02X}",
        "--trace-out",
        str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"z3ed dungeon-object-validate failed for room 0x{room_id:02X}: {res.stderr or res.stdout}")
    doc = json.loads(out_path.read_text(encoding="utf-8"))
    footprints: dict[int, dict[tuple[int, int, int], tuple[str, int, int]]] = {}
    for case in doc.get("cases", []):
        cells: dict[tuple[int, int, int], tuple[str, int, int]] = {}
        for t in case.get("tiles", []):
            cells[(t["layer"], t["x_tile"], t["y_tile"])] = ("z3ed", t["tile_id_dec"], t["flags"])
        footprints[case["object_index"]] = cells
    return footprints


def render_object_tiles(
    obj: RoomObjectEntry,
    sub31: dict[int, list[tuple[int, int, int]]],
    sub32: dict[int, list[tuple[int, int, int]]],
    z3ed_footprints: dict[int, dict[tuple[int, int, int], tuple[str, int, int]]] | None = None,
) -> dict[tuple[int, int, int], tuple[Any, ...]] | None:
    """Return exact (bg, x, y) -> tile marker for an object, or None if unknown."""
    bg = 1 if obj.layer == 1 else 0
    if obj.is_type1:
        if obj.b2 == 0x31:
            return {
                (bg, obj.x + dx, obj.y + dy): ("word", w)
                for dx, dy, w in sub31[obj.size]
            }
        if obj.b2 == 0x32:
            return {
                (bg, obj.x + dx, obj.y + dy): ("word", w)
                for dx, dy, w in sub32[obj.size]
            }
        if obj.b2 in NEW_ID_TO_SUBTYPE:
            sub = NEW_ID_TO_SUBTYPE[obj.b2]
            _, axis, _, _ = STRAIGHT_SUBTYPES[sub]
            base = sub31[sub]
            cells: dict[tuple[int, int, int], tuple[Any, ...]] = {}
            for seg in range(obj.size + 1):
                ox = obj.x + (2 * seg if axis == "H" else 0)
                oy = obj.y + (2 * seg if axis == "V" else 0)
                for dx, dy, w in base:
                    if ox + dx < 64 and oy + dy < 64:
                        cells[(bg, ox + dx, oy + dy)] = ("word", w)
            return cells
    if z3ed_footprints is not None and obj.global_index in z3ed_footprints:
        return z3ed_footprints[obj.global_index]
    return None


def render_stream_grid(
    layers: dict[int, list[RoomObjectEntry]],
    sub31: dict[int, list[tuple[int, int, int]]],
    sub32: dict[int, list[tuple[int, int, int]]],
    z3ed_footprints: dict[int, dict[tuple[int, int, int], tuple[str, int, int]]] | None = None,
) -> dict[tuple[int, int, int], tuple[Any, ...]]:
    grid: dict[tuple[int, int, int], tuple[Any, ...]] = {}
    for layer in (0, 1, 2):
        for obj in layers[layer]:
            tiles = render_object_tiles(obj, sub31, sub32, z3ed_footprints)
            if tiles is None:
                # Preserve opaque fallback sentinel by object index if untraced.
                grid[(-1, layer, obj.global_index)] = ("opaque", obj.raw)
                continue
            grid.update(tiles)
    return grid


def compact_layer(
    items: list[RoomObjectEntry],
    sub31: dict[int, list[tuple[int, int, int]]],
    sub32: dict[int, list[tuple[int, int, int]]],
    z3ed_footprints: dict[int, dict[tuple[int, int, int], tuple[str, int, int]]] | None,
    convert_singles: bool = True,
) -> list[RoomObjectEntry]:
    """Compact aligned straight 0x31 runs within one layer while preserving exact draw order."""
    if not items:
        return []

    item_tiles: list[dict[tuple[int, int, int], tuple[Any, ...]] | None] = [
        render_object_tiles(obj, sub31, sub32, z3ed_footprints) for obj in items
    ]
    item_cells: list[set[tuple[int, int, int]] | None] = [
        set(t.keys()) if t is not None else None for t in item_tiles
    ]

    def can_merge(run_positions: list[int]) -> int | None:
        lo, hi = min(run_positions), max(run_positions)
        cand_set = set(run_positions)
        # Try anchor = lo (moving later tracks earlier to lo):
        # safe iff no intervening object k in [lo..m-1] has unknown footprint or overlaps m.
        ok_lo = True
        for m in run_positions:
            m_cells = item_cells[m]
            assert m_cells is not None
            for k in range(lo, m):
                if k in cand_set:
                    continue
                k_cells = item_cells[k]
                if k_cells is None or (k_cells & m_cells):
                    ok_lo = False
                    break
            if not ok_lo:
                break
        if ok_lo:
            return lo
        # Try anchor = hi (moving earlier tracks later to hi):
        # safe iff no intervening object k in [m+1..hi] has unknown footprint or overlaps m.
        for m in run_positions:
            m_cells = item_cells[m]
            assert m_cells is not None
            for k in range(m + 1, hi + 1):
                if k in cand_set:
                    continue
                k_cells = item_cells[k]
                if k_cells is None or (k_cells & m_cells):
                    return None
        return hi

    groups: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for pos, obj in enumerate(items):
        sub = obj.straight_subtype
        if sub is None:
            continue
        _, axis, _, _ = STRAIGHT_SUBTYPES[sub]
        key = (sub, obj.y) if axis == "H" else (sub, obj.x)
        coord = obj.x if axis == "H" else obj.y
        groups.setdefault(key, []).append((coord, pos))

    used = [False] * len(items)
    replacements: dict[int, RoomObjectEntry] = {}

    for (sub, _), vec in groups.items():
        new_oid, axis, _, _ = STRAIGHT_SUBTYPES[sub]
        vec.sort()
        i = 0
        while i < len(vec):
            start_c, p0 = vec[i]
            run = [p0]
            best_anchor: int | None = p0
            while i + len(run) < len(vec) and len(run) < 16:
                nxt_c, pn = vec[i + len(run)]
                if nxt_c != start_c + 2 * len(run):
                    break
                cand = run + [pn]
                anchor = can_merge(cand)
                if anchor is None:
                    break
                run = cand
                best_anchor = anchor
            if len(run) > 1 or convert_singles:
                assert best_anchor is not None
                first_obj = items[run[0]]
                new_raw = encode_type1(new_oid, first_obj.x, first_obj.y, len(run) - 1)
                for p in run:
                    used[p] = True
                replacements[best_anchor] = RoomObjectEntry(
                    global_index=items[best_anchor].global_index,
                    layer=items[best_anchor].layer,
                    raw=new_raw,
                )
            i += len(run)

    out: list[RoomObjectEntry] = []
    for pos, obj in enumerate(items):
        if pos in replacements:
            out.append(replacements[pos])
        elif not used[pos]:
            out.append(obj)
    return out


def compact_room(
    stream: bytes,
    sub31: dict[int, list[tuple[int, int, int]]],
    sub32: dict[int, list[tuple[int, int, int]]],
    z3ed_footprints: dict[int, dict[tuple[int, int, int], tuple[str, int, int]]] | None = None,
    convert_singles: bool = True,
) -> tuple[bytes, dict[str, Any]]:
    header, layers, doors = parse_room_stream(stream)
    orig_grid = render_stream_grid(layers, sub31, sub32, z3ed_footprints)

    new_layers = {
        layer: compact_layer(layers[layer], sub31, sub32, z3ed_footprints, convert_singles=convert_singles)
        for layer in (0, 1, 2)
    }
    new_grid = render_stream_grid(new_layers, sub31, sub32, z3ed_footprints)
    if new_grid != orig_grid:
        raise AssertionError("Round-trip tile mismatch detected after track compaction")

    compacted_stream = serialize_room_stream(header, new_layers, doors)
    before_objs = sum(len(layers[l]) for l in (0, 1, 2))
    after_objs = sum(len(new_layers[l]) for l in (0, 1, 2))
    before_straight = sum(1 for l in (0, 1, 2) for o in layers[l] if o.straight_subtype is not None)
    after_track_objs = sum(
        1 for l in (0, 1, 2) for o in new_layers[l]
        if o.is_type1 and o.b2 in NEW_ID_TO_SUBTYPE
    )
    by_new_id = {
        f"0x{oid:02X}": sum(
            1 for l in (0, 1, 2) for o in new_layers[l] if o.is_type1 and o.b2 == oid
        )
        for oid in (0x57, 0x58, 0x59, 0x5A)
    }
    stats = {
        "objects_before": before_objs,
        "objects_after": after_objs,
        "objects_saved": before_objs - after_objs,
        "straight_0x31_before": before_straight,
        "track_0x57_5a_after": after_track_objs,
        "bytes_before": len(stream),
        "bytes_after": len(compacted_stream),
        "bytes_saved": len(stream) - len(compacted_stream),
        "by_new_id": by_new_id,
        "round_trip_cells": len(orig_grid),
        "round_trip_match": True,
    }
    return compacted_stream, stats


def parse_rooms_arg(raw: str) -> list[int]:
    if raw.strip().lower() == "d6":
        return list(D6_ROOMS)
    if raw.strip().lower() == "all":
        return list(range(ROOM_COUNT))
    rooms = []
    for tok in raw.split(","):
        tok = tok.strip()
        if not tok:
            continue
        val = int(tok, 16) if tok.lower().startswith("0x") or any(c in "abcdefABCDEF" for c in tok) else int(tok, 10)
        if not 0 <= val < ROOM_COUNT:
            raise argparse.ArgumentTypeError(f"Room ID out of range: {tok}")
        rooms.append(val)
    if not rooms:
        raise argparse.ArgumentTypeError("Empty --rooms list")
    return rooms


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rom", type=Path, required=True, help="Source ROM to inspect (read-only)")
    ap.add_argument("--rooms", type=parse_rooms_arg, default=list(D6_ROOMS),
                    help="Rooms to scan: 'd6' (default), 'all', or comma-separated hex/dec IDs")
    ap.add_argument("--dry-run", action="store_true", help="Report only (default; writes nothing)")
    ap.add_argument("--stage-dir", type=Path,
                    help="Write report (and optional staged ROM with --emit-staged-rom) into this new/existing directory")
    ap.add_argument("--emit-staged-rom", action="store_true",
                    help="With --stage-dir, write a compacted copy of --rom inside --stage-dir")
    ap.add_argument("--z3ed", type=str, default=None, help="Path to z3ed binary (default: auto-detect)")
    ap.add_argument("--no-z3ed", action="store_true", help="Skip z3ed object tracing (pure custom-track mode)")
    ap.add_argument("--keep-singles", action="store_true",
                    help="Leave length-1 0x31(0,1,6,7) segments as 0x31 instead of converting to 0x57-0x5A(size=0)")
    args = ap.parse_args(argv)

    if args.dry_run and args.stage_dir is not None:
        ap.error("--dry-run and --stage-dir are mutually exclusive")
    if args.emit_staged_rom and args.stage_dir is None:
        ap.error("--emit-staged-rom requires --stage-dir")

    rom_path = args.rom.resolve()
    if not rom_path.is_file():
        print(json.dumps({"status": "error", "error": f"--rom {args.rom} is not a file"}, indent=2))
        return 1

    stage_dir = args.stage_dir.resolve() if args.stage_dir is not None else None
    if stage_dir is not None and stage_dir == rom_path.parent and args.emit_staged_rom:
        pass  # staged ROM uses distinct filename .compacted.sfc, verified below

    rom = rom_path.read_bytes()
    rom_sha = hashlib.sha256(rom).hexdigest()
    table_snes = room_object_table(rom)
    sub31, sub32 = load_custom_tile_tables()

    z3ed_bin = None
    if not args.no_z3ed:
        z3ed_bin = args.z3ed or shutil.which("z3ed")
        if z3ed_bin is None and Path("/Users/scawful/.local/bin/z3ed").is_file():
            z3ed_bin = "/Users/scawful/.local/bin/z3ed"

    staged_rom_bytes = bytearray(rom) if args.emit_staged_rom else None
    room_reports: list[dict[str, Any]] = []
    totals = {
        "rooms_scanned": len(args.rooms),
        "rooms_modified": 0,
        "objects_before": 0,
        "objects_after": 0,
        "objects_saved": 0,
        "straight_0x31_before": 0,
        "track_0x57_5a_after": 0,
        "bytes_before": 0,
        "bytes_after": 0,
        "bytes_saved": 0,
        "round_trip_failures": 0,
    }

    with tempfile.TemporaryDirectory(prefix="oos-compact-tracks-") as tmpdir:
        tmp = Path(tmpdir)
        for room_id in args.rooms:
            start_pc, stream = read_room_stream_bytes(rom, table_snes, room_id)
            z3ed_fp = None
            if z3ed_bin is not None:
                trace_path = tmp / f"room_{room_id:03x}.json"
                z3ed_fp = trace_room_with_z3ed(z3ed_bin, rom_path, room_id, trace_path)
            compacted, stats = compact_room(
                stream,
                sub31,
                sub32,
                z3ed_footprints=z3ed_fp,
                convert_singles=not args.keep_singles,
            )
            if len(compacted) > len(stream):
                raise AssertionError(f"Room 0x{room_id:03X} compacted stream grew ({len(compacted)} > {len(stream)})")
            if staged_rom_bytes is not None and compacted != stream:
                staged_rom_bytes[start_pc : start_pc + len(compacted)] = compacted
                # Leave remaining freed tail bytes clean ($FF padding, unread past layer-2 $FFFF)
                pad_len = len(stream) - len(compacted)
                if pad_len > 0:
                    staged_rom_bytes[start_pc + len(compacted) : start_pc + len(stream)] = b"\xff" * pad_len

            if stats["objects_saved"] > 0 or compacted != stream:
                totals["rooms_modified"] += 1
            for k in (
                "objects_before",
                "objects_after",
                "objects_saved",
                "straight_0x31_before",
                "track_0x57_5a_after",
                "bytes_before",
                "bytes_after",
                "bytes_saved",
            ):
                totals[k] += stats[k]
            room_reports.append({
                "room_id": f"0x{room_id:03X}",
                "stream_pc": f"0x{start_pc:06X}",
                **stats,
            })

    report: dict[str, Any] = {
        "tool": "compact_minecart_tracks/1",
        "mode": "stage-dir" if stage_dir is not None else "dry-run",
        "source_rom": str(rom_path),
        "source_sha256": rom_sha,
        "room_object_table": f"0x{table_snes:06X}",
        "z3ed_traced": z3ed_bin is not None,
        "totals": totals,
        "rooms": room_reports,
        "status": "ok",
    }

    if stage_dir is not None:
        stage_dir.mkdir(parents=True, exist_ok=True)
        report_file = stage_dir / "compact_minecart_report.json"
        if staged_rom_bytes is not None:
            staged_out = (stage_dir / f"{rom_path.stem}.compacted.sfc").resolve()
            if staged_out == rom_path:
                raise RuntimeError("Refusing to overwrite --rom")
            staged_bytes = bytes(staged_rom_bytes)
            staged_out.write_bytes(staged_bytes)
            report["staged_rom"] = str(staged_out)
            report["staged_sha256"] = hashlib.sha256(staged_bytes).hexdigest()
        report_file.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        report["report_file"] = str(report_file)

    # Assert input ROM remained bit-identical throughout.
    if hashlib.sha256(rom_path.read_bytes()).hexdigest() != rom_sha:
        raise RuntimeError("Source ROM changed during read-only run")

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
