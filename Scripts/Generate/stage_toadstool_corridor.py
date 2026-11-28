#!/usr/bin/env python3
"""Stage the Act I Toadstool corridor prototype on a PRIVATE ROM copy.

The west telegraph and northeast lane connect the woods while preserving
the original Maku tree doorway. Every map edit checks the input cell.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts/Build"))
import check_overworld_seams as cos  # noqa: E402

LIVE_PROJECT_ROM = Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"

# Vertical tree-lane grammar used by the authored $2A pockets (cols 3..7):
# row type -> (left edge, right edge). Lane interior is plain path $0034.
LANE_EDGES = {
    "B6": (0x00B9, 0x00AE),   # tree-top row (00B6/00AF/0071)
    "1C": (0x0076, 0x0089),   # mid canopy row (001C/001D/001E)
    "4E": (0x00D9, 0x00F1),   # low canopy row (004E/004F/00D6)
    "TOP": (0x00A8, 0x00B0),  # canopy-top row under a clearing (0014/0015/0016)
    "BOT": (0x0095, 0x009A),  # canopy-bottom row over a clearing (009B/009C/009D)
}


def lane(m: int, rows: list[tuple[int, str]], left: int, ctx_grid) -> list[tuple]:
    out = []
    for y, kind in rows:
        le, re = LANE_EDGES[kind]
        row = ctx_grid(m)[y]
        out.append((m, left, y, row[left], le))
        out.append((m, left + 1, y, row[left + 1], 0x0034))
        out.append((m, left + 2, y, row[left + 2], 0x0034))
        out.append((m, left + 3, y, row[left + 3], re))
    return out


def ne_seam(ctx: cos.OverworldContext) -> list[tuple]:
    """Open $2A NE (cols 23..24) north through the canopy into $22's SE clearing.

    Left edge col 22, right edge col 25 (matches $22's own clearing edge at
    (25,28)). Rows 9..12 merge into the arch clearing (col 22 opens up).
    """
    kinds = ["B6", "1C", "4E"]
    g = ctx.screen_grid(0x2A)
    rows2a = [(y, kinds[y % 3]) for y in range(0, 9)]
    edits = lane(0x2A, rows2a, 22, ctx.screen_grid)
    for y in range(9, 13):  # merge with the arch clearing
        for x in (22, 23, 24):
            edits.append((0x2A, x, y, g[y][x], 0x0034))
    edits += [(0x2A, 25, 9, g[9][25], LANE_EDGES["B6"][1]), (0x2A, 25, 10, g[10][25], LANE_EDGES["1C"][1]),
              (0x2A, 25, 11, g[11][25], LANE_EDGES["4E"][1]), (0x2A, 25, 12, g[12][25], LANE_EDGES["BOT"][1])]
    # restore tree-group phase next to the right edge on the irregular B6 rows
    edits += [(0x2A, 26, 6, g[6][26], 0x00B6), (0x2A, 26, 9, g[9][26], 0x00B6)]
    rows22 = [(29, "TOP"), (30, "1C"), (31, "4E")]
    edits += lane(0x22, rows22, 22, ctx.screen_grid)
    g22 = ctx.screen_grid(0x22)
    # grammar fixes (area_set_kit ADJ-NOVEL): lane left edge stays a bottom
    # edge on row 9; $22 row 29 right edge continues the clearing's F1 edge.
    edits += [(0x2A, 22, 9, g[9][22], 0x0095), (0x22, 25, 29, g22[29][25], 0x00AE)]
    return edits


# Lost Woods telegraph on the $2A west lane (rows 10..11 seam into $29):
# twin stumps as gate posts + a leaf trail drifting west.
TELEGRAPH2A = [
    # stumps frame the pocket path that turns west toward the $29 seam
    (0x2A, 4, 14, 0x0034, 0x021B), (0x2A, 8, 17, 0x0034, 0x021B),
    # leaf trail drifting west along rows 10..13
    (0x2A, 5, 13, 0x0034, 0x00E1), (0x2A, 6, 11, 0x0034, 0x00E2),
    (0x2A, 5, 10, 0x0034, 0x00E1), (0x2A, 2, 11, 0x0034, 0x00E2),
    (0x2A, 1, 10, 0x0034, 0x00E1),
]

SECTIONS = {"telegraph2a": TELEGRAPH2A}
DYNAMIC_SECTIONS = {"ne2a": ne_seam}


def find_z3ed() -> str:
    env = os.environ.get("OOS_Z3ED_BIN")
    if env:
        return env
    out = subprocess.run(
        ["bash", "-c", f'source "{ROOT}/Scripts/Build/z3ed_locator.sh" && oos_find_z3ed "{ROOT}"'],
        capture_output=True, text=True, check=True)
    return out.stdout.strip().splitlines()[-1]


def guard(path: Path) -> None:
    p = path.resolve()
    if LIVE_PROJECT_ROM.exists() and p == LIVE_PROJECT_ROM.resolve():
        sys.exit("refusing to write the live project ROM")
    if "Roms" in p.parts or p.name == "rom":
        sys.exit(f"refusing to write {p}")


def run_json(cmd: list[str]) -> dict:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"{cmd[1]} failed rc={proc.returncode}: {proc.stderr[-800:]}\n{proc.stdout[-800:]}")
    i = proc.stdout.find("{")
    return json.loads(proc.stdout[i:]) if i >= 0 else {}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--sections", default="telegraph2a,ne2a")
    args = ap.parse_args()
    guard(args.out)
    z3ed = find_z3ed()

    base = args.base.read_bytes()
    ctx = cos.OverworldContext(base, ROOT)
    edits = []
    for name in args.sections.split(","):
        edits += DYNAMIC_SECTIONS[name](ctx) if name in DYNAMIC_SECTIONS else SECTIONS[name]
    seen = {}
    for e in edits:
        k = (e[0], e[1], e[2])
        # chained edits on one cell: keep the first base assertion, last result
        seen[k] = (e[0], e[1], e[2], seen[k][3], e[4]) if k in seen else e
    edits = list(seen.values())
    bad = []
    for m, x, y, before, _after in edits:
        got = ctx.screen_grid(m)[y][x]
        if got != before:
            bad.append(f"${m:02X} ({x},{y}) expected {before:04X} got {got:04X}")
    if bad:
        sys.exit("base drift:\n  " + "\n  ".join(bad))

    with tempfile.TemporaryDirectory() as td:
        shutil.copyfile(args.base, args.out)
        changes = Path(td) / "changes.json"
        changes.write_text(json.dumps([
            {"map": f"0x{m:02X}", "x": x, "y": y, "tile": f"0x{after:04X}"} for m, x, y, _b, after in edits]))
        r = run_json([z3ed, "overworld-set-tiles", f"--rom={args.out}", "--changes", str(changes), "--write", "--format", "json"])
        info = r.get("Overworld Tiles Write", r)
        print("set-tiles:", {k: info.get(k) for k in ("verified_grid", "bytes_outside_save_ranges", "readback_mismatches")})
        if not info.get("verified_grid") or int(info.get("readback_mismatches", -1)) != 0:
            sys.exit("set-tiles safety check failed")
    print(f"staged {len(edits)} cells -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
