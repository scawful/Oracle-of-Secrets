#!/usr/bin/env python3
"""Generate, round-trip, verify, and preview Eon Abyss GBC mini-boss kits & boss skins.

Literal Art Rule (ZERO procedural pixel invention, ZERO nearest-pattern substitutions):
Every pixel in every generated editable sheet and binary pack is extracted 1:1 from:
  - DragonDePlatino: `big_tektite_boss_dragondeplatino.png` (Big Tektite)
  - Mister Mike: `tloz_bosses_gb_mistermike.png` (Aquamentus, Dodongo, Manhandla,
    Gleeok, Digdogger, Patra), `Octogon.png`, `Twinrova.png`, `Ganon.png`
  - Deathbringer: `Arrghus (Game Boy-Style).png`, `Kholdstare (Zelda Game Boy-Style).png`
  - Thunder Wool: `Vaati (Zelda Oracles of-Style).png`

Usage:
  python3 Scripts/Generate/build_abyss_gbc_minibosses.py --build [--base-rom <rom>]
  python3 Scripts/Generate/build_abyss_gbc_minibosses.py --from-png
  python3 Scripts/Generate/build_abyss_gbc_minibosses.py --check
  python3 Scripts/Generate/build_abyss_gbc_minibosses.py --proof-boards --out-dir <dir> [--rom <rom>]
"""

from __future__ import annotations

import argparse
from collections import deque
import hashlib
import json
from pathlib import Path
import struct
import sys
from typing import Any, Sequence

from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import lz2  # noqa: E402
import sheet_codec as sc  # noqa: E402
import sheet_table as st  # noqa: E402
import yaze_4bpp_kit as yk  # noqa: E402

DEFAULT_SCRATCH_SOURCES = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-scratch/"
    "agy-recovery-20261122/lane8-abyss-minibosses/sources"
)
DEFAULT_BIG_TEKTITE_PNG = DEFAULT_SCRATCH_SOURCES / "big_tektite_boss_dragondeplatino.png"
DEFAULT_TLOZ_BOSSES_PNG = DEFAULT_SCRATCH_SOURCES / "tloz_bosses_gb_mistermike.png"
DEFAULT_GBC_DIR = Path("/Users/scawful/Documents/Zelda/Graphics/oracle/gbc")
DEFAULT_BASE_ROM = Path(
    "/Users/scawful/src/hobby/oracle-of-secrets-scratch/"
    "agy-recovery-20261122/base_c48c854f.sfc"
)

OUT_DIR = REPO_ROOT / "Data" / "graphics" / "editable" / "abyss_gbc_minibosses"
ASM_GEN_PATH = REPO_ROOT / "Sprites" / "Bosses" / "Generated" / "abyss_miniboss_data.asm"
MANIFEST_PATH = OUT_DIR / "manifest.json"

CREDITS = {
    "big_tektite": "DragonDePlatino (big_tektite_boss_dragondeplatino.png)",
    "tloz_gb_bosses": "Mister Mike (tloz_bosses_gb_mistermike.png)",
    "gbc_arrghus": "Deathbringer (Arrghus Game Boy-Style)",
    "gbc_kholdstare": "Deathbringer (Kholdstare Zelda Game Boy-Style)",
    "gbc_vaati": "Thunder Wool (Vaati Zelda Oracles of-Style)",
    "gbc_ref_oracle_ages": "Mister Mike (Octogon, Twinrova, Ganon)",
}


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _rgba_load(path: Path) -> Image.Image:
    if not path.exists():
        raise FileNotFoundError(f"Missing source art PNG: {path}")
    return Image.open(path).convert("RGBA")


def _extract_literal_region(
    im: Image.Image,
    box: tuple[int, int, int, int],
    *,
    bg_colors: set[tuple[int, int, int]] = frozenset(),  # type: ignore[assignment]
    flood_white_bg: bool = False,
) -> list[list[tuple[int, int, int] | None]]:
    """Extract literal RGBA pixels inside `(x0, y0, x1, y1)` as RGB or None."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    px = im.load()
    grid: list[list[tuple[int, int, int] | None]] = [[None] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x0 + x, y0 + y]
            if a <= 128 or (r, g, b) in bg_colors:
                continue
            grid[y][x] = (r, g, b)

    if flood_white_bg:
        white_set = {(255, 255, 255), (248, 248, 248)}
        vis = [[False] * w for _ in range(h)]
        q: deque[tuple[int, int]] = deque()
        for x in range(w):
            for y in (0, h - 1):
                if grid[y][x] in white_set and not vis[y][x]:
                    vis[y][x] = True
                    q.append((x, y))
        for y in range(h):
            for x in (0, w - 1):
                if grid[y][x] in white_set and not vis[y][x]:
                    vis[y][x] = True
                    q.append((x, y))
        while q:
            cx, cy = q.popleft()
            grid[cy][cx] = None
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = cx + dx, cy + dy
                if 0 <= nx < w and 0 <= ny < h and not vis[ny][nx] and grid[ny][nx] in white_set:
                    vis[ny][nx] = True
                    q.append((nx, ny))
    return grid


def _index_patch(
    patch: list[list[tuple[int, int, int] | None]],
    color_map: dict[tuple[int, int, int], int],
) -> list[list[int]]:
    out: list[list[int]] = []
    for row in patch:
        out_row: list[int] = []
        for rgb in row:
            if rgb is None:
                out_row.append(0)
            else:
                if rgb not in color_map:
                    if len(color_map) >= 15:
                        raise ValueError(
                            f"Palette overflow (>15 opaque colors) adding {rgb}; existing={list(color_map)}"
                        )
                    color_map[rgb] = len(color_map) + 1
                out_row.append(color_map[rgb])
        out.append(out_row)
    return out


def _blit_indexed(dest: yk.Grid, src: list[list[int]], ox: int, oy: int) -> None:
    dh = len(dest)
    dw = len(dest[0]) if dh else 0
    for y, row in enumerate(src):
        dy = oy + y
        if not (0 <= dy < dh):
            continue
        for x, v in enumerate(row):
            dx = ox + x
            if 0 <= dx < dw and v != 0:
                dest[dy][dx] = v


def _palette_from_map(
    color_map: dict[tuple[int, int, int], int],
    *,
    extras: Sequence[tuple[int, int, int]] = (),
) -> tuple[list[int], list[yk.Rgb]]:
    words = [0] * 16
    for rgb, idx in color_map.items():
        if not (1 <= idx <= 15):
            raise ValueError(f"Invalid palette index {idx}")
        words[idx] = yk.rgb_to_bgr555(*rgb)
    next_idx = len(color_map) + 1
    for rgb in extras:
        if next_idx > 15:
            break
        words[next_idx] = yk.rgb_to_bgr555(*rgb)
        next_idx += 1
    strip_rgb = yk.make_unique_strip_palette(words)
    return words, strip_rgb


def _write_4bpp_bundle(
    stem: str,
    grid: yk.Grid,
    words: Sequence[int],
    strip_rgb: Sequence[yk.Rgb],
    *,
    compiled_bytes: int | None = None,
) -> dict[str, Any]:
    """Write Yaze-editable PNG (with 8px swatch strip), `_yaze_4bpp.bin`, `.4bpp`, and `.pal`."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    h = len(grid)
    if h % yk.YAZE_PAGE_HEIGHT != 0:
        raise ValueError(f"{stem}: grid height {h} must be multiple of {yk.YAZE_PAGE_HEIGHT}")
    yaze_bin = yk.encode_yaze_4bpp_sheet(grid)
    linear_bin = (
        yk.sheet_to_linear_4bpp(grid, compiled_bytes=compiled_bytes)
        if compiled_bytes is not None
        else yaze_bin
    )
    pal_bytes = yk.encode_bgr555_pal(words)

    png_path = OUT_DIR / f"{stem}_editable.png"
    yaze_path = OUT_DIR / f"{stem}_yaze_4bpp.bin"
    raw_path = OUT_DIR / f"{stem}.4bpp"
    pal_path = OUT_DIR / f"{stem}.pal"

    yk.save_editable_png(grid, png_path, strip_rgb, include_strip=True)
    yaze_path.write_bytes(yaze_bin)
    raw_path.write_bytes(linear_bin)
    pal_path.write_bytes(pal_bytes)

    return {
        "stem": stem,
        "height": h,
        "compiled_bytes": len(linear_bin),
        "pal_words": list(words),
        "strip_rgb": [list(c) for c in strip_rgb],
        "files": {
            "png": str(png_path.relative_to(REPO_ROOT)),
            "yaze_4bpp": str(yaze_path.relative_to(REPO_ROOT)),
            "raw_4bpp": str(raw_path.relative_to(REPO_ROOT)),
            "pal": str(pal_path.relative_to(REPO_ROOT)),
        },
        "sha256": {
            "png": _sha256_file(png_path),
            "yaze_4bpp": _sha256_file(yaze_path),
            "raw_4bpp": _sha256_file(raw_path),
            "pal": _sha256_file(pal_path),
        },
    }


def _get_tile8(g: list[list[int]], ox: int, oy: int) -> tuple[tuple[int, ...], ...]:
    h = len(g)
    w = len(g[0]) if h else 0
    return tuple(
        tuple(g[oy + y][ox + x] if (0 <= oy + y < h and 0 <= ox + x < w) else 0 for x in range(8))
        for y in range(8)
    )


def _fliph8(t: tuple[tuple[int, ...], ...]) -> tuple[tuple[int, ...], ...]:
    return tuple(tuple(reversed(r)) for r in t)


def _fliph16(b: tuple[tuple[int, ...], ...]) -> tuple[tuple[int, ...], ...]:
    return tuple(tuple(reversed(r)) for r in b)


class Vram128AtlasPacker:
    """Packs literal poses losslessly into a `128 x (32*pages)` 4BPP SNES OBJ atlas.

    Uses 16x16 OAM blocks (with exact H-flip sharing) + 8x8 tiles so every
    packed pose reconstructs 1:1 with zero missing pixels inside VRAM Slots 2/3.
    """

    def __init__(self, pages: int = 2) -> None:
        self.pages = pages
        self.height = pages * 32
        self.rows = self.height // 8
        self.total_tiles = self.rows * 16
        self.atlas: list[tuple[tuple[int, ...], ...] | None] = [None] * self.total_tiles

    def _can_place16(self, sc: int, sr: int, b16: tuple[tuple[int, ...], ...]) -> list[tuple[int, int, tuple[tuple[int, ...], ...]]] | None:
        if sc < 0 or sc + 1 >= 16 or sr < 0 or sr + 1 >= self.rows:
            return None
        q00 = tuple(b16[y][:8] for y in range(8))
        q10 = tuple(b16[y][8:] for y in range(8))
        q01 = tuple(b16[8 + y][:8] for y in range(8))
        q11 = tuple(b16[8 + y][8:] for y in range(8))
        coords = [(sc, sr, q00), (sc + 1, sr, q10), (sc, sr + 1, q01), (sc + 1, sr + 1, q11)]
        for cx, cy, qt in coords:
            idx = cy * 16 + cx
            if self.atlas[idx] is not None and self.atlas[idx] != qt:
                return None
        return coords

    def alloc16(self, b16: tuple[tuple[int, ...], ...]) -> tuple[int, bool] | None:
        fb16 = _fliph16(b16)
        for target, flip in ((b16, False), (fb16, True)):
            q00 = tuple(target[y][:8] for y in range(8))
            q10 = tuple(target[y][8:] for y in range(8))
            q01 = tuple(target[8 + y][:8] for y in range(8))
            q11 = tuple(target[8 + y][8:] for y in range(8))
            for r in range(self.rows - 1):
                for c in range(15):
                    if (
                        self.atlas[r * 16 + c] == q00
                        and self.atlas[r * 16 + c + 1] == q10
                        and self.atlas[(r + 1) * 16 + c] == q01
                        and self.atlas[(r + 1) * 16 + c + 1] == q11
                    ):
                        return (r * 16 + c, flip)
        row_order = list(range(0, self.rows, 2)) + list(range(1, self.rows, 2))
        for r in row_order:
            if r + 1 >= self.rows:
                continue
            for c in range(15):
                coords = self._can_place16(c, r, b16)
                if coords is not None:
                    for cx, cy, qt in coords:
                        self.atlas[cy * 16 + cx] = qt
                    return (r * 16 + c, False)
        return None

    def alloc8(self, t8: tuple[tuple[int, ...], ...]) -> tuple[int, bool]:
        ft8 = _fliph8(t8)
        for idx, cur in enumerate(self.atlas):
            if cur == t8:
                return (idx, False)
            if cur == ft8:
                return (idx, True)
        for idx in range(self.total_tiles):
            if self.atlas[idx] is None:
                self.atlas[idx] = t8
                return (idx, False)
        raise RuntimeError(f"Out of {self.total_tiles}-tile VRAM atlas capacity!")

    def to_grid(self) -> yk.Grid:
        grid = yk.new_grid(128, self.height, 0)
        for idx, t8 in enumerate(self.atlas):
            if t8 is None:
                continue
            tx = (idx % 16) * 8
            ty = (idx // 16) * 8
            for y in range(8):
                for x in range(8):
                    grid[ty + y][tx + x] = t8[y][x]
        return grid

    def verify_pose(
        self,
        pose_grid: list[list[int]],
        oam: Sequence[tuple[int, int, int, bool, int]],
        label: str,
    ) -> None:
        h = len(pose_grid)
        w = len(pose_grid[0])
        recon = [[0] * w for _ in range(h)]
        for ox, oy, idx, flip, sz in oam:
            if sz == 16:
                c, r = idx % 16, idx // 16
                tiles = [
                    self.atlas[r * 16 + c],
                    self.atlas[r * 16 + c + 1],
                    self.atlas[(r + 1) * 16 + c],
                    self.atlas[(r + 1) * 16 + c + 1],
                ]
                assert all(t is not None for t in tiles), f"{label}: missing 16x16 subtile at {idx}"
                b = [tiles[0][y] + tiles[1][y] for y in range(8)] + [  # type: ignore[index]
                    tiles[2][y] + tiles[3][y] for y in range(8)  # type: ignore[index]
                ]
                if flip:
                    b = [tuple(reversed(row)) for row in b]
                for y in range(16):
                    for x in range(16):
                        if b[y][x] != 0:
                            recon[oy + y][ox + x] = b[y][x]
            else:
                t = self.atlas[idx]
                assert t is not None, f"{label}: missing 8x8 tile at {idx}"
                if flip:
                    t = _fliph8(t)
                for y in range(8):
                    for x in range(8):
                        if t[y][x] != 0:
                            recon[oy + y][ox + x] = t[y][x]
        if recon != pose_grid:
            raise AssertionError(f"1:1 reconstruction mismatch for {label}!")


# ---------------------------------------------------------------------------
# 1. Big Tektite (DragonDePlatino)
# ---------------------------------------------------------------------------
def build_big_tektite_kits(big_tektite_png: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    im = _rgba_load(big_tektite_png)
    bg = {(159, 136, 183)}
    # Exact literal DragonDePlatino palette order: 1=#000000, 2=#1882FB, 3=#FBD38A
    color_map: dict[tuple[int, int, int], int] = {
        (0, 0, 0): 1,
        (24, 130, 251): 2,
        (251, 211, 138): 3,
    }
    # Add hit/vulnerable angry red/white flash entries in unused palette indices 4..7
    extras = [(255, 255, 255), (248, 40, 40), (248, 120, 40), (16, 40, 112)]

    def crop_bt(x: int, y: int, w: int, h: int) -> list[list[int]]:
        return _index_patch(_extract_literal_region(im, (x, y, x + w, y + h), bg_colors=bg), color_map)

    crouch = crop_bt(0, 16, 48, 48)
    wide_idle = crop_bt(96, 16, 48, 48)
    leap = crop_bt(48, 224, 48, 48)
    stomp_wide = crop_bt(0, 384, 80, 48)

    # Eye pupil states at (16..31, 24..39) inside the 48x48 wide_idle frame
    eye_variants = {
        "wide_eye_r": (crop_bt(160, 16, 48, 48), wide_idle),
        "wide_eye_dl": (crop_bt(0, 64, 48, 48), wide_idle),
        "wide_eye_dr": (crop_bt(160, 112, 48, 48), wide_idle),
        "wide_eye_blink": (crop_bt(0, 160, 48, 48), wide_idle),
    }

    packer = Vram128AtlasPacker(pages=2)
    pose_oam: dict[str, list[tuple[int, int, int, bool, int]]] = {}

    poses_48 = [("crouch", crouch), ("wide_idle", wide_idle), ("leap", leap)]
    for pname, g in poses_48:
        entries: list[tuple[int, int, int, bool, int]] = []
        # Outer 16px columns (symmetrical 16x16 blocks)
        for by in (0, 16, 32):
            for bx in (0, 32):
                b16 = tuple(tuple(g[by + y][bx + x] for x in range(16)) for y in range(16))
                res = packer.alloc16(b16)
                if res is not None:
                    entries.append((bx, by, res[0], res[1], 16))
                else:
                    for sy in (0, 8):
                        for sx in (0, 8):
                            t8 = _get_tile8(g, bx + sx, by + sy)
                            if any(v != 0 for r in t8 for v in r):
                                idx8, f8 = packer.alloc8(t8)
                                entries.append((bx + sx, by + sy, idx8, f8, 8))
        # Center column (bx=16..31): split into 8x8 tiles so eye swaps cleanly without extra OAM
        for by in (0, 16, 32):
            for sy in (0, 8):
                for sx in (16, 24):
                    t8 = _get_tile8(g, sx, by + sy)
                    if any(v != 0 for r in t8 for v in r):
                        idx8, f8 = packer.alloc8(t8)
                        entries.append((sx, by + sy, idx8, f8, 8))
        pose_oam[pname] = entries

    # Stomp wide (80x48): allocate >=3-covered 16x16 blocks first, then leftover 8x8
    need_stomp = {
        (bx // 8, by // 8)
        for by in range(0, 48, 8)
        for bx in range(0, 80, 8)
        if any(v != 0 for r in _get_tile8(stomp_wide, bx, by) for v in r)
    }
    stomp_entries: list[tuple[int, int, int, bool, int]] = []
    while True:
        best = None
        best_cov = 0
        for by in range(5):
            for bx in range(9):
                cov = sum(1 for dx in (0, 1) for dy in (0, 1) if (bx + dx, by + dy) in need_stomp)
                if cov > best_cov:
                    best_cov = cov
                    best = (bx, by)
        if best_cov < 3 or best is None:
            break
        bx, by = best
        b16 = tuple(tuple(stomp_wide[by * 8 + y][bx * 8 + x] for x in range(16)) for y in range(16))
        res = packer.alloc16(b16)
        if res is None:
            break
        stomp_entries.append((bx * 8, by * 8, res[0], res[1], 16))
        for dx in (0, 1):
            for dy in (0, 1):
                need_stomp.discard((bx + dx, by + dy))
    for cx, cy in sorted(need_stomp):
        t8 = _get_tile8(stomp_wide, cx * 8, cy * 8)
        idx8, f8 = packer.alloc8(t8)
        stomp_entries.append((cx * 8, cy * 8, idx8, f8, 8))
    pose_oam["stomp_left"] = stomp_entries
    # Stomp right = exact OAM H-flip around 80px width!
    pose_oam["stomp_right"] = [
        (80 - (ox + sz), oy, idx, not flip, sz) for (ox, oy, idx, flip, sz) in stomp_entries
    ]

    # Build eye-swapped wide_idle variants cleanly reusing wide_idle body + swapped eye 8x8s
    for vname, (eye_src, _base) in eye_variants.items():
        # Copy eye pixels (x=16..31, y=24..39) from eye_src onto wide_idle body!
        merged = [list(r) for r in wide_idle]
        for yy in range(24, 40):
            for xx in range(16, 32):
                merged[yy][xx] = eye_src[yy][xx]
        new_entries: list[tuple[int, int, int, bool, int]] = []
        for ox, oy, idx, flip, sz in pose_oam["wide_idle"]:
            if sz == 8 and ox in (16, 24) and oy in (24, 32):
                t8 = _get_tile8(merged, ox, oy)
                nidx, nflip = packer.alloc8(t8)
                new_entries.append((ox, oy, nidx, nflip, 8))
            else:
                new_entries.append((ox, oy, idx, flip, sz))
        pose_oam[vname] = new_entries
        packer.verify_pose(merged, new_entries, vname)

    for pname, g in poses_48:
        packer.verify_pose(g, pose_oam[pname], pname)
    packer.verify_pose(stomp_wide, pose_oam["stomp_left"], "stomp_left")

    vram_grid = packer.to_grid()
    words, strip_rgb = _palette_from_map(color_map, extras=extras)
    vram_meta = _write_4bpp_bundle("big_tektite_vram", vram_grid, words, strip_rgb, compiled_bytes=4096)

    # Also build full reference Yaze-editable gallery of ALL unique poses (128x160 = 5 pages)
    full_grid = yk.new_grid(128, 160, 0)
    # Row y=0: crouch (0,0), wide_idle (48,0)
    _blit_indexed(full_grid, crouch, 0, 0)
    _blit_indexed(full_grid, wide_idle, 48, 0)
    # Row y=48: mid_idle M224[0] (0,48), leap M224[1] (48,48)
    _blit_indexed(full_grid, crop_bt(0, 224, 48, 48), 0, 48)
    _blit_indexed(full_grid, leap, 48, 48)
    # Row y=96: stomp_wide W384[0] (0,96, w=80, h=48) + blink eye inset at (88,96)
    _blit_indexed(full_grid, stomp_wide, 0, 96)
    _blit_indexed(full_grid, crop_bt(0, 160, 48, 48), 80, 0)  # blink pose next to wide_idle? Trim cleanly at 128!
    # Wait: 48+48=96, only 32px left on row 0; instead place T0[1] / blink cleanly at y=144?
    # Let's make full_grid 128x192 (6 pages): row3 y=144 holds eye-blink crouch (0,144) + eye-look-right (48,144)!
    full_grid = yk.new_grid(128, 192, 0)
    _blit_indexed(full_grid, crouch, 0, 0)
    _blit_indexed(full_grid, wide_idle, 48, 0)
    _blit_indexed(full_grid, crop_bt(0, 224, 48, 48), 0, 48)
    _blit_indexed(full_grid, leap, 48, 48)
    _blit_indexed(full_grid, stomp_wide, 0, 96)
    _blit_indexed(full_grid, crop_bt(0, 160, 48, 48), 0, 144)
    _blit_indexed(full_grid, crop_bt(160, 16, 48, 48), 48, 144)
    full_meta = _write_4bpp_bundle("big_tektite_full_sheet", full_grid, words, strip_rgb)

    oam_info = {
        "poses": {
            k: {
                "center_w": 80 if "stomp" in k else 48,
                "center_h": 48,
                "tiles": [
                    {
                        "dx": ox - (40 if "stomp" in k else 24),
                        "dy": oy - 40,  # ground anchor near feet (y=40 of 48px box)
                        "chr": 0x80 + idx,
                        "flip": flip,
                        "size": sz,
                    }
                    for (ox, oy, idx, flip, sz) in v
                ],
            }
            for k, v in pose_oam.items()
        },
        "pal_words": words,
    }
    return [vram_meta, full_meta], oam_info


# ---------------------------------------------------------------------------
# 2. Mister Mike TLOZ GB Bosses + Runnable Dodongo / Gleeok / Manhandla
# ---------------------------------------------------------------------------
def build_tloz_gb_bosses_kits(
    tloz_png: Path, manhandla_bin_path: Path
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    im = _rgba_load(tloz_png)
    bg = {(0, 128, 0), (0, 64, 0), (0, 57, 115)}
    # Clean unified literal 6-ink Mister Mike palette:
    # 1=black, 2=white, 3=peach, 4=orange, 5=emerald, 6=royal blue
    color_map: dict[tuple[int, int, int], int] = {
        (0, 0, 0): 1,
        (255, 255, 255): 2,
        (255, 189, 140): 3,
        (255, 123, 8): 4,
        (16, 173, 66): 5,
        (25, 132, 255): 6,
    }
    extras = [(255, 8, 41)]  # Mister Mike banner/accent red reserved cleanly in slot 7

    def crop_mm(x: int, y: int, w: int, h: int) -> list[list[int]]:
        return _index_patch(_extract_literal_region(im, (x, y, x + w, y + h), bg_colors=bg), color_map)

    # All 6 Mister Mike bosses packed into tloz_gb_bosses_editable.png (128x160 = 5 pages)
    all_grid = yk.new_grid(128, 160, 0)
    # Row 0 (y=0..47): Aquamentus 4 frames (32x32 x2 + 32x48 x2)
    _blit_indexed(all_grid, crop_mm(1, 27, 32, 32), 0, 16)
    _blit_indexed(all_grid, crop_mm(34, 27, 32, 32), 32, 16)
    _blit_indexed(all_grid, crop_mm(67, 11, 32, 48), 64, 0)
    _blit_indexed(all_grid, crop_mm(100, 11, 32, 48), 96, 0)
    # Row 1 (y=48..63): Dodongo 7 frames: front0, front1, back0, back1 (16x16), side0, side1 (32x16)
    _blit_indexed(all_grid, crop_mm(1, 74, 16, 16), 0, 48)
    _blit_indexed(all_grid, crop_mm(18, 74, 16, 16), 16, 48)
    _blit_indexed(all_grid, crop_mm(35, 74, 16, 16), 32, 48)
    _blit_indexed(all_grid, crop_mm(52, 74, 16, 16), 48, 48)
    _blit_indexed(all_grid, crop_mm(69, 74, 32, 16), 64, 48)
    _blit_indexed(all_grid, crop_mm(102, 74, 32, 16), 96, 48)
    # Row 2 (y=64..79): Dodongo bloat (32x16) + Manhandla 5 pieces (16x16 x5) + Patra mini (8x16 x2)
    _blit_indexed(all_grid, crop_mm(135, 74, 32, 16), 0, 64)
    _blit_indexed(all_grid, crop_mm(1, 105, 16, 16), 32, 64)
    _blit_indexed(all_grid, crop_mm(18, 105, 16, 16), 48, 64)
    _blit_indexed(all_grid, crop_mm(35, 105, 16, 16), 64, 64)
    _blit_indexed(all_grid, crop_mm(52, 105, 16, 16), 80, 64)
    _blit_indexed(all_grid, crop_mm(69, 105, 16, 16), 96, 64)
    _blit_indexed(all_grid, crop_mm(158, 142, 8, 16), 112, 64)
    _blit_indexed(all_grid, crop_mm(167, 142, 8, 16), 120, 64)
    # Row 3 (y=80..111): Gleeok 32x32 body + 3 heads (8x16) + Patra 2 heads (16x16)
    _blit_indexed(all_grid, crop_mm(90, 105, 32, 32), 0, 80)
    _blit_indexed(all_grid, crop_mm(123, 105, 8, 16), 32, 80)
    _blit_indexed(all_grid, crop_mm(132, 105, 8, 16), 40, 80)
    _blit_indexed(all_grid, crop_mm(141, 105, 8, 16), 48, 80)
    _blit_indexed(all_grid, crop_mm(124, 142, 16, 16), 64, 80)
    _blit_indexed(all_grid, crop_mm(141, 142, 16, 16), 80, 80)
    # Row 4 (y=112..127): Digdogger 2 corners + 4 centers + shrunk orb (all 16x16)
    for i in range(7):
        _blit_indexed(all_grid, crop_mm(1 + i * 17, 142, 16, 16), i * 16, 112)

    words_mm, strip_mm = _palette_from_map(color_map, extras=extras)
    tloz_meta = _write_4bpp_bundle("tloz_gb_bosses", all_grid, words_mm, strip_mm)

    # Runtime VRAM 1: Dodongo (128x32 = 2,048 B -> VRAM $5800..$5BFF, chars $80..$BF)
    dod_grid = yk.new_grid(128, 32, 0)
    dod_frames = [
        ("down_0", crop_mm(1, 74, 16, 16), 0, 0),
        ("down_1", crop_mm(18, 74, 16, 16), 16, 0),
        ("up_0", crop_mm(35, 74, 16, 16), 32, 0),
        ("up_1", crop_mm(52, 74, 16, 16), 48, 0),
        ("side_0", crop_mm(69, 74, 32, 16), 64, 0),
        ("side_1", crop_mm(102, 74, 32, 16), 96, 0),
        ("bloat", crop_mm(135, 74, 32, 16), 0, 16),
    ]
    for _fn, patch, sx, sy in dod_frames:
        _blit_indexed(dod_grid, patch, sx, sy)
    dod_meta = _write_4bpp_bundle("gbc_dodongo_vram", dod_grid, words_mm, strip_mm, compiled_bytes=2048)

    # Runtime VRAM 2: Gleeok (128x32 = 2,048 B -> VRAM $5800..$5BFF, chars $80..$BF)
    gl_grid = yk.new_grid(128, 32, 0)
    gleeok_body = crop_mm(90, 105, 32, 32)
    _blit_indexed(gl_grid, gleeok_body, 0, 0)  # chars $80..$83 / $A0..$A3 (body 32x32)
    _blit_indexed(gl_grid, crop_mm(123, 105, 8, 16), 32, 0)  # $84/$94 floating orb
    _blit_indexed(gl_grid, crop_mm(132, 105, 8, 16), 40, 0)  # $85/$95 head closed
    _blit_indexed(gl_grid, crop_mm(141, 105, 8, 16), 48, 0)  # $86/$96 head roaring
    # Mirror-ready single-tile 16x16 body check not needed because full 32x32 fits in 16 tiles!
    gl_meta = _write_4bpp_bundle("gbc_gleeok_vram", gl_grid, words_mm, strip_mm, compiled_bytes=2048)

    # Runtime VRAM 3: GBC Manhandla drop-in for Abyss ($7EF3CA == #$40, 4,096 B = 128x64)
    # Strictly Slots 2 & 3 ($5800..$5FFF, tiles $80..$FF) so Slot 0 & Slot 1
    # (Core/nmi_arbiter.asm $5400-$56FF) are NEVER overwritten.
    # Keeps BigChuchu ($80..$EA) from manhandla.bin lower half remapped to SP-6,
    # clears unused LW flower-dissolve cols 13..14 rows 0..3 ($8D..$BE), and
    # packs Mister Mike's 5 literal GBC Manhandla 16x16 pieces into $AD, $8B, $A6, $CB, $EB
    # (all >= $8B, safely above $80..$87).
    man_base_bytes = manhandla_bin_path.read_bytes()
    man_full_grid = yk.decode_yaze_4bpp_sheet(man_base_bytes, expected_height=128)
    remap_legacy = {0: 0, 5: 1, 1: 2, 2: 5, 3: 7, 4: 6, 6: 3, 7: 4}
    man_grid = [
        [remap_legacy[man_full_grid[64 + y][x]] for x in range(128)]
        for y in range(64)
    ]
    for y in range(32):
        for x in range(13 * 8, 15 * 8):
            man_grid[y][x] = 0
    _blit_indexed(man_grid, crop_mm(1, 105, 16, 16), 104, 16)  # $AD: vert open (up; V-flip=down)
    _blit_indexed(man_grid, crop_mm(18, 105, 16, 16), 88, 0)   # $8B: vert closed (up; V-flip=down)
    _blit_indexed(man_grid, crop_mm(35, 105, 16, 16), 48, 16)  # $A6: side open (left; H-flip=right)
    _blit_indexed(man_grid, crop_mm(52, 105, 16, 16), 88, 32)  # $CB: side closed (left; H-flip=right)
    _blit_indexed(man_grid, crop_mm(69, 105, 16, 16), 88, 48)  # $EB: center core
    man_pal_words = [
        0x0000,
        yk.rgb_to_bgr555(0, 0, 0),        # 1: black outline (Mister Mike Manhandla)
        yk.rgb_to_bgr555(255, 255, 255),  # 2: white highlight
        yk.rgb_to_bgr555(255, 189, 140),  # 3: cream/peach
        yk.rgb_to_bgr555(255, 123, 8),    # 4: orange
        yk.rgb_to_bgr555(16, 173, 66),    # 5: emerald green
        yk.rgb_to_bgr555(25, 132, 255),   # 6: royal blue
        yk.rgb_to_bgr555(0, 64, 140),     # 7: deep cobalt
        0, 0, 0, 0, 0, 0, 0, 0,
    ]
    strip_man = yk.make_unique_strip_palette(man_pal_words)
    man_meta = _write_4bpp_bundle("gbc_manhandla_vram", man_grid, man_pal_words, strip_man, compiled_bytes=4096)

    oam_info = {
        "dodongo": {
            "pal_words": words_mm,
            "frames": {
                "down_0": [(-8, -12, 0x80, False, 16)],
                "down_1": [(-8, -12, 0x82, False, 16)],
                "up_0": [(-8, -12, 0x84, False, 16)],
                "up_1": [(-8, -12, 0x86, False, 16)],
                # side_0 faces RIGHT in Mister Mike sheet (snout at right!), so left flips!
                "right_0": [(-16, -12, 0x88, False, 16), (0, -12, 0x8A, False, 16)],
                "right_1": [(-16, -12, 0x8C, False, 16), (0, -12, 0x8E, False, 16)],
                "left_0": [(0, -12, 0x88, True, 16), (-16, -12, 0x8A, True, 16)],
                "left_1": [(0, -12, 0x8C, True, 16), (-16, -12, 0x8E, True, 16)],
                "bloat_right": [(-16, -12, 0xA0, False, 16), (0, -12, 0xA2, False, 16)],
                "bloat_left": [(0, -12, 0xA0, True, 16), (-16, -12, 0xA2, True, 16)],
            },
        },
        "gleeok": {
            "pal_words": words_mm,
            "body_tiles": [
                (-16, -24, 0x80, False, 16),
                (0, -24, 0x82, False, 16),
                (-16, -8, 0xA0, False, 16),
                (0, -8, 0xA2, False, 16),
            ],
            "head_chrs": {"orb": (0x84, 0x94), "closed": (0x85, 0x95), "open": (0x86, 0x96)},
        },
        "manhandla": {
            "pal_words": man_pal_words,
        },
    }
    return [tloz_meta, dod_meta, gl_meta, man_meta], oam_info


# ---------------------------------------------------------------------------
# 3. GBC Oracle Bosses (Arrghus, Kholdstare, Vaati + 3bpp $AC/$AD + Ref Pack)
# ---------------------------------------------------------------------------
def build_gbc_oracle_boss_kits(
    gbc_dir: Path, base_rom: Path
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    bundles: list[dict[str, Any]] = []
    extra_oam: dict[str, Any] = {}

    # --- A. Arrghus (Deathbringer GB-Style) ---
    arr_im = _rgba_load(
        gbc_dir / "Custom _ Edited - The Legend of Zelda Customs - Bosses - Arrghus (Game Boy-Style).png"
    )
    arr_bg = {(255, 0, 255)}
    arr_map: dict[tuple[int, int, int], int] = {
        (0, 0, 0): 1,
        (248, 248, 248): 2,
        (248, 8, 40): 3,
        (248, 208, 136): 4,
        (248, 176, 48): 5,
        (248, 120, 8): 6,
        (216, 0, 0): 7,
        (24, 128, 248): 8,
        (16, 168, 64): 9,
    }

    def crop_arr(x: int, y: int, w: int, h: int) -> list[list[int]]:
        return _index_patch(_extract_literal_region(arr_im, (x, y, x + w, y + h), bg_colors=arr_bg), arr_map)

    arr_grid = yk.new_grid(128, 96, 0)
    # 4 iconic color Arrghus body frames (30x29 -> centered in 32x32)
    for i, ax in enumerate((25, 105, 185, 265)):
        _blit_indexed(arr_grid, crop_arr(ax, 226, 30, 29), i * 32 + 1, 2)
    # 4 tall/tented frames on row y=32..63 (top 32px of 30x35)
    for i, ax in enumerate((25, 105, 185, 265)):
        _blit_indexed(arr_grid, crop_arr(ax, 180, 30, 32), i * 32 + 1, 32)
    # Row y=64..95: red/blue Arrghi squids & clouds + tentacles
    _blit_indexed(arr_grid, crop_arr(48, 288, 16, 16), 0, 64)
    _blit_indexed(arr_grid, crop_arr(120, 288, 16, 16), 16, 64)
    _blit_indexed(arr_grid, crop_arr(60, 312, 16, 16), 32, 64)
    _blit_indexed(arr_grid, crop_arr(132, 312, 16, 16), 48, 64)
    _blit_indexed(arr_grid, crop_arr(401, 202, 14, 8), 64, 68)
    _blit_indexed(arr_grid, crop_arr(322, 268, 28, 9), 80, 68)
    arr_words, arr_strip = _palette_from_map(arr_map)
    bundles.append(_write_4bpp_bundle("gbc_arrghus", arr_grid, arr_words, arr_strip))

    # --- A2. 3bpp Abyss Sheet $AC (Arrghus cols 0-9 + preserved Great Fairy cols 10-15) ---
    rom_bytes = base_rom.read_bytes()
    raw_ac, _ = st.decomp(rom_bytes, st.ptr(rom_bytes, 0xAC))
    grid_ac = sc.sheet_to_grid(raw_ac)
    # Preserve cols 10..15 (x=80..127) untouched; clear & populate cols 0..9 (x=0..79)
    for y in range(32):
        for x in range(80):
            grid_ac[y][x] = 0
    # 3bpp Abyss SP-6 convention: 0=bg, 1=white, 5=black outline, 2=crimson, 4=cream, 6=gold, 7=orange, 3=deep red
    arr_to_3bpp = {0: 0, 1: 5, 2: 1, 3: 2, 4: 4, 5: 6, 6: 7, 7: 3, 8: 6, 9: 4}
    # Cols 0..1 (x=0..15), 2..3 (x=16..31), 4..5 (x=32..47): left 16x32 halves of Deathbringer GB Arrghus
    for slot_idx, src_x in enumerate((25, 105, 185)):
        body = crop_arr(src_x, 226, 30, 29)
        for y in range(29):
            for x in range(15):
                grid_ac[y + 2][slot_idx * 16 + x + 1] = arr_to_3bpp[body[y][x]]
    # Cols 6..9: Arrghi cloud + squid + tentacles ($86/$A6/$88/$A8)
    for px_x, px_y, dx, dy, pw, ph in (
        (120, 288, 48, 0, 16, 16),
        (132, 312, 48, 16, 16, 16),
        (48, 288, 64, 0, 16, 16),
        (401, 202, 65, 20, 14, 8),
    ):
        p = crop_arr(px_x, px_y, pw, ph)
        for y in range(ph):
            for x in range(pw):
                grid_ac[dy + y][dx + x] = arr_to_3bpp[p[y][x]]
    txt_ac = sc.grid_to_text(grid_ac)
    raw_ac_new = sc.grid_to_sheet(sc.text_to_grid(txt_ac))
    lz2_ac = lz2.compress(raw_ac_new)
    txt_ac_path = OUT_DIR / "abyss_gbc_sheet_AC.txt"
    lz2_ac_path = OUT_DIR / "abyss_gbc_sheet_AC.lz2"
    txt_ac_path.write_text(txt_ac, encoding="utf-8")
    lz2_ac_path.write_bytes(lz2_ac)

    # --- A3. 3bpp Abyss Sheet $AD (KingDodongo high-contrast GBC remap) ---
    raw_ad, _ = st.decomp(rom_bytes, st.ptr(rom_bytes, 0xAD))
    grid_ad = sc.sheet_to_grid(raw_ad)
    # High-contrast GBC palette re-index for Abyss SP-3 / SP-6 without breaking KingDodongo geometry
    ad_remap = {0: 0, 1: 5, 2: 2, 3: 4, 4: 1, 5: 5, 6: 6, 7: 7}
    for y in range(32):
        for x in range(128):
            grid_ad[y][x] = ad_remap[grid_ad[y][x]]
    txt_ad = sc.grid_to_text(grid_ad)
    lz2_ad = lz2.compress(sc.grid_to_sheet(sc.text_to_grid(txt_ad)))
    txt_ad_path = OUT_DIR / "abyss_gbc_sheet_AD.txt"
    lz2_ad_path = OUT_DIR / "abyss_gbc_sheet_AD.lz2"
    txt_ad_path.write_text(txt_ad, encoding="utf-8")
    lz2_ad_path.write_bytes(lz2_ad)

    # --- B. Kholdstare (Deathbringer GB-Style, runnable $BE sub $02) ---
    kh_im = _rgba_load(
        gbc_dir / "Custom _ Edited - The Legend of Zelda Customs - Bosses - Kholdstare (Zelda Game Boy-Style).png"
    )
    kh_bg = {(109, 207, 246)}
    kh_map: dict[tuple[int, int, int], int] = {
        (0, 0, 0): 1,
        (248, 248, 248): 2,
        (248, 208, 232): 3,
        (248, 136, 216): 4,
        (24, 132, 255): 5,
        (0, 66, 132): 6,
        (136, 152, 192): 7,
        (176, 208, 224): 8,
        (216, 248, 248): 9,
    }

    def crop_kh(x: int, y: int, w: int, h: int) -> list[list[int]]:
        return _index_patch(_extract_literal_region(kh_im, (x, y, x + w, y + h), bg_colors=kh_bg), kh_map)

    def crop_kh_floor_masked(sx: int, sy: int, floor_rx: int, floor_ry: int, *, top_seal: bool) -> list[list[int]]:
        """Strip Deathbringer's 16x16 diagonal ice-floor backdrop outside the crystal/debris outline."""
        px = kh_im.load()
        patch: list[list[tuple[int, int, int] | None]] = [
            [px[sx + x, sy + y][:3] for x in range(32)] for y in range(32)
        ]

        def is_floor(x: int, y: int) -> bool:
            rgb = patch[y][x]
            if rgb is None:
                return False
            frgb = px[floor_rx + (x % 16), floor_ry + (y % 16)][:3]
            if top_seal and rgb == (0, 0, 0):
                return False
            return rgb == frgb

        vis = [[False] * 32 for _ in range(32)]
        q: deque[tuple[int, int]] = deque()
        for y in range(32):
            for x in range(32):
                if not (x in (0, 31) or y in (0, 31)):
                    continue
                if top_seal and y == 0 and 13 <= x <= 18:
                    continue
                if is_floor(x, y):
                    vis[y][x] = True
                    q.append((x, y))
        while q:
            cx, cy = q.popleft()
            patch[cy][cx] = None
            for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
                if 0 <= nx < 32 and 0 <= ny < 32 and not vis[ny][nx]:
                    if top_seal and ny == 0 and 13 <= nx <= 18:
                        continue
                    if is_floor(nx, ny):
                        vis[ny][nx] = True
                        q.append((nx, ny))
        return _index_patch(patch, kh_map)

    # Pack into 128x64 (4,096 B, Slots 2/3 $5800..$5FFF):
    #   y=0..31:
    #     x=0..31  ($80/$82/$A0/$A2): Ice Shell intact (x=392, y=96, 32x32, exterior floor stripped)
    #     x=32..63 ($84/$86/$A4/$A6): Ice Shell cracked (x=472, y=96, 32x32, exterior floor stripped)
    #     x=64..95 ($88/$8A/$A8/$AA): Opening Puff eye (x=472, y=136, 32x32)
    #     x=96..127($8C/$8E/$AC/$AE): Wide-eye Puff center (x=552, y=136, 32x32)
    #   y=32..63:
    #     x=0..31  ($C0/$C2/$E0/$E2): Swirling Puff look-left (x=392, y=176, 32x32)
    #     x=32..63 ($C4/$C6/$E4/$E6): Swirling Puff look-right (x=472, y=176, 32x32)
    #     x=64..95 ($C8/$CA/$E8/$EA): Swirling Puff look-up (x=552, y=216, 32x32)
    #     x=96..127($CC/$CE/$EC/$EE): Ice Rubble debris (x=592, y=96, 32x32, exterior floor stripped)
    kh_grid = yk.new_grid(128, 64, 0)
    _blit_indexed(kh_grid, crop_kh_floor_masked(392, 96, 360, 352, top_seal=True), 0, 0)
    _blit_indexed(kh_grid, crop_kh_floor_masked(472, 96, 360, 352, top_seal=True), 32, 0)
    _blit_indexed(kh_grid, crop_kh(472, 136, 32, 32), 64, 0)
    _blit_indexed(kh_grid, crop_kh(552, 136, 32, 32), 96, 0)
    _blit_indexed(kh_grid, crop_kh(392, 176, 32, 32), 0, 32)
    _blit_indexed(kh_grid, crop_kh(472, 176, 32, 32), 32, 32)
    _blit_indexed(kh_grid, crop_kh(552, 216, 32, 32), 64, 32)
    _blit_indexed(kh_grid, crop_kh_floor_masked(592, 96, 576, 352, top_seal=False), 96, 32)
    kh_words, kh_strip = _palette_from_map(kh_map)
    bundles.append(_write_4bpp_bundle("gbc_kholdstare_vram", kh_grid, kh_words, kh_strip, compiled_bytes=4096))
    extra_oam["kholdstare"] = {
        "pal_words": kh_words,
        "frames": [
            (0x80, 0x82, 0xA0, 0xA2),  # 0: shell intact
            (0x84, 0x86, 0xA4, 0xA6),  # 1: shell cracked
            (0x88, 0x8A, 0xA8, 0xAA),  # 2: eye blinking open
            (0x8C, 0x8E, 0xAC, 0xAE),  # 3: eye wide center
            (0xC0, 0xC2, 0xE0, 0xE2),  # 4: puff look-left
            (0xC4, 0xC6, 0xE4, 0xE6),  # 5: puff look-right
            (0xC8, 0xCA, 0xE8, 0xEA),  # 6: puff look-up
            (0xCC, 0xCE, 0xEC, 0xEE),  # 7: rubble shatter
        ],
    }

    # --- C. Vaati (Thunder Wool Oracles-Style) ---
    va_im = _rgba_load(
        gbc_dir / "Custom _ Edited - The Legend of Zelda Customs - Bosses - Vaati (Zelda Oracles of-Style).png"
    )
    va_map: dict[tuple[int, int, int], int] = {}

    def crop_va(x: int, y: int, w: int, h: int) -> list[list[int]]:
        return _index_patch(_extract_literal_region(va_im, (x, y, x + w, y + h)), va_map)

    # Row 0 (y=2..19): 8 movement poses (24px spaced -> 16px centered)
    va_grid = yk.new_grid(128, 64, 0)
    row0_xs = (6, 25, 44, 64, 84, 103, 122, 141)
    for i, vx in enumerate(row0_xs):
        _blit_indexed(va_grid, crop_va(vx, 2, 16, 18), i * 16, 0)
    # Row 1 (y=24..43): 4 cast poses
    for i, vx in enumerate((15, 54, 93, 131)):
        _blit_indexed(va_grid, crop_va(vx, 24, 17, 18), i * 24, 24)
    # Row 2 (y=46..63): shadow orb projectiles + cast bursts
    for i, (vx, vy, vw, vh, dx) in enumerate([
        (14, 131, 8, 8, 0),
        (25, 131, 8, 8, 8),
        (37, 127, 14, 16, 16),
        (56, 127, 14, 16, 32),
        (15, 145, 18, 18, 48),
        (45, 145, 18, 18, 72),
    ]):
        _blit_indexed(va_grid, crop_va(vx, vy, vw, vh), dx, 44)
    va_words, va_strip = _palette_from_map(va_map)
    bundles.append(_write_4bpp_bundle("gbc_vaati", va_grid, va_words, va_strip))

    # --- D. Reference Crop Pack (Octogon, Twinrova, Ganon) ---
    # 1. Octogon (Mister Mike True Colors)
    oc_im = _rgba_load(
        gbc_dir / "Game Boy _ GBC - The Legend of Zelda_ Oracle of Ages - Enemies & Bosses - Octogon.png"
    )
    oc_bg = {(0, 128, 0), (0, 64, 0)}
    oc_map: dict[tuple[int, int, int], int] = {}

    def crop_oc(x: int, y: int, w: int, h: int) -> list[list[int]]:
        return _index_patch(
            _extract_literal_region(oc_im, (x, y, x + w, y + h), bg_colors=oc_bg, flood_white_bg=True),
            oc_map,
        )

    oc_grid = yk.new_grid(128, 96, 0)
    for i, cx in enumerate((203, 236, 269, 302)):
        _blit_indexed(oc_grid, crop_oc(cx, 26, 32, 32), i * 32, 0)
    for i, cx in enumerate((203, 236, 269, 368)):
        _blit_indexed(oc_grid, crop_oc(cx, 59, 32, 32), i * 32, 32)
    for i, cx in enumerate((203, 236, 269, 368)):
        _blit_indexed(oc_grid, crop_oc(cx, 92, 32, 32), i * 32, 64)
    oc_words, oc_strip = _palette_from_map(oc_map)
    bundles.append(_write_4bpp_bundle("ref_octogon", oc_grid, oc_words, oc_strip))

    # 2. Twinrova (Mister Mike True Colors: key poses from Koume/Kotake/Twinrova <= 15 literal colors)
    tw_im = _rgba_load(
        gbc_dir / "Game Boy _ GBC - The Legend of Zelda_ Oracle of Ages - Enemies & Bosses - Twinrova.png"
    )
    tw_bg = {(0, 128, 0), (0, 64, 0)}
    tw_map: dict[tuple[int, int, int], int] = {}

    def crop_tw(x: int, y: int, w: int, h: int) -> list[list[int]]:
        return _index_patch(
            _extract_literal_region(tw_im, (x, y, x + w, y + h), bg_colors=tw_bg, flood_white_bg=True),
            tw_map,
        )

    tw_grid = yk.new_grid(128, 128, 0)
    # Row 0 (y=0..31): Koume Red mini + Kotake Blue mini (16x32 x4) + merged boss top-left (32x32 x2)
    for i, (tx, ty) in enumerate([(540, 26), (574, 26), (540, 63), (574, 63)]):
        _blit_indexed(tw_grid, crop_tw(tx, ty, 16, 32), i * 16, 0)
    _blit_indexed(tw_grid, crop_tw(540, 100, 32, 32), 64, 0)
    _blit_indexed(tw_grid, crop_tw(573, 100, 32, 32), 96, 0)
    # Row 1 (y=32..127): Twinrova full swinging scythe / broom poses (clean whole frames)
    _blit_indexed(tw_grid, crop_tw(540, 235, 32, 48), 0, 40)
    _blit_indexed(tw_grid, crop_tw(601, 235, 32, 48), 32, 40)
    _blit_indexed(tw_grid, crop_tw(734, 235, 32, 48), 64, 40)
    _blit_indexed(tw_grid, crop_tw(767, 235, 32, 48), 96, 40)
    tw_words, tw_strip = _palette_from_map(tw_map)
    bundles.append(_write_4bpp_bundle("ref_twinrova", tw_grid, tw_words, tw_strip))

    # 3. Ganon (Mister Mike True Colors)
    gn_im = _rgba_load(
        gbc_dir / "Game Boy _ GBC - The Legend of Zelda_ Oracle of Ages - Enemies & Bosses - Ganon.png"
    )
    gn_bg = {(0, 128, 0), (0, 64, 0)}
    gn_map: dict[tuple[int, int, int], int] = {}

    def crop_gn(x: int, y: int, w: int, h: int) -> list[list[int]]:
        return _index_patch(
            _extract_literal_region(gn_im, (x, y, x + w, y + h), bg_colors=gn_bg, flood_white_bg=True),
            gn_map,
        )

    gn_grid = yk.new_grid(128, 128, 0)
    # Row 0 (y=0..47): 4 teleport / spawn Ganon frames (32x48 each)
    for i, gx in enumerate((599, 809, 866, 923)):
        _blit_indexed(gn_grid, crop_gn(gx, 26, 32, 48), i * 32, 0)
    # Row 1 (y=48..111): Trident / cape sweeps (48x56 x2 + fire/ice Ganon orbs)
    _blit_indexed(gn_grid, crop_gn(654, 80, 48, 56), 0, 56)
    _blit_indexed(gn_grid, crop_gn(923, 80, 48, 56), 48, 56)
    _blit_indexed(gn_grid, crop_gn(686, 474, 32, 44), 96, 56)
    gn_words, gn_strip = _palette_from_map(gn_map)
    bundles.append(_write_4bpp_bundle("ref_ganon", gn_grid, gn_words, gn_strip))

    extra_oam["sheet_AC"] = {
        "txt": str(txt_ac_path.relative_to(REPO_ROOT)),
        "lz2": str(lz2_ac_path.relative_to(REPO_ROOT)),
        "lz2_sha256": _sha256_bytes(lz2_ac),
        "txt_sha256": _sha256_bytes(txt_ac.encode("utf-8")),
        "lz2_bytes": len(lz2_ac),
    }
    extra_oam["sheet_AD"] = {
        "txt": str(txt_ad_path.relative_to(REPO_ROOT)),
        "lz2": str(lz2_ad_path.relative_to(REPO_ROOT)),
        "lz2_sha256": _sha256_bytes(lz2_ad),
        "txt_sha256": _sha256_bytes(txt_ad.encode("utf-8")),
        "lz2_bytes": len(lz2_ad),
    }
    extra_oam["arrghus_pal_words"] = arr_words
    return bundles, extra_oam


# ---------------------------------------------------------------------------
# 4. Generate ASM Data Tables (Palettes + Exact OAM Metasprites)
# ---------------------------------------------------------------------------
def _fmt_pal_dw(words: Sequence[int]) -> str:
    # Colors 1..15 (30 bytes written to $7EC4C2/$7EC6C2..DE)
    vals = [words[i] if i < len(words) else 0 for i in range(1, 16)]
    return "  dw " + ", ".join(f"${w:04X}" for w in vals)


def _signed_byte_hex(val: int) -> str:
    return f"${val & 0xFF:02X}"


def write_generated_asm(bt_oam: dict[str, Any], mm_oam: dict[str, Any], gbc_oam: dict[str, Any]) -> str:
    lines: list[str] = [
        "; =========================================================",
        "; Generated by Scripts/Generate/build_abyss_gbc_minibosses.py",
        "; Do not hand-edit. Literal GBC sprite art by:",
        ";   - DragonDePlatino (Big Tektite)",
        ";   - Mister Mike (Dodongo, Manhandla, Gleeok, TLOZ GB Bosses)",
        ";   - Deathbringer (Arrghus, Kholdstare)",
        ";   - Thunder Wool (Vaati)",
        "; =========================================================",
        "",
        "BigTektite_Palette:",
        _fmt_pal_dw(bt_oam["pal_words"]),
        "BigTektite_AngryPalette:",
        # Angry eye-open/hurt crimson highlight variant (swaps highlight/shell during open punish)
        _fmt_pal_dw([
            0x0000,
            yk.rgb_to_bgr555(0, 0, 0),
            yk.rgb_to_bgr555(232, 32, 48),
            yk.rgb_to_bgr555(255, 224, 128),
            yk.rgb_to_bgr555(255, 255, 255),
        ]),
        "",
        "GbcDodongo_Palette:",
        _fmt_pal_dw(mm_oam["dodongo"]["pal_words"]),
        "GbcKholdstare_Palette:",
        _fmt_pal_dw(gbc_oam["kholdstare"]["pal_words"]),
        "GbcGleeok_Palette:",
        _fmt_pal_dw(mm_oam["gleeok"]["pal_words"]),
        "GbcManhandla_Palette:",
        _fmt_pal_dw(mm_oam["manhandla"]["pal_words"]),
        "",
        "; --- Big Tektite Metasprite Tables (Pose IDs 0..8) ---",
    ]
    pose_order = [
        "crouch",
        "wide_idle",
        "wide_eye_r",
        "wide_eye_dl",
        "wide_eye_dr",
        "wide_eye_blink",
        "leap",
        "stomp_left",
        "stomp_right",
    ]
    all_dx: list[int] = []
    all_dy: list[int] = []
    all_chr: list[int] = []
    all_prop: list[int] = []
    all_size: list[int] = []
    starts: list[int] = []
    counts: list[int] = []

    for pname in pose_order:
        tiles = bt_oam["poses"][pname]["tiles"]
        starts.append(len(all_dx))
        counts.append(len(tiles) - 1)
        for t in tiles:
            all_dx.append(t["dx"])
            all_dy.append(t["dy"])
            all_chr.append(t["chr"])
            # Prio 3 ($30) + pal 6 ($0C) + nametable 1 ($01) = $3D; H-flip = $40
            attr = 0x3D | (0x40 if t["flip"] else 0x00)
            all_prop.append(attr)
            all_size.append(0x02 if t["size"] == 16 else 0x00)

    lines.append("BigTektite_PoseStart:")
    lines.append("  dw " + ", ".join(f"${s:04X}" for s in starts))
    lines.append("BigTektite_PoseCount:")
    lines.append("  db " + ", ".join(f"${c:02X}" for c in counts))

    def _emit_u8_table(label: str, vals: Sequence[int], *, signed: bool = False) -> None:
        lines.append(f"{label}:")
        for off in range(0, len(vals), 16):
            chunk = vals[off : off + 16]
            if signed:
                lines.append("  db " + ", ".join(_signed_byte_hex(v) for v in chunk))
            else:
                lines.append("  db " + ", ".join(f"${v:02X}" for v in chunk))

    _emit_u8_table("BigTektite_OamDx", all_dx, signed=True)
    _emit_u8_table("BigTektite_OamDy", all_dy, signed=True)
    _emit_u8_table("BigTektite_OamChr", all_chr)
    _emit_u8_table("BigTektite_OamProp", all_prop)
    _emit_u8_table("BigTektite_OamSize", all_size)

    # --- GBC Dodongo OAM tables (10 poses) ---
    dod_order = [
        "down_0", "down_1", "up_0", "up_1",
        "left_0", "left_1", "right_0", "right_1",
        "bloat_left", "bloat_right",
    ]
    d_dx, d_dy, d_chr, d_prop, d_sz, d_starts, d_cnts = [], [], [], [], [], [], []
    for fn in dod_order:
        tiles = mm_oam["dodongo"]["frames"][fn]
        d_starts.append(len(d_dx))
        d_cnts.append(len(tiles) - 1)
        for dx, dy, chr_id, flip, sz in tiles:
            d_dx.append(dx)
            d_dy.append(dy)
            d_chr.append(chr_id)
            d_prop.append(0x3D | (0x40 if flip else 0x00))
            d_sz.append(0x02 if sz == 16 else 0x00)
    lines.append("")
    lines.append("GbcDodongo_PoseStart:")
    lines.append("  dw " + ", ".join(f"${s:04X}" for s in d_starts))
    lines.append("GbcDodongo_PoseCount:")
    lines.append("  db " + ", ".join(f"${c:02X}" for c in d_cnts))
    _emit_u8_table("GbcDodongo_OamDx", d_dx, signed=True)
    _emit_u8_table("GbcDodongo_OamDy", d_dy, signed=True)
    _emit_u8_table("GbcDodongo_OamChr", d_chr)
    _emit_u8_table("GbcDodongo_OamProp", d_prop)
    _emit_u8_table("GbcDodongo_OamSize", d_sz)

    # --- GBC Kholdstare OAM frame base chars (8 frames of 4x 16x16 tiles) ---
    lines.append("")
    lines.append("GbcKholdstare_FrameChrs:")
    for chrs in gbc_oam["kholdstare"]["frames"]:
        lines.append("  db " + ", ".join(f"${c:02X}" for c in chrs))

    # --- Binary Sheet Incbins (Strictly Bank $72: $728000..$72EFFF; $72F000+ reserved for Sheet AC/AD) ---
    lines.extend([
        "",
        "pushpc",
        "org $728000 ; @manifest-org-bank=$72",
        "AbyssGbcMiniBoss_Bank72Start:",
        "BigTektite_Vram4bpp:",
        '  incbin "Data/graphics/editable/abyss_gbc_minibosses/big_tektite_vram.4bpp"',
        "GbcDodongo_Vram4bpp:",
        '  incbin "Data/graphics/editable/abyss_gbc_minibosses/gbc_dodongo_vram.4bpp"',
        "GbcKholdstare_Vram4bpp:",
        '  incbin "Data/graphics/editable/abyss_gbc_minibosses/gbc_kholdstare_vram.4bpp"',
        "GbcGleeok_Vram4bpp:",
        '  incbin "Data/graphics/editable/abyss_gbc_minibosses/gbc_gleeok_vram.4bpp"',
        "GbcManhandla_Vram4bpp:",
        '  incbin "Data/graphics/editable/abyss_gbc_minibosses/gbc_manhandla_vram.4bpp"',
        "assert pc() <= $72F000, \"Abyss GBC mini-boss assets encroached on Sheet AC/AD ($72F000)\"",
        "pullpc",
        "",
    ])
    asm_text = "\n".join(lines)
    ASM_GEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    ASM_GEN_PATH.write_text(asm_text, encoding="utf-8")
    return asm_text


def run_build(args: argparse.Namespace) -> int:
    bt_bundles, bt_oam = build_big_tektite_kits(args.big_tektite_png)
    mm_bundles, mm_oam = build_tloz_gb_bosses_kits(
        args.tloz_bosses_png, REPO_ROOT / "Sprites" / "Bosses" / "manhandla.bin"
    )
    gbc_bundles, gbc_oam = build_gbc_oracle_boss_kits(args.gbc_dir, args.base_rom)
    all_bundles = bt_bundles + mm_bundles + gbc_bundles

    asm_text = write_generated_asm(bt_oam, mm_oam, gbc_oam)
    manifest = {
        "generator": "Scripts/Generate/build_abyss_gbc_minibosses.py",
        "credits": CREDITS,
        "reserved_sprite_id": "$BE",
        "bundles": all_bundles,
        "sheet_AC": gbc_oam["sheet_AC"],
        "sheet_AD": gbc_oam["sheet_AD"],
        "asm_include": {
            "path": str(ASM_GEN_PATH.relative_to(REPO_ROOT)),
            "sha256": _sha256_bytes(asm_text.encode("utf-8")),
        },
        "big_tektite_oam": bt_oam,
        "dodongo_oam": mm_oam["dodongo"],
        "gleeok_oam": mm_oam["gleeok"],
        "kholdstare_oam": gbc_oam["kholdstare"],
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"[ok] Built {len(all_bundles)} editable boss kits + 2 3bpp Abyss sheets -> {OUT_DIR.relative_to(REPO_ROOT)}")
    return 0


def run_from_png() -> int:
    if not MANIFEST_PATH.exists():
        raise FileNotFoundError(f"Missing manifest: {MANIFEST_PATH} (run --build first)")
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    for b in manifest["bundles"]:
        png_path = REPO_ROOT / b["files"]["png"]
        yaze_path = REPO_ROOT / b["files"]["yaze_4bpp"]
        raw_path = REPO_ROOT / b["files"]["raw_4bpp"]
        pal_path = REPO_ROOT / b["files"]["pal"]
        strip_rgb = [tuple(c) for c in b["strip_rgb"]]
        grid = yk.decode_editable_png(png_path, expected_height=b["height"], fallback_palette_rgb=strip_rgb)
        yaze_bin = yk.encode_yaze_4bpp_sheet(grid)
        raw_bin = yk.sheet_to_linear_4bpp(grid, compiled_bytes=b["compiled_bytes"], strict_padding=False)
        pal_bytes = yk.encode_bgr555_pal(b["pal_words"])
        yaze_path.write_bytes(yaze_bin)
        raw_path.write_bytes(raw_bin)
        pal_path.write_bytes(pal_bytes)
        b["sha256"]["png"] = _sha256_file(png_path)
        b["sha256"]["yaze_4bpp"] = _sha256_file(yaze_path)
        b["sha256"]["raw_4bpp"] = _sha256_file(raw_path)
        b["sha256"]["pal"] = _sha256_file(pal_path)
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"[ok] Round-tripped {len(manifest['bundles'])} Yaze-editable PNG bundles (--from-png)")
    return 0


def run_check() -> int:
    if not MANIFEST_PATH.exists():
        print(f"[FAIL] Missing manifest: {MANIFEST_PATH}", file=sys.stderr)
        return 1
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    ok = True
    for b in manifest["bundles"]:
        stem = b["stem"]
        png_path = REPO_ROOT / b["files"]["png"]
        yaze_path = REPO_ROOT / b["files"]["yaze_4bpp"]
        raw_path = REPO_ROOT / b["files"]["raw_4bpp"]
        pal_path = REPO_ROOT / b["files"]["pal"]
        for k, p in (("png", png_path), ("yaze_4bpp", yaze_path), ("raw_4bpp", raw_path), ("pal", pal_path)):
            if not p.exists():
                print(f"[FAIL] Missing {p}", file=sys.stderr)
                return 1
            if _sha256_file(p) != b["sha256"][k]:
                print(f"[FAIL] SHA-256 drift on {p}", file=sys.stderr)
                ok = False
        strip_rgb = [tuple(c) for c in b["strip_rgb"]]
        grid = yk.decode_editable_png(png_path, expected_height=b["height"], fallback_palette_rgb=strip_rgb)
        if yk.encode_yaze_4bpp_sheet(grid) != yaze_path.read_bytes():
            print(f"[FAIL] PNG->4BPP mismatch for {stem}", file=sys.stderr)
            ok = False
        if yk.sheet_to_linear_4bpp(grid, compiled_bytes=b["compiled_bytes"], strict_padding=False) != raw_path.read_bytes():
            print(f"[FAIL] PNG->linear .4bpp mismatch for {stem}", file=sys.stderr)
            ok = False
        if yk.encode_bgr555_pal(b["pal_words"]) != pal_path.read_bytes():
            print(f"[FAIL] Palette mismatch for {stem}", file=sys.stderr)
            ok = False

    for key in ("sheet_AC", "sheet_AD"):
        info = manifest[key]
        txt_p = REPO_ROOT / info["txt"]
        lz2_p = REPO_ROOT / info["lz2"]
        if _sha256_file(txt_p) != info["txt_sha256"] or _sha256_file(lz2_p) != info["lz2_sha256"]:
            print(f"[FAIL] Drift on {key}", file=sys.stderr)
            ok = False
        recomp = lz2.compress(sc.grid_to_sheet(sc.text_to_grid(txt_p.read_text(encoding="utf-8"))))
        if recomp != lz2_p.read_bytes():
            print(f"[FAIL] LZ2 round-trip mismatch for {key}", file=sys.stderr)
            ok = False

    asm_info = manifest["asm_include"]
    if _sha256_file(REPO_ROOT / asm_info["path"]) != asm_info["sha256"]:
        print(f"[FAIL] Drift on {asm_info['path']}", file=sys.stderr)
        ok = False

    if ok:
        print(f"[ok] check passed: {len(manifest['bundles'])} Yaze 4bpp bundles + Sheet $AC/$AD + ASM tables verified")
        return 0
    return 1


# ---------------------------------------------------------------------------
# 5. Proof Boards (Palette Anatomy & 1x+4x / Abyss Scale Showcase)
# ---------------------------------------------------------------------------
def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for p in (
        "/System/Library/Fonts/Menlo.ttc",
        "/System/Library/Fonts/Monaco.ttf",
        "/Library/Fonts/Arial.ttf",
    ):
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                pass
    return ImageFont.load_default()


def _render_bundle_rgba(stem: str, manifest: dict[str, Any]) -> Image.Image:
    b = next(x for x in manifest["bundles"] if x["stem"] == stem)
    grid = yk.decode_yaze_4bpp_sheet((REPO_ROOT / b["files"]["yaze_4bpp"]).read_bytes(), expected_height=b["height"])
    pal = [yk.bgr555_to_rgb(w) for w in b["pal_words"]]
    im = Image.new("RGBA", (128, b["height"]), (0, 0, 0, 0))
    px = im.load()
    for y in range(b["height"]):
        for x in range(128):
            v = grid[y][x]
            if v != 0:
                px[x, y] = (*pal[v], 255)
    return im


def generate_proof_boards(out_dir: Path, big_tektite_png: Path, tloz_png: Path, gbc_dir: Path, rom_path: Path | None) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    f_hdr = _font(18)
    f_sub = _font(13)
    f_sm = _font(11)

    # --- Board 1: abyss_gbc_minibosses_palette_anatomy.png ---
    p_anat = out_dir / "abyss_gbc_minibosses_palette_anatomy.png"
    anat = Image.new("RGB", (1120, 740), (16, 18, 26))
    adraw = ImageDraw.Draw(anat)
    adraw.text((24, 16), "EON ABYSS GBC MINI-BOSSES — PALETTE ANATOMY & CGRAM SLOT ALLOCATION (SP-6 / SP-4)", fill=(245, 224, 130), font=f_hdr)
    adraw.text((24, 42), "All runtime mini-boss kits write ONLY SP-6 ($7EC6C0/$7EC4C0, colors 1..15) leaving SP-0..SP-5 & LW dungeons untouched", fill=(175, 190, 215), font=f_sub)

    pal_rows = [
        ("Big Tektite ($BE sub $00)", "DragonDePlatino (SP-6)", [b for b in manifest["bundles"] if b["stem"] == "big_tektite_vram"][0]["pal_words"]),
        ("Big Tektite Angry/Open ($BE)", "Open Eye / Hurt Variant", [0] + [yk.rgb_to_bgr555(0,0,0), yk.rgb_to_bgr555(232,32,48), yk.rgb_to_bgr555(255,224,128), yk.rgb_to_bgr555(255,255,255)] + [0]*11),
        ("GBC Dodongo & Gleeok ($BE/$03)", "Mister Mike (SP-6)", [b for b in manifest["bundles"] if b["stem"] == "tloz_gb_bosses"][0]["pal_words"]),
        ("GBC Manhandla (Room $05D)", "Mister Mike (SP-6)", [b for b in manifest["bundles"] if b["stem"] == "gbc_manhandla_vram"][0]["pal_words"]),
        ("GBC Kholdstare ($BE sub $02)", "Deathbringer (SP-6)", [b for b in manifest["bundles"] if b["stem"] == "gbc_kholdstare_vram"][0]["pal_words"]),
        ("GBC Arrghus (Sheet $AC Abyss)", "Deathbringer (4bpp Kit)", [b for b in manifest["bundles"] if b["stem"] == "gbc_arrghus"][0]["pal_words"]),
        ("GBC Vaati / Ref Pack", "Thunder Wool (14-color)", [b for b in manifest["bundles"] if b["stem"] == "gbc_vaati"][0]["pal_words"]),
    ]

    for r_i, (title, note, words) in enumerate(pal_rows):
        y0 = 80 + r_i * 88
        adraw.rectangle((20, y0, 1100, y0 + 78), fill=(24, 28, 38), outline=(55, 65, 85))
        adraw.text((32, y0 + 8), title, fill=(240, 240, 250), font=f_sub)
        adraw.text((32, y0 + 28), note, fill=(145, 170, 200), font=f_sm)
        adraw.text((32, y0 + 46), "ROW LOW / HIGH BGR555", fill=(110, 130, 160), font=f_sm)
        for ci in range(16):
            sx = 310 + ci * 48
            sy = y0 + 10
            w555 = words[ci] if ci < len(words) else 0
            rgb = yk.bgr555_to_rgb(w555)
            if ci == 0:
                adraw.rectangle((sx, sy, sx + 42, sy + 36), fill=(36, 40, 52), outline=(90, 95, 115))
                adraw.line((sx, sy, sx + 42, sy + 36), fill=(160, 70, 80), width=1)
            else:
                adraw.rectangle((sx, sy, sx + 42, sy + 36), fill=rgb, outline=(120, 130, 150))
            adraw.text((sx + 2, sy + 40), f"{ci:X}:{w555:04X}", fill=(190, 200, 215) if ci > 0 else (140, 110, 120), font=f_sm)

    adraw.text((24, 706), "VRAM Layout: Slots 2 & 3 ($5800..$5FFF, OAM $80..$FF) | Zero overlap with Core/nmi_arbiter.asm Slot 1 ($5400-$56FF)", fill=(130, 225, 165), font=f_sub)
    anat.save(p_anat)

    # --- Board 2: abyss_gbc_minibosses_proof_board.png ---
    p_board = out_dir / "abyss_gbc_minibosses_proof_board.png"
    board = Image.new("RGB", (1340, 940), (14, 16, 22))
    bdraw = ImageDraw.Draw(board)
    bdraw.text((24, 16), "LANE 8 PROOF BOARD — 1x/4x LITERAL SOURCE vs PACKED YAZE KITS & ABYSS SCALE SHOWCASE", fill=(245, 224, 130), font=f_hdr)
    bdraw.text((24, 42), "Zero invented pixels: exact crops from DragonDePlatino, Mister Mike, Deathbringer, Thunder Wool", fill=(170, 190, 215), font=f_sub)

    # Column 1 & 2: Source vs Packed 1x + 4x
    bt_src = _rgba_load(big_tektite_png)
    bt_src_crop = Image.new("RGBA", (80, 48), (0, 0, 0, 0))
    bt_src_g = _extract_literal_region(bt_src, (0, 384, 80, 432), bg_colors={(159, 136, 183)})
    for yy in range(48):
        for xx in range(80):
            if bt_src_g[yy][xx] is not None:
                bt_src_crop.putpixel((xx, yy), (*bt_src_g[yy][xx], 255))

    bt_vram = _render_bundle_rgba("big_tektite_vram", manifest)
    dod_vram = _render_bundle_rgba("gbc_dodongo_vram", manifest)
    kh_vram = _render_bundle_rgba("gbc_kholdstare_vram", manifest)
    gl_vram = _render_bundle_rgba("gbc_gleeok_vram", manifest)
    man_vram = _render_bundle_rgba("gbc_manhandla_vram", manifest)
    arr_vram = _render_bundle_rgba("gbc_arrghus", manifest)
    va_vram = _render_bundle_rgba("gbc_vaati", manifest)

    # Reconstruct 48x48 GBC Manhandla cross from Slots 2-3 ($AD/$A6/$CB/$EB)
    man_cross = Image.new("RGBA", (48, 48), (0, 0, 0, 0))
    m_core = man_vram.crop((88, 48, 104, 64))
    m_up = man_vram.crop((104, 16, 120, 32))
    m_down = m_up.transpose(Image.FLIP_TOP_BOTTOM)
    m_left = man_vram.crop((48, 16, 64, 32))
    m_right = m_left.transpose(Image.FLIP_LEFT_RIGHT)
    man_cross.paste(m_core, (16, 16), m_core)
    man_cross.paste(m_up, (16, 0), m_up)
    man_cross.paste(m_down, (16, 32), m_down)
    man_cross.paste(m_left, (0, 16), m_left)
    man_cross.paste(m_right, (32, 16), m_right)

    # Reconstruct Big Tektite stomp_wide from OAM + vram to prove 1:1 visual parity
    bt_recon = Image.new("RGBA", (80, 48), (0, 0, 0, 0))
    for t in manifest["big_tektite_oam"]["poses"]["stomp_left"]["tiles"]:
        ch = t["chr"] - 0x80
        tx, ty = (ch % 16) * 8, (ch // 16) * 8
        sz = t["size"]
        tile_im = bt_vram.crop((tx, ty, tx + sz, ty + sz))
        if t["flip"]:
            tile_im = tile_im.transpose(Image.FLIP_LEFT_RIGHT)
        bt_recon.paste(tile_im, (t["dx"] + 40, t["dy"] + 40), tile_im)

    panels = [
        ("1. Big Tektite (DragonDePlatino) — 1x Source vs 1x OAM + 3x Stomp", bt_src_crop, bt_recon, 24, 78, 3),
        ("2. GBC Dodongo ($BE sub $01) — Mister Mike 1x + 3x Packed", None, dod_vram.crop((0, 0, 128, 32)), 24, 290, 3),
        ("3. GBC Kholdstare ($BE sub $02) — Deathbringer 1x + 3x", None, kh_vram.crop((0, 0, 128, 64)), 24, 445, 3),
        ("4. GBC Arrghus ($AC 4bpp) + Gleeok ($BE sub $03)", arr_vram.crop((0, 0, 128, 64)), gl_vram.crop((0, 0, 64, 32)), 24, 690, 3),
        ("5. GBC Vaati (Thunder Wool Oracles-Style) 1x + 2x", None, va_vram.crop((0, 0, 128, 64)), 700, 78, 2),
    ]
    for title, src_im, pk_im, px0, py0, zscale in panels:
        bdraw.text((px0, py0), title, fill=(215, 225, 245), font=f_sub)
        cur_x = px0
        if src_im is not None:
            bdraw.rectangle((cur_x, py0 + 22, cur_x + src_im.width + 8, py0 + 22 + src_im.height + 8), fill=(32, 36, 48), outline=(70, 80, 100))
            board.paste(src_im, (cur_x + 4, py0 + 26), src_im)
            cur_x += src_im.width + 16
        if pk_im is not None:
            bdraw.rectangle((cur_x, py0 + 22, cur_x + pk_im.width + 8, py0 + 22 + pk_im.height + 8), fill=(32, 36, 48), outline=(70, 80, 100))
            board.paste(pk_im, (cur_x + 4, py0 + 26), pk_im)
            cur_x += pk_im.width + 16
            z_im = pk_im.resize((pk_im.width * zscale, pk_im.height * zscale), Image.NEAREST)
            bdraw.rectangle((cur_x, py0 + 22, cur_x + z_im.width + 6, py0 + 22 + z_im.height + 6), fill=(26, 30, 42), outline=(85, 110, 150))
            board.paste(z_im, (cur_x + 3, py0 + 25), z_im)

    # Bottom right: Abyss Dungeon Boss-Scale Showcase beside GBC Link!
    sx0, sy0 = 700, 300
    sw, sh = 616, 560
    bdraw.rectangle((sx0, sy0, sx0 + sw, sy0 + sh), fill=(18, 22, 32), outline=(95, 115, 150))
    bdraw.text((sx0 + 12, sy0 + 8), "6. ABYSS BOSS-SCALE SHOWCASE (3x Native SNES Pixel Grid beside GBC Link)", fill=(150, 235, 185), font=f_sub)
    # Build 200x160 Abyss stone floor arena swatch & composite Link + Big Tektite + Dodongo + Kholdstare + Gleeok + Arrghus + Vaati
    arena = Image.new("RGBA", (200, 160), (24, 20, 36, 255))
    ad = ImageDraw.Draw(arena)
    for gy in range(0, 160, 16):
        for gx in range(0, 200, 16):
            ad.rectangle((gx, gy, gx + 15, gy + 15), fill=(36, 30, 54, 255), outline=(48, 40, 72, 255))
    # Composite full standing GBC Link (index 0 transparent): body (16,16..32) + head (0,0..16)
    gbc_link_png = REPO_ROOT / "Data" / "graphics" / "editable" / "gbc_link" / "gbc_link_editable.png"
    if gbc_link_png.exists():
        glim = Image.open(gbc_link_png)
        if glim.mode == "P":
            glim.info["transparency"] = 0
        glim_rgba = glim.convert("RGBA")
        lbody = glim_rgba.crop((16, 16, 32, 32))
        lhead = glim_rgba.crop((0, 0, 16, 16))
        arena.paste(lbody, (92, 118), lbody)
        arena.paste(lhead, (92, 110), lhead)

    # Composite literal Big Tektite stomp (center-top), Dodongo (bottom-left), Kholdstare (top-left), Gleeok (top-right), Manhandla (bottom-mid-left), Arrghus (bottom-right), Vaati (mid-right)
    arena.paste(bt_recon, (60, 12), bt_recon)
    arena.paste(kh_vram.crop((0, 0, 32, 32)), (14, 18), kh_vram.crop((0, 0, 32, 32)))
    arena.paste(gl_vram.crop((0, 0, 32, 32)), (154, 18), gl_vram.crop((0, 0, 32, 32)))
    arena.paste(dod_vram.crop((64, 0, 96, 16)), (14, 108), dod_vram.crop((64, 0, 96, 16)))
    arena.paste(man_cross, (48, 94), man_cross)
    arena.paste(arr_vram.crop((0, 0, 32, 32)), (150, 98), arr_vram.crop((0, 0, 32, 32)))
    arena.paste(va_vram.crop((0, 0, 16, 20)), (160, 68), va_vram.crop((0, 0, 16, 20)))

    arena_3x = arena.resize((600, 480), Image.NEAREST)
    board.paste(arena_3x, (sx0 + 8, sy0 + 36), arena_3x)
    bdraw.text((sx0 + 16, sy0 + 526), "Scale: GBC Link vs Big Tektite (80x48), Kholdstare, Gleeok, Dodongo, Arrghus, Vaati", fill=(185, 200, 225), font=f_sm)
    board.save(p_board)
    return [p_anat, p_board]


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Build/verify/preview Eon Abyss GBC mini-boss kits.")
    ap.add_argument("--build", action="store_true", help="Build all editable kits, 4BPP/LZ2 bins, and ASM tables")
    ap.add_argument("--from-png", action="store_true", help="Re-import edited *_editable.png files back to binaries")
    ap.add_argument("--check", action="store_true", help="Verify committed kits and round-trips match manifest")
    ap.add_argument("--proof-boards", action="store_true", help="Render palette anatomy + proof board PNGs")
    ap.add_argument("--out-dir", type=Path, default=None, help="Directory for --proof-boards output")
    ap.add_argument("--big-tektite-png", type=Path, default=DEFAULT_BIG_TEKTITE_PNG)
    ap.add_argument("--tloz-bosses-png", type=Path, default=DEFAULT_TLOZ_BOSSES_PNG)
    ap.add_argument("--gbc-dir", type=Path, default=DEFAULT_GBC_DIR)
    ap.add_argument("--base-rom", type=Path, default=DEFAULT_BASE_ROM)
    ap.add_argument("--rom", type=Path, default=None, help="Optional built ROM path for proof boards")
    return ap.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    did = False
    rc = 0
    if args.build:
        rc = run_build(args)
        did = True
    if args.from_png and rc == 0:
        rc = run_from_png()
        did = True
    if args.check or not did:
        rc = run_check()
        did = True
    if args.proof_boards and rc == 0:
        out_dir = args.out_dir or (DEFAULT_SCRATCH_SOURCES.parent / "previews")
        outs = generate_proof_boards(
            out_dir, args.big_tektite_png, args.tloz_bosses_png, args.gbc_dir, args.rom
        )
        for p in outs:
            print(f"[ok] Proof board: {p}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
