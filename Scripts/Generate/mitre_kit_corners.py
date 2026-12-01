#!/usr/bin/env python3
"""Mitre the outer corners $100-$103 of a 4-tile MC wall kit around its corner beam.

restore_corner_beams.py drew the donor's whole 32x32 corner on the ten diagonal
cells, so the donor's dark slate brick showed around the beam and the corner did
not meet the kit's own walls (scawful 2026-12-01, Kalyxo Castle: "fix the coloring
/ pixels around the beams ... the outer corner objects still need fixing too").

Here each corner is the kit's own walls mitred along the diagonal (the side wall
$061/$062 on the side-wall half, the top $001 or bottom $002 wall on the other)
with only the donor's knob and beam pixels on top. Wall words come from the kit's
words.json (2-tile A/B pattern, even corner offset = A on both axes, which is how
walls that start or end at a 4-tile corner line up). Every cell keeps its tile
type (corner_beams.json kinds). A cell equal to an existing kit char (any flip)
of the same type reuses it; the rest take chars from POOL.

  apply [--check]   write kit sheet text, the $100-$103 words of every member
                    profile, tile types and the Yaze editable pages (no ROM).
Then run gen_wall_profiles.py build. restore_corner_beams.py no longer owns these
groups; its `apply` must not run on them.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sheet_codec  # noqa: E402
import restore_corner_beams as rcb  # noqa: E402

REPO = HERE.parents[1]
KITS_DIR = REPO / "Dungeons/Data/kits"
OUTER = (0x100, 0x101, 0x102, 0x103)

# art kit -> member kits (all draw the art kit's sheets), donor variant, editable asset,
# char pool by tile type. The pool chars were traced free for every room of the group
# (corner_beams.json rooms_traced; dungeon-gfx handoff 2026-12-01).
GROUPS = {
    "d3_kalyxo_main": {
        "members": ("d3_kalyxo_main", "d3_kalyxo_castle", "d3_kalyxo_throne_059"),
        "variant": "darkcap",
        "asset": "d3_kalyxo_castle",
        "pool": {
            1: [0x06C, 0x079, 0x009, 0x01D, 0x02C, 0x02D, 0x03C, 0x03D, 0x08C,
                0x004, 0x005, 0x010, 0x027, 0x02B, 0x034, 0x0A2, 0x0A3, 0x0BC, 0x092, 0x09E],
            0: [0x090, 0x095, 0x096],
        },
    },
    "zora_dark_v10": {
        "members": ("zora_dark_v10",),
        "variant": "knob_smooth",
        "asset": "d4_zora_temple",
        # the ten chars restore_corner_beams.py gave the D4 corner (corner_beams.json groups)
        "pool": {
            # + chars traced free in all 16 D4 rooms, all states (d4_zora_walls_2026-12-02)
            1: [0x06F, 0x074, 0x075, 0x077, 0x07A, 0x07B, 0x07F, 0x038, 0x03C,
                0x026, 0x027, 0x02B, 0x02C, 0x02D, 0x030, 0x034, 0x035, 0x036, 0x037,
                0x0A7, 0x0A8, 0x0A9, 0x0AA, 0x0AB, 0x0AD, 0x0B4, 0x0B5, 0x0B6, 0x0B7],
            0: [0x03D, 0x0BA, 0x0BB],
        },
    },
}


def knob(x: int, y: int) -> bool:
    return (x - 7) ** 2 + (y - 7) ** 2 <= 100


def _lerp(a: float, b: float, t0: float, t1: float, t: float) -> float:
    return a if t <= t0 else b if t >= t1 else a + (b - a) * (t - t0) / (t1 - t0)


# Donor pixels kept beside the beam's rim on each side: its own dark slate as a shadow
# (scawful 2026-12-01 on the first mitre: "restore a little bit of shadow ... it's too flat now").
SHADOW = 2


def beam(x: int, y: int) -> bool:
    """The donor beam tapers from the knob to the room corner; its dark rim sits on x-y = -5/+4."""
    t = (x + y) / 2
    return t >= 8 and _lerp(-5, -4, 20, 26, t) - SHADOW <= x - y <= _lerp(4, 2, 20, 26, t) + SHADOW


def donor_pixel(x: int, y: int) -> bool:
    """NW orientation: knob or beam, only on the ten diagonal cells."""
    return abs(x // 8 - y // 8) < 2 and (knob(x, y) or beam(x, y))


# corner -> (horizontal wall class, vertical wall class, side-wall half, map to NW orientation)
CORNERS = {
    0x100: ("001", "061", lambda x, y: x < y, lambda x, y: (x, y)),
    0x101: ("002", "061", lambda x, y: x < 31 - y, lambda x, y: (x, 31 - y)),
    0x102: ("001", "062", lambda x, y: x > 31 - y, lambda x, y: (31 - x, y)),
    0x103: ("002", "062", lambda x, y: x > y, lambda x, y: (31 - x, 31 - y)),
}


def word_tile(grids, w: int) -> list[list[int]]:
    c = w & 0x3FF
    g = grids[c >> 6]
    tx, ty = (c & 15) * 8, ((c & 63) >> 4) * 8
    t = [list(g[ty + y][tx:tx + 8]) for y in range(8)]
    if w & 0x4000:
        t = rcb.hflip(t)
    if w & 0x8000:
        t = rcb.vflip(t)
    return t


def compose(grids, classes, cid: int, donor) -> list[list[int]]:
    hname, vname, side, nw = CORNERS[cid]
    hw = [int(w[1:], 16) for w in classes[hname]]  # 2 cols x 4 rows, column-major
    vw = [int(w[1:], 16) for w in classes[vname]]  # 4 cols x 2 rows, row-major
    out = [[0] * 32 for _ in range(32)]
    for y in range(32):
        for x in range(32):
            tx, ty = x // 8, y // 8
            if donor_pixel(*nw(x, y)):
                sx, sy = nw(x, y)
                out[y][x] = donor[sy][sx]
                continue
            w = vw[(ty % 2) * 4 + tx] if side(x, y) else hw[(tx % 2) * 4 + ty]
            out[y][x] = word_tile(grids, w)[y % 8][x % 8]
    return out


def build_outputs() -> dict[Path, bytes]:
    cfg = json.loads(rcb.CONFIG.read_text())
    manifest = json.loads(rcb.MANIFEST.read_text())
    import sync_yaze_editable_art as ysync  # noqa: E402
    outputs: dict[Path, bytes] = {}
    for art, g in GROUPS.items():
        kinds = cfg["groups"][art]["kinds"]
        owner = rcb.load_kit(art)
        grids = {int(s["slot"]): sheet_codec.text_to_grid((KITS_DIR / s["source"]).read_text())
                 for s in owner["sheets"]}
        pool = {k: list(v) for k, v in g["pool"].items()}
        pooled = {c for v in pool.values() for c in v}
        types = {int(k, 16): int(v, 16) for k, v in owner["tile_types"].items()}
        # existing kit chars by canonical form (pool chars excluded: they are rewritten)
        existing: dict[tuple, tuple[int, int]] = {}
        for c in range(len(grids) * 64):
            if c in pooled or (c >> 6) not in grids:
                continue
            can, flip = rcb.canonical(word_tile(grids, c))
            existing.setdefault((can, types.get(c)), (c, flip))
        prof0 = json.loads(rcb.words_path(owner).read_text())
        donor = rcb.donor_indices(g["variant"])
        assigned: dict[tuple, tuple[int, int]] = {}
        words: dict[str, list[str]] = {}
        pal = 0x1400  # kit wall row (Pal 5), as every $100-$103 word today
        for cid in OUTER:
            key = f"{cid:03X}"
            art_px = compose(grids, prof0["classes"], cid, donor)
            ws = []
            for i in range(16):
                cx, cy = divmod(i, 4)  # column-major
                t = [art_px[cy * 8 + y][cx * 8:cx * 8 + 8] for y in range(8)]
                kind = kinds[key][i]
                can, flip = rcb.canonical(t)
                hit = existing.get((can, kind)) or assigned.get((can, kind))
                if hit is None:
                    if not pool[kind]:
                        raise SystemExit(f"{art}: char pool for tile type {kind} is empty")
                    ch = pool[kind].pop(0)
                    hit = assigned[(can, kind)] = (ch, 0)
                    grid = grids[ch >> 6]
                    tx, ty = (ch & 15) * 8, ((ch & 63) >> 4) * 8
                    for y in range(8):
                        grid[ty + y][tx:tx + 8] = list(can[y])
                ch, cflip = hit
                ws.append(f"${pal | (cflip ^ flip) | ch:04X}")
            words[key] = ws
        new_chars = sorted(ch for ch, _ in assigned.values())
        new_types = {f"{ch:03X}": f"0x{kind:02X}" for (_c, kind), (ch, _f) in assigned.items()}
        for s in owner["sheets"]:
            grid = grids[int(s["slot"])]
            s["decoded_sha256"] = hashlib.sha256(bytes(sheet_codec.grid_to_sheet(grid))).hexdigest()
            outputs[KITS_DIR / s["source"]] = sheet_codec.grid_to_text(grid).encode()
        done_words = set()
        for name in g["members"]:
            k = owner if name == art else rcb.load_kit(name)
            wp = rcb.words_path(k)
            if wp not in done_words:
                prof = json.loads(wp.read_text())
                prof["classes"].update(words)
                outputs[wp] = (json.dumps(prof, indent=1) + "\n").encode()
                done_words.add(wp)
            if k.get("tile_types") is not None:
                k["tile_types"].update(new_types)
            if name == art:
                k["in_place"] = sorted(set(k.get("in_place", [])) | {f"{c:03X}" for c in new_chars})
            outputs[KITS_DIR / f"{name}.kit.json"] = (json.dumps(k, indent=1) + "\n").encode()
        entry = next(e for e in manifest["assets"] if e["id"] == g["asset"])
        bin_path = REPO / entry["compiled_4bpp"]
        raw = bytearray(bin_path.read_bytes())
        for page in entry["tile_layout"]["pages"]:
            slot = int(re.match(r"Slot (\d)", page["label"]).group(1))
            if slot in grids:
                off = int(page["offset"])
                raw[off:off + 2048] = ysync.kit.encode_yaze_4bpp_sheet(grids[slot])
        outputs[bin_path] = bytes(raw)
    return outputs


def cmd_apply(a) -> int:
    outs = build_outputs()
    if a.check:
        stale = [p for p, b in outs.items() if not p.exists() or p.read_bytes() != b]
        for p in stale:
            print(f"{p.relative_to(REPO)} is stale; run mitre_kit_corners.py apply")
        return 1 if stale else 0
    for p, b in outs.items():
        if not p.exists() or p.read_bytes() != b:
            p.write_bytes(b)
            print(f"wrote {p.relative_to(REPO)}")
    import sync_yaze_editable_art as ysync  # noqa: E402
    manifest = json.loads(rcb.MANIFEST.read_text())
    for g in GROUPS.values():
        ysync.export_asset(next(e for e in manifest["assets"] if e["id"] == g["asset"]), root=REPO)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    ap_ = sub.add_parser("apply")
    ap_.add_argument("--check", action="store_true")
    return cmd_apply(ap.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
