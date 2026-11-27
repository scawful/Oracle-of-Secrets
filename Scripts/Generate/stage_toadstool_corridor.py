#!/usr/bin/env python3
"""Stage the Act I Toadstool corridor prototype on a PRIVATE ROM copy.

Sections (run with --sections, default all approved ones):
  arch2a   OW $2A Forest Glade: replace the 1-gap dark Maku tree-door
           ($0246/$0247 at cols 17..18, row 6) with a rounded dappled glade
           hollow under a raised canopy crown, the dirt trail running straight
           into its shade pool (scawful pick: canopy-previews C + A). Two new
           Tile16s ($07F9/$07F7) reuse existing shadow-kit chars.
  telegraph2a  twin stumps + leaf trail on the $2A west lane into $29.
  ne2a     open $2A NE (cols 24..25) north through the canopy into $22.

Safety:
  - Refuses to write the live project ROM or anything under Roms/.
  - Every cell asserts its before-Tile16 so a drifted base fails loudly.
  - Tile16 definitions go through `z3ed overworld-tile16-define`; cells go
    through `z3ed overworld-set-tiles --write` (verified grid readback).

Trigger contract (Overworld/overworld.asm $0EDE29 table + vanilla $0EDE49):
  the probe reads the top-left Tile8 char (AND $01FF) of the Tile16 under
  (Link X+8, Link Y+12). The shade-pool top-left char ($0BF) is the $2A
  table entry (overworld.asm derives it from Tile16 $07F9 at build time), so
  cols 17..18 fire (Link X $0508-$0527). Farore_AlignX2A_Long's POSX=$0518 and
  SW80_MakuReturnCache X=$0518 stay inside the trail. main() asserts no other
  Tile16 with a walkable bottom on $2A shares that char.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts/Build"))
import check_overworld_seams as cos  # noqa: E402

LIVE_PROJECT_ROM = Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"

# Door art char (top half of the Maku tree-door). Base ROMs before the
# 2026-11-27 ow-gfx-phase2 landing use $11EF; after it, $11EE.
def door_char(ctx: cos.OverworldContext) -> int:
    return ctx.tile16_words(0x2A, 0x0247)[0]


def tile16_defs(ctx: cos.OverworldContext) -> list[dict]:
    # Shade-pool chars come from the $23/$2C pal-5 shadow kit already loaded on $2A.
    def S(ch: int, h: int = 0, v: int = 0) -> int:
        return 0x1400 | ch | (0x4000 if h else 0) | (0x8000 if v else 0)
    return [
        # POOL_L / POOL_R: dappled shade pool under the raised canopy crown. Their
        # top-left char ($0BF) is the $2A trigger char; all quarters walkable.
        {"id": "0x7F9", "quads": [f"0x{w:04X}" for w in (S(0xBF), S(0xBF), S(0xBD, 1, 1), S(0xBC, 0, 1))]},
        {"id": "0x7F7", "quads": [f"0x{w:04X}" for w in (S(0xBF), S(0xBF), S(0xBC, 0, 1), S(0xBD, 0, 1))]},
    ]


POOL_L, POOL_R = 0x07F9, 0x07F7
TRIGGER_TILES = (POOL_L, POOL_R)
TRIGGER_TILE16 = POOL_L
TRIGGER_CHAR = 0x00BF

# (map, x, y, before, after)
# scawful 2026-11-27 pick: hybrid of canopy-previews C (rounded dappled glade
# hollow under a raised crown) and A (the dirt trail runs straight into it).
ARCH2A = [
    # row 5: raised keystone crown over the hollow
    (0x2A, 17, 5, 0x0244, 0x009B), (0x2A, 18, 5, 0x0245, 0x009C),
    # row 6: curved shoulders + shade pool (trigger cols 17..18, X $0508-$0527)
    (0x2A, 16, 6, 0x022F, 0x0095), (0x2A, 17, 6, 0x0246, POOL_L),
    (0x2A, 18, 6, 0x0247, POOL_R), (0x2A, 19, 6, 0x0250, 0x009A),
    # canopy caps above the moved alcove walls (smooths both shoulder seams)
    (0x2A, 15, 6, 0x00AF, 0x022F), (0x2A, 20, 6, 0x00AF, 0x0250),
    # rows 7..9: alcove walls at cols 15/20, flowers + leaves, dirt trail 17..18
    (0x2A, 15, 7, 0x001D, 0x0076), (0x2A, 16, 7, 0x0076, 0x00E1),
    (0x2A, 17, 7, 0x0034, 0x00A9), (0x2A, 18, 7, 0x0034, 0x0179),
    (0x2A, 19, 7, 0x0089, 0x0034), (0x2A, 20, 7, 0x001C, 0x0089),
    (0x2A, 15, 8, 0x004F, 0x00D9), (0x2A, 16, 8, 0x00D9, 0x0240),
    (0x2A, 17, 8, 0x0034, 0x00A9), (0x2A, 18, 8, 0x0034, 0x0179),
    (0x2A, 19, 8, 0x00F1, 0x00E1), (0x2A, 20, 8, 0x004E, 0x00F1),
    (0x2A, 15, 9, 0x009C, 0x0095), (0x2A, 16, 9, 0x0095, 0x0034),
    (0x2A, 17, 9, 0x0034, 0x00A9), (0x2A, 18, 9, 0x0034, 0x0179),
    (0x2A, 19, 9, 0x009A, 0x0241), (0x2A, 20, 9, 0x009B, 0x009A),
    # row 10: the existing dirt patch's top edge becomes trail interior
    (0x2A, 17, 10, 0x009E, 0x00A9), (0x2A, 18, 10, 0x017C, 0x0179),
]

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

SECTIONS = {"arch2a": ARCH2A, "telegraph2a": TELEGRAPH2A}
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
    ap.add_argument("--sections", default="arch2a")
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
        defs = Path(td) / "defs.json"
        defs.write_text(json.dumps(tile16_defs(ctx)))
        r = run_json([z3ed, "overworld-tile16-define", f"--rom={args.base}", f"--defs={defs}", f"--out={args.out}"])
        print("tile16-define:", {k: r.get(k) for k in ("problem_count", "lyra_layout", "defined")})
        changes = Path(td) / "changes.json"
        changes.write_text(json.dumps([
            {"map": f"0x{m:02X}", "x": x, "y": y, "tile": f"0x{after:04X}"} for m, x, y, _b, after in edits]))
        r = run_json([z3ed, "overworld-set-tiles", f"--rom={args.out}", "--changes", str(changes), "--write", "--format", "json"])
        info = r.get("Overworld Tiles Write", r)
        print("set-tiles:", {k: info.get(k) for k in ("verified_grid", "bytes_outside_save_ranges", "readback_mismatches")})
        if not info.get("verified_grid") or int(info.get("readback_mismatches", -1)) != 0:
            sys.exit("set-tiles safety check failed")
    if "arch2a" in args.sections.split(","):
        out = cos.OverworldContext(args.out.read_bytes(), ROOT)
        trig = out.tile16_words(0x2A, TRIGGER_TILE16)[0] & 0x01FF
        if trig != TRIGGER_CHAR:
            sys.exit(f"$2A trigger char ${trig:03X} != expected ${TRIGGER_CHAR:03X} (update overworld.asm)")
        g = out.screen_grid(0x2A)
        clash = sorted({t for row in g for t in row
                        if t not in TRIGGER_TILES and out.tile16_words(0x2A, t)[0] & 0x01FF == trig
                        and "walkable" in out.tile16_quadrant_classes(0x2A, t)[2:]})
        if clash:
            sys.exit(f"$2A trigger char ${trig:03X} also on walkable Tile16s {[hex(t) for t in clash]}")
        print(f"$2A trigger char ${trig:03X} unique to Tile16 ${TRIGGER_TILE16:04X}")
    print(f"staged {len(edits)} cells -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
