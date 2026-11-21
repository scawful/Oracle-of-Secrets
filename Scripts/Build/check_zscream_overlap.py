#!/usr/bin/env python3
"""Check Asar WLA emission addresses against the ZScream PC reservation map.

WLA labels also include constants and inactive data declarations. The
address-to-line section identifies emitted code/data, including unlabeled
instructions. It records starts, not byte lengths: this is not a proof that
every emitted byte is outside a reservation.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path


# Explicit allocations inside the editor's coarse reserved banks. Require the
# emitting source as well as the PC range; never exempt an entire bank for all
# Oracle code. Bounds are inclusive, in unheadered PC offsets.
OWNED_REGIONS = (
    # Scene-only attract cast in zero padding of the custom-ASM bank.
    # The emitting source guards every input word and its exact 8 KiB end.
    ("Dungeons/attract_royal_graphics.asm", 0x1E4000, 0x1E5FFF),
    # Opt-in debug/beta testing tools (!ENABLE_DEBUG_TOOLS = 0 by default).
    # Bounded strictly below attract_royal_graphics ($3CC000 / 0x1E4000).
    ("Util/item_cheat.asm", 0x1E262A, 0x1E3FFF),
    ("Overworld/ZSCustomOverworld.asm", 0x140000, 0x147FFF),
    # Managed native Build reseals only this existing 1 KiB directory.
    # The codec, compiled-output verifier and generated end assertion bound it.
    (".cache/special_overworld_native_data.asm", 0x147000, 0x1473FF),
    ("Overworld/lost_woods.asm", 0x107000, 0x107FFF),
    ("Masks/bunny_hood.asm", 0x102F20, 0x102F6F),
    ("Masks/bunny_hood.asm", 0x102F70, 0x102F8D),
    # Bounded NMI song-alias handler between OW music data and the cold loader.
    ("Overworld/great_sea_music.asm", 0x106E00, 0x106F7F),
    # generate_water_fill_table.py reserves this tail of custom collision data
    # and rejects tables that exceed it. The collision source contract excludes
    # this area from the editor's per-room collision streams.
    ("Dungeons/generated/water_fill_table.asm", 0x12E000, 0x12FFFF),
    # Relocated graphics sheet pointer arrays and their readers' helpers, at the
    # top of bank $23. sheet_overrides.asm and menu_icon_overrides.asm rewrite
    # rows inside the arrays.
    ("Core/gfx_sheet_table.asm", 0x11FC00, 0x11FFFF),
    ("Core/Generated/source_sprite_sheets/sheet_overrides.asm", 0x11FD00, 0x11FFFF),
    # The default-off D4 include replaces the standard include. Admit only
    # its inherited ordinary/Sky rows and private global rows, one byte each.
    # Sea Zora uses F6..FC only. F3/F4/FD/FE remain wall-kit owned.
    *(("Core/Generated/d4_zora_sprite_sheets/sheet_overrides.asm", table+row, table+row)
      for table in (0x11FD00, 0x11FE00, 0x11FF00)
      for row in (0x82, 0xA6, 0xAB, 0xAC, 0xB3, 0xB6, 0xBA, 0xCF, 0xD2, 0xD7, 0xDF, 0xE0, 0xE1, 0xE2,
                  0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8, 0xE9, 0xEA,
                  0xEB, 0xEC, 0xED, 0xEE, 0xEF, 0xF0, 0xF1, 0xF2, 0xF5,
                  0xF6, 0xF7, 0xF8, 0xF9, 0xFA, 0xFB, 0xFC)),  # F6 = map $22 pit sheet; F7/F8 = Abyss $63 windmill; F9 = Shrine of Power door 5; FA-FC = Lyra/Tail OW; 82 = sprite sheet $0F (D6 switch corner); A6 = $33 Deku Scrub NPCs; AB = $38 Windmill Guy; CF/D2 = $5C/$5F GBC shields
    ("Core/Generated/menu_icons/menu_icon_overrides.asm", 0x11FD00, 0x11FFFF),
    ("Core/Generated/dungeon_bg_sheets/bg_sheet_overrides.asm", 0x11FD00, 0x11FFFF),
    # Wall-profile selector kits (default on): spare global sheet rows $F3-$FE
    # ($EA is Sky room sky; $EB-$F2 and $F5 belong to the Sky port)
    # (gen_wall_profiles.py KIT_SHEETS), one byte per row in each pointer array.
    *(("Dungeons/Data/kits/kits.asm", table+row, table+row)
      for table in (0x11FD00, 0x11FE00, 0x11FF00)
      for row in range(0xF3, 0xFF) if row not in (0xF5, 0xF6, 0xF7, 0xF8, 0xF9, 0xFA, 0xFB, 0xFC)),
    # Overworld song upload chain, moved to bank $20 ($20B000-$20EFFF) by
    # Music/song_banks.asm. The ZS map lists 0x100000-0x107FFF as unused;
    # lost woods owns 0x107000+. all_music.asm asserts the chain ends by $20F000.
    *((source, 0x103000, 0x106FFF) for source in (
        "Music/song_banks.asm",
        "Music/all_music.asm",
        "Core/music_macros.asm",
        "Music/lost_woods_v2.asm",
        "Music/lost_woods_v2_aux.asm",
        "Music/deku_theme.asm",
        "Music/great_sea.asm",
        "Music/frozen_hyrule.asm",
    )),
)


REPO_ROOT = Path(__file__).resolve().parents[2]


def normalize_source_path(source: str) -> str:
    """Normalize WLA absolute source paths to repository-relative paths."""
    path = Path(source.replace("\\", "/"))
    if path.is_absolute():
        try:
            return path.resolve().relative_to(REPO_ROOT).as_posix()
        except ValueError:
            return path.as_posix()
    return path.as_posix().removeprefix("./")


def snes_to_pc(address: int) -> int | None:
    """Map LoROM/FastROM ROM addresses; omit WRAM and unmapped low halves."""
    bank, offset = address >> 16, address & 0xFFFF
    if bank in (0x7E, 0x7F):
        return None
    # $40-$6F/$C0-$EF low halves mirror their ROM high halves. Low halves
    # in other banks are RAM, hardware registers, SRAM, or unmapped.
    if offset < 0x8000 and not 0x40 <= (bank & 0x7F) <= 0x6F:
        return None
    return ((bank & 0x7F) << 15) | (offset & 0x7FFF)


def parse_zs_map(map_path: Path) -> list[dict]:
    content = map_path.read_text()
    pattern = (
        r'(0x[0-9A-Fa-f]+)\s*-\s*(0x[0-9A-Fa-f]+):'
        r'\s*\d+\s*Banks?\s*\n[ \t]+([^\n]+)'
    )
    ranges = []
    for match in re.finditer(pattern, content):
        start, end = int(match[1], 16), int(match[2], 16)
        if end < start:
            raise ValueError(f"Reversed ZScream range: {match[0]}")
        ranges.append({"start": start, "end": end, "name": match[3].strip()})
    if not ranges:
        raise ValueError(f"No reserved ranges parsed from {map_path}")
    return ranges


def parse_symbols(symbols_path: Path) -> tuple[dict, list[dict]]:
    """Read full Asar WLA symbols, failing on missing/truncated input."""
    sources, labels, mappings = {}, {}, []
    section = None
    sections = set()
    for number, raw in enumerate(symbols_path.read_text().splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("["):
            section = line
            sections.add(section)
            continue
        if section == "[source files]":
            match = re.fullmatch(r'([0-9A-Fa-f]+) [0-9A-Fa-f]+ (.+)', line)
            if match:
                sources[int(match[1], 16)] = normalize_source_path(match[2])
        elif section in ("[labels]", "[addr-to-line mapping]"):
            match = re.fullmatch(r'([0-9A-Fa-f]{2}):([0-9A-Fa-f]{4})\s+(\S+)', line)
            if match:
                address = (int(match[1], 16) << 16) | int(match[2], 16)
                pc = snes_to_pc(address)
                if section == "[labels]":
                    if pc is not None:
                        labels.setdefault(pc, []).append(match[3])
                else:
                    origin = re.fullmatch(r'([0-9A-Fa-f]+):([0-9A-Fa-f]+)', match[3])
                    if origin:
                        mappings.append({"snes": address, "pc": pc,
                                         "source_id": int(origin[1], 16),
                                         "line": int(origin[2], 16)})
                    else:
                        match = None
        else:
            continue
        if not match:
            raise ValueError(f"Malformed {section} entry at {symbols_path}:{number}")

    required = {"[labels]", "[source files]", "[addr-to-line mapping]"}
    if not required <= sections or not sources or not mappings:
        raise ValueError(f"Incomplete Asar WLA symbols: {symbols_path}")
    for item in mappings:
        try:
            item["source"] = sources[item.pop("source_id")]
        except KeyError as exc:
            raise ValueError(f"Unknown source id in {symbols_path}") from exc
    return labels, mappings


def check_overlaps(symbols_path: Path, zs_ranges: list[dict]) -> list[dict]:
    labels, mappings = parse_symbols(symbols_path)
    overlaps = []
    seen = set()
    for item in mappings:
        pc = item["pc"]
        if pc is None:
            continue
        for reserved in zs_ranges:
            if not reserved["start"] <= pc <= reserved["end"]:
                continue
            if any(source == item["source"] and start <= pc <= end
                   for source, start, end in OWNED_REGIONS):
                continue
            key = (pc, item["source"], item["line"])
            if key in seen:
                continue
            seen.add(key)
            overlaps.append({
                "label": ", ".join(labels.get(pc, ["<unlabeled emission>"])),
                "pc": f"0x{pc:06X}",
                "snes": f"0x{item['snes']:06X}",
                "source": f"{item['source']}:{item['line']}",
                "range": f"0x{reserved['start']:06X}-0x{reserved['end']:06X}",
                "system": reserved["name"],
            })
    return overlaps


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", type=Path, default=root / "Roms/oos168x.sym",
                        help="Fresh Asar WLA .sym from the build (default: Roms/oos168x.sym)")
    parser.add_argument("--map", type=Path, default=root / "Core/ZS ROM MAP.txt",
                        help="ZScream reserved PC address map")
    args = parser.parse_args()
    print(f"[*] Checking mapped emission starts in {args.symbols}...")
    try:
        overlaps = check_overlaps(args.symbols, parse_zs_map(args.map))
    except (OSError, ValueError) as exc:
        print(f"[-] Error: {exc}")
        return 1
    if overlaps:
        print(f"[!] {len(overlaps)} unowned emission addresses overlap ZScream reservations:")
        for item in overlaps[:30]:
            print(f"  {item['pc']} (SNES {item['snes']}) {item['label']} "
                  f"[{item['source']}] — {item['system']}")
        if len(overlaps) > 30:
            print(f"  ... {len(overlaps) - 30} additional addresses")
        return 1
    print("[+] No unowned mapped emission starts in ZScream reserved regions.")
    print("    Declared source allocations allowed; byte-span overlap is not checked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
