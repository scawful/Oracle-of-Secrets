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
- crystals/pendants/game state/map icon from the stops already cleared.
- the stop's own rooms are reset: room flags $7EF000+2*room, dungeon keys,
  and compass/big key/map bits, so the dungeon plays fresh.

Link spawns at Link's House (spawn $00). Placing him at the stop entrance is
the campaign runner's entrance loader. Offline; writes only --out.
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
CUR_KEYS, KEYS_BASE = 0x7EF36F, 0x7EF37C
COMPASS, BIGKEY, DMAP = 0x7EF364, 0x7EF366, 0x7EF368
D7_STOP_INDEX = 8  # GameState 3 (Farore rescued) after D7


def parse_grants(entry: dict) -> list[tuple[int, int, str]]:
    """(address, value, mode) from a tracker 'sram' field; mode 'set' or 'or'."""
    raw = (entry.get("sram") or "").strip()
    out: list[tuple[int, int, str]] = []
    special = {
        "fighter_gear": [(0x7EF359, 1, "set"), (0x7EF35A, 1, "set")],
        "slingshot": [(0x7EF340, 1, "set"), (0x7EF3C3, 1, "set")],  # game keeps it in the bow slot
        "ocarina_epona": [(FLUTE, 1, "set")],
    }
    if entry["id"] in special:
        return special[entry["id"]]
    if entry.get("kind") in SONG_KINDS and "=" not in raw:
        return []  # counted into the Flute byte instead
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


def build_stop(base_block: bytes, tracker: dict, stop_index: int, groups: dict[int, list[int]]) -> tuple[bytes, dict]:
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
        put(a, 0)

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

    cleared = STOPS[:stop_index]
    put(CRYSTALS, sum(s[5] for s in cleared))
    put(PENDANTS, get(PENDANTS) | sum(s[6] for s in cleared))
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
    put(KEYS_BASE + dungeon // 2, 0)
    bit = 0x8000 >> (dungeon // 2)
    for addr in (COMPASS, BIGKEY, DMAP):
        word = int.from_bytes(b[addr - BASE:addr - BASE + 2], "little") & ~bit
        b[addr - BASE:addr - BASE + 2] = word.to_bytes(2, "little")

    b[0x4FE:0x500] = b"\0\0"
    b[0x4FE:0x500] = ((0x5A5A - srm.word_sum(b)) & 0xFFFF).to_bytes(2, "little")
    assert srm.word_sum(b) == 0x5A5A
    info = {
        "stop": sid, "label": label, "beat": beat, "anchor_room": f"0x{anchor:03X}",
        "dungeon_id": f"0x{dungeon:02X}", "hearts": hearts, "granted": granted,
        "crystals": f"0x{get(CRYSTALS):02X}", "pendants": f"0x{get(PENDANTS):02X}",
        "game_state": get(GAME_STATE), "reset_rooms": [f"0x{r:03X}" for r in rooms],
    }
    return bytes(b), info


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", type=Path, required=True, help="8 KiB SRM; file 1 is the structural base")
    ap.add_argument("--atlas", type=Path, required=True, help="planning_board/atlas.json")
    ap.add_argument("--keys-json", type=Path, required=True, help="z3ed dungeon-key-balance JSON for the target ROM")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--stop", action="append", help="Only these stop ids (default all)")
    ap.add_argument("--verify-rom", type=Path, help="Boot each save on this ROM in LakeSnes and check it")
    args = ap.parse_args(argv)

    data = args.base.read_bytes()
    if len(data) != srm.SRM_SIZE:
        ap.error("base must be an 8192-byte SRM")
    block = data[FILE1:FILE1 + srm.BLOCK_SIZE]
    if srm.word_sum(block) != 0x5A5A:
        ap.error("base file 1 checksum is invalid")
    tracker = json.loads(args.atlas.read_text())["tracker"]
    groups = owner_rooms(json.loads(args.keys_json.read_text()))
    args.out.mkdir(parents=True, exist_ok=True)

    manifest = {
        "base": str(args.base), "base_sha256": hashlib.sha256(data).hexdigest(),
        "atlas": str(args.atlas), "atlas_updated": tracker.get("updated"),
        "keys_json": str(args.keys_json), "spawn": "Link's House ($00); place at the stop with the entrance loader",
        "stops": [],
    }
    for i, stop in enumerate(STOPS):
        if args.stop and stop[0] not in args.stop:
            continue
        new_block, info = build_stop(block, tracker, i, groups)
        img = bytearray(srm.SRM_SIZE)          # file 1 only; files 2-3 empty
        img[0:srm.BLOCK_SIZE] = new_block
        img[srm.BACKUP_OFFSET:srm.BACKUP_OFFSET + srm.BLOCK_SIZE] = new_block
        img[0x1FE0:0x2000] = data[0x1FE0:0x2000]  # keep any trailer the base carries
        path = args.out / f"stop_{stop[0].lower()}.srm"
        path.write_bytes(bytes(img))
        info["file"] = path.name
        info["sha256"] = hashlib.sha256(img).hexdigest()
        manifest["stops"].append(info)
    for s in manifest["stops"]:
        print(f"{s['stop']:5} hearts={s['hearts']:2} crystals={s['crystals']} pendants={s['pendants']} "
              f"items={len(s['granted'])} reset_rooms={len(s['reset_rooms'])}")
    failed = 0
    if args.verify_rom:
        manifest["verify"] = verify(args.verify_rom, args.out, manifest["stops"])
        for v in manifest["verify"]["stops"]:
            print(f"verify {v['stop']:5} {'PASS' if v['ok'] else 'FAIL'} room={v.get('room')} "
                  f"hearts={v.get('max_hearts')} items_match={v.get('items_match')} {v.get('error', '')}")
            failed += not v["ok"]
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return 1 if failed else 0


# Entrance used to place Link at each stop (dungeon entrance table index).
ENTRANCES = {"D1": 0x26, "D2": 0x15, "D3": 0x28, "S1": 0x81, "D4": 0x25, "D5": 0x34,
             "S2": 0x09, "D6": 0x27, "D7": 0x35, "S3": 0x0C, "D8": 0x29, "FORT": 0x37}
EXPECTED_ROOM = {"D1": 0x04A, "D2": 0x05F, "D3": 0x056, "S1": 0x0CA, "D4": 0x028, "D5": 0x0DB,
                 "S2": 0x084, "D6": 0x098, "D7": 0x0D6, "S3": 0x053, "D8": 0x090, "FORT": 0x00C}


def verify(rom_path: Path, out: Path, stops: list[dict]) -> dict:
    """Boot each save in LakeSnes, load file 1, enter the stop and read back WRAM."""
    import lakesnes_gauntlet as g  # Scripts/QA

    rom = rom_path.read_bytes()
    result = {"rom": str(rom_path), "rom_sha256": hashlib.sha256(rom).hexdigest(), "stops": []}
    rt = g.LakeSnesRuntime(rom)
    try:
        for s in stops:
            row = {"stop": s["stop"], "ok": False}
            try:
                img = (out / s["file"]).read_bytes()
                rt.load_sram(img)
                probe = rt.boot_to_playable(slot=1, use_cache=False, seed_sram=False)
                row["boot_module"] = probe.get("module")
                save_items = img[0x340:0x360]
                live_items = bytes(rt.u8(0x7EF340 + i) for i in range(0x20))
                row["items_match"] = live_items == save_items
                row["max_hearts"] = rt.u8(MAX_HP) // 8
                rt.enter_entrance(ENTRANCES[s["stop"]], EXPECTED_ROOM[s["stop"]])
                row["room"] = f"0x{rt.u16(g.WRAM_ROOM):03X}"
                row["module"] = rt.u8(g.WRAM_MODULE)
                shot = out / f"stop_{s['stop'].lower()}_entry.png"
                rt.save_screenshot(shot)
                row["screenshot"] = shot.name
                row["ok"] = (row["items_match"] and row["max_hearts"] == s["hearts"]
                             and rt.u16(g.WRAM_ROOM) == EXPECTED_ROOM[s["stop"]] and row["module"] == 0x07)
            except Exception as exc:  # report and continue with the next stop
                row["error"] = f"{type(exc).__name__}: {exc}"[:300]
            result["stops"].append(row)
    finally:
        rt.close()
    return result


if __name__ == "__main__":
    sys.exit(main())
