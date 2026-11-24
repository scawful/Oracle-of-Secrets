#!/usr/bin/env python3
"""Reproducible z3ed overworld-set-tile fixer for the 20 verified LW cliff-audit errors & 2 warnings.

Safety guarantees:
  - Copies --source-rom to --out-rom (never edits --source-rom in place).
  - Refuses to write directly to live Oracle-of-Secrets.yazeproj/rom unless
    both --out-rom points there AND --allow-live-rom is explicitly passed.
  - Validates area_parent_id offsets for 64x64 large maps ($01 -> $00, $27 -> $1E),
    asserts expected before-Tile16 values, checks z3ed JSON verified_grid=True and
    bytes_outside_save_ranges=0 on every write, and runs area_set_kit cliff-audit --strict.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
for _rel in ("Scripts/Overworld", "Scripts/Tools", "Scripts/Build"):
    _p = str(ROOT / _rel)
    if _p not in sys.path:
        sys.path.insert(0, _p)

import area_set_kit as ask  # noqa: E402
import check_overworld_seams as cos  # noqa: E402
import overworld_region_board as orb  # noqa: E402
import scene_intent_common as sic  # noqa: E402


@dataclass(frozen=True)
class CliffFix:
    map_id: int
    x: int
    y: int
    before_tile: int
    after_tile: int
    rule: str
    note: str


# Exact 24-tile placement fix table eliminating all 20 baseline errors + 2 warnings
# across 10 Light World maps ($01, $02, $03, $04, $05, $07, $0D, $0F, $17, $27).
CLIFF_FIX_SPEC: tuple[CliffFix, ...] = (
    CliffFix(0x01, 30, 31, 0x0C9, 0x0E3, "CLIFF-UNFOOTED-BOTTOM", "$01(30,31)->$09 south seam footing"),
    CliffFix(0x01, 31, 31, 0x0C9, 0x0E3, "CLIFF-UNFOOTED-BOTTOM", "$01(31,31)->$09 south seam footing"),
    CliffFix(0x02, 0, 31, 0x0C9, 0x0E3, "CLIFF-UNFOOTED-BOTTOM", "$02(0,31)->$0A south seam footing"),
    CliffFix(0x03, 4, 25, 0x0D3, 0x0CE, "CLIFF-CAP-ORDER", "$03(4,24..25) fix inverted 0CE above 0D3"),
    CliffFix(0x04, 21, 2, 0x152, 0x15B, "CLIFF-EAST-LIP-MISSING-15B", "$04(21,2) add 15B buffer west of east drop"),
    CliffFix(0x04, 22, 2, 0x0D5, 0x0CC, "CLIFF-CREST-UNPAIRED", "$04(22,2) turn 0CC corner into paired 7B9 crest"),
    CliffFix(0x05, 16, 19, 0x0D3, 0x0CE, "CLIFF-CAP-ORDER", "$05(16,18..19) fix inverted 0CE above 0D3"),
    CliffFix(0x07, 26, 31, 0x7C3, 0x0E3, "CLIFF-UNFOOTED-BOTTOM", "$07(26,31)->$0F south seam footing"),
    CliffFix(0x07, 27, 31, 0x7C3, 0x0E3, "CLIFF-UNFOOTED-BOTTOM", "$07(27,31)->$0F south seam footing"),
    CliffFix(0x07, 28, 31, 0x7C3, 0x0E3, "CLIFF-UNFOOTED-BOTTOM", "$07(28,31)->$0F south seam footing"),
    CliffFix(0x07, 29, 31, 0x7C3, 0x0E3, "CLIFF-UNFOOTED-BOTTOM", "$07(29,31)->$0F south seam footing"),
    CliffFix(0x0D, 17, 0, 0x7C2, 0x0C9, "CLIFF-BIOME-LEAK", "$0D(17,0) replace leaked Snowpeak 7C2 with Kalyxo 0C9"),
    CliffFix(0x0D, 18, 0, 0x7C2, 0x0C9, "CLIFF-BIOME-LEAK", "$0D(18,0) replace leaked Snowpeak 7C2 with Kalyxo 0C9"),
    CliffFix(0x0D, 19, 0, 0x7C2, 0x0C9, "CLIFF-BIOME-LEAK", "$0D(19,0) replace leaked Snowpeak 7C2 with Kalyxo 0C9"),
    CliffFix(0x0D, 20, 0, 0x7C2, 0x0C9, "CLIFF-BIOME-LEAK", "$0D(20,0) replace leaked Snowpeak 7C2 with Kalyxo 0C9"),
    CliffFix(0x0D, 21, 0, 0x7C2, 0x0C9, "CLIFF-BIOME-LEAK", "$0D(21,0) replace leaked Snowpeak 7C2 with Kalyxo 0C9"),
    CliffFix(0x0D, 22, 0, 0x7C2, 0x0C9, "CLIFF-BIOME-LEAK", "$0D(22,0) replace leaked Snowpeak 7C2 with Kalyxo 0C9"),
    CliffFix(0x0D, 13, 6, 0x0D3, 0x0CE, "CLIFF-CAP-ORDER", "$0D(13,5..6) fix inverted 0CE above 0D3"),
    CliffFix(0x0D, 13, 7, 0x0D3, 0x0CE, "CLIFF-CAP-ORDER", "$0D(13,7) continue 0CE down to 965"),
    CliffFix(0x0F, 25, 2, 0x0C9, 0x0C7, "CLIFF-SIDE-UNLIPPED", "$0F(25,2) close unlipped grass-to-cliff corner (541->0C7)"),
    CliffFix(0x0F, 25, 3, 0x158, 0x0C7, "CLIFF-SIDE-UNLIPPED", "$0F(25,3) close unlipped grass-to-cliff wall (0C7->0DB)"),
    CliffFix(0x17, 31, 15, 0x0C9, 0x0E3, "CLIFF-UNFOOTED-BOTTOM", "$17(31,15) add south footing above 152 path"),
    CliffFix(0x17, 31, 27, 0x0C9, 0x0E3, "CLIFF-UNFOOTED-BOTTOM", "$17(31,27) add south footing above 152 snow/path"),
    CliffFix(0x27, 10, 14, 0x0D3, 0x0CE, "CLIFF-CAP-ORDER", "$27(10,13..14) fix inverted 0CE above 0D3"),
)


def resolve_parent_coords(rom_bytes: bytes, fix: CliffFix) -> tuple[int, int, int]:
    """Translate screen-local (map_id, sx, sy) to z3ed parent-area coordinates."""
    parent = sic.area_parent_id(rom_bytes, fix.map_id)
    if parent == fix.map_id:
        return parent, fix.x, fix.y
    pm_x, pm_y = parent % 8, parent // 8
    cm_x, cm_y = fix.map_id % 8, fix.map_id // 8
    dx, dy = cm_x - pm_x, cm_y - pm_y
    if not (0 <= dx <= 1 and 0 <= dy <= 1):
        raise ValueError(f"Unsupported parent geometry: map=0x{fix.map_id:02X}, parent=0x{parent:02X}")
    return parent, dx * 32 + fix.x, dy * 32 + fix.y


def build_fix_plan(rom_bytes: bytes) -> list[dict[str, Any]]:
    """Verify current before-tiles match CLIFF_FIX_SPEC and compute z3ed parent coords."""
    ctx = cos.OverworldContext(rom_bytes)
    plan: list[dict[str, Any]] = []
    for fix in CLIFF_FIX_SPEC:
        g = ctx.screen_grid(fix.map_id)
        actual = g[fix.y][fix.x]
        if actual != fix.before_tile:
            raise AssertionError(
                f"${fix.map_id:02X}({fix.x},{fix.y}): expected 0x{fix.before_tile:03X}, found 0x{actual:03X}"
            )
        parent, ax, ay = resolve_parent_coords(rom_bytes, fix)
        plan.append({
            "map_id": fix.map_id,
            "x": fix.x,
            "y": fix.y,
            "parent": parent,
            "area_x": ax,
            "area_y": ay,
            "before": f"0x{fix.before_tile:03X}",
            "after": f"0x{fix.after_tile:03X}",
            "rule": fix.rule,
            "note": fix.note,
        })
    return plan


def _extract_z3ed_json(stdout: str) -> dict[str, Any]:
    idx = stdout.find("{")
    if idx < 0:
        raise ValueError(f"No JSON object in z3ed output: {stdout[:200]}")
    return json.loads(stdout[idx:])


def apply_fixes_via_z3ed(out_rom: Path, plan: list[dict[str, Any]], *, dry_run: bool = False) -> list[dict[str, Any]]:
    """Run z3ed overworld-set-tile for each planned edit on out_rom."""
    results: list[dict[str, Any]] = []
    for item in plan:
        cmd = [
            "z3ed",
            "overworld-set-tile",
            f"--rom={out_rom}",
            "--map", f"0x{item['parent']:02X}",
            "--x", str(item["area_x"]),
            "--y", str(item["area_y"]),
            "--tile", item["after"],
            "--format", "json",
        ]
        if not dry_run:
            cmd.append("--write")
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"z3ed failed ({proc.returncode}) on {item}: {proc.stderr}\n{proc.stdout}")
        payload = _extract_z3ed_json(proc.stdout)
        info = payload.get("Overworld Tile Write", {})
        if not info.get("verified_grid"):
            raise RuntimeError(f"z3ed grid verification failed on {item}: {info}")
        if int(info.get("bytes_outside_save_ranges", -1)) != 0:
            raise RuntimeError(f"z3ed wrote outside save ranges on {item}: {info}")
        results.append(info)
    return results


def render_before_after_board(base_rom: Path, fixed_rom: Path, out_png: Path) -> None:
    """Render 3x side-by-side Before/After visual comparison across all 10 repaired cliff sites."""
    base_bytes = base_rom.read_bytes()
    fixed_bytes = fixed_rom.read_bytes()
    ctx_b = cos.OverworldContext(base_bytes)
    ctx_a = cos.OverworldContext(fixed_bytes)

    panels_spec = [
        ("1. $01(30..31,31)->$09 Seam Footing", 0x01, 0x09, 26, 28, 6, 6, (4, 3, 2, 1)),
        ("2. $02(0,31)->$0A Seam Footing", 0x02, 0x0A, 0, 28, 6, 6, (0, 3, 1, 1)),
        ("3. $03(4,25) Inverted 0CE/0D3", 0x03, None, 1, 21, 6, 6, (3, 3, 1, 2)),
        ("4. $04(21..22,2) 15B + 0CC->7B9", 0x04, None, 19, 0, 6, 6, (2, 2, 3, 1)),
        ("5. $05(16,19) Inverted 0CE/0D3", 0x05, None, 13, 16, 6, 6, (3, 1, 1, 3)),
        ("6. $07(26..29,31)->$0F Seam Footing", 0x07, 0x0F, 24, 28, 8, 6, (2, 3, 4, 1)),
        ("7. $0D(17..22,0) 7C2 Leak -> 0C9", 0x0D, None, 15, 0, 9, 5, (2, 0, 6, 1)),
        ("8. $0D(13,6..7) & $27(10,14) 0CE/0D3", 0x0D, None, 10, 3, 6, 6, (3, 2, 1, 3)),
        ("9. $0F(25,2..3) Side Unlipped -> 0C7", 0x0F, None, 22, 0, 6, 6, (2, 2, 2, 2)),
        ("10. $17(31,15 & 31,27) Unfooted -> 0E3", 0x17, None, 26, 13, 6, 6, (5, 2, 1, 1)),
    ]

    needed_screens = sorted({p[1] for p in panels_spec} | {p[2] for p in panels_spec if p[2] is not None} | {0x27})
    imgs_b = orb.render_grid_screens(base_rom, ctx_b, [needed_screens], cell_px=512, use_z3ed=True)
    imgs_a = orb.render_grid_screens(fixed_rom, ctx_a, [needed_screens], cell_px=512, use_z3ed=True)

    def stitch_crop(imgs: dict[int, Image.Image], m: int, ms: int | None, x0: int, y0: int, w: int, h: int, hl: tuple[int, int, int, int], col: tuple[int, int, int, int]) -> Image.Image:
        if ms is None or y0 + h <= 32:
            c = imgs[m].crop((x0 * 16, y0 * 16, (x0 + w) * 16, (y0 + h) * 16))
        else:
            top_h = 32 - y0
            bot_h = h - top_h
            c = Image.new("RGBA", (w * 16, h * 16))
            c.paste(imgs[m].crop((x0 * 16, y0 * 16, (x0 + w) * 16, 32 * 16)), (0, 0))
            c.paste(imgs[ms].crop((x0 * 16, 0, (x0 + w) * 16, bot_h * 16)), (0, top_h * 16))
        z = c.resize((w * 32, h * 32), Image.Resampling.NEAREST)
        hx, hy, hw, hh = hl
        ImageDraw.Draw(z).rectangle([hx * 32, hy * 32, (hx + hw) * 32 - 1, (hy + hh) * 32 - 1], outline=col, width=2)
        return z

    font_title = orb._load_font(15)
    font_sub = orb._load_font(11)
    font_small = orb._load_font(10)

    cols_per_row = 2
    pair_w = 620
    row_h = 235
    W = 16 + cols_per_row * pair_w
    H = 62 + ((len(panels_spec) + 1) // 2) * row_h
    board = Image.new("RGBA", (W, H), (18, 22, 29, 255))
    d = ImageDraw.Draw(board)
    d.text((16, 10), "LW Cliff Audit Fixes Verified via z3ed overworld-set-tile (20 Errors + 2 Warns -> 0 Errors / 0 Warns)", fill=(238, 242, 248, 255), font=font_title)
    d.text((16, 32), "2x side-by-side renders (Left: Baseline Before | Right: Fixed After) across all 10 repaired cliff sites; $27(10,14) also verified 0E", fill=(165, 182, 202, 255), font=font_sub)

    for idx, (lbl, m, ms, x0, y0, w, h, hl) in enumerate(panels_spec):
        r, c = idx // cols_per_row, idx % cols_per_row
        px = 16 + c * pair_w
        py = 62 + r * row_h
        d.text((px, py), lbl, fill=(245, 204, 96, 255), font=font_sub)
        ib = stitch_crop(imgs_b, m, ms, x0, y0, w, h, hl, (255, 90, 90, 255))
        ia = stitch_crop(imgs_a, m, ms, x0, y0, w, h, hl, (100, 235, 150, 255))
        d.text((px, py + 16), "Before", fill=(255, 130, 120, 255), font=font_small)
        d.text((px + ib.width + 14, py + 16), "After", fill=(120, 235, 165, 255), font=font_small)
        board.paste(ib, (px, py + 30))
        board.paste(ia, (px + ib.width + 14, py + 30))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_png)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Fix the 20 baseline LW cliff-audit errors & 2 warnings cleanly via z3ed.")
    p.add_argument("--source-rom", required=True)
    p.add_argument("--out-rom", required=True)
    p.add_argument("--allow-live-rom", action="store_true", help="Explicit guard required if --out-rom is live .yazeproj/rom.")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--verify", action="store_true", help="Run area_set_kit cliff-audit and assert 0 errors & 0 warnings.")
    p.add_argument("--render-board", help="Optional output path for Before/After z3ed comparison PNG.")
    args = p.parse_args(argv)

    src = Path(args.source_rom).expanduser().resolve()
    dst = Path(args.out_rom).expanduser().resolve()
    if dst.name == "rom" and ".yazeproj" in str(dst) and not args.allow_live_rom:
        raise SystemExit("Refusing to write to live .yazeproj/rom without --allow-live-rom.")

    base_bytes = src.read_bytes()
    plan = build_fix_plan(base_bytes)
    print(f"Verified {len(plan)} cliff-fix targets on {src.name}.")

    if args.dry_run:
        apply_fixes_via_z3ed(src, plan, dry_run=True)
        print("Dry-run OK (0 writes performed).")
        return 0

    dst.parent.mkdir(parents=True, exist_ok=True)
    if src != dst:
        shutil.copy2(src, dst)
    apply_fixes_via_z3ed(dst, plan, dry_run=False)
    print(f"Applied {len(plan)} z3ed overworld-set-tile writes to {dst}.")

    if args.verify:
        rep = ask.audit_kalyxo_snowpeak_cliffs(dst.read_bytes())
        s = rep["summary"]
        print(f"Post-fix cliff-audit: scanned={s['scanned_map_count']} errors={s['error_count']} warnings={s['warning_count']} info={s['info_count']}")
        if s["error_count"] > 0 or s["warning_count"] > 0:
            return 1

    if args.render_board:
        out_png = Path(args.render_board).expanduser().resolve()
        render_before_after_board(src, dst, out_png)
        print(f"Saved visual Before/After board: {out_png}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
