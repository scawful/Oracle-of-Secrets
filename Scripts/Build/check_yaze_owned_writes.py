#!/usr/bin/env python3
"""Verify built-vs-base ROM diffs inside yaze-owned tables stay on an allowlist.

Also verifies that LZ2-compressed overworld Map16 tiles pinned by
Data/overworld/kalyxo_boat_placements.asm still match the live base ROM.

This closes Audit Step S and Audit #8 from the yaze unification audit:
  - Any unexpected ASM write into a yaze-owned table (expanded entrances,
    ZSCO pool tables, editor-managed regions, dungeon streams, graphics
    relocation pools, OW area tables, Tile16/Map32 tables, vanilla messages,
    graphics groups, dungeon palette sets, underworld exit tables) fails the
    build loudly with PC/SNES ranges and optional WLA .sym blame.
  - Known intentional build-owned exceptions are declared on an explicit
    allowlist so silent clobbers (like the former ice_rod.asm $0F:85B8 write
    into entrance $77) cannot hide behind approximate source-scan manifests.

Usage:
  python3 Scripts/Build/check_yaze_owned_writes.py \
    --base-rom Roms/oos168.sfc --rom Roms/oos168x.sfc \
    --manifest Roms/hack_manifest.json [--symbols Roms/oos168x.sym] [--json]
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Generate", "Scripts/Tools"):
    _p = str(REPO_ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_org_overlap as coo  # noqa: E402
import version_stamp  # noqa: E402


def snes_to_pc(address: int | str) -> int:
    val = int(address, 16) if isinstance(address, str) else int(address)
    return ((val >> 16) & 0x7F) * 0x8000 + (val & 0x7FFF)


def pc_to_snes(pc: int) -> int:
    return ((pc >> 15) << 16) | 0x8000 | (pc & 0x7FFF)


@dataclass(frozen=True)
class AllowlistSpan:
    start_pc: int
    end_pc: int  # exclusive
    owner: str
    reason: str


@dataclass(frozen=True)
class AuditedTable:
    name: str
    start_pc: int
    end_pc: int  # exclusive
    allowlist: tuple[AllowlistSpan, ...] = ()
    note: str = ""


@dataclass(frozen=True)
class WriteViolation:
    table: str
    start_pc: int
    end_pc: int  # exclusive
    base_sample: bytes
    built_sample: bytes
    blame: str = ""

    def format_diagnostic(self) -> str:
        s_snes = pc_to_snes(self.start_pc)
        e_snes = pc_to_snes(max(self.start_pc, self.end_pc - 1))
        n = self.end_pc - self.start_pc
        loc = f" [{self.blame}]" if self.blame else ""
        return (
            f"Unallowlisted write in yaze-owned table '{self.table}': "
            f"PC 0x{self.start_pc:06X}..0x{self.end_pc:06X} "
            f"(${s_snes:06X}..${e_snes:06X}, {n} B): "
            f"{self.base_sample.hex(' ')} -> {self.built_sample.hex(' ')}{loc}"
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "table": self.table,
            "start_pc": f"0x{self.start_pc:06X}",
            "end_pc": f"0x{self.end_pc:06X}",
            "start_snes": f"${pc_to_snes(self.start_pc):06X}",
            "end_snes": f"${pc_to_snes(max(self.start_pc, self.end_pc - 1)):06X}",
            "bytes": self.end_pc - self.start_pc,
            "base_sample": self.base_sample.hex(" "),
            "built_sample": self.built_sample.hex(" "),
            "blame": self.blame,
        }


# Explicit build-owned exceptions inside otherwise yaze-owned vanilla tables.
# Every entry here must map to an audited ASM writer (Audit #10 / #6 / #S).
GFX_MAIN_BLOCKSETS_ALLOWLIST: tuple[AllowlistSpan, ...] = (
    AllowlistSpan(
        0x0060B3, 0x0060BB,
        "Dungeons/sky_tower_graphics.asm",
        "SkyMainGroup08 ($00:E0B3..$00:E0BA, build-owned Sky Tower main blockset)",
    ),
)

GFX_ROOM_BLOCKSETS_ALLOWLIST: tuple[AllowlistSpan, ...] = (
    AllowlistSpan(
        0x005DBF, 0x005DC3,
        "Dungeons/sky_tower_graphics.asm + Dungeons/sky_room_sky.asm",
        "SkySecondaryGroup0A ($00:DDBF..$00:DDC2, build-owned Sky room blockset)",
    ),
    AllowlistSpan(
        0x005DF3, 0x005E07,
        "Dungeons/Data/kits/kits.asm",
        "Wall-kit spare blockset rows $17-$1B ($00:DDF3..$00:DE06)",
    ),
)

DUNGEON_PALETTE_SETS_ALLOWLIST: tuple[AllowlistSpan, ...] = (
    AllowlistSpan(
        0x075480, 0x075484,
        "Dungeons/sky_tower_graphics.asm",
        "SkyPaletteSet08 ($0E:D480..$0E:D483, build-owned Sky palette set)",
    ),
)

UNDERWORLD_EXIT_DATA_ALLOWLIST: tuple[AllowlistSpan, ...] = (
    AllowlistSpan(0x015ED3, 0x015ED5, "Overworld/ranch_exit_2e_landing.asm", "exit $2E vram_addr"),
    AllowlistSpan(0x015F71, 0x015F73, "Overworld/ranch_exit_2e_landing.asm", "exit $2E vertical_scroll"),
    AllowlistSpan(0x01600F, 0x016011, "Overworld/ranch_exit_2e_landing.asm", "exit $2E horizontal_scroll"),
    AllowlistSpan(0x0160AD, 0x0160AF, "Overworld/ranch_exit_2e_landing.asm", "exit $2E y_coordinate"),
    AllowlistSpan(0x01614B, 0x01614D, "Overworld/ranch_exit_2e_landing.asm", "exit $2E x_coordinate"),
    AllowlistSpan(0x0161E9, 0x0161EB, "Overworld/ranch_exit_2e_landing.asm", "exit $2E camera_trigger_y"),
    AllowlistSpan(0x016287, 0x016289, "Overworld/ranch_exit_2e_landing.asm", "exit $2E camera_trigger_x"),
)

# Conditional-init expanded entrances $8A (Lyra Ship $AD cabin -> room $0126)
# and $8B (Royal Garrison $83/$8B Gatehouse Arch -> Wind-Bell Gallery $0147);
# yield automatically once Yaze saves each entrance into the base ROM.
EXPANDED_ENTRANCES_ALLOWLIST: tuple[AllowlistSpan, ...] = (
    AllowlistSpan(0x078114, 0x078116, "Overworld/entrances.asm", "Ent $8A room ($0126)"),
    AllowlistSpan(0x078650, 0x078658, "Overworld/entrances.asm", "Ent $8A scroll edges"),
    AllowlistSpan(0x078B14, 0x078B16, "Overworld/entrances.asm", "Ent $8A x_scroll ($0C00)"),
    AllowlistSpan(0x078D14, 0x078D16, "Overworld/entrances.asm", "Ent $8A y_scroll ($2510)"),
    AllowlistSpan(0x078F14, 0x078F16, "Overworld/entrances.asm", "Ent $8A y_pos ($25D8)"),
    AllowlistSpan(0x079114, 0x079116, "Overworld/entrances.asm", "Ent $8A x_pos ($0C78)"),
    AllowlistSpan(0x079314, 0x079316, "Overworld/entrances.asm", "Ent $8A cam_y ($0187)"),
    AllowlistSpan(0x079514, 0x079516, "Overworld/entrances.asm", "Ent $8A cam_x ($007F)"),
    AllowlistSpan(0x07968A, 0x07968B, "Overworld/entrances.asm", "Ent $8A blockset ($03)"),
    AllowlistSpan(0x07978A, 0x07978B, "Overworld/entrances.asm", "Ent $8A floor ($00)"),
    AllowlistSpan(0x07988A, 0x07988B, "Overworld/entrances.asm", "Ent $8A dungeon ($FF)"),
    AllowlistSpan(0x07998A, 0x07998B, "Overworld/entrances.asm", "Ent $8A door ($01)"),
    AllowlistSpan(0x079A8A, 0x079A8B, "Overworld/entrances.asm", "Ent $8A ladder_bg ($00)"),
    AllowlistSpan(0x079B8A, 0x079B8B, "Overworld/entrances.asm", "Ent $8A scrolling ($00)"),
    AllowlistSpan(0x079C8A, 0x079C8B, "Overworld/entrances.asm", "Ent $8A scroll_quad ($02)"),
    AllowlistSpan(0x079E14, 0x079E16, "Overworld/entrances.asm", "Ent $8A exit ($0000)"),
    AllowlistSpan(0x079F8A, 0x079F8B, "Overworld/entrances.asm", "Ent $8A music ($12)"),
    AllowlistSpan(0x07A08A, 0x07A08B, "Overworld/entrances.asm", "Ent $8A extra ($00)"),
    AllowlistSpan(0x078116, 0x078118, "Overworld/entrances.asm", "Ent $8B room ($0147)"),
    AllowlistSpan(0x078658, 0x078660, "Overworld/entrances.asm", "Ent $8B scroll edges"),
    AllowlistSpan(0x078B16, 0x078B18, "Overworld/entrances.asm", "Ent $8B x_scroll ($0E00)"),
    AllowlistSpan(0x078D16, 0x078D18, "Overworld/entrances.asm", "Ent $8B y_scroll ($2810)"),
    AllowlistSpan(0x078F16, 0x078F18, "Overworld/entrances.asm", "Ent $8B y_pos ($28D8)"),
    AllowlistSpan(0x079116, 0x079118, "Overworld/entrances.asm", "Ent $8B x_pos ($0E78)"),
    AllowlistSpan(0x079316, 0x079318, "Overworld/entrances.asm", "Ent $8B cam_y ($0087)"),
    AllowlistSpan(0x079516, 0x079518, "Overworld/entrances.asm", "Ent $8B cam_x ($007F)"),
    AllowlistSpan(0x07968B, 0x07968C, "Overworld/entrances.asm", "Ent $8B blockset ($03)"),
    AllowlistSpan(0x07978B, 0x07978C, "Overworld/entrances.asm", "Ent $8B floor ($00)"),
    AllowlistSpan(0x07988B, 0x07988C, "Overworld/entrances.asm", "Ent $8B dungeon ($26)"),
    AllowlistSpan(0x07998B, 0x07998C, "Overworld/entrances.asm", "Ent $8B door ($01)"),
    AllowlistSpan(0x079A8B, 0x079A8C, "Overworld/entrances.asm", "Ent $8B ladder_bg ($00)"),
    AllowlistSpan(0x079B8B, 0x079B8C, "Overworld/entrances.asm", "Ent $8B scrolling ($00)"),
    AllowlistSpan(0x079C8B, 0x079C8C, "Overworld/entrances.asm", "Ent $8B scroll_quad ($00)"),
    AllowlistSpan(0x079E16, 0x079E18, "Overworld/entrances.asm", "Ent $8B exit ($0000)"),
    AllowlistSpan(0x079F8B, 0x079F8C, "Overworld/entrances.asm", "Ent $8B music ($14)"),
    AllowlistSpan(0x07A08B, 0x07A08C, "Overworld/entrances.asm", "Ent $8B extra ($00)"),
    # Abyss Volcanic Cave System ($2A) conditional entrance dungeon_id fixes (yield once Yaze saves $2A).
    AllowlistSpan(0x079818, 0x079819, "Overworld/entrances.asm", "Ent $18 dungeon_id ($2A)"),
    AllowlistSpan(0x079819, 0x07981A, "Overworld/entrances.asm", "Ent $19 dungeon_id ($2A)"),
    AllowlistSpan(0x079824, 0x079825, "Overworld/entrances.asm", "Ent $24 dungeon_id ($2A)"),
    AllowlistSpan(0x07982D, 0x07982E, "Overworld/entrances.asm", "Ent $2D dungeon_id ($2A)"),
)


def _version_stamp_span(base_rom: bytes) -> tuple[AllowlistSpan, ...]:
    """Dynamically locate message $C7 line 2 ([2]..[3]) in base_rom."""
    if len(base_rom) < 0x0E8000:
        return ()
    try:
        start, end = version_stamp.find_message(base_rom, version_stamp.MESSAGE_ID)
    except SystemExit:
        return ()
    body = base_rom[start:end]
    i, l2, l3 = 0, None, None
    while i < len(body):
        b = body[i]
        if b == version_stamp.LINE2 and l2 is None:
            l2 = i
        elif b == version_stamp.LINE3 and l3 is None:
            l3 = i
        i += version_stamp.cmd_length(base_rom, b)
    if l2 is None or l3 is None or l3 <= l2:
        return ()
    return (
        AllowlistSpan(
            start + l2 + 1,
            start + l3,
            "Scripts/Build/version_stamp.py",
            "Message $C7 line 2 build version stamp (v<ver>-<kind><N>)",
        ),
    )


def build_audited_tables(
    base_rom: bytes,
    manifest: dict[str, Any] | None = None,
) -> list[AuditedTable]:
    """Assemble the complete list of yaze-owned tables and their allowlists."""
    rom_len = len(base_rom)
    tables: list[AuditedTable] = [
        AuditedTable(
            "expanded_entrances", 0x078000, 0x07A100,
            allowlist=EXPANDED_ENTRANCES_ALLOWLIST,
            note="$0F:8000-$0F:A0FF",
        ),
        AuditedTable("zsco_pool_tables", 0x140000, 0x141951, note="$28:8000-$28:9950"),
        AuditedTable("ow_area_gfx_pal", 0x007C9C, 0x007D9C, note="$00:FC9C-$00:FD9B"),
        AuditedTable("ow_area_size", 0x01788D, 0x01792D, note="$02:F88D-$02:F92C"),
        AuditedTable(
            "gfx_main_blocksets", 0x006073, 0x00619B,
            allowlist=GFX_MAIN_BLOCKSETS_ALLOWLIST,
            note="$00:E073-$00:E19A",
        ),
        AuditedTable(
            "gfx_room_blocksets", 0x005D97, 0x005EDF,
            allowlist=GFX_ROOM_BLOCKSETS_ALLOWLIST,
            note="$00:DD97-$00:DEDE",
        ),
        AuditedTable(
            "dungeon_palette_sets", 0x075460, 0x075504,
            allowlist=DUNGEON_PALETTE_SETS_ALLOWLIST,
            note="$0E:D460-$0E:D503",
        ),
        AuditedTable(
            "underworld_exit_data", 0x015D8A, 0x0164A6,
            allowlist=UNDERWORLD_EXIT_DATA_ALLOWLIST,
            note="$02:DD8A-$02:E4A5",
        ),
        AuditedTable(
            "vanilla_messages_r1", 0x0E0000, 0x0E8000,
            allowlist=_version_stamp_span(base_rom),
            note="$1C:8000-$1C:FFFF",
        ),
    ]

    if rom_len >= 0x1F0000 and rom_len > 0x02FD28 and base_rom[0x02FD28] != 0x0F:
        tables.append(
            AuditedTable("ow_tile16_expanded", 0x1E8000, 0x1F0000, note="$3D:8000-$3D:FFFF")
        )
    if rom_len >= 0x200000 and rom_len > 0x01772E and base_rom[0x01772E] != 0x04:
        tables.append(
            AuditedTable("ow_map32_expanded", 0x1F0000, 0x200000, note="$3E:8000-$3F:FFFF")
        )

    if manifest:
        for reg in manifest.get("editor_managed_regions", {}).get("regions", []):
            s, e = snes_to_pc(reg["start"]), snes_to_pc(reg["end"])
            tables.append(AuditedTable(f"editor_managed[{reg['start']}..{reg['end']}]", s, e))
        for stream_name, stream in manifest.get("dungeon_stream_regions", {}).items():
            for key in ("data_regions", "allocation_regions"):
                for reg in stream.get(key, []):
                    s, e = snes_to_pc(reg["start"]), snes_to_pc(reg["end"])
                    tables.append(
                        AuditedTable(f"dungeon_stream.{stream_name}.{key}[{reg['start']}..{reg['end']}]", s, e)
                    )
            ptr_tbl = stream.get("pointer_table")
            if ptr_tbl is not None and "pointer_count" in stream:
                width = 3 if stream.get("pointer_encoding") == "long24" else 2
                s = snes_to_pc(ptr_tbl)
                e = s + int(stream["pointer_count"]) * width
                tables.append(AuditedTable(f"dungeon_stream.{stream_name}.pointer_table", s, e))
        for reg in manifest.get("graphics_sheet_regions", {}).get("allocation_regions", []):
            s, e = snes_to_pc(reg["start"]), snes_to_pc(reg["end"])
            allow = (
                (AllowlistSpan(
                    0x2EE000, 0x2EFC00,
                    "Overworld/oosv_overlays.asm",
                    "OOSV v1 relocated subscreen overlay Map32 streams & Unified Overlay Profile Table ($5DE000-$5DFBFF; Config/allocation_ownership.json)",
                ),)
                if s == 0x2EE000 and e == 0x2EFC00
                else ()
            )
            tables.append(AuditedTable(f"gfx_alloc[{reg['start']}..{reg['end']}]", s, e, allowlist=allow))

    return [t for t in tables if 0 <= t.start_pc < t.end_pc <= rom_len]


def _diff_ranges(base_rom: bytes, built_rom: bytes, start_pc: int, end_pc: int) -> list[tuple[int, int]]:
    if base_rom[start_pc:end_pc] == built_rom[start_pc:end_pc]:
        return []
    ranges: list[tuple[int, int]] = []
    i = start_pc
    while i < end_pc:
        if base_rom[i] != built_rom[i]:
            s = i
            while i < end_pc and base_rom[i] != built_rom[i]:
                i += 1
            ranges.append((s, i))
        else:
            i += 1
    return ranges


def _subtract_allowlist(
    diff_ranges: list[tuple[int, int]],
    allowlist: tuple[AllowlistSpan, ...],
) -> tuple[list[tuple[int, int]], int]:
    """Return (disallowed_ranges, allowlisted_byte_count)."""
    if not diff_ranges:
        return [], 0
    if not allowlist:
        return diff_ranges, 0
    allowed_bytes = 0
    disallowed: list[tuple[int, int]] = []
    for ds, de in diff_ranges:
        # Subtract all overlapping allowlist spans from [ds, de).
        cur = [(ds, de)]
        for al in allowlist:
            nxt: list[tuple[int, int]] = []
            for a, b in cur:
                if al.end_pc <= a or al.start_pc >= b:
                    nxt.append((a, b))
                    continue
                ov_s, ov_e = max(a, al.start_pc), min(b, al.end_pc)
                allowed_bytes += ov_e - ov_s
                if a < ov_s:
                    nxt.append((a, ov_s))
                if ov_e < b:
                    nxt.append((ov_e, b))
            cur = nxt
        disallowed.extend(cur)
    return disallowed, allowed_bytes


def _load_sym_blame(symbols_path: Path | None, root: Path) -> list[Any]:
    if symbols_path is None or not symbols_path.is_file():
        return []
    try:
        return coo.extract_slices(symbols_path, root=root, min_bank=0)
    except Exception:
        return []


def _blame_for_range(slices: list[Any], start_pc: int, end_pc: int) -> str:
    hits = []
    for sl in slices:
        if sl.end_pc > start_pc and sl.start_pc < end_pc:
            hits.append(f"{sl.start_file}:{sl.start_line}-{sl.last_line}")
            if len(hits) >= 2:
                break
    return ", ".join(hits)


def check_kalyxo_boat_live_tiles(base_rom: bytes, root: Path = REPO_ROOT) -> list[str]:
    """Verify live base ROM decompressed Map16 tiles match kalyxo_boat_placements.asm."""
    asm_path = root / "Data" / "overworld" / "kalyxo_boat_placements.asm"
    if not asm_path.is_file() or len(base_rom) < 0x200000:
        return []
    text = asm_path.read_text(encoding="utf-8", errors="replace")
    m_bound = re.search(r"(?m)^!KALYXO_BOAT_ENDPOINTS_BOUND\s*=\s*(\d+)", text)
    if not m_bound or int(m_bound.group(1)) != 1:
        return []

    m_docks_tile = re.search(r"(?m)^!Boat_DocksOpenTile\s*=\s*\$([0-9A-Fa-f]+)", text)
    m_island_tile = re.search(r"(?m)^!Boat_IslandOpenTile\s*=\s*\$([0-9A-Fa-f]+)", text)
    calls = re.findall(
        r"^\s*%BoatNativeCache\(\$([0-9A-Fa-f]+),\s*\$[0-9A-Fa-f]+,\s*\$[0-9A-Fa-f]+,\s*\$([0-9A-Fa-f]+),\s*\$([0-9A-Fa-f]+)",
        text,
        re.M,
    )
    if not (m_docks_tile and m_island_tile and len(calls) >= 2):
        return ["kalyxo_boat_placements.asm: unable to parse boat endpoint constants/caches"]

    expected_tiles = [int(m_docks_tile.group(1), 16), int(m_island_tile.group(1), 16)]
    labels = ["Boat_DocksCache", "Boat_IslandCache"]

    import check_overworld_seams as cos  # noqa: E402

    ctx = cos.OverworldContext(base_rom, root=root)
    errors: list[str] = []
    for idx in range(2):
        area = int(calls[idx][0], 16)
        wy = int(calls[idx][1], 16)
        wx = int(calls[idx][2], 16)
        parent, _sz, grid = ctx.area_grid(area)
        local_m = parent & 0x3F
        # Match Overworld/kalyxo_boat.asm Boat_TryBoard Map16 transform (+12 Y, +8 X).
        tx = (wx - (local_m % 8) * 512 + 8) // 16
        ty = (wy - (local_m // 8) * 512 + 12) // 16
        if not (0 <= ty < len(grid) and 0 <= tx < len(grid[0])):
            errors.append(
                f"{labels[idx]} (area ${area:02X}): snapped tile ({tx},{ty}) is out of bounds "
                f"for {len(grid[0])}x{len(grid)} area grid"
            )
            continue
        actual = grid[ty][tx]
        expected = expected_tiles[idx]
        if actual != expected:
            errors.append(
                f"{labels[idx]} (area ${area:02X} tile ({tx},{ty})): base ROM Map16 tile is "
                f"${actual:04X}, expected ${expected:04X} (update kalyxo_boat_placements.asm or restore pier tile in yaze)"
            )
    return errors


def audit_yaze_owned_writes(
    *,
    base_rom_path: Path,
    rom_path: Path,
    manifest_path: Path | None = None,
    symbols_path: Path | None = None,
    root: Path = REPO_ROOT,
    check_boat_tiles: bool = True,
) -> dict[str, Any]:
    base_rom = base_rom_path.read_bytes()
    built_rom = rom_path.read_bytes()
    if len(base_rom) != len(built_rom):
        raise ValueError(
            f"ROM size mismatch: base {len(base_rom)} B vs built {len(built_rom)} B"
        )

    manifest = json.loads(manifest_path.read_text()) if manifest_path and manifest_path.is_file() else None
    tables = build_audited_tables(base_rom, manifest)
    slices = _load_sym_blame(symbols_path, root)

    violations: list[WriteViolation] = []
    table_summaries: list[dict[str, Any]] = []
    total_allowlisted_bytes = 0

    for tbl in tables:
        diffs = _diff_ranges(base_rom, built_rom, tbl.start_pc, tbl.end_pc)
        disallowed, allow_bytes = _subtract_allowlist(diffs, tbl.allowlist)
        total_allowlisted_bytes += allow_bytes
        disallowed_bytes = sum(b - a for a, b in disallowed)
        table_summaries.append({
            "name": tbl.name,
            "start_pc": f"0x{tbl.start_pc:06X}",
            "end_pc": f"0x{tbl.end_pc:06X}",
            "allowlisted_diff_bytes": allow_bytes,
            "disallowed_diff_bytes": disallowed_bytes,
        })
        for s, e in disallowed:
            violations.append(WriteViolation(
                table=tbl.name,
                start_pc=s,
                end_pc=e,
                base_sample=base_rom[s:min(e, s + 8)],
                built_sample=built_rom[s:min(e, s + 8)],
                blame=_blame_for_range(slices, s, e),
            ))

    boat_errors = check_kalyxo_boat_live_tiles(base_rom, root=root) if check_boat_tiles else []

    return {
        "tool": "oos-yaze-owned-writes",
        "schema_version": 1,
        "base_rom": str(base_rom_path),
        "rom": str(rom_path),
        "manifest": str(manifest_path) if manifest_path else None,
        "tables_checked": len(tables),
        "allowlisted_diff_bytes": total_allowlisted_bytes,
        "violation_count": len(violations),
        "boat_error_count": len(boat_errors),
        "violations": [v.to_dict() for v in violations],
        "boat_errors": boat_errors,
        "tables": table_summaries,
        "_violation_objects": violations,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-rom", required=True, type=Path, help="Editable base ROM")
    parser.add_argument("--rom", required=True, type=Path, help="Compiled/patched ROM")
    parser.add_argument("--manifest", type=Path, default=None, help="hack_manifest.json")
    parser.add_argument("--symbols", type=Path, default=None, help="Optional WLA .sym for ASM blame")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="Repository root")
    parser.add_argument("--skip-boat-tiles", action="store_true", help="Skip live Map16 boat tile parity check")
    parser.add_argument("--json", action="store_true", dest="print_json", help="Emit JSON report")
    args = parser.parse_args(argv)

    report = audit_yaze_owned_writes(
        base_rom_path=args.base_rom,
        rom_path=args.rom,
        manifest_path=args.manifest,
        symbols_path=args.symbols,
        root=args.root,
        check_boat_tiles=not args.skip_boat_tiles,
    )
    vobjs: list[WriteViolation] = report.pop("_violation_objects")

    if args.print_json:
        print(json.dumps(report, indent=2))
    else:
        for v in vobjs:
            print(f"[-] {v.format_diagnostic()}", file=sys.stderr)
        for err in report["boat_errors"]:
            print(f"[-] Boat tile parity: {err}", file=sys.stderr)
        if not vobjs and not report["boat_errors"]:
            print(
                f"[+] Yaze-owned table diff check clean ({report['tables_checked']} tables, "
                f"{report['allowlisted_diff_bytes']} B allowlisted, 0 unallowlisted)."
            )

    return 1 if (vobjs or report["boat_errors"]) else 0


if __name__ == "__main__":
    sys.exit(main())
