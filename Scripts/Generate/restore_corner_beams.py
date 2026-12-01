#!/usr/bin/env python3
"""Put MC corner beams back on the outer corners of the 4-tile MC wall kits.

The Wave 1/2b ports (83d1f731a, fbdcdee81) rebuilt every corner $100-$107 as a
synthesized mitre, so rooms that had a corner cap and brace before (D3 Kalyxo,
S1 Shrine of Wisdom, D4 Zora Temple) lost them (scawful 2026-11-30: "corner
beams still not restored"). Each kit gets one MC corner beam (VARIANTS, a 32x32
NW outer corner cut from an MC sheet; scawful 2026-11-30: "they're not all
supposed to be identical"), mapped by luminance rank onto wall indices 1..7.
Only the ten cells on the corner diagonal (|x-y|<2: the cap and the beam band)
change; the six outer cells keep the kit wall. A "_smooth" variant flattens the
donor's brick faces beside the beam (row/column mode) for non-brick walls.
Upper outer corners $100-$103 only: the lower corners $108-$10B sit one step
inside them and a second cap would double the brace; the inner turns were plain
before the ports too.

Each group writes ten private chars per variant into the high-half kit sheets
(slots 0-3) that every profile of the group loads. A kit may draw its beam with
another existing palette row (PALETTES: barracks wood beam on the barrels' pal 2).

Steps:
  alloc --rom R   trace every room of the group (z3ed dungeon-object-validate
                  --all-states), take every char that a traced tile, a profile
                  word (other than the replaced corner cells), a door-frame
                  pattern, a vanilla door table, a floor or a reserved range uses, and record the
                  first free chars in Dungeons/Data/wall_profiles/corner_beams.json.
  apply [--check] write the brace into the kit sheet text, the $100-$103 words,
                  the kit tile types and the Yaze editable pages (no ROM).
Then run gen_wall_profiles.py build.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sheet_codec  # noqa: E402
import gen_wall_profiles as gwp  # noqa: E402

REPO = HERE.parents[1]
KITS_DIR = REPO / "Dungeons/Data/kits"
WP_DIR = REPO / "Dungeons/Data/wall_profiles"
CONFIG = WP_DIR / "corner_beams.json"
MANIFEST = REPO / "Data/graphics/yaze_editable_manifest.json"
DONOR_DIR = Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/SePH Folder/"
                 "Christmas_Present_2/_MC Style")
DONORS = {  # sheet -> sha256
    "minish_castle_01.png": "ffb7b1f58ebfa1ae5af9e2af59335169f73fefe7183737855e16d4618fc95d39",
    "minish_dungeon_02.png": "7f73ad56602ce1373dad1eb5ee3c8ef2a695c2fd782870063f384acbc3152f38",
    "MinishDarkHyruleCastle.png": "2787ab7a03941f1812bdde78e87eb9e7e89105cf3c6382574d0fa384c89f213e",
}
VARIANTS = {  # name -> (sheet, x, y) of the NW outer corner (32x32)
    "knob": ("minish_castle_01.png", 256, 0),   # Hyrule Castle pearl knob + beam
    "wood": ("minish_dungeon_02.png", 192, 80),  # Cave of Flames wood bolt + beam
    "darkcap": ("MinishDarkHyruleCastle.png", 192, 96),  # Dark Hyrule Castle cap + brace (ff51e3b87)
}
# donor colour rank (dark -> light) -> wall index 1..7; without it the variant maps by linear
# luminance. The knob's pearl uses four close light shades: linear luminance folds them into one
# flat blob (scawful 2026-11-30: "outer corner on zora is still broken"), so rank keeps its rim.
RANKS = {"knob": (1, 2, 2, 3, 3, 3, 4, 4, 5, 5, 6, 6, 7), "darkcap": (1, 2, 3, 4, 5, 6, 7)}
# variant -> darkest index allowed in the inner-end cell (3,3): the knob donor's beam runs into the
# cross's black hub there, which drew a black notch where the beam meets the room corner
LIFT = {"knob": 3}
# kit -> beam variant (scawful 2026-11-30: keep the dark cap on D3 castle/main/throne/sewer, minish
# castle knob in the prison, smoothed knob for Zora/Wisdom, Cave of Flames wood for the barracks and
# D6 Goron timber). Further beam art is hand-edited in yaze: re-running `apply` overwrites these chars.
KIT_VARIANT = {
    "d3_kalyxo_main": "darkcap", "d3_kalyxo_castle": "darkcap", "d3_kalyxo_throne_059": "darkcap",
    "d3_kalyxo_prison": "knob", "d3_kalyxo_prison_4f": "knob", "d3_kalyxo_sewer": "darkcap",
    "d3_kalyxo_sewer_072": "wood", "s1_shrine_wisdom": "knob_smooth", "zora_dark_v10": "knob_smooth",
    "d6_goron_timber": "wood",
}
# kit -> existing palette row for its beam tiles (barracks: the barrels' warm brown on pal 2;
# pal 3 is the barracks floor, so a wood splice there recoloured it)
PALETTES = {"d3_kalyxo_sewer_072": 2}
OUTER = (0x100, 0x101, 0x102, 0x103)
# art kit (owns the sheet) -> kits whose rooms draw it, sheet slots to use, editable asset
GROUPS = {
    # d3_kalyxo_main (main, castle, throne $059) is owned by mitre_kit_corners.py since 2026-12-01:
    # its corners are mitred kit walls + donor knob/beam; `apply` here would undo that.
    "d3_kalyxo_prison": (("d3_kalyxo_prison", "d3_kalyxo_prison_4f"), (3, 0), "d3_kalyxo_prison"),
    "d3_kalyxo_sewer": (("d3_kalyxo_sewer", "d3_kalyxo_sewer_072"), (3,), "d3_kalyxo_sewer"),
    "s1_shrine_wisdom": (("s1_shrine_wisdom",), (1, 3, 0), "s1_shrine_wisdom"),
    # zora_dark_v10 (D4) is owned by mitre_kit_corners.py since 2026-12-02 (same as d3_kalyxo_main).
    "d6_goron_timber": (("d6_goron_timber",), (1, 3, 0, 2), "d6_goron_timber"),
}
# Chars no kit may take (animated $5D chars, universal floor/chest chars).
RESERVED = set(range(0x1BA, 0x1C0)) | {0x0C6, 0x0EC, 0x0ED, 0x0EE, 0x0EF, 0x0FC, 0x0FD, 0x0FE, 0x0FF}


def hflip(t):
    return [list(reversed(r)) for r in t]


def vflip(t):
    return [list(r) for r in reversed(t)]


def canonical(t):
    forms = ((tuple(map(tuple, t)), 0x0000), (tuple(map(tuple, hflip(t))), 0x4000),
             (tuple(map(tuple, vflip(t))), 0x8000), (tuple(map(tuple, vflip(hflip(t)))), 0xC000))
    return min(forms, key=lambda f: f[0])


def replaced(cid: int, i: int) -> bool:
    x, y = divmod(i, 4)  # words are column-major: i = col*4 + row
    return abs(x - (3 - y if cid % 4 in (1, 2) else y)) < 2


def _lum(c):
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


def donor_patch(variant: str):
    sheet, x, y = VARIANTS[variant.removesuffix("_smooth")]
    path = DONOR_DIR / sheet
    if hashlib.sha256(path.read_bytes()).hexdigest() != DONORS[sheet]:
        raise SystemExit(f"donor hash changed: {path}")
    with Image.open(path) as im:
        return im.convert("RGB").crop((x, y, x + 32, y + 32))


def donor_indices(variant: str) -> list[list[int]]:
    """Luminance rank of every donor colour -> wall index 1..7."""
    base = variant.removesuffix("_smooth")
    patch = donor_patch(variant)
    cols = sorted({patch.getpixel((x, y)) for x in range(32) for y in range(32)}, key=_lum)
    if base in RANKS:
        if len(RANKS[base]) != len(cols):
            raise SystemExit(f"{base}: donor has {len(cols)} colours, RANKS lists {len(RANKS[base])}")
        idx = dict(zip(cols, RANKS[base]))
    else:
        lo, hi = _lum(cols[0]), _lum(cols[-1])
        idx = {c: 1 + min(6, int((_lum(c) - lo) / (hi - lo) * 7)) for c in cols}
    px = [[idx[patch.getpixel((x, y))] for x in range(32)] for y in range(32)]
    for y in range(24, 32):
        for x in range(24, 32):
            px[y][x] = max(px[y][x], LIFT.get(base, 1))
    return smooth(px) if variant.endswith("_smooth") else px


def smooth(p, band=6, knob=(6, 6, 11)):
    """Flatten the brick faces beside the beam: N face (x-y>=band) takes its row's mode, W face
    (y-x>=band) its column's mode. The knob (radius 11 around (6,6)), beam and ceiling stay."""
    from collections import Counter
    cx, cy, rr = knob
    q = [r[:] for r in p]

    def face(x, y, d):
        return d >= band and (x - cx) ** 2 + (y - cy) ** 2 > rr * rr
    for y in range(32):
        row = [p[y][x] for x in range(32) if face(x, y, x - y)]
        if row:
            m = Counter(row).most_common(1)[0][0]
            for x in range(32):
                if face(x, y, x - y):
                    q[y][x] = m
    for x in range(32):
        col = [p[y][x] for y in range(32) if face(x, y, y - x)]
        if col:
            m = Counter(col).most_common(1)[0][0]
            for y in range(32):
                if face(x, y, y - x):
                    q[y][x] = m
    return q


def donor_shapes(variant: str) -> dict[int, list[list[list[int]]]]:
    px = donor_indices(variant)
    out = {}
    for cid, (fh, fv) in zip(OUTER, ((0, 0), (0, 1), (1, 0), (1, 1))):  # NW, SW, NE, SE
        g = [r[::-1] for r in px] if fh else [r[:] for r in px]
        g = g[::-1] if fv else g
        out[cid] = [[[g[r * 8 + py][c * 8 + qx] for qx in range(8)] for py in range(8)]
                    for c in range(4) for r in range(4)]
    return out


def load_kit(name):
    return json.loads((KITS_DIR / f"{name}.kit.json").read_text())


def words_path(kit: dict) -> Path:
    cfg = json.loads(gwp.CONFIG.read_text())
    prof = next(p for p in cfg["profiles"] if p["name"] == kit["profile"])
    return WP_DIR / prof["words"]


def keys_in_order(variants, kinds) -> list[tuple]:
    """(variant, kind, canonical) of every replaced cell, first-seen order (deterministic)."""
    seen = []
    for v in variants:
        shapes = donor_shapes(v)
        for cid in OUTER:
            for i, t in enumerate(shapes[cid]):
                if replaced(cid, i):
                    k = (v, kinds[f"{cid:03X}"][i], canonical(t)[0])
                    if k not in seen:
                        seen.append(k)
    return seen


def group_variants(members) -> list[str]:
    return list(dict.fromkeys(KIT_VARIANT[m] for m in members))


def kits_loading(art: str, slot: int) -> list[dict]:
    out = []
    for f in sorted(KITS_DIR.glob("*.kit.json")):
        k = json.loads(f.read_text())
        own = k["kit"] == art and any(int(s["slot"]) == slot for s in k.get("sheets") or [])
        sync = any((s.get("symbol") or "").endswith(f"_{art}_slot{slot}") for s in k.get("sync_streams") or [])
        if own or sync:
            out.append(k)
    return out


DOOR_GFX = {"North": 0x00CD9E, "South": 0x00CE06, "West": 0x00CE66, "East": 0x00CEC6}  # by door type
DOOR_ANIM_GFX = {"North": 0x00CF24, "South": 0x00CF2C, "West": 0x00CF34, "East": 0x00CF3C}  # 4 each


def room_door_chars(data: bytes, room: int, rom: Path, z3ed: Path, trace_dir: Path,
                    native: set[str]) -> set[int]:
    """Chars the vanilla door drawers use for this room's doors (doors are not object traces;
    D3 throne's south fancy exit drew $088). Each door: its 12-word DoorGFXDataOffset entry,
    the direction's 4 animation entries, and the fixed fancy-exit block for types $0A/$0C.
    Patterns the kit's DFR1 table replaces (door_frames native_patterns) draw kit stamps instead."""
    dp = trace_dir / f"doors_{room:03X}.json"
    if not dp.exists():
        r = subprocess.run([str(z3ed), "dungeon-describe-room", f"--rom={rom}", f"--room=0x{room:03X}",
                            "--format=json"], capture_output=True, text=True, timeout=120, check=False)
        dp.write_text(r.stdout)
    doc = json.loads(dp.read_text())
    doors = next((v for v in _walk(doc) if isinstance(v, list) and v and isinstance(v[0], dict)
                  and v[0].get("entity_kind") == "door"), [])
    word = lambda pc: gwp.rom_word(data, pc)  # noqa: E731
    out = set()
    for d in doors:
        if d.get("is_expanded_door"):
            continue
        t, dirn = int(d["type_id"], 16), d["direction"]
        ptrs = [gwp.snes_pc(DOOR_GFX[dirn]) + t] + [gwp.snes_pc(DOOR_ANIM_GFX[dirn]) + 2 * k for k in range(4)]
        for p in ptrs:
            if f"{word(p):04X}" in native:
                continue
            for k in range(12):
                out.add(word(gwp.OBJ_TABLE_PC + word(p) + 2 * k) & 0x3FF)
        if t in (0x0A, 0x0C):
            first, count = gwp.FANCY_EXIT_BLOCK
            out |= {word(gwp.snes_pc(first) + 2 * k) & 0x3FF for k in range(count)}
    return out


def _walk(o):
    yield o
    if isinstance(o, dict):
        for v in o.values():
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def used_chars(kit: dict, rom: Path, z3ed: Path, trace_dir: Path, rooms_seen: set[int], skip_corner_words: bool) -> set[int]:
    used = set(RESERVED)
    words = json.loads(words_path(kit).read_text())["classes"]
    for cls, ws in words.items():
        for i, w in enumerate(ws):
            if skip_corner_words and int(cls, 16) in OUTER and replaced(int(cls, 16), i):
                continue
            used.add(int(w[1:], 16) & 0x3FF)
    df = kit.get("door_frames") or {}
    native: set[str] = set()
    if df.get("json"):
        native = {k.upper() for k in json.loads((REPO / df["json"]).read_text()).get("native_patterns", {})}
        for f in (REPO / df["json"]).parent.iterdir():
            if f.suffix in (".json", ".asm"):
                used |= {int(m, 16) & 0x3FF for m in re.findall(r"\$([0-9A-Fa-f]{4})\b", f.read_text())}
    cfg = json.loads(gwp.CONFIG.read_text())
    prof = next(p for p in cfg["profiles"] if p["name"] == kit["profile"])
    if prof.get("column_caps") == "blank":
        used.add(gwp.CEILING_WORD & 0x3FF)
    for ws, _ in gwp.WALL_COLUMNS_VANILLA.values():
        used |= {w & 0x3FF for w in ws}
    rooms = sorted({int(r, 16) for g in cfg["groups"] if g["profile"] == kit["profile"] for r in g["rooms"]})
    data = rom.read_bytes()
    used |= gwp.floor_chars(data, rooms)
    for r in rooms:
        rooms_seen.add(r)
        tp = trace_dir / f"room_{r:03X}.json"
        if not tp.exists():
            subprocess.run([str(z3ed), "dungeon-object-validate", f"--rom={rom}", f"--room=0x{r:03X}",
                            "--all-states", f"--trace-out={tp}", f"--report={trace_dir / f'report_{r:03X}.json'}"],
                           capture_output=True, text=True, timeout=180, check=False)
        if not tp.exists():
            raise SystemExit(f"no trace for room ${r:03X}")
        used |= room_door_chars(data, r, rom, z3ed, trace_dir, native)
        for case in json.loads(tp.read_text())["cases"]:
            if int(case["object_id"], 16) in OUTER:
                continue
            used |= {int(t["tile_id"], 16) & 0x3FF for t in case.get("tiles", [])}
    return used


def cmd_alloc(a) -> int:
    a.traces.mkdir(parents=True, exist_ok=True)
    out = {"_doc": "restore_corner_beams.py: private chars for the MC corner beams on outer corners $100-$103",
           "variants": {k: list(v) for k, v in VARIANTS.items()}, "donors": DONORS,
           "kit_variant": KIT_VARIANT, "ranks": {k: list(v) for k, v in RANKS.items()}, "lift": LIFT,
           "alloc_rom_sha256": hashlib.sha256(a.rom.read_bytes()).hexdigest(), "groups": {}}
    # keep each group's current chars while they stay free, so re-running alloc does not churn
    prev = json.loads(CONFIG.read_text()).get("groups", {}) if CONFIG.exists() else {}
    failed = False
    for art, (members, slots, _asset) in GROUPS.items():
        main = load_kit(art)
        words = json.loads(words_path(main).read_text())["classes"]
        types = {int(c, 16): int(t, 16) for c, t in main["tile_types"].items()}
        kinds = {f"{cid:03X}": [types[int(w[1:], 16) & 0x3FF] for w in words[f"{cid:03X}"]] for cid in OUTER}
        keys = keys_in_order(group_variants(members), kinds)
        free = []
        rooms_seen: set[int] = set()
        for slot in slots:
            loaders = kits_loading(art, slot)
            names = {k["kit"] for k in loaders}
            if not set(members) <= names:
                continue  # a member does not load this sheet
            used = set()
            for k in loaders:
                used |= used_chars(k, a.rom, a.z3ed, a.traces, rooms_seen, k["kit"] in members)
            free += [c for c in range(slot * 0x40, slot * 0x40 + 0x40) if c not in used]
        if len(free) < len(keys):
            print(f"{art}: {len(keys)} chars needed, only {[f'${c:03X}' for c in free]} free in slots {slots}")
            failed = True
            continue
        kept = [c for c in (int(h, 16) for h in prev.get(art, {}).get("chars", [])) if c in free]
        chars = (kept + [c for c in free if c not in kept])[: len(keys)]
        out["groups"][art] = {"members": list(members), "chars": [f"{c:03X}" for c in chars],
                              "kinds": kinds, "free_after": len(free) - len(keys),
                              "rooms_traced": [f"{r:03X}" for r in sorted(rooms_seen)]}
        print(f"{art}: {len(keys)} chars {[f'${c:03X}' for c in chars]} ({len(free) - len(keys)} free left, "
              f"{len(rooms_seen)} rooms traced)")
    if failed:
        raise SystemExit("not enough free chars; corner_beams.json not written")
    CONFIG.write_text(json.dumps(out, indent=1) + "\n")
    print(f"wrote {CONFIG.relative_to(REPO)}")
    return 0


def build_outputs() -> dict[Path, bytes]:
    cfg = json.loads(CONFIG.read_text())
    if (cfg.get("donors") != DONORS or cfg.get("kit_variant") != KIT_VARIANT
            or cfg.get("ranks") != {k: list(v) for k, v in RANKS.items()} or cfg.get("lift") != LIFT):
        raise SystemExit("corner_beams.json is for other donors/variants; run alloc")
    manifest = json.loads(MANIFEST.read_text())
    sys.path.insert(0, str(HERE))
    import sync_yaze_editable_art as ysync  # noqa: E402
    outputs: dict[Path, bytes] = {}
    for art, (members, _slots, asset_id) in GROUPS.items():
        g = cfg["groups"][art]
        kinds = g["kinds"]
        keys = keys_in_order(group_variants(members), kinds)
        chars = [int(c, 16) for c in g["chars"]]
        if len(chars) != len(keys):
            raise SystemExit(f"{art}: corner_beams.json has {len(chars)} chars for {len(keys)} tiles")
        req = dict(zip(keys, chars))
        main = load_kit(art)
        grids = {int(s["slot"]): sheet_codec.text_to_grid((KITS_DIR / s["source"]).read_text())
                 for s in main["sheets"]}
        for (_v, kind, canon), ch in req.items():
            grid = grids[ch >> 6]
            ti = ch & 0x3F
            tx, ty = (ti & 15) * 8, (ti >> 4) * 8
            for y in range(8):
                grid[ty + y][tx:tx + 8] = list(canon[y])
        for s in main["sheets"]:
            grid = grids[int(s["slot"])]
            s["decoded_sha256"] = hashlib.sha256(bytes(sheet_codec.grid_to_sheet(grid))).hexdigest()
            outputs[KITS_DIR / s["source"]] = sheet_codec.grid_to_text(grid).encode()
        # words + tile types for every member profile/kit
        done_words = set()
        for name in members:
            k = main if name == art else load_kit(name)
            wp = words_path(k)
            prof = json.loads(outputs[wp].decode() if wp in outputs else wp.read_text())
            v = KIT_VARIANT[name]
            shapes = donor_shapes(v)
            pal = PALETTES.get(name)
            for cid in OUTER:
                key = f"{cid:03X}"
                ws = prof["classes"][key]
                new = []
                for i, (w, t) in enumerate(zip(ws, shapes[cid])):
                    if not replaced(cid, i):
                        new.append(w)
                        continue
                    canon, flip = canonical(t)
                    ch = req[(v, kinds[key][i], canon)]
                    old = int(w[1:], 16)
                    pbits = (pal << 10) if pal is not None else old & 0x1C00
                    new.append(f"${(old & 0x2000) | pbits | flip | ch:04X}")
                prof["classes"][key] = new
            if wp not in done_words:
                outputs[wp] = (json.dumps(prof, indent=1) + "\n").encode()
                done_words.add(wp)
            if k.get("tile_types") is not None:
                for (_v, kind, _), ch in req.items():
                    k["tile_types"][f"{ch:03X}"] = f"0x{kind:02X}"
            if name == art:  # the sheet owner must own the new glyphs (gen_wall_profiles verify-rom)
                k["in_place"] = sorted(set(k.get("in_place", [])) | {f"{ch:03X}" for ch in chars})
            outputs[KITS_DIR / f"{name}.kit.json"] = (json.dumps(k, indent=1) + "\n").encode()
        # Yaze editable pages (one 2048-byte page per kit slot, labelled "Slot N")
        entry = next(e for e in manifest["assets"] if e["id"] == asset_id)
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
            print(f"{p.relative_to(REPO)} is stale; run restore_corner_beams.py apply")
        return 1 if stale else 0
    for p, b in outs.items():
        if not p.exists() or p.read_bytes() != b:
            p.write_bytes(b)
            print(f"wrote {p.relative_to(REPO)}")
    import sync_yaze_editable_art as ysync  # noqa: E402
    manifest = json.loads(MANIFEST.read_text())
    for _art, (_m, _s, asset_id) in GROUPS.items():
        ysync.export_asset(next(e for e in manifest["assets"] if e["id"] == asset_id), root=REPO)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    al = sub.add_parser("alloc")
    al.add_argument("--rom", type=Path, required=True)
    al.add_argument("--z3ed", type=Path, required=True)
    al.add_argument("--traces", type=Path, required=True)
    ap_ = sub.add_parser("apply")
    ap_.add_argument("--check", action="store_true")
    a = ap.parse_args()
    return cmd_alloc(a) if a.cmd == "alloc" else cmd_apply(a)


if __name__ == "__main__":
    raise SystemExit(main())
