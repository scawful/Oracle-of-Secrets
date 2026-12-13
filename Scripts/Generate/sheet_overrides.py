#!/usr/bin/env python3
"""Build source-owned 3bpp sprite sheets without writing a ROM.

Ported from the 2026-10-16 AFS sheet-pipeline prototype. The first contract owns
only bank $40's audited tail. Legacy sprite sheets $0C..$66 retain their
base-sheet SHA256 guard. Schema 2 can additionally describe source-authored
compressed 3bpp globals $DF..$FE, pinned by decoded artwork SHA256 instead of
an imaginary legacy pointer. Globals pack into bank $47, then the bank $44
reservation. Additional streams can grow down from the end of the source-owned
bank $40 tail, whose legacy overrides grow up from $40:D000. Further whole
streams fit above the menu icon reservation at $43:A000-$43:DFFF.
A new global may carry an optional "flag" (an !ENABLE_* define). Flagged streams
pack after every unflagged stream and assemble only when the flag is set, so the
flag-off layout and pointers stay byte-identical. A flagged entry may repeat an
unflagged global id; its pointer then replaces the unflagged one under the flag.
Generated files are tracked; build_rom.sh checks them before replacing output.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

import lz2
import sheet_codec
from sheet_table import N, decomp, pc, ptr

START, CAPACITY = 0x40D000, 0x3000
# New globals $DF..$FE: Bank $47 primary + Bank $44 low/mid overflow ($448000..$44DFFF; $44E000..$44FFFF is owned by Dungeons/wall_profile_selector.asm).
GLOBAL_START, GLOBAL_CAPACITY = 0x478000, 0x8000
GLOBAL_OVERFLOW_START, GLOBAL_OVERFLOW_CAPACITY = 0x448000, 0x6000
# The menu icon generator owns $43:8000-$43:9FFF directly below this range.
MENU_BANK_SPILL_START, MENU_BANK_SPILL_CAPACITY = 0x43A000, 0x4000
# Audited zero-preimage overflow gaps in Banks $69/$6A/$5D ($69B000..BFFF, $6AB400..BFFF, $6AC400..CFFF, $5DF000..FBFF).
EXTRA_SPILL_SLOTS = (
    (0x69B000, 0x1000),
    (0x6AB400, 0x0C00),
    (0x6AC400, 0x0C00),
    (0x5DF100, 0x0B00),
)
D4_FRAME_START = 0x47C000
D4_FRAME_END = 0x47D000
# Relocated global pointer arrays (Core/gfx_sheet_table.asm); the base ROM table is only read.
NEW_BANK, NEW_HIGH, NEW_LOW = 0x23FD00, 0x23FE00, 0x23FF00
# OOSG v2 per-world $DF..$FE window tables (plane-first SOA, 5 worlds x 32 slots)
# followed by the world-select block (Core/gfx_sheet_table.asm).
WINDOW_BASE = 0xDF
WINDOW_COUNT = 0x20
WORLD_COUNT = 5
DUNGEON_WORLD = 3
WORLD_NAMES = {0: 'LW', 1: 'DW', 2: 'Special', 3: 'Dungeon', 4: 'Minish'}
PLANE_STRIDE = WORLD_COUNT * WINDOW_COUNT
WINDOW_BANK = 0x5DFC00
WINDOW_HIGH, WINDOW_LOW = WINDOW_BANK + PLANE_STRIDE, WINDOW_BANK + 2 * PLANE_STRIDE
WORLD_SELECT = WINDOW_BANK + 3 * PLANE_STRIDE
MAP_COUNT, ROOM_CAPACITY = 0xC0, 32
WORLD_SELECT_MAPS = WORLD_SELECT + 2
WORLD_SELECT_ROOMS = WORLD_SELECT_MAPS + MAP_COUNT
WORLD_SELECT_END = WORLD_SELECT_ROOMS + 3 * ROOM_CAPACITY
SPEC = Path('Data/graphics/source_sprite_sheets.json')
OUTPUT = Path('Core/Generated/source_sprite_sheets')
FRAME_SOURCE = Path('Data/graphics/d4_zora/frames.asm')
FLAG = 'ENABLE_SOURCE_SPRITE_SHEETS'


def selected_sources(root):
    return SPEC, OUTPUT


def require(ok, message):
    if not ok:
        raise ValueError(message)


def number(value):
    require(type(value) in (int, str), 'expected an integer or hexadecimal string')
    return int(value, 0) if isinstance(value, str) else value


COLLISION_FIELDS = frozenset(('collision_attributes_hex', 'collision_attributes_sha256'))


def collision_attributes(entry):
    """Return an optional authenticated 64-byte source-sheet attribute payload."""
    present = COLLISION_FIELDS.intersection(entry)
    require(not present or present == COLLISION_FIELDS,
            'source collision attributes require both payload and hash')
    if not present:
        return None
    payload, digest = (entry[name] for name in
                       ('collision_attributes_hex', 'collision_attributes_sha256'))
    require(type(payload) is str and re.fullmatch('[0-9a-f]{128}', payload),
            'source collision attributes must be 64 bytes of lowercase hex')
    require(type(digest) is str and re.fullmatch('[0-9a-f]{64}', digest),
            'source collision hash must be lowercase SHA256')
    raw = bytes.fromhex(payload)
    require(hashlib.sha256(raw).hexdigest() == digest,
            'source collision attributes hash mismatch')
    return raw


def window_worlds(spec):
    """Validate the optional OOSG v2 `window_worlds` list (yaze gfx_sheet_source rules).

    Returns (maps, rooms): lists of (id, world, flag-or-None) sorted by id.
    A map reads world 0, 1, 2 or 4 (never 3, Dungeon); a room reads 0..4.
    """
    entries = spec.get('window_worlds', [])
    require(type(entries) is list, 'window_worlds must be an array')
    maps, rooms, seen = [], [], set()
    for entry in entries:
        require(type(entry) is dict, 'window_worlds entries must be objects')
        require(('map' in entry) != ('room' in entry), 'window_worlds entry needs exactly one of map, room')
        require(set(entry) <= {'map', 'room', 'world', 'flag', 'why'}, 'window_worlds entry has unknown key')
        require('world' in entry, 'window_worlds entry needs world')
        is_map = 'map' in entry
        target = number(entry['map' if is_map else 'room'])
        world = number(entry['world'])
        require(0 <= target <= (MAP_COUNT - 1 if is_map else 0xFFFE),
                f'window_worlds {"map" if is_map else "room"} 0x{target:X} is out of range')
        require(0 <= world < WORLD_COUNT, f'window_worlds world must be 0..{WORLD_COUNT-1}')
        # yaze accepts room world 3 in the spec, but the ROM block rejects it:
        # Dungeon is already every room's default.
        require(world != DUNGEON_WORLD, 'window_worlds maps read lw, dw, special or minish; rooms already default to dungeon')
        require((is_map, target) not in seen, f'window_worlds names {"map" if is_map else "room"} 0x{target:X} twice')
        seen.add((is_map, target))
        flag = entry.get('flag')
        require(flag is None or (isinstance(flag, str) and re.fullmatch('ENABLE_[A-Z0-9_]+', flag)), 'window_worlds flag must be ENABLE_*')
        require('why' not in entry or isinstance(entry['why'], str), 'window_worlds why must be a string')
        (maps if is_map else rooms).append((target, world, flag))
    require(len(rooms) <= ROOM_CAPACITY, f'window_worlds assigns more than {ROOM_CAPACITY} rooms')
    return sorted(maps), sorted(rooms)


def read_spec(path):
    spec = json.loads(Path(path).read_text())
    require(type(spec) is dict and set(spec) - {'window_worlds'} == {'schema_version', 'start', 'capacity', 'encoding', 'sheets'}, 'invalid source sheet spec keys')
    if 'window_worlds' in spec:
        require(spec['schema_version'] == 2, 'window_worlds requires source schema 2')
        window_worlds(spec)
    require(type(spec['schema_version']) is int and spec['schema_version'] in (1, 2), 'unsupported source sheet schema')
    require((number(spec['start']), number(spec['capacity'])) == (START, CAPACITY), 'only the audited $40:D000-$40:FFFF allocation is supported')
    require(spec['encoding'] in ('lz2', 'stored'), 'encoding must be lz2 or stored')
    require(type(spec['sheets']) is list and spec['sheets'], 'source sheet list must not be empty')
    seen_global = set()
    seen_window = set()
    seen_unflagged_non_world2 = set()
    for entry in spec['sheets']:
        require(type(entry) is dict, 'invalid sheet entry')
        if 'global_sheet' in entry:
            require(spec['schema_version'] == 2, 'new global sheets require source schema 2')
            require(set(entry) - {'flag'} - COLLISION_FIELDS == {'global_sheet', 'worlds', 'source', 'decoded_sha256', 'why'}, 'invalid new global sheet keys')
            collision_attributes(entry)
            require('flag' not in entry or (isinstance(entry['flag'], str) and re.fullmatch('ENABLE_[A-Z0-9_]+', entry['flag'])), 'flag must name an ENABLE_* define')
            global_id = number(entry['global_sheet'])
            require(WINDOW_BASE <= global_id <= 0xFE, 'source-authored globals must be $DF-$FE; $FF is the default sentinel')
            worlds = entry['worlds']
            require(type(worlds) is list and worlds and all(type(w) is int and 0 <= w < WORLD_COUNT for w in worlds) and len(set(worlds)) == len(worlds),
                    f'global ${global_id:02X}: worlds must be a non-empty list of unique world IDs 0..{WORLD_COUNT-1}')
            require(isinstance(entry['decoded_sha256'], str) and re.fullmatch('[0-9a-f]{64}', entry['decoded_sha256']), 'decoded_sha256 must be a full lowercase SHA256')
            flag_key = entry.get('flag')
            if flag_key is None:
                if 2 in worlds:
                    require(
                        global_id not in seen_unflagged_non_world2,
                        f'global ${global_id:02X}: unflagged world-2 entry must precede non-world-2 entries to match z3ed native provenance',
                    )
                else:
                    seen_unflagged_non_world2.add(global_id)
            for w in worlds:
                key = (w, global_id, flag_key)
                require(key not in seen_window, f'duplicate window claim for world {w} sheet ${global_id:02X}')
                seen_window.add(key)
                require(sum(1 for ww, g, f in seen_window if ww == w and g == global_id and f) <= 1,
                        f'only one flagged variant per world {w} sheet ${global_id:02X}')
        else:
            require(set(entry) == {'sprite_sheet', 'source', 'base_sha256', 'identity', 'why'}, 'invalid sheet entry keys')
            sheet = number(entry['sprite_sheet'])
            require(0x0C <= sheet <= 0x66, 'only compressed 3bpp sprite sheets $0C-$66 are supported')
            global_id = sheet+0x73
            require(isinstance(entry['base_sha256'], str) and re.fullmatch('[0-9a-f]{64}', entry['base_sha256']), 'base_sha256 must be a full lowercase SHA256')
            require(type(entry['identity']) is bool, 'identity must be boolean')
            key = (global_id, entry.get('flag'))
            require(key not in seen_global, 'duplicate sprite sheet/global sheet'); seen_global.add(key)
        require(isinstance(entry['why'], str) and '\n' not in entry['why'] and '\r' not in entry['why'], 'why must be a single line')
        relative = Path(entry['source'])
        require(not relative.is_absolute() and '..' not in relative.parts, 'sheet source must stay inside the spec directory')
        require((Path(path).parent/relative).resolve().is_relative_to(Path(path).parent.resolve()), 'sheet source escapes through a symlink')
    return spec


def validate_reservation(root, rom):
    """Refuse an expanded base or new reachable owner that occupies our tail."""
    end = pc(START) + CAPACITY
    require(not any(rom[pc(START):end]), 'source sheet allocation is occupied in the editable base')
    global_begin, global_end = pc(GLOBAL_START), pc(GLOBAL_START)+GLOBAL_CAPACITY
    require(not any(rom[global_begin:global_end]), 'new global sheet bank $47 is occupied in the editable base')
    ovf_begin, ovf_end = pc(GLOBAL_OVERFLOW_START), pc(GLOBAL_OVERFLOW_START)+GLOBAL_OVERFLOW_CAPACITY
    require(not any(rom[ovf_begin:ovf_end]), 'new global sheet overflow bank $44 slot is occupied in the editable base')
    spill_begin = pc(MENU_BANK_SPILL_START)
    spill_end = spill_begin + MENU_BANK_SPILL_CAPACITY
    require(not any(rom[spill_begin:spill_end]), 'source sheet overflow bank $43 slot is occupied in the editable base')
    for sp_start, sp_cap in EXTRA_SPILL_SLOTS:
        sp_pc = pc(sp_start)
        require(not any(rom[sp_pc:sp_pc + sp_cap]), f'extra sheet spill slot ${sp_start:06X} is occupied in the editable base')
    world = root/'Overworld/world_map'
    require(sum((world/name).stat().st_size for name in ('LwMapTileset.bin', 'LwMapGfx.bin')) <= 0x5000, 'Light World map overlaps the source sheet allocation')
    # The map starts at $408000. Other reachable bank-40 writers need an
    # explicit allocation review, even if they happen to write zero bytes.
    from generate_hack_manifest import collect_reachable_asm_sources, ORG_BANK_RE
    wall_profile_source = (root/'Dungeons/wall_profile_selector.asm').resolve()
    # gen_wall_profiles.py streams room-only kit sheets after the selector code ($44F700..$44FFFF).
    kit_streams_source = (root/'Dungeons/Data/kits/kits.asm').resolve()
    for source in collect_reachable_asm_sources(root):
        if source.is_relative_to((root/OUTPUT).resolve()):
            continue
        for line in source.read_text().splitlines():
            match = ORG_BANK_RE.match(line.split(';', 1)[0])
            if match:
                address = int(match[1], 16) & 0x7FFFFF
                if address >> 16 == 0x43:
                    menu = (root/'Core/Generated/menu_icons/menu_icon_overrides.asm').resolve()
                    syrup = (root/'Sprites/NPCs/syrup_hut.asm').resolve()
                    require((source == menu and address == 0x438000)
                            or (source == syrup and address == 0x43E000),
                            'another reachable source owns bank $43: '+str(source))
                require(address >> 16 != 0x40 or (source == (root/'Overworld/world_map.asm').resolve() and address == 0x408000), 'another reachable source owns bank $40: '+str(source))
                require(address >> 16 != GLOBAL_START >> 16, 'another reachable source owns bank $47: '+str(source))
                require(
                    address >> 16 != GLOBAL_OVERFLOW_START >> 16
                    or (
                        source == wall_profile_source
                        and GLOBAL_OVERFLOW_START + GLOBAL_OVERFLOW_CAPACITY <= address < (GLOBAL_OVERFLOW_START & 0xFF0000) + 0x10000
                    )
                    or (source == kit_streams_source and address == 0x44F700),
                    'another reachable source owns bank $44 overflow slot: '+str(source),
                )
                for sp_start, sp_cap in EXTRA_SPILL_SLOTS:
                    require(not (sp_start <= address < sp_start + sp_cap), f'another reachable source owns extra sheet spill ${sp_start:06X}: '+str(source))
    # Check consumed stream extents, not just pointer starts, including aliases.
    for global_id in range(N):
        address = ptr(rom, global_id)
        require(address & 0x8000 and (address >> 16 & 0x7F) < 0x7E, 'invalid graphics pointer')
        begin = pc(address)
        if 115 <= global_id <= 126:
            used = 0x600
            require(begin+used <= len(rom), 'truncated stored graphics sheet')
        else:
            _, used = decomp(rom, address)
        require(not (begin < end and pc(START) < begin+used), 'base graphics stream overlaps source sheet allocation')
        require(not (begin < global_end and global_begin < begin+used), 'base graphics stream overlaps new global sheet bank $47')
        require(not (begin < ovf_end and ovf_begin < begin+used), 'base graphics stream overlaps new global sheet overflow bank $44 slot')
        require(not (begin < spill_end and spill_begin < begin+used), 'base graphics stream overlaps source sheet overflow bank $43 slot')
        for sp_start, sp_cap in EXTRA_SPILL_SLOTS:
            sp_pc = pc(sp_start)
            require(not (begin < sp_pc + sp_cap and sp_pc < begin + used), f'base graphics stream overlaps extra spill ${sp_start:06X}')


def build(spec_path, base_rom, root=None, *, rom_role="editable_base"):
    require(rom_role == 'editable_base', 'source sheet generation requires editable_base role; compiled-ROM writes are unsupported')
    spec_path = Path(spec_path)
    spec = read_spec(spec_path)
    rom = Path(base_rom).read_bytes()
    require(len(rom) >= 0x8000 and len(rom) % 0x8000 == 0, 'need an unheadered editable LoROM image')
    if root is not None:
        validate_reservation(Path(root).resolve(), rom)
    out, cursor = [], {False: START, True: GLOBAL_START}
    # The source-sheet writer owns this whole reservation. Using opposite
    # ends preserves legacy addresses, including specs with interleaved rows.
    tail_free_end = START + CAPACITY
    spill_cursor = MENU_BANK_SPILL_START
    extra_cursors = [sp_start for sp_start, _ in EXTRA_SPILL_SLOTS]
    # Flagged streams pack last so flag-off addresses never move.
    for entry in sorted(spec['sheets'], key=lambda e: 'flag' in e):
        new_global = 'global_sheet' in entry
        global_id = number(entry['global_sheet']) if new_global else number(entry['sprite_sheet'])+0x73
        sheet = global_id-0x73
        base_data = None
        if not new_global:
            pointer = ptr(rom, global_id)
            require(pointer & 0x8000 and (pointer >> 16 & 0x7F) < 0x7E, 'invalid base sheet pointer')
            base_data, _ = decomp(rom, pointer)
            require(len(base_data) == 0x600, 'base sprite sheet must decode to exactly 1536 bytes')
            digest = hashlib.sha256(base_data).hexdigest()
            require(digest == entry['base_sha256'], f'sheet ${sheet:02X}: base sheet changed ({digest}); re-export before overriding')
        source = spec_path.parent/entry['source']
        grid = sheet_codec.png_to_grid(source) if source.suffix.lower() == '.png' else sheet_codec.text_to_grid(source.read_text())
        raw = sheet_codec.grid_to_sheet(grid)
        require(len(raw) == 0x600, 'source 3bpp sheet must contain exactly 1536 bytes')
        if new_global:
            digest = hashlib.sha256(raw).hexdigest()
            require(digest == entry['decoded_sha256'], f'global ${global_id:02X}: decoded source changed ({digest})')
        else:
            require(not entry['identity'] or raw == base_data, 'identity override changes decoded sheet pixels')
        stream = lz2.stored(raw) if spec['encoding'] == 'stored' else lz2.compress(raw)
        require(lz2.decompress(stream, max_output=0x600) == (raw, len(stream)), 'compressed sheet round trip differs')
        address = cursor[new_global]
        if new_global:
            if (address >> 16) == (GLOBAL_START >> 16) and address < D4_FRAME_END and address+len(stream) > D4_FRAME_START:
                address = D4_FRAME_END
            if address >= GLOBAL_START and address + len(stream) > GLOBAL_START + GLOBAL_CAPACITY:
                address = GLOBAL_OVERFLOW_START
            bank_end = (GLOBAL_START+GLOBAL_CAPACITY if (address >> 16) == (GLOBAL_START >> 16)
                        else GLOBAL_OVERFLOW_START+GLOBAL_OVERFLOW_CAPACITY)
            if address + len(stream) > bank_end:
                if tail_free_end - len(stream) >= cursor[False]:
                    tail_free_end -= len(stream)
                    address = tail_free_end
                elif spill_cursor + len(stream) <= MENU_BANK_SPILL_START + MENU_BANK_SPILL_CAPACITY:
                    address = spill_cursor
                    spill_cursor += len(stream)
                else:
                    placed = False
                    for idx, (sp_start, sp_cap) in enumerate(EXTRA_SPILL_SLOTS):
                        if extra_cursors[idx] + len(stream) <= sp_start + sp_cap:
                            address = extra_cursors[idx]
                            extra_cursors[idx] += len(stream)
                            placed = True
                            break
                    require(placed, 'source sheet banks $47/$44, shared $40 tail, $43 spill and $69/$6A spill are full')
            else:
                cursor[True] = address + len(stream)
        else:
            require(address + len(stream) <= tail_free_end, 'source sprite sheet allocation is full')
            cursor[False] = address + len(stream)
        out.append(dict(s=sheet, g=global_id, new=new_global, worlds=list(entry['worlds']) if new_global else [], raw=raw, stream=stream, snes=address, source=entry['source'], why=entry['why'], flag=entry.get('flag')))
    return spec, out


def _world_suffix(item):
    return 'w' + ''.join(str(w) for w in sorted(item['worlds']))


def _disambiguate_keys(items):
    counts = {}
    for item in items:
        if item['new']:
            key = (item['g'], item.get('flag'))
            counts[key] = counts.get(key, 0) + 1
    return {key for key, count in counts.items() if count > 1}


def stream_name(item, *, disambiguate_worlds=False):
    name = f'g{item["g"]:02X}' if item['new'] else f'spr{item["s"]:02X}'
    if item['new'] and disambiguate_worlds:
        name = f'{name}_{_world_suffix(item)}'
    return name+'_'+item['flag'][len('ENABLE_'):].lower() if item.get('flag') else name


def global_label(item, *, disambiguate_worlds=False):
    return 'SourceGlobalSheet_'+stream_name(item, disambiguate_worlds=disambiguate_worlds)[1:]


def asm_text(items, worlds=None):
    multi_keys = _disambiguate_keys(items)
    def item_disambiguate(item):
        return item['new'] and (item['g'], item.get('flag')) in multi_keys

    seen_labels = set()
    for item in items:
        if item['new']:
            lbl = global_label(item, disambiguate_worlds=item_disambiguate(item))
            require(lbl not in seen_labels, f'duplicate generated global sheet label: {lbl}')
            seen_labels.add(lbl)

    legacy = [item for item in items if not item['new']]
    new = [item for item in items if item['new'] and not item.get('flag')]
    flagged = [item for item in items if item.get('flag')]
    lines = ['; GENERATED by Scripts/Generate/sheet_overrides.py. Do not edit.',
             '; Source-owned sprite sheets in audited bank $40 tail; global id = sprite + $73.',
             '; New globals use bank $47, the $44 reservation, the $40 tail and $43:A000-$43:DFFF.',
             '; Pointer rows are patched in the relocated arrays, so this file follows Core/gfx_sheet_table.asm.',
             'pushpc ; @org-override', 'org $40D000']
    for item in legacy:
        lines.append(f'SourceSpriteSheet_{item["s"]:02X}: incbin "sheets/{stream_name(item)}.bin"')
    lines.append('assert pc() <= $410000 || pc() == $418000, "Source sprite sheets crossed bank $40"')
    # Nothing is written to bank $47/$44 until a new global exists, so ordinary
    # builds keep their size.
    def region_key(snes_addr):
        for idx, (sp_start, sp_cap) in enumerate(EXTRA_SPILL_SLOTS):
            if sp_start <= snes_addr < sp_start + sp_cap:
                return ('extra', idx, sp_start + sp_cap)
        bank = snes_addr >> 16
        if bank == MENU_BANK_SPILL_START >> 16:
            return ('menu', bank, MENU_BANK_SPILL_START + MENU_BANK_SPILL_CAPACITY)
        if bank == (GLOBAL_OVERFLOW_START >> 16):
            return ('ovf', bank, GLOBAL_OVERFLOW_START + GLOBAL_OVERFLOW_CAPACITY)
        return ('bank', bank, (bank + 1) << 16)

    def bank_guard(snes_addr):
        kind, param, limit = region_key(snes_addr)
        bank = snes_addr >> 16
        if kind == 'extra':
            return f'assert pc() <= ${limit:06X}, "New global sheets crossed bank ${bank:02X} overflow slot"'
        if kind == 'menu':
            return f'assert pc() <= ${limit:06X}, "New global sheets crossed bank $43 overflow slot"'
        if kind == 'ovf':
            return f'assert pc() <= ${limit:06X}, "New global sheets crossed bank ${bank:02X} overflow slot"'
        return f'assert pc() <= ${limit:06X} || pc() == ${limit | 0x8000:06X}, "New global sheets crossed bank ${bank:02X}"'

    if new:
        lines.append(f'org ${new[0]["snes"]:06X}')
        address = new[0]['snes']
        cur_region = region_key(address)
        cur_anchor = address
        for item in new:
            item_region = region_key(item['snes'])
            if item_region != cur_region:
                lines.append(bank_guard(cur_anchor))
                cur_region = item_region
                cur_anchor = item['snes']
                lines.append(f'org ${item["snes"]:06X}')
                address = item['snes']
            elif item['snes'] != address:
                lines.append(f'org ${item["snes"]:06X}')
                address = item['snes']
            dis = item_disambiguate(item)
            lines.append(f'{global_label(item, disambiguate_worlds=dis)}: incbin "sheets/{stream_name(item, disambiguate_worlds=dis)}.bin"')
            address = item['snes']+len(item['stream'])
        lines.append(bank_guard(cur_anchor))
    for item in flagged:
        dis = item_disambiguate(item)
        lines += [f'if !{item["flag"]}',
                  f'  org ${item["snes"]:06X}',
                  f'{global_label(item, disambiguate_worlds=dis)}: incbin "sheets/{stream_name(item, disambiguate_worlds=dis)}.bin"',
                  f'  {bank_guard(item["snes"])}',
                  'endif']
    lines += ['if not(defined("GfxSheet_TableDone"))', '  error "sheet_overrides.asm must follow Core/gfx_sheet_table.asm"', 'endif']
    lines += [
        f'assert GfxSheet_Bank == ${NEW_BANK:06X} && GfxSheet_High == ${NEW_HIGH:06X} && GfxSheet_Low == ${NEW_LOW:06X}, "sheet_overrides.asm must follow Core/gfx_sheet_table.asm"',
        f'assert GfxSheet_WindowBank == ${WINDOW_BANK:06X} && GfxSheet_WindowHigh == ${WINDOW_HIGH:06X} && GfxSheet_WindowLow == ${WINDOW_LOW:06X}, "sheet_overrides.asm requires OOSG window tables"',
    ]
    def comment(item, world=None):
        prefix = f'[{item["flag"]}] ' if item.get('flag') else ''
        if not item['new']:
            return f'; Sprite ${item["s"]:02X}, global ${item["g"]:02X}: {prefix}{item["why"]}'
        wtag = f' [world {world}:{WORLD_NAMES[world]}]' if world is not None else ''
        return f'; Global ${item["g"]:02X}{wtag} (sprite-relative ${item["s"]:02X}): {prefix}{item["why"]}'
    def emit_row_pair(tables, offset, base, variant):
        if base is None:
            lines.append(f'if !{variant["flag"]}')
        byte = lambda i: f'  db ${((i["snes"] | 0x800000) >> shift) & 255:02X}'
        for table, shift in tables:
            lines.append(f'org ${table+offset:06X} ; @hook module=Core kind=data protected_size=1')
            if base and variant:
                lines.extend([f'if !{variant["flag"]}', byte(variant), 'else', byte(base), 'endif'])
            else:
                lines.append(byte(base or variant))
        if base is None:
            lines.append('endif')
    # Global rows (< $DF): one org per pointer byte in $23FD00..$23FFFF.
    global_order = []
    window_order = []
    for item in items:
        if not item['new']:
            if item['g'] not in global_order:
                global_order.append(item['g'])
        else:
            for w in item['worlds']:
                if (w, item['g']) not in window_order:
                    window_order.append((w, item['g']))
    for global_id in global_order:
        base = next((i for i in items if not i['new'] and i['g'] == global_id and not i.get('flag')), None)
        variant = next((i for i in items if not i['new'] and i['g'] == global_id and i.get('flag')), None)
        lines += [comment(i) for i in (base, variant) if i]
        emit_row_pair(((NEW_BANK, 16), (NEW_HIGH, 8), (NEW_LOW, 0)), global_id, base, variant)
    # Per-world window rows ($DF..$FE): index = world * 32 + (g - $DF) in $5DFC00..$5DFDDF.
    for w, global_id in window_order:
        matches = [i for i in items if i['new'] and i['g'] == global_id and w in i['worlds']]
        base = next((i for i in matches if not i.get('flag')), None)
        variant = next((i for i in matches if i.get('flag')), None)
        lines += [comment(i, world=w) for i in (base, variant) if i]
        idx = w * WINDOW_COUNT + (global_id - WINDOW_BASE)
        emit_row_pair(((WINDOW_BANK, 16), (WINDOW_HIGH, 8), (WINDOW_LOW, 0)), idx, base, variant)
    if worlds is not None:
        lines += world_select_lines(*worlds)
    return '\n'.join(lines+['pullpc', ''])


def world_select_lines(maps, rooms):
    """ASM for the spec's window_worlds over Core/gfx_sheet_table.asm's default block.

    Applied only when that file emitted the block (!GfxSheet_WorldSelectOwned);
    a staged v2 base keeps its own block. Rooms are written in id order and
    counted at assembly time, so a flag that is off drops its entry and the
    list stays sorted.
    """
    if not maps and not rooms:
        return []
    out = [f'assert GfxSheet_WorldSelect == ${WORLD_SELECT:06X} && GfxSheet_WorldSelectRooms == ${WORLD_SELECT_ROOMS:06X}, "sheet_overrides.asm requires the OOSG v2 world-select block"',
           'if !GfxSheet_WorldSelectOwned == 1']
    def guarded(flag, body):
        return ([f'if !{flag}'] + body + ['endif']) if flag else body
    for target, world, flag in maps:
        out += guarded(flag, [f'org ${WORLD_SELECT_MAPS + target:06X} : db ${world:02X} ; map ${target:02X} -> world {world} ({WORLD_NAMES[world]})'])
    if rooms:
        out += ['!GfxSheet_WorldSelectRoomCount = 0', f'org ${WORLD_SELECT_ROOMS:06X}']
        for target, world, flag in rooms:
            out += guarded(flag, [f'db ${target & 0xFF:02X}, ${target >> 8:02X}, ${world:02X} ; room ${target:03X} -> world {world} ({WORLD_NAMES[world]})',
                                  '!GfxSheet_WorldSelectRoomCount #= !GfxSheet_WorldSelectRoomCount+1'])
        out += [f'assert pc() <= ${WORLD_SELECT_END:06X}', f'org ${WORLD_SELECT + 1:06X} : db !GfxSheet_WorldSelectRoomCount']
    out += ['else', '  warn "Staged OOSG v2 base ROM keeps its world-select block; source window_worlds not applied"', 'endif']
    return out


def generated_files(items, frame_tables=None, worlds=None):
    multi_keys = _disambiguate_keys(items)
    files = {}
    for item in items:
        dis = item['new'] and (item['g'], item.get('flag')) in multi_keys
        rel = Path('sheets')/f'{stream_name(item, disambiguate_worlds=dis)}.bin'
        require(rel not in files, f'duplicate generated sheet stream filename: {rel}')
        files[rel] = item['stream']
    files[Path('sheet_overrides.asm')] = asm_text(items, worlds).encode()
    if frame_tables is not None:
        files[Path('frame_tables.asm')] = frame_tables
    return files


def write_outputs(out, files, inputs):
    """Stage all files first, publish the include last, roll back ordinary errors.

    A hard process kill can leave complete files from two generations. Build
    --check detects that mismatch before any output ROM is replaced.
    """
    destinations = [out/name for name in files]
    for path in destinations:
        require(not path.is_symlink() and (not path.exists() or path.is_file()), 'generated output must be a regular file')
        for source in inputs:
            require(path.resolve() != source.resolve() and not (path.exists() and path.samefile(source)), 'generated output aliases an input')
    staged = {}; backups = {}; changed = []
    try:
        for name, data in files.items():
            path = out/name; path.parent.mkdir(parents=True, exist_ok=True)
            existing = path.read_bytes() if path.exists() else None
            if existing == data:
                continue
            backups[path] = existing
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.'+path.name+'.', delete=False) as handle:
                staged[path] = Path(handle.name); handle.write(data); handle.flush(); os.fsync(handle.fileno())
        for path, temporary in staged.items():
            os.replace(temporary, path); changed.append(path)
    except BaseException:
        for path in reversed(changed):
            if backups[path] is None:
                path.unlink()
            else:
                with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.'+path.name+'.rollback.', delete=False) as handle:
                    temporary = Path(handle.name); handle.write(backups[path]); handle.flush(); os.fsync(handle.fileno())
                os.replace(temporary, path)
        raise
    finally:
        for temporary in staged.values():
            temporary.unlink(missing_ok=True)


def source_metadata(root, *, rom_role="build_output", spec_path=SPEC,
                    output=OUTPUT, feature_flag=FLAG):
    # This is build-output provenance/reservations, never writable source-origin
    # metadata. No development/compiled editor write contract exists here.
    require(rom_role == 'build_output', 'source metadata supports build_output provenance only; editor source origins are unsupported')
    if Path(spec_path) == SPEC and Path(output) == OUTPUT and feature_flag == FLAG:
        spec_path, output = selected_sources(root)
    spec_path = Path(spec_path)
    spec_file = Path(root)/spec_path
    spec = read_spec(spec_file)
    globals_ = list(dict.fromkeys(number(e['global_sheet']) if 'global_sheet' in e else number(e['sprite_sheet'])+0x73 for e in spec['sheets']))
    global_only = [f'0x{g:02X}' for g in globals_ if g < WINDOW_BASE]
    world_map = {str(w): [] for w in range(WORLD_COUNT)}
    for e in spec['sheets']:
        if 'global_sheet' in e:
            gid = f'0x{number(e["global_sheet"]):02X}'
            for w in e['worlds']:
                if gid not in world_map[str(w)]:
                    world_map[str(w)].append(gid)
    return dict(schema_version=1, spec=spec_path.as_posix(), spec_sha256=hashlib.sha256(spec_file.read_bytes()).hexdigest(),
                feature_flag=feature_flag, sprite_sheet_ids=[f'0x{g-0x73:02X}' for g in globals_],
                global_sheet_ids=[f'0x{g:02X}' for g in globals_],
                global_only_ids=global_only,
                world_sheet_ids=world_map,
                owned_region=dict(start='0x40D000', end='0x418000', end_exclusive=True, pc_start='0x205000', pc_end='0x208000', size=CAPACITY),
                global_region=dict(start='0x478000', end='0x480000', end_exclusive=True, pc_start='0x238000', pc_end='0x240000', size=GLOBAL_CAPACITY, global_sheet_ids='0xDF-0xFE'),
                global_overflow_region=dict(start='0x448000', end='0x44E000', end_exclusive=True, pc_start='0x220000', pc_end='0x226000', size=GLOBAL_OVERFLOW_CAPACITY, global_sheet_ids='0xDF-0xFE'),
                global_spill_region=dict(start='0x43A000', end='0x43E000', end_exclusive=True, pc_start='0x21A000', pc_end='0x21E000', size=MENU_BANK_SPILL_CAPACITY, global_sheet_ids='0xDF-0xFE'),
                # EXTRA_SPILL_SLOTS stay out of this section: yaze's strict
                # source_sprite_sheets reader rejects unknown keys, and the
                # slots are already declared through owned_banks (ASM orgs).
                window_region=dict(bank='0x5D', start=f'0x{WINDOW_BANK:06X}', end=f'0x{WORLD_SELECT_END:06X}', end_exclusive=True,
                                   pc_start=f'0x{pc(WINDOW_BANK):06X}', pc_end=f'0x{pc(WORLD_SELECT_END):06X}', size=WORLD_SELECT_END-WINDOW_BANK),
                generated_include=(Path(output)/'sheet_overrides.asm').as_posix())


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('spec', type=Path, nargs='?')
    ap.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2])
    ap.add_argument('--base-rom', type=Path, required=True)
    ap.add_argument('--out-dir', type=Path)
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--respect-flags', action='store_true')
    ap.add_argument('--rom-role', default='editable_base')
    args = ap.parse_args(); root = args.root.resolve()
    try:
        require(args.rom_role == 'editable_base', 'source sheet generation requires editable_base role; compiled-ROM writes are unsupported')
        if args.respect_flags:
            from asm_source import _load_global_defines
            enabled = _load_global_defines(root).get(FLAG, 1)
            require(enabled in (0, 1), 'source sheet feature flag is missing or invalid')
            if not enabled:
                print('Source sprite sheets disabled; no override is assembled.'); return 0
        selected_spec, selected_output = selected_sources(root)
        spec_path = args.spec or root/selected_spec
        spec, items = build(spec_path, args.base_rom, root, rom_role=args.rom_role)
        out = args.out_dir or root/selected_output
        frame_source = root/FRAME_SOURCE
        include_frames = spec_path.resolve() == (root/SPEC).resolve() and frame_source.is_file()
        files = generated_files(items, frame_source.read_bytes() if include_frames else None,
                                window_worlds(spec) if 'window_worlds' in spec else None)
        stale = [str(name) for name, data in files.items() if not (out/name).is_file() or (out/name).read_bytes() != data]
        if args.check:
            require(not stale, 'stale generated sprite sheets: '+', '.join(stale))
        else:
            write_outputs(out, files, [args.base_rom, spec_path]+([frame_source] if include_frames else [])+[spec_path.parent/e['source'] for e in spec['sheets']])
        print(json.dumps(dict(checked=args.check, sheets=[dict(sprite_sheet=f'{i["s"]:02X}', global_sheet=f'{i["g"]:02X}', bytes=len(i['stream']), decoded_sha256=hashlib.sha256(i['raw']).hexdigest()) for i in items])))
        return 0
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        print('Source sprite sheets: '+str(error), file=sys.stderr); return 1


if __name__ == '__main__':
    raise SystemExit(main())
