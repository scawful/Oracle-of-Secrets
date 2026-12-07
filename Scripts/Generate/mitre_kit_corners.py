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

A group may opt in to two more passes (scawful's style-audit flags, 2026-12-06):
  convex  the block corners $104-$107: the same mitre and knob/beam on the outer
          corner of a block that juts into the room. A block face looks away from
          the block, so its top face is the room's south wall $002, its left face
          the east wall $062, and so on; the knob sits on the block's inner
          (wall-top) corner and the beam's thin end on the floor corner, as MC
          draws its pit frames (scawful 2026-12-06: "beams reversed").
  lower   the lower-floor walls $003/$004/$063/$064 and corners $108-$10F draw the
          upper walls' and corners' tiles ($001/$002/$061/$062, $100-$107). A cell
          whose tile type differs (the jump-down ledge $28/$2A row) gets its own
          char with the upper art and the lower cell's type. "lower_pal" (0-7)
          draws them on another palette row (unset: the upper walls' row); give
          that row the upper ramp darkened, same hue (scawful 2026-12-06).

  apply [--check] [--group G]   write kit sheet text, the corner (and lower wall)
                    words of every member profile, tile types and the Yaze editable
                    pages (no ROM). --group limits it to one art kit.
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
            # any type, after the above: chars only the old $104-$10F / $003/$004/$063/$064
            # words used, plus the rest traced free in all 20 rooms (style audit 2026-12-06)
            "any": [0x045, 0x04C, 0x052, 0x055, 0x05C, 0x062, 0x063, 0x064, 0x07A, 0x07F,
                    0x084, 0x085, 0x08A, 0x093, 0x094, 0x097, 0x098, 0x099, 0x09B, 0x0A7,
                    0x0A8, 0x0B4],
        },
        "convex": True,
        "lower": True,
        # Pal 4 high: the pit floor's row, its ramp the upper pink darkened (kit splice 38).
        # scawful 2026-12-06: "usually the BG2 is a darker variant of the BG1 walls".
        "lower_pal": 4,
    },
    "d3_kalyxo_sewer": {
        "members": ("d3_kalyxo_sewer", "d3_kalyxo_sewer_072"),
        "variant": "darkcap",
        "asset": "d3_kalyxo_sewer",
        # 20 chars traced free across $071/$072/$081/$082 (corner_beams.json) + 7 chars used
        # only by the replaced convex corners $104-$107 (verified free in all 4 Sewer rooms).
        "pool": {
            1: [0x0C4, 0x0CC, 0x0CD, 0x0CE, 0x0CF, 0x0D0, 0x0D2, 0x0D3, 0x0D4, 0x0D6,
                0x0D7, 0x0D9, 0x0DC, 0x0DD, 0x0DE, 0x0DF, 0x0E0, 0x0E7],
            0: [0x0D5, 0x0E8, 0x0C1, 0x0C2],
            "any": [0x0C0, 0x0C3, 0x0C5, 0x0D1, 0x0F8],
        },
        "convex": True,
        "sync_member_in_place": True,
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


# Block (convex) corners: the block's top face is a south wall, its left face an east wall.
# MC draws the knob at the wall-top end of the corner and the beam's thin end at the floor
# (castle_hallway_01.bmp: room corners have the knob outside, the pit frame's corners have it
# on the inner, wall-top end). So a block corner takes the donor turned to its inner corner.
CONVEX = (0x104, 0x105, 0x106, 0x107)
CONVEX_KINDS = {
    "104": [1, 1, 1, 0, 1, 1, 1, 0, 1, 1, 1, 0, 0, 0, 0, 0],
    "105": [0, 1, 1, 1, 0, 1, 1, 1, 0, 1, 1, 1, 0, 0, 0, 0],
    "106": [0, 0, 0, 0, 1, 1, 1, 0, 1, 1, 1, 0, 1, 1, 1, 0],
    "107": [0, 0, 0, 0, 0, 1, 1, 1, 0, 1, 1, 1, 0, 1, 1, 1],
}
CORNERS.update({
    0x107: ("002", "062", lambda x, y: x < y, lambda x, y: (31 - x, 31 - y)),      # block NW
    0x106: ("001", "062", lambda x, y: x < 31 - y, lambda x, y: (31 - x, y)),      # block SW
    0x105: ("002", "061", lambda x, y: x > 31 - y, lambda x, y: (x, 31 - y)),      # block NE
    0x104: ("001", "061", lambda x, y: x > y, lambda x, y: (x, y)),                # block SE
})
# lower-floor wall class -> the upper class whose tiles it draws
LOWER_FROM = {"003": "001", "004": "002", "063": "061", "064": "062",
              **{f"{0x108 + i:03X}": f"{0x100 + i:03X}" for i in range(8)}}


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


def build_outputs(only: str | None = None) -> dict[Path, bytes]:
    cfg = json.loads(rcb.CONFIG.read_text())
    manifest = json.loads(rcb.MANIFEST.read_text())
    import sync_yaze_editable_art as ysync  # noqa: E402
    outputs: dict[Path, bytes] = {}
    for art, g in GROUPS.items():
        if only and art != only:
            continue
        kinds = {**CONVEX_KINDS, **cfg["groups"][art]["kinds"]}
        owner = rcb.load_kit(art)
        grids = {int(s["slot"]): sheet_codec.text_to_grid((KITS_DIR / s["source"]).read_text())
                 for s in owner["sheets"]}
        pool = {k: list(v) for k, v in g["pool"].items()}
        pooled = {c for v in pool.values() for c in v}
        types = {int(k, 16): int(v, 16) for k, v in owner["tile_types"].items()}
        # existing kit chars by canonical form (pool chars excluded: they are rewritten)
        existing: dict[tuple, tuple[int, int]] = {}
        for slot in sorted(grids):
            if slot >= 4:
                continue
            for c in range(slot * 64, slot * 64 + 64):
                if c in pooled:
                    continue
                can, flip = rcb.canonical(word_tile(grids, c))
                existing.setdefault((can, types.get(c)), (c, flip))
        prof0 = json.loads(rcb.words_path(owner).read_text())
        donor = rcb.donor_indices(g["variant"])
        assigned: dict[tuple, tuple[int, int]] = {}
        words: dict[str, list[str]] = {}
        pal = 0x1400  # kit wall row (Pal 5), as every $100-$103 word today

        def place(t, kind: int) -> tuple[int, int]:
            """(char, flip) drawing tile t with tile type kind: an existing char, else a pool char."""
            can, flip = rcb.canonical(t)
            hit = existing.get((can, kind)) or assigned.get((can, kind))
            if hit is None:
                src = pool.get(kind) or pool.get("any")
                if not src:
                    raise SystemExit(f"{art}: char pool for tile type {kind} is empty")
                ch = src.pop(0)
                hit = assigned[(can, kind)] = (ch, 0)
                grid = grids[ch >> 6]
                tx, ty = (ch & 15) * 8, ((ch & 63) >> 4) * 8
                for y in range(8):
                    grid[ty + y][tx:tx + 8] = list(can[y])
            ch, cflip = hit
            return ch, cflip ^ flip

        for cid in OUTER + (CONVEX if g.get("convex") else ()):
            key = f"{cid:03X}"
            art_px = compose(grids, prof0["classes"], cid, donor)
            ws = []
            for i in range(16):
                cx, cy = divmod(i, 4)  # column-major
                t = [art_px[cy * 8 + y][cx * 8:cx * 8 + 8] for y in range(8)]
                ch, f = place(t, kinds[key][i])
                ws.append(f"${pal | f | ch:04X}")
            words[key] = ws
        if g.get("lower"):
            upper = {**prof0["classes"], **words}
            for low, up in LOWER_FROM.items():
                ws = []
                for i, w in enumerate(upper[up]):
                    wv = int(w[1:], 16)
                    ch, f = place(word_tile(grids, wv), kinds[low][i])
                    bits = wv & 0x3C00 if g.get("lower_pal") is None else (wv & 0x2000) | g["lower_pal"] << 10
                    ws.append(f"${bits | f | ch:04X}")
                words[low] = ws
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
            elif g.get("sync_member_in_place"):
                owner_slot_chars = {c for c in owner.get("in_place", []) if (int(c, 16) >> 6) in grids}
                k["in_place"] = sorted(set(k.get("in_place", [])) | owner_slot_chars | {f"{c:03X}" for c in new_chars})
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
    outs = build_outputs(a.group)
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
    for art, g in GROUPS.items():
        if a.group and art != a.group:
            continue
        ysync.export_asset(next(e for e in manifest["assets"] if e["id"] == g["asset"]), root=REPO)
    return 0


def cmd_check(a) -> int:
    outs = build_outputs(a.group)
    stale = [p for p, b in outs.items() if not p.exists() or p.read_bytes() != b]
    for p in stale:
        print(f"{p.relative_to(REPO)} is stale; run mitre_kit_corners.py apply")
    if stale:
        return 1
    bad = 0
    for art, g in GROUPS.items():
        if a.group and art != a.group:
            continue
        owner = rcb.load_kit(art)
        grids = {int(s["slot"]): sheet_codec.text_to_grid((KITS_DIR / s["source"]).read_text())
                 for s in owner["sheets"]}
        cids = OUTER + (CONVEX if g.get("convex") else ())
        for name in g["members"]:
            k = owner if name == art else rcb.load_kit(name)
            classes = json.loads(rcb.words_path(k).read_text())["classes"]
            for cid in cids:
                key = f"{cid:03X}"
                ws = [int(w[1:], 16) for w in classes[key]]
                if any((w & 0x1C00) != 0x1400 for w in ws):
                    print(f"{name} ${key}: non-Pal-5 word found")
                    bad += 1
                hname, vname, side, nw = CORNERS[cid]
                hw = [int(w[1:], 16) for w in classes[hname]]
                vw = [int(w[1:], 16) for w in classes[vname]]
                cpx = [[0] * 32 for _ in range(32)]
                for i, w in enumerate(ws):
                    cx, cy = divmod(i, 4)
                    t = word_tile(grids, w)
                    for y in range(8):
                        cpx[cy * 8 + y][cx * 8:cx * 8 + 8] = t[y]
                mism = 0
                for y in range(32):
                    for x in range(32):
                        if donor_pixel(*nw(x, y)):
                            continue
                        tx, ty = x // 8, y // 8
                        w = vw[(ty % 2) * 4 + tx] if side(x, y) else hw[(tx % 2) * 4 + ty]
                        if cpx[y][x] != word_tile(grids, w)[y % 8][x % 8]:
                            mism += 1
                if mism:
                    print(f"{name} ${key}: {mism} wall-seam pixel mismatches")
                    bad += 1
        if bad == 0:
            print(f"{art}: OK ({len(g['members'])} members, {len(cids)} corners, 0/32 seam mismatch, all Pal 5)")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    ap_ = sub.add_parser("apply")
    ap_.add_argument("--check", action="store_true")
    ap_.add_argument("--group", choices=sorted(GROUPS), help="only this art kit")
    ch_ = sub.add_parser("check")
    ch_.add_argument("--group", choices=sorted(GROUPS), help="only this art kit")
    a = ap.parse_args()
    return cmd_check(a) if a.cmd == "check" else cmd_apply(a)


if __name__ == "__main__":
    raise SystemExit(main())
