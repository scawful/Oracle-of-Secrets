#!/usr/bin/env python3
"""Validate dungeon dry/flooded tilemaps, collision planes, and display buffers for Zora/D4 water masks."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

_ROOMS_DIR = Path(__file__).resolve().parent
if str(_ROOMS_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOMS_DIR))

from d4_water_collision import decode_runs  # type: ignore

PLANE_CELLS = 4096

# BG2 animated water overlay tiles and BG1 flooded water / shoreline tile IDs observed in D4 WRAM
WATER_OVERLAY_TILES = {0x1B6, 0x1B7, 0x1B8, 0x1B9}
SHORELINE_TILES = {0x1FC, 0x1FD, 0x1FE, 0x1FF}
MASONRY_WALL_TILES = (
    set(range(0x090, 0x0A0))
    | set(range(0x0A0, 0x0B0))
)
MASONRY_SOLID_COLS = {0x01, 0x04}
SWIM_COL = 0x08
SOLID_REGRESSION_COL = 0x1C


def _unpack_tile_plane(raw: bytes) -> list[int]:
    return [int.from_bytes(raw[i : i + 2], "little") & 0x03FF for i in range(0, len(raw), 2)]


def split_combined_tiles(raw: bytes) -> tuple[list[int], list[int]]:
    """Split a 16KB tiles.bin ($7E2000 BG1 + $7E4000 BG2) into two 4096-entry tile ID lists."""
    if len(raw) < PLANE_CELLS * 2:
        raise ValueError(f"Expected >= 8192 tile bytes, got {len(raw)}")
    bg1 = _unpack_tile_plane(raw[: PLANE_CELLS * 2])
    bg2 = _unpack_tile_plane(raw[PLANE_CELLS * 2 : PLANE_CELLS * 4]) if len(raw) >= PLANE_CELLS * 4 else []
    return bg1, bg2


def split_combined_collision(raw: bytes) -> tuple[bytes, bytes]:
    """Split an 8KB collision.bin ($7F2000 col0 + $7F3000 col1) into two 4096-byte planes."""
    if len(raw) < PLANE_CELLS:
        raise ValueError(f"Expected >= 4096 collision bytes, got {len(raw)}")
    c0 = raw[:PLANE_CELLS]
    c1 = raw[PLANE_CELLS : PLANE_CELLS * 2] if len(raw) >= PLANE_CELLS * 2 else b""
    return c0, c1


def _cell_xy(idx: int) -> list[int]:
    return [idx & 0x3F, (idx >> 6) & 0x3F]


def analyze_wram_planes(
    *,
    label: str,
    dry_bg1: list[int],
    wet_bg2: list[int],
    c0: bytes,
    c1: bytes,
    disp_bg1: list[int] | None = None,
    disp_bg2: list[int] | None = None,
    sample_limit: int = 12,
) -> dict[str, Any]:
    """Check dry vs flooded tilemap/collision/display planes for water-mask invariants."""
    findings: list[dict[str, Any]] = []

    water_on_masonry: list[int] = []
    masonry_to_swim: list[int] = []
    swim_to_solid: list[int] = []
    disp_masonry_under_swim: list[int] = []
    shoreline_on_nonswim: list[int] = []

    n = min(len(c0), len(c1) if c1 else len(c0), len(dry_bg1) if dry_bg1 else PLANE_CELLS)
    for i in range(n):
        col0 = c0[i]
        col1 = c1[i] if c1 else col0
        tid1 = dry_bg1[i] if i < len(dry_bg1) else None
        tid2 = wet_bg2[i] if i < len(wet_bg2) else None

        # 1. Water tile placed on masonry wall/trim tile
        if tid2 is not None and tid2 in WATER_OVERLAY_TILES:
            if col0 in MASONRY_SOLID_COLS or (tid1 is not None and tid1 in MASONRY_WALL_TILES):
                water_on_masonry.append(i)

        # 2. Dry masonry wall/trim overwritten with swim collision 0x08
        if col0 in MASONRY_SOLID_COLS and col1 == SWIM_COL:
            masonry_to_swim.append(i)

        # 3. Unintended swim-to-solid (0x08 -> 0x1C) collision regression
        if col0 == SWIM_COL and col1 == SOLID_REGRESSION_COL:
            swim_to_solid.append(i)

        # 4. Optional VRAM display vs collision divergence
        if disp_bg1 is not None and i < len(disp_bg1):
            dtid1 = disp_bg1[i]
            dtid2 = disp_bg2[i] if (disp_bg2 is not None and i < len(disp_bg2)) else None
            if dtid1 in MASONRY_WALL_TILES and col1 == SWIM_COL:
                disp_masonry_under_swim.append(i)
            # Shoreline tiles only belong over walkable/swim/ledge transitions, never 0x02 wall-spike or unexpected solid
            if (dtid1 in SHORELINE_TILES or (dtid2 is not None and dtid2 in SHORELINE_TILES)) and col1 == 0x02:
                shoreline_on_nonswim.append(i)

    def add_err(code: str, cells: list[int], message: str) -> None:
        if not cells:
            return
        findings.append(
            {
                "severity": "error",
                "code": code,
                "scenario": label,
                "count": len(cells),
                "message": f"{label}: {message} ({len(cells)} cells)",
                "sample_coords": [_cell_xy(idx) for idx in cells[:sample_limit]],
            }
        )

    add_err("WATER_TILE_ON_MASONRY", water_on_masonry, "BG2 water overlay placed on dry masonry/trim tiles")
    add_err("MASONRY_TO_SWIM_COLLISION", masonry_to_swim, "dry solid masonry (0x01/0x04) replaced by swim collision (0x08)")
    add_err("SWIM_TO_SOLID_REGRESSION", swim_to_solid, "swim collision (0x08) regressed to solid (0x1C)")
    add_err(
        "DISPLAY_MASONRY_UNDER_SWIM",
        disp_masonry_under_swim,
        "display BG1 shows dry masonry while collision plane beneath is swim (0x08)",
    )
    add_err(
        "SHORELINE_OVER_NONSIM_02",
        shoreline_on_nonswim,
        "display shoreline tile sits over 0x02 collision",
    )

    return {
        "scenario": label,
        "ok": len(findings) == 0,
        "counts": {
            "water_on_masonry": len(water_on_masonry),
            "masonry_to_swim": len(masonry_to_swim),
            "swim_to_solid": len(swim_to_solid),
            "display_masonry_under_swim": len(disp_masonry_under_swim),
            "shoreline_on_0x02": len(shoreline_on_nonswim),
        },
        "findings": findings,
    }


def check_fixture_dir(folder: Path) -> dict[str, Any]:
    """Audit all *-collision.bin / *-tiles.bin / *-display.bin scenarios inside a directory."""
    col_files = sorted(folder.glob("*-collision.bin"))
    if not col_files:
        raise FileNotFoundError(f"No *-collision.bin files found in {folder}")

    scenarios: list[dict[str, Any]] = []
    all_findings: list[dict[str, Any]] = []
    for col_p in col_files:
        stem = col_p.name[: -len("-collision.bin")]
        c0, c1 = split_combined_collision(col_p.read_bytes())

        tiles_p = folder / f"{stem}-tiles.bin"
        if tiles_p.is_file():
            bg1, bg2 = split_combined_tiles(tiles_p.read_bytes())
        else:
            bg1, bg2 = [], []

        disp_p = folder / f"{stem}-display.bin"
        if disp_p.is_file():
            dbg1, dbg2 = split_combined_tiles(disp_p.read_bytes())
        else:
            dbg1, dbg2 = None, None

        res = analyze_wram_planes(
            label=f"{folder.name}/{stem}",
            dry_bg1=bg1,
            wet_bg2=bg2,
            c0=c0,
            c1=c1,
            disp_bg1=dbg1,
            disp_bg2=dbg2,
        )
        scenarios.append(res)
        all_findings.extend(res["findings"])

    return {
        "mode": "fixture_dir",
        "path": str(folder),
        "ok": len(all_findings) == 0,
        "error_count": len(all_findings),
        "scenario_count": len(scenarios),
        "scenarios": scenarios,
        "findings": all_findings,
    }


def check_d4_water_dir(d4_dir: Path) -> dict[str, Any]:
    """Audit repo Data/Rooms/d4_water/ custom collision run binaries (dry vs flooded)."""
    col_bins = sorted(d4_dir.glob("*-collision.bin"))
    decoded: dict[str, dict[int, int]] = {}
    summary: dict[str, Any] = {}
    findings: list[dict[str, Any]] = []

    for p in col_bins:
        runs = decode_runs(p.read_bytes(), allow_empty=True)
        decoded[p.stem] = runs
        hist = Counter(f"0x{v:02X}" for v in runs.values())
        summary[p.name] = {"cell_count": len(runs), "values": dict(sorted(hist.items()))}

    # Check room 25 low -> high collision delta
    if "25-low-collision" in decoded and "25-high-collision" in decoded:
        low25 = decoded["25-low-collision"]
        high25 = decoded["25-high-collision"]
        swim_regress = [k for k in set(low25) & set(high25) if low25[k] == SWIM_COL and high25[k] == SOLID_REGRESSION_COL]
        masonry_swim = [k for k in set(low25) & set(high25) if low25[k] in MASONRY_SOLID_COLS and high25[k] == SWIM_COL]
        if swim_regress:
            findings.append(
                {
                    "severity": "error",
                    "code": "SWIM_TO_SOLID_REGRESSION",
                    "scenario": "d4_water/25-low->25-high",
                    "count": len(swim_regress),
                    "message": f"Room 0x25 dry->high regresses {len(swim_regress)} swim cells to 0x1C",
                    "sample_coords": [_cell_xy(idx) for idx in swim_regress[:12]],
                }
            )
        if masonry_swim:
            findings.append(
                {
                    "severity": "error",
                    "code": "MASONRY_TO_SWIM_COLLISION",
                    "scenario": "d4_water/25-low->25-high",
                    "count": len(masonry_swim),
                    "message": f"Room 0x25 dry->high overwrites {len(masonry_swim)} masonry cells with swim 0x08",
                    "sample_coords": [_cell_xy(idx) for idx in masonry_swim[:12]],
                }
            )

    # Check room object stream files exist and are non-empty
    stream_bins = {p.name: p.stat().st_size for p in sorted(d4_dir.glob("*.bin")) if not p.name.endswith("-collision.bin")}
    for expected in ("25-low.bin", "25-high.bin", "26-low.bin", "26-high.bin", "37-closed.bin", "37-open.bin"):
        if expected not in stream_bins or stream_bins[expected] == 0:
            findings.append(
                {
                    "severity": "error",
                    "code": "MISSING_OR_EMPTY_D4_STREAM",
                    "scenario": f"d4_water/{expected}",
                    "count": 1,
                    "message": f"Expected non-empty D4 water room stream {expected}",
                }
            )

    return {
        "mode": "d4_water_dir",
        "path": str(d4_dir),
        "ok": len(findings) == 0,
        "error_count": len(findings),
        "collision_runs": summary,
        "stream_sizes": stream_bins,
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=None, help="Directory with *-tiles.bin / *-collision.bin [/ *-display.bin]")
    parser.add_argument("--d4-water-dir", type=Path, default=None, help="Check Data/Rooms/d4_water binary collision runs & streams")
    parser.add_argument("--tiles", type=Path, default=None, help="Combined 16KB tiles dump ($7E2000 + $7E4000)")
    parser.add_argument("--dry-tiles", type=Path, default=None, help="Separate dry BG1 8KB/16KB tiles dump")
    parser.add_argument("--wet-tiles", type=Path, default=None, help="Separate flooded BG2/tiles dump")
    parser.add_argument("--collision", type=Path, default=None, help="Combined 8KB collision dump ($7F2000 + $7F3000)")
    parser.add_argument("--dry-col", type=Path, default=None, help="Separate 4KB dry collision plane ($7F2000)")
    parser.add_argument("--wet-col", type=Path, default=None, help="Separate 4KB wet collision plane ($7F3000)")
    parser.add_argument("--display", type=Path, default=None, help="Optional 16KB VRAM display dump")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    if args.dir is not None:
        report = check_fixture_dir(args.dir.resolve())
    elif args.d4_water_dir is not None:
        report = check_d4_water_dir(args.d4_water_dir.resolve())
    else:
        if args.collision is not None:
            c0, c1 = split_combined_collision(args.collision.read_bytes())
        elif args.dry_col is not None and args.wet_col is not None:
            c0 = args.dry_col.read_bytes()[:PLANE_CELLS]
            c1 = args.wet_col.read_bytes()[:PLANE_CELLS]
        else:
            parser.error("Provide --dir, --d4-water-dir, --collision, or (--dry-col and --wet-col)")

        if args.tiles is not None:
            bg1, bg2 = split_combined_tiles(args.tiles.read_bytes())
        elif args.dry_tiles is not None and args.wet_tiles is not None:
            dry_raw = args.dry_tiles.read_bytes()
            wet_raw = args.wet_tiles.read_bytes()
            bg1 = _unpack_tile_plane(dry_raw[: PLANE_CELLS * 2])
            bg2 = (
                _unpack_tile_plane(wet_raw[PLANE_CELLS * 2 : PLANE_CELLS * 4])
                if len(wet_raw) >= PLANE_CELLS * 4
                else _unpack_tile_plane(wet_raw[: PLANE_CELLS * 2])
            )
        else:
            bg1, bg2 = [], []

        dbg1, dbg2 = split_combined_tiles(args.display.read_bytes()) if args.display is not None else (None, None)
        res = analyze_wram_planes(
            label=str(args.collision or args.wet_col),
            dry_bg1=bg1,
            wet_bg2=bg2,
            c0=c0,
            c1=c1,
            disp_bg1=dbg1,
            disp_bg2=dbg2,
        )
        report = {
            "mode": "single",
            "ok": res["ok"],
            "error_count": len(res["findings"]),
            "scenarios": [res],
            "findings": res["findings"],
        }

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"Dungeon Water Mask ({report['mode']}): ok={report['ok']} errors={report['error_count']}")
        for f in report["findings"]:
            print(f"  [{f['severity'].upper()}] {f['code']}: {f['message']}")

    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
