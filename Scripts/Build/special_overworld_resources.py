"""Plan terrain resources from z3ed's saved native special-overworld export.

The packing algorithm is retained from lyra_resident_graphics.py@60605572986c,
with a page-keyed terrain input replacing the old sidecar document dependency.
This module does not allocate ROM storage or activate runtime consumers.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import struct
import sys

from area_graphics_transfers import (
    physical_page_display_words, resident_characters, resident_metadata,
)
import lyra_native_loaders as native

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'Generate'))
import sheet_codec
import sheet_overrides
import sheet_table

SOURCE_SCHEMA = 'yaze.special-overworld-native-source.v1'
PLAN_SCHEMA = 'special_overworld.terrain_resources.v1'
EXPERIMENTAL_SOURCE_SCHEMA = 'yaze.special-overworld-native-source.experimental-v2'
EXPERIMENTAL_PLAN_SCHEMA = 'special_overworld.terrain_resources.experimental-v2'
PAGE_TILE16_RUNTIME_REQUIREMENTS = (
    'page_qualified_collision_source_words',
    'page_qualified_entrance_character_comparison',
    'mutable_and_fixed_tile_id_semantics_and_closure',
    'page_context_for_overlay_transition_and_refresh_readers',
)
SKY_RESIDENT_HOSTS = (0x87, 0x8C, 0x8D, 0x8E, 0x8F)
# Cloud overlay donor page. $9C is reserved for scawful's Fortress; clouds live on free $94.
SKY_CLOUD_OVERLAY = 0x94
RED_ROCK_SUMMIT_HOSTS = (0xB2, 0xBA)
RED_ROCK_SKY = 0x96
OOSV_HEADER_SNES = 0x5DE000
OOSV_MAGIC = b'OOSV'
OOSV_OVERLAY_DIR = Path(__file__).resolve().parents[2] / 'Overworld' / 'data' / 'overlays'
_OOSV_STREAM_ALIASES = {0x9D: 0x97}


def resident_overlay_context_supported(host, overlay):
    return ((host in SKY_RESIDENT_HOSTS and overlay in (SKY_CLOUD_OVERLAY, 0x9F))
            or (host in RED_ROCK_SUMMIT_HOSTS and overlay == RED_ROCK_SKY))
SKY_OVERLAY_SOURCE_FLAG = 'ENABLE_SKY_OVERLAY_SOURCE_PROFILE'
STATIC_SLOTS = tuple(range(448)) + tuple(range(480, 512))
ANIMATED_SLOTS = tuple(range(448, 480))
NATIVE_SHEET_BUFFERS = (0x7F2000, 0x7F2800, 0x7F3000, 0x7F0000,
                        0x7F0800, 0x7F1000, 0x7F1800, 0x7F3800)
UNKNOWNS = (
    'mutable_event_tile_closure', 'overlay_and_shared_bg_resources',
    'active_obj_follower_ancilla_resources', 'external_scroll_coexistence',
    'owned_allocation_and_transfer_budget', 'native_remap_palette_animation_consumers',
    'native_tint_refresh_and_departure_restore',
)

def _require(value, reason):
    if not value:
        raise ValueError('RESIDENT_GRAPHICS_' + reason)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _json_bytes(value):
    try:
        return json.dumps(value, sort_keys=True, separators=(',', ':'),
                          allow_nan=False, ensure_ascii=False).encode('utf-8')
    except (TypeError, ValueError) as error:
        raise ValueError('RESIDENT_GRAPHICS_PROVENANCE_INVALID') from error


def _digest(value):
    return type(value) is str and re.fullmatch('[0-9a-f]{64}', value) is not None


def _payload(raw, **details):
    return dict(byte_count=len(raw), payload_hex=raw.hex(), sha256=_sha(raw), **details)


def _four_bpp(pixels):
    """Encode one native-order 8x8 indexed tile, preserving index0."""
    _require(len(pixels) == 64 and all(0 <= value < 16 for value in pixels),
             'PIXEL_INDEX_INVALID')
    raw = bytearray(32)
    for y in range(8):
        for x in range(8):
            value, bit = pixels[y * 8 + x], 1 << (7 - x)
            for plane in range(4):
                if value & (1 << plane):
                    raw[(plane // 2) * 16 + y * 2 + plane % 2] |= bit
    return bytes(raw)


# Window rows that Core/gfx_sheet_table.asm GfxSheetWindowEmit always leaves
# empty for world 2 (no base pointer is kept for them).
SPECIAL_WORLD_EMPTY_WINDOW_ROWS = frozenset((0xE3, 0xF6, 0xF7, 0xF8))
SPECIAL_WORLD = 2


def _window_key(sheet, world):
    """Read key for a BG sheet seen from an OOSG v2 window world.

    World 2 (and every sheet outside the $DF-$FE window) keeps its plain ID, so
    special-world reads, records and outputs are unchanged. A page that the
    spec's `window_worlds` moves to another world reads that world's row as
    (world << 8) | sheet; an unclaimed row there is empty in the ROM.
    """
    if world == SPECIAL_WORLD or not sheet_overrides.WINDOW_BASE <= sheet <= 0xFE:
        return sheet
    return (world << 8) | sheet


class _GraphicsSources(dict):
    """World-2 window rows by sheet ID, plus other-world rows by _window_key;
    page_worlds names the window world of each tail page the spec moves."""
    page_worlds = {}


def _color_bytes(colors):
    return b''.join(b'\x00\x00\x00' if value is None else
                    b'\x01' + struct.pack('<H', value) for value in colors)


def _graphics_sources(value, graphics_root):
    """Authenticate the export's complete selected global-source binding."""
    if 'graphics_source' not in value:
        return _GraphicsSources()
    _require(graphics_root is not None, 'GRAPHICS_ROOT_REQUIRED')
    provenance = value['graphics_source']
    _require(type(provenance) is dict, 'GRAPHICS_SOURCE_INVALID')
    root = Path(graphics_root).resolve(strict=True)
    ordinary_name = 'Data/graphics/source_sprite_sheets.json'
    spec_name = provenance.get('spec')
    _require(spec_name == ordinary_name, 'GRAPHICS_SPEC_MISMATCH')
    spec_path = root / spec_name
    _require(spec_path.resolve(strict=True) == spec_path, 'GRAPHICS_SPEC_PATH_INVALID')
    _require(provenance.get('spec_sha1') == hashlib.sha1(spec_path.read_bytes()).hexdigest(),
             'GRAPHICS_SPEC_MISMATCH')
    spec = sheet_overrides.read_spec(spec_path)
    globals_ = [entry for entry in spec['sheets'] if 'global_sheet' in entry]
    names = {entry['flag'] for entry in globals_ if entry.get('flag')}
    optional_names = {'ENABLE_SOURCE_SPRITE_SHEETS'}
    defines, define_files = {}, {}
    for relative in ('Util/macros.asm', 'Config/module_flags.asm', 'Config/feature_flags.asm'):
        path = root / relative
        if not path.exists():
            continue
        _require(path.resolve(strict=True).is_relative_to(root), 'GRAPHICS_DEFINE_PATH_INVALID')
        raw = path.read_bytes()
        define_files[relative] = _sha(raw)
        for line in raw.decode('utf-8').splitlines():
            match = re.match(r'^\s*!([A-Za-z0-9_]+)(.*)$', line.split(';', 1)[0])
            if not match or match[1] not in (names | optional_names):
                continue
            rest = match[2].strip()
            _require(rest.startswith('='), 'GRAPHICS_FLAG_ASSIGNMENT_INVALID')
            literal = rest[1:].strip()
            # Match the source adapter: decimal or $hex, at most eight digits;
            # later include-file assignments replace earlier values.
            valid = re.fullmatch(r'(?:[0-9]{1,8}|\$[0-9a-fA-F]{1,8})', literal)
            defines[match[1]] = (int(literal[1:], 16) if literal.startswith('$')
                                else int(literal)) if valid else None
    _require(all(name in defines and defines[name] is not None for name in names),
             'GRAPHICS_FLAG_UNRESOLVED')
    if 'ENABLE_SOURCE_SPRITE_SHEETS' in defines:
        _require(defines['ENABLE_SOURCE_SPRITE_SHEETS'] == 1,
                 'GRAPHICS_SOURCE_FEATURE_DISABLED')
    # Two selections. `selected` mirrors Yaze's export provenance (one row per
    # ID: the first unflagged entry, replaced by the first active flagged one),
    # so it must equal the export byte for byte. `world2` is what
    # GfxSheetWindowEmit puts in the special-world window: the active flagged
    # world-2 entry, else the first unflagged world-2 entry. They differ when a
    # world-2 row shares its ID with a flagged entry of another world.
    selected, world2 = {}, {}
    for entry in globals_:
        active = not entry.get('flag') or defines[entry['flag']] != 0
        if not active:
            continue
        sheet = sheet_overrides.number(entry['global_sheet'])
        if not entry.get('flag'):
            selected.setdefault(sheet, entry)
        if 2 in entry.get('worlds', (2,)):
            if entry.get('flag'):
                world2[sheet] = entry
            else:
                world2.setdefault(sheet, entry)
    flagged_seen = set()
    for entry in globals_:
        if entry.get('flag') and defines[entry['flag']] != 0:
            sheet = sheet_overrides.number(entry['global_sheet'])
            if sheet not in flagged_seen:
                flagged_seen.add(sheet)
                selected[sheet] = entry
    def authenticate(sheet, entry):
        path = spec_path.parent / entry['source']
        # read_spec checks both lexical traversal and symlink containment.
        _require(path.suffix == '.txt', 'GRAPHICS_SOURCE_FORMAT_UNSUPPORTED')
        grid = sheet_codec.text_to_grid(path.read_text())
        raw = sheet_codec.grid_to_sheet(grid)
        _require(_sha(raw) == entry['decoded_sha256'], 'GRAPHICS_SOURCE_HASH_MISMATCH')
        flat = bytes(pixel for row in grid for pixel in row)
        row = dict(sheet_id=sheet, source=entry['source'], flag=entry.get('flag'),
                   decoded_sheet_sha256=_sha(flat))
        attributes = sheet_overrides.collision_attributes(entry)
        if attributes is not None:
            row.update({key: entry[key] for key in sheet_overrides.COLLISION_FIELDS})
        source_record = dict(spec=spec_name,
            spec_sha1=provenance['spec_sha1'], source=entry['source'],
            flag=entry.get('flag'), define_files_sha256=define_files)
        if attributes is not None:
            source_record.update({key: entry[key] for key in sheet_overrides.COLLISION_FIELDS})
        return row, (raw, grid, source_record)

    # OOSG v2: a tail page that `window_worlds` moves reads that world's rows
    # (the active flagged entry, else the first unflagged one), like world 2.
    page_worlds = {}
    for target, world, flag in sheet_overrides.window_worlds(spec)[0]:
        if 0x80 <= target < 0xC0 and (flag is None or defines.get(flag)):
            page_worlds[target] = world
    others = {}
    for world in sorted(set(page_worlds.values()) - {SPECIAL_WORLD}):
        for entry in globals_:
            if world not in entry.get('worlds', (2,)):
                continue
            if entry.get('flag') and defines[entry['flag']] == 0:
                continue
            key = _window_key(sheet_overrides.number(entry['global_sheet']), world)
            if entry.get('flag'):
                others[key] = entry
            else:
                others.setdefault(key, entry)
    expected = [authenticate(sheet, entry)[0] for sheet, entry in sorted(selected.items())]
    _require(set(provenance) == {'spec', 'spec_sha1', 'sheets'}
             and provenance.get('sheets') == expected, 'GRAPHICS_SOURCE_ROWS_MISMATCH')
    # The provenance rows above name Yaze's one row per ID. Pixels for the
    # special world (world 2) follow GfxSheetWindowEmit instead: an entry
    # scoped only to other worlds does not own the row here, so the page reads
    # the base ROM sheet (e.g. $FA/$FB stay the Dragon Ship, not Goron/Tingle).
    # A world-2 entry is bound to the export through spec_sha1 above and its
    # own decoded hash.
    result = _GraphicsSources({sheet: authenticate(sheet, entry)[1] for sheet, entry in world2.items()})
    result.update({key: authenticate(key & 0xFF, entry)[1] for key, entry in others.items()})
    result.page_worlds = page_worlds
    return result


def selected_sky_overlay_contexts(value, graphics_root):
    """Read the default-off source contract; never infer ownership from art.

    Normal Yaze Save retains the source flags and native profile. No extra
    project key or parallel source registry participates in this selection.
    The retained planner authenticates each selected saved source page again.
    """
    if graphics_root is None:
        return None
    root = Path(graphics_root).resolve(strict=True)
    enabled = 0
    for name in ('Util/macros.asm', 'Config/module_flags.asm', 'Config/feature_flags.asm'):
        path = root / name
        if not path.exists():
            continue
        _require(path.resolve(strict=True).is_relative_to(root), 'SKY_SOURCE_FLAG_PATH_INVALID')
        for line in path.read_text().splitlines():
            match = re.match(r'^\s*!' + SKY_OVERLAY_SOURCE_FLAG + r'\b(.*)$', line.split(';', 1)[0])
            if not match:
                continue
            assignment = match[1].strip()
            _require(assignment.startswith('='), 'SKY_SOURCE_FLAG_ASSIGNMENT_INVALID')
            literal = assignment[1:].strip()
            _require(re.fullmatch(r'(?:\$[0-9a-fA-F]{1,8}|[0-9]{1,8})', literal) is not None,
                     'SKY_SOURCE_FLAG_VALUE_INVALID')
            enabled = int(literal[1:], 16) if literal.startswith('$') else int(literal)
            _require(enabled in (0, 1), 'SKY_SOURCE_FLAG_VALUE_INVALID')
    if not enabled:
        return None
    _require(value.get('directory_revision') == 5 and 'graphics_source' in value,
             'SKY_SOURCE_PROFILE_BINDING_REQUIRED')
    _graphics_sources(value, root)
    pages = {page['map_id']: page for page in value['pages']}
    resident = {page for area in value['gameplay_areas'] if area['resident_required']
                for page in area['maps']}
    if not any(host in resident for host in SKY_RESIDENT_HOSTS):
        # Sky hosts ($87, $8C-$8F) have migrated off resident-atlas to native
        # v3 sheets + expanded global Tile16 + native palettes; Map $94 cloud
        # overlay renders natively without resident donor packing.
        return None
    _require(all(host in resident and host in pages
                 and pages[host]['source_profile']['subscreen_overlay'] == SKY_CLOUD_OVERLAY
                 for host in SKY_RESIDENT_HOSTS), 'SKY_SOURCE_HOST_SELECTION_MISMATCH')
    donor = pages.get(SKY_CLOUD_OVERLAY)
    _require(donor is not None and donor['source_profile']['appearance_flags'] & 2
             and [state.get('state') for state in donor.get('resolved_states', [])] == [0, 1, 2],
             'SKY_SOURCE_PROFILE_UNRESOLVED')
    return {(host, SKY_CLOUD_OVERLAY): SKY_CLOUD_OVERLAY for host in SKY_RESIDENT_HOSTS}


def _source_sheets(source, authenticated=None):
    cache, records = {}, {}
    authenticated = authenticated or {}

    def read(sheet):
        _require(type(sheet) is int and (0 <= sheet < 255 or (
            sheet >> 8 in (0, 1, 3, 4)
            and sheet_overrides.WINDOW_BASE <= sheet & 0xFF <= 0xFE)), 'SHEET_SELECTOR_INVALID')
        if sheet not in cache:
            # Another world's window row is never read from base bytes.
            _require(sheet < 0x100 or sheet in authenticated, 'WINDOW_ROW_UNCLAIMED')
            if sheet in authenticated:
                raw, grid, provenance = authenticated[sheet]
                records[sheet] = dict(sheet_id=sheet & 0xFF, source_provenance=provenance,
                    decoded_3bpp_sha256=_sha(raw),
                    decoded_indexed8_sha256=_sha(bytes(v for row in grid for v in row)))
                if sheet >= 0x100:
                    records[sheet]['window_world'] = sheet >> 8
            else:
                return read_rom(sheet)
            return cache_grid(sheet, grid)
        return cache[sheet]

    def cache_grid(sheet, grid):
        flat = bytes(value for row in grid for value in row)
        tiles = tuple(bytes(grid[t // 16 * 8 + y][t % 16 * 8 + x]
                            for y in range(8) for x in range(8)) for t in range(64))
        cache[sheet] = (flat, tiles)
        return cache[sheet]

    def read_rom(sheet):
        try:
            pointer = sheet_table.ptr(source, sheet)
            _require(pointer & 0xFFFF >= 0x8000
                     and (pointer >> 16) & 0x7F < 0x7E, 'SHEET_POINTER_INVALID')
            start = sheet_table.pc(pointer)
            if 0x73 <= sheet <= 0x7E:
                raw, consumed = source[start:start + 0x600], 0x600
            else:
                raw, consumed = sheet_table.decomp(source, pointer)
            _require(len(raw) == 0x600 and start + consumed <= len(source),
                     'SHEET_BYTES_INVALID')
            grid = sheet_codec.sheet_to_grid(raw)
        except (IndexError, ValueError) as error:
            raise ValueError(f'RESIDENT_GRAPHICS_SHEET_DECODE_FAILED: {sheet:02X}') from error
        records[sheet] = dict(sheet_id=sheet, pointer_snes=pointer,
            stream_byte_count=consumed, stream_sha256=_sha(source[start:start + consumed]),
            decoded_3bpp_sha256=_sha(raw),
            decoded_indexed8_sha256=_sha(bytes(v for row in grid for v in row)))
        return cache_grid(sheet, grid)

    return read, records


def _pack_color_sets(sets, initial_bins=(), *, freeze_prefix=0):
    """Pack BGR555 color sets into <= 6 palette rows of <= 15 colors each.

    When freeze_prefix > 0, bins[:freeze_prefix] are canonical shared rows kept
    immutable so identical tiles across areas encode to identical 4bpp bytes.
    """
    bins = [set(row) for row in initial_bins]
    assignment = {}
    if freeze_prefix > 0:
        if len(bins) > 6:
            return None, None
        remaining = []
        for colors in sets:
            hit = next((idx for idx in range(freeze_prefix) if colors <= bins[idx]), None)
            if hit is not None:
                assignment[colors] = hit
            else:
                remaining.append(colors)
        for colors in remaining:
            choices = [(len(colors - bins[idx]), idx) for idx in range(freeze_prefix, len(bins))
                       if len(bins[idx] | colors) <= 15]
            if choices:
                _, index = min(choices)
                bins[index].update(colors)
            elif len(bins) < 6 and len(colors) <= 15:
                index = len(bins)
                bins.append(set(colors))
            else:
                return None, None
            assignment[colors] = index
        return bins, assignment
    for colors in sets:
        choices = [(len(colors - existing), index) for index, existing in enumerate(bins)
                   if len(existing | colors) <= 15]
        if choices:
            _, index = min(choices)
            bins[index].update(colors)
        elif len(bins) < 6 and len(colors) <= 15:
            index = len(bins)
            bins.append(set(colors))
        else:
            return None, None
        assignment[colors] = index
    return bins, assignment


def _shared_canonical_bins(extracted):
    """Build immutable canonical palette bins from color sets shared by >=2 eligible areas."""
    eligible = [
        item for item in extracted
        if not item['own_palette'] and item['display_tiles'] is None
        and item['area']['parent_map_id'] not in (0x91, 0x99)
    ]
    if len(eligible) < 2:
        return {}
    freq = {}
    for item in eligible:
        for colors in item['sets']:
            freq[colors] = freq.get(colors, 0) + 1
    shared = sorted((c for c, count in freq.items() if count >= 2),
                    key=lambda values: (-freq[values], -len(values), tuple(sorted(values))))
    canon = []
    for colors in shared:
        choices = [(len(colors - existing), index) for index, existing in enumerate(canon)
                   if len(existing | colors) <= 15]
        if choices:
            _, index = min(choices)
            canon[index].update(colors)
        elif len(colors) <= 15:
            canon.append(set(colors))
    frozen = [frozenset(row) for row in canon]
    per_area = {}
    for item in eligible:
        used_indices = []
        seen = set()
        for colors in item['sets']:
            hit = next((idx for idx, row in enumerate(frozen) if colors <= row), None)
            if hit is not None and hit not in seen:
                seen.add(hit)
                used_indices.append(hit)
        if used_indices:
            per_area[item['area']['parent_map_id']] = [frozen[idx] for idx in sorted(used_indices)]
    return per_area


def _extract_area_demands(area, page_tiles, assets, definitions, read_sheet, conditional_tiles=None,
                          page_definitions=None, overlay_tiles=None, overlay_asset_contexts=None,
                          display_tiles=None, region_chars=None, region_metadata=None):
    demands, references, claims = {}, [], {}
    overrides = (region_metadata or {}).get('palette_overrides', {})
    display_words = (region_metadata or {}).get('display_words', {})
    animation_chars = (region_metadata or {}).get('animation_chars', {})
    base_palette = assets[area['parent_map_id'], 0]['palette']['words'][:128]
    for index, value in overrides.items():
        base_palette[index] = value
    own_palette = (tuple(area['maps']) == RED_ROCK_SUMMIT_HOSTS
                   and all(RED_ROCK_SKY in (overlay_tiles or {}).get(m, {}) for m in area['maps']))
    for map_id in area['maps']:
        tiles = set(page_tiles[map_id])
        if conditional_tiles is not None:
            tiles.update(conditional_tiles.get(map_id, ()))
        contexts = [(None, tiles)] + sorted((overlay_tiles or {}).get(map_id, {}).items())
        for overlay, context_tiles in contexts:
            source_page = (overlay_asset_contexts or {}).get((map_id, overlay), map_id)
            data = assets[source_page, 0]
            palette = list(data['palette']['words'])
            for index, value in overrides.items():
                palette[index] = value
            if own_palette:
                _require(palette[:128] == base_palette, 'RED_ROCK_RESIDENT_PALETTE_MISMATCH')
            definition_page = map_id if overlay is None else overlay
            if overlay == RED_ROCK_SKY and map_id in RED_ROCK_SUMMIT_HOSTS:
                definition_page = 0xB2
            for tile in sorted(context_tiles):
                words = native.effective_tile16_words(
                    definitions, page_definitions or {}, definition_page, tile)
                for quadrant, word in enumerate(words):
                    key = (map_id, source_page, word)
                    artwork = display_tiles['tiles'].get((map_id, tile, quadrant)) if display_tiles and overlay is None else None
                    if artwork is not None:
                        expected, display_word, frames = artwork
                        _require(word == expected, 'Fishing Village house collision words changed')
                        key += (tile, quadrant)
                        demands[key] = dict(animated=len(frames) > 1, colors=frames,
                            color_set=frozenset(c for frame in frames for c in frame if c is not None))
                    else:
                        display_word = display_words.get(tile, words)[quadrant] if overlay is None else word
                        key += (display_word,)
                    references.append((map_id, overlay, tile, quadrant, word, display_word, key))
                    if key in demands:
                        continue
                    char, bank = display_word & 1023, (display_word >> 10) & 7
                    if region_chars and (overlay is None or overlay == RED_ROCK_SKY) and char in region_chars:
                        indices = (region_chars[char],)
                        colors = tuple(tuple(None if value == 0 else palette[bank * 16 + value]
                                             for value in frame) for frame in indices)
                        demands[key] = dict(animated=False, colors=colors,
                            indices=indices if own_palette else None,
                            color_set=frozenset(value for frame in colors for value in frame if value is not None))
                        continue
                    if animation_chars and (overlay is None or overlay == RED_ROCK_SKY) and char in animation_chars:
                        indices = animation_chars[char]
                        colors = tuple(tuple(None if value == 0 else palette[bank * 16 + value]
                                             for value in frame) for frame in indices)
                        demands[key] = dict(animated=len(set(colors)) > 1, colors=colors,
                            indices=indices if own_palette else None,
                            color_set=frozenset(value for frame in colors for value in frame if value is not None))
                        continue
                    char, bank = display_word & 1023, (display_word >> 10) & 7
                    slot, index = divmod(char, 64)
                    _require(slot < 8, 'TERRAIN_OBJ_REFERENCE_UNSUPPORTED')
                    animated = 448 <= char < 480
                    if animated:
                        selector = data['animation']['sheet_id']
                        before = read_sheet(selector - 1)[1]
                        current = read_sheet(selector)[1]
                        frames = (before[index], before[32 + index], current[index])
                    else:
                        sheet = data['slots'][slot]['sheet_id']
                        frames = (bytes(64) if sheet is None else read_sheet(sheet)[1][index],)
                    high = slot in (0, 3, 4, 5) and not animated
                    # The normal loader biases every pixel in these BG sheets,
                    # including source index0: it becomes opaque palette index8.
                    # An absent slot stays transparent because no bias is applied.
                    present = animated or data['slots'][slot]['sheet_id'] is not None
                    indices = tuple(bytes(value | 8 if high and present and (value or not own_palette) else value
                                          for value in frame) for frame in frames)
                    if region_chars and (overlay is None or overlay == RED_ROCK_SKY) and char in region_chars:
                        _require(not animated, 'REGION_TRANSFER_OVERLAPS_ANIMATION')
                        indices = (region_chars[char],)
                    colors = tuple(tuple(None if value == 0 else palette[bank * 16 + value]
                                         for value in frame) for frame in indices)
                    for frame in indices:
                        for value in frame:
                            if value:
                                claims.setdefault(bank * 16 + value, set()).add(palette[bank * 16 + value])
                    demands[key] = dict(animated=animated, colors=colors,
                        indices=indices if own_palette else None,
                        color_set=frozenset(value for frame in colors for value in frame if value is not None))
    sets = sorted({row['color_set'] for row in demands.values()},
                  key=lambda values: (-len(values), tuple(sorted(values))))
    return dict(area=area, demands=demands, references=references, claims=claims,
                base_palette=base_palette, own_palette=own_palette, sets=sets,
                display_tiles=display_tiles, overlay_asset_contexts=overlay_asset_contexts)


def _finalize_area_plan(extracted, assets, *, canonical_bins=None):
    area = extracted['area']
    demands = extracted['demands']
    references = extracted['references']
    claims = extracted['claims']
    base_palette = extracted['base_palette']
    own_palette = extracted['own_palette']
    sets = extracted['sets']
    display_tiles = extracted['display_tiles']
    overlay_asset_contexts = extracted['overlay_asset_contexts']
    refused = []
    if own_palette:
        bins, assignment = [], {}
    else:
        bins = assignment = None
        if canonical_bins and not display_tiles:
            bins, assignment = _pack_color_sets(sets, canonical_bins, freeze_prefix=len(canonical_bins))
        if bins is None:
            initial = display_tiles['rows'] if display_tiles else ()
            bins, assignment = _pack_color_sets(sets, initial)
        if bins is None:
            bins, assignment = [], {}
            refused.append('TERRAIN_PALETTE_PACKING_UNKNOWN')
    if any(assets[map_id, 0]['palette']['words'][:32] != base_palette[:32]
           for map_id in area['maps']):
        refused.append('HUD_PALETTE_CONFLICT')
    result = dict(parent_map_id=area['parent_map_id'], size=area['size'], maps=list(area['maps']),
        terrain_plan_ready=False, full_residency_ready=False,
        full_residency_status='UNKNOWN_RESOURCE_CLOSURE', unknowns=list(UNKNOWNS),
        refusals=refused, palette_row_color_counts=[len(values) for values in bins],
        conflicting_original_cgram_entries=[dict(entry=index, colors=sorted(values))
            for index, values in sorted(claims.items()) if len(values) > 1],
        remaps=[], static_slots=[], static_chr=None, animation=None, palette=None, witness=None)
    if refused:
        result['status'] = 'TERRAIN_PACKING_UNQUALIFIED'
        return result
    palettes = ([base_palette[start + 1:start + 16] for start in range(32, 128, 16)]
                if own_palette else [sorted(values) for values in bins])
    if own_palette:
        result['palette_row_color_counts'] = [len(set(row)) for row in palettes]
    encoded = {}
    for key, demand in demands.items():
        if own_palette:
            bank = (key[2] >> 10) & 7
            pixels = demand['indices']
            encoded[key] = (bank, tuple(_four_bpp(frame) for frame in pixels), pixels)
            continue
        row = assignment[demand['color_set']]
        lookup = {value: index + 1 for index, value in enumerate(palettes[row])}
        pixels = tuple(bytes(0 if value is None else lookup[value] for value in frame)
                       for frame in demand['colors'])
        encoded[key] = (row + 2, tuple(_four_bpp(frame) for frame in pixels), pixels)
    static = sorted({frames[0] for key, (_, frames, _) in encoded.items() if not demands[key]['animated']})
    animated = sorted({frames for key, (_, frames, _) in encoded.items() if demands[key]['animated']})
    if len(static) > len(STATIC_SLOTS):
        refused.append('STATIC_NAMESPACE_EXHAUSTED')
    if len(animated) > len(ANIMATED_SLOTS):
        refused.append('ANIMATION_NAMESPACE_EXHAUSTED')
    result.update(static_pattern_count=len(static), animated_pattern_count=len(animated))
    if refused:
        result['status'] = 'TERRAIN_PACKING_UNQUALIFIED'
        return result
    static_ids = {pattern: STATIC_SLOTS[index] for index, pattern in enumerate(static)}
    animated_ids = {pattern: ANIMATED_SLOTS[index] for index, pattern in enumerate(animated)}
    source_colors, reconstructed = hashlib.sha256(), hashlib.sha256()
    comparisons = 0
    for map_id, overlay, tile, quadrant, word, display_word, key in references:
        source_page = (overlay_asset_contexts or {}).get((map_id, overlay), map_id)
        bank, patterns, pixels = encoded[key]
        char = animated_ids[patterns] if demands[key]['animated'] else static_ids[patterns[0]]
        target_word = (display_word & 0xE000) | (bank << 10) | char
        row = dict(map_id=map_id, tile16_id=tile, quadrant=quadrant,
                   source_word=word, target_word=target_word)
        if overlay is None:
            result['remaps'].append(row)
        else:
            row['overlay_map_id'] = overlay
            if source_page != map_id:
                row['asset_source_map_id'] = source_page
            result.setdefault('overlay_remaps', []).append(row)
        for original, frame in zip(demands[key]['colors'], pixels):
            colors = base_palette[bank * 16 + 1:bank * 16 + 16] if own_palette else palettes[bank - 2]
            restored = tuple(None if value == 0 else colors[value - 1] for value in frame)
            _require(original == restored, 'COLOR_RECONSTRUCTION_FAILED')
            source_colors.update(_color_bytes(original))
            reconstructed.update(_color_bytes(restored))
            comparisons += len(frame)
    words = list(base_palette)
    for index, colors in enumerate(palettes, 2):
        words[index * 16:index * 16 + 16] = [base_palette[index * 16], *colors,
                                            *([0] * (15 - len(colors)))]
    result.update(status='TERRAIN_ONLY_CONSTRUCTIVE_FIT', terrain_plan_ready=True,
        static_slots=list(STATIC_SLOTS[:len(static)]),
        static_chr=_payload(b''.join(static), tile_count=len(static), format='snes4bpp'),
        animation=dict(slots=list(ANIMATED_SLOTS[:len(animated)]), frame_count=3,
            frame_payloads=[_payload(b''.join(pattern[frame] for pattern in animated),
                                    tile_count=len(animated), format='snes4bpp') for frame in range(3)]),
        palette=dict(words=words, **_payload(struct.pack('<128H', *words),
                                           format='bgr555_uint16le', hypothetical_rows=list(range(2, 8)))),
        witness=dict(pixel_comparisons=comparisons, source_colors_sha256=source_colors.hexdigest(),
                     reconstructed_colors_sha256=reconstructed.hexdigest(),
                     transparency='native index0 preserved; opaque black is a distinct color'))
    return result


def _plan_area(area, page_tiles, assets, definitions, read_sheet, conditional_tiles=None,
               page_definitions=None, overlay_tiles=None, overlay_asset_contexts=None, display_tiles=None,
               region_chars=None, region_metadata=None, canonical_bins=None, _extracted=None):
    extracted = _extracted if _extracted is not None else _extract_area_demands(
        area, page_tiles, assets, definitions, read_sheet,
        conditional_tiles=conditional_tiles, page_definitions=page_definitions,
        overlay_tiles=overlay_tiles, overlay_asset_contexts=overlay_asset_contexts,
        display_tiles=display_tiles, region_chars=region_chars,
        region_metadata=region_metadata,
    )
    return _finalize_area_plan(extracted, assets, canonical_bins=canonical_bins)


def _validate_address_overrides(source, overrides):
    """Admit only Oracle's fixed Bank $45 Main/Aux/Anim palette ABIs, not relocations."""
    _require(type(overrides) is dict, 'ADDRESS_OVERRIDES_UNSUPPORTED')
    if not overrides:
        return
    # Overworld/aux_palette_extension.asm owns:
    #   Main   ($06..$15): SNES $45F400..$45F85F (PC 0x22F400, 16 x 70B)
    #   Aux    ($14..$33): SNES $45F900..$45FE3F (PC 0x22F900, 32 x 42B)
    #   Anim   ($0E..$1D): SNES $45FE40..$45FF1F (PC 0x22FE40, 16 x 14B)
    #   PalSet ($1F..$56): SNES $45FF20..$45FFFF (PC 0x22FF20, 56 x 4B)
    # These describe palette loading; sheet pointers still come from the ROM.
    aux_abi = dict(overworld_aux_palette_extension_pc=0x22F900,
                   overworld_aux_palette_extension_count=32,
                   overworld_aux_palette_extension_abi=1)
    main_abi = dict(overworld_main_palette_extension_pc=0x22F400,
                    overworld_main_palette_extension_count=16,
                    overworld_main_palette_extension_abi=1)
    anim_abi = dict(overworld_anim_palette_extension_pc=0x22FE40,
                    overworld_anim_palette_extension_count=16,
                    overworld_anim_palette_extension_abi=1)
    palset_abi = dict(overworld_palette_set_extension_pc=0x22FF20,
                      overworld_palette_set_extension_count=56,
                      overworld_palette_set_extension_abi=1)
    admitted = (
        aux_abi,
        {**aux_abi, **main_abi, **anim_abi},
        {**aux_abi, **main_abi, **anim_abi, **palset_abi},
    )
    _require(all(type(value) is int for value in overrides.values())
             and any(overrides == spec for spec in admitted),
             'ADDRESS_OVERRIDES_UNSUPPORTED')
    _require(0x22F900 + 32 * 21 * 2 <= len(source),
             'AUX_PALETTE_EXTENSION_TRUNCATED')
    if 'overworld_anim_palette_extension_pc' in overrides:
        _require(0x22FE40 + 16 * 7 * 2 <= len(source),
                 'AUX_PALETTE_EXTENSION_TRUNCATED')
    if 'overworld_palette_set_extension_pc' in overrides:
        _require(0x22FF20 + 56 * 4 <= len(source),
                 'AUX_PALETTE_EXTENSION_TRUNCATED')


def _native_source(source, exported, *, experimental_page_tile16=False):
    """Check a fresh z3ed export against its saved native ROM, without writes."""
    _require(type(source) is bytes and 0x200000 <= len(source) <= 0x400000,
             'SOURCE_INVALID')
    installed = native.read_native_directory(
        source, experimental_page_tile16=experimental_page_tile16)
    _require(installed is not None, 'NATIVE_DIRECTORY_REQUIRED')
    capacity, _, entries = installed
    revision = struct.unpack_from('<H', source, native.DIRECTORY_PC + 8)[0]
    _require(type(exported) is dict and type(exported.get('native_source')) is dict,
             'NATIVE_EXPORT_REQUIRED')
    value = exported['native_source']
    _require(exported.get('native_source_sha256') == _sha(_json_bytes(value)),
             'NATIVE_EXPORT_HASH_MISMATCH')
    schema = EXPERIMENTAL_SOURCE_SCHEMA if revision == 5 else SOURCE_SCHEMA
    _require(value.get('schema') == schema
             and value.get('resolution_scope') == 'resident_gameplay_areas'
             and value.get('source_rom_sha256') == _sha(source)
             and value.get('source_byte_count') == len(source)
             and value.get('directory_revision') == revision
             and value.get('materialized_map_count') == capacity
             and value.get('first_special_map') == 128
             and value.get('special_map_count') == capacity - 128
             and value.get('directory_sha256') == _sha(source[
                 native.DIRECTORY_PC:native.DIRECTORY_PC + native.DIRECTORY_SIZE]),
             'NATIVE_EXPORT_SOURCE_MISMATCH')
    # Palette-only ABI metadata does not relocate the ROM's sheet pointers.
    _validate_address_overrides(source, value.get('rom_address_overrides'))
    address, count = entries[400]
    definitions = source[native.pc(address):native.pc(address) + count * 8]
    _require(value.get('tile16_dictionary') == dict(snes_address=address,
        pc_address=native.pc(address), count=count, stride=8, sha256=_sha(definitions)),
        'DEFINITION_HASH_MISMATCH')
    w2 = native.read_oost_world2_table(source)
    if w2 is not None:
        expected_w2 = dict(
            snes_address=w2['snes_address'],
            pc_address=w2['pc_address'],
            split_16k=w2['split_16k'],
            count=w2['count'],
            stride=w2['stride'],
            sha256=_sha(w2['bytes']),
        )
        if w2['split_16k']:
            expected_w2['hi_snes_address'] = w2['hi_snes_address']
            expected_w2['hi_pc_address'] = w2['hi_pc_address']
        _require(value.get('world2_tile16_dictionary') == expected_w2,
                 'WORLD2_DEFINITION_HASH_MISMATCH')
        definitions = w2['bytes']
    else:
        _require('world2_tile16_dictionary' not in value,
                 'WORLD2_DEFINITION_MISMATCH')
    page_definitions = {}
    if revision == 5:
        _require(value.get('runtime_supported') is False,
                 'PAGE_TILE16_RUNTIME_ADMISSION_UNSUPPORTED')
        address, rows = entries[413]
        start = native.pc(address)
        raw = source[start:start + rows * 12]
        page_definitions = native.decode_page_tile16(raw, capacity)
        expected = dict(table_id=413, pc_address=start, snes_address=address,
            count=rows, stride=12, sha256=_sha(raw),
            rows=[dict(map_id=page, tile_id=tile, words=list(words))
                  for (page, tile), words in page_definitions.items()])
        # Compare the complete extent and semantic rows to the CRC-checked ROM,
        # including JSON types. Rehashing a stale/tampered export cannot admit it.
        _require(_json_bytes(value.get('page_tile16_definitions')) == _json_bytes(expected),
                 'PAGE_TILE16_SOURCE_MISMATCH')
    else:
        _require('page_tile16_definitions' not in value,
                 'PAGE_TILE16_REVISION_MISMATCH')
    override_pages = {page for page, _ in page_definitions}
    pages = value.get('pages')
    _require(type(pages) is list and len(pages) == capacity - 128
             and [p.get('map_id') for p in pages if type(p) is dict]
                 == list(range(128, capacity)), 'NATIVE_PAGES_INCOMPLETE')

    def row(entry_id, map_id):
        address, _ = entries[entry_id]
        _, _, width = native.entry_spec(entry_id, capacity, revision)
        start = native.pc(address) + map_id * width
        return source[start:start + width]

    areas, tiles = {}, {}
    for page in pages:
        map_id = page['map_id']
        parent, = row(7, map_id)
        size, = row(30, map_id)
        role, = row(29, map_id)
        _require(128 <= parent < capacity and size in (0, 1, 2, 3)
                 and page.get('parent_map_id') == parent and page.get('role') == role,
                 'NATIVE_AREA_MISMATCH')
        profile = page.get('source_profile')
        _require(type(profile) is dict, 'NATIVE_PROFILE_INVALID')
        flags = row(410, map_id)[0] if revision >= 4 else 0
        expected = dict(background_color=int.from_bytes(row(1, map_id), 'little'),
            main_palette=row(2, map_id)[0], palette_set=row(31, map_id)[0],
            area_graphics=row(27, map_id)[0], graphics_sheets=list(row(6, map_id)),
            animated_sheet=row(4, map_id)[0],
            subscreen_overlay=int.from_bytes(row(5, map_id), 'little'),
            mosaic=[bool(row(3, map_id)[0] & (8 >> bit)) for bit in range(4)],
            appearance_flags=flags, background_palette_words=None)
        if revision >= 4:
            expected['background_palette_words'] = list(struct.unpack('<128H', row(411, map_id - 128)))
        _require(profile == expected, 'NATIVE_PROFILE_MISMATCH')
        grid = page.get('tiles')
        _require(type(grid) is list and len(grid) == 1024
                 and all(type(tile) is int and 0 <= tile < count for tile in grid),
                 'TILE16_MAP_INVALID')
        tiles[map_id] = grid
        area = areas.setdefault(parent, dict(parent_map_id=parent,
            size=('small', 'large', 'wide', 'tall')[size], maps=[], resident_required=False))
        _require(area['size'] == ('small', 'large', 'wide', 'tall')[size],
                 'NATIVE_AREA_MISMATCH')
        area['maps'].append(map_id)
        area['resident_required'] |= flags != 0 or map_id in override_pages
    areas = [areas[key] for key in sorted(areas)]
    for area in areas:
        width, height = dict(small=(1, 1), large=(2, 2), wide=(2, 1), tall=(1, 2))[area['size']]
        parent = area['parent_map_id']
        _require(parent % 8 + width <= 8
                 and area['maps'] == [parent + y * 8 + x for y in range(height) for x in range(width)],
                 'NATIVE_AREA_FOOTPRINT_INVALID')
    _require(value.get('gameplay_areas') == areas, 'NATIVE_AREAS_MISMATCH')
    return value, definitions, tiles, areas, page_definitions


def _lz2_decompress_map32(raw, start, max_output=256):
    """Decompress one overworld Map32 LC-LZ2 stream ($00:E878 big-endian cmd 4)."""
    out = bytearray()
    pos, total = start, len(raw)
    while pos < total and len(out) < max_output:
        header = raw[pos]
        if header == 0xFF:
            break
        pos += 1
        cmd = header >> 5
        length = (header & 0x1F) + 1
        if cmd == 7:
            _require(pos < total, 'OOSV_STREAM_TRUNCATED')
            cmd = (header >> 2) & 7
            length = (((header & 3) << 8) | raw[pos]) + 1
            pos += 1
        if cmd == 0:
            _require(pos + length <= total, 'OOSV_STREAM_TRUNCATED')
            out.extend(raw[pos:pos + length])
            pos += length
        elif cmd == 1:
            _require(pos < total, 'OOSV_STREAM_TRUNCATED')
            out.extend([raw[pos]] * length)
            pos += 1
        elif cmd == 2:
            _require(pos + 1 < total, 'OOSV_STREAM_TRUNCATED')
            b1, b2 = raw[pos], raw[pos + 1]
            pos += 2
            out.extend(b1 if (i & 1) == 0 else b2 for i in range(length))
        elif cmd == 3:
            _require(pos < total, 'OOSV_STREAM_TRUNCATED')
            base = raw[pos]
            pos += 1
            out.extend((base + i) & 0xFF for i in range(length))
        elif cmd == 4:
            _require(pos + 1 < total, 'OOSV_STREAM_TRUNCATED')
            off = (raw[pos] << 8) | raw[pos + 1]
            pos += 2
            for i in range(length):
                _require(off + i < len(out), 'OOSV_STREAM_BACKREF_INVALID')
                out.append(out[off + i])
        else:
            _require(False, 'OOSV_STREAM_COMMAND_INVALID')
    _require(len(out) == max_output, 'OOSV_STREAM_SIZE_INVALID')
    return bytes(out)


def _decode_map32_quads(source, entries):
    """Decode Map32 -> (tl, tr, bl, br) Tile16 tuples from native directory 401..404."""
    quad_bases = [native.pc(entries[401 + q][0]) for q in range(4)]
    row_count = entries[401][1]
    groups = row_count // 4
    table = []
    for group in range(groups):
        quads = [[0, 0, 0, 0] for _ in range(4)]
        for qi, base in enumerate(quad_bases):
            p = base + group * 6
            hi0, hi1 = source[p + 4], source[p + 5]
            his = (hi0 >> 4, hi0 & 0x0F, hi1 >> 4, hi1 & 0x0F)
            for s in range(4):
                quads[s][qi] = source[p + s] | (his[s] << 8)
        for s in range(4):
            table.append((quads[s][0], quads[s][1], quads[s][2], quads[s][3]))
    return table


def _oosv_overlay_tile16_set(source, entries, overlay, *, oosv_overlay_dir=None, map32_cache=None):
    """Return Tile16 set for overlay from OOSV v1 ROM table or source .bin assets.

    Returns None when neither a ROM-embedded OOSV v1 header nor an explicit
    oosv_overlay_dir supplies this overlay slot, allowing legacy fallback.
    """
    hi_dec = lo_dec = None
    header_pc = native.pc(OOSV_HEADER_SNES)
    if len(source) >= header_pc + 32 and source[header_pc:header_pc + 4] == OOSV_MAGIC:
        version, slot_count, base_id, _stride, _flags = struct.unpack_from(
            '<HHHHH', source, header_pc + 4)
        _require(version == 1, 'OOSV_VERSION_UNSUPPORTED')
        if base_id <= overlay < base_id + slot_count:
            slot = overlay - base_id
            hi_table_snes = int.from_bytes(source[header_pc + 0x10:header_pc + 0x13], 'little')
            lo_table_snes = int.from_bytes(source[header_pc + 0x14:header_pc + 0x17], 'little')
            hi_ptr_pc = native.pc(hi_table_snes) + slot * 3
            lo_ptr_pc = native.pc(lo_table_snes) + slot * 3
            hi_snes = int.from_bytes(source[hi_ptr_pc:hi_ptr_pc + 3], 'little')
            lo_snes = int.from_bytes(source[lo_ptr_pc:lo_ptr_pc + 3], 'little')
            if hi_snes != 0 and lo_snes != 0:
                hi_dec = _lz2_decompress_map32(source, native.pc(hi_snes))
                lo_dec = _lz2_decompress_map32(source, native.pc(lo_snes))
    if hi_dec is None and oosv_overlay_dir is not None:
        canonical = _OOSV_STREAM_ALIASES.get(overlay, overlay)
        root = Path(oosv_overlay_dir)
        hi_path = root / f'ov_{canonical:02x}_high.bin'
        lo_path = root / f'ov_{canonical:02x}_low.bin'
        if hi_path.is_file() and lo_path.is_file():
            hi_dec = _lz2_decompress_map32(hi_path.read_bytes(), 0)
            lo_dec = _lz2_decompress_map32(lo_path.read_bytes(), 0)
    if hi_dec is None or lo_dec is None:
        return None
    if map32_cache is None:
        map32_table = _decode_map32_quads(source, entries)
    else:
        if 'table' not in map32_cache:
            map32_cache['table'] = _decode_map32_quads(source, entries)
        map32_table = map32_cache['table']
    tile_ids = set()
    for idx in range(256):
        t32 = (hi_dec[idx] << 8) | lo_dec[idx]
        _require(t32 < len(map32_table), 'OOSV_MAP32_INDEX_OUT_OF_RANGE')
        tile_ids.update(map32_table[t32])
    return tile_ids


def _sky_overlay_closure(source, value, tiles, areas, *,
                         experimental_page_tile16=False, oosv_overlay_dir=None):
    """Bind the tower host's BG1 demands to the actual overlay loader.

    When OOSV v1 streams are present (either embedded at $5D:E000 in the ROM or
    provided via oosv_overlay_dir), overlay Tile16 sets are decoded directly
    from OOSV rather than live playable map slots ($94/$96/$9F). Otherwise,
    falls back to verifying legacy/native Map32 pointer agreement and reading
    tiles[overlay].
    """
    hosts = sorted({page for area in areas if area['resident_required']
                    for page in area['maps'] if page in SKY_RESIDENT_HOSTS + RED_ROCK_SUMMIT_HOSTS})
    conditional, overlays_by_host = {}, {}
    if not hosts:
        return conditional, overlays_by_host
    tables = {name: (address, width) for name, address, _, _, width
              in native.CURRENT_TABLE_SPECS}
    _, _, entries = native.read_native_directory(
        source, experimental_page_tile16=experimental_page_tile16)
    profiles = {page['map_id']: page['source_profile'] for page in value['pages']}
    map32_cache = {}
    for host in hosts:
        selected = profiles[host]['subscreen_overlay']
        if host in RED_ROCK_SUMMIT_HOSTS:
            if selected != RED_ROCK_SKY:
                continue
            overlays = (RED_ROCK_SKY,)
            start = native.pc(entries[5][0]) + host * 2
            width = 2
        else:
            _require(selected in (SKY_CLOUD_OVERLAY, 0xFF), 'SKY_OVERLAY_UNSUPPORTED')
            address, width = tables['overlay']
            start = native.pc(address) + host * width
            overlays = (SKY_CLOUD_OVERLAY, 0x9F) if selected == SKY_CLOUD_OVERLAY else (0x9F,)
        _require(int.from_bytes(source[start:start + width], 'little') == selected,
                 'SKY_OVERLAY_SELECTION_MISMATCH')
        host_overlays = {}
        for overlay in overlays:
            oosv_tiles = _oosv_overlay_tile16_set(
                source, entries, overlay,
                oosv_overlay_dir=oosv_overlay_dir, map32_cache=map32_cache)
            if oosv_tiles is not None:
                host_overlays[overlay] = oosv_tiles
                continue
            for name, family in (('map32_high', 20), ('map32_low', 21)):
                address, width = tables[name]
                legacy = native.pc(address) + overlay * width
                current = native.pc(entries[family][0]) + overlay * width
                _require(source[legacy:legacy + width] == source[current:current + width],
                         'SKY_OVERLAY_POINTER_MISMATCH')
            host_overlays[overlay] = set(tiles[overlay])
        # Overlay picture definitions have their own page context. Their CHR,
        # animation and palette still come from the actual physical host.
        # Never union their logical IDs into terrain: page-local $862 is a
        # bridge on the islands and the transparent fill in the cloud overlay (SKY_CLOUD_OVERLAY).
        overlays_by_host[host] = host_overlays
        if host == 0x87:
            conditional[host] = {0xDA4, 0xDA6, 0xE54}
    return conditional, overlays_by_host


def _page_source_attributes(source, value, assets, areas, authenticated):
    """Compose explicit source attributes; current native consumer is page $90 only.

    The active animation owns $1C0..$1DF even when static slot 7 has another sheet.
    Other chunks retain legacy bytes unless their selected source provides attrs.
    """
    supplied = {sheet: sheet_overrides.collision_attributes(record)
                for sheet, (_, _, record) in authenticated.items()
                if sheet_overrides.COLLISION_FIELDS.intersection(record)}
    if not supplied:
        return None
    legacy_pc = native.pc(0x0E9459)
    legacy = source[legacy_pc:legacy_pc + 513]
    _require(len(legacy) == 513, 'SOURCE_ATTRIBUTES_LEGACY_TABLE_TRUNCATED')
    pages = {page['map_id']: page for page in value['pages']}
    required = {page for area in areas if area['resident_required'] for page in area['maps']}
    for page, record in pages.items():
        profile = record.get('source_profile', {})
        explicit = set(profile.get('graphics_sheets', ()))
        explicit.add(profile.get('animated_sheet'))
        _require(not explicit.intersection(supplied) or page in required,
                 'SOURCE_ATTRIBUTES_RESIDENT_PAGE_REQUIRED')
    result = None
    for area in areas:
        if not area['resident_required']:
            continue
        for page in area['maps']:
            data = assets[page, 0]
            selected = [slot['sheet_id'] for slot in data['slots']]
            animation = data['animation']['sheet_id']
            # Static slot 7 indices 0..31 are hidden by active animation.
            consumed = set(selected[:7] + [selected[7], animation]) & supplied.keys()
            if not consumed:
                continue
            _require(value['directory_revision'] == 5, 'SOURCE_ATTRIBUTES_REVISION5_REQUIRED')
            _require(len(source) > 0x140145 and source[0x140145] == 3,
                     'SOURCE_ATTRIBUTES_ZSCUSTOM_MARKER_UNSUPPORTED')
            _require(page == 0x90 and area['parent_map_id'] == 0x90
                     and area['size'] == 'small' and area['maps'] == [0x90]
                     and pages[page]['parent_map_id'] == 0x90,
                     'SOURCE_ATTRIBUTES_PAGE_GEOMETRY_UNSUPPORTED')
            composed = bytearray(legacy)
            for slot, sheet in enumerate(selected):
                if sheet in supplied:
                    composed[slot * 64:slot * 64 + 64] = supplied[sheet]
            if animation in supplied:
                composed[448:480] = supplied[animation][:32]
            else:
                # A static slot 7 payload never supplies the animated quarters.
                composed[448:480] = legacy[448:480]
            result = dict(map_id=0x90, parent_map_id=0x90, area_size=0,
                selected_static_sheets=selected, animated_sheet=animation,
                source_sheet_hashes={str(sheet): _sha(supplied[sheet])
                                     for sheet in sorted(consumed)},
                **_payload(bytes(composed), format='tile8_attributes_with_M16_sentinel'),
                changed_attributes=sum(a != b for a, b in zip(composed[:512], legacy[:512])))
    return result


def _apply_shrine_coast_art(areas, graphics_root, page_definitions):
    # These page-local definitions distinguish the adopted coast from earlier
    # projects that use the same physical pages and global tile IDs.
    if (graphics_root is None or tuple(page_definitions.get((0x91, 0x7BE), ())) != (6, 6, 6, 29)
            or tuple(page_definitions.get((0x91, 0x7AE), ())) != (75,) * 4):
        return False
    directory = graphics_root / 'Data/graphics/sea_zora_domain/buildings'
    # Solid masonry on the left shorebird identifies the deeper stair and its art pack.
    beach_art = 'wisdom-ruins' if tuple(page_definitions.get((0x91, 0x98A), ())) == (8, 8, 8, 8) else 'wisdom-shore'
    for area in areas:
        parent = area['parent_map_id']
        if parent not in (0x91, 0x99):
            continue
        basename = beach_art if parent == 0x91 else 'coast-99'
        art = json.loads((directory / (basename + '.json')).read_text())
        patterns = (directory / (basename + '.4bpp')).read_bytes()
        if parent == 0x99:
            prefix = bytes.fromhex(area['static_chr']['payload_hex'])
            _require(_sha(prefix) == art['prefix_sha256'] and area['palette']['words'] == art['palette_before'],
                     'Coast 99 base terrain or palette changed. Recompose the ferry shore.')
            patterns = prefix + patterns
        for entry in area['remaps']:
            key, quadrant = str(entry['tile16_id']), entry['quadrant']
            if parent == 0x99 and key not in art['display_words']:
                continue
            _require(key in art['display_words'] and art['source_words'][key][quadrant] == entry['source_word'],
                     f'Coast {parent:02X} needs artwork for Tile16 {entry["tile16_id"]:03X} quadrant {quadrant}')
            entry['target_word'] = art['display_words'][key][quadrant]
        count, partial = divmod(len(patterns), 32)
        _require(not partial and count <= len(STATIC_SLOTS), 'Coast graphics exceed the resident tile bank')
        palette = art['palette']
        area.update(static_slots=list(STATIC_SLOTS[:count]), static_pattern_count=count,
                    static_chr=_payload(patterns, tile_count=count, format='snes4bpp'),
                    palette=dict(words=palette, **_payload(struct.pack('<128H', *palette),
                                 format='bgr555_uint16le', hypothetical_rows=list(range(2, 8)))))
        if parent == 0x91:
            area.update(animation=art['animation'], animated_pattern_count=len(art['animation']['slots']))
    return beach_art


def _apply_crescent_island_art(areas, graphics_root):
    """Bind Crescent Island ($B3) page-local Minish Skiff & Real Wooden Dock art pack."""
    if graphics_root is None:
        return False
    directory = graphics_root / 'Data/graphics/sea_zora_domain/buildings'
    meta_path = directory / 'crescent-island.json'
    chr_path = directory / 'crescent-island.4bpp'
    if not (meta_path.is_file() and chr_path.is_file()):
        return False
    art = json.loads(meta_path.read_text())
    parent_id = int(art['parent'])
    sentinel = int(art['sentinel_tile16'])
    tile_patterns = art['tile16_patterns']
    for area in areas:
        if area['parent_map_id'] != parent_id:
            continue
        if not any(e['tile16_id'] == sentinel for e in area['remaps']):
            return False
        prefix = bytes.fromhex(area['static_chr']['payload_hex'])
        extra = chr_path.read_bytes()
        prefix_count, prefix_rem = divmod(len(prefix), 32)
        extra_count, extra_rem = divmod(len(extra), 32)
        _require(not prefix_rem and not extra_rem, 'Crescent art pack must be 32-byte aligned 4bpp')
        total_count = prefix_count + extra_count
        _require(total_count <= len(STATIC_SLOTS), 'Crescent art pack exceeds resident static tile bank')
        patterns = prefix + extra
        for entry in area['remaps']:
            key = str(entry['tile16_id'])
            if key not in tile_patterns:
                continue
            local_idx, pal_row = tile_patterns[key][entry['quadrant']]
            slot = STATIC_SLOTS[prefix_count + local_idx]
            entry['target_word'] = (pal_row << 10) | slot
        palette = list(area['palette']['words'])
        for idx_str, bgr in art.get('row7_additions', {}).items():
            palette[7 * 16 + int(idx_str)] = int(bgr)
        area.update(
            static_slots=list(STATIC_SLOTS[:total_count]),
            static_pattern_count=total_count,
            static_chr=_payload(patterns, tile_count=total_count, format='snes4bpp'),
            palette=dict(
                words=palette,
                **_payload(struct.pack('<128H', *palette), format='bgr555_uint16le', hypothetical_rows=list(range(2, 8))),
            ),
        )
        return True
    return False


def _compact_invariant_animation(area):
    """Keep identical animation frames once in the existing static namespace."""
    if not area.get('terrain_plan_ready'):
        return
    static_raw = bytes.fromhex(area['static_chr']['payload_hex'])
    static = [static_raw[i:i + 32] for i in range(0, len(static_raw), 32)]
    frames = [bytes.fromhex(frame['payload_hex']) for frame in area['animation']['frame_payloads']]
    patterns = [tuple(frame[i:i + 32] for frame in frames)
                for i in range(0, len(frames[0]), 32)]
    additions = list(dict.fromkeys(pattern[0] for pattern in patterns
                     if len(set(pattern)) == 1 and pattern[0] not in static))
    if not any(len(set(pattern)) == 1 for pattern in patterns) or len(static) + len(additions) > len(STATIC_SLOTS):
        return
    original = {slot: (pattern,) * 3 for slot, pattern in zip(area['static_slots'], static)}
    original.update(zip(area['animation']['slots'], patterns))
    static.extend(additions)
    static_slots = list(STATIC_SLOTS[:len(static)])
    lookup = dict(zip(static, static_slots))
    changing, remap = [], {}
    for slot, pattern in zip(area['animation']['slots'], patterns):
        if len(set(pattern)) == 1:
            remap[slot] = lookup[pattern[0]]
        else:
            remap[slot] = ANIMATED_SLOTS[len(changing)]
            changing.append(pattern)
    reconstructed = {slot: (pattern,) * 3 for slot, pattern in zip(static_slots, static)}
    reconstructed.update(zip(ANIMATED_SLOTS, changing))
    comparisons = 0
    for row in area['remaps'] + area.get('overlay_remaps', []):
        before = row['target_word']
        char = before & 1023
        after = (before & ~1023) | remap.get(char, char)
        _require(original[char] == reconstructed[after & 1023], 'INVARIANT_ANIMATION_RECONSTRUCTION_FAILED')
        row['target_word'] = after
        comparisons += 3
    area.update(static_slots=static_slots, static_pattern_count=len(static),
                static_chr=_payload(b''.join(static), tile_count=len(static), format='snes4bpp'),
                animated_pattern_count=len(changing),
                animation=dict(slots=list(ANIMATED_SLOTS[:len(changing)]), frame_count=3,
                    frame_payloads=[_payload(b''.join(pattern[frame] for pattern in changing),
                        tile_count=len(changing), format='snes4bpp') for frame in range(3)]),
                invariant_animation_compaction=dict(moved_patterns=len(patterns)-len(changing),
                    saved_bytes=(len(patterns)-len(changing))*96-len(additions)*32,
                    reconstructed_quadrant_frames=comparisons))


def _order_shared_static_chr(areas):
    """Order each area's static 4bpp tiles by shared area-membership blocks.

    Grouping tiles shared by the exact same set of areas into contiguous runs
    lets _share_static_resources deduplicate entire multi-tile blocks cleanly
    without altering any rendered pixel or runtime transfer ABI.
    """
    ready = [area for area in areas if area.get('terrain_plan_ready')]
    if len(ready) < 2:
        return
    members = {}
    parsed = {}
    for area in ready:
        raw = bytes.fromhex(area['static_chr']['payload_hex'])
        tiles = [raw[i:i + 32] for i in range(0, len(raw), 32)]
        parsed[area['parent_map_id']] = tiles
        for tile in set(tiles):
            members.setdefault(tile, set()).add(area['parent_map_id'])
    sigs = {tile: tuple(sorted(pids)) for tile, pids in members.items()}
    for area in ready:
        tiles = parsed[area['parent_map_id']]
        # Only reorder areas with unique static tile patterns (skip duplicate-slot custom packs)
        if len(set(tiles)) != len(tiles) or len(tiles) != len(area['static_slots']):
            continue
        ordered = sorted(tiles, key=lambda tile: (-len(sigs[tile]), sigs[tile], tile))
        if ordered == tiles:
            continue
        old_slots = area['static_slots']
        new_slots = list(STATIC_SLOTS[:len(ordered)])
        before_by_slot = dict(zip(old_slots, tiles))
        after_by_slot = dict(zip(new_slots, ordered))
        new_by_tile = dict(zip(ordered, new_slots))
        slot_remap = {old_slots[i]: new_by_tile[tiles[i]] for i in range(len(tiles))}
        for row in area['remaps'] + area.get('overlay_remaps', []):
            before = row['target_word']
            char = before & 1023
            if char not in slot_remap:
                continue
            after_char = slot_remap[char]
            _require(before_by_slot[char] == after_by_slot[after_char],
                     'SHARED_STATIC_REORDER_FAILED')
            row['target_word'] = (before & ~1023) | after_char
        area.update(static_slots=new_slots,
                    static_chr=_payload(b''.join(ordered), tile_count=len(ordered), format='snes4bpp'))


def _apply_physical_page_display(areas, rules, metadata, area_display, art_overrides):
    """Mirror final packed display words, preserving semantic and overlay rows."""
    if not rules:
        return
    pages = {page: area for area in areas for page in area['maps']}
    needed = {(r['page'], r[field]) for r in rules for field in ('tile16', 'donor_tile16')}
    rows = {key: {} for key in needed}
    for area in areas:
        for row in area['remaps']:
            key = row['map_id'], row['tile16_id']
            if key in rows:
                q = row['quadrant']
                _require(q not in rows[key], f'DUPLICATE_DISPLAY_QUADRANT {key} {q}')
                rows[key][q] = row

    changes = []
    for rule in rules:
        page, parent = rule['page'], rule['parent_map']
        _require(page in pages and pages[page]['parent_map_id'] == parent,
                 f'DISPLAY_PARENT_MISMATCH page={page:02X} parent={parent:02X}')
        area_words = metadata.get(parent, {}).get('display_words', {})
        art_tiles = (area_display.get(parent) or {}).get('tiles', {})
        for prefix in ('', 'donor_'):
            tile = rule[prefix + 'tile16']
            label = f'page={page:02X} tile={tile:03X}'
            _require(tile not in area_words and (page, tile) not in art_overrides
                     and not any((page, tile, q) in art_tiles for q in range(4)),
                     f'CONFLICTING_DISPLAY_WORDS {label}')
            group = rows[page, tile]
            _require(group.keys() == {0, 1, 2, 3}, f'MISSING_DISPLAY_TILE {label}')
            _require([group[q]['source_word'] for q in range(4)] == rule[prefix + 'source_words'],
                     f'DISPLAY_SOURCE_MISMATCH {label}')
        target = rows[page, rule['tile16']]
        donor = rows[page, rule['donor_tile16']]
        for q in range(4):
            changes.append((target[q], donor[q ^ 1]['target_word'] ^ 0x4000))
    # Reject a stale rule anywhere in the set before altering the plan.
    for row, display in changes:
        row['target_word'] = display


def plan_saved_native_terrain(source, exported, *, graphics_root=None,
                              experimental_page_tile16=False, overlay_asset_contexts=None,
                              oosv_overlay_dir=None):
    """Reuse the retained packer with saved-ROM pages, never a terrain sidecar.

    The caller must obtain the export by running z3ed on this exact saved ROM.
    The exporter validates/decompresses terrain; this adapter rechecks native
    profiles, topology and ROM-resolved BG bytes before consuming its tile grid.
    A source-bound export additionally requires its explicit graphics checkout;
    its selected globals are authenticated against the canonical producer spec.
    """
    value, definitions, tiles, areas, page_definitions = _native_source(
        source, exported, experimental_page_tile16=experimental_page_tile16)
    try:
        authenticated = _graphics_sources(value, graphics_root)
    except (OSError, TypeError, KeyError) as error:
        raise ValueError('RESIDENT_GRAPHICS_SOURCE_UNAVAILABLE') from error
    read_sheet, sheets = _source_sheets(source, authenticated)
    assets = {}
    required = {page for area in areas if area['resident_required'] for page in area['maps']}
    _require(overlay_asset_contexts is None or type(overlay_asset_contexts) is dict,
             'OVERLAY_ASSET_CONTEXT_INVALID')
    for pair, source_page in (overlay_asset_contexts or {}).items():
        _require(type(pair) is tuple and len(pair) == 2
                 and all(type(v) is int for v in pair)
                 and type(source_page) is int,
                 'OVERLAY_ASSET_CONTEXT_INVALID')
        _require(128 <= source_page < value['materialized_map_count'],
                 'OVERLAY_ASSET_CONTEXT_UNBOUND')
        # A selected donor needs the same authenticated three states as a
        # resident page. It does not become a resident gameplay area.
        required.add(source_page)
    page_worlds = getattr(authenticated, 'page_worlds', {})
    for page in value['pages']:
        if page['map_id'] not in required:
            continue
        world = page_worlds.get(page['map_id'], SPECIAL_WORLD)
        states = page.get('resolved_states')
        _require(type(states) is list and len(states) == 3
                 and [s.get('state') for s in states if type(s) is dict] == [0, 1, 2],
                 'NATIVE_PHASES_INVALID')
        for state in states:
            palette = state.get('palette')
            words = palette.get('words') if type(palette) is dict else None
            _require(type(words) is list and len(words) == 256
                     and all(type(word) is int and 0 <= word <= 0x7FFF for word in words)
                     and palette.get('uint16le_sha256') == _sha(struct.pack('<256H', *words)),
                     'PALETTE_HASH_MISMATCH')
            if page['source_profile']['appearance_flags'] & 2:
                _require(words[:128] == page['source_profile']['background_palette_words'],
                         'BG128_SOURCE_MISMATCH')
            animation = state.get('animation')
            selector = animation.get('sheet_id') if type(animation) is dict else None
            _require(type(selector) is int and 1 <= selector < 255,
                     'ANIMATION_SELECTOR_INVALID')
            animated, _ = read_sheet(selector)
            read_sheet(selector - 1)
            _require(animation.get('decoded_sheet_sha256') == _sha(animated),
                     'ANIMATION_HASH_MISMATCH')
            slots = state.get('slots')
            _require(type(slots) is list and len(slots) == 16
                     and [s.get('slot') for s in slots if type(s) is dict] == list(range(16)),
                     'SLOT_ROWS_INVALID')
            bg_slots = []
            for index, slot in enumerate(slots[:8]):
                sheet = slot.get('sheet_id')
                empty = slot.get('empty')
                _require(type(empty) is bool and type(sheet) is int
                         and (not empty or sheet == 0), 'SLOT_SOURCE_INVALID')
                # GfxSheetWindowEmit empties these window rows in world 2
                # unless a world-2 entry claims them; never read base bytes.
                _require(empty or world != SPECIAL_WORLD
                         or sheet not in SPECIAL_WORLD_EMPTY_WINDOW_ROWS
                         or sheet in authenticated, 'SPECIAL_WORLD_WINDOW_ROW_EMPTY')
                if not empty:
                    sheet = _window_key(sheet, world)
                decoded, _ = read_sheet(sheet)
                _require(slot.get('decoded_sheet_sha256') == _sha(decoded),
                         'SHEET_HASH_MISMATCH')
                bias = 0x88 if index in (0, 3, 4, 5) else 0
                resolved = bytes(0x1000) if empty else bytes((v + bias) & 255 for v in decoded)
                if index == 7:
                    resolved = animated[:0x800] + resolved[0x800:]
                _require(slot.get('resolved_slot_sha256') == _sha(resolved),
                         'RESOLVED_SLOT_HASH_MISMATCH')
                bg_slots.append(dict(sheet_id=None if empty else sheet,
                    decoded_sheet_sha256=slot['decoded_sheet_sha256'],
                    resolved_slot_sha256=slot['resolved_slot_sha256']))
            assets[page['map_id'], state['state']] = dict(
                palette=palette, slots=bg_slots, animation=animation)
        baseline = assets[page['map_id'], 0]
        for phase in (1, 2):
            other = assets[page['map_id'], phase]
            _require(baseline['palette']['words'][:128] == other['palette']['words'][:128]
                     and baseline['slots'] == other['slots']
                     and baseline['animation'] == other['animation'],
                     'BG_PHASE_VARIATION_UNSUPPORTED')
    conditional_tiles, overlay_tiles = _sky_overlay_closure(
        source, value, tiles, areas,
        experimental_page_tile16=experimental_page_tile16,
        oosv_overlay_dir=oosv_overlay_dir)
    # Explicit preparation-only source contexts. An absent selection retains
    # the native host loader's CHR/palette interpretation exactly. This does
    # not select a donor or grant a runtime/publication path on its own.
    _require(overlay_asset_contexts is None or type(overlay_asset_contexts) is dict,
             'OVERLAY_ASSET_CONTEXT_INVALID')
    for pair, source_page in (overlay_asset_contexts or {}).items():
        _require(type(pair) is tuple and len(pair) == 2
                 and all(type(v) is int for v in pair)
                 and type(source_page) is int,
                 'OVERLAY_ASSET_CONTEXT_INVALID')
        host, overlay = pair
        _require(overlay in overlay_tiles.get(host, {})
                 and (source_page, 0) in assets,
                 'OVERLAY_ASSET_CONTEXT_UNBOUND')
    _require(all(0 <= tile < len(definitions) // 8
                 for values in conditional_tiles.values() for tile in values),
             'SKY_OVERLAY_TILE_INVALID')
    from fishing_village_art import load_fish_house, load_silver_arch
    fish_house = load_fish_house(graphics_root, source, page_definitions) if experimental_page_tile16 else {}
    silver_arch = load_silver_arch(graphics_root, page_definitions) if experimental_page_tile16 else {}
    transfers = resident_characters(graphics_root)
    metadata = resident_metadata(graphics_root)
    page_rules = physical_page_display_words(graphics_root)
    resident_areas = [area for area in areas if area['resident_required']]
    area_display = {
        area['parent_map_id']: (None if area['parent_map_id'] in metadata else
                                fish_house if area['parent_map_id'] == 0xA0 else
                                silver_arch if area['parent_map_id'] == 0x90 else None)
        for area in resident_areas
    }
    canonical, extracted_by_id = {}, {}
    if experimental_page_tile16 and value['directory_revision'] == 5 and len(resident_areas) >= 2:
        extracted_list = [_extract_area_demands(
                              area, tiles, assets, definitions, read_sheet,
                              conditional_tiles=conditional_tiles, page_definitions=page_definitions,
                              overlay_tiles=overlay_tiles, overlay_asset_contexts=overlay_asset_contexts,
                              display_tiles=area_display[area['parent_map_id']],
                              region_chars=transfers.get(area['parent_map_id']),
                              region_metadata=metadata.get(area['parent_map_id']))
                          for area in resident_areas]
        canonical = _shared_canonical_bins(extracted_list)
        extracted_by_id = {item['area']['parent_map_id']: item for item in extracted_list}
    planned = []
    for area in resident_areas:
        pid = area['parent_map_id']
        kwargs = dict(
            conditional_tiles=conditional_tiles, page_definitions=page_definitions,
            overlay_tiles=overlay_tiles, overlay_asset_contexts=overlay_asset_contexts,
            display_tiles=area_display[pid],
            region_chars=transfers.get(pid),
            region_metadata=metadata.get(pid),
        )
        if pid in canonical:
            kwargs['canonical_bins'] = canonical[pid]
        if pid in extracted_by_id:
            kwargs['_extracted'] = extracted_by_id[pid]
        planned.append(_plan_area(area, tiles, assets, definitions, read_sheet, **kwargs))
    guarded_pages = {rule['page'] for rule in page_rules}
    before_art = [(row, row['target_word']) for area in planned
                  if guarded_pages.intersection(area['maps']) for row in area['remaps']
                  if row['map_id'] in guarded_pages]
    beach_art = _apply_shrine_coast_art(planned, graphics_root, page_definitions)
    _apply_crescent_island_art(planned, graphics_root)
    art_overrides = {(row['map_id'], row['tile16_id']) for row, old in before_art
                     if row['target_word'] != old}
    if experimental_page_tile16:
        for area in planned:
            _compact_invariant_animation(area)
        if value['directory_revision'] == 5:
            _order_shared_static_chr(planned)
    _apply_physical_page_display(planned, page_rules, metadata, area_display, art_overrides)
    result = dict(schema=PLAN_SCHEMA, source_rom_sha256=_sha(source),
        materialized_map_count=value['materialized_map_count'],
        native_source_sha256=exported['native_source_sha256'],
        tile16_definition_sha256=_sha(definitions), areas=planned,
        terrain_plan_ready=all(area['terrain_plan_ready'] for area in planned),
        full_residency_ready=False, allocation_granted=False,
        ordinary_build_ready=False, unknowns=list(UNKNOWNS),
        decoded_sheets=[sheets[key] for key in sorted(sheets)])
    if value['directory_revision'] == 5:
        # Existing resident ABI accepts only PLAN_SCHEMA. A visual fit here
        # must not be passed to its runtime lowering/publication path.
        result.update(schema=EXPERIMENTAL_PLAN_SCHEMA, runtime_supported=False,
            page_tile16_definitions_sha256=value['page_tile16_definitions']['sha256'],
            runtime_requirements=list(PAGE_TILE16_RUNTIME_REQUIREMENTS))
    attributes = _page_source_attributes(source, value, assets, areas, authenticated)
    if attributes is not None:
        result['source_attributes'] = attributes
    if beach_art:
        result['shrine_beach'] = True
        if beach_art == 'wisdom-ruins':
            result['shrine_ruins'] = True
    result['plan_sha256'] = _sha(_json_bytes(result))
    return result


# ---------------------------------------------------------------------------
# Per-Area Opt-In 4BPP Sea Zora `bg4` -> SharedGraphics22B Compilation
# ---------------------------------------------------------------------------

BG_VRAM_WORD_MIN = 0x2000
OBJ_VRAM_WORD_START = 0x4000
SHARED_GRAPHICS_22B_HEADER_SIZE = 22
SHARED_GRAPHICS_NORMAL_RECORD_SIZE = 7
SHARED_GRAPHICS_STAGING_RECORD_SIZE = 8


def load_bg4_resource_pack(pack_dir):
    """Load and authenticate one Codex Sea Zora `bg4` pack directory.

    Accepts either `<asset>/bg4` or `<asset>` containing `bg4/`, validates
    `catalog.json` (schema v2, `snes4bpp` SHA-256 + byte counts), `.pal` files,
    and `formation.json` character/palette counts without mutating any ROM state.
    """
    pack_path = Path(pack_dir)
    if (pack_path / 'bg4' / 'catalog.json').is_file():
        pack_path = pack_path / 'bg4'
    catalog_path = pack_path / 'catalog.json'
    formation_path = pack_path / 'formation.json'
    _require(catalog_path.is_file() and formation_path.is_file(),
             f'BG4_PACK_MISSING_METADATA:{pack_path}')
    catalog = json.loads(catalog_path.read_text(encoding='utf-8'))
    formation = json.loads(formation_path.read_text(encoding='utf-8'))
    _require(type(catalog) is dict and catalog.get('schema_version') == 2,
             f'BG4_CATALOG_UNSUPPORTED:{catalog_path}')
    _require(type(formation) is dict and type(formation.get('resources')) is list,
             f'BG4_FORMATION_UNSUPPORTED:{formation_path}')

    palettes = {}
    for group in formation.get('palette_groups', []):
        pname = group.get('logical_palette')
        words = group.get('BGR555_words')
        _require(type(pname) is str and pname and type(words) is list and len(words) == 16,
                 f'BG4_PALETTE_GROUP_INVALID:{formation_path}')
        norm_words = tuple(0 if w is None else int(w) & 0x7FFF for w in words)
        pal_file = pack_path / f'{pname}.pal'
        _require(pal_file.is_file(), f'BG4_PAL_MISSING:{pal_file}')
        pal_raw = pal_file.read_bytes()
        _require(len(pal_raw) == 32, f'BG4_PAL_SIZE_INVALID:{pal_file}')
        disk_words = struct.unpack('<16H', pal_raw)
        _require(disk_words == norm_words, f'BG4_PAL_MISMATCH:{pal_file}')
        palettes[pname] = dict(words=norm_words, raw_bytes=pal_raw)

    cat_resources = catalog.get('resources', {})
    resources = []
    for entry in formation['resources']:
        rid = entry.get('resource_id')
        chars = entry.get('characters')
        byte_count = entry.get('bytes')
        pal_name = entry.get('logical_palette')
        _require(type(rid) is str and rid in cat_resources,
                 f'BG4_RESOURCE_UNDECLARED:{rid}')
        meta = cat_resources[rid]
        _require(meta.get('format') == 'snes4bpp', f'BG4_FORMAT_INVALID:{rid}')
        _require(type(chars) is int and chars > 0 and byte_count == chars * 32
                 and meta.get('byte_count') == byte_count,
                 f'BG4_BYTE_COUNT_MISMATCH:{rid}')
        rel_bin = Path(meta.get('path', ''))
        _require(not rel_bin.is_absolute() and '..' not in rel_bin.parts,
                 f'BG4_PATH_INVALID:{rel_bin}')
        bin_path = (pack_path / rel_bin).resolve()
        _require(bin_path.parent == pack_path.resolve() and bin_path.is_file(),
                 f'BG4_BIN_MISSING:{bin_path}')
        raw_4bpp = bin_path.read_bytes()
        _require(len(raw_4bpp) == byte_count and _sha(raw_4bpp) == meta.get('sha256'),
                 f'BG4_BIN_SHA_OR_LEN_MISMATCH:{bin_path}')
        _require(pal_name in palettes, f'BG4_RESOURCE_PALETTE_MISSING:{pal_name}')
        resources.append(dict(
            resource_id=rid,
            characters=chars,
            byte_count=byte_count,
            logical_palette=pal_name,
            raw_4bpp=raw_4bpp,
            sha256=meta['sha256'],
        ))

    return dict(
        asset_id=pack_path.parent.name if pack_path.name == 'bg4' else pack_path.name,
        pack_dir=str(pack_path),
        resources=resources,
        palettes=palettes,
        formation=formation,
    )


def compile_area_4bpp_bg4_records(
    area_id,
    pack_dirs,
    *,
    start_ch,
    source_base_address=0x4F8000,
    vram_word_limit=OBJ_VRAM_WORD_START,
    area_count=192,
    directory_origin=0x4E8000,
):
    """Compile selected `bg4` packs into opt-in `SharedGraphics22B` records for one Special OW area.

    Only `area_id` (`$80..$BF`) receives populated transfer records; all other
    areas keep `0x0000` directory entries so unrelated maps stay untouched/3bpp.
    Supply the first free character from the area's resident allocation. Use
    the normal and seam-staging records together when extending an existing
    area profile. Palette installation belongs to that profile.
    """
    _require(type(area_id) is int and 0x80 <= area_id < 0xC0,
             f'AREA_ID_NOT_SPECIAL_OVERWORLD:{area_id}')
    _require(type(start_ch) is int and 0 <= start_ch,
             f'START_CH_INVALID:{start_ch}')
    _require(type(area_count) is int and area_id < area_count <= 256,
             f'AREA_COUNT_INVALID:{area_count}')
    _require(BG_VRAM_WORD_MIN < vram_word_limit <= OBJ_VRAM_WORD_START,
             f'VRAM_LIMIT_INVALID:{vram_word_limit}')
    _require(type(source_base_address) is int and 0x8000 <= (source_base_address & 0xFFFF) <= 0xFFFF,
             f'SOURCE_BASE_INVALID:{source_base_address}')
    _require(bool(pack_dirs), 'BG4_PACKS_EMPTY')

    packs = [load_bg4_resource_pack(p) for p in pack_dirs]
    payload = bytearray()
    allocations = []
    normal_records = []
    staging_records = []
    cache_mask = 0
    cur_ch = start_ch
    cur_src = source_base_address
    src_pc = native.pc(source_base_address)

    for pack in packs:
        for res in pack['resources']:
            raw = res['raw_4bpp']
            chars = res['characters']
            vram_word = BG_VRAM_WORD_MIN + cur_ch * 16
            end_vram = vram_word + len(raw) // 2
            _require(vram_word >= BG_VRAM_WORD_MIN and end_vram <= vram_word_limit,
                     f'BG4_VRAM_OVERFLOW:ch={cur_ch}..{cur_ch + chars} '
                     f'vram=${vram_word:04X}..${end_vram:04X} limit=${vram_word_limit:04X}')
            _require(cur_ch + chars <= ANIMATED_SLOTS[0] or cur_ch > ANIMATED_SLOTS[-1],
                     f'BG4_ANIMATION_OVERLAP:ch={cur_ch}..{cur_ch + chars}')
            allocations.append(dict(
                asset_id=pack['asset_id'],
                resource_id=res['resource_id'],
                logical_palette=res['logical_palette'],
                ch_start=cur_ch,
                ch_count=chars,
                vram_word_address=vram_word,
                byte_count=len(raw),
                palette_words=list(pack['palettes'][res['logical_palette']]['words']),
            ))
            # Split across LoROM $xx:FFFF bank boundaries if payload crosses 32 KiB ROM bank end.
            remaining = raw
            rec_vram = vram_word
            while remaining:
                bank_room = 0x10000 - (cur_src & 0xFFFF)
                if bank_room <= 1:
                    cur_src = ((cur_src >> 16) + 1) << 16 | 0x8000
                    bank_room = 0x8000
                # Native main and auxiliary sheets occupy different WRAM buffers.
                byte_offset = (rec_vram - BG_VRAM_WORD_MIN) * 2
                sheet, in_sheet = divmod(byte_offset, 0x800)
                chunk_len = min(len(remaining), bank_room & ~1, 0x800 - in_sheet)
                _require(chunk_len > 0 and chunk_len % 2 == 0, 'BG4_CHUNK_ALIGN_ERROR')
                chunk = remaining[:chunk_len]
                payload_offset = len(payload)
                _require(native.pc(cur_src) == src_pc + payload_offset,
                         'BG4_SOURCE_NOT_CONTIGUOUS')
                payload.extend(chunk)
                normal_records.append(dict(
                    source_address=cur_src,
                    payload_offset=payload_offset,
                    vram_word_address=rec_vram,
                    byte_count=chunk_len,
                ))
                staging_records.append(dict(
                    source_address=cur_src,
                    wram_address=NATIVE_SHEET_BUFFERS[sheet] + in_sheet,
                    byte_count=chunk_len,
                ))
                cache_mask |= 1 << sheet
                remaining = remaining[chunk_len:]
                rec_vram += chunk_len // 2
                cur_src += chunk_len
                if (cur_src & 0xFFFF) == 0:
                    cur_src = ((cur_src >> 16)) << 16 | 0x8000
            cur_ch += chars

    if directory_origin is None:
        directory_origin = (source_base_address & 0xFF0000) | 0x8000
    _require((directory_origin & 0xFFFF) >= 0x8000, 'DIRECTORY_ORIGIN_INVALID')

    profile_offset = area_count * 2
    normal_offset = profile_offset + SHARED_GRAPHICS_22B_HEADER_SIZE
    staging_offset = normal_offset + len(normal_records) * SHARED_GRAPHICS_NORMAL_RECORD_SIZE
    total_dir_bytes = staging_offset + len(staging_records) * SHARED_GRAPHICS_STAGING_RECORD_SIZE
    _require((directory_origin & 0xFFFF) + total_dir_bytes <= 0x10000,
             'TRANSFER_DIRECTORY_BANK_CROSSING')

    dir_pc = native.pc(directory_origin)
    _require(dir_pc + total_dir_bytes <= src_pc or src_pc + len(payload) <= dir_pc,
             'BG4_DIRECTORY_PAYLOAD_OVERLAP')

    directory_blob = bytearray(area_count * 2)
    struct.pack_into('<H', directory_blob, area_id * 2,
                     (directory_origin + profile_offset) & 0xFFFF)

    header = bytearray(SHARED_GRAPHICS_22B_HEADER_SIZE)
    normal_ptr = (directory_origin + normal_offset) & 0xFFFF if normal_records else 0
    struct.pack_into('<HHBB', header, 0, len(normal_records), normal_ptr, cache_mask, 3)
    struct.pack_into('<HH', header, 13, len(staging_records), (directory_origin + staging_offset) & 0xFFFF)
    directory_blob.extend(header)
    for rec in normal_records:
        directory_blob.extend(rec['source_address'].to_bytes(3, 'little'))
        directory_blob.extend(struct.pack('<HH', rec['vram_word_address'], rec['byte_count']))
    for rec in staging_records:
        directory_blob.extend(rec['source_address'].to_bytes(3, 'little'))
        directory_blob.extend(rec['wram_address'].to_bytes(3, 'little'))
        directory_blob.extend(struct.pack('<H', rec['byte_count']))

    return dict(
        schema='yaze.special-overworld-bg4-area.v1',
        area_id=area_id,
        start_ch=start_ch,
        end_ch=cur_ch,
        total_characters=cur_ch - start_ch,
        total_bytes=len(payload),
        area_count=area_count,
        directory_origin=directory_origin,
        source_base_address=source_base_address,
        allocations=allocations,
        normal_records=normal_records,
        staging_records=staging_records,
        cache_mask=cache_mask,
        payload_bytes=bytes(payload),
        payload_sha256=_sha(bytes(payload)),
        directory_bytes=bytes(directory_blob),
        directory_sha256=_sha(bytes(directory_blob)),
    )


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description='Special Overworld opt-in 4BPP BG4 compiler helper')
    sub = ap.add_subparsers(dest='command', required=True)
    c4 = sub.add_parser('compile-bg4', help='Compile Sea Zora bg4 packs into SharedGraphics22B records for one area')
    c4.add_argument('--area', required=True, type=lambda s: int(s, 0), help='Target Special OW area ID ($80..$BF)')
    c4.add_argument('--pack', action='append', required=True, dest='packs', help='Path to <asset>/bg4 directory (repeatable)')
    c4.add_argument('--start-ch', type=lambda s: int(s, 0), required=True,
                    help="First verified free character in this area's BG allocation")
    c4.add_argument('--source-addr', type=lambda s: int(s, 0), default=0x4F8000)
    c4.add_argument('--directory-origin', type=lambda s: int(s, 0), default=0x4E8000)
    c4.add_argument('--json-out', type=Path, default=None)
    args = ap.parse_args(argv)
    if args.command == 'compile-bg4':
        compiled = compile_area_4bpp_bg4_records(
            args.area,
            args.packs,
            start_ch=args.start_ch,
            source_base_address=args.source_addr,
            directory_origin=args.directory_origin,
        )
        summary = {
            k: v for k, v in compiled.items()
            if k not in ('payload_bytes', 'directory_bytes')
        }
        summary['normal_records_count'] = len(compiled['normal_records'])
        if args.json_out is not None:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(summary, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
