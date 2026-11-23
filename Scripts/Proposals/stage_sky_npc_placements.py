#!/usr/bin/env python3
"""Reversible Sky Islands NPC Placement & Spriteset Stager (The Loomi + Wind Tribe).

Stages Phase-2 Sky Islands NPC spritesets, palettes, and world/interior placements
onto a PRIVATE copy of an editable Oracle of Secrets ROM (base_rom_b68_1.sfc or
staged Sky layout ROM):

  1. Sprite Blocksets ($00:DB57, PC 0x005B57):
       - OW $3E ($86/$8D/$8E Loomi Sky), OW $3F ($84+$85 Wind Tribe Island),
         UW $7B (hdr $3B, Room $00F7 Wind Tribe Temple 1F),
         UW $7C (hdr $3C, OOSR Loomi Homes Interiors)
       -> [0x3D, 0x84, 0x85, 0x42] = Global [$B0, $F7 (Loomi, Slot 1),
          $F8 (Wind Tribe, Slot 2), $B5 (Farore, Slot 3)].
          Leaves Slot 3 100% open for Farore & NightPoe ($EC/$EE).

  2. Special Overworld SprGfx ($02:E6E1, PC 0x0166E1) & SprPal ($02:E701, PC 0x016701):
       - $84, $85       : SprGfx = $3F, SprPal = $01
       - $86, $8D, $8E  : SprGfx = $3E, SprPal = $01
       (SprPal $01 supplies SP5=aux3[$03] Meadow-Green/Farore & SP6=aux3[$0A] Sun-Gold;
        Universal LW SP4/SP3/SP2 cover Sky-Blue, Dawn-Pink, Wind Tribe, Clouds & Feather.)

  3. Overworld NPC Placements (Bank $09 top-down allocation in 0x04D234..0x04D2B1,
     preserving 0x04D233 terminator & low-end 0x04D234+ for Graveyard/Korok K1;
     exact ph0/ph1/ph2 parity across OW_SPR_PTRS_EXPANDED):
       - $84+$85 (Wide 2x1, stored in parent $84, x in 0..63; $85 keeps empty $C881):
           6 Wind Tribe NPCs ($3E): Gregal, Scholar, Hailey on $84;
           Hailey, Gregal, Siroc on $85.
       - $86 (Loomi Sky Village):
           8 Loomi NPCs ($2F): Elder Gentari, Blue, Feather, Gold, Pink, Green
           (all on verified walkable $9DE/$8D6 turf) + 2 bobbing Lakitu
           Cloud-Riders hovering over open sky $128 airlanes.
       - $8D (West Hub): 1 Sky-Blue Lakitu Cloud-Rider ($2F) at (10, 8).
       - $8E (Crossroads Hub): 1 Sun-Gold Lakitu Cloud-Rider ($2F) at (23, 5).

  4. Wind Tribe Temple 1F Interior (Room $00F7):
       - Header spriteset -> $3B (effective UW Spriteset $7B -> Slot 1 $F7, Slot 2 $F8).
       - 6 NPCs allocated top-down in Bank $09 free UW tail 0x04EB00..0x04EC9C
         (strictly preserving Wave 6 0x04EABC..0x04EAED & empty sentinel 0x04EC9E):
           1 Loomi Emissary ($2F sub $00) + 5 Wind Tribe NPCs ($3E subs $00..$03)
           matching WIND_TRIBE_TEMPLE_ARCHITECTURE.md Table 2.1.

Safety:
  - Strictly refuses live `.yazeproj/`, shared `Roms/`, `DevBuilds/`, or main
    checkout targets (exit code 3).
  - Supports `--mode apply`, `--mode revert` (exact SHA-256 restore via
    compare-and-swap receipt JSON), and `--mode check`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
import zlib
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Tools"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import lyra_native_loaders as native  # noqa: E402
import scene_intent_common as sic  # noqa: E402

# ROM table PC offsets (LoROM unheadered)
SPRITE_BLOCKSET_PC = 0x005B57  # $00:DB57 (4 bytes/spriteset; global = byte + $73)
SW_SPR_GFX_PC = 0x0166E1       # $02:E6E1 ($80-$9F, 32 B)
SW_SPR_PAL_PC = 0x016701       # $02:E701 ($80-$9F, 32 B)
OW_SPR_PTRS_EXPANDED = (0x141438, 0x141578, 0x1416B8)  # ph0, ph1, ph2 (16-bit ptrs into Bank $09)
UW_ROOM_SPR_PTRS_PC = 0x04D2B2  # $09:D2B2 (296 rooms x 2 B, Bank $09)

# Free Bank $09 allocation windows (top-down allocation avoids low-end collisions)
BANK09_OW_POOL_START = 0x04D234  # 0x04D233 must remain 0xFF terminator for preceding list
BANK09_OW_POOL_END = 0x04D2B2    # Exclusive; 0x04D2B2 starts RoomData_SpritePointers
BANK09_UW_POOL_START = 0x04EB00  # Strictly above Wave 6 expanded rooms (0x04EABC..0x04EAED)
BANK09_UW_POOL_END = 0x04EC9C    # Exclusive; leaves 0x04EC9C..0x04EC9D zero & 0x04EC9E=0xFF untouched

EMPTY_OW_SPR_PTR = 0xC881
SPRITE_LOOMI_ID = 0x2F
SPRITE_WIND_TRIBE_ID = 0x3E

# Unified Sky Spriteset: Slot 0=$B0 ($3D), Slot 1=$F7 Loomi ($84),
# Slot 2=$F8 Wind Tribe ($85), Slot 3=$B5 Farore ($42).
SKY_SPRITESET_BYTES = bytes([0x3D, 0x84, 0x85, 0x42])
SKY_SPRITESET_IDS: tuple[int, ...] = (0x3E, 0x3F, 0x7B, 0x7C)

# Special Overworld SprGfx & SprPal assignments ($80-$9F)
SKY_OW_SPR_GFX: dict[int, int] = {
    0x84: 0x3F,
    0x85: 0x3F,
    0x86: 0x3E,
    0x8D: 0x3E,
    0x8E: 0x3E,
}
SKY_OW_SPR_PAL: dict[int, int] = {
    0x84: 0x01,
    0x85: 0x01,
    0x86: 0x01,
    0x8D: 0x01,
    0x8E: 0x01,
}

# Overworld Sky NPC placements: map_id -> tuple of (y, x, sprite_id, label)
# Wide 2x1 $84+$85 stores all sprites in parent $84 with x in 0..63 ($85 = empty $C881).
SKY_OW_PLACEMENTS: dict[int, tuple[tuple[int, int, int, str], ...]] = {
    0x84: (
        (10, 15, SPRITE_WIND_TRIBE_ID, "Basin Lorekeeper — Elder Gregal ($84 15,10)"),
        (13, 12, SPRITE_WIND_TRIBE_ID, "Wind Basin Scholar ($84 12,13)"),
        (16, 19, SPRITE_WIND_TRIBE_ID, "Basin Attendant — Maiden Hailey ($84 19,16)"),
        (13, 47, SPRITE_WIND_TRIBE_ID, "Temple Greeter — Maiden Hailey ($85 15,13)"),
        (13, 54, SPRITE_WIND_TRIBE_ID, "Wind Tribe Elder — Gregal ($85 22,13)"),
        (20, 48, SPRITE_WIND_TRIBE_ID, "South Bridge Sentinel — Matriarch Siroc ($85 16,20)"),
    ),
    0x86: (
        (11, 9, SPRITE_LOOMI_ID, "Sky Elder Gentari ($86 9,11 -> sub $07)"),
        (14, 16, SPRITE_LOOMI_ID, "Sky-Blue Loomi ($86 16,14 -> sub $00)"),
        (11, 20, SPRITE_LOOMI_ID, "Feather-Carrier Loomi ($86 20,11 -> sub $08)"),
        (19, 11, SPRITE_LOOMI_ID, "Sun-Gold Loomi ($86 11,19 -> sub $02)"),
        (20, 19, SPRITE_LOOMI_ID, "Dawn-Pink Loomi ($86 19,20 -> sub $01)"),
        (18, 15, SPRITE_LOOMI_ID, "Meadow-Green Loomi ($86 15,18 -> sub $03)"),
        (15, 29, SPRITE_LOOMI_ID, "Sky-Blue Lakitu Cloud-Rider ($86 29,15 -> sub $04)"),
        (21, 3, SPRITE_LOOMI_ID, "Dawn-Pink Lakitu Cloud-Rider ($86 3,21 -> sub $05)"),
    ),
    0x8D: (
        (8, 10, SPRITE_LOOMI_ID, "Sky-Blue Lakitu Cloud-Rider ($8D 10,8 -> sub $04)"),
    ),
    0x8E: (
        (5, 23, SPRITE_LOOMI_ID, "Sun-Gold Lakitu Cloud-Rider ($8E 23,5 -> sub $06)"),
    ),
}

# Room $00F7 Wind Tribe Temple 1F Sanctuary: (y, x, sprite_id, subtype, layer, label)
WIND_TRIBE_TEMPLE_ROOM = 0x00F7
WIND_TRIBE_TEMPLE_HEADER_SPRITESET = 0x3B  # Effective UW Spriteset = $3B + $40 = $7B
SKY_UW_ROOM_F7_PLACEMENTS: tuple[tuple[int, int, int, int, int, str], ...] = (
    (25, 5, SPRITE_LOOMI_ID, 0x00, 0, "Loomi Emissary (South Foyer 5,25)"),
    (24, 10, SPRITE_WIND_TRIBE_ID, 0x03, 0, "Foyer Scholar (South Foyer 10,24)"),
    (18, 5, SPRITE_WIND_TRIBE_ID, 0x01, 0, "Maiden Hailey (Processional Nave W 5,18)"),
    (18, 10, SPRITE_WIND_TRIBE_ID, 0x03, 0, "Wind-Bell Scholar (Processional Nave E 10,18)"),
    (6, 7, SPRITE_WIND_TRIBE_ID, 0x00, 0, "Elder Gregal (North Wind Crest Dais 7,6)"),
    (7, 9, SPRITE_WIND_TRIBE_ID, 0x02, 0, "Matriarch Siroc (North Archive Dais 9,7)"),
)

MAIN_CHECKOUT = Path("/Users/scawful/src/hobby/oracle-of-secrets")


def sha256_bytes(data: bytes | bytearray) -> str:
    return hashlib.sha256(data).hexdigest()


def ensure_safe_target(path: Path) -> None:
    """Refuse live .yazeproj/, shared Roms/, DevBuilds/, or main checkout targets (exit 3)."""
    resolved = path.resolve()
    parts = set(resolved.parts)
    low = str(resolved).lower()
    if (
        ".yazeproj" in low
        or "Roms" in parts
        or "DevBuilds" in parts
        or resolved == MAIN_CHECKOUT
        or str(resolved).startswith(str(MAIN_CHECKOUT) + "/")
    ):
        print(
            f"[REFUSED] Protected ROM path cannot be modified directly: {resolved}",
            file=sys.stderr,
        )
        raise SystemExit(3)


def pc_to_bank09_ptr(pc: int) -> int:
    if not (0x048000 <= pc <= 0x04FFFF):
        raise ValueError(f"PC 0x{pc:06X} is outside Bank $09 ($048000..$04FFFF)")
    return 0x8000 + (pc - 0x048000)


def encode_ow_sprite_list(entries: tuple[tuple[int, int, int, str], ...]) -> bytes:
    out = bytearray()
    for y, x, sid, _ in entries:
        if not (0 <= y <= 63 and 0 <= x <= 63 and 0 <= sid <= 0xF2):
            raise ValueError(f"Invalid OW sprite entry: y={y} x={x} sid=${sid:02X}")
        out.extend((y & 0x3F, x & 0x3F, sid & 0xFF))
    out.append(0xFF)
    return bytes(out)


def encode_uw_sprite_list(entries: tuple[tuple[int, int, int, int, int, str], ...]) -> bytes:
    out = bytearray([0x00])  # sort byte = 0
    for y, x, sid, subtype, layer, _ in entries:
        if not (0 <= y <= 31 and 0 <= x <= 31 and 0 <= sid <= 0xF2):
            raise ValueError(f"Invalid UW sprite entry: y={y} x={x} sid=${sid:02X}")
        if (subtype & 0x07) == 0x07:
            raise ValueError(f"UW subtype ${subtype:02X} hits Overlord hazard (b1 >= $E0)")
        b0 = ((layer & 0x01) << 7) | ((subtype & 0x18) << 2) | (y & 0x1F)
        b1 = ((subtype & 0x07) << 5) | (x & 0x1F)
        if b1 >= 0xE0:
            raise ValueError(f"Encoded b1=${b1:02X} triggers Overlord check")
        out.extend((b0, b1, sid & 0xFF))
    out.append(0xFF)
    return bytes(out)


def allocate_top_down_run(
    rom: bytes | bytearray,
    start: int,
    end: int,
    length: int,
    fill_byte: int,
    margin_below: int = 1,
) -> int:
    """Find the highest contiguous `fill_byte` run inside [start, end) with `margin_below` guard bytes."""
    need = length + margin_below
    run = 0
    for pc in range(end - 1, start - 1, -1):
        if rom[pc] == fill_byte:
            run += 1
            if run >= need:
                return pc + margin_below
        else:
            run = 0
    raise RuntimeError(
        f"Insufficient contiguous 0x{fill_byte:02X} space in 0x{start:06X}..0x{end:06X} "
        f"(needed {length} B + {margin_below} B margin)"
    )


def existing_run_pc(
    rom: bytes | bytearray,
    ptr_pc: int,
    blob: bytes,
    start: int,
    end: int,
) -> int | None:
    """Return the PC a Bank $09 pointer already targets when it holds `blob` inside [start, end).

    A replay then reuses that address instead of allocating a second copy.
    """
    ptr = rom[ptr_pc] | (rom[ptr_pc + 1] << 8)
    if ptr < 0x8000:
        return None
    pc = 0x048000 + (ptr - 0x8000)
    if start <= pc and pc + len(blob) <= end and bytes(rom[pc : pc + len(blob)]) == blob:
        return pc
    return None


def apply_patch(
    rom: bytearray,
    patches: list[dict[str, Any]],
    pc: int,
    new_bytes: bytes,
    label: str,
) -> None:
    old_bytes = bytes(rom[pc : pc + len(new_bytes)])
    patches.append(
        {
            "label": label,
            "pc": f"0x{pc:06X}",
            "len": len(new_bytes),
            "before_hex": old_bytes.hex(),
            "after_hex": new_bytes.hex(),
        }
    )
    rom[pc : pc + len(new_bytes)] = new_bytes


def sprite_pointer_tables(directory) -> tuple[int, ...]:
    if directory is None:
        return OW_SPR_PTRS_EXPANDED
    _, _, entries = directory
    return OW_SPR_PTRS_EXPANDED + tuple(native.pc(entries[eid][0]) for eid in (16, 17, 18))


def refresh_sprite_checksums(rom: bytearray, patches: list[dict[str, Any]]) -> None:
    # Keep the installed record order, including on replay of a noncanonical directory.
    start = native.DIRECTORY_PC
    directory = bytearray(rom[start : start + native.DIRECTORY_SIZE])
    used_size = struct.unpack_from("<H", directory, 12)[0]
    for offset in range(32, used_size, 16):
        eid, _, address, rows, stride, _ = struct.unpack_from("<HHIHHI", directory, offset)
        if eid in (16, 17, 18):
            pc = native.pc(address)
            struct.pack_into("<I", directory, offset + 12, zlib.crc32(rom[pc : pc + rows * stride]))
    struct.pack_into("<I", directory, 28, 0)
    struct.pack_into("<I", directory, 28, zlib.crc32(directory))
    apply_patch(rom, patches, start, bytes(directory), "Native sprite table and directory checksums")


def stage_sky_npcs(rom_bytes: bytes) -> tuple[bytes, dict[str, Any]]:
    """Apply all Sky Islands NPC spritesets, palettes, and placements to ROM bytes."""
    rom = bytearray(rom_bytes)
    pre_sha = sha256_bytes(rom)
    patches: list[dict[str, Any]] = []

    if rom[0x04D233] != 0xFF:
        raise RuntimeError(
            f"Expected 0xFF terminator at 0x04D233 before Bank $09 OW pool, got 0x{rom[0x04D233]:02X}"
        )
    if rom[0x04EC9E] != 0xFF:
        raise RuntimeError(
            f"Expected 0xFF empty-room sentinel at 0x04EC9E, got 0x{rom[0x04EC9E]:02X}"
        )

    directory = native.read_native_directory(rom_bytes, experimental_page_tile16=True)

    # 1. Unified Sky Spritesets ($3E, $3F, $7B, $7C) in $00:DB57
    for ss_id in SKY_SPRITESET_IDS:
        pc = SPRITE_BLOCKSET_PC + ss_id * 4
        apply_patch(
            rom,
            patches,
            pc,
            SKY_SPRITESET_BYTES,
            f"Spriteset ${ss_id:02X} -> [$3D,$84,$85,$42] (Global [$B0,$F7,$F8,$B5])",
        )

    # 2. Special OW SprGfx & SprPal ($84, $85, $86, $8D, $8E)
    for map_id, gfx_id in sorted(SKY_OW_SPR_GFX.items()):
        apply_patch(
            rom,
            patches,
            SW_SPR_GFX_PC + (map_id - 0x80),
            bytes([gfx_id]),
            f"SW SprGfx[${map_id:02X}] -> ${gfx_id:02X}",
        )
    for map_id, pal_id in sorted(SKY_OW_SPR_PAL.items()):
        apply_patch(
            rom,
            patches,
            SW_SPR_PAL_PC + (map_id - 0x80),
            bytes([pal_id]),
            f"SW SprPal[${map_id:02X}] -> ${pal_id:02X}",
        )

    # 3. Overworld Sky NPC sprite lists in Bank $09 (top-down allocation)
    encoded_ow_lists: dict[int, bytes] = {
        m: encode_ow_sprite_list(entries) for m, entries in sorted(SKY_OW_PLACEMENTS.items())
    }
    ow_blob = b"".join(encoded_ow_lists[m] for m in sorted(encoded_ow_lists))
    ow_alloc_pc = existing_run_pc(
        rom,
        OW_SPR_PTRS_EXPANDED[0] + min(encoded_ow_lists) * 2,
        ow_blob,
        BANK09_OW_POOL_START,
        BANK09_OW_POOL_END,
    )
    if ow_alloc_pc is None:
        ow_alloc_pc = allocate_top_down_run(
            rom,
            BANK09_OW_POOL_START,
            BANK09_OW_POOL_END,
            len(ow_blob),
            fill_byte=0xFF,
            margin_below=1,
        )

    ow_ptrs: dict[int, int] = {}
    cursor = ow_alloc_pc
    for map_id in sorted(encoded_ow_lists):
        chunk = encoded_ow_lists[map_id]
        ow_ptrs[map_id] = pc_to_bank09_ptr(cursor)
        apply_patch(
            rom,
            patches,
            cursor,
            chunk,
            f"OW ${map_id:02X} Sky NPC sprite list ({len(SKY_OW_PLACEMENTS[map_id])} sprites)",
        )
        cursor += len(chunk)

    # Wire ph0/ph1/ph2 parity pointers for $84, $86, $8D, $8E (and keep $85 -> $C881)
    ow_ptrs_with_child = {**ow_ptrs, 0x85: EMPTY_OW_SPR_PTR}
    for tbl_pc in sprite_pointer_tables(directory):
        for map_id, ptr in sorted(ow_ptrs_with_child.items()):
            apply_patch(
                rom,
                patches,
                tbl_pc + map_id * 2,
                struct.pack("<H", ptr),
                f"OW sprite table ${tbl_pc:06X} ptr[${map_id:02X}] -> ${ptr:04X}",
            )
    if directory is not None:
        refresh_sprite_checksums(rom, patches)

    # 4. Wind Tribe Temple 1F Interior (Room $00F7)
    rh = sic.read_room_header(rom, WIND_TRIBE_TEMPLE_ROOM)
    if not rh:
        raise RuntimeError(f"Failed to read Room ${WIND_TRIBE_TEMPLE_ROOM:04X} header")
    f7_hdr_ss_pc = rh["header_pc"] + 3
    apply_patch(
        rom,
        patches,
        f7_hdr_ss_pc,
        bytes([WIND_TRIBE_TEMPLE_HEADER_SPRITESET]),
        f"Room $00F7 header spriteset -> ${WIND_TRIBE_TEMPLE_HEADER_SPRITESET:02X} (effective UW $7B)",
    )

    uw_blob = encode_uw_sprite_list(SKY_UW_ROOM_F7_PLACEMENTS)
    uw_alloc_pc = existing_run_pc(
        rom,
        UW_ROOM_SPR_PTRS_PC + WIND_TRIBE_TEMPLE_ROOM * 2,
        uw_blob,
        BANK09_UW_POOL_START,
        BANK09_UW_POOL_END,
    )
    if uw_alloc_pc is None:
        uw_alloc_pc = allocate_top_down_run(
            rom,
            BANK09_UW_POOL_START,
            BANK09_UW_POOL_END,
            len(uw_blob),
            fill_byte=0x00,
            margin_below=1,
        )
    uw_ptr = pc_to_bank09_ptr(uw_alloc_pc)
    apply_patch(
        rom,
        patches,
        uw_alloc_pc,
        uw_blob,
        f"Room $00F7 UW sprite list ({len(SKY_UW_ROOM_F7_PLACEMENTS)} NPCs)",
    )
    apply_patch(
        rom,
        patches,
        UW_ROOM_SPR_PTRS_PC + WIND_TRIBE_TEMPLE_ROOM * 2,
        struct.pack("<H", uw_ptr),
        f"Room $00F7 UW sprite ptr -> ${uw_ptr:04X}",
    )

    out_bytes = bytes(rom)
    verify_staged_rom(out_bytes)
    post_sha = sha256_bytes(out_bytes)

    receipt = {
        "schema": "oos.sky_npc_placements.v1",
        "pre_sha256": pre_sha,
        "post_sha256": post_sha,
        "spritesets": {f"0x{s:02X}": list(SKY_SPRITESET_BYTES) for s in SKY_SPRITESET_IDS},
        "ow_alloc_pc": f"0x{ow_alloc_pc:06X}",
        "ow_alloc_len": len(ow_blob),
        "ow_ptrs": {f"0x{m:02X}": f"0x{p:04X}" for m, p in sorted(ow_ptrs.items())},
        "uw_room_f7_alloc_pc": f"0x{uw_alloc_pc:06X}",
        "uw_room_f7_alloc_len": len(uw_blob),
        "uw_room_f7_ptr": f"0x{uw_ptr:04X}",
        "uw_room_f7_header_ss_pc": f"0x{f7_hdr_ss_pc:06X}",
        "ow_npc_count": sum(len(v) for v in SKY_OW_PLACEMENTS.values()),
        "uw_npc_count": len(SKY_UW_ROOM_F7_PLACEMENTS),
        "patches": patches,
    }
    return out_bytes, receipt


def verify_staged_rom(rom: bytes) -> dict[str, Any]:
    """Verify all Sky NPC spritesets, palettes, OW ph0/1/2 lists, and Room $00F7 data."""
    errors: list[str] = []

    for ss_id in SKY_SPRITESET_IDS:
        pc = SPRITE_BLOCKSET_PC + ss_id * 4
        got = rom[pc : pc + 4]
        if got != SKY_SPRITESET_BYTES:
            errors.append(
                f"Spriteset ${ss_id:02X} mismatch: got {got.hex()} expected {SKY_SPRITESET_BYTES.hex()}"
            )

    for map_id, gfx_id in sorted(SKY_OW_SPR_GFX.items()):
        got = rom[SW_SPR_GFX_PC + (map_id - 0x80)]
        if got != gfx_id:
            errors.append(f"SW SprGfx[${map_id:02X}]={got:02X} != {gfx_id:02X}")

    for map_id, pal_id in sorted(SKY_OW_SPR_PAL.items()):
        got = rom[SW_SPR_PAL_PC + (map_id - 0x80)]
        if got != pal_id:
            errors.append(f"SW SprPal[${map_id:02X}]={got:02X} != {pal_id:02X}")

    directory = native.read_native_directory(rom, experimental_page_tile16=True)
    tables = sprite_pointer_tables(directory)
    for map_id, expected_entries in sorted(SKY_OW_PLACEMENTS.items()):
        expected_triples = [(y, x, sid) for y, x, sid, _ in expected_entries]
        ptrs = [
            struct.unpack_from("<H", rom, tbl_pc + map_id * 2)[0]
            for tbl_pc in tables
        ]
        if len(set(ptrs)) != 1:
            errors.append(f"OW ${map_id:02X} sprite pointers diverge: {[hex(p) for p in ptrs]}")
        pc = 0x048000 + (ptrs[0] - 0x8000)
        decoded: list[tuple[int, int, int]] = []
        p = pc
        while p + 2 < len(rom) and rom[p] != 0xFF and len(decoded) < 64:
            decoded.append((rom[p] & 0x3F, rom[p + 1] & 0x3F, rom[p + 2]))
            p += 3
        if decoded != expected_triples:
            errors.append(f"OW ${map_id:02X} sprites mismatch: got {decoded} expected {expected_triples}")

    # Verify $85 stays empty $C881
    for tbl_pc in tables:
        ptr85 = struct.unpack_from("<H", rom, tbl_pc + 0x85 * 2)[0]
        if ptr85 != EMPTY_OW_SPR_PTR:
            errors.append(f"OW table ${tbl_pc:06X} $85 ptr=${ptr85:04X} != ${EMPTY_OW_SPR_PTR:04X}")

    # Verify Room $00F7
    rh = sic.read_room_header(rom, WIND_TRIBE_TEMPLE_ROOM)
    if not rh or rh["spriteset"] != WIND_TRIBE_TEMPLE_HEADER_SPRITESET:
        errors.append(
            f"Room $00F7 header spriteset={rh.get('spriteset') if rh else None} != ${WIND_TRIBE_TEMPLE_HEADER_SPRITESET:02X}"
        )
    f7_ptr = struct.unpack_from("<H", rom, UW_ROOM_SPR_PTRS_PC + WIND_TRIBE_TEMPLE_ROOM * 2)[0]
    f7_pc = 0x048000 + (f7_ptr - 0x8000)
    if not (BANK09_UW_POOL_START <= f7_pc < BANK09_UW_POOL_END):
        errors.append(f"Room $00F7 sprite ptr PC 0x{f7_pc:06X} outside safe UW pool")
    if rom[f7_pc] != 0x00:
        errors.append(f"Room $00F7 sort byte={rom[f7_pc]:02X} != 0x00")
    decoded_uw: list[tuple[int, int, int, int, int]] = []
    p = f7_pc + 1
    while p + 2 < len(rom) and rom[p] != 0xFF and len(decoded_uw) < 64:
        b0, b1, sid = rom[p], rom[p + 1], rom[p + 2]
        layer = (b0 >> 7) & 0x01
        sub = ((b0 & 0x60) >> 2) | ((b1 & 0xE0) >> 5)
        decoded_uw.append((b0 & 0x1F, b1 & 0x1F, sid, sub, layer))
        p += 3
    expected_uw = [(y, x, sid, sub, layer) for y, x, sid, sub, layer, _ in SKY_UW_ROOM_F7_PLACEMENTS]
    if decoded_uw != expected_uw:
        errors.append(f"Room $00F7 UW sprites mismatch: got {decoded_uw} expected {expected_uw}")

    if rom[0x04D233] != 0xFF:
        errors.append(f"Bank $09 terminator 0x04D233 clobbered: 0x{rom[0x04D233]:02X}")
    if rom[0x04EC9E] != 0xFF:
        errors.append(f"Bank $09 empty-room sentinel 0x04EC9E clobbered: 0x{rom[0x04EC9E]:02X}")

    if errors:
        raise RuntimeError("Sky NPC placement check failed:\n  - " + "\n  - ".join(errors))

    return {
        "ok": True,
        "ow_npc_count": sum(len(v) for v in SKY_OW_PLACEMENTS.values()),
        "uw_npc_count": len(SKY_UW_ROOM_F7_PLACEMENTS),
        "room_f7_ptr": f"0x{f7_ptr:04X}",
        "room_f7_spriteset": f"0x{rh['spriteset']:02X}",
    }


def revert_sky_npcs(rom_bytes: bytes, receipt: dict[str, Any]) -> bytes:
    """Compare-and-swap revert using exact patches recorded in receipt JSON."""
    rom = bytearray(rom_bytes)
    cur_sha = sha256_bytes(rom)
    expected_post = receipt.get("post_sha256")
    if expected_post and cur_sha != expected_post:
        raise RuntimeError(
            f"Compare-and-swap mismatch on revert: ROM SHA {cur_sha} != receipt post_sha256 {expected_post}"
        )
    for patch in reversed(receipt["patches"]):
        pc = int(patch["pc"], 16)
        after_b = bytes.fromhex(patch["after_hex"])
        before_b = bytes.fromhex(patch["before_hex"])
        actual = bytes(rom[pc : pc + len(after_b)])
        if actual != after_b:
            raise RuntimeError(
                f"Compare-and-swap mismatch at {patch['pc']} ({patch['label']}): "
                f"got {actual.hex()} expected {after_b.hex()}"
            )
        rom[pc : pc + len(before_b)] = before_b
    reverted = bytes(rom)
    rev_sha = sha256_bytes(reverted)
    expected_pre = receipt.get("pre_sha256")
    if expected_pre and rev_sha != expected_pre:
        raise RuntimeError(
            f"Reverted SHA {rev_sha} != receipt pre_sha256 {expected_pre}"
        )
    return reverted


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage/check/revert Sky Islands NPC placements.")
    parser.add_argument("--in-rom", type=Path, default=None, help="Input ROM path")
    parser.add_argument("--out-rom", type=Path, default=None, help="Output ROM path (private copy only)")
    parser.add_argument("--rom", type=Path, default=None, help="Single ROM path (in-place apply/revert or check)")
    parser.add_argument("--mode", choices=("apply", "revert", "check"), default="apply")
    parser.add_argument("--receipt", type=Path, default=None, help="Receipt JSON path (written on apply, read on revert)")
    args = parser.parse_args(argv)

    in_rom = args.in_rom or args.rom
    out_rom = args.out_rom or args.rom
    if in_rom is None:
        parser.error("Provide --in-rom/--out-rom or --rom")
    if not in_rom.exists():
        print(f"[ERROR] Input ROM not found: {in_rom}", file=sys.stderr)
        return 2

    if args.mode == "check":
        res = verify_staged_rom(in_rom.read_bytes())
        print(
            f"[OK] Sky NPC placements verified on {in_rom}: "
            f"{res['ow_npc_count']} OW NPCs + {res['uw_npc_count']} UW Room $00F7 NPCs "
            f"(Room $00F7 SS={res['room_f7_spriteset']}, ptr={res['room_f7_ptr']})"
        )
        return 0

    if out_rom is None:
        parser.error("Provide --out-rom or --rom for apply/revert")
    ensure_safe_target(out_rom)

    if args.mode == "apply":
        staged_bytes, receipt = stage_sky_npcs(in_rom.read_bytes())
        out_rom.parent.mkdir(parents=True, exist_ok=True)
        out_rom.write_bytes(staged_bytes)
        if args.receipt is not None:
            args.receipt.parent.mkdir(parents=True, exist_ok=True)
            args.receipt.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        print(
            f"[OK] Staged {receipt['ow_npc_count']} OW + {receipt['uw_npc_count']} UW Sky NPCs -> {out_rom}\n"
            f"     OW pool: {receipt['ow_alloc_pc']} ({receipt['ow_alloc_len']} B) | "
            f"Room $00F7: {receipt['uw_room_f7_alloc_pc']} ({receipt['uw_room_f7_alloc_len']} B, ptr {receipt['uw_room_f7_ptr']})\n"
            f"     SHA256 : {receipt['pre_sha256'][:12]} -> {receipt['post_sha256'][:12]}"
        )
        return 0

    if args.mode == "revert":
        if args.receipt is None or not args.receipt.exists():
            print("[ERROR] --receipt JSON is required for --mode revert", file=sys.stderr)
            return 2
        receipt = json.loads(args.receipt.read_text(encoding="utf-8"))
        reverted_bytes = revert_sky_npcs(in_rom.read_bytes(), receipt)
        out_rom.parent.mkdir(parents=True, exist_ok=True)
        out_rom.write_bytes(reverted_bytes)
        print(
            f"[OK] Reverted Sky NPC placements -> {out_rom} "
            f"(exact SHA256={sha256_bytes(reverted_bytes)[:12]})"
        )
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
