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

import lz2 as lz2_mod  # noqa: E402
import mc_dungeon_kit as mck  # noqa: E402

DEFAULT_CATALOG_DIR = REPO / "Data/graphics/mcgfx_catalog"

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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path, default=DEFAULT_CATALOG_DIR, help="Catalog directory")
    ap.add_argument("--validate", action="store_true", help="Validate all object catalogs in --dir")
    ap.add_argument("--strict-png", action="store_true", help="Also verify rebuilt_png files exist and match tile_dims")
    ap.add_argument("--summary", action="store_true", help="Print catalog summary")
    ap.add_argument("--json", action="store_true", help="Emit JSON output")
    args = ap.parse_args(argv)

    try:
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
