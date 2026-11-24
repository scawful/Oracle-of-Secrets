#!/usr/bin/env python3
"""Stage reproducible Snowpeak Tile16 strata fixes (0x7C2, 0x7C3, 0xDFC) & $03-$07 alignment.

Safety guarantees:
  - Copies --source-rom to --out-rom (never mutates --source-rom).
  - Refuses to write directly to live Oracle-of-Secrets.yazeproj/rom unless --allow-live-rom is passed.
  - Verifies exact pre-patch 8-byte Tile16 definitions at PC_MAP16_EXPANDED (0x1E8000) before patching.
  - Re-aligns connected wall blocks of {0x7CA, 0x7C2, 0x7C3, 0x0C9} on $03-$07 via `z3ed overworld-set-tile`
    so every vertical seam and horizontal row inside each cliff component is phase-locked to PW 0x43 strata.
"""
from __future__ import annotations

import argparse
from collections import Counter, deque
import json
from pathlib import Path
import shutil
import struct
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

WALL_FACES = frozenset({0x7CA, 0x7C2, 0x7C3, 0x0C9})
FOOTINGS = frozenset({0x0E3, 0x0DB, 0x7BF})
DOORS = frozenset({0xDFB, 0xDFC})

# Exact 16-bit SNES Tile16 quadrant patches in PC_MAP16_EXPANDED (0x1E8000)
TILE16_PATCHES: dict[int, tuple[tuple[int, int, int, int], tuple[int, int, int, int]]] = {
    # Fix BL quadrant 0x0843 -> 0x0863 so 0x7C2 = clean PW [R2 / R3]
    0x7C2: ((0x0853, 0x0854, 0x0843, 0x0864), (0x0853, 0x0854, 0x0863, 0x0864)),
    # Replace scrambled 0x7C3 with clean PW [R3 / R0] pairing cleanly with 0x0C9 [R1 / R2]
    0x7C3: ((0x0854, 0x0843, 0x0843, 0x0844), (0x0863, 0x0864, 0x0840, 0x0841)),
    # Align 0xDFC upper row [R1: 0x2843,0x2844] to match adjacent 0xDFB & above-door 0x7C3 [bot=R0]
    0xDFC: ((0x2853, 0x2854, 0x78C5, 0x78C4), (0x2843, 0x2844, 0x78C5, 0x78C4)),
}


def apply_tile16_patches_via_z3ed(src_rom: Path, out_rom: Path) -> dict[str, Any]:
    """Apply the 3 Snowpeak-exclusive Tile16 fixes cleanly via `z3ed overworld-tile16-define` (preserving Lyra CRCs)."""
    raw_src = src_rom.read_bytes()
    t16 = sic.decode_tile16_table(raw_src)
    defs_payload: list[dict[str, Any]] = []
    for tid, (before_ws, after_ws) in TILE16_PATCHES.items():
        if t16[tid] != before_ws:
            raise AssertionError(f"Tile16 0x{tid:03X} mismatch: got {t16[tid]}, expected {before_ws}")
        defs_payload.append({
            "id": f"0x{tid:03X}",
            "before": [f"0x{w:04X}" for w in before_ws],
            "quads": [f"0x{w:04X}" for w in after_ws],
        })
    tmp_defs = out_rom.with_name(f".{out_rom.stem}_tile16_defs.json")
    tmp_defs.write_text(json.dumps(defs_payload), encoding="utf-8")
    try:
        cmd = [
            "z3ed",
            "overworld-tile16-define",
            f"--rom={src_rom}",
            f"--defs={tmp_defs}",
            f"--out={out_rom}",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"z3ed overworld-tile16-define failed ({proc.returncode}): {proc.stderr}\n{proc.stdout}")
        idx = proc.stdout.find("{")
        payload = json.loads(proc.stdout[idx:]) if idx >= 0 else {}
        if int(payload.get("problem_count", 1)) != 0 or payload.get("lyra_layout") != "valid":
            raise RuntimeError(f"z3ed overworld-tile16-define validation failed: {payload}")
        return payload
    finally:
        tmp_defs.unlink(missing_ok=True)


def compute_snowpeak_wall_edits(rom_bytes: bytes) -> list[dict[str, Any]]:
    """Compute phase-locked alternating cliff wall edits across Snowpeak $03-$07.

    Within each 4-connected component of WALL_FACES ({0x7CA, 0x7C2, 0x7C3, 0x0C9}):
      - Uses footing/door parity votes: if row y+1 has footing {0x0E3,0x0DB,0x7BF}, row y prefers 0x0C9 (R1/R2);
        if row y+1 has door {0xDFB,0xDFC}, row y prefers 0x7C3 (R3/R0).
      - All cells in the component share the winning (y % 2) phase, using clean cycle (0x0C9 <-> 0x7C3)
        when anchored to footings/doors or (0x7CA <-> 0x7C2) when unanchored upper ridge, so BOTH
        vertical alternation and horizontal joins stay phase-locked with zero zigzag seams.
    """
    ctx = cos.OverworldContext(rom_bytes)
    edits: list[dict[str, Any]] = []
    for m in range(0x03, 0x08):
        g = ctx.screen_grid(m)
        seen: set[tuple[int, int]] = set()
        for sy in range(32):
            for sx in range(32):
                if (sx, sy) in seen or g[sy][sx] not in WALL_FACES:
                    continue
                comp: list[tuple[int, int]] = []
                q = deque([(sx, sy)])
                seen.add((sx, sy))
                votes: Counter[int] = Counter()  # parity (y % 2) where 0x0C9 (R1/R2) sits!
                anchored = False
                while q:
                    x, y = q.popleft()
                    comp.append((x, y))
                    if y < 31:
                        below = g[y + 1][x]
                        if below in FOOTINGS:
                            anchored = True
                            votes[y % 2] += 1
                        elif below in DOORS:
                            anchored = True
                            # Door row sits on R1, so row y above door sits on 0x7C3 (R3/R0) -> 0x0C9 sits on (y+1)%2
                            votes[(y + 1) % 2] += 1
                    for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                        if 0 <= nx < 32 and 0 <= ny < 32 and (nx, ny) not in seen and g[ny][nx] in WALL_FACES:
                            seen.add((nx, ny))
                            q.append((nx, ny))

                # Winning parity for 0x0C9 (if anchored) or 0x7CA (if unanchored upper wall)
                p0 = votes.most_common(1)[0][0] if votes else (comp[0][1] % 2)
                even_tile, odd_tile = (0x0C9, 0x7C3) if anchored else (0x7CA, 0x7C2)
                for x, y in sorted(comp, key=lambda pt: (pt[1], pt[0])):
                    target = even_tile if (y % 2) == p0 else odd_tile
                    cur = g[y][x]
                    if cur != target:
                        edits.append({
                            "map_id": m,
                            "x": x,
                            "y": y,
                            "before": f"0x{cur:03X}",
                            "after": f"0x{target:03X}",
                        })
    return edits


def apply_map_edits_via_z3ed(rom_path: Path, edits: list[dict[str, Any]]) -> None:
    """Apply Snowpeak screen edits reliably via batch `z3ed overworld-set-tiles`."""
    if not edits:
        return
    changes_payload = [
        {"map": f"0x{item['map_id']:02X}", "x": item["x"], "y": item["y"], "tile": item["after"]}
        for item in edits
    ]
    tmp_json = rom_path.with_name(f".{rom_path.stem}_strata_changes.json")
    tmp_json.write_text(json.dumps(changes_payload), encoding="utf-8")
    try:
        cmd = [
            "z3ed",
            "overworld-set-tiles",
            f"--rom={rom_path}",
            "--changes", str(tmp_json),
            "--write",
            "--format", "json",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"z3ed overworld-set-tiles failed ({proc.returncode}): {proc.stderr}\n{proc.stdout}")
        idx = proc.stdout.find("{")
        payload = json.loads(proc.stdout[idx:]) if idx >= 0 else {}
        info = payload.get("Overworld Tiles Write", {})
        if not info.get("verified_grid") or int(info.get("bytes_outside_save_ranges", -1)) != 0 or int(info.get("readback_mismatches", -1)) != 0:
            raise RuntimeError(f"z3ed safety check failed: {info}")
    finally:
        tmp_json.unlink(missing_ok=True)


def render_snowpeak_before_after(base_rom: Path, fixed_rom: Path, out_png: Path) -> None:
    """Render 2x side-by-side comparison across all 5 Mount Snowpeak screens + 3x zoom callouts."""
    ctx_b = cos.OverworldContext(base_rom.read_bytes())
    ctx_a = cos.OverworldContext(fixed_rom.read_bytes())
    imgs_b = orb.render_grid_screens(base_rom, ctx_b, [[0x03, 0x04, 0x05, 0x06, 0x07]], cell_px=512, use_z3ed=True)
    imgs_a = orb.render_grid_screens(fixed_rom, ctx_a, [[0x03, 0x04, 0x05, 0x06, 0x07]], cell_px=512, use_z3ed=True)

    crops = [
        ("1. $03 West Cliff (1..9, 15..27)", 0x03, 1, 15, 8, 12),
        ("2. $04 Twin Caves + Door (15..23, 8..19)", 0x04, 15, 8, 8, 11),
        ("3. $05 Mountain Walls (0..12, 16..27)", 0x05, 0, 16, 12, 11),
        ("4. $06 Summit Flank (18..28, 13..24)", 0x06, 18, 13, 10, 11),
        ("5. $07 East Cliffs + Cave (18..27, 13..24)", 0x07, 18, 13, 9, 11),
    ]

    font_title = orb._load_font(15)
    font_sub = orb._load_font(11)
    font_small = orb._load_font(10)

    col_w = 500
    W = 16 + 5 * col_w
    H = 66 + 2 * 280 + 40
    board = Image.new("RGBA", (W, H), (18, 22, 29, 255))
    d = ImageDraw.Draw(board)
    d.text((16, 10), "Snowpeak Tile16 & Cliff Strata Fix Stage ($03-$07 Before vs After via z3ed)", fill=(238, 242, 248, 255), font=font_title)
    d.text((16, 32), "Fixed 0x7C2 [BL 043->063], 0x7C3 [scrambled -> PW R3/R0], 0xDFC [R2->R1 matching 0xDFB] + phase-locked cliff runs", fill=(165, 182, 202, 255), font=font_sub)

    for idx, (title, m, x0, y0, w, h) in enumerate(crops):
        px = 16 + idx * col_w
        cb = imgs_b[m].crop((x0 * 16, y0 * 16, (x0 + w) * 16, (y0 + h) * 16)).resize((w * 20, h * 20), Image.Resampling.NEAREST)
        ca = imgs_a[m].crop((x0 * 16, y0 * 16, (x0 + w) * 16, (y0 + h) * 16)).resize((w * 20, h * 20), Image.Resampling.NEAREST)
        d.text((px, 60), title, fill=(245, 204, 96, 255), font=font_sub)
        d.text((px, 78), "Before (7C2 BL=043, scrambled 7C3, mixed DFB/DFC)", fill=(255, 135, 120, 255), font=font_small)
        board.paste(cb, (px, 94))
        d.rectangle([px - 1, 93, px + cb.width, 94 + cb.height], outline=(180, 75, 75, 255))
        y2 = 94 + cb.height + 16
        d.text((px, y2), "After (Phase-locked 0C9<->7C3 / 7CA<->7C2 + matched DFB/DFC)", fill=(120, 235, 165, 255), font=font_small)
        board.paste(ca, (px, y2 + 16))
        d.rectangle([px - 1, y2 + 15, px + ca.width, y2 + 16 + ca.height], outline=(80, 195, 125, 255))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_png)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Stage Snowpeak Tile16 (0x7C2/0x7C3/0xDFC) & cliff strata fixes onto a private ROM copy.")
    p.add_argument("--source-rom", required=True)
    p.add_argument("--out-rom", required=True)
    p.add_argument("--allow-live-rom", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--render-board")
    args = p.parse_args(argv)

    src = Path(args.source_rom).expanduser().resolve()
    dst = Path(args.out_rom).expanduser().resolve()
    if dst.name == "rom" and ".yazeproj" in str(dst) and not args.allow_live_rom:
        raise SystemExit("Refusing to write to live .yazeproj/rom without --allow-live-rom.")

    src_bytes = src.read_bytes()
    edits = compute_snowpeak_wall_edits(src_bytes)
    print(f"Planned {len(TILE16_PATCHES)} Tile16 definitions + {len(edits)} phase-aligned cliff cells on $03-$07.")
    if args.dry_run:
        return 0

    dst.parent.mkdir(parents=True, exist_ok=True)
    t16_info = apply_tile16_patches_via_z3ed(src, dst)
    apply_map_edits_via_z3ed(dst, edits)
    print(
        f"Applied {t16_info.get('changed_tile16_count', 0)} z3ed Tile16 patches (CRC refreshed) "
        f"+ {len(edits)} z3ed cell writes -> {dst}"
    )

    cand_bytes = dst.read_bytes()
    rep_struct = ask.audit_kalyxo_snowpeak_cliffs(cand_bytes)
    rep_t8 = ask.audit_cliff_tile8_patterns(cand_bytes, map_ids=[3, 4, 5, 6, 7])
    print(
        f"Structural cliff-audit: E={rep_struct['summary']['error_count']} W={rep_struct['summary']['warning_count']} | "
        f"Snowpeak tile8-cliff-audit: tile16_checks={rep_t8['summary']['tile16_internal_check_count']} "
        f"map_findings={rep_t8['summary']['finding_count']} {rep_t8['summary']['by_code']}"
    )
    if rep_struct["summary"]["error_count"] > 0 or rep_struct["summary"]["warning_count"] > 0:
        return 1
    if rep_t8["summary"]["tile16_internal_check_count"] > 0:
        return 1

    if args.render_board:
        out_png = Path(args.render_board).expanduser().resolve()
        render_snowpeak_before_after(src, dst, out_png)
        print(f"Saved Before/After visual comparison: {out_png}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
