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
    "w": 1,   # #FFFFFF pure white crisp petal highlight
    "g": 3,   # #398339 deep forest emerald outer sepal leaf
    "l": 4,   # #52B494 bright sunlit emerald leaf highlight
    "k": 5,   # #292929 ALTTP charcoal outline
    "y": 6,   # #FFCD20 bright sunny Majora's Mask golden-yellow petal body
    "o": 7,   # #FF7331 warm amber-orange inner petal shading
    "B": 8,   # #000000 deep central burrow opening
    "t": 10,  # #CD5A31 warm burnt-ochre inner funnel depth
    "r": 11,  # #B42929 deep rose-crimson petal tip shade
    "p": 12,  # #E67373 iconic Majora's Mask coral-pink petal tip
}

SP1_PREVIEW_RGB: dict[int, tuple[int, int, int, int]] = {
    0:  (0, 0, 0, 0),
    1:  (255, 255, 255, 255),
    3:  (57, 131, 57, 255),
    4:  (82, 180, 148, 255),
    5:  (41, 41, 41, 255),
    6:  (255, 205, 32, 255),
    7:  (255, 115, 49, 255),
    8:  (0, 0, 0, 255),
    10: (205, 90, 49, 255),
    11: (180, 41, 41, 255),
    12: (230, 115, 115, 255),
}

# STATIC 32x32 Broad Multi-Lobed Emerald Leaf Rosette (left 16x32 half; right half is H-flipped).
# Traced cleanly from the approved 32x32 Deku Flower base shape: broad rounded canopy, 4 sculpted
# diagonal inner leaf lobes with sunlit highlights, notched lower skirt, and twin-tipped cradle.
# Shared BYTE-FOR-BYTE between Open Pad and Bundled Bud so the emerald leaves underneath NEVER
# move when the coral petals and golden stamen bundle up into the closed central bud!
MM_LEAF_BASE_LEFT: list[str] = [
    "..........kkkkkk",  # 00 broad rounded upper emerald canopy
    ".......kkkgggggg",  # 01
    "....kkkgglgggggg",  # 02 sunlit upper leaf rim
    "...kggkkkggggggg",  # 03 sculpted NW diagonal inner leaf lobe
    "...kgkllgkkggggg",  # 04 bright sunlit inner lobe highlight
    "..kggkllgggkkggg",  # 05 smooth dark inner lobe contour
    "..kggklgggggkggg",  # 06
    "..kggkggggggkggg",  # 07
    "..kgggkggggkgggg",  # 08
    "..kggggkggkggggg",  # 09 seamless center calyx bed
    ".kgggggggggggggg",  # 10
    ".kgggggggggggggg",  # 11 clean broad outer flank under W petal
    ".kglgggggggggggg",  # 12 gentle mid-flank sunlit sheen (exposed on Bud!)
    ".kglgggggggggggg",  # 13
    ".kgggggggggggggg",  # 14
    "kggggggggggggggg",  # 15 lower-flank emerald lobe peeks cleanly past W petal
    "kgkggggkkggggggg",  # 16
    "kggkkkkggkkggggg",  # 17 sculpted SW diagonal inner leaf lobe
    ".kggggkggggkgggg",  # 18
    "..kggklggggkgggg",  # 19 bright sunlit lower-diagonal lobe highlight
    "...kglglggkggggg",  # 20 clean contour (zero stray dots when Bud reveals base)
    "...kggllgkgggggg",  # 21
    "...kggkkkggggggg",  # 22
    "...kgggggggggggg",  # 23
    "....kgkggggggggg",  # 24 lower-skirt notches
    ".....k.kgggggggg",  # 25
    "........kggggggg",  # 26 lush lower 6-o'clock cradle leaf
    ".........kgggggg",  # 27
    "..........kgllgg",  # 28 sunlit lower cradle accent
    "...........kgggg",  # 29
    "............kggk",  # 30 twin-tipped swallowtail base
    ".............kk.",  # 31
]


def _overlay_art(base: list[str], overlay: list[str]) -> list[str]:
    """Composite non-transparent ('.' = keep base) overlay pixels onto static leaf base."""
    assert len(base) == 32 and len(overlay) == 32
    out: list[str] = []
    for br, orow in zip(base, overlay):
        assert len(br) == 16 and len(orow) == 16
        out.append("".join(bc if oc == "." else oc for bc, oc in zip(br, orow)))
    return out


# Open 32x32 Deku Flower Petals & Bumpy Stamen Ring (composited over static MM_LEAF_BASE_LEFT):
# 4 lush coral-pink/orange outer petals (N/S/E/W) + intricate two-ring bumpy golden-yellow central
# stamen crown with warm ochre/charcoal crevices around the rounded deep black center burrow.
MM_OPEN_PETALS_LEFT: list[str] = [
    ".............kkk",  # 00 crisp dark outline on North petal apex
    "............krrp",  # 01 deep rose-crimson petal rim
    "...........krppp",  # 02 full 10px wide lush North coral-pink petal
    "...........krppw",  # 03 smooth curved pearlescent dome sheen
    "...........krpww",  # 04
    "...........krppk",  # 05 stamen 12-o'clock top nodule outline
    "............kkky",  # 06 bright golden 12-o'clock stamen nodule
    "...........kkyky",  # 07 distinct bumpy outer golden nodules
    "..........kyyktk",  # 08 warm ochre-gold inner ring depth
    "....rrrr..kyktty",  # 09 West petal upper rim + bright inner-top stamen bump
    "..rrpppr.kykkyot",  # 10 notched West coral-pink petal
    ".rpppppppkktktkB",  # 11 clean petal-to-stamen seam + dark burrow opens
    "rpppppwpkyykyoBB",  # 12 bumpy golden side stamen + deep black burrow core
    "rppppwwpkyokykBB",  # 13 smooth centered pearlescent sheen on West petal
    "rpppppwpkktktkkt",  # 14 warm dark-rimmed oval burrow bottom + inner ring
    ".rrppppprkykktyy",  # 15 bright golden 6-o'clock inner stamen bump
    "..rrrrrk.kyykktk",  # 16 West petal lower rose rim + distinct bump groove
    "..........kttkty",  # 17 warm ochre underside + lower golden bump
    "...........kkyky",  # 18 lower outer bumpy golden nodules
    "...........krkkt",  # 19 South foreground coral petal (10px wide, 9px tall)
    "...........krpkk",  # 20 clean dark rim below stamen ring
    "...........krpww",  # 21 smooth curved pearlescent inner highlight
    "...........krppw",  # 22
    "...........krppp",  # 23 lush coral-pink foreground petal body
    "...........krppp",  # 24
    "...........krrpp",  # 25 deep rose-crimson curved bottom edge
    "............krrr",  # 26
    ".............kkk",  # 27 clean dark border separating petal from lower leaf
    "................",  # 28
    "................",  # 29
    "................",  # 30
    "................",  # 31
]

# Burrowed / Bundled 32x32 Deku Flower Bud (composited over EXACT SAME static MM_LEAF_BASE_LEFT):
# Compact pointed coral-and-gold tulip bud closed right over the central burrow, exposing the
# entire broad multi-lobed emerald leaf rosette rock-solid underneath!
MM_COILED_PETALS_LEFT: list[str] = [
    "................",  # 00
    "................",  # 01
    "................",  # 02
    "................",  # 03
    "................",  # 04
    "..............kk",  # 05 crisp pointed closed tulip bud apex
    ".............krr",  # 06 folded rose-coral outer petal tips
    "............krpp",  # 07
    "...........krpww",  # 08 soft pearlescent folded petal tip sheen
    "..........krwpyy",  # 09 golden-yellow stamen tucked cleanly inside folds
    ".........krppyty",  # 10
    "........krppoyty",  # 11 plump coral-pink + warm golden-amber folded petals
    "........krppoyoy",  # 12
    "........krppoyyy",  # 13 crisp folded golden center ridge
    "........krppoyoy",  # 14
    "........krrpoyoy",  # 15
    ".........krrpoyo",  # 16
    ".........kkrrpyo",  # 17
    "..........kkrpto",  # 18 warm ochre folded calyx base
    "...........kkttk",  # 19 compact tapered bud nestled into emerald rosette
    "............kkkk",  # 20
    "................",  # 21
    "................",  # 22
    "................",  # 23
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
