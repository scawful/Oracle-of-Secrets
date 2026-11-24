#!/usr/bin/env python3
"""CI & Preflight Validator for Data/overworld/abyss_tile16_catalog.json (ABYSS-T16-01..07).

Validates Eon Abyss ($40..$7F) Tile16 metadata, ROM byte & TileType parity,
$64/$65 collision quarantine, Slot-6 $3F invariants, GBC-only art provenance,
and engine pin alignment.

Modes:
  --mode auto (default): 'clean-sheet' when OOST WORLD1_ACTIVE=1 on --rom, else 'current'
  --mode current       : validates schema, ROM parity, zero undocumented Abyss tiles,
                         GBC provenance & pin sync; reports legacy live hazards as warnings
                         unless --strict-hazards is passed.
  --mode clean-sheet   : hard-fails ALL 7 rules (ABYSS-T16-01..07) with zero tolerance.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts" / "Build"))
sys.path.insert(0, str(ROOT / "Scripts" / "Overworld"))
import abyss_tile16_manager as mgr  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402

DEFAULT_CATALOG = ROOT / "Data" / "overworld" / "abyss_tile16_catalog.json"

ALLOWED_GBC_PROVENANCE_PREFIXES = (
    "existing_abyss_gbc",
    "gbc_seasons_",
    "gbc_ages_",
    "gbc_ladx_",
    "oracles_disasm_",
    "sodacoma_gbc_",
    "qfg24_canopy",
)
FORBIDDEN_PROVENANCE_TOKENS = ("minish_cap", "gba_", "tmc_")

REQUIRED_TILE_FIELDS = {
    "tile16_id",
    "category",
    "subcategory",
    "name",
    "yaze_label",
    "tile8_quads",
    "tile_types_4quads",
    "walkable_gbc_link",
    "walkable_minish_only",
    "portal_flag",
    "interactive_kind",
    "required_gfx_slots",
    "forbidden_sheets",
    "palette_role",
    "art_source",
    "donor_provenance",
    "pinned",
    "pin_sources",
    "world_scope",
    "migrated_from_legacy_ids",
}


def validate_catalog(
    catalog: dict[str, Any],
    rom: bytes | None,
    *,
    mode: str = "auto",
    strict_hazards: bool = False,
) -> dict[str, Any]:
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    def add_issue(rule: str, msg: str, *, hard: bool = True, **extra: Any) -> None:
        item = {"rule": rule, "message": msg, **extra}
        (errors if hard else warnings).append(item)

    # Top-level schema validation
    if catalog.get("schema_version") != 1:
        add_issue("ABYSS-T16-01", f"Unsupported schema_version: {catalog.get('schema_version')}")
    if catalog.get("world_scope") != "abyss_world1":
        add_issue("ABYSS-T16-01", f"Unexpected world_scope: {catalog.get('world_scope')}")
    tiles = catalog.get("tiles")
    if not isinstance(tiles, list) or not tiles:
        add_issue("ABYSS-T16-01", "Catalog 'tiles' must be a non-empty list")
        return {"ok": False, "mode": mode, "errors": errors, "warnings": warnings}

    oost = mgr.read_oost_header(rom) if rom is not None else {"world1_active": False}
    eff_mode = ("clean-sheet" if oost["world1_active"] else "current") if mode == "auto" else mode
    enforce_clean = (eff_mode == "clean-sheet") or strict_hazards

    valid_cats = {c["id"] for c in catalog.get("categories", [])}
    inv = catalog.get("locked_gfx_invariants", {})
    p64_lo, p64_hi = [int(x, 16) for x in inv.get("portal_64_allowed_band", ["0x4C0", "0x4FF"])]
    m65_lo, m65_hi = [int(x, 16) for x in inv.get("minish_65_allowed_band", ["0x380", "0x3FF"])]

    by_id: dict[int, dict[str, Any]] = {}
    for idx, entry in enumerate(tiles):
        missing = sorted(REQUIRED_TILE_FIELDS - set(entry.keys()))
        if missing:
            add_issue("ABYSS-T16-01", f"Tile index {idx} missing required fields: {missing}")
            continue
        tid = int(entry["tile16_id"], 16)
        if tid in by_id:
            add_issue("ABYSS-T16-01", f"Duplicate tile16_id 0x{tid:03X}", tile16_id=f"0x{tid:03X}")
        by_id[tid] = entry

        if valid_cats and entry["category"] not in valid_cats:
            add_issue("ABYSS-T16-01", f"0x{tid:03X} unknown category {entry['category']!r}")
        if len(entry["tile8_quads"]) != 4 or len(entry["tile_types_4quads"]) != 4:
            add_issue("ABYSS-T16-01", f"0x{tid:03X} must declare exactly 4 tile8_quads & tile_types_4quads")

        # ABYSS-T16-06: Strict GBC-only art provenance
        prov = str(entry["donor_provenance"]).lower()
        if any(tok in prov for tok in FORBIDDEN_PROVENANCE_TOKENS) or not prov.startswith(ALLOWED_GBC_PROVENANCE_PREFIXES):
            add_issue(
                "ABYSS-T16-06",
                f"0x{tid:03X} disallowed non-GBC donor_provenance={entry['donor_provenance']!r}",
                tile16_id=f"0x{tid:03X}",
            )

        tts = [int(x, 16) for x in entry["tile_types_4quads"]]
        chrs = [int(q["chr"], 16) for q in entry["tile8_quads"]]

        # ABYSS-T16-03: Strict $65 quarantine
        if 0x65 in tts:
            all_65 = all(t == 0x65 for t in tts)
            if not all_65:
                add_issue(
                    "ABYSS-T16-03",
                    f"0x{tid:03X} has mixed-$65 corner trap ({entry['tile_types_4quads']})",
                    hard=enforce_clean,
                    tile16_id=f"0x{tid:03X}",
                )
            elif not (m65_lo <= tid <= m65_hi):
                add_issue(
                    "ABYSS-T16-03",
                    f"0x{tid:03X} full-$65 Minish tile sits outside 0x{m65_lo:03X}..0x{m65_hi:03X}",
                    hard=enforce_clean,
                    tile16_id=f"0x{tid:03X}",
                )
            if entry["walkable_gbc_link"] or (all_65 and not entry["walkable_minish_only"]):
                add_issue(
                    "ABYSS-T16-03",
                    f"0x{tid:03X} $65 tile mislabeled walkable_gbc_link={entry['walkable_gbc_link']}",
                    tile16_id=f"0x{tid:03X}",
                )

        # ABYSS-T16-04: Strict $64 (0x01D) quarantine
        if 0x64 in tts or 0x01D in chrs:
            if not entry["portal_flag"]:
                add_issue("ABYSS-T16-04", f"0x{tid:03X} uses $64/0x01D without portal_flag=true", tile16_id=f"0x{tid:03X}")
            if not (p64_lo <= tid <= p64_hi):
                add_issue(
                    "ABYSS-T16-04",
                    f"0x{tid:03X} $64 portal sits outside 0x{p64_lo:03X}..0x{p64_hi:03X}",
                    hard=enforce_clean,
                    tile16_id=f"0x{tid:03X}",
                )

    if rom is not None:
        _, usage = ctp.decode_all_maps_usage(rom)
        pins = ctp.collect_all_pins(rom, ROOT)
        map_slots = mgr.read_abyss_map_slots(rom)
        dw_used = {tid for tid, rec in usage.items() if rec["dw"] > 0}

        # ABYSS-T16-02: Zero undocumented Abyss Tile16s
        undoc = sorted(dw_used - set(by_id.keys()))
        for tid in undoc[:25]:
            add_issue(
                "ABYSS-T16-02",
                f"Abyss Tile16 0x{tid:03X} placed on ROM ($40..$7F) is missing from catalog",
                tile16_id=f"0x{tid:03X}",
            )
        if len(undoc) > 25:
            add_issue("ABYSS-T16-02", f"...and {len(undoc) - 25} more undocumented Abyss Tile16s")

        # ABYSS-T16-01 (ROM parity) & ABYSS-T16-07 (Pin parity)
        for tid, entry in by_id.items():
            rom_quads = mgr.decode_tile16_quads(rom, tid, world=1, oost=oost)
            rom_chrs = [q["chr"] for q in rom_quads]
            cat_chrs = [q["chr"] for q in entry["tile8_quads"]]
            rom_tts = [q["tt_hex"] for q in rom_quads]
            if rom_chrs != cat_chrs or rom_tts != entry["tile_types_4quads"]:
                add_issue(
                    "ABYSS-T16-01",
                    f"0x{tid:03X} ROM mismatch: catalog chrs={cat_chrs}/tts={entry['tile_types_4quads']} vs ROM chrs={rom_chrs}/tts={rom_tts}",
                    tile16_id=f"0x{tid:03X}",
                )
            is_pinned = tid in pins
            if bool(entry["pinned"]) != is_pinned:
                add_issue(
                    "ABYSS-T16-07",
                    f"0x{tid:03X} pin mismatch: catalog pinned={entry['pinned']} vs engine pinned={is_pinned}",
                    tile16_id=f"0x{tid:03X}",
                )

        # ABYSS-T16-05: Slot-6 $3F invariant & forbidden_sheets check across all 64 Abyss maps
        for m in range(0x40, 0x80):
            s6 = map_slots[m][6]
            if s6 != 0x3F:
                add_issue(
                    "ABYSS-T16-05",
                    f"Map 0x{m:02X} has Slot 6 = 0x{s6:02X} (must be 0x3F; causes $036 bush / $17D sign clobber)",
                    hard=enforce_clean,
                    map_id=f"0x{m:02X}",
                )

        map32 = ctp.decode_map32_table(rom)
        _, nt = ctp._native_table_addresses(rom)
        for m in range(0x40, 0x80):
            grid = ctp.decode_map16_grid(rom, m, map32, nt)
            placed = {t for row in grid for t in row}
            slots_hex = [f"0x{s:02X}" for s in map_slots[m]]
            for tid in sorted(placed):
                entry = by_id.get(tid)
                if not entry:
                    continue
                forb = set(entry.get("forbidden_sheets", []))
                if forb:
                    for sl_str in entry.get("required_gfx_slots", {}):
                        sl_i = int(sl_str)
                        if slots_hex[sl_i] in forb:
                            add_issue(
                                "ABYSS-T16-05",
                                f"Map 0x{m:02X} places 0x{tid:03X} with forbidden sheet {slots_hex[sl_i]} in Slot {sl_i}",
                                hard=enforce_clean,
                                map_id=f"0x{m:02X}",
                                tile16_id=f"0x{tid:03X}",
                            )

    return {
        "ok": len(errors) == 0,
        "mode": eff_mode,
        "strict_hazards": strict_hazards,
        "catalog_tiles": len(by_id),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    ap.add_argument("--rom", type=Path, default=None)
    ap.add_argument("--mode", default="auto", choices=("auto", "current", "clean-sheet"))
    ap.add_argument("--strict-hazards", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    catalog = json.loads(args.catalog.read_text(encoding="utf-8"))
    rom = args.rom.read_bytes() if args.rom else None
    rep = validate_catalog(catalog, rom, mode=args.mode, strict_hazards=args.strict_hazards)

    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        status = "PASS" if rep["ok"] else "FAIL"
        print(
            f"[{status}] abyss_tile16_catalog ({rep['mode']}): "
            f"{rep['catalog_tiles']} tiles, {rep['error_count']} errors, {rep['warning_count']} warnings"
        )
        for e in rep["errors"][:25]:
            print(f"  [ERR ] {e['rule']}: {e['message']}")
        for w in rep["warnings"][:15]:
            print(f"  [WARN] {w['rule']}: {w['message']}")
        if rep["warning_count"] > 15:
            print(f"  ... ({rep['warning_count'] - 15} more baseline warnings)")
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
