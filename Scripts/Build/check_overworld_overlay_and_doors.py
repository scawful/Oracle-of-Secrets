#!/usr/bin/env python3
"""Read-only ROM audit for Overworld subscreen/weather overlays and door hoods.

Checks two classes of silent visual regressions at build time:

1. Subscreen / Weather Overlay Slot-Invariance Audit:
   - Global weather overlay `0x9F` (Rain) can appear on all 64 Light World areas
     (`0x00..0x3F`, plus any area explicitly referencing `0x9F` in the overlay
     table). Because LW areas swap BG Slots 0..6 for custom tilesets (e.g.
     Wayward Village), every Tile8 quadrant drawn by `0x9F`'s Tile16s MUST live
     in Slot 7 (`0x1C0..0x1FF`), and every host area MUST resolve Slot 7 to
     sheet `0x5B`.
   - For `0x9D` (Alpine Falling Snow) and every other subscreen overlay map
     referenced by OW areas (`0x00..0xBF`), verifies every Tile8 slot used by
     the overlay's Tile16s resolves to the same global sheet (or pixel-identical
     / explicitly baselined companion sheet) across all host OW areas.

2. Overworld Building Entrance Hood Priority Audit:
   - For every OW building/house entrance on Wayward Village (`0x23/0x24/0x2B/0x2C`)
     and every LW/DW (`0x00..0x7F`) entrance where `dy=+1` is a doorway Tile16,
     verifies the `dy=0` hood Tile16s (`dx=0` and `dx=+1`) have SNES priority
     `P != 0000` so Link walks behind the doorway lintel/hood cleanly.
   - Explicitly allowlists ground hatches (e.g. `E43` Tavern Back on `0x2C`).

Usage:
    python3 Scripts/Build/check_overworld_overlay_and_doors.py --rom <path>
    python3 Scripts/Build/check_overworld_overlay_and_doors.py --rom <path> [--root <repo>] [--json] [--verbose]
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import struct
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Tools"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_overworld_tile_integrity as coti  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
from special_overworld_resources import _oosv_overlay_tile16_set  # noqa: E402

# Pool_OverlayTable in ZSCustomOverworld ($28:8340 -> PC 0x140340, 160 u16 entries for $00..$9F).
PC_POOL_OVERLAY_TABLE = 0x140340
POOL_OVERLAY_COUNT = 0xA0

RAIN_OVERLAY_ID = 0x9F
SNOW_OVERLAY_ID = 0x9D
RAIN_REQUIRED_SLOT = 7
RAIN_REQUIRED_SHEET = 0x5B

# Allowed Tile8 slots per non-0x9F subscreen overlay.
# 0x9F Rain is enforced separately via RAIN_REQUIRED_SLOT (Slot 7 == 0x5B);
# 0x96 Pyramid/Red Rock is a full 8-slot backdrop and uses sheet invariance only.
OVERLAY_ALLOWED_SLOTS: dict[int, frozenset[int]] = {
    0x93: frozenset({1}),
    0x94: frozenset({7}),
    0x95: frozenset({1, 5}),
    0x97: frozenset({3, 5}),
    0x9D: frozenset({3, 5}),
    0x9E: frozenset({4}),
}

# Default Alpine biome areas from Overworld/weather_dynamic.asm (Weather_BiomeClass == !WB_ALPINE = 3).
DEFAULT_ALPINE_AREAS: tuple[int, ...] = (0x05, 0x06, 0x07)

# Wayward Village physical screens (parent 0x23, 2x2 large area).
WAYWARD_PHYSICAL_MAPS: frozenset[int] = frozenset({0x23, 0x24, 0x2B, 0x2C})

# Explicitly allowlisted ground hatches (not upright building doorways with overhead hoods).
# Keyed by (physical_map_id, entrance_id).
ALLOWLISTED_GROUND_HATCHES: dict[tuple[int, int], str] = {
    (0x2C, 0x43): "E43 Tavern Back ground hatch (not an upright building doorway)",
}

# Known non-0x9F overlay (overlay_id, slot) companion sheet sets.
# On compiled ROMs with OOSG present, pixel equality is verified directly; on
# editable base ROMs (where OOSG sheets $DF..$FE are not yet packed), these
# exact audited sheet sets represent verified OOSG clones or documented
# pre-existing baselines so any NEW slot or NEW divergent sheet hard-fails.
KNOWN_OVERLAY_SLOT_EQUIVALENCES: dict[tuple[int, int], tuple[frozenset[int], str]] = {
    (0x94, 7): (
        frozenset({0xF1, 0xE2}),
        "Sky $87 OOSG sheet $E2 preserves all $94 cloud Tile8 chars from $F1 (0 px diffs)",
    ),
    (0x95, 5): (
        frozenset({0x2E, 0xE9}),
        "Glacia $06 OOSG sheet $E9 preserves all $95 sky Tile8 chars from $2E (0 px diffs)",
    ),
    (0x9E, 4): (
        frozenset({0x57, 0xEA}),
        "Mushroom Grotto $10 OOSG sheet $EA preserves all $9E canopy Tile8 chars from $57 (0 px diffs)",
    ),
    (0x9D, 3): (
        frozenset({0x3D, 0xE8}),
        "Glacia $06 OOSG sheet $E8 preserves $9D char $0FE from $3D (0 px diffs)",
    ),
    (0x9D, 5): (
        frozenset({0x2E, 0xE9}),
        "Pre-existing baseline: Alpine $06 loads Glacia OOSG $E9 alongside $05/$07 $2E",
    ),
    (0x97, 5): (
        frozenset({0x45, 0x48}),
        "Pre-existing baseline: Master Sword grove $80 loads $45 alongside Korok Cove $48",
    ),
}

# Doorway Tile16 IDs at dy=+1 (left half of 2-tile doorway directly under the
# entrance trigger tile at dy=0) across LW/DW buildings, houses, and arched caves.
DOORWAY_TILE16_IDS: frozenset[int] = frozenset({
    # Closed overworld doors (Overworld/door_pattern_lookup.asm & check_tile16_pins.CLOSED_DOOR_PAIRS)
    0x00FB,  # house_door
    0x05D8,  # house_door_pal7
    0x075D,  # house_door_pal6
    0x0B82,  # kalyxo_boat_cabin
    # Open house / building / temple doorways
    0x0B06,  # Wayward E61 open house doorway
    0x0749,  # open house doorway (E65@0x16, E6B@0x2D)
    0x0CA7,  # Ranch / DW house doorway (E4C@0x22, E66@0x58/0x5F, E68@0x5C)
    0x0359,  # building doorway (E5D@0x0E)
    0x0467,  # castle / temple doorway (E0A/E28/E2B@0x0B)
    0x04E7,  # castle / temple doorway (E11/E2A/E32@0x0B/0x0C)
    0x090D,  # DW building doorway (E62@0x4B, E6F@0x53)
    0x02E6,  # DW building doorway (E0F/E10@0x56, E4A@0x4F)
    0x0A25,  # building/shrine doorway (E12@0x02)
    0x0A91,  # building/shrine doorway (E15@0x2F)
    0x02A2,  # DW entrance doorway (E2D@0x41)
    0x058F,  # entrance doorway (E25@0x1F)
    0x0544,  # entrance doorway (E45@0x26)
    0x0056,  # tree/hut doorway (E2C@0x18)
    0x0CCF,  # DW doorway (E76@0x40)
    0x0E21,  # DW doorway (E3C/E54@0x70)
    # Arched cave doorways with overhead hoods
    0x00E4,  # standard cave doorway
    0x0AD8,  # Wayward E1C cave doorway
    0x0223,  # cave doorway (E2F@0x2E)
    0x0E03,  # mountain cave doorway (0x03..0x07)
    0x0E40,  # DW mountain cave doorway (0x43..0x57)
    0x02B0,  # water cave doorway (0x0F/0x15/0x1E/0x1F)
})


@dataclass
class AuditFinding:
    check: str
    code: str
    message: str
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "check": self.check,
            "code": self.code,
            "message": self.message,
            "details": self.details,
        }


def parse_alpine_areas_from_asm(root: Path) -> list[int]:
    """Parse `!WB_ALPINE` (value 3) areas from Overworld/weather_dynamic.asm if available."""
    asm_path = root / "Overworld" / "weather_dynamic.asm"
    if not asm_path.is_file():
        return list(DEFAULT_ALPINE_AREAS)
    text = asm_path.read_text(encoding="utf-8", errors="replace")
    m = re.search(
        r"Weather_BiomeClass:(.*?)Weather_BiomeClassEnd:",
        text,
        flags=re.DOTALL,
    )
    if not m:
        return list(DEFAULT_ALPINE_AREAS)
    values: list[int] = []
    for raw_line in m.group(1).splitlines():
        code = raw_line.split(";", 1)[0].strip()
        if not code.lower().startswith("db "):
            continue
        for tok in code[3:].split(","):
            tok = tok.strip()
            if tok.startswith("$"):
                values.append(int(tok[1:], 16))
            elif tok.isdigit():
                values.append(int(tok))
    if len(values) != 0xC0:
        return list(DEFAULT_ALPINE_AREAS)
    alpine = [area for area, biome in enumerate(values) if biome == 3]
    return alpine if alpine else list(DEFAULT_ALPINE_AREAS)


def collect_overlay_hosts(
    rom: bytes,
    aud: coti.OverworldTileIntegrityAuditor,
    root: Path,
) -> dict[int, list[int]]:
    """Map each referenced subscreen/weather overlay map ID -> sorted list of host OW areas."""
    hosts_by_overlay: dict[int, set[int]] = {}

    # 1. Pool_OverlayTable ($00..$9F) and Lyra native overlay table ($00..$BF if present).
    native_ov_base = aud.tables.get("overlay")
    area_count = 0xC0 if native_ov_base is not None else POOL_OVERLAY_COUNT
    for area in range(area_count):
        if native_ov_base is not None:
            off = native_ov_base + area * 2
        else:
            off = PC_POOL_OVERLAY_TABLE + area * 2
        if off + 2 > len(rom):
            continue
        ov = struct.unpack_from("<H", rom, off)[0]
        if ov in (0x00FF, 0xFFFF) or ov >= 0xC0:
            continue
        if ov == area:
            # Self-reference on the overlay map itself (e.g. 0x94 -> 0x94) is not a playable host.
            continue
        hosts_by_overlay.setdefault(ov, set()).add(area)

    # 2. Global weather overlays:
    #    - 0x9F Rain can display on all 64 Light World areas (Part 0 storm / Song of Storms / ambient).
    hosts_by_overlay.setdefault(RAIN_OVERLAY_ID, set()).update(range(0x00, 0x40))
    #    - 0x9D Snow displays on Alpine biome areas during ambient snow tiers 2-3.
    hosts_by_overlay.setdefault(SNOW_OVERLAY_ID, set()).update(parse_alpine_areas_from_asm(root))

    return {ov: sorted(hosts) for ov, hosts in sorted(hosts_by_overlay.items())}


def _sheets_pixel_identical_on_chars(
    aud: coti.OverworldTileIntegrityAuditor,
    world_sheets: set[tuple[int, int]],
    chars: set[int],
) -> bool:
    """Return True if all (world, sheet) pairs decode cleanly and match on every char in `chars`."""
    decoded: list[list[tuple[int, ...]]] = []
    for world, sid in sorted(world_sheets):
        if sid >= 0xDF and not aud.oosg.present:
            return False
        tiles, err = aud.decode_sheet(world, sid)
        if tiles is None:
            return False
        decoded.append(tiles)
    if len(decoded) <= 1:
        return True
    ref = decoded[0]
    for other in decoded[1:]:
        for ch in chars:
            local = ch % 64
            if ref[local] != other[local]:
                return False
    return True


def audit_subscreen_overlays(
    rom: bytes,
    aud: coti.OverworldTileIntegrityAuditor,
    root: Path,
) -> tuple[list[AuditFinding], dict[str, Any]]:
    """Audit Tile8 slot invariance across all weather and subscreen overlay maps."""
    ctx = aud.ctx
    t16_base = ctp.tile16_table_pc(rom)
    hosts_by_overlay = collect_overlay_hosts(rom, aud, root)

    findings: list[AuditFinding] = []
    summaries: list[dict[str, Any]] = []

    for ov_id, hosts in hosts_by_overlay.items():
        # The runtime prefers relocated OOSV streams over the same-numbered
        # physical map. Those streams may retain stale Map32 indices after a
        # native map save repacks the dictionary; auditing the physical map
        # alone misses the wrong-tile square patches this draws on overlays.
        try:
            relocated = _oosv_overlay_tile16_set(
                rom, {}, ov_id, map32_cache={"table": ctx.map32_table}
            )
        except (ValueError, IndexError, struct.error) as exc:
            findings.append(AuditFinding(
                check="overlay_slot_invariance", code="overlay_stream_invalid",
                message=f"Overlay 0x{ov_id:02X} runtime stream is invalid: {exc}",
                details={"overlay": f"0x{ov_id:02X}"}))
            continue
        if relocated is None:
            grid = ctp.decode_map16_grid(rom, ov_id, ctx.map32_table, ctx.native_tables)
            unique_t16s = sorted({tid for row in grid for tid in row})
        else:
            unique_t16s = sorted(relocated)

        slot_chars: dict[int, set[int]] = {}
        slot_sample_t16: dict[int, tuple[int, int, int]] = {}  # slot -> (t16, quad, char)
        for tid in unique_t16s:
            off = t16_base + tid * 8
            if off + 8 > len(rom):
                findings.append(
                    AuditFinding(
                        check="overlay_slot_invariance",
                        code="overlay_tile16_oob",
                        message=f"Overlay 0x{ov_id:02X} references out-of-range Tile16 0x{tid:03X}",
                        details={"overlay": f"0x{ov_id:02X}", "tile16": f"0x{tid:03X}"},
                    )
                )
                continue
            words = struct.unpack_from("<4H", rom, off)
            for q, w in enumerate(words):
                ch = w & 0x03FF
                slot = ch // 64
                slot_chars.setdefault(slot, set()).add(ch)
                slot_sample_t16.setdefault(slot, (tid, q, ch))

        ov_summary: dict[str, Any] = {
            "overlay": f"0x{ov_id:02X}",
            "stream_source": "OOSV" if relocated is not None else "physical_map",
            "host_count": len(hosts),
            "tile16_count": len(unique_t16s),
            "slots": {},
        }

        # Strict global weather invariant for 0x9F Rain: Slot 7 (0x5B) ONLY.
        if ov_id == RAIN_OVERLAY_ID:
            for slot, chars in sorted(slot_chars.items()):
                if slot != RAIN_REQUIRED_SLOT:
                    t16_id, quad, sample_ch = slot_sample_t16[slot]
                    findings.append(
                        AuditFinding(
                            check="overlay_slot_invariance",
                            code="rain_overlay_non_slot7",
                            message=(
                                f"Global Rain overlay 0x9F uses non-Slot-7 Tile8 slot {slot} "
                                f"(e.g. Tile16 0x{t16_id:03X} q{quad} char 0x{sample_ch:03X}; "
                                f"{len(chars)} char(s)). Only Slot 7 (sheet 0x5B) is invariant "
                                "across all 64 Light World areas."
                            ),
                            details={
                                "overlay": "0x9F",
                                "slot": slot,
                                "sample_tile16": f"0x{t16_id:03X}",
                                "sample_quad": quad,
                                "chars": [f"0x{c:03X}" for c in sorted(chars)],
                            },
                        )
                    )
            bad_hosts: list[dict[str, Any]] = []
            for h in hosts:
                gfx, _ = aud.resolve_map_gfx(h)
                if gfx[RAIN_REQUIRED_SLOT] != RAIN_REQUIRED_SHEET:
                    bad_hosts.append(
                        {"area": f"0x{h:02X}", "sheet": f"0x{gfx[RAIN_REQUIRED_SLOT]:02X}"}
                    )
            if bad_hosts:
                findings.append(
                    AuditFinding(
                        check="overlay_slot_invariance",
                        code="rain_overlay_slot7_sheet_mismatch",
                        message=(
                            f"Global Rain overlay 0x9F requires Slot 7 == 0x5B on all {len(hosts)} "
                            f"host areas, but {len(bad_hosts)} host(s) diverge: "
                            + ", ".join(f"{b['area']}={b['sheet']}" for b in bad_hosts[:8])
                        ),
                        details={"overlay": "0x9F", "slot": RAIN_REQUIRED_SLOT, "bad_hosts": bad_hosts},
                    )
                )
            ov_summary["slots"]["7"] = {
                "chars": len(slot_chars.get(7, set())),
                "sheets": sorted({f"0x{aud.resolve_map_gfx(h)[0][7]:02X}" for h in hosts}),
            }
            summaries.append(ov_summary)
            continue

        # General slot-invariance check for 0x9D Snow and all Pool_OverlayTable overlays.
        allowed_slots = OVERLAY_ALLOWED_SLOTS.get(ov_id)
        for slot, chars in sorted(slot_chars.items()):
            if slot >= 8:
                t16_id, quad, sample_ch = slot_sample_t16[slot]
                findings.append(
                    AuditFinding(
                        check="overlay_slot_invariance",
                        code="overlay_tile8_slot_oob",
                        message=(
                            f"Overlay 0x{ov_id:02X} references out-of-range Tile8 slot {slot} "
                            f"(Tile16 0x{t16_id:03X} q{quad} char 0x{sample_ch:03X})"
                        ),
                        details={
                            "overlay": f"0x{ov_id:02X}",
                            "slot": slot,
                            "sample_tile16": f"0x{t16_id:03X}",
                        },
                    )
                )
                continue

            sheet_to_hosts: dict[int, list[int]] = {}
            world_sheets: set[tuple[int, int]] = set()
            for h in hosts:
                gfx, _ = aud.resolve_map_gfx(h)
                sid = gfx[slot]
                sheet_to_hosts.setdefault(sid, []).append(h)
                world_sheets.add((aud.map_world(h), sid))

            distinct_sheets = frozenset(sheet_to_hosts.keys())
            ov_summary["slots"][str(slot)] = {
                "chars": len(chars),
                "sheets": [f"0x{s:02X}" for s in sorted(distinct_sheets)],
            }

            if allowed_slots is not None and slot not in allowed_slots:
                t16_id, quad, sample_ch = slot_sample_t16[slot]
                findings.append(
                    AuditFinding(
                        check="overlay_slot_invariance",
                        code="overlay_unexpected_slot",
                        message=(
                            f"Overlay 0x{ov_id:02X} ({ov_summary['stream_source']}) uses unexpected "
                            f"Tile8 Slot {slot} (e.g. Tile16 0x{t16_id:03X} q{quad} char 0x{sample_ch:03X}; "
                            f"{len(chars)} char(s)); allowed slots: {sorted(allowed_slots)}."
                        ),
                        details={
                            "overlay": f"0x{ov_id:02X}",
                            "slot": slot,
                            "allowed_slots": sorted(allowed_slots),
                            "stream_source": ov_summary["stream_source"],
                            "sample_tile16": f"0x{t16_id:03X}",
                            "sample_quad": quad,
                            "chars": [f"0x{c:03X}" for c in sorted(chars)],
                        },
                    )
                )
                continue

            if len(distinct_sheets) <= 1:
                continue

            if _sheets_pixel_identical_on_chars(aud, world_sheets, chars):
                ov_summary["slots"][str(slot)]["note"] = "pixel_identical_across_hosts"
                continue

            eq = KNOWN_OVERLAY_SLOT_EQUIVALENCES.get((ov_id, slot))
            if eq is not None and distinct_sheets <= eq[0]:
                ov_summary["slots"][str(slot)]["note"] = eq[1]
                continue

            t16_id, quad, sample_ch = slot_sample_t16[slot]
            breakdown = ", ".join(
                f"0x{sid:02X}({len(hs)} hosts: "
                + ",".join(f"0x{a:02X}" for a in hs[:4])
                + ("..." if len(hs) > 4 else "")
                + ")"
                for sid, hs in sorted(sheet_to_hosts.items())
            )
            findings.append(
                AuditFinding(
                    check="overlay_slot_invariance",
                    code="overlay_slot_sheet_divergence",
                    message=(
                        f"Overlay 0x{ov_id:02X} uses Tile8 Slot {slot} "
                        f"(e.g. Tile16 0x{t16_id:03X} q{quad} char 0x{sample_ch:03X}), "
                        f"but its {len(hosts)} host OW areas resolve Slot {slot} to "
                        f"different global sheets: {breakdown}"
                    ),
                    details={
                        "overlay": f"0x{ov_id:02X}",
                        "slot": slot,
                        "sample_tile16": f"0x{t16_id:03X}",
                        "sheets": {
                            f"0x{sid:02X}": [f"0x{a:02X}" for a in hs]
                            for sid, hs in sorted(sheet_to_hosts.items())
                        },
                    },
                )
            )

        summaries.append(ov_summary)

    return findings, {
        "overlays_checked": len(hosts_by_overlay),
        "overlays": summaries,
    }


def _read_tile16_priorities(rom: bytes, t16_base: int, tid: int) -> tuple[int, int, int, int]:
    words = struct.unpack_from("<4H", rom, t16_base + tid * 8)
    return (
        (words[0] >> 13) & 1,
        (words[1] >> 13) & 1,
        (words[2] >> 13) & 1,
        (words[3] >> 13) & 1,
    )


def audit_entrance_hood_priorities(
    rom: bytes,
    aud: coti.OverworldTileIntegrityAuditor,
) -> tuple[list[AuditFinding], dict[str, Any]]:
    """Audit dy=0 hood Tile16 priority bits (P != 0000) on OW building/house entrances."""
    ctx = aud.ctx
    t16_base = ctp.tile16_table_pc(rom)
    grid_cache: dict[int, list[list[int]]] = {}

    def get_tile(parent_id: int, lx: int, ly: int) -> tuple[int, int]:
        phys = parent_id + (lx // 32) + (ly // 32) * 8
        grid = grid_cache.get(phys)
        if grid is None:
            grid = ctp.decode_map16_grid(rom, phys, ctx.map32_table, ctx.native_tables)
            grid_cache[phys] = grid
        return phys, grid[ly % 32][lx % 32]

    findings: list[AuditFinding] = []
    checked_entrances: list[dict[str, Any]] = []
    allowlisted_entrances: list[dict[str, Any]] = []

    for ent in sorted(
        ctx.read_entrances(),
        key=lambda e: (e["map_id"], e["local_tile_y"], e["local_tile_x"], e["entrance_id"]),
    ):
        map_id = ent["map_id"]
        if map_id >= 0x80:
            # Scope: Wayward Village and LW/DW (0x00..0x7F) entrances.
            continue
        parent = ent["parent_id"]
        lx = ent["local_tile_x"]
        ly = ent["local_tile_y"]
        eid = ent["entrance_id"]
        if ly + 1 >= 64:
            continue

        phys0, hood_left = get_tile(parent, lx, ly)
        _, door_left = get_tile(parent, lx, ly + 1)

        allow_reason = ALLOWLISTED_GROUND_HATCHES.get((phys0, eid))
        if allow_reason is not None:
            allowlisted_entrances.append(
                {
                    "entrance_id": f"0x{eid:02X}",
                    "phys_map": f"0x{phys0:02X}",
                    "pos": [lx, ly],
                    "reason": allow_reason,
                }
            )
            continue

        is_wayward = phys0 in WAYWARD_PHYSICAL_MAPS
        is_doorway = door_left in DOORWAY_TILE16_IDS
        if not (is_wayward or is_doorway):
            continue

        p_left = _read_tile16_priorities(rom, t16_base, hood_left)
        p_left_str = "".join(str(b) for b in p_left)

        hood_right: int | None = None
        p_right_str: str | None = None
        if lx + 1 < 64:
            _, hood_right = get_tile(parent, lx + 1, ly)
            p_right = _read_tile16_priorities(rom, t16_base, hood_right)
            p_right_str = "".join(str(b) for b in p_right)
        else:
            p_right = (1, 1, 1, 1)

        entry_info = {
            "entrance_id": f"0x{eid:02X}",
            "ow_ent_index": ent["ow_ent_index"],
            "map_id": f"0x{map_id:02X}",
            "phys_map": f"0x{phys0:02X}",
            "room_id": f"0x{ent['room_id']:03X}",
            "pos": [lx, ly],
            "wayward": is_wayward,
            "dy0_left": f"0x{hood_left:03X}",
            "dy0_left_prio": p_left_str,
            "dy0_right": f"0x{hood_right:03X}" if hood_right is not None else None,
            "dy0_right_prio": p_right_str,
            "dy1_left": f"0x{door_left:03X}",
        }
        checked_entrances.append(entry_info)

        if not any(p_left):
            findings.append(
                AuditFinding(
                    check="entrance_hood_priority",
                    code="entrance_hood_zero_priority",
                    message=(
                        f"Entrance E{eid:02X} on map 0x{phys0:02X} (room 0x{ent['room_id']:03X}) "
                        f"at ({lx},{ly}) has dy=0 dx=0 hood Tile16 0x{hood_left:03X} with P=0000 "
                        f"(above doorway dy=+1 Tile16 0x{door_left:03X}); Link will render "
                        "above the doorway hood instead of behind it."
                    ),
                    details={**entry_info, "dx": 0, "tile16": f"0x{hood_left:03X}", "prio": p_left_str},
                )
            )
        if hood_right is not None and not any(p_right):
            findings.append(
                AuditFinding(
                    check="entrance_hood_priority",
                    code="entrance_hood_zero_priority",
                    message=(
                        f"Entrance E{eid:02X} on map 0x{phys0:02X} (room 0x{ent['room_id']:03X}) "
                        f"at ({lx},{ly}) has dy=0 dx=+1 hood Tile16 0x{hood_right:03X} with P=0000 "
                        f"(above doorway dy=+1 Tile16 0x{door_left:03X}); Link will render "
                        "above the doorway hood instead of behind it."
                    ),
                    details={**entry_info, "dx": 1, "tile16": f"0x{hood_right:03X}", "prio": p_right_str},
                )
            )

    return findings, {
        "entrances_checked": len(checked_entrances),
        "wayward_checked": sum(1 for e in checked_entrances if e["wayward"]),
        "allowlisted_ground_hatches": allowlisted_entrances,
        "entrances": checked_entrances,
    }


def run_audit(rom_bytes: bytes, root: Path = ROOT) -> dict[str, Any]:
    """Run both read-only overworld checks on `rom_bytes` and return structured report."""
    aud = coti.OverworldTileIntegrityAuditor(rom_bytes, root=root)
    overlay_findings, overlay_meta = audit_subscreen_overlays(rom_bytes, aud, root)
    door_findings, door_meta = audit_entrance_hood_priorities(rom_bytes, aud)
    all_findings = overlay_findings + door_findings
    return {
        "error_count": len(all_findings),
        "errors": [f.to_dict() for f in all_findings],
        "overlay_audit": overlay_meta,
        "door_hood_audit": door_meta,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--rom", required=True, type=Path, help="Path to ROM file (read-only)")
    parser.add_argument(
        "--root",
        type=Path,
        default=ROOT,
        help="Repository root directory (default: repo root)",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON report to stdout")
    parser.add_argument("--verbose", action="store_true", help="Print per-overlay and entrance summaries")
    args = parser.parse_args(argv)

    if not args.rom.is_file():
        print(f"ERROR: ROM not found: {args.rom}", file=sys.stderr)
        return 2

    rom_bytes = args.rom.read_bytes()
    report = run_audit(rom_bytes, root=args.root.resolve())

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        ov_n = report["overlay_audit"]["overlays_checked"]
        ent_n = report["door_hood_audit"]["entrances_checked"]
        ww_n = report["door_hood_audit"]["wayward_checked"]
        if args.verbose:
            for ov in report["overlay_audit"]["overlays"]:
                print(
                    f"[*] Overlay {ov['overlay']}: hosts={ov['host_count']}, "
                    f"tile16s={ov['tile16_count']}, slots={ov['slots']}"
                )
        if report["error_count"] > 0:
            print(
                f"[-] Overworld overlay & door hood audit FAILED: "
                f"{report['error_count']} error(s) "
                f"(checked {ov_n} overlay maps, {ent_n} LW/DW building entrances [{ww_n} Wayward]):",
                file=sys.stderr,
            )
            for err in report["errors"]:
                print(f"    [{err['code']}] {err['message']}", file=sys.stderr)
        else:
            print(
                f"[+] Overworld overlay & door hood audit passed: "
                f"{ov_n} overlay maps invariant, {ent_n} LW/DW building entrances "
                f"({ww_n} Wayward) have P!=0000 hoods."
            )

    return 1 if report["error_count"] > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
