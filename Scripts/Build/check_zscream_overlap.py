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
    # OOSR v2 room $14F. Keep its three pointer rows disjoint from the other
    # 15 rooms. The default body is above the Bank $22 header allocator limit.
    ("Dungeons/deku_village_foyer.asm", 0x117E1E, 0x117E1F),
    ("Dungeons/deku_village_foyer.asm", 0x117E4D, 0x117E4F),
    ("Dungeons/deku_village_foyer.asm", 0x117E7D, 0x117E7F),
    ("Dungeons/deku_village_foyer.asm", 0x117E80, 0x117E9F),
    # Scene-only attract cast in zero padding of the custom-ASM bank.
    # The emitting source guards every input word and its exact 8 KiB end.
    ("Dungeons/attract_royal_graphics.asm", 0x1E4000, 0x1E5FFF),
    ("Sprites/Bosses/manhandla_grotto.asm", 0x1E6000, 0x1E7FFF),
    # Opt-in debug/beta testing tools (!ENABLE_DEBUG_TOOLS = 0 by default).
    # Bounded strictly below attract_royal_graphics ($3CC000 / 0x1E4000).
    ("Util/item_cheat.asm", 0x1E262A, 0x1E2BFF),
    ("Sprites/Bosses/manhandla_grotto.asm", 0x1E2C00, 0x1E2FFF),
    ("Util/item_cheat.asm", 0x1E3000, 0x1E3FFF),
    ("Overworld/ZSCustomOverworld.asm", 0x140000, 0x147FFF),
    # Managed native Build reseals only this existing 1 KiB directory.
    # The codec, compiled-output verifier and generated end assertion bound it.
    (".cache/special_overworld_native_data.asm", 0x147000, 0x1473FF),
    ("Overworld/lost_woods.asm", 0x107000, 0x107FFF),
    # Zero-checked input between the fixed UW music upload chain and Bunny Hood.
    ("Dungeons/mirror_shield_light.asm", 0x100900, 0x1028FF),
    ("Masks/bunny_hood.asm", 0x102F20, 0x102F6F),
    ("Masks/bunny_hood.asm", 0x102F70, 0x102F8D),
    # Bounded NMI song-alias handler between OW music data and the cold loader.
    ("Overworld/great_sea_music.asm", 0x106E00, 0x106F7F),
    # generate_water_fill_table.py reserves this tail of custom collision data
    # and rejects tables that exceed it. The collision source contract excludes
    # this area from the editor's per-room collision streams.
    ("Dungeons/generated/water_fill_table.asm", 0x12F000, 0x12FFFF),
    # Relocated graphics sheet pointer arrays and their readers' helpers, at the
    # top of bank $23 (global $00..$DE) and OOSG v2 window tables, world-select
    # block and lookup in bank $5D ($5DFC00-$5DFFFF, PC 0x2EFC00-0x2EFFFF; planes
    # of $A0 rows for $DF..$FE x 5 worlds).
    # sheet_overrides.asm and menu_icon_overrides.asm rewrite rows inside the arrays.
    ("Core/gfx_sheet_table.asm", 0x11FC00, 0x11FFFF),
    ("Core/gfx_sheet_table.asm", 0x2EFC00, 0x2EFFFF),
    ("Core/Generated/source_sprite_sheets/sheet_overrides.asm", 0x11FD00, 0x11FFFF),
    *(("Core/Generated/source_sprite_sheets/sheet_overrides.asm", table + idx, table + idx)
      for table in (0x2EFC00, 0x2EFCA0, 0x2EFD40)
      for idx in range(0xA0)),
    # Source-spec window_worlds over the default world-select block.
    ("Core/Generated/source_sprite_sheets/sheet_overrides.asm", 0x2EFDE0, 0x2EFF01),
    ("Core/Generated/menu_icons/menu_icon_overrides.asm", 0x11FD00, 0x11FFFF),
    ("Core/Generated/dungeon_bg_sheets/bg_sheet_overrides.asm", 0x11FD00, 0x11FFFF),
    # Wall-profile selector kits (Dungeon world=3 window rows $F3, $F4, $FD, $FE).
    *(("Dungeons/Data/kits/kits.asm", table + 3 * 32 + (row - 0xDF), table + 3 * 32 + (row - 0xDF))
      for table in (0x2EFC00, 0x2EFCA0, 0x2EFD40)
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
    # Underworld boss-song extension chain ($208000-$2088CB): two fixed-size
    # upload blocks plus the terminator, sent after the UW chain by
    # LoadUnderworldSongsExpanded. all_music.asm asserts each block's size.
    *((source, 0x100000, 0x1008CB) for source in (
        "Music/all_music.asm",
        "Core/music_macros.asm",
        "Music/boss_sky_mother.asm",
        "Music/boss_spire_gale.asm",
        "Music/boss_shadow_duel.asm",
        "Music/boss_final_battle.asm",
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
