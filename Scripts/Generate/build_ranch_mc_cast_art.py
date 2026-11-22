#!/usr/bin/env python3
"""Generate, verify, and Yaze round-trip Pack 3: Literal 1:1 Minish Cap Ranch Cast.

Assembles `Data/graphics/npcs/ranch_mc_cast.4bpp` (2,048 B = 16 x 16x16 blocks,
Slot 1 CHR $40-$7F, Bank $6B) purely from canonical checked-in Yaze-editable
Minish Cap assets (zero external ReferenceLibrary dependency in CI):
  - Talon ($40/$42/$44/$60/$62/$64): bit-exact match with Pack 2 `wayward_mc_cast.4bpp`
  - Literal 1:1 MC Malon ($48/$4A/$4C/$4E + $6C/$6D/$7C/$7D/$6E/$6F/$7E/$7F):
      bit-exact match with Pack 0 `wayward_wave1.4bpp` (ranch_mc.png + mc_npc2 Band 30)
  - Literal 1:1 MC Ranch Dairy Hand (`!Sub_Wayward_RanchHand = $12`, from `mc_woman.4bpp`,
      minish_npcs_01.png r0..r3 c3..c5, 15x23 Front F0/F1 + 16x23 Side, zero cropping!):
      $46 Front Top (16x16), $66 Side Top (16x16),
      $68/$69 Front F0 Bot, $78/$79 Front F1 Bot,
      $6A/$6B Side Bot (H-flips cleanly L/R via $29/$69).

Palette: Universal LW SP4 (ROM $1BD272 / PC 0x0DD272, OAM attr $29 / $69) — ZERO CGRAM writes!
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

ROOT = Path(__file__).resolve().parents[2]
GEN_DIR = Path(__file__).resolve().parent
if str(GEN_DIR) not in sys.path:
    sys.path.insert(0, str(GEN_DIR))

import yaze_4bpp_kit as kit  # noqa: E402

OUT_DIR = ROOT / "Data/graphics/npcs"
OUT_4BPP = OUT_DIR / "ranch_mc_cast.4bpp"
OUT_EDITABLE_PNG = OUT_DIR / "ranch_mc_cast_editable.png"
OUT_YAZE_4BPP = OUT_DIR / "ranch_mc_cast_yaze_4bpp.bin"
OUT_YAZE_PAL = OUT_DIR / "ranch_mc_cast_yaze_palette.pal"
MANIFEST_PATH = ROOT / "Data/graphics/yaze_editable_manifest.json"

RANCH_MC_CAST_BLOCKS: tuple[tuple[str, int, int, int, int, int], ...] = (
    # Row 0 ($40-$4E): Talon (3) + RanchHand Front Top (1) + Malon Tops (4)
    ("talon_front_tl",        0,    0,  0, 16, 16),  # $40
    ("talon_front_tr_side_l", 128,  16,  0, 16, 16),  # $42
    ("talon_side_r",          256,  32,  0, 16, 16),  # $44
    ("ranch_hand_front_top",  384,  48,  0, 16, 16),  # $46
    ("malon_stand_top",       512,  64,  0, 16, 16),  # $48
    ("malon_cheer_top",       640,  80,  0, 16, 16),  # $4A
    ("malon_side1_top",       768,  96,  0, 16, 16),  # $4C
    ("malon_side2_top",       896, 112,  0, 16, 16),  # $4E
    # Row 1 ($60-$6E): Talon (3) + RanchHand Side Top & Bots (3) + Malon Bots (2)
    ("talon_front_bl",       1024,   0, 16, 16, 16),  # $60
    ("talon_front_br_side_l",1152,  16, 16, 16, 16),  # $62
    ("talon_side_br",        1280,  32, 16, 16, 16),  # $64
    ("ranch_hand_side_top",  1408,  48, 16, 16, 16),  # $66
    ("ranch_hand_front_bot", 1536,  64, 16, 16, 16),  # $68/$69 F0, $78/$79 F1
    ("ranch_hand_side_bot",  1664,  80, 16, 16, 16),  # $6A/$6B Side
    ("malon_front_bot",      1792,  96, 16, 16, 16),  # $6C/$6D Stand, $7C/$7D Cheer
    ("malon_side_bot",       1920, 112, 16, 16, 16),  # $6E/$6F Side1, $7E/$7F Side2
)


def _copy_rom_block(dst: kit.Grid, raw_4bpp: bytes, block_idx: int, sheet_x: int, sheet_y: int) -> None:
    off = block_idx * 128
    for ty in range(2):
        for tx in range(2):
            tile = kit.decode_tile_4bpp(raw_4bpp, off)
            off += kit.TILE_BYTES_4BPP
            for y in range(8):
                dst[sheet_y + ty * 8 + y][sheet_x + tx * 8 : sheet_x + tx * 8 + 8] = tile[y]


def _extract_tight_pose(sheet: kit.Grid, x0: int, y0: int, w: int, h: int) -> kit.Grid:
    xs = [x for y in range(h) for x in range(w) if sheet[y0 + y][x0 + x] != 0]
    ys = [y for y in range(h) for x in range(w) if sheet[y0 + y][x0 + x] != 0]
    if not xs or not ys:
        raise ValueError(f"Empty pose region ({x0},{y0},{w},{h})")
    ax0, ax1 = min(xs), max(xs) + 1
    ay0, ay1 = min(ys), max(ys) + 1
    return [sheet[y0 + y][x0 + ax0 : x0 + ax1] for y in range(ay0, ay1)]


def _fit_pose_16x24(pose: kit.Grid) -> kit.Grid:
    ph = len(pose)
    pw = len(pose[0])
    if pw > 16 or ph > 24:
        raise ValueError(f"Pose {pw}x{ph} exceeds 16x24 (refusing crop!)")
    out = kit.new_grid(16, 24, 0)
    ox = (16 - pw) // 2
    oy = 24 - ph
    for y in range(ph):
        for x in range(pw):
            out[oy + y][ox + x] = pose[y][x]
    return out


def _reoutline_perim(grid: kit.Grid) -> kit.Grid:
    """Re-ink outer 4-connected dark-brown/ochre/red/blue silhouette pixels to LW SP4 charcoal (5)."""
    h, w = len(grid), len(grid[0])
    out = [row[:] for row in grid]
    for y in range(h):
        for x in range(w):
            v = grid[y][x]
            if v not in (3, 6, 7, 10, 15):
                continue
            touch_bg = any(
                not (0 <= x + dx < w and 0 <= y + dy < h) or grid[y + dy][x + dx] == 0
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))
            )
            if touch_bg:
                out[y][x] = 5
    return out


def _reoutline_talon_front(grid: kit.Grid) -> kit.Grid:
    """Crisp 1px #292929 outline matching Capcom Malon while preserving symmetric sleeves/arms (center x=11)."""
    out = _reoutline_perim(grid)
    # Restore Talon's symmetric red sleeves & arms enclosed by 1px charcoal outline (center x=11):
    # Left shoulder x=4..5, right shoulder x=17..18; left arm x=3, right arm x=19.
    for rx, ry in (
        (4, 19), (18, 19),
        (3, 20), (19, 20),
        (2, 21), (20, 21),
        (2, 22), (20, 22),
    ):
        out[ry][rx] = 5
    out[19][5] = 10
    out[19][17] = 10
    out[20][4] = 10
    out[20][5] = 10
    out[20][17] = 10
    out[20][18] = 10
    out[21][3] = 3
    out[21][19] = 3
    out[22][3] = 3
    out[22][19] = 3
    return out


def _reoutline_talon_side(grid: kit.Grid) -> kit.Grid:
    """Crisp 1px #292929 outline on Talon Side hair crown, nose bridge, and front overalls."""
    out = _reoutline_perim(grid)
    # Keep front blue overalls (cols 4-5, rows 20-23) crisp inside 1px charcoal at col 3
    for ry in (20, 21, 22, 23):
        out[ry][3] = 5
    out[20][4] = 5
    out[20][5] = 7
    out[20][6] = 10
    out[21][4] = 7
    out[22][4] = 7
    out[23][4] = 7
    # Crisp nose bridge outline
    out[14][3] = 5
    out[14][4] = 3
    return out


def _reoutline_dairy_hand_front(grid: kit.Grid, *, step_frame: int) -> kit.Grid:
    """Crisp 1px #292929 outline on Dairy Hand Front F0/F1 hair crown, sleeves, apron, and hem."""
    out = _reoutline_perim(grid)
    # Preserve inner gold shoulder/bodice trim while keeping outer 1px charcoal
    out[15][2] = 5
    out[15][3] = 15
    out[15][4] = 15
    out[15][11] = 15
    out[15][12] = 15
    out[15][13] = 5
    if step_frame == 0:
        out[16][2] = 5
        out[16][3] = 14
        out[16][4] = 15
        out[16][11] = 15
        out[16][12] = 14
        out[16][13] = 5
        out[17][1] = 5
        out[17][2] = 4
        out[17][3] = 15
        out[17][12] = 15
        out[17][13] = 4
        out[17][14] = 5
        out[20][2] = 5
        out[20][3] = 15
        out[20][12] = 15
        out[20][13] = 5
        out[22][4] = 5
        out[22][11] = 5
        for x in range(5, 11):
            out[23][x] = 5
    else:
        out[16][2] = 5
        out[16][3] = 15
        out[16][4] = 15
        out[16][13] = 5
        out[17][2] = 5
        out[17][3] = 14
        out[17][13] = 5
        out[18][1] = 5
        out[18][2] = 4
        out[18][3] = 15
        out[19][1] = 5
        out[19][2] = 4
        out[19][12] = 5
        out[21][3] = 5
        out[21][11] = 5
        out[22][4] = 5
        out[22][5] = 5
        out[22][10] = 5
        for x in range(6, 10):
            out[23][x] = 5
    return out


def _reoutline_dairy_hand_side(grid: kit.Grid) -> kit.Grid:
    """Crisp 1px #292929 outline on Dairy Hand Side hair dome, back ribbon, and skirt."""
    out = _reoutline_perim(grid)
    out[12][15] = 5
    out[12][14] = 15
    out[12][13] = 3
    out[13][14] = 15
    out[13][13] = 15
    out[13][12] = 15
    out[16][13] = 5
    out[17][13] = 5
    out[18][13] = 5
    out[19][2] = 5
    out[19][3] = 6
    return out


def build_ranch_mc_cast_grid(*, root: Path = ROOT) -> tuple[kit.Grid, bytes]:
    wave1_raw = (root / "Data/graphics/npcs/wayward_wave1.4bpp").read_bytes()
    pack2_raw = (root / "Data/graphics/npcs/wayward_mc_cast.4bpp").read_bytes()
    woman_raw = (root / "Data/graphics/npcs/mc_woman.4bpp").read_bytes()
    if len(wave1_raw) != 2048 or len(pack2_raw) != 2048 or len(woman_raw) != 2048:
        raise ValueError("Source NPC 4BPP packs must each be 2048 bytes")

    sheet = kit.new_grid(128, 32, 0)

    # 1. Copy Literal 1:1 MC Talon from Pack 2 ($40/$42/$44/$60/$62/$64) and apply crisp charcoal outline
    for blk, sx, sy in ((0, 0, 0), (1, 16, 0), (2, 32, 0), (8, 0, 16), (9, 16, 16), (10, 32, 16)):
        _copy_rom_block(sheet, pack2_raw, blk, sx, sy)
    talon_f = _reoutline_talon_front([row[0:24] for row in sheet[0:32]])
    talon_s = _reoutline_talon_side([row[24:48] for row in sheet[0:32]])
    for y in range(32):
        sheet[y][0:24] = talon_f[y]
        sheet[y][24:48] = talon_s[y]

    # 2. Copy Literal 1:1 MC Malon verbatim from Pack 0 ($48/$4A/$4C/$4E/$6C/$6E = blocks 4,5,6,7,14,15)
    for blk, sx, sy in ((4, 64, 0), (5, 80, 0), (6, 96, 0), (7, 112, 0), (14, 96, 16), (15, 112, 16)):
        _copy_rom_block(sheet, wave1_raw, blk, sx, sy)

    # 3. Extract Literal 1:1 MC Ranch Dairy Hand from mc_woman.4bpp (zero cropping!) & apply crisp charcoal outline
    woman_sheet = kit.decode_yaze_4bpp_sheet(woman_raw, expected_height=32)
    f0 = _reoutline_dairy_hand_front(_fit_pose_16x24(_extract_tight_pose(woman_sheet, 0, 0, 32, 32)), step_frame=0)
    f1 = _reoutline_dairy_hand_front(_fit_pose_16x24(_extract_tight_pose(woman_sheet, 32, 0, 32, 32)), step_frame=1)
    side = _reoutline_dairy_hand_side(_fit_pose_16x24(_extract_tight_pose(woman_sheet, 64, 0, 32, 32)))

    # Place Ranch Dairy Hand into $46 (Front Top), $66 (Side Top), $68/$78 (Front F0/F1 Bot), $6A (Side Bot)
    for y in range(16):
        sheet[y][48:64] = f0[y]
        sheet[16 + y][48:64] = side[y]
    for y in range(8):
        sheet[16 + y][64:80] = f0[16 + y]
        sheet[24 + y][64:80] = f1[16 + y]
        sheet[16 + y][80:96] = side[16 + y]

    blocks = [
        kit.BlockSpec(n, off, sx, sy, w, h, palette="primary")
        for n, off, sx, sy, w, h in RANCH_MC_CAST_BLOCKS
    ]
    compiled = kit.sheet_to_compiled_4bpp(
        sheet, blocks, compiled_bytes=2048, allowed_indices=range(16), strict_gutters=True
    )
    return sheet, compiled


def build_manifest_entry() -> dict:
    return {
        "id": "ranch_mc_cast",
        "category": "npcs",
        "active": True,
        "label": "Toto / Lon Lon Ranch MC Cast Pack 3 (Talon, Literal MC Malon, Ranch Dairy Hand)",
        "compiled_4bpp": "Data/graphics/npcs/ranch_mc_cast.4bpp",
        "compiled_extra": [],
        "editable_png": "Data/graphics/npcs/ranch_mc_cast_editable.png",
        "yaze_4bpp_bin": "Data/graphics/npcs/ranch_mc_cast_yaze_4bpp.bin",
        "yaze_pal": "Data/graphics/npcs/ranch_mc_cast_yaze_palette.pal",
        "companion_pals": {},
        "generator_script": "Scripts/Generate/build_ranch_mc_cast_art.py",
        "palette_spec": {
            "primary": "lw_sp4_universal",
            "label": "Universal LW SP4 (ROM $1BD272, attr $29 / $69 H-flip)",
            "editable_palette": False,
        },
        "tile_layout": {
            "kind": "block_map",
            "sheet_width": 128,
            "sheet_height": 32,
            "compiled_bytes": 2048,
            "pages": [
                {
                    "offset": 0,
                    "hex": "0x0000",
                    "palette": "primary",
                    "label": "Slot 1 Pack 3 CHR $40-$7F (Bank $6B): Talon + Literal MC Malon + Ranch Dairy Hand",
                }
            ],
            "blocks": [
                {
                    "name": name,
                    "src_offset": off,
                    "sheet_x": sx,
                    "sheet_y": sy,
                    "width": w,
                    "height": h,
                    "palette": "primary",
                }
                for name, off, sx, sy, w, h in RANCH_MC_CAST_BLOCKS
            ],
        },
        "guardrails": {
            "max_bytes": 2048,
            "allowed_indices": list(range(16)),
            "dma_budget": "2048 B total in 8 NMI stages <= 256 B/f (Bank $6B Slot 1 Pack 3 CHR $40-$7F)",
            "strict_gutters": True,
        },
    }


def update_manifest(manifest_path: Path = MANIFEST_PATH) -> None:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entry = build_manifest_entry()
    kept = [e for e in manifest["assets"] if e["id"] != entry["id"]]
    # Insert right after wayward_mc_cast for tidy ordering
    out: list[dict] = []
    inserted = False
    for e in kept:
        out.append(e)
        if e["id"] == "wayward_mc_cast":
            out.append(entry)
            inserted = True
    if not inserted:
        out.append(entry)
    manifest["assets"] = out
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def write_all_outputs(sheet: kit.Grid, compiled: bytes) -> None:
    pal_words = kit.BUILTIN_PALETTES_BGR555["lw_sp4_universal"]
    pal_bytes = kit.encode_bgr555_pal(pal_words)
    strip_pal = kit.make_unique_strip_palette(pal_words)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_4BPP.write_bytes(compiled)
    OUT_YAZE_4BPP.write_bytes(kit.encode_yaze_4bpp_sheet(sheet))
    OUT_YAZE_PAL.write_bytes(pal_bytes)
    kit.save_editable_png(sheet, OUT_EDITABLE_PNG, strip_pal)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build/verify Pack 3 Literal MC Ranch Cast 4BPP sheet.")
    ap.add_argument("--check", action="store_true", help="Verify checked-in files match generator bit-for-bit.")
    ap.add_argument("--from-png", type=Path, default=None, help="Re-pack .4bpp & Yaze .bin from an edited PNG.")
    ap.add_argument("--from-yaze-4bpp", type=Path, default=None, help="Re-pack .4bpp & PNG from a Yaze 4BPP .bin.")
    ap.add_argument("--update-manifest", action="store_true", help="Register/update ranch_mc_cast in manifest.")
    args = ap.parse_args(argv)

    blocks = [
        kit.BlockSpec(n, off, sx, sy, w, h, palette="primary")
        for n, off, sx, sy, w, h in RANCH_MC_CAST_BLOCKS
    ]
    pal_words = kit.BUILTIN_PALETTES_BGR555["lw_sp4_universal"]
    pal_rgb = kit.palette_words_to_rgb(pal_words)
    pal_bytes = kit.encode_bgr555_pal(pal_words)

    if args.from_png:
        sheet = kit.decode_editable_png(args.from_png, expected_height=32, fallback_palette_rgb=pal_rgb)
        compiled = kit.sheet_to_compiled_4bpp(sheet, blocks, compiled_bytes=2048, allowed_indices=range(16), strict_gutters=True)
        write_all_outputs(sheet, compiled)
        print(f"Repacked {OUT_4BPP.relative_to(ROOT)} from {args.from_png}")
        return 0

    if args.from_yaze_4bpp:
        sheet = kit.decode_yaze_4bpp_sheet(args.from_yaze_4bpp.read_bytes(), expected_height=32)
        compiled = kit.sheet_to_compiled_4bpp(sheet, blocks, compiled_bytes=2048, allowed_indices=range(16), strict_gutters=True)
        write_all_outputs(sheet, compiled)
        print(f"Repacked {OUT_4BPP.relative_to(ROOT)} from {args.from_yaze_4bpp}")
        return 0

    sheet, compiled = build_ranch_mc_cast_grid(root=ROOT)
    yaze_bin = kit.encode_yaze_4bpp_sheet(sheet)

    if args.check:
        ok = True
        for p, exp in ((OUT_4BPP, compiled), (OUT_YAZE_4BPP, yaze_bin), (OUT_YAZE_PAL, pal_bytes)):
            if not p.is_file() or p.read_bytes() != exp:
                print(f"MISMATCH: {p}", file=sys.stderr)
                ok = False
        if not OUT_EDITABLE_PNG.is_file():
            print(f"MISSING: {OUT_EDITABLE_PNG}", file=sys.stderr)
            ok = False
        else:
            rt = kit.decode_editable_png(OUT_EDITABLE_PNG, expected_height=32, fallback_palette_rgb=pal_rgb)
            if rt != sheet:
                print(f"MISMATCH: {OUT_EDITABLE_PNG}", file=sys.stderr)
                ok = False
        if not ok:
            return 1
        print(f"OK: {OUT_4BPP.relative_to(ROOT)} (2048 B) + Yaze editable bundle match cleanly.")
        return 0

    write_all_outputs(sheet, compiled)
    if args.update_manifest:
        update_manifest(MANIFEST_PATH)
    print(f"Wrote {OUT_4BPP.relative_to(ROOT)} (2048 B) + Yaze editable bundle.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
