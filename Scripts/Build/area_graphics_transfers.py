"""Read area-bound Yaze 4bpp character transfers used by the resident compiler."""
import configparser
import json
import os
from pathlib import Path


def _resolve_project(source_root):
    if source_root is None:
        return None
    candidate = Path(source_root).parent / "project.yaze"
    if candidate.is_file():
        return candidate
    env_proj = os.environ.get("YAZE_PROJECT_FILE") or os.environ.get("OOS_PROJECT_FILE")
    if env_proj and Path(env_proj).is_file():
        return Path(env_proj)
    return None


def _preview_manifest(source_root):
    project = _resolve_project(source_root)
    if project is None:
        return None
    config = configparser.ConfigParser(interpolation=None, strict=False)
    config.read(project)
    relative = config.get('files', 'overworld_graphics_preview', fallback='')
    return project.parent / relative if relative else None


def physical_page_display_words(source_root):
    """Read guarded display rules independently of area graphics transfers."""
    manifest = _preview_manifest(source_root)
    if manifest is None:
        return []
    document = json.loads(manifest.read_text())
    if 'physical_page_display_words' not in document:
        return []
    entries = document['physical_page_display_words']
    if (type(document.get('schema_version')) is not int or document['schema_version'] != 1
            or not isinstance(entries, list)):
        raise ValueError('Invalid physical_page_display_words manifest')
    fields = {'parent_map', 'page', 'tile16', 'source_words',
              'donor_tile16', 'donor_source_words', 'transform'}
    targets, donors = set(), set()
    selected_tiles = {}
    for index, entry in enumerate(entries):
        if (not isinstance(entry, dict) or entry.keys() != fields
                or entry['transform'] != 'mirror_x'
                or any(type(entry[k]) is not int or not 128 <= entry[k] < 192
                       for k in ('parent_map', 'page'))
                or any(type(entry[k]) is not int or not 0 <= entry[k] < 4096
                       for k in ('tile16', 'donor_tile16'))
                or any(not isinstance(entry[k], list) or len(entry[k]) != 4
                       or any(type(w) is not int or not 0 <= w <= 65535 for w in entry[k])
                       for k in ('source_words', 'donor_source_words'))):
            raise ValueError(f'Invalid physical_page_display_words entry {index}')
        key = entry['page'], entry['tile16']
        if key in targets:
            raise ValueError(f'Duplicate physical display target {key}')
        targets.add(key)
        donors.add((entry['page'], entry['donor_tile16']))
        selected_tiles.setdefault(entry['parent_map'], set()).update(
            (entry['tile16'], entry['donor_tile16']))
    if targets & donors:
        raise ValueError('Chained physical display rules are ambiguous')
    # Yaze also displays area metadata when its separate transfer is not
    # compiled. A page mapping cannot override either end of such a rule.
    for area in document.get('areas', []):
        selected = selected_tiles.get(area['parent_map'])
        if not selected or area.get('compile_resident') or not area.get('metadata_path'):
            continue
        path = (manifest.parent / area['metadata_path']).resolve(strict=True)
        if not path.is_relative_to(manifest.parent.resolve()):
            raise ValueError(f'External resident graphics metadata {path}')
        words = json.loads(path.read_text()).get('display_words')
        if words is not None and (not isinstance(words, dict)
                                  or any(int(tile) in selected for tile in words)):
            raise ValueError(f'Conflicting area display words {path}')
    return entries


def resident_metadata(source_root):
    """Read explicitly selected palette entries and display words for resident art."""
    manifest = _preview_manifest(source_root)
    if manifest is None:
        return {}
    document = json.loads(manifest.read_text())
    result = {}
    for area in document.get('areas', []):
        if not area.get('compile_resident', False) or not area.get('metadata_path'):
            continue
        path = (manifest.parent / area['metadata_path']).resolve(strict=True)
        if not path.is_relative_to(manifest.parent.resolve()):
            raise ValueError(f'External resident graphics metadata {path}')
        data = json.loads(path.read_text())
        palette = data.get('palette', [])
        indices = area.get('compile_palette_indices', [])
        if (not isinstance(indices, list) or len(set(indices)) != len(indices)
                or any(type(i) is not int or not 32 <= i < 128 for i in indices)
                or (indices and (len(palette) != 128 or any(type(v) is not int or not 0 <= v <= 32767 for v in palette)))):
            raise ValueError(f'Invalid resident palette selection {path}')
        words = data.get('display_words', {})
        if not isinstance(words, dict) or any(not k.isdecimal() or not 0 <= int(k) < 4096
                or not isinstance(v, list) or len(v) != 4
                or any(type(w) is not int or not 0 <= w <= 65535 for w in v) for k, v in words.items()):
            raise ValueError(f'Invalid resident display words {path}')
        parent = area['parent_map']
        if type(parent) is not int or not 128 <= parent < 192 or parent in result:
            raise ValueError(f'Invalid resident metadata parent {parent}')
        anim_chars = {}
        animation = data.get('animation')
        if isinstance(animation, dict):
            slots = animation.get('slots', [])
            payloads = animation.get('frame_payloads', [])
            if slots and payloads:
                if (not isinstance(slots, list) or not isinstance(payloads, list)
                        or len(set(slots)) != len(slots)
                        or any(type(s) is not int or not 448 <= s < 480 for s in slots)):
                    raise ValueError(f'Invalid resident animation slots {path}')
                # The runtime cycles exactly three frames per animated slot
                # (special_overworld_resident_abi requires frame_count == 3).
                if len(payloads) != 3:
                    raise ValueError(f'Invalid resident animation frame count {path}')
                frame_bytes = [bytes.fromhex(p['payload_hex'] if isinstance(p, dict) else p) for p in payloads]
                expected_len = len(slots) * 32
                if any(len(raw) != expected_len for raw in frame_bytes):
                    raise ValueError(f'Invalid resident animation payload size {path}')
                for idx, slot in enumerate(slots):
                    frames = []
                    off = idx * 32
                    for raw in frame_bytes:
                        pixels = bytearray()
                        for y in range(8):
                            planes = [raw[off + 16 * (i // 2) + 2 * y + i % 2] for i in range(4)]
                            for x in range(7, -1, -1):
                                pixels.append(sum((value >> x & 1) << i for i, value in enumerate(planes)))
                        frames.append(bytes(pixels))
                    anim_chars[slot] = tuple(frames)
        result[parent] = dict(palette_overrides={i:palette[i] for i in indices},
                              display_words={int(k):tuple(v) for k,v in words.items()},
                              animation_chars=anim_chars)
    return result


def resident_characters(source_root):
    manifest = _preview_manifest(source_root)
    if manifest is None or not manifest.is_file():
        return {}
    document = json.loads(manifest.read_text())
    result = {}
    for area in document.get("areas", []):
        if not area.get("compile_resident", False):
            continue
        parent = area["parent_map"]
        if not 128 <= parent < 192 or parent in result:
            raise ValueError(f"Invalid resident graphics parent {parent}")
        tiles = result[parent] = {}
        for transfer in area["transfers"]:
            start = transfer["vram_word_address"] - area["bg_character_base_word"]
            path = (manifest.parent / transfer["path"]).resolve(strict=True)
            if not path.is_relative_to(manifest.parent.resolve()):
                raise ValueError(f"External resident graphics transfer {path}")
            data = path.read_bytes()
            if (transfer["format"] != "snes4bpp" or len(data) != transfer["byte_count"]
                    or not data or len(data) % 32 or start % 16):
                raise ValueError(f"Invalid resident graphics transfer {path}")
            for offset in range(0, len(data), 32):
                char = start // 16 + offset // 32
                if char in tiles or not 0 <= char < 1024 or 448 <= char < 480:
                    raise ValueError(f"Invalid static character {char} in area {parent}")
                pixels = bytearray()
                for y in range(8):
                    planes = [data[offset + 16 * (i // 2) + 2 * y + i % 2] for i in range(4)]
                    for x in range(7, -1, -1):
                        pixels.append(sum((value >> x & 1) << i for i, value in enumerate(planes)))
                tiles[char] = bytes(pixels)
    return result
