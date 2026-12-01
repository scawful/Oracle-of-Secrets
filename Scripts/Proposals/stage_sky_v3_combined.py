#!/usr/bin/env python3
"""Stage Sky Islands v3 Combined Candidate A onto live 9146c52d base ROM.

Combines every user-confirmed v3 Combined design ruling onto baseline 9146c52d:
  - $94: ALTTP 0x95 sweeping32 sky clouds (0x59 anim) + 0-seam verification.
  - $84-$87, $8C-$8F: Asymmetric Option A ALTTP $59 cloud cradles under grass
    cliff feet using cloned solid 0x1DF4 ($1F4=[7]*8 solid) variants of
    0x0F8/0x07D/0x0D0 so Link cannot walk onto clouds (zero tacked-on Clouds1
    side shelves on grass islands).
  - $8C (Gale Landing): Restores crisp white Minish Cap cloud cliffs (0xEC6
    fixed in-place; 10 shared TERRACE_* IDs relocated to free <0x1000 slots;
    all 22 0x3C0 yellow dots removed), preserves Soaring Pin 8 landing (14,12),
    Note Wind Crest (14..15,10..11), Warp Hole (13..15,18..20), golden bridge.
  - $8D/$8E/$8F: Strips Note Wind Crest (0xDA7..0xDAA), 0xEC9/0xECA swirls, and
    sandstone crest dais/pillars -> clean grass + subtle flora; preserves
    $8D SE Heart Piece islet as standalone bright-white Clouds1; applies $8F
    enlarged open sky-well (12..19,14..17); keeps locked bridges byte-exact.
  - $84 (Expanded Grey Temple): Wide 2x1 west half crowned with N_TOP/N_BROW,
    temple_grey_10x6 at (11..20,2..7) packed into LOW sheets (gEE+gF5+gEC,
    Main $09 Row 4 LO PAL_SHRINE_R4LO) + Record 413 (0x84, tid), walkable
    forecourt y=8, Wind Basin north rim shifted y=7->y=9 with steps
    [A76,A78,A78,A79] at (14..17,9) and pillars moved to (10,11..12)/(21,11..12).
  - $85 (Wind Tribe Citadel): Standalone bright-white Clouds1 east sanctuary
    island (C1_CLOUD_DECK_FLOOR + C1_PLAT_*), causeway/east/south bridge joins,
    wind_tribe_tower_10x7 (composited on #FFFFFF) at (14,4,10,7) packed into
    HIGH sheets (gEB+gEF, Aux2 $23 pal=5 HI) with doorway (18,10)/(19,10) =
    (50,10)/(51,10) pinned to gEF:0x3F/0x3E (<0x1000 globals) and 50 remaining
    Tile16s in Record 413 (0x85, tid); pillars moved to (12,10..11)/(25,10..11).
  - $86 (Loomi Village): 100% dedicated Loomi Village (4 gE0 cottages, paths,
    bridges, flora; NO Grey Temple, NO Deepwood Shrine, NO $EE; keeps gfx[6]=$F0
    with full $E0/$EF/$F0 self-serve headroom).
  - $87 (Aether Spire): 9146c52d/Synthesis gE2 snow-crag wings + AERANIMA_TOWER_12x18
    + $87 Ent #98 / Exit #66 <-> Room $0090 entrance/exit alignment.

Never writes to live .yazeproj/rom, Roms/, DevBuilds/, or oos-rc-play.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image

PROPOSAL_DIR = Path(__file__).resolve().parent
ROOT = PROPOSAL_DIR.parents[1]
BUILD_DIR = ROOT / "Scripts" / "Build"
TOOLS_DIR = ROOT / "Scripts" / "Tools"
GEN_DIR = ROOT / "Scripts" / "Generate"
OVERWORLD_DIR = ROOT / "Scripts" / "Overworld"
V3_ART_DIR = Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/sky-islands-art-v3-20261124")
V3_TRANS_DIR = V3_ART_DIR / "translations"

for _p in (PROPOSAL_DIR, BUILD_DIR, TOOLS_DIR, GEN_DIR, OVERWORLD_DIR, V3_ART_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import build_sky_cloud_cliffs_kit as kit  # noqa: E402
import check_overworld_seams as cos  # noqa: E402
import check_overworld_tile_integrity as coti  # noqa: E402
import check_overlay_tile16 as cot  # noqa: E402
import check_sheet_reveal_safety as csrs  # noqa: E402
import check_tile16_pins as ctp  # noqa: E402
import install_sky_cloud_cliffs_kit as ikit  # noqa: E402
import lyra_native_loaders as lnl  # noqa: E402
import patch_sky_87_tower_entrance as p87  # noqa: E402
import scene_intent_common as sic  # noqa: E402
import sheet_codec  # noqa: E402
import stage_cloud_base_studies as scbs  # noqa: E402
import stage_sky_cloud_purge as sscp  # noqa: E402
import stage_sky_islands_overworld as ssio  # noqa: E402
import stage_sky_islands_synthesis_20261124 as syn  # noqa: E402

SCRATCH_DIR = Path("/Users/scawful/src/hobby/oracle-of-secrets-scratch/sky-87-rebase-20261125")
DEFAULT_IN = SCRATCH_DIR / "baseline_9146c52d.sfc"
DEFAULT_OUT = SCRATCH_DIR / "candidate_A_v3_combined_87fix_base.sfc"
DEFAULT_RECEIPT = SCRATCH_DIR / "candidate_A_v3_combined_87fix_receipt.json"
DEFAULT_CATALOG = ROOT / "Data" / "graphics" / "sky_overworld" / "sky_cloud_cliffs_catalog.json"
DEFAULT_WT_CATALOG = ROOT / "Data" / "graphics" / "sky_overworld" / "wind_tribe_tile16_catalog.json"

TILE16_PC = 0x1E8000
SKY_MAPS_ALL = (0x84, 0x85, 0x86, 0x87, 0x8C, 0x8D, 0x8E, 0x8F)

VOID = 0x128
GRASS = 0x8D6
NW_TOP, N_TOP, NE_TOP = 0x166, 0x167, 0x7FF
NW_BROW, N_BROW, NE_BROW = 0x801, 0x87A, 0x8CE
W_WALL, E_WALL = 0x8BF, 0x8D7
SW_TOP, S_TOP, SE_TOP = 0x8D9, 0x8DA, 0x8E0
SW_BOT, S_BOT, SE_BOT = 0x6E0, 0x6E1, 0x6E2
IN_NW_EDGE, IN_NW_FILL = 0x8D2, 0x8D8
IN_NE_EDGE, IN_NE_FILL = 0x8D7, 0x8F4
IN_SW_EDGE, IN_SW_WALL = 0x8DC, 0x8F2
IN_SE_EDGE, IN_SE_WALL = 0xC04, 0x8F1

# 10 TERRACE_* IDs shared with $36/$3F/$B0/$B1/$B8/$B9 that must relocate off shared slots
RELOCATED_TERRACE_IDS = (0xEBD, 0xEBE, 0xEBF, 0xEC0, 0xEC2, 0xEC3, 0xEC4, 0xEC5, 0xEC7, 0xEC8)
CRADLE_CLONE_SOURCES = (0x0F8, 0x07D, 0x0D0)
SOLID_CRADLE_TILE8 = 0x1DF4  # gF1/gE2 loc 0x34 ([7]*8, SkyTileTypes=0x01, WL=0x01)

# Clean deterministic sheet baseline commit (before any candidate-A packing)
BASE_SHEET_COMMIT = "b56edda8"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _assert_safe_target(path: Path) -> None:
    resolved = str(path.resolve())
    forbidden = (
        "/Oracle-of-Secrets.yazeproj/",
        "/Zelda/Projects/Oracle-of-Secrets/",
        "/oracle-of-secrets/Roms/",
        "/Zelda/DevBuilds/",
    )
    for marker in forbidden:
        if marker in resolved:
            raise PermissionError(f"Refusing to write protected live path: {resolved}")


def _load_git_sheet_grid(commit: str, sheet_name: str) -> list[list[int]]:
    rel = f"Data/graphics/sky_overworld/{sheet_name}.txt"
    txt = subprocess.check_output(["git", "-C", str(ROOT), "show", f"{commit}:{rel}"], text=True)
    return sheet_codec.text_to_grid(txt)


def _extract_cell_8x8(grid: list[list[int]], loc: int) -> tuple[tuple[int, ...], ...]:
    cx, cy = (loc % 16) * 8, (loc // 16) * 8
    return tuple(tuple(grid[cy + y][cx + x] for x in range(8)) for y in range(8))


def _write_cell_8x8(grid: list[list[int]], loc: int, blk: tuple[tuple[int, ...], ...]) -> None:
    cx, cy = (loc % 16) * 8, (loc // 16) * 8
    for y in range(8):
        for x in range(8):
            grid[cy + y][cx + x] = blk[y][x]


def _hflip_8x8(blk: tuple[tuple[int, ...], ...]) -> tuple[tuple[int, ...], ...]:
    return tuple(tuple(reversed(r)) for r in blk)


def _quantize_image_to_indices(
    im: Image.Image,
    pal_rgbs: list[tuple[int, int, int]],
    *,
    bg_rgba: tuple[int, int, int, int] | None = None,
) -> list[list[int]]:
    """Quantize RGBA image exactly to 1..7 palette indices (or 0 when transparent if bg_rgba is None)."""
    src = im.convert("RGBA")
    if bg_rgba is not None:
        base = Image.new("RGBA", src.size, bg_rgba)
        base.paste(src, (0, 0), src)
        src = base
    w, h = src.size
    px = src.load()
    exact_map = {rgb: idx + 1 for idx, rgb in enumerate(pal_rgbs)}
    out: list[list[int]] = []
    for y in range(h):
        row: list[int] = []
        for x in range(w):
            r, g, b, a = px[x, y]
            if a < 128:
                row.append(0)
            elif (r, g, b) in exact_map:
                row.append(exact_map[(r, g, b)])
            else:
                best = min(
                    range(7),
                    key=lambda i: (r - pal_rgbs[i][0]) ** 2 + (g - pal_rgbs[i][1]) ** 2 + (b - pal_rgbs[i][2]) ** 2,
                )
                row.append(best + 1)
        out.append(row)
    return out


class MultiSheetPacker:
    """Pack unique 8x8 tiles (with H-flip dedup) across ordered free locals of compatible sheets."""

    def __init__(
        self,
        sheets: list[tuple[int, int, list[list[int]], list[int]]],
        pal_slot: int,
    ) -> None:
        """sheets items: (sheet_id, vram_slot, grid_32x128, free_locals)."""
        self.sheets = sheets
        self.pal_slot = pal_slot
        self.queues: list[tuple[int, int, list[list[int]], list[int]]] = [
            (sid, vram_slot, grid, list(free)) for sid, vram_slot, grid, free in sheets
        ]
        self.seen: dict[tuple[tuple[int, ...], ...], tuple[int, int, int, bool]] = {}
        self.allocated: list[tuple[int, int, int]] = []  # (sheet_id, vram_char, loc)

    def pin(
        self,
        sheet_id: int,
        loc: int,
        blk: tuple[tuple[int, ...], ...],
    ) -> int:
        for sid, vram_slot, grid, pool in self.queues:
            if sid == sheet_id:
                if loc not in pool:
                    raise RuntimeError(f"Pinned local 0x{loc:02X} not free in sheet 0x{sid:02X}")
                pool.remove(loc)
                _write_cell_8x8(grid, loc, blk)
                vram_char = vram_slot * 64 + loc
                self.seen.setdefault(blk, (sid, vram_char, loc, False))
                self.allocated.append((sid, vram_char, loc))
                return (self.pal_slot << 10) | vram_char
        raise KeyError(f"Unknown sheet_id 0x{sheet_id:02X}")

    def alloc_8x8(self, blk: tuple[tuple[int, ...], ...], *, allow_hflip: bool = True) -> int:
        if blk in self.seen:
            _, vram_char, _, _ = self.seen[blk]
            return (self.pal_slot << 10) | vram_char
        if allow_hflip:
            hf = _hflip_8x8(blk)
            if hf in self.seen:
                _, vram_char, _, _ = self.seen[hf]
                return 0x4000 | (self.pal_slot << 10) | vram_char

        for sid, vram_slot, grid, pool in self.queues:
            if pool:
                loc = pool.pop(0)
                _write_cell_8x8(grid, loc, blk)
                vram_char = vram_slot * 64 + loc
                self.seen[blk] = (sid, vram_char, loc, False)
                self.allocated.append((sid, vram_char, loc))
                return (self.pal_slot << 10) | vram_char
        raise RuntimeError(f"MultiSheetPacker exhausted across {[hex(s[0]) for s in self.sheets]}")

    def pack_tile16(
        self,
        idx_grid: list[list[int]],
        tx: int,
        ty: int,
        *,
        pinned_words: dict[tuple[int, int, int], int] | None = None,
    ) -> tuple[int, int, int, int]:
        words: list[int] = []
        pinned_words = pinned_words or {}
        for qi, (qx, qy) in enumerate(((0, 0), (8, 0), (0, 8), (8, 8))):
            if (tx, ty, qi) in pinned_words:
                words.append(pinned_words[(tx, ty, qi)])
            else:
                blk = tuple(tuple(idx_grid[ty * 16 + qy + y][tx * 16 + qx + x] for x in range(8)) for y in range(8))
                words.append(self.alloc_8x8(blk))
        return (words[0], words[1], words[2], words[3])


def _collect_free_global_tile16_pool(
    base_rom: bytes,
    base_ctx: cos.OverworldContext,
    purged_ctx: cos.OverworldContext,
    sc_cat: dict[str, Any],
) -> list[int]:
    """Return strictly free global <0x1000 Tile16 IDs preserving non-Sky, pins, overlays, and catalogs."""
    all_pins = set(ctp.collect_all_pins(base_rom, ROOT).keys())
    wt_cat = json.loads(DEFAULT_WT_CATALOG.read_text(encoding="utf-8"))
    cat_ids = {int(t["id"], 0) for t in sc_cat["tiles"]} | {
        int(k, 0) for k in sc_cat.get("in_place_corner_fixes", {})
    }
    for t in wt_cat.get("tiles", []):
        if isinstance(t, dict) and "id" in t:
            cat_ids.add(int(t["id"], 0))
    ov_ids = set(cot.collect_overlay_tile16_ids(base_rom)) if hasattr(cot, "collect_overlay_tile16_ids") else set()

    used = set(all_pins) | cat_ids | ov_ids
    for m in range(base_ctx.capacity):
        grid_src = base_ctx.screen_grid(m) if m not in SKY_MAPS_ALL else purged_ctx.screen_grid(m)
        for row in grid_src:
            used.update(row)
        if m not in SKY_MAPS_ALL and m != 0x94:
            for row in base_ctx.screen_grid(m):
                used.update(row)

    used.update(sscp.CLOUD95_TILE16_DEFS.keys())
    used.update(sscp.SKY_CLIFF_FOOT_DEFS.keys())
    used.update(kit.CLOUD95_RESERVED_TILE16_IDS)
    used.update(kit.PROTECTED_C3A3DE2F_TILE16_IDS)
    used.update(range(0xD28, 0xD37))
    used.update(range(0xEB1, 0xED8))

    return [tid for tid in range(0x1000) if tid not in used]


def _patch_cradles_on_map(
    grid: list[list[int]],
    specs: list[tuple[int, int, int]],
    cradle_tok: dict[str, int],
    h_ok: set[tuple[str, str]],
    v_ok: set[tuple[str, str]],
) -> None:
    def cradle_rows(w: int) -> list[list[str]]:
        r0 = ["D4C"] + ["D40"] * (w - 2) + ["D50"]
        if w == 4:
            return [r0, ["D51", "D43", "D41", "D53"]]
        if w < 10:
            r1 = ["D51", "D43"] + ["D40"] * (w - 4) + ["D41", "D53"]
            r2 = [".", "D49"] + ["D4A"] * (w - 4) + ["D48", "."]
            return [r0, r1, r2]
        r1 = ["D51", "D43", "D40", "D40", "D40", "D40"] + ["D41"] + ["D42"] * (w - 8) + ["D53"]
        r2 = [".", "D4E", "D4A", "D43", "D40", "D41"] + ["D4D"] * (w - 8) + ["D48", "."]
        r3 = [".", ".", ".", "D49", "D4A", "D45"] + ["."] * (w - 6)
        return [r0, r1, r2, r3]

    for ox, oy, w in specs:
        scbs.paint_alttp_cloud_patch(grid, ox, oy, cradle_rows(w), cradle_tok, h_ok, v_ok, only_into_void=True)


def _strip_crest_and_swirls(grid: list[list[int]]) -> None:
    strip_set = {0xDA7, 0xDA8, 0xDA9, 0xDAA, 0xEC9, 0xECA}
    for y in range(32):
        for x in range(32):
            if grid[y][x] in strip_set:
                grid[y][x] = GRASS


def _sprinkle_flora(grid: list[list[int]], coords: list[tuple[int, int]], T: dict[str, int]) -> None:
    daisy = T["MC_MEADOW_DAISY"]
    sprout = T["MC_SKY_SPROUT"]
    for fx, fy in coords:
        if grid[fy][fx] == GRASS:
            grid[fy][fx] = daisy if (fx + fy) % 2 == 0 else sprout


def _stamp_c1_platform(
    g: list[list[int]],
    ox: int,
    oy: int,
    w: int,
    h: int,
    T: dict[str, int],
    *,
    deck_tid: int | None = None,
) -> None:
    deck = deck_tid if deck_tid is not None else T["C1_CLOUD_DECK_FLOOR"]
    for dy in range(h):
        y = oy + dy
        for dx in range(w):
            x = ox + dx
            if dy == 0:
                t = T["C1_PLAT_NW"] if dx == 0 else (T["C1_PLAT_NE"] if dx == w - 1 else T["C1_PLAT_N"])
            elif dy == h - 2:
                t = T["C1_PLAT_SW_TOP"] if dx == 0 else (T["C1_PLAT_SE_TOP"] if dx == w - 1 else T["C1_PLAT_S_TOP"])
            elif dy == h - 1:
                t = T["C1_PLAT_SW_BOT"] if dx == 0 else (T["C1_PLAT_SE_BOT"] if dx == w - 1 else T["C1_PLAT_S_BOT"])
            else:
                t = T["C1_PLAT_W"] if dx == 0 else (T["C1_PLAT_E"] if dx == w - 1 else deck)
            g[y][x] = t


# Cool Minish Cap cloud-blue/periwinkle ramp for Aux $24 Row 4 HIGH (indices 1..4 replaced; 5..7 kept)
PAL_COOL_CLOUD_BLUE_HI = (0x38E5, 0x61A9, 0x766E, 0x7F14, 0x7ECF, 0x7F77, 0x7FFF)
PC_OW_AUX_PAL_EXT = 0x22F900


def apply_c1_plat_perimeter_8c(g: list[list[int]], T: dict[str, int]) -> list[list[int]]:
    """Replace $8C's spiky CAPCOM_8C_* perimeter with rounded gDF C1_PLAT_* from catalog."""
    NW, N, NE = T["C1_PLAT_NW"], T["C1_PLAT_N"], T["C1_PLAT_NE"]
    W, E = T["C1_PLAT_W"], T["C1_PLAT_E"]
    SW_T, S_T, SE_T = T["C1_PLAT_SW_TOP"], T["C1_PLAT_S_TOP"], T["C1_PLAT_SE_TOP"]
    SW_B, S_B, SE_B = T["C1_PLAT_SW_BOT"], T["C1_PLAT_S_BOT"], T["C1_PLAT_SE_BOT"]
    FLOOR = 0xEC1

    out = [list(r) for r in g]

    # Top rim (y=5, x=5..24)
    out[5][5] = NW
    for x in range(6, 24):
        out[5][x] = N
    out[5][24] = NE

    # Upper body flanks (y=6..12, x=5 and x=24)
    for y in range(6, 13):
        out[y][5] = W
        out[y][24] = E

    # Step-in 1 West (x=5..7, y=13..14)
    out[13][5], out[13][6], out[13][7] = SW_T, S_T, W
    out[14][5], out[14][6], out[14][7] = SW_B, S_B, W

    # Step-in 1 East (x=23..24, y=13..14)
    out[13][23], out[13][24] = E, SE_T
    out[14][23], out[14][24] = E, SE_B

    # Middle body sides (y=15..17, x=7 and x=23; leave golden bridge cols 24..31 & opening (23,16..17) clean)
    for y in (15, 16, 17):
        out[y][7] = W
    out[15][23], out[16][23], out[17][23] = E, FLOOR, FLOOR

    # Step-in 2 West (x=7..9, y=18..19)
    out[18][7], out[18][8], out[18][9] = SW_T, S_T, W
    out[19][7], out[19][8], out[19][9] = SW_B, S_B, W

    # Step-in 2 East (x=20..23, y=18..19)
    out[18][20], out[18][21], out[18][22], out[18][23] = E, S_T, S_T, SE_T
    out[19][20], out[19][21], out[19][22], out[19][23] = E, S_B, S_B, SE_B

    # Lower body sides (y=20..23, x=9 and x=20)
    for y in range(20, 24):
        out[y][9] = W
        out[y][20] = E

    # Bottom rim (y=24..25, x=9..20)
    out[24][9], out[25][9] = SW_T, SW_B
    for x in range(10, 20):
        out[24][x], out[25][x] = S_T, S_B
    out[24][20], out[25][20] = SE_T, SE_B

    return out


def _build_map_8c(
    purged_8c: list[list[int]],
    reloc_terrace: dict[int, int],
    T: dict[str, int],
) -> list[list[int]]:
    """Restore crisp white Minish Cap cloud cliffs with rounded Cool-Blue C1_PLAT perimeter on $8C."""
    g = [list(r) for r in purged_8c]
    for y in range(32):
        for x in range(32):
            t = g[y][x]
            if t == 0x3C0:
                g[y][x] = 0xEC1
            elif t in reloc_terrace:
                g[y][x] = reloc_terrace[t]
    g = apply_c1_plat_perimeter_8c(g, T)
    # Guarantee Soaring Pin 8 landing (14,12) clean, Note Crest (14..15,10..11), Warp (13..15,18..20)
    assert (g[10][14], g[10][15], g[11][14], g[11][15]) == (0xDA7, 0xDA8, 0xDA9, 0xDAA)
    assert g[12][14] == 0xEC1
    return g


def _build_map_8d(purged_8d: list[list[int]], T: dict[str, int]) -> list[list[int]]:
    """Strip Note Wind Crest & swirls -> clean grass + flora; keep SE HP islet standalone Clouds1."""
    g = [list(r) for r in purged_8d]
    _strip_crest_and_swirls(g)
    for y in range(18, 26):
        for x in range(22, 30):
            g[y][x] = VOID
    _stamp_c1_platform(g, 23, 19, 7, 6, T)
    g[22][26] = 0x21B
    _sprinkle_flora(g, [(24, 7), (25, 7), (18, 7), (21, 9), (22, 10), (14, 12), (15, 14), (17, 13), (5, 16), (8, 17)], T)
    return g


def _build_map_8e(purged_8e: list[list[int]], base_8e: list[list[int]], T: dict[str, int]) -> list[list[int]]:
    """Strip Note Wind Crest & swirls -> clean grass + flora; keep locked (22..31,13..18) byte-exact."""
    g = [list(r) for r in purged_8e]
    _strip_crest_and_swirls(g)
    _sprinkle_flora(g, [(15, 4), (16, 6), (15, 12), (16, 13), (12, 15), (18, 16), (20, 11)], T)
    for y in range(13, 19):
        for x in range(22, 32):
            assert g[y][x] == base_8e[y][x]
    return g


def _build_map_8f(purged_8f: list[list[int]], base_8f: list[list[int]], T: dict[str, int]) -> list[list[int]]:
    """Strip Note Wind Crest & swirls, apply open Sky-Well (12..19,14..17), keep locked (0..3,13..18)."""
    g = [list(r) for r in purged_8f]
    _strip_crest_and_swirls(g)
    # Clean open Sky-Well window (11..20, 12..19) matching Synthesis v2 inside Minish Cap corners
    for y in range(14, 18):
        for x in range(12, 20):
            g[y][x] = VOID
    g[12][11], g[13][11] = IN_SE_EDGE, IN_SE_WALL
    for x in range(12, 20):
        g[12][x], g[13][x] = S_TOP, S_BOT
    g[12][20], g[13][20] = IN_SW_EDGE, IN_SW_WALL
    for y in range(14, 18):
        g[y][11], g[y][20] = E_WALL, W_WALL
    for y in range(14, 19):
        for x in range(6, 11):
            if g[y][x] in (E_WALL, 0x8F4, N_TOP, N_BROW):
                g[y][x] = GRASS
    g[18][11], g[19][11] = T["MC_CLF_IN_NE"], IN_NE_FILL
    for x in range(12, 20):
        g[18][x], g[19][x] = N_TOP, N_BROW
    g[18][20], g[19][20] = IN_NW_EDGE, IN_NW_FILL

    _sprinkle_flora(g, [(15, 9), (16, 10), (7, 15), (9, 16), (23, 13), (24, 16), (15, 22), (17, 22)], T)
    for y in range(13, 19):
        for x in range(0, 4):
            assert g[y][x] == base_8f[y][x]
    return g


def _build_map_86(purged_86: list[list[int]], T: dict[str, int]) -> list[list[int]]:
    """Dedicated Loomi Village: 4 gE0 cottages + paths + bridges + clean corners; NO grey temple, NO Deepwood."""
    g = [list(r) for r in purged_86]
    g[4][12] = IN_NW_FILL
    # Clean (12,2..4) / (19,4..5) / flora without adding Deepwood Shrine or 0xEE
    _sprinkle_flora(g, [(13, 5), (17, 5), (12, 10), (17, 10), (8, 12), (22, 13), (12, 21), (19, 20)], T)
    return g


def _build_map_84_pre_temple(purged_84: list[list[int]]) -> list[list[int]]:
    """Expanded Grey Temple terrain on $84: crown, walkable y=8 forecourt, basin north rim y=7->y=9."""
    g = [list(r) for r in purged_84]

    # 1. Crown x=10..21 at y=0..1 and wing wall joins at y=2..5
    g[0][10], g[0][21] = NW_TOP, NE_TOP
    g[1][10], g[1][21] = NW_BROW, NE_BROW
    for x in range(11, 21):
        g[0][x] = N_TOP
        g[1][x] = N_BROW
    for y in (2, 3):
        g[y][10] = W_WALL
        g[y][21] = E_WALL
    # West step-out join at (10,4)/(10,5) and east join at (21,4)/(21,5)
    g[4][10], g[5][10] = IN_NW_EDGE, IN_NW_FILL
    g[4][21], g[5][21] = E_WALL, IN_NE_FILL

    # 2. Walkable sandstone terrace flanking temple and across forecourt y=8 (with clean y=7..8 corners)
    for y in (6, 7):
        for x in range(7, 11):
            g[y][x] = 0xA7A
        for x in range(21, 25):
            g[y][x] = 0xA7A
    for x in range(7, 25):
        g[8][x] = 0xA7A

    # 3. Shift Wind Basin north rim down y=7 -> y=9 with centered steps (14..17, 9)
    g[9][8] = 0xA2C
    for x in range(9, 14):
        g[9][x] = 0xA2D
    g[9][14], g[9][15], g[9][16], g[9][17] = 0xA76, 0xA78, 0xA78, 0xA79
    for x in range(18, 23):
        g[9][x] = 0xA2D
    g[9][23] = 0xA34

    # 4. Clear old upper basin pillars (10,9..10) & (21,9..10) and place clean at (10,11..12)/(21,11..12)
    g[9][6] = IN_NW_FILL
    g[10][10], g[10][21] = 0xA7A, 0xA7A
    g[11][10], g[12][10] = 0xA89, 0xA9B
    g[11][21], g[12][21] = 0xA89, 0xA9B
    return g


def _build_map_85_pre_tower(purged_85: list[list[int]], T: dict[str, int]) -> list[list[int]]:
    """Standalone bright-white Clouds1 sanctuary on $85 east of sandstone causeway, cleared for WT Tower (14,4,10,7)."""
    g = [list(r) for r in purged_85]
    c_nw, c_n, c_ne = T["C1_PLAT_NW"], T["C1_PLAT_N"], T["C1_PLAT_NE"]
    c_w, c_d, c_e = T["C1_PLAT_W"], T["C1_CLOUD_DECK_FLOOR"], T["C1_PLAT_E"]
    c_sw_t, c_s_t, c_se_t = T["C1_PLAT_SW_TOP"], T["C1_PLAT_S_TOP"], T["C1_PLAT_SE_TOP"]
    c_sw_b, c_s_b, c_se_b = T["C1_PLAT_SW_BOT"], T["C1_PLAT_S_BOT"], T["C1_PLAT_SE_BOT"]

    # 1. Clear old $85 Wind Tribe courtyard/tower/cliffs (x >= 5) & convert east island into crisp Clouds1 deck
    for y in range(2, 28):
        for x in range(5, 27):
            if y in range(14, 18) and x >= 26:
                continue  # keep golden east bridge (26..31, 14..17)
            if x in range(17, 21) and y >= 24:
                continue  # keep south stairs/bridge (17..20, 24..31)
            g[y][x] = VOID

    # Upper north cloud sanctuary deck under WT Tower & side wings (x=10..25, y=4..10) + broad main plaza (x=7..26, y=7..24)
    _stamp_c1_platform(g, 10, 4, 16, 8, T, deck_tid=c_d)
    _stamp_c1_platform(g, 7, 7, 20, 18, T, deck_tid=c_d)
    # Interior merge between upper sanctuary box & main plaza box
    for y in range(7, 13):
        for x in range(11, 25):
            g[y][x] = c_d
    for y in range(5, 8):
        g[y][10] = c_w
        g[y][25] = c_e
    g[6][25], g[6][26] = c_d, c_ne
    g[7][26] = c_e

    # Restore clean $84->$85 sandstone causeway cols 0..6 without x=4..5 jog, stepping onto Clouds1 at x=7
    for y in range(9, 22):
        for x in range(0, 7):
            if x >= 4:
                if y == 10:
                    g[y][x] = N_TOP
                elif y == 11:
                    g[y][x] = N_BROW
                elif 12 <= y <= 17:
                    g[y][x] = 0xA7A
                elif y == 18:
                    g[y][x] = S_TOP
                elif y == 19:
                    g[y][x] = S_BOT
                else:
                    g[y][x] = VOID
            else:
                g[y][x] = purged_85[y][x]
    for y in range(7, 12):
        g[y][7] = c_nw if y == 7 else c_w
    for y in range(12, 18):
        g[y][7] = c_d
    for y in range(18, 23):
        g[y][7] = c_w
    g[23][7], g[24][7] = c_sw_t, c_sw_b

    # 3. East bridge join (26, 14..17), clean SE corner (25..26, 23..24), & south stairs join (17..20, 23..25)
    g[7][25] = c_d
    for y in range(14, 18):
        g[y][26] = c_d
    g[13][26] = c_e
    g[18][26] = c_e
    g[23][25], g[24][25] = c_s_t, c_s_b
    g[23][17], g[23][18], g[23][19], g[23][20] = c_s_t, 0xA78, 0xA78, c_s_t
    for x in range(17, 21):
        g[24][x] = purged_85[24][x]
    g[23][16], g[24][16] = c_s_t, c_s_b
    g[23][21], g[24][21] = c_s_t, c_s_b

    # 4. Keep sacred Wind Altar centerpiece cleanly at (18..19, 16..17) and twin cloud-flush pillars at (12,10..11)/(25,10..11)
    g[16][18], g[16][19] = T["WT_WIND_ALTAR_TL"], T["WT_WIND_ALTAR_TR"]
    g[17][18], g[17][19] = T["WT_WIND_ALTAR_BL"], T["WT_WIND_ALTAR_BR"]
    g[10][12], g[11][12] = 0xA89, 0xA9B
    g[10][25], g[11][25] = 0xA89, 0xA9B
    return g


def _collect_free_sheet_locals(
    ctx: cos.OverworldContext,
    aud: coti.OverworldTileIntegrityAuditor,
    grids: dict[int, list[list[int]]],
    ow_tile_types: bytes,
    wt_cat: dict[str, Any],
    sc_cat: dict[str, Any],
    *,
    before_bytes: bytes,
) -> dict[int, dict[str, list[int]]]:
    """Compute free local Tile8 indices (0..63) partitioned into already-$01/$02 and $87-safe flip pools."""
    sheets_watch = (0xEB, 0xF5, 0xEC, 0xDF, 0xE0, 0xE1, 0xEF, 0xEE, 0xF0)
    used: dict[int, set[int]] = {s: set() for s in sheets_watch}
    used_87: set[int] = set()

    # All watched Sky sheets (gEB, gF5, gEC, gDF, gE0, gE1, gEF, gEE, gF0) are OOSG World-2 only (maps >= 0x80).
    # World 0/1 maps (e.g. W0 $33 Link's House gEE, W0 gEB/gEC, W1 gF5) load separate per-world sheets.
    for m in range(0x80, ctx.capacity):
        gfx, _ = aud.resolve_map_gfx(m)
        gr = grids[m] if m in grids else ctx.screen_grid(m)
        for row in gr:
            for tid in row:
                words = ctx.tile16_words(m, tid) if hasattr(ctx, "tile16_words") else struct.unpack_from("<4H", aud.rom, TILE16_PC + tid * 8)
                for w in words:
                    c = w & 0x3FF
                    if m == 0x87:
                        used_87.add(c)
                    slot, loc = c // 64, c & 0x3F
                    if slot < 8 and gfx[slot] in used:
                        used[gfx[slot]].add(loc)

    used_before: dict[int, set[int]] = {s: set() for s in sheets_watch}
    before_ctx = cos.OverworldContext(before_bytes, ROOT)
    aud_before = coti.OverworldTileIntegrityAuditor(before_bytes, root=ROOT)
    for m in range(0x80, before_ctx.capacity):
        gfx, _ = aud_before.resolve_map_gfx(m)
        for row in before_ctx.screen_grid(m):
            for tid in row:
                for w in before_ctx.tile16_words(m, tid):
                    c = w & 0x3FF
                    slot, loc = c // 64, c & 0x3F
                    if slot < 8 and gfx[slot] in used_before:
                        used_before[gfx[slot]].add(loc)

    # Also protect catalog entries that explicitly belong to one of our watched shared sheets
    sheet_to_watch = {"0xEB": 0xEB, "0xF5": 0xF5, "0xEC": 0xEC, "0xDF": 0xDF, "0xE0": 0xE0, "0xEF": 0xEF, "0xF0": 0xF0}
    for it in sc_cat.get("tiles", []):
        if not isinstance(it, dict):
            continue
        sh = it.get("sheet", "")
        if sh not in sheet_to_watch:
            continue
        sid = sheet_to_watch[sh]
        expected_slot = {0xEB: 0, 0xF5: 1, 0xEC: 2, 0xDF: 3, 0xE0: 4, 0xEF: 5, 0xF0: 6}[sid]
        for w_s in (it.get("global_words") or it.get("words") or []):
            c = int(w_s, 0) & 0x3FF
            slot, loc = c // 64, c & 0x3F
            if slot == expected_slot:
                used[sid].add(loc)

    stt = kit._parse_sky_tile_types_table("SkyTileTypes")

    def split_tiers(sid: int, slot_base: int, raw_free: list[int], *, allow_flip: bool = True) -> dict[str, list[int]]:
        tier_12 = [loc for loc in raw_free if stt[slot_base + loc] in (0x01, 0x02)]
        tier_flip: list[int] = []
        if allow_flip:
            tier_flip = [
                loc
                for loc in raw_free
                if stt[slot_base + loc] not in (0x01, 0x02, 0x27) and (slot_base + loc) not in used_87
            ]
            tier_flip.sort(
                key=lambda loc: (
                    1 if loc in used_before[sid] else 0,
                    0 if stt[slot_base + loc] == 0x00 else 1,
                    loc,
                )
            )
        return {"12": tier_12, "flip": tier_flip}

    # Free locals for gEE (0xEE): exclude all Check-B interactive $180..$1BF TileTypes + 0xF0-used locals + 0x0E reveal char!
    f0_used = used[0xF0] | {0x0E, 0x20, 0x30}
    free_ee = [
        loc
        for loc in range(64)
        if loc not in f0_used and ow_tile_types[0x180 + loc] not in csrs.INTERACTIVE_TILE_TYPES
    ]
    free_f5 = [loc for loc in range(64) if loc not in used[0xF5]]
    # Preserve Bridge080 ($081) & void pit ($0B6) guarded by tests
    free_ec = [loc for loc in range(64) if loc not in used[0xEC] and loc not in (0x01, 0x36)]
    # Preserve Bridge01C chars 0x1D, 0x1E and v3 WT doorway walkable $00 chars 0x3D, 0x3E on gEB
    free_eb = [loc for loc in range(64) if loc not in used[0xEB] and loc not in (0x1D, 0x1E, 0x3D, 0x3E)]
    # Preserve gFE retained $87 locals (AERA_SLOT5_RETAINED_GEF = 0x12,0x14,0x17..0x1A,0x3E) on gEF
    free_ef = [
        loc
        for loc in range(64)
        if loc not in used[0xEF] and loc not in kit.AERA_SLOT5_RETAINED_GEF
    ]
    # Free locals for gE1 (0xE1, ONLY $84+$85): strictly already-$01/$02 locals so SkyTileTypes $100..$13F is 0-diff
    free_e1 = [loc for loc in range(64) if loc not in used[0xE1]]
    return {
        0xEE: split_tiers(0xEE, 0x180, free_ee, allow_flip=True),
        0xF5: split_tiers(0xF5, 0x040, free_f5, allow_flip=True),
        0xEC: split_tiers(0xEC, 0x080, free_ec, allow_flip=True),
        0xEB: split_tiers(0xEB, 0x000, free_eb, allow_flip=True),
        0xEF: split_tiers(0xEF, 0x140, free_ef, allow_flip=False),
        0xE1: split_tiers(0xE1, 0x100, free_e1, allow_flip=False),
    }


def _refresh_rev5_directory(
    rom: bytearray,
    capacity: int,
    tail_bank: int,
    entries: dict[int, tuple[int, int]],
) -> None:
    dir_entries = [(eid, addr, rows) for eid, (addr, rows) in sorted(entries.items())]
    rom[lnl.DIRECTORY_PC : lnl.DIRECTORY_PC + lnl.DIRECTORY_SIZE] = lnl._encode_native_directory(
        bytes(rom),
        dir_entries,
        tail_actor_bank=tail_bank,
        capacity=capacity,
        revision=5,
    )


def _write_record413_entries(
    rom: bytearray,
    new_overrides: dict[tuple[int, int], tuple[int, int, int, int]],
    dir_snapshot: tuple[int, int, dict[int, tuple[int, int]]],
) -> tuple[int, int]:
    """Append Candidate A (map_id, tile16_id) entries into rev5 Record 413 cleanly."""
    capacity, tail_actor_bank, entries = dir_snapshot
    if 413 not in entries:
        raise RuntimeError("Missing rev5 Record 413 (page_tile16)")
    snes_addr, row_cap = entries[413]
    pc_413 = lnl.pc(snes_addr)
    raw = rom[pc_413 : pc_413 + row_cap * 12]
    existing = lnl.decode_page_tile16(bytes(raw), capacity)
    # Remove any prior Sky page entries if re-staging, then add Candidate A entries
    merged: dict[tuple[int, int], tuple[int, int, int, int]] = {
        k: v for k, v in existing.items() if k[0] not in SKY_MAPS_ALL
    }
    merged.update(new_overrides)
    if len(merged) > row_cap:
        raise RuntimeError(
            f"Record 413 overflow: {len(merged)} > capacity {row_cap}"
        )
    ordered = sorted(merged.items())
    buf = bytearray(b"\xFF" * (row_cap * 12))
    for idx, ((mid, tid), ws) in enumerate(ordered):
        struct.pack_into("<HH4H", buf, idx * 12, mid, tid, *ws)
    rom[pc_413 : pc_413 + len(buf)] = buf
    _refresh_rev5_directory(rom, capacity, tail_actor_bank, entries)
    return len(existing), len(ordered)


def _check_all_sprites(before_rom: bytes, after_rom: bytes) -> list[dict[str, Any]]:
    """Verify every Sky sprite sits on valid walkable/void TileTypes matching baseline."""
    import check_ow_grammar as owg

    bctx = owg.GrammarContext(before_rom, ROOT)
    actx = owg.GrammarContext(after_rom, ROOT)
    stt = kit._parse_sky_tile_types_table("SkyTileTypes")
    wl = kit._parse_sky_tile_types_table("SkyTileTypes_WestLanding")
    report: list[dict[str, Any]] = []
    for m in SKY_MAPS_ALL:
        for s in bctx.read_sprites(m):
            sx, sy, sid = s
            pm = m + (1 if sx >= 32 else 0) + (8 if sy >= 32 else 0)
            lx, ly = sx % 32, sy % 32
            tid = actx.screen_grid(pm)[ly][lx]
            ws = actx.tile16_words(pm, tid)
            tbl = wl if pm == 0x8C else stt
            tts = [tbl[w & 0x3FF] if (w & 0x3FF) < 0x200 else 0 for w in ws]
            # Flying Loomi (0x2F) can sit over VOID (0x20) or walkable (0x00/0x48); Wind Tribe NPC (0x3E) must be walkable
            if sid == 0x3E:
                if any(t not in (0x00, 0x48) for t in tts):
                    raise AssertionError(
                        f"WindTribe NPC on 0x{pm:02X} ({lx},{ly}) blocked by tid=0x{tid:03X} STT={tts}"
                    )
            else:
                if not (all(t in (0x00, 0x48) for t in tts) or tid == VOID):
                    raise AssertionError(
                        f"Sprite 0x{sid:02X} on 0x{pm:02X} ({lx},{ly}) blocked by tid=0x{tid:03X} STT={tts}"
                    )
            report.append({"map": f"0x{pm:02X}", "xy": [lx, ly], "sprite_id": f"0x{sid:02X}", "tid": f"0x{tid:03X}"})
    return report


def run_stage(in_rom: Path, out_rom: Path, receipt_path: Path | None, *, verify_only: bool = False) -> dict[str, Any]:
    _assert_safe_target(out_rom)
    before_bytes = in_rom.read_bytes()
    before_ctx = cos.OverworldContext(before_bytes, ROOT)
    sc_cat = json.loads(DEFAULT_CATALOG.read_text(encoding="utf-8"))
    wt_cat = json.loads(DEFAULT_WT_CATALOG.read_text(encoding="utf-8"))

    # Modify catalog in memory so $84+$85 load $EE in Slot 6 while $86 stays on $F0 (Loomi Village)
    cat_v3 = json.loads(json.dumps(sc_cat))
    cat_v3["map_bindings"]["0x84"]["gfx_slots"]["6"] = "0xEE"
    cat_v3["map_bindings"]["0x85"]["gfx_slots"]["6"] = "0xEE"

    if not verify_only:
        # 1. Start from Sky-purged Tile16/87-ready grids matching current live baseline
        # Protect EVERY non-Sky Tile16 and EVERY Tile16 pin: any colliding catalog or cliff-foot
        # Tile16 is routed to rev5 Record 413 per-page overrides instead of mutating global Tile16s!
        nonsky_used, safe_purge, skipped_purge = syn._safe_purgable_tile16s(before_bytes, before_ctx)
        all_pins_0 = set(ctp.collect_all_pins(before_bytes, ROOT).keys())
        protected_global = nonsky_used | all_pins_0

        r413_colliding_defs: dict[int, tuple[int, int, int, int]] = {}
        cat_v3_safe = json.loads(json.dumps(cat_v3))
        kept_cat_tiles = []
        for t in cat_v3["tiles"]:
            tid = int(t["id"], 0)
            want = tuple(int(w, 0) for w in t["global_words"])
            cur = struct.unpack_from("<4H", before_bytes, TILE16_PC + tid * 8)
            if cur != want and tid in protected_global:
                r413_colliding_defs[tid] = want
            else:
                kept_cat_tiles.append(t)
        cat_v3_safe["tiles"] = kept_cat_tiles

        # Temporarily mask Sky/94 grids in-memory to VOID so ikit.apply_or_check avoids stale-tile false collisions
        cap0, tail0, entries0 = lnl.read_native_directory(before_bytes, experimental_page_tile16=True)
        masked_rom = bytearray(before_bytes)
        tables_m = before_ctx.native_tables
        void_grids = {m: [[VOID] * 32 for _ in range(32)] for m in (*SKY_MAPS_ALL, 0x94)}
        ssio._write_sky_map32_planes(masked_rom, before_ctx, tables_m, void_grids)
        _refresh_rev5_directory(masked_rom, cap0, tail0, entries0)
        applied_bytes, _, _ = ikit.apply_or_check(bytes(masked_rom), cat_v3_safe, check_only=False, inject_bank23_preview=False)
        rom = bytearray(applied_bytes)
        cap_p, tail_p, entries_p = lnl.read_native_directory(bytes(rom), experimental_page_tile16=True)

        # 2. Apply Map $94 sweeping32 Tile16 defs + SKY_CLIFF_FOOT_DEFS (zero foreign/pin mutation!)
        vanilla_defs, _ = sscp.extract_vanilla95_cloud_blockset(sscp.DEFAULT_VANILLA_ROM)
        base_94_raw = sscp.build_cloud_94_grid("sweeping32", vanilla_rom=sscp.DEFAULT_VANILLA_ROM)
        used_in_94 = {t for row in base_94_raw for t in row}
        rehomed_94_needed: list[tuple[int, tuple[int, int, int, int]]] = []
        for tid, ws in sorted(vanilla_defs.items()):
            if tid in protected_global:
                if tid in used_in_94:
                    rehomed_94_needed.append((tid, ws))
            else:
                struct.pack_into("<4H", rom, TILE16_PC + tid * 8, *ws)
        for tid, ws in sscp.SKY_CLIFF_FOOT_DEFS.items():
            if tid in protected_global:
                r413_colliding_defs[tid] = ws
            else:
                struct.pack_into("<4H", rom, TILE16_PC + tid * 8, *ws)
        # Neutralize purged slots ONLY when not reclaimed by cat_v3_safe and not protected
        cat_tids = {int(t["id"], 0) for t in cat_v3["tiles"]} | {
            int(k, 0) for k in cat_v3.get("in_place_corner_fixes", {})
        }
        for tid in safe_purge:
            if tid not in cat_tids and tid not in protected_global:
                struct.pack_into("<4H", rom, TILE16_PC + tid * 8, 0x1CB6, 0x1CB6, 0x1CB6, 0x1CB6)
        _refresh_rev5_directory(rom, cap_p, tail_p, entries_p)

        # 3. Build Purged baseline grids for Sky maps + $94 first so free pools are exact
        purged_grids = {
            m: (
                sscp._transform_spire_87_grid(before_ctx.screen_grid(m))
                if m == 0x87
                else sscp._transform_grass_snow_cliff_grid(m, before_ctx.screen_grid(m))
            )
            for m in SKY_MAPS_ALL
        }
        purged_grids[0x87] = syn._build_87_aether_spire(purged_grids[0x87], {})

        # Compute strict free <0x1000 Tile16 pool (excluding nonsky, pins, purged Sky, and cat_v3_safe)
        p_ctx = cos.OverworldContext(bytes(rom), ROOT)
        purged_write_tmp = bytearray(rom)
        ssio._write_sky_map32_planes(purged_write_tmp, p_ctx, p_ctx.native_tables, {**purged_grids, 0x94: base_94_raw})
        _refresh_rev5_directory(purged_write_tmp, cap_p, tail_p, entries_p)
        purged_ctx_obj = cos.OverworldContext(bytes(purged_write_tmp), ROOT)
        free_t16 = [
            t for t in _collect_free_global_tile16_pool(before_bytes, before_ctx, purged_ctx_obj, cat_v3_safe)
            if t not in protected_global and t not in used_in_94 and t not in {0xEC6}
        ]
        # Compute active $8C terrace tiles that still appear after C1_PLAT perimeter replacement
        T_pre = {t["name"]: int(t["id"], 0) for t in cat_v3["tiles"]}
        g8c_preview = _build_map_8c(purged_grids[0x8C], {}, T_pre)
        g8c_used_tids = {t for r in g8c_preview for t in r}
        active_reloc_terrace = [tid for tid in RELOCATED_TERRACE_IDS if tid in g8c_used_tids]

        # Need 2 global slots for $85 WT doorway + len(rehomed_94_needed) for $94 + 3 solid cradles + active_reloc_terrace
        need_global = 5 + len(active_reloc_terrace) + len(rehomed_94_needed)
        if len(free_t16) < need_global:
            # Include any Sky-only unpinned <0x1000 slot NOT used by non-Sky, pins, purged Sky grids,
            # $94 clouds, or the catalog tiles actually stamped by v3 (plus in-place fixes).
            used_purged_sky = {t for g in purged_grids.values() for r in g for t in r} | used_in_94
            v3_cat_names = {
                "C1_CLOUD_DECK_FLOOR",
                "C1_PLAT_NW", "C1_PLAT_N", "C1_PLAT_NE", "C1_PLAT_W", "C1_PLAT_E",
                "C1_PLAT_SW_TOP", "C1_PLAT_S_TOP", "C1_PLAT_SE_TOP",
                "C1_PLAT_SW_BOT", "C1_PLAT_S_BOT", "C1_PLAT_SE_BOT",
                "MC_CLF_IN_NE", "MC_MEADOW_DAISY", "MC_SKY_SPROUT",
                "WT_WIND_ALTAR_TL", "WT_WIND_ALTAR_TR", "WT_WIND_ALTAR_BL", "WT_WIND_ALTAR_BR",
            }
            kept_cat_tids = {
                int(t["id"], 0) for t in cat_v3["tiles"] if t["name"] in v3_cat_names
            } | {int(k, 0) for k in cat_v3.get("in_place_corner_fixes", {})}
            extra_free = [
                t for t in range(0x1000)
                if t not in protected_global
                and t not in used_purged_sky
                and t not in kept_cat_tids
                and t not in vanilla_defs
                and t not in sscp.SKY_CLIFF_FOOT_DEFS
                and t not in {0xEC6}
                and t not in free_t16
            ]
            free_t16 = sorted(set(free_t16) | set(extra_free))
        if len(free_t16) < need_global:
            raise RuntimeError(f"Expected >={need_global} free <0x1000 global Tile16 slots, found {len(free_t16)}")

        # Allocate clean global <0x1000 slots for $94 re-homed vanilla clouds first (prefer low/mid slots)
        rehomed_94_map: dict[int, int] = {}
        pool_low = [t for t in free_t16 if t < 0x800]
        pool_high = [t for t in free_t16 if t >= 0x800]
        for old_tid, ws in rehomed_94_needed:
            new_tid = pool_low.pop(0) if pool_low else pool_high.pop(0)
            rehomed_94_map[old_tid] = new_tid
            struct.pack_into("<4H", rom, TILE16_PC + new_tid * 8, *ws)
        base_94 = [[rehomed_94_map.get(t, t) for t in row] for row in base_94_raw]

        # Prefer high clean slots >=0x800 for $8C terrace (if any), solid cradles, and $85 doorway
        pool_rem = pool_high + pool_low
        assert len(pool_rem) >= 5 + len(active_reloc_terrace)

        # 3a) Allocate <0x1000 slots for any active relocated $8C TERRACE_* + fix 0xEC6 in-place ('0x8C'-only!)
        wt_by_id = {int(t["id"], 0): t for t in wt_cat["tiles"] if isinstance(t, dict) and "id" in t}
        reloc_terrace: dict[int, int] = {}
        for old_tid in active_reloc_terrace:
            new_tid = pool_rem.pop(0)
            reloc_terrace[old_tid] = new_tid
            ws = tuple(int(w, 0) for w in wt_by_id[old_tid]["global_words"])
            struct.pack_into("<4H", rom, TILE16_PC + new_tid * 8, *ws)
        # Update 0xEC6 in-place (verified users=['0x8C'] only!)
        assert 0xEC6 not in protected_global
        struct.pack_into("<4H", rom, TILE16_PC + 0xEC6 * 8, *[int(w, 0) for w in wt_by_id[0xEC6]["global_words"]])

        # 3b) Allocate 3 <0x1000 slots for solid 0x1DF4 clones of 0x0F8, 0x07D, 0x0D0
        tok_to_tid, h_ok, v_ok = scbs.load_token_tables()
        cloned_cradles: dict[str, int] = {}
        cloned_by_src: dict[int, int] = {}
        for src_tid in CRADLE_CLONE_SOURCES:
            new_tid = pool_rem.pop(0)
            ws = struct.unpack_from("<4H", rom, TILE16_PC + src_tid * 8)
            new_ws = tuple((w & 0xFC00) | SOLID_CRADLE_TILE8 if (w & 0x3FF) == 0x1E7 else w for w in ws)
            assert new_ws != ws
            struct.pack_into("<4H", rom, TILE16_PC + new_tid * 8, *new_ws)
            tok_key = f"{src_tid:03X}"
            cloned_cradles[tok_key] = new_tid
            cloned_by_src[src_tid] = new_tid
        # Route every cradle token through solid clones (0x0F8/0x07D/0x0D0) and re-homed $94 IDs
        cradle_tok = {
            k: cloned_by_src.get(v, rehomed_94_map.get(v, v))
            for k, v in tok_to_tid.items()
        }

        # 3c) Allocate 2 <0x1000 slots for $85 Wind Tribe Tower doorway (50,10)/(51,10)
        wt_door_l_tid = pool_rem.pop(0)
        wt_door_r_tid = pool_rem.pop(0)
        _refresh_rev5_directory(rom, cap_p, tail_p, entries_p)

        # 4. Build candidate A non-temple grids
        T = {t["name"]: int(t["id"], 0) for t in cat_v3["tiles"]}
        grids: dict[int, list[list[int]]] = {
            0x94: base_94,
            0x8C: _build_map_8c(purged_grids[0x8C], reloc_terrace, T),
            0x8D: _build_map_8d(purged_grids[0x8D], T),
            0x8E: _build_map_8e(purged_grids[0x8E], before_ctx.screen_grid(0x8E), T),
            0x8F: _build_map_8f(purged_grids[0x8F], before_ctx.screen_grid(0x8F), T),
            0x86: _build_map_86(purged_grids[0x86], T),
            0x87: purged_grids[0x87],
            0x84: _build_map_84_pre_temple(purged_grids[0x84]),
            0x85: _build_map_85_pre_tower(purged_grids[0x85], T),
        }

        # Paint ALTTP $59 solid 0x1DF4 cloud cradles strictly into VOID beneath grass cliffs (zero Clouds1 on $85)
        _patch_cradles_on_map(grids[0x84], [(1, 23, 5), (5, 25, 4), (9, 27, 14), (23, 25, 4), (26, 23, 5)], cradle_tok, h_ok, v_ok)
        _patch_cradles_on_map(grids[0x86], [(5, 25, 5), (9, 28, 5), (18, 28, 5), (22, 25, 5)], cradle_tok, h_ok, v_ok)
        _patch_cradles_on_map(grids[0x87], [(3, 22, 5), (24, 22, 5), (8, 24, 5), (19, 24, 5)], cradle_tok, h_ok, v_ok)
        _patch_cradles_on_map(grids[0x8C], [(9, 26, 12)], cradle_tok, h_ok, v_ok)
        _patch_cradles_on_map(grids[0x8D], [(1, 22, 5), (5, 24, 5), (10, 22, 5), (20, 14, 9)], cradle_tok, h_ok, v_ok)
        _patch_cradles_on_map(grids[0x8E], [(10, 20, 14)], cradle_tok, h_ok, v_ok)
        _patch_cradles_on_map(grids[0x8F], [(1, 20, 5), (5, 24, 5), (10, 26, 14), (24, 22, 5)], cradle_tok, h_ok, v_ok)

        # 5. Re-home the 14 colliding Sky tiles (C1_PLAT_*, MC_SKY_SPROUT/DAISY, SKY_CLIFF_FOOT_DEFS)
        # into truly-free Sky-only unpinned <0x1000 global slots so SKY_RESIDENT_HOSTS ($87, $8C-$8F)
        # keep 0 Record 413 rows (resident_required=False) while 183/183 non-Sky maps & 333 pins stay 0-diff!
        used_in_final_grids = {t for g in grids.values() for row in g for t in row}
        rehome_sky_needed = sorted(tid for tid in used_in_final_grids if tid in r413_colliding_defs)
        avail_sky_global = sorted(
            t for t in range(0x1000)
            if t not in protected_global
            and t not in used_in_final_grids
            and t not in {wt_door_l_tid, wt_door_r_tid}
        )
        if len(avail_sky_global) < len(rehome_sky_needed):
            raise RuntimeError(
                f"Need {len(rehome_sky_needed)} free <0x1000 slots for colliding Sky tiles, found {len(avail_sky_global)}"
            )
        # Prefer high >=0x800 slots first
        avail_hi = [t for t in avail_sky_global if t >= 0x800]
        avail_lo = [t for t in avail_sky_global if t < 0x800]
        avail_ordered = avail_hi + avail_lo
        rehomed_sky_map: dict[int, int] = {}
        for old_tid in rehome_sky_needed:
            new_tid = avail_ordered.pop(0)
            rehomed_sky_map[old_tid] = new_tid
            struct.pack_into("<4H", rom, TILE16_PC + new_tid * 8, *r413_colliding_defs[old_tid])
        for m in SKY_MAPS_ALL:
            grids[m] = [[rehomed_sky_map.get(t, t) for t in row] for row in grids[m]]
        _refresh_rev5_directory(rom, cap_p, tail_p, entries_p)

        # Measure exact free Tile8 locals across gEE, gF5, gEC, gEB, gEF starting cleanly from BASE_SHEET_COMMIT
        r413_pre: dict[tuple[int, int], tuple[int, int, int, int]] = {}
        g_ctx_rom = bytearray(rom)
        ssio._write_sky_map32_planes(g_ctx_rom, p_ctx, p_ctx.native_tables, grids)
        _write_record413_entries(g_ctx_rom, r413_pre, (cap_p, tail_p, entries_p))
        aud = coti.OverworldTileIntegrityAuditor(bytes(g_ctx_rom), root=ROOT)
        import check_ow_grammar as owg

        pre_ctx = owg.GrammarContext(bytes(g_ctx_rom), ROOT)
        ow_tt = bytes(before_bytes[sic.PC_TILETYPE : sic.PC_TILETYPE + 0x200])
        free_locs = _collect_free_sheet_locals(pre_ctx, aud, grids, ow_tt, wt_cat, cat_v3, before_bytes=before_bytes)

        g_sheets = {
            0xEE: _load_git_sheet_grid(BASE_SHEET_COMMIT, "gEE"),
            0xF5: _load_git_sheet_grid(BASE_SHEET_COMMIT, "gF5"),
            0xEC: _load_git_sheet_grid(BASE_SHEET_COMMIT, "gEC"),
            0xEB: _load_git_sheet_grid(BASE_SHEET_COMMIT, "gEB"),
            0xEF: _load_git_sheet_grid(BASE_SHEET_COMMIT, "gEF"),
            0xE1: _load_git_sheet_grid(BASE_SHEET_COMMIT, "gE1"),
        }

        # 6. Pack Grey Temple (10x6 -> LOW sheets gEE + gF5 + gEC, pal=4 LO PAL_SHRINE_R4LO) onto $84 (11..20, 2..7)
        grey_pal_rgb = [kit.bgr555_to_rgb(w) for w in kit.PAL_SHRINE_R4LO]
        grey_im = Image.open(V3_TRANS_DIR / "temple_grey_10x6.png")
        grey_idx = _quantize_image_to_indices(grey_im, grey_pal_rgb)
        grey_packer = MultiSheetPacker(
            [
                (0xEE, 6, g_sheets[0xEE], free_locs[0xEE]["12"]),
                (0xF5, 1, g_sheets[0xF5], free_locs[0xF5]["12"]),
                (0xEC, 2, g_sheets[0xEC], free_locs[0xEC]["12"]),
                (0xEE, 6, g_sheets[0xEE], free_locs[0xEE]["flip"]),
                (0xF5, 1, g_sheets[0xF5], free_locs[0xF5]["flip"]),
                (0xEC, 2, g_sheets[0xEC], free_locs[0xEC]["flip"]),
            ],
            pal_slot=4,
        )
        r413_entries: dict[tuple[int, int], tuple[int, int, int, int]] = dict(r413_pre)
        grey_cache: dict[tuple[int, int, int, int], int] = {}
        all_pins_84 = set(ctp.collect_all_pins(before_bytes, ROOT).keys())
        used_84 = {t for row in grids[0x84] for t in row} | all_pins_84 | cat_tids
        grey_pool = [t for t in range(0xD50, 0x1000) if t not in used_84]
        assert len(grey_pool) >= 60
        for ty in range(6):
            for tx in range(10):
                words = grey_packer.pack_tile16(grey_idx, tx, ty)
                if words not in grey_cache:
                    tid = grey_pool.pop(0)
                    grey_cache[words] = tid
                    r413_entries[(0x84, tid)] = words
                grids[0x84][2 + ty][11 + tx] = grey_cache[words]

        # 7. Pack Wind Tribe Tower (10x7 on #FFFFFF -> HIGH sheets gEB + gEF, pal=5 HI) onto $85 (14..23, 4..10)
        # Note: after Grey Temple packed 99 LOW Tile8s across gEE+gF5+gEC, zero HIGH chars were touched!
        wt_pal_rgb = [kit.bgr555_to_rgb(w) for w in kit.PAL_WT_SANDSTONE_HI]
        wt_im = Image.open(V3_TRANS_DIR / "wind_tribe_tower_10x7.png")
        wt_idx = _quantize_image_to_indices(wt_im, wt_pal_rgb, bg_rgba=(255, 255, 255, 255))
        wt_packer = MultiSheetPacker(
            [
                (0xEB, 0, g_sheets[0xEB], free_locs[0xEB]["12"] + [0x3D, 0x3E]),
                (0xEF, 5, g_sheets[0xEF], free_locs[0xEF]["12"]),
                (0xE1, 4, g_sheets[0xE1], free_locs[0xE1]["12"]),
            ],
            pal_slot=5,
        )
        # Pin doorway bottom halves of (4, 6) -> gEB:0x3D (BL) & gEB:0x3E (BR) ($00 walkable, 0 KEEP_FE/87 conflict!)
        blk_bl = tuple(tuple(wt_idx[6 * 16 + 8 + y][4 * 16 + x] for x in range(8)) for y in range(8))
        blk_br = tuple(tuple(wt_idx[6 * 16 + 8 + y][4 * 16 + 8 + x] for x in range(8)) for y in range(8))
        w_bl_door = wt_packer.pin(0xEB, 0x3D, blk_bl)
        w_br_door = wt_packer.pin(0xEB, 0x3E, blk_br)
        # Pack top lintels of doorway (4, 6) into free gEB/gEF slots, then derive H-flipped east half (5, 6) cleanly
        wt_pinned_quads = {
            (4, 6, 2): w_bl_door,
            (4, 6, 3): w_br_door,
        }
        w_door4_words = wt_packer.pack_tile16(wt_idx, 4, 6, pinned_words=wt_pinned_quads)
        w_door5_words = (
            w_door4_words[1] ^ 0x4000,
            w_door4_words[0] ^ 0x4000,
            w_door4_words[3] ^ 0x4000,
            w_door4_words[2] ^ 0x4000,
        )
        struct.pack_into("<4H", rom, TILE16_PC + wt_door_l_tid * 8, *w_door4_words)
        struct.pack_into("<4H", rom, TILE16_PC + wt_door_r_tid * 8, *w_door5_words)

        wt_cache: dict[tuple[int, int, int, int], int] = {
            w_door4_words: wt_door_l_tid,
            w_door5_words: wt_door_r_tid,
        }
        used_85 = {t for row in grids[0x85] for t in row} | all_pins_84 | cat_tids | {wt_door_l_tid, wt_door_r_tid}
        wt_pool = [t for t in range(0xD50, 0x1000) if t not in used_85]
        assert len(wt_pool) >= 50
        for ty in range(7):
            for tx in range(10):
                if (tx, ty) == (4, 6):
                    tid = wt_door_l_tid
                elif (tx, ty) == (5, 6):
                    tid = wt_door_r_tid
                else:
                    words = wt_packer.pack_tile16(wt_idx, tx, ty)
                    if words not in wt_cache:
                        tid = wt_pool.pop(0)
                        wt_cache[words] = tid
                        r413_entries[(0x85, tid)] = words
                    tid = wt_cache[words]
                grids[0x85][4 + ty][14 + tx] = tid

        # 8. Write all Map32 grids + Record 413 overrides + Sky Tower ($87) alignment + updated sheet txt files
        ssio._write_sky_map32_planes(rom, p_ctx, p_ctx.native_tables, grids)
        ssio._update_aether_spire_entrance_exit(rom)
        old_r413, new_r413 = _write_record413_entries(rom, r413_entries, (cap_p, tail_p, entries_p))

        # Apply approved $8C Cool-Blue C1_PLAT palette onto Aux $24 Row 4 HIGH + pset $18 + Map $8C
        aux17_off = PC_OW_AUX_PAL_EXT + (0x17 - 0x14) * 42
        aux24_off = PC_OW_AUX_PAL_EXT + (0x24 - 0x14) * 42
        rom[aux24_off : aux24_off + 42] = rom[aux17_off : aux17_off + 42]
        struct.pack_into("<7H", rom, aux24_off + 14 * 2, *PAL_COOL_CLOUD_BLUE_HI)
        rom[sic.PC_PAL_GROUP + 0x18 * 4 : sic.PC_PAL_GROUP + 0x18 * 4 + 4] = bytes([0x24, 0x1E, 0x09, 0xFF])
        pal_set_pc = lnl.pc(entries_p[31][0])
        rom[pal_set_pc + 0x8C] = 0x18
        rom[lnl.pc(0x09C635) + 0x8C] = 0x18
        _refresh_rev5_directory(rom, cap_p, tail_p, entries_p)

        # Save modified World-2 sheets gEE, gF5, gEC, gEB, gEF, gE1 to Data/graphics/sky_overworld/
        sheet_names = {0xEE: "gEE", 0xF5: "gF5", 0xEC: "gEC", 0xEB: "gEB", 0xEF: "gEF", 0xE1: "gE1"}
        for sid, grid_data in g_sheets.items():
            txt_p = ROOT / "Data" / "graphics" / "sky_overworld" / f"{sheet_names[sid]}.txt"
            txt_p.write_text(sheet_codec.grid_to_text(grid_data), encoding="utf-8")

        out_rom.parent.mkdir(parents=True, exist_ok=True)
        out_rom.write_bytes(rom)

    after_bytes = out_rom.read_bytes()
    after_ctx = cos.OverworldContext(after_bytes, ROOT)

    # Full verification assertions
    # 1) 183/183 non-Sky maps, ALL non-Sky Tile16s, & ALL pinned Tile16s 0-diff
    nonsky_used, _, _ = syn._safe_purgable_tile16s(before_bytes, before_ctx)
    all_pins_v = set(ctp.collect_all_pins(before_bytes, ROOT).keys())
    for m in range(before_ctx.capacity):
        if m not in SKY_MAPS_ALL and m != 0x94:
            if after_ctx.screen_grid(m) != before_ctx.screen_grid(m):
                raise AssertionError(f"Non-Sky map 0x{m:02X} grid mutated!")
    for tid in sorted(nonsky_used | all_pins_v):
        if after_bytes[TILE16_PC + tid * 8 : TILE16_PC + (tid + 1) * 8] != before_bytes[TILE16_PC + tid * 8 : TILE16_PC + (tid + 1) * 8]:
            raise AssertionError(f"Non-Sky/Pinned Tile16 0x{tid:03X} mutated!")

    # 2) $94 sweeping32 0 seam errors
    seam_94 = sscp.verify_94_tile8_seams(after_bytes, after_ctx.screen_grid(0x94))
    assert seam_94["seam_errors"] == 0, seam_94

    # 3) Locked $8E/$8F bridges byte-exact
    for m, xs in ((0x8E, range(22, 32)), (0x8F, range(0, 4))):
        b_g, a_g = before_ctx.screen_grid(m), after_ctx.screen_grid(m)
        for y in range(13, 19):
            for x in xs:
                assert a_g[y][x] == b_g[y][x]

    # 4) Note Crest 0xDA7..0xDAA ONLY on $8C, ZERO 0x3C0 on $8C, ZERO Non-C1_PLAT Pal 4 tiles on $8C, ZERO crest/swirl on $8D/$8E/$8F
    g8c_a = after_ctx.screen_grid(0x8C)
    assert all(t != 0x3C0 for r in g8c_a for t in r)
    assert (g8c_a[10][14], g8c_a[10][15], g8c_a[11][14], g8c_a[11][15]) == (0xDA7, 0xDA8, 0xDA9, 0xDAA)
    T_v = {t["name"]: int(t["id"], 0) for t in cat_v3["tiles"]}
    c1_base_8c = {
        T_v[nm]
        for nm in (
            "C1_PLAT_NW", "C1_PLAT_N", "C1_PLAT_NE", "C1_PLAT_W", "C1_PLAT_E",
            "C1_PLAT_SW_TOP", "C1_PLAT_S_TOP", "C1_PLAT_SE_TOP",
            "C1_PLAT_SW_BOT", "C1_PLAT_S_BOT", "C1_PLAT_SE_BOT",
        )
    }
    c1_set_8c = c1_base_8c if verify_only else {rehomed_sky_map.get(t, t) for t in c1_base_8c}
    assert after_bytes[lnl.pc(0x09C635) + 0x8C] == 0x18
    non_c1_pal4 = [
        hex(tid)
        for row in g8c_a
        for tid in row
        for w in after_ctx.tile16_words(0x8C, tid)
        if ((w >> 10) & 7) == 4 and tid not in c1_set_8c
    ]
    assert not non_c1_pal4, f"Unexpected non-C1_PLAT Pal 4 tiles on $8C: {non_c1_pal4}"
    for m in (0x8D, 0x8E, 0x8F):
        gm = after_ctx.screen_grid(m)
        for y in range(32):
            for x in range(32):
                if gm[y][x] in {0xDA7, 0xDA8, 0xDA9, 0xDAA, 0xEC9, 0xECA}:
                    raise AssertionError(f"Stray crest/swirl 0x{gm[y][x]:03X} on 0x{m:02X} ({x},{y})")

    # 5) Sky Tower $87 + Wind Tribe Tower $85 doorways verified
    sky87_chk = p87.read_rom_sky87_state(after_bytes)
    assert sky87_chk["aligned"], sky87_chk
    g85_a = after_ctx.screen_grid(0x85)
    dl_tid, dr_tid = g85_a[10][18], g85_a[10][19]
    dl_ws = struct.unpack_from("<4H", after_bytes, TILE16_PC + dl_tid * 8)
    dr_ws = struct.unpack_from("<4H", after_bytes, TILE16_PC + dr_tid * 8)
    assert (dl_ws[2] & 0x3FF, dl_ws[3] & 0x3FF) == (0x03D, 0x03E), dl_ws
    assert (dr_ws[2] & 0x3FF, dr_ws[3] & 0x3FF) == (0x03E, 0x03D), dr_ws

    # 6) Every Sky sprite verified clear & unblocked
    spr_rep = _check_all_sprites(before_bytes, after_bytes)

    receipt: dict[str, Any] = {
        "in_rom": str(in_rom),
        "in_sha256": _sha256(before_bytes),
        "out_rom": str(out_rom),
        "out_sha256": _sha256(after_bytes),
        "non_sky_183_maps_preserved": True,
        "locked_8e_8f_preserved": True,
        "map94_sweeping32_seams": seam_94,
        "sky87_alignment": sky87_chk,
        "sky85_doorway": {
            "door_l_tid": f"0x{dl_tid:03X}",
            "door_r_tid": f"0x{dr_tid:03X}",
            "door_l_words": [f"0x{w:04X}" for w in dl_ws],
            "door_r_words": [f"0x{w:04X}" for w in dr_ws],
        },
        "sprites_checked": spr_rep,
    }
    if not verify_only:
        receipt.update({
            "relocated_terrace_8c": {f"0x{k:03X}": f"0x{v:03X}" for k, v in reloc_terrace.items()},
            "cloned_solid_cradles": {k: f"0x{v:03X}" for k, v in cloned_cradles.items()},
            "grey_temple_packed_chars": {
                "total": len(grey_packer.allocated),
                "by_sheet": {
                    hex(s): sum(1 for sid, _, _ in grey_packer.allocated if sid == s)
                    for s in (0xEE, 0xF5, 0xEC)
                },
                "allocated_vram": [f"0x{vc:03X}" for _, vc, _ in grey_packer.allocated],
            },
            "wind_tribe_tower_packed_chars": {
                "total": len(wt_packer.allocated),
                "by_sheet": {
                    hex(s): sum(1 for sid, _, _ in wt_packer.allocated if sid == s)
                    for s in (0xEB, 0xEF, 0xE1)
                },
                "allocated_vram": [f"0x{vc:03X}" for _, vc, _ in wt_packer.allocated],
            },
            "sky_tile_types_flips_needed": [
                f"0x{vc:03X}"
                for _, vc, _ in sorted(grey_packer.allocated, key=lambda x: x[1])
                if kit._parse_sky_tile_types_table("SkyTileTypes")[vc] not in (0x01, 0x02)
            ],
            "record_413_rows": {"before": old_r413, "after": new_r413},
        })
    if receipt_path is not None:
        receipt_path.parent.mkdir(parents=True, exist_ok=True)
        receipt_path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    return receipt


def main() -> int:
    ap = argparse.ArgumentParser(description="Stage Candidate A (v3 Combined) Sky Islands ROM")
    ap.add_argument("--in", dest="in_rom", type=Path, default=DEFAULT_IN)
    ap.add_argument("--out", dest="out_rom", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--receipt", type=Path, default=DEFAULT_RECEIPT)
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    receipt = run_stage(args.in_rom, args.out_rom, args.receipt, verify_only=args.verify)
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
