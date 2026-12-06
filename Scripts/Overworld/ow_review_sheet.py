#!/usr/bin/env python3
"""Clean Visual Review Sheet Generator for Overworld Before/After Comparisons.

Renders genuine Dev ``z3ed overworld-render --graphics-preview=on`` captures
at 1x/2x/3x nearest-neighbor scale and composes clean side-by-side or
top-bottom comparison boards + focal closeups with dark header bars strictly
ABOVE the pixel art (**ZERO debug boxes, highlights, or text over pixels**).

Optionally attaches deterministic audit badges in a header strip outside the
pixel panels:
  - ``z3ed overworld-validate --include-tail --check-tile16``
  - ``Scripts/Build/check_overworld_seams.py`` (before -> after delta)
  - ``Scripts/Overworld/check_placement_ground.py`` (phases 0,1,2)

Strictly read-only: stages ROM copies via ``scene_intent_common.staged_ro_rom``
and synthesizes an ephemeral staged ``project.yaze`` in a tempdir so edited
scratch ROM copies render with full ``--graphics-preview=on`` fidelity without
mutating any source ROM or project file.

Usage:
  python3 Scripts/Overworld/ow_review_sheet.py \\
      --before-rom /path/to/before.sfc \\
      --rom /path/to/after.sfc \\
      --project-context /path/to/Work.yazeproj/project.yaze \\
      --maps 0xBD \\
      --scale 2 \\
      --auto-closeup \\
      --audit \\
      --out review_bd.png
"""
from __future__ import annotations

import argparse
import configparser
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Build", "Scripts/Overworld", "Scripts/Tools"):
    _p = str(REPO_ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import check_overworld_seams as cos  # noqa: E402
import overworld_region_board as orb  # noqa: E402
import scene_intent_common as sic  # noqa: E402

DEFAULT_DEV_Z3ED = Path.home() / ".local" / "yaze" / "dev" / "current" / "z3ed"

# Clean dark studio palette (drawn strictly OUTSIDE art pixels)
BG_CANVAS = (14, 17, 23)
BG_TITLE = (22, 27, 34)
BG_HEADER = (24, 29, 38)
BORDER_COLOR = (45, 53, 66)
TEXT_PRIMARY = (240, 246, 252)
TEXT_MUTED = (148, 163, 184)

BADGE_STYLES: dict[str, tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]] = {
    "pass": ((24, 62, 36), (46, 160, 67), (126, 231, 135)),
    "warn": ((74, 53, 16), (210, 153, 34), (242, 204, 96)),
    "fail": ((82, 25, 31), (248, 81, 73), (255, 161, 152)),
    "info": ((28, 43, 65), (56, 139, 253), (121, 192, 255)),
}


def resolve_z3ed_bin(explicit: Path | None = None) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(explicit.expanduser())
    env_bin = os.environ.get("OOS_Z3ED_BIN")
    if env_bin:
        candidates.append(Path(env_bin).expanduser())
    candidates.append(DEFAULT_DEV_Z3ED)
    on_path = shutil.which("z3ed")
    if on_path:
        candidates.append(Path(on_path))
    for cand in candidates:
        if cand.is_file() and os.access(cand, os.X_OK):
            return cand.resolve()
    raise FileNotFoundError(
        f"Executable Dev z3ed not found (checked --z3ed, OOS_Z3ED_BIN, {DEFAULT_DEV_Z3ED}, PATH)"
    )


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for cand in (
        "/System/Library/Fonts/Menlo.ttc",
        "/System/Library/Fonts/SFNSMono.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ):
        p = Path(cand)
        if p.is_file():
            try:
                return ImageFont.truetype(str(p), size=size)
            except OSError:
                pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def parse_map_list(spec: str) -> list[int]:
    out: list[int] = []
    for tok in spec.split(","):
        tok = tok.strip()
        if not tok:
            continue
        if "-" in tok:
            a_s, b_s = tok.split("-", 1)
            a = sic.parse_hex_int(a_s if a_s.strip().startswith(("0x", "$")) else "0x" + a_s.strip())
            b = sic.parse_hex_int(b_s if b_s.strip().startswith(("0x", "$")) else "0x" + b_s.strip())
            out.extend(range(a, b + 1))
        else:
            out.append(sic.parse_hex_int(tok if tok.startswith(("0x", "$")) else "0x" + tok))
    if not out:
        raise ValueError("At least one map ID is required")
    return out


def parse_closeup_spec(spec: str) -> dict[str, Any]:
    """Parse 'MAP:X,Y,W,H[:SCALE]' in Tile16 coordinates."""
    parts = spec.split(":")
    if len(parts) not in (2, 3):
        raise ValueError(f"Invalid --closeup '{spec}': expected MAP:X,Y,W,H[:SCALE]")
    m_tok = parts[0].strip()
    map_id = sic.parse_hex_int(m_tok if m_tok.startswith(("0x", "$")) else "0x" + m_tok)
    coords = [int(v.strip()) for v in parts[1].split(",")]
    if len(coords) != 4:
        raise ValueError(f"Invalid --closeup rect '{parts[1]}': expected X,Y,W,H")
    x, y, w, h = coords
    scale = int(parts[2]) if len(parts) == 3 else 3
    if w <= 0 or h <= 0 or scale < 1 or scale > 6:
        raise ValueError(f"Invalid --closeup dimensions/scale in '{spec}'")
    return {"map_id": map_id, "x": x, "y": y, "w": w, "h": h, "scale": scale}


def _infer_project_context(rom_path: Path, before_rom: Path | None, explicit: Path | None) -> Path | None:
    if explicit:
        return explicit.expanduser().resolve(strict=True)
    for cand_rom in (rom_path, before_rom):
        if cand_rom is None:
            continue
        r = cand_rom.expanduser().resolve()
        if r.name == "rom" and r.parent.suffix == ".yazeproj":
            p = r.with_name("project.yaze")
            if p.is_file():
                return p
    return None


def _write_ephemeral_project_context(base_proj: Path, staged_rom: Path, out_proj: Path) -> Path:
    """Create a temporary project.yaze bound to staged_rom's SHA-1 with absolute RO asset paths."""
    sha1 = hashlib.sha1(staged_rom.read_bytes()).hexdigest()
    cfg = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",))
    cfg.optionxform = str  # type: ignore[assignment]
    cfg.read(base_proj, encoding="utf-8")
    proj_dir = base_proj.parent.resolve()
    if cfg.has_section("files"):
        for key, val in list(cfg.items("files")):
            if val and not Path(val).is_absolute():
                cfg.set("files", key, str((proj_dir / val).resolve()))
        cfg.set("files", "rom_filename", str(staged_rom.resolve()))
    if not cfg.has_section("rom"):
        cfg.add_section("rom")
    cfg.set("rom", "expected_hash", sha1)
    with out_proj.open("w", encoding="utf-8") as fh:
        cfg.write(fh, space_around_delimiters=False)
    return out_proj


def _extract_json(text: str) -> dict[str, Any]:
    idx = text.find("{")
    if idx < 0:
        raise RuntimeError(f"Expected JSON output, got:\n{text[:400]}")
    return json.loads(text[idx:])


def render_maps_z3ed(
    rom_path: Path,
    map_ids: list[int],
    *,
    z3ed_bin: Path,
    project_context: Path | None = None,
    graphics_preview: str = "on",
    area_overlay: str = "off",
) -> dict[int, Image.Image]:
    """Render each physical 512x512 screen via genuine Dev z3ed overworld-render."""
    ctx = cos.OverworldContext(rom_path.read_bytes())
    parents: dict[int, list[int]] = {}
    for m in sorted(set(map_ids)):
        parent, _ = ctx.parent_and_size(m)
        parents.setdefault(parent, []).append(m)

    footprints = {0: (1, 1), 1: (2, 2), 2: (2, 1), 3: (1, 2)}
    renders: dict[int, Image.Image] = {}

    with sic.staged_ro_rom(rom_path) as (ro_copy, _sha), tempfile.TemporaryDirectory(prefix="oos_rev_") as tmp:
        tmp_dir = Path(tmp)
        context_args: list[str] = []
        if project_context is not None:
            staged_proj = _write_ephemeral_project_context(
                project_context, ro_copy, tmp_dir / "staged_project.yaze"
            )
            context_args.append(f"--project-context={staged_proj}")

        for parent, members in sorted(parents.items()):
            png_path = tmp_dir / f"area_{parent:02X}.png"
            cmd = [
                str(z3ed_bin),
                "overworld-render",
                f"--rom={ro_copy}",
                *context_args,
                f"--screen=0x{parent:02X}",
                f"--out={png_path}",
                f"--graphics-preview={graphics_preview}",
                f"--area-overlay={area_overlay}",
                "--scale=1",
                "--format=json",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode != 0 or not png_path.is_file():
                raise RuntimeError(
                    f"z3ed overworld-render failed on parent 0x{parent:02X} (rc={proc.returncode}):\n"
                    f"{proc.stderr.strip() or proc.stdout.strip()}"
                )
            _, size_code = ctx.parent_and_size(parent)
            cols, rows = footprints[size_code]
            with Image.open(png_path) as full_img:
                full_rgb = full_img.convert("RGB")
                for m in members:
                    dx = (m % 8) - (parent % 8)
                    dy = (m // 8) - (parent // 8)
                    if not (0 <= dx < cols and 0 <= dy < rows):
                        raise ValueError(f"Map 0x{m:02X} outside parent 0x{parent:02X} ({cols}x{rows})")
                    renders[m] = full_rgb.crop((dx * 512, dy * 512, (dx + 1) * 512, (dy + 1) * 512))

    return renders


def compute_auto_closeup_rect(
    before_rom: Path,
    after_rom: Path,
    map_id: int,
    *,
    pad_tiles: int = 2,
    min_span: int = 12,
) -> dict[str, Any]:
    """Compute a clean Tile16 focal crop around interior changed cells (excluding border crumb clears)."""
    b_ctx = cos.OverworldContext(before_rom.read_bytes())
    a_ctx = cos.OverworldContext(after_rom.read_bytes())
    bg = b_ctx.screen_grid(map_id)
    ag = a_ctx.screen_grid(map_id)

    interior_changed = [
        (x, y)
        for y in range(2, 30)
        for x in range(2, 30)
        if bg[y][x] != ag[y][x]
    ]
    changed = interior_changed or [
        (x, y) for y in range(32) for x in range(32) if bg[y][x] != ag[y][x]
    ]
    if not changed:
        return {"map_id": map_id, "x": 8, "y": 8, "w": 16, "h": 16, "scale": 3}

    xs = [p[0] for p in changed]
    ys = [p[1] for p in changed]
    x0 = max(0, min(xs) - pad_tiles)
    y0 = max(0, min(ys) - pad_tiles)
    x1 = min(31, max(xs) + pad_tiles)
    y1 = min(31, max(ys) + pad_tiles)
    w = max(min_span, x1 - x0 + 1)
    h = max(min_span, y1 - y0 + 1)
    # Keep focal crops reasonably compact (<= 20 tiles) centered on the edit centroid.
    cx = sum(xs) // len(xs)
    cy = sum(ys) // len(ys)
    w = min(w, 20)
    h = min(h, 18)
    x0 = max(0, min(32 - w, cx - w // 2))
    y0 = max(0, min(32 - h, cy - h // 2))
    return {"map_id": map_id, "x": x0, "y": y0, "w": w, "h": h, "scale": 3}


def run_deterministic_audits(
    after_rom: Path,
    map_ids: list[int],
    *,
    z3ed_bin: Path,
    before_rom: Path | None = None,
) -> dict[str, Any]:
    """Run overworld-validate, check_overworld_seams.py, and check_placement_ground.py."""
    maps_arg = ",".join(f"0x{m:02X}" for m in map_ids)
    report: dict[str, Any] = {"maps": [f"0x{m:02X}" for m in map_ids], "badges": []}

    # 1. z3ed overworld-validate
    val_proc = subprocess.run(
        [
            str(z3ed_bin),
            "overworld-validate",
            f"--rom={after_rom.expanduser().resolve()}",
            "--include-tail",
            "--check-tile16",
            "--format=json",
        ],
        capture_output=True,
        text=True,
    )
    val_ok = val_proc.returncode == 0
    val_data: dict[str, Any] = {}
    if val_ok:
        try:
            val_data = _extract_json(val_proc.stdout)
        except Exception:
            val_data = {}
    valid_maps = val_data.get("valid_maps", "?")
    total_maps = val_data.get("total_maps", "?")
    invalid_maps = val_data.get("invalid_maps", 0 if val_ok else 1)
    val_pass = val_ok and invalid_maps == 0
    report["overworld_validate"] = {
        "exit_code": val_proc.returncode,
        "valid_maps": valid_maps,
        "total_maps": total_maps,
        "invalid_maps": invalid_maps,
        "pointer_failures": val_data.get("pointer_failures", 0),
        "decompress_failures": val_data.get("decompress_failures", 0),
        "passed": val_pass,
    }
    report["badges"].append({
        "label": f"VALIDATE {'PASS' if val_pass else 'FAIL'} {valid_maps}/{total_maps}",
        "status": "pass" if val_pass else "fail",
    })

    # 2. check_overworld_seams.py (after, plus before delta if provided)
    seams_script = REPO_ROOT / "Scripts" / "Build" / "check_overworld_seams.py"
    with tempfile.TemporaryDirectory(prefix="oos_audit_") as tmp:
        tmp_dir = Path(tmp)

        def _run_seams(target: Path, tag: str) -> dict[str, Any]:
            out_j = tmp_dir / f"seams_{tag}.json"
            proc = subprocess.run(
                [sys.executable, str(seams_script), "--rom", str(target), "--maps", maps_arg, "--out-json", str(out_j)],
                capture_output=True,
                text=True,
            )
            data = json.loads(out_j.read_text(encoding="utf-8")) if out_j.is_file() else {}
            return {
                "exit_code": proc.returncode,
                "seam_errors": int(data.get("seam_error_pair_count", 0)),
                "seam_error_tiles": int(data.get("total_seam_error_tiles", 0)),
                "seam_warnings": int(data.get("total_seam_warn_tiles", 0)),
                "seams_checked": int(data.get("seams_checked", 0)),
            }

        seams_after = _run_seams(after_rom, "after")
        seams_before = _run_seams(before_rom, "before") if before_rom else None
        report["seams"] = {"after": seams_after, "before": seams_before}

        err_after = seams_after["seam_errors"]
        if seams_before is not None:
            err_before = seams_before["seam_errors"]
            delta_str = f" (was {err_before})" if err_before != err_after else ""
            seam_label = f"SEAMS {err_after} err{delta_str}"
        else:
            seam_label = f"SEAMS {err_after} err"
        seam_status = "pass" if err_after == 0 else ("warn" if seams_before and err_after < seams_before["seam_errors"] else "fail")
        report["badges"].append({"label": seam_label, "status": seam_status})

        # 3. check_placement_ground.py
        place_script = REPO_ROOT / "Scripts" / "Overworld" / "check_placement_ground.py"
        place_j = tmp_dir / "placements.json"
        p_proc = subprocess.run(
            [
                sys.executable,
                str(place_script),
                "--rom",
                str(after_rom),
                "--maps",
                maps_arg,
                "--phases",
                "0,1,2",
                "--out-json",
                str(place_j),
                "--fail-on",
                "none",
                "--z3ed",
                str(z3ed_bin),
            ],
            capture_output=True,
            text=True,
        )
        p_data = json.loads(place_j.read_text(encoding="utf-8")) if place_j.is_file() else {}
        p_sum = p_data.get("summary", {})
        p_err = int(p_sum.get("error", p_sum.get("errors", 0)))
        p_warn = int(p_sum.get("warn", p_sum.get("warnings", 0)))
        p_total = int(p_sum.get("total", p_sum.get("total_placements", 0)))
        report["placements"] = {
            "exit_code": p_proc.returncode,
            "total": p_total,
            "errors": p_err,
            "warnings": p_warn,
            "summary": p_sum,
        }
        p_status = "pass" if p_err == 0 and p_warn == 0 else ("warn" if p_err == 0 else "fail")
        report["badges"].append({
            "label": f"PLACEMENTS {p_err} err / {p_total} sprites",
            "status": p_status,
        })

    return report


def _scale_nearest(img: Image.Image, scale: int) -> Image.Image:
    if scale <= 1:
        return img.copy()
    return img.resize((img.width * scale, img.height * scale), Image.Resampling.NEAREST)


def _compose_panel(
    art: Image.Image,
    header_title: str,
    header_subtitle: str = "",
    *,
    header_h: int = 34,
) -> Image.Image:
    """Frame an untouched pixel-art panel with a dark header bar strictly ABOVE pixels."""
    w, h = art.size
    panel = Image.new("RGB", (w + 2, header_h + h + 2), BORDER_COLOR)
    draw = ImageDraw.Draw(panel)
    # Dark header rectangle strictly above pixel area (y = 1 .. header_h)
    draw.rectangle([1, 1, w, header_h], fill=BG_HEADER)
    font_title = _load_font(14 if w >= 420 else 12)
    font_sub = _load_font(11)
    draw.text((10, 8), header_title, fill=TEXT_PRIMARY, font=font_title)
    if header_subtitle:
        sub_bbox = draw.textbbox((0, 0), header_subtitle, font=font_sub)
        sub_w = sub_bbox[2] - sub_bbox[0]
        if w - sub_w - 12 > 180:
            draw.text((w - sub_w - 10, 10), header_subtitle, fill=TEXT_MUTED, font=font_sub)
    # Paste pixel art untouched below header bar (ZERO pixels overwritten!)
    panel.paste(art, (1, header_h + 1))
    return panel


def _draw_badge_strip(
    canvas: Image.Image,
    badges: list[dict[str, str]],
    *,
    x0: int,
    y0: int,
) -> int:
    """Draw compact rounded audit pills outside the art area; return bottom Y."""
    if not badges:
        return y0
    draw = ImageDraw.Draw(canvas)
    font = _load_font(12)
    cx = x0
    pill_h = 24
    for badge in badges:
        label = badge["label"]
        fill_c, stroke_c, text_c = BADGE_STYLES.get(badge.get("status", "info"), BADGE_STYLES["info"])
        bbox = draw.textbbox((0, 0), label, font=font)
        tw = bbox[2] - bbox[0]
        pw = tw + 20
        draw.rounded_rectangle([cx, y0, cx + pw, y0 + pill_h], radius=5, fill=fill_c, outline=stroke_c, width=1)
        draw.text((cx + 10, y0 + 5), label, fill=text_c, font=font)
        cx += pw + 10
    return y0 + pill_h


def build_review_board(
    *,
    after_renders: dict[int, Image.Image],
    map_ids: list[int],
    before_renders: dict[int, Image.Image] | None = None,
    scale: int = 2,
    layout: str = "side-by-side",
    title: str = "Overworld Visual Review",
    subtitle: str = "",
    before_label: str = "BEFORE",
    after_label: str = "AFTER",
    closeups: list[dict[str, Any]] | None = None,
    badges: list[dict[str, str]] | None = None,
) -> Image.Image:
    """Assemble clean comparison rows + optional focal closeups with zero art overlays."""
    pad = 16
    gap = 14
    rows_of_panels: list[list[Image.Image]] = []

    def map_name(m: int) -> str:
        n = orb.DEFAULT_MAP_NAMES.get(m, "")
        return f"${m:02X} {n}".strip()

    if before_renders is not None:
        if layout == "top-bottom":
            before_row = [
                _compose_panel(
                    _scale_nearest(before_renders[m], scale),
                    f"{map_name(m)} — {before_label}",
                    f"{scale}x native z3ed",
                )
                for m in map_ids
            ]
            after_row = [
                _compose_panel(
                    _scale_nearest(after_renders[m], scale),
                    f"{map_name(m)} — {after_label}",
                    f"{scale}x native z3ed",
                )
                for m in map_ids
            ]
            rows_of_panels.append(before_row)
            rows_of_panels.append(after_row)
        else:
            for m in map_ids:
                p_before = _compose_panel(
                    _scale_nearest(before_renders[m], scale),
                    f"{map_name(m)} — {before_label}",
                    f"{scale}x native z3ed",
                )
                p_after = _compose_panel(
                    _scale_nearest(after_renders[m], scale),
                    f"{map_name(m)} — {after_label}",
                    f"{scale}x native z3ed",
                )
                rows_of_panels.append([p_before, p_after])
    else:
        # Clean showcase sheet without before ROM.
        cols = min(len(map_ids), 3)
        for i in range(0, len(map_ids), cols):
            chunk = map_ids[i : i + cols]
            rows_of_panels.append([
                _compose_panel(
                    _scale_nearest(after_renders[m], scale),
                    f"{map_name(m)}",
                    f"{scale}x native z3ed",
                )
                for m in chunk
            ])

    # Optional focal closeup row(s), clean pixel art with header bar above only!
    for cu in closeups or []:
        m = int(cu["map_id"])
        x, y, cw, ch = int(cu["x"]), int(cu["y"]), int(cu["w"]), int(cu["h"])
        cu_scale = int(cu.get("scale", 3))
        box = (x * 16, y * 16, (x + cw) * 16, (y + ch) * 16)
        cu_row: list[Image.Image] = []
        coord_tag = f"tiles ({x}..{x+cw-1}, {y}..{y+ch-1}) @ {cu_scale}x"
        if before_renders is not None and m in before_renders:
            crop_b = _scale_nearest(before_renders[m].crop(box), cu_scale)
            cu_row.append(_compose_panel(crop_b, f"{map_name(m)} Closeup — {before_label}", coord_tag))
        if m in after_renders:
            crop_a = _scale_nearest(after_renders[m].crop(box), cu_scale)
            cu_row.append(_compose_panel(crop_a, f"{map_name(m)} Closeup — {after_label}", coord_tag))
        if cu_row:
            rows_of_panels.append(cu_row)

    # Compute final canvas dimensions.
    row_widths = [sum(p.width for p in row) + gap * (len(row) - 1) for row in rows_of_panels]
    content_w = max(row_widths) if row_widths else 512
    title_h = 54 if subtitle else 40
    badge_h = 34 if badges else 0
    total_w = max(content_w + pad * 2, 640)
    total_h = title_h + badge_h + pad + sum(max(p.height for p in row) for row in rows_of_panels) + gap * max(0, len(rows_of_panels) - 1) + pad

    canvas = Image.new("RGB", (total_w, total_h), BG_CANVAS)
    draw = ImageDraw.Draw(canvas)

    # Top title banner strictly above all pixel panels.
    draw.rectangle([0, 0, total_w, title_h], fill=BG_TITLE)
    draw.line([(0, title_h), (total_w, title_h)], fill=BORDER_COLOR, width=1)
    draw.text((pad, 10), title, fill=TEXT_PRIMARY, font=_load_font(17))
    if subtitle:
        draw.text((pad, 33), subtitle, fill=TEXT_MUTED, font=_load_font(12))

    y_cur = title_h + 8
    if badges:
        _draw_badge_strip(canvas, badges, x0=pad, y0=y_cur)
        y_cur += badge_h
    else:
        y_cur += 8

    for row in rows_of_panels:
        row_w = sum(p.width for p in row) + gap * (len(row) - 1)
        x_cur = pad + (content_w - row_w) // 2
        row_h = max(p.height for p in row)
        for panel in row:
            canvas.paste(panel, (x_cur, y_cur))
            x_cur += panel.width + gap
        y_cur += row_h + gap

    return canvas


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rom", type=Path, required=True, help="After (or showcase) ROM path (read-only)")
    parser.add_argument("--before-rom", type=Path, help="Optional before ROM path for before/after comparison")
    parser.add_argument("--project-context", type=Path, help="Matching project.yaze (auto-inferred for .yazeproj ROMs)")
    parser.add_argument("--maps", required=True, help="Comma-separated hex map IDs or ranges (e.g. 0xBD or 0xBD,0xA2,0xAA)")
    parser.add_argument("--out", type=Path, required=True, help="Output PNG review board path")
    parser.add_argument("--out-json", type=Path, help="Optional JSON receipt / audit report output path")
    parser.add_argument("--scale", type=int, default=2, choices=[1, 2, 3], help="Pixel-exact zoom scale (default: 2)")
    parser.add_argument("--layout", choices=["side-by-side", "top-bottom"], default="side-by-side", help="Comparison layout")
    parser.add_argument("--title", default="Overworld Visual Review", help="Top banner title (above pixels)")
    parser.add_argument("--before-label", default="BEFORE", help="Header label for before panel")
    parser.add_argument("--after-label", default="AFTER", help="Header label for after panel")
    parser.add_argument("--closeup", action="append", default=[], help="Focal crop MAP:X,Y,W,H[:SCALE] in Tile16 units")
    parser.add_argument("--auto-closeup", action="store_true", help="Auto-add 3x focal closeup around changed interior tiles")
    parser.add_argument("--audit", action="store_true", help="Run validate + seams + placement audits and show header badges")
    parser.add_argument("--graphics-preview", default="on", help="Pass through to z3ed --graphics-preview (default: on)")
    parser.add_argument("--z3ed", type=Path, help="Explicit Dev z3ed binary")
    args = parser.parse_args(argv)

    if not args.rom.is_file():
        parser.error(f"ROM not found: {args.rom}")
    if args.before_rom and not args.before_rom.is_file():
        parser.error(f"Before ROM not found: {args.before_rom}")

    z3ed_bin = resolve_z3ed_bin(args.z3ed)
    map_ids = parse_map_list(args.maps)
    proj_ctx = _infer_project_context(args.rom, args.before_rom, args.project_context)

    after_renders = render_maps_z3ed(
        args.rom,
        map_ids,
        z3ed_bin=z3ed_bin,
        project_context=proj_ctx,
        graphics_preview=args.graphics_preview,
    )
    before_renders: dict[int, Image.Image] | None = None
    if args.before_rom:
        before_renders = render_maps_z3ed(
            args.before_rom,
            map_ids,
            z3ed_bin=z3ed_bin,
            project_context=proj_ctx,
            graphics_preview=args.graphics_preview,
        )

    closeups = [parse_closeup_spec(spec) for spec in args.closeup]
    if args.auto_closeup and args.before_rom:
        for m in map_ids:
            closeups.append(compute_auto_closeup_rect(args.before_rom, args.rom, m))

    audit_report: dict[str, Any] | None = None
    badges: list[dict[str, str]] = []
    if args.audit:
        audit_report = run_deterministic_audits(
            args.rom,
            map_ids,
            z3ed_bin=z3ed_bin,
            before_rom=args.before_rom,
        )
        badges = list(audit_report["badges"])

    subtitle = (
        f"Maps: {', '.join(f'0x{m:02X}' for m in map_ids)}  |  "
        f"Renderer: Dev z3ed --graphics-preview={args.graphics_preview}  |  "
        f"Scale: {args.scale}x (nearest-neighbor, zero overlays on art)"
    )
    board = build_review_board(
        after_renders=after_renders,
        map_ids=map_ids,
        before_renders=before_renders,
        scale=args.scale,
        layout=args.layout,
        title=args.title,
        subtitle=subtitle,
        before_label=args.before_label,
        after_label=args.after_label,
        closeups=closeups,
        badges=badges,
    )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    board.save(args.out, format="PNG")

    receipt = {
        "out_png": str(args.out.resolve()),
        "width": board.width,
        "height": board.height,
        "maps": [f"0x{m:02X}" for m in map_ids],
        "scale": args.scale,
        "layout": args.layout,
        "z3ed_bin": str(z3ed_bin),
        "closeups": closeups,
        "audit": audit_report,
    }
    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")

    badge_txt = " | ".join(b["label"] for b in badges) if badges else "no-audit"
    print(f"Wrote {args.out} ({board.width}x{board.height}) [{badge_txt}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
