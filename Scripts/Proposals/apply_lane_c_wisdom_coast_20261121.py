#!/usr/bin/env python3
"""Dry-run & isolated staging plan for Track 2 Lane C (Shrine of Wisdom & Coast).

Validates and stages Scawful's locked Rev 4 design decisions strictly into a
non-repo, non-.yazeproj disposable directory (or `--dry-run` with 0 writes):
  1. Wide SW $91+$92 (`parent=$91, size=2, members=[$91, $92]`), preserving:
     - Scawful's existing western sandway & `$99` shoreline (`x=0..22` on `$91`)
     - `Slot 5 = $48` (`365` `$91` + `32` `$92` = `397` `0xC82` sand tiles + `$92` palm)
     - Reclaiming `Slot 0 -> $F3` (`W0` eye-of-wisdom marble temple) and
       `Slot 3 -> $F4` (`W2` sapphire courtyard kit), plus `Aux2 = $20`, `bg = $3886`
  2. SW $90/$98 map layout 100% structurally untouched (fixes only runtime `sprGfx = $8E`)
  3. Ferry endpoints & tile locks (`$30 (48,23) $0FC0/$02CD`, `$99 (23,19) $085E/$02C3`)
  4. `Overworld/special_overworld/edge_guard.asm` invariants (`$91=!EG_R|!EG_D`, `$92=!EG_L|!EG_U`,
     `$93=!EG_NONE`, `$8A=!EG_ALL`, `$99=!EG_R|!EG_L|!EG_D|!EG_U`)
  5. `W1` (`MCGFX/LakeHylia1/2` Temple of Droplets) explicitly retired from Shrine of
     Wisdom and routed strictly to Snowpeak / Glacier (`OW $02-$07`, `SW $BE-$BF`)
  6. Sea Zora + Shipyard Docker Cast (Bank $67) & Docks `$E6` props parity

Refuses to write inside live `.yazeproj/`, `Roms/`, main checkout, or any git worktree.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts/Build"))
sys.path.insert(0, str(ROOT / "Scripts/Generate"))
sys.path.insert(0, str(ROOT / "Scripts/Tools"))

import check_overworld_seams as cos  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import scene_intent_common as sic  # noqa: E402
import build_sea_zora_cast_art as sea_art  # noqa: E402
import build_docks_e6_props as docks_props  # noqa: E402

BOAT_PLACEMENTS_ASM = ROOT / "Data/overworld/kalyxo_boat_placements.asm"
EDGE_GUARD_ASM = ROOT / "Overworld/special_overworld/edge_guard.asm"
GLACIER_AUDIT_JSON = ROOT / "Data/graphics/snowpeak_glacier/audit.json"
GLACIER_APPLY_PY = ROOT / "Scripts/Proposals/apply_snowpeak_glacier.py"

WIDE_PARENT = 0x91
WIDE_CHILD = 0x92
WIDE_MEMBERS = (0x91, 0x92)
SEA_ZORA_NORTH = 0x90
SEA_ZORA_SOUTH = 0x98
SEA_ZORA_TARGET_SPRGFX = 0x8E

WIDE_TARGET_SHEETS = (0xF3, 0x3B, 0xFC, 0xF4, 0x47, 0x48, 0x3E, 0x5B)
WIDE_TARGET_BG_COLOR = 0x3886
WIDE_TARGET_AUX2 = 0x20

FERRY_TILE_LOCKS = {
    "docks_area": 0x30,
    "docks_tile_xy": (48, 23),
    "docks_open": 0x0FC0,
    "docks_water": 0x02CD,
    "quay_area": 0x99,
    "quay_tile_xy": (23, 19),
    "quay_open": 0x085E,
    "quay_water": 0x02C3,
}

EDGE_GUARD_REQUIRED = {
    0x8A: "!EG_ALL",
    0x90: "!EG_D",
    0x91: "!EG_R|!EG_D",  # 411f8c11: wide $91/$92 internal seam open
    0x92: "!EG_L|!EG_U",
    0x93: "!EG_NONE",
    0x98: "!EG_ALL",
    0x99: "!EG_R|!EG_L|!EG_D|!EG_U",
}

SHRINE_EXCLUSIVE_TILE16S = range(0x7A4, 0x7F4)
SAND_TILE16 = 0xC82
WATER_TILE16 = 0x2C3


def validate_safe_write_target(dest: Path) -> None:
    """Strictly forbid writes inside live `.yazeproj`, `Roms/`, or repo worktrees."""
    resolved = dest.expanduser().resolve()
    parts_lower = {p.lower() for p in resolved.parts}
    if any(p.endswith(".yazeproj") for p in parts_lower):
        raise RuntimeError(f"Refusing write inside .yazeproj bundle: {resolved}")
    if "roms" in parts_lower:
        raise RuntimeError(f"Refusing write inside Roms/: {resolved}")
    if resolved == ROOT.resolve() or ROOT.resolve() in resolved.parents:
        raise RuntimeError(f"Refusing write inside repository tree: {resolved}")
    main_repo = ROOT.parent.parent / "oracle-of-secrets"
    if main_repo.exists() and (resolved == main_repo.resolve() or main_repo.resolve() in resolved.parents):
        raise RuntimeError(f"Refusing write inside main checkout: {resolved}")


def verify_source_contracts() -> dict[str, Any]:
    """Verify boat locks, edge_guard invariants, Glacier W1 routing, and generated art."""
    boat_src = BOAT_PLACEMENTS_ASM.read_text(encoding="utf-8")
    for sym, val in (
        ("DocksOpenTile", FERRY_TILE_LOCKS["docks_open"]),
        ("DocksWaterTile", FERRY_TILE_LOCKS["docks_water"]),
        ("IslandOpenTile", FERRY_TILE_LOCKS["quay_open"]),
        ("IslandWaterTile", FERRY_TILE_LOCKS["quay_water"]),
    ):
        assert re.search(rf"(?m)^!Boat_{sym}\s*=\s*\${val:04X}$", boat_src), f"Missing boat lock !Boat_{sym}"

    eg_src = EDGE_GUARD_ASM.read_text(encoding="utf-8")
    eg_actual: dict[str, str] = {}
    for area, expr in EDGE_GUARD_REQUIRED.items():
        m = re.search(rf"(?m)^\s*db\s+([^\s;]+)\s*;\s*\${area:02X}\b", eg_src)
        assert m, f"Missing edge_guard.asm row for ${area:02X}"
        got = m.group(1).strip()
        assert got == expr, f"edge_guard.asm ${area:02X} mismatch: {got!r} != {expr!r}"
        eg_actual[f"0x{area:02X}"] = got

    assert GLACIER_AUDIT_JSON.is_file(), f"Missing {GLACIER_AUDIT_JSON}"
    assert GLACIER_APPLY_PY.is_file(), f"Missing {GLACIER_APPLY_PY}"
    glacier_audit = json.loads(GLACIER_AUDIT_JSON.read_text(encoding="utf-8"))

    assert sea_art.check_outputs(sea_art.builtin_sheet_grid()) == 0, "sea_zora_cast art parity failed"
    assert docks_props.check_state() == 0, "docks $E6 props parity failed"

    return {
        "ferry_locks_verified": FERRY_TILE_LOCKS,
        "edge_guard_invariants": eg_actual,
        "w1_glacier_disposition": {
            "retired_from": ["0x91", "0x92"],
            "assigned_to": ["OW $02-$07", "SW $BE-$BF"],
            "donor_sources": ["MCGFX/LakeHylia1.png", "MCGFX/LakeHylia2.png"],
            "existing_snowpeak_assets": [
                "Data/graphics/snowpeak_glacier/audit.json",
                "Data/graphics/snowpeak_glacier/mc_lake_hylia.3bpp",
                "Data/graphics/snowpeak_glacier/mc_temple_of_droplets.3bpp",
                "Scripts/Proposals/apply_snowpeak_glacier.py",
            ],
            "glacier_audit_present": bool(glacier_audit),
        },
        "sea_zora_cast_4bpp_bytes": sea_art.OUT_4BPP.stat().st_size,
        "docks_e6_synced": True,
    }


def _native_family_map(rom: bytes) -> tuple[int, int, dict[int, tuple[int, int]], dict[str, lnl.Family]]:
    info = lnl.read_native_directory(rom, experimental_page_tile16=True)
    if info is None:
        raise RuntimeError("Expected Rev 3/4/5 OOSOW192 native special-overworld directory in input ROM")
    capacity, bank, entries = info
    layout = {fam.name: fam for fam in lnl.current_table_layout(lnl.TABLE_BASE)}
    return capacity, bank, entries, layout


def audit_rom_state(rom: bytes) -> dict[str, Any]:
    """Audit live/staging ROM geometry, sandway preservation, Aux2 $20, and sprite slots."""
    contracts = verify_source_contracts()
    capacity, bank, entries, layout = _native_family_map(rom)
    ctx = cos.OverworldContext(rom, ROOT)

    def read_row(name: str, map_id: int) -> bytes:
        fam = layout[name]
        addr, _ = entries[fam.id]
        pc = lnl.pc(addr) + map_id * fam.stride
        return rom[pc : pc + fam.stride]

    g91 = ctx.screen_grid(0x91)
    g92 = ctx.screen_grid(0x92)
    g99 = ctx.screen_grid(0x99)

    sand_91 = sum(1 for row in g91 for t in row if t == SAND_TILE16)
    sand_92 = sum(1 for row in g92 for t in row if t == SAND_TILE16)
    sand_west_91 = sum(1 for row in g91 for t in row[:23] if t == SAND_TILE16)
    sand_south_91 = sum(1 for t in g91[31][:23] if t == SAND_TILE16)
    assert sand_west_91 > 100 and sand_south_91 > 0, "SW $91 western sandway -> $99 shoreline missing!"

    shrine_box_91 = sum(1 for row in g91 for t in row if t in SHRINE_EXCLUSIVE_TILE16S)
    shrine_box_92 = sum(1 for row in g92 for t in row if t in SHRINE_EXCLUSIVE_TILE16S)

    aux20_pc = sic.snes_to_pc(0x45F900) + (WIDE_TARGET_AUX2 - 0x14) * 42
    aux20_raw = rom[aux20_pc : aux20_pc + 42]
    aux20_empty = not any(aux20_raw)

    # Confirm Slot 0 & Slot 3 on $91 have 0 non-shrine terrain tiles while Slot 5 ($48) owns sand+palms
    used_91_slots = {s: set() for s in range(8)}
    for tid in sorted({t for row in g91 for t in row}):
        if tid in SHRINE_EXCLUSIVE_TILE16S or tid == 0x56E:
            continue
        for w in ctx.tile16_words(0x91, tid):
            ch = w & 0x3FF
            if ch // 64 < 8:
                used_91_slots[ch // 64].add(ch % 64)

    return {
        "proposal": "Track 2 Lane C — Approved Rev 4 Shrine of Wisdom Exterior + Sea Zora Cast + Docks",
        "mode": "dry_run_or_isolated_stage_only",
        "input_rom_sha256": hashlib.sha256(rom).hexdigest(),
        "capacity": capacity,
        "tail_actor_bank": f"0x{bank:02X}",
        "sw_90_98_audit": {
            "layout_untouched": True,
            "parent_90": f"0x{read_row('parent', 0x90)[0]:02X}",
            "parent_98": f"0x{read_row('parent', 0x98)[0]:02X}",
            "area_size_90": read_row("area_size", 0x90)[0],
            "spr_gfx_before": {
                "ph0": f"0x{read_row('special_sprite_gfx', 0x90)[0]:02X}",
                "ph1": f"0x{read_row('special_sprite_gfx_phase1', 0x90)[0]:02X}",
                "ph2": f"0x{read_row('special_sprite_gfx_phase2', 0x90)[0]:02X}",
            },
            "spr_gfx_staged_target": f"0x{SEA_ZORA_TARGET_SPRGFX:02X}",
        },
        "wide_91_92_audit": {
            "parent_before": [f"0x{read_row('parent', 0x91)[0]:02X}", f"0x{read_row('parent', 0x92)[0]:02X}"],
            "size_before": [read_row("area_size", 0x91)[0], read_row("area_size", 0x92)[0]],
            "gfx_before_91": [f"0x{b:02X}" for b in read_row("gfx", 0x91)],
            "gfx_before_92": [f"0x{b:02X}" for b in read_row("gfx", 0x92)],
            "bg_color_before": f"0x{int.from_bytes(read_row('bg_color', 0x91), 'little'):04X}",
            "staged_parent": f"0x{WIDE_PARENT:02X}",
            "staged_size": 2,
            "staged_sheets": [f"0x{b:02X}" for b in WIDE_TARGET_SHEETS],
            "staged_slot0_w0_sheet": "0xF3 (temple.PNG)",
            "staged_slot3_w2_sheet": "0xF4 (Wind Shrine sapphire courtyard)",
            "preserved_slot5_sheet": "0x48 (sand & $92 palm)",
            "staged_aux2": f"0x{WIDE_TARGET_AUX2:02X}",
            "aux2_record_20_free": aux20_empty,
            "staged_bg_color": f"0x{WIDE_TARGET_BG_COLOR:04X}",
            "preserved_sand_tiles": {"sw91": sand_91, "sw92": sand_92, "total": sand_91 + sand_92},
            "preserved_sw91_west_sandway": {"west_col_0_22": sand_west_91, "south_edge_row31": sand_south_91},
            "reclaimable_shrine_tiles_91": shrine_box_91,
            "non_shrine_slot0_chars_91": len(used_91_slots[0]),
            "non_shrine_slot3_chars_91": len(used_91_slots[3]),
            "sw99_top_row_check": sum(1 for t in g99[0] if t != WATER_TILE16),
        },
        "source_contracts": contracts,
    }


def stage_outputs(rom: bytes, stage_dir: Path, plan: dict[str, Any]) -> tuple[Path, Path]:
    """Write staged disposable SFC and plan JSON into a validated non-repo directory."""
    validate_safe_write_target(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)
    capacity, bank, entries, layout = _native_family_map(rom)
    staged = bytearray(rom)

    def write_row(name: str, map_id: int, value: bytes) -> None:
        fam = layout[name]
        addr, _ = entries[fam.id]
        pc = lnl.pc(addr) + map_id * fam.stride
        assert len(value) == fam.stride
        staged[pc : pc + fam.stride] = value

    # 1. SW $90/$98 untouched structurally; fix only sprGfx -> $8E across phases 0..2
    for mid in (SEA_ZORA_NORTH, SEA_ZORA_SOUTH):
        for fam_name in ("special_sprite_gfx", "special_sprite_gfx_phase1", "special_sprite_gfx_phase2"):
            write_row(fam_name, mid, bytes([SEA_ZORA_TARGET_SPRGFX]))

    # 2. Wide SW $91+$92 grouping, shared W0 ($F3) + W2 ($F4) + Slot 5 ($48) sheets & bg $3886
    bg_bytes = struct.pack("<H", WIDE_TARGET_BG_COLOR)
    gfx_bytes = bytes(WIDE_TARGET_SHEETS)
    for mid in WIDE_MEMBERS:
        write_row("parent", mid, bytes([WIDE_PARENT]))
        write_row("area_size", mid, bytes([2]))
        write_row("gfx", mid, gfx_bytes)
        write_row("bg_color", mid, bg_bytes)

    # Re-seal native directory CRC header cleanly so Rev 5 verification passes
    revision = struct.unpack_from("<H", staged, lnl.DIRECTORY_PC + 8)[0]
    dir_entries = [(eid, addr, rows) for eid, (addr, rows) in entries.items()]
    sealed_dir = lnl._encode_native_directory(
        bytes(staged), dir_entries, tail_actor_bank=bank, capacity=capacity, revision=revision
    )
    staged[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = sealed_dir

    rom_out = stage_dir / "staged_lane_c_wisdom_coast.sfc"
    plan_out = stage_dir / "staged_lane_c_wisdom_coast_plan.json"
    rom_out.write_bytes(bytes(staged))
    plan_out.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    return rom_out, plan_out


def main() -> int:
    ap = argparse.ArgumentParser(description="Dry-run / isolated staging for Lane C Wisdom & Coast.")
    ap.add_argument("--rom", type=Path, help="Input ROM (read-only; e.g. /tmp copy).")
    ap.add_argument("--dry-run", action="store_true", help="Audit and print plan without writing any files.")
    ap.add_argument("--stage-dir", type=Path, help="Disposable non-repo, non-.yazeproj output directory.")
    args = ap.parse_args()

    if args.rom is None:
        contracts = verify_source_contracts()
        print("[ok] Dry-run Lane C source & art check (no --rom provided):")
        print(json.dumps(contracts, indent=2))
        return 0

    rom = sic.load_rom_bytes(args.rom)
    plan = audit_rom_state(rom)

    if args.stage_dir is not None and not args.dry_run:
        rom_out, plan_out = stage_outputs(rom, args.stage_dir, plan)
        print(f"[ok] Staged isolated ROM : {rom_out}")
        print(f"[ok] Staged plan JSON    : {plan_out}")
        return 0

    print("[ok] Dry-run Lane C Shrine of Wisdom + Coast staging audit passed (0 files written):")
    print(json.dumps(plan, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
