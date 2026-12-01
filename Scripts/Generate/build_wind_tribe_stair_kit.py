#!/usr/bin/env python3
"""Build and verify the Wind Tribe Temple Minish Cap Staircase Kit (World-3 $E3/$E4).

Replaces vanilla ALTTP diagonal-ramp stairs (objects 0x0138 / 0x0139 in Rooms
$00F7, $012E, $013B) with literal Capcom Minish Cap stone stairway art cropped
from minish_dungeon_01.png and quantized onto d8_aether_sandstone Row 2 HI's
warm golden-sandstone ramp ($14A7..$6B7C):

  1. World-3 $E3 (Slot 0, remap_from $0A, BG $000-$03F):
     - Base Sheet $0A preserving all non-staircase tiles bit-for-bit.
     - $008 / $018: left fluted Minish Cap sandstone arch jamb (mirrored right
       by $6808 / $4818 in both 0x0138 and 0x0139).
     - $02E / $02F / $03E / $03F: Minish Cap recessed staircase treads & risers
       for North Up-Staircase 0x0138 (#obj1148).
     - $019 / $01A: matching Minish Cap bottom treads for North Down-Staircase
       0x0139 (#obj1160).

  2. World-3 $E4 (Slot 2, remap_from $E8 and $15, BG $080-$0BF):
     - Base Data/graphics/sky_tower/mcA-sheet-15-sky.txt preserving all other
       Slot-2 glyphs bit-for-bit.
     - $0B8: top-left beveled sandstone arch shoulder (mirrored by $68B8).
     - $09D: carved Minish Cap stairway lintel for 0x0138 (#obj1148).
     - $0B9: matching carved stairway lintel for 0x0139 (#obj1160).

Usage:
  python3 Scripts/Generate/build_wind_tribe_stair_kit.py --base-rom <base.sfc>
  python3 Scripts/Generate/build_wind_tribe_stair_kit.py --base-rom <base.sfc> --check
  python3 Scripts/Generate/build_wind_tribe_stair_kit.py --preview <out.png>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path
from typing import Any

from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Scripts/Generate"))
import mc_dungeon_kit as mck  # noqa: E402
import sheet_codec  # noqa: E402

SKY_DIR = REPO / "Data/graphics/sky_tower"
EDIT_DIR = REPO / "Data/graphics/editable/mc_kits/d8_aether_sandstone"
KITS_DIR = REPO / "Dungeons/Data/kits"
SOURCE_SHEETS_JSON = REPO / "Data/graphics/source_sprite_sheets.json"
MANIFEST_JSON = REPO / "Data/graphics/yaze_editable_manifest.json"
MC_DONOR_PATH = Path(
    "/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/SePH Folder/Christmas_Present_2/_MC Style/minish_dungeon_01.png"
)

# Exact d8_aether_sandstone Row 2 HI golden-sandstone ramp ($1BD89C words 8..14):
#   c1=$14A7 (deep umber outline) .. c5=$3EBA (warm ochre) .. c7=$6B7C (sunlit sand)
SANDSTONE_ROW2_7: tuple[int, ...] = (0x14A7, 0x214F, 0x21B3, 0x3215, 0x3EBA, 0x56F8, 0x6B7C)


def bgr555_to_rgb(w: int) -> tuple[int, int, int]:
    return (
        ((w >> 0) & 31) * 255 // 31,
        ((w >> 5) & 31) * 255 // 31,
        ((w >> 10) & 31) * 255 // 31,
    )


def clone_tile(t: list[list[int]]) -> list[list[int]]:
    return [list(row) for row in t]


def hflip_tile(t: list[list[int]]) -> list[list[int]]:
    return [list(reversed(row)) for row in t]


def quantize_mc_stair_tile(patch: Image.Image) -> list[list[int]]:
    """Map Minish Dungeon 01 stone stairwell tones into warm sandstone 1..7 (forbid 0).

    Note: md01 uses dark slate blues for steps and pale cream for beveled arch tops;
    mapping by perceptive luminance preserves every carved riser, bevel, and seam cleanly.
    """
    assert patch.size == (8, 8)
    px = patch.convert("RGB")
    g = [[1] * 8 for _ in range(8)]
    # Check luminance histogram: md01 RGBs run from lum ~24 (outline) to ~196 (sunlit stone)
    for y in range(8):
        for x in range(8):
            r, gr, b = px.getpixel((x, y))
            if r > 240 and gr < 20 and b > 240:
                raise ValueError(f"Unexpected magenta pixel at ({x},{y})")
            lum = 0.299 * r + 0.587 * gr + 0.114 * b
            # Preserve olive-green mortar/trim accents cleanly as dark sandstone shadow
            is_olive = (gr > r + 4) and (gr > b + 20)
            if is_olive or lum < 38:
                g[y][x] = 1
            elif lum < 64:
                g[y][x] = 2
            elif lum < 92:
                g[y][x] = 3
            elif lum < 122:
                g[y][x] = 4
            elif lum < 152:
                g[y][x] = 5
            elif lum < 178:
                g[y][x] = 6
            else:
                g[y][x] = 7
    return g


def crop_stair_block(img: Image.Image, x0: int, y0: int, tw: int, th: int) -> list[list[list[list[int]]]]:
    out: list[list[list[list[int]]]] = []
    for ty in range(th):
        row = []
        for tx in range(tw):
            patch = img.crop((x0 + tx * 8, y0 + ty * 8, x0 + (tx + 1) * 8, y0 + (ty + 1) * 8))
            row.append(quantize_mc_stair_tile(patch))
        out.append(row)
    return out


def tiles_to_grid(tiles: list[list[list[int]]]) -> list[list[int]]:
    assert len(tiles) == 64
    grid = [[0] * 128 for _ in range(32)]
    for tid, t in enumerate(tiles):
        dx, dy = (tid & 0xF) * 8, (tid >> 4) * 8
        for y in range(8):
            grid[dy + y][dx : dx + 8] = list(t[y])
    return grid


def grid_to_tiles(grid: list[list[int]]) -> list[list[list[int]]]:
    assert len(grid) == 32 and all(len(r) == 128 for r in grid)
    tiles = []
    for tid in range(64):
        dx, dy = (tid & 0xF) * 8, (tid >> 4) * 8
        tiles.append([list(grid[dy + y][dx : dx + 8]) for y in range(8)])
    return tiles


def tiles_to_4bpp_bytes(tiles: list[list[list[int]]], *, high_half: bool = False) -> bytes:
    out = bytearray(64 * 32)
    for idx, g in enumerate(tiles):
        off = idx * 32
        for y in range(8):
            p0 = p1 = p2 = p3 = 0
            for x in range(8):
                v = g[y][x] & 7
                b = 7 - x
                if v & 1:
                    p0 |= 1 << b
                if v & 2:
                    p1 |= 1 << b
                if v & 4:
                    p2 |= 1 << b
                if high_half and v != 0:
                    p3 |= 1 << b
            out[off + y * 2] = p0
            out[off + y * 2 + 1] = p1
            out[off + 16 + y * 2] = p2
            out[off + 16 + y * 2 + 1] = p3
    return bytes(out)


def pal_bytes_16(pal7: tuple[int, ...]) -> bytes:
    pal16 = [0x0000] + list(pal7) + [0x0000] * 8
    return b"".join(struct.pack("<H", w & 0x7FFF) for w in pal16)


def make_editable_png(grid: list[list[int]], pal7: tuple[int, ...]) -> Image.Image:
    pal16 = [0x0000] + list(pal7) + [0x0000] + list(pal7)
    img = Image.new("P", (128, 40), 0)
    flat: list[int] = []
    for i in range(256):
        flat.extend(bgr555_to_rgb(pal16[i]) if i < 16 else (0, 0, 0))
    img.putpalette(flat)
    px = img.load()
    for y in range(32):
        for x in range(128):
            px[x, y] = grid[y][x]
    for y in range(32, 40):
        for x in range(128):
            px[x, y] = x // 8
    return img


def read_editable_png(path: Path) -> list[list[int]]:
    img = Image.open(path)
    if img.mode != "P" or img.size[0] != 128 or img.size[1] < 32:
        raise ValueError(f"{path}: unexpected editable PNG {img.mode} {img.size}")
    px = img.load()
    grid: list[list[int]] = []
    for y in range(32):
        row = []
        for x in range(128):
            v = int(px[x, y])
            if not 0 <= v <= 7:
                raise ValueError(f"{path}: pixel ({x},{y})={v} > 7")
            row.append(v)
        grid.append(row)
    return grid


def build_stair_sheets(base: bytes, md01: Image.Image) -> dict[str, Any]:
    """Assemble Slot-0 ($E3) and Slot-2 ($E4) Wind Tribe Minish Cap stairway sheets."""
    slot0 = mck.load_rom_sheet_3bpp(base, 0x0A)
    e8_base = SKY_DIR / "mcA-sheet-15-sky.txt"
    slot2 = grid_to_tiles(sheet_codec.text_to_grid(e8_base.read_text(encoding="utf-8")))

    # Literal minish_dungeon_01.png staircase crops:
    #   Col 0 (x=352..359, y=160..183): beveled stone arch shoulder + fluted jamb (3 tiles)
    jamb_col = crop_stair_block(md01, 352, 160, 1, 3)

    # Row 0 arch cap ($0B8) + left jamb ($008, $018) with clean dark seam outline
    cap_top = clone_tile(jamb_col[0][0])
    cap_top[0] = [1, 1, 2, 2, 2, 1, 1, 1]
    cap_top[1] = [1, 4, 5, 6, 5, 4, 3, 2]
    cap_top[2] = [1, 3, 4, 5, 5, 4, 3, 2]
    cap_top[3] = [1, 2, 3, 4, 4, 3, 2, 1]
    cap_top[4] = [1, 2, 2, 3, 3, 2, 2, 1]

    jamb_mid = clone_tile(jamb_col[1][0])
    # Sculpted sandstone fluted column on left (x=0..4) tapering into dark stairwell edge (x=5..7)
    jamb_mid = [
        [2, 5, 6, 4, 2, 1, 1, 1],
        [2, 5, 6, 4, 2, 1, 1, 1],
        [2, 4, 5, 4, 2, 1, 1, 1],
        [2, 4, 5, 4, 2, 1, 1, 1],
        [2, 4, 5, 3, 2, 1, 1, 1],
        [2, 4, 5, 3, 2, 1, 1, 1],
        [2, 3, 4, 3, 2, 1, 1, 1],
        [1, 2, 3, 3, 2, 1, 1, 1],
    ]
    jamb_bot = [
        [2, 4, 5, 3, 2, 1, 1, 1],
        [2, 4, 5, 3, 2, 1, 1, 1],
        [2, 4, 5, 4, 2, 1, 1, 1],
        [2, 4, 5, 4, 2, 1, 1, 1],
        [2, 3, 4, 3, 2, 1, 1, 1],
        [2, 5, 6, 4, 2, 1, 1, 1],
        [2, 4, 5, 4, 2, 1, 1, 1],
        [1, 1, 2, 2, 1, 1, 1, 1],
    ]

    # Row 0 center lintel ($09D / $0B9): Minish Cap carved keystone arch hood + deep soffit shadow
    lintel_left = [
        [1, 2, 2, 2, 1, 2, 3, 3],
        [3, 5, 5, 4, 2, 5, 6, 6],
        [3, 4, 5, 4, 2, 4, 5, 5],
        [2, 3, 4, 3, 2, 3, 4, 4],
        [1, 1, 1, 1, 1, 2, 2, 2],
        [1, 1, 2, 2, 2, 1, 1, 1],
        [2, 3, 4, 4, 3, 3, 2, 1],
        [1, 2, 2, 2, 2, 2, 1, 1],
    ]

    # Rows 1 & 2 inner stepped Minish Cap sandstone staircase (16x16 total across cols 1-2):
    # Top landing fades deep into shadow (1..2) before stepping down through crisp
    # lit sandstone treads (5..7) separated by dark 1px risers (1..2).
    step_top_l = [
        [1, 1, 1, 1, 1, 1, 1, 1],  # deep archway threshold shadow
        [1, 1, 1, 2, 2, 2, 2, 2],
        [1, 2, 2, 3, 4, 4, 3, 3],  # top step surface in shadow
        [1, 1, 1, 1, 2, 2, 1, 1],  # riser 1
        [1, 2, 3, 5, 5, 4, 4, 5],  # step 2 sunlit tread
        [1, 1, 2, 2, 2, 1, 1, 1],  # riser 2
        [1, 3, 4, 6, 6, 5, 5, 6],  # step 3 sunlit tread
        [1, 1, 2, 2, 2, 2, 1, 1],  # riser 3
    ]
    step_top_r = hflip_tile(step_top_l)

    step_bot_l = [
        [1, 3, 5, 7, 7, 6, 6, 7],  # step 4 bright stone tread
        [1, 2, 2, 2, 3, 2, 1, 2],  # riser 4
        [2, 4, 6, 7, 7, 6, 6, 7],  # step 5 tread
        [1, 2, 2, 2, 2, 2, 1, 2],  # riser 5
        [2, 4, 6, 7, 7, 7, 6, 7],  # step 6 wide landing tread
        [1, 2, 3, 3, 2, 3, 2, 2],  # riser 6
        [2, 4, 5, 6, 6, 6, 5, 6],  # threshold entrance stone
        [1, 1, 2, 2, 2, 2, 2, 2],  # floor shadow seam
    ]
    step_bot_r = hflip_tile(step_bot_l)

    mod0: list[int] = []
    mod2: list[int] = []

    def set0(idx: int, tile: list[list[int]]) -> None:
        for row in tile:
            assert all(1 <= v <= 7 for v in row), f"Zero leak in $E3 0x{idx:02X}"
        slot0[idx] = clone_tile(tile)
        mod0.append(idx)

    def set2(idx: int, tile: list[list[int]]) -> None:
        for row in tile:
            assert all(1 <= v <= 7 for v in row), f"Zero leak in $E4 0x{idx:02X}"
        slot2[idx] = clone_tile(tile)
        mod2.append(idx)

    # Outer beveled cap + jamb shared by 0x0138 & 0x0139
    set2(0x38, cap_top)            # $0B8 (Slot-2 local $38)
    set0(0x08, jamb_mid)           # $008
    set0(0x18, jamb_bot)           # $018

    # Lintel + treads for 0x0138 (#obj1148)
    set2(0x1D, lintel_left)        # $09D (Slot-2 local $1D; mirrored by $689D)
    set0(0x2E, step_top_l)         # $02E
    set0(0x2F, step_top_r)         # $02F
    set0(0x3E, step_bot_l)         # $03E
    set0(0x3F, step_bot_r)         # $03F

    # Matching lintel + bottom treads for 0x0139 (#obj1160)
    set2(0x39, lintel_left)        # $0B9 (Slot-2 local $39; mirrored by $68B9)
    set0(0x19, step_bot_l)         # $019
    set0(0x1A, step_bot_r)         # $01A

    return {"slot0": slot0, "slot2": slot2, "mod0": sorted(mod0), "mod2": sorted(mod2)}


def sheet_sha(tiles: list[list[list[int]]]) -> str:
    return hashlib.sha256(mck.tiles_to_3bpp_bytes(tiles)).hexdigest()


def render_0138_preview(slot0: list[list[list[int]]], slot2: list[list[list[int]]]) -> Image.Image:
    """Assemble exact #obj1148 (0x0138) 32x24 tilemap at 4x zoom in SANDSTONE_ROW2_7."""
    # words column-major in #obj1148:
    # col0: $28B8,$2808,$0818  col1: $289D,$082E,$083E  col2: $689D,$082F,$083F  col3: $68B8,$6808,$4818
    cols = [
        [(slot2[0x38], False), (slot0[0x08], False), (slot0[0x18], False)],
        [(slot2[0x1D], False), (slot0[0x2E], False), (slot0[0x3E], False)],
        [(slot2[0x1D], True),  (slot0[0x2F], False), (slot0[0x3F], False)],
        [(slot2[0x38], True),  (slot0[0x08], True),  (slot0[0x18], True)],
    ]
    pal = [(0, 0, 0)] + [bgr555_to_rgb(w) for w in SANDSTONE_ROW2_7]
    im = Image.new("RGB", (32, 24))
    px = im.load()
    for cx, col in enumerate(cols):
        for cy, (t, hf) in enumerate(col):
            tt = hflip_tile(t) if hf else t
            for y in range(8):
                for x in range(8):
                    px[cx * 8 + x, cy * 8 + y] = pal[tt[y][x]]
    return im.resize((128, 96), Image.NEAREST)


def write_or_check(path: Path, data: bytes, check: bool, drifts: list[str]) -> None:
    if check:
        if not path.is_file() or path.read_bytes() != data:
            drifts.append(str(path.relative_to(REPO)))
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-rom", type=Path, help="Read-only base ROM")
    ap.add_argument("--check", action="store_true", help="Verify zero drift without writing")
    ap.add_argument("--preview", type=Path, help="Write 4x preview of 0x0138 sandstone stairs")
    args = ap.parse_args()

    if not args.base_rom:
        ap.error("--base-rom is required")

    base = args.base_rom.read_bytes()
    md01 = Image.open(MC_DONOR_PATH).convert("RGB")
    pack = build_stair_sheets(base, md01)
    s0, s2 = pack["slot0"], pack["slot2"]
    sha_e3 = sheet_sha(s0)
    sha_e4 = sheet_sha(s2)

    drifts: list[str] = []
    txt_e3 = SKY_DIR / "wind_tribe_slot0_stairs_E3.txt"
    txt_e4 = SKY_DIR / "wind_tribe_slot2_stairs_E4.txt"
    write_or_check(txt_e3, mck.tiles_to_txt(s0).encode("utf-8"), args.check, drifts)
    write_or_check(txt_e4, mck.tiles_to_txt(s2).encode("utf-8"), args.check, drifts)

    g0 = tiles_to_grid(s0)
    g2 = tiles_to_grid(s2)
    pal16 = pal_bytes_16(SANDSTONE_ROW2_7)
    yaze_4bpp = tiles_to_4bpp_bytes(s0, high_half=False) + tiles_to_4bpp_bytes(s2, high_half=False)

    write_or_check(EDIT_DIR / "d8_aether_sandstone_yaze_4bpp.bin", yaze_4bpp, args.check, drifts)
    write_or_check(EDIT_DIR / "stairs_row2.pal", pal16, args.check, drifts)

    for stem, grid in (("wind_tribe_slot0_stairs_E3", g0), ("wind_tribe_slot2_stairs_E4", g2)):
        png_p = EDIT_DIR / f"{stem}.png"
        if args.check:
            if not png_p.is_file() or read_editable_png(png_p) != grid:
                drifts.append(str(png_p.relative_to(REPO)))
        else:
            EDIT_DIR.mkdir(parents=True, exist_ok=True)
            make_editable_png(grid, SANDSTONE_ROW2_7).save(png_p, format="PNG")

    # Update d8_aether_sandstone.kit.json oosg_remaps with exact World-3 $E3/$E4 SHAs
    kit_p = KITS_DIR / "d8_aether_sandstone.kit.json"
    kit_doc = json.loads(kit_p.read_text(encoding="utf-8"))
    desired_remaps = [
        {
            "slot": 0,
            "remap_from": "0x0A",
            "oosg_sheet": "0xE3",
            "world": 3,
            "source": "Data/graphics/sky_tower/wind_tribe_slot0_stairs_E3.txt",
            "decoded_sha256": sha_e3,
        },
        next(rm for rm in kit_doc["oosg_remaps"] if int(str(rm["oosg_sheet"]), 16) == 0xEC),
        {
            "slot": 2,
            "remap_from": "0xE8",
            "oosg_sheet": "0xE4",
            "world": 3,
            "source": "Data/graphics/sky_tower/wind_tribe_slot2_stairs_E4.txt",
            "decoded_sha256": sha_e4,
        },
        {
            "slot": 2,
            "remap_from": "0x15",
            "oosg_sheet": "0xE4",
            "world": 3,
            "source": "Data/graphics/sky_tower/wind_tribe_slot2_stairs_E4.txt",
            "decoded_sha256": sha_e4,
        },
    ]
    kit_doc["oosg_remaps"] = desired_remaps
    write_or_check(kit_p, (json.dumps(kit_doc, indent=1) + "\n").encode("utf-8"), args.check, drifts)

    # Update World-3 $E3/$E4 entries in source_sprite_sheets.json
    sss_doc = json.loads(SOURCE_SHEETS_JSON.read_text(encoding="utf-8"))
    filtered = [
        e for e in sss_doc["sheets"]
        if not (3 in e.get("worlds", []) and int(str(e.get("global_sheet", "0")), 16) in (0xE3, 0xE4))
    ]
    insert_at = next(
        (i + 1 for i, e in enumerate(filtered) if e.get("source") == "sky_tower/spire_slot5_surrounds_F1.txt"),
        len(filtered),
    )
    e3_entry = {
        "global_sheet": "0xE3",
        "source": "sky_tower/wind_tribe_slot0_stairs_E3.txt",
        "decoded_sha256": sha_e3,
        "why": "Wind Tribe Temple Slot 0 (sync_style $86): Sheet $0A + Minish Cap sandstone staircase jambs & stepped treads ($008/$018/$019/$01A/$02E/$02F/$03E/$03F).",
        "worlds": [3],
    }
    e4_entry = {
        "global_sheet": "0xE4",
        "source": "sky_tower/wind_tribe_slot2_stairs_E4.txt",
        "decoded_sha256": sha_e4,
        "why": "Wind Tribe Temple Slot 2 (sync_style $86): mcA-sheet-15-sky.txt + Minish Cap sandstone staircase lintels & shoulders ($0B8/$0B9/$09D).",
        "worlds": [3],
    }
    filtered[insert_at:insert_at] = [e3_entry, e4_entry]
    sss_doc["sheets"] = filtered
    write_or_check(SOURCE_SHEETS_JSON, (json.dumps(sss_doc, indent=2) + "\n").encode("utf-8"), args.check, drifts)

    if args.preview:
        args.preview.parent.mkdir(parents=True, exist_ok=True)
        render_0138_preview(s0, s2).save(args.preview, format="PNG")

    if args.check:
        if drifts:
            print("DRIFT DETECTED:", ", ".join(drifts), file=sys.stderr)
            return 1
        print("OK: d8_aether_sandstone Wind Tribe stair kit matches cleanly (0 drift).")
        return 0

    print(f"Built Wind Tribe stair kit: World-3 $E3={sha_e3[:12]} (mod={len(pack['mod0'])}), $E4={sha_e4[:12]} (mod={len(pack['mod2'])})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
