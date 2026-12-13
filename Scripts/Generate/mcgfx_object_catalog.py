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
  python3 Scripts/Generate/mcgfx_object_catalog.py --normalize-paths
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
VALIDATE_DIR = REPO / "Scripts/Validate"
for _import_dir in (SCRIPT_DIR, VALIDATE_DIR):
    if str(_import_dir) not in sys.path:
        sys.path.insert(0, str(_import_dir))

from collections import deque
import lz2 as lz2_mod  # noqa: E402
import mc_dungeon_kit as mck  # noqa: E402
from portable_donor_paths import (  # noqa: E402
    LegacyAbsolutePathWarning,
    default_afs_project,
    default_oracles_disasm,
    default_reflib,
    default_third_party,
    is_portable_path,
    is_portable_var_path,
    portable_donor_path,
    resolve_donor_path,
)

DEFAULT_CATALOG_DIR = REPO / "Data/graphics/mcgfx_catalog"

def _reference_source_dirs(
    reflib: Path | None = None,
    *,
    home: Path | None = None,
) -> tuple[Path, ...]:
    ref_root = (reflib if reflib is not None else default_reflib(home=home)) / "sources/documents-zelda"
    return (
        ref_root / "Graphics/MCGFX",
        ref_root / "SePH Folder/Christmas_Present_2/_MC Style",
        ref_root / "Graphics/oracle",
    )


REFERENCE_LIBRARY_ROOT = default_reflib() / "sources/documents-zelda"
REFERENCE_SOURCE_DIRS: tuple[Path, ...] = _reference_source_dirs()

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


def resolve_rebuilt_png(
    entry: dict[str, Any],
    *,
    base_dir: Path | None = None,
    repo_root: Path = REPO,
    reflib: Path | None = None,
    oracles_disasm: Path | None = None,
    third_party: Path | None = None,
    afs_project: Path | None = None,
    home: Path | None = None,
) -> Path:
    """Resolve an entry's `rebuilt_png` path cleanly (portable, absolute, or repo/base_dir relative)."""
    raw = str(entry["rebuilt_png"])
    if is_portable_var_path(raw) or raw == "~" or raw.startswith("~/"):
        return resolve_donor_path(
            raw,
            repo_root,
            reflib=reflib,
            oracles_disasm=oracles_disasm,
            third_party=third_party,
            afs_project=afs_project,
            home=home,
        )
    p = Path(raw)
    if p.is_absolute():
        return resolve_donor_path(
            raw,
            repo_root,
            reflib=reflib,
            oracles_disasm=oracles_disasm,
            third_party=third_party,
            afs_project=afs_project,
            home=home,
            warn_legacy_absolute=False,
        )
    if base_dir is not None and (base_dir / p).is_file():
        return base_dir / p
    return resolve_donor_path(
        raw,
        repo_root,
        reflib=reflib,
        oracles_disasm=oracles_disasm,
        third_party=third_party,
        afs_project=afs_project,
        home=home,
    )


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


def _sheet_inventory_paths(
    doc: dict[str, Any],
    *,
    repo_root: Path = REPO,
    reflib: Path | None = None,
    oracles_disasm: Path | None = None,
    third_party: Path | None = None,
    afs_project: Path | None = None,
    home: Path | None = None,
) -> dict[str, Path]:
    paths: dict[str, Path] = {}
    inv = doc.get("sheet_inventory")

    def _resolve(raw: str) -> Path:
        return resolve_donor_path(
            raw,
            repo_root,
            reflib=reflib,
            oracles_disasm=oracles_disasm,
            third_party=third_party,
            afs_project=afs_project,
            home=home,
        )

    if isinstance(inv, dict):
        for key, val in inv.items():
            if isinstance(val, dict) and isinstance(val.get("path"), str):
                raw = val["path"]
                p = _resolve(raw)
                paths[str(key)] = p
                paths[raw] = p
                paths[str(p)] = p
                paths[p.name] = p
            elif isinstance(val, list):
                for item in val:
                    if isinstance(item, dict) and isinstance(item.get("path"), str):
                        raw = item["path"]
                        p = _resolve(raw)
                        if isinstance(item.get("id"), str):
                            paths[item["id"]] = p
                        paths[raw] = p
                        paths[str(p)] = p
                        paths[p.name] = p
    elif isinstance(inv, list):
        for item in inv:
            if isinstance(item, dict) and isinstance(item.get("path"), str):
                raw = item["path"]
                p = _resolve(raw)
                if isinstance(item.get("id"), str):
                    paths[item["id"]] = p
                paths[raw] = p
                paths[str(p)] = p
                paths[p.name] = p
    return paths


def resolve_source_sheet_path(
    doc: dict[str, Any],
    source_sheet: str,
    *,
    repo_root: Path = REPO,
    reflib: Path | None = None,
    oracles_disasm: Path | None = None,
    third_party: Path | None = None,
    afs_project: Path | None = None,
    home: Path | None = None,
) -> Path | None:
    """Resolve a catalog entry's source_sheet string to a local file path, or None for virtual disasm sheets."""
    if not source_sheet or source_sheet.startswith("oracles-disasm:"):
        return None

    resolver_kwargs = {
        "repo_root": repo_root,
        "reflib": reflib,
        "oracles_disasm": oracles_disasm,
        "third_party": third_party,
        "afs_project": afs_project,
        "home": home,
    }
    inv_paths = _sheet_inventory_paths(doc, **resolver_kwargs)
    if source_sheet in inv_paths and inv_paths[source_sheet].is_file():
        return inv_paths[source_sheet]

    base = Path(source_sheet).name
    if base in inv_paths and inv_paths[base].is_file():
        return inv_paths[base]

    roots = doc.get("source_roots")
    if isinstance(roots, dict):
        for prefix, root_dir in roots.items():
            if source_sheet.startswith(f"{prefix}/"):
                root_path = resolve_donor_path(
                    str(root_dir),
                    repo_root,
                    reflib=reflib,
                    oracles_disasm=oracles_disasm,
                    third_party=third_party,
                    afs_project=afs_project,
                    home=home,
                )
                cand = root_path / source_sheet[len(prefix) + 1 :]
                if cand.is_file():
                    return cand

    direct_cand = resolve_donor_path(
        source_sheet,
        repo_root,
        reflib=reflib,
        oracles_disasm=oracles_disasm,
        third_party=third_party,
        afs_project=afs_project,
        home=home,
    )
    if direct_cand.is_file():
        return direct_cand
    if not is_portable_var_path(source_sheet) and not source_sheet.startswith("~"):
        raw_cand = Path(source_sheet)
        if not raw_cand.is_absolute() and raw_cand.is_file():
            return raw_cand

    for sdir in _reference_source_dirs(reflib=reflib, home=home):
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
                rot = int(sl.get("rot", 0)) % 360
                if rot == 90:
                    part = part.transpose(Image.Transpose.ROTATE_90)
                elif rot == 180:
                    part = part.transpose(Image.Transpose.ROTATE_180)
                elif rot == 270:
                    part = part.transpose(Image.Transpose.ROTATE_270)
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


_DEFAULT_WORKTREES_DIRNAME = "oracle-of-secrets-worktrees"


def _recover_pruned_worktree_path(
    raw: str,
    *,
    repo_root: Path,
    home: Path | None = None,
) -> str | None:
    """Map a missing sibling-worktree path to repo-relative form if the target exists in repo_root."""
    if raw.startswith("~/"):
        base_home = home if home is not None else Path.home()
        cand = base_home / raw[2:]
    elif raw.startswith("/"):
        cand = Path(raw)
    else:
        return None

    if cand.exists():
        return None

    repo_resolved = repo_root.resolve()
    worktree_dir_names = {f"{repo_resolved.name}-worktrees", _DEFAULT_WORKTREES_DIRNAME}
    parts = cand.parts
    for i, part in enumerate(parts):
        if part in worktree_dir_names and i + 2 < len(parts):
            rel_parts = parts[i + 2 :]
            if ".." in rel_parts:
                return None
            rel = Path(*rel_parts)
            if not rel.is_absolute() and (repo_resolved / rel).exists():
                return rel.as_posix()
    return None


def _portabilize_catalog_path(
    raw: str,
    *,
    repo_root: Path = REPO,
    reflib: Path | None = None,
    oracles_disasm: Path | None = None,
    third_party: Path | None = None,
    afs_project: Path | None = None,
    home: Path | None = None,
) -> str:
    if not raw or raw.startswith("oracles-disasm:"):
        return raw
    recovered = _recover_pruned_worktree_path(raw, repo_root=repo_root, home=home)
    if recovered is not None:
        return recovered
    return portable_donor_path(
        raw,
        repo_root,
        reflib=reflib,
        oracles_disasm=oracles_disasm,
        third_party=third_party,
        afs_project=afs_project,
        home=home,
    )


def normalize_catalog_paths(
    doc: dict[str, Any],
    *,
    repo_root: Path = REPO,
    reflib: Path | None = None,
    oracles_disasm: Path | None = None,
    third_party: Path | None = None,
    afs_project: Path | None = None,
    home: Path | None = None,
) -> int:
    """Rewrite absolute donor/source paths in a catalog doc to portable form in-place.

    Returns the number of path string fields modified.
    """
    kwargs = {
        "repo_root": repo_root,
        "reflib": reflib,
        "oracles_disasm": oracles_disasm,
        "third_party": third_party,
        "afs_project": afs_project,
        "home": home,
    }
    changed = 0

    roots = doc.get("source_roots")
    if isinstance(roots, dict):
        for key, val in list(roots.items()):
            if isinstance(val, str):
                new_val = _portabilize_catalog_path(val, **kwargs)
                if new_val != val:
                    roots[key] = new_val
                    changed += 1

    inv = doc.get("sheet_inventory")
    if isinstance(inv, dict):
        for val in inv.values():
            if isinstance(val, dict) and isinstance(val.get("path"), str):
                new_val = _portabilize_catalog_path(val["path"], **kwargs)
                if new_val != val["path"]:
                    val["path"] = new_val
                    changed += 1
            elif isinstance(val, list):
                for item in val:
                    if isinstance(item, dict) and isinstance(item.get("path"), str):
                        new_val = _portabilize_catalog_path(item["path"], **kwargs)
                        if new_val != item["path"]:
                            item["path"] = new_val
                            changed += 1
    elif isinstance(inv, list):
        for item in inv:
            if isinstance(item, dict) and isinstance(item.get("path"), str):
                new_val = _portabilize_catalog_path(item["path"], **kwargs)
                if new_val != item["path"]:
                    item["path"] = new_val
                    changed += 1

    for entry in extract_catalog_entries(doc):
        for field in ("source_sheet", "rebuilt_png"):
            val = entry.get(field)
            if isinstance(val, str) and Path(val).is_absolute():
                new_val = _portabilize_catalog_path(val, **kwargs)
                if new_val != val:
                    entry[field] = new_val
                    changed += 1

    return changed


def normalize_catalog_files(
    catalog_dir: Path = DEFAULT_CATALOG_DIR,
    *,
    catalog_ref: str | None = None,
    dry_run: bool = False,
    repo_root: Path = REPO,
    reflib: Path | None = None,
    oracles_disasm: Path | None = None,
    third_party: Path | None = None,
    afs_project: Path | None = None,
    home: Path | None = None,
) -> dict[str, Any]:
    """Normalize donor/source paths across one or all MCGFX object catalogs on disk."""
    if catalog_ref:
        paths = [resolve_catalog_path(catalog_ref, catalog_dir)]
    else:
        paths = []
        for p in sorted(catalog_dir.glob("*.json")):
            doc_probe = json.loads(p.read_text(encoding="utf-8"))
            if is_object_catalog(doc_probe, p):
                paths.append(p)

    per_catalog: dict[str, int] = {}
    total_changed = 0
    for cpath in paths:
        doc = json.loads(cpath.read_text(encoding="utf-8"))
        changed = normalize_catalog_paths(
            doc,
            repo_root=repo_root,
            reflib=reflib,
            oracles_disasm=oracles_disasm,
            third_party=third_party,
            afs_project=afs_project,
            home=home,
        )
        if changed and not dry_run:
            cpath.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        per_catalog[cpath.stem] = changed
        total_changed += changed

    return {
        "dry_run": dry_run,
        "total_changed": total_changed,
        "catalogs": per_catalog,
    }


def _save_catalog_doc(
    path: Path,
    doc: dict[str, Any],
    *,
    repo_root: Path = REPO,
    reflib: Path | None = None,
    oracles_disasm: Path | None = None,
    third_party: Path | None = None,
    afs_project: Path | None = None,
    home: Path | None = None,
) -> int:
    changed = normalize_catalog_paths(
        doc,
        repo_root=repo_root,
        reflib=reflib,
        oracles_disasm=oracles_disasm,
        third_party=third_party,
        afs_project=afs_project,
        home=home,
    )
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return changed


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
    dry_run: bool = False,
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
        "dry_run": dry_run,
    }
    if rebuild:
        img = rebuild_entry_image(doc, entry)
        out_png = resolve_rebuilt_png(entry)
        if not dry_run:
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

    if not dry_run:
        _save_catalog_doc(cpath, doc)
    return res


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
    ap.add_argument("--normalize-paths", action="store_true", help="Rewrite legacy absolute donor/source paths to portable form")
    ap.add_argument("--dry-run", action="store_true", help="Report changes without writing files (use with --normalize-paths or --nudge)")
    ap.add_argument("--root", type=Path, default=REPO, help="Repository root for portable path normalization")
    ap.add_argument("--summary", action="store_true", help="Print catalog summary")
    ap.add_argument("--json", action="store_true", help="Emit JSON output")
    args = ap.parse_args(_preprocess_nudge_argv(argv))

    if args.dry_run and not (args.normalize_paths or args.nudge):
        ap.error("--dry-run is only supported with --normalize-paths or --nudge")

    if args.normalize_paths:
        res = normalize_catalog_files(
            args.dir,
            catalog_ref=args.catalog,
            dry_run=args.dry_run,
            repo_root=args.root,
        )
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            mode = "dry-run" if res["dry_run"] else "normalized"
            print(f"[ok] {mode}: {res['total_changed']} path(s) across {len(res['catalogs'])} catalog(s)")
            for cname, count in res["catalogs"].items():
                print(f"  {cname}: {count} rewritten")
        return 0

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
            dry_run=args.dry_run,
        )
        if args.json:
            print(json.dumps(res, indent=2))
        elif args.dry_run:
            print(f"[ok] dry-run: would nudge {res['catalog']}:{eid} {res['old_bbox']} -> {res['new_bbox']}")
        else:
            print(f"[ok] Nudged {res['catalog']}:{eid} {res['old_bbox']} -> {res['new_bbox']}")
        return 0

    if args.rebuild_entry:
        cat_ref, eid = args.rebuild_entry
        res = rebuild_catalog_entry(cat_ref, eid, catalog_dir=args.dir)
        print(json.dumps(res, indent=2) if args.json else f"[ok] Rebuilt {res['catalog']}:{eid} -> {res['rebuilt_png']}")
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
