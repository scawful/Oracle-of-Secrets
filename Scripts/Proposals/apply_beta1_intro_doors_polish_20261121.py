#!/usr/bin/env python3
"""Apply Beta 1 Docks Boat Intro (`Room $00AB`), Overworld Door/Pier/Castle Tile16,
and Zero-Risk Beta 1 Data / `#119/#120` Fixes onto an isolated base ROM copy.

Stacks cleanly with 0 byte or logical conflicts atop BOTH:
  - `apply_beta1_base_rom_batch.py` (`handoffs/beta_patch_2026-11-20/`)
  - `Scripts/Proposals/apply_graveyard_k1_kalyxo_20261121.py`

Never modifies live `.yazeproj/`, `Roms/`, `DevBuilds/`, or main checkout paths.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_LIVE_YAZEPROJ = Path(
    "/Users/scawful/Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj"
)
MAIN_CHECKOUT = Path("/Users/scawful/src/hobby/oracle-of-secrets")

sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
import check_tile16_pins as ctp  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402

# ---------------------------------------------------------------------------
# Constants & Exact ROM Offsets
# ---------------------------------------------------------------------------

ROOM_AB_STREAM_PC = 0x14FF49
ROOM_AB_STREAM_END_PC = 0x150000
ROOM_AB_STREAM_CAP = ROOM_AB_STREAM_END_PC - ROOM_AB_STREAM_PC  # 183 bytes

# Observed pre-patch LIVE_ROM Room $00AB stream (80 bytes + 103 zero pad bytes)
ROOM_AB_LIVE_PREFIX = bytes.fromhex(
    "e1 00 1b a3 e2 58 a3 e2 1b d8 e2 58 d8 e2 fc 8d 7e fd 2d 7e fc 8c 3e fd 2c 3e "
    "18 9b 3d fc c9 3f 25 93 01 3f 94 f9 38 a0 c7 9b a3 e2 d8 a3 e2 9b d8 e2 d8 d8 "
    "e2 98 9b 3d a5 93 01 b8 9c c7 fe 8d 7e ff 2d 7e ff ff ff ff f0 ff 61 0e 82 00 ff ff"
)

# Reclaimed chest slot 135 (duplicate Room $0124 0x17 row at 0x00EB00..0x00EB05)
CHEST_SLOT_134_135_PC = 0x00EB00
CHEST_SLOT_BEFORE = bytes.fromhex("24 01 17 24 01 17")
CHEST_SLOT_AFTER = bytes.fromhex("24 01 17 ab 00 41")  # Room $00AB, Item 0x41 (50 Rupees)

# Room $00AB NE Cargo Corridor compatible enemies (Spriteset 0x19: 92/93/9A/C5)
# Sprite coords are half-tile8 (x=24 -> tile8 48, y=6 -> tile8 12), clear of benches/pots.
ROOM_AB_SPRITES: tuple[tuple[int, int, int, str], ...] = (
    (0x6D, 24, 6, "Rat"),
    (0x6D, 24, 11, "Rat"),
    (0x6F, 20, 11, "Keese"),
)

# Room $00AB entrance expectation invariants (Ent $08 SE Deck Hatch, Ent $83 SW Cabin)
EXPECTED_ROOM_AB_ENTRANCES = {
    0x08: {"room": 0x00AB, "b9b": 0x00, "b9c": 0x12, "cam_x": 0x1700, "cam_y": 0x1510, "y": 0x1540, "x": 0x1780},
    0x83: {"room": 0x00AB, "b9b": 0x00, "b9c": 0x02, "cam_x": 0x1600, "cam_y": 0x1510, "y": 0x15D8, "x": 0x1678},
}

# Overworld Tile16 fixes (parent-area 0..63 coordinates for `z3ed overworld-set-tile`)
OW30_PIER_FIXES: list[tuple[int, int, int, int]] = [
    # (parent_x, parent_y, expected_before_tile, target_tile)
    (32, 11, 0x0FC9, 0x0FC4),
    (33, 11, 0x0034, 0x0FC4),
    (34, 11, 0x0034, 0x0FC4),
    (35, 11, 0x0034, 0x0FC4),
    (36, 11, 0x0034, 0x0FC4),
    (37, 11, 0x0FC8, 0x0FC4),
    (32, 12, 0x0FC7, 0x0FC0),
    (33, 12, 0x0034, 0x0FC1),
    (34, 12, 0x0034, 0x0FC0),
    (35, 12, 0x0034, 0x0FC1),
    (36, 12, 0x0034, 0x0FC0),
    (37, 12, 0x0FC6, 0x0FC1),
    (33, 13, 0x0FC4, 0x0FC1),
    (34, 13, 0x0FC4, 0x0FC0),
    (35, 13, 0x0FC4, 0x0FC1),
    (36, 13, 0x0FC4, 0x0FC0),
]

OW0B_EAST_COURTYARD_DOOR: list[tuple[int, int, int, int]] = [
    (42, 6, 0x045C, 0x04E3),
    (43, 6, 0x0461, 0x04E4),
    (42, 7, 0x0454, 0x04E7),
    (43, 7, 0x0454, 0x04E8),
    (42, 8, 0x010B, 0x04AD),
    (43, 8, 0x010B, 0x04AD),
]

# Single-byte / small metadata fixes
ROOM_0109_DARK_PC = 0x1110FE  # Room $0109 header byte 0 (bg2/is_dark=1 -> 0)
MAP_2F_P0_PAL_PC = 0x007B41 + 0x2F
MAP_2F_P1_PAL_PC = 0x007B41 + 0x40 + 0x2F
MAP_2F_P2_PAL_PC = 0x007B41 + 0x80 + 0x2F
LEGACY_SW_SPR_GFX_PC = 0x0166E1
LEGACY_SW_SPR_PAL_PC = 0x016701

# Bank $23 GFX pointer tables (3 bytes split across $FD00/$FE00/$FF00)
BANK23_B_PC = 0x11FD00
BANK23_H_PC = 0x11FE00
BANK23_L_PC = 0x11FF00
DRAGON_SHIP_G8 = bytes.fromhex("fa3b3cfb47483e5b")
EXPECTED_DRAGON_SHIP_PTRS = {0xFA: 0xA3F2A2, 0xFB: 0xA3F6E8}

# Pits ($1BB800..$1BB85F -> PC 0x0DB800..0x0DB85F)
PIT_POS_PC = 0x0DB800
PIT_AREA_PC = 0x0DB826
PIT_EID_PC = 0x0DB84C
PIT_0_3_BEFORE = bytes.fromhex("a2 08 22 08 24 08 a4 08")
PIT_0_3_AFTER = bytes.fromhex("a2 0c a4 0c 22 0d 24 0d")  # (17..18, 25..26) -> 0x0CA2,0x0CA4,0x0D22,0x0D24
PIT_4_POS_PC = PIT_POS_PC + 4 * 2
PIT_4_AREA_PC = PIT_AREA_PC + 4 * 2

# Blocked / ghost overworld entrance triggers ($1BB96F / $1BBA71 / $1BBB73)
OW_ENT_SCREEN_PC = 0x0DB96F
OW_ENT_POS_PC = 0x0DBA71
OW_ENT_ID_PC = 0x0DBB73
GHOST_ENTRANCES = (
    # (index, expected_screen, expected_eid, expected_old_pos)
    (3, 0x000A, 0x71, 0x0014),    # OW $0A (10,0) Rm $0126 cliff border, 0 exits
    (125, 0x0050, 0x72, 0x031E),  # DW $50 (15,6) Rm $0107 overwritten grass, 0 exits
)


# ---------------------------------------------------------------------------
# Encoding & Guard Helpers
# ---------------------------------------------------------------------------

def enc_t1(oid: int, x: int, y: int, size: int = 0) -> bytes:
    """Encode ALTTP Type-1 dungeon object (0x000..0x0F7)."""
    assert 0 <= oid <= 0xFF and 0 <= x < 64 and 0 <= y < 64 and 0 <= size < 16
    return bytes([
        ((x & 0x3F) << 2) | ((size >> 2) & 0x03),
        ((y & 0x3F) << 2) | (size & 0x03),
        oid & 0xFF,
    ])


def enc_t2(oid: int, x: int, y: int) -> bytes:
    """Encode ALTTP Type-2 dungeon object (0x100..0x17F)."""
    assert 0x100 <= oid <= 0x17F and 0 <= x < 64 and 0 <= y < 64
    return bytes([
        0xFC | ((x >> 4) & 0x03),
        ((x & 0x0F) << 4) | ((y >> 2) & 0x0F),
        ((y & 0x03) << 6) | (oid - 0x100),
    ])


def enc_t3(oid: int, x: int, y: int) -> bytes:
    """Encode ALTTP Type-3 dungeon object (0xF80..0xFFF)."""
    assert 0xF80 <= oid <= 0xFFF and 0 <= x < 64 and 0 <= y < 64
    return bytes([
        ((x & 0x3F) << 2) | (oid & 0x03),
        ((y & 0x3F) << 2) | ((oid >> 2) & 0x03),
        0xF0 | ((oid >> 4) & 0x0F),
    ])


def build_room_ab_stream() -> bytes:
    """Build the 4-quadrant Docks Boat Intro Ship Corridor object+door stream."""
    objs = [
        # --- NW Quadrant: Captain's Passage (0..31, 0..31) ---
        enc_t1(0x00E2, 6, 8, 15),
        enc_t1(0x00E2, 22, 8, 3),
        enc_t1(0x00E2, 6, 22, 12),
        enc_t1(0x00E2, 22, 22, 0),
        enc_t1(0x003D, 6, 6, 3),
        enc_t2(0x013F, 12, 4),      # Relocated Captain's altar from SW (12,36)
        enc_t1(0x0001, 9, 4, 7),
        enc_t3(0x0F93, 15, 5),
        enc_t1(0x00C7, 14, 8, 0),   # Altar floor rug
        enc_t2(0x013E, 8, 19),      # Cabin bench W
        enc_t2(0x013E, 18, 19),     # Cabin bench E
        enc_t3(0x0FAF, 8, 11),      # Supply pot NW
        enc_t3(0x0FAF, 23, 11),     # Supply pot NE

        # --- NE Quadrant: Cargo Corridor (32..63, 0..31) ---
        enc_t1(0x00E2, 38, 8, 15),
        enc_t1(0x00E2, 54, 8, 3),
        enc_t1(0x00E2, 38, 22, 12),
        enc_t1(0x00E2, 54, 22, 0),
        enc_t1(0x003D, 38, 6, 0),   # Outer corner torch W
        enc_t1(0x003D, 56, 6, 0),   # Outer corner torch E
        enc_t3(0x0F99, 52, 10),     # Starter chest (50 Rupees via slot 135)
        enc_t2(0x013E, 40, 14),     # Cargo obstacle W
        enc_t2(0x013E, 50, 19),     # Cargo obstacle E
        enc_t3(0x0FAF, 39, 9),      # Cargo pot pair NW (non-overlapping)
        enc_t3(0x0FAF, 39, 11),
        enc_t3(0x0FAF, 55, 22),     # Cargo pot pair SE (non-overlapping)
        enc_t3(0x0FAF, 55, 24),

        # --- SW Quadrant: Cabin & Deck Exit (0..31, 32..63, Ent $83) ---
        enc_t1(0x00E2, 6, 40, 15),
        enc_t1(0x00E2, 22, 40, 3),
        enc_t1(0x00E2, 6, 54, 12),
        enc_t1(0x00E2, 22, 54, 0),
        enc_t1(0x003D, 6, 38, 0),   # Outer corner torches (clear North door 60 00)
        enc_t1(0x003D, 24, 38, 0),
        enc_t1(0x00C7, 14, 40, 0),  # Threshold rug below SW<->NW door
        enc_t2(0x013E, 8, 48),
        enc_t2(0x013E, 18, 48),
        enc_t2(0x013E, 8, 53),
        enc_t2(0x013E, 18, 53),
        enc_t3(0x0FAF, 7, 42),
        enc_t3(0x0FAF, 24, 42),

        # --- SE Quadrant: Deck Hatch Hold (32..63, 32..63, Ent $08) ---
        enc_t1(0x00E2, 38, 40, 15),
        enc_t1(0x00E2, 54, 40, 3),
        enc_t1(0x00E2, 38, 54, 12),
        enc_t1(0x00E2, 54, 54, 0),
        enc_t1(0x003D, 38, 38, 0),  # Outer corner torches (clear North door 80 00)
        enc_t1(0x003D, 56, 38, 0),
        enc_t1(0x00C7, 46, 39, 0),
        enc_t2(0x013E, 40, 53),
        enc_t2(0x013E, 50, 53),
        enc_t3(0x0FAF, 39, 43),
        enc_t3(0x0FAF, 55, 43),
        enc_t3(0x0FAF, 39, 49),     # 2 rows clear of pews
        enc_t3(0x0FAF, 55, 49),
    ]
    doors = bytes.fromhex("61 0e 82 00 80 00 62 00 60 00 ff ff")
    raw = bytearray(b"\xe1\x00")
    for obj in objs:
        raw.extend(obj)
    raw.extend(b"\xff\xff\xff\xff\xf0\xff")
    raw.extend(doors)
    if len(raw) > ROOM_AB_STREAM_CAP:
        raise ValueError(f"Room $00AB stream exceeds {ROOM_AB_STREAM_CAP} B: {len(raw)}")
    return bytes(raw) + bytes(ROOM_AB_STREAM_CAP - len(raw))


ROOM_AB_TARGET_STREAM = build_room_ab_stream()


def ensure_safe_target(path: Path) -> Path:
    """Refuse to touch protected `.yazeproj`, `Roms/`, `DevBuilds/`, or main checkout."""
    resolved = path.resolve()
    parts_lower = [p.lower() for p in resolved.parts]
    if any(p.endswith(".yazeproj") for p in parts_lower):
        raise PermissionError(f"Refusing protected .yazeproj target: {resolved}")
    if "devbuilds" in parts_lower or "roms" in parts_lower:
        raise PermissionError(f"Refusing protected ROM/DevBuilds target: {resolved}")
    try:
        resolved.relative_to(MAIN_CHECKOUT.resolve())
        raise PermissionError(f"Refusing target inside main checkout: {resolved}")
    except ValueError:
        pass
    return resolved


def run_z3ed(z3ed: str, args: list[str]) -> str:
    """Execute a `z3ed` subcommand and return stdout, raising on failure."""
    res = subprocess.run([z3ed, *args], text=True, capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(f"z3ed {' '.join(args)} failed ({res.returncode}):\n{res.stderr}\n{res.stdout}")
    return res.stdout


def extract_json_object(raw: str) -> dict[str, Any]:
    """Extract the first JSON object from z3ed stdout/log text."""
    idx = raw.find("{")
    if idx < 0:
        raise ValueError(f"No JSON found in output: {raw[:240]}")
    return json.loads(raw[idx:])


def verify_room_ab_entrances(rom: bytes) -> None:
    """Verify Ent $08 and Ent $83 quadrant/camera/position invariants."""
    for eid, exp in EXPECTED_ROOM_AB_ENTRANCES.items():
        rm = struct.unpack_from("<H", rom, 0x078000 + eid * 2)[0]
        cam_x = struct.unpack_from("<H", rom, 0x078A00 + eid * 2)[0]
        cam_y = struct.unpack_from("<H", rom, 0x078C00 + eid * 2)[0]
        py = struct.unpack_from("<H", rom, 0x078E00 + eid * 2)[0]
        px = struct.unpack_from("<H", rom, 0x079000 + eid * 2)[0]
        b9b = rom[0x079B00 + eid]
        b9c = rom[0x079C00 + eid]
        got = {"room": rm, "b9b": b9b, "b9c": b9c, "cam_x": cam_x, "cam_y": cam_y, "y": py, "x": px}
        if got != exp:
            raise ValueError(f"Ent 0x{eid:02X} invariant mismatch: got {got}, expected {exp}")


def reseal_native_directory(buf: bytearray, unpatched_source: bytes) -> bytes:
    """Recompute OOSOW192 native directory entry/header CRCs from modified tables."""
    installed = lnl.read_native_directory(unpatched_source, experimental_page_tile16=True)
    if installed is None:
        raise ValueError("Expected OOSOW192 native overworld directory")
    cap, bank, entries = installed
    rev = struct.unpack_from("<H", buf, lnl.DIRECTORY_PC + 8)[0]
    entry_list = [(eid, addr, rows) for eid, (addr, rows) in entries.items()]
    new_dir = lnl._encode_native_directory(
        bytes(buf), entry_list, tail_actor_bank=bank, capacity=cap, revision=rev
    )
    buf[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = new_dir
    # Round-trip authenticate
    lnl.read_native_directory(bytes(buf), experimental_page_tile16=True)
    return bytes(new_dir)


def plan_and_apply(rom_path: Path, *, apply: bool, z3ed: str) -> dict[str, Any]:
    """Validate preimages, report idempotent plan, and optionally apply in place."""
    ensure_safe_target(rom_path)
    orig_bytes = rom_path.read_bytes()
    orig_sha = hashlib.sha256(orig_bytes).hexdigest()
    buf = bytearray(orig_bytes)

    actions: list[str] = []
    skipped: list[str] = []

    # 1. Room $00AB entrance invariants & object/door stream
    verify_room_ab_entrances(orig_bytes)
    cur_stream = bytes(buf[ROOM_AB_STREAM_PC:ROOM_AB_STREAM_END_PC])
    expected_before_stream = ROOM_AB_LIVE_PREFIX + bytes(ROOM_AB_STREAM_CAP - len(ROOM_AB_LIVE_PREFIX))
    if cur_stream == ROOM_AB_TARGET_STREAM:
        skipped.append("room_00ab_stream")
    elif cur_stream == expected_before_stream:
        buf[ROOM_AB_STREAM_PC:ROOM_AB_STREAM_END_PC] = ROOM_AB_TARGET_STREAM
        actions.append("room_00ab_stream")
    else:
        raise ValueError("Room $00AB stream at 0x14FF49 matches neither LIVE_ROM nor target stream")

    # 2. Chest slot 135 (duplicate Rm $0124 0x17 -> Rm $00AB 0x41 50 Rupees)
    cur_chest = bytes(buf[CHEST_SLOT_134_135_PC : CHEST_SLOT_134_135_PC + 6])
    if cur_chest == CHEST_SLOT_AFTER:
        skipped.append("room_00ab_chest_slot_135")
    elif cur_chest == CHEST_SLOT_BEFORE:
        buf[CHEST_SLOT_134_135_PC : CHEST_SLOT_134_135_PC + 6] = CHEST_SLOT_AFTER
        actions.append("room_00ab_chest_slot_135")
    else:
        raise ValueError(f"Chest slots 134..135 preimage mismatch: {cur_chest.hex()}")

    # 3. Room $00AB NE Cargo Corridor sprites (checked via z3ed dungeon-describe-room)
    desc = extract_json_object(run_z3ed(z3ed, ["dungeon-describe-room", f"--rom={rom_path}", "--room=0x00AB"]))
    cur_sprites = [
        (int(s["sprite_id"], 16), s["x"], s["y"])
        for s in desc.get("sprites", [])
    ]
    target_sprites = [(sid, x, y) for sid, x, y, _ in ROOM_AB_SPRITES]
    need_room_ab_sprites = False
    if cur_sprites == target_sprites:
        skipped.append("room_00ab_sprites")
    elif cur_sprites == []:
        need_room_ab_sprites = True
        actions.append("room_00ab_sprites")
    else:
        raise ValueError(f"Unexpected Room $00AB sprites: {cur_sprites}")

    # 4. Overworld Tile16 fixes (OW $30 Docks pier + OW $0B Castle East courtyard doorway)
    m32 = ctp.decode_map32_table(orig_bytes)
    _pc, nt = ctp._native_table_addresses(orig_bytes)
    pending_ow_tiles: list[tuple[int, int, int, int]] = []  # (parent_map, px, py, tile)
    for parent_map, sub_map, fixes, label in (
        (0x30, 0x31, OW30_PIER_FIXES, "ow30_pier"),
        (0x0B, 0x0C, OW0B_EAST_COURTYARD_DOOR, "ow0b_east_doorway"),
    ):
        grid = ctp.decode_map16_grid(orig_bytes, sub_map, m32, nt)
        map_changes = 0
        for px, py, before_tid, target_tid in fixes:
            lx, ly = px % 32, py % 32
            cur_tid = grid[ly][lx]
            if cur_tid == target_tid:
                continue
            if cur_tid != before_tid:
                raise ValueError(
                    f"{label} ({px},{py}) preimage mismatch: got 0x{cur_tid:03X}, expected 0x{before_tid:03X}"
                )
            pending_ow_tiles.append((parent_map, px, py, target_tid))
            map_changes += 1
        if map_changes:
            actions.append(f"{label}({map_changes})")
        else:
            skipped.append(label)

    # 5. Rm $0109 Potion Shop dark flag (`0x1110FE: 0x01 -> 0x00`)
    rm109_dark = buf[ROOM_0109_DARK_PC]
    if rm109_dark == 0x00:
        skipped.append("rm_0109_clear_dark")
    elif rm109_dark == 0x01:
        buf[ROOM_0109_DARK_PC] = 0x00
        actions.append("rm_0109_clear_dark")
    else:
        raise ValueError(f"Room $0109 header[0] mismatch: 0x{rm109_dark:02X}")

    # 6. Map $2F p0 spr_pal (`0x007B41 + 0x2F: 0x01 -> 0x13`)
    if buf[MAP_2F_P1_PAL_PC] != 0x13 or buf[MAP_2F_P2_PAL_PC] != 0x13:
        raise ValueError("Map $2F p1/p2 spr_pal must already be 0x13")
    if buf[MAP_2F_P0_PAL_PC] == 0x13:
        skipped.append("map_2f_p0_spr_pal")
    elif buf[MAP_2F_P0_PAL_PC] == 0x01:
        buf[MAP_2F_P0_PAL_PC] = 0x13
        actions.append("map_2f_p0_spr_pal")
    else:
        raise ValueError(f"Map $2F p0 spr_pal mismatch: 0x{buf[MAP_2F_P0_PAL_PC]:02X}")

    # 7. SW $90 & Child $98 spr_gfx -> $8E (native p0/p1/p2 + legacy 0x98)
    native_dirty = False
    sw90_98_changed = False
    for tbl_key, allowed_before in (
        ("special_sprite_gfx", {0x2F, 0x8E}),
        ("special_sprite_gfx_phase1", {0x1F, 0x8E}),
        ("special_sprite_gfx_phase2", {0x2F, 0x8E}),
    ):
        for m in (0x90, 0x98):
            addr = nt[tbl_key] + m
            cur = buf[addr]
            if cur not in allowed_before:
                raise ValueError(f"{tbl_key}[0x{m:02X}] preimage mismatch: 0x{cur:02X}")
            if cur != 0x8E:
                buf[addr] = 0x8E
                sw90_98_changed = True
                native_dirty = True
    if buf[LEGACY_SW_SPR_GFX_PC + 0x10] != 0x8E:
        raise ValueError(f"Legacy SW $90 spr_gfx expected 0x8E, got 0x{buf[LEGACY_SW_SPR_GFX_PC + 0x10]:02X}")
    leg98 = buf[LEGACY_SW_SPR_GFX_PC + 0x18]
    if leg98 not in (0x1F, 0x8E):
        raise ValueError(f"Legacy SW $98 spr_gfx preimage mismatch: 0x{leg98:02X}")
    if leg98 != 0x8E:
        buf[LEGACY_SW_SPR_GFX_PC + 0x18] = 0x8E
        sw90_98_changed = True
    (actions if sw90_98_changed else skipped).append("sw_90_98_spr_gfx_8e")

    # 8. Child $89 (par=$81) spr_pal -> $08 (native p0/p1/p2 + legacy)
    child89_changed = False
    for tbl_key in (
        "special_sprite_palettes",
        "special_sprite_palettes_phase1",
        "special_sprite_palettes_phase2",
    ):
        if buf[nt[tbl_key] + 0x81] != 0x08:
            raise ValueError(f"Parent SW $81 {tbl_key} expected 0x08")
        cur = buf[nt[tbl_key] + 0x89]
        if cur not in (0x00, 0x08):
            raise ValueError(f"Child SW $89 {tbl_key} preimage mismatch: 0x{cur:02X}")
        if cur != 0x08:
            buf[nt[tbl_key] + 0x89] = 0x08
            child89_changed = True
            native_dirty = True
    if buf[LEGACY_SW_SPR_PAL_PC + 0x01] != 0x08:
        raise ValueError("Legacy SW $81 spr_pal expected 0x08")
    leg89 = buf[LEGACY_SW_SPR_PAL_PC + 0x09]
    if leg89 not in (0x00, 0x08):
        raise ValueError(f"Legacy SW $89 spr_pal preimage mismatch: 0x{leg89:02X}")
    if leg89 != 0x08:
        buf[LEGACY_SW_SPR_PAL_PC + 0x09] = 0x08
        child89_changed = True
    (actions if child89_changed else skipped).append("sw_child_89_spr_pal_08")

    # 9. Verify SW $B5 & Child $BD Dragon Ship base pointers & g8 remain intact
    #    ($FD/$FE belong to Dungeons/Data/kits/kits.asm; Core/gfx_sheet_table.asm preserves
    #    $FA/$FB BG reads on SW $B5/$BD at runtime when sprite overrides occupy rows $FA/$FB.)
    for sid, exp_ptr in EXPECTED_DRAGON_SHIP_PTRS.items():
        got_ptr = (buf[BANK23_B_PC + sid] << 16) | (buf[BANK23_H_PC + sid] << 8) | buf[BANK23_L_PC + sid]
        if got_ptr != exp_ptr:
            raise ValueError(
                f"Base Bank23 Dragon Ship sheet 0x{sid:02X} mismatch: got 0x{got_ptr:06X}, expected 0x{exp_ptr:06X}"
            )
    for m in (0xB5, 0xBD):
        off = nt["gfx"] + m * 8
        cur_g8 = bytes(buf[off : off + 8])
        if cur_g8 != DRAGON_SHIP_G8:
            raise ValueError(f"Map 0x{m:02X} g8 preimage mismatch: {cur_g8.hex()}")
    skipped.append("sw_b5_bd_dragon_ship_preserved")

    # 10. Pit[0..3] (OW $4D) & Pit[4] (OW $11 ghost pit disable)
    pit_changed = False
    if buf[PIT_AREA_PC : PIT_AREA_PC + 8] != bytes.fromhex("4d 00 4d 00 4d 00 4d 00"):
        raise ValueError("Pit[0..3] areas are not 0x004D")
    cur_p03 = bytes(buf[PIT_POS_PC : PIT_POS_PC + 8])
    if cur_p03 == PIT_0_3_BEFORE:
        buf[PIT_POS_PC : PIT_POS_PC + 8] = PIT_0_3_AFTER
        pit_changed = True
    elif cur_p03 != PIT_0_3_AFTER:
        raise ValueError(f"Pit[0..3] preimage mismatch: {cur_p03.hex()}")

    cur_p4_pos = struct.unpack_from("<H", buf, PIT_4_POS_PC)[0]
    cur_p4_area = struct.unpack_from("<H", buf, PIT_4_AREA_PC)[0]
    if (cur_p4_pos, cur_p4_area) == (0x0004, 0x0011):
        struct.pack_into("<H", buf, PIT_4_POS_PC, 0xFFFF)
        struct.pack_into("<H", buf, PIT_4_AREA_PC, 0xFFFF)
        pit_changed = True
    elif (cur_p4_pos, cur_p4_area) != (0xFFFF, 0xFFFF):
        raise ValueError(f"Pit[4] preimage mismatch: pos=0x{cur_p4_pos:04X}, area=0x{cur_p4_area:04X}")
    (actions if pit_changed else skipped).append("pit_0_4_sync")

    # 11. Disable ghost/blocked overworld entrances Ent[3] ($0A) & Ent[125] ($50)
    ghost_changed = False
    for idx, exp_scr, exp_eid, exp_old_pos in GHOST_ENTRANCES:
        scr = struct.unpack_from("<H", buf, OW_ENT_SCREEN_PC + idx * 2)[0]
        eid = buf[OW_ENT_ID_PC + idx]
        pos = struct.unpack_from("<H", buf, OW_ENT_POS_PC + idx * 2)[0]
        if scr != exp_scr or eid != exp_eid:
            raise ValueError(f"Ent[{idx}] identity mismatch: scr=0x{scr:04X}, eid=0x{eid:02X}")
        if pos == exp_old_pos:
            struct.pack_into("<H", buf, OW_ENT_POS_PC + idx * 2, 0xFFFF)
            ghost_changed = True
        elif pos != 0xFFFF:
            raise ValueError(f"Ent[{idx}] pos preimage mismatch: 0x{pos:04X}")
    (actions if ghost_changed else skipped).append("ghost_entrances_disable")

    if not apply:
        return {
            "mode": "dry-run",
            "rom": str(rom_path),
            "sha256_before": orig_sha,
            "sha256_after": orig_sha,
            "actions": actions,
            "skipped_already_applied": skipped,
            "pending_ow_tiles": len(pending_ow_tiles),
            "need_room_ab_sprites": need_room_ab_sprites,
        }

    # Commit direct byte patches first (with CRC re-seal if native table touched)
    if native_dirty:
        reseal_native_directory(buf, orig_bytes)
    if bytes(buf) != orig_bytes:
        rom_path.write_bytes(buf)

    # Apply Overworld Map16 tile edits via z3ed (which handles Map32 packing & OOSOW192 CRCs cleanly)
    for parent_map, px, py, target_tid in pending_ow_tiles:
        run_z3ed(
            z3ed,
            [
                "overworld-set-tile",
                f"--rom={rom_path}",
                f"--map=0x{parent_map:02X}",
                f"--x={px}",
                f"--y={py}",
                f"--tile=0x{target_tid:04X}",
                "--write",
                "--allow-lyra-layout-writes",
            ],
        )

    # Place Room $00AB NE sprites via z3ed (allocates clean Bank $09 space after any prior edits)
    if need_room_ab_sprites:
        for sid, sx, sy, _name in ROOM_AB_SPRITES:
            run_z3ed(
                z3ed,
                [
                    "dungeon-place-sprite",
                    f"--rom={rom_path}",
                    "--room=0x00AB",
                    f"--id=0x{sid:02X}",
                    f"--x={sx}",
                    f"--y={sy}",
                    "--write",
                    "--allow-lyra-layout-writes",
                ],
            )

    final_bytes = rom_path.read_bytes()
    if lnl.read_native_directory(final_bytes, experimental_page_tile16=True) is None:
        raise RuntimeError("OOSOW192 directory invalid after apply")

    return {
        "mode": "apply",
        "rom": str(rom_path),
        "sha256_before": orig_sha,
        "sha256_after": hashlib.sha256(final_bytes).hexdigest(),
        "actions": actions,
        "skipped_already_applied": skipped,
        "ow_tile_writes": len(pending_ow_tiles),
        "room_ab_sprites_placed": len(ROOM_AB_SPRITES) if need_room_ab_sprites else 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, help="Target staged/disposable ROM image")
    parser.add_argument(
        "--stage-dir",
        type=Path,
        help="Copy source project ROM into disposable staging dir before patching",
    )
    parser.add_argument(
        "--source-rom",
        type=Path,
        default=DEFAULT_LIVE_YAZEPROJ / "rom",
        help="Source ROM used with --stage-dir (default: live .yazeproj/rom, read-only)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Validate & plan with zero writes")
    parser.add_argument("--out-json", type=Path, help="Write structured JSON report")
    parser.add_argument("--z3ed", default=shutil.which("z3ed") or "z3ed")
    args = parser.parse_args(argv)

    if args.stage_dir is not None:
        stage_dir = args.stage_dir.resolve()
        ensure_safe_target(stage_dir / "rom")
        stage_dir.mkdir(parents=True, exist_ok=True)
        target_rom = stage_dir / "rom"
        src_rom = args.rom if args.rom is not None else args.source_rom
        shutil.copy2(src_rom, target_rom)
    elif args.rom is not None:
        target_rom = args.rom
    else:
        parser.error("Specify --rom PATH or --stage-dir DIR")

    report = plan_and_apply(target_rom, apply=not args.dry_run, z3ed=args.z3ed)
    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
