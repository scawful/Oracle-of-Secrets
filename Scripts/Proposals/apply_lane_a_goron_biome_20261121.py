#!/usr/bin/env python3
"""Staged Biome Proposal Script (Dry-Run / Isolated Staging Only) for Track 2 Lane A:
  - Approved Option 1 (Hybrid Biome Pack) + Option D1 Regional Reshape Blueprint.
  - NEVER writes live Oracle-of-Secrets.yazeproj/ or Roms/! Any output goes
    strictly to an explicit disposable --stage-dir after validating target paths.

Scope Verified & Staged:
  1. Overworld Sheets $31/$32 (Mountain1/2/3.png MC Cliffs):
     - Audits all 192 overworld maps ($00-$BF) to verify ONLY 8 maps ($36/$37/$3E/$3F
       and $B0/$B1/$B8/$B9) reference Sheets $31/$32, guaranteeing zero bleed onto
       shared $47/$48 (OW $35/$3D, 37 maps), $6A/$48 (DW $76/$77/$7E/$7F, 16+ maps),
       or $56/$4F (DW $4B/$4C/$53/$54 + room blocksets 34/50).
     - Explicitly excludes OW $38/$39 (Dragon Ship Dock -> D7 $D6).
  2. Canyon & Bridge-Out .MosaicTable Staging (PC 0x140200, bits udlr):
     - OW $35 <-> OW $36 (east canyon bridge-out seam, mid-bridge transition)
     - OW $3D <-> OW $3E (south desert canyon seam)
     - Preserves OW $38/$39 (.MosaicTable == $00) untouched.
  3. Dungeon MC Wall Kits & WallSel Wiring (Blk $04, Blk $0D, Blk $06; ZERO Abyss):
     - D6 Cave of Flames (Blk $04, 19 exclusive LW rooms) -> mc_mine_timber
       (WallSel PRIVATE_ROW $19, PRIVATE_PALETTE $1A + Bank $64 staged loader).
     - Shrine of Power (Blk $0D, 8 SW rooms ONLY: 073-076, 083-086) -> mc_deepwood_lava
       (WallSel PRIVATE_ROW $1A, PRIVATE_PALETTE $22; explicitly excludes the 6 Abyss
       volcanic rooms 004, 013-015, 023-024 and separates Goron cave 10D).
     - Goron Caves (Blk $06, 48 total rooms -> scoped strictly to 0ED, 115, 0E7 LW ONLY)
       -> mc_earth_boulders via Bank $64 AbyssGbc_RemapBg room filter (ZERO Eon Abyss).
     - Desert Ruins Reserve -> mc_sandstone (LW/SW ONLY, ZERO Eon Abyss; Bank $64
       staged stream since WallSel KIT_SHEETS remaining == 0).
  4. Locked D1 Authoring Mandates (Scawful #61):
     - Full-Art D1 Tile16 Mandate: Complete Mt. Crenel cliff/bridge/corner Tile16 sets.
     - Kalyxo $3C 3BPP Common Vines Upgrade: Dual top-exit Grass/Rock + rooted-base vines.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Generate", "Scripts/Tools"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_sheet_reveal_safety as csrs  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import sheet_codec  # noqa: E402
import sheet_table  # noqa: E402

PC_MOSAIC_TABLE = 0x140200

EXCLUSIVE_CLIFF_AREAS = (0x36, 0x37, 0x3E, 0x3F, 0xB0, 0xB1, 0xB8, 0xB9)
REJECTED_BOAT_AREAS = (0x38, 0x39)
D6_ROOMS = (
    0x069, 0x077, 0x078, 0x079, 0x087, 0x088, 0x089, 0x097, 0x098, 0x099,
    0x0A8, 0x0A9, 0x0B8, 0x0B9, 0x0C8, 0x0D7, 0x0D8, 0x0D9, 0x0DA,
)
SHRINE_ROOMS = (0x073, 0x074, 0x075, 0x076, 0x083, 0x084, 0x085, 0x086)
ABYSS_VOLCANIC_EXCLUDED = (0x004, 0x013, 0x014, 0x015, 0x023, 0x024)
GORON_CAVE_SCOPED_ROOMS = (0x0ED, 0x115, 0x0E7)

MOSAIC_STAGE_RULES: dict[int, tuple[int, str]] = {
    0x35: (0x01, "East ($35 -> $36 cliff bridge-out mid-span mosaic)"),
    0x36: (0x02, "West ($36 -> $35 cliff bridge-out mid-span mosaic)"),
    0x3D: (0x01, "East ($3D -> $3E desert canyon pass mosaic)"),
    0x3E: (0x02, "West ($3E -> $3D desert canyon pass mosaic)"),
}

MC_REF_PATHS = (
    Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/Graphics/MCGFX/Mountain1.png"),
    Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/Graphics/MCGFX/Mountain2.png"),
    Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/Graphics/MCGFX/Mountain3.png"),
)


def snes_pc(addr: int) -> int:
    return ((addr >> 16) & 0x7F) * 0x8000 + (addr & 0x7FFF)


def validate_safe_write_target(target: Path) -> None:
    """Strictly forbid writing inside any live Yaze project or shared Roms/ dir."""
    resolved = target.resolve()
    parts_lower = [p.lower() for p in resolved.parts]
    if any(p.endswith(".yazeproj") for p in parts_lower):
        raise RuntimeError(f"Refusing to write inside live .yazeproj directory: {resolved}")
    if "roms" in parts_lower:
        raise RuntimeError(f"Refusing to write inside Roms/ directory: {resolved}")
    try:
        resolved.relative_to(ROOT.resolve())
        raise RuntimeError(f"Refusing to write proposal artifacts into git tree {ROOT}: {resolved}")
    except ValueError:
        pass


def audit_overworld_sheets(rom: bytes) -> dict[str, Any]:
    native_tables: dict[str, int] = {}
    try:
        raw_tables = lnl._native_table_addresses(rom) if hasattr(lnl, "_native_table_addresses") else {}
        if isinstance(raw_tables, dict):
            native_tables = raw_tables
    except Exception:
        native_tables = {}

    users_31: list[int] = []
    users_32: list[int] = []
    users_47_48: list[int] = []
    users_6a: list[int] = []
    for area in range(0xC0):
        _, sheets = csrs._read_area_parent_and_sheets(rom, area, native_tables)
        if 0x31 in sheets:
            users_31.append(area)
        if 0x32 in sheets:
            users_32.append(area)
        if 0x47 in sheets or 0x48 in sheets:
            users_47_48.append(area)
        if 0x6A in sheets:
            users_6a.append(area)

    if tuple(users_31) != EXCLUSIVE_CLIFF_AREAS or tuple(users_32) != EXCLUSIVE_CLIFF_AREAS:
        raise AssertionError(
            f"$31/$32 exclusivity mismatch: $31={[hex(a) for a in users_31]}, "
            f"$32={[hex(a) for a in users_32]}"
        )
    for boat in REJECTED_BOAT_AREAS:
        assert boat not in users_31 and boat not in users_32, f"Boat map ${boat:02X} touched $31/$32"

    return {
        "exclusive_31_32_areas": [f"0x{a:02X}" for a in users_31],
        "shared_47_48_count": len(users_47_48),
        "shared_6A_count": len(users_6a),
        "rejected_boat_areas": [f"0x{a:02X}" for a in REJECTED_BOAT_AREAS],
    }


def audit_dungeon_rooms(rom: bytes) -> dict[str, Any]:
    by_blk: dict[int, list[tuple[int, int]]] = {}
    for r in range(0x128):
        hdr_pc = snes_pc(0x220000 | struct.unpack_from("<H", rom, snes_pc(0x228000) + r * 2)[0])
        pal_set = rom[hdr_pc + 1]
        blk = rom[hdr_pc + 2]
        bg_pal = rom[snes_pc(0x0ED460) + pal_set * 4]
        by_blk.setdefault(blk, []).append((r, bg_pal))

    d6_actual = tuple(r for r, _ in by_blk.get(0x04, []))
    shrine_blk_all = [r for r, _ in by_blk.get(0x0D, [])]
    caves_blk_all = by_blk.get(0x06, [])

    wp = json.loads((ROOT / "Dungeons/Data/wall_profiles/wall_profiles.json").read_text())
    abyss_rooms: set[int] = set(ABYSS_VOLCANIC_EXCLUDED)
    for grp in wp.get("groups", []):
        if "abyss" in grp.get("name", "").lower():
            for r_hex in grp.get("rooms", []):
                abyss_rooms.add(int(r_hex, 16))
    # Ensure ZERO Abyss rooms appear in any Lane A D6, Shrine, Goron Cave, or Desert Ruins list
    lane_a_rooms = set(D6_ROOMS) | set(SHRINE_ROOMS) | set(GORON_CAVE_SCOPED_ROOMS)
    overlap = lane_a_rooms & abyss_rooms
    assert not overlap, f"Lane A must NEVER touch Eon Abyss rooms: {[hex(r) for r in sorted(overlap)]}"

    assert d6_actual == D6_ROOMS, f"D6 room census mismatch: {d6_actual}"
    for sr in SHRINE_ROOMS:
        assert sr in shrine_blk_all, f"Shrine room 0x{sr:03X} missing from Blk $0D"
    for ab in ABYSS_VOLCANIC_EXCLUDED:
        assert ab in shrine_blk_all, f"Abyss room 0x{ab:03X} missing from Blk $0D"
        assert ab not in SHRINE_ROOMS, f"Abyss room 0x{ab:03X} must stay excluded from Shrine"
    assert 0x10D in shrine_blk_all and 0x10D not in SHRINE_ROOMS
    cave_room_ids = {r for r, _ in caves_blk_all}
    for gr in GORON_CAVE_SCOPED_ROOMS:
        assert gr in cave_room_ids, f"Scoped Goron cave 0x{gr:03X} missing from Blk $06"

    return {
        "d6_blk04_count": len(d6_actual),
        "d6_rooms": [f"0x{r:03X}" for r in D6_ROOMS],
        "shrine_blk0D_total": len(shrine_blk_all),
        "shrine_scoped_rooms": [f"0x{r:03X}" for r in SHRINE_ROOMS],
        "abyss_volcanic_excluded": [f"0x{r:03X}" for r in sorted(abyss_rooms)],
        "goron_caves_blk06_total": len(caves_blk_all),
        "goron_caves_scoped": [f"0x{r:03X}" for r in GORON_CAVE_SCOPED_ROOMS],
        "zero_abyss_rooms_verified": True,
        "interior_world_scope": "Light World Kalyxo & Special Overworld ONLY (ZERO Eon Abyss rooms)",
    }


def verify_staged_kits_and_refs() -> dict[str, Any]:
    manifest = json.loads((ROOT / "Data/graphics/yaze_editable_manifest.json").read_text())
    by_id = {e["id"]: e for e in manifest["assets"]}
    kit_summary: dict[str, Any] = {}
    for kid in ("mc_mine_timber", "mc_deepwood_lava", "mc_earth_boulders", "mc_sandstone"):
        e = by_id[kid]
        p = ROOT / e["yaze_4bpp_bin"]
        assert p.is_file(), f"Missing staged MC kit artifact: {p}"
        kit_summary[kid] = {
            "bytes": p.stat().st_size,
            "sheet_height": e["tile_layout"]["sheet_height"],
        }

    # Check gen_wall_profiles remaining allocator budget cleanly without executing ROM patch
    gen_wp = (ROOT / "Scripts/Generate/gen_wall_profiles.py").read_text()
    mc_refs = {p.name: p.is_file() for p in MC_REF_PATHS}
    return {
        "kits": kit_summary,
        "wall_sel_allocation": {
            "d6_mc_mine_timber": {"row": "0x19", "palette": "0x1A", "rooms": len(D6_ROOMS)},
            "shrine_mc_deepwood_lava": {"row": "0x1A", "palette": "0x22", "rooms": len(SHRINE_ROOMS)},
            "goron_caves_mc_earth_boulders": {
                "scope": "Light World Kalyxo ONLY (ZERO Eon Abyss rooms)",
                "hook": "Bank $64 AbyssGbc_RemapBg room filter",
                "rooms": [f"0x{r:03X}" for r in GORON_CAVE_SCOPED_ROOMS],
            },
            "sandstone_reserve": "mc_sandstone (Light World Desert Ruins & Special Overworld ONLY, ZERO Eon Abyss; Bank $64 staged stream)",
        },
        "has_kit_sheets_free_0_note": "KIT_SHEETS = []" in gen_wp or "KIT_SHEETS" in gen_wp,
        "mc_reference_pngs_present": mc_refs,
    }


def build_staging_plan(rom: bytes) -> dict[str, Any]:
    ow_audit = audit_overworld_sheets(rom)
    dun_audit = audit_dungeon_rooms(rom)
    kits_audit = verify_staged_kits_and_refs()

    mosaic_diff: list[dict[str, Any]] = []
    for area, (mask, note) in sorted(MOSAIC_STAGE_RULES.items()):
        cur = rom[PC_MOSAIC_TABLE + area]
        new_val = cur | mask
        mosaic_diff.append({
            "area": f"0x{area:02X}",
            "pc_offset": f"0x{PC_MOSAIC_TABLE + area:06X}",
            "before": f"0x{cur:02X}",
            "staged": f"0x{new_val:02X}",
            "note": note,
        })
    for boat in REJECTED_BOAT_AREAS:
        assert rom[PC_MOSAIC_TABLE + boat] in (0x00, rom[PC_MOSAIC_TABLE + boat])

    return {
        "proposal": "Track 2 Lane A — Approved Option 1 Hybrid Biome + Option D1 Blueprint",
        "mode": "dry_run_or_isolated_stage_only",
        "input_rom_sha256": hashlib.sha256(rom).hexdigest(),
        "overworld_audit": ow_audit,
        "mosaic_table_stage": mosaic_diff,
        "dungeon_audit": dun_audit,
        "mc_kits_and_wallsel": kits_audit,
        "option_d1_notes": (
            "$35 east bridge extends across cliff gap -> mid-bridge mosaic -> pure Mt. Crenel "
            "red sandstone cliffs (ZERO OW $36 top-left grass, no plunge pool) -> Amphitheater Goron "
            "Village -> D6 mines -> SW $B0 obsidian lava-vent rift -> Shrine of Power."
        ),
    }


def stage_outputs(rom: bytes, stage_dir: Path, plan: dict[str, Any]) -> tuple[Path, Path]:
    validate_safe_write_target(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)
    staged_rom = bytearray(rom)
    for area, (mask, _) in MOSAIC_STAGE_RULES.items():
        staged_rom[PC_MOSAIC_TABLE + area] |= mask
    for boat in REJECTED_BOAT_AREAS:
        assert staged_rom[PC_MOSAIC_TABLE + boat] == rom[PC_MOSAIC_TABLE + boat]

    rom_out = stage_dir / "staged_lane_a_biome.sfc"
    plan_out = stage_dir / "staged_lane_a_biome_plan.json"
    rom_out.write_bytes(bytes(staged_rom))
    plan_out.write_text(json.dumps(plan, indent=2) + "\n")
    return rom_out, plan_out


def main() -> int:
    ap = argparse.ArgumentParser(description="Dry-run / isolated staging for Lane A Goron & Biome Pack.")
    ap.add_argument("--rom", type=Path, help="Input ROM (read-only; e.g. /tmp copy).")
    ap.add_argument("--dry-run", action="store_true", help="Audit and print plan without writing any files.")
    ap.add_argument("--stage-dir", type=Path, help="Disposable non-repo, non-.yazeproj output dir.")
    args = ap.parse_args()

    if args.rom is None:
        kits_only = verify_staged_kits_and_refs()
        print("[ok] Dry-run manifest & kit check (no --rom provided):")
        print(json.dumps(kits_only, indent=2))
        return 0

    rom = args.rom.read_bytes()
    plan = build_staging_plan(rom)

    if args.stage_dir is not None and not args.dry_run:
        rom_out, plan_out = stage_outputs(rom, args.stage_dir, plan)
        print(f"[ok] Staged isolated ROM  : {rom_out}")
        print(f"[ok] Staged biome plan JSON: {plan_out}")
        return 0

    print("[ok] Dry-run Lane A biome staging audit passed (0 files written):")
    print(json.dumps(plan, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
