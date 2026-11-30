#!/usr/bin/env python3
"""Build crisp Minish Cap-harmonized sconces & furniture tiles for D5 Glacia Estate.

Replaces blurry / flat legacy tiles in glacia_estate_timber Slot 5 & Slot 6:
  - 0x090/0x091 & 0x0B6/0x0B7 Ice Sconces ($146..$149, $156..$159, $166..$169, Pal 4 LO)
  - 0x129 Hearth / Fireplace ($14A/$14B..$17A/$17B, Pal 2 LO) from minish_inside_02 hearth silhouette
  - 0x0FDC Bookcase ($14E/$14F..$16E/$16F + $1AE/$1AF, Pal 2 LO) from royal_hyrule_library_mc2 shelves
  - 0x121 Oak Barrel ($14D/$15D/$16D, Pal 2 LO) crisp H-symmetric oak cask (0 corners -> floor)
  - 0x0FDE Nailed Crate ($178/$179, Pal 2 LO) from minish_inside_03 crate
  - 0x0DD/0x123 Banquet Table ($187..$18A, $197..$19A, Pal 5 LO) from minish_inside_02 + minish_inside_05 runner
  - 0x0FDA Table Centerpiece ($16C, $17C, $17D, Pal 5 LO) golden candelabra & banquet goblet

Preserves all MC-A walls/diagonals ($0C0..$0FB, $180..$181, $190..$191, $1A6..$1A9),
0x032/0xFF9 tiles ($182..$186, $192..$196, $1A0..$1A5), beds ($18B..$18D, $19B..$19D),
chest platform ($18E/$18F/$19E/$19F/$172), and animated kettle ($1B0..$1BF).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Scripts" / "Generate"))

import lz2 as lz2_mod  # noqa: E402
import mc_dungeon_kit as mck  # noqa: E402
import sheet_codec  # noqa: E402
import stage_wall_kit as swk  # noqa: E402

SLOT5_TXT = REPO / "Dungeons" / "Data" / "mc_kits" / "glacia_estate_timber" / "glacia_estate_timber.slot5.txt"
SLOT5_LZ2 = REPO / "Dungeons" / "Data" / "mc_kits" / "glacia_estate_timber" / "glacia_estate_timber.slot5.lz2"
SLOT6_TXT = REPO / "Dungeons" / "Data" / "kits" / "glacia_estate_timber.slot6.txt"
KIT_JSON = REPO / "Dungeons" / "Data" / "kits" / "glacia_estate_timber.kit.json"
EDIT_DIR = REPO / "Data" / "graphics" / "editable" / "mc_kits" / "glacia_estate_timber"

MC_DIR = Path("/Users/scawful/Zelda/ReferenceLibrary/sources/documents-zelda/SePH Folder/Christmas_Present_2/_MC Style")
LIB_PNG = Path("/Users/scawful/Zelda/ReferenceLibrary/organized/minish-cap/assembled/official_maps/royal_hyrule_library_mc2.png")

PAL2_LO: list[tuple[int, int, int]] = [
    (0, 0, 0), (24, 16, 16), (57, 33, 16), (90, 57, 24),
    (132, 74, 41), (181, 107, 49), (214, 148, 74), (246, 222, 148),
]
PAL4_LO: list[tuple[int, int, int]] = [
    (0, 0, 0), (24, 33, 57), (33, 57, 99), (49, 99, 165),
    (74, 140, 206), (115, 189, 231), (173, 222, 247), (239, 247, 255),
]
PAL5_LO: list[tuple[int, int, int]] = [
    (0, 0, 0), (24, 8, 16), (66, 33, 24), (107, 57, 33),
    (156, 90, 57), (115, 24, 41), (173, 41, 57), (239, 206, 148),
]


def _parse_ascii_tile(rows: list[str]) -> list[list[int]]:
    assert len(rows) == 8 and all(len(r) == 8 for r in rows)
    return [[0 if ch == "." else int(ch) for ch in r] for r in rows]


def _parse_grid_block(lines: list[str]) -> list[list[int]]:
    return [[0 if ch == "." else int(ch) for ch in row] for row in lines]


def _slice_tiles(grid: list[list[int]], tw: int, th: int) -> list[list[list[list[int]]]]:
    out = []
    for r in range(th):
        row = []
        for c in range(tw):
            row.append([list(grid[r * 8 + y][c * 8 : (c + 1) * 8]) for y in range(8)])
        out.append(row)
    return out


def _quant_luma(im: Image.Image, thresh: tuple[float, ...] = (0.14, 0.28, 0.44, 0.60, 0.76, 0.90), *, preserve_magenta: bool = True) -> list[list[int]]:
    rgb = im.convert("RGB")
    w, h = rgb.size
    px = rgb.load()
    lums = sorted(
        0.299 * p[0] + 0.587 * p[1] + 0.114 * p[2]
        for y in range(h)
        for x in range(w)
        for p in [px[x, y]]
        if not (preserve_magenta and p in ((255, 0, 255), (254, 0, 254)))
    )
    lo = lums[max(0, int(len(lums) * 0.02))]
    hi = lums[min(len(lums) - 1, int(len(lums) * 0.985))]
    span = max(20.0, hi - lo)
    out = [[1] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            p = px[x, y]
            if preserve_magenta and p == (255, 0, 255):
                out[y][x] = 0
                continue
            lum = 0.299 * p[0] + 0.587 * p[1] + 0.114 * p[2]
            t = max(0.0, min(1.0, (lum - lo) / span))
            idx = 0
            while idx < 6 and t > thresh[idx]:
                idx += 1
            out[y][x] = idx + 1
    return out


def _build_ice_sconces() -> dict[int, list[list[int]]]:
    """Crisp Temple-of-Droplets-style faceted crystal sconces on matching ashlar wall backing (Pal 4 LO)."""
    # 0x0B6 / 0x0B7 (16x32 vertical wall crystal column -> $156..$159 left, $166..$169 right).
    # Top 4px = frost coping matching 001 (7,6,5,1), rows 4..29 = dark navy stone backing + sharp faceted crystal spire,
    # rows 30..31 = floor baseboard shadow (2,1).
    v_art = [
        "7777777777777777",
        "6666666666666666",
        "5555555555555555",
        "1111111111111111",
        "2213331111333122",
        "2333146655413332",
        "2211267765421122",
        "1122245544322211",
        "2331167665411332",
        "3331277655421333",
        "2221276654421222",
        "1111266554321111",
        "2212266544322122",
        "2312277654322132",
        "2211267654321122",
        "1111256544321111",
        "2321255443321232",
        "2331266543221332",
        "2221156543211222",
        "1111145443211111",
        "2212145543112122",
        "2312214432122132",
        "2211221321121122",
        "1111122111221111",
        "2231112112211322",
        "2332111111112332",
        "2221122222211222",
        "1111223333221111",
        "2212222222222122",
        "2212222222222122",
        "2222222222222222",
        "1111111111111111",
    ]
    vt = _slice_tiles(_parse_grid_block(v_art), 2, 4)

    # 0x090 / 0x091 (32x16 horizontal wall sconce: row 0 = $146..$149, row 1 = V-flipped).
    # Note y=7 is the horizontal symmetry centerline (bright specular crystal facet spine), tapering to y=2..3 rim.
    h_top = [
        "76512332123321222222122221222221",
        "76513322133312222211122221222221",
        "76512211111111111112222221222221",
        "76511234444332221121122221222221",
        "76511455554443322112211221222221",
        "76512566665544333222221111222221",
        "76512677776655443322222221222221",
        "76512777766655443332222221222221",
    ]
    ht = _slice_tiles(_parse_grid_block(h_top), 4, 1)

    return {
        0x146: ht[0][0], 0x147: ht[0][1], 0x148: ht[0][2], 0x149: ht[0][3],
        0x156: vt[0][0], 0x157: vt[1][0], 0x158: vt[2][0], 0x159: vt[3][0],
        0x166: vt[0][1], 0x167: vt[1][1], 0x168: vt[2][1], 0x169: vt[3][1],
    }


def _build_hearth() -> dict[int, list[list[int]]]:
    """Crisp 32x32 Minish Cap carved stone & walnut fireplace with glowing ember firebox (Pal 2 LO)."""
    # H-symmetric 16x32 left half -> $14A/$14B, $15A/$15B, $16A/$16B, $17A/$17B.
    # Grounded on minish_inside_02 (400,40,32,32) stepped mantel + arched firebox silhouette + warm embers (5,6,7).
    left = [
        "1111111111111111",
        "1777777777777777",
        "1666666666666666",
        "1555555555555555",
        "1443333333333333",
        "1322222222222222",
        "1566665444444444",
        "1455554333333333",
        "1455443111111111",
        "1344331222222222",
        "1344312111111111",
        "1233211111111111",
        "1233211111111156",
        "1233211111111257",
        "1233211111112567",
        "1233211111125677",
        "1122111111256777",
        "1233211111256777",
        "1233211111125676",
        "1233211111234555",
        "1122111111123344",
        "1444321111112222",
        "1454321123444321",
        "1232211234555432",
        "1666651222222222",
        "1555543333333333",
        "1444444444444444",
        "1333333333333333",
        "1222222222222222",
        "1443333333333333",
        "1322222222222222",
        ".111111111111111",
    ]
    t = _slice_tiles(_parse_grid_block(left), 2, 4)
    return {
        0x14A: t[0][0], 0x14B: t[0][1],
        0x15A: t[1][0], 0x15B: t[1][1],
        0x16A: t[2][0], 0x16B: t[2][1],
        0x17A: t[3][0], 0x17B: t[3][1],
    }


def _build_bookcase() -> dict[int, list[list[int]]]:
    """Minish Cap Royal Library-style filled wooden bookcase ($14E/$14F..$16E/$16F + $1AE/$1AF, Pal 2 LO)."""
    # 14E/15E/16E/1AE = left outer frame (H-flipped on right edge col 5), 14F/15F/16F/1AF = tiled center books.
    shelf_left = [
        "11111111",
        "17777777",
        "16666666",
        "15555555",
        "14433333",
        "13211111",
        "14315641",
        "14315641",
    ]
    shelf_mid = [
        "11111111",
        "77777777",
        "66666666",
        "55555555",
        "33333333",
        "11111111",
        "45175134",
        "45175164",
    ]
    bay1_left = [
        "14315641",
        "14313421",
        "14312311",
        "14311111",
        "14366666",
        "14355555",
        "14322222",
        "14311111",
    ]
    bay1_mid = [
        "45175164",
        "45164153",
        "34154142",
        "23143121",
        "66666666",
        "55555555",
        "22222222",
        "11111111",
    ]
    bay2_left = [
        "14311111",
        "14316511",
        "14316514",
        "14315414",
        "14314313",
        "14312212",
        "14366666",
        "14355555",
    ]
    bay2_mid = [
        "11175111",
        "56175134",
        "56164134",
        "45154156",
        "34143145",
        "23132134",
        "66666666",
        "55555555",
    ]
    base_left = [
        "14322222",
        "13211111",
        "14444444",
        "13333333",
        "12222222",
        "12211111",
        ".111....",
        "........",
    ]
    base_mid = [
        "22222222",
        "11111111",
        "44444444",
        "33333333",
        "22222222",
        "11111111",
        "........",
        "........",
    ]
    return {
        0x14E: _parse_ascii_tile(shelf_left),
        0x14F: _parse_ascii_tile(shelf_mid),
        0x15E: _parse_ascii_tile(bay1_left),
        0x15F: _parse_ascii_tile(bay1_mid),
        0x16E: _parse_ascii_tile(bay2_left),
        0x16F: _parse_ascii_tile(bay2_mid),
        0x1AE: _parse_ascii_tile(base_left),
        0x1AF: _parse_ascii_tile(base_mid),
    }


def _build_crate_and_barrel() -> dict[int, list[list[int]]]:
    """Crisp Minish Cap nailed crate ($178/$179) and cylindrical oak barrel ($14D/$15D/$16D, Pal 2 LO)."""
    mi3 = Image.open(MC_DIR / "minish_inside_03.png").convert("RGB")
    crate_crop = mi3.crop((384, 54, 400, 70))
    cg = _quant_luma(crate_crop, thresh=(0.14, 0.30, 0.46, 0.62, 0.78, 0.91))
    # Mirror left 8px cleanly across 16px so $178, h($178) / $179, h($179) has clean perimeter & nailed planks
    crate_sym = [
        "11111111",
        "16777766",
        "16555555",
        "15444444",
        "15414433",
        "15333333",
        "11111111",
        "15434432",
    ]
    crate_bot = [
        "15434431",
        "15434433",
        "15434433",
        "14323322",
        "11111111",
        "13222222",
        "12222222",
        ".1111111",
    ]
    # Add diagonal plank shadow on top-inner corner subtly from mi3 crate feel
    crate_top_tile = _parse_ascii_tile(crate_sym)
    crate_bot_tile = _parse_ascii_tile(crate_bot)

    # 16x24 H-symmetric cylindrical oak barrel ($14D/$15D/$16D) with transparent outer corners
    barrel_top = [
        "....1111",
        "..115667",
        ".1456677",
        "13445555",
        "12333333",
        "15665566",
        "14554455",
        "11222122",
    ]
    barrel_mid = [
        "13455344",
        "13455344",
        "13444344",
        "12344233",
        "12344233",
        "12333233",
        "11222122",
        "14554344",
    ]
    barrel_bot = [
        "11222122",
        "12344233",
        "12333233",
        "12233222",
        ".1222222",
        ".1122222",
        "..111111",
        "........",
    ]
    return {
        0x178: crate_top_tile,
        0x179: crate_bot_tile,
        0x14D: _parse_ascii_tile(barrel_top),
        0x15D: _parse_ascii_tile(barrel_mid),
        0x16D: _parse_ascii_tile(barrel_bot),
    }


def _build_table_and_centerpiece() -> dict[int, list[list[int]]]:
    """Crisp walnut-and-crimson Minish Cap banquet table & golden candelabra centerpiece (Pal 5 LO)."""
    # Pal 5 LO indices: 0=transp, 1=espresso, 2=dark walnut, 3=mid walnut, 4=lit walnut, 5=deep crimson, 6=bright crimson, 7=gold/cream.
    # Banquet Table (4x4 core: 187/188.. / 197/198.. / 189/18A.. / 199/19A..).
    # Top corners (187): smooth Minish Cap rounded beveled walnut edge + cloth inset start.
    t_187 = [
        "....1111",
        "..113444",
        ".1344333",
        "13432222",
        "13321555",
        "13321566",
        "13321566",
        "13321566",
    ]
    t_188 = [
        "11111111",
        "44444444",
        "33333333",
        "22222222",
        "55755575",
        "66666766",
        "66667666",
        "66656666",
    ]
    t_197 = [
        "13321566",
        "13321566",
        "13321566",
        "13321566",
        "13321566",
        "13321566",
        "13321566",
        "13321566",
    ]
    t_198 = [
        "66566656",
        "66667666",
        "66676766",
        "66766676",
        "66676766",
        "66667666",
        "66566656",
        "66666666",
    ]
    t_189 = [
        "13321566",
        "13321566",
        "13321566",
        "12321566",
        ".1221565",
        ".1221777",
        "..111665",
        "....1555",
    ]
    t_18A = [
        "66566656",
        "66667666",
        "66676766",
        "66666666",
        "55555555",
        "77777777",
        "66656665",
        "55515551",
    ]
    # Note row 3 (199/19A) is table underside/legs + draped cloth overhang matching 0x123 bottom edge
    t_199 = [
        "....1222",
        "..112332",
        ".1233212",
        ".12211.1",
        ".121....",
        ".111....",
        "........",
        "........",
    ]
    t_19A = [
        "22222222",
        "22222222",
        "11111111",
        "........",
        "........",
        "........",
        "........",
        "........",
    ]

    # 0x0FDA Banquet Centerpiece (4x2): 188, 16C, h(16C), h(188) / 17D, 17C, h(17C), h(17D)
    # Unified symmetric central golden chalice/candelabra spanning x=7 seam + flanking feast bowls.
    t_16C = [
        "11111111",
        "44444444",
        "33333333",
        "22222217",
        "55551717",
        "66617777",
        "66614774",
        "66661441",
    ]
    t_17C = [
        "66666171",
        "66614777",
        "66177777",
        "66144444",
        "66611111",
        "66665555",
        "66666666",
        "66666666",
    ]
    t_17D = [
        "66666666",
        "66177166",
        "61766716",
        "61777716",
        "61444416",
        "66111166",
        "66666666",
        "66666666",
    ]
    return {
        0x16C: _parse_ascii_tile(t_16C),
        0x17C: _parse_ascii_tile(t_17C),
        0x17D: _parse_ascii_tile(t_17D),
        0x187: _parse_ascii_tile(t_187),
        0x188: _parse_ascii_tile(t_188),
        0x189: _parse_ascii_tile(t_189),
        0x18A: _parse_ascii_tile(t_18A),
        0x197: _parse_ascii_tile(t_197),
        0x198: _parse_ascii_tile(t_198),
        0x199: _parse_ascii_tile(t_199),
        0x19A: _parse_ascii_tile(t_19A),
    }


def _set_grid_tile(grid: list[list[int]], tid: int, tile: list[list[int]]) -> None:
    idx = tid & 0x3F
    tx, ty = (idx & 15) * 8, (idx >> 4) * 8
    for y in range(8):
        grid[ty + y][tx : tx + 8] = list(tile[y])


def build(*, check: bool = False) -> int:
    s5_grid = sheet_codec.text_to_grid(SLOT5_TXT.read_text(encoding="utf-8"))
    s6_grid = sheet_codec.text_to_grid(SLOT6_TXT.read_text(encoding="utf-8"))

    updates_s5: dict[int, list[list[int]]] = {}
    updates_s5.update(_build_ice_sconces())
    updates_s5.update(_build_hearth())
    bc = _build_bookcase()
    cb = _build_crate_and_barrel()
    tc = _build_table_and_centerpiece()

    updates_s6: dict[int, list[list[int]]] = {}
    for tid, tile in list(bc.items()) + list(cb.items()) + list(tc.items()):
        if tid < 0x180:
            updates_s5[tid] = tile
        else:
            updates_s6[tid] = tile

    # Verify zero unintended writes into walls/0x032/0xFF9/doors/beds/anim
    allowed_s5 = (
        set(range(0x146, 0x14A)) | set(range(0x156, 0x15A)) | set(range(0x166, 0x16A))
        | {0x14A, 0x14B, 0x15A, 0x15B, 0x16A, 0x16B, 0x17A, 0x17B}
        | {0x14E, 0x14F, 0x15E, 0x15F, 0x16E, 0x16F}
        | {0x14D, 0x15D, 0x16D, 0x178, 0x179, 0x16C, 0x17C, 0x17D}
    )
    allowed_s6 = {0x187, 0x188, 0x189, 0x18A, 0x197, 0x198, 0x199, 0x19A, 0x1AE, 0x1AF}
    assert set(updates_s5) <= allowed_s5, f"Unexpected s5 writes: {set(updates_s5) - allowed_s5}"
    assert set(updates_s6) <= allowed_s6, f"Unexpected s6 writes: {set(updates_s6) - allowed_s6}"

    for tid, tile in updates_s5.items():
        _set_grid_tile(s5_grid, tid, tile)
    for tid, tile in updates_s6.items():
        _set_grid_tile(s6_grid, tid, tile)

    new_s5_txt = sheet_codec.grid_to_text(s5_grid)
    new_s6_txt = sheet_codec.grid_to_text(s6_grid)
    new_s5_raw = sheet_codec.grid_to_sheet(s5_grid)
    new_s6_raw = sheet_codec.grid_to_sheet(s6_grid)
    new_s5_lz2 = lz2_mod.compress(new_s5_raw)
    s6_sha = hashlib.sha256(new_s6_raw).hexdigest()

    if check:
        ok = (
            SLOT5_TXT.read_text(encoding="utf-8") == new_s5_txt
            and SLOT6_TXT.read_text(encoding="utf-8") == new_s6_txt
            and SLOT5_LZ2.read_bytes() == new_s5_lz2
        )
        return 0 if ok else 1

    SLOT5_TXT.write_text(new_s5_txt, encoding="utf-8")
    SLOT5_LZ2.write_bytes(new_s5_lz2)
    SLOT6_TXT.write_text(new_s6_txt, encoding="utf-8")

    kit = json.loads(KIT_JSON.read_text(encoding="utf-8"))
    kit["sheets"][1]["decoded_sha256"] = s6_sha
    KIT_JSON.write_text(json.dumps(kit, indent=1) + "\n", encoding="utf-8")

    # Sync editable PNGs & 5-page Yaze manifest
    s5_tiles = mck.txt_to_tiles(new_s5_txt)
    mck.export_editable_png(s5_tiles, PAL2_LO[1:], EDIT_DIR / "slot5_surrounds_editable.png")
    s6_tiles = mck.txt_to_tiles(new_s6_txt)
    pal_w5 = struct.unpack_from("<7H", (EDIT_DIR / "walls_row5.pal").read_bytes(), 2)
    ramp_w5 = [((w & 0x1F) * 255 // 31, ((w >> 5) & 0x1F) * 255 // 31, ((w >> 10) & 0x1F) * 255 // 31) for w in pal_w5]
    mck.export_editable_png(s6_tiles, ramp_w5, EDIT_DIR / "slot6_walls_editable.png")

    print(f"[OK] Updated {len(updates_s5)} Slot-5 + {len(updates_s6)} Slot-6 Estate sconce/furniture tiles.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    return build(check=args.check)


if __name__ == "__main__":
    raise SystemExit(main())
