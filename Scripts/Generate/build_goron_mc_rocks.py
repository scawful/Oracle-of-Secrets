#!/usr/bin/env python3
"""Literal Minish Cap Mt. Crenel rocks for Red Rock / Goron Coast ($36-$3F) sheet $FC.

Art only: no ROM access. Steps (each re-runnable, deterministic):

  donor   Cut the literal MC donor cells from the Mt. Crenel map rip and map their colours
          onto Goron's slot-1 palette row 3 (the sand + tuft row used by 11E/46E). MC sand
          becomes index 6, the flat sand of char $04F, so the rocks sit on 11E sand.
          Writes <out>/source.png (indexed, 0-7) and <out>/spec.json for place_tiles.py.
  apply   Read place_tiles.py output (<placed>/sheet.png + placement.json), write the new
          gFC_slot1.txt, refresh its decoded_sha256 in source_sprite_sheets.json, and write
          <out>/tile16_defs.json for `z3ed overworld-tile16-define` (all-sand quadrants
          reuse char $04F instead of a new char).

Donor cell (16x16, Mt. Crenel rip tile coords): boulder (15,1). The spiky outcrop (47..48,18)
needs 8 more solid chars; $FC has none left that are safe, so it is not built here.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Scripts/Generate"))
import sheet_codec  # noqa: E402

DEFAULT_RIP = Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/"
                   "redrock-goron-landscape-20261201/refs/mt_crenal_clean.png")
GFC_TXT = ROOT / "Data/graphics/redrock_crenel/gFC_slot1.txt"
SPEC_JSON = ROOT / "Data/graphics/source_sprite_sheets.json"
SLOT = 1          # $FC loads into slot 1 (main/left palette half)
PALETTE = 3       # Goron row 3: sand (6) + tuft browns + outline (7)
SAND = 6
SAND_CHAR = 0x04F  # char drawn by 11E (all index 6)

# Donor objects: name -> list of MC tile cells (tx, ty), left to right.
OBJECTS = {
    "boulder": [(15, 1)],
}
# $FC indices that may take new art: blank-or-unused on $36-$3F, solid tile type, and not one of
# the six D6 door-overlay copies of $3B ($42-$44, $52-$54). Chars $05A $05F $076 $07E.
FREE_INDICES = [0x1A, 0x1F, 0x36, 0x3E]

# MC colour -> Goron row-3 index. Unlisted colours fall back to nearest listed colour.
COLOR_MAP = {
    (0, 0, 0): 7, (31, 16, 16): 7,                  # outline
    (96, 56, 80): 2, (111, 48, 47): 2,              # deepest shadow
    # Mid shading and the corner anti-alias pixels share one brown so the silhouette stays a clean
    # dark ring: index 1 (red) read as notches in the outline at Goron's palette.
    (176, 104, 63): 3, (159, 104, 48): 3, (192, 144, 79): 3,
    (159, 72, 47): 3, (192, 104, 48): 3, (191, 112, 63): 3,
    (240, 192, 80): 4, (208, 128, 63): 4,
    (240, 240, 96): 5, (208, 152, 64): 5,           # highlights
}
MC_SAND = {(239, 200, 64), (240, 208, 64), (224, 192, 95), (191, 160, 79),
           (224, 176, 63), (240, 200, 64), (208, 176, 80), (232, 192, 64)}


def is_sand(p):
    return p in MC_SAND or (p[0] >= 200 and p[1] >= 160 and p[2] <= 100 and p not in COLOR_MAP)


def map_pixel(p):
    if is_sand(p):
        return SAND
    if p in COLOR_MAP:
        return COLOR_MAP[p]
    key = min(COLOR_MAP, key=lambda k: sum((a - b) ** 2 for a, b in zip(k, p)))
    return COLOR_MAP[key]


def cmd_donor(args):
    rip = Image.open(args.rip).convert("RGB")
    cells = [(name, i, c) for name, cs in OBJECTS.items() for i, c in enumerate(cs)]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    src = Image.new("P", (16 * len(cells), 16))
    pal = []
    for i in range(8):
        pal += [i * 32, i * 32, i * 32]
    src.putpalette(pal + [0] * (768 - len(pal)))
    tiles = []
    for col, (name, _, (tx, ty)) in enumerate(cells):
        for y in range(16):
            for x in range(16):
                src.putpixel((col * 16 + x, y), map_pixel(rip.getpixel((tx * 16 + x, ty * 16 + y))))
        for q, (qx, qy) in enumerate(((0, 0), (1, 0), (0, 1), (1, 1))):
            quad = [src.getpixel((col * 16 + qx * 8 + x, qy * 8 + y)) for y in range(8) for x in range(8)]
            if all(v == SAND for v in quad):
                continue  # reuses char $04F
            tiles.append({"id": f"{name}_{'TL TR BL BR'.split()[q]}", "cell": [col * 2 + qx, qy], "class": "solid"})
    src.save(out / "source.png")
    spec = {"schema": 1, "world": "overworld", "slots": [SLOT], "blocksets": [], "source": "source.png",
            "base_sheet": str(Path(args.base_sheet).resolve()), "free": FREE_INDICES, "dedupe_flips": True, "tiles": tiles}
    (out / "spec.json").write_text(json.dumps(spec, indent=1) + "\n")
    print(f"[ok] {len(cells)} donor cells, {len(tiles)} non-sand chars -> {out}/source.png, spec.json")


def cmd_apply(args):
    placed = Path(args.placed)
    out = Path(args.out)
    grid = sheet_codec.png_to_grid(placed / "sheet.png")
    old = sheet_codec.text_to_grid(GFC_TXT.read_text())
    changed = sorted({(y // 8) * 16 + x // 8 for y in range(32) for x in range(128) if grid[y][x] != old[y][x]})
    GFC_TXT.write_text(sheet_codec.grid_to_text(grid))
    digest = hashlib.sha256(sheet_codec.grid_to_sheet(grid)).hexdigest()
    spec = json.loads(SPEC_JSON.read_text())
    hits = [e for e in spec["sheets"] if e.get("source") == "redrock_crenel/gFC_slot1.txt"]
    assert len(hits) == 1, "expected exactly one gFC_slot1.txt entry"
    hits[0]["decoded_sha256"] = digest
    SPEC_JSON.write_text(json.dumps(spec, indent=2) + "\n")
    placement = json.loads((placed / "placement.json").read_text())
    where = {t["id"]: (t["index"], t["h_flip"], t["v_flip"]) for t in placement["tiles"]}
    defs = []
    for name, cells in OBJECTS.items():
        for i in range(len(cells)):
            quads = []
            for q in "TL TR BL BR".split():
                key = f"{name}_{q}"
                if key in where:
                    idx, h, v = where[key]
                    quads.append({"char": f"0x{SLOT * 0x40 + idx:03X}", "pal": PALETTE, "h": h, "v": v})
                else:
                    quads.append({"char": f"0x{SAND_CHAR:03X}", "pal": PALETTE})
            defs.append({"name": f"MC {name}", "quads": quads})
    (out / "tile16_defs.json").write_text(json.dumps(defs, indent=1) + "\n")
    print(f"[ok] gFC_slot1.txt chars changed: {[hex(SLOT * 0x40 + c) for c in changed]}; decoded_sha256={digest[:16]}")
    print(f"[ok] {len(defs)} tile16 defs (ids to assign) -> {out}/tile16_defs.json")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("donor")
    d.add_argument("--rip", default=str(DEFAULT_RIP))
    d.add_argument("--base-sheet", required=True, help="current $FC as 128x32 indexed PNG (0-7)")
    d.add_argument("--out", required=True)
    a = sub.add_parser("apply")
    a.add_argument("--placed", required=True, help="place_tiles.py output directory")
    a.add_argument("--out", required=True)
    args = ap.parse_args()
    {"donor": cmd_donor, "apply": cmd_apply}[args.cmd](args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
