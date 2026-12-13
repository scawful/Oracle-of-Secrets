#!/usr/bin/env python3
"""Build one starting save per Oracle stop (D1..Fortress) for the campaign tester.

Each save is the base save's file 1 with the inventory and progression a
main-path player has earned before that stop, taken from the planning board
item map (AFS scratchpad/planning_board/atlas.json, tracker.entries):

- items: kind required/song/bottle/magic from earlier beats, plus same-beat
  items whose location is not this stop or a later stop of the same beat.
  Optional, ring and Maple entries are left out. Upgrades keep the highest tier.
- hearts: HEARTS table below (calibrated on scawful's b59 handheld save:
  9 hearts with D1-D5 cleared, heading to D6). An estimate, not a rule.
- songs: SongBits ($7EF3B1) bits from the item map's song entries, plus the
  active bit $80 once any song is earned.
- story flags: tracker.flags rules (set after their beat, cleared before it or
  through their clear_through beat).
- crystals/pendants/game state/map icon from the stops already cleared.
- every dungeon not yet cleared loses its small keys and compass/big key/map
  bits; the stop's own rooms are reset (room flags $7EF000+2*room) so the
  dungeon plays fresh.

The base should be an earned save (--base-bookmark: a natural LakeSnes
bookmark) so that bytes the item map does not describe are a real player's.
Each built save is checked with save_audit.py against the item map; --verify-rom
also boots it and audits the live save area. Any error fails the run.

Link spawns at Link's House (spawn $00). Placing him at the stop entrance is
the campaign runner's entrance loader. With --verify-rom each passing stop
also gets a fixture bookmark at its entrance (stop_<id>.bookmark.json, with the
.srm as cartridge_sram); --register indexes them in the AFS session registry
(campaign_sessions.py --find "Stop D3"). Writes only --out and, with --register,
one session record.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Agents" / "scene_director"))
import srm  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))

BASE = 0x7EF000
FILE1 = 0x000

# stop id, label, beat, owner-room (z3ed group lookup), entrance dungeon id ($040C;
# D3 is $10 although z3ed groups its rooms under ID02),
# crystal bit awarded on clear (0 = none), pendant bit (0 = none), map icon,
# words in planning-map locations that mean "this stop".
STOPS = [
    ("D1", "Mushroom Grotto", "B02_D1", 0x04A, 0x0C, 0x02, 0, 0x01, ["D1 ", "Mushroom Grotto"]),
    ("D2", "Tail Palace", "B04_D2", 0x05F, 0x0A, 0x10, 0, 0x02, ["D2 ", "Tail Palace"]),
    ("D3", "Kalyxo Castle", "B05_D3", 0x056, 0x10, 0x40, 0, 0x03, ["D3 ", "Kalyxo Castle (0x"]),
    ("S1", "Shrine of Wisdom", "B06_HARBOR_S1", 0x0CA, 0x14, 0, 0x01, 0x03, ["S1 ", "Shrine of Wisdom"]),
    ("D4", "Zora Temple", "B07_D4", 0x028, 0x16, 0x20, 0, 0x04, ["D4 ", "Zora Temple"]),
    ("D5", "Glacia Estate", "B08_MID_EXPLORE", 0x0DB, 0x12, 0x04, 0, 0x05, ["D5 ", "Glacia Estate"]),
    ("S2", "Shrine of Power", "B09_S2_D6", 0x084, 0x06, 0, 0x02, 0x06, ["S2 ", "Shrine of Power"]),
    ("D6", "Goron Mines", "B09_S2_D6", 0x098, 0x0E, 0x01, 0, 0x06, ["D6 ", "Goron Mines"]),
    ("D7", "Dread Galleon", "B10_D7", 0x0D6, 0x18, 0x08, 0, 0x07, ["D7 ", "Dread Galleon"]),
    ("S3", "Shrine of Courage", "B11_GARRISON_S3", 0x053, 0x00, 0, 0x04, 0x08, ["S3 ", "Shrine of Courage"]),
    ("D8", "Aether Spire", "B12_SKY_D8", 0x096, 0x04, 0x80, 0, 0x08, ["D8 ", "Aether Spire"]),
    ("FORT", "Fortress of Secrets", "B13_FORTRESS_FINALE", 0x00C, 0x1A, 0, 0, 0x08, ["Fortress of Secrets"]),
]

HEARTS = {"D1": 3, "D2": 4, "D3": 5, "S1": 6, "D4": 6, "D5": 7, "S2": 8,
          "D6": 9, "D7": 10, "S3": 11, "D8": 12, "FORT": 13}

INCLUDED_KINDS = {"required", "song", "bottle", "magic"}
ITEM_RANGE = range(0x7EF340, 0x7EF360)   # equipment/inventory bytes cleared then re-granted
SONG_KINDS = {"song"}

GAME_STATE, MAP_ICON, SPAWN = 0x7EF3C5, 0x7EF3C7, 0x7EF3C8
CRYSTALS, PENDANTS = 0x7EF37A, 0x7EF374
MAX_HP, HP, MAGIC = 0x7EF36C, 0x7EF36D, 0x7EF36E
BOMBS, ARROWS, RUPEES, RUPEES_SHOWN = 0x7EF343, 0x7EF377, 0x7EF360, 0x7EF362
FLUTE = 0x7EF34C
SONG_BITS, SONG_ACTIVE = 0x7EF3B1, 0x80
# Receipt $4B also ORs the dash bit into AbilityFlags ($09:8654); the other ability bits stay as in the base.
ABILITY, ABILITY_DASH = 0x7EF379, 0x04
CUR_KEYS, KEYS_BASE = 0x7EF36F, 0x7EF37C
COMPASS, BIGKEY, DMAP = 0x7EF364, 0x7EF366, 0x7EF368
D7_STOP_INDEX = 8  # GameState 3 (Farore rescued) after D7
SAVED_WORLD = 0x7EF3CA
WORLD_VALUES = {"light": 0x00, "dark": 0x40}


def parse_grants(entry: dict) -> list[tuple[int, int, str]]:
    """(address, value, mode) from a tracker 'sram' field; mode 'set' or 'or'."""
    raw = (entry.get("sram") or "").strip()
    out: list[tuple[int, int, str]] = []
    special = {
        "fighter_gear": [(0x7EF359, 1, "set"), (0x7EF35A, 1, "set")],
        # game keeps it in the bow slot; SlingshotBowFlags $7EF3C3 bit $01 = slingshot, $02 = Full Bow
        "slingshot": [(0x7EF340, 1, "set"), (0x7EF3C3, 0x01, "or")],
        "ocarina_epona": [(FLUTE, 1, "set"), (SONG_BITS, 0x20, "or")],
        "boots": [(0x7EF355, 1, "set"), (ABILITY, ABILITY_DASH, "or")],
    }
    if entry["id"] in special:
        return special[entry["id"]]
    if entry.get("kind") in SONG_KINDS and re.fullmatch(r"\$[0-9A-Fa-f]{6}", raw):
        return []  # song with no SongBits bit recorded yet; counted into the Flute byte only
    m = re.fullmatch(r"\$([0-9A-Fa-f]{6})\s*=\s*(\$[0-9A-Fa-f]+|\d+)", raw)
    if m:
        v = m.group(2)
        val = int(v[1:], 16) if v.startswith("$") else int(v)
        return [(int(m.group(1), 16), val, "set")]
    m = re.fullmatch(r"\$([0-9A-Fa-f]{6})\s+\$([0-9A-Fa-f]{2})", raw)
    if m:
        return [(int(m.group(1), 16), int(m.group(2), 16), "or")]
    m = re.fullmatch(r"\$([0-9A-Fa-f]{6})(?:/\$[0-9A-Fa-f]+)?", raw)
    if m:
        return [(int(m.group(1), 16), 1, "set")]
    return out


def earned_entries(tracker: dict, stop_index: int) -> list[dict]:
    beats = [b["id"] for b in tracker["beats"]]
    _, _, beat, *_ = STOPS[stop_index]
    pos = beats.index(beat)
    # stops in the same beat at or after this one
    blocked = [w for s in STOPS[stop_index:] if s[2] == beat for w in s[8]]
    later_beat_stop_words = [w for s in STOPS if beats.index(s[2]) > pos for w in s[8]]
    out = []
    for e in tracker["entries"]:
        if e.get("kind") not in INCLUDED_KINDS and e["id"] != "titans_mitt":
            continue
        if e["id"] == "titans_mitt" and stop_index <= 7:
            continue
        epos = beats.index(e["beat"])
        loc = e.get("location") or ""
        if e["id"] == "titans_mitt" and stop_index > 7:
            out.append(e)  # optional, but the base save's Eon Goron gift flag grants it on load after D6
            continue
        if epos < pos:
            out.append(e)
        elif epos == pos and not any(w in loc for w in blocked + later_beat_stop_words):
            out.append(e)
    return out


def owner_rooms(keys_json: dict) -> dict[int, list[int]]:
    """room -> all rooms in its z3ed key-balance group."""
    groups = {}
    for d in keys_json["Dungeon Key Balance"]["dungeons"]:
        if d.get("interior"):
            continue
        rooms = [int(r, 16) for r in d["rooms"]]
        for r in rooms:
            groups[r] = rooms
    return groups


def build_stop(base_block: bytes, tracker: dict, stop_index: int, groups: dict[int, list[int]],
               *, world: str = "preserve") -> tuple[bytes, dict]:
    if world not in ("preserve", *WORLD_VALUES):
        raise ValueError(f"Unknown fixture world: {world}")
    sid, label, beat, anchor, dungeon, _, _, icon, _ = STOPS[stop_index]
    b = bytearray(base_block)

    def put(addr: int, val: int) -> None:
        b[addr - BASE] = val & 0xFF

    def get(addr: int) -> int:
        return b[addr - BASE]

    every_addr = {a for e in tracker["entries"] for a, _, _ in parse_grants(e)}
    for a in ITEM_RANGE:
        put(a, 0)
    for a, _, mode in ((a, v, m) for e in tracker["entries"] for a, v, m in parse_grants(e)):
        if a not in ITEM_RANGE and mode == "set":
            put(a, 0)
    or_addrs = {a for e in tracker["entries"] for a, _, m in parse_grants(e) if m == "or"}
    for a in or_addrs:
        put(a, get(a) & ~ABILITY_DASH if a == ABILITY else 0)

    earned = earned_entries(tracker, stop_index)
    granted = []
    for e in earned:
        for a, v, mode in parse_grants(e):
            if mode == "or":
                put(a, get(a) | v)
            elif a in range(0x7EF35C, 0x7EF360):  # bottles: keep base contents if any, else empty
                put(a, base_block[a - BASE] or 2)
            else:
                put(a, max(get(a), v))
        granted.append(e["id"])
    songs = sum(1 for e in earned if e.get("kind") == "song" and e["id"] != "ocarina_epona")
    if get(FLUTE):
        put(FLUTE, min(7, 1 + songs))
    if get(SONG_BITS) & 0x7F:
        put(SONG_BITS, get(SONG_BITS) | SONG_ACTIVE)
    beats = [x["id"] for x in tracker["beats"]]
    pos = beats.index(beat)
    for rule in tracker.get("flags") or []:
        m = re.fullmatch(r"\$([0-9A-Fa-f]{6})\s+\$([0-9A-Fa-f]{2})", rule["sram"].strip())
        addr, mask = int(m.group(1), 16), int(m.group(2), 16)
        if rule.get("beat") and beats.index(rule["beat"]) < pos:
            put(addr, get(addr) | mask)
        elif rule.get("beat") and beats.index(rule["beat"]) > pos:
            put(addr, get(addr) & ~mask)
        if rule.get("clear_through") and pos <= beats.index(rule["clear_through"]):
            put(addr, get(addr) & ~mask)

    cleared = STOPS[:stop_index]
    put(CRYSTALS, sum(s[5] for s in cleared))
    put(PENDANTS, sum(s[6] for s in cleared))
    put(GAME_STATE, 3 if stop_index > D7_STOP_INDEX else 2)
    put(MAP_ICON, icon)
    put(SPAWN, 0)
    hearts = HEARTS[sid]
    put(MAX_HP, hearts * 8)
    put(HP, hearts * 8)
    put(MAGIC, 0x80)
    put(BOMBS, 10 if stop_index < 3 else 20)
    put(ARROWS, 30 if get(0x7EF340) else 0)
    if get(0x7EF340) in (1, 3) and get(ARROWS):
        put(0x7EF340, get(0x7EF340) + 1)  # game shows the "with arrows" tier on load
    b[RUPEES - BASE:RUPEES - BASE + 2] = (150).to_bytes(2, "little")
    b[RUPEES_SHOWN - BASE:RUPEES_SHOWN - BASE + 2] = (150).to_bytes(2, "little")

    rooms = groups.get(anchor, [anchor])
    for r in rooms:
        b[2 * r:2 * r + 2] = b"\0\0"
    put(CUR_KEYS, 0)
    for d in {s[4] for s in STOPS[stop_index:]}:   # every dungeon not yet cleared
        put(KEYS_BASE + d // 2, 0)
        bit = 0x8000 >> (d // 2)
        for addr in (COMPASS, BIGKEY, DMAP):
            word = int.from_bytes(b[addr - BASE:addr - BASE + 2], "little") & ~bit
            b[addr - BASE:addr - BASE + 2] = word.to_bytes(2, "little")

    base_world = base_block[SAVED_WORLD - BASE]
    put(SAVED_WORLD, WORLD_VALUES.get(world, base_world))
    b[0x4FE:0x500] = b"\0\0"
    b[0x4FE:0x500] = ((0x5A5A - srm.word_sum(b)) & 0xFFFF).to_bytes(2, "little")
    assert srm.word_sum(b) == 0x5A5A
    info = {
        "stop": sid, "label": label, "beat": beat, "anchor_room": f"0x{anchor:03X}",
        "dungeon_id": f"0x{dungeon:02X}", "hearts": hearts, "granted": granted,
        "crystals": f"0x{get(CRYSTALS):02X}", "pendants": f"0x{get(PENDANTS):02X}",
        "game_state": get(GAME_STATE), "reset_rooms": [f"0x{r:03X}" for r in rooms],
        "world": {"requested": world, "address": "0x7EF3CA", "base": base_world,
                  "expected": get(SAVED_WORLD), "actual": get(SAVED_WORLD)},
    }
    return bytes(b), info


def audit_world(world: dict, actual: int) -> dict:
    """An explicit fixture world must survive boot and entrance loading."""
    return {**world, "actual": actual, "ok": actual == world["expected"]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    base = ap.add_mutually_exclusive_group(required=True)
    base.add_argument("--base", type=Path, help="8 KiB SRM; file 1 is the structural base")
    base.add_argument("--base-bookmark", type=Path,
                      help="natural LakeSnes bookmark.json; its save area is the base (preferred)")
    ap.add_argument("--atlas", type=Path, required=True, help="planning_board/atlas.json")
    ap.add_argument("--keys-json", type=Path, required=True, help="z3ed dungeon-key-balance JSON for the target ROM")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--stop", action="append", help="Only these stop ids (default all)")
    ap.add_argument("--world", choices=("preserve", "light", "dark"), default="preserve",
                    help="Fixture SavedWorld: preserve the base (default), light=$00, dark/Abyss=$40; not earned travel")
    ap.add_argument("--verify-rom", type=Path, help="Boot each save on this ROM in LakeSnes and check it")
    ap.add_argument("--register", metavar="OWNER",
                    help="With --verify-rom: index the passing stop bookmarks in the AFS session registry")
    args = ap.parse_args(argv)
    if args.register and not args.verify_rom:
        ap.error("--register needs --verify-rom")

    import save_audit
    base_info: dict = {}
    if args.base_bookmark:
        live, base_info = save_audit.block_from_bookmark(args.base_bookmark)
        if base_info.get("provenance") != "natural":
            ap.error(f"base bookmark provenance is {base_info.get('provenance')}, not natural")
        block = bytearray(live)
        block[0x4FE:0x500] = b"\0\0"
        block[0x4FE:0x500] = ((0x5A5A - srm.word_sum(block)) & 0xFFFF).to_bytes(2, "little")
        block = bytes(block)
        data = bytes(srm.SRM_SIZE)
    else:
        data = args.base.read_bytes()
        if len(data) != srm.SRM_SIZE:
            ap.error("base must be an 8192-byte SRM")
        block = data[FILE1:FILE1 + srm.BLOCK_SIZE]
        base_info = {"srm": str(args.base), "provenance": "unknown (SRM file)"}
    if srm.word_sum(block) != 0x5A5A:
        ap.error("base file 1 checksum is invalid")
    tracker = json.loads(args.atlas.read_text())["tracker"]
    groups = owner_rooms(json.loads(args.keys_json.read_text()))
    args.out.mkdir(parents=True, exist_ok=True)

    manifest = {
        "base": base_info, "base_block_sha256": hashlib.sha256(block).hexdigest(),
        "atlas": str(args.atlas), "atlas_updated": tracker.get("updated"),
        "atlas_sha256": hashlib.sha256(args.atlas.read_bytes()).hexdigest(),
        "keys_json": str(args.keys_json), "keys_json_sha256": hashlib.sha256(args.keys_json.read_bytes()).hexdigest(),
        "spawn": "Link's House ($00); place at the stop with the entrance loader",
        "stops": [],
    }
    if args.verify_rom:
        manifest["rom_sha256"] = hashlib.sha256(args.verify_rom.read_bytes()).hexdigest()
    for i, stop in enumerate(STOPS):
        if args.stop and stop[0] not in args.stop:
            continue
        new_block, info = build_stop(block, tracker, i, groups, world=args.world)
        report = save_audit.audit(new_block, tracker, stop[0])
        world_report = audit_world(info["world"], new_block[SAVED_WORLD - BASE])
        info["audit"] = {"ok": report["ok"] and world_report["ok"], "errors": report["errors"],
                         "warnings": report["warnings"], "world": world_report}
        img = bytearray(srm.SRM_SIZE)          # file 1 only; files 2-3 empty
        img[0:srm.BLOCK_SIZE] = new_block
        img[srm.BACKUP_OFFSET:srm.BACKUP_OFFSET + srm.BLOCK_SIZE] = new_block
        img[0x1FE0:0x2000] = data[0x1FE0:0x2000]  # keep any trailer the base carries
        path = args.out / f"stop_{stop[0].lower()}.srm"
        path.write_bytes(bytes(img))
        info["file"] = path.name
        info["sha256"] = hashlib.sha256(img).hexdigest()
        manifest["stops"].append(info)
    failed = 0
    for s in manifest["stops"]:
        a = s["audit"]
        print(f"{s['stop']:5} hearts={s['hearts']:2} crystals={s['crystals']} pendants={s['pendants']} "
              f"items={len(s['granted'])} reset_rooms={len(s['reset_rooms'])} "
              f"world={s['world']['requested']}(${s['world']['actual']:02X}) "
              f"audit={'PASS' if a['ok'] else 'FAIL'} ({len(a['errors'])} errors, {len(a['warnings'])} warnings)")
        for e in a["errors"]:
            print(f"      error {e['field']} {e['addr']} expected {e['expected']}, got {e['actual']}: {e['why']}")
        failed += not a["ok"]
    if args.verify_rom:
        manifest["verify"] = verify(args.verify_rom, args.out, manifest["stops"], tracker, manifest["atlas_sha256"])
        for v in manifest["verify"]["stops"]:
            print(f"verify {v['stop']:5} {'PASS' if v['ok'] else 'FAIL'} room={v.get('room')} "
                  f"hearts={v.get('max_hearts')} live_audit={v.get('live_audit_ok')} {v.get('error', '')}")
            failed += not v["ok"]
        if args.register:
            manifest["session"] = register(args.out, manifest, args.register)
            print(f"registered bookmarks in session {manifest['session']}")
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return 1 if failed else 0


# Entrance used to place Link at each stop (dungeon entrance table index).
ENTRANCES = {"D1": 0x26, "D2": 0x15, "D3": 0x28, "S1": 0x81, "D4": 0x25, "D5": 0x34,
             "S2": 0x09, "D6": 0x27, "D7": 0x35, "S3": 0x0C, "D8": 0x29, "FORT": 0x37}
EXPECTED_ROOM = {"D1": 0x04A, "D2": 0x05F, "D3": 0x056, "S1": 0x0CA, "D4": 0x028, "D5": 0x0DB,
                 "S2": 0x084, "D6": 0x098, "D7": 0x0D6, "S3": 0x053, "D8": 0x090, "FORT": 0x00C}


def _artifact(path: Path, **extra) -> dict:
    data = path.read_bytes()
    return {"path": str(path.resolve()), "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), **extra}


def write_bookmark(out: Path, stop: dict, rom_path: Path, rom_sha: str, state: bytes, shot: Path,
                   report: dict, atlas_sha: str | None) -> str:
    """Save the stop entrance as an oracle.playtest-bookmark.v1 fixture bookmark.
    cartridge_sram is the built .srm, so Mesen jobs (farm --bookmark) can use it too."""
    sid = stop["stop"].lower()
    state_path = out / f"stop_{sid}.lssf"
    state_path.write_bytes(state)
    label = next(s[1] for s in STOPS if s[0] == stop["stop"])
    manifest = {
        "schema": "oracle.playtest-bookmark.v1", "name": f"Stop {stop['stop']} {label} entrance",
        "provenance": "fixture", "engine": "LakeSnes", "built_by": "Scripts/QA/stop_saves.py",
        "rom": {"source": str(rom_path.resolve()), "sha256": rom_sha},
        "state": _artifact(state_path, format="LakeSnes LSSF"),
        "screenshot": _artifact(shot), "location": label,
        "scene": {"indoors": 1, "room": EXPECTED_ROOM[stop["stop"]], "module": 0x07},
        "world": stop["world"],
        "cartridge_sram": _artifact(out / stop["file"], file=1),
        "audit": {"stop": stop["stop"], "ok": report["ok"], "atlas_sha256": atlas_sha,
                  "errors": len(report["errors"]), "warnings": [w["why"] for w in report["warnings"]]},
    }
    path = out / f"stop_{sid}.bookmark.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n")
    return path.name


def register(out: Path, manifest: dict, owner: str) -> str:
    """Index every stop bookmark in one native session record, so campaign_sessions --find lists them."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Agents"))
    import os
    import session_records as sr
    sid = sr.new_session_id(owner, "stop saves")
    sr.start(sid, owner=owner, purpose=f"stop saves for ROM {manifest['rom_sha256'][:8]}", lane="lakesnes",
             run_dir=out, deadline=0, pid=os.getpid())
    for v in manifest["verify"]["stops"]:
        if v.get("bookmark"):
            stop = next(s for s in STOPS if s[0] == v["stop"])
            sr.add_bookmark(sid, f"Stop {stop[0]} {stop[1]} entrance", "fixture", out / v["bookmark"])
    sr.set_state(sid, "done")
    return sid


def verify(rom_path: Path, out: Path, stops: list[dict], tracker: dict, tracker_sha: str | None = None) -> dict:
    """Boot each save in LakeSnes, load file 1, audit the live save area against
    the item map, then enter the stop and save a fixture bookmark there."""
    import lakesnes_gauntlet as g  # Scripts/QA
    import save_audit

    rom = rom_path.read_bytes()
    result = {"rom": str(rom_path), "rom_sha256": hashlib.sha256(rom).hexdigest(), "stops": []}
    rt = g.LakeSnesRuntime(rom)
    try:
        for s in stops:
            row = {"stop": s["stop"], "ok": False}
            try:
                img = (out / s["file"]).read_bytes()
                if not rt.load_sram(img):
                    raise RuntimeError(
                        f"emulator rejected stop save {s['file']} "
                        f"(load_sram returned False, size={len(img)})"
                    )
                probe = rt.boot_to_playable(slot=1, use_cache=False, seed_sram=False)
                row["boot_module"] = probe.get("module")
                live = save_audit.audit(rt.read_wram_block(BASE, 0x500), tracker, s["stop"], checksum=False)
                row["live_audit_ok"] = live["ok"]
                row["live_audit_errors"] = live["errors"]
                row["boot_world"] = audit_world(s["world"], rt.u8(SAVED_WORLD))
                row["max_hearts"] = rt.u8(MAX_HP) // 8
                rt.enter_entrance(ENTRANCES[s["stop"]], EXPECTED_ROOM[s["stop"]])
                row["room"] = f"0x{rt.u16(g.WRAM_ROOM):03X}"
                row["module"] = rt.u8(g.WRAM_MODULE)
                row["entrance_world"] = audit_world(s["world"], rt.u8(SAVED_WORLD))
                shot = out / f"stop_{s['stop'].lower()}_entry.png"
                rt.save_screenshot(shot)
                row["screenshot"] = shot.name
                row["ok"] = (row["live_audit_ok"] and row["boot_world"]["ok"]
                             and row["entrance_world"]["ok"] and row["max_hearts"] == s["hearts"]
                             and rt.u16(g.WRAM_ROOM) == EXPECTED_ROOM[s["stop"]] and row["module"] == 0x07)
                if row["ok"]:
                    row["bookmark"] = write_bookmark(out, s, rom_path, result["rom_sha256"], rt.save_state(),
                                                     shot, live, tracker_sha)
            except Exception as exc:  # report and continue with the next stop
                row["error"] = f"{type(exc).__name__}: {exc}"[:300]
            result["stops"].append(row)
    finally:
        rt.close()
    return result


if __name__ == "__main__":
    sys.exit(main())
