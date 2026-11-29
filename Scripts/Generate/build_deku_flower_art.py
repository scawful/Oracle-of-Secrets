#!/usr/bin/env python3
"""Generate or verify the 4BPP Majora's Mask-style ground Deku Flower pad art.

Output:
  Data/graphics/items/deku_flower_pad.4bpp (512 bytes = $0200 = 4 x 16x16 blocks)

Each 128-byte block is stored in SNES 16x16 OBJ row-major DMA order:
  +$00..$3F (64 B): Top 8x8 tile pair (TL 32B + TR 32B)
  +$40..$7F (64 B): Bottom 8x8 tile pair (BL 32B + BR 32B)

Block map (streamed during VBlank by DekuLeaf_NmiUpload in Bank $32, <= 256B/frame):
  Stage 1 ($80 -> $81, 256 B):
    0 (+$000): Open Launch Pad Top-Left  -> VRAM $5800/$5900 (CHR $80; H-flipped for Top-Right)
    1 (+$080): Open Launch Pad Bot-Left  -> VRAM $5820/$5920 (CHR $82; H-flipped for Bot-Right)
  Stage 2 ($81 -> $01, 256 B):
    2 (+$100): Burrowed Coiled Bud Top-L -> VRAM $5A00/$5B00 (CHR $A0; H-flipped for Top-Right)
    3 (+$180): Burrowed Coiled Bud Bot-L -> VRAM $5A20/$5B20 (CHR $A2; H-flipped for Bot-Right)

Palette invariant:
  Authored strictly against ALTTP Universal OAM Palette 1 (SP1, attr $23 normal /
  $63 H-flip). Renders identically on every Overworld map and Dungeon room with
  zero custom palette allocation and zero dependency on Sheet 0xB8.

Usage:
  python3 Scripts/Generate/build_deku_flower_art.py [--check] [--preview OUT.png]
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
OUT_4BPP = ROOT / "Data/graphics/items/deku_flower_pad.4bpp"

# Universal OAM Palette 1 (SP1, ROM $1BD218 / PC 0x0DD218, OAM attr $23 / $63)
FLOWER_LEGEND: dict[str, int] = {
    ".": 0,   # transparent
    "w": 1,   # #FFFFFF pure white crisp petal & stamen catchlight
    "d": 2,   # #CD3110 deep russet-crimson outer petal rim & bud fold
    "g": 3,   # #398339 deep forest emerald outer sepal leaf
    "l": 4,   # #52B494 bright sunlit emerald leaf vein highlight
    "k": 5,   # #292929 ALTTP charcoal outline & leaf crease
    "y": 6,   # #FFCD20 bright sunny Majora's Mask golden-yellow stamen
    "o": 7,   # #FF7331 warm amber-orange inner petal shading
    "B": 8,   # #000000 deep central burrow opening
    "t": 10,  # #CD5A31 warm burnt-ochre inner funnel depth
    "r": 11,  # #B42929 deep rose-crimson petal shade
    "p": 12,  # #E67373 iconic Majora's Mask coral-pink petal body
    "h": 14,  # #BDBBCD soft pearl-mist dewy rim highlight
}

SP1_PREVIEW_RGB: dict[int, tuple[int, int, int, int]] = {
    0:  (0, 0, 0, 0),
    1:  (255, 255, 255, 255),
    2:  (205, 49, 16, 255),
    3:  (57, 131, 57, 255),
    4:  (82, 180, 148, 255),
    5:  (41, 41, 41, 255),
    6:  (255, 205, 32, 255),
    7:  (255, 115, 49, 255),
    8:  (0, 0, 0, 255),
    10: (205, 90, 49, 255),
    11: (180, 41, 41, 255),
    12: (230, 115, 115, 255),
    14: (189, 189, 205, 255),
}

# STATIC 32x32 Stepped Emerald Leaf Rosette (left 16x32 half; right half is H-flipped).
# Modeled directly on original_deku_flower_ref.png with selective green outlining (sel-out):
# zero heavy black outer borders; dark forest emerald (g) contours, sunlit leaf ridges (l),
# and crisp charcoal shadows (k) reserved strictly for recessed interior frond folds.
# Shared BYTE-FOR-BYTE between Open Pad and Coiled Bud.
MM_LEAF_BASE_LEFT: list[str] = [
    "..........gggggg",  # 00 rounded upper crown foliage
    ".......ggggggggg",  # 01
    "....gggggggglggg",  # 02 sunlit upper leaf rib
    "...gggkkkggglggg",  # 03 NW diagonal leaf shadow tuck
    "...ggkllgggggggg",  # 04 NW sunlit leaf lobe
    "..ggkllggggggggg",  # 05
    "..ggkglggkgggggg",  # 06 smooth emerald inner frond fold
    "..gggkggkgkggggg",  # 07
    "..gggkgkgggggggg",  # 08
    "..gggggkggllgggg",  # 09 inner calyx bed (exposed when closed!)
    ".gggggggggglgggg",  # 10 West-mid leaf shoulder
    ".gglggggggglgggg",  # 11 subtle outer highlight
    "ggglgggggggggggg",  # 12 crisp serrated outer tip
    ".ggggkkkgggggggg",  # 13 recessed dividing shadow line
    ".ggllggggggggggg",  # 14 lower-flank sunlit ridge
    "..gggggggggggggg",  # 15
    "..ggggkkkggggggg",  # 16 SW diagonal leaf upper shadow tuck
    "ggggkggggggggggg",  # 17 SW diagonal leaf body
    ".gggkkgglggggggg",  # 18 SW sunlit leaf lobe
    "..ggkggllggggggg",  # 19
    "...gkllggggggggg",  # 20
    "...ggkllgggggggg",  # 21 SW leaf lower contour
    "...gggkkgggggggg",  # 22
    "...ggggggggggggg",  # 23
    "....gggglggggggg",  # 24 lower swallowtail rib highlight
    ".....g.gggglgggg",  # 25
    ".........ggglggg",  # 26 6-o'clock cradle sunlit vein
    "..........gglggg",  # 27
    "..........gggggg",  # 28
    "...........ggggg",  # 29
    "............gggg",  # 30
    ".............g..",  # 31
]


def _overlay_art(base: list[str], overlay: list[str]) -> list[str]:
    """Composite non-transparent ('.' = keep base) overlay pixels onto static leaf base."""
    assert len(base) == 32 and len(overlay) == 32
    out: list[str] = []
    for br, orow in zip(base, overlay):
        assert len(br) == 16 and len(orow) == 16
        out.append("".join(bc if oc == "." else oc for bc, oc in zip(br, orow)))
    return out


# Open 32x32 Deku Flower Launch Pad (composited over MM_LEAF_BASE_LEFT):
# Lush 4 coral-rose petals with rose sel-out (r -> p -> smooth cream w), wide 18px circular
# beaded burnt-amber/gold stamen crown (t/y/o/k), and recessed charcoal-to-black burrow throat (k/B).
MM_OPEN_PETALS_LEFT: list[str] = [
    "..............rr",  # 00 North petal rose sel-out rim
    ".............rpp",  # 01 coral petal dome
    "............rpwp",  # 02 warm sunlit creamy inner bloom
    "............rpww",  # 03
    "............rppw",  # 04 soft coral fade
    "............rtdt",  # 05 tucked petal base crease
    "..........kkttyk",  # 06 12-o'clock beaded gold crown top
    ".........ktttyot",  # 07 outer amber ring + bead
    "........ktyktykt",  # 08 circular crown ring curvature
    "....rrrrktytktyt",  # 09 West petal rose sel-out rim + gold crown edge
    ".rrpppppdrtyotyk",  # 10 broad West petal + wide circular gold crown (col 8!)
    ".rpppppwprtytkkB",  # 11 sunlit cream inner bloom + shaded burrow rim (k->B)
    "rpppppwwptoytkBB",  # 12 peak petal highlight + recessed burrow core
    "rpppppwwptyotkkB",  # 13 warm amber inner collar cradling lower pit
    "rpppppwwptkoyttk",  # 14 lower crown nodules
    "grpppppprtytoyto",  # 15 West petal lower rose sel-out + ring curve
    ".krrrrrkktytyktk",  # 16 crisp shadow tuck under West petal
    "........ktkyktot",  # 17 lower outer crown beads
    ".........kttyykt",  # 18 6-o'clock crown bottom rim
    "...........krrtd",  # 19 South foreground petal tucked shadow crease
    "...........rppww",  # 20 South petal sunlit cream inner bloom
    "...........rpwww",  # 21
    "...........rppww",  # 22
    "...........rpppp",  # 23 smooth coral petal slope
    "............rppp",  # 24
    "............rppp",  # 25
    "............rppp",  # 26
    ".............rrr",  # 27 South petal rose sel-out bottom rim
    "................",  # 28
    "................",  # 29
    "................",  # 30
    "................",  # 31
]

# Burrowed / Closed 32x32 Botanical Coiled Bud (composited over EXACT SAME MM_LEAF_BASE_LEFT):
# Plump rounded tulip-lotus rosebud with soft rose sel-out (r -> p -> w) and overlapping spiral
# folds peeking a warm gold heart, cupped by pointed upturned emerald sepal bracts (g/l) + central rib.
MM_COILED_PETALS_LEFT: list[str] = [
    "................",  # 00
    "................",  # 01
    "................",  # 02
    "................",  # 03
    "..............rr",  # 04 tightly coiled rosebud apex
    ".............rpp",  # 05 curled inner petal lip
    "...........rrpwp",  # 06 rounded upper petal curve + soft inner sheen
    "..........rppprp",  # 07 smooth overlapping spiral petal seam (sel-out r, zero black wire!)
    ".........rppwprp",  # 08 rounded coral cheek swelling outward
    "........rppwwpdp",  # 09 sunlit cream highlight along curved outer petal
    "........rpwwprdy",  # 10 subtle warm gold bud heart peeking inside folded seam
    ".......rppwprroy",  # 11 lush plump lotus petal body wrapping inward
    ".......rppprrdot",  # 12 deeper shaded crimson fold along bud waist
    ".......rrppprrdk",  # 13 curved petal base meets upturned sepal tips!
    "........rrpprggr",  # 14 pointing emerald center bract rises symmetrically!
    "........ggprgglk",  # 15 twin lateral & central green sepal bracts clasping rosebud!
    "........gllgggll",  # 16 sunlit curved emerald calyx leaves wrapping bud base
    ".........kglgggg",  # 17 recessed shadow tuck under outer sepal lobe
    ".........kggllgg",  # 18 sunlit calyx cup ribs converging down
    "..........kkglgg",  # 19 crisp calyx stem cradle
    "...........kgglk",  # 20
    "............kggk",  # 21 sculpted central stem base blending cleanly into 6-o'clock cradle
    ".............klg",  # 22
    ".............kgg",  # 23
    "................",  # 24
    "................",  # 25
    "................",  # 26
    "................",  # 27
    "................",  # 28
    "................",  # 29
    "................",  # 30
    "................",  # 31
]

MM_OPEN_LEFT: list[str] = _overlay_art(MM_LEAF_BASE_LEFT, MM_OPEN_PETALS_LEFT)
MM_COILED_LEFT: list[str] = _overlay_art(MM_LEAF_BASE_LEFT, MM_COILED_PETALS_LEFT)


def _encode_8x8_4bpp(grid: list[list[int]], ox: int, oy: int) -> bytes:
    out = bytearray(32)
    for y in range(8):
        p0 = p1 = p2 = p3 = 0
        row = grid[oy + y]
        for x in range(8):
            c = row[ox + x]
            bit = 7 - x
            p0 |= ((c >> 0) & 1) << bit
            p1 |= ((c >> 1) & 1) << bit
            p2 |= ((c >> 2) & 1) << bit
            p3 |= ((c >> 3) & 1) << bit
        out[y * 2] = p0
        out[y * 2 + 1] = p1
        out[16 + y * 2] = p2
        out[16 + y * 2 + 1] = p3
    return bytes(out)


def _encode_16x16_block(rows_16x16: list[str]) -> bytes:
    assert len(rows_16x16) == 16 and all(len(r) == 16 for r in rows_16x16)
    grid = [[FLOWER_LEGEND[ch] for ch in row] for row in rows_16x16]
    # Row-major 16x16 OBJ layout: TL, TR (top 64B), BL, BR (bottom 64B)
    return (
        _encode_8x8_4bpp(grid, 0, 0)
        + _encode_8x8_4bpp(grid, 8, 0)
        + _encode_8x8_4bpp(grid, 0, 8)
        + _encode_8x8_4bpp(grid, 8, 8)
    )


def build_4bpp_bytes(*, use_builtin: bool = False) -> bytes:
    if not use_builtin:
        _gen_dir = str(Path(__file__).resolve().parent)
        if _gen_dir not in sys.path:
            sys.path.insert(0, _gen_dir)
        import sync_yaze_editable_art as _yaze_sync

        packed = _yaze_sync.try_pack_from_editable_png("deku_flower")
        if packed is not None:
            return packed
    assert len(MM_OPEN_LEFT) == 32 and len(MM_COILED_LEFT) == 32
    payload = (
        _encode_16x16_block(MM_OPEN_LEFT[0:16])
        + _encode_16x16_block(MM_OPEN_LEFT[16:32])
        + _encode_16x16_block(MM_COILED_LEFT[0:16])
        + _encode_16x16_block(MM_COILED_LEFT[16:32])
    )
    assert len(payload) == 512, f"Expected 512 bytes, got {len(payload)}"
    return payload


def _write_preview(out_path: Path) -> None:
    from PIL import Image

    canvas = Image.new("RGBA", (320, 160), (36, 42, 54, 255))
    for idx, rows in enumerate((MM_OPEN_LEFT, MM_COILED_LEFT)):
        img = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
        px = img.load()
        for y, row in enumerate(rows):
            for x, ch in enumerate(row):
                c = SP1_PREVIEW_RGB[FLOWER_LEGEND[ch]]
                px[x, y] = c
                px[31 - x, y] = c
        canvas.alpha_composite(img.resize((128, 128), Image.Resampling.NEAREST), (16 + idx * 160, 16))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify Data/graphics/items/deku_flower_pad.4bpp matches generator")
    parser.add_argument("--from-builtin", action="store_true", help="Build from built-in ASCII grids instead of Yaze editable PNG")
    parser.add_argument("--preview", type=Path, default=None, help="Optional PNG preview output path")
    args = parser.parse_args(argv)

    payload = build_4bpp_bytes(use_builtin=args.from_builtin)
    if args.preview is not None:
        _write_preview(args.preview)

    if args.check:
        if not OUT_4BPP.is_file():
            print(f"MISSING: {OUT_4BPP}", file=sys.stderr)
            return 1
        actual = OUT_4BPP.read_bytes()
        if actual != payload:
            print(f"DRIFT: {OUT_4BPP} differs from build_deku_flower_art.py ({len(actual)} vs {len(payload)} bytes)", file=sys.stderr)
            return 1
        print(f"OK: {OUT_4BPP} matches generator ({len(payload)} bytes)")
        return 0

    OUT_4BPP.parent.mkdir(parents=True, exist_ok=True)
    OUT_4BPP.write_bytes(payload)
    print(f"Wrote {OUT_4BPP} ({len(payload)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
