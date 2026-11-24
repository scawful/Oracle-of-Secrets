#!/usr/bin/env python3
"""Minish Cap & Zelda reference sheet inventory, extraction, and SNES conversion CLI.

Strictly read-only on source sheets in ReferenceLibrary and Zelda/Graphics.
Outputs extracted assets, catalogs, and contact sheets only to user-specified
directories (defaulting outside the Git repository).
"""
from __future__ import annotations

import argparse
from collections import Counter, deque
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import struct
import sys
from typing import Any

from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_LAYOUT_PATH = SCRIPT_DIR / "mc_vram_layouts.json"

IMAGE_EXTS = {".png", ".gif", ".bmp", ".webp"}
UI_BG = (14, 16, 20)
UI_CARD = (22, 24, 30)
UI_BORDER = (48, 54, 68)
UI_BORDER_CURATED = (72, 136, 152)
UI_TEXT = (224, 230, 242)
UI_MUTED = (138, 148, 168)
UI_ACCENT = (145, 232, 226)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _image_pixel_sha256(img: Image.Image) -> str:
    rgba = img.convert("RGBA")
    return hashlib.sha256(
        f"{rgba.width}x{rgba.height}:".encode("ascii") + rgba.tobytes()
    ).hexdigest()


def _load_font(size: int, bold: bool = False):
    candidates = (
        ["/System/Library/Fonts/HelveticaNeue.ttc", "/System/Library/Fonts/Helvetica.ttc"]
        if bold
        else ["/System/Library/Fonts/Helvetica.ttc", "/System/Library/Fonts/SFNS.ttf"]
    )
    for candidate in candidates:
        if Path(candidate).exists():
            try:
                return ImageFont.truetype(candidate, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def load_layout_config(layout_path: Path = DEFAULT_LAYOUT_PATH) -> dict[str, Any]:
    with layout_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def resolve_sheet_path(
    rel_or_abs: str,
    root_alias: str | None,
    ref_root: Path,
    extra_root: Path | None,
) -> Path:
    p = Path(rel_or_abs)
    if p.is_absolute():
        return p
    if root_alias == "gfx" and extra_root is not None:
        return extra_root / rel_or_abs
    return ref_root / rel_or_abs


def detect_mcgfx_palette_bar(img: Image.Image) -> list[list[int]] | None:
    """Detect the 15-swatch GBA palette strip embedded at y=128..135 in MCGFX *1.png sheets."""
    if img.width != 256 or img.height < 136:
        return None
    rgb = img.convert("RGB")
    px = rgb.load()
    swatches: list[list[int]] = []
    uniform = 0
    for i in range(15):
        x0 = 72 + i * 8
        cols = {px[x0 + dx, 128 + dy] for dx in range(8) for dy in range(8)}
        swatches.append(list(px[x0 + 4, 132]))
        if len(cols) == 1:
            uniform += 1
    return swatches if uniform >= 12 else None


def classify_sheet(path: Path, rel_path: str, img: Image.Image) -> tuple[str, list[list[int]] | None]:
    """Classify a sprite/tileset sheet into a pipeline family."""
    low_rel = rel_path.lower()
    w, h = img.size
    if "/mcgfx/" in f"/{low_rel}":
        pal = detect_mcgfx_palette_bar(img)
        if pal is not None:
            return "mcgfx_vram_p1", pal
        if path.stem.endswith(("2", "2.5", "4", "6")) or "(256)" in path.name:
            return "mcgfx_vram_p2", None
        return "mcgfx_vram_raw", None
    if "minish_dungeon_" in low_rel and w == 480 and h == 256:
        return "rm2k_chipset", None
    if "fsa tilesets" in low_rel and w == 256 and h == 1024:
        return "fsa_grid", None
    if "- maps -" in path.name.lower():
        return "map_rip", None
    if any(k in low_rel for k in ("new tileset", "old tilesets", "tilesheet", "tileset")):
        return "tileset_grid", None
    return "spriters_sheet", None


def infer_credit_hint(path: Path, rel_path: str) -> str:
    low = rel_path.lower()
    if "/mcgfx/" in f"/{low}":
        return "Nintendo / Capcom (Minish Cap VRAM)"
    if "/leduardo/" in f"/{low}":
        return "Leduardo (_MC Style)"
    if "minish_dungeon_" in low:
        return "xFixium (RM2K _MC Style)"
    if "miscellaneous objects" in low:
        return "Ripped/Edit by Fear (Spriters Resource)"
    if "home of the wind tribe" in low:
        return "Nintendo / Capcom (ripped by Moon)"
    if "6478" in path.stem:
        return "Sonikku (Spriters Resource)"
    if "6542" in path.stem:
        return "basse aka shiMa"
    if "6381" in path.stem:
        return "Bacon (Spriters Resource)"
    return path.stem


def is_sheet_relevant(rel_path: str, from_extra: bool) -> bool:
    if from_extra:
        return True
    low = rel_path.lower()
    return any(
        token in low
        for token in ("mcgfx", "_mc style", "minish", "_mc", "fsa tilesets", "tmc")
    )


def _tile_is_empty_or_zebra(tile_rgba: Image.Image) -> bool:
    """Return True if a tile is solid-color, invisible, or a 2-color horizontal/vertical zebra filler."""
    w, h = tile_rgba.size
    px = tile_rgba.load()
    opaque_cols: Counter[tuple[int, int, int]] = Counter()
    alpha_zero = 0
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a == 0:
                alpha_zero += 1
            else:
                opaque_cols[(r, g, b)] += 1
    if not opaque_cols or len(opaque_cols) <= 1:
        return True
    if len(opaque_cols) == 2:
        # Check horizontal scanline zebra (alternating full rows of 2 colors).
        row_uniform = 0
        for y in range(h):
            r0 = px[0, y][:3]
            if all(px[x, y][:3] == r0 for x in range(w)):
                row_uniform += 1
        if row_uniform == h:
            row_seq = [px[0, y][:3] for y in range(h)]
            switches = sum(1 for i in range(1, h) if row_seq[i] != row_seq[i - 1])
            if switches >= max(2, h // 4):
                return True
        col_uniform = 0
        for x in range(w):
            c0 = px[x, 0][:3]
            if all(px[x, y][:3] == c0 for y in range(h)):
                col_uniform += 1
        if col_uniform == w:
            col_seq = [px[x, 0][:3] for x in range(w)]
            switches = sum(1 for i in range(1, w) if col_seq[i] != col_seq[i - 1])
            if switches >= max(2, w // 4):
                return True
    return False


def flood_exterior_bg(
    img: Image.Image,
    bg_rgb: tuple[int, int, int] | None = None,
    tolerance: int = 8,
) -> Image.Image:
    """Flood-fill exterior pixels matching bg_rgb from perimeter to alpha=0, preserving interior highlights."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    px = rgba.load()
    if bg_rgb is None:
        corners = [px[0, 0], px[w - 1, 0], px[0, h - 1], px[w - 1, h - 1]]
        opaque_corners = [c[:3] for c in corners if c[3] > 0]
        if not opaque_corners:
            return rgba
        bg_rgb = Counter(opaque_corners).most_common(1)[0][0]

    def matches(c: tuple[int, int, int, int]) -> bool:
        if c[3] == 0:
            return True
        return (
            abs(c[0] - bg_rgb[0]) <= tolerance
            and abs(c[1] - bg_rgb[1]) <= tolerance
            and abs(c[2] - bg_rgb[2]) <= tolerance
        )

    visited = [[False] * w for _ in range(h)]
    q: deque[tuple[int, int]] = deque()
    for x in range(w):
        for y in (0, h - 1):
            if not visited[y][x] and matches(px[x, y]):
                visited[y][x] = True
                q.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            if not visited[y][x] and matches(px[x, y]):
                visited[y][x] = True
                q.append((x, y))

    while q:
        cx, cy = q.popleft()
        px[cx, cy] = (0, 0, 0, 0)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = cx + dx, cy + dy
            if 0 <= nx < w and 0 <= ny < h and not visited[ny][nx] and matches(px[nx, ny]):
                visited[ny][nx] = True
                q.append((nx, ny))
    return rgba


def _apply_bg_key(crop_img: Image.Image, bg_key: str | None) -> Image.Image:
    rgba = crop_img.convert("RGBA")
    if bg_key in (None, "", "none", "alpha"):
        return rgba
    if bg_key == "exterior_white":
        return flood_exterior_bg(rgba, bg_rgb=(255, 255, 255), tolerance=8)
    if bg_key == "corner":
        return flood_exterior_bg(rgba, bg_rgb=None, tolerance=8)
    if bg_key.startswith("#") and len(bg_key) == 7:
        rgb = (int(bg_key[1:3], 16), int(bg_key[3:5], 16), int(bg_key[5:7], 16))
        return flood_exterior_bg(rgba, bg_rgb=rgb, tolerance=6)
    raise ValueError(f"Unsupported bg_key {bg_key!r}")


def _unique_opaque_colors(img: Image.Image) -> int:
    rgba = img.convert("RGBA")
    px = rgba.load()
    cols = {px[x, y][:3] for y in range(rgba.height) for x in range(rgba.width) if px[x, y][3] > 0}
    return len(cols)


def run_inventory(
    ref_root: Path,
    extra_root: Path | None,
    out_manifest: Path,
) -> dict[str, Any]:
    sheets: list[dict[str, Any]] = []
    scan_roots: list[tuple[str, Path, bool]] = [("ref", ref_root, False)]
    if extra_root is not None and extra_root.exists():
        scan_roots.append(("gfx", extra_root, True))

    for root_alias, base, is_extra in scan_roots:
        if not base.exists():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in IMAGE_EXTS:
                continue
            rel = str(path.relative_to(base))
            if not is_sheet_relevant(rel, is_extra):
                continue
            try:
                with Image.open(path) as im:
                    layout_kind, pal = classify_sheet(path, rel, im)
                    w, h = im.size
                    mode = im.mode
            except Exception as exc:
                sheets.append(
                    {
                        "root": root_alias,
                        "relative_path": rel,
                        "path": str(path),
                        "error": str(exc),
                    }
                )
                continue
            sheets.append(
                {
                    "root": root_alias,
                    "relative_path": rel,
                    "path": str(path),
                    "sha256": _file_sha256(path),
                    "width": w,
                    "height": h,
                    "mode": mode,
                    "layout_kind": layout_kind,
                    "credit_hint": infer_credit_hint(path, rel),
                    "embedded_gba_palette": pal,
                }
            )

    manifest = {
        "schema_version": 1,
        "generated_at": _utc_now(),
        "ref_root": str(ref_root),
        "extra_root": str(extra_root) if extra_root else None,
        "sheet_count": len(sheets),
        "sheets": sheets,
    }
    out_manifest.parent.mkdir(parents=True, exist_ok=True)
    out_manifest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def _build_asset_record(
    *,
    asset_id: str,
    family: str,
    category: str,
    sheet_path: Path,
    rel_path: str,
    sheet_sha256: str,
    layout_kind: str,
    bbox: list[int],
    exported_path: Path,
    asset_img: Image.Image,
    curated: bool,
    credit: str,
    notes: str = "",
    gba_palette: list[list[int]] | None = None,
) -> dict[str, Any]:
    return {
        "id": asset_id,
        "family": family,
        "category": category,
        "curated": curated,
        "width": asset_img.width,
        "height": asset_img.height,
        "size": f"{asset_img.width}x{asset_img.height}",
        "colors": _unique_opaque_colors(asset_img),
        "pixel_sha256": _image_pixel_sha256(asset_img),
        "source_sheet": str(sheet_path),
        "source_relative_path": rel_path,
        "source_sheet_sha256": sheet_sha256,
        "layout_kind": layout_kind,
        "bbox": bbox,
        "credit": credit,
        "notes": notes,
        "exported_path": str(exported_path),
        "gba_palette": gba_palette,
    }


def _export_png(img: Image.Image, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGBA").save(out_path)


def verify_curated_catalog(
    layout: dict[str, Any],
    ref_root: Path,
    extra_root: Path | None,
) -> list[str]:
    """Return list of human-readable errors across all curated entries; empty list == OK."""
    errors: list[str] = []
    vram_cfg = layout["mcgfx_vram_palbar"]

    # Check MCGFX common props across all listed dungeon sheets.
    for rel_sheet in vram_cfg["dungeon_p1_sheets"]:
        p = ref_root / rel_sheet
        if not p.exists():
            errors.append(f"Missing MCGFX sheet: {p}")
            continue
        with Image.open(p) as im:
            if detect_mcgfx_palette_bar(im) is None:
                errors.append(f"Expected 15-swatch y=128 palette bar in {p}")
            for prop in vram_cfg["dungeon_common_props"]:
                if p.name in prop.get("sheets_exclude", []):
                    continue
                x, y, w, h = prop["box"]
                if x < 0 or y < 0 or x + w > im.width or y + h > im.height:
                    errors.append(f"{p.name}:{prop['suffix']} box {prop['box']} out of bounds {im.size}")
                    continue
                crop = im.crop((x, y, x + w, y + h)).convert("RGBA")
                if _tile_is_empty_or_zebra(crop):
                    errors.append(f"{p.name}:{prop['suffix']} is empty or zebra filler")

    # Check sheet_specific_curated
    for item in layout["sheet_specific_curated"]:
        p = resolve_sheet_path(item["sheet"], item.get("root"), ref_root, extra_root)
        if not p.exists():
            errors.append(f"Missing curated sheet for {item['id']}: {p}")
            continue
        with Image.open(p) as im:
            x, y, w, h = item["box"]
            if x < 0 or y < 0 or x + w > im.width or y + h > im.height:
                errors.append(f"{item['id']} box {item['box']} out of bounds {im.size} in {p}")
                continue
            crop = _apply_bg_key(im.crop((x, y, x + w, y + h)), item.get("bg_key"))
            if _tile_is_empty_or_zebra(crop):
                errors.append(f"{item['id']} cropped empty or zebra filler in {p}")

    return errors


def _slice_curated(
    layout: dict[str, Any],
    ref_root: Path,
    extra_root: Path | None,
    out_root: Path,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    sheet_cache: dict[Path, str] = {}

    def sha_for(p: Path) -> str:
        if p not in sheet_cache:
            sheet_cache[p] = _file_sha256(p)
        return sheet_cache[p]

    vram_cfg = layout["mcgfx_vram_palbar"]
    for rel_sheet in vram_cfg["dungeon_p1_sheets"]:
        p = ref_root / rel_sheet
        if not p.exists():
            continue
        with Image.open(p) as im:
            pal = detect_mcgfx_palette_bar(im)
            stem_slug = p.stem.lower()
            for prop in vram_cfg["dungeon_common_props"]:
                if p.name in prop.get("sheets_exclude", []):
                    continue
                x, y, w, h = prop["box"]
                crop = im.crop((x, y, x + w, y + h)).convert("RGBA")
                if _tile_is_empty_or_zebra(crop):
                    continue
                asset_id = f"mc_{stem_slug}_{prop['suffix']}"
                out_path = out_root / "curated" / f"{asset_id}.png"
                _export_png(crop, out_path)
                records.append(
                    _build_asset_record(
                        asset_id=asset_id,
                        family="minish-cap",
                        category=prop["category"],
                        sheet_path=p,
                        rel_path=rel_sheet,
                        sheet_sha256=sha_for(p),
                        layout_kind="mcgfx_vram_p1",
                        bbox=[x, y, w, h],
                        exported_path=out_path,
                        asset_img=crop,
                        curated=True,
                        credit="Nintendo / Capcom (MCGFX VRAM)",
                        notes=prop.get("notes", ""),
                        gba_palette=pal,
                    )
                )

    for item in layout["sheet_specific_curated"]:
        p = resolve_sheet_path(item["sheet"], item.get("root"), ref_root, extra_root)
        if not p.exists():
            continue
        with Image.open(p) as im:
            x, y, w, h = item["box"]
            crop = _apply_bg_key(im.crop((x, y, x + w, y + h)), item.get("bg_key"))
            layout_kind, pal = classify_sheet(p, item["sheet"], im)
            out_path = out_root / "curated" / f"{item['id']}.png"
            _export_png(crop, out_path)
            records.append(
                _build_asset_record(
                    asset_id=item["id"],
                    family=item.get("family", "minish-cap"),
                    category=item["category"],
                    sheet_path=p,
                    rel_path=item["sheet"],
                    sheet_sha256=sha_for(p),
                    layout_kind=layout_kind,
                    bbox=[x, y, w, h],
                    exported_path=out_path,
                    asset_img=crop,
                    curated=True,
                    credit=item.get("credit", p.name),
                    notes=item.get("notes", ""),
                    gba_palette=pal,
                )
            )
    return records


def _slice_grid_regions(
    *,
    sheet_path: Path,
    rel_path: str,
    out_dir: Path,
    id_prefix: str,
    family: str,
    category: str,
    layout_kind: str,
    regions: list[tuple[int, int, int, int]],
    tile_size: int,
    credit: str,
    pal: list[list[int]] | None = None,
    bg_key: str | None = None,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    seen_hashes: set[str] = set()
    sheet_sha = _file_sha256(sheet_path)
    with Image.open(sheet_path) as im:
        for rx0, ry0, rx1, ry1 in regions:
            cx1 = min(rx1, im.width)
            cy1 = min(ry1, im.height)
            for ty in range(ry0, cy1 - tile_size + 1, tile_size):
                for tx in range(rx0, cx1 - tile_size + 1, tile_size):
                    crop = _apply_bg_key(
                        im.crop((tx, ty, tx + tile_size, ty + tile_size)),
                        bg_key,
                    )
                    if _tile_is_empty_or_zebra(crop):
                        continue
                    px_sha = _image_pixel_sha256(crop)
                    if px_sha in seen_hashes:
                        continue
                    seen_hashes.add(px_sha)
                    asset_id = f"{id_prefix}_x{tx}_y{ty}"
                    out_path = out_dir / f"{asset_id}.png"
                    _export_png(crop, out_path)
                    records.append(
                        _build_asset_record(
                            asset_id=asset_id,
                            family=family,
                            category=category,
                            sheet_path=sheet_path,
                            rel_path=rel_path,
                            sheet_sha256=sheet_sha,
                            layout_kind=layout_kind,
                            bbox=[tx, ty, tile_size, tile_size],
                            exported_path=out_path,
                            asset_img=crop,
                            curated=False,
                            credit=credit,
                            gba_palette=pal,
                        )
                    )
    return records


def slice_mcgfx_sheet(
    sheet_path: Path,
    rel_path: str,
    out_dir: Path,
    id_prefix: str,
    tile_size: int = 16,
) -> list[dict[str, Any]]:
    """Slice an MCGFX 256x256 VRAM sheet respecting the y=128..135 palette bar."""
    with Image.open(sheet_path) as im:
        layout_kind, pal = classify_sheet(sheet_path, rel_path, im)
        if layout_kind == "mcgfx_vram_p1":
            regions = [(0, 0, im.width, 128), (0, 136, im.width, im.height)]
        else:
            regions = [(0, 0, im.width, im.height)]
    return _slice_grid_regions(
        sheet_path=sheet_path,
        rel_path=rel_path,
        out_dir=out_dir,
        id_prefix=id_prefix,
        family="minish-cap",
        category="tile",
        layout_kind=layout_kind,
        regions=regions,
        tile_size=tile_size,
        credit="Nintendo / Capcom (MCGFX VRAM)",
        pal=pal,
    )


def _detect_border_bg_color(rgba: Image.Image) -> tuple[int, int, int] | None:
    """Detect dominant opaque background color along outer perimeter / global mode."""
    w, h = rgba.size
    px = rgba.load()
    perimeter: list[tuple[int, int, int]] = []
    for x in range(w):
        for y in (0, h - 1):
            if px[x, y][3] == 0:
                return None  # Genuine alpha channel present.
            perimeter.append(px[x, y][:3])
    for y in range(h):
        for x in (0, w - 1):
            if px[x, y][3] == 0:
                return None
            perimeter.append(px[x, y][:3])
    top_col, top_cnt = Counter(perimeter).most_common(1)[0]
    if top_cnt >= len(perimeter) * 0.25:
        return top_col
    # Fallback to global mode across coarse sample grid.
    step = max(1, min(w, h) // 128)
    samples = [px[x, y][:3] for y in range(0, h, step) for x in range(0, w, step)]
    return Counter(samples).most_common(1)[0][0]


def _mark_box_frame_lines(
    is_fg: list[list[bool]],
    px: Any,
    w: int,
    h: int,
    bg_rgb: tuple[int, int, int] | None,
) -> None:
    """Clear straight dark/uniform rectangular frame lines (e.g. Spriters box outlines) from foreground."""
    min_run = max(36, min(w, h) // 5)
    # Horizontal frame runs
    for y in range(h):
        x = 0
        while x < w:
            if not is_fg[y][x]:
                x += 1
                continue
            col = px[x, y][:3]
            x2 = x + 1
            while x2 < w and is_fg[y][x2] and px[x2, y][:3] == col:
                x2 += 1
            if x2 - x >= min_run:
                # Check if row above or below is mostly background (thin box border)
                above_bg = y == 0 or sum(1 for k in range(x, x2) if not is_fg[y - 1][k]) > (x2 - x) * 0.65
                below_bg = y == h - 1 or sum(1 for k in range(x, x2) if not is_fg[y + 1][k]) > (x2 - x) * 0.65
                if above_bg or below_bg:
                    for k in range(x, x2):
                        is_fg[y][k] = False
            x = x2

    # Vertical frame runs
    for x in range(w):
        y = 0
        while y < h:
            if not is_fg[y][x]:
                y += 1
                continue
            col = px[x, y][:3]
            y2 = y + 1
            while y2 < h and is_fg[y2][x] and px[x, y2][:3] == col:
                y2 += 1
            if y2 - y >= min_run:
                left_bg = x == 0 or sum(1 for k in range(y, y2) if not is_fg[k][x - 1]) > (y2 - y) * 0.65
                right_bg = x == w - 1 or sum(1 for k in range(y, y2) if not is_fg[k][x + 1]) > (y2 - y) * 0.65
                if left_bg or right_bg:
                    for k in range(y, y2):
                        is_fg[k][x] = False
            y = y2


def _suppress_bottom_credit_banner(is_fg: list[list[bool]], w: int, h: int) -> None:
    """Clear bottom credit box strips if nearly full-width uniform band exists in bottom 25%."""
    if h < 120:
        return
    y_start = int(h * 0.72)
    row_density = [sum(1 for x in range(w) if is_fg[y][x]) / max(1, w) for y in range(h)]
    for y in range(y_start, h):
        if row_density[y] >= 0.85:
            # Check if contiguous block >= 18px tall is high density -> likely credit banner
            y2 = y
            while y2 < h and row_density[y2] >= 0.75:
                y2 += 1
            if y2 - y >= 18:
                for yy in range(y, h):
                    for x in range(w):
                        is_fg[yy][x] = False
                return


def slice_spriters_sheet(
    sheet_path: Path,
    rel_path: str,
    out_dir: Path,
    id_prefix: str,
    family: str = "minish-cap",
    category: str = "sprite",
    credit: str = "",
    merge_gap: int = 1,
    min_size: int = 8,
    max_size: int = 96,
) -> list[dict[str, Any]]:
    """Extract clean individual sprite islands from composite/Spriters Resource sheets."""
    sheet_sha = _file_sha256(sheet_path)
    records: list[dict[str, Any]] = []
    seen_hashes: set[str] = set()

    with Image.open(sheet_path) as raw:
        rgba = raw.convert("RGBA")
    w, h = rgba.size
    px = rgba.load()
    bg_rgb = _detect_border_bg_color(rgba)

    if bg_rgb is None:
        is_fg = [[px[x, y][3] > 0 for x in range(w)] for y in range(h)]
    else:
        is_fg = [
            [
                px[x, y][3] > 0
                and (
                    abs(px[x, y][0] - bg_rgb[0]) > 4
                    or abs(px[x, y][1] - bg_rgb[1]) > 4
                    or abs(px[x, y][2] - bg_rgb[2]) > 4
                )
                for x in range(w)
            ]
            for y in range(h)
        ]

    _mark_box_frame_lines(is_fg, px, w, h, bg_rgb)
    _suppress_bottom_credit_banner(is_fg, w, h)

    visited = [[False] * w for _ in range(h)]
    boxes: list[tuple[int, int, int, int]] = []
    offsets = [
        (dx, dy)
        for dy in range(-merge_gap, merge_gap + 1)
        for dx in range(-merge_gap, merge_gap + 1)
        if dx != 0 or dy != 0
    ]

    for sy in range(h):
        for sx in range(w):
            if not is_fg[sy][sx] or visited[sy][sx]:
                continue
            visited[sy][sx] = True
            q = deque([(sx, sy)])
            minx = maxx = sx
            miny = maxy = sy
            area = 0
            while q:
                cx, cy = q.popleft()
                area += 1
                if cx < minx:
                    minx = cx
                if cx > maxx:
                    maxx = cx
                if cy < miny:
                    miny = cy
                if cy > maxy:
                    maxy = cy
                for dx, dy in offsets:
                    nx, ny = cx + dx, cy + dy
                    if 0 <= nx < w and 0 <= ny < h and not visited[ny][nx] and is_fg[ny][nx]:
                        visited[ny][nx] = True
                        q.append((nx, ny))
            bw = maxx - minx + 1
            bh = maxy - miny + 1
            if bw < min_size or bh < min_size:
                continue
            if bw > max_size or bh > max_size:
                continue
            if area < min_size * 2:
                continue
            boxes.append((minx, miny, maxx + 1, maxy + 1))

    # Deterministic reading order (band rows then x).
    boxes.sort(key=lambda b: (b[1] // 16, b[0], b[1]))

    idx = 0
    for x0, y0, x1, y1 in boxes:
        crop = rgba.crop((x0, y0, x1, y1))
        if bg_rgb is not None:
            crop = flood_exterior_bg(crop, bg_rgb=bg_rgb, tolerance=6)
        tight = crop.getbbox()
        if not tight:
            continue
        crop = crop.crop(tight)
        cw, ch = crop.size
        if cw < min_size or ch < min_size:
            continue
        # Skip monochrome black text / caption islands (<3 colors and flat or tiny ink).
        if _unique_opaque_colors(crop) <= 2 and max(cw, ch) > 20:
            continue
        if _tile_is_empty_or_zebra(crop):
            continue
        px_sha = _image_pixel_sha256(crop)
        if px_sha in seen_hashes:
            continue
        seen_hashes.add(px_sha)
        idx += 1
        asset_id = f"{id_prefix}_{idx:03d}"
        out_path = out_dir / f"{asset_id}.png"
        _export_png(crop, out_path)
        records.append(
            _build_asset_record(
                asset_id=asset_id,
                family=family,
                category=category,
                sheet_path=sheet_path,
                rel_path=rel_path,
                sheet_sha256=sheet_sha,
                layout_kind="spriters_sheet",
                bbox=[x0 + tight[0], y0 + tight[1], cw, ch],
                exported_path=out_path,
                asset_img=crop,
                curated=False,
                credit=credit or sheet_path.name,
            )
        )
    return records


def run_slice(
    layout: dict[str, Any],
    ref_root: Path,
    extra_root: Path | None,
    out_root: Path,
    catalog_path: Path,
    targets: list[str],
    single_sheet: Path | None = None,
    single_mode: str | None = None,
    single_prefix: str | None = None,
    tile_size: int = 16,
    merge_gap: int = 1,
    min_size: int = 8,
    max_size: int = 96,
) -> dict[str, Any]:
    assets: list[dict[str, Any]] = []

    if single_sheet is not None:
        sheet_path = single_sheet.resolve()
        with Image.open(sheet_path) as im:
            inferred_kind, pal = classify_sheet(sheet_path, str(sheet_path), im)
        mode = single_mode or (
            "mcgfx"
            if inferred_kind.startswith("mcgfx_")
            else ("grid" if inferred_kind in ("rm2k_chipset", "fsa_grid", "tileset_grid") else "spriters")
        )
        prefix = single_prefix or sheet_path.stem.lower().replace(" ", "_")
        if mode == "mcgfx":
            assets.extend(
                slice_mcgfx_sheet(
                    sheet_path, sheet_path.name, out_root / "mcgfx" / prefix, prefix, tile_size=tile_size
                )
            )
        elif mode == "grid":
            with Image.open(sheet_path) as im:
                regions = [(0, 0, im.width, im.height)]
            assets.extend(
                _slice_grid_regions(
                    sheet_path=sheet_path,
                    rel_path=sheet_path.name,
                    out_dir=out_root / "tiles" / prefix,
                    id_prefix=prefix,
                    family="minish-cap",
                    category="tile",
                    layout_kind=inferred_kind,
                    regions=regions,
                    tile_size=tile_size,
                    credit=sheet_path.name,
                    pal=pal,
                )
            )
        else:
            assets.extend(
                slice_spriters_sheet(
                    sheet_path,
                    sheet_path.name,
                    out_root / "sprites" / prefix,
                    prefix,
                    merge_gap=merge_gap,
                    min_size=min_size,
                    max_size=max_size,
                )
            )
    else:
        want = set(targets)
        if "all" in want:
            want.update(["curated", "mcgfx_dungeons", "spriters_mc", "rm2k_dungeons"])

        if "curated" in want:
            assets.extend(_slice_curated(layout, ref_root, extra_root, out_root))

        if "mcgfx_dungeons" in want:
            for rel_sheet in layout["mcgfx_vram_palbar"]["dungeon_p1_sheets"]:
                p = ref_root / rel_sheet
                if not p.exists():
                    continue
                prefix = f"mcgfx_{p.stem.lower()}"
                assets.extend(
                    slice_mcgfx_sheet(p, rel_sheet, out_root / "mcgfx" / p.stem.lower(), prefix, tile_size=tile_size)
                )

        if "spriters_mc" in want:
            for spec in layout.get("spriters_mc_sheets", []):
                p = resolve_sheet_path(spec["sheet"], spec.get("root"), ref_root, extra_root)
                if not p.exists():
                    continue
                assets.extend(
                    slice_spriters_sheet(
                        p,
                        spec["sheet"],
                        out_root / "sprites" / spec["id_prefix"],
                        spec["id_prefix"],
                        family=spec.get("family", "minish-cap"),
                        category=spec.get("category", "sprite"),
                        credit=spec.get("credit", p.name),
                        merge_gap=merge_gap,
                        min_size=min_size,
                        max_size=max_size,
                    )
                )

        if "rm2k_dungeons" in want:
            for spec in layout.get("rm2k_dungeon_sheets", []):
                p = resolve_sheet_path(spec["sheet"], spec.get("root"), ref_root, extra_root)
                if not p.exists():
                    continue
                with Image.open(p) as im:
                    # Exclude white filler on left columns if present; tile emptiness check skips pure white.
                    regions = [(0, 0, im.width, im.height)]
                assets.extend(
                    _slice_grid_regions(
                        sheet_path=p,
                        rel_path=spec["sheet"],
                        out_dir=out_root / "tiles" / spec["id_prefix"],
                        id_prefix=spec["id_prefix"],
                        family=spec.get("family", "minish-cap"),
                        category=spec.get("category", "tile"),
                        layout_kind="rm2k_chipset",
                        regions=regions,
                        tile_size=tile_size,
                        credit=spec.get("credit", p.name),
                    )
                )

    catalog = {
        "schema_version": 1,
        "generated_at": _utc_now(),
        "out_root": str(out_root),
        "targets": targets,
        "asset_count": len(assets),
        "assets": assets,
    }
    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    catalog_path.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")
    return catalog


def _parse_wh(spec: str) -> tuple[int, int]:
    parts = spec.lower().split("x")
    if len(parts) != 2:
        raise ValueError(f"Expected WxH dimensions, got {spec!r}")
    return int(parts[0]), int(parts[1])


def filter_assets(
    catalog: dict[str, Any],
    *,
    query: str | None = None,
    category: str | None = None,
    family: str | None = None,
    sheet: str | None = None,
    curated_only: bool = False,
    exact_size: str | None = None,
    max_size: str | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    rows = catalog.get("assets", [])
    q_low = query.lower() if query else None
    exact_wh = _parse_wh(exact_size) if exact_size else None
    max_wh = _parse_wh(max_size) if max_size else None
    out: list[dict[str, Any]] = []
    for item in rows:
        if curated_only and not item.get("curated"):
            continue
        if category and item.get("category", "").lower() != category.lower():
            continue
        if family and item.get("family", "").lower() != family.lower():
            continue
        if sheet and sheet.lower() not in item.get("source_relative_path", "").lower():
            continue
        if exact_wh and (item.get("width"), item.get("height")) != exact_wh:
            continue
        if max_wh and (item.get("width", 0) > max_wh[0] or item.get("height", 0) > max_wh[1]):
            continue
        if q_low:
            hay = " ".join(
                [
                    item.get("id", ""),
                    item.get("category", ""),
                    item.get("family", ""),
                    item.get("source_relative_path", ""),
                    item.get("notes", ""),
                ]
            ).lower()
            if q_low not in hay:
                continue
        out.append(item)
        if limit is not None and len(out) >= limit:
            break
    return out


def render_contact_sheet(
    items: list[dict[str, Any]],
    out_path: Path,
    *,
    scale: int = 4,
    cols: int = 6,
    title: str = "Minish Cap Extracted Assets",
) -> Path:
    if not items:
        raise ValueError("No matching assets to render into contact sheet.")
    cols = max(1, min(cols, len(items)))
    rows_cnt = math.ceil(len(items) / cols)

    max_sprite_w = max(it["width"] * scale for it in items)
    max_sprite_h = max(it["height"] * scale for it in items)
    cell_w = max(152, max_sprite_w + 24)
    label_h = 46
    cell_h = max(112, max_sprite_h + 18 + label_h)

    margin = 16
    gap = 8
    header_h = 40
    total_w = margin * 2 + cols * cell_w + (cols - 1) * gap
    total_h = margin + header_h + rows_cnt * cell_h + (rows_cnt - 1) * gap + margin

    canvas = Image.new("RGB", (total_w, total_h), UI_BG)
    draw = ImageDraw.Draw(canvas)
    f_title = _load_font(14, bold=True)
    f_id = _load_font(11, bold=True)
    f_sub = _load_font(10)

    draw.text((margin, margin), f"{title} ({len(items)} items, {scale}x)", fill=UI_TEXT, font=f_title)
    draw.line([(margin, margin + 24), (total_w - margin, margin + 24)], fill=UI_BORDER, width=1)

    for idx, item in enumerate(items):
        r = idx // cols
        c = idx % cols
        x0 = margin + c * (cell_w + gap)
        y0 = margin + header_h + r * (cell_h + gap)
        border = UI_BORDER_CURATED if item.get("curated") else UI_BORDER
        draw.rectangle([x0, y0, x0 + cell_w - 1, y0 + cell_h - 1], fill=UI_CARD, outline=border)

        sprite = Image.open(item["exported_path"]).convert("RGBA")
        zoomed = sprite.resize((sprite.width * scale, sprite.height * scale), Image.Resampling.NEAREST)
        avail_h = cell_h - label_h - 10
        sx = x0 + (cell_w - zoomed.width) // 2
        sy = y0 + 6 + max(0, (avail_h - zoomed.height) // 2)
        canvas.paste(zoomed, (sx, sy), zoomed)

        id_txt = item["id"]
        if len(id_txt) > 22:
            id_txt = id_txt[:21] + "…"
        lbl_col = UI_ACCENT if item.get("curated") else UI_TEXT
        draw.text((x0 + 8, y0 + cell_h - label_h + 4), id_txt, fill=lbl_col, font=f_id)
        bbox = item["bbox"]
        meta_txt = f"{item['size']} · c{item['colors']} · {item['category']}"
        src_txt = f"{Path(item['source_relative_path']).name} @({bbox[0]},{bbox[1]})"
        if len(src_txt) > 24:
            src_txt = src_txt[:23] + "…"
        draw.text((x0 + 8, y0 + cell_h - label_h + 18), meta_txt, fill=UI_MUTED, font=f_sub)
        draw.text((x0 + 8, y0 + cell_h - label_h + 30), src_txt, fill=(108, 118, 136), font=f_sub)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
    return out_path


def _srgb_to_lab(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    def lin(c: int) -> float:
        u = c / 255.0
        return u / 12.92 if u <= 0.04045 else ((u + 0.055) / 1.055) ** 2.4

    r, g, b = lin(rgb[0]), lin(rgb[1]), lin(rgb[2])
    x = (r * 0.4124564 + g * 0.3575761 + b * 0.1804375) / 0.95047
    y = r * 0.2126729 + g * 0.7151522 + b * 0.0721750
    z = (r * 0.0193339 + g * 0.1191920 + b * 0.9503041) / 1.08883

    def f(t: float) -> float:
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def map_rgba_to_snes_palette(
    img: Image.Image,
    palette_rgb: list[list[int]],
) -> tuple[Image.Image, Image.Image]:
    """Perceptually map opaque pixels onto SNES palette_rgb[1..] via CIELAB.

    Returns (mapped_rgba, indexed_16color_image_with_slot0_transparent).
    """
    rgba = img.convert("RGBA")
    w, h = rgba.size
    src = rgba.load()

    # Palette index 0 is transparent black; entries 1..len-1 are opaque target colors.
    padded = [[0, 0, 0]] + [list(c) for c in palette_rgb[1:15]]
    while len(padded) < 16:
        padded.append([0, 0, 0])
    opaque_entries = [(idx, tuple(padded[idx]), _srgb_to_lab(tuple(padded[idx]))) for idx in range(1, len(palette_rgb))]

    mapped_rgba = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    mpx = mapped_rgba.load()
    idx_img = Image.new("P", (w, h), 0)
    ipx = idx_img.load()

    cache: dict[tuple[int, int, int], tuple[int, tuple[int, int, int]]] = {}
    for y in range(h):
        for x in range(w):
            r, g, b, a = src[x, y]
            if a == 0:
                continue
            key = (r, g, b)
            if key not in cache:
                lab = _srgb_to_lab(key)
                best_idx = 1
                best_rgb = tuple(padded[1])
                best_d2 = float("inf")
                for eidx, ergb, elab in opaque_entries:
                    d2 = (lab[0] - elab[0]) ** 2 + (lab[1] - elab[1]) ** 2 + (lab[2] - elab[2]) ** 2
                    if d2 < best_d2:
                        best_d2 = d2
                        best_idx = eidx
                        best_rgb = ergb
                cache[key] = (best_idx, best_rgb)
            cidx, crgb = cache[key]
            ipx[x, y] = cidx
            mpx[x, y] = crgb + (255,)

    flat_pal: list[int] = []
    for c in padded[:16]:
        flat_pal.extend(c)
    flat_pal.extend([0] * (768 - len(flat_pal)))
    idx_img.putpalette(flat_pal)
    idx_img.info["transparency"] = 0
    return mapped_rgba, idx_img


def _export_yaze_editable_and_pal(
    src_rgba: Image.Image,
    palette_rgb: list[list[int]],
    out_dir: Path,
    slug: str,
) -> tuple[Path, Path]:
    """Write Yaze/Aseprite-editable indexed PNG (+8px swatch bar) and 32-byte BGR555 .pal file."""
    _, idx_img = map_rgba_to_snes_palette(src_rgba, palette_rgb)
    w, h = idx_img.size
    canvas_w = max(w, 16)
    editable = Image.new("P", (canvas_w, h + 8), 0)
    editable.putpalette(idx_img.getpalette())
    editable.info["transparency"] = 0
    editable.paste(idx_img, (0, 0))
    epx = editable.load()
    swatch_w = max(1, canvas_w // 16)
    for ci in range(16):
        x0 = ci * swatch_w
        x1 = canvas_w if ci == 15 else min(canvas_w, x0 + swatch_w)
        for yy in range(h, h + 8):
            for xx in range(x0, x1):
                epx[xx, yy] = ci

    editable_path = out_dir / f"{slug}_editable.png"
    editable.save(editable_path)

    pal_bytes = bytearray()
    for ci in range(16):
        r, g, b = palette_rgb[ci] if ci < len(palette_rgb) else (0, 0, 0)
        if ci == 0:
            bgr555 = 0
        else:
            bgr555 = ((b >> 3) << 10) | ((g >> 3) << 5) | (r >> 3)
        pal_bytes.extend(struct.pack("<H", bgr555))
    pal_path = out_dir / f"{slug}.pal"
    pal_path.write_bytes(bytes(pal_bytes))
    return editable_path, pal_path


def run_grab(
    layout: dict[str, Any],
    catalog_path: Path | None,
    out_dir: Path,
    *,
    ids: list[str] | None = None,
    crop_spec: str | None = None,
    crop_name: str | None = None,
    bg_key: str | None = None,
    snes_palettes: list[str] | None = None,
    yaze_editable: bool = False,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    targets: list[tuple[str, Image.Image, dict[str, Any]]] = []

    if ids:
        if catalog_path is None or not catalog_path.exists():
            raise FileNotFoundError(f"Catalog not found: {catalog_path}")
        cat = json.loads(catalog_path.read_text(encoding="utf-8"))
        by_id = {it["id"]: it for it in cat.get("assets", [])}
        for aid in ids:
            if aid not in by_id:
                raise KeyError(f"Asset ID not found in catalog: {aid!r}")
            item = by_id[aid]
            with Image.open(item["exported_path"]) as im:
                targets.append((aid, im.convert("RGBA"), dict(item)))
    elif crop_spec:
        if ":" not in crop_spec:
            raise ValueError("--crop expects <sheet_path>:x,y,w,h")
        sheet_str, coords_str = crop_spec.rsplit(":", 1)
        x, y, w, h = (int(v.strip()) for v in coords_str.split(","))
        sheet_path = Path(sheet_str)
        if not sheet_path.exists():
            raise FileNotFoundError(f"Sheet not found: {sheet_path}")
        slug = crop_name or f"{sheet_path.stem.lower()}_x{x}_y{y}"
        with Image.open(sheet_path) as im:
            crop = _apply_bg_key(im.crop((x, y, x + w, y + h)), bg_key)
        meta = {
            "id": slug,
            "source_sheet": str(sheet_path),
            "source_sheet_sha256": _file_sha256(sheet_path),
            "bbox": [x, y, w, h],
            "width": crop.width,
            "height": crop.height,
            "colors": _unique_opaque_colors(crop),
            "credit": infer_credit_hint(sheet_path, str(sheet_path)),
        }
        targets.append((slug, crop, meta))
    else:
        raise ValueError("Provide either --ids or --crop.")

    available_pals = layout.get("snes_palettes", {})
    grabbed_entries: list[dict[str, Any]] = []
    for slug, img_rgba, meta in targets:
        p1x = out_dir / f"{slug}.png"
        p4x = out_dir / f"{slug}_4x.png"
        _export_png(img_rgba, p1x)
        _export_png(img_rgba.resize((img_rgba.width * 4, img_rgba.height * 4), Image.Resampling.NEAREST), p4x)
        files_written = {"native_1x": str(p1x), "preview_4x": str(p4x), "snes_variants": {}}

        if snes_palettes:
            for pname in snes_palettes:
                if pname not in available_pals:
                    raise KeyError(f"Unknown SNES palette {pname!r}; choices={sorted(available_pals)}")
                pal_rgb = available_pals[pname]
                mapped_rgba, _ = map_rgba_to_snes_palette(img_rgba, pal_rgb)
                v1 = out_dir / f"{slug}_{pname}_1x.png"
                v4 = out_dir / f"{slug}_{pname}_4x.png"
                _export_png(mapped_rgba, v1)
                _export_png(
                    mapped_rgba.resize((mapped_rgba.width * 4, mapped_rgba.height * 4), Image.Resampling.NEAREST),
                    v4,
                )
                variant_info = {"1x": str(v1), "4x": str(v4)}
                if yaze_editable:
                    ep, pp = _export_yaze_editable_and_pal(img_rgba, pal_rgb, out_dir, f"{slug}_{pname}")
                    variant_info["yaze_editable"] = str(ep)
                    variant_info["pal_32b"] = str(pp)
                files_written["snes_variants"][pname] = variant_info
        elif yaze_editable:
            # Quantize unique opaque colors up to 15 into Yaze editable format if no explicit SNES palette.
            px = img_rgba.load()
            cols = []
            for yy in range(img_rgba.height):
                for xx in range(img_rgba.width):
                    if px[xx, yy][3] > 0 and list(px[xx, yy][:3]) not in cols:
                        cols.append(list(px[xx, yy][:3]))
            pal_rgb = [[0, 0, 0]] + cols[:15]
            ep, pp = _export_yaze_editable_and_pal(img_rgba, pal_rgb, out_dir, slug)
            files_written["yaze_editable"] = str(ep)
            files_written["pal_32b"] = str(pp)

        grabbed_entries.append({"id": slug, "metadata": meta, "files": files_written})

    prov_path = out_dir / "provenance.json"
    provenance = {"schema_version": 1, "generated_at": _utc_now(), "grabbed": grabbed_entries}
    prov_path.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    return provenance


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Minish Cap & Zelda reference asset extraction pipeline.")
    p.add_argument("--layout", type=Path, default=DEFAULT_LAYOUT_PATH, help="Path to mc_vram_layouts.json")
    sub = p.add_subparsers(dest="cmd", required=True)

    inv = sub.add_parser("inventory", help="Scan and classify Minish Cap / Zelda reference sheets")
    inv.add_argument("--ref-root", type=Path, default=None)
    inv.add_argument("--extra-root", type=Path, default=None)
    inv.add_argument("--out", type=Path, default=None)

    vc = sub.add_parser("verify-catalog", help="Validate all curated crop definitions in layout JSON")
    vc.add_argument("--ref-root", type=Path, default=None)
    vc.add_argument("--extra-root", type=Path, default=None)

    sl = sub.add_parser("slice", help="Slice sheets into clean individual 1x RGBA assets + index")
    sl.add_argument("--ref-root", type=Path, default=None)
    sl.add_argument("--extra-root", type=Path, default=None)
    sl.add_argument("--out-root", type=Path, default=None)
    sl.add_argument("--catalog", type=Path, default=None)
    sl.add_argument("--targets", default="curated,mcgfx_dungeons,spriters_mc")
    sl.add_argument("--sheet", type=Path, default=None)
    sl.add_argument("--mode", choices=["curated", "mcgfx", "spriters", "grid"], default=None)
    sl.add_argument("--prefix", default=None)
    sl.add_argument("--tile-size", type=int, default=16)
    sl.add_argument("--merge-gap", type=int, default=1)
    sl.add_argument("--min-size", type=int, default=8)
    sl.add_argument("--max-size", type=int, default=96)

    for name in ("search", "contact-sheet"):
        subp = sub.add_parser(
            name,
            help="Search indexed assets" if name == "search" else "Render labeled zoomed contact sheet",
        )
        subp.add_argument("--catalog", type=Path, default=None)
        subp.add_argument("--query", default=None)
        subp.add_argument("--category", default=None)
        subp.add_argument("--family", default=None)
        subp.add_argument("--sheet", default=None)
        subp.add_argument("--curated-only", action="store_true")
        subp.add_argument("--exact-size", default=None)
        subp.add_argument("--max-size", default=None)
        subp.add_argument("--limit", type=int, default=60 if name == "search" else 72)
        if name == "search":
            subp.add_argument("--json", action="store_true")
        else:
            subp.add_argument("--out", type=Path, required=True)
            subp.add_argument("--scale", type=int, default=4)
            subp.add_argument("--cols", type=int, default=6)
            subp.add_argument("--title", default="Minish Cap Extracted Assets")

    gr = sub.add_parser("grab", help="Grab named catalog IDs or exact crop with SNES/Yaze conversion")
    gr.add_argument("--catalog", type=Path, default=None)
    gr.add_argument("--ids", default=None, help="Comma-separated asset IDs from catalog")
    gr.add_argument("--crop", default=None, help="<sheet_path>:x,y,w,h")
    gr.add_argument("--name", default=None, help="Output slug for --crop")
    gr.add_argument("--bg-key", default=None, help="none|alpha|corner|exterior_white|#RRGGBB")
    gr.add_argument("--out", type=Path, required=True)
    gr.add_argument("--snes-palette", default=None, help="Comma-separated palette names from mc_vram_layouts.json")
    gr.add_argument("--yaze-editable", action="store_true")

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    layout = load_layout_config(args.layout)
    defaults = layout["default_outputs"]
    roots = layout["default_roots"]

    ref_root = getattr(args, "ref_root", None) or Path(roots["ref"])
    extra_root = getattr(args, "extra_root", None)
    if extra_root is None and roots.get("gfx"):
        extra_root = Path(roots["gfx"])

    if args.cmd == "inventory":
        out_manifest = args.out or Path(defaults["sheets_manifest"])
        manifest = run_inventory(ref_root, extra_root, out_manifest)
        by_kind = Counter(s.get("layout_kind", "error") for s in manifest["sheets"])
        print(f"Indexed {manifest['sheet_count']} sheets -> {out_manifest}")
        for k, cnt in sorted(by_kind.items()):
            print(f"  {k}: {cnt}")
        return 0

    if args.cmd == "verify-catalog":
        errs = verify_curated_catalog(layout, ref_root, extra_root)
        if errs:
            for e in errs:
                print(f"ERROR: {e}", file=sys.stderr)
            return 1
        print(
            f"verify-catalog OK: {len(layout['mcgfx_vram_palbar']['dungeon_p1_sheets'])} MCGFX sheets x "
            f"{len(layout['mcgfx_vram_palbar']['dungeon_common_props'])} common props + "
            f"{len(layout['sheet_specific_curated'])} sheet-specific entries verified."
        )
        return 0

    if args.cmd == "slice":
        out_root = args.out_root or Path(defaults["out_root"])
        cat_path = args.catalog or Path(defaults["catalog"])
        targets = [t.strip() for t in args.targets.split(",") if t.strip()]
        cat = run_slice(
            layout,
            ref_root,
            extra_root,
            out_root,
            cat_path,
            targets,
            single_sheet=args.sheet,
            single_mode=args.mode,
            single_prefix=args.prefix,
            tile_size=args.tile_size,
            merge_gap=args.merge_gap,
            min_size=args.min_size,
            max_size=args.max_size,
        )
        by_cat = Counter(a["category"] for a in cat["assets"])
        print(f"Sliced {cat['asset_count']} unique assets -> {out_root} (catalog: {cat_path})")
        for k, cnt in sorted(by_cat.items()):
            print(f"  {k}: {cnt}")
        return 0

    cat_path = getattr(args, "catalog", None) or Path(defaults["catalog"])
    if args.cmd == "search":
        cat = json.loads(cat_path.read_text(encoding="utf-8"))
        rows = filter_assets(
            cat,
            query=args.query,
            category=args.category,
            family=args.family,
            sheet=args.sheet,
            curated_only=args.curated_only,
            exact_size=args.exact_size,
            max_size=args.max_size,
            limit=args.limit,
        )
        if args.json:
            print(json.dumps(rows, indent=2))
        else:
            for it in rows:
                print(
                    f"{it['id']:36s} {it['category']:9s} {it['size']:6s} c{it['colors']:<2d} "
                    f"bbox={it['bbox']}  {it['exported_path']}"
                )
            print(f"({len(rows)} match(es))")
        return 0

    if args.cmd == "contact-sheet":
        cat = json.loads(cat_path.read_text(encoding="utf-8"))
        rows = filter_assets(
            cat,
            query=args.query,
            category=args.category,
            family=args.family,
            sheet=args.sheet,
            curated_only=args.curated_only,
            exact_size=args.exact_size,
            max_size=args.max_size,
            limit=args.limit,
        )
        out = render_contact_sheet(rows, args.out, scale=args.scale, cols=args.cols, title=args.title)
        print(f"Saved contact sheet ({len(rows)} assets) -> {out}")
        return 0

    if args.cmd == "grab":
        ids = [i.strip() for i in args.ids.split(",") if i.strip()] if args.ids else None
        pals = [p.strip() for p in args.snes_palette.split(",") if p.strip()] if args.snes_palette else None
        prov = run_grab(
            layout,
            cat_path if ids else None,
            args.out,
            ids=ids,
            crop_spec=args.crop,
            crop_name=args.name,
            bg_key=args.bg_key,
            snes_palettes=pals,
            yaze_editable=args.yaze_editable,
        )
        print(f"Grabbed {len(prov['grabbed'])} asset(s) -> {args.out} (provenance.json written)")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
