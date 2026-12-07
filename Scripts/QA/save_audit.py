#!/usr/bin/env python3
"""Check a save against the planning item map for one Oracle stop (D1..Fortress).

The expectation comes only from AFS scratchpad/planning_board/atlas.json
(tracker.entries and tracker.flags) and the stop table in stop_saves.py:

errors (exit 1)
  - an item a main-path player has earned before the stop is missing
  - an item from a later beat (or a higher tier of an earned one) is present
  - crystals or pendants differ from the stops already cleared
  - a dungeon not yet cleared has a small key, compass, big key or map
  - a tracker.flags rule with `beat` is unset after that beat / set before it
  - the file's checksum is wrong (SRM sources)
warnings
  - an earned bottle is missing (bottles never gate progress)
  - a later item listed in tracker.early_allowed is present (with its reason)
  - a tracker.flags rule with `clear_through` is set at or before that beat
  - GameState or max hearts differ from the stop builder's estimate

Optional, ring and Maple items are not checked: either state is valid.

  save_audit.py --stop D1 --srm SAVE.srm [--file 1]
  save_audit.py --stop D1 --bookmark bookmark.json    (LakeSnes LSSF; checks the ROM hash)
  save_audit.py --stop D1 --block wram_7EF000.bin      (0x500 bytes from $7EF000)
  save_audit.py --stop D3 --mss state.mss --window      (Mesen2; inside D3 or on the way to S1)
  save_audit.py --library                               (which stop windows each Mesen library state fits)
--window accepts a save from the stop's entrance up to the next stop's entrance.
Add --json for the full report.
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
try:
    import savestate_guard
except ImportError:
    _sg_qa_dir = str(Path(__file__).resolve().parent)
    if _sg_qa_dir not in sys.path:
        sys.path.insert(0, _sg_qa_dir)
    import savestate_guard

import stop_saves as ss  # noqa: E402

DEFAULT_ATLAS = Path.home() / ".context/projects/oracle-of-secrets/scratchpad/planning_board/atlas.json"
BLOCK = 0x500
BOTTLES = range(0x7EF35C, 0x7EF360)


def stop_index(stop: str) -> int:
    ids = [s[0] for s in ss.STOPS]
    key = "FORT" if stop.upper() in ("FORT", "FORTRESS") else stop.upper()
    if key not in ids:
        raise ValueError(f"unknown stop {stop}; known: {', '.join(ids)}")
    return ids.index(key)


def parse_mask(raw: str) -> tuple[int, int]:
    m = re.fullmatch(r"\$([0-9A-Fa-f]{6})\s+\$([0-9A-Fa-f]{2})", raw.strip())
    if not m:
        raise ValueError(f"flag sram must be '$ADDR $MASK': {raw!r}")
    return int(m.group(1), 16), int(m.group(2), 16)


def expectations(tracker: dict, index: int) -> dict:
    beats = [b["id"] for b in tracker["beats"]]
    pos = beats.index(ss.STOPS[index][2])
    earned = ss.earned_entries(tracker, index)
    earned_ids = {e["id"] for e in earned}
    need_min: dict[int, int] = {}     # address -> earned value (set mode; actual must be >=)
    need_bits: dict[int, int] = {}    # address -> bits that must be set
    for e in earned:
        for a, v, mode in ss.parse_grants(e):
            if mode == "or":
                need_bits[a] = need_bits.get(a, 0) | v
            else:
                need_min[a] = max(need_min.get(a, 0), v)
    forbid_from: dict[int, tuple[int, str]] = {}   # address -> (lowest unearned higher value, entry id)
    forbid_bits: dict[int, tuple[int, list]] = {}
    for e in tracker["entries"]:
        if e["id"] in earned_ids or (e.get("kind") not in ss.INCLUDED_KINDS and e["id"] != "titans_mitt"):
            continue
        if e["id"] == "titans_mitt" and index > 7:
            continue
        for a, v, mode in ss.parse_grants(e):
            if mode == "or":
                extra = v & ~need_bits.get(a, 0)
                if extra:
                    bits, ids = forbid_bits.get(a, (0, []))
                    forbid_bits[a] = (bits | extra, ids + [e["id"]])
            elif v > need_min.get(a, 0) and a not in BOTTLES:
                if a not in forbid_from or v < forbid_from[a][0]:
                    forbid_from[a] = (v, e["id"])
    cleared = ss.STOPS[:index]
    return {
        "pos": pos, "beats": beats, "earned": sorted(earned_ids), "need_min": need_min,
        "need_bits": need_bits, "forbid_from": forbid_from, "forbid_bits": forbid_bits,
        "crystals": sum(s[5] for s in cleared), "pendants": sum(s[6] for s in cleared),
        "uncleared_dungeons": sorted({s[4] for s in ss.STOPS[index:]}),
    }


def audit(block: bytes, tracker: dict, stop: str, *, checksum: bool = True) -> dict:
    """Check a save made at the stop's entrance."""
    index = stop_index(stop)
    return _check(block, tracker, index, index, checksum)


def audit_window(block: bytes, tracker: dict, stop: str, *, checksum: bool = True) -> dict:
    """Check a save made anywhere from the stop's entrance up to the next stop's entrance
    (inside the dungeon, at its boss, or on the way on): everything earned by the stop
    must be there, nothing earned after the next stop's entrance may be."""
    index = stop_index(stop)
    report = _check(block, tracker, index, index + 1 if index + 1 < len(ss.STOPS) else None, checksum)
    report["window"] = True
    return report


def place(block: bytes, tracker: dict, *, checksum: bool = True) -> dict:
    """Which stop windows a save fits. best = first fitting window, else the closest one."""
    reports = [audit_window(block, tracker, s[0], checksum=checksum) for s in ss.STOPS]
    fits = [r["stop"] for r in reports if r["ok"]]
    best = next((r for r in reports if r["ok"]), None) or min(reports, key=lambda r: len(r["errors"]))
    return {"fits": fits, "best": best}


def _check(block: bytes, tracker: dict, index: int, upper: int | None, checksum: bool) -> dict:
    """Lower bound from stop `index`; upper bound (later items, crystals, uncleared
    dungeons, not-yet flags) from stop `upper` (None = end of game)."""
    sid, label, beat, *_ = ss.STOPS[index]
    exp = expectations(tracker, index)
    hi = expectations(tracker, upper) if upper is not None else {
        "forbid_from": {}, "forbid_bits": {}, "uncleared_dungeons": [],
        "crystals": sum(s[5] for s in ss.STOPS), "pendants": sum(s[6] for s in ss.STOPS),
        "pos": len(tracker["beats"])}
    errors: list[dict] = []
    warnings: list[dict] = []

    def at(addr: int) -> int:
        return block[addr - ss.BASE]

    def add(level: list, field: str, addr: int, expected: str, actual: int, why: str) -> None:
        level.append({"field": field, "addr": f"${addr:06X}", "expected": expected,
                      "actual": f"${actual:02X}", "why": why})

    if len(block) < BLOCK:
        raise ValueError(f"save block must be at least {BLOCK:#x} bytes")
    if checksum and ss.srm.word_sum(block[:BLOCK]) != 0x5A5A:
        errors.append({"field": "checksum", "addr": "$7EF4FE", "expected": "word sum $5A5A",
                       "actual": f"${ss.srm.word_sum(block[:BLOCK]):04X}", "why": "invalid save file"})
    names = {e["id"]: e["name"] for e in tracker["entries"]}
    early = {r["entry"]: r["reason"] for r in tracker.get("early_allowed") or []}
    for a, v in sorted(exp["need_min"].items()):
        if a in BOTTLES:
            if at(a) == 0:
                add(warnings, "item", a, "a bottle", at(a), "earned bottle missing (bottles never gate progress)")
        elif at(a) < v:
            add(errors, "item", a, f">= ${v:02X}", at(a), "earned item missing")
    for a, bits in sorted(exp["need_bits"].items()):
        if at(a) & bits != bits:
            add(errors, "item bits", a, f"bits ${bits:02X} set", at(a), "earned item/song missing")
    for a, (v, eid) in sorted(hi["forbid_from"].items()):
        if at(a) >= v:
            level, why = (warnings, f"allowed early: {early[eid]}") if eid in early else (errors, "later item present")
            add(level, "item", a, f"< ${v:02X}", at(a), f"{why}: {names.get(eid, eid)}")
    for a, (bits, ids) in sorted(hi["forbid_bits"].items()):
        if at(a) & bits:
            allowed = all(i in early for i in ids)
            level = warnings if allowed else errors
            why = ("allowed early: " + "; ".join(early[i] for i in ids)) if allowed else "later item/song present"
            add(level, "item bits", a, f"bits ${bits:02X} clear", at(a), why + ": " + ", ".join(names.get(i, i) for i in ids))
    for addr, what in ((ss.CRYSTALS, "crystals"), (ss.PENDANTS, "pendants")):
        low, high, value = exp[what], hi[what], at(addr)
        if value & low != low or value & ~high:
            shown = f"${low:02X}" if low == high else f"${low:02X}..${high:02X} (bits)"
            add(errors, what, addr, shown, value, f"{what} of cleared stops")
    for dungeon in hi["uncleared_dungeons"]:
        key = ss.KEYS_BASE + dungeon // 2
        if at(key):
            add(errors, "dungeon keys", key, "$00", at(key), f"dungeon ${dungeon:02X} not yet cleared")
        bit = 0x8000 >> (dungeon // 2)
        for addr, what in ((ss.COMPASS, "compass"), (ss.BIGKEY, "big key"), (ss.DMAP, "map")):
            word = at(addr) | at(addr + 1) << 8
            if word & bit:
                errors.append({"field": what, "addr": f"${addr:06X}", "expected": f"bit ${bit:04X} clear",
                               "actual": f"${word:04X}", "why": f"dungeon ${dungeon:02X} not yet cleared"})
    beats, pos = exp["beats"], exp["pos"]
    for rule in tracker.get("flags") or []:
        a, mask = parse_mask(rule["sram"])
        value = at(a) & mask
        if rule.get("beat"):
            rpos = beats.index(rule["beat"])
            if rpos < pos and value != mask:
                add(errors, "flag", a, f"bits ${mask:02X} set", at(a), f"{rule['name']} (set in {rule['beat']})")
            elif rpos > hi["pos"] and value:
                add(errors, "flag", a, f"bits ${mask:02X} clear", at(a), f"{rule['name']} (not until {rule['beat']})")
        if rule.get("clear_through") and pos <= beats.index(rule["clear_through"]) and value:
            add(warnings, "flag", a, f"bits ${mask:02X} clear", at(a),
                f"{rule['name']} (clear through {rule['clear_through']}: {rule.get('evidence', '')[:80]})")
    game_state = at(ss.GAME_STATE)
    if game_state not in ((2,) if index <= ss.D7_STOP_INDEX else (3, 4)):
        add(warnings, "game state", ss.GAME_STATE, "$02" if index <= ss.D7_STOP_INDEX else "$03/$04",
            game_state, "GameState for this stop")
    hearts = at(ss.MAX_HP) // 8
    if abs(hearts - ss.HEARTS[sid]) > 2:
        add(warnings, "hearts", ss.MAX_HP, f"about {ss.HEARTS[sid]} hearts", at(ss.MAX_HP),
            "max hearts far from the stop estimate")
    return {"stop": sid, "label": label, "beat": beat, "ok": not errors,
            "errors": errors, "warnings": warnings, "earned": exp["earned"],
            "expected_crystals": f"${exp['crystals']:02X}", "expected_pendants": f"${exp['pendants']:02X}"}


def block_from_srm(path: Path, file_no: int = 1) -> bytes:
    data = path.read_bytes()
    if len(data) < ss.srm.SRM_SIZE:
        raise ValueError(f"{path}: not an 8 KiB SRM")
    start = (file_no - 1) * ss.srm.BLOCK_SIZE
    return data[start:start + ss.srm.BLOCK_SIZE]


def block_from_bookmark(manifest: Path) -> tuple[bytes, dict]:
    """Save area ($7EF000..$7EF4FF) of a LakeSnes bookmark, after checking its ROM and state hashes."""
    m = json.loads(manifest.read_text())
    state = m.get("state") or {}
    if state.get("format") != "LakeSnes LSSF":
        raise ValueError(f"{manifest}: only LakeSnes LSSF bookmarks are supported (got {state.get('format')})")
    rom = Path(m["rom"]["source"]).read_bytes()
    if hashlib.sha256(rom).hexdigest() != m["rom"]["sha256"]:
        raise ValueError(f"{manifest}: ROM at {m['rom']['source']} no longer matches the bookmark")
    state_path = Path(state["path"])
    bookmark_meta = {
        "rom_sha256": m["rom"]["sha256"],
        "state_sha256": state["sha256"],
    }
    savestate_guard.require_matching_savestate(
        state_path,
        rom_path=Path(m["rom"]["source"]),
        rom_sha256=m["rom"]["sha256"],
        metadata=bookmark_meta,
    )
    blob = state_path.read_bytes()
    if hashlib.sha256(blob).hexdigest() != state["sha256"]:
        raise ValueError(f"{manifest}: state file changed since the bookmark")
    import lakesnes_gauntlet as g
    rt = g.LakeSnesRuntime(rom)
    try:
        rt.load_state(blob, state_path=state_path, metadata=bookmark_meta)
        block = rt.read_wram_block(ss.BASE, BLOCK)
    finally:
        rt.close()
    return block, {"bookmark": str(manifest), "name": m.get("name"), "provenance": m.get("provenance"),
                   "rom_sha256": m["rom"]["sha256"]}


def battery_from_bookmark(manifest: Path, rom_sha256: str) -> tuple[Path, str]:
    """The cartridge .srm and stop a bookmark names, for a Mesen job on the ROM with rom_sha256.
    Raises ValueError when the bookmark names another ROM, no .srm, no stop, or a changed .srm."""
    m = json.loads(Path(manifest).read_text())
    if m.get("schema") != "oracle.playtest-bookmark.v1":
        raise ValueError(f"{manifest}: not an oracle.playtest-bookmark.v1 bookmark")
    if (m.get("rom") or {}).get("sha256", "").lower() != rom_sha256.lower():
        raise ValueError(f"{manifest}: bookmark was made on ROM {(m.get('rom') or {}).get('sha256', '?')[:8]}, "
                         f"job ROM is {rom_sha256[:8]}")
    sram, stop = m.get("cartridge_sram") or {}, (m.get("audit") or {}).get("stop")
    if not sram.get("path") or not stop:
        raise ValueError(f"{manifest}: bookmark has no cartridge_sram or audit stop")
    path = Path(sram["path"])
    if hashlib.sha256(path.read_bytes()).hexdigest() != sram.get("sha256"):
        raise ValueError(f"{path}: .srm changed since the bookmark was made")
    return path, stop


def check_battery(srm_path: Path, stop: str, *, file_no: int = 1, atlas: Path = DEFAULT_ATLAS) -> dict:
    """Audit one .srm file slot for a stop against the item map."""
    tracker = json.loads(Path(atlas).read_text())["tracker"]
    report = audit(block_from_srm(Path(srm_path), file_no), tracker, stop)
    report["atlas_sha256"] = hashlib.sha256(Path(atlas).read_bytes()).hexdigest()
    return report


REPO = HERE.parents[1]
LIBRARY = REPO / "Data/debug/save_state_library.json"
INACTIVE = ("deprecated", "legacy")


def block_from_mss(path: Path) -> bytes:
    """Save area of a Mesen2 .mss savestate (no emulator)."""
    sys.path.insert(0, str(REPO / "Scripts/Debug"))
    import oos_locations
    _, wram = oos_locations.read_mss_wram(path)
    return wram[ss.BASE - 0x7E0000:ss.BASE - 0x7E0000 + BLOCK]


def audit_library(tracker: dict, library: Path = LIBRARY, *, include_inactive: bool = False) -> list[dict]:
    """Place every Mesen save library state in the stop windows it fits."""
    manifest = json.loads(library.read_text())
    root = REPO / (manifest.get("library_root") or "Roms/SaveStates/library")
    rows = []
    for e in manifest["entries"]:
        if e.get("status") in INACTIVE and not include_inactive:
            continue
        path = REPO / e["state_path"] if e.get("state_path") else root / e.get("path", "")
        row = {"id": e.get("id"), "status": e.get("status"),
               "label": e.get("label") or (e.get("meta") or {}).get("label") or e.get("description") or "",
               "path": str(path)}
        try:
            block = block_from_mss(path)
            placed = place(block, tracker, checksum=False)
        except (OSError, ValueError) as error:
            row["error"] = str(error)[:200]
        else:
            best = placed["best"]
            row.update(fits=placed["fits"], closest=best["stop"], errors=len(best["errors"]),
                       crystals=f"${block[ss.CRYSTALS - ss.BASE]:02X}", pendants=f"${block[ss.PENDANTS - ss.BASE]:02X}",
                       first_errors=[f"{r['field']} {r['addr']} expected {r['expected']}, got {r['actual']}: {r['why']}"
                                     for r in best["errors"][:3]])
        rows.append(row)
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--stop", help="D1..D8, S1..S3, FORT (default: the bookmark's audit stop)")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--srm", type=Path)
    src.add_argument("--bookmark", type=Path, help="oracle.playtest-bookmark.v1 bookmark.json (LakeSnes)")
    src.add_argument("--block", type=Path, help="raw $7EF000 save area (0x500 bytes)")
    src.add_argument("--mss", type=Path, help="Mesen2 savestate")
    src.add_argument("--library", nargs="?", const=LIBRARY, type=Path,
                     help="every active state in the Mesen save library (default Data/debug/save_state_library.json)")
    ap.add_argument("--all", action="store_true", help="--library: include deprecated and legacy states")
    ap.add_argument("--window", action="store_true",
                    help="accept a save from the stop's entrance up to the next stop's entrance")
    ap.add_argument("--file", type=int, default=1, choices=(1, 2, 3), help="SRM file slot")
    ap.add_argument("--atlas", type=Path, default=DEFAULT_ATLAS)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if args.library:
        tracker = json.loads(args.atlas.read_text())["tracker"]
        rows = audit_library(tracker, args.library, include_inactive=args.all)
        if args.json:
            print(json.dumps({"atlas_sha256": hashlib.sha256(args.atlas.read_bytes()).hexdigest(),
                              "states": rows}, indent=1))
        for r in rows if not args.json else []:
            where = ("fits " + ",".join(r["fits"])) if r.get("fits") else (
                f"fits no stop; closest {r['closest']} ({r['errors']} errors; crystals {r['crystals']}, "
                f"pendants {r['pendants']})" if "closest" in r else r["error"])
            print(f"{(r['status'] or '-'):10} {r['id'][:28]:28} {where}  | {r['label'][:50]}")
            for line in r.get("first_errors", []) if not r.get("fits") else []:
                print(f"{'':12}{line}")
        return 0 if all(r.get("fits") for r in rows) else 1
    if not args.stop and args.bookmark:
        args.stop = (json.loads(args.bookmark.read_text()).get("audit") or {}).get("stop")
    if not args.stop:
        ap.error("--stop is required unless the bookmark names its stop")
    tracker = json.loads(args.atlas.read_text())["tracker"]
    source: dict = {}
    if args.srm:
        block, checksum = block_from_srm(args.srm, args.file), True
        source = {"srm": str(args.srm), "file": args.file}
    elif args.bookmark:
        (block, source), checksum = block_from_bookmark(args.bookmark), False
    elif args.mss:
        block, checksum = block_from_mss(args.mss), False
        source = {"mss": str(args.mss)}
    else:
        block, checksum = args.block.read_bytes(), False
        source = {"block": str(args.block)}
    report = (audit_window if args.window else audit)(block, tracker, args.stop, checksum=checksum)
    report["source"] = source
    report["atlas_sha256"] = hashlib.sha256(args.atlas.read_bytes()).hexdigest()
    if args.json:
        print(json.dumps(report, indent=1))
    else:
        print(f"{report['stop']} {report['label']}: {'PASS' if report['ok'] else 'FAIL'} "
              f"({len(report['errors'])} errors, {len(report['warnings'])} warnings)")
        for level, rows in (("error", report["errors"]), ("warn", report["warnings"])):
            for r in rows:
                print(f"  {level:5} {r['field']:12} {r['addr']} expected {r['expected']}, got {r['actual']}: {r['why']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
