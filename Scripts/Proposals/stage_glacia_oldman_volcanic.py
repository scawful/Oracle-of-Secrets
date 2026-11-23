#!/usr/bin/env python3
"""Audit and optionally stage Dark World volcanic portal proposals for D5 / Old Man.

Inspects a read-only overworld ROM (`--rom`, defaulting to `--dry-run`) to audit:
  1. Volcanic Warp Pad removal (`0x212` -> `0x07A` at `OW $03 (10,5)`, `OW $07 (7,5)`, `OW $07 (25,6)`).
  2. Portal & seam isolation of `OW $43-$47` from reachable Dark World areas (`OW $42` Glacia Courtyard and `OW $4B` Sanctuary north cliff).
  3. End-to-end 8x8 sub-tile reachability of the Old Man escort route:
     - `OW $43` `Ent $4F` `(22,11)` (`$00D0` -> `$00D1`)
     - `OW $44` `Ent $52` `(6,18)` -> North/East ladders (`0x22`) -> `OW $45` SW Mirror terrace `(0..8, 24..29)`
     - Magic Mirror landing `OW $05` `(0..8, 24..28)` -> `Ent $30` `(6,22)` (`$00E4` Old Man Home)
     - West broken-bridge return check on `OW $04` (`0x0A7` pit + `0x20F` Glove/Hookshot rock at `(20,26)`).

Optional `--portal-option` staging on a disposable copy (`--stage-dir`, never inside
`.yazeproj`, `Roms/`, `DevBuilds/`, repo worktrees, or the main checkout):
  - `none`        : Read-only audit only (zero tile writes).
  - `pad03`       : Restore `OW $03 (10,5)` Snow Mountain Warp Pad (`0x07A -> 0x212`);
                    still gated by `Overworld/lupo_pad_gate.asm` unless authorized.
  - `dw42_seam`   : Open 32px pass at `OW $42 (28..31, 21..22) -> 0x307` and
                    `OW $43 (0..2, 21..22) -> 0x432` joining Glacia Courtyard to Volcanic West.
  - `dw4b_canyon` : Cut a 2-tile rock ladder (`x=20..21`) up `OW $4B (0..7)` into `OW $43 (29..31)`.
"""
from __future__ import annotations

import argparse
from collections import deque
from hashlib import sha256
import json
from pathlib import Path
import sys
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Proposals", "Scripts/Build"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

from apply_graveyard_k1_kalyxo_20261121 import _flush_z3ed_tile_writes  # noqa: E402
from check_overworld_seams import OverworldContext  # noqa: E402
from overworld_route_rules import FLOOR_TYPES  # noqa: E402
from stage_ow51_ordinary_crossing import validate_safe_write_target  # noqa: E402

PORTAL_OPTIONS = ("none", "pad03", "dw42_seam", "dw4b_canyon")
DEFAULT_OUTPUT_PREFIX = "volcanic_portal"

VOLCANIC_WARP_PADS = (
    (0x03, 10, 5),
    (0x07, 7, 5),
    (0x07, 25, 6),
)

KEY_COORDS = {
    "ow42_courtyard": (0x42, 20, 16),
    "ow43_ent4f_step": (0x43, 22, 12),
    "ow43_west_seam": (0x43, 3, 21),
    "ow43_canyon_floor": (0x43, 20, 28),
    "ow44_ent52_step": (0x44, 6, 19),
    "ow45_mirror_spot": (0x45, 4, 26),
    "ow05_mirror_land": (0x05, 4, 26),
    "ow05_ent30_step": (0x05, 6, 23),
    "ow04_west_rock": (0x04, 20, 26),
    "ow4b_north_alley": (0x4B, 20, 8),
}

WALKABLE_SUBTILE_TYPES = FLOOR_TYPES | {0x22}  # Ordinary floor + climbable ladders


def _is_walkable_subtile(ctx: OverworldContext, area: int, tx: int, ty: int, sx: int, sy: int) -> bool:
    grid = ctx.screen_grid(area)
    tid = grid[ty][tx]
    quad_idx = ((sy & 1) << 1) | (sx & 1)
    return ctx.tile16_quadrant_types(area, tid)[quad_idx] in WALKABLE_SUBTILE_TYPES


def _can_reach(
    ctx: OverworldContext,
    areas: tuple[int, ...],
    start: tuple[int, int, int],
    goal: tuple[int, int, int],
) -> bool:
    """8x8 sub-tile BFS across adjoining 32x32-tile screens."""
    area_coords = {a: (a % 8, a // 8) for a in areas}
    coord_to_area = {v: k for k, v in area_coords.items()}

    def tile_center_sub(area: int, tx: int, ty: int) -> list[tuple[int, int, int]]:
        return [
            (area, tx * 2 + dx, ty * 2 + dy)
            for dy in (0, 1)
            for dx in (0, 1)
            if _is_walkable_subtile(ctx, area, tx, ty, tx * 2 + dx, ty * 2 + dy)
        ]

    seeds = tile_center_sub(*start)
    targets = set(tile_center_sub(*goal))
    if not seeds or not targets:
        return False
    if set(seeds) & targets:
        return True

    visited = set(seeds)
    queue: deque[tuple[int, int, int]] = deque(seeds)
    while queue:
        area, sx, sy = queue.popleft()
        ax, ay = area_coords[area]
        for dsx, dsy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nsx, nsy = sx + dsx, sy + dsy
            nax, nay = ax, ay
            if nsx < 0:
                nax -= 1
                nsx = 63
            elif nsx >= 64:
                nax += 1
                nsx = 0
            if nsy < 0:
                nay -= 1
                nsy = 63
            elif nsy >= 64:
                nay += 1
                nsy = 0
            na = coord_to_area.get((nax, nay))
            if na is None or (na, nsx, nsy) in visited:
                continue
            if _is_walkable_subtile(ctx, na, nsx // 2, nsy // 2, nsx, nsy):
                node = (na, nsx, nsy)
                if node in targets:
                    return True
                visited.add(node)
                queue.append(node)
    return False


def audit_volcanic_state(ctx: OverworldContext) -> dict[str, Any]:
    """Audit volcanic warp pads, entrances/rocks, and end-to-end route reachability."""
    pad_tiles: dict[str, str] = {}
    for area, tx, ty in VOLCANIC_WARP_PADS:
        tid = ctx.screen_grid(area)[ty][tx]
        pad_tiles[f"0x{area:02X}@({tx},{ty})"] = f"0x{tid:03X}"

    all_0x4b_pads: list[str] = []
    for area in range(min(0x80, ctx.capacity)):
        grid = ctx.screen_grid(area)
        for ty in range(32):
            for tx in range(32):
                if 0x4B in ctx.tile16_quadrant_types(area, grid[ty][tx]):
                    all_0x4b_pads.append(f"0x{area:02X}@({tx},{ty}):0x{grid[ty][tx]:03X}")

    ow04_grid = ctx.screen_grid(0x04)
    bridge_pit_tiles = [f"0x{ow04_grid[26][tx]:03X}" for tx in range(24, 28)]
    west_rock_tile = ow04_grid[26][20]

    dw_areas = (0x42, 0x43, 0x44, 0x45, 0x4B)
    lw_areas = (0x03, 0x04, 0x05)

    return {
        "capacity": ctx.capacity,
        "volcanic_pad_slots": pad_tiles,
        "all_0x4b_warp_pads": all_0x4b_pads,
        "ow04_broken_bridge_row26_x24_27": bridge_pit_tiles,
        "ow04_west_rock_20_26": f"0x{west_rock_tile:03X}",
        "reachability": {
            "ow42_to_ow43_ent4f": _can_reach(
                ctx, dw_areas, KEY_COORDS["ow42_courtyard"], KEY_COORDS["ow43_ent4f_step"]
            ),
            "ow4b_to_ow43_ent4f": _can_reach(
                ctx, dw_areas, KEY_COORDS["ow4b_north_alley"], KEY_COORDS["ow43_ent4f_step"]
            ),
            "ow43_west_seam_to_ent4f": _can_reach(
                ctx, (0x43,), KEY_COORDS["ow43_west_seam"], KEY_COORDS["ow43_ent4f_step"]
            ),
            "ow44_ent52_to_ow45_mirror": _can_reach(
                ctx, (0x44, 0x45), KEY_COORDS["ow44_ent52_step"], KEY_COORDS["ow45_mirror_spot"]
            ),
            "ow05_mirror_to_ent30_home": _can_reach(
                ctx, lw_areas, KEY_COORDS["ow05_mirror_land"], KEY_COORDS["ow05_ent30_step"]
            ),
            "ow04_bridge_blocks_east_walk": not _can_reach(
                ctx, lw_areas, KEY_COORDS["ow04_west_rock"], KEY_COORDS["ow05_ent30_step"]
            ),
        },
    }


def plan_portal_edits(
    ctx: OverworldContext, portal_option: str
) -> list[tuple[int, int, int, int, int]]:
    """Build verified `(area, x, y, old, new)` tile edits for `--portal-option`."""
    if portal_option not in PORTAL_OPTIONS:
        raise ValueError(f"Unsupported --portal-option {portal_option!r}")
    if portal_option == "none":
        return []

    edits: list[tuple[int, int, int, int, int]] = []
    if portal_option == "pad03":
        cur = ctx.screen_grid(0x03)[5][10]
        if cur != 0x07A:
            raise ValueError(f"Expected OW $03 (10,5) == 0x07A, got 0x{cur:03X}")
        edits.append((0x03, 10, 5, 0x07A, 0x212))
        return edits

    if portal_option == "dw42_seam":
        g42 = ctx.screen_grid(0x42)
        g43 = ctx.screen_grid(0x43)
        expected_42 = {
            21: {28: 0x059, 29: 0x05A, 30: 0x059, 31: 0x05A},
            22: {28: 0x072, 29: 0x073, 30: 0x072, 31: 0x073},
        }
        expected_43 = {
            21: {0: 0x409, 1: 0x409, 2: 0x4A4},
            22: {0: 0x409, 1: 0x409, 2: 0x4A4},
        }
        for ty, cols in expected_42.items():
            for tx, exp in cols.items():
                cur = g42[ty][tx]
                if cur != exp:
                    raise ValueError(
                        f"OW $42 ({tx},{ty}) mismatch: got 0x{cur:03X}, expected 0x{exp:03X}"
                    )
                edits.append((0x42, tx, ty, cur, 0x307))
        for ty, cols in expected_43.items():
            for tx, exp in cols.items():
                cur = g43[ty][tx]
                if cur != exp:
                    raise ValueError(
                        f"OW $43 ({tx},{ty}) mismatch: got 0x{cur:03X}, expected 0x{exp:03X}"
                    )
                edits.append((0x43, tx, ty, cur, 0x432))
        return edits

    # portal_option == "dw4b_canyon"
    g43 = ctx.screen_grid(0x43)
    g4b = ctx.screen_grid(0x4B)
    plan_43 = (
        (20, 29, 0x4D9, 0xE4E),
        (21, 29, 0x4D9, 0xE4F),
        (20, 30, 0x409, 0xE3E),
        (21, 30, 0x409, 0xE3F),
        (20, 31, 0x409, 0xE3C),
        (21, 31, 0x409, 0xE3D),
    )
    for tx, ty, exp, new_tid in plan_43:
        cur = g43[ty][tx]
        if cur != exp:
            raise ValueError(f"OW $43 ({tx},{ty}) mismatch: got 0x{cur:03X}, expected 0x{exp:03X}")
        edits.append((0x43, tx, ty, cur, new_tid))
    for ty in range(8):
        exp_tid = 0x641 if ty == 4 else 0x643
        for tx, new_tid in ((20, 0xE3C), (21, 0xE3D)):
            cur = g4b[ty][tx]
            if cur != exp_tid:
                raise ValueError(
                    f"OW $4B ({tx},{ty}) mismatch: got 0x{cur:03X}, expected 0x{exp_tid:03X}"
                )
            edits.append((0x4B, tx, ty, cur, new_tid))
    return edits


def _policy_note(portal_option: str) -> str:
    if portal_option == "pad03":
        return (
            "POLICY OPTION ONLY: Tile16 0x212 placed on OW $03 (10,5), but "
            "Overworld/lupo_pad_gate.asm still rejects LW $03 -> DW $43 until scawful authorizes unlocking it."
        )
    if portal_option == "dw42_seam":
        return (
            "Preserves Overworld/lupo_pad_gate.asm untouched; connects OW $42 Glacia Courtyard "
            "directly across the eastern dead-tree/ash crust into OW $43."
        )
    if portal_option == "dw4b_canyon":
        return (
            "Preserves Overworld/lupo_pad_gate.asm untouched; opens OW $4B north cliff ladder "
            "into OW $43 south canyon (art pass recommended for brown cliff vs lava ladder palette)."
        )
    return "Dry-run audit only; no ROM writes or portal policy changes."


def run_dry_run(
    rom_path: Path | None, portal_option: str, expected_sha256: str | None
) -> dict[str, Any]:
    if rom_path is None:
        return {
            "mode": "dry-run-static",
            "portal_option": portal_option,
            "policy_note": _policy_note(portal_option),
        }
    base_bytes = rom_path.read_bytes()
    base_sha = sha256(base_bytes).hexdigest()
    if expected_sha256 is not None and base_sha != expected_sha256:
        raise ValueError(f"Input ROM sha256 {base_sha} != expected {expected_sha256}")
    ctx = OverworldContext(base_bytes)
    before = audit_volcanic_state(ctx)
    edits = plan_portal_edits(ctx, portal_option)
    return {
        "mode": "dry-run",
        "portal_option": portal_option,
        "base": str(rom_path),
        "base_sha256": base_sha,
        "policy_note": _policy_note(portal_option),
        "edit_count": len(edits),
        "planned_edits": [
            {
                "area": f"0x{a:02X}",
                "x": x,
                "y": y,
                "old": f"0x{old:03X}",
                "new": f"0x{new:03X}",
            }
            for a, x, y, old, new in edits
        ],
        "audit": before,
    }


def stage_portal_option(
    rom_path: Path,
    stage_dir: Path,
    *,
    portal_option: str,
    output_name: str | None = None,
    expected_sha256: str | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Copy `--rom` to `--stage-dir`, apply `--portal-option`, and verify post-state."""
    if portal_option == "none":
        raise ValueError("Refusing --stage-dir with --portal-option none (use --dry-run)")

    filename = output_name or f"{DEFAULT_OUTPUT_PREFIX}_{portal_option}.sfc"
    staged = stage_dir / filename
    validate_safe_write_target(stage_dir)
    validate_safe_write_target(staged)
    if staged.resolve() == rom_path.resolve():
        raise RuntimeError(f"Staged output resolves to input --rom: {staged}")
    if staged.exists() and not overwrite:
        raise RuntimeError(f"Staged ROM exists (pass --overwrite to replace): {staged}")

    base_bytes = rom_path.read_bytes()
    base_sha = sha256(base_bytes).hexdigest()
    if expected_sha256 is not None and base_sha != expected_sha256:
        raise ValueError(f"Input ROM sha256 {base_sha} != expected {expected_sha256}")

    original = OverworldContext(base_bytes)
    before = audit_volcanic_state(original)
    edits = plan_portal_edits(original, portal_option)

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
    if original.ow_tt != result.ow_tt or original.page_tile16 != result.page_tile16:
        raise RuntimeError("Collision or page_tile16 table mutated unexpectedly")

    observed: dict[tuple[int, int, int], tuple[int, int]] = {}
    for screen in range(original.capacity):
        grid_before = original.screen_grid(screen)
        grid_after = result.screen_grid(screen)
        for y, (old_row, new_row) in enumerate(zip(grid_before, grid_after)):
            for x, (old, new) in enumerate(zip(old_row, new_row)):
                if old != new:
                    observed[(screen, x, y)] = (old, new)
    expected_map = {(a, x, y): (old, new) for a, x, y, old, new in edits}
    if observed != expected_map:
        raise RuntimeError(f"Observed tile diff mismatch: {len(observed)} vs {len(expected_map)}")

    after = audit_volcanic_state(result)
    reach = after["reachability"]
    if portal_option == "dw42_seam" and not reach["ow42_to_ow43_ent4f"]:
        raise RuntimeError("dw42_seam staged, but OW $42 courtyard still cannot reach Ent $4F")
    if portal_option == "dw4b_canyon" and not reach["ow4b_to_ow43_ent4f"]:
        raise RuntimeError("dw4b_canyon staged, but OW $4B north alley still cannot reach Ent $4F")
    if portal_option == "pad03" and "0x03@(10,5):0x212" not in after["all_0x4b_warp_pads"]:
        raise RuntimeError("pad03 staged, but OW $03 (10,5) 0x212 pad not observed")

    if sha256(rom_path.read_bytes()).hexdigest() != base_sha:
        raise RuntimeError("Input ROM hash mutated unexpectedly")

    return {
        "mode": "stage",
        "portal_option": portal_option,
        "policy_note": _policy_note(portal_option),
        "base": str(rom_path),
        "base_sha256": base_sha,
        "staged": str(staged),
        "staged_sha256": sha256(staged_bytes).hexdigest(),
        "edit_count": len(edits),
        "before": before,
        "after": after,
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rom", type=Path, help="Input ROM (read-only; required for --stage-dir).")
    ap.add_argument(
        "--portal-option",
        choices=PORTAL_OPTIONS,
        default="none",
        help="Volcanic portal option to validate or stage (default: none).",
    )
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Audit without writing files (default).")
    mode.add_argument("--stage-dir", type=Path, help="Disposable non-repo output directory.")
    ap.add_argument("--output-name", default=None, help="Optional staged ROM filename.")
    ap.add_argument("--expected-sha256", default=None, help="Optional expected input ROM SHA-256.")
    ap.add_argument("--overwrite", action="store_true", help="Overwrite existing staged ROM.")
    ap.add_argument("--json", action="store_true", help="Emit JSON output.")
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
            report = stage_portal_option(
                args.rom,
                args.stage_dir,
                portal_option=args.portal_option,
                output_name=args.output_name,
                expected_sha256=args.expected_sha256,
                overwrite=args.overwrite,
            )
        else:
            report = run_dry_run(args.rom, args.portal_option, args.expected_sha256)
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
            f"[{report['mode']}] option={report['portal_option']} "
            f"edits={report.get('edit_count', 0)}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
