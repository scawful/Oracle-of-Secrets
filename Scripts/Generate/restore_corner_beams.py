#!/usr/bin/env python3
"""Put the MC cap + diagonal brace back on the outer corners of the 4-tile MC wall kits.

The Wave 1/2b ports (83d1f731a, fbdcdee81) rebuilt every corner $100-$107 as a
synthesized mitre, so rooms that had a corner cap and brace before (D3 Kalyxo,
S1 Shrine of Wisdom, D4 Zora Temple) lost them (scawful 2026-11-30: "corner
beams still not restored"). This pass reuses the cut scawful approved for the
Glacia estate (bfdef56fc): MinishDarkHyruleCastle.png (192,96) 32x32, seven
shades -> wall indices 1..7. Only the ten cells on the corner diagonal (|x-y|<2:
the 2x2 cap and the brace band) change; the six outer cells keep the kit wall.
Upper outer corners $100-$103 only: the lower corners $108-$10B sit one step
inside them and a second cap would double the brace; the inner turns were plain
before the ports too.

Each group writes ten (or fewer) private chars into one high-half kit sheet
(slot 1 or 3, palette 5) that every profile of the group loads.

Steps:
  alloc --rom R   trace every room of the group (z3ed dungeon-object-validate
                  --all-states), take every char that a traced tile, a profile
                  word (other than the replaced corner cells), a door-frame
                  pattern, a floor or a reserved range uses, and record the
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
DONOR = Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/SePH Folder/"
             "Christmas_Present_2/_MC Style/MinishDarkHyruleCastle.png")
DONOR_SHA256 = "2787ab7a03941f1812bdde78e87eb9e7e89105cf3c6382574d0fa384c89f213e"
SHADES = [(0, 0, 0), (32, 5, 25), (25, 39, 61), (54, 54, 85),
          (77, 85, 109), (93, 126, 126), (117, 159, 134), (168, 203, 177)]
OUTER = (0x100, 0x101, 0x102, 0x103)
# art kit (owns the sheet) -> kits whose rooms draw it, sheet slots to use, editable asset
GROUPS = {
    "d3_kalyxo_main": (("d3_kalyxo_main", "d3_kalyxo_castle", "d3_kalyxo_throne_059"), (1, 0, 2), "d3_kalyxo_castle"),
    "d3_kalyxo_prison": (("d3_kalyxo_prison", "d3_kalyxo_prison_4f"), (3, 0), "d3_kalyxo_prison"),
    "d3_kalyxo_sewer": (("d3_kalyxo_sewer", "d3_kalyxo_sewer_072"), (3,), "d3_kalyxo_sewer"),
    "s1_shrine_wisdom": (("s1_shrine_wisdom",), (1, 3), "s1_shrine_wisdom"),
    "zora_dark_v10": (("zora_dark_v10",), (1, 3, 0, 2), "d4_zora_temple"),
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


def donor_shapes() -> dict[int, list[list[list[int]]]]:
    data = DONOR.read_bytes()
    if hashlib.sha256(data).hexdigest() != DONOR_SHA256:
        raise SystemExit(f"donor hash changed: {DONOR}")
    pal = {rgb: max(1, i) for i, rgb in enumerate(SHADES)}
    with Image.open(DONOR) as im:
        patch = im.convert("RGB").crop((192, 96, 224, 128))
    px = [[pal[patch.getpixel((x, y))] for x in range(32)] for y in range(32)]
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


def keys_in_order(shapes, kinds) -> list[tuple]:
    """(kind, canonical) of every replaced cell, first-seen order (deterministic)."""
    seen = []
    for cid in OUTER:
        for i, t in enumerate(shapes[cid]):
            if replaced(cid, i):
                k = (kinds[f"{cid:03X}"][i], canonical(t)[0])
                if k not in seen:
                    seen.append(k)
    return seen


def kits_loading(art: str, slot: int) -> list[dict]:
    out = []
    for f in sorted(KITS_DIR.glob("*.kit.json")):
        k = json.loads(f.read_text())
        own = k["kit"] == art and any(int(s["slot"]) == slot for s in k.get("sheets") or [])
        sync = any((s.get("symbol") or "").endswith(f"_{art}_slot{slot}") for s in k.get("sync_streams") or [])
        if own or sync:
            out.append(k)
    return out


def used_chars(kit: dict, rom: Path, z3ed: Path, trace_dir: Path, rooms_seen: set[int], skip_corner_words: bool) -> set[int]:
    used = set(RESERVED)
    words = json.loads(words_path(kit).read_text())["classes"]
    for cls, ws in words.items():
        for i, w in enumerate(ws):
            if skip_corner_words and int(cls, 16) in OUTER and replaced(int(cls, 16), i):
                continue
            used.add(int(w[1:], 16) & 0x3FF)
    df = kit.get("door_frames") or {}
    if df.get("json"):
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
        for case in json.loads(tp.read_text())["cases"]:
            if int(case["object_id"], 16) in OUTER:
                continue
            used |= {int(t["tile_id"], 16) & 0x3FF for t in case.get("tiles", [])}
    return used


def cmd_alloc(a) -> int:
    shapes = donor_shapes()
    a.traces.mkdir(parents=True, exist_ok=True)
    out = {"_doc": "restore_corner_beams.py: private chars for the MC cap + brace on outer corners $100-$103",
           "donor": "MinishDarkHyruleCastle.png (192,96) 32x32", "donor_sha256": DONOR_SHA256,
           "alloc_rom_sha256": hashlib.sha256(a.rom.read_bytes()).hexdigest(), "groups": {}}
    failed = False
    for art, (members, slots, _asset) in GROUPS.items():
        main = load_kit(art)
        words = json.loads(words_path(main).read_text())["classes"]
        types = {int(c, 16): int(t, 16) for c, t in main["tile_types"].items()}
        kinds = {f"{cid:03X}": [types[int(w[1:], 16) & 0x3FF] for w in words[f"{cid:03X}"]] for cid in OUTER}
        keys = keys_in_order(shapes, kinds)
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
        chars = free[: len(keys)]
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
    if cfg["donor_sha256"] != DONOR_SHA256:
        raise SystemExit("corner_beams.json donor hash mismatch")
    shapes = donor_shapes()
    manifest = json.loads(MANIFEST.read_text())
    sys.path.insert(0, str(HERE))
    import sync_yaze_editable_art as ysync  # noqa: E402
    outputs: dict[Path, bytes] = {}
    for art, (members, _slots, asset_id) in GROUPS.items():
        g = cfg["groups"][art]
        kinds = g["kinds"]
        keys = keys_in_order(shapes, kinds)
        chars = [int(c, 16) for c in g["chars"]]
        if len(chars) != len(keys):
            raise SystemExit(f"{art}: corner_beams.json has {len(chars)} chars for {len(keys)} tiles")
        req = dict(zip(keys, chars))
        main = load_kit(art)
        grids = {int(s["slot"]): sheet_codec.text_to_grid((KITS_DIR / s["source"]).read_text())
                 for s in main["sheets"]}
        for (kind, canon), ch in req.items():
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
            for cid in OUTER:
                key = f"{cid:03X}"
                ws = prof["classes"][key]
                new = []
                for i, (w, t) in enumerate(zip(ws, shapes[cid])):
                    if not replaced(cid, i):
                        new.append(w)
                        continue
                    canon, flip = canonical(t)
                    ch = req[(kinds[key][i], canon)]
                    new.append(f"${(int(w[1:], 16) & 0x3C00) | flip | ch:04X}")
                prof["classes"][key] = new
            if wp not in done_words:
                outputs[wp] = (json.dumps(prof, indent=1) + "\n").encode()
                done_words.add(wp)
            if k.get("tile_types") is not None:
                for (kind, _), ch in req.items():
                    k["tile_types"][f"{ch:03X}"] = f"0x{kind:02X}"
                k["tile_types"] = dict(sorted(k["tile_types"].items()))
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
