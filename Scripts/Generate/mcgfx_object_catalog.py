#!/usr/bin/env python3
"""Load, validate, quantize, and pack Minish Cap MCGFX rebuilt object catalogs.

Consumes `Data/graphics/mcgfx_catalog/*.json` (produced by MCGFX analysis
workflows, e.g. `dungeons_catalog.json` and `interiors_catalog.json`) and
converts 1:1 rebuilt 8px-tile-aligned PNG object assemblies (doors, staircases,
key blocks, push blocks, rocks, floors, props) into SNES 3BPP tile sheets,
compact H/V-flip deduplicated tilemaps, and LC-LZ2 streams.

Usage:
  python3 Scripts/Generate/mcgfx_object_catalog.py --validate
  python3 Scripts/Generate/mcgfx_object_catalog.py --validate --strict-png
  python3 Scripts/Generate/mcgfx_object_catalog.py --summary --json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
REPO = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import base64
from collections import deque
import io
import lz2 as lz2_mod  # noqa: E402
import mc_dungeon_kit as mck  # noqa: E402

DEFAULT_CATALOG_DIR = REPO / "Data/graphics/mcgfx_catalog"
DEFAULT_PICKER_PATH = REPO / "Scripts/Tools/mcgfx_catalog_picker.html"

REFERENCE_LIBRARY_ROOT = Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda")
REFERENCE_SOURCE_DIRS: tuple[Path, ...] = (
    REFERENCE_LIBRARY_ROOT / "Graphics/MCGFX",
    REFERENCE_LIBRARY_ROOT / "SePH Folder/Christmas_Present_2/_MC Style",
    REFERENCE_LIBRARY_ROOT / "Graphics/oracle",
)

REQUIRED_ENTRY_FIELDS: tuple[str, ...] = (
    "id",
    "source_sheet",
    "category",
    "name",
    "bbox",
    "tile_dims",
    "alttp_target_classes",
    "rebuilt_png",
    "notes",
)

VALID_SYSTEMS: frozenset[str] = frozenset({"light_world_root", "eon_abyss_gbc"})

VALID_SYMMETRY_MODES: tuple[str, ...] = ("full", "mirror_h_half", "mirror_v_half", "subtile_8px")

ENTRY_CONTAINER_KEYS: tuple[str, ...] = ("entries", "objects", "items", "catalog")


def parse_ramp(ramp: Sequence[int | str | tuple[int, int, int]]) -> list[tuple[int, int, int]]:
    """Normalize 7-color (or 1..7) BGR555 words, hex strings, or RGB tuples to RGB."""
    if not ramp:
        raise ValueError("palette ramp must contain at least 1 color")
    out: list[tuple[int, int, int]] = []
    for item in ramp:
        if isinstance(item, tuple) and len(item) == 3:
            out.append((int(item[0]), int(item[1]), int(item[2])))
        elif isinstance(item, list) and len(item) == 3:
            out.append((int(item[0]), int(item[1]), int(item[2])))
        elif isinstance(item, int):
            out.append(mck.bgr555_to_rgb(item))
        elif isinstance(item, str):
            out.append(mck.bgr555_to_rgb(mck.parse_word(item)))
        else:
            raise ValueError(f"Unsupported ramp color entry: {item!r}")
    return out


def is_object_catalog(doc: dict[str, Any], path: Path | None = None) -> bool:
    """Return True if JSON doc represents an MCGFX object catalog (not e.g. palette theory)."""
    if not isinstance(doc, dict):
        return False
    if "sheet_inventory" in doc or any(k in doc for k in ENTRY_CONTAINER_KEYS):
        return True
    if path is not None and path.name.endswith("_catalog.json"):
        return True
    return False


def extract_catalog_entries(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract flat list of object entry dicts regardless of container key."""
    for key in ENTRY_CONTAINER_KEYS:
        val = doc.get(key)
        if isinstance(val, list):
            return [e for e in val if isinstance(e, dict)]
        if isinstance(val, dict):
            return [e for e in val.values() if isinstance(e, dict)]
    if isinstance(doc.get("categories"), dict):
        out: list[dict[str, Any]] = []
        for items in doc["categories"].values():
            if isinstance(items, list):
                out.extend(e for e in items if isinstance(e, dict))
        return out
    return []


def resolve_rebuilt_png(entry: dict[str, Any], *, base_dir: Path | None = None) -> Path:
    """Resolve an entry's `rebuilt_png` path cleanly (absolute or repo/base_dir relative)."""
    raw = str(entry["rebuilt_png"])
    p = Path(raw)
    if p.is_absolute():
        return p
    if base_dir is not None and (base_dir / p).is_file():
        return base_dir / p
    return REPO / p


def validate_catalog_doc(
    doc: dict[str, Any],
    *,
    require_existing_png: bool = False,
    base_dir: Path | None = None,
) -> list[str]:
    """Validate an MCGFX object catalog document and return human-readable error strings."""
    errors: list[str] = []
    if not isinstance(doc, dict):
        return ["Catalog root must be a JSON object"]
    if "sheet_inventory" not in doc or not isinstance(doc["sheet_inventory"], (dict, list)):
        errors.append("Missing or invalid top-level 'sheet_inventory'")

    entries = extract_catalog_entries(doc)
    if not entries and not any(isinstance(doc.get(k), list) for k in ENTRY_CONTAINER_KEYS):
        errors.append("Missing object entry list (expected one of 'entries', 'objects', 'items', 'catalog')")
        return errors

    seen_ids: set[str] = set()
    for idx, entry in enumerate(entries):
        tag = f"entry[{idx}] ({entry.get('id', '?')})"
        for field in REQUIRED_ENTRY_FIELDS:
            if field not in entry:
                errors.append(f"{tag}: missing required field '{field}'")

        eid = entry.get("id")
        if not isinstance(eid, str) or not eid.strip():
            errors.append(f"{tag}: 'id' must be a non-empty string")
        elif eid in seen_ids:
            errors.append(f"{tag}: duplicate id '{eid}'")
        else:
            seen_ids.add(eid)

        for str_key in ("source_sheet", "category", "name", "rebuilt_png"):
            val = entry.get(str_key)
            if not isinstance(val, str) or not val.strip():
                errors.append(f"{tag}: '{str_key}' must be a non-empty string")

        if not isinstance(entry.get("notes"), str):
            errors.append(f"{tag}: 'notes' must be a string")

        bbox = entry.get("bbox")
        tile_dims = entry.get("tile_dims")
        if (
            not isinstance(bbox, list)
            or len(bbox) != 4
            or not all(isinstance(v, int) and not isinstance(v, bool) for v in bbox)
        ):
            errors.append(f"{tag}: 'bbox' must be [x, y, w, h] of ints, got {bbox!r}")
        else:
            x, y, w, h = bbox
            if x < 0 or y < 0 or w <= 0 or h <= 0:
                errors.append(f"{tag}: 'bbox' coordinates/dims must be non-negative and positive size: {bbox}")
            elif w % 8 != 0 or h % 8 != 0:
                errors.append(f"{tag}: 'bbox' width/height must be 8px aligned, got {w}x{h}")
            elif (
                not isinstance(tile_dims, list)
                or len(tile_dims) != 2
                or not all(isinstance(v, int) and not isinstance(v, bool) for v in tile_dims)
            ):
                errors.append(f"{tag}: 'tile_dims' must be [tw, th] of ints, got {tile_dims!r}")
            elif tile_dims != [w // 8, h // 8]:
                errors.append(f"{tag}: 'tile_dims' {tile_dims} != bbox/8 {[w // 8, h // 8]}")

        for sym_key in ("h_sym", "v_sym"):
            if sym_key in entry and entry[sym_key] is not None:
                sv = entry[sym_key]
                if not isinstance(sv, (int, float)) or isinstance(sv, bool) or not (0.0 <= float(sv) <= 1.0):
                    errors.append(f"{tag}: '{sym_key}' must be float in [0.0, 1.0], got {sv!r}")
            elif "system" not in entry:
                errors.append(f"{tag}: missing required symmetry field '{sym_key}'")

        if "system" in entry and entry["system"] not in VALID_SYSTEMS:
            errors.append(f"{tag}: 'system' must be one of {sorted(VALID_SYSTEMS)}, got {entry['system']!r}")

        if "symmetry_mode" in entry and entry["symmetry_mode"] not in VALID_SYMMETRY_MODES:
            errors.append(
                f"{tag}: 'symmetry_mode' must be one of {VALID_SYMMETRY_MODES}, got {entry['symmetry_mode']!r}"
            )
        if "alignment_note" in entry and (
            not isinstance(entry["alignment_note"], str) or not entry["alignment_note"].strip()
        ):
            errors.append(f"{tag}: 'alignment_note' must be a non-empty string when present")

        targets = entry.get("alttp_target_classes")
        if not isinstance(targets, list) or not all(isinstance(t, (str, int)) for t in targets):
            errors.append(f"{tag}: 'alttp_target_classes' must be a list of class identifiers")

        if require_existing_png and isinstance(entry.get("rebuilt_png"), str) and entry["rebuilt_png"].strip():
            png_path = resolve_rebuilt_png(entry, base_dir=base_dir)
            if not png_path.is_file():
                errors.append(f"{tag}: missing rebuilt_png {png_path}")
            elif isinstance(tile_dims, list) and len(tile_dims) == 2:
                try:
                    with Image.open(png_path) as im:
                        exp_size = (tile_dims[0] * 8, tile_dims[1] * 8)
                        if im.size != exp_size:
                            errors.append(f"{tag}: rebuilt_png size {im.size} != expected {exp_size}")
                except OSError as exc:
                    errors.append(f"{tag}: unreadable rebuilt_png {png_path}: {exc}")

    return errors


def load_catalog(
    path: Path,
    *,
    validate: bool = True,
    require_existing_png: bool = False,
    base_dir: Path | None = None,
) -> dict[str, Any]:
    """Load and optionally validate one MCGFX catalog JSON."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    if validate:
        errs = validate_catalog_doc(doc, require_existing_png=require_existing_png, base_dir=base_dir)
        if errs:
            raise ValueError(f"{path}: validation failed:\n  " + "\n  ".join(errs))
    return doc


def load_all_catalogs(
    catalog_dir: Path = DEFAULT_CATALOG_DIR,
    *,
    validate: bool = True,
    require_existing_png: bool = False,
) -> dict[str, dict[str, Any]]:
    """Discover and load all object catalog JSON files under `catalog_dir`."""
    if not catalog_dir.is_dir():
        return {}
    out: dict[str, dict[str, Any]] = {}
    for path in sorted(catalog_dir.glob("*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if not is_object_catalog(doc, path):
            continue
        if validate:
            errs = validate_catalog_doc(doc, require_existing_png=require_existing_png, base_dir=catalog_dir)
            if errs:
                raise ValueError(f"{path}: validation failed:\n  " + "\n  ".join(errs))
        out[path.stem] = doc
    return out


def build_entry_index(catalogs: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Index all catalog entries across loaded catalogs by `entry['id']`."""
    index: dict[str, dict[str, Any]] = {}
    for cname, doc in catalogs.items():
        for entry in extract_catalog_entries(doc):
            eid = entry["id"]
            if eid in index:
                raise ValueError(f"Duplicate catalog entry id '{eid}' in {cname}")
            index[eid] = entry
    return index


def _quantize_tile_with_transparency(
    tile_rgba: Image.Image,
    ramp_rgb: list[tuple[int, int, int]],
    *,
    mode: str = "ramp",
    forbid_zero: bool = True,
    preserve_bright_keyhole: bool = False,
    transparent_rgb: tuple[int, int, int] | None = None,
    allow_black_zero: bool = False,
) -> list[list[int]]:
    assert tile_rgba.size == (8, 8)
    if mode == "iron":
        grid = mck.quantize_iron_door_tile(
            tile_rgba.convert("RGB"),
            preserve_bright_keyhole=preserve_bright_keyhole,
        )
    elif mode == "ramp":
        grid = mck.quantize_tile(
            tile_rgba.convert("RGB"),
            ramp_rgb,
            forbid_zero=forbid_zero,
            allow_black_zero=allow_black_zero,
        )
    else:
        raise ValueError(f"Unsupported quantization mode: {mode!r}")

    if not forbid_zero:
        px_rgba = tile_rgba.convert("RGBA")
        for y in range(8):
            for x in range(8):
                r, g, b, a = px_rgba.getpixel((x, y))
                if a < 128 or (transparent_rgb is not None and (r, g, b) == transparent_rgb):
                    grid[y][x] = 0
                elif allow_black_zero and r < 16 and g < 16 and b < 16:
                    grid[y][x] = 0
    return grid


def quantize_image_grid(
    im: Image.Image,
    tw: int,
    th: int,
    ramp_rgb: Sequence[tuple[int, int, int]],
    *,
    mode: str = "ramp",
    forbid_zero: bool = True,
    preserve_bright_keyhole: bool = False,
    hflip: bool = False,
    vflip: bool = False,
    transparent_rgb: tuple[int, int, int] | None = None,
    allow_black_zero: bool = False,
) -> list[list[list[list[int]]]]:
    """Quantize an exact `(tw*8, th*8)` image into a `[row][col]` grid of 8x8 3BPP tiles."""
    if im.size != (tw * 8, th * 8):
        raise ValueError(f"Expected image size {(tw * 8, th * 8)}, got {im.size}")
    work = im.convert("RGBA")
    if hflip:
        work = work.transpose(Image.FLIP_LEFT_RIGHT)
    if vflip:
        work = work.transpose(Image.FLIP_TOP_BOTTOM)
    ramp = list(ramp_rgb)
    out: list[list[list[list[int]]]] = []
    for r in range(th):
        row: list[list[list[int]]] = []
        for c in range(tw):
            patch = work.crop((c * 8, r * 8, (c + 1) * 8, (r + 1) * 8))
            row.append(
                _quantize_tile_with_transparency(
                    patch,
                    ramp,
                    mode=mode,
                    forbid_zero=forbid_zero,
                    preserve_bright_keyhole=preserve_bright_keyhole,
                    transparent_rgb=transparent_rgb,
                    allow_black_zero=allow_black_zero,
                )
            )
        out.append(row)
    return out


def extract_entry_tiles(
    entry: dict[str, Any],
    ramp: Sequence[int | str | tuple[int, int, int]],
    *,
    mode: str = "ramp",
    forbid_zero: bool = True,
    preserve_bright_keyhole: bool = False,
    hflip: bool = False,
    vflip: bool = False,
    transparent_rgb: tuple[int, int, int] | None = None,
    allow_black_zero: bool = False,
    base_dir: Path | None = None,
) -> list[list[list[list[int]]]]:
    """Load an entry's 1:1 `rebuilt_png` and quantize into `[row][col]` 8x8 3BPP tiles."""
    tw, th = entry["tile_dims"]
    png_path = resolve_rebuilt_png(entry, base_dir=base_dir)
    if not png_path.is_file():
        raise FileNotFoundError(f"{entry['id']}: missing rebuilt_png {png_path}")
    ramp_rgb = parse_ramp(ramp)
    with Image.open(png_path) as im:
        return quantize_image_grid(
            im,
            tw,
            th,
            ramp_rgb,
            mode=mode,
            forbid_zero=forbid_zero,
            preserve_bright_keyhole=preserve_bright_keyhole,
            hflip=hflip,
            vflip=vflip,
            transparent_rgb=transparent_rgb,
            allow_black_zero=allow_black_zero,
        )


def flip_tile_8x8(tile: list[list[int]], *, fh: bool = False, fv: bool = False) -> list[list[int]]:
    """Return an H/V-flipped copy of an 8x8 pixel-index tile."""
    rows = tile[::-1] if fv else tile
    return [row[::-1] if fh else row[:] for row in rows]


def _tile_key(tile: list[list[int]]) -> tuple[tuple[int, ...], ...]:
    return tuple(tuple(row) for row in tile)


def deduplicate_tiles_with_flips(
    tiles: Sequence[list[list[int]]],
    *,
    initial_tiles: Sequence[list[list[int]]] | None = None,
) -> tuple[list[list[list[int]]], list[tuple[int, bool, bool]]]:
    """Deduplicate 8x8 tiles across identity, H-flip, V-flip, and HV-flip.

    Returns `(unique_tiles, refs)` where `refs[i] == (unique_idx, hflip, vflip)`
    reconstructs `tiles[i]` via `flip_tile_8x8(unique_tiles[idx], fh=hflip, fv=vflip)`.
    """
    unique: list[list[list[int]]] = [
        [row[:] for row in t] for t in (initial_tiles or ())
    ]
    lookup: dict[tuple[tuple[int, ...], ...], tuple[int, bool, bool]] = {}

    def _register(idx: int, tile: list[list[int]]) -> None:
        for fv in (False, True):
            for fh in (False, True):
                k = _tile_key(flip_tile_8x8(tile, fh=fh, fv=fv))
                lookup.setdefault(k, (idx, fh, fv))

    for idx, t in enumerate(unique):
        _register(idx, t)

    refs: list[tuple[int, bool, bool]] = []
    for tile in tiles:
        k = _tile_key(tile)
        hit = lookup.get(k)
        if hit is not None:
            refs.append(hit)
            continue
        new_idx = len(unique)
        cloned = [row[:] for row in tile]
        unique.append(cloned)
        _register(new_idx, cloned)
        refs.append((new_idx, False, False))
    return unique, refs


def pack_entries_into_sheet(
    placements: Sequence[tuple[int, list[list[int]]]],
    *,
    base_tiles: Sequence[list[list[int]]] | None = None,
    protect_chars: set[int] | frozenset[int] = frozenset(),
    slot_base: int = 0,
) -> list[list[list[int]]]:
    """Place `(local_idx_0_to_63, tile_8x8)` items into a 64-tile 3BPP sheet."""
    if base_tiles is not None:
        if len(base_tiles) != 64:
            raise ValueError(f"base_tiles must have 64 tiles, got {len(base_tiles)}")
        sheet = [[row[:] for row in t] for t in base_tiles]
    else:
        sheet = [[[0] * 8 for _ in range(8)] for _ in range(64)]

    seen: set[int] = set()
    for local_idx, tile in placements:
        if not (0 <= local_idx < 64):
            raise ValueError(f"Sheet local index out of range 0..63: {local_idx}")
        phys_char = slot_base + local_idx
        if phys_char in protect_chars or local_idx in protect_chars:
            raise ValueError(f"Placement collides with protected char ${phys_char:03X}")
        if local_idx in seen:
            raise ValueError(f"Duplicate placement at sheet index 0x{local_idx:02X}")
        seen.add(local_idx)
        sheet[local_idx] = [row[:] for row in tile]
    return sheet


def build_tilemap_words(
    refs: Sequence[tuple[int, bool, bool]],
    char_ids: Sequence[int],
    *,
    pal: int = 2,
    prio: int = 0,
) -> list[str]:
    """Encode `(unique_idx, hflip, vflip)` refs into `$XXXX` SNES tilemap words."""
    words: list[str] = []
    for uidx, fh, fv in refs:
        ch = char_ids[uidx]
        words.append(mck.make_word(ch, pal, hflip=1 if fh else 0, vflip=1 if fv else 0, prio=prio))
    return words


def export_sheet_outputs(
    tiles64: list[list[list[int]]],
    *,
    txt_path: Path | None = None,
    lz2_path: Path | None = None,
    png_path: Path | None = None,
    ramp_rgb: Sequence[tuple[int, int, int]] | None = None,
) -> dict[str, Any]:
    """Serialize a 64-tile 3BPP sheet to `.txt`, `.lz2`, and/or Yaze editable `.png`."""
    if len(tiles64) != 64:
        raise ValueError(f"Expected 64 tiles, got {len(tiles64)}")
    raw = mck.tiles_to_3bpp_bytes(tiles64)
    comp = bytes(lz2_mod.compress(raw))
    dec, used = lz2_mod.decompress(comp)
    if dec != raw or used != len(comp):
        raise RuntimeError("LZ2 round-trip verification failed")

    if txt_path is not None:
        txt_path.parent.mkdir(parents=True, exist_ok=True)
        txt_path.write_text(mck.tiles_to_txt(tiles64), encoding="utf-8")
    if lz2_path is not None:
        lz2_path.parent.mkdir(parents=True, exist_ok=True)
        lz2_path.write_bytes(comp)
    if png_path is not None:
        if ramp_rgb is None:
            raise ValueError("ramp_rgb is required when exporting PNG")
        mck.export_editable_png(tiles64, list(ramp_rgb), png_path)

    return {
        "decoded_bytes": len(raw),
        "decoded_sha256": hashlib.sha256(raw).hexdigest(),
        "lz2_bytes": len(comp),
    }


def summarize_catalogs(catalogs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Produce a concise category & sheet summary across loaded catalogs."""
    summary: dict[str, Any] = {"catalogs": {}, "total_entries": 0}
    for name, doc in catalogs.items():
        entries = extract_catalog_entries(doc)
        by_cat: dict[str, int] = {}
        for e in entries:
            cat = str(e.get("category", "unknown"))
            by_cat[cat] = by_cat.get(cat, 0) + 1
        inv = doc.get("sheet_inventory", {})
        summary["catalogs"][name] = {
            "entries": len(entries),
            "sheets": len(inv),
            "categories": dict(sorted(by_cat.items())),
        }
        summary["total_entries"] += len(entries)
    return summary


def _iter_rgba(img: Image.Image) -> list[tuple[int, int, int, int]]:
    rgba = img.convert("RGBA") if img.mode != "RGBA" else img
    if hasattr(rgba, "get_flattened_data"):
        return list(rgba.get_flattened_data())
    return list(rgba.getdata())


def compute_pixel_symmetry(img: Image.Image) -> tuple[float, float]:
    """Compute normalized horizontal and vertical pixel symmetry in [0.0, 1.0]."""
    rgba = img.convert("RGBA") if img.mode != "RGBA" else img
    w, h = rgba.size
    px = rgba.load()
    opaque = sum(1 for y in range(h) for x in range(w) if px[x, y][3] > 0)
    if opaque == 0:
        return 0.0, 0.0

    h_diff = 0
    h_max = 0
    for y in range(h):
        for x in range(w // 2):
            a = px[x, y]
            b = px[w - 1 - x, y]
            if a[3] > 0 or b[3] > 0:
                h_max += 255 * 4
                h_diff += sum(abs(a[c] - b[c]) for c in range(4))
    h_sym = 1.0 if h_max == 0 else max(0.0, 1.0 - h_diff / h_max)

    v_diff = 0
    v_max = 0
    for y in range(h // 2):
        for x in range(w):
            a = px[x, y]
            b = px[x, h - 1 - y]
            if a[3] > 0 or b[3] > 0:
                v_max += 255 * 4
                v_diff += sum(abs(a[c] - b[c]) for c in range(4))
    v_sym = 1.0 if v_max == 0 else max(0.0, 1.0 - v_diff / v_max)
    return round(h_sym, 3), round(v_sym, 3)


def _sheet_inventory_paths(doc: dict[str, Any]) -> dict[str, Path]:
    paths: dict[str, Path] = {}
    inv = doc.get("sheet_inventory")
    if isinstance(inv, dict):
        for key, val in inv.items():
            if isinstance(val, dict) and isinstance(val.get("path"), str):
                p = Path(val["path"])
                paths[str(key)] = p
                paths[p.name] = p
            elif isinstance(val, list):
                for item in val:
                    if isinstance(item, dict) and isinstance(item.get("path"), str):
                        p = Path(item["path"])
                        if isinstance(item.get("id"), str):
                            paths[item["id"]] = p
                        paths[str(p)] = p
                        paths[p.name] = p
    elif isinstance(inv, list):
        for item in inv:
            if isinstance(item, dict) and isinstance(item.get("path"), str):
                p = Path(item["path"])
                if isinstance(item.get("id"), str):
                    paths[item["id"]] = p
                paths[p.name] = p
    return paths


def resolve_source_sheet_path(doc: dict[str, Any], source_sheet: str) -> Path | None:
    """Resolve a catalog entry's source_sheet string to a local file path, or None for virtual disasm sheets."""
    if not source_sheet or source_sheet.startswith("oracles-disasm:"):
        return None

    inv_paths = _sheet_inventory_paths(doc)
    if source_sheet in inv_paths and inv_paths[source_sheet].is_file():
        return inv_paths[source_sheet]

    base = Path(source_sheet).name
    if base in inv_paths and inv_paths[base].is_file():
        return inv_paths[base]

    roots = doc.get("source_roots")
    if isinstance(roots, dict):
        for prefix, root_dir in roots.items():
            if source_sheet.startswith(f"{prefix}/"):
                cand = Path(str(root_dir)) / source_sheet[len(prefix) + 1 :]
                if cand.is_file():
                    return cand

    for cand in (Path(source_sheet), REPO / source_sheet):
        if cand.is_file():
            return cand

    rel_variants = [base]
    if "ReferenceLibrary/" in source_sheet:
        rel_variants.append(source_sheet.split("ReferenceLibrary/", 1)[1])

    for sdir in REFERENCE_SOURCE_DIRS:
        if not sdir.is_dir():
            continue
        direct = sdir / base
        if direct.is_file():
            return direct
        # Handle shortened oracle sheet titles like "Minish Houses.png" vs "... - Minish Houses.png"
        stem = Path(base).stem
        for p in sdir.glob(f"*{stem}.png"):
            if p.is_file():
                return p
    return None


def _flood_transparent(rgba: Image.Image, keys: set[tuple[int, int, int]]) -> Image.Image:
    w, h = rgba.size
    px = rgba.load()
    q: deque[tuple[int, int]] = deque()
    seen: set[tuple[int, int]] = set()
    for x in range(w):
        q.append((x, 0))
        q.append((x, h - 1))
    for y in range(h):
        q.append((0, y))
        q.append((w - 1, y))
    while q:
        x, y = q.popleft()
        if (x, y) in seen or not (0 <= x < w and 0 <= y < h):
            continue
        seen.add((x, y))
        r, g, b, a = px[x, y]
        if a > 0 and (r, g, b) in keys:
            px[x, y] = (0, 0, 0, 0)
            q.extend(((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)))
    return rgba


def _strip_zebra_filler_tiles(rgba: Image.Image) -> Image.Image:
    """Clear pure 8x8 MCGFX striped/solid filler tiles without touching object highlights."""
    w, h = rgba.size
    px = rgba.load()
    filler = {(248, 248, 168), (248, 248, 248), (248, 0, 248)}
    for ty in range(0, h - 7, 8):
        for tx in range(0, w - 7, 8):
            colors = {px[tx + dx, ty + dy][:3] for dy in range(8) for dx in range(8) if px[tx + dx, ty + dy][3] > 0}
            if colors and colors <= filler:
                for dy in range(8):
                    for dx in range(8):
                        px[tx + dx, ty + dy] = (0, 0, 0, 0)
    return rgba


def clean_sheet_crop(
    src: Image.Image,
    box: Sequence[int],
    bg_mode: str = "alpha",
    extra_keys: Sequence[Sequence[int]] = (),
) -> Image.Image:
    """Crop bbox from src and apply clean GBA/MCGFX transparency stripping."""
    x, y, w, h = (int(v) for v in box)
    crop = src.crop((x, y, x + w, y + h)).convert("RGBA")
    px = crop.load()
    keys_extra = {tuple(int(c) for c in k[:3]) for k in extra_keys}

    if bg_mode == "alpha":
        if keys_extra or any(px[i, j][:3] == (248, 0, 248) for j in range(h) for i in range(w)):
            strip = {(248, 0, 248), *keys_extra}
            for j in range(h):
                for i in range(w):
                    if px[i, j][:3] in strip:
                        px[i, j] = (0, 0, 0, 0)
        return crop

    if bg_mode == "magenta_exact":
        strip = {(255, 0, 255), (248, 0, 248), *keys_extra}
        for j in range(h):
            for i in range(w):
                if px[i, j][:3] in strip:
                    px[i, j] = (0, 0, 0, 0)
        return crop

    if bg_mode == "magenta_flood":
        return _flood_transparent(crop, {(255, 0, 255), (248, 0, 248), *keys_extra})

    if bg_mode == "mdhc_flood":
        return _flood_transparent(crop, {(255, 255, 255), (254, 254, 254), (168, 203, 177), (248, 248, 248), (248, 0, 248), *keys_extra})

    if bg_mode == "mdhc_white":
        strip = {(255, 255, 255), (254, 254, 254), (248, 0, 248), *keys_extra}
        for j in range(h):
            for i in range(w):
                if px[i, j][:3] in strip:
                    px[i, j] = (0, 0, 0, 0)
        return crop

    if bg_mode == "mcgfx_zebra_magenta":
        _strip_zebra_filler_tiles(crop)
        strip = {(248, 248, 168), (255, 0, 255), (248, 0, 248), *keys_extra}
        for j in range(h):
            for i in range(w):
                if px[i, j][:3] in strip:
                    px[i, j] = (0, 0, 0, 0)
        return crop

    if bg_mode == "mcgfx_zebra_flood":
        _strip_zebra_filler_tiles(crop)
        _flood_transparent(crop, {(248, 248, 168), (255, 0, 255), (248, 0, 248), *keys_extra})
        for j in range(h):
            for i in range(w):
                if px[i, j][:3] in ((248, 0, 248), (255, 0, 255), (248, 248, 168)):
                    px[i, j] = (0, 0, 0, 0)
        return crop

    if bg_mode == "mcgfx_solid":
        _strip_zebra_filler_tiles(crop)
        strip = {(248, 248, 168), (255, 0, 255), (248, 0, 248), *keys_extra}
        for j in range(h):
            for i in range(w):
                if px[i, j][:3] in strip:
                    px[i, j] = (0, 0, 0, 0)
        return crop

    if bg_mode == "mcgfx_exact":
        _strip_zebra_filler_tiles(crop)
        strip = {(248, 248, 168), (255, 0, 255), (248, 0, 248), *keys_extra}
        for j in range(h):
            for i in range(w):
                if px[i, j][:3] in strip:
                    px[i, j] = (0, 0, 0, 0)
        return crop

    raise ValueError(f"Unknown bg_mode: {bg_mode!r}")


def _infer_bg_mode(src: Image.Image, box: Sequence[int]) -> str:
    if src.mode == "RGBA":
        x, y, w, h = (int(v) for v in box)
        crop = src.crop((x, y, x + w, y + h))
        if any(p[3] == 0 for p in _iter_rgba(crop)):
            return "alpha"
    x, y, w, h = (int(v) for v in box)
    crop = src.crop((x, y, x + w, y + h)).convert("RGB")
    colors = set(crop.get_flattened_data() if hasattr(crop, "get_flattened_data") else crop.getdata())
    if (255, 0, 255) in colors:
        return "magenta_exact"
    if (248, 248, 168) in colors and (248, 0, 248) in colors:
        return "mcgfx_exact"
    if (248, 0, 248) in colors:
        return "mcgfx_exact"
    if (255, 255, 255) in colors and crop.getpixel((0, 0)) == (255, 255, 255):
        return "mdhc_flood"
    return "alpha"


def rebuild_entry_image(doc: dict[str, Any], entry: dict[str, Any]) -> Image.Image:
    """Rebuild an entry's 1:1 RGBA sprite/tile assembly from its source sheet and rebuild_spec."""
    src_path = resolve_source_sheet_path(doc, str(entry.get("source_sheet", "")))
    if src_path is None:
        raise ValueError(f"Cannot resolve on-disk source_sheet for entry {entry.get('id')!r}: {entry.get('source_sheet')!r}")

    bbox = [int(v) for v in entry["bbox"]]
    x, y, w, h = bbox
    spec = entry.get("rebuild_spec") if isinstance(entry.get("rebuild_spec"), dict) else {}

    with Image.open(src_path) as src:
        bg_mode = str(spec.get("bg_mode") or _infer_bg_mode(src, bbox))
        extra_keys = spec.get("extra_keys") or ()
        assembly = str(spec.get("assembly") or "crop")

        if assembly == "mirror_h":
            half = clean_sheet_crop(src, (x, y, w // 2, h), bg_mode, extra_keys)
            canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            canvas.paste(half, (0, 0))
            canvas.paste(half.transpose(Image.Transpose.FLIP_LEFT_RIGHT), (w // 2, 0))
            return canvas

        if assembly == "mirror_v":
            half = clean_sheet_crop(src, (x, y, w, h // 2), bg_mode, extra_keys)
            canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            canvas.paste(half, (0, 0))
            canvas.paste(half.transpose(Image.Transpose.FLIP_TOP_BOTTOM), (0, h // 2))
            return canvas

        if assembly == "subtile_center" and isinstance(spec.get("subtile_box"), list) and len(spec["subtile_box"]) == 4:
            sub = clean_sheet_crop(src, spec["subtile_box"], bg_mode, extra_keys)
            canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            ox = max(0, (w - sub.width) // 2)
            oy = max(0, (h - sub.height) // 2)
            canvas.paste(sub, (ox, oy), sub)
            return canvas

        if assembly == "paste_slices" and isinstance(spec.get("slices"), list):
            canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            for sl in spec["slices"]:
                part = clean_sheet_crop(src, sl["box"], bg_mode, extra_keys)
                if sl.get("flip_h"):
                    part = part.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
                if sl.get("flip_v"):
                    part = part.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
                dx, dy = (int(v) for v in sl["dest"])
                canvas.paste(part, (dx, dy), part)
            return canvas

        return clean_sheet_crop(src, bbox, bg_mode, extra_keys)


def audit_image_alignment(
    img: Image.Image,
    *,
    symmetry_mode: str,
    expected_size: tuple[int, int] | None = None,
) -> tuple[list[str], dict[str, Any]]:
    """Audit pixel alignment, magenta transparency bleed, outer padding, and symmetry."""
    errors: list[str] = []
    rgba = img.convert("RGBA") if img.mode != "RGBA" else img
    w, h = rgba.size
    if w <= 0 or h <= 0 or w % 8 != 0 or h % 8 != 0:
        errors.append(f"image size {rgba.size} must be positive multiples of 8")
    if expected_size is not None and rgba.size != expected_size:
        errors.append(f"image size {rgba.size} != expected {expected_size}")

    px = _iter_rgba(rgba)
    magenta_px = sum(1 for r, g, b, a in px if a > 0 and (r, g, b) == (248, 0, 248))
    if magenta_px > 0:
        errors.append(f"{magenta_px} opaque magenta (248,0,248) bleed pixel(s)")

    bbox = rgba.getbbox()
    if bbox is None:
        errors.append("rebuilt image is completely transparent")
        return errors, {"margins": None, "magenta_px": magenta_px, "h_sym": 0.0, "v_sym": 0.0}

    x0, y0, x1, y1 = bbox
    margins = (x0, y0, w - x1, h - y1)
    h_sym, v_sym = compute_pixel_symmetry(rgba)

    if symmetry_mode == "full":
        if any(m >= 8 for m in margins):
            errors.append(f"symmetry_mode='full' has >=8px blank outer padding {margins}")
    elif symmetry_mode == "mirror_h_half":
        if h_sym < 0.90:
            errors.append(f"symmetry_mode='mirror_h_half' has low h_sym={h_sym:.3f} (<0.90)")
    elif symmetry_mode == "mirror_v_half":
        if v_sym < 0.90:
            errors.append(f"symmetry_mode='mirror_v_half' has low v_sym={v_sym:.3f} (<0.90)")
    elif symmetry_mode == "subtile_8px":
        if max(margins) >= max(w, h):
            errors.append(f"symmetry_mode='subtile_8px' invalid margins {margins}")
    else:
        errors.append(f"unknown symmetry_mode {symmetry_mode!r}")

    return errors, {"margins": margins, "magenta_px": magenta_px, "h_sym": h_sym, "v_sym": v_sym}


def audit_catalog_doc(
    doc: dict[str, Any],
    *,
    name: str = "<catalog>",
    base_dir: Path | None = None,
    check_png: bool = True,
    check_source_bounds: bool = True,
) -> dict[str, Any]:
    """Run strict schema, source-bounds, pixel alignment, magenta-bleed, and symmetry audit."""
    errors = validate_catalog_doc(doc, require_existing_png=False, base_dir=base_dir)
    if name:
        errors = [f"{name}: {e}" for e in errors]
    entries = extract_catalog_entries(doc)
    source_size_cache: dict[Path, tuple[int, int]] = {}
    mode_counts: dict[str, int] = {}

    for idx, entry in enumerate(entries):
        if not isinstance(entry, dict):
            continue
        eid = entry.get("id", f"index[{idx}]")
        tag = f"{name}:{eid}"

        sym_mode = entry.get("symmetry_mode")
        if sym_mode not in VALID_SYMMETRY_MODES:
            errors.append(f"{tag}: missing or invalid 'symmetry_mode' ({sym_mode!r})")
            sym_mode = "full"
        else:
            mode_counts[sym_mode] = mode_counts.get(sym_mode, 0) + 1

        al_note = entry.get("alignment_note")
        if not isinstance(al_note, str) or not al_note.strip():
            errors.append(f"{tag}: missing or empty 'alignment_note'")

        bbox = entry.get("bbox")
        tile_dims = entry.get("tile_dims")

        if check_source_bounds and isinstance(bbox, list) and len(bbox) == 4:
            src_path = resolve_source_sheet_path(doc, str(entry.get("source_sheet", "")))
            if src_path is not None:
                if src_path not in source_size_cache:
                    with Image.open(src_path) as sim:
                        source_size_cache[src_path] = sim.size
                sw, sh = source_size_cache[src_path]
                x, y, w, h = bbox
                if x < 0 or y < 0 or x + w > sw or y + h > sh:
                    errors.append(f"{tag}: bbox {bbox} exceeds source_sheet {src_path.name} size {(sw, sh)}")

        if check_png and isinstance(entry.get("rebuilt_png"), str) and entry["rebuilt_png"].strip():
            png_path = resolve_rebuilt_png(entry, base_dir=base_dir)
            if not png_path.is_file():
                errors.append(f"{tag}: missing rebuilt_png {png_path}")
            else:
                try:
                    with Image.open(png_path) as im:
                        exp = (int(tile_dims[0]) * 8, int(tile_dims[1]) * 8) if isinstance(tile_dims, list) and len(tile_dims) == 2 else None
                        img_errs, _ = audit_image_alignment(im, symmetry_mode=sym_mode, expected_size=exp)
                        for e in img_errs:
                            errors.append(f"{tag}: {e}")
                except OSError as exc:
                    errors.append(f"{tag}: unreadable rebuilt_png {png_path}: {exc}")

    return {
        "catalog": name,
        "entries": len(entries),
        "symmetry_modes": mode_counts,
        "passed": len(errors) == 0,
        "errors": errors,
    }


def resolve_catalog_path(catalog_ref: str | Path, catalog_dir: Path = DEFAULT_CATALOG_DIR) -> Path:
    """Resolve a catalog name (e.g. 'interiors_catalog') or path to a JSON file."""
    p = Path(catalog_ref)
    if p.is_file():
        return p
    for cand_name in (str(catalog_ref), f"{catalog_ref}.json", f"{catalog_ref}_catalog.json"):
        cand = catalog_dir / cand_name
        if cand.is_file():
            return cand
    raise FileNotFoundError(f"Cannot resolve catalog {catalog_ref!r} under {catalog_dir}")


def _save_catalog_doc(path: Path, doc: dict[str, Any]) -> None:
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


def _find_entry(doc: dict[str, Any], entry_id: str) -> dict[str, Any]:
    for entry in extract_catalog_entries(doc):
        if isinstance(entry, dict) and entry.get("id") == entry_id:
            return entry
    raise KeyError(f"Entry id {entry_id!r} not found in catalog")


def rebuild_catalog_entry(
    catalog_ref: str | Path,
    entry_id: str,
    *,
    catalog_dir: Path = DEFAULT_CATALOG_DIR,
) -> dict[str, Any]:
    """Rebuild one entry's PNG from source_sheet + bbox and refresh its h_sym/v_sym metadata."""
    cpath = resolve_catalog_path(catalog_ref, catalog_dir)
    doc = json.loads(cpath.read_text(encoding="utf-8"))
    entry = _find_entry(doc, entry_id)
    img = rebuild_entry_image(doc, entry)
    out_png = resolve_rebuilt_png(entry)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png)
    h_sym, v_sym = compute_pixel_symmetry(img)
    if "h_sym" in entry:
        entry["h_sym"] = h_sym
    if "v_sym" in entry:
        entry["v_sym"] = v_sym
    _save_catalog_doc(cpath, doc)
    return {"catalog": cpath.stem, "id": entry_id, "rebuilt_png": str(out_png), "bbox": entry["bbox"], "h_sym": h_sym, "v_sym": v_sym}


def nudge_catalog_entry(
    catalog_ref: str | Path,
    entry_id: str,
    dx: int,
    dy: int,
    dw: int,
    dh: int,
    *,
    catalog_dir: Path = DEFAULT_CATALOG_DIR,
    rebuild: bool = True,
) -> dict[str, Any]:
    """Adjust bbox (and subtile_box when present) by dx,dy,dw,dh, validate 8px grid, and rebuild PNG."""
    cpath = resolve_catalog_path(catalog_ref, catalog_dir)
    doc = json.loads(cpath.read_text(encoding="utf-8"))
    entry = _find_entry(doc, entry_id)
    old_bbox = [int(v) for v in entry["bbox"]]
    new_bbox = [old_bbox[0] + dx, old_bbox[1] + dy, old_bbox[2] + dw, old_bbox[3] + dh]
    nx, ny, nw, nh = new_bbox
    if nw <= 0 or nh <= 0 or any(v % 8 != 0 for v in new_bbox):
        raise ValueError(f"Nudged bbox {new_bbox} for {entry_id!r} must have positive 8px-aligned values")
    if nx < 0 or ny < 0:
        raise ValueError(f"Nudged bbox {new_bbox} for {entry_id!r} cannot have negative coordinates")

    src_path = resolve_source_sheet_path(doc, str(entry.get("source_sheet", "")))
    if src_path is not None:
        with Image.open(src_path) as sim:
            if nx + nw > sim.width or ny + nh > sim.height:
                raise ValueError(f"Nudged bbox {new_bbox} exceeds {src_path.name} size {sim.size}")

    entry["bbox"] = new_bbox
    entry["tile_dims"] = [nw // 8, nh // 8]
    spec = entry.get("rebuild_spec")
    if isinstance(spec, dict) and isinstance(spec.get("subtile_box"), list) and len(spec["subtile_box"]) == 4:
        sb = spec["subtile_box"]
        spec["subtile_box"] = [int(sb[0]) + dx, int(sb[1]) + dy, max(1, int(sb[2]) + dw), max(1, int(sb[3]) + dh)]

    res: dict[str, Any] = {
        "catalog": cpath.stem,
        "id": entry_id,
        "old_bbox": old_bbox,
        "new_bbox": new_bbox,
        "tile_dims": entry["tile_dims"],
    }
    if rebuild:
        img = rebuild_entry_image(doc, entry)
        out_png = resolve_rebuilt_png(entry)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        img.save(out_png)
        h_sym, v_sym = compute_pixel_symmetry(img)
        if "h_sym" in entry:
            entry["h_sym"] = h_sym
        if "v_sym" in entry:
            entry["v_sym"] = v_sym
        res["rebuilt_png"] = str(out_png)
        res["h_sym"] = h_sym
        res["v_sym"] = v_sym

    _save_catalog_doc(cpath, doc)
    return res


def _encode_png_data_uri(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def build_catalog_picker_html(
    catalog_dir: Path = DEFAULT_CATALOG_DIR,
    out_path: Path = DEFAULT_PICKER_PATH,
) -> dict[str, Any]:
    """Generate a self-contained offline file:// HTML catalog inspector, nudger, and palette picker."""
    import io

    catalogs = load_all_catalogs(catalog_dir, validate=False)
    sheet_blobs: dict[str, dict[str, Any]] = {}
    path_to_sheet_key: dict[str, str] = {}
    rebuilt_blobs: dict[str, str] = {}
    items: list[dict[str, Any]] = []

    for cname, doc in sorted(catalogs.items()):
        for entry in extract_catalog_entries(doc):
            if not isinstance(entry, dict) or not entry.get("id"):
                continue
            eid = str(entry["id"])
            item_key = f"{cname}::{eid}"
            src_str = str(entry.get("source_sheet", ""))
            src_path = resolve_source_sheet_path(doc, src_str)
            sheet_key = ""
            if src_path is not None:
                real_key = str(src_path.resolve())
                if real_key not in path_to_sheet_key:
                    sheet_key = f"sheet_{len(path_to_sheet_key)}"
                    path_to_sheet_key[real_key] = sheet_key
                    raw_b64 = base64.b64encode(src_path.read_bytes()).decode("ascii")
                    with Image.open(src_path) as sim:
                        sw, sh = sim.size
                    sheet_blobs[sheet_key] = {
                        "name": src_path.name,
                        "width": sw,
                        "height": sh,
                        "uri": f"data:image/png;base64,{raw_b64}",
                    }
                else:
                    sheet_key = path_to_sheet_key[real_key]

            png_path = resolve_rebuilt_png(entry) if isinstance(entry.get("rebuilt_png"), str) else None
            if png_path is not None and png_path.is_file():
                rebuilt_blobs[item_key] = "data:image/png;base64," + base64.b64encode(png_path.read_bytes()).decode("ascii")
            elif src_path is not None:
                try:
                    img = rebuild_entry_image(doc, entry)
                    buf = io.BytesIO()
                    img.save(buf, format="PNG")
                    rebuilt_blobs[item_key] = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
                except Exception:
                    pass

            items.append({
                "key": item_key,
                "catalog": cname,
                "id": eid,
                "system": entry.get("system", ""),
                "category": entry.get("category", ""),
                "name": entry.get("name", eid),
                "source_sheet": src_str,
                "sheet_key": sheet_key,
                "bbox": entry.get("bbox", [0, 0, 16, 16]),
                "tile_dims": entry.get("tile_dims", [2, 2]),
                "h_sym": entry.get("h_sym"),
                "v_sym": entry.get("v_sym"),
                "symmetry_mode": entry.get("symmetry_mode", ""),
                "alignment_note": entry.get("alignment_note", ""),
                "alttp_target_classes": entry.get("alttp_target_classes", []),
                "notes": entry.get("notes", ""),
                "rebuild_spec": entry.get("rebuild_spec"),
            })

    payload = json.dumps(
        {
            "catalogs": sorted(catalogs.keys()),
            "items": items,
            "sheets": sheet_blobs,
            "rebuilt": rebuilt_blobs,
        },
        separators=(",", ":"),
    ).replace("</", "<\\/")

    html_doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Oracle of Secrets — MCGFX Object Catalog Picker</title>
<style>
  :root {{
    --bg: #0f131a; --panel: #171d27; --panel2: #1f2735; --border: #2d384b;
    --text: #e6edf7; --muted: #8ea0ba; --accent: #52c7ff; --good: #4ade80; --warn: #fbbf24;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: var(--bg); color: var(--text); height: 100vh; display: flex; flex-direction: column; }}
  header {{ padding: 10px 14px; background: var(--panel); border-bottom: 1px solid var(--border); display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
  header h1 {{ font-size: 15px; margin: 0 10px 0 0; color: var(--accent); }}
  input, select, button {{ background: var(--panel2); color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 5px 9px; font-size: 12px; }}
  button {{ cursor: pointer; }}
  button:hover {{ border-color: var(--accent); }}
  button.active {{ background: #1e3b55; border-color: var(--accent); color: #fff; }}
  .presets {{ display: flex; flex-wrap: wrap; gap: 5px; padding: 7px 14px; background: #131922; border-bottom: 1px solid var(--border); align-items: center; }}
  .preset-btn {{ font-size: 11px; padding: 3px 9px; border-radius: 999px; }}
  .stats {{ margin-left: auto; font-size: 12px; color: var(--muted); }}
  .layout {{ flex: 1; min-height: 0; display: grid; grid-template-columns: 1fr 440px; }}
  .grid-pane {{ overflow: auto; padding: 12px; display: grid; grid-template-columns: repeat(auto-fill, minmax(176px, 1fr)); gap: 10px; align-content: start; }}
  .card {{ background: var(--panel); border: 1px solid var(--border); border-radius: 8px; padding: 8px; display: flex; flex-direction: column; gap: 6px; cursor: pointer; }}
  .card.selected {{ border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent); }}
  .thumb-wrap {{ height: 92px; display: flex; align-items: center; justify-content: center; border-radius: 6px; overflow: hidden;
    background-image: linear-gradient(45deg,#1d2330 25%,transparent 25%),linear-gradient(-45deg,#1d2330 25%,transparent 25%),linear-gradient(45deg,transparent 75%,#1d2330 75%),linear-gradient(-45deg,transparent 75%,#1d2330 75%);
    background-size: 16px 16px; background-position: 0 0,0 8px,8px -8px,-8px 0; background-color: #141922; }}
  .thumb-wrap img {{ image-rendering: pixelated; max-width: 100%; max-height: 86px; transform: scale(1.5); }}
  .card-title {{ font-size: 12px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .card-sub {{ font-size: 10px; color: var(--muted); font-family: ui-monospace, SFMono-Regular, Menlo, monospace; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .badges {{ display: flex; gap: 4px; flex-wrap: wrap; align-items: center; }}
  .badge {{ font-size: 10px; padding: 1px 5px; border-radius: 4px; background: var(--panel2); border: 1px solid var(--border); color: var(--muted); }}
  .badge.sym {{ color: var(--good); }}
  .card-foot {{ display: flex; justify-content: space-between; align-items: center; gap: 4px; margin-top: auto; }}
  .side-pane {{ border-left: 1px solid var(--border); background: var(--panel); display: flex; flex-direction: column; min-height: 0; overflow: auto; padding: 12px; gap: 10px; }}
  .canvas-box {{ background: #10141c; border: 1px solid var(--border); border-radius: 8px; padding: 10px; display: flex; justify-content: center; align-items: center; min-height: 220px; overflow: auto; }}
  canvas {{ image-rendering: pixelated; }}
  .toolbar {{ display: flex; flex-wrap: wrap; gap: 5px; align-items: center; }}
  .nudge-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; background: var(--panel2); padding: 8px; border-radius: 8px; border: 1px solid var(--border); }}
  .nudge-col {{ display: flex; flex-direction: column; gap: 3px; align-items: center; font-size: 11px; }}
  .nudge-col input {{ width: 100%; text-align: center; padding: 3px; }}
  .nudge-btns {{ display: flex; gap: 3px; width: 100%; }}
  .nudge-btns button {{ flex: 1; padding: 2px 4px; font-size: 11px; }}
  pre.cmd {{ margin: 0; padding: 7px; background: #0b0e14; border: 1px solid var(--border); border-radius: 6px; font-size: 11px; overflow-x: auto; white-space: pre-wrap; word-break: break-all; }}
  .basket {{ border-top: 1px solid var(--border); padding-top: 8px; display: flex; flex-direction: column; gap: 6px; }}
  .basket-list {{ max-height: 150px; overflow: auto; display: flex; flex-direction: column; gap: 4px; }}
  .basket-row {{ display: flex; align-items: center; justify-content: space-between; gap: 6px; background: var(--panel2); padding: 4px 7px; border-radius: 5px; font-size: 11px; }}
  .meta-line {{ font-size: 11px; color: var(--muted); line-height: 1.4; }}
</style>
</head>
<body>
<header>
  <h1>MCGFX Object Catalog Picker</h1>
  <input id="q" type="search" placeholder="Search id, name, class, notes..." style="width:220px" />
  <select id="fCatalog"><option value="">All catalogs</option></select>
  <select id="fSystem"><option value="">All systems</option></select>
  <select id="fCategory"><option value="">All categories</option></select>
  <select id="fSym"><option value="">All symmetry modes</option></select>
  <select id="fSheet"><option value="">All source sheets</option></select>
  <div class="stats" id="stats">Loading...</div>
</header>
<div class="presets" id="presets"></div>
<div class="layout">
  <div class="grid-pane" id="grid"></div>
  <aside class="side-pane">
    <div id="inspTitle" style="font-weight:700;font-size:14px;">Select an object</div>
    <div class="meta-line" id="inspMeta">Click any card on the left to inspect pixels, grids, symmetry, or nudge bbox.</div>
    <div class="toolbar">
      <label style="font-size:11px">Zoom
        <select id="zoomSel"><option value="2">2x</option><option value="3">3x</option><option value="4" selected>4x</option><option value="6">6x</option><option value="8">8x</option></select>
      </label>
      <button id="btnGrid8" class="active">8x8 Grid</button>
      <button id="btnGrid16" class="active">16x16 Grid</button>
      <button id="btnCtx">Sheet Context</button>
      <button id="btnMirH">Mirror H</button>
      <button id="btnMirV">Mirror V</button>
      <button id="btnBg">Checker BG</button>
    </div>
    <div class="canvas-box"><canvas id="cv" width="128" height="128"></canvas></div>
    <div class="nudge-grid">
      <div class="nudge-col"><label>dx</label><input id="dx" type="number" step="8" value="0" /><div class="nudge-btns"><button data-k="dx" data-d="-8">-8</button><button data-k="dx" data-d="8">+8</button></div></div>
      <div class="nudge-col"><label>dy</label><input id="dy" type="number" step="8" value="0" /><div class="nudge-btns"><button data-k="dy" data-d="-8">-8</button><button data-k="dy" data-d="8">+8</button></div></div>
      <div class="nudge-col"><label>dw</label><input id="dw" type="number" step="8" value="0" /><div class="nudge-btns"><button data-k="dw" data-d="-8">-8</button><button data-k="dw" data-d="8">+8</button></div></div>
      <div class="nudge-col"><label>dh</label><input id="dh" type="number" step="8" value="0" /><div class="nudge-btns"><button data-k="dh" data-d="-8">-8</button><button data-k="dh" data-d="8">+8</button></div></div>
    </div>
    <div class="toolbar">
      <button id="btnResetNudge">Reset Nudge</button>
      <button id="btnAddBasket">+ Add to Basket</button>
      <button id="btnCopyCli">Copy --nudge CLI</button>
      <button id="btnCopyJson">Copy JSON Snippet</button>
    </div>
    <pre class="cmd" id="cliBox"></pre>
    <pre class="cmd" id="jsonBox"></pre>
    <div class="basket">
      <div class="toolbar">
        <strong style="font-size:12px">Room Palette Basket (<span id="basketCount">0</span>)</strong>
        <button id="btnCopyBasket">Copy Basket JSON</button>
        <button id="btnDlBasket">Download JSON</button>
        <button id="btnClearBasket">Clear</button>
      </div>
      <div class="basket-list" id="basketList"></div>
    </div>
  </aside>
</div>
<script id="catalog-data" type="application/json">{payload}</script>
<script>
const DATA = JSON.parse(document.getElementById("catalog-data").textContent);
const ITEMS = DATA.items;
const SHEETS = DATA.sheets;
const REBUILT = DATA.rebuilt;
const SHEET_IMG_CACHE = {{}};
const REBUILT_IMG_CACHE = {{}};

const PRESETS = [
  ["All", () => true],
  ["Doors", i => /door|gate|arch/i.test(i.category + " " + i.alttp_target_classes.join(" "))],
  ["Stairs", i => /stair|ladder|step/i.test(i.category + " " + i.name + " " + i.alttp_target_classes.join(" "))],
  ["Locks", i => /lock|key|seal|switch/i.test(i.category + " " + i.name + " " + i.alttp_target_classes.join(" "))],
  ["Rocks", i => /rock|boulder|cliff|cave|ledge/i.test(i.category + " " + i.name + " " + i.alttp_target_classes.join(" "))],
  ["Blocks", i => /block|pillar|statue|push/i.test(i.category + " " + i.name + " " + i.alttp_target_classes.join(" "))],
  ["Floors", i => /floor|carpet|rug|tile/i.test(i.category + " " + i.name + " " + i.alttp_target_classes.join(" "))],
  ["Furniture", i => /furniture|bed|table|hearth|shelf|bookcase|pot|barrel|counter/i.test(i.category + " " + i.name)],
  ["Architecture", i => /wall|arch|pillar|statue|crest|window/i.test(i.category + " " + i.name)],
  ["LW Houses", i => /minish_inside_0[1-5]|Interior[2345]\\.png|0x10[14789]|0x11[9A]/i.test(i.source_sheet + " " + i.notes + " " + i.alttp_target_classes.join(" "))]
];

let state = {{
  preset: "All",
  selectedKey: ITEMS[0] ? ITEMS[0].key : null,
  zoom: 4, grid8: true, grid16: true, ctx: false, mirH: false, mirV: false, checker: true,
  nudge: {{ dx: 0, dy: 0, dw: 0, dh: 0 }},
  basket: new Map()
}};

const el = id => document.getElementById(id);

function populateSelect(sel, vals) {{
  const cur = sel.value;
  const first = sel.options[0].text;
  sel.innerHTML = `<option value="">${{first}}</option>` + vals.map(v => `<option value="${{v}}">${{v}}</option>`).join("");
  if (vals.includes(cur)) sel.value = cur;
}}

populateSelect(el("fCatalog"), [...new Set(ITEMS.map(i => i.catalog))].sort());
populateSelect(el("fSystem"), [...new Set(ITEMS.map(i => i.system).filter(Boolean))].sort());
populateSelect(el("fCategory"), [...new Set(ITEMS.map(i => i.category).filter(Boolean))].sort());
populateSelect(el("fSym"), [...new Set(ITEMS.map(i => i.symmetry_mode).filter(Boolean))].sort());
populateSelect(el("fSheet"), [...new Set(ITEMS.map(i => i.source_sheet).filter(Boolean))].sort());

function renderPresets() {{
  el("presets").innerHTML = PRESETS.map(([name]) =>
    `<button class="preset-btn ${{state.preset===name?'active':''}}" data-preset="${{name}}">${{name}}</button>`
  ).join("");
  el("presets").querySelectorAll("button").forEach(b => b.onclick = () => {{
    state.preset = b.dataset.preset;
    renderPresets();
    renderGrid();
  }});
}}

function filteredItems() {{
  const q = el("q").value.trim().toLowerCase();
  const fc = el("fCatalog").value, fs = el("fSystem").value, fcat = el("fCategory").value, fsym = el("fSym").value, fsh = el("fSheet").value;
  const pfn = (PRESETS.find(p => p[0] === state.preset) || PRESETS[0])[1];
  return ITEMS.filter(i => {{
    if (fc && i.catalog !== fc) return false;
    if (fs && i.system !== fs) return false;
    if (fcat && i.category !== fcat) return false;
    if (fsym && i.symmetry_mode !== fsym) return false;
    if (fsh && i.source_sheet !== fsh) return false;
    if (!pfn(i)) return false;
    if (q) {{
      const hay = `${{i.id}} ${{i.name}} ${{i.category}} ${{i.source_sheet}} ${{i.notes}} ${{i.alignment_note}} ${{i.alttp_target_classes.join(" ")}}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }}
    return true;
  }});
}}

function renderGrid() {{
  const list = filteredItems();
  el("stats").textContent = `${{list.length}} / ${{ITEMS.length}} entries`;
  const maxShow = 400;
  const slice = list.slice(0, maxShow);
  el("grid").innerHTML = slice.map(i => {{
    const src = REBUILT[i.key] || "";
    const inB = state.basket.has(i.key);
    return `<div class="card ${{state.selectedKey===i.key?'selected':''}}" data-key="${{i.key}}">
      <div class="thumb-wrap">${{src ? `<img src="${{src}}" loading="lazy" alt="${{i.id}}" />` : `<span class="badge">no png</span>`}}</div>
      <div class="card-title" title="${{i.name}}">${{i.name}}</div>
      <div class="card-sub">${{i.id}} · ${{i.catalog.replace('_catalog','')}}</div>
      <div class="badges">
        <span class="badge">${{i.tile_dims[0]}}x${{i.tile_dims[1]}}</span>
        ${{i.symmetry_mode ? `<span class="badge sym">${{i.symmetry_mode}}</span>` : ""}}
      </div>
      <div class="card-foot">
        <span class="card-sub">${{(i.alttp_target_classes||[]).slice(0,2).join(",")}}</span>
        <button data-bkey="${{i.key}}" style="padding:2px 6px;font-size:11px">${{inB?"✓":"+"}}</button>
      </div>
    </div>`;
  }}).join("") + (list.length > maxShow ? `<div class="meta-line" style="grid-column:1/-1">Showing first ${{maxShow}} of ${{list.length}} matches; refine search or filters to view remaining entries.</div>` : "");

  el("grid").querySelectorAll(".card").forEach(c => c.onclick = (ev) => {{
    if (ev.target && ev.target.dataset && ev.target.dataset.bkey) {{
      ev.stopPropagation();
      toggleBasket(ev.target.dataset.bkey);
      return;
    }}
    selectItem(c.dataset.key);
  }});
}}

function getSheetImage(sheetKey, cb) {{
  if (!sheetKey || !SHEETS[sheetKey]) return cb(null);
  if (SHEET_IMG_CACHE[sheetKey]) return SHEET_IMG_CACHE[sheetKey].complete ? cb(SHEET_IMG_CACHE[sheetKey]) : SHEET_IMG_CACHE[sheetKey].addEventListener("load", () => cb(SHEET_IMG_CACHE[sheetKey]), {{once:true}});
  const im = new Image();
  im.onload = () => cb(im);
  im.src = SHEETS[sheetKey].uri;
  SHEET_IMG_CACHE[sheetKey] = im;
}}

function getRebuiltImage(key, cb) {{
  if (!REBUILT[key]) return cb(null);
  if (REBUILT_IMG_CACHE[key]) return REBUILT_IMG_CACHE[key].complete ? cb(REBUILT_IMG_CACHE[key]) : REBUILT_IMG_CACHE[key].addEventListener("load", () => cb(REBUILT_IMG_CACHE[key]), {{once:true}});
  const im = new Image();
  im.onload = () => cb(im);
  im.src = REBUILT[key];
  REBUILT_IMG_CACHE[key] = im;
}}

function effectiveBbox(item) {{
  const [x, y, w, h] = item.bbox;
  return [
    x + (parseInt(el("dx").value, 10) || 0),
    y + (parseInt(el("dy").value, 10) || 0),
    Math.max(8, w + (parseInt(el("dw").value, 10) || 0)),
    Math.max(8, h + (parseInt(el("dh").value, 10) || 0))
  ];
}}

function selectItem(key) {{
  state.selectedKey = key;
  state.nudge = {{ dx: 0, dy: 0, dw: 0, dh: 0 }};
  ["dx","dy","dw","dh"].forEach(k => el(k).value = 0);
  renderGrid();
  renderInspector();
}}

function renderInspector() {{
  const item = ITEMS.find(i => i.key === state.selectedKey);
  if (!item) return;
  const dx = parseInt(el("dx").value, 10) || 0;
  const dy = parseInt(el("dy").value, 10) || 0;
  const dw = parseInt(el("dw").value, 10) || 0;
  const dh = parseInt(el("dh").value, 10) || 0;
  const nb = effectiveBbox(item);
  const td = [Math.round(nb[2]/8), Math.round(nb[3]/8)];

  el("inspTitle").textContent = `${{item.name}} (${{item.id}})`;
  el("inspMeta").textContent = `${{item.catalog}} · ${{item.source_sheet}} · sym=${{item.symmetry_mode||'unset'}} (H=${{item.h_sym??'?'}}, V=${{item.v_sym??'?'}}) · ${{item.alignment_note || item.notes}}`;
  el("cliBox").textContent = `python3 Scripts/Generate/mcgfx_object_catalog.py --nudge ${{item.catalog}} ${{item.id}} ${{dx}} ${{dy}} ${{dw}} ${{dh}}`;
  el("jsonBox").textContent = JSON.stringify({{
    id: item.id, catalog: item.catalog, bbox: nb, tile_dims: td,
    symmetry_mode: item.symmetry_mode, alttp_target_classes: item.alttp_target_classes
  }}, null, 2);

  const z = state.zoom;
  const cv = el("cv");
  const ctx = cv.getContext("2d");
  const drawFrame = (srcImg, isSheet) => {{
    const pad = state.ctx && isSheet ? 16 : 0;
    const cw = (nb[2] + pad * 2);
    const ch = (nb[3] + pad * 2);
    cv.width = cw * z;
    cv.height = ch * z;
    ctx.imageSmoothingEnabled = false;
    ctx.clearRect(0, 0, cv.width, cv.height);
    if (state.checker) {{
      for (let yy = 0; yy < cv.height; yy += 8) {{
        for (let xx = 0; xx < cv.width; xx += 8) {{
          ctx.fillStyle = ((xx/8 + yy/8) % 2 === 0) ? "#1b212d" : "#12161f";
          ctx.fillRect(xx, yy, 8, 8);
        }}
      }}
    }}
    if (srcImg) {{
      const off = document.createElement("canvas");
      off.width = cw; off.height = ch;
      const octx = off.getContext("2d");
      octx.imageSmoothingEnabled = false;
      if (isSheet) {{
        const sx = Math.max(0, nb[0] - pad), sy = Math.max(0, nb[1] - pad);
        const dx0 = sx - (nb[0] - pad), dy0 = sy - (nb[1] - pad);
        const sw = Math.min(srcImg.width - sx, cw - dx0), sh = Math.min(srcImg.height - sy, ch - dy0);
        if (sw > 0 && sh > 0) octx.drawImage(srcImg, sx, sy, sw, sh, dx0, dy0, sw, sh);
        const imd = octx.getImageData(0, 0, cw, ch);
        const d = imd.data;
        for (let i = 0; i < d.length; i += 4) {{
          if ((d[i] === 248 && d[i+1] === 0 && d[i+2] === 248) || (d[i] === 248 && d[i+1] === 248 && d[i+2] === 168)) {{
            d[i+3] = 0;
          }}
        }}
        octx.putImageData(imd, 0, 0);
      }} else {{
        octx.drawImage(srcImg, 0, 0, nb[2], nb[3]);
      }}
      if (state.mirH && !state.ctx) {{
        const halfW = Math.floor(nb[2] / 2);
        octx.save(); octx.translate(nb[2], 0); octx.scale(-1, 1);
        octx.clearRect(0, 0, halfW, nb[3]);
        octx.drawImage(off, 0, 0, halfW, nb[3], 0, 0, halfW, nb[3]);
        octx.restore();
      }}
      if (state.mirV && !state.ctx) {{
        const halfH = Math.floor(nb[3] / 2);
        octx.save(); octx.translate(0, nb[3]); octx.scale(1, -1);
        octx.clearRect(0, 0, nb[2], halfH);
        octx.drawImage(off, 0, 0, nb[2], halfH, 0, 0, nb[2], halfH);
        octx.restore();
      }}
      ctx.drawImage(off, 0, 0, cw * z, ch * z);
    }}
    if (state.grid8) {{
      ctx.strokeStyle = "rgba(255,255,255,0.22)";
      ctx.lineWidth = 1;
      for (let gx = 0; gx <= cw; gx += 8) {{ ctx.beginPath(); ctx.moveTo(gx*z+0.5, 0); ctx.lineTo(gx*z+0.5, cv.height); ctx.stroke(); }}
      for (let gy = 0; gy <= ch; gy += 8) {{ ctx.beginPath(); ctx.moveTo(0, gy*z+0.5); ctx.lineTo(cv.width, gy*z+0.5); ctx.stroke(); }}
    }}
    if (state.grid16) {{
      ctx.strokeStyle = "rgba(82,199,255,0.55)";
      ctx.lineWidth = 1;
      for (let gx = 0; gx <= cw; gx += 16) {{ ctx.beginPath(); ctx.moveTo(gx*z+0.5, 0); ctx.lineTo(gx*z+0.5, cv.height); ctx.stroke(); }}
      for (let gy = 0; gy <= ch; gy += 16) {{ ctx.beginPath(); ctx.moveTo(0, gy*z+0.5); ctx.lineTo(cv.width, gy*z+0.5); ctx.stroke(); }}
    }}
    if (state.ctx && isSheet) {{
      ctx.strokeStyle = "#fbbf24";
      ctx.lineWidth = 2;
      ctx.strokeRect(pad*z + 1, pad*z + 1, nb[2]*z - 2, nb[3]*z - 2);
    }}
  }};

  const nudged = (dx !== 0 || dy !== 0 || dw !== 0 || dh !== 0);
  if ((state.ctx || nudged) && item.sheet_key) {{
    getSheetImage(item.sheet_key, im => drawFrame(im, true));
  }} else {{
    getRebuiltImage(item.key, im => drawFrame(im, false));
  }}
}}

function toggleBasket(key) {{
  const item = ITEMS.find(i => i.key === key);
  if (!item) return;
  if (state.basket.has(key)) state.basket.delete(key);
  else state.basket.set(key, {{
    catalog: item.catalog, id: item.id, name: item.name, category: item.category,
    source_sheet: item.source_sheet,
    bbox: key === state.selectedKey ? effectiveBbox(item) : item.bbox,
    tile_dims: key === state.selectedKey ? effectiveBbox(item).slice(2).map(v => Math.round(v/8)) : item.tile_dims,
    symmetry_mode: item.symmetry_mode, alttp_target_classes: item.alttp_target_classes
  }});
  renderBasket();
  renderGrid();
}}

function renderBasket() {{
  const vals = [...state.basket.values()];
  el("basketCount").textContent = vals.length;
  el("basketList").innerHTML = vals.map(v =>
    `<div class="basket-row"><span><strong>${{v.id}}</strong> (${{v.category}}) [${{v.bbox.join(",")}}]</span><button data-rm="${{v.catalog}}::${{v.id}}" style="padding:1px 6px">x</button></div>`
  ).join("");
  el("basketList").querySelectorAll("button").forEach(b => b.onclick = () => {{ state.basket.delete(b.dataset.rm); renderBasket(); renderGrid(); }});
}}

["q","fCatalog","fSystem","fCategory","fSym","fSheet"].forEach(id => el(id).addEventListener("input", renderGrid));
el("zoomSel").onchange = () => {{ state.zoom = parseInt(el("zoomSel").value, 10); renderInspector(); }};
[["btnGrid8","grid8"],["btnGrid16","grid16"],["btnCtx","ctx"],["btnMirH","mirH"],["btnMirV","mirV"],["btnBg","checker"]].forEach(([bid, key]) => {{
  el(bid).onclick = () => {{ state[key] = !state[key]; el(bid).classList.toggle("active", state[key]); renderInspector(); }};
}});
["dx","dy","dw","dh"].forEach(k => el(k).addEventListener("input", renderInspector));
document.querySelectorAll("[data-k]").forEach(b => b.onclick = () => {{
  const inp = el(b.dataset.k);
  inp.value = (parseInt(inp.value, 10) || 0) + parseInt(b.dataset.d, 10);
  renderInspector();
}});
el("btnResetNudge").onclick = () => {{ ["dx","dy","dw","dh"].forEach(k => el(k).value = 0); renderInspector(); }};
el("btnAddBasket").onclick = () => {{ if (state.selectedKey) toggleBasket(state.selectedKey); }};
el("btnCopyCli").onclick = () => navigator.clipboard && navigator.clipboard.writeText(el("cliBox").textContent);
el("btnCopyJson").onclick = () => navigator.clipboard && navigator.clipboard.writeText(el("jsonBox").textContent);
el("btnCopyBasket").onclick = () => navigator.clipboard && navigator.clipboard.writeText(JSON.stringify([...state.basket.values()], null, 2));
el("btnDlBasket").onclick = () => {{
  const blob = new Blob([JSON.stringify([...state.basket.values()], null, 2)], {{type:"application/json"}});
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "mcgfx_room_palette_basket.json"; a.click();
}};
el("btnClearBasket").onclick = () => {{ state.basket.clear(); renderBasket(); renderGrid(); }};

renderPresets();
renderGrid();
renderInspector();
renderBasket();
</script>
</body>
</html>
"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_doc, encoding="utf-8")
    return {
        "picker_html": str(out_path),
        "bytes": len(html_doc.encode("utf-8")),
        "items": len(items),
        "embedded_sheets": len(sheet_blobs),
        "embedded_rebuilt": len(rebuilt_blobs),
    }


def _preprocess_nudge_argv(argv: list[str] | None) -> list[str]:
    args = list(sys.argv[1:] if argv is None else argv)
    # Allow negative ints after --nudge without triggering argparse option matching.
    if "--nudge" not in args:
        return args
    out: list[str] = []
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == "--nudge" and i + 6 < len(args):
            out.append(tok)
            for j in range(1, 7):
                val = args[i + j]
                out.append(f"__NEG__:{val}" if val.startswith("-") and val[1:].isdigit() else val)
            i += 7
            continue
        out.append(tok)
        i += 1
    return out


def _parse_int_token(tok: str) -> int:
    return int(tok[len("__NEG__:"):]) if tok.startswith("__NEG__:") else int(tok)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path, default=DEFAULT_CATALOG_DIR, help="Catalog directory")
    ap.add_argument("--catalog", default=None, help="Restrict validation/audit to one catalog name or path")
    ap.add_argument("--validate", action="store_true", help="Validate all object catalogs in --dir")
    ap.add_argument("--strict-png", action="store_true", help="Also verify rebuilt_png files exist and match tile_dims")
    ap.add_argument("--audit-alignment", action="store_true", help="Audit 8px alignment, magenta bleed, padding, and symmetry")
    ap.add_argument("--skip-png-audit", action="store_true", help="Skip rebuilt PNG checks during --audit-alignment")
    ap.add_argument("--nudge", nargs=6, metavar=("CATALOG", "ID", "DX", "DY", "DW", "DH"), help="Nudge entry bbox and rebuild PNG")
    ap.add_argument("--no-rebuild", action="store_true", help="Skip PNG rebuild on --nudge")
    ap.add_argument("--rebuild-entry", nargs=2, metavar=("CATALOG", "ID"), help="Rebuild one entry PNG from source sheet")
    ap.add_argument("--build-picker", action="store_true", help="Build offline standalone HTML catalog picker")
    ap.add_argument("--picker-out", type=Path, default=DEFAULT_PICKER_PATH, help="Output path for --build-picker")
    ap.add_argument("--summary", action="store_true", help="Print catalog summary")
    ap.add_argument("--json", action="store_true", help="Emit JSON output")
    args = ap.parse_args(_preprocess_nudge_argv(argv))

    if args.nudge:
        cat_ref, eid, dx_s, dy_s, dw_s, dh_s = args.nudge
        res = nudge_catalog_entry(
            cat_ref,
            eid,
            _parse_int_token(dx_s),
            _parse_int_token(dy_s),
            _parse_int_token(dw_s),
            _parse_int_token(dh_s),
            catalog_dir=args.dir,
            rebuild=not args.no_rebuild,
        )
        print(json.dumps(res, indent=2) if args.json else f"[ok] Nudged {res['catalog']}:{eid} {res['old_bbox']} -> {res['new_bbox']}")
        return 0

    if args.rebuild_entry:
        cat_ref, eid = args.rebuild_entry
        res = rebuild_catalog_entry(cat_ref, eid, catalog_dir=args.dir)
        print(json.dumps(res, indent=2) if args.json else f"[ok] Rebuilt {res['catalog']}:{eid} -> {res['rebuilt_png']}")
        return 0

    if args.build_picker:
        res = build_catalog_picker_html(args.dir, args.picker_out)
        print(json.dumps(res, indent=2) if args.json else f"[ok] Built picker {res['picker_html']} ({res['items']} items, {res['embedded_sheets']} sheets, {res['bytes']} bytes)")
        return 0

    if args.audit_alignment:
        if args.catalog:
            cpath = resolve_catalog_path(args.catalog, args.dir)
            selected = {cpath.stem: json.loads(cpath.read_text(encoding="utf-8"))}
        else:
            selected = load_all_catalogs(args.dir, validate=False)
        reports = [
            audit_catalog_doc(doc, name=cname, check_png=not args.skip_png_audit)
            for cname, doc in sorted(selected.items())
        ]
        failed = [r for r in reports if not r["passed"]]
        if args.json:
            print(json.dumps({"passed": not failed, "catalogs": reports}, indent=2))
        else:
            for r in reports:
                status = "ok" if r["passed"] else "FAIL"
                print(f"[{status}] {r['catalog']}: {r['entries']} entries, modes={r['symmetry_modes']}, errors={len(r['errors'])}")
                for err in r["errors"][:30]:
                    print(f"  - {err}", file=sys.stderr)
                if len(r["errors"]) > 30:
                    print(f"  ... ({len(r['errors']) - 30} more)", file=sys.stderr)
        return 1 if failed else 0

    try:
        if args.catalog:
            cpath = resolve_catalog_path(args.catalog, args.dir)
            doc = load_catalog(cpath, validate=args.validate or args.strict_png, require_existing_png=args.strict_png)
            catalogs = {cpath.stem: doc}
        else:
            catalogs = load_all_catalogs(
                args.dir,
                validate=args.validate or args.strict_png,
                require_existing_png=args.strict_png,
            )
    except ValueError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1

    rep = summarize_catalogs(catalogs)
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print(f"[ok] Loaded {len(catalogs)} MCGFX object catalog(s), {rep['total_entries']} entries from {args.dir}")
        for cname, info in rep["catalogs"].items():
            print(f"  {cname}: {info['entries']} entries across {info['sheets']} sheets -> {info['categories']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
