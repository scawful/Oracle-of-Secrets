#!/usr/bin/env python3
"""Unified Yaze-Editable SNES 4BPP Art Manager for Oracle of Secrets.

Manages bidirectional round-trip export, import, preview, and bit-exact CI
verification for all custom 4BPP sprite art registered in
`Data/graphics/yaze_editable_manifest.json`.

Usage:
  python3 Scripts/Generate/sync_yaze_editable_art.py --list
  python3 Scripts/Generate/sync_yaze_editable_art.py --export-all
  python3 Scripts/Generate/sync_yaze_editable_art.py --export <id>
  python3 Scripts/Generate/sync_yaze_editable_art.py --import <id> --from-png [PATH]
  python3 Scripts/Generate/sync_yaze_editable_art.py --import <id> --from-yaze-4bpp [PATH]
  python3 Scripts/Generate/sync_yaze_editable_art.py --preview <id> <OUT.png> [--scale 4]
  python3 Scripts/Generate/sync_yaze_editable_art.py --check
"""
from __future__ import annotations

import argparse
import importlib
import json
from pathlib import Path
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import yaze_4bpp_kit as kit  # noqa: E402

DEFAULT_MANIFEST = ROOT / "Data/graphics/yaze_editable_manifest.json"
DEFAULT_PATH_SENTINEL = "__DEFAULT__"


def load_manifest(manifest_path: Path = DEFAULT_MANIFEST) -> dict[str, Any]:
    data = json.loads(manifest_path.read_text())
    if data.get("schema_version") != 1 or not isinstance(data.get("assets"), list):
        raise ValueError(f"Unsupported manifest format: {manifest_path}")
    seen: set[str] = set()
    for entry in data["assets"]:
        aid = entry["id"]
        if aid in seen:
            raise ValueError(f"Duplicate asset id '{aid}' in {manifest_path}")
        seen.add(aid)
    return data


def get_asset_entry(asset_id: str, manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    mf = manifest if manifest is not None else load_manifest()
    for entry in mf["assets"]:
        if entry["id"] == asset_id:
            return entry
    valid = ", ".join(e["id"] for e in mf["assets"])
    raise KeyError(f"Unknown asset id '{asset_id}'. Registered assets: {valid}")


def _resolve(root: Path, rel: str) -> Path:
    p = Path(rel)
    return p if p.is_absolute() else (root / p)


def _parse_blocks(entry: dict[str, Any]) -> list[kit.BlockSpec]:
    layout = entry["tile_layout"]
    out: list[kit.BlockSpec] = []
    for raw in layout["blocks"]:
        allowed = raw.get("allowed_indices")
        out.append(
            kit.BlockSpec(
                name=raw["name"],
                src_offset=int(raw["src_offset"]),
                sheet_x=int(raw["sheet_x"]),
                sheet_y=int(raw["sheet_y"]),
                width=int(raw["width"]),
                height=int(raw["height"]),
                palette=str(raw.get("palette", "primary")),
                allowed_indices=tuple(allowed) if allowed is not None else None,
            )
        )
    return out


def _palette_words(pal_key: str) -> tuple[int, ...]:
    if pal_key not in kit.BUILTIN_PALETTES_BGR555:
        raise ValueError(f"Unknown palette key '{pal_key}'")
    return kit.BUILTIN_PALETTES_BGR555[pal_key]


def _used_indices_in_grid(grid: kit.Grid) -> set[int]:
    used: set[int] = set()
    for row in grid:
        for v in row:
            if v != 0:
                used.add(v)
    return used


def _primary_strip_palette(entry: dict[str, Any], grid: kit.Grid | None = None) -> list[kit.Rgb]:
    pal_key = entry["palette_spec"]["primary"]
    words = _palette_words(pal_key)
    allowed = set(entry["guardrails"]["allowed_indices"]) - {0}
    preferred = (_used_indices_in_grid(grid) & allowed) if grid is not None else allowed
    # Always prefer low active indices (1..8, 10..12, 14..15) before unused duplicates (9, 13)
    preferred = preferred | (allowed - {9, 13})
    return kit.make_unique_strip_palette(words, preferred_indices=preferred)


def _all_palettes_rgb(entry: dict[str, Any]) -> dict[str, list[kit.Rgb]]:
    pspec = entry["palette_spec"]
    pals: dict[str, list[kit.Rgb]] = {
        "primary": kit.palette_words_to_rgb(_palette_words(pspec["primary"]))
    }
    for name, key in pspec.get("secondary", {}).items():
        pals[name] = kit.palette_words_to_rgb(_palette_words(key))
    return pals


def _load_custom_module(entry: dict[str, Any]):
    mod_name = entry["tile_layout"]["module"]
    return importlib.import_module(mod_name)


# ---------------------------------------------------------------------------
# Core Operations: Export, Import, Check, Preview
# ---------------------------------------------------------------------------
def export_asset(
    entry: dict[str, Any],
    *,
    root: Path = ROOT,
) -> list[Path]:
    """Export editable PNG, Yaze 4BPP .bin, and companion .pal file(s) for one asset."""
    layout = entry["tile_layout"]
    if layout["kind"] == "custom_script":
        mod = _load_custom_module(entry)
        out_dir = _resolve(root, entry["editable_png"]).parent
        mc_sheet = root / "Data/graphics/link/mc_link_sheet.4bpp"
        if not mc_sheet.is_file():
            mc_sheet = ROOT / "Data/graphics/link/mc_link_sheet.4bpp"
        _, _, _, meta = mod.build_all(None, mc_sheet, out_dir=out_dir)
        png_path, bin_path, pal_path = mod.export_editable_bundle(
            meta["hulls"], meta["sails"], out_dir, sp3_rgb=meta["sp3_rgb"]
        )
        return [png_path, bin_path, pal_path]

    compiled_path = _resolve(root, entry["compiled_4bpp"])
    if not compiled_path.is_file():
        raise FileNotFoundError(f"Compiled 4BPP binary not found: {compiled_path}")

    raw_4bpp = compiled_path.read_bytes()
    expected_bytes = int(layout["compiled_bytes"])
    if len(raw_4bpp) != expected_bytes:
        raise ValueError(
            f"[{entry['id']}] Compiled 4BPP size mismatch: {len(raw_4bpp)} B != expected {expected_bytes} B"
        )

    blocks = _parse_blocks(entry)
    sheet_h = int(layout["sheet_height"])
    grid = kit.compiled_4bpp_to_sheet(raw_4bpp, blocks, sheet_height=sheet_h)

    # Validate existing compiled art obeys palette guardrails too.
    repacked = kit.sheet_to_compiled_4bpp(
        grid,
        blocks,
        compiled_bytes=expected_bytes,
        allowed_indices=entry["guardrails"]["allowed_indices"],
        strict_gutters=bool(entry["guardrails"].get("strict_gutters", True)),
    )
    if repacked != raw_4bpp:
        raise AssertionError(f"[{entry['id']}] Internal non-bijective export detected!")

    png_path = _resolve(root, entry["editable_png"])
    bin_path = _resolve(root, entry["yaze_4bpp_bin"])
    pal_path = _resolve(root, entry["yaze_pal"])

    strip_rgb = _primary_strip_palette(entry, grid)
    kit.save_editable_png(grid, png_path, strip_rgb, include_strip=True)

    bin_path.parent.mkdir(parents=True, exist_ok=True)
    bin_path.write_bytes(kit.encode_yaze_4bpp_sheet(grid))

    pal_path.parent.mkdir(parents=True, exist_ok=True)
    pal_path.write_bytes(kit.encode_bgr555_pal(_palette_words(entry["palette_spec"]["primary"])))

    written = [png_path, bin_path, pal_path]
    secondary_specs = entry["palette_spec"].get("secondary", {})
    for sec_name, rel_pal in entry.get("companion_pals", {}).items():
        sec_path = _resolve(root, rel_pal)
        sec_path.parent.mkdir(parents=True, exist_ok=True)
        sec_path.write_bytes(kit.encode_bgr555_pal(_palette_words(secondary_specs[sec_name])))
        written.append(sec_path)
    return written


def import_asset(
    entry: dict[str, Any],
    *,
    from_png: Path | None = None,
    from_yaze_4bpp: Path | None = None,
    palette_override: Path | None = None,
    root: Path = ROOT,
) -> dict[str, Any]:
    """Import an edited PNG or Yaze 4BPP .bin, validate guardrails, update compiled .4bpp & sync siblings."""
    if (from_png is None) == (from_yaze_4bpp is None):
        raise ValueError("Specify exactly one of from_png or from_yaze_4bpp.")

    layout = entry["tile_layout"]
    if layout["kind"] == "custom_script":
        mod = _load_custom_module(entry)
        out_dir = _resolve(root, entry["compiled_4bpp"]).parent
        mc_sheet = root / "Data/graphics/link/mc_link_sheet.4bpp"
        if not mc_sheet.is_file():
            mc_sheet = ROOT / "Data/graphics/link/mc_link_sheet.4bpp"
        raw_4bpp, asm_text, pal_bytes, meta = mod.build_all(
            None,
            mc_sheet,
            from_png=from_png,
            from_yaze_4bpp=from_yaze_4bpp,
            palette_path=palette_override,
            out_dir=out_dir,
        )
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / mod.OUT_4BPP.name).write_bytes(raw_4bpp)
        (out_dir / mod.OUT_TABLES.name).write_text(asm_text)
        (out_dir / mod.OUT_PAL.name).write_bytes(pal_bytes)
        mod.export_editable_bundle(meta["hulls"], meta["sails"], out_dir, sp3_rgb=meta["sp3_rgb"])
        return {
            "id": entry["id"],
            "compiled_bytes": len(raw_4bpp),
            "detail": f"max NMI DMA = {meta['max_dma']} B (<= 960 B)",
        }

    sheet_h = int(layout["sheet_height"])
    expected_bytes = int(layout["compiled_bytes"])
    max_bytes = int(entry["guardrails"]["max_bytes"])
    blocks = _parse_blocks(entry)

    if from_png is not None:
        fallback_rgb = _primary_strip_palette(entry, None)
        grid = kit.decode_editable_png(from_png, sheet_h, fallback_palette_rgb=fallback_rgb)
    else:
        assert from_yaze_4bpp is not None
        grid = kit.decode_yaze_4bpp_sheet(from_yaze_4bpp.read_bytes(), expected_height=sheet_h)

    raw_4bpp = kit.sheet_to_compiled_4bpp(
        grid,
        blocks,
        compiled_bytes=expected_bytes,
        allowed_indices=entry["guardrails"]["allowed_indices"],
        strict_gutters=bool(entry["guardrails"].get("strict_gutters", True)),
    )
    if len(raw_4bpp) > max_bytes:
        raise ValueError(f"[{entry['id']}] Repacked size {len(raw_4bpp)} B exceeds max_bytes {max_bytes} B")

    compiled_path = _resolve(root, entry["compiled_4bpp"])
    compiled_path.parent.mkdir(parents=True, exist_ok=True)
    compiled_path.write_bytes(raw_4bpp)

    # Sync canonical editable PNG, Yaze 4BPP .bin, and companion .pal file(s)
    png_path = _resolve(root, entry["editable_png"])
    bin_path = _resolve(root, entry["yaze_4bpp_bin"])
    pal_path = _resolve(root, entry["yaze_pal"])

    strip_rgb = _primary_strip_palette(entry, grid)
    kit.save_editable_png(grid, png_path, strip_rgb, include_strip=True)
    bin_path.parent.mkdir(parents=True, exist_ok=True)
    bin_path.write_bytes(kit.encode_yaze_4bpp_sheet(grid))
    pal_path.parent.mkdir(parents=True, exist_ok=True)
    pal_path.write_bytes(kit.encode_bgr555_pal(_palette_words(entry["palette_spec"]["primary"])))

    secondary_specs = entry["palette_spec"].get("secondary", {})
    for sec_name, rel_pal in entry.get("companion_pals", {}).items():
        sec_path = _resolve(root, rel_pal)
        sec_path.parent.mkdir(parents=True, exist_ok=True)
        sec_path.write_bytes(kit.encode_bgr555_pal(_palette_words(secondary_specs[sec_name])))

    return {
        "id": entry["id"],
        "compiled_bytes": len(raw_4bpp),
        "detail": f"{sheet_h // kit.YAZE_PAGE_HEIGHT} Yaze page(s), {len(blocks)} blocks synced",
    }


def check_asset(entry: dict[str, Any], *, root: Path = ROOT) -> tuple[bool, str]:
    """Verify bit-exact parity across compiled .4bpp, editable PNG, Yaze 4BPP .bin, and .pal(s)."""
    aid = entry["id"]
    layout = entry["tile_layout"]

    if layout["kind"] == "custom_script":
        mod = _load_custom_module(entry)
        out_dir = _resolve(root, entry["compiled_4bpp"]).parent
        mc_sheet = root / "Data/graphics/link/mc_link_sheet.4bpp"
        if not mc_sheet.is_file():
            mc_sheet = ROOT / "Data/graphics/link/mc_link_sheet.4bpp"
        try:
            raw_4bpp, asm_text, pal_bytes, meta = mod.build_all(None, mc_sheet, out_dir=out_dir)
        except Exception as exc:
            return False, f"{aid}: build_all failed: {exc}"

        expected_grid = mod.compose_editable_grid(meta["hulls"], meta["sails"])
        expected_yaze_4bpp = mod.encode_yaze_4bpp(expected_grid)
        expected_yaze_pal = mod.build_yaze_palette_bytes(meta["sp3_rgb"])

        out_4bpp = out_dir / mod.OUT_4BPP.name
        out_tables = out_dir / mod.OUT_TABLES.name
        out_pal = out_dir / mod.OUT_PAL.name
        out_png = out_dir / mod.OUT_EDITABLE_PNG.name
        out_bin = out_dir / mod.OUT_YAZE_4BPP.name
        out_ypal = out_dir / mod.OUT_YAZE_PAL.name

        mismatches: list[str] = []
        if not out_4bpp.is_file() or out_4bpp.read_bytes() != raw_4bpp:
            mismatches.append(out_4bpp.name)
        if not out_tables.is_file() or out_tables.read_text() != asm_text:
            mismatches.append(out_tables.name)
        if not out_pal.is_file() or out_pal.read_bytes() != pal_bytes:
            mismatches.append(out_pal.name)
        if not out_png.is_file():
            mismatches.append(out_png.name)
        else:
            png_grid, png_sp3 = mod.decode_editable_png(out_png, sp3_rgb=meta["sp3_rgb"])
            if png_grid != expected_grid or mod.build_palette_bytes(png_sp3) != pal_bytes:
                mismatches.append(out_png.name)
        if not out_bin.is_file() or out_bin.read_bytes() != expected_yaze_4bpp:
            mismatches.append(out_bin.name)
        if not out_ypal.is_file() or out_ypal.read_bytes() != expected_yaze_pal:
            mismatches.append(out_ypal.name)

        # Also verify round-trip from Yaze 4BPP .bin reproduces exact sparse 4BPP
        if not mismatches:
            raw_from_bin, asm_from_bin, pal_from_bin, _ = mod.build_all(
                None, mc_sheet, from_yaze_4bpp=out_bin, out_dir=out_dir
            )
            if raw_from_bin != raw_4bpp or asm_from_bin != asm_text or pal_from_bin != pal_bytes:
                mismatches.append("yaze_4bpp_roundtrip")

        if mismatches:
            return False, f"{aid}: stale/mismatched artifacts: {', '.join(mismatches)}"
        return True, (
            f"{aid}: {len(raw_4bpp)} B sparse 4BPP + tables + 14 B pal + "
            f"{len(expected_yaze_4bpp)} B Yaze 4BPP + PNG bit-exact (max DMA {meta['max_dma']} B)"
        )

    compiled_path = _resolve(root, entry["compiled_4bpp"])
    png_path = _resolve(root, entry["editable_png"])
    bin_path = _resolve(root, entry["yaze_4bpp_bin"])
    pal_path = _resolve(root, entry["yaze_pal"])

    missing = [p.name for p in (compiled_path, png_path, bin_path, pal_path) if not p.is_file()]
    for _, rel_pal in entry.get("companion_pals", {}).items():
        p = _resolve(root, rel_pal)
        if not p.is_file():
            missing.append(p.name)
    if missing:
        return False, f"{aid}: missing file(s): {', '.join(missing)}"

    raw_4bpp = compiled_path.read_bytes()
    expected_bytes = int(layout["compiled_bytes"])
    if len(raw_4bpp) != expected_bytes:
        return False, f"{aid}: compiled size {len(raw_4bpp)} B != expected {expected_bytes} B"

    blocks = _parse_blocks(entry)
    sheet_h = int(layout["sheet_height"])
    allowed = entry["guardrails"]["allowed_indices"]
    strict_gutters = bool(entry["guardrails"].get("strict_gutters", True))

    expected_grid = kit.compiled_4bpp_to_sheet(raw_4bpp, blocks, sheet_height=sheet_h)
    expected_yaze_bin = kit.encode_yaze_4bpp_sheet(expected_grid)
    expected_pal = kit.encode_bgr555_pal(_palette_words(entry["palette_spec"]["primary"]))

    # 1. Verify editable PNG decodes cleanly and repacks bit-exact to compiled_4bpp
    try:
        png_grid = kit.decode_editable_png(png_path, sheet_h, fallback_palette_rgb=_primary_strip_palette(entry, expected_grid))
        repacked_from_png = kit.sheet_to_compiled_4bpp(
            png_grid, blocks, compiled_bytes=expected_bytes, allowed_indices=allowed, strict_gutters=strict_gutters
        )
    except Exception as exc:
        return False, f"{aid}: PNG decode/repack error: {exc}"
    if png_grid != expected_grid or repacked_from_png != raw_4bpp:
        return False, f"{aid}: {png_path.name} is out of sync with {compiled_path.name}"

    # 2. Verify Yaze 4BPP .bin matches expected bytes and repacks bit-exact to compiled_4bpp
    actual_bin = bin_path.read_bytes()
    if actual_bin != expected_yaze_bin:
        return False, f"{aid}: {bin_path.name} is out of sync with {compiled_path.name}"
    try:
        bin_grid = kit.decode_yaze_4bpp_sheet(actual_bin, expected_height=sheet_h)
        repacked_from_bin = kit.sheet_to_compiled_4bpp(
            bin_grid, blocks, compiled_bytes=expected_bytes, allowed_indices=allowed, strict_gutters=strict_gutters
        )
    except Exception as exc:
        return False, f"{aid}: Yaze 4BPP decode/repack error: {exc}"
    if repacked_from_bin != raw_4bpp:
        return False, f"{aid}: {bin_path.name} round-trip mismatch vs {compiled_path.name}"

    # 3. Verify primary and companion .pal files
    if pal_path.read_bytes() != expected_pal:
        return False, f"{aid}: {pal_path.name} palette mismatch"
    secondary_specs = entry["palette_spec"].get("secondary", {})
    for sec_name, rel_pal in entry.get("companion_pals", {}).items():
        sec_path = _resolve(root, rel_pal)
        expected_sec = kit.encode_bgr555_pal(_palette_words(secondary_specs[sec_name]))
        if sec_path.read_bytes() != expected_sec:
            return False, f"{aid}: {sec_path.name} companion palette mismatch"

    pages = sheet_h // kit.YAZE_PAGE_HEIGHT
    return True, (
        f"{aid}: {len(raw_4bpp)} B compiled 4BPP <-> {len(actual_bin)} B Yaze 4BPP "
        f"({pages}p) + PNG + .pal bit-exact"
    )


def render_preview(
    entry: dict[str, Any],
    out_path: Path,
    *,
    scale: int = 4,
    root: Path = ROOT,
) -> None:
    """Render a zoomed multi-palette preview PNG for any registered asset."""
    layout = entry["tile_layout"]
    if layout["kind"] == "custom_script":
        mod = _load_custom_module(entry)
        out_dir = _resolve(root, entry["compiled_4bpp"]).parent
        mc_sheet = root / "Data/graphics/link/mc_link_sheet.4bpp"
        if not mc_sheet.is_file():
            mc_sheet = ROOT / "Data/graphics/link/mc_link_sheet.4bpp"
        _, _, _, meta = mod.build_all(None, mc_sheet, out_dir=out_dir)
        mod.render_preview(meta, out_path)
        return

    raw_4bpp = _resolve(root, entry["compiled_4bpp"]).read_bytes()
    blocks = _parse_blocks(entry)
    sheet_h = int(layout["sheet_height"])
    grid = kit.compiled_4bpp_to_sheet(raw_4bpp, blocks, sheet_height=sheet_h)
    pals = _all_palettes_rgb(entry)
    title = f"{entry['id']} -- {layout['sheet_width']}x{sheet_h} ({scale}x true-palette preview)"
    im = kit.render_sheet_truecolor_preview(grid, blocks, pals, title=title, scale=scale)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path)


def try_pack_from_editable_png(asset_id: str, *, root: Path = ROOT) -> bytes | None:
    """Helper for individual `build_*_art.py` scripts to honor edits to canonical editable PNGs.

    Returns repacked compiled `.4bpp` bytes if the asset's canonical editable PNG exists,
    otherwise `None` so callers cleanly fall back to their built-in reference grids.
    """
    manifest_path = root / "Data/graphics/yaze_editable_manifest.json"
    if not manifest_path.is_file():
        return None
    entry = get_asset_entry(asset_id, load_manifest(manifest_path))
    png_path = _resolve(root, entry["editable_png"])
    if not png_path.is_file():
        return None
    layout = entry["tile_layout"]
    if layout["kind"] != "block_map":
        return None
    sheet_h = int(layout["sheet_height"])
    blocks = _parse_blocks(entry)
    grid = kit.decode_editable_png(
        png_path, sheet_h, fallback_palette_rgb=_primary_strip_palette(entry, None)
    )
    return kit.sheet_to_compiled_4bpp(
        grid,
        blocks,
        compiled_bytes=int(layout["compiled_bytes"]),
        allowed_indices=entry["guardrails"]["allowed_indices"],
        strict_gutters=bool(entry["guardrails"].get("strict_gutters", True)),
    )


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------
def _print_list(manifest: dict[str, Any], root: Path) -> None:
    header = f"{'ID':<16} {'COMPILED':>9} {'SHEET':>9} {'PAGES (OFFSETS)':<26} {'STATUS':<10} PALETTE"
    print(header)
    print("-" * len(header) + "-" * 24)
    for entry in manifest["assets"]:
        layout = entry["tile_layout"]
        w = int(layout["sheet_width"])
        h = int(layout["sheet_height"])
        pages = h // kit.YAZE_PAGE_HEIGHT
        compiled_path = _resolve(root, entry["compiled_4bpp"])
        csize = f"{compiled_path.stat().st_size} B" if compiled_path.is_file() else "MISSING"
        page_hexes = [p["hex"] for p in layout.get("pages", [])]
        if len(page_hexes) <= 3:
            page_summary = f"{pages}p ({','.join(page_hexes)})"
        else:
            page_summary = f"{pages}p ({page_hexes[0]}..{page_hexes[-1]})"
        ok, _ = check_asset(entry, root=root)
        status = "IN SYNC" if ok else "STALE"
        pal_label = entry["palette_spec"]["primary"]
        if entry.get("companion_pals"):
            pal_label += "+" + "+".join(entry["companion_pals"].keys())
        print(f"{entry['id']:<16} {csize:>9} {f'{w}x{h}':>9} {page_summary:<26} {status:<10} {pal_label}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST, help="Path to yaze_editable_manifest.json")
    ap.add_argument("--root", type=Path, default=ROOT, help="Repository root directory")
    ap.add_argument("--list", action="store_true", help="List all registered Yaze-editable 4BPP assets and status")
    ap.add_argument("--export-all", action="store_true", help="Export editable PNG, Yaze 4BPP .bin, and .pal for all assets")
    ap.add_argument("--export", metavar="ID", default=None, help="Export editable files for one asset ID")
    ap.add_argument("--import", dest="import_id", metavar="ID", default=None, help="Import edited art for one asset ID")
    ap.add_argument(
        "--from-png",
        nargs="?",
        const=DEFAULT_PATH_SENTINEL,
        default=None,
        metavar="PATH",
        help="Import from an edited PNG (omit PATH to use the asset's canonical editable_png)",
    )
    ap.add_argument(
        "--from-yaze-4bpp",
        nargs="?",
        const=DEFAULT_PATH_SENTINEL,
        default=None,
        metavar="PATH",
        help="Import from an edited Yaze 4BPP .bin (omit PATH to use the asset's canonical yaze_4bpp_bin)",
    )
    ap.add_argument("--palette", type=Path, default=None, help="Optional palette file override (editable-palette assets like korl)")
    ap.add_argument("--preview", nargs=2, metavar=("ID", "OUT_PNG"), default=None, help="Render zoomed true-palette preview PNG")
    ap.add_argument("--scale", type=int, default=4, help="Integer zoom factor for --preview (default: 4)")
    ap.add_argument("--check", action="store_true", help="Verify 100%% bit-exact round-trip parity across all registered assets")
    ap.add_argument("--id", dest="check_id", metavar="ID", default=None, help="Optional single asset ID filter for --check")
    args = ap.parse_args(argv)

    root = args.root.resolve()
    manifest = load_manifest(args.manifest)

    did_action = False

    if args.list:
        _print_list(manifest, root)
        did_action = True

    if args.export_all:
        for entry in manifest["assets"]:
            written = export_asset(entry, root=root)
            rel_list = ", ".join(str(p.relative_to(root)) if p.is_relative_to(root) else str(p) for p in written)
            print(f"[ok] Exported {entry['id']}: {rel_list}")
        did_action = True

    if args.export is not None:
        entry = get_asset_entry(args.export, manifest)
        written = export_asset(entry, root=root)
        rel_list = ", ".join(str(p.relative_to(root)) if p.is_relative_to(root) else str(p) for p in written)
        print(f"[ok] Exported {entry['id']}: {rel_list}")
        did_action = True

    if args.import_id is not None:
        entry = get_asset_entry(args.import_id, manifest)
        if (args.from_png is None) == (args.from_yaze_4bpp is None):
            print("ERROR: --import requires exactly one of --from-png or --from-yaze-4bpp.", file=sys.stderr)
            return 2
        png_src = (
            None
            if args.from_png is None
            else (_resolve(root, entry["editable_png"]) if args.from_png == DEFAULT_PATH_SENTINEL else Path(args.from_png))
        )
        bin_src = (
            None
            if args.from_yaze_4bpp is None
            else (_resolve(root, entry["yaze_4bpp_bin"]) if args.from_yaze_4bpp == DEFAULT_PATH_SENTINEL else Path(args.from_yaze_4bpp))
        )
        try:
            res = import_asset(
                entry,
                from_png=png_src,
                from_yaze_4bpp=bin_src,
                palette_override=args.palette,
                root=root,
            )
        except Exception as exc:
            print(f"ERROR: import failed for '{entry['id']}': {exc}", file=sys.stderr)
            return 1
        print(f"[ok] Imported {res['id']}: wrote {res['compiled_bytes']} B compiled 4BPP ({res['detail']})")
        did_action = True

    if args.preview is not None:
        pid, out_str = args.preview
        entry = get_asset_entry(pid, manifest)
        out_path = Path(out_str)
        render_preview(entry, out_path, scale=args.scale, root=root)
        print(f"[ok] Wrote preview for {pid}: {out_path}")
        did_action = True

    if args.check:
        entries = [get_asset_entry(args.check_id, manifest)] if args.check_id else manifest["assets"]
        failed = 0
        for entry in entries:
            ok, msg = check_asset(entry, root=root)
            prefix = "[ok]  " if ok else "[FAIL]"
            stream = sys.stdout if ok else sys.stderr
            print(f"{prefix} {msg}", file=stream)
            if not ok:
                failed += 1
        if failed:
            print(f"ERROR: {failed}/{len(entries)} Yaze-editable 4BPP asset(s) failed verification.", file=sys.stderr)
            return 1
        print(f"[ok] All {len(entries)} Yaze-editable 4BPP assets verified 100% bit-exact.")
        did_action = True

    if not did_action:
        ap.print_help()
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
