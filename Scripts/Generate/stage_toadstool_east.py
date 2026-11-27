#!/usr/bin/env python3
"""Stage Toadstool Woods East (OW $22) + the Snowpeak Swordsmiths (OW $04) on a
PRIVATE ROM copy.

Sections (--sections, default all):
  smithy04  OW $04 Mount Snowpeak SW clearing: cut the Swordsmiths' forge door
            into the lower cliff face at cols 15..16, rows 16..17, using
            Snowpeak's own cliff-door formation (the same Tile16s as entrance
            $1F at cols 19..20): door $0DFB/$0DFC over $0E03/$0E04, doorstep
            $0757/$0729 with $07B3 lantern posts, plus a $078C stump-and-block
            set beside it. The $22 smithy house Tile16s do not render on $04
            (their front gable and chimney read sheet $64 in slot 4; $04 loads
            $37 there), so the house is not copied.
            Entrance $64 (row 99, room $0121) moves from $22 tile $048E to $04
            tile $081E (cols 15, row 16). Room $0121 has no UnderworldExitData
            row (single-entrance house): the exit restores the cached entrance
            properties, so Link leaves in front of the new door with no exit
            table write. The probed right cell ($0DFC) BL/BR chars match the
            existing ValidDoorTypesExpanded pair already used by entrance $1F.
  glade22   OW $22 -> Toadstool Woods East. Removes the smithy house, yard
            fences and chimney smoke (the $D1 entry at (7,3), phases 1/2, becomes a
            Puffstool $B1 at (12,7), in place), then repaints
            the NW quadrant from a band mask with $22's own green canopy
            grammar (3-row B6/1C/4E period, TOP/BOT rows on y%3==0, edge and
            concave-corner Tile16s mined from $22): a north canopy tongue down
            to row 6, a west-band bulge, and a forest glade (cols 5..14,
            rows 4..15) that opens east to the crossroads and south to the
            $21 path. A burrow mouth ($0918/$0919 over $091A/$091B, the
            formation of entrance $23 on $25) sits under the canopy at
            cols 7..8, rows 7..8 as the future entrance into OOSR $0147.
            No new Tile16 IDs. Does not touch ow-toadstool's cols 23..26
            rows 28..31.
  check29   OW $29: read-only guard. Asserts the NE orange tree (cols 20..23,
            rows 4..7) is the canonical deku stamp and LostWoodsSquirrel $5A
            is at (29,11) in phases 1/2. Writes nothing.

Safety:
  - Refuses to write the live project ROM or anything under Roms/.
  - Every changed cell and table byte asserts its before value.
  - Cells go through `z3ed overworld-set-tiles --write` (verified readback).
  - The $D1 smoke entry is rewritten in place (same length) as a Puffstool in
    the glade; the three sprite pointer tables must stay byte-identical.
  - Prints every ROM PC range written outside z3ed.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts/Build"))
import check_overworld_seams as cos  # noqa: E402

LIVE_PROJECT_ROM = Path.home() / "Zelda/Projects/Oracle-of-Secrets/Oracle-of-Secrets.yazeproj/rom"
PINNED_Z3ED = Path.home() / ".yaze/qualified/c3281ef0e2e28389fb985bd39c84cf1bfe4b8b5d/z3ed"

# ---------------------------------------------------------------------------
# smithy04
# ---------------------------------------------------------------------------
SMITHY04 = [
    # forge door in the lower cliff face (00C9 wall row / 00E3 footing row)
    (0x04, 15, 16, 0x00C9, 0x0DFB), (0x04, 16, 16, 0x00C9, 0x0DFC),
    (0x04, 15, 17, 0x00E3, 0x0E03), (0x04, 16, 17, 0x00E3, 0x0E04),
    # doorstep + lantern posts (bushes cleared)
    (0x04, 14, 18, 0x0036, 0x07B3), (0x04, 15, 18, 0x0036, 0x0757),
    (0x04, 16, 18, 0x0036, 0x0729), (0x04, 17, 18, 0x0034, 0x07B3),
    (0x04, 15, 19, 0x0036, 0x0034),
    # stump-and-block set beside the forge ($04's own 3x2 stump stamp, $04 (11..13,4..5))
    (0x04, 16, 20, 0x0034, 0x078C), (0x04, 17, 20, 0x0034, 0x078D), (0x04, 18, 20, 0x0034, 0x0656),
    (0x04, 16, 21, 0x0034, 0x008E), (0x04, 17, 21, 0x0034, 0x008F), (0x04, 18, 21, 0x0034, 0x0654),
]

ENT_ROW = 99                      # vanilla entrance row for entrance $64
ENT_SCREEN_PC = 0x0DB96F + ENT_ROW * 2
ENT_TILE_PC = 0x0DBA71 + ENT_ROW * 2
ENT_ID_PC = 0x0DBB73 + ENT_ROW
ENT_BEFORE = (0x0022, 0x048E, 0x64)
ENT_AFTER = (0x0004, ((16 << 6) | 15) << 1, 0x64)   # $081E = col 15, row 16


def entrance_patch(rom: bytearray) -> list[str]:
    scr = rom[ENT_SCREEN_PC] | rom[ENT_SCREEN_PC + 1] << 8
    tile = rom[ENT_TILE_PC] | rom[ENT_TILE_PC + 1] << 8
    eid = rom[ENT_ID_PC]
    if (scr, tile, eid) == ENT_AFTER:
        return []
    if (scr, tile, eid) != ENT_BEFORE:
        sys.exit(f"entrance row {ENT_ROW} drift: got screen {scr:04X} tile {tile:04X} id {eid:02X}")
    rom[ENT_SCREEN_PC:ENT_SCREEN_PC + 2] = ENT_AFTER[0].to_bytes(2, "little")
    rom[ENT_TILE_PC:ENT_TILE_PC + 2] = ENT_AFTER[1].to_bytes(2, "little")
    return [f"PC 0x{ENT_SCREEN_PC:06X}..0x{ENT_SCREEN_PC + 1:06X} entrance screen $0022->$0004",
            f"PC 0x{ENT_TILE_PC:06X}..0x{ENT_TILE_PC + 1:06X} entrance tile $048E->$081E"]


def check_no_room_0121_exit(rom: bytes) -> None:
    for i in range(0x4F):
        if (rom[0x15D8A + i * 2] | rom[0x15D8A + i * 2 + 1] << 8) == 0x0121:
            sys.exit(f"room $0121 has exit row {i}: move it too before staging")


# ---------------------------------------------------------------------------
# glade22: band-mask canopy painter ($22 green canopy grammar)
# ---------------------------------------------------------------------------
# Column phase is anchored per mass: the first interior column after a left
# edge is index 0, and a right edge follows index 1 (e.g. "0089 001C 001D 0076").
# The NW masses share the west band's anchor, index = (x - 1) % 3, so edges sit
# on columns with x % 3 == 0 (3, 6, 9, 12), matching the authored $22 masses.
B6 = (0x00B6, 0x00AF, 0x0071)     # row y%3 == 0, mass above and below
R1C = (0x001C, 0x001D, 0x001E)    # y%3 == 1
R4E = (0x004E, 0x004F, 0x00D6)    # y%3 == 2
TOP = (0x0014, 0x0015, 0x0016)    # y%3 == 0, open above
BOT = (0x009B, 0x009C, 0x009D)    # y%3 == 0, open below
EDGE_L = {"B6": 0x00AE, "1C": 0x0089, "4E": 0x00F1, "TOP": 0x00B0, "BOT": 0x009A}  # open on the left
EDGE_R = {"B6": 0x00B9, "1C": 0x0076, "4E": 0x00D9, "TOP": 0x00A8, "BOT": 0x0095}  # open on the right
CONCAVE_BL, CONCAVE_BR = 0x0250, 0x022F   # interior B6 cell next to a BOT cell

# Mass bands per column: band k covers rows 3k+1, 3k+2 and the half rows 3k / 3k+3.
# Band -1 is $1A's canopy above row 0.
BANDS = {c: {-1, 0, 1, 2, 3, 4} for c in range(0, 4)}       # west band, right edge col 3
BANDS.update({c: {-1, 0, 1, 3} for c in (4, 5, 6)})          # north tongue + west bulge (edge col 6)
BANDS.update({c: {-1, 0, 1} for c in (7, 8, 9)})             # north tongue, right edge col 9
BANDS.update({c: {-1, 0} for c in (10, 11, 12)})
BANDS.update({c: {-1, 0, 4} for c in (13, 14)})
BANDS[15] = {-1, 0, 1, 4, 5}   # existing centre mass (not painted, neighbour only)
PAINT = [(x, y) for x in range(0, 10) for y in range(0, 16) if (x, y) != (0, 15)] + \
        [(x, y) for x in range(10, 15) for y in range(0, 15) if not (x >= 13 and y >= 12)]

GROUND = {0x0034, 0x00E1, 0x00E2, 0x0240, 0x0241, 0x003A, 0x006C, 0x009E, 0x009F, 0x017C,
          0x00A3, 0x00C6, 0x0179, 0x00AD, 0x00A1, 0x00AC}


def bands(x: int) -> set[int]:
    if x < 0:
        return BANDS[0]
    return BANDS.get(x, set())


def cell_kind(x: int, y: int):
    """None if open, else 'B6'/'1C'/'4E'/'TOP'/'BOT'."""
    b = bands(x)
    k, p = divmod(y, 3)
    if p == 0:
        up, down = (k - 1) in b, k in b
        if up and down:
            return "B6"
        if down:
            return "TOP"
        if up:
            return "BOT"
        return None
    if k not in b:
        return None
    return "1C" if p == 1 else "4E"


def paint(x: int, y: int) -> int | None:
    kind = cell_kind(x, y)
    if kind is None:
        return None
    left, right = cell_kind(x - 1, y), cell_kind(x + 1, y)
    if left is None:
        return EDGE_L[kind]
    if right is None:
        return EDGE_R[kind]
    xi = (x - 1) % 3
    if kind == "TOP":
        return TOP[xi]
    if kind == "BOT":
        return BOT[xi]
    if kind == "1C":
        return R1C[xi]
    if kind == "4E":
        return R4E[xi]
    if left == "BOT":
        return CONCAVE_BL
    if right == "BOT":
        return CONCAVE_BR
    return B6[xi]


BURROW = {(7, 7): 0x0918, (8, 7): 0x0919, (7, 8): 0x091A, (8, 8): 0x091B}
GLADE_PROPS = {
    # leaf litter at the burrow mouth, sun dapples, stump landmark
    (5, 7): 0x00E1, (9, 9): 0x00E2, (5, 13): 0x00E2,
    (11, 5): 0x0240, (12, 5): 0x0241, (13, 7): 0x003A, (14, 7): 0x0240,
    (7, 10): 0x0240, (8, 10): 0x0241,
    (10, 9): 0x078C, (11, 9): 0x078D, (12, 9): 0x0098,
    (10, 10): 0x008E, (11, 10): 0x008F, (12, 10): 0x0099,
}
# Yard fences / posts outside the painted block (rows 16..20).
FENCE_CLEAR = {(4, 16): 0x0334, (5, 16): 0x010B, (6, 16): 0x010B, (9, 16): 0x0334,
               (4, 17): 0x0EF2, (4, 18): 0x0EF4, (2, 19): 0x0109, (3, 19): 0x066B,
               (4, 19): 0x0334, (2, 20): 0x0334, (3, 20): 0x0104, (4, 20): 0x0108}
TOADSTOOL_KEEP = [(x, y) for x in range(23, 27) for y in range(28, 32)]
SMOKE_SPRITE = 0xD1   # chimney smoke at (7,3), phases 1 and 2


def glade22(ctx: cos.OverworldContext) -> list[tuple]:
    g = ctx.screen_grid(0x22)
    edits = []
    for x, y in PAINT:
        old = g[y][x]
        new = paint(x, y)
        if new is None:
            new = old if old in GROUND else 0x0034
        new = BURROW.get((x, y), GLADE_PROPS.get((x, y), new))
        if new != old:
            edits.append((0x22, x, y, old, new))
    for (x, y), before in FENCE_CLEAR.items():
        edits.append((0x22, x, y, before, 0x0034))
    keep = {(x, y) for _m, x, y, _b, _a in edits}
    clash = keep & set(TOADSTOOL_KEEP)
    if clash:
        sys.exit(f"glade22 would touch ow-toadstool cells {sorted(clash)}")
    return edits


# Snapshot of the $22 NW block on the 68f81c68 lineage (before.sfc / after.sfc).
def glade22_expected_before() -> dict[tuple[int, int], int]:
    rows = {
        0: "0071 00B6 00AF 022F 009B 009C 009D 009B 009C 009D 009B 009C 0250 00B6 00AF",
        1: "001E 001C 001D 0076 00E1 00E2 0034 00E1 00E2 0034 00E1 00E2 0089 001C 001D",
        2: "00D6 004E 004F 00D9 0240 0241 06EB 06EC 071E 071C 0240 0241 00F1 004E 004F",
        3: "0071 00B6 00AF 00B9 003A 0240 06F3 06F4 06F5 070D 003A 0240 009A 009B 009C",
        4: "001E 001C 001D 0076 0034 0034 0718 0719 0713 0715 0034 0034 0109 0240 0241",
        5: "00D6 004E 004F 00D9 0700 0726 06F8 06F9 0711 0701 0727 071A 0109 003A 0240",
        6: "0071 00B6 00AF 00B9 06FE 06FF 070E 070F 06FC 0723 06FA 06F1 0109 0034 0034",
        7: "001E 001C 001D 0076 0706 0707 0716 0717 0704 0705 0702 06FD 0109 0034 0034",
        8: "00D6 004E 004F 00D9 0724 070A 070C 0714 0708 0712 072A 06FB 0109 0034 0034",
        9: "0071 00B6 00AF 00B9 0724 0709 0720 0721 0722 0725 0709 06FB 0109 0034 0034",
        10: "001E 001C 001D 0076 0334 010B 070B 00FB 00FC 0710 0334 010B 010B 0034 0240",
        11: "00D6 004E 004F 00D9 0180 0034 0034 0102 0103 0034 0034 0034 0034 0034 003A",
        12: "0071 00B6 00AF 00B9 0180 00E2 0034 009E 009F 017C 0034 0034 0034 00B0 0014",
        13: "001E 001C 001D 0076 0180 00E1 009E 00A3 00C6 0179 0034 0240 0241 0089 001C",
        14: "00D6 004E 004F 00D9 0180 0034 00AD 00A1 00C6 00AC 0034 003A 0240 00F1 004E",
        15: "009C 009B 009C 0095 0180 0034 0034 00AD 00AC 0034",
    }
    return {(x, y): int(v, 16) for y, r in rows.items() for x, v in enumerate(r.split())}


# ---------------------------------------------------------------------------
# check29 (read-only)
# ---------------------------------------------------------------------------
ORANGE_TREE = [(0x0369, 0x036A, 0x036B, 0x036C), (0x036F, 0x0370, 0x0371, 0x0372),
               (0x0376, 0x0377, 0x0378, 0x0379), (0x009A, 0x0366, 0x0367, 0x0095)]


def check29(ctx: cos.OverworldContext) -> list[str]:
    g = ctx.screen_grid(0x29)
    got = [tuple(g[4 + r][20 + c] for c in range(4)) for r in range(4)]
    out = []
    out.append("orange tree (20..23,4..7): " + ("canonical deku stamp" if got == ORANGE_TREE else f"DIFFERS {got}"))
    for ph in (1, 2):
        spr = ctx.read_sprites(0x29, ph)
        out.append(f"phase {ph} squirrel $5A at (29,11): {(29, 11, 0x5A) in spr}")
    return out


# ---------------------------------------------------------------------------
def find_z3ed() -> str:
    env = os.environ.get("OOS_Z3ED_BIN")
    if env:
        return env
    if PINNED_Z3ED.exists():
        return str(PINNED_Z3ED)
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


SPRITE_PTR_TABLES = (0x141438, 0x141578, 0x1416B8)   # ZS phase 0/1/2 pointer tables ($28:9438/9578/96B8)
SMOKE_NEW = (7, 12, 0xB1)   # (y, x, id): Puffstool, already in $22's p1/p2 lists, in the glade


def retarget_smoke(rom: bytearray) -> list[str]:
    """Rewrite the $22 chimney-smoke entry (y=3,x=7,$D1) in place, same length.

    Pointer tables and every other list byte stay identical (asserted in main).
    """
    import check_tile16_pins as ctp
    done = []
    for ph in (1, 2):
        ptr = ctp.read_u16(rom, SPRITE_PTR_TABLES[ph] + 0x22 * 2)
        p = ctp.snes_to_pc(0x090000 | ptr)
        hit = None
        while rom[p] != 0xFF:
            if (rom[p] & 0x3F, rom[p + 1] & 0x3F, rom[p + 2]) == (3, 7, SMOKE_SPRITE) and not (rom[p] | rom[p + 1]) & 0xC0:
                hit = p
                break
            if (rom[p], rom[p + 1], rom[p + 2]) == SMOKE_NEW:
                hit = -1
                break
            p += 3
        if hit is None:
            sys.exit(f"$22 phase {ph}: smoke entry (7,3,$D1) not found")
        if hit < 0:
            continue
        rom[hit:hit + 3] = bytes(SMOKE_NEW)
        done.append(f"PC 0x{hit:06X}..0x{hit + 2:06X} $22 phase {ph} sprite (7,3,$D1) -> (12,7,$B1 Puffstool)")
    return done


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--sections", default="smithy04,glade22,check29")
    args = ap.parse_args()
    guard(args.out)
    sections = args.sections.split(",")
    z3ed = find_z3ed()
    started = time.time()

    base = args.base.read_bytes()
    ctx = cos.OverworldContext(base, ROOT)
    edits: list[tuple] = []
    if "smithy04" in sections:
        check_no_room_0121_exit(base)
        edits += SMITHY04
    if "glade22" in sections:
        exp = glade22_expected_before()
        g = ctx.screen_grid(0x22)
        drift = [f"(x{x},y{y}) expected {v:04X} got {g[y][x]:04X}" for (x, y), v in exp.items() if g[y][x] != v]
        if drift:
            sys.exit("$22 NW drift:\n  " + "\n  ".join(drift))
        edits += glade22(ctx)
    bad = []
    for m, x, y, before, _after in edits:
        got = ctx.screen_grid(m)[y][x]
        if got != before:
            bad.append(f"${m:02X} ({x},{y}) expected {before:04X} got {got:04X}")
    if bad:
        sys.exit("base drift:\n  " + "\n  ".join(bad))

    if args.out.resolve() != args.base.resolve():
        shutil.copyfile(args.base, args.out)
    report = []
    with tempfile.TemporaryDirectory() as td:
        if edits:
            changes = Path(td) / "changes.json"
            changes.write_text(json.dumps([
                {"map": f"0x{m:02X}", "x": x, "y": y, "tile": f"0x{after:04X}"} for m, x, y, _b, after in edits]))
            r = run_json([z3ed, "overworld-set-tiles", f"--rom={args.out}", "--changes", str(changes),
                          "--write", "--format", "json"])
            info = r.get("Overworld Tiles Write", r)
            print("set-tiles:", {k: info.get(k) for k in ("verified_grid", "bytes_outside_save_ranges", "readback_mismatches")})
            if not info.get("verified_grid") or int(info.get("readback_mismatches", -1)) != 0:
                sys.exit("set-tiles safety check failed")
    rom = bytearray(args.out.read_bytes())
    if "glade22" in sections:
        report += retarget_smoke(rom)
    if "smithy04" in sections:
        report += entrance_patch(rom)
    args.out.write_bytes(rom)
    for t in SPRITE_PTR_TABLES:
        if rom[t:t + 0x140] != base[t:t + 0x140]:
            sys.exit(f"sprite pointer table PC 0x{t:06X} changed")

    out = cos.OverworldContext(args.out.read_bytes(), ROOT)
    for m, x, y, _b, after in edits:
        if out.screen_grid(m)[y][x] != after:
            sys.exit(f"readback ${m:02X} ({x},{y}) != {after:04X}")
    if "smithy04" in sections:
        ents = [e for e in out.read_entrances() if e["entrance_id"] == 0x64]
        if [(e["map_id"], e["local_tile_x"], e["local_tile_y"]) for e in ents] != [(0x04, 15, 16)]:
            sys.exit(f"entrance $64 readback wrong: {ents}")
        right = out.tile16_words(0x04, out.screen_grid(0x04)[16][16])
        ref = out.tile16_words(0x04, out.screen_grid(0x04)[16][20])
        if (right[2] & 0x1FF, right[3] & 0x1FF) != (ref[2] & 0x1FF, ref[3] & 0x1FF):
            sys.exit("smithy door right cell chars differ from entrance $1F's door")
        report.append("entrance $64 -> $04 (15,16); door chars match entrance $1F")
    if "check29" in sections:
        report += check29(out)
    # z3ed writes *_backup_* copies next to the ROM; drop the ones this run made.
    for b in args.out.parent.glob(args.out.name + "_backup_*"):
        if b.stat().st_mtime >= started - 1:
            b.unlink()
    by_map: dict[int, int] = {}
    for m, *_ in edits:
        by_map[m] = by_map.get(m, 0) + 1
    print("cells changed:", {f"${m:02X}": n for m, n in sorted(by_map.items())})
    for line in report:
        print(" -", line)
    print(f"staged -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
