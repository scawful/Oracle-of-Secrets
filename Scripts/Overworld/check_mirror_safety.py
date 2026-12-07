#!/usr/bin/env python3
"""Read-only Eon Abyss ($40-$7F) -> Light World ($00-$3F) Magic Mirror safety audit.

Reports, per Dark World screen, the fraction of walkable DW Tile16 cells whose
1:1 Light World counterpart is also walkable (safe Mirror landing instead of
bounce-back). Optionally renders an 8x8 color-coded heatmap PNG.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

REPO = Path(__file__).resolve().parents[2]
BUILD_DIR = REPO / "Scripts" / "Build"
if str(BUILD_DIR) not in sys.path:
    sys.path.insert(0, str(BUILD_DIR))

import check_overworld_seams as cos  # noqa: E402


def parse_maps(spec: str | None) -> list[int]:
    if not spec:
        return list(range(0x40, 0x80))
    out: list[int] = []
    for tok in spec.split(","):
        tok = tok.strip()
        if not tok:
            continue
        val = int(tok, 16) if tok.lower().startswith("0x") else int(tok, 16)
        if not (0x40 <= val <= 0x7F):
            raise ValueError(f"Map 0x{val:02X} is outside Dark World ($40-$7F)")
        out.append(val)
    return sorted(set(out))


def classify_bucket(pct: float) -> str:
    if pct < 15.0:
        return "critical"
    if pct < 35.0:
        return "low"
    if pct < 60.0:
        return "mid"
    return "high"


def audit_mirror_safety(
    rom_bytes: bytes,
    maps: list[int] | None = None,
    min_safe_pct: float = 0.0,
) -> dict[str, Any]:
    ctx = cos.OverworldContext(rom_bytes)
    target_maps = maps if maps is not None else list(range(0x40, 0x80))
    screens: list[dict[str, Any]] = []
    total_dw = 0
    total_safe = 0

    for dw in target_maps:
        lw = dw - 0x40
        gdw = ctx.screen_grid(dw)
        glw = ctx.screen_grid(lw)
        dw_walk = 0
        safe = 0
        safe_mask: list[list[int]] = []
        for y in range(32):
            row_mask: list[int] = []
            for x in range(32):
                is_dw = ctx.tile16_summary_class(dw, gdw[y][x]) == "walkable"
                is_lw = ctx.tile16_summary_class(lw, glw[y][x]) == "walkable"
                if is_dw:
                    dw_walk += 1
                    if is_lw:
                        safe += 1
                        row_mask.append(2)  # safe Mirror landing
                    else:
                        row_mask.append(1)  # bounce-back
                else:
                    row_mask.append(0)  # solid DW
            safe_mask.append(row_mask)
        pct = round((safe / dw_walk * 100.0), 1) if dw_walk else 0.0
        total_dw += dw_walk
        total_safe += safe
        screens.append({
            "dw_map": f"0x{dw:02X}",
            "lw_map": f"0x{lw:02X}",
            "dw_walkable": dw_walk,
            "mirror_safe": safe,
            "safe_pct": pct,
            "bucket": classify_bucket(pct),
            "below_threshold": pct < min_safe_pct,
            "_mask": safe_mask,
        })

    overall_pct = round((total_safe / total_dw * 100.0), 1) if total_dw else 0.0
    below = [s["dw_map"] for s in screens if s["below_threshold"]]
    return {
        "overall": {
            "screens_checked": len(screens),
            "dw_walkable": total_dw,
            "mirror_safe": total_safe,
            "safe_pct": overall_pct,
            "min_safe_pct": min_safe_pct,
            "below_threshold_count": len(below),
            "below_threshold_maps": below,
        },
        "screens": screens,
    }


def render_heatmap(report: dict[str, Any], out_path: Path, scale: int = 3) -> None:
    from PIL import Image, ImageDraw

    by_dw = {int(s["dw_map"], 16): s for s in report["screens"]}
    cell = 32 * scale
    pad = 4
    cols, rows = 8, 8
    header = 32
    w = cols * (cell + pad) + pad
    h = header + rows * (cell + pad) + pad
    img = Image.new("RGB", (w, h), (16, 18, 24))
    draw = ImageDraw.Draw(img)
    ov = report["overall"]
    draw.text(
        (8, 8),
        f"Eon Abyss ($40-$7F) Mirror Safe-Warp Heatmap | Overall {ov['safe_pct']:.1f}% "
        f"(Green=Safe, Red=Bounce, Dark=Solid)",
        fill=(235, 240, 255),
    )

    palette = {
        0: (28, 30, 38),     # solid DW
        1: (170, 52, 56),    # DW walkable, LW blocked (bounce)
        2: (52, 184, 96),    # DW walkable & LW walkable (safe)
    }

    for idx in range(64):
        dw = 0x40 + idx
        r, c = divmod(idx, 8)
        x0 = pad + c * (cell + pad)
        y0 = header + pad + r * (cell + pad)
        rec = by_dw.get(dw)
        if not rec:
            continue
        mask = rec["_mask"]
        tile_im = Image.new("RGB", (32, 32))
        px = tile_im.load()
        for y in range(32):
            for x in range(32):
                px[x, y] = palette[mask[y][x]]
        img.paste(tile_im.resize((cell, cell), Image.NEAREST), (x0, y0))
        draw.rectangle([x0, y0, x0 + cell - 1, y0 + cell - 1], outline=(70, 76, 94))
        label = f"${dw:02X} {rec['safe_pct']:.0f}%"
        draw.rectangle([x0 + 1, y0 + 1, x0 + 58, y0 + 13], fill=(12, 14, 20))
        color = (255, 110, 110) if rec["safe_pct"] < 15 else (
            (255, 210, 95) if rec["safe_pct"] < 35 else (140, 245, 165)
        )
        draw.text((x0 + 3, y0 + 2), label, fill=color)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rom", required=True, help="Path to Oracle ROM (.sfc or yazeproj/rom)")
    ap.add_argument("--maps", default=None, help="Comma-separated DW map IDs (e.g. 0x6E,0x6F)")
    ap.add_argument("--min-safe-pct", type=float, default=0.0, help="Fail (rc=1) if any screen < threshold")
    ap.add_argument("--json", action="store_true", help="Emit JSON report")
    ap.add_argument("--out-png", default=None, help="Optional 8x8 heatmap PNG output path")
    args = ap.parse_args(argv)

    rom_bytes = Path(args.rom).read_bytes()
    maps = parse_maps(args.maps)
    report = audit_mirror_safety(rom_bytes, maps=maps, min_safe_pct=args.min_safe_pct)

    if args.out_png:
        render_heatmap(report, Path(args.out_png))

    for s in report["screens"]:
        s.pop("_mask", None)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        ov = report["overall"]
        print(
            f"[mirror-safety] {ov['screens_checked']} screens | "
            f"overall={ov['safe_pct']:.1f}% ({ov['mirror_safe']}/{ov['dw_walkable']})"
        )
        for s in sorted(report["screens"], key=lambda r: (r["safe_pct"], r["dw_map"])):
            flag = " [BELOW]" if s["below_threshold"] else ""
            print(
                f"  {s['dw_map']} -> {s['lw_map']}: {s['safe_pct']:5.1f}% "
                f"({s['mirror_safe']:3d}/{s['dw_walkable']:3d}) [{s['bucket'].upper()}]{flag}"
            )
    return 1 if report["overall"]["below_threshold_count"] > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
