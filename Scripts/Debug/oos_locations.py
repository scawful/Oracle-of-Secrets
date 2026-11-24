#!/usr/bin/env python3
"""One source for Oracle of Secrets place labels, read from Data/location_registry.json.

Every label starts with the world label, so an area number alone never names a place:
    Kalyxo $23 Wayward Village
    Eon Abyss $63 Wisdom Swamp
    Lyra Sea $99
    Kalyxo room $087 Goron Mines

The module also reads Mesen2 .mss savestates offline (no emulator needed) and checks
the RAM for self-consistency (world flag vs area, Link's screen vs area, in-game module).

    python3 Scripts/Debug/oos_locations.py area 0x23
    python3 Scripts/Debug/oos_locations.py state path/to/state.mss
"""
from __future__ import annotations

import json
import struct
import sys
import zlib
from functools import lru_cache
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
REGISTRY_PATH = REPO / "Data" / "location_registry.json"

# Modules before the game loop starts (title, file select, copy, erase, name entry, load).
PRE_GAME_MODULES = {0x00, 0x01, 0x02, 0x03, 0x04, 0x05}
MODULE_NAMES = {
    0x00: "intro", 0x01: "file select", 0x02: "copy file", 0x03: "erase file",
    0x04: "name file", 0x05: "loading game", 0x06: "pre-dungeon", 0x07: "dungeon",
    0x08: "pre-overworld", 0x09: "overworld", 0x0A: "pre-overworld (special)",
    0x0B: "overworld (special)", 0x0E: "menu", 0x0F: "close spotlight",
    0x10: "open spotlight", 0x11: "falling", 0x12: "death", 0x14: "attract",
    0x15: "mirror", 0x17: "save and quit", 0x19: "triforce room", 0x1A: "credits",
}

# WRAM offsets ($7E0000 base).
RAM_MODULE = 0x10
RAM_SUBMODULE = 0x11
RAM_INDOORS = 0x1B
RAM_LINK_Y = 0x20
RAM_LINK_X = 0x22
RAM_AREA = 0x8A
RAM_ROOM = 0xA0
RAM_ENTRANCE = 0x010E
RAM_WORLDFLAG = 0x0FFF
RAM_SAVED_WORLD = 0xF3CA
RAM_GAME_STATE = 0xF3C5


def _hex(v) -> int:
    return int(v, 16) if isinstance(v, str) else int(v)


@lru_cache(maxsize=4)
def load_registry(path: str | None = None) -> dict:
    return json.loads(Path(path or REGISTRY_PATH).read_text())


def worlds(registry: dict | None = None) -> dict:
    return (registry or load_registry())["worlds"]


def world_key_for_area(area: int, registry: dict | None = None) -> str:
    for key, w in worlds(registry).items():
        if key.startswith("_"):
            continue
        if _hex(w["area_min"]) <= area <= _hex(w["area_max"]):
            return key
    raise ValueError(f"area ${area:02X} is outside every world range")


def world_label(key: str, registry: dict | None = None) -> str:
    return worlds(registry)[key]["label"]


def world_key_for_flag(worldflag: int) -> str:
    return "eon_abyss" if worldflag else "kalyxo"


def area_name(area: int, registry: dict | None = None) -> str | None:
    """Registry place name for an overworld area, or None when the registry has none."""
    reg = registry or load_registry()
    w = worlds(reg)[world_key_for_area(area, reg)]
    if w.get("registry_key"):
        return reg["overworld_areas"][w["registry_key"]].get(f"0x{area & 0x3F:02X}")
    if f"0x{area:02X}" in w.get("coastal_maps", []):
        return w.get("coastal_label")
    return None


def area_label(area: int, registry: dict | None = None) -> str:
    """'Kalyxo $23 Wayward Village'. The world comes from the area range."""
    reg = registry or load_registry()
    key = world_key_for_area(area, reg)
    name = area_name(area, reg)
    w = worlds(reg)[key]
    if name is None:
        name = "" if not w.get("registry_key") else "(unnamed)"
    if name == w["label"]:
        name = ""
    return f"{w['label']} ${area:02X}{(' ' + name) if name else ''}"


@lru_cache(maxsize=4)
def _room_index(path: str | None = None) -> dict[int, list[str]]:
    reg = load_registry(path)
    index: dict[int, list[str]] = {}
    for section in ("dungeons", "shrines", "fortress", "caves", "special"):
        for entry in reg.get(section, {}).values():
            rooms = entry.get("rooms") or []
            for rid in (rooms.keys() if isinstance(rooms, dict) else rooms):
                index.setdefault(_hex(rid), []).append(entry["name"])
    for section in ("houses", "fairy_fountains"):
        for entry in reg.get(section, {}).values():
            if entry.get("room") is not None:
                index.setdefault(_hex(entry["room"]), []).append(entry["name"])
    return index


def room_names(room: int) -> list[str]:
    """All registry names for a room. More than one name means the registry overlaps."""
    return list(dict.fromkeys(_room_index().get(room, [])))


def room_label(room: int, worldflag: int) -> str:
    """'Kalyxo room $087 Goron Mines'. Indoors, the world comes from WORLDFLAG."""
    names = " / ".join(room_names(room)) or "(unnamed)"
    return f"{world_label(world_key_for_flag(worldflag))} room ${room:03X} {names}"


# ---------------------------------------------------------------- .mss reader

def read_mss(path: str | Path) -> dict:
    """Parse a Mesen2 savestate and return the fields used for labels and checks."""
    rom_name, wram = read_mss_wram(path)

    def u8(a): return wram[a]
    def u16(a): return wram[a] | (wram[a + 1] << 8)

    return {
        "rom": rom_name,
        "module": u8(RAM_MODULE),
        "submodule": u8(RAM_SUBMODULE),
        "indoors": u8(RAM_INDOORS),
        "area": u8(RAM_AREA),
        "room": u16(RAM_ROOM),
        "worldflag": u8(RAM_WORLDFLAG),
        "saved_world": u8(RAM_SAVED_WORLD),
        "game_state": u8(RAM_GAME_STATE),
        "link_x": u16(RAM_LINK_X),
        "link_y": u16(RAM_LINK_Y),
        "entrance": u16(RAM_ENTRANCE),
    }


def read_mss_wram(path: str | Path) -> tuple[str, bytes]:
    """(ROM name, 128 KiB work RAM) from a Mesen2 savestate. WRAM offset 0 = $7E0000."""
    data = Path(path).read_bytes()
    if data[:3] != b"MSS":
        raise ValueError(f"{path}: not a Mesen2 savestate")
    off = 3
    _emu_version, fmt = struct.unpack_from("<2I", data, off)
    off += 8
    if fmt <= 3:
        off += 40
    off += 4  # console type
    _fb_size, _w, _h, _scale, frame_len = struct.unpack_from("<5I", data, off)
    off += 20 + frame_len
    (name_len,) = struct.unpack_from("<I", data, off)
    off += 4
    rom_name = data[off:off + name_len].decode(errors="replace")
    off += name_len
    compressed = data[off]
    off += 1
    if compressed == 1:
        _raw_len, comp_len = struct.unpack_from("<2I", data, off)
        off += 8
        body = zlib.decompress(data[off:off + comp_len])
    else:
        body = data[off:]
    wram = None
    i = 0
    while i < len(body):
        j = body.index(0, i)
        key = body[i:j].decode()
        (n,) = struct.unpack_from("<I", body, j + 1)
        if key == "memoryManager.workRam":
            wram = body[j + 5:j + 5 + n]
            break
        i = j + 5 + n
    if wram is None:
        raise ValueError(f"{path}: no memoryManager.workRam block")
    return rom_name, bytes(wram)


def ram_label(ram: dict) -> str | None:
    """Canonical label for a RAM snapshot; None when the game loop has not started."""
    if ram["module"] in PRE_GAME_MODULES:
        return None
    if ram["indoors"]:
        return room_label(ram["room"], ram["worldflag"])
    label = area_label(ram["area"])
    try:
        expected_flag = worlds()[world_key_for_area(ram["area"])]["worldflag"]
    except ValueError:
        return label
    if ram["worldflag"] != expected_flag:
        label += f" [WORLDFLAG {ram['worldflag']} conflicts]"
    return label


def check_ram(ram: dict) -> list[str]:
    """Return RAM self-consistency problems. Empty list = consistent."""
    problems: list[str] = []
    mod = ram["module"]
    if mod in PRE_GAME_MODULES:
        return [f"module ${mod:02X} ({MODULE_NAMES.get(mod, '?')}): not in the game loop"]
    wf = ram["worldflag"]
    if wf not in (0, 1):
        problems.append(f"WORLDFLAG $0FFF = ${wf:02X}, expected 0 or 1")
    expected_saved = 0x40 if wf else 0x00
    if ram["saved_world"] != expected_saved:
        problems.append(
            f"saved world $7EF3CA = ${ram['saved_world']:02X} but WORLDFLAG = {wf} (expected ${expected_saved:02X})")
    if ram["indoors"]:
        if mod == 0x09:
            problems.append("module $09 overworld but $1B indoors = 1")
        return problems
    if mod == 0x07:
        problems.append("module $07 dungeon but $1B indoors = 0")
    area = ram["area"]
    try:
        key = world_key_for_area(area)
    except ValueError as exc:
        return problems + [str(exc)]
    expected_flag = worlds()[key]["worldflag"]
    if wf != expected_flag:
        problems.append(
            f"area ${area:02X} is {world_label(key)} but WORLDFLAG = {wf}")
    if area < 0x80:
        local = area & 0x3F
        screen = ((ram["link_y"] >> 9) & 7) * 8 + ((ram["link_x"] >> 9) & 7)
        if screen not in (local, local + 1, local + 8, local + 9):
            problems.append(
                f"Link X/Y ${ram['link_x']:04X}/${ram['link_y']:04X} is on screen ${screen:02X},"
                f" outside area ${local:02X} (and its large-area children)")
    return problems


def _main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] == "area":
        print(area_label(_hex(argv[1])))
        return 0
    if len(argv) >= 3 and argv[0] == "room":
        print(room_label(_hex(argv[1]), _hex(argv[2])))
        return 0
    if len(argv) >= 2 and argv[0] == "state":
        rc = 0
        for p in argv[1:]:
            ram = read_mss(p)
            problems = check_ram(ram)
            print(f"{p}: {ram_label(ram) or 'not in game'}"
                  f"  [module ${ram['module']:02X} area ${ram['area']:02X} room ${ram['room']:03X}"
                  f" WORLDFLAG {ram['worldflag']} X/Y ${ram['link_x']:04X}/${ram['link_y']:04X}]")
            for prob in problems:
                print(f"  RAM: {prob}")
            rc |= bool(problems)
        return rc
    print(__doc__)
    print("usage: oos_locations.py area <id> | room <id> <worldflag> | state <file.mss>...")
    return 2


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
