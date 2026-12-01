#!/usr/bin/env python3
"""Keep hand edits of the MC dungeon/house kit tiles safe from generators.

The kit art the ROM uses is `Dungeons/Data/kits/<kit>.slotN.txt` (a 128x32 3bpp
index grid). `gen_wall_profiles.py build` packs each one into the `.lz2` stream
that `kits.asm` includes. Yaze edits a 4bpp mirror of those sheets: one 2048-byte
page per sheet in an asset of `Data/graphics/yaze_editable_manifest.json`
(category `dungeon_kits`). A page names its sheet with `"kit_sheet"`.

Many scripts write the slot sheets (the wave/kit builders, restore_corner_beams.py,
build_glacia_estate_*.py, mc_dungeon_kit.py ...). None of them may undo a hand edit,
so every hand-edited char is pinned in `Dungeons/Data/kits/hand_edits.json` with
its pixels, and `gen_wall_profiles.py build` calls `enforce()` before it packs the
streams: a pinned char that a generator changed is put back. `build --check`
(pre-commit gate and build_rom.sh) fails while a pinned char or a yaze page is out
of date. Words (`*.words.json` class cells) can be pinned the same way.

Commands:
  yaze-sync <asset>      Yaze's sync_command after a page save: copy every changed
                         char of each bound page into its slot sheet, pin it, then
                         run gen_wall_profiles.py build.
  enforce [--check]      Put pinned chars/words back, then refresh every bound yaze
                         page from its slot sheet (build runs this).
  pin-words [--rev REV]  Pin every words.json cell that differs from git REV (HEAD):
                         run it after editing patterns in Yaze's Wall Kit Studio.
  unpin --sheet S [--char $0C7 ...] | --words W [--cls 100 ...]
                         Release pins so a generator (or agent) may change them.
  copy-object --from K1 --to K2 --cls 100 [--cls 101 ...] [--dry-run]
                         Copy an object's art between kits that draw it with the same
                         word layout; the result is pinned like a yaze edit.
  status                 List pins and unbound yaze pages.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
import sheet_codec  # noqa: E402
import yaze_4bpp_kit as k4  # noqa: E402

LEDGER_REL = "Dungeons/Data/kits/hand_edits.json"
KITS_REL = "Dungeons/Data/kits"
WORDS_REL = "Dungeons/Data/wall_profiles"
MANIFEST_REL = "Data/graphics/yaze_editable_manifest.json"
PAGE_H = 32


# ---------------------------------------------------------------- io helpers
def _ledger(root: Path) -> dict:
    p = root / LEDGER_REL
    if p.exists():
        doc = json.loads(p.read_text())
    else:
        doc = {}
    doc.setdefault("schema_version", 1)
    doc.setdefault("description", "Hand-edited kit chars/words (scawful, via yaze). "
                   "gen_wall_profiles.py build restores them if a generator changes them. "
                   "Release with kit_hand_edits.py unpin.")
    doc.setdefault("chars", {})
    doc.setdefault("words", {})
    return doc


def _save_ledger(root: Path, doc: dict) -> None:
    doc["chars"] = {s: dict(sorted(c.items())) for s, c in sorted(doc["chars"].items()) if c}
    doc["words"] = {w: {k: dict(sorted(v.items(), key=lambda kv: int(kv[0])))
                        for k, v in sorted(c.items()) if v}
                    for w, c in sorted(doc["words"].items()) if c}
    (root / LEDGER_REL).write_text(json.dumps(doc, indent=1) + "\n")


def _slot_of(sheet: str) -> int:
    # "<kit>.slotN.txt"
    return int(sheet.rsplit(".slot", 1)[1].split(".", 1)[0])


def _char_key(sheet: str, idx: int) -> str:
    return f"${_slot_of(sheet) * 0x40 + idx:03X}"


def _char_idx(key: str) -> int:
    return int(key.lstrip("$"), 16) & 0x3F


def _read_grid(root: Path, sheet: str) -> list[list[int]]:
    return sheet_codec.text_to_grid((root / KITS_REL / sheet).read_text())


def _cell(grid, idx: int) -> list[str]:
    tx, ty = (idx & 15) * 8, (idx >> 4) * 8
    return ["".join(str(v) for v in grid[ty + y][tx:tx + 8]) for y in range(8)]


def _put_cell(grid, idx: int, rows: list[str]) -> None:
    tx, ty = (idx & 15) * 8, (idx >> 4) * 8
    for y in range(8):
        grid[ty + y][tx:tx + 8] = [int(c) for c in rows[y]]


def _write_sheet(root: Path, sheet: str, grid) -> None:
    """Write a slot sheet and the decoded_sha256 of every kit that lists it."""
    (root / KITS_REL / sheet).write_text(sheet_codec.grid_to_text(grid))
    sha = hashlib.sha256(bytes(sheet_codec.grid_to_sheet(grid))).hexdigest()
    for kj in sorted((root / KITS_REL).glob("*.kit.json")):
        doc = json.loads(kj.read_text())
        hit = False
        for s in doc.get("sheets") or []:
            if s.get("source") == sheet and s.get("decoded_sha256") != sha:
                s["decoded_sha256"] = sha
                hit = True
        if hit:
            kj.write_text(json.dumps(doc, indent=1) + "\n")


# gen_wall_profiles verify-rom refuses these in any kit sheet (animated $5D chars); native
# floor chars of a kit's rooms and slot-6 door chars are refused too, but need the ROM to list.
PROTECTED = set(range(0x1B0, 0x1D0))


def _claim(root: Path, led: dict, check: bool) -> list[str]:
    """A pinned char is owned by the kit whose sheet holds it (its `in_place`), so
    verify-rom accepts the changed glyph, as it does for generator-placed chars."""
    msgs: list[str] = []
    for kj in sorted((root / KITS_REL).glob("*.kit.json")):
        doc = json.loads(kj.read_text())
        want = set()
        for s in doc.get("sheets") or []:
            want |= {int(k.lstrip("$"), 16) for k in led["chars"].get(s.get("source"), {})}
        have = {int(c, 16) for c in doc.get("in_place") or []}
        missing = sorted(want - have)
        if not missing:
            continue
        keys = " ".join(f"${c:03X}" for c in missing)
        if check:
            msgs.append(f"{KITS_REL}/{kj.name}: pinned char(s) {keys} not in in_place")
            continue
        doc["in_place"] = sorted(f"{c:03X}" for c in have | want)
        kj.write_text(json.dumps(doc, indent=1) + "\n")
        msgs.append(f"{kj.name}: in_place claims hand-edited {keys}")
    return msgs


def _manifest(root: Path) -> dict:
    return json.loads((root / MANIFEST_REL).read_text())


def bound_pages(root: Path) -> list[tuple[dict, int, str]]:
    """(asset, page index, kit sheet) for every yaze page bound to a slot sheet."""
    out = []
    for a in _manifest(root)["assets"]:
        for i, p in enumerate(a.get("tile_layout", {}).get("pages", [])):
            if p.get("kit_sheet"):
                out.append((a, i, p["kit_sheet"]))
    return out


# ---------------------------------------------------------------- enforce
def _png_grid(root: Path, asset: dict):
    """The editable PNG: every tool rewrites it from the bin; yaze writes only the bin."""
    h = int(asset["tile_layout"]["sheet_height"])
    try:
        return k4.decode_editable_png(root / asset["editable_png"], h)
    except (OSError, ValueError) as exc:
        raise SystemExit(f"{asset['editable_png']}: {exc}; run sync_yaze_editable_art.py --export "
                         f"{asset['id']} only if the bin holds no unsynced yaze edit")


def enforce(root: Path = REPO, check: bool = False) -> list[str]:
    """Reconcile yaze pages, slot sheets and pins. Returns problems (check) or changes (write).

    Per char of every bound yaze page:
      bin != PNG           a yaze save whose sync did not run yet: copy to the sheet + pin
      pinned, sheet differs  a generator overwrote a hand edit: put the pin back
      bin == PNG != sheet  a generator changed the sheet: refresh the page
    """
    msgs: list[str] = []
    led = _ledger(root)
    pages = bound_pages(root)
    by_asset: dict[str, tuple[dict, list, list]] = {}
    for asset, _i, _sheet in pages:
        if asset["id"] not in by_asset:
            raw = (root / asset["yaze_4bpp_bin"]).read_bytes()
            by_asset[asset["id"]] = (asset, k4.decode_yaze_4bpp_sheet(raw), _png_grid(root, asset))
    sheets: dict[str, list] = {}
    dirty_sheets: set[str] = set()

    def sheet(name):
        if name not in sheets:
            sheets[name] = _read_grid(root, name)
        return sheets[name]

    # 1. yaze edits that were saved but not synced
    for asset, i, name in pages:
        _a, bin_g, png_g = by_asset[asset["id"]]
        b, pg = bin_g[i * PAGE_H:(i + 1) * PAGE_H], png_g[i * PAGE_H:(i + 1) * PAGE_H]
        hand = [c for c in range(64) if _cell(b, c) != _cell(pg, c)]
        if not hand:
            continue
        bad = sorted({v for c in hand for row in _cell(b, c) for v in map(int, row) if v > 7})
        if bad:
            raise SystemExit(f"{asset['id']} page {i}: indices {bad} are not 3bpp (use 0-7)")
        keys = " ".join(_char_key(name, c) for c in hand)
        prot = [_char_key(name, c) for c in hand if _slot_of(name) * 0x40 + c in PROTECTED]
        if prot:
            msgs.append(f"{name}: {' '.join(prot)} are animated chars; the ROM build refuses kit edits there")
        if check:
            msgs.append(f"{asset['yaze_4bpp_bin']} page {i}: yaze edit {keys} not synced into {name}; "
                        f"run kit_hand_edits.py yaze-sync {asset['id']}")
            continue
        g = sheet(name)
        pins = led["chars"].setdefault(name, {})
        for c in hand:
            _put_cell(g, c, _cell(b, c))
            pins[_char_key(name, c)] = _cell(b, c)
        dirty_sheets.add(name)
        msgs.append(f"{name}: yaze edit {keys} copied and pinned")
    # 2. pinned chars a generator overwrote
    for name, cells in led["chars"].items():
        if not (root / KITS_REL / name).exists():
            msgs.append(f"{LEDGER_REL}: pinned sheet {name} no longer exists")
            continue
        g = sheet(name)
        lost = [k for k, rows in cells.items() if _cell(g, _char_idx(k)) != rows]
        if not lost:
            continue
        msgs.append(f"{KITS_REL}/{name}: hand-edited char(s) {', '.join(lost)} were overwritten"
                    + ("" if check else "; restored"))
        if not check:
            for k in lost:
                _put_cell(g, _char_idx(k), cells[k])
            dirty_sheets.add(name)
    for name in sorted(dirty_sheets):
        _write_sheet(root, name, sheets[name])
    msgs += _claim(root, led, check)
    # 3. pinned words
    for wf, classes in led["words"].items():
        p = root / WORDS_REL / wf
        if not p.exists():
            msgs.append(f"{LEDGER_REL}: pinned words file {wf} no longer exists")
            continue
        doc = json.loads(p.read_text())
        lost = []
        for cls, cells in classes.items():
            ws = doc.get("classes", {}).get(cls)
            for i, w in cells.items():
                if ws is None or int(i) >= len(ws) or ws[int(i)] != w:
                    lost.append((cls, int(i), w))
        if not lost:
            continue
        msgs.append(f"{WORDS_REL}/{wf}: hand-edited word(s) "
                    + ", ".join(f"${c}[{i}]" for c, i, _ in lost) + " were overwritten"
                    + ("" if check else "; restored"))
        if not check:
            for cls, i, w in lost:
                doc["classes"][cls][i] = w
            p.write_text(json.dumps(doc, indent=1) + "\n")
    # 4. pages follow the sheets
    stale: set[str] = set()
    for asset, i, name in pages:
        _a, bin_g, _png = by_asset[asset["id"]]
        g = sheet(name)
        if bin_g[i * PAGE_H:(i + 1) * PAGE_H] == g:
            continue
        if check:
            if not any(m.startswith(f"{asset['yaze_4bpp_bin']} page {i}:") for m in msgs):
                msgs.append(f"{asset['yaze_4bpp_bin']} page {i} does not show {name}")
            continue
        bin_g[i * PAGE_H:(i + 1) * PAGE_H] = [row[:] for row in g]
        stale.add(asset["id"])
        msgs.append(f"{asset['yaze_4bpp_bin']} page {i} refreshed from {name}")
    if not check:
        led_changed = any("pinned" in m for m in msgs)
        if led_changed:
            _save_ledger(root, led)
        touched = stale | {a["id"] for a, i, n in pages if n in dirty_sheets}
        import sync_yaze_editable_art as ysync
        for aid in sorted(set(touched) | {a for a, (_x, b, pg) in by_asset.items() if b != pg}):
            asset, bin_g, _png = by_asset[aid]
            (root / asset["yaze_4bpp_bin"]).write_bytes(k4.encode_yaze_4bpp_sheet(bin_g))
            ysync.export_asset(asset, root=root)  # PNG + .pal follow the bin
    return msgs


# ---------------------------------------------------------------- yaze sync
def yaze_sync(asset_id: str, root: Path = REPO, build: bool = True) -> list[str]:
    """Yaze's sync_command: pin the saved page edits, then rebuild the kit streams."""
    man = _manifest(root)
    asset = next((a for a in man["assets"] if a["id"] == asset_id), None)
    if asset is None:
        raise SystemExit(f"unknown asset {asset_id}")
    msgs = enforce(root)
    _bin = k4.decode_yaze_4bpp_sheet((root / asset["yaze_4bpp_bin"]).read_bytes())
    for i, page in enumerate(asset["tile_layout"]["pages"]):
        if not page.get("kit_sheet") and any(v for row in _bin[i * PAGE_H:(i + 1) * PAGE_H] for v in row):
            msgs.append(f"{asset_id} page {i} ({page.get('label', '')}) is not in the build;"
                        " edits there do not reach the ROM")
    if not any(p.get("kit_sheet") for p in asset["tile_layout"]["pages"]):
        import sync_yaze_editable_art as ysync
        ysync.export_asset(asset, root=root)
    if build:
        r = subprocess.run([sys.executable, str(root / "Scripts/Generate/gen_wall_profiles.py"), "build"],
                           cwd=root, capture_output=True, text=True)
        if r.returncode:
            sys.stderr.write(r.stdout + r.stderr)
            raise SystemExit(f"gen_wall_profiles.py build failed ({r.returncode})")
    return msgs


# ---------------------------------------------------------------- mix and match
def _kit_words(root: Path, kit: str) -> tuple[dict, dict]:
    k = json.loads((root / KITS_REL / f"{kit}.kit.json").read_text())
    cfg = json.loads((root / WORDS_REL / "wall_profiles.json").read_text())
    prof = next(p for p in cfg["profiles"] if p["name"] == k["profile"])
    return k, json.loads((root / WORDS_REL / prof["words"]).read_text())["classes"]


def _kit_slot_sheets(root: Path, kit: str) -> dict[int, str]:
    k = json.loads((root / KITS_REL / f"{kit}.kit.json").read_text())
    out = _kit_slot_sheets(root, k["share_row_kit"]) if k.get("share_row_kit") else {}
    for s in k.get("sheets") or []:
        out[int(s["slot"])] = s["source"]
    for ss in k.get("sync_streams") or []:
        sym = ss.get("symbol", "")
        if sym.startswith("WallSel_KitRemap_") and "_slot" in sym:
            owner, slot = sym[len("WallSel_KitRemap_"):].rsplit("_slot", 1)
            out.setdefault(int(slot), f"{owner}.slot{slot}.txt")
    return out


def copy_object(src: str, dst: str, classes: list[str], root: Path = REPO, dry_run: bool = False) -> list[str]:
    """Copy the art of object classes from kit src into kit dst, cell for cell.

    Works when both kits draw the class with the same word layout (same char reuse and
    flips). The pixels land on dst's yaze pages as if painted there, then enforce() pins
    them, so dst keeps its own palette rows and every hand-edit rule applies."""
    msgs: list[str] = []
    _sk, sw = _kit_words(root, src)
    _dk, dw = _kit_words(root, dst)
    s_sheets, d_sheets = _kit_slot_sheets(root, src), _kit_slot_sheets(root, dst)
    pages = {sheet: (a, i) for a, i, sheet in bound_pages(root)}
    writes: dict[str, dict[int, list[str]]] = {}
    classes = [c.upper().lstrip("$") for c in classes]
    shared: set[int] = set()
    for cls in classes:
        if cls not in sw or cls not in dw:
            raise SystemExit(f"${cls}: not authored by both {src} and {dst}")
        pairs = []
        for a, b in zip(sw[cls], dw[cls]):
            va, vb = int(a[1:], 16), int(b[1:], 16)
            if (va & 0xC000) != (vb & 0xC000):
                raise SystemExit(f"${cls}: {src} and {dst} flip a cell differently; copy it by hand in yaze")
            pairs.append((va & 0x3FF, vb & 0x3FF))
        if len({p[1] for p in pairs}) != len({p for p in pairs}) or len({p[0] for p in pairs}) != len({p for p in pairs}):
            raise SystemExit(f"${cls}: {src} and {dst} reuse chars differently; copy it by hand in yaze")
        others = {int(w[1:], 16) & 0x3FF for c, ws in dw.items() if c not in classes for w in ws}
        for cs, cd in sorted(set(pairs)):
            ss, sd = s_sheets.get(cs >> 6), d_sheets.get(cd >> 6)
            if ss is None or sd is None or sd not in pages:
                raise SystemExit(f"${cls}: char ${cs:03X}/${cd:03X} is not on a kit page of both kits")
            rows = _cell(_read_grid(root, ss), cs & 0x3F)
            writes.setdefault(sd, {})[cd & 0x3F] = rows
            if cd in others:
                shared.add(cd)
        msgs.append(f"${cls}: {len(set(pairs))} char(s) {src} -> {dst}")
    if shared:
        users = sorted({c for c, ws in dw.items() if c not in classes
                        for w in ws if int(w[1:], 16) & 0x3FF in shared})
        msgs.append(f"note: {dst} also draws {' '.join(f'${c:03X}' for c in sorted(shared))} in "
                    f"object(s) {' '.join('$' + c for c in users)}; they change too")
    if dry_run:
        return msgs
    for sheet, cells in writes.items():
        a, i = pages[sheet]
        binp = root / a["yaze_4bpp_bin"]
        g = k4.decode_yaze_4bpp_sheet(binp.read_bytes())
        page = g[i * PAGE_H:(i + 1) * PAGE_H]
        for idx, rows in cells.items():
            _put_cell(page, idx, rows)
        g[i * PAGE_H:(i + 1) * PAGE_H] = page
        binp.write_bytes(k4.encode_yaze_4bpp_sheet(g))  # what a yaze page save writes
    return msgs + enforce(root)


# ---------------------------------------------------------------- words pins
def pin_words(root: Path = REPO, rev: str = "HEAD") -> list[str]:
    led = _ledger(root)
    msgs = []
    for p in sorted((root / WORDS_REL).glob("*.words.json")):
        rel = p.relative_to(root).as_posix()
        r = subprocess.run(["git", "show", f"{rev}:{rel}"], cwd=root, capture_output=True, text=True)
        if r.returncode:
            continue
        old = json.loads(r.stdout).get("classes", {})
        new = json.loads(p.read_text()).get("classes", {})
        for cls, ws in new.items():
            ow = old.get(cls, [])
            for i, w in enumerate(ws):
                if i >= len(ow) or ow[i] != w:
                    led["words"].setdefault(p.name, {}).setdefault(cls, {})[str(i)] = w
                    msgs.append(f"{p.name} ${cls}[{i}] = {w}")
    _save_ledger(root, led)
    return msgs


def unpin(root: Path, sheet: str | None, chars: list[str], words: str | None, classes: list[str]) -> list[str]:
    led = _ledger(root)
    msgs = []
    if sheet:
        cells = led["chars"].get(sheet, {})
        keys = [f"${int(c.lstrip('$'), 16):03X}" for c in chars] or list(cells)
        for k in keys:
            if cells.pop(k, None) is not None:
                msgs.append(f"unpinned {sheet} {k}")
    if words:
        cls_map = led["words"].get(words, {})
        for c in [c.upper() for c in classes] or list(cls_map):
            if cls_map.pop(c, None) is not None:
                msgs.append(f"unpinned {words} ${c}")
    _save_ledger(root, led)
    return msgs


def status(root: Path = REPO) -> list[str]:
    led = _ledger(root)
    out = [f"{s}: {' '.join(sorted(c))}" for s, c in led["chars"].items()]
    out += [f"{w}: " + " ".join(f"${c}[{','.join(v)}]" for c, v in cs.items()) for w, cs in led["words"].items()]
    for a in _manifest(root)["assets"]:
        if a.get("category") != "dungeon_kits":
            continue
        for i, p in enumerate(a["tile_layout"].get("pages", [])):
            if not p.get("kit_sheet"):
                out.append(f"not in build: {a['id']} page {i} {p.get('label', '')}")
    return out or ["no pins"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    ys = sub.add_parser("yaze-sync")
    ys.add_argument("asset")
    ys.add_argument("--no-build", action="store_true")
    en = sub.add_parser("enforce")
    en.add_argument("--check", action="store_true")
    pw = sub.add_parser("pin-words")
    pw.add_argument("--rev", default="HEAD")
    up = sub.add_parser("unpin")
    up.add_argument("--sheet")
    up.add_argument("--char", action="append", default=[])
    up.add_argument("--words")
    up.add_argument("--cls", action="append", default=[])
    co = sub.add_parser("copy-object")
    co.add_argument("--from", dest="src", required=True)
    co.add_argument("--to", dest="dst", required=True)
    co.add_argument("--cls", action="append", required=True, help="object class, e.g. 100")
    co.add_argument("--dry-run", action="store_true")
    sub.add_parser("status")
    a = ap.parse_args(argv)
    if a.cmd == "yaze-sync":
        msgs = yaze_sync(a.asset, build=not a.no_build)
    elif a.cmd == "enforce":
        msgs = enforce(check=a.check)
        for m in msgs:
            print(m)
        return 1 if (a.check and msgs) else 0
    elif a.cmd == "copy-object":
        msgs = copy_object(a.src, a.dst, a.cls, dry_run=a.dry_run)
    elif a.cmd == "pin-words":
        msgs = pin_words(rev=a.rev)
    elif a.cmd == "unpin":
        msgs = unpin(REPO, a.sheet, a.char, a.words, a.cls)
    else:
        msgs = status()
    for m in msgs:
        print(m)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
