#!/usr/bin/env python3
"""Deterministic pre-show art, preview, markdown, and ROM-pack gate.

Supports four composable verification modes:
  1. Masked diff check:
     --before <png> --after <png> [--mask <png> | --mask-rect x,y,w,h]
  2. Literal donor tile audit:
     --tiles-bin <3bpp|4bpp> --bpp <3|4> --donor-png <png> [--donor-png ...] [--literal-only]
  3. Markdown inline preview & link hygiene check:
     --markdown <file>
  4. ROM patch span vs .sym ASM-owned span check (RETRO I):
     --rom-patch-spans <json> --sym <file>
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys
from typing import Any

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Generate", "Scripts/Tools"):
    _p = str(REPO_ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_org_overlap as coo  # noqa: E402
import check_rom_pack_overlap as crop  # noqa: E402
import scene_intent_common as sic  # noqa: E402
import sheet_codec  # noqa: E402
import yaze_4bpp_kit as kit4  # noqa: E402

IMAGE_EXTS = (".png", ".gif")
MD_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\n]+)\)")
MD_LINK_RE = re.compile(r"(?<!!)\[([^\]]*)\]\(([^)\n]+)\)")
HTML_IMG_RE = re.compile(r'<img\b[^>]*\bsrc\s*=\s*(["\'])([^"\']+)\1', re.IGNORECASE)
HTML_HREF_RE = re.compile(r'<a\b[^>]*\bhref\s*=\s*(["\'])([^"\']+)\1', re.IGNORECASE)
BARE_ZIP_RE = re.compile(r"(?:^|[\s(`\"'])([^\s()`\"'<>]+\.zip)(?:$|[\s)`\"',.;:])", re.IGNORECASE)


@dataclass(frozen=True)
class RectMask:
    x: int
    y: int
    w: int
    h: int


def parse_mask_rect(spec: str) -> RectMask:
    parts = [p.strip() for p in spec.split(",")]
    if len(parts) != 4:
        raise ValueError(f"Expected x,y,w,h for --mask-rect, got {spec!r}")
    try:
        x, y, w, h = (int(p, 0) for p in parts)
    except ValueError as exc:
        raise ValueError(f"Invalid integer in --mask-rect {spec!r}") from exc
    if w < 0 or h < 0:
        raise ValueError(f"Negative width/height in --mask-rect {spec!r}")
    return RectMask(x=x, y=y, w=w, h=h)


def _img_data(im: Image.Image) -> list[Any]:
    if hasattr(im, "get_flattened_data"):
        return list(im.get_flattened_data())
    return list(im.getdata())


def _load_mask_pixels(
    width: int,
    height: int,
    *,
    mask_path: Path | None = None,
    mask_rects: list[RectMask] | None = None,
) -> list[bool]:
    allowed = [False] * (width * height)
    if mask_path is not None:
        with Image.open(mask_path) as im:
            rgba = im.convert("RGBA")
            if rgba.size != (width, height):
                raise ValueError(
                    f"Mask dimensions {rgba.size} do not match image dimensions {(width, height)}"
                )
            px = _img_data(rgba)
        has_transparency = any(a < 255 for _, _, _, a in px)
        for idx, (r, g, b, a) in enumerate(px):
            if has_transparency:
                allowed[idx] = a > 0
            else:
                allowed[idx] = (r > 0) or (g > 0) or (b > 0)
    if mask_rects:
        for rect in mask_rects:
            x0 = max(0, rect.x)
            y0 = max(0, rect.y)
            x1 = min(width, rect.x + rect.w)
            y1 = min(height, rect.y + rect.h)
            for py in range(y0, y1):
                row_off = py * width
                for px in range(x0, x1):
                    allowed[row_off + px] = True
    return allowed


def check_masked_diff(
    before_path: Path,
    after_path: Path,
    *,
    mask_path: Path | None = None,
    mask_rects: list[RectMask] | None = None,
) -> dict[str, Any]:
    """Compare before/after PNGs and count changed pixels outside allowed mask."""
    with Image.open(before_path) as b_im:
        before_rgba = b_im.convert("RGBA")
        w, h = before_rgba.size
        before_px = _img_data(before_rgba)
    with Image.open(after_path) as a_im:
        after_rgba = a_im.convert("RGBA")
        if after_rgba.size != (w, h):
            raise ValueError(
                f"Image dimensions differ: before={w}x{h}, after={after_rgba.size[0]}x{after_rgba.size[1]}"
            )
        after_px = _img_data(after_rgba)

    allowed = _load_mask_pixels(w, h, mask_path=mask_path, mask_rects=mask_rects)
    outside_diff = 0
    inside_diff = 0
    sample_outside: list[tuple[int, int]] = []
    min_x, min_y = w, h
    max_x, max_y = -1, -1

    for idx, (bp, ap) in enumerate(zip(before_px, after_px)):
        if bp == ap:
            continue
        if allowed[idx]:
            inside_diff += 1
        else:
            outside_diff += 1
            px = idx % w
            py = idx // w
            if len(sample_outside) < 10:
                sample_outside.append((px, py))
            min_x = min(min_x, px)
            min_y = min(min_y, py)
            max_x = max(max_x, px)
            max_y = max(max_y, py)

    bbox = [min_x, min_y, max_x - min_x + 1, max_y - min_y + 1] if outside_diff > 0 else None
    return {
        "ok": outside_diff == 0,
        "width": w,
        "height": h,
        "outside_mask_diff_pixels": outside_diff,
        "inside_mask_diff_pixels": inside_diff,
        "total_diff_pixels": outside_diff + inside_diff,
        "outside_diff_bbox": bbox,
        "sample_outside_coords": sample_outside,
    }


def decode_tiles_bin(bin_path: Path, bpp: int) -> list[tuple[int, ...]]:
    """Decode raw 3bpp or 4bpp SNES tile binary into 64-entry 8x8 pixel tuples."""
    if bpp not in (3, 4):
        raise ValueError(f"Unsupported bpp={bpp}; expected 3 or 4")
    raw = bin_path.read_bytes()
    if not raw:
        raise ValueError(f"Empty tile binary: {bin_path}")
    tile_bytes = 24 if bpp == 3 else 32
    if len(raw) % tile_bytes != 0:
        raise ValueError(
            f"{bin_path}: size {len(raw)} B is not a multiple of {tile_bytes} B for {bpp}bpp"
        )
    if bpp == 3:
        if len(raw) == 0x600:
            grid = sheet_codec.sheet_to_grid(raw)
            tiles: list[tuple[int, ...]] = []
            for t in range(64):
                tx, ty = (t % 16) * 8, (t // 16) * 8
                tiles.append(tuple(grid[ty + y][tx + x] for y in range(8) for x in range(8)))
            return tiles
        return sic.decode_chars(raw, 3)

    tiles_4bpp: list[tuple[int, ...]] = []
    for t in range(len(raw) // 32):
        grid8 = kit4.decode_tile_4bpp(raw, t * 32)
        tiles_4bpp.append(tuple(v for row in grid8 for v in row))
    return tiles_4bpp


def tile8_canonical_key(px: tuple[int, ...]) -> tuple[int, ...] | None:
    """Bijective palette-index & 4-orientation canonical key; None iff all pixels are 0."""
    if len(px) != 64:
        raise ValueError(f"Expected 64 pixels per 8x8 tile, got {len(px)}")
    if all(v == 0 for v in px):
        return None
    if len(set(px)) == 1:
        # Solid non-zero tile: any bijection maps its single non-zero color to 1.
        return (1,) * 64
    return sic.canonical_tile8(px, preserve_zero=True)


def _is_yaze_palette_strip_row(
    im_pixels: list[int], width: int, height: int
) -> bool:
    """Detect Yaze-editable 8px bottom 16-swatch palette strip row on 128px-wide P sheets."""
    if width != 128 or height < 40 or (height % 32) != 8:
        return False
    strip_ty = (height // 8) - 1
    y0 = strip_ty * 8
    matches_16 = all(
        all(
            im_pixels[(y0 + y) * width + (c * 8 + x)] == c
            for y in range(8)
            for x in range(8)
        )
        for c in range(16)
    )
    return matches_16


def extract_donor_tile_keys(donor_png_paths: list[Path]) -> tuple[set[tuple[int, ...]], int]:
    """Extract canonical 8x8 tile keys from one or more donor PNGs."""
    keys: set[tuple[int, ...]] = set()
    total_non_empty = 0

    for path in donor_png_paths:
        with Image.open(path) as im:
            w, h = im.size
            cols, rows = w // 8, h // 8
            if cols == 0 or rows == 0:
                continue
            if im.mode == "P":
                raw_px = _img_data(im)
                trans_idx = im.info.get("transparency")
                if isinstance(trans_idx, int) and trans_idx != 0:
                    raw_px = [
                        0 if p == trans_idx else (trans_idx if p == 0 else p)
                        for p in raw_px
                    ]
                if _is_yaze_palette_strip_row(raw_px, w, h):
                    rows -= 1
                for ty in range(rows):
                    for tx in range(cols):
                        tile = tuple(
                            raw_px[(ty * 8 + y) * w + (tx * 8 + x)]
                            for y in range(8)
                            for x in range(8)
                        )
                        k = tile8_canonical_key(tile)
                        if k is not None:
                            total_non_empty += 1
                            keys.add(k)
            elif im.mode == "L":
                raw_px = _img_data(im)
                for ty in range(rows):
                    for tx in range(cols):
                        tile = tuple(
                            raw_px[(ty * 8 + y) * w + (tx * 8 + x)]
                            for y in range(8)
                            for x in range(8)
                        )
                        k = tile8_canonical_key(tile)
                        if k is not None:
                            total_non_empty += 1
                            keys.add(k)
            else:
                rgba = im.convert("RGBA")
                raw_rgba = _img_data(rgba)
                trans_rgb = (
                    im.info.get("transparency")
                    if im.mode == "RGB" and isinstance(im.info.get("transparency"), tuple)
                    else None
                )
                for ty in range(rows):
                    for tx in range(cols):
                        color_map: dict[tuple[int, int, int], int] = {}
                        tile_vals: list[int] = []
                        for y in range(8):
                            row_off = (ty * 8 + y) * w + tx * 8
                            for x in range(8):
                                r, g, b, a = raw_rgba[row_off + x]
                                if a < 128 or (trans_rgb is not None and (r, g, b) == trans_rgb):
                                    tile_vals.append(0)
                                else:
                                    rgb = (r, g, b)
                                    if rgb not in color_map:
                                        color_map[rgb] = len(color_map) + 1
                                    tile_vals.append(color_map[rgb])
                        k = tile8_canonical_key(tuple(tile_vals))
                        if k is not None:
                            total_non_empty += 1
                            keys.add(k)
    return keys, total_non_empty


def check_tiles_against_donors(
    bin_path: Path,
    bpp: int,
    donor_png_paths: list[Path],
    *,
    literal_only: bool = False,
) -> dict[str, Any]:
    """Verify every non-empty 8x8 tile matches donor PNG(s) under bijection + H/V flips."""
    tiles = decode_tiles_bin(bin_path, bpp)
    donor_keys, donor_non_empty = extract_donor_tile_keys(donor_png_paths)

    checked = 0
    matched = 0
    unmatched_indices: list[int] = []
    for idx, tile in enumerate(tiles):
        k = tile8_canonical_key(tile)
        if k is None:
            continue
        checked += 1
        if k in donor_keys:
            matched += 1
        else:
            unmatched_indices.append(idx)

    ok = (not literal_only) or (len(unmatched_indices) == 0)
    return {
        "ok": ok,
        "literal_only": literal_only,
        "bpp": bpp,
        "total_tiles": len(tiles),
        "non_empty_tiles": checked,
        "matched_tiles": matched,
        "unmatched_tiles": len(unmatched_indices),
        "unmatched_tile_indices": unmatched_indices,
        "donor_unique_keys": len(donor_keys),
        "donor_non_empty_tiles": donor_non_empty,
    }


def _strip_optional_md_title(target: str) -> str:
    s = target.strip()
    m = re.match(r'^(\S+)\s+(?:"[^"]*"|\'[^\']*\')$', s)
    return m.group(1) if m else s


def _has_image_ext(raw_target: str) -> bool:
    url = _strip_optional_md_title(raw_target)
    if url.startswith("<") and url.endswith(">"):
        url = url[1:-1].strip()
    url_no_q = url.split("?", 1)[0].split("#", 1)[0].lower()
    return url_no_q.endswith(IMAGE_EXTS)


def check_markdown_preview(md_path: Path) -> dict[str, Any]:
    """Validate markdown visual reports for inline PNG/GIF images and clean image links."""
    text = md_path.read_text(encoding="utf-8")
    errors: list[str] = []
    whitespace_errors: list[dict[str, Any]] = []
    inline_images: list[str] = []
    zip_links: list[str] = []

    for lineno, line in enumerate(text.splitlines(), 1):
        for m in MD_IMAGE_RE.finditer(line):
            raw_target = m.group(2)
            url_part = raw_target
            title_m = re.match(r'^(.+?)\s+(?:"[^"]*"|\'[^\']*\')\s*$', raw_target)
            if title_m and not raw_target.startswith(" "):
                url_part = title_m.group(1)
            if raw_target != raw_target.strip() or url_part != url_part.strip():
                msg = f"Line {lineno}: leading/trailing whitespace in image link: {m.group(0)!r}"
                errors.append(msg)
                whitespace_errors.append({"line": lineno, "match": m.group(0)})
            if _has_image_ext(raw_target):
                inline_images.append(_strip_optional_md_title(raw_target))

        for m in HTML_IMG_RE.finditer(line):
            raw_src = m.group(2)
            if raw_src != raw_src.strip():
                msg = f"Line {lineno}: leading/trailing whitespace in <img> src: {raw_src!r}"
                errors.append(msg)
                whitespace_errors.append({"line": lineno, "match": m.group(0)})
            if _has_image_ext(raw_src):
                inline_images.append(raw_src.strip())

        for m in MD_LINK_RE.finditer(line):
            target = _strip_optional_md_title(m.group(2))
            if target.lower().split("?", 1)[0].split("#", 1)[0].endswith(".zip"):
                zip_links.append(target)

        for m in HTML_HREF_RE.finditer(line):
            target = m.group(2).strip()
            if target.lower().split("?", 1)[0].split("#", 1)[0].endswith(".zip"):
                zip_links.append(target)

        for m in BARE_ZIP_RE.finditer(line):
            cand = m.group(1)
            if cand not in zip_links:
                zip_links.append(cand)

    zip_without_inline = bool(zip_links) and len(inline_images) == 0
    if zip_without_inline:
        errors.append(
            f"Markdown links .zip archive(s) {zip_links} without any inline PNG/GIF preview image"
        )

    return {
        "ok": len(errors) == 0,
        "inline_image_count": len(inline_images),
        "inline_images": inline_images,
        "zip_links": zip_links,
        "zip_without_inline_preview": zip_without_inline,
        "whitespace_errors": whitespace_errors,
        "errors": errors,
    }


def _parse_rom_patch_spans(spans_path: Path) -> list[crop.PackRegion]:
    raw = json.loads(spans_path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        for key in ("spans", "ranges", "patches", "writes", "rom_patch_spans"):
            if isinstance(raw.get(key), list):
                items = raw[key]
                break
        else:
            items = [raw]
    elif isinstance(raw, list):
        items = raw
    else:
        raise ValueError(f"{spans_path}: expected JSON array or object")

    regions: list[crop.PackRegion] = []
    for idx, item in enumerate(items):
        if isinstance(item, str):
            s_pc, e_pc = crop.parse_range_spec(item, is_snes=False)
            label = f"span_{idx}"
            detail = item
        elif isinstance(item, dict):
            label = str(item.get("label") or item.get("name") or f"span_{idx}")
            if "range" in item:
                s_pc, e_pc = crop.parse_range_spec(str(item["range"]), is_snes=False)
                detail = str(item["range"])
            elif "snes_range" in item:
                s_pc, e_pc = crop.parse_range_spec(str(item["snes_range"]), is_snes=True)
                detail = str(item["snes_range"])
            elif "start_snes" in item:
                sa = crop.parse_hex_int(str(item["start_snes"]))
                s_pc_opt = crop.snes_to_pc(sa)
                if s_pc_opt is None:
                    raise ValueError(f"Unmapped SNES address: {item['start_snes']!r}")
                s_pc = s_pc_opt
                if "end_snes" in item:
                    ea = crop.parse_hex_int(str(item["end_snes"]))
                    e_pc_opt = crop.snes_to_pc(ea)
                    if e_pc_opt is None:
                        raise ValueError(f"Unmapped SNES address: {item['end_snes']!r}")
                    e_pc = e_pc_opt
                elif "size" in item or "length" in item:
                    ln = crop.parse_hex_int(str(item.get("size") or item.get("length")))
                    e_pc = s_pc + ln
                else:
                    raise ValueError(f"Span {label!r} missing end_snes/size")
                detail = f"${sa:06X}"
            else:
                s_raw = item.get("start_pc") or item.get("pc_start") or item.get("start")
                if s_raw is None:
                    raise ValueError(f"Span {label!r} missing start_pc/range")
                s_pc = crop.parse_hex_int(str(s_raw))
                e_raw = item.get("end_pc") or item.get("pc_end") or item.get("end")
                sz_raw = item.get("size") or item.get("length")
                if e_raw is not None:
                    e_pc = crop.parse_hex_int(str(e_raw))
                elif sz_raw is not None:
                    e_pc = s_pc + crop.parse_hex_int(str(sz_raw))
                else:
                    raise ValueError(f"Span {label!r} missing end_pc/size")
                detail = f"PC 0x{s_pc:06X}..0x{e_pc:06X}"
        else:
            raise ValueError(f"Unsupported span entry at index {idx}: {item!r}")

        if e_pc <= s_pc:
            raise ValueError(f"Invalid empty/reversed span {label!r}: 0x{s_pc:06X}..0x{e_pc:06X}")
        regions.append(
            crop.PackRegion(
                name=label,
                kind="proposed_range",
                start_pc=s_pc,
                end_pc=e_pc,
                snes_addr=coo.pc_to_snes(s_pc),
                detail=detail,
            )
        )
    return regions


def check_rom_patch_spans(
    spans_path: Path,
    sym_path: Path,
    *,
    repo_root: Path = REPO_ROOT,
    min_bank: int = crop.DEFAULT_MIN_BANK,
    include_canonical: bool = False,
) -> dict[str, Any]:
    """Cross-check proposed ROM PC ranges against `.sym` ASM-owned spans."""
    regions = _parse_rom_patch_spans(spans_path)
    asm_spans = crop.collect_asm_owned_spans(
        symbols_path=sym_path,
        root=repo_root,
        min_bank=min_bank,
        include_canonical=include_canonical,
        include_static_scan=False,
    )
    violations = crop.check_regions_against_asm_spans(regions, asm_spans)
    return {
        "ok": len(violations) == 0,
        "checked_span_count": len(regions),
        "asm_span_count": len(asm_spans),
        "violation_count": len(violations),
        "violations": [v.to_dict() for v in violations],
        "diagnostics": [v.format_diagnostic() for v in violations],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, help="Before PNG path (mode a)")
    parser.add_argument("--after", type=Path, help="After PNG path (mode a)")
    mask_group = parser.add_mutually_exclusive_group()
    mask_group.add_argument("--mask", type=Path, help="Mask PNG path (mode a)")
    mask_group.add_argument(
        "--mask-rect",
        action="append",
        default=[],
        help="Allowed edit rect x,y,w,h (repeatable; mode a)",
    )

    parser.add_argument("--tiles-bin", type=Path, help="Raw 3bpp/4bpp tile binary (mode b)")
    parser.add_argument("--bpp", type=int, choices=(3, 4), help="Bit depth (3 or 4; mode b)")
    parser.add_argument(
        "--donor-png",
        action="append",
        nargs="+",
        default=[],
        help="Donor PNG path(s) (mode b)",
    )
    parser.add_argument(
        "--literal-only",
        action="store_true",
        help="Fail if any non-empty tile does not literally match a donor tile (mode b)",
    )

    parser.add_argument("--markdown", type=Path, help="Visual markdown file to validate (mode c)")

    parser.add_argument("--rom-patch-spans", type=Path, help="JSON file of ROM PC write spans (mode d)")
    parser.add_argument("--sym", type=Path, help="Compiled WLA .sym file (mode d)")
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="Repo root for .sym paths")
    parser.add_argument(
        "--min-bank",
        type=lambda x: int(x, 0),
        default=crop.DEFAULT_MIN_BANK,
        help="Minimum expanded bank for .sym span checks (default: 0x20)",
    )
    parser.add_argument(
        "--include-canonical",
        action="store_true",
        help="Also include static CANONICAL_ASM_OWNED_SPANS alongside .sym slices",
    )
    parser.add_argument("--json", action="store_true", dest="print_json", help="Emit JSON output")
    args = parser.parse_args(argv)

    has_a = args.before is not None or args.after is not None
    has_b = args.tiles_bin is not None or args.bpp is not None or bool(args.donor_png)
    has_c = args.markdown is not None
    has_d = args.rom_patch_spans is not None or args.sym is not None

    if not (has_a or has_b or has_c or has_d):
        parser.error("Select at least one check mode (--before/--after, --tiles-bin, --markdown, or --rom-patch-spans)")
    if has_a and (args.before is None or args.after is None):
        parser.error("--before and --after must both be provided together")
    if has_b and (args.tiles_bin is None or args.bpp is None or not args.donor_png):
        parser.error("--tiles-bin, --bpp, and at least one --donor-png must be provided together")
    if has_d and (args.rom_patch_spans is None or args.sym is None):
        parser.error("--rom-patch-spans and --sym must both be provided together")

    report: dict[str, Any] = {"tool": "oos-art-preview-gate", "ok": True, "checks": {}}
    overall_ok = True

    try:
        if has_a:
            rects = [parse_mask_rect(r) for r in args.mask_rect]
            res_a = check_masked_diff(
                args.before,
                args.after,
                mask_path=args.mask,
                mask_rects=rects,
            )
            report["checks"]["masked_diff"] = res_a
            if not res_a["ok"]:
                overall_ok = False

        if has_b:
            donor_paths = [Path(p) for group in args.donor_png for p in group]
            res_b = check_tiles_against_donors(
                args.tiles_bin,
                args.bpp,
                donor_paths,
                literal_only=args.literal_only,
            )
            report["checks"]["donor_tiles"] = res_b
            if not res_b["ok"]:
                overall_ok = False

        if has_c:
            res_c = check_markdown_preview(args.markdown)
            report["checks"]["markdown_preview"] = res_c
            if not res_c["ok"]:
                overall_ok = False

        if has_d:
            res_d = check_rom_patch_spans(
                args.rom_patch_spans,
                args.sym,
                repo_root=args.root,
                min_bank=args.min_bank,
                include_canonical=args.include_canonical,
            )
            report["checks"]["rom_patch_spans"] = res_d
            if not res_d["ok"]:
                overall_ok = False
    except (OSError, ValueError) as exc:
        if args.print_json:
            print(json.dumps({"tool": "oos-art-preview-gate", "ok": False, "error": str(exc)}, indent=2))
        else:
            print(f"[-] Art/preview gate error: {exc}", file=sys.stderr)
        return 1

    report["ok"] = overall_ok
    if args.print_json:
        print(json.dumps(report, indent=2))
    else:
        for name, res in report["checks"].items():
            if name == "masked_diff":
                status = "PASS" if res["ok"] else "FAIL"
                print(
                    f"[{status}] masked_diff: outside_mask_diff_pixels={res['outside_mask_diff_pixels']} "
                    f"(inside={res['inside_mask_diff_pixels']}, total={res['total_diff_pixels']})"
                )
            elif name == "donor_tiles":
                status = "PASS" if res["ok"] else "FAIL"
                print(
                    f"[{status}] donor_tiles ({res['bpp']}bpp, literal_only={res['literal_only']}): "
                    f"matched {res['matched_tiles']}/{res['non_empty_tiles']} non-empty tiles; "
                    f"unmatched_tile_indices={res['unmatched_tile_indices']}"
                )
            elif name == "markdown_preview":
                status = "PASS" if res["ok"] else "FAIL"
                print(
                    f"[{status}] markdown_preview: inline_images={res['inline_image_count']}, "
                    f"zip_links={len(res['zip_links'])}"
                )
                for err in res["errors"]:
                    print(f"  - {err}", file=sys.stderr)
            elif name == "rom_patch_spans":
                status = "PASS" if res["ok"] else "FAIL"
                print(
                    f"[{status}] rom_patch_spans: checked={res['checked_span_count']}, "
                    f"violations={res['violation_count']}"
                )
                for diag in res["diagnostics"]:
                    print(diag, file=sys.stderr)

    return 0 if overall_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
