#!/usr/bin/env python3
"""Reversible Phase 2 Private-ROM Prototype for D8: The Fractured Spire.

Implements Scawful's approved D8 Windward Spire reverse-tower overhaul on a
private ROM copy (strictly refusing live `.yazeproj/rom` and shared `Roms/`):

  1. Entrance $29 floor byte (`$0F:9729`): $FF (B1) -> $00 (1F).
  2. Chest table swap:
       - $92 (`chest[104]`): Compass $25 (normal) -> Big Chest $4D (Gust Jar)
       - $94 (`chest[105]`): Big Chest $4D -> Compass $25 (normal)
  3. 1F Crown (`$90, $91, $92`, `bg2=0` enclosed, zero sky pits):
       - Closes sky pits & outer cutouts in $90/$91/$92
       - Upgrades $92 W8 to Small Key Door (`82 1C`), removes $92 E8 (`83 1C`)
       - Replaces $92 NE chest with 0xFB1 Big Chest (Gust Jar)
       - Adds $92 SE spiral stairs DOWN `0x139 (50,36)` -> $93 SE
  4. B1 Cracked Sky Belly (`$93, $94, $95`, `bg2=1`):
       - Removes $93 W2 Small Key Door (`22 1C`), adds $93 SE `0x138 (50,36)` UP -> $92
       - Converts $94 Big Chest -> Normal Chest (`0xF99`)
       - Flips $95 twin stairs `(22,4)` / `(8,4)` UP -> DOWN (`stair1=$A7, stair2=$A0`)
       - Places Phase 1 `0x32:0x0C-0x0F` sky cracks in $93/$94/$95
  5. B2 Open Sky Underside (`$A0, $B0, $A7`, `bg2=1`):
       - Flips $A0 `(8,4)` DOWN -> UP -> $95; keeps `(46,4)` DOWN, retargets `$8C -> $A6`
       - Keeps $B0 (Big Key Vault) intact
       - Sets $A7 `stair1=$95` and adds `0x138 (22,4)` UP -> $95
  6. B3 Suspended Sky Apex (`$A6, $96`, open sky!):
       - $A6: promotes `bg2=1`, `stair1=$A0`, opens NE north alcove to `(46,4)` `0x138` UP,
         adds internal NW<->NE door `West pos=6 (62 00)`, adds `0x32` sky cracks
       - $96 (No-Walls Open-Sky Boss Room Option A): switches header to Sky pal `$08` /
         blk `$0A` / eff `$00` (keeping `bg2=6, spr=$2D, tag1=$0A, tag2=$25`), strips all
         18 copied Agahnim objects, wipes SW outer walls to sky void, and builds a floating
         sandstone dais (`x=6..25, y=40..57`) + compact S6 sky-bridge (`61 18` shutter)
  7. Inverted Pause Map (`slot 2` in Bank `$0A`):
       - Rewrites `floor_counts=0x13` (3B+1F -> B3, B2, B1, 1F), `boss_floor=-3 ($FD)`,
         `boss_room=$96`, aligned 4x25 floor grids, and 11 templates in-place (purging D9)
  8. `--patch-sandbox-asm <sandbox-src-dir>`:
       - Updates `SkyRoom_List` / `SkyRoom_Enclosed` / `RoomsWithPitDamage_Ext` ONLY
         inside an isolated temporary build sandbox (never in the live checkout).

Safety:
  - Exits with code 3 if `--rom` touches `.yazeproj` or `Roms/`, or if
    `--patch-sandbox-asm` targets the main checkout.
  - Supports `--mode apply` and `--mode revert --baseline-rom <path>`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts/Rooms"))
sys.path.insert(0, str(ROOT / "Scripts/Generate"))

import dungeon_maps as dm  # noqa: E402
import sky_d8_room_writer as W  # noqa: E402

D8_ROOMS = (0x90, 0x91, 0x92, 0x93, 0x94, 0x95, 0xA0, 0xB0, 0xA7, 0xA6, 0x96)
SKY_CRACK_ALLOWED_CHARS = frozenset({0x0C, 0x0D, 0x0E, 0x0F})

# Entrance $29 table offsets (bank $0F, 0x100-byte tables at PC 0x078000..)
ENTRANCE_ID = 0x29
ENTRANCE_ROOM_PC = 0x078000 + ENTRANCE_ID * 2
ENTRANCE_FLOOR_PC = 0x079700 + ENTRANCE_ID
ENTRANCE_DUNGEON_PC = 0x079800 + ENTRANCE_ID

# Chest table indices verified in Oracle-of-Secrets base ROM
CHEST_92_INDEX = 104
CHEST_94_INDEX = 105
CHEST_92_PC = W.CHEST_TABLE_PC + CHEST_92_INDEX * 3
CHEST_94_PC = W.CHEST_TABLE_PC + CHEST_94_INDEX * 3

# Bank $29 free region inside hack_manifest dungeon_stream_regions.objects.allocation_regions
BANK29_SAFE_ALLOC_START = 0x14B2C8
BANK29_SAFE_ALLOC_END = 0x14FC00

# Bank $0A Pause Map slot 2 exact addresses (verified 100B grid span + 15B template span)
MAP_SLOT = 2
SLOT2_ROOMS_PC = 0x570E8
SLOT2_TMPL_PC = 0x5757A
SLOT2_TMPL_CAPACITY = 15

# Inverted 4-floor grids (lowest floor first: B3, B2, B1, 1F; $0F = empty)
INVERTED_SLOT2_BASEMENTS = 3
INVERTED_SLOT2_UPPERS = 1
INVERTED_SLOT2_BOSS_FLOOR = -3  # $FD
INVERTED_SLOT2_GRIDS: tuple[tuple[str, dict[tuple[int, int], int]], ...] = (
    ("B3", {(1, 4): 0x96, (2, 4): 0xA6}),
    ("B2", {(1, 4): 0xA7, (2, 4): 0xA0, (3, 4): 0xB0}),
    ("B1", {(2, 2): 0x93, (2, 3): 0x94, (2, 4): 0x95}),
    ("1F", {(2, 0): 0x90, (2, 1): 0x91, (2, 2): 0x92}),
)
INVERTED_ROOM_TEMPLATES = {
    0x90: 0xA2,
    0x91: 0x96,
    0x92: 0x96,
    0x93: 0x3D,
    0x94: 0x7F,
    0x95: 0x7F,
    0x96: 0xC6,
    0xA0: 0xA2,
    0xA6: 0x7F,
    0xA7: 0xC8,
    0xB0: 0x3D,
}

# Room sets after Phase 2 floor inversion
PHASE2_OPEN_SKY_ROOMS = (0x93, 0x94, 0x95, 0xA0, 0xB0, 0xA7, 0xA6, 0x96)
PHASE2_ENCLOSED_ROOMS = (0x8C, 0x90, 0x91, 0x92, 0x9B, 0x9C, 0x9D)


class SafetyError(RuntimeError):
    """Raised when a forbidden live/shared path is targeted."""


def _is_shared_roms_path(resolved: Path) -> bool:
    text = str(resolved)
    return (
        "/Roms/" in text
        or resolved.parent.name == "Roms"
        or (ROOT / "Roms").resolve() in resolved.parents
    )


def find_yazeproj_dir(path: Path) -> Path | None:
    resolved = path.resolve()
    for anc in (resolved, *resolved.parents):
        if anc.name.endswith(".yazeproj"):
            return anc
    return None


def assert_no_editor_lock(rom_path: Path) -> None:
    resolved = rom_path.resolve()
    proj_dir = find_yazeproj_dir(resolved)
    candidates = [resolved.parent / ".rom-editor.lock"]
    if proj_dir is not None:
        candidates.append(proj_dir.parent / ".rom-editor.lock")
    for lock_path in candidates:
        if lock_path.exists():
            raise SafetyError(
                f"Refusing live ROM write while editor lock is active: {lock_path}\n"
                "Close Yaze so it releases .rom-editor.lock before applying Phase 3."
            )


def assert_safe_rom_path(path: Path, *, allow_yazeproj: bool = False) -> None:
    resolved = path.resolve()
    if _is_shared_roms_path(resolved):
        raise SafetyError(
            f"Refusing to mutate shared Roms/ target: {resolved}\n"
            "Target a private copy or authorized .yazeproj bundle with backup."
        )
    if not allow_yazeproj and (".yazeproj" in str(resolved) or find_yazeproj_dir(resolved) is not None):
        raise SafetyError(
            f"Refusing to mutate live/shared ROM target: {resolved}\n"
            "Target a private copy (e.g. /tmp/...) for Phase 2 testing, or pass --allow-live-rom-with-backup."
        )


def assert_safe_sandbox_dir(sandbox_dir: Path) -> None:
    resolved = sandbox_dir.resolve()
    repo_res = ROOT.resolve()
    if resolved == repo_res or resolved in repo_res.parents:
        raise SafetyError(
            f"Refusing to patch ASM inside main checkout: {resolved}\n"
            "Only pass an isolated sandbox source copy (e.g. /tmp/.../source-native)."
        )


# --- Object & Header Helpers --------------------------------------------------

def encode_type1(oid: int, x: int, y: int, size: int = 0) -> bytes:
    if not (0 <= oid < 0xF8 and 0 <= x < 64 and 0 <= y < 64 and 0 <= size < 16):
        raise ValueError(f"type-1 out of range: oid=${oid:X} ({x},{y}) s={size}")
    return bytes(((x << 2) | ((size >> 2) & 0x03), (y << 2) | (size & 0x03), oid))


def encode_type2(oid: int, x: int, y: int) -> bytes:
    if not (0x100 <= oid <= 0x13F and 0 <= x < 64 and 0 <= y < 64):
        raise ValueError(f"type-2 out of range: oid=${oid:X} ({x},{y})")
    return bytes((0xFC | ((x >> 4) & 0x03), ((x & 0x0F) << 4) | ((y >> 2) & 0x0F), ((y & 0x03) << 6) | (oid - 0x100)))


def encode_type3(oid: int, x: int, y: int) -> bytes:
    return W.encode_type3(oid, x, y)


def decode_any(rec: bytes) -> tuple[int, int, int, int]:
    """Return (oid, x, y, size) matching ALTTP object stream encoding."""
    b0, b1, b2 = rec
    if b0 >= 0xFC:
        return 0x100 + (b2 & 0x3F), ((b0 & 0x03) << 4) | (b1 >> 4), ((b1 & 0x0F) << 2) | (b2 >> 6), 0
    if b2 >= 0xF8:
        return 0xF80 | ((b2 & 0x07) << 4) | ((b1 & 0x03) << 2) | (b0 & 0x03), b0 >> 2, b1 >> 2, 0
    return b2, b0 >> 2, b1 >> 2, ((b0 & 0x03) << 2) | (b1 & 0x03)


def sky_crack_obj(subtype: int, x: int, y: int) -> bytes:
    if subtype not in SKY_CRACK_ALLOWED_CHARS:
        raise ValueError(f"Invalid D8 sky-crack subtype 0x{subtype:02X}")
    return encode_type1(0x32, x, y, subtype)


def read_room_header_pc(rom: bytearray | bytes, room_id: int) -> int:
    bank = rom[W.HEADER_BANK_PC]
    slot = W.snes_to_pc((bank << 16) | 0x8000) + room_id * 2
    ptr = rom[slot] | (rom[slot + 1] << 8)
    return W.snes_to_pc((bank << 16) | ptr)


def read_room_stream(rom: bytearray | bytes, room_id: int) -> tuple[int, W.ObjectStream, bytes, bytes]:
    raw_obj_ptr = bytes(rom[W.OBJECT_TABLE_PC + room_id * 3 : W.OBJECT_TABLE_PC + room_id * 3 + 3])
    raw_door_ptr = bytes(rom[W.DOOR_TABLE_PC + room_id * 3 : W.DOOR_TABLE_PC + room_id * 3 + 3])
    pc = W.long_ptr(raw_obj_ptr)
    end_limit = W.region_end(pc, W.OBJECT_DATA_REGIONS, f"room ${room_id:02X} object")
    stream = W.parse_object_stream(rom, pc, end_limit)
    return pc, stream, raw_obj_ptr, raw_door_ptr


def collect_used_object_spans(rom: bytearray | bytes, exclude_rooms: set[int]) -> list[tuple[int, int, int]]:
    spans = []
    for rid in range(W.ROOM_COUNT):
        if rid in exclude_rooms:
            continue
        pc, stream, _, _ = read_room_stream(rom, rid)
        spans.append((pc, stream.end, rid))
    return spans


# --- Room Transformation Builders ---------------------------------------------

def _keep_without(records: Sequence[bytes], predicate) -> list[bytes]:
    out = []
    for rec in records:
        oid, x, y, s = decode_any(rec)
        if not predicate(oid, x, y, s):
            out.append(rec)
    return out


def build_room_90_objects(objs: list[bytes]) -> list[bytes]:
    pit_oids = {0x0C2, 0x0C3, 0x027, 0x028, 0x029, 0x02A, 0x02B, 0x02C, 0x02D, 0x02E, 0x06A, 0x06B}
    cutout = {
        (0x001, 62, 10), (0x002, 62, 20), (0x106, 58, 10), (0x107, 58, 20),
    }
    out = _keep_without(objs, lambda oid, x, y, s: oid in pit_oids or (oid, x, y) in cutout)
    # Seal NE east wall cleanly between (58,8) and (58,28), filling exterior ceiling to edge
    out.extend([
        encode_type1(0x062, 58, 12, 4),          # east wall (58, 12..21)
        encode_type1(0x0C0, 62, 10, (0 << 2) | 2),  # 4x12 ceiling trim (62..63, 10..21)
    ])
    return out


def build_room_91_objects(objs: list[bytes]) -> list[bytes]:
    # Close SW south-wall cutout cleanly while leaving everything else untouched.
    cutout = {
        (0x061, 10, 62), (0x062, 18, 62), (0x105, 10, 58), (0x107, 18, 58), (0x0C3, 13, 58), (0x022, 14, 57),
    }
    out = _keep_without(objs, lambda oid, x, y, s: (oid, x, y) in cutout)
    # Close SW south wall across x=10..21, y=58 + ceiling below (10..21, 62..63)
    out.extend([
        encode_type1(0x002, 10, 58, 5),             # south wall x=10..21
        encode_type1(0x0C0, 10, 62, (2 << 2) | 0),  # 12x4 ceiling trim
    ])
    return out


def build_room_92_objects(objs: list[bytes]) -> tuple[list[bytes], list[bytes]]:
    drop = {
        # NE north-wall sky cutout
        (0x061, 40, 0), (0x062, 50, 0), (0x104, 40, 4), (0x106, 50, 4), (0x0C2, 43, 0), (0x028, 43, 7),
        # SW south-wall sky cutout
        (0x061, 16, 62), (0x062, 24, 62), (0x105, 16, 58), (0x107, 24, 58), (0x0C3, 19, 58), (0x027, 19, 58),
        # SE north decorative pillar right on (49,35) overlaps (50,36) descent stair's NW corner
        (0x005, 49, 35),
    }
    out = []
    replaced_chest = False
    moved_torch = False
    for rec in objs:
        oid, x, y, s = decode_any(rec)
        if (oid, x, y) in drop:
            continue
        if oid == 0xF99 and (x, y) == (47, 15):
            # Upgrade normal chest -> Big Chest (Gust Jar) centered on NE emerald dais
            out.append(encode_type3(0xFB1, 47, 15))
            replaced_chest = True
        elif oid == 0x03D and (x, y) == (52, 40):
            # Clear landing tiles below (50,36) 0x139 stair DOWN
            out.append(encode_type1(0x03D, 56, 44, 0))
            moved_torch = True
        else:
            out.append(rec)
    if not replaced_chest:
        raise RuntimeError("$92 NE chest 0xF99 (47,15) not found")
    if not moved_torch:
        raise RuntimeError("$92 SE tall torch 0x03D (52,40) not found")
    # Close NE north wall (42..53, y=4) and SW south wall (16..27, y=58) + ceilings
    out.extend([
        encode_type1(0x001, 42, 4, 5),              # NE north wall x=42..53
        encode_type1(0x0C0, 40, 0, (3 << 2) | 0),   # NE top ceiling x=40..55, y=0..3
        encode_type1(0x002, 16, 58, 5),             # SW south wall x=16..27
        encode_type1(0x0C0, 16, 62, (2 << 2) | 0),  # SW bottom ceiling
        encode_type2(0x139, 50, 36),                # SE descent spiral stair -> B1 $93
    ])
    # Upgrade W8 (82 00 -> 82 1C Small Key Door) and drop E8 (83 1C)
    doors = [bytes.fromhex(h) for h in ("6000", "821c", "8000", "2200")]
    return out, doors


def build_room_93_objects(objs: list[bytes]) -> tuple[list[bytes], list[bytes]]:
    out = list(objs)
    # Matching 0x138 UP spiral stair at (50,36) -> returns to 1F $92 SE
    out.append(encode_type2(0x138, 50, 36))
    # Walkable/vent sky cracks across B1 $93 SW & SE (clear of stair exit (50..53,40..42), pegs, torches, doors)
    out.extend([
        sky_crack_obj(0x0C, 6, 46),   # SW hairline
        sky_crack_obj(0x0D, 17, 44),  # SW 2x2 Sky Vent
        sky_crack_obj(0x0F, 6, 52),   # SW Loomi Rune diag
        sky_crack_obj(0x0C, 40, 44),  # SE hairline
        sky_crack_obj(0x0F, 53, 47),  # SE Loomi Rune diag
    ])
    # Drop W2 Small Key Door (`22 1C`); keep W8 (`82 00`) & E8 (`83 00`)
    doors = [bytes.fromhex(h) for h in ("8200", "8300")]
    return out, doors


def build_room_94_objects(objs: list[bytes]) -> list[bytes]:
    out = []
    replaced = False
    for rec in objs:
        oid, x, y, s = decode_any(rec)
        if oid == 0xFB1 and (x, y) == (47, 52):
            out.append(encode_type3(0xF99, 47, 52))
            replaced = True
        else:
            out.append(rec)
    if not replaced:
        raise RuntimeError("$94 SE Big Chest 0xFB1 (47,52) not found")
    out.extend([
        sky_crack_obj(0x0C, 19, 45),
        sky_crack_obj(0x0F, 18, 21),
    ])
    return out


def build_room_95_objects(objs: list[bytes]) -> list[bytes]:
    out = []
    flipped = 0
    for rec in objs:
        oid, x, y, s = decode_any(rec)
        if oid == 0x138 and (x, y) in ((22, 4), (8, 4)):
            out.append(encode_type2(0x139, x, y))
            flipped += 1
        else:
            out.append(rec)
    if flipped != 2:
        raise RuntimeError(f"$95 expected 2 UP stairs at (22,4)/(8,4), flipped {flipped}")
    out.extend([
        sky_crack_obj(0x0C, 10, 16),
        sky_crack_obj(0x0F, 21, 16),
    ])
    return out


def build_room_A0_objects(objs: list[bytes]) -> list[bytes]:
    out = []
    flipped = False
    for rec in objs:
        oid, x, y, s = decode_any(rec)
        if oid == 0x139 and (x, y) == (8, 4):
            out.append(encode_type2(0x138, 8, 4))
            flipped = True
        else:
            out.append(rec)
    if not flipped:
        raise RuntimeError("$A0 stair 0x139 (8,4) not found")
    return out


def build_room_A7_objects(objs: list[bytes]) -> list[bytes]:
    # Add 0x138 UP stair at (22,4) matching $95 (22,4) DOWN.
    # Also ensure the wall-top convex corner [39] 0x106 at (22,4) doesn't draw over the stair:
    # keeping [37] 0x062 (22,0) & [39] 0x106 (22,4) BEFORE 0x138 leaves 0x138 cleanly overlaid on top.
    out = list(objs)
    out.append(encode_type2(0x138, 22, 4))
    return out


def build_room_A6_objects(objs: list[bytes]) -> tuple[list[bytes], list[bytes]]:
    drop = {
        (0x0C0, 46, 4),   # large ceiling blocking NE eastern half
        (0x139, 22, 4),   # old DOWN stair -> $95
        (0x102, 46, 4),   # old NE top-left wall stop
        (0x106, 46, 14),
        (0x062, 46, 8),
        (0x001, 50, 14),
    }
    out = _keep_without(objs, lambda oid, x, y, s: (oid, x, y) in drop)
    # Widen $A6 NE north alcove cleanly to x=54 so (46,4) 0x138 UP sits on solid north wall
    # and connects westward via internal `62 00` (West pos=6) into NW Fairy Sanctuary.
    out.extend([
        encode_type1(0x0C0, 54, 4, 5),               # NE top ceiling x=54..61, y=4..11
        encode_type1(0x0C0, 56, 6, 5),               # NE lower ceiling fill x=56..63, y=6..13 (before walls!)
        encode_type2(0x102, 54, 4),                  # NE north wall corner at (54,4)
        encode_type1(0x062, 54, 8, 3),               # east wall down (54,8..13) matching vanilla s=3
        encode_type2(0x106, 54, 14),                 # outer convex turn -> east cutout at (54,14)
        encode_type1(0x001, 58, 14, 0),              # north wall across (58..59,14) to existing (58,14) corner
        encode_type2(0x138, 46, 4),                  # matching 0x138 UP stair -> B2 $A0 (46,4)
        # B3 Apex sky cracks revealing open cloud sky below
        sky_crack_obj(0x0C, 38, 16),
        sky_crack_obj(0x0D, 50, 17),
        sky_crack_obj(0x0F, 38, 22),
        sky_crack_obj(0x0F, 18, 15),
    ])
    # Keep N0 Big Key Door (00 1E) -> $96, add internal NW<->NE passage West pos=6 (62 00)
    doors = [bytes.fromhex("001e"), bytes.fromhex("6200")]
    return out, doors


def build_room_96_objects() -> tuple[list[bytes], list[bytes]]:
    """Build No-Walls Open-Sky Floating Loomi Stone Dais (Option A) for Boss Room $96."""
    objs = [
        # Wipe all outer SW quadrant walls & surrounding sky margin leaving:
        #   - Dais floor: x=6..25, y=40..57 (exact Boss $C3 arena x 48..207, y 320..463)
        #   - South S6 floating sky-bridge: x=12..19, y=58..63
        encode_type1(0xC2, 0, 32, (3 << 2) | 1),   # x=0..15, y=32..39
        encode_type1(0xC2, 16, 32, (3 << 2) | 1),  # x=16..31, y=32..39
        encode_type1(0xC3, 0, 40, (2 << 2) | 3),   # x=0..5, y=40..47
        encode_type1(0xC3, 0, 48, (2 << 2) | 3),   # x=0..5, y=48..55
        encode_type1(0xC3, 0, 56, (2 << 2) | 3),   # x=0..5, y=56..63
        encode_type1(0xC3, 26, 40, (2 << 2) | 3),  # x=26..31, y=40..47
        encode_type1(0xC3, 26, 48, (2 << 2) | 3),  # x=26..31, y=48..55
        encode_type1(0xC3, 26, 56, (2 << 2) | 3),  # x=26..31, y=56..63
        encode_type1(0xC3, 6, 58, (2 << 2) | 2),   # x=6..11, y=58..63
        encode_type1(0xC3, 20, 58, (2 << 2) | 2),  # x=20..25, y=58..63
        # North cliff rim across x=5..26, y=39:
        # 0x29 checks existing tile against $01DD before placing NW outer cap $09DF, so overlapping
        # a second 0x29 at x=18 suppresses the inner seam and lands NE outer cap $49DF cleanly at x=26.
        encode_type1(0x29, 5, 39, 15),
        encode_type1(0x29, 18, 39, 6),
        # West & East sandstone cliff rims across y=40..57
        encode_type1(0x6B, 5, 40, 15),
        encode_type1(0x6B, 5, 56, 1),
        encode_type1(0x6A, 26, 40, 15),
        encode_type1(0x6A, 26, 56, 1),
        # South cliff overhang rims flanking S6 floating sky-bridge
        encode_type1(0x2E, 5, 58, 5),
        encode_type1(0x2D, 20, 58, 5),
        # Bridge W/E cliff rims alongside S6 shuttle entrance (extend y=58..63 to overwrite inner 0x2E/0x2D caps)
        encode_type1(0x6B, 11, 58, 5),
        encode_type1(0x6A, 20, 58, 5),
        # Corner/bridge-flanking braziers (south braziers at (10,56) & (20,56) flank S6
        # and clear !D8Boss_SocketX=64, !D8Boss_SocketY=440 +/-8px at tx=6..9, ty=53..56)
        encode_type2(0x120, 7, 41),
        encode_type2(0x120, 24, 41),
        encode_type2(0x120, 10, 56),
        encode_type2(0x120, 20, 56),
        # Native pressure-plate floor marker dead-center on Somaria socket (64, 440)
        encode_type3(0xFD0, 7, 54),
    ]
    doors = [bytes.fromhex("6118")]
    return objs, doors


# --- Apply & Revert Engine ----------------------------------------------------

def _verify_expected_baseline(rom: bytes) -> None:
    W.expect_bytes(rom, ENTRANCE_ROOM_PC, struct.pack("<H", 0x0090), "Ent $29 room")
    W.expect(rom[ENTRANCE_DUNGEON_PC] == 0x04, f"Ent $29 dungeon expected $04, got ${rom[ENTRANCE_DUNGEON_PC]:02X}")
    floor = rom[ENTRANCE_FLOOR_PC]
    W.expect(floor == 0xFF, f"Ent $29 floor expected $FF before apply, got ${floor:02X}")

    c92 = struct.unpack_from("<HB", rom, CHEST_92_PC)
    c94 = struct.unpack_from("<HB", rom, CHEST_94_PC)
    W.expect(c92 == (0x0092, 0x25), f"chest[104] expected ($0092, $25), got {c92}")
    W.expect(c94 == (0x8094, 0x4D), f"chest[105] expected ($8094, $4D), got {c94}")

    fc = rom[dm.FLOOR_COUNTS + MAP_SLOT * 2]
    W.expect(fc == 0x31, f"slot 2 floor_counts expected $31, got ${fc:02X}")
    mr = dm.MapRom(rom)
    W.expect(mr.pc(mr.word(dm.ROOM_PTRS + MAP_SLOT * 2)) == SLOT2_ROOMS_PC, "slot 2 rooms_pc drifted")
    W.expect(mr.pc(mr.word(dm.TMPL_PTRS + MAP_SLOT * 2)) == SLOT2_TMPL_PC, "slot 2 tmpl_pc drifted")


def _sync_yazeproj_hash(proj_dir: Path, rom_bytes: bytes) -> dict:
    sha1 = hashlib.sha1(rom_bytes).hexdigest()
    py_path = proj_dir / "project.yaze"
    if not py_path.is_file():
        raise SafetyError(f"Missing project.yaze under {proj_dir}")
    py_lines = py_path.read_text(encoding="utf-8").splitlines(keepends=True)
    updated_py = []
    replaced = False
    for line in py_lines:
        if line.startswith("expected_hash="):
            nl = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")
            updated_py.append(f"expected_hash={sha1}{nl}")
            replaced = True
        else:
            updated_py.append(line)
    if not replaced:
        raise SafetyError(f"Could not find expected_hash= in {py_path}")
    py_path.write_text("".join(updated_py), encoding="utf-8")

    mf_path = proj_dir / "manifest.json"
    if mf_path.is_file():
        mf_data = json.loads(mf_path.read_text(encoding="utf-8"))
        mf_data["romChecksum"] = sha1
        mf_path.write_text(json.dumps(mf_data, indent=2) + "\n", encoding="utf-8")

    return {"project_yaze": str(py_path), "manifest_json": str(mf_path) if mf_path.is_file() else None, "sha1": sha1}


def apply_phase2(
    rom_bytes: bytes,
    out_rom: Path | None = None,
    dry_run: bool = False,
    *,
    allow_live_backup: Path | None = None,
    sync_project_hash: bool = False,
) -> dict:
    if out_rom is not None and not dry_run:
        if allow_live_backup is not None:
            assert_safe_rom_path(out_rom, allow_yazeproj=True)
            assert_no_editor_lock(out_rom)
            bkp_res = allow_live_backup.resolve()
            out_res = out_rom.resolve()
            if bkp_res == out_res or find_yazeproj_dir(bkp_res) is not None or _is_shared_roms_path(bkp_res):
                raise SafetyError(f"Backup path must stay outside .yazeproj and Roms/ and not alias out-rom: {bkp_res}")
        else:
            if sync_project_hash:
                raise SafetyError("--sync-project-hash requires --allow-live-rom-with-backup")
            assert_safe_rom_path(out_rom)

    rom = bytearray(rom_bytes)
    _verify_expected_baseline(rom)

    # 1. Entrance $29 floor: B1 ($FF) -> 1F ($00)
    rom[ENTRANCE_FLOOR_PC] = 0x00

    # 2. Chest table swap: $92 gets Big Chest Gust Jar ($4D); $94 gets Normal Chest Compass ($25)
    struct.pack_into("<HB", rom, CHEST_92_PC, 0x8092, 0x4D)
    struct.pack_into("<HB", rom, CHEST_94_PC, 0x0094, 0x25)

    # 3. Room headers
    def patch_header(rid: int, *, bg2: int | None = None, pal: int | None = None, blk: int | None = None,
                     eff: int | None = None, stair1: int | None = None, stair2: int | None = None) -> None:
        hpc = read_room_header_pc(rom, rid)
        h = bytearray(rom[hpc : hpc + W.HEADER_SIZE])
        if bg2 is not None:
            h[0] = (h[0] & 0x1F) | ((bg2 & 0x07) << 5)
        if pal is not None:
            h[1] = pal
        if blk is not None:
            h[2] = blk
        if eff is not None:
            h[4] = eff
        if stair1 is not None:
            h[10] = stair1
        if stair2 is not None:
            h[11] = stair2
        rom[hpc : hpc + W.HEADER_SIZE] = h

    patch_header(0x90, bg2=0)
    patch_header(0x91, bg2=0)
    patch_header(0x92, bg2=0, stair1=0x93)
    patch_header(0x93, stair1=0x92)
    patch_header(0x95, stair1=0xA7, stair2=0xA0)
    patch_header(0xA0, stair1=0x95, stair2=0xA6)
    patch_header(0xA7, stair1=0x95)
    patch_header(0xA6, bg2=1, stair1=0xA0)
    patch_header(0x96, bg2=6, pal=0x08, blk=0x0A, eff=0x00)

    # 4. Object & Door Streams (copy existing Bank $29 placement if it fits, else bump allocate)
    modified_rooms: dict[int, tuple[bytes, list[bytes], list[bytes]]] = {}
    for rid in (0x90, 0x91, 0x92, 0x93, 0x94, 0x95, 0xA0, 0xA7, 0xA6, 0x96):
        _, stream, _, _ = read_room_stream(rom, rid)
        if rid == 0x90:
            modified_rooms[rid] = (stream.header, build_room_90_objects(stream.lists[0]), stream.doors)
        elif rid == 0x91:
            modified_rooms[rid] = (stream.header, build_room_91_objects(stream.lists[0]), stream.doors)
        elif rid == 0x92:
            o, d = build_room_92_objects(stream.lists[0])
            modified_rooms[rid] = (stream.header, o, d)
        elif rid == 0x93:
            o, d = build_room_93_objects(stream.lists[0])
            modified_rooms[rid] = (stream.header, o, d)
        elif rid == 0x94:
            modified_rooms[rid] = (stream.header, build_room_94_objects(stream.lists[0]), stream.doors)
        elif rid == 0x95:
            modified_rooms[rid] = (stream.header, build_room_95_objects(stream.lists[0]), stream.doors)
        elif rid == 0xA0:
            modified_rooms[rid] = (stream.header, build_room_A0_objects(stream.lists[0]), stream.doors)
        elif rid == 0xA7:
            modified_rooms[rid] = (stream.header, build_room_A7_objects(stream.lists[0]), [])
        elif rid == 0xA6:
            o, d = build_room_A6_objects(stream.lists[0])
            modified_rooms[rid] = (stream.header, o, d)
        elif rid == 0x96:
            o, d = build_room_96_objects()
            modified_rooms[rid] = (b"\x01\x00", o, d)

    other_spans = collect_used_object_spans(rom, set(modified_rooms.keys()))
    # Check existing high-water inside Bank $29 safe alloc region from ALL unmodified rooms
    alloc_cursor = BANK29_SAFE_ALLOC_START
    for a, b, _ in other_spans:
        if BANK29_SAFE_ALLOC_START <= a < BANK29_SAFE_ALLOC_END:
            alloc_cursor = max(alloc_cursor, b)

    alloc_log = {}
    new_spans = list(other_spans)
    for rid, (hdr, objs, doors) in modified_rooms.items():
        old_pc, old_stream, old_obj_ptr, old_door_ptr = read_room_stream(rom, rid)
        encoded, door_off = W.encode_object_stream(hdr, [objs, [], []], doors)
        if len(encoded) <= old_stream.raw_len and all(
            not W.overlaps((old_pc, old_pc + len(encoded)), (a, b)) for a, b, _ in new_spans
        ):
            target_pc = old_pc
            placement = "in_place"
        else:
            target_pc = alloc_cursor
            end_pc = target_pc + len(encoded)
            if end_pc > BANK29_SAFE_ALLOC_END:
                raise MemoryError(f"Bank $29 safe allocation region overflow on room ${rid:02X}")
            for a, b, other_id in new_spans:
                if W.overlaps((target_pc, end_pc), (a, b)):
                    raise AssertionError(f"Overlap between ${rid:02X} and ${other_id:02X}")
            alloc_cursor = end_pc
            placement = "bank29_alloc"

        rom[target_pc : target_pc + len(encoded)] = encoded
        rom[W.OBJECT_TABLE_PC + rid * 3 : W.OBJECT_TABLE_PC + rid * 3 + 3] = W.encode_long(target_pc, old_obj_ptr)
        rom[W.DOOR_TABLE_PC + rid * 3 : W.DOOR_TABLE_PC + rid * 3 + 3] = W.encode_long(
            target_pc + door_off, old_door_ptr
        )
        new_spans.append((target_pc, target_pc + len(encoded), rid))
        alloc_log[f"0x{rid:02X}"] = {
            "placement": placement,
            "pc": f"0x{target_pc:06X}",
            "len_before": old_stream.raw_len,
            "len_after": len(encoded),
            "doors": [d.hex() for d in doors],
        }

    # 5. Inverted Pause Map (slot 2) written cleanly in-place
    rom[dm.FLOOR_COUNTS + MAP_SLOT * 2] = (INVERTED_SLOT2_UPPERS << 4) | INVERTED_SLOT2_BASEMENTS
    struct.pack_into("<H", rom, dm.BOSS_ROOMS + MAP_SLOT * 2, 0x0096)
    rom[dm.BOSS_FLOORS + MAP_SLOT * 2] = INVERTED_SLOT2_BOSS_FLOOR & 0xFF
    rom[dm.BOSS_FLOORS + MAP_SLOT * 2 + 1] = 0x00

    grid_bytes = bytearray()
    tmpl_bytes = bytearray()
    for _fname, cells in INVERTED_SLOT2_GRIDS:
        for r in range(5):
            for c in range(5):
                rid = cells.get((r, c), dm.EMPTY)
                grid_bytes.append(rid)
                if rid != dm.EMPTY:
                    tmpl_bytes.append(INVERTED_ROOM_TEMPLATES[rid])

    assert len(grid_bytes) == 100
    assert len(tmpl_bytes) == 11 <= SLOT2_TMPL_CAPACITY
    rom[SLOT2_ROOMS_PC : SLOT2_ROOMS_PC + 100] = grid_bytes
    rom[SLOT2_TMPL_PC : SLOT2_TMPL_PC + len(tmpl_bytes)] = tmpl_bytes
    for i in range(len(tmpl_bytes), SLOT2_TMPL_CAPACITY):
        rom[SLOT2_TMPL_PC + i] = 0xFF

    out_bytes = bytes(rom)
    backup_info = None
    sync_info = None
    if out_rom is not None and not dry_run:
        if allow_live_backup is not None:
            pre_bytes = out_rom.read_bytes() if out_rom.exists() else rom_bytes
            pre_sha256 = hashlib.sha256(pre_bytes).hexdigest()
            allow_live_backup.parent.mkdir(parents=True, exist_ok=True)
            allow_live_backup.write_bytes(pre_bytes)
            if hashlib.sha256(allow_live_backup.read_bytes()).hexdigest() != pre_sha256:
                raise SafetyError(f"Backup SHA-256 verification failed for {allow_live_backup}")
            backup_info = {"path": str(allow_live_backup), "sha256": pre_sha256}
        out_rom.parent.mkdir(parents=True, exist_ok=True)
        out_rom.write_bytes(out_bytes)
        if sync_project_hash:
            proj_dir = find_yazeproj_dir(out_rom)
            if proj_dir is None:
                raise SafetyError(f"--sync-project-hash requires out_rom inside a .yazeproj bundle: {out_rom}")
            sync_info = _sync_yazeproj_hash(proj_dir, out_bytes)

    result = {
        "mode": "apply",
        "dry_run": dry_run,
        "in_sha256": hashlib.sha256(rom_bytes).hexdigest(),
        "out_sha256": hashlib.sha256(out_bytes).hexdigest(),
        "alloc_high_water": f"0x{alloc_cursor:06X}",
        "alloc_free_remaining": BANK29_SAFE_ALLOC_END - alloc_cursor,
        "rooms": alloc_log,
        "pause_map_slot2": {
            "basements": INVERTED_SLOT2_BASEMENTS,
            "uppers": INVERTED_SLOT2_UPPERS,
            "boss_room": "0x96",
            "boss_floor": INVERTED_SLOT2_BOSS_FLOOR,
            "room_count": len(tmpl_bytes),
        },
    }
    if backup_info is not None:
        result["backup"] = backup_info
    if sync_info is not None:
        result["project_hash_sync"] = sync_info
    return result


def revert_phase2(in_rom: Path, baseline_rom: Path, out_rom: Path) -> dict:
    assert_safe_rom_path(out_rom)
    base = baseline_rom.read_bytes()
    out_rom.parent.mkdir(parents=True, exist_ok=True)
    out_rom.write_bytes(base)
    return {
        "mode": "revert",
        "in_sha256": hashlib.sha256(in_rom.read_bytes()).hexdigest(),
        "baseline_sha256": hashlib.sha256(base).hexdigest(),
        "out_sha256": hashlib.sha256(out_rom.read_bytes()).hexdigest(),
    }


# --- Sandbox ASM Patcher (Phase 2 Build Testing Only) -------------------------

def patch_sandbox_asm(sandbox_src: Path) -> dict:
    """Flip SkyRoom_List / SkyRoom_Enclosed & RoomsWithPitDamage_Ext ONLY inside an isolated sandbox."""
    assert_safe_sandbox_dir(sandbox_src)

    sky_path = sandbox_src / "Dungeons/sky_room_sky.asm"
    pit_path = sandbox_src / "Dungeons/sky_pit_damage.asm"
    if not sky_path.is_file() or not pit_path.is_file():
        raise FileNotFoundError(f"Missing sky ASM files under sandbox {sandbox_src}")

    sky_txt = sky_path.read_text(encoding="utf-8")
    old_lists = re.search(
        r"SkyRoom_List:\n.*?SkyRoom_Enclosed_end:",
        sky_txt,
        flags=re.DOTALL,
    )
    if not old_lists:
        raise ValueError("Could not locate SkyRoom_List..SkyRoom_Enclosed_end in sandbox sky_room_sky.asm")
    new_lists = (
        "SkyRoom_List:\n"
        "  dw $0093, $0094, $0095, $00A0, $00B0, $00A7, $00A6, $0096\n"
        "SkyRoom_List_end:\n\n"
        "SkyRoom_Enclosed:\n"
        "  dw $008C, $0090, $0091, $0092, $009B, $009C, $009D\n"
        "SkyRoom_Enclosed_end:"
    )
    sky_txt = sky_txt[: old_lists.start()] + new_lists + sky_txt[old_lists.end() :]
    sky_path.write_text(sky_txt, encoding="utf-8")

    pit_txt = pit_path.read_text(encoding="utf-8")
    # 63 -> 62 words (9 old open sky rooms -> 8 open sky rooms $93..$96)
    pit_txt = pit_txt.replace("!PIT_DAMAGE_EXT_WORDS = (63+", "!PIT_DAMAGE_EXT_WORDS = (62+")
    pit_txt = re.sub(
        r"if !ENABLE_D5_AF_PIT_RESET == 1 && !ENABLE_D5_BF_PIT_RESET == 1\s+"
        r"org \$33F860 ; @hook module=Dungeons kind=data protected_size=\d+ name=RoomsWithPitDamageExt\s+"
        r"assert[^\n]+\n"
        r"elseif !ENABLE_D5_AF_PIT_RESET == 1 \|\| !ENABLE_D5_BF_PIT_RESET == 1\s+"
        r"org \$33F860 ; @hook module=Dungeons kind=data protected_size=\d+ name=RoomsWithPitDamageExt\s+"
        r"assert[^\n]+\n"
        r"else\s+"
        r"org \$33F860 ; @hook module=Dungeons kind=data protected_size=\d+ name=RoomsWithPitDamageExt\s+"
        r"assert[^\n]+\nendif",
        (
            "if !ENABLE_D5_AF_PIT_RESET == 1 && !ENABLE_D5_BF_PIT_RESET == 1\n"
            "  org $33F860 ; @hook module=Dungeons kind=data protected_size=128 name=RoomsWithPitDamageExt\n"
            "  assert read4($33F860) == 0 && read4($33F8D8) == 0 && read4($33F8DC) == 0, \"Extended pit-damage table slot in bank $33 is not free\"\n"
            "elseif !ENABLE_D5_AF_PIT_RESET == 1 || !ENABLE_D5_BF_PIT_RESET == 1\n"
            "  org $33F860 ; @hook module=Dungeons kind=data protected_size=126 name=RoomsWithPitDamageExt\n"
            "  assert read4($33F860) == 0 && read4($33F8D8) == 0 && read2($33F8DC) == 0, \"Extended pit-damage table slot in bank $33 is not free\"\n"
            "else\n"
            "  org $33F860 ; @hook module=Dungeons kind=data protected_size=124 name=RoomsWithPitDamageExt\n"
            "  assert read4($33F860) == 0 && read4($33F8D8) == 0, \"Extended pit-damage table slot in bank $33 is not free\"\n"
            "endif"
        ),
        pit_txt,
        count=1,
    )
    pit_txt = pit_txt.replace(
        "  dw $0090, $0091, $0092, $0093, $0094, $0095, $00A0, $00B0, $00A7\n",
        "  dw $0093, $0094, $0095, $00A0, $00B0, $00A7, $00A6, $0096\n",
    )
    pit_path.write_text(pit_txt, encoding="utf-8")
    return {
        "sandbox_src": str(sandbox_src),
        "open_sky_rooms": [f"0x{r:02X}" for r in PHASE2_OPEN_SKY_ROOMS],
        "enclosed_rooms": [f"0x{r:02X}" for r in PHASE2_ENCLOSED_ROOMS],
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--in-rom", type=Path, help="Input baseline private ROM")
    ap.add_argument("--out-rom", type=Path, help="Output ROM path")
    ap.add_argument("--mode", choices=("apply", "revert", "patch-sandbox-asm"), required=True)
    ap.add_argument("--baseline-rom", type=Path, help="Baseline ROM for --mode revert")
    ap.add_argument("--sandbox-src", type=Path, help="Isolated source copy for --mode patch-sandbox-asm")
    ap.add_argument(
        "--allow-live-rom-with-backup",
        type=Path,
        default=None,
        help="Explicit Phase 3 override for a .yazeproj ROM (requires unlocked editor, writes & verifies backup first)",
    )
    ap.add_argument(
        "--sync-project-hash",
        action="store_true",
        help="Update project.yaze expected_hash and manifest.json romChecksum after live .yazeproj apply",
    )
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    try:
        if args.mode == "patch-sandbox-asm":
            if args.sandbox_src is None:
                ap.error("--sandbox-src is required for --mode patch-sandbox-asm")
            res = patch_sandbox_asm(args.sandbox_src)
            print(json.dumps(res, indent=2))
            return 0

        if args.in_rom is None:
            ap.error("--in-rom is required")
        if args.mode == "apply":
            if not args.dry_run and args.out_rom is None:
                ap.error("--out-rom is required unless --dry-run")
            res = apply_phase2(
                args.in_rom.read_bytes(),
                args.out_rom,
                dry_run=args.dry_run,
                allow_live_backup=args.allow_live_rom_with_backup,
                sync_project_hash=args.sync_project_hash,
            )
        else:
            if args.baseline_rom is None or args.out_rom is None:
                ap.error("--baseline-rom and --out-rom are required for --mode revert")
            res = revert_phase2(args.in_rom, args.baseline_rom, args.out_rom)
        print(json.dumps(res, indent=2))
        return 0
    except SafetyError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
