#!/usr/bin/env python3
"""Stage and verify an ordinary crossing on an isolated copy of OW $51.

Replaces the 12x4 Minish/Moosh ($65) chasm gap in OW $51 cols 11..22, rows 15..18
with an ordinary walkable dirt crossing bounded by existing rim tiles:
  - row 15: south rim copied from row 21 cols 11..22 (col 12 repeated across interior)
  - row 16: deck copied from col 10 (0x307, collision 0,0,0,0)
  - row 17: north cap copied from row 11 cols 11..22
  - row 18: feet copied from row 12 cols 11..22

Never modifies `.yazeproj/`, `Roms/`, `DevBuilds/`, repo worktrees, or the main
checkout. Defaults to `--dry-run` (zero writes). When `--stage-dir` is given,
copies `--rom` into the staging directory and applies tile writes only to the
staged copy via `z3ed`.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Proposals", "Scripts/Build"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

from apply_graveyard_k1_kalyxo_20261121 import _flush_z3ed_tile_writes  # noqa: E402
from check_overworld_route import audit_route  # noqa: E402
from check_overworld_seams import OverworldContext  # noqa: E402
from overworld_route_rules import RouteState  # noqa: E402

AREA = 0x51
EXPECTED_BANK_TILE16 = 0x307
EXPECTED_GAP_TILE16 = 0x697
EXPECTED_EDIT_COUNT = 48
ROUTE_WAYPOINTS = ((160, 248), (368, 248))
DEFAULT_STATE = RouteState("gbc", 0, False, False)
DEFAULT_OUTPUT_NAME = "ow51_ordinary_crossing.sfc"


def validate_safe_write_target(dest: Path) -> None:
    """Forbid writes inside `.yazeproj`, `Roms/`, `DevBuilds/`, repo, or main checkout."""
    resolved = dest.expanduser().resolve()
    parts_lower = {p.lower() for p in resolved.parts}
    if any(p.endswith(".yazeproj") for p in parts_lower):
        raise RuntimeError(f"Refusing write inside .yazeproj bundle: {resolved}")
    if "roms" in parts_lower:
        raise RuntimeError(f"Refusing write inside Roms/: {resolved}")
    if "devbuilds" in parts_lower:
        raise RuntimeError(f"Refusing write inside DevBuilds/: {resolved}")
    root_resolved = ROOT.resolve()
    if resolved == root_resolved or root_resolved in resolved.parents:
        raise RuntimeError(f"Refusing write inside repository tree: {resolved}")
    for candidate in (
        root_resolved.parent / "oracle-of-secrets",
        root_resolved.parent.parent / "oracle-of-secrets",
    ):
        if candidate.exists():
            cand_res = candidate.resolve()
            if resolved == cand_res or cand_res in resolved.parents:
                raise RuntimeError(f"Refusing write inside main checkout: {resolved}")


def plan_crossing_edits(ctx: OverworldContext) -> list[tuple[int, int, int, int, int]]:
    """Validate OW $51 chasm preimage and return the 48 `(area, x, y, old, new)` edits."""
    if ctx.capacity != 192:
        raise ValueError(f"Expected 192-map overworld capacity, got {ctx.capacity}")
    grid = ctx.screen_grid(AREA)
    if grid[16][10] != EXPECTED_BANK_TILE16 or grid[16][23] != EXPECTED_BANK_TILE16:
        raise ValueError(
            f"OW $51 crossing anchor mismatch: (10,16)=0x{grid[16][10]:03X}, "
            f"(23,16)=0x{grid[16][23]:03X} (expected 0x{EXPECTED_BANK_TILE16:03X})"
        )
    if grid[16][11:23] != [EXPECTED_GAP_TILE16] * 12:
        raise ValueError("OW $51 row 16 cols 11..22 do not match expected 0x697 chasm span")
    quad = ctx.tile16_quadrant_types(AREA, EXPECTED_BANK_TILE16)
    if quad != (0, 0, 0, 0):
        raise ValueError(f"Expected 0x{EXPECTED_BANK_TILE16:03X} collision (0,0,0,0), got {quad}")

    deck = [grid[16][10]] * 12
    new_rows = {
        15: [grid[21][11], *([grid[21][12]] * 10), grid[21][22]],
        16: deck,
        17: grid[11][11:23],
        18: grid[12][11:23],
    }
    edits = [
        (AREA, x, y, grid[y][x], tile)
        for y, row in new_rows.items()
        for x, tile in enumerate(row, start=11)
    ]
    if len(edits) != EXPECTED_EDIT_COUNT:
        raise ValueError(f"Expected {EXPECTED_EDIT_COUNT} crossing edits, got {len(edits)}")
    if not all(old != new for _, _, _, old, new in edits):
        raise ValueError("Crossing preimage already modified or contains no-op edits")
    return edits


def audit_crossing_routes(ctx: OverworldContext) -> list[dict[str, Any]]:
    """Run west<->east GBC route preflight checks across the OW $51 crossing."""
    west, east = ROUTE_WAYPOINTS
    return [
        audit_route(ctx, AREA, [start, end], DEFAULT_STATE)
        for start, end in ((west, east), (east, west))
    ]


def sprite_list(rom_path: Path) -> Any:
    """Query OW $51 sprites via `z3ed overworld-list-sprites` without modifying the ROM."""
    proc = subprocess.run(
        ["z3ed", "overworld-list-sprites", f"--rom={rom_path}", f"--screen={AREA:02X}", "--format=json"],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(proc.stdout[proc.stdout.index("{") :])["Overworld Sprites"]


def dry_run_crossing(
    rom_path: Path | None = None,
    *,
    expected_sha256: str | None = None,
) -> dict[str, Any]:
    """Validate OW $51 crossing preimage and route status with zero filesystem writes."""
    if rom_path is None:
        return {
            "mode": "dry-run-static",
            "area": f"0x{AREA:02X}",
            "expected_bank_tile16": f"0x{EXPECTED_BANK_TILE16:03X}",
            "expected_gap_tile16": f"0x{EXPECTED_GAP_TILE16:03X}",
            "expected_edit_count": EXPECTED_EDIT_COUNT,
            "target_rows": [15, 16, 17, 18],
            "target_cols": [11, 22],
            "route_waypoints": [list(pt) for pt in ROUTE_WAYPOINTS],
        }

    base_bytes = rom_path.read_bytes()
    base_sha = sha256(base_bytes).hexdigest()
    if expected_sha256 is not None and base_sha != expected_sha256:
        raise ValueError(f"Input ROM sha256 {base_sha} != expected {expected_sha256}")

    original = OverworldContext(base_bytes)
    edits = plan_crossing_edits(original)
    before = audit_crossing_routes(original)
    if not all(r["status"] == "blocked" and r["first_contact"]["tile_type"] == "$65" for r in before):
        raise ValueError(f"Expected pre-crossing route blocked by $65, got: {before}")

    return {
        "mode": "dry-run",
        "area": f"0x{AREA:02X}",
        "base": str(rom_path),
        "base_sha256": base_sha,
        "edit_count": len(edits),
        "verified_tile_changes": edits,
        "before": before,
    }


def stage_crossing(
    rom_path: Path,
    stage_dir: Path,
    *,
    output_name: str = DEFAULT_OUTPUT_NAME,
    expected_sha256: str | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Copy `--rom` to `--stage-dir`, flush the 48 OW $51 edits, and verify post-state."""
    staged = stage_dir / output_name
    validate_safe_write_target(stage_dir)
    validate_safe_write_target(staged)
    if staged.resolve() == rom_path.resolve():
        raise RuntimeError(f"Staged output resolves to input --rom: {staged}")
    if staged.exists() and not overwrite:
        raise RuntimeError(f"Staged ROM already exists (pass --overwrite to replace): {staged}")

    base_bytes = rom_path.read_bytes()
    base_sha = sha256(base_bytes).hexdigest()
    if expected_sha256 is not None and base_sha != expected_sha256:
        raise ValueError(f"Input ROM sha256 {base_sha} != expected {expected_sha256}")

    original = OverworldContext(base_bytes)
    edits = plan_crossing_edits(original)
    before = audit_crossing_routes(original)
    if not all(r["status"] == "blocked" and r["first_contact"]["tile_type"] == "$65" for r in before):
        raise ValueError(f"Expected pre-crossing route blocked by $65, got: {before}")

    stage_dir.mkdir(parents=True, exist_ok=True)
    staged.write_bytes(base_bytes)
    flushed = _flush_z3ed_tile_writes(staged, edits)
    if flushed != len(edits):
        raise RuntimeError(f"Expected {len(edits)} flushed tile writes, got {flushed}")

    staged_bytes = staged.read_bytes()
    result = OverworldContext(staged_bytes)
    if result.capacity != original.capacity:
        raise RuntimeError(f"Capacity changed: {original.capacity} -> {result.capacity}")
    if original.tile16_table != result.tile16_table:
        raise RuntimeError("Global tile16_table mutated unexpectedly")
    if original.ow_tt != result.ow_tt:
        raise RuntimeError("Overworld tile type table (ow_tt) mutated unexpectedly")
    if original.page_tile16 != result.page_tile16:
        raise RuntimeError("page_tile16 table mutated unexpectedly")

    observed: dict[tuple[int, int, int], tuple[int, int]] = {}
    for screen in range(original.capacity):
        grid_before = original.screen_grid(screen)
        grid_after = result.screen_grid(screen)
        for y, (old_row, new_row) in enumerate(zip(grid_before, grid_after)):
            for x, (old, new) in enumerate(zip(old_row, new_row)):
                if old != new:
                    observed[(screen, x, y)] = (old, new)
    expected_map = {(screen, x, y): (old, new) for screen, x, y, old, new in edits}
    if observed != expected_map:
        raise RuntimeError(f"Observed tile diff mismatch: {len(observed)} vs {len(expected_map)}")

    if sprite_list(rom_path) != sprite_list(staged):
        raise RuntimeError("OW $51 actor/sprite list changed during crossing stage")

    after = audit_crossing_routes(result)
    if not all(r["status"] == "clear_static" for r in after):
        raise RuntimeError(f"Post-crossing route not clear_static: {after}")

    if sha256(rom_path.read_bytes()).hexdigest() != base_sha:
        raise RuntimeError("Input ROM hash mutated unexpectedly")

    return {
        "mode": "stage",
        "area": f"0x{AREA:02X}",
        "base": str(rom_path),
        "base_sha256": base_sha,
        "staged": str(staged),
        "staged_sha256": sha256(staged_bytes).hexdigest(),
        "actors_unchanged": True,
        "global_tile16_collision_and_page_tables_unchanged": True,
        "edit_count": len(edits),
        "verified_tile_changes": edits,
        "before": before,
        "after": after,
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rom", type=Path, help="Input ROM (read-only; required for --stage-dir).")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Validate without modifying files (default).")
    mode.add_argument("--stage-dir", type=Path, help="Disposable non-repo, non-.yazeproj output directory.")
    ap.add_argument("--output-name", default=DEFAULT_OUTPUT_NAME, help="Staged ROM filename.")
    ap.add_argument("--expected-sha256", default=None, help="Optional expected SHA-256 of input ROM.")
    ap.add_argument("--overwrite", action="store_true", help="Allow overwriting existing file in --stage-dir.")
    ap.add_argument("--json", action="store_true", help="Emit JSON report.")
    return ap.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.stage_dir is not None and args.rom is None:
        print("error: --rom is required with --stage-dir", file=sys.stderr)
        return 2
    if args.rom is not None and not args.rom.is_file():
        print(f"error: input ROM not found: {args.rom}", file=sys.stderr)
        return 2

    try:
        if args.stage_dir is not None and not args.dry_run:
            report = stage_crossing(
                args.rom,
                args.stage_dir,
                output_name=args.output_name,
                expected_sha256=args.expected_sha256,
                overwrite=args.overwrite,
            )
        else:
            report = dry_run_crossing(args.rom, expected_sha256=args.expected_sha256)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4

    if args.json or args.stage_dir is not None:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"[{report['mode']}] area={report['area']} "
            f"edits={report.get('edit_count', report.get('expected_edit_count'))}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
