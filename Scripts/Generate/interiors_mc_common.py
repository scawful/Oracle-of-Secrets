#!/usr/bin/env python3
"""Shared helpers for Minish Cap 4-tile Oracle of Secrets interior kits.

Consolidates room object/floor safe-slot auditing, canonical H/V 8x8 tile
deduplication & allocation across allowed VRAM slots, 4-tile MC wall/corner/
diagonal/trim class synthesis, DFR1 211-offset door frame generation, and
Yaze-editable manifest + 4BPP/PNG/PAL synchronization.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
REPO = SCRIPT_DIR.parents[1]
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import mc_dungeon_kit as mck  # noqa: E402
import stage_wall_kit as swk  # noqa: E402
import sync_yaze_editable_art as ysync  # noqa: E402
import yaze_4bpp_kit as ykit  # noqa: E402

DONORS_DIR = swk.MC_STYLE_DIR
ALT_DONORS_DIR = Path("/Users/scawful/Zelda/ReferenceLibrary/organized/minish-cap/raw/mcgfx")
KITS_DIR = REPO / "Dungeons/Data/kits"
MC_KITS_DIR = REPO / "Dungeons/Data/mc_kits"
WALL_PROFILES_DIR = REPO / "Dungeons/Data/wall_profiles"
EDITABLE_MC_KITS_DIR = REPO / "Data/graphics/editable/mc_kits"

DEFAULT_BASE_ROM = Path("/tmp/oos-yaze-verifier/baseline/base_168.sfc")
FALLBACK_BASE_ROM = REPO / "Roms/oos168.sfc"


def resolve_donor(filename: str) -> Path:
    """Locate a Minish Cap donor PNG across _MC Style and mcgfx raw directories."""
    for base in (DONORS_DIR, ALT_DONORS_DIR):
        cand = base / filename
        if cand.is_file():
            return cand
    raise FileNotFoundError(f"Donor PNG not found: {filename} in {DONORS_DIR} or {ALT_DONORS_DIR}")

# Slot 0 glyphs explicitly preserved everywhere for stairs, windows, switches, pots, pegs.
SLOT0_ALWAYS_RESERVE = {
    0x000, 0x008, 0x015, 0x018, 0x019, 0x01A,
    0x02E, 0x02F, 0x03E, 0x03F,
}

# Vanilla CaveMouth $26F6 chars (Slot 3: $0C8,$0C9,$0D8,$0D9 + $14E,$15E,$16E,$17E)
CAVEMOUTH_TOP_CHARS = (0x0C8, 0x0C9, 0x0D8, 0x0D9)

# Complete hardware DoorGFXDataOffset ($00CD9E/$00CE06/$00CE66/$00CEC6) mapping
# covering every door type used across non-Abyss Oracle interiors.
DOOR_PATTERN_FAMILIES: dict[str, tuple[str, ...]] = {
    "Passage_N": ("2716", "272E", "2746", "2866", "28AE", "28C6", "28F6", "309A"),
    "Passage_S": ("29F0", "2A08", "2A20", "2B28", "2B70", "2B88", "2BB8"),
    "Passage_W": ("2C6A", "2C82", "2C9A", "2D72", "2DBA", "2DD2", "2E02", "2E32"),
    "Passage_E": ("2E6A", "2E82", "2E9A", "2F72", "2FBA", "2FD2", "3002"),
    "Shutter_N": ("275E", "2806", "2836", "284E", "30B2"),
    "Shutter_S": ("2A38", "2AB0", "2AC8", "2AF8", "2B10"),
    "Shutter_W": ("2CB2", "2D12", "2D42", "2D5A"),
    "Shutter_E": ("2EB2", "2F12", "2F42", "2F5A"),
    "Key_N": ("2776", "278E", "27BE", "27D6"),  # key stairs: vanilla obj27BE == obj278E
    "Key_S": ("2A50", "2A68"),
    "Key_W": ("2CCA", "2CE2"),
    "Key_E": ("2ECA", "2EE2"),
    "Bigkey_N": ("27A6",),
    "Bigkey_S": ("2A80",),
    "Cracked_N": ("27EE",),
    "Cracked_S": ("2A98",),
    "Cracked_W": ("2CFA",),
    "Cracked_E": ("2EFA",),
    "Sealed_N": ("281E",),
    "Sealed_S": ("2AE0",),
    "Sealed_W": ("2D2A",),
    "Sealed_E": ("2F2A",),
    "Blasted_N": ("290E", "2926"),
    "Blasted_S": ("2BD0", "2BE8"),
    "Blasted_W": ("2E1A",),
    "Blasted_E": ("301A",),
    "Movingkey_N": ("306A",),
    "Movingshutter_N": ("3082",),
    "Movingkey_S": ("30CA",),
    "Movingshutter_S": ("30E2",),
    "Movingkey_W": ("312A",),
    "Movingshutter_W": ("3142",),
    "Movingkey_E": ("318A",),
    "Movingshutter_E": ("31A2",),
}


def resolve_base_rom() -> bytes:
    """Load the baseline unpatched Oracle ROM bytes."""
    for p in (DEFAULT_BASE_ROM, FALLBACK_BASE_ROM):
        if p.is_file():
            return p.read_bytes()
    raise FileNotFoundError(f"Base ROM not found at {DEFAULT_BASE_ROM} or {FALLBACK_BASE_ROM}")


def _snes_pc(addr: int) -> int:
    return ((addr & 0x7F0000) >> 1) | (addr & 0x7FFF)


def _raw_3bpp_to_tiles(raw_3bpp: bytes) -> list[list[list[int]]]:
    tiles: list[list[list[int]]] = []
    for t in range(64):
        off = t * 24
        grid = [[0] * 8 for _ in range(8)]
        for y in range(8):
            p0 = raw_3bpp[off + y * 2]
            p1 = raw_3bpp[off + y * 2 + 1]
            p2 = raw_3bpp[off + 16 + y]
            for x in range(8):
                b = 7 - x
                grid[y][x] = ((p0 >> b) & 1) | (((p1 >> b) & 1) << 1) | (((p2 >> b) & 1) << 2)
        tiles.append(grid)
    return tiles


def load_effective_sheet_3bpp(rom: bytes, sheet_id: int) -> list[list[list[int]]]:
    """Load effective 64-tile 3bpp sheet, honoring Core/Generated/dungeon_bg_sheets/ overrides."""
    bg_override = REPO / f"Core/Generated/dungeon_bg_sheets/sheets/bg{sheet_id:02X}.bin"
    if bg_override.is_file():
        import lz2  # noqa: E402
        raw_3bpp = bytes(lz2.decompress(bg_override.read_bytes())[0])
        return _raw_3bpp_to_tiles(raw_3bpp)
    return mck.load_rom_sheet_3bpp(rom, sheet_id)


def read_room_floor_chars(rom: bytes, rooms: list[int]) -> set[int]:
    """Return baseline + room-specific dungeon floor char IDs preserved across rooms."""
    import gen_wall_profiles as gwp  # noqa: E402
    chars = {0x0C6, 0x0EC, 0x0ED, 0x0EE, 0x0EF, 0x0FC, 0x0FD, 0x0FE, 0x0FF, 0x1C0, 0x1C1}
    if rooms:
        chars |= gwp.floor_chars(rom, rooms)
    return chars


def resolve_traces_dir(traces_dir: Path | None = None) -> Path:
    """Return an existing room trace directory (preferring fresh /tmp/oos-fix-work/traces)."""
    if traces_dir is not None:
        return traces_dir
    for cand in (
        Path("/tmp/oos-fix-work/traces"),
        Path("/tmp/oos-interiors-audit/traces"),
    ):
        if cand.is_dir() and any(cand.glob("room_*.json")):
            return cand
    return Path("/tmp/oos-interiors-audit/traces")


def compute_safe_free_pool(
    rooms: list[int],
    slots: list[int],
    traces_dir: Path | None = None,
    extra_reserve: set[int] | None = None,
    rom: bytes | None = None,
) -> dict[int, list[int]]:
    """Compute sorted safe free char IDs per VRAM slot from room traces + floors."""
    traces_dir = resolve_traces_dir(traces_dir)
    used: set[int] = set(SLOT0_ALWAYS_RESERVE)
    if extra_reserve:
        used |= extra_reserve
    # Reserve animated $5D chars $1BA..$1BF
    used.update(range(0x1BA, 0x1C0))
    # Reserve universal dungeon floor & chest/corner chars often referenced implicitly
    used.update({0x0C6, 0x0EC, 0x0ED, 0x0EE, 0x0EF, 0x0FC, 0x0FD, 0x0FE, 0x0FF})

    if rom is not None:
        used |= read_room_floor_chars(rom, rooms)

    wall_oids = set(range(0x001, 0x019)) | set(range(0x061, 0x081)) | set(range(0x100, 0x118))
    wall_oids -= {0x005, 0x006, 0x007, 0x008, 0x067, 0x068}
    # 0x03A, 0x03B, 0x076, 0x077, 0x081, 0x082, 0x05D, 0x0E1 are remapped walls/trims
    # Wait: 0x0E1 IS a chest/platform in some rooms unless it's vanilla 4x4; check nonwall safely!
    traced_count = 0
    for r in rooms:
        tp = traces_dir / f"room_{r:03X}.json"
        if not tp.is_file():
            continue
        traced_count += 1
        doc = json.loads(tp.read_text(encoding="utf-8"))
        for case in doc.get("cases", []):
            oid = int(case["object_id"], 16)
            if oid in wall_oids or oid in (0x03A, 0x03B, 0x076, 0x077, 0x081, 0x082):
                continue
            for tile in case.get("tiles", []):
                used.add(int(tile["tile_id"], 16) & 0x03FF)
    if rooms and traced_count == 0:
        print(f"[warn] compute_safe_free_pool: 0/{len(rooms)} traces found in {traces_dir}")

    pool: dict[int, list[int]] = {}
    for sl in slots:
        base = sl * 0x40
        pool[sl] = [c for c in range(base, base + 0x40) if c not in used]
    return pool


def solid_void_tile() -> list[list[int]]:
    """Return an opaque 8x8 tile using palette index 1 (deepest shadow/black void)."""
    return [[1] * 8 for _ in range(8)]


def flip_door_word(word_str: str, *, fh: bool = False, fv: bool = False) -> str:
    """Flip a door pattern tile word while preserving $FFFF sentinel (never emit $7FFF/$BFFF)."""
    if word_str.strip().upper() in ("$FFFF", "0XFFFF", "FFFF"):
        return "$FFFF"
    return mck.flip_word(word_str, fh=fh, fv=fv)


def flip_tile8(tile: list[list[int]], hflip: bool, vflip: bool) -> list[list[int]]:
    """Return H/V-flipped copy of an 8x8 indexed tile."""
    rows = tile[::-1] if vflip else tile
    if hflip:
        return [r[::-1] for r in rows]
    return [list(r) for r in rows]


def tile8_key(tile: list[list[int]]) -> bytes:
    """Hashable 64-byte key for exact 8x8 indexed comparison."""
    return bytes(px for row in tile for px in row)


def canonical_hv_tile(tile: list[list[int]]) -> tuple[bytes, list[list[int]], int, int]:
    """Return (canonical_key, canonical_tile, hflip_to_reconstruct, vflip_to_reconstruct)."""
    best_k: bytes | None = None
    best_t: list[list[int]] = tile
    best_hf = 0
    best_vf = 0
    for vf in (0, 1):
        for hf in (0, 1):
            t = flip_tile8(tile, bool(hf), bool(vf))
            k = tile8_key(t)
            if best_k is None or k < best_k:
                best_k = k
                best_t = t
                best_hf = hf
                best_vf = vf
    assert best_k is not None
    return best_k, best_t, best_hf, best_vf


def crop_patch_grid(
    im: Image.Image,
    x: int,
    y: int,
    tw: int,
    th: int,
    ramp_rgb: list[tuple[int, int, int]],
    *,
    hflip: bool = False,
    vflip: bool = False,
    forbid_zero: bool = True,
    transparent_colors: set[tuple[int, int, int]] | None = None,
    flood_exterior: bool = False,
    exterior_tol: int = 24,
) -> list[list[list[list[int]]]]:
    """Crop tw x th grid of 8x8 indexed tiles from donor RGBA/RGB sheet."""
    im_rgb = im.convert("RGB")
    pw, ph = tw * 8, th * 8
    patch_full = im_rgb.crop((x, y, x + pw, y + ph))
    full_pxs = patch_full.load()

    exterior_mask = [[False] * pw for _ in range(ph)]
    if flood_exterior:
        from collections import deque

        def _is_ext_bg(rgb: tuple[int, int, int]) -> bool:
            if transparent_colors:
                return any(
                    max(abs(rgb[0] - tr), abs(rgb[1] - tg), abs(rgb[2] - tb)) <= exterior_tol
                    for tr, tg, tb in transparent_colors
                )
            return min(rgb[0], rgb[1], rgb[2]) >= 232

        q: deque[tuple[int, int]] = deque()
        for bx in range(pw):
            for by in (0, ph - 1):
                if not exterior_mask[by][bx] and _is_ext_bg(full_pxs[bx, by]):
                    exterior_mask[by][bx] = True
                    q.append((bx, by))
        for by in range(ph):
            for bx in (0, pw - 1):
                if not exterior_mask[by][bx] and _is_ext_bg(full_pxs[bx, by]):
                    exterior_mask[by][bx] = True
                    q.append((bx, by))
        while q:
            cx, cy = q.popleft()
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                nx, ny = cx + dx, cy + dy
                if 0 <= nx < pw and 0 <= ny < ph and not exterior_mask[ny][nx]:
                    if _is_ext_bg(full_pxs[nx, ny]):
                        exterior_mask[ny][nx] = True
                        q.append((nx, ny))

    raw_grid: list[list[list[list[int]]]] = []
    for tr in range(th):
        row_list: list[list[list[int]]] = []
        for tc in range(tw):
            if transparent_colors or flood_exterior:
                t = [[0] * 8 for _ in range(8)]
                for py in range(8):
                    sy = tr * 8 + py
                    for px in range(8):
                        sx = tc * 8 + px
                        rgb = full_pxs[sx, sy]
                        if exterior_mask[sy][sx] or (transparent_colors and rgb in transparent_colors):
                            t[py][px] = 0
                        else:
                            best_i = 1
                            best_d = 1 << 30
                            # The seven opaque colors occupy hardware indices 1 through 7.
                            for idx, rc in enumerate(ramp_rgb, 1):
                                d = (rgb[0] - rc[0]) ** 2 + (rgb[1] - rc[1]) ** 2 + (rgb[2] - rc[2]) ** 2
                                if d < best_d:
                                    best_d = d
                                    best_i = idx
                            t[py][px] = best_i
            else:
                patch = patch_full.crop((tc * 8, tr * 8, (tc + 1) * 8, (tr + 1) * 8))
                t = mck.quantize_tile(patch, ramp_rgb, forbid_zero=forbid_zero)
            row_list.append(t)
        raw_grid.append(row_list)
    if not hflip and not vflip:
        return raw_grid
    out: list[list[list[list[int]]]] = []
    for tr in range(th):
        src_r = th - 1 - tr if vflip else tr
        out_row: list[list[list[int]]] = []
        for tc in range(tw):
            src_c = tw - 1 - tc if hflip else tc
            out_row.append(flip_tile8(raw_grid[src_r][src_c], hflip, vflip))
        out.append(out_row)
    return out


class TileAtlas:
    """Allocates and H/V-deduplicates 8x8 tiles across allowed VRAM slot buffers."""

    def __init__(self, rom: bytes, slot_sheets: dict[int, int], free_pools: dict[int, list[int]]) -> None:
        """Initialize buffers from effective sheets (incl. dungeon_bg_sheets overrides) and safe free pools."""
        self.slot_sheets = dict(slot_sheets)
        self.slots_tiles: dict[int, list[list[list[int]]]] = {}
        self.free_queues: dict[int, list[int]] = {}
        for sl, sid in slot_sheets.items():
            eff = load_effective_sheet_3bpp(rom, sid)
            base = mck.load_rom_sheet_3bpp(rom, sid)
            protected_override = {sl * 0x40 + i for i in range(64) if eff[i] != base[i]}
            self.slots_tiles[sl] = eff
            self.free_queues[sl] = [c for c in free_pools[sl] if c not in protected_override]
        self.allocated: dict[int, list[int]] = {sl: [] for sl in slot_sheets}
        self._dedup: dict[tuple[int, bytes], tuple[int, int, int]] = {}  # (slot, canon_key) -> (char_id, hf, vf)
        self.fixed_chars: set[int] = set()

    def put_fixed_char(self, char_id: int, tile: list[list[int]]) -> None:
        """Write an in-place tile directly into an explicit VRAM char ID."""
        sl = char_id >> 6
        idx = char_id & 0x3F
        if sl not in self.slots_tiles:
            raise ValueError(f"Slot {sl} for char ${char_id:03X} not loaded")
        self.slots_tiles[sl][idx] = [list(r) for r in tile]
        if char_id in self.free_queues[sl]:
            self.free_queues[sl].remove(char_id)
        self.fixed_chars.add(char_id)
        if char_id not in self.allocated[sl]:
            self.allocated[sl].append(char_id)

    def alloc_tile(
        self,
        tile: list[list[int]],
        pal: int,
        slot_order: list[int],
        *,
        prio: int = 0,
        allow_hv: bool = True,
    ) -> str:
        """Allocate (or reuse H/V match in allowed slots) and return $PPPP word."""
        if allow_hv:
            canon_k, canon_t, req_hf, req_vf = canonical_hv_tile(tile)
        else:
            canon_k, canon_t, req_hf, req_vf = tile8_key(tile), [list(r) for r in tile], 0, 0

        for sl in slot_order:
            hit = self._dedup.get((sl, canon_k))
            if hit is not None:
                cid, stored_hf, stored_vf = hit
                return mck.make_word(cid, pal, req_hf ^ stored_hf, req_vf ^ stored_vf, prio)

        # Allocate in first slot in slot_order that still has free capacity
        for sl in slot_order:
            if self.free_queues.get(sl):
                cid = self.free_queues[sl].pop(0)
                self.slots_tiles[sl][cid & 0x3F] = canon_t
                self.allocated[sl].append(cid)
                self._dedup[(sl, canon_k)] = (cid, 0, 0)
                return mck.make_word(cid, pal, req_hf, req_vf, prio)

        rem = {sl: len(q) for sl, q in self.free_queues.items()}
        raise RuntimeError(f"Out of free chars across slots {slot_order} (remaining={rem})")

    def alloc_grid(
        self,
        grid: list[list[list[list[int]]]],
        pal: int,
        slot_order: list[int],
        *,
        prio: int = 0,
        transparent_word: str | None = None,
    ) -> list[list[str]]:
        """Allocate a 2D tile grid into $PPPP word strings."""
        words: list[list[str]] = []
        for row in grid:
            wrow: list[str] = []
            for t in row:
                if transparent_word is not None and all(px == 0 for r in t for px in r):
                    wrow.append(transparent_word)
                else:
                    wrow.append(self.alloc_tile(t, pal, slot_order, prio=prio))
            words.append(wrow)
        return words

    def build_tile_types(self, wall_slots: list[int] | None = None) -> dict[str, str]:
        """Mark all newly allocated tiles in wall_slots as solid wall ($01)."""
        tt: dict[str, str] = {}
        targets = wall_slots if wall_slots is not None else sorted(self.allocated)
        for sl in targets:
            for cid in self.allocated[sl]:
                tt[f"{cid:03X}"] = "0x01"
        return tt


def build_interior_4tile_diagonals(
    north_2x4: list[list[list[list[int]]]],
) -> tuple[
    list[list[int]], list[list[int]], list[list[int]], list[list[int]], list[list[int]]
]:
    """Synthesize clean 45-degree 5-tile diagonal rock/timber column without bright white outer halos
    or opaque floor wedges (floor side stays transparent index 0 past a 2px ambient cast shadow)."""
    profile = [[0] * 16 for _ in range(32)]
    for tr in range(4):
        for tc in range(2):
            for py in range(8):
                for px in range(8):
                    profile[tr * 8 + py][tc * 8 + px] = north_2x4[tr][tc][py][px]

    rock_tiles: list[list[list[int]]] = []
    for k in range(4):
        g = [[0] * 8 for _ in range(8)]
        for y in range(8):
            for x in range(8):
                d = k * 8 + x + y
                u = (x - y) & 15
                if d == 0:
                    g[y][x] = 0
                elif d == 1:
                    v0 = profile[0][u]
                    g[y][x] = 1 if v0 == 0 else min(v0, 2)
                elif d <= 34:
                    y_ref = min(31, int((d - 1) * 31 / 33))
                    v = profile[y_ref][u]
                    if v == 0:
                        v = 1
                    if d >= 33 and v > 2:
                        v = 2
                    g[y][x] = v
                elif d <= 36:
                    g[y][x] = 1
                else:
                    g[y][x] = 0
        rock_tiles.append(g)

    w4 = [[0] * 8 for _ in range(8)]
    for y in range(8):
        for x in range(8):
            s = x + y
            if s <= 1:
                w4[y][x] = 1
            elif s == 2:
                w4[y][x] = 2
            else:
                w4[y][x] = 0
    return rock_tiles[0], rock_tiles[1], rock_tiles[2], rock_tiles[3], w4


def build_4tile_wall_classes(
    atlas: TileAtlas,
    slot_order: list[int],
    pal: int,
    *,
    north_2x4: list[list[list[list[int]]]],
    south_2x4: list[list[list[list[int]]]],
    west_4x2: list[list[list[list[int]]]],
    east_4x2: list[list[list[list[int]]]],
    nw_outer_4x4: list[list[list[list[int]]]],
    sw_outer_4x4: list[list[list[list[int]]]],
    nw_inner_4x4: list[list[list[list[int]]]],
    diag_pal: int | None = None,
    diag_floor_tile: list[list[int]] | None = None,
    include_timber_trims: bool = True,
    include_diagonals: bool = True,
    include_cave_divider_05d: list[list[list[list[int]]]] | None = None,
) -> dict[str, list[str]]:
    """Build all 36 (or 42 with trims) 4-tile Minish Cap wall/corner/diagonal classes."""
    classes: dict[str, list[str]] = {}
    w_n = atlas.alloc_grid(north_2x4, pal, slot_order)   # [4][2]
    w_s = atlas.alloc_grid(south_2x4, pal, slot_order)   # [4][2]
    w_w = atlas.alloc_grid(west_4x2, pal, slot_order)    # [2][4]
    w_e = atlas.alloc_grid(east_4x2, pal, slot_order)    # [2][4]

    # Cardinals: 001/002/003/004 are 2x4 col-major; 061/062/063/064 are 4x2 row-major.
    n_col_major = [w_n[r][c] for c in range(2) for r in range(4)]
    s_col_major = [w_s[r][c] for c in range(2) for r in range(4)]
    w_row_major = [w_w[r][c] for r in range(2) for c in range(4)]
    e_row_major = [w_e[r][c] for r in range(2) for c in range(4)]

    classes["001"] = list(n_col_major)
    classes["002"] = list(s_col_major)
    classes["003"] = list(n_col_major)
    classes["004"] = list(s_col_major)
    classes["061"] = list(w_row_major)
    classes["062"] = list(e_row_major)
    classes["063"] = list(w_row_major)
    classes["064"] = list(e_row_major)

    if include_timber_trims:
        # 03A (2x3 x2 N half), 03B (2x3 x2 S half), 076/081 (3x2 x2 W half), 077/082 (3x2 x2 E half)
        c3a = [w_n[r][c] for c in range(2) for r in range(3)]
        c3b = [w_s[r][c] for c in range(2) for r in range(1, 4)]
        classes["03A"] = c3a + c3a
        classes["03B"] = c3b + c3b
        c76 = [w_w[r][c] for c in range(3) for _ in range(2) for r in range(2)]
        c77 = [w_e[r][c] for c in range(1, 4) for _ in range(2) for r in range(2)]
        classes["076"] = list(c76)
        classes["081"] = list(c76)
        classes["077"] = list(c77)
        classes["082"] = list(c77)

    if include_cave_divider_05d is not None:
        # 4x2 low rock divider (used in 0E8/0EC)
        w_div = atlas.alloc_grid(include_cave_divider_05d, pal, slot_order)
        classes["05D"] = [w_div[r][c] for r in range(2) for c in range(4)]

    # 4x4 col-major corners
    def grid_col_major(g: list[list[str]]) -> list[str]:
        return [g[r][c] for c in range(4) for r in range(4)]

    def flip_grid_words(g: list[list[str]], fh: bool, fv: bool) -> list[list[str]]:
        out: list[list[str]] = []
        for r in range(4):
            sr = 3 - r if fv else r
            row: list[str] = []
            for c in range(4):
                sc = 3 - c if fh else c
                row.append(mck.flip_word(g[sr][sc], fh=fh, fv=fv))
            out.append(row)
        return out

    g_nw_out = atlas.alloc_grid(nw_outer_4x4, pal, slot_order)
    g_sw_out = atlas.alloc_grid(sw_outer_4x4, pal, slot_order)
    g_ne_out = flip_grid_words(g_nw_out, fh=True, fv=False)
    g_se_out = flip_grid_words(g_sw_out, fh=True, fv=False)

    g_nw_in = atlas.alloc_grid(nw_inner_4x4, pal, slot_order)
    g_ne_in = flip_grid_words(g_nw_in, fh=True, fv=False)
    g_sw_in = flip_grid_words(g_nw_in, fh=False, fv=True)
    g_se_in = flip_grid_words(g_nw_in, fh=True, fv=True)

    classes["100"] = grid_col_major(g_nw_out)
    classes["101"] = grid_col_major(g_sw_out)
    classes["102"] = grid_col_major(g_ne_out)
    classes["103"] = grid_col_major(g_se_out)
    classes["104"] = grid_col_major(g_nw_in)
    classes["105"] = grid_col_major(g_sw_in)
    classes["106"] = grid_col_major(g_ne_in)
    classes["107"] = grid_col_major(g_se_in)
    classes["108"] = list(classes["100"])
    classes["109"] = list(classes["101"])
    classes["10A"] = list(classes["102"])
    classes["10B"] = list(classes["103"])
    classes["10C"] = list(classes["104"])
    classes["10D"] = list(classes["105"])
    classes["10E"] = list(classes["106"])
    classes["10F"] = list(classes["107"])

    if not include_diagonals:
        return classes

    # Seamless 45-degree diagonals (009..014) synthesized cleanly from north_2x4
    d0, d1, d2, d3, dfill = build_interior_4tile_diagonals(north_2x4)
    if diag_floor_tile is not None:
        dfill = diag_floor_tile
    d_pal = diag_pal if diag_pal is not None else pal
    d_words = [
        atlas.alloc_tile(d0, pal, slot_order),
        atlas.alloc_tile(d1, pal, slot_order),
        atlas.alloc_tile(d2, pal, slot_order),
        atlas.alloc_tile(d3, pal, slot_order),
        atlas.alloc_tile(dfill, d_pal, slot_order),
    ]
    # 009/00D/011 = NW; 00A/00E/012 = SW (V-flip reversed); 00B/00F/013 = NE (H-flip); 00C/010/014 = SE (HV-flip reversed)
    w_nw = list(d_words)
    w_sw = [mck.flip_word(w, fv=True) for w in reversed(d_words)]
    w_ne = [mck.flip_word(w, fh=True) for w in d_words]
    w_se = [mck.flip_word(w, fh=True, fv=True) for w in reversed(d_words)]
    for b_id in ("009", "00D", "011"):
        classes[b_id] = list(w_nw)
    for b_id in ("00A", "00E", "012"):
        classes[b_id] = list(w_sw)
    for b_id in ("00B", "00F", "013"):
        classes[b_id] = list(w_ne)
    for b_id in ("00C", "010", "014"):
        classes[b_id] = list(w_se)

    return classes


def make_stair_door_grids(
    passage_n_words: list[list[str]],
    wall_n_words: list[str] | None = None,
) -> tuple[list[list[str]], list[list[str]]]:
    """Wrap vanilla Slot 0 StairUp ($02E/$02F/$03E/$03F) and StairDown ($1EF/$019/$01A) in N wall/passage lintel."""
    if wall_n_words is not None and len(wall_n_words) == 8:
        base = [[wall_n_words[r], wall_n_words[4 + r]] * 3 for r in range(4)]
    else:
        base = [list(r) for r in passage_n_words]
    up = [list(r) for r in base]
    dn = [list(r) for r in base]
    up[2][2], up[2][3] = "$082E", "$082F"
    up[3][2], up[3][3] = "$083E", "$083F"
    dn[2][2], dn[2][3] = "$09EF", "$09EF"
    dn[3][2], dn[3][3] = "$0819", "$081A"
    return up, dn


def vanilla_stair_words(
    passage_n: list[str], width: int = 6, outer: str = "all"
) -> tuple[list[str], list[str]]:
    """Kit Passage_N (flat 6x4 hex words, no '$') -> StairUp_N / StairDown_N words.

    Same recipe as make_stair_door_grids: the kit's own N door frame around the
    vanilla Slot 0 stair interiors ($02E/$02F/$03E/$03F up, $1EF/$019/$01A down),
    drawn in the frame's palette. Vanilla $1EF only reads as a dark opening on
    Pal 2, so a frame on another palette keeps its own passage shadow row there.
    outer="all": the outer columns of md01-cut passages are md01 wall pieces, so
    they become $FFFE (EstateDoor_Stamp keeps the room's own wall word there).
    outer="corners": keep the kit's outer door columns and $FFFE only the two
    top corners, so they read as the room's wall top (D4 Zora, scawful 2026-11-30).
    """
    if outer not in ("all", "corners"):
        raise ValueError(f"outer must be 'all' or 'corners', not {outer!r}")
    probe = passage_n[2 * width + 2]
    pal = 0x0800 if probe.upper() == "FFFF" else int(probe, 16) & 0x1C00

    def put(cells: dict[tuple[int, int], int]) -> list[str]:
        out = list(passage_n)
        for (r, c), v in cells.items():
            out[r * width + c] = f"{(v & ~0x1C00) | pal:04X}"
        rows = range(len(out) // width) if outer == "all" else range(1)
        for r in rows:
            out[r * width] = out[r * width + width - 1] = "FFFE"
        return out

    up = put({(2, 2): 0x082E, (2, 3): 0x082F, (3, 2): 0x083E, (3, 3): 0x083F})
    dn_cells = {(3, 2): 0x0819, (3, 3): 0x081A}
    if pal == 0x0800:
        dn_cells.update({(2, 2): 0x09EF, (2, 3): 0x09EF})
    return up, put(dn_cells)


def make_grandexit_s_from_passage_s(passage_s_words: list[list[str]]) -> list[list[str]]:
    """Expand a 6x4 Passage_S into a 10x6 grand exit fallback when no dedicated royal arch is needed."""
    out: list[list[str]] = []
    # Top 2 padding rows from outer S threshold, then 4 rows of widened Passage_S (repeat middle 2 cols x3)
    for row in (passage_s_words[0], passage_s_words[0], *passage_s_words):
        out.append([row[0], row[1], row[2], row[2], row[2], row[3], row[3], row[3], row[4], row[5]])
    return out


def write_door_frames_bundle(
    kit_id: str,
    prefix: str,
    room_style: str,
    org_hex: str,
    limit_hex: str,
    stamps: dict[str, list[list[str]]],
    *,
    grand_exit_s: list[list[str]],
    stair_up_n: list[list[str]],
    stair_down_n: list[list[str]],
) -> dict[str, str]:
    """Write `<kit_id>_door_frames.json` and `<prefix>_door_patterns.asm` and return kit `door_frames` ref."""
    mc_dir = MC_KITS_DIR / kit_id
    mc_dir.mkdir(parents=True, exist_ok=True)
    # Build stamp label names
    art_prefix = f"{prefix}Art"
    lookup_sym = f"{prefix}Door_PatternLookup"

    seen_sigs: dict[tuple[tuple[str, ...], ...], str] = {}
    fam_to_canon: dict[str, str] = {}
    unique_stamps: dict[str, list[list[str]]] = {}
    for fam, grid in stamps.items():
        sig = tuple(tuple(row) for row in grid)
        if sig in seen_sigs:
            fam_to_canon[fam] = seen_sigs[sig]
        else:
            seen_sigs[sig] = fam
            fam_to_canon[fam] = fam
            unique_stamps[fam] = grid

    native_patterns: dict[str, str] = {}
    for fam, keys in DOOR_PATTERN_FAMILIES.items():
        if fam in fam_to_canon:
            lbl = f"{art_prefix}_{fam_to_canon[fam]}"
        else:
            # Fallback within same direction: Bigkey -> Key, Cracked/Sealed -> Shutter, Blasted/Moving -> Passage/Key/Shutter
            direction = fam.rsplit("_", 1)[-1]
            if fam.startswith("Movingkey"):
                fb = f"Key_{direction}"
            elif fam.startswith("Movingshutter"):
                fb = f"Shutter_{direction}"
            else:
                fb = f"Passage_{direction}"
            canon_fb = fam_to_canon.get(fb) or fam_to_canon.get(f"Passage_{direction}") or fb
            lbl = f"{art_prefix}_{canon_fb}"
        for k in keys:
            native_patterns[k] = lbl

    assert len(native_patterns) <= 128, f"{kit_id}: native_patterns={len(native_patterns)} > 128"

    json_rel = f"Dungeons/Data/mc_kits/{kit_id}/{kit_id}_door_frames.json"
    json_doc = {
        "format_version": 1,
        "material": kit_id,
        "room_style": room_style,
        "placement": "native_door",
        "coordinate_unit": "tile8",
        "floor_word": "FFFF",
        "regular_faces": {
            "N": {"origin": [-1, 0], "size": [6, 4], "floor_sample": [0, 2]},
            "S": {"origin": [-1, 0], "size": [6, 4], "floor_sample": [0, -2]},
            "W": {"origin": [0, -1], "size": [4, 6], "floor_sample": [2, 0]},
            "E": {"origin": [0, -1], "size": [4, 6], "floor_sample": [-2, 0]},
        },
        "south_fancy_exit": {
            "door_type": "0A",
            "stamp": f"{art_prefix}_Grandexit_S",
            "origin": [-3, -2],
            "size": [10, 6],
        },
        "stair_up_n": {
            "stamp": f"{art_prefix}_StairUp_N",
            "origin": [-1, 0],
            "size": [6, 4],
        },
        "stair_down_n": {
            "stamp": f"{art_prefix}_StairDown_N",
            "origin": [-1, 0],
            "size": [6, 4],
        },
        "native_patterns": native_patterns,
        "stamps": {f"{art_prefix}_{k}": v for k, v in unique_stamps.items()},
    }
    (REPO / json_rel).write_text(json.dumps(json_doc, indent=2) + "\n", encoding="utf-8")

    lines = [
        f"; {kit_id} Minish Cap DFR1 door frames & lookup ({org_hex}..{limit_hex}).",
        "pushpc",
        f"org {org_hex}",
    ]
    ordered_stamps = list(unique_stamps.items()) + [
        ("Grandexit_S", grand_exit_s),
        ("StairUp_N", stair_up_n),
        ("StairDown_N", stair_down_n),
    ]
    est_bytes = sum(len(row) * 2 for _, g in ordered_stamps for row in g) + len(native_patterns) * 4 + 2
    org_val = int(org_hex.lstrip("$"), 16)
    limit_val = int(limit_hex.lstrip("$"), 16)
    assert org_val + est_bytes <= limit_val, (
        f"{kit_id}: DFR1 door patterns {est_bytes} B overflows {org_hex}..{limit_hex} "
        f"(limit {limit_val - org_val} B)"
    )
    for fam, grid in ordered_stamps:
        lines.append(f"{art_prefix}_{fam}:")
        for row in grid:
            lines.append("  dw " + ", ".join(row))
    lines.append(f"{lookup_sym}:")
    for k, lbl in native_patterns.items():
        lines.append(f"  dw ${k}, {lbl}")
    lines.append("  dw $FFFF")
    lines.append(f"assert pc() <= {limit_hex}, \"{kit_id} DFR1 door patterns exceeded {org_hex}..{limit_hex}\"")
    lines.append("pullpc")
    (mc_dir / f"{kit_id}_door_patterns.asm").write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        "pattern_lookup": f"Oracle_{lookup_sym}",
        "grand_exit_s": f"Oracle_{art_prefix}_Grandexit_S",
        "stair_up_n": f"Oracle_{art_prefix}_StairUp_N",
        "stair_down_n": f"Oracle_{art_prefix}_StairDown_N",
        "json": json_rel,
    }


def make_expanded_palette_splices(
    row_lo_hi: dict[int, tuple[list[int] | None, list[int] | None]],
) -> list[dict[str, Any]]:
    """Build sorted gen_wall_profiles `splices` from CGRAM rows 2..7 (7 BGR555 words per half)."""
    splices: list[dict[str, Any]] = []
    for row in sorted(row_lo_hi):
        assert 2 <= row <= 7, f"Dungeon CGRAM row must be 2..7, got {row}"
        lo, hi = row_lo_hi[row]
        base = (row - 2) * 15
        if lo is not None:
            assert len(lo) == 7
            splices.append({"first": base, "words": [f"${w & 0x7FFF:04X}" for w in lo]})
        if hi is not None:
            assert len(hi) == 7
            splices.append({"first": base + 8, "words": [f"${w & 0x7FFF:04X}" for w in hi]})
    return splices


def write_kit_sheets(kit_id: str, atlas: TileAtlas) -> list[dict[str, Any]]:
    """Write .slot<N>.txt + .slot<N>.lz2 files for each slot in atlas and return sheets list."""
    sheets_spec: list[dict[str, Any]] = []
    for sl in sorted(atlas.slots_tiles):
        tiles = atlas.slots_tiles[sl]
        b3 = mck.tiles_to_3bpp_bytes(tiles)
        digest = hashlib.sha256(b3).hexdigest()
        txt_name = f"{kit_id}.slot{sl}.txt"
        lz2_name = f"{kit_id}.slot{sl}.lz2"
        (KITS_DIR / txt_name).write_text(mck.tiles_to_txt(tiles), encoding="utf-8")
        (KITS_DIR / lz2_name).write_bytes(mck.lz2_mod.compress(b3))
        sid = atlas.slot_sheets[sl]
        sheets_spec.append({
            "slot": sl,
            "sheet": None,
            "remap_from": f"0x{sid:02X}",
            "copy_of": f"0x{sid:02X}",
            "source": txt_name,
            "decoded_sha256": digest,
        })
    return sheets_spec


def pack_yaze_editable_mc_kit(
    kit_id: str,
    label: str,
    pages: list[tuple[int, str, str, list[list[list[int]]]]],  # (slot_idx, pal_key, page_label, tiles64)
    primary_pal_words7: list[int],
    secondary_pals: dict[str, list[int]],
    pal_label: str,
    generator_script: str,
) -> None:
    """Export 3BPP-clean linear 4BPP, .pal files, manifest entry, and editable PNG via sync_yaze_editable_art."""
    out_dir = EDITABLE_MC_KITS_DIR / kit_id
    out_dir.mkdir(parents=True, exist_ok=True)
    n_pages = len(pages)
    sheet_h = 32 * n_pages
    compiled_bytes = 2048 * n_pages

    grid: list[list[int]] = []
    page_entries: list[dict[str, Any]] = []
    for idx, (sl, pal_key, p_lbl, tiles64) in enumerate(pages):
        assert len(tiles64) == 64
        grid.extend(swk.tiles64_to_grid32(tiles64))
        off = idx * 2048
        page_entries.append({
            "offset": off,
            "hex": f"0x{off:04X}",
            "palette": pal_key,
            "label": p_lbl,
        })

    raw_4bpp = ykit.sheet_to_linear_4bpp(
        grid,
        compiled_bytes=compiled_bytes,
        allowed_indices=list(range(8)),
        strict_padding=True,
    )
    yaze_bin = ykit.encode_yaze_4bpp_sheet(ykit.linear_4bpp_to_sheet(raw_4bpp, sheet_height=sheet_h))
    assert yaze_bin == raw_4bpp, f"{kit_id}: yaze_4bpp_bin != compiled linear 4BPP"

    bin_rel = f"Data/graphics/editable/mc_kits/{kit_id}/{kit_id}_yaze_4bpp.bin"
    png_rel = f"Data/graphics/editable/mc_kits/{kit_id}/{kit_id}_editable.png"
    pal_rel = f"Data/graphics/editable/mc_kits/{kit_id}/walls.pal"
    (REPO / bin_rel).write_bytes(yaze_bin)

    prim16 = swk.make_pal16(primary_pal_words7)
    (REPO / pal_rel).write_bytes(ykit.encode_bgr555_pal(prim16))

    comp_pals: dict[str, str] = {}
    sec_spec: dict[str, list[int]] = {}
    for name, w7 in secondary_pals.items():
        p16 = swk.make_pal16(w7)
        p_rel = f"Data/graphics/editable/mc_kits/{kit_id}/{name}.pal"
        (REPO / p_rel).write_bytes(ykit.encode_bgr555_pal(p16))
        comp_pals[name] = p_rel
        sec_spec[name] = p16

    entry = {
        "id": kit_id,
        "category": "dungeon_kits",
        "label": label,
        "compiled_4bpp": bin_rel,
        "compiled_extra": [],
        "editable_png": png_rel,
        "yaze_4bpp_bin": bin_rel,
        "yaze_pal": pal_rel,
        "companion_pals": comp_pals,
        "generator_script": generator_script,
        "sync_command": f"python3 Scripts/Generate/sync_yaze_editable_art.py --export {kit_id}",
        "palette_spec": {
            "primary": f"{kit_id}_walls",
            "bgr555_words": prim16,
            "secondary": sec_spec,
            "label": pal_label,
            "editable_palette": False,
        },
        "tile_layout": {
            "kind": "linear_4bpp",
            "sheet_width": 128,
            "sheet_height": sheet_h,
            "compiled_bytes": compiled_bytes,
            "pages": page_entries,
        },
        "guardrails": {
            "max_bytes": compiled_bytes,
            "allowed_indices": [0, 1, 2, 3, 4, 5, 6, 7],
            "dma_budget": f"{n_pages}x 3BPP LZ2 dungeon sheets (indices 0..7 only)",
            "strict_gutters": True,
        },
    }
    manifest = ysync.load_manifest()
    swk.upsert_manifest_asset(manifest, entry)
    ysync.DEFAULT_MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    rc = ysync.main(["--export", kit_id])
    if rc != 0:
        raise RuntimeError(f"sync_yaze_editable_art --export {kit_id} failed with rc={rc}")


def write_words_json(
    profile_name: str,
    classes: dict[str, list[str]],
    note: str,
    rom_bytes: bytes | None = None,
) -> Path:
    """Write `<profile_name>.words.json` matching the gen_wall_profiles schema."""
    if rom_bytes is None:
        rom_path = DEFAULT_BASE_ROM if DEFAULT_BASE_ROM.is_file() else FALLBACK_BASE_ROM
        rom_bytes = rom_path.read_bytes()
    sha = hashlib.sha256(rom_bytes).hexdigest()
    doc = {
        "profile": profile_name,
        "source_rom_sha256": sha,
        "base_rom_sha256": sha,
        "reference_rom_sha256": None,
        "note": note,
        "classes": classes,
    }
    out = WALL_PROFILES_DIR / f"{profile_name}.words.json"
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    return out
