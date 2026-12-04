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


def resident_characters(source_root):
    project = _resolve_project(source_root)
    if project is None:
        return {}
    config = configparser.ConfigParser(interpolation=None, strict=False)
    config.read(project)
    relative = config.get("files", "overworld_graphics_preview", fallback="")
    if not relative:
        return {}
    manifest = project.parent / relative
    if not manifest.is_file():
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
                if char in tiles or not 0 <= char < 512 or 448 <= char < 480:
                    raise ValueError(f"Invalid static character {char} in area {parent}")
                pixels = bytearray()
                for y in range(8):
                    planes = [data[offset + 16 * (i // 2) + 2 * y + i % 2] for i in range(4)]
                    for x in range(7, -1, -1):
                        pixels.append(sum((value >> x & 1) << i for i, value in enumerate(planes)))
                tiles[char] = bytes(pixels)
    return result
