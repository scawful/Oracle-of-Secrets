#!/usr/bin/env python3
"""Reversible Wind Tribe Temple Interior (`Room $00F7`) Staging Script.

Stages the dedicated Wind Tribe Temple 1F Main Sanctuary (`Room $00F7`) onto a
PRIVATE copy of an Oracle of Secrets base ROM (never live `.yazeproj/` or `Roms/`):

  1. Relocates `Room $00F7` off the shared `$8A8000` empty stream (`$1F/$20/$31`
     untouched) via `z3ed dungeon-apply-object-plan` using `room_0F7.plan.json`
     (`layout=3` NW+SW vertical grand sanctuary, `floor1=1`, `floor2=0`, SW South
     Fancy Exit Door `(14,58)` `61 0A`).
  2. Sets `Room $00F7` 14-byte header (`bg2=1`, `palette=8`, `blockset=0x0A`,
     `spriteset=0x3B` -> UW `$7B`, `effect=0`, `tag1=0`, `tag2=0`, `holewarp=0`).
  3. Clears the leftover vanilla Ganon (`0xD6`) sprite by redirecting `$00F7`'s
     Bank `$09` sprite pointer to the shared empty sprite list `$09:D502`
     (only when still pointing at Ganon `0xD6`, preserving `@sky-sprites` writes).
  4. Wires Bank `$0F` expanded `Ent $71` -> `Room $00F7` SW South foyer arrival
     (`pos=(0x0E78, 0x1FD8)`, `scroll=(0x0E00, 0x1F10)`, `NW <-> SW` scroll, West
     column locked, `blockset=0x01`, `dungeon_id=0xFF`, `music=0x1B`).
  5. Idempotently ensures `Exit #71` (`0x47`) returns `$00F7 -> OW $84/$85 (18,12)`
     byte-identical to `stage_sky_islands_overworld.py`.
  6. Supports compare-and-swap `--mode revert --rollback <file>` restoring exact
     pre-apply ROM SHA-256.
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
DEFAULT_PLAN = ROOT / "Data" / "dungeons" / "wind_tribe_temple" / "room_0F7.plan.json"

ROOM_F7 = 0x00F7
ENTRANCE_71 = 0x71
EXIT_71 = 71

# ROM PC addresses (unheadered LoROM)
OBJ_PTR_TABLE_PC = 0x0F8000
DOOR_PTR_TABLE_PC = 0x0F83C0
HDR_PTR_TABLE_PC = 0x110000  # Bank $22
SPRITE_PTR_OP_PC = 0x04C298  # $09:C298 -> 16-bit table addr in Bank $09

# Bank $0F expanded 256-entry EntranceData tables
ENT_ROOM_PC = 0x078000
ENT_CAM_BOUNDS_PC = 0x078200
ENT_SCROLL_X_PC = 0x078A00
ENT_SCROLL_Y_PC = 0x078C00
ENT_POS_Y_PC = 0x078E00
ENT_POS_X_PC = 0x079000
ENT_TRIG_Y_PC = 0x079200
ENT_TRIG_X_PC = 0x079400
ENT_BLOCKSET_PC = 0x079600
ENT_FLOOR_PC = 0x079700
ENT_DUNGEON_PC = 0x079800
ENT_DOOR_PC = 0x079900
ENT_LADDER_BG_PC = 0x079A00
ENT_SCROLLING_PC = 0x079B00
ENT_SCROLL_QUAD_PC = 0x079C00
ENT_EXIT_ID_PC = 0x079D00
ENT_MUSIC_PC = 0x079F00

# Overworld Exit #71 tables (Bank $02, 79 entries)
EXIT_ROOM_PC = 0x015D8A
EXIT_AREA_PC = 0x015E28
EXIT_VRAM_PC = 0x015E77
EXIT_SCROLL_Y_PC = 0x015F15
EXIT_SCROLL_X_PC = 0x015FB3
EXIT_LINK_Y_PC = 0x016051
EXIT_LINK_X_PC = 0x0160EF
EXIT_CAM_Y_PC = 0x01618D
EXIT_CAM_X_PC = 0x01622B
EXIT_UNK1_PC = 0x0162C9
EXIT_UNK2_PC = 0x016318

# Target Room $00F7 14-byte header:
#   byte 0: 0x20 (bg2=1 translucent/sky -> promoted to layer 6 by SkyRoom_ArmLayer)
#   byte 1: 0x08 (palette=8, SkyTower / Palace of Winds sandstone)
#   byte 2: 0x0A (blockset=10, SkyTower_SecondaryGroup0A -> World-3 $EC/$EB/$ED)
#   byte 3: 0x3B (spriteset=59 -> UW $7B Wind Tribe interior cast)
#   bytes 4..13: effect=0, tag1=0, tag2=0, planes=0, holewarp=0, stairs=0
ROOM_F7_HEADER = bytes([
    0x20, 0x08, 0x0A, 0x3B,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00,
])

# Seed stream before z3ed apply: floor1=1, floor2=0, layout=3 (NW+SW tall hall),
# empty lists 0/1/2, plus SW South Fancy Dungeon Exit door (pos=6, dir=1 -> 0x61, type=0x0A)
ROOM_F7_SEED_STREAM = bytes([
    0x01, 0x0C,
    0xFF, 0xFF,
    0xFF, 0xFF,
    0xF0, 0xFF,
    0x61, 0x0A,
    0xFF, 0xFF,
])
ROOM_F7_SEED_DOOR_OFFSET = 8  # points directly at 61 0A

# Fallback Bank $29 dungeon_stream_regions matching generate_hack_manifest.py
FALLBACK_DUNGEON_STREAM_REGIONS: dict[str, Any] = {
    "objects": {
        "pointer_table": "0x1F8000",
        "pointer_count": 296,
        "pointer_encoding": "long24",
        "strategy": "copy_on_write",
        "data_regions": [
            {"start": "0x0A8000", "end": "0x0AB730"},
            {"start": "0x1F878A", "end": "0x208000"},
            {"start": "0x03EB90", "end": "0x048000"},
            {"start": "0x278000", "end": "0x288000"},
            {"start": "0x298000", "end": "0x2A8000"},
        ],
        "allocation_regions": [
            {"start": "0x298000", "end": "0x29841E"},
            {"start": "0x2986B3", "end": "0x2A8000"},
        ],
    },
    "sprites": {
        "pointer_table": "0x09D2B2",
        "pointer_count": 296,
        "pointer_encoding": "bank16",
        "pointer_bank": "0x09",
        "strategy": "copy_on_write",
        "data_regions": [{"start": "0x09D502", "end": "0x09EC9F"}],
        "allocation_regions": [{"start": "0x09D502", "end": "0x09EC9F"}],
    },
    "pot_items": {
        "pointer_table": "0x01DB69",
        "pointer_count": 296,
        "pointer_encoding": "bank16",
        "pointer_bank": "0x5C",
        "strategy": "repack_all",
        "data_regions": [{"start": "0x5C8000", "end": "0x5CFFFE"}],
        "allocation_regions": [{"start": "0x5C8000", "end": "0x5CFFFE"}],
    },
}


def sha256_bytes(data: bytes | bytearray) -> str:
    return hashlib.sha256(data).hexdigest()


def snes_to_pc(addr: int) -> int:
    return ((addr & 0x7F0000) >> 1) | (addr & 0x7FFF)


def pc_to_snes(pc: int) -> int:
    bank = ((pc >> 15) & 0x7F) | 0x80
    offset = (pc & 0x7FFF) | 0x8000
    return (bank << 16) | offset


def write_u16(buf: bytearray, off: int, val: int) -> None:
    struct.pack_into("<H", buf, off, val & 0xFFFF)


def write_snes24(buf: bytearray, off: int, snes: int) -> None:
    buf[off] = snes & 0xFF
    buf[off + 1] = (snes >> 8) & 0xFF
    buf[off + 2] = (snes >> 16) & 0xFF


def find_z3ed_bin(explicit: str | None = None) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    env_bin = os.environ.get("Z3ED_BIN")
    if env_bin:
        candidates.append(Path(env_bin))
    candidates.extend([
        Path("/Users/scawful/.local/bin/z3ed"),
        Path("/usr/local/bin/z3ed"),
    ])
    which = shutil.which("z3ed")
    if which:
        candidates.append(Path(which))
    for c in candidates:
        if c.is_file() and os.access(c, os.X_OK):
            return c
    raise FileNotFoundError("Could not find executable z3ed binary")


def assert_not_protected_path(path: Path) -> None:
    """Refuse writing to live .yazeproj/ bundles or shared Roms/ directories."""
    raw_str = str(path)
    resolved_str = str(path.resolve())
    for candidate in (raw_str, resolved_str):
        parts = Path(candidate).parts
        for part in parts:
            if part.endswith(".yazeproj") or part == ".yazeproj":
                raise PermissionError(
                    f"Refusing to modify protected live yazeproj path: {path}"
                )
            if part == "Roms":
                raise PermissionError(
                    f"Refusing to modify protected shared Roms/ path: {path}"
                )
            if part == "DevBuilds":
                raise PermissionError(
                    f"Refusing to modify protected DevBuilds/ path: {path}"
                )


def build_clean_manifest(rom_path: Path, out_manifest: Path) -> Path:
    """Generate a z3ed-compatible hack_manifest.json without mutating repo files."""
    gen_script = ROOT / "Scripts" / "Generate" / "generate_hack_manifest.py"
    cmd_full = [
        sys.executable, str(gen_script),
        "--dev-rom", str(rom_path),
        "--hook-source", "python-scan",
        "--experimental-page-tile16",
        "--output", str(out_manifest),
    ]
    res = subprocess.run(cmd_full, capture_output=True, text=True)
    if res.returncode != 0:
        cmd_legacy = [
            sys.executable, str(gen_script),
            "--dev-rom", str(rom_path),
            "--hook-source", "python-scan",
            "--output", str(out_manifest),
        ]
        res2 = subprocess.run(cmd_legacy, capture_output=True, text=True)
        if res2.returncode != 0:
            # Fallback to minimal dungeon_stream_regions contract when python-scan
            # cannot parse FastROM-bank ($FE/$FF) data sheets.
            manifest = {
                "manifest_version": 3,
                "hack_name": "Oracle of Secrets",
                "dungeon_stream_regions": FALLBACK_DUNGEON_STREAM_REGIONS,
                "protected_regions": {"regions": []},
            }
            out_manifest.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            return out_manifest
    manifest = json.loads(out_manifest.read_text(encoding="utf-8"))
    manifest.pop("source_sprite_sheets", None)
    manifest.pop("graphics_sheet_window", None)
    gsr = manifest.get("graphics_sheet_regions")
    if isinstance(gsr, dict) and isinstance(gsr.get("reserved_sheets"), list):
        gsr["reserved_sheets"] = [
            s for s in gsr["reserved_sheets"] if isinstance(s, int) and s <= 0xDE
        ]
    if "dungeon_stream_regions" not in manifest:
        manifest["dungeon_stream_regions"] = FALLBACK_DUNGEON_STREAM_REGIONS
    out_manifest.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return out_manifest


def compute_diff_patches(before: bytes, after: bytes) -> list[dict[str, Any]]:
    """Compute minimal contiguous byte-range patches between two equal-size ROMs."""
    if len(before) != len(after):
        raise ValueError(f"ROM size changed: {len(before)} -> {len(after)}")
    patches: list[dict[str, Any]] = []
    n = len(before)
    i = 0
    while i < n:
        if before[i] != after[i]:
            start = i
            while i < n and before[i] != after[i]:
                i += 1
            patches.append({
                "offset": start,
                "length": i - start,
                "before_hex": before[start:i].hex(),
                "after_hex": after[start:i].hex(),
            })
        else:
            i += 1
    return patches


def find_free_object_gap(z3ed_bin: Path, rom_path: Path, manifest_path: Path, min_bytes: int) -> int:
    res = subprocess.run(
        [
            str(z3ed_bin), "dungeon-stream-plan",
            f"--rom={rom_path}",
            "--kind=objects",
            f"--manifest={manifest_path}",
            "--format=json",
        ],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"z3ed dungeon-stream-plan failed:\n{res.stdout}\n{res.stderr}")
    data = json.loads(res.stdout)
    gaps = (
        data.get("allocatable_intervals")
        or data.get("free_intervals")
        or data.get("free_gaps")
        or data.get("free_regions")
        or []
    )
    # Pick the highest-offset Bank $29 free gap >= min_bytes so z3ed's first-fit
    # allocator won't overlap our temporary seed while relocating.
    best: tuple[int, int] | None = None
    for gap in gaps:
        size = int(gap.get("bytes", 0))
        begin_pc = int(str(gap["begin_pc"]), 0)
        end_pc = int(str(gap["end_pc"]), 0)
        if size >= min_bytes and 0x148000 <= begin_pc < 0x150000:
            candidate = end_pc - min_bytes
            if best is None or size > best[0]:
                best = (size, candidate)
    if best is None:
        raise RuntimeError(f"No free Bank $29 dungeon object gap >= {min_bytes} bytes found")
    return best[1]


def clear_vanilla_ganon_sprite(rom: bytearray) -> str:
    """Redirect Room $00F7 sprite ptr from vanilla Ganon (0xD6) to shared empty $09:D502."""
    spr_tbl_16 = struct.unpack_from("<H", rom, SPRITE_PTR_OP_PC)[0]
    spr_tbl_pc = snes_to_pc(0x090000 | spr_tbl_16)
    entry_pc = spr_tbl_pc + ROOM_F7 * 2
    cur_ptr16 = struct.unpack_from("<H", rom, entry_pc)[0]
    cur_stream_pc = snes_to_pc(0x090000 | cur_ptr16)
    # Check if this is vanilla Ganon stream: sort=0x00, y=5, x=23, id=0xD6, end=0xFF
    if rom[cur_stream_pc : cur_stream_pc + 5] == bytes([0x00, 0x05, 0x17, 0xD6, 0xFF]):
        # Verify shared empty stream $09:D502 is indeed [0x00, 0xFF]
        empty_ptr16 = 0xD502
        empty_pc = snes_to_pc(0x090000 | empty_ptr16)
        if rom[empty_pc : empty_pc + 2] != b"\x00\xff":
            raise RuntimeError(f"Expected empty sprite stream at $09:D502, got {rom[empty_pc:empty_pc+2].hex()}")
        write_u16(rom, entry_pc, empty_ptr16)
        return f"cleared_ganon_0xD6 ($09:{cur_ptr16:04X} -> $09:{empty_ptr16:04X})"
    if rom[cur_stream_pc : cur_stream_pc + 2] == b"\x00\xff":
        return f"already_empty ($09:{cur_ptr16:04X})"
    return f"preserved_custom_sprites ($09:{cur_ptr16:04X})"


def wire_entrance_71(rom: bytearray) -> None:
    """Wire Bank $0F Ent $71 -> Room $00F7 SW South Foyer arrival (NW<->SW vertical scroll)."""
    eid = ENTRANCE_71
    write_u16(rom, ENT_ROOM_PC + eid * 2, ROOM_F7)
    # Room $00F7: row=0x0F (y_nw=0x1E, y_sw=0x1F), col=0x07 (x_w=0x0E)
    # Match vanilla layout=3 West vertical entrances (Ent $42/$49/$4D/$55/$5A):
    # scrolling=0x02 enables smooth NW <-> SW vertical scroll while locking X to West half!
    rom[ENT_CAM_BOUNDS_PC + eid * 8 : ENT_CAM_BOUNDS_PC + eid * 8 + 8] = bytes([
        0x1F, 0x1E,  # qn, fn
        0x1F, 0x1F,  # qs, fs
        0x0E, 0x0E,  # qw, fw
        0x0E, 0x0F,  # qe, fe
    ])
    write_u16(rom, ENT_SCROLL_X_PC + eid * 2, 0x0E00)
    write_u16(rom, ENT_SCROLL_Y_PC + eid * 2, 0x1F10)
    write_u16(rom, ENT_POS_Y_PC + eid * 2, 0x1FD8)
    write_u16(rom, ENT_POS_X_PC + eid * 2, 0x0E78)
    write_u16(rom, ENT_TRIG_Y_PC + eid * 2, 0x0187)
    write_u16(rom, ENT_TRIG_X_PC + eid * 2, 0x007F)
    rom[ENT_BLOCKSET_PC + eid] = 0x01  # Primary dungeon blockset (matches Ent $29 D8)
    rom[ENT_FLOOR_PC + eid] = 0x00
    rom[ENT_DUNGEON_PC + eid] = 0xFF   # Non-dungeon sanctuary interior
    rom[ENT_DOOR_PC + eid] = 0x01
    rom[ENT_LADDER_BG_PC + eid] = 0x00
    rom[ENT_SCROLLING_PC + eid] = 0x02  # Vertical NW <-> SW scroll enabled!
    rom[ENT_SCROLL_QUAD_PC + eid] = 0x02  # SW quadrant
    write_u16(rom, ENT_EXIT_ID_PC + eid * 2, 0x0000)
    rom[ENT_MUSIC_PC + eid] = 0x1B


def ensure_exit_71(rom: bytearray) -> str:
    """Idempotently wire Exit #71 (0x47) returning $00F7 -> OW $84/$85 (18,12)."""
    ex = EXIT_71
    link_x, link_y = 0x0B28, 0x00C8
    scroll_x, scroll_y = 0x0AB0, 0x0078
    cam_x, cam_y = scroll_x + 0x7F, scroll_y + 0x6F
    vram = (((scroll_y & 0x01F0) >> 4) << 6) | ((scroll_x & 0x01F8) >> 3)

    prev_room = struct.unpack_from("<H", rom, EXIT_ROOM_PC + ex * 2)[0]
    prev_area = rom[EXIT_AREA_PC + ex]
    if prev_room == ROOM_F7 and prev_area == 0x84:
        cur_lx = struct.unpack_from("<H", rom, EXIT_LINK_X_PC + ex * 2)[0]
        cur_ly = struct.unpack_from("<H", rom, EXIT_LINK_Y_PC + ex * 2)[0]
        if cur_lx != link_x or cur_ly != link_y:
            raise ValueError(
                f"Exit #71 already targets $00F7/$84 but with unexpected coords "
                f"({cur_lx:#06x},{cur_ly:#06x}) != ({link_x:#06x},{link_y:#06x})"
            )
        return "already_wired_matching_sky_islands_ow"
    if prev_room != 0x0000 or prev_area != 0x00:
        raise ValueError(
            f"Exit #71 is occupied by unexpected room=0x{prev_room:04X}, area=0x{prev_area:02X}"
        )

    write_u16(rom, EXIT_ROOM_PC + ex * 2, ROOM_F7)
    rom[EXIT_AREA_PC + ex] = 0x84
    write_u16(rom, EXIT_VRAM_PC + ex * 2, vram)
    write_u16(rom, EXIT_SCROLL_Y_PC + ex * 2, scroll_y)
    write_u16(rom, EXIT_SCROLL_X_PC + ex * 2, scroll_x)
    write_u16(rom, EXIT_LINK_Y_PC + ex * 2, link_y)
    write_u16(rom, EXIT_LINK_X_PC + ex * 2, link_x)
    write_u16(rom, EXIT_CAM_Y_PC + ex * 2, cam_y)
    write_u16(rom, EXIT_CAM_X_PC + ex * 2, cam_x)
    rom[EXIT_UNK1_PC + ex] = 0x00
    rom[EXIT_UNK2_PC + ex] = 0x00
    return "wired_exit_71_to_84_85_18_12"


def apply_wind_tribe_temple(
    rom_path: Path,
    plan_path: Path,
    rollback_path: Path,
    z3ed_bin: Path,
) -> dict[str, Any]:
    assert_not_protected_path(rom_path)
    if not rom_path.is_file():
        raise FileNotFoundError(f"ROM not found: {rom_path}")
    if not plan_path.is_file():
        raise FileNotFoundError(f"Object plan not found: {plan_path}")

    pre_bytes = rom_path.read_bytes()
    pre_sha = sha256_bytes(pre_bytes)

    # Guard: ensure Room $00F7 currently has 0 objects before staging
    desc_before = json.loads(subprocess.check_output([
        str(z3ed_bin), "dungeon-describe-room",
        f"--rom={rom_path}", f"--room=0x{ROOM_F7:03X}", "--include-objects",
    ], text=True))
    if desc_before["properties"]["object_count"] != 0:
        raise RuntimeError(
            f"Room 0x{ROOM_F7:03X} already has {desc_before['properties']['object_count']} objects; "
            f"refusing to double-apply"
        )

    with tempfile.TemporaryDirectory(prefix="stage_wt_f7_") as tmpdir:
        tmp = Path(tmpdir)
        manifest_path = build_clean_manifest(rom_path, tmp / "manifest.json")

        # 1. Seed minimal 12-byte stream (floor1=1, layout=3, SW South Fancy Exit 61 0A)
        #    at the tail of a verified free Bank $29 gap so z3ed preserves layout & door!
        seed_pc = find_free_object_gap(z3ed_bin, rom_path, manifest_path, len(ROOM_F7_SEED_STREAM))
        work = bytearray(pre_bytes)
        seed_orig = bytes(work[seed_pc : seed_pc + len(ROOM_F7_SEED_STREAM)])
        work[seed_pc : seed_pc + len(ROOM_F7_SEED_STREAM)] = ROOM_F7_SEED_STREAM
        write_snes24(work, OBJ_PTR_TABLE_PC + ROOM_F7 * 3, pc_to_snes(seed_pc))
        write_snes24(work, DOOR_PTR_TABLE_PC + ROOM_F7 * 3, pc_to_snes(seed_pc + ROOM_F7_SEED_DOOR_OFFSET))
        seeded_rom = tmp / "seeded.sfc"
        seeded_rom.write_bytes(work)
        seeded_sha = sha256_bytes(work)

        # 2. Apply room_0F7.plan.json via z3ed dungeon-apply-object-plan
        plan_data = json.loads(plan_path.read_text(encoding="utf-8"))
        if int(plan_data.get("room", -1)) != ROOM_F7:
            raise ValueError(f"Plan room {plan_data.get('room')} != {ROOM_F7}")
        plan_data["rom_sha256"] = seeded_sha
        tmp_plan = tmp / "room_0F7.plan.json"
        tmp_plan.write_text(json.dumps(plan_data, indent=2), encoding="utf-8")

        apply_res = subprocess.run(
            [
                str(z3ed_bin), "dungeon-apply-object-plan",
                f"--rom={seeded_rom}",
                f"--room=0x{ROOM_F7:03X}",
                f"--object-plan={tmp_plan}",
                f"--manifest={manifest_path}",
                "--write",
            ],
            capture_output=True,
            text=True,
        )
        if apply_res.returncode != 0:
            raise RuntimeError(
                f"z3ed dungeon-apply-object-plan failed:\n{apply_res.stdout}\n{apply_res.stderr}"
            )
        z3ed_report = json.loads(apply_res.stdout)

        final_rom = bytearray(seeded_rom.read_bytes())

        # Restore temporary 12-byte seed location if z3ed relocated Room $00F7 elsewhere
        new_ptr_bytes = final_rom[OBJ_PTR_TABLE_PC + ROOM_F7 * 3 : OBJ_PTR_TABLE_PC + ROOM_F7 * 3 + 3]
        new_obj_pc = snes_to_pc(new_ptr_bytes[0] | (new_ptr_bytes[1] << 8) | (new_ptr_bytes[2] << 16))
        if new_obj_pc != seed_pc:
            seed_end = seed_pc + len(ROOM_F7_SEED_STREAM)
            # Ensure z3ed did not write over seed_pc before restoring
            overlaps_new = any(
                int(str(r["begin"]), 0) < seed_end and int(str(r["end"]), 0) > seed_pc
                for r in z3ed_report.get("write_ranges", [])
            )
            if not overlaps_new:
                final_rom[seed_pc:seed_end] = seed_orig

        # 3. Write Room $00F7 14-byte header
        hdr_ptr16 = struct.unpack_from("<H", final_rom, HDR_PTR_TABLE_PC + ROOM_F7 * 2)[0]
        hdr_pc = snes_to_pc(0x220000 | hdr_ptr16)
        final_rom[hdr_pc : hdr_pc + len(ROOM_F7_HEADER)] = ROOM_F7_HEADER

        # 4. Clear leftover vanilla Ganon (0xD6) sprite (non-destructive to custom sprites)
        sprite_status = clear_vanilla_ganon_sprite(final_rom)

        # 5. Wire Ent $71 -> Room $00F7 & idempotently wire Exit #71 -> $84/$85 (18,12)
        wire_entrance_71(final_rom)
        exit_status = ensure_exit_71(final_rom)

        # Guard: Bank $5D Graveyard sheets ($5DC000..$5DDFFF, PC 0x2EC000..0x2EDFFF) untouched
        if final_rom[0x2EC000:0x2EE000] != pre_bytes[0x2EC000:0x2EE000]:
            raise RuntimeError("INVARIANT VIOLATION: Bank $5DC000..$5DDFFF was modified!")

        post_bytes = bytes(final_rom)
        post_sha = sha256_bytes(post_bytes)
        patches = compute_diff_patches(pre_bytes, post_bytes)

        # Atomic write to target ROM
        tmp_out = rom_path.with_suffix(rom_path.suffix + ".tmp")
        tmp_out.write_bytes(post_bytes)
        tmp_out.replace(rom_path)

    # Save compare-and-swap rollback receipt
    rollback_data = {
        "schema": "oos_cas_rollback_v1",
        "script": "stage_wind_tribe_temple_room.py",
        "room": f"0x{ROOM_F7:04X}",
        "entrance": f"0x{ENTRANCE_71:02X}",
        "exit": EXIT_71,
        "pre_sha256": pre_sha,
        "post_sha256": post_sha,
        "patch_count": len(patches),
        "changed_bytes": sum(p["length"] for p in patches),
        "patches": patches,
    }
    rollback_path.parent.mkdir(parents=True, exist_ok=True)
    rollback_path.write_text(json.dumps(rollback_data, indent=2), encoding="utf-8")

    # Cold readback validation with z3ed
    desc_after = json.loads(subprocess.check_output([
        str(z3ed_bin), "dungeon-describe-room",
        f"--rom={rom_path}", f"--room=0x{ROOM_F7:03X}", "--include-objects", "--include-sprites",
    ], text=True))
    props = desc_after["properties"]
    assert props["layout"] == 3, f"Expected layout=3, got {props['layout']}"
    assert props["floor1"] == 1, f"Expected floor1=1, got {props['floor1']}"
    assert props["palette"] == 8, f"Expected palette=8, got {props['palette']}"
    assert props["blockset"] == 10, f"Expected blockset=10, got {props['blockset']}"
    assert props["spriteset"] == 0x3B, f"Expected spriteset=0x3B, got {props['spriteset']}"
    assert props["object_count"] == len(plan_data["edits"]), (
        f"Expected {len(plan_data['edits'])} objects, got {props['object_count']}"
    )
    assert len(desc_after["doors"]) == 1, f"Expected 1 door, got {desc_after['doors']}"
    door0 = desc_after["doors"][0]
    assert door0["position"] == 6 and door0["direction"] == "South" and door0["type_id"] == "0x0A", (
        f"Unexpected door: {door0}"
    )
    ganon_sprites = [s for s in desc_after.get("sprites", []) if s.get("sprite_id") == "0xD6"]
    assert not ganon_sprites, f"Leftover Ganon sprite still present: {ganon_sprites}"

    ent_after = json.loads(subprocess.check_output([
        str(z3ed_bin), "dungeon-get-entrance",
        f"--rom={rom_path}", f"--entrance=0x{ENTRANCE_71:02X}",
    ], text=True))
    assert ent_after["room_id"] == "0x00F7", f"Ent $71 room mismatch: {ent_after}"
    assert ent_after["position"]["x"] == 0x0E78 and ent_after["position"]["y"] == 0x1FD8, (
        f"Ent $71 pos mismatch: {ent_after}"
    )

    return {
        "status": "applied",
        "rom": str(rom_path),
        "pre_sha256": pre_sha,
        "post_sha256": post_sha,
        "rollback": str(rollback_path),
        "objects": props["object_count"],
        "door": door0,
        "sprite_status": sprite_status,
        "exit_status": exit_status,
        "entrance_71": {
            "room_id": ent_after["room_id"],
            "position": ent_after["position"],
            "camera": ent_after["camera"],
        },
        "changed_bytes": rollback_data["changed_bytes"],
    }


def revert_wind_tribe_temple(rom_path: Path, rollback_path: Path) -> dict[str, Any]:
    assert_not_protected_path(rom_path)
    if not rom_path.is_file():
        raise FileNotFoundError(f"ROM not found: {rom_path}")
    if not rollback_path.is_file():
        raise FileNotFoundError(f"Rollback receipt not found: {rollback_path}")

    rb = json.loads(rollback_path.read_text(encoding="utf-8"))
    if rb.get("schema") != "oos_cas_rollback_v1":
        raise ValueError(f"Unknown rollback schema: {rb.get('schema')}")

    buf = bytearray(rom_path.read_bytes())
    # Compare-and-swap check on every recorded patch before mutating anything
    for idx, patch in enumerate(rb["patches"]):
        off = int(patch["offset"])
        after_bytes = bytes.fromhex(patch["after_hex"])
        actual = bytes(buf[off : off + len(after_bytes)])
        if actual != after_bytes:
            raise RuntimeError(
                f"CAS mismatch at patch #{idx} offset 0x{off:06X}: "
                f"expected {after_bytes.hex()[:32]}, found {actual.hex()[:32]}"
            )

    for patch in rb["patches"]:
        off = int(patch["offset"])
        before_bytes = bytes.fromhex(patch["before_hex"])
        buf[off : off + len(before_bytes)] = before_bytes

    reverted_sha = sha256_bytes(buf)
    if reverted_sha != rb["pre_sha256"]:
        raise RuntimeError(
            f"Reverted SHA-256 {reverted_sha} != expected pre_sha256 {rb['pre_sha256']}"
        )

    tmp_out = rom_path.with_suffix(rom_path.suffix + ".tmp")
    tmp_out.write_bytes(buf)
    tmp_out.replace(rom_path)

    return {
        "status": "reverted",
        "rom": str(rom_path),
        "restored_sha256": reverted_sha,
        "patches_reverted": len(rb["patches"]),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", required=True, type=Path, help="Private target ROM copy to stage/revert")
    parser.add_argument("--mode", choices=("apply", "revert"), default="apply")
    parser.add_argument("--plan", type=Path, default=DEFAULT_PLAN, help="Room $00F7 object plan JSON")
    parser.add_argument("--rollback", type=Path, default=None, help="CAS rollback receipt JSON path")
    parser.add_argument("--z3ed", type=str, default=None, help="Explicit z3ed binary path")
    args = parser.parse_args(argv)

    rollback_path = args.rollback or args.rom.with_suffix(args.rom.suffix + ".wind_tribe_f7.rollback.json")
    if args.mode == "apply":
        z3ed_bin = find_z3ed_bin(args.z3ed)
        result = apply_wind_tribe_temple(args.rom, args.plan, rollback_path, z3ed_bin)
    else:
        result = revert_wind_tribe_temple(args.rom, rollback_path)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
