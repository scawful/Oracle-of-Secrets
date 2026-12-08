#!/usr/bin/env python3
"""Fail when an OOSG window sheet row reaches a map it was not authored for.

The OOSG window ($DF..$FE, Core/gfx_sheet_table.asm) is per world, not per map:
a `Data/graphics/source_sprite_sheets.json` entry for world 2 replaces that
sheet ID for every area $80-$BF. Each entry's maps are declared in
`Data/graphics/window_sheet_claims.json` as `"W<world> $<sheet>": ["B0", ...]`.

For every json entry and each overworld world it lists (0, 1, 2, and 4 = the
Lyra plane read only by tail maps $A0-$BF), this lists
the maps of that world whose area header loads the sheet (static slots 0-15
and the sheets of the spritesets of all three phases) and fails when a map
outside the claim loads it, or when a used row has no claim. World 3 (dungeon
rooms) is reported as skipped.

Area data comes from `z3ed gfx-sheet-inventory` (game-side tables, maps
$00-$9F) plus the native tail-map directory ($A0-$BF), both via
Scripts/Build/gfx_ledger.py. The inventory needs a built ROM (it reads the
OOSG window header the build writes).

A row with "flag": "ENABLE_X" is checked only when !ENABLE_X is 1 in
Config/feature_flags.asm (the build's values), matching
`sheet_overrides.py --respect-flags`; flag-off rows are noted and skipped.

Usage:
  python3 Scripts/Validate/check_window_sheet_claims.py --rom Roms/oos168x.sfc
  python3 Scripts/Validate/check_window_sheet_claims.py --rom <rom> --seed   # print current users
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "Data/graphics/source_sprite_sheets.json"
CLAIMS = ROOT / "Data/graphics/window_sheet_claims.json"
WINDOW = range(0xDF, 0xFF)
LYRA_WORLD = 4
LYRA_MAPS = range(0xA0, 0xC0)
OVERWORLD_WORLDS = (0, 1, 2, LYRA_WORLD)
SPRITE_SHEET_OFFSET = 0x73


def claim_key(world: int, sheet: int) -> str:
    return f"W{world} ${sheet:02X}"


def area_loads(inv: dict) -> dict[int, set[int]]:
    """Map id -> every global sheet its header loads (statics + spritesets)."""
    spritesets = {int(k): v for k, v in inv.get("spritesets", {}).items()}
    areas: dict[int, dict] = {int(k): v for k, v in inv.get("overworld_areas", {}).items()}
    for k, v in inv.get("tail_areas", {}).items():
        areas[int(k)] = v
    loads: dict[int, set[int]] = {}
    for area, row in areas.items():
        sheets = set(row.get("static_graphics", []))
        for sid in row.get("sprite_graphics", []):
            sheets.update(s + SPRITE_SHEET_OFFSET for s in spritesets.get(sid, []) if s)
        loads[area] = sheets
    return loads


def disabled_flags(spec: dict, defines: dict[str, int]) -> frozenset[str]:
    """Row flags whose !define is 0 or missing in this build."""
    flags = {e["flag"] for e in spec["sheets"] if "global_sheet" in e and e.get("flag")}
    return frozenset(f for f in flags if defines.get(f, 0) != 1)


def window_rows(spec: dict, disabled: frozenset[str] = frozenset()) -> dict[tuple[int, int], list[str]]:
    """(world, sheet) -> sources of the json entries that own that window row."""
    rows: dict[tuple[int, int], list[str]] = {}
    for entry in spec["sheets"]:
        if "global_sheet" not in entry or entry.get("flag") in disabled:
            continue
        sheet = int(entry["global_sheet"], 16)
        for world in entry["worlds"]:
            rows.setdefault((world, sheet), []).append(entry["source"])
    return rows


def users(loads: dict[int, set[int]], world: int, sheet: int,
          lyra_rows: frozenset[int] = frozenset()) -> list[int]:
    """Maps whose header loads `sheet` and resolve it through this world's row.

    World 4 is the Lyra plane: only tail maps $A0-$BF read it. A tail map reads
    the World 2 row only when no World 4 row claims that sheet (lyra_rows).
    """
    if world == LYRA_WORLD:
        return sorted(m for m, s in loads.items() if m in LYRA_MAPS and sheet in s)
    return sorted(m for m, s in loads.items() if m >> 6 == world and sheet in s
                  and not (world == 2 and m in LYRA_MAPS and sheet in lyra_rows))


def lyra_sheets(rows) -> frozenset[int]:
    return frozenset(sheet for world, sheet in rows if world == LYRA_WORLD)


def check(spec: dict, claims: dict[str, list[str]], loads: dict[int, set[int]],
          disabled: frozenset[str] = frozenset()):
    errors, notes = [], []
    if len(loads) < 0xC0:
        errors.append(f"area data covers {len(loads)} of 192 maps; refusing a partial check")
    for flag in sorted(disabled):
        off = [e["global_sheet"] for e in spec["sheets"] if e.get("flag") == flag]
        notes.append(f"!{flag} is off: skipped rows {' '.join(off)}")
    rows = window_rows(spec, disabled)
    lyra = lyra_sheets(rows)
    for (world, sheet), sources in sorted(rows.items()):
        key = claim_key(world, sheet)
        if world not in OVERWORLD_WORLDS:
            notes.append(f"{key}: dungeon rooms, skipped")
            continue
        found = users(loads, world, sheet, lyra)
        if key not in claims:
            if found:
                errors.append(f"{key} ({', '.join(sources)}): loaded by "
                              f"{' '.join(f'${m:02X}' for m in found)} but has no claim in {CLAIMS.name}")
            else:
                notes.append(f"{key}: no map loads this row and no claim")
            continue
        claimed = {int(m, 16) for m in claims[key]}
        foreign = [m for m in found if m not in claimed]
        if foreign:
            errors.append(f"{key} ({', '.join(sources)}): window row leaks into "
                          f"{' '.join(f'${m:02X}' for m in foreign)} (claim: {' '.join(claims[key])})")
        stale = sorted(claimed - set(found))
        if stale:
            notes.append(f"{key}: claimed maps no longer load it: {' '.join(f'${m:02X}' for m in stale)}")
    for key in sorted(set(claims) - {claim_key(w, s) for w, s in window_rows(spec)}):
        errors.append(f"{key}: claim has no json entry")
    return errors, notes


def seed(spec: dict, loads: dict[int, set[int]]) -> dict[str, list[str]]:
    out = {}
    rows = window_rows(spec)
    lyra = lyra_sheets(rows)
    for world, sheet in sorted(rows):
        if world in OVERWORLD_WORLDS:
            found = users(loads, world, sheet, lyra)
            if found:
                out[claim_key(world, sheet)] = [f"{m:02X}" for m in found]
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--rom", type=Path, help="built ROM (copied; never written)")
    src.add_argument("--inventory", type=Path, help="gfx_ledger inventory JSON with tail_areas")
    ap.add_argument("--spec", type=Path, default=SPEC)
    ap.add_argument("--claims", type=Path, default=CLAIMS)
    ap.add_argument("--seed", action="store_true", help="print claims from current users and exit")
    args = ap.parse_args(argv)

    if args.rom:
        sys.path.insert(0, str(ROOT / "Scripts/Build"))
        import gfx_ledger  # noqa: E402
        inv = gfx_ledger.run_inventory(args.rom)
    else:
        inv = json.loads(args.inventory.read_text())
    spec = json.loads(args.spec.read_text())
    loads = area_loads(inv)
    if args.seed:
        print(json.dumps({"claims": seed(spec, loads)}, indent=2))
        return 0
    claims = json.loads(args.claims.read_text())["claims"]
    sys.path.insert(0, str(ROOT / "Scripts/Generate"))
    from asm_source import _load_global_defines  # noqa: E402
    disabled = disabled_flags(spec, _load_global_defines(ROOT))
    errors, notes = check(spec, claims, loads, disabled)
    for line in notes:
        print(f"note: {line}")
    for line in errors:
        print(f"FAIL: {line}")
    print(f"window sheet claims: {len(errors)} failure(s), {len(window_rows(spec, disabled))} rows checked")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
