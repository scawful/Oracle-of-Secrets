#!/usr/bin/env python3
"""Deterministic, fail-closed Overworld Tile16/Tile8/Collision/OOSG integrity gate.

Validates Oracle of Secrets Overworld maps (both compiled OOSG v1 ROMs and
staged/base ROMs) across four hardware-grounded check families:

  1. Expanded-GFX / OOSG World Alignment:
     - Resolves all 8 BG slots via compiled OOSG v1 ($0F:FED0 / $5D:FC00) +
       Bank $23 ($00..$DE) + Pool_DefaultGFXGroups ($FF sentinel).
     - Cross-checks Data/graphics/source_sprite_sheets.json world ownership.
     - Fails on unclaimed/empty World-2 sheets, world-excluded sheets, blank
       non-void Tile8 quads (silent sky-hole glitch), and static Tile16 quads
       pointing into animated Slot 7 locals $00..$1F ($1C0..$1DF) where DMA
       clobbers static art (anim=$59/$5B).

  2. Hardware Palette & Half-Row Integrity:
     - Reconstructs exact SNES CGRAM Rows 2..7 LOW (Main/Anim) and HIGH
       (Aux1/Aux2) from vanilla + Bank $45 extension tables ($45:F400 /
       $45:F900 / $45:FE40), including both Unbeaten ($27/$28) and Beaten
       ($29/$2A) D8 states on $87.
     - Fails on HUD Row 0/1 palette bindings, out-of-range palette IDs,
       zeroed/unpopulated half-rows, or zeroed color entries hit by drawn
       pixels; warns on interior solid tiles leaking >=25% CGRAM[0] backdrop.

  3. Visual-vs-Collision Consistency (Tile8 GFX <-> Runtime Collision Table):
     - Auto-extracts compiled SkyTileTypes / SkyTileTypes_WestLanding /
       Bridge01C / Bridge080 directly from the ROM's $00886E JSL target when
       compiled (or parses Overworld/sky_tile_types.asm on uncompiled ROMs),
       plus $90/$98 Seashore Temple overrides and vanilla AllMapTileTypes.
     - Fails on reachable within-tile walk+pit snag traps (e.g. unfixed 0x317
       north bridge railing or 0x8EA/0x8ED bridge-end bollards), interior
       walkway solid snag pixels, catalog Tile16 word/role mismatches, and
       water GFX-vs-collision mismatches.

  4. Optional Color-Coded Collision-Over-Graphics Visual Verification Sheet:
     - Overlays exact runtime 8x8 Tile8 collision categories (Green=$00 walk,
       Gold=$22 stairs, Red=$01/$02/$27/$43 solid/cliff/rail, Blue=$20 pit,
       Cyan=$08/$09 water) directly on real z3ed overworld-render PNGs.

Usage:
  python3 Scripts/Build/check_overworld_tile_integrity.py --rom <rom.sfc>
  python3 Scripts/Build/check_overworld_tile_integrity.py --rom <rom.sfc> --region all --json
  python3 Scripts/Build/check_overworld_tile_integrity.py --rom <rom.sfc> --maps 0x84,0x85,0x86,0x87
"""
from __future__ import annotations

import argparse
from collections import defaultdict, deque
from dataclasses import dataclass, field
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Tools"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_overworld_seams as cos  # noqa: E402
import scene_intent_common as sic  # noqa: E402

SKY_MAPS: tuple[int, ...] = (0x84, 0x85, 0x86, 0x87, 0x8C, 0x8D, 0x8E, 0x8F)
NEIGHBOR_MAPS: tuple[int, ...] = (
    0x81, 0x82, 0x89, 0x8A,  # Korok Cove
    0x83, 0x8B,              # Garrison
    0x90, 0x91, 0x92,        # Sea Zora N / Shrine of Wisdom / North Reef
    0x98, 0x99, 0x9A,        # Sea Zora S / East Reef
    0xA0, 0xA1, 0xA4,        # Lyra Coast / Twin Sandbars
)
ALL_TARGET_MAPS: tuple[int, ...] = SKY_MAPS + NEIGHBOR_MAPS

# Hardware ROM addresses (LoROM PC offsets)
PC_OOSG_HEADER = 0x07FED0         # $0F:FED0
PC_DEFAULT_GFX_GROUPS = 0x140980  # $28:8980 Pool_DefaultGFXGroups (3 worlds x 8 bytes)
PC_SKY_TT_HOOK = 0x00086E         # $00:886E JSL SkyTileType
PC_OW_MAIN_PAL_EXT = 0x22F400     # $45:F400 (Main $06..$15, 70B each)
PC_OW_AUX_PAL_EXT = 0x22F900      # $45:F900 (Aux  $14..$33, 42B each)
PC_OW_ANIM_PAL_EXT = 0x22FE40     # $45:FE40 (Anim $0E..$1D, 14B each)
PC_OW_PALSET_EXT = 0x22FF20       # $45:FF20 (PalSet $1F..$56, 4B each)
PC_OW_ENTRANCE_AREA = 0xDB96F
PC_OW_ENTRANCE_MPOS = 0xDBA71
OW_ENTRANCE_COUNT = 129

# Default Pool_DefaultGFXGroups fallback (ZSCustomOverworld.asm)
FALLBACK_DEFAULT_GFX: dict[int, tuple[int, ...]] = {
    0: (0x3A, 0x3B, 0x3C, 0x3D, 0x53, 0x4D, 0x3E, 0x5B),
    1: (0x42, 0x43, 0x44, 0x45, 0x2F, 0x30, 0x3F, 0x59),
    2: (0x3A, 0x3B, 0x3C, 0x3D, 0x47, 0x48, 0x3E, 0x5B),
}

# Legitimate ALTTP animated Slot 7 locals ($00..$1F -> $1C0..$1DF) when anim=$5B and gfx[7]=$5B
LEGIT_ANIM5B_CHARS: frozenset[int] = frozenset({
    0x1C0, 0x1C1, 0x1C2, 0x1C3, 0x1C4, 0x1C5,
    0x1C8, 0x1C9, 0x1CA, 0x1CB, 0x1CD, 0x1CE, 0x1CF,
    0x1D0, 0x1D1, 0x1D2, 0x1D3, 0x1D4, 0x1D5,
    0x1D8, 0x1D9, 0x1DA, 0x1DB, 0x1DC, 0x1DD, 0x1DE, 0x1DF,
})

# Animated water Slot 7 chars on anim=$5B whose collision MUST be water ($08/$09)
WATER_ANIM5B_CHARS: frozenset[int] = frozenset({
    0x1C0, 0x1C1, 0x1C2, 0x1C3,
    0x1D0, 0x1D1, 0x1D2, 0x1D3,
    0x1D8, 0x1D9, 0x1DA,
})

# Collision byte sets
WALKABLE_SET: frozenset[int] = frozenset({
    0x00, 0x05, 0x06, 0x07, 0x0E, 0x0F,
    0x14, 0x15, 0x16, 0x17,
    0x21, 0x22, 0x23, 0x24, 0x25, 0x26,
    *range(0x30, 0x40),
    0x40, 0x46, 0x48, 0x4A, 0x4F,
    0x64, 0x65,
})
STAIR_SET: frozenset[int] = frozenset({0x22})
SOLID_SET: frozenset[int] = frozenset({0x01, 0x02, 0x27, 0x42, 0x43, 0x44})
PIT_SET: frozenset[int] = frozenset({0x20})
WATER_SET: frozenset[int] = frozenset({0x08, 0x09, 0x4B, 0x80})

# Catalog tiles intentionally walkable on top overhang (perspective depth behind top of 1x2 pillars)
INTENTIONAL_OVERHANG_NAMES: frozenset[str] = frozenset({
    "WT_RUIN_PILLAR_TOP",
})


def snes_to_pc(addr: int) -> int:
    bank = (addr >> 16) & 0xFF
    off = addr & 0xFFFF
    return (bank & 0x7F) * 0x8000 + (off - 0x8000)


def bpp_of_overworld_sheet(sid: int) -> int:
    """Return 2 for vanilla 2bpp sheets ($71/$72, $DA..$DE), 3 for all 3bpp sheets including OOSG $DF..$FE."""
    if sid in (113, 114) or (218 <= sid <= 222):
        return 2
    return 3


@dataclass
class Finding:
    severity: str  # "ERROR", "WARN", "INFO"
    code: str
    map_id: int
    message: str
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "code": self.code,
            "map": f"0x{self.map_id:02X}",
            "message": self.message,
            "details": self.details,
        }


@dataclass
class OosgHeader:
    present: bool
    version: int = 0
    window_base: int = 0xDF
    window_count: int = 32
    world_count: int = 4
    stride: int = 128
    win_bank_pc: int = 0
    win_hi_pc: int = 0
    win_lo_pc: int = 0
    global_bank_pc: int = 0
    global_hi_pc: int = 0
    global_lo_pc: int = 0
    world_select_maps: tuple[int, ...] = ()


def parse_oosg_header(rom: bytes) -> OosgHeader:
    """Parse compiled OOSG v1/v2 metadata at $0F:FED0 if present."""
    if PC_OOSG_HEADER + 32 <= len(rom) and rom[PC_OOSG_HEADER:PC_OOSG_HEADER + 4] == b"OOSG":
        ver, win_base, win_cnt, world_cnt, _flags, stride = struct.unpack_from(
            "<HBBBBH", rom, PC_OOSG_HEADER + 4
        )
        win_bank_snes = struct.unpack_from("<I", rom, PC_OOSG_HEADER + 12)[0] & 0xFFFFFF
        g_bank_snes = struct.unpack_from("<I", rom, PC_OOSG_HEADER + 16)[0] & 0xFFFFFF
        g_hi_snes = struct.unpack_from("<I", rom, PC_OOSG_HEADER + 20)[0] & 0xFFFFFF
        g_lo_snes = struct.unpack_from("<I", rom, PC_OOSG_HEADER + 24)[0] & 0xFFFFFF
        win_bank_pc = snes_to_pc(win_bank_snes)
        world_select_maps: tuple[int, ...] = ()
        if ver >= 2:
            select_snes = struct.unpack_from("<I", rom, PC_OOSG_HEADER + 28)[0] & 0xFFFFFF
            if (select_snes & 0xFFFF) >= 0x8000:
                sel_pc = snes_to_pc(select_snes)
                if 0 <= sel_pc and sel_pc + 2 + 0xC0 <= len(rom) and rom[sel_pc] == 0xC0:
                    world_select_maps = tuple(rom[sel_pc + 2:sel_pc + 2 + 0xC0])
        return OosgHeader(
            present=True,
            version=ver,
            window_base=win_base,
            window_count=win_cnt,
            world_count=world_cnt,
            stride=stride,
            win_bank_pc=win_bank_pc,
            win_hi_pc=win_bank_pc + stride,
            win_lo_pc=win_bank_pc + 2 * stride,
            global_bank_pc=snes_to_pc(g_bank_snes),
            global_hi_pc=snes_to_pc(g_hi_snes),
            global_lo_pc=snes_to_pc(g_lo_snes),
            world_select_maps=world_select_maps,
        )
    addrs, _cnt = sic.global_sheet_table(rom)
    return OosgHeader(
        present=False,
        global_bank_pc=snes_to_pc(addrs[0]),
        global_hi_pc=snes_to_pc(addrs[1]),
        global_lo_pc=snes_to_pc(addrs[2]),
    )


def parse_asm_tile_type_table(asm_path: Path, label: str) -> list[int]:
    """Parse a 512-byte tile collision table directly from Overworld/sky_tile_types.asm."""
    vals: list[int] = []
    in_tbl = False
    for raw in asm_path.read_text(encoding="utf-8", errors="replace").splitlines():
        code = raw.split(";", 1)[0].strip()
        if code == f"{label}:":
            in_tbl = True
            continue
        if in_tbl:
            if code.startswith(f"{label}End:") or (code.endswith(":") and not code.startswith(".")):
                break
            if code.lower().startswith("db "):
                for tok in code[3:].split(","):
                    t = tok.strip()
                    if not t:
                        continue
                    if t.startswith("$"):
                        vals.append(int(t[1:], 16))
                    else:
                        vals.append(int(t, 0))
    if len(vals) < 512:
        raise ValueError(f"Expected 512 bytes for {label} in {asm_path}, got {len(vals)}")
    return vals[:512]


def extract_compiled_sky_tile_types(rom: bytes) -> tuple[list[int], list[int], bool, bool] | None:
    """Extract (sky_tt, west_tt, has_bridge_overrides, has_seashore_overrides) from compiled $00886E hook."""
    if PC_SKY_TT_HOOK + 4 > len(rom) or rom[PC_SKY_TT_HOOK] != 0x22:
        return None
    tgt = rom[PC_SKY_TT_HOOK + 1] | (rom[PC_SKY_TT_HOOK + 2] << 8) | (rom[PC_SKY_TT_HOOK + 3] << 16)
    tpc = snes_to_pc(tgt)
    if not (0 <= tpc < len(rom) - 0x140):
        return None
    code = rom[tpc:tpc + 0x160]
    # Locate all `PLP : LDA.l $bbyyxx, X : RTL` ($28 $BF lo hi bank $6B) exits
    exits: list[int] = []
    for i in range(len(code) - 6):
        if code[i] == 0x28 and code[i + 1] == 0xBF and code[i + 5] == 0x6B:
            addr = code[i + 2] | (code[i + 3] << 8) | (code[i + 4] << 16)
            exits.append(addr)
    # Identify WestLanding and SkyTileTypes (two 512+1 byte tables in same bank, delta 0x201)
    sky_addr: int | None = None
    west_addr: int | None = None
    non_vanilla = [a for a in exits if a != 0x0E9459]
    for a in non_vanilla:
        if (a + 0x201) in non_vanilla:
            west_addr = a
            sky_addr = a + 0x201
            break
    if sky_addr is None:
        # Fallback: single SkyTileTypes table without WestLanding
        for a in non_vanilla:
            pc = snes_to_pc(a)
            if 0 <= pc <= len(rom) - 512:
                sky_addr = a
                west_addr = a
                break
    if sky_addr is None or west_addr is None:
        return None
    sky_pc = snes_to_pc(sky_addr)
    west_pc = snes_to_pc(west_addr)
    if not (0 <= sky_pc <= len(rom) - 512 and 0 <= west_pc <= len(rom) - 512):
        return None
    has_bridge = ((sky_addr + 0x201 - 0x001C) in non_vanilla) and ((sky_addr + 0x204 - 0x0080) in non_vanilla)
    # Check for Seashore $90 override (`C9 90 00` + `E0 0B 00`) inside routine
    has_seashore = (b"\xC9\x90\x00" in code) and (b"\xE0\x0B\x00" in code)
    return list(rom[sky_pc:sky_pc + 512]), list(rom[west_pc:west_pc + 512]), has_bridge, has_seashore


def load_source_sheet_world_rules(manifest_path: Path | None) -> dict[int, set[int]]:
    """Return dict[sheet_id, allowed_world_ids] from Data/graphics/source_sprite_sheets.json."""
    if manifest_path is None or not manifest_path.is_file():
        return {}
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    rules: dict[int, set[int]] = {}
    world_name_to_id = {
        "light": 0, "lw": 0, "dark": 1, "dw": 1,
        "special": 2, "sw": 2, "dungeon": 3, "uw": 3,
        "minish": 4, "w4": 4,
    }

    def _parse_worlds(val: Any) -> set[int]:
        out: set[int] = set()
        if isinstance(val, int):
            out.add(val)
        elif isinstance(val, str):
            k = val.strip().lower()
            if k in world_name_to_id:
                out.add(world_name_to_id[k])
            elif k.isdigit():
                out.add(int(k))
        elif isinstance(val, list):
            for item in val:
                out.update(_parse_worlds(item))
        return out

    entries = data.get("sheets", [])
    if isinstance(entries, dict):
        entries = list(entries.values())
    for item in entries:
        if not isinstance(item, dict):
            continue
        raw_id = item.get("global_sheet_id", item.get("sheet_id", item.get("id")))
        if raw_id is None:
            continue
        sid = int(raw_id, 0) if isinstance(raw_id, str) else int(raw_id)
        if not (0xDF <= sid <= 0xFE):
            continue
        worlds: set[int] = set()
        for key in ("worlds", "world", "window_worlds", "oosg_worlds"):
            if key in item and item[key] is not None:
                worlds.update(_parse_worlds(item[key]))
        if not worlds:
            # Default: if manifest entry specifies no explicit world list, allow all 5 OOSG v2 worlds
            worlds = {0, 1, 2, 3, 4}
        rules.setdefault(sid, set()).update(worlds)
    return rules


def load_catalog_tiles(catalog_path: Path | None) -> dict[int, dict[str, Any]]:
    """Load Data/graphics/sky_overworld/sky_cloud_cliffs_catalog.json indexed by Tile16 ID."""
    if catalog_path is None or not catalog_path.is_file():
        return {}
    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    out: dict[int, dict[str, Any]] = {}
    for entry in data.get("tiles", []):
        tid = int(entry["id"], 0) if isinstance(entry["id"], str) else int(entry["id"])
        out[tid] = entry
    return out


class OverworldTileIntegrityAuditor:
    """Hardware-exact Overworld Tile16/Tile8/Collision/Palette/OOSG auditor."""

    def __init__(
        self,
        rom: bytes,
        *,
        root: Path = ROOT,
        catalog_path: Path | None = None,
        source_sheets_path: Path | None = None,
        sky_tile_types_asm: Path | None = None,
        use_source_tile_types: bool = False,
    ) -> None:
        self.rom = rom
        self.root = root
        self.ctx = cos.OverworldContext(rom, root)
        self.tables = self.ctx.native_tables
        self.oosg = parse_oosg_header(rom)

        if catalog_path is None:
            cand = root / "Data" / "graphics" / "sky_overworld" / "sky_cloud_cliffs_catalog.json"
            catalog_path = cand if cand.is_file() else None
        self.catalog = load_catalog_tiles(catalog_path)

        if source_sheets_path is None:
            cand = root / "Data" / "graphics" / "source_sprite_sheets.json"
            source_sheets_path = cand if cand.is_file() else None
        self.sheet_world_rules = load_source_sheet_world_rules(source_sheets_path)

        if sky_tile_types_asm is None:
            cand = root / "Overworld" / "sky_tile_types.asm"
            sky_tile_types_asm = cand if cand.is_file() else None

        compiled_tt = None if use_source_tile_types else extract_compiled_sky_tile_types(rom)
        if compiled_tt is not None:
            self.sky_tt, self.west_tt, self.has_bridge_overrides, self.has_seashore_overrides = compiled_tt
            self.tile_type_source = "compiled_rom"
        elif sky_tile_types_asm is not None and sky_tile_types_asm.is_file():
            self.sky_tt = parse_asm_tile_type_table(sky_tile_types_asm, "SkyTileTypes")
            self.west_tt = parse_asm_tile_type_table(sky_tile_types_asm, "SkyTileTypes_WestLanding")
            self.has_bridge_overrides = True
            self.has_seashore_overrides = True
            self.tile_type_source = f"asm:{sky_tile_types_asm.name}"
        else:
            self.sky_tt = list(self.ctx.ow_tt)
            self.west_tt = list(self.ctx.ow_tt)
            self.has_bridge_overrides = False
            self.has_seashore_overrides = False
            self.tile_type_source = "vanilla_rom"

        self.entrances_by_map = self._load_entrances()
        self._sheet_cache: dict[tuple[int, int], tuple[list[tuple[int, ...]] | None, str]] = {}

    def _load_entrances(self) -> dict[int, set[tuple[int, int]]]:
        """Return map_id -> set of (tile16_x, tile16_y) entrance triggers."""
        out: dict[int, set[tuple[int, int]]] = defaultdict(set)
        if PC_OW_ENTRANCE_MPOS + OW_ENTRANCE_COUNT * 2 > len(self.rom):
            return out
        for i in range(OW_ENTRANCE_COUNT):
            area = self.rom[PC_OW_ENTRANCE_AREA + i * 2] | (self.rom[PC_OW_ENTRANCE_AREA + i * 2 + 1] << 8)
            if area >= 0xC0:
                continue
            mpos = self.rom[PC_OW_ENTRANCE_MPOS + i * 2] | (self.rom[PC_OW_ENTRANCE_MPOS + i * 2 + 1] << 8)
            tx = (mpos >> 1) & 0x3F
            ty = (mpos >> 7) & 0x3F
            # Map wide/large/tall area-local coordinates into the physical screen
            phys = area
            lx, ly = tx, ty
            if tx >= 32:
                phys += 1
                lx -= 32
            if ty >= 32:
                phys += 8
                ly -= 32
            out[phys].add((lx, ly))
        return out

    def map_world(self, map_id: int) -> int:
        parent, _ = self.ctx.parent_and_size(map_id)
        if parent < 0x40:
            return 0
        if parent < 0x80:
            return 1
        return 2

    def oosg_world(self, map_id: int) -> int:
        """Return OOSG window world (0=LW, 1=DW, 2=Special, 3=Dungeon, 4=Minish)."""
        parent, _ = self.ctx.parent_and_size(map_id)
        if self.oosg.present and 0 <= parent < len(self.oosg.world_select_maps):
            w = self.oosg.world_select_maps[parent]
            if 0 <= w < self.oosg.world_count:
                return w
        return self.map_world(map_id)

    def default_gfx_for_world(self, world: int) -> list[int]:
        off = PC_DEFAULT_GFX_GROUPS + world * 8
        if off + 8 <= len(self.rom):
            vals = list(self.rom[off:off + 8])
            if any(v != 0 and v != 0xFF for v in vals):
                return vals
        return list(FALLBACK_DEFAULT_GFX.get(world, FALLBACK_DEFAULT_GFX[2]))

    def resolve_map_gfx(self, map_id: int) -> tuple[list[int], int]:
        """Return (8 resolved BG sheet IDs, animated_gfx_id) for map_id."""
        parent, _ = self.ctx.parent_and_size(map_id)
        world = self.map_world(map_id)
        defaults = self.default_gfx_for_world(world)
        if "gfx" in self.tables:
            base = self.tables["gfx"] + parent * 8
            raw = list(self.rom[base:base + 8])
        else:
            raw = list(self.rom[sic.PC_ZS_TILE_GFX_ARR + parent * 8:sic.PC_ZS_TILE_GFX_ARR + parent * 8 + 8])
        resolved = [defaults[i] if raw[i] == 0xFF else raw[i] for i in range(8)]
        if "animated" in self.tables:
            anim = self.rom[self.tables["animated"] + parent]
        else:
            anim = self.rom[sic.PC_ZS_ANIM_GFX_ARR + parent]
        return resolved, anim

    def decode_sheet(self, world: int, sid: int) -> tuple[list[tuple[int, ...]] | None, str]:
        """Decompress and decode one BG sheet (honoring OOSG v1/v2 world windows)."""
        key = (world, sid)
        cached = self._sheet_cache.get(key)
        if cached is not None:
            return cached
        snes_addr: int
        if self.oosg.present and self.oosg.window_base <= sid < self.oosg.window_base + self.oosg.window_count:
            idx = world * self.oosg.window_count + (sid - self.oosg.window_base)
            if not (0 <= idx < self.oosg.stride) or self.oosg.win_lo_pc + idx >= len(self.rom):
                res = (None, f"OOSG_WORLD_OOB:w{world}")
                self._sheet_cache[key] = res
                return res
            b = self.rom[self.oosg.win_bank_pc + idx]
            h = self.rom[self.oosg.win_hi_pc + idx]
            l = self.rom[self.oosg.win_lo_pc + idx]
            snes_addr = (b << 16) | (h << 8) | l
            if b == 0 or snes_addr == 0xFFFFFF:
                res = (None, "UNCLAIMED_OOSG")
                self._sheet_cache[key] = res
                return res
        else:
            if not (0 <= sid < 0x100) or self.oosg.global_lo_pc + sid >= len(self.rom):
                res = (None, f"GLOBAL_SHEET_OOB:${sid:02X}")
                self._sheet_cache[key] = res
                return res
            b = self.rom[self.oosg.global_bank_pc + sid]
            h = self.rom[self.oosg.global_hi_pc + sid]
            l = self.rom[self.oosg.global_lo_pc + sid]
            snes_addr = (b << 16) | (h << 8) | l
            if b == 0 or snes_addr == 0xFFFFFF:
                res = (None, "UNCLAIMED_GLOBAL")
                self._sheet_cache[key] = res
                return res

        off = snes_to_pc(snes_addr)
        if not (0 <= off < len(self.rom)):
            res = (None, f"INVALID_PTR:${snes_addr:06X}")
            self._sheet_cache[key] = res
            return res

        # Detect GfxSheet_EmptyStream ($E7 $FF $00 $E5 $FF $00 $FF)
        if self.rom[off:off + 7] == b"\xE7\xFF\x00\xE5\xFF\x00\xFF":
            res = (None, f"EMPTY_STREAM:${snes_addr:06X}")
            self._sheet_cache[key] = res
            return res

        if 115 <= sid <= 126:
            raw = self.rom[off:off + 0x600]
        else:
            raw, _ = sic.lz2_decompress(self.rom, off, big_endian=False, max_output=0x1000)
        bpp = bpp_of_overworld_sheet(sid)
        cap = 0x600 if bpp == 3 else 0x800
        chars = sic.decode_chars(raw[:cap], bpp)
        if len(chars) < 64:
            res = (None, f"SHORT_SHEET({len(chars)}):${snes_addr:06X}")
            self._sheet_cache[key] = res
            return res
        res = (chars, f"${snes_addr:06X}")
        self._sheet_cache[key] = res
        return res

    def map_tile_type(self, map_id: int, char_id: int) -> int:
        """Return exact runtime Overworld Tile8 collision byte for (map_id, char_id)."""
        ch = char_id & 0x1FF
        parent, sz = self.ctx.parent_and_size(map_id)
        if map_id in SKY_MAPS:
            if map_id == 0x8C and parent == 0x8C and sz == 0:
                return self.west_tt[ch]
            if self.has_bridge_overrides and map_id in (0x8D, 0x8E) and parent == map_id and sz == 0:
                if ch in (0x01D, 0x081):
                    return 0x01
            return self.sky_tt[ch]
        if self.has_seashore_overrides and parent == 0x90 and sz == 3:
            if ch in (0x00B, 0x0EA):
                return 0x22
            if ch in (0x0C8, 0x01D):
                return 0x00
        return self.ctx.ow_tt[ch]

    def _read_words(self, pc: int, count: int) -> list[int]:
        if pc < 0 or pc + count * 2 > len(self.rom):
            return [0] * count
        return [struct.unpack_from("<H", self.rom, pc + i * 2)[0] for i in range(count)]

    def read_ow_main_pal(self, pid: int) -> list[list[int]] | None:
        if pid < 0x06:
            words = self._read_words(sic.PC_OW_MAIN_PAL + pid * 70, 35)
        elif pid <= 0x15:
            words = self._read_words(PC_OW_MAIN_PAL_EXT + (pid - 6) * 70, 35)
        else:
            return None
        return [words[r * 7:(r + 1) * 7] for r in range(5)]

    def read_ow_aux_pal(self, pid: int) -> list[list[int]] | None:
        if pid < 0x14:
            words = self._read_words(sic.PC_OW_AUX_PAL + pid * 42, 21)
        elif pid <= 0x33:
            words = self._read_words(PC_OW_AUX_PAL_EXT + (pid - 0x14) * 42, 21)
        else:
            return None
        return [words[r * 7:(r + 1) * 7] for r in range(3)]

    def read_ow_anim_pal(self, pid: int) -> list[int] | None:
        if pid < 0x0E:
            return self._read_words(sic.PC_OW_ANIM_PAL + pid * 14, 7)
        if pid <= 0x1D:
            return self._read_words(PC_OW_ANIM_PAL_EXT + (pid - 0x0E) * 14, 7)
        return None

    def build_cgram(
        self,
        map_id: int,
        *,
        override_aux: tuple[int, int] | None = None,
    ) -> tuple[dict[tuple[int, str], list[int]], dict[str, int], list[str]]:
        """Reconstruct hardware CGRAM Rows 2..7 LOW & HIGH for map_id."""
        parent, _ = self.ctx.parent_and_size(map_id)
        if "main_palette" in self.tables:
            main_id = self.rom[self.tables["main_palette"] + parent]
        else:
            main_id = self.rom[sic.PC_ZS_MAIN_PAL_ARR + parent]
        if "palette_set" in self.tables:
            pset_id = self.rom[self.tables["palette_set"] + parent]
        else:
            pset_id = self.rom[sic.PC_AREA_PAL + parent]
        if pset_id < 0x1F:
            aux1_id = self.rom[sic.PC_PAL_GROUP + pset_id * 4]
            aux2_id = self.rom[sic.PC_PAL_GROUP + pset_id * 4 + 1]
            anim_id = self.rom[sic.PC_PAL_GROUP + pset_id * 4 + 2]
        elif pset_id < 0x57:
            pg_off = PC_OW_PALSET_EXT + (pset_id - 0x1F) * 4
            aux1_id = self.rom[pg_off]
            aux2_id = self.rom[pg_off + 1]
            anim_id = self.rom[pg_off + 2]
        else:
            aux1_id = aux2_id = anim_id = 0xFF
        if override_aux is not None:
            aux1_id, aux2_id = override_aux

        errs: list[str] = []
        cgram: dict[tuple[int, str], list[int]] = {}
        main_rows = self.read_ow_main_pal(main_id)
        if main_rows is None:
            errs.append(f"main_palette=0x{main_id:02X} > 0x15")
            main_rows = [[0] * 7 for _ in range(5)]
        for i, row in enumerate(range(2, 7)):
            cgram[(row, "LOW")] = main_rows[i]

        anim_row = self.read_ow_anim_pal(anim_id)
        if anim_row is None:
            errs.append(f"anim_palette=0x{anim_id:02X} > 0x1D")
            anim_row = [0] * 7
        cgram[(7, "LOW")] = anim_row

        aux1_rows = self.read_ow_aux_pal(aux1_id)
        if aux1_rows is None:
            errs.append(f"aux1_palette=0x{aux1_id:02X} > 0x33")
            aux1_rows = [[0] * 7 for _ in range(3)]
        for i, row in enumerate(range(2, 5)):
            cgram[(row, "HIGH")] = aux1_rows[i]

        aux2_rows = self.read_ow_aux_pal(aux2_id)
        if aux2_rows is None:
            errs.append(f"aux2_palette=0x{aux2_id:02X} > 0x33")
            aux2_rows = [[0] * 7 for _ in range(3)]
        for i, row in enumerate(range(5, 8)):
            cgram[(row, "HIGH")] = aux2_rows[i]

        meta = {
            "main": main_id,
            "pset": pset_id,
            "aux1": aux1_id,
            "aux2": aux2_id,
            "anim": anim_id,
        }
        return cgram, meta, errs

    def _compute_playable_subtiles(
        self,
        map_id: int,
        grid: list[list[int]],
        sub_tt: list[list[int]],
    ) -> set[tuple[int, int]]:
        """Identify playable 8x8 walkable subtiles (connected components >= 120 subtiles or touching entrances/edges)."""
        entrances = self.entrances_by_map.get(map_id, set())
        vis = [[False] * 64 for _ in range(64)]
        playable: set[tuple[int, int]] = set()
        components: list[tuple[list[tuple[int, int]], bool]] = []

        for sy in range(64):
            for sx in range(64):
                if vis[sy][sx] or sub_tt[sy][sx] not in WALKABLE_SET:
                    continue
                comp: list[tuple[int, int]] = []
                touches_anchor = False
                q = deque([(sx, sy)])
                vis[sy][sx] = True
                while q:
                    cx, cy = q.popleft()
                    comp.append((cx, cy))
                    tx, ty = cx // 2, cy // 2
                    if (tx, ty) in entrances:
                        touches_anchor = True
                        # Entrance warps player indoors; do not flood-fill through roofs behind a portal
                        continue
                    if cx in (0, 63) or cy in (0, 63):
                        touches_anchor = True
                    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
                        nx, ny = cx + dx, cy + dy
                        if 0 <= nx < 64 and 0 <= ny < 64 and not vis[ny][nx] and sub_tt[ny][nx] in WALKABLE_SET:
                            vis[ny][nx] = True
                            q.append((nx, ny))
                components.append((comp, touches_anchor))

        if not components:
            return playable
        max_len = max(len(c) for c, _ in components)
        for comp, touches_anchor in components:
            # Exclude tiny unreachable cloud-skirt strips (< 60 subtiles and not anchored)
            if len(comp) >= 80 or len(comp) == max_len or (touches_anchor and len(comp) >= 16):
                playable.update(comp)
        return playable

    def audit_map(self, map_id: int) -> tuple[dict[str, Any], list[Finding]]:
        """Run all integrity checks on a single physical map $00-$BF."""
        findings: list[Finding] = []
        parent, sz = self.ctx.parent_and_size(map_id)
        world = self.oosg_world(map_id)
        is_sky = map_id in SKY_MAPS
        gfx, anim = self.resolve_map_gfx(map_id)
        grid = self.ctx.screen_grid(map_id)

        # --- Family 1: OOSG World Alignment & Sheet Integrity ---
        decoded_slots: list[list[tuple[int, ...]] | None] = []
        sheet_ptrs: list[str] = []
        for slot, sid in enumerate(gfx):
            chars, info = self.decode_sheet(world, sid)
            decoded_slots.append(chars)
            sheet_ptrs.append(info)
            if chars is None:
                findings.append(Finding(
                    "ERROR",
                    "OOSG_UNCLAIMED_SHEET",
                    map_id,
                    f"Slot {slot} sheet ${sid:02X} (world {world}) is unclaimed/empty ({info})",
                    {"slot": slot, "sheet": f"0x{sid:02X}", "world": world, "reason": info},
                ))
            if sid in self.sheet_world_rules and world not in self.sheet_world_rules[sid]:
                findings.append(Finding(
                    "ERROR",
                    "OOSG_WORLD_EXCLUDED",
                    map_id,
                    f"Slot {slot} sheet ${sid:02X} is excluded from world {world} in source_sprite_sheets.json",
                    {
                        "slot": slot,
                        "sheet": f"0x{sid:02X}",
                        "world": world,
                        "allowed_worlds": sorted(self.sheet_world_rules[sid]),
                    },
                ))

        # --- Family 2: Hardware CGRAM Palette States ---
        pal_states: list[tuple[str, dict[tuple[int, str], list[int]], dict[str, int]]] = []
        base_cgram, base_pmeta, base_perrs = self.build_cgram(map_id)
        for pe in base_perrs:
            findings.append(Finding("ERROR", "PAL_OUT_OF_RANGE", map_id, f"Base palette out of range: {pe}", base_pmeta))
        pal_states.append(("default", base_cgram, base_pmeta))

        # On $87, verify BOTH Unbeaten ($27/$28) AND Beaten ($29/$2A) Bank $45 dual-state palettes
        if map_id == 0x87:
            for st_name, a1, a2 in (("unbeaten_87", 0x27, 0x28), ("beaten_87", 0x29, 0x2A)):
                r1 = self.read_ow_aux_pal(a1)
                r2 = self.read_ow_aux_pal(a2)
                if r1 is not None and r2 is not None and (any(any(r) for r in r1) or any(any(r) for r in r2)):
                    cg, pm, perrs = self.build_cgram(map_id, override_aux=(a1, a2))
                    for pe in perrs:
                        findings.append(Finding("ERROR", "PAL_OUT_OF_RANGE", map_id, f"{st_name}: {pe}", pm))
                    pal_states.append((st_name, cg, pm))

        # Build 64x64 Tile8 collision grid and collect unique placed Tile16s
        world_table = self.ctx.world_tile16_tables.get(map_id // 0x40, self.ctx.tile16_table)
        table_len = len(world_table)
        oor_tids: set[int] = set()
        sub_tt = [[-1] * 64 for _ in range(64)]
        tile_coords: dict[int, list[tuple[int, int]]] = defaultdict(list)
        for ty in range(32):
            for tx in range(32):
                tid = grid[ty][tx]
                tile_coords[tid].append((tx, ty))
                if (map_id, tid) not in self.ctx.page_tile16 and not (0 <= tid < table_len):
                    oor_tids.add(tid)
                    continue
                ws = self.ctx.tile16_words(map_id, tid)
                sub_tt[ty * 2][tx * 2] = self.map_tile_type(map_id, ws[0])
                sub_tt[ty * 2][tx * 2 + 1] = self.map_tile_type(map_id, ws[1])
                sub_tt[ty * 2 + 1][tx * 2] = self.map_tile_type(map_id, ws[2])
                sub_tt[ty * 2 + 1][tx * 2 + 1] = self.map_tile_type(map_id, ws[3])

        playable = self._compute_playable_subtiles(map_id, grid, sub_tt)

        # Deduplicated per-map diagnostics across placed Tile16s
        hud_hits: list[dict[str, Any]] = []
        zero_halfrow_hits: dict[tuple[str, int, str], list[str]] = defaultdict(list)
        zero_px_hits: dict[tuple[str, int, str, int], list[str]] = defaultdict(list)
        blank_err_hits: list[dict[str, Any]] = []
        blank_warn_hits: list[dict[str, Any]] = []
        anim_clobber_hits: list[dict[str, Any]] = []
        water_mismatch_hits: list[dict[str, Any]] = []
        catalog_word_drifts: list[dict[str, Any]] = []
        catalog_role_errs: list[dict[str, Any]] = []
        cgram0_leaks: list[dict[str, Any]] = []

        out_of_range_hits: list[dict[str, Any]] = []
        for tid, coords in sorted(tile_coords.items()):
            if tid in oor_tids:
                out_of_range_hits.append({
                    "tile16": f"0x{tid:03X}" if tid >= 0 else str(tid),
                    "table_len": table_len,
                    "count": len(coords),
                    "sample": [f"({x},{y})" for x, y in coords[:4]],
                })
                continue
            ws = self.ctx.tile16_words(map_id, tid)
            tts = [self.map_tile_type(map_id, w) for w in ws]
            blank_quads: list[tuple[int, int, int, int]] = []  # (q, ch, sid, tt)

            # Catalog parity & semantic role check (for placed custom Sky kit tiles)
            if is_sky and tid in self.catalog:
                centry = self.catalog[tid]
                exp_ws = tuple(int(x, 0) for x in centry.get("global_words", []))
                if exp_ws and exp_ws != ws:
                    catalog_word_drifts.append({
                        "tile16": f"0x{tid:03X}",
                        "name": centry.get("name", ""),
                        "expected": [f"0x{x:04X}" for x in exp_ws],
                        "actual": [f"0x{x:04X}" for x in ws],
                    })
                nm = str(centry.get("name", "")).upper()
                grp = str(centry.get("group", ""))
                # Exclude upper unreachable tower silhouettes & intentional pillar overhangs
                if nm not in INTENTIONAL_OVERHANG_NAMES and grp != "aeranima_tower_87":
                    is_solid_role = (
                        any(k in nm for k in ("WALL", "ROOF", "PILLAR", "PYLON", "STATUE", "COTTAGE", "HOUSE", "BOLLARD"))
                        and not any(k in nm for k in ("DOOR", "FLOOR", "STAIR", "PATH", "TOP_EDGE", "MAT"))
                    )
                    if is_solid_role and all(t in WALKABLE_SET for t in tts):
                        catalog_role_errs.append({
                            "tile16": f"0x{tid:03X}",
                            "name": nm,
                            "expected": "solid",
                            "actual_tts": [f"0x{t:02X}" for t in tts],
                        })
                    is_walk_role = (
                        any(k in nm for k in ("FLOOR", "PATH", "PLAZA", "WALK", "COURTYARD", "MAT"))
                        and not any(k in nm for k in ("WALL", "FRAME", "ARCH", "EDGE", "RAIL", "RIM"))
                    )
                    if is_walk_role and all(t in SOLID_SET for t in tts):
                        catalog_role_errs.append({
                            "tile16": f"0x{tid:03X}",
                            "name": nm,
                            "expected": "walkable",
                            "actual_tts": [f"0x{t:02X}" for t in tts],
                        })

            for q, w in enumerate(ws):
                ch = w & 0x1FF
                pal = (w >> 10) & 7
                slot = ch >> 6
                loc = ch & 0x3F
                sid = gfx[slot]
                half = "HIGH" if slot in sic.HIGH_PALETTE_SLOTS else "LOW"
                tt = tts[q]

                # 2a. HUD rows 0/1 forbidden
                if pal in (0, 1):
                    hud_hits.append({
                        "tile16": f"0x{tid:03X}",
                        "quad": q,
                        "pal_row": pal,
                        "char": f"0x{ch:03X}",
                        "count": len(coords),
                    })

                # 1c. Slot 7 animated-window clobber check
                if slot == 7 and loc < 0x20 and anim != 0x00:
                    bad_anim = False
                    if is_sky and anim == 0x59:
                        bad_anim = True
                    elif anim in (0x59, 0x5B) and sid not in (0x59, 0x5B):
                        bad_anim = True
                    elif anim == 0x5B and ch not in LEGIT_ANIM5B_CHARS:
                        bad_anim = True
                    if bad_anim:
                        anim_clobber_hits.append({
                            "tile16": f"0x{tid:03X}",
                            "char": f"0x{ch:03X}",
                            "sheet": f"0x{sid:02X}",
                            "anim": f"0x{anim:02X}",
                            "count": len(coords),
                        })

                # 3d. Water GFX-vs-collision check (non-Sky anim=$5B maps)
                if not is_sky and anim == 0x5B and sid == 0x5B and ch in WATER_ANIM5B_CHARS:
                    if tt not in WATER_SET:
                        water_mismatch_hits.append({
                            "tile16": f"0x{tid:03X}",
                            "char": f"0x{ch:03X}",
                            "tt": f"0x{tt:02X}",
                            "reason": "animated_water_gfx_has_non_water_collision",
                            "count": len(coords),
                        })

                # Pixel-level checks (blank quads + palette entry validation)
                chars = decoded_slots[slot]
                if chars is not None and loc < len(chars):
                    px = chars[loc]
                    used_vals = {v for v in px if v != 0}
                    if not used_vals and tt not in PIT_SET:
                        blank_quads.append((q, ch, sid, tt))
                    if pal not in (0, 1):
                        for st_name, cg, pm in pal_states:
                            row_words = cg.get((pal, half), [0] * 7)
                            if all(rw == 0 for rw in row_words):
                                zero_halfrow_hits[(st_name, pal, half)].append(f"0x{tid:03X}")
                            else:
                                # Only enforce non-zero pixel entries on Bank $45 extended palettes
                                # (vanilla ALTTP intentionally uses $0000 black outlines in several rows)
                                is_ext_pal = (
                                    (half == "LOW" and pal < 7 and pm["main"] >= 0x06)
                                    or (half == "LOW" and pal == 7 and pm["anim"] >= 0x0E)
                                    or (half == "HIGH" and pal <= 4 and pm["aux1"] >= 0x14)
                                    or (half == "HIGH" and pal >= 5 and pm["aux2"] >= 0x14)
                                )
                                if is_ext_pal:
                                    for pv in used_vals:
                                        if row_words[pv - 1] == 0:
                                            zero_px_hits[(st_name, pal, half, pv)].append(f"0x{tid:03X}")

            # 1b. Classify blank non-void quads
            if blank_quads:
                all_blank = len(blank_quads) == 4
                any_custom = any(sid >= 0xDF for _, _, sid, _ in blank_quads)
                if is_sky or any_custom or all_blank:
                    blank_err_hits.append({
                        "tile16": f"0x{tid:03X}",
                        "quads": [
                            {"q": q, "char": f"0x{ch:03X}", "sheet": f"0x{sid:02X}", "tt": f"0x{tt:02X}"}
                            for q, ch, sid, tt in blank_quads
                        ],
                        "count": len(coords),
                    })
                else:
                    blank_warn_hits.append({
                        "tile16": f"0x{tid:03X}",
                        "quads": [
                            {"q": q, "char": f"0x{ch:03X}", "sheet": f"0x{sid:02X}", "tt": f"0x{tt:02X}"}
                            for q, ch, sid, tt in blank_quads
                        ],
                        "count": len(coords),
                    })

            # 2c. CGRAM[0] backdrop leak check on interior solid tiles (Sky maps)
            if is_sky and all(t in SOLID_SET for t in tts):
                interior_coords = [
                    (tx, ty) for tx, ty in coords
                    if 0 < tx < 31 and 0 < ty < 31 and all(
                        all(self.map_tile_type(map_id, nw) not in PIT_SET for nw in self.ctx.tile16_words(map_id, grid[ty + dy][tx + dx]))
                        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0))
                    )
                ]
                if interior_coords and all(decoded_slots[(w & 0x1FF) >> 6] is not None for w in ws):
                    z_px = sum(
                        sum(1 for v in decoded_slots[(w & 0x1FF) >> 6][w & 0x3F] if v == 0)
                        for w in ws
                    )
                    if z_px >= 64:
                        cgram0_leaks.append({
                            "tile16": f"0x{tid:03X}",
                            "transparent_px": z_px,
                            "interior_count": len(interior_coords),
                            "sample": interior_coords[:3],
                        })

        # --- Family 3a: Reachable Mixed Walk+Pit Within-Tile Snag Traps ---
        mixed_wp_snags: dict[int, list[tuple[int, int]]] = defaultdict(list)
        interior_ws_snags: dict[int, list[tuple[int, int]]] = defaultdict(list)
        for ty in range(32):
            for tx in range(32):
                tid = grid[ty][tx]
                if tid in oor_tids:
                    continue
                tts = [
                    sub_tt[ty * 2][tx * 2],
                    sub_tt[ty * 2][tx * 2 + 1],
                    sub_tt[ty * 2 + 1][tx * 2],
                    sub_tt[ty * 2 + 1][tx * 2 + 1],
                ]
                has_walk = any(t in WALKABLE_SET for t in tts)
                has_pit = any(t in PIT_SET for t in tts)
                has_solid = any(t in SOLID_SET for t in tts)

                if has_walk and has_pit:
                    # Check whether ANY walkable subtile in this Tile16 is reachable from playable ground
                    sub_coords = [
                        (tx * 2, ty * 2), (tx * 2 + 1, ty * 2),
                        (tx * 2, ty * 2 + 1), (tx * 2 + 1, ty * 2 + 1),
                    ]
                    if any(sc in playable for sc, tt in zip(sub_coords, tts) if tt in WALKABLE_SET):
                        mixed_wp_snags[tid].append((tx, ty))

                # 3b. Interior walkway solid snag: Tile16 mixes walk+solid while ALL 4 cardinal
                # neighbors are 100% pure-walkable tiles (meaning it sits inside an open path/plaza!)
                if has_walk and has_solid and 0 < tx < 31 and 0 < ty < 31:
                    all_nb_walk = True
                    for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
                        ntx, nty = tx + dx, ty + dy
                        ntts = (
                            sub_tt[nty * 2][ntx * 2],
                            sub_tt[nty * 2][ntx * 2 + 1],
                            sub_tt[nty * 2 + 1][ntx * 2],
                            sub_tt[nty * 2 + 1][ntx * 2 + 1],
                        )
                        if not all(t in WALKABLE_SET for t in ntts):
                            all_nb_walk = False
                            break
                    if all_nb_walk:
                        interior_ws_snags[tid].append((tx, ty))

        # Emit consolidated Findings
        for hit in hud_hits:
            findings.append(Finding(
                "ERROR", "PAL_HUD_ROW_FORBIDDEN", map_id,
                f"Tile16 {hit['tile16']} quad {hit['quad']} targets forbidden HUD palette row {hit['pal_row']}",
                hit,
            ))
        for hit in out_of_range_hits:
            findings.append(Finding(
                "ERROR", "T16_ID_OUT_OF_RANGE", map_id,
                f"Placed Tile16 {hit['tile16']} (x{hit['count']}) out of range for table length {hit['table_len']}",
                hit,
            ))
        for (st_name, pal, half), tids in sorted(zero_halfrow_hits.items()):
            findings.append(Finding(
                "ERROR", "PAL_ZERO_HALFROW", map_id,
                f"State {st_name}: CGRAM Row {pal} {half} is all-zero ($0000) but used by {len(tids)} Tile16s",
                {"state": st_name, "row": pal, "half": half, "tile16s": sorted(set(tids))[:10]},
            ))
        for (st_name, pal, half, pv), tids in sorted(zero_px_hits.items()):
            findings.append(Finding(
                "ERROR", "PAL_ZERO_PIXEL_ENTRY", map_id,
                f"State {st_name}: CGRAM Row {pal} {half} idx {pv} is $0000 on extended Bank $45 palette",
                {"state": st_name, "row": pal, "half": half, "pixel_idx": pv, "tile16s": sorted(set(tids))[:10]},
            ))
        for hit in blank_err_hits:
            findings.append(Finding(
                "ERROR", "GFX_BLANK_NONVOID_QUAD", map_id,
                f"Tile16 {hit['tile16']} (x{hit['count']}) has blank non-pit Tile8 quad(s) -> silent visual hole",
                hit,
            ))
        for hit in blank_warn_hits:
            findings.append(Finding(
                "WARN", "GFX_VANILLA_BGCOLOR_QUAD", map_id,
                f"Tile16 {hit['tile16']} (x{hit['count']}) uses blank vanilla Tile8 quad(s) (BG_COLOR grass fill)",
                hit,
            ))
        for hit in anim_clobber_hits:
            findings.append(Finding(
                "ERROR", "GFX_SLOT7_ANIM_CLOBBER", map_id,
                f"Tile16 {hit['tile16']} refs Slot 7 {hit['char']} on sheet {hit['sheet']} while anim={hit['anim']} DMA overwrites $1C0-$1DF",
                hit,
            ))
        for hit in water_mismatch_hits:
            findings.append(Finding(
                "ERROR", "COL_WATER_GFX_MISMATCH", map_id,
                f"Tile16 {hit['tile16']} uses animated water char {hit['char']} with non-water collision {hit['tt']}",
                hit,
            ))
        for hit in catalog_word_drifts:
            findings.append(Finding(
                "ERROR", "COL_CATALOG_WORD_DRIFT", map_id,
                f"Catalog tile {hit['tile16']} ({hit['name']}) ROM Tile8 words differ from catalog JSON",
                hit,
            ))
        for hit in catalog_role_errs:
            findings.append(Finding(
                "ERROR", "COL_CATALOG_ROLE_MISMATCH", map_id,
                f"Catalog tile {hit['tile16']} ({hit['name']}) expected {hit['expected']}, got {hit['actual_tts']}",
                hit,
            ))
        for tid, coords in sorted(mixed_wp_snags.items()):
            ws = self.ctx.tile16_words(map_id, tid)
            tts = [f"0x{self.map_tile_type(map_id, w):02X}" for w in ws]
            findings.append(Finding(
                "ERROR", "COL_MIXED_WALK_PIT_SNAG", map_id,
                f"Reachable Tile16 0x{tid:03X} (x{len(coords)}) mixes walkable & pit ($20) quads {tts} — player can walk into pit",
                {"tile16": f"0x{tid:03X}", "tts": tts, "count": len(coords), "sample": coords[:5]},
            ))
        for tid, coords in sorted(interior_ws_snags.items()):
            ws = self.ctx.tile16_words(map_id, tid)
            tts = [f"0x{self.map_tile_type(map_id, w):02X}" for w in ws]
            findings.append(Finding(
                "WARN", "COL_INTERIOR_WALK_SOLID_SNAG", map_id,
                f"Tile16 0x{tid:03X} (x{len(coords)}) mixes walk+solid {tts} surrounded by pure walkable ground",
                {"tile16": f"0x{tid:03X}", "tts": tts, "count": len(coords), "sample": coords[:5]},
            ))
        for hit in cgram0_leaks:
            findings.append(Finding(
                "WARN", "PAL_CGRAM0_SOLID_LEAK", map_id,
                f"Interior solid Tile16 {hit['tile16']} leaks {hit['transparent_px']}/256 CGRAM[0] sky-backdrop pixels",
                hit,
            ))

        summary = {
            "map": f"0x{map_id:02X}",
            "parent": f"0x{parent:02X}",
            "area_size": sz,
            "world": world,
            "gfx": [f"0x{g:02X}" for g in gfx],
            "anim": f"0x{anim:02X}",
            "palette": {k: f"0x{v:02X}" for k, v in base_pmeta.items()},
            "palette_states_checked": [s for s, _, _ in pal_states],
            "playable_subtiles": len(playable),
            "errors": sum(1 for f in findings if f.severity == "ERROR"),
            "warnings": sum(1 for f in findings if f.severity == "WARN"),
        }
        return summary, findings

    def audit_maps(self, map_ids: list[int]) -> dict[str, Any]:
        t0 = time.perf_counter()
        summaries: list[dict[str, Any]] = []
        all_findings: list[Finding] = []
        for m in map_ids:
            s, fs = self.audit_map(m)
            summaries.append(s)
            all_findings.extend(fs)
        err_cnt = sum(1 for f in all_findings if f.severity == "ERROR")
        warn_cnt = sum(1 for f in all_findings if f.severity == "WARN")
        return {
            "oosg_v1_present": self.oosg.present,
            "oosg_version": self.oosg.version if self.oosg.present else 0,
            "tile_type_source": self.tile_type_source,
            "maps_checked": len(map_ids),
            "elapsed_sec": round(time.perf_counter() - t0, 3),
            "error_count": err_cnt,
            "warning_count": warn_cnt,
            "maps": summaries,
            "findings": [f.to_dict() for f in all_findings],
        }


def _collision_rgba(tt: int) -> tuple[int, int, int, int]:
    """Color-coded semi-transparent 8x8 overlay RGBA for one OverworldTileTypes byte."""
    if tt in PIT_SET:
        return (40, 110, 255, 105)      # Blue = pit / sky void ($20)
    if tt in STAIR_SET:
        return (255, 210, 30, 145)      # Gold = stairs ($22)
    if tt in WATER_SET:
        return (0, 220, 240, 120)       # Cyan = water ($08/$09)
    if tt in WALKABLE_SET:
        return (40, 225, 95, 95)        # Green = walkable ($00/$48/$64/$65)
    if tt in SOLID_SET:
        return (245, 45, 55, 130)       # Red = solid / cliff / wall / railing ($01/$02/$27/$43)
    return (210, 95, 255, 120)          # Violet = interactive / ledge / special


def render_collision_overlay_sheet(
    rom_path: Path,
    auditor: OverworldTileIntegrityAuditor,
    map_ids: list[int],
    out_path: Path,
    *,
    z3ed_bin: Path,
    project_context: Path,
    title: str = "OVERWORLD COLLISION-OVER-GRAPHICS VERIFICATION SHEET",
    before_rom_path: Path | None = None,
    before_project_context: Path | None = None,
) -> None:
    """Render high-res color-coded 8x8 collision-over-z3ed-graphics visual proof board."""
    from PIL import Image, ImageDraw, ImageFont

    def load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
        candidates = (
            ["/System/Library/Fonts/Supplemental/Menlo.ttc", "/System/Library/Fonts/SFNSMono.ttf"]
            if not bold
            else ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/Helvetica.ttc"]
        )
        for p in candidates:
            if Path(p).is_file():
                try:
                    return ImageFont.truetype(p, size)
                except Exception:
                    pass
        return ImageFont.load_default()

    f_title = load_font(22, bold=True)
    f_sub = load_font(14, bold=False)
    f_hdr = load_font(15, bold=True)
    f_lbl = load_font(12, bold=False)

    import overworld_region_board as renderer
    rendered = renderer.render_grid_screens(
        rom_path, auditor.ctx, [map_ids], cell_px=512,
        z3ed_bin=z3ed_bin, project_context=project_context,
    )

    # Build overlaid 512x512 tiles
    overlaid: dict[int, Image.Image] = {}
    map_stats: dict[int, tuple[int, int]] = {}
    for m in map_ids:
        base = rendered[m].copy()
        ov = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        grid = auditor.ctx.screen_grid(m)
        for ty in range(32):
            for tx in range(32):
                ws = auditor.ctx.tile16_words(m, grid[ty][tx])
                for q, w in enumerate(ws):
                    tt = auditor.map_tile_type(m, w)
                    sx = tx * 16 + (q & 1) * 8
                    sy = ty * 16 + (q >> 1) * 8
                    od.rectangle([sx, sy, sx + 7, sy + 7], fill=_collision_rgba(tt))
        # Subtle 16x16 grid accent on solid railings / entrance highlights
        for etx, ety in auditor.entrances_by_map.get(m, set()):
            od.rectangle([etx * 16, ety * 16, etx * 16 + 15, ety * 16 + 15], outline=(255, 255, 0, 255), width=2)
        comp = Image.alpha_composite(base, ov).convert("RGB")
        overlaid[m] = comp
        summ, _ = auditor.audit_map(m)
        map_stats[m] = (summ["errors"], summ["warnings"])

    cols = 4 if len(map_ids) >= 4 else max(1, len(map_ids))
    rows = (len(map_ids) + cols - 1) // cols
    cell = 400
    pad = 14
    hdr_h = 30
    top_h = 92
    callout_h = 280 if (before_rom_path is not None and 0x8E in map_ids) else 0
    total_w = cols * cell + (cols + 1) * pad
    total_h = top_h + rows * (cell + hdr_h + pad) + callout_h + pad

    board = Image.new("RGB", (total_w, total_h), (14, 18, 28))
    draw = ImageDraw.Draw(board)
    draw.rectangle([0, 0, total_w, top_h], fill=(20, 26, 40))
    draw.text((16, 10), title, fill=(255, 228, 130), font=f_title)
    draw.text(
        (16, 38),
        f"ROM: {rom_path.name}  |  OOSG v1: {'ACTIVE' if auditor.oosg.present else 'OFF'}  |  "
        f"Collision Source: {auditor.tile_type_source}  |  Maps: {', '.join(f'${m:02X}' for m in map_ids)}",
        fill=(185, 215, 245),
        font=f_sub,
    )

    # Legend bar (exact pixel-measured widths via textbbox)
    legend_items = [
        ((40, 225, 95), "Walkable ($00/$48)"),
        ((255, 210, 30), "Stairs ($22)"),
        ((245, 45, 55), "Solid / Cliff / Rail ($01/$02/$27/$43)"),
        ((40, 110, 255), "Sky Pit / Void ($20)"),
        ((0, 220, 240), "Water ($08/$09)"),
        ((210, 95, 255), "Special / Ledge"),
        ((255, 255, 0), "Entrance Trigger"),
    ]
    lx = 16
    ly = 64
    for rgb, lbl in legend_items:
        draw.rectangle([lx, ly, lx + 14, ly + 14], fill=rgb, outline=(230, 235, 245))
        draw.text((lx + 20, ly), lbl, fill=(225, 232, 245), font=f_lbl)
        tb = draw.textbbox((0, 0), lbl, font=f_lbl)
        lx += 20 + (tb[2] - tb[0]) + 26

    map_names = {
        0x84: "Wind Tribe Basin (Wide W)",
        0x85: "Wind Tribe Temple (Wide E)",
        0x86: "Loomi Sky Village",
        0x87: "Aeranima Spire (D8)",
        0x8C: "Sky Soaring Sanctuary",
        0x8D: "Sky West Causeway Hub",
        0x8E: "Sky Crossroads Hub",
        0x8F: "Sky Spire Approach",
    }

    for idx, m in enumerate(map_ids):
        r, c = divmod(idx, cols)
        x0 = pad + c * (cell + pad)
        y0 = top_h + pad + r * (cell + hdr_h + pad)
        errs, warns = map_stats[m]
        badge_col = (60, 220, 120) if errs == 0 else (255, 80, 80)
        badge_txt = f"PASS ({errs}E/{warns}W)" if errs == 0 else f"FAIL ({errs}E/{warns}W)"
        draw.rectangle([x0, y0, x0 + cell, y0 + hdr_h], fill=(28, 36, 56))
        draw.text((x0 + 8, y0 + 6), f"${m:02X} {map_names.get(m, '')}", fill=(240, 245, 255), font=f_hdr)
        draw.text((x0 + cell - 118, y0 + 7), badge_txt, fill=badge_col, font=f_lbl)
        thumb = overlaid[m].resize((cell, cell), Image.Resampling.NEAREST)
        board.paste(thumb, (x0, y0 + hdr_h))
        draw.rectangle([x0, y0, x0 + cell, y0 + hdr_h + cell], outline=(70, 85, 115), width=1)

    # Optional Before vs After 0x317 / 0x8EA / 0x8ED Bridge-Rail Fix Zoom Callout
    if callout_h > 0 and before_rom_path is not None:
        bef_aud = OverworldTileIntegrityAuditor(before_rom_path.read_bytes(), root=auditor.root)
        cy0 = top_h + rows * (cell + hdr_h + pad) + pad
        draw.rectangle([pad, cy0, total_w - pad, cy0 + callout_h - pad], fill=(22, 28, 44), outline=(95, 125, 170), width=2)
        draw.text(
            (pad + 14, cy0 + 8),
            "Sky Crossroads collision · $8E · tiles x=20–28, y=13–18",
            fill=(255, 225, 120),
            font=f_hdr,
        )
        # Render $8E crop (x=21..29 -> px 336..464, y=13..19 -> px 208..304) = 128x96 -> 3x = 384x288 (fit 2x = 256x192? 1.6x)
        crop_box = (20 * 16, 13 * 16, 29 * 16, 19 * 16)  # 144x96 px
        before_8e = renderer.render_grid_screens(
            before_rom_path, bef_aud.ctx, [[0x8E]], cell_px=512,
            z3ed_bin=z3ed_bin, project_context=before_project_context,
        )[0x8E]

        def make_crop(aud: OverworldTileIntegrityAuditor, base: Image.Image) -> Image.Image:
            ov = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
            od = ImageDraw.Draw(ov)
            g = aud.ctx.screen_grid(0x8E)
            for ty in range(13, 19):
                for tx in range(20, 29):
                    ws = aud.ctx.tile16_words(0x8E, g[ty][tx])
                    for q, w in enumerate(ws):
                        tt = aud.map_tile_type(0x8E, w)
                        sx = tx * 16 + (q & 1) * 8
                        sy = ty * 16 + (q >> 1) * 8
                        od.rectangle([sx, sy, sx + 7, sy + 7], fill=_collision_rgba(tt))
            comp = Image.alpha_composite(base, ov).convert("RGB")
            return comp.crop(crop_box).resize((288, 192), Image.Resampling.NEAREST)

        bef_crop = make_crop(bef_aud, before_8e)
        aft_crop = make_crop(auditor, rendered[0x8E])
        bx1 = pad + 18
        bx2 = bx1 + 312
        bhdr_y = cy0 + 36
        by = bhdr_y + 24

        draw.rectangle([bx1, bhdr_y, bx1 + 288, by], fill=(55, 24, 30), outline=(255, 90, 90), width=1)
        draw.text((bx1 + 8, bhdr_y + 5), f"Before · {before_rom_path.name}", fill=(255, 130, 130), font=f_lbl)
        board.paste(bef_crop, (bx1, by))
        draw.rectangle([bx1, by, bx1 + 288, by + 192], outline=(255, 90, 90), width=2)

        draw.rectangle([bx2, bhdr_y, bx2 + 288, by], fill=(20, 52, 34), outline=(70, 235, 130), width=1)
        draw.text((bx2 + 8, bhdr_y + 5), f"After · {rom_path.name}", fill=(120, 255, 160), font=f_lbl)
        board.paste(aft_crop, (bx2, by))
        draw.rectangle([bx2, by, bx2 + 288, by + 192], outline=(70, 235, 130), width=2)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path)


def parse_map_list(region: str, maps_arg: str | None) -> list[int]:
    if maps_arg:
        out: list[int] = []
        for tok in maps_arg.split(","):
            s = tok.strip()
            if not s:
                continue
            out.append(int(s[1:], 16) if s.startswith("$") else int(s, 0))
        return out
    if region == "sky":
        return list(SKY_MAPS)
    if region == "neighbors":
        return list(NEIGHBOR_MAPS)
    if region == "all-maps":
        return list(range(0x00, 0xC0))
    return list(ALL_TARGET_MAPS)


def _finding_key(f: dict[str, Any]) -> str:
    return f"{f.get('map')}|{f.get('severity')}|{f.get('code')}"


def apply_baseline_ratchet(
    report: dict[str, Any], baseline_path: Path | None, write_baseline: bool = False
) -> dict[str, Any]:
    findings = list(report.get("findings", []))
    current_keys = sorted({_finding_key(f) for f in findings})
    if write_baseline and baseline_path is not None:
        baseline_path.parent.mkdir(parents=True, exist_ok=True)
        baseline_path.write_text(
            json.dumps({"schema": "oracle.ow_tile_integrity_baseline.v1", "keys": current_keys}, indent=2) + "\n",
            encoding="utf-8",
        )
    if baseline_path is not None:
        if not baseline_path.is_file():
            raise FileNotFoundError(f"Baseline file not found: {baseline_path}")
        base_doc = json.loads(baseline_path.read_text(encoding="utf-8"))
        if not isinstance(base_doc, dict) or not isinstance(base_doc.get("keys", []), list):
            raise ValueError(f"Invalid baseline JSON structure in {baseline_path}")
        base_keys = {str(k) for k in base_doc.get("keys", [])}
        new_findings = [f for f in findings if _finding_key(f) not in base_keys]
        resolved_keys = sorted(base_keys - set(current_keys))
        report["ratchet"] = {
            "baseline": str(baseline_path),
            "baselined_count": len(findings) - len(new_findings),
            "new_count": len(new_findings),
            "new_error_count": sum(1 for f in new_findings if f.get("severity") == "ERROR"),
            "resolved_count": len(resolved_keys),
            "resolved_keys": resolved_keys,
            "new_findings": new_findings,
        }
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Deterministic, fail-closed Overworld Tile16/Tile8/Collision/OOSG integrity gate."
    )
    ap.add_argument("--rom", type=Path, required=True, help="Path to compiled or staged SFC ROM")
    ap.add_argument("--region", choices=("sky", "neighbors", "all", "all-maps"), default="sky", help="Target map region (default: sky; all-maps = all 192 maps 0x00..0xBF)")
    ap.add_argument("--baseline", type=Path, default=None, help="Optional ratchet baseline JSON (only new findings fail)")
    ap.add_argument("--write-baseline", action="store_true", help="Write current findings to --baseline path")
    ap.add_argument("--maps", type=str, default=None, help="Explicit comma-separated map IDs (e.g. 0x84,0x85,0x87)")
    ap.add_argument("--catalog", type=Path, default=None, help="Optional sky_cloud_cliffs_catalog.json override")
    ap.add_argument("--source-sheets", type=Path, default=None, help="Optional source_sprite_sheets.json override")
    ap.add_argument("--sky-tile-types-asm", type=Path, default=None, help="Optional Overworld/sky_tile_types.asm override")
    ap.add_argument("--use-source-tile-types", action="store_true", help="Force parsing sky_tile_types.asm instead of compiled ROM table")
    ap.add_argument("--json", action="store_true", help="Print JSON report to stdout")
    ap.add_argument("--out-json", type=Path, default=None, help="Write JSON report to file")
    ap.add_argument("--strict-warnings", action="store_true", help="Exit non-zero if any warnings are emitted")
    ap.add_argument("--render-collision-overlay", type=Path, default=None, help="Optional PNG output for color-coded collision-over-graphics board")
    ap.add_argument("--before-project-context", type=Path, help="Matching descriptor for the comparison ROM")
    ap.add_argument("--before-rom", type=Path, default=None, help="Optional unfixed ROM for zoomed Before/After callout on overlay sheet")
    ap.add_argument("--z3ed", type=Path, default=None, help="Path to z3ed binary for --render-collision-overlay")
    ap.add_argument("--project-context", type=Path, default=None, help="Path to .yaze project context for Bank $45 z3ed rendering")
    args = ap.parse_args(argv)
    if args.write_baseline and args.baseline is None:
        ap.error("--write-baseline requires --baseline <path>")

    rom_bytes = sic.load_rom_bytes(args.rom)
    auditor = OverworldTileIntegrityAuditor(
        rom_bytes,
        root=ROOT,
        catalog_path=args.catalog,
        source_sheets_path=args.source_sheets,
        sky_tile_types_asm=args.sky_tile_types_asm,
        use_source_tile_types=args.use_source_tile_types,
    )
    map_ids = parse_map_list(args.region, args.maps)
    report = auditor.audit_maps(map_ids)
    if args.baseline is not None:
        try:
            report = apply_baseline_ratchet(report, args.baseline, write_baseline=args.write_baseline)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(f"check_overworld_tile_integrity: {exc}", file=sys.stderr)
            return 2

    if args.render_collision_overlay is not None:
        render_collision_overlay_sheet(
            args.rom,
            auditor,
            map_ids,
            args.render_collision_overlay,
            z3ed_bin=args.z3ed,
            project_context=args.project_context,
            before_rom_path=args.before_rom,
            before_project_context=args.before_project_context,
        )

    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        oosg_ver = report.get("oosg_version", 1 if report.get("oosg_v1_present") else 0)
        oosg_lbl = f"v{oosg_ver}" if oosg_ver else "OFF"
        print(
            f"[*] Overworld Tile Integrity ({args.rom.name}): "
            f"{report['maps_checked']} maps | OOSG={oosg_lbl} | "
            f"tt_src={report['tile_type_source']} | "
            f"errors={report['error_count']} warnings={report['warning_count']} | "
            f"elapsed={report.get('elapsed_sec', 0.0):.2f}s"
        )
        if "ratchet" in report:
            r = report["ratchet"]
            print(
                f"    Ratchet ({r['baseline']}): baselined={r['baselined_count']} "
                f"new={r['new_count']} (new_errors={r['new_error_count']}) "
                f"resolved={r['resolved_count']}"
            )
            for f in r["new_findings"]:
                print(f"    [NEW {f['severity']}] {f['map']} {f['code']}: {f['message']}")
        else:
            for m in report["maps"]:
                status = "PASS" if m["errors"] == 0 else "FAIL"
                print(
                    f"  [{status}] {m['map']} (p={m['parent']} w={m['world']} anim={m['anim']} "
                    f"pal={m['palette']['main']}/{m['palette']['pset']}): "
                    f"{m['errors']}E {m['warnings']}W"
                )
            for f in report["findings"]:
                print(f"    [{f['severity']}] {f['map']} {f['code']}: {f['message']}")

    if "ratchet" in report:
        if report["ratchet"]["new_error_count"] > 0:
            return 1
        if args.strict_warnings and report["ratchet"]["new_count"] > 0:
            return 2
        return 0
    if report["error_count"] > 0:
        return 1
    if args.strict_warnings and report["warning_count"] > 0:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
