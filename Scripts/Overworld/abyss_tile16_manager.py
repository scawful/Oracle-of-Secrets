#!/usr/bin/env python3
"""Eon Abyss Tile16 Inventory, Frequency, Swap & OOST v1 World-1 Migration CLI.

Read-only by default; any ROM-modifying command (`swap`, `replace`,
`migrate-world1`) requires BOTH `--write` and `--out <path>` and refuses
in-place writes to live `.yazeproj/rom`, `Roms/`, or `DevBuilds/`.

Supports BOTH shared `$3D:8000` (PC 0x1E8000) and OOST v1 World-1 storage:
  - Header at `$0F:FF10` (PC 0x07FF10, 32 bytes, magic "OOST", version 1)
  - Split 16K mode (`flags & 0x0004`, default):
      0x000..0x7FF -> `$64:C000..$64:FFFF` (PC 0x324000..0x327FFF, 16 KiB)
      0x800..0xFFF -> `$67:C000..$67:FFFF` (PC 0x33C000..0x33FFFF, 16 KiB)
  - Contiguous 32K mode (`flags & 0x0004 == 0`):
      0x000..0xFFF -> `world1_snes` (32 KiB)
"""
from __future__ import annotations

import argparse
import configparser
import hashlib
import json
import struct
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
import check_tile16_pins as ctp  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402


def reseal_native_directory(rom: bytearray) -> bool:
    """Recompute OOSOW192 native directory entry & header CRCs if present."""
    dpc = lnl.DIRECTORY_PC
    if len(rom) < dpc + lnl.DIRECTORY_SIZE or rom[dpc : dpc + 8] != lnl.MAGIC:
        return False
    raw = bytes(rom[dpc : dpc + lnl.DIRECTORY_SIZE])
    revision, _hdr_sz, _used_sz, capacity, _mat, count, bank = struct.unpack_from("<6HB", raw, 8)
    entries = []
    for idx in range(count):
        eid, _kind, addr, rows, _width, _crc = struct.unpack_from("<HHIHHI", raw, 32 + idx * 16)
        entries.append((eid, addr, rows))
    sealed = lnl._encode_native_directory(
        bytes(rom), entries, tail_actor_bank=bank, capacity=capacity, revision=revision
    )
    rom[dpc : dpc + len(sealed)] = sealed
    return True

TILE_TYPES_PC = 0x071459
GFX_GROUPS_PC = 0x140480
DW_DEFAULT_GFX_PC = 0x140988

OOST_META_PC = 0x07FF10
OOST_MAGIC = b"OOST"
OOST_VERSION = 1
OOST_FLAG_WORLD1_ACTIVE = 0x0001
OOST_FLAG_WORLD2_ACTIVE = 0x0002
OOST_FLAG_WORLD1_SPLIT = 0x0004
OOST_FLAG_WORLD2_SPLIT = 0x0008
OOST_WORLD0_SNES = 0x003D8000
OOST_WORLD1_LO_SNES = 0x0064C000
OOST_WORLD1_HI_SNES = 0x0067C000
OOST_WORLD2_SNES = 0x003D8000
OOST_WORLD2_LO_SNES = 0x0021C000
OOST_WORLD2_HI_SNES = 0x0024C000

DEFAULT_CATALOG_PATH = ROOT / "Data" / "overworld" / "abyss_tile16_catalog.json"

CLEAN_SHEET_CATEGORIES: list[dict[str, Any]] = [
    {"id": "ground_paths", "label": "Ground, Grass Shadows & Paths", "range_start": "0x000", "range_end": "0x0FF", "hazard_policy": "forbid_64_65"},
    {"id": "cliffs_ledges_caves", "label": "Cliffs, Ledges, Stairs & Caves", "range_start": "0x100", "range_end": "0x1FF", "hazard_policy": "forbid_64_65"},
    {"id": "water_streams_falls", "label": "Water, Streams, Shores & Falls", "range_start": "0x200", "range_end": "0x2FF", "hazard_policy": "forbid_64_65"},
    {"id": "bridges_walkable", "label": "Walkable Bridges & Piers", "range_start": "0x300", "range_end": "0x37F", "hazard_policy": "walkable_only"},
    {"id": "bridges_minish", "label": "Minish-Only Thin Bridges ($65)", "range_start": "0x380", "range_end": "0x3FF", "hazard_policy": "minish_65_only"},
    {"id": "canopy_trees", "label": "Canopy & Trees", "range_start": "0x400", "range_end": "0x47F", "hazard_policy": "forbid_64_65"},
    {"id": "stumps_plain", "label": "Plain Decorative Stumps", "range_start": "0x480", "range_end": "0x4BF", "hazard_policy": "forbid_64_65"},
    {"id": "stumps_portal", "label": "Magic Minish Portal Stumps ($64)", "range_start": "0x4C0", "range_end": "0x4FF", "hazard_policy": "portal_64_only"},
    {"id": "village_windmill", "label": "Yesterwind Village, Huts & Windmill", "range_start": "0x500", "range_end": "0x5FF", "hazard_policy": "forbid_64_65"},
    {"id": "biomes_regional", "label": "Regional Biomes (Pyramid/Swamp/Volcano/Fortress/Lupo/Beach)", "range_start": "0x600", "range_end": "0x7FF", "hazard_policy": "forbid_64_65"},
    {"id": "props_interactable", "label": "Props, Bushes, Signs, Rocks & Interactables (Slot 6=$3F)", "range_start": "0x800", "range_end": "0x8BF", "hazard_policy": "slot6_3f_only"},
    {"id": "secrets_tells", "label": "Secrets & Hidden-Item Tells", "range_start": "0x8C0", "range_end": "0x8FF", "hazard_policy": "forbid_64_65"},
]

INTERACTIVE_NAMES: dict[int, tuple[str, str, str]] = {
    0x036: ("cuttable_bush", "Prop: Cuttable Bush ($3F)", "bg_bush_prop"),
    0x172: ("dw_grass_reveal", "Grass: Meadow Base (DW Reveal)", "bg_grass_main"),
    0x17D: ("dw_sign", "Prop: Wooden Sign (DW)", "bg_wood_prop"),
    0x20F: ("small_rock", "Prop: Small Liftable Rock", "bg_rock_prop"),
    0x211: ("rock", "Prop: Liftable Rock", "bg_rock_prop"),
    0x239: ("heavy_rock", "Prop: Heavy Glove Rock", "bg_rock_prop"),
    0x251: ("dash_rock_pile", "Prop: Pegasus Dash Rock Pile", "bg_rock_prop"),
    0x75D: ("closed_door_l", "Village: Closed House Door L", "bg_village_door"),
    0x75E: ("closed_door_r", "Village: Closed House Door R", "bg_village_door"),
    0x142: ("minish_portal", "PORTAL: Minish Stump ($64)", "bg_wood_stump"),
    0x695: ("minish_thin_bridge", "MINISH ONLY: Vertical Wood Bridge ($65)", "bg_wood_bridge"),
    0x697: ("minish_thin_bridge", "MINISH ONLY: Horizontal Wood Bridge ($65)", "bg_wood_bridge"),
    0xAE8: ("minish_thin_bridge", "MINISH ONLY: Thin Platform ($65)", "bg_volcano_prop"),
}

PROTECTED_FRAGMENTS = (
    "Oracle-of-Secrets.yazeproj/rom",
    "/Roms/oos",
    "/DevBuilds/",
)


def snes_to_pc(addr: int) -> int:
    return (((addr >> 16) & 0x7F) << 15) | (addr & 0x7FFF)


def assert_safe_output_path(out_path: Path) -> None:
    resolved = str(out_path.resolve())
    for frag in PROTECTED_FRAGMENTS:
        if frag in resolved:
            raise SystemExit(
                f"REFUSED: output path {resolved} matches protected target {frag!r}. "
                "Write to an isolated private copy instead."
            )


def read_oost_header(rom: bytes) -> dict[str, Any]:
    if len(rom) < OOST_META_PC + 32 or rom[OOST_META_PC : OOST_META_PC + 4] != OOST_MAGIC:
        base_pc = ctp.tile16_table_pc(rom)
        return {
            "present": False,
            "world1_active": False,
            "world1_split_16k": False,
            "world2_active": False,
            "world2_split_16k": False,
            "world0_pc": base_pc,
            "world1_lo_pc": base_pc,
            "world1_hi_pc": base_pc + 0x4000,
            "world2_lo_pc": base_pc,
            "world2_hi_pc": base_pc + 0x4000,
        }
    hdr = rom[OOST_META_PC : OOST_META_PC + 32]
    version, flags, count = struct.unpack_from("<HHH", hdr, 4)
    world_count, reserved = struct.unpack_from("<BB", hdr, 10)
    w0, w1_lo, w2_lo, w1_hi, w2_hi = struct.unpack_from("<IIIII", hdr, 12)
    split = bool(flags & OOST_FLAG_WORLD1_SPLIT)
    active = bool(flags & OOST_FLAG_WORLD1_ACTIVE)
    w2_split = bool(flags & OOST_FLAG_WORLD2_SPLIT)
    w2_active = bool(flags & OOST_FLAG_WORLD2_ACTIVE)
    w0_pc = snes_to_pc(w0) if w0 else ctp.tile16_table_pc(rom)
    w1_lo_pc = snes_to_pc(w1_lo) if active and w1_lo else w0_pc
    if active and split and w1_hi:
        w1_hi_pc = snes_to_pc(w1_hi)
    elif active and w1_lo:
        w1_hi_pc = w1_lo_pc + 0x4000
    else:
        w1_hi_pc = w0_pc + 0x4000
    w2_lo_pc = snes_to_pc(w2_lo) if w2_active and w2_lo else w0_pc
    if w2_active and w2_split and w2_hi:
        w2_hi_pc = snes_to_pc(w2_hi)
    elif w2_active and w2_lo:
        w2_hi_pc = w2_lo_pc + 0x4000
    else:
        w2_hi_pc = w0_pc + 0x4000
    return {
        "present": True,
        "version": version,
        "flags": flags,
        "world1_active": active,
        "world1_split_16k": split,
        "world2_active": w2_active,
        "world2_split_16k": w2_split,
        "tile16_count": count,
        "world_count": world_count,
        "reserved": reserved,
        "world0_snes": f"${w0:06X}",
        "world1_lo_snes": f"${w1_lo:06X}",
        "world1_hi_snes": f"${w1_hi:06X}",
        "world2_snes": f"${w2_lo:06X}",
        "world2_lo_snes": f"${w2_lo:06X}",
        "world2_hi_snes": f"${w2_hi:06X}",
        "world0_pc": w0_pc,
        "world1_lo_pc": w1_lo_pc,
        "world1_hi_pc": w1_hi_pc,
        "world2_lo_pc": w2_lo_pc,
        "world2_hi_pc": w2_hi_pc,
    }


def write_oost_header(
    rom: bytearray,
    *,
    active: bool = True,
    split_16k: bool = True,
    world2_active: bool = False,
    world2_split_16k: bool = False,
) -> None:
    flags = (
        (OOST_FLAG_WORLD1_ACTIVE if active else 0)
        | (OOST_FLAG_WORLD1_SPLIT if split_16k else 0)
        | (OOST_FLAG_WORLD2_ACTIVE if world2_active else 0)
        | (OOST_FLAG_WORLD2_SPLIT if world2_split_16k else 0)
    )
    w1_lo = OOST_WORLD1_LO_SNES
    w1_hi = OOST_WORLD1_HI_SNES if split_16k else 0
    w2_lo = OOST_WORLD2_LO_SNES if world2_active else OOST_WORLD2_SNES
    w2_hi = OOST_WORLD2_HI_SNES if (world2_active and world2_split_16k) else 0
    hdr = struct.pack(
        "<4sHHHBBIIIII",
        OOST_MAGIC, OOST_VERSION, flags, 0x1000, 3, 0,
        OOST_WORLD0_SNES, w1_lo, w2_lo, w1_hi, w2_hi,
    )
    rom[OOST_META_PC : OOST_META_PC + 32] = hdr


def tile16_entry_pc(rom: bytes, tid: int, *, world: int = 0, oost: dict[str, Any] | None = None) -> int:
    info = oost if oost is not None else read_oost_header(rom)
    if world == 1 and info["world1_active"]:
        if tid < 0x800:
            return info["world1_lo_pc"] + tid * 8
        return info["world1_hi_pc"] + (tid - 0x800) * 8
    if world == 2 and info["world2_active"]:
        if tid < 0x800:
            return info["world2_lo_pc"] + tid * 8
        return info["world2_hi_pc"] + (tid - 0x800) * 8
    return info["world0_pc"] + tid * 8


def read_tile16_bytes(rom: bytes, tid: int, *, world: int = 0, oost: dict[str, Any] | None = None) -> bytes:
    pc = tile16_entry_pc(rom, tid, world=world, oost=oost)
    return bytes(rom[pc : pc + 8])


def write_tile16_bytes(rom: bytearray, tid: int, data: bytes, *, world: int = 0, oost: dict[str, Any] | None = None) -> None:
    if len(data) != 8:
        raise ValueError("Tile16 definition must be exactly 8 bytes")
    pc = tile16_entry_pc(rom, tid, world=world, oost=oost)
    rom[pc : pc + 8] = data


def decode_tile16_quads(rom: bytes, tid: int, *, world: int = 1, oost: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    raw = read_tile16_bytes(rom, tid, world=world, oost=oost)
    quads = []
    for q in range(4):
        w = raw[q * 2] | (raw[q * 2 + 1] << 8)
        ch = w & 0x03FF
        pal = (w >> 10) & 7
        prio = (w >> 13) & 1
        hflip = bool((w >> 14) & 1)
        vflip = bool((w >> 15) & 1)
        tt = rom[TILE_TYPES_PC + ch] if ch < 0x200 else 0
        quads.append({
            "chr": f"0x{ch:03X}",
            "chr_int": ch,
            "slot": ch >> 6,
            "pal": pal,
            "prio": prio,
            "hflip": hflip,
            "vflip": vflip,
            "tt": tt,
            "tt_hex": f"0x{tt:02X}",
        })
    return quads


def read_abyss_map_slots(rom: bytes) -> dict[int, list[int]]:
    dw_def = list(rom[DW_DEFAULT_GFX_PC : DW_DEFAULT_GFX_PC + 8])
    out: dict[int, list[int]] = {}
    for m in range(0x40, 0x80):
        g8 = list(rom[GFX_GROUPS_PC + m * 8 : GFX_GROUPS_PC + m * 8 + 8])
        out[m] = [dw_def[i] if g8[i] == 0xFF else g8[i] for i in range(8)]
    return out


def parse_hex_id(tok: str) -> int:
    s = tok.strip()
    if s.startswith("$"):
        return int(s[1:], 16)
    return int(s, 16)


def parse_scope_maps(scope: str, capacity: int) -> set[int]:
    s = scope.strip().lower()
    if s == "all":
        return set(range(capacity))
    if s == "lw":
        return set(range(0x00, 0x40))
    if s in ("dw", "abyss"):
        return set(range(0x40, 0x80))
    if s == "sw":
        return set(range(0x80, capacity))
    maps: set[int] = set()
    for part in s.split(","):
        p = part.strip()
        if not p:
            continue
        if "-" in p or ".." in p:
            sep = ".." if ".." in p else "-"
            a, b = p.split(sep, 1)
            for m in range(parse_hex_id(a), parse_hex_id(b) + 1):
                if 0 <= m < capacity:
                    maps.add(m)
        else:
            m = parse_hex_id(p)
            if not (0 <= m < capacity):
                raise ValueError(f"Map 0x{m:02X} out of capacity {capacity}")
            maps.add(m)
    return maps


def classify_abyss_tile16(
    tid: int,
    quads: list[dict[str, Any]],
    dw_maps: set[int],
    map_slots: dict[int, list[int]],
    pin_info: dict[str, Any] | None,
) -> dict[str, Any]:
    tts = [q["tt"] for q in quads]
    slots = sorted({q["slot"] for q in quads})
    all_walk = all(t in (0x00, 0x22, 0x48) for t in tts)
    has_64 = 0x64 in tts
    all_65 = all(t == 0x65 for t in tts)
    has_65 = 0x65 in tts
    has_water = any(t in (0x08, 0x09) for t in tts)
    has_ledge_or_stair = any(t in (0x22, 0x28, 0x29, 0x2A, 0x2B, 0x18, 0x1A, 0x40, 0x42, 0x43) for t in tts)
    has_interact = any(t >= 0x50 and t not in (0x64, 0x65) for t in tts)

    volcano_maps = {0x43, 0x44, 0x45, 0x46, 0x47, 0x4E, 0x4F, 0x56, 0x57}
    fortress_maps = {0x4B, 0x4C, 0x53, 0x54, 0x4D, 0x55}
    village_maps = {0x5A, 0x5B, 0x5C, 0x5D, 0x62, 0x63, 0x64, 0x65, 0x6B, 0x6C, 0x6D}
    beach_maps = set(range(0x6E, 0x80))
    pyramid_maps = {0x40, 0x41, 0x48, 0x49}

    # Determine category & subcategory
    if has_64:
        cat, sub = "stumps_portal", "minish_portal_stump"
    elif all_65:
        cat, sub = "bridges_minish", "thin_minish_bridge"
    elif tid in (0x036, 0x17D, 0x20F, 0x211, 0x239, 0x251) or (has_interact and 6 in slots):
        cat, sub = "props_interactable", INTERACTIVE_NAMES.get(tid, ("interactive_prop", "", ""))[0]
    elif tid in (0x75D, 0x75E) or (dw_maps and dw_maps.issubset({0x63, 0x64, 0x6B, 0x6C}) and any(s in (4, 6) for s in slots)):
        cat, sub = "village_windmill", "windmill_or_village"
    elif tid in (0x172, 0x07A, 0x307) or (all_walk and not (dw_maps and dw_maps.issubset(volcano_maps | fortress_maps))):
        cat, sub = "ground_paths", "walkable_ground"
    elif has_water:
        cat, sub = "water_streams_falls", "deep_water" if 0x08 in tts else "shallow_water"
    elif dw_maps and dw_maps.issubset(volcano_maps):
        cat, sub = "biomes_regional", "volcano"
    elif dw_maps and dw_maps.issubset(fortress_maps):
        cat, sub = "biomes_regional", "fortress"
    elif dw_maps and dw_maps.issubset(pyramid_maps):
        cat, sub = "biomes_regional", "temporal_pyramid"
    elif dw_maps and dw_maps.issubset(beach_maps):
        cat, sub = "biomes_regional", "south_beach"
    elif dw_maps and dw_maps.issubset(village_maps) and any(s in (4, 5) for s in slots):
        cat, sub = "village_windmill", "yesterwind_structure"
    elif 5 in slots and not has_ledge_or_stair and all(t in (0x00, 0x01, 0x02) for t in tts):
        cat, sub = "canopy_trees", "canopy_or_wall"
    elif has_ledge_or_stair or any(t == 0x02 for t in tts):
        cat, sub = "cliffs_ledges_caves", "cliff_or_ledge"
    elif all(t == 0x01 for t in tts) and (2 in slots or 0 in slots):
        cat, sub = "canopy_trees", "tree_or_stump"
    else:
        cat, sub = "cliffs_ledges_caves", "solid_terrain"

    # Required GFX slots inferred from actual Abyss maps placing this tile
    req_slots: dict[str, list[str]] = {}
    for sl in slots:
        sheets = sorted({f"0x{map_slots[m][sl]:02X}" for m in dw_maps if m in map_slots})
        if sl == 6 and tid in (0x036, 0x17D, 0x20F):
            req_slots["6"] = ["0x3F"]
        elif sheets:
            req_slots[str(sl)] = sheets

    forbidden: list[str] = []
    if tid in (0x036, 0x17D, 0x20F):
        forbidden = ["0xF8"]

    interactive_kind, custom_label, pal_role = INTERACTIVE_NAMES.get(
        tid, ("none", "", f"bg_pal{quads[0]['pal']}")
    )
    if not custom_label:
        prefix = {
            "ground_paths": "Ground",
            "cliffs_ledges_caves": "Cliff",
            "water_streams_falls": "Water",
            "bridges_walkable": "Bridge",
            "bridges_minish": "MINISH",
            "canopy_trees": "Canopy",
            "stumps_plain": "Stump",
            "stumps_portal": "PORTAL",
            "village_windmill": "Village",
            "biomes_regional": sub.title(),
            "props_interactable": "Prop",
            "secrets_tells": "Secret",
        }.get(cat, "Abyss")
        warn = " [MIX-$65!]" if (has_65 and not all_65) else ""
        custom_label = f"{prefix}: 0x{tid:03X} ({sub}){warn}"

    # Determine dominant art_source sheet
    first_slot = slots[0] if slots else 0
    first_sheets = req_slots.get(str(first_slot), ["0x42"])
    art_source = f"rom_sheet_{first_sheets[0]}"
    if "0xF3" in first_sheets:
        art_source = "Data/graphics/girl_maku/girl_maku_body_gF3.txt"
    elif "0xF7" in first_sheets:
        art_source = "Data/graphics/abyss_windmill/gF7.txt"
    elif "0xF8" in first_sheets:
        art_source = "Data/graphics/abyss_windmill/gF8.txt"

    return {
        "category": cat,
        "subcategory": sub,
        "name": f"abyss_{sub}_{tid:03x}",
        "yaze_label": custom_label,
        "walkable_gbc_link": bool(all_walk or (has_64 and all(t in (0x00, 0x64) for t in tts))),
        "walkable_minish_only": bool(all_65),
        "mixed_65_hazard": bool(has_65 and not all_65),
        "portal_flag": bool(has_64),
        "interactive_kind": interactive_kind,
        "required_gfx_slots": req_slots,
        "forbidden_sheets": forbidden,
        "palette_role": pal_role,
        "art_source": art_source,
        "donor_provenance": "existing_abyss_gbc",
        "pinned": bool(pin_info is not None),
        "pin_sources": sorted(pin_info["users"]) if pin_info else [],
    }


def _lz2_compress_ow(raw: bytes) -> bytes:
    """Overworld Map32 LZ2 compressor matching $00:E878 (big-endian cmd 4 offset)."""
    n = len(raw)
    out = bytearray()
    raw_buf = bytearray()

    def flush_raw() -> None:
        idx = 0
        while idx < len(raw_buf):
            chunk = raw_buf[idx : idx + 32]
            out.append(len(chunk) - 1)
            out.extend(chunk)
            idx += 32
        raw_buf.clear()

    i = 0
    while i < n:
        run = 1
        while i + run < n and raw[i + run] == raw[i] and run < 32:
            run += 1
        if run >= 3:
            flush_raw()
            out.append((1 << 5) | (run - 1))
            out.append(raw[i])
            i += run
            continue

        if i + 3 < n and raw[i] != raw[i + 1]:
            pair_len = 2
            while i + pair_len < n and raw[i + pair_len] == raw[i + (pair_len & 1)] and pair_len < 32:
                pair_len += 1
            if pair_len >= 4:
                flush_raw()
                out.append((2 << 5) | (pair_len - 1))
                out.append(raw[i])
                out.append(raw[i + 1])
                i += pair_len
                continue

        inc_len = 1
        while i + inc_len < n and raw[i + inc_len] == ((raw[i] + inc_len) & 0xFF) and inc_len < 32:
            inc_len += 1
        if inc_len >= 3:
            flush_raw()
            out.append((3 << 5) | (inc_len - 1))
            out.append(raw[i])
            i += inc_len
            continue

        best_off, best_len = 0, 0
        if i >= 4:
            max_l = min(32, n - i)
            for off in range(0, i):
                l = 0
                while l < max_l and raw[off + l] == raw[i + l]:
                    l += 1
                if l > best_len:
                    best_off, best_len = off, l
                    if best_len == 32:
                        break
        if best_len >= 4:
            flush_raw()
            out.append((4 << 5) | (best_len - 1))
            out.append((best_off >> 8) & 0xFF)
            out.append(best_off & 0xFF)
            i += best_len
            continue

        raw_buf.append(raw[i])
        i += 1
        if len(raw_buf) == 32:
            flush_raw()

    flush_raw()
    out.append(0xFF)
    return bytes(out)


def _lz2_stream_len(data: bytes, start: int) -> int:
    pos = start
    while pos < len(data):
        hdr = data[pos]
        if hdr == 0xFF:
            return (pos - start) + 1
        pos += 1
        cmd = (hdr >> 5) & 7
        length = (hdr & 0x1F) + 1
        if cmd == 7:
            cmd = (hdr >> 2) & 7
            length = (((hdr & 3) << 8) | data[pos]) + 1
            pos += 1
        if cmd == 0:
            pos += length
        elif cmd in (1, 3):
            pos += 1
        elif cmd in (2, 4):
            pos += 2
        else:
            raise ValueError(f"Invalid LZ2 cmd {cmd} at 0x{pos:X}")
    raise ValueError("Unterminated LZ2 stream")


def _set_map32_entry(rom: bytearray, t32: int, quads: tuple[int, int, int, int]) -> None:
    exp32 = len(rom) >= 0x200000 and rom[ctp.MAP32_EXP_FLAG_PC] != 0x04
    addrs = ctp.MAP32_EXPANDED_PCS if exp32 else ctp.MAP32_VANILLA_PCS
    g, s = divmod(t32, 4)
    for qi, val in enumerate(quads):
        p = addrs[qi] + g * 6
        rom[p + s] = val & 0xFF
        hi_nibble = (val >> 8) & 0x0F
        if s == 0:
            rom[p + 4] = (rom[p + 4] & 0x0F) | (hi_nibble << 4)
        elif s == 1:
            rom[p + 4] = (rom[p + 4] & 0xF0) | hi_nibble
        elif s == 2:
            rom[p + 5] = (rom[p + 5] & 0x0F) | (hi_nibble << 4)
        else:
            rom[p + 5] = (rom[p + 5] & 0xF0) | hi_nibble


def _pc_to_snes(pc: int) -> int:
    return ((pc // 0x8000) << 16) | (0x8000 + (pc % 0x8000))


def _write_u24(rom: bytearray, pc: int, snes: int) -> None:
    rom[pc] = snes & 0xFF
    rom[pc + 1] = (snes >> 8) & 0xFF
    rom[pc + 2] = (snes >> 16) & 0xFF


def _native_dir_info(rom: bytes) -> dict[str, Any] | None:
    """Return OOSOW192 native directory pointer/pool geometry if present."""
    dpc = lnl.DIRECTORY_PC
    if len(rom) < dpc + lnl.DIRECTORY_SIZE or rom[dpc : dpc + 8] != lnl.MAGIC:
        return None
    cap, bank, entries = lnl.read_native_directory(rom, experimental_page_tile16=True)
    if 20 not in entries or 21 not in entries:
        return None
    pools: list[tuple[int, int, int]] = []
    for eid in (210, 211, 212, 213):
        if eid in entries:
            snes, rows = entries[eid]
            p = lnl.pc(snes)
            pools.append((eid, p, p + rows))
    return {
        "capacity": cap,
        "bank": bank,
        "hi_pc": lnl.pc(entries[20][0]),
        "lo_pc": lnl.pc(entries[21][0]),
        "writable_pools": pools,
    }


def _map_ptr_bases(
    rom: bytes,
    area_id: int,
    native_tables: dict[str, int],
    native_dir: dict[str, Any] | None = None,
) -> tuple[int, int]:
    if native_dir is not None:
        return native_dir["hi_pc"], native_dir["lo_pc"]
    if area_id >= 0xA0 and "map32_high" in native_tables and "map32_low" in native_tables:
        return native_tables["map32_high"], native_tables["map32_low"]
    if len(rom) > 0x142640 + area_id * 3 + 2 and rom[0x1423FF] == 0xEA:
        return 0x142400, 0x142640
    return ctp.MAP32_PTR_HI_PC, ctp.MAP32_PTR_LO_PC


def _write_map_ptr(
    rom: bytearray,
    area_id: int,
    is_low: bool,
    snes: int,
    native_tables: dict[str, int],
    native_dir: dict[str, Any] | None,
) -> None:
    """Update map32 stream pointer in native directory AND keep vanilla mirror synced for < $A0."""
    hb, lb = _map_ptr_bases(bytes(rom), area_id, native_tables, native_dir)
    _write_u24(rom, (lb if is_low else hb) + area_id * 3, snes)
    if native_dir is not None and area_id < 0xA0:
        mirror_base = ctp.MAP32_PTR_LO_PC if is_low else ctp.MAP32_PTR_HI_PC
        _write_u24(rom, mirror_base + area_id * 3, snes)


def _find_pool_cursors(
    rom: bytes,
    capacity: int,
    native_tables: dict[str, int],
    native_dir: dict[str, Any] | None,
) -> list[list[int]]:
    """Return mutable [cursor, end, fastrom_or_mask] allocator slots for overflow LZ2 streams."""
    if native_dir is not None and native_dir["writable_pools"]:
        # Compute high-water mark inside each writable pool bank (210..213)
        pool_hi: dict[int, int] = {start: start for _, start, _ in native_dir["writable_pools"]}
        for m in range(capacity):
            hb, lb = _map_ptr_bases(rom, m, native_tables, native_dir)
            for base in (hb, lb):
                snes = ctp.read_u24(rom, base + m * 3)
                if snes == 0:
                    continue
                pc = ctp.snes_to_pc(snes)
                for _, start, end in native_dir["writable_pools"]:
                    if start <= pc < end:
                        s_end = pc + _lz2_stream_len(rom, pc)
                        if s_end > pool_hi[start]:
                            pool_hi[start] = s_end
                        break
        # Order pools by most remaining space first (typically $4B / $4A)
        slots = [
            [pool_hi[start], end, 0x800000]
            for _, start, end in native_dir["writable_pools"]
        ]
        slots.sort(key=lambda s: -(s[1] - s[0]))
        return slots

    # Legacy non-OOSOW192 fallback: Bank $26 (PC 0x130000..0x137FFF)
    hi_end = 0x130000
    for m in range(capacity):
        hb, lb = _map_ptr_bases(rom, m, native_tables, None)
        for base in (hb, lb):
            snes = ctp.read_u24(rom, base + m * 3)
            if snes == 0:
                continue
            pc = ctp.snes_to_pc(snes)
            if 0x130000 <= pc < 0x138000:
                end = pc + _lz2_stream_len(rom, pc)
                if end > hi_end:
                    hi_end = end
    return [[hi_end, 0x138000, 0x000000]]


def apply_tile16_remap_to_maps(
    rom: bytearray,
    target_maps: set[int],
    mapping: dict[int, int],
) -> dict[str, Any]:
    """Remap Tile16 references on target_maps cleanly via Map32 dictionary + LZ2 planes."""
    capacity, native_tables = ctp._native_table_addresses(bytes(rom))
    native_dir = _native_dir_info(bytes(rom))
    map32 = ctp.decode_map32_table(bytes(rom))

    # Decode all maps and find which Map32 IDs are referenced by UNMODIFIED maps
    unmod_t32_used: set[int] = set()
    mod_grids: dict[int, list[list[int]]] = {}
    cells_changed = 0
    maps_changed: list[int] = []

    for m in range(capacity):
        hb, lb = _map_ptr_bases(bytes(rom), m, native_tables, native_dir)
        p_hi = ctp.read_u24(bytes(rom), hb + m * 3)
        p_lo = ctp.read_u24(bytes(rom), lb + m * 3)
        if p_hi == 0 or p_lo == 0:
            continue
        hi = ctp.lz2_decompress_ow(bytes(rom), ctp.snes_to_pc(p_hi), 256)
        lo = ctp.lz2_decompress_ow(bytes(rom), ctp.snes_to_pc(p_lo), 256)
        if m not in target_maps:
            for idx in range(min(256, len(hi), len(lo))):
                unmod_t32_used.add((hi[idx] << 8) | lo[idx])
        else:
            grid = [[0] * 32 for _ in range(32)]
            changed_here = 0
            for idx in range(min(256, len(hi), len(lo))):
                t32 = (hi[idx] << 8) | lo[idx]
                tl, tr, bl, br = map32[t32] if t32 < len(map32) else (0, 0, 0, 0)
                x, y = (idx & 15) * 2, (idx >> 4) * 2
                for dy, dx, val in ((0, 0, tl), (0, 1, tr), (1, 0, bl), (1, 1, br)):
                    nv = mapping.get(val, val)
                    if nv != val:
                        changed_here += 1
                    grid[y + dy][x + dx] = nv
            if changed_here > 0:
                mod_grids[m] = grid
                cells_changed += changed_here
                maps_changed.append(m)
            else:
                for idx in range(min(256, len(hi), len(lo))):
                    unmod_t32_used.add((hi[idx] << 8) | lo[idx])

    if not mod_grids:
        return {"maps_changed": [], "cells_changed": 0, "new_map32_allocated": 0, "overflow_bytes_used": 0}

    # Preserve all unmodified Map32 entries; reuse matching entries or allocate from freed slots
    quad_to_t32: dict[tuple[int, int, int, int], int] = {}
    for t32 in sorted(unmod_t32_used):
        if t32 < len(map32):
            quad_to_t32.setdefault(map32[t32], t32)
    free_t32 = [t32 for t32 in range(len(map32)) if t32 not in unmod_t32_used]
    # Prefer existing exact match even if it was only on modified maps, before consuming a fresh slot
    mod_existing: dict[tuple[int, int, int, int], int] = {}
    for t32 in free_t32:
        mod_existing.setdefault(map32[t32], t32)

    allocated_new = 0
    free_pool = set(free_t32)
    # Build t32 planes per modified map
    map_planes: dict[int, tuple[bytes, bytes]] = {}
    for m in sorted(mod_grids.keys()):
        grid = mod_grids[m]
        hi_raw = bytearray(256)
        lo_raw = bytearray(256)
        for idx in range(256):
            x, y = (idx & 15) * 2, (idx >> 4) * 2
            q = (grid[y][x], grid[y][x + 1], grid[y + 1][x], grid[y + 1][x + 1])
            t32 = quad_to_t32.get(q)
            if t32 is None:
                cand = mod_existing.get(q)
                if cand is not None and cand in free_pool:
                    t32 = cand
                    free_pool.remove(t32)
                    quad_to_t32[q] = t32
                else:
                    if not free_pool:
                        raise RuntimeError("Out of expanded Map32 dictionary slots!")
                    t32 = min(free_pool)
                    free_pool.remove(t32)
                    _set_map32_entry(rom, t32, q)
                    quad_to_t32[q] = t32
                    allocated_new += 1
            hi_raw[idx] = (t32 >> 8) & 0xFF
            lo_raw[idx] = t32 & 0xFF
        map_planes[m] = (_lz2_compress_ow(bytes(hi_raw)), _lz2_compress_ow(bytes(lo_raw)))

    # Write compressed planes: in-place if <= original stream length (inside writable pool),
    # else allocate sequentially inside writable pools ($4B/$4A on OOSOW192, $26 on legacy)
    pool_slots = _find_pool_cursors(bytes(rom), capacity, native_tables, native_dir)
    overflow_bytes = 0
    for m, (hi_lz, lo_lz) in map_planes.items():
        hb, lb = _map_ptr_bases(bytes(rom), m, native_tables, native_dir)
        for is_low, base, payload in ((False, hb, hi_lz), (True, lb, lo_lz)):
            old_snes = ctp.read_u24(bytes(rom), base + m * 3)
            old_pc = ctp.snes_to_pc(old_snes)
            old_len = _lz2_stream_len(bytes(rom), old_pc)
            in_writable = (
                native_dir is None
                or any(start <= old_pc < end for _, start, end in native_dir["writable_pools"])
            )
            if in_writable and len(payload) <= old_len:
                rom[old_pc : old_pc + len(payload)] = payload
            else:
                placed = False
                for slot in pool_slots:
                    if slot[0] + len(payload) <= slot[1]:
                        dest_pc = slot[0]
                        rom[dest_pc : dest_pc + len(payload)] = payload
                        new_snes = _pc_to_snes(dest_pc) | slot[2]
                        _write_map_ptr(rom, m, is_low, new_snes, native_tables, native_dir)
                        slot[0] += len(payload)
                        overflow_bytes += len(payload)
                        placed = True
                        break
                if not placed:
                    raise RuntimeError(
                        f"Writable terrain pools exhausted (needed {len(payload)} bytes for map 0x{m:02X})"
                    )

    return {
        "maps_changed": [f"0x{m:02X}" for m in maps_changed],
        "cells_changed": cells_changed,
        "new_map32_allocated": allocated_new,
        "overflow_bytes_used": overflow_bytes,
    }


def build_catalog_payload(rom: bytes) -> dict[str, Any]:
    oost = read_oost_header(rom)
    capacity, usage = ctp.decode_all_maps_usage(rom)
    pins = ctp.collect_all_pins(rom, ROOT)
    map_slots = read_abyss_map_slots(rom)

    dw_ids = sorted(tid for tid, rec in usage.items() if rec["dw"] > 0)
    # Assign deterministic proposed_clean_id per category range
    cat_cursors = {c["id"]: int(c["range_start"], 16) for c in CLEAN_SHEET_CATEGORIES}
    cat_limits = {c["id"]: int(c["range_end"], 16) for c in CLEAN_SHEET_CATEGORIES}

    # Reserve clean-sheet slots 0x300/0x301 for walkable bridges & 0x480 for plain stump
    cat_cursors["bridges_walkable"] = 0x302
    cat_cursors["stumps_plain"] = 0x481

    tiles: list[dict[str, Any]] = []
    for tid in dw_ids:
        rec = usage[tid]
        dw_maps = {m for m in rec["maps"] if 0x40 <= m < 0x80}
        quads = decode_tile16_quads(rom, tid, world=1, oost=oost)
        meta = classify_abyss_tile16(tid, quads, dw_maps, map_slots, pins.get(tid))
        cid = meta["category"]
        prop_id = cat_cursors[cid]
        if prop_id > cat_limits[cid]:
            # Overflow gracefully into regional biomes or open 0x900+
            prop_id = cat_cursors["biomes_regional"]
            cat_cursors["biomes_regional"] += 1
        else:
            cat_cursors[cid] += 1

        tiles.append({
            "tile16_id": f"0x{tid:03X}",
            "proposed_clean_id": f"0x{prop_id:03X}",
            "category": meta["category"],
            "subcategory": meta["subcategory"],
            "name": meta["name"],
            "yaze_label": meta["yaze_label"],
            "tile8_quads": [
                {
                    "chr": q["chr"],
                    "pal": q["pal"],
                    "prio": q["prio"],
                    "hflip": q["hflip"],
                    "vflip": q["vflip"],
                }
                for q in quads
            ],
            "tile_types_4quads": [q["tt_hex"] for q in quads],
            "walkable_gbc_link": meta["walkable_gbc_link"],
            "walkable_minish_only": meta["walkable_minish_only"],
            "mixed_65_hazard": meta["mixed_65_hazard"],
            "portal_flag": meta["portal_flag"],
            "interactive_kind": meta["interactive_kind"],
            "required_gfx_slots": meta["required_gfx_slots"],
            "forbidden_sheets": meta["forbidden_sheets"],
            "palette_role": meta["palette_role"],
            "art_source": meta["art_source"],
            "donor_provenance": meta["donor_provenance"],
            "pinned": meta["pinned"],
            "pin_sources": meta["pin_sources"],
            "world_scope": "abyss_world1",
            "dw_usage_count": rec["dw"],
            "dw_maps_count": len(dw_maps),
            "shared_with_other_worlds": bool(rec["lw"] > 0 or rec["sw_base"] > 0 or rec["sw_tail"] > 0),
            "migrated_from_legacy_ids": [f"0x{tid:03X}"],
        })

    return {
        "schema_version": 1,
        "world_scope": "abyss_world1",
        "oost_meta_snes": "$0FFF10",
        "tile16_bank_snes": "$64C000+$67C000",
        "tile16_bank_lo_snes": "$64C000",
        "tile16_bank_hi_snes": "$67C000",
        "tile16_bank_pc": "0x324000+0x33C000",
        "tile16_bank_lo_pc": "0x324000",
        "tile16_bank_hi_pc": "0x33C000",
        "source_rom_sha256": hashlib.sha256(rom).hexdigest(),
        "oost_world1_active": oost["world1_active"],
        "locked_gfx_invariants": {
            "slot_0_default": "0x42",
            "slot_0_exceptions": {"0x5A": "0xF3"},
            "slot_1_locked": "0x43",
            "slot_2_locked": "0x44",
            "slot_6_default": "0x3F",
            "slot_6_exceptions": {
                f"0x{m:02X}": f"0x{slots[6]:02X}" for m, slots in map_slots.items()
                if slots[6] != 0x3F
            },
            "slot_7_default": "0x59",
            "portal_64_only_chr": "0x01D",
            "portal_64_allowed_band": ["0x4C0", "0x4FF"],
            "minish_65_allowed_band": ["0x380", "0x3FF"],
        },
        "categories": CLEAN_SHEET_CATEGORIES,
        "summary": {
            "total_abyss_tile16s": len(tiles),
            "abyss_only_unpinned": sum(1 for t in tiles if not t["shared_with_other_worlds"] and not t["pinned"]),
            "abyss_only_pinned": sum(1 for t in tiles if not t["shared_with_other_worlds"] and t["pinned"]),
            "shared_with_other_worlds": sum(1 for t in tiles if t["shared_with_other_worlds"]),
            "full_65_hazards": sum(1 for t in tiles if t["walkable_minish_only"]),
            "mixed_65_hazards": sum(1 for t in tiles if t["mixed_65_hazard"]),
            "portal_64_tiles": sum(1 for t in tiles if t["portal_flag"]),
        },
        "tiles": tiles,
    }


def cmd_stats(args: argparse.Namespace) -> int:
    rom = args.rom.read_bytes()
    oost = read_oost_header(rom)
    capacity, usage = ctp.decode_all_maps_usage(rom)
    pins = ctp.collect_all_pins(rom, ROOT)
    map_slots = read_abyss_map_slots(rom)
    target_maps = parse_scope_maps(args.maps if args.maps else args.world, capacity)

    # Recompute exact counts inside target_maps
    map32 = ctp.decode_map32_table(rom)
    _, nt = ctp._native_table_addresses(rom)
    scoped_counts: Counter[int] = Counter()
    scoped_maps: dict[int, set[int]] = defaultdict(set)
    for m in sorted(target_maps):
        grid = ctp.decode_map16_grid(rom, m, map32, nt)
        for row in grid:
            for tid in row:
                scoped_counts[tid] += 1
                scoped_maps[tid].add(m)

    rows = []
    world_hint = 1 if target_maps.issubset(set(range(0x40, 0x80))) else 0
    for tid, cnt in scoped_counts.items():
        rec = usage[tid]
        dw_maps = {m for m in rec["maps"] if 0x40 <= m < 0x80}
        quads = decode_tile16_quads(rom, tid, world=world_hint, oost=oost)
        meta = classify_abyss_tile16(tid, quads, dw_maps, map_slots, pins.get(tid))
        shared = bool(rec["lw"] > 0 or rec["sw_base"] > 0 or rec["sw_tail"] > 0)
        is_hazard = meta["walkable_minish_only"] or meta["mixed_65_hazard"] or meta["portal_flag"]

        if args.category and meta["category"] != args.category:
            continue
        if args.hazards_only and not is_hazard:
            continue
        if args.pinned_only and not meta["pinned"]:
            continue
        if args.abyss_only and (rec["dw"] == 0 or shared):
            continue
        if args.shared_only and not (rec["dw"] > 0 and shared):
            continue

        rows.append({
            "tile16_id": f"0x{tid:03X}",
            "tid": tid,
            "scoped_cells": cnt,
            "scoped_maps": len(scoped_maps[tid]),
            "lw_cells": rec["lw"],
            "dw_cells": rec["dw"],
            "sw_cells": rec["sw_base"] + rec["sw_tail"],
            "category": meta["category"],
            "yaze_label": meta["yaze_label"],
            "tile_types": [q["tt_hex"] for q in quads],
            "hazard": (
                "PORTAL_$64" if meta["portal_flag"]
                else ("MINISH_$65" if meta["walkable_minish_only"]
                      else ("MIXED_$65" if meta["mixed_65_hazard"] else ""))
            ),
            "pinned": meta["pinned"],
        })

    if args.sort == "freq-desc":
        rows.sort(key=lambda r: (-r["scoped_cells"], r["tid"]))
    elif args.sort == "freq-asc":
        rows.sort(key=lambda r: (r["scoped_cells"], r["tid"]))
    else:
        rows.sort(key=lambda r: r["tid"])

    shown = rows[: args.top] if args.top > 0 else rows
    if args.json:
        print(json.dumps({"oost": oost, "matched": len(rows), "rows": shown}, indent=2))
        return 0

    print(
        f"[*] ROM {args.rom.name} | OOST present={oost['present']} active={oost['world1_active']} "
        f"| scope={args.maps or args.world} ({len(target_maps)} maps) | matched={len(rows)} Tile16s"
    )
    print(f"  {'ID':6s} {'Cells':>6s} {'Maps':>4s} {'DW':>5s} {'LW':>5s} {'SW':>5s} {'Pin':3s} {'Hazard':10s} {'Category':20s} Label")
    for r in shown:
        print(
            f"  {r['tile16_id']:6s} {r['scoped_cells']:6d} {r['scoped_maps']:4d} "
            f"{r['dw_cells']:5d} {r['lw_cells']:5d} {r['sw_cells']:5d} "
            f"{'YES' if r['pinned'] else 'no ':3s} {r['hazard']:10s} {r['category']:20s} {r['yaze_label']}"
        )
    return 0


def cmd_unused(args: argparse.Namespace) -> int:
    rom = args.rom.read_bytes()
    oost = read_oost_header(rom)
    if oost["world1_active"] or oost["world2_active"]:
        # The compiled Oracle readers address these physical half-banks.
        if (oost["version"] != OOST_VERSION or oost["tile16_count"] != 4096 or
                oost["world_count"] != 3 or oost["world0_pc"] != ctp.tile16_table_pc(rom)):
            raise ValueError("Unsupported active OOST layout for the Oracle bank readers")
        expected_flags = 0
        if oost["world1_active"]:
            expected_flags |= OOST_FLAG_WORLD1_ACTIVE | OOST_FLAG_WORLD1_SPLIT
            if (oost["world1_lo_pc"] != snes_to_pc(OOST_WORLD1_LO_SNES) or
                    oost["world1_hi_pc"] != snes_to_pc(OOST_WORLD1_HI_SNES) or
                    oost["world1_hi_pc"] + 0x4000 > len(rom)):
                raise ValueError("Unsupported active OOST World-1 layout for the Oracle bank readers")
        elif oost["world1_split_16k"]:
            expected_flags |= OOST_FLAG_WORLD1_SPLIT
        if oost["world2_active"]:
            expected_flags |= OOST_FLAG_WORLD2_ACTIVE | OOST_FLAG_WORLD2_SPLIT
            if (oost["world2_lo_pc"] != snes_to_pc(OOST_WORLD2_LO_SNES) or
                    oost["world2_hi_pc"] != snes_to_pc(OOST_WORLD2_HI_SNES) or
                    oost["world2_hi_pc"] + 0x4000 > len(rom)):
                raise ValueError("Unsupported active OOST World-2 layout for the Oracle bank readers")
        if oost["flags"] != expected_flags:
            raise ValueError("Unsupported active OOST flags for the Oracle bank readers")
    capacity, usage = ctp.decode_all_maps_usage(rom)
    # Ask the same scanner used by the editor tooling for ASM constants,
    # overlays and source presets. These can be live without a map placement.
    source = args.asm_root.resolve()
    command = [args.z3ed, "overworld-tile-catalog", f"--rom={args.rom}",
               f"--asm-root={source}", "--experimental-page-tile16",
               "--top=8192", "--format=json"]
    presets = {source / "Overworld/shape_presets.json"}
    if args.project:
        command.append(f"--project-context={args.project}")
        config = configparser.ConfigParser(interpolation=None)
        with args.project.open() as project_file:
            config.read_file(project_file)
        path = config.get("files", "overworld_shape_presets", fallback="")
        if path:
            presets.add((args.project.parent / path).resolve())
    # Formations may be saved before any map uses their tiles. The catalog
    # needs --presets explicitly even when it also receives a project.
    protected = set(ctp.collect_all_pins(rom, source)) | set(INTERACTIVE_NAMES)
    for name in ("tile16_pins.json", "overlay_tile16_pins.json"):
        ledger = json.loads((source / "Data" / name).read_text())
        protected.update(int(key, 16) for key in ledger["tile16"])
    scanned_presets = set()
    for path in sorted(presets):
        data = path.read_bytes()
        if data in scanned_presets:
            continue
        scanned_presets.add(data)
        output = subprocess.check_output([*command, f"--presets={path}"])
        catalog = json.loads(output)["Overworld Tile Abstraction Catalog"]
        rows = catalog["tile16"]
        if (catalog["screens_scanned"] != capacity or
                not catalog["overlay_streams_available"] or
                not catalog["asm_files_scanned"] or
                len(rows) != catalog["global_tile16_count"] + catalog["page_tile16_row_count"] or
                {int(row["tile16"], 16) for row in rows} != set(range(4096)) or
                {f["id"] for f in catalog.get("formations", [])}
                != {f["id"] for f in json.loads(data)["presets"]}):
            raise ValueError(f"Tile16 catalog is incomplete for {path}")
        protected.update(int(row["tile16"], 16) for row in rows
                         if row["asm_pinned"] or row.get("overlay_users") or row["preset_refs"])
    if not ((oost["world1_active"] and args.world == "dw") or
            (oost["world2_active"] and args.world == "lw")):
        directory = lnl.read_native_directory(rom, experimental_page_tile16=True)
        if directory and 413 in directory[2]:
            address, count = directory[2][413]
            begin = snes_to_pc(address)
            overrides = lnl.decode_page_tile16(rom[begin:begin + count * 12], capacity)
            protected.update(tid for _, tid in overrides)
    if args.rom.read_bytes() != rom:
        raise ValueError("Source ROM changed during the allocation census")
    if oost["world1_active"] and args.world == "dw":
        placed = {tid for tid, rec in usage.items() if rec["dw"]}
        mode = "world1_dedicated_bank"
    elif oost["world2_active"] and args.world == "sw":
        placed = {tid for tid, rec in usage.items() if rec["sw_base"] or rec["sw_tail"]}
        mode = "world2_dedicated_bank"
    elif oost["world1_active"] and oost["world2_active"] and args.world == "lw":
        placed = {tid for tid, rec in usage.items() if rec["lw"]}
        mode = "world0_dedicated_bank"
    elif oost["world1_active"] and args.world in ("lw", "sw"):
        placed = {tid for tid, rec in usage.items()
                  if rec["lw"] or rec["sw_base"] or rec["sw_tail"]}
        mode = "shared_light_and_special_worlds"
    elif oost["world2_active"] and args.world in ("lw", "dw"):
        placed = {tid for tid, rec in usage.items() if rec["lw"] or rec["dw"]}
        mode = "shared_light_and_abyss_worlds"
    else:
        placed = set(usage)
        mode = "shared_3d8000_global_free" if args.world in ("dw", "sw") else "global_all_192_maps"
    occupied = placed | protected
    free_ids = [t for t in range(0x1000) if t not in occupied]
    runs = []
    i = 0
    while i < len(free_ids):
        s = free_ids[i]
        j = i
        while j + 1 < len(free_ids) and free_ids[j + 1] == free_ids[j] + 1:
            j += 1
        ln = j - i + 1
        if ln >= args.min_run:
            runs.append({"start": f"0x{s:03X}", "end": f"0x{free_ids[j]:03X}", "length": ln})
        i = j + 1
    runs.sort(key=lambda r: (-r["length"], int(r["start"], 16)))

    payload = {
        "mode": mode,
        "oost_world1_active": oost["world1_active"],
        "oost_world2_active": oost["world2_active"],
        "total_free": len(free_ids),
        "free_ids": [f"0x{tid:03X}" for tid in free_ids],
        "source_rom_sha256": hashlib.sha256(rom).hexdigest(),
        "min_run": args.min_run,
        "run_count": len(runs),
        "runs": runs[:40],
    }
    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    print(f"[*] Unused Tile16s ({mode}): {len(free_ids)} free slots, {len(runs)} runs >= {args.min_run}")
    for r in runs[:25]:
        print(f"    {r['start']}..{r['end']}  (len={r['length']})")
    return 0


def cmd_swap(args: argparse.Namespace) -> int:
    rom = bytearray(args.rom.read_bytes())
    oost = read_oost_header(bytes(rom))
    a = parse_hex_id(args.a)
    b = parse_hex_id(args.b)
    if not (0 <= a < 0x1000 and 0 <= b < 0x1000) or a == b:
        raise SystemExit("Invalid swap IDs (must be distinct in 0x000..0xFFF)")

    capacity, usage = ctp.decode_all_maps_usage(bytes(rom))
    pins = ctp.collect_all_pins(bytes(rom), ROOT)
    target_maps = parse_scope_maps(args.scope, capacity)
    if oost["world1_active"] and target_maps.issubset(set(range(0x40, 0x80))):
        world_hint = 1
    elif oost["world2_active"] and target_maps.issubset(set(range(0x80, capacity))):
        world_hint = 2
    else:
        world_hint = 0

    pin_warnings = []
    for tid in (a, b):
        if tid in pins:
            pin_warnings.append({"tid": f"0x{tid:03X}", "users": sorted(pins[tid]["users"])})
    if pin_warnings and not args.force_pinned:
        msg = f"BLOCKED: ASM-pinned Tile16 involved in swap: {pin_warnings}. Pass --force-pinned to override."
        if args.json:
            print(json.dumps({"ok": False, "error": msg, "pin_warnings": pin_warnings}, indent=2))
        else:
            print(msg, file=sys.stderr)
        return 2

    def_a = read_tile16_bytes(bytes(rom), a, world=world_hint, oost=oost)
    def_b = read_tile16_bytes(bytes(rom), b, world=world_hint, oost=oost)

    remap_info: dict[str, Any] = {"maps_changed": [], "cells_changed": 0, "new_map32_allocated": 0, "overflow_bytes_used": 0}
    if args.mode in ("both", "refs"):
        remap_info = apply_tile16_remap_to_maps(rom, target_maps, {a: b, b: a})
    if args.mode in ("both", "defs"):
        write_tile16_bytes(rom, a, def_b, world=world_hint, oost=oost)
        write_tile16_bytes(rom, b, def_a, world=world_hint, oost=oost)
    reseal_native_directory(rom)

    result = {
        "ok": True,
        "action": "swap",
        "dry_run": not args.write,
        "a": f"0x{a:03X}",
        "b": f"0x{b:03X}",
        "mode": args.mode,
        "scope": args.scope,
        "table_world": world_hint,
        "def_a_before": def_a.hex(),
        "def_b_before": def_b.hex(),
        "pin_warnings": pin_warnings,
        **remap_info,
    }
    if args.write:
        if not args.out:
            raise SystemExit("--write requires --out <path>")
        assert_safe_output_path(args.out)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(rom)
        result["output_rom"] = str(args.out)
        result["output_sha256"] = hashlib.sha256(rom).hexdigest()

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        tag = "WRITTEN" if args.write else "DRY-RUN"
        print(
            f"[{tag}] swap 0x{a:03X} <-> 0x{b:03X} (mode={args.mode}, scope={args.scope}): "
            f"{remap_info['cells_changed']} cells across {len(remap_info['maps_changed'])} maps"
        )
    return 0


def cmd_replace(args: argparse.Namespace) -> int:
    rom = bytearray(args.rom.read_bytes())
    oost = read_oost_header(bytes(rom))
    src = parse_hex_id(args.src)
    dst = parse_hex_id(args.dst)
    if not (0 <= src < 0x1000 and 0 <= dst < 0x1000) or src == dst:
        raise SystemExit("Invalid replace IDs (must be distinct in 0x000..0xFFF)")

    capacity, _ = ctp.decode_all_maps_usage(bytes(rom))
    target_maps = parse_scope_maps(args.scope, capacity)
    if oost["world1_active"] and target_maps.issubset(set(range(0x40, 0x80))):
        world_hint = 1
    elif oost["world2_active"] and target_maps.issubset(set(range(0x80, capacity))):
        world_hint = 2
    else:
        world_hint = 0

    dst_quads = decode_tile16_quads(bytes(rom), dst, world=world_hint, oost=oost)
    dst_tts = [q["tt"] for q in dst_quads]
    if (0x65 in dst_tts or 0x64 in dst_tts) and not args.allow_hazard:
        msg = f"BLOCKED: replacement target 0x{dst:03X} contains $64/$65 hazard ({[q['tt_hex'] for q in dst_quads]}). Pass --allow-hazard to override."
        if args.json:
            print(json.dumps({"ok": False, "error": msg}, indent=2))
        else:
            print(msg, file=sys.stderr)
        return 2

    remap_info = apply_tile16_remap_to_maps(rom, target_maps, {src: dst})
    reseal_native_directory(rom)
    result = {
        "ok": True,
        "action": "replace",
        "dry_run": not args.write,
        "from": f"0x{src:03X}",
        "to": f"0x{dst:03X}",
        "scope": args.scope,
        "dst_tile_types": [q["tt_hex"] for q in dst_quads],
        **remap_info,
    }
    if args.write:
        if not args.out:
            raise SystemExit("--write requires --out <path>")
        assert_safe_output_path(args.out)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(rom)
        result["output_rom"] = str(args.out)
        result["output_sha256"] = hashlib.sha256(rom).hexdigest()

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        tag = "WRITTEN" if args.write else "DRY-RUN"
        print(
            f"[{tag}] replace 0x{src:03X} -> 0x{dst:03X} (scope={args.scope}): "
            f"{remap_info['cells_changed']} cells across {len(remap_info['maps_changed'])} maps"
        )
    return 0


def cmd_export_catalog(args: argparse.Namespace) -> int:
    rom = args.rom.read_bytes()
    payload = build_catalog_payload(rom)
    out_path = args.out or DEFAULT_CATALOG_PATH
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"[+] Exported {payload['summary']['total_abyss_tile16s']} Abyss Tile16 records to {out_path}")
    print(f"    summary: {payload['summary']}")
    return 0


def cmd_migrate_world1(args: argparse.Namespace) -> int:
    orig_rom = args.rom.read_bytes()
    rom = bytearray(orig_rom)
    base_t16_pc = ctp.tile16_table_pc(orig_rom)
    lo_pc = snes_to_pc(OOST_WORLD1_LO_SNES)
    hi_pc = snes_to_pc(OOST_WORLD1_HI_SNES)

    # Verify target 16K half-banks are empty unless already active OOST
    existing_oost = read_oost_header(orig_rom)
    if existing_oost["world1_active"]:
        raise SystemExit("World 1 already has its own definitions; migrate an unsplit source")
    lo_nz = sum(1 for x in orig_rom[lo_pc : lo_pc + 0x4000] if x not in (0x00, 0xFF))
    hi_nz = sum(1 for x in orig_rom[hi_pc : hi_pc + 0x4000] if x not in (0x00, 0xFF))
    if lo_nz or hi_nz:
        raise SystemExit(
            f"ABORT: World-1 half-banks not empty before migration "
            f"(lo=0x{lo_pc:06X} nz={lo_nz}, hi=0x{hi_pc:06X} nz={hi_nz})"
        )

    write_oost_header(rom, active=True, split_16k=True)
    new_oost = read_oost_header(bytes(rom))
    remap_info: dict[str, Any] = {"maps_changed": [], "cells_changed": 0, "new_map32_allocated": 0, "overflow_bytes_used": 0}
    mapping: dict[int, int] = {}

    if args.layout == "copy":
        # Exact 1:1 mirror of $3D:8000 into $64:C000 (0x000..0x7FF) + $67:C000 (0x800..0xFFF)
        rom[lo_pc : lo_pc + 0x4000] = orig_rom[base_t16_pc : base_t16_pc + 0x4000]
        rom[hi_pc : hi_pc + 0x4000] = orig_rom[base_t16_pc + 0x4000 : base_t16_pc + 0x8000]
        populated = 4096
    else:
        # Clean-sheet layout: preserve ASM/Bank-$1B pinned IDs in-place (so zero ASM breaks)
        # and pack all unpinned Abyss Tile16s into their clean categorical proposed_clean_id bands!
        catalog = build_catalog_payload(orig_rom)
        rom[lo_pc : lo_pc + 0x4000] = b"\x00" * 0x4000
        rom[hi_pc : hi_pc + 0x4000] = b"\x00" * 0x4000
        used_targets: set[int] = set()
        # First pass: keep ASM-pinned Tile16s at their canonical IDs so Bank $1B & overlays keep working
        for entry in catalog["tiles"]:
            old_id = int(entry["tile16_id"], 16)
            if entry["pinned"]:
                mapping[old_id] = old_id
                used_targets.add(old_id)
                write_tile16_bytes(rom, old_id, read_tile16_bytes(orig_rom, old_id, world=0), world=1, oost=new_oost)
        # Second pass: assign clean-sheet categorical slots to all unpinned Abyss Tile16s
        cat_cursors = {c["id"]: int(c["range_start"], 16) for c in CLEAN_SHEET_CATEGORIES}
        for entry in catalog["tiles"]:
            old_id = int(entry["tile16_id"], 16)
            if old_id in mapping:
                continue
            cid = entry["category"]
            t = cat_cursors[cid]
            while t in used_targets:
                t += 1
            cat_cursors[cid] = t + 1
            mapping[old_id] = t
            used_targets.add(t)
            write_tile16_bytes(rom, t, read_tile16_bytes(orig_rom, old_id, world=0), world=1, oost=new_oost)
        populated = len(used_targets)
        remap_info = apply_tile16_remap_to_maps(rom, set(range(0x40, 0x80)), mapping)
        reseal_native_directory(rom)

    # Verify 100% Tile8 pixel-definition equivalence across all 65,536 Abyss cells!
    map32_old = ctp.decode_map32_table(orig_rom)
    _, nt_old = ctp._native_table_addresses(orig_rom)
    migrated = bytes(rom)
    map32_new = ctp.decode_map32_table(migrated)
    _, nt_new = ctp._native_table_addresses(migrated)
    mismatches = 0
    for m in range(0x40, 0x80):
        g_old = ctp.decode_map16_grid(orig_rom, m, map32_old, nt_old)
        g_new = ctp.decode_map16_grid(migrated, m, map32_new, nt_new)
        for y in range(32):
            for x in range(32):
                b_old = read_tile16_bytes(orig_rom, g_old[y][x], world=0)
                b_new = read_tile16_bytes(migrated, g_new[y][x], world=1, oost=new_oost)
                if b_old != b_new:
                    mismatches += 1
    if mismatches:
        raise RuntimeError(f"MIGRATION VERIFICATION FAILED: {mismatches} Tile8 mismatches across $40..$7F!")

    # Compute reclaimed $3D:8000 headroom
    _, new_usage = ctp.decode_all_maps_usage(migrated)
    pins = ctp.collect_all_pins(migrated, ROOT)
    w0_occupied = {t for t, r in new_usage.items() if r["lw"] > 0 or r["sw_base"] > 0 or r["sw_tail"] > 0} | set(pins.keys())
    w0_free_after = 4096 - len(w0_occupied)

    result = {
        "ok": True,
        "action": "migrate-world1",
        "dry_run": not args.write,
        "layout": args.layout,
        "oost": new_oost,
        "world1_populated_entries": populated,
        "tile8_equivalence_mismatches": mismatches,
        "shared_3d8000_free_after_reclaim": w0_free_after,
        **remap_info,
    }
    if args.write:
        if not args.out:
            raise SystemExit("--write requires --out <path>")
        assert_safe_output_path(args.out)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(rom)
        result["output_rom"] = str(args.out)
        result["output_sha256"] = hashlib.sha256(rom).hexdigest()

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        tag = "WRITTEN" if args.write else "DRY-RUN"
        print(
            f"[{tag}] migrate-world1 ({args.layout}): OOST flags=0x{new_oost['flags']:04X}, "
            f"populated={populated} entries, remapped={remap_info['cells_changed']} cells across "
            f"{len(remap_info['maps_changed'])} maps, 0/65536 Tile8 mismatches, "
            f"$3D:8000 free after reclaim={w0_free_after}"
        )
    return 0


def cmd_migrate_world2(args: argparse.Namespace) -> int:
    orig_rom = args.rom.read_bytes()
    rom = bytearray(orig_rom)
    base_t16_pc = ctp.tile16_table_pc(orig_rom)
    lo_pc = snes_to_pc(OOST_WORLD2_LO_SNES)
    hi_pc = snes_to_pc(OOST_WORLD2_HI_SNES)

    existing_oost = read_oost_header(orig_rom)
    if existing_oost["world2_active"]:
        raise SystemExit("World 2 already has its own definitions; migrate an unsplit source")
    lo_nz = sum(1 for x in orig_rom[lo_pc : lo_pc + 0x4000] if x not in (0x00, 0xFF))
    hi_nz = sum(1 for x in orig_rom[hi_pc : hi_pc + 0x4000] if x not in (0x00, 0xFF))
    if lo_nz or hi_nz:
        raise SystemExit(
            f"ABORT: World-2 half-banks not empty before migration "
            f"(lo=0x{lo_pc:06X} nz={lo_nz}, hi=0x{hi_pc:06X} nz={hi_nz})"
        )

    write_oost_header(
        rom,
        active=existing_oost["world1_active"],
        split_16k=existing_oost["world1_split_16k"] or True,
        world2_active=True,
        world2_split_16k=True,
    )
    new_oost = read_oost_header(bytes(rom))
    # Exact 1:1 mirror of $3D:8000 into $21:C000 (0x000..0x7FF) + $24:C000 (0x800..0xFFF)
    rom[lo_pc : lo_pc + 0x4000] = orig_rom[base_t16_pc : base_t16_pc + 0x4000]
    rom[hi_pc : hi_pc + 0x4000] = orig_rom[base_t16_pc + 0x4000 : base_t16_pc + 0x8000]

    # Verify 100% Tile8 pixel-definition equivalence across all Special Overworld cells ($80..capacity-1)
    capacity, _ = ctp.decode_all_maps_usage(orig_rom)
    map32_old = ctp.decode_map32_table(orig_rom)
    _, nt_old = ctp._native_table_addresses(orig_rom)
    migrated = bytes(rom)
    map32_new = ctp.decode_map32_table(migrated)
    _, nt_new = ctp._native_table_addresses(migrated)
    mismatches = 0
    cells_checked = 0
    for m in range(0x80, capacity):
        g_old = ctp.decode_map16_grid(orig_rom, m, map32_old, nt_old)
        g_new = ctp.decode_map16_grid(migrated, m, map32_new, nt_new)
        for y in range(32):
            for x in range(32):
                cells_checked += 1
                b_old = read_tile16_bytes(orig_rom, g_old[y][x], world=0)
                b_new = read_tile16_bytes(migrated, g_new[y][x], world=2, oost=new_oost)
                if b_old != b_new:
                    mismatches += 1
    if mismatches:
        raise RuntimeError(f"MIGRATION VERIFICATION FAILED: {mismatches} Tile8 mismatches across $80..0x{capacity - 1:02X}!")

    _, new_usage = ctp.decode_all_maps_usage(migrated)
    pins = ctp.collect_all_pins(migrated, ROOT)
    w0_occupied = {t for t, r in new_usage.items() if r["lw"] > 0} | set(pins.keys())
    w2_occupied = {t for t, r in new_usage.items() if r["sw_base"] > 0 or r["sw_tail"] > 0} | set(pins.keys())
    w0_free_after = 4096 - len(w0_occupied)
    w2_free_after = 4096 - len(w2_occupied)

    result = {
        "ok": True,
        "action": "migrate-world2",
        "dry_run": not args.write,
        "layout": args.layout,
        "oost": new_oost,
        "world2_populated_entries": 4096,
        "cells_checked": cells_checked,
        "tile8_equivalence_mismatches": mismatches,
        "world0_lw_free_after_reclaim": w0_free_after,
        "world2_sw_free_after_reclaim": w2_free_after,
    }
    if args.write:
        if not args.out:
            raise SystemExit("--write requires --out <path>")
        assert_safe_output_path(args.out)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(rom)
        result["output_rom"] = str(args.out)
        result["output_sha256"] = hashlib.sha256(rom).hexdigest()

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        tag = "WRITTEN" if args.write else "DRY-RUN"
        print(
            f"[{tag}] migrate-world2 ({args.layout}): OOST flags=0x{new_oost['flags']:04X}, "
            f"populated=4096 entries ($21:C000/$24:C000), 0/{cells_checked} Tile8 mismatches, "
            f"LW free={w0_free_after}, SW free={w2_free_after}"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_stats = sub.add_parser("stats", help="Tile16 frequency, category, hazard & pin inventory")
    p_stats.add_argument("--rom", required=True, type=Path)
    p_stats.add_argument("--world", default="dw", choices=("lw", "dw", "sw", "all"))
    p_stats.add_argument("--maps", default=None, help="Optional map filter e.g. 0x58,0x63 or 0x50-0x52")
    p_stats.add_argument("--category", default=None)
    p_stats.add_argument("--sort", default="freq-desc", choices=("freq-desc", "freq-asc", "id"))
    p_stats.add_argument("--top", type=int, default=30)
    p_stats.add_argument("--hazards-only", action="store_true")
    p_stats.add_argument("--pinned-only", action="store_true")
    p_stats.add_argument("--abyss-only", action="store_true")
    p_stats.add_argument("--shared-only", action="store_true")
    p_stats.add_argument("--json", action="store_true")

    p_unused = sub.add_parser("unused", help="List unused Tile16 slots & contiguous free runs")
    p_unused.add_argument("--rom", required=True, type=Path)
    p_unused.add_argument("--world", default="dw", choices=("lw", "dw", "sw", "all"))
    p_unused.add_argument("--asm-root", type=Path, default=ROOT)
    p_unused.add_argument("--z3ed", default="z3ed", help="Matching z3ed executable")
    p_unused.add_argument("--project", type=Path, help="Yaze project for this ROM")
    p_unused.add_argument("--min-run", type=int, default=4)
    p_unused.add_argument("--json", action="store_true")

    p_swap = sub.add_parser("swap", help="Safely swap Tile16 A <-> B (defs, refs, or both)")
    p_swap.add_argument("--rom", required=True, type=Path)
    p_swap.add_argument("--a", required=True, help="Hex Tile16 ID A (e.g. 0x695)")
    p_swap.add_argument("--b", required=True, help="Hex Tile16 ID B (e.g. 0x300)")
    p_swap.add_argument("--scope", default="dw", help="lw|dw|sw|all or hex map list")
    p_swap.add_argument("--mode", default="both", choices=("both", "refs", "defs"))
    p_swap.add_argument("--out", type=Path, default=None)
    p_swap.add_argument("--write", action="store_true")
    p_swap.add_argument("--force-pinned", action="store_true")
    p_swap.add_argument("--json", action="store_true")

    p_rep = sub.add_parser("replace", help="Safely replace all references A -> B across scope")
    p_rep.add_argument("--rom", required=True, type=Path)
    p_rep.add_argument("--from", dest="src", required=True, help="Source Tile16 ID")
    p_rep.add_argument("--to", dest="dst", required=True, help="Target Tile16 ID")
    p_rep.add_argument("--scope", default="dw", help="lw|dw|sw|all or hex map list")
    p_rep.add_argument("--out", type=Path, default=None)
    p_rep.add_argument("--write", action="store_true")
    p_rep.add_argument("--allow-hazard", action="store_true")
    p_rep.add_argument("--json", action="store_true")

    p_exp = sub.add_parser("export-catalog", help="Generate Data/overworld/abyss_tile16_catalog.json")
    p_exp.add_argument("--rom", required=True, type=Path)
    p_exp.add_argument("--out", type=Path, default=DEFAULT_CATALOG_PATH)

    p_mig = sub.add_parser("migrate-world1", help="Stage OOST v1 World-1 split-16K bank ($64:C000+$67:C000)")
    p_mig.add_argument("--rom", required=True, type=Path)
    p_mig.add_argument("--layout", default="copy", choices=("copy", "clean-sheet"))
    p_mig.add_argument("--out", type=Path, default=None)
    p_mig.add_argument("--write", action="store_true")
    p_mig.add_argument("--json", action="store_true")

    p_mig2 = sub.add_parser("migrate-world2", help="Stage OOST v1 World-2 split-16K bank ($21:C000+$24:C000)")
    p_mig2.add_argument("--rom", required=True, type=Path)
    p_mig2.add_argument("--layout", default="copy", choices=("copy",))
    p_mig2.add_argument("--out", type=Path, default=None)
    p_mig2.add_argument("--write", action="store_true")
    p_mig2.add_argument("--json", action="store_true")

    args = ap.parse_args(argv)
    return {
        "stats": cmd_stats,
        "unused": cmd_unused,
        "swap": cmd_swap,
        "replace": cmd_replace,
        "export-catalog": cmd_export_catalog,
        "migrate-world1": cmd_migrate_world1,
        "migrate-world2": cmd_migrate_world2,
    }[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
